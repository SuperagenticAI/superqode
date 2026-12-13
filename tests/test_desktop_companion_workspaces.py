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
