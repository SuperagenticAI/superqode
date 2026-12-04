"""Factory Economics Control Room: 4 North-Star KPIs, time-series, and harness Pareto data."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from superqode.workorders.usage import usage_from_artifacts

from .runtime import factory_store
from .telemetry import workflow_telemetry


def _day_bucket(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _pareto_frontier(rows: list[dict[str, Any]]) -> set[str]:
    """Mark entries not strictly dominated on (higher ship_rate, lower avg_cost_usd)."""
    optimal: set[str] = set()
    eligible = [row for row in rows if row["cost_covered_runs"] == row["runs"]]
    for a in eligible:
        dominated = False
        for b in eligible:
            if a["key"] == b["key"]:
                continue
            if (
                b["ship_rate"] >= a["ship_rate"]
                and b["avg_cost_usd"] <= a["avg_cost_usd"]
                and (b["ship_rate"] > a["ship_rate"] or b["avg_cost_usd"] < a["avg_cost_usd"])
            ):
                dominated = True
                break
        if not dominated:
            optimal.add(a["key"])
    return optimal


def cost_coverage(order, usage):
    if not usage.cost_reports:
        return "unknown"
    if usage.unknown_cost_runs:
        return "partial"
    attempts = {
        (task.task_id, attempt)
        for task in order.tasks
        if not task.metadata.get("human_gate")
        for attempt in range(1, task.attempts + 1)
    }
    reported = set()
    for artifact in order.artifacts:
        if artifact.kind != "usage":
            continue
        value = artifact.metadata.get("usage") or artifact.metadata
        if isinstance(value, dict) and value.get("cost_usd") is not None:
            reported.add((value.get("task_id") or artifact.task_id, int(value.get("attempt") or 0)))
    return "complete" if attempts <= reported else "partial"


def display_cost(value):
    return "unknown" if value is None else f"${value:.4f}"


def compute_economics(
    root: str | Path = ".",
    *,
    days: int = 30,
    limit: int = 200,
) -> dict[str, Any]:
    """Aggregate Factory throughput, cost, cycle time, path adherence, and Pareto metrics."""
    root_path = Path(root).resolve()
    now = time.time()
    cutoff = now - max(1, int(days)) * 86400
    db_path = root_path / ".superqode" / "workorders" / "store.sqlite3"

    empty = {
        "project": str(root_path),
        "days": days,
        "total_runs": 0,
        "verified_ships": 0,
        "delivered_runs": 0,
        "kpis": {
            "cost_per_ship_usd": None,
            "total_cost_usd": None,
            "cost_covered_runs": 0,
            "cost_partial_runs": 0,
            "total_tokens": 0,
            "avg_cycle_seconds": 0.0,
            "ship_rate": 0.0,
            "path_adherence_rate": 1.0,
            "avg_rework_loops": 0.0,
            "human_gates_decided": 0,
        },
        "daily": [],
        "by_harness": [],
    }
    if not db_path.is_file():
        return empty

    store = factory_store(root_path, read_only=True)
    orders = [
        o
        for o in store.list(
            limit=limit,
            factory_only=True,
            artifact_kinds=("usage", "factory_quality_record", "factory_delivery"),
        )
        if o.repository == str(root_path) and float(o.created_at or 0) >= cutoff
    ]
    if not orders:
        return empty

    total_cost = 0.0
    cost_covered = cost_partial = 0
    total_tokens = 0
    verified_ships = 0
    delivered_runs = 0
    adherent_runs = 0
    total_rework = 0
    human_gates = 0
    cycle_times: list[float] = []

    daily_map: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"runs": 0, "ships": 0, "cost_usd": 0.0, "tokens": 0, "cost_reports": 0}
    )
    harness_map: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "runs": 0,
            "ships": 0,
            "cost_usd": 0.0,
            "cost_covered_runs": 0,
            "cycle_sum": 0.0,
            "rework": 0,
        }
    )

    for order in orders:
        usage = usage_from_artifacts(order.artifacts)
        cost = float(getattr(usage, "cost_usd", 0.0) or 0.0)
        coverage = cost_coverage(order, usage)
        cost_covered += coverage == "complete"
        cost_partial += coverage == "partial"
        tokens = int(getattr(usage, "total_tokens", 0) or 0)
        total_cost += cost
        total_tokens += tokens

        # SuperGauge verdict
        aqr_art = next(
            (a for a in reversed(order.artifacts) if a.kind == "factory_quality_record"), None
        )
        verdict = ""
        if aqr_art is not None:
            try:
                verdict = str(json.loads(aqr_art.content).get("decision", {}).get("verdict") or "")
            except json.JSONDecodeError:
                pass
        is_ship = verdict == "ship"
        if is_ship:
            verified_ships += 1
        if (
            any(a.kind == "factory_delivery" for a in order.artifacts)
            or order.status.value == "merged"
        ):
            delivered_runs += 1

        tel = workflow_telemetry(order)
        if tel["path_adherence"]:
            adherent_runs += 1
        total_rework += int(tel["rework_loops"])

        for task in order.tasks:
            if task.metadata.get("human_gate") and task.metadata.get("gate_decision"):
                human_gates += 1

        end_ts = float(order.updated_at or order.created_at or now)
        start_ts = float(order.created_at or end_ts)
        cycle = max(0.0, end_ts - start_ts)
        cycle_times.append(cycle)

        day = _day_bucket(start_ts)
        daily_map[day]["runs"] += 1
        daily_map[day]["ships"] += 1 if is_ship else 0
        daily_map[day]["cost_usd"] += cost
        daily_map[day]["cost_reports"] += coverage != "unknown"
        daily_map[day]["tokens"] += tokens

        backend = (
            order.tasks[0].metadata.get("factory_backend") if order.tasks else None
        ) or "builtin"
        factory_name = str(order.metadata.get("factory", {}).get("name") or "factory")
        h_key = f"{factory_name} ({backend})"
        harness_map[h_key]["runs"] += 1
        harness_map[h_key]["ships"] += 1 if is_ship else 0
        if coverage == "complete":
            harness_map[h_key]["cost_usd"] += cost
            harness_map[h_key]["cost_covered_runs"] += 1
        harness_map[h_key]["cycle_sum"] += cycle
        harness_map[h_key]["rework"] += int(tel["rework_loops"])

    n = len(orders)
    daily = [
        {
            "day": day,
            "runs": row["runs"],
            "ships": row["ships"],
            "cost_usd": round(row["cost_usd"], 4) if row["cost_reports"] else None,
            "cost_reported_runs": row["cost_reports"],
            "tokens": row["tokens"],
        }
        for day, row in sorted(daily_map.items())
    ]

    by_harness = []
    for key, row in sorted(harness_map.items()):
        runs_count = row["runs"]
        by_harness.append(
            {
                "key": key,
                "runs": runs_count,
                "ships": row["ships"],
                "ship_rate": round(row["ships"] / runs_count, 3) if runs_count else 0.0,
                "avg_cost_usd": round(row["cost_usd"] / row["cost_covered_runs"], 4)
                if row["cost_covered_runs"]
                else None,
                "cost_covered_runs": row["cost_covered_runs"],
                "avg_cycle_seconds": round(row["cycle_sum"] / runs_count, 1) if runs_count else 0.0,
                "avg_rework_loops": round(row["rework"] / runs_count, 2) if runs_count else 0.0,
                "pareto_optimal": False,
            }
        )
    pareto = _pareto_frontier(by_harness)
    for row in by_harness:
        row["pareto_optimal"] = row["key"] in pareto

    return {
        "project": str(root_path),
        "days": days,
        "total_runs": n,
        "verified_ships": verified_ships,
        "delivered_runs": delivered_runs,
        "kpis": {
            "cost_per_ship_usd": round(total_cost / verified_ships, 4)
            if verified_ships and cost_covered == n
            else None,
            "total_cost_usd": round(total_cost, 4) if cost_covered or cost_partial else None,
            "cost_covered_runs": cost_covered,
            "cost_partial_runs": cost_partial,
            "total_tokens": total_tokens,
            "avg_cycle_seconds": round(sum(cycle_times) / len(cycle_times), 1)
            if cycle_times
            else 0.0,
            "ship_rate": round(verified_ships / n, 3),
            "path_adherence_rate": round(adherent_runs / n, 3),
            "avg_rework_loops": round(total_rework / n, 2),
            "human_gates_decided": human_gates,
        },
        "daily": daily,
        "by_harness": by_harness,
    }
