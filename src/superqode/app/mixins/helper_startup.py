"""Startup: agent/keybinding/welcome loading, managers, discovery."""

from __future__ import annotations
import asyncio
from pathlib import Path
from typing import List, Optional
from textual import work
from rich.text import Text
from superqode.app.constants import (
    THEME,
)
from superqode.app.models import AgentStatus, AgentInfo
from superqode.app.widgets import (
    ModeBadge,
    HintsBar,
    ConversationLog,
)
from superqode.widgets.command_palette import PaletteCommand
from superqode.undo_manager import UndoManager
from superqode.app.welcome import WelcomeState, render_welcome


class HelperStartupMixin:
    """Startup: agent/keybinding/welcome loading, managers, discovery."""

    def _load_agents(self) -> List[AgentInfo]:
        """Load agents list (called lazily)."""
        try:
            try:
                asyncio.get_running_loop()
                return self._fallback_agents()
            except RuntimeError:
                pass
            from superqode.agents.discovery import read_agents

            agents_data = asyncio.run(read_agents())
            return [
                AgentInfo(
                    identity=identity,
                    name=agent.get("name", short_name),
                    short_name=short_name,
                    description=agent.get("description", ""),
                    author=agent.get("author", "SuperQode"),
                    status=AgentStatus.AVAILABLE,
                )
                for identity, agent in agents_data.items()
                for short_name in [str(agent.get("short_name") or identity)]
            ]
        except Exception as e:
            # Fallback to basic agents if discovery fails
            return self._fallback_agents()

    def _fallback_agents(self) -> List[AgentInfo]:
        """Basic agents used when async discovery cannot run synchronously."""
        return [
            AgentInfo(
                identity="opencode",
                name="OpenCode",
                short_name="opencode",
                description="AI coding assistant",
                author="OpenCode",
                status=AgentStatus.AVAILABLE,
            ),
            AgentInfo(
                identity="gemini",
                name="Gemini",
                short_name="gemini",
                description="Google AI assistant",
                author="Google",
                status=AgentStatus.AVAILABLE,
            ),
            AgentInfo(
                identity="claude",
                name="Claude",
                short_name="claude",
                description="Anthropic AI assistant",
                author="Anthropic",
                status=AgentStatus.AVAILABLE,
            ),
        ]

    def _load_custom_keybindings(self) -> None:
        from superqode.keymap import Keymap

        self._keymap = Keymap(Path.home() / ".superqode" / "keybindings.json")
        self._keymap.apply(self, scope="app")
        self._apply_screen_keybindings()
        for warning in self._keymap.warnings:
            self.query_one("#log", ConversationLog).add_info(warning)

    def _apply_screen_keybindings(self):
        from textual.widgets import OptionList

        keymap = getattr(self, "_keymap", None)
        if keymap and self.screen_stack:
            for node in [self.screen, *self.screen.walk_children()]:
                keymap.apply(node)
                # Searchable Select overlays consume printable keys before
                # ancestor bindings. Bind the app's configured panel actions
                # locally too; dynamic checks still leave ordinary typeahead
                # untouched when Vim is disabled.
                if isinstance(node, OptionList):
                    for key, bindings in self._bindings.key_to_bindings.items():
                        for binding in bindings:
                            if binding.action.startswith("panel_vim_") and not any(
                                existing.action == "app." + binding.action
                                for existing in node._bindings.key_to_bindings.get(key, ())
                            ):
                                node._bindings.bind(
                                    key,
                                    "app." + binding.action,
                                    binding.description,
                                    show=False,
                                    priority=True,
                                )

    def _hotkeys_cmd(self, log):
        from superqode.keymap import Keymap
        from superqode.widgets.hotkeys import HotkeysScreen

        keymap = getattr(self, "_keymap", None)
        self.push_screen(HotkeysScreen(Keymap.inventory(self), keymap.warnings if keymap else ()))

    def _build_palette_commands(self) -> list[PaletteCommand]:
        """Build the command palette from the real TUI command surface."""
        commands = [
            PaletteCommand(
                "appearance_settings",
                "Appearance settings",
                "Themes, spacing, animation and terminal icons",
                "◇",
                ":settings",
                "settings",
            ),
            PaletteCommand(
                "first_task",
                "Guided first task",
                "Connect, validate, attach context, run and review",
                "◇",
                ":trial",
                "workflow",
            ),
            PaletteCommand(
                "feedback_export",
                "Export feedback",
                "Review a redacted diagnostic bundle before saving",
                "◇",
                ":feedback",
                "workflow",
            ),
            PaletteCommand(
                "blocks",
                "Pasted blocks",
                "Inspect or remove folded pasted text",
                "◇",
                ":blocks",
                "workflow",
            ),
            PaletteCommand(
                "output",
                "Stage shell output",
                "Preview local output before adding it to your next message",
                "◇",
                ":output",
                "workflow",
            ),
            PaletteCommand(
                "runs",
                "Run Overview",
                "Inspect live agents, blockers and WorkOrder tasks",
                "◆",
                ":runs",
                "workflow",
            ),
            PaletteCommand(
                "approvals",
                "Approvals Inbox",
                "Inspect and resolve the exact pending request",
                "◇",
                ":approvals",
                "workflow",
            ),
            PaletteCommand(
                "delivery",
                "Delivery",
                "Review task changes, checks and candidate integration",
                "✦",
                ":delivery",
                "workflow",
            ),
            PaletteCommand(
                "context_next",
                "Inspect Next Prompt",
                "Inspect context and remove staged references while keeping your draft",
                "📎",
                ":context next",
                "harness",
            ),
            PaletteCommand(
                "task_changes",
                "Review Task Changes",
                "Review per-file task diffs and restore a task file",
                "🧾",
                ":diff task",
                "changes",
            ),
            PaletteCommand(
                "retry_connection",
                "Retry Connection",
                "Retry the last setup target while keeping your conversation",
                "🔌",
                ":connect retry",
                "connection",
            ),
            PaletteCommand(
                "start_coding",
                "Start Coding",
                "Connect an agent/model and begin implementation work",
                "🔌",
                ":connect",
                "connection",
            ),
            PaletteCommand(
                "explore",
                "Explore Capabilities",
                "Every category SuperQode supports here, with live status",
                "◈",
                ":explore",
                "connection",
            ),
            PaletteCommand(
                "harness_hub",
                "Harness Hub",
                "Discover, inspect, use, compare, and build coding harnesses",
                "⚓",
                ":hub",
                "harness",
            ),
            PaletteCommand(
                "activity",
                "Activity",
                "Revisit important results and state changes from this session",
                "●",
                ":activity",
                "session",
            ),
            PaletteCommand(
                "tour",
                "Guided Tour",
                "The ladder from someone else's agent to a harness you own",
                "◉",
                ":tour",
                "connection",
            ),
            PaletteCommand(
                "resume",
                "Resume Session",
                "Continue a previous coding session by id or prefix",
                "↩",
                "/resume",
                "session",
            ),
            PaletteCommand(
                "harness_status",
                "Status",
                "Show provider, model, session, branch, and approval mode",
                "▣",
                ":status",
                "harness",
            ),
            PaletteCommand(
                "retry",
                "Retry Last Prompt",
                "Run the previous user prompt again",
                "↻",
                ":retry",
                "harness",
            ),
            PaletteCommand(
                "work_summary",
                "Last Work Summary",
                "Show tools, files, and commands from the last run",
                "▤",
                ":work",
                "harness",
            ),
            PaletteCommand(
                "doctor_current",
                "Doctor Current Provider",
                "Check active provider/model readiness",
                "🩺",
                ":doctor current",
                "connection",
            ),
            PaletteCommand(
                "doctor_connection",
                "Connection Doctor",
                "Check agent, protocol, SDK/CLI, authentication, and model",
                "◈",
                ":doctor connection",
                "connection",
            ),
            PaletteCommand(
                "recommend",
                "Recommend Model",
                "Pick a model for coding, review, testing, budget, or large context",
                "◆",
                ":recommend coding",
                "connection",
            ),
            PaletteCommand(
                "connect_byok",
                "Connect BYOK",
                "Pick a cloud provider and model",
                "⚡",
                ":connect byok",
                "connection",
            ),
            PaletteCommand(
                "connect_local",
                "Connect Local",
                "Pick Ollama, LM Studio, vLLM, or another local provider",
                "🦙",
                ":connect local",
                "connection",
            ),
            PaletteCommand(
                "acp_agents",
                "ACP Agents",
                "List available ACP coding agents",
                "🤖",
                ":acp list",
                "connection",
            ),
            PaletteCommand(
                "models",
                "Models",
                "Show or switch models for the current provider",
                "📊",
                ":models",
                "connection",
            ),
            PaletteCommand(
                "model_status",
                "Current Model",
                "Show active model, capabilities, and runtime settings",
                "◇",
                ":model",
                "connection",
            ),
            PaletteCommand(
                "health",
                "Provider Health",
                "Check configured provider connectivity",
                "🩺",
                ":health",
                "connection",
            ),
            PaletteCommand(
                "provider_guide",
                "Provider Setup",
                "Show setup, cost, context, and tool-support labels",
                "☁",
                ":providers",
                "connection",
            ),
            PaletteCommand(
                "review_diff",
                "Review Diff",
                "Inspect current workspace changes",
                "🧾",
                ":diff",
                "changes",
            ),
            PaletteCommand(
                "tools",
                "Tools",
                "Show active tool profile and available tools",
                "🧰",
                ":tools",
                "harness",
            ),
            PaletteCommand(
                "skills",
                "Skills",
                "List, inspect, create, or import local skills",
                "✦",
                ":skills",
                "harness",
            ),
            PaletteCommand(
                "recipes",
                "Recipes",
                "Run reusable local workflow recipes",
                "◇",
                ":recipes",
                "harness",
            ),
            PaletteCommand(
                "harness",
                "Harness",
                "Show or load the active HarnessSpec",
                "▣",
                ":harness",
                "harness",
            ),
            PaletteCommand(
                "harness_inspect",
                "Harness Inspect",
                "Summarize active HarnessSpec policy, tools, workflow, hooks, and checks",
                "▤",
                ":harness inspect",
                "harness",
            ),
            PaletteCommand(
                "harness_doctor",
                "Harness Doctor",
                "Check active HarnessSpec readiness and blockers",
                "🩺",
                ":harness doctor",
                "harness",
            ),
            PaletteCommand(
                "harness_graph",
                "Harness Graph",
                "Show planned workflow graph for the active harness",
                "◇",
                ":harness graph",
                "harness",
            ),
            PaletteCommand(
                "harness_runs",
                "Harness Runs",
                "List persisted harness runs",
                "▦",
                ":harness runs",
                "harness",
            ),
            PaletteCommand(
                "harness_wizard",
                "Harness Wizard",
                "Create a HarnessSpec from TUI-friendly wizard defaults",
                "✦",
                ":harness wizard ",
                "harness",
            ),
            PaletteCommand(
                "harness_replay",
                "Harness Replay",
                "Prefill replay plan command for a persisted run",
                "↻",
                ":harness replay ",
                "harness",
            ),
            PaletteCommand(
                "harness_fork",
                "Harness Fork",
                "Prefill fork command for a persisted run",
                "⑂",
                ":harness fork ",
                "harness",
            ),
            PaletteCommand(
                "harness_events",
                "Harness Events",
                "Prefill event timeline command for a persisted run",
                "≡",
                ":harness events ",
                "harness",
            ),
            PaletteCommand(
                "harness_evidence",
                "Harness Evidence",
                "Prefill evidence receipt command for a persisted run",
                "◫",
                ":harness evidence ",
                "harness",
            ),
            PaletteCommand(
                "mcp",
                "MCP Status",
                "Show configured MCP servers and connected tools",
                "🔗",
                ":mcp status",
                "harness",
            ),
            PaletteCommand(
                "connect",
                "Connect",
                "Choose local, ACP, BYOK, or a subscription",
                "🔌",
                ":connect",
                "connection",
            ),
            PaletteCommand(
                "free",
                "Free Coding",
                "Connect the current harness to a free model route",
                "◇",
                ":free",
                "connection",
            ),
            PaletteCommand(
                "sessions",
                "Sessions",
                "Browse recent coding sessions",
                "📂",
                "/sessions",
                "session",
            ),
            PaletteCommand(
                "switchboard",
                "Session Switchboard",
                "Open durable graph, handoffs, approvals, and share tree actions",
                "▦",
                ":switchboard",
                "session",
            ),
            PaletteCommand(
                "factory",
                "Code Factory",
                "Switch models, harnesses, and routes without locking work to one vendor",
                "▧",
                ":factory",
                "session",
            ),
            PaletteCommand(
                "session_current",
                "Current Session",
                "Show active session status",
                "▣",
                ":session current",
                "session",
            ),
            PaletteCommand(
                "fork", "Fork Session", "Branch the current session", "⑂", "/fork", "session"
            ),
            PaletteCommand(
                "compact",
                "Compact Context",
                "Compress conversation context where supported",
                "🗜",
                "/compact",
                "session",
            ),
            PaletteCommand(
                "attach",
                "Attach Reference",
                "Insert a file path or URL reference into the next prompt",
                "@",
                ":attach ",
                "view",
            ),
            PaletteCommand(
                "prompt_file",
                "Load Prompt File",
                "Load prompt text from a local file into the input",
                "¶",
                ":prompt ",
                "view",
            ),
            PaletteCommand("diff", "Diff", "Inspect file changes", "🧾", ":diff", "changes"),
            PaletteCommand(
                "approve", "Approve Changes", "Approve pending work", "✅", ":approve", "changes"
            ),
            PaletteCommand(
                "reject", "Reject Changes", "Reject pending work", "⛔", ":reject", "changes"
            ),
            PaletteCommand("undo", "Undo", "Undo the last tracked change", "↶", ":undo", "changes"),
            PaletteCommand(
                "sandbox_status",
                "Sandbox Status",
                "Show sandbox readiness",
                "▣",
                ":sandbox",
                "advanced",
            ),
            PaletteCommand(
                "plugins",
                "Plugins",
                "Show discovered plugin manifests",
                "◇",
                ":plugins",
                "advanced",
            ),
            PaletteCommand(
                "benchmark",
                "Benchmark Harness",
                "Show benchmark targets and task-file usage",
                "▤",
                ":benchmark",
                "advanced",
            ),
            PaletteCommand(
                "sidebar",
                "Toggle Sidebar",
                "Show or hide files/context panels",
                "▣",
                "Ctrl+B",
                "view",
            ),
            PaletteCommand(
                "files", "Files", "List files in the current directory", "📁", ":files", "view"
            ),
            PaletteCommand("find", "Find File", "Search for files by name", "🔍", ":find", "view"),
            PaletteCommand(
                "search",
                "Search Contents",
                "Search text in the current workspace",
                "⌕",
                ":search",
                "view",
            ),
            PaletteCommand(
                "mode",
                "Interaction Mode",
                "Choose Chat, Build or Plan",
                "◈",
                ":mode",
                "harness",
            ),
            PaletteCommand(
                "approval",
                "Approval Policy",
                "Show or change tool approval policy",
                "🔐",
                ":approval",
                "safety",
            ),
            PaletteCommand(
                "context",
                "Context Window",
                "Show/pin the detected context window + compaction budgets",
                "🪟",
                ":context",
                "harness",
            ),
            PaletteCommand(
                "workspace",
                "Manage Workspaces",
                "Register repos for fast multi-repo (--all-repos) search",
                "📁",
                ":workspace list",
                "harness",
            ),
            PaletteCommand(
                "thinking",
                "Thinking Detail",
                "Cycle thinking-log detail (Normal / Verbose / Off)",
                "🔎",
                ":thinking",
                "system",
            ),
            PaletteCommand("help", "Help", "Show command reference", "?", ":help", "system"),
            PaletteCommand(
                "theme",
                "Change Theme",
                "Choose a SuperQode terminal theme",
                "◈",
                ":theme",
                "system",
            ),
            PaletteCommand(
                "clear", "Clear", "Clear the conversation view", "⌫", "Ctrl+L", "system"
            ),
            PaletteCommand("quit", "Quit", "Exit SuperQode", "✕", ":exit", "system"),
            PaletteCommand(
                "image",
                "Attach Image",
                "Attach a screenshot from clipboard or path",
                "◈",
                ":paste",
                "view",
            ),
            PaletteCommand(
                "voice",
                "OS Dictation",
                "Dictate into the composer, then edit and send",
                "◉",
                ":voice",
                "view",
            ),
            PaletteCommand(
                "history_search",
                "Search Prompt History",
                "Find and reuse an earlier prompt",
                "↩",
                ":history search",
                "session",
            ),
        ]
        for command in commands:
            if command.shortcut.startswith((":", "/")):
                command.command = command.shortcut.rstrip()
            command.prefill = command.id in {
                "resume",
                "fork",
                "find",
                "search",
                "attach",
                "prompt_file",
                "harness_events",
                "harness_evidence",
                "harness_replay",
                "harness_fork",
            }
        next(command for command in commands if command.id == "clear").command = ":clear"
        next(command for command in commands if command.id == "quit").command = ":quit"
        from superqode.command_registry import command_metadata

        metadata = command_metadata()
        for command in commands:
            value = (
                ":" + command.command[1:] if command.command.startswith("/") else command.command
            )
            if value in metadata:
                command.description = metadata[value].description
            action = {"sidebar": "toggle_sidebar", "clear": "clear_screen"}.get(command.id)
            if action:
                command.shortcut = next(
                    (
                        binding.key
                        for bindings in self._bindings.key_to_bindings.values()
                        for binding in bindings
                        if binding.action == action
                    ),
                    "",
                )
        existing = {command.command for command in commands}
        for value, entry in metadata.items():
            if value not in existing:
                commands.append(
                    PaletteCommand(
                        "registry:" + value,
                        value,
                        entry.description,
                        "",
                        value,
                        entry.category,
                        command=value,
                    )
                )
        return commands

    def _init_undo_manager(self):
        """Initialize the undo manager without blocking the first TUI paint."""
        try:
            manager = UndoManager()
            self._undo_manager = manager
            manager.mark_loading()
            self.run_worker(manager.initialize, thread=True, exclusive=False)
        except Exception:
            self._undo_manager = None

        # Backs :undo and approved-file writes.
        try:
            from superqode.atomic import AtomicFileManager

            self._file_manager = AtomicFileManager(str(Path.cwd()))
        except Exception:  # noqa: BLE001 - the TUI must start without it
            self._file_manager = None

    @work(exclusive=False)
    async def _discover_acp_agents(self):
        """Discover available ACP agents in background - truly async and non-blocking."""
        try:
            from superqode.acp_discovery import ACPDiscovery

            discovery = ACPDiscovery()
            # This is now truly async - won't block the main thread
            agents = await discovery.discover_all()

            # Store discovered agents
            self._discovered_acp_agents = {a.short_name: a for a in agents}

            # Log available agents (use set_timer to schedule on main thread)
            available = [a for a in agents if a.status.name == "AVAILABLE"]
            if available:
                # Schedule display on main thread without blocking
                self.set_timer(0.1, lambda: self._show_discovered_agents(available))
        except Exception:
            self._discovered_acp_agents = {}

    def _prewarm_litellm(self):
        """Prewarm LiteLLM in background for faster first LLM call."""
        try:
            from superqode.providers.gateway.litellm_gateway import LiteLLMGateway

            LiteLLMGateway.prewarm()
        except ImportError:
            pass  # LiteLLM not available

    def _init_animation_manager(self):
        """Initialize the animation manager for throttled animations."""
        try:
            from superqode.widgets.animation_manager import AnimationManager, AnimationConfig

            config = AnimationConfig(
                max_fps=10,  # Limit to 10 FPS for performance
                pause_on_blur=True,
                batch_updates=True,
            )
            self._animation_manager = AnimationManager(self, config)
            self._animation_manager.start()
        except ImportError:
            pass  # Animation manager not available

    @property
    def animation_manager(self):
        """Get the animation manager instance."""
        return self._animation_manager

    def _sync_approval_mode(self):
        """Sync approval mode to the hints bar and mode badge."""
        try:
            hints = self.query_one("#hints", HintsBar)
            hints.approval_mode = self.approval_mode
            hints.connected = self._has_live_connection()
        except Exception:
            pass
        try:
            from superqode.app.widgets import ColorfulStatusBar

            status = self.query_one("#status-bar", ColorfulStatusBar)
            status.can_go_back = self._history.can_go_back
            status.approval_mode = self.approval_mode
        except Exception:
            pass
        try:
            badge = self.query_one("#mode-badge", ModeBadge)
            badge.approval_mode = self.approval_mode
        except Exception:
            pass

    @work(thread=True)
    def _load_welcome(self):
        # Agents are now lazy loaded - no need to preload
        team_name = Path.cwd().name or "SuperQode"
        self._call_ui(self._show_welcome, team_name)

    def _welcome_width(self, log) -> Optional[int]:
        """Usable inner width of the log, used to lay the welcome out responsively."""
        try:
            w = log.scrollable_content_region.width
            return w if w and w > 0 else None
        except Exception:
            return None

    @staticmethod
    def _detect_git_branch(repo_dir: str | Path | None = None) -> str:
        """Quickly detect the current git branch without slow remote probes."""
        try:
            cwd = Path(repo_dir) if repo_dir else Path.cwd()
            curr = cwd.resolve()
            git_path: Optional[Path] = None
            for p in (curr, *curr.parents):
                candidate = p / ".git"
                if candidate.exists():
                    git_path = candidate
                    cwd = p
                    break
            if not git_path:
                return ""
            head_path: Optional[Path] = None
            if git_path.is_dir():
                head_path = git_path / "HEAD"
            elif git_path.is_file():
                content = git_path.read_text(encoding="utf-8").strip()
                if content.startswith("gitdir:"):
                    raw_dir = content[7:].strip()
                    resolved = Path(raw_dir)
                    if not resolved.is_absolute():
                        resolved = (cwd / resolved).resolve()
                    head_path = resolved / "HEAD"
            if head_path and head_path.is_file():
                head_content = head_path.read_text(encoding="utf-8").strip()
                if head_content.startswith("ref: refs/heads/"):
                    return head_content[16:].strip()
                if head_content.startswith("ref: refs/"):
                    return head_content[10:].strip()
                if len(head_content) >= 7 and all(
                    c in "0123456789abcdefABCDEF" for c in head_content[:7]
                ):
                    return head_content[:7]
        except Exception:
            pass
        return ""

    def _welcome_state(self, team_name: str) -> WelcomeState:
        """Collect non-blocking operational state for the terminal home screen."""
        repository = str(Path.cwd())
        git_branch = self._detect_git_branch(repository)
        harness_name = ""
        try:
            spec, path = self._active_harness_spec()
            if spec is not None:
                harness_name = str(getattr(spec, "name", "") or path or "")
        except Exception:
            pass

        provider = str(getattr(self, "current_provider", "") or "").strip()
        model = str(getattr(self, "current_model", "") or "").strip()
        agent = str(getattr(self, "current_agent", "") or "").strip()
        connection = ""
        if provider and model:
            connection = f"{provider}/{model}"
        elif model:
            connection = model
        elif agent:
            connection = agent
        elif provider:
            connection = provider

        runtime = ""
        mode = "build"
        try:
            status = self.query_one("#status-bar")
            runtime = str(getattr(status, "active_runtime", "") or "").strip()
            mode = str(getattr(status, "interaction_mode", "") or "build").strip()
        except Exception:
            pass

        has_sessions = False
        last_session_label = ""
        try:
            from superqode.agent.session_manager import SessionManager
            from superqode.app.project_ui_state import get_last_session_id
            from superqode.session.harness_bridge import session_short_label

            sessions = SessionManager().list_all_sessions()
            has_sessions = bool(sessions)
            last_id = get_last_session_id() or (sessions[0].session_id if sessions else "")
            if last_id and sessions:
                meta = next(
                    (item for item in sessions if item.session_id == last_id),
                    sessions[0],
                )
                last_session_label = session_short_label(meta)
        except Exception:
            pass

        return WelcomeState(
            repository=repository or team_name,
            git_branch=git_branch,
            harness=harness_name,
            connection=connection,
            runtime=runtime,
            mode=mode,
            approval=str(getattr(self, "approval_mode", "ask") or "ask"),
            has_sessions=has_sessions,
            last_session_label=last_session_label,
        )

    def _rerender_welcome(self, shimmer_col: int = -1) -> None:
        if not getattr(self, "_welcome_active", False):
            return
        try:
            log = self.query_one("#log", ConversationLog)
        except Exception:
            return
        expected = getattr(self, "_welcome_line_count", None)
        if expected is not None and len(log.lines) != expected:
            self._welcome_active = False
            return
        team_name = Path.cwd().name or "SuperQode"
        log.auto_scroll = False
        log.clear()
        log.write(
            render_welcome(
                self.agents,
                team_name,
                width=self._welcome_width(log),
                state=self._welcome_state(team_name),
                shimmer_col=shimmer_col,
            ),
            expand=True,
        )
        self._welcome_line_count = len(log.lines)
        log.scroll_home(animate=False)
        if shimmer_col < 0:
            self.set_timer(0.2, lambda: setattr(log, "auto_scroll", True))

    def _start_welcome_shimmer(self) -> None:
        """Run a lightweight ~0.55s entrance shimmer sweep across the SUPERQODE ASCII logo."""
        import os

        if (
            os.environ.get("SUPERQODE_NO_SPLASH")
            or getattr(self, "is_headless", False)
            or not getattr(self, "_welcome_active", False)
        ):
            return
        try:
            log = self.query_one("#log", ConversationLog)
        except Exception:
            return
        prev = getattr(self, "_welcome_shimmer_timer", None)
        if prev is not None:
            try:
                prev.stop()
            except Exception:
                pass
        frames = list(range(0, 66, 6)) + [-1]
        state = {"index": 0, "expected_lines": len(log.lines)}

        def _stop_shimmer() -> None:
            timer = getattr(self, "_welcome_shimmer_timer", None)
            if timer is not None:
                timer.stop()
                self._welcome_shimmer_timer = None

        def _tick() -> None:
            if not getattr(self, "_welcome_active", False) or state["index"] >= len(frames):
                _stop_shimmer()
                return
            try:
                current_log = self.query_one("#log", ConversationLog)
            except Exception:
                _stop_shimmer()
                return
            if len(current_log.lines) != state["expected_lines"]:
                self._welcome_active = False
                _stop_shimmer()
                return
            col = frames[state["index"]]
            state["index"] += 1
            self._rerender_welcome(shimmer_col=col)
            state["expected_lines"] = len(current_log.lines)

        self._welcome_shimmer_timer = self.set_interval(0.05, _tick)

    @staticmethod
    def _onboarding_marker() -> Path:
        from superqode.app.progress import legacy_marker_path

        return legacy_marker_path()

    def _mark_onboarding_complete(self) -> None:
        """Persist first-run completion only after a connection succeeds."""
        self._record_milestone("connected")
        resume_trial = getattr(self, "_trial_connection_ready", None)
        if callable(resume_trial):
            resume_trial()
        marker = self._onboarding_marker()
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("1", encoding="utf-8")
        except Exception:
            pass

    def _record_milestone(self, name: str) -> None:
        """Record progress through the product. Never raises."""
        try:
            from superqode.app.progress import record_milestone

            record_milestone(name)
        except Exception:  # noqa: BLE001 - progress tracking is never load-bearing
            pass

    def _note_repository_visit(self) -> None:
        """Record a return visit, which gates the session hint."""
        try:
            import json

            from superqode.app.progress import progress_path, record_milestone

            marker = progress_path().parent / "visited.json"
            key = str(Path.cwd())
            try:
                seen = set(json.loads(marker.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                seen = set()
            if key in seen:
                record_milestone("second_session")
                return
            seen.add(key)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(json.dumps(sorted(seen)), encoding="utf-8")
        except Exception:  # noqa: BLE001 - progress tracking is never load-bearing
            pass

    def _write_approved_file(self, path: str, content: str) -> None:
        """Write an approved file, keeping it undoable where possible.

        Prefers the atomic manager so ``:undo`` has a backup to restore, and
        falls back to a direct write rather than dropping the change.
        """
        manager = getattr(self, "_file_manager", None)
        if manager is not None:
            manager.write(path, content)
            return
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def _record_harness_switch_milestone(self) -> None:
        """Record a switch, promoting to 'compared' on the second one."""
        try:
            from superqode.app.progress import load_progress, record_milestone

            if "switched_harness" in load_progress().milestones:
                record_milestone("compared_harnesses")
            else:
                record_milestone("switched_harness")
        except Exception:  # noqa: BLE001 - progress tracking is never load-bearing
            pass

    def _maybe_reveal_next_capability(self, log: ConversationLog) -> None:
        """Reveal one contextual capability as a revisit-able product outcome."""
        if getattr(self, "_revealed_this_session", False):
            return
        try:
            from superqode.app.progress import mark_hint_shown, next_hint

            hint = next_hint()
        except Exception:  # noqa: BLE001 - a hint must never break the session
            return
        if hint is None:
            return

        self._revealed_this_session = True
        from superqode.app.outcomes import Outcome, OutcomeAction, OutcomeSeverity

        self._present_outcome(
            Outcome(
                title=hint.headline,
                summary=hint.detail,
                details=(f"Try {hint.command}", "You can reopen this from :activity."),
                severity=OutcomeSeverity.INFORMATION,
                actions=(OutcomeAction("try", "Try it", hint.command, primary=True),),
                source="Suggested next step",
            ),
            log=log,
            focus=False,
            receipt=False,
        )
        try:
            mark_hint_shown(hint.id)
        except Exception:  # noqa: BLE001 - showing beats crashing
            pass

    def _maybe_show_onboarding(self, log: ConversationLog) -> None:
        """Show getting-started help until the first successful connection."""
        marker = self._onboarding_marker()
        try:
            if marker.exists():
                return
        except Exception:
            return

        t = Text()
        t.append("\n  ╭─ ", style=THEME["purple"])
        t.append("Welcome to SuperQode 👋", style=f"bold {THEME['purple']}")
        t.append("  Three steps to your first task.\n", style=THEME["muted"])
        t.append("  │\n", style=THEME["purple"])
        from superqode.app.mixins.clickable_commands import command_link

        t.append("  │  ", style=THEME["purple"])
        t.append(
            "Start your first task ↗",
            style=f"bold {THEME['cyan']} {command_link('trial')}",
        )
        t.append("  :trial guides you through setup, a task and review.\n", style=THEME["muted"])
        t.append("  │\n", style=THEME["purple"])
        t.append("  │  1. ", style=f"bold {THEME['cyan']}")
        t.append("Connect  ", style=f"bold {THEME['text']}")
        t.append(":connect", style=f"bold {THEME['success']}")
        t.append("     choose your coding agent or model\n", style=THEME["muted"])
        t.append("  │  2. ", style=f"bold {THEME['cyan']}")
        t.append("Pick     ", style=f"bold {THEME['text']}")
        t.append("↑/↓ Enter", style=f"bold {THEME['success']}")
        t.append("    or type a number\n", style=THEME["muted"])
        t.append("  │  3. ", style=f"bold {THEME['cyan']}")
        t.append("Start    ", style=f"bold {THEME['text']}")
        t.append("just type", style=f"bold {THEME['success']}")
        t.append("    describe what to build\n", style=THEME["muted"])
        t.append("  │\n", style=THEME["purple"])
        t.append("  │  ", style=THEME["muted"])
        t.append(":explore", style=f"bold {THEME['purple']}")
        t.append(
            "   see everything SuperQode can do here, with live status\n", style=THEME["muted"]
        )
        t.append("  │  ", style=THEME["muted"])
        t.append(":tour", style=f"bold {THEME['purple']}")
        t.append(
            "      the seven steps from a vendor agent to a harness you own\n", style=THEME["muted"]
        )
        t.append("  ╰─ This card stays until your first connection.\n", style=THEME["purple"])
        log.write(t)

    def _init_config(self, args: str, log: ConversationLog):
        """Initialize superqode.yaml and local-first starter harnesses."""
        from pathlib import Path

        from superqode.main import _scaffold_project_config

        force = args.strip() == "--force" or args.strip() == "-f"
        config_path = Path.cwd() / "superqode.yaml"

        if config_path.exists() and not force:
            log.add_info(f"Configuration already exists at {config_path}")
            log.add_system("Use :init --force to overwrite")
            return

        try:
            created_config, harness_paths = _scaffold_project_config(force=force)
        except Exception as exc:  # noqa: BLE001
            log.add_error(f"Could not initialize project config: {exc}")
            return

        log.add_success(f"Created local-first config at {created_config}")
        for path in harness_paths:
            log.add_success(f"Created local-first harness at {path}")
        log.add_info(
            "💡 Defaults use Ollama and qwen3:8b. Use :connect local and :harness .superqode/harnesses/coding.yaml."
        )

        t = Text()
        t.append("\n  Quick start:\n", style=THEME["muted"])
        t.append("    :connect local          ", style=f"bold {THEME['cyan']}")
        t.append("Connect Ollama, LM Studio, MLX, or DS4\n", style=THEME["dim"])
        t.append("    :harness .superqode/harnesses/coding.yaml\n", style=f"bold {THEME['purple']}")
        t.append("Use the generated local-first harness\n", style=THEME["dim"])
        t.append("    :local init --yes       ", style=f"bold {THEME['success']}")
        t.append("Generate a hardware-tuned local harness when ready\n", style=THEME["dim"])
        t.append("\n", style="")
        log.write(t)

    def _has_superqode_config(self) -> bool:
        """Return True when a superqode.yaml configuration exists."""
        from superqode.config.loader import find_config_file

        return bool(find_config_file() or (Path.cwd() / "superqode.yaml").exists())

    async def _warmup_ds4(self, client, model: str, log: ConversationLog) -> None:
        """Pre-load the DS4 model on connect, with a live elapsed-time indicator.

        DS4's first inference can page a large model in from disk. Opt in
        with ``SUPERQODE_DS4_WARMUP=1`` when preloading is desired. Never fails the connect:
        a slow/failed warmup just leaves the model to load on first prompt.
        """
        import asyncio
        import os
        import time

        if os.getenv("SUPERQODE_DS4_WARMUP", "0").strip().lower() not in ("1", "true", "yes", "on"):
            return

        self._call_ui(self._start_thinking, "Loading DS4 model…")
        self._call_ui(self._set_thinking_status, "Loading DS4 model…")
        task = asyncio.ensure_future(client.warmup(model))
        start = time.monotonic()
        next_tick = 10.0
        try:
            while not task.done():
                await asyncio.sleep(0.5)
                elapsed = time.monotonic() - start
                if elapsed >= next_tick:
                    self._call_ui(
                        self._set_thinking_status,
                        f"Loading DS4 model… {int(elapsed)}s",
                    )
                    next_tick += 10.0

            result = await task
            if result.get("ok"):
                log.add_meta(f"Ready · ds4/{model} · warm {result.get('elapsed', 0.0):.0f}s")
                self._announce_local_model_ready(
                    provider="ds4",
                    model=model,
                    log=log,
                    detail=f"warmup {result.get('elapsed', 0.0):.0f}s",
                )
            else:
                # Don't block usage — the model will simply load on the first prompt.
                log.add_warning(
                    "DS4 warmup did not complete "
                    f"({result.get('error') or 'unknown error'}); the first prompt may be slow."
                )
        finally:
            self._call_ui(self._stop_thinking)
