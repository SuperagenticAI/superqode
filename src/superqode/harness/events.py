"""Normalized harness events."""

from __future__ import annotations

from contextvars import ContextVar
from collections.abc import Callable
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

HARNESS_PROTOCOL_VERSION = "1.0"

# Optional CLI-scoped observer, inherited by async children only in this run.
trajectory_observer: ContextVar[Callable | None] = ContextVar("trajectory_observer", default=None)


def generate_event_id() -> str:
    """Return an opaque identifier for one durable harness event."""
    return f"evt_{uuid.uuid4().hex}"


@dataclass(frozen=True)
class HarnessEvent:
    """One normalized harness lifecycle event.

    The protocol envelope fields are additive.  Legacy callers can continue to
    construct events with only ``type`` and ``data``; stores fill the sequence
    and run context when the event is appended.
    """

    type: str
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    session_id: str | None = None
    run_id: str | None = None
    protocol_version: str = HARNESS_PROTOCOL_VERSION
    event_id: str = field(default_factory=generate_event_id)
    sequence: int = 0
    harness_id: str | None = None
    parent_event_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "data": dict(self.data),
            "timestamp": self.timestamp,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "protocol_version": self.protocol_version,
            "event_id": self.event_id,
            "sequence": self.sequence,
            "harness_id": self.harness_id,
            "parent_event_id": self.parent_event_id,
        }


def observe_backend(request, event):
    """Forward buffered events at occurrence, preserving the original identity."""
    from dataclasses import replace

    if (observer := trajectory_observer.get()) and (run := request.metadata.get("_harness_run_id")):
        observer(replace(event, run_id=run, session_id=request.session_id))


def observation_key(event):
    """Opaque join key for an observation without exporting provider identifiers."""
    import hashlib

    return hashlib.sha256(str(event.event_id).encode()).hexdigest()[:32]


def tool_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Translate runtime aliases without overwriting explicit empty values."""
    row = dict(data)
    for key, alias in (("tool_name", "name"), ("arguments", "args"), ("output", "result")):
        if key not in row and alias in row:
            row[key] = row[alias]
    if "success" not in row and isinstance(row.get("is_error"), bool):
        row["success"] = not row["is_error"]
    meta = row.get("metadata")
    identity = (
        row.get("tool_call_id")
        or row.get("source_call_id")
        or (meta.get("invocation_id") if isinstance(meta, dict) else None)
    )
    if identity:
        row["tool_call_id"] = str(identity)
    return row
