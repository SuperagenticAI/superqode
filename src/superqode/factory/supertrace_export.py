"""Explicit, bounded OTLP/HTTP delivery with a project-local outbox."""

from base64 import b64encode
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .definition import project_path
from .supertrace_otlp import OBSERVATION_ERRORS, _protobuf, project

PRESETS = {
    "otlp": ("OpenTelemetry", "http://127.0.0.1:4318/v1/traces", ""),
    "langsmith": ("LangSmith", "https://api.smith.langchain.com/otel/v1/traces", "Project"),
    "langfuse": ("Langfuse", "https://cloud.langfuse.com/api/public/otel/v1/traces", ""),
    "phoenix": ("Arize Phoenix", "http://127.0.0.1:6006/v1/traces", "Project"),
    "logfire": ("Logfire", "https://logfire-us.pydantic.dev/v1/traces", ""),
    "mlflow": ("MLflow", "http://127.0.0.1:5000/v1/traces", "Experiment ID"),
}
MAX_PENDING = 24
MAX_BODY = 4 * 1024 * 1024
RECLAIM_AFTER = 120
PRIVATE_LABEL_ATTRIBUTES = frozenset(
    {
        "agent.name",
        "gen_ai.provider.name",
        "gen_ai.request.model",
        "gen_ai.tool.name",
        "llm.model_name",
        "llm.provider",
        "tool.name",
    }
)


def presets():
    return {
        "destinations": [
            {"id": key, "name": name, "endpoint": endpoint, "routing": routing}
            for key, (name, endpoint, routing) in PRESETS.items()
        ]
    }


