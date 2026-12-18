from dataclasses import replace

import pytest

from superqode.harness.compiler import compile_to_headless_profile
from superqode.harness.spec import ExecutionPolicySpec, HarnessSpec
from superqode.harness.templates import core_template
from superqode.tools.permissions import Permission, ToolGroup

from test_desktop_service import desktop  # noqa: F401

from superqode.desktop_service.session_controls import (
    accept,
    apply_controls,
    enforces_session_controls,
)


def test_missing_permission_mode_leaves_the_spec_unchanged():
    spec = core_template()
    params = {"interaction_mode": "code"}
    accept(params)
    assert "permission_mode" not in params
    assert apply_controls(spec, params) is spec


def test_ask_requires_approval_for_writes_and_keeps_network_closed():
    spec = apply_controls(core_template(), {"interaction_mode": "code", "permission_mode": "ask"})
    profile = compile_to_headless_profile(spec)
    assert profile.permissions.get_permission("read") is Permission.ALLOW
    assert profile.permissions.get_permission("write") is Permission.ASK
    assert profile.permissions.get_permission("bash") is Permission.ASK
    assert profile.permissions.groups[ToolGroup.NETWORK] is Permission.DENY
    from superqode.tools.permissions import PermissionManager

    manager = PermissionManager(profile.permissions)
    assert manager.check_permission("web_search", {"query": "superqode"}) is Permission.ALLOW
    assert manager.check_permission("web_fetch", {"url": "https://example.com"}) is Permission.ALLOW
    assert manager.check_permission("fetch", {"url": "https://example.com"}) is Permission.DENY


def test_plan_mode_does_not_auto_allow_web_search():
    spec = apply_controls(
        core_template(), {"interaction_mode": "plan", "permission_mode": "auto-edit"}
    )
    profile = compile_to_headless_profile(spec)
    from superqode.tools.permissions import PermissionManager

    manager = PermissionManager(profile.permissions)
    assert manager.check_permission("web_search", {"query": "superqode"}) is Permission.ASK
    assert "web_search" not in spec.agents[0].tools
    assert "web_search" not in (spec.execution_policy.config.get("allow_patterns") or [])


def test_full_runs_shell_and_ungrouped_tools_without_asking():
    spec = apply_controls(core_template(), {"interaction_mode": "code", "permission_mode": "full"})
    profile = compile_to_headless_profile(spec)
    assert profile.permissions.get_permission("bash") is Permission.ALLOW
    assert profile.permissions.get_permission("edit") is Permission.ALLOW
    assert profile.permissions.get_permission("todo_write") is Permission.ALLOW
    assert profile.permissions.groups[ToolGroup.NETWORK] is Permission.DENY

    opened = replace(
        core_template(),
        execution_policy=replace(core_template().execution_policy, allow_network=True),
    )
    networked = compile_to_headless_profile(
        apply_controls(opened, {"interaction_mode": "code", "permission_mode": "full"})
    )
    assert networked.permissions.groups[ToolGroup.NETWORK] is Permission.ALLOW

    from superqode.tools.permissions import PermissionManager

    manager = PermissionManager(profile.permissions)
    manager.config.groups[ToolGroup.SHELL] = Permission.ASK
    manager.config.default = Permission.ASK
    assert manager.check_permission("bash", {"command": "mkdir build"}) is Permission.ASK
    manager.allow_asks()
    assert manager.check_permission("bash", {"command": "mkdir build"}) is Permission.ALLOW
    assert manager.check_permission("todo_write", {"todos": []}) is Permission.ALLOW


def test_auto_edit_allows_writes_and_still_asks_for_shell():
    spec = apply_controls(
        core_template(), {"interaction_mode": "code", "permission_mode": "auto-edit"}
    )
    profile = compile_to_headless_profile(spec)
    assert profile.permissions.get_permission("edit") is Permission.ALLOW
    assert profile.permissions.get_permission("bash") is Permission.ASK


