"""Amazon Bedrock OpenAI-compatible (``amazon``) Ergo integration tests."""

import json
from types import SimpleNamespace

import httpx
import pytest

from superqode.providers.amazon import (
    ERGO_MIN_COMPLETION_TOKENS,
    bedrock_openai_base_url,
    is_amazon_ergo,
    price_usage,
    shape_request,
)
from superqode.providers.dynamic import resolve_base_url, resolve_provider_def
from superqode.providers.gateway.base import Message
from superqode.providers.gateway.litellm_gateway import LiteLLMGateway


def test_is_amazon_ergo_matches_bedrock_profiles():
    assert is_amazon_ergo("global.amazon.ergo-1.0") is True
    assert is_amazon_ergo("us.amazon.ergo-1.0") is True
    assert is_amazon_ergo("amazon.ergo-1.0") is True
    assert is_amazon_ergo("openai/global.amazon.ergo-1.0") is True
    assert is_amazon_ergo("amazon.nova-pro-v1:0") is False


def test_resolve_base_url_honors_aws_region_and_amazon_base_url(monkeypatch):
    monkeypatch.delenv("AMAZON_BASE_URL", raising=False)
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    definition = resolve_provider_def("amazon")
    assert definition is not None
    assert (
        resolve_base_url(definition) == "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1"
    )

    monkeypatch.setenv("AWS_REGION", "us-west-2")
    assert (
        resolve_base_url(definition) == "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1"
    )

    monkeypatch.setenv("AMAZON_BASE_URL", "https://custom.bedrock.example/openai/v1")
    assert resolve_base_url(definition) == "https://custom.bedrock.example/openai/v1"

    # Malformed region strings fall back safely to the default URL.
    monkeypatch.delenv("AMAZON_BASE_URL", raising=False)
    monkeypatch.setenv("AWS_REGION", "not a region/../../bad")
    assert bedrock_openai_base_url("https://default/v1") == "https://default/v1"


def test_shape_request_preserves_reasoning_effort_and_output_floor():
    body = {"max_tokens": 5, "reasoning_effort": "high", "stream": True}
    shape_request(body, "global.amazon.ergo-1.0", "high")
    assert "reasoning_effort" not in body
    assert body["extra_body"]["reasoning_effort"] == "high"
    assert body["max_tokens"] == ERGO_MIN_COMPLETION_TOKENS
    assert body["stream_options"]["include_usage"] is True

    quiet = {"max_tokens": 80, "reasoning_effort": "none"}
    shape_request(quiet, "global.amazon.ergo-1.0", "off")
    assert quiet["extra_body"]["reasoning_effort"] == "none"
    assert quiet["max_tokens"] == 80


def test_price_usage_computes_catalog_cost_for_amazon_ergo():
    usage = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=500_000)
    cost = price_usage("global.amazon.ergo-1.0", usage)
    assert cost is not None
    assert cost.input_cost == pytest.approx(1.0)
    assert cost.output_cost == pytest.approx(1.5)
    assert cost.total_cost == pytest.approx(2.5)


def test_pipy_resolves_amazon_ergo_with_reasoning_and_1m_context():
    from superqode.pipy.ai.models import resolve_model

    model = resolve_model("global.amazon.ergo-1.0", provider="amazon")
    assert model.supports_reasoning is True
    assert model.api == "openai-completions"
    assert model.context_window == 1_048_576


def test_connection_check_gives_amazon_ergo_room_to_reason(monkeypatch):
    from superqode.providers.manager import ProviderManager

    captured = {}

    class FakeLiteLLM:
        @staticmethod
        def completion(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])

    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "bedrock-key")
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setattr("superqode.providers.manager._safe_import_litellm", lambda: FakeLiteLLM)
    manager = ProviderManager()
    assert (
        manager.chat_completion(
            "amazon",
            "global.amazon.ergo-1.0",
            [{"role": "user", "content": "Say ok"}],
            max_tokens=5,
        )
        == "ok"
    )
    assert captured["max_tokens"] == ERGO_MIN_COMPLETION_TOKENS
    assert captured["api_base"] == "https://bedrock-runtime.eu-west-1.amazonaws.com/openai/v1"


@pytest.mark.asyncio
async def test_gateway_amazon_ergo_wire_payload_and_cost(monkeypatch):
    import litellm

    captured = []

    async def handler(request: httpx.Request):
        captured.append((str(request.url), json.loads(request.content.decode())))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-amz-1",
                "object": "chat.completion",
                "created": 1700000000,
                "model": "global.amazon.ergo-1.0",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1000,
                    "completion_tokens": 200,
                    "total_tokens": 1200,
                },
            },
        )

    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "bedrock-key")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.delenv("AMAZON_BASE_URL", raising=False)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    previous = getattr(litellm, "aclient_session", None)
    litellm.aclient_session = client
    try:
        gw = LiteLLMGateway(track_costs=True)
        resp = await gw.chat_completion(
            messages=[
                Message(role="system", content="Be concise."),
                Message(role="user", content="hi"),
            ],
            model="global.amazon.ergo-1.0",
            provider="amazon",
            max_tokens=5,
            reasoning_effort="high",
        )
        url, body = captured[0]
        assert url == "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1/chat/completions"
        assert body["max_tokens"] == ERGO_MIN_COMPLETION_TOKENS
        assert body["reasoning_effort"] == "high"
        assert body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
        assert resp.cost is not None
        assert resp.cost.total_cost == pytest.approx((1000 * 1.0 + 200 * 3.0) / 1_000_000)

        await gw.chat_completion(
            messages=[Message(role="user", content="hi")],
            model="global.amazon.ergo-1.0",
            provider="amazon",
            max_tokens=80,
            reasoning_effort="off",
        )
        _, body_off = captured[1]
        assert body_off["reasoning_effort"] == "none"
        assert body_off["max_tokens"] == 80
    finally:
        litellm.aclient_session = previous
        await client.aclose()
