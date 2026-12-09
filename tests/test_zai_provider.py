"""First-party Z.AI general-API provider coverage."""

from __future__ import annotations

import os

import pytest
from click.testing import CliRunner

from superqode.commands.connect import connect
from superqode.providers.catalog import filter_models, render_models_table
from superqode.providers.gateway.base import Message, ToolDefinition
from superqode.providers.gateway.litellm_gateway import LiteLLMGateway
from superqode.providers.models import get_model_info
from superqode.providers.registry import PROVIDERS


def test_zai_registry_uses_general_api_only():
    provider = PROVIDERS["zai"]

    assert provider.dynamic is True
    assert provider.litellm_prefix == "openai/"
    assert provider.env_vars == ["ZAI_API_KEY"]
    assert provider.default_base_url == "https://api.z.ai/api/paas/v4"
    assert "/coding/" not in provider.default_base_url
    assert "glm-5.2" in provider.example_models


def test_zai_glm52_model_metadata_does_not_claim_unknown_price_is_free():
    model = get_model_info("zai", "glm-5.2")

    assert model is not None
    assert model.context_window == 1_000_000
    assert model.max_output == 131_072
    assert model.pricing_known is False
    assert model.price_display == "Unknown"
    assert model.supports_tools is True
    assert model.supports_reasoning is True
    assert filter_models([model], free=True) == []
    assert "?/?" in render_models_table([model])


def test_zai_reasoning_mapping():
    gateway = LiteLLMGateway()

    assert gateway._resolve_reasoning_effort("zai", "glm-5.2", "max") == {
        "extra_body": {"thinking": {"type": "enabled"}},
        "reasoning_effort": "max",
    }
    assert gateway._resolve_reasoning_effort("zai", "glm-5.2", "off") == {
        "extra_body": {"thinking": {"type": "disabled"}},
        "reasoning_effort": "none",
    }
    assert gateway._resolve_reasoning_effort("zai", "glm-5.1", "high") == {
        "extra_body": {"thinking": {"type": "enabled"}}
    }


def test_zai_stream_tool_shaping_preserves_thinking_config():
    request = {"extra_body": {"thinking": {"type": "enabled"}}}

    LiteLLMGateway._apply_zai_stream_shaping("zai", request, has_tools=True)

    assert request["extra_body"] == {
        "thinking": {"type": "enabled"},
        "tool_stream": True,
    }


@pytest.mark.asyncio
async def test_zai_request_routes_to_general_openai_compatible_api(monkeypatch):
    gateway = LiteLLMGateway()
    captured: dict = {}

    class Choice:
        finish_reason = "stop"

        class message:
            role = "assistant"
            content = "ok"
            reasoning_content = "checked the repository"
            tool_calls = None

    class Response:
        choices = [Choice()]
        model = "glm-5.2"
        usage = type("Usage", (), {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})()
        _hidden_params = {}

    class FakeLiteLLM:
        AuthenticationError = type("AuthenticationError", (Exception,), {})
        RateLimitError = type("RateLimitError", (Exception,), {})
        NotFoundError = type("NotFoundError", (Exception,), {})
        BadRequestError = type("BadRequestError", (Exception,), {})

        async def acompletion(self, **kwargs):
            captured.update(kwargs)
            return Response()

    monkeypatch.setenv("ZAI_API_KEY", "zai-test-key")
    monkeypatch.delenv("ZAI_API_BASE", raising=False)
    monkeypatch.setattr(gateway, "_get_litellm", lambda: FakeLiteLLM())

    response = await gateway.chat_completion(
        messages=[Message(role="user", content="inspect this project")],
        model="glm-5.2",
        provider="zai",
        reasoning_effort="max",
        tools=[
            ToolDefinition(
                name="read_file",
                description="Read a file",
                parameters={"type": "object", "properties": {}},
            )
        ],
    )

    assert captured["model"] == "openai/glm-5.2"
    assert captured["api_base"] == "https://api.z.ai/api/paas/v4"
    assert captured["api_key"] == "zai-test-key"
    assert captured["extra_body"] == {"thinking": {"type": "enabled"}}
    assert captured["reasoning_effort"] == "max"
    assert captured["tools"][0]["function"]["name"] == "read_file"
    assert response.thinking_content == "checked the repository"


