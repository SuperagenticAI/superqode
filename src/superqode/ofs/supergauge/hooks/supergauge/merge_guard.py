#!/usr/bin/env python3
"""SuperGauge merge guard for an OFS 0.2.0 hook source (format: cursor).

Reads a beforeShellExecution request as JSON on stdin and prints
{"permission": "allow" | "deny", ...}. Commands that do not start with a
guarded prefix are allowed untouched. A guarded command (default: "gh pr merge",
"git push") is allowed only when the pinned checker passes --require-ship on
the record for the current candidate and that record is fresh. Every other
outcome denies (fail closed).

Configuration (environment):
  SUPERGAUGE_CHECK        path to the pinned conformance/check.py (required)
  SUPERGAUGE_RECORD       path to the candidate's AQR (required)
  SUPERGAUGE_CANDIDATE    expected subject.candidate.id (required: stale-evidence guard)
  SUPERGAUGE_LEVEL        minimum level, default L2
  SUPERGAUGE_PROFILE      profile id or "auto", default auto
  SUPERGAUGE_KEYRING      keyring for --verify-signature --require-verified-signature
  SUPERGAUGE_MAX_AGE_MINUTES  reject records older than this
  SUPERGAUGE_GUARDED      comma-separated command prefixes

Stdlib only. Not tested against any particular runtime's hook executor; check
the runtime's hook documentation for the exact request and response fields.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

DEFAULT_GUARDED = ("gh pr merge", "git push")


def deny(reason: str) -> dict:
    return {
        "permission": "deny",
        "userMessage": f"SuperGauge merge guard: {reason}",
        "agentMessage": f"Blocked by SuperGauge: {reason}. Fix the candidate and re-run the verify stage; do not edit the record.",
    }


def decide(command: str, env: dict[str, str], now: datetime | None = None) -> dict:
    guarded = tuple(p.strip() for p in env.get("SUPERGAUGE_GUARDED", "").split(",") if p.strip()) or DEFAULT_GUARDED
    if not any(command.strip().startswith(prefix) for prefix in guarded):
        return {"permission": "allow"}
    for name in ("SUPERGAUGE_CHECK", "SUPERGAUGE_RECORD", "SUPERGAUGE_CANDIDATE"):
        if not env.get(name):
            return deny(f"{name} is not set")
    try:
        with open(env["SUPERGAUGE_RECORD"], encoding="utf-8") as handle:
            record = json.load(handle)
        candidate = record["subject"]["candidate"]["id"]
        emitted = datetime.fromisoformat(record["emitted_at"].replace("Z", "+00:00"))
    except Exception as exc:  # unreadable or incomplete record
        return deny(f"record unreadable or incomplete ({type(exc).__name__})")
    if candidate != env["SUPERGAUGE_CANDIDATE"]:
        return deny(f"stale evidence: record is for {candidate}, not {env['SUPERGAUGE_CANDIDATE']}")
    if env.get("SUPERGAUGE_MAX_AGE_MINUTES"):
        age = ((now or datetime.now(timezone.utc)) - emitted).total_seconds() / 60
        if age > int(env["SUPERGAUGE_MAX_AGE_MINUTES"]):
            return deny(f"stale evidence: record is {int(age)} minutes old")
    argv = [
        sys.executable, env["SUPERGAUGE_CHECK"], env["SUPERGAUGE_RECORD"],
        "--level", env.get("SUPERGAUGE_LEVEL", "L2"), "--require-ship",
        "--profile", env.get("SUPERGAUGE_PROFILE", "auto"), "--json",
    ]
    if env.get("SUPERGAUGE_KEYRING"):
        argv += ["--verify-signature", env["SUPERGAUGE_KEYRING"], "--require-verified-signature"]
    proc = subprocess.run(argv, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        try:
            report = json.loads(proc.stdout)
            why = (report.get("release") or {}).get("blockers") or (report.get("profile_floors") or {}).get("failures") or report.get("malformed") or []
            detail = why[0] if why else f"checker exited {proc.returncode}"
        except json.JSONDecodeError:
            detail = f"checker exited {proc.returncode}"
        return deny(detail)
    return {"permission": "allow", "userMessage": "SuperGauge: release permitted for this candidate."}


def main() -> int:
    try:
        request = json.load(sys.stdin)
        command = str(request.get("command", ""))
    except Exception:
        print(json.dumps(deny("hook request was not JSON")))
        return 0
    print(json.dumps(decide(command, dict(os.environ))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
