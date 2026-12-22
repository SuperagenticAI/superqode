"""Tests for the direct HTTPX OpenAI-compatible fast path."""

import json
import subprocess
import sys

import httpx
import pytest

from superqode.providers.doubleword import async_tier, parse_pricing_payload
from superqode.providers.gateway.base import (
    AuthenticationError,
    Message,
    ModelNotFoundError,
    RateLimitError,
)
from superqode.providers.gateway.litellm_gateway import LiteLLMGateway
from superqode.providers.gateway.openai_fast import _shared_client, fast_http_enabled
import superqode.providers.doubleword as dw


def test_fast_http_path_never_imports_litellm_in_fresh_process():
    """Cold Doubleword/Amazon calls must not pay the ~810-1300ms litellm import tax."""
    code = """
import asyncio, json, os, sys, httpx
from superqode.providers.gateway.litellm_gateway import LiteLLMGateway
from superqode.providers.gateway.base import Message
import superqode.providers.gateway.openai_fast as fast

async def handler(request: httpx.Request):
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-fast",
            "model": "Amazon-FMR/Ergo",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "fast ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
        },
    )

async def main():
    os.environ["DOUBLEWORD_API_KEY"] = "dw-key"
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    fast._CLIENTS[asyncio.get_running_loop()] = client
    gw = LiteLLMGateway(track_costs=True)
    resp = await gw.chat_completion(
        messages=[Message(role="user", content="hi")],
        model="Amazon-FMR/Ergo",
        provider="doubleword",
    )
    assert resp.content == "fast ok"
    assert "litellm" not in sys.modules, "litellm was unexpectedly imported on the fast path!"
    await client.aclose()

asyncio.run(main())
"""
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.asyncio
async def test_fast_http_streams_sse_with_reasoning_tools_usage_and_cost(monkeypatch):
    import superqode.providers.gateway.openai_fast as fast

    dw.clear_tariff_cache()
    dw._store(
        "dw-key",
        "https://api.doubleword.ai/v1",
        parse_pricing_payload(
            {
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
                            "write_multiplier_5m": "1.25",
                            "read_multiplier": "0.30",
                            "min_prefix_tokens": 1024,
                        },
                    }
                ]
            }
        ),
    )

    seen_bodies = []

    async def handler(request: httpx.Request):
        seen_bodies.append(json.loads(request.content.decode()))
        sse = (
            'data: {"choices":[{"delta":{"role":"assistant","reasoning_content":"think"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"hello "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"world"},"finish_reason":"stop"}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":1000,"completion_tokens":100,"total_tokens":1100,"cache_read_input_tokens":500}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(
            200, content=sse.encode(), headers={"content-type": "text/event-stream"}
        )

    monkeypatch.setenv("DOUBLEWORD_API_KEY", "dw-key")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(fast, "_shared_client", lambda: (client, True))
    try:
        gw = LiteLLMGateway(track_costs=True)
        chunks = []
        with async_tier():
            async for chunk in gw.stream_completion(
                messages=[Message(role="user", content="hi")],
                model="Amazon-FMR/Ergo",
                provider="doubleword",
                reasoning_effort="off",
                max_tokens=80,
            ):
                chunks.append(chunk)
        assert seen_bodies[0]["service_tier"] == "flex"
        assert seen_bodies[0]["reasoning_effort"] == "none"
        assert seen_bodies[0]["stream"] is True
        assert seen_bodies[0]["stream_options"] == {"include_usage": True}
        assert "".join(c.content for c in chunks) == "hello world"
        assert any(c.thinking_content == "think" for c in chunks)
        usage_chunk = [c for c in chunks if c.usage is not None][-1]
        assert usage_chunk.usage.prompt_tokens == 1000
        assert usage_chunk.usage.cached_tokens == 500
        assert usage_chunk.cost is not None
        # Flex: 500 fresh * $0.75 + 500 read * $0.225 + 100 output * $2.25
        expected = (500 * 0.75 + 500 * 0.225 + 100 * 2.25) / 1_000_000
        assert usage_chunk.cost.total_cost == pytest.approx(expected)
    finally:
        await client.aclose()
        dw.clear_tariff_cache()


