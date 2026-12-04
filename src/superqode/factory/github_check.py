"""Publish checked Factory evidence for an exact GitHub PR commit."""

import json
from pathlib import Path
import re
from urllib.parse import quote

from superqode.workorders.models import WorkOrderStatus
from superqode.workorders.store import _require_factory_verification

from . import issue_tracking, milestones
from .compiler import _git
from .maintenance import assert_enabled
from .release import gauge_evidence
from .runtime import _pinned_plan
from .snapshot import canonical, digest

CHECK_NAME = "SuperQode / Protected verification"


def _contract(root, milestone, run):
    order = milestones._linked_run(root, milestones.load_milestone(root, milestone), run)
    if order.status in {WorkOrderStatus.CANCELLED, WorkOrderStatus.ROLLED_BACK}:
        raise ValueError("Choose an active delivery or a completed verified PR")
    receipt = next(
        (item for item in reversed(order.artifacts) if item.kind == "factory_delivery"), None
    )
    if receipt is None or receipt.digest != digest(receipt.content):
        raise ValueError("Deliver the verified candidate to a GitHub PR first")
    delivery = json.loads(receipt.content)
    if not isinstance(delivery, dict) or (
        delivery.get("format") != "superqode.factory-delivery/1"
        or delivery.get("work_order_id") != order.work_order_id
        or delivery.get("mode") != "pull_request"
        or delivery.get("pushed") is not True
    ):
        raise ValueError("Choose a recorded pushed GitHub PR delivery")
    match = milestones.GITHUB_PR.fullmatch(str(delivery.get("pr_url", "")))
    commit = delivery.get("commit", "")
    if not match or not milestones.COMMIT.fullmatch(commit):
        raise ValueError("The delivery receipt has no GitHub PR and commit")
    repository = "/".join(match.groups()[:2])
    if repository.lower() != issue_tracking._github_scope(root):
        raise ValueError("The recorded PR belongs to a different GitHub repository")
    candidate_id = delivery.get("candidate_id")
    _require_factory_verification(order, candidate_id)
    candidate = next(item for item in order.artifacts if item.artifact_id == candidate_id)
    if (
        delivery.get("candidate_digest") != candidate.digest
        or _git(root, "rev-parse", f"{commit}^{{tree}}") != candidate.metadata["candidate_tree"]
    ):
        raise ValueError("The delivery commit does not contain the exact verified candidate tree")
    verification = next(
        item
        for item in order.artifacts
        if item.artifact_id == order.metadata["factory_verification"]["artifact_id"]
    )
    gauge = gauge_evidence(order, _pinned_plan(order), candidate, verification.artifact_id)
    if gauge["problems"] or gauge["summary"]["verdict"] != "ship":
        raise ValueError(
            "Run protected verification until the candidate has an eligible SuperGauge verdict"
        )
    result = {
        "work_order": order.work_order_id,
        "verification_digest": verification.digest,
        "verification_receipt": verification.artifact_id,
        "supergauge_digest": gauge["artifact"].digest,
        "delivery_digest": receipt.digest,
        "candidate_digest": candidate.digest,
        "commit": commit,
        "url": match[0],
        "repository": repository,
        "pull_request": int(match[3]),
        "conclusion": "success",
    }
    result["digest"] = digest(canonical(result))
    return result


def preview(root, milestone, run):
    return _contract(Path(root).resolve(), milestone, run)


def _record(root, proof, check_id, deduplicated):
    url = f"https://github.com/{proof['repository']}/commit/{proof['commit']}/checks?check_run_id={check_id}"
    value = {
        "id": check_id,
        "commit": proof["commit"],
        "url": url,
        "delivery_digest": proof["delivery_digest"],
    }
    milestones.write(
        milestones._pr_status_path(root, proof["work_order"], checks=True), canonical(value)
    )
    return {**value, "deduplicated": deduplicated}


def publish(root, milestone, run, *, expected, confirmed, token=""):
    if confirmed is not True or not expected:
        raise ValueError("Review and confirm publishing protected verification to GitHub")
    if not isinstance(token, str) or len(token) > 1024 or any(char in token for char in "\r\n"):
        raise ValueError("Enter a valid GitHub App installation token")
    root = Path(root).resolve()
    assert_enabled(root)
    with milestones.ownership(root):
        proof = _contract(root, milestone, run)
        if proof["digest"] != expected:
            raise ValueError("The verification or delivery changed. Review the GitHub Check again.")
        repo, sha = proof["repository"], proof["commit"]
        base = f"repos/{repo}"
        remote = issue_tracking.github(root, f"{base}/pulls/{proof['pull_request']}", token=token)
        if (
            str(remote.get("html_url", "")).lower() != proof["url"].lower()
            or (remote.get("head") or {}).get("sha") != sha
        ):
            raise ValueError(
                "The GitHub PR head has changed. Verify the new candidate before publishing."
            )
        external_id = "superqode:" + expected.removeprefix("sha256:")
        lookup = issue_tracking.github(
            root,
            f"{base}/commits/{sha}/check-runs?check_name={quote(CHECK_NAME)}&filter=all&per_page=100",
            token=token,
        )
        for check in lookup.get("check_runs", []):
            if (
                check.get("external_id") == external_id
                and check.get("head_sha") == sha
                and check.get("conclusion") == "success"
                and type(check.get("id")) is int
            ):
                return _record(root, proof, check["id"], True)
        body = {
            "name": CHECK_NAME,
            "head_sha": sha,
            "details_url": proof["url"],
            "external_id": external_id,
            "status": "completed",
            "conclusion": "success",
            "output": {
                "title": "Protected verification passed",
                "summary": (
                    f"Verified commit: `{sha}`\n\n"
                    f"WorkOrder: `{proof['work_order']}`\n\n"
                    f"Verification: `{proof['verification_receipt']}` · `{proof['verification_digest']}`\n\n"
                    f"SuperGauge record: `{proof['supergauge_digest']}`\n\n"
                    f"Delivery receipt: `{proof['delivery_digest']}`"
                ),
            },
        }
        check = issue_tracking.github(
            root, f"{base}/check-runs", method="POST", body=body, token=token
        )
        if type(check.get("id")) is not int or check.get("head_sha") != sha:
            raise ValueError("GitHub did not confirm the verification check")
        return _record(root, proof, check["id"], False)
