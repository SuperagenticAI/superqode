"""File-backed clean-context stage workspace (`stash/`) for Factory WorkOrders.

Persists bulky stage outputs, triage decisions, review verdicts, and evidence as
structured JSON/Markdown files inside `.superqode/workorders/<wo-id>/stash/` so
downstream stages (especially reviewers and testers) read concise previews and
inspect artifacts on disk with a fresh context window instead of inheriting the
author's reasoning transcript.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from superqode.factory.definition import project_path

_MAX_PREVIEW_CHARS = 280
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_slug(name: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("-", str(name or "item")).strip("-.")
    return cleaned[:80] or "item"


def stash_root(root: str | Path, work_order_id: str) -> Path:
    root_path = Path(root).resolve()
    safe_wo = _safe_slug(work_order_id)
    return project_path(root_path, f".superqode/workorders/{safe_wo}/stash")


def write_stash_entry(
    root: str | Path,
    work_order_id: str,
    *,
    category: str,
    name: str,
    payload: Any,
) -> dict[str, Any]:
    """Write one structured artifact into the WorkOrder's file-backed stash."""
    safe_cat = _safe_slug(category)
    safe_name = _safe_slug(name)
    folder = stash_root(root, work_order_id) / safe_cat
    folder.mkdir(parents=True, exist_ok=True)
    is_text = isinstance(payload, str)
    ext = ".md" if is_text else ".json"
    path = folder / f"{safe_name}{ext}"
    text = payload if is_text else json.dumps(payload, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")
    preview = text.strip().replace("\n", " ")
    if len(preview) > _MAX_PREVIEW_CHARS:
        preview = preview[: _MAX_PREVIEW_CHARS - 1] + "…"
    return {
        "category": safe_cat,
        "name": safe_name,
        "path": str(path),
        "relative_path": path.relative_to(Path(root).resolve()).as_posix(),
        "bytes": len(text.encode("utf-8")),
        "preview": preview,
    }


def list_stash_entries(root: str | Path, work_order_id: str) -> list[dict[str, Any]]:
    """List all stashed stage artifacts with previews for clean-context downstream stages."""
    root_path = Path(root).resolve()
    base = stash_root(root_path, work_order_id)
    if not base.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        preview = text.strip().replace("\n", " ")
        if len(preview) > _MAX_PREVIEW_CHARS:
            preview = preview[: _MAX_PREVIEW_CHARS - 1] + "…"
        entries.append(
            {
                "category": path.parent.name,
                "name": path.stem,
                "path": str(path),
                "relative_path": path.relative_to(root_path).as_posix(),
                "bytes": path.stat().st_size,
                "preview": preview,
            }
        )
    return entries


def stash_manifest_prompt(root: str | Path, work_order_id: str) -> str:
    """Render a compact file-pointer manifest so downstream stages start clean."""
    entries = list_stash_entries(root, work_order_id)
    if not entries:
        return ""
    lines = ["Stage workspace stash (clean-context file references; inspect on disk if needed):"]
    for entry in entries:
        lines.append(
            f"- [{entry['category']}] {entry['relative_path']} ({entry['bytes']}B): {entry['preview']}"
        )
    return "\n".join(lines)
