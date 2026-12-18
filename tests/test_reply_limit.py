from superqode.agent.reply_limit import clamp_max_output_tokens
from superqode.providers.gateway.openai_fast import _build_usage


def test_clamp_lowers_reply_under_the_window():
    assert (
        clamp_max_output_tokens(
            131_072,
            context_window=1_048_576,
            estimated_input_tokens=980_000,
        )
        == 1_048_576 - 980_000 - 8192
    )


def test_clamp_fills_room_when_the_harness_sends_no_limit():
    assert (
        clamp_max_output_tokens(
            None,
            context_window=200_000,
            estimated_input_tokens=10_000,
        )
        == 200_000 - 10_000 - 8192
    )


def test_unknown_window_leaves_the_request_alone():
    assert clamp_max_output_tokens(4096, context_window=0, estimated_input_tokens=100) == 4096
    assert clamp_max_output_tokens(None, context_window=0, estimated_input_tokens=100) is None


def test_usage_accepts_input_output_token_aliases():
    usage = _build_usage({"input_tokens": 40, "output_tokens": 8})
    assert usage is not None
    assert usage.prompt_tokens == 40
    assert usage.completion_tokens == 8
    assert usage.total_tokens == 48


def test_local_coding_defaults_to_bounded_output_and_respects_loaded_window():
    from types import SimpleNamespace
    from superqode.agent.loop import AgentLoop

    loop = object.__new__(AgentLoop)
    loop.config = SimpleNamespace(
        provider="ds4", model="deepseek-v4-flash", max_tokens=None, context_window=0
    )
    loop._cached_context_window = 100000
    loop.context_manager = SimpleNamespace(count_tokens=lambda *args: 5000)
    assert loop._bounded_max_tokens([], None) == 2048
    loop.config.max_tokens = 8192
    assert loop._bounded_max_tokens([], None) == 8192
    loop._cached_context_window = 6000
    assert 0 < loop._bounded_max_tokens([], None) < 1000
    loop.config.provider = "anthropic"
    loop.config.max_tokens = None
    assert loop._bounded_max_tokens([], None) is None
