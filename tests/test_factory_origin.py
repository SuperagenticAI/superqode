"""A Factory run records where the work came from without changing the goal."""

import json

from click.testing import CliRunner
import pytest

from test_factory_definition import project, resolved, rewrite  # noqa: F401
from test_factory_intake import configured, event  # noqa: F401
from test_factory_studio import studio  # noqa: F401
from superqode.commands.factory import factory
from superqode.factory import compile_factory, materialize_snapshot
from superqode.factory import intake
from superqode.factory.inbox import collect_inbox
from superqode.factory.origin import event_origin, normalize
from superqode.factory.runtime import _pinned_plan, admit_factory, factory_store
from superqode.workorders.models import WorkOrder, WorkOrderTask, WorkTaskRole
from superqode.workorders.runner import _task_prompt


def test_person_started_work_defaults_to_an_idea_and_keeps_the_goal(project):
    plan = compile_factory(
        resolved(project), root=project, goal="Fix the export freeze", origin=normalize("idea")
    )
    assert plan.work_order.goal == "Fix the export freeze"
    assert plan.work_order.metadata["origin"] == {"kind": "idea", "locator": "", "note": ""}
    materialize_snapshot(plan)
    order = admit_factory(plan, request_id="origin-idea", actor="test")
    assert _pinned_plan(order).work_order.metadata["origin"]["kind"] == "idea"


def test_cli_compile_records_a_failure_locator_without_putting_it_in_the_goal(project):
    result = CliRunner().invoke(
        factory,
        [
            "compile",
            "--project",
            str(project),
            "--goal",
            "Fix the export freeze",
            "--origin",
            "failure",
            "--origin-locator",
            "https://sentry.example/issues/1",
        ],
    )
    assert result.exit_code == 0, result.output
    order = json.loads(result.output)["work_order"]
    assert order["goal"] == "Fix the export freeze"
    assert order["metadata"]["origin"] == {
        "kind": "failure",
        "locator": "https://sentry.example/issues/1",
        "note": "",
    }


def test_webhooks_name_tracker_and_failure_and_leave_the_goal_as_the_task(configured):
    rewrite(
        configured,
        lambda data: data["orchestration"]["intake"].update(max_pending=5, max_per_hour=5),
    )
    expected = {
        "github": ("tracker", "https://github.com/fixture/app/issues/7"),
        "linear": ("tracker", "https://linear.app/fixture/issue/ENG-7"),
        "monitor": ("failure", "delivery-1"),
    }
    for kind, (origin_kind, locator) in expected.items():
        changes = {}
        if kind == "github":
            changes = {"issue": {"title": "Fix a fixture bug", "body": "", "html_url": locator}}
        elif kind == "linear":
            changes = {"data": {"title": "Fix a fixture bug", "url": locator}}
        raw, headers = event(kind, **changes)
        result = intake.receive(configured, kind, raw, headers)
        order = factory_store(configured, read_only=True).get(result["work_order_id"])
        assert order.metadata["origin"]["kind"] == origin_kind
        assert order.metadata["origin"]["locator"] == locator
        assert "Origin:" not in order.goal
        assert _pinned_plan(order)


def test_event_origin_uses_a_tracker_fallback_and_a_saved_idea_for_schedules():
    github = event_origin(
        "github",
        {"repository": {"full_name": "acme/app"}, "issue": {"number": 4, "title": "Fix"}},
    )
    assert github == {"kind": "tracker", "locator": "acme/app#4", "note": ""}
    assert event_origin("schedule", {})["kind"] == "idea"


def test_spec_stage_receives_one_origin_line_and_other_stages_do_not():
    order = WorkOrder(
        work_order_id="wo_origin",
        goal="Fix the total",
        repository="/tmp/unused",
        metadata={
            "factory": {"name": "demo"},
            "origin": {
                "kind": "failure",
                "locator": "https://sentry.example/issues/1",
                "note": "pasted stack",
            },
        },
    )
    spec = WorkOrderTask(
        task_id="spec",
        title="spec",
        goal="Write the plan",
        role=WorkTaskRole.INVESTIGATOR,
        metadata={"factory_stage": "spec"},
    )
    implement = WorkOrderTask(
        task_id="implement",
        title="implement",
        goal="Write the code",
        metadata={"factory_stage": "implement"},
    )
    spec_prompt = _task_prompt(order, spec)
    assert spec_prompt.count("Origin:") == 1
    assert "Origin: failure — https://sentry.example/issues/1" in spec_prompt
    assert "pasted stack" not in spec_prompt
    assert "Fix the total" in spec_prompt
    assert "Origin:" not in _task_prompt(order, implement)


def test_inbox_card_shows_the_kind_and_the_locator(project):
    rewrite(project, lambda data: data["orchestration"]["stages"][0].update(human_gate=True))
    plan = compile_factory(
        resolved(project),
        root=project,
        goal="Answer the customer",
        origin=normalize("customer", "https://support.example/9", "They cannot export."),
    )
    materialize_snapshot(plan)
    admit_factory(plan, request_id="origin-customer", actor="test")
    item = collect_inbox(project)["buckets"]["needs_gate"][0]
    assert item["goal"] == "Answer the customer"
    assert item["origin_kind"] == "customer"
    assert item["origin_locator"] == "https://support.example/9"
    assert item["origin_note"] == "They cannot export."


def test_factory_list_shows_the_recorded_origin_and_leaves_older_runs_blank(studio):
    rpc, root, _ = studio
    plan = compile_factory(resolved(root), root=root, goal="Older work")
    materialize_snapshot(plan)
    admit_factory(plan, request_id="origin-older", actor="test")
    draft = rpc("open", template="fix-and-verify")
    review = rpc("inspect", yaml=draft["yaml"])
    rpc(
        "save",
        **{k: review[k] for k in ("review", "digest", "expected_file_digest")},
        reason="Record where work starts",
    )
    review = rpc("inspect", yaml=draft["yaml"])
    rpc(
        "trial",
        **{k: review[k] for k in ("review", "digest")},
        confirmed=True,
        goal="Fix the export freeze",
        request_id="origin-list",
        origin={
            "kind": "failure",
            "locator": "https://sentry.example/issues/1",
            "note": "Checkout froze on export",
        },
    )
    rows = {row["goal"]: row for row in rpc("list")["runs"]}
    recorded = rows["Fix the export freeze"]
    assert recorded["origin_kind"] == "failure"
    assert recorded["origin_locator"] == "https://sentry.example/issues/1"
    assert recorded["origin_note"] == "Checkout froze on export"
    assert rows["Older work"]["origin_kind"] == ""
    assert rows["Older work"]["origin_locator"] == ""
    assert rows["Older work"]["origin_note"] == ""


def test_origin_rejects_an_unknown_kind_and_a_multiline_locator():
    with pytest.raises(ValueError, match="Origin kind"):
        normalize("tweet")
    with pytest.raises(ValueError, match="single line"):
        normalize("conversation", "https://slack.example/a\nb")
