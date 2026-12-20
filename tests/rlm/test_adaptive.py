"""Native RLM conformance on scripted provider turns. Never needs credentials."""

import asyncio
from dataclasses import replace
import json

import pytest

from superqode.pipy.ai import FakeStream, text_response, tool_response
from superqode.pipy.ai.models import resolve_model
from superqode.pipy.messages import ToolCall
from superqode.providers.intellect import FREE_MODEL
from superqode.rlm.coding_session import RLMCodingSession, RLMCodingSessionOptions
from superqode.rlm.profile import RLMProfile
from superqode.rlm.budget import BudgetPolicy, BudgetBusyError, RLMBudget
from superqode.rlm.settings import configured, save_settings
from superqode.harness.catalog import resolve_harness, list_harnesses
from superqode.harness.templates import rlm_template

MODEL = resolve_model(FREE_MODEL, provider="openrouter")


def cell(code, id="a"):
    return ToolCall(id=id, name="ipython", arguments={"code": code})


async def create(tmp_path, source, model=MODEL, **kwargs):
    return await RLMCodingSession.create(
        RLMCodingSessionOptions(
            cwd=tmp_path,
            session_root=tmp_path / "sessions",
            model=model,
            stream_fn=source,
            durable_children=False,
            **kwargs,
        )
    )


@pytest.mark.asyncio
async def test_cell_loop_edit_and_jobs(tmp_path):
    s = await create(tmp_path, FakeStream())
    assert [t.name for t in s.tools] == ["ipython", "wait"]
    run = s._kernel.execute
    path = tmp_path / "item"
    path.write_text("aaa")
    for before in ("", "aa", "b"):
        result = await run(f"await edit('item',{before!r},'x')")
        assert result.error and path.read_text() == "aaa"
    result = await run(
        "import asyncio\nloop = asyncio.get_running_loop()\nawait edit('item','aaa','beta')\nawait asyncio.sleep(0, result=loop is asyncio.get_running_loop())"
    )
    assert not result.error and result.value_repr == "True"
    assert path.read_text() == "beta"
    result = await run(
        "job = await rlm.shell.run('sleep 0.2 && cat item',yield_after=0)\n(job.running, loop is asyncio.get_running_loop())"
    )
    assert result.value_repr == "(True, True)", result.error
    result = await run("done=await job.result()\n(done.running, done.exit_code, done.text)")
    assert result.value_repr == "(False, 0, 'beta')", result.error
    wait = s.tools[1].execute_fn
    first = await wait("1", {"timeout": 0})
    second = await wait("2", {"timeout": 0})
    assert json.loads(first.content[0].text)["events"][0]["kind"] == "job"
    assert json.loads(second.content[0].text)["timed_out"]


@pytest.mark.asyncio
async def test_programmatic_child_and_recoverable_identity(tmp_path):
    source = FakeStream([text_response("child result")])
    s = await create(tmp_path, source)
    run = s._kernel.execute
    result = await asyncio.wait_for(
        run(
            "child=await rlm.agent.spawn('answer', name='worker')\nawait (await rlm.agent.get('worker')).result()"
        ),
        5,
    )
    assert result.value_repr == "'child result'", result.error
    assert (
        await run("await (await rlm.agent.get(child.id)).result()")
    ).value_repr == "'child result'"
    assert (await run("await rlm.agent.get('missing')")).error
    wait = s.tools[1].execute_fn
    assert "child result" in (await wait("1", {"timeout": 1})).content[0].text
    assert not json.loads((await wait("2", {"timeout": 0})).content[0].text)["events"]


@pytest.mark.asyncio
async def test_symbolic_input_and_bounded_output(tmp_path):
    source = FakeStream(
        [tool_response(cell("print('H'*14000+'needle'+'T'*14000)")), text_response("done")]
    )
    s = await create(tmp_path, source)
    text = "Task " + "A" * 21000 + "secret-middle" + "B" * 22000
    result = await s.prompt(text)
    assert result.text == "done"
    import re

    first = source.calls[0].messages[-1].text
    assert "secret-middle" not in first and len(first) < 3000
    identity = re.search(r"obs-[a-f0-9]+", first).group()
    read = await s._kernel.execute(f"len(history.text('{identity}'))")
    assert read.value_repr == str(len(text)), read.error
    preview = source.calls[1].messages[-1].text
    assert "needle" not in preview and "HHHH" in preview and "TTTT" in preview
    identity = re.search(r"obs-[a-f0-9]+", preview).group()
    read = await s._kernel.execute(f"'needle' in history.text('{identity}')")
    assert read.value_repr == "True", read.error
    assert not (await s._kernel.execute("(await history()).messages")).error


