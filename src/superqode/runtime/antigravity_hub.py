"""Antigravity daily-driver hub: quota, artifacts, conversations, MCP, plugins, remote-control, update.

Shared by both TUI commands and macOS desktop RPCs. All CLI invocations use
explicit argv (never a shell) and keep auth inside Google's ``agy`` keyring.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import mimetypes
import os
from pathlib import Path
import shutil  # noqa: F401 (tests patch module.shutil.which)
from typing import Any

from superqode.desktop_service.connection_controls import cli_output
from superqode.runtime.antigravity_status import (
    clear_antigravity_cli_cache,
    parse_agy_conversations,
    probe_antigravity_cli,
)
from superqode.runtime.cli_binaries import agy_binary

_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown"})
_MAX_TEXT_ARTIFACT_BYTES = 512 * 1024
_MAX_IMAGE_ARTIFACT_BYTES = 8 * 1024 * 1024


def antigravity_brain_dir() -> Path:
    override = os.environ.get("SUPERQODE_ANTIGRAVITY_BRAIN_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".gemini" / "antigravity-cli" / "brain"


def _require_agy() -> str:
    binary = agy_binary()
    if not binary:
        raise ValueError("Install Antigravity CLI: https://antigravity.google/docs/cli-install")
    return binary


def _format_reset_countdown(iso_timestamp: str | None) -> str:
    if not iso_timestamp:
        return ""
    try:
        reset_at = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    delta = int((reset_at - datetime.now(timezone.utc)).total_seconds())
    if delta <= 0:
        return "now"
    days, rem = divmod(delta, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{max(1, minutes)}m"


def summarize_quota_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a compact UI pill summary plus structured buckets from ``/usage`` JSON."""
    cmd = payload.get("command") if isinstance(payload.get("command"), dict) else {}
    data = cmd.get("data") if isinstance(cmd.get("data"), dict) else payload
    groups_out: list[dict[str, Any]] = []
    compact_parts: list[str] = []

    for group in data.get("groups") or []:
        if not isinstance(group, dict):
            continue
        group_name = str(group.get("name") or "")
        short_group = (
            "Gemini"
            if "gemini" in group_name.lower()
            else group_name.split()[0]
            if group_name
            else ""
        )
        buckets_out: list[dict[str, Any]] = []
        for bucket in group.get("buckets") or []:
            if not isinstance(bucket, dict):
                continue
            frac = bucket.get("remaining_fraction")
            pct = int(round(float(frac) * 100)) if isinstance(frac, (int, float)) else None
            window = str(bucket.get("window") or bucket.get("id") or "")
            reset_time = str(bucket.get("reset_time") or "")
            countdown = _format_reset_countdown(reset_time)
            buckets_out.append(
                {
                    "id": str(bucket.get("id") or ""),
                    "name": str(bucket.get("name") or ""),
                    "window": window,
                    "percent": pct,
                    "reset_time": reset_time,
                    "countdown": countdown,
                    "disabled": bool(bucket.get("disabled")),
                }
            )
            if short_group == "Gemini" and pct is not None:
                label = (
                    "5h"
                    if "5h" in window or "five" in str(bucket.get("name") or "").lower()
                    else "wk"
                )
                suffix = f" ({countdown})" if countdown and label == "5h" else ""
                compact_parts.append(f"{label} {pct}%{suffix}")
        groups_out.append(
            {
                "name": group_name,
                "description": str(group.get("description") or ""),
                "buckets": buckets_out,
            }
        )

    compact = ("Gemini " + " · ".join(compact_parts)) if compact_parts else ""
    return {
        "compact": compact,
        "groups": groups_out,
        "description": str(data.get("description") or ""),
        "response": str(payload.get("response") or "").strip(),
    }


async def fetch_antigravity_quota(root: Path) -> dict[str, Any]:
    """Fetch live Antigravity quota without sending a model prompt."""
    binary = _require_agy()
    raw = await cli_output(
        root,
        [binary, "--print", "/usage", "--output-format", "json"],
        vendor="antigravity",
        timeout=12,
    )
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {"compact": "", "groups": [], "description": "", "response": raw}
    if not isinstance(parsed, dict):
        return {"compact": "", "groups": [], "description": "", "response": raw}
    return summarize_quota_payload(parsed)


