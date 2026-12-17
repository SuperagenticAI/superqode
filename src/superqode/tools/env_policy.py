"""Shell environment policy: keep secrets out of spawned commands.

Filtering the environment passed to model-initiated commands means a
prompt-injected ``env`` or ``printenv`` can't exfiltrate API keys.
Opt-in, to preserve existing workflows:

- ``SUPERQODE_SHELL_ENV_POLICY`` unset/``inherit`` — full environment
  (today's behavior).
- ``SUPERQODE_SHELL_ENV_POLICY=filter-secrets`` — drop variables whose
  names look secret-bearing (``*KEY*``, ``*TOKEN*``, ``*SECRET*``,
  ``*PASSWORD*``, ``*CREDENTIAL*``, ``*AUTH*``...), except a small set the
  agent legitimately needs and anything listed in
  ``SUPERQODE_SHELL_ENV_ALLOW`` (comma-separated names).
"""

from __future__ import annotations

import os
import re
from typing import Dict, Optional

from superqode.herdr import child_env

POLICY_ENV = "SUPERQODE_SHELL_ENV_POLICY"
ALLOW_ENV = "SUPERQODE_SHELL_ENV_ALLOW"

_SECRET_NAME_RE = re.compile(
    r"(API_?KEY|ACCESS_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|PRIVATE_?KEY|AUTH)",
    re.IGNORECASE,
)

# Never filtered: these aren't credentials even though they match patterns
# loosely, or the toolchain breaks without them.
_ALWAYS_KEEP = {
    "SSH_AUTH_SOCK",  # agent socket path, not a secret value
}


def is_secret_name(name: str) -> bool:
    """True when ``name`` looks like a credential-bearing key."""
    return bool(name) and bool(_SECRET_NAME_RE.search(name))


def env_policy() -> str:
    try:
        from superqode.governance import active_governance

        bundle = active_governance()
        if bundle is not None and bundle.shell_env:
            return bundle.shell_env.strip().lower()
    except Exception:
        pass
    return os.environ.get(POLICY_ENV, "").strip().lower() or "inherit"


def _allowlist() -> set:
    raw = os.environ.get(ALLOW_ENV, "")
    return {part.strip() for part in raw.split(",") if part.strip()}


def build_shell_env(base: Optional[Dict[str, str]] = None) -> Optional[Dict[str, str]]:
    """Environment for model-spawned shell commands.

    Returns None under the default inherit policy (callers pass env=None so
    the child inherits, preserving exact current behavior), or a filtered
    copy under ``filter-secrets``. Herdr pane variables are always removed.
    """
    if any(key.startswith("HERDR_") for key in (os.environ if base is None else base)):
        base = child_env(base)
    # App-owned decision credentials are not a shell credential, even when a
    # developer deliberately inherits their ordinary command environment.
    source = os.environ if base is None else base
    if "SUPERQODE_SYSTEMONE_API_KEY" in source:
        base = {
            name: value for name, value in source.items() if name != "SUPERQODE_SYSTEMONE_API_KEY"
        }
    policy = env_policy()
    if policy in ("inherit", "off", "none", ""):
        env = None if base is None else dict(base)
    else:
        source = dict(base) if base is not None else dict(os.environ)
        if policy != "filter-secrets":
            env = source
        else:
            allow = _allowlist() | _ALWAYS_KEEP
            env = {
                name: value
                for name, value in source.items()
                if name in allow or not _SECRET_NAME_RE.search(name)
            }
    from superqode.factory.protection import worker_environment

    return worker_environment(env)


__all__ = ["ALLOW_ENV", "POLICY_ENV", "build_shell_env", "env_policy", "is_secret_name"]
