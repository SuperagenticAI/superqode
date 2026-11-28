"""Shared ACP controls for the terminal UI and interactive CLI.

Settings apply to future connections only. Controls never submit or retry a prompt.
"""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import shlex
import sqlite3

from .protocol import capability, protocol_policy


class TerminalACPBusy(ValueError):
    """A local control guard; it must not disconnect or cancel the session."""


def _settings_path() -> Path:
    return (
        Path(os.environ.get("SUPERQODE_HOME", Path.home() / ".superqode")).expanduser()
        / "acp-protocols.sqlite3"
    )


def saved_policy(project: Path, agent: str) -> str | None:
    path = _settings_path()
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='policies'").fetchone():
            return None
        row = db.execute(
            "SELECT policy FROM policies WHERE project=? AND agent=?",
            (str(project.resolve()), agent.lower().removeprefix("acp:")),
        ).fetchone()
    return row[0] if row else None


def effective_policy(project: Path, agent: str, explicit: str | None = None) -> str:
    return protocol_policy(explicit or saved_policy(project, agent))[0]


def save_policy(project: Path, agent: str, policy: str) -> None:
    policy = protocol_policy(policy)[0]
    if not agent.strip():
        raise ValueError("Select an ACP agent first")
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(descriptor)
    os.chmod(path, 0o600)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS policies (project TEXT, agent TEXT, policy TEXT, PRIMARY KEY(project,agent))"
        )
        db.execute(
            "INSERT OR REPLACE INTO policies VALUES (?,?,?)",
            (str(project.resolve()), agent.lower().removeprefix("acp:"), policy),
        )


def protocol_label(info: dict, *, compact: bool = False) -> str:
    version = info.get("negotiated_protocol_version")
    if version not in (1, 2):
        return "ACP?" if compact else "ACP · not negotiated"
    if compact:
        return f"ACP{version}" + ("↓" if info.get("fallback") else "")
    return (
        f"ACP v{version}"
        + (" · Preview" if version == 2 else " · Compatibility")
        + (" · Fallback" if info.get("fallback") else "")
    )


def status_text(client) -> str:
    info = client.get_initialization_info()
    lines = [
        protocol_label(info),
        f"Policy: {info.get('protocol_policy', 'v1')} · requested {info.get('requested_protocol_version', '?')}",
    ]
    if info.get("fallback"):
        lines.append(
            "Fallback: "
            + str(info.get("fallback_reason") or "Agent selected v1; v2 was not verified.")
        )
    if client.get_session_id():
        lines.append("Session: " + client.get_session_id())
        if info.get("negotiated_protocol_version") == 2:
            state = client.sessions.sessions.get(client.get_session_id())
            if state is not None and (state.replaying or state.replay_complete):
                lines.append(
                    "Replay: in progress; prompts wait until replay completes"
                    if state.replaying
                    else "Replay: complete; session history is synchronized"
                )
    return "\n".join(lines)


def activity_text(client, *, include_transcript: bool = True) -> str:
    lines = [status_text(client)]
    if client.negotiated_version != 2:
        return "\n".join(lines + ["Background and child-session controls require ACP v2."])
    for identity, state in client.sessions.sessions.items():
        ancestor, visited = identity, set()
        while ancestor != client.get_session_id() and ancestor not in visited:
            visited.add(ancestor)
            parent = client.sessions.sessions.get(ancestor)
            ancestor = parent.parent_id if parent else None
        if ancestor != client.get_session_id():
            continue
        background = "unknown" if state.background is None else str(len(state.background))
        lines.append(
            f"Session {identity}"
            + (f" · child of {state.parent_id}" if state.parent_id else " · root")
            + f" · foreground {state.state} · background {background}"
            + (
                " · replaying"
                if state.replaying
                else " · replay complete"
                if state.replay_complete
                else ""
            )
            + (" · outcome uncertain; no automatic retry" if state.uncertain else "")
        )
        if state.error:
            lines.append("  Error: " + str(state.error.get("message", "Agent error")))
        for kind, entities in (("tool", state.tools), ("terminal", state.terminals)):
            for item_id, item in entities.items():
                stop = " · cancellable" if capability(item, "capabilities", "cancel") else ""
                lines.append(
                    f"  {kind} {item_id}: {item.get('title') or item.get('command') or kind} · {item.get('status', 'unknown')}{stop}"
                )
                if kind == "terminal":
                    lines.append(item.get("bytes", b"").decode("utf-8", errors="replace")[-10000:])
        if state.parent_id or include_transcript:
            lines.append(state.text()[-10000:])
        for plan in state.plans.values():
            for entry in plan.get("entries", []):
                lines.append(
                    f"  Plan: {entry.get('content') or entry.get('text') or ''} · {entry.get('status', '')}"
                )
        for child_id, child in state.children.items():
            if capability(child, "capabilities", "cancel"):
                lines.append(f"  Child {child_id} · cancellable")
    return "\n".join(lines)


def sessions_text(page) -> str:
    rows = page.get("sessions") if isinstance(page, dict) else None
    if not isinstance(rows, list):
        return json.dumps(page, ensure_ascii=False, indent=2)
    lines = [f"{len(rows)} session(s)" if rows else "No retained sessions"]
    for row in rows:
        if not isinstance(row, dict):
            continue
        lines.append(
            "  "
            + str(row.get("sessionId") or row.get("id") or "?")
            + " · "
            + str(row.get("title") or "Untitled")
            + (f" · {row['cwd']}" if row.get("cwd") else "")
            + (f" · updated {row['updatedAt']}" if row.get("updatedAt") else "")
        )
    cursor = page.get("nextCursor")
    if cursor:
        lines.append(
            f"More sessions: :acp sessions {cursor} (TUI) or /sessions {cursor} (interactive CLI)"
        )
    return "\n".join(lines)


