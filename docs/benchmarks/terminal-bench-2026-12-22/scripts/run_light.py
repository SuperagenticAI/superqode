#!/usr/bin/env python3
"""Run two Terminal-Bench tasks across SuperQode WorkBench and four pinned comparator harnesses.

Published reproduction variant: comparator versions are pinned to the exact
versions achieved in the 2026-12-22 run (see ../manifest.json).
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JOBS = ROOT / "jobs"
STATUS = ROOT / "status.txt"
RESULTS = ROOT / "results.csv"
TOKEN = (ROOT / "gateway.token").read_text().strip()
TASKS = ("fix-git", "git-multibranch")
AGENTS = ("sq", "codex", "pi", "grok", "opencode")
BASE = "http://host.docker.internal:18765"


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_status(state: str, detail: str) -> None:
    done = 0
    if RESULTS.exists():
        with RESULTS.open() as handle:
            done = max(0, sum(1 for _ in handle) - 1)
    STATUS.write_text(f"{utc()} {state}\n{done}/10 {detail}\n")


def spend() -> str:
    meter = ROOT / "meter.jsonl"
    total = 0.0
    if meter.exists():
        for line in meter.read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            total = float(row.get("spent_usd") or total)
    return f"{total:.4f}"


def harbor_cmd(task: str, agent: str) -> list[str]:
    trial = f"{task}-{agent}"
    base = f"{BASE}/t/{trial}/v1"
    cmd = [
        "harbor",
        "run",
        "-d",
        "terminal-bench/terminal-bench-2-1",
        "-i",
        f"terminal-bench/{task}",
        "-k",
        "1",
        "-n",
        "1",
        "-y",
        "-o",
        str(JOBS),
        "--job-name",
        trial,
        "--allow-agent-host",
        "host.docker.internal",
        "--agent-setup-timeout-multiplier",
        "3",
        "-m",
        "openai/qwen4-35b-a3b",
        "--ae",
        f"OPENAI_API_KEY={TOKEN}",
        "--ae",
        f"OPENAI_BASE_URL={base}",
    ]
    if agent == "sq":
        cmd += [
            "-a",
            "acp",
            "--ak",
            f"registry_entry_path={ROOT / 'agent.json'}",
            "--ak",
            "auth_policy=disabled",
            "--ak",
            "permission_mode=allow",
            "--mounts",
            json.dumps(
                [
                    {
                        "type": "bind",
                        "source": str(ROOT / "superqode-2.50.1+workbench.1-py3-none-any.whl"),
                        "target": "/opt/sq/superqode-2.50.1+workbench.1-py3-none-any.whl",
                        "read_only": True,
                    },
                    {
                        "type": "bind",
                        "source": str(ROOT / "run-acp.sh"),
                        "target": "/opt/sq/run-acp.sh",
                        "read_only": True,
                    },
                ]
            ),
            "--ae",
            "SUPERQODE_ACP_SPEC=template:workbench",
            "--ae",
            "SUPERQODE_ACP_PROVIDER=openai",
            "--ae",
            "SUPERQODE_ACP_MODEL=qwen4-35b-a3b",
            "--ae",
            "HLB_CONTEXT_WINDOW=1000000",
            "--ae",
            "HLB_MAX_OUTPUT_TOKENS=8192",
            "--ae",
            "HLB_REASONING_EFFORT=high",
        ]
    elif agent == "codex":
        cmd += [
            "-a",
            "codex",
            "--ak",
            "version=0.179.0",
            "--ak",
            "reasoning_effort=high",
            "--ak",
            "web_search=disabled",
        ]
    elif agent == "pi":
        cmd += [
            "-a",
            "pi",
            "--ak",
            "version=1.11.0",
            "--ak",
            "thinking=high",
            "--ak",
            "model_api=openai-completions",
        ]
    elif agent == "grok":
        overlay = {
            "model": {
                "qwen4-35b-a3b": {
                    "base_url": base,
                    "api_backend": "responses",
                }
            }
        }
        cmd += [
            "-a",
            "grok-build",
            "--ak",
            "version=1.0.116",
            "--ak",
            "reasoning_effort=high",
            "--ak",
            "disable_web_search=true",
            "--ak",
            "grok_config=" + json.dumps(overlay, separators=(",", ":")),
        ]
    elif agent == "opencode":
        cmd += ["-a", "opencode", "--ak", "version=1.19.6"]
    else:
        raise ValueError(agent)
    return cmd


def find_result(job_name: str) -> Path | None:
    job = JOBS / job_name
    if not job.exists():
        return None
    trial_results = sorted(path for path in job.rglob("result.json") if path.parent != job)
    if trial_results:
        return trial_results[-1]
    matches = sorted(job.rglob("result.json"))
    return matches[-1] if matches else None


def reward_of(path: Path | None) -> tuple[str, str]:
    if path is None:
        return "missing", ""
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return "bad-result", ""
    reward = data.get("reward")
    if reward is None:
        verifier = data.get("verifier_result") or {}
        if isinstance(verifier, dict):
            reward = verifier.get("reward")
            rewards = verifier.get("rewards")
            if reward is None and isinstance(rewards, dict):
                reward = rewards.get("reward")
    if reward is None:
        return "invalid", ""
    try:
        value = float(reward)
    except (TypeError, ValueError):
        return "invalid", str(reward)
    return ("pass" if value >= 1 else "fail"), str(value)


def main() -> None:
    JOBS.mkdir(exist_ok=True)
    if not RESULTS.exists():
        with RESULTS.open("w", newline="") as handle:
            csv.writer(handle).writerow(
                ["trial", "task", "agent", "outcome", "reward", "seconds", "harbor_rc", "result"]
            )
    finished = set()
    if RESULTS.exists():
        with RESULTS.open() as handle:
            for row in csv.DictReader(handle):
                finished.add(row["trial"])

    for task in TASKS:
        for agent in AGENTS:
            trial = f"{task}-{agent}"
            if trial in finished:
                continue
            if (ROOT / "STOP").exists():
                write_status("stopped", f"STOP before {trial} spend_usd={spend()}")
                return
            write_status("running", f"starting {trial} spend_usd={spend()}")
            log = ROOT / "logs" / f"{trial}.log"
            started = time.time()
            with log.open("w") as handle:
                proc = subprocess.run(
                    harbor_cmd(task, agent),
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    cwd=str(ROOT),
                    env={**os.environ, "DOCKER_CONTEXT": "desktop-linux"},
                )
            elapsed = round(time.time() - started, 1)
            result = find_result(trial)
            outcome, reward = reward_of(result)
            if proc.returncode != 0 and outcome == "missing":
                outcome = "error"
            with RESULTS.open("a", newline="") as handle:
                csv.writer(handle).writerow(
                    [
                        trial,
                        task,
                        agent,
                        outcome,
                        reward,
                        elapsed,
                        proc.returncode,
                        str(result) if result else "",
                    ]
                )
            write_status("running", f"finished {trial} {outcome} spend_usd={spend()}")
    write_status("done", f"complete spend_usd={spend()}")


if __name__ == "__main__":
    main()
