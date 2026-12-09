"""Explicit, project-local import of structural OTLP JSON trace metadata."""

import base64
import binascii
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import time

from .definition import project_path
from .snapshot import canonical
from .supertrace import _identity

MAX_BYTES = 512 * 1024
MAX_SPANS = 2_000
MAX_TRACES = 100
PAGE_SIZE = 50
DB_PATH = ".superqode/supertrace/imports.sqlite3"
UINT63 = 2**63 - 1
OPERATIONS = {
    "invoke_workflow": "Workflow",
    "invoke_agent": "Agent",
    "chat": "Model",
    "text_completion": "Model",
    "generate_content": "Model",
    "execute_tool": "Tool",
    "embeddings": "Embedding",
    "retrieval": "Retrieval",
}
KINDS = {
    "CHAIN": "Workflow",
    "AGENT": "Agent",
    "LLM": "Model",
    "TOOL": "Tool",
    "EVALUATOR": "Check",
    "RETRIEVER": "Retrieval",
    "EMBEDDING": "Embedding",
}
STATUS = {
    0: "unknown",
    1: "completed",
    2: "failed",
    "STATUS_CODE_UNSET": "unknown",
    "STATUS_CODE_OK": "completed",
    "STATUS_CODE_ERROR": "failed",
}


def _items(obj, key, alias=None):
    if not isinstance(obj, dict):
        raise ValueError("Expected an OTLP trace object")
    rows = obj.get(key, obj.get(alias, []))
    if not isinstance(rows, list):
        raise ValueError("Expected an OTLP trace array")
    return rows


def _id(value, size):
    if (
        not isinstance(value, str)
        or len(value) != size
        or not re.fullmatch(r"[0-9a-fA-F]+", value)
        or not int(value, 16)
    ):
        raise ValueError("The OTLP file contains an invalid trace or span ID")
    return value.lower()


