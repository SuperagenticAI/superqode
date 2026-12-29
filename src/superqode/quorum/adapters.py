"""Zero-harness, subscription-only native CLI adapters with enforced read-only isolation.

SuperQode Quorum never extracts, stores, or proxies vendor OAuth tokens, and
never bills pay-per-token API keys. It reuses ``superqode.providers.subscription_env``
to strip all diverting API-key and provider-override variables across vendors,
strips private Superagent/SpecMem env vars, passes vendor read-only/plan flags,
and rejects any non-zero exit code even when stdout looks valid.
"""

from __future__ import annotations

import re
import hashlib
import os
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from superqode.providers.subscription_env import (
    VENDOR_API_KEY_ENVS,
    subscription_child_env,
)

from .ballot import canonical_member_id

NATIVE_CLI_COMMANDS: dict[str, list[str]] = {
    # US Frontier Labs (read-only / plan flags enforced at CLI boundary)
    "antigravity": [
        "agy",
        "-p",
        "{prompt}",
        "--output-format",
        "text",
        "--sandbox",
        "--mode",
        "plan",
        "--settings",
        '{"permissions":{"deny":["command(*)"]}}',
    ],
    "gemini": ["gemini", "-p", "{prompt}"],
    "grok": [
        "grok",
        "-p",
        "{prompt}",
        "--output-format",
        "plain",
        "--permission-mode",
        "plan",
        "--tools",
        "Read,Glob,Grep",
        "--no-memory",
        "--no-subagents",
    ],
    # Review snapshots intentionally exclude .git and the original worktree.
    "codex": ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "{prompt}"],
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
    "qwen": ["qwen", "--approval-mode", "plan", "-o", "text", "{prompt}"],
    "kimi": ["kimi", "-p", "{prompt}", "--output-format", "stream-json"],
    "mcode": ["mcode", "exec", "{prompt}"],
    "zcode": ["zcode", "-p", "{prompt}"],
}

# Writable variants used ONLY by an explicitly authorized single writer inside a
# Quorum workflow stage. Reviewers always use the read-only templates above.
WRITABLE_CLI_COMMANDS: dict[str, list[str]] = {
    "antigravity": ["agy", "-p", "{prompt}", "--output-format", "text"],
    "gemini": ["gemini", "-p", "{prompt}", "--yolo"],
    "grok": [
        "grok",
        "-p",
        "{prompt}",
        "--output-format",
        "plain",
        "--permission-mode",
        "bypassPermissions",
    ],
    "codex": ["codex", "exec", "--skip-git-repo-check", "--sandbox", "workspace-write", "{prompt}"],
    "claude": ["claude", "-p", "{prompt}", "--permission-mode", "acceptEdits"],
    "copilot": ["copilot", "-p", "{prompt}", "--allow-all-tools", "-s"],
    "kiro": ["kiro-cli", "chat", "--no-interactive", "{prompt}"],
    "muse": ["muse", "exec", "{prompt}"],
    "junie": ["junie", "{prompt}"],
    "opencode": ["opencode", "run", "{prompt}"],
    "amp": ["amp", "-x", "{prompt}"],
    "droid": ["droid", "exec", "--auto", "high", "{prompt}"],
    "qoder": ["qodercli", "-p", "{prompt}"],
    "qwen": ["qwen", "--approval-mode", "auto-edit", "-o", "text", "{prompt}"],
    "kimi": ["kimi", "-p", "{prompt}", "--output-format", "stream-json"],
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

# Union of all vendor diverting API/provider keys from subscription_env.py plus
# additional known API keys and private Superagent/SpecMem runtime env vars.
_EXTRA_BLOCKED_VARS: frozenset[str] = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "OPENAI_BASE_URL",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "XAI_API_KEY",
        "GROK_CODE_XAI_API_KEY",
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
        "JETBRAINS_API_KEY",
        "AMP_API_KEY",
        "FACTORY_API_KEY",
        "META_API_KEY",
        "AI_GATEWAY_API_KEY",
        # Never leak another Superagent's private SpecMem database or scope into a reviewer.
        "SUPERQODE_SPECMEM_DB",
        "SUPERQODE_SUPERAGENT_ID",
        "SUPERQODE_SUPERAGENT_REPO_ID",
        "SUPERQODE_SUPERAGENT_SCOPES",
        "SUPERQODE_MEMORY_ENABLED",
    }
)

