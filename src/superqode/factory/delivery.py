"""Credential-split Factory delivery: GitHub PRs (Ask), Ship/Show direct-to-main, and local apply.

Build workers run inside isolated sandboxes with zero git-push or GitHub tokens.
Only this non-shell delivery controller reads verified SuperGauge receipts, creates
branches or commits onto the target branch, and opens pull requests.

Supported delivery philosophies (`governance.delivery.mode`):
- `direct_main` ("Ship" / Amp owner-accountable mode): skip traditional PR review
  ceremony; an accountable owner + agent ships verified changes directly to the
  target branch once SuperGauge returns `ship`, backed by a persisted AQR receipt
  and deterministic rollback pointer (`rolls_back_to`).
- `show` ("Show"): land directly to the target branch AND emit/open an async
  visibility summary or post-merge PR note without blocking shipping.
- `pull_request` ("Ask"): push a scoped branch (or fork branch when `git_mode: fork`)
  and open/update a GitHub PR containing the SuperGauge AQR receipt, 5-dimension
  merge-risk table, and visual proof for human review and merge.
- `local_apply`: apply the verified candidate patch onto the local working tree.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .definition import project_path
from .merge_risk import assess_merge_risk
from .release import gauge_evidence, release_status, require_authorization
from .runtime import _pinned_plan, factory_store, validate_factory_order
from .snapshot import canonical, digest
from .verification import prepare_verified_candidate
from .visual_proof import build_handoff_markdown, collect_visual_proof

DELIVERY_MODES = ("local_apply", "pull_request", "direct_main", "show")


def delivery_policy(plan) -> dict[str, Any]:
    raw = plan.snapshot.payload["definition"]["governance"].get("delivery") or {}
    return {
        "mode": str(raw.get("mode") or "local_apply"),
        "owner": str(raw.get("owner") or ""),
        "target_branch": str(raw.get("target_branch") or "main"),
        "branch_prefix": str(raw.get("branch_prefix") or "superqode/factory/"),
        "git_mode": str(raw.get("git_mode") or "branch"),
        "auto_ship_low_risk": bool(raw.get("auto_ship_low_risk", False)),
    }


def _git(root: Path, *args: str, timeout: int = 30) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise ValueError(f"git {' '.join(args[:2])} failed: {detail}")
    return proc.stdout.strip()


def _ensure_clean_worktree(root: Path, branch: str, action: str) -> None:
    """Refuse to overwrite uncommitted local changes on the checked-out branch."""
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    if status.strip():
        raise ValueError(
            f"Working tree on '{branch}' has uncommitted changes; "
            f"commit or stash them before {action}"
        )


def _is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", ancestor, descendant],
        capture_output=True,
        text=True,
        timeout=30,
    )
    return proc.returncode == 0


def _safe_branch_slug(work_order_id: str, goal: str, prefix: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", goal.lower()).strip("-")[:36] or "change"
    short_id = re.sub(r"[^a-z0-9_-]+", "", work_order_id.lower())[-12:] or "wo"
    clean_prefix = prefix.strip().lstrip("/")
    if clean_prefix and not clean_prefix.endswith("/"):
        clean_prefix += "/"
    return f"{clean_prefix}{short_id}-{slug}"


def _latest_quality_record(order, verification_id: str) -> tuple[Any, dict[str, Any] | None]:
    artifact = next(
        (
            a
            for a in reversed(order.artifacts)
            if a.kind == "factory_quality_record"
            and a.metadata.get("verification_artifact_id") == verification_id
        ),
        None,
    )
    if artifact is None:
        return None, None
    return artifact, json.loads(artifact.content)


def credential_split(aqr) -> bool:
    """True only when the record carries a true delivery.credential_split measure."""
    measures = (aqr or {}).get("measures") or []
    return any(
        isinstance(m, dict)
        and m.get("id") == "delivery.credential_split"
        and m.get("value") is True
        for m in measures
    )


def _persist_receipt(root: Path, work_order_id: str, record: dict[str, Any]) -> Path:
    receipts_dir = project_path(root, ".superqode/factory/receipts")
    receipts_dir.mkdir(parents=True, exist_ok=True)
    path = receipts_dir / f"{work_order_id}.aqr.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def build_delivery_preview(work_order_id: str, *, root: str | Path = ".") -> dict[str, Any]:
    """Assemble SuperGauge AQR, merge-risk, visual proof, and PR/commit handoff body."""
    root_path = Path(root).resolve()
    store = factory_store(root_path, read_only=True)
    order = store.get(work_order_id)
    plan = _pinned_plan(order)
    policy = delivery_policy(plan)
    status = release_status(work_order_id, root=root_path)
    receipt = order.metadata.get("factory_verification") or {}
    verification_id = str(receipt.get("artifact_id") or "")
    candidate = next(
        (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
    )
    gauge = gauge_evidence(order, plan, candidate, verification_id)
    _, aqr = _latest_quality_record(order, verification_id)

    files = list((candidate.metadata.get("files") if candidate else []) or [])
    diff_text = str(candidate.content if candidate else "")
    proof = collect_visual_proof(root_path, order)
    merge_risk = assess_merge_risk(
        goal=order.goal,
        files=files,
        diff_text=diff_text,
        verification=receipt,
        visual_proof=proof,
        stage_statuses=[t.status.value for t in order.tasks],
    )

    handoff_md = build_handoff_markdown(
        goal=order.goal,
        status=order.status.value,
        supergauge_verdict=gauge["summary"]["verdict"],
        merge_risk=merge_risk,
        visual_proof=proof,
    )
    aqr_level = gauge["summary"].get("highest_level") or "none"
    owner = policy["owner"] or os.environ.get("USER") or "owner"
    attestation = (
        "\n\n### SuperGauge Attestation\n"
        f"- **Profile:** `{(aqr or {}).get('profile', {}).get('id', 'sg/software-factory')}` "
        f"(Conformance: **{aqr_level}**)\n"
        f"- **Record ID:** `{gauge['summary'].get('record_id') or 'none'}`\n"
        f"- **Verdict:** `{gauge['summary']['verdict']}`\n"
        f"- **Accountable Owner:** `{owner}`\n"
        f"- **Delivery Mode:** `{policy['mode']}`\n"
        f"- **Credential Split:** `{str(credential_split(aqr)).lower()}` "
        "(from the delivery.credential_split measure)\n"
        f"- **Rollback Target:** `{(aqr or {}).get('decision', {}).get('rolls_back_to', 'n/a')}`\n"
    )
    body = handoff_md + attestation

    can_auto_ship = (
        policy["auto_ship_low_risk"]
        and policy["mode"] in {"direct_main", "show"}
        and gauge["summary"]["verdict"] == "ship"
        and not gauge["problems"]
        and merge_risk.get("overall") == "low"
    )

    return {
        "work_order_id": work_order_id,
        "goal": order.goal,
        "policy": policy,
        "owner": owner,
        "candidate_id": candidate.artifact_id if candidate else None,
        "candidate_digest": candidate.digest if candidate else None,
        "files": files,
        "gauge": gauge["summary"],
        "merge_risk": merge_risk,
        "visual_proof_count": len(proof.get("items") or []),
        "ready_for_signature": bool(status.get("ready_for_signature", False)),
        "ready_to_apply": bool(status.get("ready_to_apply", status.get("approved", False))),
        "can_auto_ship_low_risk": can_auto_ship,
        "blockers": status["blockers"],
        "suggested_branch": _safe_branch_slug(work_order_id, order.goal, policy["branch_prefix"]),
        "body_markdown": body,
    }


def _require_ship_ready(
    work_order_id: str,
    *,
    root: Path,
    require_approval: bool,
    allow_low_risk_auto_ship: bool,
) -> tuple[Any, Any, Any, dict[str, Any], dict[str, Any]]:
    store = factory_store(root)
    order = store.get(work_order_id)
    plan = validate_factory_order(order, store=store)
    policy = delivery_policy(plan)
    receipt = order.metadata.get("factory_verification") or {}
    verification_id = str(receipt.get("artifact_id") or "")
    candidate = prepare_verified_candidate(store, work_order_id, actor="delivery-controller")
    order = store.get(work_order_id)
    gauge = gauge_evidence(order, plan, candidate, verification_id)
    if gauge["problems"]:
        raise ValueError("SuperGauge blocks delivery: " + "; ".join(gauge["problems"][:6]))
    quality_artifact, aqr = _latest_quality_record(order, verification_id)
    if aqr is None:
        raise ValueError("SuperGauge quality record is missing; run protected verification first")

    preview = build_delivery_preview(work_order_id, root=root)
    if require_approval:
        has_release_attempt = order.decision is not None or bool(
            order.metadata.get("factory_release")
        )
        if not has_release_attempt:
            if not (allow_low_risk_auto_ship and preview["can_auto_ship_low_risk"]):
                raise ValueError(
                    "Release authorization is required before delivery "
                    "(authorize with Touch ID / key, or enable low-risk Ship mode)"
                )
        else:
            require_authorization(order)
            from .release import signed_record_for

            aqr = signed_record_for(order, quality_artifact) or aqr
    return store, order, candidate, aqr, preview


def _commit_candidate_tree(
    root: Path,
    *,
    parent_commit: str,
    candidate_tree: str,
    title: str,
    owner: str,
    work_order_id: str,
    aqr: dict[str, Any],
    delivery_mode: str,
) -> str:
    """Create a commit directly from the exact verified Git tree without touching worktree."""
    verdict = aqr.get("decision", {}).get("verdict", "ship")
    record_id = aqr.get("record_id", "")
    rollback = aqr.get("decision", {}).get("rolls_back_to", "")
    message = (
        f"{title}\n\n"
        f"SuperQode-WorkOrder: {work_order_id}\n"
        f"SuperQode-Delivery: {delivery_mode}\n"
        f"SuperQode-Owner: {owner}\n"
        f"SuperGauge-Record: {record_id}\n"
        f"SuperGauge-Verdict: {verdict}\n"
        f"SuperGauge-Rollback: {rollback}\n"
    )
    proc = subprocess.run(
        ["git", "-C", str(root), "commit-tree", candidate_tree, "-p", parent_commit, "-m", message],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise ValueError(f"git commit-tree failed: {(proc.stderr or proc.stdout).strip()}")
    return proc.stdout.strip()


def deliver_pull_request(
    work_order_id: str,
    *,
    root: str | Path = ".",
    title: str = "",
    branch: str = "",
    base_branch: str = "",
    remote: str = "origin",
    draft: bool = False,
    push: bool = True,
    open_pr: bool = True,
    require_approval: bool = False,
    owner: str = "",
) -> dict[str, Any]:
    """Deliver a SuperGauge-verified candidate as a scoped Git branch + GitHub PR.

    Runs strictly in the credential-split delivery controller, never inside the build sandbox.
    """
    root_path = Path(root).resolve()
    store, order, candidate, aqr, preview = _require_ship_ready(
        work_order_id,
        root=root_path,
        require_approval=require_approval,
        allow_low_risk_auto_ship=False,
    )
    policy = preview["policy"]
    resolved_owner = owner.strip() or preview["owner"]
    resolved_base = base_branch.strip() or policy["target_branch"]
    resolved_branch = branch.strip() or preview["suggested_branch"]
    resolved_title = title.strip() or order.goal.splitlines()[0][:72]
    baseline_commit = order.metadata["factory"]["repository_commit"]

    commit_sha = _commit_candidate_tree(
        root_path,
        parent_commit=baseline_commit,
        candidate_tree=candidate.candidate_tree,
        title=resolved_title,
        owner=resolved_owner,
        work_order_id=work_order_id,
        aqr=aqr,
        delivery_mode=f"pull_request:{policy['git_mode']}",
    )
    _git(root_path, "update-ref", f"refs/heads/{resolved_branch}", commit_sha)

    # A signed release record is persisted untouched so its signature still
    # verifies; the delivery target is in the delivery record. An unsigned copy
    # is stamped with its delivery target.
    receipt_aqr = json.loads(json.dumps(aqr))
    if not (receipt_aqr.get("decision") or {}).get("signature"):
        receipt_aqr.setdefault("subject", {}).setdefault("candidate", {})["delivery_target"] = (
            "pull_request"
        )
    receipt_path = _persist_receipt(root_path, work_order_id, receipt_aqr)

    pushed = False
    pr_url = ""
    if push:
        _git(root_path, "push", "-u", remote, f"{resolved_branch}:{resolved_branch}")
        pushed = True
        if open_pr:
            cmd = [
                "gh",
                "pr",
                "create",
                "--base",
                resolved_base,
                "--head",
                resolved_branch,
                "--title",
                resolved_title,
                "--body",
                preview["body_markdown"],
            ]
            if draft:
                cmd.append("--draft")
            proc = subprocess.run(
                cmd, cwd=str(root_path), capture_output=True, text=True, timeout=60
            )
            if proc.returncode != 0:
                raise ValueError(f"gh pr create failed: {(proc.stderr or proc.stdout).strip()}")
            pr_url = proc.stdout.strip().splitlines()[-1]

    delivery_record = {
        "format": "superqode.factory-delivery/1",
        "mode": "pull_request",
        "git_mode": policy["git_mode"],
        "work_order_id": work_order_id,
        "owner": resolved_owner,
        "branch": resolved_branch,
        "base_branch": resolved_base,
        "commit": commit_sha,
        "rollback_commit": baseline_commit,
        "candidate_id": candidate.artifact_id,
        "candidate_digest": candidate.digest,
        "pushed": pushed,
        "pr_url": pr_url,
        "receipt_path": str(receipt_path),
        "credential_split": credential_split(aqr),
    }
    store.add_artifact(
        work_order_id,
        kind="factory_delivery",
        content=canonical(delivery_record),
        digest=digest(canonical(delivery_record)),
        metadata={
            "mode": "pull_request",
            "branch": resolved_branch,
            "commit": commit_sha,
            "pr_url": pr_url,
            "owner": resolved_owner,
        },
        actor=f"owner:{resolved_owner}",
    )
    return delivery_record


def deliver_direct_main(
    work_order_id: str,
    *,
    root: str | Path = ".",
    owner: str = "",
    title: str = "",
    target_branch: str = "",
    show_mode: bool = False,
    push: bool = False,
    remote: str = "origin",
    require_approval: bool = True,
) -> dict[str, Any]:
    """Amp-style Ship/Show direct-to-main delivery gated by SuperGauge verification.

    Skips traditional PR review queues: one accountable owner + agent owns the feature,
    SuperGauge enforces deterministic hidden verification, and the exact verified tree
    is fast-forwarded onto `target_branch` with an immutable AQR receipt and 1-click
    rollback pointer (`rollback_commit`).
    """
    root_path = Path(root).resolve()
    resolved_owner = owner.strip()
    store, order, candidate, aqr, preview = _require_ship_ready(
        work_order_id,
        root=root_path,
        require_approval=require_approval,
        allow_low_risk_auto_ship=True,
    )
    policy = preview["policy"]
    resolved_owner = resolved_owner or preview["owner"]
    if not resolved_owner or resolved_owner.lower() == "unknown":
        raise ValueError(
            "Direct-to-main shipping requires a named accountable owner (--owner or governance.delivery.owner)"
        )

    resolved_branch = target_branch.strip() or policy["target_branch"]
    resolved_title = title.strip() or order.goal.splitlines()[0][:72]
    baseline_commit = order.metadata["factory"]["repository_commit"]

    current_head = _git(root_path, "rev-parse", f"refs/heads/{resolved_branch}")
    if current_head != baseline_commit:
        raise ValueError(
            f"Target branch '{resolved_branch}' moved since baseline ({baseline_commit[:8]} -> {current_head[:8]}); "
            "re-run verification against the latest branch tip before shipping directly to main"
        )

    mode_label = "show" if show_mode else "direct_main"
    commit_sha = _commit_candidate_tree(
        root_path,
        parent_commit=baseline_commit,
        candidate_tree=candidate.candidate_tree,
        title=resolved_title,
        owner=resolved_owner,
        work_order_id=work_order_id,
        aqr=aqr,
        delivery_mode=mode_label,
    )

    # Fast-forward target branch ref atomically and safely update working tree if checked out on it
    checked_out = _git(root_path, "rev-parse", "--abbrev-ref", "HEAD")
    if checked_out == resolved_branch:
        _ensure_clean_worktree(root_path, resolved_branch, "shipping directly to branch")
        _git(root_path, "read-tree", "-m", "-u", baseline_commit, commit_sha)
    _git(root_path, "update-ref", f"refs/heads/{resolved_branch}", commit_sha, baseline_commit)

    receipt_aqr = json.loads(json.dumps(aqr))
    if not (receipt_aqr.get("decision") or {}).get("signature"):
        receipt_aqr.setdefault("subject", {}).setdefault("candidate", {})["delivery_target"] = (
            "branch"
        )
        receipt_aqr.setdefault("decision", {})["actor"] = resolved_owner
    receipt_path = _persist_receipt(root_path, work_order_id, receipt_aqr)

    pushed = False
    if push:
        _git(root_path, "push", remote, f"{resolved_branch}:{resolved_branch}")
        pushed = True

    delivery_record = {
        "format": "superqode.factory-delivery/1",
        "mode": mode_label,
        "work_order_id": work_order_id,
        "owner": resolved_owner,
        "branch": resolved_branch,
        "commit": commit_sha,
        "rollback_commit": baseline_commit,
        "candidate_id": candidate.artifact_id,
        "candidate_digest": candidate.digest,
        "pushed": pushed,
        "receipt_path": str(receipt_path),
        "credential_split": credential_split(aqr),
        "summary_markdown": preview["body_markdown"] if show_mode else "",
    }
    store.add_artifact(
        work_order_id,
        kind="factory_delivery",
        content=canonical(delivery_record),
        digest=digest(canonical(delivery_record)),
        metadata={
            "mode": mode_label,
            "branch": resolved_branch,
            "commit": commit_sha,
            "rollback_commit": baseline_commit,
            "owner": resolved_owner,
        },
        actor=f"owner:{resolved_owner}",
    )
    return delivery_record


def revert_delivery(
    work_order_id: str, *, root: str | Path = ".", actor: str = ""
) -> dict[str, Any]:
    """One-click revert of a direct-to-main delivery using its recorded rollback_commit."""
    root_path = Path(root).resolve()
    store = factory_store(root_path)
    order = store.get(work_order_id)
    artifact = next((a for a in reversed(order.artifacts) if a.kind == "factory_delivery"), None)
    if artifact is None:
        raise ValueError(f"No delivery receipt found for {work_order_id}")
    record = json.loads(artifact.content)
    branch = record["branch"]
    commit_sha = record["commit"]
    rollback_sha = record["rollback_commit"]
    current_head = _git(root_path, "rev-parse", f"refs/heads/{branch}")
    if not _is_ancestor(root_path, commit_sha, current_head):
        raise ValueError(
            f"Delivery commit {commit_sha[:8]} is not an ancestor of branch '{branch}'"
        )
    checked_out = _git(root_path, "rev-parse", "--abbrev-ref", "HEAD")
    revert_commit = rollback_sha
    published = bool(record.get("pushed"))
    if current_head == commit_sha and not published:
        if checked_out == branch:
            _ensure_clean_worktree(root_path, branch, "reverting delivery")
            _git(root_path, "read-tree", "-m", "-u", commit_sha, rollback_sha)
        _git(root_path, "update-ref", f"refs/heads/{branch}", rollback_sha, commit_sha)
        strategy = "fast-rewind"
    else:
        if checked_out == branch:
            _ensure_clean_worktree(root_path, branch, "reverting delivery")
            try:
                _git(root_path, "revert", "--no-edit", commit_sha)
            except ValueError:
                subprocess.run(
                    ["git", "-C", str(root_path), "revert", "--abort"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                raise
            revert_commit = _git(root_path, "rev-parse", f"refs/heads/{branch}")
        else:
            # Revert on the recorded delivery branch via a temporary detached worktree
            # so the currently checked-out branch and working tree remain untouched.
            with tempfile.TemporaryDirectory(prefix="superqode-revert-") as tmp_dir:
                wt_path = Path(tmp_dir) / "wt"
                _git(root_path, "worktree", "add", "--detach", str(wt_path), current_head)
                try:
                    _git(wt_path, "revert", "--no-edit", commit_sha)
                    revert_commit = _git(wt_path, "rev-parse", "HEAD")
                    _git(
                        root_path,
                        "update-ref",
                        f"refs/heads/{branch}",
                        revert_commit,
                        current_head,
                    )
                finally:
                    subprocess.run(
                        [
                            "git",
                            "-C",
                            str(root_path),
                            "worktree",
                            "remove",
                            "--force",
                            str(wt_path),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
        strategy = "git-revert"
    return {
        "work_order_id": work_order_id,
        "branch": branch,
        "reverted_commit": commit_sha,
        "rollback_commit": rollback_sha,
        "revert_commit": revert_commit,
        "strategy": strategy,
        "actor": actor or os.environ.get("USER") or "owner",
    }
