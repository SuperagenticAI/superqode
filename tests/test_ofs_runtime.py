"""Executable OFS controller contracts and actual existing-harness smoke runs."""

import copy
import json
from pathlib import Path
import subprocess

import pytest
import yaml

from superqode.ofs.controller import Controller
from superqode.ofs.planning import prepare
from superqode.ofs.resolution import overlay, resolve
from superqode.ofs.state import Store
from superqode.ofs.validation import validate


def write(root, name, data, body=None):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False)
    path.write_text("---\n" + text + "---\n" + body if body is not None else text)


@pytest.fixture
def factory(tmp_path):
    root = tmp_path / "factory"
    write(
        root,
        "factory.yaml",
        {
            "schemaVersion": "0.1",
            "name": "test",
            "repositories": [],
            "workerDefaults": {"model": "synthetic/passthrough"},
            "blueprint": {
                "worker": "foreman",
                "start": {"to": "first"},
                "stages": {
                    "first": {"worker": "foreman", "prompt": "Prepare the change", "to": "end"}
                },
            },
        },
    )
    write(root, "workers/foreman/worker.md", {"workerRole": "foreman"}, "Coordinate the task")
    return root


def change(root, callback):
    data = yaml.safe_load((root / "factory.yaml").read_text())
    callback(data)
    write(root, "factory.yaml", data)


@pytest.fixture
def store(tmp_path):
    value = Store(tmp_path / "state")
    yield value
    value.close()


class Adapter:
    def __init__(self, decisions=None):
        self.requests = []
        self.decisions = list(decisions or [])

    def __call__(self, request):
        self.requests.append(copy.deepcopy(request))
        if request["operation"] != "stage":
            answer = self.decisions.pop(0)
            content = answer if isinstance(answer, str) else json.dumps(answer)
        else:
            content = "Result from " + request["worker"]
        return {"content": content, "tokens": 10, "cost_usd": 0}


def start(factory, store, adapter, **options):
    plan = prepare(factory, **options)
    controller = Controller(store, adapter)
    run = controller.create(plan, "Do the requested work", expected=plan["digest"])
    return controller, run["id"]


def test_overlay_replacement_null_and_additive_repositories():
    parent = {
        "model": "a/m",
        "runner": "local",
        "networkPolicy": {},
        "secrets": ["A"],
        "mcpServers": {"a": {"url": "https://a"}},
        "requiredRepos": [{"owner": "a", "name": "b"}],
    }
    result = overlay(
        parent,
        {
            "model": None,
            "runner": None,
            "networkPolicy": None,
            "secrets": [],
            "mcpServers": {},
            "requiredRepos": [{"owner": "a", "name": "b"}, {"owner": "c", "name": "d"}],
        },
    )
    assert (
        result["model"] == "a/m" and result["runner"] == "local" and result["networkPolicy"] == {}
    )
    assert result["secrets"] == [] and result["mcpServers"] == {}
    assert len(result["requiredRepos"]) == 2
    assert parent["secrets"] == ["A"]


def test_sparse_harness_override_clears_only_clearable_fields():
    parent = {
        "harness": {
            "type": "superqode",
            "model": "a/m",
            "reasoningLevel": "high",
            "auth": {"source": "environment"},
        }
    }
    child = {"harness": {"type": None, "model": None, "reasoningLevel": None, "auth": None}}
    result = overlay(parent, child)["harness"]
    assert result == {"type": "superqode", "model": "a/m", "reasoningLevel": None, "auth": None}


def test_worker_automation_and_scorer_inheritance_are_independent(factory):
    change(factory, lambda d: d.update(scorerDefaults={"model": "judge/model"}))
    write(factory, "workers/helper/worker.md", {"model": "helper/model"}, "helper")
    write(
        factory,
        "automations/event/automation.md",
        {
            "worker": "helper",
            "triggers": [{"provider": "test", "event": "ready"}],
            "model": "override/model",
        },
        "event body",
    )
    write(
        factory,
        "scorers/quality/scorer.md",
        {
            "name": "Quality",
            "scopeMode": "task",
            "labels": [{"value": "pass", "score": 1}, {"value": "fail", "score": 0}],
            "passingScore": 1,
        },
        "rubric",
    )
    result = resolve(validate(factory).tree)
    assert result["workers"]["helper"]["model"] == "helper/model"
    assert result["automations"]["event"]["model"] == "override/model"
    assert result["scorers"]["quality"]["model"] == "judge/model"


