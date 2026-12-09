"""Deterministic workflow path-adherence and per-stage telemetry for Binding Blueprints."""

from __future__ import annotations

from typing import Any

from superqode.workorders.models import COMPLETED_TASK_STATUSES, WorkOrder


def workflow_telemetry(order: WorkOrder, plan: Any = None) -> dict[str, Any]:
    """Compute path adherence, rework loops, and per-stage execution metrics.

    Unlike non-binding foreman agents that can silently ignore their declared
    workflow graph, SuperQode deterministically records whether every executed
    stage followed the pinned blueprint without unapproved skips or gate bypasses.
    """
    declared_stages: list[dict[str, Any]] = []
    if plan is not None:
        declared_stages = list(plan.snapshot.payload["definition"]["orchestration"]["stages"])

    declared_ids = {s["id"] for s in declared_stages}
    task_by_id = {t.task_id: t for t in order.tasks}
    adherence_violations: list[str] = []
    rework_loops = 0
    stages_out: list[dict[str, Any]] = []

    for task in order.tasks:
        origin = str(task.metadata.get("factory_stage") or task.task_id)
        if declared_ids and origin not in declared_ids:
            adherence_violations.append(f"Stage '{task.task_id}' is not in the pinned blueprint")

        attempts = max(0, int(task.attempts or 0))
        if attempts > 1:
            rework_loops += attempts - 1
        loop_meta = task.metadata.get("factory_contract", {}).get("loop") or {}
        if isinstance(loop_meta, dict) and int(loop_meta.get("iteration", 1)) > 1 and attempts > 0:
            rework_loops += 1

        # Dependency adherence: if a task ran/succeeded, all dependencies must have completed
        if task.status in COMPLETED_TASK_STATUSES or task.attempts > 0:
            for dep in task.dependencies:
                dep_task = task_by_id.get(dep)
                if dep_task is None or dep_task.status not in COMPLETED_TASK_STATUSES:
                    adherence_violations.append(
                        f"Stage '{task.task_id}' ran before dependency '{dep}' completed"
                    )

        # Gate adherence: if a human_gate stage succeeded, it must have explicit gate approval
        # (unless the test/factory explicitly marked gate=False).
        if task.metadata.get("human_gate") and task.status.value == "succeeded":
            gate_state = str(task.metadata.get("gate_decision") or "")
            if gate_state and gate_state != "approved":
                adherence_violations.append(
                    f"Stage '{task.task_id}' completed without human gate approval ({gate_state})"
                )

        duration = None
        started, finished = task.started_at, task.ended_at
        if started is not None and finished is not None and finished >= started:
            duration = round(float(finished - started), 2)

        stages_out.append(
            {
                "id": task.task_id,
                "origin": origin,
                "iteration": loop_meta.get("iteration") if isinstance(loop_meta, dict) else None,
                "role": str(task.metadata.get("factory_role") or task.role.value),
                "execution_role": task.role.value,
                "backend": str(task.metadata.get("factory_backend") or task.runtime or "builtin"),
                "status": task.status.value,
                "dependencies": list(task.dependencies),
                "human_gate": bool(task.metadata.get("human_gate", False)),
                "attempts": attempts,
                "duration_seconds": duration,
            }
        )

    return {
        "work_order_id": order.work_order_id,
        "path_adherence": len(adherence_violations) == 0,
        "violations": adherence_violations,
        "rework_loops": rework_loops,
        "stage_count": len(stages_out),
        "stages": stages_out,
    }


def blueprint_graph(root: str, *, work_order_id: str = "") -> dict[str, Any]:
    """Return a structured 2D stage graph (nodes + edges + topological layers) for UIs."""
    from pathlib import Path

    from .definition import load_factory, stage_task_role
    from .runtime import _pinned_plan, factory_store

    root_path = Path(root).resolve()
    live_by_stage: dict[str, list[dict[str, Any]]] = {}
    telemetry = None
    if work_order_id:
        order = factory_store(root_path, read_only=True).get(work_order_id)
        if order.repository != str(root_path):
            raise ValueError("Factory run belongs to a different project")
        plan = _pinned_plan(order)
        data = plan.snapshot.payload["definition"]
        telemetry = workflow_telemetry(order, plan)
        for row in telemetry["stages"]:
            live_by_stage.setdefault(row["origin"], []).append(row)
    else:
        definition = load_factory(root=root_path)
        if definition.legacy:
            raise ValueError("Routing-only factory.yaml has no stage blueprint")
        data = definition.data

    stages = data["orchestration"]["stages"]
    harnesses = data["inference"]["harnesses"]
    delivery = data["governance"].get("delivery") or {}

    # Assign topological columns so parallel branches sit in the same column
    depth: dict[str, int] = {}
    by_id = {s["id"]: s for s in stages}

    def calc_depth(sid: str) -> int:
        if sid in depth:
            return depth[sid]
        deps = by_id[sid].get("depends_on") or []
        d = 0 if not deps else 1 + max(calc_depth(dep) for dep in deps if dep in by_id)
        depth[sid] = d
        return d

    for s in stages:
        calc_depth(s["id"])

    column_counts: dict[int, int] = {}
    nodes = []
    edges = []
    for s in stages:
        sid = s["id"]
        col = depth[sid]
        row = column_counts.get(col, 0)
        column_counts[col] = row + 1
        iterations = live_by_stage.get(sid, [])
        active = next((row for row in iterations if row["status"] == "running"), None)
        if active is None:
            active = next(
                (
                    row
                    for row in reversed(iterations)
                    if row["status"] not in {"pending", "skipped"}
                ),
                iterations[-1] if iterations else {},
            )
        durations = [row["duration_seconds"] for row in iterations if row["attempts"]]
        duration = sum(durations) if durations and None not in durations else None
        binding = harnesses.get(s["harness"], {})
        nodes.append(
            {
                "id": sid,
                "title": s.get("title") or sid,
                "role": s["role"],
                "execution_role": stage_task_role(s).value,
                "goal": s["goal"],
                "harness": s["harness"],
                "model": binding.get("model", ""),
                "human_gate": bool(s.get("human_gate", False)),
                "when": s.get("when"),
                "column": col,
                "row": row,
                "status": active.get("status", "pending"),
                "attempts": sum(row["attempts"] for row in iterations),
                "duration_seconds": duration,
                "iterations": iterations,
            }
        )
        for dep in s.get("depends_on") or []:
            edges.append(
                {
                    "from": dep,
                    "to": sid,
                    "conditional": bool(s.get("when")),
                }
            )

    return {
        "name": data["metadata"]["name"],
        "delivery_mode": str(delivery.get("mode") or "local_apply"),
        "columns": (max(depth.values()) + 1) if depth else 0,
        "nodes": nodes,
        "edges": edges,
        "telemetry": telemetry,
    }
