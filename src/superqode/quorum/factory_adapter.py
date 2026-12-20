"""Shared Factory & SuperGauge adapters for SuperQode Quorum receipts (Q0-B4 & Q0-B5).

Translates a ``QuorumRunResult`` into:
1. A typed Factory ``SUPERQODE_REVIEW`` payload validated against
   ``superqode.factory.contracts.REVIEW`` — without ever emitting
   ``changes_requested`` on infrastructure failure, timeout, incomplete
   coverage, or stale candidates (preventing accidental repair consumption).
2. SuperGauge advisory judge dispositions (``no_objection`` / ``hold`` /
   ``reject``) and ``hold_reasons`` without inventing model identities or
   bypassing L3 calibration rules.
"""

from __future__ import annotations

from typing import Any

from .engine import QuorumRunResult


class QuorumPausedError(RuntimeError):
    """Raised when Quorum cannot produce an actionable review verdict.

    Factory catches or halts on this error without emitting ``changes_requested``,
    so the revision loop does not start ``implement-r2`` or consume a repair attempt.
    """

    def __init__(self, *, receipt_id: str, reason: str, receipt_path: str = "") -> None:
        super().__init__(f"quorum_paused ({receipt_id}): {reason}")
        self.receipt_id = receipt_id
        self.reason = reason
        self.receipt_path = receipt_path


class QuorumRejectedError(RuntimeError):
    """Raised when a Quorum reviewer explicitly rejects a candidate."""

    def __init__(self, *, receipt_id: str, reason: str, receipt_path: str = "") -> None:
        super().__init__(f"quorum_rejected ({receipt_id}): {reason}")
        self.receipt_id = receipt_id
        self.reason = reason
        self.receipt_path = receipt_path


def quorum_result_to_factory_review(result: QuorumRunResult) -> dict[str, Any]:
    """Translate a QuorumRunResult into Factory's typed ``REVIEW`` payload.

    - ``APPROVE`` (with optional advisory notes) -> ``{"verdict": "approved", "issues": [], "summary": ...}``
      (guaranteed to satisfy ``contracts.check_value``).
    - Valid actionable ``HOLD`` -> ``{"verdict": "changes_requested", "issues": [...], "summary": ...}``.
    - ``PAUSED`` / ``execution_failed`` / ``stale`` / ``incomplete_coverage`` -> raises ``QuorumPausedError``.
    - ``REJECT`` -> raises ``QuorumRejectedError``.
    """
    dec = result.decision
    receipt_path = str(result.run_dir / "receipt.json")
    if dec is None:
        raise QuorumPausedError(
            receipt_id=result.run_id,
            reason="Quorum produced no decision.",
            receipt_path=receipt_path,
        )
    if (
        result.stale
        or not result.coverage_complete
        or dec.execution_failed
        or dec.verdict == "PAUSED"
    ):
        raise QuorumPausedError(
            receipt_id=result.run_id,
            reason=dec.reason or "Quorum review paused due to incomplete or stale evidence.",
            receipt_path=receipt_path,
        )
    if dec.verdict == "REJECT":
        raise QuorumRejectedError(
            receipt_id=result.run_id,
            reason=dec.reason or "Quorum reviewer explicitly rejected this candidate.",
            receipt_path=receipt_path,
        )

    if dec.consensus_reached and dec.verdict == "APPROVE":
        summary_parts = [f"Quorum approved ({result.run_id}): {dec.reason}"]
        if dec.advisory_notes:
            summary_parts.append("Advisory notes: " + "; ".join(dec.advisory_notes[:5]))
        return {
            "verdict": "approved",
            "summary": " ".join(summary_parts)[:4000],
            "issues": [],
        }

    # Actionable changes_requested: collect concrete issues with finding IDs & receipt ref.
    issues: list[str] = []
    final_round = result.ballots_by_round[-1] if result.ballots_by_round else []
    for ballot in final_round:
        if not ballot.is_valid:
            continue
        for item in ballot.blocking_issues:
            line = f"[{item.finding_id} | {item.severity}] {item.location}: {item.rationale}"
            issues.append(line[:2000])
        if ballot.verdict == "REQUEST_CHANGES" and not ballot.blocking_issues and ballot.summary:
            issues.append(f"[{ballot.member_id}] {ballot.summary}"[:2000])
    if not issues:
        issues.append(f"[{result.run_id}] {dec.reason}"[:2000])

    return {
        "verdict": "changes_requested",
        "summary": f"Quorum requested changes ({result.run_id}): {dec.reason}"[:4000],
        "issues": issues[:32],
    }


def quorum_result_to_gauge_dispositions(
    result: QuorumRunResult,
) -> tuple[list[dict[str, str]], list[str]]:
    """Map Quorum ballots into SuperGauge ``verdict.decide(judges=..., hold_reasons=...)`` inputs.

    - Valid reviewer ballots map to ``no_objection``, ``hold``, or ``reject`` (never ``approve``).
    - Failed/missing seats or stale/incomplete runs become ``hold_reasons`` without
      fabricating a model identity.
    """
    judges: list[dict[str, str]] = []
    hold_reasons: list[str] = []

    if result.stale:
        hold_reasons.append(f"Quorum receipt {result.run_id} is stale (candidate changed)")
    if not result.coverage_complete:
        hold_reasons.append(f"Quorum receipt {result.run_id} has incomplete coverage")

    dec = result.decision
    if dec is None:
        hold_reasons.append(f"Quorum receipt {result.run_id} has no decision")
        return judges, hold_reasons

    # Preserve aggregate Quorum hold/pause/reject/unresolved-blocker status so
    # translation can never make the overall decision less restrictive.
    if dec.execution_failed or dec.verdict == "PAUSED":
        hold_reasons.append(f"Quorum paused ({result.run_id}): {dec.reason}")
    elif dec.verdict == "REJECT":
        hold_reasons.append(f"Quorum rejected ({result.run_id}): {dec.reason}")
    elif not dec.consensus_reached or dec.verdict == "HOLD" or dec.blocking_count > 0:
        hold_reasons.append(f"Quorum hold ({result.run_id}): {dec.reason}")

    if dec.missing_members:
        hold_reasons.append(f"Quorum missing reviewer(s): {', '.join(dec.missing_members)}")

    final_round = result.ballots_by_round[-1] if result.ballots_by_round else []
    for ballot in final_round:
        if not ballot.is_valid:
            hold_reasons.append(
                f"Quorum reviewer {ballot.member_id} did not complete ({ballot.status}): {ballot.error or ballot.summary}"
            )
            continue
        if ballot.verdict == "REJECT":
            effect = "reject"
        elif ballot.verdict == "APPROVE" and not any(
            i.is_blocking() for i in ballot.blocking_issues
        ):
            effect = "no_objection"
        else:
            effect = "hold"
        judges.append(
            {
                "id": f"quorum:{ballot.member_id}",
                "model": ballot.member_id,
                "verdict": effect,
            }
        )

    return judges, hold_reasons
