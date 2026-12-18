"""Harness Protocol v1 adapter for the native PiPy harness.

PiPy lives in ``superqode.pipy``. This module is the only
place that knows both PiPy's event vocabulary and SuperQode's, translating one
into the other so PiPy runs through the normal catalog, kernel and TUI route.

PiPy is imported lazily: the harness package should stay importable without
pulling the whole agent brain in.
"""

from __future__ import annotations

import json
import os
from .execution_contract import execution_contract

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from .events import HarnessEvent
from .protocol import (
    HarnessCapabilities,
    HarnessCheckpoint,
    HarnessCreateRequest,
    HarnessDescriptor,
    HarnessMessage,
    HarnessSessionRef,
)

#: PiPy tool names, in pi's own order.
DEFAULT_TOOLS: tuple[str, ...] = ("read", "bash", "edit", "write")


class PiPyHarnessProtocolAdapter:
    """Run a :class:`~superqode.pipy.PiPyCodingSession` behind the portable lifecycle."""

    def __init__(self, *, session_factory: Any | None = None) -> None:
        self.descriptor = HarnessDescriptor(
            id="pipy",
            name="PiPy",
            description=(
                "A native Python harness: event-first loop, parallel "
                "tools, session tree, and a small tool surface. Runs with the "
                "permissions of the process, as pi does."
            ),
            adapter_version="1.0",
            capabilities=HarnessCapabilities(
                streaming=True,
                resume=True,
                steer=True,
                cancel=True,
                checkpoint=True,
                # Deliberate. PiPy has no approval path; that is the point of it.
                approvals=False,
                tools=True,
                usage=True,
            ),
            metadata={
                "pure_permissions": True,
                "execution_contract": execution_contract(
                    runtime="pipy", continuity="native-resume"
                ).to_dict(),
                "tools": list(DEFAULT_TOOLS),
                "session_format": "pi-jsonl-v3",
            },
        )
        self._session_factory = session_factory
        self._sessions: dict[str, Any] = {}
        self._refs: dict[str, HarnessSessionRef] = {}
        self._mcp: dict[str, Any] = {}
        self._context_hosts: dict[str, Any] = {}

    # -- lifecycle -------------------------------------------------------- #

    async def create(self, request: HarnessCreateRequest) -> HarnessSessionRef:
        if request.harness_id != self.descriptor.id:
            raise ValueError(f"PiPy adapter cannot create harness {request.harness_id!r}")
        session_id = request.session_id or f"pipy-{uuid4().hex[:12]}"
        working_directory = request.working_directory.expanduser().resolve()
        coding_session = await self._open(request, working_directory)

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
                "pure_permissions": True,
            },
        )
        self._sessions[session_id] = coding_session
        self._refs[session_id] = ref
        if not request.metadata.get("verification_root"):
            _record_session_path(session_id, coding_session.session_path)
        return ref

    async def resume(self, session: HarnessSessionRef) -> HarnessSessionRef:
        if session.harness_id != self.descriptor.id:
            raise ValueError(f"PiPy adapter cannot resume harness {session.harness_id!r}")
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
        # A fresh backend, and so a fresh adapter, is built per request, so the
        # in-memory cache never survives to the next turn.
        existing = (
            ""
            if metadata.get("verification_root")
            else (
                str(metadata.get("session_path") or "")
                or _indexed_session_path(session.session_id, working_directory)
            )
        )
        coding_session = await self._open(request, working_directory, session_path=existing or None)
        ref = HarnessSessionRef(
            session_id=session.session_id,
            harness_id=self.descriptor.id,
            external_session_id=(await coding_session.info()).id,
            metadata={**metadata, "session_path": str(coding_session.session_path)},
        )
        self._sessions[session.session_id] = coding_session
        self._refs[session.session_id] = ref
        if not metadata.get("verification_root"):
            _record_session_path(session.session_id, coding_session.session_path)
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
        from superqode.pipy.coding_session import CodingSessionOptions, PiPyCodingSession
        from .pipy_governance import guard_pipy_tools, mark_policy_denial

        runtime_config = request.metadata.get("runtime_config") or {}
        from .pipy_context import PiPyContextHost

        context_config = dict(runtime_config.get("context") or {})
        context_config.setdefault(
            "conditional_instructions", runtime_config.get("conditional_instructions", False)
        )
        context_host = PiPyContextHost(context_config)
        transform = guard_pipy_tools
        if request.metadata.get("verification_root"):
            from .verification import scoped_pipy_tools

            def transform(tools):
                return scoped_pipy_tools(guard_pipy_tools(tools), working_directory)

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
        options = CodingSessionOptions(
            cwd=working_directory,
            model=resolve_model(request.model or "", provider=request.provider or ""),
            thinking_level=thinking_level,
            tool_names=tuple(request.metadata.get("tools") or DEFAULT_TOOLS),
            tool_transform=transform,
            max_turns=int(request.metadata.get("agent_max_iterations") or 0),
            session_root=Path(request.metadata["verification_root"]) / "pipy-sessions"
            if request.metadata.get("verification_root")
            else None,
            skill_directories=() if request.metadata.get("verification_root") else None,
            include_prompt_templates=not bool(request.metadata.get("verification_root")),
            include_context_files=runtime_config.get("context_files") is not False,
            include_system_prompt_files=runtime_config.get("system_prompt_files") is not False,
            custom_prompt=runtime_config.get("system_prompt"),
            append_system_prompt=runtime_config.get("append_system_prompt"),
            context_file_transform=context_host.transform_files
            if context_host.conditional
            else None,
        )
        if request.metadata.get("verification_root"):
            from dataclasses import replace as replace_options
            from superqode.pipy.ai.gateway import GatewayStream

            gateway_stream = GatewayStream()

            def bounded_stream(model, context, stream_options):
                return gateway_stream(
                    model,
                    context,
                    replace_options(
                        stream_options,
                        max_tokens=int(request.metadata.get("agent_max_tokens") or 768),
                    ),
                )

            options.stream_fn = bounded_stream
        from .pipy_mcp import PiPyMCPTools

        program = None
        if runtime_config.get("monty", {}).get("enabled") is True:
            from .pipy_program import PiPyProgramHost

            program = PiPyProgramHost(working_directory, runtime_config)
        mcp = await PiPyMCPTools.create(runtime_config, cwd=working_directory)
        options.extra_tools = mcp.tools
        if context_host.reader_enabled:
            options.extra_tools += (context_host.reader_tool(),)
        if program:
            options.extra_tools += (program.tool(),)
        try:
            if session_path and Path(session_path).is_file():
                session = await PiPyCodingSession.resume(options, session_path=session_path)
            else:
                session = await PiPyCodingSession.create(options)
        except BaseException:
            await mcp.close()
            raise
        self._mcp[str(session.session_path)] = mcp
        context_host.attach(session)
        self._context_hosts[str(session.session_path)] = context_host
        if program:
            program.harness = session.harness
            program.mcp = mcp
        session.harness.on("tool_result", mark_policy_denial)
        return session

    async def close(self, session: HarnessSessionRef) -> None:
        """Release owned transports; the JSONL conversation remains resumable."""
        coding = self._sessions.pop(session.session_id, None)
        if coding is not None:
            self._context_hosts.pop(str(coding.session_path), None)
            mcp = self._mcp.pop(str(coding.session_path), None)
            if mcp is not None:
                await mcp.close()

    # -- running ---------------------------------------------------------- #

    async def send(
        self,
        session: HarnessSessionRef,
        message: HarnessMessage,
    ) -> AsyncIterator[HarnessEvent]:
        coding_session = await self._require(session)
        from superqode.pipy.messages import ImageContent
        from superqode.pipy.ai.gateway import _gateway_content

        images = [
            ImageContent(data=entry["data"], mime_type=entry["mime_type"])
            for entry in message.metadata.get("images", [])
        ]
        if images:
            _gateway_content(images)  # Apply shared bounds before storing the prompt.
        model = coding_session.harness.get_model()
        yield HarnessEvent(
            type="model.requested",
            data={"provider": model.provider, "model": model.id, "runtime": "pipy"},
        )
        # The durable ledger records the conversation, not just the deltas, so
        # both sides of the exchange are announced as messages.
        yield HarnessEvent(
            type="message.created",
            data={"role": "user", "content": message.content},
        )

        from superqode.execution_recovery import active_recovery, recovery_scope

        scope = active_recovery()
        config = session.metadata.get("runtime_config") or {}
        recovery = None
        if scope and config.get("recovery", {}).get("enabled") is True:
            from .pipy_recovery import PiPyRunRecovery

            recovery = PiPyRunRecovery(scope, coding_session, config)
            await recovery.prepare(message.content, images=images)
        try:
            context_host = self._context_hosts.get(str(coding_session.session_path))
            if context_host:
                context_host.run_key = uuid4().hex
            with recovery_scope(recovery.scope if recovery else scope):
                stream = (
                    coding_session.prompt_events(message.content, images)
                    if images
                    else coding_session.prompt_events(message.content)
                )
                async for event in stream:
                    if context_host:
                        while context_host.diagnostics:
                            diagnostic = context_host.diagnostics.pop(0)
                            yield HarnessEvent(
                                type="context."
                                + diagnostic.get("kind", "selection").removeprefix("context_"),
                                data=diagnostic,
                            )
                            if diagnostic.get("candidate_count"):
                                yield HarnessEvent(
                                    type="thinking",
                                    data={
                                        "text": f"Context {diagnostic.get('mode')}: {diagnostic['candidate_count']} evidence references; "
                                        f"{diagnostic.get('chars_before')} -> {diagnostic.get('proposed_chars_after')} proposed characters"
                                    },
                                )
                    for translated in translate_event(event):
                        yield translated
                if recovery and recovery.failure:
                    raise recovery.failure
        finally:
            if recovery:
                recovery.restore()

    async def steer(self, session: HarnessSessionRef, message: HarnessMessage) -> None:
        coding_session = await self._require(session)
        await coding_session.steer(message.content)

    async def cancel(self, session: HarnessSessionRef) -> None:
        coding_session = await self._require(session)
        await coding_session.abort()

    async def checkpoint(self, session: HarnessSessionRef) -> HarnessCheckpoint:
        ref = self._refs.get(session.session_id, session)
        coding_session = self._sessions.get(session.session_id)
        leaf = await coding_session.session.get_leaf_id() if coding_session else None
        return HarnessCheckpoint(
            session_id=session.session_id,
            harness_id=self.descriptor.id,
            # PiPy's tree already records every point worth returning to, so a
            # checkpoint is just the leaf it was taken at.
            external_checkpoint_id=leaf,
            state={
                "session_path": str(ref.metadata.get("session_path") or ""),
                "leaf_id": leaf or "",
                "provider": str(ref.metadata.get("provider") or ""),
                "model": str(ref.metadata.get("model") or ""),
            },
        )

    async def _require(self, session: HarnessSessionRef) -> Any:
        active = self._sessions.get(session.session_id)
        if active is not None:
            return active
        await self.resume(session)
        return self._sessions[session.session_id]


