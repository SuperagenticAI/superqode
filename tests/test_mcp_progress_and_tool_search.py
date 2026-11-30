"""MCP progress, cancel, client version, and Workbench tool search.

Uses a fake stdio MCP server (tests/fixtures/fake_mcp_stdio_server.py); no network.
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import superqode
from superqode.agent.loop import AgentConfig
from superqode.harness.backends.runtime import _create_runtime_for_request
from superqode.harness.backends.base import HarnessBackendRequest
from superqode.harness.mcp_bridge import (
    HarnessMCPExecuteTool,
    create_harness_mcp_runtime,
    mcp_tool_search_threshold,
)
from superqode.harness.templates import workbench_template
from superqode.mcp.client import MCPClientManager
from superqode.mcp.config import MCPServerConfig, MCPStdioConfig, _parse_server_config
from superqode.mcp.types import LoggingLevel, MCPProgress, MCPToolResult
from superqode.runtime.builtin import BuiltinRuntime
from superqode.tools.base import ToolRegistry, ToolResult
from superqode.tools.permissions import Permission, PermissionConfig, PermissionManager

SERVER = Path(__file__).parent / "fixtures" / "fake_mcp_stdio_server.py"


def server_declaration(tool_count: int = 0, **extra) -> dict:
    return {
        "command": sys.executable,
        "args": [str(SERVER)],
        "env": {"FAKE_MCP_TOOL_COUNT": str(tool_count), **extra.pop("env", {})},
        **extra,
    }


async def connected(tmp_path, *, tool_count: int = 0, env: dict | None = None):
    manager = MCPClientManager()
    await manager.__aenter__()
    manager.add_server(
        MCPServerConfig(
            id="fake",
            name="fake",
            config=MCPStdioConfig(
                command=sys.executable,
                args=[str(SERVER)],
                env={"FAKE_MCP_TOOL_COUNT": str(tool_count), **(env or {})},
                cwd=str(tmp_path),
            ),
        )
    )
    assert await asyncio.wait_for(manager.connect("fake"), 30)
    return manager


async def settle(predicate, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not reached")
        await asyncio.sleep(0.02)


# N1: notifications, progress, cancel, version


async def test_progress_log_and_resource_updates_reach_callbacks(tmp_path):
    manager = await connected(tmp_path)
    manager.progress_interval = 60  # deterministic: only the first and final updates pass
    try:
        global_progress, per_call, logs, updates = [], [], [], []
        manager.on_progress(lambda sid, p: global_progress.append((sid, p)))
        manager.on_log(lambda sid, level, name, data: logs.append((sid, level, name, data)))
        manager.on_resource_updated(lambda sid, uri: updates.append((sid, uri)))

        result = await manager.execute_tool("fake", "slow", {}, on_progress=per_call.append)
        assert not result.is_error
        # A progress token was sent with the request.
        assert "token=None" not in result.content[0]["text"]
        await settle(lambda: logs and updates and per_call)

        assert all(sid == "fake" for sid, _ in global_progress)
        assert all(isinstance(p, MCPProgress) for p in per_call)
        # Five updates arrive in a burst; throttling keeps the first and the final one.
        assert [p.progress for p in per_call] == [1, 5]
        assert per_call[-1].describe() == "100% · step 5"
        assert logs == [("fake", LoggingLevel.INFO, "fake", {"note": "half way"})]
        assert updates == [("fake", "file:///fake/report.txt")]
        assert manager.active_calls() == []
    finally:
        await manager.__aexit__(None, None, None)


async def test_progress_throttle_can_be_disabled(tmp_path):
    manager = await connected(tmp_path)
    manager.progress_interval = 0
    try:
        seen = []
        await manager.execute_tool("fake", "slow", {}, on_progress=seen.append)
        await settle(lambda: len(seen) == 5)
        assert [p.progress for p in seen] == [1, 2, 3, 4, 5]
    finally:
        await manager.__aexit__(None, None, None)


async def test_cancel_sends_notifications_cancelled(tmp_path):
    marker = tmp_path / "cancelled.txt"
    manager = await connected(tmp_path, env={"FAKE_MCP_CANCEL_FILE": str(marker)})
    try:
        task = asyncio.create_task(manager.execute_tool("fake", "hang", {}))
        await settle(lambda: manager.active_calls("fake"))
        assert manager.active_calls("fake")[0]["tool"] == "hang"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await settle(marker.exists)
        assert manager.active_calls() == []
    finally:
        await manager.__aexit__(None, None, None)


async def test_timeout_also_cancels_on_the_server(tmp_path):
    marker = tmp_path / "cancelled.txt"
    manager = await connected(tmp_path, env={"FAKE_MCP_CANCEL_FILE": str(marker)})
    try:
        result = await manager.execute_tool("fake", "hang", {}, timeout=0.3)
        assert result.is_error and "timed out" in result.error_message
        await settle(marker.exists)
    finally:
        await manager.__aexit__(None, None, None)


async def test_client_info_carries_superqode_version(tmp_path):
    manager = await connected(tmp_path)
    try:
        result = await manager.execute_tool("fake", "whoami", {})
        assert result.content[0]["text"] == f"SuperQode {superqode.__version__}"
        info = manager.get_status_summary()["servers"]["fake"]
        assert info["state"] == "connected"
    finally:
        await manager.__aexit__(None, None, None)


def test_structured_content_accepts_any_json_value():
    for value in ([1, 2], "text", 3, True, {"a": 1}):
        assert MCPToolResult(content=[], structured_content=value).structured_content == value


def test_progress_text():
    assert MCPProgress(1, 2, total=4).describe() == "50%"
    assert MCPProgress(1, 7).describe() == "7"
    assert MCPProgress(1, 3, message="indexing").describe() == "3 · indexing"


# N3: Workbench tool search


def spec_with(servers: dict, **config):
    spec = workbench_template()
    return replace(
        spec,
        runtime=replace(
            spec.runtime,
            config={"mcp_config": False, "mcp_servers": servers, **config},
        ),
    )


async def test_below_threshold_keeps_every_tool(tmp_path):
    runtime = await create_harness_mcp_runtime(
        spec_with({"fake": server_declaration(4)}), cwd=tmp_path
    )
    try:
        assert not runtime.deferred
        names = [tool.name for tool in runtime.tools]
        assert len(names) == 8
        assert names[:4] == [
            "mcp_fake_slow",
            "mcp_fake_hang",
            "mcp_fake_whoami",
            "mcp_fake_weather_forecast",
        ]
        assert runtime.deferred_tool_objects() == []
    finally:
        await runtime.close()


async def test_large_catalogue_exposes_only_search_and_execute(tmp_path):
    spec = spec_with({"fake": server_declaration(100)})
    runtime = await create_harness_mcp_runtime(spec, cwd=tmp_path)
    try:
        assert runtime.deferred and runtime.available
        assert runtime.tools == []
        assert runtime.tool_count == 104
        request = HarnessBackendRequest(
            spec=spec,
            prompt="hi",
            provider="synthetic",
            model="passthrough",
            working_directory=tmp_path,
        )
        _name, built = _create_runtime_for_request(request, "builtin", mcp_runtime=runtime)
        definitions = [d.name for d in built.loop._compute_tool_definitions()]
        mcp_names = sorted(name for name in definitions if name.startswith("mcp_"))
        assert "mcp_search" in mcp_names and "mcp_execute" in mcp_names
        assert not [name for name in mcp_names if name.startswith("mcp_fake_")]
        # Two stable schemas stand in for the full catalogue.
        full = sum(len(str(d.parameters)) + len(d.description) for d in runtime.catalog)
        advertised = sum(
            len(str(built.loop.tools.get(n).parameters)) + len(built.loop.tools.get(n).description)
            for n in ("mcp_search", "mcp_execute")
        )
        assert advertised * 10 < full

        search = built.loop.tools.get("mcp_search")
        found = await search.execute({"query": "weather forecast city"}, SimpleNamespace())
        assert found.success
        assert found.metadata["tools"][0]["tool"] == "weather_forecast"
        assert found.metadata["tools"][0]["input_schema"]["properties"]["city"]

        result = await built.loop._execute_tool(
            "mcp_execute",
            {"server": "fake", "tool": "weather_forecast", "arguments": {"city": "Leeds"}},
            "call-1",
        )
        assert result.success and result.output == "Sunny in Leeds"
        missing = await built.loop._execute_tool(
            "mcp_execute", {"server": "fake", "tool": "nope", "arguments": {}}, "call-2"
        )
        assert not missing.success and "mcp_search" in missing.error
    finally:
        await runtime.close()


async def test_always_load_servers_stay_advertised(tmp_path):
    spec = spec_with(
        {
            "big": server_declaration(30),
            "pinned": server_declaration(0, alwaysLoad=True),
        }
    )
    runtime = await create_harness_mcp_runtime(spec, cwd=tmp_path)
    try:
        assert runtime.deferred
        assert [tool.name for tool in runtime.tools] == [
            "mcp_pinned_slow",
            "mcp_pinned_hang",
            "mcp_pinned_whoami",
            "mcp_pinned_weather_forecast",
        ]
        assert runtime.tool_count == 38
    finally:
        await runtime.close()


async def test_threshold_and_mode_are_configurable(tmp_path, monkeypatch):
    assert mcp_tool_search_threshold({}) == 20
    assert mcp_tool_search_threshold({"mcp_tool_search_threshold": 3}) == 3
    monkeypatch.setenv("SUPERQODE_MCP_TOOL_SEARCH_THRESHOLD", "50")
    assert mcp_tool_search_threshold({}) == 50
    monkeypatch.delenv("SUPERQODE_MCP_TOOL_SEARCH_THRESHOLD")
    with pytest.raises(ValueError):
        mcp_tool_search_threshold({"mcp_tool_search_threshold": "many"})
    with pytest.raises(ValueError):
        await create_harness_mcp_runtime(
            spec_with({"fake": server_declaration()}, mcp_tool_search="sometimes"), cwd=tmp_path
        )

    runtime = await create_harness_mcp_runtime(
        spec_with({"fake": server_declaration()}, mcp_tool_search_threshold=2), cwd=tmp_path
    )
    try:
        assert runtime.deferred and runtime.tool_count == 4
    finally:
        await runtime.close()
    runtime = await create_harness_mcp_runtime(
        spec_with({"fake": server_declaration(40)}, mcp_tool_search="never"), cwd=tmp_path
    )
    try:
        assert not runtime.deferred and len(runtime.tools) == 44
    finally:
        await runtime.close()


def test_always_load_is_parsed_and_validated():
    assert _parse_server_config("s", {"command": "x", "alwaysLoad": True}).always_load
    assert _parse_server_config("s", {"command": "x", "always_load": True}).always_load
    assert not _parse_server_config("s", {"command": "x"}).always_load
    with pytest.raises(ValueError):
        _parse_server_config("s", {"command": "x", "alwaysLoad": "yes"})


async def test_mcp_execute_runs_under_the_capability_name(tmp_path):
    """Hooks and approvals see mcp_<server>_<tool>, not the wrapper name."""
    calls, seen_names = [], []

    class FakeRuntime:
        manager = SimpleNamespace(get_tool=lambda s, t: SimpleNamespace(input_schema={}))

        def has_tool(self, server, tool):
            return (server, tool) == ("my_server", "do_it")

    async def executor(server, tool, args):
        calls.append((server, tool, args))
        return ToolResult(True, "ok")

    registry = ToolRegistry.empty()
    registry.register(HarnessMCPExecuteTool(FakeRuntime()))
    rt = BuiltinRuntime(
        gateway=SimpleNamespace(),
        tools=registry,
        config=AgentConfig("test", "test", working_directory=tmp_path),
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ALLOW)),
        mcp_executor=executor,
    )
    from superqode.agent.hooks import BEFORE_TOOL_CALL

    rt.loop.hooks.register(BEFORE_TOOL_CALL, lambda ctx, name, args: seen_names.append(name))
    result = await rt.loop._execute_tool(
        "mcp_execute",
        {"server": "my_server", "tool": "do_it", "arguments": {"x": 1}},
        "call-1",
    )
    assert result.success
    # Server ids with underscores keep their identity.
    assert calls == [("my_server", "do_it", {"x": 1})]
    assert seen_names == ["mcp_my_server_do_it"]


async def test_progress_reaches_the_workbench_tool_row(tmp_path):
    seen = []

    async def executor(server, tool, args, *, on_progress=None):
        on_progress(MCPProgress(1, 1, total=4, message="warming up"))
        return ToolResult(True, "ok")

    rt = BuiltinRuntime(
        gateway=SimpleNamespace(),
        tools=ToolRegistry.empty(),
        config=AgentConfig("test", "test", working_directory=tmp_path),
        permission_manager=PermissionManager(PermissionConfig(default=Permission.ALLOW)),
        mcp_executor=executor,
    )
    rt.loop.on_tool_progress = lambda name, text: seen.append((name, text))
    result = await rt.loop._execute_tool("mcp_srv_tool", {}, "call-1")
    assert result.success
    assert seen == [("mcp_srv_tool", "25% · warming up")]


async def test_pipy_mcp_call_streams_progress_as_tool_updates():
    from superqode.harness.pipy_mcp import PiPyMCPTools

    class FakeManager:
        def get_server_configs(self):
            return {"srv": SimpleNamespace(enabled=True)}

        async def connect(self, server):
            return True

        def get_tool(self, server, name):
            return SimpleNamespace(input_schema={"type": "object"})

        async def execute_tool(self, server, name, args, timeout=None, on_progress=None):
            on_progress(MCPProgress(1, 3, total=4))
            return MCPToolResult(content=[{"type": "text", "text": "ok"}])

    bridge = PiPyMCPTools(FakeManager())
    updates = []
    result = await bridge._call(
        "c1", {"server": "srv", "tool": "t", "arguments": {}}, on_update=updates.append
    )
    assert result.content[0].text == "ok"
    assert updates[0].content[0].text == "Progress: 75%\n"
