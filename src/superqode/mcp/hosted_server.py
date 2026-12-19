"""Hosted read-only MCP 2026-07-28 server (SDK v2) for mcp.superqode.dev.

Exposes SuperQode's stateless, zero-shell, zero-model-spend public capabilities:
- Harness Hub shortlist (`harness_shortlist`)
- Software Factory blueprint designer (`factory_blueprint`)
- Software Factory spec validator (`factory_validate`)
- SuperGauge static evidence auditor (`supergauge_audit`)
- SuperTrace read-only MCP observability demo and local setup generator (`supertrace_demo`)
- Sandboxed read-only Python `code_mode` (`pydantic-monty`, 8MB RAM, 1s timeout,
  zero OS/file/network escape)
- Static `superqode://` resources, MCP Prompts, and MCP App UI card (`ui://`)
"""

from __future__ import annotations

import asyncio
import html
import json
from typing import Any
from urllib.parse import urlsplit

from mcp.server.caching import CacheHint
from mcp.server.mcpserver import MCPServer
from mcp.server.subscriptions import InMemorySubscriptionBus
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from superqode import __version__

MCP_SERVER_NAME = "dev.superqode/hosted"
MCP_PROTOCOL_VERSION = "2026-07-28"
MCP_APP_MIME = "text/html;profile=mcp-app"
UI_OVERVIEW_CARD = "ui://superqode/overview-card"

CODE_MODE_MAX_BYTES = 8_192
CODE_MODE_MAX_OUTPUT_BYTES = 16_384

CODE_MODE_PREAMBLE = """
def shortlist(query=""):
    return _lookup("shortlist", {"query": query})

def blueprint(request=""):
    return _lookup("blueprint", {"request": request})

def validate(spec=""):
    return _lookup("validate", {"spec": spec})

def audit(payload=""):
    return _lookup("audit", {"payload": payload})

def overview():
    return _lookup("overview", {})

def supertrace_demo(mode="overview", client="claude-desktop", server_command=""):
    return _lookup("supertrace_demo", {"mode": mode, "client": client, "server_command": server_command})
"""

_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def _dispatch_stateless(operation: str, kwargs: dict[str, Any] | None = None) -> dict[str, Any]:
    from superqode.a2a.factory_skills import (
        audit_supergauge,
        design_factory_blueprint,
        render_capabilities_overview,
        validate_factory_spec,
    )
    from superqode.a2a.shortlist import build_shortlist, render_shortlist

    params = kwargs or {}
    if operation == "shortlist":
        query = str(params.get("query") or params.get("request") or "")
        sl = build_shortlist(query)
        return {"summary": render_shortlist(sl), "data": sl.to_dict()}
    if operation == "blueprint":
        text, data = design_factory_blueprint(str(params.get("request") or ""))
        return {"summary": text, "data": data}
    if operation == "validate":
        text, data = validate_factory_spec(str(params.get("spec") or params.get("request") or ""))
        return {"summary": text, "data": data}
    if operation == "audit":
        text, data = audit_supergauge(str(params.get("payload") or params.get("request") or ""))
        return {"summary": text, "data": data}
    if operation == "overview":
        text, data = render_capabilities_overview()
        return {"summary": text, "data": data}
    if operation == "supertrace_demo":
        from superqode.supertrace.demo import build_supertrace_demo

        return build_supertrace_demo(
            mode=str(params.get("mode") or "overview"),
            client=str(params.get("client") or "claude-desktop"),
            server_command=str(params.get("server_command") or ""),
        )
    raise ValueError(f"Unsupported read-only operation: {operation}")


