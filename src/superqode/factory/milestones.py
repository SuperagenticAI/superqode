"""Project-local milestone tracking over authenticated intake and Factory receipts."""

from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse
from uuid import uuid4

from superqode.workorders.models import WorkOrderStatus, WorkTaskStatus

from .definition import project_path
from .operations import ownership, read, write
from .runtime import factory_store
from .snapshot import canonical, digest
from .supertrace import _order

CATALOG = ".superqode/factory-operations/milestones.json"
PR_STATUS = ".superqode/factory-operations/milestone-pr"
PR_CHECKS = ".superqode/factory-operations/milestone-checks"
FORMAT = "superqode.factory-milestones/1"
MAX_MILESTONES = 50
MAX_LINKS = 20
MAX_CATALOG_BYTES = 512_000
GITHUB_PR = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/([1-9][0-9]*)"
)
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
MILESTONE = re.compile(r"milestone_[0-9a-f]{32}")


def _catalog(root):
    path = project_path(Path(root).resolve(), CATALOG)
    value = (
        json.loads(read(path, MAX_CATALOG_BYTES))
        if path.exists()
        else {"format": FORMAT, "items": []}
    )
    if value.get("format") != FORMAT or not isinstance(value.get("items"), list):
        raise ValueError("Invalid Factory milestone catalog")
    return path, value


def _bounded(text, label, limit, *, required=False):
    if (
        not isinstance(text, str)
        or len(text.strip()) > limit
        or (required and not text.strip())
        or "\x00" in text
    ):
        raise ValueError(f"Enter a valid {label} within {limit} characters")
    return text.strip()


def _https(value):
    if not isinstance(value, str) or not value or any(char.isspace() for char in value):
        return ""
    try:
        url = urlparse(value)
        if url.scheme == "https" and url.hostname and not (url.username or url.password):
            return value
    except ValueError:
        pass
    return ""


def _intake_by_run(root):
    from .intake import receipts

    return {
        row["run"]: row["source"]
        for row in receipts(root)["decisions"]
        if row.get("run") and row.get("status") in {"queued", "duplicate"}
    }


def _pr_status_path(root, reference, *, checks=False):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", reference):
        raise ValueError("Choose a valid WorkOrder id")
    return project_path(root, f"{PR_CHECKS if checks else PR_STATUS}/{reference}.json")


def _row(root, order, source):
    tasks = order.tasks
    verification = order.metadata.get("factory_verification") or {}
    delivery = next(
        (row for row in reversed(order.artifacts) if row.kind == "factory_delivery"), None
    )
    metadata = delivery.metadata if delivery else {}
    pr_url = _https(metadata.get("pr_url"))
    pr_checked_at = ""
    check = {}
    state = order.status.value
    blocked = next(
        (
            task.task_id
            for task in tasks
            if task.status
            in {WorkTaskStatus.WAITING, WorkTaskStatus.BLOCKED, WorkTaskStatus.FAILED}
        ),
        "",
    )
    if order.status in {WorkOrderStatus.CANCELLED, WorkOrderStatus.ROLLED_BACK}:
        pass
    elif pr_url:
        state = "pull_request_opened"
        path = _pr_status_path(root, order.work_order_id)
        if path.exists():
            observed = json.loads(read(path, 4096))
            if observed.get("delivery") == delivery.artifact_id:
                state = observed["state"]
                pr_checked_at = observed["checked_at"]
        checked = _pr_status_path(root, order.work_order_id, checks=True)
        if checked.exists():
            observed_check = json.loads(read(checked, 4096))
            if observed_check.get("delivery_digest") == delivery.digest:
                check = observed_check
    elif delivery:
        state = "delivered"
    elif blocked:
        state = "needs_attention"
    return {
        "id": order.work_order_id,
        "goal": order.goal,
        "state": state,
        "source": source,
        "blocked_task": blocked,
        "verification_state": verification.get("state", ""),
        "verification_receipt": verification.get("artifact_id", ""),
        "verification_digest": next(
            (a.digest for a in order.artifacts if a.artifact_id == verification.get("artifact_id")),
            "",
        ),
        "candidate_digest": (verification.get("binding") or {}).get("candidate_digest", ""),
        "delivery_receipt": delivery.artifact_id if delivery else "",
        "commit": metadata.get("commit", ""),
        "pr_url": pr_url,
        "pr_checked_at": pr_checked_at,
        "github_check_url": _https(check.get("url")),
        "can_refresh_pr": bool(
            GITHUB_PR.fullmatch(pr_url) and COMMIT.fullmatch(metadata.get("commit") or "")
        ),
        "reviewed_lessons": len(order.metadata.get("factory_lessons") or []),
    }


