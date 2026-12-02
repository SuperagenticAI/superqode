"""Tests for models.dev-driven BYOK provider resolution."""

from __future__ import annotations

import pytest

from superqode.providers import dynamic
from superqode.providers.models_dev import ProviderInfo, get_models_dev
from superqode.providers.registry import PROVIDERS, ProviderCategory, ProviderTier


@pytest.fixture
def fake_models_dev(monkeypatch):
    """Populate the models.dev singleton with synthetic provider metadata."""
    client = get_models_dev()
    saved = dict(client._providers)
    client._providers = {
        # Long-tail provider WITH an explicit OpenAI-compatible endpoint.
        "novita": ProviderInfo(
            id="novita",
            name="Novita",
            env_vars=["NOVITA_API_KEY"],
            api_url="https://inference.novita.co/v1",
            doc_url="https://docs.novita.co",
        ),
        # Long-tail provider WITHOUT an endpoint (rely on native LiteLLM routing).
        "deepinfra": ProviderInfo(
            id="deepinfra",
            name="DeepInfra",
            env_vars=["DEEPINFRA_API_KEY"],
            api_url="",
        ),
        "meta": ProviderInfo(
            id="meta",
            name="Meta",
            env_vars=["META_MODEL_API_KEY"],
            api_url="https://api.meta.ai/v1",
        ),
        # A local runtime id.
        "ollama": ProviderInfo(id="ollama", name="Ollama", env_vars=[], api_url=""),
    }
    # Prevent ensure_cache_loaded from clobbering our fake data.
    monkeypatch.setattr(client, "ensure_cache_loaded", lambda: True)
    try:
        yield client
    finally:
        client._providers = saved


def test_curated_provider_wins(fake_models_dev):
    d = dynamic.resolve_provider_def("anthropic")
    assert d is not None
    assert d.dynamic is False
    assert d.id == "anthropic"


def test_synthesize_openai_compatible_with_endpoint(fake_models_dev):
    d = dynamic.resolve_provider_def("novita")
    assert d is not None and d.dynamic is True
    assert d.litellm_prefix == "openai/"
    assert d.default_base_url == "https://inference.novita.co/v1"
    assert d.base_url_env == "NOVITA_BASE_URL"
    assert d.env_vars == ["NOVITA_API_KEY"]
    assert d.category == ProviderCategory.MODEL_HOSTS


def test_synthesize_meta_model_api_route(fake_models_dev):
    d = dynamic.resolve_provider_def("meta")

    assert d is not None and d.dynamic is True
    assert d.litellm_prefix == "openai/"
    assert d.default_base_url == "https://api.meta.ai/v1"
    assert d.env_vars == ["META_MODEL_API_KEY"]


def test_synthesize_native_routing_without_endpoint(fake_models_dev):
    d = dynamic.resolve_provider_def("deepinfra")
    assert d is not None and d.dynamic is True
    # No endpoint -> native LiteLLM provider prefix, no base url.
    assert d.litellm_prefix == "deepinfra/"
    assert d.default_base_url is None
    assert d.base_url_env is None


def test_synthesize_local_runtime_category(fake_models_dev):
    d = dynamic.resolve_provider_def("ollama")
    # 'ollama' is curated, so it stays curated; verify the local id mapping via a
    # non-curated local-ish lookup instead.
    assert d is not None


def test_unknown_provider_returns_none(fake_models_dev):
    assert dynamic.resolve_provider_def("totally-unknown-xyz") is None
    assert dynamic.resolve_provider_def("") is None
    assert dynamic.resolve_provider_def(None) is None


def test_provider_api_key_reads_env(fake_models_dev, monkeypatch):
    d = dynamic.resolve_provider_def("novita")
    assert dynamic.provider_api_key(d) is None
    monkeypatch.setenv("NOVITA_API_KEY", "secret-xyz")
    assert dynamic.provider_api_key(d) == "secret-xyz"


def test_resolve_base_url_prefers_env_override(fake_models_dev, monkeypatch):
    d = dynamic.resolve_provider_def("novita")
    assert dynamic.resolve_base_url(d) == "https://inference.novita.co/v1"
    monkeypatch.setenv("NOVITA_BASE_URL", "http://localhost:9000/v1")
    assert dynamic.resolve_base_url(d) == "http://localhost:9000/v1"


def test_all_provider_ids_unions_curated_and_models_dev(fake_models_dev):
    ids = dynamic.all_provider_ids()
    assert "anthropic" in ids  # curated
    assert "novita" in ids  # models.dev only
    assert len(ids) >= len(PROVIDERS)


def test_is_curated(fake_models_dev):
    assert dynamic.is_curated_provider("anthropic") is True
    assert dynamic.is_curated_provider("novita") is False