def test_same_worker_stages_keep_one_session(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"].update(
            second={"worker": "foreman", "prompt": "Continue", "to": "end"}
        ),
    )
    change(factory, lambda d: d["blueprint"]["stages"]["first"].update(to="second"))
    adapter = Adapter()
    controller, identity = start(factory, store, adapter)
    assert controller.advance(identity)["status"] == "completed"
    assert len(adapter.requests) == 2
    assert adapter.requests[0]["session"] == adapter.requests[1]["session"]
    assert "Result from foreman" in adapter.requests[1]["prompt"]
    assert controller.advance(identity)["status"] == "completed"
    assert len(adapter.requests) == 2


def test_nested_child_runs_return_to_parent_session(factory, store):
    write(factory, "workers/helper/worker.md", {}, "helper")
    change(
        factory,
        lambda d: d["blueprint"]["stages"].update(
            {
                "first": {
                    "worker": "helper",
                    "start": {"to": "inner"},
                    "stages": {"inner": {"worker": "helper", "prompt": "child", "to": "end"}},
                    "to": "finish",
                },
                "finish": {"worker": "foreman", "prompt": "Return result", "to": "end"},
            }
        ),
    )
    adapter = Adapter()
    controller, identity = start(factory, store, adapter)
    assert controller.advance(identity)["status"] == "completed"
    assert [r["worker"] for r in adapter.requests] == ["helper", "foreman"]
    assert adapter.requests[0]["session"] != adapter.requests[1]["session"]


def test_ordered_semantic_transitions_and_loops(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            to=[{"stage": "first", "when": "revise"}, {"stage": "end", "when": "done"}]
        ),
    )
    adapter = Adapter([{"holds": [True, True]}, {"holds": [False, True]}])
    controller, identity = start(factory, store, adapter)
    assert controller.advance(identity)["status"] == "completed"
    assert [r["operation"] for r in adapter.requests] == [
        "stage",
        "transition",
        "stage",
        "transition",
    ]
    assert len({r["session"] for r in adapter.requests}) == 1


def test_gates_pause_after_stage_and_reject_unrelated_answers(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            gates={"scope": {"prompt": "Approve scope?", "outputs": "approved or revise"}}
        ),
    )
    adapter = Adapter([{"satisfied": False}, {"satisfied": True}])
    controller, identity = start(factory, store, adapter)
    result = controller.advance(identity)
    assert result["status"] == "waiting_human" and len(adapter.requests) == 1
    token = result["waiting_gate"]["token"]
    with pytest.raises(ValueError, match="currently open"):
        controller.answer(identity, token="stale", response="approved", actor="owner")
    controller.answer(identity, token=token, response="What does this mean?", actor="owner")
    result = controller.advance(identity)
    assert result["status"] == "waiting_human"
    assert result["waiting_gate"]["token"] != token
    controller.answer(
        identity, token=result["waiting_gate"]["token"], response="approved", actor="owner"
    )
    assert controller.advance(identity)["status"] == "completed"
    assert len([r for r in adapter.requests if r["operation"] == "stage"]) == 1
    assert (
        controller.status(identity, include_outputs=True)["answers"]["first"]["scope"]["actor"]
        == "owner"
    )


def test_conditional_gate_is_checked_before_pausing(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            gates={"scope": {"when": "schema change", "prompt": "Approve?", "outputs": "approved"}}
        ),
    )
    controller, identity = start(factory, store, Adapter([{"holds": False}]))
    assert controller.advance(identity)["status"] == "completed"


@pytest.mark.parametrize(
    "decision",
    [
        {"holds": [1]},
        {"holds": [True, False]},
        {"target": "arbitrary"},
        "not JSON",
        '{"holds":[true],"holds":[false]}',
    ],
)
def test_model_cannot_invent_edges_or_malformed_decisions(factory, store, decision):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(to=[{"stage": "end", "when": "done"}]),
    )
    controller, identity = start(factory, store, Adapter([decision]))
    assert controller.advance(identity)["status"] == "blocked"


