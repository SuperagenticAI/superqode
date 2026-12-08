"""Zero-harness, subscription-only native CLI adapters (US, European, and Chinese labs).

SuperQode Quorum never extracts, stores, or proxies vendor OAuth tokens, and
never bills pay-per-token API keys by default. It invokes the unmodified
official CLI binary already installed on PATH with paid API-key environment
variables stripped from the child process so each CLI uses its native
subscription authentication.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

NATIVE_CLI_COMMANDS: dict[str, list[str]] = {
    # US Frontier Labs
    "antigravity": ["agy", "-p", "{prompt}", "--output-format", "text", "--sandbox"],
    "gemini": ["gemini", "-p", "{prompt}"],
    "grok": ["grok", "-p", "{prompt}", "--output-format", "plain"],
    "codex": ["codex", "exec", "{prompt}"],
    "claude": ["claude", "-p", "{prompt}", "--output-format", "text"],
    "copilot": ["copilot", "-p", "{prompt}", "-s"],
    "kiro": ["kiro-cli", "chat", "--no-interactive", "{prompt}"],
    "muse": ["muse", "exec", "{prompt}"],
    # European & Independent Subscription CLIs
    "junie": ["junie", "{prompt}"],
    "opencode": ["opencode", "run", "{prompt}"],
    "amp": ["amp", "-x", "{prompt}"],
    "droid": ["droid", "exec", "{prompt}"],
    # Chinese Frontier Labs
    "qoder": ["qodercli", "-p", "{prompt}"],
    "qwen": ["qwen", "-p", "{prompt}", "-o", "text"],
    "kimi": ["kimi", "-p", "{prompt}"],
    "mcode": ["mcode", "exec", "{prompt}"],
    "zcode": ["zcode", "-p", "{prompt}"],
}

MODEL_FAMILY: dict[str, str] = {
    "antigravity": "google",
    "gemini": "google",
    "grok": "xai",
    "codex": "openai",
    "claude": "anthropic",
    "copilot": "microsoft",
    "kiro": "amazon",
    "muse": "meta",
    "junie": "jetbrains",
    "opencode": "opencode",
    "amp": "sourcegraph",
    "droid": "factory",
    "qoder": "alibaba",
    "qwen": "alibaba",
    "kimi": "moonshot",
    "mcode": "minimax",
    "zcode": "zhipu",
}

# Paid pay-per-token API key variables stripped from child CLI environments so
# Quorum never triggers surprise API billing instead of native subscriptions.
BLOCKED_API_KEY_ENV_VARS: frozenset[str] = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "XAI_API_KEY",
        "DEEPSEEK_API_KEY",
        "MINIMAX_API_KEY",
        "MOONSHOT_API_KEY",
        "KIMI_API_KEY",
        "DASHSCOPE_API_KEY",
        "QWEN_API_KEY",
        "ZAI_API_KEY",
        "ZHIPUAI_API_KEY",
        "OPENROUTER_API_KEY",
        "KIRO_API_KEY",
        "JUNIE_API_KEY",
        "AMP_API_KEY",
        "FACTORY_API_KEY",
    }
)


@dataclass
class DetectedCLI:
    member_id: str
    binary: str
    path: str
    family: str


def detect_exposed_api_keys(env: Mapping[str, str] | None = None) -> list[str]:
    """Return sorted list of paid API key env vars currently set in the shell."""
    source = os.environ if env is None else env
    return sorted(k for k in BLOCKED_API_KEY_ENV_VARS if str(source.get(k) or "").strip())


def subscription_only_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a child-process environment with all paid API key vars stripped."""
    source = os.environ if env is None else env
    return {k: v for k, v in source.items() if k not in BLOCKED_API_KEY_ENV_VARS}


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
    """Invoke an installed official coding-agent CLI strictly in subscription-only mode."""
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
        env=subscription_only_env(),
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if proc.returncode != 0 and not proc.stdout.strip():
        raise RuntimeError(
            f"{member_id} exited with code {proc.returncode}: {proc.stderr.strip()[:400]}"
        )
    return proc.stdout.strip() or proc.stderr.strip()
