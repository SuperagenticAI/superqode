"""Share Factory coordination through the existing scoped companion grants."""

import json
import time

from superqode.factory.runtime import factory_store, validate_factory_order
from superqode.factory.supertrace import _order
from superqode.workorders.models import WorkTaskStatus
from superqode.workorders.store import _gate_assignment


def _members(access, project):
    rows = access.service._all(
        "SELECT id,name,profiles,permissions FROM companion_devices WHERE revoked IS NULL AND expires>?",
        (time.time(),),
    )
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "role": "reviewer" if "approve" in permissions else "viewer",
        }
        for row in rows
        if any(profile["project"] == project for profile in access.profiles(row))
        and "read" in (permissions := set(json.loads(row["permissions"])))
    ]


def inbox(access, project, *, device=None):
    from superqode.factory.milestones import list_milestones

    root = access.service.project(project)
    devices = _members(access, project)
    names = {row["id"]: row["name"] for row in devices}
    eligible = bool(device and "approve" in json.loads(device["permissions"]))
    store = factory_store(root, read_only=True)
    orders = (
        store.list(
            limit=100,
            factory_only=True,
            task_status="waiting_for_human",
            include_artifacts=False,
        )
        if store.path.is_file()
        else []
    )
    gates = []
    for order in orders:
        if order.repository != str(root):
            continue
        for task in order.tasks:
            token = task.metadata.get("gate_digest")
            if (
                task.status != WorkTaskStatus.WAITING
                or not task.metadata.get("human_gate")
                or not token
            ):
                continue
            assigned = _gate_assignment(task, token).get("device", "")
            last = task.metadata.get("gate_last_decision") or {}
            held = last.get("digest") == token and last.get("decision") == "hold"
            gates.append(
                {
                    "id": f"{order.work_order_id}:{task.task_id}",
                    "run": order.work_order_id,
                    "stage": task.task_id,
                    "gate_digest": token,
                    "assignee": assigned,
                    "assignee_name": (names.get(assigned) or "Unavailable reviewer")
                    if assigned
                    else "",
                    "can_decide": eligible and assigned in {"", device["id"]},
                    "state": "held" if held else "waiting",
                }
            )
    history = _decisions(store, root, names, shared=device is not None)
    if device is not None:
        milestones = list_milestones(root, shared_only=True)["items"]
        return {
            "gates": gates,
            "decisions": history,
            "milestones": [
                {
                    "id": row["id"],
                    "title": row["title"],
                    "work_orders": [
                        {
                            key: order.get(key)
                            for key in (
                                "id",
                                "state",
                                "verification_state",
                                "commit",
                                "github_check_url",
                            )
                        }
                        for order in row["work_orders"]
                    ],
                }
                for row in milestones
            ],
        }
    return {"gates": gates, "members": devices, "decisions": history}


def _decisions(store, root, names, *, shared):
    def reviewer(actor):
        if actor.startswith("companion:"):
            return names.get(
                actor.removeprefix("companion:"), "Former reviewer" if shared else actor
            )
        return "Factory host" if shared else actor

    history = []
    if store.path.is_file():
        for order in store.list(limit=12, factory_only=True, include_artifacts=False):
            if order.repository != str(root):
                continue
            history.extend(
                {
                    "id": event.event_id,
                    "run": order.work_order_id,
                    "stage": event.task_id,
                    "decision": event.type.removeprefix("task.gate_"),
                    "reviewer": reviewer(event.actor),
                    "at": event.created_at,
                }
                for event in store.events(
                    order.work_order_id, kinds=("task.gate_approve", "task.gate_hold"), limit=12
                )
            )
    history.sort(key=lambda row: row["at"], reverse=True)
    return history[:20]


def assign(access, project, *, run, stage, gate_digest, expected, reviewer, confirmed):
    if confirmed is not True:
        raise ValueError("Confirm the Factory gate assignment")
    if not all(isinstance(value, str) for value in (run, stage, gate_digest, expected, reviewer)):
        raise ValueError("Choose a project gate and a paired reviewer")
    root = access.service.project(project)
    with access.lock:
        if reviewer and not any(
            row["id"] == reviewer and row["role"] == "reviewer" for row in _members(access, project)
        ):
            raise ValueError("Choose a paired reviewer with approval access to this project")
        store = factory_store(root)
        order = _order(store, run, root)
        validate_factory_order(order, store=store)
        store.assign_factory_gate(
            order.work_order_id,
            stage,
            gate_digest=gate_digest,
            expected=expected,
            reviewer=reviewer,
        )
        return inbox(access, project)


def decide(root, params, *, device=None):
    store = factory_store(root)
    order = _order(store, params["run"], root)
    validate_factory_order(order, store=store)
    actor = ("companion:" + device["id"]) if device else "desktop"
    order = store.decide_gate(
        order.work_order_id,
        params["stage"],
        expected_digest=params["gate_digest"],
        decision=params["decision"],
        actor=actor,
        reason=params.get("reason", ""),
        reviewer_device=device["id"] if device else "",
    )
    return {"id": order.work_order_id, "status": order.status.value}
