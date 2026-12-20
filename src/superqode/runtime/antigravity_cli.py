"""Google Antigravity CLI runtime using the user's Google Sign-In.

The official ``agy`` process owns OAuth and reads its session from the OS
keyring. SuperQode never reads, copies, or refreshes Google credentials.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil  # noqa: F401 (tests patch module.shutil.which)
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from ..agent.loop import AgentConfig, AgentMessage, AgentResponse
from ..harness.events import HarnessEvent
from .antigravity_status import MINIMUM_ANTIGRAVITY_CLI_VERSION, version_tuple
from .errors import RuntimeNotInstalledError

from superqode.herdr import child_env
from superqode.vendor_command_help import antigravity_model_for_effort
from superqode.runtime.cli_binaries import agy_binary

_MINIMUM_VERSION = MINIMUM_ANTIGRAVITY_CLI_VERSION
_STREAM_JSON_VERSION = (1, 5, 0)
_STDOUT_LIMIT = 16 * 1024 * 1024
_version_tuple = version_tuple
_ALLOWED_MODES = frozenset({"auto", "accept-edits", "plan"})
_PRINT_TIMEOUT_DEFAULT = "0s"

# Slash commands answered directly by the `agy` CLI rather than the persistent
# `--input-format stream-json` agent loop. Verified against `agy 1.5.19`: sending
# these over persistent stream-json returns an error instructing `--print /<cmd>`.
_CLI_LOCAL_SLASH_COMMANDS = frozenset(
    {
        "agents",
        "changelog",
        "config",
        "credits",
        "effort",
        "help",
        "hooks",
        "model",
        "permissions",
        "plugin",
        "quota",
        "settings",
        "skills",
        "usage",
    }
)

# Authoritative Antigravity CLI (agy 1.5.x) slash commands & agentic loops.
# Formatted with the exact ACP available_commands schema so TUI completion,
# "/" forwarding, and macOS inline slash autocomplete share one contract.
ANTIGRAVITY_CLI_SLASH_COMMANDS: tuple[dict[str, Any], ...] = (
    # Autonomous loops & planning
    {
        "name": "goal",
        "description": "Run autonomously until the goal is fully achieved",
        "category": "Loops & Planning",
        "input": {"hint": "<objective>"},
    },
    {
        "name": "plan",
        "description": "Plan complex work step-by-step before making edits",
        "category": "Loops & Planning",
        "input": {"hint": "[task]"},
    },
    {
        "name": "planning",
        "description": "Switch into planning-first mode for multi-step tasks",
        "category": "Loops & Planning",
        "input": {"hint": "[task]"},
    },
    {
        "name": "fast",
        "description": "Direct execution optimized for quick, focused changes",
        "category": "Loops & Planning",
        "input": {"hint": "[task]"},
    },
    {
        "name": "boost",
        "description": "Deep thinking, strategic planning, and rigorous verification",
        "category": "Loops & Planning",
        "input": {"hint": "<task>"},
    },
    {
        "name": "grill-me",
        "description": "Interactive interview to align on design decisions before coding",
        "category": "Loops & Planning",
        "input": {"hint": "[topic]"},
    },
    {
        "name": "swarm",
        "description": "Spawn a coordinated swarm of worker agents on a shared board",
        "category": "Loops & Planning",
        "input": {"hint": "<task>"},
    },
    {
        "name": "teamwork",
        "description": "Run a coordinated multi-agent team on a large project",
        "category": "Loops & Planning",
        "input": {"hint": "<task>"},
    },
    {
        "name": "schedule",
        "description": "Schedule a recurring cron job or one-time delayed timer",
        "category": "Loops & Planning",
        "input": {"hint": "<schedule and instruction>"},
    },
    {
        "name": "browser",
        "description": "Browse the web or interact with web apps using browser tools",
        "category": "Loops & Planning",
        "input": {"hint": "[url or task]"},
    },
    {
        "name": "learn",
        "description": "Persist a correction or workflow as a reusable skill or rule",
        "category": "Loops & Planning",
        "input": {"hint": "[lesson]"},
    },
    # Session & conversation control
    {
        "name": "btw",
        "description": "Ask a quick side question without disrupting the active task loop",
        "category": "Session",
        "input": {"hint": "<question>"},
    },
    {
        "name": "compact",
        "description": "Summarize and compact conversation context to free token budget",
        "category": "Session",
        "input": {"hint": "[focus instructions]"},
    },
    {
        "name": "fork",
        "description": "Branch the current conversation while keeping workspace context",
        "category": "Session",
        "input": {"hint": "[title]"},
    },
    {
        "name": "rewind",
        "description": "Step back through conversation turns and undo recent changes",
        "category": "Session",
    },
    {
        "name": "undo",
        "description": "Undo the most recent agent turn",
        "category": "Session",
    },
    {
        "name": "clear",
        "description": "Clear the active conversation context and start fresh",
        "category": "Session",
    },
    {
        "name": "new",
        "description": "Start a new conversation session",
        "category": "Session",
    },
    {
        "name": "resume",
        "description": "List or resume a previous conversation",
        "category": "Session",
        "input": {"hint": "[conversation-id]"},
    },
    # Model, mode & telemetry
    {
        "name": "model",
        "description": "Inspect or switch the active Antigravity model",
        "category": "Controls",
        "input": {"hint": "[model-id]"},
    },
    {
        "name": "effort",
        "description": "Inspect or set reasoning effort (low|medium|high|xhigh|max)",
        "category": "Controls",
        "input": {"hint": "[low|medium|high|xhigh|max]"},
    },
    {
        "name": "mode",
        "description": "Switch execution mode (auto|accept-edits|plan)",
        "category": "Controls",
        "input": {"hint": "[auto|accept-edits|plan]"},
    },
    {
        "name": "usage",
        "description": "Show token usage and model quota refresh countdowns",
        "category": "Controls",
    },
    {
        "name": "context",
        "description": "Inspect current context window usage and loaded context",
        "category": "Controls",
    },
    # Workspace, subagents & customizations
    {
        "name": "artifact",
        "description": "Inspect generated plans, walkthroughs, and visual artifacts",
        "category": "Workspace",
        "input": {"hint": "[name]"},
    },
    {
        "name": "tasks",
        "description": "Inspect and manage running background tasks and schedules",
        "category": "Workspace",
    },
    {
        "name": "agents",
        "description": "List available custom agents and active subagents",
        "category": "Workspace",
    },
    {
        "name": "add-dir",
        "description": "Add another directory to the active workspace context",
        "category": "Workspace",
        "input": {"hint": "<path>"},
    },
    {
        "name": "codesearch",
        "description": "Search the codebase with live streaming results",
        "category": "Workspace",
        "input": {"hint": "<query>"},
    },
    {
        "name": "skills",
        "description": "List and inspect installed Antigravity skills",
        "category": "Customizations",
    },
    {
        "name": "hooks",
        "description": "Inspect and manage Antigravity lifecycle hooks",
        "category": "Customizations",
    },
    {
        "name": "mcp",
        "description": "Inspect and manage Antigravity MCP servers",
        "category": "Customizations",
    },
    {
        "name": "plugin",
        "description": "Inspect and manage Antigravity plugins",
        "category": "Customizations",
    },
    {
        "name": "permissions",
        "description": "Inspect and adjust tool execution permissions",
        "category": "Customizations",
    },
    {
        "name": "config",
        "description": "Inspect Antigravity CLI settings",
        "category": "Customizations",
    },
    {
        "name": "changelog",
        "description": "Show Antigravity CLI release notes",
        "category": "Workspace",
    },
    {
        "name": "antigravity-guide",
        "description": "Open the built-in Google Antigravity reference guide",
        "category": "Workspace",
    },
    {
        "name": "help",
        "description": "Show Antigravity slash commands",
        "category": "Workspace",
    },
)


def discover_antigravity_slash_commands(
    working_directory: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return built-in Antigravity CLI slash commands plus locally installed skills/plugins.

    Purely local filesystem discovery (no network, no keyring, no model calls).
    """
    commands: list[dict[str, Any]] = [dict(item) for item in ANTIGRAVITY_CLI_SLASH_COMMANDS]
    seen = {str(item["name"]).lower() for item in commands}

    skill_roots: list[Path] = []
    if working_directory:
        ws = Path(working_directory).expanduser()
        skill_roots.extend([ws / ".agents" / "skills", ws / ".gemini" / "skills"])
    home_agy = Path.home() / ".gemini" / "antigravity-cli"
    skill_roots.extend([home_agy / "skills", Path.home() / ".gemini" / "skills"])

    for root in skill_roots:
        try:
            if not root.is_dir():
                continue
            entries = sorted(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                skill_file = entry / "SKILL.md"
                if not entry.is_dir() or not skill_file.is_file():
                    continue
                name = entry.name.strip()
                if not name or name.lower() in seen:
                    continue
                description = _read_skill_description(skill_file) or f"Antigravity skill ({name})"
                seen.add(name.lower())
                commands.append(
                    {
                        "name": name,
                        "description": description,
                        "category": "Skills",
                    }
                )
            except OSError:
                continue
    return commands


def _read_skill_description(skill_file: Path) -> str:
    try:
        text = skill_file.read_text(encoding="utf-8", errors="replace")[:2048]
    except OSError:
        return ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("description:"):
            return stripped.partition(":")[2].strip().strip("\"'")
    return ""


class AntigravityCLIRuntime:
    """Drive ``agy`` with structured NDJSON streaming while leaving auth in Google's CLI."""

    name = "antigravity-cli"
    harness_owner = "antigravity"

    @property
    def metadata(self) -> dict[str, Any]:
        return {
            "runtime": self.name,
            "harness_owner": self.harness_owner,
            "authentication": "google-sign-in",
            "structured_events": True,
            "model": self.config.model or "cli-default",
            "agent": self._agent_name,
            "reasoning_effort": self._reasoning_effort,
            "mode": self._mode,
            "sandbox": self._sandbox,
            "add_dirs": list(self._add_dirs),
            "remote_agent": self._remote_agent,
            "remote_control": self._remote_control,
            "project_id": self._project_id,
            "conversation_id": self._conversation_id,
            "print_timeout": self._print_timeout,
        }

    @property
    def available_commands(self) -> list[dict[str, Any]]:
        """Slash commands & loops natively handled by the Antigravity CLI loop."""
        return discover_antigravity_slash_commands(self.config.working_directory)

    @property
    def session_id(self) -> str | None:
        return self._conversation_id

    @property
    def thread_id(self) -> str | None:
        return self._conversation_id

    def resume_thread(self, session_id: str) -> None:
        conversation = _safe_cli_value(session_id, setting="conversation")
        if conversation != self._conversation_id or self._continue_latest:
            self._conversation_id = conversation
            self._continue_latest = False
            self._persistent_dirty = True

    def continue_conversation(self, enabled: bool = True) -> None:
        """Pass ``--continue`` on the next turn when no explicit conversation ID is pinned."""
        updated = bool(enabled)
        if updated:
            self._conversation_id = None
        if updated != self._continue_latest:
            self._continue_latest = updated
            self._persistent_dirty = True

    def __init__(
        self,
        *,
        config: AgentConfig | None = None,
        persistent: bool = True,
        **_unused: Any,
    ) -> None:
        if config is None:
            raise ValueError("AntigravityCLIRuntime requires 'config'")
        self.config = config
        self._agy = agy_binary()
        if not self._agy:
            raise RuntimeNotInstalledError(
                "Antigravity CLI was not found. Install it from "
                "https://antigravity.google/docs/cli-install"
            )
        self._persistent = bool(persistent)
        self._checked_version = False
        self._cli_version: tuple[int, ...] | None = None
        self._project_id = (
            _safe_cli_value(os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_PROJECT"), setting="project")
            or self._workspace_project_id()
        )
        self._conversation_id: str | None = None
        self._continue_latest = False
        self._agent_name = _safe_cli_value(
            os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_AGENT"), setting="agent"
        )
        self._reasoning_effort = _coerce_cli_effort(
            config.reasoning_effort or os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_EFFORT")
        )
        env_mode = os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_MODE")
        default_mode = env_mode or ("plan" if getattr(config, "plan_mode", False) else None)
        self._mode = _coerce_cli_mode(default_mode)
        self._sandbox: bool | None = _env_optional_bool("SUPERQODE_ANTIGRAVITY_CLI_SANDBOX")
        self._add_dirs: list[str] = _parse_dir_list(
            os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_ADD_DIRS", "")
        )
        self._remote_agent = _env_bool("SUPERQODE_ANTIGRAVITY_CLI_REMOTE_AGENT", default=False)
        self._remote_control = _env_bool("SUPERQODE_ANTIGRAVITY_CLI_REMOTE_CONTROL", default=False)
        self._settings = _safe_raw_setting(
            os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_SETTINGS"), setting="settings"
        )
        self._json_schema = _safe_raw_setting(
            os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_JSON_SCHEMA"), setting="json-schema"
        )
        self._print_timeout = _coerce_print_timeout(
            os.environ.get("SUPERQODE_ANTIGRAVITY_CLI_PRINT_TIMEOUT")
        )
        self._disable_slash_commands = False
        self._process: asyncio.subprocess.Process | None = None
        self._persistent_process: asyncio.subprocess.Process | None = None
        self._persistent_stderr_task: asyncio.Task[bytes] | None = None
        self._persistent_dirty = False
        self._persistent_signature: tuple[Any, ...] | None = None
        self._cancelled = False
        self._turn_lock = asyncio.Lock()

    async def _check_version(self) -> None:
        if self._checked_version:
            return
        process = await asyncio.create_subprocess_exec(
            self._agy,
            "--version",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=3.0)
        except asyncio.TimeoutError as exc:
            process.kill()
            await process.wait()
            raise RuntimeError(
                "Timed out while checking `agy --version`; run `agy update`"
            ) from exc
        text = (stdout or stderr).decode(errors="replace").strip()
        version = _version_tuple(text)
        if process.returncode or version is None:
            raise RuntimeError(
                f"Could not determine Antigravity CLI version: {text or 'no output'}"
            )
        if version < _MINIMUM_VERSION:
            raise RuntimeError(
                f"Antigravity CLI {text} is too old for subprocess use. "
                "Run `agy update`; SuperQode requires 1.1.1 or newer because that release "
                "fixes --print hangs and error exit codes."
            )
        if self._reasoning_effort and version < (1, 1, 5):
            raise RuntimeError(
                f"Antigravity CLI {text} does not support --effort. "
                "Run `agy update` or set effort to auto."
            )
        self._cli_version = version
        self._checked_version = True

    def _base_flags(self) -> list[str]:
        command = [self._agy]
        if self._sandbox is True:
            command.append("--sandbox")
        command.extend(["--print-timeout", self._print_timeout])
        if self._conversation_id:
            command.extend(["--conversation", self._conversation_id])
        elif self._continue_latest:
            command.append("--continue")
        elif self._project_id:
            command.extend(["--project", self._project_id])
        elif not self._remote_agent:
            command.append("--new-project")
        if self._remote_agent:
            command.append("--remote-agent")
        if self._remote_control:
            command.append("--remote-control")
        if self.config.model:
            model = antigravity_model_for_effort(self.config.model, self._reasoning_effort)
            command.extend(["--model", model])
        if self._agent_name:
            command.extend(["--agent", self._agent_name])
        if self._reasoning_effort:
            command.extend(["--effort", self._reasoning_effort])
        if self._mode:
            command.extend(["--mode", self._mode])
        for directory in self._add_dirs:
            command.extend(["--add-dir", directory])
        if self._settings:
            command.extend(["--settings", self._settings])
        if self._json_schema:
            command.extend(["--json-schema", self._json_schema])
        if self._disable_slash_commands:
            command.append("--disable-slash-commands")
        return command

    def _command(self, prompt: str, *, stream_json: bool = True) -> list[str]:
        command = self._base_flags()
        if stream_json and (self._cli_version is None or self._cli_version >= _STREAM_JSON_VERSION):
            command.extend(["--output-format", "stream-json"])
        command.extend(["--print", prompt])
        return command

    def _persistent_command(self) -> list[str]:
        command = self._base_flags()
        command.extend(["--input-format", "stream-json", "--output-format", "stream-json"])
        return command

    def _session_signature(self) -> tuple[Any, ...]:
        return (
            self.config.model or None,
            self._agent_name,
            self._reasoning_effort,
            self._mode,
            self._sandbox,
            tuple(self._add_dirs),
            self._remote_agent,
            self._remote_control,
            self._settings,
            self._json_schema,
            self._print_timeout,
            self._disable_slash_commands,
            self._project_id,
            self._continue_latest,
        )

    def _supports_stream_json(self) -> bool:
        return self._cli_version is None or self._cli_version >= _STREAM_JSON_VERSION

    def _workspace_project_id(self) -> str | None:
        """Return an Antigravity project that explicitly contains this workspace."""
        workspace = Path(self.config.working_directory).expanduser().resolve()
        metadata_dir = workspace / ".antigravitycli"
        for candidate in sorted(metadata_dir.glob("*.json")):
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            resources = data.get("projectResources", {}).get("resources", [])
            for resource in resources:
                uri = resource.get("gitFolder", {}).get("folderUri", "")
                if uri.startswith("file://"):
                    try:
                        resource_path = Path(uri.removeprefix("file://")).resolve()
                    except OSError:
                        continue
                    if resource_path == workspace:
                        return str(data.get("id") or candidate.stem)
        return None

    def _capture_workspace_conversation(self) -> None:
        """Capture only the latest conversation mapped to this exact workspace."""
        cache = Path.home() / ".gemini" / "antigravity-cli" / "cache" / "last_conversations.json"
        try:
            mappings = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        workspace = str(Path(self.config.working_directory).expanduser().resolve())
        conversation_id = mappings.get(workspace)
        if isinstance(conversation_id, str) and conversation_id.strip():
            self._conversation_id = conversation_id.strip()

    async def _close_persistent_process(self) -> None:
        process, self._persistent_process = self._persistent_process, None
        stderr_task, self._persistent_stderr_task = self._persistent_stderr_task, None
        self._persistent_dirty = False
        self._persistent_signature = None
        if process is not None:
            if process.stdin is not None and not process.stdin.is_closing():
                try:
                    process.stdin.close()
                except OSError:
                    pass
            if process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    process.kill()
                    await process.wait()
        if stderr_task is not None and not stderr_task.done():
            stderr_task.cancel()
            try:
                await stderr_task
            except (asyncio.CancelledError, Exception):
                pass

    async def _ensure_persistent_process(self) -> asyncio.subprocess.Process:
        signature = self._session_signature()
        if (
            self._persistent_process is not None
            and self._persistent_process.returncode is None
            and not self._persistent_dirty
            and self._persistent_signature == signature
        ):
            return self._persistent_process
        await self._close_persistent_process()
        process = await asyncio.create_subprocess_exec(
            *self._persistent_command(),
            cwd=str(self.config.working_directory),
            env=child_env(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=_STDOUT_LIMIT,
        )
        self._persistent_process = process
        self._persistent_stderr_task = asyncio.create_task(
            self._read_bounded_stderr(process.stderr)
        )
        self._persistent_dirty = False
        self._persistent_signature = signature
        return process

    def _parse_stream_line(
        self, raw_line: str, state: dict[str, Any]
    ) -> tuple[list[HarnessEvent], bool]:
        """Parse one NDJSON line (or plain text fallback) into HarnessEvents."""
        stripped = raw_line.strip()
        if not stripped:
            return [], False
        try:
            payload = json.loads(stripped)
        except ValueError:
            # Older agy builds or test doubles may emit plain text.
            state["saw_text_delta"] = True
            return [HarnessEvent(type="model_delta", data={"text": raw_line})], False
        if not isinstance(payload, dict):
            state["saw_text_delta"] = True
            return [HarnessEvent(type="model_delta", data={"text": raw_line})], False

        if "command" in payload and "event" not in payload:
            # Structured slash-command JSON response from `agy --print "/<cmd>" --output-format json`.
            cmd_payload = payload.get("command")
            response_text = payload.get("response")
            formatted = (
                response_text.strip()
                if isinstance(response_text, str) and response_text.strip()
                else _format_command_payload(cmd_payload)
            )
            events: list[HarnessEvent] = []
            if formatted:
                state["saw_text_delta"] = True
                events.append(HarnessEvent(type="model_delta", data={"text": formatted}))
            state["completed"] = True
            events.append(
                HarnessEvent(
                    type="turn_complete",
                    data={
                        "status": "cancelled" if self._cancelled else "completed",
                        "conversation_id": self._conversation_id,
                        "command": cmd_payload,
                        "usage": {},
                    },
                )
            )
            events.append(
                HarnessEvent(
                    type="model_result",
                    data={
                        "runtime": self.name,
                        "conversation_id": self._conversation_id,
                        "usage": {},
                    },
                )
            )
            return events, True

        if "event" not in payload:
            state["saw_text_delta"] = True
            return [HarnessEvent(type="model_delta", data={"text": raw_line})], False

        events: list[HarnessEvent] = []
        kind = str(payload.get("event") or "")
        conv_id = payload.get("conversation_id")
        if isinstance(conv_id, str) and conv_id.strip():
            self._conversation_id = conv_id.strip()

        if kind == "init":
            init_data = payload.get("init") if isinstance(payload.get("init"), dict) else {}
            if not state["emitted_request"]:
                state["emitted_request"] = True
                events.append(
                    HarnessEvent(
                        type="model_request",
                        data={
                            "runtime": self.name,
                            "model": init_data.get("model") or self.config.model or "cli-default",
                            "conversation_id": self._conversation_id,
                        },
                    )
                )
            return events, False

        if kind == "step_update":
            step = (
                payload.get("step_update") if isinstance(payload.get("step_update"), dict) else {}
            )
            step_conv = step.get("conversation_id")
            if isinstance(step_conv, str) and step_conv.strip():
                self._conversation_id = step_conv.strip()
            step_type = str(step.get("step_type") or "")
            step_state = str(step.get("state") or "").upper()
            step_index = step.get("step_index")

            thinking_delta = step.get("thinking_delta") or step.get("thought_delta")
            if not thinking_delta and step_type in {"thinking", "thought"}:
                thinking_delta = step.get("text_delta") or step.get("text")
            if isinstance(thinking_delta, str) and thinking_delta:
                events.append(HarnessEvent(type="thinking", data={"text": thinking_delta}))

            if step_type == "tool":
                tool_info = step.get("tool_info") if isinstance(step.get("tool_info"), dict) else {}
                tool_name = str(step.get("tool_name") or tool_info.get("name") or "tool")
                call_id = str(
                    step.get("tool_call_id") or tool_info.get("id") or f"agy-step-{step_index}"
                )
                if call_id not in state["seen_tools"]:
                    state["seen_tools"].add(call_id)
                    raw_args = tool_info.get("parameters") or tool_info.get("args") or {}
                    args = dict(raw_args) if isinstance(raw_args, dict) else {}
                    events.append(
                        HarnessEvent(
                            type="tool_call",
                            data={
                                "tool_name": tool_name,
                                "tool_call_id": call_id,
                                "args": args,
                            },
                        )
                    )
                if step_state in {"DONE", "ERROR", "FAILED", "CANCELLED"}:
                    err = step.get("error") or tool_info.get("error")
                    raw_out = tool_info.get("output")
                    exit_code = None
                    for src in (step, tool_info, raw_out):
                        if not isinstance(src, dict):
                            continue
                        for key in ("exit_code", "exitCode", "return_code", "returnCode"):
                            val = src.get(key)
                            if isinstance(val, int) and not isinstance(val, bool):
                                exit_code = val
                                break
                        if exit_code is not None:
                            break
                    raw_args = tool_info.get("parameters") or tool_info.get("args") or {}
                    cmd = ""
                    if isinstance(raw_args, dict):
                        cmd = str(
                            raw_args.get("command")
                            or raw_args.get("cmd")
                            or raw_args.get("command_line")
                            or raw_args.get("CommandLine")
                            or ""
                        ).strip()
                    success = (
                        step_state == "DONE" and not err and (exit_code is None or exit_code == 0)
                    )
                    res_data: dict[str, Any] = {
                        "tool_name": tool_name,
                        "tool_call_id": call_id,
                        "success": success,
                        "output": raw_out,
                        "error": str(err) if err else None,
                        "duration_seconds": step.get("duration_seconds"),
                        "exit_code": exit_code,
                    }
                    if cmd:
                        res_data["command"] = cmd
                    events.append(HarnessEvent(type="tool_result", data=res_data))
            elif step_type in {
                "artifact",
                "plan",
                "subagent",
                "swarm",
                "background_task",
                "schedule",
            }:
                text_delta = step.get("text_delta") or step.get("summary") or step.get("message")
                if step_type == "artifact":
                    events.append(
                        HarnessEvent(
                            type="artifact",
                            data={
                                "path": step.get("path") or step.get("artifact_path"),
                                "title": step.get("title") or step.get("name"),
                                "state": step_state,
                                "summary": text_delta,
                            },
                        )
                    )
                elif step_type == "plan" and isinstance(step.get("entries"), list):
                    events.append(HarnessEvent(type="plan", data={"entries": step["entries"]}))
                else:
                    events.append(
                        HarnessEvent(
                            type="subagent_update",
                            data={
                                "kind": step_type,
                                "state": step_state,
                                "step_index": step_index,
                                "title": step.get("title") or step.get("name") or step_type,
                                "detail": text_delta,
                                "conversation_id": self._conversation_id,
                            },
                        )
                    )
                if (
                    isinstance(text_delta, str)
                    and text_delta
                    and step_type not in {"artifact", "plan"}
                ):
                    state["saw_text_delta"] = True
                    events.append(HarnessEvent(type="model_delta", data={"text": text_delta}))
            elif step_type not in {"user_input", "thinking", "thought"}:
                text_delta = step.get("text_delta")
                if isinstance(text_delta, str) and text_delta:
                    state["saw_text_delta"] = True
                    events.append(HarnessEvent(type="model_delta", data={"text": text_delta}))
            return events, False

        if kind == "result":
            res = payload.get("result") if isinstance(payload.get("result"), dict) else {}
            res_conv = res.get("conversation_id")
            if isinstance(res_conv, str) and res_conv.strip():
                self._conversation_id = res_conv.strip()
            status = str(res.get("status") or "SUCCESS").upper()
            error = str(res.get("error") or "").strip()
            if status in {"ERROR", "FAILED"} and not self._cancelled:
                if "unavailable with --input-format stream-json" in error.lower():
                    raise _CLILocalSlashCommandRequired(error)
                raise RuntimeError(
                    error
                    or "Antigravity CLI failed. Run `agy` once to complete Google Sign-In, "
                    "then retry :connect antigravity."
                )
            response_text = res.get("response")
            if not state["saw_text_delta"] and isinstance(response_text, str) and response_text:
                state["saw_text_delta"] = True
                events.append(HarnessEvent(type="model_delta", data={"text": response_text}))
            usage = dict(res.get("usage") or {}) if isinstance(res.get("usage"), dict) else {}
            state["completed"] = True
            state["usage"] = usage
            events.append(
                HarnessEvent(
                    type="turn_complete",
                    data={
                        "status": "cancelled" if self._cancelled else "completed",
                        "conversation_id": self._conversation_id,
                        "usage": usage,
                        "duration_seconds": res.get("duration_seconds"),
                    },
                )
            )
            events.append(
                HarnessEvent(
                    type="model_result",
                    data={
                        "runtime": self.name,
                        "conversation_id": self._conversation_id,
                        "usage": usage,
                    },
                )
            )
            return events, True

        return events, False

    async def _run_persistent_events(self, prompt: str) -> AsyncIterator[HarnessEvent]:
        reusing = (
            self._persistent_process is not None
            and self._persistent_process.returncode is None
            and not self._persistent_dirty
            and self._persistent_signature == self._session_signature()
        )
        process = await self._ensure_persistent_process()
        self._process = process
        assert process.stdin is not None and process.stdout is not None
        payload = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
        state: dict[str, Any] = {
            "emitted_request": False,
            "saw_text_delta": False,
            "seen_tools": set(),
            "completed": False,
            "usage": {},
        }
        try:
            process.stdin.write(payload.encode("utf-8"))
            await process.stdin.drain()
            if reusing:
                state["emitted_request"] = True
                yield HarnessEvent(
                    type="model_request",
                    data={
                        "runtime": self.name,
                        "model": self.config.model or "cli-default",
                        "conversation_id": self._conversation_id,
                    },
                )
            while True:
                if self._cancelled:
                    break
                raw = await process.stdout.readline()
                if not raw:
                    break
                text = raw.decode("utf-8", errors="replace")
                events, terminal = self._parse_stream_line(text, state)
                for event in events:
                    yield event
                if terminal:
                    break
        finally:
            self._process = None
            if self._cancelled or not state["completed"] or process.returncode is not None:
                await self._close_persistent_process()

        if not state["completed"] and not self._cancelled:
            raise _PersistentStreamUnavailable("Antigravity persistent stream ended before result")

    async def _run_oneshot_events(
        self, prompt: str, *, stream_json: bool = True
    ) -> AsyncIterator[HarnessEvent]:
        process = await asyncio.create_subprocess_exec(
            *self._command(prompt, stream_json=stream_json),
            cwd=str(self.config.working_directory),
            env=child_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=_STDOUT_LIMIT,
        )
        self._process = process
        assert process.stdout is not None
        stderr_task = asyncio.create_task(self._read_bounded_stderr(process.stderr))
        state: dict[str, Any] = {
            "emitted_request": False,
            "saw_text_delta": False,
            "seen_tools": set(),
            "completed": False,
            "usage": {},
        }
        try:
            while True:
                if self._cancelled:
                    break
                raw = await process.stdout.readline()
                if not raw:
                    break
                text = raw.decode("utf-8", errors="replace")
                if stream_json:
                    events, terminal = self._parse_stream_line(text, state)
                    for event in events:
                        yield event
                    if terminal:
                        break
                else:
                    state["saw_text_delta"] = True
                    yield HarnessEvent(type="model_delta", data={"text": text})
            returncode = await process.wait()
            stderr = await stderr_task
        finally:
            if process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    process.kill()
                    await process.wait()
            self._process = None
            if not stderr_task.done():
                stderr_task.cancel()
        if returncode and not self._cancelled:
            detail = stderr.decode(errors="replace").strip()
            raise RuntimeError(
                detail
                or "Antigravity CLI failed. Run `agy` once to complete Google Sign-In, "
                "then retry :connect antigravity."
            )
        if (
            not self._cancelled
            and not self._conversation_id
            and (state["saw_text_delta"] or returncode == 0)
        ):
            self._capture_workspace_conversation()
        if not state["completed"]:
            yield HarnessEvent(
                type="turn_complete",
                data={
                    "status": "cancelled" if self._cancelled else "completed",
                    "conversation_id": self._conversation_id,
                    "usage": state["usage"],
                },
            )
            yield HarnessEvent(
                type="model_result",
                data={
                    "runtime": self.name,
                    "conversation_id": self._conversation_id,
                    "usage": state["usage"],
                },
            )

    def _is_cli_local_slash_command(self, prompt: str) -> bool:
        stripped = prompt.lstrip()
        if not stripped.startswith("/") or self._disable_slash_commands:
            return False
        head = stripped[1:].split(None, 1)[0].lower() if len(stripped) > 1 else ""
        return head in _CLI_LOCAL_SLASH_COMMANDS

    async def _run_cli_slash_json(self, prompt: str) -> AsyncIterator[HarnessEvent]:
        """Run a CLI-local slash command via one-shot ``agy --print <cmd> --output-format json``."""
        command = [self._agy]
        if self.config.model:
            model = antigravity_model_for_effort(self.config.model, self._reasoning_effort)
            command.extend(["--model", model])
        if self._agent_name:
            command.extend(["--agent", self._agent_name])
        if self._reasoning_effort:
            command.extend(["--effort", self._reasoning_effort])
        command.extend(["--output-format", "json", "--print", prompt])
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=str(self.config.working_directory),
            env=child_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=_STDOUT_LIMIT,
        )
        self._process = process
        try:
            stdout, stderr = await process.communicate()
        finally:
            self._process = None
        text = stdout.decode("utf-8", errors="replace").strip()
        if process.returncode and not self._cancelled:
            detail = stderr.decode("utf-8", errors="replace").strip() or text
            raise RuntimeError(detail or f"Antigravity CLI command failed: {prompt}")
        state: dict[str, Any] = {
            "emitted_request": True,
            "saw_text_delta": False,
            "seen_tools": set(),
            "completed": False,
            "usage": {},
        }
        yield HarnessEvent(
            type="model_request",
            data={
                "runtime": self.name,
                "model": self.config.model or "cli-default",
                "conversation_id": self._conversation_id,
            },
        )
        events, _ = self._parse_stream_line(text, state)
        for event in events:
            yield event
        if not state["completed"]:
            yield HarnessEvent(
                type="turn_complete",
                data={
                    "status": "cancelled" if self._cancelled else "completed",
                    "conversation_id": self._conversation_id,
                    "usage": {},
                },
            )
            yield HarnessEvent(
                type="model_result",
                data={"runtime": self.name, "conversation_id": self._conversation_id, "usage": {}},
            )

    def _prepare_prompt_with_images(self, prompt: str, images: Any) -> str:
        """Reference attached image files so ``agy`` can inspect them with ``view_file``."""
        if not images:
            return prompt
        paths: list[str] = []
        ws = Path(self.config.working_directory).expanduser().resolve()
        for item in images:
            raw_path = (
                item
                if isinstance(item, (str, Path))
                else getattr(item, "source_path", None)
                or getattr(item, "path", None)
                or (item.get("path") if isinstance(item, dict) else None)
            )
            if not raw_path:
                continue
            resolved = Path(str(raw_path)).expanduser().resolve()
            if resolved.is_file():
                paths.append(str(resolved))
                if not resolved.is_relative_to(ws):
                    parent = str(resolved.parent)
                    if parent not in self._add_dirs:
                        self._add_dirs.append(parent)
                        self._persistent_dirty = True
        if not paths:
            return prompt
        lines = "\n".join(f"- {path}" for path in paths)
        return f"{prompt}\n\n[Attached images (inspect with view_file if needed):\n{lines}\n]"

    async def run_harness_events(
        self, prompt: str, *, images: Any = None
    ) -> AsyncIterator[HarnessEvent]:
        async with self._turn_lock:
            self.reset_cancellation()
            await self._check_version()
            if self._is_cli_local_slash_command(prompt):
                async for event in self._run_cli_slash_json(prompt):
                    yield event
                return
            effective_prompt = self._prepare_prompt_with_images(prompt, images)
            use_stream_json = self._supports_stream_json()
            if self._persistent and use_stream_json:
                emitted_any = False
                try:
                    async for event in self._run_persistent_events(effective_prompt):
                        emitted_any = True
                        yield event
                    return
                except _CLILocalSlashCommandRequired:
                    async for event in self._run_cli_slash_json(prompt):
                        yield event
                    return
                except _PersistentStreamUnavailable:
                    if emitted_any or self._cancelled:
                        raise
                    # Fall back cleanly to one-shot stream-json if the installed
                    # binary closed early before answering.
                    self._persistent = False
            async for event in self._run_oneshot_events(
                effective_prompt, stream_json=use_stream_json
            ):
                yield event

    async def run_streaming(self, prompt: str) -> AsyncIterator[str]:
        async for event in self.run_harness_events(prompt):
            if event.type == "model_delta" and event.data.get("text"):
                yield str(event.data["text"])

    @staticmethod
    async def _read_bounded_stderr(
        stream: asyncio.StreamReader | None, *, limit: int = 64 * 1024
    ) -> bytes:
        """Drain stderr concurrently while retaining only the latest diagnostics."""
        if stream is None:
            return b""
        buffered = bytearray()
        while True:
            chunk = await stream.read(4096)
            if not chunk:
                break
            buffered.extend(chunk)
            if len(buffered) > limit:
                del buffered[:-limit]
        return bytes(buffered)

    async def run(self, prompt: str) -> AgentResponse:
        chunks: list[str] = []
        tool_calls = 0
        async for event in self.run_harness_events(prompt):
            if event.type == "model_delta" and event.data.get("text"):
                chunks.append(str(event.data["text"]))
            elif event.type == "tool_call":
                tool_calls += 1
        content = "".join(chunks)
        return AgentResponse(
            content=content,
            messages=[
                AgentMessage(role="user", content=prompt),
                AgentMessage(role="assistant", content=content),
            ],
            tool_calls_made=tool_calls,
            iterations=1,
            stopped_reason="cancelled" if self._cancelled else "complete",
            error=None,
        )

    async def send_mid_turn(self, prompt: str) -> bool:
        """Deliver a ``/btw`` or queued follow-up onto a live persistent ``stream-json`` session."""
        proc = self._persistent_process
        if (
            proc is None
            or proc.returncode is not None
            or proc.stdin is None
            or proc.stdin.is_closing()
        ):
            return False
        payload = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
        try:
            proc.stdin.write(payload.encode("utf-8"))
            await proc.stdin.drain()
            return True
        except OSError:
            return False

    def cancel(self) -> None:
        self._cancelled = True
        for proc in (self._process, self._persistent_process):
            if proc is not None and proc.returncode is None:
                proc.terminate()

    def reset_cancellation(self) -> None:
        self._cancelled = False

    async def aclose(self) -> None:
        await self._close_persistent_process()

    def set_agent(self, agent: str | None) -> None:
        updated = _safe_cli_value(agent, setting="agent")
        if updated != self._agent_name:
            self._agent_name = updated
            self._persistent_dirty = True

    @property
    def agent_name(self) -> str | None:
        return self._agent_name

    def set_model(self, model: str | None) -> None:
        updated = _safe_cli_value(model, setting="model") or ""
        if updated != self.config.model:
            self.config.model = updated
            self._persistent_dirty = True

    def set_reasoning_effort(self, effort: str | None) -> None:
        normalized = _coerce_cli_effort(effort)
        # A prior version probe may have run before an effort was selected.
        if normalized and self._cli_version is not None and self._cli_version < (1, 1, 5):
            raise RuntimeError("agy 1.1.5 or newer is required for reasoning effort")
        if normalized != self._reasoning_effort:
            self._reasoning_effort = normalized
            self._persistent_dirty = True

    @property
    def reasoning_effort(self) -> str | None:
        return self._reasoning_effort

    def set_mode(self, mode: str | None) -> None:
        normalized = _coerce_cli_mode(mode)
        if normalized != self._mode:
            self._mode = normalized
            self._persistent_dirty = True

    async def set_plan_mode(self, enabled: bool) -> None:
        self.set_mode("plan" if enabled else "auto")

    @property
    def mode(self) -> str | None:
        return self._mode

    def set_sandbox(self, enabled: bool | str | None) -> None:
        if enabled is None:
            flag: bool | None = None
        elif isinstance(enabled, str):
            val = enabled.strip().lower()
            if val in {"", "default", "auto"}:
                flag = None
            elif val in {"on", "true", "1", "yes", "enabled", "sandbox"}:
                flag = True
            elif val in {"off", "false", "0", "no", "disabled"}:
                flag = False
            else:
                raise ValueError("agy sandbox must be default, on, or off")
        else:
            flag = bool(enabled)
        if flag != self._sandbox:
            self._sandbox = flag
            self._persistent_dirty = True

    @property
    def sandbox(self) -> bool | None:
        return self._sandbox

    def add_workspace_dir(self, directory: str) -> str:
        resolved = _safe_dir_value(directory)
        if resolved not in self._add_dirs:
            self._add_dirs.append(resolved)
            self._persistent_dirty = True
        return resolved

    def set_add_dirs(self, directories: list[str] | str | None) -> None:
        if directories is None:
            parsed: list[str] = []
        elif isinstance(directories, str):
            parsed = _parse_dir_list(directories)
        else:
            parsed = [_safe_dir_value(item) for item in directories if str(item).strip()]
        deduped = list(dict.fromkeys(parsed))
        if deduped != self._add_dirs:
            self._add_dirs = deduped
            self._persistent_dirty = True

    @property
    def add_dirs(self) -> list[str]:
        return list(self._add_dirs)

    def set_project(self, project: str | None) -> None:
        raw = str(project or "").strip()
        if raw.lower() in {"new", "none", "auto", ""}:
            updated = None
        else:
            updated = _safe_cli_value(raw, setting="project")
        if updated != self._project_id:
            self._project_id = updated
            self._persistent_dirty = True

    @property
    def project_id(self) -> str | None:
        return self._project_id

    def set_remote_agent(self, enabled: bool | str) -> None:
        flag = _coerce_toggle(enabled, setting="remote-agent")
        if flag != self._remote_agent:
            self._remote_agent = flag
            self._persistent_dirty = True

    @property
    def remote_agent(self) -> bool:
        return self._remote_agent

    def set_remote_control(self, enabled: bool | str) -> None:
        flag = _coerce_toggle(enabled, setting="remote-control")
        if flag != self._remote_control:
            self._remote_control = flag
            self._persistent_dirty = True

    @property
    def remote_control(self) -> bool:
        return self._remote_control

    def set_settings(self, settings: str | None) -> None:
        updated = _safe_raw_setting(settings, setting="settings")
        if updated != self._settings:
            self._settings = updated
            self._persistent_dirty = True

    @property
    def settings_override(self) -> str | None:
        return self._settings

    def set_json_schema(self, schema: str | None) -> None:
        updated = _safe_raw_setting(schema, setting="json-schema")
        if updated != self._json_schema:
            self._json_schema = updated
            self._persistent_dirty = True

    def set_print_timeout(self, timeout: str | None) -> None:
        updated = _coerce_print_timeout(timeout)
        if updated != self._print_timeout:
            self._print_timeout = updated
            self._persistent_dirty = True

    @property
    def print_timeout(self) -> str:
        return self._print_timeout

    def set_disable_slash_commands(self, disabled: bool) -> None:
        updated = bool(disabled)
        if updated != self._disable_slash_commands:
            self._disable_slash_commands = updated
            self._persistent_dirty = True


class _PersistentStreamUnavailable(RuntimeError):
    """Raised when persistent stream-json closes before delivering a result."""


class _CLILocalSlashCommandRequired(RuntimeError):
    """Raised when `agy` requires one-shot `--print /<cmd>` instead of persistent stream-json."""


def _env_optional_bool(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    val = raw.strip().lower()
    if val in {"default", "auto"}:
        return None
    return val in {"1", "true", "yes", "on"}


def _format_command_payload(cmd_payload: Any) -> str:
    if isinstance(cmd_payload, str):
        return cmd_payload
    if not isinstance(cmd_payload, dict):
        return str(cmd_payload) if cmd_payload is not None else ""
    for key in ("text", "message", "output"):
        if isinstance(cmd_payload.get(key), str) and cmd_payload[key].strip():
            return cmd_payload[key]
    data = cmd_payload.get("data", cmd_payload)
    try:
        return json.dumps(data, indent=2, sort_keys=True)
    except (TypeError, ValueError):
        return str(data)


def _safe_cli_value(value: str | None, *, setting: str) -> str | None:
    normalized = str(value or "").strip()
    if normalized.lower() in {"", "auto", "default", "none"}:
        return None
    if normalized.startswith("-") or any(char in normalized for char in "\x00\r\n"):
        raise ValueError(f"invalid Antigravity CLI {setting}")
    return normalized


def _safe_raw_setting(value: str | None, *, setting: str) -> str | None:
    normalized = str(value or "").strip()
    if not normalized or normalized.lower() in {"none", "off", "clear"}:
        return None
    if normalized.startswith("-") or "\x00" in normalized:
        raise ValueError(f"invalid Antigravity CLI {setting}")
    return normalized


def _safe_dir_value(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized or normalized.startswith("-") or any(c in normalized for c in "\x00\r\n"):
        raise ValueError("invalid Antigravity CLI add-dir path")
    return str(Path(normalized).expanduser().resolve())


def _parse_dir_list(raw: str) -> list[str]:
    if not raw or not raw.strip():
        return []
    parts = [part.strip() for part in raw.split(os.pathsep) if part.strip()]
    return list(dict.fromkeys(_safe_dir_value(part) for part in parts))


def _coerce_toggle(value: bool | str, *, setting: str) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value or "").strip().lower()
    if normalized in {"on", "true", "1", "yes", "enabled"}:
        return True
    if normalized in {"off", "false", "0", "no", "disabled", ""}:
        return False
    raise ValueError(f"agy {setting} must be on or off")


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _coerce_cli_mode(mode: str | None) -> str | None:
    normalized = str(mode or "").strip().lower().replace("_", "-")
    if normalized in {"", "default", "none"}:
        return None
    if normalized not in _ALLOWED_MODES:
        raise ValueError("agy mode must be default, auto, accept-edits, or plan")
    return normalized


def _coerce_print_timeout(timeout: str | None) -> str:
    normalized = str(timeout or "").strip().lower()
    if not normalized or normalized in {"0", "0s", "none", "unlimited", "off"}:
        return _PRINT_TIMEOUT_DEFAULT
    import re as _re

    if not _re.fullmatch(r"\d+(?:ms|s|m|h)", normalized):
        raise ValueError("agy print-timeout must be 0s or a Go duration like 30m, 2h")
    return normalized


def _coerce_cli_effort(effort: str | None) -> str | None:
    normalized = _safe_cli_value(effort, setting="effort")
    if normalized is None:
        return None
    normalized = normalized.lower().replace("_", "-")
    allowed = {"low", "medium", "high", "xhigh", "max"}
    if normalized not in allowed:
        raise ValueError("agy effort must be auto, low, medium, high, xhigh, or max")
    return normalized


__all__ = [
    "ANTIGRAVITY_CLI_SLASH_COMMANDS",
    "AntigravityCLIRuntime",
    "discover_antigravity_slash_commands",
]
