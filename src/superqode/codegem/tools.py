"""Exactly six tools. Reuse PiPy's proven file tools, own bounded processes."""

from __future__ import annotations

import asyncio
import codecs
import fnmatch
import json
import os
import re
import shutil
import signal as process_signal
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from superqode.herdr import child_env
from superqode.pipy.messages import TextContent
from superqode.pipy.signals import is_aborted
from superqode.pipy.tools.base import AgentTool, AgentToolResult
from superqode.pipy.tools.files import create_read_tool, create_write_tool, create_edit_tool
from superqode.pipy.tools.paths import json_schema

TOOL_NAMES = ("read", "write", "edit", "search", "python", "bash")
READ_ONLY_TOOLS = frozenset({"read", "search"})
OUTPUT_BYTES = 16000
_SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv"})
_STREAM_UPDATE_INTERVAL = 0.1


def _python_search(cwd: Path, pattern: str, rel_path: str, *, files_only: bool, signal=None) -> str:
    """Bounded pure-Python fallback for search when ripgrep (rg) is not installed."""
    root = (cwd / rel_path).resolve() if rel_path and rel_path != "." else cwd.resolve()
    cwd_resolved = cwd.resolve()
    if not root.exists():
        raise RuntimeError(f"Search path does not exist: {rel_path}")
    matches: list[str] = []
    size = 0
    if files_only:
        candidates = [root] if root.is_file() else _iter_search_files(root)
        for path in candidates:
            if is_aborted(signal):
                raise RuntimeError("Command aborted")
            try:
                rel = str(path.relative_to(cwd_resolved))
            except ValueError:
                rel = str(path)
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(path.name, pattern):
                matches.append(rel)
                size += len(rel) + 1
                if size >= OUTPUT_BYTES:
                    break
        return "\n".join(matches) if matches else "No matches"

    try:
        regex = re.compile(pattern)
    except re.error:
        regex = re.compile(re.escape(pattern))

    candidates = [root] if root.is_file() else _iter_search_files(root)
    for path in candidates:
        if is_aborted(signal):
            raise RuntimeError("Command aborted")
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw[:8192]:
            continue
        try:
            rel = str(path.relative_to(cwd_resolved))
        except ValueError:
            rel = str(path)
        for lineno, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            if regex.search(line):
                entry = f"{rel}:{lineno}:{line}"
                matches.append(entry)
                size += len(entry.encode("utf-8")) + 1
                if size >= OUTPUT_BYTES:
                    return "\n".join(matches)
    return "\n".join(matches) if matches else "No matches"


def _iter_search_files(root: Path):
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for filename in sorted(files):
            yield Path(current) / filename


