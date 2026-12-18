"""Offline conformance checks against the released ATIF SDK."""

import asyncio
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from superqode.harness.atif_export import build_atif_trajectory
from superqode.harness.atif_v2 import Archive, consolidate_file, metrics
from superqode.harness.events import HarnessEvent


def event(kind, **data):
    return HarnessEvent(type=kind, run_id="private-run", data=data)


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def test_legacy_never_steals_an_identified_result():
    data = build_atif_trajectory(
        [
            event("tool_call", tool_name="read", tool_call_id="a"),
            event("tool_call", tool_name="read", tool_call_id="b", args={"path": "demo"}),
            event(
                "tool_result",
                metadata={"invocation_id": "b"},
                result="failed",
                is_error=True,
                tool_name="read",
            ),
        ],
        prompt="hello",
    )
    step = data["steps"][1]
    assert step["tool_calls"][1]["arguments"] == {"path": "demo"}
    assert step["observation"]["results"] == [{"source_call_id": "b", "content": "failed"}]
    assert step["extra"]["unpaired_tool_calls"] == ["a"]


def test_unknown_usage_is_not_zero():
    assert metrics(
        {
            "tokens_in": 10,
            "tokens_cached": 7,
            "cache_write_tokens": 3,
            "tokens_out": 4,
            "reasoning_tokens": 2,
        }
    ) == {
        "input_tokens": 10,
        "output_tokens": 4,
        "cache_read_tokens": 7,
        "cache_write_tokens": 3,
        "reasoning_tokens": 2,
    }
    assert metrics({"tokens_cached": 9, "reasoning_tokens": 3, "cost_usd": float("nan")}) == {}
    assert metrics({"tokens_in": 0, "tokens_out": 0, "tokens_cached": 0}) == {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
    }


@pytest.fixture
def sdk():
    return pytest.importorskip("atif.v2")


def test_private_stream_parentage_and_lifecycle(tmp_path, sdk):
    import atif

    sentinel = "private-run"
    with Archive(tmp_path, sentinel) as a:
        a(event("run_start"))
        a(event("model_response", tokens_in=15, tokens_out=4, tokens_cached=6))
        call = event(
            "tool_call", tool_name="run_code", arguments={"code": sentinel}, tool_call_id="p"
        )
        a(call)
        a(call)
        for name in ("a", "b"):
            a(
                event(
                    "nested_call", tool_call_id=name, tool_name="read_file", parent_tool_call_id="p"
                )
            )
        assert len(rows(a.first.events)) >= 6
        a(event("nested_result", tool_call_id="b", output=sentinel, success=False))
        a(event("nested_result", tool_call_id="a", output=sentinel, success=True))
        a(
            event(
                "nested_call",
                tool_name="mcp_" + sentinel,
                tool_call_id="m",
                parent_tool_call_id="p",
                mcp_target=[sentinel, sentinel],
            )
        )
        a(event("nested_result", tool_call_id="m", success=True))
        a(event("subagent_start", agent_id="child", parent_tool_call_id="p"))
        a(event("model_response", child_id="child", tokens_in=3, tokens_out=2))
        a(event("subagent_result", agent_id="child", success=True))
        a(event("tool_result", tool_call_id="p", success=True, output=sentinel))
        a(event("harness.compaction.end", tokens_before=80, strategy="summary", summary=sentinel))
        a(event("model_response", tokens_in=10, tokens_out=2))
        a(event("run_end", status="succeeded"))
        paths = a.finish({sentinel: sentinel})[0]
    for name in ("events", "trajectory"):
        path = Path(paths[name])
        assert not atif.validate(path)
        assert sentinel not in path.read_text()
        assert path.stat().st_mode & 0o077 == 0
    values = rows(paths["trajectory"])
    root, child = sorted(
        (r["trajectory"] for r in values if r["type"] == "trajectory"),
        key=lambda x: x["trajectory_depth"],
    )
    assert child["status"] == root["status"] == "completed"
    assert root["final_metrics"]["total_input_tokens"] == 25
    steps = [r["step"] for r in values if r["type"] == "step"]
    assert any(s.get("compaction", {}).get("tokens_before") == 80 for s in steps)
    actions = [a for s in steps for a in s.get("actions", [])]
    assert [a["name"] for a in actions] == [
        "run_code",
        "read_file",
        "read_file",
        "mcp_tool",
        "ask_subagent",
    ]
    assert actions[1]["errored"] is False and actions[2]["errored"] is True
    assert child["parent_action_id"] == actions[-1]["action_id"]
    assert all(a["parent_action_id"] == actions[0]["action_id"] for a in actions[1:])


def test_filtering_and_no_overwrite(tmp_path, sdk, monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "private-run")
    with Archive(tmp_path, "private-run", True) as a:
        a(event("run_start"))
        a(event("model_delta", text="private-"))
        a(event("model_delta", text="run"))
        a(event("run_end", status="succeeded"))
        path = a.finish({"private-run": "hello"})[0]
    for key in ("events", "trajectory"):
        text = Path(path[key]).read_text()
        assert "private-run" not in text
        assert "hello" in text
    with pytest.raises(FileExistsError):
        consolidate_file(path["events"], path["trajectory"])
    link = tmp_path / "link"
    link.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        Archive(link, "unsafe")


