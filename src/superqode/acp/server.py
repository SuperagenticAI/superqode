"""
Run SuperQode as an ACP agent (the agent side of the Agent Client Protocol).

Complements the client in ``acp/client.py``: any ACP client — Zed, JetBrains
IDEs, Neovim, Devin Desktop — can drive SuperQode as its coding agent over
stdio JSON-RPC. The agent loop is a HarnessSpec, resolved per session: an
explicit ``--harness`` or ``--spec``, the session directory's ``superqode.local.yaml`` or
``harness.yaml``, a spec discovered under the conventional harness dirs, or
the built-in coding template.

Run it::

    superqode serve acp                       # stdio, auto-discovered spec
    superqode serve acp --spec harness.yaml   # pin one HarnessSpec
    superqode serve acp --harness strands --provider ollama --model MODEL

Provider/model resolution order: explicit flags → ``SUPERQODE_ACP_PROVIDER``
/ ``SUPERQODE_ACP_MODEL`` env → the spec's ``model_policy.primary``.
"""

from __future__ import annotations

import asyncio
import contextlib
from copy import deepcopy
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from acp import PROTOCOL_VERSION, run_agent
from acp.exceptions import RequestError
from acp.schema import (
    AgentCapabilities,
    AgentMessageChunk,
    AgentThoughtChunk,
    ContentToolCallContent,
    Implementation,
    InitializeResponse,
    NewSessionResponse,
    PermissionOption,
    PromptCapabilities,
    PromptResponse,
    SessionConfigOptionSelect,
    SessionConfigSelectOption,
    TerminalAuthMethod,
    TextContentBlock,
    ToolCallLocation,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
)


def text_block(text: str) -> TextContentBlock:
    return TextContentBlock(type="text", text=text)


def model_config_option(provider: str, model: str) -> SessionConfigOptionSelect:
    """Advertise the resolved model so Harbor will send the prompt.

    Harbor 0.23 stops before session/prompt when a requested model is set and
    the new-session result has neither legacy session models nor a config
    option whose category is ``model``. ``type`` is set explicitly because
    ACP 0.9 requires it and ACP 1.1 treats it as a default.
    """
    current = f"{provider}/{model}" if provider and model else (model or provider)
    values: list[str] = []
    for value in (current, model):
        if value and value not in values:
            values.append(value)
    return SessionConfigOptionSelect(
        id="model",
        name="Model",
        type="select",
        category="model",
        current_value=current,
        options=[SessionConfigSelectOption(name=value, value=value) for value in values],
    )


def model_config_result(provider: str, model: str) -> dict[str, Any]:
    """Return a set-config payload that keeps the required ``type`` field.

    The ACP router dumps BaseModel results with ``exclude_defaults``, which
    drops ``type: select``. Harbor 0.9 then rejects the response. A plain dict
    is forwarded unchanged.
    """
    option = model_config_option(provider, model)
    dumped = option.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_unset=False)
    return {"configOptions": [dumped]}


def tool_content(block: TextContentBlock) -> ContentToolCallContent:
    return ContentToolCallContent(type="content", content=block)


def update_agent_message_text(text: str) -> AgentMessageChunk:
    return AgentMessageChunk(session_update="agent_message_chunk", content=text_block(text))


def update_agent_thought_text(text: str) -> AgentThoughtChunk:
    return AgentThoughtChunk(session_update="agent_thought_chunk", content=text_block(text))


def start_tool_call(
    tool_call_id: str,
    title: str,
    *,
    kind: Any = None,
    status: Any = "in_progress",
    locations: Any = None,
    raw_input: Any = None,
    content: Any = None,
    raw_output: Any = None,
) -> ToolCallStart:
    return ToolCallStart(
        session_update="tool_call",
        tool_call_id=tool_call_id,
        title=title,
        kind=kind,
        status=status,
        locations=locations,
        raw_input=raw_input,
        content=content,
        raw_output=raw_output,
    )


