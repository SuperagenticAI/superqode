"""Versioned host interface. Local callers choose actions explicitly."""

import sqlite3
import subprocess
import time
from pathlib import Path

from superqode.quorum import adapters, local_reviewer, local_writer, readiness
from superqode.quorum import workflow as wf
from superqode.quorum.privacy import require_execution

from . import devices, projects, runner, runs, updates
from .store import digest, directory, ident, read

SCHEMA = "superqode.desk/1"
REQUIRED = {
    "capabilities": [],
    "inbox": [],
    "search": ["query"],
    "import": ["file", "confirm"],
    "issue": ["text"],
    "repair": ["url"],
    "trees": [],
    "agents": [],
    "models": [],
    "preview": ["goal", "team"],
    "start": ["goal", "team", "fingerprint", "key"],
    "status": ["run"],
    "events": ["run"],
    "stop": ["run"],
    "proof": ["run"],
    "compare": ["goal", "team", "key"],
    "schedule": [],
    "terminal": [],
    "host": [],
    "secret": ["id", "op"],
    "versions": [],
    "update": ["file"],
    "watch": [],
    "handoff": ["id"],
    "check": ["selector", "file"],
    "alerts": [],
    "html": ["file"],
}


def capabilities():
    return dict(
        schema=SCHEMA,
        actions={name: dict(required=fields) for name, fields in REQUIRED.items()},
        cursor="Last consumed event sequence within one run",
        idempotency="Pass the same key and identical arguments on retry",
        errors=["invalid", "denied", "unavailable"],
    )


def agents(root, p):
    if p.get("probe"):
        require_execution(root)
        if p["probe"] not in {"codex", "claude"}:
            raise ValueError("Choose Codex or Claude for an account check.")
        readiness.probe(p["probe"])
    ids = list(
        dict.fromkeys(
            [x.member_id for x in adapters.detect_native_clis()]
            + ["codex", "claude", "antigravity", "opencode"]
        )
    )
    local_seats = {
        seat["id"]: seat for seat in (local_writer.qualified(), local_reviewer.qualified()) if seat
    }
    ids.extend(local_seats)
    items = []
    for member in ids:
        r = adapters.verify_subscription_route(member)
        items.append(
            dict(
                id=member,
                name=local_seats.get(member, {}).get("model", member),
                status=r.status,
                account="local" if member.startswith("local-") else readiness.status(member),
                available=r.available,
                writer=member in adapters.WRITABLE_CLI_COMMANDS
                or member.startswith("local-write-"),
                reason=r.reason
                if r.status != "not_installed"
                else f"Install {member} from Connect, then refresh.",
            )
        )
    return dict(items=items)


