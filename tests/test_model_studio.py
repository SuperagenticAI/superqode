"""Qwen4-Max effort, output budget, cache markers, and credential pairing."""

from datetime import datetime, timezone

import pytest

from superqode.providers.models import get_model_info
from superqode.providers.model_studio import (
    TOKEN_PLAN_BASE,
    TOKEN_PLAN_CN_BASE,
    explain_failure,
    mark_explicit_cache,
    output_limit,
    preview_open,
    thinking_options,
    thinking_policy,
    validate_token_plan_endpoint,
    validate_token_plan_route,
    validate_workspace_endpoint,
)


@pytest.mark.parametrize(
    "provider",
    ["qwen-intl", "qwen-cn", "alibaba", "alibaba-token-plan"],
)
def test_qwen4_max_uses_the_published_million_token_context(provider):
    info = get_model_info(provider, "qwen4-max")
    assert info is not None
    assert info.context_window == 1_000_000
    assert info.max_output == 131_072
    assert info.pricing_known is False
    preview = get_model_info(provider, "openai/qwen4-max-preview")
    assert preview is not None
    assert preview.context_window == 1_000_000
    assert preview.max_output == 393_216


def test_qwen4_effort_defaults_to_low_and_maps_the_documented_levels():
    assert thinking_options("qwen4-max", None) == {
        "enable_thinking": True,
        "reasoning_effort": "low",
    }
    assert thinking_options("openai/qwen4-max", "off") == {"enable_thinking": False}
    assert thinking_options("qwen4-max", "medium")["reasoning_effort"] == "high"
    assert thinking_options("qwen4-max", "high")["reasoning_effort"] == "high"
    assert thinking_options("qwen4-max", "max")["reasoning_effort"] == "xhigh"
    assert "thinking_budget" not in thinking_options("qwen4-max", "high")
    assert thinking_policy("qwen4-max") == "configurable"


def test_qwen4_output_floor_raises_only_a_short_cap():
    assert output_limit("qwen4-max", True, 768) == 32768
    assert output_limit("qwen4-max", False, 768) == 8192
    assert output_limit("qwen4-max", True, 40000) is None
    assert output_limit("qwen4-max", True, None) is None
    assert output_limit("qwen3.8-flash", True, 768) is None


