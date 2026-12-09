"""Stateless, read-only SuperTrace demo traces and local setup generator.

Used by the hosted read-only MCP server (``mcp.superqode.dev``) so developers
and agents can preview SuperTrace MCP Observability without sending any real
user data or payloads to a remote server.
"""

from __future__ import annotations

import shlex
from typing import Any

_SAMPLE_TRACES: list[dict[str, Any]] = [
    {
        "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
        "session_id": "sess_demo_checkout_01",
        "server_name": "orders-mcp",
        "client_name": "claude-code",
        "protocol_version": "2025-11-25",
        "span_count": 4,
        "error_count": 1,
        "duration_ms": 482.4,
        "spans": [
            {
                "span_id": "00f067aa0ba902b7",
                "parent_span_id": None,
                "name": "tools/list",
                "mcp.method.name": "tools/list",
                "duration_ms": 18.2,
                "status": "OK",
                "is_error": False,
                "http_status": 200,
                "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
            },
            {
                "span_id": "b7ad6b7169203331",
                "parent_span_id": "00f067aa0ba902b7",
                "name": "tools/call get_order",
                "mcp.method.name": "tools/call",
                "gen_ai.tool.name": "get_order",
                "duration_ms": 64.5,
                "status": "OK",
                "is_error": False,
                "http_status": 200,
                "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-b7ad6b7169203331-01",
            },
            {
                "span_id": "e457b5a2e4d86bd1",
                "parent_span_id": "b7ad6b7169203331",
                "name": "tools/call refund_order",
                "mcp.method.name": "tools/call",
                "gen_ai.tool.name": "refund_order",
                "duration_ms": 312.8,
                "status": "ERROR",
                "is_error": True,
                "http_status": 200,
                "error_type": "mcp_tool_is_error",
                "error_message": (
                    "Silent HTTP 200 MCP tool failure (result.isError=true): "
                    "Payment gateway declined partial refund for settled invoice #INV-9042."
                ),
                "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-e457b5a2e4d86bd1-01",
            },
            {
                "span_id": "9f21c3a8d1b4e502",
                "parent_span_id": "b7ad6b7169203331",
                "name": "tools/call create_support_ticket",
                "mcp.method.name": "tools/call",
                "gen_ai.tool.name": "create_support_ticket",
                "duration_ms": 86.9,
                "status": "OK",
                "is_error": False,
                "http_status": 200,
                "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-9f21c3a8d1b4e502-01",
            },
        ],
    },
    {
        "trace_id": "80f198ee56343ba864fe8b2a57d3eff7",
        "session_id": "sess_demo_repo_02",
        "server_name": "filesystem-mcp",
        "client_name": "cursor",
        "protocol_version": "2025-11-25",
        "span_count": 3,
        "error_count": 1,
        "duration_ms": 149.1,
        "spans": [
            {
                "span_id": "e457b5a2e4d86bd2",
                "parent_span_id": None,
                "name": "resources/read file:///workspace/pyproject.toml",
                "mcp.method.name": "resources/read",
                "duration_ms": 14.3,
                "status": "OK",
                "is_error": False,
                "http_status": 200,
                "traceparent": "00-80f198ee56343ba864fe8b2a57d3eff7-e457b5a2e4d86bd2-01",
            },
            {
                "span_id": "53995c3f42cd8ad8",
                "parent_span_id": "e457b5a2e4d86bd2",
                "name": "tools/call search_files",
                "mcp.method.name": "tools/call",
                "gen_ai.tool.name": "search_files",
                "duration_ms": 92.6,
                "status": "OK",
                "is_error": False,
                "http_status": 200,
                "traceparent": "00-80f198ee56343ba864fe8b2a57d3eff7-53995c3f42cd8ad8-01",
            },
            {
                "span_id": "a2fb4a1d1a96d312",
                "parent_span_id": "53995c3f42cd8ad8",
                "name": "tools/call read_file",
                "mcp.method.name": "tools/call",
                "gen_ai.tool.name": "read_file",
                "duration_ms": 42.2,
                "status": "ERROR",
                "is_error": True,
                "http_status": 200,
                "jsonrpc_error_code": -32602,
                "error_type": "jsonrpc_invalid_params",
                "error_message": "Path outside allowed workspace roots.",
                "traceparent": "00-80f198ee56343ba864fe8b2a57d3eff7-a2fb4a1d1a96d312-01",
            },
        ],
    },
]

_SAMPLE_ANALYTICS: dict[str, Any] = {
    "dataset": "curated-read-only-demo",
    "privacy_note": (
        "Static sample dataset served in-memory by mcp.superqode.dev. "
        "Zero user traces are collected or stored remotely."
    ),
    "total_traces": 2,
    "total_spans": 7,
    "error_spans": 2,
    "silent_http_200_is_error_spans": 1,
    "error_rate_pct": 28.57,
    "latency_ms": {
        "p50": 64.5,
        "p75": 92.6,
        "p95": 312.8,
    },
    "top_tools": [
        {"tool": "refund_order", "calls": 1, "errors": 1, "avg_ms": 312.8},
        {"tool": "search_files", "calls": 1, "errors": 0, "avg_ms": 92.6},
        {"tool": "create_support_ticket", "calls": 1, "errors": 0, "avg_ms": 86.9},
        {"tool": "get_order", "calls": 1, "errors": 0, "avg_ms": 64.5},
        {"tool": "read_file", "calls": 1, "errors": 1, "avg_ms": 42.2},
    ],
}


