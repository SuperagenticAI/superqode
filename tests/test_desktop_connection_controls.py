"""Native CLI settings must reach real processes without sending discovery prompts."""

import asyncio
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_desktop_connect_workflow import desktop  # noqa: F401
from superqode.desktop_service.connection_controls import (
    apply_runtime_controls,
    cli_output,
    cli_plan,
    run_command,
)
from superqode.desktop_service.connection_probe import probe_route
from superqode.runtime.antigravity_status import parse_agy_models


@pytest.fixture
def agy(tmp_path, monkeypatch):
    binary = tmp_path / "agy"
    trace = tmp_path / "trace.jsonl"
    binary.write_text(
        "#!" + sys.executable + "\n"
        "import json, os, sys\n"
        f"with open({str(trace)!r}, 'a') as f: f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "assert '--version' in sys.argv or 'GEMINI_API_KEY' not in os.environ\n"
        "if sys.argv[1:] == ['--version']: print('agy 1.5.7')\n"
        "elif sys.argv[1:] == ['--help']: print('  --effort    Reasoning effort (low|medium|high|xhigh|max)\\n\\nAvailable subcommands:\\n  plugin  Manage plugins', file=sys.stderr)\n"
        "elif sys.argv[1:] == ['help', 'plugin']: print('Commands:\\n  validate [path] [--strict]\\n    Check a plugin\\n  list [--json]  List plugins')\n"
        "elif sys.argv[1:] == ['models']: print('Fetching available models...\\ngemini-4-carbon-high\\tGemini 4 Carbon (High)\\ngemini-4-argon-medium\\tGemini 4 Argon (Medium)\\ngemini-4-carbon-high')\n"
        "elif '/effort' in sys.argv: print(json.dumps({'command': {'data': {'adjustable': True, 'available': ['medium', 'high', 'max'], 'current': 'high' if 'carbon' in sys.argv[1] else 'medium'}}}))\n"
        "elif '--print' in sys.argv: print('model choice applied')\n"
        "else: print('CLI information')\n"
    )
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("GEMINI_API_KEY", "must-not-be-used")
    from superqode.runtime.antigravity_status import clear_antigravity_cli_cache

    clear_antigravity_cli_cache()
    yield binary, trace
    clear_antigravity_cli_cache()


def poll(service, operation):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        record = service.dispatch("connect.auth.poll", operation)
        if record["state"] != "running":
            return record
        time.sleep(0.02)
    pytest.fail("Control operation did not finish")


def test_agy_discovery_and_selected_options_reach_real_worker(desktop, agy):
    service, project, _ = desktop
    _, trace = agy
    metadata = poll(
        service,
        service.dispatch(
            "connect.auth.start",
            {
                "project": project["id"],
                "reference": "connection:antigravity",
                "action": "probe",
            },
        ),
    )
    assert metadata["state"] == "completed", metadata
    session = metadata["result"]["session"]
    assert session["models"]["availableModels"] == [
        {
            "id": "gemini-4-carbon-high",
            "name": "Gemini 4 Carbon (High)",
            "reasoning_efforts": ["medium", "high", "max"],
            "current_reasoning_effort": "high",
        },
        {
            "id": "gemini-4-argon-medium",
            "name": "Gemini 4 Argon (Medium)",
            "reasoning_efforts": ["medium", "high", "max"],
            "current_reasoning_effort": "medium",
        },
    ]
    assert {row["id"] for row in session["config_options"]} == {
        "add_dirs",
        "agent",
        "effort",
        "mode",
        "print_timeout",
        "remote_agent",
        "remote_control",
        "sandbox",
    }
    assert {row["name"] for row in session["commands"]} >= {
        "goal",
        "swarm",
        "schedule",
        "plan",
        "btw",
        "compact",
        "rewind",
        "usage",
    }
    effort = next(row for row in session["config_options"] if row["id"] == "effort")
    assert [option["value"] for option in effort["options"]] == [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    ]
    assert service.dispatch("jobs.list", {}) == []
    for line in trace.read_text().splitlines():
        args = json.loads(line)
        if "--print" in args:
            assert args[args.index("--print") + 1] == "/effort"
    job = service.dispatch(
        "tasks.start",
        {
            "project": project["id"],
            "harness": "connection:antigravity",
            "prompt": "hello",
            "model": "gemini-4-argon-medium",
            "acp_options": {"config": {"agent": "researcher", "effort": "max"}},
        },
    )
    from test_desktop_service import wait_job

    record = wait_job(service, job["id"])
    assert record["status"] == "completed", record
    commands = [json.loads(line) for line in trace.read_text().splitlines()]
    turn = next(args for args in commands if "hello" in args)
    for flag, value in [
        ("--model", "gemini-4-argon"),
        ("--agent", "researcher"),
        ("--effort", "max"),
    ]:
        assert turn[turn.index(flag) + 1] == value
    assert "must-not-be-used" not in json.dumps(record)


