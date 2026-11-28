"""Headless SuperQode runner for scripting and CI."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .agent.loop import AgentConfig, AgentResponse
from .agent.loop_policy import core_loop_policy, workbench_loop_policy
from .runtime import create_runtime, resolve_runtime_name
from .runtime.errors import HeadlessSetupError
from .agent.session_manager import SessionManager, SessionMessage, SessionMetadata
from .agent.system_prompts import SystemPromptLevel
from .providers.gateway.litellm_gateway import LiteLLMGateway
from .sandbox import apply_backend_permissions
from .tools.base import ToolRegistry
from .tools.permissions import Permission, PermissionConfig, PermissionManager, ToolGroup


def _env_flag(name: str, default: bool = False) -> bool:
    import os

    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class HarnessProfile:
    """A built-in harness profile."""

    name: str
    description: str
    system_level: SystemPromptLevel
    tools: Optional[List[str]]
    permissions: PermissionConfig
    job_description: str = ""


READ_ONLY_TOOLS = [
    "read_file",
    "list_directory",
    "grep",
    "glob",
    "repo_search",
    "code_search",
    "diagnostics",
    "todo_read",
]


def get_harness_profiles() -> Dict[str, HarnessProfile]:
    """Return built-in profiles for common harness modes."""
    read_only_permissions = PermissionConfig(
        default=Permission.DENY,
        groups={
            ToolGroup.READ: Permission.ALLOW,
            ToolGroup.SEARCH: Permission.ALLOW,
            ToolGroup.DIAGNOSTICS: Permission.ALLOW,
        },
        tools={
            "todo_read": Permission.ALLOW,
        },
    )

    build_permissions = PermissionConfig(default=Permission.ALLOW)

    plan_permissions = PermissionConfig(
        default=Permission.DENY,
        groups={
            ToolGroup.READ: Permission.ALLOW,
            ToolGroup.SEARCH: Permission.ALLOW,
            ToolGroup.DIAGNOSTICS: Permission.ALLOW,
            ToolGroup.SHELL: Permission.ASK,
        },
        tools={
            "todo_read": Permission.ALLOW,
        },
    )

    return {
        "core": HarnessProfile(
            name="core",
            description="Lean native coding harness with four model-facing tools.",
            system_level=SystemPromptLevel.CORE,
            tools=["read", "write", "edit", "bash"],
            permissions=build_permissions,
        ),
        "workbench": HarnessProfile(
            name="workbench",
            description="Feature-rich native coding harness.",
            system_level=SystemPromptLevel.FULL,
            tools=None,
            permissions=build_permissions,
        ),
        "no-tool": HarnessProfile(
            name="no-tool",
            description="Model-only reasoning profile with no tools or repository access.",
            system_level=SystemPromptLevel.NO_TOOL,
            tools=[],
            permissions=PermissionConfig(default=Permission.DENY),
        ),
        "build": HarnessProfile(
            name="build",
            description="Full-access coding profile for implementation work.",
            system_level=SystemPromptLevel.FULL,
            tools=None,
            permissions=build_permissions,
        ),
        "plan": HarnessProfile(
            name="plan",
            description="Read-only planning profile; shell requires approval and is denied headlessly.",
            system_level=SystemPromptLevel.STANDARD,
            tools=[*READ_ONLY_TOOLS, "bash"],
            permissions=plan_permissions,
            job_description=(
                "Analyze the project and produce a concrete implementation plan. "
                "Do not edit files or make changes."
            ),
        ),
        "review": HarnessProfile(
            name="review",
            description="Read-only review profile for bug, risk, and design review.",
            system_level=SystemPromptLevel.FULL,
            tools=READ_ONLY_TOOLS,
            permissions=read_only_permissions,
            job_description=(
                "Review the codebase for correctness, security, maintainability, and missing tests. "
                "Return prioritized findings with file references."
            ),
        ),
    }


def create_tool_registry(profile: HarnessProfile, *, extensions=None) -> ToolRegistry:
    """Create a tool registry for a profile."""
    if profile.name == "core":
        registry = ToolRegistry.core()
    elif profile.name == "workbench":
        registry = ToolRegistry.coding()
    else:
        registry = ToolRegistry.full()
        if profile.tools is not None:
            registry = registry.filtered(profile.tools)
    if extensions is not None and profile.name != "no-tool":
        extensions.apply_tools(registry)
    return registry


async def run_headless(
    prompt: str,
    provider: str,
    model: str,
    profile_name: str = "core",
    working_directory: Optional[Path] = None,
    system_level: Optional[SystemPromptLevel] = None,
    session_id: Optional[str] = None,
    fork_from: Optional[str] = None,
    sandbox_backend: str = "local",
    runtime: Optional[str] = None,
    output_schema: Optional[Path] = None,
    rubric: Optional[str] = None,
    billing_requested: str = "agent-managed",
    on_event: Callable[[str, dict], None] | None = None,
    approval_mode: str | None = None,
    reasoning_effort: str | None = None,
) -> AgentResponse:
    """Run a single non-interactive SuperQode request.

    ``output_schema`` pins the final answer to a JSON Schema: the schema is
    embedded in the prompt, the final message is parsed and validated, and
    one corrective retry runs on failure. The outcome lands on
    ``response.structured_output`` / ``response.schema_errors``.

    ``rubric`` enables self-grading: a grader call judges the answer against
    the rubric and "needs_revision" feedback re-enters the loop.
    """
    aliases = {"minimal": "core", "coding": "workbench", "native": "workbench"}
    profile_name = aliases.get(profile_name, profile_name)
    profiles = get_harness_profiles()
    custom_harness = None
    if profile_name not in profiles:
        from .harness import resolve_harness

        try:
            custom_harness = resolve_harness(profile_name, root=working_directory or Path.cwd())
        except (FileNotFoundError, ValueError) as exc:
            valid = ", ".join(sorted(profiles))
            raise HeadlessSetupError(
                f"Unknown harness or profile '{profile_name}'. Built-in profiles: {valid}"
            ) from exc

        if custom_harness is not None and custom_harness.spec.metadata.get("pure_permissions"):
            # A harness with no approvals, no sandbox and no network policy is
            # safe interactively because a person is watching and can stop it.
            # Headless has nobody watching, so it has to be asked for twice.
            if os.environ.get("SUPERQODE_PURE_PERMISSIONS_HEADLESS", "").strip().lower() not in (
                "1",
                "true",
                "yes",
            ):
                raise HeadlessSetupError(
                    f"Harness '{custom_harness.id}' runs tools with the permissions of this "
                    "process: no approval prompts, no sandbox, no network policy. Running it "
                    "unattended needs an explicit opt in. Set "
                    "SUPERQODE_PURE_PERMISSIONS_HEADLESS=1 to allow it, ideally inside a "
                    "container, or use --harness core for the policy stack."
                )

    schema: Optional[Dict[str, Any]] = None
    if output_schema is not None:
        from .agent.structured_output import load_schema, schema_instruction

        schema = load_schema(Path(output_schema))
        prompt = prompt + schema_instruction(schema)

    profile = profiles.get(profile_name)
    requested_working_directory = working_directory or Path.cwd()
    storage_dir = str((requested_working_directory / ".superqode" / "sessions").resolve())
    active_working_directory = requested_working_directory
    worktree_info = None
    runtime_name = resolve_runtime_name(cli=runtime)
    backend_fork_from = None

    if fork_from:
        fork_from = resolve_session_id(fork_from, storage_dir)
        if custom_harness is not None or runtime_name not in {"builtin", "codex-cli"}:
            raise HeadlessSetupError(
                "Headless --fork supports native SuperQode and Codex CLI sessions. Use the selected harness or runtime's own fork command for this session."
            )
        if runtime_name == "codex-cli":
            backend_fork_from = fork_from
            session_id = None
        else:
            manager = SessionManager(storage_dir=storage_dir)
            fork_id = session_id or f"{fork_from}-fork-{uuid.uuid4().hex[:8]}"
            manager.start_session(session_id=fork_from)
            session_id = manager.fork_current_session(fork_id)

    if sandbox_backend == "git-worktree":
        from .workspace.worktree import GitWorktreeManager

        worktree_session_id = session_id or f"headless-{uuid.uuid4().hex[:8]}"
        manager = GitWorktreeManager(requested_working_directory)
        worktree_info = await manager.create_qe_worktree(
            session_id=worktree_session_id,
            copy_uncommitted=True,
            keep_gitignored=True,
        )
        active_working_directory = worktree_info.path
        storage_dir = str((requested_working_directory / ".superqode" / "sessions").resolve())
        session_id = session_id or worktree_session_id

    if custom_harness is not None:
        if approval_mode is not None:
            raise HeadlessSetupError(
                "Custom harnesses own their permission policy. Set permissions in the harness spec; --approval-mode applies to native profiles."
            )
        from dataclasses import replace as _replace
        from .harness import create_harness_store, init_harness

        spec = custom_harness.spec
        effort = (
            (reasoning_effort or os.environ.get("SUPERQODE_REASONING_EFFORT", "")).strip().lower()
        )
        if effort and effort not in {"auto", "default"}:
            spec = _replace(spec, model_policy=_replace(spec.model_policy, reasoning=effort))
        try:
            store_kind = spec.observability.run_store
            store = create_harness_store(
                store_kind,
                (
                    Path(spec.context.session_storage) / "store.sqlite3"
                    if store_kind == "sqlite"
                    else Path(spec.context.session_storage)
                ),
            )
            kernel = await init_harness(
                spec,
                store=store,
                **(
                    {
                        "event_callback": lambda event: on_event(
                            "harness_event",
                            {"event": event.type, "data": _public_event_data(event.data)},
                        )
                    }
                    if on_event
                    else {}
                ),
            )
            harness_session = await kernel.session(session_id)
            result = await harness_session.prompt(
                prompt,
                provider=provider,
                model=model,
                working_directory=active_working_directory,
                runtime=runtime,
                sandbox_backend=sandbox_backend,
                result=schema,
                metadata={
                    "harness_source": custom_harness.source,
                    "harness_digest": custom_harness.digest,
                    **({"rubric": rubric} if rubric else {}),
                },
            )
            return result.response
        finally:
            if worktree_info:
                from .workspace.worktree import GitWorktreeManager

                await GitWorktreeManager(requested_working_directory).remove_worktree(
                    worktree_info, force=True
                )

    assert profile is not None

    from .extensions import ExtensionContext, load_extension_runtime

    extension_runtime = load_extension_runtime(requested_working_directory)
    extension_context = ExtensionContext(
        root=active_working_directory,
        harness_id=profile.name,
        provider=provider,
        model=model,
        session_id=session_id or "",
    )
    extension_prompt = extension_runtime.context_text(extension_context)

    loop_policy = (
        core_loop_policy() if profile.name in {"core", "no-tool"} else workbench_loop_policy()
    )
    harness_source = "built-in" if profile.name in {"core", "workbench", "no-tool"} else "profile"
    harness_digest = ""
    harness_spec = None
    if harness_source == "built-in":
        from .harness import resolve_harness

        definition = resolve_harness(profile.name)
        harness_digest = definition.digest
        harness_spec = definition.spec
    effort = (reasoning_effort or os.environ.get("SUPERQODE_REASONING_EFFORT", "")).strip().lower()
    effective_effort = None if effort in {"", "auto", "default"} else effort
    config = AgentConfig(
        provider=provider,
        model=model,
        system_prompt_level=system_level or profile.system_level,
        working_directory=active_working_directory,
        custom_system_prompt=extension_prompt or None,
        job_description=profile.job_description,
        plan_mode=profile.name == "plan",
        tools_enabled=profile.name != "no-tool",
        reasoning_effort=effective_effort,
        enable_session_storage=True,
        session_storage_dir=storage_dir,
        session_id=session_id,
        rubric=rubric,
        loop_policy=loop_policy,
        harness_id=profile.name,
        harness_source=harness_source,
        harness_digest=harness_digest,
        tool_contract_version=("core-tools-v1" if profile.name == "core" else "workbench-v1"),
        harness_spec=harness_spec,
    )

    runtime_kwargs: dict[str, Any] = {}
    if runtime_name in {"codex-cli", "codex-sdk"}:
        runtime_kwargs["billing_requested"] = billing_requested
    if runtime_name == "builtin":
        runtime_kwargs["hooks"] = extension_runtime.build_hooks()
        if on_event:
            runtime_kwargs["on_tool_call"] = lambda name, args: on_event(
                "tool_start", {"tool": name}
            )
            runtime_kwargs["on_tool_result"] = lambda name, result: on_event(
                "tool_end", {"tool": name, "success": result.success}
            )

            async def report_thinking(text):
                # Runtime progress only; reasoning and tool payloads are omitted.
                on_event("progress", {"message": "Working"})

            runtime_kwargs["on_thinking"] = report_thinking
    permissions = apply_backend_permissions(profile.permissions, sandbox_backend)
    if runtime_name == "codex-cli":
        from .tools.permissions import load_permission_config

        permissions = load_permission_config(active_working_directory)
        if profile.name in {"plan", "review", "no-tool"}:
            runtime_kwargs["sandbox_backend"] = "read-only"
    if approval_mode:
        from dataclasses import replace
        from .tools.permissions import Permission
        from .runtime.registry import is_vendor_cli_runtime, _vendor_cli_spec

        if approval_mode not in {"ask", "auto", "deny"}:
            raise HeadlessSetupError("Approval mode must be ask, auto, or deny.")
        if is_vendor_cli_runtime(runtime_name):
            vendor = _vendor_cli_spec(runtime_name)
            if approval_mode != "auto" and (
                approval_mode not in vendor.permission_flags
                or vendor.flags_for_approval(approval_mode) == vendor.flags_for_approval("auto")
            ):
                raise HeadlessSetupError(
                    "This vendor CLI cannot enforce the selected headless approval mode. Use its interactive ACP connection or configure its own policy."
                )
            runtime_kwargs["approval_mode"] = approval_mode
        elif runtime_name not in {
            "builtin",
            "adk",
            "openai-agents",
            "pydanticai",
            "codex-cli",
            "codex-sdk",
            "claude-agent-sdk",
            "copilot-sdk",
        }:
            raise HeadlessSetupError(
                "This runtime owns its approval policy and cannot enforce --approval-mode. Configure its policy directly."
            )

        def narrowed(permission):
            if permission == Permission.DENY or approval_mode == "deny":
                return Permission.DENY
            if permission == Permission.ASK and approval_mode == "auto":
                return Permission.ALLOW
            if approval_mode == "ask":
                return Permission.ASK
            return permission

        permissions = replace(
            permissions,
            default=narrowed(permissions.default),
            groups={group: narrowed(value) for group, value in permissions.groups.items()},
            tools={name: narrowed(value) for name, value in permissions.tools.items()},
            allow_patterns=list(permissions.allow_patterns) if approval_mode == "auto" else [],
            deny_patterns=list(permissions.deny_patterns),
        )
        if runtime_name == "codex-cli" and approval_mode == "deny":
            runtime_kwargs["sandbox_backend"] = "read-only"
    runtime_obj = create_runtime(
        runtime_name,
        gateway=LiteLLMGateway(),
        tools=create_tool_registry(profile, extensions=extension_runtime),
        config=config,
        parallel_tools=True,
        include_mcp=_env_flag("SUPERQODE_MCP_SEARCH") and loop_policy.mcp,
        permission_manager=PermissionManager(permissions),
        **runtime_kwargs,
    )
    try:
        if backend_fork_from:
            await runtime_obj.fork_thread(backend_fork_from)
        if runtime_name == "codex-cli" and profile.name == "plan":
            await runtime_obj.set_plan_mode(True)
        if on_event:
            on_event(
                "runtime_start",
                {
                    "runtime": runtime_name,
                    "event_detail": "tools" if runtime_name == "builtin" else "final",
                },
            )
        response = await runtime_obj.run(prompt)
        if schema is not None:
            from .agent.structured_output import check_output, correction_prompt

            payload, errors = check_output(response.content, schema)
            if errors:
                # One corrective retry; session storage keeps the context.
                response = await runtime_obj.run(correction_prompt(errors, schema))
                payload, errors = check_output(response.content, schema)
            response.structured_output = payload
            response.schema_errors = errors
        return response
    finally:
        try:
            if runtime_name == "codex-cli":
                await runtime_obj.aclose()
        finally:
            if worktree_info:
                from .workspace.worktree import GitWorktreeManager

                await GitWorktreeManager(requested_working_directory).remove_worktree(
                    worktree_info, force=True
                )


def resolve_session_id(session_id_or_prefix: str, storage_dir: str = ".superqode/sessions") -> str:
    """Resolve a full session id from an exact id or unique prefix."""
    manager = SessionManager(storage_dir=storage_dir)
    sessions = manager.list_all_sessions()
    exact = [s.session_id for s in sessions if s.session_id == session_id_or_prefix]
    if exact:
        return exact[0]
    matches = [s.session_id for s in sessions if s.session_id.startswith(session_id_or_prefix)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise HeadlessSetupError(f"Session not found: {session_id_or_prefix}")
    raise HeadlessSetupError(f"Ambiguous session prefix: {session_id_or_prefix}")


def list_sessions(
    limit: int = 20, storage_dir: str = ".superqode/sessions"
) -> List[SessionMetadata]:
    """List stored headless/local sessions."""
    return SessionManager(storage_dir=storage_dir).list_all_sessions()[:limit]


def session_tree(storage_dir: str = ".superqode/sessions") -> List[Dict[str, Any]]:
    """Return sessions with parent/child relationships."""
    sessions = SessionManager(storage_dir=storage_dir).list_all_sessions()
    children: Dict[Optional[str], List[SessionMetadata]] = {}
    for session in sessions:
        children.setdefault(session.parent_session_id, []).append(session)

    def build_node(session: SessionMetadata) -> Dict[str, Any]:
        return {
            "session_id": session.session_id,
            "parent_session_id": session.parent_session_id,
            "provider": session.provider,
            "model": session.model,
            "message_count": session.message_count,
            "updated_at": session.updated_at,
            "children": [build_node(child) for child in children.get(session.session_id, [])],
        }

    return [build_node(session) for session in children.get(None, [])]


def get_session_messages(
    session_id_or_prefix: str,
    storage_dir: str = ".superqode/sessions",
) -> tuple[SessionMetadata, List[SessionMessage]]:
    """Load session metadata and messages."""
    session_id = resolve_session_id(session_id_or_prefix, storage_dir)
    manager = SessionManager(storage_dir=storage_dir)
    metadata = manager.get_session_info(session_id)
    if not metadata:
        raise HeadlessSetupError(f"Session not found: {session_id_or_prefix}")
    manager.start_session(session_id=session_id)
    return metadata, manager.get_messages()


def export_session(
    session_id_or_prefix: str,
    fmt: str = "markdown",
    storage_dir: str = ".superqode/sessions",
) -> str:
    """Export a stored session as markdown or JSON."""
    metadata, messages = get_session_messages(session_id_or_prefix, storage_dir)
    if fmt == "json":
        return json.dumps(
            {
                "session_id": metadata.session_id,
                "created_at": metadata.created_at,
                "updated_at": metadata.updated_at,
                "provider": metadata.provider,
                "model": metadata.model,
                "harness_id": metadata.harness_id,
                "harness_transitions": list(metadata.harness_transitions),
                "parent_session_id": metadata.parent_session_id,
                "title": metadata.title,
                "messages": [message.__dict__ for message in messages],
            },
            ensure_ascii=False,
            indent=2,
        )
    if fmt == "html":
        return _render_session_html(metadata, messages)
    if fmt != "markdown":
        raise HeadlessSetupError("format must be markdown, json, or html")

    lines = [
        f"# SuperQode Session {metadata.session_id}",
        "",
        f"- Provider: {metadata.provider or 'unknown'}",
        f"- Model: {metadata.model or 'unknown'}",
        f"- Harness: {metadata.harness_id or 'unknown'}",
        f"- Parent: {metadata.parent_session_id or 'none'}",
        f"- Created: {metadata.created_at}",
        f"- Updated: {metadata.updated_at}",
        "",
    ]
    for message in messages:
        title = message.role.title()
        if message.tool_name:
            title += f" ({message.tool_name})"
        lines.extend([f"## {title}", "", message.content, ""])
    return "\n".join(lines).rstrip() + "\n"


_HTML_ROLE_COLORS = {
    "user": "#2563eb",
    "assistant": "#16a34a",
    "tool": "#9333ea",
    "system": "#6b7280",
}


def _render_session_html(metadata, messages) -> str:
    """Self-contained HTML transcript: one shareable file, no external assets."""
    import html as html_mod

    rows = []
    for message in messages:
        role = (message.role or "?").lower()
        color = _HTML_ROLE_COLORS.get(role, "#6b7280")
        title = role.title()
        if getattr(message, "tool_name", None):
            title += f" · {html_mod.escape(message.tool_name)}"
        body = html_mod.escape(message.content or "")
        rows.append(
            f'<section class="msg" style="border-left-color:{color}">'
            f'<header style="color:{color}">{title}</header>'
            f"<pre>{body}</pre></section>"
        )
    title = html_mod.escape(metadata.title or metadata.session_id)
    meta_line = html_mod.escape(
        f"{metadata.provider or 'unknown'}/{metadata.model or 'unknown'} · "
        f"created {metadata.created_at} · updated {metadata.updated_at}"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SuperQode Session {html_mod.escape(metadata.session_id)}</title>
<style>
  body {{ background:#0b0e14; color:#d6dde6; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
         max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }}
  h1 {{ font-size: 1.2rem; }} .meta {{ color:#8b949e; font-size:.85rem; margin-bottom:1.5rem; }}
  .msg {{ border-left: 3px solid; margin: .8rem 0; padding: .4rem .8rem; background:#11151d; border-radius: 0 6px 6px 0; }}
  .msg header {{ font-weight: 600; font-size:.8rem; text-transform: uppercase; letter-spacing:.06em; }}
  .msg pre {{ white-space: pre-wrap; word-break: break-word; margin:.4rem 0 0; font-size:.85rem; line-height:1.45; }}
</style>
</head>
<body>
<h1>SuperQode Session {title}</h1>
<div class="meta">{meta_line}</div>
{"".join(rows)}
</body>
</html>
"""


