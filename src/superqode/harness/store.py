"""Persistent run/session store for the v2 harness layer."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .events import HarnessEvent, generate_event_id
from .spec import HarnessSpec

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def generate_run_id() -> str:
    """Return a time-sortable run id."""
    ms = int(time.time() * 1000)
    time_part = _encode_base32(ms, 10)
    rand_part = "".join(_ULID_ALPHABET[b % 32] for b in secrets.token_bytes(16))
    return f"run_{time_part}{rand_part}"


def generate_input_id() -> str:
    """Return a time-sortable harness inbox id."""
    ms = int(time.time() * 1000)
    time_part = _encode_base32(ms, 10)
    rand_part = "".join(_ULID_ALPHABET[b % 32] for b in secrets.token_bytes(12))
    return f"input_{time_part}{rand_part}"


def _run_lineage(metadata: dict[str, Any] | None) -> tuple[str, str]:
    data = metadata or {}
    parent = str(data.get("parent_run_id") or "")
    root = str(data.get("root_run_id") or parent or "")
    return parent, root


@dataclass(frozen=True)
class HarnessSessionRecord:
    """Durable metadata for a harness session."""

    session_id: str
    harness: str
    flavor: str
    created_at: float
    updated_at: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "harness": self.harness,
            "flavor": self.flavor,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HarnessSessionRecord":
        return cls(
            session_id=str(data["session_id"]),
            harness=str(data["harness"]),
            flavor=str(data["flavor"]),
            created_at=float(data["created_at"]),
            updated_at=float(data["updated_at"]),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(frozen=True)
class HarnessInputRecord:
    """One durable prompt admitted to a harness session inbox."""

    input_id: str
    session_id: str
    prompt: str
    delivery: str
    status: str
    created_at: float
    updated_at: float
    run_id: str = ""
    error: str = ""
    owner_id: str = ""
    lease_expires_at: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_id": self.input_id,
            "session_id": self.session_id,
            "prompt": self.prompt,
            "delivery": self.delivery,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "run_id": self.run_id,
            "error": self.error,
            "owner_id": self.owner_id,
            "lease_expires_at": self.lease_expires_at,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HarnessInputRecord":
        return cls(
            input_id=str(data["input_id"]),
            session_id=str(data["session_id"]),
            prompt=str(data["prompt"]),
            delivery=str(data.get("delivery") or "queue"),
            status=str(data.get("status") or "pending"),
            created_at=float(data["created_at"]),
            updated_at=float(data["updated_at"]),
            run_id=str(data.get("run_id") or ""),
            error=str(data.get("error") or ""),
            owner_id=str(data.get("owner_id") or ""),
            lease_expires_at=(
                float(data["lease_expires_at"])
                if data.get("lease_expires_at") is not None
                else None
            ),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(frozen=True)
class HarnessRunRecord:
    """Durable metadata and event log for one harness prompt run."""

    run_id: str
    session_id: str
    harness: str
    flavor: str
    provider: str
    model: str
    runtime: str
    status: str
    started_at: float
    ended_at: float | None = None
    parent_run_id: str = ""
    root_run_id: str = ""
    prompt_preview: str = ""
    events: tuple[HarnessEvent, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "session_id": self.session_id,
            "harness": self.harness,
            "flavor": self.flavor,
            "provider": self.provider,
            "model": self.model,
            "runtime": self.runtime,
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "parent_run_id": self.parent_run_id,
            "root_run_id": self.root_run_id,
            "prompt_preview": self.prompt_preview,
            "events": [event.to_dict() for event in self.events],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HarnessRunRecord":
        return cls(
            run_id=str(data["run_id"]),
            session_id=str(data["session_id"]),
            harness=str(data["harness"]),
            flavor=str(data["flavor"]),
            provider=str(data.get("provider") or ""),
            model=str(data.get("model") or ""),
            runtime=str(data.get("runtime") or ""),
            status=str(data.get("status") or "running"),
            started_at=float(data["started_at"]),
            ended_at=float(data["ended_at"]) if data.get("ended_at") is not None else None,
            parent_run_id=str(data.get("parent_run_id") or ""),
            root_run_id=str(data.get("root_run_id") or ""),
            prompt_preview=str(data.get("prompt_preview") or ""),
            events=tuple(_event_from_dict(item) for item in data.get("events", [])),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(frozen=True)
class HarnessGraphNode:
    """One normalized node in a harness run event graph."""

    node_id: str
    run_id: str
    type: str
    label: str
    timestamp: float
    event_index: int
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "run_id": self.run_id,
            "type": self.type,
            "label": self.label,
            "timestamp": self.timestamp,
            "event_index": self.event_index,
            "data": dict(self.data),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HarnessGraphNode":
        return cls(
            node_id=str(data["node_id"]),
            run_id=str(data["run_id"]),
            type=str(data["type"]),
            label=str(data["label"]),
            timestamp=float(data["timestamp"]),
            event_index=int(data["event_index"]),
            data=dict(data.get("data") or {}),
        )


@dataclass(frozen=True)
class HarnessGraphEdge:
    """Directed relationship between two harness graph nodes."""

    source: str
    target: str
    type: str = "next"
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "type": self.type,
            "data": dict(self.data),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HarnessGraphEdge":
        return cls(
            source=str(data["source"]),
            target=str(data["target"]),
            type=str(data.get("type") or "next"),
            data=dict(data.get("data") or {}),
        )


@dataclass(frozen=True)
class HarnessEventGraph:
    """Persisted graph view of one harness run."""

    run_id: str
    nodes: tuple[HarnessGraphNode, ...] = ()
    edges: tuple[HarnessGraphEdge, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
        }


class MemoryHarnessStore:
    """In-memory harness store for ephemeral runs."""

    def __init__(self) -> None:
        self._sessions: dict[str, HarnessSessionRecord] = {}
        self._runs: dict[str, HarnessRunRecord] = {}
        self._graphs: dict[str, HarnessEventGraph] = {}
        self._inputs: dict[str, HarnessInputRecord] = {}

    def open_session(
        self,
        session_id: str,
        spec: HarnessSpec,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessSessionRecord:
        now = time.time()
        existing = self.get_session(session_id)
        created_at = existing.created_at if existing else now
        merged_metadata = dict(existing.metadata if existing else {})
        merged_metadata.update(metadata or {})
        record = HarnessSessionRecord(
            session_id=session_id,
            harness=spec.name,
            flavor=spec.flavor.value,
            created_at=created_at,
            updated_at=now,
            metadata=merged_metadata,
        )
        self._sessions[session_id] = record
        return record

    def get_session(self, session_id: str) -> HarnessSessionRecord | None:
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[HarnessSessionRecord]:
        records = list(self._sessions.values())
        records.sort(key=lambda item: item.updated_at, reverse=True)
        return records

    def admit_input(
        self,
        *,
        session_id: str,
        prompt: str,
        delivery: str = "queue",
        input_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessInputRecord:
        input_id = input_id or generate_input_id()
        if input_id in self._inputs:
            existing = self._inputs[input_id]
            if existing.session_id == session_id and existing.prompt == prompt:
                return existing
            raise ValueError(f"Harness input id already exists with different content: {input_id}")
        now = time.time()
        record = HarnessInputRecord(
            input_id=input_id,
            session_id=session_id,
            prompt=prompt,
            delivery=delivery,
            status="pending",
            created_at=now,
            updated_at=now,
            metadata=dict(metadata or {}),
        )
        self._inputs[input_id] = record
        return record

    def list_inputs(
        self,
        *,
        session_id: str | None = None,
        status: str | None = None,
    ) -> list[HarnessInputRecord]:
        records = [
            record
            for record in self._inputs.values()
            if (session_id is None or record.session_id == session_id)
            and (status is None or record.status == status)
        ]
        records.sort(key=lambda item: item.created_at)
        return records

    def claim_next_input(
        self,
        *,
        session_id: str,
        owner_id: str = "",
        lease_seconds: int = 300,
    ) -> HarnessInputRecord | None:
        pending = [
            item
            for item in self.list_inputs(session_id=session_id, status="pending")
            if item.delivery != "admit-only"
        ]
        if not pending:
            return None
        record = pending[0]
        updated = HarnessInputRecord(
            **{
                **record.__dict__,
                "status": "running",
                "owner_id": owner_id,
                "lease_expires_at": _lease_expires_at(lease_seconds),
                "updated_at": time.time(),
            }
        )
        self._inputs[record.input_id] = updated
        return updated

    def mark_input_done(
        self,
        input_id: str,
        *,
        run_id: str = "",
        owner_id: str = "",
    ) -> HarnessInputRecord:
        return self._update_input(
            input_id, status="done", run_id=run_id, error="", owner_id=owner_id
        )

    def mark_input_failed(
        self,
        input_id: str,
        *,
        error: str,
        run_id: str = "",
        owner_id: str = "",
    ) -> HarnessInputRecord:
        return self._update_input(
            input_id, status="failed", run_id=run_id, error=error, owner_id=owner_id
        )

    def renew_input_lease(
        self,
        input_id: str,
        *,
        owner_id: str,
        lease_seconds: int = 300,
    ) -> HarnessInputRecord:
        record = self._inputs.get(input_id)
        if record is None:
            raise KeyError(f"Unknown harness input: {input_id}")
        _assert_input_owner(record, owner_id)
        if record.status != "running":
            raise ValueError(f"Harness input {input_id} is not running")
        updated = HarnessInputRecord(
            **{
                **record.__dict__,
                "lease_expires_at": _lease_expires_at(lease_seconds),
                "updated_at": time.time(),
            }
        )
        self._inputs[input_id] = updated
        return updated

    def recover_stale_inputs(
        self,
        *,
        session_id: str | None = None,
        stale_after_seconds: int = 300,
    ) -> list[HarnessInputRecord]:
        cutoff = time.time() - max(0, stale_after_seconds)
        recovered: list[HarnessInputRecord] = []
        for record in self.list_inputs(session_id=session_id, status="running"):
            stale_by_update = record.updated_at <= cutoff
            stale_by_lease = (
                record.lease_expires_at is not None and record.lease_expires_at <= time.time()
            )
            if not stale_by_update and not stale_by_lease:
                continue
            updated = HarnessInputRecord(
                **{
                    **record.__dict__,
                    "status": "pending",
                    "owner_id": "",
                    "lease_expires_at": None,
                    "updated_at": time.time(),
                    "metadata": {
                        **record.metadata,
                        "recovered_from_owner": record.owner_id,
                    },
                }
            )
            self._inputs[record.input_id] = updated
            recovered.append(updated)
        return recovered

    def _update_input(
        self,
        input_id: str,
        *,
        status: str,
        run_id: str,
        error: str,
        owner_id: str = "",
    ) -> HarnessInputRecord:
        record = self._inputs.get(input_id)
        if record is None:
            raise KeyError(f"Unknown harness input: {input_id}")
        _assert_input_owner(record, owner_id)
        updated = HarnessInputRecord(
            **{
                **record.__dict__,
                "status": status,
                "run_id": run_id,
                "error": error,
                "owner_id": "",
                "lease_expires_at": None,
                "updated_at": time.time(),
            }
        )
        self._inputs[input_id] = updated
        return updated

    def start_run(
        self,
        *,
        session_id: str,
        spec: HarnessSpec,
        provider: str,
        model: str,
        runtime: str,
        prompt: str,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        parent_run_id, root_run_id = _run_lineage(metadata)
        record = HarnessRunRecord(
            run_id=generate_run_id(),
            session_id=session_id,
            harness=spec.name,
            flavor=spec.flavor.value,
            provider=provider,
            model=model,
            runtime=runtime,
            status="running",
            started_at=time.time(),
            parent_run_id=parent_run_id,
            root_run_id=root_run_id,
            prompt_preview=_stored_prompt_preview(spec, prompt),
            metadata=_run_metadata_with_prompt(spec, prompt, metadata),
        )
        self._runs[record.run_id] = record
        self._graphs[record.run_id] = HarnessEventGraph(run_id=record.run_id)
        return record

    def append_event(self, run_id: str, event: HarnessEvent) -> HarnessRunRecord:
        record = self._require_run(run_id)
        event_index = len(record.events)
        event = _event_for_store(record, event, event_index)
        node = _graph_node_from_event(run_id, event_index, event)
        graph = self.get_event_graph(run_id)
        edges = list(graph.edges)
        if graph.nodes:
            edges.append(
                HarnessGraphEdge(
                    source=graph.nodes[-1].node_id,
                    target=node.node_id,
                    type=_edge_type(graph.nodes[-1], node),
                )
            )
        updated = HarnessRunRecord(
            **{
                **record.__dict__,
                "events": (*record.events, event),
            }
        )
        self._runs[run_id] = updated
        self._graphs[run_id] = HarnessEventGraph(
            run_id=run_id,
            nodes=(*graph.nodes, node),
            edges=tuple(edges),
        )
        return updated

    def end_run(
        self,
        run_id: str,
        *,
        status: str,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        record = self._require_run(run_id)
        merged_metadata = dict(record.metadata)
        merged_metadata.update(metadata or {})
        updated = HarnessRunRecord(
            **{
                **record.__dict__,
                "status": status,
                "ended_at": time.time(),
                "metadata": merged_metadata,
            }
        )
        self._runs[run_id] = updated
        return updated

    def get_run(self, run_id: str) -> HarnessRunRecord | None:
        return self._runs.get(run_id)

    def list_runs(self, *, session_id: str | None = None) -> list[HarnessRunRecord]:
        records = [
            record
            for record in self._runs.values()
            if session_id is None or record.session_id == session_id
        ]
        records.sort(key=lambda item: item.started_at, reverse=True)
        return records

    def get_events(self, run_id: str, *, after: int = 0) -> list[HarnessEvent]:
        record = self._require_run(run_id)
        return list(record.events[after:])

    def get_event_graph(self, run_id: str) -> HarnessEventGraph:
        self._require_run(run_id)
        return self._graphs.get(run_id) or HarnessEventGraph(run_id=run_id)

    def fork_run(
        self,
        run_id: str,
        *,
        after: int | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        source = self._require_run(run_id)
        fork_session_id = session_id or f"{source.session_id}-fork"
        fork = HarnessRunRecord(
            run_id=generate_run_id(),
            session_id=fork_session_id,
            harness=source.harness,
            flavor=source.flavor,
            provider=source.provider,
            model=source.model,
            runtime=source.runtime,
            status="forked",
            started_at=time.time(),
            prompt_preview=source.prompt_preview,
            metadata={
                **source.metadata,
                "fork_of": source.run_id,
                "fork_after": after,
                "parent_run_id": source.run_id,
                "root_run_id": source.root_run_id or source.run_id,
                **(metadata or {}),
            },
        )
        self._runs[fork.run_id] = fork
        self._graphs[fork.run_id] = HarnessEventGraph(run_id=fork.run_id)
        limit = len(source.events) if after is None else max(0, min(after + 1, len(source.events)))
        for event in source.events[:limit]:
            self.append_event(
                fork.run_id,
                HarnessEvent(
                    type=event.type,
                    data=dict(event.data),
                    timestamp=event.timestamp,
                    session_id=fork_session_id,
                    run_id=fork.run_id,
                ),
            )
        return self._require_run(fork.run_id)

    def _require_run(self, run_id: str) -> HarnessRunRecord:
        record = self.get_run(run_id)
        if record is None:
            raise KeyError(f"Unknown harness run: {run_id}")
        return record


class FileHarnessStore:
    """File-backed harness store.

    The store writes small JSON records under ``.superqode/harness`` by default.
    It is intentionally separate from the existing agent conversation JSONL
    store while the v2 kernel is introduced.
    """

    def __init__(self, root: str | Path = ".superqode/harness", *, create: bool = True) -> None:
        self.root = Path(root)
        self.sessions_dir = self.root / "sessions"
        self.runs_dir = self.root / "runs"
        self.inputs_dir = self.root / "inputs"
        if create:
            self.sessions_dir.mkdir(parents=True, exist_ok=True)
            self.runs_dir.mkdir(parents=True, exist_ok=True)
            self.inputs_dir.mkdir(parents=True, exist_ok=True)

    def open_session(
        self,
        session_id: str,
        spec: HarnessSpec,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessSessionRecord:
        """Create or update a harness session record."""
        path = self._session_path(session_id)
        now = time.time()
        existing = self.get_session(session_id)
        created_at = existing.created_at if existing else now
        merged_metadata = dict(existing.metadata if existing else {})
        merged_metadata.update(metadata or {})
        record = HarnessSessionRecord(
            session_id=session_id,
            harness=spec.name,
            flavor=spec.flavor.value,
            created_at=created_at,
            updated_at=now,
            metadata=merged_metadata,
        )
        self._write_json(path, record.to_dict())
        return record

    def get_session(self, session_id: str) -> HarnessSessionRecord | None:
        path = self._session_path(session_id)
        if not path.exists():
            return None
        return HarnessSessionRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def list_sessions(self) -> list[HarnessSessionRecord]:
        records: list[HarnessSessionRecord] = []
        for path in self.sessions_dir.glob("*.json"):
            try:
                records.append(
                    HarnessSessionRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
                )
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
        records.sort(key=lambda item: item.updated_at, reverse=True)
        return records

    def admit_input(
        self,
        *,
        session_id: str,
        prompt: str,
        delivery: str = "queue",
        input_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessInputRecord:
        input_id = input_id or generate_input_id()
        path = self._input_path(input_id)
        if path.exists():
            existing = HarnessInputRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
            if existing.session_id == session_id and existing.prompt == prompt:
                return existing
            raise ValueError(f"Harness input id already exists with different content: {input_id}")
        now = time.time()
        record = HarnessInputRecord(
            input_id=input_id,
            session_id=session_id,
            prompt=prompt,
            delivery=delivery,
            status="pending",
            created_at=now,
            updated_at=now,
            metadata=dict(metadata or {}),
        )
        self._write_json(path, record.to_dict())
        return record

    def list_inputs(
        self,
        *,
        session_id: str | None = None,
        status: str | None = None,
    ) -> list[HarnessInputRecord]:
        records: list[HarnessInputRecord] = []
        for path in self.inputs_dir.glob("*.json"):
            try:
                record = HarnessInputRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
            if session_id is not None and record.session_id != session_id:
                continue
            if status is not None and record.status != status:
                continue
            records.append(record)
        records.sort(key=lambda item: item.created_at)
        return records

    def claim_next_input(
        self,
        *,
        session_id: str,
        owner_id: str = "",
        lease_seconds: int = 300,
    ) -> HarnessInputRecord | None:
        pending = [
            item
            for item in self.list_inputs(session_id=session_id, status="pending")
            if item.delivery != "admit-only"
        ]
        if not pending:
            return None
        return self._update_input(
            pending[0].input_id,
            status="running",
            run_id="",
            error="",
            claim_owner_id=owner_id,
            lease_seconds=lease_seconds,
        )

    def mark_input_done(
        self,
        input_id: str,
        *,
        run_id: str = "",
        owner_id: str = "",
    ) -> HarnessInputRecord:
        return self._update_input(
            input_id, status="done", run_id=run_id, error="", owner_id=owner_id
        )

    def mark_input_failed(
        self,
        input_id: str,
        *,
        error: str,
        run_id: str = "",
        owner_id: str = "",
    ) -> HarnessInputRecord:
        return self._update_input(
            input_id, status="failed", run_id=run_id, error=error, owner_id=owner_id
        )

    def renew_input_lease(
        self,
        input_id: str,
        *,
        owner_id: str,
        lease_seconds: int = 300,
    ) -> HarnessInputRecord:
        path = self._input_path(input_id)
        if not path.exists():
            raise KeyError(f"Unknown harness input: {input_id}")
        record = HarnessInputRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
        _assert_input_owner(record, owner_id)
        if record.status != "running":
            raise ValueError(f"Harness input {input_id} is not running")
        updated = HarnessInputRecord(
            **{
                **record.__dict__,
                "lease_expires_at": _lease_expires_at(lease_seconds),
                "updated_at": time.time(),
            }
        )
        self._write_json(path, updated.to_dict())
        return updated

    def recover_stale_inputs(
        self,
        *,
        session_id: str | None = None,
        stale_after_seconds: int = 300,
    ) -> list[HarnessInputRecord]:
        cutoff = time.time() - max(0, stale_after_seconds)
        recovered: list[HarnessInputRecord] = []
        for record in self.list_inputs(session_id=session_id, status="running"):
            stale_by_update = record.updated_at <= cutoff
            stale_by_lease = (
                record.lease_expires_at is not None and record.lease_expires_at <= time.time()
            )
            if not stale_by_update and not stale_by_lease:
                continue
            recovered.append(
                self._update_input(
                    record.input_id,
                    status="pending",
                    run_id=record.run_id,
                    error="",
                    recover=True,
                )
            )
        return recovered

    def _update_input(
        self,
        input_id: str,
        *,
        status: str,
        run_id: str,
        error: str,
        owner_id: str = "",
        claim_owner_id: str = "",
        lease_seconds: int = 300,
        recover: bool = False,
    ) -> HarnessInputRecord:
        path = self._input_path(input_id)
        if not path.exists():
            raise KeyError(f"Unknown harness input: {input_id}")
        record = HarnessInputRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
        if not claim_owner_id and not recover:
            _assert_input_owner(record, owner_id)
        updated = HarnessInputRecord(
            **{
                **record.__dict__,
                "status": status,
                "run_id": run_id or record.run_id,
                "error": error,
                "owner_id": "" if status in {"done", "failed"} or recover else claim_owner_id,
                "lease_expires_at": (
                    None
                    if status in {"done", "failed"} or recover
                    else _lease_expires_at(lease_seconds)
                ),
                "updated_at": time.time(),
                "metadata": (
                    {**record.metadata, "recovered_from_owner": record.owner_id}
                    if recover
                    else record.metadata
                ),
            }
        )
        self._write_json(path, updated.to_dict())
        return updated

    def start_run(
        self,
        *,
        session_id: str,
        spec: HarnessSpec,
        provider: str,
        model: str,
        runtime: str,
        prompt: str,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        run_id = generate_run_id()
        parent_run_id, root_run_id = _run_lineage(metadata)
        record = HarnessRunRecord(
            run_id=run_id,
            session_id=session_id,
            harness=spec.name,
            flavor=spec.flavor.value,
            provider=provider,
            model=model,
            runtime=runtime,
            status="running",
            started_at=time.time(),
            parent_run_id=parent_run_id,
            root_run_id=root_run_id,
            prompt_preview=_stored_prompt_preview(spec, prompt),
            metadata=_run_metadata_with_prompt(spec, prompt, metadata),
        )
        self._write_json(self._run_path(run_id), record.to_dict())
        return record

    def append_event(self, run_id: str, event: HarnessEvent) -> HarnessRunRecord:
        record = self._require_run(run_id)
        event_index = len(record.events)
        event = _event_for_store(record, event, event_index)
        node = _graph_node_from_event(run_id, event_index, event)
        graph = self.get_event_graph(run_id)
        edges = list(graph.edges)
        if graph.nodes:
            edges.append(
                HarnessGraphEdge(
                    source=graph.nodes[-1].node_id,
                    target=node.node_id,
                    type=_edge_type(graph.nodes[-1], node),
                )
            )
        updated = HarnessRunRecord(
            **{
                **record.__dict__,
                "events": (*record.events, event),
            }
        )
        data = updated.to_dict()
        data["graph"] = HarnessEventGraph(
            run_id=run_id,
            nodes=(*graph.nodes, node),
            edges=tuple(edges),
        ).to_dict()
        self._write_json(self._run_path(run_id), data)
        return updated

    def end_run(
        self,
        run_id: str,
        *,
        status: str,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        record = self._require_run(run_id)
        merged_metadata = dict(record.metadata)
        merged_metadata.update(metadata or {})
        updated = HarnessRunRecord(
            **{
                **record.__dict__,
                "status": status,
                "ended_at": time.time(),
                "metadata": merged_metadata,
            }
        )
        self._write_json(self._run_path(run_id), updated.to_dict())
        return updated

    def get_run(self, run_id: str) -> HarnessRunRecord | None:
        path = self._run_path(run_id)
        if not path.exists():
            return None
        return HarnessRunRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def list_runs(self, *, session_id: str | None = None) -> list[HarnessRunRecord]:
        records: list[HarnessRunRecord] = []
        for path in self.runs_dir.glob("*.json"):
            try:
                record = HarnessRunRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
            if session_id is None or record.session_id == session_id:
                records.append(record)
        records.sort(key=lambda item: item.started_at, reverse=True)
        return records

    def get_events(self, run_id: str, *, after: int = 0) -> list[HarnessEvent]:
        record = self._require_run(run_id)
        return list(record.events[after:])

    def get_event_graph(self, run_id: str) -> HarnessEventGraph:
        record = self._require_run(run_id)
        path = self._run_path(run_id)
        data = json.loads(path.read_text(encoding="utf-8"))
        graph_data = data.get("graph")
        if isinstance(graph_data, dict):
            return HarnessEventGraph(
                run_id=run_id,
                nodes=tuple(
                    HarnessGraphNode.from_dict(item) for item in graph_data.get("nodes", [])
                ),
                edges=tuple(
                    HarnessGraphEdge.from_dict(item) for item in graph_data.get("edges", [])
                ),
            )
        return _graph_from_events(run_id, record.events)

    def fork_run(
        self,
        run_id: str,
        *,
        after: int | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        source = self._require_run(run_id)
        fork_session_id = session_id or f"{source.session_id}-fork"
        fork = HarnessRunRecord(
            run_id=generate_run_id(),
            session_id=fork_session_id,
            harness=source.harness,
            flavor=source.flavor,
            provider=source.provider,
            model=source.model,
            runtime=source.runtime,
            status="forked",
            started_at=time.time(),
            prompt_preview=source.prompt_preview,
            metadata={
                **source.metadata,
                "fork_of": source.run_id,
                "fork_after": after,
                "parent_run_id": source.run_id,
                "root_run_id": source.root_run_id or source.run_id,
                **(metadata or {}),
            },
        )
        self._write_json(self._run_path(fork.run_id), fork.to_dict())
        limit = len(source.events) if after is None else max(0, min(after + 1, len(source.events)))
        for event in source.events[:limit]:
            self.append_event(
                fork.run_id,
                HarnessEvent(
                    type=event.type,
                    data=dict(event.data),
                    timestamp=event.timestamp,
                    session_id=fork_session_id,
                    run_id=fork.run_id,
                ),
            )
        return self._require_run(fork.run_id)

    def _require_run(self, run_id: str) -> HarnessRunRecord:
        record = self.get_run(run_id)
        if record is None:
            raise KeyError(f"Unknown harness run: {run_id}")
        return record

    def _session_path(self, session_id: str) -> Path:
        return self.sessions_dir / f"{_safe_id(session_id)}.json"

    def _run_path(self, run_id: str) -> Path:
        return self.runs_dir / f"{_safe_id(run_id)}.json"

    def _input_path(self, input_id: str) -> Path:
        return self.inputs_dir / f"{_safe_id(input_id)}.json"

    def _write_json(self, path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(path)


class SQLiteHarnessStore:
    """SQLite-backed harness store for indexed run/session history."""

    def __init__(self, path: str | Path = ".superqode/harness/store.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def open_session(
        self,
        session_id: str,
        spec: HarnessSpec,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessSessionRecord:
        now = time.time()
        existing = self.get_session(session_id)
        created_at = existing.created_at if existing else now
        merged_metadata = dict(existing.metadata if existing else {})
        merged_metadata.update(metadata or {})
        record = HarnessSessionRecord(
            session_id=session_id,
            harness=spec.name,
            flavor=spec.flavor.value,
            created_at=created_at,
            updated_at=now,
            metadata=merged_metadata,
        )
        with self._connect() as conn:
            conn.execute(
                """
                insert into sessions(session_id, harness, flavor, created_at, updated_at, metadata)
                values (?, ?, ?, ?, ?, ?)
                on conflict(session_id) do update set
                    harness=excluded.harness,
                    flavor=excluded.flavor,
                    updated_at=excluded.updated_at,
                    metadata=excluded.metadata
                """,
                (
                    record.session_id,
                    record.harness,
                    record.flavor,
                    record.created_at,
                    record.updated_at,
                    json.dumps(record.metadata, sort_keys=True),
                ),
            )
        return record

    def get_session(self, session_id: str) -> HarnessSessionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "select * from sessions where session_id = ?",
                (session_id,),
            ).fetchone()
        return _session_from_row(row) if row else None

    def list_sessions(self) -> list[HarnessSessionRecord]:
        with self._connect() as conn:
            rows = conn.execute("select * from sessions order by updated_at desc").fetchall()
        return [_session_from_row(row) for row in rows]

    def admit_input(
        self,
        *,
        session_id: str,
        prompt: str,
        delivery: str = "queue",
        input_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessInputRecord:
        input_id = input_id or generate_input_id()
        existing = self.get_input(input_id)
        if existing is not None:
            if existing.session_id == session_id and existing.prompt == prompt:
                return existing
            raise ValueError(f"Harness input id already exists with different content: {input_id}")
        now = time.time()
        record = HarnessInputRecord(
            input_id=input_id,
            session_id=session_id,
            prompt=prompt,
            delivery=delivery,
            status="pending",
            created_at=now,
            updated_at=now,
            metadata=dict(metadata or {}),
        )
        with self._connect() as conn:
            conn.execute(
                """
                insert into inputs(
                    input_id, session_id, prompt, delivery, status, created_at,
                    updated_at, run_id, error, owner_id, lease_expires_at, metadata
                )
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.input_id,
                    record.session_id,
                    record.prompt,
                    record.delivery,
                    record.status,
                    record.created_at,
                    record.updated_at,
                    record.run_id,
                    record.error,
                    record.owner_id,
                    record.lease_expires_at,
                    json.dumps(record.metadata, sort_keys=True),
                ),
            )
        return record

    def get_input(self, input_id: str) -> HarnessInputRecord | None:
        with self._connect() as conn:
            row = conn.execute("select * from inputs where input_id = ?", (input_id,)).fetchone()
        return _input_from_row(row) if row else None

    def list_inputs(
        self,
        *,
        session_id: str | None = None,
        status: str | None = None,
    ) -> list[HarnessInputRecord]:
        where = []
        params: list[str] = []
        if session_id is not None:
            where.append("session_id = ?")
            params.append(session_id)
        if status is not None:
            where.append("status = ?")
            params.append(status)
        clause = f"where {' and '.join(where)}" if where else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"select * from inputs {clause} order by created_at asc",  # noqa: S608
                params,
            ).fetchall()
        return [_input_from_row(row) for row in rows]

    def claim_next_input(
        self,
        *,
        session_id: str,
        owner_id: str = "",
        lease_seconds: int = 300,
    ) -> HarnessInputRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                select * from inputs
                where session_id = ? and status = 'pending' and delivery != 'admit-only'
                order by created_at asc
                limit 1
                """,
                (session_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                """
                update inputs
                set status = ?, owner_id = ?, lease_expires_at = ?, updated_at = ?
                where input_id = ?
                """,
                (
                    "running",
                    owner_id,
                    _lease_expires_at(lease_seconds),
                    time.time(),
                    row["input_id"],
                ),
            )
        return self.get_input(row["input_id"])

    def mark_input_done(
        self,
        input_id: str,
        *,
        run_id: str = "",
        owner_id: str = "",
    ) -> HarnessInputRecord:
        return self._update_input(
            input_id, status="done", run_id=run_id, error="", owner_id=owner_id
        )

    def mark_input_failed(
        self,
        input_id: str,
        *,
        error: str,
        run_id: str = "",
        owner_id: str = "",
    ) -> HarnessInputRecord:
        return self._update_input(
            input_id, status="failed", run_id=run_id, error=error, owner_id=owner_id
        )

    def renew_input_lease(
        self,
        input_id: str,
        *,
        owner_id: str,
        lease_seconds: int = 300,
    ) -> HarnessInputRecord:
        existing = self.get_input(input_id)
        if existing is None:
            raise KeyError(f"Unknown harness input: {input_id}")
        _assert_input_owner(existing, owner_id)
        if existing.status != "running":
            raise ValueError(f"Harness input {input_id} is not running")
        with self._connect() as conn:
            conn.execute(
                """
                update inputs
                set lease_expires_at = ?, updated_at = ?
                where input_id = ?
                """,
                (_lease_expires_at(lease_seconds), time.time(), input_id),
            )
        updated = self.get_input(input_id)
        if updated is None:
            raise KeyError(f"Unknown harness input: {input_id}")
        return updated

    def recover_stale_inputs(
        self,
        *,
        session_id: str | None = None,
        stale_after_seconds: int = 300,
    ) -> list[HarnessInputRecord]:
        cutoff = time.time() - max(0, stale_after_seconds)
        now = time.time()
        where = ["status = 'running'"]
        params: list[str] = []
        if session_id is not None:
            where.append("session_id = ?")
            params.append(session_id)
        clause = " and ".join(where)
        recovered: list[HarnessInputRecord] = []
        with self._connect() as conn:
            rows = conn.execute(
                f"select * from inputs where {clause} order by created_at asc",  # noqa: S608
                params,
            ).fetchall()
            for row in rows:
                record = _input_from_row(row)
                stale_by_update = record.updated_at <= cutoff
                stale_by_lease = (
                    record.lease_expires_at is not None and record.lease_expires_at <= now
                )
                if not stale_by_update and not stale_by_lease:
                    continue
                metadata = {**record.metadata, "recovered_from_owner": record.owner_id}
                conn.execute(
                    """
                    update inputs
                    set status = ?, error = ?, owner_id = ?, lease_expires_at = ?,
                        updated_at = ?, metadata = ?
                    where input_id = ?
                    """,
                    (
                        "pending",
                        "",
                        "",
                        None,
                        time.time(),
                        json.dumps(metadata, sort_keys=True),
                        record.input_id,
                    ),
                )
                recovered.append(
                    HarnessInputRecord(
                        **{
                            **record.__dict__,
                            "status": "pending",
                            "error": "",
                            "owner_id": "",
                            "lease_expires_at": None,
                            "updated_at": time.time(),
                            "metadata": metadata,
                        }
                    )
                )
        return recovered

    def _update_input(
        self,
        input_id: str,
        *,
        status: str,
        run_id: str,
        error: str,
        owner_id: str = "",
    ) -> HarnessInputRecord:
        existing = self.get_input(input_id)
        if existing is None:
            raise KeyError(f"Unknown harness input: {input_id}")
        _assert_input_owner(existing, owner_id)
        with self._connect() as conn:
            conn.execute(
                """
                update inputs
                set status = ?, run_id = ?, error = ?, owner_id = ?, lease_expires_at = ?,
                    updated_at = ?
                where input_id = ?
                """,
                (status, run_id or existing.run_id, error, "", None, time.time(), input_id),
            )
        updated = self.get_input(input_id)
        if updated is None:
            raise KeyError(f"Unknown harness input: {input_id}")
        return updated

    def start_run(
        self,
        *,
        session_id: str,
        spec: HarnessSpec,
        provider: str,
        model: str,
        runtime: str,
        prompt: str,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        parent_run_id, root_run_id = _run_lineage(metadata)
        record = HarnessRunRecord(
            run_id=generate_run_id(),
            session_id=session_id,
            harness=spec.name,
            flavor=spec.flavor.value,
            provider=provider,
            model=model,
            runtime=runtime,
            status="running",
            started_at=time.time(),
            parent_run_id=parent_run_id,
            root_run_id=root_run_id,
            prompt_preview=_stored_prompt_preview(spec, prompt),
            metadata=_run_metadata_with_prompt(spec, prompt, metadata),
        )
        with self._connect() as conn:
            conn.execute(
                """
                insert into runs(
                    run_id, session_id, harness, flavor, provider, model, runtime, status,
                    started_at, ended_at, parent_run_id, root_run_id, prompt_preview, metadata
                )
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.run_id,
                    record.session_id,
                    record.harness,
                    record.flavor,
                    record.provider,
                    record.model,
                    record.runtime,
                    record.status,
                    record.started_at,
                    record.ended_at,
                    record.parent_run_id,
                    record.root_run_id,
                    record.prompt_preview,
                    json.dumps(record.metadata, sort_keys=True),
                ),
            )
        return record

    def append_event(self, run_id: str, event: HarnessEvent) -> HarnessRunRecord:
        record = self._require_run(run_id)
        with self._connect() as conn:
            row = conn.execute(
                "select coalesce(max(position), -1) + 1 as position from events where run_id = ?",
                (run_id,),
            ).fetchone()
            position = int(row["position"])
            event = _event_for_store(record, event, position)
            node = _graph_node_from_event(run_id, position, event)
            previous = conn.execute(
                """
                select node_id, type, label, timestamp, event_index, data
                from graph_nodes where run_id = ? order by event_index desc limit 1
                """,
                (run_id,),
            ).fetchone()
            conn.execute(
                """
                insert into events(
                    run_id, position, type, timestamp, session_id, data,
                    protocol_version, event_id, sequence, harness_id, parent_event_id
                )
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    position,
                    event.type,
                    event.timestamp,
                    event.session_id,
                    json.dumps(event.data, sort_keys=True),
                    event.protocol_version,
                    event.event_id,
                    event.sequence,
                    event.harness_id,
                    event.parent_event_id,
                ),
            )
            conn.execute(
                """
                insert into graph_nodes(
                    node_id, run_id, type, label, timestamp, event_index, data
                )
                values (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node.node_id,
                    node.run_id,
                    node.type,
                    node.label,
                    node.timestamp,
                    node.event_index,
                    json.dumps(node.data, sort_keys=True),
                ),
            )
            if previous is not None:
                previous_node = _graph_node_from_row(previous, run_id=run_id)
                conn.execute(
                    """
                    insert into graph_edges(source, target, type, data)
                    values (?, ?, ?, ?)
                    """,
                    (
                        previous_node.node_id,
                        node.node_id,
                        _edge_type(previous_node, node),
                        "{}",
                    ),
                )
        return self._require_run(run_id)

    def end_run(
        self,
        run_id: str,
        *,
        status: str,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        record = self._require_run(run_id)
        merged_metadata = dict(record.metadata)
        merged_metadata.update(metadata or {})
        with self._connect() as conn:
            conn.execute(
                "update runs set status = ?, ended_at = ?, metadata = ? where run_id = ?",
                (status, time.time(), json.dumps(merged_metadata, sort_keys=True), run_id),
            )
        return self._require_run(run_id)

    def get_run(self, run_id: str) -> HarnessRunRecord | None:
        with self._connect() as conn:
            row = conn.execute("select * from runs where run_id = ?", (run_id,)).fetchone()
        return self._run_from_row(row) if row else None

    def list_runs(self, *, session_id: str | None = None) -> list[HarnessRunRecord]:
        with self._connect() as conn:
            if session_id is None:
                rows = conn.execute("select * from runs order by started_at desc").fetchall()
            else:
                rows = conn.execute(
                    "select * from runs where session_id = ? order by started_at desc",
                    (session_id,),
                ).fetchall()
        return [self._run_from_row(row) for row in rows]

    def get_events(self, run_id: str, *, after: int = 0) -> list[HarnessEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                "select * from events where run_id = ? and position >= ? order by position",
                (run_id, after),
            ).fetchall()
        return [_event_from_row(row) for row in rows]

    def get_event_graph(self, run_id: str) -> HarnessEventGraph:
        self._require_run(run_id)
        with self._connect() as conn:
            node_rows = conn.execute(
                "select * from graph_nodes where run_id = ? order by event_index",
                (run_id,),
            ).fetchall()
            edge_rows = conn.execute(
                """
                select graph_edges.*
                from graph_edges
                join graph_nodes on graph_nodes.node_id = graph_edges.source
                where graph_nodes.run_id = ?
                order by graph_nodes.event_index
                """,
                (run_id,),
            ).fetchall()
        if not node_rows:
            return _graph_from_events(run_id, self.get_events(run_id))
        return HarnessEventGraph(
            run_id=run_id,
            nodes=tuple(_graph_node_from_row(row) for row in node_rows),
            edges=tuple(_graph_edge_from_row(row) for row in edge_rows),
        )

    def fork_run(
        self,
        run_id: str,
        *,
        after: int | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> HarnessRunRecord:
        source = self._require_run(run_id)
        fork_session_id = session_id or f"{source.session_id}-fork"
        fork_metadata = {
            **source.metadata,
            "fork_of": source.run_id,
            "fork_after": after,
            "parent_run_id": source.run_id,
            "root_run_id": source.root_run_id or source.run_id,
            **(metadata or {}),
        }
        spec = HarnessSpec(name=source.harness)
        fork = self.start_run(
            session_id=fork_session_id,
            spec=spec,
            provider=source.provider,
            model=source.model,
            runtime=source.runtime,
            prompt=source.prompt_preview,
            metadata=fork_metadata,
        )
        with self._connect() as conn:
            conn.execute(
                "update runs set flavor = ?, status = ? where run_id = ?",
                (source.flavor, "forked", fork.run_id),
            )
        limit = len(source.events) if after is None else max(0, min(after + 1, len(source.events)))
        for event in source.events[:limit]:
            self.append_event(
                fork.run_id,
                HarnessEvent(
                    type=event.type,
                    data=dict(event.data),
                    timestamp=event.timestamp,
                    session_id=fork_session_id,
                    run_id=fork.run_id,
                ),
            )
        return self._require_run(fork.run_id)

    def _require_run(self, run_id: str) -> HarnessRunRecord:
        record = self.get_run(run_id)
        if record is None:
            raise KeyError(f"Unknown harness run: {run_id}")
        return record

    def _run_from_row(self, row: sqlite3.Row) -> HarnessRunRecord:
        return HarnessRunRecord(
            run_id=row["run_id"],
            session_id=row["session_id"],
            harness=row["harness"],
            flavor=row["flavor"],
            provider=row["provider"],
            model=row["model"],
            runtime=row["runtime"],
            status=row["status"],
            started_at=float(row["started_at"]),
            ended_at=float(row["ended_at"]) if row["ended_at"] is not None else None,
            parent_run_id=row["parent_run_id"] or "",
            root_run_id=row["root_run_id"] or "",
            prompt_preview=row["prompt_preview"] or "",
            events=tuple(self.get_events(row["run_id"])),
            metadata=json.loads(row["metadata"] or "{}"),
        )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                create table if not exists sessions (
                    session_id text primary key,
                    harness text not null,
                    flavor text not null,
                    created_at real not null,
                    updated_at real not null,
                    metadata text not null
                );
                create table if not exists runs (
                    run_id text primary key,
                    session_id text not null,
                    harness text not null,
                    flavor text not null,
                    provider text not null,
                    model text not null,
                    runtime text not null,
                    status text not null,
                    started_at real not null,
                    ended_at real,
                    parent_run_id text not null default '',
                    root_run_id text not null default '',
                    prompt_preview text not null,
                    metadata text not null
                );
                create index if not exists idx_runs_session_started
                    on runs(session_id, started_at desc);
                create table if not exists inputs (
                    input_id text primary key,
                    session_id text not null,
                    prompt text not null,
                    delivery text not null,
                    status text not null,
                    created_at real not null,
                    updated_at real not null,
                    run_id text not null,
                    error text not null,
                    owner_id text not null default '',
                    lease_expires_at real,
                    metadata text not null
                );
                create index if not exists idx_inputs_session_status_created
                    on inputs(session_id, status, created_at);
                create table if not exists events (
                    run_id text not null,
                    position integer not null,
                    type text not null,
                    timestamp real not null,
                    session_id text,
                    data text not null,
                    protocol_version text not null default '1.0',
                    event_id text not null default '',
                    sequence integer not null default 0,
                    harness_id text,
                    parent_event_id text,
                    primary key(run_id, position)
                );
                create index if not exists idx_events_run_position
                    on events(run_id, position);
                create table if not exists graph_nodes (
                    node_id text primary key,
                    run_id text not null,
                    type text not null,
                    label text not null,
                    timestamp real not null,
                    event_index integer not null,
                    data text not null
                );
                create index if not exists idx_graph_nodes_run_index
                    on graph_nodes(run_id, event_index);
                create table if not exists graph_edges (
                    source text not null,
                    target text not null,
                    type text not null,
                    data text not null,
                    primary key(source, target, type)
                );
                """
            )
            _ensure_sqlite_column(conn, "runs", "parent_run_id", "text not null default ''")
            _ensure_sqlite_column(conn, "runs", "root_run_id", "text not null default ''")
            _ensure_sqlite_column(conn, "inputs", "owner_id", "text not null default ''")
            _ensure_sqlite_column(conn, "inputs", "lease_expires_at", "real")
            _ensure_sqlite_column(conn, "events", "protocol_version", "text not null default '1.0'")
            _ensure_sqlite_column(conn, "events", "event_id", "text not null default ''")
            _ensure_sqlite_column(conn, "events", "sequence", "integer not null default 0")
            _ensure_sqlite_column(conn, "events", "harness_id", "text")
            _ensure_sqlite_column(conn, "events", "parent_event_id", "text")


def create_harness_store(
    store: str | None = None,
    path: str | Path | None = None,
) -> MemoryHarnessStore | FileHarnessStore | SQLiteHarnessStore:
    """Create a harness run store from a spec/CLI setting."""
    store_name = (store or "memory").strip().lower()
    if store_name == "memory":
        return MemoryHarnessStore()
    if store_name == "file":
        return FileHarnessStore(path or ".superqode/harness")
    if store_name == "sqlite":
        sqlite_path = Path(path or ".superqode/harness/store.sqlite3")
        if sqlite_path.exists() and sqlite_path.is_dir():
            sqlite_path = sqlite_path / "store.sqlite3"
        return SQLiteHarnessStore(sqlite_path)
    raise ValueError(f"Unknown harness run store: {store!r}. Expected memory, file, or sqlite.")


def _encode_base32(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ULID_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def _safe_id(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_", ".", ":"} else "_" for ch in value)


def _preview(prompt: str, limit: int = 240) -> str:
    normalized = " ".join(prompt.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 3] + "..."


def _stored_prompt_preview(spec: HarnessSpec, prompt: str) -> str:
    if spec.context.prompt_persistence == "off":
        return ""
    return _preview(prompt)


def _run_metadata_with_prompt(
    spec: HarnessSpec,
    prompt: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    out = dict(metadata or {})
    out["prompt_persistence"] = spec.context.prompt_persistence
    if spec.context.prompt_persistence == "full":
        out["prompt"] = prompt
    return out


def _event_from_dict(data: dict[str, Any]) -> HarnessEvent:
    timestamp = float(data.get("timestamp") or time.time())
    sequence = int(data.get("sequence") or 0)
    return HarnessEvent(
        type=str(data["type"]),
        data=dict(data.get("data") or {}),
        timestamp=timestamp,
        session_id=data.get("session_id"),
        run_id=data.get("run_id"),
        protocol_version=str(data.get("protocol_version") or "1.0"),
        event_id=str(data.get("event_id") or _legacy_event_id(data, timestamp, sequence)),
        sequence=sequence,
        harness_id=data.get("harness_id"),
        parent_event_id=data.get("parent_event_id"),
    )


def _session_from_row(row: sqlite3.Row) -> HarnessSessionRecord:
    return HarnessSessionRecord(
        session_id=row["session_id"],
        harness=row["harness"],
        flavor=row["flavor"],
        created_at=float(row["created_at"]),
        updated_at=float(row["updated_at"]),
        metadata=json.loads(row["metadata"] or "{}"),
    )


def _input_from_row(row: sqlite3.Row) -> HarnessInputRecord:
    return HarnessInputRecord(
        input_id=row["input_id"],
        session_id=row["session_id"],
        prompt=row["prompt"],
        delivery=row["delivery"],
        status=row["status"],
        created_at=float(row["created_at"]),
        updated_at=float(row["updated_at"]),
        run_id=row["run_id"] or "",
        error=row["error"] or "",
        owner_id=row["owner_id"] or "",
        lease_expires_at=(
            float(row["lease_expires_at"]) if row["lease_expires_at"] is not None else None
        ),
        metadata=json.loads(row["metadata"] or "{}"),
    )


def _lease_expires_at(lease_seconds: int) -> float:
    return time.time() + max(0, lease_seconds)


def _assert_input_owner(record: HarnessInputRecord, owner_id: str) -> None:
    if owner_id and record.owner_id and record.owner_id != owner_id:
        raise PermissionError(
            f"Harness input {record.input_id} is owned by {record.owner_id!r}, not {owner_id!r}"
        )


def _ensure_sqlite_column(
    conn: sqlite3.Connection,
    table: str,
    column: str,
    definition: str,
) -> None:
    rows = conn.execute(f"pragma table_info({table})").fetchall()  # noqa: S608
    if any(row["name"] == column for row in rows):
        return
    conn.execute(f"alter table {table} add column {column} {definition}")  # noqa: S608


def _event_from_row(row: sqlite3.Row) -> HarnessEvent:
    keys = set(row.keys())
    timestamp = float(row["timestamp"])
    sequence = int(row["sequence"] or 0) if "sequence" in keys else 0
    legacy_data = {
        "run_id": row["run_id"],
        "type": row["type"],
        "position": row["position"] if "position" in keys else sequence,
    }
    return HarnessEvent(
        type=row["type"],
        data=json.loads(row["data"] or "{}"),
        timestamp=timestamp,
        session_id=row["session_id"],
        run_id=row["run_id"],
        protocol_version=(
            str(row["protocol_version"] or "1.0") if "protocol_version" in keys else "1.0"
        ),
        event_id=(
            str(row["event_id"] or _legacy_event_id(legacy_data, timestamp, sequence))
            if "event_id" in keys
            else _legacy_event_id(legacy_data, timestamp, sequence)
        ),
        sequence=sequence,
        harness_id=row["harness_id"] if "harness_id" in keys else None,
        parent_event_id=(row["parent_event_id"] if "parent_event_id" in keys else None),
    )


def _event_for_store(
    record: HarnessRunRecord,
    event: HarnessEvent,
    position: int,
) -> HarnessEvent:
    """Fill durable protocol context without changing legacy event names."""
    previous = record.events[-1] if record.events else None
    return replace(
        event,
        event_id=event.event_id or generate_event_id(),
        session_id=event.session_id or record.session_id,
        run_id=event.run_id or record.run_id,
        sequence=position + 1,
        harness_id=event.harness_id or record.harness,
        parent_event_id=(
            event.parent_event_id
            if event.parent_event_id is not None
            else (previous.event_id if previous is not None else None)
        ),
    )


def _legacy_event_id(data: dict[str, Any], timestamp: float, sequence: int) -> str:
    """Build a stable identity when reading a pre-protocol event record."""
    import uuid

    identity = ":".join(
        (
            str(data.get("run_id") or ""),
            str(data.get("position") or sequence),
            str(timestamp),
            str(data.get("type") or "event"),
        )
    )
    return f"evt_legacy_{uuid.uuid5(uuid.NAMESPACE_URL, identity).hex}"


def _graph_from_events(run_id: str, events: tuple[HarnessEvent, ...]) -> HarnessEventGraph:
    nodes = tuple(
        _graph_node_from_event(run_id, index, event) for index, event in enumerate(events)
    )
    edges = tuple(
        HarnessGraphEdge(
            source=nodes[index - 1].node_id,
            target=nodes[index].node_id,
            type=_edge_type(nodes[index - 1], nodes[index]),
        )
        for index in range(1, len(nodes))
    )
    return HarnessEventGraph(run_id=run_id, nodes=nodes, edges=edges)


def _graph_node_from_event(
    run_id: str,
    event_index: int,
    event: HarnessEvent,
) -> HarnessGraphNode:
    return HarnessGraphNode(
        node_id=f"{run_id}:n{event_index}",
        run_id=run_id,
        type=_node_type(event.type),
        label=event.type,
        timestamp=event.timestamp,
        event_index=event_index,
        data=event.to_dict(),
    )


def _node_type(event_type: str) -> str:
    if event_type in {"run_start", "run_end"}:
        return "run"
    if event_type.startswith("workflow."):
        return "workflow"
    if event_type.startswith("checks."):
        return "checks"
    if event_type.startswith("workspace."):
        return "evidence"
    if event_type in {"delta", "thinking"} or event_type.startswith("model_"):
        return "model"
    if event_type.startswith("tool_"):
        return "tool"
    if event_type.startswith("approval_") or event_type == "approval_required":
        return "approval"
    if event_type.startswith("sandbox_"):
        return "sandbox"
    if event_type.startswith("mcp_"):
        return "mcp"
    if event_type.startswith("subagent_"):
        return "subagent"
    if event_type.startswith("checks_"):
        return "checks"
    if event_type.startswith("typed_output"):
        return "typed_output"
    return "event"


def _edge_type(source: HarnessGraphNode, target: HarnessGraphNode) -> str:
    if source.type == "approval" and target.label == "approval_resumed":
        return "resume"
    if target.type == "approval":
        return "pause"
    if target.type in {"tool", "sandbox", "mcp", "subagent"}:
        return "calls"
    return "next"


def _graph_node_from_row(
    row: sqlite3.Row,
    *,
    run_id: str | None = None,
) -> HarnessGraphNode:
    return HarnessGraphNode(
        node_id=row["node_id"],
        run_id=run_id or row["run_id"],
        type=row["type"],
        label=row["label"],
        timestamp=float(row["timestamp"]),
        event_index=int(row["event_index"]),
        data=json.loads(row["data"] or "{}"),
    )


def _graph_edge_from_row(row: sqlite3.Row) -> HarnessGraphEdge:
    return HarnessGraphEdge(
        source=row["source"],
        target=row["target"],
        type=row["type"],
        data=json.loads(row["data"] or "{}"),
    )
