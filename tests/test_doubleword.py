"""Doubleword tariffs, Ergo context, explicit cache, and the factory async tier."""

from types import SimpleNamespace

import pytest

from superqode.providers.doubleword import (
    ERGO_MIN_COMPLETION_TOKENS,
    FLEX_MIN_TIMEOUT_SECONDS,
    async_tier,
    clear_tariff_cache,
    explicit_cache_ready,
    load_prices,
    parse_pricing_payload,
    price_usage,
    shape_request,
)
from superqode.providers.models import get_model_info

ERGO_PAYLOAD = {
    "data": [
        {
            "id": "Amazon-FMR/Ergo",
            "tariffs": [
                {
                    "name": "Realtime",
                    "input_price_per_token": "0.00000100",
                    "output_price_per_token": "0.00000300",
                    "api_key_purpose": "realtime",
                    "is_active": True,
                },
                {
                    "name": "1h",
                    "input_price_per_token": "0.00000075",
                    "output_price_per_token": "0.00000225",
                    "api_key_purpose": "batch",
                    "completion_window": "1h",
                    "is_active": True,
                },
            ],
            "cache_pricing": {
                "enabled": True,
                "write_multiplier_5m": "1.2500",
                "write_multiplier_1h": "2.0000",
                "read_multiplier": "0.3000",
                "min_prefix_tokens": 1024,
            },
        },
        {
            "id": "lightonai/LightOnOCR-2-1B-bbox-soup",
            "tariffs": [
                {
                    "name": "1h",
                    "input_price_per_token": "0.00000008",
                    "output_price_per_token": "0.00000008",
                    "api_key_purpose": "batch",
                    "completion_window": "1h",
                    "is_active": True,
                }
            ],
            "cache_pricing": {"enabled": False},
        },
    ]
}


@pytest.fixture(autouse=True)
def _clear_tariffs(monkeypatch):
    clear_tariff_cache()
    monkeypatch.delenv("SUPERQODE_DOUBLEWORD_TIER", raising=False)
    monkeypatch.delenv("SUPERQODE_DOUBLEWORD_CACHE", raising=False)
    yield
    clear_tariff_cache()


def test_pricing_payload_splits_realtime_and_async_and_skips_ocr():
    parsed = parse_pricing_payload(ERGO_PAYLOAD)
    ergo = parsed["Amazon-FMR/Ergo"]
    assert ergo.realtime.input_per_million == pytest.approx(1.0)
    assert ergo.realtime.output_per_million == pytest.approx(3.0)
    assert ergo.realtime.cache_read_per_million == pytest.approx(0.30)
    assert ergo.realtime.cache_write_per_million == pytest.approx(1.25)
    assert ergo.realtime.cache_write_5m_per_million == pytest.approx(1.25)
    assert ergo.realtime.cache_write_1h_per_million == pytest.approx(2.0)
    assert ergo.realtime.explicit_cache is True
    assert ergo.flex.input_per_million == pytest.approx(0.75)
    assert ergo.flex.output_per_million == pytest.approx(2.25)
    ocr = parsed["lightonai/LightOnOCR-2-1B-bbox-soup"]
    assert ocr.realtime is None
    assert ocr.flex is not None


def test_usage_cost_separates_fresh_cache_read_and_cache_write(monkeypatch):
    monkeypatch.setattr(
        "superqode.providers.doubleword._fetch_pricing",
        lambda *_args, **_kwargs: parse_pricing_payload(ERGO_PAYLOAD),
    )
    load_prices("dw-key", "https://api.doubleword.ai/v1")
    usage = SimpleNamespace(
        prompt_tokens=3000,
        completion_tokens=100,
        cache_read_input_tokens=2000,
        cache_creation_input_tokens=500,
    )
    cost = price_usage("Amazon-FMR/Ergo", usage)
    # Default 5m mode: 500 fresh at $1, 2000 reads at $0.30, 500 writes at $1.25, 100 output at $3.
    assert cost.total_cost == pytest.approx(
        (500 * 1 + 2000 * 0.30 + 500 * 1.25 + 100 * 3) / 1_000_000
    )
    monkeypatch.setenv("SUPERQODE_DOUBLEWORD_CACHE", "1h")
    cost_1h = price_usage("Amazon-FMR/Ergo", usage)
    assert cost_1h.total_cost == pytest.approx(
        (500 * 1 + 2000 * 0.30 + 500 * 2.0 + 100 * 3) / 1_000_000
    )


