"""Tests for sandboxed Mac workspace roots, folder browsing, and project creation from iOS."""

from pathlib import Path

import pytest

from test_desktop_companion import companion, desktop, pair  # noqa: F401


def test_mobile_folder_browse_create_open_and_security_boundaries(companion, tmp_path, monkeypatch):
    service, project, root, profile, access = companion
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    # Create an existing folder and a sensitive dotdir inside fake_home/SuperQode
    sq_root = fake_home / "SuperQode"
    sq_root.mkdir()
    existing = sq_root / "alpha-app"
    existing.mkdir()
    (sq_root / ".secret").mkdir()
    (fake_home / ".ssh").mkdir()

    _, device = pair(access, profile)

    # 1. Browse root list
    root_listing = access.rpc(device, "workspaces.browse", {})
    assert any(r["path"] == str(sq_root.resolve()) for r in root_listing["roots"])

    # 2. Browse ~/SuperQode hides dotdirs and lists alpha-app
    listing = access.rpc(device, "workspaces.browse", {"path": str(sq_root)})
    names = [e["name"] for e in listing["entries"]]
    assert "alpha-app" in names
    assert ".secret" not in names

    # 3. Path traversal & sensitive directory blocked
    with pytest.raises(PermissionError):
        access.rpc(device, "workspaces.browse", {"path": str(fake_home / ".ssh")})
    with pytest.raises(PermissionError):
        access.rpc(device, "workspaces.browse", {"path": "/etc"})
    with pytest.raises(ValueError):
        access.rpc(device, "workspaces.create", {"name": "../escape"}, "bad-name")

    # 4. Create a brand-new project in ~/SuperQode from iOS
    created = access.rpc(
        device,
        "workspaces.create",
        {"name": "mobile-notes", "git_init": True},
        "create-mobile-notes",
    )
    new_dir = sq_root / "mobile-notes"
    assert new_dir.is_dir()
    assert (new_dir / ".git").is_dir()
    assert created["name"] == "mobile-notes"
    fresh = service._all("SELECT * FROM companion_devices WHERE id=?", (device["id"],))[0]
    assert any(p["project"] == created["project"] for p in access.profiles(fresh))

    # 5. Open an existing folder inside approved root
    opened = access.rpc(fresh, "workspaces.open", {"path": str(existing)}, "open-alpha")
    assert opened["name"] == "alpha-app"
    fresh = service._all("SELECT * FROM companion_devices WHERE id=?", (device["id"],))[0]
    assert any(p["project"] == opened["project"] for p in access.profiles(fresh))

    # 6. Mac-only allow_home toggle still blocks ~/.ssh
    status = access.handle("remote.roots.set", {"allow_home": True})
    assert status["allow_home"] is True
    with pytest.raises(PermissionError):
        access.rpc(device, "workspaces.browse", {"path": str(fake_home / ".ssh")})


def test_mobile_model_choices_include_doubleword_and_unconfigured_discovery(companion, monkeypatch):
    service, project, _, profile, access = companion
    monkeypatch.setattr("superqode.local.inventory.list_ollama_models", lambda: [])
    # Mark doubleword as configured via service credentials (never real keys)
    service.credentials["doubleword"] = "test-placeholder"
    _, device = pair(access, profile)

    models = access.rpc(device, "project.models", {"project": project["id"]})
    dw_models = [m for m in models if m["provider"] == "doubleword"]
    assert dw_models, "Expected Doubleword models when configured on Mac"
    assert all(m["configured"] is True for m in dw_models)
    assert any("Ergo" in m["model"] or "ergo" in m["model"].lower() for m in dw_models)

    unconfigured = [m for m in models if m.get("configured") is False]
    assert unconfigured, "Expected unconfigured Mac providers to appear for discovery"

    # Switching to Doubleword (configured) succeeds
    ergo = next(m for m in dw_models if "ergo" in m["model"].lower())
    switched = access.rpc(
        device,
        "project.connection",
        {
            "project": project["id"],
            "harness": "core",
            "provider": ergo["provider"],
            "model": ergo["model"],
        },
        "switch-to-doubleword-ergo",
    )
    assert switched["provider"] == "doubleword"
    assert switched["model"] == ergo["model"]

    # Attempting to switch to an unconfigured provider never activates it
    target = unconfigured[0]
    fallback = access.rpc(
        device,
        "project.connection",
        {
            "project": project["id"],
            "harness": "core",
            "provider": target["provider"],
            "model": target["model"],
        },
        "reject-unconfigured-provider",
    )
    assert fallback["provider"] == "doubleword"
    assert fallback["provider"] != target["provider"]


def test_managed_runtime_status_rpc(companion, tmp_path, monkeypatch):
    import sys
    from superqode.desktop_service import runtime_installer

    service, _, _, _, _ = companion
    fake_home = tmp_path / "rt_home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    result = service.dispatch("runtimes.status", {})
    ids = {r["id"] for r in result["runtimes"]}
    assert {"google-adk", "pydantic-ai", "openai-agents", "claude-agent-sdk"} <= ids

    # Simulate an isolated venv install for pydantic-ai and verify activation + remove
    py_ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    sp = fake_home / ".superqode" / "runtimes" / "pydantic-ai" / "lib" / py_ver / "site-packages"
    sp.mkdir(parents=True)
    (sp / "pydantic_ai").mkdir()
    (sp / "pydantic_ai" / "__init__.py").write_text("# fake test module\n")
    bin_py = fake_home / ".superqode" / "runtimes" / "pydantic-ai" / "bin" / "python"
    bin_py.parent.mkdir(parents=True)
    bin_py.write_text("#!/bin/sh\n")

    try:
        refreshed = service.dispatch("runtimes.status", {})
        pai = next(r for r in refreshed["runtimes"] if r["id"] == "pydantic-ai")
        assert pai["installed"] is True
        assert pai["python"] == str(bin_py)
        assert str(sp) in sys.path

        # Removing must delete the isolated dir and strip site-packages from sys.path
        after_remove = service.dispatch("runtimes.remove", {"id": "pydantic-ai"})
        assert not (fake_home / ".superqode" / "runtimes" / "pydantic-ai").exists()
        assert str(sp) not in sys.path
        assert any(r["id"] == "pydantic-ai" for r in after_remove["runtimes"])
    finally:
        if str(sp) in sys.path:
            sys.path.remove(str(sp))


