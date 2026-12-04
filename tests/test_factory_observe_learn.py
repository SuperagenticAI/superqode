"""Factory findings, pinned guidance, and rollout safety across desktop workflows."""

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from superqode.desktop_service.service import DesktopService
from superqode.factory import compile_factory, improvement, materialize_snapshot
from superqode.factory import economics, findings, supertrace_learning, supertrace_rollout
from superqode.factory.runtime import admit_factory, factory_store, validate_factory_order
from superqode.factory.snapshot import canonical, digest
from superqode.workorders.runner import _task_prompt

from test_desktop_supertrace_sessions import job, set_access
from test_factory_definition import project, resolved  # noqa: F401
from test_factory_improvement import graded_report, prepared, proposed, record_fixture_usage  # noqa: F401


@pytest.mark.parametrize("source_kind", ["coding_session", "imported_trace"])
@pytest.mark.parametrize("legacy", [False, True])
def test_trace_source_cannot_replace_monitored_stage(prepared, monkeypatch, source_kind, legacy):
    root, existing = prepared

    async def evaluate(**kwargs):
        if kwargs["eval_split"] == "held-out":
            return graded_report(kwargs)
        task = {"id": "train", "split": "held-in", "evaluation": {"type": "contains"}}
        report = {"variants": [{"tasks": [{**task, "status": s}]} for s in ("failed", "passed")]}
        record_fixture_usage(kwargs, report)
        return report

    monkeypatch.setattr(improvement, "run_harness_eval", evaluate)
    case = supertrace_learning.draft_trace(
        root,
        "trace-source",
        source_kind=source_kind,
        outcome="failed",
        expected="Emit a valid handoff.",
        category="model_protocol",
        confirmed=True,
    )
    plan = improvement.prepare(
        root,
        binding="coder",
        tasks=existing["tasks"],
        fixture="fixture",
        max_evals=4,
        max_seconds=60,
        source_case={"id": case["id"], "digest": case["digest"], "suite_task": "train"},
    )
    candidate = proposed(root, plan)["candidate"]
    comparison = asyncio.run(improvement.compare(root, plan["id"], candidate))
    assert comparison["eligible"]
    rollout = supertrace_rollout.prepare(
        root,
        plan_id=plan["id"],
        candidate=candidate,
        receipt=comparison["receipt_digest"],
        cap=2,
        failure_limit=1,
        confirmed=True,
    )
    token = rollout["id"]
    if legacy:
        path = root / supertrace_rollout.PREFIX / token / "plan.json"
        value = json.loads(path.read_text())
        value.pop("target_stages")
        value.pop("digest")
        value["stage"] = case["source"]["stage"]
        value["digest"] = digest(canonical(value))
        path.write_text(canonical(value))

    params = {"goal": "Confirm handoff", "cohort": "candidate", "confirmed": True}
    first = supertrace_rollout.admit(root, token, request_id="audit-first", **params)["run"]
    store = factory_store(root)
    _, task = store.claim_next_task(reference=first, worker_id="audit")
    store.fail_task(first, task.task_id, worker_id="audit", error="synthetic failure", retry=False)
    result = supertrace_rollout.inspect(root, token)
    assert task.metadata["factory_stage"] in result["target_stages"]
    assert result["candidate_failures"] == 1
    assert result["state"] == "rolled_back"
    with pytest.raises(ValueError, match="on hold"):
        supertrace_rollout.admit(root, token, request_id="audit-second", **params)
    baseline = supertrace_rollout.admit(
        root, token, request_id="audit-baseline", **{**params, "cohort": "baseline"}
    )["run"]
    assert (
        store.get(baseline).metadata["factory"]["snapshot_digest"] == rollout["baseline_snapshot"]
    )


def queue(root, request, *, goal="Private WorkOrder title"):
    plan = compile_factory(resolved(root), root=root, goal=goal)
    materialize_snapshot(plan)
    return admit_factory(plan, request_id=request, actor="operator")