def test_connect_zai_cli_routes_to_provider(monkeypatch):
    captured = {}

    def fake_connect_provider(provider, model=None):
        captured.update(provider=provider, model=model)
        return 0

    monkeypatch.setattr(
        "superqode.commands.providers.connect_provider",
        fake_connect_provider,
    )

    result = CliRunner().invoke(connect, ["zai", "glm-5.2"])

    assert result.exit_code == 0
    assert captured == {"provider": "zai", "model": "glm-5.2"}


def test_zai_glm53_flash_metadata_and_forced_preserved_thinking():
    flash = get_model_info("zai", "glm-5.3-flash")
    assert flash is not None
    assert flash.context_window == 1_000_000
    assert flash.max_output == 131_072
    assert flash.supports_vision is True
    assert flash.supports_tools is True
    assert flash.supports_reasoning is True
    assert flash.input_price == 0.15
    assert flash.output_price == 0.50

    gateway = LiteLLMGateway()
    assert gateway._resolve_reasoning_effort("zai", "glm-5.3", "off") == {
        "extra_body": {"thinking": {"type": "enabled", "clear_thinking": False}},
        "reasoning_effort": "low",
    }
    assert gateway._resolve_reasoning_effort("zai", "glm-5.3-flash", "medium") == {
        "extra_body": {"thinking": {"type": "enabled", "clear_thinking": False}},
        "reasoning_effort": "high",
    }
    assert gateway._resolve_reasoning_effort("zai", "glm-5.3", "max") == {
        "extra_body": {"thinking": {"type": "enabled", "clear_thinking": False}},
        "reasoning_effort": "max",
    }

    # Even without explicit reasoning_effort, GLM-5.3 gets preserved thinking.
    req: dict = {}
    LiteLLMGateway._apply_zai_request_shaping("zai", "glm-5.3-flash", req)
    assert req["extra_body"] == {"thinking": {"type": "enabled", "clear_thinking": False}}


def test_zai_general_endpoint_validation_and_error_guidance():
    from superqode.providers.zai import (
        ZAI_CN_BASE,
        ZAI_INTL_BASE,
        explain_zai_failure,
        validate_general_endpoint,
    )

    assert validate_general_endpoint(ZAI_INTL_BASE) == ZAI_INTL_BASE
    assert validate_general_endpoint(ZAI_CN_BASE) == ZAI_CN_BASE
    assert (
        validate_general_endpoint("https://proxy.corp.example/v4")
        == "https://proxy.corp.example/v4"
    )

    with pytest.raises(ValueError, match="restricted"):
        validate_general_endpoint("https://api.z.ai/api/coding/paas/v4")
    with pytest.raises(ValueError, match="restricted"):
        validate_general_endpoint("https://open.bigmodel.cn/api/coding/paas/v4")
    with pytest.raises(ValueError, match="restricted"):
        validate_general_endpoint("https://api.z.ai/api/anthropic")

    coding_msg = explain_zai_failure(
        "zai", "401 Unauthorized", "https://api.z.ai/api/coding/paas/v4"
    )
    assert coding_msg is not None and "General API endpoint" in coding_msg

    auth_msg = explain_zai_failure("zai", "401 Invalid API key", ZAI_INTL_BASE)
    assert auth_msg is not None and "open.bigmodel.cn" in auth_msg

    bal_msg = explain_zai_failure("zai", "Error code 1113: insufficient balance", ZAI_INTL_BASE)
    assert bal_msg is not None and "/api/paas/v4" in bal_msg


def test_zai_auth_login_supports_regions_and_blocks_coding_plan_url(monkeypatch, tmp_path):
    import superqode.auth as auth_mod
    from superqode.commands import auth as auth_cmd_mod
    from superqode.providers.zai import ZAI_CN_BASE

    monkeypatch.setattr(auth_mod, "_storage", None, raising=False)
    monkeypatch.setattr(
        auth_mod.LocalAuthStorage, "DEFAULT_PATH", tmp_path / ".superqode" / "auth.json"
    )
    answers = iter(["zai-cn-key", "coding-key"])
    monkeypatch.setattr(auth_cmd_mod.Prompt, "ask", lambda *a, **kw: next(answers))
    monkeypatch.setattr(auth_cmd_mod.Confirm, "ask", lambda *a, **kw: True)
    runner = CliRunner()

    ok = runner.invoke(auth_cmd_mod.auth, ["login", "zai", "--region", "cn"])
    assert ok.exit_code == 0, ok.output
    stored = auth_mod.get("zai")
    assert stored is not None
    assert stored.key == "zai-cn-key"
    assert stored.base_url == ZAI_CN_BASE

    blocked = runner.invoke(
        auth_cmd_mod.auth,
        ["login", "zai", "--endpoint", "https://api.z.ai/api/coding/paas/v4"],
    )
    assert "restricted" in blocked.output
    # Existing valid credential must remain intact.
    assert auth_mod.get("zai").base_url == ZAI_CN_BASE


