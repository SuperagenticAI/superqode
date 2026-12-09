"""Prompt autocompletion panel and candidates."""

from __future__ import annotations
import asyncio
from time import monotonic
from pathlib import Path
import re
import shutil  # noqa: F401 (tests patch module.shutil.which)
from textual import work
from textual.css.query import NoMatches
from textual.widgets import Static
from rich.text import Text
from superqode.app.constants import (
    THEME,
    COMMANDS,
)
from superqode.app.widgets import (
    ConversationLog,
)

# --- helpers extracted from app_main (A1) ---
from superqode.app.inputs import SelectionAwareInput
from superqode.app.recipes import PromptCompletionCandidate
from superqode.runtime.cli_binaries import grok_binary

_VENDOR_NATIVE_PREFIX = re.compile(r"^:(agy|codex|gemini|grok) native +", re.IGNORECASE)


class CompletionMixin:
    """Prompt completion candidates, panel updates, and accept logic."""

    def _complete_prompt_input(self, input_widget: SelectionAwareInput) -> bool:
        """Complete the active prompt command in-place."""
        if self._completion_needs_io(input_widget.value):
            if getattr(self, "_completion_ready_value", None) != input_widget.value:
                self._update_prompt_completion_panel(input_widget.value)
                self._completion_accept_value = input_widget.value
                return True
            candidates = list(self._prompt_completion_candidates)
        else:
            candidates = self._prompt_completion_candidates_for(input_widget.value)
        if not candidates:
            self._hide_prompt_completion_panel()
            return False
        if len(candidates) > 1 and not self._prompt_completion_visible:
            self._show_prompt_completion_panel(candidates)
            return True
        self._prompt_completion_candidates = candidates
        self._prompt_completion_index = 0
        return self._accept_prompt_completion(input_widget)

    def _suggest_prompt_completion(self, value: str) -> str | None:
        """Return a contextual completion for command-like prompt text."""
        candidates = self._prompt_completion_candidates_for(value)
        return candidates[0].value if candidates else None

    def _mention_completion_candidates(self, value: str) -> list[PromptCompletionCandidate] | None:
        """Return file candidates for an active @mention, or None when not in one.

        The picker reuses the existing prompt-completion panel so the look and
        feel matches slash/colon command completion exactly. Each candidate's
        ``value`` is the full replacement text: everything before the "@" plus
        ``@<path>``, so accepting it leaves a reference that
        ``expand_file_references`` recognises on submit.
        """
        match = self._MENTION_QUERY_RE.search(value)
        if match is None:
            return None
        query = match.group(1)
        at_pos = match.start(1) - 1  # index of the "@" itself
        prefix_text = value[:at_pos]
        candidates: list[PromptCompletionCandidate] = []
        for path, description in self._path_token_candidates(query):
            from superqode.widgets.file_reference import format_file_reference

            replacement = prefix_text + format_file_reference(path)
            # Skip the no-op match so a fully-typed reference closes the panel
            # instead of lingering on the path the user already selected.
            if replacement == value:
                continue
            candidates.append(
                PromptCompletionCandidate(
                    value=replacement,
                    label=f"@{path}",
                    description=description,
                    kind="dir" if path.endswith("/") else "file",
                )
            )
        return candidates

    def _prompt_completion_candidates_for(self, value: str) -> list[PromptCompletionCandidate]:
        """Return contextual completion candidates for command-like prompt text."""
        mention_candidates = self._mention_completion_candidates(value)
        if mention_candidates is not None:
            return mention_candidates

        if not value.startswith(("/", ":")):
            return []

        lowered = value.lower()
        if value.startswith("/") and " " not in value:
            agent_slash = self._agent_slash_completion_candidates(value)
            if agent_slash:
                return self._merge_completion_candidates(
                    agent_slash,
                    self._static_command_candidates(value),
                )
        # Codex has a deeper command tree than the generic static list.  Keep
        # it contextual so every subcommand remains keyboard-reachable and
        # offer values for its model/effort controls without probing the SDK on
        # every input change.
        if lowered == ":codex":
            return [
                PromptCompletionCandidate(
                    value=":codex",
                    label=":codex",
                    description="Connect to the installed Codex CLI",
                    kind="command",
                ),
                *self._codex_subcommand_completion_candidates(":codex "),
            ]
        if lowered.startswith(":codex effort "):
            return self._codex_effort_completion_candidates(value)
        if lowered.startswith(":codex model "):
            return self._codex_model_completion_candidates(value)
        if lowered.startswith(":codex sandbox "):
            return self._codex_sandbox_completion_candidates(value)
        if lowered.startswith(":codex "):
            if len(value.split(" ", 2)) == 3:
                return self._codex_option_completion_candidates(value)
            return self._codex_subcommand_completion_candidates(value)
        if lowered == ":copilot":
            return [
                PromptCompletionCandidate(
                    value=":copilot",
                    label=":copilot",
                    description="Connect using the best installed GitHub Copilot route",
                    kind="command",
                ),
                *self._copilot_subcommand_completion_candidates(":copilot "),
            ]
        if lowered.startswith(":copilot "):
            return self._copilot_subcommand_completion_candidates(value)
        if lowered == ":agy":
            return [
                PromptCompletionCandidate(
                    value=":agy",
                    label=":agy",
                    description="Show the Antigravity CLI command catalog",
                    kind="command",
                ),
                *self._agy_subcommand_completion_candidates(":agy "),
            ]
        if lowered.startswith(":agy plugin "):
            return self._agy_plugin_completion_candidates(value)
        if lowered.startswith(":agy conversations "):
            return self._agy_value_completion_candidates(
                value,
                ":agy conversations ",
                (
                    ("list", "List saved Antigravity conversations and disk usage"),
                    ("clean", "Delete old or specific saved conversations"),
                ),
            )
        if lowered.startswith(":agy mcp "):
            return self._agy_value_completion_candidates(
                value,
                ":agy mcp ",
                (
                    ("list", "List all configured Antigravity MCP servers"),
                    ("add", "Add or update an MCP server configuration"),
                    ("remove", "Remove an MCP server configuration"),
                    ("enable", "Enable an MCP server"),
                    ("disable", "Disable an MCP server"),
                ),
            )
        if lowered.startswith(":agy remote-control "):
            return self._agy_value_completion_candidates(
                value,
                ":agy remote-control ",
                (
                    ("start", "Register and start the remote-control daemon"),
                    ("status", "Show the remote-control daemon status"),
                    ("stop", "Stop and unregister the remote-control daemon"),
                ),
            )
        if lowered.startswith(":agy mode "):
            return self._agy_value_completion_candidates(
                value,
                ":agy mode ",
                (
                    ("default", "Use Antigravity CLI's default mode"),
                    ("auto", "Auto mode with smart sandbox review"),
                    ("accept-edits", "Auto-accept file edits while reviewing shell commands"),
                    ("plan", "Plan mode: research and outline before making changes"),
                ),
            )
        if lowered.startswith(":agy sandbox "):
            return self._agy_value_completion_candidates(
                value,
                ":agy sandbox ",
                (
                    ("on", "Run Antigravity commands inside the terminal sandbox"),
                    ("off", "Disable the --sandbox flag for the CLI loop"),
                ),
            )
        if lowered.startswith(":agy remote-agent "):
            return self._agy_value_completion_candidates(
                value,
                ":agy remote-agent ",
                (
                    ("on", "Run conversations using Antigravity remote agents"),
                    ("off", "Run conversations locally"),
                ),
            )
        if lowered.startswith(":agy permissions "):
            return self._agy_value_completion_candidates(
                value,
                ":agy permissions ",
                (
                    ("show", "Show global or --project Antigravity permissions"),
                    ("mode", "Persist default agentMode (default|auto|accept-edits|plan)"),
                    (
                        "tool",
                        "Set toolPermission (request-review|proceed-in-sandbox|always-proceed|strict)",
                    ),
                    ("sandbox", "Toggle persistent enableTerminalSandbox (on|off)"),
                    ("non-workspace", "Toggle allowNonWorkspaceAccess (on|off)"),
                    (
                        "artifacts",
                        "Set artifactReviewPolicy (asks-for-review|always-proceed|request-review)",
                    ),
                    ("queue", "Set queuedMessages (queue|send-immediately)"),
                    ("trust", "Trust or untrust the current workspace (on|off)"),
                    ("allow", "Add an allow rule (e.g. command(pytest))"),
                    ("ask", "Add an ask rule"),
                    ("deny", "Add a deny rule"),
                    ("remove", "Remove a rule from allow, ask, or deny"),
                ),
            )
        if lowered.startswith(":agy effort "):
            return self._agy_value_completion_candidates(
                value,
                ":agy effort ",
                (
                    ("auto", "Use the Antigravity CLI default"),
                    ("low", "Use low reasoning effort"),
                    ("medium", "Use medium reasoning effort"),
                    ("high", "Use high reasoning effort"),
                    ("xhigh", "Use extra-high reasoning effort on a supported agy build"),
                    ("max", "Use maximum reasoning effort on a supported agy build"),
                ),
            )
        if lowered.startswith(":agy "):
            return self._agy_subcommand_completion_candidates(value)
        if lowered == ":gemini":
            return [
                PromptCompletionCandidate(
                    value=":gemini",
                    label=":gemini",
                    description="Show the Gemini CLI command catalog",
                    kind="command",
                ),
                *self._gemini_subcommand_completion_candidates(":gemini "),
            ]
        if lowered.startswith(":gemini "):
            return self._gemini_subcommand_completion_candidates(value)
        if lowered == ":grok":
            return [
                PromptCompletionCandidate(
                    value=":grok",
                    label=":grok",
                    description="Show or connect xAI Grok Build (ACP & CLI loop)",
                    kind="command",
                ),
                *self._grok_subcommand_completion_candidates(":grok "),
            ]
        if lowered.startswith(":grok effort "):
            from superqode.vendor_command_help import GROK_EFFORTS

            return self._agy_value_completion_candidates(
                value,
                ":grok effort ",
                tuple((level, "Grok reasoning effort") for level in GROK_EFFORTS),
            )
        if lowered.startswith(":grok "):
            return self._grok_subcommand_completion_candidates(value)
        if lowered == ":tau":
            return [
                PromptCompletionCandidate(
                    value=":tau",
                    label=":tau",
                    description="Show native Hugging Face Tau harness commands",
                    kind="command",
                ),
                *self._tau_subcommand_completion_candidates(":tau "),
            ]
        if lowered.startswith(":tau "):
            return self._tau_subcommand_completion_candidates(value)
        if lowered.startswith(":harness use-all "):
            return self._harness_candidates_after_prefix(
                value, ":harness use-all ", include_all=True
            )
        if lowered.startswith(":harness use "):
            return self._harness_candidates_after_prefix(value, ":harness use ", include_all=False)
        if lowered.startswith(":harness switch "):
            return self._harness_candidates_after_prefix(
                value,
                ":harness switch ",
                include_all=True,
                include_agents=True,
            )
        if lowered.startswith(":harness show "):
            return self._harness_candidates_after_prefix(
                value,
                ":harness show ",
                include_all=True,
                include_agents=True,
            )
        if lowered.startswith(":harness customize "):
            return self._harness_candidates_after_prefix(
                value, ":harness customize ", include_all=True
            )
        if lowered.startswith(":harness "):
            command_candidates = self._static_command_candidates(value)
            harness_candidates = self._harness_candidates_after_prefix(
                value,
                ":harness ",
                include_all=True,
                include_agents=True,
            )
            seen: set[str] = set()
            combined: list[PromptCompletionCandidate] = []
            for candidate in (*command_candidates, *harness_candidates):
                if candidate.value in seen:
                    continue
                seen.add(candidate.value)
                combined.append(candidate)
            return combined
        if lowered.startswith(":connect acp "):
            return self._merge_completion_candidates(
                self._acp_candidates_after_prefix(value),
                self._static_command_candidates(value),
            )
        context_specs = [
            (":mcp connect ", self._mcp_server_completion_candidates),
            (":mcp disconnect ", self._mcp_server_completion_candidates),
            (":mcp reconnect ", self._mcp_server_completion_candidates),
            (":mcp doctor ", self._mcp_server_completion_candidates),
            (":mcp attach ", self._mcp_resource_completion_candidates),
            (":skills info ", self._skill_completion_candidates),
            (":skills search ", self._skill_completion_candidates),
            (":skills optimize ", self._skill_completion_candidates),
            (":skills enable ", self._skill_completion_candidates),
            (":skills disable ", self._all_skill_completion_candidates),
            (":skills remove ", self._all_skill_completion_candidates),
            (":recipe run ", self._recipe_completion_candidates),
            (":recipe info ", self._recipe_completion_candidates),
            (":recipe doctor ", self._recipe_completion_candidates),
            (":recipes run ", self._recipe_completion_candidates),
            (":recipes info ", self._recipe_completion_candidates),
            (":recipes doctor ", self._recipe_completion_candidates),
            (":connect byok ", self._byok_provider_completion_candidates),
            (":connect local ", self._local_provider_completion_candidates),
            (":theme ", self._theme_completion_candidates),
            (":runtime ", self._runtime_completion_candidates),
            (":connect ", self._connect_profile_completion_candidates),
        ]
        for prefix, provider in context_specs:
            if lowered.startswith(prefix):
                source = self._cached_completion_source(provider)
                candidates = self._merge_completion_candidates(
                    self._candidate_after_prefix(value, prefix, source),
                    self._static_command_candidates(value),
                )
                if prefix == ":connect " and candidates:
                    exact = next(
                        (row for row in source if row.value.lower() == lowered[len(prefix) :]), None
                    )
                    if exact:
                        candidates.insert(
                            0,
                            PromptCompletionCandidate(
                                value, exact.label, exact.description, exact.kind
                            ),
                        )
                return candidates

        if lowered.startswith(":attach "):
            return self._merge_completion_candidates(
                self._static_command_candidates(value),
                self._path_candidates_after_prefix(value, ":attach "),
            )
        if lowered.startswith(":prompt "):
            return self._path_candidates_after_prefix(value, ":prompt ", files_only=True)
        if lowered.startswith(":model switch "):
            return self._model_switch_candidates(value, ":model switch ")

        return self._static_command_candidates(value)

    def _agent_slash_completion_candidates(self, value: str) -> list[PromptCompletionCandidate]:
        """Offer live slash commands for the connected Antigravity CLI loop or ACP agent."""
        getter = getattr(self, "_connected_agent_slash_commands", None)
        if not callable(getter):
            return []
        source_tag, commands = getter()
        if not source_tag or not commands:
            return []
        partial = value[1:].lower()
        candidates: list[PromptCompletionCandidate] = []
        for item in commands:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").lstrip("/").strip()
            if not name or not name.lower().startswith(partial):
                continue
            full = f"/{name}"
            if full == value:
                continue
            desc = str(item.get("description") or "").strip()
            hint = ""
            input_spec = item.get("input")
            if isinstance(input_spec, dict) and input_spec.get("hint"):
                hint = str(input_spec["hint"]).strip()
            label = f"/{name} {hint}".strip() if hint else full
            summary = f"[{source_tag}] {desc}" if desc else f"[{source_tag}] Agent slash command"
            candidates.append(
                PromptCompletionCandidate(
                    value=full,
                    label=label,
                    description=summary,
                    kind="agent-slash",
                )
            )
        return candidates

    @staticmethod
    def _merge_completion_candidates(
        *groups: list[PromptCompletionCandidate],
    ) -> list[PromptCompletionCandidate]:
        """Merge contextual and declared command matches without duplicate rows."""
        merged: list[PromptCompletionCandidate] = []
        seen: set[str] = set()
        for group in groups:
            for candidate in group:
                if candidate.value in seen:
                    continue
                seen.add(candidate.value)
                merged.append(candidate)
        return merged

    @staticmethod
    def _acp_completion_candidates() -> list[PromptCompletionCandidate]:
        """Return registry controls and every cached or bundled ACP agent."""
        from superqode.providers.acp_registry import get_cached_acp_catalog

        candidates = [
            PromptCompletionCandidate(
                value="all",
                label="all",
                description="Open the complete official and SuperQode ACP catalog",
                kind="catalog",
            ),
            PromptCompletionCandidate(
                value="enterprise",
                label="enterprise",
                description="Show enterprise ACP agent runtimes",
                kind="catalog",
            ),
            PromptCompletionCandidate(
                value="refresh",
                label="refresh",
                description="Refresh the cached official ACP Registry",
                kind="command",
            ),
        ]
        seen: set[str] = set()
        for agent in get_cached_acp_catalog():
            short_name = str(agent["short_name"])
            if short_name in seen:
                continue
            seen.add(short_name)
            tier = str(agent.get("catalog_tier") or "all")
            candidates.append(
                PromptCompletionCandidate(
                    value=short_name,
                    label=short_name,
                    description=f"{tier} · {agent['name']}",
                    kind="agent",
                )
            )
        return candidates

    @classmethod
    def _acp_candidates_after_prefix(cls, value: str) -> list[PromptCompletionCandidate]:
        """Complete ACP controls first, followed by catalog agents."""
        prefix = ":connect acp "
        partial = value[len(prefix) :].casefold()
        matches: list[PromptCompletionCandidate] = []
        for candidate in cls._acp_completion_candidates():
            if not candidate.label.casefold().startswith(partial):
                continue
            replacement = prefix + candidate.label
            if replacement == value:
                continue
            matches.append(
                PromptCompletionCandidate(
                    value=replacement,
                    label=candidate.label,
                    description=candidate.description,
                    kind=candidate.kind,
                )
            )
        return matches

    @staticmethod
    def _harness_candidates_after_prefix(
        value: str,
        prefix: str,
        *,
        include_all: bool,
        include_agents: bool = False,
    ) -> list[PromptCompletionCandidate]:
        """Complete from the curated or complete catalog without losing group order."""
        try:
            if include_agents:
                from superqode.app.harness_picker import acp_picker_items, harness_picker_items

                entries = harness_picker_items(Path.cwd(), include_all=include_all)
                seen_ids = {entry.id for entry in entries}
                entries.extend(
                    entry
                    for entry in acp_picker_items(include_registry=True)
                    if entry.id not in seen_ids
                )
            else:
                from superqode.harness import list_harnesses, recommended_harnesses

                entries = (
                    list_harnesses(Path.cwd()) if include_all else recommended_harnesses(Path.cwd())
                )
        except Exception:
            return []
        partial = value[len(prefix) :].lower()
        candidates: list[PromptCompletionCandidate] = []
        for entry in entries:
            if not entry.id.lower().startswith(partial):
                continue
            replacement = prefix + entry.id
            if replacement == value:
                continue
            route = f"{entry.provider}/{entry.model} · " if entry.provider and entry.model else ""
            source = "project · " if entry.source == "file" else ""
            kind = (
                entry.kind
                if hasattr(entry, "kind")
                else ("project" if entry.source == "file" else entry.category)
            )
            availability = ""
            if not entry.available:
                setup = entry.issue or "optional dependency is not installed"
                availability = f"needs setup: {setup} · "
            candidates.append(
                PromptCompletionCandidate(
                    value=replacement,
                    label=entry.id,
                    description=f"{availability}{route}{source}{entry.description}",
                    kind=kind,
                )
            )
        return candidates

    @staticmethod
    def _theme_completion_candidates() -> list[PromptCompletionCandidate]:
        """Offer discovery actions alongside installed theme names."""
        from superqode.app.theme_bridge import available_themes

        actions = [
            ("previous", "Restore the previous theme"),
            ("next", "Switch to the next favorite theme"),
            ("customize", "Edit colors and export your own JSON theme"),
            ("browse", "Search and preview the offline community collection"),
            ("import", "Open a JSON file import dialog"),
            ("install", "Open the catalog; install NAME or --all"),
            ("help", "Theme commands and usage"),
            ("list", "List installed themes"),
            ("reload", "Rescan custom theme files"),
            ("check", "Validate a JSON palette file"),
            ("init", "Create an editable JSON palette"),
        ]

        return [
            PromptCompletionCandidate(
                value=name,
                label=name,
                description=description,
                kind="theme",
            )
            for name, description in [*actions, *available_themes()]
        ]

    @staticmethod
    def _should_submit_prompt_without_completion(value: str) -> bool:
        """Return True when Enter should execute the exact command in the prompt."""
        text = value.strip()
        if not text.startswith(("/", ":")):
            return False
        lowered = text.lower()
        if lowered == ":q":
            return False
        if lowered in {
            ":connect acp",
            ":connect byok",
            ":connect local",
            "/connect acp",
            "/connect byok",
            "/connect local",
        }:
            return True
        known = {candidate.lower() for candidate in COMMANDS}
        try:
            from superqode.extensions import load_extension_runtime

            runtime = load_extension_runtime(Path.cwd())
            known.update(f":{name}" for name in runtime.commands)
        except Exception:
            pass
        from superqode.command_registry import COMMAND_ROUTES
        from superqode.project_commands import discover_project_commands

        known.update(":" + name for name in discover_project_commands(Path.cwd(), COMMAND_ROUTES))
        return lowered in known

    def _selected_prompt_completion_value(self) -> str:
        """Return the currently highlighted completion value, if any."""
        if not self._prompt_completion_candidates:
            return ""
        index = max(
            0,
            min(self._prompt_completion_index, len(self._prompt_completion_candidates) - 1),
        )
        return self._prompt_completion_candidates[index].value

    def _prompt_completion_enter_action(self, value: str) -> str:
        """Choose whether Enter accepts a completion or submits the prompt.

        Exact command rows such as ``:connect`` still submit when they are the
        highlighted row. If the user has moved the highlight to a different row
        such as ``:connect acp``, Enter accepts that completion first.
        """
        selected = self._selected_prompt_completion_value()
        if selected and selected != value:
            return "accept"
        if self._should_submit_prompt_without_completion(value):
            return "submit"
        return "accept"

    def _completion_needs_io(self, value: str) -> bool:
        return bool(
            self._MENTION_QUERY_RE.search(value) or _VENDOR_NATIVE_PREFIX.match(value)
        ) or value.lower().startswith(
            (":attach ", ":prompt ", ":skills ", ":recipe ", ":recipes ", ":mcp ", ":grok connect ")
        )

    async def _vendor_native_completions(self, value: str, match: re.Match[str]):
        from superqode.desktop_service.connection_controls import vendor_help
        from superqode.vendor_command_help import command_path

        family = match[1].lower()
        if family == "agy":
            family = "antigravity"
        parent, _, partial = value[match.end() :].rpartition(" ")
        if not re.fullmatch(r"[a-z0-9-]*", partial):
            return []
        try:
            path = command_path(parent.split())
            key = (Path.cwd(), family, tuple(path))
            cache = getattr(self, "_vendor_help_completion_cache", {})
            previous = cache.get(key)
            if previous is not None and monotonic() - previous[0] < 15:
                page = previous[1]
            else:
                route = {"runtime": family + "-cli", "subscription_vendor": family}
                page = await vendor_help(Path.cwd(), route, path)
                if len(cache) >= 32:
                    cache.pop(next(iter(cache)))
                cache[key] = (monotonic(), page)
                self._vendor_help_completion_cache = cache
        except (OSError, ValueError):
            return []
        prefix = value[: len(value) - len(partial)]
        rows = [(row["id"], row["description"]) for row in page["subcommands"]]
        if partial.startswith("-") or not rows:
            rows.extend((flag, "Vendor CLI option") for flag in page.get("flags", []))
        return [
            PromptCompletionCandidate(prefix + name, name, description, kind="command")
            for name, description in rows
            if name.startswith(partial) and name != partial
        ]

    @staticmethod
    def _grok_subcommand_completion_candidates(value: str) -> list[PromptCompletionCandidate]:
        prefix = ":grok "
        partial = value[len(prefix) :].lower()
        subcommands = (
            ("connect", "Connect Grok Build over official ACP (`grok agent stdio`)"),
            (
                "cli",
                "Connect Grok CLI subscription loop (`grok -p --output-format streaming-json`)",
            ),
            ("models", "List and pick Grok subscription models"),
            ("model", "Pick or set a Grok model"),
            ("effort", "Set Grok reasoning effort (low|medium|high|xhigh)"),
            ("permissions", "Read or edit native ~/.grok/config.toml permissions & rules"),
            ("inspect", "Show discovered Grok config, permissions, hooks, and skills"),
            ("doctor", "Diagnose Grok CLI installation and terminal support"),
            ("usage", "Show Grok version, models, skills, and plan usage"),
            ("du", "Show ~/.grok disk usage and worktrees"),
            ("sessions", "List, search, or delete saved Grok sessions"),
            ("mcp", "Manage Grok MCP servers (list|doctor|add|enable|disable|remove)"),
            (
                "plugin",
                "Manage Grok plugins (list|install|uninstall|update|enable|disable|details|validate|marketplace)",
            ),
            ("worktree", "Manage Grok git worktrees (list|show|gc|rm|clean-artifacts)"),
            ("memory", "Clear Grok workspace cross-session memory"),
            ("update", "Update Grok CLI and refresh models"),
            ("status", "Check Grok CLI and local auth readiness"),
            ("login", "Show Grok browser and device-login commands"),
            ("api", "Opt-in SuperQode harness on your Grok CLI session"),
            ("native", "Open Grok CLI directly or browse its `--help` tree"),
            ("help", "Show Grok commands available in SuperQode"),
        )
        return [
            PromptCompletionCandidate(
                value=f"{prefix}{sub}",
                label=sub,
                description=desc,
                kind="grok",
            )
            for sub, desc in subcommands
            if sub.startswith(partial) and f"{prefix}{sub}" != value
        ]

    async def _grok_connect_completions(self, value: str):
        from superqode.desktop_service.connection_controls import cli_output
        from superqode.providers.grok_cli_auth import parse_cli_models_output

        if not (binary := grok_binary()):
            return []
        previous = getattr(self, "_grok_model_completions", None)
        if previous is None or previous[0] != binary or monotonic() - previous[1] >= 30:
            try:
                output = await cli_output(Path.cwd(), [binary, "models"], "grok", timeout=6)
            except (OSError, ValueError):
                return []
            previous = (binary, monotonic(), parse_cli_models_output(output)["models"])
            self._grok_model_completions = previous
        prefix = ":grok connect "
        return self._agy_value_completion_candidates(
            value, prefix, tuple((model, "Grok Build model") for model in previous[2])
        )

    def _cached_completion_source(self, provider):
        # Short-lived, workspace-specific snapshots avoid rereading skill/recipe
        # metadata for every character. Explicit commands still load fresh data.
        cache = getattr(self, "_completion_source_cache", {})
        key = (Path.cwd(), provider)
        now = monotonic()
        previous = cache.get(key)
        if previous is not None and now - previous[0] < 2:
            return previous[1]
        candidates = provider()
        cache[key] = (now, candidates)
        if len(cache) > 32:
            cache.pop(next(iter(cache)))
        self._completion_source_cache = cache
        return candidates

    def _update_prompt_completion_panel(self, value: str) -> None:
        """Keep filesystem completion work away from keyboard handling."""
        self._completion_revision = getattr(self, "_completion_revision", 0) + 1
        revision = self._completion_revision
        self._completion_ready_value = None
        if getattr(self, "_completion_accept_value", None) != value:
            self._completion_accept_value = None
        if self._completion_needs_io(value):
            self._hide_prompt_completion_panel(invalidate=False)
            self._load_prompt_completions(value, revision)
            return
        self._apply_prompt_completions(value, self._prompt_completion_candidates_for(value))

    @work(exclusive=True, group="prompt-completion")
    async def _load_prompt_completions(self, value: str, revision: int) -> None:
        # Debounce filesystem work, and reject results for an obsolete draft.
        await asyncio.sleep(0.05)
        if match := _VENDOR_NATIVE_PREFIX.match(value):
            candidates = await self._vendor_native_completions(value, match)
        elif value.lower().startswith(":grok connect "):
            candidates = await self._grok_connect_completions(value)
        else:
            candidates = await asyncio.to_thread(self._prompt_completion_candidates_for, value)
        if revision != self._completion_revision or not self.is_running:
            return
        try:
            prompt = self.query_one("#prompt-input", SelectionAwareInput)
        except NoMatches:
            return  # Shutdown may remove the composer before a thread returns.
        if prompt.value != value:
            return
        self._apply_prompt_completions(value, candidates)

    def _apply_prompt_completions(self, value: str, candidates) -> None:
        self._completion_ready_value = value
        if not candidates:
            self._completion_accept_value = None
            self._hide_prompt_completion_panel(invalidate=False)
            return
        self._show_prompt_completion_panel(candidates)
        if getattr(self, "_completion_accept_value", None) == value and len(candidates) == 1:
            self._completion_accept_value = None
            self._accept_prompt_completion(self.query_one("#prompt-input", SelectionAwareInput))

    def _show_prompt_completion_panel(self, candidates: list[PromptCompletionCandidate]) -> None:
        # Keep every matching candidate so a command group (notably :codex)
        # does not silently lose entries. The renderer below pages eight rows at
        # a time to retain the compact prompt layout on short terminals.
        self._prompt_completion_candidates = list(candidates)
        self._prompt_completion_index = min(
            self._prompt_completion_index,
            max(0, len(self._prompt_completion_candidates) - 1),
        )
        self._prompt_completion_visible = True
        self._render_prompt_completion_panel()

    def _hide_prompt_completion_panel(self, *, invalidate: bool = True) -> None:
        if invalidate:
            self._completion_revision = getattr(self, "_completion_revision", 0) + 1
            self._completion_accept_value = None
        self._prompt_completion_candidates = []
        self._prompt_completion_index = 0
        self._prompt_completion_visible = False
        try:
            panel = self.query_one("#prompt-completions", Static)
            panel.update("")
            panel.remove_class("visible")
        except Exception:
            pass

    def _render_prompt_completion_panel(self) -> None:
        try:
            panel = self.query_one("#prompt-completions", Static)
        except Exception:
            return
        if not self._prompt_completion_candidates:
            self._hide_prompt_completion_panel()
            return
        total = len(self._prompt_completion_candidates)
        page_size = 9
        selected_index = self._prompt_completion_index
        start = max(0, min(selected_index - page_size // 2, total - page_size))
        end = min(total, start + page_size)
        text = Text()
        text.append("  ◆ COMMANDS", style=f"bold {THEME['purple']}")
        if total > page_size:
            text.append(f"  {start + 1}–{end} of {total}", style=THEME["muted"])
        text.append("   ↑↓ choose   Tab/Enter accept   Esc close\n", style=THEME["dim"])
        for index in range(start, end):
            candidate = self._prompt_completion_candidates[index]
            selected = index == self._prompt_completion_index
            marker = "›" if selected else " "
            label_style = f"bold {THEME['pink']}" if selected else THEME["purple"]
            desc_style = THEME["text"] if selected else THEME["muted"]
            text.append(f"  {marker} ", style=THEME["pink"] if selected else THEME["dim"])
            text.append(f"{candidate.label:<28}", style=label_style)
            if candidate.kind:
                text.append(
                    f"{candidate.kind:<10}",
                    style=f"bold {THEME['orange']}" if selected else THEME["dim"],
                )
            if candidate.description:
                text.append(candidate.description[:80], style=desc_style)
            text.append("\n")
        panel.update(text)
        # Unlike static CSS, these resolve from the live palette selected by
        # ``:theme`` every time the completion menu is rendered.
        # Keep the menu visually continuous with the terminal canvas. Accent
        # text and the border carry the selected theme without introducing a
        # grey or tinted card behind the command list.
        panel.styles.background = "#000000"
        panel.styles.border = ("solid", THEME["purple"])
        panel.add_class("visible")

    def _move_prompt_completion(self, delta: int) -> None:
        if not self._prompt_completion_candidates:
            return
        self._prompt_completion_index = (self._prompt_completion_index + delta) % len(
            self._prompt_completion_candidates
        )
        self._render_prompt_completion_panel()

    def _accept_prompt_completion(self, input_widget: SelectionAwareInput) -> bool:
        if not self._prompt_completion_candidates:
            return False
        index = max(
            0,
            min(self._prompt_completion_index, len(self._prompt_completion_candidates) - 1),
        )
        value = self._prompt_completion_candidates[index].value
        if not value or value == input_widget.value:
            return False
        input_widget.value = value
        input_widget.cursor_position = len(value)
        self._hide_prompt_completion_panel()
        return True

    @staticmethod
    def _first_completion(value: str, candidates: list[str] | tuple[str, ...]) -> str | None:
        lowered = value.lower()
        for candidate in sorted(dict.fromkeys(candidates), key=str.lower):
            if candidate.lower().startswith(lowered) and candidate != value:
                return candidate
        return None

    @staticmethod
    def _complete_after_prefix(
        value: str,
        prefix: str,
        candidates: list[str] | tuple[str, ...] | set[str],
    ) -> str | None:
        partial = value[len(prefix) :]
        for candidate in sorted(dict.fromkeys(candidates), key=str.lower):
            if candidate.lower().startswith(partial.lower()):
                completed = prefix + candidate
                return completed if completed != value else None
        return None

    def _complete_path_after_prefix(
        self,
        value: str,
        prefix: str,
        *,
        files_only: bool = False,
    ) -> str | None:
        partial = value[len(prefix) :]
        completed = self._complete_path_token(partial, files_only=files_only)
        if not completed:
            return None
        suggestion = prefix + completed
        return suggestion if suggestion != value else None

    @staticmethod
    def _complete_path_token(partial: str, *, files_only: bool = False) -> str | None:
        from superqode.app_main import SuperQodeApp

        candidates = SuperQodeApp._path_token_candidates(partial, files_only=files_only)
        return candidates[0][0] if candidates else None

    @staticmethod
    def _command_completion_sort_key(lowered_input: str, command: str) -> tuple[int, str]:
        command_lower = command.lower()
        priority: dict[str, dict[str, int]] = {
            ":": {
                ":connect": 0,
                ":connect local": 1,
                ":connect acp": 2,
                ":connect byok": 3,
                ":connect subscriptions": 4,
                ":exit": 5,
                ":quit": 6,
            },
            ":c": {
                ":connect": 0,
                ":connect local": 1,
                ":connect acp": 2,
                ":connect byok": 3,
                ":connect subscriptions": 4,
                ":clear": 20,
            },
            ":co": {
                ":connect": 0,
                ":connect local": 1,
                ":connect acp": 2,
                ":connect byok": 3,
                ":connect subscriptions": 4,
            },
            ":q": {
                ":quit": 0,
            },
            ":e": {
                ":exit": 0,
            },
        }
        for prefix, scores in priority.items():
            if lowered_input.startswith(prefix):
                return (scores.get(command_lower, 10), command_lower)
        return (10, command_lower)

    @staticmethod
    def _skill_completion_candidates() -> list[PromptCompletionCandidate]:
        try:
            from superqode.skills import load_skills

            return [
                PromptCompletionCandidate(
                    value=skill.name,
                    label=skill.name,
                    description=skill.description,
                    kind="skill",
                )
                for skill in load_skills(Path.cwd()).values()
            ]
        except Exception:
            return []

    @staticmethod
    def _all_skill_completion_candidates() -> list[PromptCompletionCandidate]:
        from superqode.app_main import SuperQodeApp

        loaded = {
            candidate.label: candidate for candidate in SuperQodeApp._skill_completion_candidates()
        }
        skills_root = Path.cwd() / ".agents" / "skills"
        if not skills_root.exists():
            return list(loaded.values())
        for path in sorted(skills_root.rglob("*.md")):
            name = path.parent.name if path.name.upper() == "SKILL.MD" else path.stem
            description = ""
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")[:1000]
            except Exception:
                text = ""
            if text.startswith("---"):
                end = text.find("\n---", 3)
                front = text[:end] if end != -1 else text
                for line in front.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("name:"):
                        name = stripped.split(":", 1)[1].strip().strip('"').strip("'") or name
                    elif stripped.startswith("description:"):
                        description = stripped.split(":", 1)[1].strip()
            loaded.setdefault(
                name,
                PromptCompletionCandidate(
                    value=name,
                    label=name,
                    description=description,
                    kind="skill",
                ),
            )
        return list(loaded.values())

    @staticmethod
    def _provider_completion_candidates(local: bool) -> list[PromptCompletionCandidate]:
        try:
            from superqode.providers.registry import ProviderCategory
            from superqode.providers.dynamic import connect_provider_ids, resolve_provider_def
        except Exception:
            return []
        candidates = []
        for provider_id in connect_provider_ids():
            provider = resolve_provider_def(provider_id)
            if provider is None:
                continue
            is_local = provider.category == ProviderCategory.LOCAL
            if local != is_local:
                continue
            candidates.append(
                PromptCompletionCandidate(
                    value=provider_id,
                    label=provider_id,
                    description=provider.name,
                    kind="provider",
                )
            )
        return candidates

    def _show_completion_summary(self, name: str, summary: dict, log: ConversationLog):
        """Show completion summary when there's no text response."""
        from superqode.widgets.response_changes import (
            render_file_changes_compact,
            render_file_changes_section,
        )

        duration = summary.get("duration", 0)
        tool_count = summary.get("tool_count", 0)
        files_modified = summary.get("files_modified", [])
        files_read = summary.get("files_read", [])
        file_diffs = summary.get("file_diffs", {})  # NEW: Get diff data

        # Only report files this turn actually changed (no ambient git-tree
        # fallback); see _show_final_outcome for the rationale.

        # Disable auto-scroll
        log.auto_scroll = False

        # Clear and show fresh summary
        log.clear()

        t = Text()
        t.append("\n\n")

        # Celebration header
        celebration = "═" * 50
        gradient = ["#22c55e", "#10b981", "#14b8a6", "#06b6d4"]
        for i, char in enumerate(celebration):
            t.append(char, style=gradient[i % len(gradient)])
        t.append("\n")
        t.append("     🎉 ", style="#fbbf24")
        t.append("DONE!", style="bold #22c55e")
        t.append(" 🎉\n", style="#fbbf24")
        for i, char in enumerate(celebration):
            t.append(char, style=gradient[i % len(gradient)])
        t.append("\n\n")

        # Stats
        t.append(f"  ⏱️ Completed in {duration:.1f}s\n", style="#a1a1aa")

        if tool_count > 0:
            t.append(f"  ⚡ {tool_count} tools executed\n", style="#a855f7")

        # NEW: Show file changes with visual indicators
        if files_modified:
            changes_text = render_file_changes_compact(files_modified, file_diffs)
            t.append_text(changes_text)
        elif files_read:
            t.append(f"  📖 {len(files_read)} files analyzed\n", style="#06b6d4")

        t.append("\n", style="")
        log.write(t)

        # Hidden by default: full file panel + inline diffs only in verbose
        # mode; otherwise a single collapsed line (the compact summary above
        # in ``t`` already names the count).
        change_mode = getattr(log, "tool_output_mode", "normal")
        if files_modified and change_mode == "verbose":
            from rich.console import Console
            from io import StringIO
            from superqode.widgets.response_changes import render_inline_file_diffs

            changes_section = render_file_changes_section(files_modified, file_diffs, max_files=10)
            console = Console(file=StringIO(), width=120, legacy_windows=False)
            console.print(changes_section)
            inline_diffs = render_inline_file_diffs(files_modified, file_diffs, max_files=10)
            console.print(inline_diffs)
            log.write(console.file.getvalue())
        elif files_modified:
            self._write_collapsed_changes_line(log, files_modified, file_diffs)

        # NEW: Trigger sidebar auto-navigation if files were modified
        if files_modified:
            self.set_timer(0.2, lambda: self._navigate_to_sidebar_changes(files_modified))

        # Schedule scroll to top with a small delay to ensure content is rendered
        self.set_timer(0.1, lambda: log.scroll_home())
