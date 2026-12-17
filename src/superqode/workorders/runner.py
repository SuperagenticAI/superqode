"""Execute leased WorkOrder tasks through existing SuperQode harnesses."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from superqode.providers.model_specs import split_provider_model_ref
from superqode.workspace.change_summary import (
    FileChange,
    WorkspaceChangeSnapshot,
    capture_workspace_changes,
    summarize_workspace_changes,
)

from .models import WorkOrder, WorkOrderStatus, WorkOrderTask, WorkTaskRole
from .store import WorkOrderStore
from .usage import usage_from_result
from .recovery import RecoveryScope, input_fingerprint, recovery_scope, workspace_fingerprint


@dataclass(frozen=True)
class WorkTaskExecution:
    """Result of one scheduler claim and harness execution."""

    work_order_id: str
    task_id: str
    status: str
    worker_id: str
    run_id: str = ""
    session_id: str = ""
    content: str = ""
    error: str = ""
    usage: dict[str, Any] | None = None
    policy: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "work_order_id": self.work_order_id,
            "task_id": self.task_id,
            "status": self.status,
            "worker_id": self.worker_id,
            "run_id": self.run_id,
            "session_id": self.session_id,
            "content": self.content,
            "error": self.error,
            "usage": dict(self.usage or {}),
            "policy": dict(self.policy or {}),
        }


@dataclass(frozen=True)
class WorkTaskWorkspace:
    """Repository location allocated to one worker task."""

    path: Path
    isolation: str
    base_commit: str = ""
    baseline_tree: str = ""
    source_tree: str = ""
    workspace_id: str = ""
    scope: str = "task"
    integration_path: Path | None = None
    hidden_paths: tuple[str, ...] = ()
    worker_boundary: str = ""


class _WorkOrderCancelled(Exception):
    """Raised after the durable WorkOrder cancellation signal is observed."""


class _RecoveryRequired(ValueError):
    """An existing invocation cannot safely advance without reconciliation."""


_PATCH_ROLES = frozenset({WorkTaskRole.IMPLEMENTER, WorkTaskRole.SYNTHESIZER, WorkTaskRole.CUSTOM})
_EVIDENCE_ONLY_ROLES = frozenset(
    {WorkTaskRole.INVESTIGATOR, WorkTaskRole.REVIEWER, WorkTaskRole.TESTER}
)


async def run_next_task(
    store: WorkOrderStore,
    *,
    work_order_id: str = "",
    worker_id: str = "",
    lease_seconds: int = 300,
    provider: str = "",
    model: str = "",
    runtime: str = "",
    sandbox: str = "",
    isolation: str = "auto",
    retry: bool = True,
) -> WorkTaskExecution | None:
    """Claim and execute one dependency-ready WorkOrder task."""
    worker = worker_id.strip() or f"local-{os.getpid()}"
    claimed = store.claim_next_task(
        worker_id=worker,
        reference=work_order_id,
        lease_seconds=lease_seconds,
    )
    if claimed is None:
        return None
    order, task = claimed
    return await execute_claimed_task(
        store,
        order=order,
        task=task,
        worker_id=worker,
        lease_seconds=lease_seconds,
        provider=provider,
        model=model,
        runtime=runtime,
        sandbox=sandbox,
        isolation=isolation,
        retry=retry,
    )


async def execute_claimed_task(
    store: WorkOrderStore,
    *,
    order: WorkOrder,
    task: WorkOrderTask,
    worker_id: str,
    lease_seconds: int = 300,
    provider: str = "",
    model: str = "",
    runtime: str = "",
    sandbox: str = "",
    isolation: str = "auto",
    retry: bool = True,
) -> WorkTaskExecution:
    """Keep offline capture outside the complete Factory task execution."""
    from contextlib import nullcontext
    from superqode.factory.runtime import is_factory_order
    from superqode.factory.maintenance import execution

    guard = execution(order.repository) if is_factory_order(order) else nullcontext()
    # Factory runs can wait about a minute for the first token. Interactive
    # chat leaves this unset and stays on Doubleword realtime.
    from superqode.providers.doubleword import async_tier

    tier = async_tier() if is_factory_order(order) else nullcontext()
    with guard, tier:
        return await _execute_claimed_task(
            store,
            order=order,
            task=task,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            provider=provider,
            model=model,
            runtime=runtime,
            sandbox=sandbox,
            isolation=isolation,
            retry=retry,
        )


async def _execute_claimed_task(
    store: WorkOrderStore,
    *,
    order: WorkOrder,
    task: WorkOrderTask,
    worker_id: str,
    lease_seconds: int = 300,
    provider: str = "",
    model: str = "",
    runtime: str = "",
    sandbox: str = "",
    isolation: str = "auto",
    retry: bool = True,
) -> WorkTaskExecution:
    """Run a previously claimed task and close its lease with evidence."""
    stop_heartbeat = asyncio.Event()
    heartbeat = asyncio.create_task(
        _heartbeat_loop(
            store,
            order.work_order_id,
            task.task_id,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            stop=stop_heartbeat,
            attempt=task.attempts,
        )
    )
    workspace: WorkTaskWorkspace | None = None
    baseline = WorkspaceChangeSnapshot()
    usage_payload: dict[str, Any] = {}
    policy_payload: dict[str, Any] = {}
    try:
        from superqode.factory.runtime import is_factory_order, validate_factory_order

        if is_factory_order(order):
            if any((provider, model, runtime, sandbox)) or isolation == "none":
                raise _RecoveryRequired(
                    "Factory workers cannot override pinned inference or worktree isolation"
                )
            try:
                await asyncio.to_thread(validate_factory_order, order, store=store)
            except (ValueError, OSError) as exc:
                raise _RecoveryRequired(str(exc)) from exc
            isolation = "worktree"
        workspace = await _prepare_task_workspace(store, order, task, isolation=isolation)
        baseline = await asyncio.to_thread(capture_workspace_changes, workspace.path)
        prior_workspace = next(
            (
                artifact
                for artifact in store.get(order.work_order_id).artifacts
                if artifact.kind == "workspace"
                and artifact.task_id == task.task_id
                and artifact.path == str(workspace.path)
                and "change_baseline" in artifact.metadata
            ),
            None,
        )
        if prior_workspace is not None:
            baseline = WorkspaceChangeSnapshot(
                files={
                    path: FileChange(**value)
                    for path, value in prior_workspace.metadata["change_baseline"].items()
                }
            )
        store.add_artifact(
            order.work_order_id,
            kind="workspace",
            task_id=task.task_id,
            path=str(workspace.path),
            metadata={
                "isolation": workspace.isolation,
                "change_baseline": {path: asdict(value) for path, value in baseline.files.items()},
                "base_commit": workspace.base_commit,
                "baseline_tree": workspace.baseline_tree,
                "source_tree": workspace.source_tree,
                "workspace_id": workspace.workspace_id,
                "scope": workspace.scope,
                "integration_workspace": str(workspace.integration_path or ""),
                **(
                    {
                        "evaluators_hidden": True,
                        "hidden_paths": list(workspace.hidden_paths),
                        "sandbox_masking": _sandbox_masking_active(),
                        "worker_boundary": workspace.worker_boundary,
                        **_credential_boundary_evidence(
                            allow_network=_task_allows_network(order, task.task_id)
                        ),
                    }
                    if workspace.hidden_paths
                    else {}
                ),
            },
            actor=worker_id,
        )
        timeout = _remaining_time_budget(order)
        retry_authorization = task.metadata.get("retry_authorization", {})
        if not isinstance(retry_authorization, dict):
            retry_authorization = {}
        retry_namespace = (
            str(retry_authorization.get("id", ""))
            if task.attempts > 1 and retry_authorization.get("failed_attempt") == task.attempts - 1
            else ""
        )
        invocation_id = "harness-task-" + retry_namespace if retry_namespace else "harness-task"
        from superqode.factory.contracts import preflight as handoff_preflight

        handoffs = await asyncio.to_thread(handoff_preflight, order, task, workspace.path)
        from superqode.harness import resolve_harness

        resolved_spec = resolve_harness(task.harness or order.harness, root=workspace.path).spec
        fingerprint = input_fingerprint(
            {
                "goal": task.goal,
                "role": task.role.value,
                "harness": task.harness or order.harness,
                "provider": provider or task.provider,
                "model": model or task.model,
                "runtime": runtime or task.runtime,
                "sandbox": sandbox,
                "environment": {
                    key: os.getenv(key, "") for key in ("SUPERQODE_PROVIDER", "SUPERQODE_MODEL")
                },
                "order_goal": order.goal,
                "acceptance_tests": order.acceptance_tests,
                "resolved_spec": asdict(resolved_spec),
                "recovery_contract": 1,
                **({"factory_handoffs": handoffs} if task.metadata.get("factory_contract") else {}),
            }
        )
        guard = await asyncio.to_thread(
            workspace_fingerprint, workspace.path, exclude_paths=(store.path,)
        )
        if store.get(order.work_order_id).status == WorkOrderStatus.CANCELLED:
            raise _WorkOrderCancelled()
        try:
            admission = store.begin_invocation(
                order.work_order_id,
                task.task_id,
                worker_id=worker_id,
                attempt=task.attempts,
                invocation_id=invocation_id,
                operation="harness.task",
                fingerprint=fingerprint,
                replay_safe=(
                    resolved_spec.runtime.backend == "pipy"
                    and resolved_spec.runtime.config.get("recovery", {}).get("enabled") is True
                    and resolved_spec.workflow.mode.value == "single"
                ),
                workspace=guard,
            )
        except ValueError as exc:
            raise _RecoveryRequired(str(exc)) from exc

        async def execute_or_reuse():
            if admission["action"] == "reuse":
                return admission["result"]
            with recovery_scope(
                RecoveryScope(
                    store,
                    order.work_order_id,
                    task.task_id,
                    worker_id,
                    task.attempts,
                    invocation_namespace=retry_namespace,
                )
            ):
                from superqode.factory.protection import (
                    hidden_paths_scope,
                    mask_targets,
                    worker_scope,
                )

                masked = (
                    await asyncio.to_thread(mask_targets, store.get(order.work_order_id))
                    if workspace.hidden_paths
                    else ()
                )
                if workspace.hidden_paths:
                    network = _task_allows_network(order, task.task_id)
                    boundary = worker_scope(workspace.path, order.repository, allow_network=network)
                else:
                    boundary = contextlib.nullcontext()
                trace_kwargs = {}
                if is_factory_order(order):
                    from superqode.factory.supertrace import observer

                    trace_kwargs["event_callback"] = observer(store, order, task)
                with hidden_paths_scope(masked), boundary:
                    outcome = await _execute_harness_task(
                        order,
                        task,
                        provider=provider,
                        model=model,
                        runtime=runtime,
                        sandbox=sandbox,
                        working_directory=workspace.path,
                        **trace_kwargs,
                    )
                if outcome.get("protected_access"):
                    store.add_artifact(
                        order.work_order_id,
                        kind="factory_protected_access",
                        task_id=task.task_id,
                        content=json.dumps({"tools": outcome["protected_access"]}, sort_keys=True),
                        metadata={"denied": True},
                        actor=worker_id,
                    )
                if outcome.get("stopped_reason") == "recovery_required":
                    raise _RecoveryRequired(outcome.get("error") or "PiPy requires reconciliation")
            end_guard = await asyncio.to_thread(
                workspace_fingerprint, workspace.path, exclude_paths=(store.path,)
            )
            store.finish_invocation(
                order.work_order_id,
                task.task_id,
                worker_id=worker_id,
                attempt=task.attempts,
                invocation_id=invocation_id,
                result=outcome,
                workspace=end_guard,
            )
            return outcome

        execution = execute_or_reuse()
        execution_started = time.monotonic()
        result = await _await_harness_or_cancellation(
            store,
            order.work_order_id,
            execution,
            timeout=timeout,
        )
        latency_ms = int((time.monotonic() - execution_started) * 1000)
        status = str(result.get("stopped_reason") or "complete")
        run_id = str(result.get("run_id") or "")
        session_id = str(result.get("session_id") or "")
        content = str(result.get("content") or "")
        usage = usage_from_result(result, task=task, latency_ms=latency_ms)
        usage_payload = usage.to_dict()
        _, policy_decision = store.record_usage(
            order.work_order_id,
            usage,
            actor=worker_id,
            invocation_id=invocation_id,
        )
        policy_payload = policy_decision.to_dict()
        if is_factory_order(order):
            try:
                await asyncio.to_thread(
                    validate_factory_order, store.get(order.work_order_id), store=store
                )
            except (ValueError, OSError) as exc:
                raise _RecoveryRequired(str(exc)) from exc
        await _record_workspace_evidence(
            store,
            order,
            task,
            worker_id=worker_id,
            workspace=workspace,
            baseline=baseline,
        )
        if not policy_decision.allowed:
            store.block_task(
                order.work_order_id,
                task.task_id,
                worker_id=worker_id,
                attempt=task.attempts,
                reason=policy_decision.reason,
                run_id=run_id,
                session_id=session_id,
            )
            return WorkTaskExecution(
                work_order_id=order.work_order_id,
                task_id=task.task_id,
                status="blocked",
                worker_id=worker_id,
                run_id=run_id,
                session_id=session_id,
                content=content,
                error=policy_decision.reason,
                usage=usage_payload,
                policy=policy_payload,
            )
        if status == "needs_approval":
            store.add_artifact(
                order.work_order_id,
                kind="agent_result",
                task_id=task.task_id,
                content=content,
                metadata={"run_id": run_id, "session_id": session_id, "status": status},
                actor=worker_id,
            )
            store.block_task(
                order.work_order_id,
                task.task_id,
                worker_id=worker_id,
                attempt=task.attempts,
                reason="Harness run needs approval",
                run_id=run_id,
                session_id=session_id,
            )
            return WorkTaskExecution(
                work_order_id=order.work_order_id,
                task_id=task.task_id,
                status="blocked",
                worker_id=worker_id,
                run_id=run_id,
                session_id=session_id,
                content=content,
                error="Harness run needs approval",
                usage=usage_payload,
                policy=policy_payload,
            )
        if status == "cancelled":
            error = str(result.get("error") or "Harness run was cancelled")
            if store.get(order.work_order_id).status != WorkOrderStatus.CANCELLED:
                store.cancel(order.work_order_id, actor=worker_id, reason=error)
            return WorkTaskExecution(
                work_order_id=order.work_order_id,
                task_id=task.task_id,
                status="cancelled",
                worker_id=worker_id,
                run_id=run_id,
                session_id=session_id,
                content=content,
                error=error,
                usage=usage_payload,
                policy=policy_payload,
            )
        if status in {"error", "failed"}:
            error = str(result.get("error") or f"Harness stopped with {status}")
            store.fail_task(
                order.work_order_id,
                task.task_id,
                worker_id=worker_id,
                attempt=task.attempts,
                error=error,
                retry=retry,
                run_id=run_id,
            )
            return WorkTaskExecution(
                work_order_id=order.work_order_id,
                task_id=task.task_id,
                status="failed",
                worker_id=worker_id,
                run_id=run_id,
                session_id=session_id,
                content=content,
                error=error,
                usage=usage_payload,
                policy=policy_payload,
            )
        store.add_artifact(
            order.work_order_id,
            kind="agent_result",
            task_id=task.task_id,
            content=content,
            metadata={
                "run_id": run_id,
                "session_id": session_id,
                "harness": result.get("harness") or task.harness or order.harness,
                "provider": result.get("provider") or "",
                "model": result.get("model") or "",
                "runtime": result.get("runtime") or "",
                "workspace": str(workspace.path),
                "isolation": workspace.isolation,
                "role": task.role.value,
            },
            actor=worker_id,
        )
        from .evidence import evidence_config, publish_evidence

        if evidence_config(order).get("enabled") is True:
            try:
                await asyncio.to_thread(
                    publish_evidence,
                    store,
                    order,
                    task,
                    content,
                    workspace.path,
                    actor=worker_id,
                    supporting=result.get("supporting_evidence", ()),
                )
            except (OSError, ValueError, PermissionError, sqlite3.Error):
                # A failed optional publication cannot establish reusable evidence.
                store.add_artifact(
                    order.work_order_id,
                    kind="evidence_unavailable",
                    task_id=task.task_id,
                    metadata={"reason": "publication_failed"},
                    actor=worker_id,
                )
        role_error, role_metadata = await _enforce_role_contract(
            store,
            order,
            task,
            workspace=workspace,
            content=content,
            result=result,
            worker_id=worker_id,
        )
        if role_error:
            store.block_task(
                order.work_order_id,
                task.task_id,
                worker_id=worker_id,
                attempt=task.attempts,
                reason=role_error,
                run_id=run_id,
                session_id=session_id,
            )
            return WorkTaskExecution(
                work_order_id=order.work_order_id,
                task_id=task.task_id,
                status="blocked",
                worker_id=worker_id,
                run_id=run_id,
                session_id=session_id,
                content=content,
                error=role_error,
                usage=usage_payload,
                policy=policy_payload,
            )
        from superqode.factory.contracts import publish as publish_stage_outputs

        handoff_metadata = await asyncio.to_thread(
            publish_stage_outputs,
            store,
            order,
            task,
            result,
            content,
            workspace.path,
            actor=worker_id,
            expected_inputs=handoffs,
        )
        integration_metadata: dict[str, Any] = {}
        if (
            task.role in _PATCH_ROLES
            and workspace.isolation == "worktree"
            and workspace.scope == "task"
        ):
            from .integration import integrate_task_workspace

            integration = await asyncio.to_thread(
                integrate_task_workspace,
                store,
                order.work_order_id,
                task_id=task.task_id,
                task_workspace=workspace.path,
                baseline_tree=workspace.baseline_tree,
                actor=worker_id,
            )
            integration_metadata = integration.to_dict()
            if integration.conflicts:
                reason = "Task patch conflicts during integration: " + ", ".join(
                    integration.conflicts
                )
                store.block_task(
                    order.work_order_id,
                    task.task_id,
                    worker_id=worker_id,
                    attempt=task.attempts,
                    reason=reason,
                    run_id=run_id,
                    session_id=session_id,
                )
                return WorkTaskExecution(
                    work_order_id=order.work_order_id,
                    task_id=task.task_id,
                    status="blocked",
                    worker_id=worker_id,
                    run_id=run_id,
                    session_id=session_id,
                    content=content,
                    error=reason,
                    usage=usage_payload,
                    policy=policy_payload,
                )
        store.complete_task(
            order.work_order_id,
            task.task_id,
            worker_id=worker_id,
            attempt=task.attempts,
            run_id=run_id,
            session_id=session_id,
            metadata={
                "harness_execution": result,
                "task_integration": integration_metadata,
                "role_result": role_metadata,
                **handoff_metadata,
            },
        )
        return WorkTaskExecution(
            work_order_id=order.work_order_id,
            task_id=task.task_id,
            status="succeeded",
            worker_id=worker_id,
            run_id=run_id,
            session_id=session_id,
            content=content,
            usage=usage_payload,
            policy=policy_payload,
        )
    except _RecoveryRequired as exc:
        store.block_task(
            order.work_order_id,
            task.task_id,
            worker_id=worker_id,
            attempt=task.attempts,
            reason=str(exc),
        )
        return WorkTaskExecution(
            work_order_id=order.work_order_id,
            task_id=task.task_id,
            status="blocked",
            worker_id=worker_id,
            error=str(exc),
        )
    except _WorkOrderCancelled:
        await _record_workspace_evidence(
            store,
            order,
            task,
            worker_id=worker_id,
            workspace=workspace,
            baseline=baseline,
        )
        return WorkTaskExecution(
            work_order_id=order.work_order_id,
            task_id=task.task_id,
            status="cancelled",
            worker_id=worker_id,
            error="WorkOrder was cancelled",
            usage=usage_payload,
            policy=policy_payload,
        )
    except asyncio.TimeoutError:
        error = "WorkOrder time budget expired during harness execution"
        await _record_workspace_evidence(
            store,
            order,
            task,
            worker_id=worker_id,
            workspace=workspace,
            baseline=baseline,
        )
        failed_order = store.fail_task(
            order.work_order_id,
            task.task_id,
            worker_id=worker_id,
            error=error,
            retry=False,
            attempt=task.attempts,
        )
        return WorkTaskExecution(
            work_order_id=order.work_order_id,
            task_id=task.task_id,
            status="blocked" if failed_order.status == WorkOrderStatus.BLOCKED else "failed",
            worker_id=worker_id,
            error=error,
            usage=usage_payload,
            policy=policy_payload,
        )
    except Exception as exc:
        error = str(exc)
        await _record_workspace_evidence(
            store,
            order,
            task,
            worker_id=worker_id,
            workspace=workspace,
            baseline=baseline,
        )
        failed_order = store.fail_task(
            order.work_order_id,
            task.task_id,
            worker_id=worker_id,
            error=error,
            retry=retry,
            attempt=task.attempts,
        )
        return WorkTaskExecution(
            work_order_id=order.work_order_id,
            task_id=task.task_id,
            status="blocked" if failed_order.status == WorkOrderStatus.BLOCKED else "failed",
            worker_id=worker_id,
            error=error,
            usage=usage_payload,
            policy=policy_payload,
        )
    finally:
        stop_heartbeat.set()
        heartbeat.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await heartbeat


async def run_until_idle(
    store: WorkOrderStore,
    *,
    work_order_id: str,
    worker_id: str = "",
    max_tasks: int = 0,
    lease_seconds: int = 300,
    provider: str = "",
    model: str = "",
    runtime: str = "",
    sandbox: str = "",
    isolation: str = "auto",
    retry: bool = True,
) -> list[WorkTaskExecution]:
    """Execute dependency-ready tasks in bounded parallel batches until a gate."""
    results: list[WorkTaskExecution] = []
    while max_tasks <= 0 or len(results) < max_tasks:
        current = store.get(work_order_id)
        if current.status in {
            WorkOrderStatus.REVIEWING,
            WorkOrderStatus.CHECKING,
            WorkOrderStatus.READY_TO_MERGE,
            WorkOrderStatus.MERGING,
            WorkOrderStatus.BLOCKED,
            WorkOrderStatus.ACCEPTED,
            WorkOrderStatus.MERGED,
            WorkOrderStatus.ROLLED_BACK,
            WorkOrderStatus.REJECTED,
            WorkOrderStatus.FAILED,
            WorkOrderStatus.CANCELLED,
        }:
            break
        width = max(1, current.budget.max_workers or 1)
        if max_tasks > 0:
            width = min(width, max_tasks - len(results))
        base_worker = worker_id.strip() or f"local-{os.getpid()}"
        batch = await asyncio.gather(
            *(
                run_next_task(
                    store,
                    work_order_id=work_order_id,
                    worker_id=(base_worker if width == 1 else f"{base_worker}-{slot + 1}"),
                    lease_seconds=lease_seconds,
                    provider=provider,
                    model=model,
                    runtime=runtime,
                    sandbox=sandbox,
                    isolation=isolation,
                    retry=retry,
                )
                for slot in range(width)
            )
        )
        completed = [result for result in batch if result is not None]
        if not completed:
            break
        results.extend(completed)
        if any(result.status == "blocked" for result in completed):
            break
    return results


async def _execute_harness_task(
    order: WorkOrder,
    task: WorkOrderTask,
    *,
    provider: str,
    model: str,
    runtime: str,
    sandbox: str,
    working_directory: Path,
    event_callback=None,
) -> dict[str, Any]:
    from superqode.harness import (
        WorkflowMode,
        create_harness_store,
        init_harness,
        resolve_harness,
        run_workflow,
        workflow_steps_from_spec,
    )

    repository = working_directory.resolve()
    if not repository.is_dir():
        raise ValueError(f"WorkOrder workspace does not exist: {repository}")
    harness_ref = task.harness or order.harness
    entry = resolve_harness(harness_ref, root=repository)
    promotion_selection: dict[str, Any] = {}
    from superqode.factory.runtime import is_factory_order

    if entry.path is not None and not is_factory_order(order):
        from superqode.harness.promotion import select_harness_promotion

        promotion_selection = select_harness_promotion(
            entry.path,
            key=order.work_order_id,
            registry_path=repository / ".superqode" / "harnesses" / "promotions.jsonl",
        )
        selected_spec = str(promotion_selection.get("selected_spec") or "")
        if selected_spec and Path(selected_spec).resolve() != entry.path.resolve():
            entry = resolve_harness(selected_spec, root=repository)
    spec = entry.spec
    from superqode.governance import load_governance

    governance = load_governance(
        repository,
        harness_spec=spec,
        work_order=order,
        secure_defaults=True,
    )
    from superqode.factory.protection import guard_governance

    governance, protected_access = guard_governance(governance, order)
    primary = split_provider_model_ref(spec.model_policy.primary)
    resolved_provider = (
        provider.strip()
        or task.provider
        or primary.provider
        or os.getenv("SUPERQODE_PROVIDER", "")
        or "openai"
    )
    resolved_model = (
        model.strip()
        or task.model
        or primary.model
        or os.getenv("SUPERQODE_MODEL", "")
        or "gpt-4o-mini"
    )
    resolved_runtime = runtime.strip() or task.runtime or spec.runtime.backend
    resolved_sandbox = sandbox.strip() or spec.execution_policy.sandbox or "local"
    session_root = Path(spec.context.session_storage)
    if not session_root.is_absolute():
        session_root = repository / session_root
    store_kind = spec.observability.run_store
    harness_store = create_harness_store(
        store_kind,
        session_root / "store.sqlite3" if store_kind == "sqlite" else session_root,
    )
    kernel = await init_harness(spec, store=harness_store, event_callback=event_callback)
    prompt = _task_prompt(order, task, working_directory=repository)
    from .evidence import collect_supporting_evidence
    from superqode.governance import governance_scope

    async def supporting_receipts(results):
        receipts = []
        with governance_scope(governance):
            for result in results:
                if len(receipts) >= 32:
                    break
                items = await asyncio.to_thread(
                    collect_supporting_evidence,
                    order,
                    task,
                    result.events,
                    invocation_namespace=result.run_id,
                )
                receipts.extend(items[: 32 - len(receipts)])
        return receipts

    if spec.workflow.mode != WorkflowMode.SINGLE:
        workflow_result = await _await_with_governance(
            governance,
            run_workflow(
                kernel,
                workflow_steps_from_spec(spec, prompt),
                provider=resolved_provider,
                model=resolved_model,
                runtime=resolved_runtime,
                working_directory=repository,
                sandbox_backend=resolved_sandbox,
                session_id=f"{order.work_order_id}-{task.task_id}",
            ),
        )
        stopped_reason = "failed" if workflow_result.failures else "complete"
        usage = _aggregate_harness_usage(workflow_result.results)
        return {
            "supporting_evidence": await supporting_receipts(workflow_result.results),
            "content": workflow_result.content,
            "session_id": workflow_result.session_id,
            "run_id": workflow_result.run_id,
            "stopped_reason": stopped_reason,
            "error": workflow_result.failures[-1].get("error", "")
            if workflow_result.failures
            else "",
            "harness": spec.name,
            "provider": resolved_provider,
            "model": resolved_model,
            "runtime": resolved_runtime,
            "workflow_mode": workflow_result.mode.value,
            "result_run_ids": [item.run_id for item in workflow_result.results],
            "governance": governance.to_public_dict(),
            "promotion": promotion_selection,
            "protected_access": list(protected_access),
            **usage,
        }
    session = await kernel.session(f"{order.work_order_id}-{task.task_id}")
    result = await _await_with_governance(
        governance,
        session.prompt(
            prompt,
            provider=resolved_provider,
            model=resolved_model,
            runtime=resolved_runtime,
            working_directory=repository,
            sandbox_backend=resolved_sandbox,
        ),
    )
    return {
        "supporting_evidence": await supporting_receipts([result]),
        "content": result.content,
        "error": result.response.error or "",
        "session_id": result.session_id,
        "run_id": result.run_id,
        "stopped_reason": result.response.stopped_reason,
        "harness": result.spec.name,
        "provider": resolved_provider,
        "model": resolved_model,
        "runtime": resolved_runtime,
        "tool_calls_made": result.tool_calls_made,
        "iterations": result.iterations,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "total_tokens": result.total_tokens,
        "cost_usd": result.cost_usd,
        "cost_currency": result.response.cost_currency,
        "governance": governance.to_public_dict(),
        "promotion": promotion_selection,
        "protected_access": list(protected_access),
    }


async def _await_with_governance(bundle: Any, operation: Any) -> Any:
    from superqode.governance import governance_scope

    with governance_scope(bundle):
        return await operation


def _aggregate_harness_usage(results: tuple[Any, ...]) -> dict[str, Any]:
    token_rows = [item for item in results if item.total_tokens is not None]
    cost_rows = [item for item in results if item.cost_usd is not None]
    all_tokens_reported = bool(results) and len(token_rows) == len(results)
    all_costs_reported = bool(results) and len(cost_rows) == len(results)
    currencies = {item.response.cost_currency for item in cost_rows if item.response.cost_currency}
    return {
        "tokens_in": sum(int(item.tokens_in or 0) for item in token_rows)
        if all_tokens_reported
        else None,
        "tokens_out": sum(int(item.tokens_out or 0) for item in token_rows)
        if all_tokens_reported
        else None,
        "total_tokens": sum(int(item.total_tokens or 0) for item in token_rows)
        if all_tokens_reported
        else None,
        "cost_usd": sum(float(item.cost_usd or 0) for item in cost_rows)
        if all_costs_reported
        else None,
        "cost_currency": sorted(currencies)[0] if len(currencies) == 1 else None,
        "tool_calls_made": sum(int(item.tool_calls_made or 0) for item in results),
        "iterations": sum(int(item.iterations or 0) for item in results),
    }


async def _heartbeat_loop(
    store: WorkOrderStore,
    work_order_id: str,
    task_id: str,
    *,
    worker_id: str,
    lease_seconds: int,
    stop: asyncio.Event,
    attempt: int | None = None,
) -> None:
    interval = max(1.0, min(30.0, lease_seconds / 3))
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            await asyncio.to_thread(
                store.heartbeat,
                work_order_id,
                task_id,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                attempt=attempt,
            )


async def _await_harness_or_cancellation(
    store: WorkOrderStore,
    work_order_id: str,
    execution: Any,
    *,
    timeout: float | None,
) -> dict[str, Any]:
    """Cancel the live harness coroutine when another CLI cancels its WorkOrder."""
    execution_task = asyncio.create_task(execution)
    cancellation_task = asyncio.create_task(_wait_for_cancellation(store, work_order_id))
    try:
        async with asyncio.timeout(timeout):
            done, _ = await asyncio.wait(
                {execution_task, cancellation_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if cancellation_task in done:
                execution_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await execution_task
                raise _WorkOrderCancelled
            return await execution_task
    finally:
        cancellation_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await cancellation_task
        if not execution_task.done():
            execution_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await execution_task


async def _wait_for_cancellation(store: WorkOrderStore, work_order_id: str) -> None:
    while True:
        order = await asyncio.to_thread(store.get, work_order_id)
        if order.status == WorkOrderStatus.CANCELLED:
            return
        await asyncio.sleep(0.25)


async def _enforce_role_contract(
    store: WorkOrderStore,
    order: WorkOrder,
    task: WorkOrderTask,
    *,
    workspace: WorkTaskWorkspace,
    content: str,
    result: dict[str, Any],
    worker_id: str,
) -> tuple[str, dict[str, Any]]:
    """Turn a role's output into typed evidence and enforce its write/review gate."""
    metadata: dict[str, Any] = {"role": task.role.value}
    if task.role == WorkTaskRole.REVIEWER:
        review = _review_payload(result, content)
        if review is None:
            reason = "Reviewer did not emit the required SUPERQODE_REVIEW JSON verdict"
            store.add_artifact(
                order.work_order_id,
                kind="review",
                task_id=task.task_id,
                content=content,
                metadata={"verdict": "invalid", "error": reason},
                actor=worker_id,
            )
            return reason, {**metadata, "review_verdict": "invalid"}
        verdict = str(review["verdict"])
        metadata.update(
            {
                "review_verdict": verdict,
                "review_summary": str(review.get("summary") or ""),
                "review_issues": list(review.get("issues") or ()),
            }
        )
        store.add_artifact(
            order.work_order_id,
            kind="review",
            task_id=task.task_id,
            content=content,
            metadata=metadata,
            actor=worker_id,
        )

    if (
        task.role in _EVIDENCE_ONLY_ROLES
        and workspace.isolation == "worktree"
        and workspace.scope == "task"
    ):
        from .integration import capture_task_workspace_delta

        delta = await asyncio.to_thread(
            capture_task_workspace_delta,
            workspace.path,
            workspace.baseline_tree,
        )
        metadata["workspace_files"] = list(delta.files)
        from superqode.factory.protection import touched

        tampered = touched(delta.files, workspace.hidden_paths)
        if tampered:
            store.add_artifact(
                order.work_order_id,
                kind="factory_protected_write",
                task_id=task.task_id,
                path=str(workspace.path),
                content=json.dumps({"paths": tampered}, sort_keys=True),
                metadata={"dropped_from_candidate": True},
                actor=worker_id,
            )
        if delta.files:
            reason = f"{task.role.value} tasks are evidence-only but changed: " + ", ".join(
                delta.files
            )
            store.add_artifact(
                order.work_order_id,
                kind="workspace_violation",
                task_id=task.task_id,
                path=str(workspace.path),
                content=delta.patch,
                digest=delta.digest,
                metadata={
                    "role": task.role.value,
                    "files": list(delta.files),
                    "baseline_tree": delta.baseline_tree,
                    "candidate_tree": delta.candidate_tree,
                },
                actor=worker_id,
            )
            return reason, metadata

    loop = task.metadata.get("factory_contract", {}).get("loop", {})
    from superqode.factory.runtime import is_factory_order

    intermediate_revision = (
        is_factory_order(order)
        and bool(loop)
        and loop.get("iteration", 0) < loop.get("max_iterations", 0)
    )
    if (
        task.role == WorkTaskRole.REVIEWER
        and metadata.get("review_verdict") != "approved"
        and not intermediate_revision
    ):
        issues = metadata.get("review_issues") or ()
        detail = "; ".join(str(item) for item in issues) or str(
            metadata.get("review_summary") or "review requested changes"
        )
        return f"Reviewer requested changes: {detail}", metadata
    return "", metadata