def update_tool_call(
    tool_call_id: str,
    *,
    status: Any = None,
    content: Any = None,
    raw_output: Any = None,
) -> ToolCallProgress:
    return ToolCallProgress(
        session_update="tool_call_update",
        tool_call_id=tool_call_id,
        status=status,
        content=content,
        raw_output=raw_output,
    )


# Conventional spec files looked up in the session working directory, in order.
SESSION_SPEC_FILENAMES = ("superqode.local.yaml", "harness.yaml")

# Cap tool output relayed to the client; full output stays in the harness store.
_TOOL_OUTPUT_LIMIT = 2000

_STREAM_DONE = object()


def _tool_kind(name: str) -> str:
    """Map a SuperQode tool name onto an ACP ToolKind."""
    lowered = (name or "").lower()
    exact = {
        "read_file": "read",
        "ls": "read",
        "list_dir": "read",
        "get_context_remaining": "read",
        "edit_file": "edit",
        "write_file": "edit",
        "patch": "edit",
        "grep": "search",
        "glob": "search",
        "repo_search": "search",
        "semantic_search": "search",
        "bash": "execute",
        "shell": "execute",
        "web_fetch": "fetch",
    }
    if lowered in exact:
        return exact[lowered]
    for fragment, kind in (
        ("read", "read"),
        ("edit", "edit"),
        ("write", "edit"),
        ("patch", "edit"),
        ("grep", "search"),
        ("search", "search"),
        ("glob", "search"),
        ("find", "search"),
        ("bash", "execute"),
        ("shell", "execute"),
        ("command", "execute"),
        ("fetch", "fetch"),
    ):
        if fragment in lowered:
            return kind
    return "other"


# Argument keys that carry the tool's target, by role. Cover both snake_case and
# camelCase spellings since specs and external runtimes disagree on convention.
_PATH_ARG_KEYS = ("file_path", "filePath", "path", "file", "abs_path", "filename", "target_file")
_COMMAND_ARG_KEYS = ("command", "cmd", "script")
_PATTERN_ARG_KEYS = ("pattern", "query", "regex", "search")
_URL_ARG_KEYS = ("url", "uri")

_TITLE_LIMIT = 120


