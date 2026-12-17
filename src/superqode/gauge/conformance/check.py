#!/usr/bin/env python3
"""SuperGauge conformance checker.

Reads one Agent Quality Record and reports the highest level it meets.

    python conformance/check.py record.yaml
    python conformance/check.py record.yaml --level L2   # exit non-zero below L2
    python conformance/check.py record.yaml --level L2 --require-ship
                                         # also exit non-zero unless verdict is ship

Levels are cumulative and self-asserted. This script reproduces the claim; it
issues no approval and prints no percentage.

Requires: pyyaml and jsonschema. Without jsonschema, L1 fails closed rather
than falling back to a weaker check. cryptography is needed only for
--verify-signature.

Exit codes: 0 met, 1 below --level, release blocked, or signature invalid,
3 the record could not be read or is malformed.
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
        # Fail closed: a record is never reported schema-valid unchecked.
        result.fail(
            "L1",
            "jsonschema is not installed, so schema validation was not performed "
            "(pip install jsonschema)",
        )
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
    for failure in binding_failures(record):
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


def binding_failures(record: dict[str, Any]) -> list[str]:
    """Optional evidence blocks must bind to the record they sit on.

    Presence and digest equality only; these blocks never pass a gate on their own.
    """
    failures: list[str] = []
    assurance = record.get("assurance") if isinstance(record.get("assurance"), dict) else {}
    task_set = record.get("task_set") if isinstance(record.get("task_set"), dict) else {}
    reported = {m.get("id") for m in record.get("measures") or [] if isinstance(m, dict)}
    change = assurance.get("model_change")
    if "reliability.model_change_regression" in reported and not isinstance(change, dict):
        failures.append("reliability.model_change_regression reported without assurance.model_change baseline evidence")
    if isinstance(change, dict) and change.get("manifest_digest") != task_set.get("manifest_digest"):
        failures.append("assurance.model_change.manifest_digest differs from task_set.manifest_digest")
    subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
    candidate = subject.get("candidate") if isinstance(subject.get("candidate"), dict) else {}
    known = {candidate.get("digest"), subject.get("harness_digest"), subject.get("code_digest")} - {None}
    for i, att in enumerate(assurance.get("third_party") or []):
        if isinstance(att, dict) and att.get("subject_digest") and att["subject_digest"] not in known:
            failures.append(f"assurance.third_party[{i}].subject_digest matches no subject digest on this record")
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


def check_l4(
    record: dict[str, Any], result: Result, envelope: dict[str, Any] | None = None
) -> None:
    """Signed, and reproducible from the referenced ledger by a third party."""
    decision = record.get("decision") or {}
    evidence = (record.get("assurance") or {}).get("evidence") or {}

    if envelope is not None:
        status, _algo, detail = envelope_shape(envelope)
    else:
        status, _algo, detail = signature_shape(record)
        if status == "unverified" and signing_scheme(record) != SCHEME_LEGACY:
            try:
                jcs(unsigned_record(record))
            except CanonicalizationError as exc:
                status, detail = "malformed", f"record cannot be canonicalised: {exc}"
    for failure in identity_failures(record):
        result.fail("L4", failure)
    if status == "absent":
        result.fail("L4", "record is unsigned")
    elif status == "malformed":
        result.fail("L4", f"decision.signature is malformed: {detail}")
    if not decision.get("rolls_back_to"):
        result.fail("L4", "no rollback target recorded")
    if not evidence.get("replayable"):
        result.fail("L4", "evidence is not marked replayable")
    if not evidence.get("ledger"):
        result.fail("L4", "no ledger referenced")
    if not evidence.get("events"):
        result.fail("L4", "ledger referenced without an event count")


SIGNATURE_ALGORITHMS = ("ed25519", "ecdsa-p256")


def _der_ecdsa_ok(sig: bytes) -> bool:
    """Minimal DER check for an ECDSA-Sig-Value: SEQUENCE { INTEGER r, INTEGER s }."""
    if len(sig) < 8 or len(sig) > 72 or sig[0] != 0x30 or sig[1] != len(sig) - 2:
        return False
    pos = 2
    for _ in range(2):
        if pos + 2 > len(sig) or sig[pos] != 0x02:
            return False
        length = sig[pos + 1]
        if length == 0 or length > 33 or pos + 2 + length > len(sig):
            return False
        pos += 2 + length
    return pos == len(sig)


def signature_shape(record: dict[str, Any]) -> tuple[str, str | None, str]:
    """Classify decision.signature without keys.

    Returns (status, algorithm, detail) where status is "absent", "malformed"
    or "unverified". A well-formed signature is never reported as verified
    here; only verify_signature() with a public key can do that.
    """
    decision = record.get("decision")
    signature = decision.get("signature") if isinstance(decision, dict) else None
    if signature is None or signature == "":
        return "absent", None, "no decision.signature"
    if not isinstance(signature, str):
        return "malformed", None, "decision.signature must be a string"
    if ":" not in signature:
        return "malformed", None, "expected <algorithm>:<hex or base64>"
    algo, encoded = signature.strip().split(":", 1)
    algo = algo.lower()
    if algo not in SIGNATURE_ALGORITHMS:
        return "malformed", algo, f"unsupported algorithm {algo!r}"
    base64_only = signing_scheme(record) != SCHEME_LEGACY
    candidates = _sig_candidates(algo, encoded, base64_only)
    if not candidates:
        text = encoded.strip()
        sizes = []
        if not base64_only and re.fullmatch(r"[0-9a-fA-F]+", text) and len(text) % 2 == 0:
            sizes.append(len(text) // 2)
        try:
            sizes.append(len(base64.b64decode(text, validate=True)))
        except Exception:
            pass
        if not sizes:
            return "malformed", algo, (
                "RFC 0010 schemes require base64 signatures"
                if base64_only
                else "signature is not valid hex or base64"
            )
        got = " or ".join(str(n) for n in sorted(set(sizes)))
        if algo == "ed25519":
            return "malformed", algo, f"ed25519 signatures are 64 bytes, got {got}"
        return (
            "malformed",
            algo,
            f"ecdsa-p256 signatures are 64-byte r||s or DER, got {got} bytes",
        )
    raw = candidates[0]
    if all(len(set(c)) <= 4 for c in candidates):
        return "malformed", algo, "signature bytes are a repeated placeholder"
    return "unverified", algo, "signature present, not verified"


SHAPE_MAPPINGS = ("profile", "subject", "task_set", "assurance", "decision", "verification")


def shape_errors(record: Any) -> list[str]:
    """Type errors that make a record impossible to evaluate safely.

    These are reported as malformed input instead of being left to raise
    inside a level check. Schema validation still runs separately for L1.
    """
    if not isinstance(record, dict):
        return [f"record must be a mapping at the top level, got {type(record).__name__}"]
    errors: list[str] = []

    def mapping(value: Any, where: str) -> bool:
        if value is not None and not isinstance(value, dict):
            errors.append(f"{where} must be a mapping, got {type(value).__name__}")
            return False
        return value is not None

    def items(value: Any, where: str) -> list[dict[str, Any]]:
        if value is None:
            return []
        if not isinstance(value, list):
            errors.append(f"{where} must be a list, got {type(value).__name__}")
            return []
        good = []
        for i, item in enumerate(value):
            if not isinstance(item, dict):
                errors.append(f"{where}[{i}] must be a mapping, got {type(item).__name__}")
            else:
                good.append(item)
        return good

    for block in SHAPE_MAPPINGS:
        mapping(record.get(block), block)
    for block in ("measures", "gates"):
        for i, item in enumerate(items(record.get(block), block)):
            ident = item.get("id")
            if not isinstance(ident, str):
                errors.append(f"{block}[{i}].id must be a string, got {type(ident).__name__}")
            if "k" in item and (type(item["k"]) is not int):
                errors.append(f"{block}[{i}].k must be an integer, got {type(item['k']).__name__}")
    subject = record.get("subject")
    if isinstance(subject, dict):
        for key in ("candidate", "factory", "authority"):
            mapping(subject.get(key), f"subject.{key}")
    task_set = record.get("task_set")
    if isinstance(task_set, dict) and task_set.get("canary_ids") is not None:
        if not isinstance(task_set["canary_ids"], list):
            errors.append("task_set.canary_ids must be a list")
    assurance = record.get("assurance")
    if isinstance(assurance, dict):
        for key in ("integrity", "evidence", "judge"):
            mapping(assurance.get(key), f"assurance.{key}")
        integrity = assurance.get("integrity")
        if isinstance(integrity, dict):
            items(integrity.get("canaries"), "assurance.integrity.canaries")
    decision = record.get("decision")
    if isinstance(decision, dict):
        items(decision.get("advisory_judges"), "decision.advisory_judges")
    return errors


def registered_measures() -> set[str]:
    return {p.stem for p in REGISTRY_DIR.glob("*.md")}


# ---------------------------------------------------------------------------
# Signing and approval contract (RFC 0010)
# ---------------------------------------------------------------------------

AQR_PAYLOAD_TYPE = "application/vnd.supergauge.aqr+json"
SCHEME_JCS = "jcs"
SCHEME_DSSE = "dsse"
SCHEME_LEGACY = "sorted-keys"
SIGNING_SCHEMES = (SCHEME_JCS, SCHEME_DSSE, SCHEME_LEGACY)
IDENTITY = re.compile(r"^(human|service|agent|ci|org):[^\s:][^\s]*$")
MAX_SAFE_INTEGER = 2**53 - 1


class CanonicalizationError(ValueError):
    """A value cannot be represented in RFC 8785 canonical JSON."""


def _jcs_number(value: float | int) -> str:
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise CanonicalizationError(
                f"integer {value} is outside the IEEE 754 safe range"
            )
        return str(value)
    if not math.isfinite(value):
        raise CanonicalizationError("NaN and Infinity are not valid JSON")
    if value == 0:
        return "0"
    from decimal import Decimal

    sign = "-" if value < 0 else ""
    # repr() yields the shortest round-tripping digits, as ECMAScript requires.
    tup = Decimal(repr(abs(value))).as_tuple()
    digits = "".join(map(str, tup.digits)).rstrip("0") or "0"
    stripped = len("".join(map(str, tup.digits))) - len(digits)
    k = len(digits)
    n = k + tup.exponent + stripped  # value = 0.digits * 10^n
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        exp = n - 1
        mantissa = digits if k == 1 else digits[0] + "." + digits[1:]
        out = f"{mantissa}e{'+' if exp >= 0 else '-'}{abs(exp)}"
    return sign + out


_JCS_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _jcs_string(value: str) -> str:
    out = []
    for ch in value:
        if ch in _JCS_ESCAPES:
            out.append(_JCS_ESCAPES[ch])
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _utf16_key(key: str) -> list[int]:
    return list(key.encode("utf-16-be"))


def jcs(value: Any) -> bytes:
    """RFC 8785 JSON Canonicalization Scheme, UTF-8 encoded."""

    def enc(node: Any) -> str:
        if node is None:
            return "null"
        if node is True:
            return "true"
        if node is False:
            return "false"
        if isinstance(node, (int, float)):
            return _jcs_number(node)
        if isinstance(node, str):
            return _jcs_string(node)
        if isinstance(node, (list, tuple)):
            return "[" + ",".join(enc(v) for v in node) + "]"
        if isinstance(node, dict):
            for key in node:
                if not isinstance(key, str):
                    raise CanonicalizationError(f"object key {key!r} is not a string")
            keys = sorted(node, key=_utf16_key)
            return "{" + ",".join(_jcs_string(k) + ":" + enc(node[k]) for k in keys) + "}"
        raise CanonicalizationError(f"{type(node).__name__} is not a JSON value")

    return enc(value).encode("utf-8")


def unsigned_record(record: dict[str, Any]) -> dict[str, Any]:
    """The record with decision.signature removed: what every scheme signs."""
    unsigned = copy.deepcopy(record)
    decision = unsigned.get("decision")
    if isinstance(decision, dict):
        decision.pop("signature", None)
    return unsigned


def record_digest(record: dict[str, Any]) -> str:
    """sha256 over the JCS bytes of the unsigned record (RFC 0010 section 3)."""
    import hashlib

    return "sha256:" + hashlib.sha256(jcs(unsigned_record(record))).hexdigest()


def canonical_signing_bytes(record: dict[str, Any]) -> bytes:
    """Legacy (checker 0.3) canonical bytes: sorted keys, compact separators.

    Kept so records signed before RFC 0010 still verify. New emitters set
    decision.signing.scheme to "jcs" or "dsse" instead.
    """
    return json.dumps(unsigned_record(record), sort_keys=True, separators=(",", ":")).encode("utf-8")


def pae(payload_type: str, payload: bytes) -> bytes:
    """DSSE v1 pre-authentication encoding."""
    t = payload_type.encode("utf-8")
    return b"DSSEv1 %d %s %d %s" % (len(t), t, len(payload), payload)


def signing_scheme(record: dict[str, Any]) -> str:
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    signing = decision.get("signing")
    if isinstance(signing, dict) and signing.get("scheme") in SIGNING_SCHEMES:
        return signing["scheme"]
    return SCHEME_LEGACY


def signing_payload(record: dict[str, Any]) -> tuple[str, bytes]:
    """(scheme, exact bytes the signature covers)."""
    scheme = signing_scheme(record)
    if scheme == SCHEME_LEGACY:
        return scheme, canonical_signing_bytes(record)
    body = jcs(unsigned_record(record))
    if scheme == SCHEME_DSSE:
        return scheme, pae(AQR_PAYLOAD_TYPE, body)
    return scheme, body


def _sig_shape_ok(algo: str, raw: bytes) -> bool:
    if algo == "ed25519":
        return len(raw) == 64
    return len(raw) == 64 or _der_ecdsa_ok(raw)


def _sig_candidates(algo: str, encoded: str, base64_only: bool = False) -> list[bytes]:
    """Decodings of <alg>:<value> that fit the algorithm.

    RFC 0010 schemes (jcs, dsse) require base64. The legacy form does not say
    which encoding it uses and some base64 text is also valid hex, so both
    decodings are tried and only shape-valid results are kept.
    """
    text = encoded.strip()
    found: list[bytes] = []
    if not base64_only and re.fullmatch(r"[0-9a-fA-F]+", text) and len(text) % 2 == 0:
        found.append(bytes.fromhex(text))
    try:
        found.append(base64.b64decode(text, validate=True))
    except Exception:
        pass
    return [raw for raw in found if _sig_shape_ok(algo, raw)]


class PublicKey:
    def __init__(self, key: Any, source: str, identity: str | None = None) -> None:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec, ed25519

        self.key = key
        self.source = source
        self.identity = identity
        if isinstance(key, ed25519.Ed25519PublicKey):
            self.algorithm = "ed25519"
        elif isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1):
            self.algorithm = "ecdsa-p256"
        else:
            raise ValueError(f"{source}: only ed25519 and ecdsa-p256 keys are supported")
        der = key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        import hashlib

        self.keyid = "sha256:" + hashlib.sha256(der).hexdigest()


def keyid_for(key: Any) -> str:
    return PublicKey(key, "key").keyid


def _parse_key(data: bytes, source: str, identity: str | None = None) -> PublicKey:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519

    text = data.strip()
    if text.startswith(b"-----BEGIN"):
        return PublicKey(serialization.load_pem_public_key(text), source, identity)
    raw = base64.b64decode(text)
    if len(raw) == 32:
        return PublicKey(ed25519.Ed25519PublicKey.from_public_bytes(raw), source, identity)
    if len(raw) in (33, 65):
        return PublicKey(
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw), source, identity
        )
    return PublicKey(serialization.load_der_public_key(raw), source, identity)


def load_keys(path: Path) -> list[PublicKey]:
    """Load verification keys from a PEM or base64 file, a directory, or a keyring.

    A keyring is JSON: {"keys": [{"identity": "human:...", "public_key": "<PEM or
    base64>", "keyid": "sha256:..."}]}. Identities let the checker confirm that
    the key that signed belongs to decision.signing.signer.
    """
    if path.is_dir():
        keys: list[PublicKey] = []
        for item in sorted(path.iterdir()):
            if item.suffix in {".pem", ".pub", ".b64"} or item.name.endswith(".keyring.json"):
                keys.extend(load_keys(item))
        if not keys:
            raise ValueError(f"no public keys found in {path}")
        return keys
    data = path.read_bytes()
    if path.suffix == ".json":
        ring = json.loads(data)
        entries = ring.get("keys") if isinstance(ring, dict) else None
        if not isinstance(entries, list):
            raise ValueError(f"{path}: a keyring needs a top-level keys list")
        keys = []
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict) or not isinstance(entry.get("public_key"), str):
                raise ValueError(f"{path}: keys[{i}] needs a public_key string")
            key = _parse_key(entry["public_key"].encode(), f"{path}#{i}", entry.get("identity"))
            if entry.get("keyid") and entry["keyid"] != key.keyid:
                raise ValueError(f"{path}: keys[{i}] keyid does not match its public key")
            keys.append(key)
        return keys
    return [_parse_key(data, str(path))]


def identity_failures(record: dict[str, Any]) -> list[str]:
    """kind:id identity rules from RFC 0010 section 4 (no keys needed)."""
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    failures = []
    approver = decision.get("approver")
    signing = decision.get("signing") if isinstance(decision.get("signing"), dict) else {}
    signer = signing.get("signer")
    for field, value in (("decision.approver", approver), ("decision.signing.signer", signer)):
        if value is not None and (not isinstance(value, str) or not IDENTITY.match(value)):
            failures.append(f"{field} must be kind:id (human, service, agent, ci or org)")
    if isinstance(approver, str) and approver.startswith("human:") and signer is not None and signer != approver:
        failures.append("decision.signing.signer must be the human approver who signed")
    return failures


def _verify_one(key: PublicKey, sig_bytes: bytes, payload: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    try:
        if key.algorithm == "ed25519":
            key.key.verify(sig_bytes, payload)
        else:
            if len(sig_bytes) == 64:
                sig_bytes = encode_dss_signature(
                    int.from_bytes(sig_bytes[:32], "big"), int.from_bytes(sig_bytes[32:], "big")
                )
            key.key.verify(sig_bytes, payload, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return False
    return True


def _candidate_keys(path: Path, algo: str | None, keyid: str | None) -> tuple[list[PublicKey], list[str]]:
    try:
        keys = load_keys(path)
    except ImportError:
        return [], ["cryptography package is required for --verify-signature"]
    except OSError as exc:
        return [], [f"unable to read public key {path}: {exc.strerror or exc}"]
    except Exception as exc:
        return [], [f"unable to load public key {path}: {exc}"]
    if algo:
        keys = [k for k in keys if k.algorithm == algo]
        if not keys:
            return [], [f"public key type does not match {algo} signature"]
    if keyid:
        keys = [k for k in keys if k.keyid == keyid]
        if not keys:
            return [], [f"no supplied key has keyid {keyid}"]
    return keys, []


def verify_signature(record: dict[str, Any], pubkey_path: Path) -> list[str]:
    """Verify decision.signature against a key file, key directory or keyring."""
    status, algo, detail = signature_shape(record)
    if status == "absent":
        return ["decision.signature is missing"]
    if status == "malformed":
        return [f"decision.signature is malformed: {detail}"]
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return ["cryptography package is required for --verify-signature"]
    decision = record["decision"]
    _algo, encoded = str(decision["signature"]).strip().split(":", 1)
    candidates = _sig_candidates(algo, encoded, signing_scheme(record) != SCHEME_LEGACY)
    signing = decision.get("signing") if isinstance(decision.get("signing"), dict) else {}
    try:
        _scheme, payload = signing_payload(record)
    except CanonicalizationError as exc:
        return [f"record cannot be canonicalised: {exc}"]
    keys, errors = _candidate_keys(pubkey_path, algo, signing.get("keyid"))
    if errors:
        return errors
    for key in keys:
        if any(_verify_one(key, sig_bytes, payload) for sig_bytes in candidates):
            signer = signing.get("signer")
            if key.identity and signer and key.identity != signer:
                return [f"key {key.keyid} belongs to {key.identity}, not signer {signer}"]
            return []
    return ["cryptographic signature verification failed"]


def is_envelope(document: Any) -> bool:
    return isinstance(document, dict) and {"payloadType", "payload", "signatures"} <= set(document)


def open_envelope(envelope: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Decode a DSSE envelope carrying an AQR. Returns (record, errors)."""
    if envelope.get("payloadType") != AQR_PAYLOAD_TYPE:
        return None, [f"DSSE payloadType must be {AQR_PAYLOAD_TYPE}"]
    sigs = envelope.get("signatures")
    if not isinstance(sigs, list) or not sigs or not all(
        isinstance(s, dict) and isinstance(s.get("sig"), str) for s in sigs
    ):
        return None, ["DSSE envelope needs a non-empty signatures list with sig strings"]
    try:
        body = base64.b64decode(str(envelope.get("payload")), validate=True)
        record = json.loads(body.decode("utf-8"))
    except Exception as exc:
        return None, [f"DSSE payload is not base64 JSON: {exc}"]
    if not isinstance(record, dict):
        return None, ["DSSE payload must be a JSON object"]
    try:
        canonical = jcs(record)
    except CanonicalizationError as exc:
        return None, [f"DSSE payload cannot be canonicalised: {exc}"]
    if canonical != body:
        return None, ["DSSE payload is not RFC 8785 canonical JSON"]
    decision = record.get("decision")
    if isinstance(decision, dict) and "signature" in decision:
        return None, ["DSSE payload must not carry decision.signature"]
    return record, []


def envelope_shape(envelope: dict[str, Any]) -> tuple[str, str | None, str]:
    for s in envelope.get("signatures") or []:
        try:
            raw = base64.b64decode(s["sig"], validate=True)
        except Exception:
            return "malformed", None, "DSSE sig is not base64"
        if len(set(raw)) <= 4:
            return "malformed", None, "DSSE sig bytes are a repeated placeholder"
        if len(raw) != 64 and not _der_ecdsa_ok(raw):
            return "malformed", None, f"DSSE sig has an unexpected length ({len(raw)} bytes)"
    return "unverified", None, "DSSE signature present, not verified"


def verify_envelope(envelope: dict[str, Any], pubkey_path: Path) -> list[str]:
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return ["cryptography package is required for --verify-signature"]
    body = base64.b64decode(envelope["payload"])
    record = json.loads(body)
    signing = (record.get("decision") or {}).get("signing") or {}
    payload = pae(envelope["payloadType"], body)
    for entry in envelope["signatures"]:
        keys, errors = _candidate_keys(pubkey_path, None, entry.get("keyid") or None)
        if errors:
            continue
        sig = base64.b64decode(entry["sig"])
        for key in keys:
            if _verify_one(key, sig, payload):
                signer = signing.get("signer") if isinstance(signing, dict) else None
                if key.identity and signer and key.identity != signer:
                    return [f"key {key.keyid} belongs to {key.identity}, not signer {signer}"]
                return []
    return ["no DSSE signature verifies against the supplied keys"]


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
    failures.extend(identity_failures(record))
    approver = decision.get("approver")
    if isinstance(approver, str) and approver.startswith("agent:"):
        failures.append("an agent may never approve a release (decision.approver is agent:)")
    failures.extend(integrity_failures(record))
    return failures


EXIT_MET, EXIT_FAIL, EXIT_INPUT = 0, 1, 3


class InputError(Exception):
    """The record could not be read or parsed."""


def read_record(path: Path) -> Any:
    try:
        return load(path)
    except FileNotFoundError:
        raise InputError(f"no such file: {path}") from None
    except IsADirectoryError:
        raise InputError(f"{path} is a directory, not a record") from None
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text") from None
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}") from None
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}") from None
    except Exception as exc:  # yaml.YAMLError and friends
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
        raise InputError(f"{path} could not be parsed ({type(exc).__name__}): {first}") from None


def evaluate(
    record: dict[str, Any],
    pubkey: Path | None = None,
    envelope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run every level check and return a structured report.

    Never raises for record content: malformed input is reported, not crashed on.
    """
    result = Result()
    malformed = shape_errors(record)
    if malformed:
        for err in malformed:
            result.fail("L1", f"malformed record: {err}")
        for lv in LEVELS[1:]:
            result.fail(lv, "not evaluated: record is malformed")
    else:
        for lv, check in zip(LEVELS, (check_l1, check_l2, check_l3, check_l4)):
            try:
                if check is check_l4:
                    check(record, result, envelope)
                elif check is check_l1 and envelope is not None:
                    # The envelope carries the signature the schema asks for.
                    view = copy.deepcopy(record)
                    if isinstance(view.get("decision"), dict):
                        view["decision"]["signature"] = "dsse:" + envelope["signatures"][0]["sig"]
                    check(view, result)
                else:
                    check(record, result)
            except Exception as exc:  # fail closed, never a traceback
                malformed.append(f"{lv} check could not evaluate the record ({type(exc).__name__}: {exc})")
                result.fail(lv, f"malformed record: {malformed[-1]}")

    status, algo, detail = ("absent", None, "")
    if not malformed:
        status, algo, detail = (
            envelope_shape(envelope) if envelope is not None else signature_shape(record)
        )
    sig_errors: list[str] = []
    if pubkey is not None:
        if malformed:
            sig_errors = ["record is malformed; signature not checked"]
        else:
            try:
                sig_errors = (
                    verify_envelope(envelope, pubkey)
                    if envelope is not None
                    else verify_signature(record, pubkey)
                )
            except Exception as exc:
                sig_errors = [f"signature verification error: {exc}"]
        if sig_errors:
            status = "invalid" if status == "unverified" else status
        else:
            status = "verified"
    if status == "invalid":
        result.fail("L4", "decision.signature does not verify against the given key")

    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    signing = decision.get("signing") if isinstance(decision.get("signing"), dict) else {}
    digest = None
    if not malformed:
        try:
            digest = record_digest(record)
        except CanonicalizationError:
            digest = None
    return {
        "result": result,
        "malformed": malformed,
        "record_digest": digest,
        "signature": {
            "status": status,
            "scheme": SCHEME_DSSE if envelope is not None else (signing_scheme(record) if status != "absent" else None),
            "keyid": signing.get("keyid"),
            "signer": signing.get("signer"),
            "approver": decision.get("approver"),
            "envelope": envelope is not None,
            "algorithm": algo,
            "verified": status == "verified",
            "detail": detail if status in {"absent", "malformed", "unverified"} else "",
            "errors": sig_errors,
        },
    }


# ---------------------------------------------------------------------------
# Profile floors (machine-readable tier requirements)
# ---------------------------------------------------------------------------

FLOORS_DIR = SPEC_ROOT / "profiles" / "floors"
TIERS = ("T0", "T1", "T2")


def available_profiles() -> list[str]:
    return sorted(f"sg/{p.stem}" for p in FLOORS_DIR.glob("*.yaml"))


def load_floors(profile_id: str) -> dict[str, Any]:
    if not isinstance(profile_id, str) or not profile_id.startswith("sg/"):
        raise InputError(f"no floors for profile {profile_id!r}")
    path = FLOORS_DIR / f"{profile_id[3:]}.yaml"
    if not path.is_file():
        raise InputError(
            f"no floors published for {profile_id}; known: {', '.join(available_profiles())}"
        )
    import yaml

    floors = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(floors, dict) or floors.get("profile") != profile_id:
        raise InputError(f"{path} does not describe {profile_id}")
    return floors


def tier_requirements(floors: dict[str, Any], tier: str) -> dict[str, Any]:
    """Flatten a tier and everything it extends into one requirement set."""
    merged: dict[str, Any] = {}
    chain = []
    current: str | None = tier
    while current:
        spec = (floors.get("tiers") or {}).get(current) or {}
        chain.append(spec)
        current = spec.get("extends")
    for spec in reversed(chain):
        for key, value in spec.items():
            if key == "extends":
                continue
            if isinstance(value, list):
                merged[key] = list(merged.get(key, [])) + [v for v in value if v not in merged.get(key, [])]
            else:
                merged[key] = value
    return merged


def _field(record: dict[str, Any], dotted: str) -> Any:
    node: Any = record
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def profile_floor_failures(
    record: dict[str, Any],
    profile_id: str,
    tier: str | None,
    reached: str | None,
    signature_status: str,
) -> dict[str, Any]:
    """Check a record against a profile's machine-readable tier floors.

    The applied tier is the higher of the declared and requested tiers: a
    profile may demand more than its tier, never less (SPEC section 4.4).
    """
    floors = load_floors(profile_id)
    declared = record.get("profile") if isinstance(record.get("profile"), dict) else {}
    failures: list[str] = []
    warnings: list[str] = []
    if declared.get("id") != profile_id:
        failures.append(f"record declares profile {declared.get('id')!r}, not {profile_id}")
    if declared.get("version") not in floors.get("versions", []):
        failures.append(
            f"no floors published for {profile_id} version {declared.get('version')!r} "
            f"(published: {', '.join(floors.get('versions', []))})"
        )
    declared_tier = declared.get("tier") if declared.get("tier") in TIERS else None
    if declared_tier is None:
        failures.append(f"record declares no valid tier (got {declared.get('tier')!r})")
    candidates = [t for t in (declared_tier, tier) if t]
    applied = max(candidates, key=TIERS.index) if candidates else "T0"
    if tier and declared_tier and TIERS.index(declared_tier) < TIERS.index(tier):
        failures.append(f"record declares {declared_tier} but {tier} was required")
    req = tier_requirements(floors, applied)

    gate_ids = {g.get("id") for g in record.get("gates") or [] if isinstance(g, dict)}
    for gid in req.get("gates", []):
        if gid not in gate_ids:
            failures.append(f"{applied} requires gate {gid}")
    for group in req.get("any_gates", []):
        if not gate_ids.intersection(group):
            failures.append(f"{applied} requires one of gates {', '.join(group)}")
    for gid in req.get("recommended_gates", []):
        if gid not in gate_ids:
            warnings.append(f"{applied} recommends gate {gid} where applicable")
    for path in req.get("required_fields", []):
        if _field(record, path) in (None, "", []):
            failures.append(f"{applied} requires {path}")
    for path in req.get("recommended_fields", []):
        if _field(record, path) in (None, "", []):
            warnings.append(f"{applied} recommends {path}")
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    for name in req.get("decision_fields", []):
        if decision.get(name) in (None, "", []):
            failures.append(f"{applied} requires decision.{name}")
    kind = req.get("approver_kind")
    if kind:
        approver = decision.get("approver")
        if not isinstance(approver, str) or not approver.startswith(kind + ":"):
            failures.append(f"{applied} requires decision.approver of kind {kind} (RFC 0010)")
    sig_rule = req.get("signature")
    if sig_rule == "verified" and signature_status != "verified":
        failures.append(
            f"{applied} requires a signature verified with --verify-signature (status: {signature_status})"
        )
    elif sig_rule == "present" and signature_status not in {"unverified", "verified"}:
        failures.append(f"{applied} requires a well-formed signature (status: {signature_status})")
    min_level = req.get("min_level")
    if min_level and (reached is None or LEVELS.index(reached) < LEVELS.index(min_level)):
        failures.append(f"{applied} requires conformance level {min_level} (reached: {reached or 'none'})")
    return {
        "profile": profile_id,
        "version": declared.get("version"),
        "tier_declared": declared_tier,
        "tier_applied": applied,
        "failures": failures,
        "warnings": warnings,
    }


def level_label(level: str | None, signature_status: str) -> str:
    """Never print a bare L4 unless the signature was verified with a key."""
    if level == "L4" and signature_status != "verified":
        return "L4 (signature present, not verified)"
    return level or "none"


def main(argv: list[str] | None = None) -> int:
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
        metavar="KEY",
        help=(
            "verify decision.signature (or a DSSE envelope) against a PEM or base64 "
            "public key file, a directory of keys, or a JSON keyring"
        ),
    )
    parser.add_argument(
        "--require-verified-signature",
        action="store_true",
        help=(
            "treat L4 as met only when --verify-signature validates the signature; "
            "with --require-ship, block release otherwise"
        ),
    )
    parser.add_argument(
        "--profile",
        metavar="ID",
        help="also enforce a profile's tier floors (profiles/floors/); 'auto' uses the record's declared profile",
    )
    parser.add_argument(
        "--tier",
        choices=("T0", "T1", "T2"),
        help="with --profile, require at least this tier (default: the declared tier)",
    )
    parser.add_argument("--json", action="store_true", help="print a JSON report only")
    parser.add_argument(
        "--signing-payload",
        action="store_true",
        help=(
            "write the exact bytes decision.signing.scheme signs to stdout and exit; "
            "for emitters that sign with their own tooling (RFC 0010)"
        ),
    )
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    def say(line: str = "") -> None:
        if not args.quiet and not args.json:
            print(line)

    try:
        record = read_record(args.record)
    except InputError as exc:
        if args.json:
            print(json.dumps({"checker_version": CHECKER_VERSION, "error": str(exc), "exit_code": EXIT_INPUT}))
        elif not args.quiet:
            print(f"error: {exc}", file=sys.stderr)
        return EXIT_INPUT

    if args.signing_payload:
        problems = shape_errors(record)
        if problems:
            print(f"error: record is malformed: {problems[0]}", file=sys.stderr)
            return EXIT_INPUT
        try:
            _scheme, payload = signing_payload(record)
        except CanonicalizationError as exc:
            print(f"error: record cannot be canonicalised: {exc}", file=sys.stderr)
            return EXIT_INPUT
        sys.stdout.buffer.write(payload)
        sys.stdout.flush()
        return EXIT_MET

    envelope = None
    if is_envelope(record):
        envelope = record
        record, env_errors = open_envelope(envelope)
        if env_errors:
            record = {"__envelope_errors__": env_errors}
    if not isinstance(record, dict) or "__envelope_errors__" in record:
        problems = (
            record["__envelope_errors__"] if isinstance(record, dict) else shape_errors(record)
        )
        report = {"result": Result(), "malformed": problems, "record_digest": None, "signature": {
            "status": "absent", "scheme": None, "keyid": None, "signer": None, "approver": None,
            "envelope": envelope is not None, "algorithm": None, "verified": False, "detail": "",
            "errors": []}}
        for lv in LEVELS:
            report["result"].fail(lv, "malformed record: " + problems[0])
        record = {}
    else:
        report = evaluate(record, args.verify_signature, envelope)
    result: Result = report["result"]
    sig = report["signature"]
    malformed = report["malformed"]

    reached = result.level
    if args.require_verified_signature and reached == "L4" and sig["status"] != "verified":
        result.fail("L4", "signature not verified (--require-verified-signature)")
        reached = result.level

    for lv in LEVELS:
        failures = result.failures[lv]
        mark = "pass" if not failures else "fail"
        if lv == "L4" and not failures:
            mark += " (signature verified)" if sig["status"] == "verified" else " (signature present, not verified)"
        say(f"{lv}  {mark}")
        for failure in failures:
            say(f"      {failure}")

    unknown: list[str] = []
    known = registered_measures()
    if known and not malformed and isinstance(record, dict):
        unknown = [
            str(m.get("id"))
            for m in record.get("measures") or []
            if m.get("id") not in known and not str(m.get("id", "")).startswith("x-")
        ]
        if unknown:
            say(f"\nnote: measures not in the registry: {', '.join(unknown)}")

    say(f"\nsignature: {sig['status']}" + (f" ({sig['detail']})" if sig["detail"] else ""))
    if sig["status"] != "absent" and sig["scheme"] == SCHEME_LEGACY:
        say("note: legacy sorted-keys signing; new records should set decision.signing.scheme: jcs (RFC 0010)")
    if report.get("record_digest"):
        say(f"record digest: {report['record_digest']}")
    for err in sig["errors"]:
        say(f"signature invalid: {err}")
    if sig["status"] == "unverified":
        say("note: pass --verify-signature KEY to verify the signature cryptographically")
    say(f"highest level met: {level_label(reached, sig['status'])}")

    floors_report = None
    if args.tier and not args.profile:
        parser.error("--tier needs --profile")
    if args.profile and not malformed:
        profile_id = args.profile
        if profile_id == "auto":
            declared = record.get("profile") if isinstance(record.get("profile"), dict) else {}
            profile_id = declared.get("id")
        try:
            floors_report = profile_floor_failures(record, profile_id, args.tier, reached, sig["status"])
        except InputError as exc:
            floors_report = {"profile": profile_id, "failures": [str(exc)], "warnings": [],
                             "tier_declared": None, "tier_applied": None, "version": None}
        say(f"\nprofile {floors_report['profile']} {floors_report.get('tier_applied') or ''}: "
            + ("pass" if not floors_report["failures"] else "fail"))
        for failure in floors_report["failures"]:
            say(f"      {failure}")
        for warning in floors_report["warnings"]:
            say(f"      warning: {warning}")

    blockers: list[str] = []
    if args.require_ship and not malformed:
        blockers = release_failures(record)
        if reached is None or LEVELS.index(reached) < LEVELS.index("L2"):
            blockers.append("release requires L2 or higher")
        if args.require_verified_signature and sig["status"] != "verified":
            blockers.append("release requires a signature verified with --verify-signature")
    elif args.require_ship:
        blockers = ["release blocked: record is malformed"]
    for blocker in blockers:
        say(f"release blocked: {blocker}")

    if malformed:
        code = EXIT_INPUT
    elif blockers or sig["errors"] or (floors_report and floors_report["failures"]):
        code = EXIT_FAIL
    elif args.level and (reached is None or LEVELS.index(reached) < LEVELS.index(args.level)):
        code = EXIT_FAIL
    else:
        code = EXIT_MET

    if args.json:
        print(json.dumps({
            "checker_version": CHECKER_VERSION,
            "record_id": record.get("record_id") if isinstance(record, dict) else None,
            "record_digest": report.get("record_digest"),
            "highest_level": reached,
            "highest_level_label": level_label(reached, sig["status"]),
            "levels": {lv: {"pass": not result.failures[lv], "failures": result.failures[lv]} for lv in LEVELS},
            "malformed": malformed,
            "signature": sig,
            "unregistered_measures": unknown,
            "profile_floors": floors_report,
            "release": {"checked": args.require_ship, "permitted": args.require_ship and not blockers, "blockers": blockers},
            "exit_code": code,
        }, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
