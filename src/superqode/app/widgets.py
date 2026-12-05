"""
SuperQode App Widgets - All UI widget classes.
"""

from __future__ import annotations

import json
import math
import random
import tempfile
from functools import lru_cache
from time import monotonic
from typing import Any

from pygments import lex
from pygments.lexers import get_lexer_by_name
from pygments.token import Token
from textual.widgets import Static, RichLog
from textual.reactive import reactive
from textual import events
from rich.cells import cell_len
from rich.text import Text

from superqode.app.mixins.clickable_commands import CLICKABLE_COMMANDS, command_link
from rich.panel import Panel
from rich.padding import Padding
from rich.console import Group
from rich.box import ROUNDED, HEAVY

from superqode import __version__
from superqode.rendering.markdown import render_agent_markdown
from superqode.tools.display import extract_tool_command, format_tool_call_compact

from .constants import (
    ASCII_LOGO,
    TAGLINE_PART1,
    TAGLINE_PART2,
    GRADIENT,
    RAINBOW,
    THEME,
    ICONS,
    AGENT_COLORS,
    AGENT_ICONS,
)
from .theme_bridge import active_theme_name, brand_style, theme_display_name


_SHELL_TOOL_MARKERS = ("bash", "shell", "terminal", "exec", "command", "run")
_IN_MEMORY_TOOL_OUTPUT_LIMIT = 64 * 1024
_HISTORICAL_TOOL_OUTPUT_LIMIT = 16 * 1024


def _is_shell_tool(tool_name: str) -> bool:
    return any(marker in str(tool_name).lower() for marker in _SHELL_TOOL_MARKERS)


def summarize_tool_output(tool_name: str, status: str, output: str, mode: str = "normal") -> str:
    """Summarize tool output for clear, collapsed-by-default TUI logs."""
    if not output:
        return ""
    output = str(output).strip()
    if not output:
        return ""

    if mode == "verbose":
        return output

    lines = [line for line in output.splitlines() if line.strip()]
    if mode == "minimal" and status != "error":
        return ""

    tool_lower = tool_name.lower()
    if status == "error":
        return _clip_single_line(lines[0] if lines else output, 240)
    if "repo_search" in tool_lower:
        return _summarize_repo_search(lines)
    if any(name in tool_lower for name in ("grep", "search", "find")):
        if output.lower().startswith("no "):
            return output
        return f"{len(lines)} match{'es' if len(lines) != 1 else ''}"
    if "glob" in tool_lower or "list" in tool_lower:
        if output.lower().startswith("no "):
            return output
        return f"{len(lines)} item{'s' if len(lines) != 1 else ''}"
    if "read" in tool_lower:
        return f"read {len(lines)} line{'s' if len(lines) != 1 else ''}"
    if any(name in tool_lower for name in ("write", "edit", "patch", "insert", "multi_edit")):
        return _clip_single_line(lines[0] if lines else "updated", 160)
    if "bash" in tool_lower or "shell" in tool_lower:
        if not lines:
            return "completed"
        return f"{len(lines)} output line{'s' if len(lines) != 1 else ''}: {_clip_single_line(lines[-1], 120)}"
    return _clip_single_line(lines[0] if lines else output, 160)


def _summarize_repo_search(lines: list[str]) -> str:
    sections = {"Files": 0, "Content": 0, "Symbols": 0}
    current = ""
    for line in lines:
        label = line.rstrip(":")
        if label in sections:
            current = label
            continue
        if current:
            sections[current] += 1
    parts = [f"{name.lower()} {count}" for name, count in sections.items() if count]
    return ", ".join(parts) if parts else "no matches"


