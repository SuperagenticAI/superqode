"""Python SDK helpers for SuperTrace MCP observability.

1. ``wrap_mcp_server(server)``: One-line wrapper for any Python MCP SDK v2
   ``MCPServer`` (mirrors LangSmith's ``wrap_mcp_server``, 100% local-first).
2. ``build_supertrace_mcp_server()``: Exposes your local SuperTrace store as
   an MCP server so coding agents (Workbench, Claude Desktop, Cursor, Codex)
   can query traces, failures, and latencies for Trace-Driven Development.
"""

from __future__ import annotations

from functools import wraps
import inspect
import os
import time
from typing import Any

from .models import MCPSpan, SpanKind, safe_preview
from .store import SuperTraceStore, get_default_store


def wrap_mcp_server(
    server: Any,
    *,
    server_name: str | None = None,
    store: SuperTraceStore | None = None,
) -> Any:
    """Wrap a Python MCP SDK v2 ``MCPServer`` so every ``@server.tool()`` call
    automatically emits a standard OpenTelemetry MCP ``SERVER`` span locally.

    Example:
        from mcp.server.mcpserver import MCPServer
        from superqode.supertrace import wrap_mcp_server

        mcp = wrap_mcp_server(MCPServer("weather-server"))

        @mcp.tool()
        async def get_weather(city: str) -> str:
            return f"Sunny in {city}"
    """
    trace_store = store or get_default_store()
    resolved_server = server_name or getattr(server, "name", None) or "mcp-server"
    orig_tool = getattr(server, "tool", None)
    if not callable(orig_tool):
        return server

    def _wrapped_tool(*d_args: Any, **d_kwargs: Any):
        decorator = orig_tool(*d_args, **d_kwargs)

        def _register(fn: Any):
            tool_name = str(d_kwargs.get("name") or getattr(fn, "__name__", "tool"))

            if inspect.iscoroutinefunction(fn):

                @wraps(fn)
                async def _async_wrapper(*args: Any, **kwargs: Any):
                    if os.environ.get("SUPERTRACE_DISABLE", "").lower() in {"1", "true", "yes"}:
                        return await fn(*args, **kwargs)
                    span = MCPSpan(
                        kind=SpanKind.SERVER,
                        start_time=time.time(),
                        mcp_method="tools/call",
                        tool_name=tool_name,
                        transport="mcp-sdk",
                        server_name=resolved_server,
                        client_name="mcp-client",
                        service_name=resolved_server,
                        source="sdk",
                        code_mode=(tool_name in {"code_mode", "mcp_code_mode"}),
                        input_preview=safe_preview(kwargs or args),
                    )
                    try:
                        res = await fn(*args, **kwargs)
                        span.finalize(is_error=False, output_preview=safe_preview(res))
                        trace_store.record(span)
                        return res
                    except Exception as exc:
                        span.finalize(
                            is_error=True,
                            error_type=type(exc).__name__,
                            error_message=str(exc),
                        )
                        trace_store.record(span)
                        raise

                return decorator(_async_wrapper)

            @wraps(fn)
            def _sync_wrapper(*args: Any, **kwargs: Any):
                if os.environ.get("SUPERTRACE_DISABLE", "").lower() in {"1", "true", "yes"}:
                    return fn(*args, **kwargs)
                span = MCPSpan(
                    kind=SpanKind.SERVER,
                    start_time=time.time(),
                    mcp_method="tools/call",
                    tool_name=tool_name,
                    transport="mcp-sdk",
                    server_name=resolved_server,
                    client_name="mcp-client",
                    service_name=resolved_server,
                    source="sdk",
                    code_mode=(tool_name in {"code_mode", "mcp_code_mode"}),
                    input_preview=safe_preview(kwargs or args),
                )
                try:
                    res = fn(*args, **kwargs)
                    span.finalize(is_error=False, output_preview=safe_preview(res))
                    trace_store.record(span)
                    return res
                except Exception as exc:
                    span.finalize(
                        is_error=True,
                        error_type=type(exc).__name__,
                        error_message=str(exc),
                    )
                    trace_store.record(span)
                    raise

            return decorator(_sync_wrapper)

        # Support both @mcp.tool() and @mcp.tool without parens
        if len(d_args) == 1 and callable(d_args[0]) and not d_kwargs:
            return _register(d_args[0])
        return _register

    server.tool = _wrapped_tool
    return server


def build_supertrace_mcp_server(store: SuperTraceStore | None = None) -> Any:
    """Create a local MCP server exposing SuperTrace analytics & spans to agents."""
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    trace_store = store or get_default_store()
    mcp = MCPServer("supertrace")
    ro = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )

    @mcp.tool(annotations=ro)
    def supertrace_analytics(
        server: str = "",
        since_seconds: float = 0.0,
    ) -> dict[str, Any]:
        """Get local MCP observability summary: call volume, error rate, P50/P75/P95 latency, failure reasons, and client breakdown."""
        return trace_store.analytics(
            server=server.strip() or None,
            since_seconds=since_seconds if since_seconds > 0 else None,
        )

    @mcp.tool(annotations=ro)
    def supertrace_failing_tools(limit: int = 20) -> list[dict[str, Any]]:
        """List MCP tools with errors, sorted by error count and failure rate."""
        data = trace_store.analytics()
        failing = [t for t in data["tools"] if t["errors"] > 0]
        failing.sort(key=lambda t: (-t["errors"], -t["error_rate"]))
        return failing[: max(1, min(limit, 50))]

    @mcp.tool(annotations=ro)
    def supertrace_search_spans(
        tool: str = "",
        server: str = "",
        status: str = "all",
        search: str = "",
        since_seconds: float = 0.0,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """Search recent local MCP spans by tool, server, status (all/ok/error), or keyword."""
        spans = trace_store.list_spans(
            limit=max(1, min(limit, 200)),
            tool=tool.strip() or None,
            server=server.strip() or None,
            status=status.strip() or None,
            search=search.strip() or None,
            since_seconds=since_seconds if since_seconds > 0 else None,
        )
        return [s.to_dict() for s in spans]

    @mcp.tool(annotations=ro)
    def supertrace_get_trace(trace_id: str) -> dict[str, Any]:
        """Fetch all spans in a distributed MCP trace waterfall by trace_id."""
        spans = trace_store.get_trace(trace_id.strip())
        return {"trace_id": trace_id, "spans": [s.to_dict() for s in spans]}

    return mcp
