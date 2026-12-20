"""Recursive agents stay off the Local AI list and never start a worker."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest
from test_desktop_service import desktop  # noqa: F401

from superqode.desktop_service import recursive
from superqode.desktop_service.local_models import harnesses
from superqode.rlm.root_runtime import runtime_dir


@pytest.fixture
def isolated_rlm(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERQODE_RLM_DIR", str(tmp_path / "rlm"))
    recursive._installs.clear()
    yield
    recursive._installs.clear()


def _forbid_popen(monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise AssertionError("RLM inspection started a process")

    monkeypatch.setattr("subprocess.Popen", boom)
    monkeypatch.setattr("superqode.rlm.root_runtime.subprocess.Popen", boom)


def _plant(tmp_path: Path, root: Path, *, alive: bool, session_id="desk-1") -> Path:
    directory = runtime_dir(session_id, root)
    directory.mkdir(parents=True)
    manifest = {
        "protocol": "1.0",
        "session_id": session_id,
        "working_directory": str(root.resolve()),
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    session = tmp_path / "session.json"
    session.write_text("{}", encoding="utf-8")
    journal = session.with_suffix(".agents.jsonl")
    journal.write_text(
        json.dumps(
            {
                "type": "agent.updated",
                "agent": {
                    "id": "child-1",
                    "status": "running",
                    "parent_id": "root",
                    "prompt": "look here",
                    "usage": {"total_tokens": 12, "cost_usd": 0.25},
                },
            }
        )
        + "\n"
        + json.dumps({"type": "agent.deleted", "agent": {"id": "gone"}})
        + "\n",
        encoding="utf-8",
    )
    (directory / "state.json").write_text(
        json.dumps(
            {
                "pid": os.getpid() if alive else 0,
                "state": "running" if alive else "stopped",
                "heartbeat": time.time() if alive else 0,
                "session_path": str(session),
                "generation": "g1",
            }
        ),
        encoding="utf-8",
    )
    return directory


def test_local_ai_does_not_list_monty_or_docker_templates(desktop):
    service, project, _ = desktop
    ids = {row["id"] for row in harnesses(service, project["id"])}
    assert "rlm" in ids
    assert "rlm-monty" not in ids
    assert "rlm-docker" not in ids
    assert "rlm-hybrid" not in ids


def test_inspect_reads_the_journal_without_starting_a_worker(
    desktop, tmp_path, monkeypatch, isolated_rlm
):
    service, project, root = desktop
    _forbid_popen(monkeypatch)
    _plant(tmp_path, root, alive=False)
    result = service.dispatch("rlm.inspect", {"project": project["id"], "harness": "rlm"})
    assert result["worker_running"] is False
    assert result["worker"] == "stopped"
    assert result["sandbox"] == "host"
    assert result["read_only"] is False
    assert result["a2a"] is False
    assert (result["max_depth"], result["max_children"], result["max_parallel"]) == (
        3,
        8,
        4,
    )
    assert [row["id"] for row in result["children"]] == ["child-1"]
    assert result["usage"]["total_tokens"] == 12
    assert result["usage"]["children"] == 1


def test_command_refuses_a_stopped_worker(desktop, tmp_path, monkeypatch, isolated_rlm):
    service, project, root = desktop
    _forbid_popen(monkeypatch)
    _plant(tmp_path, root, alive=False)
    with pytest.raises(ValueError, match="not running"):
        service.dispatch(
            "rlm.command",
            {
                "project": project["id"],
                "harness": "rlm",
                "command": "goal",
                "argument": "ship",
            },
        )


def test_command_queues_on_a_live_worker_without_starting_one(
    desktop, tmp_path, monkeypatch, isolated_rlm
):
    service, project, root = desktop
    _forbid_popen(monkeypatch)
    directory = _plant(tmp_path, root, alive=True)
    result = service.dispatch(
        "rlm.command",
        {
            "project": project["id"],
            "harness": "rlm",
            "command": "goal",
            "argument": "ship",
        },
    )
    assert result["queued"] is True
    record = json.loads((directory / "commands.jsonl").read_text(encoding="utf-8"))
    assert record["operation"] == "admin"
    assert record["payload"] == {"command": "goal", "argument": "ship"}
    assert not (directory / "controls.jsonl").exists()


def test_monty_commands_are_refused(desktop, monkeypatch, isolated_rlm):
    service, project, _ = desktop
    _forbid_popen(monkeypatch)
    with pytest.raises(ValueError, match="read-only"):
        service.dispatch(
            "rlm.command",
            {
                "project": project["id"],
                "harness": "rlm-monty",
                "command": "cancel",
                "agent": "child-1",
            },
        )


def test_empty_goal_clears_and_install_reuses_one_job(monkeypatch, isolated_rlm):
    assert recursive._argument("goal", {"argument": "  "}) == "off"
    assert recursive._argument("goal", {"argument": "ship"}) == "ship"
    started = threading.Event()
    release = threading.Event()

    def slow(_root, extra):
        assert extra == "monty"
        started.set()
        assert release.wait(5)

    monkeypatch.setattr(recursive, "_monty_importable", lambda: False)
    monkeypatch.setattr("superqode.desktop_service.app_setup.install_extra", slow)

    class Service:
        root = Path("/tmp/superqode-state")

    first = recursive.monty_install(Service())
    assert started.wait(5)
    second = recursive.monty_install(Service())
    assert second["id"] == first["id"]
    assert second["status"] == "running"
    release.set()
    status = {"status": "running"}
    for _ in range(50):
        status = recursive.monty_status({"id": first["id"]})
        if status["status"] != "running":
            break
        time.sleep(0.02)
    assert status["status"] == "completed"


def test_scoped_inspector_and_controls(desktop, tmp_path, isolated_rlm):
    service, project, root = desktop
    first = _plant(tmp_path, root, alive=True)
    second = _plant(tmp_path, root, alive=True, session_id="desk-2")
    path = first / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["metadata"] = {
        "rlm_config": {"sandbox": "docker", "allow_network": False},
        "model_tools": ["ipython", "wait"],
    }
    path.write_text(json.dumps(manifest))
    params = {"project": project["id"], "harness": "rlm", "command": "goal", "argument": "review"}
    with pytest.raises(ValueError, match="Select an RLM session"):
        service.dispatch("rlm.command", params)
    params["session_id"] = "desk-1"
    view = service.dispatch("rlm.inspect", params)
    assert view["sandbox"] == "docker" and view["tools"] == ["ipython", "wait"]
    assert view["session_id"] == "desk-1"
    service.dispatch("rlm.command", params)
    assert (first / "commands.jsonl").exists() and not (second / "commands.jsonl").exists()
    for key in ("", "missing"):
        params["session_id"] = key
        assert not service.dispatch("rlm.inspect", params)["children"]
        with pytest.raises(ValueError):
            service.dispatch("rlm.command", params)
    assert service.dispatch("rlm.inspect", {**params, "defaults_only": True})["sandbox"] == "host"


def test_desktop_rlm_catalog_and_continuation(desktop):
    from superqode.desktop_service.conversations import prepare_continuation

    service, project, root = desktop
    rows = service.dispatch("harnesses.list", {"project": project["id"]})
    native = [
        row for row in rows if row.get("runtime") == "rlm" and not row.get("rlm_compatibility")
    ]
    assert [row["id"] for row in native] == ["rlm"]
    request = {"harness": "rlm", "provider": "fake", "model": "fake", "prompt": "first"}
    result = {"session_id": "same", "rlm_continuity": True, "harness_digest": native[0]["digest"]}
    service._write(
        "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
        (
            "owned",
            project["id"],
            "task",
            "first",
            "completed",
            json.dumps(request),
            json.dumps(result),
            1,
            1,
        ),
    )
    params = {**request, "prompt": "next", "parent_id": "owned"}
    prepare_continuation(service, params, project["id"], root)
    assert params["session_id"] == "same" and "_handoff_context" not in params
    changed = {**request, "model": "other", "parent_id": "owned"}
    prepare_continuation(service, changed, project["id"], root)
    assert "session_id" not in changed


def test_family_meter_is_read_only_and_distinguishes_partial_usage(tmp_path):
    from superqode.rlm.budget import RLMBudget, BudgetPolicy
    from superqode.pipy.ai import text_response

    session = tmp_path / "session.json"
    path = session.with_suffix(".budget.sqlite3")
    assert recursive._family_usage(str(session)) == {}
    assert not path.exists()
    budget = RLMBudget(path, BudgetPolicy(max_calls=3))
    first = budget.admit("root", "root", "fake")
    message = text_response("ok")
    message.usage.total_tokens = 17
    budget.finish(first, message)
    budget.admit("child", "child", "fake")
    assert recursive._family_usage(str(session)) == {"calls": 2, "tokens": 17, "unknown_tokens": 1}


@pytest.mark.parametrize(
    "field,value", [("max_depth", -1), ("max_children", 0), ("max_parallel", 0)]
)
def test_invalid_recursion_limits_do_not_save(tmp_path, field, value):
    from superqode.desktop_service.configuration import configured_spec

    with pytest.raises(ValueError, match="integer"):
        configured_spec(tmp_path, {"mode": "rlm", "config": {field: value}})
    assert not (tmp_path / ".superqode" / "rlm.yaml").exists()
