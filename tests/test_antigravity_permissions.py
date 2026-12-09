"""Tests for the shared native Antigravity permissions & policy editor (TUI + desktop RPC)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from superqode.app_main import SuperQodeApp
from superqode.runtime.antigravity_permissions import (
    format_permissions_summary,
    read_antigravity_permissions,
    update_antigravity_permissions,
)
from test_desktop_connect_workflow import desktop  # noqa: F401


def test_read_and_update_preserves_unrelated_keys_and_validates(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    settings.write_text(
        json.dumps({"colorScheme": "dark", "model": "Gemini 4 Neon (High)", "custom": 1}),
        encoding="utf-8",
    )
    monkeypatch.setenv("SUPERQODE_ANTIGRAVITY_SETTINGS_PATH", str(settings))
    ws = tmp_path / "repo"
    ws.mkdir()

    initial = read_antigravity_permissions(workspace=ws, scope="global")
    assert initial["exists"] is True
    assert initial["agentMode"] == "auto"
    assert initial["workspaceTrusted"] is False

    updated = update_antigravity_permissions(
        {
            "agentMode": "default",
            "toolPermission": "strict",
            "enableTerminalSandbox": True,
            "allowNonWorkspaceAccess": True,
            "artifactReviewPolicy": "request-review",
            "queuedMessages": "send-immediately",
            "trustWorkspace": True,
            "addRule": {"bucket": "allow", "pattern": "command(pytest)"},
        },
        workspace=ws,
        scope="global",
    )
    assert updated["agentMode"] == "default"
    assert updated["toolPermission"] == "strict"
    assert updated["enableTerminalSandbox"] is True
    assert updated["allowNonWorkspaceAccess"] is True
    assert updated["artifactReviewPolicy"] == "request-review"
    assert updated["queuedMessages"] == "send-immediately"
    assert updated["workspaceTrusted"] is True
    assert updated["permissions"]["allow"] == ["command(pytest)"]

    # Unrelated keys must remain untouched.
    raw = json.loads(settings.read_text(encoding="utf-8"))
    assert raw["colorScheme"] == "dark"
    assert raw["model"] == "Gemini 4 Neon (High)"
    assert raw["custom"] == 1

    # Remove rule + untrust workspace.
    after_remove = update_antigravity_permissions(
        {
            "removeRule": {"bucket": "allow", "pattern": "command(pytest)"},
            "trustWorkspace": False,
        },
        workspace=ws,
        scope="global",
    )
    assert after_remove["permissions"]["allow"] == []
    assert after_remove["workspaceTrusted"] is False

    # Fail closed on invalid enum / rule.
    with pytest.raises(ValueError, match="agentMode"):
        update_antigravity_permissions({"agentMode": "bogus"}, workspace=ws)
    with pytest.raises(ValueError, match="toolPermission"):
        update_antigravity_permissions({"toolPermission": "yolo"}, workspace=ws)
    with pytest.raises(ValueError, match="permission rule"):
        update_antigravity_permissions({"addRule": {"bucket": "deny", "pattern": ""}}, workspace=ws)

    summary = format_permissions_summary(after_remove)
    assert "toolPermission" in summary
    assert "strict" in summary


def test_project_scope_writes_under_agents_settings(tmp_path):
    ws = tmp_path / "myproj"
    ws.mkdir()
    snap = update_antigravity_permissions(
        {"agentMode": "plan", "addRule": {"bucket": "deny", "pattern": "command(rm -rf *)"}},
        workspace=ws,
        scope="project",
    )
    target = ws / ".agents" / "settings.json"
    assert target.is_file()
    assert snap["path"] == str(target)
    assert snap["agentMode"] == "plan"
    assert snap["permissions"]["deny"] == ["command(rm -rf *)"]


def test_tui_agy_permissions_command_edits_and_marks_runtime_dirty(tmp_path, monkeypatch):
    settings = tmp_path / "settings.json"
    monkeypatch.setenv("SUPERQODE_ANTIGRAVITY_SETTINGS_PATH", str(settings))
    monkeypatch.chdir(tmp_path)

    class Log:
        def __init__(self):
            self.messages = []
            self.output = ""

        def add_success(self, msg):
            self.messages.append(("success", str(msg)))

        def add_error(self, msg):
            self.messages.append(("error", str(msg)))

        def add_info(self, msg):
            self.messages.append(("info", str(msg)))

        def write(self, val):
            self.output += str(val)

    runtime = SimpleNamespace(name="antigravity-cli", _persistent_dirty=False)
    stub = SimpleNamespace(_active_antigravity_runtime=lambda: runtime)
    log = Log()

    SuperQodeApp._agy_permissions_cmd(stub, "mode accept-edits", log)
    SuperQodeApp._agy_permissions_cmd(stub, "allow command(uv run pytest)", log)
    SuperQodeApp._agy_permissions_cmd(stub, "show", log)

    assert runtime._persistent_dirty is True
    assert any(kind == "success" for kind, _ in log.messages)
    assert "accept-edits" in log.output
    assert "command(uv run pytest)" in log.output


def test_desktop_service_antigravity_permissions_rpc(desktop, tmp_path, monkeypatch):
    service, project, _ = desktop
    settings = tmp_path / "desktop-agy-settings.json"
    monkeypatch.setenv("SUPERQODE_ANTIGRAVITY_SETTINGS_PATH", str(settings))

    loaded = service.dispatch(
        "antigravity.permissions.get",
        {"project": project["id"], "scope": "global"},
    )
    assert loaded["scope"] == "global"
    assert loaded["path"] == str(settings)

    saved = service.dispatch(
        "antigravity.permissions.update",
        {
            "project": project["id"],
            "scope": "global",
            "changes": {
                "toolPermission": "proceed-in-sandbox",
                "enableTerminalSandbox": True,
                "addRule": {"bucket": "ask", "pattern": "command(git push*)"},
            },
        },
    )
    assert saved["toolPermission"] == "proceed-in-sandbox"
    assert saved["enableTerminalSandbox"] is True
    assert saved["permissions"]["ask"] == ["command(git push*)"]