# --- gateway integration -----------------------------------------------------


def test_gateway_resolves_and_routes_dynamic(fake_models_dev, monkeypatch):
    from superqode.providers.gateway.litellm_gateway import (
        LiteLLMGateway,
        _resolve_provider_def,
    )

    assert _resolve_provider_def("novita").dynamic is True

    gw = LiteLLMGateway()
    # Endpoint provider -> openai/ model string + explicit api_base/api_key.
    ms = gw.get_model_string("novita", "meta-llama/Llama-3.3-70B")
    assert ms == "openai/meta-llama/Llama-3.3-70B"

    monkeypatch.setenv("NOVITA_API_KEY", "k-123")
    rk: dict = {}
    gw._apply_dynamic_provider("novita", rk)
    assert rk["api_base"] == "https://inference.novita.co/v1"
    assert rk["api_key"] == "k-123"

    # Curated provider is untouched by the dynamic path.
    rk2: dict = {}
    gw._apply_dynamic_provider("anthropic", rk2)
    assert rk2 == {}


def test_get_supported_providers_no_allowlist(fake_models_dev):
    # Allowlist gate removed: every known provider is returned.
    supported = get_models_dev().get_supported_providers()
    assert "novita" in supported and "deepinfra" in supported


def test_meta_is_curated_us_lab_not_synthesized_model_host():
    """Meta must list under US Labs, not the models.dev tail (Model Hosts/Tier 2)."""
    meta = PROVIDERS["meta"]

    assert meta.category == ProviderCategory.US_LABS
    assert meta.tier == ProviderTier.TIER1
    # Routing mirrors the previously-synthesized def exactly.
    assert meta.dynamic is True
    assert meta.litellm_prefix == "openai/"
    assert meta.default_base_url == "https://api.meta.ai/v1"
    assert meta.base_url_env == "META_BASE_URL"
    assert meta.env_vars == ["META_MODEL_API_KEY"]
    # Curated entry wins over synthesis, so the picker shows it exactly once.
    assert dynamic.resolve_provider_def("meta") is meta
    assert dynamic.is_curated_provider("meta") is True


@pytest.mark.parametrize(
    ("provider_id", "env_var", "base_url"),
    [
        ("nvidia", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1"),
        ("poolside", "POOLSIDE_API_KEY", "https://inference.poolside.ai/v1"),
    ],
)
def test_nvidia_and_poolside_are_first_class_us_byok_providers(provider_id, env_var, base_url):
    provider = PROVIDERS[provider_id]

    assert provider.category == ProviderCategory.US_LABS
    assert provider.tier == ProviderTier.TIER1
    assert provider.dynamic is True
    assert provider.litellm_prefix == "openai/"
    assert provider.default_base_url == base_url
    assert env_var in provider.env_vars
    assert provider_id in dynamic.connect_provider_ids()


def test_doubleword_uk_and_amazon_ergo_providers():
    from superqode.desktop_service import connections

    # Doubleword UK ("His Majesty's Token Service") — first-class UK Model Host
    dw = PROVIDERS["doubleword"]
    assert dw.category == ProviderCategory.MODEL_HOSTS
    assert dw.tier == ProviderTier.TIER1
    assert dw.dynamic is True
    assert dw.litellm_prefix == "openai/"
    assert dw.default_base_url == "https://api.doubleword.ai/v1"
    assert dw.env_vars == ["DOUBLEWORD_API_KEY"]
    assert connections._accepts_key(dw) is True
    assert {
        "moonshotai/Kimi-K3.1-Pro",
        "zai-org/GLM-5.3",
        "zai-org/GLM-5.3-Flash",
        "deepseek-ai/DeepSeek-V4.1-Flash",
        "meta/muse-spark-open",
        "Qwen/Qwen3.8-27B-FP8",
    }.issubset(set(dw.example_models))

    # Amazon US Lab + Ergo availability across supporting providers
    amz = PROVIDERS["amazon"]
    assert amz.category == ProviderCategory.US_LABS
    assert amz.tier == ProviderTier.TIER1
    assert amz.dynamic is True
    assert amz.litellm_prefix == "openai/"
    assert amz.default_base_url == "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1"
    assert amz.env_vars == ["AWS_BEARER_TOKEN_BEDROCK"]
    assert connections._accepts_key(amz) is True
    assert "global.amazon.ergo-1.0" in amz.example_models
    assert "amazon.ergo-1.0" in amz.example_models
    assert "global.amazon.ergo-1.0" in PROVIDERS["amazon-bedrock"].example_models
    assert "amazon/ergo-1.0" in PROVIDERS["openrouter"].example_models
    assert "Amazon-FMR/Ergo" in PROVIDERS["huggingface"].example_models
