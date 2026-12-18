"""Tests for LiteLLM gateway model compatibility fallbacks."""

import json
from types import SimpleNamespace

import pytest

from superqode.providers.gateway.base import GatewayResponse, Message, ToolDefinition
from superqode.providers.gateway.litellm_gateway import LiteLLMGateway


@pytest.mark.asyncio
@pytest.mark.parametrize("code", list(LiteLLMGateway._QUOTA_ERROR_HINTS))
async def test_permanent_quota_errors_are_not_retried(monkeypatch, code):
    from superqode.providers.gateway.base import RateLimitError

    class ProviderQuotaError(Exception):
        body = {"error": {"code": code, "type": "insufficient_quota"}}

    class ProviderAuthError(Exception):
        pass

    error = ProviderQuotaError("API quota unavailable")
    gateway = LiteLLMGateway()
    attempts = []

    async def reject(**kwargs):
        attempts.append(kwargs)
        raise error

    fake_litellm = SimpleNamespace(
        acompletion=reject,
        RateLimitError=ProviderQuotaError,
        AuthenticationError=ProviderAuthError,
    )
    monkeypatch.setattr(gateway, "_get_litellm", lambda: fake_litellm)
    with pytest.raises(ProviderQuotaError):
        await gateway._acompletion_with_retry({"model": "openai/gpt-4.1"})
    assert len(attempts) == 1
    with pytest.raises(RateLimitError) as caught:
        gateway._handle_litellm_error(error, "openai", "gpt-4.1")
    assert caught.value.error_type == code
    assert code in str(caught.value)
    assert "Retrying will not restore access" in str(caught.value)


def test_quota_detection_handles_adapter_message_and_response_body():
    gateway = LiteLLMGateway()
    assert not gateway._is_transient_overload_error(
        RuntimeError("OpenAIException 429 insufficient_quota")
    )
    error = RuntimeError("429")
    error.response = SimpleNamespace(
        json=lambda: {"error": {"code": "project_spend_limit_exceeded"}}
    )
    assert gateway._quota_error_code(error) == "project_spend_limit_exceeded"


@pytest.mark.asyncio
async def test_temporary_rate_limit_still_retries(monkeypatch):
    class ProviderRateLimitError(Exception):
        body = {"error": {"code": "rate_limit_exceeded", "type": "rate_limit_error"}}

    gateway = LiteLLMGateway()
    attempts = []

    async def transient(**kwargs):
        attempts.append(kwargs)
        if len(attempts) == 1:
            raise ProviderRateLimitError("Too many requests")
        return "recovered"

    monkeypatch.setattr(gateway, "_get_litellm", lambda: SimpleNamespace(acompletion=transient))
    monkeypatch.setattr(gateway, "_rate_limit_delay", lambda *args: 0)
    assert await gateway._acompletion_with_retry({"model": "openai/gpt-4.1"}) == "recovered"
    assert len(attempts) == 2


