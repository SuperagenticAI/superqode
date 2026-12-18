"""ATIF-v1.8 export from harness events."""

import json

import pytest

from superqode.harness.atif_export import ATIF_SCHEMA_VERSION, build_atif_trajectory
from superqode.harness.events import HarnessEvent


def _event(kind: str, **data) -> HarnessEvent:
    return HarnessEvent(type=kind, data=data, timestamp=1_700_000_000.0)


def test_pairs_same_name_calls_in_order_and_puts_usage_on_the_last_step():
    events = [
        _event("run_start", harness="systemone", provider="openai", model="demo"),
        _event("thinking", text="Look at the file."),
        _event("tool_call", tool_name="read_file", arguments={"path": "a.py"}),
        _event("tool_result", tool_name="read_file", success=True, output="one"),
        _event("tool_call", tool_name="read_file", arguments={"path": "b.py"}),
        _event("tool_result", tool_name="read_file", success=True, output="two"),
        _event("run_end", tokens_in=40, tokens_out=8, cost_usd=0.01),
    ]
    trajectory = build_atif_trajectory(
        events,
        prompt="Fix the bug",
        final_message="Done",
        session_id="sess",
        trajectory_id="run-1",
        harness="systemone",
        model="demo",
    )
    assert trajectory["schema_version"] == ATIF_SCHEMA_VERSION
    assert trajectory["trajectory_id"] == "run-1"
    assert [step["step_id"] for step in trajectory["steps"]] == [1, 2, 3]
    user, tools, final = trajectory["steps"]
    assert user["source"] == "user" and "tool_calls" not in user
    assert tools["reasoning_content"] == "Look at the file."
    assert [call["function_name"] for call in tools["tool_calls"]] == ["read_file", "read_file"]
    assert [call["arguments"]["path"] for call in tools["tool_calls"]] == ["a.py", "b.py"]
    results = tools["observation"]["results"]
    assert [row["content"] for row in results] == ["one", "two"]
    assert results[0]["source_call_id"] == tools["tool_calls"][0]["tool_call_id"]
    assert results[1]["source_call_id"] == tools["tool_calls"][1]["tool_call_id"]
    assert "metrics" not in tools
    assert final["metrics"]["prompt_tokens"] == 40
    assert final["metrics"]["completion_tokens"] == 8
    assert final["metrics"]["extra"]["scope"] == "run_total"
    assert trajectory["final_metrics"]["total_prompt_tokens"] == 40
    assert trajectory["final_metrics"]["total_completion_tokens"] == 8
    assert trajectory["final_metrics"]["total_cost_usd"] == 0.01
    assert trajectory["final_metrics"]["total_steps"] == 3
    assert final["timestamp"].endswith("Z")


def test_unpaired_result_is_not_linked_to_a_made_up_call():
    events = [
        _event("tool_call", tool_name="bash", arguments={"command": "pwd"}),
        _event("tool_result", tool_name="read_file", success=True, output="orphan"),
    ]
    trajectory = build_atif_trajectory(events, prompt="go", final_message="")
    tool_step = trajectory["steps"][1]
    assert tool_step["tool_calls"][0]["function_name"] == "bash"
    assert "observation" not in tool_step
    assert tool_step["extra"]["unpaired_tool_calls"] == [tool_step["tool_calls"][0]["tool_call_id"]]
    assert trajectory["extra"]["unpaired_observations"][0]["content"] == "orphan"
    ids = [row.get("source_call_id") for row in tool_step.get("observation", {}).get("results", [])]
    assert all(ids) is False or not ids


def test_protocol_usage_and_assistant_message_are_read_from_events():
    events = [
        {
            "type": "run.started",
            "data": {
                "descriptor": {"id": "systemone", "metadata": {"spec": "systemone"}},
                "provider": "doubleword",
                "model": "deepseek-ai/DeepSeek-V4.1-Flash",
            },
            "session_id": "sess",
            "run_id": "run-9",
        },
        {
            "type": "tool_call",
            "data": {"tool_name": "write_file", "arguments": {"path": "a.py", "content": "x"}},
        },
        {
            "type": "tool_result",
            "data": {"tool_name": "write_file", "success": False, "output": "", "error": "denied"},
        },
        {
            "type": "model.completed",
            "data": {"usage": {"input_tokens": 12, "output_tokens": 3, "cost_usd": 0.002}},
        },
        {"type": "message.created", "data": {"role": "assistant", "content": "wrote it"}},
    ]
    trajectory = build_atif_trajectory(events, prompt="write a.py")
    assert trajectory["agent"]["model_name"] == "deepseek-ai/DeepSeek-V4.1-Flash"
    assert trajectory["agent"]["extra"]["harness"] == "systemone"
    assert trajectory["steps"][-1]["message"] == "wrote it"
    assert trajectory["steps"][-1]["metrics"]["prompt_tokens"] == 12
    assert trajectory["steps"][1]["observation"]["results"][0]["content"] == "denied"


def test_round_trip_json_and_optional_atif_package(tmp_path):
    trajectory = build_atif_trajectory(
        [_event("run_end", tokens_in=1, tokens_out=1)],
        prompt="hi",
        final_message="ok",
        session_id="s",
    )
    path = tmp_path / "traj.json"
    path.write_text(json.dumps(trajectory))
    loaded = json.loads(path.read_text())
    assert loaded["steps"][0]["source"] == "user"
    atif = pytest.importorskip("atif")
    atif.v1.Trajectory.model_validate(loaded)