def test_explicit_cache_marks_only_a_long_system_prefix():
    short = [{"role": "system", "content": "short"}]
    assert mark_explicit_cache(short) is False
    assert short[0]["content"] == "short"
    long = [{"role": "system", "content": "S" * 4000}, {"role": "user", "content": "go"}]
    assert mark_explicit_cache(long) is True
    assert long[0]["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}
    assert long[1]["content"] == "go"


def test_preview_closes_at_the_published_utc_instant():
    assert preview_open(datetime(2026, 11, 25, 15, 59, tzinfo=timezone.utc))
    assert not preview_open(datetime(2026, 11, 25, 16, 0, tzinfo=timezone.utc))


def test_failure_text_names_the_key_and_endpoint_pair():
    plan = explain_failure(
        "qwen-intl",
        "Error code: 401 InvalidApiKey",
        "sk-sp-secret",
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    )
    assert "sk-sp-" in plan and "token-plan.ap-southeast-1" in plan
    assert "sk-sp-secret" not in plan
    metered = explain_failure(
        "qwen-intl",
        "401 authentication failed",
        "sk-intl",
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    )
    assert "same Model Studio region" in metered and "sk-intl" not in metered
    assert "content check" in explain_failure("qwen-intl", "DataInspectionFailed", "", "")


def test_workspace_endpoint_accepts_any_official_model_studio_region():
    frankfurt = "https://ws-london.eu-central-1.maas.aliyuncs.com/compatible-mode/v1"
    assert validate_workspace_endpoint(frankfurt + "/") == frankfurt
    assert (
        validate_workspace_endpoint(
            "https://WS-Demo.ap-northeast-1.maas.aliyuncs.com/compatible-mode/v1"
        )
        == "https://ws-demo.ap-northeast-1.maas.aliyuncs.com/compatible-mode/v1"
    )
    assert (
        validate_workspace_endpoint("https://dashscope-eu.aliyuncs.com/compatible-mode/v1")
        == "https://dashscope-eu.aliyuncs.com/compatible-mode/v1"
    )
    assert (
        validate_workspace_endpoint("https://cn-hongkong.dashscope.aliyuncs.com/compatible-mode/v1")
        == "https://cn-hongkong.dashscope.aliyuncs.com/compatible-mode/v1"
    )


def test_workspace_endpoint_rejects_other_hosts_and_plan_routes():
    with pytest.raises(ValueError, match="Model Studio region"):
        validate_workspace_endpoint("https://example.com/compatible-mode/v1")
    with pytest.raises(ValueError, match="sk-sp-"):
        validate_workspace_endpoint(
            "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
        )
    with pytest.raises(ValueError, match="sk-sp-"):
        validate_workspace_endpoint("https://coding-intl.dashscope.aliyuncs.com/compatible-mode/v1")
    with pytest.raises(ValueError, match="Model Studio region"):
        validate_workspace_endpoint(
            "https://ws-demo.eu-central-1.maas.aliyuncs.com/compatible-mode/v1?x=1"
        )


def test_token_plan_route_rejects_a_paygo_key(monkeypatch):
    monkeypatch.delenv("SUPERQODE_NONINTERACTIVE", raising=False)
    with pytest.raises(ValueError, match="sk-sp-"):
        validate_token_plan_route(TOKEN_PLAN_BASE, "sk-paygo")


def test_token_plan_install_accepts_only_a_plan_key(monkeypatch):
    from superqode.desktop_service.connections import install

    monkeypatch.delenv("SUPERQODE_NONINTERACTIVE", raising=False)
    saved = {}
    install(saved, {"provider": "alibaba-token-plan", "key": "sk-sp-demo"})
    assert saved["alibaba-token-plan"] == "sk-sp-demo"
    with pytest.raises(ValueError, match="credential type"):
        install({}, {"provider": "alibaba-token-plan", "key": "sk-paygo"})
    monkeypatch.setenv("SUPERQODE_NONINTERACTIVE", "1")
    with pytest.raises(ValueError, match="interactive"):
        install({}, {"provider": "alibaba-token-plan", "key": "sk-sp-demo"})


def test_token_plan_endpoint_accepts_official_regions_and_rejects_other_hosts():
    assert validate_token_plan_endpoint(TOKEN_PLAN_BASE + "/") == TOKEN_PLAN_BASE
    assert validate_token_plan_endpoint(TOKEN_PLAN_CN_BASE) == TOKEN_PLAN_CN_BASE
    assert (
        validate_token_plan_endpoint(
            "https://TOKEN-PLAN.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
        )
        == TOKEN_PLAN_BASE
    )
    for bad in (
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "https://coding-intl.dashscope.aliyuncs.com/compatible-mode/v1",
        "https://example.com/compatible-mode/v1",
        TOKEN_PLAN_BASE + "?foo=1",
    ):
        with pytest.raises(ValueError, match="Token Plan"):
            validate_token_plan_endpoint(bad)


def test_token_plan_route_accepts_beijing_region_and_rejects_metered_host(monkeypatch):
    monkeypatch.delenv("SUPERQODE_NONINTERACTIVE", raising=False)
    validate_token_plan_route(TOKEN_PLAN_CN_BASE, "sk-sp-beijing")
    with pytest.raises(ValueError, match="Token Plan"):
        validate_token_plan_route(
            "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "sk-sp-demo"
        )


def test_token_plan_workspace_models_discovers_live_models_for_region(monkeypatch):
    from superqode.desktop_service.connections import list_workspace_models
    from superqode.providers.live_models import LiveDiscoveryResult
    from superqode.providers.models import ModelInfo

    captured = {}

    async def fake_discover(provider_id, *, timeout=6.0, base_url=None, api_key=None):
        captured["provider_id"] = provider_id
        captured["base_url"] = base_url
        captured["api_key"] = api_key
        return LiveDiscoveryResult(
            provider=provider_id,
            models=[
                ModelInfo(id="qwen4-max", name="Qwen4 Max", provider=provider_id),
                ModelInfo(id="glm-5", name="GLM 5", provider=provider_id),
            ],
            source="live",
            endpoint=f"{base_url}/models",
        )

    monkeypatch.setattr("superqode.providers.live_models.discover_provider_models", fake_discover)
    result = list_workspace_models(
        {"alibaba-token-plan": "sk-sp-demo"},
        {"provider": "alibaba-token-plan", "endpoint": TOKEN_PLAN_CN_BASE},
    )
    assert captured == {
        "provider_id": "alibaba-token-plan",
        "base_url": TOKEN_PLAN_CN_BASE,
        "api_key": "sk-sp-demo",
    }
    assert result["source"] == "live"
    assert result["models"] == ["qwen4-max", "glm-5"]
    assert [row["id"] for row in result["model_details"]] == ["qwen4-max", "glm-5"]
    assert result["error"] is None


def test_desktop_service_persists_token_plan_region_endpoint(tmp_path, monkeypatch):
    from superqode.desktop_service.service import DesktopService

    monkeypatch.delenv("SUPERQODE_NONINTERACTIVE", raising=False)
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(tmp_path))
    service = DesktopService(tmp_path)
    try:
        service.dispatch(
            "providers.endpoint.set",
            {
                "provider": "alibaba-token-plan",
                "endpoint": TOKEN_PLAN_CN_BASE,
                "key": "sk-sp-demo",
            },
        )
        assert (
            service.credential_environment(["alibaba-token-plan"])["ALIBABA_TOKEN_PLAN_API_BASE"]
            == TOKEN_PLAN_CN_BASE
        )
        rows = service.dispatch("providers.list", {})
        row = next(r for r in rows if r["id"] == "alibaba-token-plan")
        assert row["workspace_endpoint_override"] == TOKEN_PLAN_CN_BASE
        assert row["workspace_base_url"] == TOKEN_PLAN_CN_BASE

        service.dispatch(
            "providers.endpoint.set",
            {"provider": "alibaba-token-plan", "endpoint": ""},
        )
        assert "ALIBABA_TOKEN_PLAN_API_BASE" not in service.credential_environment(
            ["alibaba-token-plan"]
        )
    finally:
        service.db.close()