def _run_code_mode_sync(code: str) -> dict[str, Any]:
    if not isinstance(code, str) or not code.strip():
        raise ValueError("code must be a non-empty Python snippet")
    if len(code.encode("utf-8")) > CODE_MODE_MAX_BYTES:
        raise ValueError(f"code exceeds {CODE_MODE_MAX_BYTES} byte limit")
    try:
        from pydantic_monty import CollectString, Monty
    except ImportError as exc:
        raise RuntimeError(
            "code_mode requires pydantic-monty (install superqode[monty] or superqode[a2a])"
        ) from exc

    def _safe_lookup(operation: str, kwargs: dict[str, Any] | None = None) -> Any:
        res = _dispatch_stateless(operation, kwargs)
        return res["data"]

    collector = CollectString(max_bytes=8_192)
    with Monty(max_processes=1, checkout_timeout=2.0, request_timeout=5.0) as pool:
        with pool.checkout(
            limits={
                "max_memory": 8 * 1024 * 1024,
                "max_feed_duration_secs": 1.0,
                "max_suspensions": 16,
            }
        ) as kernel:
            kernel.feed_run(CODE_MODE_PREAMBLE, print_callback=collector)
            output = kernel.feed_run(
                code, external_lookup={"_lookup": _safe_lookup}, print_callback=collector
            )
    if output is None and str(collector.output or "").strip():
        output = str(collector.output).rstrip("\n")

    serialized = json.dumps(output, ensure_ascii=False, default=str)
    if len(serialized.encode("utf-8")) > CODE_MODE_MAX_OUTPUT_BYTES:
        raise ValueError("code_mode output exceeds 16 KB limit; filter or slice your result")
    return {
        "summary": "Executed read-only Python query in sandboxed MCP Code Mode.",
        "result": output,
    }


def _render_overview_card() -> str:
    title = html.escape(f"SuperQode {__version__} · Harness Layer for Coding Agents")
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{title}</title><style>"
        "body{margin:0;padding:16px;font-family:Inter,system-ui,sans-serif;background:#090d18;color:#f4f7ff}"
        ".card{border:1px solid rgba(124,58,237,.45);border-radius:14px;padding:18px;background:linear-gradient(145deg,#12152b,#090d18)}"
        "h1{margin:0 0 8px;font-size:18px}p{margin:6px 0;color:#cbd5e1;font-size:14px;line-height:1.5}"
        ".chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}"
        ".chip{padding:4px 10px;border-radius:999px;background:rgba(124,58,237,.2);border:1px solid rgba(124,58,237,.4);font-size:12px}"
        "</style></head><body><div class='card'>"
        f"<h1>{title}</h1>"
        "<p>Discover, design, validate, and audit coding-agent harnesses and Software Factories over MCP, ACP, and A2A.</p>"
        "<div class='chips'>"
        "<span class='chip'>harness_shortlist</span>"
        "<span class='chip'>factory_blueprint</span>"
        "<span class='chip'>factory_validate</span>"
        "<span class='chip'>supergauge_audit</span>"
        "<span class='chip'>supertrace_demo</span>"
        "<span class='chip'>code_mode (Monty)</span>"
        "</div></div></body></html>"
    )


