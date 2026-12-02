"""Tests for Sprint 5: Post-ship Monitor, guarded Learn proposals, and Multi-Repo discovery."""
# ruff: noqa: F811

import json
import sys

from click.testing import CliRunner

from test_factory_definition import project, git, rewrite  # noqa: F401
from test_factory_verification import make_completed, simulated_probes  # noqa: F401
from superqode.commands.factory import factory
from superqode.factory import delivery, inbox, monitor_learn, multirepo, verification


def test_post_ship_monitor_detects_regression_and_surfaces_in_inbox_then_learn_proposes(
    project, monkeypatch, simulated_probes
):
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "direct_main",
                "owner": "owner@superqode.dev",
                "target_branch": "main",
                "auto_ship_low_risk": True,
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    if git(root, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        git(root, "branch", "-M", "main")
    verification.verify_factory(run, root=root)
    delivery.deliver_direct_main(run, root=root, push=False)

    # 1. Passing monitor check keeps Inbox clear
    healthy = monitor_learn.run_monitor_check(
        run, root=root, command=f"{sys.executable} -c 'print(43)'"
    )
    assert healthy["passed"] is True
    assert inbox.collect_inbox(root)["counts"]["needs_answer"] == 0

    # 2. Failing post-ship monitor regression surfaces in Inbox with revert_delivery action
    regressed = monitor_learn.run_monitor_check(
        run, root=root, command=f"{sys.executable} -c 'import sys; sys.exit(1)'"
    )
    assert regressed["passed"] is False
    assert regressed["followup_recommended"] is True

    board = inbox.collect_inbox(root)
    assert board["counts"]["needs_answer"] == 1
    alert = board["buckets"]["needs_answer"][0]
    assert "regression" in alert["title"].lower()
    assert "revert_delivery" in alert["actions"]

    # 3. Guarded Learn synthesizes ONE review-only proposal and surfaces it in learn_proposals
    cli = CliRunner()
    learn_res = cli.invoke(factory, ["learn", "propose", "--project", str(root), "--json"])
    assert learn_res.exit_code == 0, learn_res.output
    data = json.loads(learn_res.output)
    assert data["created"] is True
    prop = data["proposal"]
    assert prop["proposal_only"] is True
    assert prop["requires_held_out_replay"] is True
    assert prop["requires_human_adoption"] is True
    assert prop["dominant_signal"] == "post_ship_regression"

    board_after = inbox.collect_inbox(root)
    assert board_after["counts"]["learn_proposals"] == 1


def test_multirepo_discovery_ranks_impacted_repos_and_flags_low_confidence(project, tmp_path):
    payments = tmp_path / "payments-svc"
    orders = tmp_path / "orders-svc"
    payments.mkdir()
    orders.mkdir()
    (payments / "stripe_webhook.py").write_text("def handle_invoice_refund():\n    return True\n")
    (orders / "cart_checkout.py").write_text("def reserve_inventory():\n    return True\n")

    rewrite(
        project,
        lambda d: d["data_context"].update(
            repositories=[
                {
                    "id": "payments",
                    "path": str(payments),
                    "role": "Stripe billing and invoice refunds",
                },
                {"id": "orders", "path": str(orders), "role": "Cart checkout and inventory"},
            ]
        ),
    )

    # Clear ticket -> high confidence pointing directly at payments
    found = multirepo.discover_impacted_repositories(
        project, "Fix stripe webhook invoice refund timeout"
    )
    assert found["repository_count"] == 2
    assert found["impacted"][0]["id"] == "payments"
    assert found["confidence"] >= 0.5
    assert found["needs_human_confirmation"] is False

    # Vague ticket -> zero matches -> pauses for human confirmation
    vague = multirepo.discover_impacted_repositories(project, "Improve performance")
    assert vague["confidence"] == 0.0
    assert vague["needs_human_confirmation"] is True

    # CLI `sq factory discover`
    cli = CliRunner()
    res = cli.invoke(
        factory,
        [
            "discover",
            "Fix cart checkout inventory reservation",
            "--project",
            str(project),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    out = json.loads(res.output)
    assert out["impacted"][0]["id"] == "orders"


def test_workflow_archetypes_and_visual_mutate_rpc_and_cli(project, tmp_path, monkeypatch):
    from click.testing import CliRunner
    from superqode.commands.factory import factory
    from superqode.desktop_service.service import DesktopService
    from superqode.factory.definition import validate_definition
    from superqode.factory.demo import workflow_archetype

    # 1. All 4 industry workflow archetypes validate cleanly
    expected = {
        "amp-ship-fast": ("direct_main", 3),
        "warp-issue-to-pr": ("pull_request", 4),
        "parallel-review-qa": ("pull_request", 5),
        "kiro-full-loop": ("show", 7),
    }
    for name, (delivery_mode, stage_count) in expected.items():
        data = workflow_archetype(name, owner="alex@team")
        validate_definition(data)
        assert data["governance"]["delivery"]["mode"] == delivery_mode
        assert len(data["orchestration"]["stages"]) == stage_count

    # 2. Desktop RPC `factory.workflow.mutate` end-to-end visual builder operations
    monkeypatch.setenv("SUPERQODE_HOME", str(tmp_path / "home"))
    service = DesktopService(tmp_path / "desktop")
    pid = service.open_project(str(project))["id"]
    try:
        applied = service.dispatch(
            "factory.workflow.mutate",
            {"project": pid, "op": "apply_archetype", "archetype": "parallel-review-qa"},
        )
        assert "parallel-review-qa" in applied["yaml"]
        stage_ids = [n["id"] for n in applied["graph"]["nodes"]]
        assert {"security-audit", "qa-verify"}.issubset(set(stage_ids))

        added = service.dispatch(
            "factory.workflow.mutate",
            {
                "project": pid,
                "op": "add_stage",
                "id": "perf-check",
                "role": "perf-auditor",
                "mode": "read_only",
                "goal": "Check hot-path latency regressions.",
                "depends_on": ["implement"],
                "human_gate": True,
            },
        )
        assert "perf-check" in [n["id"] for n in added["graph"]["nodes"]]

        toggled = service.dispatch(
            "factory.workflow.mutate",
            {"project": pid, "op": "toggle_gate", "id": "perf-check", "human_gate": False},
        )
        perf_node = next(n for n in toggled["graph"]["nodes"] if n["id"] == "perf-check")
        assert perf_node["human_gate"] is False

        updated = service.dispatch(
            "factory.workflow.mutate",
            {
                "project": pid,
                "op": "update_stage",
                "id": "perf-check",
                "goal": "Benchmark p99 latency under load.",
            },
        )
        assert "Benchmark p99 latency under load." in updated["yaml"]

        delivery = service.dispatch(
            "factory.workflow.mutate",
            {
                "project": pid,
                "op": "set_delivery",
                "mode": "direct_main",
                "owner": "sre-oncall",
                "target_branch": "main",
            },
        )
        assert "mode: direct_main" in delivery["yaml"]
        assert "owner: sre-oncall" in delivery["yaml"]

        removed = service.dispatch(
            "factory.workflow.mutate",
            {"project": pid, "op": "remove_stage", "id": "perf-check"},
        )
        assert "perf-check" not in [n["id"] for n in removed["graph"]["nodes"]]
    finally:
        service.close()

    # 3. CLI `sq factory workflow archetype amp-ship-fast --json`
    cli = CliRunner()
    res = cli.invoke(
        factory,
        [
            "workflow",
            "archetype",
            "amp-ship-fast",
            "--owner",
            "shashi",
            "--project",
            str(project),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    payload = json.loads(res.output)
    assert payload["archetype"] == "amp-ship-fast"
    assert payload["delivery_mode"] == "direct_main"
    assert payload["stages"] == ["triage", "implement", "verify"]
