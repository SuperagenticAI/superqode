"""1-click Git worktree isolation for parallel macOS & desktop coding agents.

Local credentials stay in the original checkout unless explicitly selected.
"""

from __future__ import annotations

from pathlib import Path
import os
import stat
import re
import shutil
import subprocess
import time

_SENSITIVE_CONFIGS = (".env", ".env.local", ".npmrc")
_VERSION_FILES = (".python-version", ".nvmrc")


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


def _copy_local_configs(repo_root: Path, target: Path, selected: list[str]) -> list[str]:
    copied: list[str] = []
    for name in (*_VERSION_FILES, *selected):
        # Never follow a symlink or overwrite a checked-in file. Use private
        # permissions even when the original is group-readable.
        try:
            with os.fdopen(
                os.open(repo_root / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
            ) as src:
                if not stat.S_ISREG(os.fstat(src.fileno()).st_mode):
                    continue
                fd = os.open(
                    target / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
                )
                with os.fdopen(fd, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                copied.append(name)
        except (FileNotFoundError, FileExistsError):
            continue
        except OSError as exc:
            if (repo_root / name).is_symlink():
                continue
            raise ValueError(f"Could not copy {name} to the new worktree") from exc
    return copied


def create(service, params: dict) -> dict:
    project_id = str(params.get("project") or "").strip()
    if not project_id:
        raise ValueError("Choose a project first.")
    root = service.project(project_id)
    if not _is_git_repo(root):
        raise ValueError("Worktree isolation requires a Git repository.")
    selected = params.get("copy_files", [])
    if not isinstance(selected, list) or any(name not in _SENSITIVE_CONFIGS for name in selected):
        raise ValueError("Select individual local configuration files")
    if (root / ".superqode").is_symlink() or (root / ".superqode/worktrees").is_symlink():
        raise ValueError("The worktree folder must stay inside this project")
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
    copied = _copy_local_configs(root, target, selected)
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
    from superqode.desk.store import git

    if target_path.parent != wt_root or wt_root != root / ".superqode" / "worktrees":
        raise PermissionError("Select a linked project worktree.")
    if not (target_path / ".git").is_file() or git(
        target_path, "status", "--porcelain", "--ignored"
    ):
        raise ValueError("Keep this worktree. It has changes or ignored local files.")
    head = git(target_path, "rev-parse", "HEAD")
    if git(root, "merge-base", "HEAD", head) != head:
        raise ValueError("Merge the branch before removing its worktree.")
    cmd = ["git", "worktree", "remove"]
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
