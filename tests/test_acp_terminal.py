"""Terminal ACP product controls, real stdio negotiation and input ownership."""

import asyncio
from io import StringIO
from pathlib import Path
import sys
from unittest.mock import AsyncMock

from click.testing import CliRunner
import pytest
from rich.console import Console

from superqode.acp.client import ACPClient
from superqode.acp.interactive import InteractiveACP
from superqode.acp.terminal import (
    activity_text,
    control,
    effective_policy,
    protocol_label,
    require_idle,
    save_policy,
    status_text,
)
from superqode.acp.terminal_client import TerminalACPClient


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERQODE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("SUPERQODE_ACP_PROTOCOL_VERSION", raising=False)


def test_preferences_are_scoped_and_explicit_policy_wins(tmp_path, monkeypatch):
    assert effective_policy(tmp_path, "claude") == "v1"
    monkeypatch.setenv("SUPERQODE_ACP_PROTOCOL_VERSION", "2")
    assert effective_policy(tmp_path, "claude") == "auto"
    save_policy(tmp_path, "claude", "v2")
    assert effective_policy(tmp_path, "acp:claude") == "v2"
    assert effective_policy(tmp_path / "other", "claude") == "auto"
    assert effective_policy(tmp_path, "codex") == "auto"
    assert effective_policy(tmp_path, "claude", "v1") == "v1"
    with pytest.raises(ValueError):
        save_policy(tmp_path, "claude", "best")


@pytest.mark.parametrize(
    "policy,v1_only,success,version",
    [
        ("auto", False, True, 2),
        ("auto", True, True, 1),
        ("v1", False, True, 1),
        ("v2", True, False, None),
    ],
)
async def test_terminal_client_negotiates_without_lying_about_fallback(
    tmp_path, policy, v1_only, success, version
):
    argv = [
        sys.executable,
        str(Path(__file__).parent / "fixtures/acp_v2_agent.py"),
        str(tmp_path / "agent.sqlite3"),
    ]
    if v1_only:
        argv.append("--v1-only")
    client = TerminalACPClient(
        tmp_path,
        "fixture",
        launch_argv=argv,
        protocol_policy=policy,
        startup_timeout=5,
        prompt_timeout=5,
    )
    try:
        assert await client.start() == success, client.last_startup_error
        assert client.get_initialization_info()["negotiated_protocol_version"] == version
        text = status_text(client)
        if success:
            require_idle(client)
            if version == 1:
                assert client.terminal_service is client._terminal_legacy_processes
                with pytest.raises(PermissionError):
                    await client._handle_agent_request(
                        "terminal/create",
                        {"command": sys.executable, "args": ["-c", "raise SystemExit(99)"]},
                    )
            assert f"ACP v{version}" in text
            assert await client.send_prompt("hello") == "end_turn"
            assert client.get_message_buffer() == "answer:hello"
        if policy == "auto" and v1_only:
            assert "Fallback" in text
            assert protocol_label(client.get_initialization_info(), compact=True) == "ACP1↓"
        elif not success:
            assert "not negotiated" in text
    finally:
        await client.stop()
        assert client._terminal_host_bridge is None


def stateful_client(tmp_path):
    client = ACPClient(tmp_path, "unused", protocol_policy="v2")
    client.negotiated_version = 2
    client._session_id = "root"
    state = client.sessions.get("root")
    state.background = []
    return client


