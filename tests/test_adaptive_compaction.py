"""Tests for adaptive context compaction (auto-scales to the model's window)."""

import pytest

from superqode.agent.loop import AgentConfig, AgentLoop, AgentMessage


class _FakeContextManager:
    def count_tokens(self, messages):
        return sum(max(1, len(str(m.get("content", ""))) // 4) for m in messages)


def _make_loop(window=0, **cfg_kwargs):
    loop = AgentLoop.__new__(AgentLoop)
    loop.config = AgentConfig(provider="x", model="y", context_window=window, **cfg_kwargs)
    loop.context_manager = _FakeContextManager()
    loop._cached_context_window = window or 8192
    return loop


def test_budgets_scale_with_window():
    small = _make_loop(4096)._compaction_budgets()
    large = _make_loop(200000)._compaction_budgets()
    # (threshold, keep_recent, window)
    assert small[2] == 4096 and large[2] == 200000
    # Threshold leaves a reserve and is below the window.
    assert small[0] < 4096 and large[0] < 200000
    # Larger window => larger absolute keep-recent budget.
    assert large[1] > small[1]
    # Reserve is capped (~16k) on huge windows, not 15% of 200k.
    assert (large[2] - large[0]) <= 16384


def test_threshold_below_window_with_reserve():
    threshold, keep_recent, window = _make_loop(32000)._compaction_budgets()
    reserve = window - threshold
    assert reserve >= 512
    assert keep_recent + reserve < window  # tail + reserve never swallow the window


def test_explicit_overrides_respected():
    loop = _make_loop(32000, compaction_reserve_tokens=2000, keep_recent_tokens=5000)
    threshold, keep_recent, window = loop._compaction_budgets()
    assert window - threshold == 2000
    assert keep_recent == 5000


def test_compaction_active_default_on_and_env_opt_out(monkeypatch):
    loop = _make_loop(8192)
    monkeypatch.delenv("SUPERQODE_AUTO_COMPACT", raising=False)
    assert loop._compaction_active() is True
    monkeypatch.setenv("SUPERQODE_AUTO_COMPACT", "0")
    assert loop._compaction_active() is False
    monkeypatch.setenv("SUPERQODE_AUTO_COMPACT", "on")
    assert loop._compaction_active() is True


def test_effective_window_prefers_config():
    assert _make_loop(64000)._effective_context_window() == 64000


def test_1m_window_compaction_is_capped_and_overridable(monkeypatch):
    from superqode.pipy.compaction import CompactionSettings, should_compact

    monkeypatch.delenv("SUPERQODE_COMPACT_AT_TOKENS", raising=False)
    threshold, _keep, window = _make_loop(1_000_000)._compaction_budgets()
    assert window == 1_000_000
    assert threshold == AgentLoop.DEFAULT_MAX_COMPACTION_TOKENS == 200_000
    assert should_compact(205_000, 1_000_000, CompactionSettings()) is True
    assert should_compact(190_000, 1_000_000, CompactionSettings()) is False

    monkeypatch.setenv("SUPERQODE_COMPACT_AT_TOKENS", "128000")
    assert _make_loop(1_000_000)._compaction_budgets()[0] == 128_000
    assert should_compact(130_000, 1_000_000, CompactionSettings()) is True

    monkeypatch.setenv("SUPERQODE_COMPACT_AT_TOKENS", "full")
    assert _make_loop(1_000_000)._compaction_budgets()[0] == 1_000_000 - 16384
    assert should_compact(500_000, 1_000_000, CompactionSettings()) is False


def test_session_budget_guardrails(monkeypatch):
    monkeypatch.delenv("SUPERQODE_MAX_SESSION_TOKENS", raising=False)
    monkeypatch.delenv("SUPERQODE_MAX_SESSION_COST_USD", raising=False)
    assert AgentLoop._session_budget_exceeded(50_000_000, 100.0) is None

    monkeypatch.setenv("SUPERQODE_MAX_SESSION_TOKENS", "2000000")
    assert AgentLoop._session_budget_exceeded(1_999_999, 0.0) is None
    msg = AgentLoop._session_budget_exceeded(2_000_000, 0.0)
    assert msg is not None and "SUPERQODE_MAX_SESSION_TOKENS" in msg

    monkeypatch.delenv("SUPERQODE_MAX_SESSION_TOKENS", raising=False)
    monkeypatch.setenv("SUPERQODE_MAX_SESSION_COST_USD", "2.50")
    assert AgentLoop._session_budget_exceeded(0, 2.49) is None
    cost_msg = AgentLoop._session_budget_exceeded(0, 2.50)
    assert cost_msg is not None and "SUPERQODE_MAX_SESSION_COST_USD" in cost_msg


def test_token_budgeted_split_keeps_recent_tail():
    loop = _make_loop(8192)
    # 10 messages, ~400 tokens each (1600 chars). keep_recent=1000 => ~3 kept.
    msgs = [AgentMessage(role="user", content="x" * 1600) for _ in range(10)]
    dicts = [{"role": m.role, "content": m.content} for m in msgs]
    split = loop._token_budgeted_split(msgs, dicts, 1000)
    tail = len(msgs) - split
    assert 2 <= tail <= 4  # keeps a token-budgeted tail, not a fixed count


@pytest.mark.asyncio
async def test_no_compaction_when_under_threshold():
    loop = _make_loop(32000)
    msgs = [AgentMessage(role="user", content="short message")]
    out = await loop._maybe_summarize(msgs)
    assert out is msgs  # returns the same list untouched


@pytest.mark.asyncio
async def test_disabled_via_env_is_noop(monkeypatch):
    monkeypatch.setenv("SUPERQODE_AUTO_COMPACT", "0")
    loop = _make_loop(2048)
    msgs = [AgentMessage(role="user", content="x" * 100000)]  # way over any window
    out = await loop._maybe_summarize(msgs)
    assert out is msgs  # opted out -> no compaction even when huge


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["none", "prefix", "model", "cap", "cancel"])
async def test_background_snapshot_never_replaces_newer_work(monkeypatch, change):
    import asyncio
    from superqode.agent import background_compaction as bg
    from superqode.harness.templates import workbench_template

    monkeypatch.setenv("SUPERQODE_BACKGROUND_COMPACTION", "1")
    monkeypatch.delenv("SUPERQODE_MAX_SESSION_TOKENS", raising=False)
    monkeypatch.delenv("SUPERQODE_MAX_SESSION_COST_USD", raising=False)
    loop = _make_loop(window=8192, harness_spec=workbench_template())
    loop.session_id = "demo"
    loop.gateway = object()
    started = asyncio.Event()
    release = asyncio.Event()

    async def compact(head, *args, **kwargs):
        assert [m.role for m in head] == ["assistant", "tool"]
        started.set()
        await release.wait()
        return "first result"

    monkeypatch.setattr("superqode.agent.compaction.compact_history", compact)

    def messages():
        return [
            AgentMessage(role="system", content="policy"),
            AgentMessage(role="user", content="task"),
            AgentMessage(role="assistant", content="", tool_calls=[{"id": "a"}]),
            AgentMessage(role="tool", content="result", tool_call_id="a"),
            AgentMessage(role="assistant", content="still working"),
        ]

    current = messages()
    rows = [vars(m) for m in current]
    await bg.prepare(loop, current, rows, 1)
    task = loop._pending_summary.task
    await asyncio.wait_for(started.wait(), timeout=1)
    await bg.prepare(loop, current, rows, 1)
    assert loop._pending_summary.task is task
    current.append(AgentMessage(role="user", content="new work"))
    if change == "prefix":
        current[0].content = "new policy"
    elif change == "model":
        loop.config.model = "other"
    elif change == "cap":
        monkeypatch.setenv("SUPERQODE_MAX_SESSION_TOKENS", "500")
    elif change == "cancel":
        loop.cancel()
    release.set()
    result = await bg.apply(loop, current, [vars(m) for m in current], 500)
    await asyncio.gather(task, return_exceptions=True)
    if change == "none":
        assert result[:2] == current[:2] and result[-2:] == current[-2:]
        assert result[2].content.endswith("first result")
    else:
        assert result is None
    assert loop._pending_summary is None
