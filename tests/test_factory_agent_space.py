"""Tests for Multi-Repo Agent Spaces: creation, per-repo routing, impact discovery, and isolated worktrees."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from superqode.factory import agent_space


def _init_git_repo(path: Path, files: dict[str, str], env_content: str = "") -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(path), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@superqode.dev"], cwd=str(path), check=True)
    subprocess.run(["git", "config", "user.name", "SuperQode Test"], cwd=str(path), check=True)
    (path / ".gitignore").write_text(".env\n.superqode/\n", encoding="utf-8")
    for rel, content in files.items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(path), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(path), check=True, capture_output=True)
    if env_content:
        (path / ".env").write_text(env_content, encoding="utf-8")


def test_agent_space_multi_repo_routing_discovery_and_worktrees(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    core = tmp_path / "superqode"
    web = tmp_path / "superqode-web"
    sdk = tmp_path / "supergauge"

    _init_git_repo(
        core,
        {
            "pyproject.toml": '[project]\nname = "core"\n',
            "src/checkout.py": "def process_checkout():\n    return True\n",
        },
        env_content="LOCAL_FLAG=core\n",
    )
    _init_git_repo(
        web,
        {
            "package.json": json.dumps({"name": "web", "scripts": {"build": "vite build"}}),
            "src/DownloadPage.tsx": "export function DownloadPage() { return 'checkout'; }\n",
        },
        env_content="LOCAL_FLAG=web\n",
    )
    _init_git_repo(
        sdk,
        {
            "Cargo.toml": '[package]\nname = "sdk"\n',
            "src/lib.rs": "pub fn score() -> u32 { 100 }\n",
        },
    )

    saved = agent_space.save_space(
        "SuperQode Product",
        [
            {"id": "core", "path": str(core), "role": "Python engine", "harness": "codex-cli"},
            {
                "id": "web",
                "path": str(web),
                "role": "Marketing website",
                "harness": "claude-code",
                "depends_on": ["core"],
            },
            {"id": "sdk", "path": str(sdk), "role": "Rust scoring SDK", "harness": "workbench"},
        ],
    )
    assert saved["id"] == "superqode-product"
    by_id = {r["id"]: r for r in saved["repositories"]}
    assert by_id["core"]["verify"] == "pytest -q"
    assert by_id["web"]["verify"] == "npm run build"
    assert by_id["sdk"]["verify"] == "cargo test"
    assert by_id["core"]["harness"] == "codex-cli"
    assert by_id["web"]["harness"] == "claude-code"

    # Impact discovery should rank core and web ahead of unrelated Rust sdk
    impact = agent_space.discover_space_impact(
        "superqode-product",
        "Update checkout flow in Python engine and marketing website download page",
    )
    impacted_ids = [r["id"] for r in impact["impacted"]]
    assert "core" in impacted_ids
    assert "web" in impacted_ids
    assert "sdk" not in impacted_ids

    # Preparing a trial creates isolated worktrees in dependency waves with .env synced
    trial = agent_space.prepare_space_trial(
        "superqode-product",
        "Update checkout flow in Python engine and marketing website download page",
    )
    assert trial["wave_count"] == 2
    t_by_id = {r["id"]: r for r in trial["repositories"]}
    assert t_by_id["core"]["wave"] == 0
    assert t_by_id["web"]["wave"] == 1
    assert t_by_id["core"]["harness"] == "codex-cli"
    assert t_by_id["web"]["harness"] == "claude-code"
    core_wt = Path(t_by_id["core"]["worktree_path"])
    web_wt = Path(t_by_id["web"]["worktree_path"])
    assert core_wt.is_dir()
    assert web_wt.is_dir()
    assert (core_wt / ".env").read_text() == "LOCAL_FLAG=core\n"
    assert (web_wt / ".env").read_text() == "LOCAL_FLAG=web\n"

    # Runs list contains the trial
    runs = agent_space.list_space_runs("superqode-product")
    assert any(r["id"] == trial["id"] for r in runs)

    # Cleanup removes both worktrees cleanly without touching main checkouts
    cleaned = agent_space.cleanup_space_trial(trial["id"])
    assert set(cleaned["removed"]) == {"core", "web"}
    assert not core_wt.exists()
    assert not web_wt.exists()
    assert (core / "src" / "checkout.py").is_file()
    assert (web / "src" / "DownloadPage.tsx").is_file()

    # Delete space cleanly
    agent_space.delete_space("superqode-product")
    assert agent_space.list_spaces() == []
