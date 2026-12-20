"""Q4: Verified SpecMem lesson ingestion from Quorum repair outcomes.

Rules from docs/design/quorum-superagents.md:
- Only independently verified, repository-scoped lessons may enter enabled SpecMem.
- Never write lessons when memory is disabled or configured for a non-SpecMem provider.
- Never write lessons from unverified, paused, rejected, escalated, or stale reviews.
- Attach full provenance (discovered_by, corrected_by, verified_by, receipt_id, closed_findings).
- Respect SpecMem's suppression/Forget tombstones (never re-activate forgotten lessons).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from .engine import _repo_storage_key
from .factory_loop import QuorumRepairOutcome


def record_verified_quorum_lesson(
    superagent_service,
    *,
    agent_id: str,
    repair_outcome: QuorumRepairOutcome,
    verification_passed: bool,
    discovered_by: str = "",
    corrected_by: str = "",
    verified_by: str = "regression_test",
    lesson_text: str | None = None,
    file_paths: Sequence[str] = (),
    check_command: str = "",
    scope: str = "agent",
) -> dict[str, Any]:
    """Record a verified Quorum repair lesson into SpecMem with strict gating and provenance."""
    agent = superagent_service.get({"id": agent_id})
    if not bool(agent.get("memory_enabled")) or agent.get("memory_provider") == "off":
        return {"recorded": False, "reason": "memory_disabled"}
    if agent.get("memory_provider") != "specmem":
        return {"recorded": False, "reason": f"provider_{agent.get('memory_provider')}"}

    if not verification_passed:
        return {"recorded": False, "reason": "verification_not_passed"}
    if repair_outcome.status != "approved":
        return {"recorded": False, "reason": f"outcome_{repair_outcome.status}"}
    if repair_outcome.repairs_executed < 1:
        return {"recorded": False, "reason": "no_repair_executed"}
    if repair_outcome.final_review.stale:
        return {"recorded": False, "reason": "final_review_stale"}

    repo_path = agent.get("repo_path")
    if not repo_path or any(
        review.receipt.get("repo_id") != _repo_storage_key(Path(repo_path).resolve())
        for review in (repair_outcome.initial_review, repair_outcome.final_review)
    ):
        return {"recorded": False, "reason": "repository_mismatch"}

    initial_findings = repair_outcome.initial_review.receipt.get("findings") or []
    blocking_rationales = [
        str(f.get("rationale") or "").strip()
        for f in initial_findings
        if f.get("blocking") and str(f.get("rationale") or "").strip()
    ]
    summary_text = (lesson_text or "").strip()
    if not summary_text:
        if blocking_rationales:
            summary_text = f"Verified Quorum lesson: {blocking_rationales[0]}"
        else:
            summary_text = f"Verified Quorum repair resolved {len(repair_outcome.closed_findings)} blocking finding(s)."

    reviewers = list(repair_outcome.final_review.members)
    discoverer = discovered_by or (reviewers[0] if reviewers else "quorum")
    fixer = corrected_by or str(agent.get("preferred_harness") or "builder")
    receipt_id = repair_outcome.final_review.run_id

    provenance_line = (
        f" [discovered_by={discoverer}; corrected_by={fixer}; "
        f"verified_by={verified_by}; receipt={receipt_id}]"
    )
    full_content = f"{summary_text}{provenance_line}"

    # Respect SpecMem Forget/suppression tombstones before writing.
    store = superagent_service.store_for_repo(str(agent["repo_id"]))
    source_key = f"quorum_lesson:{receipt_id}"
    if hasattr(store, "is_suppressed") and store.is_suppressed(full_content):
        return {"recorded": False, "reason": "suppressed_by_forget"}

    record = superagent_service.memory_remember(
        {
            "id": agent_id,
            "content": full_content,
            "kind": "failure_repair",
            "scope": scope if scope in {"agent", "repo"} else "agent",
            "verification": "observed",
            "tags": [
                "quorum",
                "verified_lesson",
                f"discovered_by:{discoverer}",
                f"corrected_by:{fixer}",
            ],
            "file_paths": list(file_paths),
            "check_command": check_command,
            "source_provider": f"quorum:{discoverer}",
            "source_key": source_key,
        }
    )
    return {
        "recorded": True,
        "memory": record,
        "provenance": {
            "discovered_by": discoverer,
            "corrected_by": fixer,
            "verified_by": verified_by,
            "receipt_id": receipt_id,
            "closed_findings": list(repair_outcome.closed_findings),
        },
    }