@pytest.mark.asyncio
async def test_litellm_completion_skips_optional_proxy_mcp_handler(monkeypatch):
    """Tool calls must not require FastAPI in a standard SuperQode install."""
    gateway = LiteLLMGateway()
    seen = {}

    async def fake_acompletion(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(
        gateway,
        "_get_litellm",
        lambda: SimpleNamespace(acompletion=fake_acompletion),
    )

    await gateway._acompletion_with_retry(
        {
            "model": "ollama/gemma4:12b-mlx",
            "messages": [{"role": "user", "content": "hello"}],
            "tools": [{"type": "function", "function": {"name": "read_file"}}],
        }
    )

    assert seen["_skip_mcp_handler"] is True


def test_openai_gpt54_fallback_candidates():
    """GPT-5.4 should fall back to the prior flagship if rollout lags."""
    gateway = LiteLLMGateway()

    assert gateway._get_model_candidates("openai", "gpt-5.4") == [
        "openai/gpt-5.4",
        "openai/gpt-5.2",
    ]


def test_model_family_never_overrides_chosen_context(monkeypatch):
    """Every family uses the saved or hardware-selected contract."""
    monkeypatch.setattr("superqode.local.context_contract.requested_context", lambda *args: 6144)
    gateway = LiteLLMGateway()
    for model in ("gemma4:31b-mlx-bf16", "gemma3:27b-it", "gemma2:9b-it", "qwen3.5:9b"):
        assert gateway._ollama_num_ctx_for(model) == 6144


def test_openai_gpt54_pro_fallback_candidates():
    """GPT-5.4 Pro should fall back to the prior Pro tier if unavailable."""
    gateway = LiteLLMGateway()

    assert gateway._get_model_candidates("openai", "gpt-5.4-pro") == [
        "openai/gpt-5.4-pro",
        "openai/gpt-5.2-pro",
    ]


def test_openai_gpt53_codex_fallback_candidates():
    """GPT-5.3 Codex should keep the existing compatibility fallback."""
    gateway = LiteLLMGateway()

    assert gateway._get_model_candidates("openai", "gpt-5.3-codex") == [
        "openai/gpt-5.3-codex",
        "openai/gpt-5-codex",
    ]


def test_huggingface_hf_prefix_routes_to_litellm_huggingface_provider():
    gateway = LiteLLMGateway()

    assert (
        gateway.get_model_string("huggingface", "hf.zai-org/GLM-5.2:fireworks-ai")
        == "huggingface/zai-org/GLM-5.2:fireworks-ai"
    )
    assert (
        gateway.get_model_string("hf", "zai-org/GLM-5.2:fireworks-ai")
        == "huggingface/zai-org/GLM-5.2:fireworks-ai"
    )


@pytest.mark.asyncio
async def test_ds4_uses_direct_local_gateway(monkeypatch):
    """DS4 must bypass LiteLLM and call the local /v1/messages endpoint directly."""
    gateway = LiteLLMGateway()
    seen = {}

    async def fake_ds4_messages_completion(
        messages, model, temperature=None, max_tokens=None, tools=None, **kwargs
    ):
        seen["messages"] = messages
        seen["model"] = model
        return GatewayResponse(content="ok", provider="ds4", model=model)

    def fail_litellm():
        raise AssertionError("DS4 should not load LiteLLM")

    monkeypatch.setattr(gateway, "_ds4_messages_completion", fake_ds4_messages_completion)
    monkeypatch.setattr(gateway, "_get_litellm", fail_litellm)

    response = await gateway.chat_completion(
        messages=[Message(role="user", content="summarize README")],
        model="deepseek-v4-flash",
        provider="ds4",
    )

    assert response.content == "ok"
    assert seen["model"] == "deepseek-v4-flash"


@pytest.mark.asyncio
async def test_ds4_streaming_uses_direct_local_gateway(monkeypatch):
    """DS4 streaming must bypass LiteLLM and use the /v1/messages SSE endpoint."""
    gateway = LiteLLMGateway()

    async def fake_ds4_messages_stream(
        messages, model, temperature=None, max_tokens=None, tools=None, **kwargs
    ):
        from superqode.providers.gateway.base import StreamChunk

        yield StreamChunk(content="streamed ", role="assistant")
        yield StreamChunk(content="ok", role="assistant")
        yield StreamChunk(
            content="",
            role="assistant",
            finish_reason="tool_use",
            tool_calls=[
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": "{}"},
                }
            ],
        )

    def fail_litellm():
        raise AssertionError("DS4 streaming should not load LiteLLM")

    monkeypatch.setattr(gateway, "_ds4_messages_stream", fake_ds4_messages_stream)
    monkeypatch.setattr(gateway, "_get_litellm", fail_litellm)

    chunks = [
        chunk
        async for chunk in gateway.stream_completion(
            messages=[Message(role="user", content="what is in pyproject.toml")],
            model="deepseek-v4-flash",
            provider="ds4",
        )
    ]

    assert "".join(c.content for c in chunks) == "streamed ok"
    assert chunks[-1].tool_calls
    assert chunks[-1].finish_reason == "tool_use"


