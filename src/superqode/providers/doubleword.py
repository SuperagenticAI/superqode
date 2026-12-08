"""Doubleword UK inference details that the generic OpenAI path does not know.

Interactive chat stays on realtime. Factory WorkOrders opt into the async
``flex`` tier, which Doubleword prices below realtime and starts within about
a minute. The 24-hour batch API is a JSONL job, so a tool-calling loop does
not use it: each step needs the previous result.

Prices come from ``GET /v1/models?include=pricing``. The handwritten catalog
is only the fallback when that list has not been read. Amazon Ergo's published
context window is one million tokens; the models list does not include it.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.request
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

ERGO_MODEL_ID = "Amazon-FMR/Ergo"
ERGO_CONTEXT = 1_000_000
ERGO_MIN_COMPLETION_TOKENS = 4096
# Flex targets a first token within a minute. A 45–65s caller timeout would
# give up before that token arrives, so a flex request waits at least this long.
FLEX_MIN_TIMEOUT_SECONDS = 300.0
_TTL_SECONDS = 600
_tier: ContextVar[str] = ContextVar("superqode_doubleword_service_tier", default="")
_cache: dict[tuple[str, str], tuple[float, dict[str, "ModelPrices"]]] = {}
_inflight: set[tuple[str, str]] = set()
_inflight_lock = threading.Lock()


@dataclass(frozen=True)
class Tariff:
    """One Doubleword price row, in USD per million tokens."""

    input_per_million: float
    output_per_million: float
    cache_read_per_million: float
    cache_write_per_million: float
    min_prefix_tokens: int
    explicit_cache: bool
    cache_write_5m_per_million: float | None = None
    cache_write_1h_per_million: float | None = None


@dataclass(frozen=True)
class ModelPrices:
    """Realtime and one-hour async prices for one model id."""

    realtime: Tariff | None
    flex: Tariff | None


def is_ergo(model_id: str) -> bool:
    text = (model_id or "").strip()
    if text.lower().startswith("openai/"):
        text = text.split("/", 1)[1]
    return text == ERGO_MODEL_ID


def clear_tariff_cache() -> None:
    """Drop cached Doubleword price lists entirely (tests, sign-out)."""
    _cache.clear()


def expire_tariff_cache() -> None:
    """Mark every list old. They keep answering until a refresh replaces them."""
    for key, (_fetched, catalog) in list(_cache.items()):
        _cache[key] = (float("-inf"), catalog)


@contextmanager
def async_tier():
    """Price Doubleword calls on the async flex tier inside this block."""
    token = _tier.set("flex")
    try:
        yield
    finally:
        _tier.reset(token)


def cache_mode() -> str:
    """Return ``5m`` (default), ``1h``, or ``implicit``.

    ``SUPERQODE_DOUBLEWORD_CACHE`` selects the strategy:

    * ``5m`` (default): explicit 5-minute TTL on the stable system prefix
      (1.25x write, 0.30x read) instead of 1-hour (2.0x write).
    * ``implicit`` / ``off`` / ``none``: omit ``cache_control`` markers so
      Doubleword uses implicit caching (1.0x write, 0.30x read).
    * ``1h``: explicit 1-hour TTL (2.0x write) for long pauses between turns.
    """
    value = os.environ.get("SUPERQODE_DOUBLEWORD_CACHE", "").strip().lower()
    if value in {"implicit", "off", "none", "0", "false"}:
        return "implicit"
    if value in {"1h", "1hour"}:
        return "1h"
    return "5m"


def active_service_tier() -> str:
    """Return ``flex`` or ``""`` for realtime.

    ``SUPERQODE_DOUBLEWORD_TIER=realtime`` keeps a factory run on realtime.
    ``flex`` forces the async tier even for an interactive chat.
    """
    forced = os.environ.get("SUPERQODE_DOUBLEWORD_TIER", "").strip().lower()
    if forced in {"realtime", "priority", "default"}:
        return ""
    if forced == "flex":
        return "flex"
    return "flex" if _tier.get() == "flex" else ""


def _per_million(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number * 1_000_000


def _tariff(row: dict, cache: dict) -> Tariff | None:
    input_price = _per_million(row.get("input_price_per_token"))
    output_price = _per_million(row.get("output_price_per_token"))
    if input_price is None or output_price is None:
        return None
    enabled = bool(cache.get("enabled"))
    try:
        read_multiplier = float(cache.get("read_multiplier") or 0)
    except (TypeError, ValueError):
        read_multiplier = 0.0
    try:
        write_multiplier_5m = float(cache.get("write_multiplier_5m") or 0)
    except (TypeError, ValueError):
        write_multiplier_5m = 0.0
    try:
        write_multiplier_1h = float(cache.get("write_multiplier_1h") or 0)
    except (TypeError, ValueError):
        write_multiplier_1h = 0.0
    try:
        minimum = int(cache.get("min_prefix_tokens") or 1024)
    except (TypeError, ValueError):
        minimum = 1024
    explicit = enabled and (write_multiplier_5m > 0 or write_multiplier_1h > 0)
    read_price = input_price * read_multiplier if enabled and read_multiplier > 0 else input_price
    write_5m = input_price * write_multiplier_5m if enabled and write_multiplier_5m > 0 else None
    write_1h = input_price * write_multiplier_1h if enabled and write_multiplier_1h > 0 else None
    default_write = (
        write_5m if write_5m is not None else (write_1h if write_1h is not None else input_price)
    )
    return Tariff(
        input_per_million=input_price,
        output_per_million=output_price,
        cache_read_per_million=read_price,
        cache_write_per_million=default_write,
        min_prefix_tokens=max(1, minimum),
        explicit_cache=explicit,
        cache_write_5m_per_million=write_5m,
        cache_write_1h_per_million=write_1h,
    )


def parse_pricing_payload(payload: object) -> dict[str, ModelPrices]:
    """Read Doubleword's ``include=pricing`` models payload."""
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return {}
    parsed: dict[str, ModelPrices] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        cache = row.get("cache_pricing") if isinstance(row.get("cache_pricing"), dict) else {}
        realtime = flex = None
        for tariff in row.get("tariffs") or []:
            if not isinstance(tariff, dict) or tariff.get("is_active") is False:
                continue
            price = _tariff(tariff, cache)
            if price is None:
                continue
            purpose = str(tariff.get("api_key_purpose") or "").lower()
            window = str(tariff.get("completion_window") or tariff.get("name") or "").lower()
            if purpose == "realtime":
                realtime = price
            elif window in {"1h", "1hour"}:
                flex = price
        parsed[str(row["id"])] = ModelPrices(realtime=realtime, flex=flex)
    return parsed