def _review_payload(result: dict[str, Any], content: str) -> dict[str, Any] | None:
    from superqode.factory.contracts import extract_review_payload

    return extract_review_payload(result, content)


async def _prepare_task_workspace(
    store: WorkOrderStore,
    order: WorkOrder,
    task: WorkOrderTask,
    *,
    isolation: str,
) -> WorkTaskWorkspace:
    requested = isolation.strip().lower() or "auto"
    if requested not in {"auto", "worktree", "none"}:
        raise ValueError("WorkOrder isolation must be auto, worktree, or none")
    repository = Path(order.repository).expanduser().resolve()
    if not repository.is_dir():
        raise ValueError(f"WorkOrder repository does not exist: {repository}")
    if requested == "none" and (order.budget.max_workers or 1) > 1:
        raise ValueError("Parallel WorkOrders require Git worktree isolation")

    # An outcome belongs to its original workspace. Creating a new attempt's
    # worktree would discard uncommitted work and invalidate its evidence.
    if task.attempts > 1 and store.invocations(order.work_order_id, task.task_id):
        previous = next(
            (
                a
                for a in reversed(store.get(order.work_order_id).artifacts)
                if a.kind == "workspace" and a.task_id == task.task_id
            ),
            None,
        )
        if previous is not None:
            path = Path(previous.path)
            if not path.is_dir():
                raise _RecoveryRequired(
                    "Recovery workspace is missing; restoration/reconciliation required"
                )
            data = previous.metadata
            return WorkTaskWorkspace(
                path=path,
                isolation=str(data.get("isolation", "none")),
                base_commit=str(data.get("base_commit", "")),
                baseline_tree=str(data.get("baseline_tree", "")),
                source_tree=str(data.get("source_tree", "")),
                workspace_id=str(data.get("workspace_id", "")),
                scope=str(data.get("scope", "task")),
                hidden_paths=tuple(data.get("hidden_paths", ())),
                worker_boundary=str(data.get("worker_boundary", "")),
                integration_path=Path(data["integration_workspace"])
                if data.get("integration_workspace")
                else None,
            )

    integration = await _ensure_integration_workspace(store, order, requested=requested)
    if integration.isolation == "none":
        return WorkTaskWorkspace(
            path=repository,
            isolation="none",
            scope="task",
            integration_path=repository,
        )

    from superqode.workspace.worktree import GitWorktreeManager
    from .integration import create_tree_commit, snapshot_worktree_tree

    manager = GitWorktreeManager(repository)
    from superqode.factory.runtime import is_factory_order, factory_worktree_manager

    if is_factory_order(order):
        manager = factory_worktree_manager(order)
    integration_tree = await asyncio.to_thread(snapshot_worktree_tree, integration.path)
    hidden: tuple[str, ...] = ()
    if is_factory_order(order):
        # Workers never receive protected acceptance evaluators in their copy.
        from superqode.factory.protection import protected_paths, tree_without

        hidden = await asyncio.to_thread(protected_paths, order)
        integration_tree = await asyncio.to_thread(
            tree_without, integration.path, integration_tree, hidden
        )
    task_commit = await asyncio.to_thread(
        create_tree_commit,
        integration.path,
        integration_tree,
        parent=integration.base_commit,
        message=f"SuperQode {order.work_order_id} task {task.task_id} baseline",
    )
    workspace_id = _workspace_id(
        order.work_order_id, f"task-{task.task_id}-attempt-{task.attempts}"
    )
    if hidden:
        from superqode.factory.protection import create_worker_repository, WORKER_BOUNDARY
        from superqode.workspace.worktree import WorktreeInfo
        from datetime import datetime

        manager.worktree_base.mkdir(parents=True, exist_ok=True)
        worker_path = manager.worktree_base / workspace_id
        task_commit = await asyncio.to_thread(
            create_worker_repository, integration.path, integration_tree, worker_path
        )
        info = WorktreeInfo(
            path=worker_path,
            session_id=workspace_id,
            base_ref=task_commit,
            base_commit=task_commit,
            created_at=datetime.now(),
            repo_root=repository,
        )
        await manager._register_worktree(info)
    else:
        info = await manager.create_qe_worktree(
            session_id=workspace_id,
            base_ref=task_commit,
            copy_uncommitted=False,
            keep_gitignored=True,
        )
    return WorkTaskWorkspace(
        path=info.path,
        isolation="worktree",
        base_commit=task_commit,
        baseline_tree=integration_tree,
        source_tree=integration.source_tree,
        workspace_id=info.session_id,
        scope="task",
        integration_path=integration.path,
        hidden_paths=hidden,
        worker_boundary=WORKER_BOUNDARY if hidden else "",
    )


