"""Zero-code Streamable HTTP MCP reverse proxy (``sq trace proxy``).

Forwards MCP HTTP/SSE requests to any target Streamable HTTP MCP server while
recording standard OpenTelemetry MCP spans locally, including protocol-level
``isError: true`` failures returned with HTTP 200.
"""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from .models import (
    MCPSpan,
    SpanKind,
    detect_mcp_error,
    extract_traceparent,
    format_traceparent,
    inject_traceparent,
    new_span_id,
    new_trace_id,
    safe_preview,
)
from .store import SuperTraceStore, get_default_store

_HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)


def _parse_sse_last_json(body: bytes) -> dict[str, Any] | None:
    """Extract the last JSON-RPC object from a Streamable HTTP SSE payload."""
    last_obj: dict[str, Any] | None = None
    for raw_line in body.decode("utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            obj = json.loads(data)
            if isinstance(obj, dict):
                last_obj = obj
        except Exception:
            continue
    return last_obj


def build_proxy_app(
    target_url: str,
    *,
    server_name: str | None = None,
    store: SuperTraceStore | None = None,
) -> Starlette:
    """Create a Starlette ASGI app that proxies Streamable HTTP MCP calls."""
    trace_store = store or get_default_store()
    parsed = urlsplit(target_url.rstrip("/"))
    resolved_server = server_name or parsed.netloc or "mcp-http"
    target_base = target_url.rstrip("/")

    async def _proxy(request: Request) -> Response:
        start = time.time()
        raw_body = await request.body()
        req_json: dict[str, Any] | None = None
        if raw_body:
            try:
                loaded = json.loads(raw_body.decode("utf-8"))
                if isinstance(loaded, dict):
                    req_json = loaded
            except Exception:
                req_json = None

        req_headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP_BY_HOP}

        method = ""
        params: dict[str, Any] = {}
        if isinstance(req_json, dict):
            method = str(req_json.get("method") or request.headers.get("mcp-method") or "")
            if isinstance(req_json.get("params"), dict):
                params = req_json["params"]
        else:
            method = str(request.headers.get("mcp-method") or request.method)

        parsed_ctx = extract_traceparent(params=params, headers=req_headers)
        trace_id = parsed_ctx[0] if parsed_ctx else new_trace_id()
        parent_span_id = parsed_ctx[1] if parsed_ctx else ""
        span_id = new_span_id()

        # Propagate W3C traceparent to upstream server
        if isinstance(req_json, dict) and not parsed_ctx and req_json.get("method"):
            req_json = dict(req_json)
            req_json["params"] = inject_traceparent(params, trace_id, span_id)
            raw_body = json.dumps(req_json, separators=(",", ":")).encode("utf-8")
        if not any(k.lower() == "traceparent" for k in req_headers):
            req_headers["traceparent"] = format_traceparent(trace_id, span_id)

        tool_name = str(params.get("name") or "") if method == "tools/call" else ""
        prompt_name = str(params.get("name") or "") if method == "prompts/get" else ""
        resource_uri = str(params.get("uri") or "") if method.startswith("resources/") else ""
        protocol_version = str(
            request.headers.get("mcp-protocol-version") or params.get("protocolVersion") or ""
        )
        session_id = str(request.headers.get("mcp-session-id") or "")
        client_name = str(
            (params.get("clientInfo") or {}).get("name")
            if isinstance(params.get("clientInfo"), dict)
            else request.headers.get("user-agent", "http-client").split("/")[0]
        )

        # Build upstream URL preserving subpath and query
        subpath = request.path_params.get("path", "")
        upstream = f"{target_base}/{subpath.lstrip('/')}" if subpath else target_base
        if request.url.query:
            upstream = f"{upstream}?{request.url.query}"

        span = MCPSpan(
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            kind=SpanKind.SERVER,
            start_time=start,
            mcp_method=method,
            tool_name=tool_name,
            prompt_name=prompt_name,
            resource_uri=resource_uri,
            protocol_version=protocol_version,
            session_id=session_id,
            transport="streamable-http",
            server_name=resolved_server,
            client_name=client_name,
            service_name=resolved_server,
            source="proxy",
            code_mode=(tool_name in {"code_mode", "mcp_code_mode"}),
            input_preview=safe_preview(
                params.get("arguments") if method == "tools/call" else params
            ),
        )

        try:
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=False) as client:
                upstream_resp = await client.request(
                    request.method,
                    upstream,
                    headers=req_headers,
                    content=raw_body,
                )
        except Exception as exc:
            span.finalize(
                is_error=True,
                error_type="upstream_unreachable",
                error_message=str(exc),
                http_status=502,
            )
            trace_store.record(span)
            return Response(
                content=json.dumps({"error": f"Upstream MCP proxy error: {exc}"}),
                status_code=502,
                media_type="application/json",
            )

        resp_body = upstream_resp.content
        content_type = upstream_resp.headers.get("content-type", "")
        resp_json: dict[str, Any] | None = None
        if "text/event-stream" in content_type.lower():
            resp_json = _parse_sse_last_json(resp_body)
        elif resp_body:
            try:
                loaded = json.loads(resp_body.decode("utf-8"))
                if isinstance(loaded, dict):
                    resp_json = loaded
            except Exception:
                resp_json = None

        if not span.session_id and upstream_resp.headers.get("mcp-session-id"):
            span.session_id = upstream_resp.headers["mcp-session-id"]

        is_err, err_type, err_msg = detect_mcp_error(
            resp_json, http_status=upstream_resp.status_code
        )
        out_preview = ""
        if isinstance(resp_json, dict):
            out_preview = safe_preview(
                resp_json.get("error") if is_err else resp_json.get("result") or resp_json
            )
        elif resp_body:
            out_preview = safe_preview(resp_body.decode("utf-8", errors="replace"))

        span.finalize(
            is_error=is_err,
            error_type=err_type,
            error_message=err_msg,
            output_preview=out_preview,
            http_status=upstream_resp.status_code,
        )
        trace_store.record(span)

        out_headers = {
            k: v for k, v in upstream_resp.headers.items() if k.lower() not in _HOP_BY_HOP
        }
        return Response(
            content=resp_body,
            status_code=upstream_resp.status_code,
            headers=out_headers,
            media_type=content_type or None,
        )

    return Starlette(
        routes=[
            Route("/", _proxy, methods=["GET", "POST", "DELETE", "OPTIONS"]),
            Route("/{path:path}", _proxy, methods=["GET", "POST", "DELETE", "OPTIONS"]),
        ]
    )
