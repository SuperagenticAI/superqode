"""One speculative Workbench summary. Only the foreground may replace history."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass
import os
import time

from . import compaction


def enabled(loop):
    spec = getattr(loop.config, "harness_spec", None)
    return (
        os.getenv("SUPERQODE_BACKGROUND_COMPACTION") == "1"
        and spec is not None
        and spec.name == "workbench"
        and spec.runtime.backend == "builtin"
        and not loop.config.harness_delegation_depth
        and not os.getenv("SUPERQODE_MAX_SESSION_TOKENS")
        and not os.getenv("SUPERQODE_MAX_SESSION_COST_USD")
        and not getattr(loop, "_cancelled", False)
        and not getattr(loop, "_approval_continuation", None)
    )


def _identity(loop):
    return (
        loop.session_id,
        loop.config.harness_run_id,
        loop.config.provider,
        loop.config.model,
        id(loop.gateway),
        repr(loop.config.harness_spec.execution_policy),
        id(getattr(loop, "permission_manager", None)),
        loop._compaction_budgets(),
    )


@dataclass
class Snapshot:
    prefix: list
    start: int
    identity: tuple
    task: asyncio.Task

    def valid(self, loop, messages):
        return (
            enabled(loop)
            and self.identity == _identity(loop)
            and messages[: len(self.prefix)] == self.prefix
            and len(messages) > len(self.prefix)
            and messages[len(self.prefix)].role != "tool"
        )


def cancel(loop):
    job = getattr(loop, "_pending_summary", None)
    loop._pending_summary = None
    if job and not job.task.done():
        job.task.cancel()


async def prepare(loop, messages, rows, keep):
    if getattr(loop, "_pending_summary", None):
        return
    # Select a complete range within the current request. Never replace a
    # user instruction, a system message, or half a parallel tool batch.
    start = 1 + max((i for i, m in enumerate(messages) if m.role in {"user", "system"}), default=-1)
    stop = loop._token_budgeted_split(messages, rows, keep)
    stop = min(stop, len(messages) - 1)
    while stop > start and messages[stop].role == "tool":
        stop -= 1
    if stop <= start or messages[start].role != "assistant":
        return
    prefix = deepcopy(messages[:stop])
    head = [loop._strip_image_parts(m) for m in prefix[start:]]
    identity = _identity(loop)

    async def summarize():
        try:
            return await compaction.compact_history(
                head,
                loop.gateway,
                loop.config.provider,
                loop.config.model,
                observe=lambda response: loop._observe_response(response, maintenance=True),
            )
        except Exception:
            return None

    loop._pending_summary = Snapshot(prefix, start, identity, asyncio.create_task(summarize()))


async def apply(loop, messages, rows, threshold):
    job = getattr(loop, "_pending_summary", None)
    if not job:
        return None
    if not job.valid(loop, messages):
        cancel(loop)
        return None
    started = time.monotonic()
    try:
        if not job.task.done():
            await asyncio.wait_for(job.task, timeout=2)
        summary = job.task.result()
    except TimeoutError:
        return None
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
        return None
    finally:
        loop._pending_summary = None
        loop._observe_execution(
            "compaction_wait", blocked_ms=round((time.monotonic() - started) * 1000)
        )
    if not summary or not job.valid(loop, messages):
        return None
    from .loop import AgentMessage

    text = "[Earlier conversation summary]\n\n" + summary
    end = len(job.prefix)
    projected = rows[: job.start] + [{"role": "system", "content": text}] + rows[end:]
    if loop.context_manager.count_tokens(projected) > threshold:
        return None
    return messages[: job.start] + [AgentMessage(role="system", content=text)] + messages[end:]
