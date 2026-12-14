"""Welcome/home-screen renderer and small display helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional

from rich.console import Group
from rich.text import Text

from superqode.app.constants import ASCII_LOGO, GRADIENT, THEME
from superqode.app.mixins.clickable_commands import command_link
from superqode.app.theme_bridge import brand_style

if TYPE_CHECKING:
    from superqode.app.models import AgentInfo


@dataclass(frozen=True)
class WelcomeState:
    """Operational state displayed on the terminal home screen."""

    repository: str = ""
    git_branch: str = ""
    harness: str = ""
    connection: str = ""
    runtime: str = ""
    mode: str = "build"
    approval: str = "ask"
    has_sessions: bool = False
    last_session_label: str = ""

    @property
    def connected(self) -> bool:
        """Return whether a model, agent, or self-contained runtime is active."""
        return bool(self.connection or self.runtime)


def _inventory_lines() -> List[tuple[str, str]]:
    """Return the Active/Available rows, if a probe has already run.

    Never probes: counting installed capabilities imports runtime adapters and
    walks registries, which is too slow for the startup path. ``:explore``
    fills the cache; until then these rows are omitted.
    """
    try:
        from superqode.app.capabilities import cached_inventory

        by_id = {capability.id: capability for capability in cached_inventory()}
    except Exception:  # noqa: BLE001 - the home screen must always render
        return []
    if not by_id:
        return []

    def count(key: str, attribute: str) -> int:
        capability = by_id.get(key)
        return int(getattr(capability, attribute, 0)) if capability else 0

    active_parts = []
    memory = by_id.get("memory")
    if memory and memory.active:
        active_parts.append(f"memory {memory.active} on")
    local = by_id.get("local")
    if local and local.active:
        active_parts.append(f"{local.active} local engines")
    tools = count("tools", "total")
    if tools:
        active_parts.append(f"{tools} tools")

    # Four categories overflow the 46-column value budget, and runtimes are an
    # advanced dial rather than a headline number. The full inventory is one
    # keystroke away in :explore.
    available_parts = []
    for key, noun in (
        ("agents", "agents"),
        ("providers", "providers"),
        ("harnesses", "harnesses"),
    ):
        total = count(key, "total")
        if total:
            available_parts.append(f"{total} {noun}")

    rows = []
    if active_parts:
        rows.append(("Active", " · ".join(active_parts)))
    if available_parts:
        rows.append(("Available", " · ".join(available_parts)))
    return rows


def _truncate_middle(value: str, limit: int) -> str:
    """Return a bounded label while retaining both ends of long paths."""
    value = str(value or "")
    if len(value) <= limit:
        return value
    if limit < 8:
        return value[: max(1, limit - 1)] + "…"
    left = (limit - 1) // 2
    right = limit - left - 1
    return f"{value[:left]}…{value[-right:]}"


def _next_steps(state: WelcomeState) -> List[tuple[str, str, str]]:
    """Return the next step matching the user's recorded progress."""
    if not state.connected:
        steps = []
        if state.has_sessions:
            steps.append((":resume latest", "continue last session", THEME["pink"]))
            steps.append((":sessions", "browse saved sessions", THEME["cyan"]))
        steps.extend(
            [
                (":connect", "connect an agent, API key, or local model", THEME["cyan"]),
                (":help", "see every command", THEME["cyan"]),
            ]
        )
        return steps

    try:
        from superqode.app.progress import load_progress

        milestones = load_progress().milestones
    except Exception:  # noqa: BLE001 - the home screen must always render
        milestones = set()

    if "built_harness" in milestones and "ran_eval" not in milestones:
        return [(":eval", "measure the harness you built", THEME["cyan"])]
    if "compared_harnesses" in milestones:
        return [(":eval", "score the harnesses you compared", THEME["cyan"])]
    if "task_completed" in milestones:
        return [(":diff", "review changes before your next task", THEME["cyan"])]
    return [("just type", "ask for a small change and its tests", THEME["cyan"])]