def test_desktop_worktree_isolation_and_explicit_env_copy(companion, tmp_path):
    import subprocess

    service, _, _, _, _ = companion
    repo = tmp_path / "wt-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@superqode.dev"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "SuperQode Test"], cwd=str(repo), check=True)
    (repo / "README.md").write_text("# Demo\n")
    (repo / ".gitignore").write_text(".env\n.superqode/\n")
    subprocess.run(["git", "add", "README.md", ".gitignore"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)
    (repo / ".env").write_text("SAMPLE_FLAG=1\n")

    pid = service.open_project(str(repo))["id"]
    created = service.dispatch("worktree.create", {"project": pid, "name": "parallel-codex"})
    wt_path = Path(created["path"])
    assert wt_path.is_dir()
    assert created["branch"].startswith("sq/wt-parallel-codex")
    assert not created["copied_configs"]
    assert not (wt_path / ".env").exists()
    (repo / ".npmrc").write_text("synthetic")
    (repo / ".env.local").symlink_to(repo / ".env")
    selected = service.dispatch(
        "worktree.create",
        {"project": pid, "name": "selected", "copy_files": [".env", ".env.local"]},
    )
    copied = Path(selected["path"])
    assert selected["copied_configs"] == [".env"]
    assert (copied / ".env").read_text() == "SAMPLE_FLAG=1\n"
    assert (copied / ".env").stat().st_mode & 0o777 == 0o600
    assert not (copied / ".env.local").exists() and not (copied / ".npmrc").exists()
    with pytest.raises(ValueError):
        service.dispatch("worktree.create", {"project": pid, "copy_files": ["../.env"]})

    listed = service.dispatch("worktree.list", {"project": pid})
    assert any(w["path"] == str(wt_path) for w in listed["worktrees"])

    # Security: cannot remove paths outside .superqode/worktrees/
    with pytest.raises(PermissionError):
        service.dispatch("worktree.remove", {"project": pid, "path": str(repo)})

    service.dispatch("worktree.remove", {"project": pid, "path": str(wt_path), "force": True})
    assert not wt_path.exists()


def test_multimodal_attachments_upload_and_guards(companion):
    import base64
    from superqode.desktop_service import remote_attachments

    service, project, root, profile, access = companion
    pid = project["id"]
    _, device = pair(access, profile)

    # Capability flag advertised to companion apps
    status = access.rpc(device, "companion.catalog", {})
    assert status["features"]["multimodal_attachments"] is True

    # Remote upload for PDF, audio, and video
    for idx, (fname, expected_kind, payload) in enumerate(
        [
            ("design-spec.pdf", "pdf", b"%PDF-1.4 sample"),
            ("voice-memo.mp3", "audio", b"ID3\x03\x00sample"),
            ("bug-repro.mp4", "video", b"\x00\x00\x00\x18ftypmp42"),
        ]
    ):
        res = access.rpc(
            device,
            "attachments.upload",
            {
                "project": pid,
                "filename": fname,
                "data_base64": base64.b64encode(payload).decode("ascii"),
                "mime": "application/octet-stream",
            },
            f"upload-{idx}",
        )
        assert res["kind"] == expected_kind
        assert res["path"].startswith(".superqode/uploads/")
        saved = root / res["path"]
        assert saved.is_file()
        assert saved.read_bytes() == payload

    # .superqode/.gitignore must ignore uploads/
    gi = root / ".superqode" / ".gitignore"
    assert gi.is_file()
    assert "uploads/" in gi.read_text(encoding="utf-8").splitlines()

    # Path traversal filename is sanitized inside .superqode/uploads/
    trav = service.dispatch(
        "attachments.upload",
        {
            "project": pid,
            "filename": "../../escape.pdf",
            "data_base64": base64.b64encode(b"%PDF-1.4").decode("ascii"),
        },
    )
    assert trav["name"] == "escape.pdf"
    assert (root / trav["path"]).parent == root / ".superqode" / "uploads"

    # Disallowed executable extensions rejected
    for bad in ("payload.exe", "script.sh", "noext"):
        with pytest.raises(ValueError, match="Unsupported attachment type"):
            service.dispatch(
                "attachments.upload",
                {
                    "project": pid,
                    "filename": bad,
                    "data_base64": base64.b64encode(b"abc").decode("ascii"),
                },
            )

    # Oversized payload rejected (> 25 MB)
    oversized = base64.b64encode(b"a" * (remote_attachments.MAX_ATTACHMENT_BYTES + 1)).decode(
        "ascii"
    )
    with pytest.raises(ValueError, match="25 MB"):
        service.dispatch(
            "attachments.upload",
            {
                "project": pid,
                "filename": "huge.pdf",
                "data_base64": oversized,
            },
        )
