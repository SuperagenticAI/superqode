"""Durable bindings for normal coding threads. The VM and its CLI home are shared."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from superqode.sandbox.superagentos import SuperagentOSBackend, SuperagentOSError


class RetainWorkspace(ValueError):
    """A changed workspace needs manual inspection even if it later appears clean."""


def ensure_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS thread_spaces(
        project TEXT NOT NULL, conversation TEXT NOT NULL, machine TEXT NOT NULL,
        name TEXT NOT NULL, space TEXT UNIQUE NOT NULL, identity TEXT DEFAULT '',
        session TEXT DEFAULT '', head TEXT NOT NULL, original TEXT NOT NULL,
        common TEXT NOT NULL, dirty INTEGER DEFAULT 1, fingerprint TEXT DEFAULT '',
        cleanup TEXT DEFAULT '', issue TEXT DEFAULT '',
        PRIMARY KEY(project, conversation))""")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS guest_codex_sessions "
        "ON thread_spaces(machine,session) WHERE session != ''"
    )


def _bundle_path(root, space):
    if not re.fullmatch(r"thread-[a-f0-9]{32}", space):
        raise ValueError("Invalid thread workspace name.")
    folder = Path(root) / "thread-bases"
    if folder.is_symlink():
        raise ValueError("Invalid thread storage.")
    folder.mkdir(exist_ok=True, mode=0o700)
    return folder / (space + ".tar.gz")


def verify_space(backend, machine, space, identity=""):
    reply = backend.exec(machine, ["saos", "space", "status", space], timeout_sec=10)
    if reply["exit_code"] or reply.get("timed_out"):
        raise ValueError(f"Cannot verify /work/{space}. Check the VM or start a new thread.")
    status = json.loads(reply["stdout"])
    sid = status.get("id")
    if (
        not isinstance(sid, str)
        or not re.fullmatch(r"[a-f0-9]{32}", sid)
        or (identity and identity != sid)
        or status.get("path") != "/work/" + space
        or status.get("name") != space
        or status.get("available") is not True
        or status.get("overlay") is not False
        or status.get("mounted") is not False
    ):
        raise RetainWorkspace(f"Agent Space identity changed for /work/{space}. Left untouched.")
    return status


def digest(data):
    return hashlib.sha256(data).hexdigest()


def common_stamp(target):
    """Patch manifests carry an exec bitmask. Sync compares a boolean."""
    return {
        "sha256": target["sha256"],
        "executable": bool(target.get("exec", target.get("executable", False))),
    }


def _discard_uncreated(db, root, backend, machine, space):
    """An interrupted push might have reached the VM. Only forget confirmed absence."""
    try:
        reply = backend.exec(machine, ["saos", "space", "list"], timeout_sec=10)
        if reply.get("exit_code") != 0 or reply.get("timed_out"):
            return False
        spaces = json.loads(reply.get("stdout", ""))
    except (OSError, SuperagentOSError, TypeError, ValueError):
        return False
    if not isinstance(spaces, list) or any(
        not isinstance(entry, dict)
        or not isinstance(entry.get("name"), str)
        or not entry["name"]
        or entry["name"] == space
        for entry in spaces
    ):
        return False
    path = _bundle_path(root, space)
    removed = db.execute(
        "DELETE FROM thread_spaces WHERE machine=? AND space=? AND identity='' AND cleanup=''",
        (machine, space),
    )
    if removed.rowcount != 1:
        return False
    path.unlink(missing_ok=True)
    return True


# A Git diff cannot see ignored files or a replaced directory with identical
# contents. Record metadata only. Reading the index can itself change .git.
_INVENTORY = r"""
import hashlib, os

def failed(error):
    raise error

h = hashlib.sha256()
for folder, dirs, files in os.walk(".", onerror=failed, followlinks=False):
    if folder == ".":
        dirs[:] = [d for d in dirs if d != ".git"]
    dirs.sort()
    for name in ["", *sorted(files), *dirs]:
        path = os.path.join(folder, name)
        s = os.lstat(path)
        h.update(os.fsencode(path) + b"\0")
        h.update(str((s.st_ino,s.st_mode,s.st_size,s.st_mtime_ns,s.st_ctime_ns)).encode()+b"\0")
print(h.hexdigest())
"""


