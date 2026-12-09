"""Thread-safe local SQLite store and analytics engine for SuperTrace MCP spans."""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Iterable

from .models import MCPSpan, SpanKind, SpanStatus

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS mcp_spans (
    span_id TEXT PRIMARY KEY,
    trace_id TEXT NOT NULL,
    parent_span_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    kind INTEGER NOT NULL DEFAULT 3,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    duration_ms REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'ok',
    error_type TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    mcp_method TEXT NOT NULL DEFAULT '',
    tool_name TEXT NOT NULL DEFAULT '',
    prompt_name TEXT NOT NULL DEFAULT '',
    resource_uri TEXT NOT NULL DEFAULT '',
    protocol_version TEXT NOT NULL DEFAULT '',
    session_id TEXT NOT NULL DEFAULT '',
    transport TEXT NOT NULL DEFAULT '',
    server_name TEXT NOT NULL DEFAULT '',
    client_name TEXT NOT NULL DEFAULT '',
    service_name TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'native',
    http_status INTEGER,
    code_mode INTEGER NOT NULL DEFAULT 0,
    input_preview TEXT NOT NULL DEFAULT '',
    output_preview TEXT NOT NULL DEFAULT '',
    attributes_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_mcp_spans_start ON mcp_spans(start_time DESC);
CREATE INDEX IF NOT EXISTS idx_mcp_spans_trace ON mcp_spans(trace_id, start_time ASC);
CREATE INDEX IF NOT EXISTS idx_mcp_spans_tool ON mcp_spans(tool_name, start_time DESC);
CREATE INDEX IF NOT EXISTS idx_mcp_spans_server ON mcp_spans(server_name, start_time DESC);
CREATE INDEX IF NOT EXISTS idx_mcp_spans_status ON mcp_spans(status, start_time DESC);
"""


def default_db_path() -> Path:
    """Return the default local SuperTrace SQLite path (``~/.superqode/supertrace/traces.db``)."""
    env_path = os.environ.get("SUPERTRACE_DB") or os.environ.get("SUPERQODE_SUPERTRACE_DB")
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".superqode" / "supertrace" / "traces.db"


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lo = int(math.floor(rank))
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = rank - lo
    return round(sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo]), 2)


class SuperTraceStore:
    """Local-first SQLite store (WAL mode) for vendor-neutral MCP OTel spans."""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path).expanduser() if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.executescript(SCHEMA_SQL)

    def record(self, span: MCPSpan) -> None:
        """Persist a single MCP span locally."""
        self.record_many([span])

    def record_many(self, spans: Iterable[MCPSpan]) -> int:
        """Persist multiple MCP spans atomically."""
        rows = []
        for s in spans:
            if not s.name:
                s.name = s.default_span_name()
            if s.end_time <= 0.0:
                s.end_time = s.start_time + (s.duration_ms / 1000.0)
            rows.append(
                (
                    s.span_id,
                    s.trace_id,
                    s.parent_span_id,
                    s.name,
                    int(s.kind),
                    float(s.start_time),
                    float(s.end_time),
                    float(s.duration_ms),
                    s.status,
                    s.error_type,
                    s.error_message,
                    s.mcp_method,
                    s.tool_name,
                    s.prompt_name,
                    s.resource_uri,
                    s.protocol_version,
                    s.session_id,
                    s.transport,
                    s.server_name,
                    s.client_name,
                    s.service_name,
                    s.source,
                    s.http_status,
                    1 if s.code_mode else 0,
                    s.input_preview,
                    s.output_preview,
                    json.dumps(s.attributes or {}, ensure_ascii=False, default=str),
                )
            )
        if not rows:
            return 0
        with self._lock:
            with self._connect() as conn:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO mcp_spans (
                        span_id, trace_id, parent_span_id, name, kind,
                        start_time, end_time, duration_ms, status, error_type,
                        error_message, mcp_method, tool_name, prompt_name,
                        resource_uri, protocol_version, session_id, transport,
                        server_name, client_name, service_name, source,
                        http_status, code_mode, input_preview, output_preview,
                        attributes_json
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    rows,
                )
        return len(rows)

    def _row_to_span(self, row: sqlite3.Row) -> MCPSpan:
        try:
            attrs = json.loads(row["attributes_json"] or "{}")
        except Exception:
            attrs = {}
        return MCPSpan(
            trace_id=row["trace_id"],
            span_id=row["span_id"],
            parent_span_id=row["parent_span_id"],
            name=row["name"],
            kind=int(row["kind"]),
            start_time=float(row["start_time"]),
            end_time=float(row["end_time"]),
            duration_ms=float(row["duration_ms"]),
            status=row["status"],
            error_type=row["error_type"],
            error_message=row["error_message"],
            mcp_method=row["mcp_method"],
            tool_name=row["tool_name"],
            prompt_name=row["prompt_name"],
            resource_uri=row["resource_uri"],
            protocol_version=row["protocol_version"],
            session_id=row["session_id"],
            transport=row["transport"],
            server_name=row["server_name"],
            client_name=row["client_name"],
            service_name=row["service_name"],
            source=row["source"],
            http_status=row["http_status"],
            code_mode=bool(row["code_mode"]),
            input_preview=row["input_preview"],
            output_preview=row["output_preview"],
            attributes=attrs if isinstance(attrs, dict) else {},
        )

    def list_spans(
        self,
        *,
        limit: int = 100,
        server: str | None = None,
        tool: str | None = None,
        status: str | None = None,
        method: str | None = None,
        client: str | None = None,
        search: str | None = None,
        since_seconds: float | None = None,
    ) -> list[MCPSpan]:
        clauses: list[str] = []
        params: list[Any] = []
        if server:
            clauses.append("server_name = ?")
            params.append(server)
        if tool:
            clauses.append("tool_name = ?")
            params.append(tool)
        if status and status != "all":
            clauses.append("status = ?")
            params.append(status)
        if method:
            clauses.append("mcp_method = ?")
            params.append(method)
        if client:
            clauses.append("client_name = ?")
            params.append(client)
        if since_seconds is not None and since_seconds > 0:
            clauses.append("start_time >= ?")
            params.append(time.time() - since_seconds)
        if search:
            like = f"%{search}%"
            clauses.append(
                "(name LIKE ? OR tool_name LIKE ? OR server_name LIKE ? "
                "OR error_message LIKE ? OR input_preview LIKE ? OR trace_id LIKE ?)"
            )
            params.extend([like] * 6)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM mcp_spans {where} ORDER BY start_time DESC LIMIT ?"
        params.append(max(1, min(limit, 5_000)))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_span(r) for r in rows]

    def get_trace(self, trace_id: str) -> list[MCPSpan]:
        """Return all spans belonging to ``trace_id`` ordered chronologically."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM mcp_spans WHERE trace_id = ? ORDER BY start_time ASC, span_id ASC",
                (trace_id,),
            ).fetchall()
        return [self._row_to_span(r) for r in rows]

    def clear(self) -> int:
        """Delete all stored MCP spans and return the number deleted."""
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM mcp_spans")
                return cur.rowcount

    def analytics(
        self,
        *,
        since_seconds: float | None = None,
        server: str | None = None,
        buckets: int = 24,
    ) -> dict[str, Any]:
        """Compute Vercel/LangSmith-grade MCP observability metrics locally."""
        spans = self.list_spans(limit=5_000, server=server, since_seconds=since_seconds)
        total = len(spans)
        errors = [s for s in spans if s.status == SpanStatus.ERROR]
        http200_errors = [s for s in errors if s.http_status == 200]
        code_mode_calls = [s for s in spans if s.code_mode]
        durations = sorted(s.duration_ms for s in spans)

        # Groupings
        by_tool: dict[str, list[MCPSpan]] = defaultdict(list)
        by_server: dict[str, list[MCPSpan]] = defaultdict(list)
        by_client: dict[str, list[MCPSpan]] = defaultdict(list)
        by_error_type: dict[str, int] = defaultdict(int)
        by_method: dict[str, int] = defaultdict(int)
        unique_traces: set[str] = set()

        for s in spans:
            unique_traces.add(s.trace_id)
            if s.tool_name:
                by_tool[s.tool_name].append(s)
            server_key = s.server_name or s.service_name or "unknown"
            by_server[server_key].append(s)
            client_key = s.client_name or s.source or "unknown"
            by_client[client_key].append(s)
            if s.mcp_method:
                by_method[s.mcp_method] += 1
            if s.status == SpanStatus.ERROR:
                by_error_type[s.error_type or "unknown_error"] += 1

        def _summarize_group(items: list[MCPSpan]) -> dict[str, Any]:
            durs = sorted(x.duration_ms for x in items)
            err_items = [x for x in items if x.status == SpanStatus.ERROR]
            err_counts: dict[str, int] = defaultdict(int)
            for e in err_items:
                err_counts[e.error_type or "error"] += 1
            top_err = max(err_counts.items(), key=lambda kv: kv[1])[0] if err_counts else ""
            return {
                "calls": len(items),
                "errors": len(err_items),
                "error_rate": round((len(err_items) / len(items)) * 100.0, 1) if items else 0.0,
                "p50_ms": _percentile(durs, 50),
                "p75_ms": _percentile(durs, 75),
                "p95_ms": _percentile(durs, 95),
                "avg_ms": round(sum(durs) / len(durs), 2) if durs else 0.0,
                "top_error": top_err,
            }

        tools_summary = [
            {"tool": name, **_summarize_group(items)}
            for name, items in sorted(by_tool.items(), key=lambda kv: -len(kv[1]))
        ]
        servers_summary = [
            {"server": name, **_summarize_group(items)}
            for name, items in sorted(by_server.items(), key=lambda kv: -len(kv[1]))
        ]
        clients_summary = [
            {"client": name, **_summarize_group(items)}
            for name, items in sorted(by_client.items(), key=lambda kv: -len(kv[1]))
        ]
        failure_reasons = [
            {"error_type": et, "count": cnt}
            for et, cnt in sorted(by_error_type.items(), key=lambda kv: -kv[1])
        ]
        methods_summary = [
            {"method": m, "count": c} for m, c in sorted(by_method.items(), key=lambda kv: -kv[1])
        ]

        # Time-series buckets for charts
        timeseries = _build_timeseries(spans, buckets=max(4, min(buckets, 60)))

        return {
            "db_path": str(self.db_path),
            "summary": {
                "total_calls": total,
                "unique_traces": len(unique_traces),
                "errors": len(errors),
                "http200_errors": len(http200_errors),
                "error_rate": round((len(errors) / total) * 100.0, 1) if total else 0.0,
                "p50_ms": _percentile(durations, 50),
                "p75_ms": _percentile(durations, 75),
                "p95_ms": _percentile(durations, 95),
                "avg_ms": round(sum(durations) / total, 2) if total else 0.0,
                "unique_tools": len(by_tool),
                "active_servers": len(by_server),
                "code_mode_calls": len(code_mode_calls),
            },
            "tools": tools_summary[:50],
            "servers": servers_summary[:30],
            "clients": clients_summary[:30],
            "failure_reasons": failure_reasons[:20],
            "methods": methods_summary[:20],
            "timeseries": timeseries,
        }


