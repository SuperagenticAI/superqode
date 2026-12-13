"""Tests for the 100%-SuperQode-UI Multi-Agent TUI Multiplexer (:mux, worktrees, OSC 7501)."""

from __future__ import annotations

import io
from pathlib import Path
import subprocess

import pytest

from superqode.app.mixins.mux import MuxMixin
from superqode.app.mux import AgentMuxManager, OSC7501Emitter, WorktreeManager


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@superqode.dev"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.name", "SuperQode Test"], cwd=str(root), check=True)
    (root / "README.md").write_text("# Demo\n")
    subprocess.run(["git", "add", "README.md"], cwd=str(root), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), check=True, capture_output=True)


def test_osc7501_format_dedup_and_sanitization():
    buf = io.StringIO()
    osc = OSC7501Emitter(stream=buf, enabled=True)

    assert osc.emit("needs_attention", "Auth;Fix\nNow", attention=2, panes=3) is True
    assert (
        buf.getvalue()
        == "\x1b]7501;state=needs_attention;title=Auth Fix Now;attention=2;panes=3\x07"
    )

    # Identical payload is deduplicated
    assert osc.emit("needs_attention", "Auth;Fix\nNow", attention=2, panes=3) is False

    # Transition emits a fresh sequence
    assert osc.emit("running", "Auth Fix", attention=0, panes=3) is True
    assert "state=running;title=Auth Fix;attention=0;panes=3" in buf.getvalue()


def test_mux_lifecycle_attention_priority_split_and_zoom(tmp_path):
    buf = io.StringIO()
    mux = AgentMuxManager(repo_root=tmp_path, osc_emitter=OSC7501Emitter(stream=buf, enabled=True))

    assert len(mux.panes) == 1
    assert mux.rail_visible is False

    p2 = mux.create_pane(title="Auth", harness="CodeGem", model="gemini-3.5-flash")
    p3 = mux.create_pane(title="Tests", harness="Workbench", model="Amazon-FMR/Ergo")
    assert mux.rail_visible is True
    assert mux.active_id == p3.id

    # Save draft on pane 3, switch back to pane 1
    mux.switch_to("1", save_draft="unfinished test prompt")
    assert mux.active_id == "1"
    assert p3.draft == "unfinished test prompt"

    # Background panes transition: p3 finishes (done), p2 needs approval (✋)
    mux.update_pane_state(p3.id, "done", detail="Tests passed")
    mux.update_pane_state(p2.id, "needs_attention", detail="Approve shell command")
    assert p2.unread is True
    assert p3.unread is True
    assert mux.attention_count() == 1
    assert "state=needs_attention" in buf.getvalue()

    # next_attention_pane prioritizes ✋ needs_attention over ✅ done
    jumped = mux.next_attention_pane(save_draft="main draft")
    assert jumped is not None and jumped.id == p2.id
    assert p2.unread is False
    assert mux.get_pane("1").draft == "main draft"

    # Split and zoom
    secondary = mux.toggle_split(p3.id)
    assert secondary is not None and secondary.id == p3.id
    assert mux.split_pane is not None and mux.split_pane.id == p3.id

    assert mux.toggle_zoom() is True
    assert mux.split_pane is None  # Hidden while zoomed
    assert mux.toggle_zoom() is False
    assert mux.split_pane is not None

    # Close panes cleanly, refusing to close the last one
    mux.close_pane(p3.id)
    mux.close_pane(p2.id)
    assert len(mux.panes) == 1
    assert mux.rail_visible is False
    with pytest.raises(ValueError, match="last remaining pane"):
        mux.close_pane("1")


def test_mux_real_git_worktree_create_diff_and_cleanup(tmp_path):
    _init_git_repo(tmp_path)
    mux = AgentMuxManager(repo_root=tmp_path, osc_emitter=OSC7501Emitter(enabled=False))

    pane = mux.create_pane(title="Feature X", use_worktree=True)
    assert pane.worktree_path is not None
    assert pane.worktree_path.is_dir()
    assert pane.worktree_branch.startswith("sq/mux-feature-x")
    assert (pane.worktree_path / "README.md").is_file()

    # Modify a file inside the isolated worktree without touching main repo
    (pane.worktree_path / "README.md").write_text("# Demo\nUpdated in worktree\n")
    assert (tmp_path / "README.md").read_text() == "# Demo\n"

    summary = WorktreeManager.diff_summary(pane.worktree_path)
    assert "README.md" in summary

    # Close pane and remove worktree
    wt_path = pane.worktree_path
    mux.close_pane(pane.id, remove_worktree=True, force=True)
    assert not wt_path.exists()


class _FakeLog:
    def __init__(self) -> None:
        self.infos: list[str] = []
        self.errors: list[str] = []

    def add_info(self, msg: str) -> None:
        self.infos.append(msg)

    def add_error(self, msg: str) -> None:
        self.errors.append(msg)


class _DummyMuxApp(MuxMixin):
    def __init__(self, root: Path) -> None:
        self._mux = AgentMuxManager(repo_root=root, osc_emitter=OSC7501Emitter(enabled=False))
        self.current_agent = ""
        self.current_mode = "Core"
        self.current_model = "Amazon-FMR/Ergo"
        self.is_busy = False


def test_mux_command_dispatch(tmp_path):
    app = _DummyMuxApp(tmp_path)
    log = _FakeLog()

    app._dispatch_mux(":mux", "help", log)
    assert any(":mux new" in m for m in log.infos)

    app._dispatch_mux(":mux", "new Backend", log)
    assert len(app._mux.panes) == 2

    app._dispatch_mux(":mux", "split 1", log)
    assert app._mux.split_id == "1"

    app._dispatch_mux(":mux", "zoom", log)
    assert app._mux.zoomed is True

    app._dispatch_mux(":mux", "list", log)
    assert any("Backend" in m for m in log.infos)

    app._dispatch_mux(":mux", "close 2", log)
    assert len(app._mux.panes) == 1
    assert not log.errors


@pytest.mark.asyncio
async def test_superqode_app_mounts_mux_rail_and_split_pane():
    from superqode.app_main import SuperQodeApp
    from superqode.widgets.mux_rail import AttentionRail, MuxSplitPane

    app = SuperQodeApp()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        rail = app.query_one("#mux-rail", AttentionRail)
        split = app.query_one("#mux-split-pane", MuxSplitPane)
        log = app.query_one("#log")

        # Hidden by default with 1 pane (zero visual clutter)
        assert rail.display is False
        assert split.display is False

        # :mux new opens a 2nd pane and shows the Attention Rail
        app._dispatch_mux(":mux", "new Auth", log)
        await pilot.pause()
        assert rail.display is True
        assert len(app._mux.panes) == 2

        # :mux split shows side-by-side split pane
        app._dispatch_mux(":mux", "split", log)
        await pilot.pause()
        assert split.display is True

        # :mux zoom hides rail and split pane for focused view
        app._dispatch_mux(":mux", "zoom", log)
        await pilot.pause()
        assert rail.display is False
        assert split.display is False