async def _ensure_integration_workspace(
    store: WorkOrderStore,
    order: WorkOrder,
    *,
    requested: str,
) -> WorkTaskWorkspace:
    """Create one exact source baseline shared by every isolated task."""
    current = store.get(order.work_order_id)
    existing = _integration_workspace_from_order(current)
    if existing is not None:
        return existing
    return await asyncio.to_thread(
        _create_integration_workspace_sync,
        store,
        current,
        requested,
    )


def _create_integration_workspace_sync(
    store: WorkOrderStore,
    order: WorkOrder,
    requested: str,
) -> WorkTaskWorkspace:
    from superqode.workspace.worktree import GitWorktreeManager
    from .integration import capture_integration_baseline, work_order_integration_lock

    repository = Path(order.repository).expanduser().resolve()
    with work_order_integration_lock(store, order.work_order_id):
        current = store.get(order.work_order_id)
        existing = _integration_workspace_from_order(current)
        if existing is not None:
            return existing

        async def create() -> WorkTaskWorkspace:
            manager = GitWorktreeManager(repository)
            from superqode.factory.runtime import is_factory_order, factory_worktree_manager

            if is_factory_order(order):
                manager = factory_worktree_manager(order)
            if requested == "none" or not await manager.is_git_repo():
                if requested == "worktree":
                    raise ValueError(f"Worktree isolation requires a Git repository: {repository}")
                workspace = WorkTaskWorkspace(
                    path=repository,
                    isolation="none",
                    scope="work-order",
                    integration_path=repository,
                )
            else:
                info = await manager.create_qe_worktree(
                    session_id=_workspace_id(order.work_order_id, "integration"),
                    base_ref="HEAD",
                    copy_uncommitted=True,
                    keep_gitignored=True,
                )
                baseline = capture_integration_baseline(repository, info.path)
                workspace = WorkTaskWorkspace(
                    path=info.path,
                    isolation="worktree",
                    base_commit=info.base_commit,
                    baseline_tree=baseline["baseline_tree"],
                    source_tree=baseline["source_tree"],
                    workspace_id=info.session_id,
                    scope="work-order",
                    integration_path=info.path,
                )
            store.add_artifact(
                order.work_order_id,
                kind="workspace",
                path=str(workspace.path),
                metadata={
                    "isolation": workspace.isolation,
                    "base_commit": workspace.base_commit,
                    "baseline_tree": workspace.baseline_tree,
                    "source_tree": workspace.source_tree,
                    "workspace_id": workspace.workspace_id,
                    "scope": "work-order",
                },
                actor="scheduler",
            )
            return workspace

        return asyncio.run(create())


