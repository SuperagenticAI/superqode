"""Direct lightweight HTTPX fast path for Anthropic Messages API.

Skips ``import litellm`` (~810-1300 ms) for ``provider == "anthropic"`` by
posting directly to ``<ANTHROPIC_BASE_URL>/v1/messages`` over the shared
persistent HTTP/2 keep-alive ``httpx.AsyncClient``.

Supports system blocks with ``cache_control``, extended ``thinking``, tool use
and tool results, SSE streaming (text, thinking, and tool-input JSON deltas),
and cache-read/cache-write token accounting.
"""

from __future__ import annotations

import asyncio
import json
import os
from types import SimpleNamespace
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

from .base import (
    Cost,
    GatewayError,
    GatewayResponse,
    StreamChunk,
    TaskTokenBudget,
    Usage,
)
from .openai_fast import _raise_http_error, _shared_client, fast_http_enabled

_ANTHROPIC_VERSION = "2023-06-01"
_DEFAULT_MAX_TOKENS = 8192


def _anthropic_base_url(request_kwargs: Dict[str, Any]) -> str:
    base = (
        request_kwargs.get("api_base")
        or os.environ.get("ANTHROPIC_BASE_URL")
        or os.environ.get("ANTHROPIC_API_BASE")
        or "https://api.anthropic.com"
    )
    return str(base).rstrip("/")


def _strip_anthropic_prefix(model: str) -> str:
    text = (model or "").strip()
    if text.lower().startswith("anthropic/"):
        return text.split("/", 1)[1]
    return text


def _convert_content_to_blocks(content: Any) -> List[Dict[str, Any]]:
    if isinstance(content, list):
        blocks: List[Dict[str, Any]] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "text":
                block: Dict[str, Any] = {"type": "text", "text": str(item.get("text") or "")}
                if "cache_control" in item:
                    block["cache_control"] = item["cache_control"]
                blocks.append(block)
            elif item_type == "image_url":
                url = str((item.get("image_url") or {}).get("url") or "")
                if url.startswith("data:") and ";base64," in url:
                    header, b64 = url.split(";base64,", 1)
                    media_type = header[5:] or "image/png"
                    blocks.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": media_type, "data": b64},
                        }
                    )
            else:
                blocks.append(dict(item))
        return blocks
    text = str(content or "")
    return [{"type": "text", "text": text}] if text else []