def mobile(root):
    items = []
    for row in wf.list_workflow_runs(root, limit=15, scoped_only=True):
        d = runs.state(root, row["run_id"])
        grades = []
        for s in d["stages"]:
            for b in (s["rounds"] or [{}])[-1].get("ballots", []):
                criteria = list((b.get("criteria") or {}).values())
                verdict = (
                    b["verdict"]
                    if b.get("verdict") in ("APPROVE", "REQUEST_CHANGES", "REJECT")
                    else "Pending"
                )
                score = f" · {criteria.count('MET')}/{len(criteria)}" if criteria else ""
                grades.append(f"{s['phase']} · {b['member_id']} · {verdict}{score}")
        items.append(
            dict(
                run_id=d["run_id"],
                status=runs.recovered(root, d),
                revision=d.get("revision", 0),
                grades="\n".join(grades),
                verified=bool(d.get("verified")),
                tests="Checks passed" if d.get("verified") else "Unverified",
                calls=d["usage"]["used"],
                limit=d["usage"]["limit"],
            )
        )
    return dict(
        items=items,
        checked=time.time(),
        presets=[
            dict(
                id=x["id"],
                cap=x["spec"]["cap"],
                request=digest(
                    [x["id"], x["spec"]["fingerprint"], int(time.time()) // x["period"]]
                ),
            )
            for x in runs.schedule(root, {})["items"]
            if x.get("phone") and x.get("enabled")
        ],
    )


def phone(root, p, key):
    name = ident(p["id"])
    preset = read(directory(root) / "schedules" / (name + ".json"))
    if not preset.get("phone") or not preset.get("enabled"):
        raise PermissionError("Allow this preset on the Mac.")
    interval = int(time.time()) // preset["period"]
    expected = digest([name, preset["spec"]["fingerprint"], interval])
    if key != expected:
        raise ValueError("Refresh the approved preset before launching.")
    return runner.start(root, dict(preset["spec"], key=expected))


def handle(root, action, p):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a project.")
    if not isinstance(p, dict):
        raise ValueError("Use an object for task options.")
    if action not in REQUIRED:
        raise ValueError("Unknown action.")
    for flag in ("confirm", "fetch", "strict", "phone", "public", "measure", "on_mac"):
        if flag in p and type(p[flag]) is not bool:
            raise ValueError("Use a boolean for " + flag + ".")
    for field in REQUIRED[action]:
        if not p.get(field):
            raise ValueError("Supply " + field + ".")
    if action == "capabilities":
        return capabilities()
    if action == "versions":
        return updates.versions()
    if action == "update":
        return updates.stage(p)
    if action == "agents":
        return agents(root, p)
    if action == "models":
        require_execution(root)
        if p.get("writer"):
            return local_writer.qualify(p["writer"])
        if p.get("reviewer"):
            return local_reviewer.qualify(p["reviewer"])
        return local_writer.recommend()
    if action == "preview":
        return runs.prepare(root, p)[1]
    if action == "start":
        return runner.start(root, p)
    if action == "status":
        return runner.status(root, p)
    if action == "stop":
        return wf.request_workflow_stop(root, p["run"])
    if action == "terminal":
        from .terminal import terminal

        return terminal(root, p)
    if action == "host":
        return devices.host(dict(p, project=p.get("scope", p.get("project", ""))))
    if action == "alerts":
        data = mobile(root)
        cursors = p.get("revisions", {})
        data["items"] = [d for d in data["items"] if d["revision"] > cursors.get(d["run_id"], -1)]
        return data
    if action == "watch":
        return mobile(root)
    if action == "handoff":
        from contextlib import closing

        from superqode.desktop_service.conversations import send_preview
        from superqode.quorum.engine import default_quorum_state_root

        db = default_quorum_state_root().parent / "desktop.sqlite"
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row

            class View:
                def _all(self, sql, values):
                    return [dict(r) for r in conn.execute(sql, values)]

            row = conn.execute("SELECT id FROM projects WHERE path=?", (str(root),)).fetchone()
            if not row:
                raise ValueError("Open this folder in SuperQode first.")
            return send_preview(View(), dict(id=p["id"], project=row["id"]), root)
    if action == "html":
        from .store import git, safe

        file = safe(root, p["file"])
        if not file or file.suffix.lower() not in {".html", ".htm"}:
            raise ValueError("Choose a project HTML file.")
        git(root, "ls-files", "--error-unmatch", "--", p["file"])
        from .preview import sanitize

        return dict(html=sanitize(file.read_text()))
    if action == "check":
        from .preview import check

        return check(root, p)
    fn = {
        "search": projects.inbox,
        "inbox": projects.inbox,
        "issue": projects.issue,
        "import": projects.transcript,
        "repair": projects.repair,
        "trees": projects.worktrees,
        "proof": runs.proof,
        "compare": runs.compare,
        "schedule": runs.schedule,
        "events": runs.events,
        "secret": devices.secret,
    }[action]
    return fn(root, p)


def request(root, action, params=None):
    try:
        return dict(
            schema=SCHEMA, ok=True, result=handle(root, action, {} if params is None else params)
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        PermissionError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        sqlite3.Error,
        OverflowError,
    ) as exc:
        code = (
            "denied"
            if isinstance(exc, PermissionError)
            else "unavailable"
            if isinstance(exc, (OSError, RuntimeError, subprocess.SubprocessError))
            else "invalid"
        )
        message = (
            str(exc)
            if isinstance(exc, (ValueError, PermissionError))
            else "Check the local service, selected project and installed tools."
        )
        return dict(schema=SCHEMA, ok=False, error=dict(code=code, message=message))


class Client:
    def __init__(self, root):
        self.root = Path(root)

    def call(self, action, **p):
        return handle(self.root, action, p)

    def preview(self, **params):
        return self.call("preview", **params)

    def start(self, **approved):
        return self.call("start", **approved)

    def pause(self, run):
        return self.call("stop", run=run)

    def follow(self, run, cursor=0, timeout=300):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.call("status", run=run)
            if status["status"] == "starting":
                time.sleep(0.5)
                continue
            if "revision" not in status:
                raise ValueError(status.get("reason") or "Check interrupted start.")
            page = self.call("events", run=run, cursor=cursor)
            yield page
            cursor = page["cursor"]
            if page["status"] != "running" or status["status"] in ("interrupted", "reconcile"):
                return
            time.sleep(0.5)
        raise TimeoutError("Follow timed out. Reconnect with the last cursor.")
