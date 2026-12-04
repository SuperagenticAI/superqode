"""CLI commands for the Factory Attention Inbox, Ship/Show/Ask delivery, and Terminal Studio."""

from __future__ import annotations

import json

import click


@click.command("inbox")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--limit", default=50, type=int, help="Maximum recent WorkOrders to scan")
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def inbox(project: str, limit: int, json_output: bool):
    """Show the Factory Attention Inbox (questions, gates, SuperGauge releases, Learn proposals)."""
    from superqode.factory.inbox import BUCKET_ORDER, collect_inbox

    try:
        data = collect_inbox(project, limit=limit)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(data, indent=2))
        return

    click.echo(f"Factory Attention Inbox ({data['total']} item(s))")
    labels = {
        "needs_answer": "Needs Answer / Triage",
        "needs_gate": "Gate Approvals",
        "needs_release": "SuperGauge Releases",
        "learn_proposals": "Learn Proposals",
        "trace_findings": "SuperTrace Findings",
    }
    if not data["total"]:
        click.echo("  Inbox zero — no Factory runs waiting on human attention.")
        return

    for bucket in BUCKET_ORDER:
        items = data["buckets"][bucket]
        if not items:
            continue
        click.echo(f"\n[{labels[bucket]} · {len(items)}]")
        for item in items:
            wo = item.get("work_order_id") or item.get("proposal_id") or ""
            verdict = f" gauge={item['verdict'].upper()}" if item.get("verdict") else ""
            risk = f" risk={item['merge_risk']}" if item.get("merge_risk") else ""
            mode = f" mode={item['delivery_mode']}" if item.get("delivery_mode") else ""
            click.echo(f"  - {wo}: {item['title']}{verdict}{risk}{mode}")
            if item.get("detail"):
                click.echo(f"      {item['detail']}")


@click.command("deliver")
@click.argument("work_order_id")
@click.option(
    "--mode",
    type=click.Choice(["pull_request", "direct_main", "show", "local_apply"]),
    default=None,
    help="Delivery mode (defaults to governance.delivery.mode in factory.yaml)",
)
@click.option("--owner", default="", help="Accountable owner name/email")
@click.option("--title", default="", help="Commit or pull request title")
@click.option("--branch", default="", help="Branch name (for pull_request mode)")
@click.option("--target-branch", default="", help="Target branch (default: main)")
@click.option("--draft", is_flag=True, help="Open PR as draft (pull_request mode)")
@click.option("--push/--no-push", default=False, help="Push commit/branch to remote")
@click.option(
    "--open-pr/--no-open-pr", default=True, help="Run `gh pr create` when pushing a PR branch"
)
@click.option(
    "--require-approval/--allow-unapproved",
    default=True,
    help="Require release signature unless low-risk auto-ship applies",
)
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def deliver(
    work_order_id: str,
    mode: str | None,
    owner: str,
    title: str,
    branch: str,
    target_branch: str,
    draft: bool,
    push: bool,
    open_pr: bool,
    require_approval: bool,
    project: str,
    json_output: bool,
):
    """Deliver a SuperGauge-verified WorkOrder (PR Ask, Direct-to-Main Ship/Show, or local apply)."""
    from superqode.factory.delivery import (
        build_delivery_preview,
        deliver_direct_main,
        deliver_pull_request,
    )
    from superqode.factory.release import apply_approved

    try:
        preview = build_delivery_preview(work_order_id, root=project)
        chosen_mode = mode or preview["policy"]["mode"]
        if chosen_mode == "pull_request":
            result = deliver_pull_request(
                work_order_id,
                root=project,
                title=title,
                branch=branch,
                base_branch=target_branch,
                draft=draft,
                push=push,
                open_pr=open_pr,
                require_approval=require_approval,
                owner=owner,
            )
        elif chosen_mode in {"direct_main", "show"}:
            result = deliver_direct_main(
                work_order_id,
                root=project,
                owner=owner,
                title=title,
                target_branch=target_branch,
                show_mode=(chosen_mode == "show"),
                push=push,
                require_approval=require_approval,
            )
        else:
            order = apply_approved(
                work_order_id,
                root=project,
                candidate_id=preview["candidate_id"],
                candidate_digest=preview["candidate_digest"],
            )
            result = {
                "mode": "local_apply",
                "work_order_id": order.work_order_id,
                "status": order.status.value,
            }
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    click.echo(
        f"Delivered {work_order_id} via {result['mode']} "
        f"(branch={result.get('branch', 'local')}, commit={str(result.get('commit', ''))[:10]})"
    )
    if result.get("pr_url"):
        click.echo(f"PR: {result['pr_url']}")
    if result.get("receipt_path"):
        click.echo(f"SuperGauge AQR receipt: {result['receipt_path']}")


