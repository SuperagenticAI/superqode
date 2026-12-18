"""Minimal HarnessKernel compatibility layer.

This kernel is intentionally small: it runs HarnessSpec-backed sessions through
today's runtime factory. That gives SuperQode a stable v2-facing API before the
larger session/event/sandbox internals are replaced.
"""

from __future__ import annotations

import inspect
import uuid
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..agent.loop import AgentResponse
from ..agent.system_prompts import SystemPromptLevel
from .backends.base import HarnessBackendRequest
from .backends.registry import create_harness_backend
from .events import HarnessEvent, trajectory_observer, tool_fields
from .output import build_typed_output_prompt, parse_typed_output
from .spec import HarnessSpec
from .store import FileHarnessStore, MemoryHarnessStore, SQLiteHarnessStore, create_harness_store

HarnessStore = MemoryHarnessStore | FileHarnessStore | SQLiteHarnessStore


@dataclass(frozen=True)
class HarnessRunRequest:
    """Inputs for one harness prompt call."""

    prompt: str
    provider: str
    model: str
    working_directory: Path = field(default_factory=Path.cwd)
    session_id: str | None = None
    runtime: str | None = None
    sandbox_backend: str = "local"
    system_level: SystemPromptLevel | None = None
    result_schema: Any | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    images: tuple[Any, ...] = ()


@dataclass(frozen=True)
class HarnessRunResult:
    """Normalized result returned by a HarnessSession."""

    content: str
    response: AgentResponse
    spec: HarnessSpec
    session_id: str
    run_id: str
    events: tuple[HarnessEvent, ...] = ()
    data: Any | None = None

    @property
    def tool_calls_made(self) -> int:
        return self.response.tool_calls_made

    @property
    def iterations(self) -> int:
        return self.response.iterations

    @property
    def tokens_in(self) -> int | None:
        return self.response.input_tokens

    @property
    def tokens_out(self) -> int | None:
        return self.response.output_tokens

    @property
    def total_tokens(self) -> int | None:
        return self.response.total_tokens

    @property
    def cost_usd(self) -> float | None:
        return self.response.cost_usd


class HarnessKernel:
    """Run HarnessSpec sessions through the current SuperQode runtime stack."""

    def __init__(
        self,
        spec: HarnessSpec,
        *,
        event_callback: Callable[[HarnessEvent], None] | None = None,
        store: HarnessStore | None = None,
    ) -> None:
        self.spec = spec
        self.event_callback = event_callback
        self.store = store or create_harness_store(spec.observability.run_store)

    async def session(self, session_id: str | None = None) -> "HarnessSession":
        """Open a harness session."""
        resolved_session_id = session_id or f"harness-{uuid.uuid4().hex[:8]}"
        self.store.open_session(resolved_session_id, self.spec)
        return HarnessSession(
            kernel=self,
            session_id=resolved_session_id,
        )

    def emit(self, event: HarnessEvent) -> None:
        if observer := trajectory_observer.get():
            observer(event)
        if self.event_callback is not None:
            self.event_callback(event)


