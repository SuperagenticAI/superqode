#!/usr/bin/env python3
"""Post-deploy smoke test for SuperQode hosted A2A + MCP + ACP endpoints.

Usage:
    python scripts/check_hosted.py
    python scripts/check_hosted.py https://a2a.superqode.dev https://mcp.superqode.dev https://acp.superqode.dev
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request


def _req(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict | None = None,
):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = {"User-Agent": "SuperQode-Smoke/1.0", **(headers or {})}
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return (
                resp.status,
                {k.lower(): v for k, v in resp.headers.items()},
                (json.loads(raw) if raw.strip() else {}),
            )
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except Exception:
            parsed = {"raw": raw}
        return err.code, {k.lower(): v for k, v in err.headers.items()}, parsed


def main(a2a_url: str, mcp_url: str, acp_url: str) -> int:
    a2a = a2a_url.rstrip("/")
    mcp = mcp_url.rstrip("/")
    acp = acp_url.rstrip("/")

    # 1. Health + well-known discovery on A2A
    status, _, health = _req(f"{a2a}/health")
    assert status == 200 and health["status"] == "ok", (status, health)
    print(
        "OK /health:",
        health["superqode_version"],
        f"a2a={health.get('a2a_protocol_version')}",
        f"mcp={health.get('mcp_protocol_version')}",
        f"acp={health.get('acp_protocol_version')}",
    )

    for path in (
        "/.well-known/agent-card.json",
        "/.well-known/agent.json",
        "/.well-known/mcp.json",
        "/.well-known/acp.json",
    ):
        status, _, doc = _req(f"{a2a}{path}")
        assert status == 200 and isinstance(doc, dict), (path, status)
        print(f"OK {a2a}{path}")

    # Verify unknown A2A path returns 404 (no /{tenant} catch-all leak)
    status, _, _ = _req(f"{a2a}/does-not-exist/message:send")
    assert status == 404, f"Expected 404 on unknown path, got {status}"
    print("OK 404 on unknown A2A path")

    # 2. MCP 2026-07-28 server/discover + Monty code_mode on mcp_url
    mcp_headers = {
        "Accept": "application/json, text/event-stream",
        "Mcp-Method": "server/discover",
        "Mcp-Protocol-Version": "2026-07-28",
    }
    status, hdrs, discover = _req(
        f"{mcp}/",
        method="POST",
        headers=mcp_headers,
        body={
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
    assert status == 200 and "2026-07-28" in discover.get("result", {}).get(
        "supportedVersions", []
    ), (status, discover)
    assert hdrs.get("cache-control") == "no-store", hdrs
    print(f"OK POST {mcp}/ MCP 2026-07-28 server/discover")

    # Monty code_mode read-only check + filesystem isolation check
    cm_headers = {"Accept": "application/json, text/event-stream"}
    status, _, cm_ok = _req(
        f"{mcp}/",
        method="POST",
        headers=cm_headers,
        body={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "code_mode",
                "arguments": {"code": "len(overview().get('skills', []))"},
            },
        },
    )
    assert status == 200 and not cm_ok.get("result", {}).get("isError"), (status, cm_ok)
    print(f"OK POST {mcp}/ Monty code_mode read-only query")

    status, _, cm_block = _req(
        f"{mcp}/",
        method="POST",
        headers=cm_headers,
        body={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "code_mode", "arguments": {"code": "open('/etc/passwd').read()"}},
        },
    )
    assert status == 200 and cm_block.get("result", {}).get("isError") is True, (status, cm_block)
    print(f"OK POST {mcp}/ Monty code_mode blocks /etc/passwd")

    # 3. ACP 1.1 Streamable HTTP initialize + session/new + DELETE on acp_url
    status, hdrs, acp_init = _req(
        f"{acp}/",
        method="POST",
        body={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": 1, "clientCapabilities": {}},
        },
    )
    assert status == 200 and "result" in acp_init, (status, acp_init)
    conn_id = hdrs.get("acp-connection-id", "")
    assert conn_id, hdrs
    print(
        f"OK POST {acp}/ ACP 1.1 initialize:", acp_init["result"].get("agentInfo", {}).get("name")
    )

    status, _, _ = _req(
        f"{acp}/acp",
        method="POST",
        headers={"Acp-Connection-Id": conn_id},
        body={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "session/new",
            "params": {"cwd": "/workspace", "mcpServers": []},
        },
    )
    assert status in (200, 202), status
    status, _, _ = _req(f"{acp}/acp", method="DELETE", headers={"Acp-Connection-Id": conn_id})
    assert status in (200, 202, 204), status
    print(f"OK {acp}/acp session lifecycle")
    return 0


if __name__ == "__main__":
    a2a_arg = sys.argv[1] if len(sys.argv) > 1 else "https://a2a.superqode.dev"
    mcp_arg = sys.argv[2] if len(sys.argv) > 2 else "https://mcp.superqode.dev"
    acp_arg = sys.argv[3] if len(sys.argv) > 3 else "https://acp.superqode.dev"
    raise SystemExit(main(a2a_arg, mcp_arg, acp_arg))