def test_effect_budget_stops_infinite_loop(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            to=[{"stage": "first", "when": "continue"}, {"stage": "end", "when": "done"}]
        ),
    )
    adapter = Adapter([{"holds": [True, False]}] * 5)
    controller, identity = start(factory, store, adapter, max_effects=3)
    result = controller.advance(identity)
    assert result["status"] == "blocked" and result["effects_used"] == 3
    assert len(adapter.requests) == 3


def test_completed_receipts_survive_reopening_and_gate_pause(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            gates={"gate": {"prompt": "Approve", "outputs": "approved"}}
        ),
    )
    adapter = Adapter([{"satisfied": True}])
    controller, identity = start(factory, store, adapter)
    result = controller.advance(identity)
    controller = Controller(store, adapter)
    controller.answer(
        identity, token=result["waiting_gate"]["token"], response="approved", actor="owner"
    )
    assert controller.advance(identity)["status"] == "completed"
    assert len(adapter.requests) == 2


def test_uncertain_effect_requires_explicit_retry_and_counts_attempts(factory, store):
    def interrupted(request):
        raise RuntimeError("provider may have completed")

    controller, identity = start(factory, store, interrupted)
    result = controller.advance(identity)
    assert result["status"] == "uncertain" and result["effects_used"] == 1
    adapter = Adapter()
    controller = Controller(store, adapter)
    assert controller.advance(identity)["status"] == "uncertain"
    assert not adapter.requests
    with store.lock():
        store.retry(
            identity, result["uncertain_effect"], "Operator accepts possible repeated provider call"
        )
    result = controller.advance(identity)
    assert result["status"] == "completed" and result["effects_used"] == 2


def test_plan_digest_and_capabilities_gate_admission(factory, store):
    plan = prepare(factory)
    with pytest.raises(ValueError, match="reviewed"):
        Controller(store, Adapter()).create(plan, "Task", expected="stale")
    change(factory, lambda d: d.update(mcpServers={"server": {"command": "must-not-run"}}))
    plan = prepare(factory)
    assert "mcp_adapter_required" in plan["blockers"]
    with pytest.raises(ValueError, match="blocked"):
        Controller(store, Adapter()).create(plan, "Task", expected=plan["digest"])


def test_pinned_plan_ignores_later_factory_edits(factory, store):
    adapter = Adapter()
    controller, identity = start(factory, store, adapter)
    (factory / "factory.yaml").write_text("invalid")
    assert controller.advance(identity)["status"] == "completed"


def test_state_lock_prevents_competing_controllers(store):
    second = Store(store.root)
    try:
        with store.lock():
            with pytest.raises(ValueError, match="Another"):
                with second.lock():
                    pass
    finally:
        second.close()


def test_real_native_harness_subprocess_runs_without_network(factory, store):
    plan = prepare(factory)
    controller = Controller(store)
    run = controller.create(plan, "Native OFS smoke", expected=plan["digest"])
    result = controller.advance(run["id"])
    assert result["status"] == "completed", result
    assert result["effects_used"] == 1
    assert (
        "Native OFS smoke" in controller.status(run["id"], include_outputs=True)["outputs"]["first"]
    )


def git(root, *args):
    return subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            "-C",
            str(root),
            *args,
        ],
        check=True,
        capture_output=True,
    ).stdout


def test_real_coding_harness_edits_only_private_clone(factory, store, tmp_path):
    source = tmp_path / "application"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "config", "user.name", "OFS Test")
    git(source, "config", "user.email", "ofs@example.invalid")
    (source / "answer.txt").write_text("before\n")
    git(source, "add", "answer.txt")
    git(source, "commit", "-qm", "Baseline")
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            prompt='***CALL_TOOL write {"path":"generated.txt","content":"after\\n"}'
        ),
    )
    plan = prepare(factory, allow_write=True)
    controller = Controller(store)
    run = controller.create(plan, "Change the answer", expected=plan["digest"], repository=source)
    result = controller.advance(run["id"])
    assert result["status"] == "completed", result
    assert (source / "answer.txt").read_text() == "before\n"
    assert not (source / "generated.txt").exists()
    assert not git(source, "status", "--porcelain").strip()
    patch = Path(result["candidate"]["path"]).read_text()
    assert "+after" in patch, patch
    assert not result["candidate"]["release_authorized"]