async def _process(argv, cwd, args, signal=None, on_update=None, *, extra_env=None):
    """Drain without unbounded RAM; kill the process group on timeout/cancel."""
    timeout = min(300.0, max(0.1, float(args.get("timeout", 60))))
    if is_aborted(signal):
        raise RuntimeError("Command aborted")
    from superqode.factory.protection import worker_environment

    env = child_env(
        {
            **os.environ,
            **(extra_env or {}),
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
        }
    )
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=worker_environment(env),
        start_new_session=os.name == "posix",
    )
    retained = bytearray()
    total = 0
    spill = tempfile.NamedTemporaryFile(prefix="codegem-output-", suffix=".txt", delete=False)
    path = Path(spill.name)

    async def pump():
        nonlocal total
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        pending_update: list[str] = []
        last_emit = 0.0

        def flush_update(force: bool = False) -> None:
            nonlocal last_emit
            if not on_update or not pending_update:
                return
            now = time.monotonic()
            if not force and last_emit > 0.0 and (now - last_emit) < _STREAM_UPDATE_INTERVAL:
                return
            delta = "".join(pending_update)
            pending_update.clear()
            last_emit = now
            on_update(AgentToolResult(content=[TextContent(delta)]))

        while chunk := await proc.stdout.read(8192):
            spill.write(chunk)
            total += len(chunk)
            retained.extend(chunk)
            del retained[:-OUTPUT_BYTES]
            if on_update:
                decoded = decoder.decode(chunk)
                if decoded:
                    pending_update.append(decoded)
                    flush_update(force=False)
        if on_update:
            tail = decoder.decode(b"", final=True)
            if tail:
                pending_update.append(tail)
            flush_update(force=True)

    async def watch():
        while proc.returncode is None or not reader.done():
            if is_aborted(signal):
                raise RuntimeError("Command aborted")
            await asyncio.sleep(0.05)

    def kill():
        try:
            if os.name == "posix":
                os.killpg(proc.pid, process_signal.SIGKILL)
            elif proc.returncode is None:
                proc.kill()
        except ProcessLookupError:
            return
        except PermissionError:
            # Some restricted macOS test runners deny process-group signals.
            # Still terminate the direct child; unrestricted hosts take the
            # process-group path above so grandchildren are killed as well.
            if proc.returncode is None:
                proc.kill()

    reader = asyncio.create_task(pump())
    watcher = asyncio.create_task(watch())
    waiter = asyncio.gather(proc.wait(), reader)
    try:
        done, _ = await asyncio.wait(
            (waiter, watcher), timeout=timeout, return_when=asyncio.FIRST_COMPLETED
        )
        if not done:
            raise TimeoutError(f"Command timed out after {timeout:g}s")
        if watcher in done:
            watcher.result()
        await waiter
    except BaseException:
        kill()
        reader.cancel()
        try:
            await asyncio.wait_for(proc.wait(), timeout=1.0)
        except TimeoutError:
            pass
        raise
    finally:
        # Also reap background descendants retaining the output pipe.
        kill()
        for task in (reader, watcher, waiter):
            task.cancel()
        await asyncio.gather(reader, watcher, waiter, return_exceptions=True)
        spill.close()
        if total <= OUTPUT_BYTES:
            path.unlink(missing_ok=True)
    text = retained.decode(errors="replace") or "(no output)"
    if total > OUTPUT_BYTES:
        text += f"\n[Showing last {OUTPUT_BYTES} bytes; full output: {path}]"
    if proc.returncode:
        raise RuntimeError(f"{text}\nCommand exited with code {proc.returncode}")
    return AgentToolResult(content=[TextContent(text)], details={"exit_code": proc.returncode})