def _integration_workspace_from_order(order: WorkOrder) -> WorkTaskWorkspace | None:
    for artifact in reversed(order.artifacts):
        if (
            artifact.kind == "workspace"
            and artifact.metadata.get("scope") == "work-order"
            and Path(artifact.path).is_dir()
        ):
            return WorkTaskWorkspace(
                path=Path(artifact.path),
                isolation=str(artifact.metadata.get("isolation") or "none"),
                base_commit=str(artifact.metadata.get("base_commit") or ""),
                baseline_tree=str(artifact.metadata.get("baseline_tree") or ""),
                source_tree=str(artifact.metadata.get("source_tree") or ""),
                workspace_id=str(artifact.metadata.get("workspace_id") or ""),
                scope="work-order",
                integration_path=Path(artifact.path),
            )
    return None


async def _record_workspace_evidence(
    store: WorkOrderStore,
    order: WorkOrder,
    task: WorkOrderTask,
    *,
    worker_id: str,
    workspace: WorkTaskWorkspace | None,
    baseline: WorkspaceChangeSnapshot,
) -> None:
    if workspace is None:
        return
    try:
        summary = await asyncio.to_thread(
            summarize_workspace_changes,
            workspace.path,
            baseline,
            True,
        )
    except Exception:
        return
    if not summary.files:
        return
    store.add_artifact(
        order.work_order_id,
        kind="patch",
        task_id=task.task_id,
        path=str(workspace.path),
        content=summary.diff,
        metadata={
            **summary.to_dict(),
            "isolation": workspace.isolation,
            "base_commit": workspace.base_commit,
            "baseline_tree": workspace.baseline_tree,
            "scope": workspace.scope,
        },
        actor=worker_id,
    )


