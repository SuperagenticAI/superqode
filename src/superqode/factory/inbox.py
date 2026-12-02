"""Cross-run Factory Attention Inbox aggregating human decisions into 4 focused queues."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from superqode.workorders.models import COMPLETED_TASK_STATUSES, WorkOrderStatus, WorkTaskStatus

from .delivery import delivery_policy
from .merge_risk import assess_merge_risk
from .release import gauge_evidence
from .runtime import _pinned_plan, factory_store, is_factory_order
from .visual_proof import collect_visual_proof

BUCKET_ORDER = ("needs_answer", "needs_gate", "needs_release", "learn_proposals")


def collect_inbox(root: str | Path = ".", *, limit: int = 50) -> dict[str, Any]:
    """Build the unified Attention Inbox across all Factory WorkOrders in a project.

    Buckets:
    - `needs_answer`: runs paused on ambiguity, agent question, or missing context.
    - `needs_gate`: tasks waiting on a declared `human_gate` approval.
    - `needs_release`: verified runs with a SuperGauge verdict (SHIP ready to deliver
      via Ship/Show/Ask, or HOLD/REJECT needing triage).
    - `learn_proposals`: reviewed failure or guarded-improvement proposals awaiting adoption.
    """
    root_path = Path(root).resolve()
    now = time.time()
    buckets: dict[str, list[dict[str, Any]]] = {name: [] for name in BUCKET_ORDER}
    db_path = root_path / ".superqode" / "workorders" / "store.sqlite3"
    if not db_path.is_file():
        return {
            "project": str(root_path),
            "total": 0,
            "counts": {name: 0 for name in BUCKET_ORDER},
            "buckets": buckets,
            "items": [],
        }

    store = factory_store(root_path, read_only=True)
    orders = [o for o in store.list(limit=limit) if is_factory_order(o)]

    for order in orders:
        if order.status in {WorkOrderStatus.CANCELLED, WorkOrderStatus.MERGED}:
            continue
        age_seconds = max(0, int(now - float(order.updated_at or order.created_at or now)))
        plan = None
        policy = {
            "mode": "local_apply",
            "owner": "",
            "target_branch": "main",
            "auto_ship_low_risk": False,
        }
        try:
            plan = _pinned_plan(order)
            policy = delivery_policy(plan)
        except Exception:
            pass

        delivered = any(a.kind == "factory_delivery" for a in order.artifacts)
        if delivered:
            mon_art = next(
                (a for a in reversed(order.artifacts) if a.kind == "factory_monitor_receipt"),
                None,
            )
            if mon_art is not None and not mon_art.metadata.get("passed", True):
                buckets["needs_answer"].append(
                    {
                        "id": f"monitor:{order.work_order_id}",
                        "bucket": "needs_answer",
                        "work_order_id": order.work_order_id,
                        "title": "Post-ship Monitor regression detected",
                        "goal": order.goal,
                        "detail": str(mon_art.metadata.get("error") or "Post-ship check failed"),
                        "delivery_mode": policy["mode"],
                        "age_seconds": age_seconds,
                        "actions": ["revert_delivery", "inspect"],
                    }
                )
            continue

        # 1. Human gate items
        gate_tasks = [
            t
            for t in order.tasks
            if t.metadata.get("human_gate")
            and t.status in {WorkTaskStatus.WAITING, WorkTaskStatus.BLOCKED, WorkTaskStatus.PENDING}
            and not t.metadata.get("gate_approved")
        ]
        # Only surface a gate if its upstream dependencies have completed (or it is explicitly waiting)
        completed_ids = {t.task_id for t in order.tasks if t.status in COMPLETED_TASK_STATUSES}
        for task in gate_tasks:
            deps_done = all(dep in completed_ids for dep in task.dependencies)
            if task.status == WorkTaskStatus.WAITING or (
                deps_done and task.status != WorkTaskStatus.SUCCEEDED
            ):
                buckets["needs_gate"].append(
                    {
                        "id": f"gate:{order.work_order_id}:{task.task_id}",
                        "bucket": "needs_gate",
                        "work_order_id": order.work_order_id,
                        "task_id": task.task_id,
                        "role": task.metadata.get("factory_role", task.role.value),
                        "title": f"Approve gate '{task.task_id}'",
                        "goal": order.goal,
                        "detail": task.goal,
                        "delivery_mode": policy["mode"],
                        "age_seconds": age_seconds,
                        "actions": ["approve_gate", "hold_gate", "inspect"],
                    }
                )

        # 2. Needs answer / failed stage triage
        for task in order.tasks:
            if task.status == WorkTaskStatus.FAILED:
                buckets["needs_answer"].append(
                    {
                        "id": f"answer:{order.work_order_id}:{task.task_id}",
                        "bucket": "needs_answer",
                        "work_order_id": order.work_order_id,
                        "task_id": task.task_id,
                        "role": task.metadata.get("factory_role", task.role.value),
                        "title": f"Stage '{task.task_id}' needs attention",
                        "goal": order.goal,
                        "detail": task.error or "Stage stopped and requires guidance or retry",
                        "delivery_mode": policy["mode"],
                        "age_seconds": age_seconds,
                        "actions": ["retry_stage", "cancel", "inspect"],
                    }
                )

        # 3. Release / SuperGauge decision items
        all_done = bool(order.tasks) and all(
            t.status in COMPLETED_TASK_STATUSES for t in order.tasks
        )
        receipt = order.metadata.get("factory_verification") or {}
        verification_id = str(receipt.get("artifact_id") or "")
        candidate = next(
            (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
        )
        if all_done or verification_id:
            verdict = "pending"
            highest_level = None
            reasons: list[str] = []
            if plan is not None and verification_id:
                gauge = gauge_evidence(order, plan, candidate, verification_id)
                verdict = gauge["summary"]["verdict"]
                highest_level = gauge["summary"].get("highest_level")
                reasons = list(gauge["summary"].get("reasons") or [])
            files = list((candidate.metadata.get("files") if candidate else []) or [])
            diff_text = str(candidate.content if candidate else "")
            proof = collect_visual_proof(root_path, order)
            risk = assess_merge_risk(
                goal=order.goal,
                files=files,
                diff_text=diff_text,
                verification=receipt,
                visual_proof=proof,
                stage_statuses=[t.status.value for t in order.tasks],
            )
            if verdict == "ship":
                title = (
                    f"SuperGauge SHIP · Ready to {policy['mode'].replace('_', ' ')}"
                    if policy["mode"] != "local_apply"
                    else "SuperGauge SHIP · Ready to sign & deliver"
                )
                actions = ["deliver_direct_main", "deliver_pr", "apply_local", "inspect"]
            elif verdict == "pending":
                title = "Workflow complete · Run SuperGauge verification"
                actions = ["verify", "inspect"]
            else:
                title = f"SuperGauge {verdict.upper()} · Review findings"
                actions = ["inspect", "retry_stage", "cancel"]

            buckets["needs_release"].append(
                {
                    "id": f"release:{order.work_order_id}",
                    "bucket": "needs_release",
                    "work_order_id": order.work_order_id,
                    "title": title,
                    "goal": order.goal,
                    "detail": "; ".join(reasons) if reasons else f"{len(files)} file(s) changed",
                    "verdict": verdict,
                    "highest_level": highest_level,
                    "merge_risk": risk.get("overall", "medium"),
                    "delivery_mode": policy["mode"],
                    "owner": policy["owner"],
                    "files_changed": len(files),
                    "age_seconds": age_seconds,
                    "actions": actions,
                }
            )

    # 4. Learn proposals (guarded improvement proposals ready for adoption)
    imp_dir = root_path / ".superqode" / "factory-improvements"
    if imp_dir.is_dir():
        for plan_file in sorted(imp_dir.glob("*/plan.json")):
            try:
                data = json.loads(plan_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if data.get("status") in {"compared", "candidate_ready", "proposed"}:
                buckets["learn_proposals"].append(
                    {
                        "id": f"learn:{plan_file.parent.name}",
                        "bucket": "learn_proposals",
                        "proposal_id": plan_file.parent.name,
                        "title": f"Learn proposal: {data.get('target', 'workflow')}",
                        "goal": data.get("summary")
                        or data.get("objective")
                        or "Guarded improvement proposal",
                        "detail": f"Status: {data.get('status')}",
                        "delivery_mode": "pull_request",
                        "age_seconds": 0,
                        "actions": ["review_proposal", "adopt_proposal"],
                    }
                )

    flat_items = [item for name in BUCKET_ORDER for item in buckets[name]]
    return {
        "project": str(root_path),
        "total": len(flat_items),
        "counts": {name: len(buckets[name]) for name in BUCKET_ORDER},
        "buckets": buckets,
        "items": flat_items,
    }
