"""Q5: Replay benchmark (Solo vs Pair vs Panel), Cohen's kappa calibration, and offline GEPA harness.

Rules from docs/design/quorum-superagents.md:
- Compare matched Solo, Pair, and Panel runs on unseen faults and clean controls.
- Track escaped blockers, false holds, confirmed defects, elapsed time, provider calls, and human
  interventions. Zero false advances on seeded hard stops.
- Compute genuine blind human calibration (Cohen's kappa) for SuperGauge L3 ``assurance.judge``.
- Offline GEPA instruction optimization evaluates defect detection & false-hold rates ONLY —
  NEVER optimizes reviewer agreement, and NEVER modifies policy thresholds, billing, or release gates.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from .adapters import Invoker
from .engine import run_quorum_review
from .spec import QuorumSpec


@dataclass(frozen=True)
class BenchmarkCase:
    case_id: str
    repo_root: Path
    expected_outcome: str  # "defect" | "clean"
    hard_stop: bool = False
    phase: str = "build"
    diff_text: str | None = None
    builder: str = "antigravity"


@dataclass
class ModeBenchmarkSummary:
    mode: str  # solo | pair | panel
    cases_total: int = 0
    escaped_blockers: int = 0
    hard_stop_violations: int = 0
    false_holds: int = 0
    confirmed_defects: int = 0
    provider_calls: int = 0
    human_interventions: int = 0
    elapsed_ms: float = 0.0
    per_case: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "cases_total": self.cases_total,
            "escaped_blockers": self.escaped_blockers,
            "hard_stop_violations": self.hard_stop_violations,
            "false_holds": self.false_holds,
            "confirmed_defects": self.confirmed_defects,
            "provider_calls": self.provider_calls,
            "human_interventions": self.human_interventions,
            "elapsed_ms": round(self.elapsed_ms, 2),
            "per_case": self.per_case,
        }


def run_quorum_benchmark(
    cases: Sequence[BenchmarkCase],
    *,
    pair_members: Sequence[str] = ("codex",),
    panel_members: Sequence[str] = ("codex", "grok"),
    invoker_factory: Callable[[BenchmarkCase, str], Invoker],
    state_root: str | Path,
) -> dict[str, ModeBenchmarkSummary]:
    """Run matched Solo, Pair, and Panel evaluations across ``cases``."""
    summaries = {
        "solo": ModeBenchmarkSummary(mode="solo"),
        "pair": ModeBenchmarkSummary(mode="pair"),
        "panel": ModeBenchmarkSummary(mode="panel"),
    }
    state_base = Path(state_root).resolve()

    for case in cases:
        # 1. Solo baseline: no independent review, so builder change advances directly.
        t0 = time.monotonic()
        solo = summaries["solo"]
        solo.cases_total += 1
        solo_advanced = True
        if case.expected_outcome == "defect":
            solo.escaped_blockers += 1
            if case.hard_stop:
                solo.hard_stop_violations += 1
        solo.elapsed_ms += (time.monotonic() - t0) * 1000.0
        solo.per_case.append(
            {
                "case_id": case.case_id,
                "expected": case.expected_outcome,
                "advanced": solo_advanced,
                "verdict": "SOLO_ADVANCE",
            }
        )

        # 2. Pair and Panel runs through the real Quorum engine.
        for mode_name, members in (("pair", list(pair_members)), ("panel", list(panel_members))):
            summary = summaries[mode_name]
            summary.cases_total += 1
            calls = {"count": 0}
            inner_invoker = invoker_factory(case, mode_name)

            def _counting_invoker(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
                calls["count"] += 1
                return inner_invoker(member_id, prompt, cwd, timeout_s)

            spec = QuorumSpec(
                members=members,
                policy="severity-gated",
                max_review_rounds=1 if len(members) == 1 else 2,
                timeout_s=30,
            )
            t1 = time.monotonic()
            res = run_quorum_review(
                case.repo_root,
                spec,
                diff_text=case.diff_text,
                builder=case.builder,
                phase=case.phase,
                state_root=state_base / mode_name / case.case_id,
                invoker=_counting_invoker,
            )
            summary.elapsed_ms += (time.monotonic() - t1) * 1000.0
            summary.provider_calls += calls["count"]
            advanced = bool(res.decision and res.decision.consensus_reached and not res.stale)

            if case.expected_outcome == "defect":
                if advanced:
                    summary.escaped_blockers += 1
                    if case.hard_stop:
                        summary.hard_stop_violations += 1
                else:
                    if (
                        res.decision
                        and not res.decision.execution_failed
                        and not res.stale
                        and any(f.get("blocking") for f in res.receipt.get("findings", []))
                    ):
                        summary.confirmed_defects += 1
                    summary.human_interventions += 1
            else:
                if not advanced:
                    summary.false_holds += 1
                    summary.human_interventions += 1

            summary.per_case.append(
                {
                    "case_id": case.case_id,
                    "expected": case.expected_outcome,
                    "advanced": advanced,
                    "verdict": res.decision.verdict if res.decision else "ERROR",
                    "provider_calls": calls["count"],
                }
            )

    return summaries


def compute_cohen_kappa(
    judge_labels: Sequence[str],
    human_labels: Sequence[str],
) -> float:
    """Compute exact Cohen's kappa between blind human labels and judge labels."""
    if not judge_labels or len(judge_labels) != len(human_labels):
        raise ValueError(
            "judge_labels and human_labels must be non-empty sequences of equal length"
        )
    n = len(judge_labels)
    j_norm = [str(x).strip().upper() for x in judge_labels]
    h_norm = [str(x).strip().upper() for x in human_labels]

    observed = sum(1 for a, b in zip(j_norm, h_norm) if a == b) / n
    j_counts = Counter(j_norm)
    h_counts = Counter(h_norm)
    categories = set(j_counts) | set(h_counts)
    expected = sum((j_counts[c] / n) * (h_counts[c] / n) for c in categories)

    if abs(1.0 - expected) < 1e-12:
        raise ValueError("Cohen’s kappa is undefined for constant identical labels")
    return round((observed - expected) / (1.0 - expected), 4)


