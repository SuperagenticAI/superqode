"""Operator-reviewed guidance pinned to compatible Factory stages at admission."""

from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import re
import time

from .definition import project_path
from .operations import read, write
from .snapshot import canonical, digest
from .supertrace import _identity

PREFIX = ".superqode/supertrace/lessons"
MAX_LESSONS = 100
MAX_STAGE_LESSONS = 3


def _path(root, identity, suffix=""):
    if not isinstance(identity, str) or not re.fullmatch(r"lesson_[0-9a-f]{24}", identity):
        raise ValueError("Choose a valid reviewed Factory lesson")
    return project_path(Path(root).resolve(), f"{PREFIX}/{identity}{suffix}.json")


@contextmanager
def ownership(root):
    from superqode.desktop_service.ownership import Lease

    lease = Lease(project_path(Path(root).resolve(), f"{PREFIX}/writer.lock"))
    try:
        yield
    finally:
        lease.close()


def _load(root, identity, expected=""):
    path = _path(root, identity)
    value = json.loads(read(path, 16_000))
    token = value.pop("digest", None)
    if (
        value.get("id") != identity
        or token != digest(canonical(value))
        or (expected and token != expected)
    ):
        raise ValueError("The reviewed lesson no longer matches its pinned digest")
    return {**value, "digest": token}


def list_lessons(root):
    base = project_path(Path(root).resolve(), PREFIX)
    rows = [
        _load(root, path.stem)
        for path in base.glob("lesson_*.json")
        if not path.name.endswith(".withdrawn.json")
    ]
    rows.sort(key=lambda row: (row["created_at"], row["id"]), reverse=True)
    return {
        "items": [
            {**row, "withdrawn": _path(root, row["id"], ".withdrawn").exists()} for row in rows
        ]
    }


def approve(root, *, finding_id, evidence, text, confirmed):
    from .findings import collect
    from .supertrace_learning import _source
    from .versioning import _safe_text

    if confirmed is not True or not isinstance(text, str) or not 1 <= len(text.strip()) <= 1500:
        raise ValueError("Review and approve 1 to 1500 characters of stage guidance")
    text = text.strip()
    _safe_text("lesson.md", text)
    with ownership(root):
        finding = next((row for row in collect(root)["items"] if row["id"] == finding_id), None)
        if (
            not finding
            or not finding["can_review"]
            or not isinstance(evidence, dict)
            or evidence not in finding["evidence"]
        ):
            raise ValueError("Refresh this finding and review its current evidence")
        order, _, stage, binding, _ = _source(
            root, evidence["run"], evidence["task"], "regression", evidence["event"]
        )
        factory = order.metadata["factory"]["name"]
        identity = "lesson_" + _identity(finding_id, factory, stage, binding, text, length=24)
        path = _path(root, identity)
        if path.exists():
            if _path(root, identity, ".withdrawn").exists():
                raise ValueError(
                    "This guidance was withdrawn. Review revised wording to approve a new lesson."
                )
            return _load(root, identity)
        rows = list_lessons(root)["items"]
        if any(row["finding"] == finding_id and not row["withdrawn"] for row in rows):
            raise ValueError(
                "Withdraw the current lesson for this finding before approving a revision"
            )
        if len(rows) >= MAX_LESSONS:
            raise ValueError("This project has reached its reviewed lesson limit")
        value = {
            "id": identity,
            "finding": finding_id,
            "evidence": finding["evidence"],
            "factory": factory,
            "stage": stage,
            "binding": binding,
            "text": text,
            "created_at": time.time(),
        }
        value["digest"] = digest(canonical(value))
        write(path, canonical(value))
        return value


def withdraw(root, identity, *, expected, confirmed):
    if confirmed is not True or not expected:
        raise ValueError("Review the lesson before withdrawing it")
    with ownership(root):
        value = _load(root, identity, expected)
        marker = _path(root, identity, ".withdrawn")
        if not marker.exists():
            write(marker, canonical({"digest": expected, "at": time.time()}))
    return {**value, "withdrawn": True}


def _scope(plan):
    definition = plan.snapshot.payload["definition"]
    return definition["metadata"]["name"], {
        stage["id"]: stage["harness"]
        for stage in definition["orchestration"]["stages"]
        if not stage.get("human_gate")
    }


def _applies(lesson, scope):
    factory, bindings = scope
    return lesson["factory"] == factory and bindings.get(lesson["stage"]) == lesson["binding"]


def pin(plan):
    root = plan.work_order.repository
    scope = _scope(plan)
    counts = {}
    refs = []
    for row in list_lessons(root)["items"]:
        if row["withdrawn"] or not _applies(row, scope):
            continue
        stage = row["stage"]
        if counts.get(stage, 0) >= MAX_STAGE_LESSONS:
            continue
        refs.append({"id": row["id"], "digest": row["digest"]})
        counts[stage] = counts.get(stage, 0) + 1
    if not refs:
        return plan
    order = replace(plan.work_order, metadata={**plan.work_order.metadata, "factory_lessons": refs})
    return replace(plan, work_order=order)


def resolve_pins(plan, refs, *, active=False):
    if not isinstance(refs, list):
        raise ValueError("Expected pinned Factory lesson references")
    scope = _scope(plan)
    if len(refs) > MAX_STAGE_LESSONS * len(scope[1]):
        raise ValueError("Too many pinned Factory lessons")
    root = plan.work_order.repository
    rows = []
    counts = {}
    seen = set()
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) != {"id", "digest"} or not ref["digest"]:
            raise ValueError("Invalid pinned Factory lesson reference")
        row = _load(root, ref["id"], ref["digest"])
        stage = row["stage"]
        if (
            row["id"] in seen
            or not _applies(row, scope)
            or counts.get(stage, 0) >= MAX_STAGE_LESSONS
        ):
            raise ValueError("A pinned Factory lesson does not match the compiled stage")
        if active and _path(root, row["id"], ".withdrawn").exists():
            raise ValueError("A pinned lesson was withdrawn. Prepare the WorkOrder again.")
        counts[stage] = counts.get(stage, 0) + 1
        seen.add(row["id"])
        rows.append(row)
    return rows


def guidance(order, task):
    refs = order.metadata.get("factory_lessons") or []
    if not refs:
        return []
    # The worker validates these exact references against the compiled plan.
    stage = task.metadata.get("factory_stage")
    rows = [_load(order.repository, ref["id"], ref["digest"]) for ref in refs]
    return [row["text"] for row in rows if row["stage"] == stage]
