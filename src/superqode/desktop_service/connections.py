"""Desktop connection metadata and ephemeral credentials, never persisted secrets."""

from __future__ import annotations

from superqode.providers.credentials import provider_api_key
from superqode.providers.dynamic import connect_provider_ids, resolve_base_url, resolve_provider_def
from superqode.providers.model_studio import (
    METERED_PROVIDERS,
    STUDIO_PROVIDERS,
    TOKEN_PLAN_BASE,
    TOKEN_PLAN_PROVIDER,
    is_plan_model,
    thinking_policy,
    validate_metered_route,
    validate_token_plan_endpoint,
    validate_token_plan_route,
    validate_workspace_endpoint,
)
from superqode.providers.doubleword import cached_chat_ids, non_realtime_ids
from superqode.providers.live_models import cached_openai_model_ids, catalog_fetch_pending
from superqode.providers.models import catalog_examples, is_non_chat_text
from superqode.providers.registry import PROVIDERS, ProviderTier

# These definitions use multiple, unrelated fields rather than one API key.
ADVANCED_AUTH = {"amazon-bedrock", "azure", "vertex", "cloudflare"}


def _accepts_key(definition) -> bool:
    return not (
        not definition
        or not definition.env_vars
        or definition.harness_only
        or (definition.auth_mode != "byok" and definition.id != TOKEN_PLAN_PROVIDER)
        or (definition.tier == ProviderTier.LOCAL and definition.deployment_mode != "cloud")
        or definition.id in ADVANCED_AUTH
        or (definition.id not in PROVIDERS and len(definition.env_vars) != 1)
        # BASETEN_API_KEY is a key. Match the BASE field in e.g. AZURE_API_BASE.
        or any(
            "BASE" in field.split("_") or "BASEURL" in field or "CREDENTIALS" in field
            for field in definition.env_vars
        )
    )


def key_provider(provider_id: str):
    definition = resolve_provider_def(provider_id)
    if not _accepts_key(definition):
        raise ValueError("This provider requires its existing local authentication workflow")
    return definition


