"""1-click Git worktree isolation for parallel macOS & desktop coding agents.

Spawns an isolated checkout under <repo>/.superqode/worktrees/<slug> on branch
sq/wt-<slug> and copies common gitignored local env/config files so builds and
tests pass immediately inside the parallel workspace.
"""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import time

_SAFE_LOCAL_CONFIGS = (
    ".env",
    ".env.local",
    ".npmrc",
    ".python-version",
    ".nvmrc",
)


def _slug(label: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", (label or "").strip().lower()).strip("-._")
    if not cleaned:
        cleaned = f"agent-{int(time.time()) % 100000}"
    return cleaned[:36]


def _is_git_repo(root: Path) -> bool:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0 and res.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def _copy_local_configs(repo_root: Path, target: Path) -> list[str]:
    copied: list[str] = []
    for name in _SAFE_LOCAL_CONFIGS:
        src = repo_root / name
        dst = target / name
        if src.is_file() and not src.is_symlink() and not dst.exists():
            try:
                shutil.copy2(src, dst)
                copied.append(name)
            except OSError:
                pass
    return copied


def create(service, params: dict) -> dict:
    project_id = str(params.get("project") or "").strip()
    if not project_id:
        raise ValueError("Choose a project first.")
    root = service.project(project_id)
    if not _is_git_repo(root):
        raise ValueError("Worktree isolation requires a Git repository.")
    slug = _slug(str(params.get("name") or ""))
    wt_root = root / ".superqode" / "worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)
    target = wt_root / slug
    branch = f"sq/wt-{slug}"
    n = 1
    while target.exists():
        n += 1
        target = wt_root / f"{slug}-{n}"
        branch = f"sq/wt-{slug}-{n}"
    res = subprocess.run(
        ["git", "worktree", "add", "-b", branch, str(target)],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=25,
    )
    if res.returncode != 0:
        detail = (res.stderr or res.stdout).strip() or "git worktree add failed"
        raise RuntimeError(detail)
    copied = _copy_local_configs(root, target)
    opened = service.open_project(str(target))
    return {
        "project": opened["id"],
        "path": str(target),
        "branch": branch,
        "name": target.name,
        "copied_configs": copied,
        "source_project": project_id,
    }


def list_worktrees(service, params: dict) -> dict:
    project_id = str(params.get("project") or "").strip()
    if not project_id:
        return {"worktrees": []}
    root = service.project(project_id)
    wt_root = root / ".superqode" / "worktrees"
    if not wt_root.is_dir():
        return {"worktrees": []}
    rows = []
    for child in sorted(wt_root.iterdir()):
        if not child.is_dir():
            continue
        branch = ""
        dirty = False
        try:
            b = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                cwd=str(child),
                capture_output=True,
                text=True,
                timeout=5,
            )
            branch = b.stdout.strip() if b.returncode == 0 else ""
            s = subprocess.run(
                ["git", "status", "--short"],
                cwd=str(child),
                capture_output=True,
                text=True,
                timeout=5,
            )
            dirty = bool(s.stdout.strip()) if s.returncode == 0 else False
        except (OSError, subprocess.SubprocessError):
            pass
        rows.append(
            {
                "name": child.name,
                "path": str(child),
                "branch": branch,
                "dirty": dirty,
            }
        )
    return {"worktrees": rows}


def remove(service, params: dict) -> dict:
    project_id = str(params.get("project") or "").strip()
    target_path = Path(str(params.get("path") or "")).resolve()
    force = bool(params.get("force"))
    if not project_id or not target_path:
        raise ValueError("Provide project and worktree path.")
    root = service.project(project_id)
    wt_root = (root / ".superqode" / "worktrees").resolve()
    try:
        target_path.relative_to(wt_root)
    except ValueError as exc:
        raise PermissionError(
            "Only SuperQode worktrees under .superqode/worktrees/ can be removed."
        ) from exc
    cmd = ["git", "worktree", "remove"]
    if force:
        cmd.append("--force")
    cmd.append(str(target_path))
    res = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=20)
    if res.returncode != 0:
        detail = (res.stderr or res.stdout).strip() or "git worktree remove failed"
        raise RuntimeError(detail)
    return {"removed": str(target_path)}


def handle(service, method: str, params: dict) -> dict:
    if method == "worktree.create":
        return create(service, params)
    if method == "worktree.list":
        return list_worktrees(service, params)
    if method == "worktree.remove":
        return remove(service, params)
    raise ValueError(f"Unknown worktree method: {method}")
