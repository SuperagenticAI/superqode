"""Multi-repo Agent Spaces: group local repositories into one agent-native Software Factory.

An Agent Space is configured once (stored under ``~/.superqode/agent-spaces/<id>.yaml``)
and maps each repository to its role, optional default harness/provider/model (allowing
different subscriptions or local models per repo), and auto-detected verification command.
Running a goal against an Agent Space discovers the impacted repositories, creates
isolated Git worktrees (with ``.env`` auto-sync) on a shared trial branch name
``sq/space-<run_id>``, and tracks one unified multi-repo trial record so the developer's
main checkouts stay completely untouched until the feature is verified and approved.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

import yaml

from superqode.desktop_service import worktree_isolation
from superqode.factory.multirepo import _scan_repo, _tokenize


class _RepoRootService:
    """Minimal service adapter so Agent Space reuses worktree_isolation directly."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def project(self, _project_id: str) -> Path:
        return self._root

    def open_project(self, path: str) -> dict[str, str]:
        return {"id": _slugify(self._root.name), "path": path}


def spaces_dir() -> Path:
    path = Path.home() / ".superqode" / "agent-spaces"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _runs_dir() -> Path:
    path = Path.home() / ".superqode" / "agent-space-runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _slugify(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(raw or "").strip().lower()).strip("-._")
    return cleaned[:48] or f"space-{uuid.uuid4().hex[:6]}"


def detect_verify_command(repo_path: Path) -> str:
    """Auto-detect a sensible verification command for a local repository."""
    if not repo_path.is_dir():
        return ""
    if (repo_path / "pyproject.toml").is_file() or (repo_path / "pytest.ini").is_file():
        if (repo_path / ".venv" / "bin" / "pytest").is_file():
            return ".venv/bin/pytest -q"
        return "pytest -q"
    if (repo_path / "package.json").is_file():
        try:
            pkg = json.loads((repo_path / "package.json").read_text(encoding="utf-8"))
            scripts = pkg.get("scripts") or {}
            if "test" in scripts and "no test specified" not in str(scripts["test"]):
                return "npm test"
            if "build" in scripts:
                return "npm run build"
        except Exception:
            return "npm run build"
    if (repo_path / "Package.swift").is_file():
        return "swift test"
    if (repo_path / "Cargo.toml").is_file():
        return "cargo test"
    if (repo_path / "go.mod").is_file():
        return "go test ./..."
    return ""