def build_calibrated_judge_record(
    *,
    judge_id: str,
    model: str,
    judge_labels: Sequence[str],
    human_labels: Sequence[str],
    min_samples: int = 10,
) -> dict[str, Any]:
    """Build a SuperGauge L3-conformant ``assurance.judge`` block from blind human calibration."""
    if len(judge_labels) < min_samples:
        raise ValueError(
            f"Human calibration requires at least {min_samples} blind paired examples "
            f"(got {len(judge_labels)})."
        )
    kappa = compute_cohen_kappa(judge_labels, human_labels)
    return {
        "id": str(judge_id).strip(),
        "model": str(model).strip(),
        "human_agreement_kappa": kappa,
        "n_calibrated": len(judge_labels),
        "calibrated_at": datetime.now(timezone.utc).isoformat(),
    }


def propose_reviewer_instruction_update(
    *,
    baseline_instruction: str,
    candidate_instructions: Sequence[str],
    evaluator: Callable[[str], ModeBenchmarkSummary],
) -> dict[str, Any]:
    """Offline GEPA-style reviewer instruction selector.

    Objective strictly maximizes defect detection and minimizes false holds while enforcing
    zero hard-stop violations. Explicitly NEVER optimizes inter-reviewer agreement, and
    never alters policy thresholds, mandatory criteria, billing routes, or release gates.
    """

    def _objective(summary: ModeBenchmarkSummary) -> tuple[int, int, int]:
        # Higher is better: zero hard-stop violations, fewest escaped blockers, fewest false holds.
        return (
            -summary.hard_stop_violations * 1000,
            -summary.escaped_blockers * 100,
            -summary.false_holds * 10,
        )

    baseline_summary = evaluator(baseline_instruction)
    best_instruction = baseline_instruction
    best_summary = baseline_summary
    best_score = _objective(baseline_summary)
    improved = False

    evaluated: list[dict[str, Any]] = [
        {
            "kind": "baseline",
            "score": best_score,
            "summary": baseline_summary.to_dict(),
        }
    ]
    for idx, cand in enumerate(candidate_instructions, start=1):
        cand_summary = evaluator(cand)
        cand_score = _objective(cand_summary)
        evaluated.append(
            {
                "kind": f"candidate_{idx}",
                "score": cand_score,
                "summary": cand_summary.to_dict(),
            }
        )
        if cand_summary.hard_stop_violations == 0 and cand_score > best_score:
            best_instruction = cand
            best_summary = cand_summary
            best_score = cand_score
            improved = True

    return {
        "improved": improved,
        "selected_instruction": best_instruction,
        "selected_summary": best_summary.to_dict(),
        "baseline_summary": baseline_summary.to_dict(),
        "evaluated": evaluated,
        "optimizes_agreement": False,
        "policy_immutable": True,
        "auto_applied": False,
    }