def list_milestones(root, *, shared_only=False):
    root = Path(root).resolve()
    _, catalog = _catalog(root)
    store = factory_store(root, read_only=True)
    sources = _intake_by_run(root)
    recent = (
        store.list(factory_only=True, limit=50, include_artifacts=False)
        if store.path.is_file() and not shared_only
        else []
    )
    items = []
    for milestone in catalog["items"]:
        if shared_only and milestone.get("shared") is not True:
            continue
        runs = []
        admitted = _admitted(store, milestone["id"])
        references = dict.fromkeys(
            [*milestone["runs"], *(order.work_order_id for order in admitted)]
        )
        for reference in references:
            if not store.path.is_file():
                runs.append({"id": reference, "state": "unavailable"})
                continue
            try:
                order = _order(store, reference, root)
            except (KeyError, ValueError):
                runs.append({"id": reference, "state": "unavailable"})
            else:
                runs.append(_row(root, order, sources.get(reference, "")))
        items.append({**milestone, "digest": digest(canonical(milestone)), "work_orders": runs})
    return {
        "items": items,
        "recent_runs": [
            {
                "id": order.work_order_id,
                "goal": order.goal,
                "source": sources.get(order.work_order_id, ""),
            }
            for order in recent
            if order.repository == str(root)
        ],
    }


def _admitted(store, identity):
    if not store.path.is_file():
        return []
    return store.list(
        factory_only=True,
        factory_milestone=identity,
        include_artifacts=False,
        limit=MAX_LINKS,
    )


def load_milestone(root, identity):
    _, catalog = _catalog(root)
    row = next((row for row in catalog["items"] if row["id"] == identity), None)
    if row is None:
        raise ValueError("Choose a milestone in this project")
    return row


def _prepare_work(root, identity, goal):
    from .compiler import compile_factory
    from .definition import load_factory
    from .snapshot import resolve_factory
    from .versioning import _safe_text

    milestone = load_milestone(root, identity)
    goal = _bounded(goal, "WorkOrder task", 5000, required=True)
    _safe_text("milestone-task.md", goal)
    plan = compile_factory(resolve_factory(load_factory(root=root)), root=root, goal=goal)
    preview = {
        "milestone": identity,
        "milestone_digest": digest(canonical(milestone)),
        "goal": goal,
        "snapshot_digest": plan.snapshot.digest,
        "revision": plan.work_order.metadata["factory"]["repository_commit"],
        "lessons": plan.work_order.metadata.get("factory_lessons", []),
        "stages": [task.task_id for task in plan.work_order.tasks],
    }
    return {**preview, "digest": digest(canonical(preview))}, plan


def preview_work(root, identity, goal):
    return _prepare_work(Path(root).resolve(), identity, goal)[0]


