"""Standard-library only. Also mounted inside the isolated kernel."""

from __future__ import annotations

import ast
import asyncio
import inspect
import math
import weakref
from types import SimpleNamespace


class CellRunner:
    """One serialized loop per kernel. Only run tasks while a cell owns the kernel."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.current = None
        weakref.finalize(self, self.loop.close)

    def cancel(self):
        task = self.current
        if task is not None and not task.done():
            self.loop.call_soon_threadsafe(task.cancel)

    def execute(self, code, namespace, timeout=None):
        tree = ast.parse(code)
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None

        def compile_part(node, mode):
            return compile(
                node, "<rlm-python>", mode, ast.PyCF_ALLOW_TOP_LEVEL_AWAIT, dont_inherit=True
            )

        # Validate both halves before executing any writes.
        prefix = compile_part(tree, "exec")
        final = compile_part(ast.Expression(last.value), "eval") if last else None

        async def run():
            value = None
            for part in (prefix, final):
                if part is not None:
                    value = eval(part, namespace, namespace)
                    if part.co_flags & inspect.CO_COROUTINE:
                        value = await value
            return value

        async def bounded():
            try:
                async with asyncio.timeout(timeout):
                    return await run()
            finally:
                # Only supervisor-owned work may outlive a cell.
                pending = asyncio.all_tasks() - {asyncio.current_task()}
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)

        self.current = self.loop.create_task(bounded())
        try:
            return self.loop.run_until_complete(self.current)
        finally:
            self.current = None


def _seconds(seconds):
    seconds = float(seconds)
    if not math.isfinite(seconds) or not 0 <= seconds <= 300:
        raise ValueError("Wait must be between 0 and 300 seconds")
    return seconds


class ShellJob:
    def __init__(self, handle):
        self._handle = handle
        self.id = handle.id
        state = handle.status()
        self.running = state["state"] in {"starting", "running"}
        self.timed_out = state["state"] == "timed_out"
        self.exit_code = None if self.timed_out else state["returncode"]
        self.error = state["reason"] or None
        self.truncated = False
        parts = []
        for stream in ("stdout", "stderr"):
            size = state[stream + "_chars"]
            if not size:
                continue
            chunk = handle.read(stream=stream, size=4096 if size > 8192 else 8192)
            parts.append(chunk["text"])
            if size > 8192:
                parts.extend(
                    ["\n…\n", handle.read(stream=stream, start=size - 4096, size=4096)["text"]]
                )
            self.truncated |= bool(chunk["omitted"] or size > 8192)
        self.text = "".join(parts)

    async def result(self, yield_after=300):
        deadline = asyncio.get_running_loop().time() + _seconds(yield_after)
        while self._handle.status()["state"] in {"starting", "running"}:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            await asyncio.sleep(min(0.05, remaining))
        return ShellJob(self._handle)

    async def read(self, cursor=0, size=4000, stream="stdout"):
        return self._handle.read(start=cursor, size=size, stream=stream)

    async def cancel(self):
        self._handle.cancel()
        return ShellJob(self._handle)

    def __repr__(self):
        return f"ShellJob(id={self.id!r}, running={self.running}, exit_code={self.exit_code}, text={self.text!r})"


class Shell:
    def __init__(self, commands):
        self.commands = commands

    async def run(
        self, command, *, yield_after=10, timeout=None, env=None, cwd=None, request_id=None
    ):
        delay = _seconds(yield_after)
        handle = self.commands.start(
            command,
            timeout=120 if timeout is None else timeout,
            env=env,
            cwd=cwd,
            request_id=request_id,
        )
        return await ShellJob(handle).result(delay)

    def get(self, identity):
        return ShellJob(self.commands.handle(identity))


class Child:
    def __init__(self, handle, name):
        self._handle = handle
        self.id = handle.id
        self.name = name or self.id

    async def info(self):
        return self._handle.status()

    async def result(self):
        while self._handle.status()["status"] in {"queued", "running"}:
            await asyncio.sleep(0.1)
        return self._handle.wait()

    async def cancel(self):
        self._handle.cancel()

    async def send(self, message):
        self._handle.send(message)

    def __repr__(self):
        return f"Child(id={self.id!r}, name={self.name!r})"


class Agents:
    def __init__(self, rlm):
        self.rlm = rlm
        self.names = {}

    async def spawn(self, task, name=None):
        if name and name in self.names:
            raise ValueError("Child name already in use")
        child = Child(self.rlm.run(task), name)
        self.names[child.name] = child.id
        return child

    async def list(self):
        return [{k: row[k] for k in ("id", "status")} for row in self.rlm.agents()]

    async def get(self, name):
        identity = self.names.get(name, name)
        return Child(self.rlm.child_handle(identity), name)


class History:
    def __init__(self, history):
        self.search = history.search
        self.read = history.read
        self.stats = history.stats

    def text(self, identity):
        chunks = []
        start = 0
        while True:
            page = self.read(identity, start=start, size=20000)
            chunks.append(page["text"])
            if not page["more"]:
                return "".join(chunks)
            start += len(page["text"])

    async def __call__(self):
        return SimpleNamespace(messages=self.search(limit=50)[::-1], stats=self.stats())


def install(namespace):
    workspace = namespace["workspace"]
    rlm = namespace["rlm"]

    async def edit(path, old_str, new_str):
        return workspace.edit(path, old_str, new_str, unique=True)

    namespace["edit"] = edit
    namespace["history"] = rlm.history = History(namespace["history"])
    rlm.shell = Shell(namespace["commands"])
    if not hasattr(rlm, "agent"):
        rlm.agent = Agents(rlm)
