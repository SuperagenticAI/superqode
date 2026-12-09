"""Pair WorkOrder leases and harness boundaries for local inspection and OTLP."""

from collections import defaultdict, deque
from dataclasses import dataclass

from superqode.workorders.models import WorkOrderEvent

OUTCOMES = {
    "task.completed": True,
    "task.retry_scheduled": False,
    "task.failed": False,
    "task.blocked": False,
    "task.recovery_blocked": False,
    "task.recovered": False,
    "task.lease_failed": False,
    "work.cancelled": False,
}
MAX_EVENTS = 30_000


@dataclass
class Attempt:
    start: WorkOrderEvent
    end: WorkOrderEvent | None = None
    reused: WorkOrderEvent | None = None

    @property
    def number(self):
        return self.start.data.get("attempt", 0)


def attempt_activity(events):
    attempts = []
    active = {}
    recorded = defaultdict(list)
    for event in events:
        if event.type == "task.claimed":
            attempt = Attempt(event)
            attempts.append(attempt)
            active[event.task_id] = attempt
        elif event.type == "work.cancelled":
            for attempt in active.values():
                attempt.end = event
            active.clear()
        elif event.type in OUTCOMES and event.task_id in active:
            active.pop(event.task_id).end = event
        elif event.type == "invocation.reused" and event.task_id in active:
            active[event.task_id].reused = event
        elif event.type == "factory.harness_observation":
            recorded[(event.task_id, event.data.get("attempt"))].append(event)
    return attempts, recorded


def observation_activity(events):
    """Return matching intervals and missing-start counts in recorded order."""
    starts = defaultdict(deque)
    finished = {}
    ordered = []
    unmatched = 0
    for event in events:
        data = event.data
        kind, separator, phase = str(data.get("phase", "")).partition(".")
        if not separator or kind not in {"harness", "model", "tool"}:
            continue
        key = (data.get("run"), kind, data.get("correlation") or data.get("tool"))
        if phase == "started":
            starts[key].append(event)
            ordered.append((kind, event))
        elif phase == "finished":
            if starts[key]:
                finished[starts[key].popleft().event_id] = event
            else:
                unmatched += 1
    return [(kind, start, finished.get(start.event_id)) for kind, start in ordered], unmatched
