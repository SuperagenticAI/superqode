"""SuperQode gateway bridge.

Maps SuperQode's LiteLLM gateway onto pi's assistant event stream, so PiPy runs
against every provider SuperQode already supports. This is the breadth path and
the one that makes PiPy usable the day it becomes selectable; native Anthropic
and OpenAI-compatible streams follow behind the same contract.

The gateway is imported lazily so that ``import superqode.pipy`` stays cheap and
free of the provider stack.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import inspect
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from ..messages import (
    AssistantMessage,
    ImageContent,
    Message,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolResultMessage,
    Usage,
    UsageCost,
    UserMessage,
    SystemMessage,
    content_text,
)
from ..provider_events import (
    AssistantDoneEvent,
    AssistantErrorEvent,
    AssistantMessageEvent,
    AssistantStartEvent,
    TextDeltaEvent,
    TextEndEvent,
    TextStartEvent,
    ThinkingDeltaEvent,
    ThinkingEndEvent,
    ThinkingStartEvent,
    ToolCallEndEvent,
    ToolCallStartEvent,
)
from ..signals import is_aborted
from ..stream import Context, Model, StreamOptions
from ..tools.base import AgentTool
from .transform import transform_messages

#: Provider finish reasons mapped onto pi's stop reasons. Anything unknown
#: falls back to ``stop``, which ends the turn cleanly rather than looking like
#: a failure the model should retry.
_STOP_REASONS: dict[str, str] = {
    "stop": "stop",
    "end_turn": "stop",
    "stop_sequence": "stop",
    "length": "length",
    "max_tokens": "length",
    "tool_calls": "toolUse",
    "tool_use": "toolUse",
    "function_call": "toolUse",
}


def map_stop_reason(finish_reason: str | None, *, has_tool_calls: bool) -> str:
    """Translate a provider finish reason into a pi stop reason."""
    mapped: str | None = None
    if finish_reason:
        lowered = finish_reason.lower()
        mapped = _STOP_REASONS.get(lowered)
        if mapped is None and lowered in ("content_filter", "error"):
            mapped = "error"

    if has_tool_calls and mapped in (None, "stop"):
        # Providers disagree about how a tool turn ends. OpenAI says
        # "tool_calls", Anthropic says "tool_use", and Ollama sends a plain
        # "stop" in a chunk after the call itself. A turn carrying tool calls
        # is a tool turn whatever the provider called it.
        #
        # "length" and "error" still win, because a truncated or failed
        # message must keep that reason: the loop refuses to execute tool
        # calls from a length-truncated response.
        return "toolUse"

    return mapped or "stop"


def _tool_definitions(tools: list[AgentTool] | None) -> list[Any]:
    from superqode.providers.gateway.base import ToolDefinition

    return [
        ToolDefinition(
            name=tool.name,
            description=tool.description,
            parameters=dict(tool.parameters),
        )
        for tool in tools or []
    ]


def _gateway_content(content: Any) -> str | list[dict[str, Any]]:
    """Keep multimodal blocks intact and bound attachments before transport."""
    if isinstance(content, str):
        return content
    if not any(isinstance(block, ImageContent) for block in content):
        return content_text(content)
    from superqode.image_input import MAX_IMAGE_BYTES, MAX_IMAGES

    parts: list[dict[str, Any]] = []
    count = 0
    for block in content:
        if isinstance(block, TextContent):
            parts.append({"type": "text", "text": block.text})
        elif isinstance(block, ImageContent):
            count += 1
            if count > MAX_IMAGES:
                raise ValueError(f"At most {MAX_IMAGES} images are supported per message")
            if block.mime_type not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
                raise ValueError(f"Unsupported image MIME type: {block.mime_type}")
            if len(block.data) > ((MAX_IMAGE_BYTES + 2) // 3) * 4:
                raise ValueError("Image exceeds the shared attachment size limit")
            try:
                decoded = base64.b64decode(block.data, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError("Image content is not valid base64") from exc
            if len(decoded) > MAX_IMAGE_BYTES:
                raise ValueError("Image exceeds the shared attachment size limit")
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{block.mime_type};base64,{block.data}"},
                }
            )
    return parts


def _gateway_messages(system_prompt: str, messages: list[Message]) -> list[Any]:
    """Convert a pi transcript into the gateway's chat message shape."""
    from superqode.providers.gateway.base import Message as GatewayMessage

    converted: list[Any] = []
    prompts = [system_prompt] if system_prompt else []
    sections: dict[str, str] = {}
    for message in messages:
        if isinstance(message, SystemMessage):
            if message.text:
                prompts.append(message.text)
            for name, value in (message.sections or {}).items():
                if value is None:
                    sections.pop(name, None)
                else:
                    sections[name] = value
    prompts.extend(sections.values())
    if prompts:
        converted.append(GatewayMessage(role="system", content="\n\n".join(prompts)))

    pending_images = []
    for message in transform_messages(messages):
        if not isinstance(message, ToolResultMessage) and pending_images:
            converted.extend(pending_images)
            pending_images = []
        if isinstance(message, UserMessage):
            converted.append(GatewayMessage(role="user", content=_gateway_content(message.content)))
        elif isinstance(message, AssistantMessage):
            tool_calls = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(dict(call.arguments)),
                    },
                }
                for call in message.tool_calls
            ]
            converted.append(
                GatewayMessage(
                    role="assistant",
                    content=message.text,
                    tool_calls=tool_calls or None,
                    reasoning_content=message.thinking_text or None,
                )
            )
        elif isinstance(message, ToolResultMessage):
            content = _gateway_content(message.content)
            if isinstance(content, list):
                images = [part for part in content if part["type"] == "image_url"]
                text = "\n".join(part["text"] for part in content if part["type"] == "text")
                if images:
                    pending_images.append(
                        GatewayMessage(
                            role="user",
                            content=[
                                {
                                    "type": "text",
                                    "text": f"Images returned by {message.tool_name} (call {message.tool_call_id}).",
                                },
                                *images,
                            ],
                        )
                    )
                    text += f"\n[{len(images)} image attachments follow the tool result batch]"
                content = text
            converted.append(
                GatewayMessage(
                    role="tool",
                    content=content or "(no output)",
                    tool_call_id=message.tool_call_id,
                )
            )
    converted.extend(pending_images)
    return converted