def test_factory_tier_uses_the_async_price(monkeypatch):
    monkeypatch.setattr(
        "superqode.providers.doubleword._fetch_pricing",
        lambda *_args, **_kwargs: parse_pricing_payload(ERGO_PAYLOAD),
    )
    load_prices("dw-key", "https://api.doubleword.ai/v1")
    usage = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=0)
    with async_tier():
        assert price_usage("Amazon-FMR/Ergo", usage).input_cost == pytest.approx(0.75)
    assert price_usage("Amazon-FMR/Ergo", usage).input_cost == pytest.approx(1.0)


def test_realtime_override_wins_inside_a_factory_block(monkeypatch):
    monkeypatch.setenv("SUPERQODE_DOUBLEWORD_TIER", "realtime")
    body = {}
    with async_tier():
        shape_request(body, "Amazon-FMR/Ergo", None)
    assert "service_tier" not in (body.get("extra_body") or {})


def test_shape_request_sets_flex_output_floor_and_stream_usage():
    body = {"max_tokens": 80, "stream": True}
    with async_tier():
        shape_request(body, "Amazon-FMR/Ergo", "high")
    assert body["extra_body"]["service_tier"] == "flex"
    assert body["max_tokens"] == ERGO_MIN_COMPLETION_TOKENS
    assert body["stream_options"]["include_usage"] is True
    quiet = {"max_tokens": 80}
    shape_request(quiet, "Amazon-FMR/Ergo", "none")
    assert quiet["max_tokens"] == 80


def test_reasoning_effort_survives_litellm_drop_params():
    body = {"reasoning_effort": "none", "max_tokens": 80}
    shape_request(body, "Amazon-FMR/Ergo", "off")
    assert "reasoning_effort" not in body
    assert body["extra_body"]["reasoning_effort"] == "none"
    assert body["max_tokens"] == 80


def test_flex_waits_long_enough_for_the_first_token():
    body = {"timeout": 60}
    with async_tier():
        shape_request(body, "Amazon-FMR/Ergo", None)
    assert body["timeout"] == FLEX_MIN_TIMEOUT_SECONDS
    longer = {"timeout": 900}
    with async_tier():
        shape_request(longer, "Amazon-FMR/Ergo", None)
    assert longer["timeout"] == 900
    realtime = {"timeout": 60}
    shape_request(realtime, "Amazon-FMR/Ergo", None)
    assert realtime["timeout"] == 60