def create_tools(cwd: Path, *, config: dict | None = None) -> list[AgentTool]:
    """No MCP, delegation, or hidden model-callable helpers."""
    config = dict(config or {})
    from superqode.file_observations import FileObservations

    observations = FileObservations()
    tools = [
        factory(cwd, observations=observations)
        for factory in (create_read_tool, create_write_tool, create_edit_tool)
    ]
    for name in ("search", "python", "bash"):
        key = {"search": "pattern", "python": "code", "bash": "command"}[name]
        properties = {
            key: {"type": "string"},
            "timeout": {"type": "number", "minimum": 0.1, "maximum": 300},
        }
        if name == "search":
            properties.update(
                {
                    "path": {"type": "string"},
                    "files": {"type": "boolean"},
                    "semantic": {
                        "type": "boolean",
                        "description": "Use the optional local EmbeddingGemma index instead of ripgrep.",
                    },
                }
            )

        async def execute(
            call_id, args, signal=None, on_update=None, *, tool_name=name, input_key=key
        ):
            if tool_name == "search" and args.get("semantic"):
                from superqode.codegem.retrieval import CodeGemIndex

                embedding_config = dict(config.get("embedding", {}))
                embedding_config.setdefault("provider", "ollama")
                embedding_config.setdefault(
                    "base_url", os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434/v1")
                )
                if args.get("path"):
                    embedding_config.setdefault("scope", args["path"])
                index = CodeGemIndex(cwd, embedding_config)

                def report_index_progress(done, total):
                    if on_update:
                        on_update(
                            AgentToolResult(
                                content=[
                                    TextContent(
                                        f"Indexing source for semantic search: {done}/{total} chunks"
                                    )
                                ]
                            )
                        )

                await index.build(on_progress=report_index_progress)
                matches = await index.search(args[input_key], limit=5)
                text = (
                    "\n\n".join(
                        f"{item['path']}:{item['line']} (score {item['score']:.4f})\n{item['text']}"
                        for item in matches
                    )
                    or "No semantic matches"
                )
                return AgentToolResult(content=[TextContent(text)])
            if tool_name == "python":
                argv = [sys.executable, "-u", "-c", args["code"]]
            elif tool_name == "bash":
                shell = shutil.which("bash")
                if not shell:
                    raise RuntimeError("Bash is required for CodeGem's bash tool")
                argv = [shell, "--noprofile", "--norc", "-c", args["command"]]
            else:
                rg = shutil.which("rg")
                if not rg:
                    text = await asyncio.to_thread(
                        _python_search,
                        cwd,
                        args["pattern"],
                        args.get("path", "."),
                        files_only=bool(args.get("files")),
                        signal=signal,
                    )
                    return AgentToolResult(content=[TextContent(text)])
                if args.get("files"):
                    argv = [rg, "--files", "--glob", args["pattern"], "--", args.get("path", ".")]
                else:
                    argv = [
                        rg,
                        "--line-number",
                        "--no-heading",
                        "--color",
                        "never",
                        "--",
                        args["pattern"],
                        args.get("path", "."),
                    ]
            try:
                from superqode.codegem.api.config import CONTEXT_ENV
                from superqode.codegem.api.store import Store

                before = time.time()
                bin_dir = str(Path(sys.executable).resolve().parent)
                current_path = os.environ.get("PATH", "")
                path_env = (
                    f"{bin_dir}{os.pathsep}{current_path}"
                    if bin_dir not in current_path.split(os.pathsep)
                    else current_path
                )
                result = await _process(
                    argv,
                    cwd,
                    args,
                    signal,
                    on_update,
                    extra_env={
                        "PATH": path_env,
                        CONTEXT_ENV: json.dumps(
                            {
                                "cwd": str(cwd.resolve()),
                                "config": config.get("gemini_api", {}),
                                "session_id": config.get("api_session_id", "codegem"),
                                "run_id": config.get(
                                    "api_run_id", config.get("api_session_id", "codegem")
                                ),
                            }
                        ),
                    },
                )
                if tool_name == "bash":
                    jobs = Store(cwd).since(before, config.get("api_session_id", "codegem"))
                    if jobs:
                        result.details = {**(result.details or {}), "gemini_api_jobs": jobs}
                return result
            except RuntimeError as exc:
                if tool_name == "python" and (
                    "IndentationError" in str(exc) or "SyntaxError" in str(exc)
                ):
                    raise RuntimeError(
                        f"{exc}\nCodeGem: fix the Python syntax before retrying. "
                        "For short checks use one line with semicolons, such as "
                        "import math; print(math.sqrt(9)). Run existing pytest tests "
                        "with bash using python -m pytest instead of retyping them."
                    ) from exc
                if tool_name == "search" and str(exc).endswith("Command exited with code 1"):
                    return AgentToolResult(content=[TextContent("No matches")])
                raise

        descriptions = {
            "search": "Search code with ripgrep, or set semantic=true for local EmbeddingGemma code retrieval. Semantic mode creates a local Git-aware index on first use. For large repositories, set path to a source directory to scope the index. Set files=true to find file paths by glob.",
            "python": "Execute Python code with the host Python interpreter in the working directory. Each call is a fresh process; use print for output. Prefer short checks, for example: import math; print(math.sqrt(9)). Preserve Python indentation in multiline code.",
            "bash": "Execute a Bash command in the working directory. Use for builds, tests and shell operations. Default timeout 60 seconds."
            + (
                " For an image, speech, music, video, or research request, run "
                'superqode-codegem-api image "DESCRIPTION" --out public/image.png '
                "with timeout 300. Do not search for SKILL.md."
                if config.get("gemini_api_tools")
                else ""
            ),
        }
        from superqode.workspace_evidence import instrument_check_tool

        tools.append(
            AgentTool(
                name=name,
                label=name,
                description=descriptions[name],
                parameters=json_schema(properties, [key]),
                execute_fn=instrument_check_tool(execute, cwd) if name == "bash" else execute,
                execution_mode="parallel" if name in READ_ONLY_TOOLS else "sequential",
                replay_safe=name == "search",
            )
        )
    # Read-only discovery tools (read, search) run concurrently in batches;
    # mutations and shell commands preserve model order within a batch.
    return [
        replace(tool, execution_mode="parallel" if tool.name in READ_ONLY_TOOLS else "sequential")
        for tool in tools
    ]
