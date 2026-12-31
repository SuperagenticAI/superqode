"""Q3: Frozen 5-criterion phase rubrics, exact integer Panel scoring, and agreement metrics.

Rubric rules:
- Freeze five criteria per phase (plan, build, qa, release) before review.
- At least ``correctness``, ``scope_security``, and ``verification`` are mandatory.
- Each reviewer labels each criterion ``MET``, ``CONCERN``, ``BLOCKER``, or ``PENDING``.
- Missing criterion entries count as ``PENDING`` (never shrink the denominator or double-count retries).
- Exact integer threshold check: ``met * 100 >= expected * target_pct`` (rounded display never overrides).
- Agreement is the fraction of criteria with identical labels across all reviewers (including shared
  objections); it is diagnostic and MUST be ``None`` when ``len(expected_members) < 2``.
- Strict opt-in Release panel requires >= 2 independent reviewers, unanimous approval, and 100%
  support to record ``no_objection`` (never authorizing ``SHIP`` by itself).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Sequence

from .ballot import Ballot, canonical_member_id

VALID_PHASES = frozenset({"plan", "build", "qa", "release"})
VALID_CRITERION_LABELS = frozenset({"MET", "CONCERN", "BLOCKER", "PENDING"})


@dataclass(frozen=True)
class CriterionSpec:
    id: str
    title: str
    mandatory: bool
    description: str


PHASE_RUBRICS: dict[str, tuple[CriterionSpec, ...]] = {
    "plan": (
        CriterionSpec(
            "correctness",
            "Correctness",
            True,
            "Design solves the stated problem without logical flaws.",
        ),
        CriterionSpec(
            "scope_security",
            "Scope & Security",
            True,
            "Respects repository boundaries, least privilege, and disclosure limits.",
        ),
        CriterionSpec(
            "verification",
            "Verification Plan",
            True,
            "Defines concrete, falsifiable acceptance checks and failure modes.",
        ),
        CriterionSpec(
            "requirements_coverage",
            "Requirements Coverage",
            False,
            "Maps user outcomes to explicit acceptance examples.",
        ),
        CriterionSpec(
            "risk_mitigation",
            "Risk Mitigation",
            False,
            "Identifies regressions, concurrency hazards, and rollback paths.",
        ),
    ),
    "build": (
        CriterionSpec(
            "correctness",
            "Correctness",
            True,
            "Implementation satisfies requirements without defects or race conditions.",
        ),
        CriterionSpec(
            "scope_security",
            "Scope & Security",
            True,
            "No unintended edits, secret leakage, or boundary violations.",
        ),
        CriterionSpec(
            "verification",
            "Verification Evidence",
            True,
            "Checks execute against the exact candidate and cover changed paths.",
        ),
        CriterionSpec(
            "maintainability",
            "Maintainability",
            False,
            "Changes are clean, cohesive, and idiomatic for the codebase.",
        ),
        CriterionSpec(
            "edge_cases",
            "Edge Cases",
            False,
            "Handles empty inputs, cancellation, restart, and error paths.",
        ),
    ),
    "qa": (
        CriterionSpec(
            "correctness",
            "Correctness",
            True,
            "Defect reproduction and fix verification hold on the exact candidate.",
        ),
        CriterionSpec(
            "scope_security",
            "Scope & Security",
            True,
            "Test execution preserves isolation and protected evaluator boundaries.",
        ),
        CriterionSpec(
            "verification",
            "Verification Completeness",
            True,
            "Independent regression checks ran to completion without tampering.",
        ),
        CriterionSpec(
            "reproduction_evidence",
            "Reproduction Evidence",
            False,
            "Failing case was reproduced before fix or proven absent cleanly.",
        ),
        CriterionSpec(
            "regression_safety",
            "Regression Safety",
            False,
            "Existing baseline tests remain green and unmodified.",
        ),
    ),
    "release": (
        CriterionSpec(
            "correctness",
            "Correctness",
            True,
            "Release candidate matches the verified artifact with zero open blockers.",
        ),
        CriterionSpec(
            "scope_security",
            "Scope & Security",
            True,
            "Security, disclosure, and subscription-only boundaries are intact.",
        ),
        CriterionSpec(
            "verification",
            "Verification Record",
            True,
            "Required SuperGauge verification evidence is present and current.",
        ),
        CriterionSpec(
            "rollback_readiness",
            "Rollback Readiness",
            False,
            "Revert/rollback procedure and migration compatibility are documented.",
        ),
        CriterionSpec(
            "human_authority",
            "Human Authority",
            False,
            "Explicit human authorization gate is preserved before delivery.",
        ),
    ),
}


def normalize_phase(phase: str) -> str:
    cleaned = str(phase or "build").strip().lower()
    if cleaned in {"review", "verify"}:
        return "build"
    if cleaned not in VALID_PHASES:
        raise ValueError(
            f"Unsupported Quorum phase {phase!r}. Supported: {', '.join(sorted(VALID_PHASES))}"
        )
    return cleaned


def get_phase_rubric(phase: str) -> tuple[CriterionSpec, ...]:
    return PHASE_RUBRICS[normalize_phase(phase)]


def rubric_digest(phase: str) -> str:
    """Deterministic SHA-256 digest of the frozen 5-criterion rubric for ``phase``."""
    norm = normalize_phase(phase)
    payload = {
        "phase": norm,
        "criteria": [
            {
                "id": c.id,
                "title": c.title,
                "mandatory": c.mandatory,
                "description": c.description,
            }
            for c in PHASE_RUBRICS[norm]
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


@dataclass
class PanelScore:
    phase: str
    rubric_digest: str
    expected_reviewers: int
    expected_votes: int
    met_votes: int
    concern_votes: int
    blocker_votes: int
    pending_votes: int
    target_pct: int
    support_pct: float
    support_threshold_met: bool
    agreement_pct: float | None  # None when expected_reviewers < 2 (never fabricate for Pair)
    mandatory_met: bool
    whole_review_approvals: int
    whole_review_all_approved: bool
    strict_release: bool
    can_advance: bool
    disposition: str  # ready | no_objection | hold | pending
    reason: str
    criterion_matrix: dict[str, dict[str, str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "rubric_digest": self.rubric_digest,
            "expected_reviewers": self.expected_reviewers,
            "expected_votes": self.expected_votes,
            "met_votes": self.met_votes,
            "concern_votes": self.concern_votes,
            "blocker_votes": self.blocker_votes,
            "pending_votes": self.pending_votes,
            "target_pct": self.target_pct,
            "support_pct": round(self.support_pct, 2),
            "support_threshold_met": self.support_threshold_met,
            "agreement_pct": round(self.agreement_pct, 2)
            if self.agreement_pct is not None
            else None,
            "mandatory_met": self.mandatory_met,
            "whole_review_approvals": self.whole_review_approvals,
            "whole_review_all_approved": self.whole_review_all_approved,
            "strict_release": self.strict_release,
            "can_advance": self.can_advance,
            "disposition": self.disposition,
            "reason": self.reason,
            "criterion_matrix": self.criterion_matrix,
        }


def evaluate_panel_criteria(
    ballots: Sequence[Ballot],
    *,
    phase: str = "build",
    expected_members: Sequence[str],
    target_pct: int = 80,
    strict_release: bool = False,
) -> PanelScore:
    """Evaluate 5-criterion Panel scoring using exact integer comparisons.

    - Missing reviewers or missing criterion entries are scored as ``PENDING`` and NEVER shrink
      ``expected_votes``.
    - Each mandatory criterion must be ``MET`` by EVERY expected reviewer.
    - ``agreement_pct`` is ``None`` for 1 reviewer (Pair mode).
    - Whole-review verdict stays separate: every expected reviewer must explicitly ``APPROVE``
      for automatic advancement.
    """
    norm_phase = normalize_phase(phase)
    rubric = get_phase_rubric(norm_phase)
    digest = rubric_digest(norm_phase)
    members = [canonical_member_id(m) for m in expected_members if str(m).strip()]
    if not members:
        raise ValueError("expected_members must contain at least one reviewer")

    effective_target = 100 if strict_release else int(target_pct)

    # Deduplicate by canonical member_id (take latest ballot per reviewer; never double-count retries).
    by_member: dict[str, Ballot] = {}
    for b in ballots:
        cid = canonical_member_id(b.member_id)
        if cid in members:
            by_member[cid] = b

    met = 0
    concern = 0
    blocker = 0
    pending = 0
    mandatory_met = True
    matrix: dict[str, dict[str, str]] = {}

    for spec in rubric:
        row: dict[str, str] = {}
        for m in members:
            b = by_member.get(m)
            if b is None or not b.is_valid:
                label = "PENDING"
            else:
                raw_label = str((b.criteria or {}).get(spec.id) or "PENDING").strip().upper()
                label = raw_label if raw_label in VALID_CRITERION_LABELS else "PENDING"
            row[m] = label
            if label == "MET":
                met += 1
            elif label == "CONCERN":
                concern += 1
            elif label == "BLOCKER":
                blocker += 1
            else:
                pending += 1
            if spec.mandatory and label != "MET":
                mandatory_met = False
        matrix[spec.id] = row

    expected_votes = len(members) * len(rubric)
    # Exact integer threshold comparison: met * 100 >= expected * target_pct
    support_threshold_met = (met * 100) >= (expected_votes * effective_target)
    support_pct = (met * 100.0 / expected_votes) if expected_votes > 0 else 0.0

    # Diagnostic agreement: only defined for >= 2 reviewers (Panel), never fabricated for Pair.
    if len(members) < 2:
        agreement_pct: float | None = None
    else:
        agreed = 0
        for spec in rubric:
            labels = list(matrix[spec.id].values())
            if len(set(labels)) == 1:
                agreed += 1
        agreement_pct = (agreed * 100.0) / len(rubric)

    # Whole-review verdicts (kept strictly separate from criterion support).
    approvals = 0
    explicit_objection = False
    for m in members:
        b = by_member.get(m)
        if b is None or not b.is_valid:
            continue
        if b.verdict == "APPROVE" and not any(i.is_blocking() for i in b.blocking_issues):
            approvals += 1
        elif b.verdict in {"REQUEST_CHANGES", "REJECT"}:
            explicit_objection = True
    all_approved = approvals == len(members) and not explicit_objection

    if strict_release and len(members) < 2:
        can_advance = False
        disposition = "hold"
        reason = "Strict Release panel requires at least 2 independent reviewers."
    elif pending > 0:
        can_advance = False
        disposition = "pending"
        reason = f"{pending} criterion vote(s) are pending or missing."
    elif blocker > 0:
        can_advance = False
        disposition = "hold"
        reason = f"{blocker} blocking criterion vote(s) prevent advancement."
    elif not mandatory_met:
        can_advance = False
        disposition = "hold"
        missing = [
            f"{spec.title} ({', '.join(names)})"
            for spec in rubric
            if spec.mandatory
            and (names := [m for m, label in matrix[spec.id].items() if label != "MET"])
        ]
        reason = "Required review still open — " + ", ".join(missing) + "."
    elif not support_threshold_met:
        can_advance = False
        disposition = "hold"
        reason = (
            f"Criterion support {met}/{expected_votes} ({support_pct:.1f}%) "
            f"is below exact {effective_target}% threshold."
        )
    elif not all_approved:
        can_advance = False
        disposition = "hold"
        reason = (
            f"Whole-review approval required from all {len(members)} reviewer(s) "
            f"({approvals}/{len(members)} approved)."
        )
    else:
        can_advance = True
        disposition = "no_objection" if strict_release else "ready"
        reason = (
            f"All {len(members)} independent reviewer(s) approved with "
            f"{met}/{expected_votes} criteria MET."
        )

    return PanelScore(
        phase=norm_phase,
        rubric_digest=digest,
        expected_reviewers=len(members),
        expected_votes=expected_votes,
        met_votes=met,
        concern_votes=concern,
        blocker_votes=blocker,
        pending_votes=pending,
        target_pct=effective_target,
        support_pct=support_pct,
        support_threshold_met=support_threshold_met,
        agreement_pct=agreement_pct,
        mandatory_met=mandatory_met,
        whole_review_approvals=approvals,
        whole_review_all_approved=all_approved,
        strict_release=strict_release,
        can_advance=can_advance,
        disposition=disposition,
        reason=reason,
        criterion_matrix=matrix,
    )