def _task_allows_network(order, task_id: str) -> bool:
    from superqode.factory.runtime import _pinned_plan

    return bool(
        _pinned_plan(order)
        .harnesses[task_id]
        .get("execution_policy", {})
        .get("allow_network", False)
    )


def _credential_boundary_evidence(*, allow_network: bool = False) -> dict:
    """Workers in this workspace run inside `worker_scope`, which strips push
    and release credentials from every shell and hides on-disk credential
    stores in the worker sandbox. Records which names were present (never
    values) and withholds the boundary label if network access could reach
    host credentials the sandbox cannot hide."""
    from superqode.factory.protection import (
        CREDENTIAL_BOUNDARY,
        push_credential_names,
        worker_credential_paths,
    )
    from superqode.sandbox.local_sandbox import sandbox_available

    evidence = {"stripped_credentials": push_credential_names()}
    host_credentials = [path for path in worker_credential_paths() if path.exists()]
    if not (allow_network and host_credentials and not sandbox_available()):
        evidence["credential_boundary"] = CREDENTIAL_BOUNDARY
    return evidence


def _sandbox_masking_active() -> bool:
    from superqode.sandbox.local_sandbox import sandbox_available

    return sandbox_available()


def _workspace_id(work_order_id: str, task_id: str) -> str:
    raw = f"{work_order_id}-{task_id}".lower()
    return "".join(
        character if character.isalnum() or character in "-." else "-" for character in raw
    )[:120]


