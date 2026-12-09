"""Post-ship Monitor verification and guarded Learn proposal synthesis.

Closes the Kiro-style continuous engineering loop (Deliver -> Monitor -> Learn)
while preserving SuperQode's ironclad governance laws:
- Monitor checks whether a delivered change still satisfies post-ship health
  probes and immediately flags regressions (with 1-click rollback in the Inbox).
- Learn analyzes recent SuperGauge holds, rejections, and stage failures to emit
  exactly ONE bounded, reviewable improvement proposal—never auto-activating or
  self-approving changes to the factory definition.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4

from .definition import project_path
from .runtime import factory_store, is_factory_order
from .snapshot import canonical, digest


def run_monitor_check(
    work_order_id: str,
    *,
    root: str | Path = ".",
    command: str = "",
    timeout: int = 60,
    actor: str = "monitor",
) -> dict[str, Any]:
    """Run a deterministic post-ship health/regression check for a delivered WorkOrder."""
    root_path = Path(root).resolve()
    store = factory_store(root_path)
    order = store.get(work_order_id)
    delivery_art = next(
        (a for a in reversed(order.artifacts) if a.kind == "factory_delivery"), None
    )
    if delivery_art is None:
        raise ValueError(
            f"WorkOrder {work_order_id} has not been delivered yet; deliver before monitoring"
        )
    delivery = json.loads(delivery_art.content)
    from .compiler import _git
    from .milestones import COMMIT

    commit = delivery.get("commit", "")
    if (
        not COMMIT.fullmatch(commit)
        or _git(root_path, "rev-parse", f"{commit}^{{commit}}") != commit
    ):
        raise ValueError("The recorded delivery commit is unavailable for monitoring")

    # Resolve check command: explicit command or first acceptance test command
    check_cmd = command.strip()
    if not check_cmd and order.acceptance_tests:
        check_cmd = str(order.acceptance_tests[0]).strip()
    if not check_cmd:
        raise ValueError(
            "Provide --command or declare acceptance_checks to run post-ship monitoring"
        )

    started = time.time()
    storage = project_path(root_path, ".superqode/factory-operations/temporary")
    storage.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix="monitor-", dir=storage) as folder:
        checkout = Path(folder) / "checkout"
        _git(
            root_path,
            "-c",
            "core.hooksPath=/dev/null",
            "worktree",
            "add",
            "--detach",
            str(checkout),
            commit,
        )
        try:
            proc = subprocess.run(
                shlex.split(check_cmd),
                cwd=checkout,
                capture_output=True,
                text=True,
                timeout=max(1, min(300, int(timeout))),
            )
            passed = proc.returncode == 0
            returncode = proc.returncode
            stdout = proc.stdout[:4000]
            stderr = proc.stderr[:4000]
            error = (
                "" if passed else (stderr.strip() or stdout.strip() or f"exit code {returncode}")
            )
        except subprocess.TimeoutExpired:
            passed, returncode, stdout, stderr = False, -1, "", ""
            error = f"Monitor command timed out after {timeout}s"
        except OSError as exc:
            passed, returncode, stdout, stderr = False, -1, "", ""
            error = str(exc)
        finally:
            _git(root_path, "worktree", "remove", "--force", str(checkout))

    receipt = {
        "format": "superqode.factory-monitor/1",
        "work_order_id": work_order_id,
        "delivery_mode": delivery.get("mode", "unknown"),
        "commit": commit,
        "checkout_commit": commit,
        "rollback_commit": delivery.get("rollback_commit", ""),
        "owner": delivery.get("owner", ""),
        "command": check_cmd,
        "checked_at": time.time(),
        "duration_seconds": round(time.time() - started, 2),
        "passed": passed,
        "returncode": returncode,
        "stdout": stdout,
        "stderr": stderr,
        "error": error,
        "followup_recommended": not passed,
    }
    store.add_artifact(
        work_order_id,
        kind="factory_monitor_receipt",
        content=canonical(receipt),
        digest=digest(canonical(receipt)),
        metadata={
            "passed": passed,
            "commit": receipt["commit"],
            "rollback_commit": receipt["rollback_commit"],
            "error": error[:300],
        },
        actor=actor,
    )
    return receipt


def propose_learn_update(
    root: str | Path = ".",
    *,
    from_runs: int = 20,
    target: str = "workflow",
) -> dict[str, Any]:
    """Synthesize ONE guarded, review-only Learn proposal from recent holds/failures.

    Writes `.superqode/factory-improvements/<id>/plan.json` with `status: "proposed"`
    and `proposal_only: True` so it lands directly in the Attention Inbox for human
    review and held-out replay before any adoption.
    """
    if target not in {"workflow", "skill", "harness", "route"}:
        raise ValueError("Learn target must be workflow, skill, harness, or route")

    root_path = Path(root).resolve()
    db_path = root_path / ".superqode" / "workorders" / "store.sqlite3"
    if not db_path.is_file():
        raise ValueError("No Factory WorkOrder history found yet; run trials before Learn")

    store = factory_store(root_path, read_only=True)
    orders = [o for o in store.list(limit=max(1, min(100, from_runs))) if is_factory_order(o)]

    signal_counts: Counter[str] = Counter()
    evidence_runs: list[dict[str, Any]] = []

    for order in orders:
        reasons: list[str] = []
        aqr_art = next(
            (a for a in reversed(order.artifacts) if a.kind == "factory_quality_record"), None
        )
        if aqr_art is not None:
            try:
                aqr = json.loads(aqr_art.content)
                verdict = aqr.get("decision", {}).get("verdict", "")
                if verdict in {"hold", "reject"}:
                    for r in aqr.get("decision", {}).get("reasons") or []:
                        reasons.append(str(r))
            except json.JSONDecodeError:
                pass

        for task in order.tasks:
            if task.status.value == "failed" and task.error:
                reasons.append(f"stage {task.task_id}: {task.error}")

        mon_art = next(
            (a for a in reversed(order.artifacts) if a.kind == "factory_monitor_receipt"), None
        )
        if mon_art is not None and not mon_art.metadata.get("passed", True):
            reasons.append(f"post-ship monitor regression: {mon_art.metadata.get('error', '')}")

        if reasons:
            evidence_runs.append({"work_order_id": order.work_order_id, "reasons": reasons[:4]})
            for r in reasons:
                lower = r.lower()
                if "superqode_output" in lower or "json" in lower or "protocol" in lower:
                    signal_counts["structured_handoff_format"] += 1
                elif "deleted" in lower or "skip" in lower or "tests" in lower:
                    signal_counts["test_preservation"] += 1
                elif "monitor" in lower or "regression" in lower:
                    signal_counts["post_ship_regression"] += 1
                elif "acceptance" in lower or "failed" in lower:
                    signal_counts["acceptance_failure"] += 1
                elif "judge" in lower or "hold" in lower:
                    signal_counts["advisory_judge_hold"] += 1
                else:
                    signal_counts["workflow_friction"] += 1

    if not evidence_runs:
        return {
            "created": False,
            "reason": "No recent holds, rejections, or stage failures found across recent runs.",
            "runs_scanned": len(orders),
        }

    top_category, top_count = signal_counts.most_common(1)[0]
    recommendations = {
        "structured_handoff_format": (
            "Add an explicit concrete JSON example to stage prompts and enable structured output validation."
        ),
        "test_preservation": (
            "Add an explicit non-deletion rule to implementer instructions and require running baseline tests before handoff."
        ),
        "post_ship_regression": (
            "Promote the failing post-ship monitor command into a protected SuperGauge pre-ship acceptance probe."
        ),
        "acceptance_failure": (
            "Tighten the spec/triage checklist with the failing edge cases so implementation verifies them before SuperGauge."
        ),
        "advisory_judge_hold": (
            "Encode recurring advisory reviewer objections as deterministic checklist criteria in the implement stage."
        ),
        "workflow_friction": (
            "Refine stage boundaries and add a pre-implementation human gate for high-ambiguity tickets."
        ),
    }

    proposal_id = f"learn_{uuid4().hex[:10]}"
    imp_dir = project_path(root_path, f".superqode/factory-improvements/{proposal_id}")
    imp_dir.mkdir(parents=True, exist_ok=True)
    plan = {
        "format": "superqode.factory-learn-proposal/1",
        "id": proposal_id,
        "status": "proposed",
        "proposal_only": True,
        "requires_held_out_replay": True,
        "requires_human_adoption": True,
        "target": target,
        "dominant_signal": top_category,
        "signal_occurrences": top_count,
        "runs_scanned": len(orders),
        "summary": recommendations[top_category],
        "evidence_runs": evidence_runs[:10],
        "created_at": time.time(),
    }
    plan_path = imp_dir / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    return {"created": True, "plan_path": str(plan_path), "proposal": plan}
