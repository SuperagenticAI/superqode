"""Decide whether the existing Python payload can be reused for a release."""

import hashlib
import json
import os
from pathlib import Path
import sys


def matches_lock(payload, lock):
    payload = Path(payload)
    try:
        manifest = json.loads((payload / "manifest.json").read_text())
        return (
            isinstance(manifest, dict)
            and manifest.get("lock_sha256") == hashlib.sha256(Path(lock).read_bytes()).hexdigest()
            and os.access(payload / "python/bin/python3", os.X_OK)
        )
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    raise SystemExit(0 if matches_lock(sys.argv[1], sys.argv[2]) else 1)
