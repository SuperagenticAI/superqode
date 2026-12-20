"""Verification tests for Milestone 2: themes, inline image artifacts, and Agent Space home."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import struct
import zlib

import pytest

from superqode.desktop_service import remote_rpc
from superqode.desktop_service.artifacts import capture_job_artifacts, inspect_image_bytes
from superqode.desktop_service.service import DesktopService


def _make_png(width: int = 4, height: int = 3) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_themes_list_resolve_and_fallback(tmp_path):
    service = DesktopService(tmp_path / "state")
    try:
        listed = service.dispatch("themes.list", {"include_catalog": True})
        assert listed["default"] == "superqode"
        curated_ids = [t["id"] for t in listed["curated"]]
        for expected in ("superqode", "paper-light", "nordic-snow", "ayu-mirage", "saffron-cavern"):
            assert expected in curated_ids
        assert len(listed["catalog"]) > 10

        resolved = service.dispatch("themes.resolve", {"id": "ayu-mirage"})
        assert resolved["id"] == "ayu-mirage"
        assert resolved["appearance"] == "dark"
        assert resolved["tokens"]["bg"].startswith("#")
        assert resolved["tokens"]["accent"].startswith("#")

        fallback = service.dispatch("themes.resolve", {"id": "nonexistent-theme-xyz"})
        assert fallback["id"] == "superqode"
    finally:
        service.close()


def test_inline_image_artifact_validation_capture_and_companion_isolation(tmp_path):
    png_bytes = _make_png(12, 8)
    assert inspect_image_bytes(png_bytes) == ("image/png", 12, 8)
    assert inspect_image_bytes(b"not-a-real-png") is None

    proj_dir_a = tmp_path / "proj_a"
    proj_dir_b = tmp_path / "proj_b"
    proj_dir_a.mkdir()
    proj_dir_b.mkdir()
    valid_img = proj_dir_a / "retry_preview.png"
    valid_img.write_bytes(png_bytes)
    spoof_img = proj_dir_a / "spoof.png"
    spoof_img.write_text("<html>not an image</html>", encoding="utf-8")

    service = DesktopService(tmp_path / "state")
    try:
        proj_a = service.dispatch("projects.open", {"path": str(proj_dir_a)})["id"]
        proj_b = service.dispatch("projects.open", {"path": str(proj_dir_b)})["id"]
        job_id = "job_img_1"
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            (
                job_id,
                proj_a,
                "task",
                "Create retry screen preview",
                "completed",
                json.dumps({"cwd": str(proj_dir_a), "prompt": "Create retry preview"}),
                json.dumps({"ok": True}),
                1.0,
                2.0,
            ),
        )
        service.append(
            job_id,
            {
                "type": "harness_event",
                "data": {
                    "event": "artifact",
                    "payload": {"title": "Retry screen", "path": str(valid_img)},
                },
            },
        )
        service.append(
            job_id,
            {
                "type": "harness_event",
                "data": {
                    "event": "tool_call",
                    "payload": {"tool_name": "write_file", "args": {"path": "spoof.png"}},
                },
            },
        )

        captured = capture_job_artifacts(service, job_id)
        assert len(captured) == 1
        art = captured[0]
        assert art["width"] == 12 and art["height"] == 8
        assert art["mime"] == "image/png"
        assert art["filename"] == "retry_preview.png"

        # Desktop RPC read returns validated base64 image.
        loaded = service.dispatch("artifacts.read", {"id": art["id"]})
        assert base64.b64decode(loaded["data_base64"]) == png_bytes

        # Companion device isolation: Phone B (only proj_b) cannot read proj_a's artifact.
        access = service.companion
        access.config["enabled"] = True
        prof_a = access.handle(
            "remote.profiles.save",
            {
                "project": proj_a,
                "name": "Proj A",
                "harness": "core",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "local_only": False,
            },
        )
        prof_b = access.handle(
            "remote.profiles.save",
            {
                "project": proj_b,
                "name": "Proj B",
                "harness": "core",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "local_only": False,
            },
        )

        def register_device(dev_id: str, profile_id: str):
            service._write(
                "INSERT INTO companion_devices(id,name,token_hash,profiles,permissions,created,expires,revoked,principal) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    dev_id,
                    dev_id,
                    "hash_" + dev_id,
                    json.dumps([profile_id]),
                    json.dumps(["read", "tasks"]),
                    1.0,
                    9_999_999_999.0,
                    None,
                    "user@example.com",
                ),
            )
            return service._all("SELECT * FROM companion_devices WHERE id=?", (dev_id,))[0]

        phone_a = register_device("phone_art_a", prof_a["id"])
        phone_b = register_device("phone_art_b", prof_b["id"])

        assert remote_rpc.dispatch(access, phone_b, "artifacts.list", {"job": job_id}, None) == []
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(access, phone_b, "artifacts.read", {"id": art["id"]}, None)

        listed_a = remote_rpc.dispatch(access, phone_a, "artifacts.list", {"job": job_id}, None)
        assert len(listed_a) == 1 and listed_a[0]["id"] == art["id"]
        read_a = remote_rpc.dispatch(access, phone_a, "artifacts.read", {"id": art["id"]}, None)
        assert base64.b64decode(read_a["data_base64"]) == png_bytes
    finally:
        service.close()


def test_agent_space_home_lazily_lists_and_blocks_escaping_symlinks(tmp_path):
    space = tmp_path / "my-agent-space"
    space.mkdir()
    (space / "repo_one").mkdir()
    (space / "repo_one" / ".git").mkdir()
    (space / "scratch_notes").mkdir()
    (space / "node_modules").mkdir()
    (space / ".hidden_dir").mkdir()
    outside = tmp_path / "outside_secret"
    outside.mkdir()
    (space / "escape_link").symlink_to(outside)

    service = DesktopService(tmp_path / "state")
    try:
        assert service.dispatch("agent_space.home.get", {}) == {"path": "", "available": False}
        saved = service.dispatch("agent_space.home.set", {"path": str(space)})
        assert saved["available"] is True

        listed = service.dispatch("agent_space.home.list", {})
        names = {e["name"]: e["is_git"] for e in listed["entries"]}
        assert names == {"repo_one": True, "scratch_notes": False}

        # Clearing stops inherited listing and leaves files intact.
        cleared = service.dispatch("agent_space.home.set", {"path": ""})
        assert cleared == {"path": "", "available": False}
        assert (space / "repo_one").is_dir()
    finally:
        service.close()
