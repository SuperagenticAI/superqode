"""Interactive CLI controls and a single input owner for ACP permissions."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import shlex

from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout

from .client import cancel_prompt_with_grace
from .terminal import activity_text, control, require_idle, save_policy, status_text


class InteractiveACP:
    def __init__(self, console, project: Path, agent: str):
        self.console, self.project, self.agent = console, project, agent
        self.prompt = PromptSession()
        self.input_lock = asyncio.Lock()
        self.approval_lock = asyncio.Lock()
        self.approval_done = asyncio.Event()
        self.approval_done.set()
        self.input_task = None
        self.pending = None
        self.next_policy = None

    def write(self, text):
        self.console.print(str(text), markup=False)

    async def permission(self, options, subject):
        async with self.approval_lock:
            self.approval_done.clear()
            try:
                if self.input_task and not self.input_task.done():
                    self.input_task.cancel()
                    await asyncio.gather(self.input_task, return_exceptions=True)
                async with self.input_lock:
                    self.write(subject.get("title") or "Allow operation?")
                    if subject.get("description"):
                        self.write(subject["description"])
                    details = subject.get("subject") or subject.get("rawInput")
                    if details:
                        self.write(json.dumps(details, ensure_ascii=False))
                    try:
                        answer = await self.prompt.prompt_async("Allow once? [y/N] ")
                    except (EOFError, KeyboardInterrupt):
                        answer = ""
                kind = "allow_once" if answer.strip().lower() == "y" else "reject_once"
                return next((o["optionId"] for o in options if o.get("kind") == kind), "")
            finally:
                self.approval_done.set()

    async def _readline(self):
        async with self.input_lock:
            if not self.approval_done.is_set():
                return ""
            try:
                return await self.prompt.prompt_async("> ")
            except EOFError:
                return "exit"
            except KeyboardInterrupt:
                return None

    def attach(self, client):
        async def update(params):
            kind = params["update"]["sessionUpdate"]
            if kind in {"state_update", "subagent_update"}:
                self.write(activity_text(client, include_transcript=False))

        client.on_session_update = update

    async def _cancel(self, client):
        if self.pending and not self.pending.done():
            await cancel_prompt_with_grace(client, self.pending)

    async def run(self, manager, reconnect):
        self.attach(manager._primary)
        self.write(status_text(manager._primary))
        self.write(
            "/protocol [auto|v1|v2], /status, /activity, /auth [id], /sessions [cursor], /config [id value], /new, /resume <id>, /close, /cancel <session|root> session|tool|terminal [id]. Ctrl+C stops the foreground response; exit disconnects."
        )

        async def send(message):
            try:
                if self.next_policy:
                    if manager._primary and manager._primary.is_running():
                        require_idle(manager._primary)
                    selected = self.next_policy
                    if not await reconnect(selected):
                        raise ValueError("ACP reconnect failed; no prompt was sent")
                    self.next_policy = None
                    self.attach(manager._primary)
                    self.write(status_text(manager._primary))
                require_idle(manager._primary)
                await manager.send_message(message)
                for response in await manager.receive_messages():
                    self.write("Agent: " + str(response))
            except Exception as exc:
                self.write(str(exc))

        with patch_stdout():
            try:
                while True:
                    await self.approval_done.wait()
                    self.input_task = asyncio.create_task(self._readline())
                    try:
                        line = await self.input_task
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise
                        continue
                    if line is None:
                        await self._cancel(manager._primary)
                        continue
                    line = line.strip()
                    if line.lower() in {"exit", "quit", "q"}:
                        break
                    if not line:
                        continue
                    if line.startswith("/"):
                        try:
                            words = shlex.split(line[1:])
                            action, args = words[0], words[1:]
                            if action == "protocol":
                                if not args:
                                    self.write(status_text(manager._primary))
                                    if self.next_policy:
                                        self.write("Next session policy: " + self.next_policy)
                                elif len(args) == 1:
                                    if self.pending and not self.pending.done():
                                        raise ValueError(
                                            "Finish or cancel the current response first"
                                        )
                                    require_idle(manager._primary)
                                    save_policy(self.project, self.agent, args[0])
                                    self.next_policy = args[0]
                                    self.write(
                                        "Policy saved. The next prompt opens a fresh session; previous remote context is not replayed."
                                    )
                                else:
                                    raise ValueError("Use /protocol [auto|v1|v2]")
                                continue
                            if action in {
                                "status",
                                "activity",
                                "auth",
                                "sessions",
                                "config",
                                "new",
                                "resume",
                                "close",
                                "cancel",
                            }:
                                if (
                                    self.pending
                                    and not self.pending.done()
                                    and (
                                        action in {"new", "resume", "close"}
                                        or action == "config"
                                        and args
                                    )
                                ):
                                    raise ValueError("Finish or cancel the current response first")
                                self.write(await control(manager._primary, action, args))
                                continue
                        except Exception as exc:
                            self.write(str(exc))
                            continue
                    if self.pending and not self.pending.done():
                        self.write(
                            "Foreground response is running. Use /cancel root session or Ctrl+C; no new prompt was sent."
                        )
                        continue
                    self.pending = asyncio.create_task(send(line))
            finally:
                await self._cancel(manager._primary)
