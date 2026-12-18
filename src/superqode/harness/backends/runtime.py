"""Harness backend that delegates to SuperQode's existing runtime registry."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path

from ...agent.loop import AgentConfig
from ...providers.gateway.litellm_gateway import LiteLLMGateway
from ...providers.gateway.synthetic import PassthroughGateway, SilentGateway
from ...runtime import create_runtime
from ...tools.base import ToolResult
from ...tools.base import ToolRegistry
from ...tools.permissions import PermissionManager
from ..compiler import compile_to_headless_profile
from ..events import HarnessEvent, observe_backend
from ...runtime.tool_events import identity_fields
from ..mcp_bridge import HarnessMCPRuntime, create_harness_mcp_runtime
from ..model_policy import EffectiveModelPolicy, resolve_harness_model_policy
from ..sandbox import apply_backend_permissions
from ..silicon import check_failure, render_checks, run_checks
from ..spec import HarnessFlavor, HarnessSpec
from .base import HarnessBackendCapabilities, HarnessBackendRequest, HarnessBackendResult


class _RuntimeEvents(list):
    """Forward fresh observations before returning the buffered backend result."""

    def __init__(self, request):
        super().__init__()
        self.request = request

    def append(self, event):
        super().append(event)
        observe_backend(self.request, event)


class RuntimeHarnessBackend:
    """Adapter from HarnessBackend to the current AgentRuntime protocol."""

    def __init__(self, runtime_name: str) -> None:
        self.runtime_name = runtime_name
        self.name = runtime_name
        self.capabilities = _runtime_capabilities(runtime_name)

    async def run(self, request: HarnessBackendRequest) -> HarnessBackendResult:
        runtime_events = _RuntimeEvents(request)
        mcp_runtime = await create_harness_mcp_runtime(request.spec, cwd=request.working_directory)
        keep_mcp_runtime = False
        runtime_obj = None
        try:
            runtime_name, runtime_obj = _create_runtime_for_request(
                request,
                self.runtime_name,
                event_sink=runtime_events,
                mcp_runtime=mcp_runtime,
            )
            if runtime_name == "builtin" and hasattr(runtime_obj, "loop"):
                runtime_obj.loop.on_execution_event = lambda kind, data: runtime_events.append(
                    HarnessEvent(type=kind, data=data)
                )
            if observer := getattr(self, "_runtime_observer", None):
                observer(runtime_obj)
            runtime_events.insert(
                0,
                HarnessEvent(
                    type="model_request",
                    data={
                        "runtime": runtime_name,
                        **({"mcp_tools": len(mcp_runtime.tools)} if mcp_runtime.tools else {}),
                    },
                ),
            )
            _append_mcp_events(runtime_events, mcp_runtime)
            response = await runtime_obj.run(
                request.prompt, **({"images": request.images} if request.images else {})
            )
            if response.stopped_reason == "complete" and not response.error:
                checks = await run_checks(request.spec, request.working_directory)
                if checks:
                    runtime_events.extend(
                        HarnessEvent(type="check_result", data=row) for row in checks
                    )
                    response.content += render_checks(checks)
                    if failure := check_failure(request.spec, checks):
                        response.stopped_reason = "error"
                        response.error = failure
            runtime_events.append(
                HarnessEvent(
                    type="model_result",
                    data={
                        "stopped_reason": response.stopped_reason,
                        "tool_calls_made": response.tool_calls_made,
                        "iterations": response.iterations,
                        "rubric_result": getattr(response, "rubric_result", None),
                        **({"error": response.error} if response.error else {}),
                    },
                )
            )
            pending_approvals = _pending_approvals(runtime_obj)
            keep_mcp_runtime = bool(pending_approvals)
            if keep_mcp_runtime and getattr(runtime_obj, "name", "") == "builtin":
                if hasattr(runtime_obj, "suspend_tools"):
                    await runtime_obj.suspend_tools()
                if hasattr(runtime_obj, "attach_cleanup"):
                    runtime_obj.attach_cleanup(mcp_runtime.close)
            return HarnessBackendResult(
                response=response,
                backend=self.name,
                runtime=runtime_name,
                metadata={
                    **({"events": runtime_events} if runtime_events else {}),
                    **({"pending_approvals": pending_approvals} if pending_approvals else {}),
                    **({"pending_runtime": runtime_obj} if pending_approvals else {}),
                },
            )
        finally:
            if not keep_mcp_runtime:
                try:
                    rt_name = getattr(runtime_obj, "name", "")
                    if rt_name == "codex-cli":
                        await runtime_obj.aclose()
                    elif rt_name == "builtin" and hasattr(runtime_obj, "aclose"):
                        try:
                            await runtime_obj.aclose()
                        except Exception:
                            pass
                finally:
                    await mcp_runtime.close()

    async def stream(self, request: HarnessBackendRequest) -> AsyncIterator[HarnessEvent]:
        """Stream normalized harness delta events from the wrapped runtime."""
        mcp_runtime = await create_harness_mcp_runtime(request.spec, cwd=request.working_directory)
        keep_mcp_runtime = False
        runtime_obj = None
        try:
            _runtime_name, runtime_obj = _create_runtime_for_request(
                request,
                self.runtime_name,
                mcp_runtime=mcp_runtime,
            )
            if observer := getattr(self, "_runtime_observer", None):
                observer(runtime_obj)
            for event in _mcp_events(mcp_runtime):
                yield HarnessEvent(
                    type=event.type,
                    data=event.data,
                    timestamp=event.timestamp,
                    session_id=request.session_id,
                    run_id=event.run_id,
                )
            completed = False
            final_result = None
            if hasattr(runtime_obj, "run_harness_events"):
                async for event in runtime_obj.run_harness_events(
                    request.prompt, **({"images": request.images} if request.images else {})
                ):
                    if event.type == "model_result":
                        completed = event.data.get(
                            "stopped_reason"
                        ) == "complete" and not event.data.get("error")
                    normalized = replace(event, session_id=request.session_id)
                    if (
                        event.type == "model_result"
                        and completed
                        and request.spec.checks.fail_on_error
                    ):
                        final_result = normalized
                    else:
                        yield normalized
            else:
                async for chunk in runtime_obj.run_streaming(
                    request.prompt, **({"images": request.images} if request.images else {})
                ):
                    if chunk:
                        yield HarnessEvent(
                            type="delta",
                            data={"text": chunk},
                            session_id=request.session_id,
                        )
            pending_approvals = _pending_approvals(runtime_obj)
            keep_mcp_runtime = bool(pending_approvals)
            if keep_mcp_runtime and getattr(runtime_obj, "name", "") == "builtin":
                if hasattr(runtime_obj, "suspend_tools"):
                    await runtime_obj.suspend_tools()
                if hasattr(runtime_obj, "attach_cleanup"):
                    runtime_obj.attach_cleanup(mcp_runtime.close)
            if pending_approvals:
                yield HarnessEvent(
                    type="approval_required",
                    data={
                        "backend": self.name,
                        "runtime": request.runtime or self.runtime_name,
                        "pending_approvals": pending_approvals,
                        "pending_runtime": runtime_obj,
                    },
                    session_id=request.session_id,
                )
            checks = []
            if completed and not pending_approvals:
                checks = await run_checks(request.spec, request.working_directory)
                if checks:
                    for row in checks:
                        yield HarnessEvent(
                            type="check_result", data=row, session_id=request.session_id
                        )
                    yield HarnessEvent(
                        type="model_delta",
                        data={"text": render_checks(checks)},
                        session_id=request.session_id,
                    )
            if final_result:
                failure = check_failure(request.spec, checks)
                yield (
                    replace(
                        final_result,
                        data={**final_result.data, "stopped_reason": "error", "error": failure},
                    )
                    if failure
                    else final_result
                )
            yield HarnessEvent(
                type="end",
                data={"backend": self.name, "runtime": request.runtime or self.runtime_name},
                session_id=request.session_id,
            )
        finally:
            if not keep_mcp_runtime:
                try:
                    rt_name = getattr(runtime_obj, "name", "")
                    if rt_name == "codex-cli":
                        await runtime_obj.aclose()
                    elif rt_name == "builtin" and hasattr(runtime_obj, "aclose"):
                        try:
                            await runtime_obj.aclose()
                        except Exception:
                            pass
                finally:
                    await mcp_runtime.close()


class ADKHarnessBackend(RuntimeHarnessBackend):
    """First-class harness adapter name for Google ADK."""

    def __init__(self) -> None:
        super().__init__("adk")


class OpenAIAgentsHarnessBackend(RuntimeHarnessBackend):
    """First-class harness adapter name for OpenAI Agents SDK."""

    def __init__(self) -> None:
        super().__init__("openai-agents")


class CodexSDKHarnessBackend(RuntimeHarnessBackend):
    """First-class harness adapter name for OpenAI Codex Python SDK."""

    def __init__(self) -> None:
        super().__init__("codex-sdk")


class CopilotSDKHarnessBackend(RuntimeHarnessBackend):
    """First-class harness adapter for the official GitHub Copilot SDK."""

    def __init__(self) -> None:
        super().__init__("copilot-sdk")


class ClaudeAgentSDKHarnessBackend(RuntimeHarnessBackend):
    """First-class harness adapter name for the Anthropic Claude Agent SDK."""

    def __init__(self) -> None:
        super().__init__("claude-agent-sdk")


def _runtime_capabilities(runtime_name: str) -> HarnessBackendCapabilities:
    if runtime_name == "codex-cli":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=False,
            supports_streaming=True,
            supports_approvals=False,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=False,
            supports_workflow_children=True,
            event_detail="rich",
            notes=(
                "Installed Codex CLI with native async stdio. Codex owns tools and MCP configuration. "
                "Interactive approvals use SuperQode prompts; harness pause/resume approvals are not exposed. "
                "Read-only sandboxing does not disable Codex tools.",
            ),
        )
    if runtime_name == "copilot-sdk":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=False,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=False,
            supports_workflow_children=True,
            event_detail="rich",
            notes=(
                "Official GitHub Copilot SDK runtime. GitHub Copilot owns the "
                "inner agent loop; SuperQode bridges HarnessSpec context, "
                "permissions, normalized events, evaluation, and sessions.",
            ),
        )
    if runtime_name == "claude-agent-sdk":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=False,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=False,
            supports_workflow_children=True,
            event_detail="rich",
            notes=(
                "Anthropic Claude Agent SDK runtime (API key via ANTHROPIC_API_KEY). "
                "TUI approval callbacks are bridged via can_use_tool; MCP and slash "
                "commands resolve through the local Claude Code configuration.",
            ),
        )
    if runtime_name == "codex-sdk":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=False,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=False,
            supports_workflow_children=True,
            event_detail="rich",
            notes=(
                "Official Codex SDK runtime. TUI approval callbacks are bridged "
                "through SuperQode's inline prompt; harness pause/resume approvals "
                "are not exposed. MCP servers are resolved by the local Codex "
                "configuration.",
            ),
        )
    if runtime_name == "openai-agents":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=True,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=True,
            supports_workflow_children=True,
            event_detail="rich",
            notes=("OpenAI Agents approval pauses surface through HarnessKernel.",),
        )
    if runtime_name == "adk":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=False,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=False,
            supports_typed_output=True,
            supports_workflow_children=True,
            event_detail="rich",
            notes=("Google ADK uses SuperQode tool and permission bridging.",),
        )
    if runtime_name == "pydanticai":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=True,
            supports_sandbox=False,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=True,
            supports_workflow_children=True,
            event_detail="rich",
            notes=("PydanticAI uses SuperQode JSON-schema tool bridging.",),
        )
    if runtime_name == "builtin":
        return HarnessBackendCapabilities(
            backend=runtime_name,
            supports_coding=True,
            supports_no_tool=True,
            supports_streaming=True,
            supports_approvals=True,
            supports_sandbox=True,
            supports_shell=True,
            supports_mcp=True,
            supports_typed_output=True,
            supports_workflow_children=True,
            event_detail="rich",
            notes=("Builtin runtime pauses ASK-permission tool calls through HarnessKernel.",),
        )
    return HarnessBackendCapabilities(
        backend=runtime_name,
        supports_coding=True,
        supports_no_tool=True,
        supports_streaming=True,
        supports_approvals=False,
        supports_sandbox=True,
        supports_shell=True,
        supports_mcp=True,
        supports_typed_output=True,
        supports_workflow_children=True,
        event_detail="rich",
        notes=("Native runtime is the canonical SuperQode harness path.",),
    )


def _create_runtime_for_request(
    request: HarnessBackendRequest,
    default_runtime_name: str,
    *,
    event_sink: list[HarnessEvent] | None = None,
    mcp_runtime: HarnessMCPRuntime | None = None,
):
    profile = compile_to_headless_profile(request.spec)
    model_policy = resolve_harness_model_policy(
        request.spec,
        provider=request.provider,
        model=request.model,
    )
    runtime_name = request.runtime or default_runtime_name
    from ...agent.loop_policy import core_loop_policy, workbench_loop_policy

    is_core = model_policy.profile in {"core", "apple-local", "silicon"}
    session_storage = Path(request.spec.context.session_storage).expanduser()
    if not session_storage.is_absolute():
        session_storage = request.working_directory / session_storage
    config = AgentConfig(
        provider=request.provider,
        model=request.model,
        system_prompt_level=request.system_level or model_policy.system_level,
        working_directory=request.working_directory,
        job_description=profile.job_description,
        plan_mode=profile.name == "plan",
        tools_enabled=request.spec.flavor != HarnessFlavor.NO_TOOL,
        max_iterations=_max_iterations_for_request(request, model_policy),
        max_tokens=_optional_positive_int(request.metadata.get("agent_max_tokens"))
        or _env_positive_int("SUPERQODE_MAX_OUTPUT_TOKENS", "HLB_MAX_OUTPUT_TOKENS"),
        context_window=_optional_positive_int(request.metadata.get("agent_context_window"))
        or _env_positive_int("SUPERQODE_CONTEXT_WINDOW", "HLB_CONTEXT_WINDOW")
        or request.spec.model_policy.context_window
        or 0,
        enable_summarization=request.metadata.get("enable_summarization") is True
        or _env_flag("SUPERQODE_ENABLE_SUMMARIZATION"),
        temperature=model_policy.temperature,
        reasoning_effort=model_policy.reasoning
        or _env_text("SUPERQODE_REASONING_EFFORT", "HLB_REASONING_EFFORT"),
        enable_session_storage=True,
        session_storage_dir=str(session_storage.resolve()),
        session_id=request.session_id,
        session_history_limit=model_policy.session_history_limit,
        tool_call_format=model_policy.tool_call_format,
        harness_store=request.metadata.get("_harness_store"),
        harness_spec=request.spec,
        harness_run_id=str(request.metadata.get("_harness_run_id") or ""),
        harness_root_run_id=str(request.metadata.get("_harness_root_run_id") or ""),
        harness_runtime=runtime_name,
        harness_sandbox_backend=request.sandbox_backend,
        harness_delegation_depth=int(request.metadata.get("delegation_depth") or 0),
        loop_policy=core_loop_policy() if is_core else workbench_loop_policy(),
        harness_id=request.spec.name,
        harness_source=str(request.metadata.get("harness_source") or "spec"),
        harness_digest=str(request.metadata.get("harness_digest") or ""),
        tool_contract_version=(
            "silicon-v1"
            if model_policy.profile == "silicon"
            else "core-tools-v1"
            if is_core
            else "workbench-v1"
        ),
    )
    callbacks = {}
    hook_kwargs = {}
    if event_sink is not None and runtime_name in {"adk", "openai-agents", "pydanticai"}:
        observed = _builtin_event_callbacks(event_sink)
        callbacks = {key: observed[key] for key in ("on_tool_call", "on_tool_result")}
    if runtime_name == "builtin":
        if event_sink is not None:
            callbacks = _builtin_event_callbacks(event_sink)
        # Build the lifecycle hook registry from the HarnessSpec: declared
        # handler rules (deny/allow/modify) plus store forwarders that persist
        # new lifecycle events through the kernel's event_sink.
        from ..hooks import build_hook_registry

        registry, _hook_errors = build_hook_registry(
            request.spec,
            event_sink=event_sink,
            session_id=request.session_id,
        )
        hook_kwargs = {"hooks": registry}

    tools = _tool_registry_for_request(request, profile, model_policy)
    workbench_code_mode_kwargs: dict = {}
    wb_code_mode = None
    if runtime_name == "builtin":
        from ...tools.workbench_code_mode import (
            WorkbenchRunCodeTool,
            is_workbench_code_mode_enabled,
        )

        if (
            is_workbench_code_mode_enabled(request.spec, model_policy)
            and tools.get("run_code") is None
        ):
            wb_code_mode = WorkbenchRunCodeTool(
                tool_registry=tools,
                working_directory=request.working_directory,
                mcp_runtime=mcp_runtime if (mcp_runtime and mcp_runtime.available) else None,
            )
            tools.register(wb_code_mode)
            workbench_code_mode_kwargs = {
                "extra_system_instructions": wb_code_mode.prompt_catalog(),
                "suppress_raw_mcp_tools": wb_code_mode.has_mcp_tools,
                **(
                    {"mcp_targets": wb_code_mode.mcp_target_map}
                    if wb_code_mode.has_mcp_tools
                    else {}
                ),
            }
    if (
        wb_code_mode is None
        and config.loop_policy.mcp
        and mcp_runtime
        and mcp_runtime.available
        and tools.get("mcp_code_mode") is None
    ):
        from ...mcp.code_mode import MCPCodeModeTool

        tools.register(MCPCodeModeTool(mcp_runtime))
    if model_policy.profile == "silicon" and mcp_runtime and mcp_runtime.silicon_allowlist:
        from ...tools.silicon import SiliconCodeExecute, SiliconExecute, SiliconSearch

        if tools.get("search"):
            tools.register(SiliconSearch(mcp_runtime))
        if tools.get("execute"):
            execute = (
                SiliconCodeExecute
                if request.spec.runtime.config.get("silicon_mcp_code") is True
                else SiliconExecute
            )
            tools.register(execute(mcp_runtime))
    if request.provider in {"apple-foundation", "swift-mlx"}:
        from ...local.apple_contract import tool_definitions
        from ...providers.gateway.base import ToolDefinition

        tool_definitions(
            [ToolDefinition(tool.name, tool.description, tool.parameters) for tool in tools.list()]
            + (mcp_runtime.tools if mcp_runtime else [])
        )
    gateway = _gateway_for_request(request.provider, request.model)
    return runtime_name, create_runtime(
        runtime_name,
        gateway=gateway,
        tools=tools,
        config=config,
        harness_spec=request.spec,
        # AgentLoop already restricts parallel execution to read-only tool batches
        # (mutating / approval-gated tools always serialize), so honour the
        # resolved model policy across all approval profiles.
        parallel_tools=model_policy.parallel_tools,
        **(
            {
                "mcp_executor": mcp_runtime.execute,
                "mcp_tools": mcp_runtime.tools,
            }
            if mcp_runtime and mcp_runtime.available
            else {}
        ),
        **workbench_code_mode_kwargs,
        **callbacks,
        **hook_kwargs,
        permission_manager=PermissionManager(
            apply_backend_permissions(profile.permissions, request.sandbox_backend)
        ),
    )


def _gateway_for_request(provider: str, model: str):
    """Select the deterministic fixture gateway without weakening normal routing."""
    if provider.strip().lower() != "synthetic":
        return LiteLLMGateway()
    fixture = model.strip().lower()
    if fixture in {"", "passthrough"}:
        return PassthroughGateway()
    if fixture == "silent":
        return SilentGateway()
    raise ValueError(
        f"Synthetic harness runs support model 'passthrough' or 'silent'; received {model!r}"
    )


def _pending_approvals(runtime_obj) -> list[dict]:
    if not hasattr(runtime_obj, "get_pending_approvals"):
        return []
    pending = runtime_obj.get_pending_approvals()
    if not pending:
        return []
    return [dict(item) for item in pending]


def _append_mcp_events(events: list[HarnessEvent], mcp_runtime: HarnessMCPRuntime) -> None:
    events.extend(_mcp_events(mcp_runtime))


def _mcp_events(mcp_runtime: HarnessMCPRuntime) -> list[HarnessEvent]:
    events: list[HarnessEvent] = []
    if mcp_runtime.tools:
        events.append(
            HarnessEvent(
                type="mcp_list_tools",
                data={"tool_count": len(mcp_runtime.tools)},
            )
        )
    for error in mcp_runtime.errors:
        events.append(HarnessEvent(type="mcp_error", data={"error": error}))
    return events


def _builtin_event_callbacks(event_sink: list[HarnessEvent]) -> dict:
    def on_tool_call(name: str, args: dict) -> None:
        event_sink.append(
            HarnessEvent(
                type="tool_call",
                data={"tool_name": name, "arguments": args, **identity_fields()},
            )
        )

    def on_tool_result(name: str, result: ToolResult) -> None:
        event_sink.append(
            HarnessEvent(
                type="tool_result",
                data={
                    "tool_name": name,
                    **identity_fields((result.metadata or {}).get("invocation_id")),
                    "success": result.success,
                    "output": result.output,
                    "error": result.error,
                    "metadata": dict(result.metadata),
                },
            )
        )

    async def on_thinking(text: str) -> None:
        if text:
            event_sink.append(HarnessEvent(type="thinking", data={"text": text}))

    return {
        "on_tool_call": on_tool_call,
        "on_tool_result": on_tool_result,
        "on_thinking": on_thinking,
        "on_systemone": lambda event: event_sink.append(
            HarnessEvent(type="systemone.decision", data=event)
        ),
    }


def _tool_registry_for_spec(
    spec: HarnessSpec,
    profile,
    model_policy: EffectiveModelPolicy,
) -> ToolRegistry:
    if spec.flavor == HarnessFlavor.NO_TOOL:
        return ToolRegistry.empty()
    registry = ToolRegistry.for_profile(model_policy.tool_profile or "coding")
    if model_policy.profile == "silicon":
        selected = spec.agents[0].tools if spec.agents else ()
        if missing := [name for name in selected if registry.get(name) is None]:
            raise ValueError("Unknown Silicon tools: " + ", ".join(missing))
        return registry.filtered(list(selected))
    if profile.tools is not None:
        return registry.filtered(profile.tools)
    return registry


def _tool_registry_for_request(
    request: HarnessBackendRequest,
    profile,
    model_policy: EffectiveModelPolicy,
) -> ToolRegistry:
    agent_tools = request.metadata.get("agent_tools")
    if agent_tools:
        return ToolRegistry.for_profile(model_policy.tool_profile or "coding").filtered(
            [str(tool) for tool in agent_tools]
        )
    return _tool_registry_for_spec(request.spec, profile, model_policy)


def _max_iterations_for_request(
    request: HarnessBackendRequest,
    model_policy: EffectiveModelPolicy,
) -> int:
    if request.metadata.get("agent_max_iterations") is not None:
        return int(request.metadata["agent_max_iterations"])
    return model_policy.max_iterations


def _optional_positive_int(value: Any) -> int | None:
    """A per-run token ceiling, or None when there is no usable one."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _env_positive_int(*names: str) -> int | None:
    """First positive integer found in the given environment variables (Harbor/HLB overrides)."""
    import os

    for name in names:
        parsed = _optional_positive_int(os.environ.get(name))
        if parsed is not None:
            return parsed
    return None


def _env_flag(name: str) -> bool:
    import os

    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _env_text(*names: str) -> str | None:
    """First non-empty environment value, for Harbor effort and similar knobs."""
    import os

    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None
