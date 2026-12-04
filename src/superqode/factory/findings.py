"""Bounded, metadata-only diagnostics over existing Factory evidence."""

from collections import defaultdict
from pathlib import Path
import time

from superqode.workorders.models import COMPLETED_TASK_STATUSES, WorkOrderStatus, WorkTaskStatus
from superqode.workorders.usage import usage_from_artifacts

from .economics import cost_coverage
from .runtime import factory_store
from .supertrace import _identity, _label
from .supertrace_learning import FAILURES

WINDOW_DAYS = 30
RUN_LIMIT = 100
RECURRENCE = 3
IDLE_SECONDS = 900
TERMINAL_FAILURES = ("task.failed", "task.lease_failed", "task.blocked")


def _reference(order, task=None, *, event=None, receipt=""):
    return {
        "run": order.work_order_id,
        "task": task.task_id if task else "",
        "event": event.event_id if event else "",
        "receipt": receipt,
        "time": event.created_at if event else order.updated_at,
        "revision": (order.metadata.get("factory") or {}).get("snapshot_digest"),
    }


def _finding(kind, title, detail, evidence, *, key, can_review=False):
    evidence = sorted(evidence, key=lambda row: row["time"], reverse=True)
    return {
        "id": "finding_" + _identity(kind, key, length=24),
        "kind": kind,
        "title": title,
        "detail": detail,
        "run_count": len({row["run"] for row in evidence}),
        "evidence": evidence[:10],
        "can_review": can_review,
        "source": "factory",
    }


def _progress(store, order, task, now):
    if task.lease_expires_at is not None and task.lease_expires_at <= now:
        return (
            "expired_lease",
            "Worker lease expired",
            "The running stage has no current worker lease. Inspect its recovery state.",
        )
    if task.started_at is None or now - task.started_at < IDLE_SECONDS:
        return None
    tail = store.events(
        order.work_order_id, task_id=task.task_id, kinds=("factory.harness_observation",), limit=1
    )
    if tail and (
        tail[0].data.get("attempt") == task.attempts
        and tail[0].data.get("phase") in {"model.finished", "tool.finished", "harness.finished"}
        and now - tail[0].created_at >= IDLE_SECONDS
    ):
        return (
            "stale_progress",
            "Stage progress may have stalled",
            "No recorded activity followed the last completed operation for at least 15 minutes.",
        )
    return None


def _revision_findings(cohorts):
    for (factory, stage, backend), revisions in cohorts.items():
        if len(revisions) < 2:
            continue
        older, newer = sorted(
            revisions.values(), key=lambda runs: min(row[0] for row in runs.values())
        )[-2:]
        if min(len(older), len(newer)) < RECURRENCE:
            continue
        before = [row[2] for row in older.values() if row[1]]
        after = [row[2] for row in newer.values() if row[1]]
        if len(after) / len(newer) - len(before) / len(older) < 0.25:
            continue
        baseline = max((row[2] for row in older.values()), key=lambda row: row["time"])
        latest = max(after, key=lambda row: row["time"])
        yield _finding(
            "revision_drift",
            "More stage failures after a Factory revision",
            f"{stage} with {backend} failed in {len(after)}/{len(newer)} runs on the newer revision "
            f"and {len(before)}/{len(older)} on the earlier revision. Check the workloads before attributing the change.",
            [latest, baseline],
            key=(factory, stage, backend, baseline["revision"], latest["revision"]),
        )