def _normalize_repo(entry: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(entry.get("path") or "").strip()
    if not raw_path:
        raise ValueError("Each repository in an Agent Space requires a local path.")
    resolved = Path(raw_path).expanduser().resolve()
    repo_id = _slugify(str(entry.get("id") or resolved.name))
    verify = str(entry.get("verify") or "").strip() or detect_verify_command(resolved)
    role = str(entry.get("role") or "").strip()
    harness = str(entry.get("harness") or "").strip()
    provider = str(entry.get("provider") or "").strip()
    model = str(entry.get("model") or "").strip()
    depends_on = [
        _slugify(str(dep)) for dep in (entry.get("depends_on") or []) if str(dep or "").strip()
    ]
    return {
        "id": repo_id,
        "path": str(resolved),
        "exists": resolved.is_dir(),
        "role": role,
        "harness": harness,
        "provider": provider,
        "model": model,
        "verify": verify,
        "depends_on": depends_on,
    }


def save_space(
    name: str,
    repositories: list[dict[str, Any]],
    *,
    space_id: str = "",
    description: str = "",
    default_harness: str = "workbench",
) -> dict[str, Any]:
    """Create or update a Multi-Repo Agent Space configuration."""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Provide a name for the Agent Space.")
    if not repositories:
        raise ValueError("Add at least one repository to the Agent Space.")
    norm_repos = [_normalize_repo(r) for r in repositories]
    seen: set[str] = set()
    for repo in norm_repos:
        if repo["id"] in seen:
            raise ValueError(f"Duplicate repository ID '{repo['id']}' in Agent Space.")
        seen.add(repo["id"])

    sid = _slugify(space_id or clean_name)
    record = {
        "format": "superqode.agent-space/1",
        "id": sid,
        "name": clean_name,
        "description": str(description or "").strip(),
        "default_harness": str(default_harness or "workbench").strip(),
        "updated": time.time(),
        "repositories": norm_repos,
    }
    target = spaces_dir() / f"{sid}.yaml"
    target.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    record["config_path"] = str(target)
    return record


def list_spaces() -> list[dict[str, Any]]:
    """List all saved Agent Spaces on this workstation."""
    out: list[dict[str, Any]] = []
    for file in sorted(spaces_dir().glob("*.yaml")):
        try:
            data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
            if not isinstance(data, dict) or not data.get("id"):
                continue
            for repo in data.get("repositories") or []:
                repo["exists"] = Path(str(repo.get("path") or "")).is_dir()
            data["config_path"] = str(file)
            out.append(data)
        except Exception:
            continue
    return out


def get_space(space_id: str) -> dict[str, Any]:
    sid = _slugify(space_id)
    target = spaces_dir() / f"{sid}.yaml"
    if not target.is_file():
        raise ValueError(f"Agent Space '{space_id}' not found.")
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    for repo in data.get("repositories") or []:
        repo["exists"] = Path(str(repo.get("path") or "")).is_dir()
    data["config_path"] = str(target)
    return data


def delete_space(space_id: str) -> dict[str, Any]:
    sid = _slugify(space_id)
    target = spaces_dir() / f"{sid}.yaml"
    if not target.is_file():
        raise ValueError(f"Agent Space '{space_id}' not found.")
    target.unlink()
    return {"deleted": True, "id": sid}


def discover_space_impact(
    space_id: str,
    goal: str,
    *,
    confidence_threshold: float = 0.35,
) -> dict[str, Any]:
    """Rank which repositories in an Agent Space are impacted by a goal."""
    space = get_space(space_id)
    tokens = _tokenize(goal)
    ranked: list[dict[str, Any]] = []
    for entry in space.get("repositories") or []:
        repo_id = str(entry["id"])
        repo_path = Path(str(entry["path"])).resolve()
        role_text = str(entry.get("role") or "")
        role_hits = tokens & (_tokenize(repo_id) | _tokenize(role_text))
        file_score, matched_files = _scan_repo(repo_path, tokens)
        total_score = round(len(role_hits) * 3.0 + file_score, 2)
        ranked.append(
            {
                "id": repo_id,
                "path": str(repo_path),
                "exists": repo_path.is_dir(),
                "role": role_text,
                "harness": entry.get("harness") or space.get("default_harness") or "workbench",
                "provider": entry.get("provider") or "",
                "model": entry.get("model") or "",
                "verify": entry.get("verify") or "",
                "depends_on": entry.get("depends_on") or [],
                "score": total_score,
                "role_matches": sorted(role_hits),
                "matched_files": matched_files,
            }
        )
    ranked.sort(key=lambda r: r["score"], reverse=True)
    impacted = [r for r in ranked if r["score"] > 0]
    if not impacted:
        confidence = 0.0
    elif len(impacted) == 1:
        confidence = min(1.0, round(0.45 + min(impacted[0]["score"], 11.0) * 0.05, 2))
    else:
        top = impacted[0]["score"]
        second = impacted[1]["score"]
        separation = (top - second) / max(top, 1.0)
        strength = min(1.0, top / 6.0)
        confidence = round(min(1.0, 0.35 * strength + 0.65 * max(0.25, separation)), 2)

    return {
        "space_id": space["id"],
        "space_name": space["name"],
        "goal": goal,
        "repository_count": len(ranked),
        "impacted": impacted,
        "all_repositories": ranked,
        "confidence": confidence,
        "needs_human_confirmation": confidence < float(confidence_threshold) or not impacted,
    }


def _topological_waves(repos: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group selected repos into dependency waves (parallel within each wave)."""
    by_id = {r["id"]: r for r in repos}
    remaining = set(by_id.keys())
    completed: set[str] = set()
    waves: list[list[dict[str, Any]]] = []
    while remaining:
        ready = [
            by_id[rid]
            for rid in sorted(remaining)
            if all(dep not in by_id or dep in completed for dep in by_id[rid].get("depends_on", []))
        ]
        if not ready:
            # Break cycles cleanly by running remaining in one wave
            waves.append([by_id[rid] for rid in sorted(remaining)])
            break
        waves.append(ready)
        for item in ready:
            remaining.remove(item["id"])
            completed.add(item["id"])
    return waves


def prepare_space_trial(
    space_id: str,
    goal: str,
    *,
    repo_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Create isolated Git worktrees across impacted repos for a unified multi-repo trial.

    Each selected repository gets its own isolated worktree on branch
    ``sq/wt-space-<run_id>`` with ``.env`` files synced automatically so main checkouts
    never conflict while agents build the feature across repos.
    """
    clean_goal = str(goal or "").strip()
    if not clean_goal:
        raise ValueError("Provide a goal for the Agent Space trial.")
    space = get_space(space_id)
    discovery = discover_space_impact(space_id, clean_goal)

    all_repos = {r["id"]: r for r in discovery["all_repositories"]}
    if repo_ids:
        selected = [all_repos[_slugify(rid)] for rid in repo_ids if _slugify(rid) in all_repos]
    else:
        selected = discovery["impacted"] or list(all_repos.values())

    if not selected:
        raise ValueError("No valid repositories selected for this Agent Space trial.")

    run_id = uuid.uuid4().hex[:10]
    branch_tag = f"space-{run_id}"
    waves = _topological_waves(selected)

    repo_trials: list[dict[str, Any]] = []
    for wave_index, wave in enumerate(waves):
        for repo in wave:
            repo_path = Path(repo["path"])
            wt_info: dict[str, Any] = {}
            wt_error = ""
            if repo_path.is_dir() and (repo_path / ".git").exists():
                try:
                    wt_info = worktree_isolation.create(
                        _RepoRootService(repo_path),
                        {"project": repo["id"], "name": branch_tag},
                    )
                except Exception as exc:
                    wt_error = str(exc)
            repo_trials.append(
                {
                    "id": repo["id"],
                    "path": repo["path"],
                    "worktree_path": wt_info.get("path", ""),
                    "branch": wt_info.get("branch", ""),
                    "copied_configs": wt_info.get("copied_configs", []),
                    "worktree_error": wt_error,
                    "wave": wave_index,
                    "harness": repo["harness"],
                    "provider": repo["provider"],
                    "model": repo["model"],
                    "verify": repo["verify"],
                    "status": "ready" if not wt_error else "worktree_error",
                }
            )

    run_record = {
        "id": run_id,
        "space_id": space["id"],
        "space_name": space["name"],
        "goal": clean_goal,
        "created": time.time(),
        "status": "ready",
        "wave_count": len(waves),
        "repositories": repo_trials,
    }
    run_file = _runs_dir() / f"{run_id}.json"
    run_file.write_text(json.dumps(run_record, indent=2), encoding="utf-8")
    return run_record


def list_space_runs(space_id: str = "") -> list[dict[str, Any]]:
    """List recent multi-repo Agent Space trial runs."""
    sid = _slugify(space_id) if space_id else ""
    runs: list[dict[str, Any]] = []
    for file in _runs_dir().glob("*.json"):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            if sid and data.get("space_id") != sid:
                continue
            runs.append(data)
        except Exception:
            continue
    runs.sort(key=lambda r: float(r.get("created") or 0), reverse=True)
    return runs[:30]


def cleanup_space_trial(run_id: str, *, force: bool = True) -> dict[str, Any]:
    """Remove all isolated worktrees created for a multi-repo Agent Space trial."""
    run_file = _runs_dir() / f"{run_id}.json"
    if not run_file.is_file():
        raise ValueError(f"Agent Space trial '{run_id}' not found.")
    data = json.loads(run_file.read_text(encoding="utf-8"))
    removed: list[str] = []
    for repo in data.get("repositories") or []:
        wt = str(repo.get("worktree_path") or "")
        root = Path(str(repo.get("path") or ""))
        if wt and Path(wt).exists():
            try:
                worktree_isolation.remove(
                    _RepoRootService(root),
                    {"project": repo["id"], "path": wt, "force": force},
                )
                removed.append(repo["id"])
                repo["status"] = "cleaned"
            except Exception as exc:
                repo["cleanup_error"] = str(exc)
    data["status"] = "cleaned"
    run_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"id": run_id, "removed": removed, "status": "cleaned"}
