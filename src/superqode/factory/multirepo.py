"""Multi-repo product surface discovery (read-only index + low-confidence Inbox stop)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .definition import load_factory

_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{2,}")
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "when",
        "fix",
        "bug",
        "add",
        "update",
        "change",
        "issue",
        "error",
        "make",
        "into",
        "need",
        "should",
    }
)
_SKIP_DIRS = frozenset(
    {
        ".git",
        ".superqode",
        "node_modules",
        ".venv",
        "venv",
        "dist",
        "build",
        "__pycache__",
        ".build",
    }
)
_CODE_EXTS = frozenset(
    {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".swift",
        ".go",
        ".rs",
        ".java",
        ".kt",
        ".rb",
        ".sql",
        ".yaml",
        ".yml",
        ".md",
    }
)


def _tokenize(text: str) -> set[str]:
    return {
        tok.lower()
        for tok in _TOKEN_RE.findall(text or "")
        if tok.lower() not in _STOPWORDS and len(tok) >= 3
    }


def _scan_repo(repo_path: Path, tokens: set[str], max_files: int = 400) -> tuple[float, list[str]]:
    """Score one repository read-only against ticket/goal tokens."""
    if not repo_path.is_dir():
        return 0.0, []
    matched_files: list[str] = []
    score = 0.0
    scanned = 0

    for entry in sorted(repo_path.rglob("*")):
        if scanned >= max_files:
            break
        rel_parts = entry.relative_to(repo_path).parts
        if any(part in _SKIP_DIRS or part.startswith(".env") for part in rel_parts):
            continue
        if not entry.is_file() or entry.is_symlink():
            continue
        if entry.suffix.lower() not in _CODE_EXTS:
            continue
        scanned += 1
        rel_posix = entry.relative_to(repo_path).as_posix()
        path_tokens = _tokenize(rel_posix)
        path_hits = tokens & path_tokens
        content_hits: set[str] = set()
        if entry.stat().st_size <= 64_000:
            try:
                head = entry.read_text(encoding="utf-8", errors="ignore")[:8000]
                content_hits = tokens & _tokenize(head)
            except OSError:
                pass
        file_score = len(path_hits) * 2.0 + len(content_hits) * 0.5
        if file_score > 0:
            score += file_score
            if len(matched_files) < 8:
                matched_files.append(rel_posix)

    return round(score, 2), matched_files


def discover_impacted_repositories(
    root: str | Path,
    goal: str,
    *,
    confidence_threshold: float = 0.5,
) -> dict[str, Any]:
    """Identify which repositories in a multi-repo Factory surface are impacted by a goal.

    Returns ranked repositories, an honest confidence estimate in [0, 1], and
    `needs_human_confirmation: True` whenever confidence falls below threshold
    so the factory pauses in the Attention Inbox rather than editing the wrong repo.
    """
    root_path = Path(root).resolve()
    definition = load_factory(root=root_path)
    if definition.legacy:
        raise ValueError("Multi-repo discovery requires a versioned FactorySpec")

    declared = list(definition.data["data_context"].get("repositories") or [])
    if not declared:
        declared = [
            {
                "id": definition.data["metadata"]["name"],
                "path": ".",
                "role": definition.data["metadata"].get("description") or "primary repository",
            }
        ]

    tokens = _tokenize(goal)
    ranked: list[dict[str, Any]] = []

    for entry in declared:
        repo_id = str(entry["id"])
        raw_path = str(entry["path"])
        repo_path = (root_path / raw_path).resolve()
        role_text = str(entry.get("role") or "")
        role_hits = tokens & (_tokenize(repo_id) | _tokenize(role_text))
        file_score, matched_files = _scan_repo(repo_path, tokens)
        total_score = round(len(role_hits) * 3.0 + file_score, 2)
        ranked.append(
            {
                "id": repo_id,
                "path": raw_path,
                "resolved_path": str(repo_path),
                "exists": repo_path.is_dir(),
                "role": role_text,
                "score": total_score,
                "role_matches": sorted(role_hits),
                "matched_files": matched_files,
            }
        )

    ranked.sort(key=lambda row: row["score"], reverse=True)
    positive = [row for row in ranked if row["score"] > 0]
    if not positive:
        confidence = 0.0
    elif len(positive) == 1:
        confidence = min(1.0, round(0.45 + min(positive[0]["score"], 11.0) * 0.05, 2))
    else:
        top = positive[0]["score"]
        second = positive[1]["score"]
        separation = (top - second) / max(top, 1.0)
        strength = min(1.0, top / 6.0)
        confidence = round(min(1.0, 0.35 * strength + 0.65 * max(0.25, separation)), 2)

    needs_human = confidence < float(confidence_threshold) or not positive
    return {
        "goal": goal,
        "repository_count": len(ranked),
        "impacted": positive,
        "all_repositories": ranked,
        "confidence": confidence,
        "confidence_threshold": float(confidence_threshold),
        "needs_human_confirmation": needs_human,
        "rationale": (
            f"Matched {len(positive)}/{len(ranked)} repositories with confidence {confidence:.2f}"
            + (
                " (below threshold — pause in Attention Inbox for human confirmation)."
                if needs_human
                else "."
            )
        ),
    }