async def test_controls_gate_background_children_and_missing_capabilities(tmp_path):
    client = stateful_client(tmp_path)
    client.reset_session = AsyncMock(return_value=True)
    client._call_method = AsyncMock(return_value={})
    state = client.sessions.get("root")
    state.background = [{"type": "tool_call", "toolCallId": "work"}]
    with pytest.raises(ValueError, match="background"):
        await control(client, "new", [])
    client.reset_session.assert_not_awaited()
    with pytest.raises(ValueError, match="advertise"):
        await control(client, "cancel", ["root", "tool", "work"])
    client._call_method.assert_not_awaited()
    state.tools["work"] = {"capabilities": {"cancel": {}}}
    await control(client, "cancel", ["root", "tool", "work"])
    client._call_method.assert_awaited_once_with(
        "tool_call/cancel", sessionId="root", toolCallId="work"
    )
    state.background = []
    child = client.sessions.get("child")
    child.parent_id = "root"
    with pytest.raises(Exception, match="child"):
        await control(client, "resume", ["child"])
    with pytest.raises(ValueError, match="resume"):
        await control(client, "resume", [])
    client.reset_session.assert_not_awaited()


async def test_configuration_preserves_boolean_values_and_session_cursor(tmp_path):
    client = stateful_client(tmp_path)
    client._config_options = [{"id": "enabled", "type": "boolean", "currentValue": False}]
    client.set_config_option = AsyncMock(return_value=True)
    await control(client, "config", ["enabled", "true"])
    client.set_config_option.assert_awaited_once_with("enabled", True)
    with pytest.raises(ValueError, match="true or false"):
        await control(client, "config", ["enabled", "yes"])
    client.list_sessions = AsyncMock(
        return_value={
            "sessions": [{"sessionId": "s1", "title": "Fix bug", "cwd": "/repo"}],
            "nextCursor": "next",
        }
    )
    text = await control(client, "sessions", ["page-2"])
    assert "s1 · Fix bug · /repo" in text
    assert ":acp sessions next" in text and "/sessions next" in text
    client.list_sessions.assert_awaited_once_with(cursor="page-2")


async def test_inflight_config_prevents_a_new_prompt_or_session_switch(tmp_path):
    client = stateful_client(tmp_path)
    client._config_options = [{"id": "enabled", "type": "boolean"}]
    entered, release = asyncio.Event(), asyncio.Event()

    async def configure(*_):
        entered.set()
        await release.wait()
        return True

    client.set_config_option = configure
    operation = asyncio.create_task(control(client, "config", ["enabled", "true"]))
    await asyncio.wait_for(entered.wait(), timeout=5)
    try:
        with pytest.raises(ValueError, match="configuration change"):
            require_idle(client)
        with pytest.raises(ValueError, match="configuration change"):
            await control(client, "new", [])
    finally:
        release.set()
        await operation
    require_idle(client)


async def test_explicit_close_stops_background_and_opens_usable_fresh_session(tmp_path):
    client = TerminalACPClient(
        tmp_path,
        "fixture",
        launch_argv=[
            sys.executable,
            str(Path(__file__).parent / "fixtures/acp_v2_agent.py"),
            str(tmp_path / "agent.sqlite3"),
        ],
        protocol_policy="v2",
        startup_timeout=5,
        prompt_timeout=5,
    )
    try:
        assert await client.start()
        assert await client.send_prompt("background") == "end_turn"
        previous = client.get_session_id()
        assert client.sessions.get(previous).background
        with pytest.raises(ValueError, match="background"):
            require_idle(client)
        await control(client, "close", [])
        assert client.get_session_id() != previous
        assert await client.send_prompt("after close") == "end_turn"
        assert client.get_message_buffer() == "answer:after close"
    finally:
        await client.stop()


def test_activity_attributes_children_and_retains_display_output(tmp_path):
    client = stateful_client(tmp_path)
    child = client.sessions.get("child")
    child.parent_id = "root"
    child.messages["m"] = {
        "role": "agent_message",
        "content": [{"type": "text", "text": "child answer"}],
    }
    child.terminals["display"] = {
        "command": "shown only",
        "bytes": b"hello\n",
        "capabilities": {"cancel": {}},
    }
    unrelated = client.sessions.get("unrelated-child")
    unrelated.parent_id = "other-root"
    text = activity_text(client)
    assert "child of root" in text and "child answer" in text
    assert "display" in text and "hello" in text and "cancellable" in text
    assert "unrelated-child" not in text