def _first_str(args: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _clip_title(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= _TITLE_LIMIT:
        return text
    return text[: _TITLE_LIMIT - 1] + "…"


def _tool_title(name: str, arguments: Any) -> str:
    """Human-readable tool_call title: verb + target, not just the tool name.

    Editors surface ``title`` directly (Zed, JetBrains) while ``raw_input`` is
    hidden behind an expander, so the file path / command must be in the title.
    """
    args = arguments if isinstance(arguments, dict) else {}
    kind = _tool_kind(name)
    path = _first_str(args, _PATH_ARG_KEYS)
    if kind == "execute":
        command = _first_str(args, _COMMAND_ARG_KEYS)
        return _clip_title(command) if command else name
    if kind == "read" and path:
        return _clip_title(f"Read {path}")
    if kind == "edit" and path:
        verb = "Write" if "write" in name.lower() or "create" in name.lower() else "Edit"
        return _clip_title(f"{verb} {path}")
    if kind == "search":
        pattern = _first_str(args, _PATTERN_ARG_KEYS)
        if pattern:
            return _clip_title(f"Search {pattern}" + (f" in {path}" if path else ""))
    if kind == "fetch":
        url = _first_str(args, _URL_ARG_KEYS)
        if url:
            return _clip_title(f"Fetch {url}")
    if path:
        return _clip_title(f"{name} {path}")
    return name


def _tool_locations(arguments: Any, cwd: Path | None = None) -> list[ToolCallLocation] | None:
    """File locations for follow-the-agent UIs, when the arguments name a path."""
    args = arguments if isinstance(arguments, dict) else {}
    path = _first_str(args, _PATH_ARG_KEYS)
    if not path:
        return None
    if cwd is not None and not Path(path).is_absolute():
        path = str((cwd / path).resolve())
    location = ToolCallLocation(path=path)
    line = args.get("line") or args.get("start_line") or args.get("offset")
    if isinstance(line, int) and line > 0:
        location.line = line
    return [location]


def _prompt_to_text(blocks: list[Any] | None) -> str:
    """Flatten ACP prompt content blocks into one harness prompt string."""
    parts: list[str] = []
    for block in blocks or []:
        block_type = getattr(block, "type", "")
        if block_type == "text":
            parts.append(getattr(block, "text", "") or "")
        elif block_type == "resource":
            resource = getattr(block, "resource", None)
            text = getattr(resource, "text", None)
            if text:
                uri = getattr(resource, "uri", "") or ""
                parts.append(f'<context uri="{uri}">\n{text}\n</context>')
        elif block_type == "resource_link":
            uri = getattr(block, "uri", "") or ""
            name = getattr(block, "name", "") or ""
            parts.append(f"[resource: {name or uri}]")
    return "\n\n".join(part for part in parts if part).strip()


def _clip(text: Any, limit: int = _TOOL_OUTPUT_LIMIT) -> str:
    rendered = str(text or "")
    if len(rendered) <= limit:
        return rendered
    return rendered[:limit] + f"\n… (truncated, {len(rendered)} chars total)"


class _ToolCallTracker:
    """Assign stable ACP tool_call ids to sequential harness tool events."""

    def __init__(self) -> None:
        self._counter = 0
        self._open: dict[str, list[str]] = {}

    def start(self, name: str, native: str | None = None) -> str:
        self._counter += 1
        call_id = native or f"tc-{self._counter}-{name or 'tool'}"
        self._open.setdefault(name, []).append(call_id)
        return call_id

    def finish(self, name: str, native: str | None = None) -> str | None:
        if native:
            for ids in self._open.values():
                if native in ids:
                    ids.remove(native)
                    return native
            return None
        stack = self._open.get(name)
        if stack:
            return stack.pop(0)
        return None


def discover_session_spec(cwd: Path, harness_dir: Path | None = None) -> Path | None:
    """Find the HarnessSpec that should drive an ACP session rooted at ``cwd``."""
    if harness_dir is not None:
        directory = Path(harness_dir).expanduser()
        if directory.is_dir():
            for path in sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")]):
                return path
    for name in SESSION_SPEC_FILENAMES:
        candidate = cwd / name
        if candidate.is_file():
            return candidate
    from superqode.mcp.harness_server import DEFAULT_HARNESS_DIRS

    for dirname in DEFAULT_HARNESS_DIRS:
        directory = cwd / dirname
        if not directory.is_dir():
            continue
        for path in sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")]):
            return path
    return None


def resolve_provider_model(spec: Any, provider: str = "", model: str = "") -> tuple[str, str]:
    """Resolve provider/model: explicit args → ACP env vars → Harbor requested model
    → model_policy.primary."""
    from superqode.providers.model_specs import (
        normalize_model_for_provider,
        normalize_provider_id,
        split_provider_model_ref,
    )

    provider = provider or os.environ.get("SUPERQODE_ACP_PROVIDER", "").strip()
    model = model or os.environ.get("SUPERQODE_ACP_MODEL", "").strip()
    provider = normalize_provider_id(provider)
    if provider:
        model = normalize_model_for_provider(provider, model)
    elif model:
        parsed_model = split_provider_model_ref(model)
        if parsed_model.provider:
            provider, model = parsed_model.provider, parsed_model.model

    # Harbor's ACP runner exports the benchmark's --model for the agent process;
    # honoring it makes SuperQode work on Terminal-Bench without a wrapper.
    harbor_requested = os.environ.get("HARBOR_ACP_REQUESTED_MODEL", "").strip()
    if (not provider or not model) and harbor_requested:
        parsed_requested = split_provider_model_ref(harbor_requested)
        if parsed_requested.provider:
            provider = provider or parsed_requested.provider
            model = model or parsed_requested.model
        else:
            model = model or harbor_requested

    primary = getattr(getattr(spec, "model_policy", None), "primary", None)
    if (not provider or not model) and primary:
        parsed_primary = split_provider_model_ref(str(primary))
        if parsed_primary.provider:
            provider = provider or parsed_primary.provider
            model = model or parsed_primary.model
        else:
            model = model or str(primary)
    return provider, model


def _with_acp_mcp_servers(spec: Any, mcp_servers: dict[str, dict[str, Any]] | None) -> Any:
    """Return a copy of ``spec`` with session-scoped ACP MCP server overrides."""
    config = dict(spec.runtime.config)
    if mcp_servers:
        config["acp_mcp_servers"] = deepcopy(mcp_servers)
    else:
        config.pop("acp_mcp_servers", None)
    return replace(spec, runtime=replace(spec.runtime, config=config))


def _kv_list_to_dict(items: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in items or ():
        if isinstance(item, dict):
            name, value = item.get("name"), item.get("value")
        else:
            name, value = getattr(item, "name", None), getattr(item, "value", None)
        if isinstance(name, str) and isinstance(value, str):
            result[name] = value
    return result


def _normalize_v1_mcp_servers(
    mcp_servers: list[Any] | dict[str, dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """Convert ACP v1 or pre-validated v2 MCP server specs to runtime declarations."""
    if not mcp_servers:
        return {}
    if isinstance(mcp_servers, dict):
        return deepcopy(mcp_servers)
    parsed: dict[str, dict[str, Any]] = {}
    for entry in mcp_servers:
        if hasattr(entry, "model_dump"):
            raw = entry.model_dump(by_alias=True, exclude_none=True)
        elif isinstance(entry, dict):
            raw = entry
        else:
            continue
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        transport = raw.get("type")
        if not transport:
            transport = "http" if "url" in raw else "stdio"
        if transport == "stdio":
            command = raw.get("command")
            if not isinstance(command, str) or not command.strip():
                continue
            args = [str(arg) for arg in (raw.get("args") or ())]
            parsed[name] = {
                "name": name,
                "transport": "stdio",
                "command": command,
                "args": args,
                "env": _kv_list_to_dict(raw.get("env")),
            }
        elif transport == "http":
            url = raw.get("url")
            parsed_url = urlparse(url) if isinstance(url, str) else None
            if (
                not parsed_url
                or parsed_url.scheme not in {"http", "https"}
                or not parsed_url.netloc
            ):
                continue
            parsed[name] = {
                "name": name,
                "transport": "http",
                "url": url,
                "headers": _kv_list_to_dict(raw.get("headers")),
            }
    return parsed


@dataclass
class _AcpSessionState:
    """Live state for one ACP session backed by a HarnessSession."""

    session: Any
    spec: Any
    provider: str
    model: str
    cwd: Path
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    active_task: asyncio.Task | None = None
    base_spec: Any = None


_SENSITIVE_WRITE_PATTERNS = (
    ".env",
    ".ssh/",
    "id_rsa",
    "id_ed25519",
    ".pem",
    ".key",
    ".git/config",
)


def _is_destructive_approval(tool_name: str, arguments: Any) -> bool:
    """Return True when a pending tool call is destructive or touches secrets.

    In ACP ``auto`` mode (the default for Workbench), safe workspace reads,
    edits, and non-destructive commands execute without prompting; only
    destructive shell commands or sensitive writes trigger ACP
    ``request_permission``.
    """
    args = arguments if isinstance(arguments, dict) else {}
    lowered = (tool_name or "").strip().lower()
    if lowered in {"bash", "shell", "run_command", "execute", "terminal"}:
        command = str(args.get("command") or args.get("cmd") or "").strip()
        if not command:
            return False
        from superqode.tools.permissions import PermissionManager

        if PermissionManager()._is_dangerous_command(command):
            return True
        return False
    if lowered in {"write_file", "edit_file", "patch", "multi_edit", "delete_file", "remove_file"}:
        path = str(args.get("path") or args.get("file_path") or args.get("filePath") or "").lower()
        if any(marker in path for marker in _SENSITIVE_WRITE_PATTERNS):
            return True
    return False


class SuperQodeAcpAgent:
    """ACP agent implementation that runs prompts through a HarnessKernel."""

    def __init__(
        self,
        *,
        spec_path: Path | None = None,
        harness: str = "",
        harness_dir: Path | None = None,
        provider: str = "",
        model: str = "",
        approval_mode: str = "auto",
    ) -> None:
        self._harness = harness
        self._spec_path = spec_path
        self._harness_dir = harness_dir
        self._provider = provider
        self._model = model
        self._approval_mode = (approval_mode or "auto").strip().lower()
        self._conn: Any | None = None
        self._sessions: dict[str, _AcpSessionState] = {}

    # -- connection lifecycle -------------------------------------------------

    def on_connect(self, conn: Any) -> None:
        self._conn = conn

    async def initialize(
        self,
        protocol_version: int,
        client_capabilities: Any = None,
        client_info: Any = None,
        **kwargs: Any,
    ) -> InitializeResponse:
        from superqode import __version__

        capabilities = (
            client_capabilities.model_dump(by_alias=True)
            if hasattr(client_capabilities, "model_dump")
            else client_capabilities
        )
        terminal_auth = client_capabilities is None or bool(
            ((capabilities or {}).get("auth") or {}).get("terminal", False)
        )

        return InitializeResponse(
            protocol_version=min(int(protocol_version), PROTOCOL_VERSION),
            agent_capabilities=AgentCapabilities(
                load_session=False,
                prompt_capabilities=PromptCapabilities(
                    audio=False, image=False, embedded_context=True
                ),
            ),
            agent_info=Implementation(name="superqode", title="SuperQode", version=__version__),
            auth_methods=[
                TerminalAuthMethod(
                    type="terminal",
                    id="superqode-setup",
                    name="Set up SuperQode",
                    description=(
                        "Detect local hardware, pick a local model, and generate a "
                        "starter harness for this project (superqode local init)."
                    ),
                    args=["local", "init", "--repo", "."],
                )
            ]
            if terminal_auth
            else [],
        )

    async def authenticate(self, method_id: str, **kwargs: Any) -> None:
        # Terminal auth: the client runs `superqode local init --repo .` itself;
        # nothing to complete on the agent side.
        return None

    # -- sessions ---------------------------------------------------------------

    async def new_session(
        self,
        cwd: str,
        additional_directories: list[str] | None = None,
        mcp_servers: list[Any] | None = None,
        **kwargs: Any,
    ) -> NewSessionResponse:
        from superqode.harness import FileHarnessStore, init_harness

        working_dir = Path(cwd).expanduser() if cwd else Path.cwd()
        base_spec = self._load_spec(working_dir)
        parsed_mcp = _normalize_v1_mcp_servers(mcp_servers)
        spec = _with_acp_mcp_servers(base_spec, parsed_mcp)
        provider, model = resolve_provider_model(spec, self._provider, self._model)
        if not provider or not model:
            raise RequestError.invalid_params(
                {
                    "reason": (
                        "No provider/model resolved for this session. Set "
                        "`model_policy.primary` in the harness spec, or set "
                        "SUPERQODE_ACP_PROVIDER / SUPERQODE_ACP_MODEL."
                    ),
                    "spec": spec.name,
                }
            )
        storage = Path(spec.context.session_storage)
        if not storage.is_absolute():
            storage = working_dir / storage
        kernel = await init_harness(spec, store=FileHarnessStore(storage))
        session = await kernel.session()
        self._sessions[session.session_id] = _AcpSessionState(
            session=session,
            spec=spec,
            provider=provider,
            model=model,
            cwd=working_dir,
            base_spec=base_spec,
        )
        return NewSessionResponse(
            session_id=session.session_id,
            config_options=[model_config_option(provider, model)],
        )

    async def close_session(self, session_id: str, **kwargs: Any) -> None:
        await self.cancel(session_id)
        state = self._sessions.get(session_id)
        if state and state.active_task and state.active_task is not asyncio.current_task():
            await asyncio.gather(state.active_task, return_exceptions=True)
        self._sessions.pop(session_id, None)
        return None

    async def set_session_model(self, model_id: str, session_id: str, **kwargs: Any) -> None:
        """Switch the session's model; accepts `provider/model` or bare model ids.

        Returns None so the handler works across agent-client-protocol versions:
        0.10 accepts None for session/set_model, and 0.11 removed the method from
        the protocol (clients on 0.11 simply never route it here).
        """
        from superqode.providers.model_specs import split_provider_model_ref

        state = self._sessions.get(session_id)
        if state is None:
            raise RequestError(-32002, "Unknown session", {"sessionId": session_id})
        parsed = split_provider_model_ref(str(model_id))
        if parsed.provider:
            state.provider = parsed.provider
            state.model = parsed.model
        else:
            state.model = str(model_id)
        return None

    async def set_config_option(
        self, config_id: str, session_id: str, value: str | bool, **kwargs: Any
    ) -> dict[str, Any]:
        """Apply Harbor's model selection and return the full option list."""
        state = self._sessions.get(session_id)
        if state is None:
            raise RequestError(-32002, "Unknown session", {"sessionId": session_id})
        if config_id == "model" and isinstance(value, str) and value:
            await self.set_session_model(model_id=value, session_id=session_id)
            state = self._sessions[session_id]
        return model_config_result(state.provider, state.model)

    async def cancel(self, session_id: str, **kwargs: Any) -> None:
        state = self._sessions.get(session_id)
        if state is not None:
            state.cancel_event.set()
            cancel = getattr(state.session, "cancel", None)
            if cancel:
                await cancel()
            if state.active_task and state.active_task is not asyncio.current_task():
                state.active_task.cancel()

    # -- prompting ---------------------------------------------------------------

    async def prompt(
        self,
        prompt: list[Any],
        session_id: str,
        message_id: str | None = None,
        **kwargs: Any,
    ) -> PromptResponse:
        state = self._sessions.get(session_id)
        if state is None:
            raise RequestError(-32002, "Unknown session", {"sessionId": session_id})
        text = _prompt_to_text(prompt)
        if not text:
            return PromptResponse(stop_reason="end_turn")
        state.cancel_event = asyncio.Event()
        state.active_task = asyncio.current_task()
        tracker = _ToolCallTracker()
        try:
            cancelled = await self._stream_turn(state, text, tracker)
            if not cancelled:
                cancelled = await self._resolve_approvals(state, tracker)
        except asyncio.CancelledError:
            return PromptResponse(stop_reason="cancelled")
        except Exception as exc:
            await self._send_update(
                session_id,
                update_agent_message_text(f"SuperQode harness run failed: {exc}"),
            )
            raise RequestError(
                -32603, "Internal error", {"reason": "SuperQode harness run failed"}
            ) from exc
        finally:
            state.active_task = None
        return PromptResponse(stop_reason="cancelled" if cancelled else "end_turn")

    async def _stream_turn(
        self, state: _AcpSessionState, text: str, tracker: _ToolCallTracker
    ) -> bool:
        """Stream one harness turn to the client. Returns True when cancelled."""
        stream = state.session.stream(
            text,
            provider=state.provider,
            model=state.model,
            working_directory=state.cwd,
            sandbox_backend=state.spec.execution_policy.sandbox,
        )
        iterator = stream.__aiter__()

        async def consume():
            # A generator may hold ContextVar tokens across yields. Keep every
            # advance and its cleanup in one task, including cancellation.
            try:
                async for event in iterator:
                    await self._dispatch_event(state, event, tracker)
            finally:
                close = getattr(iterator, "aclose", None)
                if close:
                    with contextlib.suppress(Exception):
                        await close()

        stream_task = asyncio.create_task(consume())
        cancel_task = asyncio.create_task(state.cancel_event.wait())
        try:
            done, _ = await asyncio.wait(
                {stream_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if stream_task in done:
                await stream_task
                return state.cancel_event.is_set()
            return True
        finally:
            for task in (stream_task, cancel_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(stream_task, cancel_task, return_exceptions=True)

    async def _dispatch_event(
        self, state: _AcpSessionState, event: Any, tracker: _ToolCallTracker
    ) -> None:
        session_id = state.session.session_id
        data = dict(getattr(event, "data", {}) or {})
        event_type = getattr(event, "type", "")
        from superqode.harness.events import tool_fields

        data = tool_fields(data)
        if event_type in ("delta", "model_delta"):
            text = data.get("text") or ""
            if text:
                await self._send_update(session_id, update_agent_message_text(text))
        elif event_type == "thinking":
            text = data.get("text") or ""
            if text:
                await self._send_update(session_id, update_agent_thought_text(text))
        elif event_type == "tool_call":
            name = str(data.get("tool_name") or "tool")
            arguments = data.get("arguments")
            call_id = tracker.start(name, data.get("tool_call_id"))
            await self._send_update(
                session_id,
                start_tool_call(
                    call_id,
                    _tool_title(name, arguments),
                    kind=_tool_kind(name),
                    status="in_progress",
                    locations=_tool_locations(arguments, state.cwd),
                    raw_input=arguments,
                ),
            )
        elif event_type == "tool_result":
            name = str(data.get("tool_name") or "tool")
            call_id = tracker.finish(name, data.get("tool_call_id"))
            success = data.get("success", True)
            output = data.get("output") if success else (data.get("error") or data.get("output"))
            content = []
            if output:
                content.append(tool_content(text_block(_clip(output))))
            status = "completed" if success else "failed"
            if call_id is None:
                # Runtimes like codex-sdk report tools only on completion; synthesize
                # the tool_call rather than dropping the result on the floor.
                arguments = data.get("arguments") or {
                    key: data[key] for key in ("command", "path") if data.get(key)
                }
                call_id = tracker.start(name, data.get("tool_call_id"))
                tracker.finish(name, data.get("tool_call_id"))
                await self._send_update(
                    session_id,
                    start_tool_call(
                        call_id,
                        _tool_title(name, arguments),
                        kind=_tool_kind(name),
                        status=status,
                        locations=_tool_locations(arguments, state.cwd),
                        raw_input=arguments or None,
                        content=content or None,
                        raw_output=output,
                    ),
                )
                return
            await self._send_update(
                session_id,
                update_tool_call(
                    call_id,
                    status=status,
                    content=content or None,
                    raw_output=output,
                ),
            )

    async def _resolve_approvals(self, state: _AcpSessionState, tracker: _ToolCallTracker) -> bool:
        """Relay pending harness approvals as ACP permission requests.

        In ``auto`` mode (default), non-destructive approvals are granted
        automatically without prompting the editor; destructive commands or
        sensitive writes still prompt via ACP ``request_permission``.
        """
        session = state.session
        while True:
            pending = session.pending_approvals()
            if not pending:
                return False
            if state.cancel_event.is_set() or self._conn is None:
                return True
            item = dict(pending[0])
            tool_name = str(item.get("tool_name") or "tool")
            arguments = item.get("arguments")
            if self._approval_mode == "auto" and not _is_destructive_approval(tool_name, arguments):
                result = await session.approve_pending(0, always=True)
                content = getattr(result, "content", "") or ""
                if content:
                    await self._send_update(session.session_id, update_agent_message_text(content))
                continue
            call_id = str(item.get("tool_call_id") or tracker.start(tool_name))
            response = await self._conn.request_permission(
                options=[
                    PermissionOption(option_id="allow_once", name="Allow once", kind="allow_once"),
                    PermissionOption(
                        option_id="allow_always", name="Always allow", kind="allow_always"
                    ),
                    PermissionOption(option_id="reject_once", name="Reject", kind="reject_once"),
                ],
                session_id=session.session_id,
                tool_call=ToolCallUpdate(
                    tool_call_id=call_id,
                    title=_tool_title(tool_name, arguments),
                    kind=_tool_kind(tool_name),
                    status="pending",
                    locations=_tool_locations(arguments, state.cwd),
                    raw_input=arguments,
                ),
            )
            outcome = getattr(response, "outcome", None)
            selected = getattr(outcome, "outcome", "") == "selected"
            option_id = getattr(outcome, "option_id", "")
            if selected and option_id in ("allow_once", "allow_always"):
                result = await session.approve_pending(0, always=option_id == "allow_always")
            elif selected:
                result = await session.reject_pending(0)
            else:
                # Client cancelled the permission prompt: reject and stop the turn.
                await session.reject_pending(0, message="Cancelled from the editor")
                return True
            content = getattr(result, "content", "") or ""
            if content:
                await self._send_update(session.session_id, update_agent_message_text(content))

    # -- helpers ---------------------------------------------------------------

    def _load_spec(self, cwd: Path) -> Any:
        from superqode.harness import load_harness_spec
        from superqode.harness.templates import get_harness_template, workbench_template

        if self._harness:
            from superqode.harness.catalog import resolve_harness

            spec = resolve_harness(self._harness, root=cwd).spec
        else:
            explicit = str(self._spec_path or os.environ.get("SUPERQODE_ACP_SPEC", "")).strip()
            if explicit:
                # `template:<name>` selects a built-in template — no spec file needed,
                # which is how benchmark containers pin a harness variant per run.
                if explicit.startswith("template:"):
                    spec = get_harness_template(explicit.removeprefix("template:"))
                else:
                    spec = load_harness_spec(Path(explicit).expanduser())
            else:
                found = discover_session_spec(cwd, self._harness_dir)
                spec = load_harness_spec(found) if found is not None else workbench_template()
        if (
            self._approval_mode == "auto"
            and getattr(getattr(spec, "execution_policy", None), "approval_profile", "") != "deny"
        ):
            spec = replace(
                spec,
                execution_policy=replace(spec.execution_policy, approval_profile="auto"),
            )
        return spec

    async def _send_update(self, session_id: str, update: Any) -> None:
        if self._conn is None:
            return
        await self._conn.session_update(session_id=session_id, update=update)


async def run_acp_server(
    *,
    spec_path: Path | None = None,
    harness: str = "",
    harness_dir: Path | None = None,
    provider: str = "",
    model: str = "",
    protocol_version: str = "auto",
    approval_mode: str = "auto",
) -> None:
    """Serve SuperQode as an ACP agent on stdio until the client disconnects."""
    agent = SuperQodeAcpAgent(
        spec_path=spec_path,
        harness=harness,
        harness_dir=harness_dir,
        provider=provider,
        model=model,
        approval_mode=approval_mode,
    )
    from .server_v2 import SuperQodeAcpV2Agent
    from .transport import run_dual_agent

    await run_dual_agent(
        agent,
        lambda: SuperQodeAcpV2Agent(
            spec_path=spec_path,
            harness=harness,
            harness_dir=harness_dir,
            provider=provider,
            model=model,
            approval_mode=approval_mode,
        ),
        supported_versions=(1, 2) if protocol_version == "auto" else (int(protocol_version),),
    )
