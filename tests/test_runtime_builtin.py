"""Behavioral parity tests: BuiltinRuntime should produce identical results to AgentLoop."""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Dict, List, Optional

import pytest

from superqode.agent.loop import AgentConfig
from superqode.providers.gateway.base import (
    GatewayInterface,
    GatewayResponse,
    Message,
    StreamChunk,
    ToolDefinition,
)
from superqode.runtime import AgentRuntime, BuiltinRuntime, create_runtime
from superqode.harness import ContextSpec, HarnessSpec, load_approval_memory_rules
from superqode.harness.spec import SystemOneSpec
from superqode.systemone.client import StubSystemOneClient
from superqode.tools.base import Tool, ToolContext, ToolRegistry, ToolResult
from superqode.tools.permissions import Permission, PermissionConfig, PermissionManager


class EchoTool(Tool):
    @property
    def name(self) -> str:
        return "echo"

    @property
    def description(self) -> str:
        return "Echo text."

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        }

    async def execute(self, args: Dict[str, Any], ctx: ToolContext) -> ToolResult:
        return ToolResult(success=True, output=str(args.get("text", "")))


class ScriptedGateway(GatewayInterface):
    """Replays a scripted sequence of GatewayResponses (mirrors test_agent_loop_harness)."""

    def __init__(self, responses: List[GatewayResponse]):
        self.responses = responses

    async def chat_completion(
        self,
        messages: List[Message],
        model: str,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs: Any,
    ) -> GatewayResponse:
        if not self.responses:
            return GatewayResponse(content="done")
        return self.responses.pop(0)

    async def stream_completion(
        self,
        messages: List[Message],
        model: str,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs: Any,
    ) -> AsyncIterator[StreamChunk]:
        yield StreamChunk(content="hello")
        yield StreamChunk(content=" world")

    async def test_connection(self, provider: str, model: Optional[str] = None) -> Dict[str, Any]:
        return {"ok": True}

    def get_model_string(self, provider: str, model: str) -> str:
        return f"{provider}/{model}"


def _config() -> AgentConfig:
    return AgentConfig(provider="test", model="test-model")


def _make_runtime(gateway: GatewayInterface) -> AgentRuntime:
    return create_runtime(
        "builtin",
        gateway=gateway,
        tools=ToolRegistry.full(),
        config=_config(),
        parallel_tools=False,
    )


def _approval_runtime(gateway: GatewayInterface) -> BuiltinRuntime:
    registry = ToolRegistry()
    registry.register(EchoTool())
    runtime = create_runtime(
        "builtin",
        gateway=gateway,
        tools=registry,
        config=_config(),
        parallel_tools=False,
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ASK)),
    )
    assert isinstance(runtime, BuiltinRuntime)
    return runtime


def _approval_runtime_with_spec(gateway: GatewayInterface, spec: HarnessSpec) -> BuiltinRuntime:
    registry = ToolRegistry()
    registry.register(EchoTool())
    runtime = create_runtime(
        "builtin",
        gateway=gateway,
        tools=registry,
        config=_config(),
        parallel_tools=False,
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ASK)),
        harness_spec=spec,
    )
    assert isinstance(runtime, BuiltinRuntime)
    return runtime


def test_create_runtime_builtin_returns_builtin_runtime():
    runtime = _make_runtime(ScriptedGateway([]))
    assert isinstance(runtime, BuiltinRuntime)
    assert runtime.name == "builtin"


def test_builtin_runtime_exposes_underlying_agent_loop():
    runtime = _make_runtime(ScriptedGateway([]))
    assert runtime.loop is not None
    # The wrapped loop must hold the same config we passed in
    assert runtime.loop.config.provider == "test"
    assert runtime.loop.config.model == "test-model"


@pytest.mark.asyncio
async def test_builtin_runtime_run_returns_agent_response():
    gateway = ScriptedGateway([GatewayResponse(content="hi there")])
    runtime = _make_runtime(gateway)

    response = await runtime.run("hello")

    assert response.content == "hi there"
    assert response.stopped_reason == "complete"
    assert response.error is None


@pytest.mark.asyncio
async def test_builtin_runtime_streaming_yields_chunks():
    gateway = ScriptedGateway([])
    runtime = _make_runtime(gateway)

    chunks: list[str] = []
    async for chunk in runtime.run_streaming("hello"):
        chunks.append(chunk)

    # ScriptedGateway emits "hello" + " world"
    joined = "".join(chunks)
    assert "hello" in joined and "world" in joined


@pytest.mark.asyncio
async def test_builtin_harness_stream_includes_systemone_tool_decision(monkeypatch):
    monkeypatch.setenv("SUPERQODE_SYSTEMONE", "stub")
    monkeypatch.delenv("SUPERQODE_SYSTEMONE_MODE", raising=False)
    client = StubSystemOneClient()
    observed = []
    runtime = create_runtime(
        "builtin",
        gateway=ScriptedGateway([]),
        tools=ToolRegistry.empty(),
        config=AgentConfig(
            provider="test",
            model="test-model",
            systemone=SystemOneSpec(enabled=True, mode="shadow"),
        ),
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ALLOW)),
        systemone_client=client,
        on_systemone=observed.append,
    )
    original_callback = runtime.loop.on_systemone

    async def stream(prompt, *, images=None):
        assert (
            await runtime.loop._check_tool_permission("read_file", {"path": "shipping.py"}) is None
        )
        yield "done"

    monkeypatch.setattr(runtime.loop, "run_streaming", stream)
    events = [event async for event in runtime.run_harness_events("Read shipping.py")]

    assert [event.type for event in events] == [
        "model_request",
        "systemone.decision",
        "model_delta",
    ]
    assert len(client.calls) == 1
    assert observed == [events[1].data]
    assert events[1].data["tool"] == "read_file"
    assert events[1].data["mode"] == "shadow"
    assert events[1].data["evaluation"]["status"] == "success"
    assert runtime.loop.on_systemone is original_callback


