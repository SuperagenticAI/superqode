"""Desktop controls for vendor CLIs. No prompts, shell evaluation or credential imports."""

from __future__ import annotations

import asyncio
import os
import shlex
import shutil
from pathlib import Path

from .redaction import redact
from superqode.vendor_command_help import (
    ANTIGRAVITY_EFFORTS,
    ANTIGRAVITY_MODES,
    CODEX_EFFORTS,
    GROK_EFFORTS,
    command_flags,
    command_path,
    command_rows,
    help_arguments,
)
from superqode.runtime.cli_binaries import agy_binary, cli_binary, grok_binary


def agent_setup_plan(route):
    """Return a project terminal command for agents with reviewed setup CLIs."""
    agent = route.get("agent_id")
    if agent not in {"fast-agent", "goose"} or route.get("subscription_vendor"):
        return None
    if not route.get("available"):
        return None
    argv = route.get("command_argv") or shlex.split(route["command"])
    if not argv:
        return None
    if agent == "fast-agent":
        cli = (
            Path(argv[0]).parent / "venv/bin/fast-agent"
            if route.get("toolchain")
            else shutil.which("fast-agent")
        )
        arguments = ["model", "setup"]
        title = "Configure Fast Agent"
        instructions = "Choose a provider and model in Fast Agent's setup. SuperQode will check the ACP connection after setup exits successfully."
        unset = ["PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "VIRTUAL_ENV"]
    else:
        cli = argv[0] if route.get("toolchain") else shutil.which("goose")
        arguments = ["configure"]
        title = "Configure Goose"
        instructions = "Choose a provider and model in Goose's setup. SuperQode will check the ACP connection after setup exits successfully."
        unset = []
    if not cli or not Path(cli).is_file() or not os.access(cli, os.X_OK):
        return None
    return {
        "vendor": agent,
        "name": title,
        "purpose": "configure",
        "interactive": True,
        "argv": [str(cli), *arguments],
        "env": {},
        "unset_env": unset,
        "instructions": instructions,
    }


def select_option(identity, name, values):
    return {
        "id": identity,
        "name": name,
        "type": "select",
        "options": [{"value": value, "name": value.capitalize()} for value in values],
    }


def runtime_settings(runtime, *, antigravity_efforts=None, antigravity_modes=None):
    if runtime == "antigravity-cli":
        return [
            select_option(
                "effort",
                "Reasoning effort",
                antigravity_efforts if antigravity_efforts is not None else ANTIGRAVITY_EFFORTS,
            ),
            select_option(
                "mode",
                "Execution mode",
                antigravity_modes if antigravity_modes is not None else ANTIGRAVITY_MODES,
            ),
            {"id": "agent", "name": "Antigravity agent", "type": "text"},
            select_option("sandbox", "Terminal sandbox", ["default", "on", "off"]),
            {"id": "add_dirs", "name": "Extra workspace dirs (--add-dir)", "type": "text"},
            select_option("remote_agent", "Remote agent", ["off", "on"]),
            select_option("remote_control", "Remote control", ["off", "on"]),
            {"id": "print_timeout", "name": "Loop timeout (--print-timeout)", "type": "text"},
        ]
    if runtime == "codex-cli":
        return [
            select_option(
                "effort",
                "Reasoning effort",
                CODEX_EFFORTS,
            ),
            select_option("plan", "Codex mode", ["on", "off"]),
            select_option("sandbox", "Codex sandbox", ["read-only", "workspace-write"]),
            select_option("approval", "Codex approvals", ["on-request", "untrusted", "never"]),
        ]
    if runtime == "grok-cli":
        return [
            select_option("effort", "Reasoning effort", GROK_EFFORTS),
            select_option(
                "permission_mode",
                "Permission mode",
                ["default", "acceptEdits", "auto", "dontAsk", "bypassPermissions", "plan"],
            ),
            {"id": "sandbox", "name": "Sandbox profile (--sandbox)", "type": "text"},
            {"id": "add_dirs", "name": "Extra workspace dirs (--add-dir)", "type": "text"},
            {"id": "agent", "name": "Grok agent (--agent)", "type": "text"},
            select_option("worktree", "Git worktree (--worktree)", ["off", "on"]),
            select_option("web_search", "Web search", ["on", "off"]),
            select_option("memory", "Cross-session memory", ["on", "off"]),
            {"id": "max_turns", "name": "Max turns (--max-turns)", "type": "text"},
        ]
    return []


def apply_runtime_controls(runtime, route, controls):
    """Fail closed rather than silently ignoring an unsupported desktop setting."""
    config = controls.get("config") or {}
    allowed = {option["id"]: option for option in runtime_settings(route["runtime"])}
    if controls.get("mode"):
        raise ValueError("This runtime does not support ACP session modes")
    for key, value in config.items():
        option = allowed.get(key)
        if not option or not isinstance(value, str):
            raise ValueError("Unsupported agent setting: " + str(key))
        if option["type"] == "select" and value not in [v["value"] for v in option["options"]]:
            raise ValueError("Invalid value for agent setting " + key)
        if key == "agent":
            runtime.set_agent(value)
        elif key == "effort":
            runtime.set_reasoning_effort(value)
        elif key == "mode":
            runtime.set_mode(value)
        elif key == "permission_mode":
            runtime.set_permission_mode(value)
        elif key == "sandbox":
            if route.get("runtime") in {"antigravity-cli", "grok-cli"}:
                runtime.set_sandbox(value)
            else:
                runtime.set_sandbox_backend(value)
        elif key == "add_dirs":
            runtime.set_add_dirs(value)
        elif key == "remote_agent":
            runtime.set_remote_agent(value)
        elif key == "remote_control":
            runtime.set_remote_control(value)
        elif key == "print_timeout":
            runtime.set_print_timeout(value)
        elif key == "worktree":
            runtime.set_worktree(value)
        elif key == "web_search":
            runtime.set_web_search(value)
        elif key == "memory":
            runtime.set_memory(value)
        elif key == "max_turns":
            runtime.set_max_turns(value)
        elif key == "approval":
            runtime.set_approval_policy(value)
    # Plan requires the initialized app-server; apply after restoring the thread.
    return config.get("plan")


async def cli_output(root, argv, vendor=None, timeout=20, *, include_stderr=False):
    """Bound output and terminate/reap the entire CLI process group on timeout/cancel."""
    import signal
    from superqode.herdr import child_env
    from superqode.tools.env_policy import is_secret_name

    env = child_env()
    if vendor:
        from superqode.providers.subscription_env import subscription_child_env

        env, _ = subscription_child_env(vendor, env)
    secrets = sorted(
        {v for k, v in env.items() if is_secret_name(k) and len(v) > 3}, key=len, reverse=True
    )
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=root,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=os.name != "nt",
    )

    async def read(stream):
        output = bytearray()
        while chunk := await stream.read(8192):
            output.extend(chunk)
            if len(output) > 256_000:
                raise ValueError(
                    "CLI output is too large. Use the vendor CLI for the complete result."
                )
        return output.decode(errors="replace")

    try:
        async with asyncio.timeout(timeout):
            stdout, stderr = await asyncio.gather(read(process.stdout), read(process.stderr))
            await process.wait()
        if process.returncode:
            raise ValueError(
                redact((stderr or stdout).strip()[:4000], secrets)
                or f"CLI exited {process.returncode}"
            )
        output = (
            "\n".join(part.strip() for part in (stdout, stderr) if part.strip())
            if include_stderr
            else stdout.strip()
        )
        return redact(output, secrets)
    except TimeoutError:
        raise ValueError("The CLI did not respond in time. Check sign-in and try again.") from None
    finally:
        if os.name != "nt":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError:
                # macOS can report EPERM for a group whose leader has exited.
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
        elif process.returncode is None:
            process.kill()
        await process.wait()