@click.group("pr")
def pr():
    """Credential-split GitHub pull request delivery for verified Factory runs."""
    pass


@pr.command("open")
@click.argument("work_order_id")
@click.option("--title", default="", help="Pull request title")
@click.option("--branch", default="", help="Branch name (auto-generated if omitted)")
@click.option("--base", "base_branch", default="", help="Base branch (default: main)")
@click.option("--owner", default="", help="Accountable owner name/email")
@click.option("--draft", is_flag=True, help="Open as a draft pull request")
@click.option("--push/--no-push", default=True, help="Push branch and run `gh pr create`")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def pr_open(
    work_order_id: str,
    title: str,
    branch: str,
    base_branch: str,
    owner: str,
    draft: bool,
    push: bool,
    project: str,
    json_output: bool,
):
    """Open a pull request from a SuperGauge-verified Factory candidate."""
    from superqode.factory.delivery import deliver_pull_request

    try:
        result = deliver_pull_request(
            work_order_id,
            root=project,
            title=title,
            branch=branch,
            base_branch=base_branch,
            draft=draft,
            push=push,
            open_pr=push,
            require_approval=False,
            owner=owner,
        )
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    click.echo(f"Created PR branch {result['branch']} ({result['commit'][:10]})")
    if result.get("pr_url"):
        click.echo(f"Pull Request: {result['pr_url']}")


@click.command("ship")
@click.argument("work_order_id")
@click.option("--owner", default="", help="Named accountable owner (Amp Ship/Show model)")
@click.option("--title", default="", help="Commit message title")
@click.option("--target-branch", default="", help="Target branch (default: main)")
@click.option("--show", "show_mode", is_flag=True, help="Ship with async Show summary markdown")
@click.option("--push/--no-push", default=False, help="Push target branch to origin after landing")
@click.option(
    "--require-approval/--allow-unapproved",
    default=True,
    help="Require release signature unless low-risk auto-ship applies",
)
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def ship(
    work_order_id: str,
    owner: str,
    title: str,
    target_branch: str,
    show_mode: bool,
    push: bool,
    require_approval: bool,
    project: str,
    json_output: bool,
):
    """Ship a SuperGauge-verified change directly to main with owner accountability and 1-click rollback."""
    from superqode.factory.delivery import deliver_direct_main

    try:
        result = deliver_direct_main(
            work_order_id,
            root=project,
            owner=owner,
            title=title,
            target_branch=target_branch,
            show_mode=show_mode,
            push=push,
            require_approval=require_approval,
        )
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    click.echo(
        f"Shipped {work_order_id} directly to {result['branch']} ({result['commit'][:10]}) "
        f"owner={result['owner']} rollback={result['rollback_commit'][:10]}"
    )
    click.echo(f"SuperGauge AQR receipt: {result['receipt_path']}")


@click.command("revert")
@click.argument("work_order_id")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def revert(work_order_id: str, project: str, json_output: bool):
    """One-click rollback of a direct-to-main Factory delivery."""
    from superqode.factory.delivery import revert_delivery

    try:
        result = revert_delivery(work_order_id, root=project)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    click.echo(
        f"Reverted {work_order_id} on {result['branch']} via {result['strategy']} "
        f"(back to {result['rollback_commit'][:10]})"
    )


@click.command("studio")
@click.option("--project", default=".", type=click.Path(file_okay=False))
def studio(project: str):
    """Launch the interactive full-screen Terminal Factory Studio (Inbox + Live Flowchart)."""
    from superqode.widgets.factory_studio import run_factory_studio_tui

    run_factory_studio_tui(project)