def add_scorer(factory, **kwargs):
    data = {
        "name": "Quality",
        "model": "judge/model",
        "scopeMode": "task",
        "labels": [{"value": "pass", "score": 1}, {"value": "fail", "score": 0}],
        "passingScore": 1,
    }
    data.update(kwargs)
    write(factory, "scorers/quality/scorer.md", data, "Judge whether the output meets the request")


def test_task_scorer_runs_in_separate_model_and_session(factory, store):
    add_scorer(factory)
    adapter = Adapter([{"label": "fail"}])
    controller, identity = start(factory, store, adapter)
    result = controller.advance(identity)
    assert result["status"] == "completed"
    assert result["scores"][0]["score"] == 0
    assert not result["scores"][0]["release_authority"]
    assert adapter.requests[1]["settings"]["model"] == "judge/model"
    assert adapter.requests[1]["session"] != adapter.requests[0]["session"]


def test_stage_scorer_and_sampling_zero(factory, store):
    add_scorer(factory)
    data = yaml.safe_load((factory / "scorers/quality/scorer.md").read_text().split("---")[1])
    data.pop("scopeMode")
    data["stages"] = ["first"]
    write(factory, "scorers/quality/scorer.md", data, "Judge")
    adapter = Adapter([{"label": "pass"}])
    controller, identity = start(factory, store, adapter)
    assert controller.advance(identity)["scores"][0]["target"] == "first"
    data["samplingRate"] = 0
    write(factory, "scorers/quality/scorer.md", data, "Judge")
    controller, identity = start(factory, store, Adapter())
    assert controller.advance(identity)["scores"] == []


def test_invalid_scorer_label_cannot_complete(factory, store):
    add_scorer(factory)
    controller, identity = start(factory, store, Adapter([{"label": "invented"}]))
    assert controller.advance(identity)["status"] == "blocked"


def test_state_receipt_recovery_does_not_repeat_completed_call(factory, store, monkeypatch):
    adapter = Adapter()
    controller, identity = start(factory, store, adapter)
    original = store.save
    failed = False

    def crash_after_receipt(run, state):
        nonlocal failed
        if (
            store.connection.execute(
                "SELECT count(*) FROM effects WHERE status='completed'"
            ).fetchone()[0]
            and not failed
        ):
            failed = True
            raise KeyboardInterrupt("controller crashed after durable effect receipt")
        return original(run, state)

    monkeypatch.setattr(store, "save", crash_after_receipt)
    controller.advance(identity)
    # Recovering a receipt does not require another provider call, even if the
    # controller was interrupted after receiving it.
    assert controller.advance(identity)["status"] == "completed"
    assert len(adapter.requests) == 1


def test_cancelled_run_never_calls_harness(factory, store):
    adapter = Adapter()
    controller, identity = start(factory, store, adapter)
    assert controller.cancel(identity)["status"] == "cancelled"
    assert controller.advance(identity)["status"] == "cancelled"
    assert not adapter.requests


def test_source_binding_does_not_allow_state_inside_source(factory, tmp_path):
    state = Store(factory / "runtime-state")
    try:
        plan = prepare(factory)
        with pytest.raises(ValueError, match="outside"):
            Controller(state, Adapter()).create(
                plan, "Task", expected=plan["digest"], repository=factory
            )
    finally:
        state.close()


def test_gate_order_survives_plan_persistence(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"]["first"].update(
            gates={
                "z-first": {"prompt": "First", "outputs": "approved"},
                "a-second": {"prompt": "Second", "outputs": "approved"},
            }
        ),
    )
    controller, identity = start(factory, store, Adapter([{"satisfied": True}]))
    result = controller.advance(identity)
    assert result["waiting_gate"]["name"] == "z-first"
    controller.answer(
        identity, token=result["waiting_gate"]["token"], response="approved", actor="owner"
    )
    assert controller.advance(identity)["waiting_gate"]["name"] == "a-second"


