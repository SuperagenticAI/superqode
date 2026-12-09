"""Standard OpenTelemetry MCP span model and W3C traceparent helpers.

Follows the OpenTelemetry GenAI / MCP semantic conventions so spans collected
locally by SuperTrace interoperate cleanly with Vercel MCP Observability,
LangSmith, Langfuse, Logfire, Arize Phoenix, MLflow, and any OTLP collector.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import secrets
import time
from typing import Any


# OpenTelemetry SpanKind numeric values (OTLP specification)
class SpanKind:
    UNSPECIFIED = 0
    INTERNAL = 1
    SERVER = 2
    CLIENT = 3


class SpanStatus:
    UNSET = "unset"
    OK = "ok"
    ERROR = "error"


_TRACEPARENT_RE = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")

MAX_PREVIEW_CHARS = 4_096


def new_trace_id() -> str:
    """Return a 32-char lowercase hex W3C trace ID."""
    return secrets.token_hex(16)


def new_span_id() -> str:
    """Return a 16-char lowercase hex W3C span ID."""
    return secrets.token_hex(8)


def format_traceparent(trace_id: str, span_id: str, sampled: bool = True) -> str:
    """Format a W3C traceparent header / MCP ``_meta.traceparent`` value."""
    flags = "01" if sampled else "00"
    return f"00-{trace_id.lower()}-{span_id.lower()}-{flags}"


def parse_traceparent(value: str | None) -> tuple[str, str] | None:
    """Parse ``traceparent`` into ``(trace_id, parent_span_id)`` or ``None``."""
    if not isinstance(value, str):
        return None
    match = _TRACEPARENT_RE.fullmatch(value.strip().lower())
    if not match:
        return None
    _, trace_id, span_id, _ = match.groups()
    if trace_id == "0" * 32 or span_id == "0" * 16:
        return None
    return trace_id, span_id


def extract_traceparent(
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[str, str] | None:
    """Extract W3C trace context from MCP ``params._meta`` or HTTP headers."""
    if isinstance(params, dict):
        meta = params.get("_meta")
        if isinstance(meta, dict):
            parsed = parse_traceparent(meta.get("traceparent"))
            if parsed:
                return parsed
    if isinstance(headers, dict):
        for key, val in headers.items():
            if key.lower() == "traceparent":
                parsed = parse_traceparent(val)
                if parsed:
                    return parsed
    return None


def inject_traceparent(
    params: dict[str, Any] | None,
    trace_id: str,
    span_id: str,
) -> dict[str, Any]:
    """Return a shallow copy of MCP ``params`` with ``_meta.traceparent`` set."""
    updated = dict(params) if isinstance(params, dict) else {}
    meta = dict(updated.get("_meta")) if isinstance(updated.get("_meta"), dict) else {}
    meta["traceparent"] = format_traceparent(trace_id, span_id)
    updated["_meta"] = meta
    return updated


def safe_preview(value: Any, max_chars: int = MAX_PREVIEW_CHARS) -> str:
    """Serialize a local-only argument/output preview bounded to ``max_chars``."""
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except Exception:
            text = str(value)
    if len(text) > max_chars:
        return text[: max_chars - 3] + "..."
    return text


def detect_mcp_error(
    payload: dict[str, Any] | None,
    *,
    http_status: int | None = None,
) -> tuple[bool, str, str]:
    """Detect protocol-level MCP failures even when HTTP returns 200.

    Returns ``(is_error, error_type, error_message)``.
    """
    if http_status is not None and http_status >= 400:
        return True, f"http_{http_status}", f"HTTP {http_status}"

    if not isinstance(payload, dict):
        return False, "", ""

    # 1. JSON-RPC top-level error object
    rpc_error = payload.get("error")
    if isinstance(rpc_error, dict):
        code = rpc_error.get("code")
        msg = str(rpc_error.get("message") or "JSON-RPC error")
        err_type = f"jsonrpc_{code}" if code is not None else "jsonrpc_error"
        return True, err_type, msg[:500]

    # 2. MCP tool call result with isError: true (commonly returned with HTTP 200!)
    result = payload.get("result")
    if isinstance(result, dict):
        if result.get("isError") is True or result.get("is_error") is True:
            msg = _extract_result_text(result) or "MCP tool returned isError=true"
            err_type = _classify_tool_error(msg)
            return True, err_type, msg[:500]

    return False, "", ""


def _extract_result_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        if parts:
            return "\n".join(parts)
    if isinstance(result.get("error"), str):
        return result["error"]
    return ""


def _classify_tool_error(message: str) -> str:
    lower = message.lower()
    if "timed out" in lower or "timeout" in lower:
        return "timeout"
    if "monty" in lower or "sandbox" in lower or "permission" in lower or "denied" in lower:
        return "sandbox_denied"
    if "validation" in lower or "schema" in lower or "invalid" in lower:
        return "validation_error"
    if "not found" in lower or "unknown tool" in lower:
        return "not_found"
    if "rate limit" in lower or "429" in lower:
        return "rate_limited"
    if "auth" in lower or "unauthorized" in lower or "401" in lower or "403" in lower:
        return "auth_error"
    return "tool_error"


@dataclass
class MCPSpan:
    """Normalized OpenTelemetry MCP span stored locally by SuperTrace."""

    trace_id: str = field(default_factory=new_trace_id)
    span_id: str = field(default_factory=new_span_id)
    parent_span_id: str = ""
    name: str = ""
    kind: int = SpanKind.CLIENT
    start_time: float = field(default_factory=time.time)
    end_time: float = 0.0
    duration_ms: float = 0.0
    status: str = SpanStatus.OK
    error_type: str = ""
    error_message: str = ""

    # Standard OTel MCP semantic convention fields
    mcp_method: str = ""
    tool_name: str = ""
    prompt_name: str = ""
    resource_uri: str = ""
    protocol_version: str = ""
    session_id: str = ""
    transport: str = ""

    # Attribution & context
    server_name: str = ""
    client_name: str = ""
    service_name: str = ""
    source: str = "native"  # native | wrap | proxy | otlp | import
    http_status: int | None = None
    code_mode: bool = False

    # Local-only previews (excluded from metadata-only OTLP export by default)
    input_preview: str = ""
    output_preview: str = ""
    attributes: dict[str, Any] = field(default_factory=dict)

    def finalize(
        self,
        *,
        end_time: float | None = None,
        is_error: bool = False,
        error_type: str = "",
        error_message: str = "",
        output_preview: str | None = None,
        http_status: int | None = None,
    ) -> "MCPSpan":
        """Complete timing and error status on this span."""
        self.end_time = end_time if end_time is not None else time.time()
        self.duration_ms = max(0.0, round((self.end_time - self.start_time) * 1000.0, 2))
        if http_status is not None:
            self.http_status = http_status
        if is_error:
            self.status = SpanStatus.ERROR
            self.error_type = error_type or self.error_type or "tool_error"
            self.error_message = error_message[:500] if error_message else self.error_message
        else:
            self.status = SpanStatus.OK
        if output_preview is not None:
            self.output_preview = output_preview
        if not self.name:
            self.name = self.default_span_name()
        return self

    def default_span_name(self) -> str:
        target = self.tool_name or self.prompt_name or self.resource_uri
        if self.mcp_method and target:
            return f"{self.mcp_method} {target}"
        return self.mcp_method or target or "mcp.request"

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name or self.default_span_name(),
            "kind": self.kind,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "error_type": self.error_type,
            "error_message": self.error_message,
            "mcp_method": self.mcp_method,
            "tool_name": self.tool_name,
            "prompt_name": self.prompt_name,
            "resource_uri": self.resource_uri,
            "protocol_version": self.protocol_version,
            "session_id": self.session_id,
            "transport": self.transport,
            "server_name": self.server_name,
            "client_name": self.client_name,
            "service_name": self.service_name,
            "source": self.source,
            "http_status": self.http_status,
            "code_mode": self.code_mode,
            "input_preview": self.input_preview,
            "output_preview": self.output_preview,
            "attributes": self.attributes,
        }
