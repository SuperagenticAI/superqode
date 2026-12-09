"""Shared daily-driver hub for Codex CLI (0.172+) and Grok CLI (1.0+).

Provides live quota/status summaries, slash-command/skill discovery, and
validated non-shell management actions (update, MCP, plugins, remote-control,
features, cloud, sessions, worktrees, memory, doctor, inspect) shared by both
the SuperQode TUI and the native macOS app.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any

from superqode.desktop_service.connection_controls import cli_output
from superqode.runtime.cli_binaries import agy_binary, grok_binary


# ---------------------------------------------------------------------------
# Slash commands & skill discovery
# ---------------------------------------------------------------------------

CODEX_CLI_SLASH_COMMANDS: tuple[dict[str, Any], ...] = (
    {
        "name": "plan",
        "description": "Toggle or run native Codex Plan mode",
        "category": "Loops & Modes",
        "input": {"hint": "[on|off]"},
    },
    {
        "name": "review",
        "description": "Run a Codex code review (--uncommitted, --base, --commit)",
        "category": "Loops & Modes",
        "input": {"hint": "[--uncommitted|--base <branch>]"},
    },
    {
        "name": "compact",
        "description": "Compact the current Codex conversation context",
        "category": "Session",
    },
    {
        "name": "new",
        "description": "Start a fresh Codex conversation thread",
        "category": "Session",
    },
    {
        "name": "sessions",
        "description": "List saved Codex sessions",
        "category": "Session",
    },
    {
        "name": "resume",
        "description": "Resume a previous Codex thread by ID or --last",
        "category": "Session",
        "input": {"hint": "[--last|<id>]"},
    },
    {
        "name": "fork",
        "description": "Fork the current Codex conversation",
        "category": "Session",
    },
    {
        "name": "model",
        "description": "Switch or inspect the active Codex model",
        "category": "Controls",
        "input": {"hint": "[model]"},
    },
    {
        "name": "effort",
        "description": "Set Codex reasoning effort (none|minimal|low|medium|high|xhigh|max|ultra)",
        "category": "Controls",
        "input": {"hint": "<level>"},
    },
    {
        "name": "sandbox",
        "description": "Set Codex sandbox mode (read-only|workspace-write)",
        "category": "Controls",
        "input": {"hint": "<mode>"},
    },
    {
        "name": "permissions",
        "description": "Inspect or adjust Codex approval policy and profiles",
        "category": "Controls",
    },
    {
        "name": "usage",
        "description": "Show live ChatGPT/Codex rate limits and token usage",
        "category": "Controls",
    },
    {
        "name": "mcp",
        "description": "Inspect or reload Codex MCP servers",
        "category": "Customizations",
    },
    {
        "name": "skills",
        "description": "List Codex skills",
        "category": "Customizations",
    },
    {
        "name": "plugins",
        "description": "List and manage Codex plugins",
        "category": "Customizations",
    },
    {
        "name": "features",
        "description": "Inspect Codex feature flags",
        "category": "Customizations",
    },
    {
        "name": "agents",
        "description": "List descendant Codex agent sessions",
        "category": "Subagents",
    },
    {
        "name": "ps",
        "description": "List background terminals for this Codex thread",
        "category": "Workspace",
    },
    {
        "name": "diff",
        "description": "Inspect workspace diff",
        "category": "Workspace",
    },
    {
        "name": "status",
        "description": "Show Codex account, CLI, and app-server status",
        "category": "Workspace",
    },
    {
        "name": "doctor",
        "description": "Diagnose Codex installation, config, and auth",
        "category": "Workspace",
    },
)

GROK_CLI_SLASH_COMMANDS: tuple[dict[str, Any], ...] = (
    {
        "name": "plan",
        "description": "Enter or toggle Grok planning mode",
        "category": "Loops & Modes",
        "input": {"hint": "[task]"},
    },
    {
        "name": "always-approve",
        "description": "Toggle auto-approve mode for tool executions (alias: /yolo)",
        "category": "Controls",
        "input": {"hint": "[on|off]"},
    },
    {
        "name": "auto-review",
        "description": "Toggle Grok's automatic permission reviewer",
        "category": "Controls",
    },
    {
        "name": "settings",
        "description": "Open Grok CLI settings and permission mode controls",
        "category": "Controls",
    },
    {
        "name": "model",
        "description": "Switch or inspect the active Grok model (alias: /m)",
        "category": "Controls",
        "input": {"hint": "[model]"},
    },
    {
        "name": "effort",
        "description": "Set Grok reasoning effort (low|medium|high|xhigh)",
        "category": "Controls",
        "input": {"hint": "<level>"},
    },
    {
        "name": "usage",
        "description": "Show your SuperGrok plan usage and session token cost",
        "category": "Controls",
    },
    {
        "name": "cost",
        "description": "Inspect token and spend breakdown for this session",
        "category": "Controls",
    },
    {
        "name": "dashboard",
        "description": "Open the Grok Agent Dashboard (alias: /sessions)",
        "category": "Session",
    },
    {
        "name": "new",
        "description": "Start a new Grok session (clears context)",
        "category": "Session",
    },
    {
        "name": "load",
        "description": "Load a previous Grok session (alias: /resume)",
        "category": "Session",
        "input": {"hint": "[workspace] [session]"},
    },
    {
        "name": "rewind",
        "description": "Rewind to a previous prompt and restore files",
        "category": "Session",
        "input": {"hint": "<prompt>"},
    },
    {
        "name": "compact",
        "description": "Compact conversation history to save tokens",
        "category": "Session",
    },
    {
        "name": "fork",
        "description": "Fork the active Grok session into a new branch",
        "category": "Session",
    },
    {
        "name": "export",
        "description": "Export the current session transcript as Markdown",
        "category": "Session",
    },
    {
        "name": "mcps",
        "description": "Inspect and manage Grok MCP servers",
        "category": "Customizations",
    },
    {
        "name": "plugins",
        "description": "Manage Grok plugins (list, reload, trust)",
        "category": "Customizations",
        "input": {"hint": "[list|reload|trust]"},
    },
    {
        "name": "skills",
        "description": "List bundled, global, and workspace Grok skills",
        "category": "Customizations",
        "input": {"hint": "[name]"},
    },
    {
        "name": "hooks-list",
        "description": "Show lifecycle hooks loaded in this Grok session",
        "category": "Customizations",
    },
    {
        "name": "memory",
        "description": "Browse, delete, and toggle cross-session memory (alias: /mem)",
        "category": "Workspace",
    },
    {
        "name": "remember",
        "description": "Save a note to Grok global memory",
        "category": "Workspace",
        "input": {"hint": "<text>"},
    },
    {
        "name": "flush",
        "description": "Wait for memory capture of finished turns",
        "category": "Workspace",
    },
    {
        "name": "dream",
        "description": "Fold memory observations into topics now",
        "category": "Workspace",
    },
    {
        "name": "inspect",
        "description": "Show discovered Grok configuration, permissions, hooks, and skills",
        "category": "Workspace",
    },
    {
        "name": "doctor",
        "description": "Diagnose Grok CLI installation and environment",
        "category": "Workspace",
    },
    {
        "name": "help",
        "description": "Show Grok slash commands",
        "category": "Workspace",
    },
)


def _read_skill_description(skill_md: Path) -> str:
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")[:2048]
    except OSError:
        return ""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:30]:
            stripped = line.strip()
            if stripped == "---":
                break
            if stripped.lower().startswith("description:"):
                desc = stripped.split(":", 1)[1].strip().strip("\"'")
                if desc:
                    return desc[:140]
    for line in lines:
        stripped = line.strip().lstrip("#").strip()
        if stripped and stripped != "---":
            return stripped[:140]
    return ""


def _discover_skills_in_roots(
    roots: list[Path], *, category: str, seen: set[str]
) -> list[dict[str, Any]]:
    discovered: list[dict[str, Any]] = []
    for root in roots:
        try:
            if not root.is_dir():
                continue
            entries = sorted(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                skill_file = entry / "SKILL.md"
                if not entry.is_dir() or not skill_file.is_file():
                    continue
                name = entry.name.strip()
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                discovered.append(
                    {
                        "name": name,
                        "description": _read_skill_description(skill_file) or f"{category}: {name}",
                        "category": category,
                    }
                )
            except OSError:
                continue
    return discovered


def discover_codex_slash_commands(
    working_directory: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return Codex CLI commands & locally installed Codex skills."""
    commands = [dict(item) for item in CODEX_CLI_SLASH_COMMANDS]
    seen = {str(item["name"]).lower() for item in commands}
    codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")).expanduser()
    roots = [codex_home / "skills"]
    if working_directory:
        ws = Path(working_directory).expanduser()
        roots.insert(0, ws / ".codex" / "skills")
        roots.insert(1, ws / ".agents" / "skills")
    commands.extend(_discover_skills_in_roots(roots, category="Codex Skill", seen=seen))
    return commands