def test_native_catalog_requires_matching_route_and_explicit_command(desktop, agy):
    service, project, _ = desktop
    params = {"project": project["id"], "reference": "connection:antigravity"}
    catalog = service.dispatch("connect.controls", params)
    assert {row["id"] for row in catalog["commands"]} >= {"models", "agents", "plugins", "help"}
    assert catalog["cli"]["argv"] == [str(agy[0])]
    with pytest.raises(ValueError, match="changed"):
        service.dispatch(
            "connect.command.start", {**params, "command": "models", "expected_digest": "wrong"}
        )
    result = poll(
        service,
        service.dispatch(
            "connect.command.start",
            {
                **params,
                "command": "models",
                "expected_digest": catalog["digest"],
            },
        ),
    )
    assert result["state"] == "completed"
    assert "gemini-4-carbon-high" in result["result"]["text"]
    assert service.dispatch("jobs.list", {}) == []
    rejected = poll(
        service,
        service.dispatch(
            "connect.command.start",
            {
                **params,
                "command": "update; echo hacked",
                "expected_digest": catalog["digest"],
            },
        ),
    )
    assert rejected["state"] == "failed"


def test_vendor_help_browses_stderr_and_nested_usage_without_running_commands(desktop, agy):
    service, project, _ = desktop
    params = {"project": project["id"], "reference": "connection:antigravity"}
    catalog = service.dispatch("connect.controls", params)
    params["expected_digest"] = catalog["digest"]

    def browse(path):
        return poll(
            service,
            service.dispatch(
                "connect.command.start",
                {
                    **params,
                    "command": "vendor-help",
                    "path": path,
                },
            ),
        )

    assert [row["id"] for row in browse([])["result"]["subcommands"]] == ["plugin"]
    assert [row["id"] for row in browse(["plugin"])["result"]["subcommands"]] == [
        "validate",
        "list",
    ]
    leaf = browse(["plugin", "validate"])["result"]
    assert leaf["subcommands"] == [] and "validate [path]" in leaf["text"]
    assert browse(["update"])["state"] == "failed"
    launch = service.dispatch(
        "connect.cli.arguments",
        {
            **params,
            "path": ["plugin", "validate"],
            "arguments": "'a folder' --strict",
        },
    )
    assert launch["argv"] == [str(agy[0]), "plugin", "validate", "a folder", "--strict"]
    startup = service.dispatch(
        "connect.cli.arguments",
        {**params, "model": "gemini-4-carbon-high", "effort": "max"},
    )
    assert startup["argv"] == [str(agy[0]), "--model=gemini-4-carbon", "--effort", "max"]
    invoked = [json.loads(line) for line in agy[1].read_text().splitlines()]
    assert all(args in (["--version"], ["--help"], ["help", "plugin"]) for args in invoked)


@pytest.mark.asyncio
async def test_tui_native_completion_reads_installed_groups_and_flags(agy):
    from superqode.app.mixins.completion import CompletionMixin, _VENDOR_NATIVE_PREFIX

    completion = CompletionMixin()

    async def candidates(value):
        return [
            row.value
            for row in await completion._vendor_native_completions(
                value, _VENDOR_NATIVE_PREFIX.match(value)
            )
        ]

    assert await candidates(":agy native pl") == [":agy native plugin"]
    assert await candidates(":agy native plugin ") == [
        ":agy native plugin validate",
        ":agy native plugin list",
    ]
    assert await candidates(":agy native --ef") == [":agy native --effort"]
    assert await candidates(":agy native plugin --already-set ") == []
    assert ["plugin", "validate"] not in [
        json.loads(line) for line in agy[1].read_text().splitlines()
    ]


