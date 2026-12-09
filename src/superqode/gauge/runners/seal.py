"""Human-authorized cryptographic seal for tests and Pact/OpenAPI contracts.

Prevents AI coding agents from silently editing, weakening, or rewriting tests
and contracts to match buggy implementation code. Any change to a sealed file
requires explicit human re-authorization (`sq quorum seal`).
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from superqode.gauge.record import sha256_file

SEAL_REL_PATH = ".superqode/test-seal.json"


@dataclass
class SealVerification:
    sealed: bool
    passed: bool
    authorized_by: str = ""
    sealed_at: str = ""
    checked_count: int = 0
    modified_files: list[str] = field(default_factory=list)
    deleted_files: list[str] = field(default_factory=list)
    summary: str = ""


def _default_human_actor(root: Path) -> str:
    try:
        name = subprocess.run(
            ["git", "config", "user.name"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
        email = subprocess.run(
            ["git", "config", "user.email"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
        if name and email:
            return f"{name} <{email}>"
        if name or email:
            return name or email
    except Exception:
        pass
    return "human-approver"


def _discover_matching_files(root: Path, patterns: list[str]) -> list[Path]:
    root = root.resolve()
    matched: list[Path] = []
    skip_dirs = {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".superqode",
        "dist",
        "build",
    }
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in skip_dirs for part in path.relative_to(root).parts):
            continue
        if any(fnmatch.fnmatch(rel, pat) for pat in patterns):
            matched.append(path)
    return matched


def seal_tests(
    root: str | Path,
    patterns: list[str],
    *,
    actor: str = "",
    note: str = "Human-authorized test and contract baseline",
) -> dict[str, Any]:
    """Cryptographically seal all matching test and contract files under human authorization."""
    root_path = Path(root).resolve()
    files = _discover_matching_files(root_path, patterns)
    digests = {f.relative_to(root_path).as_posix(): sha256_file(f) for f in files}
    payload: dict[str, Any] = {
        "format": "supergauge.test-seal/1",
        "authorized_by": actor.strip() or _default_human_actor(root_path),
        "sealed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": note,
        "patterns": list(patterns),
        "files": digests,
    }
    seal_path = root_path / SEAL_REL_PATH
    seal_path.parent.mkdir(parents=True, exist_ok=True)
    seal_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def verify_test_seal(root: str | Path) -> SealVerification:
    """Verify every sealed test and contract file matches its human-approved sha256 digest."""
    root_path = Path(root).resolve()
    seal_path = root_path / SEAL_REL_PATH
    if not seal_path.exists():
        return SealVerification(
            sealed=False,
            passed=True,
            summary="No human test seal (.superqode/test-seal.json) present.",
        )

    try:
        data = json.loads(seal_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return SealVerification(
            sealed=True,
            passed=False,
            summary=f"Corrupted test seal file: {exc}",
        )

    files = data.get("files") or {}
    modified: list[str] = []
    deleted: list[str] = []
    for rel_path, expected_digest in files.items():
        target = root_path / rel_path
        if not target.exists():
            deleted.append(rel_path)
            continue
        actual = sha256_file(target)
        if actual != expected_digest:
            modified.append(rel_path)

    passed = len(modified) == 0 and len(deleted) == 0
    parts: list[str] = []
    if modified:
        parts.append(f"unauthorized edits to sealed tests/contracts: {', '.join(modified)}")
    if deleted:
        parts.append(f"deleted sealed tests/contracts: {', '.join(deleted)}")

    return SealVerification(
        sealed=True,
        passed=passed,
        authorized_by=str(data.get("authorized_by") or ""),
        sealed_at=str(data.get("sealed_at") or ""),
        checked_count=len(files),
        modified_files=modified,
        deleted_files=deleted,
        summary=(
            f"All {len(files)} human-sealed test/contract file(s) intact (authorized by {data.get('authorized_by')})."
            if passed
            else "Test seal violation — "
            + "; ".join(parts)
            + ". Re-run `sq quorum seal` only after human review."
        ),
    )