def _safe_split_command(server_command: str) -> list[str]:
    raw = (server_command or "").strip()
    if not raw:
        return ["npx", "-y", "@modelcontextprotocol/server-filesystem", "."]
    try:
        parts = shlex.split(raw)
        return (
            parts[:12] if parts else ["npx", "-y", "@modelcontextprotocol/server-filesystem", "."]
        )
    except ValueError:
        return ["npx", "-y", "@modelcontextprotocol/server-filesystem", "."]


def _build_setup_snippets(client: str, server_command: str) -> dict[str, Any]:
    normalized_client = (client or "claude-desktop").strip().lower()
    cmd_parts = _safe_split_command(server_command)
    wrapped_args = ["wrap", "--name", "my-mcp", "--", *cmd_parts]
    cli_wrap = "supertrace " + " ".join(shlex.quote(p) for p in wrapped_args)

    mcp_json_entry = {
        "mcpServers": {
            "my-traced-server": {
                "command": "supertrace",
                "args": wrapped_args,
            },
            "supertrace": {
                "command": "supertrace",
                "args": ["mcp-server"],
            },
        }
    }

    python_sdk = (
        "from superqode.supertrace import wrap_mcp_server\n\n"
        "# Wrap any FastMCP or official Python MCP SDK server in one line:\n"
        "wrap_mcp_server(mcp, server_name='my-mcp')"
    )

    install_commands = {
        "curl_one_liner": "curl -fsSL https://superqode.dev/install.sh | bash -s -- --supertrace",
        "uvx_zero_install_ui": "uvx --from superqode supertrace ui",
        "uvx_zero_install_wrap": "uvx --from superqode " + cli_wrap,
        "local_otlp_endpoint": "http://127.0.0.1:4319/v1/traces",
        "local_ui_url": "http://127.0.0.1:4319",
    }

    client_guides: dict[str, dict[str, Any]] = {
        "claude-desktop": {
            "config_path": "~/Library/Application Support/Claude/claude_desktop_config.json",
            "config": mcp_json_entry,
        },
        "cursor": {
            "config_path": ".cursor/mcp.json",
            "config": mcp_json_entry,
        },
        "claude-code": {
            "command": f"claude mcp add supertrace -- supertrace mcp-server",
            "wrap_command": f"claude mcp add my-traced-server -- {cli_wrap}",
        },
        "codex": {
            "command": "codex mcp add supertrace -- supertrace mcp-server",
            "wrap_command": f"codex mcp add my-traced-server -- {cli_wrap}",
        },
        "superqode": {
            "command": "sq trace ui",
            "macos_tab": "Open the SuperTrace tab in the SuperQode macOS app",
        },
        "python-sdk": {
            "snippet": python_sdk,
        },
    }

    selected = client_guides.get(normalized_client, client_guides["claude-desktop"])
    return {
        "client": normalized_client if normalized_client in client_guides else "claude-desktop",
        "supported_clients": sorted(client_guides.keys()),
        "install": install_commands,
        "wrap_command": cli_wrap,
        "client_setup": selected,
        "python_sdk": python_sdk,
    }


def build_supertrace_demo(
    mode: str = "overview",
    client: str = "claude-desktop",
    server_command: str = "",
) -> dict[str, Any]:
    """Return a stateless, read-only SuperTrace demo or local setup payload."""
    normalized_mode = (mode or "overview").strip().lower()
    if normalized_mode not in {"overview", "traces", "errors", "setup"}:
        normalized_mode = "overview"

    setup = _build_setup_snippets(client=client, server_command=server_command)
    error_spans = [
        {
            "trace_id": t["trace_id"],
            "server_name": t["server_name"],
            "client_name": t["client_name"],
            **s,
        }
        for t in _SAMPLE_TRACES
        for s in t["spans"]
        if s.get("is_error")
    ]

    if normalized_mode == "traces":
        return {
            "summary": (
                "Curated read-only SuperTrace MCP sample traces (2 traces, 7 spans, "
                "OTel MCP semantic conventions + _meta.traceparent). "
                "Run `supertrace ui` locally to inspect your own real MCP traffic."
            ),
            "data": {
                "mode": "traces",
                "analytics": _SAMPLE_ANALYTICS,
                "traces": _SAMPLE_TRACES,
            },
        }

    if normalized_mode == "errors":
        return {
            "summary": (
                f"Found {len(error_spans)} sample MCP failures, including 1 silent HTTP 200 "
                "`result.isError=true` tool failure (`refund_order`). "
                "SuperTrace catches both JSON-RPC errors and HTTP 200 tool failures locally."
            ),
            "data": {
                "mode": "errors",
                "error_count": len(error_spans),
                "errors": error_spans,
            },
        }

    if normalized_mode == "setup":
        return {
            "summary": (
                f"Local-first SuperTrace setup for `{setup['client']}`. "
                "All traces stay in `~/.superqode/supertrace/traces.db` with zero cloud lock-in."
            ),
            "data": {
                "mode": "setup",
                **setup,
            },
        }

    return {
        "summary": (
            "SuperTrace is SuperQode's open-source, local-first OpenTelemetry MCP "
            "observability engine (local SQLite, OTLP receiver on :4319, dark trace waterfall UI, "
            "stdio wrap, HTTP proxy, Python SDK, and local `supertrace mcp-server`). "
            "This hosted `supertrace_demo` tool serves a read-only sample dataset and setup "
            "generator so zero user data ever leaves your machine."
        ),
        "data": {
            "mode": "overview",
            "analytics": _SAMPLE_ANALYTICS,
            "sample_errors": error_spans,
            "setup": setup,
            "available_modes": ["overview", "traces", "errors", "setup"],
            "docs_url": "https://superqode.dev/supergauge#supertrace",
        },
    }


__all__ = ["build_supertrace_demo"]