def test_cli_policy_command_and_connection_flag(tmp_path, monkeypatch):
    from superqode.main import cli_main
    from superqode.commands import acp as commands

    runner = CliRunner()
    result = runner.invoke(
        cli_main, ["acp", "protocol", "v2", "--agent", "claude", "-d", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert effective_policy(tmp_path, "claude") == "v2"
    calls = []
    monkeypatch.setattr(
        commands, "connect_agent", lambda agent, project_dir, **kw: calls.append((agent, kw)) or 0
    )
    result = runner.invoke(cli_main, ["connect", "acp", "claude", "--protocol", "v2"])
    assert result.exit_code == 0, result.output
    assert calls == [("claude", {"protocol_policy": "v2"})]


def test_cli_strict_doctor_fails_automation_without_claiming_v2(monkeypatch):
    import json
    from superqode.main import cli_main

    result = {
        "short_name": "fixture",
        "name": "Fixture",
        "installed": True,
        "live": {
            "started": False,
            "requested_protocol_version": 2,
            "negotiated_protocol_version": None,
            "error": "v2 is required",
        },
    }
    monkeypatch.setattr("superqode.acp.doctor.acp_doctor", AsyncMock(return_value=[result]))
    outcome = CliRunner().invoke(
        cli_main, ["acp", "doctor", "fixture", "--live", "--protocol", "v2", "--json"]
    )
    assert outcome.exit_code == 1
    assert json.loads(outcome.output)[0]["live"]["negotiated_protocol_version"] is None


async def test_permission_preempts_cli_input_and_dismissal_denies(tmp_path, monkeypatch):
    output = StringIO()
    ui = InteractiveACP(Console(file=output), tmp_path, "fixture")
    reading = asyncio.Event()

    async def prompt(message):
        if message == "> ":
            reading.set()
            await asyncio.Event().wait()
        raise EOFError

    monkeypatch.setattr(ui.prompt, "prompt_async", prompt)
    ui.input_task = asyncio.create_task(ui._readline())
    await asyncio.wait_for(reading.wait(), timeout=5)
    selected = await asyncio.wait_for(
        ui.permission(
            [{"kind": "allow_once", "optionId": "yes"}, {"kind": "reject_once", "optionId": "no"}],
            {"title": "Run command?"},
        ),
        timeout=2,
    )
    assert selected == "no"
    assert ui.input_task.cancelled() and ui.approval_done.is_set()
    assert "Run command?" in output.getvalue()


async def test_interactive_cli_keeps_status_and_cancel_available_during_response(
    tmp_path, monkeypatch
):
    import shlex
    from superqode.agents.client import ACPAgentManager

    output = StringIO()
    ui = InteractiveACP(Console(file=output, width=180), tmp_path, "fixture")
    inputs = asyncio.Queue()
    monkeypatch.setattr(ui.prompt, "prompt_async", lambda *_: inputs.get())
    manager = ACPAgentManager()
    command = shlex.join(
        [
            sys.executable,
            str(Path(__file__).parent / "fixtures/acp_v2_agent.py"),
            str(tmp_path / "agent.sqlite3"),
        ]
    )

    async def reconnect(policy):
        await manager.disconnect()
        return await manager.connect_to_agent(
            command, str(tmp_path), protocol_policy=policy, permission_callback=ui.permission
        )

    assert await reconnect("v2")
    running = asyncio.create_task(ui.run(manager, reconnect))

    async def visible(text):
        try:
            async with asyncio.timeout(5):
                while text not in output.getvalue():
                    await asyncio.sleep(0.01)
        except TimeoutError:
            pytest.fail(output.getvalue())

    try:
        await inputs.put("slow")
        await visible("foreground running")
        await inputs.put("/status")
        await visible("Policy: v2")
        await inputs.put("/cancel root session")
        await visible("ACP cancellation delivered")
        async with asyncio.timeout(5):
            while ui.pending and not ui.pending.done():
                await asyncio.sleep(0.01)
        await inputs.put("/sessions")
        await visible("1 session(s)")
        await inputs.put("exit")
        await asyncio.wait_for(running, 5)
        state = manager._primary.sessions.get(manager._primary.get_session_id())
        assert sum(m.get("role") == "user_message" for m in state.messages.values()) == 1
        assert "ACP v2" in output.getvalue()
    finally:
        if not running.done():
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)
        await manager.disconnect()


async def test_terminal_host_tools_preserve_scope_and_permission(tmp_path, monkeypatch):
    client = TerminalACPClient(tmp_path, "unused", protocol_policy="v2")
    client.on_permission_request = AsyncMock(return_value="deny")
    client._agent_capabilities = {"session": {"mcp": {"http": {}}}}
    from superqode.desktop_service.acp_mcp import HostMcpBridge

    monkeypatch.setattr(
        HostMcpBridge,
        "start",
        AsyncMock(return_value={"type": "http", "name": "fixture", "url": "http://127.0.0.1/host"}),
    )
    await client._prepare_terminal_host(client)
    bridge = client._terminal_host_bridge
    with pytest.raises(PermissionError):
        await bridge.write_text_file("file.txt", "denied")
    assert not (tmp_path / "file.txt").exists()
    assert client.on_permission_request.await_args.args[1]["acp_permission"]
    client.on_permission_request.return_value = "allow"
    await bridge.write_text_file("file.txt", "allowed")
    assert (tmp_path / "file.txt").read_text() == "allowed"
    with pytest.raises(PermissionError):
        await bridge.write_text_file("../escape.txt", "blocked")
    await client.stop()
    assert client.host_mcp_servers == [] and client._terminal_host_bridge is None


async def test_v1_and_fallback_host_requests_require_scope_and_approval(tmp_path, monkeypatch):
    client = TerminalACPClient(tmp_path, "unused", protocol_policy="auto")
    client.negotiated_version = 1
    client._v1_fallback = True
    permission = AsyncMock(return_value="deny")
    client.on_permission_request = permission
    launch = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    try:
        with pytest.raises(PermissionError):
            await client._handle_agent_request(
                "terminal/create", {"command": "touch", "args": ["never"], "cwd": str(tmp_path)}
            )
        launch.assert_not_awaited()
        assert permission.await_args.args[1]["acp_permission"] is True
        with pytest.raises(PermissionError):
            await client._handle_agent_request(
                "fs/write_text_file", {"path": "denied.txt", "content": "no"}
            )
        assert not (tmp_path / "denied.txt").exists()
        for path in ["../escape", ".env", ".git/config"]:
            with pytest.raises(PermissionError):
                await client._handle_agent_request("fs/read_text_file", {"path": path})
        permission.return_value = "allow"
        await client._handle_agent_request(
            "fs/write_text_file", {"path": "allowed.txt", "content": "approved"}
        )
        assert (tmp_path / "allowed.txt").read_text() == "approved"
    finally:
        await client.stop()


async def test_v1_file_scope_is_rechecked_after_permission(tmp_path):
    client = TerminalACPClient(tmp_path / "root", "unused", protocol_policy="v1")
    client.project_root.mkdir()
    link = client.project_root / "link"
    outside = tmp_path / "outside"
    outside.mkdir()

    async def permission(*_):
        link.symlink_to(outside, target_is_directory=True)
        return "allow"

    client.on_permission_request = permission
    try:
        with pytest.raises(PermissionError):
            await client._handle_agent_request(
                "fs/write_text_file", {"path": "link/file", "content": "blocked"}
            )
        assert not (outside / "file").exists()
    finally:
        await client.stop()


async def test_v1_approved_terminal_runs_and_is_cleaned_up(tmp_path):
    client = TerminalACPClient(tmp_path, "unused", protocol_policy="v1")
    client.on_permission_request = AsyncMock(return_value="allow")
    try:
        created = await client._handle_agent_request(
            "terminal/create",
            {
                "command": sys.executable,
                "args": ["-c", "print('approved terminal')"],
                "cwd": str(tmp_path),
            },
        )
        terminal_id = created["terminalId"]
        await client._handle_agent_request("terminal/wait_for_exit", {"terminalId": terminal_id})
        result = await client._handle_agent_request("terminal/output", {"terminalId": terminal_id})
        assert "approved terminal" in result["output"]
        client.on_permission_request.assert_awaited_once()
    finally:
        await client.stop()
    assert client._terminal_legacy_processes.terminals == {}


async def test_terminal_client_can_disable_host_tools_for_all_versions(tmp_path):
    client = TerminalACPClient(tmp_path, "unused", protocol_policy="auto", allow_host_tools=False)
    client.on_permission_request = AsyncMock(return_value="allow")
    client._agent_capabilities = {"session": {"mcp": {"http": {}}}}
    try:
        await client._prepare_terminal_host(client)
        assert client.host_mcp_servers == []
        client.negotiated_version = 1
        with pytest.raises(PermissionError):
            await client._handle_agent_request(
                "terminal/create", {"command": sys.executable, "args": ["-c", "print('blocked')"]}
            )
        client.on_permission_request.assert_not_awaited()
    finally:
        await client.stop()


async def test_v1_terminal_scope_is_rechecked_after_permission(tmp_path, monkeypatch):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    cwd = root / "working"
    cwd.mkdir()
    client = TerminalACPClient(root, "unused", protocol_policy="v1")
    launch = AsyncMock()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)

    async def permission(*_):
        cwd.rmdir()
        cwd.symlink_to(outside, target_is_directory=True)
        return "allow"

    client.on_permission_request = permission
    try:
        with pytest.raises(PermissionError):
            await client._handle_agent_request(
                "terminal/create", {"command": sys.executable, "cwd": str(cwd)}
            )
        launch.assert_not_awaited()
    finally:
        await client.stop()