def cleanup_fingerprint(backend, machine, space, patch):
    result = backend.exec(machine, ["python3", "-I", "-c", _INVENTORY], space=space, timeout_sec=10)
    value = result["stdout"].strip()
    if result["exit_code"] or result.get("timed_out") or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Unable to verify VM files for cleanup.")
    return digest(value.encode() + patch.encode())


class ThreadSpace:
    """Workers use a separate autocommit connection. Never hold a DB lock across a VM call."""

    def __init__(self, db, request, name, bundle, manifest, backend):
        self.db = db
        root = Path(request["state_root"])
        project = request["_space_project"]
        conversation = (request.get("_continuity") or {}).get("conversation_id") or request[
            "job_id"
        ]
        machine = request["superagentos"]["machine"]
        row = db.execute(
            "SELECT * FROM thread_spaces WHERE project=? AND conversation=?",
            (project, conversation),
        ).fetchone()
        self.machine = machine
        self.session = ""
        if row:
            if machine != row["machine"] or row["cleanup"]:
                raise ValueError(
                    "This thread belongs to another VM. Start a new thread to switch machines."
                )
            if not row["identity"]:
                if not _discard_uncreated(db, root, backend, machine, row["space"]):
                    raise ValueError(
                        f"Workspace setup was interrupted. Cannot confirm /work/{row['space']} "
                        "is absent. Check the VM before retrying or start a new thread."
                    )
                row = None
        self.fresh = row is None
        if row:
            self.space = row["space"]
            self.identity = row["identity"]
            self.verify(backend)
            self.session = row["session"]
            self.original = _bundle_path(root, self.space).read_bytes()
            if digest(self.original) != row["original"]:
                raise ValueError(
                    "The original thread snapshot changed. No files were synchronized."
                )
            saved = json.loads(row["common"])
            self.common = {path: common_stamp(target) for path, target in saved.items()}
            repair = {"common": json.dumps(self.common)} if self.common != saved else {}
            self.update(head=request["job_id"], dirty=1, name=name, **repair)
        else:
            self.space = "thread-" + uuid.uuid4().hex
            self.original = bundle
            self.common = manifest
            path = _bundle_path(root, self.space)
            output = path.open("xb")
            try:
                with output:
                    output.write(bundle)
                db.execute(
                    """INSERT INTO thread_spaces(project,conversation,machine,name,space,head,original,common)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        project,
                        conversation,
                        machine,
                        name,
                        self.space,
                        request["job_id"],
                        digest(bundle),
                        json.dumps(manifest),
                    ),
                )
            except Exception:
                path.unlink(missing_ok=True)
                raise
            try:
                backend.push_bundle(machine, self.space, bundle, digest(bundle))
                self.identity = verify_space(backend, machine, self.space)["id"]
            except Exception:
                _discard_uncreated(db, root, backend, machine, self.space)
                raise
            self.update(identity=self.identity)

    def verify(self, backend):
        return verify_space(backend, self.machine, self.space, self.identity)

    def update(self, **values):
        assignments = ",".join(key + "=?" for key in values)
        if (
            self.db.execute(
                f"UPDATE thread_spaces SET {assignments} WHERE space=? AND cleanup=''",
                (*values.values(), self.space),
            ).rowcount
            != 1
        ):
            raise ValueError("Thread workspace is no longer attached.")

    def bind_codex(self, session: uuid.UUID):
        value = str(session)
        if self.session and value != self.session:
            raise ValueError(
                "Codex returned a different session. Stopped to protect thread history."
            )
        if not self.session:
            self.update(session=value)
            self.session = value


@contextmanager
def open_space(request, name, bundle, manifest, backend):
    with closing(
        sqlite3.connect(Path(request["state_root"]) / "desktop.sqlite", isolation_level=None)
    ) as db:
        db.row_factory = sqlite3.Row
        yield ThreadSpace(db, request, name, bundle, manifest, backend)


def binding(service, project, job):
    from .threads import index_runs

    with service.lock:
        index_runs(service, project)
        rows = service._all(
            """SELECT s.project,s.conversation,s.machine,s.name,s.space,s.identity,s.dirty,s.head,
               s.fingerprint,s.cleanup FROM thread_spaces s JOIN thread_runs t
               ON t.project=s.project AND t.conversation=s.conversation
               WHERE t.project=? AND t.job=? AND s.cleanup=''""",
            (project, job),
        )
        return rows[0] if rows else None


def deletion_info(service, params):
    project, job = params["project"], params["id"]
    service.project(project)
    row = binding(service, project, job)
    if not row:
        return {}
    return {
        "machine_name": row["name"],
        "space": row["space"],
        "has_changes": bool(row["dirty"]),
        "can_remove": bool(row["identity"] and row["fingerprint"]),
        "confirmation": digest(json.dumps(row, sort_keys=True).encode()),
    }


def queue_deletion(service, project, conversation, params):
    """Runs in the same transaction that removes the local job records."""
    info = deletion_info(service, params)
    if not info:
        return
    action = params.get("workspace_action")
    if action not in ("keep", "delete") or params.get("confirmation") != info["confirmation"]:
        raise ValueError("Review the VM workspace before deleting this thread.")
    if action == "delete":
        if not info["can_remove"]:
            raise ValueError("Cannot verify this workspace. Keep it on the VM.")
        if info["has_changes"] and params.get("discard_changes") is not True:
            raise ValueError("Confirm discarding unapplied VM changes.")
    service.db.execute(
        """UPDATE thread_spaces SET cleanup=?,common='{}',session='' WHERE project=? AND conversation=?""",
        (action, project, conversation),
    )


def _remove_space(row):
    machine, space = row["machine"], row["space"]
    backend = SuperagentOSBackend(timeout=10)
    if backend.status(machine).get("power") != "running":
        raise ValueError("Waiting for the VM to start.")
    status = verify_space(backend, machine, space, row["identity"])
    if status.get("tasks"):
        raise RetainWorkspace("The Agent Space has associated tasks. Inspect it in SuperagentOS.")
    patch = backend.pull_diff(machine, space, row["original"]).get("diff")
    if (
        not isinstance(patch, str)
        or cleanup_fingerprint(backend, machine, space, patch) != row["fingerprint"]
    ):
        raise RetainWorkspace("VM files changed since the last review. Workspace retained.")
    verify_space(backend, machine, space, row["identity"])
    # Run outside the target tree. Never fall back to recursive shell removal.
    reply = backend.exec(machine, ["saos", "space", "delete", space, "--confirm"], timeout_sec=15)
    if (
        reply["exit_code"]
        or reply.get("timed_out")
        or json.loads(reply["stdout"]).get("deleted") != "/work/" + space
    ):
        raise ValueError("SuperagentOS could not confirm workspace removal.")


def _drain(service):
    try:
        for row in service._all("SELECT * FROM thread_spaces WHERE cleanup IN ('delete','keep')"):
            if service._closing:
                break
            try:
                _bundle_path(service.root, row["space"]).unlink(missing_ok=True)
                if row["cleanup"] == "delete":
                    _remove_space(row)
            except Exception as exc:
                service._write(
                    "UPDATE thread_spaces SET issue=?, cleanup=? WHERE space=?",
                    (
                        str(exc)[:300],
                        "retained" if isinstance(exc, RetainWorkspace) else row["cleanup"],
                        row["space"],
                    ),
                )
            else:
                service._write(
                    "DELETE FROM thread_spaces WHERE space=? AND cleanup!=''", (row["space"],)
                )
    finally:
        with service.lock:
            service._space_cleanup_running = False
            if not service._closing and _pending(service):
                timer = threading.Timer(30, retry_cleanup, (service,))
                timer.daemon = True
                service._cleanup_timer = timer
                timer.start()


def _pending(service):
    return service._all("SELECT 1 FROM thread_spaces WHERE cleanup IN ('delete','keep') LIMIT 1")


def retry_cleanup(service):
    with service.lock:
        if service._closing or getattr(service, "_space_cleanup_running", False):
            return
        if timer := getattr(service, "_cleanup_timer", None):
            timer.cancel()
        if _pending(service):
            service._space_cleanup_running = True
            service._background(_drain, service)