# --------------------------------------------------------------------------- #
# Event translation
# --------------------------------------------------------------------------- #


def translate_event(event: Any, *, runtime: str = "pipy") -> list[HarnessEvent]:
    """Map one PiPy event onto zero or more protocol events.

    Emitted in SuperQode's runtime vocabulary rather than the canonical one, so
    the existing TUI event handler renders PiPy without a second code path.
    """
    kind = getattr(event, "type", "")

    if kind == "save_point" and getattr(event, "compacted_tokens_before", None) is not None:
        return [
            HarnessEvent(
                type="harness.compaction.end",
                data={"strategy": "summary", "tokens_before": event.compacted_tokens_before},
            )
        ]

    if kind == "agent_start":
        return [HarnessEvent(type="run_start", data={"runtime": runtime})]

    if kind == "message_update":
        delta = _delta_text(event)
        thinking = _delta_thinking(event)
        if thinking:
            return [HarnessEvent(type="thinking", data={"text": thinking})]
        if delta:
            return [HarnessEvent(type="model_delta", data={"text": delta})]
        return []

    if kind == "tool_execution_start":
        return [
            HarnessEvent(
                type="tool_call",
                data={
                    "tool_name": event.tool_name,
                    "tool_call_id": event.tool_call_id,
                    "args": dict(event.args or {}),
                },
            )
        ]

    if kind == "tool_execution_update":
        text = _result_text(event.partial_result)
        return (
            [HarnessEvent(type="tool_delta", data={"tool_name": event.tool_name, "text": text})]
            if text
            else []
        )

    if kind == "tool_execution_end":
        details = getattr(event.result, "details", None)
        evidence = {
            key: details[key]
            for key in ("exit_code", "workspace_evidence", "path", "bytes", "first_changed_line")
            if isinstance(details, dict) and key in details
        }
        if isinstance(details, dict) and details.get("patch"):
            evidence["diff_text"] = details["patch"]
        translated = [
            HarnessEvent(
                type="tool_result",
                data={
                    **evidence,
                    "tool_name": event.tool_name,
                    "tool_call_id": event.tool_call_id,
                    "success": not event.is_error,
                    "output": _result_text(event.result),
                    "error": _result_text(event.result) if event.is_error else None,
                },
            )
        ]
        details = getattr(event.result, "details", None)
        if isinstance(details, dict):
            for child_event in details.get("agent_events") or []:
                if isinstance(child_event, dict) and child_event.get("type") == "semantic":
                    identity = f"{event.tool_call_id}:{child_event['id']}"
                    translated.insert(
                        -1,
                        HarnessEvent(
                            type="nested_call",
                            data={
                                "tool_call_id": identity,
                                "tool_name": "llm_query",
                                "parent_tool_call_id": event.tool_call_id,
                            },
                        ),
                    )
                    translated.insert(
                        -1,
                        HarnessEvent(
                            type="nested_result",
                            data={
                                "tool_call_id": identity,
                                "success": child_event["success"],
                                **child_event["usage"],
                            },
                        ),
                    )
                    continue
                mapped = _subagent_event(child_event)
                if mapped is not None:
                    mapped.data["parent_tool_call_id"] = event.tool_call_id
                    translated.insert(-1, mapped)
        return translated

    if kind == "turn_end":
        message = event.message
        usage = getattr(message, "usage", None)
        stop_reason = str(getattr(message, "stop_reason", "stop") or "stop")
        events = [
            HarnessEvent(
                type="turn_complete",
                data={
                    "stop_reason": stop_reason,
                    "usage": _usage_dict(usage),
                },
            )
        ]
        if stop_reason in {"error", "aborted"}:
            detail = str(getattr(message, "error_message", "") or "Model turn failed")
            events.insert(
                0,
                HarnessEvent(
                    type="error",
                    data={
                        "error": detail,
                        "error_type": (
                            "ModelTurnAborted" if stop_reason == "aborted" else "ModelTurnError"
                        ),
                    },
                ),
            )
        text = str(getattr(message, "text", "") or "")
        if text:
            events.insert(
                0,
                HarnessEvent(type="message.created", data={"role": "assistant", "content": text}),
            )
        return events

    if kind == "agent_end":
        return [HarnessEvent(type="run_end", data={"status": "completed"})]

    if kind == "settled":
        return []

    return []


