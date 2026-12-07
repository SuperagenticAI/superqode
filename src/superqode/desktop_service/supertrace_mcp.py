"""Desktop service RPC handlers for local-first SuperTrace MCP observability."""

from __future__ import annotations

from typing import Any

from superqode.supertrace import export_otlp_json, get_default_store, ingest_otlp_payload


def handle(method: str, params: dict[str, Any]) -> dict[str, Any]:
    """Dispatch ``supertrace.mcp.*`` RPC methods against the local SQLite store."""
    store = get_default_store()

    if method == "supertrace.mcp.analytics":
        server = str(params.get("server") or "").strip() or None
        since = params.get("since_seconds")
        since_seconds = float(since) if isinstance(since, (int, float)) and since > 0 else None
        return store.analytics(since_seconds=since_seconds, server=server)

    if method == "supertrace.mcp.spans":
        limit = int(params.get("limit") or 100)
        spans = store.list_spans(
            limit=limit,
            server=str(params.get("server") or "").strip() or None,
            tool=str(params.get("tool") or "").strip() or None,
            status=str(params.get("status") or "").strip() or None,
            search=str(params.get("search") or "").strip() or None,
        )
        return {"items": [s.to_dict() for s in spans], "count": len(spans)}

    if method == "supertrace.mcp.trace":
        trace_id = str(params.get("trace_id") or "").strip()
        if not trace_id:
            raise ValueError("trace_id is required")
        spans = store.get_trace(trace_id)
        return {"trace_id": trace_id, "spans": [s.to_dict() for s in spans]}

    if method == "supertrace.mcp.import":
        payload = params.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an OTLP JSON object")
        spans = ingest_otlp_payload(payload, source="import")
        return {"imported": store.record_many(spans)}

    if method == "supertrace.mcp.export":
        include_payloads = bool(params.get("include_payloads", False))
        spans = store.list_spans(limit=int(params.get("limit") or 2000))
        return {
            "otlp": export_otlp_json(spans, include_payloads=include_payloads),
            "count": len(spans),
        }

    if method == "supertrace.mcp.clear":
        return {"deleted": store.clear()}

    raise ValueError(f"Unknown SuperTrace MCP method: {method}")
