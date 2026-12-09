"""Small, explicit cohorts on approved immutable Factory snapshots."""

from dataclasses import replace
import json
from pathlib import Path
import re
import time

from . import improvement
from .compiler import _compile_factory, materialize_snapshot, repository_revision
from .definition import FactoryDefinition, load_factory, project_path, read_mapping
from .operations import ownership, write
from .rollout_scorecard import compare as scorecard
from .runtime import admit_factory, factory_store
from .snapshot import FactorySnapshot, canonical, digest, resolve_factory
from .supertrace import _identity
from .supertrace_learning import FAILURES

PREFIX = ".superqode/supertrace/rollouts"
FORM = "superqode.supertrace-rollout/1"


def _file(root, identity, name="plan.json"):
    if not isinstance(identity, str) or not re.fullmatch(r"rollout_[0-9a-f]{24}", identity):
        raise ValueError("Choose a SuperTrace rollout")
    return project_path(Path(root).resolve(), f"{PREFIX}/{identity}/{name}")


def _read(root, identity):
    value = json.loads(improvement._read(_file(root, identity), 100_000))
    token = value.pop("digest", "")
    if (
        value.get("format") != FORM
        or value.get("id") != identity
        or value.get("project") != str(Path(root).resolve())
        or digest(canonical(value)) != token
    ):
        raise ValueError("The rollout contract changed")
    return {**value, "digest": token}


def _frozen(root, rollout, cohort):
    snapshot = FactorySnapshot.from_dict(
        json.loads(improvement._read(_file(root, rollout["id"], f"{cohort}.json"), 8_000_000))
    )
    if snapshot.digest != rollout[f"{cohort}_snapshot"]:
        raise ValueError("The approved rollout snapshot changed")
    return snapshot


def _target_stages(snapshot, plan, source):
    stages = {
        stage["id"]: stage["harness"]
        for stage in snapshot.payload["definition"]["orchestration"]["stages"]
    }
    targets = [stage for stage, binding in stages.items() if binding == plan["binding"]]
    if stage := plan.get("stage"):
        if stage not in targets:
            raise ValueError("The selected rollout stage does not use the approved binding")
        return [stage]
    if source and not source.get("kind") and source.get("stage") in targets:
        return [source["stage"]]
    if not targets:
        raise ValueError("The candidate workflow has no stage using the approved binding")
    return targets


def _monitored_stages(root, rollout):
    snapshot = _frozen(root, rollout, "candidate")
    declared = {stage["id"] for stage in snapshot.payload["definition"]["orchestration"]["stages"]}
    if "target_stages" in rollout:
        stages = rollout["target_stages"]
    elif source := rollout.get("source_case"):
        from .supertrace_learning import load

        # Recover the intended target of older rollouts, which saved the source
        # timeline label in the stage field for coding sessions and imports.
        plan, _ = improvement.load(root, rollout["plan"])
        if plan.get("source_case") != source:
            raise ValueError("The reviewed rollout source changed")
        stages = _target_stages(
            snapshot, plan, load(root, source["id"], source["digest"])["source"]
        )
    else:
        stages = [rollout["stage"]] if rollout.get("stage") else sorted(declared)
    if not stages or any(stage not in declared for stage in stages):
        raise ValueError("The monitored rollout stages could not be verified")
    return stages


