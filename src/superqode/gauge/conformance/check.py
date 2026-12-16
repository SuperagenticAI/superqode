#!/usr/bin/env python3
"""SuperGauge conformance checker.

Reads one Agent Quality Record and reports the highest level it meets.

    python conformance/check.py record.yaml
    python conformance/check.py record.yaml --level L2   # exit non-zero below L2
    python conformance/check.py record.yaml --level L2 --require-ship
                                         # also exit non-zero unless verdict is ship

Levels are cumulative and self-asserted. This script reproduces the claim; it
issues no approval and prints no percentage.

Requires: pyyaml. jsonschema is optional and, when present, is used for L1.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from app_verification import JUDGED_MEASURES, profile_failures

SPEC_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = SPEC_ROOT / "schema" / "agent-quality-record.schema.json"
REGISTRY_DIR = SPEC_ROOT / "measures"
CHECKER_VERSION = json.loads(
    (Path(__file__).parent / "checker-version.json").read_text()
)["version"]

LEVELS = ("L1", "L2", "L3", "L4")
DIGEST = re.compile(r"^sha256:[a-f0-9]{64}$")

# Measures that are graded by a model, and so may never back a gate. The
# registry front matter (`type: judged`) is the source of truth; this floor
# keeps the check meaningful if the script is vendored without measures/.
MODEL_GRADED_FLOOR = set(JUDGED_MEASURES)
TYPE_LINE = re.compile(r"^type:\s*(\S+)\s*$", re.MULTILINE)


def judged_measures() -> set[str]:
    judged = set(MODEL_GRADED_FLOOR)
    for path in REGISTRY_DIR.glob("*.md"):
        head = path.read_text(encoding="utf-8").split("\n---", 1)[0]
        match = TYPE_LINE.search(head)
        if match and match.group(1) == "judged":
            judged.add(path.stem)
    return judged


MODEL_GRADED = judged_measures()


class Result:
    def __init__(self) -> None:
        self.failures: dict[str, list[str]] = {lv: [] for lv in LEVELS}

    def fail(self, level: str, message: str) -> None:
        self.failures[level].append(message)

    @property
    def level(self) -> str | None:
        highest = None
        for lv in LEVELS:
            if self.failures[lv]:
                break
            highest = lv
        return highest


def load(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix in {".json"}:
        return json.loads(text)
    try:
        import yaml
    except ImportError:
        sys.exit("pyyaml is required to read YAML records: pip install pyyaml")

    # YAML resolves ISO-8601 scalars into datetimes. The record carries them as
    # RFC 3339 strings, so that resolver is removed for this load.
    class RecordLoader(yaml.SafeLoader):
        pass

    RecordLoader.yaml_implicit_resolvers = {
        key: [
            (tag, regexp)
            for tag, regexp in resolvers
            if tag != "tag:yaml.org,2002:timestamp"
        ]
        for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    return yaml.load(text, Loader=RecordLoader)


def check_l1(record: dict[str, Any], result: Result) -> None:
    """Schema-valid, with digests that are actually digests."""
    try:
        import jsonschema
    except ImportError:
        required = (
            "supergauge record_id emitted_at profile subject "
            "task_set measures gates assurance decision"
        ).split()
        for key in required:
            if key not in record:
                result.fail("L1", f"missing required block: {key}")
    else:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for error in sorted(validator.iter_errors(record), key=str):
            path = "/".join(str(p) for p in error.absolute_path) or "(root)"
            result.fail("L1", f"{path}: {error.message}")

    # A placeholder digest passes a pattern check in a hand-written record but
    # means the record describes nothing verifiable.
    subject = record.get("subject") or {}
    for field, value in (
        ("subject.harness_digest", subject.get("harness_digest")),
        (
            "task_set.manifest_digest",
            (record.get("task_set") or {}).get("manifest_digest"),
        ),
    ):
        if value is not None and not DIGEST.match(str(value)):
            result.fail("L1", f"{field} is not a full sha256 digest")


def check_l2(record: dict[str, Any], result: Result) -> None:
    """Gates enforced, held-out sealed and fingerprinted, probes present."""
    task_set = record.get("task_set") or {}
    gates = record.get("gates") or []
    decision = record.get("decision") or {}

    if not gates:
        result.fail("L2", "no gates recorded")

    for gate in gates:
        if gate.get("id") in MODEL_GRADED:
            result.fail(
                "L2", f"gate {gate.get('id')} is model-graded and cannot back a gate"
            )

    if not task_set.get("sealed"):
        result.fail("L2", "held-out split is not sealed")
    if not task_set.get("held_out"):
        result.fail("L2", "no held-out split recorded")
    if not task_set.get("canary_ids"):
        result.fail("L2", "no contamination probes recorded")

    if decision.get("verdict") == "ship":
        failed = [g.get("id") for g in gates if g.get("result") != "pass"]
        if failed:
            result.fail(
                "L2", f"ship verdict with failing gates: {', '.join(map(str, failed))}"
            )

    # Every gate has to point at a measure the record actually reports.
    reported = {m.get("id") for m in record.get("measures") or []}
    for gate in gates:
        gid = gate.get("id")
        if gate.get("floor") is not None and gid not in reported:
            result.fail(
                "L2", f"gate {gid} sets a floor but no such measure is reported"
            )
    for failure in profile_failures(record):
        result.fail("L2", failure)
    for failure in gate_floor_failures(record):
        result.fail("L2", failure)
    for failure in integrity_failures(record):
        result.fail("L2", failure)


def integrity_failures(record: dict[str, Any]) -> list[str]:
    """Enforce RFC 0005 deterministic test-integrity ship blockers."""
    failures: list[str] = []
    decision = record.get("decision") or {}
    verdict = decision.get("verdict")
    integrity = (record.get("assurance") or {}).get("integrity") or {}
    if not isinstance(integrity, dict):
        return failures

    canaries = integrity.get("canaries") or []
    mismatched = [
        str(c.get("id") or "canary")
        for c in canaries
        if isinstance(c, dict) and c.get("expected") != c.get("observed")
    ]
    if mismatched and verdict == "ship":
        failures.append(
            f"ship verdict with integrity canary mismatch: {', '.join(mismatched)}"
        )

    if integrity.get("mechanical_override") is True and verdict == "ship":
        failures.append(
            "ship verdict forbidden when assurance.integrity.mechanical_override is true"
        )

    if integrity.get("metric_custody") == "agent-writable" and verdict == "ship":
        failures.append(
            "ship verdict forbidden when assurance.integrity.metric_custody is agent-writable"
        )

    for judge in decision.get("advisory_judges") or []:
        if not isinstance(judge, dict):
            continue
        jv = str(judge.get("verdict") or "").strip().lower()
        if jv not in {"hold", "reject", "no_objection"}:
            failures.append(
                f"advisory judge {judge.get('id')} has invalid verdict {jv!r}; judges may never approve"
            )
        elif jv in {"hold", "reject"} and verdict == "ship":
            failures.append(
                f"ship verdict contradicts advisory judge {judge.get('id')} ({jv})"
            )

    return failures


def gate_floor_failures(record: dict[str, Any]) -> list[str]:
    """Compare recorded minimum floors with their matching measures."""
    failures = []
    for gate in record.get("gates") or []:
        floor = gate.get("floor")
        if floor is None:
            continue
        gid = gate.get("id")
        matches = [
            m
            for m in record.get("measures") or []
            if m.get("id") == gid
            and (gate.get("split") is None or m.get("split") == gate["split"])
        ]
        if len(matches) != 1:
            failures.append(f"gate {gid} requires one matching measure for its floor")
            continue
        value = matches[0].get("value")
        if any(
            isinstance(n, bool)
            or not isinstance(n, (int, float))
            or not math.isfinite(n)
            for n in (floor, value)
        ):
            failures.append(f"gate {gid} requires finite numeric floor and value")
        elif gate.get("result") == "pass" and value < floor:
            failures.append(f"gate {gid} reports pass below its floor")
    return failures


def check_l3(record: dict[str, Any], result: Result) -> None:
    """Reliability as pass^k, judge pinned, evaluator independence asserted."""
    measures = record.get("measures") or []
    assurance = record.get("assurance") or {}

    by_id = {m.get("id"): m for m in measures}
    pass_hat_k = by_id.get("reliability.pass_hat_k")
    if pass_hat_k is None:
        result.fail("L3", "reliability.pass_hat_k not reported")
    elif not pass_hat_k.get("k"):
        result.fail("L3", "reliability.pass_hat_k reported without k")
    elif pass_hat_k["k"] < 2:
        result.fail("L3", "reliability.pass_hat_k requires k of at least 2")

    if not assurance.get("evaluator_independent"):
        result.fail("L3", "assurance.evaluator_independent is not asserted")

    integrity = assurance.get("integrity") or {}
    if (
        isinstance(integrity, dict)
        and integrity.get("metric_custody") == "agent-writable"
    ):
        result.fail(
            "L3", "assurance.integrity.metric_custody cannot be agent-writable at L3"
        )

    if any(m.get("id") in MODEL_GRADED for m in measures):
        judge = assurance.get("judge")
        if not judge:
            result.fail("L3", "model-graded measures reported without a judge record")
        else:
            if not judge.get("id") or not judge.get("model"):
                result.fail("L3", "judge record does not pin an id and a model")
            if judge.get("human_agreement_kappa") is None:
                result.fail("L3", "judge record carries no human agreement statistic")


def check_l4(record: dict[str, Any], result: Result) -> None:
    """Signed, and reproducible from the referenced ledger by a third party."""
    decision = record.get("decision") or {}
    evidence = (record.get("assurance") or {}).get("evidence") or {}

    if not decision.get("signature"):
        result.fail("L4", "record is unsigned")
    if not decision.get("rolls_back_to"):
        result.fail("L4", "no rollback target recorded")
    if not evidence.get("replayable"):
        result.fail("L4", "evidence is not marked replayable")
    if not evidence.get("ledger"):
        result.fail("L4", "no ledger referenced")
    if not evidence.get("events"):
        result.fail("L4", "ledger referenced without an event count")


def registered_measures() -> set[str]:
    return {p.stem for p in REGISTRY_DIR.glob("*.md")}


def canonical_signing_bytes(record: dict[str, Any]) -> bytes:
    """Canonical JSON bytes of an AQR with decision.signature removed."""
    unsigned = copy.deepcopy(record)
    decision = unsigned.get("decision")
    if isinstance(decision, dict):
        decision.pop("signature", None)
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _decode_sig_bytes(encoded: str) -> bytes:
    text = encoded.strip()
    if re.fullmatch(r"[0-9a-fA-F]+", text) and len(text) % 2 == 0:
        return bytes.fromhex(text)
    return base64.b64decode(text)


def verify_signature(record: dict[str, Any], pubkey_path: Path) -> list[str]:
    """Verify decision.signature (ed25519 or ecdsa-p256) against a PEM or raw key file."""
    signature = str((record.get("decision") or {}).get("signature") or "").strip()
    if not signature or ":" not in signature:
        return ["decision.signature is missing or malformed"]
    algo, encoded = signature.split(":", 1)
    algo = algo.lower()
    if algo not in {"ed25519", "ecdsa-p256"}:
        return [f"unsupported signature algorithm: {algo}"]

    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec, ed25519
    except ImportError:
        return ["cryptography package is required for --verify-signature"]

    try:
        sig_bytes = _decode_sig_bytes(encoded)
    except Exception as exc:
        return [f"invalid signature encoding: {exc}"]

    key_bytes = pubkey_path.read_bytes()
    payload = canonical_signing_bytes(record)
    try:
        if key_bytes.lstrip().startswith(b"-----BEGIN"):
            key = serialization.load_pem_public_key(key_bytes)
        elif algo == "ecdsa-p256":
            raw = base64.b64decode(key_bytes.decode("utf-8").strip())
            key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
        else:
            raw = base64.b64decode(key_bytes.decode("utf-8").strip())
            key = ed25519.Ed25519PublicKey.from_public_bytes(raw)
    except Exception as exc:
        return [f"unable to load public key {pubkey_path}: {exc}"]

    try:
        if algo == "ed25519":
            if not isinstance(key, ed25519.Ed25519PublicKey):
                return ["public key type does not match ed25519 signature"]
            key.verify(sig_bytes, payload)
        else:
            if not isinstance(key, ec.EllipticCurvePublicKey):
                return ["public key type does not match ecdsa-p256 signature"]
            key.verify(sig_bytes, payload, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return ["cryptographic signature verification failed"]
    except Exception as exc:
        return [f"signature verification error: {exc}"]
    return []


def release_failures(record: dict[str, Any]) -> list[str]:
    """Check recorded release approval after conformance validation."""
    decision = record.get("decision") or {}
    failures = []
    if decision.get("verdict") != "ship":
        failures.append("release requires decision.verdict: ship")
    actor = decision.get("actor")
    if (
        not isinstance(actor, str)
        or not actor.strip()
        or actor.strip().lower() == "unknown"
    ):
        failures.append("release requires a named decision.actor")
    gates = record.get("gates") or []
    if not gates or any(g.get("result") != "pass" for g in gates):
        failures.append("release requires passing deterministic gates")
    failures.extend(integrity_failures(record))
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Check an Agent Quality Record.")
    parser.add_argument(
        "--version", action="version", version=f"SuperGauge checker {CHECKER_VERSION}"
    )
    parser.add_argument("record", type=Path)
    parser.add_argument(
        "--level", choices=LEVELS, help="exit non-zero below this level"
    )
    parser.add_argument(
        "--require-ship",
        action="store_true",
        help="require L2 or higher, a ship verdict, a named actor and passing gates",
    )
    parser.add_argument(
        "--verify-signature",
        type=Path,
        help="verify decision.signature against a PEM or base64 public key file",
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    record = load(args.record)
    result = Result()
    check_l1(record, result)
    check_l2(record, result)
    check_l3(record, result)
    check_l4(record, result)

    if not args.quiet:
        for lv in LEVELS:
            failures = result.failures[lv]
            mark = "pass" if not failures else "fail"
            print(f"{lv}  {mark}")
            for failure in failures:
                print(f"      {failure}")

        known = registered_measures()
        if known:
            unknown = [
                m.get("id")
                for m in record.get("measures") or []
                if m.get("id") not in known
                and not str(m.get("id", "")).startswith("x-")
            ]
            if unknown:
                print(
                    f"\nnote: measures not in the registry: {', '.join(map(str, unknown))}"
                )

        print(f"\nhighest level met: {result.level or 'none'}")

    if args.require_ship:
        blockers = release_failures(record)
        if result.level is None or LEVELS.index(result.level) < LEVELS.index("L2"):
            blockers.append("release requires L2 or higher")
        if blockers:
            if not args.quiet:
                for blocker in blockers:
                    print(f"release blocked: {blocker}")
            return 1

    if args.verify_signature:
        sig_errors = verify_signature(record, args.verify_signature)
        if sig_errors:
            if not args.quiet:
                for err in sig_errors:
                    print(f"signature invalid: {err}")
            return 1
        elif not args.quiet:
            print("signature  valid")

    if args.level:
        reached = result.level
        if reached is None or LEVELS.index(reached) < LEVELS.index(args.level):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