def test_findings_and_reviewed_lessons_through_desktop(project, tmp_path, monkeypatch):
    from superqode.factory import milestones

    root = project
    store = factory_store(root)
    service = DesktopService(tmp_path / "observe-desktop")
    try:
        selected = service.open_project(str(root))
        params = {"project": selected["id"]}

        def request(method, **values):
            return service.dispatch("factory." + method, {**params, **values})

        for index in range(3):
            order = queue(root, f"failure-{index}")
            _, task = store.claim_next_task(reference=order.work_order_id, worker_id="worker")
            store.fail_task(
                order.work_order_id,
                task.task_id,
                worker_id="worker",
                error="Private error",
                retry=True,
            )
            _, task = store.claim_next_task(reference=order.work_order_id, worker_id="worker")
            store.fail_task(
                order.work_order_id,
                task.task_id,
                worker_id="worker",
                error="Private error",
                retry=False,
            )
        rows = request("supertrace.findings")
        (finding,) = rows["items"]
        assert finding["run_count"] == 3
        assert len({row["run"] for row in finding["evidence"]}) == 3
        assert all(row["event"] for row in finding["evidence"])
        assert "Private" not in canonical(rows)
        assert rows["cost"] == {
            "reported_usd": None,
            "complete_runs": 0,
            "partial_runs": 0,
            "unknown_runs": 3,
        }
        assert request("inbox.list")["counts"]["trace_findings"] == 1
        assert economics.compute_economics(root)["kpis"]["total_cost_usd"] is None

        reference = finding["evidence"][0]
        review = {
            "finding": finding["id"],
            "evidence": reference,
            "text": "Preserve the declared output fields in the handoff.",
        }
        with pytest.raises(ValueError, match="approve"):
            request("supertrace.lessons.approve", **review, confirmed=False)
        lesson = request("supertrace.lessons.approve", **review, confirmed=True)
        assert request("supertrace.lessons.approve", **review, confirmed=True)["id"] == lesson["id"]
        pinned = queue(root, "reviewed")
        validate_factory_order(pinned)
        target = next(
            task for task in pinned.tasks if task.metadata["factory_stage"] == lesson["stage"]
        )
        assert lesson["text"] in _task_prompt(pinned, target)
        assert pinned.metadata["factory_lessons"] == [
            {"id": lesson["id"], "digest": lesson["digest"]}
        ]

        stale = compile_factory(resolved(root), root=root, goal="Prepared before withdrawal")
        request(
            "supertrace.lessons.withdraw", id=lesson["id"], digest=lesson["digest"], confirmed=True
        )
        with pytest.raises(ValueError, match="withdrawn"):
            admit_factory(stale, request_id="not-admitted", actor="operator")
        assert "factory_lessons" not in queue(root, "later").metadata
        assert lesson["text"] in _task_prompt(pinned, target)
        validate_factory_order(pinned)

        milestone = request(
            "milestones.save",
            title="Stabilize handoffs",
            owner="Release lead",
            spec="Private spec",
            link="https://example.test/issues/4",
            runs=[pinned.work_order_id],
            confirmed=True,
        )
        store.add_artifact(
            pinned.work_order_id,
            kind="factory_delivery",
            content="{}",
            metadata={"pr_url": "https://github.com/example/repo/pull/1", "commit": "a" * 40},
            actor="operator",
        )
        result = request("milestones.list")["items"][0]["work_orders"][0]
        assert result["pr_url"].endswith("/pull/1")
        assert result["reviewed_lessons"] == 1
        pr = {"url": result["pr_url"], "state": "MERGED", "isDraft": False, "headRefOid": "a" * 40}

        def read_pr(command, **kwargs):
            assert command[:6] == ["gh", "pr", "view", "1", "--repo", "github.com/example/repo"]
            return SimpleNamespace(stdout=json.dumps(pr))

        with monkeypatch.context() as patch:
            patch.setattr(milestones.subprocess, "run", read_pr)
            refresh = {
                "id": milestone["id"],
                "run": pinned.work_order_id,
                "delivery": result["delivery_receipt"],
                "confirmed": True,
            }
            assert request("milestones.refresh_pr", **refresh)["state"] == "pull_request_merged"
            pr["headRefOid"] = "b" * 40
            assert (
                request("milestones.refresh_pr", **refresh)["state"] == "pull_request_head_changed"
            )
        assert (
            request("milestones.list")["items"][0]["work_orders"][0]["state"]
            == "pull_request_head_changed"
        )
        update = request("milestones.status", id=milestone["id"])["text"]
        assert "Delivery commit " + "a" * 40 in update
        assert "Private" not in update
        with pytest.raises(ValueError, match="changed"):
            request(
                "milestones.save",
                id=milestone["id"],
                digest="stale",
                title="Changed",
                spec="Acceptance criteria",
                confirmed=True,
            )
    finally:
        service.close()


