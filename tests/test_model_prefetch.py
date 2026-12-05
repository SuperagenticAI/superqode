"""Startup prefetch for provider lists, and a click-time Doubleword catalog."""

import threading
import time

import pytest

import superqode.providers.doubleword as dw
import superqode.providers.live_models as live
from superqode.providers import prefetch
from superqode.providers.doubleword import parse_pricing_payload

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
                "write_multiplier_1h": "2.0000",
                "read_multiplier": "0.3000",
                "min_prefix_tokens": 1024,
            },
        }
    ]
}

BASE = "https://api.doubleword.ai/v1"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    dw.clear_tariff_cache()
    with dw._inflight_lock:
        dw._inflight.clear()
    live._provider_catalog_cache.clear()
    monkeypatch.delenv("SUPERQODE_MODEL_PREFETCH", raising=False)
    monkeypatch.delenv("SUPERQODE_DOUBLEWORD_TIER", raising=False)
    yield
    dw.clear_tariff_cache()
    with dw._inflight_lock:
        dw._inflight.clear()
    live._provider_catalog_cache.clear()


def _wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_gateway_warm_never_blocks_on_the_network(monkeypatch):
    release = threading.Event()
    started = threading.Event()

    def slow_fetch(*_args, **_kwargs):
        started.set()
        release.wait(5)
        return parse_pricing_payload(ERGO_PAYLOAD)

    monkeypatch.setattr(dw, "_fetch_pricing", slow_fetch)
    began = time.monotonic()
    dw.warm_tariffs("dw-key", BASE)
    assert time.monotonic() - began < 0.1
    assert started.wait(2)
    # A second request while the first fetch is running does not start another.
    assert dw.refresh_in_background("dw-key", BASE) is False
    release.set()
    assert _wait_for(lambda: dw._fresh("dw-key", BASE) is not None)


def test_cost_uses_builtin_price_until_the_live_list_lands():
    from types import SimpleNamespace

    cost = dw.price_usage(
        "Amazon-FMR/Ergo", SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=0)
    )
    assert cost is not None
    assert cost.input_cost == pytest.approx(1.0)


def test_expired_prices_answer_instantly_and_refresh_in_background(monkeypatch):
    calls = []

    def fetch(*_args, **_kwargs):
        calls.append(1)
        return parse_pricing_payload(ERGO_PAYLOAD)

    monkeypatch.setattr(dw, "_fetch_pricing", fetch)
    dw.load_prices("dw-key", BASE)
    assert len(calls) == 1
    dw.expire_tariff_cache()
    release = threading.Event()
    monkeypatch.setattr(dw, "_fetch_pricing", lambda *_a, **_k: (release.wait(5), fetch())[1])
    began = time.monotonic()
    stale = dw.load_prices("dw-key", BASE)
    assert time.monotonic() - began < 0.1
    assert "Amazon-FMR/Ergo" in stale
    release.set()
    assert _wait_for(lambda: len(calls) == 2)


def test_failed_refresh_keeps_the_last_good_prices(monkeypatch):
    monkeypatch.setattr(dw, "_fetch_pricing", lambda *_a, **_k: parse_pricing_payload(ERGO_PAYLOAD))
    dw.load_prices("dw-key", BASE)
    monkeypatch.setattr(dw, "_fetch_pricing", lambda *_a, **_k: {})
    assert "Amazon-FMR/Ergo" in dw.load_prices("dw-key", BASE, force=True)


def test_expired_provider_list_answers_instantly(monkeypatch):
    fetched = []

    async def discover(base_url, api_key, timeout):
        fetched.append(base_url)
        return ["model-a"]

    monkeypatch.setattr(live, "discover_openai_compatible_models", discover)
    assert live.cached_openai_model_ids("openrouter", "https://x/v1", "k") == ["model-a"]
    live.clear_provider_catalog_cache()
    began = time.monotonic()
    assert live.cached_openai_model_ids("openrouter", "https://x/v1", "k") == ["model-a"]
    assert time.monotonic() - began < 0.1
    assert _wait_for(lambda: len(fetched) == 2)


def test_startup_prefetch_lists_keyed_providers_including_doubleword(monkeypatch):
    warmed = []
    monkeypatch.setattr(prefetch, "_warm_one", lambda pid, key: warmed.append((pid, key)))
    prefetch.prefetch_provider_catalogs({"openrouter": "or-key", "doubleword": "dw-key"}, wait=True)
    assert ("openrouter", "or-key") in warmed
    assert ("doubleword", "dw-key") in warmed
    assert all(pid != "grok-cli" for pid, _key in warmed)