def test_zai_glm53_route_and_pipy_reasoning():
    from superqode.harness.model_routes import model_policy_for_route
    from superqode.pipy.ai.models import _PROVIDER_APIS, _REASONING_PROVIDERS

    policy = model_policy_for_route("glm53")
    assert policy.primary == "zai/glm-5.3"
    assert "zai/glm-5.3-flash" in policy.fallbacks
    assert policy.context_window == 1_000_000
    assert "zai" in _REASONING_PROVIDERS
    assert _PROVIDER_APIS["zai"] == "openai-completions"


def test_check_zai_connection_success_and_error_diagnostics(monkeypatch):
    import httpx
    from superqode.providers.zai import ZAI_CN_BASE, ZAI_INTL_BASE, check_zai_connection

    # Coding Plan URL is rejected before any network call.
    blocked = check_zai_connection("secret-key", "https://api.z.ai/api/coding/paas/v4")
    assert blocked["ready"] is False
    assert blocked["state"] == "invalid-endpoint"
    assert "restricted" in blocked["message"]

    # Missing key fails cleanly.
    missing = check_zai_connection("", ZAI_INTL_BASE)
    assert missing["ready"] is False
    assert missing["state"] == "missing-credential"

    class _FakeClient:
        def __init__(self, response):
            self._response = response

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, headers=None):
            self.last_url = url
            self.last_headers = headers
            return self._response

    ok_resp = httpx.Response(
        200,
        json={"data": [{"id": "glm-5.3"}, {"id": "glm-5.3-flash"}]},
        request=httpx.Request("GET", f"{ZAI_INTL_BASE}/models"),
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: _FakeClient(ok_resp))
    ok = check_zai_connection("zai-demo-key", ZAI_INTL_BASE)
    assert ok["ready"] is True
    assert ok["has_glm53"] is True
    assert ok["models_count"] == 2
    assert "GLM-5.3 ready" in ok["message"]

    balance_resp = httpx.Response(
        400,
        json={"error": {"code": "1113", "message": "Insufficient balance"}},
        request=httpx.Request("GET", f"{ZAI_CN_BASE}/models"),
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: _FakeClient(balance_resp))
    err = check_zai_connection("zai-demo-key", ZAI_CN_BASE)
    assert err["ready"] is False
    assert "insufficient balance" in err["message"].lower()
    assert "zai-demo-key" not in err["message"]


@pytest.mark.asyncio
async def test_zai_dual_model_utility_routing_prefers_flash_with_fallback(monkeypatch):
    from types import SimpleNamespace
    from superqode.agent.utility_model import fast_utility_model, utility_completion

    monkeypatch.delenv("SUPERQODE_UTILITY_PROVIDER", raising=False)
    assert fast_utility_model("zai", "glm-5.3") == "glm-5.3-flash"
    assert fast_utility_model("zai", "glm-5.3-flash") is None
    assert fast_utility_model("openai", "gpt-5") is None

    calls: list[tuple[str, str]] = []

    class _FakeGateway:
        async def chat_completion(self, *, provider, model, **kwargs):
            calls.append((provider, model))
            return SimpleNamespace(content="fast-summary")

    result = await utility_completion(_FakeGateway(), "zai", "glm-5.3", "sys", "usr")
    assert result == "fast-summary"
    assert calls == [("zai", "glm-5.3-flash")]

    # Falls back to primary glm-5.3 when flash fails.
    fallback_calls: list[tuple[str, str]] = []

    class _FlakyFlashGateway:
        async def chat_completion(self, *, provider, model, **kwargs):
            fallback_calls.append((provider, model))
            if model == "glm-5.3-flash":
                raise RuntimeError("flash unavailable")
            return SimpleNamespace(content="primary-summary")

    fallback = await utility_completion(_FlakyFlashGateway(), "zai", "glm-5.3", "sys", "usr")
    assert fallback == "primary-summary"
    assert fallback_calls == [("zai", "glm-5.3-flash"), ("zai", "glm-5.3")]


