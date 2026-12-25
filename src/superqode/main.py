# Fix CWD before any imports that might resolve it (e.g., logfire via acp, litellm)
# This prevents FileNotFoundError when current directory doesn't exist
import os
import sys
import pathlib

try:
    cwd = os.getcwd()
    if not pathlib.Path(cwd).exists():
        # Change to home directory if CWD doesn't exist
        os.chdir(os.path.expanduser("~"))
except (OSError, FileNotFoundError):
    # If getcwd() fails, change to home directory
    try:
        os.chdir(os.path.expanduser("~"))
    except Exception:
        pass  # Last resort - let it fail naturally

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence, Iterable, List, Dict, Any

import click

from superqode import __version__
from superqode.runtime import known_runtime_names

current_mode: str = "home"  # Start in neutral home state
interactive_modes: dict[str, dict[str, object]] = {}


# Session state management
class SessionContext:
    """Tracks work context for handoff between agents."""

    def __init__(self):
        self.session_id = f"session_{int(time.time())}"
        self.created_at = datetime.now()
        self.updated_at = datetime.now()
        self.current_role = None
        self.previous_role = None
        self.work_description = ""
        self.files_modified = []
        self.files_created = []
        self.tasks_completed = []
        self.tasks_pending = []
        self.quality_issues = []
        self.handoff_history = []
        self.metadata = {}

    def update_work_context(
        self,
        description: str,
        files_modified: List[str] = None,
        files_created: List[str] = None,
        tasks_completed: List[str] = None,
        tasks_pending: List[str] = None,
    ):
        """Update the current work context."""
        self.work_description = description
        self.updated_at = datetime.now()

        if files_modified:
            self.files_modified.extend(files_modified)
        if files_created:
            self.files_created.extend(files_created)
        if tasks_completed:
            self.tasks_completed.extend(tasks_completed)
        if tasks_pending:
            self.tasks_pending.extend(tasks_pending)

    def add_quality_issue(self, issue: str, severity: str = "medium"):
        """Add a quality issue found during review."""
        self.quality_issues.append(
            {
                "issue": issue,
                "severity": severity,
                "timestamp": datetime.now().isoformat(),
                "resolved": False,
            }
        )

    def resolve_quality_issue(self, index: int):
        """Mark a quality issue as resolved."""
        if 0 <= index < len(self.quality_issues):
            self.quality_issues[index]["resolved"] = True
            self.quality_issues[index]["resolved_at"] = datetime.now().isoformat()

    def record_handoff(self, from_role: str, to_role: str, reason: str = ""):
        """Record a handoff event in history."""
        self.handoff_history.append(
            {
                "timestamp": datetime.now().isoformat(),
                "from_role": from_role,
                "to_role": to_role,
                "reason": reason,
                "work_description": self.work_description,
                "quality_issues_count": len([i for i in self.quality_issues if not i["resolved"]]),
            }
        )
        self.previous_role = from_role
        self.current_role = to_role

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for storage."""
        return {
            "session_id": self.session_id,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "current_role": self.current_role,
            "previous_role": self.previous_role,
            "work_description": self.work_description,
            "files_modified": self.files_modified,
            "files_created": self.files_created,
            "tasks_completed": self.tasks_completed,
            "tasks_pending": self.tasks_pending,
            "quality_issues": self.quality_issues,
            "handoff_history": self.handoff_history,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionContext":
        """Deserialize from dictionary."""
        context = cls()
        context.session_id = data.get("session_id", f"session_{int(time.time())}")
        context.created_at = (
            datetime.fromisoformat(data["created_at"]) if "created_at" in data else datetime.now()
        )
        context.updated_at = (
            datetime.fromisoformat(data["updated_at"]) if "updated_at" in data else datetime.now()
        )
        context.current_role = data.get("current_role")
        context.previous_role = data.get("previous_role")
        context.work_description = data.get("work_description", "")
        context.files_modified = data.get("files_modified", [])
        context.files_created = data.get("files_created", [])
        context.tasks_completed = data.get("tasks_completed", [])
        context.tasks_pending = data.get("tasks_pending", [])
        context.quality_issues = data.get("quality_issues", [])
        context.handoff_history = data.get("handoff_history", [])
        context.metadata = data.get("metadata", {})
        return context

    def save_to_file(self, filepath: Path):
        """Save context to JSON file."""
        with open(filepath, "w") as f:
            json.dump(self.to_dict(), f, indent=2, default=str)

    @classmethod
    def load_from_file(cls, filepath: Path) -> Optional["SessionContext"]:
        """Load context from JSON file."""
        try:
            with open(filepath, "r") as f:
                data = json.load(f)
            return cls.from_dict(data)
        except (FileNotFoundError, json.JSONDecodeError):
            return None


class HandoffWorkflow:
    """Manages workflow transitions between development and QA roles."""

    def __init__(self):
        self.context_dir = Path.home() / ".superqode" / "sessions"
        self.context_dir.mkdir(parents=True, exist_ok=True)

    def initiate_handoff(
        self,
        from_role: str,
        to_role: str,
        context: SessionContext,
        reason: str = "",
        additional_context: str = "",
    ) -> str:
        """Initiate a handoff between roles with context preservation."""
        # Record the handoff
        context.record_handoff(from_role, to_role, reason)

        # Save current context
        context_file = self.context_dir / f"{context.session_id}.json"
        context.save_to_file(context_file)

        # Generate handoff message
        handoff_message = self._generate_handoff_message(
            from_role, to_role, context, reason, additional_context
        )

        return handoff_message

    def _generate_handoff_message(
        self,
        from_role: str,
        to_role: str,
        context: SessionContext,
        reason: str,
        additional_context: str,
    ) -> str:
        """Generate a comprehensive handoff message."""
        message_parts = []

        # Header
        message_parts.append(f"🤝 **Handoff from {from_role} to {to_role}**")
        message_parts.append(f"📅 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        if reason:
            message_parts.append(f"📝 Reason: {reason}")
        message_parts.append("")

        # Work description
        if context.work_description:
            message_parts.append("📋 **Work Completed:**")
            message_parts.append(f"{context.work_description}")
            message_parts.append("")

        # Files changed
        if context.files_modified or context.files_created:
            message_parts.append("📁 **Files Involved:**")
            for file in context.files_created:
                message_parts.append(f"  🆕 {file}")
            for file in context.files_modified:
                message_parts.append(f"  ✏️  {file}")
            message_parts.append("")

        # Tasks
        if context.tasks_completed:
            message_parts.append("✅ **Tasks Completed:**")
            for task in context.tasks_completed:
                message_parts.append(f"  • {task}")
            message_parts.append("")

        if context.tasks_pending:
            message_parts.append("⏳ **Tasks Pending:**")
            for task in context.tasks_pending:
                message_parts.append(f"  • {task}")
            message_parts.append("")

        # Quality issues
        unresolved_issues = [i for i in context.quality_issues if not i["resolved"]]
        if unresolved_issues:
            message_parts.append("⚠️  **Quality Issues Found:**")
            severity_emojis = {"low": "🟢", "medium": "🟡", "high": "🔴", "critical": "💥"}
            for i, issue in enumerate(unresolved_issues):
                emoji = severity_emojis.get(issue["severity"], "🟡")
                message_parts.append(f"  {emoji} {issue['issue']}")
            message_parts.append("")

        # Context for recipient
        role_contexts = {
            "dev.fullstack": "Please review the implementation for code quality, security, and best practices.",
            "qa.api_tester": "Please test the functionality, validate requirements, and identify any issues.",
        }

        if to_role in role_contexts:
            message_parts.append(f"🎯 **Your Role:** {role_contexts[to_role]}")

        # Additional context
        if additional_context:
            message_parts.append("")
            message_parts.append("📎 **Additional Context:**")
            message_parts.append(additional_context)

        return "\n".join(message_parts)

    def get_pending_handoffs(self) -> List[Dict[str, Any]]:
        """Get list of pending handoffs that need attention."""
        pending = []
        for context_file in self.context_dir.glob("*.json"):
            context = SessionContext.load_from_file(context_file)
            if context:
                # Show handoffs that are not yet approved
                if not context.metadata.get("approved", False):
                    pending.append(
                        {
                            "session_id": context.session_id,
                            "current_role": context.current_role,
                            "work_description": context.work_description,
                            "pending_tasks": len(context.tasks_pending),
                            "quality_issues": len(
                                [i for i in context.quality_issues if not i["resolved"]]
                            ),
                            "last_updated": context.updated_at,
                        }
                    )
        return sorted(pending, key=lambda x: x["last_updated"], reverse=True)

    def approve_work(self, session_id: str, approval_notes: str = "") -> bool:
        """Approve work for deployment."""
        context_file = self.context_dir / f"{session_id}.json"
        context = SessionContext.load_from_file(context_file)

        if not context:
            return False

        # Mark all quality issues as resolved
        for issue in context.quality_issues:
            if not issue["resolved"]:
                issue["resolved"] = True
                issue["resolved_at"] = datetime.now().isoformat()
                issue["approved_by"] = context.current_role

        # Clear pending tasks
        context.tasks_pending.clear()

        # Add approval metadata
        context.metadata["approved"] = True
        context.metadata["approved_at"] = datetime.now().isoformat()
        context.metadata["approved_by"] = context.current_role
        context.metadata["approval_notes"] = approval_notes

        # Save updated context
        context.save_to_file(context_file)
        return True


class SessionState:
    def __init__(self):
        self.state = "superqode"  # "superqode" | "agent_connected" | "role_mode"
        self.connected_agent = None  # Agent data when in agent_connected state
        self.agent_role_info = None  # Role info when connected via role
        self.current_context = SessionContext()  # Current work context
        self.handoff_workflow = HandoffWorkflow()  # Handoff management
        self.acp_manager = None  # ACP agent manager for real connections
        self.execution_mode = "acp"  # "acp" or "byok"

    def connect_to_agent(self, agent_data, role_info=None, model=None, execution_mode="acp"):
        """Connect to an agent directly (bypassing roles)

        Args:
            agent_data: Agent information dict
            role_info: Optional role information
            model: Optional model override
            execution_mode: "acp" for coding agent, "byok" for direct LLM
        """
        self.state = "agent_connected"
        self.connected_agent = agent_data
        self.agent_role_info = role_info
        self.selected_model = model  # Store selected model for direct connections
        self.execution_mode = execution_mode  # Track execution mode

    def set_acp_manager(self, manager):
        """Set the active ACP manager for real-time communication"""
        self.acp_manager = manager

    def disconnect_acp_manager(self):
        """Disconnect the ACP manager"""
        if self.acp_manager:
            import asyncio

            asyncio.run(self.acp_manager.disconnect())
            self.acp_manager = None

    def disconnect_agent(self):
        """Disconnect from agent and return to superqode mode"""
        self.state = "superqode"
        self.connected_agent = None
        self.agent_role_info = None
        self.selected_model = None
        self.execution_mode = "acp"  # Reset to default

    def switch_to_role_mode(self, mode):
        """Switch to role-based mode"""
        self.state = "role_mode"
        global current_mode
        current_mode = mode

        # Check for pending handoffs for this role
        pending = self.get_pending_handoffs()
        role_handoffs = [h for h in pending if h["current_role"] == mode]

        if role_handoffs:
            # Automatically resume the most recent handoff for this role
            latest_handoff = role_handoffs[0]  # Already sorted by updated_at desc
            if self.load_context_from_session(latest_handoff["session_id"]):
                print(f"🤝 Resumed pending handoff: {latest_handoff['work_description'][:50]}...")
                return True
        return False

    def is_connected_to_agent(self):
        """Check if currently connected to an agent"""
        return self.state == "agent_connected" and self.connected_agent is not None

    def get_prompt_suffix(self):
        """Get the prompt suffix based on current state"""
        if self.state == "agent_connected":
            agent_name = (
                self.connected_agent.get("short_name", "Unknown")
                if self.connected_agent
                else "Unknown"
            )
            # Show execution mode in prompt
            if self.execution_mode == "acp":
                return f"🔗 ACP • {agent_name.upper()}"
            elif self.execution_mode == "byok":
                return f"⚡ BYOK • {agent_name.upper()}"
            else:
                return f"🔗 {agent_name.upper()}"
        elif self.state == "role_mode":
            return current_mode.replace(".", "/").upper()
        else:  # superqode
            if current_mode == "home":
                return "🏠 HOME"
            else:
                return current_mode.replace(".", "/").upper()

    def get_connection_info(self):
        """Get detailed connection information for display"""
        if not self.is_connected_to_agent():
            return None

        info = {
            "agent": self.connected_agent.get("name", "Unknown")
            if self.connected_agent
            else "Unknown",
            "short_name": self.connected_agent.get("short_name", "unknown")
            if self.connected_agent
            else "unknown",
            "type": self.connected_agent.get("type", "unknown")
            if self.connected_agent
            else "unknown",
            "description": self.connected_agent.get("description", "")
            if self.connected_agent
            else "",
            "execution_mode": self.execution_mode,  # Include execution mode
        }

        # Add role info if connected via role
        if self.agent_role_info:
            info.update(
                {
                    "role": self.agent_role_info.get("role", ""),
                    "provider": self.agent_role_info.get("provider", ""),
                    "model": self.agent_role_info.get("model", ""),
                    "job_description": self.agent_role_info.get("job_description", ""),
                }
            )

        return info

    def update_context(
        self,
        description: str = None,
        files_modified: List[str] = None,
        files_created: List[str] = None,
        tasks_completed: List[str] = None,
        tasks_pending: List[str] = None,
    ):
        """Update the current work context."""
        if description or files_modified or files_created or tasks_completed or tasks_pending:
            self.current_context.update_work_context(
                description or self.current_context.work_description,
                files_modified,
                files_created,
                tasks_completed,
                tasks_pending,
            )

    def add_quality_issue(self, issue: str, severity: str = "medium"):
        """Add a quality issue to the current context."""
        self.current_context.add_quality_issue(issue, severity)

    def resolve_quality_issue(self, index: int):
        """Resolve a quality issue by index."""
        self.current_context.resolve_quality_issue(index)

    def initiate_handoff(self, to_role: str, reason: str = "", additional_context: str = "") -> str:
        """Initiate a handoff to another role."""
        from_role = self.get_current_role_name()

        if not from_role:
            return "Error: Not currently in a role mode for handoff"

        handoff_message = self.handoff_workflow.initiate_handoff(
            from_role, to_role, self.current_context, reason, additional_context
        )

        # Reset context for new role (but keep session ID)
        old_session_id = self.current_context.session_id
        self.current_context = SessionContext()
        self.current_context.session_id = old_session_id
        self.current_context.previous_role = from_role
        self.current_context.current_role = to_role

        return handoff_message

    def approve_work(self, approval_notes: str = "") -> bool:
        """Approve current work for deployment."""
        return self.handoff_workflow.approve_work(self.current_context.session_id, approval_notes)

    def get_pending_handoffs(self) -> List[Dict[str, Any]]:
        """Get list of pending handoffs."""
        return self.handoff_workflow.get_pending_handoffs()

    def get_current_role_name(self) -> Optional[str]:
        """Get the current role name for handoffs."""
        if self.state == "role_mode":
            return current_mode
        elif self.agent_role_info:
            role = self.agent_role_info.get("role", "")
            mode = self.agent_role_info.get("mode", "")
            if mode and role:
                return f"{mode}.{role}"
        return None

    def load_context_from_session(self, session_id: str) -> bool:
        """Load a previous session context."""
        context_file = self.handoff_workflow.context_dir / f"{session_id}.json"
        context = SessionContext.load_from_file(context_file)
        if context:
            self.current_context = context
            return True
        return False


# Global session state instance
session = SessionState()

# Main CLI group
import click


_STDIN_WAIT_ENV = "SUPERQODE_STDIN_WAIT"
_STDIN_DEFAULT_WAIT = 0.2


def _windows_stdin_has_input(wait: float) -> bool:
    """Poll native Windows pipes without consuming input or blocking on read."""
    import ctypes
    from ctypes import wintypes
    import io
    import msvcrt
    import time

    try:
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    except (io.UnsupportedOperation, AttributeError):
        # In-memory streams used by embedders and Click can be read directly.
        return True
    except (OSError, ValueError):
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_type = kernel.GetFileType
    get_type.argtypes = [wintypes.HANDLE]
    get_type.restype = wintypes.DWORD
    kind = get_type(handle)
    if kind == 1:  # FILE_TYPE_DISK: regular redirected input cannot wait on a writer.
        return True
    if kind != 3:  # FILE_TYPE_PIPE
        return False
    peek = kernel.PeekNamedPipe
    peek.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
    ]
    peek.restype = wintypes.BOOL
    available = wintypes.DWORD()
    deadline = time.monotonic() + wait
    while True:
        if not peek(handle, None, 0, None, ctypes.byref(available), None):
            return False  # Closed or invalid pipe.
        if available.value:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.01, remaining))


def _stdin_has_input() -> bool:
    """Whether piped stdin actually has data, without blocking indefinitely.

    ``sys.stdin.read()`` blocks until EOF. A non-TTY stdin is not proof that
    EOF will ever arrive: CI runners, process supervisors, editors, and agent
    harnesses routinely hand a child an open pipe nobody ever closes, which
    froze headless runs forever. Wait briefly for readability instead, so real
    pipes (``cat f | superqode -p ...``) still work while an idle inherited
    stdin no longer hangs the process.
    """
    import select

    try:
        wait = float(os.environ.get(_STDIN_WAIT_ENV, "") or _STDIN_DEFAULT_WAIT)
    except ValueError:
        wait = _STDIN_DEFAULT_WAIT
    if os.name == "nt":
        return _windows_stdin_has_input(max(0.0, wait))
    try:
        readable, _, _ = select.select([sys.stdin], [], [], max(0.0, wait))
        return bool(readable)
    except (OSError, ValueError, TypeError):
        # Preserve finite in-memory streams supplied by CLI embedders.
        return True


class ConnectionChoice(click.Choice):
    """Resolve the connection catalog only when choosing a source."""

    def __init__(self):
        self.case_sensitive = True

    @property
    def choices(self):
        from superqode.providers.connection_profiles import connection_profile_ids

        return tuple(
            key
            for key in connection_profile_ids(include_legacy=True)
            if not key.startswith("rlm-")
            or key in {"rlm-start", "rlm-settings", "rlm-a2a", "rlm-code"}
        )

    def convert(self, value, param, ctx):
        from superqode.providers.connection_profiles import get_connection_profile

        if isinstance(value, str) and value.startswith("rlm-") and get_connection_profile(value):
            return value
        return super().convert(value, param, ctx)


class SuperQodeGroup(click.Group):
    """Click group that allows headless prompts where subcommands normally go."""

    def main(self, args=None, **kwargs):
        argv = list(args if args is not None else sys.argv[1:])
        if argv[:1] == ["codex"]:
            return super().main(args=argv, **kwargs)
        machine_mode = None
        for index, arg in enumerate(argv):
            if arg.startswith("--mode="):
                machine_mode = arg.split("=", 1)[1]
            elif arg == "--mode" and index + 1 < len(argv):
                machine_mode = argv[index + 1]
        if machine_mode not in {"json", "jsonl"} or "--help" in argv or "--version" in argv:
            return super().main(args=args, **kwargs)
        from superqode.cli_output import EventWriter, machine_events, public_error

        writer = EventWriter(sys.stdout) if machine_mode == "jsonl" else None
        token = machine_events.set(writer)
        try:
            standalone = kwargs.pop("standalone_mode", True)
            try:
                result = super().main(args=args, standalone_mode=False, **kwargs)
            except (click.ClickException, click.Abort) as exc:
                status = getattr(exc, "exit_code", 130 if isinstance(exc, click.Abort) else 2)
                payload = {
                    "success": False,
                    **public_error(exc, usage=isinstance(exc, click.ClickException)),
                }
                if isinstance(exc, click.Abort):
                    payload.update(error_code="cancelled", error="Request cancelled.")
                if machine_mode == "jsonl":
                    writer("error", payload)
                else:
                    click.echo(json.dumps({"type": "superqode.error", **payload}))
                if standalone:
                    raise SystemExit(status) from None
                raise click.exceptions.Exit(status) from None
            except Exception as exc:
                payload = {"success": False, **public_error(exc)}
                if machine_mode == "jsonl":
                    writer("error", payload)
                else:
                    click.echo(json.dumps({"type": "superqode.error", **payload}))
                if standalone:
                    raise SystemExit(1) from None
                raise click.exceptions.Exit(1) from None
            if standalone:
                raise SystemExit(result if isinstance(result, int) else 0)
            return result

        finally:
            machine_events.reset(token)

    def _root_option_arity(self) -> dict[str, int]:
        """Root option spelling -> number of values it consumes (0 for flags)."""
        arity: dict[str, int] = {}
        for param in self.params:
            if not isinstance(param, click.Option):
                continue
            count = 0 if (param.is_flag or param.count) else max(1, param.nargs)
            for spelling in (*param.opts, *param.secondary_opts):
                arity[spelling] = count
        return arity

    def _headless_args(self, args: list[str]) -> list[str]:
        """Let root options follow the prompt in a headless run.

        ``superqode -p "task" --provider X --model Y`` would otherwise treat
        the prompt as a command name and fold every later option into the
        prompt text. Known root options are moved in front of the prompt, in
        their original order. Anything else, including subcommand names and
        subcommand options, is left alone.
        """
        if not args or "--help" in args or "-h" in args:
            return args
        arity = self._root_option_arity()
        commands = set(self.list_commands(None))  # type: ignore[arg-type]
        options: list[str] = []
        prompt: list[str] = []
        index = 0
        in_prompt = False
        while index < len(args):
            token = args[index]
            if token == "--":
                prompt.extend(args[index:])  # Everything after -- is prompt text.
                break
            name, has_inline_value, _ = token.partition("=")
            known = name in arity and (has_inline_value or token == name)
            if known and token.startswith("-"):
                count = arity[name]
                if has_inline_value or count == 0:
                    options.append(token)
                    index += 1
                else:
                    options.extend(args[index : index + 1 + count])
                    index += 1 + count
                continue
            if not in_prompt:
                if not token.startswith("-") and token in commands:
                    return args  # A real subcommand owns the rest of the line.
                if not token.startswith("-"):
                    in_prompt = True
            prompt.append(token)
            index += 1
        if not in_prompt:
            return args
        wants_headless = any(
            item in {"-p", "--print"} or item.startswith("--print=") for item in options
        )
        for position, item in enumerate(options):
            if item == "--mode" and position + 1 < len(options):
                wants_headless = wants_headless or options[position + 1] in {"json", "jsonl"}
            elif item in {"--mode=json", "--mode=jsonl"}:
                wants_headless = True
        if not wants_headless:
            return args
        return [*options, *prompt]

    def parse_args(self, ctx, args):
        return super().parse_args(ctx, self._headless_args(list(args)))

    def register_lazy(self, name, module, attribute, help_text, short_help=None, hidden=False):
        if not hasattr(self, "lazy_commands"):
            self.lazy_commands = {}
        self.lazy_commands[name] = (module, attribute, help_text, short_help, hidden)

    def list_commands(self, ctx):
        return sorted(set(self.commands) | set(getattr(self, "lazy_commands", {})))

    def get_command(self, ctx, name):
        command = super().get_command(ctx, name)
        if command is None and name in getattr(self, "lazy_commands", {}):
            import importlib

            module, attribute, _, _, _ = self.lazy_commands[name]
            command = getattr(importlib.import_module(module), attribute)
            self.add_command(command, name)
        return command

    def format_commands(self, ctx, formatter):
        # Root help uses the same Click metadata without importing agent SDKs,
        # renderers, or command implementations. Execution loads only its route.
        rows = []
        limit = formatter.width - 6 - max(map(len, self.list_commands(ctx)), default=0)
        for name in self.list_commands(ctx):
            if name in self.commands:
                command = self.commands[name]
                if not command.hidden:
                    rows.append((name, command.get_short_help_str(limit)))
            else:
                _, _, help_text, short_help, hidden = self.lazy_commands[name]
                if not hidden:
                    rows.append(
                        (
                            name,
                            short_help
                            or click.Command(name=name, help=help_text).get_short_help_str(limit),
                        )
                    )
        if rows:
            with formatter.section("Commands"):
                formatter.write_dl(rows)

    def resolve_command(self, ctx, args):
        try:
            return super().resolve_command(ctx, args)
        except click.UsageError:
            if args and (
                ctx.params.get("print_mode") or ctx.params.get("output_mode") in {"json", "jsonl"}
            ):
                ctx.params["_headless_messages"] = tuple(args)
                return "__headless__", click.Command("__headless__", hidden=True), []
            raise


@click.group(
    cls=SuperQodeGroup,
    invoke_without_command=True,
    context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
)
@click.version_option(version=__version__)
@click.option("--tui", is_flag=True, help="Launch the Textual TUI interface")
@click.option("--print", "print_mode", "-p", is_flag=True, help="Run once and print response")
@click.option(
    "--mode",
    "output_mode",
    type=click.Choice(["text", "json", "jsonl"]),
    default="text",
    help="Headless output mode",
)
@click.option(
    "--profile",
    default=None,
    help="Legacy headless profile (prefer --harness): build, plan, review, no-tool",
)
@click.option("--plan", "plan_only", is_flag=True, help="Run headless prompt in plan-only mode")
@click.option(
    "--output-schema",
    "output_schema",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="JSON Schema file the headless answer must validate against",
)
@click.option(
    "--rubric",
    "rubric",
    default=None,
    help="Rubric text (or @file) the answer is self-graded against before finishing",
)
@click.option("--provider", envvar="SUPERQODE_PROVIDER", default=None, help="Model provider")
@click.option("--model", "model_name", envvar="SUPERQODE_MODEL", default=None, help="Model name")
@click.option(
    "--harness",
    "harness_path",
    envvar="SUPERQODE_HARNESS",
    default=None,
    help="Harness name or HarnessSpec YAML/JSON path (default: core, or codegem for Gemini/Gemma)",
)
@click.option(
    "--effort",
    "reasoning_effort",
    envvar="SUPERQODE_REASONING_EFFORT",
    type=click.Choice(
        ["auto", "off", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
    ),
    default=None,
    help="Reasoning/thinking effort for supported models (e.g. low/medium/high/xhigh for Gemini 4 Neon)",
)
@click.option(
    "--resume", help="Resume a stored session; opens the TUI unless a headless prompt is supplied"
)
@click.option(
    "--continue",
    "continue_session",
    is_flag=True,
    help="Continue the latest session in this project",
)
@click.option("--debug", is_flag=True, help="Write redacted diagnostics to a private local log")
@click.option(
    "--log-file",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Diagnostic log path (implies --debug)",
)
@click.option(
    "--approval-mode",
    type=click.Choice(["ask", "auto", "deny"]),
    default=None,
    help="Tool approval policy for the TUI and supported headless runtimes",
)
@click.option(
    "--interaction-mode",
    type=click.Choice(["build", "plan"]),
    default=None,
    help="Initial interactive task mode",
)
@click.option("--fork", "fork_from", help="Fork a stored session by id or unique prefix")
@click.option(
    "--theme",
    "--use-theme",
    "theme_selection",
    default=None,
    help="Theme name, light/dark pair, or JSON file for this run; leaves saved preference intact",
)
@click.option(
    "--sandbox",
    "sandbox_backend",
    default="local",
    type=click.Choice(
        [
            "local",
            "read-only",
            "no-shell",
            "git-worktree",
            "docker",
            "e2b",
            "daytona",
            "modal",
            "vercel",
            "runloop",
            "agentcore",
            "langsmith",
            "remote",
        ]
    ),
    help="Sandbox backend capability profile",
)
@click.option(
    "--changes",
    type=click.Choice(["summary", "files", "diff", "none"]),
    default="summary",
    show_default=True,
    help="How to show workspace changes after headless coding tasks",
)
@click.option(
    "--verbose",
    "-v",
    "verbose_logs",
    is_flag=True,
    envvar="SUPERQODE_VERBOSE",
    help="Show full tool outputs (equivalent to SUPERQODE_LOG_VERBOSITY=verbose)",
)
@click.option(
    "--quiet",
    "-q",
    "quiet_logs",
    is_flag=True,
    envvar="SUPERQODE_QUIET",
    help="Show only tool status (equivalent to SUPERQODE_LOG_VERBOSITY=minimal)",
)
@click.option(
    "--runtime",
    "runtime_name",
    envvar="SUPERQODE_RUNTIME",
    default=None,
    type=click.Choice(known_runtime_names()),
    help=(
        "Agent runtime backend (default: builtin). Non-builtin runtimes "
        "(adk, openai-agents, pydanticai, codex-sdk, copilot-sdk) require "
        "their optional extras."
    ),
)
@click.option(
    "--connect",
    "connect_name",
    default=None,
    type=ConnectionChoice(),
    metavar="SOURCE",
    show_choices=False,
    help=(
        "Connection source to start with: agents / models / build, a method "
        "such as local / acp / byok, or a product such as codex / grok / "
        "copilot / antigravity. Account routes can reuse a vendor CLI sign-in. "
        "Use the TUI for interactive ACP profiles, or 'superqode connect byok' "
        "to select a provider and model using your API key."
    ),
)
@click.pass_context
def cli_main(
    ctx,
    tui,
    print_mode,
    output_mode,
    profile,
    plan_only,
    output_schema,
    rubric,
    provider,
    model_name,
    harness_path,
    reasoning_effort,
    resume,
    approval_mode,
    interaction_mode,
    fork_from,
    sandbox_backend,
    changes,
    verbose_logs,
    quiet_logs,
    runtime_name,
    connect_name=None,
    theme_selection=None,
    _headless_messages=None,
    continue_session=False,
    debug=False,
    log_file=None,
):
    if ctx.invoked_subcommand == "codex":
        return
    # Tool-output verbosity propagates through env so the TUI widget
    # picks it up at construction time without us threading another
    # argument through every Textual subclass. The env-first design
    # also means downstream subprocesses (e.g. ACP clients we may
    # later spawn) inherit it.
    import os as _os

    if verbose_logs and not quiet_logs:
        _os.environ["SUPERQODE_LOG_VERBOSITY"] = "verbose"
    elif quiet_logs and not verbose_logs:
        _os.environ["SUPERQODE_LOG_VERBOSITY"] = "minimal"
    if reasoning_effort:
        if reasoning_effort == "auto":
            _os.environ.pop("SUPERQODE_REASONING_EFFORT", None)
        else:
            _os.environ["SUPERQODE_REASONING_EFFORT"] = reasoning_effort

    # A prompt/output flag means this invocation will not enter the TUI. This is
    # needed while resolving dynamic connection profiles below.
    headless_intent = bool(
        print_mode or output_mode in {"json", "jsonl"} or _headless_messages or ctx.args
    )
    # Token Plan keys are refused outside an interactive session. Set the flag
    # before any provider call in this process.
    if headless_intent:
        _os.environ["SUPERQODE_NONINTERACTIVE"] = "1"

    # Runtime precedence: CLI flag > superqode.yaml > env > default. We resolve
    # the YAML value here (best-effort: ignore failures so a broken config
    # doesn't crash startup) and set the env var so downstream code that uses
    # resolve_runtime_name() picks it up.
    loaded_config = None
    yaml_runtime: Optional[str] = None
    yaml_harness: Optional[str] = None
    try:
        from superqode.config.loader import load_config

        loaded_config = load_config().superqode
        yaml_runtime = loaded_config.runtime
        yaml_harness = loaded_config.harness
    except Exception:  # noqa: BLE001 — startup must remain resilient
        yaml_runtime = None
        yaml_harness = None
    effective_runtime = runtime_name or yaml_runtime or _os.environ.get("SUPERQODE_RUNTIME")
    requested_billing = "agent-managed"
    # A connection profile (e.g. --connect codex) can imply a runtime backend.
    if connect_name:
        try:
            from superqode.providers.connection_profiles import get_connection_profile

            _profile = get_connection_profile(connect_name)
        except Exception:  # noqa: BLE001 — startup must remain resilient
            _profile = None
        if _profile is not None:
            if headless_intent and (
                _profile.id.startswith("plan-")
                or _profile.connector
                in {"plan-picker", "plan-agent", "plan-guidance", "harness-account"}
            ):
                raise click.UsageError(
                    f"--connect {_profile.id} is an interactive account/setup route. "
                    "Use the TUI, or choose an explicit --runtime/--provider for headless use."
                )
            if headless_intent and _profile.auth_mode == "subscription":
                requested_billing = "subscription"
                if runtime_name and runtime_name != _profile.runtime:
                    raise click.UsageError(
                        "A subscription connection cannot override its runtime. Choose an explicit runtime without --connect instead."
                    )
            # Runtime-connector profiles (Codex) map to a runtime backend; an
            # explicit --runtime still wins.
            if (
                (_profile.connector == "runtime" or _profile.id == "antigravity-managed")
                and _profile.runtime
                and not runtime_name
            ):
                effective_runtime = _profile.runtime
            # ACP sessions are interactive today; a one-shot Copilot command
            # therefore uses the SDK path explicitly. The TUI leaves this unset
            # so its single Copilot entry can fall back to CLI/ACP.
            elif (
                _profile.connector == "copilot"
                and _profile.runtime
                and not runtime_name
                and headless_intent
            ):
                effective_runtime = _profile.runtime
            # SUPERQODE_CONNECT below is read only by the TUI. An ACP profile
            # therefore has no effect on a one-shot run, which would silently
            # fall back to the default provider/model and answer from an
            # entirely different vendor than the one that was asked for.
            elif _profile.connector == "acp" and headless_intent and not runtime_name:
                raise click.UsageError(
                    f"--connect {_profile.id} starts an interactive ACP session and "
                    f"cannot serve a one-shot run. Open the TUI with "
                    f"'superqode --connect {_profile.id}', or pass "
                    "an explicit --runtime/--provider for headless use."
                )
            # Hint the TUI to auto-run the connection on startup.
            _os.environ["SUPERQODE_CONNECT"] = _profile.id
    if effective_runtime:
        _os.environ["SUPERQODE_RUNTIME"] = effective_runtime
    effective_harness = str(harness_path or yaml_harness or "core")
    from click.core import ParameterSource

    if (
        effective_runtime in {"codex-cli", "codex-sdk"}
        and ctx.get_parameter_source("harness_path") != ParameterSource.COMMANDLINE
    ):
        # A project default is for SuperQode's native loop. Direct Codex
        # routes own their harness; --harness remains an explicit opt-in.
        effective_harness = "core"
    elif (
        effective_harness == "core"
        and ctx.get_parameter_source("harness_path") != ParameterSource.COMMANDLINE
        and not yaml_harness
        and (not effective_runtime or effective_runtime == "builtin")
        and provider
        and model_name
    ):
        from superqode.codegem.profiles import is_codegem_preferred

        if is_codegem_preferred(model_name, provider):
            effective_harness = "codegem"
    # A model-aware harness is directly runnable: when provider/model were not
    # explicitly supplied, inherit its exact curated target. Explicit CLI or
    # environment choices still win.
    # These command groups resolve their own routes and never consume the
    # inferred front-end harness. Keep the interactive and headless paths intact.
    if (
        ctx.invoked_subcommand not in {"work", "quorum", "superagent"}
        or tui
        or headless_intent
        or harness_path
    ):
        try:
            from superqode.harness import resolve_harness

            definition = resolve_harness(effective_harness, root=Path.cwd())
            primary = str(definition.spec.model_policy.primary or "")
            if (
                "/" in primary
                and ctx.get_parameter_source("provider") == ParameterSource.DEFAULT
                and ctx.get_parameter_source("model_name") == ParameterSource.DEFAULT
            ):
                provider, model_name = primary.split("/", 1)
        except (FileNotFoundError, ValueError):
            pass
    """SuperQode - coding agent harness for developer workflows.

    Use the TUI for interactive coding work or headless mode for one-shot tasks.
    """

    if sum(bool(value) for value in (resume, fork_from, continue_session)) > 1:
        raise click.UsageError("Choose one of --resume, --continue, or --fork.")
    messages = tuple(_headless_messages or ()) or tuple(ctx.args)
    headless_requested = print_mode or output_mode in {"json", "jsonl"} or bool(messages)
    prompt = ""
    if headless_requested and not tui and (ctx.invoked_subcommand is None or messages):
        prompt_parts = [" ".join(messages).strip()]
        if not sys.stdin.isatty() and _stdin_has_input():
            stdin_text = sys.stdin.read().strip()
            if stdin_text:
                prompt_parts.insert(0, stdin_text)
        prompt = "\n\n".join(part for part in prompt_parts if part)
        if not prompt:
            raise click.UsageError("Headless mode requires a prompt or piped stdin.")
    if continue_session:
        from superqode.headless import list_sessions

        recent = list_sessions(limit=1000, storage_dir=str(Path.cwd() / ".superqode" / "sessions"))
        recent = [
            item
            for item in recent
            if not item.archived
            and (item.message_count or item.backend_resume_ready)
            and (
                not item.working_directory
                or Path(item.working_directory).resolve() == Path.cwd().resolve()
            )
        ]
        if not recent:
            raise click.UsageError("No saved session in this project. Start a task first.")
        resume = recent[0].session_id
    if (resume or fork_from) and headless_intent:
        from superqode.headless import get_session_messages

        try:
            metadata, _ = get_session_messages(resume or fork_from)
        except (OSError, ValueError) as exc:
            raise click.UsageError(
                "Saved session is unavailable. Check superqode sessions list."
            ) from exc
        if ctx.get_parameter_source("harness_path") == ParameterSource.DEFAULT:
            effective_harness = (
                metadata.harness_path
                or (metadata.harness_id if metadata.harness_source != "runtime" else "")
                or ("core" if metadata.harness_source == "runtime" else effective_harness)
            )
        if ctx.get_parameter_source("runtime_name") != ParameterSource.COMMANDLINE:
            effective_runtime = metadata.runtime or (
                effective_runtime if metadata.harness_session else "builtin"
            )
        if ctx.get_parameter_source("provider") == ParameterSource.DEFAULT:
            provider = metadata.provider or provider
        if ctx.get_parameter_source("model_name") == ParameterSource.DEFAULT:
            model_name = metadata.model or model_name
        requested_billing = metadata.billing_requested or requested_billing
    if resume and fork_from:
        raise click.UsageError("Use either --resume or --fork, not both.")
    if connect_name and (resume or fork_from):
        raise click.UsageError("A saved session restores its connection; omit --connect.")
    ctx.meta["native_model_options"] = {"provider": provider, "model": model_name}

    if plan_only:
        profile = "plan"

    if debug or log_file:
        from superqode.debug_logging import configure_debug_log

        try:
            configure_debug_log(log_file or Path.cwd() / ".superqode" / "logs" / "debug.log")
        except OSError as exc:
            raise click.UsageError(
                "Could not open the diagnostic log. Choose a writable file with --log-file."
            ) from exc

    if (ctx.invoked_subcommand is None or tui or messages) and effective_runtime in {
        None,
        "",
        "builtin",
        "adk",
        "openai-agents",
        "pydanticai",
    }:
        from superqode.providers.default_model import resolve_default_model

        saved = getattr(getattr(loaded_config, "gateway", None), "byok", None)
        target = resolve_default_model(
            provider,
            model_name,
            saved_provider=getattr(saved, "last_provider", ""),
            saved_model=getattr(saved, "last_model", ""),
        )
        if target:
            provider, model_name = target.provider, target.model
        elif (
            headless_requested
            and (effective_runtime or "builtin") == "builtin"
            and not (provider and model_name)
        ):
            raise click.UsageError(
                "No configured model is available. Start a local server with an installed model, or choose --provider and --model after configuring a credential. Run superqode doctor for setup help."
            )

    # If no command is provided, launch Textual app (default behavior)
    if ctx.invoked_subcommand is None or tui or messages:
        if headless_requested and not tui:
            import asyncio

            from contextlib import redirect_stdout, redirect_stderr
            from superqode.cli_output import (
                DiagnosticStream,
                EventWriter,
                machine_events,
                public_error,
            )
            from superqode.headless import response_to_json, run_headless

            events = (
                (machine_events.get() or EventWriter(sys.stdout))
                if output_mode == "jsonl"
                else None
            )
            from superqode.workspace.change_summary import (
                capture_workspace_changes,
                render_change_summary,
                summarize_workspace_changes,
            )

            # --rubric accepts inline text or @path-to-file.
            rubric_text = rubric
            if rubric_text and rubric_text.startswith("@"):
                try:
                    rubric_text = Path(rubric_text[1:]).expanduser().read_text(encoding="utf-8")
                except (OSError, UnicodeError) as exc:
                    raise click.UsageError(
                        "Could not read the rubric file. Check the @path argument."
                    ) from exc

            change_baseline = capture_workspace_changes(Path.cwd())
            try:
                if events:
                    events(
                        "session_start",
                        {
                            "profile": profile or effective_harness,
                            "provider": provider,
                            "model": model_name,
                        },
                    )
                diagnostics = DiagnosticStream(sys.stderr)
                with redirect_stdout(diagnostics), redirect_stderr(diagnostics):
                    try:
                        response = asyncio.run(
                            run_headless(
                                prompt=prompt,
                                provider=provider,
                                model=model_name,
                                profile_name=profile or effective_harness,
                                session_id=resume,
                                fork_from=fork_from,
                                sandbox_backend=sandbox_backend,
                                runtime=effective_runtime,
                                **(
                                    {"billing_requested": requested_billing}
                                    if requested_billing == "subscription"
                                    else {}
                                ),
                                output_schema=output_schema,
                                rubric=rubric_text,
                                **(
                                    {"reasoning_effort": reasoning_effort}
                                    if reasoning_effort and reasoning_effort != "auto"
                                    else {}
                                ),
                                **({"approval_mode": approval_mode} if approval_mode else {}),
                                **({"on_event": events} if events else {}),
                            )
                        )
                    finally:
                        diagnostics.flush()
            except Exception as e:
                payload = {
                    "profile": profile or effective_harness,
                    "provider": provider,
                    "model": model_name,
                    "success": False,
                    **public_error(e),
                }
                if events:
                    events("error", payload)
                elif output_mode == "json":
                    click.echo(json.dumps({"type": "superqode.error", **payload}))
                else:
                    click.echo(f"Error: {payload['error']}", err=True)
                ctx.exit(1)

            change_summary = summarize_workspace_changes(
                Path.cwd(),
                before=change_baseline,
                include_diff=changes == "diff",
            )
            if output_mode in {"json", "jsonl"}:
                serialized = response_to_json(
                    response,
                    provider,
                    model_name,
                    profile or effective_harness,
                    change_summary=change_summary.to_dict(),
                )
                if events:
                    payload = json.loads(serialized)
                    payload.pop("type")
                    events("result", payload)
                else:
                    click.echo(serialized)
            else:
                if response.stopped_reason == "needs_approval":
                    click.echo(
                        "Tool approval is required. Review the task in the TUI or choose an explicit --approval-mode for this run.",
                        err=True,
                    )
                if output_schema and response.schema_errors is not None:
                    if response.schema_errors:
                        click.echo(response.content)
                        click.echo("Output schema validation failed:", err=True)
                        for schema_error in response.schema_errors:
                            click.echo(f"  - {schema_error}", err=True)
                    else:
                        click.echo(json.dumps(response.structured_output, indent=2))
                else:
                    click.echo(response.content)
                # A failed run returns an AgentResponse carrying the reason
                # rather than raising, so the error has to be printed here.
                # Without this the caller saw an empty line and a bare exit 1.
                if response.error:
                    click.echo(f"Error: {public_error(response.error)['error']}", err=True)
                rendered_changes = render_change_summary(change_summary, changes)
                if rendered_changes:
                    click.echo()
                    click.echo(rendered_changes)
            if (
                getattr(response, "rubric_result", None)
                and response.rubric_result.get("verdict") != "satisfied"
            ):
                if output_mode not in {"json", "jsonl"}:
                    click.echo(f"Rubric review: {response.rubric_result.get('verdict')}", err=True)
                ctx.exit(2)
            if output_schema and response.schema_errors:
                ctx.exit(2)
            if response.stopped_reason == "cancelled":
                ctx.exit(130)
            ctx.exit(0 if response.stopped_reason == "complete" and not response.error else 1)

        # Start the animated launch splash before importing Textual/widgets.
        from superqode.launch_splash import start_launch_splash, stop_launch_splash

        start_launch_splash()
        try:
            # Import and run the TUI
            _os.environ["SUPERQODE_HARNESS"] = effective_harness
            if provider:
                _os.environ["SUPERQODE_PROVIDER"] = provider
            if model_name:
                _os.environ["SUPERQODE_MODEL"] = model_name
            from superqode.app import run_textual_app

            startup = {}
            if resume:
                startup["resume"] = resume
            if fork_from:
                startup["fork_from"] = fork_from
            if approval_mode is not None:
                startup["approval_mode"] = approval_mode
            if interaction_mode is not None:
                startup["interaction_mode"] = interaction_mode
            if theme_selection is not None:
                startup["theme_selection"] = theme_selection
            from superqode.theming import ThemeError

            run_textual_app(**startup)
        except BaseException as exc:
            stop_launch_splash()
            from superqode.theming import ThemeError

            if isinstance(exc, (ThemeError, ValueError)) and theme_selection is not None:
                raise click.BadParameter(str(exc), param_hint="--theme") from exc
            raise
        return


@cli_main.group("theme")
def theme_cli():
    """Browse, install, validate and create palettes without starting an agent."""


@theme_cli.command("list")
@click.option("--json", "json_output", is_flag=True)
def theme_list(json_output):
    from superqode.app.theme_bridge import discover_themes, available_themes
    from superqode import design_system as ds

    errors = discover_themes()
    rows = [
        {
            "name": name,
            "description": description,
            "appearance": ds.get_theme(name).appearance,
            "source": ds.get_theme(name).source,
        }
        for name, description in available_themes()
    ]
    if json_output:
        import json

        click.echo(json.dumps({"themes": rows, "errors": errors}, indent=2))
    else:
        for row in rows:
            click.echo(f"{row['name']:<20} {row['appearance']:<5} {row['description']}")
        for error in errors:
            click.echo(f"Warning: {error}", err=True)
        click.echo("Find more: superqode theme browse. Preview and apply in the TUI: :theme")


@theme_cli.command("browse")
@click.argument("query", required=False, default="")
@click.option("--json", "json_output", is_flag=True)
def theme_browse(query, json_output):
    """Find installed themes and the offline community collection."""
    from superqode.app.theme_bridge import discover_themes
    from superqode.theming.library import theme_rows

    errors = discover_themes()
    rows = theme_rows(query)
    if json_output:
        import json

        click.echo(json.dumps({"themes": rows, "errors": errors}, indent=2))
    else:
        for row in rows:
            status = "installed" if row["installed"] else "available"
            click.echo(f"{row['name']:<23} {row['appearance']:<5} {status:<10} {row['source']}")
        if not rows:
            click.echo(f"No themes match {query!r}. Try: superqode theme browse")
        for error in errors:
            click.echo(f"Warning: {error}", err=True)
        click.echo("Install: superqode theme install NAME (or --all). Preview in the TUI: :theme")


@theme_cli.command("install")
@click.argument("names", nargs=-1)
@click.option("--all", "all_themes", is_flag=True, help="Install the entire offline collection.")
def theme_install(names, all_themes):
    """Install catalog palettes by name, preserving existing themes."""
    from superqode.app.theme_bridge import discover_themes
    from superqode.theming import ThemeError
    from superqode.theming.library import catalog, install_theme
    from superqode import design_system as ds

    if bool(names) == all_themes:
        raise click.UsageError("Choose theme names or --all. Find names: superqode theme browse")
    discover_themes()
    requested = catalog()["themes"] if all_themes else list(dict.fromkeys(names))
    errors = []
    for name in requested:
        installed = name in ds.THEMES
        try:
            install_theme(name)
            click.echo(f"{'Already installed' if installed else 'Installed'}: {name}")
        except ThemeError as exc:
            errors.append(str(exc))
    if errors:
        raise click.ClickException("\n".join(errors))
    click.echo("Choose and save in the TUI: :theme. Try once: superqode --theme NAME")


@theme_cli.command("check")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--json", "json_output", is_flag=True)
def theme_check(path, json_output):
    from superqode.theming import ThemeError, load_theme_file, palette_tokens, contrast

    try:
        theme = load_theme_file(path)
        palette = palette_tokens(theme)
    except ThemeError as exc:
        raise click.ClickException(str(exc)) from exc
    ratios = {
        key: round(
            min(
                contrast(palette[key], palette[bg])
                for bg in (
                    "bg",
                    "surface",
                    "surface2",
                    "code_bg",
                    "tool_pending_bg",
                    "tool_success_bg",
                    "tool_error_bg",
                )
            ),
            2,
        )
        for key in ("text", "muted", "dim", "success", "error", "warning")
    }
    if json_output:
        import json

        click.echo(
            json.dumps(
                {
                    "name": theme.name,
                    "appearance": theme.appearance,
                    "contrast": ratios,
                    "valid": True,
                    "preserved_extension_colors": sorted(theme.extensions),
                },
                indent=2,
            )
        )
    else:
        click.echo(
            f"{theme.name}: valid ({theme.appearance}); effective minimum contrast {min(ratios.values()):.2f}:1"
        )
        if theme.extensions:
            click.echo(
                f"Additional colours retained without changing the UI: {', '.join(theme.extensions)}"
            )


@theme_cli.command("import")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def theme_import(path):
    from superqode.app.theme_bridge import discover_themes, import_theme
    from superqode.theming import ThemeError

    discover_themes()
    try:
        name = import_theme(path)
    except ThemeError as exc:
        raise click.ClickException(str(exc)) from exc
    from superqode import design_system as ds
    from superqode.theming import adjustment_warning

    warning = adjustment_warning(ds.THEMES[name])
    if warning:
        click.echo(f"Warning: {warning}", err=True)
    click.echo(f"Imported {name}. Try: superqode --theme {name}")


@theme_cli.command("export")
@click.argument("name")
@click.argument("path", type=click.Path(dir_okay=False, path_type=Path))
@click.option(
    "--format", "format_name", type=click.Choice(["superqode", "pi"]), default="superqode"
)
def theme_export(name, path, format_name):
    """Export an installed palette without overwriting an existing file."""
    from superqode import design_system as ds
    from superqode.app.theme_bridge import discover_themes
    from superqode.theming import ThemeError, atomic_json
    from superqode.theming.export import native_export_document, pi_compatibility, pi_document

    discover_themes()
    if name not in ds.THEMES or name == "auto":
        raise click.BadParameter(f"Unknown installed theme: {name}", param_hint="name")
    theme = ds.get_theme(name)
    try:
        document = (
            native_export_document(theme) if format_name == "superqode" else pi_document(theme)
        )
        report = pi_compatibility(theme) if format_name == "pi" else None
        atomic_json(path, document, overwrite=False)
    except (OSError, ThemeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Exported {name} as {format_name} JSON ({document['name']}) to {path}")
    if report:
        for note in report["notes"]:
            click.echo(note)


@theme_cli.command("compatibility")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def theme_compatibility(path):
    """Report Pi export compatibility and omitted native information."""
    from superqode.theming import ThemeError, load_theme_file
    from superqode.theming.export import pi_compatibility

    try:
        click.echo(json.dumps(pi_compatibility(load_theme_file(path)), indent=2))
    except ThemeError as exc:
        raise click.ClickException(str(exc)) from exc


@theme_cli.command("init")
@click.argument("path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--name", default="my-theme")
@click.option("--base", default="superqode")
def theme_init(path, name, base):
    from superqode import design_system as ds
    from superqode.app.theme_bridge import discover_themes
    from superqode.theming import NAME_RE, atomic_json, native_document, ThemeError

    discover_themes()
    if path.exists():
        raise click.ClickException("Destination already exists")
    if not NAME_RE.fullmatch(name) or name in ds.THEMES or name == "auto":
        raise click.BadParameter("Use a unique lowercase theme slug", param_hint="--name")
    if base not in ds.THEMES:
        raise click.BadParameter(f"Unknown base theme: {base}", param_hint="--base")
    document = native_document(ds.get_theme(base))
    document.update(name=name, description=f"Custom palette based on {base}")
    try:
        atomic_json(path, document, overwrite=False)
    except OSError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Created {path}. Validate: superqode theme check {path}")


@cli_main.command("doctor")
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
@click.pass_context
def doctor(ctx, json_output):
    """Check basic SuperQode developer setup."""
    from superqode.headless import list_sessions
    from superqode.providers.recommendations import provider_doctor_cards, recommend_models

    provider_cards = provider_doctor_cards(
        ["ds4", "ollama", "openai", "anthropic", "google", "qwen-intl", "alibaba-token-plan"]
    )
    ready_providers = [card["provider"] for card in provider_cards if card["configured"]]
    sessions = list_sessions(limit=5)
    from superqode.providers.default_model import configured_target, resolve_default_model
    from superqode.terminal_diagnostics import terminal_report

    try:
        from superqode.config.loader import load_config

        saved = load_config().superqode.gateway.byok
    except Exception:
        saved = None
    selected = ctx.find_root().meta.get("native_model_options", {})
    target = resolve_default_model(
        selected.get("provider"),
        selected.get("model"),
        saved_provider=getattr(saved, "last_provider", ""),
        saved_model=getattr(saved, "last_model", ""),
    )
    verified_configuration = bool(target and configured_target(target.provider, target.model))
    recommendations = [
        item
        for item in recommend_models("coding", limit=100)
        if item.setup.configured and item.provider in ready_providers
    ][:3]
    import importlib.metadata
    import importlib.util
    import shlex
    import shutil

    dependencies = {}
    for name, module in (
        ("click", "click"),
        ("textual", "textual"),
        ("litellm", "litellm"),
        ("PyYAML", "yaml"),
        ("rich", "rich"),
    ):
        dependencies[name] = {"installed": importlib.util.find_spec(module) is not None}
        try:
            dependencies[name]["version"] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    try:
        from superqode.config.loader import find_config_file, load_config

        config_path = find_config_file()
        load_config()
        configuration = {"valid": True, "path": str(config_path) if config_path else None}
    except Exception:
        configuration = {
            "valid": False,
            "message": "Configuration could not be loaded. Run superqode config validate.",
        }
    executable_tools = {name: bool(shutil.which(name)) for name in ("git", "uv", "tmux")}
    setup_step = "superqode auth login <provider>"
    if target and not verified_configuration:
        from superqode.providers.dynamic import resolve_provider_def
        from superqode.providers.registry import ProviderCategory

        definition = resolve_provider_def(target.provider)
        if definition and definition.category == ProviderCategory.LOCAL:
            setup_step = f"Start {target.provider} and install or load model {target.model}."
        elif definition:
            setup_step = f"superqode auth login {shlex.quote(target.provider)}"
        else:
            setup_step = "superqode providers list"
    try:
        from superqode.tools.web_search import status as web_search_status

        web_search = web_search_status()
    except Exception:
        web_search = {"selected": "auto", "effective": "duckduckgo", "providers": []}
    payload = {
        "version": __version__,
        "cwd": str(Path.cwd()),
        "ready": verified_configuration
        and configuration["valid"]
        and all(item["installed"] for item in dependencies.values()),
        "configuration": configuration,
        "dependencies": dependencies,
        "tools": executable_tools,
        "python": {"version": sys.version.split()[0], "supported": sys.version_info >= (3, 12)},
        "inference_verified": False,
        "selected_route_configured": verified_configuration,
        "default_model": target.to_dict() if target else None,
        "terminal": terminal_report(),
        "ready_providers": ready_providers,
        "providers": provider_cards,
        "recent_sessions": [
            {
                "session_id": session.session_id,
                "provider": session.provider,
                "model": session.model,
                "message_count": session.message_count,
                "updated_at": session.updated_at,
            }
            for session in sessions
        ],
        "recommended_models": [item.to_dict() for item in recommendations],
        "web_search": web_search,
        "next_steps": [
            "superqode",
            "superqode providers recommend coding",
            (
                f"superqode -p --provider {shlex.quote(target.provider)} --model {shlex.quote(target.model)} 'summarize this repo'"
                if verified_configuration
                else setup_step
            ),
        ],
    }
    if json_output:
        click.echo(json.dumps(payload, indent=2))
        return

    click.echo(f"SuperQode {__version__}")
    click.echo(f"CWD: {payload['cwd']}")
    if ready_providers:
        click.echo(f"Ready providers: {', '.join(ready_providers)}")
    else:
        click.echo("Ready providers: none")
        missing = [
            f"{card['provider']} ({card['setup_hint']})"
            for card in provider_cards
            if not card["configured"]
        ]
        if missing:
            click.echo(f"Setup: {', '.join(missing[:3])}")
    if target:
        click.echo(f"Default model: {target.provider}/{target.model} ({target.source})")
        if not verified_configuration:
            click.echo(
                "Selected route is not configured; start its local model server or add its credential."
            )
        click.echo(f"Next: {payload['next_steps'][-1]}")
    else:
        click.echo("Next: start a local model server or run `superqode auth login <provider>`.")
    if web_search.get("providers"):
        from superqode.commands.websearch import render_status

        for line in render_status(web_search):
            click.echo(line)


@cli_main.group("mcp", invoke_without_command=True)
@click.option("--http", is_flag=True, help="Serve over streamable HTTP instead of stdio")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8765, show_default=True, type=int)
@click.option("--dir", "harness_dir", default=None, help="Directory of harness specs")
@click.pass_context
def mcp(ctx, http, host, port, harness_dir):
    """Expose SuperQode harnesses over MCP (stdio by default).

    Any MCP client (Claude Desktop, IDEs, other agents) can then discover and
    run your HarnessSpec workflows. Complements the A2A and ACP servers.
    """
    if ctx.invoked_subcommand is not None:
        return
    from superqode.mcp.harness_server import run_server

    if not http:
        # stdio talks JSON-RPC on stdout; keep human chatter on stderr only.
        click.echo("Starting SuperQode harness MCP server on stdio…", err=True)
    else:
        click.echo(f"Starting SuperQode harness MCP server on http://{host}:{port}")
    run_server("http" if http else "stdio", host, port, harness_dir)


from superqode.commands.mcp_client import register_mcp_client_commands

register_mcp_client_commands(mcp)


# Configuration management commands - defined before main() for proper registration
@cli_main.group()
def config():
    """Manage SuperQode configuration."""
    pass


def _scaffold_project_config(force: bool = False) -> tuple[Path, list[Path]]:
    """Create project config plus the harness files it references."""
    import shutil
    from dataclasses import replace

    from superqode.harness import ModelPolicySpec, get_harness_template, save_harness_spec

    config_path = Path.cwd() / "superqode.yaml"
    if config_path.exists() and not force:
        raise click.ClickException(
            f"Configuration already exists at {config_path}. Use --force to overwrite."
        )

    template_path = Path(__file__).parent / "data" / "superqode-template.yaml"
    if template_path.exists():
        shutil.copy2(template_path, config_path)
    else:
        config_path.write_text(
            'superqode:\n  version: "1.0"\n'
            '  team_name: "My SuperQode Project"\n'
            '  description: "Local-first coding agent harness"\n\n'
            'default:\n  description: "Local-first coding model"\n'
            "  mode: local\n  provider: ollama\n  model: qwen3:8b\n\n"
            "providers:\n"
            "  ollama:\n"
            '    description: "Local Ollama runtime"\n'
            "    base_url: http://localhost:11434\n"
            "    recommended_models:\n"
            "      - qwen3:8b\n"
            "      - qwen3-coder:30b-a3b\n"
            "      - gemma4:e4b\n\n"
            "mcp_servers: {}\n",
            encoding="utf-8",
        )

    harness_dir = Path(".superqode") / "harnesses"
    local_model_policy = ModelPolicySpec(
        primary="ollama/qwen3:8b",
        fallbacks=("ollama/qwen3-coder:30b-a3b", "ollama/gemma4:e4b"),
        profile="coding",
        temperature=0.2,
        tool_call_format="prompt",
        pack="qwen-coder",
        config={"provider": "ollama"},
    )
    harness_specs = {
        "coding": replace(
            get_harness_template("coding"),
            name="coding",
            model_policy=local_model_policy,
        ),
        "planning": replace(
            get_harness_template("no-tool"),
            name="planning",
            model_policy=local_model_policy,
        ),
        "review": replace(
            get_harness_template("no-tool"),
            name="review",
            model_policy=local_model_policy,
        ),
    }
    created_harnesses: list[Path] = []
    for name, spec in harness_specs.items():
        path = harness_dir / f"{name}.yaml"
        if force or not path.exists():
            created_harnesses.append(save_harness_spec(spec, path))

    (Path(".agents") / "skills").mkdir(parents=True, exist_ok=True)
    (Path(".agents") / "roles").mkdir(parents=True, exist_ok=True)
    return config_path, created_harnesses


try:
    from superqode.commands.config import config_show as _config_show_cmd
    from superqode.commands.config import config_validate as _config_validate_cmd

    config.add_command(_config_show_cmd, name="show")
    config.add_command(_config_validate_cmd, name="validate")
except Exception:
    # Optional compatibility commands should not make CLI startup brittle.
    pass


cli_main.register_lazy(
    "sessions",
    "superqode.commands.sessions",
    "sessions",
    "Manage stored SuperQode coding sessions.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "factory",
    "superqode.commands.factory",
    "factory",
    "Model- and harness-independent Code Factory commands.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "work",
    "superqode.commands.work",
    "work",
    "Create, schedule, inspect, and decide durable WorkOrders.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "policy",
    "superqode.commands.policy",
    "policy",
    "Explain contextual policy and credential-safe execution controls.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "share",
    "superqode.commands.share",
    "share",
    "Create and import local portable session share artifacts.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "trust",
    "superqode.commands.trust",
    "trust",
    "Manage local project trust.",
    short_help=None,
    hidden=False,
)

cli_main.register_lazy(
    "update",
    "superqode.commands.update",
    "update",
    "Update SuperQode to the latest released version.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "memory",
    "superqode.commands.memory",
    "memory",
    "Manage SuperQode agent memory.",
    short_help=None,
    hidden=False,
)

cli_main.register_lazy(
    "a2a-keys",
    "superqode.commands.a2a_keys",
    "a2a_keys",
    "Issue, inspect, and revoke A2A agent API keys.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "skillopt",
    "superqode.commands.skillopt",
    "skillopt",
    "Optimize markdown skills with bounded edits and eval gates.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "skills",
    "superqode.commands.skills",
    "skills",
    "Manage and optimize SuperQode markdown skills.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "harness",
    "superqode.commands.harness",
    "harness",
    "Create, validate, and run SuperQode harness specs.",
    short_help=None,
    hidden=False,
)

cli_main.register_lazy(
    "pydantic-coder",
    "superqode.commands.pydantic_coder",
    "pydantic_coder",
    "Install, check or serve the experimental Pydantic Coder ACP agent.",
    hidden=False,
)


cli_main.register_lazy(
    "gauge",
    "superqode.commands.gauge",
    "gauge",
    "Emit and check Agent Quality Records.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "desk",
    "superqode.commands.desk",
    "desk",
    "Local inbox, agent readiness, evidence and paired workspaces.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "superagent",
    "superqode.commands.superagent",
    "superagent",
    "List repository engineers, inspect recall and start tasks on the local engine.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "quorum",
    "superqode.commands.quorum",
    "quorum",
    "Zero-harness cross-model review and SuperGauge verification using installed native CLIs.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "verify",
    "superqode.commands.quorum",
    "verify_cmd",
    "Run standalone SuperGauge real-app verification (API, Contract/Pact, Browser, Mobile, A11y).",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "hub",
    "superqode.commands.hub",
    "hub",
    "Discover every harness available through SuperQode.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "plugins",
    "superqode.commands.plugins",
    "plugins",
    "Inspect SuperQode plugin manifests.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "sandbox",
    "superqode.commands.sandbox",
    "sandbox",
    "Inspect and run sandbox execution backends.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "benchmark",
    "superqode.commands.benchmark",
    "benchmark",
    "Run coding harness benchmarks.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "profiles",
    "superqode.commands.profiles",
    "profiles",
    "List built-in SuperQode harness profiles.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "tools",
    "superqode.commands.tools",
    "tools",
    "Inspect coding harness tools.",
    short_help=None,
    hidden=False,
)


cli_main.register_lazy(
    "models",
    "superqode.commands.models",
    "models",
    "Browse the full models.dev catalog (5000+ models, 130+ providers).\n\nWith no subcommand this lists/searches models. See `models providers`.\n",
    short_help=None,
    hidden=False,
)


@config.command("init")
@click.option("--force", "-f", is_flag=True, help="Overwrite existing configuration")
def config_init(force):
    """Initialize local-first SuperQode configuration."""
    config_path, harness_paths = _scaffold_project_config(force=force)
    click.echo(f"Created local-first configuration at {config_path}")
    for path in harness_paths:
        click.echo(f"Created harness spec at {path}")
    click.echo("Created .agents/skills and .agents/roles")


# TUI command
@cli_main.command("tui")
@click.pass_context
def tui_command(ctx):
    """Launch the Textual TUI interface."""
    from superqode.launch_splash import start_launch_splash, stop_launch_splash

    start_launch_splash()
    startup = {
        key: value
        for key, value in (ctx.parent.params if ctx.parent else {}).items()
        if key in {"resume", "fork_from", "approval_mode", "interaction_mode", "theme_selection"}
        and value is not None
    }
    try:
        from superqode.app import run_textual_app

        run_textual_app(**startup)
    except BaseException as exc:
        stop_launch_splash()
        if isinstance(exc, ValueError) and startup.get("theme_selection") is not None:
            raise click.BadParameter(str(exc), param_hint="--theme") from exc
        raise


# Init command (top-level for convenience)
@cli_main.command("init")
@click.option("--force", "-f", is_flag=True, help="Overwrite existing configuration")
def init_command(force):
    """Initialize SuperQode in current directory.

    Creates a harness-first superqode.yaml.
    """
    try:
        config_path, harness_paths = _scaffold_project_config(force=force)
    except click.ClickException as exc:
        click.echo(f"✓ {exc.message}")
        return

    click.echo(f"✓ Created {config_path} with harness defaults")
    for path in harness_paths:
        click.echo(f"✓ Created {path}")

    click.echo("")
    click.echo("  Quick start:")
    click.echo("    superqode               # Launch TUI")
    click.echo("    superqode harness list-templates")
    click.echo("    superqode harness validate .superqode/harnesses/coding.yaml")


cli_main.register_lazy(
    "agents",
    "superqode.commands.agents",
    "agents",
    "Manage ACP (Agent-Client Protocol) coding agents.",
    short_help=None,
    hidden=False,
)

cli_main.register_lazy(
    "acp",
    "superqode.commands.acp_protocol",
    "acp",
    "Inspect ACP protocol compatibility, including opt-in v2 Preview.",
    hidden=False,
)


cli_main.register_lazy(
    "connect",
    "superqode.commands.connect",
    "connect",
    "Connect to ACP agents, BYOK or LOCAL providers, a UHP server, or an A2A agent.",
    short_help=None,
    hidden=False,
)


# Alias for backward compatibility
main = cli_main


# Simple toast replacement since UI components were removed
class ToastType:
    SUCCESS = "success"
    ERROR = "error"
    INFO = "info"
    WARNING = "warning"


def show_toast(message: str, toast_type: str) -> None:
    """Simple toast replacement - just print the message."""
    if toast_type == ToastType.SUCCESS:
        _console.print(f"[green]✓ {message}[/green]")
    elif toast_type == ToastType.ERROR:
        _console.print(f"[red]✗ {message}[/red]")
    elif toast_type == ToastType.WARNING:
        _console.print(f"[yellow]⚠️ {message}[/yellow]")
    else:
        _console.print(f"[blue]ℹ️ {message}[/blue]")


@cli_main.command("help")
def help_command():
    """Show categorized help for all SuperQode CLI commands."""
    from rich.table import Table
    from rich.console import Console

    console = Console()

    click.echo("")
    console.print("[bold white]SuperQode CLI Reference[/bold white]")
    console.print(
        "[dim]Categorized overview of all commands — use [bold]--help[/bold] on any subcommand for details.[/dim]\n"
    )

    categories = [
        (
            "🚀  Getting Started",
            [
                ("superqode", "Launch the TUI (no subcommand)"),
                ("superqode tui", "Launch the TUI explicitly"),
                ("superqode doctor", "Check basic setup and provider readiness"),
                ("superqode init", "Initialize superqode.yaml in current directory"),
                ("superqode help", "Show this help overview"),
            ],
        ),
        (
            "🤖  ACP Agents",
            [
                ("superqode agents list", "List all available ACP agents"),
                ("superqode agents install <name>", "Install an ACP agent"),
                ("superqode agents show <name>", "Show detailed agent info"),
                ("superqode agents doctor [name]", "Check agent install and protocol health"),
                ("superqode agents free-models", "List free-tier models from installed agents"),
                ("superqode agents connect <name>", "Connect to an ACP agent (deprecated)"),
            ],
        ),
        (
            "🔌  Connect",
            [
                ("superqode connect acp <name>", "Connect to an ACP coding agent"),
                ("superqode connect byok [provider] [model]", "Connect to a BYOK provider/model"),
                (
                    "superqode connect local [provider] [model]",
                    "Connect to a local/self-hosted provider",
                ),
                ("superqode connect setup <provider>", "Show provider setup: env vars, URL, docs"),
            ],
        ),
        (
            "⚡  Models & Providers",
            [
                ("superqode models [options]", "Browse 5000+ models from 130+ providers"),
                ("superqode providers list", "List all configured providers"),
                ("superqode providers show <provider>", "Show provider details"),
                ("superqode providers doctor [provider]", "Show provider config status and hints"),
                ("superqode providers recommend [task]", "Get model recommendations by task"),
                ("superqode providers guide [provider]", "Show quality labels and setup help"),
                ("superqode providers smoke <provider>", "Test a local provider's reachability"),
            ],
        ),
        (
            "📉  Harness Optimization",
            [
                ("superqode optimize doctor", "Detect supported local coding harnesses"),
                ("superqode optimize setup", "Check local readiness and print launch commands"),
                ("superqode optimize verify <harness>", "Verify its adapter and Jev decision path"),
                ("superqode optimize bench", "Benchmark Jev routing quality and latency"),
                ("superqode optimize env <harness>", "Preview the ephemeral launch adapter"),
                ("superqode optimize run <harness>", "Run a harness through local Jev routing"),
                ("superqode optimize mcp", "Serve Jev routing to local MCP clients"),
                ("superqode serve jev", "Host the Jev HTTP and MCP service"),
            ],
        ),
        (
            "🧰  Harness",
            [
                ("superqode harness init [name]", "Scaffold a harness spec from template"),
                ("superqode harness list-templates", "List built-in harness templates"),
                ("superqode harness list-backends", "List available runtime backends"),
                ("superqode harness validate <file>", "Validate a harness spec file"),
                ("superqode harness run <file>", "Run a harness spec (headless)"),
                ("superqode harness doctor [name]", "Check spec readiness and blockers"),
                ("superqode harness graph [run_id]", "Show planned or persisted run graph"),
                ("superqode harness events <run_id>", "Show persisted event timeline"),
                ("superqode harness fork <run_id>", "Fork a persisted run"),
                ("superqode harness replay <run_id>", "Show replay readiness"),
            ],
        ),
        (
            "📋  Sessions",
            [
                ("superqode sessions list", "List stored sessions"),
                ("superqode sessions show <id>", "Show session details"),
                ("superqode sessions tree", "Show session branches and forks"),
                ("superqode sessions export <id>", "Export session as markdown or JSON"),
                ("superqode sessions delete <id>", "Delete a stored session"),
            ],
        ),
        (
            "💾  Memory",
            [
                ("superqode memory status", "Show memory provider status"),
                ("superqode memory providers", "List built-in memory providers"),
                ("superqode memory remember <text>", "Store a memory"),
                ("superqode memory search <query>", "Search memory"),
                ("superqode memory forget <id>", "Delete a memory"),
            ],
        ),
        (
            "🔐  Trust & Plugins",
            [
                ("superqode trust status", "Show project trust status"),
                ("superqode trust doctor", "Show trust-sensitive project files"),
                ("superqode trust yes|no", "Trust or distrust the current project"),
                ("superqode plugins list", "List discoverable plugins"),
                ("superqode plugins show <id>", "Show one plugin manifest"),
                ("superqode plugins validate <path>", "Validate a plugin manifest"),
                ("superqode plugins doctor [path]", "Validate all plugin manifests"),
                ("superqode plugins add <source>", "Install a local plugin"),
                ("superqode plugins enable|disable <id>", "Toggle a plugin"),
            ],
        ),
        (
            "📦  Share",
            [
                ("superqode share create <session_id>", "Create a portable share artifact"),
                ("superqode share export <session_id>", "Export session as markdown/JSON"),
                ("superqode share import <file>", "Import a share artifact"),
                ("superqode share list", "List managed share artifacts"),
                ("superqode share revoke <artifact>", "Delete a share artifact"),
            ],
        ),
        (
            "🔧  Configuration & System",
            [
                ("superqode config show", "Show current configuration"),
                ("superqode config validate", "Validate configuration file"),
                ("superqode sandbox doctor [backend]", "Check sandbox backend readiness"),
                ("superqode tools list", "List tools for a harness profile"),
                ("superqode profiles list", "List built-in harness profiles"),
                ("superqode runtime list", "List available runtime backends"),
                ("superqode runtime doctor", "Check runtime backend readiness"),
                ("superqode benchmark run <tasks>", "Run coding harness benchmarks"),
            ],
        ),
    ]

    for title, cmds in categories:
        console.print(f"\n  [bold]{title}[/bold]")
        for cmd, desc in cmds:
            console.print(f"    [cyan]{cmd:<40}[/cyan] [dim]{desc}[/dim]")

    console.print("\n  [bold]📖  Headless Mode[/bold]")
    console.print(
        '    [cyan]superqode -p "<prompt>"[/cyan]         [dim]Run once and print response[/dim]'
    )
    console.print(
        '    [cyan]superqode -p --mode json "<prompt>"[/cyan]  [dim]Run once with JSON output[/dim]'
    )
    console.print(
        "    [cyan]superqode --resume <id>[/cyan]         [dim]Resume a stored session[/dim]"
    )
    console.print(
        "    [cyan]superqode --fork <id>[/cyan]           [dim]Fork a stored session[/dim]"
    )

    console.print(
        "\n  [dim]Use [bold]superqode <command> --help[/bold] for detailed options on any command.[/dim]\n"
    )


# Add provider commands (superqode providers list, superqode providers show, etc.)
cli_main.register_lazy(
    "providers",
    "superqode.commands.providers",
    "providers",
    "Manage BYOK (Bring Your Own Key) providers.",
)

# Add auth commands (superqode auth info, superqode auth check, etc.)
cli_main.register_lazy(
    "auth",
    "superqode.commands.auth",
    "auth",
    "Manage API keys and view authentication status.\n\nSuperQode supports three auth modes:\n\n\x08\n1. BYOK (env vars)  - Primary, set ANTHROPIC_API_KEY etc.\n2. Local storage    - Optional, stored in ~/.superqode/auth.json\n3. ACP (agents)     - Delegated to coding agents\n\nEnvironment variables always take precedence over local storage.\n",
)

# Web search provider (superqode websearch, superqode websearch use exa, etc.)
cli_main.register_lazy(
    "websearch",
    "superqode.commands.websearch",
    "websearch",
    "Show and change the web search provider used by the web_search tool.",
)

# Add Server commands (superqode serve lsp, superqode serve web, etc.)
cli_main.register_lazy(
    "serve", "superqode.commands.serve", "serve", "Server commands for IDE and web integration."
)

# Add cross-harness tool-schema optimization commands.
cli_main.register_lazy(
    "optimize",
    "superqode.commands.optimize",
    "optimize",
    "SystemOne Tool Routing for local coding harnesses.",
)

# Add runtime management commands (superqode runtime list, superqode runtime doctor)
cli_main.register_lazy(
    "runtime",
    "superqode.commands.runtime",
    "runtime_cmd",
    "Manage the agent runtime backend.",
    short_help=None,
    hidden=False,
)

cli_main.register_lazy(
    "codex",
    "superqode.commands.codex",
    "codex",
    "Run the installed Codex CLI with its native commands and options.",
)

# Add local stack commands (superqode local doctor, superqode local bench)
cli_main.register_lazy(
    "local",
    "superqode.commands.local",
    "local",
    "Local Agentic Coding: tune SuperQode for the machine in front of you.",
    short_help=None,
    hidden=False,
)

# Add the channel daemon (superqode daemon: Telegram/Slack/Discord remote control)
cli_main.register_lazy(
    "daemon",
    "superqode.commands.daemon",
    "daemon",
    "Run the SuperQode channel daemon (Telegram, Slack, Discord).\n\nChats become a remote control for local agent runs: prompts, progress,\ntool-approval relay, mid-run steering, and session commands. Configure\ntokens and chat allowlists in ~/.superqode/channels.yaml; by default\nevery channel with a token starts.\n\nSecurity: chats not in the allowlist only ever receive pairing\ninstructions. The agent never runs for unknown chats.\n",
    short_help=None,
    hidden=False,
)

# Add top-level SuperTrace MCP observability CLI (sq trace ui/wrap/proxy/mcp/import/export)
cli_main.register_lazy(
    "trace",
    "superqode.commands.trace",
    "trace",
    "SuperTrace: local-first OpenTelemetry MCP tracer, OTLP receiver, and analytics UI.",
    short_help="Local-first OpenTelemetry MCP tracer and dashboard",
    hidden=False,
)

# Note: agents command already exists, so we add the new one with a different approach
# The existing agents command handles ACP agents, we'll enhance it


if __name__ == "__main__":
    """Entry point for the SuperQode CLI."""
    cli_main()