@pytest.mark.asyncio
async def test_ollama_stream_preserves_terminal_usage_chunk(monkeypatch):
    gateway = LiteLLMGateway()
    captured = {}

    async def stream():
        yield SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content="answer", role="assistant", tool_calls=None),
                    finish_reason="stop",
                )
            ],
            usage=None,
        )
        yield SimpleNamespace(
            choices=[],
            usage=SimpleNamespace(
                prompt_tokens=1200,
                completion_tokens=340,
                total_tokens=1540,
            ),
        )

    async def fake_completion(kwargs):
        captured.update(kwargs)
        return stream()

    monkeypatch.setattr(gateway, "_get_litellm", lambda: object())
    monkeypatch.setattr(gateway, "_acompletion_with_retry", fake_completion)

    chunks = [
        chunk
        async for chunk in gateway.stream_completion(
            messages=[Message(role="user", content="hello")],
            model="qwen3:8b",
            provider="ollama",
        )
    ]

    assert captured["stream_options"] == {"include_usage": True}
    assert "".join(chunk.content for chunk in chunks) == "answer"
    assert chunks[-1].usage is not None
    assert chunks[-1].usage.total_tokens == 1540


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stream,model,effort,expected",
    [
        (False, "qwen3.8-flash", "high", "xhigh"),
        (True, "qwen3.8-flash", "high", "xhigh"),
        (True, "deepseek-v4.1-flash", "medium", "high"),
        (True, "deepseek-v4-pro", "low", "high"),
        (False, "deepseek-v4-pro", "xhigh", "max"),
        (False, "deepseek-v4-pro", "max", "max"),
        (True, "deepseek-v4.1-flash-1017", "low", "low"),
    ],
)
async def test_model_studio_request_keeps_reasoning_history_and_regional_auth(
    monkeypatch, stream, model, effort, expected
):
    import httpx
    from openai import AsyncOpenAI

    workspace = "https://ws-demo.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
    monkeypatch.setenv("QWEN_INTL_API_BASE", workspace)
    monkeypatch.setenv("QWEN_INTL_API_KEY", "sk-intl-demo")
    monkeypatch.setenv("QWEN_CN_API_KEY", "sk-cn-demo")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-demo")
    calls = []

    def respond(request):
        calls.append(
            (str(request.url), request.headers["Authorization"], json.loads(request.content))
        )
        usage = {"prompt_tokens": 50, "completion_tokens": 15, "total_tokens": 65}
        common = {"id": "chatcmpl-demo", "created": 1794400000, "model": model}
        message = {"role": "assistant", "content": "done", "reasoning_content": "next step"}
        if not stream:
            return httpx.Response(
                200,
                json={
                    **common,
                    "object": "chat.completion",
                    "usage": usage,
                    "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                },
            )
        first = {
            **common,
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": message, "finish_reason": "stop"}],
        }
        final = {**common, "object": "chat.completion.chunk", "choices": [], "usage": usage}
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=f"data: {json.dumps(first)}\n\ndata: {json.dumps(final)}\n\ndata: [DONE]\n\n",
        )

    gateway = LiteLLMGateway()
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = AsyncOpenAI(api_key="sk-intl-demo", base_url=workspace, http_client=http)
        tool_call = {
            "id": "call-1",
            "type": "function",
            "function": {"name": "fixture_value", "arguments": "{}"},
        }
        kwargs = dict(
            provider="qwen-intl",
            model=model,
            reasoning_effort=effort,
            client=client,
            tools=[ToolDefinition("fixture_value", "Return test data", {"type": "object"})],
            messages=[
                Message(role="user", content="Read the fixture"),
                Message(
                    role="assistant",
                    content="",
                    reasoning_content="previous reasoning",
                    tool_calls=[tool_call],
                ),
                Message(role="tool", content="fixture result", tool_call_id="call-1"),
            ],
        )
        # Check the actual routing sent to LiteLLM as well as the HTTP serialization.
        completion = gateway._acompletion_with_retry

        async def routed(params):
            assert params["api_base"] == workspace and params["api_key"] == "sk-intl-demo"
            return await completion(params)

        monkeypatch.setattr(gateway, "_acompletion_with_retry", routed)
        if stream:
            chunks = [chunk async for chunk in gateway.stream_completion(**kwargs)]
            assert "".join(chunk.content for chunk in chunks) == "done"
            assert "".join(chunk.thinking_content or "" for chunk in chunks) == "next step"
            assert chunks[-1].usage.total_tokens == 65
        else:
            response = await gateway.chat_completion(**kwargs)
            assert response.content == "done"
            assert response.thinking_content == "next step"
            assert response.usage.total_tokens == 65

    [(url, authorization, body)] = calls
    assert url == f"{workspace}/chat/completions" and authorization == "Bearer sk-intl-demo"
    assert body["model"] == model
    assert body["reasoning_effort"] == expected and body["enable_thinking"] is True
    assert "thinking" not in body
    assert body["tools"][0]["function"]["name"] == "fixture_value"
    assert body["messages"][1]["reasoning_content"] == "previous reasoning"
    assert body["messages"][1]["tool_calls"] == [tool_call]
    assert body["messages"][2]["tool_call_id"] == "call-1"
    if stream:
        assert body["stream_options"]["include_usage"] is True


