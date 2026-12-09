"""Amazon Bedrock OpenAI-compatible (``amazon``) helpers for Amazon Ergo.

The ``amazon`` provider routes through Bedrock's OpenAI-compatible endpoint
using a single Bedrock API key (``AWS_BEARER_TOKEN_BEDROCK``). Because LiteLLM
routes these models under ``openai/`` and runs with ``drop_params=True``,
Ergo needs the same wire-level shaping as Doubleword:

* ``reasoning_effort`` is moved into ``extra_body`` so LiteLLM does not strip
  it (keeping ``none`` working to turn thinking off).
* Small ``max_tokens`` caps (such as a 5-token connection check) are raised to
  ``ERGO_MIN_COMPLETION_TOKENS`` when reasoning is enabled so Ergo does not
  exhaust its budget before answering.
* Streaming requests ask for ``stream_options.include_usage = True``.
* Cost is calculated from the catalog when LiteLLM's cost map does not know
  the ``openai/global.amazon.ergo-1.0`` model key.
"""

from __future__ import annotations

import os
import re

ERGO_MIN_COMPLETION_TOKENS = 4096
_AWS_REGION_RE = re.compile(r"^[a-z]{2}(?:-[a-z0-9]+)+-\d+$")


def is_amazon_ergo(model_id: str) -> bool:
    """True for Amazon Ergo model IDs on the ``amazon`` Bedrock route."""
    text = (model_id or "").strip().lower()
    for prefix in ("openai/", "amazon/", "bedrock/"):
        if text.startswith(prefix):
            text = text.split("/", 1)[1]
    return "amazon.ergo" in text or text.startswith("ergo-") or text == "ergo"


def bedrock_openai_base_url(default_base_url: str | None = None) -> str | None:
    """Resolve the Bedrock OpenAI-compatible base URL honoring ``AWS_REGION``."""
    region = (os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "").strip()
    if region and _AWS_REGION_RE.match(region):
        return f"https://bedrock-runtime.{region}.amazonaws.com/openai/v1"
    return default_base_url


def shape_request(request_kwargs: dict, model: str, reasoning_effort: str | None) -> None:
    """Keep reasoning_effort, Ergo's output floor, and stream usage on the wire."""
    effort = str(reasoning_effort or request_kwargs.get("reasoning_effort") or "").lower()
    # LiteLLM runs with drop_params=True and does not know Bedrock OpenAI-compat
    # model ids like global.amazon.ergo-1.0, so top-level reasoning_effort would
    # be silently dropped. extra_body passes through unchanged.
    if "reasoning_effort" in request_kwargs:
        extra = dict(request_kwargs.get("extra_body") or {})
        extra.setdefault("reasoning_effort", request_kwargs.pop("reasoning_effort"))
        request_kwargs["extra_body"] = extra
    cap = request_kwargs.get("max_tokens")
    if is_amazon_ergo(model) and effort not in {"off", "none"} and isinstance(cap, int):
        if 0 < cap < ERGO_MIN_COMPLETION_TOKENS:
            request_kwargs["max_tokens"] = ERGO_MIN_COMPLETION_TOKENS
    if request_kwargs.get("stream"):
        options = dict(request_kwargs.get("stream_options") or {})
        options["include_usage"] = True
        request_kwargs["stream_options"] = options


def _usage_number(usage: object, name: str) -> int:
    if isinstance(usage, dict):
        value = usage.get(name)
    else:
        value = getattr(usage, name, None)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(0, int(value))


def _cache_reads(usage: object) -> int:
    direct = _usage_number(usage, "cache_read_input_tokens")
    if direct:
        return direct
    details = (
        usage.get("prompt_tokens_details")
        if isinstance(usage, dict)
        else getattr(usage, "prompt_tokens_details", None)
    )
    if details is None:
        return 0
    return _usage_number(details, "cached_tokens")


def price_usage(model_id: str, usage: object):
    """Cost an Amazon Bedrock OpenAI-compat response from catalog pricing."""
    if usage is None:
        return None
    from superqode.providers.gateway.base import Cost
    from superqode.providers.models import get_model_info

    text = (model_id or "").strip()
    if text.lower().startswith("openai/"):
        text = text.split("/", 1)[1]
    info = get_model_info("amazon", text)
    if info is None or not (info.input_price or info.output_price):
        return None
    prompt = _usage_number(usage, "prompt_tokens")
    completion = _usage_number(usage, "completion_tokens")
    reads = min(_cache_reads(usage), prompt)
    fresh = max(0, prompt - reads)
    input_price = float(info.input_price or 0.0)
    output_price = float(info.output_price or 0.0)
    cached_price = (
        float(info.cached_input_price) if info.cached_input_price is not None else input_price
    )
    input_cost = (fresh * input_price + reads * cached_price) / 1_000_000
    output_cost = completion * output_price / 1_000_000
    return Cost(
        input_cost=input_cost,
        output_cost=output_cost,
        total_cost=input_cost + output_cost,
    )
