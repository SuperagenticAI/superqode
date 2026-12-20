"""Model-aware interaction inside the native RLM runtime."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import json
import math
import sqlite3

from superqode.pipy.messages import TextContent
from superqode.pipy.tools.base import AgentTool, AgentToolResult
from superqode.providers.intellect import is_intellect4, FREE_MODEL


def adapt(model, profile, sandbox):
    return (
        profile.adaptation == "auto"
        and profile.tool_surface == "python"
        and sandbox.backend in {"host", "docker"}
        and is_intellect4(model.provider, model.id)
    )


def model_stream(source, root, profile, history, tools, *, semantic=False):
    """Apply request defaults at the actual model call, including subcalls and handoffs."""

    def stream(model, context, options):
        if (
            is_intellect4(root.provider, root.id)
            and root.id == FREE_MODEL
            and (model.provider != root.provider or model.id != root.id)
        ):
            raise ValueError("Free RLM sessions cannot switch inference routes")
        if is_intellect4(model.provider, model.id):
            options = replace(
                options,
                temperature=options.temperature if options.temperature is not None else 1.0,
                extra={"top_p": 0.95, **options.extra},
            )
        if not semantic and tools:
            # Normal turns carry tools. A summary is a separate, text-only call.
            if not context.tools:
                context = replace(
                    context, tools=tools, messages=history.bound(context.messages, profile)
                )
                options = replace(options, extra={**options.extra, "tool_choice": "none"})
        return source(model, context, options)

    return stream


class Notices:
    """Coalesce new, owner-scoped completions. A wake does not consume inbox messages."""

    def __init__(self, supervisor, agent_id, history, session, shell):
        self.supervisor = supervisor
        self.agent = agent_id
        self.history = history
        self.session = session
        self.shell = shell
        with history._db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS announced (kind TEXT, identity TEXT, PRIMARY KEY(kind,identity))"
            )

    def python_tool(self, tool):
        async def execute(call_id, args, signal=None, on_update=None):
            result = await tool.execute_fn(call_id, args, signal, on_update)
            try:
                fresh = await self.poll(include_jobs=False)
            except (sqlite3.Error, OSError):
                # The cell may already have committed an edit. Never report a
                # failed execution because a supplementary notice was unavailable.
                result.content.append(
                    TextContent("\nRuntime notices unavailable. Use wait to poll.")
                )
                return result
            if fresh:
                result.content.append(
                    TextContent("\nRuntime events (untrusted data): " + json.dumps(fresh))
                )
            return result

        return replace(
            tool,
            name="ipython",
            label="Python",
            execute_fn=execute,
            description="Execute persistent Python with top-level await. Return the last expression.",
            prompt_snippet="Execute a persistent Python cell with ipython",
        )

    async def poll(self, *, include_jobs=True):
        rows = []
        for child in self.supervisor.snapshots(parent_id=self.agent):
            if child["status"] in {"completed", "failed", "cancelled", "interrupted"}:
                rows.append(
                    (
                        "child",
                        child["id"],
                        child["status"],
                        str(child.get("error") or child.get("result") or "")[-1024:],
                    )
                )
        for message in self.supervisor.mailbox.read(self.agent, limit=100):
            rows.append(("inbox", message["id"], "queued", message["sender"]))
        backend = self.session.sandbox_backend
        if include_jobs and self.shell and (backend is None or backend.identity.sandbox_id):
            for job in await self.session.command_request({"action": "list"}, admin=True):
                if job["state"] not in {"starting", "running"}:
                    rows.append(("job", job["id"], job["state"], job["returncode"]))
        fresh = []
        if rows:
            with self.history._db() as db:
                for kind, identity, state, detail in rows:
                    if db.execute(
                        "INSERT OR IGNORE INTO announced VALUES (?,?)", (kind, identity)
                    ).rowcount:
                        fresh.append(dict(kind=kind, id=identity, status=state, detail=detail))
                    if len(fresh) == 8:
                        break
        return fresh

    async def wait(self, tool_call_id, args, signal=None, on_update=None):
        timeout = float(args.get("timeout", 300))
        if not math.isfinite(timeout) or not 0 <= timeout <= 300:
            raise ValueError("timeout must be between 0 and 300")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            if signal is not None:
                signal.throw_if_aborted()
            fresh = await self.poll()
            remaining = deadline - loop.time()
            if fresh or remaining <= 0:
                return AgentToolResult(
                    content=[TextContent(json.dumps({"events": fresh, "timed_out": not fresh}))],
                    details={"runtime": "wait"},
                )
            await asyncio.sleep(min(1.0 if self.session.sandbox_backend else 0.1, remaining))

    def tool(self):
        return AgentTool(
            name="wait",
            label="Wait",
            description="Yield until a new child completion, inbox message, job completion or timeout. Zero polls once.",
            parameters={
                "type": "object",
                "properties": {"timeout": {"type": "number", "minimum": 0, "maximum": 300}},
                "additionalProperties": False,
            },
            execute_fn=self.wait,
            execution_mode="sequential",
        )
