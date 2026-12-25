"""Regression checks for thread isolation, queue settings and project leases."""

import json
import pytest
from test_desktop_service import desktop  # noqa: F401
from test_desktop_companion_permissions import (
    approve_root,
    FakeWorker,
    patch_worker,
    seed_completed_root,
)
from test_desktop_thread_branches import (
    commit,
    create,
    fresh_params,
    Lease,
    project_lease_path,
)
from test_desktop_threads import task


def test_explicit_ask_wins_on_next_turn(desktop, monkeypatch):
    service, project, root = desktop
    request = seed_completed_root(service, project, root)
    approve_root(service, "conversation")
    patch_worker(monkeypatch)
    service.dispatch(
        "tasks.start",
        {
            **request,
            "project": project["id"],
            "parent_id": "root-run",
            "permission_mode": "ask",
            "command_id": "explicit-ask",
        },
    )
    assert json.loads(FakeWorker.last.stdin.getvalue())["permission_mode"] == "ask"


def test_queue_preserves_run_settings(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    agent = service.dispatch("superagents.create", {"project": project["id"], "name": "Atlas"})
    settings = dict(
        superagent_id=agent["id"],
        superagent_mode="select",
        private_task=True,
        max_tokens=777,
        reasoning_effort="high",
    )
    service.dispatch(
        "queue.add",
        dict(
            project=project["id"], harness="core", prompt="Try", permission_mode="ask", **settings
        ),
    )
    saved = service.task_queues.list(project["id"])["items"][0]["request"]
    assert {key: saved.get(key) for key in settings} == settings


def test_delete_cleans_conversation_state(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    pid = project["id"]
    agent = service.dispatch("superagents.create", {"project": pid, "name": "Atlas"})
    seed_completed_root(service, project, root)
    approve_root(service, "conversation")
    service.superagents.record_turn_binding(
        job_id="root-run",
        project_id=pid,
        conversation_id="root-run",
        prepared={"agent": agent, "explain": {"generation": 1, "items": []}},
    )
    service.dispatch("threads.delete", {"project": pid, "id": "root-run"})
    tables = {
        "conversation_approvals": "conversation",
        "superagent_sessions": "conversation_id",
        "superagent_turn_memory": "job_id",
        "jobs": "id",
    }
    remaining = [
        name
        for name, col in tables.items()
        if service._all(f"SELECT 1 FROM {name} WHERE {col}=?", ("root-run",))
    ]
    assert remaining == []


def test_list_from_child_includes_sibling(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    params = fresh_params(project)
    first = create(service, params, service.dispatch("threads.fork.preview", params))
    params["branch"] += "-2"
    second = create(service, params, service.dispatch("threads.fork.preview", params))
    rows = service.dispatch("threads.fork.list", {"project": first["project"]})
    assert second["project"] in {row["project"] for row in rows}


def test_preview_reports_active_writer(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    lease = Lease(project_lease_path(service.root, root))
    try:
        params = fresh_params(project)
        plan = service.dispatch("threads.fork.preview", params)
        with pytest.raises(ValueError, match="owns this workspace"):
            create(service, params, plan)
        assert plan.get("blocked_reason")
    finally:
        lease.close()


def test_summary_identifies_binding_beyond_recent_fifty(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    pid = project["id"]
    agent = service.dispatch("superagents.create", {"project": pid, "name": "Atlas"})
    for i in range(51):
        identity = f"turn{i}"
        task(service, pid, identity, harness="core")
        service.superagents.record_turn_binding(
            job_id=identity, project_id=pid, conversation_id=identity, prepared={"agent": agent}
        )
    assert (
        service.superagents.resolve_agent_for_task(pid, {"parent_id": "turn0"})["id"] == agent["id"]
    )
    assert service.job_summaries("turn0")[0].get("superagent_id") == agent["id"]


def test_turn_preview_role_is_explicit_private_and_current(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    agent = service.dispatch(
        "superagents.create", {"project": project["id"], "name": "Atlas", "role": "Review payments"}
    )
    params = dict(project=project["id"], superagent_id=agent["id"], prompt="Review")
    assert not service.dispatch("superagents.turn_preview", params)["brief"]
    params["include_role"] = agent["role"]
    preview = service.dispatch("superagents.turn_preview", params)
    assert "Review payments" in preview["brief"] and "worker_env" not in preview
    assert (
        preview["brief"]
        == service.superagents.prepare_turn_context(project["id"], params)["envelope"]["brief"]
    )
    assert not service.dispatch("superagents.turn_preview", dict(params, private_task=True))[
        "brief"
    ]
    with pytest.raises(ValueError, match="role changed"):
        service.dispatch("superagents.turn_preview", dict(params, include_role="different"))

    service.dispatch(
        "superagents.update", {"id": agent["id"], "memory_provider": "off", "memory_enabled": False}
    )
    role_only = service.superagents.prepare_turn_context(project["id"], params)
    assert not role_only["memory_active"] and "Review payments" in role_only["envelope"]["brief"]
    assert "SUPERQODE_SPECMEM_DB" not in role_only["worker_env"]
    assert not service.dispatch("superagents.turn_preview", dict(params, prompt="/review"))["brief"]


def test_corrected_memory_changes_native_resume_digest(desktop):
    service, project, root = desktop
    commit(root, "Initial")
    agent = service.dispatch("superagents.create", {"project": project["id"], "name": "Atlas"})
    params = dict(
        project=project["id"], superagent_id=agent["id"], prompt="Review retry_after timeout"
    )
    record = service.dispatch(
        "superagents.memory.remember",
        {
            "agent_id": agent["id"],
            "content": "Checkout retry_after timeout uses seconds.",
            "symbols": ["retry_after"],
        },
    )["record"]
    first = service.dispatch("superagents.turn_preview", params)["explain"]
    service.dispatch(
        "superagents.memory.correct",
        {
            "agent_id": agent["id"],
            "memory_id": record["id"],
            "expected_revision": record["revision"],
            "content": "Checkout retry_after timeout uses milliseconds.",
            "reason": "Correct units",
        },
    )
    second = service.dispatch("superagents.turn_preview", params)["explain"]
    assert first["items"] and second["items"]
    assert first["brief_digest"] != second["brief_digest"]


def test_quorum_decision_requires_current_proof_and_deduplicates_by_note(desktop, monkeypatch):
    service, project, root = desktop
    commit(root, "Initial")
    agent = service.dispatch("superagents.create", {"project": project["id"], "name": "Atlas"})
    params = dict(
        project=project["id"],
        agent_id=agent["id"],
        run_id="wfr-a",
        candidate_digest="abc",
        content="Use seconds when retrying a checkout.",
    )
    receipt = dict(candidate_digest="abc", reviewed=True, verified=False)
    monkeypatch.setattr(service.quorum, "workflow_status", lambda _: receipt)
    with pytest.raises(ValueError, match="verified candidate"):
        service.dispatch("superagents.remember_decision", params)
    receipt["verified"] = True
    first = service.dispatch("superagents.remember_decision", params)["record"]
    retry = service.dispatch("superagents.remember_decision", params)["record"]
    assert first["id"] == retry["id"]
    second = service.dispatch(
        "superagents.remember_decision",
        dict(params, content="Handle expired sessions at checkout."),
    )["record"]
    assert first["id"] != second["id"]


def test_attention_is_project_scoped_and_excludes_private_note_text(desktop, monkeypatch):
    service, project, root = desktop
    commit(root, "Initial")
    agents = [
        service.dispatch("superagents.create", {"project": project["id"], "name": name})
        for name in ("Atlas", "Iris")
    ]
    repo = agents[0]["repo_id"]
    service.superagents.store_for_repo(repo).remember(
        "private decision about checkout",
        scope="repo",
        owner_id=repo,
        repo_id=repo,
        status="proposed",
    )
    monkeypatch.setattr(
        service.quorum,
        "workflow_list",
        lambda params: {
            "items": [
                {"run_id": "review", "status": "paused", "reason": "Missing tools"},
                {"run_id": "done", "status": "completed", "applied": True},
            ]
        },
    )
    result = service.dispatch("attention.list", {"project": project["id"]})
    assert result["unavailable"] == []
    assert sorted(item["route"] for item in result["items"]) == ["memory", "quorum"]
    assert "private decision" not in json.dumps(result)
    assert "Missing tools" in json.dumps(result)


def test_engineer_paused_during_recall_is_not_started(desktop, monkeypatch):
    service, project, root = desktop
    commit(root, "Initial")
    agent = service.dispatch("superagents.create", {"project": project["id"], "name": "Atlas"})
    prepare = service.superagents.prepare_turn_context

    def pause(project_id, params):
        context = prepare(project_id, params)
        service.dispatch("superagents.update", {"id": agent["id"], "status": "paused"})
        return context

    monkeypatch.setattr(service.superagents, "prepare_turn_context", pause)
    with pytest.raises(ValueError, match="engineer changed during recall"):
        service.dispatch(
            "tasks.start",
            {"project": project["id"], "prompt": "Review checkout", "superagent_id": agent["id"]},
        )
