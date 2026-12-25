"""Project-scoped local records. Never read settings from the checkout."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from superqode.quorum.engine import default_quorum_state_root


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def directory(root):
    return default_quorum_state_root().parent / "desk" / digest(str(Path(root).resolve()))


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
        raise ValueError("Choose a valid identifier.")
    return value


def save(path, data):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    return data


def read(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        if default is None:
            raise ValueError("Local record no longer exists.") from None
        return default


def git(root, *args):
    p = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        timeout=30,
        capture_output=True,
    )
    if p.returncode:
        raise ValueError(
            "Git could not complete this operation. Check the selected project, branch and working tree."
        )
    return p.stdout.decode("utf8", "replace").rstrip("\n")


def token(root, key):
    return "wfr-" + digest([str(root), ident(key)])[:32]


def safe(root, name):
    from superqode.desktop_service.ship import is_refused

    path = root / name
    if (
        Path(name).is_absolute()
        or any(x.startswith(".") for x in Path(name).parts)
        or is_refused(name)
        or path.resolve() != path
        or not path.is_relative_to(root)
        or not path.is_file()
        or path.stat().st_size > 500000
    ):
        return None
    return path