@pytest.mark.asyncio
async def test_model_studio_rejects_token_plan_inference_before_transport(monkeypatch):
    monkeypatch.setenv("QWEN_INTL_API_KEY", "sk-sp-plan-test")
    gateway = LiteLLMGateway()
    monkeypatch.setattr(gateway, "_get_litellm", lambda: object())

    async def unexpected(_):
        pytest.fail("Token Plan key reached the metered gateway transport")

    monkeypatch.setattr(gateway, "_acompletion_with_retry", unexpected)
    with pytest.raises(ValueError, match="metered Model Studio"):
        await gateway.chat_completion(
            [Message(role="user", content="hello")], "qwen3.8-flash", provider="qwen-intl"
        )


@pytest.mark.asyncio
async def test_qwen_intl_sends_image_parts_and_qwen4_output_floor(monkeypatch):
    import httpx
    from openai import AsyncOpenAI

    base = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    monkeypatch.setenv("QWEN_INTL_API_KEY", "sk-intl-demo")
    calls = []

    def respond(request):
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-demo",
                "created": 1794400000,
                "model": "qwen4-max",
                "object": "chat.completion",
                "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25},
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "seen"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    gateway = LiteLLMGateway()
    system = "S" * 4000
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = AsyncOpenAI(api_key="sk-intl-demo", base_url=base, http_client=http)
        completion = gateway._acompletion_with_retry

        async def routed(params):
            assert params["api_base"] == base and params["api_key"] == "sk-intl-demo"
            return await completion(params)

        monkeypatch.setattr(gateway, "_acompletion_with_retry", routed)
        response = await gateway.chat_completion(
            [
                Message(role="system", content=system),
                Message(
                    role="user",
                    content=[
                        {"type": "text", "text": "look"},
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/png;base64,aaaa"},
                        },
                    ],
                ),
            ],
            "qwen4-max",
            provider="qwen-intl",
            max_tokens=768,
            client=client,
        )

    assert response.content == "seen"
    [body] = calls
    image = body["messages"][1]["content"][1]
    assert image["type"] == "image_url"
    assert image["image_url"]["url"] == "data:image/png;base64,aaaa"
    assert body["max_completion_tokens"] == 32768
    assert "max_tokens" not in body
    assert body["reasoning_effort"] == "low" and body["enable_thinking"] is True
    assert body["messages"][0]["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}
    assert body["prompt_cache_options"] == {"mode": "explicit", "ttl": "5m"}


@pytest.mark.asyncio
async def test_token_plan_refuses_headless_and_paygo_keys(monkeypatch):
    monkeypatch.setenv("ALIBABA_TOKEN_PLAN_API_KEY", "sk-sp-plan-test")
    monkeypatch.setenv("SUPERQODE_NONINTERACTIVE", "1")
    gateway = LiteLLMGateway()
    monkeypatch.setattr(gateway, "_get_litellm", lambda: object())

    async def unexpected(_):
        pytest.fail("Token Plan reached the gateway transport")

    monkeypatch.setattr(gateway, "_acompletion_with_retry", unexpected)
    with pytest.raises(ValueError, match="interactive"):
        await gateway.chat_completion(
            [Message(role="user", content="hello")], "qwen4-max", provider="alibaba-token-plan"
        )


def test_qwen4_cache_respects_the_disable_flag(monkeypatch):
    monkeypatch.setenv("SUPERQODE_DISABLE_PROMPT_CACHE", "1")
    monkeypatch.setenv("QWEN_INTL_API_KEY", "sk-intl")
    gateway = LiteLLMGateway()
    kwargs = {
        "api_key": "sk-intl",
        "api_base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "messages": [{"role": "system", "content": "S" * 4000}],
    }
    gateway._apply_model_studio_options("qwen-intl", "qwen4-max", "off", kwargs)
    assert "prompt_cache_options" not in (kwargs.get("extra_body") or {})
    assert kwargs["messages"][0]["content"] == "S" * 4000
    assert kwargs["extra_body"]["enable_thinking"] is False


def test_ds4_thinking_default_omits_field(monkeypatch):
    """Unset env returns None so DS4's own default thinking regime applies."""
    monkeypatch.delenv("SUPERQODE_DS4_THINKING", raising=False)
    gateway = LiteLLMGateway()
    assert gateway._ds4_thinking_config() is None


def test_ds4_thinking_off_disables_reasoning(monkeypatch):
    monkeypatch.setenv("SUPERQODE_DS4_THINKING", "off")
    gateway = LiteLLMGateway()
    assert gateway._ds4_thinking_config() == {"thinking": {"type": "disabled"}}


@pytest.mark.parametrize("level", ["low", "medium", "high", "max"])
def test_ds4_thinking_levels_use_native_reasoning_effort(monkeypatch, level):
    monkeypatch.setenv("SUPERQODE_DS4_THINKING", level)
    gateway = LiteLLMGateway()
    assert gateway._ds4_thinking_config() == {"reasoning_effort": level}


@pytest.mark.parametrize("level", [1, 37, 100])
def test_ds4_thinking_numeric_effort_for_v41(monkeypatch, level):
    monkeypatch.setenv("SUPERQODE_DS4_THINKING", str(level))
    gateway = LiteLLMGateway()
    assert gateway._ds4_thinking_config() == {"reasoning_effort": level}


def test_ds4_thinking_numeric_effort_out_of_range_falls_back(monkeypatch):
    monkeypatch.setenv("SUPERQODE_DS4_THINKING", "101")
    gateway = LiteLLMGateway()
    assert gateway._ds4_thinking_config() is None


def test_ds4_thinking_unknown_value_falls_back_to_default(monkeypatch):
    """Garbage env values fall back to None rather than a guessed budget."""
    monkeypatch.setenv("SUPERQODE_DS4_THINKING", "ultraturbo")
    gateway = LiteLLMGateway()
    assert gateway._ds4_thinking_config() is None


def test_ds4_conversion_preserves_laguna_reasoning_between_tool_turns():
    gateway = LiteLLMGateway()
    messages = [
        Message(role="system", content="code carefully"),
        Message(
            role="assistant",
            content="",
            reasoning_content="I need to inspect the repository first.",
            tool_calls=[
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": '{"path":"README.md"}',
                    },
                }
            ],
        ),
        Message(
            role="tool",
            content="SuperQode",
            tool_call_id="call-1",
        ),
    ]

    system, converted = gateway._ds4_convert_to_anthropic(messages)

    assert system == "code carefully"
    assert converted[0]["content"][0] == {
        "type": "thinking",
        "thinking": "I need to inspect the repository first.",
    }
    assert converted[0]["content"][1]["type"] == "tool_use"
    assert converted[1]["content"][0]["type"] == "tool_result"


