"""CLI surface for `sq quorum` and standalone `sq verify` (zero login, zero lock-in)."""

from __future__ import annotations

import json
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

from superqode.quorum.report import render_rich_summary, write_visual_reports
from superqode.quorum import (
    QuorumSpec,
    approve_proposal,
    author_blind_tests,
    detect_native_clis,
    load_quorum_spec,
    render_starter_quorum_yaml,
    run_doctor,
    run_quorum_review,
    run_quorum_verify,
    scaffold_qa_stack,
)


@click.group()
def quorum() -> None:
    """Zero-harness cross-model review & SuperGauge verification using installed native CLIs."""


@quorum.command("detect")
def quorum_detect() -> None:
    """List installed official coding-agent CLIs ready for Quorum on this machine."""
    found = detect_native_clis()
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


@quorum.command("doctor")
def quorum_doctor_cmd() -> None:
    """Check native CLIs, Playwright/@playwright/mcp, Pact, Mobile toolchains, and test seal."""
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
    help="Wire @playwright/mcp + Claude slash command.",
)
@click.option(
    "--ci/--no-ci", default=True, show_default=True, help="Generate GitHub Actions SuperGauge gate."
)
@click.option("--force", is_flag=True, help="Overwrite existing scaffolded files.")
def quorum_setup_cmd(stack: str, mcp: bool, ci: bool, force: bool) -> None:
    """Drop repo-owned Playwright, Pact, @playwright/mcp, and CI templates into the project."""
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
    "--focus", default="playwright,api,pact", show_default=True, help="Target test layers."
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
