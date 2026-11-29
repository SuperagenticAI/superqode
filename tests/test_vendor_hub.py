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


def test_grok_quota_summarizes_json_plan_limits_and_session_usage_fallback():
    plan_summary = vhub.summarize_grok_inspect_payload(
        {"grokVersion": "1.0.92", "channel": "stable"},
        models_data={"default": "grok-4.6", "models": ["grok-4.6", "grok-4.7"]},
        plan_usage={
            "plan": "SuperGrok",
            "rateLimits": {
                "primary": {
                    "usedPercent": 20,
                    "windowDurationMins": 300,
                    "resetsAt": 4_102_444_800,
                },
                "secondary": {
                    "usedPercent": 55,
                    "windowDurationMins": 10080,
                    "resetsAt": 4_102_444_800,
                },
            },
        },
    )
    assert "Grok 5h 80%" in plan_summary["compact"]
    assert "wk 45%" in plan_summary["compact"]
    assert "Plan: SuperGrok" in plan_summary["response"]
    assert "80% remaining (20% used)" in plan_summary["response"]

    session_summary = vhub.summarize_grok_inspect_payload(
        {"grokVersion": "1.0.92", "channel": "stable"},
        models_data={"default": "grok-4.6", "models": ["grok-4.6"]},
        session_usage={
            "sessionId": "01a2247e-4144-7463-8ee2-f66d16ab5701",
            "session": {
                "inputTokens": 6_064_392,
                "outputTokens": 46_649,
                "cachedReadTokens": 5_688_064,
                "reasoningTokens": 29_278,
                "totalTokens": 6_111_041,
                "modelCalls": 59,
                "turnCount": 1,
                "primaryModelId": "grok-4.7-build",
            },
        },
    )
    assert session_summary["compact"] == "Grok · grok-4.6 · 6.1M tok"
    assert "Latest session (01a2247e): 6.1M tokens" in session_summary["response"]
    assert "59 calls · 1 turn · grok-4.7-build" in session_summary["response"]


@pytest.mark.asyncio
async def test_fetch_grok_quota_falls_back_to_latest_session_usage(tmp_path, monkeypatch):
    import json as _json

    monkeypatch.setattr(vhub, "grok_binary", lambda: "/usr/bin/grok")

    async def fake_cli_output(root, argv, *, vendor="", timeout=0, include_stderr=False):
        args = argv[1:]
        if args == ["inspect", "--json"]:
            return _json.dumps({"grokVersion": "1.0.92", "channel": "stable", "skills": []})
        if args == ["models"]:
            return "Default model: grok-4.6\nAvailable models:\n  grok-4.6\n"
        if args in (["usage", "--json"], ["usage"]):
            raise ValueError("`grok usage` can't show your plan's usage here yet.")
        if args == ["sessions", "list"]:
            return (
                "SESSION ID                            CREATED     UPDATED     SOURCE      SUMMARY\n"
                "01a2247e-4144-7463-8ee2-f66d16ab5701  2026-11-28  2026-11-29  local       Review\n"
            )
        if args == ["usage", "01a2247e-4144-7463-8ee2-f66d16ab5701"]:
            return _json.dumps(
                {
                    "sessionId": "01a2247e-4144-7463-8ee2-f66d16ab5701",
                    "session": {
                        "totalTokens": 125_000,
                        "inputTokens": 120_000,
                        "outputTokens": 5_000,
                        "modelCalls": 4,
                        "turnCount": 2,
                        "primaryModelId": "grok-4.6",
                    },
                }
            )
        raise AssertionError(f"Unexpected args: {args}")

    monkeypatch.setattr(vhub, "cli_output", fake_cli_output)
    result = await vhub.fetch_grok_quota(tmp_path)
    assert result["compact"] == "Grok · grok-4.6 · 125.0k tok"
    assert "Latest session (01a2247e): 125.0k tokens" in result["response"]
    assert "run /usage inside a Grok session" in result["response"]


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
    assert "usage" in grok_cmds and "mcps" in grok_cmds and "plugins" in grok_cmds
    assert "always-approve" in grok_cmds and "auto-review" in grok_cmds and "dashboard" in grok_cmds
    assert "permissions" not in grok_cmds
    assert "code-review" in grok_cmds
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


