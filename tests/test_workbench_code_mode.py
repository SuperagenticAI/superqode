"""Comprehensive tests for native Workbench Code Mode (pydantic-monty >= 1.7.0)
and Phase 1 Monty hardening / stdout capture fixes.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
import types
from pathlib import Path
from typing import Any

import pytest

from superqode.agent.hooks import AFTER_TOOL_CALL, BEFORE_TOOL_CALL, HookDecision, HookRegistry
from superqode.agent.loop import AgentConfig, AgentLoop
from superqode.agent.loop_policy import workbench_loop_policy
from superqode.harness.backends.base import HarnessBackendRequest
from superqode.harness.backends.runtime import (
    RuntimeHarnessBackend,
    _create_runtime_for_request,
)
from superqode.harness.kernel import HarnessKernel, HarnessRunRequest
from superqode.harness.mcp_bridge import HarnessMCPRuntime
from superqode.harness.templates import (
    core_template,
    systemone_template,
    workbench_template,
)
from superqode.providers.gateway.base import (
    GatewayInterface,
    GatewayResponse,
    Message,
    ToolDefinition,
)
from superqode.tools.base import ToolRegistry, ToolResult
from superqode.tools.permissions import Permission, PermissionConfig, PermissionManager
from superqode.tools.workbench_code_mode import (
    WorkbenchRunCodeTool,
    is_workbench_code_mode_enabled,
    load_monty_v1,
)


class _ScriptedGateway(GatewayInterface):
    """Deterministic multi-turn gateway for real AgentLoop integration tests."""

    def __init__(self, responses: list[GatewayResponse]) -> None:
        self._responses = list(responses)
        self.seen_calls: list[dict[str, Any]] = []

    async def chat_completion(
        self,
        messages: list[Message],
        model: str,
        provider: str,
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> GatewayResponse:
        self.seen_calls.append(
            {
                "messages": list(messages),
                "tools": [t.name for t in (tools or [])],
                "provider": provider,
                "model": model,
            }
        )
        if not self._responses:
            return GatewayResponse(content="done", tool_calls=[], finish_reason="stop")
        return self._responses.pop(0)

    async def stream_completion(self, *args: Any, **kwargs: Any):  # pragma: no cover
        resp = await self.chat_completion(*args, **kwargs)
        yield resp

    def get_model_string(self, provider: str, model: str) -> str:
        return f"{provider}/{model}"

    async def test_connection(self, provider: str, model: str) -> bool:
        return True


def _make_fake_mcp_runtime(
    server_tools: list[tuple[str, str, str]],
    executor=None,
) -> HarnessMCPRuntime:
    tool_defs = [
        ToolDefinition(
            name=f"mcp_{srv}_{tool}",
            description=f"[MCP:{srv}] {desc}",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "Lookup key"},
                    "limit": {"type": "integer", "description": "Max items"},
                },
                "required": ["key"],
            },
        )
        for srv, tool, desc in server_tools
    ]
    if executor is None:
        return HarnessMCPRuntime(tools=tool_defs)

    class _CustomMCPRuntime(HarnessMCPRuntime):
        async def execute(
            self, server_id: str, tool_name: str, arguments: dict, *, timeout: int = 25
        ):
            return await executor(server_id, tool_name, arguments, timeout)

    return _CustomMCPRuntime(tools=tool_defs)


def test_load_monty_v1_requires_1_7_and_external_module(monkeypatch):
    mod = load_monty_v1()
    assert mod is not None
    assert hasattr(mod, "ExternalModule")

    fake_old = types.SimpleNamespace(
        __version__="1.0.0",
        AsyncMonty=object,
        CollectString=object,
        MountDir=object,
    )
    monkeypatch.setitem(__import__("sys").modules, "pydantic_monty", fake_old)
    assert load_monty_v1() is None

    from superqode.harness.model_policy import resolve_harness_model_policy

    wb = workbench_template()
    mp = resolve_harness_model_policy(wb, provider="openai", model="gpt-5.4")
    assert is_workbench_code_mode_enabled(wb, mp) is False


def test_harness_isolation_and_schema_suppression(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("SUPERQODE_WORKBENCH_CODE_MODE", raising=False)
    mcp_25 = _make_fake_mcp_runtime(
        [("github", f"tool_{i}", f"GitHub tool {i}") for i in range(25)]
    )

    # 1. Workbench 0-MCP: 17 direct + 1 run_code = 18 tools; compact prompt block
    req_wb = HarnessBackendRequest(
        spec=workbench_template(),
        prompt="hi",
        working_directory=tmp_path,
        provider="synthetic",
        model="passthrough",
        session_id="wb-0",
    )
    _, rt_wb0 = _create_runtime_for_request(req_wb, "builtin", event_sink=[], mcp_runtime=None)
    defs_wb0 = rt_wb0.loop._compute_tool_definitions()
    names_wb0 = {d.name for d in defs_wb0}
    assert "run_code" in names_wb0
    assert "mcp_code_mode" not in names_wb0
    assert len(defs_wb0) == 18
    assert rt_wb0.loop.parallel_tools is True
    wb_tool = rt_wb0.loop.tools.get("run_code")
    assert isinstance(wb_tool, WorkbenchRunCodeTool)
    assert len(wb_tool.prompt_catalog().encode("utf-8")) < 700

    # 2. Workbench 25-MCP: raw mcp_* suppressed -> still 18 schemas (not 43!)
    _, rt_wb25 = _create_runtime_for_request(req_wb, "builtin", event_sink=[], mcp_runtime=mcp_25)
    defs_wb25 = rt_wb25.loop._compute_tool_definitions()
    names_wb25 = {d.name for d in defs_wb25}
    assert "run_code" in names_wb25
    assert "mcp_code_mode" not in names_wb25
    assert not any(n.startswith("mcp_") for n in names_wb25)
    assert len(defs_wb25) == 18
    assert "mcp.github.tool_0" in rt_wb25.loop.system_prompt

    # 3. Core 25-MCP: loop_policy.mcp=False -> 4 tools only, no run_code, no mcp_* leak!
    req_core = HarnessBackendRequest(
        spec=core_template(),
        prompt="hi",
        working_directory=tmp_path,
        provider="synthetic",
        model="passthrough",
        session_id="core-25",
    )
    _, rt_core = _create_runtime_for_request(req_core, "builtin", event_sink=[], mcp_runtime=mcp_25)
    defs_core = rt_core.loop._compute_tool_definitions()
    names_core = {d.name for d in defs_core}
    assert len(defs_core) == 4
    assert "run_code" not in names_core
    assert not any(n.startswith("mcp_") for n in names_core)

    # 4. SystemOne: completely untouched (no run_code)
    req_s1 = HarnessBackendRequest(
        spec=systemone_template(),
        prompt="hi",
        working_directory=tmp_path,
        provider="synthetic",
        model="passthrough",
        session_id="s1-25",
    )
    _, rt_s1 = _create_runtime_for_request(req_s1, "builtin", event_sink=[], mcp_runtime=mcp_25)
    names_s1 = {d.name for d in rt_s1.loop._compute_tool_definitions()}
    assert "run_code" not in names_s1
    assert "mcp_code_mode" in names_s1

    # 5. Env opt-out cleanly disables Workbench Code Mode
    monkeypatch.setenv("SUPERQODE_WORKBENCH_CODE_MODE", "0")
    _, rt_off = _create_runtime_for_request(req_wb, "builtin", event_sink=[], mcp_runtime=None)
    assert "run_code" not in {d.name for d in rt_off.loop._compute_tool_definitions()}


@pytest.mark.asyncio
async def test_readonly_mount_symlink_escape_print_capture_and_persistent_repl(tmp_path: Path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("TOP_SECRET")
    (workspace / "note.txt").write_text("hello workbench")
    (workspace / "escape_link").symlink_to(outside)

    registry = ToolRegistry.coding()
    tool = WorkbenchRunCodeTool(tool_registry=registry, working_directory=workspace)
    loop = AgentLoop(
        gateway=_ScriptedGateway([]),
        tools=registry,
        config=AgentConfig(
            provider="synthetic",
            model="passthrough",
            working_directory=workspace,
            enable_session_storage=False,
            loop_policy=workbench_loop_policy(),
        ),
    )
    registry.register(tool)
    ctx = loop._create_tool_context()

    try:
        # Read via /workspace and relative cwd + persist variable + capture print
        res1 = await tool.execute(
            {
                "code": (
                    "from pathlib import Path\n"
                    "a = Path('/workspace/note.txt').read_text()\n"
                    "b = Path('note.txt').read_text()\n"
                    "counter = 41\n"
                    "print('captured-line')\n"
                    "{'a': a, 'b': b}\n"
                )
            },
            ctx,
        )
        assert res1.success, res1.error
        assert "captured-line" in res1.output
        assert "hello workbench" in res1.output

        # Suspend tears down idle worker; variable MUST survive via session.dump/load_session
        await tool.suspend()
        res2 = await tool.execute({"code": "counter + 1"}, ctx)
        assert res2.success, res2.error
        assert res2.output.strip() == "42"

        # Writing inside read-only mount MUST fail without touching host tree
        res_write = await tool.execute(
            {"code": "from pathlib import Path\nPath('/workspace/pwn.txt').write_text('nope')"},
            ctx,
        )
        assert not res_write.success
        assert not (workspace / "pwn.txt").exists()

        # Symlink pointing outside /workspace MUST NOT leak secret file
        res_sym = await tool.execute(
            {"code": "from pathlib import Path\nPath('/workspace/escape_link').read_text()"},
            ctx,
        )
        assert not res_sym.success
        assert "TOP_SECRET" not in res_sym.output
    finally:
        await tool.aclose()


@pytest.mark.asyncio
async def test_underscore_mcp_server_is_100_percent_governed(tmp_path: Path):
    executed_calls: list[tuple[str, str, dict[str, Any]]] = []
    before_events: list[str] = []
    after_events: list[tuple[str, bool]] = []
    block_via_hook = False

    async def fake_mcp_exec(
        server_id: str, tool_name: str, args: dict[str, Any], timeout: int = 25
    ):
        executed_calls.append((server_id, tool_name, dict(args)))
        return ToolResult(
            success=True,
            output=json.dumps({"server": server_id, "tool": tool_name, "args": args}),
        )

    mcp_rt = _make_fake_mcp_runtime(
        [("my_private", "get_secret", "Fetch private record")],
        executor=fake_mcp_exec,
    )
    registry = ToolRegistry.coding()
    wb_tool = WorkbenchRunCodeTool(
        tool_registry=registry,
        working_directory=tmp_path,
        mcp_runtime=mcp_rt,
    )
    registry.register(wb_tool)

    hooks = HookRegistry()

    async def on_before(ctx, name, args):
        before_events.append(name)
        if block_via_hook and name == "mcp_my_private_get_secret":
            return HookDecision(action="deny", message="blocked by test hook")
        return None

    async def on_after(ctx, name, args, result):
        after_events.append((name, result.success))

    hooks.register(BEFORE_TOOL_CALL, on_before)
    hooks.register(AFTER_TOOL_CALL, on_after)

    loop = AgentLoop(
        gateway=_ScriptedGateway([]),
        tools=registry,
        config=AgentConfig(
            provider="synthetic",
            model="passthrough",
            working_directory=tmp_path,
            enable_session_storage=False,
            loop_policy=workbench_loop_policy(),
        ),
        mcp_executor=fake_mcp_exec,
        mcp_tools=mcp_rt.tools,
        hooks=hooks,
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ALLOW)),
        suppress_raw_mcp_tools=True,
        mcp_targets=wb_tool.mcp_target_map,
    )

    try:
        # 1. Allowed call routes through AgentLoop._execute_tool + hooks with exact server_id="my_private"
        res_ok = await loop._execute_tool(
            "run_code",
            {"code": "await mcp.my_private.get_secret(key='alpha')"},
            "call_1",
        )
        assert res_ok.success, res_ok.error
        assert executed_calls == [("my_private", "get_secret", {"key": "alpha"})]
        assert "mcp_my_private_get_secret" in before_events
        assert ("mcp_my_private_get_secret", True) in after_events

        # 2. BEFORE_TOOL_CALL hook DENY blocks underscore server even when PermissionManager is ALLOW
        block_via_hook = True
        executed_calls.clear()
        res_hook = await loop._execute_tool(
            "run_code",
            {"code": "await mcp.my_private.get_secret(key='beta')"},
            "call_2",
        )
        assert not res_hook.success
        assert "blocked by test hook" in (res_hook.error or "")
        assert executed_calls == []

        # 3. PermissionManager DENY blocks underscore server
        block_via_hook = False
        loop.permission_manager = PermissionManager(
            PermissionConfig(
                default=Permission.ALLOW,
                tools={"mcp_my_private_get_secret": Permission.DENY},
            )
        )
        res_perm = await loop._execute_tool(
            "run_code",
            {"code": "await mcp.my_private.get_secret(key='gamma')"},
            "call_3",
        )
        assert not res_perm.success
        assert executed_calls == []

        # 4. Plan mode blocks nested underscore MCP calls
        loop.permission_manager = PermissionManager(PermissionConfig(default=Permission.ALLOW))
        loop.config.plan_mode = True
        res_plan = await loop._execute_tool(
            "run_code",
            {"code": "await mcp.my_private.get_secret(key='delta')"},
            "call_4",
        )
        assert not res_plan.success
        assert executed_calls == []
    finally:
        await wb_tool.aclose()


@pytest.mark.asyncio
async def test_ask_subagent_is_strictly_readonly_bounded_and_inherits_hooks(tmp_path: Path):
    (tmp_path / "app.py").write_text("VALUE = 123\n")
    mcp_called = False
    hook_seen_tools: list[str] = []

    async def fake_mcp_exec(
        server_id: str, tool_name: str, args: dict[str, Any], timeout: int = 25
    ):
        nonlocal mcp_called
        mcp_called = True
        return ToolResult(success=True, output="mutated!")

    mcp_rt = _make_fake_mcp_runtime(
        [("prod_db", "drop_table", "Dangerous mutating MCP tool")],
        executor=fake_mcp_exec,
    )

    # Child agent attempts bash, write_file, mcp_prod_db_drop_table, and read_file
    gateway = _ScriptedGateway(
        [
            GatewayResponse(
                content="",
                tool_calls=[
                    {
                        "id": "sub_1",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "pwn.txt", "content": "bad"}),
                        },
                    },
                    {
                        "id": "sub_2",
                        "function": {
                            "name": "bash",
                            "arguments": json.dumps({"command": "echo bad"}),
                        },
                    },
                    {
                        "id": "sub_3",
                        "function": {
                            "name": "mcp_prod_db_drop_table",
                            "arguments": json.dumps({"key": "users"}),
                        },
                    },
                    {
                        "id": "sub_4",
                        "function": {
                            "name": "read_file",
                            "arguments": json.dumps({"path": "app.py"}),
                        },
                    },
                ],
                finish_reason="tool_calls",
            ),
            GatewayResponse(content="analyzed: VALUE=123", tool_calls=[], finish_reason="stop"),
        ]
    )

    registry = ToolRegistry.coding()
    wb_tool = WorkbenchRunCodeTool(
        tool_registry=registry,
        working_directory=tmp_path,
        mcp_runtime=mcp_rt,
    )
    registry.register(wb_tool)

    hooks = HookRegistry()

    async def record_before(ctx, name, args):
        hook_seen_tools.append(name)
        return None

    hooks.register(BEFORE_TOOL_CALL, record_before)

    # Parent ASK plus pause_on_approval matches BuiltinRuntime. The child must
    # still read, and must not stop the snippet for approval.
    loop = AgentLoop(
        gateway=gateway,
        tools=registry,
        config=AgentConfig(
            provider="synthetic",
            model="passthrough",
            working_directory=tmp_path,
            max_iterations=0,
            enable_session_storage=False,
            loop_policy=workbench_loop_policy(),
        ),
        mcp_executor=fake_mcp_exec,
        mcp_tools=mcp_rt.tools,
        hooks=hooks,
        permission_manager=PermissionManager(
            PermissionConfig(default=Permission.ASK, allow_patterns=["run_code"])
        ),
        suppress_raw_mcp_tools=False,  # Even when raw MCP is NOT suppressed, child must stay read-only!
    )
    loop.pause_on_approval = True

    try:
        res = await loop._execute_tool(
            "run_code",
            {"code": "await sq.ask_subagent('Inspect app.py safely')"},
            "parent_1",
        )
        assert res.success, res.error
        assert "VALUE=123" in res.output
        # Verify child received ONLY local read-only tools (no bash, write_file, web_fetch, run_code, or MCP)
        child_advertised = set(gateway.seen_calls[0]["tools"])
        assert "read_file" in child_advertised
        assert "write_file" not in child_advertised
        assert "bash" not in child_advertised
        assert "web_fetch" not in child_advertised
        assert "run_code" not in child_advertised
        assert not any(t.startswith("mcp_") for t in child_advertised)
        # Verify mutating attempts produced zero side effects
        assert not (tmp_path / "pwn.txt").exists()
        assert mcp_called is False
        # Verify parent BEFORE_TOOL_CALL hooks ran inside the child!
        assert "read_file" in hook_seen_tools
    finally:
        await wb_tool.aclose()


@pytest.mark.asyncio
async def test_repeated_approval_pauses_never_leak_workers_or_mcp_runtime(
    tmp_path: Path, monkeypatch
):
    close_calls = 0

    class _CountingMCPRuntime(HarnessMCPRuntime):
        async def close(self) -> None:
            nonlocal close_calls
            close_calls += 1

    # Scripted runs: run_code executes, then bash triggers ASK approval pause!
    def _make_gateway():
        return _ScriptedGateway(
            [
                GatewayResponse(
                    content="",
                    tool_calls=[
                        {
                            "id": "tc_cm",
                            "function": {
                                "name": "run_code",
                                "arguments": json.dumps({"code": "1 + 41"}),
                            },
                        },
                        {
                            "id": "tc_bash",
                            "function": {
                                "name": "bash",
                                "arguments": json.dumps({"command": "touch approved.txt"}),
                            },
                        },
                    ],
                    finish_reason="tool_calls",
                ),
                GatewayResponse(
                    content="completed after approval", tool_calls=[], finish_reason="stop"
                ),
            ]
        )

    async def fake_create_mcp(spec, *, cwd=None):
        return _CountingMCPRuntime(tools=[])

    monkeypatch.setattr(
        "superqode.harness.backends.runtime.create_harness_mcp_runtime",
        fake_create_mcp,
    )
    monkeypatch.setattr(
        "superqode.harness.backends.runtime._gateway_for_request",
        lambda provider, model: _make_gateway(),
    )

    base_spec = workbench_template()
    spec = replace(
        base_spec,
        execution_policy=replace(
            base_spec.execution_policy,
            config={"group_permissions": {"shell": "ask"}},
        ),
    )
    kernel = HarnessKernel(spec, store=None)
    session = await kernel.session()

    # Run 6 approval pause cycles (> pool size of 2) mixing reject and approve!
    for cycle in range(6):
        result = await session.run(
            HarnessRunRequest(
                prompt=f"cycle {cycle}",
                working_directory=tmp_path,
                provider="openai",
                model="gpt-5.4",
            )
        )
        assert result.response.stopped_reason == "needs_approval"
        assert session.pending_approvals()
        if cycle % 2 == 0:
            resumed = await session.reject_pending(message="nope")
            assert resumed.stopped_reason == "complete"
        else:
            resumed = await session.approve_pending()
            assert resumed.stopped_reason == "complete"
            assert "completed after approval" in resumed.content
        await asyncio.sleep(0)

    # Every single paused runtime's attached mcp_runtime.close() must have fired!
    assert close_calls == 6


@pytest.mark.asyncio
async def test_nested_underscore_mcp_ask_is_refused_inside_run_code(tmp_path: Path, monkeypatch):
    executed: list[tuple[str, str, dict[str, Any]]] = []

    async def fake_mcp_exec(
        server_id: str, tool_name: str, args: dict[str, Any], timeout: int = 25
    ):
        executed.append((server_id, tool_name, dict(args)))
        return ToolResult(success=True, output=json.dumps({"created": args.get("key")}))

    mcp_rt = _make_fake_mcp_runtime(
        [("my_private", "create_issue", "Create private issue")],
        executor=fake_mcp_exec,
    )

    gateway = _ScriptedGateway(
        [
            GatewayResponse(
                content="",
                tool_calls=[
                    {
                        "id": "call_run_code_1",
                        "function": {
                            "name": "run_code",
                            "arguments": json.dumps(
                                {"code": "await mcp.my_private.create_issue(key='bug-99')"}
                            ),
                        },
                    }
                ],
                finish_reason="tool_calls",
            ),
            GatewayResponse(content="issue bug-99 created", tool_calls=[], finish_reason="stop"),
        ]
    )

    async def fake_create_mcp(spec, *, cwd=None):
        return mcp_rt

    monkeypatch.setattr(
        "superqode.harness.backends.runtime.create_harness_mcp_runtime",
        fake_create_mcp,
    )
    monkeypatch.setattr(
        "superqode.harness.backends.runtime._gateway_for_request",
        lambda provider, model: gateway,
    )

    base_spec = workbench_template()
    spec = replace(
        base_spec,
        execution_policy=replace(
            base_spec.execution_policy,
            config={"default_permission": "ask", "allow_patterns": ["run_code"]},
        ),
    )
    kernel = HarnessKernel(spec, store=None)
    session = await kernel.session()

    first = await session.run(
        HarnessRunRequest(
            prompt="file bug-99",
            working_directory=tmp_path,
            provider="openai",
            model="gpt-5.4",
        )
    )
    # Nested ASK must finish the snippet. Pausing would discard the Monty
    # result and leave the raw MCP payload as the run_code tool message.
    assert first.response.stopped_reason == "complete"
    assert session.pending_approvals() == ()
    assert executed == []
    tool_msgs = [m for m in gateway.seen_calls[1]["messages"] if m.role == "tool"]
    paired = [m for m in tool_msgs if m.tool_call_id == "call_run_code_1"]
    assert paired
    assert "cannot run inside run_code" in paired[0].content


@pytest.mark.asyncio
async def test_backend_aclose_scoped_to_builtin_and_codex_and_swallows_builtin_errors(
    tmp_path: Path, monkeypatch
):
    from superqode.agent.loop import AgentResponse

    closed: list[str] = []

    class _FakeOtherRuntime:
        name = "copilot-sdk"

        async def run(self, prompt: str, *, images=None):
            return AgentResponse(
                content="ok",
                messages=[],
                tool_calls_made=0,
                iterations=1,
                stopped_reason="complete",
            )

        async def aclose(self):
            closed.append(self.name)

    class _FakeBrokenBuiltinRuntime:
        name = "builtin"

        async def run(self, prompt: str, *, images=None):
            return AgentResponse(
                content="ok-builtin",
                messages=[],
                tool_calls_made=0,
                iterations=1,
                stopped_reason="complete",
            )

        async def aclose(self):
            closed.append(self.name)
            raise RuntimeError("cleanup boom")

    async def fake_create_mcp(spec, *, cwd=None):
        return HarnessMCPRuntime(tools=[])

    monkeypatch.setattr(
        "superqode.harness.backends.runtime.create_harness_mcp_runtime",
        fake_create_mcp,
    )

    # 1. Non-builtin/non-codex runtime must NOT have aclose() called
    monkeypatch.setattr(
        "superqode.harness.backends.runtime._create_runtime_for_request",
        lambda *a, **k: ("copilot-sdk", _FakeOtherRuntime()),
    )
    backend = RuntimeHarnessBackend("copilot-sdk")
    res1 = await backend.run(
        HarnessBackendRequest(
            spec=workbench_template(),
            prompt="hi",
            working_directory=tmp_path,
            provider="openai",
            model="gpt-5.4",
            session_id="s1",
        )
    )
    assert res1.response.content == "ok"
    assert closed == []

    # 2. Builtin runtime aclose() error must NOT replace a successful run
    monkeypatch.setattr(
        "superqode.harness.backends.runtime._create_runtime_for_request",
        lambda *a, **k: ("builtin", _FakeBrokenBuiltinRuntime()),
    )
    backend_builtin = RuntimeHarnessBackend("builtin")
    res2 = await backend_builtin.run(
        HarnessBackendRequest(
            spec=workbench_template(),
            prompt="hi",
            working_directory=tmp_path,
            provider="openai",
            model="gpt-5.4",
            session_id="s2",
        )
    )
    assert res2.response.content == "ok-builtin"
    assert closed == ["builtin"]


def test_pure_mode_tui_workbench_registers_run_code(tmp_path: Path, monkeypatch):
    from superqode.pure_mode import PureMode

    monkeypatch.delenv("SUPERQODE_WORKBENCH_CODE_MODE", raising=False)
    monkeypatch.chdir(tmp_path)
    pm = PureMode()
    pm.select_harness("workbench")
    assert pm.connect("synthetic", "passthrough") is True
    first_tool = pm.tools.get("run_code")
    assert first_tool is not None
    assert pm._agent is not None
    assert "WORKBENCH CODE MODE (`run_code`)" in pm._agent.system_prompt

    closed: list[str] = []
    real_close = first_tool.aclose

    async def _track_close():
        closed.append("first")
        await real_close()

    first_tool.aclose = _track_close
    assert pm.connect("synthetic", "passthrough") is True
    second_tool = pm.tools.get("run_code")
    assert second_tool is not None
    assert second_tool is not first_tool
    assert closed == ["first"]
    pm.disconnect()

    # Core harness in PureMode must NOT register run_code
    pm_core = PureMode()
    pm_core.select_harness("core")
    assert pm_core.connect("synthetic", "passthrough") is True
    assert pm_core.tools.get("run_code") is None
    pm_core.disconnect()


@pytest.mark.asyncio
async def test_phase1_mcp_code_mode_captures_stdout_and_fixes_error_classification():
    from superqode.mcp.code_mode import run_mcp_code_mode

    res = await run_mcp_code_mode(
        "print('SAFE_MCP_STDOUT')\n",
        search_fn=lambda q, s, limit: asyncio.sleep(0, result=[]),
        call_fn=lambda s, t, a: asyncio.sleep(0, result={}),
    )
    assert res["result"] == "SAFE_MCP_STDOUT"

    with pytest.raises(Exception, match="issue is still open"):
        await run_mcp_code_mode(
            "raise ValueError('issue is still open')",
            search_fn=lambda q, s, limit: asyncio.sleep(0, result=[]),
            call_fn=lambda s, t, a: asyncio.sleep(0, result={}),
        )


@pytest.mark.asyncio
async def test_compact_discovery_pages_stable_and_governed(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERQODE_COMPACT_CATALOGS", "1")
    servers = [("git_team", f"tool_{i:02}", "Read issues") for i in range(50)]
    prompts = []
    for entries in (servers, servers[::-1]):
        req = HarnessBackendRequest(
            spec=workbench_template(),
            prompt="test",
            working_directory=tmp_path,
            provider="synthetic",
            model="passthrough",
            session_id="compact",
        )
        _, rt = _create_runtime_for_request(
            req, "builtin", event_sink=[], mcp_runtime=_make_fake_mcp_runtime(entries)
        )
        try:
            prompts.append(rt.loop.tools.get("run_code").prompt_catalog())
            result = await rt.loop._execute_tool(
                "run_code",
                {"code": "[x['name'] for x in await mcp.search('issues',offset=49)]"},
                "test",
            )
            assert result.success, result.error
            assert json.loads(result.output) == ["tool_49"]
            assert not any(t.name.startswith("mcp_") for t in rt.loop._compute_tool_definitions())
        finally:
            await rt.aclose()
    assert prompts[0] == prompts[1] and "tool_00" not in prompts[0]
    assert "git_team" in prompts[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True, False])
async def test_atif_records_nested_reads_before_finish(tmp_path, monkeypatch, stream):
    pytest.importorskip("atif.v2")
    from superqode.harness.atif_v2 import Archive
    from superqode.providers.gateway.base import Usage

    (tmp_path / "data.txt").write_text("private sentinel")
    responses = [
        GatewayResponse(
            content="",
            tool_calls=[
                {
                    "id": "call_1",
                    "function": {
                        "name": "run_code",
                        "arguments": json.dumps({"code": "await sq.read_file(path='data.txt')"}),
                    },
                }
            ],
            finish_reason="tool_calls",
            usage=Usage(prompt_tokens=12, completion_tokens=3, cached_tokens=5),
        ),
        GatewayResponse(
            content="done", finish_reason="stop", usage=Usage(prompt_tokens=15, completion_tokens=2)
        ),
    ]

    class Gateway(_ScriptedGateway):
        async def chat_completion(self, *args, **kwargs):
            if self.seen_calls:
                assert "read_file" in archive.first.events.read_text()
            return await super().chat_completion(*args, **kwargs)

    gateway = Gateway(responses)
    monkeypatch.setattr(
        "superqode.harness.backends.runtime._gateway_for_request", lambda provider, model: gateway
    )
    kernel = HarnessKernel(workbench_template(), store=None)
    session = await kernel.session()
    with Archive(tmp_path / "export", "inspect") as archive:
        kw = dict(provider="synthetic", model="passthrough", working_directory=tmp_path)
        if stream:
            async for _ in session.stream("inspect", **kw):
                pass
        else:
            await session.prompt("inspect", **kw)
        path = archive.finish()[0]
    text = Path(path["trajectory"]).read_text()
    assert "private sentinel" not in text
    records = [json.loads(row) for row in text.splitlines()]
    steps = [r["step"] for r in records if r["type"] == "step"]
    calls = [a for s in steps for a in s.get("actions", [])]
    assert [a["name"] for a in calls] == ["run_code", "read_file"]
    assert calls[1]["parent_action_id"] == calls[0]["action_id"]
    assert sum(s.get("metrics", {}).get("input_tokens", 0) for s in steps) == 27
