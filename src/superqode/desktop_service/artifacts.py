"""Validated inline image artifact storage and scoped read access.

Captures ONLY explicitly attributed image outputs from coding runs (e.g.
Antigravity `artifact` events or image files explicitly written by a turn's
tool calls), never arbitrary URLs or unrelated repository fixtures.
Validates real magic bytes and dimensions for PNG, JPEG, and WebP using Python
stdlib only.
"""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import struct
import time
from typing import Any
import uuid

MAX_ARTIFACT_BYTES = 5 * 1024 * 1024
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


def ensure_tables(db) -> None:
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS job_artifacts (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            filename TEXT NOT NULL,
            mime TEXT NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            byte_size INTEGER NOT NULL,
            path TEXT NOT NULL,
            source_tool TEXT NOT NULL DEFAULT '',
            created REAL NOT NULL,
            sha256 TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_job_artifacts_job ON job_artifacts(job_id, created);
        CREATE INDEX IF NOT EXISTS idx_job_artifacts_project ON job_artifacts(project_id, created);
        """
    )
    cols = {row[1] for row in db.execute("PRAGMA table_info(job_artifacts)").fetchall()}
    if "sha256" not in cols:
        db.execute("ALTER TABLE job_artifacts ADD COLUMN sha256 TEXT NOT NULL DEFAULT ''")


def inspect_image_bytes(data: bytes) -> tuple[str, int, int] | None:
    """Validate PNG, JPEG, or WebP magic bytes and return ``(mime, width, height)``."""
    if not data or len(data) > MAX_ARTIFACT_BYTES:
        return None

    # PNG: 8-byte signature + IHDR chunk (width, height at bytes 16..24)
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        if 1 <= width <= 16384 and 1 <= height <= 16384:
            return ("image/png", int(width), int(height))
        return None

    # WebP: RIFF....WEBP + VP8 / VP8L / VP8X
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            if 1 <= width <= 16384 and 1 <= height <= 16384:
                return ("image/webp", width, height)
        elif chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
            w, h = struct.unpack("<HH", data[26:30])
            width, height = w & 0x3FFF, h & 0x3FFF
            if 1 <= width <= 16384 and 1 <= height <= 16384:
                return ("image/webp", width, height)
        elif chunk == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
            bits = struct.unpack("<I", data[21:25])[0]
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            if 1 <= width <= 16384 and 1 <= height <= 16384:
                return ("image/webp", width, height)
        return None

    # JPEG: SOI (FFD8) followed by SOF0/SOF1/SOF2/SOF3 markers
    if data[:2] == b"\xff\xd8":
        pos = 2
        length = len(data)
        while pos + 4 <= length:
            if data[pos] != 0xFF:
                break
            while pos < length and data[pos] == 0xFF:
                pos += 1
            if pos >= length:
                break
            marker = data[pos]
            pos += 1
            if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 2 > length:
                break
            seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
            if seg_len < 2 or pos + seg_len > length:
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3} and seg_len >= 7:
                height, width = struct.unpack(">HH", data[pos + 3 : pos + 7])
                if 1 <= width <= 16384 and 1 <= height <= 16384:
                    return ("image/jpeg", int(width), int(height))
                return None
            pos += seg_len
        return None

    return None


def _resolve_attributed_path(
    raw_path: str, cwd: Path, *, allow_external_artifact: bool = False
) -> Path | None:
    cleaned = str(raw_path or "").strip()
    if not cleaned or "\x00" in cleaned:
        return None
    candidate = Path(cleaned).expanduser()
    if not candidate.is_absolute():
        candidate = (cwd / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if candidate.suffix.lower() not in IMAGE_EXTENSIONS:
        return None
    if not candidate.is_file():
        return None
    if not allow_external_artifact:
        try:
            candidate.relative_to(cwd.resolve())
        except ValueError:
            return None
    return candidate


def _read_bounded_bytes(path: Path) -> bytes | None:
    try:
        with path.open("rb") as fh:
            data = fh.read(MAX_ARTIFACT_BYTES + 1)
    except OSError:
        return None
    if not data or len(data) > MAX_ARTIFACT_BYTES:
        return None
    return data


def register_image_artifact(
    service,
    *,
    job_id: str,
    project_id: str,
    path: Path,
    title: str = "",
    source_tool: str = "",
) -> dict[str, Any] | None:
    """Validate, snapshot immutable bytes, and register one image artifact idempotently."""
    raw = _read_bounded_bytes(path)
    if raw is None:
        return None
    info = inspect_image_bytes(raw)
    if info is None:
        return None
    mime, width, height = info
    size = len(raw)
    digest = hashlib.sha256(raw).hexdigest()
    filename = path.name[:180]
    with service.lock:
        existing = service._all(
            "SELECT * FROM job_artifacts WHERE job_id = ? AND sha256 = ? AND filename = ? LIMIT 1",
            (job_id, digest, filename),
        )
        if existing:
            return _public_row(existing[0])
        art_id = f"art_{uuid.uuid4().hex[:16]}"
        snap_dir = Path(service.root) / "artifacts"
        snap_dir.mkdir(parents=True, exist_ok=True)
        snap_ext = _MIME_EXTENSIONS.get(mime, ".bin")
        snap_path = (snap_dir / f"{art_id}{snap_ext}").resolve()
        snap_path.write_bytes(raw)
        now = time.time()
        label = (title or filename).strip()[:200]
        service._write(
            "INSERT INTO job_artifacts(id, job_id, project_id, kind, title, filename, mime, "
            "width, height, byte_size, path, source_tool, created, sha256) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                art_id,
                job_id,
                project_id,
                "image",
                label,
                filename,
                mime,
                width,
                height,
                size,
                str(snap_path),
                source_tool[:120],
                now,
                digest,
            ),
        )
        record = {
            "id": art_id,
            "job_id": job_id,
            "project_id": project_id,
            "kind": "image",
            "title": label,
            "filename": filename,
            "mime": mime,
            "width": width,
            "height": height,
            "byte_size": size,
            "sha256": digest,
            "source_tool": source_tool[:120],
            "created": now,
        }
        service.append(job_id, {"type": "artifact_image", "data": record})
        return record


def _public_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "job_id": str(row["job_id"]),
        "project_id": str(row["project_id"]),
        "kind": str(row["kind"]),
        "title": str(row["title"]),
        "filename": str(row["filename"]),
        "mime": str(row["mime"]),
        "width": int(row["width"]),
        "height": int(row["height"]),
        "byte_size": int(row["byte_size"]),
        "sha256": str(row.get("sha256") or ""),
        "source_tool": str(row["source_tool"] or ""),
        "created": float(row["created"]),
    }


def _extract_tool_args(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("args", "arguments", "rawInput", "raw_input", "parameters", "input"):
        val = payload.get(key)
        if isinstance(val, dict):
            return val
    return {}


def _tool_result_succeeded(payload: dict[str, Any]) -> bool:
    if payload.get("success") is False:
        return False
    if payload.get("error"):
        return False
    status = str(payload.get("status") or "").strip().lower()
    if status in {"failed", "error", "cancelled", "canceled", "interrupted"}:
        return False
    exit_code = payload.get("exit_code")
    if isinstance(exit_code, int) and not isinstance(exit_code, bool) and exit_code != 0:
        return False
    return (
        payload.get("success") is True
        or status in {"completed", "complete", "done", "ok", "succeeded"}
        or (isinstance(exit_code, int) and not isinstance(exit_code, bool) and exit_code == 0)
    )


def _tool_result_confirms_write(payload: dict[str, Any]) -> bool:
    if payload.get("created") is True or payload.get("written") is True:
        return True
    bytes_written = payload.get("bytes_written")
    if isinstance(bytes_written, int) and not isinstance(bytes_written, bool) and bytes_written > 0:
        return True
    if payload.get("artifact"):
        return True
    return False


_IMAGE_GENERATION_TOOLS = frozenset({"save_image", "image_gen", "generate_image"})
_GENERIC_WRITE_TOOLS = frozenset({"write_file", "create_file"})


def capture_job_artifacts(service, job_id: str) -> list[dict[str, Any]]:
    """Inspect a completed job's trusted artifact events and verified new image writes."""
    rows = service._all("SELECT id, project, request, created FROM jobs WHERE id = ?", (job_id,))
    if not rows:
        return []
    job = rows[0]
    project_id = str(job["project"])
    request = json.loads(job["request"] or "{}")
    cwd = Path(str(request.get("cwd") or "."))
    if not cwd.is_dir():
        return []

    events = service._all(
        "SELECT payload FROM events WHERE job = ? ORDER BY seq ASC",
        (job_id,),
    )
    registered: list[dict[str, Any]] = []
    pending_writes: dict[str, tuple[str, str]] = {}
    confirmed_writes: list[tuple[str, str, bool]] = []
    diff_paths: set[Path] = set()
    for row in events:
        try:
            ev = json.loads(row["payload"])
        except ValueError:
            continue
        if ev.get("type") != "harness_event":
            continue
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        inner = str(data.get("event") or "")
        payload = data.get("payload") if isinstance(data.get("payload"), dict) else data

        if inner == "diff":
            for ch in payload.get("changes") or ():
                if isinstance(ch, dict) and ch.get("path"):
                    cand = _resolve_attributed_path(
                        str(ch["path"]), cwd, allow_external_artifact=False
                    )
                    if cand is not None:
                        diff_paths.add(cand)
        elif inner == "artifact":
            candidate = _resolve_attributed_path(
                str(payload.get("path") or ""),
                cwd,
                allow_external_artifact=True,
            )
            if candidate is not None:
                rec = register_image_artifact(
                    service,
                    job_id=job_id,
                    project_id=project_id,
                    path=candidate,
                    title=str(payload.get("title") or candidate.name),
                    source_tool="artifact",
                )
                if rec:
                    registered.append(rec)
        elif inner in {"tool_call", "tool_start"}:
            tool_name = str(payload.get("tool_name") or payload.get("name") or "").lower()
            call_id = str(
                payload.get("tool_call_id")
                or payload.get("toolCallId")
                or payload.get("call_id")
                or payload.get("id")
                or ""
            ).strip()
            args = _extract_tool_args(payload)
            if call_id and tool_name in (_IMAGE_GENERATION_TOOLS | _GENERIC_WRITE_TOOLS):
                raw_path = str(
                    args.get("path") or args.get("file_path") or args.get("output_path") or ""
                ).strip()
                if raw_path:
                    pending_writes[call_id] = (tool_name, raw_path)
        elif inner in {"tool_result", "tool_end"}:
            call_id = str(
                payload.get("tool_call_id")
                or payload.get("toolCallId")
                or payload.get("call_id")
                or payload.get("id")
                or ""
            ).strip()
            if call_id and call_id in pending_writes:
                tool_name, raw_path = pending_writes.pop(call_id)
                if _tool_result_succeeded(payload):
                    confirmed_writes.append(
                        (tool_name, raw_path, _tool_result_confirms_write(payload))
                    )

    for tool_name, raw_path, explicit_write_proof in confirmed_writes:
        candidate = _resolve_attributed_path(raw_path, cwd, allow_external_artifact=False)
        if candidate is None:
            continue
        # For generic write tools, require explicit write/creation proof (or a correlated diff)
        # so a pre-existing fixture touched by a generic tool call is never published as new output.
        if tool_name in _GENERIC_WRITE_TOOLS and not (
            explicit_write_proof or candidate in diff_paths
        ):
            continue
        rec = register_image_artifact(
            service,
            job_id=job_id,
            project_id=project_id,
            path=candidate,
            title=candidate.name,
            source_tool=tool_name,
        )
        if rec:
            registered.append(rec)
    return registered


def list_job_artifacts(
    service,
    *,
    job_id: str,
    allowed_projects: set[str] | None = None,
) -> list[dict[str, Any]]:
    rows = service._all(
        "SELECT * FROM job_artifacts WHERE job_id = ? ORDER BY created ASC, id ASC",
        (str(job_id or "").strip(),),
    )
    out = []
    for row in rows:
        if allowed_projects is not None and str(row["project_id"]) not in allowed_projects:
            continue
        out.append(_public_row(row))
    return out


def read_artifact(
    service,
    *,
    artifact_id: str,
    allowed_projects: set[str] | None = None,
) -> dict[str, Any]:
    aid = str(artifact_id or "").strip()
    if not aid:
        raise ValueError("Artifact ID is required")
    rows = service._all("SELECT * FROM job_artifacts WHERE id = ?", (aid,))
    if not rows:
        raise ValueError("Artifact not found")
    row = rows[0]
    if allowed_projects is not None and str(row["project_id"]) not in allowed_projects:
        raise PermissionError("This artifact is not in a shared project")
    path = Path(str(row["path"]))
    if not path.is_file():
        raise ValueError("Original artifact file is no longer available on this Mac")
    data = _read_bounded_bytes(path)
    if data is None:
        raise ValueError("Artifact image is no longer valid or exceeds size limit")
    expected_sha = str(row.get("sha256") or "").strip()
    if not expected_sha:
        raise ValueError("Legacy image artifact has no verified digest and cannot be served safely")
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError("Artifact image digest mismatch")
    info = inspect_image_bytes(data)
    if info is None:
        raise ValueError("Artifact image is no longer valid or exceeds size limit")
    mime, width, height = info
    return {
        **_public_row(row),
        "mime": mime,
        "width": width,
        "height": height,
        "byte_size": len(data),
        "data_base64": base64.b64encode(data).decode("ascii"),
    }
