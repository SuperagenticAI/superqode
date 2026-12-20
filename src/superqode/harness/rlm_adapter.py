"""Harness Protocol adapter for SuperQode's native RLM harness."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from .events import HarnessEvent
from .pipy_adapter import translate_event
from .protocol import (
    HarnessCapabilities,
    HarnessCheckpoint,
    HarnessCreateRequest,
    HarnessDescriptor,
    HarnessMessage,
    HarnessSessionRef,
)

DEFAULT_TOOLS: tuple[str, ...] = ("python",)


class RLMHarnessProtocolAdapter:
    """Run the native RLM coding session behind Harness Protocol v1."""

    def __init__(
        self,
        *,
        session_factory: Any | None = None,
        resident: bool | None = None,
    ) -> None:
        self.descriptor = HarnessDescriptor(
            id="rlm",
            name="RLM",
            description="Native recursive coding with model-aware persistent Python.",
            adapter_version="1.0",
            capabilities=HarnessCapabilities(
                streaming=True,
                resume=True,
                steer=True,
                cancel=True,
                checkpoint=True,
                approvals=False,
                tools=True,
                usage=True,
            ),
            metadata={
                "tools": list(DEFAULT_TOOLS),
                "model_tool_count": 1,
                "persistent_python": True,
                "durable_children": True,
                "resident_root": True,
                "global_recursive_tree": True,
                "optional_a2a": True,
                "retained_inboxes": True,
                "root_subcall_allowance": True,
                "pure_permissions": True,
            },
        )
        self._session_factory = session_factory
        # Test and SDK callers that inject a session factory intentionally own
        # that in-process session. Released CLI/TUI sessions use a resident
        # root worker so disconnecting a terminal does not cancel the turn.
        self._resident = session_factory is None if resident is None else resident
        self._sessions: dict[str, Any] = {}
        self._refs: dict[str, HarnessSessionRef] = {}
        self._runtime_clients: dict[str, Any] = {}

    async def create(self, request: HarnessCreateRequest) -> HarnessSessionRef:
        from superqode.rlm.delegation_policy import DelegationPolicy

        DelegationPolicy.from_config(dict(request.metadata.get("rlm_config") or {}).get("a2a"))
        if request.harness_id != self.descriptor.id:
            raise ValueError(f"RLM adapter cannot create harness {request.harness_id!r}")
        session_id = request.session_id or f"rlm-{uuid4().hex[:12]}"
        working_directory = request.working_directory.expanduser().resolve()
        if self._resident:
            return await self._open_resident(request, session_id, working_directory)
        coding_session = await self._open(request, working_directory)
        pure_permissions = _pure_permissions(request.metadata)
        ref = HarnessSessionRef(
            session_id=session_id,
            harness_id=self.descriptor.id,
            external_session_id=(await coding_session.info()).id,
            metadata={
                **dict(request.metadata),
                "provider": request.provider,
                "model": request.model,
                "working_directory": str(working_directory),
                "session_path": str(coding_session.session_path),
                "model_tools": list(
                    _model_tools(
                        {**request.metadata, "model": request.model, "provider": request.provider}
                    )
                ),
                "persistent_python": True,
                "pure_permissions": pure_permissions,
            },
        )
        self._sessions[session_id] = coding_session
        self._refs[session_id] = ref
        _record_session_path(session_id, coding_session.session_path)
        return ref

    async def resume(self, session: HarnessSessionRef) -> HarnessSessionRef:
        from superqode.rlm.delegation_policy import DelegationPolicy

        DelegationPolicy.from_config(dict(session.metadata.get("rlm_config") or {}).get("a2a"))
        if session.harness_id != self.descriptor.id:
            raise ValueError(f"RLM adapter cannot resume harness {session.harness_id!r}")
        if session.session_id in self._sessions:
            return self._refs.get(session.session_id, session)
        metadata = dict(session.metadata)
        working_directory = (
            Path(str(metadata.get("working_directory") or Path.cwd())).expanduser().resolve()
        )
        request = HarnessCreateRequest(
            harness_id=self.descriptor.id,
            provider=str(metadata.get("provider") or ""),
            model=str(metadata.get("model") or ""),
            working_directory=working_directory,
            session_id=session.session_id,
            metadata=metadata,
        )
        if self._resident:
            return await self._open_resident(
                request,
                session.session_id,
                working_directory,
                external_session_id=session.external_session_id,
            )
        existing = str(metadata.get("session_path") or "") or _indexed_session_path(
            session.session_id, working_directory
        )
        coding_session = await self._open(
            request,
            working_directory,
            session_path=existing or None,
        )
        ref = HarnessSessionRef(
            session_id=session.session_id,
            harness_id=self.descriptor.id,
            external_session_id=(await coding_session.info()).id,
            metadata={
                **metadata,
                "session_path": str(coding_session.session_path),
                "model_tools": list(_model_tools(metadata)),
                "pure_permissions": _pure_permissions(metadata),
            },
        )
        self._sessions[session.session_id] = coding_session
        self._refs[session.session_id] = ref
        _record_session_path(session.session_id, coding_session.session_path)
        return ref

    async def _open_resident(
        self,
        request: HarnessCreateRequest,
        session_id: str,
        working_directory: Path,
        *,
        external_session_id: str | None = None,
    ) -> HarnessSessionRef:
        from superqode.rlm.root_runtime import RootRuntimeClient

        # Backend requests carry live control-plane objects such as
        # ``_harness_store``. A resident worker is a process boundary, so its
        # manifest contains only portable public configuration.
        metadata = {
            **_portable_metadata(request.metadata),
            "provider": request.provider,
            "model": request.model,
            "working_directory": str(working_directory),
            "model_tools": list(
                _model_tools(
                    {**request.metadata, "model": request.model, "provider": request.provider}
                )
            ),
            "persistent_python": True,
            "pure_permissions": _pure_permissions(request.metadata),
            "resident_root": True,
        }
        client = RootRuntimeClient(
            session_id,
            {
                "session_id": session_id,
                "external_session_id": external_session_id or "",
                "provider": request.provider,
                "model": request.model,
                "working_directory": str(working_directory),
                "metadata": metadata,
            },
        )
        status = await client.ensure()
        if status.session_path:
            metadata["session_path"] = status.session_path
            _record_session_path(session_id, status.session_path)
        ref = HarnessSessionRef(
            session_id=session_id,
            harness_id=self.descriptor.id,
            external_session_id=status.external_session_id or external_session_id or session_id,
            metadata=metadata,
        )
        self._runtime_clients[session_id] = client
        self._refs[session_id] = ref
        return ref

    async def _open(
        self,
        request: HarnessCreateRequest,
        working_directory: Path,
        *,
        session_path: str | None = None,
    ) -> Any:
        if self._session_factory is not None:
            return await self._session_factory(request, working_directory, session_path)
        from superqode.pipy.ai.models import resolve_model
        from superqode.rlm.coding_session import RLMCodingSession, RLMCodingSessionOptions
        from superqode.rlm.context import ContextPolicy
        from superqode.rlm.sandbox import RLMSandboxConfig
        from superqode.rlm.subcalls import SubcallPolicy
        from superqode.rlm.profile import RLMProfile
        from superqode.rlm.budget import BudgetPolicy

        limits = dict(request.metadata.get("rlm_config") or {})
        # The backend resolves the profile once, where the HarnessSpec and its
        # execution policy are both in scope. Falling back to the raw runtime
        # config keeps direct adapter use working.
        sandbox = RLMSandboxConfig.from_config(request.metadata.get("rlm_sandbox") or limits)
        raw_thinking = (
            str(
                request.metadata.get("reasoning_effort")
                or os.environ.get("SUPERQODE_REASONING_EFFORT")
                or "off"
            )
            .strip()
            .lower()
        )
        thinking_level = (
            raw_thinking
            if raw_thinking in {"off", "minimal", "low", "medium", "high", "xhigh"}
            else ("xhigh" if raw_thinking == "max" else "off")
        )
        options = RLMCodingSessionOptions(
            cwd=working_directory,
            model=resolve_model(request.model or "", provider=request.provider or ""),
            thinking_level=thinking_level,
            tool_names=RLMProfile.from_config(limits).tools,
            max_depth=int(limits.get("max_depth", 3)),
            max_children=int(limits.get("max_children", 8)),
            max_parallel=int(limits.get("max_parallel", 4)),
            goal=str(limits.get("goal") or ""),
            autonomous=bool(limits.get("autonomous", False)),
            gates=tuple(str(item) for item in limits.get("gates") or ()),
            autonomous_max_rounds=int(limits.get("autonomous_max_rounds", 3)),
            gate_timeout=float(limits.get("gate_timeout", 120.0)),
            durable_children=bool(limits.get("durable_children", True)),
            sandbox=sandbox,
            subcall_policy=SubcallPolicy.from_config(limits),
            context_policy=ContextPolicy.from_config(limits),
            a2a_config=limits.get("a2a"),
            profile=RLMProfile.from_config(limits),
            budget_policy=BudgetPolicy.from_config(limits.get("budget")),
        )
        if session_path and Path(session_path).is_file():
            return await RLMCodingSession.resume(options, session_path=session_path)
        return await RLMCodingSession.create(options)

    async def send(
        self,
        session: HarnessSessionRef,
        message: HarnessMessage,
    ) -> AsyncIterator[HarnessEvent]:
        if self._resident:
            client = await self._runtime(session)
            command_id = await client.submit(
                "send",
                {"content": message.content, "message_id": message.message_id},
            )
            async for event in client.events(command_id):
                yield event
            return
        coding_session = await self._require(session)
        budget = getattr(coding_session, "budget", None)
        before = budget.snapshot() if budget is not None else None
        manager = getattr(coding_session, "delegation_manager", None)
        remote_before = len(manager.store.records(manager.root)) if manager is not None else 0
        async for event in self._send_inprocess(coding_session, message):
            if event.type in {"run_end", "run.failed"} and budget is not None:
                from superqode.rlm.budget import usage_delta

                remote_after = (
                    len(manager.store.records(manager.root)) if manager is not None else 0
                )
                yield HarnessEvent(
                    type="rlm.usage",
                    data={
                        **usage_delta(before, budget.snapshot()),
                        "remote_tasks": remote_after - remote_before,
                        "remote_usage_known": remote_after == remote_before,
                    },
                )
            yield event

    async def _send_inprocess(self, coding_session, message):
        model = coding_session.harness.get_model()
        yield HarnessEvent(
            type="model.requested",
            data={"provider": model.provider, "model": model.id, "runtime": "rlm"},
        )
        yield HarnessEvent(
            type="message.created",
            data={"role": "user", "content": message.content},
        )
        from superqode.rlm.policy import gate_feedback, run_completion_gates

        prompt = message.content
        policy = coding_session.policy
        rounds = policy.max_rounds if policy.autonomous and policy.gates else 1
        for round_number in range(1, rounds + 1):
            stream = coding_session.prompt_events(prompt)
            async for event in stream:
                if getattr(event, "type", "") == "agent_end":
                    continue
                for translated in translate_event(event, runtime="rlm"):
                    yield translated
            result = await stream.result()
            if getattr(result, "stop_reason", "") in {"error", "aborted"}:
                yield HarnessEvent(
                    type="run.failed",
                    data={"error": getattr(result, "error_message", "") or "RLM model turn failed"},
                )
                return
            from superqode.rlm.coding_session import supervisor_for_session

            supervisor = supervisor_for_session(coding_session.session_path)
            active = (
                [r["id"] for r in supervisor.snapshots() if r["status"] in {"queued", "running"}]
                if supervisor
                else []
            )
            if active:
                yield HarnessEvent(
                    type="run.failed",
                    data={
                        "error": "Local child work is still active: " + ", ".join(active),
                        "error_type": "RequiredChildIncomplete",
                    },
                )
                return
            manager = getattr(coding_session, "delegation_manager", None)
            if manager is not None:
                for evidence in manager.evidence():
                    yield HarnessEvent(
                        type="artifact.created",
                        data={
                            "kind": "remote_agent_evidence",
                            "artifact_id": evidence["id"],
                            "metadata": evidence,
                        },
                    )
                errors = manager.completion_errors()
                if errors:
                    yield HarnessEvent(
                        type="run.failed",
                        data={
                            "error": "; ".join(errors),
                            "error_type": "RequiredDelegationIncomplete",
                        },
                    )
                    return
            policy = coding_session.policy
            command_errors = (
                await coding_session.command_completion_errors()
                if hasattr(coding_session, "command_completion_errors")
                else []
            )
            if command_errors:
                yield HarnessEvent(
                    type="run.failed",
                    data={"error": "; ".join(command_errors), "error_type": "CommandIncomplete"},
                )
                return
            if not policy.autonomous or not policy.gates:
                yield HarnessEvent(type="run_end", data={"status": "completed"})
                return
            yield HarnessEvent(
                type="autonomous_gates_start",
                data={"round": round_number, "gates": list(policy.gates)},
            )
            results = await run_completion_gates(
                policy.gates,
                cwd=coding_session.cwd,
                timeout=policy.gate_timeout,
                # Under an isolated profile this sends the gate into the same
                # boundary the model's Python runs in.
                runner=getattr(coding_session, "gate_runner", None),
            )
            passed = all(result.ok for result in results)
            yield HarnessEvent(
                type="autonomous_gates_result",
                data={
                    "round": round_number,
                    "passed": passed,
                    "results": [result.to_dict() for result in results],
                },
            )
            if passed:
                yield HarnessEvent(type="run_end", data={"status": "completed"})
                return
            if round_number == rounds:
                yield HarnessEvent(
                    type="error",
                    data={
                        "error": f"Autonomous completion gates still fail after {rounds} rounds",
                        "error_type": "RLMCompletionGateError",
                    },
                )
                return
            prompt = gate_feedback(results)

    async def steer(self, session: HarnessSessionRef, message: HarnessMessage) -> None:
        if self._resident:
            await (await self._runtime(session)).control("steer", {"content": message.content})
            return
        coding_session = await self._require(session)
        await coding_session.steer(message.content)

    async def cancel(self, session: HarnessSessionRef) -> None:
        if self._resident:
            await (await self._runtime(session)).control("cancel")
            return
        coding_session = await self._require(session)
        await coding_session.abort()
        manager = getattr(coding_session, "delegation_manager", None)
        if manager is not None:
            await manager.cancel_required()

    async def close(self, session: HarnessSessionRef) -> None:
        coding = self._sessions.pop(session.session_id, None)
        if coding is not None:
            manager = getattr(coding, "delegation_manager", None)
            if manager is not None:
                await manager.close()
            backend = getattr(coding, "sandbox_backend", None)
            if backend is not None:
                await backend.close()

    async def checkpoint(self, session: HarnessSessionRef) -> HarnessCheckpoint:
        if self._resident:
            events = await (await self._runtime(session)).request("checkpoint")
            raw = next(
                (event.data for event in events if event.type == "checkpoint.created"),
                None,
            )
            if raw is None:
                raise RuntimeError("Resident RLM worker did not return a checkpoint")
            return HarnessCheckpoint(
                session_id=str(raw.get("session_id") or session.session_id),
                harness_id=str(raw.get("harness_id") or self.descriptor.id),
                checkpoint_id=str(raw.get("checkpoint_id") or f"checkpoint_{uuid4().hex}"),
                external_checkpoint_id=raw.get("external_checkpoint_id"),
                created_at=float(raw.get("created_at") or 0.0),
                state=dict(raw.get("state") or {}),
            )
        ref = self._refs.get(session.session_id, session)
        coding_session = self._sessions.get(session.session_id)
        leaf = await coding_session.session.get_leaf_id() if coding_session else None
        return HarnessCheckpoint(
            session_id=session.session_id,
            harness_id=self.descriptor.id,
            external_checkpoint_id=leaf,
            state={
                "session_path": str(ref.metadata.get("session_path") or ""),
                "leaf_id": leaf or "",
                "provider": str(ref.metadata.get("provider") or ""),
                "model": str(ref.metadata.get("model") or ""),
                "kernel_continuity": "serializable-checkpoint",
            },
        )

    async def _require(self, session: HarnessSessionRef) -> Any:
        active = self._sessions.get(session.session_id)
        if active is not None:
            return active
        await self.resume(session)
        return self._sessions[session.session_id]

    async def _runtime(self, session: HarnessSessionRef) -> Any:
        active = self._runtime_clients.get(session.session_id)
        if active is not None:
            await active.ensure()
            return active
        await self.resume(session)
        return self._runtime_clients[session.session_id]


def _pure_permissions(metadata: dict[str, Any]) -> bool:
    """Whether this concrete session runs without an interpreter boundary."""
    from superqode.rlm.sandbox import RLMSandboxConfig

    limits = dict(metadata.get("rlm_config") or {})
    sandbox = RLMSandboxConfig.from_config(metadata.get("rlm_sandbox") or limits)
    return not sandbox.isolated


def _portable_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Return the JSON-safe, public subset allowed across the worker boundary."""

    portable: dict[str, Any] = {}
    for key, value in metadata.items():
        if str(key).startswith("_"):
            continue
        converted = _portable_value(value)
        if converted is not _NOT_PORTABLE:
            portable[str(key)] = converted
    return portable


