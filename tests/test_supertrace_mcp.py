"""Comprehensive tests for SuperTrace local-first OpenTelemetry MCP observability."""

from __future__ import annotations

import json
from pathlib import Path
import time

from click.testing import CliRunner
from starlette.testclient import TestClient

from superqode.commands.trace import trace as trace_cli
from superqode.desktop_service.supertrace_mcp import handle as handle_desktop_rpc
from superqode.supertrace import (
    MCPSpan,
    SpanKind,
    SpanStatus,
    SuperTraceStore,
    detect_mcp_error,
    export_otlp_json,
    extract_traceparent,
    format_traceparent,
    ingest_otlp_payload,
    inject_traceparent,
    new_span_id,
    new_trace_id,
    parse_traceparent,
)
from superqode.supertrace.server import build_ui_app


def test_w3c_traceparent_roundtrip_and_meta_injection():
    tid = new_trace_id()
    sid = new_span_id()
    tp = format_traceparent(tid, sid)
    assert parse_traceparent(tp) == (tid, sid)
    assert parse_traceparent("invalid") is None
    assert parse_traceparent(f"00-{'0' * 32}-{'0' * 16}-01") is None

    params = inject_traceparent({"name": "search"}, tid, sid)
    assert params["name"] == "search"
    assert params["_meta"]["traceparent"] == tp
    assert extract_traceparent(params=params) == (tid, sid)
    assert extract_traceparent(headers={"Traceparent": tp}) == (tid, sid)


def test_detect_mcp_error_catches_http_200_tool_errors_and_jsonrpc():
    # HTTP 200 with MCP isError: true must be classified as an error!
    is_err, err_type, msg = detect_mcp_error(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "isError": True,
                "content": [
                    {"type": "text", "text": "Permission denied: Monty sandbox blocked open"}
                ],
            },
        },
        http_status=200,
    )
    assert is_err is True
    assert err_type == "sandbox_denied"
    assert "Monty sandbox" in msg

    # JSON-RPC error object
    is_err2, err_type2, msg2 = detect_mcp_error(
        {"jsonrpc": "2.0", "id": 2, "error": {"code": -32602, "message": "Invalid params"}},
        http_status=200,
    )
    assert is_err2 is True
    assert err_type2 == "jsonrpc_-32602"
    assert "Invalid params" in msg2

    # Clean success
    is_err3, _, _ = detect_mcp_error(
        {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": "ok"}]}},
        http_status=200,
    )
    assert is_err3 is False


def test_store_analytics_and_otlp_roundtrip(tmp_path: Path):
    db = tmp_path / "traces.db"
    store = SuperTraceStore(db)
    tid = new_trace_id()
    root_sid = new_span_id()
    child_sid = new_span_id()
    now = time.time()

    s1 = MCPSpan(
        trace_id=tid,
        span_id=root_sid,
        name="tools/call search_docs",
        kind=SpanKind.CLIENT,
        start_time=now - 10.0,
        end_time=now - 9.88,
        duration_ms=120.0,
        status=SpanStatus.OK,
        mcp_method="tools/call",
        tool_name="search_docs",
        protocol_version="2026-07-28",
        transport="streamable-http",
        server_name="docs-mcp",
        client_name="claude-desktop",
        http_status=200,
        input_preview='{"q":"otel"}',
        output_preview='{"hits":3}',
    )
    s2 = MCPSpan(
        trace_id=tid,
        span_id=child_sid,
        parent_span_id=root_sid,
        name="tools/call code_mode",
        kind=SpanKind.SERVER,
        start_time=now - 5.0,
        end_time=now - 4.5,
        duration_ms=500.0,
        status=SpanStatus.ERROR,
        error_type="sandbox_denied",
        error_message="open('/etc/passwd') blocked",
        mcp_method="tools/call",
        tool_name="code_mode",
        protocol_version="2026-07-28",
        transport="streamable-http",
        server_name="docs-mcp",
        client_name="superqode",
        http_status=200,
        code_mode=True,
        input_preview="open('/etc/passwd')",
    )
    assert store.record_many([s1, s2]) == 2

    analytics = store.analytics()
    summary = analytics["summary"]
    assert summary["total_calls"] == 2
    assert summary["unique_traces"] == 1
    assert summary["errors"] == 1
    assert summary["http200_errors"] == 1
    assert summary["error_rate"] == 50.0
    assert summary["code_mode_calls"] == 1
    assert summary["p50_ms"] > 0
    assert summary["p95_ms"] >= summary["p50_ms"]

    # Waterfall retrieval preserves parent/child linkage
    wf = store.get_trace(tid)
    assert [sp.span_id for sp in wf] == [root_sid, child_sid]
    assert wf[1].parent_span_id == root_sid

    # Metadata-only OTLP export strips raw payloads by default
    otlp_meta = export_otlp_json([s1, s2], include_payloads=False)
    serialized = json.dumps(otlp_meta)
    assert "mcp.method.name" in serialized
    assert "gen_ai.tool.name" in serialized
    assert "open('/etc/passwd')" not in serialized

    # Re-ingest OTLP payload into a brand new store (vendor-neutral OTLP test!)
    re_ingested = ingest_otlp_payload(otlp_meta, source="otlp")
    assert len(re_ingested) == 2
    assert {sp.tool_name for sp in re_ingested} == {"search_docs", "code_mode"}
    assert any(
        sp.status == SpanStatus.ERROR and sp.error_type == "sandbox_denied" for sp in re_ingested
    )


def test_localhost_ui_and_otlp_receiver_endpoints(tmp_path: Path):
    store = SuperTraceStore(tmp_path / "ui.db")
    app = build_ui_app(store=store)
    client = TestClient(app)

    # Dashboard HTML loads offline with zero external CDN dependencies
    home = client.get("/")
    assert home.status_code == 200
    assert "SUPERTRACE" in home.text
    assert "/v1/traces" in home.text

    # Ingest standard OTLP/HTTP JSON span (as emitted by official MCP TS/Python SDK or Vercel)
    now_ns = str(int(time.time() * 1_000_000_000))
    end_ns = str(int((time.time() + 0.085) * 1_000_000_000))
    otlp_req = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "external-mcp-server"}}
                    ]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": new_trace_id(),
                                "spanId": new_span_id(),
                                "name": "tools/call github_search",
                                "kind": 2,
                                "startTimeUnixNano": now_ns,
                                "endTimeUnixNano": end_ns,
                                "attributes": [
                                    {
                                        "key": "mcp.method.name",
                                        "value": {"stringValue": "tools/call"},
                                    },
                                    {
                                        "key": "gen_ai.tool.name",
                                        "value": {"stringValue": "github_search"},
                                    },
                                    {
                                        "key": "mcp.protocol.version",
                                        "value": {"stringValue": "2026-07-28"},
                                    },
                                    {
                                        "key": "http.response.status_code",
                                        "value": {"intValue": "200"},
                                    },
                                    {"key": "error.type", "value": {"stringValue": "rate_limited"}},
                                ],
                                "status": {"code": 2, "message": "GitHub API rate limit exceeded"},
                            }
                        ]
                    }
                ],
            }
        ]
    }
    resp = client.post("/v1/traces", json=otlp_req)
    assert resp.status_code == 200
    assert resp.json()["ingested"] == 1

    analytics = client.get("/api/analytics").json()
    assert analytics["summary"]["total_calls"] == 1
    assert analytics["summary"]["http200_errors"] == 1
    assert analytics["tools"][0]["tool"] == "github_search"
    assert analytics["failure_reasons"][0]["error_type"] == "rate_limited"

    spans = client.get("/api/spans").json()
    assert spans["count"] == 1
    trace_id = spans["items"][0]["trace_id"]

    wf = client.get(f"/api/traces/{trace_id}").json()
    assert len(wf["spans"]) == 1

    exported = client.get("/api/export")
    assert exported.status_code == 200
    assert "resourceSpans" in exported.json()


