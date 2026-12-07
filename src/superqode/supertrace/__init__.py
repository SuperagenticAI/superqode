"""SuperTrace: Open-source, local-first OpenTelemetry MCP observability layer.

Vendor-neutral local tracing for any MCP server or client:
- Standard OpenTelemetry MCP semantic conventions (``mcp.method.name``,
  ``gen_ai.tool.name``, ``mcp.protocol.version``, ``mcp.session.id``,
  ``mcp.resource.uri``, ``error.type``) and W3C ``traceparent`` via ``_meta``.
- Protocol-level failure detection even on HTTP 200 (``isError: true``,
  JSON-RPC errors, timeouts, Monty sandbox denials).
- Built-in local OTLP/HTTP receiver (``POST /v1/traces``), stdio wrapper
  (``sq trace wrap``), Streamable HTTP proxy (``sq trace proxy``), and
  localhost analytics UI (``sq trace ui``).
"""

from .models import (
    MCPSpan,
    SpanKind,
    SpanStatus,
    detect_mcp_error,
    extract_traceparent,
    format_traceparent,
    inject_traceparent,
    new_span_id,
    new_trace_id,
    parse_traceparent,
)
from .otlp import export_otlp_json, ingest_otlp_payload
from .sdk import build_supertrace_mcp_server, wrap_mcp_server
from .store import SuperTraceStore, default_db_path, get_default_store

__all__ = [
    "MCPSpan",
    "SpanKind",
    "SpanStatus",
    "SuperTraceStore",
    "build_supertrace_mcp_server",
    "default_db_path",
    "detect_mcp_error",
    "export_otlp_json",
    "extract_traceparent",
    "format_traceparent",
    "get_default_store",
    "ingest_otlp_payload",
    "inject_traceparent",
    "new_span_id",
    "new_trace_id",
    "parse_traceparent",
    "wrap_mcp_server",
]
