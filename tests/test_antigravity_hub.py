"""Tests for Antigravity daily-driver hub: quota, artifacts, actions, external sessions, images."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import uuid

import pytest

from superqode.agent.loop import AgentConfig
from superqode.runtime import antigravity_hub as hub
from superqode.runtime.antigravity_cli import AntigravityCLIRuntime
from superqode.runtime.antigravity_status import AntigravityCLIStatus
from test_desktop_service import desktop  # noqa: F401


def test_summarize_quota_payload_builds_compact_pill():
    payload = {
        "response": "Gemini Models\n  5h 98%\n  wk 85%",
        "command": {
            "data": {
                "description": "Google AI Ultra",
                "groups": [
                    {
                        "name": "Gemini Models",
                        "description": "Gemini 3 / 4",
                        "buckets": [
                            {
                                "id": "5h",
                                "name": "5-hour window",
                                "window": "5h",
                                "remaining_fraction": 0.98,
                                "reset_time": "2099-01-01T00:00:00Z",
                            },
                            {
                                "id": "weekly",
                                "name": "Weekly window",
                                "window": "weekly",
                                "remaining_fraction": 0.85,
                                "reset_time": "",
                            },
                        ],
                    }
                ],
            }
        },
    }
    summary = hub.summarize_quota_payload(payload)
    assert summary["compact"].startswith("Gemini 5h 98%")
    assert "wk 85%" in summary["compact"]
    assert len(summary["groups"]) == 1
    assert summary["groups"][0]["buckets"][0]["percent"] == 98
    assert summary["description"] == "Google AI Ultra"


def test_list_and_read_antigravity_artifacts_filters_and_guards(tmp_path, monkeypatch):
    brain = tmp_path / "brain"
    conv = str(uuid.uuid4())
    conv_dir = brain / conv
    conv_dir.mkdir(parents=True)
    (conv_dir / "implementation_plan.md").write_text("# Plan\nHello world\n", encoding="utf-8")
    png_bytes = b"\x89PNG\r\n\x1a\nfake"
    (conv_dir / "diagram.png").write_bytes(png_bytes)

    # Hidden, scratch, and symlinks must be excluded.
    (conv_dir / ".system_generated" / "logs").mkdir(parents=True)
    (conv_dir / ".system_generated" / "logs" / "transcript.jsonl").write_text("{}\n")
    (conv_dir / "scratch").mkdir()
    (conv_dir / "scratch" / "temp.py").write_text("print(1)\n")
    outside = tmp_path / "secret.txt"
    outside.write_text("SECRET")
    (conv_dir / "linked.md").symlink_to(outside)

    monkeypatch.setenv("SUPERQODE_ANTIGRAVITY_BRAIN_DIR", str(brain))

    listed = hub.list_antigravity_artifacts()
    names = {row["name"] for row in listed["artifacts"]}
    assert names == {"implementation_plan.md", "diagram.png"}

    scoped = hub.list_antigravity_artifacts(conversation_id=conv)
    assert len(scoped["artifacts"]) == 2

    md = hub.read_antigravity_artifact(f"{conv}/implementation_plan.md")
    assert md["kind"] == "markdown"
    assert "# Plan" in md["content"]

    img = hub.read_antigravity_artifact(f"{conv}/diagram.png")
    assert img["kind"] == "image"
    assert base64.b64decode(img["data_base64"]) == png_bytes

    with pytest.raises(ValueError, match="Invalid artifact path"):
        hub.read_antigravity_artifact("../secret.txt")
    with pytest.raises(ValueError, match="not found"):
        hub.read_antigravity_artifact(f"{conv}/linked.md")


@pytest.mark.asyncio
async def test_run_antigravity_action_update_and_validation(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    cache_cleared = {"count": 0}

    monkeypatch.setattr(hub, "_require_agy", lambda: "/usr/local/bin/agy")

    async def fake_cli_output(root, argv, *, vendor="", timeout=0, include_stderr=False):
        calls.append(list(argv))
        if argv[1] == "update":
            return "Updated agy to 1.6.0"
        if argv[1] == "conversations":
            return "abc12345  2m ago  Fix tests"
        return f"ran {' '.join(argv[1:])}"

    monkeypatch.setattr(hub, "cli_output", fake_cli_output)
    monkeypatch.setattr(
        hub, "clear_antigravity_cli_cache", lambda: cache_cleared.__setitem__("count", 1)
    )
    monkeypatch.setattr(
        hub,
        "probe_antigravity_cli",
        lambda refresh=False: AntigravityCLIStatus(
            binary="/usr/local/bin/agy", version_text="1.6.0", version=(1, 6, 0)
        ),
    )

    updated = await hub.run_antigravity_action(tmp_path, "update", "update")
    assert updated["version"] == "1.6.0"
    assert cache_cleared["count"] == 1
    assert calls[-1] == ["/usr/local/bin/agy", "update"]

    mcp = await hub.run_antigravity_action(tmp_path, "mcp", "enable", ["github"])
    assert "mcp enable github" in mcp["text"]

    convs = await hub.run_antigravity_action(tmp_path, "conversations", "list")
    assert len(convs["conversations"]) == 1
    assert convs["conversations"][0]["id"] == "abc12345"

    with pytest.raises(ValueError, match="dangerously-skip-permissions"):
        await hub.run_antigravity_action(
            tmp_path, "mcp", "list", ["--dangerously-skip-permissions"]
        )
    with pytest.raises(ValueError, match="Unsupported MCP action"):
        await hub.run_antigravity_action(tmp_path, "mcp", "drop-db")
    with pytest.raises(ValueError, match="Unsupported Antigravity action category"):
        await hub.run_antigravity_action(tmp_path, "unknown", "list")


def test_desktop_service_antigravity_artifact_rpcs(desktop, tmp_path, monkeypatch):
    service, project, _ = desktop
    brain = tmp_path / "brain"
    conv = str(uuid.uuid4())
    (brain / conv).mkdir(parents=True)
    (brain / conv / "walkthrough.md").write_text("# Walkthrough\nDone.\n", encoding="utf-8")
    monkeypatch.setenv("SUPERQODE_ANTIGRAVITY_BRAIN_DIR", str(brain))

    listed = service.dispatch("antigravity.artifacts.list", {"project": project["id"]})
    assert len(listed["artifacts"]) == 1
    rel = listed["artifacts"][0]["relative_path"]
    opened = service.dispatch(
        "antigravity.artifacts.read", {"project": project["id"], "relative_path": rel}
    )
    assert opened["name"] == "walkthrough.md"
    assert "# Walkthrough" in opened["content"]


def test_external_sessions_discovers_and_previews_antigravity_brain(desktop, tmp_path):
    service, _, root = desktop
    brain = tmp_path / "brain"
    conv = str(uuid.uuid4())
    transcript = brain / conv / ".system_generated" / "logs" / "transcript.jsonl"
    transcript.parent.mkdir(parents=True)
    rows = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "cwd": str(root),
            "content": "<USER_REQUEST>\nFix the login timeout bug\n</USER_REQUEST>\n<ADDITIONAL_METADATA>ignored</ADDITIONAL_METADATA>",
        },
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "thinking": "PRIVATE INTERNAL THINKING",
            "tool_calls": [{"name": "read_file", "args": {"Path": "PRIVATE_PATH"}}],
            "response": "I fixed the timeout in auth.py.",
        },
    ]
    transcript.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    added = service.dispatch(
        "external.sources.add", {"path": str(brain), "provider": "antigravity"}
    )
    report = service.dispatch("external.sources.scan", added)
    assert report["indexed"] == 1

    listed = service.dispatch("external.sessions.list", {})
    assert listed["count"] == 1
    item = listed["items"][0]
    assert item["provider"] == "antigravity"
    assert item["harness"] == "antigravity-cli"
    assert item["title"] == "Fix the login timeout bug"

    preview = service.dispatch("external.sessions.preview", {"id": item["id"]})
    assert "External Antigravity conversation context" in preview["text"]
    assert "Fix the login timeout bug" in preview["text"]
    assert "I fixed the timeout in auth.py." in preview["text"]
    assert "PRIVATE INTERNAL THINKING" not in preview["text"]
    assert "PRIVATE_PATH" not in preview["text"]
    assert preview["included_messages"] == 2


def test_antigravity_cli_prepare_prompt_with_images_adds_external_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("superqode.runtime.antigravity_cli.shutil.which", lambda _: "/usr/bin/agy")
    workspace = tmp_path / "repo"
    workspace.mkdir()
    img_dir = tmp_path / "screenshots"
    img_dir.mkdir()
    img_path = img_dir / "bug.png"
    img_path.write_bytes(b"\x89PNG\r\n\x1a\n")

    runtime = AntigravityCLIRuntime(
        config=AgentConfig(working_directory=workspace, provider="antigravity", model="auto")
    )
    prompt = runtime._prepare_prompt_with_images("Look at this screenshot", [str(img_path)])
    assert str(img_path.resolve()) in prompt
    assert "Look at this screenshot" in prompt
    assert str(img_dir.resolve()) in runtime._add_dirs

    prompt_dict = runtime._prepare_prompt_with_images("Check dict", [{"path": str(img_path)}])
    assert str(img_path.resolve()) in prompt_dict