def _record_session_path(session_id: str, session_path: Path | str) -> None:
    """Record which PiPy session a SuperQode session id owns.

    Written beside the sessions it indexes so it follows a relocated root.
    Failures are ignored: they cost continuity, not the run.
    """
    from superqode.pipy.config import SESSION_INDEX_NAME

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
    """Look up a previous turn's session file, or "" when there is none."""
    from superqode.pipy.config import session_index_for

    try:
        entries = _read_index(session_index_for(working_directory))
    except OSError:
        return ""
    # A deleted session must not resurface as a resume failure.
    recorded = str(entries.get(session_id) or "")
    return recorded if recorded and Path(recorded).is_file() else ""


def _read_index(index: Path) -> dict[str, str]:
    if not index.is_file():
        return {}
    try:
        loaded = json.loads(index.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return {str(k): str(v) for k, v in loaded.items()} if isinstance(loaded, dict) else {}


def _delta_text(event: Any) -> str:
    inner = getattr(event, "assistant_message_event", None)
    if inner is not None and getattr(inner, "type", "") == "text_delta":
        return str(getattr(inner, "delta", "") or "")
    return ""


def _delta_thinking(event: Any) -> str:
    inner = getattr(event, "assistant_message_event", None)
    if inner is not None and getattr(inner, "type", "") == "thinking_delta":
        return str(getattr(inner, "delta", "") or "")
    return ""


def _result_text(result: Any) -> str:
    if result is None:
        return ""
    return str(getattr(result, "text", "") or "")


def _usage_dict(usage: Any) -> dict[str, Any]:
    if usage is None:
        return {}
    return {
        "input_tokens": int(getattr(usage, "input", 0) or 0),
        "output_tokens": int(getattr(usage, "output", 0) or 0),
        "thinking_tokens": int(getattr(usage, "reasoning", 0) or 0),
        **(
            {"reasoning_tokens": usage.reasoning}
            if getattr(usage, "reasoning", None) is not None
            else {}
        ),
        **({"cache_write_tokens": usage.cache_write} if getattr(usage, "cache_write", 0) else {}),
        "cached_tokens": int(getattr(usage, "cache_read", 0) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
        "cost_usd": float(getattr(getattr(usage, "cost", None), "total", 0.0) or 0.0),
    }


def _subagent_event(event: Any) -> HarnessEvent | None:
    if not isinstance(event, dict):
        return None
    kind = str(event.get("type") or "")
    agent = event.get("agent") if isinstance(event.get("agent"), dict) else {}
    data = {
        "agent_id": str(agent.get("id") or ""),
        "parent_id": str(agent.get("parent_id") or ""),
        "status": str(agent.get("status") or ""),
        "prompt": str(agent.get("prompt") or ""),
        "model": agent.get("model"),
        "result": event.get("result") or agent.get("result"),
        "error": event.get("error") or agent.get("error"),
        "usage": dict(agent.get("usage") or {}) if isinstance(agent.get("usage"), dict) else {},
        "source_event": kind,
    }
    if kind in {"agent.spawned", "agent.reattached"}:
        return HarnessEvent(type="subagent_start", data=data)
    if kind in {"agent.completed", "agent.failed", "agent.cancelled"}:
        return HarnessEvent(type="subagent_result", data=data)
    if kind == "agent.message":
        return HarnessEvent(
            type="subagent_message",
            data={**data, "message": event.get("message"), "mode": event.get("mode")},
        )
    return None


__all__ = ["DEFAULT_TOOLS", "PiPyHarnessProtocolAdapter", "translate_event"]
