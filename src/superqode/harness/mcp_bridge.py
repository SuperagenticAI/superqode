"""Harness-local MCP server declarations for runtime backends."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
import json
import os

from superqode.mcp.client import MCPClientManager
from superqode.mcp.config import MCPServerConfig, _parse_server_config, resolve_mcp_config
from superqode.mcp.search import BM25Search, MCPToolMatch, keyword_search
from pathlib import Path
from superqode.providers.gateway.base import ToolDefinition
from superqode.tools.base import Tool, ToolContext, ToolResult

from .spec import HarnessSpec

# Above this many MCP tools, Workbench advertises mcp_search + mcp_execute
# instead of every schema. Override with runtime config
# ``mcp_tool_search_threshold`` or SUPERQODE_MCP_TOOL_SEARCH_THRESHOLD.
DEFAULT_MCP_TOOL_SEARCH_THRESHOLD = 20
MCP_TOOL_SEARCH_THRESHOLD_ENV = "SUPERQODE_MCP_TOOL_SEARCH_THRESHOLD"


@dataclass(slots=True)
class HarnessMCPRuntime:
    """Resolved MCP manager, tool definitions, and execution adapter."""

    manager: MCPClientManager | None = None
    tools: list[ToolDefinition] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    silicon_allowlist: dict[str, frozenset[str]] = field(default_factory=dict)
    # True when the catalogue is behind mcp_search/mcp_execute. ``tools`` then
    # holds only tools from servers marked ``alwaysLoad``.
    deferred: bool = False
    catalog: list[ToolDefinition] = field(default_factory=list)

    def silicon_tools(self):
        if self.manager is None:
            return []
        return [
            tool
            for tool in self.manager.list_all_tools()
            if tool.name in self.silicon_allowlist.get(tool.server_id, ())
        ]

    @property
    def available(self) -> bool:
        return bool(self.tools) or self.deferred

    @property
    def tool_count(self) -> int:
        """Every MCP tool this runtime can run, advertised or behind search."""
        return len(self.catalog) if self.deferred else len(self.tools)

    def search_tools(
        self, query: str, *, limit: int = 10, server: str | None = None
    ) -> list[MCPToolMatch]:
        """Rank connected MCP tools for a query (BM25, keyword fallback)."""
        if self.manager is None:
            return []
        candidates = [
            MCPToolMatch(
                server=tool.server_id,
                name=f"mcp_{tool.server_id}_{tool.name}",
                description=tool.description or "",
                input_schema=tool.input_schema or {"type": "object", "properties": {}},
                original_name=tool.name,
            )
            for tool in self.manager.list_all_tools()
            if not server or tool.server_id == server
        ]
        return BM25Search.search(candidates, query, limit) or keyword_search(
            candidates, query, limit
        )

    def has_tool(self, server_id: str, tool_name: str) -> bool:
        return self.manager is not None and self.manager.get_tool(server_id, tool_name) is not None

    def deferred_tool_objects(self) -> list[Tool]:
        """The two tools Workbench registers when the catalogue is deferred."""
        return [HarnessMCPSearchTool(self), HarnessMCPExecuteTool(self)] if self.deferred else []

    async def execute(
        self,
        server_id: str,
        tool_name: str,
        args: dict[str, Any],
        *,
        timeout=None,
        on_progress: Callable[[Any], Any] | None = None,
    ) -> ToolResult:
        if self.manager is None:
            return ToolResult(success=False, output="", error="MCP manager is not initialized")
        result = await self.manager.execute_tool(
            server_id,
            tool_name,
            args,
            timeout=timeout,
            **({"on_progress": on_progress} if on_progress is not None else {}),
        )
        if result.is_error:
            return ToolResult(
                success=False,
                output="",
                error=result.error_message
                or _format_mcp_content(result.content)
                or "MCP tool error",
            )
        return ToolResult(
            success=True,
            output=_format_mcp_content(result.content)
            or (
                json.dumps(result.structured_content)
                if result.structured_content is not None
                else ""
            ),
            metadata={
                "mcp_server": server_id,
                "mcp_tool": tool_name,
                "content": result.content,
                **(
                    {"structured_content": result.structured_content}
                    if result.structured_content is not None
                    else {}
                ),
            },
        )

    async def close(self) -> None:
        if self.manager is not None:
            await self.manager.__aexit__(None, None, None)
            self.manager = None


async def create_harness_mcp_runtime(
    spec: HarnessSpec, *, cwd: Path | None = None
) -> HarnessMCPRuntime:
    """Create connected MCP runtime support from ``spec.runtime.config``."""
    config = spec.runtime.config
    silicon = spec.model_policy.profile == "silicon"
    allowlist = {}
    if silicon:
        values = config.get("silicon_mcp", {})
        if not values:
            return HarnessMCPRuntime()
        if not isinstance(values, dict) or any(
            not isinstance(names, (list, tuple))
            or not names
            or not all(isinstance(name, str) and name for name in names)
            for names in values.values()
        ):
            raise ValueError("Silicon MCP requires a map of servers to allowed tools")
        if not spec.execution_policy.allow_network:
            raise ValueError("Enable network access explicitly to use Silicon MCP servers")
        if "execute" not in (spec.agents[0].tools if spec.agents else ()):
            raise ValueError("Add execute to the Silicon tool list to use MCP")
        allowlist = {server: frozenset(names) for server, names in values.items()}
    else:
        _use_tool_search(config, 0)  # reject a bad tool search setting before connecting
    resolution = resolve_mcp_config(config, cwd=cwd)
    servers = {
        name: server
        for name, server in resolution.servers.items()
        if not silicon or name in allowlist
    }
    if silicon and set(allowlist) - servers.keys():
        raise ValueError("Configure each server named in silicon_mcp before starting")
    if not servers:
        return HarnessMCPRuntime(errors=resolution.errors)

    manager = MCPClientManager()
    runtime = HarnessMCPRuntime(
        manager=manager, errors=list(resolution.errors), silicon_allowlist=allowlist
    )
    try:
        await manager.__aenter__()
        for server in servers.values():
            manager.add_server(server)
        results = await manager.connect_all()
        for server_id, ok in sorted(results.items()):
            if not ok:
                runtime.errors.append(f"MCP server {server_id!r} did not connect")
        if silicon:
            # Silicon keeps its own allowlisted search/execute path.
            runtime.tools = []
            return runtime
        listed = manager.list_all_tools()
        definitions = [_tool_definition(tool) for tool in listed]
        if _use_tool_search(config, len(definitions)):
            always = {sid for sid, server in servers.items() if server.always_load}
            runtime.deferred = True
            runtime.catalog = definitions
            runtime.tools = [
                definition
                for tool, definition in zip(listed, definitions)
                if tool.server_id in always
            ]
        else:
            runtime.tools = definitions
        return runtime
    except Exception as exc:
        runtime.errors.append(str(exc))
        await runtime.close()
        return runtime


def _tool_definition(tool) -> ToolDefinition:
    return ToolDefinition(
        name=f"mcp_{tool.server_id}_{tool.name}",
        description=f"[MCP:{tool.server_id}] {tool.description}",
        parameters=tool.input_schema or {"type": "object", "properties": {}},
    )


def mcp_tool_search_threshold(config: dict[str, Any]) -> int:
    """Tool count above which Workbench switches to MCP tool search."""
    raw = config.get("mcp_tool_search_threshold")
    if raw is None:
        env = os.environ.get(MCP_TOOL_SEARCH_THRESHOLD_ENV, "").strip()
        return int(env) if env.isdigit() else DEFAULT_MCP_TOOL_SEARCH_THRESHOLD
    try:
        if isinstance(raw, bool):
            raise TypeError
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError("mcp_tool_search_threshold must be a whole number") from None
    if value < 0:
        raise ValueError("mcp_tool_search_threshold must be zero or more")
    return value


def _use_tool_search(config: dict[str, Any], tool_count: int) -> bool:
    """``mcp_tool_search``: "auto" (default), "always"/true, or "never"/false."""
    mode = config.get("mcp_tool_search", "auto")
    if mode is True or mode == "always":
        return tool_count > 0
    if mode is False or mode == "never":
        return False
    if mode != "auto":
        raise ValueError('mcp_tool_search must be "auto", "always", or "never"')
    return tool_count > mcp_tool_search_threshold(config)


class HarnessMCPSearchTool(Tool):
    """Find MCP tools by keyword when the catalogue is too large to advertise."""

    read_only = True

    def __init__(self, runtime: HarnessMCPRuntime) -> None:
        self._runtime = runtime

    @property
    def name(self) -> str:
        return "mcp_search"

    @property
    def description(self) -> str:
        return (
            "Search the connected MCP servers for tools by keyword. Returns each match's "
            "server, tool name, description, and input schema. Call mcp_execute with the "
            "server, tool, and arguments to run one."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What the tool should do"},
                "server": {"type": "string", "description": "Optional MCP server name"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
            },
            "required": ["query"],
            "additionalProperties": False,
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        query = str(args.get("query") or "").strip()
        if not query:
            return ToolResult(success=False, output="", error="Search query is required")
        try:
            limit = max(1, min(20, int(args.get("limit") or 5)))
        except (TypeError, ValueError):
            limit = 5
        server = args.get("server") or None
        matches = self._runtime.search_tools(query, limit=limit, server=server)
        if not matches:
            return ToolResult(
                success=True,
                output=f"No MCP tools matched {query!r}. Try different words.",
                metadata={"query": query, "count": 0, "tools": []},
            )
        found = [
            {
                "server": match.server,
                "tool": match.original_name,
                "description": match.description[:300],
                "input_schema": match.input_schema,
            }
            for match in matches
        ]
        return ToolResult(
            success=True,
            output=json.dumps({"tools": found}, indent=1),
            metadata={"query": query, "count": len(found), "tools": found},
        )


class HarnessMCPExecuteTool(Tool):
    """Run one MCP tool found with mcp_search.

    The native loop routes this call to the tool's own name before hooks and
    approvals run, so policy and audit see the real MCP capability. Other
    runtimes reach ``execute`` here after their own approval of mcp_execute.
    """

    def __init__(self, runtime: HarnessMCPRuntime) -> None:
        self._runtime = runtime

    routes_to_mcp_capability = True

    @property
    def name(self) -> str:
        return "mcp_execute"

    @property
    def description(self) -> str:
        return (
            "Run an MCP tool found with mcp_search. Pass the server, the tool name, "
            "and arguments that match the tool's input schema."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "server": {"type": "string", "description": "MCP server from mcp_search"},
                "tool": {"type": "string", "description": "Tool name from mcp_search"},
                "arguments": {"type": "object", "description": "Tool arguments"},
            },
            "required": ["server", "tool"],
            "additionalProperties": False,
        }

    def target(self, args: dict[str, Any]) -> tuple[str, str, dict[str, Any]] | None:
        server, tool = args.get("server"), args.get("tool")
        arguments = args.get("arguments") or {}
        if not isinstance(server, str) or not isinstance(tool, str):
            return None
        if not isinstance(arguments, dict) or not self._runtime.has_tool(server, tool):
            return None
        return server, tool, arguments

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        target = self.target(args)
        if target is None:
            return ToolResult(
                success=False,
                output="",
                error="Unknown MCP server or tool. Call mcp_search first and use its exact names.",
            )
        server, tool, arguments = target
        try:
            import jsonschema

            schema = self._runtime.manager.get_tool(server, tool).input_schema
            jsonschema.validate(arguments, schema or {"type": "object"})
        except Exception as exc:
            message = getattr(exc, "message", None) or str(exc)
            return ToolResult(
                success=False, output="", error=f"Invalid arguments for {server}/{tool}: {message}"
            )
        on_progress = None
        if ctx is not None and ctx.on_progress is not None:

            async def on_progress(progress) -> None:
                fraction = progress.progress / progress.total if progress.total else 0.0
                await ctx.emit_progress(fraction, progress.describe())

        return await self._runtime.execute(server, tool, arguments, on_progress=on_progress)


def harness_mcp_server_configs(
    spec: HarnessSpec, *, cwd: Path | None = None
) -> dict[str, MCPServerConfig]:
    """Return shared configuration plus this harness's explicit overrides."""
    return resolve_mcp_config(spec.runtime.config, cwd=cwd).servers


def _server_config_from_dict(server_id: str, data: dict[str, Any]) -> MCPServerConfig:
    return _parse_server_config(server_id, data)


def _format_mcp_content(content: list[Any]) -> str:
    parts: list[str] = []
    for item in content:
        if isinstance(item, dict):
            if "text" in item:
                parts.append(str(item["text"]))
            elif item.get("type") in {"image", "audio"}:
                parts.append(f"[{item['type']}: {item.get('mimeType', 'unknown')}]")
            else:
                parts.append(str(item))
        else:
            parts.append(str(item))
    return "\n".join(parts)
