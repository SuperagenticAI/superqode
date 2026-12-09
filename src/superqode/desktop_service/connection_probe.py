"""Check agent startup and account metadata without sending a model prompt."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import shlex
import time


async def _antigravity_model_efforts(root, binary, models, levels):
    """Read model-specific effort tiers, inferring from variant slugs before probing."""
    from .connection_controls import cli_output

    level_set = set(levels)
    families: dict[str, list[tuple[dict, str]]] = {}
    for model in models:
        model_id = str(model.get("id") or "")
        base, sep, suffix = model_id.rpartition("-")
        if base and sep and suffix in level_set:
            families.setdefault(base, []).append((model, suffix))

    # When `agy models` already lists multiple effort variants for a model
    # family (e.g. gemini-4-neon-low/medium/high/xhigh), derive the supported
    # effort tiers directly instead of spawning a cold agy language server per
    # model. Models without sibling variants still fall back to `/effort`.
    to_probe = []
    for model in models:
        model_id = str(model.get("id") or "")
        base, sep, suffix = model_id.rpartition("-")
        siblings = families.get(base, []) if base and sep and suffix in level_set else []
        if len(siblings) >= 2:
            available = {tier for _, tier in siblings}
            model["reasoning_efforts"] = [level for level in levels if level in available]
            model["current_reasoning_effort"] = suffix
        else:
            to_probe.append(model)

    if not to_probe:
        return

    slots = asyncio.Semaphore(4)

    async def check(model):
        async with slots:
            try:
                selection = [f"--model={model['id']}"] if model["id"] else []
                output = await cli_output(
                    root,
                    [binary, *selection, "--print", "/effort", "--output-format", "json"],
                    "antigravity",
                    timeout=5,
                )
                data = json.loads(output)["command"]["data"]
                if data.get("adjustable") is False:
                    model["reasoning_efforts"] = []
                elif isinstance(data.get("available"), list):
                    model["reasoning_efforts"] = [
                        level for level in levels if level in data["available"]
                    ]
                    if isinstance(data.get("current"), str):
                        model["current_reasoning_effort"] = data["current"]
            except (AttributeError, KeyError, OSError, TypeError, ValueError):
                pass

    try:
        async with asyncio.timeout(9):
            await asyncio.gather(*(check(model) for model in to_probe))
    except TimeoutError:
        pass


async def probe_route(
    root: Path,
    route: dict,
    status,
    method_id=None,
    terminal_method=None,
    protocol_policy=None,
    protocol_version=None,
):
    if not route.get("available"):
        raise ValueError(route.get("issue") or "Install this agent before connecting.")
    status("Checking " + str(route.get("name") or "agent") + " without a coding prompt…")
    if route.get("desktop_kind") == "acp":
        from .acp_worker import DesktopACPClient

        async def deny_tools(*args):
            raise PermissionError(
                "Connection checks do not execute tools. Start a coding task first."
            )

        class ProbeTerminals:
            create = output = wait_for_exit = kill = release = staticmethod(deny_tools)

        missing_packages = False

        async def diagnostic(message):
            nonlocal missing_packages
            summary = dependency_install_message(message)
            if summary:
                if not missing_packages:
                    status(summary)
                missing_packages = True
                return
            if missing_packages:
                return
            status(message[:500])

        commands_ready = asyncio.Event()

        async def _note_commands(_commands):
            commands_ready.set()

        client = DesktopACPClient(
            root,
            route["command"],
            launch_argv=route.get("command_argv") or shlex.split(route["command"]),
            own_process_group=True,
            initialize_only=True,
            protocol_policy=protocol_policy,
            protocol_version=protocol_version,
            terminal_auth_supported=Path(
                (route.get("command_argv") or shlex.split(route["command"]))[0]
            ).name
            not in {"sh", "bash", "zsh", "fish", "ssh", "env"},
            allow_host_tools=False,
            subscription_vendor=route.get("subscription_vendor"),
            extra_env=route.get("extra_env"),
            traffic_log_enabled=False,
            terminal_service=ProbeTerminals(),
            on_permission_request=deny_tools,
            on_thinking=diagnostic,
            on_available_commands=_note_commands,
        )
        try:
            if not await asyncio.wait_for(client.start(), timeout=30):
                detail = client.last_startup_error or "The ACP agent could not initialize."
                if missing_packages:
                    detail = dependency_install_message("network was disabled")
                raise ValueError(dependency_install_message(detail) or detail)
            methods = getattr(client, "get_auth_methods", lambda: [])()
            if terminal_method:
                return terminal_auth_plan(route, methods, terminal_method)
            if method_id:
                status("Complete sign-in with the selected agent. No coding prompt is sent.")
                await client.authenticate(method_id)
            try:
                if hasattr(client, "_restore_or_create_session") and not await asyncio.wait_for(
                    client._restore_or_create_session(), timeout=30
                ):
                    raise ValueError("The agent could not create a session")
            except Exception as exc:
                if getattr(exc, "acp_code", None) != -32000:
                    raise
                return {
                    "connected": False,
                    "state": "authentication-required",
                    "auth_methods": public_auth_methods(methods),
                    "message": "Choose a sign-in method offered by this agent, then check the connection again.",
                    "initialization": client.get_initialization_info(),
                    "protocol_policy": client.protocol_policy,
                }
            # Many ACP servers (including `agy acp`) push `available_commands_update`
            # asynchronously right after `session/new`. Wait briefly so the probe
            # reliably captures live slash commands on the first connect.
            if not getattr(client, "get_available_commands_cached", lambda: [])():
                try:
                    await asyncio.wait_for(commands_ready.wait(), timeout=1.0)
                except asyncio.TimeoutError:
                    pass
            models = client.get_session_models()
            command = shlex.split(route["command"])
            if command and Path(command[0]).name == "opencode":
                from superqode.providers.opencode_models import get_opencode_models

                try:
                    lookup = (
                        get_opencode_models(executable=command[0], cwd=root)
                        if route.get("toolchain")
                        else get_opencode_models()
                    )
                    catalog = await asyncio.wait_for(lookup, timeout=12)
                except Exception:
                    catalog = []
                metadata = {m["id"]: m for m in catalog if not m.get("catalog_unavailable")}
                models = {
                    **models,
                    "availableModels": [
                        {
                            **row,
                            "free": bool(
                                metadata.get(row.get("modelId") or row.get("id"), {}).get("is_free")
                            ),
                        }
                        for row in models.get("availableModels", [])
                    ],
                }
            return {
                "connected": True,
                "message": "Antigravity ACP session ready via Google Sign-In."
                if route.get("subscription_vendor") == "antigravity"
                else "ACP session ready. Account and model access unverified.",
                "checked_at": time.time(),
                "route_digest": route.get("digest", ""),
                "initialization": getattr(client, "get_initialization_info", lambda: {})(),
                "protocol_policy": client.protocol_policy,
                "auth_methods": public_auth_methods(methods),
                "session": {
                    "capabilities": client.get_agent_capabilities(),
                    "models": models,
                    "modes": client.get_session_modes(),
                    "config_options": client.get_session_config_options(),
                    "commands": getattr(client, "get_available_commands_cached", lambda: [])(),
                },
            }
        finally:
            supports_close = getattr(client, "negotiated_version", 1) == 2 or (
                hasattr(client, "_supports_session_capability")
                and client._supports_session_capability("close")
            )
            if supports_close and client.get_session_id():
                try:
                    await asyncio.wait_for(client.close_session(), 3)
                except Exception:
                    pass
            await client.stop()
    if route.get("runtime") == "codex-cli":
        from superqode.agent.loop import AgentConfig
        from superqode.runtime.codex_cli import CodexCLIRuntime

        runtime = CodexCLIRuntime(
            config=AgentConfig(provider="agent", model="", working_directory=root),
            billing_requested="subscription"
            if route.get("subscription_vendor")
            else "agent-managed",
            request_timeout=15,
        )
        try:
            await runtime.verify_account()
            data = await runtime.account()
            account = data.get("account") or {}
            try:
                models = (await runtime.model_catalog()).get("data", [])
            except Exception:
                models = []
            from .connection_controls import runtime_settings

            public_models = [
                {
                    "id": m.get("model") or m.get("id"),
                    "name": m.get("displayName") or m.get("model") or m.get("id"),
                    "reasoning_efforts": [
                        e.get("reasoningEffort")
                        for e in m.get("supportedReasoningEfforts", [])
                        if isinstance(e, dict) and e.get("reasoningEffort")
                    ],
                    "current_reasoning_effort": m.get("defaultReasoningEffort") or "",
                }
                for m in models
                if m.get("model") or m.get("id")
            ]
            default_model = next(
                (m.get("model") or m.get("id") for m in models if m.get("isDefault")), ""
            )
            return {
                "connected": bool(account),
                "identity": account.get("email") or account.get("name") or "",
                "message": "ChatGPT account connected to Codex."
                if account.get("type") in {"chatgpt", "chatgptAuthTokens"}
                else "Codex account checked; the agent owns its model access.",
                "models": [
                    {
                        "id": m.get("model") or m.get("id"),
                        "name": m.get("displayName") or m.get("model") or m.get("id"),
                    }
                    for m in models
                    if m.get("model") or m.get("id")
                ],
                "session": {
                    "models": {"availableModels": public_models, "currentModelId": default_model},
                    "config_options": runtime_settings("codex-cli"),
                    "commands": [
                        {
                            "name": "plan",
                            "description": "Run a Codex Plan turn",
                            "input": {"hint": "<task>"},
                        },
                        {
                            "name": "review",
                            "description": "Review changes with Codex",
                            "input": {"hint": "[--uncommitted|--base <branch>|--commit <sha>]"},
                        },
                    ],
                },
            }
        finally:
            await runtime.aclose()
    if route.get("runtime") == "antigravity-cli":
        from superqode.runtime.antigravity_cli import discover_antigravity_slash_commands
        from superqode.runtime.cli_binaries import agy_binary
        from superqode.runtime.antigravity_status import parse_agy_models, probe_antigravity_cli
        from superqode.vendor_command_help import antigravity_efforts, antigravity_modes
        from .connection_controls import cli_output, runtime_settings

        binary = agy_binary()
        if not binary:
            raise ValueError("Install Antigravity CLI: https://antigravity.google/docs/cli-install")
        output = await cli_output(root, [binary, "models"], route.get("subscription_vendor"))
        models = parse_agy_models(output)
        try:
            help_text = await cli_output(
                root,
                [binary, "--help"],
                route.get("subscription_vendor"),
                timeout=6,
                include_stderr=True,
            )
            efforts = antigravity_efforts(help_text) or ["low", "medium", "high"]
            modes = antigravity_modes(help_text) or ["auto", "accept-edits", "plan"]
        except (OSError, ValueError):
            efforts = ["low", "medium", "high"]
            modes = ["auto", "accept-edits", "plan"]
        default = {"id": ""}
        status_info = await asyncio.to_thread(probe_antigravity_cli)
        if status_info.version and status_info.version >= (1, 5, 7):
            await _antigravity_model_efforts(root, binary, [default, *models], efforts)
        return {
            "connected": False,
            "configured": True,
            "checked_at": time.time(),
            "message": "Antigravity models loaded. Google Sign-In and model access are verified by agy when a task starts."
            if models
            else "Antigravity returned no models. Check Google Sign-In in agy and refresh.",
            "session": {
                "models": {"availableModels": models, "defaultModelSettings": default},
                "config_options": runtime_settings(
                    "antigravity-cli",
                    antigravity_efforts=efforts,
                    antigravity_modes=modes,
                ),
                "commands": discover_antigravity_slash_commands(root),
            },
        }
    if route.get("runtime") in {"grok-cli", "copilot-cli"}:
        from superqode.runtime.cli_binaries import cli_binary
        from .connection_controls import cli_output

        binary_name = "grok" if route["runtime"] == "grok-cli" else "copilot"
        binary = cli_binary(binary_name)
        if not binary:
            raise ValueError("Install and sign in to " + binary_name + " before loading models.")
        if binary_name == "grok":
            from superqode.providers.grok_cli_auth import parse_cli_models_output
            from superqode.runtime.vendor_hub import discover_grok_slash_commands
            from superqode.vendor_command_help import GROK_EFFORTS
            from .connection_controls import runtime_settings

            data = parse_cli_models_output(await cli_output(root, [binary, "models"], "grok"))
            models = [
                {"id": identity, "name": identity, "reasoning_efforts": list(GROK_EFFORTS)}
                for identity in data["models"]
            ]
            default_model = str(data.get("default") or "")
            return {
                "connected": False,
                "configured": bool(models),
                "message": "Grok subscription models loaded. The CLI verifies access when a task starts."
                if models
                else "No models returned. Sign in with grok login and refresh.",
                "session": {
                    "models": {"availableModels": models, "currentModelId": default_model},
                    "config_options": runtime_settings("grok-cli"),
                    "commands": discover_grok_slash_commands(root),
                },
            }
        else:
            # Copilot's account catalog and modes are exposed over its ACP session.
            metadata = await probe_route(
                root,
                {
                    **route,
                    "desktop_kind": "acp",
                    "command": str(binary) + " --acp",
                    "command_argv": [str(binary), "--acp"],
                },
                status,
            )
            session = metadata.get("session") or {}
            metadata["session"] = {"models": session.get("models", {})}
            metadata["allow_manual_model"] = False
            return metadata
    if route.get("runtime") == "copilot-sdk":
        from superqode.agent.loop import AgentConfig
        from superqode.runtime.copilot_sdk import CopilotSDKRuntime

        runtime = CopilotSDKRuntime(
            config=AgentConfig(provider="agent", model="", working_directory=root),
            billing_requested="subscription",
        )
        try:
            models = await asyncio.wait_for(runtime.models(), timeout=30)
            return {
                "connected": True,
                "message": "Copilot account models loaded. An empty catalog means Copilot chooses the model for your plan.",
                "session": {"models": {"availableModels": models}},
                "allow_manual_model": False,
            }
        finally:
            await runtime.aclose()
    from superqode.providers.subscription_login import get_login_spec, has_local_login

    vendor = route.get("subscription_vendor")
    if vendor:
        try:
            spec = get_login_spec(vendor)
            configured = has_local_login(spec)
        except KeyError:
            configured = False
        return {
            "connected": False,
            "configured": configured,
            "message": "Existing local sign-in found. The vendor verifies access when coding starts."
            if configured
            else "Sign in with this agent's account before starting a task.",
        }
    return {"connected": False, "message": "Agent installed. Access is checked when coding starts."}


def dependency_install_message(text: str) -> str:
    """Turn uv's offline resolver transcript into one install instruction."""
    lowered = text.lower()
    if (
        "network was disabled" in lowered
        or "no solution found when resolving tool dependencies" in lowered
    ):
        return (
            "This agent's packages are not installed. Choose Install agent to download "
            "the current release and its dependencies. A connection check does not download packages."
        )
    return ""


