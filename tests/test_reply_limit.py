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
