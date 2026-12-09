"""Typed ballot contract and deterministic quorum evaluator."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


@dataclass
class BlockingIssue:
    severity: str  # critical | high | medium | low
    location: str
    rationale: str

    def is_blocking(self) -> bool:
        return self.severity.lower() in {"critical", "high"}


@dataclass
class Ballot:
    member_id: str
    phase: str  # review | verify | plan
    round_num: int
    verdict: str  # APPROVE | REQUEST_CHANGES | REJECT
    blocking_issues: list[BlockingIssue] = field(default_factory=list)
    proposed_edits: list[str] = field(default_factory=list)
    summary: str = ""
    raw_output: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "member_id": self.member_id,
            "phase": self.phase,
            "round": self.round_num,
            "verdict": self.verdict,
            "blocking_issues": [asdict(i) for i in self.blocking_issues],
            "proposed_edits": self.proposed_edits,
            "summary": self.summary,
        }


@dataclass
class QuorumDecision:
    consensus_reached: bool
    verdict: str  # APPROVE | HOLD | REJECT
    policy: str
    approval_ratio: float
    blocking_count: int
    reason: str


def evaluate_quorum(ballots: list[Ballot], policy: str = "severity-gated") -> QuorumDecision:
    """Deterministically evaluate ballots under severity-gated, unanimous, or majority policy."""
    if not ballots:
        return QuorumDecision(
            consensus_reached=False,
            verdict="HOLD",
            policy=policy,
            approval_ratio=0.0,
            blocking_count=0,
            reason="No ballots submitted.",
        )

    total = len(ballots)
    approvals = sum(1 for b in ballots if b.verdict == "APPROVE")
    rejections = sum(1 for b in ballots if b.verdict == "REJECT")
    blocking = [i for b in ballots for i in b.blocking_issues if i.is_blocking()]
    ratio = round(approvals / total, 4)

    if policy == "unanimous":
        ok = approvals == total and len(blocking) == 0
        return QuorumDecision(
            consensus_reached=ok,
            verdict="APPROVE" if ok else ("REJECT" if rejections > 0 else "HOLD"),
            policy=policy,
            approval_ratio=ratio,
            blocking_count=len(blocking),
            reason=(
                "Unanimous approval reached."
                if ok
                else f"Unanimous quorum not met ({approvals}/{total} approved, {len(blocking)} blocking issues)."
            ),
        )

    if policy == "majority":
        ok = approvals > total / 2 and rejections == 0
        return QuorumDecision(
            consensus_reached=ok,
            verdict="APPROVE" if ok else ("REJECT" if rejections > 0 else "HOLD"),
            policy=policy,
            approval_ratio=ratio,
            blocking_count=len(blocking),
            reason=(
                f"Majority approval reached ({approvals}/{total})."
                if ok
                else f"Majority quorum not met ({approvals}/{total} approved, {rejections} rejected)."
            ),
        )

    # Default: severity-gated (prevents nitpick deadlocks while blocking on critical/high issues)
    ok = rejections == 0 and len(blocking) == 0
    return QuorumDecision(
        consensus_reached=ok,
        verdict="APPROVE" if ok else ("REJECT" if rejections > 0 else "HOLD"),
        policy="severity-gated",
        approval_ratio=ratio,
        blocking_count=len(blocking),
        reason=(
            "Zero critical/high blocking issues across all Quorum members."
            if ok
            else f"Blocked by {len(blocking)} critical/high issue(s) and {rejections} rejection(s)."
        ),
    )


def parse_ballot_from_text(
    member_id: str,
    phase: str,
    round_num: int,
    raw_text: str,
) -> Ballot:
    """Parse a structured JSON ballot from a native CLI response."""
    candidate = raw_text.strip()
    match = _JSON_FENCE.search(candidate)
    if match:
        candidate = match.group(1)
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start : end + 1]

    try:
        data = json.loads(candidate)
        if not isinstance(data, dict):
            raise ValueError("Ballot JSON is not an object")
    except Exception:
        return Ballot(
            member_id=member_id,
            phase=phase,
            round_num=round_num,
            verdict="REQUEST_CHANGES",
            blocking_issues=[
                BlockingIssue(
                    severity="medium",
                    location="ballot",
                    rationale="Could not parse structured JSON ballot from CLI output.",
                )
            ],
            summary=raw_text.strip()[:300],
            raw_output=raw_text,
        )

    verdict = str(data.get("verdict") or "REQUEST_CHANGES").upper()
    if verdict not in {"APPROVE", "REQUEST_CHANGES", "REJECT"}:
        verdict = "REQUEST_CHANGES"

    issues: list[BlockingIssue] = []
    for item in data.get("blocking_issues") or []:
        if not isinstance(item, dict):
            continue
        issues.append(
            BlockingIssue(
                severity=str(item.get("severity") or "medium").lower(),
                location=str(item.get("location") or item.get("file") or "general"),
                rationale=str(item.get("rationale") or item.get("message") or ""),
            )
        )

    return Ballot(
        member_id=member_id,
        phase=phase,
        round_num=round_num,
        verdict=verdict,
        blocking_issues=issues,
        proposed_edits=[str(e) for e in (data.get("proposed_edits") or [])],
        summary=str(data.get("summary") or ""),
        raw_output=raw_text,
    )