class HarnessSession:
    """A promptable harness session."""

    def __init__(self, *, kernel: HarnessKernel, session_id: str) -> None:
        self.kernel = kernel
        self.session_id = session_id
        self._events: list[HarnessEvent] = []
        self._pending_runtime: Any | None = None
        self._pending_run_id: str | None = None
        self._pending_approvals: list[dict[str, Any]] = []
        self._active_backend: Any | None = None
        self._runtime_observer = None
        self._cancel_requested = False

    def observe_runtime(self, callback) -> None:
        """Observe the active runtime without persisting application callbacks."""
        self._runtime_observer = callback

    async def cancel(self) -> None:
        """Stop the run that this session is streaming or executing.

        The TUI calls this from the key handler's task. The run itself is
        another task, so this must not be awaited on that same task.
        """
        self._cancel_requested = True
        backend = self._active_backend
        if backend is None:
            return
        cancel = getattr(backend, "cancel", None)
        if not callable(cancel):
            return
        try:
            result = cancel(self.session_id)
            if inspect.isawaitable(result):
                await result
        except Exception:
            # The stream loop observes the flag and ends the run. A backend
            # that fails while aborting must not leave Escape with no effect.
            return

    async def prompt(
        self,
        prompt: str,
        *,
        provider: str,
        model: str,
        working_directory: Path | None = None,
        runtime: str | None = None,
        sandbox_backend: str = "local",
        system_level: SystemPromptLevel | None = None,
        result: Any | None = None,
        metadata: dict[str, Any] | None = None,
        images: tuple[Any, ...] = (),
    ) -> HarnessRunResult:
        """Run one prompt through this harness session."""
        request = HarnessRunRequest(
            prompt=prompt,
            provider=provider,
            model=model,
            working_directory=working_directory or Path.cwd(),
            session_id=self.session_id,
            runtime=runtime,
            sandbox_backend=sandbox_backend,
            system_level=system_level,
            result_schema=result,
            metadata=dict(metadata or {}),
            images=tuple(images),
        )
        return await self.run(request)

    async def stream(
        self,
        prompt: str,
        *,
        provider: str,
        model: str,
        working_directory: Path | None = None,
        runtime: str | None = None,
        sandbox_backend: str = "local",
        system_level: SystemPromptLevel | None = None,
        metadata: dict[str, Any] | None = None,
        images: tuple[Any, ...] = (),
    ) -> AsyncIterator[HarnessEvent]:
        """Stream one prompt through this harness session as normalized events."""
        from superqode.governance import active_governance, governance_scope, load_governance

        if active_governance() is None:
            bundle = load_governance(working_directory or Path.cwd(), harness_spec=self.kernel.spec)
            with governance_scope(bundle):
                async for event in self.stream(
                    prompt,
                    provider=provider,
                    model=model,
                    working_directory=working_directory,
                    runtime=runtime,
                    sandbox_backend=sandbox_backend,
                    system_level=system_level,
                    metadata=metadata,
                    images=images,
                ):
                    yield event
            return
        # A new prompt starts clean. Escape during this run sets the flag again
        # and must not be cleared once the backend is live.
        self._cancel_requested = False
        runtime_name = runtime or self.kernel.spec.runtime.backend
        self.kernel.store.open_session(
            self.session_id,
            self.kernel.spec,
            metadata={"provider": provider, "model": model},
        )
        run_record = self.kernel.store.start_run(
            session_id=self.session_id,
            spec=self.kernel.spec,
            provider=provider,
            model=model,
            runtime=runtime_name,
            prompt=prompt,
            metadata=dict(metadata or {}),
        )
        run_id = run_record.run_id
        request = HarnessBackendRequest(
            spec=self.kernel.spec,
            prompt=prompt,
            provider=provider,
            model=model,
            working_directory=working_directory or Path.cwd(),
            session_id=self.session_id,
            runtime=runtime,
            sandbox_backend=sandbox_backend,
            system_level=system_level,
            images=tuple(images),
            metadata={
                **dict(metadata or {}),
                "_harness_store": self.kernel.store,
                "_harness_run_id": run_id,
                "_harness_root_run_id": run_record.root_run_id or run_id,
            },
        )
        started_at = time.monotonic()
        self._emit(
            "run_start",
            run_id,
            {
                "harness": self.kernel.spec.name,
                "flavor": self.kernel.spec.flavor.value,
                "runtime": runtime_name,
                "provider": provider,
                "model": model,
                "stream": True,
            },
        )
        self._enforce_contextual_policy(
            "request",
            run_id,
            arguments={"prompt": prompt},
            provider=provider,
            runtime=runtime_name,
        )
        backend = create_harness_backend(runtime or self.kernel.spec.runtime.backend)
        if self._runtime_observer is not None:
            backend._runtime_observer = self._runtime_observer
        self._active_backend = backend
        stream_usage = []
        response_usage = []
        stream_error = None
        cancelled = False
        try:
            if self._cancel_requested:
                cancelled = True
            else:
                async for event in backend.stream(request):
                    if self._cancel_requested:
                        cancelled = True
                        break
                    event_data = dict(event.data)
                    if event.type == "error":
                        stream_error = str(event_data.get("error") or "Harness stream failed")
                    elif event.type == "model_result" and (
                        event_data.get("error")
                        or event_data.get("stopped_reason") in {"error", "incomplete"}
                    ):
                        stream_error = stream_error or "Model stream did not complete"
                    elif event.type == "turn_complete" and event_data.get("stop_reason") == "error":
                        stream_error = stream_error or "Model turn failed"
                    elif event.type == "run_end":
                        if event_data.get("status") == "failed":
                            stream_error = stream_error or str(
                                event_data.get("error") or "Harness stream failed"
                            )
                        elif event_data.get("status") == "succeeded":
                            stream_error = None
                    if event.type == "approval_required":
                        self._capture_pending_approval_state(event_data, run_id=run_id)
                        event_data.pop("pending_runtime", None)
                    if event.type in {"tool_call", "tool_result"}:
                        event_data = tool_fields(event_data)
                    if event.type == "turn_complete" and isinstance(event_data.get("usage"), dict):
                        raw = event_data["usage"]
                        stream_usage.append(
                            {
                                "tokens_in": raw.get("input_tokens"),
                                "tokens_out": raw.get("output_tokens"),
                                "tokens_cached": raw.get("cached_tokens"),
                                "cost_usd": raw.get("cost_usd"),
                            }
                        )
                    if event.type == "model_response" and not event_data.get("child_id"):
                        response_usage.append(event_data)
                    normalized = replace(
                        event, data=event_data, session_id=self.session_id, run_id=run_id
                    )
                    self._events.append(normalized)
                    self.kernel.store.append_event(run_id, normalized)
                    self.kernel.emit(normalized)
                    yield normalized
        except Exception as exc:
            if self._cancel_requested:
                cancelled = True
            else:
                self._emit(
                    "run_end",
                    run_id,
                    {"status": "failed", "error": str(exc), "error_type": type(exc).__name__},
                )
                self.kernel.store.end_run(
                    run_id,
                    status="failed",
                    metadata={"error": str(exc), "error_type": type(exc).__name__},
                )
                raise
        finally:
            self._active_backend = None
        if cancelled or self._cancel_requested:
            status = "cancelled"
        elif self._pending_approvals:
            status = "needs_approval"
        elif stream_error:
            status = "failed"
        else:
            status = "succeeded"
        latency_ms = int((time.monotonic() - started_at) * 1000)
        self._emit(
            "run_end",
            run_id,
            {
                "status": status,
                **({"error": stream_error} if status == "failed" else {}),
                "stream": True,
                "latency_ms": latency_ms,
                **_stream_usage(response_usage or stream_usage),
                **(
                    {"pending_approvals": self._pending_approvals}
                    if self._pending_approvals
                    else {}
                ),
            },
        )
        self.kernel.store.end_run(
            run_id,
            status=status,
            metadata={
                "stream": True,
                "latency_ms": latency_ms,
                **_stream_usage(response_usage or stream_usage),
                **(
                    {"pending_approvals": self._pending_approvals}
                    if self._pending_approvals
                    else {}
                ),
            },
        )

        if status == "failed":
            raise RuntimeError(stream_error)

    async def run(self, request: HarnessRunRequest) -> HarnessRunResult:
        """Run one fully specified harness request."""
        from superqode.governance import active_governance, governance_scope, load_governance

        if active_governance() is None:
            bundle = load_governance(request.working_directory, harness_spec=self.kernel.spec)
            with governance_scope(bundle):
                return await self.run(request)
        self._cancel_requested = False
        runtime_name = request.runtime or self.kernel.spec.runtime.backend
        effective_prompt = build_typed_output_prompt(request.prompt, request.result_schema)
        self.kernel.store.open_session(
            request.session_id or self.session_id,
            self.kernel.spec,
            metadata={"provider": request.provider, "model": request.model},
        )
        run_record = self.kernel.store.start_run(
            session_id=request.session_id or self.session_id,
            spec=self.kernel.spec,
            provider=request.provider,
            model=request.model,
            runtime=runtime_name,
            prompt=request.prompt,
            metadata={
                **request.metadata,
                **({"typed_output": True} if request.result_schema is not None else {}),
            },
        )
        run_id = run_record.run_id
        started_at = time.monotonic()
        self._emit(
            "run_start",
            run_id,
            {
                "harness": self.kernel.spec.name,
                "flavor": self.kernel.spec.flavor.value,
                "runtime": runtime_name,
                "provider": request.provider,
                "model": request.model,
            },
        )
        self._enforce_contextual_policy(
            "request",
            run_id,
            arguments={"prompt": request.prompt},
            provider=request.provider,
            runtime=runtime_name,
        )
        backend = create_harness_backend(request.runtime or self.kernel.spec.runtime.backend)
        if self._runtime_observer is not None:
            backend._runtime_observer = self._runtime_observer
        self._active_backend = backend
        backend_request = HarnessBackendRequest(
            spec=self.kernel.spec,
            prompt=effective_prompt,
            provider=request.provider,
            model=request.model,
            working_directory=request.working_directory,
            session_id=request.session_id or self.session_id,
            runtime=request.runtime,
            sandbox_backend=request.sandbox_backend,
            system_level=request.system_level,
            images=request.images,
            metadata={
                **request.metadata,
                "_harness_store": self.kernel.store,
                "_harness_run_id": run_id,
                "_harness_root_run_id": run_record.root_run_id or run_id,
            },
        )
        try:
            backend_result = await backend.run(backend_request)
        except Exception as exc:
            if not self._cancel_requested:
                self._emit(
                    "run_end",
                    run_id,
                    {"status": "failed", "error": str(exc), "error_type": type(exc).__name__},
                )
                self.kernel.store.end_run(
                    run_id,
                    status="failed",
                    metadata={"error": str(exc), "error_type": type(exc).__name__},
                )
            raise
        finally:
            self._active_backend = None
        latency_ms = int((time.monotonic() - started_at) * 1000)
        response = backend_result.response
        self._enforce_contextual_policy(
            "response",
            run_id,
            arguments={
                "content": response.content,
                "stopped_reason": response.stopped_reason,
            },
            provider=request.provider,
            runtime=runtime_name,
        )
        self._capture_pending_approval_state(
            backend_result.metadata,
            run_id=run_id,
        )
        try:
            data = parse_typed_output(response.content, request.result_schema)
        except Exception as exc:
            self._emit(
                "run_end",
                run_id,
                {"status": "failed", "error": str(exc), "error_type": type(exc).__name__},
            )
            self.kernel.store.end_run(
                run_id,
                status="failed",
                metadata={"error": str(exc), "error_type": type(exc).__name__},
            )
            raise
        for backend_event in backend_result.metadata.get("events", []):
            self._emit_backend_event(run_id, backend_event)
        if response.stopped_reason == "needs_approval":
            self._emit(
                "approval_required",
                run_id,
                {
                    "backend": backend_result.backend,
                    "runtime": backend_result.runtime,
                    "pending_approvals": self._pending_approvals,
                },
            )
        else:
            self._clear_pending_approval_state()
        usage = _usage_metadata(response)
        self._emit(
            "run_end",
            run_id,
            {
                "status": _status_from_stopped_reason(response.stopped_reason),
                "backend": backend_result.backend,
                "runtime": backend_result.runtime,
                "tool_calls_made": response.tool_calls_made,
                "iterations": response.iterations,
                "stopped_reason": response.stopped_reason,
                "latency_ms": latency_ms,
                **usage,
                "typed_output": request.result_schema is not None,
                **(
                    {"pending_approvals": self._pending_approvals}
                    if response.stopped_reason == "needs_approval"
                    else {}
                ),
            },
        )
        self.kernel.store.end_run(
            run_id,
            status=_status_from_stopped_reason(response.stopped_reason),
            metadata={
                "tool_calls_made": response.tool_calls_made,
                "iterations": response.iterations,
                "stopped_reason": response.stopped_reason,
                "latency_ms": latency_ms,
                **usage,
                "typed_output": request.result_schema is not None,
                **(
                    {"pending_approvals": self._pending_approvals}
                    if response.stopped_reason == "needs_approval"
                    else {}
                ),
            },
        )
        return HarnessRunResult(
            content=response.content,
            response=response,
            spec=self.kernel.spec,
            session_id=request.session_id or self.session_id,
            run_id=run_id,
            events=tuple(self._events),
            data=data,
        )

    async def approve_pending(self, index: int = 0, *, always: bool = False) -> AgentResponse:
        """Approve a pending backend approval and resume the paused runtime."""
        if self._pending_runtime is None or not hasattr(
            self._pending_runtime, "approve_and_resume"
        ):
            raise RuntimeError("No pending approval to approve")
        pending_run_id = self._pending_run_id or ""
        self._emit(
            "approval_decision",
            pending_run_id,
            {
                "action": "approve",
                "tool_call_id": self._pending_approvals[index].get("tool_call_id")
                if 0 <= index < len(self._pending_approvals)
                else None,
                "index": index,
                "always": always,
            },
        )
        response = await self._pending_runtime.approve_and_resume(index=index, always=always)
        self._handle_resumed_approval_response(response, pending_run_id)
        return response

    async def reject_pending(
        self,
        index: int = 0,
        *,
        message: str | None = None,
        always: bool = False,
    ) -> AgentResponse:
        """Reject a pending backend approval and resume the paused runtime."""
        if self._pending_runtime is None or not hasattr(self._pending_runtime, "reject_and_resume"):
            raise RuntimeError("No pending approval to reject")
        pending_run_id = self._pending_run_id or ""
        self._emit(
            "approval_decision",
            pending_run_id,
            {
                "action": "reject",
                "tool_call_id": self._pending_approvals[index].get("tool_call_id")
                if 0 <= index < len(self._pending_approvals)
                else None,
                "index": index,
                "always": always,
                "message": message,
            },
        )
        response = await self._pending_runtime.reject_and_resume(
            index=index,
            message=message,
            always=always,
        )
        self._handle_resumed_approval_response(response, pending_run_id)
        return response

    def pending_approvals(self) -> tuple[dict[str, Any], ...]:
        """Return currently pending approval requests for this session."""
        return tuple(dict(item) for item in self._pending_approvals)

    def _capture_pending_approval_state(
        self,
        metadata: dict[str, Any],
        *,
        run_id: str,
    ) -> None:
        pending = metadata.get("pending_approvals") or []
        runtime = metadata.get("pending_runtime")
        if pending and runtime is not None:
            previous = self._pending_runtime
            self._pending_runtime = runtime
            self._pending_run_id = run_id
            self._pending_approvals = [dict(item) for item in pending]
            if previous is not None and previous is not runtime:
                self._close_pending_runtime(previous)
        else:
            self._clear_pending_approval_state()

    def _refresh_pending_from_runtime(self) -> list[dict[str, Any]]:
        runtime = self._pending_runtime
        if runtime is None or not hasattr(runtime, "get_pending_approvals"):
            return []
        return [dict(item) for item in runtime.get_pending_approvals()]

    def _close_pending_runtime(self, runtime: Any | None) -> None:
        if runtime is None:
            return
        if getattr(runtime, "name", "") not in {"builtin", "codex-cli"}:
            return
        closer = getattr(runtime, "aclose", None)
        if closer is None:
            return
        import asyncio
        import inspect

        try:
            res = closer()
        except Exception:
            return
        if not inspect.isawaitable(res):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            try:
                asyncio.run(res)
            except Exception:
                pass
            return
        tasks = getattr(self, "_pending_cleanup_tasks", None)
        if tasks is None:
            tasks = set()
            self._pending_cleanup_tasks = tasks
        task = loop.create_task(res)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def _clear_pending_approval_state(self) -> None:
        runtime, self._pending_runtime = self._pending_runtime, None
        self._pending_run_id = None
        self._pending_approvals = []
        self._close_pending_runtime(runtime)

    def _handle_resumed_approval_response(self, response: AgentResponse, run_id: str) -> None:
        pending = self._refresh_pending_from_runtime()
        if response.stopped_reason == "needs_approval" and pending:
            self._pending_approvals = pending
            self._emit(
                "approval_required",
                run_id,
                {"pending_approvals": self._pending_approvals, "resumed": True},
            )
            return
        self._clear_pending_approval_state()
        self._emit(
            "approval_resumed",
            run_id,
            {
                "status": _status_from_stopped_reason(response.stopped_reason),
                "content": response.content,
                "tool_calls_made": response.tool_calls_made,
                "iterations": response.iterations,
                "stopped_reason": response.stopped_reason,
            },
        )

    def _emit(self, event_type: str, run_id: str, data: dict[str, Any]) -> None:
        event = HarnessEvent(
            type=event_type,
            data=data,
            session_id=self.session_id,
            run_id=run_id,
        )
        self._events.append(event)
        self.kernel.store.append_event(run_id, event)
        self.kernel.emit(event)

    def _emit_backend_event(self, run_id: str, backend_event: HarnessEvent) -> None:
        data = dict(backend_event.data)
        if backend_event.type in {"tool_call", "tool_result"}:
            data = tool_fields(data)
        event = replace(backend_event, data=data, session_id=self.session_id, run_id=run_id)
        self._events.append(event)
        self.kernel.store.append_event(run_id, event)
        self.kernel.emit(event)

    def _enforce_contextual_policy(
        self,
        phase: str,
        run_id: str,
        *,
        arguments: dict[str, Any],
        provider: str,
        runtime: str,
    ) -> None:
        from superqode.governance import evaluate_active_policy

        decision = evaluate_active_policy(
            phase,
            provider=provider,
            runtime=runtime,
            arguments=arguments,
        )
        if decision.enforced:
            self._emit("policy_decision", run_id, decision.to_dict())
        if decision.action == "allow":
            return
        self.kernel.store.end_run(
            run_id,
            status="failed",
            metadata={"policy_decision": decision.to_dict()},
        )
        raise PermissionError(f"Contextual policy {decision.action} at {phase}: {decision.reason}")