def test_startup_prefetch_warms_doubleword_only_when_keyed(monkeypatch):
    calls = []

    def fetch(*_args, **_kwargs):
        calls.append(1)
        return parse_pricing_payload(ERGO_PAYLOAD)

    monkeypatch.setattr(dw, "_fetch_pricing", fetch)
    monkeypatch.delenv("DOUBLEWORD_API_KEY", raising=False)
    from superqode.providers.registry import PROVIDERS

    only = {"doubleword": PROVIDERS["doubleword"]}
    monkeypatch.setattr("superqode.providers.registry.PROVIDERS", only)
    # Without a key, startup prefetch does not call Doubleword.
    prefetch.prefetch_provider_catalogs({}, wait=True)
    assert calls == []
    # With a key, startup prefetch warms both picker and tariffs in one call.
    prefetch.prefetch_provider_catalogs({"doubleword": "dw-key"}, wait=True)
    assert len(calls) == 1
    assert dw._fresh("dw-key", BASE) is not None
    assert dw.cached_chat_ids("doubleword", BASE, "dw-key", block=False) == ["Amazon-FMR/Ergo"]


def test_on_demand_mode_skips_startup_prefetch(monkeypatch):
    monkeypatch.setenv("SUPERQODE_MODEL_PREFETCH", "on-demand")
    assert prefetch.prefetch_mode() == "on-demand"
    assert prefetch.prefetch_provider_catalogs({"doubleword": "dw-key"}) is None
    monkeypatch.setenv("SUPERQODE_MODEL_PREFETCH", "startup")
    assert prefetch.prefetch_mode() == "startup"


def test_listing_doubleword_does_not_call_it(monkeypatch):
    from superqode.desktop_service import connections

    def fail(*_args, **_kwargs):
        raise AssertionError("listing providers must not call Doubleword")

    monkeypatch.setattr(dw, "_fetch_pricing", fail)
    monkeypatch.setattr(
        connections,
        "catalog_examples",
        lambda _provider: [("moonshotai/Kimi-K3.1-Pro", "Kimi")],
    )
    listed = connections.connection_catalog("doubleword", "dw-key")
    assert listed["example_models"] == ["moonshotai/Kimi-K3.1-Pro"]
    assert "live_pending" not in listed
    assert "fetched_live" not in listed


def test_opening_doubleword_waits_for_the_live_list(monkeypatch):
    from superqode.desktop_service import connections

    release = threading.Event()
    started = threading.Event()

    def slow(*_args, **_kwargs):
        started.set()
        release.wait(5)
        return parse_pricing_payload(ERGO_PAYLOAD)

    monkeypatch.setattr(dw, "_fetch_pricing", slow)
    monkeypatch.setattr(
        connections,
        "catalog_examples",
        lambda _provider: [("moonshotai/Kimi-K3.1-Pro", "Kimi")],
    )
    outcome = {}

    def open_catalog():
        began = time.monotonic()
        listed = connections.connection_catalog("doubleword", "dw-key", refresh=True)
        outcome["elapsed"] = time.monotonic() - began
        outcome["listed"] = listed

    worker = threading.Thread(target=open_catalog)
    worker.start()
    assert started.wait(2)
    # Still inside the live call. The picker does not answer early.
    assert "listed" not in outcome
    release.set()
    worker.join(5)
    assert outcome["elapsed"] >= 0.0
    ready = outcome["listed"]
    assert ready["fetched_live"] is True
    assert "live_pending" not in ready
    assert ready["example_models"][0] == "Amazon-FMR/Ergo"
    assert dw._fresh("dw-key", BASE) is not None


def test_opening_doubleword_honors_a_custom_base_url(monkeypatch):
    from superqode.desktop_service import connections

    seen = []
    monkeypatch.setenv("DOUBLEWORD_BASE_URL", "https://uk.example/v1")
    monkeypatch.setattr(
        dw,
        "load_prices",
        lambda key, base, timeout=8.0, force=False: seen.append((key, base, timeout, force)) or {},
    )
    connections.connection_catalog("doubleword", "dw-key", refresh=True)
    assert seen == [("dw-key", "https://uk.example/v1", 15.0, False)]


def test_opening_doubleword_is_instant_after_startup_prefetch(monkeypatch):
    from superqode.desktop_service import connections

    monkeypatch.setattr(dw, "_fetch_pricing", lambda *_a, **_k: parse_pricing_payload(ERGO_PAYLOAD))
    dw.load_prices("dw-key", BASE)

    def fail(*_args, **_kwargs):
        raise AssertionError("warm cache must answer without a second network call")

    monkeypatch.setattr(dw, "_fetch_pricing", fail)
    monkeypatch.setattr(
        connections,
        "catalog_examples",
        lambda _provider: [("moonshotai/Kimi-K3.1-Pro", "Kimi")],
    )
    listed = connections.connection_catalog("doubleword", "dw-key", refresh=True)
    assert listed["example_models"][0] == "Amazon-FMR/Ergo"
    assert listed["fetched_live"] is True


def test_ocr_marker_keeps_a_socratic_model():
    from superqode.providers.models import is_non_chat_text

    assert is_non_chat_text("org/socratic-7b") is False
    assert is_non_chat_text("lightonai/LightOnOCR-2-1B-bbox-soup") is True


def test_pipy_sends_doubleword_reasoning():
    from superqode.pipy.ai.models import resolve_model

    model = resolve_model("Amazon-FMR/Ergo", provider="doubleword")
    assert model.supports_reasoning is True
    assert model.api == "openai-completions"
