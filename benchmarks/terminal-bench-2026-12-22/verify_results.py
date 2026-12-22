#!/usr/bin/env python3
"""Verify the published 35-trial Terminal-Bench comparison from raw evidence.

Checks, in order:
1. SHA-256 of every evidence file against manifest.json.
2. Each trial's outcome recomputed from its result.json verifier reward
   (>=1 pass, <1 fail, missing reward invalid) matches the published CSV.
3. Task refs/checksums and harness versions in every result.json match the
   frozen manifest.
4. Leaderboard totals recomputed from the CSVs match the published report.

Run:  python3 verify_results.py
Exits non-zero on any mismatch. No network, no credentials required.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

EXPECTED_TOTALS = {
    # agent label in raw files -> (light passes, block1 passes, block1 invalid)
    "sq": (2, 2, 1),
    "codex": (2, 1, 0),
    "pi": (2, 0, 0),
    "grok": (2, 1, 0),
    "opencode": (2, 0, 0),
}


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def outcome_of(result: dict) -> str:
    verifier = result.get("verifier_result") or {}
    reward = verifier.get("reward")
    if reward is None and isinstance(verifier.get("rewards"), dict):
        reward = verifier["rewards"].get("reward")
    if reward is None:
        return "invalid"
    try:
        value = float(reward)
    except (TypeError, ValueError):
        return "invalid"
    return "pass" if value >= 1 else "fail"


def main() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text())

    # 1. Evidence integrity.
    for rel, digest in manifest["evidence_sha256"].items():
        path = ROOT / rel
        if not path.is_file():
            fail(f"missing evidence file {rel}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != digest:
            fail(f"hash mismatch for {rel}")
    print(f"OK: {len(manifest['evidence_sha256'])} evidence files match manifest hashes")

    # 2+3. Per-trial outcome, task pinning, versions.
    version_by_agent = {
        "sq": manifest["versions"]["superqode"],
        "codex": manifest["versions"]["codex"],
        "pi": manifest["versions"]["pi"],
        "grok": manifest["versions"]["grok-build"],
        "opencode": manifest["versions"]["opencode"],
    }
    totals: dict[str, dict[str, int]] = {}
    n = 0
    for study in ("light", "block1"):
        rows = list(csv.DictReader((ROOT / f"results-{study}.csv").open()))
        for row in rows:
            n += 1
            trial = row["trial"]
            result = json.loads((ROOT / row["result"]).read_text())
            got = outcome_of(result)
            if got != row["outcome"]:
                fail(f"{trial}: recomputed {got}, CSV says {row['outcome']}")
            task = result["task_id"]["name"]
            frozen = manifest["tasks"][task]
            if result["task_id"]["ref"] != frozen["ref"]:
                fail(f"{trial}: task ref differs from frozen manifest")
            if result["task_checksum"] != frozen["checksum"]:
                fail(f"{trial}: task checksum differs from frozen manifest")
            agent = row["agent"]
            got_ver = (result.get("agent_info") or {}).get("version")
            if got_ver != version_by_agent[agent]:
                fail(f"{trial}: version {got_ver} != pinned {version_by_agent[agent]}")
            bucket = totals.setdefault(agent, {"light": 0, "block1": 0, "invalid": 0})
            if got == "pass":
                bucket[study] += 1
            elif got == "invalid" and study == "block1":
                bucket["invalid"] += 1
    if n != 35:
        fail(f"expected 35 trials, found {n}")
    print(f"OK: {n} trials recomputed; outcomes, task pins and versions all match")

    # 4. Leaderboard totals.
    for agent, (light, block1, invalid) in EXPECTED_TOTALS.items():
        bucket = totals[agent]
        if (bucket["light"], bucket["block1"], bucket["invalid"]) != (light, block1, invalid):
            fail(
                f"{agent}: recomputed {bucket}, expected light={light} block1={block1} invalid={invalid}"
            )
    passes = sum(b["light"] + b["block1"] for b in totals.values())
    print("OK: leaderboard totals match the published report")
    print(f"\nCombined: {passes}/35 passes ({passes / 35:.0%})")
    for agent, bucket in sorted(totals.items(), key=lambda kv: -(kv[1]["light"] + kv[1]["block1"])):
        label = manifest["label_mapping"].get(agent, agent)
        total = bucket["light"] + bucket["block1"]
        extra = f" (+{bucket['invalid']} invalid)" if bucket["invalid"] else ""
        print(
            f"  {label:<12} light {bucket['light']}/2  block1 {bucket['block1']}/5  combined {total}/7{extra}"
        )


if __name__ == "__main__":
    main()