def install(credentials: dict[str, str], params: dict, base_url: str | None = None):
    definition = key_provider(str(params.get("provider") or ""))
    value = params.get("key")
    if value is None:
        credentials.pop(definition.id, None)
    elif (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 16_000
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError(
            "Enter a nonempty API key without control characters (up to 16,000 characters)"
        )
    elif definition.credential_prefix and not value.strip().startswith(
        definition.credential_prefix
    ):
        raise ValueError("The key does not match this provider's credential type")
    else:
        if definition.id in METERED_PROVIDERS:
            validate_metered_route(base_url or resolve_base_url(definition) or "", value)
        elif definition.id == TOKEN_PLAN_PROVIDER:
            validate_token_plan_route(
                base_url or resolve_base_url(definition) or TOKEN_PLAN_BASE, value
            )
        credentials[definition.id] = value.strip()
    return {"ok": True}


def list_workspace_models(credentials: dict[str, str], params: dict, base_url: str | None = None):
    import asyncio

    from superqode.providers.live_models import discover_provider_models

    provider = str(params.get("provider") or "")
    if provider not in STUDIO_PROVIDERS:
        raise ValueError("Workspace model discovery requires a Model Studio provider.")
    if "endpoint" in params:
        proposed = params["endpoint"]
        if not isinstance(proposed, str):
            raise ValueError("Enter a Model Studio API endpoint.")
        if proposed.strip():
            base_url = (
                validate_token_plan_endpoint(proposed)
                if provider == TOKEN_PLAN_PROVIDER
                else validate_workspace_endpoint(proposed)
            )
        else:
            base_url = TOKEN_PLAN_BASE if provider == TOKEN_PLAN_PROVIDER else None
    if "key" in params:
        # Use a copy: loading models must not store or replace a key.
        credentials = dict(credentials)
        install(credentials, params, base_url=base_url)
    result = asyncio.run(
        discover_provider_models(provider, api_key=credentials.get(provider), base_url=base_url)
    )
    return {
        "source": result.source,
        "models": [model.id for model in result.models],
        "model_details": [
            {
                "id": model.id,
                "name": model.name,
                "context_window": model.context_window or None,
                "max_output": model.max_output or None,
                "capabilities": [
                    capability.name.lower().replace("_", "-") for capability in model.capabilities
                ],
                "pricing_known": model.pricing_known,
                "thinking_policy": thinking_policy(model.id),
            }
            for model in result.models
        ],
        "error": result.error,
    }


def environment(credentials: dict[str, str]) -> dict[str, str]:
    output = {}
    for provider, value in credentials.items():
        for variable in key_provider(provider).env_vars:
            output[variable] = value
    return output


def list_connections(
    credentials: dict[str, str],
    endpoints: dict[str, str] | None = None,
    *,
    include_models: bool = True,
):
    result = []
    for provider_id in connect_provider_ids():
        definition = resolve_provider_def(provider_id)
        if definition is None:
            continue
        configured = definition.id in credentials or bool(provider_api_key(definition))
        local = definition.tier == ProviderTier.LOCAL and definition.deployment_mode != "cloud"
        configured_endpoint = (endpoints or {}).get(definition.id)
        row = {
            "id": definition.id,
            "name": definition.name,
            "local": local,
            "curated": definition.id in PROVIDERS,
            "key_supported": _accepts_key(definition),
            "credential_configured": configured,
            "credential_source": "desktop session"
            if definition.id in credentials
            else "existing local configuration"
            if configured
            else "not configured",
            "docs_url": definition.docs_url,
            "category": definition.category.value,
            "notes": definition.notes,
            "credential_variables": list(definition.env_vars),
            "optional_credential_variables": list(definition.optional_env),
            "default_base_url": definition.default_base_url,
            # qwen-intl has no region until the user pastes one. qwen-cn is the
            # China route, so an empty field still means the China shared host.
            # alibaba-token-plan defaults to Singapore unless overridden.
            "workspace_base_url": (
                configured_endpoint
                or (
                    resolve_base_url(definition)
                    if definition.id in {"qwen-cn", TOKEN_PLAN_PROVIDER, "zai"}
                    else None
                )
            )
            if definition.id in (STUDIO_PROVIDERS | {"zai"})
            else None,
            "workspace_endpoint_override": configured_endpoint,
            "base_url_env": definition.base_url_env or "",
            "verified": False,
        }
        if include_models:
            row.update(connection_catalog(definition.id))
        result.append(row)
    return result


def _selectable_model_id(model_id: str) -> bool:
    return bool(model_id.strip()) and not is_non_chat_text(model_id)


def _catalog_base_url(definition) -> str:
    """Env override, then the saved endpoint, then the provider default."""
    return resolve_base_url(definition) or definition.default_base_url or ""


def _provider_api_model_ids(
    provider_id: str, api_key: str | None, *, refresh: bool = False
) -> tuple[list[str], bool]:
    """Model ids from the provider's own /models endpoint.

    models.dev remains the list when no key is available. Listing providers
    does not call this. A saved or typed key refreshes models the public
    catalog has not picked up yet, such as a host that added Amazon Ergo
    before models.dev did.

    Doubleword is the exception. ``refresh=False`` never calls it. Connect
    passes ``refresh=True`` when the person opens Doubleword and waits for
    the live list.
    """
    definition = resolve_provider_def(provider_id)
    if (
        definition is None
        or not definition.default_base_url
        or definition.tier == ProviderTier.LOCAL
        or provider_id in STUDIO_PROVIDERS
        or provider_id == TOKEN_PLAN_PROVIDER
    ):
        return [], False
    key = (api_key or "").strip() or (provider_api_key(definition) or "")
    base = _catalog_base_url(definition)
    if not key or not base:
        return [], False
    # Other providers never wait. Startup prefetch fills their cache; a miss
    # starts one background fetch and the view asks again when it lands.
    # Doubleword does not. Opening it waits on one live list. A catalog that
    # is only being listed reads a list already fetched, or nothing.
    if provider_id == "doubleword":
        if not refresh:
            return cached_chat_ids(provider_id, base, key, block=False), False
        # Returns instantly when startup prefetch already loaded this key;
        # waits once on a cold cache (on-demand mode, new key, or CLI).
        ids = cached_chat_ids(provider_id, base, key, timeout=15.0, block=True, force=False)
        return ids, False
    ids = cached_openai_model_ids(provider_id, base, key, block=False)
    return ids, catalog_fetch_pending(provider_id, base, key)


def connection_catalog(
    provider_id: str, api_key: str | None = None, *, refresh: bool = False
) -> dict:
    """models.dev (or the curated fallback), plus the provider API when keyed.

    Models that exist only on the provider API are listed first. The saved
    catalog order is otherwise unchanged, and a failed or empty API response
    leaves that catalog in place.

    ``refresh`` waits for Doubleword's live list. Other providers ignore it
    and keep the non-blocking cache.
    """
    examples = [
        (model_id, label)
        for model_id, label in catalog_examples(provider_id)
        if _selectable_model_id(model_id)
    ]
    live_ids, pending = _provider_api_model_ids(provider_id, api_key, refresh=refresh)
    fetched_live = False
    if provider_id == "doubleword":
        definition = resolve_provider_def(provider_id)
        key = (api_key or "").strip() or (provider_api_key(definition) if definition else "")
        base = _catalog_base_url(definition) if definition and key else ""
        blocked = non_realtime_ids(key, base) if key and base else set()
        examples = [(model_id, label) for model_id, label in examples if model_id not in blocked]
        fetched_live = bool(refresh and key and base)
    ids = [model_id for model_id, _label in examples]
    labels = [label for _model_id, label in examples]
    seen = set(ids)
    fresh = sorted(
        {
            model_id
            for model_id in live_ids
            if model_id not in seen and _selectable_model_id(model_id)
        }
    )
    if fresh:
        ids = fresh + ids
        labels = fresh + labels
    if provider_id == "doubleword" and "Amazon-FMR/Ergo" in ids:
        # The live id is easy to miss under a raw model string. Keep the
        # published name, and keep that row first.
        index = ids.index("Amazon-FMR/Ergo")
        labels[index] = "Amazon Ergo"
        if index != 0:
            label = labels.pop(index)
            model_id = ids.pop(index)
            ids.insert(0, model_id)
            labels.insert(0, label)
    listed = {"example_models": ids, "example_model_labels": labels}
    if pending:
        listed["live_pending"] = True
    if fetched_live:
        listed["fetched_live"] = True
    return listed


def inspect_route(credentials: dict[str, str], params: dict):
    provider = str(params.get("provider") or "").strip()
    model = str(params.get("model") or "").strip()
    if not provider or not model:
        return {"ready": False, "state": "incomplete", "message": "Choose a provider and model."}
    if provider in METERED_PROVIDERS and is_plan_model(model):
        return {
            "ready": False,
            "state": "unsupported",
            "message": "qwen4-max-preview is unavailable on metered Model Studio. Use qwen4-max instead.",
        }
    if provider == "ollama":
        from superqode.local.inventory import list_ollama_models

        if any(word in model.lower() for word in ("embed", "rerank")):
            return {
                "ready": False,
                "state": "unsupported",
                "message": "Choose a chat or coding model; this model is for embeddings or reranking.",
            }
        discovered = list_ollama_models()
        found = any(item.bare_id == model for item in discovered)
        return {
            "ready": found,
            "state": "model-discovered" if found else "model-unavailable",
            "message": "Model found on your Ollama server. Run a test to verify coding execution."
            if found
            else "Model not found. Open Ollama, install the model, then refresh.",
        }
    definition = resolve_provider_def(provider)
    if not definition:
        return {
            "ready": False,
            "state": "unknown-provider",
            "message": "This provider is not in the installed engine catalog.",
        }
    if definition.tier == ProviderTier.LOCAL and definition.deployment_mode != "cloud":
        return {
            "ready": None,
            "state": "needs-test",
            "message": "Local server route configured. Run a test to verify the model and server.",
        }
    configured = provider in credentials or bool(provider_api_key(definition))
    if _accepts_key(definition) and not configured:
        return {
            "ready": False,
            "state": "missing-credential",
            "message": "Connect this provider with an API key before running a task.",
        }
    if definition.auth_mode == "subscription" and not configured:
        return {
            "ready": False,
            "state": "missing-credential",
            "message": "This subscription session is missing or expired. Refresh its login or connect a cloud API key instead.",
        }
    return {
        "ready": None,
        "state": "needs-test",
        "message": "Credential configured; not verified."
        if configured
        else "This provider uses an existing local authentication workflow. Run a test to verify it.",
    }


def test_factory_doubleword(credentials: dict[str, str], model: str) -> dict:
    """Send a fixed prompt with the credential precedence and tier of a Factory worker."""
    import os
    from urllib.parse import urlsplit

    import httpx

    from superqode.providers.doubleword import active_service_tier, async_tier, shape_request

    definition = PROVIDERS["doubleword"]
    key = credentials.get(definition.id) or provider_api_key(definition)
    if definition.id in credentials:
        source = "Mac app session"
    elif any(os.environ.get(variable) for variable in definition.env_vars):
        source = "Environment"
    else:
        source = "SuperQode CLI credential store" if key else "No credential"
    base_url = resolve_base_url(definition) or ""
    endpoint = urlsplit(base_url)
    if (
        endpoint.scheme != "https"
        or not endpoint.hostname
        or any((endpoint.username, endpoint.password, endpoint.query, endpoint.fragment))
    ):
        raise ValueError("Doubleword execution testing requires a valid HTTPS API endpoint.")

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "max_tokens": 16,
        "reasoning_effort": "none",
    }
    with async_tier():
        tier = active_service_tier() or "realtime"
        shape_request(payload, model, "none")
    payload.update(payload.pop("extra_body", {}))
    route = {"credential_source": source, "endpoint_host": endpoint.hostname, "tier": tier}
    if not key:
        return {**route, "ready": False, "message": "Connect Doubleword in the Mac app first."}
    try:
        response = httpx.post(
            base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json=payload,
            timeout=90 if tier == "flex" else 15,
            follow_redirects=False,
        )
        ready = response.is_success and bool(response.json().get("choices"))
    except (httpx.HTTPError, ValueError, AttributeError):
        return {**route, "ready": False, "message": "Doubleword did not return a usable response."}
    status = response.status_code
    if ready:
        message = "Doubleword accepted the Factory test request."
    elif response.is_success:
        message = "Doubleword returned no completion for the Factory test request."
    else:
        message = f"Doubleword did not accept the Factory test request (HTTP {status})."
    return {**route, "ready": ready, "http_status": status, "message": message}