def queue_work(root, identity, goal, *, expected, request_id, confirmed):
    from .compiler import materialize_snapshot
    from .runtime import admit_factory

    if confirmed is not True or not expected:
        raise ValueError("Review and confirm this milestone WorkOrder")
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", request_id):
        raise ValueError("Choose a stable WorkOrder request id")
    if not isinstance(identity, str) or not MILESTONE.fullmatch(identity):
        raise ValueError("Choose a milestone in this project")
    goal = _bounded(goal, "WorkOrder task", 5000, required=True)
    root = Path(root).resolve()
    request = f"milestone:{identity}:{request_id}"
    with ownership(root):
        store = factory_store(root, read_only=True)
        if store.path.exists() and (previous := store.find_submission(request)):
            binding = previous.metadata.get("factory_milestone", {})
            if binding != {"id": identity, "review": expected} or previous.goal != goal:
                raise ValueError("This WorkOrder request binds a different review")
            return {
                "run": previous.work_order_id,
                "state": previous.status.value,
                "deduplicated": True,
            }
        preview, plan = _prepare_work(root, identity, goal)
        if preview["digest"] != expected:
            raise ValueError("The milestone or Factory changed. Review it again.")
        if len(_admitted(store, identity)) >= MAX_LINKS:
            raise ValueError("This milestone has reached its WorkOrder limit")
        materialize_snapshot(plan)
        tagged = replace(
            plan.work_order,
            metadata={
                **plan.work_order.metadata,
                "factory_milestone": {"id": identity, "review": expected},
            },
        )
        order = admit_factory(
            replace(plan, work_order=tagged), request_id=request, actor="milestone"
        )
        return {"run": order.work_order_id, "state": order.status.value, "deduplicated": False}