def discover_grok_slash_commands(
    working_directory: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return Grok CLI commands & bundled/global/workspace Grok skills."""
    commands = [dict(item) for item in GROK_CLI_SLASH_COMMANDS]
    seen = {str(item["name"]).lower() for item in commands}
    grok_home = Path(os.environ.get("GROK_HOME") or (Path.home() / ".grok")).expanduser()
    roots = [grok_home / "skills", grok_home / "bundled" / "skills"]
    if working_directory:
        ws = Path(working_directory).expanduser()
        roots.insert(0, ws / ".grok" / "skills")
        roots.insert(1, ws / ".agents" / "skills")
    commands.extend(_discover_skills_in_roots(roots, category="Grok Skill", seen=seen))
    return commands


# ---------------------------------------------------------------------------
# Quota / live status pill summaries
# ---------------------------------------------------------------------------


def _format_epoch_countdown(epoch_seconds: Any) -> str:
    if not isinstance(epoch_seconds, (int, float)) or epoch_seconds <= 0:
        return ""
    now = datetime.now(timezone.utc).timestamp()
    delta = int(epoch_seconds - now)
    if delta <= 0:
        return "now"
    days, rem = divmod(delta, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{max(1, minutes)}m"


def _window_label(window_mins: Any, default_label: str) -> str:
    if isinstance(window_mins, (int, float)) and window_mins > 0:
        mins = int(window_mins)
        if mins >= 1440 * 6:
            return "wk"
        if mins >= 60 and mins % 60 == 0:
            return f"{mins // 60}h"
        return f"{mins}m"
    return default_label


def summarize_codex_quota_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Build a compact UI pill summary plus readable lines from Codex ``usage()``."""
    limits = payload.get("rateLimits") if isinstance(payload.get("rateLimits"), dict) else {}
    if not limits and isinstance(payload.get("rateLimitsByLimitId"), dict):
        first = next(iter(payload["rateLimitsByLimitId"].values()), None)
        if isinstance(first, dict):
            limits = first

    plan_type = str(limits.get("planType") or "").strip()
    parts: list[str] = []
    lines: list[str] = []
    if plan_type:
        lines.append(f"Plan: ChatGPT {plan_type.capitalize()}")

    buckets: list[dict[str, Any]] = []
    for key, fallback_label in (("primary", "5h"), ("secondary", "wk")):
        window = limits.get(key)
        if not isinstance(window, dict):
            continue
        used = window.get("usedPercent")
        if not isinstance(used, (int, float)):
            continue
        remaining = max(0, min(100, int(round(100 - float(used)))))
        label = _window_label(window.get("windowDurationMins"), fallback_label)
        countdown = _format_epoch_countdown(window.get("resetsAt"))
        buckets.append(
            {
                "id": key,
                "label": label,
                "used_percent": int(round(float(used))),
                "remaining_percent": remaining,
                "countdown": countdown,
            }
        )
        suffix = f" ({countdown})" if countdown and key == "primary" else ""
        parts.append(f"{label} {remaining}%{suffix}")
        reset_detail = f" · resets in {countdown}" if countdown else ""
        lines.append(
            f"  {label}: {remaining}% remaining ({int(round(float(used)))}% used){reset_detail}"
        )

    credits = limits.get("credits") if isinstance(limits.get("credits"), dict) else {}
    if credits.get("unlimited"):
        lines.append("Credits: unlimited")
    elif credits.get("hasCredits"):
        lines.append(f"Credits balance: {credits.get('balance', '0')}")

    if limits.get("spendControlReached"):
        lines.append("Spend control reached.")

    compact = (
        ("Codex " + " · ".join(parts))
        if parts
        else (f"Codex {plan_type.capitalize()}" if plan_type else "")
    )
    return {
        "vendor": "codex",
        "compact": compact,
        "plan": plan_type,
        "buckets": buckets,
        "response": "\n".join(lines).strip() or "Codex account connected.",
    }


async def fetch_codex_quota(root: Path) -> dict[str, Any]:
    """Fetch live ChatGPT/Codex rate limits via ``CodexCLIRuntime.usage()``."""
    from superqode.agent.loop import AgentConfig
    from superqode.codex_commands import redact_codex_data
    from superqode.runtime.codex_cli import CodexCLIRuntime

    runtime = CodexCLIRuntime(
        config=AgentConfig(provider="agent", model="", working_directory=root),
        billing_requested="subscription",
        request_timeout=15,
    )
    try:
        await runtime.verify_account()
        raw = redact_codex_data(await runtime.usage())
        return summarize_codex_quota_payload(raw if isinstance(raw, dict) else {})
    finally:
        await runtime.aclose()


def _format_compact_tokens(count: Any) -> str:
    if not isinstance(count, (int, float)) or count < 0:
        return ""
    value = int(count)
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}k"
    return str(value)