def test_direct_nested_stage_automation_enters_its_scope(factory, store):
    write(factory, "workers/helper/worker.md", {}, "helper")
    change(
        factory,
        lambda d: d["blueprint"]["stages"].update(
            {
                "first": {
                    "worker": "helper",
                    "start": {"to": "before"},
                    "stages": {
                        "before": {"worker": "helper", "prompt": "before", "to": "direct"},
                        "direct": {"worker": "helper", "prompt": "direct", "to": "end"},
                    },
                    "to": "end",
                },
            }
        ),
    )
    write(
        factory,
        "automations/direct/automation.md",
        {"stage": "direct", "triggers": [{"provider": "custom", "event": "ready"}]},
        "Start here",
    )
    adapter = Adapter()
    controller, identity = start(factory, store, adapter, automation="direct")
    assert controller.advance(identity)["status"] == "completed"
    assert len(adapter.requests) == 1
    assert adapter.requests[0]["prompt"].startswith("direct")


def test_plan_reports_scorer_model_and_environment_blockers(factory):
    add_scorer(factory, model="auto")
    assert "explicit_scorer_provider_model_required" in prepare(factory)["blockers"]
    assert (
        "explicit_scorer_provider_model_required"
        not in prepare(factory, judge_model="judge/model")["blockers"]
    )


def test_benchmark_matrix_replays_exact_commits_and_scores(factory, store, tmp_path):
    from superqode.ofs.benchmarks import Benchmarks, prepare_suite

    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "config", "user.name", "OFS Test")
    git(source, "config", "user.email", "ofs@example.invalid")
    (source / "value.txt").write_text("old")
    git(source, "add", ".")
    git(source, "commit", "-qm", "Old")
    revision = git(source, "rev-parse", "HEAD").decode().strip()
    (source / "value.txt").write_text("new")
    git(source, "commit", "-am", "New", "-q")
    write(
        factory,
        "benchmarks/replay/suite.yaml",
        {
            "name": "Replay",
            "scopeMode": "task",
            "tasks": ["case"],
            "configurations": [
                {"name": "a", "workers": [{"worker": "foreman", "model": "provider/model-a"}]},
                {"name": "b", "workers": [{"worker": "foreman", "model": "provider/model-b"}]},
            ],
        },
    )
    write(
        factory,
        "benchmarks/replay/tasks/case.yaml",
        {
            "title": "Case",
            "prompt": "Do task",
            "successCriteria": "Correct output",
            "startingRepoRefs": ["github:acme/source@" + revision],
        },
    )
    plan = prepare_suite(factory, "replay", judge_model="judge/model")
    adapter = Adapter([{"label": "pass"}, {"label": "fail"}])
    benchmarks = Benchmarks(store, adapter)
    created = benchmarks.create(plan, expected=plan["digest"], repository=source)
    for entry in created["entries"]:
        _, state = store.get(entry["run"])
        assert (Path(state["workspace"]) / "value.txt").read_text() == "old"
    result = benchmarks.advance(created["id"])
    assert result["completed"]
    assert [entry["result"]["scores"][0]["passed"] for entry in result["entries"]] == [True, False]
    assert (source / "value.txt").read_text() == "new"
    assert not result["release_authorized"]


def test_parent_environment_and_engine_sources_remain_unchanged(factory, store):
    import os

    root = Path(__file__).resolve().parents[1]
    paths = [
        root / "src/superqode/harness/kernel.py",
        root / "src/superqode/harness/templates.py",
        root / "src/superqode/agent/loop.py",
    ]
    before = {path: path.read_bytes() for path in paths}
    environment = dict(os.environ)
    plan = prepare(factory)
    controller = Controller(store)
    run = controller.create(plan, "Isolation smoke", expected=plan["digest"])
    assert controller.advance(run["id"])["status"] == "completed"
    assert dict(os.environ) == environment
    assert {path: path.read_bytes() for path in paths} == before


