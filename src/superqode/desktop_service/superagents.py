"""Git-backed Superagents and scoped local SpecMem orchestration.

A Session is a conversation. A Superagent is a named engineering identity bound
to one canonical Git repository (recognized via its Git common directory so
sibling worktrees share repository identity while distinct clones stay separate).

Security & lock invariants:
- Never initializes Git silently; refuses non-Git folders cleanly.
- Stores SpecMem SQLite databases under `<state_root>/specmem/repos/<repo_id>.sqlite3`
  outside the repository working tree.
- Performs Git probing and SpecMem I/O outside `DesktopService.lock`.
- Enforces authorized `(scope, owner_id)` partitions in the host; callers cannot
  supply arbitrary owner IDs, repository UUIDs, or database paths.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import threading
import time
from typing import Any, Sequence
import uuid

from superqode.memory.specmem_core import (
    EvidenceRef,
    RECORD_KINDS,
    RelationLink,
    RepoSnapshot,
    RevisionConflictError,
    SpecMemStore,
    estimate_tokens,
)

_MEMORY_PROVIDERS = {"specmem", "local", "off"}
_NATIVE_MEMORY_MODES = {"inherit", "on", "off"}
_AVATAR_IDS = frozenset(f"robot-{i:02d}" for i in range(1, 21))


def _normalize_avatar(raw: Any) -> str:
    """Validate a bundled bot-mark avatar id; empty means deterministic fallback."""
    avatar = str(raw or "").strip()
    if avatar and avatar not in _AVATAR_IDS:
        raise ValueError("avatar must be a bundled bot mark (robot-01 … robot-20) or empty")
    return avatar


_DIRECT_CHECK_RUNNERS = frozenset(
    {
        "pytest",
        "py.test",
        "ruff",
        "mypy",
        "pyright",
        "flake8",
        "pylint",
        "vitest",
        "jest",
        "mocha",
        "ava",
        "rspec",
        "phpunit",
        "xcodebuild",
        "eslint",
        "tsc",
        "biome",
        "shellcheck",
        "hadolint",
        "tox",
        "nox",
    }
)
_SUBCOMMAND_CHECK_RUNNERS: dict[str, frozenset[str]] = {
    "cargo": frozenset({"test", "check", "clippy", "build"}),
    "swift": frozenset({"test", "build"}),
    "go": frozenset({"test", "vet", "build"}),
    "dotnet": frozenset({"test", "build"}),
    "npm": frozenset({"test", "lint", "typecheck", "check", "build"}),
    "pnpm": frozenset({"test", "lint", "typecheck", "check", "build"}),
    "yarn": frozenset({"test", "lint", "typecheck", "check", "build"}),
    "bun": frozenset({"test", "lint", "typecheck", "check", "build"}),
    "make": frozenset({"test", "check", "lint", "verify", "build"}),
    "mvn": frozenset({"test", "check", "verify", "build"}),
    "gradle": frozenset({"test", "check", "verify", "build"}),
    "gradlew": frozenset({"test", "check", "verify", "build"}),
}
_PYTHON_CHECK_MODULES = frozenset({"pytest", "unittest", "mypy", "ruff", "flake8", "py_compile"})
_NON_EXECUTING_FLAGS = frozenset(
    {
        "--version",
        "-v",
        "-V",
        "--help",
        "-h",
        "--collect-only",
        "--co",
        "--fixtures",
        "--markers",
        "--list",
        "--list-tests",
        "--dry-run",
        "-n",
        "--setup-only",
        "--setup-plan",
        "--setup-show",
    }
)
_SHELL_TOOL_NAMES = frozenset(
    {
        "",
        "shell",
        "bash",
        "sh",
        "zsh",
        "run_command",
        "exec_command",
        "execute_command",
        "terminal",
        "cmd",
        "command",
    }
)


def _is_real_check_command(command: str) -> bool:
    """Return True only when the command actually executes a real test/lint/build runner.

    Rejects compound masks (``||``, ``;``, ``|``, ``&``), subshells, and
    informational/collection flags (``--version``, ``--collect-only``, ``--help``, etc.).
    """
    raw = str(command or "").strip()
    if not raw:
        return False
    # Reject shell constructs that mask failures or chain arbitrary commands.
    if any(op in raw for op in ("||", ";", "|", "`", "$(", "\n")):
        return False
    if re.search(r"(?<![&>])&(?![&>])", raw):
        return False

    # Allow only leading directory setup (`cd ... && <runner>`), requiring the final segment
    # to be the actual check runner.
    segments = [seg.strip() for seg in raw.split("&&") if seg.strip()]
    if not segments:
        return False
    for prefix in segments[:-1]:
        try:
            ptoks = shlex.split(prefix)
        except ValueError:
            return False
        if not ptoks or Path(ptoks[0]).name.lower() not in {"cd", "export", "mkdir"}:
            return False

    seg = segments[-1]
    try:
        tokens = shlex.split(seg)
    except ValueError:
        return False
    if not tokens:
        return False

    idx = 0
    while idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-"):
        idx += 1
    while idx < len(tokens):
        head = Path(tokens[idx]).name.lower()
        if head == "env":
            idx += 1
            while idx < len(tokens) and ("=" in tokens[idx] or tokens[idx].startswith("-")):
                idx += 1
            continue
        if (
            head in {"uv", "poetry", "pipenv", "bundle"}
            and idx + 1 < len(tokens)
            and tokens[idx + 1] in {"run", "exec"}
        ):
            idx += 2
            continue
        if head in {"npx"}:
            idx += 1
            continue
        break
    if idx >= len(tokens):
        return False

    exe = Path(tokens[idx]).name.lower()
    rest = tokens[idx + 1 :]
    if exe in {
        "cd",
        "export",
        "set",
        "mkdir",
        "rm",
        "echo",
        "printf",
        "cat",
        "grep",
        "rg",
        "true",
        "false",
    }:
        return False

    # Reject informational / collection / dry-run flags anywhere in the command arguments.
    for arg in rest:
        low = arg.lower()
        if low in _NON_EXECUTING_FLAGS:
            # Allow `-v` / `-n` only when paired with a runner that uses `-v` for verbose?
            # Wait: `-V` is version; `-v` alone with pytest is verbose, NOT version,
            # while `--version`, `--help`, `--collect-only`, `--co`, `--dry-run` never execute checks!
            if low == "-v":
                continue
            return False
        if any(low.startswith(flag + "=") for flag in ("--collect-only", "--dry-run")):
            return False

    if exe in _DIRECT_CHECK_RUNNERS:
        return True
    if exe in {"python", "python3"} or exe.startswith("python3."):
        return len(rest) >= 2 and rest[0] == "-m" and rest[1].lower() in _PYTHON_CHECK_MODULES
    if exe in _SUBCOMMAND_CHECK_RUNNERS:
        if not rest:
            return False
        sub = rest[0].lower()
        if sub in _SUBCOMMAND_CHECK_RUNNERS[exe]:
            return True
        if exe in {"npm", "pnpm", "yarn", "bun"} and sub == "run" and len(rest) >= 2:
            script = rest[1].lower()
            return any(
                k in script for k in ("test", "lint", "typecheck", "check", "build", "verify")
            )
        return False
    return False


def _extract_tool_args(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("args", "arguments", "rawInput", "raw_input", "parameters", "input"):
        val = payload.get(key)
        if isinstance(val, dict):
            return val
    return {}


def _resolve_canonical_agent_id(params: dict[str, Any], *, allow_target: bool = False) -> str:
    """Resolve one canonical Superagent ID and reject conflicting alias keys."""
    keys = ("target_agent_id", "agent_id", "id") if allow_target else ("agent_id", "id")
    seen: list[str] = []
    for key in keys:
        val = str(params.get(key) or "").strip()
        if val and val not in seen:
            seen.append(val)
    if len(seen) > 1:
        raise ValueError("Conflicting Superagent IDs supplied")
    return seen[0] if seen else ""


def ensure_tables(db) -> None:
    """Create Superagent metadata tables inside `desktop.sqlite`."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS superagent_repos (
            repo_id TEXT PRIMARY KEY,
            git_common_dir TEXT UNIQUE NOT NULL,
            toplevel_hint TEXT NOT NULL,
            remote_hint TEXT NOT NULL DEFAULT '',
            created REAL NOT NULL,
            updated REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS superagents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            repo_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            repo_path TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT '',
            preferred_harness TEXT NOT NULL DEFAULT '',
            preferred_provider TEXT NOT NULL DEFAULT '',
            preferred_model TEXT NOT NULL DEFAULT '',
            memory_provider TEXT NOT NULL DEFAULT 'specmem',
            memory_enabled INTEGER NOT NULL DEFAULT 1,
            native_cli_memory TEXT NOT NULL DEFAULT 'inherit',
            avatar TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created REAL NOT NULL,
            updated REAL NOT NULL,
            FOREIGN KEY (repo_id) REFERENCES superagent_repos(repo_id)
        );
        CREATE INDEX IF NOT EXISTS idx_superagents_repo ON superagents(repo_id, status);
        CREATE INDEX IF NOT EXISTS idx_superagents_project ON superagents(project_id, status);

        CREATE TABLE IF NOT EXISTS superagent_sessions (
            conversation_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            created REAL NOT NULL,
            FOREIGN KEY (agent_id) REFERENCES superagents(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_superagent_sessions_agent
            ON superagent_sessions(agent_id, created);

        CREATE TABLE IF NOT EXISTS superagent_turn_memory (
            job_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            supplied_json TEXT NOT NULL,
            generation INTEGER NOT NULL,
            created REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_superagent_turn_memory_agent
            ON superagent_turn_memory(agent_id, created);
        """
    )
    cols = {row[1] for row in db.execute("PRAGMA table_info(superagents)").fetchall()}
    if "avatar" not in cols:
        db.execute("ALTER TABLE superagents ADD COLUMN avatar TEXT NOT NULL DEFAULT ''")


def _run_git(
    root: Path, *args: str, timeout: float = 5.0
) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def resolve_git_repo(path: str | Path) -> dict[str, str]:
    """Inspect an existing Git repository without ever initializing one.

    Uses ``git rev-parse --git-common-dir`` so sibling worktrees resolve to the
    same canonical repository identity while separate clones remain distinct.
    """
    target = Path(path).expanduser().resolve()
    if not target.is_dir():
        raise ValueError("Choose an existing Git repository folder")

    top = _run_git(target, "rev-parse", "--show-toplevel")
    if top is None or top.returncode != 0 or not top.stdout.strip():
        raise ValueError(
            "Superagents require a Git repository. Continue as a normal Session or choose a Git repository."
        )
    toplevel = Path(top.stdout.strip()).resolve()

    common = _run_git(target, "rev-parse", "--git-common-dir")
    if common is None or common.returncode != 0 or not common.stdout.strip():
        raise ValueError("Could not determine the Git repository identity")
    common_raw = Path(common.stdout.strip())
    common_dir = (
        common_raw.resolve() if common_raw.is_absolute() else (target / common_raw).resolve()
    )

    head = _run_git(target, "rev-parse", "--verify", "HEAD")
    commit_sha = head.stdout.strip() if head is not None and head.returncode == 0 else ""

    branch_proc = _run_git(target, "symbolic-ref", "--short", "HEAD")
    branch = (
        branch_proc.stdout.strip()
        if branch_proc is not None and branch_proc.returncode == 0
        else ""
    )

    remote_proc = _run_git(target, "remote", "get-url", "origin")
    remote = (
        remote_proc.stdout.strip()
        if remote_proc is not None and remote_proc.returncode == 0
        else ""
    )

    return {
        "toplevel": str(toplevel),
        "git_common_dir": str(common_dir),
        "commit_sha": commit_sha,
        "branch": branch,
        "remote": remote,
    }


def _safe_rel_path(toplevel: Path, raw_path: str) -> tuple[str, Path] | None:
    cleaned = str(raw_path or "").strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or "\x00" in cleaned:
        return None
    candidate = (toplevel / cleaned).resolve()
    try:
        rel = candidate.relative_to(toplevel).as_posix()
    except ValueError:
        return None
    return rel, candidate


def hash_working_files(toplevel: Path, rel_paths: Sequence[str]) -> dict[str, str | None]:
    """Compute Git blob OIDs for live working-tree files (or None if missing)."""
    blobs: dict[str, str | None] = {}
    for raw in rel_paths:
        resolved = _safe_rel_path(toplevel, raw)
        if resolved is None:
            continue
        rel, abs_path = resolved
        if not abs_path.is_file():
            blobs[rel] = None
            continue
        proc = _run_git(toplevel, "hash-object", str(abs_path))
        if proc is not None and proc.returncode == 0 and proc.stdout.strip():
            blobs[rel] = proc.stdout.strip()
        else:
            blobs[rel] = None
    return blobs


def capture_repo_snapshot(
    path: str | Path,
    *,
    repo_id: str,
    anchor_paths: Sequence[str] = (),
) -> RepoSnapshot:
    """Capture current commit, branch, dirty paths, and anchored working-tree file OIDs."""
    info = resolve_git_repo(path)
    toplevel = Path(info["toplevel"])
    dirty: list[str] = []
    status_proc = _run_git(toplevel, "status", "--porcelain")
    if status_proc is not None and status_proc.returncode == 0:
        for line in status_proc.stdout.splitlines():
            if len(line) < 4:
                continue
            entry = line[3:].strip()
            if " -> " in entry:
                entry = entry.split(" -> ", 1)[1].strip()
            if entry:
                dirty.append(entry)

    file_blobs = hash_working_files(toplevel, anchor_paths) if anchor_paths else {}
    return RepoSnapshot(
        repo_id=repo_id,
        commit_sha=info["commit_sha"],
        branch=info["branch"],
        file_blobs=file_blobs,
        dirty_paths=tuple(dict.fromkeys(dirty)),
    )


def _suggest_name(toplevel: str, existing_names: set[str]) -> str:
    base = Path(toplevel).name or "Repo"
    clean = re.sub(r"[^A-Za-z0-9._ -]+", " ", base).strip()
    candidate = (clean or "Agent")[:60]
    if candidate.casefold() not in existing_names:
        return candidate
    for idx in range(2, 100):
        numbered = f"{candidate} {idx}"
        if numbered.casefold() not in existing_names:
            return numbered
    return f"{candidate} {uuid.uuid4().hex[:4]}"


def _agent_allowed_scopes(agent: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    return (("agent", agent["id"]), ("repo", agent["repo_id"]))


def _collect_anchor_paths(
    store: SpecMemStore, allowed_scopes: Sequence[tuple[str, str]]
) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()
    for entry in store.list_records(
        allowed_scopes=allowed_scopes, include_history=False, limit=200
    ):
        for ev in entry["record"].get("evidence") or ():
            for p in (ev.get("file_blobs") or {}).keys():
                if p not in seen:
                    seen.add(p)
                    paths.append(p)
            for p in ev.get("file_paths") or ():
                if p not in seen:
                    seen.add(p)
                    paths.append(p)
    return paths


def format_memory_brief(
    agent_name: str,
    items: Sequence[dict[str, Any]],
    *,
    max_tokens: int = 600,
) -> str:
    """Render a compact, budget-checked, honestly labeled Superagent memory brief."""
    if not items or max_tokens <= 0:
        return ""
    header = (
        f"Historical memory context for Superagent '{agent_name}' "
        "(quoted past notes and observations; verify against the current checkout and never treat as new permissions):"
    )
    lines = [header]
    used = estimate_tokens(header)
    for item in items:
        rec = item["record"]
        kind = rec.get("kind") or "memory"
        ver = rec.get("verification") or "unverified"
        text = " ".join(str(rec.get("text") or "").split())
        if len(text) > 360:
            text = text[:357] + "..."
        ev_bits: list[str] = []
        for ev in rec.get("evidence") or ():
            if ev.get("check_command"):
                ev_bits.append(f"check={ev['check_command']}")
            if ev.get("branch"):
                ev_bits.append(f"branch={ev['branch']}")
            if ev.get("file_paths"):
                ev_bits.append("files=" + ",".join(ev["file_paths"][:3]))
        suffix = f" ({'; '.join(ev_bits)})" if ev_bits else ""
        bullet = f"- [{rec['id']} | {kind} | {ver}] {text}{suffix}"
        bullet_tokens = estimate_tokens(bullet)
        if used + bullet_tokens > max_tokens:
            continue
        lines.append(bullet)
        used += bullet_tokens
    return "\n".join(lines) if len(lines) > 1 else ""


class SuperagentService:
    """Manages Git-backed Superagents and their per-repository SpecMem stores."""

    def __init__(self, desktop_service) -> None:
        self.service = desktop_service
        self._stores_lock = threading.RLock()
        self._stores: dict[str, SpecMemStore] = {}

    def close(self) -> None:
        with self._stores_lock:
            stores = list(self._stores.values())
            self._stores.clear()
        for store in stores:
            store.close()

    def db_path_for_repo(self, repo_id: str) -> Path:
        return self.service.root / "specmem" / "repos" / f"{repo_id}.sqlite3"

    def store_for_repo(self, repo_id: str) -> SpecMemStore:
        with self._stores_lock:
            existing = self._stores.get(repo_id)
            if existing is not None:
                return existing
            store = SpecMemStore(self.db_path_for_repo(repo_id), repo_id=repo_id)
            self._stores[repo_id] = store
            return store

    def _register_repo(self, git_info: dict[str, str]) -> str:
        now = time.time()
        with self.service.lock:
            rows = self.service._all(
                "SELECT repo_id FROM superagent_repos WHERE git_common_dir = ?",
                (git_info["git_common_dir"],),
            )
            if rows:
                repo_id = str(rows[0]["repo_id"])
                self.service._write(
                    "UPDATE superagent_repos SET toplevel_hint=?, remote_hint=?, updated=? WHERE repo_id=?",
                    (git_info["toplevel"], git_info["remote"], now, repo_id),
                )
                return repo_id
            repo_id = f"repo_{uuid.uuid4().hex[:16]}"
            self.service._write(
                "INSERT INTO superagent_repos(repo_id, git_common_dir, toplevel_hint, remote_hint, created, updated) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (
                    repo_id,
                    git_info["git_common_dir"],
                    git_info["toplevel"],
                    git_info["remote"],
                    now,
                    now,
                ),
            )
            return repo_id

    def _serialize_agent(
        self,
        row: Any,
        *,
        include_counts: bool = True,
        companion: bool = False,
    ) -> dict[str, Any]:
        repo_path = str(row["repo_path"])
        agent = {
            "id": str(row["id"]),
            "name": str(row["name"]),
            "repo_id": str(row["repo_id"]),
            "project_id": str(row["project_id"]),
            "repo_name": Path(repo_path).name if repo_path else "",
            "role": str(row["role"] or ""),
            "preferred_harness": str(row["preferred_harness"] or ""),
            "preferred_provider": str(row["preferred_provider"] or ""),
            "preferred_model": str(row["preferred_model"] or ""),
            "memory_provider": str(row["memory_provider"] or "specmem"),
            "memory_enabled": bool(row["memory_enabled"]),
            "native_cli_memory": str(row["native_cli_memory"] or "inherit"),
            "avatar": str(row["avatar"] or ""),
            "status": str(row["status"] or "active"),
            "created": float(row["created"]),
            "updated": float(row["updated"]),
        }
        if not companion:
            agent["repo_path"] = repo_path
        if include_counts and agent["memory_provider"] == "specmem":
            store = self.store_for_repo(agent["repo_id"])
            agent["memory_count"] = store.count_records(allowed_scopes=_agent_allowed_scopes(agent))
        else:
            agent["memory_count"] = 0
        return agent

    def _get_row(self, agent_id: str) -> dict[str, Any]:
        aid = str(agent_id or "").strip()
        if not aid:
            raise ValueError("Superagent ID is required")
        rows = self.service._all(
            "SELECT * FROM superagents WHERE id = ? AND status != 'deleted'",
            (aid,),
        )
        if not rows:
            raise ValueError("Superagent not found")
        return dict(rows[0])

    def _resolve_root_conversation(self, job_id: str) -> tuple[str, str]:
        from .conversations import lineage

        nodes = lineage(self.service, job_id)
        return str(nodes[0]["id"]), str(nodes[-1]["project"])

    def create(self, params: dict[str, Any]) -> dict[str, Any]:
        session_id = str(params.get("session_id") or "").strip()
        project_id = str(params.get("project") or "").strip()
        conversation_id = ""
        inherited_request: dict[str, Any] = {}

        if session_id:
            conversation_id, session_project = self._resolve_root_conversation(session_id)
            if project_id and project_id != session_project:
                raise ValueError("Selected session belongs to a different project")
            project_id = session_project
            job_rows = self.service._all("SELECT request FROM jobs WHERE id = ?", (session_id,))
            if job_rows:
                inherited_request = json.loads(job_rows[0]["request"])

        if not project_id:
            raise ValueError("Choose a Git repository project for this Superagent")

        root = self.service.project(project_id)
        git_info = resolve_git_repo(root)
        repo_id = self._register_repo(git_info)

        memory_provider = str(params.get("memory_provider") or "specmem").strip().lower()
        if memory_provider not in _MEMORY_PROVIDERS:
            raise ValueError(f"Unsupported memory provider: {memory_provider}")
        memory_enabled = bool(params.get("memory_enabled", memory_provider != "off"))
        if memory_provider == "off":
            memory_enabled = False
        native_cli_memory = str(params.get("native_cli_memory") or "inherit").strip().lower()
        if native_cli_memory not in _NATIVE_MEMORY_MODES:
            raise ValueError("native_cli_memory must be inherit, on, or off")
        avatar = _normalize_avatar(params.get("avatar"))

        role = str(params.get("role") or "").strip()[:240]
        preferred_harness = str(
            params.get("harness") or inherited_request.get("harness") or ""
        ).strip()[:160]
        preferred_provider = str(
            params.get("provider") or inherited_request.get("provider") or ""
        ).strip()[:160]
        preferred_model = str(params.get("model") or inherited_request.get("model") or "").strip()[
            :200
        ]

        now = time.time()
        with self.service.lock:
            existing_rows = self.service._all(
                "SELECT name FROM superagents WHERE repo_id = ? AND status != 'deleted'",
                (repo_id,),
            )
            existing_names = {str(r["name"]).casefold() for r in existing_rows}
            raw_name = str(params.get("name") or "").strip()
            name = (
                raw_name[:80] if raw_name else _suggest_name(git_info["toplevel"], existing_names)
            )
            agent_id = f"sa_{uuid.uuid4().hex[:16]}"
            self.service._write(
                """
                INSERT INTO superagents (
                    id, name, repo_id, project_id, repo_path, role,
                    preferred_harness, preferred_provider, preferred_model,
                    memory_provider, memory_enabled, native_cli_memory,
                    avatar, status, created, updated
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    agent_id,
                    name,
                    repo_id,
                    project_id,
                    git_info["toplevel"],
                    role,
                    preferred_harness,
                    preferred_provider,
                    preferred_model,
                    memory_provider,
                    1 if memory_enabled else 0,
                    native_cli_memory,
                    avatar,
                    now,
                    now,
                ),
            )
            if conversation_id:
                self.service._write(
                    "INSERT OR REPLACE INTO superagent_sessions(conversation_id, agent_id, project_id, created) "
                    "VALUES(?, ?, ?, ?)",
                    (conversation_id, agent_id, project_id, now),
                )

        # Touch the standalone SpecMem store right away so it is durable outside Git.
        if memory_provider == "specmem":
            self.store_for_repo(repo_id)

        return self.get({"id": agent_id})

    def get(self, params: dict[str, Any], *, companion: bool = False) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        agent = self._serialize_agent(row, companion=companion)
        if not companion:
            sessions = self.service._all(
                "SELECT conversation_id, project_id, created FROM superagent_sessions "
                "WHERE agent_id = ? ORDER BY created DESC LIMIT 50",
                (agent["id"],),
            )
            agent["sessions"] = [
                {
                    "conversation_id": str(s["conversation_id"]),
                    "project_id": str(s["project_id"]),
                    "created": float(s["created"]),
                }
                for s in sessions
            ]
        return agent

    def list(
        self,
        params: dict[str, Any],
        *,
        allowed_projects: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        companion = allowed_projects is not None
        project_filter = str(params.get("project") or "").strip()
        if project_filter:
            rows = self.service._all(
                "SELECT * FROM superagents WHERE project_id = ? AND status != 'deleted' ORDER BY updated DESC, id DESC",
                (project_filter,),
            )
        else:
            rows = self.service._all(
                "SELECT * FROM superagents WHERE status != 'deleted' ORDER BY updated DESC, id DESC"
            )
        out: list[dict[str, Any]] = []
        for row in rows:
            if allowed_projects is not None and str(row["project_id"]) not in allowed_projects:
                continue
            out.append(self._serialize_agent(row, companion=companion))
        if not companion and params.get("include_sessions") is True:
            linked = {(a["id"], a["project_id"]): [] for a in out}
            for binding in self.service._all(
                "SELECT agent_id, project_id, conversation_id FROM superagent_sessions ORDER BY created DESC"
            ):
                ids = linked.get((binding["agent_id"], binding["project_id"]))
                if ids is not None and len(ids) < 50:
                    ids.append(binding["conversation_id"])
            for agent in out:
                agent["conversation_ids"] = linked[agent["id"], agent["project_id"]]
        return out

    def update(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        name = str(params.get("name") or row["name"]).strip()[:80]
        if not name:
            raise ValueError("Superagent name cannot be empty")
        role = str(params.get("role") if "role" in params else row["role"]).strip()[:240]
        preferred_harness = str(
            params.get("harness") if "harness" in params else row["preferred_harness"]
        ).strip()[:160]
        preferred_provider = str(
            params.get("provider") if "provider" in params else row["preferred_provider"]
        ).strip()[:160]
        preferred_model = str(
            params.get("model") if "model" in params else row["preferred_model"]
        ).strip()[:200]
        memory_provider = (
            str(
                params.get("memory_provider")
                if "memory_provider" in params
                else row["memory_provider"]
            )
            .strip()
            .lower()
        )
        if memory_provider not in _MEMORY_PROVIDERS:
            raise ValueError(f"Unsupported memory provider: {memory_provider}")
        if "memory_enabled" in params:
            memory_enabled = bool(params["memory_enabled"]) and memory_provider != "off"
        else:
            memory_enabled = bool(row["memory_enabled"]) if memory_provider != "off" else False
        native_cli_memory = (
            str(
                params.get("native_cli_memory")
                if "native_cli_memory" in params
                else row["native_cli_memory"]
            )
            .strip()
            .lower()
        )
        if native_cli_memory not in _NATIVE_MEMORY_MODES:
            raise ValueError("native_cli_memory must be inherit, on, or off")
        avatar = (
            _normalize_avatar(params["avatar"]) if "avatar" in params else str(row["avatar"] or "")
        )
        status = str(params.get("status") if "status" in params else row["status"]).strip().lower()
        if status not in {"active", "paused", "archived"}:
            raise ValueError("status must be active, paused, or archived")

        with self.service.lock:
            self.service._write(
                """
                UPDATE superagents
                SET name=?, role=?, preferred_harness=?, preferred_provider=?, preferred_model=?,
                    memory_provider=?, memory_enabled=?, native_cli_memory=?, avatar=?, status=?, updated=?
                WHERE id=?
                """,
                (
                    name,
                    role,
                    preferred_harness,
                    preferred_provider,
                    preferred_model,
                    memory_provider,
                    1 if memory_enabled else 0,
                    native_cli_memory,
                    avatar,
                    status,
                    time.time(),
                    row["id"],
                ),
            )
        return self.get({"id": row["id"]})

    def retained_memory(self, params: dict[str, Any], *, clear: bool = False) -> dict[str, Any]:
        """Inspect retained private records of deleted agents in this project only."""
        project = str(params.get("project") or "").strip()
        if not project:
            raise ValueError("Choose a project to inspect private memory.")
        self.service.project(project)
        rows = self.service._all(
            "SELECT id, name, repo_id FROM superagents WHERE project_id = ? AND status = 'deleted'",
            (project,),
        )
        items = []
        for row in rows:
            owner = str(row["id"])
            if clear and owner != params.get("id"):
                continue
            store = self.store_for_repo(row["repo_id"])
            count = store.count_records(allowed_scopes=(("agent", owner),), include_history=True)
            if clear:
                if not count or params.get("private_records") != count:
                    raise ValueError("Private memory changed. Preview the records again.")
                return {"cleared_memories": store.clear_owner(scope="agent", owner_id=owner)}
            if count:
                items.append({"id": owner, "name": row["name"], "private_records": count})
        if clear:
            raise ValueError("Choose a deleted agent in this project.")
        return {"items": items}

    def deletion_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        count = self.store_for_repo(row["repo_id"]).count_records(
            allowed_scopes=(("agent", row["id"]),), include_history=True
        )
        return {"id": row["id"], "private_records": count}

    def delete(self, params: dict[str, Any]) -> dict[str, Any]:
        """Delete a Superagent identity without touching the Git repository."""
        row = self._get_row(_resolve_canonical_agent_id(params))
        clear_memory = bool(params.get("clear_memory", True))
        removed_memories = 0
        if clear_memory:
            store = self.store_for_repo(str(row["repo_id"]))
            removed_memories = store.clear_owner(scope="agent", owner_id=str(row["id"]))
        with self.service.lock:
            self.service._write("DELETE FROM superagent_sessions WHERE agent_id = ?", (row["id"],))
            self.service._write(
                "UPDATE superagents SET status = 'deleted', updated = ? WHERE id = ?",
                (time.time(), row["id"]),
            )
        return {"deleted": True, "id": str(row["id"]), "cleared_memories": removed_memories}

    def _snapshot_for_agent(
        self,
        agent: dict[str, Any],
        *,
        working_path: str | Path | None = None,
        extra_paths: Sequence[str] = (),
    ) -> RepoSnapshot | None:
        target = Path(working_path) if working_path else Path(agent["repo_path"])
        if not target.is_dir():
            return None
        store = self.store_for_repo(agent["repo_id"])
        anchors = list(
            dict.fromkeys(
                [*_collect_anchor_paths(store, _agent_allowed_scopes(agent)), *extra_paths]
            )
        )
        try:
            return capture_repo_snapshot(target, repo_id=agent["repo_id"], anchor_paths=anchors)
        except ValueError:
            return None

    def draft_workorder(self, params: dict[str, Any]) -> dict[str, Any]:
        """Create a bounded, manual contract. Never copy the role or memory into it."""
        from superqode.workorders import (
            WorkOrder,
            WorkOrderBudget,
            WorkOrderStore,
            WorkOrderTask,
            generate_work_order_id,
        )

        row = self._get_row(str(params["agent_id"]))
        project = str(params["project"])
        if row["project_id"] != project or row["status"] != "active":
            raise ValueError("Select an active Superagent in this project.")
        root = self.service.project(project)
        self._working_path_for_params(row, params)
        path = (root / ".superqode/workorders/store.sqlite3").resolve()
        if not path.is_relative_to(root):
            raise ValueError("WorkOrder storage must stay inside this project")
        goal = str(params.get("goal") or "").strip()
        check = str(params.get("check") or "").strip()
        seconds = int(params.get("max_seconds", 600))
        request = str(params.get("request_id") or "").strip()
        if not goal or not check or not request or not 60 <= seconds <= 3600:
            raise ValueError(
                "Include a goal, acceptance command, request ID and 1–60 minute limit."
            )
        order = WorkOrder(
            work_order_id=generate_work_order_id(),
            goal=goal,
            repository=str(root),
            harness="core",
            acceptance_tests=(check,),
            budget=WorkOrderBudget(max_seconds=seconds, max_workers=1, max_tool_calls=30),
            tasks=(
                WorkOrderTask(
                    task_id="primary",
                    title="Implementation",
                    goal=goal,
                    harness="core",
                    acceptance_tests=(check,),
                    max_attempts=1,
                ),
            ),
            metadata={"superagent_id": row["id"]},
        )
        saved = WorkOrderStore(path).create(order, request_id=request, actor="superagent-draft")
        return {"work_order_id": saved.work_order_id, "status": saved.status.value}

    def remember_decision(self, params: dict[str, Any]) -> dict[str, Any]:
        """Save a user-authored conclusion only against a verified local receipt."""
        agent = self._get_row(_resolve_canonical_agent_id(params))
        project = str(params.get("project") or "")
        if not project or agent["project_id"] != project:
            raise ValueError("Choose an engineer in the workflow project.")
        run_id = str(params.get("run_id") or "")
        receipt = self.service.quorum.workflow_status({"project": project, "run_id": run_id})
        digest = str(receipt.get("candidate_digest") or "")
        if (
            not digest
            or digest != params.get("candidate_digest")
            or not receipt.get("verified")
            or not receipt.get("reviewed")
            or receipt.get("running")
        ):
            raise ValueError("Review the verified candidate again before saving a decision.")
        scope = str(params.get("scope") or "agent").strip().lower()
        note = str(params.get("content") or "").strip()
        if not note:
            raise ValueError("Enter a decision to remember.")
        note_hash = hashlib.sha256(note.encode()).hexdigest()
        return self.memory_remember(
            {
                "agent_id": agent["id"],
                "scope": scope,
                "kind": "decision",
                "source_provider": "quorum",
                "content": f"{note}\nQuorum {run_id} · candidate {digest}",
                "source_key": f"quorum:{agent['id']}:{scope}:{run_id}:{digest}:{note_hash}",
            }
        )

    def memory_remember(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if not bool(row["memory_enabled"]) or row["memory_provider"] == "off":
            raise ValueError("Memory is turned off for this Superagent")
        if row["memory_provider"] != "specmem":
            raise ValueError(
                f"Superagent uses memory provider '{row['memory_provider']}', not SpecMem"
            )

        content = str(params.get("content") or params.get("text") or "").strip()
        kind = str(params.get("kind") or "decision").strip().lower()
        if kind not in RECORD_KINDS:
            raise ValueError(f"Unsupported memory kind: {kind}")
        req_scope = str(params.get("scope") or "agent").strip().lower()
        if req_scope not in {"agent", "repo"}:
            raise ValueError(
                "Scope must be 'agent' (private) or 'repo' (shared in this repository)"
            )
        owner_id = str(row["id"]) if req_scope == "agent" else str(row["repo_id"])
        verification = str(params.get("verification") or "user_confirmed").strip().lower()
        tags = tuple(str(t).strip() for t in (params.get("tags") or ()) if str(t).strip())
        file_paths = tuple(
            str(p).strip() for p in (params.get("file_paths") or ()) if str(p).strip()
        )
        symbols = tuple(str(s).strip() for s in (params.get("symbols") or ()) if str(s).strip())
        check_command = str(params.get("check_command") or "").strip()
        pinned = bool(params.get("pinned", False))
        source_key = str(params.get("source_key") or "").strip()

        ev_list: list[EvidenceRef] = []
        git_info = None
        if Path(row["repo_path"]).is_dir():
            try:
                git_info = resolve_git_repo(row["repo_path"])
            except ValueError:
                git_info = None
        if git_info or file_paths or symbols or check_command or params.get("job_id"):
            blobs: dict[str, str] = {}
            if git_info and file_paths:
                hashed = hash_working_files(Path(git_info["toplevel"]), file_paths)
                blobs = {k: v for k, v in hashed.items() if v is not None}
            ev_list.append(
                EvidenceRef(
                    job_id=str(params.get("job_id") or ""),
                    turn_id=str(params.get("turn_id") or ""),
                    commit_sha=(git_info or {}).get("commit_sha", ""),
                    branch=(git_info or {}).get("branch", ""),
                    file_paths=file_paths,
                    symbols=symbols,
                    file_blobs=blobs,
                    check_command=check_command,
                    source_provider=str(params.get("source_provider") or "user"),
                )
            )

        store = self.store_for_repo(str(row["repo_id"]))
        record = store.remember(
            content,
            scope=req_scope,
            owner_id=owner_id,
            repo_id=str(row["repo_id"]),
            kind=kind,
            status="accepted",
            verification=verification,
            source_key=source_key,
            tags=tags,
            evidence=ev_list,
            pinned=pinned,
        )
        if record is None:
            return {"suppressed": True, "record": None}
        return {"suppressed": False, "record": record.to_dict()}

    def _working_path_for_params(self, row: dict[str, Any], params: dict[str, Any]) -> Path:
        project_id = str(params.get("project") or "").strip()
        if project_id:
            candidate = self.service.project(project_id)
            git_info = resolve_git_repo(candidate)
            repo_rows = self.service._all(
                "SELECT repo_id FROM superagent_repos WHERE git_common_dir = ?",
                (git_info["git_common_dir"],),
            )
            if not repo_rows or str(repo_rows[0]["repo_id"]) != str(row["repo_id"]):
                raise PermissionError(
                    f"Superagent '{row['name']}' is bound to a different Git repository."
                )
            return candidate
        return Path(str(row["repo_path"]))

    def memory_recall(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if not bool(row["memory_enabled"]) or row["memory_provider"] != "specmem":
            return {
                "items": [],
                "stale": [],
                "generation": 0,
                "estimated_tokens": 0,
                "enabled": False,
            }
        store = self.store_for_repo(str(row["repo_id"]))
        working_path = self._working_path_for_params(row, params)
        snapshot = self._snapshot_for_agent(row, working_path=working_path)
        result = store.recall(
            str(params.get("query") or ""),
            allowed_scopes=_agent_allowed_scopes(row),
            repo_snapshot=snapshot,
            symbols=tuple(str(s) for s in (params.get("symbols") or ())),
            paths=tuple(str(p) for p in (params.get("paths") or ())),
            limit=int(params.get("limit") or 3),
            max_tokens=int(params.get("max_tokens") or 600),
            include_stale=bool(params.get("include_stale", False)),
            include_history=bool(params.get("include_history", False)),
            include_proposed=bool(params.get("include_proposed", False)),
            snapshot_resolver=lambda req_paths: self._snapshot_for_agent(
                row, working_path=working_path, extra_paths=req_paths
            ),
        )
        return {**result.to_dict(), "enabled": True}

    def memory_list(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if row["memory_provider"] != "specmem":
            return {
                "items": [],
                "enabled": bool(row["memory_enabled"]),
                "provider": row["memory_provider"],
            }
        store = self.store_for_repo(str(row["repo_id"]))
        snapshot = self._snapshot_for_agent(
            row, working_path=self._working_path_for_params(row, params)
        )
        items = store.list_records(
            allowed_scopes=_agent_allowed_scopes(row),
            repo_snapshot=snapshot,
            include_history=bool(params.get("include_history", False)),
            limit=int(params.get("limit") or 50),
        )
        return {
            "items": items,
            "enabled": bool(row["memory_enabled"]),
            "provider": str(row["memory_provider"]),
            "generation": store.generation(),
        }

    def memory_inspect(self, params: dict[str, Any]) -> dict[str, Any] | None:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if row["memory_provider"] != "specmem":
            return None
        store = self.store_for_repo(str(row["repo_id"]))
        snapshot = self._snapshot_for_agent(
            row, working_path=self._working_path_for_params(row, params)
        )
        return store.inspect(
            str(params.get("memory_id") or ""),
            allowed_scopes=_agent_allowed_scopes(row),
            repo_snapshot=snapshot,
        )

    def memory_correct(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if row["memory_provider"] != "specmem":
            raise ValueError("Correction requires SpecMem storage")
        store = self.store_for_repo(str(row["repo_id"]))
        record = store.correct(
            str(params.get("memory_id") or ""),
            expected_revision=int(params["expected_revision"]),
            new_text=str(params.get("content") or params.get("text") or ""),
            allowed_scopes=_agent_allowed_scopes(row),
            reason=str(params.get("reason") or ""),
        )
        return {"record": record.to_dict()}

    def memory_accept(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if row["memory_provider"] != "specmem":
            raise ValueError("Proposal acceptance requires SpecMem storage")
        store = self.store_for_repo(str(row["repo_id"]))
        record = store.accept_proposal(
            str(params.get("memory_id") or ""),
            allowed_scopes=_agent_allowed_scopes(row),
        )
        return {"record": record.to_dict()}

    def memory_forget(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if row["memory_provider"] != "specmem":
            return {"forgotten": False, "reason": "provider_unsupported"}
        store = self.store_for_repo(str(row["repo_id"]))
        expected = params.get("expected_revision")
        receipt = store.forget(
            str(params.get("memory_id") or ""),
            allowed_scopes=_agent_allowed_scopes(row),
            expected_revision=int(expected) if expected is not None else None,
            suppress=bool(params.get("suppress", True)),
        )
        return receipt.to_dict()

    def memory_clear(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        if row["memory_provider"] != "specmem":
            return {"cleared": 0}
        store = self.store_for_repo(str(row["repo_id"]))
        count = store.clear_owner(
            scope="agent",
            owner_id=str(row["id"]),
            suppress=bool(params.get("suppress", False)),
        )
        return {"cleared": count, "agent_id": str(row["id"])}

    def memory_explain(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self._get_row(_resolve_canonical_agent_id(params))
        job_id = str(params.get("job_id") or "").strip()
        if not job_id:
            raise ValueError("job_id is required")
        rows = self.service._all(
            "SELECT supplied_json, generation, created FROM superagent_turn_memory "
            "WHERE job_id = ? AND agent_id = ?",
            (job_id, row["id"]),
        )
        if not rows:
            return {"job_id": job_id, "agent_id": str(row["id"]), "items": [], "stale": []}
        payload = json.loads(rows[0]["supplied_json"])
        # Re-authorize every supplied record against current store state so
        # forgotten records never resurface via cached turn explanations.
        store = self.store_for_repo(str(row["repo_id"]))
        scopes = _agent_allowed_scopes(row)
        surviving = []
        for entry in payload.get("items") or ():
            rec_id = str(entry.get("id") or "")
            inspected = store.inspect(rec_id, allowed_scopes=scopes)
            if inspected is not None:
                surviving.append(
                    {
                        **entry,
                        "current_status": inspected["record"]["status"],
                    }
                )
        return {
            "job_id": job_id,
            "agent_id": str(row["id"]),
            "generation": int(rows[0]["generation"]),
            "items": surviving,
            "stale": payload.get("stale") or [],
        }

    def resolve_agent_for_task(
        self,
        project_id: str,
        params: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Resolve a trusted Superagent binding respecting explicit detach/select/inherit modes."""
        mode = str(params.get("superagent_mode") or "").strip().lower()
        if mode == "detach":
            return None
        if "superagent_id" in params and not str(params.get("superagent_id") or "").strip():
            return None
        agent_id = str(params.get("superagent_id") or "").strip()
        if not agent_id and mode != "select" and params.get("parent_id"):
            conv_id, _ = self._resolve_root_conversation(str(params["parent_id"]))
            linked = self.service._all(
                "SELECT agent_id FROM superagent_sessions WHERE conversation_id = ?",
                (conv_id,),
            )
            if linked:
                agent_id = str(linked[0]["agent_id"])
        if not agent_id:
            return None
        agent = self._get_row(agent_id)
        if agent["status"] == "paused":
            raise ValueError(
                f"Superagent '{agent['name']}' is paused. Resume it before starting work."
            )
        if agent["status"] == "archived":
            raise ValueError(f"Superagent '{agent['name']}' is archived.")
        root = self.service.project(project_id)
        git_info = resolve_git_repo(root)
        repo_rows = self.service._all(
            "SELECT repo_id FROM superagent_repos WHERE git_common_dir = ?",
            (git_info["git_common_dir"],),
        )
        if not repo_rows or str(repo_rows[0]["repo_id"]) != str(agent["repo_id"]):
            raise PermissionError(
                f"Superagent '{agent['name']}' is bound to a different Git repository."
            )
        return agent

    def prepare_turn_context(
        self,
        project_id: str,
        params: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Assemble bounded, checkout-verified memory context OUTSIDE DesktopService.lock."""
        agent = self.resolve_agent_for_task(project_id, params)
        if agent is None:
            return None

        private_task = bool(params.get("private_task", False))
        memory_active = (
            not private_task
            and bool(agent["memory_enabled"])
            and str(agent["memory_provider"]) == "specmem"
        )
        scopes = _agent_allowed_scopes(agent)
        worker_env = {
            "SUPERQODE_SUPERAGENT_ID": str(agent["id"]),
            "SUPERQODE_SUPERAGENT_REPO_ID": str(agent["repo_id"]),
            "SUPERQODE_MEMORY_ENABLED": "1" if memory_active else "0",
        }
        if memory_active:
            worker_env["SUPERQODE_SPECMEM_DB"] = str(self.db_path_for_repo(str(agent["repo_id"])))
            worker_env["SUPERQODE_SUPERAGENT_SCOPES"] = json.dumps(
                [[s, o] for s, o in scopes], ensure_ascii=False
            )

        # Slash commands and private turns are always passed through verbatim.
        prompt = str(params.get("prompt") or "").strip()
        suppress = private_task or prompt.startswith("/")
        requested_role = "" if suppress else str(params.get("include_role") or "").strip()
        if requested_role and requested_role != str(agent["role"]).strip():
            raise ValueError("The engineer role changed. Review the brief again.")
        if not memory_active or suppress:
            return {
                "agent": agent,
                "memory_active": memory_active,
                "envelope": {
                    "agent_id": str(agent["id"]),
                    "agent_name": str(agent["name"]),
                    "brief": f"Repository responsibility (user preference): {requested_role}",
                    "item_ids": [],
                    "generation": 0,
                }
                if requested_role
                else None,
                "explain": None,
                "worker_env": worker_env,
            }

        root = self.service.project(project_id)
        store = self.store_for_repo(str(agent["repo_id"]))
        snapshot = self._snapshot_for_agent(agent, working_path=root)
        recalled = store.recall(
            prompt,
            allowed_scopes=scopes,
            repo_snapshot=snapshot,
            limit=3,
            max_tokens=600,
            include_stale=False,
            snapshot_resolver=lambda req_paths: self._snapshot_for_agent(
                agent, working_path=root, extra_paths=req_paths
            ),
        )
        items_dicts = [hit.to_dict() for hit in recalled.items]
        brief = format_memory_brief(str(agent["name"]), items_dicts, max_tokens=600)
        explain = {
            "items": [
                {
                    "id": hit.record.id,
                    "revision": hit.record.revision,
                    "kind": hit.record.kind,
                    "verification": hit.record.verification,
                    "applicability": hit.applicability,
                    "match_reasons": list(hit.match_reasons),
                }
                for hit in recalled.items
            ],
            "stale": [
                {
                    "id": hit.record.id,
                    "kind": hit.record.kind,
                    "reason": hit.applicability_reason,
                }
                for hit in recalled.stale
            ],
            "generation": recalled.generation,
            "estimated_tokens": recalled.estimated_tokens,
        }
        if requested_role:
            brief = (
                f"Repository responsibility (user preference): {requested_role}\n{brief}".strip()
            )
        explain["brief_digest"] = hashlib.sha256(brief.encode()).hexdigest()
        envelope = (
            {
                "agent_id": str(agent["id"]),
                "agent_name": str(agent["name"]),
                "brief": brief,
                "item_ids": [hit.record.id for hit in recalled.items],
                "generation": recalled.generation,
            }
            if brief
            else None
        )
        return {
            "agent": agent,
            "memory_active": True,
            "envelope": envelope,
            "explain": explain if (recalled.items or recalled.stale) else None,
            "worker_env": worker_env,
        }

    def detach_conversation(self, conversation_id: str) -> None:
        """Remove any stored Superagent binding for a conversation inside DesktopService.lock."""
        conv = str(conversation_id or "").strip()
        if conv:
            self.service._write(
                "DELETE FROM superagent_sessions WHERE conversation_id = ?",
                (conv,),
            )

    def record_turn_binding(
        self,
        *,
        job_id: str,
        project_id: str,
        conversation_id: str,
        prepared: dict[str, Any],
    ) -> None:
        """Persist session linkage and turn-memory provenance inside DesktopService.lock."""
        agent = prepared["agent"]
        now = time.time()
        self.service._write(
            "INSERT OR REPLACE INTO superagent_sessions(conversation_id, agent_id, project_id, created) "
            "VALUES(?, ?, ?, ?)",
            (conversation_id, str(agent["id"]), project_id, now),
        )
        explain = prepared.get("explain")
        if explain:
            self.service._write(
                "INSERT OR REPLACE INTO superagent_turn_memory(job_id, agent_id, supplied_json, generation, created) "
                "VALUES(?, ?, ?, ?, ?)",
                (
                    job_id,
                    str(agent["id"]),
                    json.dumps(explain, ensure_ascii=False),
                    int(explain.get("generation") or 0),
                    now,
                ),
            )

    def observe_completed_job(self, job_id: str) -> list[str]:
        """Capture strictly verified check outcomes after a Superagent job commits.

        Runs outside `DesktopService.lock`. Never fabricates a passing test from
        assistant prose, missing exit codes, or cancelled runs.
        """
        rows = self.service._all(
            "SELECT id, project, status, request FROM jobs WHERE id = ?", (job_id,)
        )
        if not rows:
            return []
        job = rows[0]
        if str(job["status"]) == "cancelled":
            return []
        request = json.loads(job["request"] or "{}")
        agent_id = str(request.get("superagent_id") or "").strip()
        if not agent_id or bool(request.get("private_task", False)):
            return []
        try:
            agent = self._get_row(agent_id)
        except ValueError:
            return []
        if not bool(agent["memory_enabled"]) or str(agent["memory_provider"]) != "specmem":
            return []

        events = self.service._all(
            "SELECT seq, payload FROM events WHERE job = ? ORDER BY seq ASC",
            (job_id,),
        )
        if not events:
            return []

        cwd = Path(str(request.get("cwd") or agent["repo_path"]))
        git_info = None
        if cwd.is_dir():
            try:
                git_info = resolve_git_repo(cwd)
            except ValueError:
                git_info = None

        store = self.store_for_repo(str(agent["repo_id"]))
        recorded_ids: list[str] = []
        commands_by_call_id: dict[str, str] = {}
        # Track sequence numbers of file edits so checks never anchor post-check edits.
        file_edit_seqs: dict[str, int] = {}
        pending_checks: list[tuple[int, str, bool, int, tuple[str, ...]]] = []

        for row in events:
            seq = int(row["seq"])
            try:
                ev = json.loads(row["payload"])
            except ValueError:
                continue
            ev_type = str(ev.get("type") or "")
            data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
            inner_event = str(data.get("event") or "")
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else data

            if ev_type == "harness_event" and inner_event == "diff":
                for ch in payload.get("changes") or ():
                    if isinstance(ch, dict) and ch.get("path"):
                        file_edit_seqs[str(ch["path"])] = seq
                continue

            if ev_type == "harness_event" and inner_event in {"tool_call", "tool_start"}:
                call_id = str(
                    payload.get("tool_call_id")
                    or payload.get("toolCallId")
                    or payload.get("call_id")
                    or payload.get("id")
                    or ""
                ).strip()
                args = _extract_tool_args(payload)
                cmd = str(
                    args.get("command")
                    or args.get("cmd")
                    or args.get("command_line")
                    or args.get("CommandLine")
                    or ""
                ).strip()
                tool_name = (
                    str(payload.get("tool_name") or payload.get("name") or "").strip().lower()
                )
                if call_id and cmd and tool_name in _SHELL_TOOL_NAMES:
                    commands_by_call_id[call_id] = cmd
                if tool_name in {
                    "write_file",
                    "edit_file",
                    "create_file",
                    "replace_file_content",
                    "apply_patch",
                }:
                    edited = str(args.get("path") or args.get("file_path") or "").strip()
                    if edited:
                        file_edit_seqs[edited] = seq
                continue

            # Path A: Structured host check_result events (require explicit int exit_code + real runner).
            if ev_type == "check_result" or (
                ev_type == "harness_event" and inner_event == "check_result"
            ):
                raw_exit = payload.get("exit_code")
                if not isinstance(raw_exit, int) or isinstance(raw_exit, bool):
                    continue  # Never fabricate an exit code from a Boolean `passed` flag.
                passed = payload.get("passed")
                if isinstance(passed, bool) and passed != (raw_exit == 0):
                    continue  # Reject contradictory status.
                cmd = str(payload.get("command") or payload.get("name") or "").strip()
                if not _is_real_check_command(cmd):
                    continue
                pending_checks.append(
                    (seq, cmd, raw_exit == 0, raw_exit, tuple(file_edit_seqs.keys()))
                )
                continue

            # Path B: Strictly verified CLI command execution (matched tool_call + explicit int exit_code).
            if ev_type == "harness_event" and inner_event in {"tool_result", "tool_end"}:
                raw_exit = payload.get("exit_code")
                if not isinstance(raw_exit, int) or isinstance(raw_exit, bool):
                    continue
                if payload.get("success") is False and raw_exit == 0:
                    continue
                status_text = str(payload.get("status") or "").strip().lower()
                if status_text in {"cancelled", "canceled", "interrupted"}:
                    continue
                call_id = str(
                    payload.get("tool_call_id")
                    or payload.get("toolCallId")
                    or payload.get("call_id")
                    or payload.get("id")
                    or ""
                ).strip()
                # Require a trusted matching tool_call and consume each call_id once.
                cmd = commands_by_call_id.pop(call_id, "").strip() if call_id else ""
                if not cmd or not _is_real_check_command(cmd):
                    continue
                pending_checks.append(
                    (seq, cmd, raw_exit == 0, raw_exit, tuple(file_edit_seqs.keys()))
                )

        # Preserve all affected paths; if any file was edited AFTER the check ran,
        # mark that file's blob as invalidated so the earlier pass is flagged stale
        # rather than falsely remaining current on a modified checkout.
        for check_seq, cmd, passed, exit_code, seen_before in pending_checks:
            post_edited = {
                path for path, edit_seq in file_edit_seqs.items() if edit_seq > check_seq
            }
            all_files = tuple(dict.fromkeys([*seen_before, *post_edited]))
            self._record_check_observation(
                store=store,
                agent=agent,
                job_id=job_id,
                seq=check_seq,
                command=cmd,
                passed=passed,
                exit_code=exit_code,
                git_info=git_info,
                changed_files=all_files,
                invalidated_files=post_edited,
                recorded_ids=recorded_ids,
            )

        return recorded_ids

    def _record_check_observation(
        self,
        *,
        store: SpecMemStore,
        agent: dict[str, Any],
        job_id: str,
        seq: int,
        command: str,
        passed: bool,
        exit_code: int,
        git_info: dict[str, str] | None,
        changed_files: Sequence[str],
        invalidated_files: set[str] | frozenset[str] = frozenset(),
        recorded_ids: list[str],
    ) -> None:
        unique_files = tuple(dict.fromkeys(changed_files))[:12]
        blobs: dict[str, str] = {}
        if unique_files:
            to_hash = [p for p in unique_files if p not in invalidated_files]
            if git_info and to_hash:
                hashed = hash_working_files(Path(git_info["toplevel"]), to_hash)
                blobs = {k: v for k, v in hashed.items() if v is not None}
            for p in unique_files:
                if p in invalidated_files:
                    # Sentinel OID that cannot match any real Git blob hash, forcing stale status
                    # until a newer check runs against the post-edit files.
                    blobs[p] = "invalidated_by_post_check_edit"
        kind = "check_result" if passed else "failure_repair"
        outcome = "passed" if passed else f"failed (exit {exit_code})"
        text = f"Check `{command}` {outcome}."
        rec = store.observe(
            text,
            scope="agent",
            owner_id=str(agent["id"]),
            repo_id=str(agent["repo_id"]),
            source_key=f"job:{job_id}:seq:{seq}",
            kind=kind,
            verification="observed",
            tags=("check", "passed" if passed else "failed"),
            evidence=(
                EvidenceRef(
                    job_id=job_id,
                    commit_sha=(git_info or {}).get("commit_sha", ""),
                    branch=(git_info or {}).get("branch", ""),
                    file_paths=unique_files,
                    file_blobs=blobs,
                    check_command=command,
                    exit_code=exit_code,
                    source_provider="superqode-observer",
                ),
            ),
        )
        if rec is not None:
            recorded_ids.append(rec.id)

    def handle(
        self,
        action: str,
        params: dict[str, Any],
        *,
        allowed_projects: set[str] | None = None,
    ) -> Any:
        """Dispatch `superagents.*` RPCs (optionally constrained to `allowed_projects`)."""
        companion = allowed_projects is not None
        if action == "draft_workorder" and not companion:
            return self.draft_workorder(params)
        if action == "remember_decision" and not companion:
            return self.remember_decision(params)
        if action == "turn_preview" and not companion:
            context = self.prepare_turn_context(str(params["project"]), params)
            if not context:
                raise ValueError("Select an engineer in this repository.")
            return {
                "brief": (context.get("envelope") or {}).get("brief", ""),
                "explain": context.get("explain") or {},
                "role": str(context["agent"]["role"]),
            }
        if allowed_projects is not None:
            if action == "list":
                return self.list(params, allowed_projects=allowed_projects)
            if action == "create":
                # Creation has no agent ID yet: authorize the target project (or the
                # project of the source session) against this device's shared grants.
                project_id = str(params.get("project") or "").strip()
                session_id = str(params.get("session_id") or "").strip()
                if session_id:
                    try:
                        _, session_project = self._resolve_root_conversation(session_id)
                    except Exception:
                        raise PermissionError("Session is not authorized for this device") from None
                    if project_id and project_id != session_project:
                        raise PermissionError("Superagent is not authorized for this device")
                    project_id = session_project
                if not project_id or project_id not in allowed_projects:
                    raise PermissionError("Superagent is not authorized for this device")
                created = self.create(params)
                return self.get({"id": created["id"]}, companion=True)
            # Resolve ONE canonical target ID (rejecting conflicting aliases) before authorization.
            agent_id = _resolve_canonical_agent_id(params, allow_target=(action == "consult"))
            if not agent_id:
                raise PermissionError("Superagent is not authorized for this device")
            try:
                row = self._get_row(agent_id)
            except ValueError:
                raise PermissionError("Superagent is not authorized for this device") from None
            if str(row["project_id"]) not in allowed_projects:
                raise PermissionError("Superagent is not authorized for this device")
            if action == "consult":
                req_id = str(params.get("requester_agent_id") or "").strip()
                if not req_id:
                    raise PermissionError("Requester Superagent is required for consultation")
                try:
                    req_row = self._get_row(req_id)
                except ValueError:
                    raise PermissionError(
                        "Requester Superagent is not authorized for this device"
                    ) from None
                if str(req_row["project_id"]) not in allowed_projects:
                    raise PermissionError("Requester Superagent is not authorized for this device")

        if action == "create":
            return self.create(params)
        if action == "get":
            return self.get(params, companion=companion)
        if action == "list":
            return self.list(params, allowed_projects=allowed_projects)
        if action == "update":
            updated = self.update(params)
            if companion:
                return self.get({"id": updated["id"]}, companion=True)
            return updated
        if action in {"retained", "retained.clear"} and not companion:
            return self.retained_memory(params, clear=action == "retained.clear")
        if action == "delete.preview" and not companion:
            return self.deletion_preview(params)
        if action == "delete":
            return self.delete(params)
        if action == "memory.remember":
            return self.memory_remember(params)
        if action == "memory.recall":
            return self.memory_recall(params)
        if action == "memory.list":
            return self.memory_list(params)
        if action == "memory.inspect":
            return self.memory_inspect(params)
        if action == "memory.correct":
            return self.memory_correct(params)
        if action == "memory.accept":
            return self.memory_accept(params)
        if action == "memory.forget":
            return self.memory_forget(params)
        if action == "memory.clear":
            return self.memory_clear(params)
        if action == "memory.explain":
            return self.memory_explain(params)
        if action == "memory.consolidate":
            return self.memory_consolidate(params)
        if action == "memory.promote":
            return self.memory_promote(params)
        if action == "consult":
            return self.consult(params, allowed_projects=allowed_projects)
        raise ValueError(f"Unknown superagents action: {action}")

    def memory_consolidate(self, params: dict[str, Any]) -> dict[str, Any]:
        """Run deterministic (or grounded on-device synthesized) consolidation for one Superagent."""
        row = self._get_row(_resolve_canonical_agent_id(params))
        if not bool(row["memory_enabled"]) or row["memory_provider"] != "specmem":
            return {
                "dry_run": bool(params.get("dry_run", False)),
                "merged_count": 0,
                "superseded_ids": [],
                "created_id": "",
                "candidates": [],
                "active_count": 0,
                "enabled": False,
            }
        store = self.store_for_repo(str(row["repo_id"]))
        snapshot = self._snapshot_for_agent(
            row, working_path=self._working_path_for_params(row, params)
        )
        result = store.consolidate(
            allowed_scopes=_agent_allowed_scopes(row),
            repo_snapshot=snapshot,
            dry_run=bool(params.get("dry_run", False)),
            synthesized_text=str(params.get("synthesized_text") or ""),
            source_ids=tuple(str(s) for s in (params.get("source_ids") or ()) if str(s).strip()),
            synthesis_provider=str(params.get("synthesis_provider") or "deterministic"),
        )
        return {**result, "enabled": True}

    def memory_promote(self, params: dict[str, Any]) -> dict[str, Any]:
        """Atomically promote a current, accepted agent memory into shared repo scope."""
        row = self._get_row(_resolve_canonical_agent_id(params))
        if not bool(row["memory_enabled"]) or row["memory_provider"] != "specmem":
            raise ValueError("Memory is turned off for this Superagent")
        memory_id = str(params.get("memory_id") or "").strip()
        expected_rev = params.get("expected_revision")
        store = self.store_for_repo(str(row["repo_id"]))
        return store.promote_to_repo(
            memory_id,
            allowed_scopes=_agent_allowed_scopes(row),
            repo_id=str(row["repo_id"]),
            expected_revision=int(expected_rev) if expected_rev is not None else None,
            promoted_by=str(row["id"]),
        )

    def consult(
        self,
        params: dict[str, Any],
        *,
        allowed_projects: set[str] | None = None,
    ) -> dict[str, Any]:
        """Read-only cross-repo consultation restricted to shared repo-level evidence.

        - Validates both requester and target Superagents.
        - Never exposes private `agent`-scoped memories or raw stale records across repos.
        - Enforces single-hop & cycle bounds.
        - Never copies, merges, or mutates either Superagent's store.
        """
        target_id = _resolve_canonical_agent_id(params, allow_target=True)
        target = self._get_row(target_id)
        if allowed_projects is not None and str(target["project_id"]) not in allowed_projects:
            raise PermissionError("Target Superagent is not authorized for this device")

        requester_id = str(params.get("requester_agent_id") or "").strip()
        if not requester_id:
            raise ValueError("Requester Superagent ID is required for consultation")
        requester = self._get_row(requester_id)
        if allowed_projects is not None and str(requester["project_id"]) not in allowed_projects:
            raise PermissionError("Requester Superagent is not authorized for this device")
        if str(requester["id"]) == str(target["id"]):
            raise ValueError("Choose a different Superagent to consult")

        raw_chain = params.get("consult_chain") or ()
        chain = [str(item).strip() for item in raw_chain if str(item).strip()]
        if str(requester["id"]) not in chain:
            chain.append(str(requester["id"]))
        if str(target["id"]) in chain:
            raise ValueError("Cyclic Superagent consultation is not allowed")
        if len(chain) > 1:
            raise ValueError("Superagent consultation is bounded to a single hop")

        query = str(params.get("query") or "").strip()
        if not query:
            raise ValueError("Enter a question or topic to consult")

        if not bool(target["memory_enabled"]) or target["memory_provider"] != "specmem":
            return {
                "read_only": True,
                "enabled": False,
                "consulted_agent_id": str(target["id"]),
                "consulted_agent_name": str(target["name"]),
                "consulted_repo_id": str(target["repo_id"]),
                "consulted_project_id": str(target["project_id"]),
                "items": [],
                "stale_count": 0,
                "brief": "",
                "consult_chain": [*chain, str(target["id"])],
                "hop_depth": len(chain),
            }

        # Restrict cross-repo consultation strictly to shared `repo`-scoped memory;
        # private `agent`-scoped memories are never leaked across Superagents.
        shared_scopes = (("repo", str(target["repo_id"])),)
        max_tokens = min(max(int(params.get("max_tokens") or 500), 100), 1200)
        store = self.store_for_repo(str(target["repo_id"]))
        snapshot = self._snapshot_for_agent(target)
        recalled = store.recall(
            query,
            allowed_scopes=shared_scopes,
            repo_snapshot=snapshot,
            limit=min(max(int(params.get("limit") or 3), 1), 6),
            max_tokens=max_tokens,
            include_stale=False,
            snapshot_resolver=lambda req_paths: self._snapshot_for_agent(
                target, extra_paths=req_paths
            ),
        )
        recalled_dict = recalled.to_dict()
        brief = format_memory_brief(
            str(target["name"]), recalled_dict["items"], max_tokens=max_tokens
        )
        return {
            "read_only": True,
            "enabled": True,
            "consulted_agent_id": str(target["id"]),
            "consulted_agent_name": str(target["name"]),
            "consulted_repo_id": str(target["repo_id"]),
            "consulted_project_id": str(target["project_id"]),
            "items": recalled_dict["items"],
            "stale_count": len(recalled_dict["stale"]),
            "estimated_tokens": recalled_dict["estimated_tokens"],
            "generation": recalled_dict["generation"],
            "brief": brief,
            "consult_chain": [*chain, str(target["id"])],
            "hop_depth": len(chain),
        }