def _format_reset_value(raw: Any) -> str:
    if isinstance(raw, (int, float)):
        return _format_epoch_countdown(raw)
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return _format_epoch_countdown(dt.timestamp())
        except ValueError:
            return text
    return ""


def summarize_grok_plan_usage_json(payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Extract compact pill parts and readable detail lines from ``grok usage --json``."""
    if not isinstance(payload, dict) or not payload:
        return [], []
    # Session usage JSON has a top-level ``session`` object with token counts, not plan limits.
    if isinstance(payload.get("session"), dict) and "sessionId" in payload:
        return [], []

    compact_parts: list[str] = []
    lines: list[str] = []
    plan_name = str(
        payload.get("plan") or payload.get("planType") or payload.get("tier") or ""
    ).strip()
    if plan_name:
        lines.append(f"Plan: {plan_name}")

    container = payload.get("rateLimits") or payload.get("rate_limits") or payload
    entries: list[tuple[str, dict[str, Any]]] = []
    for list_key in ("windows", "limits", "buckets"):
        raw_list = container.get(list_key) if isinstance(container, dict) else None
        if isinstance(raw_list, list):
            for idx, item in enumerate(raw_list):
                if isinstance(item, dict):
                    label = str(
                        item.get("label")
                        or item.get("name")
                        or item.get("window")
                        or item.get("id")
                        or f"limit-{idx + 1}"
                    )
                    entries.append((label, item))
    if not entries and isinstance(container, dict):
        for key, fallback in (
            ("primary", "5h"),
            ("secondary", "wk"),
            ("daily", "24h"),
            ("weekly", "wk"),
        ):
            window = container.get(key)
            if isinstance(window, dict):
                label = _window_label(
                    window.get("windowDurationMins") or window.get("window_duration_mins"),
                    str(window.get("label") or window.get("window") or fallback),
                )
                entries.append((label, window))

    for label, window in entries:
        remaining_pct: int | None = None
        used_pct: int | None = None
        if isinstance(window.get("remainingPercent"), (int, float)):
            remaining_pct = max(0, min(100, int(round(float(window["remainingPercent"])))))
            used_pct = 100 - remaining_pct
        elif isinstance(window.get("remaining_percent"), (int, float)):
            remaining_pct = max(0, min(100, int(round(float(window["remaining_percent"])))))
            used_pct = 100 - remaining_pct
        elif isinstance(window.get("remainingFraction"), (int, float)):
            remaining_pct = max(0, min(100, int(round(float(window["remainingFraction"]) * 100))))
            used_pct = 100 - remaining_pct
        elif isinstance(window.get("remaining_fraction"), (int, float)):
            remaining_pct = max(0, min(100, int(round(float(window["remaining_fraction"]) * 100))))
            used_pct = 100 - remaining_pct
        elif isinstance(window.get("usedPercent"), (int, float)):
            used_pct = max(0, min(100, int(round(float(window["usedPercent"])))))
            remaining_pct = 100 - used_pct
        elif isinstance(window.get("used_percent"), (int, float)):
            used_pct = max(0, min(100, int(round(float(window["used_percent"])))))
            remaining_pct = 100 - used_pct

        if remaining_pct is None:
            continue
        countdown = _format_reset_value(
            window.get("resetsAt")
            or window.get("resets_at")
            or window.get("resetTime")
            or window.get("reset_time")
        )
        suffix = f" ({countdown})" if countdown and not compact_parts else ""
        compact_parts.append(f"{label} {remaining_pct}%{suffix}")
        reset_detail = f" · resets in {countdown}" if countdown else ""
        lines.append(f"  {label}: {remaining_pct}% remaining ({used_pct}% used){reset_detail}")

    return compact_parts, lines


def summarize_grok_session_usage(payload: dict[str, Any]) -> tuple[str, list[str]]:
    """Format persisted session token usage returned by ``grok usage <session_id>``."""
    if not isinstance(payload, dict):
        return "", []
    session = payload.get("session")
    if not isinstance(session, dict):
        return "", []
    total = session.get("totalTokens")
    if not isinstance(total, (int, float)) or total <= 0:
        return "", []

    session_id = str(payload.get("sessionId") or "").strip()
    short_id = session_id[:8] if session_id else "latest"
    total_label = _format_compact_tokens(total)
    parts: list[str] = []
    if isinstance(session.get("inputTokens"), (int, float)):
        parts.append(f"{_format_compact_tokens(session['inputTokens'])} in")
    if (
        isinstance(session.get("cachedReadTokens"), (int, float))
        and session["cachedReadTokens"] > 0
    ):
        parts.append(f"{_format_compact_tokens(session['cachedReadTokens'])} cached")
    if isinstance(session.get("outputTokens"), (int, float)):
        parts.append(f"{_format_compact_tokens(session['outputTokens'])} out")
    if isinstance(session.get("reasoningTokens"), (int, float)) and session["reasoningTokens"] > 0:
        parts.append(f"{_format_compact_tokens(session['reasoningTokens'])} reasoning")

    meta: list[str] = []
    if isinstance(session.get("modelCalls"), (int, float)) and session["modelCalls"] > 0:
        calls = int(session["modelCalls"])
        meta.append(f"{calls} call" + ("s" if calls != 1 else ""))
    if isinstance(session.get("turnCount"), (int, float)) and session["turnCount"] > 0:
        turns = int(session["turnCount"])
        meta.append(f"{turns} turn" + ("s" if turns != 1 else ""))
    primary_model = str(session.get("primaryModelId") or "").strip()
    if primary_model:
        meta.append(primary_model)

    breakdown = f" ({' · '.join(parts)})" if parts else ""
    meta_suffix = f" · {' · '.join(meta)}" if meta else ""
    lines = [f"Latest session ({short_id}): {total_label} tokens{breakdown}{meta_suffix}"]
    return f"{total_label} tok", lines


def summarize_grok_inspect_payload(
    inspect_data: dict[str, Any],
    *,
    models_data: dict[str, Any] | None = None,
    usage_text: str = "",
    plan_usage: dict[str, Any] | None = None,
    session_usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a compact UI pill summary and detail text for Grok CLI."""
    version = str(inspect_data.get("grokVersion") or "").strip()
    channel = str(inspect_data.get("channel") or "").strip()
    default_model = str((models_data or {}).get("default") or "").strip()
    models_list = list((models_data or {}).get("models") or [])
    skills = inspect_data.get("skills") if isinstance(inspect_data.get("skills"), list) else []
    hooks = inspect_data.get("hooks") if isinstance(inspect_data.get("hooks"), list) else []
    perms = (
        inspect_data.get("permissions") if isinstance(inspect_data.get("permissions"), dict) else {}
    )

    plan_compact_parts, plan_lines = summarize_grok_plan_usage_json(plan_usage or {})
    session_compact, session_lines = summarize_grok_session_usage(session_usage or {})

    if plan_compact_parts:
        compact = "Grok " + " · ".join(plan_compact_parts)
    else:
        compact_parts = ["Grok"]
        if default_model:
            compact_parts.append(default_model)
        if session_compact:
            compact_parts.append(session_compact)
        elif version:
            compact_parts.append(f"v{version}")
        compact = " · ".join(compact_parts) if len(compact_parts) > 1 else "Grok"

    lines: list[str] = []
    if plan_lines:
        lines.extend(plan_lines)
        lines.append("")
    if version:
        lines.append(f"Grok CLI: {version}" + (f" ({channel})" if channel else ""))
    if default_model:
        lines.append(f"Default model: {default_model}")
    if models_list:
        lines.append(f"Models: {', '.join(models_list)}")
    lines.append(
        f"Discovered: {len(skills)} skills · {len(hooks)} hooks · {int(perms.get('loaded') or 0)} permission rules"
    )
    if inspect_data.get("projectRoot"):
        trusted = "trusted" if inspect_data.get("projectTrusted") else "untrusted"
        lines.append(f"Project: {inspect_data['projectRoot']} ({trusted})")
    if session_lines:
        lines.append("")
        lines.extend(session_lines)
    if not plan_lines:
        if usage_text and "can't show your plan's usage" not in usage_text.lower():
            lines.append("")
            lines.append(usage_text.strip())
        else:
            lines.append(
                "Plan usage: run /usage inside a Grok session for live SuperGrok plan limits."
            )

    return {
        "vendor": "grok",
        "compact": compact,
        "version": version,
        "default_model": default_model,
        "skills_count": len(skills),
        "plan_usage": plan_usage or {},
        "session_usage": session_usage or {},
        "response": "\n".join(lines).strip(),
    }


async def fetch_grok_quota(root: Path) -> dict[str, Any]:
    """Fetch live Grok CLI plan usage, latest session usage, models, skills, and status."""
    binary = grok_binary()
    if not binary:
        raise ValueError("Install Grok CLI: https://x.ai/cli")
    inspect_data: dict[str, Any] = {}
    try:
        raw_inspect = await cli_output(
            root, [binary, "inspect", "--json"], vendor="grok", timeout=12
        )
        parsed = json.loads(raw_inspect)
        if isinstance(parsed, dict):
            inspect_data = parsed
    except (ValueError, OSError):
        pass

    models_data: dict[str, Any] = {}
    try:
        from superqode.providers.grok_cli_auth import parse_cli_models_output

        raw_models = await cli_output(root, [binary, "models"], vendor="grok", timeout=12)
        models_data = parse_cli_models_output(raw_models)
    except (ValueError, OSError):
        pass

    plan_usage: dict[str, Any] = {}
    usage_text = ""
    try:
        raw_usage_json = await cli_output(
            root, [binary, "usage", "--json"], vendor="grok", timeout=8
        )
        parsed_usage = json.loads(raw_usage_json)
        if isinstance(parsed_usage, dict):
            plan_usage = parsed_usage
    except (ValueError, OSError):
        try:
            usage_text = await cli_output(root, [binary, "usage"], vendor="grok", timeout=8)
        except (ValueError, OSError):
            pass

    session_usage: dict[str, Any] = {}
    if not summarize_grok_plan_usage_json(plan_usage)[0]:
        try:
            raw_sessions = await cli_output(
                root, [binary, "sessions", "list"], vendor="grok", timeout=8
            )
            sessions = parse_grok_sessions_list(raw_sessions)
            latest_id = sessions[0]["id"] if sessions else ""
            if latest_id:
                raw_session_usage = await cli_output(
                    root, [binary, "usage", latest_id], vendor="grok", timeout=8
                )
                parsed_session = json.loads(raw_session_usage)
                if isinstance(parsed_session, dict):
                    session_usage = parsed_session
        except (ValueError, OSError):
            pass

    return summarize_grok_inspect_payload(
        inspect_data,
        models_data=models_data,
        usage_text=usage_text,
        plan_usage=plan_usage,
        session_usage=session_usage,
    )


# ---------------------------------------------------------------------------
# Validated non-shell management CLI actions
# ---------------------------------------------------------------------------

_FORBIDDEN_FLAGS = frozenset(
    {
        "--dangerously-skip-permissions",
        "--dangerously-bypass-approvals-and-sandbox",
        "--always-approve",
    }
)


# Shortest abbreviation of a forbidden long flag that counts as that flag.
_MIN_FLAG_ABBREVIATION = 5


def _forbidden_flag(args: list[str], forbidden: frozenset[str] | set[str]) -> str | None:
    """Return the forbidden flag an argument names, in exact, ``--flag=``, or abbreviated form."""
    for item in args:
        if not item.startswith("--"):
            continue
        name = item.split("=", 1)[0]
        for flag in forbidden:
            if name == flag:
                return flag
            if len(name) >= _MIN_FLAG_ABBREVIATION and flag.startswith(name):
                return flag
    return None


def _codex_config_override(args: list[str]) -> str | None:
    """Return a Codex ``-c`` / ``--config`` override before any ``--`` separator.

    Arguments after ``--`` belong to the wrapped program (for example the
    command of ``codex mcp add NAME -- CMD ...``), so they stay untouched.
    """
    for item in args:
        if item == "--":
            return None
        if item in {"-c", "--config"} or item.startswith("--config="):
            return item.split("=", 1)[0]
        if item.startswith("-c") and not item.startswith("--") and len(item) > 2:
            return "-c"
    return None


def _validate_args(arguments: list[str] | None, *, vendor: str | None = None) -> list[str]:
    args = [str(item) for item in (arguments or []) if str(item).strip()]
    if any(any(ord(c) < 32 for c in item) for item in args):
        raise ValueError("Invalid control character in CLI arguments.")
    flag = _forbidden_flag(args, _FORBIDDEN_FLAGS)
    if flag:
        raise ValueError(f"SuperQode does not invoke vendor CLIs with {flag}.")
    if vendor == "codex":
        override = _codex_config_override(args)
        if override:
            raise ValueError(
                f"SuperQode does not pass Codex config overrides ({override}) to management "
                "actions. Edit config.toml with the Codex policy editor instead."
            )
    return args


def _require_binary(name: str, hint: str) -> str:
    resolvers = {"grok": grok_binary, "agy": agy_binary}
    binary = resolvers[name]() if name in resolvers else shutil.which(name)
    if not binary:
        raise ValueError(hint)
    return binary


def parse_grok_sessions_list(output: str) -> list[dict[str, str]]:
    """Parse tabular output from ``grok sessions list``."""
    rows: list[dict[str, str]] = []
    for raw in (output or "").splitlines():
        line = raw.strip()
        if (
            not line
            or line.startswith("(")
            or line.upper().startswith("SESSION ID")
            or line.startswith("---")
        ):
            continue
        # Columns are padded with runs of spaces, so split on two or more to
        # keep values that contain a single space (such as "date time")
        # together. Fall back to plain whitespace for single-spaced output.
        parts = [part for part in re.split(r"\s{2,}", line, maxsplit=4) if part]
        if len(parts) < 2:
            parts = line.split(None, 4)
        if len(parts) < 2:
            continue
        session_id = parts[0]
        if len(session_id) < 8:
            continue
        created = parts[1] if len(parts) > 1 else ""
        updated = parts[2] if len(parts) > 2 else ""
        source = parts[3] if len(parts) > 3 else ""
        summary = parts[4].strip() if len(parts) > 4 else ""
        rows.append(
            {
                "id": session_id,
                "created": created,
                "updated": updated,
                "source": source,
                "summary": summary,
            }
        )
    return rows


async def run_codex_action(
    root: Path,
    category: str,
    action: str,
    arguments: list[str] | None = None,
) -> dict[str, Any]:
    """Execute a validated Codex CLI management action (no shell)."""
    from superqode.runtime.codex_cli import codex_binary

    binary = codex_binary()
    if not binary:
        raise ValueError("Install Codex CLI and run `codex login`.")
    args = _validate_args(arguments, vendor="codex")
    cat = str(category or "").strip().lower()
    act = str(action or "").strip().lower()

    if cat == "update":
        text = await cli_output(
            root, [binary, "update", *args], vendor="codex", timeout=300, include_stderr=True
        )
        ver = ""
        try:
            ver = await cli_output(root, [binary, "--version"], vendor="codex", timeout=8)
        except ValueError:
            pass
        return {"text": text or f"Codex CLI updated ({ver or 'latest'}).", "version": ver}

    if cat == "remote-control":
        if act not in {"start", "stop", "pair"}:
            raise ValueError("Unsupported Codex remote-control action.")
        text = await cli_output(
            root,
            [binary, "remote-control", act, *args],
            vendor="codex",
            timeout=30,
            include_stderr=True,
        )
        return {"text": text or f"Codex remote-control {act} completed."}

    if cat == "mcp":
        if act not in {"list", "get", "add", "remove", "login", "logout"}:
            raise ValueError("Unsupported Codex MCP action.")
        text = await cli_output(
            root, [binary, "mcp", act, *args], vendor="codex", timeout=30, include_stderr=True
        )
        return {"text": text or f"Codex MCP {act} completed."}

    if cat == "plugin":
        if act == "install":
            act = "add"
        if act not in {"list", "add", "remove", "marketplace"}:
            raise ValueError("Unsupported Codex plugin action.")
        text = await cli_output(
            root, [binary, "plugin", act, *args], vendor="codex", timeout=180, include_stderr=True
        )
        return {"text": text or f"Codex plugin {act} completed."}

    if cat == "features":
        if act not in {"list", "enable", "disable"}:
            raise ValueError("Unsupported Codex features action.")
        text = await cli_output(
            root, [binary, "features", act, *args], vendor="codex", timeout=30, include_stderr=True
        )
        return {"text": text or f"Codex features {act} completed."}

    if cat == "cloud":
        if act not in {"list", "status", "diff", "apply"}:
            raise ValueError("Unsupported Codex cloud action.")
        text = await cli_output(
            root, [binary, "cloud", act, *args], vendor="codex", timeout=60, include_stderr=True
        )
        return {"text": text or f"Codex cloud {act} completed."}

    if cat == "doctor":
        text = await cli_output(
            root, [binary, "doctor", *args], vendor="codex", timeout=30, include_stderr=True
        )
        return {"text": text or "Codex doctor completed."}

    if cat == "apply":
        text = await cli_output(
            root, [binary, "apply", *args], vendor="codex", timeout=30, include_stderr=True
        )
        return {"text": text or "Codex diff applied."}

    raise ValueError(f"Unsupported Codex action category: {category}")


async def run_grok_action(
    root: Path,
    category: str,
    action: str,
    arguments: list[str] | None = None,
) -> dict[str, Any]:
    """Execute a validated Grok CLI management action (no shell)."""
    binary = _require_binary("grok", "Install Grok CLI from https://x.ai/cli and run `grok login`.")
    args = _validate_args(arguments)
    cat = str(category or "").strip().lower()
    act = str(action or "").strip().lower()

    if cat == "update":
        argv = [binary, "update", *args]
        if act == "check" and "--check" not in args:
            argv.append("--check")
        text = await cli_output(root, argv, vendor="grok", timeout=300, include_stderr=True)
        from superqode.providers.grok_cli_auth import (
            clear_cli_models_cache,
            clear_cli_version_cache,
            detect_cli_version,
        )

        clear_cli_version_cache()
        clear_cli_models_cache()
        ver = detect_cli_version()
        return {"text": text or f"Grok CLI is {ver}.", "version": ver}

    if cat == "mcp":
        if act not in {"list", "add", "remove", "enable", "disable", "doctor"}:
            raise ValueError("Unsupported Grok MCP action.")
        text = await cli_output(
            root, [binary, "mcp", act, *args], vendor="grok", timeout=30, include_stderr=True
        )
        return {"text": text or f"Grok MCP {act} completed."}

    if cat == "plugin":
        if act not in {
            "list",
            "install",
            "uninstall",
            "update",
            "enable",
            "disable",
            "details",
            "validate",
            "marketplace",
        }:
            raise ValueError("Unsupported Grok plugin action.")
        text = await cli_output(
            root, [binary, "plugin", act, *args], vendor="grok", timeout=180, include_stderr=True
        )
        return {"text": text or f"Grok plugin {act} completed."}

    if cat == "sessions":
        if act not in {"list", "search", "delete"}:
            raise ValueError("Unsupported Grok sessions action.")
        text = await cli_output(
            root, [binary, "sessions", act, *args], vendor="grok", timeout=30, include_stderr=True
        )
        return {
            "text": text or f"Grok sessions {act} completed.",
            "sessions": parse_grok_sessions_list(text) if act in {"list", "search"} else [],
        }

    if cat == "worktree":
        if act not in {"list", "show", "gc", "rm", "clean-artifacts"}:
            raise ValueError("Unsupported Grok worktree action.")
        text = await cli_output(
            root, [binary, "worktree", act, *args], vendor="grok", timeout=60, include_stderr=True
        )
        return {"text": text or f"Grok worktree {act} completed."}

    if cat == "memory":
        if act not in {"clear"}:
            raise ValueError("Unsupported Grok memory action.")
        text = await cli_output(
            root, [binary, "memory", act, *args], vendor="grok", timeout=30, include_stderr=True
        )
        return {"text": text or "Grok workspace memory cleared."}

    if cat == "inspect":
        text = await cli_output(
            root, [binary, "inspect", *args], vendor="grok", timeout=20, include_stderr=True
        )
        return {"text": text or "No Grok configuration discovered."}

    if cat == "doctor":
        text = await cli_output(
            root, [binary, "doctor", *args], vendor="grok", timeout=30, include_stderr=True
        )
        return {"text": text or "Grok doctor completed."}

    if cat == "du":
        text = await cli_output(
            root, [binary, "du", *args], vendor="grok", timeout=30, include_stderr=True
        )
        return {"text": text or "Grok disk usage check completed."}

    raise ValueError(f"Unsupported Grok action category: {category}")


async def fetch_vendor_quota(vendor: str, root: Path) -> dict[str, Any]:
    """Dispatch live quota/status lookup for ``antigravity``, ``codex``, or ``grok``."""
    v = str(vendor or "").strip().lower()
    if v == "antigravity":
        from superqode.runtime.antigravity_hub import fetch_antigravity_quota

        return await fetch_antigravity_quota(root)
    if v == "codex":
        return await fetch_codex_quota(root)
    if v == "grok":
        return await fetch_grok_quota(root)
    raise ValueError(f"Unsupported quota vendor: {vendor}")


async def run_vendor_action(
    vendor: str,
    root: Path,
    category: str,
    action: str,
    arguments: list[str] | None = None,
) -> dict[str, Any]:
    """Dispatch a validated management CLI action for ``antigravity``, ``codex``, or ``grok``."""
    v = str(vendor or "").strip().lower()
    if v == "antigravity":
        from superqode.runtime.antigravity_hub import run_antigravity_action

        return await run_antigravity_action(root, category, action, arguments)
    if v == "codex":
        return await run_codex_action(root, category, action, arguments)
    if v == "grok":
        return await run_grok_action(root, category, action, arguments)
    raise ValueError(f"Unsupported action vendor: {vendor}")


__all__ = [
    "CODEX_CLI_SLASH_COMMANDS",
    "GROK_CLI_SLASH_COMMANDS",
    "discover_codex_slash_commands",
    "discover_grok_slash_commands",
    "fetch_codex_quota",
    "fetch_grok_quota",
    "fetch_vendor_quota",
    "parse_grok_sessions_list",
    "run_codex_action",
    "run_grok_action",
    "run_vendor_action",
    "summarize_codex_quota_payload",
    "summarize_grok_inspect_payload",
]
