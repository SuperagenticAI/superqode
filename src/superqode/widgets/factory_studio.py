"""Full-screen Terminal Factory Studio (Attention Inbox + Live Workflow Flowchart)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, ListItem, ListView, Static

from superqode.factory.definition import load_factory
from superqode.factory.delivery import (
    build_delivery_preview,
    deliver_direct_main,
    deliver_pull_request,
)
from superqode.factory.inbox import BUCKET_ORDER, collect_inbox
from superqode.factory.runtime import factory_store


def render_workflow_flowchart(root: Path, work_order_id: str = "") -> str:
    """Render a clean Unicode workflow flowchart with live stage statuses."""
    status_by_stage: dict[str, str] = {}
    if work_order_id:
        try:
            order = factory_store(root, read_only=True).get(work_order_id)
            for task in order.tasks:
                status_by_stage[task.task_id] = task.status.value
        except Exception:
            pass

    try:
        definition = load_factory(root=root)
        if definition.legacy:
            return "Routing-only factory.yaml (run `sq factory init` for a full workflow)."
        stages = definition.data["orchestration"]["stages"]
        delivery_mode = (definition.data["governance"].get("delivery") or {}).get(
            "mode"
        ) or "local_apply"
    except Exception as exc:
        return f"No valid .superqode/factory.yaml found ({exc})"

    glyphs = {
        "succeeded": "✓",
        "skipped": "↷",
        "running": "●",
        "waiting_for_human": "⏸",
        "failed": "✗",
        "blocked": "!",
        "pending": "○",
    }

    lines = [
        f"Workflow: {definition.data['metadata']['name']}   Delivery: {delivery_mode}",
        "",
    ]
    for idx, stage in enumerate(stages):
        sid = stage["id"]
        role = stage["role"]
        state = status_by_stage.get(sid, "pending")
        glyph = glyphs.get(state, "○")
        deps = stage.get("depends_on") or []
        gate = " [GATE]" if stage.get("human_gate") else ""
        cond = (
            f" [when {stage['when']['input']}={stage['when']['equals']}]"
            if stage.get("when")
            else ""
        )
        dep_label = f" ← {', '.join(deps)}" if deps else ""
        connector = "  │\n  ▼\n" if idx > 0 else ""
        lines.append(f"{connector}  [{glyph} {sid}] ({role}){gate}{cond}{dep_label}")
    lines.append("  │\n  ▼\n  [🛡 SuperGauge Protected Verification] → " + delivery_mode.upper())
    return "\n".join(lines)


class _InboxListItem(ListItem):
    def __init__(self, item: dict[str, Any]) -> None:
        self.item = item
        wo = item.get("work_order_id") or item.get("proposal_id") or ""
        verdict = f" [{item['verdict'].upper()}]" if item.get("verdict") else ""
        risk = f" ({item['merge_risk']})" if item.get("merge_risk") else ""
        label = (
            f"{item['bucket'].replace('_', ' ').upper()} · {wo}{verdict}{risk}\n  {item['title']}"
        )
        super().__init__(Static(label))


class FactoryStudioScreen(Screen):
    """Keyboard-first Factory Studio screen for the Attention Inbox and live flowchart."""

    BINDINGS = [
        Binding("q", "close_studio", "Close"),
        Binding("escape", "close_studio", "Close"),
        Binding("r", "refresh_inbox", "Refresh"),
        Binding("a", "approve_gate", "Approve Gate"),
        Binding("h", "hold_gate", "Hold Gate"),
        Binding("s", "ship_direct_main", "Ship Main"),
        Binding("p", "open_pr_branch", "Open PR Branch"),
        Binding("e", "show_economics", "Economics"),
    ]

    DEFAULT_CSS = """
    FactoryStudioScreen {
        background: $surface;
    }
    #studio-summary {
        height: 3;
        padding: 0 2;
        content-align: left middle;
        background: $boost;
        color: $text;
        text-style: bold;
    }
    #studio-body {
        height: 1fr;
    }
    #inbox-pane {
        width: 46%;
        border-right: solid $primary 30%;
        padding: 1;
    }
    #detail-pane {
        width: 54%;
        padding: 1 2;
    }
    #flowchart-box {
        height: auto;
        padding: 1;
        border: round $primary 40%;
        margin-bottom: 1;
    }
    #item-detail {
        height: 1fr;
        padding: 1;
        border: round $accent 40%;
    }
    #studio-status {
        height: 1;
        padding: 0 2;
        color: $success;
    }
    """

    def __init__(self, project_root: str | Path = ".") -> None:
        super().__init__()
        self.project_root = Path(project_root).resolve()
        self._items: list[dict[str, Any]] = []
        self._selected: dict[str, Any] | None = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        yield Static("Factory Studio · Loading Attention Inbox...", id="studio-summary")
        with Horizontal(id="studio-body"):
            with Vertical(id="inbox-pane"):
                yield Static("Attention Inbox", classes="pane-title")
                yield ListView(id="inbox-list")
            with Vertical(id="detail-pane"):
                yield Static(render_workflow_flowchart(self.project_root), id="flowchart-box")
                yield Static(
                    "Select an item to inspect SuperGauge evidence and delivery actions.",
                    id="item-detail",
                )
        yield Static("", id="studio-status")
        yield Footer()

    def on_mount(self) -> None:
        self.action_refresh_inbox()

    def action_close_studio(self) -> None:
        if len(self.app.screen_stack) > 1:
            self.app.pop_screen()
        else:
            self.app.exit()

    def action_refresh_inbox(self) -> None:
        data = collect_inbox(self.project_root)
        self._items = data["items"]
        counts = data["counts"]
        summary = (
            f"Factory Studio · Inbox: {data['total']}  "
            f"(Answer: {counts['needs_answer']} · Gates: {counts['needs_gate']} · "
            f"Releases: {counts['needs_release']} · Learn: {counts['learn_proposals']} · Findings: {counts['trace_findings']})"
        )
        self.query_one("#studio-summary", Static).update(summary)
        lv = self.query_one("#inbox-list", ListView)
        lv.clear()
        for item in self._items:
            lv.append(_InboxListItem(item))
        if self._items:
            self._select_item(self._items[0])
        else:
            self._selected = None
            self.query_one("#flowchart-box", Static).update(
                render_workflow_flowchart(self.project_root)
            )
            self.query_one("#item-detail", Static).update(
                "Inbox zero — no Factory WorkOrders are currently waiting on human attention."
            )

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if isinstance(event.item, _InboxListItem):
            self._select_item(event.item.item)

    def _select_item(self, item: dict[str, Any]) -> None:
        self._selected = item
        wo_id = str(item.get("work_order_id") or "")
        self.query_one("#flowchart-box", Static).update(
            render_workflow_flowchart(self.project_root, wo_id)
        )
        lines = [
            f"Item:     {item['title']}",
            f"Bucket:   {item['bucket']}",
            f"WorkOrder:{' ' + wo_id if wo_id else ' (proposal)'}",
            f"Goal:     {item.get('goal', '')}",
            f"Delivery: {item.get('delivery_mode', 'local_apply')}",
        ]
        if item.get("verdict"):
            lines.append(
                f"Gauge:    {item['verdict'].upper()} (level={item.get('highest_level') or 'n/a'}, "
                f"merge_risk={item.get('merge_risk', 'n/a')})"
            )
        if item.get("detail"):
            lines.append(f"Detail:   {item['detail']}")
        if wo_id:
            try:
                preview = build_delivery_preview(wo_id, root=self.project_root)
                lines.append(f"Branch:   {preview['suggested_branch']}")
                lines.append(f"Owner:    {preview['owner']}")
                if preview["blockers"]:
                    lines.append("Blockers: " + "; ".join(preview["blockers"][:3]))
            except Exception:
                pass
        self.query_one("#item-detail", Static).update("\n".join(lines))

    def _set_status(self, message: str) -> None:
        self.query_one("#studio-status", Static).update(message)

    def action_approve_gate(self) -> None:
        self._decide_selected_gate("approved")

    def action_hold_gate(self) -> None:
        self._decide_selected_gate("rejected")

    def _decide_selected_gate(self, decision: str) -> None:
        if not self._selected or self._selected.get("bucket") != "needs_gate":
            self._set_status("Select a Gate Approval item first.")
            return
        wo_id = self._selected["work_order_id"]
        task_id = self._selected["task_id"]
        try:
            store = factory_store(self.project_root)
            order = store.get(wo_id)
            task = next(t for t in order.tasks if t.task_id == task_id)
            gate_digest = str(task.metadata.get("gate_digest") or "")
            store.decide_gate(
                wo_id,
                task_id,
                expected_digest=gate_digest,
                decision=decision,
                actor="tui-studio",
                reason=f"Decided from Terminal Factory Studio ({decision})",
            )
            self._set_status(f"Gate '{task_id}' on {wo_id}: {decision}")
            self.action_refresh_inbox()
        except Exception as exc:
            self._set_status(f"Gate decision failed: {exc}")

    def action_ship_direct_main(self) -> None:
        if not self._selected or not self._selected.get("work_order_id"):
            self._set_status("Select a verified WorkOrder first.")
            return
        wo_id = self._selected["work_order_id"]
        try:
            res = deliver_direct_main(
                wo_id,
                root=self.project_root,
                push=False,
                require_approval=True,
            )
            self._set_status(f"Shipped {wo_id} to {res['branch']} ({res['commit'][:10]})")
            self.action_refresh_inbox()
        except Exception as exc:
            self._set_status(f"Ship blocked: {exc}")

    def action_open_pr_branch(self) -> None:
        if not self._selected or not self._selected.get("work_order_id"):
            self._set_status("Select a verified WorkOrder first.")
            return
        wo_id = self._selected["work_order_id"]
        try:
            res = deliver_pull_request(
                wo_id,
                root=self.project_root,
                push=False,
                open_pr=False,
            )
            self._set_status(f"Prepared PR branch {res['branch']} ({res['commit'][:10]})")
            self.action_refresh_inbox()
        except Exception as exc:
            self._set_status(f"PR delivery blocked: {exc}")

    def action_show_economics(self) -> None:
        from superqode.factory.economics import compute_economics, display_cost

        try:
            data = compute_economics(self.project_root, days=30)
            kpis = data["kpis"]
            lines = [
                f"Factory Economics (30d · {data['total_runs']} runs · {data['verified_ships']} SuperGauge ships)",
                f"  Cost / Ship    : {display_cost(kpis['cost_per_ship_usd'])}  "
                f"(reported {display_cost(kpis['total_cost_usd'])}, {kpis['cost_covered_runs']}/{data['total_runs']} runs covered)",
                f"  Avg Cycle Time : {kpis['avg_cycle_seconds']:.1f}s",
                f"  Ship Rate      : {kpis['ship_rate'] * 100:.1f}%   Path Adherence: {kpis['path_adherence_rate'] * 100:.1f}%",
                f"  Rework Loops   : {kpis['avg_rework_loops']:.2f}   Human Gates: {kpis['human_gates_decided']}",
            ]
            for row in data["by_harness"]:
                star = " ★" if row["pareto_optimal"] else ""
                lines.append(
                    f"  • {row['key']}: ship={row['ship_rate'] * 100:.0f}% "
                    f"cost={display_cost(row['avg_cost_usd'])} ({row['cost_covered_runs']}/{row['runs']} covered){star}"
                )
            self.query_one("#item-detail", Static).update("\n".join(lines))
            self._set_status("Loaded 30-day Factory Economics.")
        except Exception as exc:
            self._set_status(f"Economics error: {exc}")


class _StandaloneFactoryStudioApp(App):
    TITLE = "SuperQode Factory Studio"

    def __init__(self, project_root: str | Path = ".") -> None:
        super().__init__()
        self.project_root = Path(project_root).resolve()

    def on_mount(self) -> None:
        self.push_screen(FactoryStudioScreen(self.project_root))


def run_factory_studio_tui(project_root: str | Path = ".") -> None:
    """Launch the standalone Terminal Factory Studio application."""
    _StandaloneFactoryStudioApp(project_root).run()
