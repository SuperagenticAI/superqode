"""Private, separately locked OFS run state and durable effect receipts."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from .planning import canonical, digest


class Store:
    def __init__(self, directory):
        self.root = Path(directory).absolute()
        if self.root.is_symlink():
            raise ValueError("OFS state directory cannot be a symlink")
        if (
            self.root.exists()
            and not (self.root / "ofs.sqlite3").exists()
            and any(self.root.iterdir())
        ):
            raise ValueError("Choose an empty directory dedicated to OFS state")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name in ("ofs.sqlite3", "ofs.sqlite3-wal", "ofs.sqlite3-shm", "lock"):
            if (self.root / name).is_symlink():
                raise ValueError("OFS state files cannot be symlinks")
        os.chmod(self.root, 0o700)
        self.connection = sqlite3.connect(self.root / "ofs.sqlite3", timeout=5)
        os.chmod(self.root / "ofs.sqlite3", 0o600)
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, plan TEXT NOT NULL, state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS effects (run TEXT, id TEXT, status TEXT NOT NULL, result TEXT, PRIMARY KEY(run,id));
            CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, run TEXT, at REAL, kind TEXT, data TEXT);
        """)
        self.connection.commit()

    def close(self):
        self.connection.close()

    @contextmanager
    def lock(self):
        fd = os.open(self.root / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Another OFS operation owns this state directory") from exc
            yield
        finally:
            os.close(fd)

    def get(self, identity):
        if not re.fullmatch(r"ofs_[a-f0-9]{32}", identity):
            raise ValueError("Invalid OFS run identity")
        row = self.connection.execute(
            "SELECT plan,state FROM runs WHERE id=?", (identity,)
        ).fetchone()
        if row is None:
            raise ValueError("Unknown OFS run")
        plan, state = map(json.loads, row)
        payload = {key: value for key, value in plan.items() if key != "digest"}
        if digest(payload) != plan["digest"]:
            raise ValueError("Pinned OFS plan integrity check failed")
        return plan, state

    def create(self, identity, plan, state):
        with self.connection:
            self.connection.execute(
                "INSERT INTO runs VALUES (?,?,?)", (identity, canonical(plan), canonical(state))
            )
            self.event(identity, "run.created", {"plan_digest": plan["digest"]})

    def save(self, identity, state):
        with self.connection:
            self.connection.execute(
                "UPDATE runs SET state=? WHERE id=?", (canonical(state), identity)
            )

    def event(self, identity, kind, data):
        self.connection.execute(
            "INSERT INTO events(run,at,kind,data) VALUES (?,?,?,?)",
            (identity, time.time(), kind, canonical(data)),
        )

    def effect(self, identity, key):
        row = self.connection.execute(
            "SELECT status,result FROM effects WHERE run=? AND id=?", (identity, key)
        ).fetchone()
        return (row[0], json.loads(row[1]) if row[1] else None) if row else None

    def effect_started(self, identity, key, state):
        with self.connection:
            self.connection.execute(
                "INSERT INTO effects VALUES (?,?,?,NULL) ON CONFLICT(run,id) DO UPDATE SET status='running',result=NULL",
                (identity, key, "running"),
            )
            self.connection.execute(
                "UPDATE runs SET state=? WHERE id=?", (canonical(state), identity)
            )
            self.event(identity, "effect.started", {"effect": key})

    def effect_finished(self, identity, key, result):
        with self.connection:
            self.connection.execute(
                "UPDATE effects SET status='completed',result=? WHERE run=? AND id=?",
                (canonical(result), identity, key),
            )
            self.event(identity, "effect.completed", {"effect": key})

    def retry(self, identity, key, reason):
        if not reason.strip():
            raise ValueError("Retry requires a reason acknowledging possible repeated effects")
        receipt = self.effect(identity, key)
        if receipt is None or receipt[0] != "running":
            raise ValueError("Only an uncertain running effect can be retried")
        _, state = self.get(identity)
        if state.get("uncertain_effect") != key:
            raise ValueError("Retry must match the run's uncertain effect")
        with self.connection:
            self.connection.execute(
                "UPDATE effects SET status='retry' WHERE run=? AND id=?", (identity, key)
            )
            state["status"] = "ready"
            state.pop("uncertain_effect", None)
            self.connection.execute(
                "UPDATE runs SET state=? WHERE id=?", (canonical(state), identity)
            )
            self.event(identity, "effect.retry_authorized", {"effect": key, "reason": reason})
