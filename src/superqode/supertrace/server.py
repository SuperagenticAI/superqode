"""Localhost SuperTrace MCP Observability UI and built-in OTLP/HTTP receiver.

Serves:
- ``GET /``: Zero-dependency, offline-ready local observability dashboard with
  KPIs, SVG charts (volume/errors, P50/P95 tool latency, failure reasons,
  client/server breakdown), live span table, and distributed waterfall viewer.
- ``POST /v1/traces``: Standard OpenTelemetry OTLP/HTTP JSON receiver so any
  MCP server (official TS/Python SDK, Vercel mcp-handler, LangSmith, Langfuse)
  can stream traces directly to ``OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4319``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from superqode import __version__

from .otlp import export_otlp_json, ingest_otlp_payload
from .store import SuperTraceStore, get_default_store


def build_ui_app(store: SuperTraceStore | None = None) -> Starlette:
    """Create the local SuperTrace Web UI + OTLP receiver ASGI application."""
    trace_store = store or get_default_store()

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(_DASHBOARD_HTML)

    async def health(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "service": "supertrace-mcp",
                "version": __version__,
                "db_path": str(trace_store.db_path),
            }
        )

    async def api_analytics(request: Request) -> JSONResponse:
        server = request.query_params.get("server") or None
        since_raw = request.query_params.get("since_seconds")
        since_seconds: float | None = None
        if since_raw:
            try:
                since_seconds = float(since_raw)
            except ValueError:
                since_seconds = None
        return JSONResponse(trace_store.analytics(since_seconds=since_seconds, server=server))

    async def api_spans(request: Request) -> JSONResponse:
        limit_raw = request.query_params.get("limit", "100")
        try:
            limit = max(1, min(int(limit_raw), 1000))
        except ValueError:
            limit = 100
        spans = trace_store.list_spans(
            limit=limit,
            server=request.query_params.get("server") or None,
            tool=request.query_params.get("tool") or None,
            status=request.query_params.get("status") or None,
            method=request.query_params.get("method") or None,
            client=request.query_params.get("client") or None,
            search=request.query_params.get("search") or None,
        )
        return JSONResponse({"items": [s.to_dict() for s in spans], "count": len(spans)})

    async def api_trace(request: Request) -> JSONResponse:
        trace_id = request.path_params["trace_id"]
        spans = trace_store.get_trace(trace_id)
        return JSONResponse({"trace_id": trace_id, "spans": [s.to_dict() for s in spans]})

    async def otlp_ingest(request: Request) -> JSONResponse:
        raw = await request.body()
        if not raw:
            return JSONResponse({"ingested": 0})
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            return JSONResponse(
                {"error": f"Invalid OTLP JSON payload: {exc}"},
                status_code=400,
            )
        spans = ingest_otlp_payload(payload, source="otlp")
        count = trace_store.record_many(spans)
        return JSONResponse({"partialSuccess": {}, "ingested": count})

    async def api_import(request: Request) -> JSONResponse:
        raw = await request.body()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            return JSONResponse({"error": f"Invalid JSON: {exc}"}, status_code=400)
        spans = ingest_otlp_payload(payload, source="import")
        count = trace_store.record_many(spans)
        return JSONResponse({"imported": count})

    async def api_export(request: Request) -> Response:
        include_payloads = request.query_params.get("include_payloads", "").lower() in {
            "1",
            "true",
            "yes",
        }
        spans = trace_store.list_spans(limit=2000)
        payload = export_otlp_json(spans, include_payloads=include_payloads)
        return Response(
            content=json.dumps(payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="supertrace-mcp-otlp.json"'},
        )

    async def api_clear(_request: Request) -> JSONResponse:
        deleted = trace_store.clear()
        return JSONResponse({"deleted": deleted})

    async def logo(_request: Request) -> Response:
        logo_path = Path(__file__).resolve().parent / "assets" / "supertrace-logo.png"
        if not logo_path.is_file():
            return Response(status_code=404)
        return Response(
            content=logo_path.read_bytes(),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    return Starlette(
        routes=[
            Route("/", index, methods=["GET"]),
            Route("/assets/supertrace-logo.png", logo, methods=["GET"]),
            Route("/health", health, methods=["GET"]),
            Route("/v1/traces", otlp_ingest, methods=["POST"]),
            Route("/api/analytics", api_analytics, methods=["GET"]),
            Route("/api/spans", api_spans, methods=["GET"]),
            Route("/api/traces/{trace_id}", api_trace, methods=["GET"]),
            Route("/api/import", api_import, methods=["POST"]),
            Route("/api/export", api_export, methods=["GET"]),
            Route("/api/clear", api_clear, methods=["POST"]),
        ]
    )


_DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>SuperTrace · Local-First MCP Observability</title>
<link rel="icon" type="image/png" href="/assets/supertrace-logo.png" />
<style>
  :root {
    --bg: #09090d;
    --panel: #111118;
    --panel2: #171722;
    --border: rgba(255,255,255,0.09);
    --text: #f4f4f8;
    --muted: #9898ab;
    --purple: #a78bfa;
    --pink: #f472b6;
    --green: #34d399;
    --amber: #fbbf24;
    --red: #f87171;
    --blue: #60a5fa;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    font-size: 13px; line-height: 1.5;
  }
  code, pre, .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, monospace; }
  header {
    position: sticky; top: 0; z-index: 20;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
    padding: 12px 20px; background: rgba(9,9,13,0.9); backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 10px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: var(--green); box-shadow: 0 0 10px var(--green); }
  .brand h1 { margin: 0; font-size: 15px; font-weight: 800; letter-spacing: 0.02em; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px;
    border-radius: 999px; border: 1px solid var(--border); background: var(--panel);
    font-size: 11px; color: var(--muted);
  }
  .pill strong { color: var(--text); }
  .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  button {
    cursor: pointer; border-radius: 8px; border: 1px solid var(--border);
    background: var(--panel2); color: var(--text); padding: 6px 11px;
    font-size: 12px; font-weight: 600; transition: border-color .15s, background .15s;
  }
  button:hover { border-color: rgba(167,139,250,0.55); background: #1d1d2b; }
  button.primary { background: linear-gradient(90deg, #7c1fe8, #e9198c); border: none; color: #fff; }
  button.danger:hover { border-color: var(--red); color: var(--red); }
  main { max-width: 1400px; margin: 0 auto; padding: 18px 20px 60px; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;
  }
  .kpi-label { font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.1em; color: var(--muted); font-weight: 700; }
  .kpi-val { margin-top: 6px; font-size: 24px; font-weight: 800; letter-spacing: -0.02em; }
  .kpi-sub { margin-top: 2px; font-size: 11px; color: var(--muted); }
  .charts { display: grid; grid-template-columns: 1.4fr 1fr 0.9fr; gap: 14px; margin-top: 14px; }
  @media (max-width: 1040px) { .charts { grid-template-columns: 1fr; } }
  .card h2 {
    margin: 0 0 10px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.12em;
    color: var(--purple); display: flex; align-items: center; justify-content: space-between;
  }
  .bars { display: flex; flex-direction: column; gap: 8px; }
  .bar-row { display: grid; grid-template-columns: 130px 1fr 78px; align-items: center; gap: 8px; font-size: 12px; }
  .bar-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
  .bar-track { height: 8px; background: rgba(255,255,255,0.06); border-radius: 999px; overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 999px; }
  .bar-val { text-align: right; color: var(--muted); font-size: 11px; }
  .section { margin-top: 16px; }
  .filters { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; align-items: center; }
  input, select {
    background: var(--panel2); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 6px 10px; font-size: 12px; outline: none;
  }
  input:focus, select:focus { border-color: var(--purple); }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th {
    text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border);
    font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted);
  }
  td { padding: 8px 10px; border-bottom: 1px solid rgba(255,255,255,0.04); vertical-align: middle; }
  tr.click { cursor: pointer; }
  tr.click:hover td { background: rgba(167,139,250,0.07); }
  .badge {
    display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 700;
  }
  .ok { background: rgba(52,211,153,0.14); color: var(--green); }
  .err { background: rgba(248,113,113,0.16); color: var(--red); }
  .cm { background: rgba(167,139,250,0.16); color: var(--purple); }
  .empty {
    margin-top: 16px; padding: 22px; border-radius: 12px; border: 1px dashed rgba(167,139,250,0.35);
    background: rgba(124,31,232,0.06);
  }
  .empty pre {
    background: #07070b; border: 1px solid var(--border); padding: 10px 12px;
    border-radius: 8px; overflow-x: auto; font-size: 12px; color: var(--green);
  }
  .drawer {
    position: fixed; right: 0; top: 0; bottom: 0; width: min(620px, 95vw);
    background: #0d0d14; border-left: 1px solid var(--border); z-index: 40;
    display: none; flex-direction: column; box-shadow: -20px 0 60px rgba(0,0,0,0.7);
  }
  .drawer.open { display: flex; }
  .drawer-head {
    display: flex; align-items: center; justify-content: space-between;
    padding: 14px 18px; border-bottom: 1px solid var(--border);
  }
  .drawer-body { padding: 16px 18px; overflow-y: auto; flex: 1; }
  .wf-item {
    border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px;
    margin-bottom: 10px; background: var(--panel);
  }
  .wf-pre {
    margin: 6px 0 0; padding: 8px 10px; background: #07070b; border-radius: 6px;
    font-size: 11.5px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; color: #d8d8e6;
  }
</style>
</head>
<body>
<header>
  <div class="brand">
    <img src="/assets/supertrace-logo.png" alt="SuperTrace" width="48" height="48" style="border-radius:11px;display:block;border:1px solid rgba(167,139,250,0.35);box-shadow:0 4px 16px rgba(124,31,232,0.3);" />
    <span class="dot"></span>
    <h1>SUPERTRACE · LOCAL MCP OBSERVABILITY</h1>
    <span class="pill mono" id="otlpPill">OTLP: <strong id="otlpUrl"></strong></span>
  </div>
  <div class="actions">
    <select id="windowSelect" title="Time window">
      <option value="">All time</option>
      <option value="900">Last 15m</option>
      <option value="3600">Last 1h</option>
      <option value="86400">Last 24h</option>
      <option value="604800">Last 7d</option>
    </select>
    <button id="refreshBtn">Refresh</button>
    <button id="autoBtn">Auto: ON</button>
    <button id="exportBtn">Export OTLP</button>
    <label style="display:inline-flex;align-items:center;">
      <input type="file" id="importInput" accept=".json" style="display:none" />
      <button type="button" id="importBtn">Import OTLP</button>
    </label>
    <button class="danger" id="clearBtn">Clear</button>
  </div>
</header>

<main>
  <section class="kpis" id="kpis"></section>

  <section id="emptyState" class="empty" style="display:none;">
    <h2 style="margin:0 0 8px;color:var(--purple);font-size:14px;">No local MCP traces yet — connect any MCP server in 10 seconds</h2>
    <p style="margin:0 0 10px;color:var(--muted);">100% local-first. Zero data leaves your machine. Works with any MCP server (Claude Desktop, Cursor, Zed, Codex, Vercel mcp-handler, or SuperQode):</p>
    <pre><code># 1. Point any OpenTelemetry-instrumented MCP server at SuperTrace:
export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4319"

# 2. Or wrap any stdio MCP server with zero code changes:
sq trace wrap -- npx -y @modelcontextprotocol/server-filesystem .

# 3. Or proxy any Streamable HTTP MCP server:
sq trace proxy --target http://127.0.0.1:8000/mcp --listen 127.0.0.1:8787</code></pre>
  </section>

  <section class="charts" id="chartsSection">
    <div class="card">
      <h2>Call Volume &amp; Errors <span class="mono" style="color:var(--muted);font-size:10px;">TIME SERIES</span></h2>
      <div id="tsChart"></div>
    </div>
    <div class="card">
      <h2>P50 / P95 Latency by Tool <span class="mono" style="color:var(--muted);font-size:10px;">MS</span></h2>
      <div class="bars" id="latencyBars"></div>
    </div>
    <div class="card">
      <h2>Failure Reasons &amp; Clients</h2>
      <div class="bars" id="errorBars"></div>
      <div style="height:12px"></div>
      <div class="bars" id="clientBars"></div>
    </div>
  </section>

  <section class="card section">
    <h2>Tools Performance <span class="mono" style="color:var(--muted);font-size:10px;">CLICK A TOOL TO FILTER</span></h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Tool</th><th>Calls</th><th>Errors</th><th>Error Rate</th>
            <th>P50</th><th>P75</th><th>P95</th><th>Top Error</th>
          </tr>
        </thead>
        <tbody id="toolsBody"></tbody>
      </table>
    </div>
  </section>

  <section class="card section">
    <h2>Live MCP Spans <span class="mono" style="color:var(--muted);font-size:10px;">CLICK A ROW FOR DISTRIBUTED WATERFALL</span></h2>
    <div class="filters">
      <input id="searchInput" placeholder="Search tool, server, trace_id, error..." style="min-width:240px;" />
      <select id="statusFilter">
        <option value="all">All statuses</option>
        <option value="ok">OK only</option>
        <option value="error">Errors only</option>
      </select>
      <select id="serverFilter"><option value="">All servers</option></select>
      <button id="resetFiltersBtn">Reset</button>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Time</th><th>Status</th><th>Method</th><th>Tool / Target</th>
            <th>Server</th><th>Client</th><th>Latency</th><th>HTTP</th><th>Error</th>
          </tr>
        </thead>
        <tbody id="spansBody"></tbody>
      </table>
    </div>
  </section>
</main>

<aside class="drawer" id="drawer">
  <div class="drawer-head">
    <div>
      <div style="font-size:11px;color:var(--purple);font-weight:700;letter-spacing:0.1em;">DISTRIBUTED TRACE WATERFALL</div>
      <div class="mono" id="drawerTraceId" style="font-size:12px;color:var(--muted);margin-top:2px;"></div>
    </div>
    <button id="closeDrawerBtn">Close</button>
  </div>
  <div class="drawer-body" id="drawerBody"></div>
</aside>

<script>
const state = { auto: true, tool: "", server: "", status: "all", search: "", since: "", client: "" };
document.getElementById("otlpUrl").textContent = `${location.origin}/v1/traces`;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function fmtTime(ts) {
  if (!ts) return "-";
  return new Date(ts * 1000).toLocaleTimeString();
}

function renderTimeSeries(series) {
  const el = document.getElementById("tsChart");
  if (!series || !series.length) { el.innerHTML = '<div style="color:var(--muted);padding:24px 0;">No data yet</div>'; return; }
  const maxVal = Math.max(1, ...series.map(b => b.calls));
  const w = 520, h = 150, pad = 16;
  const bw = Math.max(4, (w - pad * 2) / series.length - 3);
  const bars = series.map((b, i) => {
    const x = pad + i * ((w - pad * 2) / series.length);
    const okCount = Math.max(0, b.calls - b.errors);
    const totalH = (b.calls / maxVal) * (h - 28);
    const errH = (b.errors / maxVal) * (h - 28);
    const okH = totalH - errH;
    const yOk = h - 14 - okH;
    const yErr = yOk - errH;
    return `
      <g>
        <title>${b.calls} calls (${b.errors} errors) · avg ${b.avg_ms} ms</title>
        <rect x="${x.toFixed(1)}" y="${yOk.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0, okH).toFixed(1)}" rx="2" fill="#34d399" opacity="0.85"/>
        <rect x="${x.toFixed(1)}" y="${yErr.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0, errH).toFixed(1)}" rx="2" fill="#f87171"/>
      </g>`;
  }).join("");
  el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" style="width:100%;height:150px;display:block;">${bars}</svg>`;
}

async function loadAll() {
  const aParams = new URLSearchParams();
  if (state.server) aParams.set("server", state.server);
  if (state.since) aParams.set("since_seconds", state.since);
  const sParams = new URLSearchParams({ limit: "150" });
  if (state.server) sParams.set("server", state.server);
  if (state.tool) sParams.set("tool", state.tool);
  if (state.client) sParams.set("client", state.client);
  if (state.status !== "all") sParams.set("status", state.status);
  if (state.search) sParams.set("search", state.search);

  const [aRes, sRes] = await Promise.all([
    fetch(`/api/analytics?${aParams}`),
    fetch(`/api/spans?${sParams}`),
  ]);
  const analytics = await aRes.json();
  const spansData = await sRes.json();
  const s = analytics.summary;

  document.getElementById("emptyState").style.display = s.total_calls === 0 ? "block" : "none";
  document.getElementById("kpis").innerHTML = [
    ["Total MCP Calls", s.total_calls, `${s.unique_traces} traces · ${s.active_servers} servers`, "var(--text)"],
    ["Failure Rate", `${s.error_rate}%`, `${s.errors} failed (${s.http200_errors} on HTTP 200)`, s.errors > 0 ? "var(--red)" : "var(--green)"],
    ["P50 Latency", `${s.p50_ms} ms`, `avg ${s.avg_ms} ms`, "var(--green)"],
    ["P75 Latency", `${s.p75_ms} ms`, `${s.unique_tools} unique tools`, "var(--blue)"],
    ["P95 Latency", `${s.p95_ms} ms`, "tail tool latency", "var(--amber)"],
    ["Monty Code Mode", s.code_mode_calls, "sandboxed code_mode calls", "var(--purple)"],
  ].map(([l, v, sub, col]) => `
    <div class="card">
      <div class="kpi-label">${esc(l)}</div>
      <div class="kpi-val mono" style="color:${col}">${esc(v)}</div>
      <div class="kpi-sub">${esc(sub)}</div>
    </div>`).join("");

  renderTimeSeries(analytics.timeseries);

  const maxP95 = Math.max(1, ...analytics.tools.slice(0, 6).map(t => t.p95_ms));
  document.getElementById("latencyBars").innerHTML = analytics.tools.slice(0, 6).map(t => `
    <div class="bar-row">
      <div class="bar-name mono" title="${esc(t.tool)}">${esc(t.tool)}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.max(4, (t.p95_ms/maxP95)*100)}%;background:linear-gradient(90deg,#60a5fa,#a78bfa)"></div></div>
      <div class="bar-val mono">${t.p50_ms}/${t.p95_ms}</div>
    </div>`).join("") || '<div style="color:var(--muted)">No tool calls yet</div>';

  const maxErr = Math.max(1, ...analytics.failure_reasons.slice(0, 4).map(e => e.count));
  document.getElementById("errorBars").innerHTML = analytics.failure_reasons.slice(0, 4).map(e => `
    <div class="bar-row">
      <div class="bar-name mono" style="color:var(--red)">${esc(e.error_type)}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.max(8, (e.count/maxErr)*100)}%;background:var(--red)"></div></div>
      <div class="bar-val mono">${e.count} err</div>
    </div>`).join("") || '<div style="color:var(--green);font-size:12px;">Zero protocol errors</div>';

  const maxCli = Math.max(1, ...analytics.clients.slice(0, 4).map(c => c.calls));
  document.getElementById("clientBars").innerHTML = analytics.clients.slice(0, 4).map(c => `
    <div class="bar-row">
      <div class="bar-name">${esc(c.client)}</div>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.max(8, (c.calls/maxCli)*100)}%;background:var(--pink)"></div></div>
      <div class="bar-val mono">${c.calls} calls</div>
    </div>`).join("");

  const srvSel = document.getElementById("serverFilter");
  const curSrv = state.server;
  srvSel.innerHTML = '<option value="">All servers</option>' +
    analytics.servers.map(x => `<option value="${esc(x.server)}" ${x.server===curSrv?"selected":""}>${esc(x.server)} (${x.calls})</option>`).join("");

  document.getElementById("toolsBody").innerHTML = analytics.tools.map(t => `
    <tr class="click" data-tool="${esc(t.tool)}">
      <td class="mono" style="font-weight:700;color:var(--purple)">${esc(t.tool)}</td>
      <td class="mono">${t.calls}</td>
      <td class="mono" style="color:${t.errors?'var(--red)':'var(--muted)'}">${t.errors}</td>
      <td class="mono">${t.error_rate}%</td>
      <td class="mono">${t.p50_ms} ms</td>
      <td class="mono">${t.p75_ms} ms</td>
      <td class="mono">${t.p95_ms} ms</td>
      <td class="mono" style="color:var(--red)">${esc(t.top_error || "-")}</td>
    </tr>`).join("") || '<tr><td colspan="8" style="color:var(--muted)">No tool calls recorded yet</td></tr>';

  document.querySelectorAll("#toolsBody tr.click").forEach(tr => {
    tr.onclick = () => { state.tool = state.tool === tr.dataset.tool ? "" : tr.dataset.tool; loadAll(); };
  });

  document.getElementById("spansBody").innerHTML = spansData.items.map(sp => `
    <tr class="click" data-trace="${esc(sp.trace_id)}">
      <td class="mono" style="color:var(--muted)">${fmtTime(sp.start_time)}</td>
      <td><span class="badge ${sp.status==='error'?'err':'ok'}">${sp.status.toUpperCase()}</span>${sp.code_mode?' <span class="badge cm">MONTY</span>':''}</td>
      <td class="mono">${esc(sp.mcp_method || sp.name)}</td>
      <td class="mono" style="font-weight:600">${esc(sp.tool_name || sp.resource_uri || sp.prompt_name || "-")}</td>
      <td class="mono">${esc(sp.server_name || "-")}</td>
      <td>${esc(sp.client_name || sp.source)}</td>
      <td class="mono">${sp.duration_ms} ms</td>
      <td class="mono" style="color:${sp.http_status===200 && sp.status==='error'?'var(--amber)':'var(--muted)'}">${sp.http_status ?? "-"}</td>
      <td class="mono" style="color:var(--red)">${esc(sp.error_type || "")}</td>
    </tr>`).join("") || '<tr><td colspan="9" style="color:var(--muted)">No spans matching filter</td></tr>';

  document.querySelectorAll("#spansBody tr.click").forEach(tr => {
    tr.onclick = () => openTrace(tr.dataset.trace);
  });
}

async function openTrace(traceId) {
  const res = await fetch(`/api/traces/${encodeURIComponent(traceId)}`);
  const data = await res.json();
  document.getElementById("drawerTraceId").textContent = traceId;
  document.getElementById("drawerBody").innerHTML = data.spans.map(sp => {
    const indent = sp.parent_span_id ? 20 : 0;
    return `
      <div class="wf-item" style="margin-left:${indent}px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div>
            <span class="badge ${sp.status==='error'?'err':'ok'}">${sp.status.toUpperCase()}</span>
            <strong class="mono" style="margin-left:6px;">${esc(sp.name)}</strong>
          </div>
          <span class="mono" style="color:var(--amber)">${sp.duration_ms} ms</span>
        </div>
        <div class="mono" style="margin-top:6px;font-size:11px;color:var(--muted);">
          span=${esc(sp.span_id)} ${sp.parent_span_id ? `parent=${esc(sp.parent_span_id)}` : "(root)"} · server=${esc(sp.server_name || "-")} · transport=${esc(sp.transport || "-")} · proto=${esc(sp.protocol_version || "-")}
        </div>
        ${sp.error_message ? `<div class="wf-pre" style="color:var(--red);border:1px solid rgba(248,113,113,0.3);">${esc(sp.error_type)}: ${esc(sp.error_message)}</div>` : ""}
        ${sp.input_preview ? `<div style="margin-top:6px;font-size:10.5px;color:var(--muted);">INPUT (LOCAL ONLY)</div><div class="wf-pre">${esc(sp.input_preview)}</div>` : ""}
        ${sp.output_preview ? `<div style="margin-top:6px;font-size:10.5px;color:var(--muted);">OUTPUT (LOCAL ONLY)</div><div class="wf-pre">${esc(sp.output_preview)}</div>` : ""}
      </div>`;
  }).join("");
  document.getElementById("drawer").classList.add("open");
}

document.getElementById("closeDrawerBtn").onclick = () => document.getElementById("drawer").classList.remove("open");
document.getElementById("refreshBtn").onclick = loadAll;
document.getElementById("autoBtn").onclick = (e) => { state.auto = !state.auto; e.target.textContent = `Auto: ${state.auto?'ON':'OFF'}`; };
document.getElementById("exportBtn").onclick = () => { location.href = "/api/export"; };
document.getElementById("importBtn").onclick = () => document.getElementById("importInput").click();
document.getElementById("importInput").onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return;
  const text = await f.text();
  await fetch("/api/import", { method: "POST", headers: {"Content-Type":"application/json"}, body: text });
  e.target.value = "";
  loadAll();
};
document.getElementById("clearBtn").onclick = async () => {
  if (!confirm("Clear all local SuperTrace MCP spans?")) return;
  await fetch("/api/clear", { method: "POST" });
  loadAll();
};
document.getElementById("windowSelect").onchange = (e) => { state.since = e.target.value; loadAll(); };
document.getElementById("searchInput").oninput = (e) => { state.search = e.target.value; loadAll(); };
document.getElementById("statusFilter").onchange = (e) => { state.status = e.target.value; loadAll(); };
document.getElementById("serverFilter").onchange = (e) => { state.server = e.target.value; loadAll(); };
document.getElementById("resetFiltersBtn").onclick = () => {
  state.tool = ""; state.server = ""; state.status = "all"; state.search = ""; state.since = ""; state.client = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("statusFilter").value = "all";
  document.getElementById("serverFilter").value = "";
  document.getElementById("windowSelect").value = "";
  loadAll();
};

loadAll();
setInterval(() => { if (state.auto) loadAll(); }, 2500);
</script>
</body>
</html>
"""