def _endpoint(endpoint):
    if (
        not isinstance(endpoint, str)
        or len(endpoint) > 500
        or any(c.isspace() or ord(c) < 32 for c in endpoint)
    ):
        raise ValueError("Enter a complete OTLP HTTP trace endpoint")
    url = urlsplit(endpoint)
    if (
        not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or not url.path.endswith("/v1/traces")
        or (
            url.scheme != "https"
            and (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"})
        )
    ):
        raise ValueError("Use an HTTPS /v1/traces endpoint or a loopback HTTP receiver")
    _ = url.port
    return endpoint


def _header(value):
    if (
        not isinstance(value, str)
        or len(value) > 4096
        or any(not 32 <= ord(c) <= 126 for c in value)
    ):
        raise ValueError("Use a printable ASCII destination setting")
    return value.strip()


def _prepare(root, reference, destination, endpoint, routing, *, projector=project):
    if destination not in PRESETS:
        raise ValueError("Choose a supported trace destination")
    endpoint = _endpoint(endpoint or PRESETS[destination][1])
    routing = _header(routing)
    if destination == "mlflow" and not routing:
        raise ValueError("MLflow requires the destination experiment ID")
    payload = projector(root, reference)
    resource = payload["resourceSpans"][0]
    from .supertrace_otlp import _attribute

    if destination == "phoenix" and routing:
        resource["resource"]["attributes"].append(_attribute("openinference.project.name", routing))
    spans = resource["scopeSpans"][0]["spans"]
    if destination == "langfuse":
        types = {
            "CHAIN": "chain",
            "AGENT": "agent",
            "LLM": "generation",
            "TOOL": "tool",
            "EVALUATOR": "evaluator",
        }
        for span in spans:
            kind = next(
                (
                    next(iter(item["value"].values()))
                    for item in span["attributes"]
                    if item["key"] == "openinference.span.kind"
                ),
                "",
            )
            span["attributes"].append(
                _attribute("langfuse.observation.type", types.get(kind, "event"))
            )
    span_count = len(spans)
    if not span_count:
        raise ValueError("This run has no completed trace spans yet")
    body = json.dumps(payload, separators=(",", ":")).encode()
    if len(body) > MAX_BODY:
        raise ValueError("This trace exceeds the export payload limit")
    token = hashlib.sha256(
        json.dumps([destination, endpoint, routing], separators=(",", ":")).encode() + body
    ).hexdigest()
    metadata = {
        "id": token,
        "destination": destination,
        "endpoint": endpoint,
        "routing": routing,
        "span_count": span_count,
        "bytes": len(body),
    }
    if _is_desktop_session(resource):
        metadata["source"] = "desktop-session"
    return metadata, body


def download(root, reference, *, projector=project):
    """Produce a bounded portable trace without opening a network connection."""
    _, body = _prepare(root, reference, "otlp", "", "", projector=projector)
    return {"json": body.decode("utf-8") + "\n"}


def preview(root, reference, *, destination, endpoint="", routing="", projector=project):
    metadata, _ = _prepare(root, reference, destination, endpoint, routing, projector=projector)
    return metadata


def _path(root):
    return project_path(Path(root).resolve(), ".superqode/supertrace/outbox.sqlite3")


def _connect(root):
    path = _path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("""create table if not exists deliveries (
        id text primary key, metadata text not null, body blob, state text not null,
        attempts integer not null, updated real not null, detail text not null
    )""")
    return conn


def enqueue(
    root, reference, *, destination, endpoint="", routing="", approved_digest, projector=project
):
    metadata, body = _prepare(root, reference, destination, endpoint, routing, projector=projector)
    if not approved_digest or metadata["id"] != approved_digest:
        raise ValueError("Preview and approve the current trace payload before queuing")
    with closing(_connect(root)) as conn, conn:
        conn.execute("begin immediate")
        old = conn.execute("select * from deliveries where id = ?", (metadata["id"],)).fetchone()
        if old and old["state"] not in {"discarded", "rejected"}:
            return _result(old)
        count = conn.execute("select count(*) from deliveries where body is not null").fetchone()[0]
        if count >= MAX_PENDING:
            raise ValueError("Trace export queue is full. Retry or discard a queued delivery.")
        attempts = old["attempts"] if old else 0
        conn.execute(
            "insert into deliveries values (?, ?, ?, 'pending', ?, ?, '') "
            "on conflict(id) do update set body = excluded.body, state = 'pending', "
            "updated = excluded.updated, detail = ''",
            (metadata["id"], json.dumps(metadata), body, attempts, time.time()),
        )
    return {**metadata, "state": "pending", "attempts": attempts, "detail": ""}


def _result(row):
    return {
        **json.loads(row["metadata"]),
        "state": row["state"],
        "attempts": row["attempts"],
        "detail": row["detail"],
    }


def queue(root):
    if not _path(root).is_file():
        return {"items": []}
    with closing(_connect(root)) as conn:
        rows = conn.execute(
            "select id,metadata,state,attempts,updated,detail from deliveries order by updated desc limit 100"
        ).fetchall()
    return {"items": [_result(row) for row in rows]}


def discard(root, delivery_id):
    with closing(_connect(root)) as conn, conn:
        updated = conn.execute(
            "update deliveries set state = 'discarded', body = null, updated = ?, detail = '' "
            "where id = ? and (state in ('pending', 'retry') or (state = 'sending' and updated < ?))",
            (time.time(), delivery_id, time.time() - RECLAIM_AFTER),
        ).rowcount
        if not updated:
            raise ValueError("Choose a queued or retryable trace delivery")
    return {"id": delivery_id, "state": "discarded"}


def _headers(metadata, credential, public_key):
    destination = metadata["destination"]
    routing = metadata["routing"]
    credential, public_key = _header(credential), _header(public_key)
    headers = {}
    if destination == "langsmith":
        if not credential:
            raise ValueError("Enter a LangSmith API key")
        headers["x-api-key"] = credential
        if routing:
            headers["Langsmith-Project"] = routing
    elif destination == "langfuse":
        if not credential or not public_key or ":" in public_key:
            raise ValueError("Enter the Langfuse public and secret keys")
        headers["Authorization"] = (
            "Basic " + b64encode(f"{public_key}:{credential}".encode()).decode()
        )
        headers["x-langfuse-ingestion-version"] = "4"
    elif destination == "logfire":
        if not credential:
            raise ValueError("Enter a Logfire write token")
        headers["Authorization"] = credential
    else:
        if credential:
            headers["Authorization"] = f"Bearer {credential}"
        if destination == "mlflow":
            headers["x-mlflow-experiment-id"] = routing
    return headers


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _transmit(metadata, body, headers):
    destination = metadata["destination"]
    use_json = destination in {"otlp", "mlflow"}
    headers["Content-Type"] = "application/json" if use_json else "application/x-protobuf"
    payload = body if use_json else _protobuf(json.loads(body))
    request = Request(metadata["endpoint"], data=payload, headers=headers, method="POST")
    try:
        with build_opener(ProxyHandler({}), _NoRedirect).open(request, timeout=8) as response:
            reply = response.read(65537)
            if len(reply) > 65536:
                return "unconfirmed", "Receiver response exceeded the OTLP response limit"
            if reply:
                if "json" in response.headers.get("Content-Type", "") or reply.lstrip().startswith(
                    b"{"
                ):
                    result = json.loads(reply)
                    rejected = int((result.get("partialSuccess") or {}).get("rejectedSpans", 0))
                else:
                    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
                        ExportTraceServiceResponse,
                    )

                    rejected = ExportTraceServiceResponse.FromString(
                        reply
                    ).partial_success.rejected_spans
                if rejected:
                    return "partial", f"Receiver rejected {rejected} spans"
            return "delivered", "Receiver accepted the OTLP request"
    except HTTPError as error:
        state = "retry" if error.code in {429, 502, 503, 504} else "rejected"
        return state, f"Receiver returned HTTP {error.code}"
    except (URLError, OSError):
        return "retry", "Receiver could not be reached or delivery was interrupted"
    except Exception:
        # Receiver-controlled response details are deliberately omitted.
        return "unconfirmed", "Receiver reply could not be decoded"


