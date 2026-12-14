"""Bounded multimodal attachment uploads (PDF, audio, video, images, docs) into <project>/.superqode/uploads/."""

from __future__ import annotations

import base64
from pathlib import Path
import re
import uuid

MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024  # 25 MiB

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "pdf",
    ".mp3": "audio",
    ".wav": "audio",
    ".m4a": "audio",
    ".ogg": "audio",
    ".flac": "audio",
    ".aac": "audio",
    ".mp4": "video",
    ".mov": "video",
    ".webm": "video",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    ".txt": "document",
    ".md": "document",
    ".csv": "document",
    ".json": "document",
    ".yaml": "document",
    ".yml": "document",
    ".xml": "document",
}


def _safe_filename(raw: str) -> tuple[str, str]:
    base = Path(str(raw or "").strip()).name
    if not base or base in {".", ".."}:
        raise ValueError("Provide a valid filename.")
    suffix = Path(base).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported attachment type '{suffix or 'none'}'. "
            "Supported: PDF, audio (mp3/wav/m4a/ogg), video (mp4/mov/webm), images, and text/docs."
        )
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(base).stem).strip("-._") or "attachment"
    return f"{stem[:60]}{suffix}", ALLOWED_EXTENSIONS[suffix]


def _ensure_uploads_ignored(root: Path) -> None:
    sq_dir = root / ".superqode"
    sq_dir.mkdir(parents=True, exist_ok=True)
    gi = sq_dir / ".gitignore"
    existing = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    if "uploads/" not in existing.splitlines():
        prefix = existing if (not existing or existing.endswith("\n")) else existing + "\n"
        gi.write_text(prefix + "uploads/\n", encoding="utf-8")


def upload(service, params: dict) -> dict:
    """Save a base64-encoded multimodal attachment into <project>/.superqode/uploads/."""
    project_id = str(params.get("project") or "").strip()
    if not project_id:
        raise ValueError("Choose a project first.")
    root = service.project(project_id)
    safe_name, kind = _safe_filename(str(params.get("filename") or ""))
    raw_b64 = str(params.get("data_base64") or "").strip()
    if not raw_b64:
        raise ValueError("Attachment data is empty.")
    # Quick base64 length guard before decoding
    if len(raw_b64) > int(MAX_ATTACHMENT_BYTES * 1.4):
        raise ValueError("Attachment exceeds the 25 MB limit.")
    try:
        payload = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 attachment payload.") from exc
    if not payload:
        raise ValueError("Attachment data is empty.")
    if len(payload) > MAX_ATTACHMENT_BYTES:
        raise ValueError("Attachment exceeds the 25 MB limit.")

    _ensure_uploads_ignored(root)
    uploads_dir = root / ".superqode" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    att_id = uuid.uuid4().hex[:10]
    target = uploads_dir / f"{att_id}-{safe_name}"
    target.write_bytes(payload)
    rel_path = str(target.relative_to(root))
    return {
        "id": att_id,
        "project": project_id,
        "name": safe_name,
        "path": rel_path,
        "size": len(payload),
        "mime": str(params.get("mime") or ""),
        "kind": kind,
    }


def upload_remote(access, device, request: dict) -> dict:
    """Remote iPhone/iPad wrapper enforcing project sharing before saving."""
    project_id = str(request.get("project") or "").strip()
    if not any(p["project"] == project_id for p in access.profiles(device)):
        raise PermissionError("This project is not shared with this device")
    result = upload(access.service, request)
    access._audit(device["id"], "attachments.upload", project_id, result["name"])
    return result