def test_ds4_conversion_translates_openai_image_parts_to_anthropic_blocks():
    gateway = LiteLLMGateway()
    messages = [
        Message(
            role="user",
            content=[
                {"type": "text", "text": "what is in this image?"},
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64,aGVsbG8="},
                },
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/jpg;base64,d29ybGQ="},
                },
            ],
        )
    ]

    _system, converted = gateway._ds4_convert_to_anthropic(messages)

    assert converted == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "what is in this image?"},
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": "aGVsbG8=",
                    },
                },
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": "d29ybGQ=",
                    },
                },
            ],
        }
    ]


# ---------------------------------------------------------------------------
# Prompt caching
# ---------------------------------------------------------------------------


def _msgs(*roles_contents):
    """Helper to build LiteLLM-shaped dicts."""
    return [{"role": r, "content": c} for r, c in roles_contents]


def test_caching_marks_system_and_last_two_for_anthropic(monkeypatch):
    """The sliding-window caching pattern: system + last 2 non-system get marked.
    Intermediate user/assistant turns are left alone so the cache window
    sweeps forward with the conversation."""
    monkeypatch.delenv("SUPERQODE_DISABLE_PROMPT_CACHE", raising=False)
    gateway = LiteLLMGateway()

    msgs = _msgs(
        ("system", "you are helpful"),
        ("user", "first"),
        ("assistant", "first reply"),
        ("user", "second"),
        ("assistant", "second reply"),
    )
    out = gateway._apply_prompt_caching(msgs, provider="anthropic")

    # System message: content lifted to a list with cache_control on the last block.
    assert isinstance(out[0]["content"], list)
    assert out[0]["content"][0]["cache_control"] == {"type": "ephemeral"}

    # Middle two messages untouched.
    assert out[1]["content"] == "first"
    assert out[2]["content"] == "first reply"

    # Last two non-system messages marked.
    assert isinstance(out[3]["content"], list)
    assert out[3]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert isinstance(out[4]["content"], list)
    assert out[4]["content"][0]["cache_control"] == {"type": "ephemeral"}