def prepare(root, *, plan_id, candidate, receipt, cap, failure_limit, confirmed):
    if confirmed is not True:
        raise ValueError("Review and approve this scoped rollout")
    if (
        type(cap) is not int
        or not 1 <= cap <= 10
        or type(failure_limit) is not int
        or not 1 <= failure_limit <= cap
    ):
        raise ValueError("Choose 1 to 10 candidate runs and a failure threshold within that cap")
    root = Path(root).resolve()
    identity = "rollout_" + _identity(plan_id, candidate, receipt, cap, failure_limit, length=24)
    with ownership(root):
        path = _file(root, identity)
        if path.exists():
            return inspect(root, identity)
        plan, baseline = improvement.load(root, plan_id, fresh=True)
        source = plan.get("source_case")
        # Adoption rechecks the sealed report, suite, candidate audit and budget evidence.
        proposed = improvement.adoption(root, plan_id, candidate, receipt)
        definition = load_factory(root=root)
        snapshot = resolve_factory(
            FactoryDefinition(root, definition.path, read_mapping(proposed["yaml"])),
            source_text=proposed["yaml"],
        )
        if snapshot.digest != proposed["snapshot_digest"]:
            raise ValueError("Candidate sources changed during rollout preparation")
        case_source = None
        if source:
            from .supertrace_learning import load

            case_source = load(root, source["id"], source["digest"])["source"]
        value = {
            "format": FORM,
            "id": identity,
            "project": str(root),
            "created_at": time.time(),
            "plan": plan_id,
            "candidate": candidate,
            "comparison_digest": receipt,
            "revision": plan["revision"],
            "baseline_snapshot": baseline.digest,
            "candidate_snapshot": snapshot.digest,
            "cap": cap,
            "failure_limit": failure_limit,
            "target_stages": _target_stages(snapshot, plan, case_source),
            "source_case": source,
        }
        for name, frozen in (("baseline", baseline), ("candidate", snapshot)):
            improvement._write(_file(root, identity, f"{name}.json"), canonical(frozen.to_dict()))
        value["digest"] = digest(canonical(value))
        improvement._write(path, canonical(value))
    return inspect(root, identity)


def _requests(root, identity):
    path = _file(root, identity, "requests.json")
    return json.loads(improvement._read(path, 200_000)) if path.exists() else {}


def _state(root, rollout, requests):
    store = factory_store(root, read_only=True)
    records = []
    observations = []
    failures = 0
    protected_failure = False
    try:
        stages = _monitored_stages(root, rollout)
    except (OSError, ValueError, KeyError, TypeError):
        stages = []
    for request, reservation in requests.items():
        cohort = reservation["cohort"]
        order = store.find_submission(request) if store.path.is_file() else None
        record = {
            "cohort": cohort,
            "run": order.work_order_id if order else "",
            "status": "reserved",
        }
        if order:
            record["status"] = order.status.value
            target_tasks = {
                task.task_id for task in order.tasks if task.metadata.get("factory_stage") in stages
            }
            target_failure = any(
                event.task_id in target_tasks and event.type in FAILURES
                for event in store.events(order.work_order_id)
            )
            failed_verification = any(
                proof.kind == "factory_quality_record"
                and proof.metadata.get("verdict") in {"hold", "reject"}
                for proof in order.artifacts
            )
            failed_monitor = any(
                proof.kind == "factory_monitor_receipt" and proof.metadata.get("passed") is False
                for proof in order.artifacts
            )
            record.update(
                target_failure=target_failure,
                verification_hold=failed_verification,
                monitor_failed=failed_monitor,
            )
            if cohort == "candidate":
                failures += int(target_failure)
                protected_failure |= failed_verification or failed_monitor
            observations.append((cohort, reservation.get("goal_digest"), order, record))
        records.append(record)
    rollback_path = _file(root, rollout["id"], "rollback.json")
    reason = ""
    if rollback_path.exists():
        reason = json.loads(improvement._read(rollback_path, 4096))["reason"]
    elif source := rollout.get("source_case"):
        from .supertrace_learning import load

        try:
            if load(root, source["id"], source["digest"]).get("withdrawn"):
                reason = "The reviewed source case was withdrawn"
        except (OSError, ValueError):
            reason = "The reviewed source case could not be verified"
    if not reason and protected_failure:
        reason = "A candidate run has a verification hold or failed monitor check"
    if not reason and not stages:
        reason = "The monitored rollout stages could not be verified"
    if not reason and failures >= rollout["failure_limit"]:
        reason = "Candidate stage failure limit reached"
    used = sum(row["cohort"] == "candidate" for row in records)
    if reason:
        state = "rolled_back"
    elif used >= rollout["cap"]:
        state = "cap_reached"
    else:
        state = "observing"
    return {
        **rollout,
        "target_stages": stages,
        "state": state,
        "reason": reason,
        "candidate_runs": used,
        "candidate_failures": failures,
        "runs": records,
        "scorecard": scorecard(observations),
    }