def public_auth_methods(methods):
    return [
        {
            key: str(row.get(key) or ("agent" if key == "type" else ""))[:1000]
            for key in ("id", "name", "description", "type")
        }
        for row in methods[:30]
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    ]


def terminal_auth_plan(route, methods, method_id):
    from superqode.tools.env_policy import is_secret_name
    from superqode.providers.subscription_env import subscription_child_env
    import re
    import shutil

    method = next(
        (m for m in methods if m.get("id") == method_id and m.get("type") == "terminal"), None
    )
    if not method:
        raise ValueError("This agent did not advertise the selected terminal sign-in method")
    argv = route.get("command_argv") or shlex.split(route["command"])
    args, env = method.get("args", []), method.get("env", {})
    if (
        not isinstance(args, list)
        or len(args) > 100
        or any(not isinstance(v, str) or len(v) > 4000 or "\0" in v for v in args)
    ):
        raise ValueError("The agent returned invalid terminal login arguments")
    if not isinstance(env, dict) or len(env) > 50:
        raise ValueError("The agent returned invalid terminal login environment")
    for name, value in env.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name)
            or not isinstance(value, str)
            or len(value) > 4000
            or "\0" in value
        ):
            raise ValueError("The agent returned invalid terminal login environment")
        if (
            is_secret_name(name)
            or name
            in {"PATH", "ENV", "BASH_ENV", "ZDOTDIR", "NODE_OPTIONS", "PYTHONPATH", "PYTHONHOME"}
            or name.startswith(("DYLD_", "LD_"))
            or any(part in name.upper() for part in ("PROXY", "CERT", "TLS", "TRUST"))
        ):
            raise ValueError(
                "This terminal sign-in changes sensitive environment settings. Use the vendor's manual sign-in instructions."
            )
    if not argv or Path(argv[0]).name in {"sh", "bash", "zsh", "fish", "ssh", "env"}:
        raise ValueError("Use an executable ACP launch command before terminal sign-in")
    executable = shutil.which(argv[0])
    if not executable:
        raise ValueError("Install this agent before signing in")
    unset = []
    if route.get("subscription_vendor"):
        _, unset = subscription_child_env(route["subscription_vendor"])
    return {
        "argv": [executable, *argv[1:], *args],
        "env": {**(route.get("extra_env") or {}), **env},
        "unset_env": unset,
        "reference": route["id"],
        "digest": route["digest"],
        "method": method_id,
    }
