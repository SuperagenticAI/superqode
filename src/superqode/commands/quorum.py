"""CLI surface for `sq quorum` and standalone `sq verify` (zero login, zero lock-in)."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import click

from superqode.gauge.runners import (
    STARTER_VERIFY_YAML,
    VerifyConfig,
    load_verify_config,
    run_verification_suite,
    seal_tests,
    verify_test_seal,
)
import webbrowser

from superqode.quorum.workflow import workflow_preflight, apply_workflow
from superqode.quorum.privacy import policy, public_summary, require_execution
from superqode.quorum.report import render_rich_summary, write_visual_reports
from superqode.quorum import (
    QuorumSpec,
    approve_proposal,
    author_blind_tests,
    detect_native_clis,
    load_quorum_spec,
    list_workflow_runs,
    load_workflow_config,
    load_workflow_run,
    render_starter_quorum_yaml,
    render_starter_workflow_yaml,
    run_doctor,
    run_quorum_review,
    run_quorum_verify,
    run_workflow,
    scaffold_qa_stack,
    workflow_config_from_dict,
)


@click.group()
def quorum() -> None:
    """Start with sq quorum start. Preview a goal, pick a team and review the result."""
    if click.get_current_context().invoked_subcommand in {
        "author",
        "qualify-local",
        "verify",
        "review",
    }:
        try:
            require_execution(Path.cwd())
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc


@quorum.command("privacy")
@click.option(
    "--network",
    type=click.Choice(["deny", "selected"]),
    help="Set this project's Quorum execution policy on this computer.",
)
@click.option("--json", "as_json", is_flag=True)
def privacy_cmd(network, as_json):
    """View retention and network policy. Deny blocks execution, including retries."""
    data = policy(Path.cwd(), change=network)
    click.echo(
        json.dumps(data)
        if as_json
        else f"{data['network']} · {data['notice']}\n{data['retention']}"
    )


def _target_options(command):
    for option in (
        click.option("--target", type=click.Choice(["local", "superagentos"])),
        click.option(
            "--saos-machine", help="Machine ID. Guest execution never forwards host logins."
        ),
        click.option("--saos-space", help="Dedicated Agent Space under /work."),
        click.option("--saos-network", type=click.Choice(["offline", "nat"])),
        click.option(
            "--saos-verifier-isolation", type=click.Choice(["overlay_fork", "ephemeral_vm"])
        ),
        click.option("--saos-auto-start/--no-saos-auto-start", default=None),
    ):
        command = option(command)
    return command


def _target_config(cfg, overrides):
    data = cfg.to_dict()
    for key, value in overrides.items():
        if value is None:
            continue
        if key == "target":
            data["execution_target"] = value
        else:
            field = "network_mode" if key == "saos_network" else key.removeprefix("saos_")
            data["superagentos"][field] = value
    return workflow_config_from_dict(data)


@quorum.command("start")
@click.argument("goal", required=False)
@click.option("--team", help="Lead,reviewer. Omit to choose installed agents.")
@click.option("--preview", is_flag=True, help="Stop after the free local preview.")
@_target_options
def start_cmd(goal, team, preview, **options):
    """Choose a team for a goal. Nothing runs before confirmation."""
    from superqode.quorum.adapters import WRITABLE_CLI_COMMANDS
    from superqode.quorum.local_reviewer import qualified

    if not goal:
        goal = click.prompt("What should the team change?")
    if not team and options.get("target") == "superagentos":
        team = "codex,grok,antigravity"
    if not team:
        installed = [agent.member_id for agent in detect_native_clis()]
        from superqode.quorum.local_writer import qualified as local_writer

        writers = [agent for agent in installed if agent in WRITABLE_CLI_COMMANDS]
        if local_writer():
            writers.append(local_writer()["id"])
        local = qualified()
        if local:
            installed.append(local["id"])
        if not writers or not any(any(x != w for x in installed) for w in writers):
            raise click.ClickException(
                "Connect a writer and a different reviewer. See sq quorum detect."
            )
        lead = click.prompt("Builder", type=click.Choice(writers), default=writers[0])
        peers = [agent for agent in installed if agent != lead]
        other = click.prompt("Reviewer", type=click.Choice(peers), default=peers[0])
        team = f"{lead},{other}"
    args = dict(
        goal=goal,
        team=team,
        allow=None,
        planner=None,
        template="standard",
        as_json=False,
        **options,
    )
    _task(**args)
    if not preview and click.confirm("Start with these agents?", default=False):
        _task(**args, execute=True)


@quorum.command("detect")
@click.option("--json", "as_json", is_flag=True, help="Return agent IDs and supported roles.")
def quorum_detect(as_json=False) -> None:
    """List installed official coding-agent CLIs ready for Quorum on this machine."""
    found = detect_native_clis()
    if as_json:
        from superqode.quorum.adapters import WRITABLE_CLI_COMMANDS, verify_subscription_route
        from superqode.quorum.local_reviewer import qualified

        from superqode.quorum.local_writer import qualified as writer
        from superqode.quorum.readiness import status

        agents = []
        if writer():
            agents.append(
                dict(**writer(), available=True, builder=True, writer_only=True, planner=False)
            )
        for cli in found:
            route = verify_subscription_route(cli.member_id)
            agents.append(
                dict(
                    id=cli.member_id,
                    family=cli.family,
                    account=status(cli.member_id),
                    available=route.available,
                    builder=cli.member_id in WRITABLE_CLI_COMMANDS,
                    planner=route.read_only_enforced,
                    reason=route.reason,
                )
            )
        local = qualified()
        if local:
            agents.append(
                dict(
                    id=local["id"],
                    name=local["model"],
                    available=True,
                    builder=False,
                    planner=False,
                    review_only=True,
                )
            )
        click.echo(json.dumps({"agents": agents}))
        return
    from superqode.quorum.local_reviewer import qualified as reviewer
    from superqode.quorum.local_writer import qualified as writer

    local_seats = [("Builder", writer()), ("Reviewer", reviewer())]
    for role, seat in local_seats:
        if seat:
            click.echo(f"{role} · {seat['model']} · {seat['id']}")
    if not found and any(seat for role, seat in local_seats):
        return
    if not found:
        click.echo(
            "No supported native CLIs found on PATH (expected: claude, codex, gemini, opencode)."
        )
        raise SystemExit(1)
    click.echo("Detected native coding-agent CLIs (zero auth proxying):")
    for cli in found:
        click.echo(f"  - {cli.member_id:10s} ({cli.family:10s}) -> {cli.path}")
    if len({c.family for c in found}) < 2:
        click.echo(
            "\nTip: Install at least 2 distinct model families (e.g. claude + codex) for cross-model diversity."
        )


@quorum.command("init")
@click.option(
    "--force", is_flag=True, help="Overwrite existing .superqode/quorum.yaml and verify.yaml."
)
def quorum_init(force: bool) -> None:
    """Scaffold .superqode/quorum.yaml and .superqode/verify.yaml from detected native CLIs."""
    root = Path.cwd()
    sq_dir = root / ".superqode"
    sq_dir.mkdir(parents=True, exist_ok=True)

    found = [c.member_id for c in detect_native_clis()]
    members = found if found else ["claude", "codex"]

    q_path = sq_dir / "quorum.yaml"
    if not q_path.exists() or force:
        q_path.write_text(render_starter_quorum_yaml(members), encoding="utf-8")
        click.echo(f"Wrote {q_path} (members: {', '.join(members)})")
    else:
        click.echo(f"Kept existing {q_path} (use --force to overwrite)")

    v_path = sq_dir / "verify.yaml"
    if not v_path.exists() or force:
        v_path.write_text(STARTER_VERIFY_YAML, encoding="utf-8")
        click.echo(f"Wrote {v_path}")
    else:
        click.echo(f"Kept existing {v_path} (use --force to overwrite)")


@quorum.command("review")
@click.option(
    "--agents", default="", help="Comma-separated native CLIs (e.g. antigravity,opencode,codex)."
)
@click.option(
    "--policy",
    type=click.Choice(["severity-gated", "unanimous", "majority"]),
    default=None,
    help="Consensus rule.",
)
@click.option(
    "--base", "base_ref", default="HEAD", show_default=True, help="Git ref to diff against."
)
@click.option("--config", "config_path", type=click.Path(path_type=Path), default=None)
@click.option(
    "--open", "open_report", is_flag=True, help="Open the visual HTML report in your browser."
)
def quorum_review_cmd(
    agents: str,
    policy: str | None,
    base_ref: str,
    config_path: Path | None,
    open_report: bool,
) -> None:
    """Run a fast cross-model blind review over the current git diff."""
    root = Path.cwd()
    spec_file = config_path or (root / ".superqode" / "quorum.yaml")
    spec = load_quorum_spec(spec_file) if spec_file.exists() else QuorumSpec()
    if agents.strip():
        spec.members = [m.strip().lower() for m in agents.split(",") if m.strip()]
    if policy:
        spec.policy = policy

    result = run_quorum_review(root, spec, base_ref=base_ref)
    if not result.model_diverse:
        click.echo("Warning: Selected members belong to a single model family.", err=True)

    html_path, md_path = write_visual_reports(root, result.run_dir, quorum_result=result)
    render_rich_summary(quorum_result=result, html_path=html_path, md_path=md_path)
    if open_report:
        webbrowser.open(html_path.as_uri())
    if result.decision and not result.decision.consensus_reached:
        raise SystemExit(1)


@quorum.command("verify")
@click.option(
    "--agents", default="", help="Comma-separated native CLIs (e.g. antigravity,opencode,codex)."
)
@click.option("--verify-config", type=click.Path(path_type=Path), default=None)
@click.option("--skip-review", is_flag=True, help="Run deterministic SuperGauge verification only.")
@click.option("--base", "base_ref", default="HEAD", show_default=True)
@click.option(
    "--open", "open_report", is_flag=True, help="Open the visual HTML report in your browser."
)
def quorum_verify_cmd(
    agents: str,
    verify_config: Path | None,
    skip_review: bool,
    base_ref: str,
    open_report: bool,
) -> None:
    """Run cross-model blind review + deterministic SuperGauge real-app verification."""
    root = Path.cwd()
    q_file = root / ".superqode" / "quorum.yaml"
    spec = load_quorum_spec(q_file) if q_file.exists() else QuorumSpec()
    if agents.strip():
        spec.members = [m.strip().lower() for m in agents.split(",") if m.strip()]

    v_file = verify_config or (root / spec.verify_config)
    if not v_file.exists():
        raise click.ClickException(
            f"Verification config not found at {v_file}. Run `sq quorum init` first."
        )
    v_cfg = load_verify_config(v_file)

    result = run_quorum_verify(
        root,
        spec,
        v_cfg,
        base_ref=base_ref,
        skip_review=skip_review,
    )
    v = result.verification
    render_rich_summary(
        verification=v,
        quorum_result=None if skip_review else result,
        html_path=v.html_report_path if v else None,
        md_path=v.pr_summary_path if v else None,
    )
    if open_report and v and v.html_report_path:
        webbrowser.open(v.html_report_path.as_uri())
    if v:
        verdict = str((v.record.get("decision") or {}).get("verdict") or "unknown").upper()
        if verdict != "SHIP":
            raise SystemExit(1)


@quorum.command("status")
@click.argument("run_id", required=False)
def quorum_status_cmd(run_id: str | None) -> None:
    """Inspect the latest or a specific Quorum run (external state root + legacy fallback)."""
    from superqode.quorum.engine import _repo_storage_key, default_quorum_state_root

    root = Path.cwd().resolve()
    if run_id and run_id.startswith(("wfr-", "sqrun-")):
        return workflow_status_cmd.callback(run_id)
    if run_id and (
        not run_id.startswith("qrm-") or any(not (c.isalnum() or c in "-_") for c in run_id)
    ):
        raise click.ClickException("Invalid run ID")
    external_root = default_quorum_state_root() / _repo_storage_key(root)
    legacy_root = root / ".superqode" / "quorum"
    search_roots = [p for p in (external_root, legacy_root) if p.exists()]
    if not search_roots:
        click.echo("No Quorum runs recorded in this repository yet.")
        return

    target: Path | None = None
    if run_id:
        for base in search_roots:
            for fname in ("receipt.json", "state.json"):
                cand = base / run_id / fname
                if cand.exists():
                    target = cand
                    break
            if target is not None:
                break
    else:
        candidates: list[Path] = []
        for base in search_roots:
            candidates.extend(base.glob("qrm-*/receipt.json"))
            candidates.extend(base.glob("qrm-*/state.json"))
        if not candidates:
            click.echo("No Quorum runs recorded in this repository yet.")
            return
        candidates.sort(key=lambda p: (p.parent.name, p.name == "receipt.json"))
        target = candidates[-1]

    if target is None or not target.exists():
        raise click.ClickException(f"Run state not found: {run_id}")

    data = json.loads(target.read_text(encoding="utf-8"))
    click.echo(json.dumps(data, indent=2))


@quorum.group("workflow")
def workflow_group() -> None:
    """Automated multi-stage agent workflow (plan -> build -> verify -> release)."""


@workflow_group.command("init")
@click.option("--builder", default="codex", show_default=True, help="Single authorized writer CLI.")
@click.option(
    "--reviewers", default="antigravity", show_default=True, help="Comma-separated reviewer CLIs."
)
@click.option(
    "--include-release",
    is_flag=True,
    help="Include a release consensus stage (requires at least two reviewers).",
)
@click.option("--force", is_flag=True, help="Overwrite an existing workflow config.")
def workflow_init_cmd(builder: str, reviewers: str, include_release: bool, force: bool) -> None:
    """Write a starter .superqode/workflow.yaml."""
    root = Path.cwd()
    sq_dir = root / ".superqode"
    sq_dir.mkdir(parents=True, exist_ok=True)
    path = sq_dir / "workflow.yaml"
    if path.exists() and not force:
        click.echo(f"Kept existing {path} (use --force to overwrite)")
        return
    reviewer_list = [part.strip() for part in reviewers.split(",") if part.strip()]
    try:
        content = render_starter_workflow_yaml(
            builder=builder,
            reviewers=reviewer_list,
            include_release=include_release,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    path.write_text(content, encoding="utf-8")
    click.echo(f"Wrote {path}")


@quorum.command("qualify-local")
@click.argument("model")
def qualify_local(model):
    """Check an installed Ollama model against a sample defect for read-only review."""
    from superqode.quorum.local_reviewer import qualify

    try:
        record = qualify(model)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        f"Ollama · {model} · {record['elapsed_ms']} ms · reviewer ID {record['id']} · valid for 24 hours"
    )


@workflow_group.command("preview")
@click.option(
    "--config", type=click.Path(path_type=Path, exists=True), default=".superqode/workflow.yaml"
)
@click.option("--json", "as_json", is_flag=True)
@_target_options
def workflow_preview_cmd(config, as_json, **options):
    """Check routes, budget and verification without invoking a model."""
    try:
        cfg = _target_config(load_workflow_config(config), options)
        info = workflow_preflight(Path.cwd(), cfg, preview_only=True)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    info["stages"] = [s.to_dict() for s in cfg.stages]
    info["max_calls"] = cfg.max_provider_calls
    info["wall_seconds"] = cfg.max_wall_seconds
    if as_json:
        click.echo(json.dumps(info))
    else:
        click.echo(f"{Path.cwd().name} · {info['base_ref']} {info['base_commit'][:10]}")
        click.echo(" → ".join(s.id for s in cfg.stages))
        if info.get("plan_voters"):
            click.echo("Both agents grade each other’s draft and must approve the shared plan.")
        click.echo(
            f"Minimum {info['minimum_calls']}/{cfg.max_provider_calls} calls · {cfg.max_wall_seconds}s active budget"
        )
        click.echo(
            "Sequential calls"
            if info.get("serial_reviewers", True)
            else "Concurrent reviews allowed"
        )
        for route in info["routes"]:
            click.echo(
                f"{route['id']} · {route['destination']} · {route['billing']} · "
                + (
                    route["reason"]
                    if not route["available"] or route["id"].startswith("local-")
                    else "installed"
                )
            )
        click.echo(
            "SuperGauge configured"
            if info["checks_configured"]
            else "Review only · no automated checks configured"
        )
        for blocker in info.get("blockers", []):
            click.echo(blocker)
        if info["requires_apply"] and not info["base_commit"]:
            click.echo("Build needs a committed Git base.")
        if info["source_dirty"]:
            click.echo("Pending edits are excluded from the build worktree.")
        if info["requires_apply"]:
            click.echo("Review the result and apply explicitly. No commit, push or release.")
    if (
        info.get("blockers")
        or not info["budget_sufficient"]
        or (info["requires_apply"] and not info["base_commit"])
        or any(not route["available"] for route in info["routes"])
    ):
        raise click.exceptions.Exit(2)


@workflow_group.command("export")
@click.argument("run_id")
@click.option(
    "--factory", is_flag=True, help="Generate a Factory preset. Review differences before saving."
)
def workflow_export_cmd(run_id, factory):
    """Print a reusable workflow configuration without task text or approval records."""
    root = Path.cwd()
    run = load_workflow_run(root, run_id)
    if not run:
        raise click.ClickException("Workflow not found in this checkout.")
    if not factory:
        click.echo(json.dumps(run["config"], indent=2))
        return
    from superqode.quorum.factory_preset import workflow_factory_preview

    try:
        preview = workflow_factory_preview(root, run)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    for note in preview["omissions"]:
        click.echo(note, err=True)
    click.echo(preview["diff"], err=True)
    click.echo(preview["yaml"], nl=False)


@workflow_group.command("apply")
@click.argument("run_id")
@click.option("--candidate", required=True, help="Exact candidate_digest shown by workflow status.")
def workflow_apply_cmd(run_id, candidate):
    """Apply a reviewed candidate to this checkout without committing."""
    try:
        result = apply_workflow(Path.cwd(), run_id, candidate)
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Applied " + ", ".join(result["applied_paths"]))


def _progress(event):
    if event.get("action") and event["action"] != event["step"]:
        return
    stage = event.get("stage", "")
    activity = event.get("activity") or event.get("step", "")
    if activity.startswith("grade_"):
        activity = "grading the other draft"
    elif activity.startswith("vote_"):
        activity = "voting on the shared plan"
    parts = [stage]
    if event.get("repair"):
        parts.append(f"repair {event['repair']}")
    if event.get("round"):
        parts.append(f"round {event['round']}/{event['total_rounds']}")
    if event.get("ballots"):
        vote = event["ballots"][-1]
        parts.append(f"{vote['member']} {vote['verdict']}")
    else:
        parts.extend([event.get("member", ""), event.get("verdict") or activity])
    parts.append(f"{event['provider_calls']}/{event['max_provider_calls']} calls")
    click.echo(" · ".join(filter(None, parts)), err=True)


@workflow_group.command("run")
@click.option(
    "--config",
    "config_path",
    type=click.Path(path_type=Path),
    default=Path(".superqode/workflow.yaml"),
    show_default=True,
    help="Path to the workflow YAML config.",
)
@click.option("--task", required=True, help="Task for the automated workflow.")
@click.option("--json", "as_json", is_flag=True, help="Emit the complete workflow receipt.")
@click.option(
    "--strict",
    is_flag=True,
    help="Require verified agreement and release readiness when requested.",
)
@_target_options
def workflow_run_cmd(config_path: Path, task: str, as_json: bool, strict: bool, **options) -> None:
    """Run a full automated workflow and print its receipt state."""
    root = Path.cwd()
    cfg_file = config_path if config_path.is_absolute() else (root / config_path)
    if not cfg_file.exists():
        raise click.ClickException(
            f"Workflow config not found at {cfg_file}. Run `sq quorum workflow init` first."
        )
    try:
        cfg = _target_config(load_workflow_config(cfg_file), options)
        info = workflow_preflight(root, cfg)
        if not info["budget_sufficient"]:
            raise ValueError(
                f"Need at least {info['minimum_calls']} provider calls. Review your panel or budget."
            )
        if strict and not info["checks_configured"]:
            raise ValueError("Strict mode requires a QA stage and a verification configuration")
        state = run_workflow(root, cfg, task, progress=None if as_json else _progress)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    _echo_workflow_state(state, as_json, strict)


def _grade_text(ballot):
    from superqode.quorum.rubric import get_phase_rubric

    rubric = get_phase_rubric("plan")
    labels = ballot.get("criteria", {})
    met = sum(labels.get(c.id) == "MET" for c in rubric)
    reason = " ".join((ballot.get("error") or ballot.get("summary") or "").split())
    return f"{ballot['verdict']} · {met}/{len(rubric)} met · {reason[:180]}"


def _echo_workflow_state(state: dict, as_json=False, strict=False) -> None:
    success = state["status"] in {"completed", "completed_with_dissent"}
    if strict:
        success = (
            success
            and state.get("reviewed")
            and state.get("verified")
            and (
                not any(s["phase"] == "release" for s in state["stages"])
                or state.get("release_ready")
            )
        )
    if as_json:
        click.echo(json.dumps(state))
        if not success:
            raise click.exceptions.Exit(1)
        return
    planner_calls = int((state.get("team") or {}).get("planner_calls") or 0)
    click.echo(
        f"Workflow {state['run_id']}: {state['status']} "
        f"({state.get('provider_calls', 0) + planner_calls}/{state.get('max_provider_calls', 0) + planner_calls} provider calls)"
    )
    if state.get("locator"):
        click.echo(f"    Reopen with sq quorum trace {state['locator']}")
    if planner_calls:
        click.echo(f"    Team formation used {planner_calls} of these calls.")
    for stage in state.get("stages") or []:
        click.echo(
            f"  - {stage.get('id')}: {stage.get('status')} "
            f"({stage.get('resolution') or 'unresolved'}) {stage.get('reason') or ''}"
        )
        for proposal in stage.get("proposals") or []:
            if grade := proposal.get("peer_grade"):
                click.echo(
                    f"    {grade['member_id']} on {proposal['member']}’s draft · {_grade_text(grade)}"
                )
        rounds = stage.get("rounds") or []
        for record in rounds:
            if record.get("plan_voters"):
                click.echo(f"    Shared plan · round {record['round']} · {record['verdict']}")
                for vote in record["ballots"]:
                    click.echo(f"      {vote['member_id']} · {_grade_text(vote)}")
        if rounds:
            last = rounds[-1]
            score = last.get("scoring") or (last.get("quorum") or {}).get("scoring")
            if score:
                click.echo(
                    f"    {score['met_votes']}/{score['expected_votes']} ratings met · "
                    f"{score['whole_review_approvals']}/{score['expected_reviewers']} approved · "
                    f"{score['blocker_votes']} blockers"
                )
    for issue in state.get("finding_ledger", []):
        click.echo(
            f"  {issue['finding_id']} · {issue['stage']} · {issue['member_id']} · "
            f"{issue['status']} · {issue['location']} · {issue['rationale']}"
        )
    click.echo(state.get("reason", ""))
    click.echo(
        " · ".join(
            f"{k.replace('_', ' ')} {'yes' if state.get(k) else 'no'}"
            for k in ("reviewed", "verified", "release_ready", "applied")
        )
    )
    if state.get("can_apply"):
        click.echo(f"Inspect with sq quorum workflow status {state['run_id']}")
        click.echo(
            f"To apply: sq quorum workflow apply {state['run_id']} --candidate {state['candidate_digest']}"
        )
    if not success:
        raise SystemExit(1)


@workflow_group.command("resume")
@click.argument("run_id")
@click.option("--json", "as_json", is_flag=True)
@click.option("--strict", is_flag=True)
def workflow_resume_cmd(run_id: str, as_json: bool, strict: bool) -> None:
    """Resume a paused, failed, or interrupted workflow from its first non-completed stage.

    Uses the exact config and task persisted with the run; completed stages are
    never re-executed. The run must be paused, failed, or interrupted (a stale
    ``running`` state left behind by a crashed engine).
    """
    root = Path.cwd()
    data = load_workflow_run(root, run_id)
    if data is None:
        raise click.ClickException(f"Workflow run not found: {run_id}")
    try:
        cfg = workflow_config_from_dict(data.get("config") or {})
        state = run_workflow(
            root,
            cfg,
            str(data.get("task") or ""),
            run_id=run_id,
            resume=True,
            progress=None if as_json else _progress,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    _echo_workflow_state(state, as_json, strict)


@workflow_group.command("list")
@click.option("--limit", default=20, show_default=True, type=int)
def workflow_list_cmd(limit: int) -> None:
    """List workflow runs for this repository."""
    items = list_workflow_runs(Path.cwd(), limit=limit)
    if not items:
        click.echo("No Quorum workflow runs recorded in this repository yet.")
        return
    for item in items:
        click.echo(
            f"{item['run_id']}  {item['status']:24s} {item['usage']['used']}/"
            f"{item['usage']['limit']} calls  {item['task'][:80]}"
        )


@workflow_group.command("status")
@click.argument("run_id")
def workflow_status_cmd(run_id: str) -> None:
    """Print full state for a workflow run."""
    try:
        data = load_workflow_run(Path.cwd(), run_id)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if data is None:
        raise click.ClickException(f"Workflow run not found: {run_id}")
    click.echo(json.dumps(data, indent=2))


@quorum.command("doctor")
def quorum_doctor_cmd() -> None:
    """Check native CLIs, Selenium, Python contracts, Mobile toolchains, and test seal."""
    checks = run_doctor(Path.cwd())
    click.echo("SuperQode Quorum + SuperGauge Environment Doctor:")
    for chk in checks:
        tag = "OK  " if chk.ok else "WARN"
        click.echo(f"  [{tag}] {chk.name}: {chk.detail}")
        if not chk.ok and chk.install_hint:
            click.echo(f"         -> {chk.install_hint}")


@quorum.command("setup")
@click.option(
    "--stack",
    default="web,api,pact,a11y",
    show_default=True,
    help="Comma-separated layers to scaffold (web, api, pact, a11y).",
)
@click.option(
    "--mcp/--no-mcp",
    default=True,
    show_default=True,
    help="Wire Python QA MCP + Claude slash command.",
)
@click.option(
    "--ci/--no-ci", default=True, show_default=True, help="Generate GitHub Actions SuperGauge gate."
)
@click.option("--force", is_flag=True, help="Overwrite existing scaffolded files.")
def quorum_setup_cmd(stack: str, mcp: bool, ci: bool, force: bool) -> None:
    """Drop repo-owned Python browser tests, contracts, MCP, and CI templates into the project."""
    root = Path.cwd()
    stacks = [s.strip() for s in stack.split(",") if s.strip()]
    written = scaffold_qa_stack(root, stacks=stacks, include_mcp=mcp, include_ci=ci, force=force)
    if not written:
        click.echo("All requested templates already exist (use --force to overwrite).")
        return
    click.echo("Scaffolded repo-owned QA templates:")
    for rel in written:
        click.echo(f"  + {rel}")
    click.echo(
        "\nNext: review the generated tests/contracts and run `sq quorum seal` to authorize them."
    )


@quorum.command("seal")
@click.option(
    "--check",
    "check_only",
    is_flag=True,
    help="Verify sealed tests & contracts without modifying seal.",
)
@click.option(
    "--approve",
    "proposal_id",
    default="",
    help="Human-approve & promote an agent test proposal ID.",
)
@click.option(
    "--actor", default="", help="Human approver identity (defaults to git user.name/email)."
)
def quorum_seal_cmd(check_only: bool, proposal_id: str, actor: str) -> None:
    """Human authorization guardrail: seal tests & Pact contracts so AI agents cannot tamper with them."""
    root = Path.cwd()
    if check_only:
        res = verify_test_seal(root)
        click.echo(res.summary)
        if not res.passed:
            raise SystemExit(1)
        return

    if proposal_id.strip():
        outcome = approve_proposal(root, proposal_id.strip(), actor=actor)
        click.echo(
            f"Approved proposal {outcome['proposal_id']} by {outcome['authorized_by']}: "
            f"promoted {len(outcome['promoted_files'])} file(s), sealed {outcome['sealed_file_count']} total."
        )
        for rel in outcome["promoted_files"]:
            click.echo(f"  + {rel}")
        return

    v_file = root / ".superqode" / "verify.yaml"
    patterns = (
        load_verify_config(v_file).preserved_paths
        if v_file.exists()
        else VerifyConfig().preserved_paths
    )
    payload = seal_tests(root, patterns, actor=actor)
    click.echo(
        f"Sealed {len(payload['files'])} test/contract file(s) under human authorization "
        f"({payload['authorized_by']}) -> .superqode/test-seal.json"
    )


@quorum.command("author")
@click.option(
    "--agent",
    "author_member",
    default="codex",
    show_default=True,
    help="Independent native CLI to author tests.",
)
@click.option(
    "--focus", default="selenium,api,contract", show_default=True, help="Target test layers."
)
@click.option(
    "--base", "base_ref", default="HEAD", show_default=True, help="Git ref to diff against."
)
def quorum_author_cmd(author_member: str, focus: str, base_ref: str) -> None:
    """Blindly author proposed tests into a staging area (never modifies sealed tests without human approval)."""
    root = Path.cwd()
    proposal = author_blind_tests(root, author_member=author_member, focus=focus, base_ref=base_ref)
    click.echo(f"Created proposal: {proposal.proposal_id} (by {proposal.author_member})")
    click.echo(f"Summary: {proposal.summary}")
    for pf in proposal.files:
        click.echo(f"  [STAGED] {pf.target_path} — {pf.rationale}")
    click.echo(f"\nInspect files under: {proposal.proposal_dir / 'files'}")
    click.echo(
        f"To authorize & seal into the repo: sq quorum seal --approve {proposal.proposal_id}"
    )


@click.command("verify")
@click.option(
    "--config",
    "config_path",
    type=click.Path(path_type=Path),
    default=Path(".superqode/verify.yaml"),
    show_default=True,
    help="Path to SuperGauge verification YAML config.",
)
@click.option("--out", "out_dir", type=click.Path(path_type=Path), default=None)
@click.option(
    "--open", "open_report", is_flag=True, help="Open the visual HTML report in your browser."
)
def verify_cmd(config_path: Path, out_dir: Path | None, open_report: bool) -> None:
    """Standalone SuperGauge real-app verification loop (API, Pact/Contract, Browser, Mobile, A11y)."""
    root = Path.cwd()
    cfg_file = config_path if config_path.is_absolute() else (root / config_path)
    if not cfg_file.exists():
        raise click.ClickException(
            f"Verification config not found at {cfg_file}. Run `sq quorum init` to create one."
        )
    try:
        require_execution(root)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    cfg = load_verify_config(cfg_file)
    run = run_verification_suite(root, cfg, artifact_dir=out_dir)
    render_rich_summary(
        verification=run,
        html_path=run.html_report_path,
        md_path=run.pr_summary_path,
    )
    if open_report and run.html_report_path:
        webbrowser.open(run.html_report_path.as_uri())
    if not run.passed:
        raise SystemExit(1)


def _task_options(command):
    from superqode.quorum.formation import TEMPLATES

    for option in (
        click.option("--goal", required=True, help="What should the team accomplish?"),
        click.option(
            "--team",
            default="manual",
            help="Saved manual workflow (default), lead,reviewer,... or auto.",
        ),
        click.option(
            "--max-calls",
            type=click.IntRange(1, 100),
            help="Total agent call cap including team formation.",
        ),
        click.option("--allow", help="Comma-separated approved agents for automatic selection."),
        click.option(
            "--planner",
            help="Recursive selection via an allowed read-only CLI ID or recursive for the first eligible CLI (up to 3 calls).",
        ),
        click.option(
            "--template", type=click.Choice(list(TEMPLATES)), help="Steps for a new team."
        ),
        click.option("--json", "as_json", is_flag=True),
    ):
        command = option(command)
    return _target_options(command)


def _task(
    goal,
    team,
    allow,
    planner,
    template,
    as_json,
    *,
    max_calls=None,
    execute=False,
    strict=False,
    request_id="",
    **options,
):
    from superqode.quorum.formation import TEMPLATES, form_team, members
    from superqode.quorum.workflow import default_workflow_config

    root = Path.cwd()
    lease = None
    run_id = ""
    signature = ""
    planner_attempts = 0
    try:
        if request_id:
            from superqode.quorum.engine import default_quorum_state_root, _repo_storage_key
            from superqode.desktop_service.ownership import Lease

            run_id = "wfr-" + hashlib.sha256(request_id.encode()).hexdigest()[:32]
            args = [goal, team, allow, planner, template, strict]
            if any(v is not None for v in options.values()):
                args.append({k: v for k, v in options.items() if v is not None})
            if max_calls is not None:
                args.append(max_calls)
            if team == "manual":
                source = root / ".superqode/workflow.yaml"
                if source.is_file():
                    args.append(hashlib.sha256(source.read_bytes()).hexdigest())
            signature = hashlib.sha256(json.dumps(args).encode()).hexdigest()
            existing = load_workflow_run(root, run_id)
            if not existing:
                lease = Lease(
                    default_quorum_state_root() / _repo_storage_key(root) / "requests" / run_id
                )
                existing = load_workflow_run(root, run_id)
            if existing:
                if existing.get("team", {}).get("request_digest") != signature:
                    raise ValueError("This request ID was used with different inputs.")
                if existing["status"] != "running":
                    return _echo_workflow_state(existing, as_json, strict)
                if as_json:
                    click.echo(json.dumps(existing))
                else:
                    click.echo(f"{run_id} · {existing['status']}")
                return
        if execute or planner:
            require_execution(root)
        if not goal.strip():
            raise ValueError("Enter a goal.")
        if team != "auto" and (allow or planner):
            raise ValueError("Only --team auto accepts --allow or --planner.")
        if team == "manual":
            if template:
                raise ValueError(
                    "The saved workflow already defines its steps. Specify --team lead,reviewer to use a template."
                )
            path = root / ".superqode/workflow.yaml"
            if not path.is_file():
                raise ValueError(
                    "Choose --team lead,reviewer or save a team with sq quorum workflow init."
                )
            cfg = load_workflow_config(path)
            if max_calls is not None:
                cfg.max_provider_calls = min(cfg.max_provider_calls, max_calls)
            selection = dict(selection="manual", planner_calls=0)
        else:
            phases = TEMPLATES[template or "standard"]
            if team == "auto" and options.get("target") == "superagentos":
                if planner or not allow:
                    raise ValueError(
                        "Use --team lead,reviewer or --allow with guest seats. Recursive host planning is disabled."
                    )
                from superqode.quorum.superagentos import CLIENTS

                eligible = [name for name in members(allow) if name in CLIENTS]
                team = ",".join(eligible[:3])
            if team == "auto":
                if not allow:
                    raise ValueError(
                        "Specify --allow with the agents Quorum may use. See sq quorum detect."
                    )
                if planner and max_calls is not None and max_calls <= 3:
                    raise ValueError("Allow up to three planner calls and room for the workflow.")

                def reserve_planning(number):
                    nonlocal planner_attempts
                    planner_attempts = number
                    # A lost response cannot silently bill another planner call on retry.
                    if lease:
                        lease.record(request=signature, planner_calls=number)

                if planner and lease and lease.path.stat().st_size:
                    raise ValueError(
                        "This request already started team planning. Inspect usage before choosing a new request ID."
                    )
                selection = form_team(
                    root,
                    goal,
                    phases,
                    allow,
                    planner=planner or "",
                    before_call=reserve_planning,
                    max_calls=max_calls or 24,
                    checks_only=template in {"build-test", "plan-build-test"},
                )
            else:
                ids = members(team)
                if len(ids) < 2:
                    raise ValueError("Choose a lead and at least one independent reviewer.")
                selection = dict(
                    builder=ids[0], reviewers=ids[1:], selection="manual", planner_calls=0
                )
            cfg = default_workflow_config(
                builder=selection["builder"],
                reviewers=selection["reviewers"],
                phases=phases,
                checks_only=template in {"build-test", "plan-build-test"},
                challenge="plan" in phases,
                max_provider_calls=(max_calls or 24) - selection["planner_calls"],
            )
        cfg = _target_config(cfg, options)
        info = workflow_preflight(root, cfg, preview_only=not execute)
        info["total_call_limit"] = cfg.max_provider_calls + selection["planner_calls"]
        info["minimum_total_calls"] = info["minimum_calls"] + selection["planner_calls"]
        blocks = list(info["blockers"]) + [
            r["reason"] for r in info["routes"] if not r["available"]
        ]
        if not info["budget_sufficient"]:
            blocks.append("Insufficient calls for this team and these steps.")
        if info["requires_apply"] and not info["base_commit"]:
            blocks.append("Build needs a committed Git base.")
        if strict and not info["checks_configured"]:
            blocks.append("Strict mode requires configured verification.")
        if not as_json:
            click.echo(" → ".join(s.id for s in cfg.stages))
            for seat in info["routes"]:
                click.echo(
                    f"  {seat['id']} · {seat['family']} · {seat['host']} · {seat['permission']}"
                )
            click.echo(info["privacy"]["notice"])
            click.echo(
                f"{info['minimum_total_calls']}–{info['total_call_limit']} agent calls including formation · vendor prices unknown"
            )
            for stage in cfg.stages:
                if stage.phase == "plan" and info.get("plan_voters"):
                    click.echo(
                        f"{stage.id} · {' ↔ '.join(info['plan_voters'])} · both must approve"
                    )
                    continue
                click.echo(
                    f"{stage.id} · {', '.join(stage.producers)} → {', '.join(stage.reviewers)}"
                )
            if info["requires_apply"]:
                click.echo("Changes stay separate until you apply them.")
            if info["source_dirty"] and info["requires_apply"]:
                click.echo("Pending edits are excluded from the build.")
            if not info["checks_configured"] and info["requires_apply"]:
                click.echo("No automated tests configured for this workflow.")
            if selection.get("reason"):
                click.echo(selection["reason"])
            click.echo(
                f"{info['minimum_calls']} minimum workflow calls · {selection['planner_calls']} planning calls used"
            )
            for reason in blocks:
                click.echo(reason)
        if execute and not blocks:
            if signature:
                selection["request_digest"] = signature
            state = run_workflow(
                root,
                cfg,
                goal,
                run_id=run_id,
                team=selection,
                progress=None if as_json else _progress,
            )
            _echo_workflow_state({**state, "team": selection}, as_json, strict)
            return
        if as_json:
            click.echo(
                json.dumps(
                    {
                        **info,
                        "team": selection,
                        "config": cfg.to_dict(),
                        "blockers": blocks,
                        "status": "blocked" if blocks else "ready",
                    }
                )
            )
        if blocks:
            raise click.exceptions.Exit(1)
    except click.exceptions.Exit:
        raise
    except (ValueError, RuntimeError, OSError) as exc:
        if as_json:
            blocked = {"status": "blocked", "reason": str(exc)}
            if planner:
                cap = max_calls or 24
                blocked["usage"] = dict(
                    planner=planner_attempts,
                    used=planner_attempts,
                    limit=cap,
                    remaining=max(0, cap - planner_attempts),
                    cost=None,
                )
            click.echo(json.dumps(blocked))
            raise click.exceptions.Exit(1) from exc
        raise click.ClickException(str(exc)) from exc
    finally:
        if lease is not None:
            lease.close()


@quorum.command("preview")
@_task_options
def task_preview(**options):
    """Preview steps and agents locally. Use 'form' for model-assisted selection."""
    if options["planner"]:
        raise click.UsageError("Preview is local. Use sq quorum form to call a planner.")
    _task(**options)


@quorum.command("form")
@_task_options
def task_form(**options):
    """Propose a team without starting work. Only --planner makes model calls."""
    _task(**options)


@quorum.command("run")
@_task_options
@click.option(
    "--request-id",
    default="",
    help="Idempotency key for a run. Repeat identical input to reopen it.",
)
@click.option(
    "--no-input",
    is_flag=True,
    expose_value=False,
    help="Run without prompts (already the default).",
)
@click.option("--strict", is_flag=True, help="Require verified agreement.")
def task_run(**options):
    """Run the saved team or an explicit roster. Applying is always separate."""
    _task(**options, execute=True)


quorum.add_command(workflow_resume_cmd, "resume")


@quorum.command("stop")
@click.argument("run_id")
def task_stop(run_id):
    """Request cancellation of a CLI or Mac workflow in this checkout."""
    from superqode.quorum.workflow import request_workflow_stop

    try:
        result = request_workflow_stop(Path.cwd(), run_id)
    except (ValueError, OSError) as error:
        raise click.ClickException(str(error)) from error
    click.echo("Stop requested." if result["cancelled"] else result["reason"])


def _saved_run(run_id):
    try:
        state = load_workflow_run(Path.cwd(), run_id)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    if not state:
        raise click.ClickException("Workflow not found in this project.")
    return state


@quorum.command("trace")
@click.argument("run_id")
@click.option("--json", "as_json", is_flag=True)
@click.option(
    "--public", "public_only", is_flag=True, help="Output a content-free JSON summary for sharing."
)
def task_trace(run_id, as_json, public_only):
    """Inspect saved SuperTrace activity for this project's Quorum run."""
    state = _saved_run(run_id)
    if public_only:
        click.echo(json.dumps(public_summary(state)))
        return
    if as_json:
        click.echo(json.dumps(state))
        return
    click.echo(policy(Path.cwd())["retention"])
    for row in state.get("events", []):
        click.echo(
            " · ".join(
                str(row.get(k))
                for k in ("time", "stage", "member", "action", "verdict", "detail")
                if row.get(k)
            )
        )
    _echo_workflow_state(state)