@click.command("metrics")
@click.option("--days", default=30, type=int, help="Lookback window in days (default: 30)")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def metrics(days: int, project: str, json_output: bool):
    """Show the 4 North-Star Factory Economics KPIs and harness Pareto breakdown."""
    from superqode.factory.economics import compute_economics, display_cost

    try:
        data = compute_economics(project, days=days)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(data, indent=2))
        return

    kpis = data["kpis"]
    click.echo(
        f"Factory Economics ({data['days']}d · {data['total_runs']} runs · {data['verified_ships']} SuperGauge ships)"
    )
    click.echo(
        f"  Cost / Accepted Ship : {display_cost(kpis['cost_per_ship_usd'])}  "
        f"(reported {display_cost(kpis['total_cost_usd'])}, {kpis['cost_covered_runs']}/{data['total_runs']} runs covered)"
    )
    click.echo(f"  Avg Cycle Time       : {kpis['avg_cycle_seconds']:.1f}s")
    click.echo(
        f"  Ship Rate            : {kpis['ship_rate'] * 100:.1f}%  (Path Adherence: {kpis['path_adherence_rate'] * 100:.1f}%)"
    )
    click.echo(
        f"  Avg Rework Loops     : {kpis['avg_rework_loops']:.2f}  (Human Gates Decided: {kpis['human_gates_decided']})"
    )
    if data["by_harness"]:
        click.echo("\nHarness Breakdown:")
        for row in data["by_harness"]:
            star = " ★" if row["pareto_optimal"] else ""
            click.echo(
                f"  - {row['key']}: ship={row['ship_rate'] * 100:.0f}% "
                f"avg_cost={display_cost(row['avg_cost_usd'])} "
                f"({row['cost_covered_runs']}/{row['runs']} covered) cycle={row['avg_cycle_seconds']:.1f}s{star}"
            )


@click.command("graph")
@click.option(
    "--wo", "work_order_id", default="", help="Overlay live stage statuses from a WorkOrder"
)
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def graph(work_order_id: str, project: str, json_output: bool):
    """Render the binding Factory workflow flowchart and live stage statuses."""
    from pathlib import Path

    from superqode.factory.telemetry import blueprint_graph
    from superqode.widgets.factory_studio import render_workflow_flowchart

    try:
        if json_output:
            click.echo(json.dumps(blueprint_graph(project, work_order_id=work_order_id), indent=2))
            return
        click.echo(render_workflow_flowchart(Path(project).resolve(), work_order_id))
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc


@click.command("monitor")
@click.argument("work_order_id")
@click.option("--command", "check_command", default="", help="Post-ship health/regression command")
@click.option("--timeout", default=60, type=int, help="Command timeout in seconds")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def monitor(work_order_id: str, check_command: str, timeout: int, project: str, json_output: bool):
    """Run a post-ship Monitor check on a delivered Factory WorkOrder."""
    from superqode.factory.monitor_learn import run_monitor_check

    try:
        receipt = run_monitor_check(
            work_order_id, root=project, command=check_command, timeout=timeout
        )
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(receipt, indent=2))
        return
    status = "HEALTHY" if receipt["passed"] else "REGRESSION"
    click.echo(
        f"Monitor {work_order_id}: {status} (commit={receipt['commit'][:10]}, "
        f"duration={receipt['duration_seconds']}s)"
    )
    if not receipt["passed"]:
        click.echo(f"  Error: {receipt['error']}")
        click.echo(f"  1-click rollback: sq factory revert {work_order_id}")


@click.group("learn")
def learn():
    """Guarded continuous improvement from SuperGauge holds, failures, and review feedback."""
    pass


@learn.command("propose")
@click.option(
    "--target",
    type=click.Choice(["workflow", "skill", "harness", "route"]),
    default="workflow",
    help="Surface for the single bounded proposal",
)
@click.option("--runs", default=20, type=int, help="Recent WorkOrders to analyze")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def learn_propose(target: str, runs: int, project: str, json_output: bool):
    """Synthesize ONE reviewable Learn proposal (never auto-adopted) into the Attention Inbox."""
    from superqode.factory.monitor_learn import propose_learn_update

    try:
        result = propose_learn_update(project, from_runs=runs, target=target)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    if not result.get("created"):
        click.echo(result.get("reason", "No Learn proposal needed."))
        return
    prop = result["proposal"]
    click.echo(
        f"Created Learn proposal {prop['id']} (signal={prop['dominant_signal']}, target={prop['target']})"
    )
    click.echo(f"  Summary: {prop['summary']}")
    click.echo("  Status: proposal_only (review & replay on held-out tasks before adoption)")


@click.command("discover")
@click.argument("goal")
@click.option(
    "--threshold",
    default=0.5,
    type=float,
    help="Confidence threshold before pausing for human confirmation",
)
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def discover(goal: str, threshold: float, project: str, json_output: bool):
    """Discover impacted repositories across a multi-repo Factory surface."""
    from superqode.factory.multirepo import discover_impacted_repositories

    try:
        result = discover_impacted_repositories(project, goal, confidence_threshold=threshold)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    click.echo(result["rationale"])
    for row in result["impacted"]:
        files = ", ".join(row["matched_files"][:4]) or "(role match)"
        click.echo(f"  - {row['id']} ({row['path']}): score={row['score']}  files={files}")
