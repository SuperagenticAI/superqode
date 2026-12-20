"""Drive a vendor's own CLI on the user's subscription, without ACP.

Subscriptions must spend the plan the user already pays for. Every vendor CLI
here authenticates through its own login (``grok login``, ``copilot login``,
``cursor-agent login`` …) and exposes a non-interactive mode with structured
output, so SuperQode can render the turn in its own TUI while the vendor keeps
owning the agent loop.

Two things are deliberate:

* **Billing.** The child process starts from :func:`subscription_child_env`, so
  an API key left in the shell cannot silently move the session onto metered
  billing. The user's own environment is never modified: only the dict handed
  to this one subprocess omits those variables.
* **Permissions.** Vendor headless modes cannot prompt, so they require
  pre-authorisation. That is stated to the user on the first turn rather than
  being applied quietly.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Callable

from superqode.harness.events import HarnessEvent
from superqode.runtime.cli_binaries import grok_binary
from superqode.runtime.errors import RuntimeNotInstalledError

_DEFAULT_TURN_TIMEOUT = 900.0


def _turn_timeout() -> float:
    try:
        value = float(os.environ.get("SUPERQODE_VENDOR_CLI_TIMEOUT", "") or _DEFAULT_TURN_TIMEOUT)
    except ValueError:
        return _DEFAULT_TURN_TIMEOUT
    return value if value > 0 else _DEFAULT_TURN_TIMEOUT


# --- stream parsers -----------------------------------------------------------
#
# Each parser turns one decoded JSON object into zero or more HarnessEvents.
# They are pure so the wire formats can be tested from recorded fixtures
# without launching a vendor CLI.


def _text_event(text: str) -> list[HarnessEvent]:
    return [HarnessEvent(type="model_delta", data={"text": text})] if text else []


def parse_copilot_event(obj: dict) -> list[HarnessEvent]:
    """GitHub Copilot CLI ``--output-format json`` (JSONL)."""
    kind = str(obj.get("type") or "")
    data = obj.get("data") or {}
    if kind == "assistant.message_delta":
        return _text_event(str(data.get("deltaContent") or ""))
    if kind == "session.auto_mode_resolved":
        model = str(data.get("chosenModel") or "")
        # Copilot Free advertises no catalog, so this is the only place the
        # actually-used model is reported.
        return [HarnessEvent(type="model_request", data={"model": model})] if model else []
    if kind == "session.usage_checkpoint":
        return [HarnessEvent(type="turn_usage", data=dict(data))]
    if kind == "assistant.turn_end":
        return [HarnessEvent(type="turn_complete", data={"status": "completed"})]
    return []


_GROK_TERMINAL_TOOL_STATUSES = frozenset(
    {"completed", "complete", "failed", "error", "cancelled", "canceled"}
)
# Patterns that already look like Grok's rule DSL are passed through as-is.
_GROK_RULE_PREFIXES = (
    "Bash(",
    "Edit(",
    "Write(",
    "Read(",
    "Grep(",
    "WebFetch(",
    "MCPTool(",
)
# SuperQode tool ids we can name as a Grok prefix without inventing a glob.
_GROK_TOOL_RULES = {
    "bash": "Bash",
    "read_file": "Read",
    "read": "Read",
    "list_directory": "Read",
    "list_dir": "Read",
    "write_file": "Write",
    "write": "Write",
    "edit_file": "Edit",
    "edit": "Edit",
    "grep": "Grep",
    "fetch": "WebFetch",
    "web_fetch": "WebFetch",
}


def grok_rule_from_pattern(pattern: str) -> str | None:
    """Translate one SuperQode allow/deny pattern into a Grok ``--allow``/``--deny`` rule.

    Only exact Grok DSL (``Bash(rm*)``) and a small tool-name map are forwarded.
    An unrecognized glob is dropped rather than guessed — a bad translation
    would silently over-allow.
    """
    text = str(pattern or "").strip()
    if not text:
        return None
    if text.startswith(_GROK_RULE_PREFIXES) or text in {
        "Bash",
        "Edit",
        "Write",
        "Read",
        "Grep",
        "WebFetch",
        "MCPTool",
    }:
        return text
    mapped = _GROK_TOOL_RULES.get(text)
    return mapped


def _grok_plan_todos(entries: Any) -> list[dict[str, str]]:
    todos: list[dict[str, str]] = []
    if not isinstance(entries, list):
        return todos
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            continue
        content = str(entry.get("content") or entry.get("step") or entry.get("text") or "").strip()
        if not content:
            continue
        todos.append(
            {
                "id": str(entry.get("id") or index),
                "content": content,
                "status": str(entry.get("status") or "pending"),
                "priority": str(entry.get("priority") or "medium"),
            }
        )
    return todos


def _grok_end_data(obj: dict, *, status: str, error: str | None = None) -> dict[str, Any]:
    """Spend-safe payload for ``end`` / ``error``. Absent cost is not treated as free."""
    data: dict[str, Any] = {
        "status": status,
        "stop_reason": obj.get("stopReason") or obj.get("stop_reason"),
        "session_id": obj.get("sessionId") or obj.get("session_id"),
        "request_id": obj.get("requestId") or obj.get("request_id"),
        "usage": obj.get("usage") or {},
        "num_turns": obj.get("num_turns"),
        "model_usage": obj.get("modelUsage") or obj.get("model_usage") or {},
    }
    if error:
        data["error"] = error
    cost_partial = bool(obj.get("cost_is_partial") or obj.get("usage_is_incomplete"))
    if cost_partial:
        data["cost_is_partial"] = True
        if obj.get("usage_is_incomplete"):
            data["usage_is_incomplete"] = True
    elif "total_cost_usd" in obj:
        data["total_cost_usd"] = obj.get("total_cost_usd")
        if "total_cost_usd_ticks" in obj:
            data["total_cost_usd_ticks"] = obj.get("total_cost_usd_ticks")
    return data


def _extract_exit_code(*sources: Any) -> int | None:
    for src in sources:
        if not isinstance(src, dict):
            continue
        for key in ("exit_code", "exitCode", "return_code", "returnCode", "returncode"):
            val = src.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
    return None


def parse_grok_event(obj: dict) -> list[HarnessEvent]:
    """Grok CLI ``--output-format streaming-json`` (ACP session updates as NDJSON)."""
    kind = str(obj.get("type") or "")
    if kind == "text":
        return _text_event(str(obj.get("data") or ""))
    if kind == "thought":
        return [HarnessEvent(type="thinking", data={"text": str(obj.get("data") or "")})]
    if kind == "tool_call":
        return [
            HarnessEvent(
                type="tool_call",
                data={
                    "tool_name": str(obj.get("toolName") or obj.get("title") or "tool"),
                    "tool_call_id": obj.get("toolCallId") or obj.get("tool_call_id"),
                    "args": obj.get("rawInput") if isinstance(obj.get("rawInput"), dict) else {},
                    "kind": obj.get("kind"),
                    "title": obj.get("title"),
                    "status": obj.get("status"),
                },
            )
        ]
    if kind == "tool_call_update":
        status = str(obj.get("status") or "").strip().lower()
        if status not in _GROK_TERMINAL_TOOL_STATUSES:
            return []
        raw_output = obj.get("rawOutput")
        if raw_output is None:
            output = ""
        elif isinstance(raw_output, str):
            output = raw_output
        else:
            output = json.dumps(raw_output, ensure_ascii=False)
        exit_code = _extract_exit_code(obj, raw_output)
        failed = status in {"failed", "error", "cancelled", "canceled"} or (
            exit_code is not None and exit_code != 0
        )
        raw_input = obj.get("rawInput") if isinstance(obj.get("rawInput"), dict) else {}
        command = str(
            raw_input.get("command") or raw_input.get("cmd") or raw_input.get("command_line") or ""
        ).strip()
        data: dict[str, Any] = {
            "tool_name": str(obj.get("toolName") or ""),
            "tool_call_id": obj.get("toolCallId") or obj.get("tool_call_id"),
            "success": not failed,
            "output": output,
            "status": status,
            "exit_code": exit_code,
        }
        if command:
            data["command"] = command
        return [HarnessEvent(type="tool_result", data=data)]
    if kind == "plan":
        todos = _grok_plan_todos(obj.get("entries"))
        return [HarnessEvent(type="plan_update", data={"todos": todos})] if todos else []
    if kind == "usage":
        # Per-response ledger. PureMode has no turn_usage handler; spend is
        # flushed on ``end``. Keep the event for callers that inspect the
        # stream, without inventing a cost.
        usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
        return [HarnessEvent(type="turn_usage", data=dict(usage))] if usage else []
    if kind == "available_commands":
        # Session ads belong on runtime metadata, not a harness event.
        return []
    if kind == "error":
        message = str(obj.get("message") or obj.get("data") or "Grok reported an error")
        return [
            HarnessEvent(
                type="turn_complete",
                data=_grok_end_data(obj, status="failed", error=message),
            )
        ]
    if kind == "end":
        return [HarnessEvent(type="turn_complete", data=_grok_end_data(obj, status="completed"))]
    return []


def parse_generic_event(obj: dict) -> list[HarnessEvent]:
    """Best-effort reader for Claude-Code-style ``stream-json`` and friends.

    Vendors that were not individually verified land here. It reads the shapes
    those formats share and stays silent on anything it does not recognise, so
    an unknown field can never be rendered as if it were assistant output.
    """
    kind = str(obj.get("type") or "")

    # {"type": "assistant", "message": {"content": [{"type": "text", "text": …}]}}
    message = obj.get("message")
    if isinstance(message, dict):
        chunks = []
        content = message.get("content")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    chunks.append(str(block.get("text") or ""))
        elif isinstance(content, str):
            chunks.append(content)
        return _text_event("".join(chunks))

    if kind in {"result", "end", "turn_end", "done"}:
        return [HarnessEvent(type="turn_complete", data={"status": "completed"})]

    for key in ("delta", "text", "content"):
        value = obj.get(key)
        if isinstance(value, str) and value:
            return _text_event(value)
    return []


PARSERS: dict[str, Callable[[dict], list[HarnessEvent]]] = {
    "copilot": parse_copilot_event,
    "grok": parse_grok_event,
    "generic": parse_generic_event,
}


# --- vendor descriptors -------------------------------------------------------


@dataclass(frozen=True)
class VendorCLISpec:
    """How to drive one vendor CLI non-interactively."""

    name: str  # runtime name, e.g. "grok-cli"
    vendor: str  # subscription_env vendor key
    label: str
    binary: str
    install_hint: str
    subcommand: tuple[str, ...] = ()
    #: Flag carrying the prompt; None means the prompt is positional.
    prompt_flag: str | None = "-p"
    output_format: tuple[str, ...] = ()
    model_flag: str | None = "--model"
    session_flag: str | None = None
    #: SuperQode approval mode -> the vendor's own permission flags. Headless
    #: modes cannot prompt per tool, so the closest equivalent in the vendor's
    #: own vocabulary is used rather than inventing one. A vendor that offers
    #: no gradation maps every mode to the same flags, and says so.
    permission_flags: dict[str, tuple[str, ...]] = field(default_factory=dict)
    parser: str = "generic"
    #: True when the vendor refuses to run headlessly without pre-authorisation.
    requires_pre_authorisation: bool = False

    def flags_for_approval(self, approval_mode: str | None) -> tuple[str, ...]:
        """Vendor permission flags for a SuperQode approval mode."""
        if not self.permission_flags:
            return ()
        mode = (approval_mode or "auto").strip().lower()
        if mode in self.permission_flags:
            return self.permission_flags[mode]
        return self.permission_flags.get("auto", ())

    @property
    def has_gradated_permissions(self) -> bool:
        """True when approval mode actually changes what the vendor allows."""
        return len({tuple(v) for v in self.permission_flags.values()}) > 1


def _spec_binary(spec: VendorCLISpec) -> str | None:
    """Resolve a vendor executable, honoring SUPERQODE_GROK_BIN for Grok."""
    if spec.vendor == "grok":
        return grok_binary()
    return shutil.which(spec.binary)


VENDOR_CLI_SPECS: dict[str, VendorCLISpec] = {
    "grok": VendorCLISpec(
        name="grok-cli",
        vendor="grok",
        label="Grok",
        binary="grok",
        install_hint="install the Grok CLI, then run `grok login`",
        prompt_flag="-p",
        output_format=("--output-format", "streaming-json"),
        model_flag="--model",
        session_flag="--resume",
        permission_flags={
            "auto": ("--permission-mode", "bypassPermissions"),
            # Headless cannot prompt. ``auto`` is Grok's classifier (blocks or
            # escalates) rather than ``acceptEdits``, which silently accepts
            # every write. SuperQode still will not pop a permission card.
            "ask": ("--permission-mode", "auto"),
            # ``dontAsk`` restricts execution to pre-approved and read-only tools.
            # (``--permission-mode plan`` holds plan mode and refuses non-plan edits
            # on Grok 1.0.92; users can select it explicitly via permission_mode.)
            "deny": ("--permission-mode", "dontAsk"),
        },
        parser="grok",
    ),
    "copilot": VendorCLISpec(
        name="copilot-cli",
        vendor="copilot",
        label="GitHub Copilot",
        binary="copilot",
        install_hint="run `npm install -g @github/copilot`, then `copilot login`",
        prompt_flag="-p",
        output_format=("--output-format", "json"),
        model_flag="--model",
        session_flag="--session-id",
        # Copilot's own help states --allow-all-tools is required for
        # non-interactive mode; there is no per-tool prompt to honour.
        permission_flags={
            "auto": ("--allow-all-tools",),
            "ask": ("--allow-all-tools",),
            "deny": ("--allow-all-tools",),
        },
        parser="copilot",
        requires_pre_authorisation=True,
    ),
    "cursor": VendorCLISpec(
        name="cursor-cli",
        vendor="cursor",
        label="Cursor",
        binary="cursor-agent",
        install_hint="install Cursor Agent, then sign in with `cursor-agent login`",
        prompt_flag="-p",
        output_format=("--output-format", "stream-json"),
        model_flag="--model",
        session_flag="--resume",
        permission_flags={
            "auto": ("--force",),
            "ask": ("--force",),
            "deny": ("--force",),
        },
        parser="generic",
        requires_pre_authorisation=True,
    ),
    "droid": VendorCLISpec(
        name="droid-cli",
        vendor="droid",
        label="Factory Droid",
        binary="droid",
        install_hint="install Factory Droid, then sign in with `droid`",
        subcommand=("exec",),
        prompt_flag=None,  # positional
        output_format=("--output-format", "json"),
        model_flag="--model",
        session_flag="--session-id",
        permission_flags={
            "auto": ("--auto", "high"),
            "ask": ("--auto", "low"),
            # Omitting --auto leaves Droid in its default read-only mode.
            "deny": (),
        },
        parser="generic",
    ),
    "devin": VendorCLISpec(
        name="devin-cli-print",
        vendor="devin",
        label="Devin",
        binary="devin",
        install_hint="install the Devin CLI, then run `devin auth login`",
        prompt_flag="-p",
        model_flag="--model",
        session_flag="--resume",
        permission_flags={
            "auto": ("--permission-mode", "dangerous"),
            "ask": ("--permission-mode", "accept-edits"),
            # Devin's most conservative mode still auto-approves read-only
            # tools; there is no full-deny in non-interactive mode.
            "deny": ("--permission-mode", "auto"),
        },
        parser="generic",
    ),
    "amp": VendorCLISpec(
        name="amp-cli",
        vendor="amp",
        label="Amp",
        binary="amp",
        install_hint="install the Amp CLI, then run `amp login`",
        prompt_flag="-x",
        output_format=("--stream-json",),
        model_flag=None,
        parser="generic",
    ),
}


def spec_for(vendor: str) -> VendorCLISpec | None:
    """Descriptor for a vendor id, profile id, or runtime name."""
    from superqode.providers.subscription_env import resolve_vendor

    key = resolve_vendor(vendor) or (vendor or "").strip().lower()
    if key in VENDOR_CLI_SPECS:
        return VENDOR_CLI_SPECS[key]
    for candidate in VENDOR_CLI_SPECS.values():
        if candidate.name == key:
            return candidate
    return None


# --- runtime ------------------------------------------------------------------


class VendorCLIRuntime:
    """Run a vendor CLI headlessly on the user's subscription."""

    def __init__(
        self,
        *,
        spec: VendorCLISpec,
        config: Any = None,
        approval_mode: str = "auto",
        permission_manager: Any = None,
        **_unused: Any,
    ) -> None:
        """Build the runtime.

        Extra keyword arguments are accepted and ignored except
        ``permission_manager``. Callers that have one (PureMode, headless,
        the harness backend) should pass it so Grok ``--allow``/``--deny``
        can project SuperQode patterns. The factory does not invent one.
        """
        if _spec_binary(spec) is None:
            raise RuntimeNotInstalledError(
                f"{spec.label} CLI was not found on PATH. To use it: {spec.install_hint}."
            )
        self.spec = spec
        self.config = config
        #: SuperQode approval mode ("auto" / "ask" / "deny"), translated into
        #: the vendor's own permission vocabulary for each turn.
        self.approval_mode = approval_mode
        self.permission_manager = permission_manager or _unused.get("permission_manager")
        self.stripped_api_keys: list[str] = []
        self._session_id: str | None = None
        self._process: Any = None
        self._cancelled = False
        self._announced_permissions = False
        self._tool_names: dict[str, str] = {}
        self._session_commands: dict[str, Any] = {}
        self._reasoning_effort: str | None = None
        self._permission_mode_override: str | None = None
        self._sandbox_profile: str | None = None
        self._add_dirs: list[str] = []
        self._agent_name: str | None = None
        self._worktree: bool = False
        self._disable_web_search: bool = False
        self._no_memory: bool = False
        self._max_turns: int | None = None

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def available_commands(self) -> list[dict[str, Any]]:
        if self.spec.vendor == "grok":
            from superqode.runtime.vendor_hub import discover_grok_slash_commands

            cwd = getattr(self.config, "working_directory", None)
            return discover_grok_slash_commands(cwd)
        return []

    def resume_thread(self, session_id: str) -> None:
        cleaned = str(session_id or "").strip()
        if cleaned:
            self._session_id = cleaned

    def set_reasoning_effort(self, effort: str | None) -> None:
        cleaned = str(effort or "").strip().lower()
        if cleaned in {"", "auto", "default", "none"}:
            self._reasoning_effort = None
            return
        if cleaned not in {"low", "medium", "high", "xhigh"}:
            raise ValueError("Grok reasoning effort must be low, medium, high, or xhigh")
        self._reasoning_effort = cleaned

    def set_permission_mode(self, mode: str | None) -> None:
        cleaned = str(mode or "").strip()
        if cleaned.lower() in {"", "auto-default"}:
            self._permission_mode_override = None
            return
        if cleaned not in {
            "default",
            "acceptEdits",
            "auto",
            "dontAsk",
            "bypassPermissions",
            "plan",
        }:
            raise ValueError(
                "Grok permission mode must be default, acceptEdits, auto, dontAsk, bypassPermissions, or plan"
            )
        self._permission_mode_override = cleaned

    def set_sandbox(self, profile: str | None) -> None:
        cleaned = str(profile or "").strip()
        if cleaned.lower() in {"", "default", "none"}:
            self._sandbox_profile = None
            return
        if cleaned.startswith("-") or any(ord(c) < 32 for c in cleaned):
            raise ValueError("Invalid Grok sandbox profile")
        self._sandbox_profile = cleaned

    def set_add_dirs(self, dirs: str | list[str] | None) -> None:
        if dirs is None:
            self._add_dirs = []
            return
        raw_items = (
            [part.strip() for part in dirs.replace(",", os.pathsep).split(os.pathsep)]
            if isinstance(dirs, str)
            else [str(item).strip() for item in dirs]
        )
        cleaned: list[str] = []
        for item in raw_items:
            if not item:
                continue
            if item.startswith("-") or any(ord(c) < 32 for c in item):
                raise ValueError("Invalid extra directory path")
            if item not in cleaned:
                cleaned.append(item)
        self._add_dirs = cleaned

    def set_agent(self, agent: str | None) -> None:
        cleaned = str(agent or "").strip()
        if not cleaned or cleaned.lower() in {"default", "none"}:
            self._agent_name = None
            return
        if cleaned.startswith("-") or any(ord(c) < 32 for c in cleaned):
            raise ValueError("Invalid Grok agent name")
        self._agent_name = cleaned

    def set_worktree(self, enabled: str | bool | None) -> None:
        if isinstance(enabled, bool):
            self._worktree = enabled
        else:
            self._worktree = str(enabled or "").strip().lower() in {"on", "true", "1", "yes"}

    def set_web_search(self, enabled: str | bool | None) -> None:
        if isinstance(enabled, bool):
            self._disable_web_search = not enabled
        else:
            self._disable_web_search = str(enabled or "").strip().lower() in {
                "off",
                "false",
                "0",
                "no",
            }

    def set_memory(self, enabled: str | bool | None) -> None:
        if isinstance(enabled, bool):
            self._no_memory = not enabled
        else:
            self._no_memory = str(enabled or "").strip().lower() in {"off", "false", "0", "no"}

    def set_max_turns(self, value: str | int | None) -> None:
        cleaned = str(value or "").strip()
        if not cleaned:
            self._max_turns = None
            return
        turns = int(cleaned)
        if turns < 1 or turns > 500:
            raise ValueError("max_turns must be between 1 and 500")
        self._max_turns = turns

    @property
    def harness_owner(self) -> str:
        return self.spec.vendor

    @property
    def metadata(self) -> dict[str, Any]:
        return {
            "runtime": self.spec.name,
            "harness_owner": self.spec.vendor,
            "authentication": "vendor-subscription",
            "billing": "subscription",
            "structured_events": True,
            "model": getattr(self.config, "model", "") or "cli-default",
            "session_id": self._session_id,
            "available_commands": dict(self._session_commands) if self._session_commands else {},
        }

    def build_command(self, prompt: str) -> list[str]:
        """Argv for one non-interactive turn."""
        binary = _spec_binary(self.spec) or self.spec.binary
        argv: list[str] = [binary, *self.spec.subcommand]
        argv.extend(self.spec.output_format)

        model = str(getattr(self.config, "model", "") or "").strip()
        if model and model.lower() not in {"auto", "default"} and self.spec.model_flag:
            argv.extend([self.spec.model_flag, model])

        if self._session_id and self.spec.session_flag:
            argv.extend([self.spec.session_flag, self._session_id])

        if self.spec.vendor == "grok":
            if self._reasoning_effort:
                argv.extend(["--reasoning-effort", self._reasoning_effort])
            if self._permission_mode_override:
                argv.extend(["--permission-mode", self._permission_mode_override])
            else:
                argv.extend(self.spec.flags_for_approval(self.approval_mode))
            if self._sandbox_profile:
                argv.extend(["--sandbox", self._sandbox_profile])
            for extra_dir in self._add_dirs:
                argv.extend(["--add-dir", extra_dir])
            if self._agent_name:
                argv.extend(["--agent", self._agent_name])
            if self._worktree:
                argv.append("--worktree")
            if self._disable_web_search:
                argv.append("--disable-web-search")
            if self._no_memory:
                argv.append("--no-memory")
            if self._max_turns is not None:
                argv.extend(["--max-turns", str(self._max_turns)])
        else:
            argv.extend(self.spec.flags_for_approval(self.approval_mode))
        argv.extend(self._policy_flags())

        if self.spec.prompt_flag:
            argv.extend([self.spec.prompt_flag, prompt])
        else:
            argv.append(prompt)
        return argv

    def _permission_notice(self) -> HarnessEvent | None:
        """Explain how this turn is authorised, in the vendor's own terms.

        A headless CLI cannot prompt per tool, so the honest thing is to name
        the vendor mode actually in force rather than let the user assume their
        approval setting is being enforced call by call.
        """
        if self._announced_permissions or not self.spec.permission_flags:
            return None
        self._announced_permissions = True
        mode = (self.approval_mode or "auto").strip().lower()
        flags = " ".join(self.spec.flags_for_approval(mode)) or "the vendor default"

        if self.spec.has_gradated_permissions:
            if self.spec.vendor == "grok":
                detail = (
                    f"Grok runs non-interactively here. SuperQode's '{mode}' "
                    f"approval mode is Grok's {flags} for the whole turn. "
                    "Deny/allow rules, not per-tool prompts, are what bind. "
                    "Use :connect grok (ACP) for permission cards."
                )
            else:
                detail = (
                    f"{self.spec.label} runs non-interactively here, so SuperQode's "
                    f"'{mode}' approval mode is applied as {self.spec.label}'s own "
                    f"setting ({flags}) for the whole turn rather than prompting per "
                    "tool call."
                )
        else:
            detail = (
                f"{self.spec.label} runs non-interactively here, which its CLI "
                f"only supports with tools pre-authorised ({flags}). Tool calls "
                "in this session are not individually approved, whatever the "
                "approval mode. Use the ACP route if you want per-tool prompts."
            )
        return HarnessEvent(type="thinking", data={"text": detail})

    def _policy_flags(self) -> tuple[str, ...]:
        """Grok ``--allow``/``--deny`` rules projected from SuperQode patterns."""
        if self.spec.vendor != "grok":
            return ()
        config = getattr(self.permission_manager, "config", None)
        if config is None:
            return ()
        flags: list[str] = []
        for pattern in getattr(config, "deny_patterns", None) or []:
            rule = grok_rule_from_pattern(str(pattern))
            if rule:
                flags.extend(["--deny", rule])
        for pattern in getattr(config, "allow_patterns", None) or []:
            rule = grok_rule_from_pattern(str(pattern))
            if rule:
                flags.extend(["--allow", rule])
        return tuple(flags)

    def _annotate_event(self, event: HarnessEvent) -> HarnessEvent:
        """Fill tool names from earlier ``tool_call`` lines; keep session ads."""
        if event.type == "tool_call":
            tool_id = event.data.get("tool_call_id")
            name = str(event.data.get("tool_name") or "")
            if tool_id and name:
                self._tool_names[str(tool_id)] = name
        elif event.type == "tool_result":
            tool_id = event.data.get("tool_call_id")
            if tool_id and not event.data.get("tool_name"):
                event.data["tool_name"] = self._tool_names.get(str(tool_id), "tool")
        return event

    def _prepare_prompt_with_images(self, prompt: str, images: Any) -> str:
        if not images or self.spec.vendor != "grok":
            return prompt
        from pathlib import Path

        ws = (
            Path(str(getattr(self.config, "working_directory", os.getcwd()))).expanduser().resolve()
        )
        paths: list[str] = []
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
        if not paths:
            return prompt
        lines = "\n".join(f"- {path}" for path in paths)
        return f"{prompt}\n\n[Attached images (inspect if needed):\n{lines}\n]"

    async def run_harness_events(
        self, prompt: str, *, images: Any = None
    ) -> AsyncIterator[HarnessEvent]:
        """Stream one turn as normalized harness events."""
        from superqode.providers.subscription_env import subscription_child_env

        self._cancelled = False
        notice = self._permission_notice()
        if notice is not None:
            yield notice

        # Only the child's environment omits diverting API keys. os.environ is
        # left exactly as the user set it.
        child_env, self.stripped_api_keys = subscription_child_env(self.spec.vendor)
        effective_prompt = self._prepare_prompt_with_images(prompt, images)
        argv = self.build_command(effective_prompt)
        parser = PARSERS.get(self.spec.parser, parse_generic_event)

        try:
            self._process = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(getattr(self.config, "working_directory", os.getcwd())),
                env=child_env,
                limit=10 * 1024 * 1024,
            )
        except (OSError, ValueError) as exc:
            yield HarnessEvent(
                type="turn_complete",
                data={"status": "failed", "error": f"Could not start {self.spec.label}: {exc}"},
            )
            return

        saw_terminal_event = False
        try:
            async for event in self._stream(parser):
                if event.type == "turn_complete":
                    saw_terminal_event = True
                    self._remember_session(event)
                yield event
        except asyncio.TimeoutError:
            self._kill()
            yield HarnessEvent(
                type="turn_complete",
                data={
                    "status": "failed",
                    "error": (
                        f"{self.spec.label} exceeded {_turn_timeout():g}s "
                        "(set SUPERQODE_VENDOR_CLI_TIMEOUT to change the limit)"
                    ),
                },
            )
            return

        returncode = await self._process.wait()
        if self._cancelled:
            yield HarnessEvent(type="turn_complete", data={"status": "cancelled"})
            return
        if returncode in (130, 143):
            yield HarnessEvent(type="turn_complete", data={"status": "cancelled"})
            return
        if returncode != 0:
            stderr = b""
            if self._process.stderr is not None:
                try:
                    stderr = await self._process.stderr.read(4000)
                except Exception:  # noqa: BLE001 - diagnostics only
                    stderr = b""
            detail = stderr.decode(errors="replace").strip()
            yield HarnessEvent(
                type="turn_complete",
                data={
                    "status": "failed",
                    "error": detail or f"{self.spec.label} exited with {returncode}.",
                },
            )
            return
        if not saw_terminal_event:
            yield HarnessEvent(type="turn_complete", data={"status": "completed"})

    async def _stream(self, parser) -> AsyncIterator[HarnessEvent]:
        assert self._process is not None and self._process.stdout is not None
        deadline = _turn_timeout()
        while True:
            line = await asyncio.wait_for(self._process.stdout.readline(), timeout=deadline)
            if not line:
                return
            if self._cancelled:
                self._kill()
                return
            text = line.decode(errors="replace").strip()
            if not text:
                continue
            if not text.startswith("{"):
                # Plain progress output. Surfacing it as thinking keeps a
                # non-JSON vendor readable instead of silently blank.
                yield HarnessEvent(type="thinking", data={"text": text})
                continue
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            if str(obj.get("type") or "") == "available_commands":
                self._session_commands = {
                    "tools": list(obj.get("tools") or []),
                    "commands": list(obj.get("commands") or []),
                }
            for event in parser(obj):
                yield self._annotate_event(event)

    async def run_streaming(self, prompt: str) -> AsyncIterator[str]:
        """Assistant text only, for callers that do not consume harness events.

        ``AgentRuntime`` requires this alongside ``run``; PureMode prefers
        ``run_harness_events`` when present, but the non-streaming paths do not.
        """
        async for event in self.run_harness_events(prompt):
            if event.type == "model_delta":
                text = str(event.data.get("text") or "")
                if text:
                    yield text

    async def run(self, prompt: str):
        """One turn as an ``AgentResponse``, for non-streaming callers."""
        from superqode.agent.loop import AgentResponse

        chunks: list[str] = []
        stopped_reason = "complete"
        error: str | None = None
        async for event in self.run_harness_events(prompt):
            if event.type == "model_delta":
                chunks.append(str(event.data.get("text") or ""))
            elif event.type == "turn_complete":
                status = str(event.data.get("status") or "")
                if status and status != "completed":
                    stopped_reason = status
                    error = event.data.get("error")
        return AgentResponse(
            content="".join(chunks),
            messages=[],
            tool_calls_made=0,
            iterations=1,
            stopped_reason=stopped_reason,
            error=error,
        )

    def _remember_session(self, event: HarnessEvent) -> None:
        session_id = event.data.get("session_id")
        if session_id:
            self._session_id = str(session_id)

    def _kill(self) -> None:
        process = self._process
        if process is not None and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass

    def cancel(self) -> None:
        self._cancelled = True
        self._kill()

    def reset_cancellation(self) -> None:
        self._cancelled = False

    def set_model(self, model: str | None) -> None:
        if self.config is not None:
            self.config.model = model or ""

    async def aclose(self) -> None:
        self._kill()
