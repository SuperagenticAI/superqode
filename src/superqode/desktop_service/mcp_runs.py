"""Project-scoped MCP Tasks. A committed desktop job is the durable submission receipt."""

import hashlib
import json
import secrets
import time
import uuid
from datetime import datetime, timezone

from .conversations import answer


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _digest(root, harness):
    from superqode.harness.catalog import resolve_harness

    definition = resolve_harness(harness, root=root)
    if definition.spec.runtime.backend != "builtin":
        raise ValueError("Choose a built-in SuperQode harness with Ask permissions")
    return definition.digest


def _iso(timestamp):
    return (
        datetime.fromtimestamp(timestamp, timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _snapshot(service, row, outcome=False):
    request = json.loads(row["request"])
    meta = request["_mcp"]
    state = row["status"]
    status = {
        "completed": "completed",
        "cancelled": "cancelled",
        "failed": "failed",
        "regressed": "failed",
    }.get(state, "working")
    progress = service._all(
        "SELECT count(*) AS n, max(seq) AS last FROM events WHERE job=?", (row["id"],)
    )[0]
    updated = row["updated"]
    if progress["last"]:
        event = service._all("SELECT payload FROM events WHERE seq=?", (progress["last"],))[0]
        updated = max(updated, json.loads(event["payload"]).get("at", 0))
    label = {
        "needs_approval": "Awaiting approval on Mac or iPhone",
        "interrupted": "Interrupted — review on Mac to retry or cancel",
    }.get(state, state.capitalize())
    detail = {
        "taskId": meta["id"],
        "job": row["id"],
        "attempt": meta["attempt"],
        "state": state,
        "events": progress["n"],
    }
    snapshot = dict(
        taskId=meta["id"],
        status=status,
        createdAt=_iso(meta["created"]),
        lastUpdatedAt=_iso(updated),
        ttlMs=None,
        pollIntervalMs=2000,
        statusMessage=f"{label} · attempt {meta['attempt']} · {progress['n']} events",
        _meta={"dev.superqode/run": detail},
    )
    if outcome and status == "completed":
        text = answer(service, row["id"]) or "Run completed without a visible answer."
        snapshot["result"] = {
            "content": [{"type": "text", "text": text}],
            "structuredContent": detail,
        }
    if outcome and status == "failed":
        snapshot["error"] = {"code": -32603, "message": "Harness failed. Review the run on Mac."}
    return snapshot


def handle(service, action, params):
    # Serialize grant rotation, deduplication and restart decisions with job creation.
    with service.lock:
        if action in {"enable", "disable", "review", "retry", "stop"}:
            project = params["project"]
            root = service.project(project)
            grants = service._all("SELECT * FROM mcp_grants WHERE project=?", (project,))
            if action == "disable":
                service._write("DELETE FROM mcp_grants WHERE project=?", (project,))
                return {}
            if action == "enable":
                if grants:
                    raise ValueError("Revoke the existing configuration first")
                config = {k: params[k].strip() for k in ("harness", "provider", "model")}
                if not all(config.values()) or config["provider"] == "agent":
                    raise ValueError("Choose a native harness, provider and model first")
                config["expected_digest"] = _digest(root, config["harness"])
                token = secrets.token_urlsafe(32)
                service._write(
                    "INSERT INTO mcp_grants VALUES(?,?,?,?,?)",
                    (project, uuid.uuid4().hex, _hash(token), str(root), json.dumps(config)),
                )
                return {"token": token, "state": str(service.root)}
        else:
            grants = service._all(
                "SELECT * FROM mcp_grants WHERE token_hash=?", (_hash(params["token"]),)
            )
            if not grants:
                raise ValueError("MCP access revoked or unknown")
            project = grants[0]["project"]

        grant = grants[0] if grants else None
        # Only the Mac review panel can see attempts from revoked configurations.
        query = """SELECT * FROM jobs WHERE project=? AND json_extract(request,'$._mcp.id') IS NOT NULL"""
        args = [project]
        if action not in {"review", "stop", "retry"}:
            query += " AND json_extract(request,'$._mcp.grant')=?"
            args.append(grant["id"])
        if action == "review" or action == "list":
            rows = service._all(query + " ORDER BY rowid DESC", args)
            latest = {}
            for row in rows:
                meta = json.loads(row["request"])["_mcp"]
                latest.setdefault(meta["id"], row)
            return {
                "config": json.loads(grant["config"]) if grant else {},
                "runs": [
                    _snapshot(service, row)
                    for i, row in enumerate(latest.values())
                    if i < 20 or row["status"] == "interrupted"
                ],
            }
        if action == "submit":
            prompt = params["prompt"].strip()
            key = params["request_id"]
            if not key.strip() or len(key) > 128:
                raise ValueError("Supply a stable request ID of up to 128 characters")
            rows = service._all(
                query + " AND json_extract(request,'$._mcp.key')=? ORDER BY rowid DESC LIMIT 1",
                (*args, key),
            )
            if rows:
                if json.loads(rows[0]["request"])["prompt"] != prompt:
                    raise ValueError("Request ID already used for another prompt")
                return _snapshot(service, rows[0])
            meta = dict(
                id=uuid.uuid4().hex, grant=grant["id"], key=key, attempt=1, created=time.time()
            )
        else:
            rows = service._all(
                query + " AND json_extract(request,'$._mcp.id')=? ORDER BY rowid DESC LIMIT 1",
                (*args, params["taskId"]),
            )
            if not rows:
                raise ValueError("Unknown task")
            row = rows[0]
            if action == "get":
                return _snapshot(service, row, True)
            if action in {"stop", "retry"} and row["id"] != params["job"]:
                raise ValueError("Run changed. Refresh and review again.")
            if action in {"stop", "cancel"}:
                if row["status"] == "interrupted":
                    service._status(row["id"], "cancelled")
                elif row["status"] != "cancelled":
                    service.dispatch("jobs.cancel", {"id": row["id"]})
                return {}
            if action != "retry" or row["status"] != "interrupted":
                raise ValueError("Only interrupted runs can be retried")
            request = json.loads(row["request"])
            meta, prompt = request["_mcp"], request["prompt"]
            if not grant or meta["grant"] != grant["id"]:
                raise ValueError("This configuration was revoked. Start a new task.")
            meta["attempt"] += 1

        config = json.loads(grant["config"])
        root = service.project(project)
        if (
            str(root) != grant["path"]
            or _digest(root, config["harness"]) != config["expected_digest"]
        ):
            raise ValueError("Project or harness changed. Review the configuration on Mac.")
        job = service.start(
            project,
            "task",
            {**config, "prompt": prompt, "permission_mode": "ask", "interaction_mode": "code"},
            mcp=meta,
        )
        return _snapshot(service, service._all("SELECT * FROM jobs WHERE id=?", (job["id"],))[0])


def bridge():
    """One bounded request from the bundled SDK helper. Never create an engine here."""
    import os
    import sys
    from pathlib import Path

    from .daemon import connect

    params = json.load(sys.stdin)
    action = params.pop("action")
    if action not in {"get", "submit", "cancel", "list"}:
        raise ValueError("Unsupported task operation")
    params["token"] = os.environ["SUPERQODE_MCP_GRANT"]
    client, stream, _ = connect(Path(os.environ["SUPERQODE_MCP_STATE"]))
    with client, stream:
        client.settimeout(30)
        request = {"id": 1, "method": "mcp.runs." + action, "params": params}
        client.sendall((json.dumps(request, ensure_ascii=False) + "\n").encode())
        response = json.loads(stream.readline())
        if "error" in response:
            print(json.dumps({"error": response["error"]}))
            return
        result = response["result"]
        if action == "submit":
            result["resultType"] = "task"
        if action == "list":
            result = {"runs": result["runs"]}
        print(json.dumps({"result": result}))