def test_synthetic_cli_dual_export(tmp_path, sdk):
    from superqode.commands.harness.run_history import harness_run

    result = CliRunner().invoke(
        harness_run,
        [
            "core",
            "example",
            "--provider",
            "synthetic",
            "--model",
            "passthrough",
            "--working-dir",
            str(tmp_path),
            "--store",
            "memory",
            "--json",
            "--atif",
            str(tmp_path / "v1.json"),
            "--atif-v2",
            str(tmp_path / "v2"),
        ],
    )
    assert result.exit_code == 0, result.output
    value = json.loads(result.stdout)
    assert json.loads(Path(value["atif"]).read_text())["schema_version"] == "ATIF-v1.8"
    assert len(value["atif_v2"]) == 1
    assert value["atif_v2"][0]["status"] == "completed"


@pytest.mark.asyncio
async def test_interrupted_run_is_not_success(tmp_path, sdk):
    with pytest.raises(asyncio.CancelledError):
        with Archive(tmp_path, "hidden") as a:
            a(event("run_start"))
            a(event("tool_call", tool_name="bash", tool_call_id="pending"))
            raise asyncio.CancelledError
    assert (
        next(r["trajectory"]["status"] for r in rows(a.first.final) if r["type"] == "trajectory")
        == "cancelled"
    )


def test_recover_trailing_partial_line_only(tmp_path, sdk):
    from superqode.harness.atif_v2 import recover_file

    with Archive(tmp_path, "test") as archive:
        archive(event("run_start"))
        archive(event("model_response", tokens_in=10))
        data = archive.first.events.read_bytes()
        archive(event("run_end", status="succeeded"))
        archive.finish()
    raw = tmp_path / "partial.atif-e.jsonl"
    raw.write_bytes(data + b'{"type":')
    target = tmp_path / "recovered.atif.jsonl"
    recover_file(raw, target)
    assert (
        next(r["trajectory"]["status"] for r in rows(target) if r["type"] == "trajectory")
        == "running"
    )
    assert raw.read_bytes() == data + b'{"type":'
    raw.write_bytes(data + b"broken\n" + data)
    with pytest.raises(ValueError):
        recover_file(raw, tmp_path / "bad.atif.jsonl")


def test_approval_and_reused_native_ids(tmp_path, sdk):
    with Archive(tmp_path, "test") as archive:
        archive(event("run_start"))
        for i in range(2):
            archive(event("model_response", tokens_in=10))
            archive(event("tool_call", tool_call_id="a", tool_name="bash"))
            archive(event("approval_decision", tool_call_id="a", action="reject"))
            archive(event("tool_result", tool_call_id="a", success=False))
        archive(event("run_end", status="failed"))
        path = archive.finish()[0]
    actions = [
        a for row in rows(path["trajectory"]) for a in row.get("step", {}).get("actions", [])
    ]
    assert len({a["action_id"] for a in actions}) == 2
    assert all(a["approval"]["decision"] == "rejected" for a in actions)


def test_no_dispatch_leaves_no_record(tmp_path, sdk):
    with Archive(tmp_path, "unused"):
        pass
    assert not list(tmp_path.iterdir())


def test_missing_sdk_stops_before_dispatch(tmp_path, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "atif", None)
    with pytest.raises(RuntimeError, match="superqode"):
        Archive(tmp_path, "unused")
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_builtin_stream_compaction_and_failed_terminal():
    from types import SimpleNamespace
    from superqode.agent.hooks import HookRegistry, AFTER_COMPACT
    from superqode.runtime.builtin import BuiltinRuntime

    hooks = HookRegistry()

    async def chunks(prompt, images=None):
        await hooks.fire(AFTER_COMPACT, None, 200, ["private"], "background")
        yield "partial"

    runtime = object.__new__(BuiltinRuntime)
    runtime._loop = SimpleNamespace(
        config=SimpleNamespace(tool_contract_version="workbench-v1"),
        hooks=hooks,
        on_tool_call=None,
        on_tool_result=None,
        on_thinking=None,
        on_systemone=None,
        run_streaming=chunks,
        last_stream_error="failed",
        last_stream_completed=False,
    )
    events = [e async for e in runtime.run_harness_events("demo")]
    assert events[1].type == "harness.compaction.end"
    assert events[1].data == {"tokens_before": 200, "strategy": "background"}
    assert events[-1].type == "model_result"
    assert events[-1].data["stopped_reason"] == "incomplete"


def test_published_example_is_valid_and_rebuildable(sdk, tmp_path):
    import atif

    root = Path(__file__).resolve().parents[1] / "examples" / "atif"
    events = root / "core.atif-e.jsonl"
    expected = root / "core.atif.jsonl"
    assert not atif.validate(events)
    assert not atif.validate(expected)
    target = tmp_path / "rebuilt.atif.jsonl"
    consolidate_file(events, target)
    assert rows(target) == rows(expected)
