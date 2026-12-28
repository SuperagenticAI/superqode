"""Translate control operations into saos-vm lifecycle and SSH commands."""

from __future__ import annotations

import base64
from collections.abc import Callable
import json
import os
import re
import shlex
import time
from typing import Any
from uuid import uuid4

from .superagentos import EventHandler, PROTOCOL, SuperagentOSError, identifier

# These scripts run exclusively inside the guest. The original filtered tree is
# a private Git baseline. Never unpack over an existing workspace.
_IMPORT = """
import pathlib, subprocess, sys, tarfile
space = sys.argv[1]
root = pathlib.Path('/work') / space
if not root.exists():
    subprocess.run(['saos','space','create',space],check=True)
if root.is_symlink() or any(root.iterdir()):
    sys.exit('Choose an empty, dedicated Agent Space')
with tarfile.open(fileobj=sys.stdin.buffer, mode='r|gz') as archive:
    for entry in archive:
        if not entry.isfile() or '.git' in pathlib.Path(entry.name).parts:
            sys.exit('Invalid archive member')
        archive.extract(entry,root,filter='data')
def git(*args):
    subprocess.run(['git',*args],cwd=root,check=True)
git('init','-q')
git('add','-f','.')
git('-c','user.name=Quorum','-c','user.email=quorum@localhost','commit','-qm','baseline','--allow-empty')
git('tag','quorum-base')
"""
_DIFF = """
import json, subprocess
def git(*args):
    return subprocess.check_output(['git', *args]).decode()
git('add','-A')
print(json.dumps(dict(diff=git('diff','--cached','--no-renames','--binary','quorum-base','--'),
    files_changed=git('diff','--cached','--name-only','-z','quorum-base','--').split('\\0')[:-1],
    checkpoints=[],trace_jsonl='')))
"""


def vm_request(
    op: str,
    p: dict[str, Any],
    run: Callable[..., tuple[int, bytes, bytes]],
    on_event: EventHandler | None,
    vm_cli: str,
) -> dict:
    machine = p.get("machine", os.getenv("SAOS_MACHINE", ""))

    def checked(args: list[str], data: bytes = b"") -> str:
        code, out, err = run(args, data)
        if code:
            raise SuperagentOSError(
                f"saos-vm {args[0]} failed: {err.decode(errors='replace')[:500]}"
            )
        return out.decode()

    def status(name: str) -> dict:
        raw = checked(["status", identifier(name)])
        try:
            row = json.loads(raw)
        except ValueError:
            row = {}
            for key, pattern in (("power", "running|stopped"), ("network", "offline|nat")):
                if match := re.search(rf"\b({pattern})\b", raw.lower()):
                    row[key] = match[1]
        if not isinstance(row, dict):
            raise SuperagentOSError("Expected saos-vm status with power and network.")
        return {"id": name, "name": name, **row}

    if op in {"ping", "list"}:
        if machine:
            machines = [status(machine)]
        else:
            # The KVM contract has no global enumeration operation.
            import shutil

            if not shutil.which(vm_cli):
                raise SuperagentOSError("Install saos-vm and set SAOS_MACHINE.")
            machines = []
        return {"protocol": PROTOCOL} if op == "ping" else {"machines": machines}
    if op == "status":
        return status(machine)
    if op in {"start", "stop", "ephemeral_destroy"}:
        checked(["up" if op == "start" else "down", machine])
        return {}
    if op == "ephemeral_create":
        name = "verify-" + uuid4().hex[:12]
        checked(["up", name])
        return {"machine": name}
    if op == "push_bundle":
        command = shlex.join(["python3", "-I", "-c", _IMPORT, identifier(p["space"])])
        checked(["ssh", machine, command], base64.b64decode(p["bundle_b64"], validate=True))
        return {}
    if op == "pull_diff":
        command = (
            "cd /work/"
            + identifier(p["space"])
            + " && "
            + shlex.join(["python3", "-I", "-c", _DIFF])
        )
        return json.loads(checked(["ssh", machine, command]))
    if op != "exec":
        raise SuperagentOSError("Unknown saos-vm operation.")
    env = [f"{key}={value}" for key, value in p.get("env", {}).items()]
    command = shlex.join(["timeout", str(p["timeout_sec"]), "env", *env, *p["argv"]])
    if p.get("cwd"):
        command = "cd " + shlex.quote(p["cwd"]) + " && " + command
    start = time.monotonic()
    code, out, err = run(
        ["ssh", machine, command], base64.b64decode(p.get("stdin_b64", ""), validate=True)
    )
    if on_event:
        for key, chunk in (("stdout", out), ("stderr", err)):
            if chunk:
                on_event(key, chunk)
    return dict(
        exit_code=code,
        stdout=out.decode(errors="replace"),
        stderr=err.decode(errors="replace"),
        duration_ms=int((time.monotonic() - start) * 1000),
        timed_out=code == 124,
    )