def _usage(raw_usage: Any, raw_cost: Any) -> Usage:
    usage = Usage()
    if raw_usage is not None:
        usage.input = int(getattr(raw_usage, "prompt_tokens", 0) or 0)
        usage.output = int(getattr(raw_usage, "completion_tokens", 0) or 0)
        usage.cache_read = int(getattr(raw_usage, "cached_tokens", 0) or 0)
        usage.cache_write = int(getattr(raw_usage, "cache_write_tokens", 0) or 0)
        usage.reasoning = getattr(raw_usage, "reasoning_tokens", None)
        usage.total_tokens = int(getattr(raw_usage, "total_tokens", 0) or 0) or (
            usage.input + usage.output
        )
    if raw_cost is not None:
        usage.cost_reported = getattr(raw_cost, "reported", False) is True
        usage.cost = UsageCost(
            input=float(getattr(raw_cost, "input_cost", 0.0) or 0.0),
            output=float(getattr(raw_cost, "output_cost", 0.0) or 0.0),
            total=float(getattr(raw_cost, "total_cost", 0.0) or 0.0),
        )
    return usage


class _ToolCallAccumulator:
    """Reassembles tool calls whose arguments arrive across several chunks."""

    def __init__(self) -> None:
        self._by_index: dict[int, dict[str, Any]] = {}
        self._order: list[int] = []

    def add(self, raw_calls: list[dict[str, Any]]) -> None:
        for position, raw in enumerate(raw_calls):
            index = int(raw.get("index", position) or 0)
            slot = self._by_index.get(index)
            if slot is None:
                slot = {"id": "", "name": "", "arguments": ""}
                self._by_index[index] = slot
                self._order.append(index)
            if raw.get("id"):
                slot["id"] = str(raw["id"])
            function = raw.get("function") or {}
            if function.get("name"):
                slot["name"] = str(function["name"])
            arguments = function.get("arguments")
            if arguments:
                # Deltas append; a complete payload in one chunk also appends,
                # starting from an empty buffer.
                slot["arguments"] += (
                    arguments if isinstance(arguments, str) else json.dumps(arguments)
                )

    @property
    def empty(self) -> bool:
        return not self._by_index

    def build(self) -> list[ToolCall]:
        calls: list[ToolCall] = []
        for position, index in enumerate(self._order):
            slot = self._by_index[index]
            if not slot["name"]:
                continue
            try:
                arguments = json.loads(slot["arguments"]) if slot["arguments"] else {}
            except json.JSONDecodeError:
                # A truncated response can leave unparsable arguments. Keep the
                # call so the loop can report it; pi refuses to execute tool
                # calls from a length-truncated message anyway.
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {"value": arguments}
            calls.append(
                ToolCall(
                    id=slot["id"] or f"call_{position}",
                    name=slot["name"],
                    arguments=arguments,
                )
            )
        return calls