def test_coding_findings_follow_project_trace_consent(project, tmp_path):
    service = DesktopService(tmp_path / "coding-findings")
    try:
        selected = service.open_project(str(project))
        now = time.time()
        for index in range(3):
            reference = f"job-{index}"
            job(service, selected, reference, status="failed")
            service._write("UPDATE jobs SET updated=? WHERE id=?", (now, reference))
            check = f"check-{index}"
            job(service, selected, check, kind="studio", result={"summary": {"failed": 1}})
            service._write("UPDATE jobs SET updated=? WHERE id=?", (now, check))

        def sources():
            response = service.dispatch("factory.supertrace.findings", {"project": selected["id"]})
            return [row["source"] for row in response["items"]]

        assert sources() == []
        set_access(service, selected)
        assert sources() == ["coding", "checks"]
        set_access(service, selected, False)
        assert sources() == []
        assert not findings.collect(project)["items"]
    finally:
        service.close()


def test_revision_drift_and_recovered_attempts(project):
    from test_factory_definition import rewrite

    store = factory_store(project)
    for index in range(3):
        order = queue(project, f"baseline-{index}")
        _, task = store.claim_next_task(reference=order.work_order_id, worker_id="worker")
        if index == 0:
            store.fail_task(
                order.work_order_id, task.task_id, worker_id="worker", error="Temporary", retry=True
            )
            _, task = store.claim_next_task(reference=order.work_order_id, worker_id="worker")
        store.complete_task(order.work_order_id, task.task_id, worker_id="worker")
    rewrite(project, lambda data: data["orchestration"]["stages"][0].update(goal="Revised goal"))
    for index in range(3):
        order = queue(project, f"revision-{index}")
        _, task = store.claim_next_task(reference=order.work_order_id, worker_id="worker")
        store.fail_task(
            order.work_order_id, task.task_id, worker_id="worker", error="New failure", retry=False
        )
    result = findings.collect(project)
    assert result["recovered_stages"] == 1
    drift = next(row for row in result["items"] if row["kind"] == "revision_drift")
    assert "3/3" in drift["detail"] and "0/3" in drift["detail"]
    assert len({ref["revision"] for ref in drift["evidence"]}) == 2
    recurring = next(row for row in result["items"] if row["kind"] == "recurring_failure")
    assert recurring["run_count"] == 3


def test_progress_without_completion_differs_from_expired_lease(project):
    store = factory_store(project)
    running = queue(project, "running")
    _, task = store.claim_next_task(
        reference=running.work_order_id, worker_id="worker", lease_seconds=3600
    )
    store.record_factory_observation(
        running.work_order_id, task.task_id, "worker", task.attempts, {"phase": "model.started"}
    )
    now = time.time()
    later = now + findings.IDLE_SECONDS + 1
    assert not findings.collect(project, now=later)["items"]
    store.record_factory_observation(
        running.work_order_id, task.task_id, "worker", task.attempts, {"phase": "model.finished"}
    )
    assert [row["kind"] for row in findings.collect(project, now=later)["items"]] == [
        "stale_progress"
    ]
    assert [row["kind"] for row in findings.collect(project, now=now + 3601)["items"]] == [
        "expired_lease"
    ]
