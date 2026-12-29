"""Persistent guest threads against the real service and an isolated control socket."""

import base64
import json
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from saos_control import control  # noqa: F401
from test_desktop_service import wait_job
from test_quorum_workflow import _init_repo
from superqode.desktop_service.service import DesktopService
from superqode.desktop_service.thread_spaces import retry_cleanup


class Guest:
    def __init__(self, server, path):
        self.control = server
        self.checkout = _init_repo(path / "repo")
        self.state = path / "state"
        self.original = server.execute
        self.ids = {}
        self.sessions = {}
        self.turns = []
        self.write = None
        self.bad_session = False
        self.service = DesktopService(self.state)
        self.project = self.service.open_project(str(self.checkout))["id"]

    def restart(self):
        self.service.close()
        self.service = DesktopService(self.state)

    def exec(self, params):
        argv = params["argv"]
        if argv == ["saos", "space", "list"]:
            spaces = [
                {"name": path.name}
                for path in (self.control.root / params["machine"]).glob("thread-*")
                if path.is_dir()
            ]
            return json.dumps(spaces).encode(), b"", 0
        if argv[:3] == ["saos", "space", "status"]:
            space = argv[-1]
            sid = self.ids.setdefault(space, uuid4().hex)
            info = dict(
                id=sid,
                name=space,
                path="/work/" + space,
                available=True,
                overlay=False,
                mounted=False,
            )
            return json.dumps(info).encode(), b"", 0
        if argv[:3] == ["python3", "-I", "-c"]:
            # Use the simulator's private root instead of /work.
            tree = self.control.root / "dev" / params["space"]
            result = subprocess.run(
                [sys.executable, "-I", "-c", argv[3].replace('Path("/work")', "Path.cwd().parent")],
                input=base64.b64decode(params.get("stdin_b64", "")),
                cwd=tree,
                capture_output=True,
                timeout=10,
            )
            return result.stdout, result.stderr, result.returncode
        if argv[:3] != ["saos", "agent", "run"]:
            return self.original(params)
        space = params["space"]
        self.turns.append((space, argv))
        sid = self.sessions.setdefault(space, str(uuid4()))
        if self.write:
            self.write(self.control.root / "dev" / space)
        if argv[3] != "codex":
            return b"Done", b"", 0
        events = [
            {"type": "thread.started", "thread_id": str(uuid4()) if self.bad_session else sid},
            {
                "type": "item.completed",
                "item": {"type": "command_execution", "text": "never display"},
            },
            {"type": "item.completed", "item": {"type": "agent_message", "text": "OK"}},
            {"type": "turn.completed"},
        ]
        return b"\n".join(json.dumps(e).encode() for e in events), b"", 0

    def turn(self, previous=None, agent="codex", expected="completed", machine="dev"):
        params = dict(
            project=self.project,
            harness="superagentos:" + agent,
            provider="agent",
            model=agent,
            interaction_mode="code",
            execution_target="superagentos",
            prompt="next",
            superagentos={"machine": machine, "network_mode": "offline"},
        )
        if previous:
            params["parent_id"] = previous["id"]
        job = self.service.dispatch("tasks.start", params)
        final = wait_job(self.service, job["id"], timeout=25)
        assert final["status"] == expected, final
        return final

    def apply(self, job):
        review = dict(
            project=self.project,
            job_id=job["id"],
            patch_sha256=job["result"]["superagentos"]["patch_sha256"],
        )
        return self.service.dispatch("threads.superagentos.apply", review)

    def delete_request(self, job):
        args = dict(project=self.project, id=job["id"])
        info = self.service.dispatch("threads.superagentos.deletion", args)
        return dict(**args, workspace_action="delete", confirmation=info["confirmation"])

    def wait_cleanup(self):
        end = time.monotonic() + 5
        while self.service._space_cleanup_running and time.monotonic() < end:
            time.sleep(0.02)
        assert not self.service._space_cleanup_running


@pytest.fixture
def guest(control, tmp_path, monkeypatch):
    instance = Guest(control, tmp_path)
    monkeypatch.setattr(control, "execute", instance.exec)
    original = control.operation

    def operation(op, p):
        if op == "pull_diff":
            subprocess.run(
                ["git", "add", "-A"], check=True, cwd=control.root / p["machine"] / p["space"]
            )
        return original(op, p)

    monkeypatch.setattr(control, "operation", operation)
    try:
        yield instance
    finally:
        instance.service.close()


def test_restart_unapplied_sync_apply_and_later_delta(guest):
    guest.write = lambda path: (path / "app.py").write_text("pending\n")
    first = guest.turn()
    space = first["result"]["superagentos"]["space"]
    tree = guest.control.root / "dev" / space
    guest.restart()
    guest.write = None
    (guest.checkout / "notes.md").write_text("from Mac\n")
    second = guest.turn(first)
    assert (tree / "notes.md").read_text() == "from Mac\n"
    assert (tree / "app.py").read_text() == "pending\n"
    assert second["result"]["superagentos"]["files_changed"] == ["app.py"]
    assert first["result"]["session_id"] in guest.turns[-1][1]
    assert "--last" not in guest.turns[-1][1]
    assert len(guest.control.archives) == 1
    with pytest.raises(ValueError, match="advanced"):
        guest.apply(first)
    assert guest.apply(second)["applied"]
    assert (guest.checkout / "app.py").read_text() == "pending\n"
    guest.write = lambda path: (path / "app.py").write_text("after\n")
    third = guest.turn(second)
    assert guest.apply(third)["applied"]
    assert (guest.checkout / "app.py").read_text() == "after\n"
    guest.write = None
    fourth = guest.turn(third)
    assert not fourth["result"]["superagentos"]["has_changes"]