def test_deepseek_v4_pro_dated_uses_pro_reasoning_effort():
    assert thinking_options("deepseek-v4-pro-0813", "low") == {
        "enable_thinking": True,
        "reasoning_effort": "high",
    }
    assert thinking_options("deepseek-v4-pro-0813", "xhigh") == {
        "enable_thinking": True,
        "reasoning_effort": "max",
    }


def test_explain_failure_lists_both_token_plan_regions():
    msg = explain_failure("alibaba-token-plan", "403 Forbidden", "sk-sp-key", TOKEN_PLAN_CN_BASE)
    assert msg is not None
    assert TOKEN_PLAN_BASE in msg
    assert TOKEN_PLAN_CN_BASE in msg


def test_explicit_cache_marks_last_text_block_in_multipart_system():
    messages = [
        {
            "role": "system",
            "content": [
                {"type": "text", "text": "A" * 2500},
                {"type": "text", "text": "B" * 2500},
            ],
        }
    ]
    assert mark_explicit_cache(messages) is True
    assert "prompt_cache_breakpoint" not in messages[0]["content"][0]
    assert messages[0]["content"][1]["prompt_cache_breakpoint"] == {"mode": "explicit"}


def test_live_token_plan_info_enriches_qwen4_context():
    from superqode.providers.live_models import _model_studio_info

    info = _model_studio_info("alibaba-token-plan", "qwen4-max")
    assert info.context_window == 1_000_000
    assert info.max_output == 131_072


def test_pipy_resolves_model_studio_and_token_plan_reasoning():
    from superqode.pipy.ai.models import resolve_model

    for provider in ("alibaba-token-plan", "qwen-intl", "qwen-cn"):
        resolved = resolve_model("qwen4-max", provider=provider)
        assert resolved.supports_reasoning is True
        assert resolved.context_window == 1_000_000
        assert resolved.api == "openai-completions"


