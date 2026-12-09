"""Zero-code stdio MCP wrapper (``sq trace wrap -- <server command>``).

Transparently wraps any stdio MCP server used by Claude Desktop, Cursor, Zed,
Codex, or SuperQode without modifying a single line of server code:
- Never writes diagnostic logs to ``stdout`` (preserves JSON-RPC framing).
- Injects / extracts W3C ``traceparent`` via ``params._meta``.
- Detects protocol-level ``isError: true`` and JSON-RPC errors.
- Records standard OpenTelemetry MCP spans into the local SuperTrace store.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import time
from typing import Any, Sequence

from .models import (
    MCPSpan,
    SpanKind,
    detect_mcp_error,
    extract_traceparent,
    inject_traceparent,
    new_span_id,
    new_trace_id,
    safe_preview,
)
from .store import SuperTraceStore, get_default_store


def _infer_server_name(command: Sequence[str]) -> str:
    for token in reversed(command):
        cleaned = token.strip()
        if not cleaned or cleaned.startswith("-") or cleaned in {".", "./"}:
            continue
        return Path(cleaned).name
    return command[0] if command else "mcp-stdio"


def _extract_mcp_fields(method: str, params: dict[str, Any] | None) -> tuple[str, str, str]:
    p = params if isinstance(params, dict) else {}
    tool_name = str(p.get("name") or "") if method == "tools/call" else ""
    prompt_name = str(p.get("name") or "") if method == "prompts/get" else ""
    resource_uri = (
        str(p.get("uri") or "") if method in {"resources/read", "resources/subscribe"} else ""
    )
    return tool_name, prompt_name, resource_uri


async def run_stdio_wrapper(
    command: Sequence[str],
    *,
    server_name: str | None = None,
    client_name: str = "mcp-client",
    store: SuperTraceStore | None = None,
    inject_context: bool = True,
) -> int:
    """Run ``command`` as a wrapped stdio MCP server and return its exit code."""
    if not command:
        raise ValueError("Specify an MCP server command after --")

    trace_store = store or get_default_store()
    resolved_server = server_name or _infer_server_name(command)
    pending: dict[Any, MCPSpan] = {}
    protocol_version = ""
    session_id = ""
    detected_client = client_name

    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert proc.stdin is not None
    assert proc.stdout is not None
    assert proc.stderr is not None

    loop = asyncio.get_running_loop()

    # Connect parent stdin asynchronously without blocking event loop
    stdin_reader = asyncio.StreamReader()
    stdin_protocol = asyncio.StreamReaderProtocol(stdin_reader)
    await loop.connect_read_pipe(lambda: stdin_protocol, sys.stdin.buffer)

    async def _pump_stdin() -> None:
        nonlocal protocol_version, detected_client
        try:
            while True:
                raw_line = await stdin_reader.readline()
                if not raw_line:
                    break
                out_bytes = raw_line
                try:
                    msg = json.loads(raw_line.decode("utf-8"))
                except Exception:
                    msg = None

                if isinstance(msg, dict) and isinstance(msg.get("method"), str):
                    method = msg["method"]
                    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                    req_id = msg.get("id")

                    if method == "initialize":
                        if isinstance(params.get("protocolVersion"), str):
                            protocol_version = params["protocolVersion"]
                        ci = params.get("clientInfo")
                        if isinstance(ci, dict) and isinstance(ci.get("name"), str) and ci["name"]:
                            detected_client = ci["name"]

                    parsed_ctx = extract_traceparent(params=params)
                    trace_id = parsed_ctx[0] if parsed_ctx else new_trace_id()
                    parent_span_id = parsed_ctx[1] if parsed_ctx else ""
                    span_id = new_span_id()

                    if inject_context and req_id is not None and not parsed_ctx:
                        msg["params"] = inject_traceparent(params, trace_id, span_id)
                        out_bytes = (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")

                    tool_name, prompt_name, resource_uri = _extract_mcp_fields(method, params)
                    input_obj = params.get("arguments") if method == "tools/call" else params

                    span = MCPSpan(
                        trace_id=trace_id,
                        span_id=span_id,
                        parent_span_id=parent_span_id,
                        kind=SpanKind.CLIENT,
                        start_time=time.time(),
                        mcp_method=method,
                        tool_name=tool_name,
                        prompt_name=prompt_name,
                        resource_uri=resource_uri,
                        protocol_version=protocol_version,
                        session_id=session_id,
                        transport="stdio",
                        server_name=resolved_server,
                        client_name=detected_client,
                        service_name=resolved_server,
                        source="wrap",
                        code_mode=(tool_name in {"code_mode", "mcp_code_mode"}),
                        input_preview=safe_preview(input_obj),
                    )
                    if req_id is not None:
                        pending[req_id] = span
                    else:
                        # Notification (no response expected)
                        span.finalize(end_time=span.start_time)
                        trace_store.record(span)

                proc.stdin.write(out_bytes)
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    async def _pump_stdout() -> None:
        nonlocal protocol_version, resolved_server
        out_buf = sys.stdout.buffer
        try:
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                out_buf.write(raw_line)
                out_buf.flush()
                try:
                    msg = json.loads(raw_line.decode("utf-8"))
                except Exception:
                    continue
                if isinstance(msg, dict) and "id" in msg and msg["id"] in pending:
                    span = pending.pop(msg["id"])
                    result = msg.get("result")
                    if span.mcp_method == "initialize" and isinstance(result, dict):
                        if isinstance(result.get("protocolVersion"), str):
                            protocol_version = result["protocolVersion"]
                            span.protocol_version = protocol_version
                        si = result.get("serverInfo")
                        if (
                            not server_name
                            and isinstance(si, dict)
                            and isinstance(si.get("name"), str)
                            and si["name"]
                        ):
                            resolved_server = si["name"]
                            span.server_name = resolved_server
                            span.service_name = resolved_server
                    is_err, err_type, err_msg = detect_mcp_error(msg)
                    span.finalize(
                        is_error=is_err,
                        error_type=err_type,
                        error_message=err_msg,
                        output_preview=safe_preview(
                            result if not is_err else msg.get("error") or result
                        ),
                    )
                    trace_store.record(span)
        except (BrokenPipeError, ConnectionResetError):
            pass

    async def _pump_stderr() -> None:
        err_buf = sys.stderr.buffer
        try:
            while True:
                chunk = await proc.stderr.read(4096)
                if not chunk:
                    break
                err_buf.write(chunk)
                err_buf.flush()
        except Exception:
            pass

    await asyncio.gather(_pump_stdin(), _pump_stdout(), _pump_stderr())
    exit_code = await proc.wait()

    # Flush any orphaned in-flight requests as interrupted errors
    now = time.time()
    for span in pending.values():
        span.finalize(
            end_time=now,
            is_error=True,
            error_type="process_exited",
            error_message=f"MCP server exited with code {exit_code} before responding",
        )
        trace_store.record(span)

    return exit_code