def inspect(root, identity):
    return _state(root, _read(root, identity), _requests(root, identity))


def list_rollouts(root, plan_id):
    root = Path(root).resolve()
    base = project_path(root, PREFIX)
    rows = []
    for folder in sorted(base.glob("rollout_*"), key=lambda p: p.stat().st_mtime, reverse=True)[
        :100
    ]:
        if not (folder / "plan.json").is_file():
            continue
        rollout = _read(root, folder.name)
        if rollout["plan"] == plan_id:
            rows.append(_state(root, rollout, _requests(root, folder.name)))
    return {"items": rows}


def admit(root, identity, *, goal, request_id, cohort, confirmed):
    if confirmed is not True or cohort not in {"baseline", "candidate"}:
        raise ValueError("Confirm a baseline or candidate WorkOrder in this cohort")
    if not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,80}", request_id):
        raise ValueError("Choose a stable rollout request identity")
    if not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 4000:
        raise ValueError("Enter a WorkOrder task")
    root = Path(root).resolve()
    request_id = identity + "-" + request_id
    with ownership(root):
        rollout = _read(root, identity)
        requests = _requests(root, identity)
        store = factory_store(root)
        if request_id in requests:
            if requests[request_id] != {"cohort": cohort, "goal_digest": digest(goal.strip())}:
                raise ValueError("This rollout request already binds another task or cohort")
            if old := store.find_submission(request_id):
                if old.goal != goal.strip():
                    raise ValueError("This rollout request already binds another task")
                return {"run": old.work_order_id, "cohort": cohort, "status": old.status.value}
        state = _state(root, rollout, requests)
        if cohort == "candidate" and state["state"] == "rolled_back":
            raise ValueError("Candidate rollout is on hold. Choose the pinned baseline.")
        if request_id not in requests and (
            len(requests) >= 2 * rollout["cap"]
            or sum(value["cohort"] == cohort for value in requests.values()) >= rollout["cap"]
        ):
            raise ValueError("This cohort has reached its WorkOrder cap")
        if repository_revision(root) != rollout["revision"]:
            raise ValueError("Application revision changed. Prepare a new scoped rollout.")
        snapshot = _frozen(root, rollout, cohort)
        plan = _compile_factory(snapshot, root=root, goal=goal, revision=rollout["revision"])
        materialize_snapshot(plan)
        # Reserve a bounded slot before durable WorkOrder admission. A retry
        # finds the same submission or uses the same reserved slot.
        requests[request_id] = {"cohort": cohort, "goal_digest": digest(goal.strip())}
        write(_file(root, identity, "requests.json"), canonical(requests))
        tagged = replace(
            plan.work_order,
            metadata={
                **plan.work_order.metadata,
                "supertrace_rollout": {"id": identity, "cohort": cohort},
            },
        )
        order = admit_factory(
            replace(plan, work_order=tagged), request_id=request_id, actor="supertrace"
        )
        return {"run": order.work_order_id, "cohort": cohort, "status": order.status.value}


def rollback(root, identity, *, reason, confirmed):
    if confirmed is not True or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 1000:
        raise ValueError("Confirm rollback and record its reason")
    with ownership(root):
        _read(root, identity)
        path = _file(root, identity, "rollback.json")
        if not path.exists():
            improvement._write(path, canonical({"reason": reason.strip(), "at": time.time()}))
    return inspect(root, identity)
