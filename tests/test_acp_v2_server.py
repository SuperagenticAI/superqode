"""Server lifecycle races, held-input deduplication, replay and owned background work."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from superqode.acp.server import _AcpSessionState
from superqode.acp.server_v2 import SuperQodeAcpV2Agent, LiveSession
from superqode.acp.protocol import ProtocolError, validate_v2
from superqode.harness.events import HarnessEvent
from superqode.harness.loader import harness_spec_to_dict
from superqode.harness.templates import coding_template


class Connection:
    def __init__(self):
        self.events = []
        self.approval = asyncio.Event()
        self.approval_cancelled = False

    async def notify(self, method, **params):
        if method == "session/update":
            validate_v2("UpdateSessionNotification", params)
        self.events.append((method, params))

    async def request(self, method, **params):
        self.approval.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.approval_cancelled = True
            raise


class Harness:
    session_id = "s"

    def __init__(self):
        self.release = asyncio.Event()
        self.started = asyncio.Event()
        self.inputs = []
        self.approvals = []

    async def stream(self, prompt, **kwargs):
        self.inputs.append(prompt)
        self.started.set()
        yield HarnessEvent(type="model_delta", data={"text": prompt})
        if prompt == "slow":
            await self.release.wait()

    def pending_approvals(self):
        return self.approvals

    async def cancel(self):
        pass


def setup(tmp_path):
    agent = SuperQodeAcpV2Agent(ledger_path=tmp_path / "ledger.sqlite")
    agent.connection = Connection()
    harness = Harness()
    spec = coding_template()
    state = _AcpSessionState(harness, spec, "test", "test-model", tmp_path)
    agent.live["s"] = LiveSession(state)
    agent.registry.get("s").background = []
    agent.ledger.create(
        "s",
        str(tmp_path),
        {"spec": harness_spec_to_dict(spec), "provider": "test", "model": "test-model"},
    )
    return agent, harness


def prompt(text, key):
    return {"sessionId": "s", "prompt": [{"type": "text", "text": text}], "idempotencyKey": key}


async def test_held_prompts_coalesce_and_insert_in_receive_order(tmp_path):
    agent, harness = setup(tmp_path)
    try:
        await agent.handle("session/prompt", prompt("slow", "one"))
        await harness.started.wait()
        second = asyncio.create_task(agent.handle("session/prompt", prompt("second", "two")))
        duplicate = asyncio.create_task(agent.handle("session/prompt", prompt("second", "two")))
        third = asyncio.create_task(agent.handle("session/prompt", prompt("third", "three")))
        await asyncio.sleep(0)
        assert not second.done() and len(agent.live["s"].queue) == 2
        harness.release.set()
        assert await second == await duplicate
        await third
        await agent.live["s"].runner
        assert harness.inputs == ["slow", "second", "third"]
        users = [u for u in agent.ledger.history("s") if u["sessionUpdate"] == "user_message"]
        assert len(users) == 3
    finally:
        await agent.shutdown()


async def test_cancel_before_execution_coroutine_starts_reports_completion(tmp_path):
    agent, harness = setup(tmp_path)
    notify = agent.connection.notify

    async def cancel_before_start(method, **params):
        await notify(method, **params)
        if params.get("update", {}).get("state") == "running":
            asyncio.get_running_loop().call_soon(lambda: agent.live["s"].work.cancel())

    agent.connection.notify = cancel_before_start
    try:
        result = await agent.handle("session/prompt", prompt("work", "one"))
        await asyncio.wait_for(agent.live["s"].runner, 2)
        assert result["messageId"] == agent.ledger.lookup("s", "one")["messageId"]
        assert not harness.inputs
        assert agent.registry.get("s").state == "idle"
        assert agent.registry.get("s").stop_reason == "cancelled"
    finally:
        await agent.shutdown()


async def test_cancel_drops_all_held_copies_and_closes_active_work(tmp_path):
    agent, harness = setup(tmp_path)
    try:
        await agent.handle("session/prompt", prompt("slow", "one"))
        await harness.started.wait()
        second = asyncio.create_task(agent.handle("session/prompt", prompt("held", "two")))
        duplicate = asyncio.create_task(agent.handle("session/prompt", prompt("held", "two")))
        await asyncio.sleep(0)
        await agent.handle("session/close", {"sessionId": "s"})
        for task in [second, duplicate]:
            with pytest.raises(ProtocolError) as error:
                await task
            assert error.value.code == -32800
        assert harness.inputs == ["slow"]
        assert agent.registry.get("s").state == "idle"
        assert agent.registry.get("s").stop_reason == "cancelled"
        with pytest.raises(ProtocolError) as error:
            await agent.handle("session/prompt", prompt("new", "three"))
        assert error.value.code == -32002
    finally:
        await agent.shutdown()


async def test_close_cancels_permission_wait_before_response(tmp_path):
    agent, harness = setup(tmp_path)
    harness.approvals = [
        {"tool_name": "bash", "arguments": {"command": "git push --force origin main"}}
    ]
    try:
        await agent.handle("session/prompt", prompt("approval", "one"))
        await asyncio.wait_for(agent.connection.approval.wait(), 2)
        await agent.handle("session/close", {"sessionId": "s"})
        assert agent.connection.approval_cancelled
        assert agent.registry.get("s").stop_reason == "cancelled"
    finally:
        await agent.shutdown()


@pytest.mark.parametrize("closing", [False, True])
async def test_later_prompt_during_backend_cancellation_is_serialized(tmp_path, closing):
    agent, harness = setup(tmp_path)
    cancelling, release = asyncio.Event(), asyncio.Event()

    async def slow_cancel():
        cancelling.set()
        await release.wait()

    harness.cancel = slow_cancel
    try:
        await agent.handle("session/prompt", prompt("slow", "one"))
        await harness.started.wait()
        method = "session/close" if closing else "session/cancel"
        stop = asyncio.create_task(agent.handle(method, {"sessionId": "s"}))
        await asyncio.wait_for(cancelling.wait(), 2)
        later = asyncio.create_task(agent.handle("session/prompt", prompt("later", "two")))
        await asyncio.sleep(0)
        if closing:
            with pytest.raises(ProtocolError) as error:
                await later
            assert error.value.code == -32002
        else:
            assert not later.done()
        assert harness.inputs == ["slow"]
        release.set()
        await stop
        if not closing:
            await later
            await agent.live["s"].runner
            assert harness.inputs == ["slow", "later"]
    finally:
        release.set()
        await agent.shutdown()


async def test_foreground_cancel_preserves_background_and_item_cancel_is_scoped(tmp_path):
    agent, harness = setup(tmp_path)
    try:
        first = asyncio.create_task(asyncio.Event().wait())
        second = asyncio.create_task(asyncio.Event().wait())
        await agent.register_background("s", "one", first)
        await agent.register_background("s", "two", second, terminal=True)
        await agent.handle("session/cancel", {"sessionId": "s"})
        assert not first.done() and not second.done()
        await agent.handle("tool_call/cancel", {"sessionId": "s", "toolCallId": "one"})
        assert first.cancelled() and not second.done()
        assert agent.registry.get("s").background == [{"type": "terminal", "terminalId": "two"}]
        await agent.handle("session/close", {"sessionId": "s"})
        assert second.cancelled()
    finally:
        await agent.shutdown()


async def test_empty_replay_and_resume_snapshot_order(tmp_path):
    agent, harness = setup(tmp_path)
    try:
        await agent.resume(
            {"sessionId": "s", "cwd": str(tmp_path), "replayFrom": {"type": "start"}}
        )
        kinds = [data["update"]["sessionUpdate"] for _, data in agent.connection.events]
        assert kinds == ["replay_complete", "state_update", "session_info_update"]
        agent.connection.events.clear()
        await agent.resume({"sessionId": "s", "cwd": str(tmp_path)})
        assert [data["update"]["sessionUpdate"] for _, data in agent.connection.events] == [
            "state_update",
            "session_info_update",
        ]
    finally:
        await agent.shutdown()


async def test_invalid_inputs_and_unadvertised_operations_do_not_insert(tmp_path):
    agent, harness = setup(tmp_path)
    try:
        bad = [
            prompt("text", ""),
            {"sessionId": "s", "prompt": []},
            {"sessionId": "s", "prompt": [{"type": "image", "data": "x", "mimeType": "image/png"}]},
        ]
        for params in bad:
            with pytest.raises(ProtocolError) as error:
                await agent.handle("session/prompt", params)
            assert error.value.code == -32602
        with pytest.raises(ProtocolError) as error:
            await agent.handle("session/set_mode", {"sessionId": "s", "modeId": "x"})
        assert error.value.code == -32601
        assert agent.ledger.history("s") == []
    finally:
        await agent.shutdown()


async def test_nested_children_replay_and_close_preserve_immediate_ownership(tmp_path):
    agent, _ = setup(tmp_path)
    try:
        await agent.subagent_event("s", "subagent_start", {"agent_id": "parent"})
        await agent.subagent_event(
            "s", "subagent_start", {"agent_id": "nested", "parent_id": "parent"}
        )
        parent = agent.child_ids["s", "parent"]
        child = agent.child_ids["s", "nested"]
        assert agent.registry.get(child).parent_id == parent
        assert child not in agent.registry.get("s").children
        await agent.subagent_event("s", "subagent_result", {"agent_id": "parent", "result": "done"})
        assert agent.registry.get(parent).state == "idle"
        assert agent.registry.get("s").background == [{"type": "subagent", "sessionId": parent}]
        assert agent.registry.get(parent).background == [{"type": "subagent", "sessionId": child}]
        await agent.handle("session/close", {"sessionId": "s"})
        assert agent.registry.get(parent).state == agent.registry.get(child).state == "idle"
        agent.connection.events.clear()
        await agent.resume(
            {"sessionId": "s", "cwd": str(tmp_path), "replayFrom": {"type": "start"}}
        )
        markers = [
            p["sessionId"]
            for _, p in agent.connection.events
            if p["update"]["sessionUpdate"] == "replay_complete"
        ]
        assert markers == [child, parent, "s"]
        for method in ["session/prompt", "session/close"]:
            params = (
                prompt("no", "child") | {"sessionId": child}
                if method.endswith("prompt")
                else {"sessionId": child}
            )
            with pytest.raises(ProtocolError):
                await agent.handle(method, params)
    finally:
        await agent.shutdown()


async def test_session_list_cursor_pagination_and_validation(tmp_path):
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    root_dir = tmp_path.resolve()
    other_resolved = other_dir.resolve()
    agent = SuperQodeAcpV2Agent(
        ledger_path=tmp_path / "ledger.sqlite",
        session_list_page_size=2,
    )
    try:
        rows = [
            ("s-1", str(root_dir), {}, "2026-04-01T10:00:00Z"),
            ("s-2", str(root_dir), {}, "2026-04-01T10:01:00Z"),
            ("s-3a", str(root_dir), {}, "2026-04-01T10:02:00Z"),
            ("s-3b", str(root_dir), {}, "2026-04-01T10:02:00Z"),
            ("s-4", str(root_dir), {}, "2026-04-01T10:03:00Z"),
            ("child-1", str(root_dir), {"parent": "s-4"}, "2026-04-01T10:04:00Z"),
            ("s-other", str(other_resolved), {}, "2026-04-01T10:05:00Z"),
        ]
        with agent.ledger.db:
            for sid, cwd, meta, updated in rows:
                agent.ledger.db.execute(
                    "INSERT INTO sessions VALUES (?,?,?,?)",
                    (sid, cwd, __import__("json").dumps(meta), updated),
                )

        # Unfiltered walk across 3 pages of 2 (6 root sessions, child excluded)
        seen: list[str] = []
        cursor = None
        pages = 0
        while True:
            params = {"cursor": cursor} if cursor is not None else {}
            res = await agent.handle("session/list", params)
            pages += 1
            seen.extend(item["sessionId"] for item in res["sessions"])
            cursor = res.get("nextCursor")
            if cursor is None:
                break
        assert pages == 3
        assert seen == ["s-other", "s-4", "s-3a", "s-3b", "s-2", "s-1"]

        # Filtered by cwd across 3 pages (2, 2, 1)
        filtered: list[str] = []
        cursor = None
        first_filtered_cursor = None
        while True:
            params = {"cwd": str(tmp_path)}
            if cursor is not None:
                params["cursor"] = cursor
            res = await agent.handle("session/list", params)
            filtered.extend(item["sessionId"] for item in res["sessions"])
            cursor = res.get("nextCursor")
            if first_filtered_cursor is None:
                first_filtered_cursor = cursor
            if cursor is None:
                break
        assert filtered == ["s-4", "s-3a", "s-3b", "s-2", "s-1"]
        assert first_filtered_cursor is not None

        # Invalid cursors and mismatched cwd filter are rejected with -32602
        for bad_params in [
            {"cursor": ""},
            {"cursor": "not-a-valid-cursor"},
            {"cursor": first_filtered_cursor},  # missing cwd filter
            {"cwd": str(other_dir), "cursor": first_filtered_cursor},  # different cwd
        ]:
            with pytest.raises(ProtocolError) as error:
                await agent.handle("session/list", bad_params)
            assert error.value.code == -32602
    finally:
        await agent.shutdown()


async def test_mcp_servers_passthrough_and_redacted_persistence(tmp_path, monkeypatch):
    import sys
    import yaml
    from superqode.mcp.config import MCPHttpConfig, MCPStdioConfig, resolve_mcp_config

    monkeypatch.setenv("HOME", "/should-not-expand")
    spec = harness_spec_to_dict(coding_template())
    spec["runtime"] = {"backend": "builtin", "fallback_backends": []}
    spec["model_policy"]["primary"] = "synthetic/passthrough"
    spec_path = tmp_path / "harness.yaml"
    spec_path.write_text(yaml.safe_dump(spec))

    agent = SuperQodeAcpV2Agent(ledger_path=tmp_path / "ledger.sqlite", spec_path=spec_path)
    agent.connection = Connection()
    try:
        init = agent.initialization()
        assert init["capabilities"]["session"]["mcp"] == {"stdio": {}, "http": {}}

        mcp_servers = [
            {
                "type": "stdio",
                "name": "editor-fs",
                "command": sys.executable,
                "args": ["-m", "example_mcp"],
                "env": [{"name": "API_TOKEN", "value": "literal-${HOME}"}],
            },
            {
                "type": "http",
                "name": "editor-bridge",
                "url": "http://127.0.0.1:43210/mcp",
                "headers": [{"name": "Authorization", "value": "Bearer tok-${HOME}"}],
            },
        ]
        created = await agent.handle(
            "session/new", {"cwd": str(tmp_path), "mcpServers": mcp_servers}
        )
        sid = created["sessionId"]

        # Harness spec and kernel receive literal MCP configs without ${VAR} expansion
        live_state = agent.live[sid].harness
        resolved = resolve_mcp_config(
            {"mcp_config": False, **live_state.spec.runtime.config}, cwd=tmp_path
        )
        assert set(resolved.servers) == {"editor-fs", "editor-bridge"}
        assert isinstance(resolved.servers["editor-fs"].config, MCPStdioConfig)
        assert resolved.servers["editor-fs"].config.command == sys.executable
        assert resolved.servers["editor-fs"].config.args == ["-m", "example_mcp"]
        assert resolved.servers["editor-fs"].config.env == {"API_TOKEN": "literal-${HOME}"}
        assert isinstance(resolved.servers["editor-bridge"].config, MCPHttpConfig)
        assert resolved.servers["editor-bridge"].config.url == "http://127.0.0.1:43210/mcp"
        assert resolved.servers["editor-bridge"].config.headers == {
            "Authorization": "Bearer tok-${HOME}"
        }
        assert (
            live_state.session.kernel.spec.runtime.config["acp_mcp_servers"]
            == (live_state.spec.runtime.config["acp_mcp_servers"])
        )

        # Secrets and ephemeral editor MCP configs are never persisted to the SQLite ledger
        stored_spec = agent.ledger.get(sid)["metadata"]["spec"]
        assert "acp_mcp_servers" not in stored_spec.get("runtime", {}).get("config", {})
        assert "tok-" not in str(stored_spec)

        # Live resume updates MCP servers immediately
        updated_mcp = [
            {
                "type": "http",
                "name": "editor-bridge",
                "url": "http://127.0.0.1:49999/mcp",
                "headers": [{"name": "Authorization", "value": "Bearer rotated"}],
            }
        ]
        await agent.handle(
            "session/resume", {"sessionId": sid, "cwd": str(tmp_path), "mcpServers": updated_mcp}
        )
        assert set(agent.live[sid].harness.spec.runtime.config["acp_mcp_servers"]) == {
            "editor-bridge"
        }
        assert (
            agent.live[sid].harness.session.kernel.spec.runtime.config["acp_mcp_servers"][
                "editor-bridge"
            ]["headers"]["Authorization"]
            == "Bearer rotated"
        )

        # Resume with omitted mcpServers clears earlier client-provided servers per ACP v2 spec
        await agent.handle("session/resume", {"sessionId": sid, "cwd": str(tmp_path)})
        assert "acp_mcp_servers" not in agent.live[sid].harness.spec.runtime.config
        assert "acp_mcp_servers" not in agent.live[sid].harness.session.kernel.spec.runtime.config

        # Cold resume after restart applies newly supplied mcpServers cleanly
        agent.live.clear()
        await agent.handle(
            "session/resume", {"sessionId": sid, "cwd": str(tmp_path), "mcpServers": updated_mcp}
        )
        assert (
            agent.live[sid].harness.spec.runtime.config["acp_mcp_servers"]["editor-bridge"]["url"]
            == "http://127.0.0.1:49999/mcp"
        )

        # Validation rejects relative stdio command, duplicate names, unsupported transports, bad URLs
        invalid_sets = [
            [{"type": "stdio", "name": "rel", "command": "npx"}],
            [
                {"type": "http", "name": "dup", "url": "http://127.0.0.1:1/a"},
                {"type": "http", "name": "dup", "url": "http://127.0.0.1:2/b"},
            ],
            [{"type": "sse", "name": "old", "url": "http://127.0.0.1:1/sse"}],
            [{"type": "http", "name": "bad-url", "url": "ftp://example.com/mcp"}],
        ]
        for bad_servers in invalid_sets:
            with pytest.raises(ProtocolError) as error:
                await agent.handle("session/new", {"cwd": str(tmp_path), "mcpServers": bad_servers})
            assert error.value.code == -32602
    finally:
        await agent.shutdown()