@pytest.mark.asyncio
async def test_fast_http_maps_errors_and_respects_disable_env(monkeypatch):
    import superqode.providers.gateway.openai_fast as fast

    monkeypatch.setenv("SUPERQODE_DISABLE_FAST_HTTP", "1")
    assert fast_http_enabled() is False
    monkeypatch.delenv("SUPERQODE_DISABLE_FAST_HTTP", raising=False)
    assert fast_http_enabled() is True

    monkeypatch.setenv("DOUBLEWORD_API_KEY", "bad-key")
    for status, exc_type in (
        (401, AuthenticationError),
        (404, ModelNotFoundError),
        (429, RateLimitError),
    ):
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _req, s=status: httpx.Response(s, json={"error": {"message": f"err {s}"}})
            )
        )
        monkeypatch.setattr(fast, "_shared_client", lambda c=client: (c, True))
        gw = LiteLLMGateway()
        with pytest.raises(exc_type):
            await gw.chat_completion(
                messages=[Message(role="user", content="hi")],
                model="Amazon-FMR/Ergo",
                provider="doubleword",
            )
        await client.aclose()


@pytest.mark.asyncio
async def test_shared_client_reuses_persistent_pool_per_loop():
    c1, _ = _shared_client()
    c2, _ = _shared_client()
    assert c1 is c2
    await c1.aclose()


