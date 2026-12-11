"""Conformance level checks for an Agent Quality Record.

Mirrors `conformance/check.py` in the SuperGauge repository. Kept here so
`sq gauge gate` can decide in CI without a second dependency, and so a record
SuperQode emits is checked by the same rules a third party would apply.
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path
import re
from typing import Any

from .app_verification import JUDGED_MEASURES, profile_failures

LEVELS = ("L1", "L2", "L3", "L4")
DIGEST = re.compile(r"^sha256:[a-f0-9]{64}$")
SIGNATURE_PATTERN = re.compile(r"^[a-z0-9-]+:.+$")
_registry = json.loads((Path(__file__).parent / "schema/measure-registry.json").read_text())
MODEL_GRADED = JUDGED_MEASURES | frozenset(
    key for key, value in _registry.items() if value == "judged"
)
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "agent-quality-record.schema.json"


@lru_cache(maxsize=1)
def _schema_validator():
    if not SCHEMA_PATH.is_file():
        return None
    try:
        import jsonschema
    except ImportError:
        return None
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


REQUIRED_BLOCKS = (
    "supergauge",
    "record_id",
    "emitted_at",
    "profile",
    "subject",
    "task_set",
    "measures",
    "gates",
    "assurance",
    "decision",
)


def _l1(record: dict[str, Any]) -> list[str]:
    if not isinstance(record, dict):
        return ["record must be a mapping"]
    problems: list[str] = []
    validator = _schema_validator()
    if validator is not None:
        for error in sorted(validator.iter_errors(record), key=str):
            path = "/".join(str(p) for p in error.absolute_path) or "(root)"
            problems.append(f"{path}: {error.message}")
    else:
        problems.extend(f"missing required block: {k}" for k in REQUIRED_BLOCKS if k not in record)

    for str_key in ("supergauge", "record_id", "emitted_at"):
        if str_key in record and (
            not isinstance(record.get(str_key), str) or not str(record.get(str_key)).strip()
        ):
            msg = f"{str_key} must be a non-empty string"
            if msg not in problems:
                problems.append(msg)

    for dict_key in ("profile", "subject", "task_set", "assurance", "decision"):
        if dict_key in record and not isinstance(record.get(dict_key), dict):
            msg = f"{dict_key} must be an object"
            if msg not in problems:
                problems.append(msg)
    for list_key in ("measures", "gates"):
        if list_key in record and not isinstance(record.get(list_key), list):
            msg = f"{list_key} must be a list"
            if msg not in problems:
                problems.append(msg)

    subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
    task_set = record.get("task_set") if isinstance(record.get("task_set"), dict) else {}
    measures = record.get("measures") if isinstance(record.get("measures"), list) else []
    gates = record.get("gates") if isinstance(record.get("gates"), list) else []
    profile = record.get("profile") if isinstance(record.get("profile"), dict) else {}
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}

    for label, value in (
        ("subject.harness_digest", subject.get("harness_digest")),
        ("task_set.manifest_digest", task_set.get("manifest_digest")),
    ):
        if not value or not DIGEST.match(str(value)):
            problems.append(f"{label} is not a full sha256 digest")

    factory_meta = subject.get("factory")
    if isinstance(factory_meta, dict) and factory_meta.get("blueprint_digest") is not None:
        if not DIGEST.match(str(factory_meta.get("blueprint_digest"))):
            problems.append("subject.factory.blueprint_digest is not a full sha256 digest")
    candidate = subject.get("candidate")
    if isinstance(candidate, dict) and candidate.get("digest") is not None:
        if not DIGEST.match(str(candidate.get("digest"))):
            problems.append("subject.candidate.digest is not a full sha256 digest")

    authority = subject.get("authority") if isinstance(subject.get("authority"), dict) else {}
    if not authority:
        problems.append("subject.authority is empty; the record cannot say what the agent could do")
    else:
        if not authority.get("grant_digest") and not authority.get("acs_policy_version"):
            problems.append("subject.authority requires grant_digest or acs_policy_version")

    for measure in measures:
        if isinstance(measure, dict):
            val = measure.get("value")
            if not isinstance(val, (int, float, bool)):
                problems.append(f"measure {measure.get('id')} value must be numeric or boolean")

    if not isinstance(profile.get("id"), str) or not str(profile.get("id")).strip():
        problems.append("profile.id is unset")
    tier = profile.get("tier")
    if tier not in {"T0", "T1", "T2"}:
        problems.append("profile.tier must be T0, T1 or T2")
    if not profile.get("version"):
        problems.append("profile.version is unset, so the governing rules are unpinned")

    if decision.get("signature") is not None:
        sig = decision.get("signature")
        if not isinstance(sig, str) or not SIGNATURE_PATTERN.match(sig.strip()):
            problems.append("decision.signature must use '<algorithm>:<encoded>' format")
    if decision.get("rolls_back_to") is not None:
        if not DIGEST.match(str(decision.get("rolls_back_to"))):
            problems.append("decision.rolls_back_to is not a full sha256 digest")

    # SPEC 4.1. The published schema encodes these, so a record breaking one is
    # malformed and never reaches L1.
    if decision.get("verdict") == "ship":
        failed = [
            str(g.get("id")) for g in gates if isinstance(g, dict) and g.get("result") != "pass"
        ]
        if failed:
            problems.append(f"ship verdict with failing gates: {', '.join(failed)}")
        if not task_set.get("sealed"):
            problems.append("ship verdict over an unsealed held-out split")

    # SPEC 4.4. Tier T2 records a decision, not only an approval.
    if tier == "T2":
        for required in ("question", "options", "rationale", "signature"):
            if not decision.get(required):
                problems.append(f"tier T2 requires decision.{required}")

    return problems


def _l2(record: dict[str, Any]) -> list[str]:
    if not isinstance(record, dict):
        return ["record must be a mapping"]
    problems: list[str] = []
    task_set = record.get("task_set") if isinstance(record.get("task_set"), dict) else {}
    gates = (
        [g for g in (record.get("gates") or []) if isinstance(g, dict)]
        if isinstance(record.get("gates"), list)
        else []
    )
    measures = (
        [m for m in (record.get("measures") or []) if isinstance(m, dict)]
        if isinstance(record.get("measures"), list)
        else []
    )
    reported = {m.get("id") for m in measures if isinstance(m.get("id"), str)}

    if not gates:
        problems.append("no gates recorded")
    for gate in gates:
        gid = gate.get("id")
        if isinstance(gid, str) and gid in MODEL_GRADED:
            problems.append(f"gate {gid} is model-graded and cannot back a gate")
        if gate.get("floor") is not None and (not isinstance(gid, str) or gid not in reported):
            problems.append(f"gate {gid} sets a floor but no such measure is reported")

    if not task_set.get("sealed"):
        problems.append("held-out split is not sealed")
    if not task_set.get("held_out"):
        problems.append("no held-out split recorded")
    if not task_set.get("canary_ids"):
        problems.append("no contamination probes recorded")

    problems.extend(gate_floor_failures(record))
    problems.extend(integrity_failures(record))
    problems.extend(profile_failures(record))
    return problems


def integrity_failures(record: dict[str, Any]) -> list[str]:
    """Enforce RFC 0005 deterministic test-integrity ship blockers."""
    if not isinstance(record, dict):
        return []
    failures: list[str] = []
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    verdict = decision.get("verdict")
    assurance = record.get("assurance") if isinstance(record.get("assurance"), dict) else {}
    integrity = assurance.get("integrity") if isinstance(assurance.get("integrity"), dict) else {}
    if integrity:
        canaries = integrity.get("canaries") if isinstance(integrity.get("canaries"), list) else []
        mismatched = [
            str(c.get("id") or "canary")
            for c in canaries
            if isinstance(c, dict) and c.get("expected") != c.get("observed")
        ]
        if mismatched and verdict == "ship":
            failures.append(f"ship verdict with integrity canary mismatch: {', '.join(mismatched)}")
        if integrity.get("mechanical_override") is True and verdict == "ship":
            failures.append(
                "ship verdict forbidden when assurance.integrity.mechanical_override is true"
            )
        if integrity.get("metric_custody") == "agent-writable" and verdict == "ship":
            failures.append(
                "ship verdict forbidden when assurance.integrity.metric_custody is agent-writable"
            )

    judges = decision.get("advisory_judges")
    if isinstance(judges, list):
        for judge in judges:
            if not isinstance(judge, dict):
                continue
            jv = str(judge.get("verdict") or "").strip().lower()
            if jv not in {"hold", "reject", "no_objection"}:
                failures.append(
                    f"advisory judge {judge.get('id')} has invalid verdict {jv!r}; judges may never approve"
                )
            elif jv in {"hold", "reject"} and verdict == "ship":
                failures.append(f"ship verdict contradicts advisory judge {judge.get('id')} ({jv})")

    return failures


def _l3(record: dict[str, Any]) -> list[str]:
    if not isinstance(record, dict):
        return ["record must be a mapping"]
    problems: list[str] = []
    measures = (
        [m for m in (record.get("measures") or []) if isinstance(m, dict)]
        if isinstance(record.get("measures"), list)
        else []
    )
    assurance = record.get("assurance") if isinstance(record.get("assurance"), dict) else {}
    by_id = {m["id"]: m for m in measures if isinstance(m.get("id"), str)}

    pass_hat_k = by_id.get("reliability.pass_hat_k")
    if pass_hat_k is None:
        problems.append("reliability.pass_hat_k not reported")
    else:
        raw_k = pass_hat_k.get("k")
        if raw_k is None:
            problems.append("reliability.pass_hat_k reported without k")
        elif isinstance(raw_k, bool) or not isinstance(raw_k, int):
            problems.append("reliability.pass_hat_k.k must be an integer of at least 2")
        elif raw_k < 2:
            problems.append("reliability.pass_hat_k requires k of at least 2")

    if not assurance.get("evaluator_independent"):
        problems.append("assurance.evaluator_independent is not asserted")

    integrity = assurance.get("integrity") or {}
    if isinstance(integrity, dict) and integrity.get("metric_custody") == "agent-writable":
        problems.append("assurance.integrity.metric_custody cannot be agent-writable at L3")

    if any(isinstance(m.get("id"), str) and m.get("id") in MODEL_GRADED for m in measures):
        judge = assurance.get("judge")
        if not isinstance(judge, dict) or not judge:
            problems.append("model-graded measures reported without a judge record")
        else:
            if not judge.get("id") or not judge.get("model"):
                problems.append("judge record does not pin an id and a model")
            if judge.get("human_agreement_kappa") is None:
                problems.append("judge record carries no human agreement statistic")

    return problems


def _l4(record: dict[str, Any]) -> list[str]:
    if not isinstance(record, dict):
        return ["record must be a mapping"]
    problems: list[str] = []
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    assurance = record.get("assurance") if isinstance(record.get("assurance"), dict) else {}
    evidence = assurance.get("evidence") if isinstance(assurance.get("evidence"), dict) else {}

    sig = decision.get("signature")
    if not sig:
        problems.append("record is unsigned")
    elif not isinstance(sig, str) or not SIGNATURE_PATTERN.match(sig.strip()):
        problems.append("decision.signature must use '<algorithm>:<encoded>' format")
    rollback = decision.get("rolls_back_to")
    if not rollback:
        problems.append("no rollback target recorded")
    elif not DIGEST.match(str(rollback)):
        problems.append("decision.rolls_back_to is not a full sha256 digest")
    if not evidence.get("ledger"):
        problems.append("no ledger referenced")
    if not evidence.get("replayable"):
        problems.append("evidence is not marked replayable")
    if not evidence.get("events"):
        problems.append("ledger referenced without an event count")

    return problems


def check_levels(record: dict[str, Any]) -> dict[str, list[str]]:
    """Return the failures at each level. An empty list means the level is met."""
    return {"L1": _l1(record), "L2": _l2(record), "L3": _l3(record), "L4": _l4(record)}


def highest_level(record: dict[str, Any]) -> str | None:
    """The highest cumulative level met, or None."""
    failures = check_levels(record)
    reached: str | None = None
    for level in LEVELS:
        if failures[level]:
            break
        reached = level
    return reached


def gate_floor_failures(record: dict[str, Any]) -> list[str]:
    """Compare recorded minimum floors with their matching measures."""
    if not isinstance(record, dict):
        return []
    failures = []
    gates = (
        [g for g in (record.get("gates") or []) if isinstance(g, dict)]
        if isinstance(record.get("gates"), list)
        else []
    )
    measures = (
        [m for m in (record.get("measures") or []) if isinstance(m, dict)]
        if isinstance(record.get("measures"), list)
        else []
    )
    for gate in gates:
        floor = gate.get("floor")
        if floor is None:
            continue
        gid = gate.get("id")
        matches = [
            m
            for m in measures
            if m.get("id") == gid and (gate.get("split") is None or m.get("split") == gate["split"])
        ]
        if len(matches) != 1:
            failures.append(f"gate {gid} requires one matching measure for its floor")
            continue
        value = matches[0].get("value")
        if any(
            isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n)
            for n in (floor, value)
        ):
            failures.append(f"gate {gid} requires finite numeric floor and value")
        elif gate.get("result") == "pass" and value < floor:
            failures.append(f"gate {gid} reports pass below its floor")
    return failures


def release_failures(record: dict[str, Any]) -> list[str]:
    """Check recorded release approval after conformance validation."""
    if not isinstance(record, dict):
        return ["record must be a mapping"]
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    failures = []
    if decision.get("verdict") != "ship":
        failures.append("release requires decision.verdict: ship")
    actor = decision.get("actor")
    if not isinstance(actor, str) or not actor.strip() or actor.strip().lower() == "unknown":
        failures.append("release requires a named decision.actor")
    gates = (
        [g for g in (record.get("gates") or []) if isinstance(g, dict)]
        if isinstance(record.get("gates"), list)
        else []
    )
    if not gates or any(g.get("result") != "pass" for g in gates):
        failures.append("release requires passing deterministic gates")
    failures.extend(integrity_failures(record))
    return failures
