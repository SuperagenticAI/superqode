"""Standard OpenTelemetry OTLP/HTTP JSON ingestor and exporter for MCP spans.

Ingests standard ``resourceSpans`` payloads emitted by the official MCP TypeScript
and Python SDKs, Vercel ``mcp-handler``, LangSmith, Langfuse, or any OpenTelemetry
collector pointed at ``OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318``.

Exports standard OTel MCP semantic convention spans with metadata-only privacy
by default (no raw tool arguments or outputs leave the machine unless opted in).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from superqode import __version__

from .models import MCPSpan, SpanKind, SpanStatus, new_span_id, new_trace_id


def _decode_attr_value(val: dict[str, Any] | Any) -> Any:
    if not isinstance(val, dict):
        return val
    if "stringValue" in val:
        return val["stringValue"]
    if "intValue" in val:
        try:
            return int(val["intValue"])
        except (TypeError, ValueError):
            return val["intValue"]
    if "doubleValue" in val:
        try:
            return float(val["doubleValue"])
        except (TypeError, ValueError):
            return val["doubleValue"]
    if "boolValue" in val:
        return bool(val["boolValue"])
    if "arrayValue" in val and isinstance(val["arrayValue"], dict):
        return [_decode_attr_value(v) for v in val["arrayValue"].get("values", [])]
    if "kvlistValue" in val and isinstance(val["kvlistValue"], dict):
        return {
            item.get("key", ""): _decode_attr_value(item.get("value"))
            for item in val["kvlistValue"].get("values", [])
            if isinstance(item, dict)
        }
    return val


def _encode_attr(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _attrs_to_dict(items: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not isinstance(items, list):
        return out
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("key"), str):
            out[item["key"]] = _decode_attr_value(item.get("value"))
    return out


def _ns_to_seconds(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        ns = float(value)
    except (TypeError, ValueError):
        return 0.0
    # Accept seconds, milliseconds, or nanoseconds gracefully
    if ns > 1e15:
        return ns / 1_000_000_000.0
    if ns > 1e12:
        return ns / 1_000.0
    return ns


def ingest_otlp_payload(payload: dict[str, Any], *, source: str = "otlp") -> list[MCPSpan]:
    """Parse an OTLP/HTTP JSON ``ExportTraceServiceRequest`` into ``MCPSpan`` objects."""
    if not isinstance(payload, dict):
        return []
    resource_spans = payload.get("resourceSpans")
    if not isinstance(resource_spans, list):
        return []

    spans: list[MCPSpan] = []
    for rs in resource_spans:
        if not isinstance(rs, dict):
            continue
        res = rs.get("resource") if isinstance(rs.get("resource"), dict) else {}
        res_attrs = _attrs_to_dict(res.get("attributes"))
        service_name = str(res_attrs.get("service.name") or "")

        scope_spans = rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []
        if not isinstance(scope_spans, list):
            continue

        for ss in scope_spans:
            if not isinstance(ss, dict):
                continue
            raw_spans = ss.get("spans") or []
            if not isinstance(raw_spans, list):
                continue

            for raw in raw_spans:
                if not isinstance(raw, dict):
                    continue
                attrs = _attrs_to_dict(raw.get("attributes"))
                name = str(raw.get("name") or "")

                mcp_method = str(
                    attrs.get("mcp.method.name")
                    or attrs.get("rpc.method")
                    or _infer_method_from_name(name)
                )
                tool_name = str(
                    attrs.get("gen_ai.tool.name")
                    or attrs.get("mcp.tool.name")
                    or attrs.get("tool.name")
                    or ""
                )
                prompt_name = str(
                    attrs.get("gen_ai.prompt.name") or attrs.get("mcp.prompt.name") or ""
                )
                resource_uri = str(attrs.get("mcp.resource.uri") or "")
                protocol_version = str(attrs.get("mcp.protocol.version") or "")
                session_id = str(attrs.get("mcp.session.id") or "")
                transport = str(attrs.get("mcp.transport") or attrs.get("network.transport") or "")
                server_name = str(
                    attrs.get("mcp.server.name")
                    or attrs.get("server.address")
                    or service_name
                    or ""
                )
                client_name = str(
                    attrs.get("mcp.client.name")
                    or attrs.get("client.name")
                    or attrs.get("gen_ai.agent.name")
                    or ""
                )
                http_status_raw = attrs.get("http.response.status_code") or attrs.get(
                    "http.status_code"
                )
                http_status = int(http_status_raw) if isinstance(http_status_raw, int) else None

                start_s = _ns_to_seconds(raw.get("startTimeUnixNano"))
                end_s = _ns_to_seconds(raw.get("endTimeUnixNano"))
                duration_ms = (
                    max(0.0, round((end_s - start_s) * 1000.0, 2)) if end_s >= start_s else 0.0
                )

                status_obj = raw.get("status") if isinstance(raw.get("status"), dict) else {}
                status_code = status_obj.get("code")
                error_type = str(attrs.get("error.type") or "")
                error_message = str(status_obj.get("message") or attrs.get("error.message") or "")
                is_err = status_code in (2, "STATUS_CODE_ERROR", "ERROR") or bool(error_type)
                status = SpanStatus.ERROR if is_err else SpanStatus.OK
                if is_err and not error_type:
                    error_type = "otel_error"

                kind_raw = raw.get("kind", SpanKind.INTERNAL)
                if isinstance(kind_raw, str):
                    kind = {
                        "SPAN_KIND_INTERNAL": SpanKind.INTERNAL,
                        "SPAN_KIND_SERVER": SpanKind.SERVER,
                        "SPAN_KIND_CLIENT": SpanKind.CLIENT,
                    }.get(kind_raw, SpanKind.INTERNAL)
                else:
                    kind = int(kind_raw) if isinstance(kind_raw, int) else SpanKind.INTERNAL

                input_preview = str(
                    attrs.get("gen_ai.tool.call.arguments") or attrs.get("mcp.tool.arguments") or ""
                )[:4_096]
                output_preview = str(
                    attrs.get("gen_ai.tool.call.result") or attrs.get("mcp.tool.result") or ""
                )[:4_096]

                spans.append(
                    MCPSpan(
                        trace_id=str(raw.get("traceId") or new_trace_id()),
                        span_id=str(raw.get("spanId") or new_span_id()),
                        parent_span_id=str(raw.get("parentSpanId") or ""),
                        name=name or f"{mcp_method} {tool_name}".strip() or "mcp.span",
                        kind=kind,
                        start_time=start_s,
                        end_time=end_s,
                        duration_ms=duration_ms,
                        status=status,
                        error_type=error_type,
                        error_message=error_message[:500],
                        mcp_method=mcp_method,
                        tool_name=tool_name,
                        prompt_name=prompt_name,
                        resource_uri=resource_uri,
                        protocol_version=protocol_version,
                        session_id=session_id,
                        transport=transport,
                        server_name=server_name,
                        client_name=client_name,
                        service_name=service_name,
                        source=source,
                        http_status=http_status,
                        code_mode=bool(attrs.get("mcp.code_mode")),
                        input_preview=input_preview,
                        output_preview=output_preview,
                        attributes=attrs,
                    )
                )
    return spans


def _infer_method_from_name(name: str) -> str:
    lower = name.lower()
    for method in (
        "tools/call",
        "tools/list",
        "resources/read",
        "resources/list",
        "prompts/get",
        "prompts/list",
        "server/discover",
        "initialize",
    ):
        if lower.startswith(method):
            return method
    return ""


def export_otlp_json(
    spans: Iterable[MCPSpan],
    *,
    include_payloads: bool = False,
) -> dict[str, Any]:
    """Export ``MCPSpan`` objects as a standard OTLP/HTTP JSON payload.

    By default ``include_payloads=False`` keeps raw tool arguments and outputs
    local (metadata-only OTel semantic convention export).
    """
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for s in spans:
        service = s.service_name or s.server_name or "supertrace-mcp"
        attrs: list[dict[str, Any]] = []
        if s.mcp_method:
            attrs.append(_encode_attr("mcp.method.name", s.mcp_method))
        if s.tool_name:
            attrs.append(_encode_attr("gen_ai.tool.name", s.tool_name))
        if s.prompt_name:
            attrs.append(_encode_attr("gen_ai.prompt.name", s.prompt_name))
        if s.resource_uri:
            attrs.append(_encode_attr("mcp.resource.uri", s.resource_uri))
        if s.protocol_version:
            attrs.append(_encode_attr("mcp.protocol.version", s.protocol_version))
        if s.session_id:
            attrs.append(_encode_attr("mcp.session.id", s.session_id))
        if s.transport:
            attrs.append(_encode_attr("mcp.transport", s.transport))
        if s.http_status is not None:
            attrs.append(_encode_attr("http.response.status_code", s.http_status))
        if s.code_mode:
            attrs.append(_encode_attr("mcp.code_mode", True))
        if s.error_type:
            attrs.append(_encode_attr("error.type", s.error_type))
        if include_payloads:
            if s.input_preview:
                attrs.append(_encode_attr("gen_ai.tool.call.arguments", s.input_preview))
            if s.output_preview:
                attrs.append(_encode_attr("gen_ai.tool.call.result", s.output_preview))

        span_obj: dict[str, Any] = {
            "traceId": s.trace_id,
            "spanId": s.span_id,
            "name": s.name or s.default_span_name(),
            "kind": int(s.kind),
            "startTimeUnixNano": str(round(s.start_time * 1_000_000_000)),
            "endTimeUnixNano": str(round(s.end_time * 1_000_000_000)),
            "attributes": attrs,
            "status": {
                "code": 2 if s.status == SpanStatus.ERROR else 1,
                **(
                    {"message": s.error_message}
                    if include_payloads and s.status == SpanStatus.ERROR and s.error_message
                    else {}
                ),
            },
        }
        if s.parent_span_id:
            span_obj["parentSpanId"] = s.parent_span_id
        grouped[service].append(span_obj)

    resource_spans = []
    for service, span_list in grouped.items():
        resource_spans.append(
            {
                "resource": {
                    "attributes": [
                        _encode_attr("service.name", service),
                        _encode_attr("telemetry.sdk.name", "supertrace"),
                        _encode_attr("telemetry.sdk.version", __version__),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "supertrace.mcp", "version": __version__},
                        "spans": span_list,
                    }
                ],
            }
        )
    return {"resourceSpans": resource_spans}