def response_to_json(
    response: AgentResponse,
    provider: str,
    model: str,
    profile: str,
    change_summary: Optional[Dict[str, Any]] = None,
) -> str:
    """Serialize a headless response as stable JSON."""
    payload: Dict[str, Any] = {
        "type": "superqode.result",
        "profile": profile,
        "provider": provider,
        "model": model,
        "content": response.content,
        "tool_calls_made": response.tool_calls_made,
        "iterations": response.iterations,
        "stopped_reason": response.stopped_reason,
        "success": response.stopped_reason == "complete" and not response.error,
        "input_tokens": getattr(response, "input_tokens", None),
        "output_tokens": getattr(response, "output_tokens", None),
        "total_tokens": getattr(response, "total_tokens", None),
        "cost_usd": getattr(response, "cost_usd", None),
        "cost_currency": getattr(response, "cost_currency", None),
        "usage_complete": getattr(response, "usage_complete", None) is True,
    }
    if response.error:
        from .cli_output import public_error

        payload.update(public_error(response.error))
    if response.stopped_reason == "needs_approval":
        payload.update(
            error_code="needs_approval",
            error="Tool approval is required. Review the task in the interactive TUI or choose an explicit headless approval policy.",
        )
    elif response.stopped_reason in {"cancelled", "canceled", "interrupted"}:
        payload.update(error_code="cancelled", error="Request cancelled.")
    if change_summary is not None:
        payload["changes"] = change_summary
    if getattr(response, "rubric_result", None) is not None:
        payload["rubric_result"] = response.rubric_result
        if response.rubric_result.get("verdict") != "satisfied":
            payload["success"] = False
    if getattr(response, "schema_errors", None) is not None:
        payload["structured_output"] = response.structured_output
        payload["schema_errors"] = response.schema_errors
        payload["schema_valid"] = not response.schema_errors
        if response.schema_errors:
            payload["success"] = False
    return json.dumps(payload, ensure_ascii=False)


def _public_event_data(data):
    """Avoid serializing prompts, credentials, tool arguments or runtime objects."""
    from .cli_output import sanitize_diagnostic

    allowed = {
        "runtime",
        "backend",
        "tool_name",
        "success",
        "stopped_reason",
        "iterations",
        "tool_calls_made",
        "text",
    }
    return sanitize_diagnostic(
        {
            key: value
            for key, value in data.items()
            if key in allowed and isinstance(value, (str, int, float, bool, type(None)))
        }
    )
