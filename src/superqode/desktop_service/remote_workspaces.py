"""Sandboxed Mac workspace roots, folder browsing, and project creation for iOS companion."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

from .remote_access import text

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_BLOCKED_NAMES = frozenset(
    {
        "Library",
        "Keychains",
        "Applications",
        "System",
        "Volumes",
        "Trash",
        ".Trash",
        ".ssh",
        ".aws",
        ".gnupg",
        ".kube",
        ".docker",
        ".config",
        ".superqode",
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
    }
)
_STANDARD_DEV_DIRS = ("SuperQode", "Projects", "Developer", "Code", "Workspace", "oss")


def default_create_root() -> Path:
    return Path.home() / "SuperQode"


def _is_blocked_component(name: str) -> bool:
    return not name or name.startswith(".") or name in _BLOCKED_NAMES


def _safe_resolved(path: Path) -> Path | None:
    try:
        return path.expanduser().resolve(strict=False)
    except OSError:
        return None


def _within_root(target: Path, root: Path) -> bool:
    try:
        rel = target.relative_to(root)
    except ValueError:
        return False
    for part in rel.parts:
        if _is_blocked_component(part):
            return False
    return True


def approved_roots(access) -> list[dict]:
    """Return approved Mac roots: ~/SuperQode + custom roots + parent dirs of opened projects + optional ~."""
    cfg = access.config
    allow_home = bool(cfg.get("allow_home_browse", False))
    custom = cfg.get("workspace_roots") or []
    home = _safe_resolved(Path.home())
    default_root = _safe_resolved(default_create_root())

    candidates: list[tuple[Path, str, bool]] = []
    if default_root is not None:
        candidates.append((default_root, "SuperQode", True))

    for raw in custom:
        if isinstance(raw, str) and raw.strip():
            resolved = _safe_resolved(Path(raw.strip()))
            if resolved is not None and resolved.exists() and resolved.is_dir():
                candidates.append((resolved, resolved.name or str(resolved), False))

    # Auto-discover parent directories of projects already opened in SuperQode on this Mac
    try:
        rows = access.service._all("SELECT path FROM projects ORDER BY opened DESC LIMIT 20")
    except Exception:
        rows = []
    for row in rows:
        raw_path = row.get("path") or ""
        if not raw_path:
            continue
        parent = _safe_resolved(Path(raw_path).parent)
        if (
            parent is not None
            and parent.is_dir()
            and parent != home
            and not _is_blocked_component(parent.name)
        ):
            candidates.append((parent, parent.name, False))

    # Standard developer folders if they already exist on this Mac
    if home is not None:
        for name in _STANDARD_DEV_DIRS:
            cand = home / name
            if cand.is_dir():
                candidates.append((cand.resolve(), name, name == "SuperQode"))
        if allow_home:
            candidates.append((home, "Home (~)", False))

    seen: set[str] = set()
    out: list[dict] = []
    for path, label, is_default in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": key,
                "name": label,
                "path": key,
                "exists": path.is_dir(),
                "default_create": is_default,
            }
        )
    return out


def roots_status(access) -> dict:
    return {
        "allow_home": bool(access.config.get("allow_home_browse", False)),
        "custom_roots": list(access.config.get("workspace_roots") or []),
        "default_root": str(default_create_root()),
        "roots": approved_roots(access),
    }


def configure_roots(access, params: dict) -> dict:
    """Mac-only configuration of approved mobile workspace roots."""
    if "allow_home" in params:
        access.config["allow_home_browse"] = bool(params["allow_home"])
    if "custom_roots" in params and isinstance(params["custom_roots"], list):
        cleaned = []
        for raw in params["custom_roots"]:
            if not isinstance(raw, str) or not raw.strip():
                continue
            resolved = _safe_resolved(Path(raw.strip()))
            if resolved is not None and resolved.is_dir():
                if str(resolved) not in cleaned:
                    cleaned.append(str(resolved))
        access.config["workspace_roots"] = cleaned[:12]
    access._save()
    return roots_status(access)


def _check_in_approved_roots(access, target: Path) -> Path:
    resolved = _safe_resolved(target)
    if resolved is None:
        raise PermissionError("Invalid folder path")
    for item in approved_roots(access):
        root = Path(item["path"])
        if resolved == root or _within_root(resolved, root):
            return resolved
    raise PermissionError("This folder is outside the Mac's approved mobile workspace roots")


def browse(access, device, params: dict) -> dict:
    raw_path = params.get("path") if isinstance(params.get("path"), str) else ""
    roots = approved_roots(access)
    if not raw_path.strip():
        return {"path": "", "roots": roots, "entries": []}
    target = _check_in_approved_roots(access, Path(raw_path))
    if not target.exists():
        # Default ~/SuperQode may not exist yet until first project creation
        if target == _safe_resolved(default_create_root()):
            return {"path": str(target), "parent": "", "roots": roots, "entries": []}
        raise ValueError("Folder does not exist on this Mac")
    if not target.is_dir():
        raise ValueError("Selected path is not a folder")

    shared_by_path: dict[str, str] = {}
    for prof in access.profiles(device):
        pid = prof.get("project") or ""
        try:
            shared_by_path[str(access.service.project(pid).resolve())] = pid
        except Exception:
            pass

    entries: list[dict] = []
    try:
        children = sorted(target.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        raise PermissionError(f"Cannot read folder: {exc}") from exc

    for child in children:
        if _is_blocked_component(child.name):
            continue
        if child.is_symlink():
            resolved_child = _safe_resolved(child)
            if resolved_child is None or not _within_root(resolved_child, target):
                continue
        if not child.is_dir():
            continue
        cpath = str(child.resolve())
        pid = shared_by_path.get(cpath, "")
        entries.append(
            {
                "id": cpath,
                "name": child.name,
                "path": cpath,
                "is_git": (child / ".git").exists(),
                "shared": bool(pid),
                "project_id": pid,
            }
        )
        if len(entries) >= 80:
            break

    parent_path = ""
    parent = target.parent
    if parent != target:
        for item in roots:
            root = Path(item["path"])
            if parent == root or _within_root(parent, root):
                parent_path = str(parent)
                break

    return {
        "path": str(target),
        "name": target.name or str(target),
        "parent": parent_path,
        "roots": roots,
        "entries": entries,
    }


def _share_opened_project(access, device, path: Path) -> dict:
    opened = access.service.open_project(str(path))
    pid = opened["id"]
    existing = next((p for p in access.profiles(device) if p["project"] == pid), None)
    if existing:
        return {
            "project": pid,
            "profile": existing["id"],
            "name": opened["name"],
            "path": str(path),
        }

    # Reuse the device's first existing profile connection (harness/provider/model) or default to core
    device_profiles = access.profiles(device)
    template = device_profiles[0] if device_profiles else {}
    harness = template.get("harness") or "core"
    provider = template.get("provider") or "agent"
    model = template.get("model") or ""
    local_only = bool(template.get("local_only", False))

    profile = access.handle(
        "remote.profiles.save",
        {
            "project": pid,
            "name": opened["name"],
            "harness": harness,
            "provider": provider,
            "model": model,
            "local_only": local_only,
            "source": "companion",
        },
    )
    access.handle(
        "remote.devices.grant",
        {"id": device["id"], "profile": profile["id"], "allow": True},
    )
    access._audit(device["id"], "projects.open", str(path))
    return {"project": pid, "profile": profile["id"], "name": opened["name"], "path": str(path)}


def open_folder(access, device, params: dict) -> dict:
    raw_path = text(params.get("path"), "a folder path", 1024)
    target = _check_in_approved_roots(access, Path(raw_path))
    if not target.is_dir():
        raise ValueError("Folder does not exist on this Mac")
    return _share_opened_project(access, device, target)


def create_project(access, device, params: dict) -> dict:
    name = text(params.get("name"), "a project folder name", 64)
    if not _SAFE_NAME.match(name) or _is_blocked_component(name):
        raise ValueError("Use letters, numbers, dashes, dots, or underscores for the folder name")
    raw_parent = params.get("parent") if isinstance(params.get("parent"), str) else ""
    parent = Path(raw_parent.strip()) if raw_parent.strip() else default_create_root()
    approved_parent = _check_in_approved_roots(access, parent)
    approved_parent.mkdir(parents=True, exist_ok=True)
    target = _check_in_approved_roots(access, approved_parent / name)
    target.mkdir(parents=True, exist_ok=True)
    if params.get("git_init", True) and not (target / ".git").exists():
        try:
            subprocess.run(
                ["git", "-C", str(target), "init", "-q"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except OSError:
            pass
    access._audit(device["id"], "projects.create", str(target))
    return _share_opened_project(access, device, target)