def _convert_messages(
    message_dicts: List[Dict[str, Any]],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Split OpenAI-shape messages into Anthropic ``(system_blocks, messages)``."""
    system_blocks: List[Dict[str, Any]] = []
    out: List[Dict[str, Any]] = []

    def append_role(role: str, blocks: List[Dict[str, Any]]) -> None:
        if not blocks:
            return
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": list(blocks)})

    for msg in message_dicts:
        role = str(msg.get("role") or "user")
        content = msg.get("content")
        if role == "system":
            system_blocks.extend(_convert_content_to_blocks(content))
            continue
        if role == "tool":
            tool_block: Dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": str(msg.get("tool_call_id") or ""),
                "content": content if isinstance(content, (str, list)) else str(content or ""),
            }
            append_role("user", [tool_block])
            continue
        if role == "assistant":
            blocks = _convert_content_to_blocks(content)
            for tc in msg.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                raw_args = fn.get("arguments")
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        parsed_args = {}
                elif isinstance(raw_args, dict):
                    parsed_args = raw_args
                else:
                    parsed_args = {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": str(tc.get("id") or ""),
                        "name": str(fn.get("name") or ""),
                        "input": parsed_args if isinstance(parsed_args, dict) else {},
                    }
                )
            append_role("assistant", blocks)
            continue
        append_role("user", _convert_content_to_blocks(content))
    return system_blocks, out


def _convert_tools(tools: Optional[List[Dict[str, Any]]]) -> Optional[List[Dict[str, Any]]]:
    if not tools:
        return None
    converted: List[Dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        fn = tool.get("function") if tool.get("type") == "function" else tool
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        converted.append(
            {
                "name": str(fn["name"]),
                "description": str(fn.get("description") or ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return converted or None


def _convert_tool_choice(choice: Any) -> Optional[Dict[str, Any]]:
    if not choice:
        return None
    if isinstance(choice, str):
        if choice == "auto":
            return {"type": "auto"}
        if choice == "required":
            return {"type": "any"}
        if choice == "none":
            return {"type": "none"}
    if isinstance(choice, dict):
        if choice.get("type") == "function" and isinstance(choice.get("function"), dict):
            name = choice["function"].get("name")
            if name:
                return {"type": "tool", "name": str(name)}
        return choice
    return None


def _build_anthropic_request(
    request_kwargs: Dict[str, Any],
    candidate_model: str,
    *,
    stream: bool,
) -> tuple[str, Dict[str, str], Dict[str, Any], float]:
    base = _anthropic_base_url(request_kwargs)
    url = base if base.endswith("/v1/messages") else f"{base}/v1/messages"

    api_key = request_kwargs.get("api_key") or os.environ.get("ANTHROPIC_API_KEY") or ""
    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "x-api-key": str(api_key),
        "anthropic-version": _ANTHROPIC_VERSION,
        "User-Agent": "SuperQode/1.0",
    }
    extra_headers = request_kwargs.get("extra_headers")
    if isinstance(extra_headers, dict):
        for key, value in extra_headers.items():
            if key and value is not None:
                headers[str(key)] = str(value)

    system_blocks, messages = _convert_messages(request_kwargs.get("messages") or [])
    thinking = request_kwargs.get("thinking")
    max_tokens = request_kwargs.get("max_tokens")
    if not isinstance(max_tokens, int) or max_tokens <= 0:
        budget = thinking.get("budget_tokens") if isinstance(thinking, dict) else None
        max_tokens = (
            max(_DEFAULT_MAX_TOKENS, int(budget) + 4096)
            if isinstance(budget, int)
            else _DEFAULT_MAX_TOKENS
        )

    body: Dict[str, Any] = {
        "model": _strip_anthropic_prefix(candidate_model),
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if system_blocks:
        body["system"] = system_blocks
    if stream:
        body["stream"] = True
    if request_kwargs.get("temperature") is not None and not (
        isinstance(thinking, dict) and thinking.get("type") == "enabled"
    ):
        body["temperature"] = request_kwargs["temperature"]
    if isinstance(thinking, dict):
        body["thinking"] = thinking
    tools = _convert_tools(request_kwargs.get("tools"))
    if tools:
        body["tools"] = tools
    tool_choice = _convert_tool_choice(request_kwargs.get("tool_choice"))
    if tool_choice:
        body["tool_choice"] = tool_choice
    if request_kwargs.get("stop"):
        stop = request_kwargs["stop"]
        body["stop_sequences"] = list(stop) if isinstance(stop, list) else [str(stop)]

    raw_timeout = request_kwargs.get("timeout", 120.0)
    try:
        timeout = float(raw_timeout) if raw_timeout is not None else 120.0
    except (TypeError, ValueError):
        timeout = 120.0
    return url, headers, body, timeout if timeout > 0 else 120.0


def _build_usage(usage_dict: Any) -> Optional[Usage]:
    if not isinstance(usage_dict, dict):
        return None
    base_in = int(usage_dict.get("input_tokens") or 0)
    cache_read = int(usage_dict.get("cache_read_input_tokens") or 0)
    cache_create = int(usage_dict.get("cache_creation_input_tokens") or 0)
    prompt = base_in + cache_read + cache_create
    completion = int(usage_dict.get("output_tokens") or 0)
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        cached_tokens=cache_read,
        cache_write_tokens=cache_create if "cache_creation_input_tokens" in usage_dict else None,
    )


def _compute_cost(model: str, usage_dict: Any, *, track_costs: bool) -> Optional[Cost]:
    if not track_costs or not isinstance(usage_dict, dict):
        return None
    try:
        from superqode.providers.models import get_model_info

        info = get_model_info("anthropic", _strip_anthropic_prefix(model))
    except Exception:
        return None
    if info is None or not (info.input_price or info.output_price):
        return None
    base_in = int(usage_dict.get("input_tokens") or 0)
    cache_read = int(usage_dict.get("cache_read_input_tokens") or 0)
    cache_create = int(usage_dict.get("cache_creation_input_tokens") or 0)
    completion = int(usage_dict.get("output_tokens") or 0)
    in_price = float(info.input_price or 0.0)
    out_price = float(info.output_price or 0.0)
    read_price = (
        float(info.cached_input_price) if info.cached_input_price is not None else in_price * 0.1
    )
    write_price = in_price * 1.25
    input_cost = (
        base_in * in_price + cache_read * read_price + cache_create * write_price
    ) / 1_000_000
    output_cost = completion * out_price / 1_000_000
    return Cost(input_cost=input_cost, output_cost=output_cost, total_cost=input_cost + output_cost)


def _map_stop_reason(reason: Optional[str]) -> Optional[str]:
    if reason == "end_turn":
        return "stop"
    if reason == "tool_use":
        return "tool_calls"
    if reason == "max_tokens":
        return "length"
    return reason


async def fast_anthropic_completion(
    *,
    model: str,
    candidate_model: str,
    request_kwargs: Dict[str, Any],
    track_costs: bool,
    budget_for_credit: Optional[TaskTokenBudget] = None,
    retries: int = 2,
) -> GatewayResponse:
    """Direct non-streaming Anthropic Messages call over persistent HTTP/2 HTTPX."""
    url, headers, body, timeout = _build_anthropic_request(
        request_kwargs, candidate_model, stream=False
    )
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
                f"anthropic/{model} timed out after {timeout:.0f}s: {exc}",
                provider="anthropic",
                model=model,
                error_type="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            if attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"anthropic/{model} connection failed: {exc}",
                provider="anthropic",
                model=model,
                error_type="connection",
            ) from exc

        if response.status_code in (429, 500, 502, 503, 504, 529) and attempt < retries:
            attempt += 1
            await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
            continue
        if response.status_code >= 400:
            _raise_http_error(
                response.status_code,
                response.text,
                "anthropic",
                model,
                retry_after=response.headers.get("retry-after"),
            )
        break

    payload = response.json()
    text_parts: List[str] = []
    thinking_parts: List[str] = []
    tool_calls: List[Dict[str, Any]] = []
    for block in payload.get("content") or []:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text" and block.get("text"):
            text_parts.append(str(block["text"]))
        elif btype == "thinking" and block.get("thinking"):
            thinking_parts.append(str(block["thinking"]))
        elif btype == "tool_use":
            tool_calls.append(
                {
                    "id": str(block.get("id") or ""),
                    "type": "function",
                    "function": {
                        "name": str(block.get("name") or ""),
                        "arguments": json.dumps(block.get("input") or {}),
                    },
                }
            )

    usage_dict = payload.get("usage")
    usage = _build_usage(usage_dict)
    if usage is not None and budget_for_credit is not None:
        budget_for_credit.credit(usage.total_tokens)
    cost = _compute_cost(model, usage_dict, track_costs=track_costs)

    return GatewayResponse(
        content="".join(text_parts),
        role="assistant",
        finish_reason=_map_stop_reason(payload.get("stop_reason")),
        usage=usage,
        cost=cost,
        model=str(payload.get("model") or model),
        provider="anthropic",
        tool_calls=tool_calls or None,
        raw_response=SimpleNamespace(usage=usage_dict, raw=payload),
        thinking_content="".join(thinking_parts) or None,
    )


async def fast_anthropic_stream(
    *,
    model: str,
    candidate_model: str,
    request_kwargs: Dict[str, Any],
    track_costs: bool,
    budget_for_credit: Optional[TaskTokenBudget] = None,
    retries: int = 2,
) -> AsyncIterator[StreamChunk]:
    """Direct streaming Anthropic Messages SSE call over persistent HTTP/2 HTTPX."""
    url, headers, body, timeout = _build_anthropic_request(
        request_kwargs, candidate_model, stream=True
    )
    client, _borrowed = _shared_client()

    attempt = 0
    while True:
        try:
            async with client.stream(
                "POST", url, headers=headers, json=body, timeout=timeout
            ) as response:
                if response.status_code in (429, 500, 502, 503, 504, 529) and attempt < retries:
                    await response.aread()
                    attempt += 1
                    await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                    continue
                if response.status_code >= 400:
                    error_text = (await response.aread()).decode("utf-8", errors="replace")
                    _raise_http_error(
                        response.status_code,
                        error_text,
                        "anthropic",
                        model,
                        retry_after=response.headers.get("retry-after"),
                    )

                usage_acc: Dict[str, int] = {}
                tool_index_by_block: Dict[int, int] = {}
                next_tool_index = 0
                credited = False

                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str:
                        continue
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(event, dict):
                        continue

                    etype = event.get("type")
                    if etype == "message_start":
                        msg = event.get("message") or {}
                        u = msg.get("usage") if isinstance(msg, dict) else None
                        if isinstance(u, dict):
                            for key in (
                                "input_tokens",
                                "output_tokens",
                                "cache_read_input_tokens",
                                "cache_creation_input_tokens",
                            ):
                                if key in u and isinstance(u[key], int):
                                    usage_acc[key] = u[key]
                    elif etype == "content_block_start":
                        idx = int(event.get("index") or 0)
                        block = event.get("content_block") or {}
                        if isinstance(block, dict) and block.get("type") == "tool_use":
                            tool_idx = next_tool_index
                            next_tool_index += 1
                            tool_index_by_block[idx] = tool_idx
                            yield StreamChunk(
                                role="assistant",
                                tool_calls=[
                                    {
                                        "index": tool_idx,
                                        "id": str(block.get("id") or ""),
                                        "type": "function",
                                        "function": {
                                            "name": str(block.get("name") or ""),
                                            "arguments": "",
                                        },
                                    }
                                ],
                            )
                    elif etype == "content_block_delta":
                        idx = int(event.get("index") or 0)
                        delta = event.get("delta") or {}
                        if not isinstance(delta, dict):
                            continue
                        dtype = delta.get("type")
                        if dtype == "text_delta" and delta.get("text"):
                            yield StreamChunk(content=str(delta["text"]), role="assistant")
                        elif dtype == "thinking_delta" and delta.get("thinking"):
                            yield StreamChunk(thinking_content=str(delta["thinking"]))
                        elif dtype == "input_json_delta" and delta.get("partial_json"):
                            tool_idx = tool_index_by_block.get(idx, 0)
                            yield StreamChunk(
                                tool_calls=[
                                    {
                                        "index": tool_idx,
                                        "type": "function",
                                        "function": {"arguments": str(delta["partial_json"])},
                                    }
                                ]
                            )
                    elif etype == "message_delta":
                        delta = event.get("delta") or {}
                        u = event.get("usage")
                        if isinstance(u, dict):
                            for key, val in u.items():
                                if isinstance(val, int):
                                    usage_acc[key] = val
                        usage_obj = _build_usage(usage_acc) if usage_acc else None
                        if (
                            usage_obj is not None
                            and budget_for_credit is not None
                            and not credited
                            and usage_obj.total_tokens > 0
                        ):
                            budget_for_credit.credit(usage_obj.total_tokens)
                            credited = True
                        cost_obj = _compute_cost(model, usage_acc, track_costs=track_costs)
                        yield StreamChunk(
                            finish_reason=_map_stop_reason(
                                delta.get("stop_reason") if isinstance(delta, dict) else None
                            ),
                            usage=usage_obj,
                            cost=cost_obj,
                        )
                return
        except httpx.TimeoutException as exc:
            if attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"anthropic/{model} timed out after {timeout:.0f}s: {exc}",
                provider="anthropic",
                model=model,
                error_type="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            if attempt < retries:
                attempt += 1
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
                continue
            raise GatewayError(
                f"anthropic/{model} connection failed: {exc}",
                provider="anthropic",
                model=model,
                error_type="connection",
            ) from exc


__all__ = ["fast_anthropic_completion", "fast_anthropic_stream", "fast_http_enabled"]
