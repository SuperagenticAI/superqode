"""Signed Agent Quality Records for an authenticated human release decision.

A Factory release is approved by a pinned P-256 signer (Touch ID on the Mac, or
any key declared in `release_authority`). The signer signs the canonical bytes
of the final record, so `decision.signature` verifies with the SuperGauge
checker and the signer's public key, and the record reaches L4 when the rest of
the evidence is present.

The final record is the verification record with three changes:

- `decision.actor` becomes the authenticated approver, `p256:<key_id>`;
- `decision.reasons` gains one line naming the verifier that produced the
  verdict (the record schema has no separate emitter field);
- `decision.reasons` gains one line carrying the digest of the release
  challenge, so the signature also covers the challenge id, expiry, candidate
  and trees, and an old signature cannot be replayed onto a new challenge.

Canonicalisation lives only in :func:`signing_bytes`. It delegates to the pinned
SuperGauge checker today, so the bytes always match what the checker verifies.
When SuperGauge RFC 0010 (RFC 8785 JCS, DSSE-compatible) lands, this is the one
function to change.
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
VERIFIER_REASON = "verifier: "
CHALLENGE_REASON = "release-challenge: "


def signing_bytes(record: dict[str, Any]) -> bytes:
    """Canonical bytes of a record with `decision.signature` removed."""
    from .pinned import checker

    return checker().canonical_signing_bytes(record)


def challenge_digest(payload: dict[str, Any]) -> str:
    """Digest of a release challenge payload, as recorded in the signed record."""
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def approver_actor(key_id: str) -> str:
    return f"p256:{key_id}"


def release_record(record: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """The record a release signer signs for this challenge. Never mutates input."""
    final = copy.deepcopy(record)
    decision = final.setdefault("decision", {})
    decision.pop("signature", None)
    verifier = str(decision.get("actor") or EMITTER_ACTOR)
    reasons = [
        str(reason)
        for reason in decision.get("reasons") or []
        if not str(reason).startswith((VERIFIER_REASON, CHALLENGE_REASON))
    ]
    if verifier.startswith("p256:"):
        verifier = EMITTER_ACTOR
    decision["actor"] = approver_actor(str(payload["key_id"]))
    decision["reasons"] = [
        *reasons,
        VERIFIER_REASON + verifier,
        CHALLENGE_REASON + challenge_digest(payload),
    ]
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
