"""Local Quorum execution policy and explicit, content-free sharing projection."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile

DENIED = "Quorum network access is off. External agents and repository checks cannot guarantee offline execution. Preview and inspect saved work locally."


def policy(root: Path, state_root=None, *, change=None) -> dict:
    from .engine import default_quorum_state_root, _repo_storage_key

    base = Path(state_root or default_quorum_state_root())
    folder = base / "privacy"
    path = folder / _repo_storage_key(Path(root).resolve())
    forced = os.environ.get("SUPERQODE_QUORUM_NETWORK", "selected") != "selected"
    if change is not None and not (forced and change == "selected"):
        if change not in ("deny", "selected"):
            raise ValueError("Choose deny or selected")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as stream:
            stream.write(change)
        os.replace(stream.name, path)
    try:
        value = path.read_text().strip()
    except FileNotFoundError:
        value = "selected"
    denied = forced or value != "selected"
    return {
        "network": "deny" if denied else "selected",
        "locked": forced,
        "execution_allowed": not denied,
        "network_isolated": False,
        "notice": DENIED
        if denied
        else "Selected agents and checks can use the network. Vendor CLIs may send code, proposals and check results.",
        "retention": "Private run files stay on this computer until deleted. Separate exports, backups, provider records and applied changes remain.",
    }


def require_execution(root, state_root=None):
    if not policy(root, state_root)["execution_allowed"]:
        raise ValueError(DENIED)


def locator(root, run_id):
    key = hashlib.sha256(os.fsencode(Path(root).resolve())).hexdigest()[:24]
    return f"sqrun-v1.{key}.{run_id}"


def resolve_id(root, value):
    if value.startswith("sqrun-"):
        name = value.rsplit(".", 1)[-1]
        if not name.startswith("wfr-") or value != locator(root, name):
            raise ValueError("Open this run in its original project checkout.")
        return name
    return value


def usage(data):
    planner = int((data.get("team") or {}).get("planner_calls") or 0)
    spent = int(data.get("provider_calls") or 0) + planner
    cap = int(data.get("max_provider_calls") or 0) + planner
    return dict(planner=planner, used=spent, limit=cap, remaining=max(0, cap - spent), cost=None)


def public_summary(data):
    """Only closed enums, counts and booleans. No IDs, paths, prompts or vendor text."""
    status = data.get("status")
    if status not in ("running", "paused", "completed", "completed_with_dissent", "failed"):
        status = "unknown"
    return {
        "schema": "superqode.quorum-summary/1",
        "status": status,
        "calls": usage(data),
        "stages": len(data.get("stages", [])),
        "repairs": len(data.get("repair_history", [])),
        **{
            k: data.get(k) is True
            for k in ("reviewed", "verified", "applied", "evidence_stale", "release_ready")
        },
    }
