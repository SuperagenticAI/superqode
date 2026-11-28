"""Tests for Codex & Grok daily-driver hub, permissions editors, runtime flags, and RPCs."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from superqode.agent.loop import AgentConfig
from superqode.desktop_service.connection_controls import (
    apply_runtime_controls,
    command_catalog,
    runtime_settings,
)
from superqode.runtime import vendor_hub as vhub
from superqode.runtime import vendor_permissions as vperm
from superqode.runtime.vendor_cli import VENDOR_CLI_SPECS, VendorCLIRuntime
from test_desktop_service import desktop  # noqa: F401


def test_summarize_codex_quota_payload():
    payload = {
        "rateLimits": {
            "limitId": "codex",
            "planType": "plus",
            "primary": {"usedPercent": 12, "windowDurationMins": 300, "resetsAt": 4_102_444_800},
            "secondary": {
                "usedPercent": 89,
                "windowDurationMins": 10080,
                "resetsAt": 4_102_444_800,
            },
            "credits": {"hasCredits": False, "unlimited": False, "balance": "0"},
        }
    }
    summary = vhub.summarize_codex_quota_payload(payload)
    assert summary["vendor"] == "codex"
    assert "5h 88%" in summary["compact"]
    assert "wk 11%" in summary["compact"]
    assert "ChatGPT Plus" in summary["response"]
    assert len(summary["buckets"]) == 2


def test_summarize_grok_inspect_payload_and_sessions_parser():
    inspect_data = {
        "grokVersion": "1.0.92",
        "channel": "stable",
        "projectRoot": "/tmp/repo",
        "projectTrusted": True,
        "skills": [{"name": "code-review"}, {"name": "build-with-ai"}],
        "hooks": [],
        "permissions": {"loaded": 42},
    }
    summary = vhub.summarize_grok_inspect_payload(
        inspect_data,
        models_data={"default": "grok-4.6", "models": ["grok-4.7", "grok-4.6"]},
    )
    assert summary["compact"] == "Grok · grok-4.6 · v1.0.92"
    assert "2 skills" in summary["response"]
    assert "42 permission rules" in summary["response"]

    raw_sessions = (
        "\n(no label)\n"
        "SESSION ID                            CREATED     UPDATED     SOURCE      SUMMARY\n"
        "01a21f17-faaa-7d50-acb6-528bbe49934b  2026-11-27  2026-11-28  local       ACPv2 plan\n"
    )
    parsed = vhub.parse_grok_sessions_list(raw_sessions)
    assert len(parsed) == 1
    assert parsed[0]["id"] == "01a21f17-faaa-7d50-acb6-528bbe49934b"
    assert parsed[0]["summary"] == "ACPv2 plan"


def test_discover_codex_and_grok_skills(tmp_path, monkeypatch):
    codex_home = tmp_path / "codex_home"
    (codex_home / "skills" / "my-codex-skill").mkdir(parents=True)
    (codex_home / "skills" / "my-codex-skill" / "SKILL.md").write_text(
        "---\ndescription: Custom Codex skill\n---\nBody\n", encoding="utf-8"
    )
    grok_home = tmp_path / "grok_home"
    (grok_home / "bundled" / "skills" / "code-review").mkdir(parents=True)
    (grok_home / "bundled" / "skills" / "code-review" / "SKILL.md").write_text(
        "# Strict code review\n", encoding="utf-8"
    )
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("GROK_HOME", str(grok_home))

    codex_cmds = {item["name"]: item for item in vhub.discover_codex_slash_commands(tmp_path)}
    assert "plan" in codex_cmds and "my-codex-skill" in codex_cmds
    assert codex_cmds["my-codex-skill"]["description"] == "Custom Codex skill"

    grok_cmds = {item["name"]: item for item in vhub.discover_grok_slash_commands(tmp_path)}
    assert "usage" in grok_cmds and "code-review" in grok_cmds
    assert grok_cmds["code-review"]["description"] == "Strict code review"


def test_codex_toml_permissions_preserves_existing_tables(tmp_path, monkeypatch):
    codex_home = tmp_path / "codex_home"
    codex_home.mkdir()
    cfg = codex_home / "config.toml"
    cfg.write_text(
        'model = "gpt-6.1-sol"\n\n[mcp_servers.node_repl]\ncommand = "node"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    updated = vperm.update_codex_permissions(
        {
            "approval_policy": "untrusted",
            "sandbox_mode": "read-only",
            "model_reasoning_effort": "high",
            "web_search": "live",
        },
        scope="global",
    )
    assert updated["settings"]["approval_policy"] == "untrusted"
    assert updated["settings"]["sandbox_mode"] == "read-only"
    assert updated["settings"]["model_reasoning_effort"] == "high"
    assert updated["settings"]["web_search"] == "live"

    parsed = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert parsed["model"] == "gpt-6.1-sol"
    assert parsed["mcp_servers"]["node_repl"]["command"] == "node"
    assert parsed["approval_policy"] == "untrusted"


def test_grok_json_permissions_roundtrip_and_validation(tmp_path, monkeypatch):
    grok_home = tmp_path / "grok_home"
    monkeypatch.setenv("GROK_HOME", str(grok_home))

    updated = vperm.update_grok_permissions(
        {
            "permission_mode": "acceptEdits",
            "sandbox": "strict",
            "reasoning_effort": "xhigh",
            "disable_web_search": True,
            "no_memory": True,
            "allow": ["Bash(git status)", "Read"],
            "deny": ["Bash(rm -rf*)"],
        },
        scope="global",
    )
    s = updated["settings"]
    assert s["permission_mode"] == "acceptEdits"
    assert s["sandbox"] == "strict"
    assert s["reasoning_effort"] == "xhigh"
    assert s["disable_web_search"] is True
    assert s["no_memory"] is True
    assert s["allow"] == ["Bash(git status)", "Read"]
    assert s["deny"] == ["Bash(rm -rf*)"]

    with pytest.raises(ValueError, match="Invalid Grok permission_mode"):
        vperm.update_grok_permissions({"permission_mode": "bypassPermissions"}, scope="global")


def test_grok_runtime_controls_and_images_build_command(tmp_path, monkeypatch):
    monkeypatch.setattr("superqode.runtime.vendor_cli.shutil.which", lambda _: "/usr/bin/grok")
    ws = tmp_path / "repo"
    ws.mkdir()
    img_dir = tmp_path / "shots"
    img_dir.mkdir()
    img = img_dir / "ui.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")

    rt = VendorCLIRuntime(
        spec=VENDOR_CLI_SPECS["grok"],
        config=AgentConfig(working_directory=ws, provider="grok", model="grok-4.7"),
    )
    assert any(opt["id"] == "permission_mode" for opt in runtime_settings("grok-cli"))
    apply_runtime_controls(
        rt,
        {"runtime": "grok-cli"},
        {
            "config": {
                "effort": "high",
                "permission_mode": "acceptEdits",
                "sandbox": "strict",
                "add_dirs": str(tmp_path / "extra"),
                "agent": "reviewer",
                "worktree": "on",
                "web_search": "off",
                "memory": "off",
                "max_turns": "12",
            }
        },
    )
    prompt = rt._prepare_prompt_with_images("Fix UI", [str(img)])
    argv = rt.build_command(prompt)
    assert "--reasoning-effort" in argv and "high" in argv
    assert "--permission-mode" in argv and "acceptEdits" in argv
    assert "--sandbox" in argv and "strict" in argv
    assert "--add-dir" in argv and str(img_dir.resolve()) in argv
    assert "--agent" in argv and "reviewer" in argv
    assert "--worktree" in argv
    assert "--disable-web-search" in argv
    assert "--no-memory" in argv
    assert "--max-turns" in argv and "12" in argv

    ids = {row["id"] for row in command_catalog({"runtime": "grok-cli"})}
    assert {"models", "inspect", "doctor", "sessions", "mcp", "plugins", "worktrees", "du"} <= ids


@pytest.mark.asyncio
async def test_vendor_actions_reject_dangerous_flags_and_dispatch(tmp_path, monkeypatch):
    monkeypatch.setattr(vhub, "_require_binary", lambda name, hint: f"/usr/bin/{name}")
    calls: list[list[str]] = []

    async def fake_cli_output(root, argv, *, vendor="", timeout=0, include_stderr=False):
        calls.append(list(argv))
        return "ok"

    monkeypatch.setattr(vhub, "cli_output", fake_cli_output)

    res_codex = await vhub.run_vendor_action(
        "codex", tmp_path, "features", "enable", ["web_search"]
    )
    assert res_codex["text"] == "ok"
    assert calls[-1] == ["/usr/bin/codex", "features", "enable", "web_search"]

    res_grok = await vhub.run_vendor_action("grok", tmp_path, "worktree", "list", [])
    assert res_grok["text"] == "ok"
    assert calls[-1] == ["/usr/bin/grok", "worktree", "list"]

    with pytest.raises(ValueError, match="does not invoke vendor CLIs"):
        await vhub.run_vendor_action(
            "codex", tmp_path, "mcp", "list", ["--dangerously-bypass-approvals-and-sandbox"]
        )
    with pytest.raises(ValueError, match="does not invoke vendor CLIs"):
        await vhub.run_vendor_action("grok", tmp_path, "mcp", "list", ["--always-approve"])


def test_desktop_service_vendor_permissions_rpcs(desktop, tmp_path, monkeypatch):
    service, project, _ = desktop
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex_home"))
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok_home"))

    codex_updated = service.dispatch(
        "vendor.permissions.update",
        {
            "vendor": "codex",
            "project": project["id"],
            "scope": "project",
            "changes": {"approval_policy": "on-request", "sandbox_mode": "read-only"},
        },
    )
    assert codex_updated["settings"]["sandbox_mode"] == "read-only"

    grok_updated = service.dispatch(
        "vendor.permissions.update",
        {
            "vendor": "grok",
            "project": project["id"],
            "scope": "project",
            "changes": {"permission_mode": "plan", "allow": ["Read"]},
        },
    )
    assert grok_updated["settings"]["permission_mode"] == "plan"
    assert grok_updated["settings"]["allow"] == ["Read"]