def _uint(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        value = int(value)
    return value if type(value) is int and 0 <= value <= UINT63 else None


def _field(obj, camel, snake):
    return obj.get(camel, obj.get(snake))


def _span(row):
    if not isinstance(row, dict):
        raise ValueError("Expected an OTLP span")
    trace = _id(_field(row, "traceId", "trace_id"), 32)
    identity = _id(_field(row, "spanId", "span_id"), 16)
    parent = _field(row, "parentSpanId", "parent_span_id")
    parent = _id(parent, 16) if parent not in (None, "") else ""
    start = _uint(_field(row, "startTimeUnixNano", "start_time_unix_nano"))
    end = _uint(_field(row, "endTimeUnixNano", "end_time_unix_nano"))
    if start is None or end is None or not 0 < start <= end:
        raise ValueError("The OTLP file contains invalid span timestamps")
    status = row.get("status") or {}
    status = status.get("code") if isinstance(status, dict) else None
    status = STATUS.get(status, "unknown") if type(status) in (str, int) else "unknown"
    metadata = {}
    for item in _items(row, "attributes"):
        if not isinstance(item, dict) or not isinstance(item.get("value"), dict):
            continue
        key, value = item.get("key"), item["value"]
        if key in ("gen_ai.operation.name", "openinference.span.kind"):
            label = _field(value, "stringValue", "string_value")
            if isinstance(label, str):
                metadata[key] = label
        elif key in ("gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens"):
            tokens = _uint(_field(value, "intValue", "int_value"))
            if tokens is not None:
                metadata[key] = tokens
    span = {
        "id": _identity("import-span", trace, identity, length=16),
        "parent": _identity("import-span", trace, parent, length=16) if parent else "",
        "title": OPERATIONS.get(metadata.get("gen_ai.operation.name"))
        or KINDS.get(metadata.get("openinference.span.kind"), "Span"),
        "status": status,
        "started_ns": start,
        "finished_ns": end,
    }
    for token in ("input", "output"):
        if (count := metadata.get(f"gen_ai.usage.{token}_tokens")) is not None:
            span[f"tokens_{token}"] = count
    return trace, span


def _depths(spans):
    depths = {}
    for identity in spans:
        chain = {}
        current = identity
        while current in spans and current not in depths:
            if current in chain:
                raise ValueError("The OTLP file contains circular parent spans")
            chain[current] = None
            current = spans[current]["parent"]
        depth = depths.get(current, -1)
        for item in reversed(chain):
            depth += 1
            depths[item] = depth
    return depths


def _record(trace, spans):
    depths = _depths(spans)
    rows = sorted(
        spans.values(), key=lambda span: (span["started_ns"], depths[span["id"]], span["id"])
    )
    roots = {row["status"] for row in rows if depths[row["id"]] == 0}
    status = "failed" if "failed" in roots else "completed" if "completed" in roots else "unknown"
    summary = {
        "id": "import_" + _identity(trace, rows, length=32),
        "status": status,
        "span_count": len(rows),
        "failed_spans": sum(row["status"] == "failed" for row in rows),
        "started_at": rows[0]["started_ns"] / 1e9,
        "finished_at": max(row["finished_ns"] for row in rows) / 1e9,
    }
    activity = [
        {
            **{
                key: value for key, value in row.items() if key not in {"started_ns", "finished_ns"}
            },
            "started_at": row["started_ns"] / 1e9,
            "finished_at": row["finished_ns"] / 1e9,
            "duration_seconds": (row["finished_ns"] - row["started_ns"]) / 1e9,
            "depth": depths[row["id"]],
        }
        for row in rows
    ]
    return {"run": summary, "activity": activity}


def _decode(root, encoded):
    if not isinstance(encoded, str) or not 0 < len(encoded) <= 4 * ((MAX_BYTES + 2) // 3):
        raise ValueError("Choose one OTLP JSON file up to 512 KiB")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("The selected file could not be read") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose one OTLP JSON file up to 512 KiB")
    try:
        request = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("The selected file is not valid OTLP JSON") from None
    traces = {}
    count = 0
    for resource in _items(request, "resourceSpans", "resource_spans"):
        for scope in _items(resource, "scopeSpans", "scope_spans"):
            for row in _items(scope, "spans"):
                count += 1
                if count > MAX_SPANS:
                    raise ValueError(f"Choose a file with at most {MAX_SPANS} spans")
                trace, span = _span(row)
                spans = traces.setdefault(trace, {})
                previous = spans.setdefault(span["id"], span)
                if len(traces) > MAX_TRACES:
                    raise ValueError(f"Choose a file with at most {MAX_TRACES} traces")
                if previous != span:
                    raise ValueError("The OTLP file contains conflicting copies of a span")
    if not traces:
        raise ValueError("The OTLP file contains no spans")
    records = [_record(trace, spans) for trace, spans in sorted(traces.items())]
    token = _identity("supertrace-import/1", str(root), sha256(raw).hexdigest(), length=64)
    return token, records


def _connect(root, *, create=False, writable=False):
    root = Path(root).resolve()
    path = project_path(root, DB_PATH)
    for suffix in ("-journal", "-wal", "-shm"):
        project_path(root, DB_PATH + suffix)
    if create:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        return sqlite3.connect(path, timeout=5)
    if not path.is_file():
        return None
    mode = "rw" if writable else "ro"
    conn = sqlite3.connect(path.as_uri() + f"?mode={mode}", uri=True, timeout=5)
    try:
        if conn.execute(
            "select 1 from sqlite_master where type = 'table' and name = 'traces'"
        ).fetchone():
            return conn
    except sqlite3.Error:
        conn.close()
        raise
    conn.close()
    return None


def preview(root, encoded):
    token, records = _decode(root, encoded)
    rows = [record["run"] for record in records]
    return {
        "digest": token,
        "traces": len(rows),
        "spans": sum(row["span_count"] for row in rows),
        "failed_traces": sum(row["status"] == "failed" for row in rows),
    }


def save(root, encoded, *, expected, confirmed):
    if confirmed is not True:
        raise ValueError("Confirm the trace import after previewing its metadata")
    token, records = _decode(root, encoded)
    if expected != token:
        raise ValueError("Preview this file in the selected project before importing it")
    with closing(_connect(root, create=True)) as conn, conn:
        conn.execute("""create table if not exists traces(
            id text primary key, imported_at real not null, summary text not null, activity text not null
        )""")
        conn.execute("create index if not exists traces_recent on traces(imported_at desc, id)")
        conn.executemany(
            "insert or ignore into traces values (?, ?, ?, ?)",
            [
                (
                    item["run"]["id"],
                    time.time(),
                    canonical(item["run"]),
                    canonical(item["activity"]),
                )
                for item in records
            ],
        )
    return {"ids": [item["run"]["id"] for item in records]}


def list_traces(root, offset=0):
    if type(offset) is not int or not 0 <= offset <= 2**31 - 1:
        raise ValueError("Choose a valid import page")
    conn = _connect(root)
    if conn is None:
        return {"items": [], "next_offset": None}
    with closing(conn):
        rows = conn.execute(
            "select summary from traces order by imported_at desc, id limit ? offset ?",
            (PAGE_SIZE + 1, offset),
        ).fetchall()
    return {
        "items": [json.loads(row[0]) for row in rows[:PAGE_SIZE]],
        "next_offset": offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None,
    }


def inspect(root, identity):
    _validate_identity(identity)
    conn = _connect(root)
    if conn is not None:
        with closing(conn):
            row = conn.execute(
                "select summary, activity from traces where id = ?", (identity,)
            ).fetchone()
        if row is not None:
            return {"run": json.loads(row[0]), "activity": json.loads(row[1])}
    raise ValueError("Choose an imported trace in this project")


def remove(root, identity, *, confirmed):
    if confirmed is not True:
        raise ValueError("Confirm removal of the selected import")
    _validate_identity(identity)
    conn = _connect(root, writable=True)
    if conn is not None:
        with closing(conn), conn:
            conn.execute("pragma secure_delete = on")
            conn.execute("delete from traces where id = ?", (identity,))
    return {"id": identity}


def _validate_identity(identity):
    if not isinstance(identity, str) or not re.fullmatch(r"import_[0-9a-f]{32}", identity):
        raise ValueError("Choose an imported trace in this project")
