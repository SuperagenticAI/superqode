"""Hosted read-only ACP 1.1 Streamable HTTP server for acp.superqode.dev.

100% read-only on Cloud Run: zero shell execution, zero filesystem writes, and
zero LLM spend. Exposes SuperQode's stateless public skills via slash commands
for Zed, JetBrains, VS Code, and remote ACP 1.1 clients.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections import OrderedDict
from typing import Any

import acp
from acp import schema
from acp.http import AcpServer
from fastapi import FastAPI
from fastapi import Request as HTTPRequest
from starlette.responses import JSONResponse, StreamingResponse

from superqode import __version__

ACP_CONNECTION_HEADER = "Acp-Connection-Id"
ACP_SESSION_HEADER = "Acp-Session-Id"
MAX_SESSIONS = 1024


def _extract_prompt_text(prompt: list[Any]) -> str:
    parts: list[str] = []
    for block in prompt:
        if isinstance(block, dict):
            text = block.get("text")
        else:
            text = getattr(block, "text", None)
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return "\n".join(parts).strip()


def _route_prompt_sync(text: str) -> str:
    from superqode.a2a.factory_skills import (
        audit_supergauge,
        design_factory_blueprint,
        render_capabilities_overview,
        validate_factory_spec,
    )
    from superqode.a2a.shortlist import build_shortlist, render_shortlist

    cleaned = text.strip()
    lower = cleaned.lower()
    if not cleaned or lower in {"/help", "help", "/overview"}:
        overview, _ = render_capabilities_overview()
        return (
            "SuperQode Hosted ACP 1.1 Agent (read-only).\n"
            "Commands: /shortlist <constraints>, /blueprint <description>, "
            "/validate <spec>, /audit <diff or AQR>, /help\n\n"
            f"{overview}"
        )
    if lower.startswith("/shortlist"):
        arg = cleaned.split(maxsplit=1)[1].strip() if len(cleaned.split(maxsplit=1)) > 1 else ""
        return render_shortlist(build_shortlist(arg))
    if lower.startswith("/blueprint"):
        arg = cleaned.split(maxsplit=1)[1].strip() if len(cleaned.split(maxsplit=1)) > 1 else ""
        reply, _ = design_factory_blueprint(arg)
        return reply
    if lower.startswith("/validate"):
        arg = cleaned.split(maxsplit=1)[1].strip() if len(cleaned.split(maxsplit=1)) > 1 else ""
        reply, _ = validate_factory_spec(arg)
        return reply
    if lower.startswith("/audit"):
        arg = cleaned.split(maxsplit=1)[1].strip() if len(cleaned.split(maxsplit=1)) > 1 else ""
        reply, _ = audit_supergauge(arg)
        return reply
    return render_shortlist(build_shortlist(cleaned))


class SuperQodeHostedAcpAgent(acp.Agent):
    """Stateless, read-only ACP 1.1 agent for hosted Cloud Run deployments."""

    def __init__(self) -> None:
        self._conn: Any = None
        self._sessions: OrderedDict[str, bool] = OrderedDict()

    def on_connect(self, conn: Any) -> None:
        self._conn = conn

    async def initialize(
        self,
        protocol_version: int,
        client_capabilities: schema.ClientCapabilities | None = None,
        client_info: schema.Implementation | None = None,
        **kwargs: Any,
    ) -> schema.InitializeResponse:
        del protocol_version, client_capabilities, client_info, kwargs
        return schema.InitializeResponse(
            protocol_version=acp.PROTOCOL_VERSION,
            agent_info=schema.Implementation(
                name="superqode",
                title="SuperQode Hosted ACP Agent (Read-Only)",
                version=__version__,
            ),
        )

    async def new_session(
        self,
        cwd: str,
        mcp_servers: list[Any] | None = None,
        **kwargs: Any,
    ) -> schema.NewSessionResponse:
        del cwd, mcp_servers, kwargs
        session_id = f"sq-{uuid.uuid4().hex[:12]}"
        if len(self._sessions) >= MAX_SESSIONS:
            self._sessions.popitem(last=False)
        self._sessions[session_id] = True
        return schema.NewSessionResponse(session_id=session_id)

    async def prompt(
        self,
        prompt: list[Any],
        session_id: str,
        message_id: str | None = None,
        **kwargs: Any,
    ) -> schema.PromptResponse:
        del message_id, kwargs
        text = _extract_prompt_text(prompt)
        reply = await asyncio.to_thread(_route_prompt_sync, text)
        if self._conn is not None:
            await self._conn.session_update(
                session_id=session_id,
                update=schema.AgentMessageChunk(
                    session_update="agent_message_chunk",
                    content=schema.TextContentBlock(type="text", text=reply),
                ),
            )
        return schema.PromptResponse(stop_reason="end_turn")

    async def cancel(self, session_id: str, **kwargs: Any) -> None:
        del session_id, kwargs
        return None


def create_hosted_acp_server() -> AcpServer:
    """Create an ACP 1.1 Streamable HTTP server spawning a read-only agent per connection."""

    def factory(conn: Any) -> SuperQodeHostedAcpAgent:
        agent = SuperQodeHostedAcpAgent()
        agent.on_connect(conn)
        return agent

    return AcpServer(factory)


def mount_hosted_acp_http(app: FastAPI, acp_server: AcpServer) -> None:
    """Register Streamable HTTP ``/acp`` (POST, GET SSE, DELETE) routes on FastAPI."""

    @app.post("/acp", include_in_schema=False)
    @app.post("/acp/", include_in_schema=False)
    async def acp_post(request: HTTPRequest):
        try:
            body = json.loads(await request.body())
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON-RPC payload"}, status_code=400)
        return await acp_server.handle_post(
            body,
            content_type=request.headers.get("content-type"),
            connection_id=request.headers.get(ACP_CONNECTION_HEADER),
            session_id=request.headers.get(ACP_SESSION_HEADER),
        )

    @app.get("/acp", include_in_schema=False)
    @app.get("/acp/", include_in_schema=False)
    async def acp_stream(request: HTTPRequest):
        conn_id = request.headers.get(ACP_CONNECTION_HEADER)
        sess_id = request.headers.get(ACP_SESSION_HEADER)
        error = acp_server.validate_stream(connection_id=conn_id, session_id=sess_id)
        if error is not None:
            return error
        assert conn_id is not None
        return StreamingResponse(
            acp_server.open_stream(connection_id=conn_id, session_id=sess_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.delete("/acp", include_in_schema=False)
    @app.delete("/acp/", include_in_schema=False)
    async def acp_delete(request: HTTPRequest):
        return await acp_server.handle_delete(
            connection_id=request.headers.get(ACP_CONNECTION_HEADER)
        )


def acp_discovery_document(acp_url: str) -> dict[str, Any]:
    """Return the canonical ``/.well-known/acp.json`` discovery payload."""
    base = acp_url.rstrip("/")
    endpoint = base if base.endswith("/acp") else f"{base}/acp"
    return {
        "name": "superqode",
        "title": "SuperQode",
        "version": __version__,
        "protocolVersion": acp.PROTOCOL_VERSION,
        "description": (
            "Read-only hosted ACP 1.1 agent for SuperQode: /shortlist, /blueprint, "
            "/validate, /audit, and /help."
        ),
        "transports": [
            {
                "type": "streamable-http",
                "url": endpoint,
            }
        ],
        "commands": ["/shortlist", "/blueprint", "/validate", "/audit", "/help"],
        "readOnly": True,
        "documentationUrl": "https://superqode.dev",
    }


__all__ = [
    "ACP_CONNECTION_HEADER",
    "ACP_SESSION_HEADER",
    "SuperQodeHostedAcpAgent",
    "acp_discovery_document",
    "create_hosted_acp_server",
    "mount_hosted_acp_http",
]