def test_cached_token_telemetry_end_to_end():
    from superqode.desktop_service.run_stats import UsageCollector, normalize_usage
    from superqode.providers.gateway.litellm_gateway import _extract_cached_tokens

    assert _extract_cached_tokens({"prompt_tokens_details": {"cached_tokens": 9600}}) == 9600
    assert _extract_cached_tokens({"cache_read_input_tokens": 4200}) == 4200
    assert _extract_cached_tokens({"prompt_tokens": 1000}) == 0

    normalized = normalize_usage(
        {
            "prompt_tokens": 12000,
            "completion_tokens": 800,
            "prompt_tokens_details": {"cached_tokens": 9600},
        }
    )
    assert normalized["tokens_in"] == 12000
    assert normalized["tokens_out"] == 800
    assert normalized["tokens_cached"] == 9600

    collector = UsageCollector()
    collector.observe(
        {
            "type": "harness_event",
            "data": {
                "event": "model_result",
                "payload": {"usage": {"tokens_in": 5000, "tokens_out": 200, "tokens_cached": 3000}},
            },
        }
    )
    collector.observe(
        {
            "type": "harness_event",
            "data": {
                "event": "model_result",
                "payload": {"usage": {"tokens_in": 6000, "tokens_out": 300, "tokens_cached": 5000}},
            },
        }
    )
    summary = collector.result({})
    assert summary["tokens_in"] == 11000
    assert summary["tokens_out"] == 500
    assert summary["tokens_cached"] == 8000


def test_zai_web_search_settings_options_and_region_forwarding(tmp_path, monkeypatch):
    from superqode.desktop_service import web_search as desktop_web_search
    from superqode.desktop_service.service import DesktopService
    from superqode.providers.zai import ZAI_CN_BASE
    from superqode.tools.web_search.zai import ZaiSearchProvider

    service = DesktopService(tmp_path / "state.db")
    try:
        # Set China Mainland endpoint via providers.endpoint.set and Z.AI options.
        service.dispatch(
            "providers.endpoint.set",
            {"provider": "zai", "endpoint": ZAI_CN_BASE},
        )
        updated = service.dispatch(
            "connect.websearch.zai_options",
            {"recency": "oneWeek", "content_size": "medium"},
        )
        assert updated["zai_options"]["recency"] == "oneWeek"
        assert updated["zai_options"]["content_size"] == "medium"
        assert updated["zai_options"]["endpoint"] == ZAI_CN_BASE
        assert "China Mainland" in updated["zai_options"]["region"]

        env = desktop_web_search.job_environment(service)
        assert env["ZAI_API_BASE"] == ZAI_CN_BASE
        assert env["SUPERQODE_ZAI_SEARCH_RECENCY"] == "oneWeek"
        assert env["SUPERQODE_ZAI_SEARCH_CONTENT_SIZE"] == "medium"

        # Request body honors configured recency and content_size when no tool override is passed.
        monkeypatch.setenv("SUPERQODE_ZAI_SEARCH_RECENCY", "oneWeek")
        monkeypatch.setenv("SUPERQODE_ZAI_SEARCH_CONTENT_SIZE", "medium")
        body = ZaiSearchProvider().request_body("glm 5.3 release", 5, "auto")
        assert body["search_recency_filter"] == "oneWeek"
        assert body["content_size"] == "medium"
    finally:
        service.close()


_LIVE_ZAI = os.environ.get("SUPERQODE_LIVE_ZAI") == "1" and bool(os.environ.get("ZAI_API_KEY"))


@pytest.mark.skipif(
    not _LIVE_ZAI,
    reason="set SUPERQODE_LIVE_ZAI=1 and ZAI_API_KEY to run the paid live smoke test",
)
@pytest.mark.asyncio
async def test_zai_live_general_api_smoke():
    """Opt-in paid smoke test; never uses the restricted Coding Plan endpoint."""
    gateway = LiteLLMGateway(timeout=60)

    response = await gateway.chat_completion(
        messages=[Message(role="user", content="Reply with exactly: ok")],
        model=os.environ.get("SUPERQODE_LIVE_ZAI_MODEL", "glm-5.2"),
        provider="zai",
        max_tokens=16,
        reasoning_effort="off",
    )

    assert response.content.strip()
    assert response.provider == "zai"
