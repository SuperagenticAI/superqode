"""Thin native-CLI Quorum engine paired with deterministic SuperGauge verification."""

from __future__ import annotations

import json
import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from superqode.gauge.runners import VerificationRun, VerifyConfig, run_verification_suite

from .adapters import Invoker, has_model_diversity, invoke_native_cli
from .ballot import Ballot, QuorumDecision, evaluate_quorum, parse_ballot_from_text
from .spec import QuorumSpec


@dataclass
class QuorumRunResult:
    run_id: str
    run_dir: Path
    members: list[str]
    model_diverse: bool
    rounds_executed: int
    ballots_by_round: list[list[Ballot]] = field(default_factory=list)
    decision: QuorumDecision | None = None
    verification: VerificationRun | None = None

    @property
    def advisory_summary(self) -> dict[str, Any]:
        dec = self.decision
        return {
            "members": self.members,
            "policy": dec.policy if dec else "severity-gated",
            "approval_ratio": dec.approval_ratio if dec else 0.0,
            "consensus_reached": dec.consensus_reached if dec else False,
            "blocking_issues": dec.blocking_count if dec else 0,
            "rounds": self.rounds_executed,
        }


def capture_git_diff(root: Path, base_ref: str = "HEAD") -> str:
    """Capture staged + unstaged diff against base_ref."""
    proc = subprocess.run(
        ["git", "diff", base_ref],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout
    # Fallback to staged diff or untracked summary if HEAD has no diff
    staged = subprocess.run(
        ["git", "diff", "--cached"],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=30,
    )
    return staged.stdout or ""


def _build_review_prompt(
    *,
    diff_text: str,
    lens: str,
    round_num: int,
    anonymized_peer_notes: str = "",
) -> str:
    clipped_diff = diff_text[:30_000]
    peer_block = ""
    if anonymized_peer_notes:
        peer_block = (
            "\n\nANONYMIZED PEER BALLOTS FROM PREVIOUS ROUND (evaluate critically; "
            "do NOT conform if you disagree with evidence):\n"
            f"{anonymized_peer_notes}\n"
        )
    return (
        f"You are an independent QA & code reviewer in Round {round_num} of a cross-model Quorum.\n"
        f"Your dedicated review lens: {lens}.\n"
        "Respond ONLY with a single JSON object matching this exact schema:\n"
        "{\n"
        '  "verdict": "APPROVE" | "REQUEST_CHANGES" | "REJECT",\n'
        '  "blocking_issues": [{"severity": "critical|high|medium|low", "location": "file:line", "rationale": "..."}],\n'
        '  "proposed_edits": ["concrete fix or missing real API/UI/Pact test"],\n'
        '  "summary": "short crisp summary"\n'
        "}\n"
        f"{peer_block}\n"
        "GIT DIFF TO REVIEW:\n"
        f"```diff\n{clipped_diff}\n```\n"
    )


def _anonymize_ballots(ballots: list[Ballot]) -> str:
    lines: list[str] = []
    for idx, ballot in enumerate(ballots):
        label = f"Reviewer {chr(65 + idx)}"
        issues = [
            f"  - [{i.severity.upper()}] {i.location}: {i.rationale}"
            for i in ballot.blocking_issues
        ]
        lines.append(f"{label} -> {ballot.verdict}: {ballot.summary}")
        lines.extend(issues)
    return "\n".join(lines)


def _new_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"qrm-{ts}-{secrets.token_hex(3)}"


def _persist_run(result: QuorumRunResult, diff_text: str) -> None:
    result.run_dir.mkdir(parents=True, exist_ok=True)
    (result.run_dir / "diff.patch").write_text(diff_text, encoding="utf-8")
    payload = {
        "run_id": result.run_id,
        "members": result.members,
        "model_diverse": result.model_diverse,
        "rounds_executed": result.rounds_executed,
        "decision": {
            "consensus_reached": result.decision.consensus_reached,
            "verdict": result.decision.verdict,
            "policy": result.decision.policy,
            "approval_ratio": result.decision.approval_ratio,
            "blocking_count": result.decision.blocking_count,
            "reason": result.decision.reason,
        }
        if result.decision
        else None,
        "ballots": [[b.to_dict() for b in rnd] for rnd in result.ballots_by_round],
        "verification_passed": result.verification.passed if result.verification else None,
        "record_path": (
            str(result.verification.record_path)
            if result.verification and result.verification.record_path
            else None
        ),
    }
    (result.run_dir / "state.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def run_quorum_review(
    root: str | Path,
    spec: QuorumSpec,
    *,
    diff_text: str | None = None,
    base_ref: str = "HEAD",
    invoker: Invoker = invoke_native_cli,
) -> QuorumRunResult:
    """Run blind parallel Round 1 + optional anonymized peer Round 2 across native CLIs."""
    root_path = Path(root).resolve()
    diff = diff_text if diff_text is not None else capture_git_diff(root_path, base_ref)
    run_id = _new_run_id()
    run_dir = root_path / ".superqode" / "quorum" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    ballots_by_round: list[list[Ballot]] = []
    decision: QuorumDecision | None = None
    peer_notes = ""

    for round_num in range(1, max(1, spec.max_review_rounds) + 1):
        round_ballots: list[Ballot] = []
        with ThreadPoolExecutor(max_workers=max(1, len(spec.members))) as pool:
            futures = {}
            for idx, member in enumerate(spec.members):
                prompt = _build_review_prompt(
                    diff_text=diff,
                    lens=spec.lens_for(member, idx),
                    round_num=round_num,
                    anonymized_peer_notes=peer_notes if round_num > 1 else "",
                )
                futures[pool.submit(invoker, member, prompt, root_path, spec.timeout_s)] = member

            for future in as_completed(futures):
                member = futures[future]
                try:
                    raw = future.result()
                    ballot = parse_ballot_from_text(member, "review", round_num, raw)
                except Exception as exc:
                    ballot = Ballot(
                        member_id=member,
                        phase="review",
                        round_num=round_num,
                        verdict="REQUEST_CHANGES",
                        summary=f"CLI invocation failed: {exc}",
                    )
                round_ballots.append(ballot)

        # Preserve configured member ordering
        order = {m: i for i, m in enumerate(spec.members)}
        round_ballots.sort(key=lambda b: order.get(b.member_id, 999))
        ballots_by_round.append(round_ballots)

        decision = evaluate_quorum(round_ballots, spec.policy)
        if decision.consensus_reached:
            break
        peer_notes = _anonymize_ballots(round_ballots)

    result = QuorumRunResult(
        run_id=run_id,
        run_dir=run_dir,
        members=list(spec.members),
        model_diverse=has_model_diversity(spec.members),
        rounds_executed=len(ballots_by_round),
        ballots_by_round=ballots_by_round,
        decision=decision,
    )
    _persist_run(result, diff)
    return result


def run_quorum_verify(
    root: str | Path,
    spec: QuorumSpec,
    verify_config: VerifyConfig,
    *,
    diff_text: str | None = None,
    base_ref: str = "HEAD",
    skip_review: bool = False,
    invoker: Invoker = invoke_native_cli,
) -> QuorumRunResult:
    """Run native-CLI Quorum review + deterministic SuperGauge real-app verification."""
    root_path = Path(root).resolve()
    if skip_review:
        run_id = _new_run_id()
        run_dir = root_path / ".superqode" / "quorum" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        result = QuorumRunResult(
            run_id=run_id,
            run_dir=run_dir,
            members=[],
            model_diverse=False,
            rounds_executed=0,
        )
        diff = ""
    else:
        diff = diff_text if diff_text is not None else capture_git_diff(root_path, base_ref)
        result = run_quorum_review(
            root_path,
            spec,
            diff_text=diff,
            base_ref=base_ref,
            invoker=invoker,
        )

    verification = run_verification_suite(
        root_path,
        verify_config,
        artifact_dir=result.run_dir / "supergauge",
        quorum_advisory=None if skip_review else result.advisory_summary,
    )
    result.verification = verification
    from .report import write_visual_reports

    html_path, md_path = write_visual_reports(
        root_path,
        result.run_dir / "supergauge",
        verification=verification,
        quorum_result=None if skip_review else result,
    )
    verification.html_report_path = html_path
    verification.pr_summary_path = md_path
    _persist_run(result, diff)
    return result
