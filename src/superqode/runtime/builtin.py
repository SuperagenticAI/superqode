"""Builtin runtime — thin wrapper around the existing AgentLoop.

Zero behavior change. Exists so callers can use the same factory and Protocol
for all backends.
"""

from __future__ import annotations

import inspect
from typing import Any, AsyncIterator, Callable

from ..agent.loop import AgentLoop, AgentResponse
from ..harness.events import HarnessEvent
from ..tools.base import ToolResult


class BuiltinRuntime:
    """Wraps :class:`superqode.agent.loop.AgentLoop` behind the AgentRuntime Protocol."""

    name = "builtin"

    def __init__(self, **kwargs):
        # ``harness_spec`` is metadata the harness backend passes to every
        # runtime; the builtin AgentLoop doesn't take it directly, but this
        # wrapper uses it for persistent approval memory.
        self._harness_spec = kwargs.pop("harness_spec", None)
        self._cleanups: list[Callable[[], Any]] = []
        self._closed = False
        self._tools_to_close: list[Any] | None = None
        self._loop = AgentLoop(**kwargs)
        if self._harness_spec is not None and self._loop.config.harness_spec is None:
            self._loop.config.harness_spec = self._harness_spec
        self._loop.pause_on_approval = True

    def attach_cleanup(self, callback: Callable[[], Any]) -> None:
        """Register an async or sync cleanup callback run once on ``aclose()``."""
        if callback not in self._cleanups:
            self._cleanups.append(callback)

    async def suspend_tools(self) -> None:
        """Suspend stateful tools (e.g. idle Monty REPL workers) across approval pauses."""
        tools_reg = getattr(self._loop, "tools", None)
        if tools_reg is None:
            return
        for tool in tools_reg.list():
            suspend_fn = getattr(tool, "suspend", None)
            if suspend_fn is None:
                continue
            try:
                res = suspend_fn()
                if inspect.isawaitable(res):
                    await res
            except Exception:
                pass

    def capture_tools_for_close(self) -> None:
        """Remember the tools to close before the shared registry is replaced."""
        tools_reg = getattr(self._loop, "tools", None)
        self._tools_to_close = list(tools_reg.list()) if tools_reg is not None else []

    async def aclose(self) -> None:
        """Close stateful tools and any attached host resources (idempotent)."""
        if self._closed:
            return
        self._closed = True
        from ..agent.background_compaction import cancel

        cancel(self._loop)
        tools = self._tools_to_close
        if tools is None:
            tools_reg = getattr(self._loop, "tools", None)
            tools = list(tools_reg.list()) if tools_reg is not None else []
        for tool in tools:
            close_fn = getattr(tool, "aclose", None)
            if close_fn is None:
                continue
            try:
                res = close_fn()
                if inspect.isawaitable(res):
                    await res
            except Exception:
                pass
        cleanups, self._cleanups = list(self._cleanups), []
        for cb in cleanups:
            try:
                res = cb()
                if inspect.isawaitable(res):
                    await res
            except Exception:
                pass

    @property
    def loop(self) -> AgentLoop:
        """Escape hatch for code that needs the underlying AgentLoop (e.g. pure_mode)."""
        return self._loop

    async def run(self, prompt: str, *, images=None) -> AgentResponse:
        return await self._loop.run(prompt, images=images)

    def run_streaming(self, prompt: str, *, images=None) -> AsyncIterator[str]:
        return self._loop.run_streaming(prompt, images=images)

    def get_pending_approvals(self) -> list[dict]:
        pending = self._loop._pending_approval
        if not pending:
            return []
        return [
            {
                **pending,
                "arguments": dict(pending.get("arguments") or {}),
            }
        ]

    async def approve_and_resume(self, index: int = 0, always: bool = False) -> AgentResponse:
        from ..agent.peer_agents import _approve_loop_pending

        return await _approve_loop_pending(
            self._loop, index=index, always=always, harness_spec=self._harness_spec
        )

    async def reject_and_resume(
        self,
        index: int = 0,
        message: str | None = None,
        always: bool = False,
    ) -> AgentResponse:
        if index != 0 or not self._loop._pending_approval:
            raise RuntimeError("No pending approval to reject")
        pending = dict(self._loop._pending_approval)
        self._loop._pending_approval = None
        self._loop.discard_approval_continuation()
        tool_name = str(pending.get("tool_name") or "")
        if always and self._harness_spec is not None:
            from ..harness.approval_memory import remember_approval_decision

            remember_approval_decision(
                self._harness_spec,
                tool_name=tool_name,
                arguments=dict(pending.get("arguments") or {}),
                action="deny",
            )
        reason = message or f"Permission rejected for tool: {tool_name}"
        return AgentResponse(
            content=reason,
            messages=[],
            tool_calls_made=0,
            iterations=0,
            stopped_reason="complete",
        )

    async def run_harness_events(self, prompt: str, *, images=None) -> AsyncIterator[HarnessEvent]:
        """Run with normalized harness events from the native AgentLoop callbacks.

        Tool and thinking events are published as they happen. Waiting for the
        next text chunk hid a web search until the model started writing again.
        """
        import asyncio

        from .tool_events import tool_call_event_data, tool_result_event_data

        queue: asyncio.Queue = asyncio.Queue()
        finished = object()
        previous_execution = getattr(self._loop, "on_execution_event", None)
        previous_tool_call = self._loop.on_tool_call
        previous_tool_result = self._loop.on_tool_result
        previous_thinking = self._loop.on_thinking
        previous_systemone = self._loop.on_systemone

        def on_tool_call(name: str, args: dict) -> None:
            if previous_tool_call is not None:
                previous_tool_call(name, args)
            queue.put_nowait(HarnessEvent(type="tool_call", data=tool_call_event_data(name, args)))

        def on_tool_result(name: str, result: ToolResult) -> None:
            if previous_tool_result is not None:
                previous_tool_result(name, result)
            queue.put_nowait(
                HarnessEvent(type="tool_result", data=tool_result_event_data(name, result))
            )

        async def on_thinking(text: str) -> None:
            if previous_thinking is not None:
                await previous_thinking(text)
            if text:
                queue.put_nowait(HarnessEvent(type="thinking", data={"text": text}))

        def on_systemone(decision: dict) -> None:
            if previous_systemone is not None:
                previous_systemone(decision)
            queue.put_nowait(HarnessEvent(type="systemone.decision", data=decision))

        async def pump() -> None:
            try:
                async for chunk in self._loop.run_streaming(prompt, images=images):
                    if chunk:
                        queue.put_nowait(HarnessEvent(type="model_delta", data={"text": chunk}))
                if self._loop.config.tool_contract_version == "silicon-v1" or getattr(
                    self._loop, "last_stream_error", None
                ):
                    queue.put_nowait(
                        HarnessEvent(
                            type="model_result",
                            data={
                                "stopped_reason": "complete"
                                if self._loop.last_stream_completed
                                else "incomplete",
                                "error": self._loop.last_stream_error,
                            },
                        )
                    )
            except BaseException as exc:
                queue.put_nowait(exc)
            finally:
                queue.put_nowait(finished)

        self._loop.on_execution_event = lambda kind, data: queue.put_nowait(
            HarnessEvent(type=kind, data=data)
        )
        self._loop.on_tool_call = on_tool_call
        self._loop.on_tool_result = on_tool_result
        self._loop.on_thinking = on_thinking
        self._loop.on_systemone = on_systemone
        yield HarnessEvent(type="model_request", data={"runtime": self.name})
        from superqode.agent.hooks import AFTER_COMPACT

        def compacted(ctx, tokens=0, messages=None, strategy="", *_):
            queue.put_nowait(
                HarnessEvent(
                    type="harness.compaction.end",
                    data={"tokens_before": tokens, "strategy": strategy},
                )
            )

        hooks = getattr(self._loop, "hooks", None)
        hook_name = f"stream_compaction_{id(queue)}"
        if hooks is not None:
            hooks.register(AFTER_COMPACT, compacted, name=hook_name)
        pump_task = asyncio.create_task(pump())
        try:
            while True:
                item = await queue.get()
                if item is finished:
                    break
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            if hooks is not None:
                hooks.unregister(AFTER_COMPACT, hook_name)
            self._loop.on_execution_event = previous_execution
            self._loop.on_tool_call = previous_tool_call
            self._loop.on_tool_result = previous_tool_result
            self._loop.on_thinking = previous_thinking
            self._loop.on_systemone = previous_systemone
            if not pump_task.done():
                pump_task.cancel()
            try:
                await pump_task
            except (asyncio.CancelledError, Exception):
                pass

    def cancel(self) -> None:
        self._loop.cancel()

    def reset_cancellation(self) -> None:
        self._loop.reset_cancellation()