@pytest.mark.parametrize("legacy", [False, True])
def test_mac_edit_after_apply_survives_restart(guest, legacy):
    def edit(tree):
        path = tree / "app.py"
        path.write_text("from VM\n")
        if legacy:
            path.chmod(0o755)

    guest.write = edit
    first = guest.turn()
    assert not first["result"]["superagentos"]["applied"]
    assert guest.apply(first)["applied"]
    saved = json.loads(guest.service._all("SELECT common FROM thread_spaces")[0]["common"])
    assert saved["app.py"]["executable"] is legacy
    assert "exec" not in saved["app.py"]
    if legacy:
        saved["app.py"]["exec"] = 0o111
        del saved["app.py"]["executable"]
        guest.service._write("UPDATE thread_spaces SET common=?", (json.dumps(saved),))
    guest.restart()
    reopened = guest.service.dispatch("jobs.get", {"id": first["id"]})
    assert reopened["result"]["superagentos"]["applied"]
    guest.write = None
    (guest.checkout / "app.py").write_text("from Mac\n")
    second = guest.turn(first)
    assert second["result"]["session_id"] == first["result"]["session_id"]
    assert not second["result"]["superagentos"]["has_changes"]
    file = guest.control.root / "dev" / guest.turns[0][0] / "app.py"
    assert file.read_text() == "from Mac\n"
    assert bool(file.stat().st_mode & 0o111) is legacy


@pytest.mark.parametrize("mode", ["absent", "unreachable", "created"])
def test_interrupted_upload_only_forgets_confirmed_absence(guest, monkeypatch, mode):
    original = guest.control.operation

    def interrupted(op, params):
        if op != "push_bundle":
            return original(op, params)
        if mode == "created":
            original(op, params)
        raise RuntimeError("Upload interrupted")

    def unreachable(params):
        if params["argv"] == ["saos", "space", "list"]:
            return b"[]", b"unavailable", 1
        return guest.exec(params)

    with monkeypatch.context() as m:
        m.setattr(guest.control, "operation", interrupted)
        if mode == "unreachable":
            m.setattr(guest.control, "execute", unreachable)
        first = guest.turn(expected="failed")
    rows = guest.service._all("SELECT space FROM thread_spaces")
    bases = guest.state / "thread-bases"
    assert bool(rows) == bool(list(bases.iterdir())) == (mode != "absent")
    guest.restart()
    if mode == "created":
        guest.turn(first, expected="failed")
        assert (guest.control.root / "dev" / rows[0]["space"]).is_dir()
        assert not guest.turns and not guest.control.deleted_spaces
        return
    second = guest.turn(first)
    assert first["conversation_id"] == second["conversation_id"]
    assert len(list(bases.iterdir())) == 1
    assert len(guest.turns) == 1


@pytest.mark.parametrize("mode", ["banner", "error", "invalid_id"])
def test_codex_stdout_diagnostics(guest, monkeypatch, mode):
    def cli(params):
        if params["argv"][:3] != ["saos", "agent", "run"]:
            return guest.exec(params)
        banner = b'plain banner\nnull\n{"type":"item.completed","item":42}\n'
        if mode == "error":
            return banner + b'{"type":"thread.started"}', b"Please sign in again", 1
        if mode == "invalid_id":
            return (
                banner + b'{"type":"thread.started","thread_id":"oops"}\n{"type":"turn.completed"}',
                b"",
                0,
            )
        out, err, code = guest.exec(params)
        return banner + out, err, code

    monkeypatch.setattr(guest.control, "execute", cli)
    job = guest.turn(expected="completed" if mode == "banner" else "failed")
    events = str(guest.service._all("SELECT payload FROM events WHERE job=?", (job["id"],)))
    assert "plain banner" not in events and "never display" not in events
    assert {"banner": "OK", "error": "Please sign in again", "invalid_id": "did not confirm"}[
        mode
    ] in events


def test_overlap_blocks_before_cli_and_preserves_both_files(guest):
    guest.write = lambda path: (path / "app.py").write_text("VM\n")
    first = guest.turn()
    (guest.checkout / "app.py").write_text("Mac\n")
    guest.turn(first, expected="failed")
    assert len(guest.turns) == 1
    assert (guest.checkout / "app.py").read_text() == "Mac\n"
    assert (guest.control.root / "dev" / guest.turns[0][0] / "app.py").read_text() == "VM\n"


