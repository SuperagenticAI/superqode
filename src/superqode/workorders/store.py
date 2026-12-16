"""SQLite-backed WorkOrder lifecycle and worker leasing."""

from __future__ import annotations

import json
import hashlib
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable

from .models import (
    COMPLETED_TASK_STATUSES,
    TERMINAL_WORK_ORDER_STATUSES,
    WorkArtifact,
    WorkOrder,
    WorkOrderDecision,
    WorkOrderEvent,
    WorkOrderStatus,
    WorkOrderTask,
    WorkTaskStatus,
    generate_artifact_id,
    generate_event_id,
)
from .usage import (
    WorkOrderPolicyDecision,
    WorkOrderUsage,
    WorkOrderUsageSummary,
    evaluate_work_order_policy,
    normalize_risk,
    usage_from_artifacts,
)


class WorkOrderStore:
    """Durable local WorkOrder store with atomic task claims."""

    @classmethod
    def read_only(cls, path: str | Path):
        """Inspect an existing database without schema initialization or writes."""
        store = cls.__new__(cls)
        store.path = Path(path).resolve()
        store._read_only = True
        return store

    def __init__(self, path: str | Path = ".superqode/workorders/store.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._initialize()
        self.path.chmod(0o600)

    def create(
        self,
        order: WorkOrder,
        *,
        request_id: str | None = None,
        queue: bool = False,
        actor: str = "",
    ) -> WorkOrder:
        """Admit a contract, optionally deduplicating a retried submission.

        Request IDs are scoped to this store and bind the original contract,
        including its queue choice. A matching retry returns the current order;
        changed inputs fail. Creation, receipt, events and queueing commit
        together, so a client can retry after losing the response.
        """
        self._validate_order(order)
        if order.status == WorkOrderStatus.DRAFT and any(
            "retry_authorization" in task.metadata for task in order.tasks
        ):
            raise ValueError("Fresh drafts cannot contain controller retry authorization")
        if order.status == WorkOrderStatus.DRAFT and any(
            key in task.metadata
            for task in order.tasks
            for key in (
                "gate_digest",
                "gate_approval",
                "gate_last_decision",
                "factory_output_receipt",
                "factory_skip_receipt",
            )
        ):
            raise ValueError("Fresh drafts cannot contain preapproved human gates")
        fingerprint = None
        if request_id is not None:
            if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 512:
                raise ValueError("request_id must be a nonempty string of at most 512 characters")
            fingerprint = _submission_fingerprint(order, queue=queue)
        if request_id is not None or queue:
            if (
                order.status != WorkOrderStatus.DRAFT
                or order.artifacts
                or order.decision
                or order.error
                or any(
                    task.status != WorkTaskStatus.PENDING
                    or task.attempts
                    or task.worker_id
                    or task.lease_expires_at is not None
                    or task.heartbeat_at is not None
                    or task.started_at is not None
                    or task.ended_at is not None
                    or task.run_id
                    or task.session_id
                    or task.error
                    for task in order.tasks
                )
            ):
                raise ValueError("Submission requires a fresh draft with pending tasks")
            if queue and not order.tasks:
                raise ValueError("A WorkOrder needs at least one task before it can be queued")
        with self._transaction() as conn:
            if request_id is not None:
                receipt = conn.execute(
                    "select work_order_id, fingerprint from work_submissions where request_id=?",
                    (request_id,),
                ).fetchone()
                if receipt is not None:
                    if receipt["fingerprint"] != fingerprint:
                        raise ValueError("Request ID already binds a different WorkOrder contract")
                    return self._load_tx(conn, receipt["work_order_id"])
            try:
                conn.execute(
                    """
                    insert into work_orders
                        (work_order_id, status, goal, created_at, updated_at, payload)
                    values (?, ?, ?, ?, ?, ?)
                    """,
                    self._row(order),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"WorkOrder already exists: {order.work_order_id}") from exc
            self._append_event_tx(
                conn,
                order.work_order_id,
                "work.created",
                actor=actor,
                data={"status": order.status.value, "goal": order.goal},
            )
            if request_id is not None:
                conn.execute(
                    "insert into work_submissions (request_id, work_order_id, fingerprint) values (?,?,?)",
                    (request_id, order.work_order_id, fingerprint),
                )
            if queue:
                order = replace(order, status=WorkOrderStatus.QUEUED, updated_at=time.time())
                self._save_tx(conn, order)
                self._append_event_tx(conn, order.work_order_id, "work.queued", actor=actor)
        return order

    def get(self, reference: str) -> WorkOrder:
        with closing(self._connect()) as conn:
            return self._load_tx(conn, reference)

    def find_submission(self, request_id: str) -> WorkOrder | None:
        """Find a durable receipt without creating or restarting work."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "select work_order_id from work_submissions where request_id=?", (request_id,)
            ).fetchone()
            return self._load_tx(conn, row["work_order_id"]) if row else None

    def issue_factory_release_challenge(self, reference, payload):
        from superqode.factory.release import release_context

        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            _, context = release_context(order)
            if order.status != WorkOrderStatus.READY_TO_MERGE or any(
                payload.get(k) != v for k, v in context.items()
            ):
                raise ValueError("Release candidate changed before challenge creation")
            conn.execute(
                "insert into factory_release_challenges(id,work_order_id,payload,created,used) values(?,?,?,?,0)",
                (payload["id"], order.work_order_id, json.dumps(payload), time.time()),
            )
            self._append_event_tx(
                conn,
                order.work_order_id,
                "factory.release_challenge",
                data={
                    "id": payload["id"],
                    "key_id": payload["key_id"],
                    "expires_at": payload["expires_at"],
                },
            )

    def factory_release_challenge(self, identity):
        with closing(self._connect()) as conn:
            row = conn.execute(
                "select * from factory_release_challenges where id=?", (identity,)
            ).fetchone()
            if row is None:
                raise ValueError("Release challenge is missing")
            return {**dict(row), "payload": json.loads(row["payload"])}

    def authorize_factory_release(self, reference, *, challenge_id, signature):
        from superqode.factory.release import authenticate

        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            row = conn.execute(
                "select * from factory_release_challenges where id=?", (challenge_id,)
            ).fetchone()
            if row is None or row["work_order_id"] != order.work_order_id:
                raise ValueError("Release challenge is missing or belongs to another run")
            payload = json.loads(row["payload"])
            actor, signed_record = authenticate(order, payload, signature, fresh=not row["used"])
            prior = order.metadata.get("factory_release", {})
            if row["used"]:
                if (
                    prior.get("payload") == payload
                    and order.decision
                    and order.decision.verdict == "accepted"
                ):
                    return order
                raise ValueError("Release challenge was already consumed or approval was revoked")
            if order.status != WorkOrderStatus.READY_TO_MERGE:
                raise ValueError(
                    "Prepare the current verified candidate before authorizing delivery"
                )
            now = time.time()
            authorization = {"payload": payload, "signature": signature, "authorized_at": now}
            if signed_record is not None:
                authorization["record"] = signed_record
            updated = replace(
                order,
                decision=WorkOrderDecision(
                    verdict="accepted",
                    decided_at=now,
                    actor=actor,
                    reason="Authenticated approval of the exact verified candidate",
                    metadata={
                        "challenge_id": challenge_id,
                        "verification_id": payload["verification_id"],
                    },
                ),
                updated_at=now,
                metadata={**order.metadata, "factory_release": authorization},
            )
            conn.execute("update factory_release_challenges set used=1 where id=?", (challenge_id,))
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "factory.release_authorized",
                actor=actor,
                data={"challenge_id": challenge_id, "candidate_id": payload["candidate_id"]},
            )
            return updated

    def begin_invocation(
        self,
        reference: str,
        task_id: str,
        *,
        worker_id: str,
        attempt: int,
        invocation_id: str,
        operation: str,
        fingerprint: str,
        replay_safe: bool = False,
        workspace: str = "",
    ) -> dict[str, Any]:
        """Commit intent before dispatch, or reuse a committed matching outcome.

        A caller must declare replay safety explicitly. Unknown side effects
        require reconciliation; lease recovery never infers success or safety.
        """
        if not invocation_id or not fingerprint:
            raise ValueError("Invocation identity and input fingerprint are required")
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            self._assert_running_owner(task, worker_id, attempt=attempt)
            return self._begin_invocation_tx(
                conn,
                order,
                task_id,
                worker_id=worker_id,
                attempt=attempt,
                invocation_id=invocation_id,
                operation=operation,
                fingerprint=fingerprint,
                replay_safe=replay_safe,
                workspace=workspace,
            )

    def _begin_invocation_tx(
        self,
        conn,
        order,
        task_id,
        *,
        worker_id,
        attempt,
        invocation_id,
        operation,
        fingerprint,
        replay_safe=False,
        workspace="",
    ):
        # The caller validates ownership. Also used by the Monty journal to
        # publish a suspended checkpoint and its tool intent in one transaction.
        key = (order.work_order_id, task_id, invocation_id)
        row = conn.execute(
            "select * from work_invocations where work_order_id=? and task_id=? and invocation_id=?",
            key,
        ).fetchone()
        if row is not None:
            if row["fingerprint"] != fingerprint or row["operation"] != operation:
                raise ValueError(
                    "Invocation inputs or configuration changed; reconciliation required"
                )
            if row["status"] == "completed":
                if row["workspace"] and workspace != row["workspace"]:
                    raise ValueError(
                        "Workspace changed since the committed outcome; reconciliation required"
                    )
                result = json.loads(row["result"])
                self._append_event_tx(
                    conn,
                    order.work_order_id,
                    "invocation.reused",
                    task_id=task_id,
                    actor=worker_id,
                    data={
                        "id": invocation_id,
                        "attempt": attempt,
                        "source_attempt": row["attempt"],
                    },
                )
                return {"action": "reuse", "result": result}
            if row["status"] == "intent" and row["attempt"] == attempt:
                raise ValueError("Invocation is already in flight in this attempt")
            if row["status"] != "retry" and (not row["replay_safe"] or not replay_safe):
                raise ValueError(
                    "Uncertain invocation outcome; reconciliation required before retry"
                )
            self._check_pipy_tool_budget_tx(conn, order, operation)
            conn.execute(
                "update work_invocations set status='intent', worker_id=?, attempt=?, updated_at=? where work_order_id=? and task_id=? and invocation_id=?",
                (worker_id, attempt, time.time(), *key),
            )
        else:
            uncertain = conn.execute(
                "select 1 from work_invocations where work_order_id=? and task_id=? and (status='uncertain' or (status='intent' and attempt<>?)) and replay_safe=0 limit 1",
                (order.work_order_id, task_id, attempt),
            ).fetchone()
            if uncertain:
                raise ValueError("An earlier tool outcome is uncertain; reconciliation required")
            self._check_pipy_tool_budget_tx(conn, order, operation)
            conn.execute(
                "insert into work_invocations (work_order_id, task_id, invocation_id, operation, fingerprint, replay_safe, worker_id, attempt, status, workspace, result, updated_at) values (?,?,?,?,?,?,?,?, 'intent', ?, NULL, ?)",
                (
                    *key,
                    operation,
                    fingerprint,
                    int(replay_safe),
                    worker_id,
                    attempt,
                    workspace,
                    time.time(),
                ),
            )
        self._append_event_tx(
            conn,
            order.work_order_id,
            "invocation.intent",
            task_id=task_id,
            actor=worker_id,
            data={
                "id": invocation_id,
                "operation": operation,
                "attempt": attempt,
                "replay_safe": replay_safe,
            },
        )
        return {"action": "execute", "result": None}

    @staticmethod
    def _check_pipy_tool_budget_tx(conn, order, operation):
        if not operation.startswith("pipy.tool.") or order.budget.max_tool_calls is None:
            return
        count = conn.execute(
            "select count(*) from work_order_events where work_order_id=? and type='invocation.intent' and "
            "(json_extract(data,'$.operation') like 'pipy.tool.%' or json_extract(data,'$.operation')='pipy.program.host')",
            (order.work_order_id,),
        ).fetchone()[0]
        extra = conn.execute(
            "select coalesce(sum(json_extract(data,'$.extra_calls')),0) from work_order_events "
            "where work_order_id=? and type='program.parallel_reserved'",
            (order.work_order_id,),
        ).fetchone()[0]
        if count + extra >= order.budget.max_tool_calls:
            raise ValueError("PiPy WorkOrder tool-call budget exhausted")

    def finish_invocation(
        self,
        reference: str,
        task_id: str,
        *,
        worker_id: str,
        attempt: int,
        invocation_id: str,
        result: dict[str, Any],
        workspace: str = "",
    ) -> None:
        payload = json.dumps(result, sort_keys=True)
        if len(payload.encode()) > 8 * 1024 * 1024:
            raise ValueError("Invocation outcome exceeds the 8 MiB store limit")
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            self._assert_running_owner(_find_task(order, task_id), worker_id, attempt=attempt)
            changed = conn.execute(
                "update work_invocations set status='completed', result=?, workspace=?, updated_at=? where work_order_id=? and task_id=? and invocation_id=? and status='intent' and worker_id=? and attempt=?",
                (
                    payload,
                    workspace,
                    time.time(),
                    order.work_order_id,
                    task_id,
                    invocation_id,
                    worker_id,
                    attempt,
                ),
            ).rowcount
            if changed != 1:
                raise ValueError("Invocation is not owned by this attempt")
            self._append_event_tx(
                conn,
                order.work_order_id,
                "invocation.completed",
                task_id=task_id,
                actor=worker_id,
                data={
                    "id": invocation_id,
                    "attempt": attempt,
                    "result_sha256": hashlib.sha256(payload.encode()).hexdigest(),
                },
            )

    def invocations(self, reference: str, task_id: str = "") -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            order = self._load_tx(conn, reference)
            rows = conn.execute(
                "select * from work_invocations where work_order_id=? order by updated_at",
                (order.work_order_id,),
            ).fetchall()
            return [
                {**dict(row), "result": json.loads(row["result"]) if row["result"] else None}
                for row in rows
                if not task_id or row["task_id"] == task_id
            ]

    def invocation_records(self, reference: str, *, limit: int = 500) -> list[dict[str, Any]]:
        """Bounded recovery metadata for UI inspection, without private outcomes."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Invocation record limit must be between 1 and 500")
        with closing(self._connect()) as conn:
            order = self._load_tx(conn, reference)
            rows = conn.execute(
                "select task_id,invocation_id,operation,fingerprint,replay_safe,worker_id,"
                "attempt,status,workspace,updated_at from work_invocations "
                "where work_order_id=? order by updated_at desc limit ?",
                (order.work_order_id, limit),
            ).fetchall()
            reuse = conn.execute(
                "select task_id,json_extract(data,'$.id') as id,count(*) as n "
                "from work_order_events where work_order_id=? and type='invocation.reused' "
                "group by task_id,id",
                (order.work_order_id,),
            ).fetchall()
            counts = {(r["task_id"], r["id"]): r["n"] for r in reuse}
            return [
                {**dict(r), "reuse_count": counts.get((r["task_id"], r["invocation_id"]), 0)}
                for r in rows
            ]

    def mark_invocation_uncertain(
        self, reference: str, task_id: str, *, worker_id: str, attempt: int, invocation_id: str
    ) -> None:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            self._assert_running_owner(_find_task(order, task_id), worker_id, attempt=attempt)
            changed = conn.execute(
                "update work_invocations set status='uncertain', updated_at=? where work_order_id=? and task_id=? and invocation_id=? and status='intent' and worker_id=? and attempt=?",
                (time.time(), order.work_order_id, task_id, invocation_id, worker_id, attempt),
            ).rowcount
            if changed:
                self._append_event_tx(
                    conn,
                    order.work_order_id,
                    "invocation.uncertain",
                    task_id=task_id,
                    actor=worker_id,
                    data={"id": invocation_id, "attempt": attempt, "usage": None},
                )

    def reconcile_invocation(
        self,
        reference: str,
        task_id: str,
        invocation_id: str,
        *,
        actor: str,
        reason: str,
        result: dict[str, Any] | None = None,
        allow_retry: bool = False,
        workspace: str = "",
    ) -> None:
        """Record an explicit lookup/operator decision, never an automatic undo."""
        if not actor or not reason or (result is None and not allow_retry):
            raise ValueError(
                "Reconciliation requires an actor, evidence/reason and outcome or explicit retry"
            )
        payload = json.dumps(result) if result is not None else None
        if payload and len(payload.encode()) > 8 * 1024 * 1024:
            raise ValueError("Reconciliation outcome exceeds the 8 MiB store limit")
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            if task.status == WorkTaskStatus.RUNNING:
                raise ValueError("Stop the owning worker before reconciliation")
            changed = conn.execute(
                "update work_invocations set status=?, result=?, replay_safe=?, workspace=?, updated_at=? where work_order_id=? and task_id=? and invocation_id=?",
                (
                    "completed" if payload else "retry",
                    payload,
                    int(allow_retry),
                    workspace,
                    time.time(),
                    order.work_order_id,
                    task_id,
                    invocation_id,
                ),
            ).rowcount
            if changed != 1:
                raise ValueError("Unknown invocation")
            self._append_event_tx(
                conn,
                order.work_order_id,
                "invocation.reconciled",
                task_id=task_id,
                actor=actor,
                data={"id": invocation_id, "reason": reason, "allow_retry": allow_retry},
            )

    def list(
        self,
        *,
        status: WorkOrderStatus | str | None = None,
        limit: int | None = None,
        offset: int = 0,
        factory_only: bool = False,
        include_artifacts: bool = True,
        artifact_kinds: tuple[str, ...] = (),
        search: str = "",
        factory_revision: str = "",
        factory_milestone: str = "",
        task_status: str = "",
        updated_since: float | None = None,
    ) -> list[WorkOrder]:
        if offset < 0:
            raise ValueError("WorkOrder list offset must not be negative")
        query = (
            "select payload from work_orders"
            if include_artifacts
            else "select json_remove(payload, '$.artifacts') as payload from work_orders"
        )
        params: tuple[Any, ...] = ()
        if include_artifacts and artifact_kinds:
            marks = ",".join("?" for _ in artifact_kinds)
            query = f"""select json_set(payload, '$.artifacts', json((
                select json_group_array(json(artifact.value))
                from json_each(payload, '$.artifacts') artifact
                where json_extract(artifact.value, '$.kind') in ({marks})
            ))) as payload from work_orders"""
            params = artifact_kinds
        filters = []
        if status is not None:
            value = status.value if isinstance(status, WorkOrderStatus) else str(status)
            filters.append("status = ?")
            params = (*params, value)
        if factory_only:
            filters.append("""(
                json_type(payload, '$.metadata.factory') is not null
                or exists (
                    select 1 from json_each(payload, '$.tasks')
                    where json_type(value, '$.metadata.factory_snapshot') is not null
                )
            )""")
        if search:
            filters.append("(instr(lower(goal), lower(?)) > 0 or instr(work_order_id, ?) > 0)")
            params = (*params, search, search)
        if factory_revision:
            filters.append(
                "instr(json_extract(payload, '$.metadata.factory.snapshot_digest'), ?) = 1"
            )
            params = (*params, factory_revision)
        if factory_milestone:
            filters.append("json_extract(payload, '$.metadata.factory_milestone.id') = ?")
            params = (*params, factory_milestone)
        if task_status:
            filters.append(
                "exists (select 1 from json_each(payload, '$.tasks') where json_extract(value, '$.status') = ?)"
            )
            params = (*params, task_status)
        if updated_since is not None:
            filters.append("updated_at >= ?")
            params = (*params, updated_since)
        if filters:
            query += " where " + " and ".join(filters)
        query += (
            " order by updated_at desc, work_order_id"
            if updated_since is not None
            else " order by created_at desc, work_order_id"
        )
        if limit is not None:
            if limit < 1:
                raise ValueError("WorkOrder list limit must be positive")
            query += " limit ?"
            params = (*params, limit)
        if offset:
            if limit is None:
                query += " limit -1"
            query += " offset ?"
            params = (*params, offset)
        with closing(self._connect()) as conn:
            return [
                WorkOrder.from_dict(json.loads(row["payload"]))
                for row in conn.execute(query, params)
            ]

    def events(
        self,
        reference: str,
        *,
        limit: int | None = None,
        after_sequence: int | None = None,
        task_id: str | None = None,
        kinds: tuple[str, ...] = (),
    ) -> list[WorkOrderEvent]:
        """Read committed lifecycle events, optionally paging after a cursor.

        Without a cursor, limit retains the existing latest-events behavior.
        With a cursor, limit returns the earliest next events so paging cannot
        skip a backlog. Cursors belong to this database, not a session stream.
        """
        if after_sequence is not None and (
            not isinstance(after_sequence, int)
            or isinstance(after_sequence, bool)
            or after_sequence < 0
        ):
            raise ValueError("after_sequence requires a nonnegative integer")
        count = max(0, int(limit)) if limit is not None else None
        with closing(self._connect()) as conn:
            order = self._load_tx(conn, reference)
            query = """
                select sequence, event_id, work_order_id, type, created_at, task_id, actor, data
                from work_order_events where work_order_id = ?
            """
            params: list[Any] = [order.work_order_id]
            if task_id is not None:
                query += " and (task_id = ? or type = 'work.cancelled')"
                params.append(task_id)
            if kinds:
                query += " and type in (" + ",".join("?" for _ in kinds) + ")"
                params.extend(kinds)
            if after_sequence is not None:
                query += " and sequence > ? order by sequence asc"
                params.append(after_sequence)
            else:
                query += " order by sequence desc"
            if count is not None:
                query += " limit ?"
                params.append(count)
            events = [
                WorkOrderEvent(
                    event_id=str(row["event_id"]),
                    work_order_id=str(row["work_order_id"]),
                    type=str(row["type"]),
                    created_at=float(row["created_at"]),
                    task_id=str(row["task_id"] or ""),
                    actor=str(row["actor"] or ""),
                    data=json.loads(row["data"] or "{}"),
                    sequence=int(row["sequence"]),
                )
                for row in conn.execute(query, params)
            ]
            return events if after_sequence is not None else list(reversed(events))

    def export_evidence(self, reference: str) -> dict[str, Any]:
        """Capture one consistent, bounded historical view, without execution state import."""
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            order = self._load_tx(conn, reference)
            events = conn.execute(
                "select * from work_order_events where work_order_id=? order by sequence limit 2001",
                (order.work_order_id,),
            ).fetchall()
            invocations = conn.execute(
                "select task_id,invocation_id,operation,fingerprint,replay_safe,worker_id,attempt,status,workspace,updated_at "
                "from work_invocations where work_order_id=? order by updated_at limit 501",
                (order.work_order_id,),
            ).fetchall()
            if len(events) > 2000 or len(invocations) > 500:
                raise ValueError("Run exceeds handover event or invocation limits")
            return {
                "work_order": order.to_dict(),
                "events": [{**dict(r), "data": json.loads(r["data"] or "{}")} for r in events],
                "invocations": [dict(r) for r in invocations],
                "inspection_only": True,
            }

    def add_task(self, reference: str, task: WorkOrderTask, *, actor: str = "") -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status != WorkOrderStatus.DRAFT:
                raise ValueError("Tasks may only be added while a WorkOrder is in draft")
            if any(item.task_id == task.task_id for item in order.tasks):
                raise ValueError(f"Duplicate WorkOrder task id: {task.task_id}")
            updated = replace(order, tasks=(*order.tasks, task), updated_at=time.time())
            self._validate_order(updated)
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                updated.work_order_id,
                "task.added",
                task_id=task.task_id,
                actor=actor,
                data={"title": task.title, "dependencies": list(task.dependencies)},
            )
            return updated

    def queue(self, reference: str, *, actor: str = "") -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status not in {WorkOrderStatus.DRAFT, WorkOrderStatus.BLOCKED}:
                raise ValueError(f"Cannot queue WorkOrder from {order.status.value}")
            if not order.tasks:
                raise ValueError("A WorkOrder needs at least one task before it can be queued")
            self._validate_order(order)
            tasks = tuple(
                replace(
                    task,
                    status=WorkTaskStatus.PENDING,
                    worker_id="",
                    lease_expires_at=None,
                    heartbeat_at=None,
                    error="",
                    updated_at=time.time(),
                )
                if task.status == WorkTaskStatus.BLOCKED
                else task
                for task in order.tasks
            )
            updated = replace(
                order,
                status=WorkOrderStatus.QUEUED,
                tasks=tasks,
                updated_at=time.time(),
                error="",
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                updated.work_order_id,
                "work.queued",
                actor=actor,
                data={"task_count": len(tasks)},
            )
            return updated

    def claim_next_task(
        self,
        *,
        worker_id: str,
        reference: str = "",
        lease_seconds: int = 300,
    ) -> tuple[WorkOrder, WorkOrderTask] | None:
        if not worker_id.strip():
            raise ValueError("worker_id is required")
        with self._transaction() as conn:
            orders = (
                [self._load_tx(conn, reference)]
                if reference
                else self._list_tx(
                    conn,
                    statuses=(WorkOrderStatus.QUEUED, WorkOrderStatus.RUNNING),
                    ascending=True,
                )
            )
            now = time.time()
            for order in orders:
                if "factory" in order.metadata:
                    from superqode.factory.maintenance import assert_enabled

                    assert_enabled(order.repository)
                order = self._recover_expired_tx(conn, order, now=now)
                if order.status not in {WorkOrderStatus.QUEUED, WorkOrderStatus.RUNNING}:
                    continue
                running_count = sum(task.status == WorkTaskStatus.RUNNING for task in order.tasks)
                if (
                    order.budget.max_workers is not None
                    and running_count >= order.budget.max_workers
                ):
                    continue
                order = self._resolve_factory_conditions_tx(conn, order, actor=worker_id)
                if order.status not in {WorkOrderStatus.QUEUED, WorkOrderStatus.RUNNING}:
                    continue
                completed = {
                    task.task_id for task in order.tasks if task.status in COMPLETED_TASK_STATUSES
                }
                for gate in order.tasks:
                    if (
                        gate.metadata.get("human_gate") is not True
                        or gate.status not in {WorkTaskStatus.PENDING, WorkTaskStatus.WAITING}
                        or not set(gate.dependencies).issubset(completed)
                    ):
                        continue
                    token = _human_gate_digest(order, gate)
                    if gate.metadata.get("gate_approval", {}).get("digest") == token:
                        continue
                    if (
                        gate.status == WorkTaskStatus.WAITING
                        and gate.metadata.get("gate_digest") == token
                    ):
                        continue
                    waiting = replace(
                        gate,
                        status=WorkTaskStatus.WAITING,
                        updated_at=now,
                        metadata={**gate.metadata, "gate_digest": token},
                    )
                    order = replace(
                        order, tasks=_replace_task(order.tasks, waiting), updated_at=now
                    )
                    self._save_tx(conn, order)
                    self._append_event_tx(
                        conn,
                        order.work_order_id,
                        "task.waiting_for_human",
                        task_id=gate.task_id,
                        actor=worker_id,
                        data={"digest": token},
                    )
                claimable = next(
                    (
                        task
                        for task in order.tasks
                        if task.status == WorkTaskStatus.PENDING
                        and set(task.dependencies).issubset(completed)
                    ),
                    None,
                )
                if claimable is None:
                    continue
                admission = evaluate_work_order_policy(
                    order,
                    phase="admission",
                    task=claimable,
                    now=now,
                )
                if not admission.allowed:
                    denied = replace(
                        claimable,
                        status=WorkTaskStatus.BLOCKED,
                        error=admission.reason,
                        ended_at=now,
                        updated_at=now,
                    )
                    updated = self._refresh_order(
                        replace(
                            order,
                            tasks=_replace_task(order.tasks, denied),
                            updated_at=now,
                            metadata={
                                **order.metadata,
                                "last_policy_decision": admission.to_dict(),
                            },
                        )
                    )
                    self._save_tx(conn, updated)
                    self._append_event_tx(
                        conn,
                        updated.work_order_id,
                        "policy.denied",
                        task_id=claimable.task_id,
                        actor=worker_id,
                        data=admission.to_dict(),
                    )
                    continue
                claimed = replace(
                    claimable,
                    status=WorkTaskStatus.RUNNING,
                    attempts=claimable.attempts + 1,
                    worker_id=worker_id,
                    lease_expires_at=now + max(1, int(lease_seconds)),
                    heartbeat_at=now,
                    started_at=claimable.started_at or now,
                    updated_at=now,
                    error="",
                )
                updated = replace(
                    order,
                    status=WorkOrderStatus.RUNNING,
                    tasks=_replace_task(order.tasks, claimed),
                    updated_at=now,
                    error="",
                )
                self._save_tx(conn, updated)
                self._append_event_tx(
                    conn,
                    updated.work_order_id,
                    "task.claimed",
                    task_id=claimed.task_id,
                    actor=worker_id,
                    data={
                        "attempt": claimed.attempts,
                        "lease_expires_at": claimed.lease_expires_at,
                    },
                )
                return updated, claimed
        return None

    def assign_factory_gate(self, reference, task_id, *, gate_digest, expected, reviewer):
        """Assign the currently inspected gate in the WorkOrder transaction."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            if (
                "factory" not in order.metadata
                or task.status != WorkTaskStatus.WAITING
                or not task.metadata.get("human_gate")
                or task.metadata.get("gate_digest") != gate_digest
                or _human_gate_digest(order, task) != gate_digest
            ):
                raise ValueError("Refresh the pending Factory gate before assigning it")
            existing = _gate_assignment(task, gate_digest)
            if existing.get("device", "") == reviewer:
                return order
            if existing.get("device", "") != expected:
                raise ValueError("The gate assignment changed. Refresh the team inbox.")
            record = {"device": reviewer, "gate_digest": gate_digest, "assigned_at": time.time()}
            metadata = {**task.metadata, "factory_gate_assignment": record}
            update = replace(task, metadata=metadata, updated_at=record["assigned_at"])
            order = replace(
                order, tasks=_replace_task(order.tasks, update), updated_at=record["assigned_at"]
            )
            self._save_tx(conn, order)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "task.gate_assigned" if reviewer else "task.gate_unassigned",
                task_id=task_id,
                actor="desktop",
                data=record,
            )
            return order

    def decide_gate(
        self,
        reference: str,
        task_id: str,
        *,
        expected_digest: str,
        decision: str,
        actor: str,
        reason: str = "",
        reviewer_device: str = "",
    ) -> WorkOrder:
        """Record a workflow continuation, never an approval to merge or release.

        Actor is local audit attribution. Remote callers must authenticate and
        authorize their principal before calling this store method.
        """
        if decision not in {"approve", "hold"} or not actor.strip() or not expected_digest:
            raise ValueError(
                "Gate decisions require approve/hold, an actor and the inspected digest"
            )
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            assigned = _gate_assignment(task, expected_digest).get("device", "")
            if assigned and reviewer_device != assigned:
                raise PermissionError(
                    "This gate is assigned to another team reviewer. Reassign it on the host."
                )
            record = {
                "digest": expected_digest,
                "decision": decision,
                "actor": actor,
                "reason": reason,
            }
            prior = task.metadata.get("gate_last_decision", {})
            if all(prior.get(key) == value for key, value in record.items()):
                if task.status not in {WorkTaskStatus.PENDING, WorkTaskStatus.WAITING}:
                    return order
                if expected_digest == _human_gate_digest(order, task):
                    return order
                raise ValueError("Human gate context changed; inspect the current evidence")
            if order.status not in {WorkOrderStatus.QUEUED, WorkOrderStatus.RUNNING}:
                raise ValueError(f"Cannot decide a human gate from {order.status.value}")
            if task.metadata.get("human_gate") is not True or task.status != WorkTaskStatus.WAITING:
                raise ValueError("Task is not waiting at a human gate")
            if expected_digest != _human_gate_digest(
                order, task
            ) or expected_digest != task.metadata.get("gate_digest"):
                raise ValueError(
                    "Human gate context changed; refresh the worker and inspect its evidence"
                )
            record["decided_at"] = time.time()
            metadata = {**task.metadata, "gate_last_decision": record}
            if decision == "approve":
                metadata["gate_approval"] = record
            updated_task = replace(
                task,
                metadata=metadata,
                updated_at=record["decided_at"],
                status=WorkTaskStatus.PENDING if decision == "approve" else WorkTaskStatus.WAITING,
            )
            updated = self._refresh_order(
                replace(
                    order,
                    tasks=_replace_task(order.tasks, updated_task),
                    updated_at=record["decided_at"],
                )
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                f"task.gate_{decision}",
                task_id=task_id,
                actor=actor,
                data=record,
            )
            return updated

    def record_factory_observation(
        self, reference: str, task_id: str, worker_id: str, attempt: int, data: dict[str, Any]
    ) -> None:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            self._assert_running_owner(task, worker_id, attempt=attempt)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "factory.harness_observation",
                task_id=task_id,
                actor=worker_id,
                data={**data, "attempt": attempt},
            )

    def heartbeat(
        self,
        reference: str,
        task_id: str,
        *,
        worker_id: str,
        lease_seconds: int = 300,
        attempt: int | None = None,
    ) -> WorkOrderTask:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            self._assert_running_owner(task, worker_id, attempt=attempt)
            now = time.time()
            renewed = replace(
                task,
                heartbeat_at=now,
                lease_expires_at=now + max(1, int(lease_seconds)),
                updated_at=now,
            )
            self._save_tx(
                conn,
                replace(order, tasks=_replace_task(order.tasks, renewed), updated_at=now),
            )
            self._append_event_tx(
                conn,
                order.work_order_id,
                "task.heartbeat",
                task_id=task.task_id,
                actor=worker_id,
                data={"lease_expires_at": renewed.lease_expires_at},
            )
            return renewed

    def _resolve_factory_conditions_tx(self, conn, order, *, actor):
        conditional = any(
            t.metadata.get("factory_contract", {}).get("when")
            or t.metadata.get("factory_contract", {}).get("loop")
            for t in order.tasks
        )
        if not conditional:
            return order
        from superqode.factory.runtime import _pinned_plan
        from superqode.factory.compiler import materialize_snapshot
        from superqode.factory.contracts import activation
        from superqode.factory.snapshot import canonical, digest

        # Pure snapshot verification here; integration/workspace validation remains
        # in the runner and protected verifier, outside this SQLite transaction.
        materialize_snapshot(_pinned_plan(order), verify_only=True)
        for _ in range(len(order.tasks)):
            completed = {t.task_id for t in order.tasks if t.status in COMPLETED_TASK_STATUSES}
            changed = False
            for task in order.tasks:
                if task.status != WorkTaskStatus.PENDING or not set(task.dependencies) <= completed:
                    continue
                contract = task.metadata.get("factory_contract", {})
                if not contract.get("when") and not contract.get("loop"):
                    continue
                try:
                    active, evidence = activation(order, task)
                except (ValueError, KeyError, TypeError) as exc:
                    now = time.time()
                    blocked = replace(
                        task,
                        status=WorkTaskStatus.BLOCKED,
                        error=str(exc),
                        ended_at=now,
                        updated_at=now,
                    )
                    order = self._refresh_order(
                        replace(order, tasks=_replace_task(order.tasks, blocked))
                    )
                    self._save_tx(conn, order)
                    self._append_event_tx(
                        conn,
                        order.work_order_id,
                        "task.blocked",
                        task_id=task.task_id,
                        actor=actor,
                        data={"reason": str(exc)},
                    )
                    return order
                if active:
                    continue
                now = time.time()
                receipt = digest(
                    canonical(
                        {
                            "task": task.task_id,
                            "snapshot": task.metadata.get("factory_snapshot"),
                            "evidence": evidence,
                        }
                    )
                )
                skipped = replace(
                    task,
                    status=WorkTaskStatus.SKIPPED,
                    ended_at=now,
                    updated_at=now,
                    metadata={**task.metadata, "factory_skip_receipt": receipt},
                )
                order = self._refresh_order(
                    replace(order, tasks=_replace_task(order.tasks, skipped))
                )
                self._save_tx(conn, order)
                self._append_event_tx(
                    conn,
                    order.work_order_id,
                    "task.skipped",
                    task_id=task.task_id,
                    actor=actor,
                    data={
                        "reason": "Pinned condition did not select this stage",
                        "receipt": receipt,
                        "evidence": evidence,
                    },
                )
                completed.add(task.task_id)
                changed = True
            if not changed:
                break
        return order

    def complete_task(
        self,
        reference: str,
        task_id: str,
        *,
        worker_id: str,
        run_id: str = "",
        session_id: str = "",
        metadata: dict[str, Any] | None = None,
        attempt: int | None = None,
    ) -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            self._assert_running_owner(task, worker_id, attempt=attempt)
            if conn.execute(
                "select 1 from work_invocations where work_order_id=? and task_id=? and status in ('intent','uncertain') and replay_safe=0 limit 1",
                (order.work_order_id, task_id),
            ).fetchone():
                raise ValueError("Cannot complete a task with an uncertain invocation outcome")
            now = time.time()
            completed = replace(
                task,
                status=WorkTaskStatus.SUCCEEDED,
                worker_id="",
                lease_expires_at=None,
                heartbeat_at=now,
                run_id=run_id or task.run_id,
                session_id=session_id or task.session_id,
                ended_at=now,
                updated_at=now,
                error="",
                metadata={**task.metadata, **(metadata or {})},
            )
            updated = self._refresh_order(
                replace(order, tasks=_replace_task(order.tasks, completed), updated_at=now)
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                updated.work_order_id,
                "task.completed",
                task_id=task.task_id,
                actor=worker_id,
                data={"run_id": completed.run_id, "session_id": completed.session_id},
            )
            if updated.status == WorkOrderStatus.REVIEWING:
                self._append_event_tx(
                    conn,
                    updated.work_order_id,
                    "work.ready_for_review",
                    data={"task_count": len(updated.tasks)},
                )
            return updated

    def fail_task(
        self,
        reference: str,
        task_id: str,
        *,
        worker_id: str,
        error: str,
        retry: bool = True,
        run_id: str = "",
        attempt: int | None = None,
    ) -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            self._assert_running_owner(task, worker_id, attempt=attempt)
            now = time.time()
            uncertain = conn.execute(
                "select 1 from work_invocations where work_order_id=? and task_id=? and status in ('intent','uncertain') and replay_safe=0 limit 1",
                (order.work_order_id, task.task_id),
            ).fetchone()
            if uncertain:
                order = self._unknown_attempt_usage_tx(conn, order, task)
            will_retry = retry and task.attempts < task.max_attempts and not uncertain
            failed = replace(
                task,
                status=(
                    WorkTaskStatus.BLOCKED
                    if uncertain
                    else (WorkTaskStatus.PENDING if will_retry else WorkTaskStatus.FAILED)
                ),
                worker_id="",
                lease_expires_at=None,
                heartbeat_at=now,
                run_id=run_id or task.run_id,
                ended_at=(None if will_retry else now),
                updated_at=now,
                error=error,
            )
            updated = self._refresh_order(
                replace(order, tasks=_replace_task(order.tasks, failed), updated_at=now)
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                updated.work_order_id,
                "task.recovery_blocked"
                if uncertain
                else ("task.retry_scheduled" if will_retry else "task.failed"),
                task_id=task.task_id,
                actor=worker_id,
                data={"error": error, "attempt": task.attempts, "run_id": run_id},
            )
            return updated

    def block_task(
        self,
        reference: str,
        task_id: str,
        *,
        worker_id: str,
        reason: str,
        run_id: str = "",
        session_id: str = "",
        attempt: int | None = None,
    ) -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            self._assert_running_owner(task, worker_id, attempt=attempt)
            now = time.time()
            blocked = replace(
                task,
                status=WorkTaskStatus.BLOCKED,
                worker_id="",
                lease_expires_at=None,
                heartbeat_at=now,
                run_id=run_id or task.run_id,
                session_id=session_id or task.session_id,
                updated_at=now,
                error=reason,
            )
            updated = replace(
                order,
                status=WorkOrderStatus.BLOCKED,
                tasks=_replace_task(order.tasks, blocked),
                updated_at=now,
                error=reason,
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                updated.work_order_id,
                "task.blocked",
                task_id=task.task_id,
                actor=worker_id,
                data={"reason": reason, "run_id": run_id, "session_id": session_id},
            )
            return updated

    def recover_stale(
        self,
        reference: str = "",
        *,
        stale_after_seconds: int = 300,
        actor: str = "scheduler",
        exclude_worker_ids: Iterable[str] = (),
    ) -> list[WorkOrder]:
        excluded = frozenset(str(worker_id) for worker_id in exclude_worker_ids)
        with self._transaction() as conn:
            orders = (
                [self._load_tx(conn, reference)]
                if reference
                else self._list_tx(conn, statuses=(WorkOrderStatus.RUNNING,))
            )
            now = time.time()
            recovered: list[WorkOrder] = []
            for order in orders:
                updated = self._recover_expired_tx(
                    conn,
                    order,
                    now=now,
                    stale_after_seconds=stale_after_seconds,
                    actor=actor,
                    exclude_worker_ids=excluded,
                )
                if updated != order:
                    recovered.append(updated)
            return recovered

    def add_artifact(
        self,
        reference: str,
        *,
        kind: str,
        task_id: str = "",
        path: str = "",
        content: str = "",
        digest: str = "",
        metadata: dict[str, Any] | None = None,
        actor: str = "",
    ) -> WorkArtifact:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if task_id:
                _find_task(order, task_id)
            artifact = WorkArtifact(
                artifact_id=generate_artifact_id(),
                kind=kind.strip() or "other",
                created_at=time.time(),
                task_id=task_id,
                path=path,
                content=content,
                digest=digest,
                metadata=dict(metadata or {}),
            )
            updated = replace(
                order,
                artifacts=(*order.artifacts, artifact),
                updated_at=time.time(),
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "artifact.created",
                task_id=task_id,
                actor=actor,
                data={
                    "artifact_id": artifact.artifact_id,
                    "kind": artifact.kind,
                    "path": artifact.path,
                    "digest": artifact.digest,
                },
            )
            return artifact

    def record_usage(
        self,
        reference: str,
        usage: WorkOrderUsage,
        *,
        actor: str = "usage",
        invocation_id: str = "",
    ) -> tuple[WorkArtifact, WorkOrderPolicyDecision]:
        """Persist one task-attempt usage record and apply completion gates."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            _find_task(order, usage.task_id)
            if invocation_id:
                existing = next(
                    (
                        a
                        for a in order.artifacts
                        if a.kind == "usage"
                        and a.task_id == usage.task_id
                        and a.metadata.get("invocation_id") == invocation_id
                    ),
                    None,
                )
                if existing is not None:
                    return existing, evaluate_work_order_policy(
                        order, phase="completion", task=_find_task(order, usage.task_id)
                    )
            now = time.time()
            artifact = WorkArtifact(
                artifact_id=generate_artifact_id(),
                kind="usage",
                created_at=now,
                task_id=usage.task_id,
                metadata={
                    "usage": usage.to_dict(),
                    **({"invocation_id": invocation_id} if invocation_id else {}),
                },
            )
            with_usage = replace(
                order,
                artifacts=(*order.artifacts, artifact),
                updated_at=now,
            )
            decision = evaluate_work_order_policy(
                with_usage,
                phase="completion",
                task=_find_task(with_usage, usage.task_id),
                now=now,
            )
            updated = replace(
                with_usage,
                status=WorkOrderStatus.BLOCKED if not decision.allowed else with_usage.status,
                error=decision.reason if not decision.allowed else with_usage.error,
                metadata={
                    **with_usage.metadata,
                    "usage": usage_from_artifacts(with_usage.artifacts).to_dict(),
                    "last_policy_decision": decision.to_dict(),
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                updated.work_order_id,
                "usage.recorded",
                task_id=usage.task_id,
                actor=actor,
                data=usage.to_dict(),
            )
            if not decision.allowed:
                self._append_event_tx(
                    conn,
                    updated.work_order_id,
                    "budget.exhausted",
                    task_id=usage.task_id,
                    actor=actor,
                    data=decision.to_dict(),
                )
            return artifact, decision

    def usage_summary(self, reference: str) -> WorkOrderUsageSummary:
        """Return cumulative normalized usage for a WorkOrder."""
        return usage_from_artifacts(self.get(reference).artifacts)

    def policy_decision(
        self,
        reference: str,
        *,
        phase: str = "admission",
        task_id: str = "",
    ) -> WorkOrderPolicyDecision:
        """Explain the current WorkOrder budget/risk policy decision."""
        order = self.get(reference)
        task = _find_task(order, task_id) if task_id else None
        return evaluate_work_order_policy(order, phase=phase, task=task)

    def record_checks(
        self,
        reference: str,
        results: Iterable[dict[str, Any]],
        *,
        actor: str = "checks",
    ) -> WorkOrder:
        rows = [dict(item) for item in results]
        passed = bool(rows) and all(item.get("status") == "passed" for item in rows)
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if "factory" in order.metadata:
                raise ValueError(
                    "Factory acceptance requires protected verification; use sq factory verify"
                )
            if order.status not in {
                WorkOrderStatus.REVIEWING,
                WorkOrderStatus.CHECKING,
                WorkOrderStatus.READY_TO_MERGE,
                WorkOrderStatus.BLOCKED,
            }:
                raise ValueError(f"Cannot record acceptance checks from {order.status.value}")
            now = time.time()
            artifact = WorkArtifact(
                artifact_id=generate_artifact_id(),
                kind="check_result",
                created_at=now,
                content=json.dumps(rows, indent=2),
                metadata={"passed": passed, "count": len(rows)},
            )
            updated = replace(
                order,
                status=WorkOrderStatus.CHECKING if passed else WorkOrderStatus.BLOCKED,
                artifacts=(*order.artifacts, artifact),
                decision=None,
                updated_at=now,
                error="" if passed else "Acceptance checks failed",
                metadata={**order.metadata, "acceptance_checks_passed": passed},
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "checks.completed" if passed else "checks.failed",
                actor=actor,
                data={"passed": passed, "results": rows, "artifact_id": artifact.artifact_id},
            )
            return updated

    def begin_factory_verification(self, reference, *, verification_id, binding, timeout, actor):
        """Fence one bounded verifier without leasing or replaying an agent task."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if (
                "factory" not in order.metadata
                or not order.tasks
                or any(task.status not in COMPLETED_TASK_STATUSES for task in order.tasks)
            ):
                raise ValueError("Factory verification requires completed workflow tasks")
            if order.status not in {
                WorkOrderStatus.REVIEWING,
                WorkOrderStatus.CHECKING,
                WorkOrderStatus.READY_TO_MERGE,
                WorkOrderStatus.BLOCKED,
            }:
                raise ValueError(f"Cannot verify factory from {order.status.value}")
            now = time.time()
            prior = order.metadata.get("factory_verification", {})
            if prior.get("state") == "running" and prior.get("expires_at", 0) > now:
                raise ValueError("A factory verification is already running")
            candidate = next(
                (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
            )
            if (
                candidate is None
                or candidate.artifact_id != binding.get("candidate_id")
                or candidate.digest != binding.get("candidate_digest")
            ):
                raise ValueError("Factory verification candidate changed")
            receipt = {
                "id": verification_id,
                "state": "running",
                "binding": binding,
                "started_at": now,
                "expires_at": now + timeout + 10,
            }
            updated = replace(
                order,
                status=WorkOrderStatus.CHECKING,
                decision=None,
                updated_at=now,
                metadata={
                    **order.metadata,
                    "factory_verification": receipt,
                    "acceptance_checks_passed": False,
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn, order.work_order_id, "factory.verification_started", actor=actor, data=receipt
            )
            return updated

    def finish_factory_verification(self, reference, *, verification_id, report, actor):
        """Store candidate-bound evidence; stale/cancelled verifiers cannot grant a pass."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            receipt = order.metadata.get("factory_verification", {})
            if (
                receipt.get("id") != verification_id
                or receipt.get("state") != "running"
                or receipt.get("expires_at", 0) < time.time()
                or receipt.get("binding") != report.get("binding")
                or order.status != WorkOrderStatus.CHECKING
            ):
                raise ValueError("Factory verification is stale, expired or no longer active")
            candidate = next(
                (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
            )
            if candidate is None or candidate.artifact_id != report["binding"]["candidate_id"]:
                raise ValueError("Factory verification candidate changed")
            expected = {(row["check"], row["id"]) for row in report["binding"]["cases"]}
            results = report.get("results", [])
            actual = {(row["check"], row["id"]) for row in results}
            passed = (
                bool(expected)
                and actual == expected
                and len(results) == len(expected)
                and report.get("isolation_applied") is True
                and not report.get("missing_evidence")
                and all(row.get("status") == "passed" for row in results)
            )
            report = {**report, "status": "passed" if passed else "held"}
            content = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
            artifact = WorkArtifact(
                artifact_id=generate_artifact_id(),
                kind="factory_verification",
                created_at=time.time(),
                content=content,
                digest="sha256:" + hashlib.sha256(content.encode()).hexdigest(),
                metadata={
                    "passed": passed,
                    "binding": report["binding"],
                    "verification_id": verification_id,
                },
            )
            updated = replace(
                order,
                status=WorkOrderStatus.CHECKING if passed else WorkOrderStatus.BLOCKED,
                artifacts=(*order.artifacts, artifact),
                decision=None,
                updated_at=time.time(),
                error="" if passed else "Protected factory verification did not pass",
                metadata={
                    **order.metadata,
                    "acceptance_checks_passed": passed,
                    "factory_verification": {
                        **receipt,
                        "state": "passed" if passed else "held",
                        "artifact_id": artifact.artifact_id,
                    },
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "factory.verification_completed",
                actor=actor,
                data={"passed": passed, "artifact_id": artifact.artifact_id},
            )
            return updated

    def mark_ready_to_merge(
        self,
        reference: str,
        *,
        candidate_artifact_id: str,
        metadata: dict[str, Any],
        actor: str = "integration",
    ) -> WorkOrder:
        """Open the human approval gate for a conflict-free candidate patch."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status not in {
                WorkOrderStatus.REVIEWING,
                WorkOrderStatus.CHECKING,
                WorkOrderStatus.READY_TO_MERGE,
            }:
                raise ValueError(f"Cannot prepare merge from {order.status.value}")
            if not order.tasks or any(
                task.status not in COMPLETED_TASK_STATUSES for task in order.tasks
            ):
                raise ValueError("Cannot prepare merge until every task has succeeded")
            if order.acceptance_tests and not order.metadata.get("acceptance_checks_passed"):
                raise ValueError("Cannot prepare merge until WorkOrder acceptance checks pass")
            if not any(
                artifact.artifact_id == candidate_artifact_id
                and artifact.kind == "integration_candidate"
                for artifact in order.artifacts
            ):
                raise ValueError("Integration candidate artifact is missing")
            _require_factory_verification(order, candidate_artifact_id)
            now = time.time()
            updated = replace(
                order,
                status=WorkOrderStatus.READY_TO_MERGE,
                decision=None,
                updated_at=now,
                error="",
                metadata={
                    **order.metadata,
                    "integration_candidate_id": candidate_artifact_id,
                    "integration": dict(metadata),
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "work.ready_to_merge",
                actor=actor,
                data={"artifact_id": candidate_artifact_id, **dict(metadata)},
            )
            return updated

    def block_integration(
        self,
        reference: str,
        *,
        reason: str,
        metadata: dict[str, Any] | None = None,
        actor: str = "integration",
    ) -> WorkOrder:
        """Block delivery without discarding the candidate or task evidence."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status in TERMINAL_WORK_ORDER_STATUSES:
                raise ValueError(f"Cannot block integration from {order.status.value}")
            now = time.time()
            updated = replace(
                order,
                status=WorkOrderStatus.BLOCKED,
                decision=None,
                updated_at=now,
                error=reason,
                metadata={
                    **order.metadata,
                    "integration": {**dict(metadata or {}), "blocked": True},
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "merge.blocked",
                actor=actor,
                data={"reason": reason, **dict(metadata or {})},
            )
            return updated

    def begin_merge(
        self,
        reference: str,
        *,
        candidate_artifact_id: str,
        expected_tree: str,
        actor: str = "human",
    ) -> WorkOrder:
        """Persist merge intent before mutating the target checkout."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status != WorkOrderStatus.READY_TO_MERGE:
                raise ValueError(f"Cannot merge WorkOrder from {order.status.value}")
            if not order.decision or order.decision.verdict != "accepted":
                raise ValueError("Cannot merge until the integration candidate is approved")
            if order.metadata.get("integration_candidate_id") != candidate_artifact_id:
                raise ValueError("Approved integration candidate is no longer current")
            authorization_id = ""
            if "factory" in order.metadata:
                from superqode.factory.release import require_authorization

                actor = require_authorization(order)
                authorization_id = order.metadata["factory_release"]["payload"]["id"]
                receipt = conn.execute(
                    "select used from factory_release_challenges where id=? and work_order_id=?",
                    (authorization_id, order.work_order_id),
                ).fetchone()
                if receipt is None or receipt["used"] != 1:
                    raise ValueError("Release authorization has no consumed challenge receipt")
            now = time.time()
            updated = replace(
                order,
                status=WorkOrderStatus.MERGING,
                updated_at=now,
                metadata={
                    **order.metadata,
                    "merge_intent": {
                        "candidate_artifact_id": candidate_artifact_id,
                        "expected_tree": expected_tree,
                        "actor": actor,
                        "started_at": now,
                        **({"authorization_id": authorization_id} if authorization_id else {}),
                    },
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "merge.started",
                actor=actor,
                data={
                    "artifact_id": candidate_artifact_id,
                    "expected_tree": expected_tree,
                },
            )
            return updated

    def mark_merged(
        self,
        reference: str,
        *,
        result_artifact_id: str,
        metadata: dict[str, Any],
        actor: str = "human",
    ) -> WorkOrder:
        """Close a persisted merge intent after verifying the resulting tree."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status != WorkOrderStatus.MERGING:
                raise ValueError(f"Cannot complete merge from {order.status.value}")
            now = time.time()
            updated = replace(
                order,
                status=WorkOrderStatus.MERGED,
                updated_at=now,
                error="",
                metadata={
                    **order.metadata,
                    "merge_result_id": result_artifact_id,
                    "merge": dict(metadata),
                },
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "work.merged",
                actor=actor,
                data={"artifact_id": result_artifact_id, **dict(metadata)},
            )
            return updated

    def mark_rolled_back(
        self,
        reference: str,
        *,
        result_artifact_id: str,
        reason: str = "",
        actor: str = "human",
    ) -> WorkOrder:
        """Record a verified reversal of a previously merged candidate."""
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status != WorkOrderStatus.MERGED:
                raise ValueError(f"Cannot roll back WorkOrder from {order.status.value}")
            now = time.time()
            decision = WorkOrderDecision(
                verdict="rolled_back",
                decided_at=now,
                actor=actor,
                reason=reason,
                metadata={"previous_verdict": "accepted"},
            )
            updated = replace(
                order,
                status=WorkOrderStatus.ROLLED_BACK,
                decision=decision,
                updated_at=now,
                error=reason,
                metadata={**order.metadata, "rollback_result_id": result_artifact_id},
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "work.rolled_back",
                actor=actor,
                data={"artifact_id": result_artifact_id, "reason": reason},
            )
            return updated

    def accept(
        self,
        reference: str,
        *,
        actor: str = "human",
        reason: str = "",
        expected_candidate_digest: str = "",
        expected_candidate_id: str = "",
    ) -> WorkOrder:
        return self._decide(
            reference,
            "accepted",
            actor=actor,
            reason=reason,
            expected_candidate_digest=expected_candidate_digest,
            expected_candidate_id=expected_candidate_id,
        )

    def reject(
        self,
        reference: str,
        *,
        actor: str = "human",
        reason: str = "",
    ) -> WorkOrder:
        return self._decide(reference, "rejected", actor=actor, reason=reason)

    def cancel(
        self,
        reference: str,
        *,
        actor: str = "human",
        reason: str = "",
    ) -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status in TERMINAL_WORK_ORDER_STATUSES:
                return order
            if order.status == WorkOrderStatus.MERGING:
                raise ValueError("Cannot cancel while a persisted merge is being finalized")
            now = time.time()
            tasks = tuple(
                task
                if task.status in COMPLETED_TASK_STATUSES
                else replace(
                    task,
                    status=WorkTaskStatus.CANCELLED,
                    worker_id="",
                    lease_expires_at=None,
                    ended_at=now,
                    updated_at=now,
                )
                for task in order.tasks
            )
            updated = replace(
                order,
                status=WorkOrderStatus.CANCELLED,
                tasks=tasks,
                updated_at=now,
                error=reason,
                decision=WorkOrderDecision(
                    verdict="cancelled", decided_at=now, actor=actor, reason=reason
                ),
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "work.cancelled",
                actor=actor,
                data={"reason": reason},
            )
            return updated

    def retry_failed_task(self, reference, task_id, *, expected_attempt, actor, reason=""):
        """Explicitly retry a recorded failure; never replay an uncertain invocation."""
        if type(expected_attempt) is not int or expected_attempt < 1:
            raise ValueError("Choose the recorded failed attempt before retrying")
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            task = _find_task(order, task_id)
            if task.status != WorkTaskStatus.FAILED or task.attempts != expected_attempt:
                raise ValueError("Failed task changed; refresh before authorizing a retry")
            if task.attempts >= task.max_attempts:
                raise ValueError("Task exhausted its pinned attempt limit; prepare a new trial")
            if order.decision is not None or order.status != WorkOrderStatus.FAILED:
                raise ValueError("Only an unapproved failed WorkOrder can retry a recorded failure")
            if conn.execute(
                "select 1 from work_invocations where work_order_id=? and task_id=? and status in ('intent','uncertain') limit 1",
                (order.work_order_id, task_id),
            ).fetchone():
                raise ValueError("Reconcile uncertain invocation outcomes before retrying")
            policy = evaluate_work_order_policy(order, phase="admission", task=task)
            if not policy.allowed:
                raise ValueError("WorkOrder budget or policy does not permit retry")
            now = time.time()
            pending = replace(
                task,
                status=WorkTaskStatus.PENDING,
                error="",
                worker_id="",
                lease_expires_at=None,
                heartbeat_at=None,
                ended_at=None,
                updated_at=now,
                metadata={
                    **task.metadata,
                    "retry_authorization": {
                        "id": generate_artifact_id(),
                        "failed_attempt": expected_attempt,
                        "reason": reason,
                    },
                },
            )
            updated = replace(
                order,
                tasks=_replace_task(order.tasks, pending),
                status=WorkOrderStatus.QUEUED,
                error="",
                updated_at=now,
                metadata={**order.metadata, "acceptance_checks_passed": False},
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "task.retry_authorized",
                task_id=task_id,
                actor=actor,
                data={"failed_attempt": expected_attempt, "reason": reason},
            )
            return updated

    def resume(
        self,
        reference: str,
        *,
        task_id: str = "",
        actor: str = "human",
    ) -> WorkOrder:
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if order.status != WorkOrderStatus.BLOCKED:
                raise ValueError(f"Cannot resume WorkOrder from {order.status.value}")
            now = time.time()
            tasks = []
            resumed = False
            for task in order.tasks:
                should_resume = task.status == WorkTaskStatus.BLOCKED and (
                    not task_id or task.task_id == task_id
                )
                if should_resume:
                    resumed = True
                    tasks.append(
                        replace(
                            task,
                            status=WorkTaskStatus.PENDING,
                            error="",
                            worker_id="",
                            lease_expires_at=None,
                            heartbeat_at=None,
                            updated_at=now,
                        )
                    )
                else:
                    tasks.append(task)
            if not resumed and any(task.status not in COMPLETED_TASK_STATUSES for task in tasks):
                raise ValueError("No blocked task matched the resume request")
            resumed_status = (
                WorkOrderStatus.REVIEWING
                if tasks and all(task.status in COMPLETED_TASK_STATUSES for task in tasks)
                else WorkOrderStatus.QUEUED
            )
            updated = replace(
                order,
                status=resumed_status,
                tasks=tuple(tasks),
                decision=None,
                updated_at=now,
                error="",
                metadata={**order.metadata, "acceptance_checks_passed": False},
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "work.resumed",
                task_id=task_id,
                actor=actor,
            )
            return updated

    def _decide(
        self,
        reference: str,
        verdict: str,
        *,
        actor: str,
        reason: str,
        expected_candidate_digest: str = "",
        expected_candidate_id: str = "",
    ) -> WorkOrder:
        target = WorkOrderStatus(verdict)
        with self._transaction() as conn:
            order = self._load_tx(conn, reference)
            if verdict == "accepted":
                if "factory" in order.metadata:
                    if not expected_candidate_digest or not expected_candidate_id:
                        raise ValueError(
                            "Factory approval requires protected acceptance checks and the exact verified candidate id and digest"
                        )
                    _require_factory_verification(order, expected_candidate_id)
                    raise ValueError(
                        "Factory release approval requires a signed challenge; actor labels are not authentication"
                    )
                if expected_candidate_digest or expected_candidate_id:
                    candidate = next(
                        (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"),
                        None,
                    )
                    if (
                        candidate is None
                        or (
                            expected_candidate_digest
                            and candidate.digest != expected_candidate_digest
                        )
                        or (
                            expected_candidate_id and candidate.artifact_id != expected_candidate_id
                        )
                    ):
                        raise ValueError(
                            "Review candidate changed; inspect the current diff before approving"
                        )
                if not order.tasks or any(
                    task.status not in COMPLETED_TASK_STATUSES for task in order.tasks
                ):
                    raise ValueError("Cannot accept until every task has succeeded")
                if order.acceptance_tests and not order.metadata.get("acceptance_checks_passed"):
                    raise ValueError("Cannot accept until WorkOrder acceptance checks pass")
                if order.status not in {
                    WorkOrderStatus.REVIEWING,
                    WorkOrderStatus.CHECKING,
                    WorkOrderStatus.READY_TO_MERGE,
                }:
                    raise ValueError(f"Cannot accept WorkOrder from {order.status.value}")
            elif (
                order.status in TERMINAL_WORK_ORDER_STATUSES
                or order.status == WorkOrderStatus.MERGING
            ):
                raise ValueError(f"Cannot reject WorkOrder from {order.status.value}")
            now = time.time()
            decision = WorkOrderDecision(
                verdict=verdict,
                decided_at=now,
                actor=actor,
                reason=reason,
            )
            updated = replace(
                order,
                status=(
                    WorkOrderStatus.READY_TO_MERGE
                    if verdict == "accepted" and order.status == WorkOrderStatus.READY_TO_MERGE
                    else target
                ),
                decision=decision,
                updated_at=now,
                error="" if verdict == "accepted" else reason,
            )
            self._save_tx(conn, updated)
            self._append_event_tx(
                conn,
                order.work_order_id,
                f"work.{verdict}",
                actor=actor,
                data={"reason": reason},
            )
            return updated

    def _recover_expired_tx(
        self,
        conn: sqlite3.Connection,
        order: WorkOrder,
        *,
        now: float,
        stale_after_seconds: int = 300,
        actor: str = "scheduler",
        exclude_worker_ids: frozenset[str] = frozenset(),
    ) -> WorkOrder:
        changed = False
        tasks: list[WorkOrderTask] = []
        for task in order.tasks:
            if task.worker_id in exclude_worker_ids:
                tasks.append(task)
                continue
            heartbeat_stale = task.heartbeat_at is not None and task.heartbeat_at <= now - max(
                0, stale_after_seconds
            )
            lease_expired = task.lease_expires_at is not None and task.lease_expires_at <= now
            if task.status != WorkTaskStatus.RUNNING or not (lease_expired or heartbeat_stale):
                tasks.append(task)
                continue
            changed = True
            uncertain = conn.execute(
                "select invocation_id from work_invocations where work_order_id=? and task_id=? and status in ('intent','uncertain') and replay_safe=0",
                (order.work_order_id, task.task_id),
            ).fetchall()
            if uncertain:
                order = self._unknown_attempt_usage_tx(conn, order, task)
            retry = task.attempts < task.max_attempts and not uncertain
            recovered = replace(
                task,
                status=WorkTaskStatus.BLOCKED
                if uncertain
                else (WorkTaskStatus.PENDING if retry else WorkTaskStatus.FAILED),
                worker_id="",
                lease_expires_at=None,
                heartbeat_at=None,
                ended_at=None if retry else now,
                updated_at=now,
                error=(
                    "Uncertain invocation outcome; reconcile before resuming"
                    if uncertain
                    else f"Worker lease expired after attempt {task.attempts}"
                ),
                metadata={**task.metadata, "recovered_from_worker": task.worker_id},
            )
            tasks.append(recovered)
            self._append_event_tx(
                conn,
                order.work_order_id,
                "task.recovery_blocked"
                if uncertain
                else ("task.recovered" if retry else "task.lease_failed"),
                task_id=task.task_id,
                actor=actor,
                data={"worker_id": task.worker_id, "attempt": task.attempts},
            )
        if not changed:
            return order
        updated = self._refresh_order(replace(order, tasks=tuple(tasks), updated_at=now))
        self._save_tx(conn, updated)
        return updated

    @staticmethod
    def _refresh_order(order: WorkOrder) -> WorkOrder:
        statuses = {task.status for task in order.tasks}
        if order.tasks and statuses <= COMPLETED_TASK_STATUSES:
            status = WorkOrderStatus.REVIEWING
            error = ""
        elif WorkTaskStatus.FAILED in statuses:
            status = WorkOrderStatus.FAILED
            error = next((task.error for task in order.tasks if task.error), "Task failed")
        elif WorkTaskStatus.BLOCKED in statuses:
            status = WorkOrderStatus.BLOCKED
            error = next((task.error for task in order.tasks if task.error), "Task blocked")
        elif WorkTaskStatus.RUNNING in statuses:
            status = WorkOrderStatus.RUNNING
            error = ""
        else:
            status = WorkOrderStatus.QUEUED
            error = ""
        return replace(order, status=status, error=error)

    def _unknown_attempt_usage_tx(self, conn, order, task):
        receipt = f"uncertain-attempt:{task.attempts}"
        if any(
            a.kind == "usage"
            and a.task_id == task.task_id
            and a.metadata.get("invocation_id") == receipt
            for a in order.artifacts
        ):
            return order
        usage = WorkOrderUsage(task_id=task.task_id, attempt=task.attempts, observed_at=time.time())
        artifact = WorkArtifact(
            artifact_id=generate_artifact_id(),
            kind="usage",
            created_at=time.time(),
            task_id=task.task_id,
            metadata={"usage": usage.to_dict(), "invocation_id": receipt, "uncertain": True},
        )
        updated = replace(order, artifacts=(*order.artifacts, artifact))
        self._append_event_tx(
            conn,
            order.work_order_id,
            "usage.uncertain",
            task_id=task.task_id,
            actor="recovery",
            data={"attempt": task.attempts, "usage": None},
        )
        return updated

    def _validate_order(self, order: WorkOrder) -> None:
        if not order.work_order_id.strip():
            raise ValueError("work_order_id is required")
        if not order.goal.strip():
            raise ValueError("WorkOrder goal is required")
        ids = [task.task_id for task in order.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("WorkOrder task ids must be unique")
        known = set(ids)
        if order.budget.max_risk:
            normalize_risk(order.budget.max_risk)
        for task in order.tasks:
            if not task.task_id.strip():
                raise ValueError("WorkOrder task id is required")
            if task.task_id in task.dependencies:
                raise ValueError(f"Task {task.task_id} cannot depend on itself")
            if task.risk:
                normalize_risk(task.risk)
            missing = set(task.dependencies) - known
            if missing:
                raise ValueError(
                    f"Task {task.task_id} has unknown dependencies: {', '.join(sorted(missing))}"
                )
        self._assert_acyclic(order.tasks)

    @staticmethod
    def _assert_acyclic(tasks: tuple[WorkOrderTask, ...]) -> None:
        dependencies = {task.task_id: set(task.dependencies) for task in tasks}
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visited:
                return
            if task_id in visiting:
                raise ValueError(f"WorkOrder task dependency cycle includes {task_id}")
            visiting.add(task_id)
            for dependency in dependencies.get(task_id, set()):
                visit(dependency)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in dependencies:
            visit(task_id)

    @staticmethod
    def _assert_running_owner(
        task: WorkOrderTask, worker_id: str, *, attempt: int | None = None
    ) -> None:
        if task.status != WorkTaskStatus.RUNNING:
            raise ValueError(f"Task {task.task_id} is not running")
        if not worker_id or task.worker_id != worker_id:
            raise ValueError(
                f"Task {task.task_id} is leased to {task.worker_id or '<nobody>'}, not {worker_id}"
            )
        if attempt is not None and task.attempts != attempt:
            raise ValueError("Stale worker attempt cannot commit to the current lease")
        if task.lease_expires_at is not None and task.lease_expires_at <= time.time():
            raise ValueError("Worker lease expired; recover ownership before committing")

    def _initialize(self) -> None:
        from superqode.factory.maintenance import store_transaction

        with store_transaction(self.path):
            self._initialize_schema()

    def _initialize_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.executescript(
                """
                create table if not exists work_orders (
                    work_order_id text primary key,
                    status text not null,
                    goal text not null,
                    created_at real not null,
                    updated_at real not null,
                    payload text not null
                );
                create index if not exists idx_work_orders_status_created
                    on work_orders(status, created_at);
                create table if not exists work_submissions (
                    request_id text primary key,
                    work_order_id text not null unique,
                    fingerprint text not null,
                    foreign key(work_order_id) references work_orders(work_order_id)
                );
                create table if not exists factory_release_challenges (
                    id text primary key, work_order_id text not null,
                    payload text not null, created real not null, used integer not null default 0,
                    foreign key(work_order_id) references work_orders(work_order_id)
                );
                create table if not exists work_order_events (
                    sequence integer primary key autoincrement,
                    event_id text not null unique,
                    work_order_id text not null,
                    type text not null,
                    created_at real not null,
                    task_id text not null default '',
                    actor text not null default '',
                    data text not null default '{}',
                    foreign key(work_order_id) references work_orders(work_order_id)
                );
                create index if not exists idx_work_order_events_order_sequence
                    on work_order_events(work_order_id, sequence);
                create table if not exists work_programs (
                    work_order_id text not null, task_id text not null,
                    program_id text not null, fingerprint text not null,
                    workspace text not null, revision integer not null,
                    worker_id text not null, attempt integer not null,
                    state text not null, checkpoint blob,
                    checkpoint_sha256 text not null, metadata text not null,
                    result text, updated_at real not null,
                    primary key(work_order_id, task_id, program_id),
                    foreign key(work_order_id) references work_orders(work_order_id)
                );
                create table if not exists work_invocations (
                    work_order_id text not null, task_id text not null,
                    invocation_id text not null, operation text not null,
                    fingerprint text not null, replay_safe integer not null default 0,
                    worker_id text not null, attempt integer not null,
                    status text not null, workspace text not null default '',
                    result text, updated_at real not null,
                    primary key(work_order_id, task_id, invocation_id),
                    foreign key(work_order_id) references work_orders(work_order_id)
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        if getattr(self, "_read_only", False):
            conn = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=5)
            conn.row_factory = sqlite3.Row
            conn.execute("pragma query_only = on")
            return conn
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("pragma foreign_keys = on")
        conn.execute("pragma journal_mode = wal")
        conn.execute("pragma synchronous = full")
        return conn

    @contextmanager
    def _transaction(self):
        from superqode.factory.maintenance import store_transaction

        with store_transaction(self.path):
            with _ImmediateTransaction(self._connect()) as connection:
                yield connection

    def _load_tx(self, conn: sqlite3.Connection, reference: str) -> WorkOrder:
        normalized = reference.strip()
        if not normalized:
            raise ValueError("WorkOrder id is required")
        exact = conn.execute(
            "select payload from work_orders where work_order_id = ?", (normalized,)
        ).fetchone()
        if exact is not None:
            return WorkOrder.from_dict(json.loads(exact["payload"]))
        matches = conn.execute(
            "select payload from work_orders where work_order_id like ? order by created_at desc",
            (f"{normalized}%",),
        ).fetchall()
        if not matches:
            raise KeyError(f"Unknown WorkOrder: {reference}")
        if len(matches) > 1:
            raise ValueError(f"Ambiguous WorkOrder prefix: {reference}")
        return WorkOrder.from_dict(json.loads(matches[0]["payload"]))

    def _list_tx(
        self,
        conn: sqlite3.Connection,
        *,
        statuses: tuple[WorkOrderStatus, ...],
        ascending: bool = False,
    ) -> list[WorkOrder]:
        placeholders = ", ".join("?" for _ in statuses)
        direction = "asc" if ascending else "desc"
        rows = conn.execute(
            f"select payload from work_orders where status in ({placeholders}) "
            f"order by created_at {direction}",
            tuple(item.value for item in statuses),
        )
        return [WorkOrder.from_dict(json.loads(row["payload"])) for row in rows]

    def _save_tx(self, conn: sqlite3.Connection, order: WorkOrder) -> None:
        conn.execute(
            """
            update work_orders set status = ?, goal = ?, updated_at = ?, payload = ?
            where work_order_id = ?
            """,
            (
                order.status.value,
                order.goal,
                order.updated_at,
                json.dumps(order.to_dict(), sort_keys=True),
                order.work_order_id,
            ),
        )

    @staticmethod
    def _row(order: WorkOrder) -> tuple[Any, ...]:
        return (
            order.work_order_id,
            order.status.value,
            order.goal,
            order.created_at,
            order.updated_at,
            json.dumps(order.to_dict(), sort_keys=True),
        )

    @staticmethod
    def _append_event_tx(
        conn: sqlite3.Connection,
        work_order_id: str,
        event_type: str,
        *,
        task_id: str = "",
        actor: str = "",
        data: dict[str, Any] | None = None,
    ) -> WorkOrderEvent:
        event = WorkOrderEvent(
            event_id=generate_event_id(),
            work_order_id=work_order_id,
            type=event_type,
            created_at=time.time(),
            task_id=task_id,
            actor=actor,
            data=dict(data or {}),
        )
        cursor = conn.execute(
            """
            insert into work_order_events
                (event_id, work_order_id, type, created_at, task_id, actor, data)
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.event_id,
                event.work_order_id,
                event.type,
                event.created_at,
                event.task_id,
                event.actor,
                json.dumps(event.data, sort_keys=True),
            ),
        )
        return replace(event, sequence=cursor.lastrowid)


class _ImmediateTransaction:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("begin immediate")
        return self.conn

    def __exit__(self, exc_type, exc, traceback) -> None:
        try:
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
        finally:
            self.conn.close()


def _require_factory_verification(order: WorkOrder, candidate_id: str) -> None:
    if "factory" not in order.metadata:
        return
    receipt = order.metadata.get("factory_verification", {})
    artifact = next(
        (
            a
            for a in order.artifacts
            if a.artifact_id == receipt.get("artifact_id") and a.kind == "factory_verification"
        ),
        None,
    )
    candidate = next(
        (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
    )
    if receipt.get("state") != "passed" or artifact is None or candidate is None:
        raise ValueError("Factory requires passing protected verification for the exact candidate")
    report = json.loads(artifact.content)
    binding = report.get("binding", {})
    if (
        artifact.digest != "sha256:" + hashlib.sha256(artifact.content.encode()).hexdigest()
        or report.get("status") != "passed"
        or not report.get("isolation_applied")
        or binding != receipt.get("binding")
        or binding.get("candidate_id") != candidate_id
        or candidate_id != candidate.artifact_id
        or binding.get("candidate_digest") != candidate.digest
        or binding.get("candidate_tree") != candidate.metadata.get("candidate_tree")
        or binding.get("factory_digest") != order.metadata["factory"].get("snapshot_digest")
        or candidate.digest != hashlib.sha256(candidate.content.encode()).hexdigest()
        or candidate.metadata.get("digest") != candidate.digest
    ):
        raise ValueError("Factory verification does not match the current candidate")


def _gate_assignment(task: WorkOrderTask, gate_digest: str) -> dict:
    value = task.metadata.get("factory_gate_assignment") or {}
    return value if value.get("gate_digest") == gate_digest else {}


def _human_gate_digest(order: WorkOrder, task: WorkOrderTask) -> str:
    """Bind continuation to the stage, pinned factory and completed-run evidence."""
    completed = [item for item in order.tasks if item.status in COMPLETED_TASK_STATUSES]
    completed_ids = {item.task_id for item in completed}
    payload = {
        "work_order_id": order.work_order_id,
        "goal": order.goal,
        "factory": order.metadata.get("factory"),
        "stage": {
            key: task.to_dict()[key]
            for key in (
                "task_id",
                "goal",
                "role",
                "harness",
                "dependencies",
                "acceptance_tests",
            )
        },
        "completed": [item.to_dict() for item in completed],
        "artifacts": [
            artifact.to_dict()
            for artifact in order.artifacts
            if artifact.task_id in completed_ids or not artifact.task_id
        ],
    }
    return (
        "sha256:"
        + hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()
    )


def _submission_fingerprint(order: WorkOrder, *, queue: bool) -> str:
    """Hash declared inputs, excluding generated IDs, timestamps and run state."""
    payload = order.to_dict()
    for key in (
        "work_order_id",
        "created_at",
        "updated_at",
        "status",
        "artifacts",
        "decision",
        "error",
    ):
        payload.pop(key)
    for task in payload["tasks"]:
        for key in (
            "created_at",
            "updated_at",
            "status",
            "attempts",
            "worker_id",
            "lease_expires_at",
            "heartbeat_at",
            "started_at",
            "ended_at",
            "session_id",
            "run_id",
            "error",
        ):
            task.pop(key)
    return hashlib.sha256(
        json.dumps(
            {"contract": payload, "queue": queue},
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def _find_task(order: WorkOrder, task_id: str) -> WorkOrderTask:
    matches = [task for task in order.tasks if task.task_id == task_id]
    if not matches:
        raise KeyError(f"Unknown task {task_id!r} in WorkOrder {order.work_order_id}")
    return matches[0]


def _replace_task(
    tasks: tuple[WorkOrderTask, ...], replacement: WorkOrderTask
) -> tuple[WorkOrderTask, ...]:
    return tuple(replacement if task.task_id == replacement.task_id else task for task in tasks)