def _status_from_stopped_reason(stopped_reason: str) -> str:
    if stopped_reason == "needs_approval":
        return "needs_approval"
    if stopped_reason in {"error", "cancelled"}:
        return "failed"
    return "succeeded"


def _usage_metadata(response: AgentResponse) -> dict[str, Any]:
    """Normalize usage fields emitted by runtimes into harness event metadata."""
    return {
        "tokens_in": response.input_tokens,
        "tokens_out": response.output_tokens,
        "total_tokens": response.total_tokens,
        "tokens_cached": response.cached_tokens,
        "cost_usd": response.cost_usd,
        "cost_currency": response.cost_currency,
    }


def _stream_usage(rows):
    out = _unknown_usage_metadata()
    if rows:
        for key in ("tokens_in", "tokens_out", "tokens_cached", "cost_usd"):
            if all(row.get(key) is not None for row in rows):
                out[key] = sum(row[key] for row in rows)
        if out["tokens_in"] is not None and out["tokens_out"] is not None:
            out["total_tokens"] = out["tokens_in"] + out["tokens_out"]
        if out["cost_usd"] is not None:
            out["cost_currency"] = "USD"
    return out


def _unknown_usage_metadata() -> dict[str, Any]:
    return {
        "tokens_in": None,
        "tokens_out": None,
        "total_tokens": None,
        "tokens_cached": None,
        "cost_usd": None,
        "cost_currency": None,
    }


async def init_harness(
    spec: HarnessSpec,
    *,
    event_callback: Callable[[HarnessEvent], None] | None = None,
    store: HarnessStore | None = None,
) -> HarnessKernel:
    """Create a HarnessKernel for a spec."""
    return HarnessKernel(spec, event_callback=event_callback, store=store)
