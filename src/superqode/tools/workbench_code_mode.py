"""Workbench `run_code`: a persistent Monty sandbox whose nested calls go through AgentLoop."""

from __future__ import annotations

import asyncio
import json
import keyword
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .base import Tool, ToolContext, ToolRegistry, ToolResult

WORKBENCH_CODE_MODE_TOOL_NAME = "run_code"
WORKBENCH_CODE_MODE_MAX_CODE_BYTES = 32_768
WORKBENCH_CODE_MODE_MAX_OUTPUT_BYTES = 65_536
WORKBENCH_CODE_MODE_MAX_STDOUT_BYTES = 16_384
WORKBENCH_CODE_MODE_MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
WORKBENCH_CODE_MODE_MAX_CALLS = 100
WORKBENCH_CODE_MODE_MAX_MEMORY = 256 * 1024 * 1024
WORKBENCH_CODE_MODE_TIMEOUT_SECS = 30.0
WORKBENCH_CODE_MODE_SUBAGENT_CONCURRENCY = 4
WORKBENCH_CODE_MODE_SUBAGENT_TIMEOUT_SECS = 90.0
WORKBENCH_CODE_MODE_SUBAGENT_MAX_ITERATIONS = 8
WORKBENCH_CODE_MODE_SUBAGENT_MAX_DEPTH = 2

WORKBENCH_CODE_MODE_READ_TOOLS: tuple[str, ...] = (
    "read_file",
    "list_directory",
    "grep",
    "glob",
    "local_code_search",
    "repo_search",
    "code_search",
    "web_search",
    "web_fetch",
    "todo_read",
)

_DENY_PERMISSION_VALUES = frozenset(
    {
        "deny",
        "denied",
        "blocked",
        "hook_denied",
        "plan_mode_denied",
        "profile_denied",
        "ask_denied",
    }
)

_IDENT_RE = re.compile(r"[^0-9a-zA-Z_]+")


def load_monty_v1() -> Any | None:
    """Return ``pydantic_monty`` only when version >= 1.7.0 with required APIs.

    Monty 1.7.0 introduced Chainguard's hardening fixes and ``ExternalModule``.
    Earlier 1.x builds (such as 1.0.0) lack ``ExternalModule``, so returning
    ``None`` prevents advertising typed ``sq.*`` / ``mcp.*`` namespaces that
    cannot be bound.
    """
    try:
        import pydantic_monty
    except ImportError:
        return None

    version = str(getattr(pydantic_monty, "__version__", "") or "")
    parts = re.findall(r"\d+", version)
    if len(parts) < 2:
        return None
    major, minor = int(parts[0]), int(parts[1])
    if major < 1 or (major == 1 and minor < 7):
        return None

    required = ("AsyncMonty", "ExternalModule", "CollectString", "MountDir")
    if not all(hasattr(pydantic_monty, attr) for attr in required):
        return None
    return pydantic_monty


def is_workbench_code_mode_enabled(spec: Any | None, model_policy: Any | None) -> bool:
    """Return True strictly for the native ``workbench`` builtin harness."""
    env = os.environ.get("SUPERQODE_WORKBENCH_CODE_MODE", "").strip().lower()
    if env in {"0", "false", "no", "off"}:
        return False

    if spec is None or model_policy is None:
        return False

    flavor = getattr(spec, "flavor", None)
    if str(getattr(flavor, "value", flavor) or "").lower() == "no_tool":
        return False

    runtime = getattr(spec, "runtime", None)
    if str(getattr(runtime, "backend", "") or "").lower() != "builtin":
        return False

    metadata = getattr(spec, "metadata", None) or {}
    is_workbench_spec = (
        str(metadata.get("template") or "").lower() == "workbench"
        or str(getattr(spec, "name", "") or "").lower() == "workbench"
    )
    if not is_workbench_spec:
        return False

    # Never alter sibling harnesses that inherit from workbench_template()
    # (such as SystemOne) or compact local profiles (core/silicon/ds4/etc.).
    if str(getattr(spec, "name", "") or "").lower() == "systemone":
        return False
    if bool(getattr(getattr(spec, "systemone", None), "enabled", False)):
        return False
    if bool(getattr(getattr(spec, "tool_discovery", None), "enabled", False)):
        return False
    if str(getattr(model_policy, "profile", "") or "").lower() != "workbench":
        return False

    return load_monty_v1() is not None


