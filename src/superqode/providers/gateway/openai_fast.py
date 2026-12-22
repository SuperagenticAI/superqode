"""Direct lightweight httpx fast path for OpenAI-compatible chat completions.

Importing ``litellm`` costs ~800-1300 ms on every cold CLI command and every
isolated desktop worker process. Standard OpenAI-compatible providers
(Doubleword, Amazon Bedrock API key, OpenRouter, Z.AI, Qwen/Alibaba, Meta,
Together, Fireworks, Baseten, Modal, etc.) only need a direct POST to
``<api_base>/chat/completions`` over a persistent keep-alive ``httpx.AsyncClient``.

Using this fast path:
- Skips ``import litellm`` completely (~44 ms vs ~810-1316 ms cold start).
- Reuses a persistent HTTP keep-alive pool across all turns in a session
  (zero repeated TCP/TLS handshakes between tool calls).
- Streams SSE deltas directly with zero middleware buffering.

Set ``SUPERQODE_DISABLE_FAST_HTTP=1`` to force LiteLLM for every request.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import weakref
from types import SimpleNamespace
from typing import Any, AsyncIterator, Dict, Optional

import httpx

from .base import (
    AuthenticationError,
    Cost,
    GatewayError,
    GatewayResponse,
    InvalidRequestError,
    ModelNotFoundError,
    RateLimitError,
    StreamChunk,
    TaskTokenBudget,
    Usage,
)

_CLIENTS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = (
    weakref.WeakKeyDictionary()
)

_HTTP_LIMITS = httpx.Limits(
    max_connections=32,
    max_keepalive_connections=16,
    keepalive_expiry=60.0,
)

# Request kwargs forwarded directly into the OpenAI /chat/completions JSON body.
_BODY_FIELDS = (
    "messages",
    "temperature",
    "max_tokens",
    "max_completion_tokens",
    "tools",
    "tool_choice",
    "stream",
    "stream_options",
    "response_format",
    "stop",
    "top_p",
    "seed",
    "presence_penalty",
    "frequency_penalty",
    "reasoning_effort",
    "parallel_tool_calls",
)


def fast_http_enabled() -> bool:
    """True unless disabled via ``SUPERQODE_DISABLE_FAST_HTTP``."""
    raw = os.environ.get("SUPERQODE_DISABLE_FAST_HTTP", "").strip().lower()
    return raw not in {"1", "true", "yes", "on"}


_HTTP2_AVAILABLE = importlib.util.find_spec("h2") is not None


def _shared_client() -> tuple[httpx.AsyncClient, bool]:
    """Return ``(client, borrowed)`` for the current event loop.

    Enables HTTP/2 when ``h2`` is installed for multiplexed streaming over a
    single warm TLS connection. If a caller or test has already installed
    ``litellm.aclient_session``, reuse it so mocked HTTPX transports work
    identically on the fast path.
    """
    litellm_mod = sys.modules.get("litellm")
    if litellm_mod is not None:
        injected = getattr(litellm_mod, "aclient_session", None)
        if isinstance(injected, httpx.AsyncClient):
            return injected, True

    loop = asyncio.get_running_loop()
    client = _CLIENTS.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            limits=_HTTP_LIMITS,
            http2=_HTTP2_AVAILABLE,
            follow_redirects=True,
        )
        _CLIENTS[loop] = client
    return client, False


def _strip_openai_prefix(model: str) -> str:
    text = (model or "").strip()
    lower = text.lower()
    for prefix in ("openai/", "openrouter/", "deepseek/"):
        if lower.startswith(prefix):
            return text.split("/", 1)[1]
    return text


def _build_request(
    request_kwargs: Dict[str, Any],
    candidate_model: str,
    *,
    stream: bool,
) -> tuple[str, Dict[str, str], Dict[str, Any], float]:
    api_base = str(request_kwargs.get("api_base") or "").rstrip("/")
    url = f"{api_base}/chat/completions"

    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "User-Agent": "SuperQode/1.0",
    }
    api_key = request_kwargs.get("api_key")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    extra_headers = request_kwargs.get("extra_headers")
    if isinstance(extra_headers, dict):
        for key, value in extra_headers.items():
            if key and value is not None:
                headers[str(key)] = str(value)

    body: Dict[str, Any] = {"model": _strip_openai_prefix(candidate_model)}
    for field in _BODY_FIELDS:
        if field in request_kwargs and request_kwargs[field] is not None:
            body[field] = request_kwargs[field]
    if stream:
        body["stream"] = True
        # Request terminal usage chunk universally so token & cost accounting
        # (and SUPERQODE_MAX_SESSION_COST_USD) work on every OpenAI-compatible host.
        opts = dict(body.get("stream_options") or {})
        opts.setdefault("include_usage", True)
        body["stream_options"] = opts

    extra_body = request_kwargs.get("extra_body")
    if isinstance(extra_body, dict):
        for key, value in extra_body.items():
            if value is not None:
                body[key] = value

    raw_timeout = request_kwargs.get("timeout", 120.0)
    try:
        timeout = float(raw_timeout) if raw_timeout is not None else 120.0
    except (TypeError, ValueError):
        timeout = 120.0
    if timeout <= 0:
        timeout = 120.0
    return url, headers, body, timeout


def _extract_cached_tokens(usage_dict: Dict[str, Any]) -> int:
    for key in ("cached_tokens", "cache_read_input_tokens", "cache_read", "cacheRead"):
        raw = usage_dict.get(key)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
            return int(raw)
    for details_key in ("prompt_tokens_details", "input_tokens_details"):
        details = usage_dict.get(details_key)
        if isinstance(details, dict):
            raw = details.get("cached_tokens")
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
                return int(raw)
    return 0


def _usage_count(usage_dict: Dict[str, Any], *names: str) -> int:
    """First positive integer among usage aliases. Zero when none are set."""
    for name in names:
        raw = usage_dict.get(name)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
            return int(raw)
    return 0


def _build_usage(usage_dict: Any) -> Optional[Usage]:
    if not isinstance(usage_dict, dict):
        return None
    prompt = _usage_count(usage_dict, "prompt_tokens", "input_tokens")
    completion = _usage_count(usage_dict, "completion_tokens", "output_tokens")
    total = _usage_count(usage_dict, "total_tokens")
    if total <= 0:
        total = prompt + completion
    details = usage_dict.get("completion_tokens_details") or usage_dict.get("output_tokens_details")
    reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
    return Usage(
        reasoning_tokens=reasoning
        if type(reasoning) is int and 0 <= reasoning <= completion
        else None,
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        cached_tokens=_extract_cached_tokens(usage_dict),
    )


def _compute_cost(
    provider: str, model: str, usage_dict: Any, *, track_costs: bool
) -> Optional[Cost]:
    if not track_costs or not isinstance(usage_dict, dict):
        return None
    if provider == "doubleword":
        from superqode.providers.doubleword import price_usage

        return price_usage(model, usage_dict)
    # Providers like OpenRouter return exact USD cost directly in usage.cost.
    reported = usage_dict.get("cost")
    if isinstance(reported, (int, float)) and not isinstance(reported, bool) and reported >= 0:
        return Cost(total_cost=float(reported), reported=True)
    if provider == "amazon":
        from superqode.providers.amazon import price_usage

        return price_usage(model, usage_dict)
    # Provider-agnostic catalog fallback so cost tracking & USD guardrails work
    # across OpenRouter, OpenAI, DeepSeek, Qwen, Z.AI, and every other host.
    try:
        from superqode.providers.models import get_model_info

        info = get_model_info(provider, _strip_openai_prefix(model))
    except Exception:
        return None
    if info is None or not (info.input_price or info.output_price):
        return None
    prompt = _usage_count(usage_dict, "prompt_tokens", "input_tokens")
    completion = _usage_count(usage_dict, "completion_tokens", "output_tokens")
    reads = min(_extract_cached_tokens(usage_dict), prompt)
    fresh = max(0, prompt - reads)
    in_price = float(info.input_price or 0.0)
    out_price = float(info.output_price or 0.0)
    cached_price = (
        float(info.cached_input_price) if info.cached_input_price is not None else in_price
    )
    input_cost = (fresh * in_price + reads * cached_price) / 1_000_000
    output_cost = completion * out_price / 1_000_000
    return Cost(input_cost=input_cost, output_cost=output_cost, total_cost=input_cost + output_cost)


def _raise_http_error(
    status: int, body_text: str, provider: str, model: str, retry_after: Optional[str] = None
) -> None:
    detail = body_text.strip()
    try:
        parsed = json.loads(detail)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and err.get("message"):
                detail = str(err["message"])
            elif isinstance(err, str) and err:
                detail = err
            elif parsed.get("message"):
                detail = str(parsed["message"])
    except Exception:
        pass
    if len(detail) > 600:
        detail = detail[:600] + "..."
    message = f"{provider}/{model} returned HTTP {status}: {detail or 'request failed'}"
    if status in (401, 403):
        raise AuthenticationError(
            message, provider=provider, model=model, error_type="authentication", status_code=status
        )
    if status == 404:
        raise ModelNotFoundError(
            message,
            provider=provider,
            model=model,
            error_type="model_not_found",
            status_code=status,
        )
    if status == 429:
        retry_int = None
        if retry_after:
            try:
                retry_int = int(float(retry_after))
            except ValueError:
                retry_int = None
        raise RateLimitError(
            message,
            provider=provider,
            model=model,
            error_type="rate_limit",
            status_code=status,
            retry_after=retry_int,
        )
    if status in (400, 422):
        raise InvalidRequestError(
            message,
            provider=provider,
            model=model,
            error_type="invalid_request",
            status_code=status,
        )
    raise GatewayError(
        message, provider=provider, model=model, error_type="api_error", status_code=status
    )


def _normalize_tool_calls(
    raw_calls: Any, *, streaming: bool = False
) -> Optional[list[Dict[str, Any]]]:
    if not isinstance(raw_calls, list) or not raw_calls:
        return None
    normalized: list[Dict[str, Any]] = []
    for item in raw_calls:
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if isinstance(item.get("function"), dict) else {}
        # In SSE the name may arrive before any arguments. A synthetic "{}"
        # here would corrupt the following fragments when the loop joins them.
        arguments = fn.get("arguments")
        if not isinstance(arguments, str):
            arguments = "" if streaming and arguments is None else json.dumps(arguments or {})
        entry: Dict[str, Any] = {
            "id": item.get("id") or "",
            "type": item.get("type") or "function",
            "function": {
                "name": fn.get("name") or "",
                "arguments": arguments,
            },
        }
        if "index" in item:
            entry["index"] = item["index"]
        if streaming and not entry["id"]:
            entry.pop("id")
        normalized.append(entry)
    return normalized or None


async def fast_chat_completion(
    *,
    provider: str,
    model: str,
    candidate_model: str,
    request_kwargs: Dict[str, Any],
    track_costs: bool,
    budget_for_credit: Optional[TaskTokenBudget] = None,
    retries: int = 2,
) -> GatewayResponse:
    """Direct non-streaming OpenAI-compatible chat completion over persistent HTTPX."""
    url, headers, body, timeout = _build_request(request_kwargs, candidate_model, stream=False)
    client, _borrowed = _shared_client()

    attempt = 0
    while True:
        try:
            response = await client.post(url, headers=headers, json=body, timeout=timeout)
        except httpx.TimeoutException as exc:
            if attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"{provider}/{model} timed out after {timeout:.0f}s: {exc}",
                provider=provider,
                model=model,
                error_type="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            if attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"{provider}/{model} connection failed: {exc}",
                provider=provider,
                model=model,
                error_type="connection",
            ) from exc

        if response.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            attempt += 1
            await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
            continue
        if response.status_code >= 400:
            _raise_http_error(
                response.status_code,
                response.text,
                provider,
                model,
                retry_after=response.headers.get("retry-after"),
            )
        break

    payload = response.json()
    choices = payload.get("choices") or []
    choice = choices[0] if choices else {}
    message = choice.get("message") if isinstance(choice, dict) else {}
    message = message if isinstance(message, dict) else {}

    content = message.get("content") or ""
    if not isinstance(content, str):
        content = str(content)
    tool_calls = _normalize_tool_calls(message.get("tool_calls"))
    thinking_content = message.get("reasoning_content") or message.get("thinking") or None
    if not content.strip() and not tool_calls:
        content = (
            f"⚠️ Model '{provider}/{model}' returned an empty response.\n\n"
            "This usually means:\n"
            "• The model is not properly configured or available\n"
            "• The model may be overloaded or rate-limited\n"
            "• Check that the model exists and is accessible\n\n"
            "Try using a different model or check your provider configuration."
        )

    usage_dict = payload.get("usage")
    usage = _build_usage(usage_dict)
    if usage is not None and budget_for_credit is not None:
        budget_for_credit.credit(usage.total_tokens)
    cost = _compute_cost(provider, model, usage_dict, track_costs=track_costs)

    return GatewayResponse(
        content=content,
        role=str(message.get("role") or "assistant"),
        finish_reason=choice.get("finish_reason") if isinstance(choice, dict) else None,
        usage=usage,
        cost=cost,
        model=str(payload.get("model") or model),
        provider=provider,
        tool_calls=tool_calls,
        raw_response=SimpleNamespace(usage=usage_dict, raw=payload),
        thinking_content=thinking_content,
    )


async def fast_stream_completion(
    *,
    provider: str,
    model: str,
    candidate_model: str,
    request_kwargs: Dict[str, Any],
    track_costs: bool,
    budget_for_credit: Optional[TaskTokenBudget] = None,
    retries: int = 2,
) -> AsyncIterator[StreamChunk]:
    """Direct streaming SSE OpenAI-compatible chat completion over persistent HTTPX."""
    url, headers, body, timeout = _build_request(request_kwargs, candidate_model, stream=True)
    client, _borrowed = _shared_client()

    # Retrying after yielding a partial call would splice two model responses.
    emitted = False
    attempt = 0
    while True:
        try:
            async with client.stream(
                "POST", url, headers=headers, json=body, timeout=timeout
            ) as response:
                if response.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    await response.aread()
                    attempt += 1
                    await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                    continue
                if response.status_code >= 400:
                    error_text = (await response.aread()).decode("utf-8", errors="replace")
                    _raise_http_error(
                        response.status_code,
                        error_text,
                        provider,
                        model,
                        retry_after=response.headers.get("retry-after"),
                    )

                credited = False
                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if line.startswith("data:"):
                        data_str = line[5:].strip()
                    else:
                        continue
                    if not data_str or data_str == "[DONE]":
                        if data_str == "[DONE]":
                            break
                        continue
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(chunk, dict):
                        continue

                    usage_dict = chunk.get("usage")
                    usage_obj = _build_usage(usage_dict)
                    if (
                        usage_obj is not None
                        and budget_for_credit is not None
                        and not credited
                        and usage_obj.total_tokens > 0
                    ):
                        budget_for_credit.credit(usage_obj.total_tokens)
                        credited = True
                    cost_obj = _compute_cost(provider, model, usage_dict, track_costs=track_costs)

                    choices = chunk.get("choices") or []
                    if not choices:
                        if usage_obj is not None or cost_obj is not None:
                            emitted = True
                            yield StreamChunk(usage=usage_obj, cost=cost_obj)
                        continue

                    choice = choices[0] if isinstance(choices[0], dict) else {}
                    delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
                    thinking = (
                        delta.get("thinking")
                        or delta.get("reasoning_content")
                        or choice.get("thinking")
                        or None
                    )
                    content = delta.get("content") or ""
                    if not isinstance(content, str):
                        content = str(content)
                    tool_calls = _normalize_tool_calls(delta.get("tool_calls"), streaming=True)

                    emitted = True
                    yield StreamChunk(
                        content=content,
                        role=delta.get("role"),
                        finish_reason=choice.get("finish_reason"),
                        tool_calls=tool_calls,
                        usage=usage_obj,
                        cost=cost_obj,
                        thinking_content=thinking,
                    )
                return
        except httpx.TimeoutException as exc:
            if not emitted and attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"{provider}/{model} timed out after {timeout:.0f}s: {exc}",
                provider=provider,
                model=model,
                error_type="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            if not emitted and attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"{provider}/{model} connection failed: {exc}",
                provider=provider,
                model=model,
                error_type="connection",
            ) from exc