def test_managed_antigravity_is_a_separate_vendor_key_connection(desktop):
    service, project, _ = desktop
    params = {"project": project["id"]}
    subscriptions = service.dispatch("connect.menu", {**params, "menu": "vendors"})
    assert not any(row["id"] == "antigravity-managed" for row in subscriptions["rows"])
    menu = service.dispatch("connect.menu", {**params, "menu": "closed-harnesses"})
    managed = next(row for row in menu["rows"] if row["id"] == "antigravity-managed")
    route = service.dispatch(
        "connect.vendor.key",
        {
            **params,
            "entry": managed["id"],
            "key": "test-only-gemini-key",
        },
    )
    assert route == managed["vendor_key"]
    assert route["runtime"] == "antigravity-managed" and route["auth"] == "byok"
    assert route["subscription_vendor"] is None
    assert "test-only-gemini-key" not in json.dumps(route)


@pytest.mark.asyncio
async def test_cli_timeout_and_cancellation_reap_process(tmp_path):
    import signal

    if os.name == "nt":
        pytest.skip("Process group assertions are POSIX-specific")
    pid_file = tmp_path / "pid"
    script = (
        "import os,time; open("
        + repr(str(pid_file))
        + ",'w').write(str(os.getpid())); time.sleep(60)"
    )
    with pytest.raises(ValueError, match="did not respond"):
        await cli_output(tmp_path, [sys.executable, "-c", script], timeout=0.3)
    pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    pid_file.unlink()
    task = asyncio.create_task(cli_output(tmp_path, [sys.executable, "-c", script]))
    for _ in range(100):
        if pid_file.exists():
            break
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), signal.SIGCONT)


@pytest.mark.asyncio
async def test_cli_errors_redact_keys_and_do_not_return_silent_success(tmp_path, monkeypatch):
    monkeypatch.setenv("FIXTURE_API_KEY", "secret-test-value")
    with pytest.raises(ValueError, match="bad key: \\[REDACTED\\]"):
        await cli_output(
            tmp_path,
            [
                sys.executable,
                "-c",
                "import os,sys; sys.stderr.write('bad key: '+os.environ['FIXTURE_API_KEY']); sys.exit(3)",
            ],
        )
    with pytest.raises(ValueError, match="too large"):
        await cli_output(tmp_path, [sys.executable, "-c", "print('x'*300000)"])


@pytest.mark.skipif(os.name == "nt", reason="uses POSIX process groups")
@pytest.mark.asyncio
async def test_cli_output_keeps_size_error_when_process_group_has_exited(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "killpg", Mock(side_effect=PermissionError("group already exited")))
    with pytest.raises(ValueError, match="too large"):
        await cli_output(tmp_path, [sys.executable, "-c", "print('x'*300000)"])


def test_settings_fail_closed_and_never_offer_unrestricted_sandbox():
    runtime = SimpleNamespace(
        set_model=Mock(),
        set_agent=Mock(),
        set_reasoning_effort=Mock(),
        set_sandbox_backend=Mock(),
        set_approval_policy=Mock(),
    )
    plan = apply_runtime_controls(
        runtime,
        {"runtime": "codex-cli"},
        {
            "config": {
                "effort": "high",
                "sandbox": "read-only",
                "approval": "on-request",
                "plan": "on",
            },
        },
    )
    assert plan == "on"
    runtime.set_reasoning_effort.assert_called_once_with("high")
    runtime.set_sandbox_backend.assert_called_once_with("read-only")
    runtime.set_approval_policy.assert_called_once_with("on-request")
    for config in [
        {"unknown": "anything"},
        {"sandbox": "danger-full-access"},
        {"effort": "invalid"},
    ]:
        with pytest.raises(ValueError):
            apply_runtime_controls(runtime, {"runtime": "codex-cli"}, {"config": config})
    with pytest.raises(ValueError, match="session modes"):
        apply_runtime_controls(runtime, {"runtime": "copilot-sdk"}, {"mode": "autopilot"})


def test_agy_parser_ignores_headings_and_preserves_real_ids():
    assert parse_agy_models("Models\n# example\n----\nmodel/a\nmodel/a\ngemini-3\nnot an id") == [
        {"id": "model/a", "name": "model/a"},
        {"id": "gemini-3", "name": "gemini-3"},
    ]