@pytest.mark.asyncio
async def test_multiple_calls_rejected_before_mutation(tmp_path):
    write = "workspace.write('unexpected','x')"
    source = FakeStream([tool_response(cell(write), cell(write, "b")), text_response("recovered")])
    s = await create(tmp_path, source)
    assert (await s.prompt("do one action")).text == "recovered"
    assert not (tmp_path / "unexpected").exists()
    assert all(m.is_error for m in source.calls[-1].messages[-2:])


@pytest.mark.asyncio
async def test_generic_fallback_and_exact_identity(tmp_path):
    for i, (model, profile) in enumerate(
        [
            (replace(MODEL, id="copy-" + FREE_MODEL), RLMProfile()),
            (MODEL, RLMProfile(adaptation="generic")),
        ]
    ):
        s = await create(tmp_path / str(i), FakeStream(), model, profile=profile)
        assert [t.name for t in s.tools] == ["python"]
        assert "edit" not in s._kernel.globals


def test_single_project_record_and_snapshot(tmp_path):
    spec = configured(
        rlm_template(), {"sandbox": "docker", "adaptation": "generic", "budget": {"max_calls": 10}}
    )
    for _ in range(3):
        snap = save_settings(spec, tmp_path, snapshot=True)
    assert not (tmp_path / ".superqode" / "rlm.yaml").exists()
    assert len(list(snap.parent.glob("*.yaml"))) == 1
    for _ in range(3):
        assert save_settings(spec, tmp_path) == tmp_path / ".superqode" / "rlm.yaml"
    assert resolve_harness("rlm", root=tmp_path).spec.runtime.config["adaptation"] == "generic"
    assert resolve_harness("rlm-monty", root=tmp_path).spec.runtime.config["sandbox"] == "monty"
    assert not any(h.path == snap for h in list_harnesses(tmp_path))


def test_shared_slots(tmp_path):
    one, two = (RLMBudget(tmp_path / "budget.db", BudgetPolicy(), max_active=4) for _ in range(2))
    ids = [one.admit(lane, "agent", "model") for lane in ("root", "semantic", "child", "child")]
    with pytest.raises(BudgetBusyError):
        two.admit("child", "agent", "model")
    one.finish(ids.pop())
    two.admit("child", "agent", "model")


@pytest.mark.asyncio
async def test_nested_children_at_one_slot_make_progress(tmp_path):
    # A parent's tool execution must not hold a model-call lease.
    source = FakeStream(
        [
            tool_response(cell("nested=await rlm.agent.spawn('nested')\nawait nested.result()")),
            text_response("grandchild"),
            text_response("parent"),
        ]
    )
    s = await create(tmp_path, source, max_parallel=1)
    result = await asyncio.wait_for(
        s._kernel.execute("child=await rlm.agent.spawn('parent')\nawait child.result()"), 8
    )
    assert result.value_repr == "'parent'", result.error
    output = source.calls[-1].messages[-1].text
    assert output.splitlines()[0] == "'grandchild'"
    assert '"kind": "child"' in output
    assert s.budget.snapshot()["total"]["calls"] == 3


@pytest.mark.asyncio
async def test_wire_defaults_and_summary_guard(tmp_path):
    from superqode.pipy.stream import Context, StreamOptions
    from superqode.pipy.ai.gateway import GatewayStream
    from superqode.providers.gateway.openai_fast import _build_request
    from superqode.rlm.interaction import model_stream
    from types import SimpleNamespace

    bodies = []

    class Transport:
        async def stream_completion(self, **kwargs):
            bodies.append(_build_request(kwargs, kwargs["model"], stream=True)[2])
            yield SimpleNamespace(
                content="ok",
                finish_reason="stop",
                cost=SimpleNamespace(total_cost=0, reported=True),
                usage=SimpleNamespace(total_tokens=10),
            )

    s = await create(tmp_path, FakeStream())
    stream = model_stream(GatewayStream(Transport()), MODEL, s.profile, s.history, s.tools)
    for tools in (s.tools, None):
        async for event in stream(
            MODEL,
            Context("system", [], tools),
            StreamOptions(reasoning="xhigh", extra={"single_action": True}),
        ):
            if event.type == "done":
                assert event.message.usage.cost_reported
    assert len(bodies) == 2
    for body in bodies:
        assert body["model"] == FREE_MODEL
        assert body["top_p"] == 0.95 and body["temperature"] == 1
        assert body["provider"] == {
            "allow_fallbacks": False,
            "max_price": {"prompt": 0, "completion": 0},
        }
        assert body["reasoning"] == {"effort": "max"}
        assert body["parallel_tool_calls"] is False
    assert bodies[0]["tool_choice"] == "auto"
    assert bodies[1]["tool_choice"] == "none"
    with pytest.raises(ValueError, match="Free RLM"):
        stream(replace(MODEL, id="paid"), Context("system", []), StreamOptions())