def cli_plan(route):
    """Only known interactive binaries, never ACP launch flags or package installers."""
    if route.get("custom"):
        return None
    from superqode.providers.subscription_login import get_login_spec, binary_path

    is_codex = (
        route.get("runtime") == "codex-cli"
        or route.get("subscription_vendor") == "codex"
        or route.get("agent_id") in {"codex", "codex-cli"}
    )
    if is_codex:
        from superqode.runtime.codex_cli import codex_binary

        binary = codex_binary()
        if binary is None:
            return None
    elif route.get("runtime") == "antigravity-cli":
        binary = agy_binary()
    elif route.get("subscription_vendor"):
        try:
            binary = binary_path(get_login_spec(route["subscription_vendor"]))
        except KeyError:
            binary = None
    else:
        from superqode.runtime.vendor_cli import VENDOR_CLI_SPECS

        spec = next((s for s in VENDOR_CLI_SPECS.values() if s.name == route.get("runtime")), None)
        binary = cli_binary(spec.binary) if spec else None
    if not binary:
        # Bundled ACP routes are selectable independently of subscription profiles.
        # Only explicitly known interactive binaries are launched without ACP flags.
        binaries = {
            "antigravity": "agy",
            "codex": "codex",
            "grok": "grok",
            "copilot": "copilot",
            "claude": "claude",
            "claude-code": "claude",
            "gemini": "gemini",
            "gemini-cli": "gemini",
            "qwen": "qwen",
            "kimi": "kimi",
            "opencode": "opencode",
            "goose": "goose",
            "kiro": "kiro-cli",
            "auggie": "auggie",
            "cursor": "cursor-agent",
            "cline": "cline",
            "prime-agent": "prime-agent",
            "muse": "muse",
            "droid": "droid",
        }
        name = binaries.get(route.get("agent_id")) or binaries.get(route.get("runtime"))
        if name and route.get("toolchain"):
            binary = shlex.split(route["command"])[0]
        else:
            binary = cli_binary(name)
    if not binary:
        return None
    from superqode.providers.subscription_env import subscription_child_env

    _, unset = (
        subscription_child_env(route["subscription_vendor"])
        if route.get("subscription_vendor")
        else ({}, [])
    )
    family = next(
        (
            identity
            for identity in (
                (route.get("runtime") or "").removesuffix("-cli"),
                route.get("subscription_vendor"),
                (route.get("agent_id") or "").removesuffix("-cli"),
            )
            if identity in {"codex", "grok", "antigravity", "gemini"}
        ),
        "",
    )
    return {"argv": [str(binary)], "unset_env": unset, "family": family}


