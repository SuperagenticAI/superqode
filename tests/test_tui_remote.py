"""Tests for private Bring-Your-Own-Tailscale :remote TUI support and polished homepage."""

from __future__ import annotations

from pathlib import Path
import pytest

from superqode.app.mixins.remote import RemoteTuiMixin
from superqode.app.remote_tui import TuiRemoteController
from superqode.app.welcome import WelcomeState, render_welcome


class _FakeCompanion:
    def __init__(self, tailscale_ready: bool = True) -> None:
        self.tailscale_ready = tailscale_ready
        self.running = False
        self.pairings: list[dict] = []
        self.devices: list[dict] = []
        self.profiles: list[dict] = []

    def handle(self, method: str, params: dict):
        if method == "remote.network.check":
            return {
                "ready": self.tailscale_ready,
                "dns_name": "mac.tailnet.ts.net" if self.tailscale_ready else "",
            }
        if method == "remote.status":
            return {
                "running": self.running,
                "address": "https://mac.tailnet.ts.net" if self.running else "",
                "devices": self.devices,
                "pairings": self.pairings,
                "profiles": self.profiles,
            }
        if method == "remote.start":
            self.running = True
            return {"ok": True}
        if method == "remote.stop":
            self.running = False
            return {"ok": True}
        if method == "remote.profiles.save":
            self.profiles.append({"id": "project:" + params["project"], "name": params["name"]})
            return {"ok": True}
        if method == "remote.pairing.create":
            req = {
                "id": "pair-1",
                "name": "iPhone 17",
                "state": "pending",
                "code": "ABC-123",
                "address": "https://mac.tailnet.ts.net",
                "qr": "superqode://pair?code=ABC-123",
                "expires_in": 300,
                "token": "sqrc_SUPER_SECRET_BEARER_TOKEN_NEVER_LEAK",
            }
            self.pairings.append(req)
            return req
        if method == "remote.pairing.approve":
            for p in self.pairings:
                if p["id"] == params["id"]:
                    p["state"] = "approved"
            self.devices.append(
                {
                    "id": "dev-12345678",
                    "name": "iPhone 17",
                    "token": "sqrc_SUPER_SECRET_BEARER_TOKEN_NEVER_LEAK",
                    "revoked": None,
                }
            )
            return {"ok": True}
        if method == "remote.pairing.deny":
            for p in self.pairings:
                if p["id"] == params["id"]:
                    p["state"] = "denied"
            return {"ok": True}
        if method == "remote.devices.revoke":
            for d in self.devices:
                if d["id"] == params["id"]:
                    d["revoked"] = 1.0
            return {"ok": True}
        raise ValueError(f"Unexpected method: {method}")


class _FakeService:
    def __init__(self, tailscale_ready: bool = True) -> None:
        self.companion = _FakeCompanion(tailscale_ready=tailscale_ready)

    def dispatch(self, method: str, params: dict):
        if method == "projects.open":
            return {"id": "proj-1", "path": params["path"]}
        return {}


class _FakeLog:
    def __init__(self) -> None:
        self.infos: list[str] = []
        self.errors: list[str] = []

    def add_info(self, msg: str) -> None:
        self.infos.append(msg)

    def add_error(self, msg: str) -> None:
        self.errors.append(msg)


class _DummyRemoteApp(RemoteTuiMixin):
    def __init__(self, tailscale_ready: bool = True) -> None:
        self._remote_controller = TuiRemoteController(
            service=_FakeService(tailscale_ready=tailscale_ready)
        )


def test_remote_requires_tailscale_and_never_uses_cloud_relay(tmp_path):
    app = _DummyRemoteApp(tailscale_ready=False)
    log = _FakeLog()

    app._dispatch_remote(":remote", "start", log)
    assert log.errors
    assert "Tailscale" in log.errors[0]
    assert "zero cloud relays" in log.errors[0]


def test_remote_lifecycle_and_zero_secret_exposure():
    app = _DummyRemoteApp(tailscale_ready=True)
    log = _FakeLog()

    app._dispatch_remote(":remote", "start", log)
    assert not log.errors
    assert any("Bring Your Own Tailscale" in m for m in log.infos)
    assert any("ABC-123" in m for m in log.infos)

    app._dispatch_remote(":remote", "status", log)
    assert any("Pending approval" in m for m in log.infos)

    app._dispatch_remote(":remote", "approve", log)
    assert any("Approved device pairing" in m for m in log.infos)

    app._dispatch_remote(":remote", "status", log)
    assert any("1 paired" in m for m in log.infos)

    app._dispatch_remote(":remote", "revoke dev-12345678", log)
    assert any("Revoked device" in m for m in log.infos)

    app._dispatch_remote(":remote", "stop", log)
    assert any("Stopped private remote access" in m for m in log.infos)

    # Guarantee bearer tokens are NEVER leaked in any TUI output
    all_text = "\n".join(log.infos + log.errors)
    assert "sqrc_SUPER_SECRET_BEARER_TOKEN_NEVER_LEAK" not in all_text


def test_welcome_homepage_shows_mux_and_bring_your_own_tailscale():
    from io import StringIO
    from rich.console import Console

    buf = StringIO()
    console = Console(file=buf, width=100, force_terminal=False)
    console.print(render_welcome([], width=100, state=WelcomeState(repository="/work/demo")))
    rendered = buf.getvalue()

    assert "THE HARNESS LAYER FOR CODING AGENTS" in rendered
    assert ":mux" in rendered
    assert ":remote" in rendered
    assert "Tailscale" in rendered
    assert "zero cloud relay" in rendered