def create_hosted_mcp_server() -> MCPServer:
    """Build the stateless, read-only hosted MCP 2026-07-28 server."""
    bus = InMemorySubscriptionBus()
    mcp = MCPServer(
        name=MCP_SERVER_NAME,
        title="SuperQode",
        version=__version__,
        website_url="https://superqode.dev",
        instructions=(
            "SuperQode hosted read-only MCP server. Use harness_shortlist to rank "
            "coding-agent harnesses, factory_blueprint to draft a 7-layer Software "
            "Factory spec, factory_validate to check a spec, supergauge_audit to "
            "audit diffs or AQRs, supertrace_demo to preview read-only SuperTrace "
            "MCP observability sample traces and generate local setup snippets, or "
            "code_mode to run sandboxed read-only Python queries over these outputs."
        ),
        cache_hints={
            "server/discover": CacheHint(ttl_ms=300_000, scope="public"),
            "tools/list": CacheHint(ttl_ms=300_000, scope="public"),
            "resources/list": CacheHint(ttl_ms=300_000, scope="public"),
            "resources/templates/list": CacheHint(ttl_ms=300_000, scope="public"),
            "prompts/list": CacheHint(ttl_ms=300_000, scope="public"),
            "resources/read": CacheHint(ttl_ms=60_000, scope="public"),
        },
        subscriptions=bus,
    )

    @mcp.tool(
        name="harness_shortlist",
        title="Harness Hub Shortlist",
        description="Rank curated third-party coding agents and harnesses matching your constraints.",
        annotations=_READ_ONLY,
    )
    async def harness_shortlist(request: str = "") -> dict[str, Any]:
        return await asyncio.to_thread(_dispatch_stateless, "shortlist", {"request": request})

    @mcp.tool(
        name="factory_blueprint",
        title="Software Factory Blueprint",
        description="Draft a seven-layer Software Factory blueprint and YAML spec from a description.",
        annotations=_READ_ONLY,
    )
    async def factory_blueprint(request: str) -> dict[str, Any]:
        return await asyncio.to_thread(_dispatch_stateless, "blueprint", {"request": request})

    @mcp.tool(
        name="factory_validate",
        title="Validate Factory Spec",
        description="Validate a Software Factory YAML or JSON specification statically.",
        annotations=_READ_ONLY,
    )
    async def factory_validate(spec: str) -> dict[str, Any]:
        return await asyncio.to_thread(_dispatch_stateless, "validate", {"spec": spec})

    @mcp.tool(
        name="supergauge_audit",
        title="SuperGauge Static Audit",
        description="Run a static SuperGauge audit on a submitted unified diff or Agent Quality Record.",
        annotations=_READ_ONLY,
    )
    async def supergauge_audit(payload: str) -> dict[str, Any]:
        return await asyncio.to_thread(_dispatch_stateless, "audit", {"payload": payload})

    @mcp.tool(
        name="superqode_overview",
        title="SuperQode Capabilities Overview",
        description="Summarize SuperQode public skills, protocols, and links.",
        annotations=_READ_ONLY,
        meta={"ui": {"resourceUri": UI_OVERVIEW_CARD}},
    )
    async def superqode_overview() -> dict[str, Any]:
        return await asyncio.to_thread(_dispatch_stateless, "overview", {})

    @mcp.tool(
        name="supertrace_demo",
        title="SuperTrace MCP Observability Demo & Setup",
        description=(
            "Preview read-only curated SuperTrace OpenTelemetry MCP traces (including "
            "HTTP 200 isError detection and P50/P75/P95 analytics) and generate "
            "copy-pasteable local setup configs without sending any user traces remotely. "
            "Modes: overview, traces, errors, setup."
        ),
        annotations=_READ_ONLY,
    )
    async def supertrace_demo(
        mode: str = "overview",
        client: str = "claude-desktop",
        server_command: str = "",
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            _dispatch_stateless,
            "supertrace_demo",
            {"mode": mode, "client": client, "server_command": server_command},
        )

    @mcp.tool(
        name="code_mode",
        title="Sandboxed Read-Only Python Code Mode",
        description=(
            "Execute a short read-only Python snippet in a pydantic-monty sandbox "
            "(8 MB RAM, 1 s timeout, zero OS/file/network access). Available helpers: "
            "shortlist(query), blueprint(request), validate(spec), audit(payload), "
            "overview(), supertrace_demo(mode, client, server_command)."
        ),
        annotations=_READ_ONLY,
    )
    async def code_mode(code: str) -> dict[str, Any]:
        return await asyncio.to_thread(_run_code_mode_sync, code)

    @mcp.resource(
        "superqode://overview",
        name="superqode-overview",
        title="SuperQode Overview",
        description="Overview of SuperQode hosted skills and protocols.",
        mime_type="application/json",
    )
    def resource_overview() -> str:
        return json.dumps(_dispatch_stateless("overview"), indent=2)

    @mcp.resource(
        UI_OVERVIEW_CARD,
        name="superqode-overview-card",
        title="SuperQode Overview MCP App Card",
        description="Interactive MCP App card for SuperQode.",
        mime_type=MCP_APP_MIME,
    )
    def resource_ui_overview() -> str:
        return _render_overview_card()

    @mcp.prompt(
        name="design_factory",
        title="Design a Software Factory",
        description="Draft and validate a 7-layer Software Factory for a repository.",
    )
    def prompt_design_factory(stack: str = "Python") -> str:
        return (
            f"Call `factory_blueprint` for a {stack} repository with protected tests and "
            "PR delivery, then pass the generated YAML to `factory_validate` and summarize "
            "the 7 layers and any warnings."
        )

    @mcp.prompt(
        name="compare_harnesses",
        title="Compare Coding-Agent Harnesses",
        description="Build a ranked shortlist of coding-agent harnesses for stated constraints.",
    )
    def prompt_compare_harnesses(constraints: str = "open source python coding agent") -> str:
        return (
            f"Call `harness_shortlist` with request={constraints!r} and present the top "
            "candidates with licence, runtime, and setup tradeoffs."
        )

    @mcp.prompt(
        name="try_supertrace",
        title="Try SuperTrace MCP Observability",
        description="Preview sample MCP traces, inspect silent HTTP 200 isError failures, and generate a local setup config.",
    )
    def prompt_try_supertrace(client: str = "claude-desktop") -> str:
        return (
            f"Call `supertrace_demo` with mode='errors' to inspect how SuperTrace catches "
            f"silent HTTP 200 MCP tool failures, then call `supertrace_demo` with "
            f"mode='setup' and client={client!r} to show the exact local-first install "
            "and config snippet."
        )

    return mcp