def save(root, *, identity, expected, title, owner, spec, link, runs, confirmed, shared=False):
    if confirmed is not True:
        raise ValueError("Confirm the reviewed milestone")
    if identity and (not isinstance(identity, str) or not MILESTONE.fullmatch(identity)):
        raise ValueError("Choose a valid milestone id")
    if type(shared) is not bool:
        raise ValueError("Choose whether to share milestone progress")
    if (
        not isinstance(runs, list)
        or len(runs) > MAX_LINKS
        or any(
            not isinstance(reference, str) or not reference or len(reference) > 128
            for reference in runs
        )
    ):
        raise ValueError("Choose up to 20 WorkOrders from this project")
    title = _bounded(title, "milestone title", 120, required=True)
    owner = _bounded(owner, "owner", 120)
    spec = _bounded(spec, "specification", 4000, required=True)
    link = _bounded(link, "issue URL", 500)
    if link and not _https(link):
        raise ValueError("Enter an HTTPS issue or specification URL without embedded credentials")
    refs = list(dict.fromkeys(runs))
    fields = {
        "title": title,
        "owner": owner,
        "spec": spec,
        "link": link,
        "runs": refs,
        "shared": shared,
    }
    root = Path(root).resolve()
    with ownership(root):
        path, catalog = _catalog(root)
        current = next((row for row in catalog["items"] if row["id"] == identity), None)
        if current:
            current_digest = digest(canonical(current))
            if all(current.get(key, False) == value for key, value in fields.items()):
                return {**current, "digest": current_digest}
            if current_digest != expected:
                raise ValueError("The milestone changed. Refresh it before saving.")
        elif expected:
            raise ValueError("The milestone changed. Refresh it before saving.")
        elif len(catalog["items"]) >= MAX_MILESTONES:
            raise ValueError("This project has reached its milestone limit")
        store = factory_store(root, read_only=True)
        for reference in refs:
            try:
                order = _order(store, reference, root)
            except (KeyError, ValueError) as exc:
                raise ValueError("Choose a Factory WorkOrder from this project") from exc
            if order.work_order_id != reference:
                raise ValueError("Use the full WorkOrder id")
        row = {
            "id": identity or "milestone_" + uuid4().hex,
            **fields,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        catalog["items"] = [row, *[item for item in catalog["items"] if item["id"] != identity]]
        data = canonical(catalog).encode()
        if len(data) > MAX_CATALOG_BYTES:
            raise ValueError("The milestone catalog has reached its storage limit")
        write(path, data)
        return {**row, "digest": digest(canonical(row))}


def status_update(root, identity, *, include_title=True):
    milestone = next((row for row in list_milestones(root)["items"] if row["id"] == identity), None)
    if milestone is None:
        raise ValueError("Choose a milestone in this project")
    # Copyable receipt summary excludes goals, specification text, and check output.
    lines = [
        f"{milestone['title']} · Factory status" if include_title else "SuperQode Factory status"
    ]
    for run in milestone["work_orders"]:
        lines.append(f"- {run['id']} · {run['state'].replace('_', ' ')}")
        if run.get("pr_url"):
            lines.append(f"  Pull request {run['pr_url']}")
        if run.get("pr_checked_at"):
            lines.append(f"  PR status checked {run['pr_checked_at']}")
        if run.get("commit"):
            lines.append(f"  Delivery commit {run['commit']}")
        if run.get("delivery_receipt"):
            lines.append(f"  Delivery receipt {run['delivery_receipt']}")
        if run.get("verification_digest"):
            lines.append(
                f"  Verification {run['verification_state']} · {run['verification_receipt']} · {run['verification_digest']}"
            )
        if run.get("candidate_digest"):
            lines.append(f"  Verified candidate {run['candidate_digest']}")
    return {"text": "\n".join(lines)}


def refresh_pr(root, identity, reference, *, expected_delivery, confirmed):
    """Read the recorded GitHub PR explicitly and bind the observation to its delivery."""
    if confirmed is not True or not expected_delivery:
        raise ValueError("Confirm a refresh for this recorded pull request")
    root = Path(root).resolve()
    _, catalog = _catalog(root)
    milestone = next((row for row in catalog["items"] if row["id"] == identity), None)
    order = _linked_run(root, milestone, reference)
    row = _row(root, order, "")
    if row["delivery_receipt"] != expected_delivery:
        raise ValueError("The delivery changed. Refresh the milestone first.")
    match = GITHUB_PR.fullmatch(row["pr_url"])
    if not match or not COMMIT.fullmatch(row["commit"]):
        raise ValueError("This delivery needs a recorded GitHub PR and commit")
    owner, repository, number = match.groups()
    checked_at = datetime.now(timezone.utc).isoformat()
    try:
        result = subprocess.run(
            [
                "gh",
                "pr",
                "view",
                number,
                "--repo",
                f"github.com/{owner}/{repository}",
                "--json",
                "url,state,isDraft,headRefOid",
            ],
            cwd=root,
            env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"},
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        observed = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Could not read this PR using the local GitHub CLI") from exc
    states = {
        "OPEN": "pull_request_open",
        "MERGED": "pull_request_merged",
        "CLOSED": "pull_request_closed",
    }
    if (
        not isinstance(observed, dict)
        or str(observed.get("url", "")).lower() != row["pr_url"].lower()
        or observed.get("state") not in states
        or type(observed.get("isDraft")) is not bool
        or not COMMIT.fullmatch(str(observed.get("headRefOid", "")))
    ):
        raise ValueError("GitHub returned incomplete status for this pull request")
    state = states[observed["state"]]
    if observed["headRefOid"] != row["commit"]:
        state = "pull_request_head_changed"
    elif state == "pull_request_open" and observed["isDraft"]:
        state = "pull_request_draft"
    with ownership(root):
        current = _row(root, _order(factory_store(root, read_only=True), reference, root), "")
        if current["delivery_receipt"] != expected_delivery:
            raise ValueError("The delivery changed while checking the PR. Refresh the milestone.")
        checked = {
            "delivery": expected_delivery,
            "state": state,
            "checked_at": checked_at,
        }
        if current["pr_checked_at"] > checked_at:
            return {
                "delivery": expected_delivery,
                "state": current["state"],
                "checked_at": current["pr_checked_at"],
            }
        write(_pr_status_path(root, reference), canonical(checked))
    return checked


def _linked_run(root, milestone, reference):
    if milestone is None or not isinstance(reference, str):
        raise ValueError("Choose a WorkOrder linked to this milestone")
    try:
        order = _order(factory_store(root, read_only=True), reference, root)
    except KeyError as exc:
        raise ValueError("Choose a WorkOrder linked to this milestone") from exc
    if order.work_order_id != reference or (
        reference not in milestone["runs"]
        and (order.metadata.get("factory_milestone") or {}).get("id") != milestone["id"]
    ):
        raise ValueError("Choose a WorkOrder linked to this milestone")
    return order