async def _iter_until_abort(stream: Any, signal: Any) -> AsyncIterator[Any]:
    """Yield provider chunks until the stream ends or ``signal`` aborts.

    Checking the signal only after a chunk arrives leaves Escape waiting on a
    socket that may not send anything. The wait for the next chunk is raced
    against the signal so a silent provider still stops.
    """
    if signal is None:
        async for chunk in stream:
            yield chunk
        return

    iterator = stream.__aiter__()
    while True:
        if is_aborted(signal):
            return
        next_chunk = asyncio.ensure_future(iterator.__anext__())
        aborted: asyncio.Future[None] = asyncio.get_running_loop().create_future()

        def _mark_aborted() -> None:
            if not aborted.done():
                aborted.set_result(None)

        unsubscribe = signal.add_listener(_mark_aborted)
        try:
            if is_aborted(signal):
                next_chunk.cancel()
                await _await_cancelled(next_chunk)
                return
            done, _pending = await asyncio.wait(
                {next_chunk, aborted},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if next_chunk not in done:
                next_chunk.cancel()
                await _await_cancelled(next_chunk)
                return
            try:
                chunk = next_chunk.result()
            except StopAsyncIteration:
                return
            if is_aborted(signal):
                return
            yield chunk
        finally:
            unsubscribe()
            if not aborted.done():
                aborted.cancel()


async def _await_cancelled(task: asyncio.Future[Any]) -> None:
    with suppress(asyncio.CancelledError, Exception):
        await task


async def _aclose(stream: Any) -> None:
    closer = getattr(stream, "aclose", None)
    if closer is None:
        return
    with suppress(Exception):
        result = closer()
        if inspect.isawaitable(result):
            await result


class GatewayStream:
    """A :class:`~superqode.pipy.stream.StreamFn` backed by SuperQode's gateway.

    Honours the pi contract: it never raises for a provider failure. Errors
    become a terminal error event carrying an assistant message with stop
    reason ``error``, which is what lets the loop end a run cleanly.
    """

    def __init__(self, gateway: Any | None = None) -> None:
        self._gateway = gateway

    def _resolve_gateway(self) -> Any:
        if self._gateway is None:
            from superqode.providers.gateway import GatewayFactory

            self._gateway = GatewayFactory.create("litellm")
        return self._gateway

    def __call__(
        self,
        model: Model,
        context: Context,
        options: StreamOptions,
    ) -> AsyncIterator[AssistantMessageEvent]:
        return self._stream(model, context, options)

    async def _stream(
        self,
        model: Model,
        context: Context,
        options: StreamOptions,
    ) -> AsyncIterator[AssistantMessageEvent]:
        def snapshot(content: list[Any], stop_reason: str = "stop") -> AssistantMessage:
            return AssistantMessage(
                content=list(content),
                api=model.api,
                provider=model.provider,
                model=model.id,
                stop_reason=stop_reason,  # type: ignore[arg-type]
            )

        if is_aborted(options.signal):
            aborted = snapshot([], "aborted")
            aborted.error_message = "Operation aborted"
            yield AssistantStartEvent(partial=snapshot([], "aborted"))
            yield AssistantErrorEvent(reason="aborted", error=aborted)
            return

        content: list[Any] = []
        text_index: int | None = None
        thinking_index: int | None = None
        text_buffer = ""
        thinking_buffer = ""
        tool_calls = _ToolCallAccumulator()
        usage = Usage()
        finish_reason: str | None = None

        yield AssistantStartEvent(partial=snapshot([]))

        stream = None
        try:
            messages = _gateway_messages(context.system_prompt, context.messages)
            if model.supports_images is False and any(
                isinstance(m.content, list)
                and any(block.get("type") == "image_url" for block in m.content)
                for m in messages
            ):
                raise ValueError(f"Model {model.id} does not support image input")
            from superqode.providers.request_metrics import measure_request_payload

            self.last_request_payload = measure_request_payload(
                messages, _tool_definitions(context.tools)
            )
            stream_kwargs: dict[str, Any] = {
                "messages": messages,
                "model": model.id,
                "provider": model.provider or None,
                "temperature": options.temperature,
                "max_tokens": options.max_tokens,
                "tools": _tool_definitions(context.tools) or None,
                "tool_choice": "auto" if context.tools else None,
            }
            if options.reasoning:
                stream_kwargs["reasoning_effort"] = options.reasoning
            elif (model.provider or "") == "doubleword":
                # PiPy's default thinking level is off. Ergo reasons unless the
                # request says none, and LiteLLM would drop a bare top-level field.
                stream_kwargs["reasoning_effort"] = "off"
            from superqode.providers.intellect import FREE_MODEL, is_intellect4

            if options.extra.get("top_p") is not None:
                stream_kwargs["top_p"] = options.extra["top_p"]
            if options.extra.get("tool_choice") == "none":
                stream_kwargs["tool_choice"] = "none"
            if options.extra.get("single_action") and context.tools:
                stream_kwargs["parallel_tool_calls"] = False
            if is_intellect4(model.provider, model.id):
                effort = stream_kwargs.pop("reasoning_effort", None)
                extra = {}
                if effort and effort != "off":
                    level = {"minimal": "low", "medium": "high", "xhigh": "max"}.get(effort, effort)
                    extra["reasoning"] = {"effort": level}
                if model.id == FREE_MODEL:
                    extra["provider"] = {
                        "allow_fallbacks": False,
                        "max_price": {"prompt": 0, "completion": 0},
                    }
                if extra:
                    stream_kwargs["extra_body"] = extra
            stream = self._resolve_gateway().stream_completion(**stream_kwargs)
            async for chunk in _iter_until_abort(stream, options.signal):
                if is_aborted(options.signal):
                    aborted = snapshot(content, "aborted")
                    aborted.error_message = "Operation aborted"
                    yield AssistantErrorEvent(reason="aborted", error=aborted)
                    return

                thinking = getattr(chunk, "thinking_content", None)
                if thinking:
                    if thinking_index is None:
                        thinking_index = len(content)
                        content.append(ThinkingContent(thinking=""))
                        yield ThinkingStartEvent(
                            content_index=thinking_index, partial=snapshot(content)
                        )
                    thinking_buffer += thinking
                    content[thinking_index] = ThinkingContent(thinking=thinking_buffer)
                    yield ThinkingDeltaEvent(
                        content_index=thinking_index,
                        delta=thinking,
                        partial=snapshot(content),
                    )

                text = getattr(chunk, "content", "") or ""
                if text:
                    if thinking_index is not None and thinking_buffer:
                        yield ThinkingEndEvent(
                            content_index=thinking_index,
                            content=thinking_buffer,
                            partial=snapshot(content),
                        )
                        thinking_index = None
                    if text_index is None:
                        text_index = len(content)
                        content.append(TextContent(text=""))
                        yield TextStartEvent(content_index=text_index, partial=snapshot(content))
                    text_buffer += text
                    content[text_index] = TextContent(text=text_buffer)
                    yield TextDeltaEvent(
                        content_index=text_index, delta=text, partial=snapshot(content)
                    )

                raw_calls = getattr(chunk, "tool_calls", None)
                if raw_calls:
                    tool_calls.add(list(raw_calls))

                chunk_usage = getattr(chunk, "usage", None)
                chunk_cost = getattr(chunk, "cost", None)
                if chunk_usage is not None or chunk_cost is not None:
                    usage = _usage(chunk_usage, chunk_cost)

                if getattr(chunk, "finish_reason", None):
                    finish_reason = chunk.finish_reason

            if is_aborted(options.signal):
                aborted = snapshot(content, "aborted")
                aborted.error_message = "Operation aborted"
                yield AssistantErrorEvent(reason="aborted", error=aborted)
                return

        except Exception as error:  # noqa: BLE001 - the contract forbids raising
            if is_aborted(options.signal):
                aborted = snapshot(content, "aborted")
                aborted.error_message = "Operation aborted"
                aborted.usage = usage
                yield AssistantErrorEvent(reason="aborted", error=aborted)
                return
            failed = snapshot(content, "error")
            failed.error_message = str(error) or error.__class__.__name__
            failed.usage = usage
            yield AssistantErrorEvent(reason="error", error=failed)
            return
        finally:
            await _aclose(stream)

        if thinking_index is not None and thinking_buffer:
            yield ThinkingEndEvent(
                content_index=thinking_index,
                content=thinking_buffer,
                partial=snapshot(content),
            )
        if text_index is not None:
            yield TextEndEvent(
                content_index=text_index, content=text_buffer, partial=snapshot(content)
            )

        for call in tool_calls.build():
            index = len(content)
            content.append(call)
            yield ToolCallStartEvent(content_index=index, partial=snapshot(content))
            yield ToolCallEndEvent(content_index=index, tool_call=call, partial=snapshot(content))

        stop_reason = map_stop_reason(finish_reason, has_tool_calls=not tool_calls.empty)
        final = snapshot(content, stop_reason)
        final.usage = usage
        yield AssistantDoneEvent(reason=stop_reason, message=final)  # type: ignore[arg-type]


def create_gateway_stream(gateway: Any | None = None) -> GatewayStream:
    """Build the default stream function for PiPy."""
    return GatewayStream(gateway)


__all__ = ["GatewayStream", "create_gateway_stream", "map_stop_reason"]
