"""Sandboxed MCP Code Mode for SuperQode's MCP host and harnesses.

Lets any SuperQode harness (Workbench, Core, SystemOne, PiPy, etc.) compose and
filter multiple connected MCP server tool calls in a single turn using a short
Python snippet running inside ``pydantic-monty`` (bounded RAM/time, zero direct
OS/filesystem/network access).
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable

from superqode.tools.base import Tool, ToolContext, ToolResult

MCP_CODE_MODE_MAX_BYTES = 8_192
MCP_CODE_MODE_MAX_OUTPUT_BYTES = 32_768
MCP_CODE_MODE_MAX_CALLS = 8
MCP_CODE_MODE_MAX_MEMORY = 16 * 1024 * 1024
MCP_CODE_MODE_TIMEOUT_SECS = 5.0

_PREAMBLE = """
def mcp_search(query="", server=None, limit=10):
    return _mcp_search(query, server, limit)

def mcp_call(server, tool, arguments=None):
    return _mcp_call(server, tool, arguments or {})
"""


async def run_mcp_code_mode(
    code: str,
    *,
    search_fn: Callable[[str, str | None, int], Awaitable[list[dict[str, Any]]]],
    call_fn: Callable[[str, str, dict[str, Any]], Awaitable[Any]],
    max_calls: int = MCP_CODE_MODE_MAX_CALLS,
    max_memory: int = MCP_CODE_MODE_MAX_MEMORY,
    timeout_secs: float = MCP_CODE_MODE_TIMEOUT_SECS,
) -> dict[str, Any]:
    """Execute a sandboxed Python snippet with async MCP host callbacks."""
    if not isinstance(code, str) or not code.strip():
        raise ValueError("code must be a non-empty Python snippet")
    if len(code.encode("utf-8")) > MCP_CODE_MODE_MAX_BYTES:
        raise ValueError(f"code exceeds {MCP_CODE_MODE_MAX_BYTES} byte limit")

    try:
        from pydantic_monty import CollectString, Monty
    except ImportError as exc:
        raise RuntimeError(
            "mcp_code_mode requires pydantic-monty (install superqode[monty] or superqode[a2a])"
        ) from exc

    loop = asyncio.get_running_loop()
    call_count = 0

    def _sync_search(query: str = "", server: str | None = None, limit: int = 10) -> Any:
        nonlocal call_count
        call_count += 1
        if call_count > max_calls:
            raise RuntimeError(f"mcp_code_mode exceeded {max_calls} MCP calls per snippet")
        bounded_limit = max(1, min(int(limit or 10), 25))
        fut = asyncio.run_coroutine_threadsafe(
            search_fn(str(query or ""), str(server) if server else None, bounded_limit),
            loop,
        )
        return fut.result(timeout=30)

    def _sync_call(server: str, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        nonlocal call_count
        call_count += 1
        if call_count > max_calls:
            raise RuntimeError(f"mcp_code_mode exceeded {max_calls} MCP calls per snippet")
        if not isinstance(arguments, dict):
            raise ValueError("arguments must be a dict")
        fut = asyncio.run_coroutine_threadsafe(
            call_fn(str(server), str(tool), dict(arguments)),
            loop,
        )
        return fut.result(timeout=30)

    def _execute() -> tuple[Any, str]:
        collector = CollectString(max_bytes=16_384)
        with Monty(max_processes=1, checkout_timeout=2.0, request_timeout=35.0) as pool:
            with pool.checkout(
                limits={
                    "max_memory": max_memory,
                    "max_feed_duration_secs": timeout_secs,
                    "max_suspensions": max_calls + 4,
                }
            ) as kernel:
                kernel.feed_run(_PREAMBLE, print_callback=collector)
                value = kernel.feed_run(
                    code,
                    external_lookup={
                        "_mcp_search": _sync_search,
                        "_mcp_call": _sync_call,
                    },
                    print_callback=collector,
                )
        return value, str(collector.output or "")

    import os
    import time

    trace_enabled = os.environ.get("SUPERTRACE_DISABLE", "").lower() not in {"1", "true", "yes"}
    start_ts = time.time()

    def _record_cm_span(
        *, is_error: bool, error_type: str = "", error_msg: str = "", out: Any = None
    ) -> None:
        if not trace_enabled:
            return
        try:
            from superqode.supertrace.models import MCPSpan, SpanKind, safe_preview
            from superqode.supertrace.store import get_default_store

            span = MCPSpan(
                kind=SpanKind.INTERNAL,
                start_time=start_ts,
                mcp_method="tools/call",
                tool_name="mcp_code_mode",
                transport="monty",
                server_name="monty-sandbox",
                client_name="superqode",
                service_name="superqode-monty",
                source="native",
                code_mode=True,
                input_preview=safe_preview(code),
                attributes={"mcp.code_mode": True, "mcp.code_mode.calls": call_count},
            )
            span.finalize(
                is_error=is_error,
                error_type=error_type,
                error_message=error_msg,
                output_preview=safe_preview(out),
            )
            get_default_store().record(span)
        except Exception:
            pass

    try:
        output, stdout_text = await asyncio.to_thread(_execute)
        if output is None and stdout_text.strip():
            output = stdout_text.rstrip("\n")
        serialized = json.dumps(output, ensure_ascii=False, default=str)
        if len(serialized.encode("utf-8")) > MCP_CODE_MODE_MAX_OUTPUT_BYTES:
            raise ValueError(
                f"mcp_code_mode output exceeds {MCP_CODE_MODE_MAX_OUTPUT_BYTES} byte limit; "
                "filter or slice your result inside Python"
            )
        _record_cm_span(is_error=False, out=output)
        payload: dict[str, Any] = {"result": output, "calls": call_count}
        if stdout_text.strip() and output != stdout_text.rstrip("\n"):
            payload["stdout"] = stdout_text.rstrip("\n")
        return payload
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
                    "not allowed",
                    "not permitted",
                    "access denied",
                    "not mounted",
                    "oserror",
                )
            )
            else type(exc).__name__
        )
        _record_cm_span(is_error=True, error_type=err_type, error_msg=err_msg)
        raise


class MCPCodeModeTool(Tool):
    """Built-in harness tool exposing sandboxed Monty Code Mode over connected MCP servers."""

    def __init__(self, mcp_runtime: Any) -> None:
        self._mcp = mcp_runtime

    @property
    def name(self) -> str:
        return "mcp_code_mode"

    @property
    def description(self) -> str:
        return (
            "Run a short Python snippet in a pydantic-monty sandbox (no OS/file/network access) "
            "to search, compose, and filter calls across connected MCP servers in one step. "
            "Helpers: mcp_search(query='', server=None, limit=10) and "
            "mcp_call(server, tool, arguments={}). Return only the filtered result."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Python snippet using mcp_search(...) and mcp_call(...).",
                }
            },
            "required": ["code"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        code = str(args.get("code") or "")

        async def _search(query: str, server: str | None, limit: int) -> list[dict[str, Any]]:
            manager = getattr(self._mcp, "manager", None)
            if manager is None:
                return []
            words = query.lower().split()
            out: list[dict[str, Any]] = []
            for tool in manager.list_all_tools():
                if server and tool.server_id != server:
                    continue
                haystack = f"{tool.server_id} {tool.name} {tool.description or ''}".lower()
                if words and not all(w in haystack for w in words):
                    continue
                out.append(
                    {
                        "server": tool.server_id,
                        "name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.input_schema or {},
                    }
                )
                if len(out) >= limit:
                    break
            return out

        async def _call(server: str, tool: str, arguments: dict[str, Any]) -> Any:
            res = await self._mcp.execute(server, tool, arguments, timeout=25)
            if not res.success:
                raise RuntimeError(res.error or "MCP tool call failed")
            if isinstance(res.metadata, dict) and "structured_content" in res.metadata:
                return res.metadata["structured_content"]
            try:
                return json.loads(res.output)
            except Exception:
                return res.output

        try:
            payload = await run_mcp_code_mode(code, search_fn=_search, call_fn=_call)
        except Exception as exc:
            return ToolResult(success=False, output="", error=str(exc))

        return ToolResult(
            success=True,
            output=json.dumps(payload["result"], ensure_ascii=False, default=str),
            metadata={"mcp_code_mode_calls": payload["calls"]},
        )


__all__ = ["MCPCodeModeTool", "run_mcp_code_mode"]
