"""Short-lived facts only. Never persist provider output, account identifiers or tokens."""

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path


def _path(member):
    import hashlib
    import shutil

    from .adapters import NATIVE_CLI_COMMANDS
    from .engine import default_quorum_state_root

    binary = shutil.which(NATIVE_CLI_COMMANDS.get(member, [member])[0]) or ""
    key = json.dumps(
        [member, str(Path.home()), binary, os.stat(binary).st_mtime_ns if binary else 0]
    )
    return default_quorum_state_root() / "readiness" / hashlib.sha256(key.encode()).hexdigest()


def record(member, state):
    path = _path(member)
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
            json.dump(dict(state=state, checked=time.time()), f)
        os.replace(f.name, path)
    except OSError:
        pass


def status(member):
    try:
        value = json.loads(_path(member).read_text())
        if 0 <= time.time() - value["checked"] < 300:
            return value["state"]
    except (KeyError, ValueError, OSError, TypeError):
        pass
    return "unknown"


def reason(member):
    return {
        "auth_required": f"Sign in with {member} in its own CLI, then recheck.",
        "quota_exhausted": "Usage limit reached. Wait for a reset or choose another agent.",
        "rate_limited": "Temporarily throttled. Wait before retrying.",
    }.get(status(member), "")


def clear(member=None):
    """Remove cached readiness failures so users can recheck right after signing in."""
    if member:
        try:
            _path(member).unlink(missing_ok=True)
        except OSError:
            pass
        return
    try:
        from .engine import default_quorum_state_root

        directory = default_quorum_state_root() / "readiness"
        if directory.is_dir():
            for entry in directory.iterdir():
                if entry.is_file():
                    entry.unlink(missing_ok=True)
    except OSError:
        pass


def probe(member):
    from .adapters import subscription_only_env

    argv = {
        "codex": ["codex", "login", "status"],
        "claude": ["claude", "auth", "status", "--json"],
    }.get(member)
    if not argv:
        return status(member)
    state = "unknown"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run(
                argv,
                cwd=tmp,
                env=subscription_only_env(member),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
        raw = (p.stderr + p.stdout).lower()
        if any(x in raw for x in ("not logged in", "not signed in", "login required", "expired")):
            state = "auth_required"
        elif member == "claude":
            auth = json.loads(p.stdout).get("loggedIn")
            if isinstance(auth, bool):
                state = "signed_in" if auth else "auth_required"
        elif p.returncode == 0 and "logged in" in raw:
            state = "signed_in"
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        pass
    if status(member) not in {"quota_exhausted", "rate_limited"}:
        record(member, state)
    return status(member)