def list_antigravity_artifacts(
    *,
    conversation_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List artifacts written under Antigravity's brain directory."""
    brain_root = antigravity_brain_dir()
    if not brain_root.is_dir():
        return {"root": str(brain_root), "artifacts": []}

    resolved_root = brain_root.resolve()
    search_root = resolved_root
    if conversation_id:
        candidate = (resolved_root / str(conversation_id).strip()).resolve()
        if candidate.is_relative_to(resolved_root) and candidate.is_dir():
            search_root = candidate

    collected: list[tuple[float, dict[str, Any]]] = []
    try:
        for path in search_root.rglob("*"):
            try:
                if not path.is_file() or path.is_symlink():
                    continue
                rel = path.relative_to(resolved_root)
                if any(part.startswith(".") or part == "scratch" for part in rel.parts):
                    continue
                stat = path.stat()
                suffix = path.suffix.lower()
                kind = (
                    "markdown"
                    if suffix in _MARKDOWN_EXTENSIONS
                    else "image"
                    if suffix in _IMAGE_EXTENSIONS
                    else "text"
                )
                conv = rel.parts[0] if len(rel.parts) > 1 else ""
                collected.append(
                    (
                        stat.st_mtime,
                        {
                            "relative_path": rel.as_posix(),
                            "path": str(path),
                            "name": path.name,
                            "conversation_id": conv,
                            "kind": kind,
                            "size_bytes": stat.st_size,
                            "modified_at": stat.st_mtime,
                        },
                    )
                )
            except OSError:
                continue
    except OSError:
        return {"root": str(resolved_root), "artifacts": []}

    collected.sort(key=lambda item: item[0], reverse=True)
    return {
        "root": str(resolved_root),
        "artifacts": [row for _, row in collected[: max(1, min(limit, 200))]],
    }


def read_antigravity_artifact(relative_path: str) -> dict[str, Any]:
    """Read one artifact safely from inside Antigravity's brain directory."""
    brain_root = antigravity_brain_dir().resolve()
    cleaned = str(relative_path or "").strip().lstrip("/")
    if not cleaned or ".." in Path(cleaned).parts:
        raise ValueError("Invalid artifact path.")
    target = (brain_root / cleaned).resolve()
    if not target.is_relative_to(brain_root) or not target.is_file() or target.is_symlink():
        raise ValueError("Artifact not found.")

    suffix = target.suffix.lower()
    size = target.stat().st_size
    if suffix in _IMAGE_EXTENSIONS:
        if size > _MAX_IMAGE_ARTIFACT_BYTES:
            raise ValueError("Image artifact exceeds preview size limit.")
        mime = mimetypes.guess_type(target.name)[0] or "image/png"
        b64 = base64.b64encode(target.read_bytes()).decode("ascii")
        return {
            "relative_path": target.relative_to(brain_root).as_posix(),
            "path": str(target),
            "name": target.name,
            "kind": "image",
            "mime_type": mime,
            "data_base64": b64,
            "size_bytes": size,
        }

    if size > _MAX_TEXT_ARTIFACT_BYTES:
        raw = target.read_bytes()[:_MAX_TEXT_ARTIFACT_BYTES]
        text = raw.decode("utf-8", errors="replace") + "\n\n… (truncated)"
    else:
        text = target.read_text(encoding="utf-8", errors="replace")
    return {
        "relative_path": target.relative_to(brain_root).as_posix(),
        "path": str(target),
        "name": target.name,
        "kind": "markdown" if suffix in _MARKDOWN_EXTENSIONS else "text",
        "content": text,
        "size_bytes": size,
    }


async def list_antigravity_conversations(root: Path) -> dict[str, Any]:
    """Return structured Antigravity conversations from ``agy conversations list``."""
    binary = _require_agy()
    raw = await cli_output(
        root, [binary, "conversations", "list"], vendor="antigravity", timeout=15
    )
    return {
        "conversations": parse_agy_conversations(raw),
        "text": raw,
    }


async def run_antigravity_action(
    root: Path,
    category: str,
    action: str,
    arguments: list[str] | None = None,
) -> dict[str, Any]:
    """Execute a validated Antigravity management CLI action (no shell)."""
    binary = _require_agy()
    args = [str(item) for item in (arguments or []) if str(item).strip()]
    if any(any(ord(c) < 32 for c in item) for item in args):
        raise ValueError("Invalid control character in CLI arguments.")
    from superqode.runtime.vendor_hub import _forbidden_flag

    if _forbidden_flag(args, {"--dangerously-skip-permissions"}):
        raise ValueError("SuperQode does not invoke agy with --dangerously-skip-permissions.")

    cat = str(category or "").strip().lower()
    act = str(action or "").strip().lower()

    if cat == "update":
        text = await cli_output(
            root, [binary, "update"], vendor="antigravity", timeout=300, include_stderr=True
        )
        clear_antigravity_cli_cache()
        status = probe_antigravity_cli(refresh=True)
        return {
            "text": text or f"Antigravity CLI is now {status.version_text or 'updated'}.",
            "version": status.version_text,
        }

    if cat == "mcp":
        if act not in {"list", "add", "remove", "enable", "disable"}:
            raise ValueError("Unsupported MCP action.")
        text = await cli_output(
            root, [binary, "mcp", act, *args], vendor="antigravity", timeout=30, include_stderr=True
        )
        return {"text": text or f"MCP {act} completed."}

    if cat == "plugin":
        if act not in {"list", "import", "install", "uninstall", "enable", "disable", "validate"}:
            raise ValueError("Unsupported plugin action.")
        text = await cli_output(
            root,
            [binary, "plugin", act, *args],
            vendor="antigravity",
            timeout=180,
            include_stderr=True,
        )
        return {"text": text or f"Plugin {act} completed."}

    if cat == "remote-control":
        if act not in {"start", "status", "stop"}:
            raise ValueError("Unsupported remote-control action.")
        text = await cli_output(
            root,
            [binary, "remote-control", act, *args],
            vendor="antigravity",
            timeout=30,
            include_stderr=True,
        )
        return {"text": text or f"Remote control {act} completed."}

    if cat == "conversations":
        if act not in {"list", "clean"}:
            raise ValueError("Unsupported conversations action.")
        text = await cli_output(
            root,
            [binary, "conversations", act, *args],
            vendor="antigravity",
            timeout=30,
            include_stderr=True,
        )
        return {
            "text": text or f"Conversations {act} completed.",
            "conversations": parse_agy_conversations(text) if act == "list" else [],
        }

    raise ValueError(f"Unsupported Antigravity action category: {category}")


__all__ = [
    "antigravity_brain_dir",
    "fetch_antigravity_quota",
    "list_antigravity_artifacts",
    "list_antigravity_conversations",
    "read_antigravity_artifact",
    "run_antigravity_action",
    "summarize_quota_payload",
]
