"""The bash tool.

Ported from ``packages/coding-agent/src/core/tools/bash.ts`` and
``output-accumulator.ts`` of earendil-works/pi (MIT).

Commands run with the permissions of the process, matching pi. Output streams
to the model as it arrives, is truncated from the tail, and spills to a temp
file when it exceeds the budget so nothing is silently lost.
"""

from __future__ import annotations

import asyncio
import os
import signal as process_signal
import tempfile
import time
from pathlib import Path

from ..messages import TextContent
from ..signals import AbortSignal, is_aborted
from ..types import JSONObject
from .base import AgentTool, AgentToolResult, ToolUpdateCallback
from .paths import json_schema
from .truncate import DEFAULT_MAX_BYTES, TruncationResult, format_size, truncate_tail

from superqode.herdr import child_env

#: Minimum gap between streamed output updates, so a chatty command does not
#: flood the event stream.
UPDATE_THROTTLE_SECONDS = 0.1

# Kept as a literal default so POSIX behaviour is byte-for-byte what it was.
# create_bash_tool swaps in the Windows command processor only when the caller
# left this untouched.
DEFAULT_POSIX_SHELL = "/bin/bash"


class OutputAccumulator:
    """Collects command output, spilling the full text to a temp file."""

    def __init__(self, prefix: str = "pipy-bash") -> None:
        self._chunks: list[bytes] = []
        self._prefix = prefix
        self._temp_path: Path | None = None

    def append(self, data: bytes) -> None:
        self._chunks.append(data)

    @property
    def text(self) -> str:
        return b"".join(self._chunks).decode("utf-8", errors="replace")

    def snapshot(
        self, *, persist_if_truncated: bool = False
    ) -> tuple[TruncationResult, str | None]:
        content = self.text
        truncation = truncate_tail(content)
        path: str | None = None
        if truncation.truncated and persist_if_truncated:
            path = str(self._persist(content))
        return truncation, path

    def _persist(self, content: str) -> Path:
        if self._temp_path is None:
            handle = tempfile.NamedTemporaryFile(
                prefix=f"{self._prefix}-", suffix=".txt", delete=False, mode="w", encoding="utf-8"
            )
            handle.close()
            self._temp_path = Path(handle.name)
        self._temp_path.write_text(content, encoding="utf-8")
        return self._temp_path


BASH_DESCRIPTION = (
    "Execute a bash command in the current working directory. Returns stdout and "
    f"stderr. Output is truncated to last 2000 lines or {DEFAULT_MAX_BYTES // 1024}KB "
    "(whichever is hit first). If truncated, full output is saved to a temp file. "
    "Optionally provide a timeout in seconds."
)


def _format_output(
    truncation: TruncationResult,
    full_output_path: str | None,
    empty_text: str = "(no output)",
) -> str:
    text = truncation.content or empty_text
    if not truncation.truncated:
        return text
    start = truncation.total_lines - truncation.output_lines + 1
    end = truncation.total_lines
    if truncation.last_line_partial:
        text += (
            f"\n\n[Showing last {format_size(truncation.output_bytes)} of line {end}. "
            f"Full output: {full_output_path}]"
        )
    elif truncation.truncated_by == "lines":
        text += (
            f"\n\n[Showing lines {start}-{end} of {truncation.total_lines}. "
            f"Full output: {full_output_path}]"
        )
    else:
        text += (
            f"\n\n[Showing lines {start}-{end} of {truncation.total_lines} "
            f"({format_size(DEFAULT_MAX_BYTES)} limit). Full output: {full_output_path}]"
        )
    return text


def _append_status(text: str, status: str) -> str:
    return f"{text}\n\n{status}" if text else status