def auth_text(client, method_id: str | None = None) -> str:
    methods = [m for m in client.get_auth_methods() if isinstance(m, dict)]
    if method_id is None:
        if not methods:
            return "This agent did not advertise sign-in methods. Use `auth <method-id>` after it does."
        return "\n".join(
            ["Agent sign-in methods (use `auth <id>`):"]
            + [
                f"  {m.get('id') or '?'} · {m.get('name') or m.get('title') or ''} · {m.get('type', 'agent')}"
                for m in methods
            ]
        )
    method = next((m for m in methods if m.get("id") == method_id), None)
    if method is None:
        raise ValueError("Choose an advertised sign-in method; run auth to list them")
    if method.get("type") != "terminal":
        return ""
    from superqode.desktop_service.connection_probe import terminal_auth_plan

    argv = client.launch_argv or shlex.split(client.command)
    plan = terminal_auth_plan(
        {
            "id": client.command,
            "digest": "",
            "command": client.command,
            "command_argv": argv,
            "extra_env": client.extra_env,
        },
        methods,
        method_id,
    )
    env = " ".join(f"{k}={shlex.quote(v)}" for k, v in plan["env"].items())
    command = " ".join(shlex.quote(part) for part in plan["argv"])
    return (
        "Run this sign-in command in your own terminal, then use new to open a fresh session:\n  "
        + (env + " " if env else "")
        + command
    )


def require_idle(client, *, allow_background: bool = False) -> None:
    if getattr(client, "_terminal_control_pending", False):
        raise TerminalACPBusy("Wait for the ACP session or configuration change to finish")
    lock = getattr(client, "_foreground_lock", None)
    if lock and lock.locked():
        raise TerminalACPBusy("Finish or cancel the foreground response first")
    if client.negotiated_version == 2 and client.get_session_id():
        state = client.sessions.get(client.get_session_id())
        if (
            (state.state != "idle" or (not allow_background and state.background != []))
            or state.replaying
            or state.synchronizing
            or state.uncertain
        ):
            raise TerminalACPBusy(
                "Wait for foreground and background work to finish, or stop it explicitly first. Uncertain work is never resent."
            )


async def control(client, action: str, args: list[str]) -> str:
    """Run on the connection's event loop; child/item restrictions stay in ACPClient."""
    changing = action in {"new", "resume", "close"} or action == "config" and bool(args)
    if changing:
        require_idle(client, allow_background=action == "close")
        client._terminal_control_pending = True
    try:
        return await _control(client, action, args)
    finally:
        if changing:
            client._terminal_control_pending = False


async def _control(client, action: str, args: list[str]) -> str:
    if action in {"status", "activity"} and not args:
        return status_text(client) if action == "status" else activity_text(client)
    if action == "config":
        options = client.get_session_config_options()
        if not args:
            return json.dumps(options, ensure_ascii=False, indent=2)
        if len(args) != 2:
            raise ValueError("Use config <option-id> <value>; booleans use true or false")
        option = next(
            (row for row in options if (row.get("configId") or row.get("id")) == args[0]), None
        )
        if option is None:
            raise ValueError("Unknown config option; list config options first")
        value = args[1]
        if option.get("type") == "boolean":
            if value not in {"true", "false"}:
                raise ValueError("Boolean config values must be true or false")
            value = value == "true"
        if not await client.set_config_option(args[0], value):
            raise ValueError("Agent rejected the configuration change")
        return "ACP configuration updated"
    if action == "auth" and len(args) <= 1:
        if args:
            text = auth_text(client, args[0])
            if not text:
                await client.authenticate(args[0])
                return "Agent sign-in completed; use new if the agent asks for a fresh session"
            return text
        return auth_text(client)
    if client.negotiated_version != 2:
        raise ValueError("This control requires a negotiated ACP v2 connection")
    if action == "sessions" and len(args) <= 1:
        page = await client.list_sessions(**({"cursor": args[0]} if args else {}))
        return sessions_text(page)
    if action == "cancel" and len(args) in {2, 3}:
        identity = client.get_session_id() if args[0] == "root" else args[0]
        if args[1] == "session" and len(args) == 2:
            if not await client.cancel(identity):
                raise ValueError("Agent did not confirm cancellation")
        elif args[1] in {"tool", "terminal"} and len(args) == 3:
            await client.cancel_item(identity, args[2], terminal=args[1] == "terminal")
        else:
            raise ValueError(
                "Use cancel <session|root> session or cancel <session|root> tool|terminal <id>"
            )
        return "ACP cancellation delivered"
    if action in {"new", "resume", "close"}:
        if action == "resume":
            if len(args) != 1:
                raise ValueError("Use resume <session-id>")
            previous_baseline, previous_text = client._v2_turn_baseline, client._message_buffer
            client._v2_turn_baseline, client._message_buffer = set(), ""
            try:
                await client._load_session(args[0])
            except BaseException:
                client._v2_turn_baseline, client._message_buffer = previous_baseline, previous_text
                raise
            return "Resumed ACP session " + client.get_session_id() + "\n" + activity_text(client)
        if args:
            raise ValueError("Use new, close, or resume <session-id>")
        if action == "close":
            await client.close_session()
        if not await client.reset_session():
            # Do not leave a closed session available for the next submission.
            await client.stop()
            raise ValueError("Could not open a fresh ACP session; no prompt was sent")
        return (
            "Opened a fresh ACP session; previous remote context is not replayed: "
            + client.get_session_id()
        )
    raise ValueError(
        "Use status, activity, auth [id], sessions [cursor], config [id value], new, resume <id>, close, or cancel <session|root> session|tool|terminal [id]"
    )