def _build_timeseries(spans: list[MCPSpan], buckets: int = 24) -> list[dict[str, Any]]:
    if not spans:
        return []
    times = [s.start_time for s in spans]
    t_min, t_max = min(times), max(times)
    span_range = max(t_max - t_min, 60.0)
    step = span_range / buckets
    out = [
        {"ts": round(t_min + i * step, 2), "calls": 0, "errors": 0, "avg_ms": 0.0, "_sum": 0.0}
        for i in range(buckets)
    ]
    for s in spans:
        idx = int((s.start_time - t_min) / step)
        idx = max(0, min(buckets - 1, idx))
        out[idx]["calls"] += 1
        if s.status == SpanStatus.ERROR:
            out[idx]["errors"] += 1
        out[idx]["_sum"] += s.duration_ms
    for b in out:
        if b["calls"]:
            b["avg_ms"] = round(b["_sum"] / b["calls"], 2)
        del b["_sum"]
    return out


_DEFAULT_STORE: SuperTraceStore | None = None
_DEFAULT_LOCK = threading.Lock()


def get_default_store() -> SuperTraceStore:
    """Return process-wide singleton ``SuperTraceStore``."""
    global _DEFAULT_STORE
    with _DEFAULT_LOCK:
        expected = default_db_path()
        if _DEFAULT_STORE is None or _DEFAULT_STORE.db_path != expected:
            _DEFAULT_STORE = SuperTraceStore(expected)
        return _DEFAULT_STORE