def _clip_single_line(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _diff_stats_from_text(diff_text: str) -> tuple[int, int]:
    additions = sum(
        1 for line in diff_text.splitlines() if line.startswith("+") and not line.startswith("+++")
    )
    deletions = sum(
        1 for line in diff_text.splitlines() if line.startswith("-") and not line.startswith("---")
    )
    return additions, deletions


@lru_cache(maxsize=256)
def _syntax_fragments(code: str, language: str) -> tuple[tuple[str, object], ...]:
    """Tokenize short tool previews once; styles are applied from the live theme."""
    try:
        lexer = get_lexer_by_name(language, stripnl=False)
        fragments = tuple((value, token) for token, value in lex(code, lexer) if value)
    except Exception:
        fragments = ((code, Token.Text),)
    # Pygments adds a final newline for snippets; tool rows are single-line.
    if fragments and fragments[-1][0].endswith("\n"):
        value, token = fragments[-1]
        value = value[:-1]
        fragments = fragments[:-1] + (((value, token),) if value else ())
    return fragments


def _tool_preview_language(tool_name: str, arguments: dict[str, Any]) -> str:
    """Choose syntax for a tool preview without guessing or parsing the payload."""
    lower = tool_name.lower()
    if "python" in lower or arguments.get("code") and not _is_shell_tool(lower):
        return "python"
    if _is_shell_tool(lower):
        return "bash"
    return ""


def _format_duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = max(0.0, seconds)
    if seconds < 0.05:
        return "<0.1s"
    if seconds < 10:
        return f"{seconds:.1f}s"
    return f"{seconds:.0f}s"


def _tail_nonempty_lines(text: str, limit: int = 8) -> list[str]:
    lines = [line.rstrip() for line in str(text or "").splitlines() if line.strip()]
    return lines[-limit:]


class GradientLogo(Static):
    """ASCII logo with purple→pink→orange gradient - BIG display."""

    def render(self) -> Text:
        # Split and filter empty lines, but preserve leading whitespace
        lines = [line for line in ASCII_LOGO.split("\n") if line.strip()]
        result = Text()

        for i, line in enumerate(lines):
            color = GRADIENT[i % len(GRADIENT)]
            result.append(line, style=brand_style(color))
            if i < len(lines) - 1:
                result.append("\n")

        return result


class ColorfulStatusBar(Static):
    """Colorful SuperQode status bar - always visible at top with BYOK status."""

    # BYOK status properties
    byok_provider: reactive[str] = reactive("")
    byok_model: reactive[str] = reactive("")
    byok_tokens: reactive[int] = reactive(0)
    byok_usage_known: reactive[bool] = reactive(True)
    byok_cost: reactive[float] = reactive(0.0)
    # Authentication/billing identity is separate from the provider transport.
    # Some subscription plans use the direct-model engine without being BYOK.
    connection_auth: reactive[str] = reactive("")
    context_used: reactive[int] = reactive(0)
    context_window: reactive[int] = reactive(0)
    # Active runtime + model (e.g. self-contained runtimes like codex-sdk). Shown
    # in full (no shortening) so the user can see exactly what's selected.
    active_runtime: reactive[str] = reactive("")
    acp_protocol: reactive[str] = reactive("")
    active_model: reactive[str] = reactive("")
    # Empty on a fresh launch and after a disconnect. `_refresh_harness_panel`
    # can set "core", which `_disconnect_everything` clears again, so "core" and
    # "" both mean "nothing connected" wherever this is read.
    active_harness: reactive[str] = reactive("")
    # Short session title/id shown after resume so the active chat is obvious.
    active_session: reactive[str] = reactive("")
    can_go_back: reactive[bool] = reactive(False)
    sidebar_open: reactive[bool] = reactive(False)
    interaction_mode: reactive[str] = reactive("build")
    approval_mode: reactive[str] = reactive("auto")
    plan_state: reactive[str] = reactive("")
    vim_state: reactive[str] = reactive("off")
    #: Non-empty while a catalogue refresh is in flight, so the first
    #: seconds after launch read as work in progress rather than a stall.
    catalog_state: reactive[str] = reactive("")

    @staticmethod
    def _format_token_count(tokens: int) -> str:
        if tokens >= 1_000_000:
            return f"{tokens / 1_000_000:.1f}M".replace(".0M", "M")
        if tokens >= 1000:
            return f"{tokens / 1000:.1f}K".replace(".0K", "K")
        return str(tokens)

    @staticmethod
    def _truncate_status_value(value: str, limit: int) -> str:
        value = str(value or "")
        if len(value) <= limit:
            return value
        if limit < 8:
            return value[: max(1, limit - 1)] + "…"
        left = (limit - 1) // 2
        right = limit - left - 1
        return f"{value[:left]}…{value[-right:]}"

    def _render_for_width(self, width: int) -> Text:
        """Render navigation and state in one or two bounded header rows."""
        width = max(1, int(width or 120))
        self._theme_hit = None
        self._connection_hit = None
        theme = self._theme_indicator(width)
        wide = width >= 110
        medium = width >= 72
        result = Text()
        # Session state (mode, plan, usage) is collected separately and
        # right-aligned to the far edge, so the important identity/connection
        # info on the left doesn't leave the row looking half-empty on a wide
        # terminal — the two clusters use the full width instead of hugging
        # the left edge.
        right = Text()

        # Input mode changes what keys do. Keep the full, explicit label first
        # in the state cluster, including when Vim is disabled or a harness
        # hides the ordinary task-mode controls.
        vim_state = (self.vim_state or "off").strip().lower()
        vim_color = {
            "off": THEME["muted"],
            "normal": THEME["purple"],
            "insert": THEME["cyan"],
            "command": THEME["gold"],
            "search": THEME["pink"],
        }.get(vim_state, THEME["purple"])
        right.append("VIM ", style=THEME["muted"])
        right.append(vim_state.upper(), style=f"bold {vim_color}")
        vim_width = cell_len(right.plain)
        priority_width = vim_width

        def separator() -> None:
            # The state cluster no longer opens the row, so it only needs a
            # separator between its own parts.
            if result.plain:
                result.append(" │ ", style=THEME["dim"])

        def right_separator() -> None:
            right.append(" │ ", style=THEME["dim"])

        def append_auth(default: str = "") -> None:
            auth_mode = (self.connection_auth or default).strip().lower()
            label = {
                "subscription": "SUBSCRIPTION" if medium else "SUB",
                "subscription requested": "PLAN CHECK" if medium else "PLAN?",
                "agent-managed": "AGENT ACCOUNT" if medium else "ACCOUNT",
                "local": "LOCAL",
                "byok": "BYOK",
            }.get(auth_mode, auth_mode.upper())
            if label:
                color = {
                    "subscription": THEME["purple"],
                    "local": THEME["cyan"],
                    "byok": THEME["warning"],
                }.get(auth_mode, THEME["muted"])
                result.append(f"{label} ", style=f"bold {color}")

        # Compact branded identity, kept in the corner. Version is retained at
        # every width. No OSC-8: terminals underline hyperlinks on hover.
        identity = Text()
        super_colors = ["#a855f7", "#b366f9", "#c177fb", "#cf88fd", "#dd99ff"]
        for i, char in enumerate("Super"):
            color = super_colors[i % len(super_colors)]
            identity.append(char, style=brand_style(color))
        qode_colors = ["#ec4899", "#f472b6", "#f97316", "#fb923c"]
        for i, char in enumerate("Qode"):
            color = qode_colors[i % len(qode_colors)]
            identity.append(char, style=brand_style(color))
        identity.append(f" v{__version__}", style=THEME["muted"])

        # Connection and model are always explicit, including before the user
        # has selected one. Long names compact, but the state never disappears.
        model_limit = 42 if wide else 24 if medium else 15 if width >= 64 else 10
        if self.connection_auth and width < 90:
            model_limit = min(model_limit, max(4, width - 70))
        provider_limit = 24 if medium else 12 if width >= 64 else 8
        conn_start = cell_len(result.plain)
        conn_action = ""
        decision_session = self.active_runtime == "systemone"
        if decision_session:
            conn_action = "disconnect"
            result.append("SystemOne", style=f"bold {THEME['cyan']}")
            result.append(" · ", style=THEME["dim"])
            result.append("Jev", style=f"bold {THEME['purple']}")
        elif self.byok_provider:
            separator()
            conn_start = cell_len(result.plain)
            conn_action = "disconnect"
            result.append("● ", style=THEME["success"])
            append_auth("byok")
            result.append(
                self._truncate_status_value(self.byok_provider, provider_limit),
                style=f"bold {THEME['success']}",
            )
            if self.byok_model:
                result.append(
                    f"/{self._truncate_status_value(self.byok_model, model_limit)}",
                    style=THEME["muted"],
                )
        elif self.active_model:
            separator()
            conn_start = cell_len(result.plain)
            conn_action = "disconnect"
            result.append("● ", style=THEME["success"])
            append_auth()
            result.append(
                self._truncate_status_value(self.active_model, model_limit),
                style=f"bold {THEME['success']}",
            )
        elif self.active_runtime:
            separator()
            conn_start = cell_len(result.plain)
            conn_action = "disconnect"
            result.append("● ", style=THEME["success"])
            append_auth()
            result.append(
                self._truncate_status_value(
                    self.acp_protocol
                    if self.active_runtime == "acp" and self.acp_protocol
                    else self.active_runtime,
                    model_limit,
                ),
                style=f"bold {THEME['success']}",
            )
        else:
            separator()
            conn_start = cell_len(result.plain)
            conn_action = "connect"
            result.append("Model: not connected", style=THEME["muted"])
        conn_end = cell_len(result.plain)
        optional_start: int | None = None

        if not decision_session:
            # A specialized runtime is useful when a model is also named. The
            # default built-in runtime is intentionally omitted as visual noise.
            runtime = (self.active_runtime or "").strip()
            if runtime == "acp" and self.acp_protocol:
                runtime = self.acp_protocol
            if runtime and self.active_model:
                separator()
                result.append("rt ", style=THEME["dim"])
                runtime_limit = 20 if medium else 7
                if self.connection_auth and width < 90:
                    runtime_limit = 8 if medium else 4
                result.append(
                    self._truncate_status_value(runtime, runtime_limit), style=THEME["cyan"]
                )

            harness = (self.active_harness or "").strip()
            if harness:
                if harness.casefold() == "codegem":
                    harness = "CodeGem"
                if optional_start is None:
                    optional_start = cell_len(result.plain)
                separator()
                result.append("harness " if wide else "h ", style=THEME["dim"])
                harness_limit = 18 if wide else 10 if medium else 6
                result.append(
                    self._truncate_status_value(harness, harness_limit),
                    style=f"bold {THEME['purple']}",
                )

            session_label = (self.active_session or "").strip()
            if session_label and medium:
                if optional_start is None:
                    optional_start = cell_len(result.plain)
                separator()
                result.append("sess " if wide else "s ", style=THEME["dim"])
                session_limit = 22 if wide else 14
                result.append(
                    self._truncate_status_value(session_label, session_limit),
                    style=THEME["text"],
                )

            # Interaction mode is always visible, on the right cluster.
            mode = (self.interaction_mode or "").strip().lower()
            if mode:
                mode_label = {"chat": "CHAT", "plan": "PLAN", "build": "BUILD"}.get(
                    mode, mode.upper()
                )
                mode_color = {
                    "chat": THEME["cyan"],
                    "plan": THEME["gold"],
                    "build": THEME["success"],
                }.get(mode, THEME["purple"])
                if right.plain:
                    right_separator()
                right.append(mode_label, style=f"bold {mode_color}")

            approval = (self.approval_mode or "ask").strip().lower()
            approval_color = {
                "ask": THEME["warning"],
                "auto": THEME["success"],
                "deny": THEME["error"],
            }.get(approval, THEME["muted"])
            if right.plain:
                right.append(" │ " if medium else " ", style=THEME["dim"])
            if width >= 140:
                right.append("approval ", style=THEME["muted"])
            right.append(approval.upper(), style=f"bold {approval_color}")
            priority_width = cell_len(right.plain)

            # Usage remains visible whenever known. Figures compact on narrower
            # terminals, while connection/runtime/mode retain priority.
            context_used = self.context_used or self.byok_tokens
            if medium and self.context_window > 0 and context_used > 0:
                pct = min(100, round(100 * context_used / self.context_window))
                if pct < 60:
                    context_color = THEME["success"]
                elif pct < 85:
                    context_color = THEME["gold"]
                else:
                    context_color = THEME["error"]
                if right.plain:
                    right_separator()
                right.append("ctx ", style=THEME["muted"])
                right.append(f"{pct}%", style=context_color)
                if wide:
                    right.append(
                        f" · {self._format_token_count(context_used)}/"
                        f"{self._format_token_count(self.context_window)}",
                        style=THEME["muted"],
                    )
            elif medium and self.byok_tokens > 0:
                if right.plain:
                    right_separator()
                right.append(self._format_token_count(self.byok_tokens), style=THEME["cyan"])
                right.append(" tok", style=THEME["dim"])
            elif medium and not self.byok_usage_known:
                if right.plain:
                    right_separator()
                right.append("tokens unknown", style=THEME["dim"])

            # Launch fires the models.dev and ACP registry refreshes behind the
            # first frame. Saying so costs one chip and turns a quiet couple of
            # seconds into visible progress.
            if self.catalog_state and medium:
                if right.plain:
                    right_separator()
                right.append("⟳ ", style=THEME["cyan"])
                right.append(self.catalog_state.strip(), style=THEME["muted"])

            if self.plan_state:
                state = self.plan_state.strip()
                color = {
                    "ON": THEME["gold"],
                    "pending": THEME["warning"],
                    "active": THEME["cyan"],
                    "approved": THEME["success"],
                    "executing": THEME["success"],
                }.get(state, THEME["purple"])
                if right.plain:
                    right_separator()
                right.append("PLAN", style=f"bold {color}")
                right.append(f" {state}", style=color)

            if self.byok_cost > 0 and medium:
                if right.plain:
                    right_separator()
                cost = (
                    f"${self.byok_cost:.2f}" if self.byok_cost >= 0.01 else f"${self.byok_cost:.3f}"
                )
                right.append(cost, style=THEME["gold"])

        # The way out of a session sits at the far right, where a window
        # control would be: one fixed place, present at every width, and
        # labelled with whichever action is actually available.
        # Any live harness (non-core) / provider / runtime counts — not just ACP.
        harness = (self.active_harness or "").strip().lower()
        has_harness = harness not in ("", "core")
        connected = bool(
            self.byok_provider or self.active_model or self.active_runtime or has_harness
        )
        icon, word, colour, action = (
            ("⏏", "Disconnect", THEME["rose"], "disconnect")
            if connected
            else ("🔌", "Connect", THEME["success"], "connect")
        )
        toolbar_width = sum(
            cell_len(label) + 5 for label in (f"{icon} {word}", "Sidebar", "⚓ Hub", "⏻ Exit")
        ) + (11 if self.can_go_back else 0)
        two_rows = width < (
            cell_len(identity.plain)
            + toolbar_width
            + cell_len(theme.plain)
            + cell_len(result.plain)
            + cell_len(right.plain)
            + (2 if right.plain else 0)
            + 6
        )
        # Sized against the room actually left rather than a width band: the
        # label is what overflows a busy bar, not the terminal being narrow.
        # The assembler always keeps a two column margin, so the buttons have
        # to fit inside that too or the row wraps.
        # Identity is a separate cluster now, so its columns have to come out
        # of the budget too, along with the gap that follows it.
        room = (
            width
            - cell_len(identity.plain)
            - 2
            - cell_len(result.plain)
            - cell_len(right.plain)
            - (3 if right.plain else 0)
            - 2
        )
        if two_rows:
            room = width - cell_len(identity.plain) - 4
        # Connect/disconnect takes the room first. Hub is permanent product
        # navigation rather than a command users have to discover, and Exit
        # remains the final window-style control.
        # Controls lead the row, where a browser puts its toolbar, and the
        # state they act on follows.
        controls = Text()
        control_hits: list[tuple[int, int, str]] = []
        chrome = 5  # "[label ↑]"
        if self.can_go_back:
            for label in ("← Back", "←"):
                if room >= cell_len(label) + chrome:
                    self._append_button(
                        controls,
                        label,
                        THEME["cyan"],
                        "back",
                        separator=False,
                        hits=control_hits,
                    )
                    room -= cell_len(label) + chrome
                    break

        placed = False
        compact_sidebar_cost = cell_len("▣") + chrome
        compact_exit_cost = cell_len("⏻") + chrome
        for label in (f"{icon} {word}", f"{icon} {word[:4]}", icon):
            cost = cell_len(label) + chrome
            if room >= cost + compact_sidebar_cost + compact_exit_cost:
                self._append_button(
                    controls,
                    label,
                    colour,
                    action,
                    separator=False,
                    gap=bool(controls.plain),
                    hits=control_hits,
                )
                room -= cost
                placed = True
                break

        if placed:
            for label in ("Sidebar", "▣"):
                cost = cell_len(label) + chrome
                if room >= cost + compact_exit_cost:
                    self._append_button(
                        controls,
                        label,
                        THEME["pink"] if self.sidebar_open else THEME["cyan"],
                        "sidebar",
                        separator=False,
                        gap=True,
                        hits=control_hits,
                    )
                    room -= cost
                    break
            # Keep enough room for the compact Exit control. On a busy row the
            # Hub label compacts to its icon before Exit disappears.
            for label in ("⚓ Hub", "⚓"):
                cost = cell_len(label) + chrome
                if room >= cost + compact_exit_cost:
                    self._append_button(
                        controls,
                        label,
                        THEME["purple"],
                        "hub",
                        separator=False,
                        gap=True,
                        hits=control_hits,
                    )
                    room -= cost
                    break

        # Never the lone survivor: a row too tight for the session control has
        # no business still offering the one that closes the app.
        if placed:
            for label in ("⏻ Exit", "⏻"):
                if room >= cell_len(label) + chrome:
                    self._append_button(
                        controls,
                        label,
                        THEME["error"],
                        "exit",
                        separator=False,
                        gap=True,
                        hits=control_hits,
                    )
                    break

        def second_row(line: Text) -> Text:
            line.truncate(width, overflow="ellipsis")
            line.append("\n")
            theme.truncate(max(0, width - priority_width - 2), overflow="ellipsis")
            self._append_theme_indicator(line, theme, row=1)
            state_width = max(0, width - cell_len(theme.plain) - 2)
            if state_width:
                line.append("  ")
                state_origin = cell_len(theme.plain) + 2
                state = result.copy()
                # Preserve mode/usage at the right edge while long connection
                # names compact. Both clusters fit without an implicit wrap.
                right_width = min(
                    cell_len(right.plain), state_width, max(priority_width, state_width // 2)
                )
                right.truncate(
                    right_width, overflow="crop" if right_width <= priority_width else "ellipsis"
                )
                connection_width = max(0, state_width - right_width - (2 if right_width else 0))
                full_state_width = cell_len(state.plain)
                if (
                    connection_width < full_state_width
                    and optional_start is not None
                    and optional_start <= connection_width
                ):
                    # Keep the connection identity intact and shorten the
                    # optional harness/session tail first. Truncating the whole
                    # row would turn a complete runtime name into "codex-sd…"
                    # even when only the optional tail needed to go.
                    if connection_width > optional_start:
                        state.truncate(connection_width, overflow="ellipsis")
                    else:
                        state.truncate(optional_start, overflow="crop")
                else:
                    state.truncate(
                        connection_width, overflow="ellipsis" if connection_width else "crop"
                    )
                line.append(state)
                visible_connection_end = min(conn_end, cell_len(state.plain))
                if conn_action and conn_start < visible_connection_end:
                    self._connection_hit = (
                        state_origin + conn_start,
                        state_origin + visible_connection_end,
                        1,
                        conn_action,
                    )
                if right_width:
                    gap = width - cell_len(line.plain.rsplit("\n", 1)[-1]) - right_width
                    line.append(" " * max(0, gap))
                    line.append(right)
            return line

        hits: list[tuple[int, int, str]] = [(0, cell_len(identity.plain), "home")]
        if not controls.plain:
            self._hits = hits
            return second_row(identity)

        # Identity keeps the corner. The controls follow it, still on the left
        # where a browser toolbar sits, and the state right-aligns after them.
        line = Text()
        line.append(identity)
        line.append("  ", style="")
        origin = cell_len(line.plain)
        line.append(controls)
        for start, end, hit in control_hits:
            hits.append((origin + start, origin + end, hit))
        self._hits = hits
        if two_rows:
            return second_row(line)
        if right.plain:
            result.append("  ", style="")
            result.append(right)
        # Measured in cells, not characters: an emoji glyph occupies two
        # columns while len() counts it once, which wrapped the row.
        line.append("  ")
        self._append_theme_indicator(line, theme, row=0)
        gap = width - cell_len(line.plain) - cell_len(result.plain)
        # Padding only when there is room for it. A crowded row is already
        # over the edge; widening it further is the one thing that helps least.
        line.append(" " * gap if gap > 0 else " ", style="")
        result_origin = cell_len(line.plain)
        line.append(result)
        if conn_action:
            hits.append((result_origin + conn_start, result_origin + conn_end, conn_action))
        self._hits = hits
        return line

    def _theme_indicator(self, width: int) -> Text:
        name = theme_display_name(active_theme_name())
        if self.is_mounted:
            selection = getattr(self.app, "_current_theme", "")
            if getattr(self.app, "_theme_previews", []):
                name += " (Preview)"
            elif selection == "auto" or "/" in selection:
                name += " (Auto)"
        name = self._truncate_status_value(name, max(1, width - 9))
        indicator = Text("Theme: ", style=THEME["muted"])
        indicator.append(name, style=f"bold {THEME['text']}")
        indicator.append(" ↑", style=f"bold {THEME['cyan']}")
        indicator.truncate(width, overflow="ellipsis")
        return indicator

    def _append_theme_indicator(self, line: Text, theme: Text, *, row: int) -> None:
        start = cell_len(line.plain.rsplit("\n", 1)[-1])
        line.append(theme)
        self._theme_hit = (start, start + cell_len(theme.plain), row)

    @staticmethod
    def _append_button(
        target: Text,
        label: str,
        colour: str,
        action: str,
        *,
        separator: bool,
        gap: bool = False,
        hits: list[tuple[int, int, str]] | None = None,
    ) -> None:
        """Append a bracketed control.

        Bracketed rather than reverse video: a filled block reads as an alert,
        and this row already uses colour to carry state. An upward arrow marks
        a clickable control. There is no OSC-8 hyperlink: terminals draw their
        own underline on hover for those, which we cannot turn off.
        """
        style = f"bold {colour}"
        chrome = THEME["dim"]
        if separator:
            target.append(" │ ", style=THEME["dim"])
        elif gap:
            target.append(" ", style="")
        start = cell_len(target.plain)
        target.append("[", style=chrome)
        target.append(label, style=style)
        target.append(" ↑", style=style)
        target.append("]", style=chrome)
        if hits is not None:
            hits.append((start, cell_len(target.plain), action))

    def action_at(self, column: int, row: int = 0) -> str:
        """Return the command under a cell column, if any."""
        if hit := getattr(self, "_theme_hit", None):
            start, end, theme_row = hit
            if row == theme_row and start <= column < end:
                return "theme"
        if hit := getattr(self, "_connection_hit", None):
            start, end, connection_row, action = hit
            if row == connection_row and start <= column < end:
                return action
        if row != 0:
            return ""
        for start, end, action in getattr(self, "_hits", ()):
            if start <= column < end:
                return action
        return ""

    def on_click(self, event) -> None:
        """Run the control under the pointer without an OSC-8 hyperlink."""
        column = int(getattr(event, "x", -1))
        row = int(getattr(event, "y", -1))
        try:
            column -= int(self.content_offset.x)
            row -= int(self.content_offset.y)
        except Exception:  # noqa: BLE001 - unmounted tests have no layout
            pass
        action = self.action_at(column, row)
        if not action:
            return
        event.stop()
        prevent = getattr(event, "prevent_default", None)
        if callable(prevent):
            prevent()
        run = getattr(self.app, "_run_clicked_command", None)
        if callable(run):
            run(action)

    def render(self) -> Text:
        result = self._render_for_width(self.content_size.width or 120)
        if (
            self.is_mounted
            and getattr(getattr(self.app, "_appearance", None), "icons", "unicode") == "ascii"
        ):
            from superqode.app.appearance import simple_text

            return simple_text(result)
        return result

    def update_byok_status(
        self,
        provider: str = "",
        model: str = "",
        tokens: int | None = 0,
        cost: float = 0.0,
        context_window: int = 0,
        auth_mode: str = "",
    ):
        """Update direct-model status, including its user-facing auth source."""
        self.byok_provider = provider
        self.byok_model = model
        self.byok_usage_known = tokens is not None
        self.byok_tokens = max(0, int(tokens or 0))
        self.byok_cost = cost
        self.context_used = self.byok_tokens if context_window > 0 else 0
        self.context_window = context_window
        self.connection_auth = auth_mode

    def update_context_usage(self, used: int = 0, size: int = 0) -> None:
        """Update the persistent context meter from an exact runtime payload."""
        self.context_used = max(0, int(used or 0))
        self.context_window = max(0, int(size or 0))


class GradientTagline(Static):
    """Tagline with gradient colors for visual impact."""

    PART1_GRADIENT = ["#06b6d4", "#0ea5e9", "#3b82f6", "#6366f1", "#8b5cf6", "#a855f7"]
    PART2_GRADIENT = ["#fbbf24", "#f59e0b", "#f97316", "#ef4444", "#ec4899"]

    def render(self) -> Text:
        result = Text()
        result.append("🚀 ", style="bold #06b6d4")

        part1 = TAGLINE_PART1
        for i, char in enumerate(part1):
            color_idx = int(i / len(part1) * len(self.PART1_GRADIENT))
            color_idx = min(color_idx, len(self.PART1_GRADIENT) - 1)
            color = self.PART1_GRADIENT[color_idx]
            result.append(char, style=f"bold {color}")

        result.append("  •  ", style="bold #a1a1aa")

        part2 = TAGLINE_PART2
        for i, char in enumerate(part2):
            color_idx = int(i / len(part2) * len(self.PART2_GRADIENT))
            color_idx = min(color_idx, len(self.PART2_GRADIENT) - 1)
            color = self.PART2_GRADIENT[color_idx]
            result.append(char, style=f"bold {color}")

        result.append(" ✨", style="bold #fbbf24")

        return result


class PulseWaveBar(Static):
    """Animated pulse wave bar - unique SuperQode style."""

    frame = reactive(0)
    WAVE_CHARS = "▁▂▃▄▅▆▇█▇▆▅▄▃▂▁"
    PULSE_COLORS = [
        "#7c3aed",
        "#8b5cf6",
        "#a855f7",
        "#c026d3",
        "#d946ef",
        "#ec4899",
        "#f472b6",
        "#fbbf24",
    ]

    def on_mount(self):
        self.auto_refresh = 1 / 20

    def render(self) -> Text:
        width = self.size.width or 80
        t = monotonic()
        result = Text()
        wave_len = len(self.WAVE_CHARS)

        for i in range(width):
            wave_primary = math.sin(t * 2 + i * 0.15) * 0.5
            wave_secondary = math.sin(t * 4 + i * 0.25 + math.pi / 3) * 0.3
            wave_tertiary = math.sin(t * 1.5 + i * 0.08 + math.pi / 2) * 0.2
            combined = (wave_primary + wave_secondary + wave_tertiary + 1.2) / 2.4
            combined = max(0, min(1, combined))
            char_idx = int(combined * (wave_len - 1))
            char = self.WAVE_CHARS[char_idx]
            color_pos = (i / width + t * 0.15) % 1.0
            color_idx = int(color_pos * len(self.PULSE_COLORS)) % len(self.PULSE_COLORS)
            color = self.PULSE_COLORS[color_idx]

            if char in "▅▆▇█":
                result.append(char, style=f"bold {color}")
            elif char in "▃▄":
                result.append(char, style=color)
            else:
                result.append(char, style=f"dim {color}")

        return result


# Alias for backward compatibility
RainbowProgressBar = PulseWaveBar


class ScanningLine(Static):
    """Scanning line that sweeps left-to-right like a radar."""

    is_active = reactive(False)
    needs_approval = reactive(False)

    SCAN_COLORS = ["#a855f7", "#c026d3", "#ec4899", "#f472b6"]
    APPROVAL_COLORS = ["#f59e0b", "#fbbf24", "#f97316", "#ef4444"]

    def on_mount(self):
        self.auto_refresh = 1 / 30

    def render(self) -> Text:
        if not self.is_active:
            return Text("")

        width = self.size.width or 80
        t = monotonic()
        result = Text()

        speed = 0.6 if self.needs_approval else 0.4
        scan_pos = (t * speed) % 1.0
        scan_x = int(scan_pos * width)
        trail_len = 12

        for i in range(width):
            dist = scan_x - i
            if dist < 0:
                dist += width

            if dist == 0:
                result.append("█", style="bold #ffffff")
            elif dist > 0 and dist <= trail_len:
                fade = 1.0 - (dist / trail_len)
                if self.needs_approval:
                    if fade > 0.7:
                        result.append("▓", style="bold #fbbf24")
                    elif fade > 0.4:
                        result.append("▒", style="#f59e0b")
                    elif fade > 0.2:
                        result.append("░", style="#f97316")
                    else:
                        result.append("░", style="#7c2d12")
                else:
                    if fade > 0.7:
                        result.append("▓", style="bold #ec4899")
                    elif fade > 0.4:
                        result.append("▒", style="#c026d3")
                    elif fade > 0.2:
                        result.append("░", style="#a855f7")
                    else:
                        result.append("░", style="#4a1a6b")
            else:
                if self.needs_approval:
                    bg_color = "#2a1a00" if int(t * 4) % 2 == 0 else "#1a1a1a"
                    result.append("─", style=bg_color)
                else:
                    result.append("─", style="#1a1a1a")

        return result


class TopScanningLine(Static):
    """Top scanning line - flowing wave animation."""

    is_active = reactive(False)
    needs_approval = reactive(False)
    WAVE_COLORS = ["#3b82f6", "#6366f1", "#8b5cf6", "#a855f7", "#c026d3", "#ec4899"]
    PRIMARY_WAVE_SPEED = 0.9
    SECONDARY_WAVE_SPEED = 1.4
    COLOR_DRIFT_SPEED = 0.04

    def on_mount(self):
        self.auto_refresh = 1 / 12 if self.is_active else None

    def watch_is_active(self, active: bool) -> None:
        if self.is_mounted:
            self.auto_refresh = 1 / 12 if active else None
        self.refresh()

    def render(self) -> Text:
        if not self.is_active:
            if self.has_class("visible"):
                return Text("─" * (self.size.width or 80), style="dim #7c3aed")
            return Text("")

        width = self.size.width or 80
        t = monotonic()
        result = Text()

        for i in range(width):
            wave1 = math.sin(t * self.PRIMARY_WAVE_SPEED + i * 0.2) * 0.4
            wave2 = math.sin(t * self.SECONDARY_WAVE_SPEED + i * 0.15 + 1.5) * 0.3
            combined = (wave1 + wave2 + 1) / 2
            combined = max(0, min(1, combined))

            if combined > 0.8:
                char = "█"
            elif combined > 0.6:
                char = "▓"
            elif combined > 0.4:
                char = "▒"
            elif combined > 0.2:
                char = "░"
            else:
                char = "─"

            color_pos = (i / width + t * self.COLOR_DRIFT_SPEED) % 1.0
            color_idx = int(color_pos * len(self.WAVE_COLORS)) % len(self.WAVE_COLORS)
            color = self.WAVE_COLORS[color_idx]

            if char in "█▓":
                result.append(char, style=f"bold {color}")
            elif char == "▒":
                result.append(char, style=color)
            else:
                result.append(char, style=f"dim {color}")

        return result


class BottomScanningLine(Static):
    """Branded bottom radar sweep shown only while the agent is working."""

    is_active = reactive(False)
    needs_approval = reactive(False)
    SWEEP_CYCLES_PER_SECOND = 0.2

    def on_mount(self) -> None:
        self.auto_refresh = 1 / 12 if self.is_active else None

    def watch_is_active(self, active: bool) -> None:
        # No idle timer: the animation costs nothing between agent turns.
        if self.is_mounted:
            self.auto_refresh = 1 / 12 if active else None
        self.refresh()

    def render(self) -> Text:
        if not self.is_active:
            if self.has_class("visible"):
                return Text("─" * (self.size.width or 80), style="dim #7c3aed")
            return Text("")

        width = self.size.width or 80
        t = monotonic()
        result = Text()

        sweep_pos = (t * self.SWEEP_CYCLES_PER_SECOND) % 1.0
        sweep_x = int(sweep_pos * width)

        for i in range(width):
            dist = abs(i - sweep_x)

            if dist == 0:
                result.append("█", style="bold #ffffff")
            elif dist <= 3:
                fade = 1.0 - (dist / 3.0)
                if fade > 0.7:
                    result.append("▓", style="bold #ec4899")
                elif fade > 0.4:
                    result.append("▒", style="#c026d3")
                elif fade > 0.2:
                    result.append("░", style="#a855f7")
                else:
                    result.append("░", style="#4a1a6b")
            elif dist <= 8:
                fade = 1.0 - ((dist - 3) / 5.0)
                if fade > 0.7:
                    result.append("▓", style="bold #ec4899")
                elif fade > 0.4:
                    result.append("▒", style="#c026d3")
                elif fade > 0.2:
                    result.append("░", style="#a855f7")
                else:
                    result.append("░", style="#4a1a6b")
            else:
                result.append("─", style="#1a1a1a")

        return result


# Aliases for compatibility
ProgressChase = ScanningLine
SparkleTrail = ScanningLine
ThinkingWave = ScanningLine


class StreamingThinkingIndicator(Static):
    """Animated thinking indicator for streaming."""

    is_active = reactive(False)
    # When set, adds a concrete live detail beside the rotating phrase,
    # for example "Working… (step 2)".
    status = reactive("")
    SPINNER_FRAMES = ["◌", "◔", "◑", "◕"]
    SPINNER_FRAMES_PER_SECOND = 1.0
    PHRASE_SECONDS = 7.0

    THINKING_PHRASES = [
        "🧠 Thinking",
        "💭 Considering the request",
        "🔍 Reviewing the context",
        "🧩 Connecting the details",
        "⚙️ Evaluating approaches",
        "💡 Forming a solution",
        "🔬 Checking the reasoning",
        "✨ Refining the response",
    ]

    def on_mount(self):
        self.auto_refresh = 1 / 2 if self.is_active else None

    def watch_is_active(self, active: bool) -> None:
        if self.is_mounted:
            reduced = getattr(getattr(self.app, "_appearance", None), "motion", "full") == "reduced"
            self.auto_refresh = 1 / 2 if active and not reduced else None
        self.refresh()

    def begin(self) -> None:
        """Begin a fresh phase, without restarting one already in progress."""
        if self.is_active:
            return
        phrases = list(self.THINKING_PHRASES[1:])
        random.shuffle(phrases)
        shuffled = (self.THINKING_PHRASES[0], *phrases)
        previous = getattr(self, "_phrase_order", ())
        if shuffled == previous and len(phrases) > 1:
            phrases.append(phrases.pop(0))
            shuffled = (self.THINKING_PHRASES[0], *phrases)
        self._phrase_order = shuffled
        self._animation_started_at = monotonic()
        self.is_active = True
        self.refresh()

    def end(self) -> None:
        """End the current thinking phase and reset its animation clock."""
        self.is_active = False
        self.status = ""
        self._animation_started_at = None
        self.refresh()

    def render(self) -> Text:
        if not self.is_active:
            return Text("")

        now = monotonic()
        started_at = getattr(self, "_animation_started_at", None)
        if started_at is None:
            started_at = now
            self._animation_started_at = started_at
        phrase_order = getattr(self, "_phrase_order", ())
        if not phrase_order:
            phrases = list(self.THINKING_PHRASES[1:])
            random.shuffle(phrases)
            phrase_order = (self.THINKING_PHRASES[0], *phrases)
            self._phrase_order = phrase_order
        elapsed = max(0.0, now - started_at)
        result = Text()

        spinner_idx = int(elapsed * self.SPINNER_FRAMES_PER_SECOND) % len(self.SPINNER_FRAMES)
        color = "#a855f7"

        reduced = (
            self.is_mounted
            and getattr(getattr(self.app, "_appearance", None), "motion", "full") == "reduced"
        )
        simple = (
            self.is_mounted
            and getattr(getattr(self.app, "_appearance", None), "icons", "unicode") == "ascii"
        )
        spinner = "*" if simple else ("●" if reduced else self.SPINNER_FRAMES[spinner_idx])

        # Every phase begins with "Thinking", then moves through calm progress
        # language slowly enough to be readable rather than feeling rushed.
        phrase_idx = 0 if reduced else int(elapsed / self.PHRASE_SECONDS) % len(phrase_order)
        phrase = phrase_order[phrase_idx]
        if simple:
            phrase = "Thinking"

        result.append(f"  {spinner} ", style=f"bold {color}")
        result.append(phrase, style=f"bold {color}")
        result.append(f"  {elapsed:.0f}s", style="#71717a")

        # When the agent loop has a concrete live status (e.g. "📄 Read foo.py…"
        # or "Working… (step 2)") show it as a secondary detail beside the
        # cycling phrase. Generic "thinking" statuses are skipped since the
        # phrase already conveys that.
        status = (self.status or "").strip()
        try:
            app = self.app
            if getattr(app, "_awaiting_agent_question", False):
                status = "Awaiting your answer"
            elif getattr(app, "_permission_pending", False):
                status = "Awaiting approval"
            else:
                log = app.query_one("#log", ConversationLog)
                active = getattr(log, "_active_tool_start_times", [])
                if active:
                    current = active[-1]
                    operation = (
                        current.get("command")
                        or current.get("path")
                        or current.get("name")
                        or "tool"
                    )
                    status = "Executing · " + " ".join(str(operation).split())
                elif not status or status.startswith("Working"):
                    status = "Waiting for response"
        except Exception:
            pass
        if status and "thinking" not in status.lower():
            result.append("  ·  ", style="#71717a")
            result.append(status, style="#a1a1aa")

        result.append("   ", style="")
        if self.is_mounted and self.size.width:
            result.truncate(self.size.width, overflow="ellipsis")
        return result


class ModeBadge(Static):
    """Shows current mode with rich styling and connection info."""

    mode = reactive("home")
    role = reactive("")
    agent = reactive("")
    model = reactive("")
    provider = reactive("")
    execution_mode = reactive("")
    approval_mode = reactive("auto")

    def render(self) -> Text:
        from superqode.app.appearance import appearance_text

        t = Text()

        if self.execution_mode == "pure":
            t.append(" 🧪 ", style=f"bold {THEME['pink']}")
            t.append("PURE", style=f"bold {THEME['pink']} reverse")
            t.append(" • ", style=THEME["muted"])

            if self.provider:
                t.append(f"{self.provider.upper()}", style=f"bold {THEME['cyan']}")

            if self.model:
                t.append("  ", style="")
                t.append(f"📊 {self.model}", style=THEME["muted"])

            return appearance_text(self, t)

        if self.agent:
            color = AGENT_COLORS.get(self.agent, THEME["purple"])
            icon = AGENT_ICONS.get(self.agent, "🤖")

            if self.execution_mode == "acp":
                t.append(" 🔗 ", style=f"bold {THEME['cyan']}")
                t.append("ACP", style=f"bold {THEME['cyan']} reverse")
                t.append(" • ", style=THEME["muted"])
            elif self.execution_mode == "prime-rpc":
                t.append(" 🐍 ", style=f"bold {THEME['success']}")
                t.append("PY RPC", style=f"bold {THEME['success']} reverse")
                t.append(" • ", style=THEME["muted"])
            elif self.execution_mode == "byok":
                t.append(" ⚡ ", style=f"bold {THEME['success']}")
                t.append("BYOK", style=f"bold {THEME['success']} reverse")
                t.append(" • ", style=THEME["muted"])
            elif self.execution_mode == "subscription":
                t.append(" ◆ ", style=f"bold {THEME['purple']}")
                t.append("SUBSCRIPTION", style=f"bold {THEME['purple']} reverse")
                t.append(" • ", style=THEME["muted"])

            t.append(f"{icon} ", style=f"bold {color}")
            t.append(self.agent.upper(), style=f"bold {color}")

            if self.model:
                t.append("  ", style="")
                t.append(f"📊 {self.model}", style=THEME["muted"])
            if self.provider:
                t.append("  ", style="")
                t.append(f"☁️ {self.provider}", style=THEME["dim"])

            mode_icons = {"auto": "🟢", "ask": "🟡", "deny": "🔴"}
            mode_colors = {
                "auto": THEME["success"],
                "ask": THEME["warning"],
                "deny": THEME["error"],
            }
            approval_icon = mode_icons.get(self.approval_mode, "🟡")
            approval_color = mode_colors.get(self.approval_mode, THEME["warning"])
            t.append("  ", style="")
            t.append(f"{approval_icon}", style=approval_color)

        elif self.role:
            mode_styles = {
                "qa": (ICONS["qa"], THEME["orange"], "🧪"),
            }
            icon, color, emoji = mode_styles.get(self.mode, (ICONS["home"], THEME["purple"], "🏠"))

            if self.execution_mode == "acp":
                t.append(" 🔗 ", style=f"bold {THEME['cyan']}")
                t.append("ACP", style=f"bold {THEME['cyan']} reverse")
                t.append(" • ", style=THEME["muted"])
            elif self.execution_mode == "byok":
                t.append(" ⚡ ", style=f"bold {THEME['success']}")
                t.append("BYOK", style=f"bold {THEME['success']} reverse")
                t.append(" • ", style=THEME["muted"])
            elif self.execution_mode == "subscription":
                t.append(" ◆ ", style=f"bold {THEME['purple']}")
                t.append("SUBSCRIPTION", style=f"bold {THEME['purple']} reverse")
                t.append(" • ", style=THEME["muted"])

            t.append(f"{emoji} ", style=f"bold {color}")
            t.append(f"{self.mode.upper()}", style=f"bold {color}")
            t.append(" › ", style=THEME["muted"])
            t.append(self.role, style=f"bold {color}")

            if self.model:
                t.append("  ", style="")
                t.append(f"📊 {self.model}", style=THEME["dim"])

            mode_icons = {"auto": "🟢", "ask": "🟡", "deny": "🔴"}
            mode_colors = {
                "auto": THEME["success"],
                "ask": THEME["warning"],
                "deny": THEME["error"],
            }
            approval_icon = mode_icons.get(self.approval_mode, "🟡")
            approval_color = mode_colors.get(self.approval_mode, THEME["warning"])
            t.append("  ", style="")
            t.append(f"{approval_icon}", style=approval_color)
        else:
            # Product identity already lives in the persistent status header.
            # An empty home badge avoids repeating it above the prompt while
            # preserving this widget for useful agent/role connection state.
            return Text("")

        return appearance_text(self, t)


class HintsBar(Static):
    """Persistent shortcuts for the primary terminal workflows."""

    approval_mode = reactive("auto")
    connected = reactive(False)
    is_working = reactive(False)

    def render(self) -> Text:
        from superqode.app.appearance import appearance_text

        t = Text()

        # t.append("\n", style="")

        if self.is_working:
            t.append("Esc", style="bold #fbbf24")
            t.append(" Cancel", style=THEME["text"])
            t.append("  •  ", style=THEME["dim"])
            t.append("↓ Output streaming below", style=f"bold {THEME['cyan']}")
            t.append("  •  ", style=THEME["dim"])
            t.append("Alt+A", style="bold #38bdf8")
            t.append(" Agent Screen", style=THEME["text"])
            return appearance_text(self, t)

        # Before connecting, the only thing that matters is connecting. Once a
        # session is running, the bar becomes what to do with it: evaluating,
        # optimising and memory have no entry point anywhere else in the TUI.
        if self.connected:
            hints = [
                ("🤖", ":agent", THEME["purple"]),
                ("⏏", ":disconnect", THEME["pink"]),
                ("◈", ":harness", THEME["link"]),
                ("🧠", ":memory", THEME["link"]),
                ("📊", ":eval", THEME["link"]),
                ("⚡", ":skills", THEME["link"]),
                ("⚓", ":hub", THEME["link"]),
                ("?", ":help", THEME["link"]),
            ]
        else:
            hints = [
                ("🔌", ":connect", THEME["pink"]),
                ("◇", ":free", THEME["success"]),
                ("⚓", ":theme", THEME["link"]),
                ("🧭", ":systemone", THEME["cyan"]),
                ("🏠", ":home", THEME["link"]),
                ("?", ":help", THEME["link"]),
            ]

        # Trimmed from the right when the terminal is narrow: the leading
        # entries are the session controls, the trailing ones are where to go
        # next, and a wrapped bar costs a row of the transcript.
        width = self.size.width or 0
        if width:
            while len(hints) > 2:
                needed = sum(cell_len(f"{icon} {hint} ↑") for icon, hint, _ in hints)
                needed += 5 * (len(hints) - 1)
                if needed <= width:
                    break
                del hints[-2]

        for i, (icon, hint, color) in enumerate(hints):
            if i > 0:
                t.append("  •  ", style=THEME["dim"])
            style = color
            if hint.lstrip(":") in CLICKABLE_COMMANDS:
                style = f"{color} {command_link(hint.lstrip(':'))}"
            t.append(f"{icon} ", style=style)
            t.append(hint, style=style)
            if hint.lstrip(":") in CLICKABLE_COMMANDS:
                t.append(" ↑", style=style)

        return appearance_text(self, t)


class SelectableTextArea(Static):
    """A text area that allows mouse selection and copying.

    Used as a popup overlay when user wants to select/copy text.
    """

    DEFAULT_CSS = """
    SelectableTextArea {
        background: #0a0a0a;
        border: round #7c3aed;
        padding: 1 2;
        width: 80%;
        height: 80%;
        layer: overlay;
    }

    SelectableTextArea .title {
        text-align: center;
        color: #a855f7;
        text-style: bold;
        margin-bottom: 1;
    }

    SelectableTextArea .hint {
        text-align: center;
        color: #a1a1aa;
        margin-top: 1;
    }
    """

    def __init__(self, content: str, title: str = "Response", **kwargs):
        super().__init__(**kwargs)
        self._content = content
        self._title = title

    def render(self) -> Text:
        t = Text()
        t.append(f"📋 {self._title}\n", style=f"bold {THEME['purple']}")
        t.append("─" * 40 + "\n\n", style=THEME["border"])
        t.append(self._content, style=THEME["text"])
        t.append("\n\n" + "─" * 40 + "\n", style=THEME["border"])
        t.append(
            "Hold Shift + drag to select • Ctrl+C to copy • Escape to close", style=THEME["muted"]
        )
        return t


class NewOutputIndicator(Static):
    """Clickable transcript-follow control shown while the viewport is locked."""

    def set_unread(self, count: int, *, anchored: bool = False) -> None:
        count = max(0, int(count))
        if count:
            unit = "line" if count == 1 else "lines"
            self.update(f"↓ {count} new {unit}  ·  Ctrl+End to follow")
            self.add_class("visible")
        elif anchored:
            self.update("↓ Latest  ·  Ctrl+End")
            self.add_class("visible")
        else:
            self.update("")
            self.remove_class("visible")

    def on_click(self, event: events.Click) -> None:
        """Return to the live tail without moving focus away from the composer."""
        try:
            log = self.app.query_one("#log", ConversationLog)
        except Exception:
            return
        event.stop()
        event.prevent_default()
        log.resume_follow()


class ConversationLog(RichLog):
    """Chat log with styled messages and rich formatting.

    Text Selection:
    - Drag with the mouse to select — selection is copied to the clipboard
      automatically (no command needed). Works on responses, commands,
      outputs, and errors alike — styled rows still select as plain text.
    - :copy command | output | code | response | error | transcript — exact
      raw text to the clipboard (no truncation, no markdown mangling).
    - :select <same targets> — open the full raw text in a selectable view
      (use for long outputs: the transcript only renders a summary/tail,
      so mouse-drag can't reach the full text there).
    - Shift+drag for the terminal's native selection (fallback for terminals
      where clipboard access is blocked).
    """

    DEFAULT_CSS = """
    ConversationLog {
        scrollbar-gutter: stable;
        background: #000000;
        width: 100%;
        padding: 0;
        margin: 0;
    }
    """

    SEARCH_HIGHLIGHT_STYLE = "bold #111827 on #facc15"

    def set_search_highlight(self, query: str) -> None:
        self._search_highlight_query = (query or "").strip()
        try:
            self.refresh()
        except Exception:
            pass

    @staticmethod
    def _style_strip_span(strip, start: int, end: int, style):
        from rich.segment import Segment
        from textual.strip import Strip

        if end <= start:
            return strip
        start = max(0, min(start, strip.cell_length))
        end = max(start, min(end, strip.cell_length))
        if end <= start:
            return strip
        selected = strip.crop(start, end)
        selected = Strip(
            [
                Segment(
                    segment.text,
                    (segment.style or style) + style,
                    segment.control,
                )
                for segment in selected
            ],
            selected.cell_length,
        )
        return Strip.join(
            [
                strip.crop(0, start),
                selected,
                strip.crop(end, strip.cell_length),
            ]
        )

    @classmethod
    def _highlight_query_in_strip(cls, strip, query: str):
        from rich.style import Style

        query = (query or "").strip()
        if not query:
            return strip
        line = strip.text
        lowered_line = line.lower()
        lowered_query = query.lower()
        if not lowered_query:
            return strip

        spans: list[tuple[int, int]] = []
        start = 0
        while True:
            index = lowered_line.find(lowered_query, start)
            if index < 0:
                break
            spans.append((index, index + len(query)))
            start = index + max(1, len(query))
        if not spans:
            return strip

        highlight_style = Style.parse(f"bold {THEME['search_text']} on {THEME['search_bg']}")
        for start, end in reversed(spans):
            strip = cls._style_strip_span(strip, start, end, highlight_style)
        return strip

    def render_line(self, y):
        """Render a line, tagging each segment with its content ``offset``.

        Mouse text-selection in Textual only *starts* if the segment under the
        cursor carries a ``style.meta["offset"]`` (content cell, row) — that's
        how the compositor maps a screen cell back to a position in the widget's
        content. ``RichLog`` blits cached strips without that meta, so
        ``get_widget_and_offset_at`` returns ``None`` and no selection is ever
        created (the conversation looked completely unselectable, regardless of
        which connector produced the output). We re-tag each rendered segment
        here. The row we emit (``scroll_y + y``) is the index into ``self.lines``,
        which is exactly what :meth:`get_selection` extracts from — so selection
        start/extract stay consistent.
        """
        strip = super().render_line(y)
        from superqode.app.theme_bridge import recolor_strip

        strip = recolor_strip(strip)
        try:
            from rich.segment import Segment
            from rich.style import Style
            from textual.strip import Strip

            row = self.scroll_offset[1] + y
            col = 0
            segments = []
            for seg in strip:
                base = seg.style or Style()
                segments.append(
                    Segment(
                        seg.text,
                        base + Style.from_meta({"offset": (col, row)}),
                        seg.control,
                    )
                )
                col += seg.cell_length
            strip = Strip(segments, strip.cell_length)

            strip = self._highlight_query_in_strip(
                strip,
                getattr(self, "_search_highlight_query", ""),
            )

            selection = self.text_selection
            span = selection.get_span(row) if selection is not None else None
            if span is not None:
                start, end = span
                end = strip.cell_length if end == -1 else end
                if end < start:
                    start, end = end, start
                start = max(0, min(start, strip.cell_length))
                end = max(start, min(end, strip.cell_length))
                if end > start:
                    selection_style = Style.parse(
                        f"bold {THEME['selected_text']} on {THEME['selected_bg']}"
                    )
                    strip = self._style_strip_span(strip, start, end, selection_style)
            return strip
        except Exception:
            # Never let selection tagging break rendering.
            return strip

    def get_selection(self, selection):
        """Extract the text under a mouse selection.

        ``RichLog`` renders to a ``RichVisual`` (not plain ``Text``/``Content``),
        so the base ``Widget.get_selection`` returns ``None`` — meaning mouse
        drag-select produces no copyable text. We override it to extract from the
        widget's own rendered line strips (the exact visual grid the selection
        offsets index into), so dragging the mouse over the conversation yields
        real text that the app then copies to the clipboard. Paired with
        :meth:`render_line`, which makes the selection start in the first place.
        """
        lines = getattr(self, "lines", None)
        if not lines:
            return None
        try:
            selected_lines: list[str] = []
            for row, strip in enumerate(lines):
                span = selection.get_span(row)
                if span is None:
                    continue

                start, end = span
                end = strip.cell_length if end == -1 else end
                if end < start:
                    start, end = end, start

                selected_lines.append(strip.crop(start, end).text)
        except Exception:
            return None

        if not selected_lines:
            return None
        return "\n".join(selected_lines), "\n"

    def __init__(self, *args, **kwargs):
        # Remove any width-related kwargs that might limit display
        kwargs.pop("max_width", None)
        kwargs.pop("width", None)
        # Styled terminal strips are much larger than the recorded plain
        # messages. Bound the live display; copy/export still use _messages.
        kwargs.setdefault("max_lines", 3000)
        super().__init__(*args, **kwargs)
        # Track messages for copy functionality
        self._messages: list[tuple[str, str, str]] = []  # (role, text, agent_name)
        self._last_response: str = ""
        self._last_error: str = ""  # Track last error for easy copy
        self._search_highlight_query: str = ""
        # Track thinking and tool calls for agent sessions
        self._thinking_lines: list[str] = []
        self._tool_calls: list[dict] = []
        # Session-wide record of completed tool runs (never reset per turn) so
        # :timeline / :tools reflect the whole conversation, not just this turn.
        self._session_tool_calls: list[dict] = []
        self._last_tool_output: str = ""
        self._last_tool_output_spool = None
        self._streaming_response: str = ""
        self._streaming_notice_shown: bool = False
        self._answer_header_shown: bool = False
        self._active_response_agent: str = "Assistant"
        self._rendered_response_text: str = ""
        self._response_start_y: int | None = None
        self._response_end_y: int | None = None
        self._pending_response_reveal_token: object | None = None
        # Viewport state is independent from RichLog.auto_scroll. Pickers and
        # one-shot reveal cards also toggle auto_scroll, while this state tracks
        # the user's lasting intent during streamed output.
        self._viewport_mode: str = "following"
        self._unread_output_lines: int = 0
        # Characters of `_streaming_response` already rendered as finished
        # markdown during progressive streaming (block-wise live rendering).
        self._streamed_offset: int = 0
        self._last_thinking_key: str = ""
        self._last_thinking_at: float = 0.0
        self._active_tool_start_times: list[dict[str, Any]] = []
        # Initial verbosity respects ``SUPERQODE_LOG_VERBOSITY`` so a
        # user who runs ``SUPERQODE_LOG_VERBOSITY=verbose superqode`` or
        # passes ``--verbose`` sees full tool output from the first
        # tool call, not just after they run ``:log verbose`` mid-
        # session. Unknown values silently fall back to ``normal``.
        import os as _os

        _initial_mode = (_os.environ.get("SUPERQODE_LOG_VERBOSITY") or "").strip().lower()
        if _initial_mode in ("min", "minimum"):
            _initial_mode = "minimal"
        elif _initial_mode in ("full", "debug"):
            _initial_mode = "verbose"
        elif _initial_mode in ("default",):
            _initial_mode = "normal"
        if _initial_mode not in ("minimal", "normal", "verbose"):
            _initial_mode = "normal"
        self.tool_output_mode: str = _initial_mode
        # Force console width to None (unlimited) immediately after init
        self._force_unlimited_width = True

    def on_mount(self) -> None:
        """Configure console width when widget is mounted."""
        super().on_mount()
        # Override Rich's internal console width to use full available width
        # RichLog uses an internal Console that might have a default width limit
        # Try multiple possible attribute names for the internal console
        self._update_console_width()
        # Also try to set it after a small delay to ensure it's applied
        self.set_timer(0.1, self._update_console_width)

    def _update_console_width(self) -> None:
        """Update the internal Rich console width - FORCE UNLIMITED (NO CHARACTER LIMITS)."""
        # Get actual terminal width - use a very large value to prevent truncation
        import shutil

        try:
            terminal_width = shutil.get_terminal_size().columns
            # Use terminal width * 2 to ensure no truncation, minimum 200
            target_width = max(terminal_width * 2, 200) if terminal_width > 0 else 500
        except Exception:
            target_width = 500  # Large fallback

        # Set console width on all possible console attributes
        console_attrs = [
            "_console",
            "console",
            "_rich_console",
            "rich_console",
            "_log_console",
            "log_console",
        ]

        for attr in console_attrs:
            try:
                if hasattr(self, attr):
                    console = getattr(self, attr)
                    if console and hasattr(console, "width"):
                        console.width = target_width
                        if hasattr(console, "legacy_width"):
                            console.legacy_width = target_width
                        if hasattr(console, "max_width"):
                            console.max_width = target_width
                        # Also set soft_wrap to True for natural wrapping
                        if hasattr(console, "soft_wrap"):
                            console.soft_wrap = True
            except Exception:
                continue

        # Also try to access console through various internal attributes
        internal_attrs = ["_renderable", "_log", "_buffer", "_output"]
        for attr in internal_attrs:
            try:
                if hasattr(self, attr):
                    obj = getattr(self, attr)
                    if hasattr(obj, "_console"):
                        obj._console.width = target_width
                    if hasattr(obj, "console"):
                        obj.console.width = target_width
            except Exception:
                continue

        # Try to access through __dict__ to find any console-like objects
        try:
            for key, value in self.__dict__.items():
                if "console" in key.lower() and hasattr(value, "width"):
                    value.width = target_width
        except Exception:
            pass

    def on_resize(self, event) -> None:
        """Update console width when widget is resized."""
        super().on_resize(event)
        # Update console width when widget size changes
        self._update_console_width()

    def add_user(self, text: str):
        # A submitted prompt starts a new turn, so deliberately return to the
        # live transcript tail even if the previous answer was being reviewed.
        self.resume_follow()
        self._messages.append(("user", text, ""))
        # A stable two-level turn shape is easier to scan than an inline
        # ``You <prompt>`` prefix once the transcript contains tools and status
        # output. Keep it minimal: identity line, then a purple input rail.
        # Keep full message evidence above; only its on-screen representation
        # is bounded so sending a folded paste cannot freeze the transcript.
        display_text = str(text)[:8000]
        display_lines = (display_text.strip() or "(empty)").splitlines() or ["(empty)"]
        clipped = len(str(text)) > 8000 or len(display_lines) > 80
        lines = display_lines[:80]
        if clipped:
            lines.append("[Display limited; full message retained in session history]")
        question = Text()
        question.append("  › ", style=f"bold {THEME['purple']}")
        question.append("YOU", style=f"bold {THEME['purple']}")
        question.append("\n")
        for index, line in enumerate(lines):
            question.append("    ")
            question.append("│ ", style=f"bold {THEME['purple']}")
            question.append(line, style=THEME["text"])
            if index < len(lines) - 1:
                question.append("\n")
        self.write(Padding(question, (0, 0, 1, 0)))
        try:
            self.scroll_end(animate=False)
            self.call_after_refresh(self.scroll_end, animate=False)
        except Exception:
            pass

    def add_agent(self, text: str, agent: str = "Agent"):
        color = AGENT_COLORS.get(agent.lower(), THEME["purple"])
        icon = AGENT_ICONS.get(agent.lower(), "🤖")
        panel = Panel(
            render_agent_markdown(text),
            title=f"[bold {color}]{icon} {agent} Agent[/]",
            border_style=color,
            box=ROUNDED,
            padding=(0, 1),
            width=None,  # Use full available width
        )
        self._record_final_response(text, agent=agent, role="agent")
        self.write(panel)

    def add_assistant(self, text: str, agent: str = "Assistant"):
        """Alias for add_agent - used by TUI for assistant responses."""
        self.add_agent(text, agent)

    def write(self, *args, **kwargs):
        """Keep wrapping, viewport anchors and the bounded display in sync."""
        # A tall feedback card is deliberately anchored at its heading. Resume
        # normal transcript following when the *next* piece of output arrives,
        # rather than immediately jumping this card to its bottom edge.
        if (
            getattr(self, "_feedback_anchor_active", False)
            and not getattr(self, "_writing_feedback", False)
            and self._viewport_mode == "completion_anchored"
        ):
            self._feedback_anchor_active = False
            self._set_viewport_mode("following")

        user_locked = self._viewport_mode == "user_locked"
        if user_locked:
            # Callers historically toggle auto_scroll for their own temporary
            # layouts. A manual reading lock must take precedence over all of
            # those writes until the user explicitly follows again.
            self.auto_scroll = False
        lines_before = len(self.lines)
        start_line_before = self._start_line
        scroll_before = self.scroll_y

        # Ensure console width is updated before writing
        self._update_console_width()

        # Process args to ensure Text objects have proper overflow handling
        processed_args = []
        for arg in args:
            if isinstance(arg, Text):
                # Ensure Text uses fold overflow for natural wrapping
                if not hasattr(arg, "overflow") or arg.overflow != "fold":
                    arg.overflow = "fold"
            processed_args.append(arg)

        result = super().write(*processed_args, **kwargs)
        from superqode.app.theme_bridge import bind_strip

        removed = self._start_line - start_line_before
        for key in ("_response_start_y", "_response_end_y"):
            value = getattr(self, key, None)
            if value is not None and removed:
                setattr(self, key, max(0, value - removed))
        first_new = max(0, lines_before - removed)
        self.lines[first_new:] = [bind_strip(strip) for strip in self.lines[first_new:]]
        if user_locked:
            self.auto_scroll = False
            self._unread_output_lines += max(1, len(self.lines) - lines_before + removed)
            if removed:
                self.scroll_to(y=max(0, scroll_before - removed), animate=False, force=True)
            self._sync_unread_indicator()
        return result

    def scroll_end(self, *, immediate: bool = False, **kwargs) -> None:
        """A queued tail scroll must respect a subsequent manual reading lock."""

        def scroll_if_unlocked() -> None:
            if getattr(self, "_viewport_mode", "following") != "user_locked":
                super(ConversationLog, self).scroll_end(immediate=True, **kwargs)

        if immediate:
            scroll_if_unlocked()
        else:
            self.call_after_refresh(scroll_if_unlocked)

    @property
    def viewport_mode(self) -> str:
        """Current transcript-follow policy (useful to status UI and tests)."""
        return self._viewport_mode

    @property
    def unread_output_lines(self) -> int:
        return self._unread_output_lines

    def validate_auto_scroll(self, value: bool) -> bool:
        """Keep explicit reading positions authoritative over legacy assignments."""
        if value and getattr(self, "_viewport_mode", "following") in {
            "user_locked",
            "completion_anchored",
        }:
            return False
        return value

    def _set_viewport_mode(self, mode: str) -> None:
        self._viewport_mode = mode
        self.auto_scroll = mode == "following"
        if mode == "user_locked":
            self._pending_response_reveal_token = None
            self._feedback_anchor_active = False
        if mode == "following":
            self._feedback_anchor_active = False
            self._unread_output_lines = 0
        self._sync_unread_indicator()

    def _sync_unread_indicator(self) -> None:
        if not self.is_mounted:
            return
        try:
            indicator = self.app.query_one("#new-output-indicator", NewOutputIndicator)
        except Exception:
            return
        count = self._unread_output_lines if self._viewport_mode == "user_locked" else 0
        indicator.set_unread(count, anchored=self._viewport_mode == "completion_anchored")

    def lock_viewport(self) -> None:
        """Freeze the viewport because the user chose to inspect older output."""
        self._pending_response_reveal_token = None
        self._feedback_anchor_active = False
        self._viewport_mode = "user_locked"
        self.auto_scroll = False
        self._sync_unread_indicator()

    def resume_follow(self) -> None:
        """Return to the transcript tail and clear the unread-output counter."""
        self._pending_response_reveal_token = None
        self._set_viewport_mode("following")
        try:
            self.scroll_end(animate=False)
        except Exception:
            pass

    def resume_follow_if_at_end(self) -> None:
        """Resume after downward navigation reaches the live transcript tail."""
        if self.scroll_y >= self.max_scroll_y:
            self.resume_follow()

    def _on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        super()._on_mouse_scroll_up(event)
        self.lock_viewport()

    def _on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        super()._on_mouse_scroll_down(event)
        self.lock_viewport()
        try:
            self.call_after_refresh(self._settle_mouse_scroll_down)
        except Exception:
            pass

    def _settle_mouse_scroll_down(self) -> None:
        if self.scroll_y >= self.max_scroll_y:
            self.resume_follow()
        elif self._viewport_mode == "user_locked":
            self.auto_scroll = False

    def write_feedback(self, content: Text):
        """Write feedback (errors, guidance panels) and make sure it is seen.

        Two failure modes this guards against:

        1. Pickers disable ``auto_scroll`` while managing the viewport; a
           feedback line written afterwards landed invisibly below the fold
           (selecting "Grok subscription" without a `grok login` looked like a
           dead Enter key).
        2. ``scroll_end`` tail-anchors: a panel taller than the viewport (the
           "API Key Required" block on a short terminal) showed only its last
           lines, hiding the heading that says what happened.

        So: suspend follow-scroll while writing, then anchor the viewport to
        the *start* of this block after Textual has laid it out. ``scroll_to``
        clamps to the max scroll, so a short block near the end behaves exactly
        like ``scroll_end`` while a tall block stays readable top-down.
        """
        if self._viewport_mode == "user_locked":
            self.write(content, scroll_end=False)
            return

        start_y = len(self.lines)
        start_line_before = self._start_line
        first_line = next((line.strip() for line in content.plain.splitlines() if line.strip()), "")
        marker_start = next(
            (index for index, character in enumerate(first_line) if character.isalnum()), 0
        )
        marker = " ".join(first_line[marker_start:].split())[:48]
        self.auto_scroll = False
        self._writing_feedback = True
        try:
            self.write(content, scroll_end=False)
            start_y = max(0, start_y - (self._start_line - start_line_before))
        finally:
            self._writing_feedback = False
        self._feedback_anchor_active = True
        self._viewport_mode = "completion_anchored"

        def reveal() -> None:
            if not self._feedback_anchor_active or self._viewport_mode == "user_locked":
                return
            anchor_y = start_y
            if marker:
                for index in range(len(self.lines) - 1, -1, -1):
                    rendered = " ".join(self.lines[index].text.split())
                    if marker in rendered:
                        anchor_y = index
                        break
            try:
                self.scroll_to(y=anchor_y, animate=False)
            except Exception:
                self.scroll_end(animate=False)

        # Move immediately when layout is already current, then repeat after
        # refresh for newly wrapped lines and short-terminal geometry.
        reveal()
        try:
            self.call_after_refresh(reveal)
        except Exception:
            pass
        if self.is_attached:
            try:
                self.call_later(reveal)
                self.set_timer(0.05, reveal)
            except Exception:
                pass

    # Backwards-compatible internal alias.
    _write_feedback = write_feedback

    def add_system(self, text: str):
        self._messages.append(("system", text, ""))
        self._write_feedback(Text(f"  ✨ {text}", style=f"italic {THEME['muted']}"))

    def add_error(self, text: str):
        self._messages.append(("error", text, ""))
        self._last_error = text  # Track for easy copy
        # Keep only a bounded diagnostic tail. Export redacts before clipping.
        self._diagnostic_errors = [*getattr(self, "_diagnostic_errors", []), str(text)][-10:]

        # Try to display with rich markup support
        try:
            self._write_feedback(Text(f"  ❌ {text}", markup=True))
        except Exception:
            # Fallback to plain text
            self._write_feedback(Text(f"  ❌ {text}", style=THEME["error"]))

    def add_success(self, text: str):
        self._messages.append(("success", text, ""))
        self._write_feedback(Text(f"  ✅ {text}", style=THEME["success"]))

    def add_info(self, text: str):
        self._messages.append(("info", text, ""))
        self._write_feedback(Text(f"  ℹ️ {text}", style=THEME["cyan"]))

    def add_meta(self, text: str, icon: str = "·", *, center: bool = False):
        """Dim SuperQode transcript chrome line (mode, commands, etc.).

        Deliberately quieter than ``add_info`` so SuperQode's own status output
        recedes and the agent's response stands out. Same feedback-write path,
        rendered in the subtle ``dim`` tone with a small glyph.
        """
        self._messages.append(("meta", text, ""))
        line = f"  {icon} {text}"
        if center:
            # Padded rather than justified: this write path takes a Text, and
            # Text.justify does not centre a single unwrapped line.
            width = getattr(self.content_size, "width", 0) or self.size.width or 0
            if width > len(line):
                line = " " * ((width - len(line.strip())) // 2) + line.strip()
        self._write_feedback(Text(line, style=THEME["dim"]))

    def add_install_output(self, text: str, *, heartbeat: bool = False) -> None:
        """Follow live installer output even after a picker froze scrolling."""
        icon = "◈" if heartbeat else "│"
        self._messages.append(("shell", text, ""))
        self._feedback_anchor_active = False
        if self._viewport_mode != "user_locked":
            self._set_viewport_mode("following")
        self.write(Text(f"  {icon} {text}", style=THEME["dim"]))
        if self._viewport_mode == "following":
            self.scroll_end(animate=False)

    def add_warning(self, text: str):
        self._messages.append(("warning", text, ""))
        self._write_feedback(Text(f"  ⚠️ {text}", style=THEME["warning"]))

    def add_shell(self, cmd: str, output: str, ok: bool = True):
        """Add shell command output to the log."""
        self._messages.append(("shell", f"{cmd}\n{output}", ""))
        status_icon = "⚡" if ok else "💥"
        status_style = THEME["success"] if ok else THEME["error"]

        # Format command and output with distinct styling
        content = Text.assemble(
            (f"  {status_icon} ", status_style),
            (f"Terminal", f"bold {THEME['cyan']}"),
            (": ", THEME["muted"]),
            (f"{cmd}\n", f"bold {THEME['text']}"),
            (output, THEME["text"] if ok else THEME["error"]),
        )
        self._write_feedback(content)

    def get_last_response(self) -> str:
        """Get the last agent response text for copying."""
        return self._last_response

    def get_last_error(self) -> str:
        """Get the last error text for copying."""
        return self._last_error

    def get_last_message(self, role: str = None) -> str:
        """Get the last message, optionally filtered by role."""
        if not self._messages:
            return ""
        if role:
            for msg_role, text, _ in reversed(self._messages):
                if msg_role == role:
                    return text
            return ""
        return self._messages[-1][1]

    def get_last_command(self) -> str:
        """Raw shell command from the most recent tool run (exact paste)."""
        if getattr(self, "_last_command", ""):
            return self._last_command
        for call in reversed(getattr(self, "_session_tool_calls", [])):
            if call.get("command"):
                return str(call["command"])
            args = call.get("arguments") or {}
            if isinstance(args, dict) and args.get("command"):
                return str(args["command"])
        return ""

    def get_last_tool_output(self) -> str:
        """Raw output of the most recent tool run (exact paste)."""
        spool = getattr(self, "_last_tool_output_spool", None)
        if spool is not None:
            try:
                spool.seek(0)
                return spool.read()
            except (OSError, ValueError):
                pass
        if getattr(self, "_last_tool_output", ""):
            return self._last_tool_output
        for call in reversed(getattr(self, "_session_tool_calls", [])):
            if call.get("output"):
                return str(call["output"])
        return ""

    def _store_last_tool_output(self, output: str) -> None:
        """Keep the latest output exact, spilling large values out of RAM."""
        self._close_last_tool_output_spool()
        output = str(output)
        if len(output) <= _IN_MEMORY_TOOL_OUTPUT_LIMIT:
            self._last_tool_output = output
            return
        spool = tempfile.SpooledTemporaryFile(
            max_size=_IN_MEMORY_TOOL_OUTPUT_LIMIT,
            mode="w+t",
            encoding="utf-8",
            newline="",
        )
        spool.write(output)
        spool.seek(0)
        self._last_tool_output = ""
        self._last_tool_output_spool = spool

    def _close_last_tool_output_spool(self) -> None:
        spool = getattr(self, "_last_tool_output_spool", None)
        if spool is not None:
            try:
                spool.close()
            except OSError:
                pass
        self._last_tool_output_spool = None

    def on_unmount(self) -> None:
        """Release any disk-backed output as soon as the transcript unmounts."""
        self._close_last_tool_output_spool()

    @staticmethod
    def _historical_tool_output(output: str) -> str:
        """Bound run history while the exact latest output remains copyable."""
        output = str(output or "")
        if len(output) <= _HISTORICAL_TOOL_OUTPUT_LIMIT:
            return output
        omitted = len(output) - _HISTORICAL_TOOL_OUTPUT_LIMIT
        return f"{output[:_HISTORICAL_TOOL_OUTPUT_LIMIT]}\n… {omitted:,} characters omitted"

    def get_last_code_block(self) -> str:
        """Last fenced code block from the last agent response (paste-ready)."""
        import re

        text = self._last_response or ""
        matches = list(re.finditer(r"```[^\r\n]*\r?\n(.*?)```", text, re.DOTALL))
        if matches:
            return matches[-1].group(1).strip()
        return ""

    def get_all_text(self) -> str:
        """Get all messages as plain text for export."""
        lines = []
        for role, text, agent in self._messages:
            if role == "user":
                lines.append(f"You: {text}")
            elif role == "agent":
                lines.append(f"{agent or 'Agent'}: {text}")
            elif role == "system":
                lines.append(f"System: {text}")
            elif role == "error":
                lines.append(f"Error: {text}")
            elif role == "success":
                lines.append(f"Success: {text}")
            elif role == "info":
                lines.append(f"Info: {text}")
        # Transcript paste must include what ran — otherwise copied logs
        # show answers without the commands that produced them.
        for call in getattr(self, "_session_tool_calls", []):
            args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            name = self._format_tool_label(str(call.get("name") or "tool"), args)
            detail = self._format_tool_detail(
                str(call.get("name") or "tool"), args, max_length=1000
            )
            status = str(call.get("status") or "unknown")
            lines.append(f"Tool [{status}] {name}: {detail}".rstrip())
            if call.get("output"):
                lines.append(str(call["output"]))
        return "\n\n".join(lines)

    def format_session_timeline(self) -> str:
        """Return a replay-style timeline of messages and tool runs."""
        tool_runs = getattr(self, "_session_tool_calls", [])
        lines = [
            "SuperQode Session Timeline",
            "=" * 26,
            "",
            f"Messages: {len(self._messages)}   Tool runs: {len(tool_runs)}",
            "",
        ]
        if not self._messages and not tool_runs:
            lines.append("No session activity recorded yet.")
            return "\n".join(lines)

        if self._messages:
            lines.extend(["Conversation", "------------"])
            for index, (role, text, agent) in enumerate(self._messages, 1):
                label = role.title()
                if role == "agent" and agent:
                    label = f"{agent}"
                preview = " ".join(str(text).split())
                if len(preview) > 220:
                    preview = preview[:217].rstrip() + "..."
                lines.append(f"{index:>2}. {label}: {preview}")
            lines.append("")

        if tool_runs:
            lines.extend(["Tool Runs", "---------"])
            for index, call in enumerate(tool_runs, 1):
                status = str(call.get("status") or "unknown")
                args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
                name = self._format_tool_label(str(call.get("name") or "tool"), args)
                detail = self._format_tool_detail(
                    str(call.get("name") or "tool"), args, max_length=88
                )
                duration = _format_duration(call.get("duration"))
                diff = " diff" if call.get("diff_text") else ""
                duration_suffix = f" {duration}" if duration else ""
                lines.append(
                    f"{index:>2}. {status:<7} {name:<14} {detail}{duration_suffix}{diff}".rstrip()
                )
            lines.extend(["", "Use :tools recent or :tools <number> for full tool drilldown."])

        return "\n".join(lines).strip()

    def copy_to_clipboard(self, text: str = None) -> bool:
        """Copy text to clipboard. Returns True if successful."""
        try:
            import pyperclip

            content = text if text is not None else self._last_response
            if content:
                pyperclip.copy(content)
                return True
        except ImportError:
            # pyperclip not available, try platform-specific
            try:
                import subprocess
                import sys

                content = text if text is not None else self._last_response
                if not content:
                    return False
                if sys.platform == "darwin":
                    subprocess.run(["pbcopy"], input=content.encode(), check=True)
                    return True
                elif sys.platform.startswith("linux"):
                    subprocess.run(
                        ["xclip", "-selection", "clipboard"], input=content.encode(), check=True
                    )
                    return True
                elif sys.platform == "win32":
                    subprocess.run(["clip"], input=content.encode(), check=True)
                    return True
            except Exception:
                pass
        except Exception:
            pass
        return False

    def add_tool_approval_needed(self, tool_name: str, description: str = ""):
        """Display a prominent inline notification that tool approval is needed."""
        self.write(
            Panel(
                Text.assemble(
                    ("⚠️ ACTION REQUIRED\n\n", f"bold {THEME['warning']}"),
                    ("Tool: ", THEME["muted"]),
                    (f"{tool_name}\n", f"bold {THEME['cyan']}"),
                    (f"{description}\n\n" if description else "\n", THEME["text"]),
                    ("↑ ", f"bold {THEME['warning']}"),
                    ("Type in prompt box above: ", THEME["text"]),
                    ("y", f"bold {THEME['success']}"),
                    (" to approve, ", THEME["muted"]),
                    ("n", f"bold {THEME['error']}"),
                    (" to reject", THEME["muted"]),
                ),
                title=f"[bold {THEME['warning']}]🔔 Tool Approval Needed[/]",
                border_style=THEME["warning"],
                box=HEAVY,
                padding=(1, 2),
            )
        )

    # =========================================================================
    # ENHANCED STREAMING OUTPUT METHODS
    # These methods provide better display for agent thinking and responses
    # Compatible with BYOK, ACP, and Local modes
    # =========================================================================

    def start_agent_session(
        self,
        agent_name: str,
        model_name: str = "",
        mode: str = "acp",
        approval_mode: str = "ask",
    ):
        """
        Start a new agent output session without repeating connection chrome.

        Args:
            agent_name: Name of the agent (e.g., "OpenCode", "Claude")
            model_name: Model being used (e.g., "gpt-4o", "claude-sonnet")
            mode: Connection mode ("acp", "byok", "local")
            approval_mode: Approval mode ("auto", "ask", "deny")
        """
        # Reset streaming state
        self._streaming_response = ""
        self._streaming_notice_shown = False
        self._streamed_offset = 0
        self._markdown_scan_offset = 0
        self._markdown_scan_fences = 0
        self._markdown_scan_safe = 0
        self._answer_header_shown = False
        self._active_response_agent = agent_name or "Assistant"
        self._rendered_response_text = ""
        self._response_start_y = None
        self._response_end_y = None
        self._pending_response_reveal_token = None
        self._streaming_thinking = ""
        self._thinking_lines = []
        self._tool_calls = []
        self._last_thinking_key = ""
        self._last_thinking_at = 0.0
        self._active_tool_start_times = []
        self._update_active_tool_status()
        self._session_start_time = None

        try:
            from time import monotonic

            self._session_start_time = monotonic()
        except Exception:
            pass

        # Model, transport, and approval state already live in the persistent
        # status/prompt chrome. Repeating them here on every turn pushes the
        # actual answer down and makes connection setup appear not to have
        # disappeared. The live thinking indicator communicates that work has
        # started; the transcript begins with the answer/tool activity itself.

    def _write_answer_header(self, agent: str = "Assistant") -> None:
        """Render the stable pink ``AGENT · model`` turn identity."""
        if self._answer_header_shown:
            return
        self._answer_header_shown = True
        self._response_start_y = len(self.lines)
        marker = THEME["pink"]
        label = str(agent) or "Agent"
        header = Text()
        header.append("\n  ")
        header.append("◆ ", style=f"bold {marker}")
        header.append("AGENT", style=f"bold {marker}")
        header.append(" · ", style=THEME["dim"])
        header.append(label, style=f"bold {THEME['text']}")
        header.append("  ", style="")
        header.append("─" * 12, style=THEME["border_active"])
        header.append("\n", style="")
        self.write(header)

    def _render_answer_block(self, block: str):
        """Render one assistant markdown block in its own answer column.

        A small left indent groups the response into a single visual column,
        set apart from the flush-left status/chrome lines. Left padding is
        width-safe: Rich reflows code panels and tables within the remaining
        width. Shared by the streaming and final-commit paths so both match.
        """
        from superqode.rendering.systemone import render_systemone_json

        decision = render_systemone_json(block, THEME)
        return Padding(
            decision if decision is not None else render_agent_markdown(block), (0, 0, 0, 4)
        )

    def add_thinking(self, text: str, category: str = "general"):
        """
        Add a thinking/reasoning line (always visible).

        This method ALWAYS shows thinking regardless of show_thinking_logs setting
        because it's explicitly called for important agent reasoning.

        Args:
            text: The thinking text to display
            category: Category for icon selection (planning, analyzing, etc.)
        """
        if not text or not text.strip():
            return
        text = " ".join(str(text).split())
        if not text:
            return
        if self._is_protocol_noise(text):
            return

        now = monotonic()
        key = text.lower()
        if key == self._last_thinking_key and now - self._last_thinking_at < 2.0:
            return
        self._last_thinking_key = key
        self._last_thinking_at = now

        # Follow live work unless the user is inspecting older transcript.
        if self._viewport_mode != "user_locked":
            self.auto_scroll = True

        # Store for later copy
        self._thinking_lines.append(text)

        # Category icons and colors
        category_styles = {
            "planning": ("📋", "#f472b6"),
            "analyzing": ("🔬", "#c084fc"),
            "deciding": ("🤔", "#fbbf24"),
            "searching": ("🔍", "#60a5fa"),
            "reading": ("📖", "#34d399"),
            "writing": ("✏️", "#818cf8"),
            "debugging": ("🐛", "#ef4444"),
            "executing": ("⚡", "#fb923c"),
            "verifying": ("✅", "#22c55e"),
            "testing": ("🧪", "#a78bfa"),
            "refactoring": ("🔧", "#9ca3af"),
            "discovery": ("🔭", "#06b6d4"),
            "thinking": ("🧠", "#e879f9"),
            "notifying": ("🔔", "#facc15"),
            "general": ("💭", "#94a3b8"),
        }

        icon, color = category_styles.get(category.lower(), category_styles["general"])

        # Auto-detect category from text if not specified (or is general)
        if category == "general":
            text_lower = text.lower()
            if any(w in text_lower for w in ["test", "pytest", "expect", "assertion"]):
                icon, color = category_styles["testing"]
            elif any(w in text_lower for w in ["run", "execute", "command", "bash", "shell"]):
                icon, color = category_styles["executing"]
            elif any(w in text_lower for w in ["verify", "confirm", "check", "validation"]):
                icon, color = category_styles["verifying"]
            elif any(w in text_lower for w in ["debug", "error", "fix", "bug", "traceback"]):
                icon, color = category_styles["debugging"]
            elif any(w in text_lower for w in ["plan", "step", "approach", "todo"]):
                icon, color = category_styles["planning"]
            elif any(w in text_lower for w in ["search", "find", "look", "grep", "glob"]):
                icon, color = category_styles["searching"]
            elif any(w in text_lower for w in ["read", "file", "content", "cat"]):
                icon, color = category_styles["reading"]
            elif any(w in text_lower for w in ["write", "create", "add", "edit", "save"]):
                icon, color = category_styles["writing"]
            elif any(w in text_lower for w in ["discover", "list", "explore", "scan"]):
                icon, color = category_styles["discovery"]
            elif any(w in text_lower for w in ["think", "reason", "ponder", "analyze"]):
                icon, color = category_styles["thinking"]
            elif any(w in text_lower for w in ["info", "note", "alert", "notice"]):
                icon, color = category_styles["notifying"]
            else:
                icon, color = category_styles["general"]

        # Display thinking line
        line = Text()
        line.append(f"  {icon} ", style=f"bold {color}")
        line.append(text, style=f"italic {THEME['muted']}")
        line.append("\n")
        self.write(line)

    def _is_protocol_noise(self, text: str) -> bool:
        """Suppress raw protocol chatter from compact thinking logs."""
        stripped = text.strip()
        lowered = stripped.lower()
        protocol_markers = (
            '"jsonrpc"',
            '"method"',
            '"params"',
            "session/update",
            "session/did",
            "terminal/output",
            "raw event",
        )
        if any(marker in lowered for marker in protocol_markers):
            return True
        if len(stripped) > 200 and stripped[:1] in ("{", "["):
            return True
        return False

    def add_response_chunk(self, text: str):
        """
        Add a chunk of response text (for streaming).

        Accumulates chunks and displays them intelligently to avoid word-per-line display.
        Highlights code blocks in real-time.

        Args:
            text: The response chunk to add
        """
        if not text:
            return

        self._streaming_response += text
        try:
            indicator = self.app.query_one("#streaming-thinking", StreamingThinkingIndicator)
            indicator.status = "Receiving response"
        except Exception:
            pass
        if self._viewport_mode != "user_locked":
            self.auto_scroll = True
        self._write_answer_header(getattr(self, "_active_response_agent", "Assistant"))

        # The animated TUI indicator already shows live generation state.
        # RichLog is append-only, so a textual "generating response" line would
        # remain in the transcript after the final answer. Keep the transcript
        # clean and only render actual response content here.
        self._streaming_notice_shown = True

        # Progressive markdown: flush completed blocks as they stabilize so the
        # user sees formatted output live instead of waiting for the full
        # response. RichLog is append-only, so we only render text up to the
        # last safe paragraph boundary and keep the in-progress tail buffered.
        flush_len = self._incremental_markdown_split() - self._streamed_offset
        if flush_len > 0:
            flushed = self._streaming_response[
                self._streamed_offset : self._streamed_offset + flush_len
            ]
            block = flushed.strip("\n")
            self._streamed_offset += flush_len
            if block:
                self._rendered_response_text += flushed
                self.write(self._render_answer_block(block))

    def set_response_snapshot(self, text: str) -> None:
        """Apply an ACP message replacement while retaining interleaved tool rows."""
        previous = getattr(self, "_streaming_response", "")
        strips = getattr(self, "_acp_response_strips", [])
        if not text.startswith(previous):
            obsolete = {id(strip) for strip in strips}
            self.lines = [strip for strip in self.lines if id(strip) not in obsolete]
            self._line_cache.clear()
            from textual.geometry import Size

            self.virtual_size = Size(self._widest_line_width, len(self.lines))
            agent = getattr(self, "_active_response_agent", "Assistant")
            self.reset_response_stream(agent)
            strips = []
            previous = ""
            self.refresh(layout=True)
        before = len(self.lines)
        self.add_response_chunk(text[len(previous) :])
        strips.extend(self.lines[before:])
        self._acp_response_strips = strips

    def set_acp_entity_snapshot(self, key: tuple, text: str) -> None:
        """Replace a child message or display entity without replaying its old rows."""
        entities = getattr(self, "_acp_entity_rows", {})
        previous, strips, recorded = entities.get(key, (None, [], None))
        if text == previous:
            return
        obsolete = {id(strip) for strip in strips}
        self.lines = [strip for strip in self.lines if id(strip) not in obsolete]
        if recorded is not None:
            self._messages = [item for item in self._messages if item is not recorded]
        self._line_cache.clear()
        from textual.geometry import Size

        self.virtual_size = Size(self._widest_line_width, len(self.lines))
        before = len(self.lines)
        recorded = None
        if text:
            recorded = ("meta", text, "")
            self._messages.append(recorded)
            self._write_feedback(Text(f"  ↳ {text}", style=THEME["dim"]))
        entities[key] = (text, self.lines[before:], recorded)
        self._acp_entity_rows = entities
        self.refresh(layout=True)

    def reset_conversation(self) -> None:
        """Switch transcripts without leaking copy, search, or tool history."""
        self._restored_history = []
        self._history_start = 0
        self._history_end = 0
        self._bounded_history_view = False
        self._navigation_view = None
        self.clear()
        self._acp_entity_rows = {}
        self._messages.clear()
        self._last_response = ""
        self._last_error = ""
        self._search_highlight_query = ""
        self._thinking_lines.clear()
        self._tool_calls.clear()
        self._session_tool_calls.clear()
        self._close_last_tool_output_spool()
        self._last_tool_output = ""
        self.clear_running_tools()
        self.reset_response_stream()
        self._set_viewport_mode("following")

    HISTORY_PAGE_SIZE = 40

    def replay_history(self, turns: list, receipt: str = "") -> None:
        """Render a bounded recent page while keeping full copy/search history."""
        self.reset_conversation()
        self._restored_history = [
            (
                "user" if str(turn.get("role") or "").lower() == "user" else "agent",
                str(turn.get("content") or ""),
                "Assistant",
            )
            for turn in turns
            if str(turn.get("role") or "").lower() in {"user", "assistant"}
            and str(turn.get("content") or "")
        ]
        self._history_start = max(0, len(self._restored_history) - self.HISTORY_PAGE_SIZE)
        self._history_end = len(self._restored_history)
        self._write_history_page(
            0 if not self._history_start else self._history_start, len(self._restored_history)
        )
        self._messages = list(self._restored_history)
        if receipt:
            self.add_info(receipt)
        self.scroll_end(animate=False)

    def _write_history_page(self, start: int, end: int, *, earlier: bool = True) -> None:
        if start and earlier:
            self.write(
                Text(
                    "  Load earlier ↗\n", style=f"{THEME['cyan']} {command_link('history-earlier')}"
                )
            )
        self._messages = list(self._restored_history[:start])
        for role, body, agent in self._restored_history[start:end]:
            if role == "user":
                self.add_user(body)
            elif role in {"agent", "assistant"}:
                self.add_assistant(body, agent=agent)
            else:
                writer = getattr(self, f"add_{role}", self.add_info)
                writer(body)
        if start and earlier and self.lines and "Load earlier" not in self.lines[0].text:
            # A long page may roll its heading out of the bounded display.
            # Keep paging reachable even when the body fills the line budget.
            self.write(
                Text(
                    "  Load earlier ↗\n", style=f"{THEME['cyan']} {command_link('history-earlier')}"
                )
            )
        if end < len(self._restored_history):
            self.write(
                Text("  Load later ↗\n", style=f"{THEME['cyan']} {command_link('history-later')}")
            )

    def _replace_history_page(self, start: int, end: int) -> None:
        """Keep older-history browsing within the live rendering budget."""
        messages, response = self._messages, self._last_response
        self.clear()
        self._history_start, self._history_end = start, end
        self._write_history_page(start, end)
        self._messages, self._last_response = messages, response
        self._bounded_history_view = True
        self._response_start_y = self._response_end_y = None
        self._pending_response_reveal_token = None
        self._set_viewport_mode("user_locked")
        self.call_after_refresh(self.scroll_home, animate=False)

    def focus_history_match(self, message_index: int) -> bool:
        """Expose an unloaded search match without rendering the entire history."""
        if (
            not getattr(self, "_restored_history", [])
            or getattr(self, "_navigation_view", None) is not None
        ):
            return False
        if self._history_start <= message_index < self._history_end:
            return False
        messages, response = self._messages, self._last_response
        self._restored_history = list(messages)
        start = message_index // self.HISTORY_PAGE_SIZE * self.HISTORY_PAGE_SIZE
        end = min(len(messages), start + self.HISTORY_PAGE_SIZE)
        self.clear()
        self._write_history_page(start, end)
        self._messages, self._last_response = messages, response
        self._history_start, self._history_end = start, end
        self._pending_response_reveal_token = None
        self._set_viewport_mode("user_locked")
        self.call_after_refresh(self.scroll_home, animate=False)
        return True

    def load_later_history(self) -> None:
        if self._restored_history and len(self._messages) > len(self._restored_history):
            self._restored_history = list(self._messages)
        end = getattr(self, "_history_end", 0)
        if not end or end >= len(self._restored_history):
            return
        messages, response = self._messages, self._last_response
        old_scroll = self.scroll_y
        if self.lines and "Load later" in self.lines[-1].text:
            self.lines.pop()
        next_end = min(len(self._restored_history), end + self.HISTORY_PAGE_SIZE)
        if getattr(self, "_bounded_history_view", False):
            self._replace_history_page(end, next_end)
            return
        start_line_before = self._start_line
        self._write_history_page(end, next_end, earlier=False)
        self._messages, self._last_response = messages, response
        if self._start_line != start_line_before:
            self._replace_history_page(end, next_end)
            return
        self._history_end = next_end
        self._pending_response_reveal_token = None
        self._set_viewport_mode("user_locked")
        self.call_after_refresh(self.scroll_to, y=old_scroll, animate=False, force=True)

    def load_earlier_history(self) -> None:
        """Prepend one page, retaining new turns and the reader's viewport."""
        if self._restored_history and len(self._messages) > len(self._restored_history):
            self._restored_history = list(self._messages)
        end = getattr(self, "_history_start", 0)
        if not end or getattr(self, "_navigation_view", None) is not None:
            return
        start = max(0, end - self.HISTORY_PAGE_SIZE)
        if getattr(self, "_bounded_history_view", False):
            self._replace_history_page(start, end)
            return
        lines, messages = self.lines, self._messages
        removed = 0
        if lines and "Load earlier" in lines[0].text:
            lines = lines[1:]
            removed = 1
        last_response = self._last_response
        old_width, old_scroll = self._widest_line_width, self.scroll_y
        self.lines = []
        self.clear()
        self._pending_response_reveal_token = None
        self._write_history_page(start, end)
        if self.lines and "Load later" in self.lines[-1].text:
            self.lines.pop()
        added = len(self.lines)
        if self.max_lines is not None and added + len(lines) > self.max_lines:
            self._messages, self._last_response = messages, last_response
            self._replace_history_page(start, end)
            return
        self.lines.extend(lines)
        self._messages = messages
        self._last_response = last_response
        self._history_start = start
        self._widest_line_width = max(old_width, self._widest_line_width)
        self._line_cache.clear()
        from textual.geometry import Size

        self.virtual_size = Size(self._widest_line_width, len(self.lines))
        self._pending_response_reveal_token = None
        self._set_viewport_mode("user_locked")
        for key in ("_response_start_y", "_response_end_y"):
            value = getattr(self, key, None)
            if value is not None:
                setattr(self, key, value + added)
        self.refresh(layout=True)
        self.call_after_refresh(
            self.scroll_to, y=max(0, old_scroll + added - removed), animate=False, force=True
        )

    def suspend_navigation_view(self) -> bool:
        """Give setup its own display buffers without discarding the transcript."""
        if getattr(self, "_navigation_view", None) is not None:
            return False
        fields = (
            "lines",
            "_start_line",
            "_widest_line_width",
            "_deferred_renders",
            "_messages",
            "_viewport_mode",
            "_unread_output_lines",
            "_response_start_y",
            "_response_end_y",
            "_last_response",
            "_last_error",
        )
        self._navigation_view = {key: getattr(self, key) for key in fields}
        self._navigation_view.update(scroll_y=self.scroll_y, auto_scroll=self.auto_scroll)
        self.lines = []
        from collections import deque

        self._deferred_renders = deque()
        self._messages = []
        self._pending_response_reveal_token = None
        self._set_viewport_mode("following")
        self.clear()
        return True

    def restore_navigation_view(self) -> bool:
        """Return to the saved conversation, including its reading position."""
        saved = getattr(self, "_navigation_view", None)
        if saved is None:
            return False
        self._navigation_view = None
        scroll_y = saved.pop("scroll_y")
        auto_scroll = saved.pop("auto_scroll")
        for key, value in saved.items():
            setattr(self, key, value)
        self._line_cache.clear()
        from textual.geometry import Size

        self.virtual_size = Size(self._widest_line_width, len(self.lines))
        self.auto_scroll = auto_scroll
        self.refresh(layout=True)
        self.scroll_to(y=scroll_y, animate=False, force=True)
        self.call_after_refresh(self.scroll_to, y=scroll_y, animate=False, force=True)
        self._sync_unread_indicator()
        return True

    def redraw_conversation(self) -> None:
        """Re-render the active conversation turns into the visual log."""
        if not getattr(self, "_messages", None):
            self.clear()
            self.resume_follow()
            return
        saved_messages = list(self._messages)
        self.clear()
        self._messages = []
        for role, body, agent in saved_messages:
            if role == "user":
                self.add_user(body)
            elif role in ("agent", "assistant"):
                self.add_assistant(body, agent=agent or "Assistant")
            elif role == "system":
                self.add_system(body)
            elif role == "error":
                self.add_error(body)
            elif role == "success":
                self.add_success(body)
            elif role == "info":
                self.add_info(body)
            elif role == "meta":
                self.add_meta(body)
            else:
                self.add_info(body)
        self.resume_follow()
        try:
            self.scroll_end(animate=False)
            self.call_after_refresh(self.scroll_end, animate=False)
        except Exception:
            pass

    def reset_response_stream(self, agent: str = "Assistant") -> None:
        """Reset per-response streaming buffers before a new streamed answer."""
        self._streaming_response = ""
        self._acp_response_strips = []
        self._streaming_notice_shown = False
        self._streamed_offset = 0
        self._markdown_scan_offset = 0
        self._markdown_scan_fences = 0
        self._markdown_scan_safe = 0
        self._answer_header_shown = False
        self._active_response_agent = agent or "Assistant"
        self._rendered_response_text = ""
        self._response_start_y = None
        self._response_end_y = None
        self._pending_response_reveal_token = None

    def _incremental_markdown_split(self) -> int:
        """Scan new characters only, including delimiters spanning chunks."""
        import re

        response = self._streaming_response
        start = getattr(self, "_markdown_scan_offset", 0)
        fences = getattr(self, "_markdown_scan_fences", 0)
        safe = getattr(self, "_markdown_scan_safe", 0)
        end = start
        for match in re.finditer(r"```|\n\n", response[start:]):
            end = start + match.end()
            if match.group() == "```":
                fences += 1
            elif fences % 2 == 0:
                safe = end
        self._markdown_scan_offset = max(end, len(response) - 2, start)
        self._markdown_scan_fences = fences
        self._markdown_scan_safe = safe
        return safe

    @staticmethod
    def _stable_markdown_split(buffer: str) -> int:
        """Length of the leading portion of *buffer* safe to render as markdown.

        Splits only at blank-line paragraph boundaries that fall outside an open
        code fence, so a partially written paragraph or an unterminated code
        block is never rendered mid-stream (which would flash broken markdown).
        Returns 0 when nothing is safe to flush yet.
        """
        if "\n\n" not in buffer:
            return 0
        safe = 0
        search_from = 0
        fence_count = 0
        while True:
            idx = buffer.find("\n\n", search_from)
            if idx == -1:
                break
            boundary = idx + 2
            # Only flush when every code fence opened so far has been closed.
            fence_count += buffer.count("```", search_from, boundary)
            if fence_count % 2 == 0:
                safe = boundary
            search_from = boundary
        return safe

    def flush_response_buffer(self):
        """Compatibility no-op.

        Progressive markdown is flushed block-by-block in ``add_response_chunk``;
        any remaining tail is rendered by ``write_final_response`` at session end.
        """
        return None

    def _record_final_response(self, text: str, agent: str, role: str = "agent") -> None:
        """Store final response text for copy/transcript without duplicates."""
        if not text:
            return
        self._last_response = text
        if not self._messages or self._messages[-1][1] != text:
            self._messages.append((role, text, agent))

    def write_final_response(
        self,
        text: str,
        *,
        agent: str = "Assistant",
        success: bool = True,
        leading_newline: bool = False,
        trailing_newline: bool = True,
    ) -> None:
        """Record and render a final assistant response through one path."""
        if not text:
            return
        role = "agent" if success else "error"
        self._record_final_response(text, agent=agent, role=role)
        if leading_newline:
            self.write(Text("\n"))
        if success:
            # If blocks were already rendered live during streaming, only render
            # the remaining tail to avoid duplicating earlier paragraphs.
            remaining = text
            rendered = getattr(self, "_rendered_response_text", "")
            if rendered:
                if text.startswith(rendered):
                    remaining = text[len(rendered) :]
                elif text.strip() == rendered.strip():
                    remaining = ""
            remaining = remaining.strip("\n")
            if remaining:
                self._write_answer_header(agent)
                self.write(self._render_answer_block(remaining))
                self._rendered_response_text = text
        else:
            self.write(Text(f"  ✕ {text}\n", style=THEME["error"], overflow="fold"))
        if success and self._response_start_y is not None:
            self._response_end_y = len(self.lines)
        if trailing_newline:
            self.write(Text("\n"))
        if success:
            self._schedule_completed_response_reveal()

    def _schedule_completed_response_reveal(self) -> None:
        """Show a long completed answer from its header instead of its tail.

        Streaming follows the newest tokens while work is in progress. Once the
        answer is complete, that same behavior leaves a multi-screen response
        at the bottom and forces the user to hunt for its beginning. Re-anchor
        only when the rendered answer cannot fit in the visible transcript.

        This widget exists only in the Textual application, so CLI rendering is
        deliberately unaffected.
        """
        if not self.is_mounted or self._response_start_y is None:
            return
        token = object()
        self._pending_response_reveal_token = token
        attempts = 0

        def reveal() -> None:
            nonlocal attempts
            if getattr(self, "_pending_response_reveal_token", None) is not token:
                return
            if self._viewport_mode == "user_locked":
                self._pending_response_reveal_token = None
                return
            start_y = self._response_start_y
            # Completion notes and final Markdown layout can land after the
            # response write captured its initial end line.
            end_y = max(self._response_end_y or 0, len(self.lines))
            if start_y is None or end_y is None:
                self._pending_response_reveal_token = None
                return
            visible_height = max(1, int(self.scrollable_content_region.height or 0))
            if end_y - start_y < visible_height:
                self._pending_response_reveal_token = None
                return
            self.auto_scroll = False
            # Reuse the established anchor lifecycle: the next transcript write
            # (normally the next user turn) restores follow-at-bottom behavior.
            self._feedback_anchor_active = True
            self._viewport_mode = "completion_anchored"
            self._sync_unread_indicator()
            self.scroll_to(y=start_y, animate=False)
            attempts += 1
            if attempts >= 2:
                self._pending_response_reveal_token = None
            else:
                # One cheap settling pass catches terminal resize / Markdown
                # reflow without changing the renderer or its hot path.
                self.set_timer(0.05, reveal)

        self.call_after_refresh(reveal)

    def add_tool_call(
        self,
        tool_name: str,
        status: str = "running",
        file_path: str = "",
        command: str = "",
        output: str = "",
        arguments: dict[str, Any] | None = None,
        diff_text: str = "",
        duration: float | None = None,
        additions: int | None = None,
        deletions: int | None = None,
        metadata: dict[str, Any] | None = None,
    ):
        """
        Add a tool call display.

        Args:
            tool_name: Name of the tool being called
            status: Status ("pending", "running", "success", "error")
            file_path: File path if applicable
            command: Command if it's a shell tool
            output: Tool output/result
            arguments: Original tool arguments for compact display
            diff_text: Unified diff to render after successful file edits
            duration: Elapsed execution time in seconds
            additions: Added line count for file-changing tools
            deletions: Deleted line count for file-changing tools
        """
        display_args = dict(arguments or {})
        metadata = dict(metadata or {})
        for key in (
            "command",
            "cmd",
            "commandLine",
            "command_line",
            "shellCommand",
            "script",
            "code",
            "input",
            "argv",
            "args",
            "path",
            "file_path",
            "filePath",
            "target_file",
            "pattern",
            "query",
        ):
            if not display_args.get(key) and metadata.get(key):
                display_args[key] = metadata[key]
        preview_language = _tool_preview_language(tool_name, display_args)
        command_tool = _is_shell_tool(tool_name)
        if command_tool or any(
            display_args.get(key)
            for key in ("command", "cmd", "commandLine", "command_line", "shellCommand", "script")
        ):
            command = command or extract_tool_command(display_args)
        elif preview_language == "python":
            command = (
                command or str(display_args.get("code") or display_args.get("input") or "").strip()
            )

        # Keep the pinned plan/todo panel in sync whenever a todo tool runs.
        if "todo" in tool_name.lower():
            self._sync_todo_panel(tool_name, display_args, output)
        if file_path and not any(
            key in display_args for key in ("path", "file_path", "filePath", "target_file")
        ):
            display_args["path"] = file_path
        if command and "command" not in display_args:
            display_args["command"] = command

        self._tool_calls.append(
            {
                "name": tool_name,
                "status": status,
                "path": file_path,
                "command": command,
                "arguments": display_args,
                "output": self._historical_tool_output(output),
                "diff_text": diff_text,
                "duration": duration,
                "additions": additions,
                "deletions": deletions,
                "metadata": metadata,
            }
        )

        if not hasattr(self, "_active_tool_start_times"):
            self._active_tool_start_times = []

        if status == "running":
            active_calls = getattr(self, "_active_tool_start_times", [])
            if not any(
                self._active_tool_matches(active, tool_name, file_path, command)
                for active in active_calls
            ):
                active_calls.append(
                    {
                        "name": tool_name,
                        "path": file_path,
                        "command": command,
                        "arguments": display_args,
                        "started_at": monotonic(),
                    }
                )
        elif duration is None:
            active_calls = getattr(self, "_active_tool_start_times", [])
            for index in range(len(active_calls) - 1, -1, -1):
                active = active_calls[index]
                if not self._active_tool_matches(active, tool_name, file_path, command):
                    continue
                duration = monotonic() - active.get("started_at", monotonic())
                del active_calls[index]
                break
        elif status in ("success", "error"):
            active_calls = getattr(self, "_active_tool_start_times", [])
            for index in range(len(active_calls) - 1, -1, -1):
                if self._active_tool_matches(active_calls[index], tool_name, file_path, command):
                    del active_calls[index]
                    break

        self._update_active_tool_status()
        if status in {"running", "success", "error"}:
            try:
                indicator = self.app.query_one("#streaming-thinking", StreamingThinkingIndicator)
                indicator.status = "Waiting for response"
            except Exception:
                pass

        # Track file modifications
        if status in ("running", "success") and file_path:
            # Initialize _files_modified if not exists
            if not hasattr(self, "_files_modified"):
                self._files_modified = set()

            # Add to set if it's a write/edit operation
            tool_lower = tool_name.lower()
            if any(
                op in tool_lower for op in ("write", "edit", "create", "append", "patch", "delete")
            ):
                self._files_modified.add(file_path)
                if status == "success" and self.is_mounted:
                    recorder = getattr(self.app, "_record_sidebar_session_files", None)
                    if callable(recorder):
                        recorder([file_path])

        if status == "running":
            # Live state already shows in the #active-tools strip and the
            # throbber; writing a transcript row here too doubles every
            # command (running + success). Commit only terminal states.
            return

        # Status icons and colors
        status_map = {
            "pending": ("○", THEME["muted"]),
            "running": ("◐", THEME["purple"]),
            "success": ("✦", THEME["success"]),
            "error": ("✕", THEME["error"]),
        }
        status_icon, status_color = status_map.get(status, ("●", THEME["muted"]))
        mode = getattr(self, "tool_output_mode", "normal")

        # The developer must see an action while it is happening, not only
        # after it completes. The active strip provides the live summary and
        # this row preserves the exact command/target in the transcript.

        display_label = self._format_tool_label(tool_name, display_args)

        # Tool type icons
        tool_icons = {
            "read": "↳",
            "write": "↲",
            "edit": "⟳",
            "shell": "⚡",
            "bash": "⚡",
            "search": "⌕",
            "glob": "⋮",
            "grep": "⌕",
            "python": "λ",
        }
        tool_icon = "•"
        for key, icon in tool_icons.items():
            if key in tool_name.lower():
                tool_icon = icon
                break
        if display_label == "Run":
            tool_icon = "⚡"
            verb_style = f"bold {THEME['purple']}"
        else:
            verb_style = f"bold {THEME['text']}"

        # Build a compact, scannable display. Normal mode shows only action rows;
        # verbose mode includes summarized successful output.
        line = Text()
        line.append(f"  {status_icon} ", style=f"bold {status_color}")
        line.append(
            f"{tool_icon} ", style=THEME["purple"] if display_label == "Run" else THEME["dim"]
        )
        line.append(display_label, style=verb_style)
        detail = self._format_tool_detail(
            tool_name,
            display_args,
            max_length=120 if mode == "verbose" else 76,
        )
        if detail:
            line.append("  ", style=THEME["dim"])
            if preview_language:
                self._append_highlighted_code(line, detail, preview_language)
            else:
                detail_style = THEME["muted"]
                # Make file targets clickable (OSC-8) so supporting terminals can
                # open them in the user's editor/viewer.
                link = self._file_link_for(file_path or display_args)
                if link:
                    detail_style = f"{THEME['muted']} link {link}"
                line.append(detail, style=detail_style)

        meta_parts: list[tuple[str, str]] = []
        duration_label = _format_duration(duration)
        if duration_label and status in ("success", "error"):
            meta_parts.append((duration_label, THEME["dim"]))
        if diff_text and additions is None and deletions is None:
            additions, deletions = _diff_stats_from_text(diff_text)
        if additions or deletions:
            if additions:
                meta_parts.append((f"+{additions}", THEME["success"]))
            if deletions:
                meta_parts.append((f"-{deletions}", THEME["error"]))
        if meta_parts:
            line.append("  ")
            for index, (label, style) in enumerate(meta_parts):
                if index:
                    line.append(" ", style=THEME["dim"])
                line.append(label, style=f"bold {style}" if label.startswith(("+", "-")) else style)

        if output and status == "success":
            summary = summarize_tool_output(
                "bash" if display_label == "Run" else tool_name,
                status,
                output,
                mode,
            )
            if summary:
                style = THEME["error"] if status == "error" else THEME["muted"]
                line.append(f"\n    → {summary}", style=style)

        if status == "error":
            run_number = len(getattr(self, "_session_tool_calls", [])) + 1
            line.append("  ▸ ", style=THEME["dim"])
            line.append(
                f":tools {run_number}",
                style=f"{THEME['muted']} {command_link(f'tools%20{run_number}')}",
            )
        line.append("\n")
        self.write(line)

        if status == "error" and mode == "verbose":
            self.write(
                self._render_tool_failure_card(
                    tool_name,
                    display_args,
                    output,
                    duration=duration,
                    metadata=metadata,
                )
            )

        if diff_text and status == "success" and mode != "minimal":
            from superqode.widgets.response_changes import render_diff_text

            max_lines = 120 if mode == "verbose" else 48
            self.write(render_diff_text(diff_text, max_lines=max_lines))

        # Record completed runs session-wide (after duration is resolved) so the
        # timeline/tool index survive the per-turn reset of ``_tool_calls``.
        if status in ("success", "error"):
            if not hasattr(self, "_session_tool_calls"):
                self._session_tool_calls = []
            self._session_tool_calls.append(
                {
                    "name": tool_name,
                    "status": status,
                    "path": file_path,
                    "command": command,
                    "arguments": display_args,
                    "output": self._historical_tool_output(output),
                    "diff_text": diff_text,
                    "duration": duration,
                    "additions": additions,
                    "deletions": deletions,
                    "metadata": metadata,
                }
            )
            # Copy-paste state: keep the raw (unstyled, untruncated) values
            # so :copy command / :copy output paste exactly what ran.
            if command:
                self._last_command = command
            if output:
                self._store_last_tool_output(output)

    @staticmethod
    def _file_link_for(source: Any) -> str:
        """Return a file:// URL for a tool's target path, if it resolves."""
        candidate = ""
        if isinstance(source, str):
            candidate = source
        elif isinstance(source, dict):
            for key in ("path", "file_path", "filePath", "target_file", "file"):
                value = source.get(key)
                if value:
                    candidate = str(value)
                    break
        if not candidate:
            return ""
        try:
            from pathlib import Path as _Path

            path = _Path(candidate).expanduser()
            if not path.is_absolute():
                path = _Path.cwd() / path
            if path.exists():
                return path.resolve().as_uri()
        except Exception:
            return ""
        return ""

    def _sync_todo_panel(self, tool_name: str, arguments: dict[str, Any], output: str) -> None:
        """Forward todo data to the app's live plan panel, if present."""
        setter = getattr(self.app, "_set_todos", None)
        if not callable(setter):
            return
        todos = None
        if isinstance(arguments, dict) and isinstance(arguments.get("todos"), list):
            todos = arguments["todos"]
        elif output:
            try:
                import json

                parsed = json.loads(str(output))
                if isinstance(parsed, list):
                    todos = parsed
                elif isinstance(parsed, dict) and isinstance(parsed.get("todos"), list):
                    todos = parsed["todos"]
            except Exception:
                todos = None
        if todos is not None:
            try:
                setter(todos)
            except Exception:
                pass

    def recent_tool_runs(self, limit: int = 12) -> list[dict[str, Any]]:
        """Return recent tool call records, newest last."""
        if limit <= 0:
            return []
        return list(getattr(self, "_session_tool_calls", [])[-limit:])

    def format_tool_runs_index(self, limit: int = 12) -> str:
        """Return a compact numbered index of recent tool runs."""
        calls = self.recent_tool_runs(limit)
        if not calls:
            return "No tool runs recorded yet."
        lines = [f"Recent tool runs ({len(calls)})", ""]
        start = len(getattr(self, "_session_tool_calls", [])) - len(calls) + 1
        for offset, call in enumerate(calls):
            number = start + offset
            status = str(call.get("status") or "unknown")
            args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            name = self._format_tool_label(str(call.get("name") or "tool"), args)
            detail = self._format_tool_detail(
                str(call.get("name") or "tool"),
                args,
                max_length=72,
            )
            duration = _format_duration(call.get("duration"))
            suffix = f"  {duration}" if duration else ""
            lines.append(f"{number:>2}. {status:<7} {name:<14} {detail}{suffix}".rstrip())
        lines.extend(["", "Use :tools <number> to inspect one run."])
        return "\n".join(lines)

    def format_tool_run_detail(self, index: int) -> str:
        """Return a drilldown document for a recorded tool run."""
        session_calls = getattr(self, "_session_tool_calls", [])
        if index < 1 or index > len(session_calls):
            return f"No tool run #{index}. Use :tools recent."
        call = session_calls[index - 1]
        name = str(call.get("name") or "tool")
        status = str(call.get("status") or "unknown")
        args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
        metadata = call.get("metadata") if isinstance(call.get("metadata"), dict) else {}
        output = str(call.get("output") or "").strip()
        diff_text = str(call.get("diff_text") or "").strip()
        duration = _format_duration(call.get("duration"))
        command = str(metadata.get("command") or call.get("command") or args.get("command") or "")
        cwd = str(metadata.get("cwd") or args.get("cwd") or "")
        exit_code = metadata.get("exit_code")
        timed_out = bool(metadata.get("timed_out"))
        timeout = metadata.get("timeout")

        lines = [
            "SuperQode Tool Run",
            "=" * 19,
            "",
            f"Run:      #{index}",
            f"Tool:     {name}",
            f"Status:   {status}",
        ]
        if duration:
            lines.append(f"Duration: {duration}")
        if command:
            lines.append(f"Command:  {command}")
        if cwd:
            lines.append(f"Cwd:      {cwd}")
        if exit_code is not None:
            lines.append(f"Exit:     {exit_code}")
        if timed_out:
            timeout_label = f" after {timeout}s" if timeout else ""
            lines.append(f"Timeout:  yes{timeout_label}")

        if args:
            lines.extend(["", "Arguments", "---------"])
            lines.append(json.dumps(args, indent=2, sort_keys=True, default=str))
        if metadata:
            lines.extend(["", "Metadata", "--------"])
            lines.append(json.dumps(metadata, indent=2, sort_keys=True, default=str))
        if output:
            lines.extend(["", "Output", "------"])
            lines.append(output)
        if diff_text:
            lines.extend(["", "Diff", "----"])
            lines.append(diff_text)
        if not output and not diff_text:
            lines.extend(["", "No output or diff was recorded for this run."])
        lines.extend(["", "Actions: copy this view, rerun/copy command from your shell."])
        return "\n".join(lines).strip()

    def _active_tool_matches(
        self,
        active: dict[str, Any],
        tool_name: str,
        file_path: str = "",
        command: str = "",
    ) -> bool:
        if active.get("name") != tool_name:
            return False
        if file_path and active.get("path") and active.get("path") != file_path:
            return False
        if command and active.get("command") and active.get("command") != command:
            return False
        return True

    def _active_tools_renderable(self) -> Text:
        active_calls = getattr(self, "_active_tool_start_times", [])
        line = Text()
        if not active_calls:
            return line
        line.append("  ◐ ", style=f"bold {THEME['purple']}")
        line.append("running ", style=THEME["muted"])
        visible = active_calls[-3:]
        for index, active in enumerate(visible):
            if index:
                line.append("  •  ", style=THEME["dim"])
            name = str(active.get("name") or "tool")
            args = active.get("arguments") if isinstance(active.get("arguments"), dict) else {}
            # Full command, one place only (throbber is verb-only). No
            # truncation games here — this is the single live record.
            detail = self._format_tool_detail(name, args, max_length=180)
            label = self._format_tool_label(name, args)
            line.append(label, style=f"bold {THEME['text']}")
            if detail:
                line.append(" ")
                language = _tool_preview_language(name, args)
                if language:
                    self._append_highlighted_code(line, detail, language)
                else:
                    line.append(detail, style=THEME["muted"])
            duration = monotonic() - float(active.get("started_at") or monotonic())
            if duration >= 1:
                line.append(f" {_format_duration(duration)}", style=THEME["dim"])
        hidden = len(active_calls) - len(visible)
        if hidden > 0:
            line.append(f"  +{hidden} more", style=THEME["dim"])
        return line

    def clear_running_tools(self) -> None:
        """Drop the live "running …" strip after the user stops the turn."""
        active = getattr(self, "_active_tool_start_times", None)
        if not active:
            return
        active.clear()
        self._update_active_tool_status()

    def _update_active_tool_status(self) -> None:
        try:
            panel = self.app.query_one("#active-tools", Static)
        except Exception:
            return
        active_calls = getattr(self, "_active_tool_start_times", [])
        if not active_calls:
            panel.update("")
            panel.remove_class("visible")
            return
        panel.update(self._active_tools_renderable())
        panel.add_class("visible")

    def _render_tool_failure_card(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        output: str,
        *,
        duration: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Panel:
        """Render a focused failure card for failed tools/commands."""
        metadata = metadata or {}
        body = Text()
        body.append("Command failed\n\n", style=f"bold {THEME['error']}")

        command = (
            metadata.get("command")
            or arguments.get("command")
            or arguments.get("cmd")
            or arguments.get("path")
            or arguments.get("file_path")
            or ""
        )
        cwd = metadata.get("cwd") or arguments.get("cwd") or arguments.get("working_dir") or ""
        exit_code = metadata.get("exit_code")
        timeout = metadata.get("timeout")
        timed_out = bool(metadata.get("timed_out")) or "timed out" in str(output).lower()

        facts: list[str] = []
        duration_label = _format_duration(duration)
        if duration_label:
            facts.append(duration_label)
        if timed_out:
            facts.append(
                f"timeout {timeout:g}s" if isinstance(timeout, (int, float)) else "timeout"
            )
        elif exit_code not in (None, ""):
            facts.append(f"exit {exit_code}")
        if facts:
            body.append("Status: ", style=THEME["muted"])
            body.append("  •  ".join(facts), style=THEME["text"])
            body.append("\n")
        if command:
            body.append("Run: ", style=THEME["muted"])
            body.append(_clip_single_line(str(command), 180), style=THEME["text"])
            body.append("\n")
        if cwd:
            body.append("Cwd: ", style=THEME["muted"])
            body.append(_clip_single_line(str(cwd), 180), style=THEME["muted"])
            body.append("\n")

        tail = _tail_nonempty_lines(output, limit=8)
        if tail:
            body.append("\nLast output:\n", style=THEME["muted"])
            for line in tail:
                body.append("  ")
                body.append(_clip_single_line(line, 220), style=THEME["error"])
                body.append("\n")
        else:
            body.append("\nNo output captured.\n", style=THEME["muted"])

        body.append("\n")
        body.append(":work verbose", style=f"bold {THEME['cyan']}")
        body.append(" for full tool output  •  ", style=THEME["muted"])
        body.append(":select output", style=f"bold {THEME['cyan']}")
        body.append(" to mouse-select & copy it", style=THEME["muted"])
        return Panel(
            body,
            title=(
                f"[bold {THEME['error']}]Tool failed: "
                f"{self._format_tool_label(tool_name, arguments)}[/]"
            ),
            border_style=THEME["error"],
            box=ROUNDED,
            padding=(1, 2),
        )

    def _format_tool_name(self, tool_name: str) -> str:
        """Make common tool names read like concise actions."""
        name = tool_name.replace("_", " ").replace("-", " ").strip()
        aliases = {
            "read": "read",
            "read file": "read",
            "read_file": "read",
            "write": "write",
            "write file": "write",
            "write_file": "write",
            "edit": "edit",
            "edit file": "edit",
            "edit_file": "edit",
            "multi edit": "edit",
            "multi_edit": "edit",
            "patch": "patch",
            "bash": "run",
            "shell": "run",
            "terminal": "run",
            "grep": "search",
            "repo search": "search",
            "repo_search": "search",
            "glob": "find",
            "list directory": "list",
            "list_directory": "list",
            "todo write": "todo",
            "todo_write": "todo",
        }
        return aliases.get(name.lower(), name)

    def _format_tool_label(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        """Return a stable verb, ignoring ACP prose titles for shell calls."""
        arguments = arguments or {}
        if _is_shell_tool(tool_name) or extract_tool_command(arguments):
            return "Run"
        return self._format_tool_name(tool_name).title()

    def _format_tool_detail(
        self, tool_name: str, arguments: dict[str, Any], max_length: int
    ) -> str:
        """Return the important target for a tool row without noisy JSON."""
        lower = tool_name.lower()
        if "python" in lower:
            code = arguments.get("code") or arguments.get("input") or arguments.get("command")
            if code:
                return _clip_single_line(str(code), max_length)
        command_tool = _is_shell_tool(lower)
        if command_tool or any(
            arguments.get(key)
            for key in ("command", "cmd", "commandLine", "command_line", "shellCommand", "script")
        ):
            command = extract_tool_command(arguments)
            if command:
                # The transcript is the copyable record; only the pinned
                # active-tool strip should abbreviate a running command.
                return (
                    " ".join(command.split())
                    if max_length > 42
                    else _clip_single_line(command, max_length)
                )
        keys_by_kind = (
            (
                ("read", "write", "edit", "patch", "create"),
                ("path", "file_path", "filePath", "target_file"),
            ),
            (("grep", "search", "repo_search"), ("pattern", "query", "search")),
            (("glob", "list", "ls"), ("path", "directory", "pattern")),
            (("todo",), ("todos",)),
        )
        for names, keys in keys_by_kind:
            if not any(name in lower for name in names):
                continue
            for key in keys:
                value = arguments.get(key)
                if value:
                    if key == "todos" and isinstance(value, list):
                        return f"{len(value)} item{'s' if len(value) != 1 else ''}"
                    return _clip_single_line(str(value), max_length)
        if command_tool:
            return "command not supplied by agent"
        compact = format_tool_call_compact(tool_name, arguments, max_length=max_length)
        prefix = f"{tool_name}("
        if compact.startswith(prefix) and compact.endswith(")"):
            compact = compact[len(prefix) : -1]
        return _clip_single_line(compact, max_length)

    @staticmethod
    def _append_highlighted_code(line: Text, code: str, language: str) -> None:
        """Append cached Bash/Python tokens using the active SuperQode palette."""
        for value, token in _syntax_fragments(code, language):
            if token in Token.Comment:
                style = f"italic {THEME['muted']}"
            elif token in Token.Keyword:
                style = f"bold {THEME['purple']}"
            elif token in Token.Name.Function or token in Token.Name.Builtin:
                style = f"bold {THEME['cyan']}"
            elif token in Token.Literal.String:
                style = THEME["green"]
            elif token in Token.Literal.Number:
                style = THEME["gold"]
            elif token in Token.Operator or token in Token.Punctuation:
                style = THEME["pink"]
            elif token in Token.Generic.Prompt:
                style = f"bold {THEME['pink']}"
            elif token in Token.Error:
                style = THEME["error"]
            else:
                style = THEME["text"]
            line.append(value, style=style)

    def end_agent_session(
        self,
        success: bool = True,
        response_text: str = "",
        prompt_tokens: int | None = 0,
        completion_tokens: int | None = 0,
        thinking_tokens: int | None = 0,
        cost: float | None = 0.0,
        *,
        cached_tokens: int | None = None,
        reasoning_tokens: int | None = None,
    ):
        """
        End the agent output session with a rich Mission Report summary.

        Args:
            success: Whether the session completed successfully
            response_text: Final response text (if not already streamed)
            prompt_tokens: Number of prompt tokens used
            completion_tokens: Number of completion tokens used
            thinking_tokens: Number of thinking tokens used
            cost: Cost in dollars
            cached_tokens: Reported subset of prompt tokens served from cache
            reasoning_tokens: Reported subset of completion tokens used for reasoning
        """
        # Flush any remaining buffered response chunks
        self.flush_response_buffer()

        # Calculate duration
        duration = 0.0
        if hasattr(self, "_session_start_time") and self._session_start_time:
            try:
                from time import monotonic

                duration = monotonic() - self._session_start_time
            except Exception:
                pass

        # Store and render the final response once. Streaming chunks are kept
        # out of the log so markdown tables/code render cleanly here.
        final_response = response_text or self._streaming_response
        from superqode.rendering.systemone import render_systemone_json

        decision_response = success and render_systemone_json(final_response, THEME) is not None
        response_start_y = len(self.lines)
        if decision_response:
            self.auto_scroll = False
            self._writing_feedback = True
        if final_response:
            self._streaming_response = final_response
            self.write_final_response(
                final_response,
                agent="Assistant",
                success=success,
                leading_newline=not self._streaming_notice_shown,
                trailing_newline=True,
            )

        summary_content = Text()
        if success:
            # Dim chrome: the roll-up should recede behind the actual answer.
            summary_content.append("Done", style=THEME["dim"])
        else:
            summary_content.append("Failed", style=f"bold {THEME['error']}")

        tool_counts = {}
        for tool in getattr(self, "_tool_calls", []):
            name = tool.get("name", "Unknown")
            tool_counts[name] = tool_counts.get(name, 0) + 1

        files_mod = getattr(self, "_files_modified", set())
        total_tokens = (prompt_tokens or 0) + (completion_tokens or 0)

        stats_line = []
        if duration > 0:
            stats_line.append(f"{duration:.1f}s")
        if tool_counts:
            stats_line.append(f"{sum(tool_counts.values())} tools")
        if files_mod:
            stats_line.append(f"{len(files_mod)} changed")
        if prompt_tokens is None or completion_tokens is None:
            stats_line.append("tokens unknown")
        elif total_tokens > 0:
            stats_line.append(f"{total_tokens:,} toks")
        if cached_tokens is not None:
            stats_line.append(f"{cached_tokens:,} cached")
        if reasoning_tokens is not None:
            stats_line.append(f"{reasoning_tokens:,} reasoning")
        if cost is None:
            stats_line.append("cost unknown")
        elif cost > 0:
            stats_line.append(f"${cost:.4f}")

        if stats_line:
            summary_content.append("  •  ", style=THEME["dim"])
            summary_content.append("  •  ".join(stats_line), style=THEME["dim"])

        if files_mod and getattr(self, "tool_output_mode", "normal") == "verbose":
            summary_content.append("\n")
            for f in sorted(files_mod):
                summary_content.append(f"  {f}\n", style=THEME["warning"])

        summary_content.append("\n")
        self.write(summary_content)
        if decision_response:
            self._writing_feedback = False
            self.reveal_decision_response(response_start_y)
        elif success:
            # The summary is part of the completed turn. Re-evaluate after it
            # is laid out so its write cannot leave a long answer tail-pinned.
            self._schedule_completed_response_reveal()

    def reveal_decision_response(self, fallback_y: int = 0) -> None:
        """Reveal the latest Jev card after completion chrome has been written."""
        if self._viewport_mode == "user_locked":
            return
        self.auto_scroll = False
        self._feedback_anchor_active = True
        self._viewport_mode = "completion_anchored"

        def reveal() -> None:
            if not self._feedback_anchor_active:
                return
            anchor_y = fallback_y
            for index in range(len(self.lines) - 1, -1, -1):
                if "Jev · System One decision" in self.lines[index].text:
                    anchor_y = index
                    break
            self.scroll_to(y=anchor_y, animate=False)

        reveal()
        self.call_after_refresh(reveal)
        self.set_timer(0.1, reveal)

    def get_thinking_text(self) -> str:
        """Get all thinking text for copying."""
        return "\n".join(getattr(self, "_thinking_lines", []))

    def get_streaming_response(self) -> str:
        """Get the accumulated streaming response."""
        return getattr(self, "_streaming_response", "")


class ApprovalWidget(Static):
    """Widget for accepting/rejecting agent file changes."""

    DEFAULT_CSS = """
    ApprovalWidget {
        height: auto;
        padding: 1;
        margin: 1 0;
        background: #1a1a1a;
        border: round #3a3a3a;
    }
    """

    def __init__(self, title: str, description: str = "", file_path: str = ""):
        super().__init__()
        self.title = title
        self.description = description
        self.file_path = file_path
        self.approved = None

    def render(self) -> Text:
        t = Text()
        t.append(f"\n  ⚠️ ", style=f"bold {THEME['warning']}")
        t.append("Approval Required\n", style=f"bold {THEME['warning']}")
        t.append(f"  {self.title}\n", style=THEME["text"])
        if self.file_path:
            t.append(f"  📄 {self.file_path}\n", style=THEME["muted"])
        if self.description:
            t.append(f"  {self.description}\n", style=THEME["dim"])
        t.append("\n  ", style="")
        t.append("[A]", style=f"bold {THEME['success']}")
        t.append(" Accept  ", style=THEME["success"])
        t.append("[R]", style=f"bold {THEME['error']}")
        t.append(" Reject  ", style=THEME["error"])
        t.append("[E]", style=f"bold {THEME['cyan']}")
        t.append(" Edit  ", style=THEME["cyan"])
        t.append("[V]", style=f"bold {THEME['purple']}")
        t.append(" View Diff\n", style=THEME["purple"])
        return t


class DiffDisplay(Static):
    """Display code diff with syntax highlighting."""

    def __init__(self, file_path: str, old_content: str, new_content: str):
        super().__init__()
        self.file_path = file_path
        self.old_content = old_content
        self.new_content = new_content

    def render(self) -> Text:
        t = Text()

        t.append(f"\n  📄 ", style=f"bold {THEME['cyan']}")
        t.append(f"{self.file_path}\n", style=f"bold {THEME['cyan']}")
        t.append(f"  ─" * 30 + "\n", style=THEME["border"])

        old_lines = self.old_content.split("\n") if self.old_content else []
        new_lines = self.new_content.split("\n") if self.new_content else []

        additions = 0
        deletions = 0

        for line in old_lines:
            if line not in new_lines:
                t.append(f"  - {line}\n", style=f"on #3d1f1f {THEME['error']}")
                deletions += 1

        for line in new_lines:
            if line not in old_lines:
                t.append(f"  + {line}\n", style=f"on #1f3d1f {THEME['success']}")
                additions += 1

        t.append(f"\n  📊 ", style=THEME["cyan"])
        t.append(f"+{additions}", style=f"bold {THEME['success']}")
        t.append(" / ", style=THEME["muted"])
        t.append(f"-{deletions}", style=f"bold {THEME['error']}")
        t.append(" lines changed\n", style=THEME["muted"])

        return t


class PlanDisplay(Static):
    """Display agent's plan with task status."""

    def __init__(self, tasks: list[dict[str, Any]]):
        super().__init__()
        self.tasks = tasks

    def render(self) -> Text:
        t = Text()
        t.append(f"\n  📋 ", style=f"bold {THEME['purple']}")
        t.append("Agent Plan\n", style=f"bold {THEME['purple']}")
        t.append(f"  ─" * 25 + "\n", style=THEME["border"])

        status_icons = {
            "pending": ("⏳", THEME["muted"]),
            "in_progress": ("🔄", THEME["cyan"]),
            "completed": ("✅", THEME["success"]),
            "failed": ("❌", THEME["error"]),
        }

        for i, task in enumerate(self.tasks, 1):
            status = task.get("status", "pending")
            icon, color = status_icons.get(status, ("○", THEME["muted"]))
            priority = task.get("priority", "medium")

            priority_badges = {
                "high": ("🔴", THEME["error"]),
                "medium": ("🟡", THEME["warning"]),
                "low": ("🟢", THEME["success"]),
            }
            p_icon, p_color = priority_badges.get(priority, ("○", THEME["muted"]))

            t.append(f"  {icon} ", style=color)
            t.append(f"{i}. ", style=THEME["muted"])
            t.append(
                task.get("content", "Task"), style=color if status == "completed" else THEME["text"]
            )
            t.append(f" {p_icon}\n", style=p_color)

        return t


class ToolCallDisplay(Static):
    """Display tool calls made by the agent."""

    def __init__(self, tool_name: str, status: str = "pending", title: str = "", content: str = ""):
        super().__init__()
        self.tool_name = tool_name
        self.status = status
        self.title = title or tool_name
        self.content = content

    def render(self) -> Text:
        t = Text()

        status_styles = {
            "pending": ("⏳", THEME["muted"]),
            "in_progress": ("🔄", THEME["cyan"]),
            "completed": ("✅", THEME["success"]),
            "failed": ("❌", THEME["error"]),
        }
        icon, color = status_styles.get(self.status, ("🔧", THEME["purple"]))

        t.append(f"  {icon} ", style=color)
        t.append("🔧 ", style=THEME["orange"])
        t.append(self.title, style=f"bold {color}")

        if self.status == "completed":
            t.append(" ✔", style=THEME["success"])
        elif self.status == "failed":
            t.append(" ✗", style=THEME["error"])

        t.append("\n", style="")

        if self.content:
            content = self.content[:200] + "..." if len(self.content) > 200 else self.content
            t.append(f"     {content}\n", style=THEME["dim"])

        return t


class FlashMessage(Static):
    """Quick flash notification message."""

    def __init__(self, message: str, style: str = "default"):
        super().__init__()
        self.message = message
        self.flash_style = style

    def render(self) -> Text:
        t = Text()

        style_config = {
            "default": ("ℹ️", THEME["cyan"], "#0a2a3a"),
            "success": ("✅", THEME["success"], "#0a3a1a"),
            "warning": ("⚠️", THEME["warning"], "#3a2a0a"),
            "error": ("❌", THEME["error"], "#3a0a0a"),
        }

        icon, color, _ = style_config.get(self.flash_style, style_config["default"])

        t.append(f"  {icon} ", style=f"bold {color}")
        t.append(self.message, style=f"{color}")

        return t


class DangerWarning(Static):
    """Warning for dangerous operations."""

    def __init__(self, level: str = "warning", message: str = ""):
        super().__init__()
        self.level = level
        self.message = message

    def render(self) -> Text:
        t = Text()

        if self.level == "destructive":
            t.append(f"\n  🚨 ", style=f"bold {THEME['error']}")
            t.append("DESTRUCTIVE OPERATION", style=f"bold {THEME['error']}")
            t.append("\n  May alter files outside project directory!\n", style=THEME["error"])
        else:
            t.append(f"\n  ⚠️ ", style=f"bold {THEME['warning']}")
            t.append("Potentially Dangerous", style=f"bold {THEME['warning']}")
            t.append("\n  Please review carefully before approving.\n", style=THEME["warning"])

        if self.message:
            t.append(f"  {self.message}\n", style=THEME["muted"])

        return t
