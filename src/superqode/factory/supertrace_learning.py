"""Reviewable regression and benchmark evidence for Factory improvement."""

import json
from pathlib import Path
import re
import time

from .definition import project_path
from .runtime import _pinned_plan, factory_store
from .snapshot import canonical, digest
from .supertrace import _identity, _order

PREFIX = ".superqode/supertrace/cases"
FAILURES = {"task.failed", "task.blocked", "task.retry_scheduled"}
KINDS = {"regression", "benchmark"}
OPTIMIZABLE = {"application_defect", "model_protocol"}
CATEGORIES = OPTIMIZABLE | {"authentication", "infrastructure", "policy", "evaluator"}
TRACE_SOURCES = {"coding_session": "Coding session", "imported_trace": "Imported trace"}


def _source(root, reference, task_id, kind, event_id):
    store = factory_store(root, read_only=True)
    order = _order(store, reference, root)
    plan = _pinned_plan(order)
    task = next((task for task in order.tasks if task.task_id == task_id), None)
    if task is None:
        raise ValueError("Choose a stage from this WorkOrder")
    stage = task.metadata.get("factory_stage") or task_id
    declared = plan.snapshot.payload["definition"]["orchestration"]["stages"]
    binding = next((row["harness"] for row in declared if row["id"] == stage), "")
    if not binding:
        raise ValueError("Choose a stage with a pinned Factory harness")
    eligible = FAILURES if kind == "regression" else FAILURES | {"task.completed"}
    event = next(
        (
            item
            for item in reversed(store.events(order.work_order_id))
            if item.task_id == task_id
            and item.type in eligible
            and (not event_id or item.event_id == event_id)
        ),
        None,
    )
    if event is None:
        raise ValueError("Choose a stage with a recorded outcome for this case")
    return order, plan, stage, binding, event


def draft(root, reference, *, task_id, kind, expected, category="", event_id=""):
    if kind not in KINDS:
        raise ValueError("Choose a regression or benchmark case")
    if not isinstance(expected, str) or not 1 <= len(expected.strip()) <= 2000:
        raise ValueError("Describe the expected outcome in 1 to 2000 characters")
    if kind == "regression" and category not in CATEGORIES:
        raise ValueError("Classify the observed failure before saving a regression case")
    category = category if kind == "regression" else "benchmark"
    order, plan, stage, binding, event = _source(root, reference, task_id, kind, event_id)
    candidate = next(
        (item for item in reversed(order.artifacts) if item.kind == "integration_candidate"), None
    )
    contract = plan.snapshot.payload["definition"]["orchestration"]["stages"]
    contract = next(row for row in contract if row["id"] == stage)
    # Carry structural references. Prompts, source text, tool data and protected
    # check definitions are authored separately in the disposable evaluation suite.
    source = {
        "run": order.work_order_id,
        "task": task_id,
        "stage": stage,
        "event": event.event_id,
        "outcome": event.type,
        "binding": binding,
        "revision": order.metadata["factory"]["repository_commit"],
        "factory_digest": plan.snapshot.digest,
        "candidate": candidate.artifact_id if candidate else None,
        "candidate_digest": candidate.digest if candidate else None,
        "declared_output_keys": sorted(contract.get("outputs", {})),
    }
    siblings = []
    for other in factory_store(root, read_only=True).list(
        factory_only=True, limit=100, include_artifacts=False
    ):
        if (
            other.work_order_id != order.work_order_id
            and (other.metadata.get("factory") or {}).get("snapshot_digest") == plan.snapshot.digest
            and any(
                t.metadata.get("factory_stage") == stage and t.status.value == "succeeded"
                for t in other.tasks
            )
        ):
            siblings.append(other.work_order_id)
        if len(siblings) == 5:
            break
    value = {
        "format": "superqode.supertrace-case/1",
        "kind": kind,
        "category": category,
        "optimizable": category in OPTIMIZABLE or kind == "benchmark",
        "family": _identity(stage, category, " ".join(expected.casefold().split()), length=24),
        "expected": expected.strip(),
        "source": source,
        "successful_siblings": siblings,
    }
    return _save(root, value)