_NOT_PORTABLE = object()


def _portable_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (list, tuple)):
        converted = [_portable_value(item) for item in value]
        return [item for item in converted if item is not _NOT_PORTABLE]
    if isinstance(value, dict):
        return _portable_metadata(value)
    return _NOT_PORTABLE


def _record_session_path(session_id: str, session_path: Path | str) -> None:
    from superqode.rlm.config import SESSION_INDEX_NAME

    path = Path(session_path)
    index = path.parent / SESSION_INDEX_NAME
    try:
        entries = _read_index(index)
        if entries.get(session_id) == str(path):
            return
        entries[session_id] = str(path)
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(json.dumps(entries, indent=2, sort_keys=True), encoding="utf-8")
    except OSError:
        return


def _indexed_session_path(session_id: str, working_directory: Path) -> str:
    from superqode.rlm.config import session_index_for

    try:
        entries = _read_index(session_index_for(working_directory))
    except OSError:
        return ""
    recorded = str(entries.get(session_id) or "")
    return recorded if recorded and Path(recorded).is_file() else ""


def _read_index(index: Path) -> dict[str, str]:
    if not index.is_file():
        return {}
    try:
        loaded = json.loads(index.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return (
        {str(key): str(value) for key, value in loaded.items()} if isinstance(loaded, dict) else {}
    )


def _model_tools(metadata):
    from superqode.rlm.profile import RLMProfile

    from superqode.rlm.interaction import adapt
    from superqode.rlm.sandbox import RLMSandboxConfig
    from superqode.pipy.stream import Model

    config = metadata.get("rlm_config") or {}
    profile = RLMProfile.from_config(config)
    sandbox = RLMSandboxConfig.from_config(metadata.get("rlm_sandbox") or config)
    model = Model(id=metadata.get("model") or "", provider=metadata.get("provider") or "")
    return ("ipython", "wait") if adapt(model, profile, sandbox) else profile.tools


__all__ = ["DEFAULT_TOOLS", "RLMHarnessProtocolAdapter"]