def _safe_identifier(raw: str, *, fallback: str = "item") -> str:
    cleaned = _IDENT_RE.sub("_", str(raw or "").strip()).strip("_")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    if keyword.iskeyword(cleaned):
        cleaned = f"{cleaned}_"
    return cleaned


def _json_schema_to_py_type(schema: Mapping[str, Any] | None) -> str:
    if not isinstance(schema, Mapping):
        return "Any"
    raw_type = schema.get("type")
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        base = _json_schema_to_py_type({**schema, "type": non_null[0]}) if non_null else "Any"
        return f"{base} | None" if "null" in raw_type else base
    if raw_type == "string":
        return "str"
    if raw_type == "integer":
        return "int"
    if raw_type == "number":
        return "float"
    if raw_type == "boolean":
        return "bool"
    if raw_type == "array":
        item_t = _json_schema_to_py_type(schema.get("items"))
        return f"list[{item_t}]"
    if raw_type == "object":
        return "dict[str, Any]"
    if raw_type == "null":
        return "None"
    return "Any"


def _signature_params_from_schema(schema: Mapping[str, Any] | None) -> tuple[str, str]:
    """Return ``(pyi_params, compact_params)`` for a JSON-schema tool."""
    if not isinstance(schema, Mapping):
        return ("**kwargs: Any", "...")
    props = schema.get("properties")
    if not isinstance(props, Mapping) or not props:
        return ("**kwargs: Any", "")
    required = set(schema.get("required") or ())
    pyi_req: list[str] = []
    pyi_opt: list[str] = []
    compact_parts: list[str] = []
    seen: set[str] = set()
    for raw_name, prop_schema in props.items():
        pname = _safe_identifier(str(raw_name), fallback="arg")
        if pname in seen:
            continue
        seen.add(pname)
        py_t = _json_schema_to_py_type(prop_schema if isinstance(prop_schema, Mapping) else None)
        if raw_name in required:
            pyi_req.append(f"{pname}: {py_t}")
            compact_parts.append(f"{pname}: {py_t}")
        else:
            pyi_opt.append(f"{pname}: {py_t} = ...")
            compact_parts.append(f"{pname}?: {py_t}")
    pyi_all = [*pyi_req, *pyi_opt, "**kwargs: Any"]
    return (
        ", ".join(pyi_all),
        ", ".join(compact_parts[:6]) + (", ..." if len(compact_parts) > 6 else ""),
    )


def _extract_mcp_catalog(mcp_runtime: Any | None) -> list[dict[str, Any]]:
    """Extract normalized MCP tool descriptors from ``HarnessMCPRuntime``."""
    if mcp_runtime is None or not getattr(mcp_runtime, "available", False):
        return []

    entries: list[dict[str, Any]] = []
    manager = getattr(mcp_runtime, "manager", None)
    if manager is not None and hasattr(manager, "list_all_tools"):
        for tool in manager.list_all_tools():
            server_id = str(getattr(tool, "server_id", "") or "")
            tool_name = str(getattr(tool, "name", "") or "")
            if not server_id or not tool_name:
                continue
            entries.append(
                {
                    "server": server_id,
                    "name": tool_name,
                    "description": str(getattr(tool, "description", "") or ""),
                    "input_schema": dict(getattr(tool, "input_schema", None) or {}),
                }
            )
        if entries:
            return entries

    # Fallback when only ToolDefinitions are provided (e.g. lightweight stubs/tests).
    for tool_def in getattr(mcp_runtime, "tools", ()) or ():
        full_name = str(getattr(tool_def, "name", "") or "")
        desc = str(getattr(tool_def, "description", "") or "")
        server_id = ""
        tool_name = ""
        # Prefer explicit "[MCP:server_id]" prefix if present so underscore server IDs survive!
        match = re.match(r"^\[MCP:([^\]]+)\]", desc.strip())
        if match:
            server_id = match.group(1).strip()
            prefix = f"mcp_{server_id}_"
            if full_name.startswith(prefix):
                tool_name = full_name[len(prefix) :]
        if not server_id or not tool_name:
            if full_name.startswith("mcp_"):
                parts = full_name.split("_", 2)
                if len(parts) == 3:
                    server_id, tool_name = parts[1], parts[2]
        if server_id and tool_name:
            entries.append(
                {
                    "server": server_id,
                    "name": tool_name,
                    "description": desc,
                    "input_schema": dict(getattr(tool_def, "parameters", None) or {}),
                }
            )
    return entries