def test_plan_mode_closes_writes_even_when_full_is_requested():
    spec = apply_controls(core_template(), {"interaction_mode": "plan", "permission_mode": "full"})
    profile = compile_to_headless_profile(spec)
    assert profile.permissions.groups[ToolGroup.WRITE] is Permission.DENY
    assert profile.permissions.groups[ToolGroup.SHELL] is Permission.DENY
    assert spec.agents[0].tools == ("read",)
    assert "Plan mode is active" in spec.agents[0].system_prompt


def test_closed_spec_gate_cannot_be_reopened_by_full():
    spec = replace(
        core_template(),
        execution_policy=ExecutionPolicySpec(
            allow_read=True, allow_write=False, allow_shell=False, allow_network=False
        ),
    )
    overlaid = apply_controls(spec, {"interaction_mode": "code", "permission_mode": "full"})
    profile = compile_to_headless_profile(overlaid)
    assert profile.permissions.groups[ToolGroup.WRITE] is Permission.DENY
    assert profile.permissions.groups[ToolGroup.SHELL] is Permission.DENY


def test_unknown_controls_are_rejected_before_a_job_starts():
    with pytest.raises(ValueError, match="Code, Plan, or Chat"):
        accept({"interaction_mode": "yolo"})
    with pytest.raises(ValueError, match="Ask, Auto-edit, or Full"):
        accept({"permission_mode": "host"})


def test_ask_and_plan_are_refused_when_the_backend_cannot_enforce_them(desktop):
    service, project, _ = desktop
    assert enforces_session_controls("builtin") is True
    assert enforces_session_controls("openai-agents") is True
    assert enforces_session_controls("pydanticai") is True
    assert enforces_session_controls("pipy") is False
    assert enforces_session_controls("deepseek-harness") is False
    assert enforces_session_controls("codegem") is False
    assert enforces_session_controls("") is False
    before = service._all("SELECT id FROM jobs")
    for harness in ("pipy", "deepseek-harness"):
        with pytest.raises(ValueError, match="can enforce it"):
            service.dispatch(
                "tasks.start",
                {
                    "project": project["id"],
                    "harness": harness,
                    "provider": "openai",
                    "model": "gpt-4.1-mini",
                    "prompt": "Write hello.txt",
                    "interaction_mode": "plan",
                    "command_id": "plan-" + harness,
                },
            )
        with pytest.raises(ValueError, match="own permissions"):
            service.dispatch(
                "tasks.start",
                {
                    "project": project["id"],
                    "harness": harness,
                    "provider": "openai",
                    "model": "gpt-4.1-mini",
                    "prompt": "Write hello.txt",
                    "interaction_mode": "code",
                    "permission_mode": "ask",
                    "command_id": "ask-" + harness,
                },
            )
    assert service._all("SELECT id FROM jobs") == before
    rows = {
        row["id"]: row for row in service.dispatch("harnesses.list", {"project": project["id"]})
    }
    assert rows["core"]["enforces_session_controls"] is True
    assert rows["workbench"]["enforces_session_controls"] is True
    assert rows["pipy"]["enforces_session_controls"] is False
    assert rows["deepseek-harness"]["enforces_session_controls"] is False


def test_group_permissions_do_not_change_a_spec_that_never_set_them():
    profile = compile_to_headless_profile(HarnessSpec(name="plain"))
    assert profile.permissions.default is Permission.ALLOW
    # Closed spec gates still deny. A missing overlay does not add Ask rules.
    assert profile.permissions.groups[ToolGroup.WRITE] is Permission.DENY
    assert profile.permissions.groups[ToolGroup.SHELL] is Permission.DENY
    assert profile.permissions.groups[ToolGroup.NETWORK] is Permission.DENY
    assert ToolGroup.READ not in profile.permissions.groups