def _is_desktop_session(resource):
    return any(
        item["key"] == "service.name" and item["value"].get("stringValue") == "superqode-desktop"
        for item in resource["resource"]["attributes"]
    )


def _has_private_labels(resource):
    """Recognize payloads persisted by earlier builds with unfiltered labels."""
    for span in resource["scopeSpans"][0]["spans"]:
        attrs = {item["key"]: item["value"] for item in span["attributes"]}
        if not PRIVATE_LABEL_ATTRIBUTES.isdisjoint(attrs):
            return True
        agent = attrs.get("gen_ai.agent.name")
        if agent is not None and agent.get("stringValue") != "superqode":
            return True
        if span["name"] in {"chat", "execute_tool", "invoke_agent superqode"}:
            error = attrs.get("error.type")
            if error is not None and error.get("stringValue") not in OBSERVATION_ERRORS:
                return True
    return False


def send(root, delivery_id, *, credential="", public_key="", session_access=None):
    with closing(_connect(root)) as conn, conn:
        conn.execute("begin immediate")
        row = conn.execute("select * from deliveries where id = ?", (delivery_id,)).fetchone()
        if not row:
            raise ValueError("Choose a queued trace delivery")
        metadata = _result(row)
        if row["state"] == "sending" and row["updated"] >= time.time() - RECLAIM_AFTER:
            return metadata
        if row["body"] is None:
            return metadata
        resource = json.loads(row["body"])["resourceSpans"][0]
        if _is_desktop_session(resource) and (session_access is None or not session_access()):
            raise ValueError(
                "Enable session traces in the desktop project before sending this export"
            )
        if _has_private_labels(resource):
            detail = "Trace contains local labels. Preview and queue the run again."
            conn.execute(
                "update deliveries set state = 'rejected', body = null, detail = ?, updated = ? "
                "where id = ?",
                (detail, time.time(), delivery_id),
            )
            return {**metadata, "state": "rejected", "detail": detail}
        headers = _headers(metadata, credential, public_key)
        attempt = metadata["attempts"] + 1
        conn.execute(
            "update deliveries set state = 'sending', attempts = ?, updated = ? where id = ?",
            (attempt, time.time(), delivery_id),
        )
    try:
        state, detail = _transmit(metadata, row["body"], headers)
    except ImportError:
        state, detail = "retry", "OTLP protobuf support is unavailable in this installation"
    with closing(_connect(root)) as conn, conn:
        conn.execute(
            "update deliveries set state = ?, body = ?, detail = ?, updated = ? "
            "where id = ? and state = 'sending' and attempts = ?",
            (
                state,
                row["body"] if state == "retry" else None,
                detail,
                time.time(),
                delivery_id,
                attempt,
            ),
        )
        conn.execute(
            "delete from deliveries where body is null and id not in "
            "(select id from deliveries order by updated desc limit 100)"
        )
    return {**metadata, "state": state, "detail": detail, "attempts": attempt}
