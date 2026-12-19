"""Run from the repository root with the project's Python and Monty installed."""

import asyncio
import json
import socket
import sys
from collections import Counter
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import uvicorn
from mcp import Client, StdioServerParameters

from superqode.harness import load_harness_spec
from superqode.harness.mcp_bridge import create_harness_mcp_runtime
from superqode.harness.templates import silicon_template
from superqode.mcp.hosted_server import create_hosted_mcp_http_app, create_hosted_mcp_server
from superqode.tools.permissions import Permission
from superqode.tools.silicon import SiliconExecute, SiliconSearch

PACKAGE = Path(__file__).resolve().parent
PROBE = PACKAGE / ".build/debug/MCPInterop"


async def reverse():
    spec = load_harness_spec(Path("examples/harnesses/mcp-docs.yaml"))
    spec.runtime.config.update(
        mcp_config=False,
        mcp_servers={"swift": {"transport": "stdio", "command": str(PROBE), "tools": ["lookup"]}},
    )
    bridge = await create_harness_mcp_runtime(spec)
    try:
        if [tool.name for tool in bridge.tools] != ["mcp_swift_lookup"]:
            raise RuntimeError(bridge.errors or "unexpected tool catalog")
        result = await bridge.execute("swift", "lookup", {"key": "42"})
        if not result.success or result.output != "record-42":
            raise RuntimeError(result.error or result.output)
        return {"tool": "mcp_swift_lookup", "transport": "stdio"}
    finally:
        await bridge.close()


async def silicon():
    base = silicon_template()
    spec = replace(
        base,
        execution_policy=replace(base.execution_policy, allow_network=True),
        agents=(replace(base.agents[0], tools=(*base.agents[0].tools, "execute")),),
    )
    spec.runtime.config.update(
        mcp_config=False,
        mcp_servers={"swift": {"transport": "stdio", "command": str(PROBE)}},
        silicon_mcp={"swift": ["lookup"]},
    )
    bridge = await create_harness_mcp_runtime(spec)
    try:
        ctx = SimpleNamespace(permission_manager=None)
        found = await SiliconSearch(bridge).execute({"scope": "mcp", "query": "lookup"}, ctx)
        if bridge.tools or "swift/lookup" not in found.output:
            raise RuntimeError(bridge.errors or "unexpected Silicon discovery")
        call = SiliconExecute(bridge)
        args = {"capability": "swift/lookup", "arguments_json": '{"key":"42"}'}
        denied = await call.execute(args, ctx)
        if denied.success or "explicit tool permission" not in (denied.error or ""):
            raise RuntimeError("missing permission did not block lookup")
        ctx.permission_manager = Mock()
        ctx.permission_manager.check_permission.return_value = Permission.ALLOW
        allowed = await call.execute(args, ctx)
        ctx.permission_manager.check_permission.assert_called_once_with(
            "mcp_swift_lookup", {"key": "42"}
        )
        if not allowed.success or allowed.output != "record-42":
            raise RuntimeError(allowed.error or allowed.output)
        return {
            "discovered": "swift/lookup",
            "missing_permission": "denied",
            "mock_allow": "passed",
        }
    finally:
        await bridge.close()


async def inspector_stdio():
    """Check the actual shipping executable without making public requests."""
    binary = PROBE.with_name("SuperQodeMCP")
    async with Client(StdioServerParameters(command=str(binary), args=["--serve"])) as client:
        tools = await client.list_tools()
        if [tool.name for tool in tools.tools] != ["inspect_superqode"]:
            raise RuntimeError("unexpected inspector tools")
        prompt = await client.get_prompt("review_inspection", {"focus": "resources"})
        if "resources" not in prompt.messages[0].content.text:
            raise RuntimeError("prompt argument missing")
        initial = await client.read_resource("superqode://inspection/latest")
        if initial.contents[0].text != "null":
            raise RuntimeError("a fresh inspector leaked a previous report")
        refused = await client.call_tool("inspect_superqode", {"confirm": True})
        if not refused.is_error:
            raise RuntimeError("confirmation required on a client without elicitation")
        return {"transport": "stdio", "tool": "inspect_superqode", "confirmation": "blocked"}


async def hosted():
    hosted_app = create_hosted_mcp_http_app(create_hosted_mcp_server())
    methods = Counter()
    violations = []

    async def app(scope, receive, send):
        # Only inspect routing headers. Never record arguments, auth or result bodies.
        if scope["type"] == "http" and scope["method"] == "POST":
            headers = dict(scope["headers"])
            method = headers.get(b"mcp-method", b"").decode("ascii")
            methods[method] += 1
            if headers.get(b"mcp-protocol-version") != b"2026-07-28":
                violations.append("missing stateless protocol version")
            if method == "tools/call" and headers.get(b"mcp-name") != b"code_mode":
                violations.append("unexpected tool routing header")
            if method.startswith(("events/", "ui/", "tasks/")):
                violations.append("unexpected extension dispatch")
        if scope["type"] == "http" and scope["method"] == "GET":
            methods["GET " + scope["path"]] += 1
        await hosted_app(scope, receive, send)

    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("HTTP server failed to start")
                await asyncio.sleep(0.02)
            proc = await asyncio.create_subprocess_exec(
                str(PROBE), sys.executable, str(port), stdout=asyncio.subprocess.PIPE
            )
            try:
                output, _ = await proc.communicate()
                if proc.returncode:
                    raise RuntimeError("Swift checks failed")
                if methods["tools/call"] != 2:
                    violations.append("expected one successful and one rejected tool call")
                # Four independent setups precede the inspection (direct client, catalog,
                # successful code, rejected code). Only one discovery is allowed per setup.
                if methods["server/discover"] != 5 or methods["GET /server-card"] != 1:
                    violations.append("unexpected discovery or Server Card request count")
                if violations:
                    raise RuntimeError(violations)
                return {**json.loads(output), "http_methods": dict(methods)}
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
        finally:
            server.should_exit = True
            await task


async def main():
    pins = json.loads((PACKAGE / "Package.resolved").read_text())["pins"]
    swift = next(p["state"] for p in pins if p["identity"] == "swift-sdk")
    matrix = json.loads((PACKAGE / "compatibility.json").read_text())
    checks = {}
    report = {
        "swift": swift,
        "python": version("mcp"),
        "checks": checks,
        "coverage": matrix,
    }
    if matrix["sdk"] != swift["version"]:
        raise RuntimeError("Review extension coverage for the new Swift SDK pin")
    for name, check in [
        ("builtin", reverse),
        ("silicon", silicon),
        ("inspector_stdio", inspector_stdio),
        ("swift_clients", hosted),
    ]:
        try:
            details = await asyncio.wait_for(check(), timeout=45)
            checks[name] = {"status": "passed", "details": details}
        except Exception as exc:
            checks[name] = {"status": "failed", "error": type(exc).__name__}
            print(f"{name}: {exc}", file=sys.stderr)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(any(item["status"] != "passed" for item in checks.values()))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