def test_cli_trace_commands_and_desktop_rpc(tmp_path: Path, monkeypatch):
    db = tmp_path / "cli.db"
    monkeypatch.setenv("SUPERTRACE_DB", str(db))
    otlp_file = tmp_path / "sample.json"
    sample_span = MCPSpan(
        name="tools/call list_files",
        mcp_method="tools/call",
        tool_name="list_files",
        server_name="fs-mcp",
        client_name="cursor",
        duration_ms=42.5,
    )
    otlp_file.write_text(json.dumps(export_otlp_json([sample_span])), encoding="utf-8")

    runner = CliRunner()
    res_imp = runner.invoke(trace_cli, ["import", str(otlp_file), "--db", str(db)])
    assert res_imp.exit_code == 0
    assert "Imported 1 spans" in res_imp.output

    res_mcp = runner.invoke(trace_cli, ["mcp", "--json", "--db", str(db)])
    assert res_mcp.exit_code == 0
    parsed = json.loads(res_mcp.output)
    assert parsed["summary"]["total_calls"] == 1
    assert parsed["tools"][0]["tool"] == "list_files"

    # Desktop RPC matches CLI data
    rpc_res = handle_desktop_rpc("supertrace.mcp.analytics", {})
    assert rpc_res["summary"]["total_calls"] == 1

    res_clear = runner.invoke(trace_cli, ["clear", "--db", str(db)])
    assert res_clear.exit_code == 0
    assert "Deleted 1 spans" in res_clear.output


def test_wrap_mcp_server_and_supertrace_mcp_server_and_search(tmp_path: Path):
    from mcp.server.mcpserver import MCPServer

    from superqode.supertrace import build_supertrace_mcp_server, wrap_mcp_server

    db = tmp_path / "sdk.db"
    store = SuperTraceStore(db)
    srv = wrap_mcp_server(MCPServer("weather-demo"), store=store)

    @srv.tool()
    def get_weather(city: str) -> str:
        if city == "fail":
            raise RuntimeError("upstream weather down")
        return f"Sunny in {city}"

    # Trigger both OK and ERROR tool calls
    assert get_weather("London") == "Sunny in London"
    try:
        get_weather("fail")
    except RuntimeError:
        pass

    analytics = store.analytics()
    assert analytics["summary"]["total_calls"] == 2
    assert analytics["summary"]["errors"] == 1
    assert analytics["tools"][0]["tool"] == "get_weather"

    # CLI search filters by error_type & status
    runner = CliRunner()
    res = runner.invoke(
        trace_cli,
        ["search", "--status", "error", "--error-type", "RuntimeError", "--json", "--db", str(db)],
    )
    assert res.exit_code == 0
    found = json.loads(res.output)
    assert len(found) == 1
    assert found[0]["tool_name"] == "get_weather"

    # SuperTrace MCP Server builds cleanly on SDK v2 for Trace-Driven Development
    st_mcp = build_supertrace_mcp_server(store=store)
    assert st_mcp.name == "supertrace"