async def vendor_help(root, route, path):
    plan = cli_plan(route)
    if not plan or not (family := plan.get("family")):
        raise ValueError("Install the vendor CLI to browse its commands.")
    path = command_path(path)
    text = ""
    for index in range(len(path) + 1):
        current = path[:index]
        args = help_arguments(family, current)
        if family == "antigravity" and current[-1:] == ["help"]:
            return {"text": text, "subcommands": [], "path": path}
        if family == "antigravity" and index > 1:
            # Some agy commands (for example plugin list) don't accept --help.
            # Read their group usage unless agy explicitly documents leaf help.
            if f"agy {current[0]} <subcommand> --help" not in text:
                return {"text": text, "subcommands": [], "path": path}
            args = [*current, "--help"]
        try:
            text = await cli_output(
                root, [*plan["argv"], *args], family, timeout=6, include_stderr=True
            )
        except ValueError as exc:
            if (
                family not in {"antigravity", "gemini"}
                or not current
                or not str(exc).startswith("Usage")
            ):
                raise
            text = str(exc)
        rows = command_rows(text)
        if index < len(path) and not any(row["id"] == path[index] for row in rows):
            raise ValueError(
                "The installed CLI no longer advertises this command. Refresh its help."
            )
    return {"text": text, "subcommands": rows, "path": path, "flags": command_flags(text)}


CODEX_QUERIES = (
    "account",
    "models",
    "sessions",
    "usage",
    "skills",
    "plugins",
    "apps",
    "hooks",
    "features",
    "permissions",
    "mcp",
    "config",
    "doctor",
)
AGY_QUERIES = {
    "models": ["models"],
    "agents": ["agents"],
    "conversations": ["conversations", "list"],
    "permissions": ["--print", "/permissions", "--output-format", "json"],
    "config": ["--print", "/config", "--output-format", "json"],
    "usage": ["--print", "/usage", "--output-format", "json"],
    "skills": ["--print", "/skills", "--output-format", "json"],
    "hooks": ["--print", "/hooks", "--output-format", "json"],
    "credits": ["--print", "/credits", "--output-format", "json"],
    "mcp": ["mcp", "list"],
    "plugins": ["plugin", "list"],
    "remote-control": ["remote-control", "status"],
    "changelog": ["changelog"],
    "version": ["--version"],
    "help": ["--help"],
}
GEMINI_QUERIES = {
    "version": ["--version"],
    "mcp": ["mcp", "list"],
    "extensions": ["extensions", "list"],
    "skills": ["skills", "list"],
    "hooks": ["hooks", "list"],
    "help": ["--help"],
}
GROK_QUERIES = {
    "models": ["models"],
    "inspect": ["inspect", "--json"],
    "doctor": ["doctor", "--json"],
    "sessions": ["sessions", "list"],
    "mcp": ["mcp", "list"],
    "plugins": ["plugin", "list"],
    "worktrees": ["worktree", "list"],
    "du": ["du", "--json"],
    "usage": ["usage"],
    "version": ["version"],
    "help": ["--help"],
}