@pytest.mark.asyncio
async def test_abort_during_async_cell(tmp_path):
    s = await create(tmp_path, FakeStream())
    task = asyncio.create_task(s._kernel.execute("import asyncio\nawait asyncio.sleep(30)"))
    for _ in range(100):
        if s._kernel.async_runner.current:
            break
        await asyncio.sleep(0.01)
    await s.abort()
    assert "CancelledError" in (await asyncio.wait_for(task, 1)).error
    assert (await s._kernel.execute("await asyncio.sleep(0,result=42)")).value_repr == "42"


def test_desktop_saves_and_reopens_one_rlm(tmp_path):
    from superqode.desktop_service.configuration import configured_spec
    from superqode.desktop_service.connect_workflow import save_harness
    from superqode.desktop_service.recursive import _card

    for adaptation in ("generic", "auto"):
        reviewed = configured_spec(
            tmp_path, {"mode": "rlm", "config": {"sandbox": "docker", "adaptation": adaptation}}
        )
        row = save_harness(tmp_path, "rlm", reviewed["yaml"])
        assert row["id"] == "rlm" and _card("rlm", tmp_path)["sandbox"] == "docker"
        assert resolve_harness("rlm", root=tmp_path).spec.runtime.config["adaptation"] == adaptation
    assert not (tmp_path / ".superqode" / "harnesses").exists()


def test_offline_model_picker(monkeypatch):
    from superqode.desktop_service import connections
    from superqode.providers.intellect import PAID_MODEL

    monkeypatch.setattr(connections, "_provider_api_model_ids", lambda *a, **kw: ([], False))
    ids = connections.connection_catalog("openrouter")["example_models"]
    assert {FREE_MODEL, PAID_MODEL} <= set(ids)


def test_linked_settings_do_not_silently_revert_to_host(tmp_path):
    defaults = tmp_path / ".superqode" / "rlm.yaml"
    defaults.parent.mkdir()
    defaults.symlink_to(tmp_path / "missing.yaml")
    with pytest.raises(ValueError, match="linked RLM"):
        resolve_harness("rlm", root=tmp_path)


def test_worker_rejects_boundary_or_paid_route_change(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from superqode.rlm import root_runtime as runtime
    from superqode.providers.intellect import PAID_MODEL

    monkeypatch.setattr(runtime, "runtime_dir", lambda *args: tmp_path)
    manifest = dict(
        provider="openrouter", model=FREE_MODEL, metadata={"rlm_config": {"sandbox": "host"}}
    )
    client = runtime.RootRuntimeClient("active", manifest)
    client.manifest_path.write_text(json.dumps(manifest))
    monkeypatch.setattr(client, "status", lambda: SimpleNamespace(alive=True))
    client._ensure_started()
    client.manifest["model"] = PAID_MODEL
    with pytest.raises(runtime.RootRuntimeError, match="free RLM route"):
        client._ensure_started()
    client.manifest["model"] = FREE_MODEL
    client.manifest["metadata"]["rlm_config"]["sandbox"] = "docker"
    with pytest.raises(runtime.RootRuntimeError, match="permissions"):
        client._ensure_started()


@pytest.mark.asyncio
async def test_compaction_retains_live_kernel_and_original_input(tmp_path):
    from superqode.pipy.compaction import CompactionSettings
    import re

    source = FakeStream(
        [
            tool_response(cell("sentinel = 42")),
            text_response("first"),
            text_response("second"),
            text_response("summary"),
        ]
    )
    session = await create(
        tmp_path, source, compaction_settings=CompactionSettings(keep_recent_tokens=1)
    )
    original = "A" * 35000 + "B"
    await session.prompt(original)
    receipt = re.search(r"obs-[a-f0-9]+", source.calls[0].messages[-1].text).group()
    await session.prompt("continue")
    compacted = await session.harness.compact()
    assert compacted and compacted.summary == "summary"
    result = await session._kernel.execute(f"(sentinel, len(history.text('{receipt}')))")
    assert result.value_repr == "(42, 35001)", result.error


@pytest.mark.asyncio
async def test_prompt_respects_disabled_children_and_budget(tmp_path):
    source = FakeStream([text_response("ok")])
    s = await create(tmp_path, source, max_depth=0, budget_policy=BudgetPolicy(max_calls=3))
    await s.prompt("review")
    prompt = source.calls[0].system_prompt
    assert "rlm.agent.spawn" not in prompt
    assert "depth limit" in prompt and "3 model calls" in prompt
