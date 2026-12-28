"""Project-local Factory run history and bounded, content-free harness observations."""

from __future__ import annotations

import hashlib
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import time

from .evidence import _usage
from .runtime import factory_store, is_factory_order
from .telemetry import workflow_telemetry

FORMAT = "superqode.supertrace/1"
EVENTS = {
    "run_start": "harness.started",
    "run_end": "harness.finished",
    "model_request": "model.started",
    "model.requested": "model.started",
    "model_result": "model.finished",
    "model.completed": "model.finished",
    "turn_complete": "model.finished",
    "tool_call": "tool.started",
    "tool.started": "tool.started",
    "tool.requested": "tool.started",
    "tool_result": "tool.finished",
    "tool.completed": "tool.finished",
    "tool.call": "tool.started",
    "tool.result": "tool.finished",
}
SAFE_LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_./:@+-]{0,127}\Z")
RECEIPTS = {
    "factory_delivery",
    "factory_verification",
    "factory_quality_record",
    "factory_monitor_receipt",
    "integration_candidate",
    "check_result",
    "review",
    "factory_stage_output",
    "factory_contract_diagnostic",
}
logger = logging.getLogger(__name__)


def _identity(*parts: object, length: int) -> str:
    encoded = json.dumps(parts, separators=(",", ":")).encode()
    value = hashlib.sha256(encoded).hexdigest()[:length]
    return value if int(value, 16) else "1".zfill(length)


def _label(value):
    return value if isinstance(value, str) and SAFE_LABEL.fullmatch(value) else None


def _number(value):
    return (
        value
        if type(value) in {float, int} and 0 <= value <= 2**63 - 1 and math.isfinite(value)
        else None
    )


def observation(event):
    phase = EVENTS.get(event.type)
    run = _label(event.run_id)
    if phase is None or run is None or _number(event.timestamp) is None:
        return None
    data = event.data
    result = {"phase": phase, "run": run, "timestamp": event.timestamp}
    # PiPy also emits backend run markers. The kernel supplies the enclosing
    # lifecycle and its terminal status, so retain a single harness span.
    if phase == "harness.started" and "runtime" in data and "harness" not in data:
        return None
    if phase == "harness.finished" and data.get("status") == "completed" and "backend" not in data:
        return None
    for key in ("provider", "runtime", "harness", "model", "status"):
        value = _label(data.get(key))
        if value:
            result[key] = value
    if phase.startswith("tool."):
        from superqode.harness.events import observation_key

        if getattr(event, "event_id", None):
            result["observation_key"] = observation_key(event)
        for key in ("tool_name", "name", "tool"):
            if name := _label(data.get(key)):
                result["tool"] = name
                break
    for key in ("tool_call_id", "call_id", "request_id", "id"):
        if correlation := _label(data.get(key)):
            result["correlation"] = correlation
            break
    for key in ("ok", "success"):
        if type(data.get(key)) is bool:
            result["ok"] = data[key]
            break
    if data.get("stop_reason") in {"error", "aborted"} or data.get("stopped_reason") in {
        "error",
        "cancelled",
    }:
        result["ok"] = False
    usage = data.get("usage")
    usage = usage if isinstance(usage, dict) else data
    for key in (
        "input_tokens",
        "output_tokens",
        "prompt_tokens",
        "completion_tokens",
        "tokens_in",
        "tokens_out",
        "cost_usd",
    ):
        value = _number(usage.get(key))
        if value is not None:
            result[key] = value
    return result


def observer(store, order, task):
    """Persist structural lifecycle events even when the harness worktree is removed."""
    count = 0
    reported = False

    def capture(event):
        nonlocal count, reported
        if count >= 2000:
            return
        try:
            data = observation(event)
        except (AttributeError, TypeError, ValueError):
            return
        if data is None:
            return
        count += 1
        try:
            store.record_factory_observation(
                order.work_order_id, task.task_id, task.worker_id, task.attempts, data
            )
        except (ValueError, OSError, sqlite3.Error):
            if not reported:
                logger.warning("Unable to retain a Factory harness observation")
                reported = True

    return capture


