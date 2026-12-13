"""Transactional project-local job and artifact journal."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

from .install import install_lock

ACTIVE = ("submitting", "queued", "running", "requires_action", "cancel_requested", "unknown")


class Store:
    def __init__(self, cwd):
        self.path = Path(cwd).resolve() / ".superqode/codegem/api/jobs.sqlite3"

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # WAL promotion on a brand-new DB is not covered by SQLite's busy
        # timeout on every platform. Serialize bootstrap across processes.
        with install_lock(self.path.parent / "database-init"):
            db = sqlite3.connect(self.path, timeout=20)
            if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, updated REAL, data TEXT NOT NULL)"
            )
        return db

    def list(self):
        if not self.path.exists():
            return []
        with self.connect() as db:
            jobs = [
                json.loads(row[0])
                for row in db.execute("SELECT data FROM jobs ORDER BY updated DESC")
            ]
        for job in jobs:
            if job["status"] == "submitting" and job.get("owner_pid"):
                try:
                    os.kill(job["owner_pid"], 0)
                except ProcessLookupError:
                    self.update(
                        job["job_id"],
                        status="queued" if job.get("interaction_id") else "unknown",
                        error={
                            "message": "Submitting process exited; inspect provider state before retrying"
                        },
                    )
                except PermissionError:
                    pass
        return [self.get(job["job_id"]) for job in jobs]

    def get(self, identity):
        if not self.path.exists():
            raise ValueError("Unknown API job")
        with self.connect() as db:
            row = db.execute("SELECT data FROM jobs WHERE id=?", (identity,)).fetchone()
        if not row:
            raise ValueError("Unknown API job")
        return json.loads(row[0])

    def admit(self, operation, version, binary, session, settings, args, run_id=None):
        job = dict(
            schema_version=1,
            job_id="sqga_" + uuid.uuid4().hex,
            status="submitting",
            operation=operation,
            version=version,
            binary=str(binary),
            session_id=session,
            run_id=run_id or session,
            created=time.time(),
            artifacts=[],
            interaction_id=None,
            args=args,
            owner_pid=os.getpid(),
            error=None,
        )
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            jobs = [json.loads(row[0]) for row in db.execute("SELECT data FROM jobs")]
            if sum(j["status"] in ACTIVE for j in jobs) >= settings["max_concurrent_jobs"]:
                raise ValueError(
                    "API job concurrency limit reached; inspect or cancel existing jobs"
                )
            if (
                sum(j.get("run_id", j.get("session_id")) == (run_id or session) for j in jobs)
                >= settings["max_submissions_per_run"]
            ):
                raise ValueError("API submission limit reached for this run")
            db.execute(
                "INSERT INTO jobs VALUES(?,?,?)", (job["job_id"], time.time(), json.dumps(job))
            )
        return job

    def update(self, identity, **changes):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT data FROM jobs WHERE id=?", (identity,)).fetchone()
            if not row:
                raise ValueError("Unknown API job")
            job = json.loads(row[0])
            job.update(changes)
            job["updated"] = time.time()
            db.execute(
                "UPDATE jobs SET updated=?,data=? WHERE id=?",
                (job["updated"], json.dumps(job), identity),
            )
        return job

    def since(self, timestamp, session=None):
        return [
            j
            for j in self.list()
            if j.get("updated", j["created"]) > timestamp
            and (session is None or j.get("session_id") == session)
        ]
