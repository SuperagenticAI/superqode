"""Typed ballot contract, panel validation, and strict fail-closed quorum evaluator."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)

VALID_VERDICTS = frozenset({"APPROVE", "REQUEST_CHANGES", "REJECT"})
VALID_SEVERITIES = frozenset({"critical", "high", "medium", "low"})
VALID_POLICIES = frozenset({"severity-gated", "unanimous", "majority"})
VALID_BALLOT_STATUSES = frozenset(
    {
        "valid",
        "malformed",
        "execution_error",
        "timeout",
        "isolation_violation",
        "unverified_route",
    }
)

_MEMBER_ALIASES: dict[str, str] = {
    "agy": "antigravity",
    "antigravity-cli": "antigravity",
    "antigravity-acp": "antigravity",
    "antigravity-sdk": "antigravity",
    "codex-cli": "codex",
    "codex-sdk": "codex",
    "grok-cli": "grok",
    "claude-code": "claude",
    "gemini-cli": "gemini",
    "copilot-cli": "copilot",
    "copilot-acp": "copilot",
    "copilot-sdk": "copilot",
    "qwen-code": "qwen",
    "kimi-code": "kimi",
    "muse-code": "muse",
    "muse-cli": "muse",
}


def canonical_member_id(member_id: str) -> str:
    cleaned = str(member_id or "").strip().lower()
    return _MEMBER_ALIASES.get(cleaned, cleaned)


def validate_panel(
    members: Sequence[str],
    *,
    builder: str | None = None,
    policy: str = "severity-gated",
) -> list[str]:
    """Validate and canonicalize a Quorum panel.

    Rejects empty panels, duplicate canonical identities, self-review, and unsupported policies.
    """
    if policy not in VALID_POLICIES:
        raise ValueError(
            f"Unsupported Quorum policy {policy!r}. Supported: {', '.join(sorted(VALID_POLICIES))}"
        )
    if not members:
        raise ValueError("Quorum panel must include at least one independent reviewer")
    canonical: list[str] = []
    seen: set[str] = set()
    builder_canon = canonical_member_id(builder) if builder else ""
    for raw in members:
        cid = canonical_member_id(raw)
        if not cid:
            raise ValueError("Quorum member ID cannot be empty")
        if cid == "kimi":
            raise ValueError(
                "Kimi Code runs with automatic permissions in prompt mode and is restricted "
                "to Builder until CLI-enforced read-only mode is available."
            )
        if cid in seen:
            raise ValueError(f"Duplicate Quorum reviewer identity: {cid!r}")
        if builder_canon and cid == builder_canon:
            raise ValueError(
                f"Self-review is not allowed: builder {builder_canon!r} cannot vote in Quorum"
            )
        seen.add(cid)
        canonical.append(cid)
    return canonical


@dataclass
class BlockingIssue:
    severity: str  # critical | high | medium | low
    location: str
    rationale: str
    criterion: str = ""
    expected: str = ""
    observed: str = ""
    finding_id: str = ""
    kind: str = ""

    def __post_init__(self) -> None:
        self.severity = str(self.severity or "").strip().lower()
        self.location = str(self.location or "general").strip()
        self.rationale = str(self.rationale or "").strip()
        if not self.finding_id:
            digest = hashlib.sha256(
                f"{self.severity}|{self.location}|{self.rationale}".encode("utf-8")
            ).hexdigest()[:12]
            self.finding_id = f"fnd_{digest}"

    def is_bug(self) -> bool:
        return self.kind in {"bug", "regression", "defect"} or self.criterion.lower() in {
            "correctness",
            "bug",
            "regression",
        }

    def is_blocking(self) -> bool:
        return self.severity in {"critical", "high"} or self.is_bug()


@dataclass
class Ballot:
    member_id: str
    phase: str  # plan | build | review | qa | release | verify
    round_num: int
    verdict: str  # APPROVE | REQUEST_CHANGES | REJECT | ERROR
    blocking_issues: list[BlockingIssue] = field(default_factory=list)
    proposed_edits: list[str] = field(default_factory=list)
    summary: str = ""
    raw_output: str = ""
    status: str = "valid"  # valid | malformed | execution_error | timeout | isolation_violation | unverified_route
    error: str = ""
    criteria: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.member_id = canonical_member_id(self.member_id)
        if isinstance(self.criteria, list):
            normalized: dict[str, str] = {}
            for item in self.criteria:
                if isinstance(item, dict) and item.get("id"):
                    normalized[str(item["id"]).strip()] = (
                        str(item.get("label") or "PENDING").strip().upper()
                    )
            self.criteria = normalized

    @property
    def is_valid(self) -> bool:
        return self.status == "valid" and self.verdict in VALID_VERDICTS

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "member_id": self.member_id,
            "phase": self.phase,
            "round": self.round_num,
            "verdict": self.verdict,
            "status": self.status,
            "blocking_issues": [asdict(i) for i in self.blocking_issues],
            "proposed_edits": self.proposed_edits,
            "summary": self.summary,
        }
        if self.error:
            data["error"] = self.error
        if self.criteria:
            data["criteria"] = dict(self.criteria)
        return data


@dataclass
class QuorumDecision:
    consensus_reached: bool
    verdict: str  # APPROVE | HOLD | REJECT | PAUSED
    policy: str
    approval_ratio: float
    blocking_count: int
    reason: str
    execution_failed: bool = False
    missing_members: list[str] = field(default_factory=list)
    failed_members: list[str] = field(default_factory=list)
    advisory_notes: list[str] = field(default_factory=list)


def evaluate_quorum(
    ballots: list[Ballot],
    policy: str = "severity-gated",
    *,
    expected_members: Sequence[str] | None = None,
    coverage_complete: bool = True,
) -> QuorumDecision:
    """Deterministically evaluate ballots under a strict fail-closed policy.

    - Any empty panel, missing seat, duplicate seat, malformed/failed ballot, or
      incomplete coverage pauses with ``execution_failed=True`` and never advances.
    - No policy (including ``majority`` and ``severity-gated``) can override a
      critical/high blocker, a ``REJECT``, or an explicit ``REQUEST_CHANGES``.
    - Advisory notes (low/medium) may coexist with ``APPROVE``.
    """
    if policy not in VALID_POLICIES:
        return QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=policy,
            approval_ratio=0.0,
            blocking_count=0,
            reason=f"Unsupported Quorum policy: {policy!r}",
            execution_failed=True,
        )

    if not ballots:
        return QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=policy,
            approval_ratio=0.0,
            blocking_count=0,
            reason="No ballots submitted.",
            execution_failed=True,
        )

    seen_ids: set[str] = set()
    duplicates: list[str] = []
    for b in ballots:
        cid = canonical_member_id(b.member_id)
        if cid in seen_ids:
            duplicates.append(cid)
        seen_ids.add(cid)
    if duplicates:
        return QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=policy,
            approval_ratio=0.0,
            blocking_count=0,
            reason=f"Duplicate ballots from reviewer(s): {', '.join(sorted(set(duplicates)))}.",
            execution_failed=True,
        )

    expected = (
        [canonical_member_id(m) for m in expected_members]
        if expected_members is not None
        else [canonical_member_id(b.member_id) for b in ballots]
    )
    if len(set(expected)) != len(expected):
        return QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=policy,
            approval_ratio=0.0,
            blocking_count=0,
            reason="Expected reviewer panel contains duplicate identities.",
            execution_failed=True,
        )
    missing = [m for m in expected if m not in seen_ids]
    failed = [b.member_id for b in ballots if not b.is_valid]

    valid_ballots = [b for b in ballots if b.is_valid]
    total_expected = max(len(expected), len(ballots))
    approvals = sum(1 for b in valid_ballots if b.verdict == "APPROVE")
    change_requests = sum(1 for b in valid_ballots if b.verdict == "REQUEST_CHANGES")
    rejections = sum(1 for b in valid_ballots if b.verdict == "REJECT")
    blocking = [i for b in valid_ballots for i in b.blocking_issues if i.is_blocking()]
    advisory = [
        f"[{b.member_id}] {i.location}: {i.rationale}"
        for b in valid_ballots
        for i in b.blocking_issues
        if not i.is_blocking() and i.rationale
    ]
    ratio = round(approvals / total_expected, 4) if total_expected > 0 else 0.0

    # Preserve real objections even if execution also failed on another seat.
    if not coverage_complete:
        return QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=policy,
            approval_ratio=ratio,
            blocking_count=len(blocking),
            reason="Incomplete candidate coverage; review paused until all required files are covered.",
            execution_failed=True,
            missing_members=missing,
            failed_members=failed,
            advisory_notes=advisory,
        )

    if missing or failed:
        parts: list[str] = []
        if missing:
            parts.append(f"missing seat(s): {', '.join(missing)}")
        if failed:
            parts.append(f"invalid/failed ballot(s): {', '.join(failed)}")
            parts.extend(
                f"{b.member_id}: {b.error.splitlines()[0][:240]}"
                for b in ballots
                if not b.is_valid and b.error
            )
        if blocking or rejections or change_requests:
            parts.append(
                f"also recorded {len(blocking)} blocker(s), {rejections} rejection(s), "
                f"{change_requests} change request(s)"
            )
        return QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=policy,
            approval_ratio=ratio,
            blocking_count=len(blocking),
            reason="Review incomplete (" + "; ".join(parts) + ").",
            execution_failed=True,
            missing_members=missing,
            failed_members=failed,
            advisory_notes=advisory,
        )

    # Hard stops across ALL policies: any REJECT, any critical/high blocker, or any explicit REQUEST_CHANGES.
    if rejections > 0:
        return QuorumDecision(
            consensus_reached=False,
            verdict="REJECT",
            policy=policy,
            approval_ratio=ratio,
            blocking_count=len(blocking),
            reason=f"Rejected by {rejections} reviewer(s) ({len(blocking)} blocking issue(s)).",
            advisory_notes=advisory,
        )

    if len(blocking) > 0:
        return QuorumDecision(
            consensus_reached=False,
            verdict="HOLD",
            policy=policy,
            approval_ratio=ratio,
            blocking_count=len(blocking),
            reason=f"Blocked by {len(blocking)} critical/high issue(s).",
            advisory_notes=advisory,
        )

    if change_requests > 0:
        return QuorumDecision(
            consensus_reached=False,
            verdict="HOLD",
            policy=policy,
            approval_ratio=ratio,
            blocking_count=0,
            reason=f"Changes requested explicitly by {change_requests} reviewer(s).",
            advisory_notes=advisory,
        )

    # Exact integer ratio check: every valid expected reviewer explicitly approved with 0 blockers.
    if policy == "unanimous":
        ok = approvals == total_expected
    elif policy == "majority":
        ok = (approvals * 2) > total_expected
    else:
        # severity-gated: all reviewers approved with zero critical/high issues.
        ok = approvals == total_expected

    return QuorumDecision(
        consensus_reached=ok,
        verdict="APPROVE" if ok else "HOLD",
        policy=policy,
        approval_ratio=ratio,
        blocking_count=0,
        reason=(
            f"All {approvals}/{total_expected} reviewer(s) approved with zero blocking issues."
            if ok
            else f"Approval threshold not met ({approvals}/{total_expected})."
        ),
        advisory_notes=advisory,
    )


def parse_ballot_from_text(
    member_id: str,
    phase: str,
    round_num: int,
    raw_text: str,
) -> Ballot:
    """Strictly parse a structured JSON ballot from a native CLI response.

    Rejects malformed JSON, unknown verdicts, unknown severities, and contradictory
    ballots (e.g. APPROVE with a critical/high blocker) by marking ``status='malformed'``.
    """
    cid = canonical_member_id(member_id)
    candidate = str(raw_text or "").strip()
    if not candidate:
        return Ballot(
            member_id=cid,
            phase=phase,
            round_num=round_num,
            verdict="ERROR",
            status="malformed",
            error="Empty response from reviewer CLI.",
            raw_output=raw_text or "",
        )

    match = _JSON_FENCE.search(candidate)
    if match:
        candidate = match.group(1)
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start : end + 1]

    def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key in ballot: {key!r}")
            result[key] = value
        return result

    try:
        data = json.loads(candidate, object_pairs_hook=_no_duplicate_keys)
        if not isinstance(data, dict):
            raise ValueError("Ballot JSON is not an object")
    except Exception as exc:
        return Ballot(
            member_id=cid,
            phase=phase,
            round_num=round_num,
            verdict="ERROR",
            status="malformed",
            error=f"Malformed JSON ballot: {exc}",
            summary=str(raw_text or "").strip()[:300],
            raw_output=raw_text or "",
        )

    raw_verdict = data.get("verdict")
    if not isinstance(raw_verdict, str) or raw_verdict.strip().upper() not in VALID_VERDICTS:
        return Ballot(
            member_id=cid,
            phase=phase,
            round_num=round_num,
            verdict="ERROR",
            status="malformed",
            error=f"Invalid or missing ballot verdict: {raw_verdict!r}",
            summary=str(data.get("summary") or "")[:300],
            raw_output=raw_text or "",
        )
    verdict = raw_verdict.strip().upper()

    raw_issues = data.get("blocking_issues")
    if raw_issues is None:
        raw_issues = []
    if not isinstance(raw_issues, list):
        return Ballot(
            member_id=cid,
            phase=phase,
            round_num=round_num,
            verdict="ERROR",
            status="malformed",
            error="blocking_issues must be a JSON list",
            raw_output=raw_text or "",
        )

    issues: list[BlockingIssue] = []
    for item in raw_issues:
        if not isinstance(item, dict):
            return Ballot(
                member_id=cid,
                phase=phase,
                round_num=round_num,
                verdict="ERROR",
                status="malformed",
                error="Each entry in blocking_issues must be a JSON object",
                raw_output=raw_text or "",
            )
        sev = str(item.get("severity") or "").strip().lower()
        if sev not in VALID_SEVERITIES:
            return Ballot(
                member_id=cid,
                phase=phase,
                round_num=round_num,
                verdict="ERROR",
                status="malformed",
                error=f"Invalid issue severity: {item.get('severity')!r}",
                raw_output=raw_text or "",
            )
        issues.append(
            BlockingIssue(
                severity=sev,
                kind=str(item.get("kind") or "").strip().lower(),
                location=str(item.get("location") or item.get("file") or "general"),
                rationale=str(item.get("rationale") or item.get("message") or ""),
                criterion=str(item.get("criterion") or ""),
                expected=str(item.get("expected") or ""),
                observed=str(item.get("observed") or ""),
                finding_id=(
                    str(item["finding_id"])
                    if re.fullmatch(
                        r"(?:fnd_[a-f0-9]{12}|F[1-9][0-9]{0,6})", str(item.get("finding_id") or "")
                    )
                    else ""
                ),
            )
        )

    # Contradictory ballot: APPROVE cannot carry critical/high blocking issues.
    if verdict == "APPROVE" and any(i.severity in {"critical", "high"} for i in issues):
        return Ballot(
            member_id=cid,
            phase=phase,
            round_num=round_num,
            verdict="ERROR",
            status="malformed",
            blocking_issues=issues,
            error="Contradictory ballot: APPROVE cannot include critical or high blocking issues",
            summary=str(data.get("summary") or "")[:300],
            raw_output=raw_text or "",
        )

    # A concrete defect needs repair even when a reviewer downplays its severity.
    if verdict == "APPROVE" and any(i.is_blocking() for i in issues):
        verdict = "REQUEST_CHANGES"
    summary = str(data.get("summary") or "").strip()
    if verdict in {"REQUEST_CHANGES", "REJECT"} and not issues and not summary:
        return Ballot(
            member_id=cid,
            phase=phase,
            round_num=round_num,
            verdict="ERROR",
            status="malformed",
            error=f"Contradictory ballot: {verdict} requires at least one issue or summary rationale",
            raw_output=raw_text or "",
        )

    proposed = data.get("proposed_edits") or []
    if not isinstance(proposed, list):
        proposed = []

    raw_criteria = data.get("criteria")
    parsed_criteria: dict[str, str] = {}
    if isinstance(raw_criteria, dict):
        for k, v in raw_criteria.items():
            label = str(v or "").strip().upper()
            if label not in {"MET", "CONCERN", "BLOCKER", "PENDING"}:
                return Ballot(
                    member_id=cid,
                    phase=phase,
                    round_num=round_num,
                    verdict="ERROR",
                    status="malformed",
                    error=f"Invalid criterion label for {k!r}: {v!r}",
                    raw_output=raw_text or "",
                )
            parsed_criteria[str(k).strip()] = label
    elif isinstance(raw_criteria, list):
        for entry in raw_criteria:
            if not isinstance(entry, dict) or not entry.get("id"):
                return Ballot(
                    member_id=cid,
                    phase=phase,
                    round_num=round_num,
                    verdict="ERROR",
                    status="malformed",
                    error=f"Malformed criterion entry: {entry!r}",
                    raw_output=raw_text or "",
                )
            label = str(entry.get("label") or "").strip().upper()
            if label not in {"MET", "CONCERN", "BLOCKER", "PENDING"}:
                return Ballot(
                    member_id=cid,
                    phase=phase,
                    round_num=round_num,
                    verdict="ERROR",
                    status="malformed",
                    error=f"Invalid criterion label for {entry.get('id')!r}: {label!r}",
                    raw_output=raw_text or "",
                )
            parsed_criteria[str(entry["id"]).strip()] = label

    return Ballot(
        member_id=cid,
        phase=phase,
        round_num=round_num,
        verdict=verdict,
        blocking_issues=issues,
        proposed_edits=[str(e) for e in proposed],
        summary=summary,
        raw_output=raw_text or "",
        status="valid",
        criteria=parsed_criteria,
    )
