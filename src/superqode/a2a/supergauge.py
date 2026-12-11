"""Independent SuperGauge A2A profile: audit and exchange; never executes callers' code."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from superqode.gauge.app_verification import profile_failures
from superqode.gauge.levels import SCHEMA_PATH, check_levels, highest_level
from superqode.gauge.version import CHECKER_VERSION, CHECKER_SOURCE_COMMIT

URI = "https://superqode.dev/extensions/supergauge/v1"
OPERATIONS = ("audit-record", "exchange-record")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("utf-8")


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def _load_document(text: str) -> dict[str, Any]:
    def pairs(items):
        value = {}
        for key, child in items:
            if key in value:
                raise ValueError(f"Duplicate JSON key: {key}")
            value[key] = child
        return value

    def invalid_constant(value):
        raise ValueError(f"Nonfinite JSON value: {value}")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid_constant)


def declaration() -> dict[str, Any]:
    return {
        "uri": URI,
        "description": "SuperGauge record audit and evidence exchange (independent draft).",
        "required": False,
        "params": {
            "a2aVersions": ["1.0"],
            "operations": list(OPERATIONS),
            "supergaugeVersions": ["0.1"],
            "profiles": [{"id": "sg/app-verification", "version": "0.2"}],
            "execution": "none",
            "checkerVersion": CHECKER_VERSION,
            "checkerCommit": CHECKER_SOURCE_COMMIT,
        },
    }


def process(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the extension envelope; return an audit without rewriting AQR fields."""
    from jsonschema import Draft202012Validator

    request_schema = json.loads((SCHEMA_PATH.parent / "a2a-request.schema.json").read_text())
    envelope_errors = list(Draft202012Validator(request_schema).iter_errors(payload))
    if envelope_errors:
        raise ValueError(envelope_errors[0].message)
    if ("record" in payload) == ("recordJson" in payload):
        raise ValueError("Supply exactly one of record or recordJson")
    operation = payload.get("operation")
    record = (
        _load_document(payload["recordJson"]) if "recordJson" in payload else payload.get("record")
    )
    if operation not in OPERATIONS or not isinstance(record, dict):
        raise ValueError("Use audit-record or exchange-record with a JSON record")
    schema = json.loads(SCHEMA_PATH.read_text())
    schema_errors = sorted(
        (
            f"{'/'.join(map(str, e.absolute_path))}: {e.message}"
            for e in Draft202012Validator(schema).iter_errors(record)
        )
    )
    levels = (
        check_levels(record)
        if not schema_errors
        else {level: ["Schema-invalid record"] for level in ("L1", "L2", "L3", "L4")}
    )
    coverage = profile_failures(record) if not schema_errors else ["Schema-invalid record"]
    subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
    verification = (
        record.get("verification") if isinstance(record.get("verification"), dict) else {}
    )
    candidate = subject.get("candidate") if isinstance(subject.get("candidate"), dict) else {}
    bindings = []
    for field, actual in (
        ("expectedCandidateDigest", candidate.get("digest")),
        ("expectedConfigDigest", verification.get("config_digest")),
    ):
        if field in payload and payload[field] != actual:
            bindings.append(f"{field} mismatch")
    manifest_status = "notChecked"
    if "manifest" in payload or "manifestJson" in payload:
        manifest = (
            _load_document(payload["manifestJson"])
            if "manifestJson" in payload
            else payload["manifest"]
        )
        if not isinstance(manifest, dict):
            raise ValueError(
                "manifest must be an inline JSON object; remote references are not fetched"
            )
        manifest_status = (
            "pass" if digest(manifest) == verification.get("evidence_manifest_digest") else "fail"
        )
        if manifest_status == "fail":
            bindings.append("evidence manifest digest mismatch")
        if manifest.get("candidate_digest") != candidate.get("digest") or manifest.get(
            "config_digest"
        ) != verification.get("config_digest"):
            bindings.append("manifest candidate/config binding mismatch")
            manifest_status = "fail"
    result = {
        "resultSchemaVersion": "1.0",
        "checkerVersion": CHECKER_VERSION,
        "checkerCommit": CHECKER_SOURCE_COMMIT,
        "operation": operation,
        "recordDigest": digest(record),
        "highestLevelMet": highest_level(record) if not schema_errors else None,
        "schemaErrors": schema_errors,
        "levelFailures": levels,
        "profileFailures": coverage,
        "bindingFailures": bindings,
        "checks": {
            "schema": "pass" if not schema_errors else "fail",
            "profile": ("pass" if not coverage else "fail")
            if isinstance(record.get("profile"), dict)
            and record["profile"].get("id") == "sg/app-verification"
            else "notChecked",
            "manifestDigest": manifest_status,
            "signature": "notChecked",
            "evidenceReplay": "notChecked",
        },
        "authorizationGranted": False,
    }
    if operation == "exchange-record":
        result["recordJson"] = payload.get("recordJson") or json.dumps(
            record, separators=(",", ":"), allow_nan=False
        )
        if "manifest" in payload or "manifestJson" in payload:
            result["manifestJson"] = payload.get("manifestJson") or json.dumps(
                payload["manifest"], separators=(",", ":"), allow_nan=False
            )
    return result
