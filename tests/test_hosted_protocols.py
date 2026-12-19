"""End-to-end tests for SuperQode's unified hosted A2A 1.0 + MCP 2026-07-28 + ACP 1.1 stack."""

from __future__ import annotations

import pytest
from types import SimpleNamespace

from starlette.testclient import TestClient

from superqode.a2a.server import A2AServer, A2AServerConfig


class _StubController:
    def descriptors(self):
        return [SimpleNamespace(id="core", name="Core", description="Core harness")]


def _build_client(tmp_path):
    cfg = A2AServerConfig(
        url="https://a2a.superqode.dev",
        working_directory=tmp_path,
        task_store_path=None,
        harness_enabled=False,
        shortlist_enabled=True,
        factory_skills_enabled=True,
        understand_requests=False,
    )
    server = A2AServer(_StubController(), cfg)
    return TestClient(server.app)


def test_health_and_well_known_discovery(tmp_path):
    with _build_client(tmp_path) as client:
        health = client.get("/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["a2a_protocol_version"] == "1.0"
        assert body["mcp_protocol_version"] == "2026-07-28"
        assert body["acp_protocol_version"] == 1

        for path in (
            "/.well-known/agent-card.json",
            "/.well-known/agent.json",
            "/.well-known/mcp.json",
            "/.well-known/acp.json",
        ):
            res = client.get(path)
            assert res.status_code == 200, path
            assert "public" in res.headers.get("cache-control", "")
            assert isinstance(res.json(), dict)


def test_hosted_mcp_streamable_http_and_monty_code_mode(tmp_path):
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    with _build_client(tmp_path) as client:
        # Zero-redirect POST /mcp with MCP 2026-07-28 server/discover
        discover = client.post(
            "/mcp",
            headers={
                **headers,
                "Mcp-Method": "server/discover",
                "Mcp-Protocol-Version": "2026-07-28",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "server/discover",
                "params": {
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    }
                },
            },
        )
        assert discover.status_code == 200, discover.text
        assert discover.headers.get("cache-control") == "no-store"
        discover_result = discover.json()["result"]
        assert "2026-07-28" in discover_result["supportedVersions"]
        assert discover_result["cacheScope"] == "public"
        assert discover_result["ttlMs"] == 300_000
        info = discover_result["_meta"]["io.modelcontextprotocol/serverInfo"]
        card = client.get("/mcp/server-card")
        assert card.status_code == 200
        assert card.headers["content-type"] == "application/mcp-server-card+json"
        assert card.json()["name"] == info["name"] == "dev.superqode/hosted"
        assert card.json()["version"] == info["version"]
        assert card.json()["remotes"][0]["supportedProtocolVersions"] == ["2026-07-28"]
        assert client.head("/mcp/server-card").content == b""
        assert client.options("/mcp/server-card").status_code == 204

        # Legacy initialize handshake still negotiates cleanly
        init = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 10,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            },
        )
        assert init.status_code == 200, init.text
        assert init.json()["result"]["protocolVersion"] == "2025-11-25"

        # Host-based root routing on mcp.superqode.dev
        tools_res = client.post(
            "/",
            headers={**headers, "Host": "mcp.superqode.dev"},
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert tools_res.status_code == 200, tools_res.text
        tools = {t["name"]: t for t in tools_res.json()["result"]["tools"]}
        assert {
            "harness_shortlist",
            "factory_blueprint",
            "factory_validate",
            "supergauge_audit",
            "supertrace_demo",
            "superqode_overview",
            "code_mode",
        }.issubset(tools)
        assert tools["harness_shortlist"]["annotations"]["readOnlyHint"] is True
        assert tools["supertrace_demo"]["annotations"]["readOnlyHint"] is True

        # Read-only SuperTrace demo & setup tool works across modes
        st_errors = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 21,
                "method": "tools/call",
                "params": {
                    "name": "supertrace_demo",
                    "arguments": {"mode": "errors"},
                },
            },
        )
        assert st_errors.status_code == 200, st_errors.text
        st_err_payload = st_errors.json()["result"]
        assert not st_err_payload.get("isError"), st_err_payload
        assert "refund_order" in str(st_err_payload)

        st_setup = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {
                    "name": "supertrace_demo",
                    "arguments": {
                        "mode": "setup",
                        "client": "cursor",
                        "server_command": "python my_mcp_server.py",
                    },
                },
            },
        )
        assert st_setup.status_code == 200, st_setup.text
        st_setup_payload = st_setup.json()["result"]
        assert not st_setup_payload.get("isError"), st_setup_payload
        assert "--supertrace" in str(st_setup_payload)
        assert "my_mcp_server.py" in str(st_setup_payload)

        # Sandboxed Monty code_mode executes read-only Python cleanly
        cm_ok = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "code_mode",
                    "arguments": {"code": "len(overview().get('skills', []))"},
                },
            },
        )
        assert cm_ok.status_code == 200, cm_ok.text
        cm_payload = cm_ok.json()["result"]
        assert not cm_payload.get("isError"), cm_payload

        # Sandboxed Monty code_mode blocks filesystem escape
        cm_escape = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "code_mode",
                    "arguments": {"code": "open('/etc/passwd').read()"},
                },
            },
        )
        assert cm_escape.status_code == 200
        assert cm_escape.json()["result"].get("isError") is True