def _order(store, reference, root):
    order = store.get(reference)
    if order.repository != str(Path(root).resolve()) or not is_factory_order(order):
        raise ValueError("Choose a Factory WorkOrder")
    return order


def runs(root, *, limit=40, offset=0, status=None, search="", revision="", hours=0):
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
        raise ValueError("Choose a page of 1 to 100 runs")
    if not isinstance(search, str) or len(search) > 200 or not isinstance(revision, str):
        raise ValueError("Enter a valid WorkOrder search or Factory revision")
    if type(hours) is not int or hours not in {0, 24, 168, 720}:
        raise ValueError("Choose the last day, week, month or all activity")
    revision = revision.strip().lower().removeprefix("sha256:")
    if revision and not re.fullmatch(r"[0-9a-f]{1,64}", revision):
        raise ValueError("Enter a Factory revision digest prefix")
    store = factory_store(root, read_only=True)
    if not store.path.is_file():
        return {"items": [], "next_offset": None}
    waiting = status == "waiting_for_human"
    rows = store.list(
        status=None if waiting else status,
        limit=limit + 1,
        offset=offset,
        factory_only=True,
        include_artifacts=False,
        search=search.strip(),
        factory_revision=("sha256:" + revision) if revision else "",
        task_status="waiting_for_human" if waiting else "",
        updated_since=time.time() - hours * 3600 if hours else None,
    )
    return {
        "items": [_summary(order, include_usage=False) for order in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


def _summary(order, *, include_usage=True):
    value = {
        "id": order.work_order_id,
        "goal": order.goal,
        "status": order.status.value,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "revision": (order.metadata.get("factory") or {}).get("snapshot_digest"),
        "rollout": order.metadata.get("supertrace_rollout"),
        "lessons": order.metadata.get("factory_lessons", []),
        "attention": [
            {
                "task": task.task_id,
                "role": task.role.value,
                "status": task.status.value,
                "reason": task.error[:600] if include_usage else "",
            }
            for task in order.tasks
            if task.status.value in {"waiting_for_human", "blocked", "failed"}
        ],
    }
    if include_usage:
        value["usage"] = _usage(order)
    return value


def _receipt(item):
    row = {"id": item.artifact_id, "kind": item.kind, "digest": item.digest, "task": item.task_id}
    row["time"] = item.created_at
    if item.kind in {
        "factory_quality_record",
        "factory_delivery",
        "factory_monitor_receipt",
        "factory_verification",
    }:
        try:
            data = json.loads(item.content)
        except (TypeError, ValueError):
            return row
        if isinstance(data, dict):
            decision = data.get("decision")
            binding = data.get("binding") if isinstance(data.get("binding"), dict) else {}
            for field in ("mode", "commit", "candidate_id", "candidate_digest", "status"):
                if value := _label(binding.get(field)):
                    row[field] = value
                if value := _label(data.get(field)):
                    row[field] = value
            if isinstance(decision, dict) and decision.get("verdict") in {"ship", "hold", "reject"}:
                row["verdict"] = decision["verdict"]
            if type(data.get("passed")) is bool:
                row["passed"] = data["passed"]
    return row


def inspect(root, reference, *, after=0, limit=250):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Choose a page of 1 to 1000 events")
    store = factory_store(root, read_only=True)
    order = _order(store, reference, root)
    events = store.events(order.work_order_id, after_sequence=after, limit=limit + 1)
    page = events[:limit]
    telemetry = workflow_telemetry(order)
    return {
        "format": FORMAT,
        "trace_id": _identity("factory", order.work_order_id, length=32),
        "run": _summary(order),
        "stages": telemetry["stages"],
        "receipts": [_receipt(item) for item in order.artifacts if item.kind in RECEIPTS],
        "events": [_timeline(event) for event in page],
        "cursor": page[-1].sequence if page else after,
        "has_more": len(events) > limit,
    }


def _window(start, end):
    return (
        end - start
        if _number(start) is not None and _number(end) is not None and end >= start
        else None
    )


def stage_activity(root, reference, task_id):
    """Read bounded per-attempt intervals, including open and older attempts."""
    from .supertrace_activity import MAX_EVENTS, OUTCOMES, attempt_activity, observation_activity

    store = factory_store(root, read_only=True)
    order = _order(store, reference, root)
    if not any(task.task_id == task_id for task in order.tasks):
        raise ValueError("Choose a stage from the selected Factory WorkOrder")
    events = store.events(order.work_order_id, task_id=task_id, limit=MAX_EVENTS + 1)
    truncated = len(events) > MAX_EVENTS
    attempts, recorded = attempt_activity(events[-MAX_EVENTS:])
    rows = []
    for attempt in attempts:
        start, end = attempt.start, attempt.end
        intervals, unmatched = observation_activity(recorded[(task_id, attempt.number)])
        activities = []
        for kind, begin, finish in intervals[-300:]:
            data = begin.data
            terminal = finish.data if finish else {}
            status = terminal.get("status")
            if status is None and "ok" in terminal:
                status = "succeeded" if terminal["ok"] else "failed"
            if status is None:
                status = "recorded" if finish else "open"
            activities.append(
                {
                    "id": begin.event_id,
                    "kind": kind,
                    "run": data["run"],
                    "name": data.get("tool") or data.get("model") or data.get("runtime"),
                    "start_offset": _window(start.created_at, data.get("timestamp")),
                    "duration": _window(data.get("timestamp"), terminal.get("timestamp")),
                    "status": status,
                }
            )
        rows.append(
            {
                "id": start.event_id,
                "attempt": attempt.number,
                "start": start.created_at,
                "duration": _window(start.created_at, end.created_at if end else None),
                "worker": start.actor,
                "status": end.type if end else "task.running",
                "ok": OUTCOMES[end.type] if end else None,
                "end_event": end.event_id if end else None,
                "reused_from": attempt.reused.data.get("source_attempt")
                if attempt.reused
                else None,
                "activities": activities,
                "unmatched_ends": unmatched,
                "earlier_activities": max(0, len(intervals) - len(activities)),
            }
        )
    return {"task": task_id, "attempts": rows[-20:], "truncated": truncated or len(rows) > 20}


def _timeline(event):
    data = event.data
    row = {
        "id": event.event_id,
        "sequence": event.sequence,
        "kind": event.type,
        "time": event.created_at,
        "task": event.task_id,
    }
    if event.type == "factory.harness_observation":
        row["details"] = data
    else:
        row["details"] = {
            key: data[key]
            for key in (
                "attempt",
                "source_attempt",
                "run_id",
                "reason",
                "error",
                "decision",
                "verdict",
                "id",
            )
            if isinstance(data.get(key), (str, int))
        }
    return row


def receipt(root, reference, artifact_id):
    store = factory_store(root, read_only=True)
    order = _order(store, reference, root)
    item = next(
        (a for a in order.artifacts if a.artifact_id == artifact_id and a.kind in RECEIPTS), None
    )
    if item is None:
        raise ValueError("Choose registered evidence from this run")
    # Protected verification can contain hidden evaluator details. Use the coverage view.
    if item.kind in {"factory_verification", "factory_quality_record"}:
        current = (order.metadata.get("factory_verification") or {}).get("artifact_id")
        linked = (
            item.artifact_id
            if item.kind == "factory_verification"
            else item.metadata.get("verification_artifact_id")
        )
        summary = _receipt(item)
        if current != linked or not current:
            return {"receipt": summary, "historical": True}
        from .evidence import trace

        coverage = trace(root, reference)
        return {
            "receipt": summary,
            "historical": not coverage["verification_bound_to_current"],
            "coverage": coverage,
        }
    return {"receipt": _receipt(item), "content": item.content[:40_000]}


def quorum_trace(state: dict) -> dict:
    """Private project trace. Never send content to the Factory OTLP exporters."""
    fields = (
        "run_id",
        "repo_id",
        "created_at",
        "finished_at",
        "status",
        "task",
        "execution_target",
        "superagentos",
        "stage",
        "round",
        "agents",
        "verified",
        "reviewed",
        "candidate_digest",
        "applied",
        "applied_paths",
    )
    return {
        "format": FORMAT,
        "source": "quorum",
        **{key: state[key] for key in fields if key in state},
        "collaboration_events": state.get("collaboration_events", state.get("events", [])),
    }