def test_session_and_machine_isolation_across_threads(guest):
    first = guest.turn()
    other = guest.turn()
    assert len(guest.sessions) == 2
    with pytest.raises(ValueError, match="switch VMs"):
        guest.turn(first, machine="other")
    second = guest.turn(first, agent="grok")
    third = guest.turn(second)
    assert third["result"]["session_id"] == first["result"]["session_id"]
    assert third["result"]["session_id"] != other["result"]["session_id"]
    assert guest.turns[-1][0] == guest.turns[0][0]
    assert guest.turns[-1][1][-4:-1] == ["resume", first["result"]["session_id"], "--"]
    guest.bad_session = True
    guest.turn(third, expected="failed")
    assert (
        guest.service._all(
            "SELECT session FROM thread_spaces WHERE conversation=?", (first["id"],)
        )[0]["session"]
        == first["result"]["session_id"]
    )


def test_cleanup_offline_survives_restart_and_deletes_only_owned_space(guest):
    first = guest.turn()
    other = guest.turn()
    space = guest.turns[0][0]
    guest.control.machine["power"] = "stopped"
    guest.service.dispatch("threads.delete", guest.delete_request(first))
    guest.wait_cleanup()
    assert not guest.control.deleted_spaces
    assert guest.service._all("SELECT 1 FROM thread_spaces WHERE cleanup='delete'")
    guest.control.machine["power"] = "running"
    guest.restart()
    guest.wait_cleanup()
    assert guest.control.deleted_spaces == [space]
    assert (guest.control.root / "dev" / other["result"]["superagentos"]["space"]).is_dir()
    assert not guest.service._all("SELECT 1 FROM thread_spaces WHERE cleanup='delete'")


@pytest.mark.parametrize("change", ["identity", "late_edit", "ignored", "keep"])
def test_cleanup_protects_new_content_or_detached_spaces(guest, change):
    guest.write = lambda path: (path / "app.py").write_text("unsaved\n")
    job = guest.turn()
    args = guest.delete_request(job)
    with pytest.raises(ValueError, match="unapplied"):
        guest.service.dispatch("threads.delete", args)
    space = guest.turns[0][0]
    if change == "identity":
        guest.ids[space] = uuid4().hex
    if change == "late_edit":
        (guest.control.root / "dev" / space / "app.py").write_text("late!\n")
    if change == "ignored":
        tree = guest.control.root / "dev" / space
        (tree / ".git/info/exclude").write_text("manual.txt\n")
        (tree / "manual.txt").write_text("preserve me\n")
    if change == "keep":
        args["workspace_action"] = "keep"
    guest.service.dispatch("threads.delete", {**args, "discard_changes": True})
    guest.wait_cleanup()
    retry_cleanup(guest.service)
    guest.wait_cleanup()
    assert not guest.control.deleted_spaces
    assert (guest.control.root / "dev" / space).is_dir()
    pending = guest.service.dispatch("threads.list", {"project": guest.project}).get(
        "pending_spaces", []
    )
    assert bool(pending) == (change != "keep")
    if pending:
        assert pending[0]["id"] == space
        assert pending[0]["issue"]


def test_mac_only_edit_delete_and_revert_follow_up(guest):
    first = guest.turn()
    path = guest.checkout / "app.py"
    original = path.read_bytes()
    tree = guest.control.root / "dev" / guest.turns[0][0]
    path.write_text("Mac change\n")
    second = guest.turn(first)
    assert (tree / "app.py").read_bytes() == path.read_bytes()
    assert not second["result"]["superagentos"]["has_changes"]
    path.unlink()
    third = guest.turn(second)
    assert not (tree / "app.py").exists()
    assert not third["result"]["superagentos"]["has_changes"]
    path.write_bytes(original)
    fourth = guest.turn(third)
    assert (tree / "app.py").read_bytes() == original
    assert not fourth["result"]["superagentos"]["has_changes"]


def test_guest_can_revert_an_already_applied_change(guest):
    initial = (guest.checkout / "app.py").read_bytes()
    guest.write = lambda tree: (tree / "app.py").write_bytes(b"edit\n")
    first = guest.turn()
    guest.apply(first)
    guest.write = lambda tree: (tree / "app.py").write_bytes(initial)
    second = guest.turn(first)
    assert second["result"]["superagentos"]["has_changes"]
    guest.apply(second)
    assert (guest.checkout / "app.py").read_bytes() == initial


def test_stale_delete_confirmation_and_archive(guest):
    first = guest.turn()
    pending = guest.delete_request(first)
    guest.service.dispatch(
        "threads.update", dict(project=guest.project, id=first["id"], archived=True)
    )
    assert not guest.control.deleted_spaces
    guest.service.dispatch(
        "threads.update", dict(project=guest.project, id=first["id"], archived=False)
    )
    second = guest.turn(first)
    with pytest.raises(ValueError, match="Review"):
        guest.service.dispatch("threads.delete", pending)
    assert not guest.control.deleted_spaces
    guest.service.dispatch("threads.delete", guest.delete_request(second))
    guest.wait_cleanup()
    assert guest.control.deleted_spaces == [guest.turns[0][0]]
    assert not list((guest.state / "thread-bases").iterdir())