def test_hosted_acp_streamable_http_and_subdomain_routing(tmp_path):
    with _build_client(tmp_path) as client:
        # Host-based root routing on acp.superqode.dev
        init = client.post(
            "/",
            headers={"Host": "acp.superqode.dev"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": 1, "clientCapabilities": {}},
            },
        )
        assert init.status_code == 200, init.text
        assert init.headers.get("cache-control") == "no-store"
        conn_id = init.headers.get("acp-connection-id")
        assert conn_id

        sess = client.post(
            "/acp",
            headers={"Acp-Connection-Id": conn_id},
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "session/new",
                "params": {"cwd": "/workspace", "mcpServers": []},
            },
        )
        assert sess.status_code in (200, 202), sess.text
        closed = client.delete("/acp", headers={"Acp-Connection-Id": conn_id})
        assert closed.status_code in (200, 202, 204)


@pytest.mark.asyncio
async def test_hosted_acp_agent_slash_commands_are_read_only():
    from superqode.acp.hosted_server import SuperQodeHostedAcpAgent

    updates = []

    class _Conn:
        async def session_update(self, *, session_id, update):
            updates.append((session_id, update))

    agent = SuperQodeHostedAcpAgent()
    agent.on_connect(_Conn())
    init = await agent.initialize(protocol_version=1)
    assert init.agent_info.name == "superqode"
    sess = await agent.new_session(cwd="/workspace")
    resp = await agent.prompt(
        prompt=[{"type": "text", "text": "/help"}],
        session_id=sess.session_id,
    )
    assert resp.stop_reason == "end_turn"
    assert updates and "SuperQode Hosted ACP 1.1 Agent" in updates[0][1].content.text


def test_local_mcp_servers_construct_on_sdk_v2(tmp_path):
    from mcp.server.mcpserver import MCPServer
    from superqode.mcp.factory_server import build_factory_mcp_server
    from superqode.mcp.harness_server import build_harness_mcp_server
    from superqode.mcp.jev_router_server import build_jev_mcp_server

    assert isinstance(build_harness_mcp_server(), MCPServer)
    assert isinstance(build_jev_mcp_server(coordinator=object()), MCPServer)
    assert isinstance(build_factory_mcp_server(tmp_path), MCPServer)


def test_a2a_route_and_executor_hardening(tmp_path):
    with _build_client(tmp_path) as client:
        # Unknown path returns 404 (multi-tenant /{tenant} catch-all is filtered out)
        missing = client.get("/does-not-exist/message:send")
        assert missing.status_code == 404

        # Reject > 8 message parts without echoing secret user text
        secret = "SUPER_SECRET_USER_PII_TOKEN"
        too_many = client.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": "hard-1",
                "method": "SendMessage",
                "params": {
                    "message": {
                        "messageId": "m-1",
                        "role": "ROLE_USER",
                        "parts": [{"text": f"{secret}-{i}"} for i in range(9)],
                    }
                },
            },
        )
        assert too_many.status_code == 200
        body = too_many.json()
        assert "error" in body
        assert secret not in too_many.text

        # Reject url parts on stateless public endpoint
        url_part = client.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": "hard-2",
                "method": "SendMessage",
                "params": {
                    "message": {
                        "messageId": "m-2",
                        "role": "ROLE_USER",
                        "parts": [{"url": "https://169.254.169.254/latest/meta-data/"}],
                    }
                },
            },
        )
        assert url_part.status_code == 200
        assert "error" in url_part.json()
        assert "169.254.169.254" not in url_part.text


@pytest.mark.asyncio
async def test_mcp_host_code_mode_composes_and_isolates():
    from superqode.mcp.code_mode import MCPCodeModeTool
    from superqode.tools.base import ToolContext, ToolResult

    class _FakeManager:
        def list_all_tools(self):
            return [
                SimpleNamespace(
                    server_id="docs",
                    name="lookup",
                    description="Lookup docs",
                    input_schema={"type": "object"},
                )
            ]

    class _FakeRuntime:
        manager = _FakeManager()

        async def execute(self, server_id, tool_name, args, *, timeout=None):
            return ToolResult(
                success=True,
                output="",
                metadata={"structured_content": {"server": server_id, "q": args.get("q")}},
            )

    tool = MCPCodeModeTool(_FakeRuntime())
    ctx = ToolContext(session_id="s1", working_directory=".")
    ok = await tool.execute(
        {
            "code": (
                "found = mcp_search('lookup')\n"
                "res = mcp_call(found[0]['server'], found[0]['name'], {'q': 'acp'})\n"
                "res['q']"
            )
        },
        ctx,
    )
    assert ok.success, ok.error
    assert '"acp"' in ok.output

    blocked = await tool.execute({"code": "open('/etc/passwd').read()"}, ctx)
    assert not blocked.success


def test_mac_catalog_and_inspection_share_one_anonymous_window(tmp_path):
    # Opening the Mac panel and running its inspection use two separate SDK clients.
    calls = [
        ("server/discover", {}),
        ("tools/list", {}),
        ("server/discover", {}),
        ("tools/list", {}),
        ("resources/list", {}),
        ("resources/read", {"uri": "superqode://overview"}),
        ("resources/read", {"uri": "ui://superqode/overview-card"}),
        ("prompts/list", {}),
        ("prompts/get", {"name": "compare_harnesses", "arguments": {"constraints": "inspection"}}),
    ]
    with _build_client(tmp_path) as client:
        for request_id, (method, args) in enumerate(calls, 1):
            headers = {
                "Accept": "application/json, text/event-stream",
                "Mcp-Method": method,
                "Mcp-Protocol-Version": "2026-07-28",
            }
            if args:
                headers["Mcp-Name"] = args.get("name") or args["uri"]
            response = client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": method,
                    "params": {
                        **args,
                        "_meta": {
                            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                            "io.modelcontextprotocol/clientCapabilities": {},
                        },
                    },
                },
            )
            assert response.status_code == 200, response.text
            assert "result" in response.json(), response.text
        assert client.get("/mcp/server-card").status_code == 200
        limited = client.get("/mcp/server-card")
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) > 0
