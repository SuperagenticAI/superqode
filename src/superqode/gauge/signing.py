"""Signed Agent Quality Records for an authenticated human release decision.

A Factory release is approved by a pinned P-256 signer (Touch ID on the Mac, or
any key declared in `release_authority`). The signer signs the RFC 0010 JCS
bytes of the final record, so `decision.signature` verifies with the pinned
SuperGauge checker 0.5.0 and the signer's public key, and the record reaches L4
when the rest of the evidence is present.

The final record is the verification record with these RFC 0010 fields:

- `decision.actor` stays the service that produced the record;
- `decision.approver` is the authenticated human approver, `human:<key_id>`;
- `decision.approval.challenge_digest` carries the release challenge digest;
- `decision.signing` names the `jcs` scheme, the key id (sha256 of the SPKI DER)
  and the human signer. `decision.signature` is the only excluded field.

Canonicalisation lives only in :func:`signing_bytes`. It delegates to the pinned
SuperGauge checker so the bytes always match what checker 0.5.0 verifies.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any

EMITTER_ACTOR = "service:superqode-gauge"
SIGNATURE_ALGORITHM = "ecdsa-p256"
SIGNING_SCHEME = "jcs"
VERIFIER_REASON = "verifier: "
CHALLENGE_REASON = "release-challenge: "


def signing_bytes(record: dict[str, Any]) -> bytes:
    """Exact RFC 0010 bytes the pinned checker verifies for this record."""
    from .pinned import checker

    return checker().signing_payload(record)[1]


def challenge_digest(payload: dict[str, Any]) -> str:
    """Digest of a release challenge payload, as recorded in the signed record."""
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def approver_identity(key_id: str) -> str:
    """The human approver identity for a pinned release_authority key."""
    return f"human:{key_id}"


def keyid_for_public_key(public_key_b64: str) -> str:
    """sha256 of the public key's SubjectPublicKeyInfo DER, as RFC 0010 keyid."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    raw = base64.b64decode(public_key_b64, validate=True)
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    der = key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return "sha256:" + hashlib.sha256(der).hexdigest()


def release_record(
    record: dict[str, Any], payload: dict[str, Any], public_key_b64: str
) -> dict[str, Any]:
    """The RFC 0010 record a release signer signs for this challenge.

    Never mutates the input. Older reasons added for the verifier or challenge
    are removed so the challenge digest lives in `decision.approval` only.
    """
    final = copy.deepcopy(record)
    decision = final.setdefault("decision", {})
    decision.pop("signature", None)
    emitter = str(decision.get("actor") or EMITTER_ACTOR)
    if emitter.startswith("p256:"):
        emitter = EMITTER_ACTOR
    if "reasons" in decision:
        decision["reasons"] = [
            str(reason)
            for reason in decision.get("reasons") or []
            if not str(reason).startswith((VERIFIER_REASON, CHALLENGE_REASON))
        ]
    approver = approver_identity(str(payload["key_id"]))
    approval = decision.get("approval")
    approval = dict(approval) if isinstance(approval, dict) else {}
    approval["challenge_digest"] = challenge_digest(payload)
    decision["actor"] = emitter
    decision["approver"] = approver
    decision["approval"] = approval
    decision["signing"] = {
        "scheme": SIGNING_SCHEME,
        "keyid": keyid_for_public_key(public_key_b64),
        "signer": approver,
    }
    return final


def embed_signature(record: dict[str, Any], der_signature: bytes) -> dict[str, Any]:
    """A copy of `record` carrying `decision.signature` in checker format."""
    signed = copy.deepcopy(record)
    signed["decision"]["signature"] = (
        f"{SIGNATURE_ALGORITHM}:{base64.b64encode(der_signature).decode('ascii')}"
    )
    return signed


def verify_p256(message: bytes, der_signature: bytes, public_key_b64: str) -> bool:
    """Verify an ECDSA P-256 / SHA-256 DER signature with a base64 X9.62 key."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    try:
        public = base64.b64decode(public_key_b64, validate=True)
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
        key.verify(der_signature, message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def verify_record(record: dict[str, Any], public_key: str | Path) -> list[str]:
    """Check `decision.signature` with the pinned SuperGauge checker.

    `public_key` is a PEM or base64 key file path, or base64 X9.62 key text.
    Returns the checker's errors; an empty list means the signature is valid.
    """
    from .pinned import checker

    if isinstance(public_key, Path) or Path(str(public_key)).is_file():
        return list(checker().verify_signature(record, Path(public_key)))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "signer.pub"
        path.write_text(str(public_key))
        return list(checker().verify_signature(record, path))