def _query_family(route):
    runtime = route.get("runtime")
    agent_id = (route.get("agent_id") or "").removesuffix("-cli")
    if runtime == "codex-cli" or agent_id == "codex":
        return "codex"
    if runtime == "antigravity-cli" or agent_id == "antigravity":
        return "antigravity"
    if runtime == "gemini-cli" or agent_id == "gemini":
        return "gemini"
    if runtime == "grok-cli" or agent_id == "grok":
        return "grok"
    return ""


def command_catalog(route):
    family = _query_family(route)
    names = (
        CODEX_QUERIES
        if family == "codex"
        else tuple(AGY_QUERIES)
        if family == "antigravity"
        else tuple(GEMINI_QUERIES)
        if family == "gemini"
        else tuple(GROK_QUERIES)
        if family == "grok"
        else ()
    )
    return [{"id": name, "name": name.replace("-", " ").capitalize()} for name in names]


async def run_command(root, route, command, status, cursor=None):
    if not route.get("available"):
        raise ValueError(route.get("issue") or "Install this CLI and sign in first.")
    if command not in {item["id"] for item in command_catalog(route)}:
        raise ValueError("This agent does not support the selected native command")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 4000):
        raise ValueError("Invalid pagination cursor")
    status("Reading " + command + " from the installed agent…")
    family = _query_family(route)
    if family == "antigravity":
        binary = agy_binary()
        if not binary:
            raise ValueError("Install Antigravity CLI: https://antigravity.google/docs/cli-install")
        argv = [binary, *AGY_QUERIES[command]]
        raw = await cli_output(root, argv, route.get("subscription_vendor"))
        if "--output-format" in argv and "json" in argv:
            import json as _json

            try:
                parsed = _json.loads(raw)
                if isinstance(parsed, dict):
                    cmd_obj = parsed.get("command")
                    data = cmd_obj.get("data") if isinstance(cmd_obj, dict) else parsed
                    text = str(parsed.get("response") or "").strip()
                    if not text:
                        text = _json.dumps(data, indent=2, sort_keys=True)
                    return {"text": text, "data": data}
            except ValueError:
                pass
        return {"text": raw}
    if family == "gemini":
        binary = shutil.which("gemini")
        if not binary:
            raise ValueError("Install Gemini CLI: npm install -g @google/gemini-cli")
        return {
            "text": await cli_output(
                root, [binary, *GEMINI_QUERIES[command]], route.get("subscription_vendor")
            )
        }
    if family == "grok":
        if command == "usage":
            from superqode.runtime.vendor_hub import fetch_grok_quota

            result = await fetch_grok_quota(root)
            return {
                "text": result.get("response") or "Grok usage loaded.",
                "data": result,
            }
        binary = grok_binary()
        if not binary:
            raise ValueError("Install Grok CLI from https://x.ai/cli and run `grok login`.")
        argv = [binary, *GROK_QUERIES[command]]
        raw = await cli_output(
            root, argv, route.get("subscription_vendor") or "grok", include_stderr=True
        )
        if "--json" in argv:
            import json as _json

            try:
                parsed = _json.loads(raw)
                return {
                    "text": f"Grok {command} loaded.",
                    "data": parsed,
                }
            except ValueError:
                pass
        return {"text": raw}
    from superqode.agent.loop import AgentConfig
    from superqode.runtime.codex_cli import CodexCLIRuntime
    from superqode.codex_commands import redact_codex_data

    runtime = CodexCLIRuntime(
        config=AgentConfig(provider="agent", model="", working_directory=root),
        billing_requested="subscription" if route.get("subscription_vendor") else "agent-managed",
        request_timeout=45 if command == "apps" else 20,
    )
    try:
        await runtime.verify_account()
        label = command.capitalize()
        if command == "models":
            result = await runtime.models(cursor=cursor)
        elif command == "sessions":
            result = await runtime.list_threads(cursor=cursor)
        elif command == "config":
            result = await runtime.read_config()
        elif command in {"account", "usage", "doctor"}:
            result = await getattr(runtime, command)()
        elif command == "plugins":
            result = await runtime.inspect(command, cursor=cursor, local_marketplaces=True)
            if runtime.capabilities.supports("plugin/list", "marketplaceKinds"):
                label = "Local plugin marketplaces"
        else:
            result = await runtime.inspect(command, cursor=cursor)
        safe = redact_codex_data(result)
        return {
            "data": safe,
            "text": label + " loaded from Codex.",
            "next_cursor": result.get("nextCursor", "") if isinstance(result, dict) else "",
        }
    finally:
        await runtime.aclose()