BLOCKED_API_KEY_ENV_VARS: frozenset[str] = _EXTRA_BLOCKED_VARS | frozenset(
    key for keys in VENDOR_API_KEY_ENVS.values() for key in keys
)


class UnverifiedRouteError(RuntimeError):
    """Raised when a Quorum seat's subscription-only route cannot be affirmatively verified."""


class IsolationViolationError(RuntimeError):
    """Raised when a reviewer attempts to modify files inside its isolated snapshot."""


class InvocationCancelled(RuntimeError):
    """Raised when an in-flight native CLI invocation is cancelled by the caller."""


class NativeCLIError(RuntimeError):
    """A native CLI invocation failed.

    ``kind`` classifies the vendor failure so the UI can show the right guidance:
    ``quota_exhausted`` (subscription usage used up), ``rate_limited`` (transient),
    ``auth_required`` (vendor CLI not signed in), or ``cli_error`` (anything else).
    """

    def __init__(
        self,
        message: str,
        *,
        kind: str = "cli_error",
        member_id: str = "",
        returncode: int = 0,
        detail: str = "",
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.member_id = member_id
        self.returncode = returncode
        self.detail = detail


_VENDOR_NAMES: dict[str, str] = {
    "antigravity": "Antigravity",
    "gemini": "Gemini",
    "grok": "Grok",
    "codex": "Codex",
    "claude": "Claude",
    "copilot": "GitHub Copilot",
    "kiro": "Kiro",
    "muse": "Muse",
    "junie": "Junie",
    "opencode": "OpenCode",
    "amp": "Amp",
    "droid": "Droid",
    "qoder": "Qoder",
    "qwen": "Qwen Code",
    "kimi": "Kimi Code",
    "mcode": "MCode",
    "zcode": "ZCode",
}

# Subscription usage used up (wait for the vendor's reset window / upgrade plan).
_QUOTA_MARKERS = (
    "usage limit",
    "usage-limit",
    "usage exhausted",
    "usage cap",
    "hit your usage",
    "quota exceeded",
    "quota_exceeded",
    "insufficient_quota",
    "insufficient quota",
    "out of quota",
    "no quota",
    "resource_exhausted",
    "billing hard limit",
    "billing_hard_limit",
    "credit balance",
    "plan limit",
    "weekly limit",
    "5-hour limit",
)
# Vendor CLI is installed but not signed in (auth stays 100% vendor-owned).
_AUTH_MARKERS = (
    "not logged in",
    "not authenticated",
    "please log in",
    "please login",
    "run /login",
    "login required",
    "sign in",
    "signin",
    "unauthorized",
    "401",
    "authentication",
    "no credentials",
    "authenticate",
    "no auth type",
    "configure an auth type",
)
# Transient throttling (retry shortly).
_RATE_MARKERS = (
    "rate limit",
    "rate_limit",
    "ratelimit",
    "429",
    "too many requests",
    "overloaded",
    "try again later",
    "retry after",
)


def classify_cli_failure(member_id: str, returncode: int, detail: str) -> NativeCLIError:
    """Turn a non-zero native CLI exit into a typed error with actionable guidance.

    SuperQode is a thin wrapper over the user's own subscription CLI: it cannot
    add quota or sign in for the user, so the message says exactly what happened
    and what the user can do. Raw diagnostics stay in the exception detail.
    """
    cid = canonical_member_id(member_id)
    vendor = _VENDOR_NAMES.get(cid, cid.capitalize())
    binary = (NATIVE_CLI_COMMANDS.get(cid) or ["the vendor CLI"])[0]
    raw = f"{cid} exited with code {returncode}"
    if detail:
        raw += f": {detail[:300]}"
    text = detail.lower()
    if any(marker in text for marker in _QUOTA_MARKERS):
        reset = re.search(r"resets? in (\d+ (?:days?|hours?|minutes?))\b", text)
        when = f"Try again in {reset[1]}" if reset else "Wait for the limit to reset"
        message = f"{vendor} subscription usage is exhausted. {when} or choose another agent."
        kind = "quota_exhausted"
    elif any(marker in text for marker in _AUTH_MARKERS):
        message = (
            f"The {vendor} CLI is not signed in on this Mac. Sign in with the vendor's own "
            f"CLI (for example `{binary} login` or its sign-in command), then retry. "
            "SuperQode never reads or stores vendor credentials."
        )
        kind = "auth_required"
    elif any(marker in text for marker in _RATE_MARKERS):
        message = (
            f"{vendor} is temporarily rate-limiting requests. Wait a short while and resume "
            "the run, or reduce the number of parallel reviewers."
        )
        kind = "rate_limited"
    else:
        message = raw
        kind = "cli_error"
    return NativeCLIError(message, kind=kind, member_id=cid, returncode=returncode, detail=detail)


def _terminate_process_group(proc: subprocess.Popen) -> None:
    """Terminate the CLI's whole process group (vendor CLIs spawn child workers)."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _run_cli_process(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout_s: int,
    cancel_event: Any,
    label: str,
) -> subprocess.CompletedProcess:
    """Run a CLI subprocess that honours cancellation and wall-clock timeouts mid-flight.

    The child runs in its own session so cancellation/timeout can reap the entire
    process group instead of leaking vendor child workers.
    """
    proc = subprocess.Popen(
        argv,
        cwd=str(cwd),
        env=env,
        # Prompt is already in argv. Never let an agent consume desktop RPC frames
        # or wait for EOF on the long-lived Swift engine connection.
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    deadline = time.monotonic() + max(1, int(timeout_s))
    while True:
        try:
            stdout, stderr = proc.communicate(timeout=0.2)
            return subprocess.CompletedProcess(argv, proc.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            if cancel_event is not None and cancel_event.is_set():
                _terminate_process_group(proc)
                proc.communicate()
                raise InvocationCancelled(f"{label} invocation was cancelled") from None
            if time.monotonic() >= deadline:
                _terminate_process_group(proc)
                _, stderr = proc.communicate()
                if stderr:
                    failure = classify_cli_failure(label, proc.returncode, stderr)
                    if failure.kind in {"quota_exhausted", "auth_required", "rate_limited"}:
                        raise failure from None
                # argv includes the full prompt and may contain source code.
                raise subprocess.TimeoutExpired(label, timeout_s) from None


@dataclass
class DetectedCLI:
    member_id: str
    binary: str
    path: str
    family: str


@dataclass(frozen=True)
class RouteVerification:
    member_id: str
    verified: bool  # True when official CLI is installed & ready to invoke (vendor owns auth)
    status: str  # available | sign_in_required | not_installed | unavailable
    binary_path: str = ""
    stripped_env_vars: tuple[str, ...] = ()
    reason: str = ""
    read_only_enforced: bool = False

    @property
    def available(self) -> bool:
        return self.verified


def detect_exposed_api_keys(env: Mapping[str, str] | None = None) -> list[str]:
    """Return sorted list of paid API key / diversion env vars currently set in the shell."""
    source = os.environ if env is None else env
    return sorted(k for k in BLOCKED_API_KEY_ENV_VARS if str(source.get(k) or "").strip())


def subscription_only_env(
    member_id: str | Mapping[str, str] = "",
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return a clean child-process environment with ALL paid API key & private memory vars stripped.

    Accepts either ``subscription_only_env(env)`` (legacy) or ``subscription_only_env(member_id, env)``.
    Reuses ``superqode.providers.subscription_env.subscription_child_env`` and additionally
    strips all cross-vendor API keys and Superagent private memory env vars.
    """
    if isinstance(member_id, Mapping):
        env = member_id
        member_id = ""
    source = dict(os.environ if env is None else env)
    if member_id:
        cleaned, _ = subscription_child_env(canonical_member_id(member_id), source)
    else:
        cleaned = dict(source)
    return {k: v for k, v in cleaned.items() if k not in BLOCKED_API_KEY_ENV_VARS}


def verify_subscription_route(
    member_id: str,
    *,
    env: Mapping[str, str] | None = None,
    probe_auth: bool = True,
) -> RouteVerification:
    """Check whether an official native CLI is installed and compatible.

    Authentication, credentials, and subscription billing remain 100% vendor-owned.
    SuperQode NEVER reads, inspects, or validates vendor OAuth/JWT tokens or
    credential files; it only strips paid API-key env vars before invoking the
    user's preauthenticated official CLI.
    """
    if member_id.startswith("local-"):
        from .local_reviewer import engine_label

        if member_id.startswith("local-write-"):
            from .local_writer import qualified_for
        else:
            from .local_reviewer import qualified_for

        record = qualified_for(member_id)
        ready = bool(record and member_id == record["id"])
        label = engine_label(record.get("engine")) if ready and record else "Local"
        return RouteVerification(
            member_id=member_id,
            verified=ready,
            status="available" if ready else "unavailable",
            read_only_enforced=True,
            reason=f"{label} · {record['model']}" if ready else "Qualify a local model seat first.",
        )
    _ = probe_auth  # Unused; auth is always vendor-owned.
    cid = canonical_member_id(member_id)
    template = NATIVE_CLI_COMMANDS.get(cid)
    if template is None:
        return RouteVerification(
            member_id=cid,
            verified=False,
            status="unavailable",
            reason=f"Unsupported Quorum CLI member: {cid!r}",
        )
    binary = template[0]
    binary_path = shutil.which(binary) or ""
    if not binary_path:
        return RouteVerification(
            member_id=cid,
            verified=False,
            status="not_installed",
            reason=f"Official CLI binary {binary!r} not found on PATH.",
        )

    source = os.environ if env is None else env
    stripped = tuple(detect_exposed_api_keys(source))
    read_only_enforced = cid in {"codex", "antigravity", "grok", "qwen"}

    if cid == "antigravity":
        try:
            from superqode.runtime.antigravity_status import probe_antigravity_cli

            st = probe_antigravity_cli()
            if not st.compatible:
                return RouteVerification(
                    member_id=cid,
                    verified=False,
                    status="unavailable",
                    binary_path=binary_path,
                    stripped_env_vars=stripped,
                    reason=st.issue or "Antigravity CLI version is incompatible.",
                    read_only_enforced=True,
                )
        except Exception as exc:
            return RouteVerification(
                member_id=cid,
                verified=False,
                status="unavailable",
                binary_path=binary_path,
                stripped_env_vars=stripped,
                reason=f"Could not probe Antigravity CLI version: {exc}",
                read_only_enforced=True,
            )

    from .readiness import reason, status

    problem = reason(cid)
    if problem:
        return RouteVerification(cid, False, status(cid), binary_path=binary_path, reason=problem)
    return RouteVerification(
        member_id=cid,
        verified=True,
        status="available",
        binary_path=binary_path,
        stripped_env_vars=stripped,
        reason="Official CLI installed; vendor manages sign-in. API-key env vars stripped.",
        read_only_enforced=read_only_enforced,
    )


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
    families = {MODEL_FAMILY.get(canonical_member_id(m), canonical_member_id(m)) for m in members}
    return len(families) >= 2


def snapshot_directory_digest(root: Path) -> dict[str, str]:
    """Compute a deterministic relative-path -> sha256 map for workspace delta detection."""
    digests: dict[str, str] = {}
    if not root.is_dir():
        return digests
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if fpath.is_symlink():
                digests[fpath.relative_to(root).as_posix()] = f"symlink:{os.readlink(fpath)}"
                continue
            try:
                digests[fpath.relative_to(root).as_posix()] = hashlib.sha256(
                    fpath.read_bytes()
                ).hexdigest()
            except OSError:
                continue
    return digests


def _extract_kimi_stream_json(raw: str) -> str:
    """Extract the final assistant message from Kimi Code CLI stream-json NDJSON output.

    Falls back to stripped plain text if the output is not NDJSON (for example older
    kimi-cli builds or test stubs).
    """
    import json

    text = str(raw or "").strip()
    if not text:
        return ""

    parsed_any = False
    all_parts: list[str] = []
    after_last_tool: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        parsed_any = True
        role = obj.get("role")
        if role == "tool" or (role == "assistant" and obj.get("tool_calls")):
            after_last_tool = []
        if role != "assistant":
            continue
        content = obj.get("content")
        extracted = ""
        if isinstance(content, str):
            extracted = content.strip()
        elif isinstance(content, list):
            chunks = [
                str(part.get("text") or "").strip()
                for part in content
                if isinstance(part, dict) and part.get("type") in (None, "text", "output_text")
            ]
            extracted = "\n".join(c for c in chunks if c)
        if extracted:
            all_parts.append(extracted)
            after_last_tool.append(extracted)

    if parsed_any:
        chosen = after_last_tool or all_parts
        return "\n".join(chosen).strip()
    return text


Invoker = Callable[[str, str, Path, int], str]


def invoke_native_cli(
    member_id: str,
    prompt: str,
    cwd: Path,
    timeout_s: int = 180,
    *,
    require_verified_route: bool = True,
    cancel_event: Any = None,
) -> str:
    """Invoke an installed official coding-agent CLI strictly in subscription-only read-only mode.

    - Fails closed if the subscription route is unverified (when ``require_verified_route=True``).
    - Fails closed on ANY non-zero exit code, even if stdout contains valid-looking JSON.
    - Detects any file writes inside ``cwd`` and raises ``IsolationViolationError``.
    """
    cid = canonical_member_id(member_id)
    if cid.startswith("local-"):
        from .local_reviewer import invoke

        if cancel_event is not None and cancel_event.is_set():
            raise InvocationCancelled("Review cancelled")
        return invoke(cid, prompt, timeout_s)
    template = NATIVE_CLI_COMMANDS.get(cid)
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
    if require_verified_route:
        check = verify_subscription_route(cid)
        if not check.verified:
            raise UnverifiedRouteError(
                f"Reviewer {cid!r} route is unverified ({check.status}): {check.reason}"
            )

    if cid == "antigravity":
        prompt = (
            "Headless read-only session. Do not invoke shell commands or tools. "
            "Use only the supplied evidence and return the requested response directly. "
            "Report insufficient evidence if needed.\n" + prompt
        )
    elif cid == "kimi":
        prompt = (
            "Headless read-only review session. Do not modify files or execute shell commands. "
            "Use only the supplied evidence and return the requested response directly.\n" + prompt
        )
    before_tree = snapshot_directory_digest(cwd)
    argv = [part.replace("{prompt}", prompt) for part in template]
    proc = _run_cli_process(
        argv,
        cwd=cwd,
        env=subscription_only_env(cid),
        timeout_s=timeout_s,
        cancel_event=cancel_event,
        label=cid,
    )
    after_tree = snapshot_directory_digest(cwd)
    if after_tree != before_tree:
        changed = sorted(set(before_tree) ^ set(after_tree)) + sorted(
            k for k in set(before_tree) & set(after_tree) if before_tree[k] != after_tree[k]
        )
        raise IsolationViolationError(
            f"Reviewer {cid!r} modified isolated workspace files: {', '.join(changed[:5])}"
        )

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[:400]
        failure = classify_cli_failure(cid, proc.returncode, detail)
        if failure.kind in {"quota_exhausted", "auth_required", "rate_limited"}:
            from .readiness import record

            record(cid, failure.kind)
        raise failure
    if cid == "antigravity" and not proc.stdout.strip() and "auto-denied" in (proc.stderr or ""):
        raise RuntimeError(
            "Antigravity needed a tool that was denied in headless mode. "
            "Choose another reviewer or check Antigravity permissions."
        )
    if cid == "kimi":
        return _extract_kimi_stream_json(proc.stdout)
    return proc.stdout.strip()


def invoke_native_cli_write(
    member_id: str,
    prompt: str,
    cwd: Path,
    timeout_s: int = 180,
    *,
    require_verified_route: bool = True,
    cancel_event: Any = None,
) -> str:
    """Invoke one native CLI as an authorized single writer for a build stage.

    - Uses the writable vendor template (never a reviewer's read-only template).
    - Keeps the same subscription-only environment stripping and route check.
    - Fails closed on non-zero exit or timeout. Never commits, pushes or stages Git.
    """
    cid = canonical_member_id(member_id)
    if cid.startswith("local-write-"):
        from .local_writer import invoke

        return invoke(cid, prompt, cwd, timeout_s, cancel_event)
    template = WRITABLE_CLI_COMMANDS.get(cid)
    if template is None:
        raise ValueError(
            f"Unsupported native CLI writer {member_id!r}. "
            f"Supported: {', '.join(sorted(WRITABLE_CLI_COMMANDS))}"
        )
    binary = template[0]
    if shutil.which(binary) is None:
        raise FileNotFoundError(
            f"CLI binary {binary!r} not found on PATH. Install and authenticate it first."
        )
    if require_verified_route:
        check = verify_subscription_route(cid)
        if not check.verified:
            raise UnverifiedRouteError(
                f"Builder {cid!r} route is unverified ({check.status}): {check.reason}"
            )
    argv = [part.replace("{prompt}", prompt) for part in template]
    proc = _run_cli_process(
        argv,
        cwd=cwd,
        env=subscription_only_env(cid),
        timeout_s=timeout_s,
        cancel_event=cancel_event,
        label=cid,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[:400]
        failure = classify_cli_failure(cid, proc.returncode, detail)
        if failure.kind in {"quota_exhausted", "auth_required", "rate_limited"}:
            from .readiness import record

            record(cid, failure.kind)
        raise failure
    if cid == "kimi":
        return _extract_kimi_stream_json(proc.stdout)
    return proc.stdout.strip()
