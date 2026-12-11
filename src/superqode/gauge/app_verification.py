"""SuperGauge app-verification 0.2 conformance rules (Apache-2.0).
Vendored unchanged by implementations; see RFC 0009.
"""

from __future__ import annotations

import math
import re
from typing import Any

LAYERS = {
    "api": ("verification.api_contracts", "endpoints_checked", ("server_errors",)),
    "contract": (
        "verification.contract_tests",
        "contracts_verified",
        ("breaking_changes",),
    ),
    "browser": (
        "verification.browser_e2e",
        "journeys_total",
        ("page_errors", "console_errors", "failed_requests"),
    ),
    "mobile": ("verification.mobile_e2e", "tests_total", ("crashes",)),
    "accessibility": (
        "verification.accessibility",
        "checks_total",
        ("critical_violations", "unlabeled_interactive_controls"),
    ),
    "performance": ("verification.performance", "checks_total", ("thresholds_failed",)),
    "security": ("verification.security_scan", "checks_total", ("critical_findings",)),
}
JUDGED_MEASURES = frozenset(
    {"answer.grounded", "robustness.multi_turn", "assurance.quorum_review"}
)
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


def _integer(value: Any) -> bool:
    return (
        type(value) is int
        or type(value) is float
        and math.isfinite(value)
        and value.is_integer()
    )


def _digest(value: Any) -> bool:
    return isinstance(value, str) and bool(DIGEST.fullmatch(value))


def profile_failures(record: dict[str, Any]) -> list[str]:
    """Validate recorded coverage; does not authenticate or replay evidence."""
    profile = record.get("profile")
    if not isinstance(profile, dict) or profile.get("id") != "sg/app-verification":
        return []
    failures: list[str] = []
    if profile.get("version") != "0.2":
        return ["app-verification requires profile version 0.2 for checked coverage"]
    policy = record.get("verification")
    if not isinstance(policy, dict):
        return ["app-verification requires a verification policy binding"]
    required = policy.get("required_layers")
    omitted = policy.get("omitted_layers")
    if (
        not isinstance(required, list)
        or not required
        or any(not isinstance(x, str) or x not in LAYERS for x in required)
    ):
        return ["verification.required_layers must name at least one supported layer"]
    if len(set(required)) != len(required):
        failures.append("verification.required_layers contains duplicates")
    if not isinstance(omitted, dict):
        omitted = {}
        failures.append("verification.omitted_layers must record omitted coverage")
    if set(required) & set(omitted) or set(required) | set(omitted) != set(LAYERS):
        failures.append("verification coverage must partition all layers")
    if any(
        not isinstance(reason, str) or not reason.strip() for reason in omitted.values()
    ):
        failures.append("omitted layers require nonempty reasons")
    for field in ("config_digest", "evidence_manifest_digest"):
        if not _digest(policy.get(field)):
            failures.append(f"verification.{field} requires a full sha256 digest")
    subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
    candidate = subject.get("candidate") or {}
    if not isinstance(candidate, dict) or not _digest(candidate.get("digest")):
        failures.append("app-verification requires subject.candidate.digest")

    measures = record.get("measures")
    gates = record.get("gates")
    measures = measures if isinstance(measures, list) else []
    gates = gates if isinstance(gates, list) else []
    for name, items in (("measure", measures), ("gate", gates)):
        ids = [v.get("id") for v in items if isinstance(v, dict)]
        if len(ids) != len({str(x) for x in ids}):
            failures.append(f"duplicate {name} ids")
    by_measure = {
        v["id"]: v
        for v in measures
        if isinstance(v, dict) and isinstance(v.get("id"), str)
    }
    by_gate = {
        v["id"]: v
        for v in gates
        if isinstance(v, dict) and isinstance(v.get("id"), str)
    }
    decision = (
        record.get("decision") if isinstance(record.get("decision"), dict) else {}
    )
    ship = decision.get("verdict") == "ship"
    for layer in required:
        mid, count, zeros = LAYERS[layer]
        measure = by_measure.get(mid)
        gate = by_gate.get(mid)
        if measure is None or gate is None:
            failures.append(f"required layer {layer} needs a measure and gate")
            continue
        value = measure.get("value")
        if not isinstance(value, bool):
            failures.append(f"{mid} requires a boolean result")
        expected = "pass" if value is True else "fail"
        if gate.get("result") != expected:
            failures.append(f"{mid} gate disagrees with its measure")
        if ship and value is not True:
            failures.append(f"ship requires passing layer {layer}")
        if value is not True:
            continue
        n = measure.get(count)
        if not _integer(n) or n <= 0:
            failures.append(f"{mid} requires positive {count}")
        for field in zeros:
            if not _integer(measure.get(field)) or measure[field] != 0:
                failures.append(f"{mid} requires recorded {field}=0")
        passed_field = {"browser": "journeys_passed", "mobile": "tests_passed"}.get(
            layer
        )
        if passed_field and (
            not _integer(measure.get(passed_field)) or measure[passed_field] != n
        ):
            failures.append(f"{mid} requires every declared test to pass")
        if not isinstance(measure.get("engine"), str) or not measure["engine"].strip():
            failures.append(f"{mid} requires an engine identifier")
        artifacts = measure.get("artifact_digests")
        if (
            not isinstance(artifacts, list)
            or not artifacts
            or not all(_digest(x) for x in artifacts)
        ):
            failures.append(f"{mid} requires artifact digests")
    preserved = by_measure.get("verification.tests_preserved")
    preservation_gate = by_gate.get("verification.tests_preserved")
    if preserved is None or preservation_gate is None:
        failures.append("app-verification requires test preservation measure and gate")
    elif preservation_gate.get("result") != (
        "pass" if preserved.get("value") is True else "fail"
    ):
        failures.append("test preservation gate disagrees with its measure")
    elif ship and preserved.get("value") is not True:
        failures.append("ship requires test preservation")
    if (
        preserved
        and preserved.get("value") is True
        and not _digest(policy.get("baseline_digest"))
    ):
        failures.append(
            "passing test preservation requires verification.baseline_digest"
        )
    if "browser" in required or "mobile" in required:
        proof = by_measure.get("verification.visual_proof")
        proof_gate = by_gate.get("verification.visual_proof")
        if not proof or not proof_gate:
            failures.append(
                "browser/mobile verification requires visual proof measure and gate"
            )
        elif proof_gate.get("result") != (
            "pass" if proof.get("value") is True else "fail"
        ):
            failures.append("visual proof gate disagrees with its measure")
        elif proof.get("value") is True and not proof.get("artifact_digests"):
            failures.append("visual proof requires artifact digests")
        elif ship and proof.get("value") is not True:
            failures.append(
                "ship requires visual proof for browser/mobile verification"
            )
    return failures