def test_cli_plan_start_advance_show_use_real_harness(factory, tmp_path, capsys):
    from superqode.ofs.__main__ import main

    state = str(tmp_path / "cli-state")
    assert main(["plan", str(factory)]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["execution_supported"] and not plan["execution_started"]
    assert (
        main(
            [
                "start",
                str(factory),
                "--state",
                state,
                "--digest",
                plan["digest"],
                "--task",
                "CLI smoke",
            ]
        )
        == 0
    )
    created = json.loads(capsys.readouterr().out)
    assert main(["advance", created["id"], "--state", state, "--live"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "completed"
    assert main(["show", created["id"], "--state", state, "--outputs"]) == 0
    assert "CLI smoke" in json.loads(capsys.readouterr().out)["outputs"]["first"]


def test_actual_native_session_history_survives_stages(factory, store):
    change(
        factory,
        lambda d: d["blueprint"]["stages"].update(
            second={"worker": "foreman", "prompt": "Continue the same conversation", "to": "end"}
        ),
    )
    change(factory, lambda d: d["blueprint"]["stages"]["first"].update(to="second"))
    plan = prepare(factory)
    controller = Controller(store)
    created = controller.create(plan, "Native continuity smoke", expected=plan["digest"])
    assert controller.advance(created["id"])["status"] == "completed"
    _, state = store.get(created["id"])
    conversations = list((Path(state["sessions"]) / "conversations").glob("*.jsonl"))
    assert len(conversations) == 1
    messages = [json.loads(line) for line in conversations[0].read_text().splitlines()]
    assert len([message for message in messages if message.get("role") == "user"]) == 2
    assert any("Prepare the change" in message.get("content", "") for message in messages)
    assert any(
        "Continue the same conversation" in message.get("content", "") for message in messages
    )


def test_cli_invalid_state_binding_does_not_create_files(factory, tmp_path):
    from superqode.ofs.__main__ import main

    source = tmp_path / "source"
    source.mkdir()
    target = source / "ofs-state"
    plan = prepare(factory)
    with pytest.raises(SystemExit):
        main(
            [
                "start",
                str(factory),
                "--state",
                str(target),
                "--repository",
                str(source),
                "--digest",
                plan["digest"],
                "--task",
                "Task",
            ]
        )
    assert not target.exists()


def test_candidate_cannot_shadow_the_worker_package(factory, store, tmp_path):
    source = tmp_path / "application"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "config", "user.name", "OFS Test")
    git(source, "config", "user.email", "ofs@example.invalid")
    package = source / "superqode"
    package.mkdir()
    marker = tmp_path / "shadow-executed"
    (package / "__init__.py").write_text(
        "from pathlib import Path\nPath(" + repr(str(marker)) + ").write_text('unsafe')\n"
    )
    git(source, "add", ".")
    git(source, "commit", "-qm", "Untrusted module name")
    plan = prepare(factory)
    controller = Controller(store)
    run = controller.create(
        plan, "Trusted worker smoke", expected=plan["digest"], repository=source
    )
    assert controller.advance(run["id"])["status"] == "completed"
    assert not marker.exists()


def test_worker_scorer_waits_for_completed_conversation(factory, store):
    add_scorer(factory)
    data = yaml.safe_load((factory / "scorers/quality/scorer.md").read_text().split("---")[1])
    data.pop("scopeMode")
    data["workers"] = ["foreman"]
    write(factory, "scorers/quality/scorer.md", data, "Grade the conversation")
    change(
        factory,
        lambda d: d["blueprint"]["stages"].update(
            second={"worker": "foreman", "prompt": "Continue", "to": "end"}
        ),
    )
    change(factory, lambda d: d["blueprint"]["stages"]["first"].update(to="second"))
    adapter = Adapter([{"label": "pass"}])
    controller, identity = start(factory, store, adapter)
    result = controller.advance(identity)
    assert result["status"] == "completed"
    assert [r["operation"] for r in adapter.requests] == ["stage", "stage", "score"]
    assert result["scores"][0]["target"] == "worker:foreman"
