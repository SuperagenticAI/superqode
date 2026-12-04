"""Compare observed Factory rollout cohorts and report their evidence coverage."""

from collections import defaultdict
import json

from superqode.workorders.models import TERMINAL_WORK_ORDER_STATUSES, WorkOrderStatus
from superqode.workorders.store import _require_factory_verification
from superqode.workorders.usage import usage_from_artifacts

from .economics import cost_coverage
from .snapshot import digest
from .telemetry import workflow_telemetry


def _last(order, kind, **metadata):
    return next(
        (
            item
            for item in reversed(order.artifacts)
            if item.kind == kind and all(item.metadata.get(k) == v for k, v in metadata.items())
        ),
        None,
    )


def _evidence(item):
    if item is None or item.digest != digest(item.content):
        return {}
    try:
        data = json.loads(item.content)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _run_measure(order, record):
    verification = order.metadata.get("factory_verification") or {}
    delivered = _last(order, "factory_delivery")
    delivery = _evidence(delivered)
    quality = _evidence(
        _last(
            order,
            "factory_quality_record",
            verification_artifact_id=verification.get("artifact_id"),
        )
    )
    candidate = _last(order, "integration_candidate")
    ship = False
    if (
        order.status not in {WorkOrderStatus.CANCELLED, WorkOrderStatus.ROLLED_BACK}
        and candidate
        and (quality.get("decision") or {}).get("verdict") == "ship"
    ):
        try:
            _require_factory_verification(order, candidate.artifact_id)
        except (ValueError, KeyError, TypeError):
            pass
        else:
            ship = bool(
                delivery.get("candidate_id") == candidate.artifact_id
                and delivery.get("candidate_digest") == candidate.digest
            )
            if order.status == WorkOrderStatus.MERGED and not delivery:
                ship = True  # Local merge uses the same protected verification boundary.
    observed = _evidence(_last(order, "factory_outcome"))
    human = observed.get("human_minutes") if observed.get("run") == order.work_order_id else None
    if observed.get("snapshot_digest") != (order.metadata.get("factory") or {}).get(
        "snapshot_digest"
    ):
        human = None
    monitor = _evidence(_last(order, "factory_monitor_receipt", commit=delivery.get("commit")))
    committed = delivery.get("commit")
    monitored = (
        monitor.get("passed") if committed and monitor.get("checkout_commit") == committed else None
    )
    usage = usage_from_artifacts(order.artifacts)
    verified_pr_minutes = (
        max(0.0, delivered.created_at - order.created_at) / 60
        if ship and delivered and delivery.get("mode") == "pull_request" and delivery.get("pr_url")
        else None
    )
    return {
        "decided": order.status in TERMINAL_WORK_ORDER_STATUSES
        or ship
        or record.get("verification_hold")
        or verification.get("state") == "held",
        "verified_ship": ship,
        "target_failure": record.get("target_failure", False),
        "monitor": monitored if type(monitored) is bool else None,
        "human_minutes": human,
        "verified_pr_minutes": verified_pr_minutes,
        "cost": usage.cost_usd if cost_coverage(order, usage) == "complete" else None,
        "rework": workflow_telemetry(order)["rework_loops"],
    }


def _summary(measures):
    def mean_known(values):
        known = [value for value in values if type(value) in {int, float}]
        return {"mean": round(sum(known) / len(known), 4) if known else None, "covered": len(known)}

    decided = sum(bool(row["decided"]) for row in measures)
    verified = sum(row["verified_ship"] for row in measures)
    monitored = [row["monitor"] for row in measures if row["monitor"] is not None]
    return {
        "runs": len(measures),
        "decided": decided,
        "verified_ships": verified,
        "verified_ship_rate": round(verified / decided, 4) if decided else None,
        "target_failures": sum(bool(row["target_failure"]) for row in measures),
        "monitor_passed": sum(monitored),
        "monitor_failed": len(monitored) - sum(monitored),
        "human_minutes": mean_known(row["human_minutes"] for row in measures),
        "verified_pr_minutes": mean_known(row["verified_pr_minutes"] for row in measures),
        "cost_usd": mean_known(row["cost"] for row in measures),
        "rework": mean_known(row["rework"] if row["decided"] else None for row in measures),
    }


def compare(observations):
    """Return all observed runs and a separately matched same-task view."""
    grouped = defaultdict(lambda: {"baseline": [], "candidate": []})
    cohorts = {"baseline": [], "candidate": []}
    for cohort, task, order, record in observations:
        measure = _run_measure(order, record)
        cohorts[cohort].append(measure)
        if task and measure["decided"]:
            grouped[task][cohort].append(measure)
    matched = {"baseline": [], "candidate": []}
    for group in grouped.values():
        count = min(len(group["baseline"]), len(group["candidate"]))
        for cohort, rows in group.items():
            matched[cohort].extend(rows[:count])
    return {
        "pairs": len(matched["baseline"]),
        "all": {cohort: _summary(rows) for cohort, rows in cohorts.items()},
        "matched": {cohort: _summary(rows) for cohort, rows in matched.items()},
    }