def _cache_key(api_key: str, base_url: str) -> tuple[str, str]:
    token = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    return (base_url.rstrip("/"), token)


def _fresh(api_key: str, base_url: str) -> dict[str, ModelPrices] | None:
    if not api_key or not base_url:
        return None
    cached = _cache.get(_cache_key(api_key, base_url))
    if cached is None or time.monotonic() - cached[0] >= _TTL_SECONDS:
        return None
    return cached[1]


def _cached_any(api_key: str, base_url: str) -> dict[str, ModelPrices] | None:
    """The last list for this key, however old. Prices change rarely."""
    if not api_key or not base_url:
        return None
    cached = _cache.get(_cache_key(api_key, base_url))
    return cached[1] if cached is not None else None


def _store(api_key: str, base_url: str, parsed: dict[str, ModelPrices]) -> None:
    key = _cache_key(api_key, base_url)
    previous = _cache.get(key)
    # A failed or empty fetch keeps the last good list instead of erasing it.
    if not parsed and previous is not None and previous[1]:
        parsed = previous[1]
    _cache[key] = (time.monotonic(), parsed)


def _fetch_pricing(base_url: str, api_key: str, timeout: float) -> dict[str, ModelPrices]:
    url = base_url.rstrip("/") + "/models?include=pricing"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "SuperQode/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                return {}
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return {}
    return parse_pricing_payload(payload) if isinstance(payload, dict) else {}


def load_prices(
    api_key: str,
    base_url: str,
    timeout: float = 8.0,
    *,
    force: bool = False,
) -> dict[str, ModelPrices]:
    """Return the price list without waiting whenever one is already cached.

    A fresh list returns at once. An expired list also returns at once and
    refreshes in the background. Only a key that has never been loaded (the
    on-demand case) waits for the network. ``force`` always fetches.
    """
    if not api_key or not base_url:
        return {}
    if not force:
        cached = _fresh(api_key, base_url)
        if cached is not None:
            return cached
        stale = _cached_any(api_key, base_url)
        if stale is not None:
            refresh_in_background(api_key, base_url, timeout)
            return stale
    _store(api_key, base_url, _fetch_pricing(base_url, api_key, timeout))
    return _cached_any(api_key, base_url) or {}


def refresh_in_background(api_key: str, base_url: str, timeout: float = 8.0) -> bool:
    """Fetch the price list on a daemon thread. One fetch per key at a time."""
    if not api_key or not base_url:
        return False
    key = _cache_key(api_key, base_url)
    with _inflight_lock:
        if key in _inflight:
            return False
        _inflight.add(key)

    def run() -> None:
        try:
            load_prices(api_key, base_url, timeout, force=True)
        except Exception:  # noqa: BLE001 - prices are best-effort
            pass
        finally:
            with _inflight_lock:
                _inflight.discard(key)

    threading.Thread(target=run, name="superqode-doubleword-prices", daemon=True).start()
    return True