def draft_trace(root, reference, *, source_kind, outcome, expected, category, confirmed):
    if confirmed is not True:
        raise ValueError("Confirm use of this trace as regression evidence")
    if source_kind not in TRACE_SOURCES or outcome not in {"failed", "regressed"}:
        raise ValueError("Choose a finished trace with a failed outcome")
    if not isinstance(expected, str) or not 1 <= len(expected.strip()) <= 2000:
        raise ValueError("Describe the expected outcome in 1 to 2000 characters")
    if not isinstance(category, str) or category not in CATEGORIES:
        raise ValueError("Classify the observed failure before saving a regression case")
    source = {
        "kind": source_kind,
        "stage": TRACE_SOURCES[source_kind],
        "run": reference,
        "outcome": outcome,
        "event": _identity(source_kind, reference, outcome, length=32),
    }
    return _save(
        root,
        {
            "format": "superqode.supertrace-case/1",
            "kind": "regression",
            "category": category,
            "optimizable": category in OPTIMIZABLE,
            "family": _identity(
                "coding-trace", category, " ".join(expected.casefold().split()), length=24
            ),
            "expected": expected.strip(),
            "source": source,
            "successful_siblings": [],
        },
    )


def _save(root, value):
    identity = "case_" + _identity(
        value["kind"], value["category"], value["source"], value["expected"], length=24
    )
    path = project_path(Path(root).resolve(), f"{PREFIX}/{identity}.json")
    from .improvement import _write

    if path.exists():
        return load(root, identity)
    value["id"] = identity
    value["digest"] = digest(canonical(value))
    _write(path, canonical(value))
    return {**value, "path": path.relative_to(Path(root).resolve()).as_posix()}


def _withdrawal_path(root, identity):
    return project_path(
        Path(root).resolve(), f".superqode/supertrace/case-withdrawals/{identity}.json"
    )


def withdraw(root, identity, *, expected_digest, reason, confirmed):
    if confirmed is not True or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 1000:
        raise ValueError("Confirm withdrawal and record the reason")
    if not expected_digest:
        raise ValueError("Supply the digest of the reviewed case")
    from .improvement import _write
    from .operations import ownership

    with ownership(root):
        case = load(root, identity, expected_digest)
        if not case.get("withdrawn"):
            _write(
                _withdrawal_path(root, identity),
                canonical({"digest": expected_digest, "reason": reason.strip(), "at": time.time()}),
            )
    return load(root, identity, expected_digest)


def load(root, identity, expected_digest=""):
    if not isinstance(identity, str) or not re.fullmatch(r"case_[0-9a-f]{24}", identity):
        raise ValueError("Choose a valid SuperTrace learning case")
    root = Path(root).resolve()
    path = project_path(root, f"{PREFIX}/{identity}.json")
    from .improvement import _read

    value = json.loads(_read(path, 100_000))
    token = value.pop("digest", "")
    if (
        value.get("id") != identity
        or digest(canonical(value)) != token
        or (expected_digest and expected_digest != token)
    ):
        raise ValueError("The SuperTrace learning case changed after review")
    marker = _withdrawal_path(root, identity)
    if marker.is_file():
        withdrawal = json.loads(_read(marker, 4096))
        if withdrawal.get("digest") != token:
            raise ValueError("The withdrawal no longer matches the saved case")
        value.update(withdrawn=True, withdrawal_reason=withdrawal.get("reason", ""))
    return {**value, "digest": token, "path": path.relative_to(root).as_posix()}


def list_cases(root, reference):
    root = Path(root).resolve()
    run = _order(factory_store(root, read_only=True), reference, root)
    return trace_cases(root, run.work_order_id)