def create_bash_tool(
    cwd: str | Path,
    *,
    shell: str = DEFAULT_POSIX_SHELL,
    session_env: dict[str, str] | None = None,
) -> AgentTool:
    async def execute(
        tool_call_id: str,
        args: JSONObject,
        signal: AbortSignal | None = None,
        on_update: ToolUpdateCallback | None = None,
    ) -> AgentToolResult:
        command = str(args["command"])
        timeout = args.get("timeout")
        timeout_seconds = float(timeout) if timeout is not None else None

        output = OutputAccumulator()
        last_update = 0.0

        def emit_update() -> None:
            nonlocal last_update
            if on_update is None:
                return
            now = time.monotonic()
            if now - last_update < UPDATE_THROTTLE_SECONDS:
                return
            last_update = now
            truncation, path = output.snapshot(persist_if_truncated=True)
            on_update(
                AgentToolResult(
                    content=[TextContent(text=truncation.content)],
                    details={"full_output_path": path} if path else None,
                )
            )

        if on_update is not None:
            on_update(AgentToolResult(content=[], details=None))

        env = child_env({**os.environ, **(session_env or {})})
        if os.name != "posix" and shell == DEFAULT_POSIX_SHELL:
            # pragma: no cover - Windows has no /bin/bash and no -c flag. Only
            # the untouched default is redirected, so an explicitly passed shell
            # still wins.
            argv = [os.environ.get("COMSPEC", "cmd.exe"), "/c", command]
        else:
            argv = [shell, "-c", command]
        from .host import prepare_command, prepare_env

        env = prepare_env(env)
        argv = prepare_command(argv, Path(cwd))
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            # The TUI owns the terminal. A command such as ``read`` must not
            # block on that stdin, or Escape can no longer reach the harness.
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
            start_new_session=os.name == "posix",
        )

        async def pump() -> None:
            assert process.stdout is not None
            while True:
                chunk = await process.stdout.read(8192)
                if not chunk:
                    break
                output.append(chunk)
                emit_update()

        def kill_owned_processes():
            try:
                if os.name == "posix":
                    os.killpg(process.pid, process_signal.SIGKILL)
                elif process.returncode is None:
                    process.kill()
            except ProcessLookupError:
                pass
            except PermissionError:
                if process.returncode is None:
                    process.kill()

        async def watch_abort() -> None:
            # The signal is cooperative, so poll it rather than requiring the
            # caller to wire a callback into the subprocess.
            while process.returncode is None or not pump_task.done():
                if is_aborted(signal):
                    kill_owned_processes()
                    return
                await asyncio.sleep(0.05)

        pump_task = asyncio.ensure_future(pump())
        abort_task = asyncio.ensure_future(watch_abort())
        timed_out = False
        try:
            try:
                await asyncio.wait_for(
                    asyncio.gather(process.wait(), pump_task), timeout=timeout_seconds
                )
            except TimeoutError:
                timed_out = True
                kill_owned_processes()
        except BaseException:
            kill_owned_processes()
            raise
        finally:
            if timed_out or is_aborted(signal):
                kill_owned_processes()
            abort_task.cancel()
            pump_task.cancel()
            await asyncio.gather(abort_task, pump_task, return_exceptions=True)
            # Reap the killed direct child before releasing its transport.
            if timed_out or is_aborted(signal) or process.returncode is None:
                try:
                    await asyncio.wait_for(process.wait(), timeout=1.0)
                except TimeoutError:
                    pass

        truncation, full_output_path = output.snapshot(persist_if_truncated=True)
        text = _format_output(truncation, full_output_path)
        details: JSONObject = {"exit_code": process.returncode}
        if full_output_path:
            details["full_output_path"] = full_output_path

        if is_aborted(signal):
            raise RuntimeError(_append_status(text, "Command aborted"))
        if timed_out:
            raise RuntimeError(
                _append_status(text, f"Command timed out after {timeout_seconds:g} seconds")
            )
        if process.returncode not in (0, None):
            # pi raises here so the loop turns a failed command into an error
            # tool result, which is what makes a model actually read the output.
            raise RuntimeError(
                _append_status(text, f"Command exited with code {process.returncode}")
            )

        return AgentToolResult(content=[TextContent(text=text)], details=details)

    from superqode.workspace_evidence import instrument_check_tool

    return AgentTool(
        name="bash",
        label="bash",
        description=BASH_DESCRIPTION,
        parameters=json_schema(
            {
                "command": {"type": "string", "description": "Bash command to execute"},
                "timeout": {
                    "type": "number",
                    "description": "Timeout in seconds (optional, no default timeout)",
                },
            },
            ["command"],
        ),
        execute_fn=instrument_check_tool(execute, cwd),
        prompt_snippet="Execute bash commands (ls, grep, find, etc.)",
    )


__all__ = ["BASH_DESCRIPTION", "OutputAccumulator", "create_bash_tool"]