def warm_tariffs(api_key: str, base_url: str) -> None:
    """Never blocks. Starts a background fetch when the list is missing or old.

    The request that triggered this goes out immediately; until the list
    lands, cost uses the built-in catalog price for that model.
    """
    if _fresh(api_key, base_url) is None:
        refresh_in_background(api_key, base_url)


def prices_pending(api_key: str, base_url: str) -> bool:
    """True while a background price fetch for this key is still running."""
    if not api_key or not base_url:
        return False
    with _inflight_lock:
        return _cache_key(api_key, base_url) in _inflight


def _selectable(model_id: str) -> bool:
    from superqode.providers.models import is_non_chat_text

    return bool(model_id.strip()) and not is_non_chat_text(model_id)


def _chat_ids_from(prices: dict[str, ModelPrices]) -> list[str]:
    return sorted(
        model_id
        for model_id, row in prices.items()
        if row.realtime is not None and _selectable(model_id)
    )


def cached_chat_ids(
    provider_id: str,
    base_url: str,
    api_key: str,
    timeout: float = 8.0,
    *,
    block: bool = True,
    force: bool = False,
) -> list[str]:
    """Chat model ids this Doubleword key can call on the realtime tier.

    ``block=False`` reads a list already fetched and does not call Doubleword.
    Connect passes ``block=True`` and ``force=True`` when the person opens
    Doubleword, and waits for that call before showing the picker.
    """
    del provider_id
    if not api_key or not base_url:
        return []
    if not block:
        return _chat_ids_from(_cached_any(api_key, base_url) or {})
    return _chat_ids_from(load_prices(api_key, base_url, timeout, force=force))


def listed_chat_ids(timeout: float = 15.0) -> list[str]:
    """Realtime chat ids for the configured Doubleword key.

    Empty when no key is set. ``superqode providers models doubleword`` waits
    for this list so a model Doubleword just shipped is visible.
    """
    from superqode.providers.credentials import provider_api_key
    from superqode.providers.dynamic import resolve_base_url, resolve_provider_def

    definition = resolve_provider_def("doubleword")
    if definition is None:
        return []
    key = provider_api_key(definition) or ""
    base = resolve_base_url(definition) or definition.default_base_url or ""
    if not key or not base:
        return []
    return cached_chat_ids("doubleword", base, key, timeout, block=True, force=True)


def non_realtime_ids(api_key: str, base_url: str) -> set[str]:
    """Models the last price list published only for async or batch."""
    cached = _cached_any(api_key, base_url)
    if not cached:
        return set()
    return {model_id for model_id, row in cached.items() if row.realtime is None}


def _prices_for(model_id: str) -> ModelPrices | None:
    text = (model_id or "").strip()
    if text.lower().startswith("openai/"):
        text = text.split("/", 1)[1]
    # Expired lists still answer: a background refresh replaces them, and an
    # old tariff is closer to the bill than no tariff.
    for _key, (_fetched, catalog) in list(_cache.items()):
        row = catalog.get(text)
        if row is not None:
            return row
    return None


def realtime_prices(model_id: str) -> tuple[float, float, float] | None:
    """Input, output, and cache-read USD per million tokens, when a list is cached."""
    row = _prices_for(model_id)
    tariff = row.realtime if row else None
    if tariff is None:
        return None
    return (
        tariff.input_per_million,
        tariff.output_per_million,
        tariff.cache_read_per_million,
    )


def price_summary(model_id: str) -> dict[str, dict[str, float]]:
    """Realtime and flex input/output USD per million tokens from the cached list.

    Empty when no live list has been read for this process.
    """
    row = _prices_for(model_id)
    if row is None:
        return {}
    summary: dict[str, dict[str, float]] = {}
    for name, tariff in (("realtime", row.realtime), ("flex", row.flex)):
        if tariff is not None:
            summary[name] = {
                "input": round(tariff.input_per_million, 6),
                "output": round(tariff.output_per_million, 6),
            }
    return summary


def explicit_cache_ready(model_id: str, messages: list) -> bool:
    """True when this model bills explicit cache writes and the prefix is long enough.

    A marker opts the request out of implicit caching. Short prompts and
    ``SUPERQODE_DOUBLEWORD_CACHE=implicit`` keep the implicit path. The
    character floor tracks the model's published minimum prefix, at about
    four characters per token.
    """
    if cache_mode() == "implicit":
        return False
    row = _prices_for(model_id)
    tariff = row.realtime or row.flex if row else None
    if tariff is None or not tariff.explicit_cache:
        return False
    characters = 0
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str):
            characters += len(content)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and isinstance(block.get("text"), str):
                    characters += len(block["text"])
    return characters >= tariff.min_prefix_tokens * 4


