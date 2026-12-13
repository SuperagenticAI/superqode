"""100%-SuperQode-UI Multi-Agent Attention Rail and Split Pane widgets."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Static

from superqode.app.constants import THEME
from superqode.app.mux import AgentMuxManager, MuxPane


class AttentionRailItem(Static):
    """Clickable pane row inside the left Attention Rail."""

    class Clicked(Message):
        def __init__(self, pane_id: str) -> None:
            super().__init__()
            self.pane_id = pane_id

    def __init__(self, pane: MuxPane, index: int, active: bool, split: bool) -> None:
        self.pane_id = pane.id
        content = self._render_card(pane, index, active, split)
        classes = "mux-rail-item"
        if active:
            classes += " mux-rail-active"
        elif split:
            classes += " mux-rail-split"
        if pane.state == "needs_attention":
            classes += " mux-rail-attention"
        super().__init__(content, classes=classes)

    @staticmethod
    def _render_card(pane: MuxPane, index: int, active: bool, split: bool) -> Text:
        color = {
            "needs_attention": THEME["warning"],
            "running": THEME["purple"],
            "done": THEME["green"],
            "error": THEME["error"],
            "idle": THEME["muted"],
        }.get(pane.state, THEME["muted"])

        text = Text()
        marker = "▸ " if active else ("◫ " if split else "  ")
        text.append(marker, style=f"bold {THEME['purple']}" if active else THEME["dim"])
        text.append(f"[{index}] ", style=THEME["dim"])
        text.append(f"{pane.glyph} ", style=f"bold {color}")
        title_style = f"bold {THEME['text']}" if (active or pane.unread) else THEME["text"]
        text.append(pane.title[:16], style=title_style)
        if pane.unread and not active:
            text.append(" •", style=f"bold {THEME['pink']}")
        text.append("\n")

        meta = f"    {pane.harness}"
        if pane.model:
            short_model = pane.model.split("/")[-1][:14]
            meta += f" · {short_model}"
        text.append(meta[:24], style=THEME["muted"])

        if pane.worktree_branch:
            text.append(f"\n    ⎇ {pane.worktree_branch[:18]}", style=THEME["link"])
        elif pane.state == "needs_attention":
            text.append(
                f"\n    {pane.status_detail or 'Needs you'}"[:24], style=f"bold {THEME['warning']}"
            )
        return text

    def on_click(self) -> None:
        self.post_message(self.Clicked(self.pane_id))


class AttentionRail(Vertical):
    """Left Attention Rail showing all SuperQode agent panes (✋ / ⚡️ / ✅ / ⚠️ / ○)."""

    class PaneSelected(Message):
        def __init__(self, pane_id: str) -> None:
            super().__init__()
            self.pane_id = pane_id

    def compose(self) -> ComposeResult:
        yield Static("", id="mux-rail-header")
        yield VerticalScroll(id="mux-rail-list")
        yield Static(":mux new · :mux next", id="mux-rail-footer")

    def refresh_from_mux(self, mux: AgentMuxManager) -> None:
        self.display = mux.rail_visible and not mux.zoomed
        attention = mux.attention_count()
        header = Text()
        header.append("◈ AGENTS ", style=f"bold {THEME['purple']}")
        header.append(f"({len(mux.panes)})", style=THEME["muted"])
        if attention:
            header.append(f"  ✋ {attention}", style=f"bold {THEME['warning']}")
        try:
            self.query_one("#mux-rail-header", Static).update(header)
            container = self.query_one("#mux-rail-list", VerticalScroll)
            container.remove_children()
            for idx, pane in enumerate(mux.panes, start=1):
                container.mount(
                    AttentionRailItem(
                        pane,
                        index=idx,
                        active=(pane.id == mux.active_id),
                        split=(pane.id == mux.split_id),
                    )
                )
        except Exception:
            pass

    def on_attention_rail_item_clicked(self, event: AttentionRailItem.Clicked) -> None:
        self.post_message(self.PaneSelected(event.pane_id))


class MuxSplitPane(Vertical):
    """Side-by-side secondary SuperQode pane for split-view multi-agent supervision."""

    class FocusRequested(Message):
        def __init__(self, pane_id: str) -> None:
            super().__init__()
            self.pane_id = pane_id

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._pane_id: str = ""

    def compose(self) -> ComposeResult:
        yield Static("", id="mux-split-header")
        with VerticalScroll(id="mux-split-scroll"):
            yield Static("", id="mux-split-body")

    def refresh_from_mux(self, mux: AgentMuxManager) -> None:
        pane = mux.split_pane
        if pane is None:
            self._pane_id = ""
            self.display = False
            return
        self._pane_id = pane.id
        self.display = True
        header = Text()
        header.append(f"◫ [{pane.id}] {pane.glyph} {pane.title}", style=f"bold {THEME['purple']}")
        header.append(f" · {pane.harness}", style=THEME["muted"])
        if pane.worktree_branch:
            header.append(f" · ⎇ {pane.worktree_branch}", style=THEME["link"])
        header.append("  (click to focus · :mux zoom)", style=THEME["dim"])

        body = Text()
        if pane.transcript:
            for line in pane.transcript[-40:]:
                body.append(line + "\n", style=THEME["text"])
        else:
            body.append(
                f"Ready in {pane.cwd}\n"
                "Click this pane or run `:mux switch "
                f"{pane.id}` to send prompts here.\n",
                style=THEME["muted"],
            )
        try:
            self.query_one("#mux-split-header", Static).update(header)
            self.query_one("#mux-split-body", Static).update(body)
        except Exception:
            pass

    def on_click(self) -> None:
        if self._pane_id:
            self.post_message(self.FocusRequested(self._pane_id))
