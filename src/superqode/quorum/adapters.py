"""Zero-harness native CLI adapters (Claude Code, Codex, Gemini, OpenCode).

SuperQode Quorum never extracts, stores, or proxies vendor OAuth tokens.
It invokes the unmodified official CLI binary already installed on PATH,
letting each vendor CLI own its own authentication, loop, and tools.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

NATIVE_CLI_COMMANDS: dict[str, list[str]] = {
    "antigravity": ["agy", "-p", "{prompt}", "--output-format", "text", "--sandbox"],
    "claude": ["claude", "-p", "{prompt}", "--output-format", "text"],
    "codex": ["codex", "exec", "{prompt}"],
    "gemini": ["gemini", "-p", "{prompt}"],
    "grok": ["grok", "-p", "{prompt}", "--output-format", "plain"],
    "opencode": ["opencode", "run", "{prompt}"],
}

MODEL_FAMILY: dict[str, str] = {
    "antigravity": "google",
    "claude": "anthropic",
    "codex": "openai",
    "gemini": "google",
    "grok": "xai",
    "opencode": "opencode",
}


@dataclass
class DetectedCLI:
    member_id: str
    binary: str
    path: str
    family: str


def detect_native_clis() -> list[DetectedCLI]:
    """Detect installed official coding-agent CLIs on PATH."""
    found: list[DetectedCLI] = []
    for member_id, template in NATIVE_CLI_COMMANDS.items():
        binary = template[0]
        resolved = shutil.which(binary)
        if resolved:
            found.append(
                DetectedCLI(
                    member_id=member_id,
                    binary=binary,
                    path=resolved,
                    family=MODEL_FAMILY.get(member_id, member_id),
                )
            )
    return found


def has_model_diversity(members: list[str]) -> bool:
    """Return True if members span at least two distinct model families."""
    families = {MODEL_FAMILY.get(m, m) for m in members}
    return len(families) >= 2


Invoker = Callable[[str, str, Path, int], str]


def invoke_native_cli(
    member_id: str,
    prompt: str,
    cwd: Path,
    timeout_s: int = 180,
) -> str:
    """Invoke an installed official coding-agent CLI directly with no custom harness."""
    template = NATIVE_CLI_COMMANDS.get(member_id)
    if template is None:
        raise ValueError(
            f"Unsupported native CLI member {member_id!r}. "
            f"Supported: {', '.join(sorted(NATIVE_CLI_COMMANDS))}"
        )
    binary = template[0]
    if shutil.which(binary) is None:
        raise FileNotFoundError(
            f"CLI binary {binary!r} not found on PATH. Install and authenticate it first."
        )

    argv = [part.replace("{prompt}", prompt) for part in template]
    proc = subprocess.run(
        argv,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if proc.returncode != 0 and not proc.stdout.strip():
        raise RuntimeError(
            f"{member_id} exited with code {proc.returncode}: {proc.stderr.strip()[:400]}"
        )
    return proc.stdout.strip() or proc.stderr.strip()
