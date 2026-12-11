"""The macOS OFS demonstration exercises native workers without project mutations."""

import json
import time

import pytest

from test_desktop_service import desktop


def rpc(desktop, method, **params):
    service, project, _ = desktop
    return service.dispatch("ofs.demo." + method, {"project": project["id"], **params})


def settle(desktop, identity):
    for _ in range(200):
        result = rpc(desktop, "get", demo=identity)
        if not result["operation_busy"]:
            return result
        time.sleep(0.05)
    pytest.fail("OFS demo did not settle")


def test_demo_runs_native_pipeline_pauses_and_produces_patch(desktop):
    service, _, root = desktop
    before = (root / "hello.txt").read_bytes()
    jobs = service._all("SELECT id FROM jobs")
    with pytest.raises(ValueError, match="explicit"):
        rpc(desktop, "create")
    created = rpc(desktop, "create", confirmed=True)
    assert created["validation"]["valid"] and created["plan"]["execution_supported"]
    assert created["run"]["effects_used"] == 0
    assert not created["operation_busy"]
    with pytest.raises(ValueError, match="explicit"):
        rpc(desktop, "advance", demo=created["id"])
    rpc(desktop, "advance", demo=created["id"], confirmed=True)
    waiting = settle(desktop, created["id"])
    assert waiting["run"]["status"] == "waiting_human", waiting
    assert waiting["pipeline"][0]["status"] == "waiting_human"
    assert waiting["pipeline"][1]["status"] == "pending"
    with pytest.raises(ValueError, match="currently open"):
        rpc(
            desktop,
            "answer",
            demo=created["id"],
            confirmed=True,
            token="stale",
            response="approved",
        )
    rpc(
        desktop,
        "answer",
        demo=created["id"],
        confirmed=True,
        token=waiting["run"]["waiting_gate"]["token"],
        response="approved",
    )
    rpc(desktop, "advance", demo=created["id"], confirmed=True)
    result = settle(desktop, created["id"])
    assert result["run"]["status"] == "completed", result
    assert "+++ b/ofs-result.txt" in result["patch"]
    assert result["source_unchanged"]
    assert not result["release_authorized"] and not result["coding_agent_settings_changed"]
    assert (root / "hello.txt").read_bytes() == before
    assert service._all("SELECT id FROM jobs") == jobs
    assert not service.processes


def test_demo_is_project_scoped_and_can_revise(desktop, tmp_path):
    service, _, _ = desktop
    created = rpc(desktop, "create", confirmed=True)
    other = tmp_path / "other"
    other.mkdir()
    foreign = service.open_project(str(other))
    with pytest.raises(ValueError, match="belong"):
        service.dispatch("ofs.demo.get", {"project": foreign["id"], "demo": created["id"]})
    rpc(desktop, "advance", demo=created["id"], confirmed=True)
    waiting = settle(desktop, created["id"])
    rpc(
        desktop,
        "answer",
        demo=created["id"],
        token=waiting["run"]["waiting_gate"]["token"],
        response="revise",
        confirmed=True,
    )
    rpc(desktop, "advance", demo=created["id"], confirmed=True)
    revised = settle(desktop, created["id"])
    assert revised["run"]["status"] == "waiting_human"
    assert revised["pipeline"][0]["visits"] == 2
    assert revised["run"]["waiting_gate"]["token"] != waiting["run"]["waiting_gate"]["token"]
    assert revised["mode"] == "deterministic_demo"
    assert "synthetic/passthrough" in revised["yaml"]


def test_empty_demo_page_does_not_create_or_run_anything(desktop):
    service, _, root = desktop
    result = rpc(desktop, "get")
    assert result["available"] and "id" not in result
    assert not (service.root / "ofs-demos").exists()
    assert not (root / "factory.yaml").exists()
    assert not service._all("SELECT id FROM jobs")