def test_anthropic_fast_path_never_imports_litellm_in_fresh_process():
    """Cold Anthropic calls must bypass litellm completely."""
    code = """
import asyncio, os, sys, httpx
from superqode.providers.gateway.litellm_gateway import LiteLLMGateway
from superqode.providers.gateway.base import Message
import superqode.providers.gateway.openai_fast as fast

async def handler(request: httpx.Request):
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == "ant-key"
    return httpx.Response(
        200,
        json={
            "id": "msg_1",
            "model": "claude-sonnet-4-5",
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "anthropic fast ok"}],
            "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 50},
        },
    )

async def main():
    os.environ["ANTHROPIC_API_KEY"] = "ant-key"
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    fast._CLIENTS[asyncio.get_running_loop()] = client
    gw = LiteLLMGateway(track_costs=True)
    resp = await gw.chat_completion(
        messages=[Message(role="system", content="Be brief"), Message(role="user", content="hi")],
        model="claude-sonnet-4-5",
        provider="anthropic",
    )
    assert resp.content == "anthropic fast ok"
    assert resp.usage.cached_tokens == 50
    assert "litellm" not in sys.modules, "litellm was unexpectedly imported for anthropic!"
    await client.aclose()

asyncio.run(main())
"""
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.asyncio
async def test_anthropic_fast_stream_handles_thinking_text_tools_and_usage(monkeypatch):
    import superqode.providers.gateway.openai_fast as fast

    seen = []

    async def handler(request: httpx.Request):
        seen.append(json.loads(request.content.decode()))
        sse = (
            'data: {"type":"message_start","message":{"usage":{"input_tokens":200,"cache_read_input_tokens":100}}}\n\n'
            'data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"plan"}}\n\n'
            'data: {"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"done"}}\n\n'
            'data: {"type":"content_block_start","index":2,"content_block":{"type":"tool_use","id":"tu_1","name":"read_file"}}\n\n'
            'data: {"type":"content_block_delta","index":2,"delta":{"type":"input_json_delta","partial_json":"{\\"path\\":\\"a.py\\"}"}}\n\n'
            'data: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":40}}\n\n'
        )
        return httpx.Response(
            200, content=sse.encode(), headers={"content-type": "text/event-stream"}
        )

    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-key")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(fast, "_shared_client", lambda: (client, True))
    try:
        gw = LiteLLMGateway(track_costs=True)
        chunks = []
        async for chunk in gw.stream_completion(
            messages=[Message(role="system", content="sys"), Message(role="user", content="hi")],
            model="claude-sonnet-4-5",
            provider="anthropic",
            reasoning_effort="low",
        ):
            chunks.append(chunk)
        assert seen[0]["thinking"] == {"type": "enabled", "budget_tokens": 1024}
        assert seen[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
        assert "".join(c.content for c in chunks) == "done"
        assert any(c.thinking_content == "plan" for c in chunks)
        assert any(c.tool_calls for c in chunks)
        usage_chunk = [c for c in chunks if c.usage is not None][-1]
        assert usage_chunk.usage.prompt_tokens == 300
        assert usage_chunk.usage.cached_tokens == 100
        assert usage_chunk.usage.completion_tokens == 40
        assert usage_chunk.finish_reason == "tool_calls"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_openai_openrouter_deepseek_qwen_zai_use_fast_path(monkeypatch):
    import superqode.providers.gateway.openai_fast as fast

    seen = []

    async def handler(request: httpx.Request):
        seen.append((str(request.url), json.loads(request.content.decode())["model"]))
        return httpx.Response(
            200,
            json={
                "id": "1",
                "model": "ok",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
            },
        )

    monkeypatch.setenv("OPENAI_API_KEY", "oai-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-key")
    monkeypatch.setenv("QWEN_INTL_API_KEY", "qwen-key")
    monkeypatch.setenv("ZAI_API_KEY", "zai-key")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(fast, "_shared_client", lambda: (client, True))
    try:
        gw = LiteLLMGateway()
        for provider, model in (
            ("openai", "gpt-4.1"),
            ("openrouter", "amazon/ergo-1.0"),
            ("deepseek", "deepseek-chat"),
            ("qwen-intl", "qwen4-max"),
            ("zai", "glm-5.3"),
        ):
            resp = await gw.chat_completion(
                messages=[Message(role="user", content="hi")],
                model=model,
                provider=provider,
            )
            assert resp.content == "ok"
        urls = [u for u, _ in seen]
        assert "https://api.openai.com/v1/chat/completions" in urls
        assert "https://openrouter.ai/api/v1/chat/completions" in urls
        assert "https://api.deepseek.com/v1/chat/completions" in urls
        assert any("dashscope-intl.aliyuncs.com" in u for u in urls)
        assert any("api.z.ai" in u for u in urls)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_list_directory_and_pipy_search_respect_gitignore(tmp_path):
    from superqode.pipy.tools.search import _candidate_files
    from superqode.tools.base import ToolContext
    from superqode.tools.file_tools import ListDirectoryTool

    (tmp_path / ".gitignore").write_text("ignored_dir/\n*.secret\n", encoding="utf-8")
    (tmp_path / "kept.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "notes.secret").write_text("top secret\n", encoding="utf-8")
    (tmp_path / "ignored_dir").mkdir()
    (tmp_path / "ignored_dir" / "big.txt").write_text("huge dump\n", encoding="utf-8")

    tool = ListDirectoryTool()
    ctx = ToolContext(session_id="s1", working_directory=tmp_path)

    flat = await tool.execute({"path": ".", "recursive": False}, ctx)
    assert "kept.py" in flat.output
    assert "notes.secret" not in flat.output
    assert "ignored_dir" not in flat.output

    deep = await tool.execute({"path": ".", "recursive": True}, ctx)
    assert "kept.py" in deep.output
    assert "notes.secret" not in deep.output
    assert "big.txt" not in deep.output

    candidates = [p.name for p in await _candidate_files(tmp_path)]
    assert "kept.py" in candidates
    assert "notes.secret" not in candidates
    assert "big.txt" not in candidates


@pytest.mark.asyncio
async def test_openrouter_fast_path_reports_exact_cost_headers_and_reasoning(monkeypatch):
    import superqode.providers.gateway.openai_fast as fast
    from superqode.pipy.ai.models import resolve_model
    from superqode.providers.registry import PROVIDERS

    assert PROVIDERS["openrouter"].default_base_url == "https://openrouter.ai/api/v1"
    model = resolve_model("amazon/ergo-1.0", provider="openrouter")
    assert model.supports_reasoning is True

    seen_headers = {}
    seen_body = {}

    async def handler(request: httpx.Request):
        seen_headers.update(dict(request.headers))
        seen_body.update(json.loads(request.content.decode()))
        sse = (
            'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":500,"completion_tokens":50,"total_tokens":550,"cost":0.00065}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(
            200, content=sse.encode(), headers={"content-type": "text/event-stream"}
        )

    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(fast, "_shared_client", lambda: (client, True))
    try:
        gw = LiteLLMGateway(track_costs=True)
        chunks = [
            c
            async for c in gw.stream_completion(
                messages=[
                    Message(role="system", content="sys"),
                    Message(role="user", content="hi"),
                ],
                model="amazon/ergo-1.0",
                provider="openrouter",
            )
        ]
        assert seen_headers.get("http-referer") == "https://superqode.dev"
        assert seen_headers.get("x-title") == "SuperQode"
        assert seen_body["stream_options"] == {"include_usage": True}
        assert seen_body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
        usage_chunk = [c for c in chunks if c.usage is not None][-1]
        assert usage_chunk.cost is not None
        assert usage_chunk.cost.total_cost == pytest.approx(0.00065)
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [httpx.ReadTimeout, httpx.ReadError])
async def test_stream_does_not_replay_partial_calls(monkeypatch, failure):
    import superqode.providers.gateway.openai_fast as fast

    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"bash"}}]}}]}\n\n'
            raise failure("interrupted")

    requests = []

    async def handler(request):
        requests.append(request)
        return httpx.Response(200, stream=Interrupted())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        monkeypatch.setattr(fast, "_shared_client", lambda: (client, True))
        stream = fast.fast_stream_completion(
            provider="openai",
            model="test",
            candidate_model="test",
            request_kwargs={"api_base": "https://example.invalid/v1"},
            track_costs=False,
        )
        first = await anext(stream)
        assert first.tool_calls[0]["function"]["arguments"] == ""
        with pytest.raises(fast.GatewayError, match="interrupted"):
            await anext(stream)
    assert len(requests) == 1