def create_hosted_mcp_http_app(
    mcp: MCPServer,
    *,
    public_url: str = "https://mcp.superqode.dev",
    allowed_hosts: list[str] | None = None,
    allowed_origins: list[str] | None = None,
):
    """Build the stateless Streamable HTTP Starlette app with transport security."""
    hosts = list(allowed_hosts or [])
    for local in ("127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]", "[::1]:*"):
        if local not in hosts:
            hosts.append(local)

    from starlette.responses import Response
    from starlette.routing import Route

    endpoint = mcp_discovery_document(public_url)["transports"][0]["url"]
    card = {
        "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
        "name": MCP_SERVER_NAME,
        "version": __version__,
        "title": "SuperQode",
        "description": "Read-only harness discovery, software factory design and evidence checks.",
        "remotes": [
            {
                "type": "streamable-http",
                "url": endpoint,
                "supportedProtocolVersions": [MCP_PROTOCOL_VERSION],
            }
        ],
    }
    payload = json.dumps(card, separators=(",", ":")).encode()

    async def server_card(request):
        headers = {"Cache-Control": "public, max-age=3600", "Access-Control-Allow-Origin": "*"}
        if request.method == "OPTIONS":
            return Response(
                status_code=204,
                headers={**headers, "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS"},
            )
        return Response(payload, media_type="application/mcp-server-card+json", headers=headers)

    app = mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        max_request_body_size=65_536,
        transport_security=TransportSecuritySettings(
            allowed_hosts=hosts,
            allowed_origins=list(allowed_origins or []),
        ),
    )
    app.routes.insert(0, Route("/server-card", server_card, methods=["GET", "HEAD", "OPTIONS"]))
    return app


def mcp_discovery_document(mcp_url: str) -> dict[str, Any]:
    """Return the canonical ``/.well-known/mcp.json`` discovery payload."""
    base = mcp_url.rstrip("/")
    parsed = urlsplit(base)
    endpoint = base if parsed.path.endswith("/mcp") else f"{base}/mcp"
    return {
        "name": "superqode",
        "title": "SuperQode",
        "version": __version__,
        "protocolVersion": MCP_PROTOCOL_VERSION,
        "description": (
            "Read-only hosted MCP server for SuperQode: Harness Hub shortlist, "
            "Software Factory blueprints and spec validation, SuperGauge static audits, "
            "SuperTrace read-only MCP observability demo and setup generator, "
            "and sandboxed pydantic-monty code_mode."
        ),
        "transports": [
            {
                "type": "streamable-http",
                "url": endpoint,
            }
        ],
        "capabilities": {
            "tools": True,
            "resources": True,
            "prompts": True,
            "codeMode": True,
        },
        "documentationUrl": "https://superqode.dev",
    }


__all__ = [
    "MCP_PROTOCOL_VERSION",
    "create_hosted_mcp_http_app",
    "create_hosted_mcp_server",
    "mcp_discovery_document",
]