async def test_terminal_client_advertises_auth_terminal_and_prints_command(tmp_path, monkeypatch):
    client = TerminalACPClient(tmp_path, "agent", launch_argv=[sys.executable, "acp"])
    assert client.terminal_auth_supported
    assert not TerminalACPClient(
        tmp_path, "sh -c x", launch_argv=["sh", "-c", "x"]
    ).terminal_auth_supported
    seen = {}

    async def fake_call(method, **params):
        seen.update(params)
        raise RuntimeError("stop")

    client._call_method = fake_call
    with pytest.raises(RuntimeError):
        await client._initialize_v2()
    assert seen["capabilities"] == {"auth": {"terminal": {}}}
    client.negotiated_version = 2
    client._auth_methods = [
        {"methodId": "login", "name": "Log in", "type": "terminal", "args": ["login"]},
        {"methodId": "key", "name": "Key", "type": "agent"},
    ]
    assert "login · Log in · terminal" in await control(client, "auth", [])
    text = await control(client, "auth", ["login"])
    assert "own terminal" in text and "acp login" in text
    client.authenticate = AsyncMock()
    assert "completed" in await control(client, "auth", ["key"])
    client.authenticate.assert_awaited_once_with("key")
    with pytest.raises(ValueError, match="advertised"):
        await control(client, "auth", ["other"])


def test_status_shows_replay_state_and_policy_store_is_closed(tmp_path):
    client = stateful_client(tmp_path)
    client._initialization_info = {"protocol_version": 2}
    state = client.sessions.get("root")
    state.replaying = True
    assert "Replay: in progress" in status_text(client)
    assert "replaying" in activity_text(client)
    state.replaying, state.replay_complete = False, True
    assert "Replay: complete" in status_text(client)
    assert "replay complete" in activity_text(client)
    save_policy(tmp_path, "claude", "v2")
    assert effective_policy(tmp_path, "claude") == "v2"