def test_explicit_cache_needs_a_long_prefix(monkeypatch):
    monkeypatch.setattr(
        "superqode.providers.doubleword._fetch_pricing",
        lambda *_args, **_kwargs: parse_pricing_payload(ERGO_PAYLOAD),
    )
    load_prices("dw-key", "https://api.doubleword.ai/v1")
    short = [{"role": "system", "content": "be brief"}]
    long = [
        {"role": "system", "content": "x" * 5000},
        {"role": "user", "content": "run tests"},
    ]
    assert explicit_cache_ready("Amazon-FMR/Ergo", short) is False
    assert explicit_cache_ready("Amazon-FMR/Ergo", long) is True
    from superqode.providers.gateway.litellm_gateway import LiteLLMGateway

    gateway = LiteLLMGateway()
    marked = gateway._apply_prompt_caching(long, "doubleword", "Amazon-FMR/Ergo")
    # Default 5m TTL, system prefix only (no write tax on the changing user/tool tail).
    assert marked[0]["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": "5m"}
    assert marked[1] == {"role": "user", "content": "run tests"}
    unmarked = gateway._apply_prompt_caching(short, "doubleword", "Amazon-FMR/Ergo")
    assert unmarked == short
    # 1h opt-in and implicit opt-out.
    monkeypatch.setenv("SUPERQODE_DOUBLEWORD_CACHE", "1h")
    marked_1h = gateway._apply_prompt_caching(long, "doubleword", "Amazon-FMR/Ergo")
    assert marked_1h[0]["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    monkeypatch.setenv("SUPERQODE_DOUBLEWORD_CACHE", "implicit")
    assert gateway._apply_prompt_caching(long, "doubleword", "Amazon-FMR/Ergo") == long


def test_ergo_context_survives_a_short_catalog_row():
    info = get_model_info("doubleword", "Amazon-FMR/Ergo")
    assert info.context_window == 1_000_000
    assert info.input_price == pytest.approx(1.0)
    assert info.output_price == pytest.approx(3.0)


def test_live_tariff_replaces_the_fallback_price(monkeypatch):
    monkeypatch.setattr(
        "superqode.providers.doubleword._fetch_pricing",
        lambda *_args, **_kwargs: parse_pricing_payload(ERGO_PAYLOAD),
    )
    load_prices("dw-key", "https://api.doubleword.ai/v1")
    info = get_model_info("doubleword", "Amazon-FMR/Ergo")
    assert info.input_price == pytest.approx(1.0)
    assert info.cached_input_price == pytest.approx(0.30)
    assert info.context_window == 1_000_000


def test_chat_catalog_drops_ocr_and_models_without_realtime(monkeypatch):
    from superqode.desktop_service import connections

    def live(provider_id, base_url, api_key, timeout=8.0, block=True, force=False):
        assert provider_id == "doubleword"
        assert api_key == "dw-key"
        assert timeout == 15.0
        assert block is True
        assert force is False
        del base_url
        return ["Amazon-FMR/Ergo"]

    monkeypatch.setattr(connections, "cached_chat_ids", live)
    monkeypatch.setattr(
        connections,
        "non_realtime_ids",
        lambda *_args, **_kwargs: {"lightonai/LightOnOCR-2-1B-bbox-soup"},
    )
    monkeypatch.setattr(
        connections,
        "catalog_examples",
        lambda _provider: [
            ("moonshotai/Kimi-K3.1-Pro", "Kimi"),
            ("lightonai/LightOnOCR-2-1B-bbox-soup", "OCR"),
            ("Qwen/Qwen3-Embedding-8B", "embed"),
        ],
    )
    listed = connections.connection_catalog("doubleword", "dw-key", refresh=True)
    assert listed["example_models"] == ["Amazon-FMR/Ergo", "moonshotai/Kimi-K3.1-Pro"]


def _invoke_models(*args):
    from click.testing import CliRunner

    from superqode.commands.providers import providers

    return CliRunner().invoke(providers, ["models", "doubleword", *args])


def test_providers_models_matches_the_connect_picker_with_live_prices(monkeypatch, tmp_path):
    import json

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("DOUBLEWORD_API_KEY", "dw-test-key")
    clear_tariff_cache()
    live = parse_pricing_payload(ERGO_PAYLOAD)
    monkeypatch.setattr(
        "superqode.providers.doubleword._fetch_pricing", lambda *_args, **_kwargs: live
    )
    try:
        text = _invoke_models()
        data = json.loads(_invoke_models("--json").output)
    finally:
        clear_tariff_cache()
    assert text.exit_code == 0
    lines = text.output.splitlines()
    assert lines[0] == "Doubleword (doubleword)"
    assert lines[1].split()[0] == "Amazon-FMR/Ergo"
    assert "(Amazon Ergo)" in lines[1]
    assert "realtime $1/$3" in lines[1]
    assert "flex $0.75/$2.25" in lines[1]
    assert "dw-test-key" not in text.output
    assert data["models"][0] == "Amazon-FMR/Ergo"
    assert data["labels"]["Amazon-FMR/Ergo"] == "Amazon Ergo"
    assert data["live"] is True
    assert data["prices_usd_per_million_tokens"]["Amazon-FMR/Ergo"] == {
        "realtime": {"input": 1.0, "output": 3.0},
        "flex": {"input": 0.75, "output": 2.25},
    }


def test_providers_models_without_a_key_keeps_the_pinned_catalog(monkeypatch, tmp_path):
    import json

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("DOUBLEWORD_API_KEY", raising=False)
    clear_tariff_cache()
    text = _invoke_models()
    data = json.loads(_invoke_models("--json").output)
    assert text.exit_code == 0
    lines = text.output.splitlines()
    assert lines[1].split()[0] == "Amazon-FMR/Ergo"
    assert "(Amazon Ergo)" in lines[1]
    assert "$" not in text.output
    assert "live" not in data
    assert "prices_usd_per_million_tokens" not in data


def test_providers_models_other_hosts_are_unchanged():
    from click.testing import CliRunner

    from superqode.commands.providers import providers

    result = CliRunner().invoke(providers, ["models", "openrouter"])
    assert result.exit_code == 0
    assert "amazon/ergo-1.0" in result.output


def _manager_request(monkeypatch, provider, model):
    from superqode.providers import manager as manager_module

    seen = {}

    def completion(**kwargs):
        seen.update(kwargs)
        message = SimpleNamespace(content="ok")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    monkeypatch.setattr(
        manager_module, "_safe_import_litellm", lambda: SimpleNamespace(completion=completion)
    )
    ok, error = manager_module.ProviderManager().test_connection(provider, model)
    assert ok, error
    return seen


def test_connection_check_gives_ergo_room_to_reason_before_it_answers(monkeypatch):
    seen = _manager_request(monkeypatch, "doubleword", "Amazon-FMR/Ergo")
    assert seen["max_tokens"] == ERGO_MIN_COMPLETION_TOKENS


def test_connection_check_keeps_the_small_budget_for_other_doubleword_models(monkeypatch):
    seen = _manager_request(monkeypatch, "doubleword", "zai-org/GLM-5.3-Flash")
    assert seen["max_tokens"] == 5
