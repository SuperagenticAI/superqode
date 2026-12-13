"""100%-SuperQode-UI Multi-Agent TUI Multiplexer engine, git worktrees, and OSC 7501 emitter."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import TextIO

VALID_PANE_STATES = ("idle", "running", "needs_attention", "done", "error")

STATUS_GLYPHS: dict[str, str] = {
    "needs_attention": "✋",
    "running": "⚡️",
    "done": "✅",
    "error": "⚠️",
    "idle": "○",
}

STATE_LABELS: dict[str, str] = {
    "needs_attention": "Needs you",
    "running": "Working",
    "done": "Done",
    "error": "Error",
    "idle": "Idle",
}

_STATE_PRIORITY: dict[str, int] = {
    "needs_attention": 4,
    "error": 3,
    "running": 2,
    "done": 1,
    "idle": 0,
}


def _slugify(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip().lower()).strip("-._")
    return (cleaned or fallback)[:40]


def _sanitize_osc(text: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f;]+", " ", text).strip()[:80]


class OSC7501Emitter:
    """Emit OSC 7501 agent-status sequences to supporting outer terminals."""

    def __init__(self, stream: TextIO | None = None, enabled: bool | None = None) -> None:
        self._stream = stream
        self._enabled_override = enabled
        self._last_payload: str = ""

    @property
    def enabled(self) -> bool:
        if self._enabled_override is not None:
            return self._enabled_override
        if os.environ.get("SUPERQODE_OSC7501", "1").strip().lower() in {"0", "false", "no", "off"}:
            return False
        stream = self._target_stream()
        if stream is None:
            return False
        try:
            return bool(stream.isatty())
        except Exception:
            return False

    def _target_stream(self) -> TextIO | None:
        if self._stream is not None:
            return self._stream
        return getattr(sys, "__stdout__", None) or sys.stdout

    def format_sequence(self, state: str, title: str, attention: int = 0, panes: int = 1) -> str:
        safe_state = state if state in VALID_PANE_STATES else "idle"
        safe_title = _sanitize_osc(title or "SuperQode")
        return f"\x1b]7501;state={safe_state};title={safe_title};attention={max(0, attention)};panes={max(1, panes)}\x07"

    def emit(self, state: str, title: str, attention: int = 0, panes: int = 1) -> bool:
        payload = self.format_sequence(state, title, attention=attention, panes=panes)
        if payload == self._last_payload:
            return False
        self._last_payload = payload
        if not self.enabled:
            return False
        stream = self._target_stream()
        if stream is None:
            return False
        try:
            stream.write(payload)
            stream.flush()
            return True
        except OSError:
            return False


class WorktreeManager:
    """Optional per-pane git worktree isolation under <repo>/.superqode/worktrees/."""

    @staticmethod
    def is_git_repo(repo_root: Path) -> bool:
        try:
            res = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                timeout=5,
            )
            return res.returncode == 0 and res.stdout.strip() == "true"
        except (OSError, subprocess.SubprocessError):
            return False

    @staticmethod
    def create(repo_root: Path, slug: str) -> tuple[Path, str]:
        if not WorktreeManager.is_git_repo(repo_root):
            raise ValueError("Git worktree isolation requires a git repository.")
        safe_slug = _slugify(slug, "pane")
        worktrees_dir = repo_root / ".superqode" / "worktrees"
        worktrees_dir.mkdir(parents=True, exist_ok=True)
        target = worktrees_dir / safe_slug
        branch = f"sq/mux-{safe_slug}"
        suffix = 1
        while target.exists():
            suffix += 1
            target = worktrees_dir / f"{safe_slug}-{suffix}"
            branch = f"sq/mux-{safe_slug}-{suffix}"
        res = subprocess.run(
            ["git", "worktree", "add", "-b", branch, str(target)],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode != 0:
            detail = (res.stderr or res.stdout).strip() or "git worktree add failed"
            raise RuntimeError(detail)
        return target, branch

    @staticmethod
    def diff_summary(worktree_path: Path) -> str:
        if not worktree_path.is_dir():
            return "Worktree directory not found."
        status = subprocess.run(
            ["git", "status", "--short"],
            cwd=str(worktree_path),
            capture_output=True,
            text=True,
            timeout=10,
        )
        stat = subprocess.run(
            ["git", "diff", "--stat"],
            cwd=str(worktree_path),
            capture_output=True,
            text=True,
            timeout=10,
        )
        parts = []
        if status.stdout.strip():
            parts.append("Status:\n" + status.stdout.strip())
        if stat.stdout.strip():
            parts.append("Diff:\n" + stat.stdout.strip())
        return "\n\n".join(parts) if parts else "Clean worktree (no uncommitted changes)."

    @staticmethod
    def remove(repo_root: Path, worktree_path: Path, force: bool = False) -> None:
        cmd = ["git", "worktree", "remove"]
        if force:
            cmd.append("--force")
        cmd.append(str(worktree_path))
        res = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode != 0:
            detail = (res.stderr or res.stdout).strip() or "git worktree remove failed"
            raise RuntimeError(detail)


@dataclass
class MuxPane:
    """One SuperQode agent pane inside the TUI multiplexer."""

    id: str
    title: str
    cwd: Path
    harness: str = "Core"
    model: str = ""
    worktree_branch: str = ""
    worktree_path: Path | None = None
    state: str = "idle"
    status_detail: str = ""
    draft: str = ""
    transcript: list[str] = field(default_factory=list)
    unread: bool = False
    updated_at: float = field(default_factory=time.time)

    @property
    def glyph(self) -> str:
        return STATUS_GLYPHS.get(self.state, "○")

    @property
    def state_label(self) -> str:
        return STATE_LABELS.get(self.state, "Idle")

    def append_line(self, line: str, max_lines: int = 200) -> None:
        text = line.strip()
        if not text:
            return
        self.transcript.append(text)
        if len(self.transcript) > max_lines:
            self.transcript = self.transcript[-max_lines:]
        self.updated_at = time.time()


class AgentMuxManager:
    """Manages concurrent SuperQode TUI panes, split/zoom layout, worktrees, and OSC 7501."""

    def __init__(
        self,
        repo_root: Path | None = None,
        osc_emitter: OSC7501Emitter | None = None,
    ) -> None:
        self.repo_root = (repo_root or Path.cwd()).resolve()
        self.osc = osc_emitter or OSC7501Emitter()
        self._counter = 1
        main_pane = MuxPane(id="1", title="Main", cwd=self.repo_root)
        self.panes: list[MuxPane] = [main_pane]
        self.active_id: str = "1"
        self.split_id: str | None = None
        self.zoomed: bool = False
        self.rail_visible: bool = False

    @property
    def active_pane(self) -> MuxPane:
        return self.get_pane(self.active_id) or self.panes[0]

    @property
    def split_pane(self) -> MuxPane | None:
        if self.zoomed or not self.split_id or self.split_id == self.active_id:
            return None
        return self.get_pane(self.split_id)

    def get_pane(self, pane_id: str) -> MuxPane | None:
        key = str(pane_id).strip()
        for pane in self.panes:
            if pane.id == key or pane.title.lower() == key.lower():
                return pane
        if key.isdigit():
            idx = int(key) - 1
            if 0 <= idx < len(self.panes):
                return self.panes[idx]
        return None

    def create_pane(
        self,
        title: str = "",
        harness: str = "",
        model: str = "",
        use_worktree: bool = False,
    ) -> MuxPane:
        self._counter += 1
        pid = str(self._counter)
        pane_title = title.strip() or f"Agent {pid}"
        cwd = self.repo_root
        wt_path: Path | None = None
        wt_branch = ""
        if use_worktree:
            wt_path, wt_branch = WorktreeManager.create(self.repo_root, f"{pane_title}-{pid}")
            cwd = wt_path
        pane = MuxPane(
            id=pid,
            title=pane_title,
            cwd=cwd,
            harness=harness or self.active_pane.harness,
            model=model or self.active_pane.model,
            worktree_branch=wt_branch,
            worktree_path=wt_path,
        )
        self.panes.append(pane)
        self.rail_visible = True
        self.active_id = pane.id
        self.emit_status()
        return pane

    def switch_to(self, selector: str, save_draft: str | None = None) -> MuxPane:
        target = self.get_pane(selector)
        if target is None:
            raise KeyError(f"Unknown pane: {selector}")
        if save_draft is not None:
            self.active_pane.draft = save_draft
        if self.split_id == target.id:
            self.split_id = self.active_id
        self.active_id = target.id
        target.unread = False
        self.emit_status()
        return target

    def next_attention_pane(self, save_draft: str | None = None) -> MuxPane | None:
        """Jump to the highest-priority pane needing attention, error, or unread completion."""
        candidates = [p for p in self.panes if p.id != self.active_id]
        if not candidates:
            return None
        for target_state in ("needs_attention", "error"):
            for pane in candidates:
                if pane.state == target_state:
                    return self.switch_to(pane.id, save_draft=save_draft)
        for pane in candidates:
            if pane.unread or pane.state == "done":
                return self.switch_to(pane.id, save_draft=save_draft)
        # Fallback: cycle to next pane in order
        idx = next((i for i, p in enumerate(self.panes) if p.id == self.active_id), 0)
        nxt = self.panes[(idx + 1) % len(self.panes)]
        return self.switch_to(nxt.id, save_draft=save_draft)

    def toggle_split(self, secondary_selector: str | None = None) -> MuxPane | None:
        if self.split_id and not secondary_selector:
            self.split_id = None
            return None
        if len(self.panes) < 2:
            prev_active = self.active_id
            created = self.create_pane(title="Split")
            self.active_id = prev_active
            self.split_id = created.id
            self.zoomed = False
            self.rail_visible = True
            return created
        if secondary_selector:
            target = self.get_pane(secondary_selector)
            if target is None:
                raise KeyError(f"Unknown pane: {secondary_selector}")
            if target.id == self.active_id:
                raise ValueError("Cannot split a pane with itself.")
            self.split_id = target.id
        else:
            other = next((p for p in self.panes if p.id != self.active_id), None)
            self.split_id = other.id if other else None
        self.zoomed = False
        self.rail_visible = True
        return self.split_pane

    def toggle_zoom(self) -> bool:
        self.zoomed = not self.zoomed
        return self.zoomed

    def toggle_rail(self) -> bool:
        self.rail_visible = not self.rail_visible
        return self.rail_visible

    def close_pane(
        self,
        selector: str | None = None,
        remove_worktree: bool = False,
        force: bool = False,
    ) -> MuxPane:
        if len(self.panes) <= 1:
            raise ValueError("Cannot close the last remaining pane.")
        target = self.get_pane(selector) if selector else self.active_pane
        if target is None:
            raise KeyError(f"Unknown pane: {selector}")
        if remove_worktree and target.worktree_path is not None:
            WorktreeManager.remove(self.repo_root, target.worktree_path, force=force)
        self.panes = [p for p in self.panes if p.id != target.id]
        if self.active_id == target.id:
            self.active_id = self.panes[0].id
        if self.split_id == target.id:
            self.split_id = None
        if len(self.panes) <= 1:
            self.rail_visible = False
            self.split_id = None
            self.zoomed = False
        self.emit_status()
        return target

    def update_pane_state(
        self,
        pane_id: str,
        state: str,
        detail: str = "",
        harness: str | None = None,
        model: str | None = None,
    ) -> MuxPane | None:
        pane = self.get_pane(pane_id)
        if pane is None:
            return None
        safe_state = state if state in VALID_PANE_STATES else "idle"
        prev_state = pane.state
        pane.state = safe_state
        pane.status_detail = detail
        if harness:
            pane.harness = harness
        if model is not None:
            pane.model = model
        if pane.id != self.active_id and safe_state in {"needs_attention", "done", "error"}:
            if prev_state != safe_state:
                pane.unread = True
        pane.updated_at = time.time()
        self.emit_status()
        return pane

    def attention_count(self) -> int:
        return sum(1 for p in self.panes if p.state == "needs_attention")

    def aggregate_state(self) -> tuple[str, str]:
        best = max(self.panes, key=lambda p: _STATE_PRIORITY.get(p.state, 0))
        if best.state == "needs_attention":
            return "needs_attention", f"{best.title}: {best.status_detail or 'Needs approval'}"
        if best.state == "error":
            return "error", f"{best.title}: {best.status_detail or 'Error'}"
        if best.state == "running":
            return "running", f"{best.title}: {best.harness}"
        if best.state == "done":
            return "done", f"{best.title}: Done"
        return "idle", f"SuperQode ({len(self.panes)} panes)"

    def emit_status(self) -> bool:
        state, title = self.aggregate_state()
        return self.osc.emit(
            state,
            title,
            attention=self.attention_count(),
            panes=len(self.panes),
        )
