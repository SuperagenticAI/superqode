"""Fake stdio MCP server for client tests. No network access.

Environment:
    FAKE_MCP_TOOL_COUNT  number of filler tools to list (default 0)
    FAKE_MCP_CANCEL_FILE file written when a request is cancelled by the client
"""

from __future__ import annotations

import os
from pathlib import Path

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

server = Server("fake-mcp")
FILLER = int(os.environ.get("FAKE_MCP_TOOL_COUNT", "0"))
TOPICS = ("invoice", "calendar", "ticket", "deploy", "metrics", "backup", "email", "chart")


def _schema(**props) -> dict:
    return {"type": "object", "properties": props}


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    tools = [
        types.Tool(
            name="slow",
            description="Report progress, a log and a resource update",
            inputSchema=_schema(),
        ),
        types.Tool(name="hang", description="Wait until cancelled", inputSchema=_schema()),
        types.Tool(
            name="whoami", description="Echo the client name and version", inputSchema=_schema()
        ),
        types.Tool(
            name="weather_forecast",
            description="Get the weather forecast for a city",
            inputSchema=_schema(city={"type": "string"}),
        ),
    ]
    for index in range(FILLER):
        topic = TOPICS[index % len(TOPICS)]
        tools.append(
            types.Tool(
                name=f"{topic}_tool_{index:03d}",
                description=f"Manage {topic} records, item {index}",
                inputSchema=_schema(id={"type": "string"}),
            )
        )
    return tools


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    ctx = server.request_context
    session = ctx.session
    if name == "slow":
        token = ctx.meta.progressToken if ctx.meta else None
        if token is not None:
            for step in range(1, 6):
                await session.send_progress_notification(
                    token, step, total=5, message=f"step {step}", related_request_id=ctx.request_id
                )
        await session.send_log_message("info", {"note": "half way"}, logger="fake")
        await session.send_resource_updated("file:///fake/report.txt")
        await anyio.sleep(0.2)
        return [types.TextContent(type="text", text=f"done token={token}")]
    if name == "hang":
        try:
            await anyio.sleep(30)
        except anyio.get_cancelled_exc_class():
            marker = os.environ.get("FAKE_MCP_CANCEL_FILE")
            if marker:
                Path(marker).write_text(str(ctx.request_id))
            raise
        return [types.TextContent(type="text", text="not cancelled")]
    if name == "whoami":
        info = session.client_params.clientInfo
        return [types.TextContent(type="text", text=f"{info.name} {info.version}")]
    if name == "weather_forecast":
        return [types.TextContent(type="text", text=f"Sunny in {arguments.get('city', '?')}")]
    return [types.TextContent(type="text", text=f"ran {name}")]


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