def test_local_auth_base_url_used_by_resolve_base_url(tmp_path, monkeypatch):
    from superqode.auth import ApiAuth, LocalAuthStorage
    from superqode.providers.dynamic import resolve_base_url
    from superqode.providers.registry import PROVIDERS

    monkeypatch.delenv("ALIBABA_TOKEN_PLAN_API_BASE", raising=False)
    storage = LocalAuthStorage(filepath=tmp_path / "auth.json")
    storage.set("alibaba-token-plan", ApiAuth(key="sk-sp-demo", base_url=TOKEN_PLAN_CN_BASE))
    monkeypatch.setattr("superqode.auth.get", storage.get)
    assert resolve_base_url(PROVIDERS["alibaba-token-plan"]) == TOKEN_PLAN_CN_BASE


def test_qwen4_and_token_plan_routes_and_cloud_ds4_policy():
    from superqode.harness.model_policy import resolve_harness_model_policy
    from superqode.harness.model_routes import model_policy_for_route
    from superqode.harness.templates import get_harness_template

    studio = model_policy_for_route("qwen4")
    assert studio.primary == "qwen-intl/qwen4-max"
    assert studio.context_window == 1_000_000

    plan = model_policy_for_route("alibaba-token-plan")
    assert plan.primary == "alibaba-token-plan/qwen4-max"
    assert plan.context_window == 1_000_000

    coding = get_harness_template("coding")
    cloud_ds4 = resolve_harness_model_policy(
        coding, provider="qwen-intl", model="deepseek-v4.1-flash"
    )
    assert cloud_ds4.profile == "coding"
    assert cloud_ds4.parallel_tools is True


def test_factory_model_setup_blocks_token_plan_with_clear_guidance(tmp_path):
    from superqode.factory.model_setup import inspect_models

    result = inspect_models(
        tmp_path,
        yaml_text="default_route: best\n",
        drafting_model="alibaba-token-plan/qwen4-max",
        allow_cloud=True,
    )
    assert result["drafting"]["eligible"] is False
    assert "interactive coding" in result["drafting"]["message"]
    assert "qwen-intl" in result["drafting"]["message"]


def test_compaction_allowed_on_token_plan_and_base_url_not_stripped():
    from superqode.desktop_service.worker import _NONINTERACTIVE_JOBS
    from superqode.desktop_service.environment import job_environment

    assert "compaction" not in _NONINTERACTIVE_JOBS
    env = job_environment(
        {"ALIBABA_TOKEN_PLAN_API_BASE": TOKEN_PLAN_CN_BASE, "PATH": "/usr/bin"},
        {},
        allowed={"ALIBABA_TOKEN_PLAN_API_KEY", "ALIBABA_TOKEN_PLAN_API_BASE"},
    )
    assert env["ALIBABA_TOKEN_PLAN_API_BASE"] == TOKEN_PLAN_CN_BASE


def test_qwen4_35b_uses_published_limits_and_respects_short_requests():
    model = "qwen4-35b-a3b"
    info = get_model_info("qwen-intl", model)
    assert info.context_window == 1_000_000
    assert info.name == "Qwen4-35B-A3B"
    assert thinking_options(model, "off") == {"enable_thinking": False}
    assert thinking_options(model, "high") == {"enable_thinking": True, "reasoning_effort": "high"}
    assert output_limit(model, True, 4096) is None


@pytest.mark.parametrize("provider", ["openai", "qwen-intl", "qwen-cn", "ollama"])
def test_qwen4_local_pack_only_applies_automatically_to_local_routes(provider):
    from dataclasses import replace
    from superqode.harness.model_policy import resolve_harness_model_policy
    from superqode.harness.templates import workbench_template

    spec = workbench_template()
    policy = resolve_harness_model_policy(spec, provider=provider, model="qwen4-35b-a3b")
    assert policy.parallel_tools is (provider != "ollama")
    assert policy.tool_profile == ("ds4" if provider == "ollama" else "coding")
    explicit = replace(spec, model_policy=replace(spec.model_policy, pack="qwen4"))
    assert not resolve_harness_model_policy(
        explicit, provider=provider, model="qwen4-35b-a3b"
    ).parallel_tools
