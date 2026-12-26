"""Verify the privacy-preserving projection of a protected run."""

import hashlib
import json
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .pinned import checker


def certificate_digest(directory: Path, record: dict, profile: str) -> str:
    sg = checker()

    def digest(value):
        return "sha256:" + hashlib.sha256(sg.jcs(value)).hexdigest()

    try:
        expected = json.loads((directory / "expected.json").read_bytes())
        cert = json.loads((directory / "acceptance.json").read_bytes())
        payload = cert["payload"]
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(expected["verifier_key"]))
        key.verify(bytes.fromhex(cert["signature"]), sg.jcs(["acceptance/1", payload]))
        if (
            profile in {"sg/coding-agent", "sg/software-factory"}
            and profile == expected["profile"] == record["profile"]["id"]
            and digest(record) == expected["producer"]
            and payload["context"] == digest(expected)
            and payload["issued"] <= time.time() < payload["expires"] <= payload["issued"] + 900
            and sg.DIGEST.fullmatch(payload["receipt"])
        ):
            return digest(cert)
    except Exception as exc:
        raise ValueError("Invalid independent acceptance") from exc
    raise ValueError("Stale or mismatched independent acceptance")
