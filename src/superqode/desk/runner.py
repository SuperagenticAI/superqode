"""Start an opt-in host-owned job without binding it to a client connection."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from superqode.desktop_service.ownership import Lease
from superqode.quorum.engine import default_quorum_state_root
from superqode.quorum.workflow import load_workflow_run

from .runs import prepare, recovered, run
from .store import digest, directory, ident, read, save, token


def start(root, p):
    key = ident(p["key"])
    rid = token(root, key)
    path = directory(root) / "jobs" / (rid + ".json")
    lease = Lease(path.with_suffix(".lock"))
    try:
        if path.exists():
            job = read(path)
            if job["signature"] != digest(p):
                raise ValueError("This request key belongs to a different task.")
            return status(root, {"run": rid})
        _, info = prepare(root, p)
        if info["blockers"] or p.get("fingerprint") != info["fingerprint"]:
            raise ValueError(
                " ".join(info["blockers"]) or "Preview the current revision before starting."
            )
        save(path, dict(signature=digest(p), status="starting", started=time.time()))
        env = dict(
            os.environ,
            PYTHONPATH=str(Path(__file__).resolve().parents[2]),
            SUPERQODE_STATE_ROOT=str(default_quorum_state_root().parent),
        )
        proc = subprocess.Popen(
            [sys.executable, "-m", "superqode.desk.runner", str(root), rid],
            env=env,
            cwd=str(Path.home()),
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        proc.stdin.write(json.dumps(p).encode())
        proc.stdin.close()
        threading.Thread(target=proc.wait, daemon=True).start()
        return dict(status="starting", run=rid)
    finally:
        lease.close()


def status(root, p):
    from superqode.quorum.privacy import public_summary, resolve_id

    rid = ident(resolve_id(root, p["run"]))
    d = load_workflow_run(root, rid)
    path = directory(root) / "jobs" / (rid + ".json")
    if d:
        return dict(
            summary=public_summary(d),
            status=recovered(root, d),
            revision=d["revision"],
            run=d["locator"],
            reason=d.get("reason", ""),
        )
    job = read(path)
    if job["status"] == "starting" and time.time() - job["started"] > 30:
        job["status"] = "reconcile"
    return dict(status=job["status"], run=rid, reason=job.get("reason", ""))


def worker(root, rid, p):
    path = directory(root) / "jobs" / (ident(rid) + ".json")
    job = read(path)
    if job["signature"] != digest(p) or job["status"] != "starting":
        raise ValueError("Stale job.")
    try:
        d = run(root, p)
        job["status"] = d["status"]
    except Exception as e:
        job.update(status="interrupted", reason=str(e)[:320])
    save(path, job)


if __name__ == "__main__":
    worker(Path(sys.argv[1]), sys.argv[2], json.load(sys.stdin))