def test_grok_toml_permissions_roundtrip_preserves_other_sections(tmp_path, monkeypatch):
    grok_home = tmp_path / "grok_home"
    grok_home.mkdir()
    cfg = grok_home / "config.toml"
    cfg.write_text(
        '[cli]\nchannel = "stable"\n\n[[marketplace.sources]]\nname = "xAI Official"\n\n'
        "[ui]\nmax_thoughts_width = 120\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GROK_HOME", str(grok_home))

    updated = vperm.update_grok_permissions(
        {
            "permission_mode": "bypassPermissions",
            "reasoning_effort": "xhigh",
            "allow": ["Bash(git status)", "Read"],
            "deny": ["Bash(rm -rf*)"],
            "ask": ["Bash(git push*)"],
        },
        scope="global",
    )
    s = updated["settings"]
    assert updated["path"].endswith("config.toml")
    assert s["permission_mode"] == "always-approve"
    assert s["reasoning_effort"] == "xhigh"
    assert s["allow"] == ["Bash(git status)", "Read"]
    assert s["deny"] == ["Bash(rm -rf*)"]
    assert s["ask"] == ["Bash(git push*)"]

    parsed = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert parsed["cli"]["channel"] == "stable"
    assert parsed["marketplace"]["sources"][0]["name"] == "xAI Official"
    assert parsed["ui"]["max_thoughts_width"] == 120
    assert parsed["ui"]["permission_mode"] == "always-approve"
    assert parsed["models"]["default_reasoning_effort"] == "xhigh"
    assert parsed["permission"]["allow"] == ["Bash(git status)", "Read"]
    assert parsed["permission"]["deny"] == ["Bash(rm -rf*)"]
    assert parsed["permission"]["ask"] == ["Bash(git push*)"]

    with pytest.raises(ValueError, match="Invalid Grok config permission_mode"):
        vperm.update_grok_permissions({"permission_mode": "plan"}, scope="global")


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
    perm_opt = next(opt for opt in runtime_settings("grok-cli") if opt["id"] == "permission_mode")
    assert "bypassPermissions" in [o["value"] for o in perm_opt["options"]]
    apply_runtime_controls(
        rt,
        {"runtime": "grok-cli"},
        {
            "config": {
                "effort": "high",
                "permission_mode": "bypassPermissions",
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
    assert "--permission-mode" in argv and "bypassPermissions" in argv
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
    monkeypatch.setattr("superqode.runtime.codex_cli.codex_binary", lambda: "/custom/codex")
    calls: list[list[str]] = []

    async def fake_cli_output(root, argv, *, vendor="", timeout=0, include_stderr=False):
        calls.append(list(argv))
        return "ok"

    monkeypatch.setattr(vhub, "cli_output", fake_cli_output)

    res_codex = await vhub.run_vendor_action(
        "codex", tmp_path, "features", "enable", ["web_search"]
    )
    assert res_codex["text"] == "ok"
    assert calls[-1] == ["/custom/codex", "features", "enable", "web_search"]

    await vhub.run_codex_action(tmp_path, "plugin", "install", ["example@marketplace"])
    assert calls[-1] == ["/custom/codex", "plugin", "add", "example@marketplace"]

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
            "changes": {"permission_mode": "auto", "allow": ["Read"], "ask": ["Write"]},
        },
    )
    assert grok_updated["path"].endswith(".grok/config.toml")
    assert grok_updated["settings"]["permission_mode"] == "auto"
    assert grok_updated["settings"]["allow"] == ["Read"]
    assert grok_updated["settings"]["ask"] == ["Write"]


@pytest.mark.parametrize(
    ("runtime_name", "harness_id"),
    [("antigravity-cli", "connection:antigravity"), ("grok-cli", "connection:grok")],
)
def test_desktop_continuity_keeps_session_on_model_switch_for_agy_and_grok(
    desktop, runtime_name, harness_id
):
    import json
    import time
    from superqode.desktop_service.conversations import prepare_continuation

    service, project, root = desktop
    parent_id = f"job-{runtime_name}"
    now = time.time()
    parent_request = {
        "project": project["id"],
        "harness": harness_id,
        "provider": "",
        "model": "model-a",
        "interaction_mode": "code",
        "prompt": "first",
    }
    parent_result = {
        "status": "completed",
        "session_id": "sess-123",
        "vendor_continuity": True,
        "harness_digest": "digest-1",
    }
    service._write(
        "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
        (
            parent_id,
            project["id"],
            "task",
            "first",
            "completed",
            json.dumps(parent_request),
            json.dumps(parent_result),
            now,
            now,
        ),
    )

    params = {
        "project": project["id"],
        "harness": harness_id,
        "provider": "",
        "model": "model-b",
        "interaction_mode": "code",
        "prompt": "second",
        "parent_id": parent_id,
        "_desktop_connection": {
            "id": harness_id,
            "runtime": runtime_name,
            "digest": "digest-1",
            "desktop_kind": "connection",
        },
    }
    prepare_continuation(service, params, project["id"], root)
    assert params["session_id"] == "sess-123"
    assert params["_continuity"]["mode"] == "resume"
    assert "use_configured_model" not in params["_continuity"]


def test_vendor_native_cli_forwards_model_and_effort_for_agy_and_grok(monkeypatch):
    import subprocess
    from contextlib import nullcontext
    from types import SimpleNamespace
    from superqode.app_main import SuperQodeApp

    seen = []
    monkeypatch.setattr(
        "superqode.desktop_service.connection_controls.cli_plan",
        lambda route: {"argv": ["/usr/bin/" + route["subscription_vendor"]], "unset_env": []},
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kwargs: seen.append(argv) or SimpleNamespace(returncode=0),
    )

    class _Log:
        def add_info(self, *_a, **_k):
            pass

        def add_error(self, *_a, **_k):
            pass

    fake_agy = SimpleNamespace(
        is_busy=False,
        app=SimpleNamespace(suspend=nullcontext),
        _pure_mode=SimpleNamespace(
            _runtime=SimpleNamespace(
                name="antigravity-cli",
                config=SimpleNamespace(model="gemini-4-neon"),
                reasoning_effort="high",
            )
        ),
    )
    SuperQodeApp._vendor_native_cli(fake_agy, "antigravity", "", _Log())

    fake_grok = SimpleNamespace(
        is_busy=False,
        app=SimpleNamespace(suspend=nullcontext),
        _pure_mode=SimpleNamespace(
            _runtime=SimpleNamespace(
                name="grok-cli",
                config=SimpleNamespace(model="grok-4.7"),
                _reasoning_effort="xhigh",
            )
        ),
    )
    SuperQodeApp._vendor_native_cli(fake_grok, "grok", "", _Log())

    assert seen == [
        ["/usr/bin/antigravity", "--model=gemini-4-neon", "--effort", "high"],
        ["/usr/bin/grok", "--model=grok-4.7", "--reasoning-effort", "xhigh"],
    ]


@pytest.mark.parametrize("vendor_harness", ["connection:antigravity", "connection:grok"])
def test_desktop_service_allows_image_attachments_for_agy_and_grok(
    desktop, tmp_path, monkeypatch, vendor_harness
):
    import json
    from superqode.desktop_service.connect_workflow import profile_route

    service, project, _ = desktop
    png = tmp_path / "shot.png"
    png.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02"
        b"\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01"
        b"\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    staged = service.dispatch("images.stage", {"path": str(png)})
    vendor = vendor_harness.removeprefix("connection:")
    fake_route = {
        "id": vendor_harness,
        "kind": "runtime",
        "desktop_kind": "connection",
        "runtime": f"{vendor}-cli",
        "subscription_vendor": vendor,
        "available": True,
        "digest": f"digest-{vendor}",
    }
    monkeypatch.setattr(
        "superqode.desktop_service.connect_workflow.profile_route",
        lambda _root, name: fake_route if name == vendor else profile_route(_root, name),
    )

    class _FakeProc:
        pid = 99999

        def __init__(self):
            import io

            self.stdin = io.StringIO()
            self.stdout = io.StringIO()
            self.stderr = io.StringIO()

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(
        "superqode.desktop_service.service.subprocess.Popen", lambda *a, **k: _FakeProc()
    )
    monkeypatch.setattr(service, "_background", lambda *a, **k: None)

    job = service.dispatch(
        "tasks.start",
        {
            "project": project["id"],
            "harness": vendor_harness,
            "prompt": "inspect image",
            "image_ids": [staged["id"]],
        },
    )
    assert job["id"]
    rows = service._all("SELECT request FROM jobs WHERE id=?", (job["id"],))
    saved_req = json.loads(rows[0]["request"])
    assert saved_req["image_snapshots"]
    assert saved_req["_desktop_connection"]["runtime"] == f"{vendor}-cli"
    service.processes.pop(job["id"], None)
    lease = service._project_leases.pop(job["id"], None)
    if lease is not None:
        lease.close()


def test_grok_select_model_drives_native_runtime_without_chat_proxy():
    from types import SimpleNamespace
    from superqode.app_main import SuperQodeApp

    events = []

    class _Log:
        def add_success(self, msg):
            events.append(("ok", msg))

    # 1. Connected to grok-cli loop -> sets model on runtime directly.
    runtime = SimpleNamespace(
        name="grok-cli", set_model=lambda m: events.append(("runtime_model", m))
    )
    stub_loop = SimpleNamespace(
        _pure_mode=SimpleNamespace(_runtime=runtime),
        _set_status_model=lambda m: events.append(("status_model", m)),
        current_provider="",
        _grok_api_cmd=lambda *a: events.append(("api", a)),
        _connect_acp_cmd=lambda *a: events.append(("acp", a)),
    )
    SuperQodeApp._grok_select_model(stub_loop, "grok-4.7-build-fast", _Log())
    assert ("runtime_model", "grok-4.7-build-fast") in events
    assert not any(ev[0] == "api" for ev in events)

    # 2. Disconnected -> routes to native Grok Build ACP, never chat-proxy token import.
    events.clear()
    stub_acp = SimpleNamespace(
        _pure_mode=None,
        current_provider="",
        _grok_api_cmd=lambda *a: events.append(("api", a)),
        _connect_acp_cmd=lambda args, _log: events.append(("acp", args)),
    )
    SuperQodeApp._grok_select_model(stub_acp, "grok-4.7", _Log())
    assert events == [("acp", "grok grok-4.7")]

    # 3. Already explicitly on :grok api -> stays on chat-proxy.
    events.clear()
    stub_api = SimpleNamespace(
        _pure_mode=None,
        current_provider="grok-cli",
        _grok_api_cmd=lambda args, _log: events.append(("api", args)),
        _connect_acp_cmd=lambda args, _log: events.append(("acp", args)),
    )
    SuperQodeApp._grok_select_model(stub_api, "grok-4.7", _Log())
    assert events == [("api", "grok-4.7")]