@pytest.mark.asyncio
async def test_web_search_streams_before_the_search_returns(monkeypatch):
    runtime = create_runtime(
        "builtin",
        gateway=ScriptedGateway([]),
        tools=ToolRegistry.empty(),
        config=AgentConfig(provider="test", model="test-model"),
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ALLOW)),
    )
    monkeypatch.setattr(
        "superqode.runtime.tool_events.announced_web_search_provider",
        lambda: "exa",
    )
    release = asyncio.Event()

    async def stream(prompt, *, images=None):
        runtime.loop.on_tool_call("web_search", {"query": "superqode docs"})
        await release.wait()
        runtime.loop.on_tool_result(
            "web_search",
            ToolResult(
                success=True,
                output="hits",
                metadata={"provider": "exa", "query": "superqode docs"},
            ),
        )
        yield "answer"

    monkeypatch.setattr(runtime.loop, "run_streaming", stream)
    events = runtime.run_harness_events("search the web")
    assert (await events.__anext__()).type == "model_request"
    tool_call = await asyncio.wait_for(events.__anext__(), timeout=1)
    assert release.is_set() is False
    assert tool_call.type == "tool_call"
    assert tool_call.data["tool_name"] == "web_search"
    assert tool_call.data["arguments"]["query"] == "superqode docs"
    assert tool_call.data["metadata"]["provider"] == "exa"
    release.set()
    tool_result = await asyncio.wait_for(events.__anext__(), timeout=1)
    assert tool_result.type == "tool_result"
    assert tool_result.data["metadata"]["provider"] == "exa"
    assert (await asyncio.wait_for(events.__anext__(), timeout=1)).type == "model_delta"
    await events.aclose()


def test_builtin_runtime_cancel_propagates_to_loop():
    runtime = _make_runtime(ScriptedGateway([]))
    runtime.cancel()
    assert runtime.loop._cancelled is True
    runtime.reset_cancellation()
    assert runtime.loop._cancelled is False


@pytest.mark.asyncio
async def test_builtin_runtime_pauses_and_approves_tool_call():
    gateway = ScriptedGateway(
        [
            GatewayResponse(
                content="",
                tool_calls=[
                    {
                        "id": "call-1",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text": "approved"}',
                        },
                    }
                ],
            )
        ]
    )
    runtime = _approval_runtime(gateway)

    response = await runtime.run("use echo")

    assert response.stopped_reason == "needs_approval"
    assert [
        {k: item[k] for k in ("index", "tool_name", "arguments", "tool_call_id")}
        for item in runtime.get_pending_approvals()
    ] == [
        {
            "index": 0,
            "tool_name": "echo",
            "arguments": {"text": "approved"},
            "tool_call_id": "call-1",
        }
    ]

    resumed = await runtime.approve_and_resume()

    # The tool output goes back to the model, which then answers. The scripted
    # gateway answers "done" once its script runs out.
    assert resumed.stopped_reason == "complete"
    assert resumed.content == "done"
    assert runtime.get_pending_approvals() == []


@pytest.mark.asyncio
async def test_builtin_runtime_rejects_pending_tool_call():
    gateway = ScriptedGateway(
        [
            GatewayResponse(
                content="",
                tool_calls=[
                    {
                        "id": "call-1",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text": "blocked"}',
                        },
                    }
                ],
            )
        ]
    )
    runtime = _approval_runtime(gateway)

    response = await runtime.run("use echo")
    resumed = await runtime.reject_and_resume(message="not allowed")

    assert response.stopped_reason == "needs_approval"
    assert resumed.content == "not allowed"
    assert runtime.get_pending_approvals() == []


@pytest.mark.asyncio
async def test_builtin_runtime_approve_always_persists_permission_rule(tmp_path):
    spec = HarnessSpec(name="h", context=ContextSpec(session_storage=str(tmp_path)))
    gateway = ScriptedGateway(
        [
            GatewayResponse(
                content="",
                tool_calls=[
                    {
                        "id": "call-1",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text": "approved"}',
                        },
                    }
                ],
            )
        ]
    )
    runtime = _approval_runtime_with_spec(gateway, spec)

    response = await runtime.run("use echo")
    resumed = await runtime.approve_and_resume(always=True)

    assert response.stopped_reason == "needs_approval"
    assert resumed.stopped_reason == "complete"
    rules = load_approval_memory_rules(spec)
    assert len(rules) == 1
    assert rules[0].tool == "echo"
    assert rules[0].action == "allow"


@pytest.mark.asyncio
async def test_builtin_runtime_reject_always_persists_permission_rule(tmp_path):
    spec = HarnessSpec(name="h", context=ContextSpec(session_storage=str(tmp_path)))
    gateway = ScriptedGateway(
        [
            GatewayResponse(
                content="",
                tool_calls=[
                    {
                        "id": "call-1",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text": "blocked"}',
                        },
                    }
                ],
            )
        ]
    )
    runtime = _approval_runtime_with_spec(gateway, spec)

    response = await runtime.run("use echo")
    resumed = await runtime.reject_and_resume(always=True)

    assert response.stopped_reason == "needs_approval"
    assert resumed.stopped_reason == "complete"
    rules = load_approval_memory_rules(spec)
    assert len(rules) == 1
    assert rules[0].tool == "echo"
    assert rules[0].action == "deny"