def render_welcome(
    agents: List[AgentInfo],
    team_name: str = "Development Team",
    width: Optional[int] = None,
    state: Optional[WelcomeState] = None,
    shimmer_col: int = -1,
) -> Group:
    from rich.align import Align

    del agents  # Retained in the public renderer signature for compatibility.
    state = state or WelcomeState(repository=team_name)

    # Once a connection exists, the home screen is an operational checkpoint,
    # not an onboarding page. Keep the full product story for first use and
    # give returning users only their current state and one useful next action.
    if state.connected:
        value_limit = max(18, min(46, int(width or 100) - 18))
        items = []

        title = Text()
        title.append("SuperQode\n", style=brand_style(GRADIENT[3 % len(GRADIENT)]))
        items.append(title)

        workspace = Text()
        workspace.append("Current workspace\n", style=f"bold {THEME['text']}")
        rows = [
            ("Repository", state.repository or team_name),
        ]
        if state.git_branch:
            rows.append(("Branch", state.git_branch))
        rows.extend(
            [
                ("Harness", state.harness or "Not selected"),
                ("Agent/model", state.connection or state.runtime),
                ("Policy", f"Approval {state.approval or 'ask'}"),
            ]
        )
        if state.runtime and state.connection:
            rows.append(("Runtime", state.runtime))
        label_width = max(len(label) for label, _value in rows)
        for label, value in rows:
            workspace.append(f"{label:<{label_width}}  ", style=THEME["dim"])
            workspace.append(_truncate_middle(value, value_limit), style=THEME["text"])
            workspace.append("\n")
        items.append(workspace)

        command, description, color = _next_steps(state)[0]
        next_text = Text()
        next_text.append("Next  ", style=f"bold {THEME['text']}")
        next_text.append(command, style=f"bold {color}")
        if width is None or width >= 100:
            next_text.append(f"  {description}", style=THEME["muted"])
        next_text.append("  •  ", style=THEME["muted"])
        next_text.append(
            "Files & changes ↗",
            style=f"bold {THEME['pink']} {command_link('workspace-files')}",
        )
        next_text.append("  ", style=THEME["muted"])
        next_text.append("Ctrl+B", style=f"bold {THEME['cyan']} {command_link('workspace-files')}")
        next_text.append("\n")
        items.append(next_text)

        footer = Text()
        compact_footer = width is not None and width < 96
        if state.has_sessions and not compact_footer:
            footer.append(
                ":resume latest",
                style=f"bold {THEME['pink']} {command_link('resume-latest')}",
            )
            footer.append(" continue last · ", style=THEME["muted"])
            footer.append(
                ":sessions",
                style=f"bold {THEME['cyan']} {command_link('sessions')}",
            )
            footer.append(" browse · ", style=THEME["muted"])
        footer.append(":mux", style=f"bold {THEME['cyan']}")
        footer.append(" · ", style=THEME["muted"])
        footer.append(":remote", style=f"bold {THEME['purple']}")
        footer.append(" · ", style=THEME["muted"])
        footer.append(":factory studio", style=f"bold {THEME['purple']}")
        footer.append(" · ", style=THEME["muted"])
        footer.append(":voice", style=f"bold {THEME['cyan']}")
        footer.append(" · ", style=THEME["muted"])
        footer.append(":explore", style=f"bold {THEME['cyan']}")
        footer.append(" · ", style=THEME["muted"])
        if not compact_footer:
            footer.append(":theme", style=f"bold {THEME['cyan']} {command_link('theme')}")
            footer.append(" · ", style=THEME["muted"])
            footer.append(":tour", style=f"bold {THEME['cyan']}")
            footer.append(" · ", style=THEME["muted"])
            footer.append(":home", style=f"bold {THEME['cyan']}")
            footer.append(" · ", style=THEME["muted"])
        footer.append(":disconnect", style=f"bold {THEME['pink']}")
        items.append(footer)

        return Group(*items)

    # The full logo and operational table need approximately 62 columns.
    logo_lines = [line for line in ASCII_LOGO.strip().split("\n") if line]
    logo_width = max((len(line) for line in logo_lines), default=0)
    content_width = max(logo_width, 62)
    centered = width is None or width >= content_width
    narrow = width is not None and width < content_width
    align = "center" if centered else "left"

    def place(renderable):
        return Align.center(renderable) if centered else renderable

    items = []

    logo_text = Text()
    if narrow or (width is not None and width < logo_width):
        logo_text.append("SuperQode", style=brand_style(GRADIENT[3 % len(GRADIENT)]))
        logo_text.append("\n", style="")
    else:
        for i, line in enumerate(logo_lines):
            color = GRADIENT[i % len(GRADIENT)]
            if shimmer_col < 0:
                logo_text.append(f"{line}\n", style=brand_style(color))
            else:
                for col, ch in enumerate(line):
                    if ch == " ":
                        logo_text.append(ch)
                    else:
                        dist = abs((col - i * 2) - shimmer_col)
                        if dist <= 1:
                            logo_text.append(ch, style="bold #ffffff")
                        elif dist <= 3:
                            logo_text.append(ch, style="bold #f5d0fe")
                        else:
                            logo_text.append(ch, style=brand_style(color))
                logo_text.append("\n", style="")
    items.append(place(logo_text))

    desc_text = Text(justify=align)
    if width is None or width >= 48:
        headline = "THE HARNESS LAYER FOR CODING AGENTS"
    elif width >= 33:
        headline = "THE HARNESS LAYER"
    elif width >= 19:
        headline = "HARNESS LAYER"
    else:
        headline = "SUPERQODE"
    desc_text.append(f"{headline}\n", style=f"bold {THEME['text']}")
    if not narrow:
        desc_text.append(
            "Terminal-first · Any agent or model · Multi-agent (:mux) · Remote (:remote)\n",
            style=f"bold {THEME['purple']}",
        )
        desc_text.append(
            "Connect your coding agent or model, run a task, and review its work.\n",
            style=THEME["muted"],
        )
        desc_text.append(
            "Bring your own Tailscale for private mobile & Watch access (zero cloud relay).\n",
            style=THEME["dim"],
        )
    else:
        desc_text.append("Terminal-first · Any agent or model\n", style=f"bold {THEME['purple']}")
    items.append(place(desc_text))

    first_task = Text(justify=align)
    first_task.append(
        "Start your first task ↗",
        style=f"bold {THEME['cyan']} {command_link('trial')}",
    )
    if width is None or width >= 48:
        first_task.append("  :trial", style=THEME["muted"])
    first_task.append("\n", style="")
    items.append(place(first_task))

    if state.git_branch:
        branch_text = Text(justify=align)
        repo_name = Path(state.repository).name if state.repository else ""
        if repo_name:
            branch_text.append(repo_name, style=f"bold {THEME['text']}")
            branch_text.append("  ·  ", style=THEME["dim"])
        branch_text.append(f"⎇ {state.git_branch}\n", style=f"bold {THEME['cyan']}")
        items.append(place(branch_text))

    workspace_text = Text(justify=align)
    if state.has_sessions:
        label = state.last_session_label or "last session"
        workspace_text.append(
            "Continue last session",
            style=f"bold {THEME['pink']} {command_link('resume-latest')}",
        )
        workspace_text.append(f"  ·  {label}  ·  ", style=THEME["muted"])
        workspace_text.append(
            ":sessions",
            style=f"bold {THEME['cyan']} {command_link('sessions')}",
        )
        workspace_text.append(" browse\n", style=THEME["muted"])
        items.append(place(workspace_text))

    footer_text = Text(justify=align)
    footer_text.append(
        ":connect",
        style=f"bold {THEME['cyan']} {command_link('connect')}",
    )
    footer_text.append(" start  •  ", style=THEME["muted"])
    footer_text.append(":mux", style=f"bold {THEME['cyan']}")
    footer_text.append(" panes  •  ", style=THEME["muted"])
    footer_text.append(":remote", style=f"bold {THEME['purple']}")
    footer_text.append(" tailscale  •  ", style=THEME["muted"])
    footer_text.append(
        ":theme",
        style=f"bold {THEME['cyan']} {command_link('theme')}",
    )
    footer_text.append(" theme  •  ", style=THEME["muted"])
    footer_text.append(
        ":help",
        style=f"bold {THEME['cyan']} {command_link('help')}",
    )
    footer_text.append(" help", style=THEME["muted"])
    if width is None or width >= 88:
        footer_text.append("  •  ", style=THEME["muted"])
        footer_text.append(":factory studio", style=f"bold {THEME['purple']}")
        footer_text.append(" factory  •  ", style=THEME["muted"])
        footer_text.append(":voice", style=f"bold {THEME['cyan']}")
        footer_text.append(" dictate  •  ", style=THEME["muted"])
        footer_text.append(
            ":explore",
            style=f"bold {THEME['cyan']} {command_link('explore')}",
        )
        footer_text.append(" explore", style=THEME["muted"])
    items.append(place(footer_text))

    return Group(*items)


#: Harness ids whose product name is not simply the id capitalised.
_HARNESS_NAME_OVERRIDES = {
    "pipy": "PiPy",
    "prime-agent": "Prime Agent",
    "rlm": "RLM",
    "codegem": "CodeGem",
}


def _harness_display_name(name) -> str:
    """Human form of a harness id for TUI labels ("core" -> "Core")."""
    text = str(name or "").strip()
    if not text:
        return "-"
    override = _HARNESS_NAME_OVERRIDES.get(text.lower())
    return override or (text[:1].upper() + text[1:])