@quorum.command("watch")
@click.argument("run_id")
@click.option("--jsonl", is_flag=True, help="One JSON object per observed state change.")
@click.option("--timeout", default=300, type=click.IntRange(1, 86400), show_default=True)
def task_watch(run_id, jsonl, timeout):
    """Follow a saved workflow until it stops or the watch timeout expires."""
    deadline = time.monotonic() + timeout
    prior = None
    while True:
        state = _saved_run(run_id)
        stages = state.get("stages", [])
        live = {}
        if state["status"] == "running":
            try:
                live = json.loads(Path(state["state_path"]).with_name("progress.json").read_text())
            except (OSError, ValueError):
                pass
        event = dict(
            stage=live.get("stage", state.get("stage", "")),
            round=live.get("round", state.get("round", 0)),
            execution_target=state.get("execution_target", "local"),
            agents=live.get("agents", state.get("agents", {})),
            run_id=run_id,
            status=state["status"],
            provider_calls=state.get("provider_calls", 0),
            usage=state["usage"],
            locator=state["locator"],
            stages=[dict(id=s["id"], status=s["status"]) for s in stages],
            reason=state.get("reason", ""),
            verified=state.get("verified", False),
            can_apply=state.get("can_apply", False),
        )
        if event != prior:
            click.echo(
                json.dumps(event)
                if jsonl
                else f"{run_id} · {event['status']} · {event['stage']} · {event['usage']['used']}/{event['usage']['limit']} calls · {event['reason']}"
            )
            prior = event
        if state["status"] != "running":
            return
        if time.monotonic() >= deadline:
            raise click.exceptions.Exit(2)
        time.sleep(1)
