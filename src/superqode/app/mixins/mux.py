"""Multi-Agent TUI Multiplexer mixin (:mux commands, Attention Rail, split/zoom, OSC 7501)."""

from __future__ import annotations

from pathlib import Path
import shlex

from superqode.app.mux import AgentMuxManager, WorktreeManager
from superqode.widgets.mux_rail import AttentionRail, MuxSplitPane


class MuxMixin:
    """100%-SuperQode-UI Multi-Agent TUI Multiplexer commands and live state sync."""

    def _ensure_mux(self) -> AgentMuxManager:
        mux = getattr(self, "_mux", None)
        if mux is None:
            mux = AgentMuxManager(repo_root=Path.cwd())
            self._mux = mux
        return mux

    def _refresh_mux_ui(self) -> None:
        mux = self._ensure_mux()
        try:
            rail = self.query_one("#mux-rail", AttentionRail)
            rail.refresh_from_mux(mux)
        except Exception:
            pass
        try:
            split = self.query_one("#mux-split-pane", MuxSplitPane)
            split.refresh_from_mux(mux)
        except Exception:
            pass

    def _sync_mux_state(
        self,
        state: str | None = None,
        detail: str = "",
        harness: str | None = None,
        model: str | None = None,
    ) -> None:
        mux = self._ensure_mux()
        if state is None:
            pure = getattr(self, "_pure_mode", None)
            pending = []
            try:
                pending = pure.get_pending_approvals() if pure is not None else []
            except Exception:
                pass
            if getattr(self, "_awaiting_agent_question", False):
                state, detail = "needs_attention", "Answer needed"
            elif getattr(self, "_permission_pending", False) or pending:
                state, detail = "needs_attention", "Approval needed"
            elif getattr(self, "is_busy", False):
                state, detail = "running", "Working"
            else:
                prev = mux.active_pane.state
                state = "done" if prev == "running" else "idle"
        if harness is None:
            harness = (
                getattr(self, "current_agent", "") or getattr(self, "current_mode", "") or "Core"
            )
        if model is None:
            model = getattr(self, "current_model", "")
        mux.update_pane_state(mux.active_id, state, detail=detail, harness=harness, model=model)
        self._refresh_mux_ui()

    def _mux_current_draft(self) -> str:
        try:
            inp = self.query_one("#prompt-input")
            return str(getattr(inp, "value", "") or "")
        except Exception:
            return ""

    def _mux_restore_draft(self, text: str) -> None:
        try:
            inp = self.query_one("#prompt-input")
            inp.value = text
        except Exception:
            pass

    def _mux_switch_pane(self, selector: str, log=None) -> None:
        mux = self._ensure_mux()
        target = mux.switch_to(selector, save_draft=self._mux_current_draft())
        self._mux_restore_draft(target.draft)
        self._refresh_mux_ui()
        if log is not None:
            wt = f" · ⎇ {target.worktree_branch}" if target.worktree_branch else ""
            log.add_info(
                f"Switched to pane [{target.id}] {target.glyph} {target.title} ({target.harness}{wt})"
            )

    def on_attention_rail_pane_selected(self, event: AttentionRail.PaneSelected) -> None:
        try:
            log = self.query_one("#log")
        except Exception:
            log = None
        try:
            self._mux_switch_pane(event.pane_id, log=log)
        except Exception:
            pass

    def on_mux_split_pane_focus_requested(self, event: MuxSplitPane.FocusRequested) -> None:
        try:
            log = self.query_one("#log")
        except Exception:
            log = None
        try:
            self._mux_switch_pane(event.pane_id, log=log)
        except Exception:
            pass

    def _dispatch_mux(self, args: str, log, cmd: str = "", c: str = "") -> None:
        mux = self._ensure_mux()
        try:
            tokens = shlex.split(args) if args.strip() else []
        except ValueError:
            tokens = args.strip().split()
        sub = tokens[0].lower() if tokens else "list"
        rest = tokens[1:]

        if sub in {"help", "-h", "--help"}:
            log.add_info(
                "SuperQode Multi-Agent Multiplexer (:mux)\n"
                "  :mux list                        List all panes with ✋/⚡️/✅/⚠️ status\n"
                "  :mux new [name] [--worktree]     Open a new agent pane (optional git worktree)\n"
                "  :mux switch <id|name>            Switch active pane (preserves draft)\n"
                "  :mux next                        Jump to next pane needing attention (✋)\n"
                "  :mux split [id]                  Toggle side-by-side split view\n"
                "  :mux zoom                        Toggle zoomed focus mode\n"
                "  :mux rail                        Toggle the left Attention Rail\n"
                "  :mux diff [id]                   Show git diff summary for a worktree pane\n"
                "  :mux close [id] [--cleanup]      Close a pane (optionally remove worktree)\n"
                "  :mux cleanup [id] [--force]      Remove a pane's git worktree"
            )
            return

        if sub == "list":
            lines = [f"SuperQode Multiplexer · {len(mux.panes)} pane(s):"]
            for idx, pane in enumerate(mux.panes, start=1):
                marker = (
                    "▸" if pane.id == mux.active_id else ("◫" if pane.id == mux.split_id else " ")
                )
                wt = f" · ⎇ {pane.worktree_branch}" if pane.worktree_branch else ""
                unread = " (unread)" if pane.unread and pane.id != mux.active_id else ""
                lines.append(
                    f"  {marker} [{idx}] {pane.glyph} {pane.title} · {pane.harness}"
                    + (f" ({pane.model})" if pane.model else "")
                    + f" · {pane.state_label}{wt}{unread}"
                )
            log.add_info("\n".join(lines))
            self._refresh_mux_ui()
            return

        if sub == "new":
            use_worktree = "--worktree" in rest or "-w" in rest
            name_parts = [t for t in rest if t not in {"--worktree", "-w"}]
            title = " ".join(name_parts).strip()
            try:
                mux.active_pane.draft = self._mux_current_draft()
                pane = mux.create_pane(title=title, use_worktree=use_worktree)
                self._mux_restore_draft("")
                self._refresh_mux_ui()
                wt = (
                    f" in worktree {pane.worktree_path} (branch {pane.worktree_branch})"
                    if pane.worktree_path
                    else ""
                )
                log.add_info(f"Opened pane [{pane.id}] {pane.title}{wt}.")
            except Exception as exc:
                log.add_error(f"Could not create pane: {exc}")
            return

        if sub == "switch":
            if not rest:
                log.add_info("Usage: :mux switch <pane-id|number|name>")
                return
            try:
                self._mux_switch_pane(" ".join(rest), log=log)
            except KeyError as exc:
                log.add_error(str(exc))
            return

        if sub == "next":
            target = mux.next_attention_pane(save_draft=self._mux_current_draft())
            if target is None:
                log.add_info("Only one pane is open. Use `:mux new` to spawn another agent pane.")
                return
            self._mux_restore_draft(target.draft)
            self._refresh_mux_ui()
            log.add_info(
                f"Focused pane [{target.id}] {target.glyph} {target.title} ({target.state_label})."
            )
            return

        if sub == "split":
            selector = " ".join(rest).strip() or None
            try:
                secondary = mux.toggle_split(selector)
                self._refresh_mux_ui()
                if secondary is None:
                    log.add_info("Split view closed.")
                else:
                    log.add_info(
                        f"Split view active: [{mux.active_pane.id}] {mux.active_pane.title} ◫ [{secondary.id}] {secondary.title}"
                    )
            except Exception as exc:
                log.add_error(f"Split failed: {exc}")
            return

        if sub == "zoom":
            zoomed = mux.toggle_zoom()
            self._refresh_mux_ui()
            log.add_info("Zoomed active pane." if zoomed else "Restored multiplexer layout.")
            return

        if sub == "rail":
            visible = mux.toggle_rail()
            self._refresh_mux_ui()
            log.add_info("Attention Rail shown." if visible else "Attention Rail hidden.")
            return

        if sub == "diff":
            pane = mux.get_pane(rest[0]) if rest else mux.active_pane
            if pane is None:
                log.add_error(f"Unknown pane: {rest[0]}")
                return
            if pane.worktree_path is None:
                log.add_info(
                    f"Pane [{pane.id}] {pane.title} uses the main workspace (no separate worktree)."
                )
                return
            summary = WorktreeManager.diff_summary(pane.worktree_path)
            log.add_info(f"Worktree [{pane.id}] ⎇ {pane.worktree_branch}:\n{summary}")
            return

        if sub == "cleanup":
            force = "--force" in rest or "-f" in rest
            target_tokens = [t for t in rest if t not in {"--force", "-f"}]
            pane = mux.get_pane(target_tokens[0]) if target_tokens else mux.active_pane
            if pane is None:
                log.add_error(f"Unknown pane: {target_tokens[0]}")
                return
            if pane.worktree_path is None:
                log.add_info(f"Pane [{pane.id}] {pane.title} has no worktree to remove.")
                return
            try:
                WorktreeManager.remove(mux.repo_root, pane.worktree_path, force=force)
                removed_branch = pane.worktree_branch
                pane.worktree_path = None
                pane.worktree_branch = ""
                pane.cwd = mux.repo_root
                self._refresh_mux_ui()
                log.add_info(f"Removed worktree for pane [{pane.id}] (branch {removed_branch}).")
            except Exception as exc:
                log.add_error(f"Worktree cleanup failed: {exc}")
            return

        if sub == "close":
            cleanup = "--cleanup" in rest
            force = "--force" in rest or "-f" in rest
            target_tokens = [t for t in rest if t not in {"--cleanup", "--force", "-f"}]
            selector = target_tokens[0] if target_tokens else None
            try:
                closed = mux.close_pane(selector, remove_worktree=cleanup, force=force)
                self._mux_restore_draft(mux.active_pane.draft)
                self._refresh_mux_ui()
                log.add_info(f"Closed pane [{closed.id}] {closed.title}.")
            except Exception as exc:
                log.add_error(str(exc))
            return

        log.add_error(f"Unknown :mux subcommand '{sub}'. Try `:mux help`.")