def _remaining_time_budget(order: WorkOrder) -> float | None:
    if order.budget.max_seconds is None:
        return None
    remaining = float(order.budget.max_seconds) - (time.time() - order.created_at)
    if remaining <= 0:
        raise TimeoutError("WorkOrder time budget is already exhausted")
    return remaining


def _task_prompt(
    order: WorkOrder, task: WorkOrderTask, *, working_directory: Path | None = None
) -> str:
    parts = [
        f"WorkOrder: {order.work_order_id}",
        f"Overall goal:\n{order.goal}",
        f"Assigned role: {task.role.value}",
        f"Assigned task ({task.task_id}):\n{task.goal}",
    ]
    if "factory" in order.metadata:
        from superqode.factory.origin import prompt_line

        if line := prompt_line(order, task):
            parts.append(line)
    if "factory" in order.metadata:
        parts.append(
            "The controller manages task Git metadata and captures the patch. Use git status and diff for inspection; leave staging and commits to the controller."
        )
        from superqode.factory.lessons import guidance

        if lessons := guidance(order, task):
            parts.append(
                "Reviewed project guidance for this stage:\n"
                + "\n".join(f"- {line}" for line in lessons)
            )
    if task.dependencies:
        parts.append(f"Completed dependencies: {', '.join(task.dependencies)}")
        evidence = _dependency_evidence(order, task)
        if evidence:
            parts.append("Dependency evidence:\n" + evidence)
    from superqode.factory.contracts import prompt as stage_contract_prompt

    handoff = stage_contract_prompt(order, task)
    if handoff:
        parts.append(handoff)
    if task.dependencies:
        from .evidence import dependency_catalog, evidence_config

        if evidence_config(order).get("enabled") is True:
            catalog = dependency_catalog(order, task, working_directory or Path(order.repository))
            if catalog:
                parts.append(
                    "Addressable dependency evidence (freshness is separate from verification):\n"
                    + json.dumps(catalog, sort_keys=True)
                    + "\nUse read_context_chunk with a reference and bounded offset/limit when available. "
                    "Stale/unknown evidence needs revalidation. All current candidate acceptance checks still run."
                )
    acceptance = task.acceptance_tests or order.acceptance_tests
    if acceptance:
        parts.append(
            "Acceptance commands run by the WorkOrder controller after execution:\n"
            + "\n".join(f"- {command}" for command in acceptance)
        )
    if task.role == WorkTaskRole.INVESTIGATOR:
        parts.append(
            "Investigate and report repository evidence, relevant files, risks, and a concrete "
            "implementation recommendation. This is an evidence-only role: do not modify files."
        )
    elif task.role == WorkTaskRole.REVIEWER:
        parts.append(
            "Review the integrated repository state and dependency evidence. Do not modify files. "
            'Your final line must be exactly `SUPERQODE_REVIEW: {"verdict":"approved",'
            '"summary":"...","issues":[]}` or use verdict `changes_requested` with '
            "specific issues. Missing or malformed review JSON blocks the WorkOrder."
        )
    elif task.role == WorkTaskRole.TESTER:
        parts.append(
            "Run or inspect the requested verification and report commands, outcomes, and failure "
            "evidence. This is an evidence-only role: do not modify tracked repository files."
        )
    elif task.role == WorkTaskRole.SYNTHESIZER:
        parts.append(
            "Reconcile the integrated outputs and dependency evidence into one coherent final "
            "implementation. Preserve correct predecessor work and resolve inconsistencies."
        )
    else:
        parts.append("Implement the assigned change in the isolated task workspace.")
    parts.append(
        "Report concrete evidence. Do not claim final WorkOrder acceptance; the controller owns "
        "review, deterministic checks, approval, and merge."
    )
    return "\n\n".join(parts)


def _dependency_evidence(order: WorkOrder, task: WorkOrderTask) -> str:
    chunks: list[str] = []
    remaining = 12000
    for dependency in task.dependencies:
        artifacts = [
            artifact
            for artifact in order.artifacts
            if artifact.task_id == dependency
            and artifact.kind in {"agent_result", "review"}
            and artifact.content.strip()
        ]
        if not artifacts or remaining <= 0:
            continue
        artifact = artifacts[-1]
        content = artifact.content.strip()
        excerpt = content[: min(4000, remaining)]
        chunks.append(f"[{dependency} / {artifact.kind}]\n{excerpt}")
        remaining -= len(excerpt)
    return "\n\n".join(chunks)