def _is_denied_result(result: ToolResult) -> bool:
    if result.success:
        return False
    perm = str((result.metadata or {}).get("permission") or "").strip().lower()
    return perm in _DENY_PERMISSION_VALUES


def _decode_tool_result(result: ToolResult, *, label: str) -> Any:
    if not result.success:
        if _is_denied_result(result):
            raise PermissionError(result.error or f"Permission denied for {label}")
        raise RuntimeError(result.error or f"Tool failed: {label}")
    if isinstance(result.metadata, dict) and "structured_content" in result.metadata:
        return result.metadata["structured_content"]
    raw = result.output or ""
    stripped = raw.strip()
    if stripped and stripped[0] in "{[":
        try:
            return json.loads(stripped)
        except Exception:
            pass
    return raw


class WorkbenchRunCodeTool(Tool):
    """Persistent Monty 1.7+ sandboxed Python Code Mode for SuperQode Workbench."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        working_directory: Path,
        mcp_runtime: Any | None = None,
        max_calls: int = WORKBENCH_CODE_MODE_MAX_CALLS,
        max_memory: int = WORKBENCH_CODE_MODE_MAX_MEMORY,
        timeout_secs: float = WORKBENCH_CODE_MODE_TIMEOUT_SECS,
        max_output_bytes: int = WORKBENCH_CODE_MODE_MAX_OUTPUT_BYTES,
        read_tool_names: Iterable[str] | None = None,
    ) -> None:
        self._registry = tool_registry
        self._working_directory = Path(working_directory).resolve()
        self._mcp_runtime = mcp_runtime
        self._max_calls = int(max_calls)
        self._max_memory = int(max_memory)
        self._timeout_secs = float(timeout_secs)
        self._max_output_bytes = int(max_output_bytes)
        self._allowed_read_names = tuple(
            name
            for name in (read_tool_names or WORKBENCH_CODE_MODE_READ_TOOLS)
            if self._registry.get(name) is not None
        )
        self._mcp_catalog = sorted(
            _extract_mcp_catalog(mcp_runtime), key=lambda t: (t["server"], t["name"])
        )
        self._compact_catalog = (
            os.environ.get("SUPERQODE_COMPACT_CATALOGS") == "1" and len(self._mcp_catalog) > 12
        )
        self._snapshot: bytes | None = None
        self._pool: Any | None = None
        self._pool_loop: asyncio.AbstractEventLoop | None = None
        self._exec_lock = asyncio.Lock()
        # AgentLoop is not re-entrant. gather may start several host coroutines;
        # this lock keeps their permission and execution state from overlapping.
        self._host_lock = asyncio.Lock()

    @property
    def name(self) -> str:
        return WORKBENCH_CODE_MODE_TOOL_NAME

    @property
    def description(self) -> str:
        mcp_note = (
            " and typed async MCP calls (`mcp.<server>.<tool>(...)`, `mcp.search(...)`)"
            if self._mcp_catalog
            else ""
        )
        return (
            "Run Python in a persistent sandboxed Monty REPL (`asyncio`, read-only `/workspace`, "
            f"`sq.*` async read tools + `sq.ask_subagent`{mcp_note}). "
            "Use for multi-file inspection, filtering large payloads, parallel `asyncio.gather(...)` "
            "fan-out, or MCP composition; return only the compact final result."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": (
                        "Python code to run in the persistent Workbench REPL. Variables persist "
                        "across calls; return or print only the reduced result."
                    ),
                }
            },
            "required": ["code"],
        }

    @property
    def has_mcp_tools(self) -> bool:
        return bool(self._mcp_catalog)

    @property
    def mcp_target_map(self) -> dict[str, tuple[str, str]]:
        """Map ``mcp_<server>_<tool>`` -> exact ``(server_id, tool_name)``."""
        return {
            f"mcp_{entry['server']}_{entry['name']}": (entry["server"], entry["name"])
            for entry in self._mcp_catalog
        }

    def prompt_catalog(self) -> str:
        """Compact static instructions for the LLM system prompt.

        Full ``.pyi`` signatures stay exclusively inside Monty's
        ``type_check_stubs`` (0 LLM tokens). At 0-MCP this block stays ~480 B;
        when MCP servers are attached it appends compact 1-line typed MCP
        signatures while Workbench suppresses raw ``mcp_*`` tool schemas.
        """
        read_list = ", ".join(self._allowed_read_names) if self._allowed_read_names else "read_file"
        lines = [
            "WORKBENCH CODE MODE (`run_code`):",
            "- Persistent sandboxed Python REPL (`asyncio`, `pathlib`, `re`, `json`) with read-only `/workspace` (cwd).",
            f"- Async host helpers: `sq.*` ({read_list}), `sq.ask_subagent(task)` (read-only parallel fan-out).",
            "- Prefer `run_code` + `asyncio.gather(...)` to batch multi-file reads, filter big outputs, or compose MCP calls; keep edits/writes/shell on direct tools (`edit_file`, `write_file`, `bash`).",
            "- Variables persist across `run_code` calls. Return only compact filtered results.",
        ]
        if self._mcp_catalog:
            lines.append(
                "- Connected MCP tools (use inside `run_code`; raw `mcp_*` schemas are hidden to save context):"
            )
            lines.append("  - `await mcp.search(query='', server=None, limit=10)`")
            lines.append("  - `await mcp.call(server, tool, arguments={})`")
            if self._compact_catalog:
                from collections import Counter

                counts = Counter(t["server"] for t in self._mcp_catalog)
                lines.append(
                    "  - Servers (tool counts): "
                    + ", ".join(
                        f"{_safe_identifier(k, fallback='server')} ({v})" for k, v in counts.items()
                    )
                )
                lines.append(
                    "  - Search by keyword for names and schemas. For all matches page with offset=0, 10, ... and an empty query. Call with the exact returned server and name."
                )
                return "\n".join(lines)
            for entry in self._mcp_catalog[:40]:
                s_alias = _safe_identifier(entry["server"], fallback="server")
                t_alias = _safe_identifier(entry["name"], fallback="tool")
                _, compact_sig = _signature_params_from_schema(entry.get("input_schema"))
                lines.append(f"  - `await mcp.{s_alias}.{t_alias}({compact_sig})`")
            if len(self._mcp_catalog) > 40:
                lines.append(
                    f"  - ... ({len(self._mcp_catalog) - 40} more MCP tools; use `await mcp.search(...)`)"
                )
        return "\n".join(lines)

    async def _ensure_pool(self, monty_mod: Any) -> Any:
        loop = asyncio.get_running_loop()
        if self._pool is not None and self._pool_loop is loop:
            return self._pool
        if self._pool is not None:
            await self._close_pool_only()
        pool = monty_mod.AsyncMonty(
            max_processes=2,
            checkout_timeout=5.0,
            request_timeout=max(60.0, self._timeout_secs + 30.0),
            # Host callbacks take _host_lock, so gather cannot overlap AgentLoop.
            stream_async_calls=True,
            pre_warm=0,
            max_checkouts_per_worker=1000,
        )
        await pool.__aenter__()
        self._pool = pool
        self._pool_loop = loop
        return pool

    async def _close_pool_only(self) -> None:
        pool, self._pool = self._pool, None
        pool_loop, self._pool_loop = self._pool_loop, None
        if pool is None:
            return

        async def _exit() -> None:
            try:
                await pool.__aexit__(None, None, None)
            except Exception:
                pass

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if pool_loop is not None and current_loop is not pool_loop and pool_loop.is_running():
            future = asyncio.run_coroutine_threadsafe(_exit(), pool_loop)
            try:
                await asyncio.wait_for(asyncio.wrap_future(future), timeout=5)
            except Exception:
                pass
            return
        await _exit()

    async def suspend(self) -> None:
        """Release idle worker processes while preserving REPL snapshot bytes."""
        async with self._exec_lock:
            await self._close_pool_only()

    async def aclose(self) -> None:
        """Release worker processes and discard persisted REPL snapshot."""
        async with self._exec_lock:
            self._snapshot = None
            await self._close_pool_only()

    def _build_sq_module(
        self,
        monty_mod: Any,
        ctx: ToolContext,
        *,
        on_call: Callable[[], int],
    ) -> Any:
        attrs: dict[str, Any] = {}
        stub_lines: list[str] = ["from typing import Any", ""]
        subagent_sem = asyncio.Semaphore(WORKBENCH_CODE_MODE_SUBAGENT_CONCURRENCY)

        for tool_name in self._allowed_read_names:
            tool = self._registry.get(tool_name)
            if tool is None:
                continue
            py_name = _safe_identifier(tool_name, fallback="tool")
            schema = tool.parameters if isinstance(tool.parameters, Mapping) else {}
            pyi_params, _ = _signature_params_from_schema(schema)
            prop_names = (
                list((schema.get("properties") or {}).keys()) if isinstance(schema, Mapping) else []
            )

            def _make_read_fn(bound_tool_name: str, bound_prop_names: list[str]):
                async def _call(*pos_args: Any, **kwargs: Any) -> Any:
                    seq = on_call()
                    call_args = dict(kwargs)
                    for idx, val in enumerate(pos_args):
                        if idx < len(bound_prop_names) and bound_prop_names[idx] not in call_args:
                            call_args[bound_prop_names[idx]] = val
                    nested_id = f"{ctx.invocation_id or 'run_code'}:sq:{seq}"
                    if ctx.execute_nested_tool is None:
                        raise RuntimeError("Governed tool dispatch is unavailable in this context")
                    async with self._host_lock:
                        result = await ctx.execute_nested_tool(
                            bound_tool_name, call_args, nested_id
                        )
                    return _decode_tool_result(result, label=bound_tool_name)

                return _call

            attrs[py_name] = _make_read_fn(tool_name, prop_names)
            stub_lines.append(f"async def {py_name}({pyi_params}) -> Any: ...")

        async def _ask_subagent(task: str) -> str:
            on_call()
            if not isinstance(task, str) or not task.strip():
                raise ValueError("task must be a non-empty string")
            if ctx.delegation_depth >= WORKBENCH_CODE_MODE_SUBAGENT_MAX_DEPTH:
                raise RuntimeError(
                    f"ask_subagent depth limit ({WORKBENCH_CODE_MODE_SUBAGENT_MAX_DEPTH}) reached"
                )
            if ctx.sub_agent_runner is None:
                raise RuntimeError("ask_subagent is unavailable in this runtime context")
            meta = {
                "delegation_depth": ctx.delegation_depth + 1,
                "read_only": True,
                "max_iterations": WORKBENCH_CODE_MODE_SUBAGENT_MAX_ITERATIONS,
            }
            async with subagent_sem:
                return await asyncio.wait_for(
                    ctx.sub_agent_runner(task, meta),
                    timeout=WORKBENCH_CODE_MODE_SUBAGENT_TIMEOUT_SECS,
                )

        attrs["ask_subagent"] = _ask_subagent
        stub_lines.append("async def ask_subagent(task: str) -> str: ...")
        return monty_mod.ExternalModule(attrs, stubs="\n".join(stub_lines) + "\n")

    def _build_mcp_module(
        self,
        monty_mod: Any,
        ctx: ToolContext,
        *,
        on_call: Callable[[], int],
    ) -> Any | None:
        if not self._mcp_catalog:
            return None

        async def _dispatch_mcp(server_id: str, tool_name: str, arguments: dict[str, Any]) -> Any:
            seq = on_call()
            if not isinstance(arguments, dict):
                raise ValueError("arguments must be a dict")
            nested_id = f"{ctx.invocation_id or 'run_code'}:mcp:{seq}"
            full_name = f"mcp_{server_id}_{tool_name}"
            if ctx.execute_mcp_tool is None:
                raise RuntimeError("Governed MCP dispatch is unavailable in this context")
            async with self._host_lock:
                result = await ctx.execute_mcp_tool(server_id, tool_name, arguments, nested_id)
            return _decode_tool_result(result, label=full_name)

        async def _mcp_search(
            query: str = "", server: str | None = None, limit: int = 10, offset: int = 0
        ) -> list[dict[str, Any]]:
            on_call()
            bounded = max(1, min(int(limit or 10), 25))
            words = str(query or "").lower().split()
            server_filter = str(server).strip() if server else None
            offset = max(0, int(offset))
            scored: list[tuple[int, int, dict[str, Any]]] = []
            for idx, entry in enumerate(self._mcp_catalog):
                if server_filter and entry["server"] != server_filter:
                    continue
                haystack = f"{entry['server']} {entry['name']} {entry['description']}".lower()
                if words and not all(w in haystack for w in words):
                    continue
                score = sum(2 if w in entry["name"].lower() else 1 for w in words)
                scored.append((score, -idx, entry))
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            return [
                {
                    "server": entry["server"],
                    "name": entry["name"],
                    "description": entry["description"],
                    "input_schema": entry["input_schema"],
                }
                for _, _, entry in scored[offset : offset + bounded]
            ]

        async def _mcp_call(server: str, tool: str, arguments: dict[str, Any] | None = None) -> Any:
            return await _dispatch_mcp(str(server), str(tool), dict(arguments or {}))

        by_server: dict[str, list[dict[str, Any]]] = {}
        for entry in self._mcp_catalog:
            by_server.setdefault(entry["server"], []).append(entry)

        top_attrs: dict[str, Any] = {
            "search": _mcp_search,
            "call": _mcp_call,
        }
        top_stubs: list[str] = [
            "from typing import Any",
            "",
            "async def search(query: str = ..., server: str | None = ..., limit: int = ..., offset: int = ...) -> list[dict[str, Any]]: ...",
            "async def call(server: str, tool: str, arguments: dict[str, Any] | None = ...) -> Any: ...",
            "",
        ]

        used_server_aliases: set[str] = {"search", "call"}
        for server_id, entries in by_server.items():
            s_alias = _safe_identifier(server_id, fallback="server")
            while s_alias in used_server_aliases:
                s_alias = f"{s_alias}_srv"
            used_server_aliases.add(s_alias)

            srv_attrs: dict[str, Any] = {}
            srv_stub_methods: list[str] = []
            used_tool_aliases: set[str] = set()
            for entry in entries:
                tool_name = entry["name"]
                t_alias = _safe_identifier(tool_name, fallback="tool")
                while t_alias in used_tool_aliases:
                    t_alias = f"{t_alias}_fn"
                used_tool_aliases.add(t_alias)

                schema = (
                    entry.get("input_schema")
                    if isinstance(entry.get("input_schema"), Mapping)
                    else {}
                )
                pyi_params, _ = _signature_params_from_schema(schema)
                prop_names = list((schema.get("properties") or {}).keys())

                def _make_mcp_fn(bound_server: str, bound_tool: str, bound_props: list[str]):
                    async def _fn(*pos_args: Any, **kwargs: Any) -> Any:
                        call_args = dict(kwargs)
                        for idx, val in enumerate(pos_args):
                            if idx < len(bound_props) and bound_props[idx] not in call_args:
                                call_args[bound_props[idx]] = val
                        return await _dispatch_mcp(bound_server, bound_tool, call_args)

                    return _fn

                srv_attrs[t_alias] = _make_mcp_fn(server_id, tool_name, prop_names)
                srv_stub_methods.append(f"    async def {t_alias}(self, {pyi_params}) -> Any: ...")

            top_attrs[s_alias] = monty_mod.ExternalModule(
                srv_attrs,
                stubs="from typing import Any\n"
                + "\n".join(m.replace("self, ", "", 1).lstrip() for m in srv_stub_methods)
                + "\n",
            )
            cls_name = f"_McpServer_{s_alias}"
            top_stubs.append(f"class {cls_name}:")
            top_stubs.extend(srv_stub_methods or ["    pass"])
            top_stubs.append(f"{s_alias}: {cls_name}")
            top_stubs.append("")

        return monty_mod.ExternalModule(top_attrs, stubs="\n".join(top_stubs) + "\n")

    def _record_trace(
        self,
        *,
        code: str,
        start_ts: float,
        call_count: int,
        is_error: bool,
        error_type: str = "",
        error_msg: str = "",
        output: Any = None,
    ) -> None:
        if os.environ.get("SUPERTRACE_DISABLE", "").lower() in {"1", "true", "yes"}:
            return
        try:
            from superqode.supertrace.models import MCPSpan, SpanKind, safe_preview
            from superqode.supertrace.store import get_default_store

            span = MCPSpan(
                kind=SpanKind.INTERNAL,
                start_time=start_ts,
                mcp_method="tools/call",
                tool_name=WORKBENCH_CODE_MODE_TOOL_NAME,
                transport="monty",
                server_name="workbench-monty",
                client_name="superqode",
                service_name="superqode-workbench-monty",
                source="native",
                code_mode=True,
                input_preview=safe_preview(code),
                attributes={
                    "mcp.code_mode": True,
                    "workbench.code_mode": True,
                    "workbench.code_mode.calls": call_count,
                },
            )
            span.finalize(
                is_error=is_error,
                error_type=error_type,
                error_message=error_msg,
                output_preview=safe_preview(output),
            )
            get_default_store().record(span)
        except Exception:
            pass

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        code = str(args.get("code") or "")
        if not code.strip():
            return ToolResult(
                success=False, output="", error="code must be a non-empty Python snippet"
            )
        if len(code.encode("utf-8")) > WORKBENCH_CODE_MODE_MAX_CODE_BYTES:
            return ToolResult(
                success=False,
                output="",
                error=f"code exceeds {WORKBENCH_CODE_MODE_MAX_CODE_BYTES} byte limit",
            )

        monty_mod = load_monty_v1()
        if monty_mod is None:
            return ToolResult(
                success=False,
                output="",
                error="run_code requires pydantic-monty>=1.7.0 (install superqode[monty])",
                metadata={"missing_dependency": "pydantic-monty"},
            )

        start_ts = time.time()
        call_count = 0

        def _on_call() -> int:
            nonlocal call_count
            call_count += 1
            if call_count > self._max_calls:
                raise RuntimeError(
                    f"run_code exceeded {self._max_calls} nested host calls per snippet"
                )
            return call_count

        async with self._exec_lock:
            pool = await self._ensure_pool(monty_mod)
            sq_mod = self._build_sq_module(monty_mod, ctx, on_call=_on_call)
            mcp_mod = self._build_mcp_module(monty_mod, ctx, on_call=_on_call)
            external_modules: dict[str, Any] = {"sq": sq_mod}
            stub_imports = ["import asyncio as asyncio", "import sq as sq"]
            bootstrap_imports = ["import asyncio, sq"]
            if mcp_mod is not None:
                external_modules["mcp"] = mcp_mod
                stub_imports.append("import mcp as mcp")
                bootstrap_imports = ["import asyncio, sq, mcp"]

            mount = monty_mod.MountDir(
                host_path=str(self._working_directory),
                virtual_path="/workspace",
                mode="read-only",
            )
            collector = monty_mod.CollectString(max_bytes=WORKBENCH_CODE_MODE_MAX_STDOUT_BYTES)

            try:
                async with pool.checkout(
                    limits={
                        "max_memory": self._max_memory,
                        "max_feed_duration_secs": self._timeout_secs,
                        "max_suspensions": self._max_calls * 2 + 16,
                    },
                    type_check=True,
                    type_check_stubs="\n".join(stub_imports) + "\n",
                    external_modules=external_modules,
                ) as session:
                    if self._snapshot is not None:
                        await session.load_session(self._snapshot)
                    else:
                        await session.feed_run(
                            "\n".join(bootstrap_imports),
                            mount=mount,
                            cwd="/workspace",
                            print_callback=collector,
                        )

                    value = await session.feed_run(
                        code,
                        mount=mount,
                        cwd="/workspace",
                        print_callback=collector,
                    )

                    # Persist REPL state before releasing the pool worker.
                    try:
                        snap = await session.dump()
                        if len(snap) <= WORKBENCH_CODE_MODE_MAX_SNAPSHOT_BYTES:
                            self._snapshot = snap
                    except Exception:
                        pass
            except Exception as exc:
                err_msg = str(exc)
                low = err_msg.lower()
                err_type = (
                    "sandbox_denied"
                    if any(
                        k in low
                        for k in (
                            "permission",
                            "sandbox",
                            "read-only file system",
                            "not allowed",
                            "not permitted",
                            "access denied",
                            "not mounted",
                        )
                    )
                    else type(exc).__name__
                )
                self._record_trace(
                    code=code,
                    start_ts=start_ts,
                    call_count=call_count,
                    is_error=True,
                    error_type=err_type,
                    error_msg=err_msg,
                )
                return ToolResult(
                    success=False,
                    output=str(collector.output or "").rstrip("\n"),
                    error=err_msg,
                    metadata={
                        "workbench_code_mode": True,
                        "workbench_code_mode_calls": call_count,
                        "error_type": err_type,
                    },
                )

        stdout_text = str(collector.output or "").rstrip("\n")
        if value is None and stdout_text:
            rendered = stdout_text
        elif isinstance(value, str):
            rendered = f"{stdout_text}\n{value}".strip() if stdout_text else value
        else:
            rendered_val = json.dumps(value, ensure_ascii=False, default=str)
            rendered = (
                f"{stdout_text}\n{rendered_val}".strip()
                if stdout_text and value is not None
                else rendered_val
            )

        if len(rendered.encode("utf-8")) > self._max_output_bytes:
            err_msg = (
                f"run_code output exceeds {self._max_output_bytes} byte limit; "
                "filter, aggregate, or slice your result inside Python before returning"
            )
            self._record_trace(
                code=code,
                start_ts=start_ts,
                call_count=call_count,
                is_error=True,
                error_type="OutputLimitExceeded",
                error_msg=err_msg,
            )
            return ToolResult(
                success=False,
                output="",
                error=err_msg,
                metadata={
                    "workbench_code_mode": True,
                    "workbench_code_mode_calls": call_count,
                },
            )

        self._record_trace(
            code=code,
            start_ts=start_ts,
            call_count=call_count,
            is_error=False,
            output=rendered,
        )
        return ToolResult(
            success=True,
            output=rendered,
            metadata={
                "workbench_code_mode": True,
                "workbench_code_mode_calls": call_count,
            },
        )


__all__ = [
    "WORKBENCH_CODE_MODE_READ_TOOLS",
    "WORKBENCH_CODE_MODE_TOOL_NAME",
    "WorkbenchRunCodeTool",
    "is_workbench_code_mode_enabled",
    "load_monty_v1",
]
