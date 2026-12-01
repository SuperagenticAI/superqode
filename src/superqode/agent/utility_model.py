"""Routing for utility model calls: grading, memory extraction, summaries.

These calls are small, frequent, and quality-tolerant, so they should not
burn main-model tokens or main-model latency. ``SUPERQODE_UTILITY_PROVIDER``
redirects them:

- ``apple-foundation/system-on-device``: the explicit native on-device route
- ``apple-fm``: the legacy Apple model adapter
- ``provider/model`` (for example ``ollama/gemma4:e4b``): any gateway route
- unset: utility calls use the session's own provider and model

The explicit native Apple route never falls back. Other legacy utility routes
retain their session-model fallback when the override errors.
"""

from __future__ import annotations

import os
from typing import Any, Optional, Tuple

from ..providers.model_specs import split_provider_model_ref

UTILITY_PROVIDER_ENV = "SUPERQODE_UTILITY_PROVIDER"

_ZAI_FLAGSHIP_MODELS = frozenset({"glm-5.3", "glm-5.2", "glm-5.1", "glm-5"})


def fast_utility_model(provider: str, model: str) -> Optional[str]:
    """Return a faster companion model on the same provider for small utility calls.

    Used only when ``SUPERQODE_UTILITY_PROVIDER`` is unset. Reuses the same
    provider credentials and regional endpoint while avoiding flagship latency
    and token cost for grading, auto-memory extraction, and summaries.
    """
    normalized_provider = (provider or "").strip().lower()
    bare = (model or "").strip().lower().split("/")[-1]
    if normalized_provider == "zai" and bare in _ZAI_FLAGSHIP_MODELS:
        return "glm-5.3-flash"
    return None


def utility_route() -> Optional[Tuple[str, str]]:
    """The configured (provider, model) override, or None.

    ``apple-fm`` maps to ("apple-fm", ""); ``provider/model`` splits on the
    first slash; a bare provider name means "that provider, default model".
    """
    raw = os.environ.get(UTILITY_PROVIDER_ENV, "").strip()
    if not raw:
        return None
    if raw.lower() in ("apple-fm", "apple_fm", "applefm"):
        return ("apple-fm", "")
    if "/" in raw or raw.startswith("hf."):
        parsed = split_provider_model_ref(raw)
        return (parsed.provider, parsed.model)
    return (raw, "")


async def utility_completion(
    gateway: Any,
    provider: str,
    model: str,
    system: str,
    user: str,
    max_tokens: int = 600,
) -> str:
    """One utility completion, routed per SUPERQODE_UTILITY_PROVIDER.

    ``provider``/``model`` are the session's own route, used when no utility
    override is set and as the fallback for legacy overrides. The explicit
    native Apple route propagates errors without sending input to that fallback.
    """
    route = utility_route()
    if route is not None:
        route_provider, route_model = route
        if route_provider == "apple-foundation":
            # The native Mac option is explicit and on-device. Never send its
            # utility input to a cloud/session model if availability changes.
            return await _gateway_completion(
                gateway, route_provider, route_model or "system-on-device", system, user, max_tokens
            )
        if route_provider == "apple-fm":
            try:
                from ..providers.apple_fm import apple_fm_available, apple_fm_generate

                if apple_fm_available():
                    return await apple_fm_generate(user, system=system, max_tokens=max_tokens)
            except Exception:
                pass  # fall through to the session model
        else:
            try:
                return await _gateway_completion(
                    gateway, route_provider, route_model or model, system, user, max_tokens
                )
            except Exception:
                pass  # fall through to the session model

    else:
        companion = fast_utility_model(provider, model)
        if companion and companion != model:
            try:
                return await _gateway_completion(
                    gateway, provider, companion, system, user, max_tokens
                )
            except Exception:
                pass  # fall through to the session model

    return await _gateway_completion(gateway, provider, model, system, user, max_tokens)


async def _gateway_completion(
    gateway: Any,
    provider: str,
    model: str,
    system: str,
    user: str,
    max_tokens: int,
) -> str:
    from ..providers.gateway.base import Message

    response = await gateway.chat_completion(
        messages=[
            Message(role="system", content=system),
            Message(role="user", content=user),
        ],
        model=model,
        provider=provider,
        temperature=0.0,
        max_tokens=max_tokens,
    )
    return getattr(response, "content", "") or ""


__all__ = ["UTILITY_PROVIDER_ENV", "fast_utility_model", "utility_completion", "utility_route"]