def test_reasoning_effort_is_validated_and_applied_for_codegem_and_core():
    from superqode.desktop_service.session_controls import accept, apply_controls
    from superqode.harness.templates import codegem_template, core_template

    params = {"interaction_mode": "code", "reasoning_effort": "MEDIUM"}
    accept(params)
    assert params["reasoning_effort"] == "medium"

    auto_params = {"interaction_mode": "code", "reasoning_effort": "auto"}
    accept(auto_params)
    assert "reasoning_effort" not in auto_params

    with pytest.raises(ValueError, match="reasoning effort"):
        accept({"interaction_mode": "code", "reasoning_effort": "ludicrous"})

    codegem_spec = apply_controls(codegem_template(), {"reasoning_effort": "medium"})
    assert codegem_spec.model_policy.reasoning == "medium"

    core_spec = apply_controls(core_template(), {"reasoning_effort": "low"})
    assert core_spec.model_policy.reasoning == "low"


def test_desktop_settings_persists_and_validates_reasoning_effort(tmp_path):
    from superqode.desktop_service.service import DesktopService

    service = DesktopService(tmp_path / "state")
    try:
        service.dispatch("settings.set", {"key": "reasoning_effort", "value": "MEDIUM"})
        assert service.dispatch("settings.get", {})["reasoning_effort"] == "medium"

        service.dispatch("settings.set", {"key": "reasoning_effort", "value": "auto"})
        assert service.dispatch("settings.get", {})["reasoning_effort"] == ""

        with pytest.raises(ValueError, match="Unsupported reasoning effort"):
            service.dispatch("settings.set", {"key": "reasoning_effort", "value": "turbo"})
    finally:
        service.close()


def test_no_network_sandbox_keeps_web_tools_denied_in_ask():
    from superqode.harness.sandbox import apply_backend_permissions
    from superqode.harness.templates import workbench_template
    from superqode.tools.permissions import PermissionManager

    spec = apply_controls(
        workbench_template(), {"interaction_mode": "code", "permission_mode": "ask"}
    )
    permissions = apply_backend_permissions(compile_to_headless_profile(spec).permissions, "docker")
    manager = PermissionManager(permissions)
    assert manager.check_permission("web_search", {"query": "superqode"}) is Permission.DENY
    assert manager.check_permission("web_fetch", {"url": "https://example.com"}) is Permission.DENY


@pytest.mark.parametrize("limit", [True, "2048", 0, 127, 65537])
def test_output_limit_rejects_invalid_values(limit):
    with pytest.raises(ValueError, match="Output limit"):
        accept({"max_tokens": limit})


def test_output_limit_is_kept_for_worker():
    params = {"max_tokens": 2048}
    accept(params)
    assert params["max_tokens"] == 2048


def test_ds4_desktop_defaults_to_no_thinking_and_preserves_explicit_choice():
    params = {"provider": "ds4"}
    accept(params)
    assert params["reasoning_effort"] == "off"
    params["reasoning_effort"] = "off"
    accept(params)
    assert params["reasoning_effort"] == "off"


def test_local_output_preference_roundtrips(desktop):
    service, _, _ = desktop
    service.dispatch("settings.set", {"key": "local_output_tokens", "value": "4096"})
    assert service.dispatch("settings.get", {})["local_output_tokens"] == "4096"
    with pytest.raises(ValueError):
        service.dispatch("settings.set", {"key": "local_output_tokens", "value": "unlimited"})


@pytest.mark.asyncio
async def test_local_direct_chat_sends_output_limit(monkeypatch):
    from types import SimpleNamespace
    from superqode.desktop_service import chat

    seen = {}

    async def stream(**kwargs):
        seen.update(kwargs)
        yield SimpleNamespace(
            content="Hello", thinking_content="", usage=None, finish_reason="stop"
        )

    monkeypatch.setattr(chat, "LiteLLMGateway", lambda: SimpleNamespace(stream_completion=stream))
    await chat.run_chat(
        {
            "provider": "ollama",
            "model": "local",
            "prompt": "Hello",
            "job_id": "test",
        },
        lambda *args: None,
    )
    assert seen["max_tokens"] == 2048
    await chat.run_chat(
        {
            "provider": "ollama",
            "model": "local",
            "prompt": "Hello",
            "job_id": "test",
            "max_tokens": 4096,
        },
        lambda *args: None,
    )
    assert seen["max_tokens"] == 4096