def collect(root, *, now=None):
    """Summarize the most recently updated Factory WorkOrders in the last 30 days."""
    root = Path(root).resolve()
    now = time.time() if now is None else now
    store = factory_store(root, read_only=True)
    orders = (
        store.list(
            factory_only=True,
            artifact_kinds=("usage",),
            updated_since=now - WINDOW_DAYS * 86400,
            limit=RUN_LIMIT + 1,
        )
        if store.path.is_file()
        else []
    )
    orders = [order for order in orders if order.repository == str(root)]
    rows = []
    recurring = defaultdict(dict)
    cohorts = defaultdict(lambda: defaultdict(dict))
    reported_cost = 0.0
    complete_cost_runs = partial_cost_runs = 0
    protocol_recovered = 0
    for order in orders[:RUN_LIMIT]:
        usage = usage_from_artifacts(order.artifacts)
        coverage = cost_coverage(order, usage)
        if coverage != "unknown":
            reported_cost += usage.cost_usd
            if coverage == "complete":
                complete_cost_runs += 1
            else:
                partial_cost_runs += 1
        if order.status in {WorkOrderStatus.CANCELLED, WorkOrderStatus.ROLLED_BACK}:
            continue
        factory = _label((order.metadata.get("factory") or {}).get("name")) or "Factory"
        for task in order.tasks:
            if task.status == WorkTaskStatus.SUCCEEDED and task.attempts > 1:
                protocol_recovered += 1
            if task.status == WorkTaskStatus.RUNNING:
                result = _progress(store, order, task, now)
                if result:
                    rows.append(
                        _finding(
                            *result,
                            [_reference(order, task)],
                            key=(order.work_order_id, task.task_id),
                        )
                    )
            if task.metadata.get("human_gate") or not task.attempts:
                continue
            stage = _label(task.metadata.get("factory_stage")) or task.task_id
            backend = _label(task.metadata.get("factory_backend")) or "builtin"
            event = None
            if task.status in {WorkTaskStatus.FAILED, WorkTaskStatus.BLOCKED}:
                events = store.events(
                    order.work_order_id, task_id=task.task_id, kinds=TERMINAL_FAILURES, limit=1
                )
                if not events or events[0].created_at < now - WINDOW_DAYS * 86400:
                    continue
                event = events[0]
                key = (factory, stage, backend, event.type)
                recurring[key][order.work_order_id] = _reference(order, task, event=event)
            if event or task.status == WorkTaskStatus.SUCCEEDED:
                ref = _reference(order, task, event=event)
                if ref["revision"]:
                    cohort = cohorts[(factory, stage, backend)][ref["revision"]]
                    before = cohort.get(ref["run"])
                    if before is None or event:
                        cohort[ref["run"]] = (order.created_at, bool(event), ref)

        verification = order.metadata.get("factory_verification") or {}
        if (
            verification.get("state") == "held"
            and verification.get("artifact_id")
            and order.tasks
            and all(task.status in COMPLETED_TASK_STATUSES for task in order.tasks)
        ):
            rows.append(
                _finding(
                    "failed_verification",
                    "Verification held after execution",
                    "All stages finished and the current protected verification is on hold. Review its receipt for the reason.",
                    [_reference(order, receipt=verification["artifact_id"])],
                    key=(order.work_order_id, verification["artifact_id"]),
                )
            )
    for key, evidence in recurring.items():
        if len(evidence) < RECURRENCE:
            continue
        _, stage, backend, kind = key
        rows.append(
            _finding(
                "recurring_failure",
                f"Repeated failure in {stage}",
                f"{len(evidence)} distinct runs recorded {kind} in this stage with {backend}.",
                list(evidence.values()),
                key=key,
                can_review=kind in FAILURES,
            )
        )
    rows.extend(_revision_findings(cohorts))
    rows.sort(key=lambda row: (row["evidence"][0]["time"], row["id"]), reverse=True)
    scanned = min(len(orders), RUN_LIMIT)
    return {
        "items": rows[:RUN_LIMIT],
        "window_days": WINDOW_DAYS,
        "runs_scanned": scanned,
        "truncated": len(orders) > RUN_LIMIT or len(rows) > RUN_LIMIT,
        "recovered_stages": protocol_recovered,
        "cost": {
            "reported_usd": round(reported_cost, 8)
            if complete_cost_runs or partial_cost_runs
            else None,
            "complete_runs": complete_cost_runs,
            "partial_runs": partial_cost_runs,
            "unknown_runs": scanned - complete_cost_runs - partial_cost_runs,
        },
    }
