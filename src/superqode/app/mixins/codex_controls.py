"""Additional controls for the native Codex connection."""

from __future__ import annotations

import json
import inspect
import shlex

from rich.text import Text

from superqode.codex_commands import CODEX_COMMANDS, codex_options, redact_codex_data


class CodexControlsMixin:
    def _codex_show_mcp_login(self, log, result):
        from urllib.parse import urlsplit

        url = result.get("authorizationUrl", "")
        parsed = urlsplit(url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Codex returned an invalid MCP authorization URL")
        text = Text("\nCodex MCP sign-in\nOpen this authorization URL yourself:\n")
        text.append(url)
        text.append("\nCodex completes and stores the MCP login.")
        log.write(text)

    def _codex_help(self, log):
        text = Text("\nCodex commands\n\n")
        for command, description in CODEX_COMMANDS:
            text.append(f"  :codex {command:<13} {description}\n")
        text.append(
            "\nNew controls use Codex CLI. SDK connections retain their existing session controls.\n"
            "Codex owns these inventories; SuperQode's :mcp and :skills manage separate tools.\n"
            "Use :codex native for all commands supported by the installed Codex CLI.\n"
        )
        log.write(text)

    def _codex_control_result(self, log, label, result, *, command=None):
        if (
            command == "history"
            and isinstance(result, dict)
            and result.get("message")
            and result.get("data") == []
        ):
            log.add_info(result["message"])
            return
        safe = redact_codex_data(result)
        content = json.dumps(safe, indent=2, ensure_ascii=False, default=str)
        text = Text(f"\nCodex {label}\n\n")
        text.append(content[:32000])
        if len(content) > 32000:
            text.append("\nDisplay shortened; use a narrower query or Codex CLI for full output.")
        if isinstance(result, dict) and result.get("nextCursor") and command:
            text.append(f"\nNext page: :codex {command} --cursor {result['nextCursor']}")
        log.write(text)

    def _codex_extended_cmd(self, sub, rest, log):
        supported = {
            "help",
            "doctor",
            "new",
            "unarchive",
            "login",
            "usage",
            "mcp",
            "skills",
            "plugins",
            "apps",
            "hooks",
            "features",
            "config",
            "permissions",
            "plan",
            "ps",
            "stop",
            "cancel",
            "agents",
            "rollout",
            "pwd",
            "diff",
            "copy",
            "history",
            "tools",
            "attach",
            "turn-options",
            "update",
            "remote-control",
            "cloud",
            "apply",
            "policy",
            "acp",
        }
        if sub not in supported:
            return False
        if sub == "features" and rest.startswith(("enable ", "disable ")):
            self._codex_hub_action_cmd("features", rest, log)
            return True
        if sub == "mcp" and rest.startswith(("add ", "remove ", "logout ")):
            self._codex_hub_action_cmd("mcp", rest, log)
            return True
        if (
            sub == "plugins"
            and rest
            and rest.split(maxsplit=1)[0] in {"add", "install", "remove", "marketplace"}
        ):
            self._codex_hub_action_cmd("plugin", rest, log)
            return True

        try:
            if sub == "help":
                self._codex_help(log)
                return True
            if sub == "acp":
                self._connect_acp_cmd(("codex " + rest).strip(), log)
                return True
            if sub in {"update", "remote-control", "cloud", "apply"}:
                self._codex_hub_action_cmd(sub, rest, log)
                return True
            if sub == "policy":
                self._codex_policy_cmd(rest, log)
                return True
            if sub == "diff":
                pending = self._handle_diff(rest, log)
                if inspect.isawaitable(pending):
                    self.run_worker(pending, exclusive=False)
                return True
            if sub == "copy":
                self._handle_copy(log, rest or "response")
                return True
            # Parse before connecting: invalid input must not start an agent.
            if sub in {
                "skills",
                "plugins",
                "apps",
                "hooks",
                "features",
                "mcp",
                "permissions",
                "ps",
                "agents",
            }:
                options = None
                if sub == "mcp" and (rest in {"reload", "verbose"} or rest.startswith("login ")):
                    options = {}
                elif sub == "permissions" and (
                    rest in {"on-request", "never", "untrusted", "mediated"}
                    or rest.startswith(("profile ", "granular "))
                ):
                    options = {}
                    if rest.startswith("granular "):
                        options["policy"] = {"granular": json.loads(rest.removeprefix("granular "))}
                else:
                    flags = ("--reload",) if sub in {"skills", "plugins", "apps"} else ()
                    values = (
                        ("--cursor",)
                        if sub in {"apps", "features", "mcp", "permissions", "ps", "agents"}
                        else ()
                    )
                    options = codex_options(rest, flags=flags, values=values)
            elif sub == "login":
                if rest not in {"", "--device-auth", "status", "cancel"}:
                    raise ValueError("Usage: :codex login [--device-auth|status|cancel]")
            elif sub == "plan":
                if rest not in {"", "on", "off"}:
                    raise ValueError("Usage: :codex plan [on|off]")
            elif sub == "usage":
                options = codex_options(rest, flags=("--tokens",))
            elif sub == "history":
                options = codex_options(rest, values=("--cursor",))
            elif sub == "turn-options":
                options = {} if rest == "reset" else json.loads(rest) if rest else None
                if rest and not isinstance(options, dict):
                    raise ValueError("Usage: :codex turn-options <JSON object>|reset")
                if isinstance(options, dict) and options.keys() - {
                    "outputSchema",
                    "summary",
                    "serviceTier",
                    "clientUserMessageId",
                }:
                    raise ValueError(
                        "Turn options accept outputSchema, summary, serviceTier and clientUserMessageId"
                    )
            elif sub == "attach":
                if not rest or len(shlex.split(rest)) != 1:
                    raise ValueError("Usage: :codex attach ws://127.0.0.1:<port>|stdio")
            elif sub == "unarchive":
                if not rest or len(rest.split()) != 1 or rest.startswith("-"):
                    raise ValueError("Usage: :codex unarchive <thread_id>")
            elif sub not in {"new"} and rest:
                raise ValueError(f"Usage: :codex {sub}")

            runtime = self._codex_runtime_or_connect(log)
            if getattr(runtime, "name", "") != "codex-cli":
                log.add_info(
                    f":codex {sub} requires Codex CLI. Select :connect codex to use it; your SDK connection is still active."
                )
                return True
            idle_only = {
                "new",
                "plan",
                "login",
                "permissions",
                "unarchive",
                "attach",
                "turn-options",
            }
            if (
                sub in idle_only
                and not (sub == "login" and rest in {"status", "cancel"})
                or sub == "mcp"
                and rest == "reload"
            ) and self.is_busy:
                raise ValueError(
                    "A Codex task is running; cancel it or wait before changing the session"
                )

            def read(operation, label=None, command=None):
                self._codex_async_read(
                    log,
                    sub,
                    runtime,
                    operation,
                    lambda result: self._codex_control_result(
                        log, label or sub, result, command=command
                    ),
                )

            if sub == "new":
                read(lambda: runtime.new_thread(rest), "new chat")
            elif sub == "unarchive":
                read(lambda: runtime.unarchive_thread(rest), "unarchive")
            elif sub == "login":
                if rest == "status":
                    self._codex_account_cmd(log)
                elif rest == "cancel":
                    read(runtime.cancel_login, "sign-in cancelled")
                else:
                    self._codex_async_read(
                        log,
                        "login",
                        runtime,
                        lambda: runtime.login(device=rest == "--device-auth"),
                        lambda result: self._codex_show_login(log, result),
                    )
            elif sub == "usage":
                read(
                    lambda: runtime.usage(tokens=bool(options.get("--tokens"))),
                    "token activity" if options.get("--tokens") else "rate limits",
                )
            elif sub == "config":
                read(runtime.read_config, "configuration and requirements (redacted)")
            elif sub == "doctor":
                read(runtime.doctor, "installation health (redacted)")
            elif sub == "plan":
                if not rest:
                    log.add_info(
                        f"Codex collaboration mode: {runtime._collaboration_mode or 'configured default'}. Use :codex plan on or :codex plan off."
                    )
                else:
                    read(lambda: runtime.set_plan_mode(rest == "on"), "collaboration mode")
            elif sub == "history":
                read(
                    lambda: runtime.thread_history(cursor=options.get("--cursor")),
                    "earlier messages and tool history",
                    command="history",
                )
            elif sub == "tools":
                self._codex_control_result(log, "SuperQode tools", runtime._dynamic_tool_specs())
            elif sub == "attach":
                read(lambda: runtime.attach_server(rest), "local harness connection")
            elif sub == "turn-options":
                if options is None:
                    self._codex_control_result(log, "next-turn options", runtime._next_turn_options)
                else:
                    read(lambda: runtime.set_turn_options(options), "next-turn options")
            elif sub == "permissions" and rest == "mediated":
                read(runtime.set_mediated_profile, "mediated permissions")
            elif sub == "permissions" and rest.startswith("profile "):
                profile = rest.removeprefix("profile ").strip()
                if not profile or len(shlex.split(profile)) != 1:
                    raise ValueError("Usage: :codex permissions profile <id>")
                read(lambda: runtime.select_permission_profile(profile), "permission profile")
            elif sub == "permissions" and (
                rest in {"on-request", "never", "untrusted"} or rest.startswith("granular ")
            ):
                policy = options["policy"] if rest.startswith("granular ") else rest
                runtime.set_approval_policy(policy)
                log.add_success(
                    f"Codex approval policy: {rest} (next turn). Sandbox unchanged; :codex sandbox controls filesystem access."
                )
            elif sub == "mcp" and rest.startswith("login "):
                name = rest.removeprefix("login ").strip()
                if not name or len(shlex.split(name)) != 1:
                    raise ValueError("Usage: :codex mcp login <server>")
                self._codex_async_read(
                    log,
                    "MCP sign-in",
                    runtime,
                    lambda: runtime.mcp_login(name),
                    lambda result: self._codex_show_mcp_login(log, result),
                )
            elif sub == "mcp" and rest == "reload":
                read(runtime.reload_mcp, "MCP configuration reloaded")
            elif sub in {"ps", "stop"}:
                read(
                    lambda: runtime.background_terminals(
                        stop=sub == "stop", cursor=options.get("--cursor") if sub == "ps" else None
                    ),
                    "background terminals",
                    command="ps" if sub == "ps" else None,
                )
            elif sub == "cancel":
                runtime.cancel()
                log.add_info("Codex turn interruption requested.")
            elif sub == "agents":
                read(
                    lambda: runtime.list_threads(
                        descendants=True, all_cwds=True, cursor=options.get("--cursor")
                    ),
                    "descendant agent sessions; :codex resume <id> switches thread",
                    command="agents",
                )
            elif sub == "pwd":
                log.add_info(f"Codex directory: {runtime.config.working_directory}")
            elif sub == "rollout":

                async def path():
                    if not runtime.thread_id:
                        return {"path": None, "message": "No Codex thread is active"}
                    result = await runtime.read_thread()
                    return {
                        "threadId": runtime.thread_id,
                        "path": result.get("thread", {}).get("path"),
                    }

                read(path, "saved transcript")
            else:
                read(
                    lambda: runtime.inspect(
                        sub, reload=bool(options.get("--reload")), cursor=options.get("--cursor")
                    ),
                    command=sub,
                )
        except Exception as exc:
            log.add_error(f"Codex {sub}: {exc}")
        return True

    def _codex_plan_slash(self, prompt, log):
        if self.is_busy:
            log.add_error("Wait for the current Codex turn before entering Plan mode.")
            return
        runtime = self._codex_runtime_or_connect(log)

        def ready(result):
            if prompt and not self.is_busy:
                self._handle_message(prompt, log)
            else:
                self._codex_control_result(log, "collaboration mode", result)

        self._codex_async_read(log, "plan", runtime, lambda: runtime.set_plan_mode(True), ready)

    def _codex_model_slash(self, arguments, log):
        from superqode.vendor_command_help import CODEX_EFFORTS

        if self.is_busy:
            log.add_error("Wait for the current Codex turn before changing models.")
            return
        try:
            model = effort = ""
            for word in shlex.split(arguments):
                if word.startswith("--reasoning="):
                    effort = word.removeprefix("--reasoning=")
                    if effort not in CODEX_EFFORTS:
                        raise ValueError(f"Unsupported Codex reasoning effort: {effort}")
                elif word.startswith("-") or model:
                    raise ValueError(
                        "Use /model [model] [--reasoning=<level>], or :codex native for all model options."
                    )
                else:
                    model = word
            if model:
                self._codex_model_cmd(model, log)
            if effort:
                self._codex_effort_cmd(effort, log)
        except ValueError as exc:
            log.add_error(str(exc))

    @staticmethod
    def _codex_show_login(log, result):
        # Show only the public sign-in URL and one-time code, never tokens.
        url = result.get("authUrl") or result.get("verificationUrl")
        if not url:
            log.add_error("Codex returned no sign-in URL. Run codex login in another terminal.")
            return
        text = Text("\nSign in to Codex with ChatGPT\n\n")
        text.append(url)
        if result.get("userCode"):
            text.append(f"\nOne-time code: {result['userCode']}")
        text.append(
            "\nComplete sign-in, then use :codex account to check it. :codex login cancel cancels this sign-in.\n"
        )
        log.write(text)

    def _codex_hub_action_cmd(self, category: str, rest: str, log) -> None:
        from pathlib import Path
        from superqode.runtime.vendor_hub import run_codex_action

        try:
            parts = shlex.split(rest)
        except ValueError as exc:
            log.add_error(f"Invalid Codex arguments: {exc}")
            return
        if category in {"update", "apply"}:
            action = category
            args = parts
        else:
            action = (
                parts[0].lower()
                if parts
                else ("list" if category in {"cloud", "features", "mcp", "plugin"} else "start")
            )
            args = parts[1:]

        async def _execute() -> None:
            log.add_info(
                f"Running codex {category} {action if action != category else ''}…".strip()
            )
            try:
                res = await run_codex_action(Path.cwd(), category, action, args)
                text = str(res.get("text") or "").strip()
                if text:
                    log.add_info(text[:16000])
                else:
                    log.add_success(f"Codex {category} completed.")
                if category == "update":
                    self._codex_models = None
            except Exception as exc:  # noqa: BLE001
                log.add_error(f"Codex {category}: {exc}")

        self.run_worker(_execute(), exclusive=False)

    def _codex_policy_cmd(self, rest: str, log) -> None:
        from pathlib import Path
        from superqode.runtime.vendor_permissions import (
            read_codex_permissions,
            update_codex_permissions,
        )

        tokens = shlex.split(rest) if rest else []
        scope = "global"
        if "--project" in tokens:
            scope = "project"
            tokens = [t for t in tokens if t != "--project"]
        elif "--global" in tokens:
            scope = "global"
            tokens = [t for t in tokens if t != "--global"]

        if not tokens or tokens[0].lower() in {"show", "get", "list"}:
            state = read_codex_permissions(workspace=Path.cwd(), scope=scope)
            self._codex_control_result(log, f"native policy ({state['path']})", state["settings"])
            return

        if tokens[0].lower() == "set":
            tokens = tokens[1:]
        if len(tokens) < 2:
            raise ValueError(
                "Usage: :codex policy [show|set <approval_policy|sandbox_mode|model_reasoning_effort|web_search> <value>] [--project]"
            )
        key, value = tokens[0], tokens[1]
        if value.lower() in {"default", "clear", "none"} and key in {
            "model_reasoning_effort",
            "web_search",
        }:
            value = ""
        updated = update_codex_permissions({key: value}, workspace=Path.cwd(), scope=scope)
        log.add_success(
            f"Updated {updated['path']}: {key} = {updated['settings'].get(key) or '(default)'}"
        )