def trace_cases(root, reference, source_kind="factory"):
    root = Path(root).resolve()
    base = project_path(root, PREFIX)
    rows = []
    family_runs = {}
    for entry in sorted(base.glob("case_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[
        :200
    ]:
        row = load(root, entry.stem)
        source_run = row["source"]["run"]
        if row.get("family") and not row.get("withdrawn"):
            family_runs.setdefault(row["family"], set()).add(source_run)
        if source_run == reference and row["source"].get("kind", "factory") == source_kind:
            rows.append(row)
    for row in rows:
        row["family_run_count"] = len(family_runs.get(row.get("family"), ()))
    if rows:
        from .improvement import PREFIX as IMPROVEMENTS, _read

        by_id = {row["id"]: row for row in rows}
        experiments = project_path(root, IMPROVEMENTS)
        for folder in sorted(experiments.glob("improve_*"), key=lambda p: p.name)[-100:]:
            path = project_path(root, (folder / "plan.json").relative_to(root).as_posix())
            if not path.is_file():
                continue
            plan = json.loads(_read(path))
            source = plan.get("source_case") or {}
            row = by_id.get(source.get("id"))
            if row and source.get("digest") == row["digest"]:
                row.setdefault("experiments", []).append(
                    {"id": folder.name, "compared": (folder / "comparison/receipt.json").is_file()}
                )
    return {"items": rows}


def review(root, *, identity, expected_digest, suite, case_task, binding=""):
    value = load(root, identity, expected_digest)
    if value.get("withdrawn"):
        raise ValueError("The reviewed SuperTrace case was withdrawn")
    if not value.get("optimizable", value["kind"] == "benchmark"):
        raise ValueError(
            "Only reviewed application defects and model protocol failures can tune this Factory"
        )
    source = value["source"]
    trace_source = source.get("kind") in TRACE_SOURCES
    if trace_source:
        # These sources may live in a desktop database or have been removed.
        # The approved case retains its own structural evidence and digest.
        if not binding:
            raise ValueError("Choose the Factory binding for this trace case")
    else:
        store = factory_store(root, read_only=True)
        order = _order(store, source["run"], root)
        if _pinned_plan(order).snapshot.digest != source["factory_digest"] or not any(
            event.event_id == source["event"] and event.task_id == source["task"]
            for event in store.events(order.work_order_id)
        ):
            raise ValueError("The case's pinned Factory evidence is unavailable")
        if source["candidate"] and not any(
            item.artifact_id == source["candidate"]
            and item.digest == source["candidate_digest"]
            and digest(item.content) == item.digest
            for item in order.artifacts
        ):
            raise ValueError("The case's pinned candidate evidence changed")
        binding = source["binding"]
    if not any(row["id"] == case_task and row["split"] == "held-in" for row in suite["tasks"]):
        raise ValueError("Choose the reviewed held-in suite task that reproduces this case")
    return {
        "id": identity,
        "digest": value["digest"],
        "suite_task": case_task,
        "run": "" if trace_source else source["run"],
        "event": source["event"],
        "binding": binding,
    }


def require_sealed(root, source_case, suite, *, claim=""):
    """Keep overlapping held-out examples sealed across plans for one case family."""
    from contextlib import closing
    import sqlite3

    case = load(root, source_case["id"], source_case["digest"])
    if case.get("withdrawn"):
        raise ValueError("The reviewed SuperTrace case was withdrawn")
    family = case.get("family") or case["id"]
    keys = {
        digest(canonical({k: v for k, v in row.items() if k not in {"id", "split"}}))
        for row in suite["tasks"]
        if row["split"] == "held-out"
    }
    path = project_path(Path(root).resolve(), ".superqode/supertrace/heldout.sqlite3")
    if not claim and not path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
        conn.execute("begin immediate")
        conn.execute("""create table if not exists exposures(
            family text not null, example text not null, plan text not null, opened real not null,
            primary key (family, example)
        )""")
        if any(
            conn.execute(
                "select 1 from exposures where family = ? and example = ?", (family, key)
            ).fetchone()
            for key in keys
        ):
            raise ValueError(
                "A held-out example was already exposed for this case family. Use fresh held-out evidence."
            )
        if claim:
            conn.executemany(
                "insert into exposures values (?, ?, ?, ?)",
                [(family, key, claim, time.time()) for key in sorted(keys)],
            )
