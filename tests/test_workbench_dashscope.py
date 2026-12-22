"""Exercise Workbench's ACP → model → tool → model path without paid inference."""

import asyncio
import json

import httpx
import pytest

from superqode.acp.server import SuperQodeAcpAgent, text_block
from superqode.providers.gateway import openai_fast


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["openai", "qwen-intl"])
async def test_workbench_streamed_tool_round_trip(tmp_path, monkeypatch, provider):
    model = "qwen4-35b-a3b"
    base = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    monkeypatch.chdir(tmp_path)
    for name, value in {
        "SUPERQODE_ACP_SPEC": "template:workbench",
        "SUPERQODE_ACP_PROVIDER": provider,
        "SUPERQODE_ACP_MODEL": model,
        "HLB_OFFLINE": "1",
        "HLB_REASONING_EFFORT": "high",
        "HLB_MAX_OUTPUT_TOKENS": "4096",
        "HLB_CONTEXT_WINDOW": "1000000",
        "OPENAI_BASE_URL": base,
        "OPENAI_API_KEY": "sk-test",
        "QWEN_INTL_API_BASE": base,
        "QWEN_INTL_API_KEY": "sk-test",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    for name in (
        "SUPERQODE_REASONING_EFFORT",
        "SUPERQODE_MAX_OUTPUT_TOKENS",
        "SUPERQODE_DISABLE_FAST_HTTP",
    ):
        monkeypatch.delenv(name, raising=False)
    seen = []

    async def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        if len(seen) == 1:
            calls = [
                {"index": 0, "id": "call_a", "function": {"name": "write_file"}},
                {"index": 0, "function": {"arguments": '{"path":"ok.txt",'}},
                {"index": 0, "function": {"arguments": '"content":"ready"}'}},
            ]
            deltas = [{"tool_calls": [call]} for call in calls]
            finish = "tool_calls"
        else:
            deltas = [{"content": "Completed."}]
            finish = "stop"
        events = [{"choices": [{"delta": d}]} for d in deltas]
        events.append({"choices": [{"delta": {}, "finish_reason": finish}]})
        events.append(
            {
                "choices": [],
                "usage": {"prompt_tokens": 90, "completion_tokens": 10, "total_tokens": 100},
            }
        )
        return httpx.Response(
            200, text="".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        monkeypatch.setattr(openai_fast, "_shared_client", lambda: (client, True))
        agent = SuperQodeAcpAgent()
        sid = (await agent.new_session(cwd=str(tmp_path))).session_id
        try:
            result = await asyncio.wait_for(
                agent.prompt(prompt=[text_block("Write ready to ok.txt")], session_id=sid), 15
            )
        finally:
            await agent.close_session(sid)
    assert result.stop_reason == "end_turn"
    assert len(seen) == 2
    for url, body in seen:
        assert url == base + "/chat/completions"
        assert body["model"] == model
        assert "thinking_budget" not in body
        assert body["reasoning_effort"] == "high"
        assert body.get("max_completion_tokens", body.get("max_tokens")) == 4096
        assert body["stream_options"]["include_usage"]
        tools = {t["function"]["name"] for t in body["tools"]}
        assert "write_file" in tools and not tools.intersection({"web_search", "web_fetch"})
    assert any(m.get("tool_call_id") == "call_a" for m in seen[1][1]["messages"])
    assert (tmp_path / "ok.txt").read_text() == "ready"