def cache_control_marker(model_id: str, messages: list) -> dict[str, str] | None:
    """Return the Doubleword ``cache_control`` marker for this request, or ``None``."""
    mode = cache_mode()
    if mode == "implicit" or not explicit_cache_ready(model_id, messages):
        return None
    return {"type": "ephemeral", "ttl": mode}


def _fallback_tariff(model_id: str) -> Tariff | None:
    """Built-in catalog price, used only until the live list has loaded."""
    try:
        from superqode.providers.models import get_model_info

        text = (model_id or "").strip()
        if text.lower().startswith("openai/"):
            text = text.split("/", 1)[1]
        info = get_model_info("doubleword", text)
    except Exception:  # noqa: BLE001 - catalog lookup is optional
        return None
    if info is None or not (info.input_price or info.output_price):
        return None
    cached = info.cached_input_price
    return Tariff(
        input_per_million=float(info.input_price or 0),
        output_per_million=float(info.output_price or 0),
        cache_read_per_million=float(cached if cached is not None else info.input_price or 0),
        cache_write_per_million=float(info.input_price or 0),
        min_prefix_tokens=1024,
        explicit_cache=False,
    )


def tariff_for_request(model_id: str) -> Tariff | None:
    row = _prices_for(model_id)
    if row is None:
        return _fallback_tariff(model_id)
    if active_service_tier() == "flex" and row.flex is not None:
        return row.flex
    return row.realtime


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
    if isinstance(details, dict):
        return _usage_number(details, "cached_tokens")
    return _usage_number(details, "cached_tokens") if details is not None else 0


def _cache_writes(usage: object) -> int:
    return _usage_number(usage, "cache_creation_input_tokens")


def price_usage(model_id: str, usage: object):
    """Cost a Doubleword response from its tariff. ``None`` when no tariff is cached."""
    from superqode.providers.gateway.base import Cost

    tariff = tariff_for_request(model_id)
    if tariff is None or usage is None:
        return None
    prompt = _usage_number(usage, "prompt_tokens") or _usage_number(usage, "input_tokens")
    completion = _usage_number(usage, "completion_tokens") or _usage_number(usage, "output_tokens")
    reads = min(_cache_reads(usage), prompt)
    writes = min(_cache_writes(usage), max(0, prompt - reads))
    fresh = max(0, prompt - reads - writes)
    mode = cache_mode()
    if mode == "1h" and tariff.cache_write_1h_per_million is not None:
        write_price = tariff.cache_write_1h_per_million
    elif mode == "5m" and tariff.cache_write_5m_per_million is not None:
        write_price = tariff.cache_write_5m_per_million
    elif mode == "implicit":
        write_price = tariff.input_per_million
    else:
        write_price = tariff.cache_write_per_million
    input_cost = (
        fresh * tariff.input_per_million
        + reads * tariff.cache_read_per_million
        + writes * write_price
    ) / 1_000_000
    output_cost = completion * tariff.output_per_million / 1_000_000
    return Cost(
        input_cost=input_cost,
        output_cost=output_cost,
        total_cost=input_cost + output_cost,
    )


def shape_request(request_kwargs: dict, model: str, reasoning_effort: str | None) -> None:
    """Add the async tier, Ergo's output floor, and stream usage to one request."""
    if active_service_tier() == "flex":
        extra = dict(request_kwargs.get("extra_body") or {})
        extra["service_tier"] = "flex"
        request_kwargs["extra_body"] = extra
        timeout = request_kwargs.get("timeout")
        if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
            if 0 < timeout < FLEX_MIN_TIMEOUT_SECONDS:
                request_kwargs["timeout"] = FLEX_MIN_TIMEOUT_SECONDS
    effort = str(reasoning_effort or request_kwargs.get("reasoning_effort") or "").lower()
    # LiteLLM runs with drop_params=True and does not know Doubleword model ids,
    # so a top-level reasoning_effort is silently removed before the request is
    # sent. extra_body reaches the wire unchanged, which keeps "none" working.
    if "reasoning_effort" in request_kwargs:
        extra = dict(request_kwargs.get("extra_body") or {})
        extra.setdefault("reasoning_effort", request_kwargs.pop("reasoning_effort"))
        request_kwargs["extra_body"] = extra
    cap = request_kwargs.get("max_tokens")
    if is_ergo(model) and effort not in {"off", "none"} and isinstance(cap, int):
        if 0 < cap < ERGO_MIN_COMPLETION_TOKENS:
            request_kwargs["max_tokens"] = ERGO_MIN_COMPLETION_TOKENS
    if request_kwargs.get("stream"):
        options = dict(request_kwargs.get("stream_options") or {})
        options["include_usage"] = True
        request_kwargs["stream_options"] = options
