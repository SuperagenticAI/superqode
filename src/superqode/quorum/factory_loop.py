"""Q2: Opt-in bounded automatic repair & independent re-review via Software Factory contract.

Enforces:
- At most 2 implementation attempts total (original + at most 1 authorized repair).
- Single authorized writer under project lease (no nested repair loops).
- Infrastructure failures / timeouts / incomplete coverage (`QuorumPausedError`)
  NEVER invoke the builder or consume a repair attempt.
- Actionable defects (`changes_requested`) trigger at most 1 repair, then freeze a
  fresh candidate manifest and run an independent re-review.
- Persistent unresolved disputes stop and escalate to the user.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from superqode.desktop_service.ownership import Lease, project_lease_path

from .adapters import Invoker, invoke_native_cli
from .engine import DEFAULT_MAX_PROMPT_CHARS, QuorumRunResult, run_quorum_review
from .factory_adapter import (
    QuorumPausedError,
    QuorumRejectedError,
    quorum_result_to_factory_review,
)
from .spec import QuorumSpec

BuilderCallback = Callable[[list[str], str, Path], None]


@dataclass
class QuorumRepairOutcome:
    status: str  # approved | paused | rejected | escalated | repair_required
    attempts_used: int  # 1 = original only; 2 = original + 1 repair
    repairs_executed: int  # 0 or 1
    initial_review: QuorumRunResult
    final_review: QuorumRunResult
    factory_payload: dict[str, Any] | None = None
    escalation_reason: str = ""
    closed_findings: list[str] = field(default_factory=list)
    open_findings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "attempts_used": self.attempts_used,
            "repairs_executed": self.repairs_executed,
            "initial_receipt_id": self.initial_review.run_id,
            "final_receipt_id": self.final_review.run_id,
            "final_receipt": self.final_review.receipt,
            "factory_payload": self.factory_payload,
            "escalation_reason": self.escalation_reason,
            "closed_findings": list(self.closed_findings),
            "open_findings": list(self.open_findings),
        }


def run_quorum_repair_cycle(
    root: str | Path,
    spec: QuorumSpec,
    *,
    builder: str,
    builder_repair: BuilderCallback | None = None,
    auto_repair: bool = False,
    max_repairs: int = 1,
    phase: str = "build",
    base_ref: str = "HEAD",
    conversation_id: str = "",
    selected_paths: Sequence[str] | None = None,
    state_root: str | Path | None = None,
    lease_state_root: str | Path | None = None,
    max_prompt_chars: int = DEFAULT_MAX_PROMPT_CHARS,
    invoker: Invoker = invoke_native_cli,
) -> QuorumRepairOutcome:
    """Execute Round 1 review + at most one opt-in bounded repair + independent re-review.

    - ``max_repairs`` is hard-capped at 1 (at most 2 total implementation attempts).
    - If initial review pauses (timeout / malformed / coverage / stale), returns
      ``status='paused'`` with ``repairs_executed=0`` and never invokes ``builder_repair``.
    """
    from superqode.factory.contracts import check_value

    root_path = Path(root).resolve()
    capped_repairs = min(max(int(max_repairs), 0), 1) if auto_repair else 0

    initial = run_quorum_review(
        root_path,
        spec,
        base_ref=base_ref,
        builder=builder,
        phase=phase,
        conversation_id=conversation_id,
        attempt_id=f"att_{secrets.token_hex(6)}",
        selected_paths=selected_paths,
        state_root=state_root,
        max_prompt_chars=max_prompt_chars,
        invoker=invoker,
    )

    try:
        initial_payload = quorum_result_to_factory_review(initial)
        check_value({"type": "review"}, initial_payload)
    except QuorumPausedError as exc:
        return QuorumRepairOutcome(
            status="paused",
            attempts_used=1,
            repairs_executed=0,
            initial_review=initial,
            final_review=initial,
            escalation_reason=exc.reason,
        )
    except QuorumRejectedError as exc:
        return QuorumRepairOutcome(
            status="rejected",
            attempts_used=1,
            repairs_executed=0,
            initial_review=initial,
            final_review=initial,
            escalation_reason=exc.reason,
        )

    if initial_payload["verdict"] == "approved":
        return QuorumRepairOutcome(
            status="approved",
            attempts_used=1,
            repairs_executed=0,
            initial_review=initial,
            final_review=initial,
            factory_payload=initial_payload,
        )

    initial_finding_ids = [
        f["finding_id"] for f in (initial.receipt.get("findings") or []) if f.get("blocking")
    ]

    if capped_repairs == 0 or builder_repair is None:
        return QuorumRepairOutcome(
            status="repair_required",
            attempts_used=1,
            repairs_executed=0,
            initial_review=initial,
            final_review=initial,
            factory_payload=initial_payload,
            escalation_reason=initial_payload["summary"],
            open_findings=initial_finding_ids,
        )

    from .engine import _hash_authorized_paths

    # Bind reported locations to the snapshot allowlist before inspecting files.
    affected = {
        f.get("location", "").split(":", 1)[0]
        for f in initial.receipt["findings"]
        if f.get("blocking")
    }
    included = set(initial.receipt["coverage"]["included_paths"])
    before = _hash_authorized_paths(root_path, sorted(affected & included))

    # Single authorized writer executes exactly ONE repair under writer lease.
    lease_root = (
        Path(lease_state_root).resolve()
        if lease_state_root
        else (Path(state_root).resolve() if state_root else root_path.parent)
    )
    lease = Lease(project_lease_path(lease_root, root_path))
    try:
        from .privacy import require_execution

        require_execution(root_path, state_root)
        builder_repair(
            list(initial_payload["issues"]),
            initial_payload["summary"],
            root_path,
        )
    finally:
        lease.close()

    # Freeze fresh candidate and run independent re-review.
    recheck = run_quorum_review(
        root_path,
        spec,
        base_ref=base_ref,
        builder=builder,
        phase=phase,
        conversation_id=conversation_id,
        attempt_id=f"att_{secrets.token_hex(6)}",
        selected_paths=selected_paths,
        state_root=state_root,
        max_prompt_chars=max_prompt_chars,
        invoker=invoker,
    )

    # If the builder made zero changes to the candidate manifest, prior blockers cannot be closed.
    after = _hash_authorized_paths(root_path, sorted(before))
    if recheck.candidate_manifest_digest == initial.candidate_manifest_digest or any(
        path not in before or before[path] == after[path] for path in affected
    ):
        return QuorumRepairOutcome(
            status="escalated",
            attempts_used=2,
            repairs_executed=1,
            initial_review=initial,
            final_review=recheck,
            escalation_reason=(
                "Repair did not change every cited file. Original blockers remain open."
            ),
            open_findings=initial_finding_ids,
        )

    try:
        recheck_payload = quorum_result_to_factory_review(recheck)
        check_value({"type": "review"}, recheck_payload)
    except QuorumPausedError as exc:
        return QuorumRepairOutcome(
            status="paused",
            attempts_used=2,
            repairs_executed=1,
            initial_review=initial,
            final_review=recheck,
            escalation_reason=exc.reason,
            open_findings=initial_finding_ids,
        )
    except QuorumRejectedError as exc:
        return QuorumRepairOutcome(
            status="rejected",
            attempts_used=2,
            repairs_executed=1,
            initial_review=initial,
            final_review=recheck,
            escalation_reason=exc.reason,
            open_findings=initial_finding_ids,
        )

    if recheck_payload["verdict"] == "approved":
        return QuorumRepairOutcome(
            status="approved",
            attempts_used=2,
            repairs_executed=1,
            initial_review=initial,
            final_review=recheck,
            factory_payload=recheck_payload,
            closed_findings=initial_finding_ids,
            open_findings=[],
        )

    remaining = [
        f["finding_id"] for f in (recheck.receipt.get("findings") or []) if f.get("blocking")
    ]
    closed = [fid for fid in initial_finding_ids if fid not in remaining]
    return QuorumRepairOutcome(
        status="escalated",
        attempts_used=2,
        repairs_executed=1,
        initial_review=initial,
        final_review=recheck,
        factory_payload=recheck_payload,
        escalation_reason=(
            "Dispute persisted after 1 repair attempt (2 total attempts); escalated for human decision."
        ),
        closed_findings=closed,
        open_findings=remaining or initial_finding_ids,
    )
