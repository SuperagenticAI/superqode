"""Harness events for a native tool call.

The desktop activity list reads these payloads. Web search names the provider
on the call, before the HTTP request returns, and again on the result.
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar

# Maintain the two-argument callback API, including async parallel dispatch.
invocation: ContextVar[str | None] = ContextVar("tool_invocation", default=None)
child_scope: ContextVar[str | None] = ContextVar("tool_child", default=None)


def identity_fields(identity=None):
    fields = {}
    if raw := identity or invocation.get():
        fields["tool_call_id"] = raw
    if child := child_scope.get():
        fields["child_id"] = child
    return fields


_ACTIVITY_TEXT_LIMIT = 12_000


def announced_web_search_provider() -> str:
    """Provider a web_search call will use, without performing the search."""
    try:
        from superqode.tools.web_search.providers import configured_choice, effective_provider

        choice, _source = configured_choice()
        provider = effective_provider(choice)
    except Exception:
        return ""
    if provider in {"exa", "parallel", "zai", "duckduckgo"}:
        return provider
    return ""


def _announced_web_search_provider_for_args(args: dict | None) -> str:
    requested = str((args or {}).get("provider") or "").strip().lower()
    if requested and requested != "auto":
        try:
            from superqode.tools.web_search.providers import effective_provider, normalize_choice

            provider = effective_provider(normalize_choice(requested))
            if provider in {"exa", "parallel", "zai", "duckduckgo"}:
                return provider
        except Exception:
            pass
    return announced_web_search_provider()


def _activity_text(value: str) -> str:
    if len(value) <= _ACTIVITY_TEXT_LIMIT:
        return value
    return value[:_ACTIVITY_TEXT_LIMIT] + "\n… truncated for the activity log"


def tool_call_event_data(name: str, args: dict | None) -> dict:
    data = {"tool_name": name, "arguments": dict(args or {}), **identity_fields()}
    if name == "web_search":
        provider = _announced_web_search_provider_for_args(args)
        if provider:
            data["metadata"] = {"provider": provider}
    return data


def tool_result_event_data(name: str, result) -> dict:
    metadata = dict(getattr(result, "metadata", None) or {})
    if name == "web_search" and not metadata.get("provider"):
        provider = announced_web_search_provider()
        if provider:
            metadata["provider"] = provider
    return {
        **identity_fields(metadata.get("invocation_id")),
        "tool_name": name,
        "success": bool(getattr(result, "success", False)),
        "output": _activity_text(str(getattr(result, "output", "") or "")),
        "error": _activity_text(str(getattr(result, "error", "") or "")),
        "metadata": metadata,
    }


def bind_tool_activity(loop, publish: Callable[[str, dict], None]):
    """Publish tool activity while a paused turn resumes.

    The streaming generator has already restored its own callbacks by the time
    the desktop approves a tool. Later calls in that turn would otherwise run
    without an activity event. Returns a restore callable, or None.
    """
    if loop is None or not hasattr(loop, "on_tool_call"):
        return None
    previous_call = loop.on_tool_call
    previous_result = loop.on_tool_result
    previous_thinking = loop.on_thinking

    def on_tool_call(name: str, args: dict) -> None:
        if previous_call is not None:
            previous_call(name, args)
        publish("tool_call", tool_call_event_data(name, args))

    def on_tool_result(name: str, result) -> None:
        if previous_result is not None:
            previous_result(name, result)
        publish("tool_result", tool_result_event_data(name, result))

    async def on_thinking(text: str) -> None:
        if previous_thinking is not None:
            callback = previous_thinking(text)
            if hasattr(callback, "__await__"):
                await callback
        if text:
            publish("thinking", {"text": text})

    loop.on_tool_call = on_tool_call
    loop.on_tool_result = on_tool_result
    loop.on_thinking = on_thinking

    def restore() -> None:
        loop.on_tool_call = previous_call
        loop.on_tool_result = previous_result
        loop.on_thinking = previous_thinking

    return restore