def test_custom_acp_launcher_is_not_guessed_as_interactive(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/bin/" + name)
    assert cli_plan({"command": "npx untrusted-acp --stdio", "agent_id": "custom"}) is None
    assert (
        cli_plan({"command": "ssh host opencode acp", "agent_id": "opencode", "custom": True})
        is None
    )
    assert cli_plan({"command": "opencode acp", "agent_id": "opencode"})["argv"] == [
        "/bin/opencode"
    ]


@pytest.mark.asyncio
async def test_grok_discovery_uses_subscription_cli_without_importing_token(tmp_path, monkeypatch):
    binary = tmp_path / "grok"
    binary.write_text(
        "#!"
        + sys.executable
        + "\nimport sys\nassert sys.argv[1:] == ['models']\nprint('Default model: grok-fast\\nAvailable models:\\n* grok-fast\\n* grok-capable')\n"
    )
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    imported = Mock(side_effect=AssertionError("Must not import credentials"))
    monkeypatch.setattr("superqode.providers.grok_cli_auth.import_cli_token", imported)
    metadata = await probe_route(
        tmp_path,
        {"available": True, "runtime": "grok-cli", "subscription_vendor": "grok"},
        lambda _: None,
    )
    assert [m["id"] for m in metadata["session"]["models"]["availableModels"]] == [
        "grok-fast",
        "grok-capable",
    ]
    imported.assert_not_called()


@pytest.mark.asyncio
async def test_codex_inventory_is_bounded_redacted_and_closed(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    runtime = SimpleNamespace(
        verify_account=AsyncMock(),
        inspect=AsyncMock(
            return_value={
                "data": [{"name": "skill", "api_key": "hidden"}],
                "nextCursor": "next-page",
            }
        ),
        aclose=AsyncMock(),
    )
    monkeypatch.setattr("superqode.runtime.codex_cli.CodexCLIRuntime", lambda **kwargs: runtime)
    result = await run_command(
        tmp_path,
        {"available": True, "runtime": "codex-cli", "subscription_vendor": "codex"},
        "skills",
        lambda _: None,
    )
    assert "hidden" not in json.dumps(result)
    assert result["next_cursor"] == "next-page"
    runtime.verify_account.assert_awaited_once()
    runtime.inspect.assert_awaited_once_with("skills", cursor=None)
    runtime.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_codex_model_inventory_advances_to_the_next_page(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, call

    from superqode.agent.loop import AgentConfig
    from superqode.runtime.codex_cli import CodexCLIRuntime

    monkeypatch.delenv("SUPERQODE_CODEX_SERVER", raising=False)
    runtime = CodexCLIRuntime(
        config=AgentConfig(provider="agent", model="", working_directory=tmp_path),
        codex_bin=sys.executable,
    )
    monkeypatch.setattr(runtime, "verify_account", AsyncMock())
    monkeypatch.setattr(runtime, "_ensure_started", AsyncMock())
    monkeypatch.setattr(runtime, "aclose", AsyncMock())
    request = AsyncMock(
        side_effect=[
            {"data": [{"id": "model-one"}], "nextCursor": "page-two"},
            {"data": [{"id": "model-two"}], "nextCursor": None},
        ]
    )
    monkeypatch.setattr(runtime, "_timed_request", request)
    monkeypatch.setattr("superqode.runtime.codex_cli.CodexCLIRuntime", lambda **kwargs: runtime)
    route = {"available": True, "runtime": "codex-cli"}

    first = await run_command(tmp_path, route, "models", lambda _: None)
    second = await run_command(tmp_path, route, "models", lambda _: None, first["next_cursor"])

    assert second["data"]["data"] == [{"id": "model-two"}]
    assert not second["next_cursor"]
    assert request.await_args_list == [
        call("model/list", {"includeHidden": False}),
        call("model/list", {"includeHidden": False, "cursor": "page-two"}),
    ]


@pytest.mark.asyncio
async def test_codex_desktop_catalogs_bound_plugins_and_allow_slow_app_pages(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, call

    from superqode.agent.loop import AgentConfig
    from superqode.runtime.codex_capabilities import CodexCapabilities
    from superqode.runtime.codex_cli import CodexCLIRuntime

    monkeypatch.delenv("SUPERQODE_CODEX_SERVER", raising=False)
    runtime = CodexCLIRuntime(
        config=AgentConfig(provider="agent", model="", working_directory=tmp_path),
        codex_bin=sys.executable,
    )
    runtime.capabilities = CodexCapabilities(
        methods={"plugin/list": {"properties": {"marketplaceKinds": {}}}}
    )
    monkeypatch.setattr(runtime, "verify_account", AsyncMock())
    monkeypatch.setattr(runtime, "_ensure_started", AsyncMock())
    monkeypatch.setattr(runtime, "aclose", AsyncMock())
    request = AsyncMock(return_value={})
    monkeypatch.setattr(runtime, "_timed_request", request)
    constructor = Mock(return_value=runtime)
    monkeypatch.setattr("superqode.runtime.codex_cli.CodexCLIRuntime", constructor)
    route = {"available": True, "runtime": "codex-cli"}

    plugins = await run_command(tmp_path, route, "plugins", lambda _: None)
    await run_command(tmp_path, route, "apps", lambda _: None, cursor="app-page-two")
    assert plugins["text"] == "Local plugin marketplaces loaded from Codex."

    runtime.capabilities = CodexCapabilities()
    await run_command(tmp_path, route, "plugins", lambda _: None)
    assert [entry.kwargs["request_timeout"] for entry in constructor.call_args_list] == [20, 45, 20]
    assert request.await_args_list == [
        call(
            "plugin/list",
            {"cwds": [str(tmp_path)], "forceRefetch": False, "marketplaceKinds": ["local"]},
        ),
        call("app/list", {"limit": 50, "forceRefetch": False, "cursor": "app-page-two"}),
        call("plugin/list", {"cwds": [str(tmp_path)], "forceRefetch": False}),
    ]


def test_antigravity_cli_full_controls_and_gemini_cli_catalog(tmp_path, monkeypatch):
    from superqode.desktop_service.connection_controls import command_catalog, vendor_help

    runtime = SimpleNamespace(
        set_agent=Mock(),
        set_reasoning_effort=Mock(),
        set_mode=Mock(),
        set_sandbox=Mock(),
        set_add_dirs=Mock(),
        set_remote_agent=Mock(),
        set_remote_control=Mock(),
        set_print_timeout=Mock(),
    )
    apply_runtime_controls(
        runtime,
        {"runtime": "antigravity-cli"},
        {
            "config": {
                "effort": "xhigh",
                "mode": "plan",
                "agent": "reviewer",
                "sandbox": "on",
                "add_dirs": str(tmp_path),
                "remote_agent": "on",
                "remote_control": "off",
                "print_timeout": "0s",
            }
        },
    )
    runtime.set_reasoning_effort.assert_called_once_with("xhigh")
    runtime.set_mode.assert_called_once_with("plan")
    runtime.set_agent.assert_called_once_with("reviewer")
    runtime.set_sandbox.assert_called_once_with("on")
    runtime.set_add_dirs.assert_called_once_with(str(tmp_path))
    runtime.set_remote_agent.assert_called_once_with("on")
    runtime.set_remote_control.assert_called_once_with("off")
    runtime.set_print_timeout.assert_called_once_with("0s")

    agy_acp_ids = {item["id"] for item in command_catalog({"agent_id": "antigravity"})}
    assert {
        "models",
        "agents",
        "conversations",
        "mcp",
        "plugins",
        "remote-control",
        "usage",
        "changelog",
    } <= agy_acp_ids

    gemini_ids = {item["id"] for item in command_catalog({"agent_id": "gemini"})}
    assert {"version", "mcp", "extensions", "skills", "hooks", "help"} <= gemini_ids

    binary = tmp_path / "gemini"
    binary.write_text(
        "#!" + sys.executable + "\n"
        "import sys\n"
        "if sys.argv[1:] == ['--help']:\n"
        "  print('Commands:\\n  gemini mcp  Manage MCP servers\\n  gemini extensions  Manage extensions\\n\\nOptions:\\n  --model  Model name')\n"
        "elif sys.argv[1:] == ['mcp', '--help']:\n"
        "  print('Commands:\\n  list  List MCP servers\\n  add  Add MCP server')\n"
    )
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    page = asyncio.run(vendor_help(tmp_path, {"agent_id": "gemini"}, []))
    assert [row["id"] for row in page["subcommands"]] == ["mcp", "extensions"]
    assert "--model" in page["flags"]
    mcp_page = asyncio.run(vendor_help(tmp_path, {"agent_id": "gemini"}, ["mcp"]))
    assert [row["id"] for row in mcp_page["subcommands"]] == ["list", "add"]
