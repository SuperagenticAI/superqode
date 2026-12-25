"""Visibility (live progress/status) and deletion tests for desktop Quorum RPCs."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

from test_desktop_service import desktop  # noqa: F401
from test_desktop_companion import companion  # noqa: F401

from superqode.desktop_service.service import DesktopService


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@superqode.local")
    _git(path, "config", "user.name", "SuperQode Test")
    (path / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "initial")
    return path


def _ballot(verdict: str = "APPROVE") -> str:
    return json.dumps({"verdict": verdict, "blocking_issues": [], "summary": "reviewed"})


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_review_status_reports_live_progress_and_delete_removes_receipt(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        project = svc.dispatch("projects.open", {"path": str(repo)})["id"]
        started = threading.Event()
        release = threading.Event()

        def slow_invoker(member, prompt, cwd, timeout_s):
            started.set()
            release.wait(timeout=5.0)
            return _ballot("APPROVE")

        box: dict = {}

        def _run():
            box["receipt"] = svc.quorum.review(
                {
                    "project": project,
                    "reviewers": ["codex"],
                    "builder": "antigravity",
                    "attempt_id": "att_live_1",
                },
                invoker=slow_invoker,
            )

        t = threading.Thread(target=_run)
        t.start()
        try:
            assert started.wait(timeout=5.0)
            status = svc.dispatch("quorum.status", {"project": project, "attempt_id": "att_live_1"})
            assert status["running"] is True
            assert status["progress"].get("step") in {"snapshot", "round_start", "ballot"}
            assert status["progress"].get("attempt_id") == "att_live_1"
            assert status["receipt"] == {}

            # Deleting an in-flight review must fail closed.
            run_id = status["progress"].get("run_id")
            assert run_id
            with pytest.raises(ValueError, match="still running"):
                svc.dispatch("quorum.delete", {"project": project, "run_id": run_id})
        finally:
            release.set()
            t.join(timeout=10.0)

        receipt = box["receipt"]
        assert receipt["decision"]["verdict"] == "APPROVE"
        done = svc.dispatch("quorum.status", {"project": project, "attempt_id": "att_live_1"})
        assert done["running"] is False
        assert done["receipt"]["run_id"] == receipt["run_id"]
        # Progress file is cleaned up after completion.
        assert done["progress"] == {}

        listed = svc.dispatch("quorum.list", {"project": project})["items"]
        assert any(item["run_id"] == receipt["run_id"] for item in listed)
        deleted = svc.dispatch("quorum.delete", {"project": project, "run_id": receipt["run_id"]})
        assert deleted["deleted"] is True
        assert not Path(receipt["receipt_path"]).exists()
        listed = svc.dispatch("quorum.list", {"project": project})["items"]
        assert all(item["run_id"] != receipt["run_id"] for item in listed)
        # Attempt cache is gone too: a fresh attempt with the same id can run again.
        again = svc.quorum.review(
            {
                "project": project,
                "reviewers": ["codex"],
                "builder": "antigravity",
                "attempt_id": "att_live_1",
            },
            invoker=lambda m, p, c, t: _ballot("APPROVE"),
        )
        assert again["decision"]["verdict"] == "APPROVE"
        with pytest.raises(ValueError):
            svc.dispatch("quorum.delete", {"project": project, "run_id": receipt["run_id"]})
        with pytest.raises(ValueError):
            svc.dispatch("quorum.delete", {"project": project, "run_id": "wfr-not-a-review"})
    finally:
        svc.close()


def test_workflow_status_live_progress_and_delete(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        project = svc.dispatch("projects.open", {"path": str(repo)})["id"]
        config = {
            "builder": "codex",
            "reviewers": ["antigravity"],
            "phases": ["plan"],
            "max_provider_calls": 24,
            "max_wall_seconds": 300,
            "timeout_s": 10,
        }
        started = threading.Event()
        release = threading.Event()

        def slow_invoker(member, prompt, cwd, timeout_s):
            started.set()
            release.wait(timeout=5.0)
            if "one participant in an automated" in prompt:
                return "proposal"
            if "lead/synthesizer" in prompt:
                return "plan artifact"
            return _ballot("APPROVE")

        box: dict = {}

        def _run():
            box["state"] = svc.quorum.workflow_run(
                {
                    "project": project,
                    "task": "Plan it",
                    "run_id": "wfr-live-1",
                    **config,
                },
                invoker=slow_invoker,
                writer_invoker=lambda *a: "",
            )

        t = threading.Thread(target=_run)
        t.start()
        try:
            assert started.wait(timeout=5.0)
            assert _wait_for(
                lambda: svc.dispatch(
                    "quorum.workflow.status", {"project": project, "run_id": "wfr-live-1"}
                ).get("progress")
            )
            status = svc.dispatch(
                "quorum.workflow.status", {"project": project, "run_id": "wfr-live-1"}
            )
            assert status["running"] is True
            assert status["status"] == "running"
            assert status["progress"]["step"] in {"stage_start", "agent_call"}
            assert status["progress"]["stage"] == "plan"
            with pytest.raises(ValueError, match="still running"):
                svc.dispatch("quorum.workflow.delete", {"project": project, "run_id": "wfr-live-1"})
        finally:
            release.set()
            t.join(timeout=10.0)

        state = box["state"]
        assert state["status"] == "completed"
        status = svc.dispatch(
            "quorum.workflow.status", {"project": project, "run_id": "wfr-live-1"}
        )
        assert status["running"] is False
        assert "progress" not in status  # stale progress is not surfaced after completion
        assert Path(state["state_path"]).is_file()

        deleted = svc.dispatch(
            "quorum.workflow.delete", {"project": project, "run_id": "wfr-live-1"}
        )
        assert deleted["deleted"] is True
        assert not Path(state["state_path"]).exists()
        listing = svc.dispatch("quorum.workflow.list", {"project": project})["items"]
        assert all(item["run_id"] != "wfr-live-1" for item in listing)
        with pytest.raises(ValueError):
            svc.dispatch("quorum.workflow.delete", {"project": project, "run_id": "wfr-live-1"})
        with pytest.raises(ValueError):
            svc.dispatch(
                "quorum.workflow.delete", {"project": project, "run_id": "qrm-not-a-workflow"}
            )
    finally:
        svc.close()


def test_remote_quorum_delete_requires_review_permission(companion):
    from test_desktop_companion import pair
    from superqode.quorum.engine import _repo_storage_key

    service, project, root, profile, access = companion
    repo_id = _repo_storage_key(Path(root).resolve())
    run_dir = service.quorum.state_root / repo_id / "qrm-remote-1"

    def seed():
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "receipt.json").write_text(
            json.dumps({"run_id": "qrm-remote-1"}), encoding="utf-8"
        )

    seed()
    _, device = pair(access, profile, permissions=["read", "review"])
    out = access.rpc(
        device,
        "quorum.delete",
        {"project": project["id"], "run_id": "qrm-remote-1"},
        "del-1",
    )
    assert out["deleted"] is True
    assert not run_dir.exists()

    seed()
    _, reader = pair(access, profile, permissions=["read"])
    with pytest.raises(PermissionError):
        access.rpc(
            reader,
            "quorum.delete",
            {"project": project["id"], "run_id": "qrm-remote-1"},
            "del-2",
        )
    assert run_dir.is_dir()


def test_workflow_delete_cleans_leftover_build_worktree(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        project = svc.dispatch("projects.open", {"path": str(repo)})["id"]
        # Simulate an interrupted build run that left a registered worktree behind.
        repo_id_dir = svc.quorum.state_root
        from superqode.quorum.engine import _repo_storage_key

        run_dir = repo_id_dir / _repo_storage_key(repo.resolve()) / "wfr-interrupted"
        worktree = run_dir / "worktrees" / "build"
        worktree.parent.mkdir(parents=True, exist_ok=True)
        _git(repo, "worktree", "add", "--detach", str(worktree), "HEAD")
        (run_dir / "state.json").write_text(
            json.dumps({"run_id": "wfr-interrupted", "status": "failed", "stages": []}),
            encoding="utf-8",
        )
        assert worktree.is_dir()
        from superqode.desktop_service.ownership import Lease, project_lease_path

        lease = Lease(project_lease_path(svc.root, repo))
        try:
            with pytest.raises(ValueError, match="owns this workspace"):
                svc.dispatch(
                    "quorum.workflow.delete", {"project": project, "run_id": "wfr-interrupted"}
                )
            assert worktree.is_dir()
        finally:
            lease.close()
        deleted = svc.dispatch(
            "quorum.workflow.delete", {"project": project, "run_id": "wfr-interrupted"}
        )
        assert deleted["deleted"] is True
        assert not run_dir.exists()
        listed = _git(repo, "worktree", "list", "--porcelain")
        assert str(worktree) not in listed
    finally:
        svc.close()