def test_caching_uses_copilot_marker_for_github_copilot():
    """GitHub Copilot's API uses a distinct field name."""
    gateway = LiteLLMGateway()
    out = gateway._apply_prompt_caching(
        _msgs(("system", "S"), ("user", "U")), provider="github-copilot"
    )
    assert "copilot_cache_control" in out[0]["content"][0]
    assert "cache_control" not in out[0]["content"][0]


def test_caching_skipped_for_unsupported_provider():
    """OpenAI auto-caches without explicit markers; never add them."""
    gateway = LiteLLMGateway()
    msgs = _msgs(("system", "S"), ("user", "U"))
    out = gateway._apply_prompt_caching(msgs, provider="openai")
    assert out == msgs  # no mutation


def test_caching_disabled_via_env(monkeypatch):
    monkeypatch.setenv("SUPERQODE_DISABLE_PROMPT_CACHE", "1")
    gateway = LiteLLMGateway()
    msgs = _msgs(("system", "S"), ("user", "U"))
    out = gateway._apply_prompt_caching(msgs, provider="anthropic")
    assert out == msgs


def test_caching_is_idempotent():
    """Running through caching twice must not nest markers or duplicate."""
    gateway = LiteLLMGateway()
    msgs = _msgs(("system", "S"), ("user", "U"))
    once = gateway._apply_prompt_caching(msgs, provider="anthropic")
    twice = gateway._apply_prompt_caching(once, provider="anthropic")
    assert once == twice


def test_caching_preserves_existing_content_blocks():
    """If content is already a list of blocks (e.g. multi-part user msg with
    an image), tag only the last text block  -  don't clobber the structure."""
    gateway = LiteLLMGateway()
    msgs = [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": "..."}},
                {"type": "text", "text": "describe this"},
            ],
        }
    ]
    out = gateway._apply_prompt_caching(msgs, provider="anthropic")
    assert out[0]["content"][0] == {"type": "image_url", "image_url": {"url": "..."}}
    assert out[0]["content"][1]["cache_control"] == {"type": "ephemeral"}


def test_caching_skips_empty_string_content():
    """Don't promote an empty string to a content block  -  would be a wire-
    format error on some providers."""
    gateway = LiteLLMGateway()
    msgs = [{"role": "user", "content": ""}]
    out = gateway._apply_prompt_caching(msgs, provider="anthropic")
    assert out[0]["content"] == ""


def test_caching_handles_empty_message_list():
    gateway = LiteLLMGateway()
    assert gateway._apply_prompt_caching([], provider="anthropic") == []


@pytest.mark.parametrize("provider", ["bedrock", "amazon-bedrock", "vertex", "openrouter"])
def test_caching_supported_provider_aliases_get_marked(provider):
    """Bedrock/Vertex host Anthropic models  -  same cache_control field.
    OpenRouter routes Anthropic models too."""
    gateway = LiteLLMGateway()
    msgs = _msgs(("system", "S"), ("user", "U"))
    out = gateway._apply_prompt_caching(msgs, provider=provider)
    assert "cache_control" in out[0]["content"][0]
