"""Top-level ``sq trace`` / ``superqode trace`` CLI for local-first MCP observability.

Works with ANY MCP server or client (zero SuperQode lock-in):
- ``sq trace ui``: Launch localhost observability dashboard + OTLP/HTTP receiver
- ``sq trace wrap -- <cmd>``: Zero-code stdio MCP wrapper
- ``sq trace proxy --target <url>``: Zero-code Streamable HTTP MCP reverse proxy
- ``sq trace mcp``: Terminal analytics (volume, failure rate, P50/P75/P95 latency)
- ``sq trace import <file.json>``: Import standard OTLP JSON traces
- ``sq trace export``: Export metadata-only (or full) standard OTLP JSON
- ``sq trace clear``: Clear local trace store
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import webbrowser

import click
from rich.console import Console
from rich.table import Table

from superqode.supertrace import (
    SuperTraceStore,
    export_otlp_json,
    get_default_store,
    ingest_otlp_payload,
)


def _resolve_store(db: str | None) -> SuperTraceStore:
    return SuperTraceStore(db) if db else get_default_store()


@click.group(name="trace")
def trace() -> None:
    """SuperTrace: local-first OpenTelemetry MCP tracer and dashboard."""


@trace.command("ui")
@click.option("--host", default="127.0.0.1", show_default=True, help="Loopback bind host.")
@click.option("--port", default=4319, type=int, show_default=True, help="HTTP UI + OTLP port.")
@click.option("--no-open", is_flag=True, help="Do not automatically open the browser.")
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_ui(host: str, port: int, no_open: bool, db: str | None) -> None:
    """Launch the local SuperTrace MCP observability UI + OTLP receiver."""
    import uvicorn

    from superqode.supertrace.server import build_ui_app

    store = _resolve_store(db)
    app = build_ui_app(store=store)
    url = f"http://{host}:{port}"
    console = Console(stderr=True)
    console.print(
        f"[bold green]SuperTrace MCP Observability[/bold green] running at [cyan]{url}[/cyan]"
    )
    console.print(f"  OTLP/HTTP receiver: [cyan]{url}/v1/traces[/cyan]")
    console.print(f"  Local SQLite store: [dim]{store.db_path}[/dim]")
    console.print(
        f"  Tip: [dim]export OTEL_EXPORTER_OTLP_ENDPOINT={url}[/dim] or "
        "[dim]sq trace wrap -- <mcp-server-cmd>[/dim]"
    )
    if not no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    uvicorn.run(app, host=host, port=port, log_level="warning")


@trace.command(
    "wrap",
    context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
)
@click.option("--server", "server_name", default=None, help="Display name for the MCP server.")
@click.option(
    "--client", "client_name", default="mcp-client", show_default=True, help="Client label."
)
@click.option("--db", default=None, help="Override local SQLite trace database path.")
@click.argument("command", nargs=-1, type=click.UNPROCESSED)
def trace_wrap(
    server_name: str | None,
    client_name: str,
    db: str | None,
    command: tuple[str, ...],
) -> None:
    """Wrap any stdio MCP server with zero code changes (``sq trace wrap -- <cmd>``)."""
    from superqode.supertrace.wrap import run_stdio_wrapper

    cmd = list(command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        raise click.UsageError(
            "Provide an MCP server command after --, e.g. sq trace wrap -- npx ..."
        )

    store = _resolve_store(db)
    exit_code = asyncio.run(
        run_stdio_wrapper(
            cmd,
            server_name=server_name,
            client_name=client_name,
            store=store,
        )
    )
    sys.exit(exit_code)


@trace.command("proxy")
@click.option("--target", required=True, help="Upstream Streamable HTTP MCP server URL.")
@click.option("--host", default="127.0.0.1", show_default=True, help="Local listen host.")
@click.option("--port", default=8787, type=int, show_default=True, help="Local listen port.")
@click.option("--server", "server_name", default=None, help="Display name for the MCP server.")
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_proxy(
    target: str,
    host: str,
    port: int,
    server_name: str | None,
    db: str | None,
) -> None:
    """Proxy any Streamable HTTP MCP server and record local OTel spans."""
    import uvicorn

    from superqode.supertrace.proxy import build_proxy_app

    store = _resolve_store(db)
    app = build_proxy_app(target, server_name=server_name, store=store)
    console = Console(stderr=True)
    console.print(
        f"[bold green]SuperTrace MCP HTTP Proxy[/bold green] "
        f"[cyan]http://{host}:{port}[/cyan] -> [cyan]{target}[/cyan]"
    )
    console.print(f"  Local SQLite store: [dim]{store.db_path}[/dim]")
    uvicorn.run(app, host=host, port=port, log_level="warning")


@trace.command("mcp")
@click.option("--server", default=None, help="Filter by server name.")
@click.option(
    "--limit", default=20, type=int, show_default=True, help="Max tools/spans to display."
)
@click.option("--json", "as_json", is_flag=True, help="Emit raw JSON analytics.")
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_mcp(server: str | None, limit: int, as_json: bool, db: str | None) -> None:
    """Show local MCP observability analytics (volume, errors, P50/P75/P95 latency)."""
    store = _resolve_store(db)
    data = store.analytics(server=server)
    if as_json:
        click.echo(json.dumps(data, indent=2))
        return

    console = Console()
    s = data["summary"]
    console.print(
        f"[bold]SuperTrace MCP Analytics[/bold]  "
        f"calls=[cyan]{s['total_calls']}[/cyan]  "
        f"errors=[red]{s['errors']}[/red] ({s['error_rate']}%, {s['http200_errors']} on HTTP 200)  "
        f"p50=[green]{s['p50_ms']}ms[/green]  "
        f"p75=[blue]{s['p75_ms']}ms[/blue]  "
        f"p95=[yellow]{s['p95_ms']}ms[/yellow]  "
        f"monty=[magenta]{s['code_mode_calls']}[/magenta]"
    )

    tools = data["tools"][:limit]
    if not tools:
        console.print(
            "[dim]No MCP tool calls recorded yet. Run `sq trace ui` or `sq trace wrap -- <cmd>`.[/dim]"
        )
        return

    table = Table(title="MCP Tools Performance", show_lines=False)
    table.add_column("Tool", style="bold magenta")
    table.add_column("Calls", justify="right")
    table.add_column("Errors", justify="right")
    table.add_column("Err %", justify="right")
    table.add_column("P50 (ms)", justify="right")
    table.add_column("P75 (ms)", justify="right")
    table.add_column("P95 (ms)", justify="right")
    table.add_column("Top Error", style="red")
    for row in tools:
        table.add_row(
            row["tool"],
            str(row["calls"]),
            str(row["errors"]),
            f"{row['error_rate']}%",
            str(row["p50_ms"]),
            str(row["p75_ms"]),
            str(row["p95_ms"]),
            row["top_error"] or "-",
        )
    console.print(table)


@trace.command("import")
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_import(path: Path, db: str | None) -> None:
    """Import a standard OpenTelemetry OTLP JSON trace file into SuperTrace."""
    store = _resolve_store(db)
    payload = json.loads(path.read_text(encoding="utf-8"))
    spans = ingest_otlp_payload(payload, source="import")
    count = store.record_many(spans)
    click.echo(f"Imported {count} spans from {path} into {store.db_path}")


@trace.command("export")
@click.option("--out", "out_path", type=click.Path(dir_okay=False, path_type=Path), default=None)
@click.option(
    "--include-payloads",
    is_flag=True,
    help="Include local tool input/output previews (metadata-only by default).",
)
@click.option("--limit", default=2000, type=int, show_default=True)
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_export(out_path: Path | None, include_payloads: bool, limit: int, db: str | None) -> None:
    """Export local SuperTrace MCP spans as standard OTLP/HTTP JSON."""
    store = _resolve_store(db)
    spans = store.list_spans(limit=limit)
    payload = export_otlp_json(spans, include_payloads=include_payloads)
    text = json.dumps(payload, indent=2)
    if out_path:
        out_path.write_text(text, encoding="utf-8")
        click.echo(f"Exported {len(spans)} spans to {out_path}")
    else:
        click.echo(text)


def _parse_since(value: str | None) -> float | None:
    if not value:
        return None
    s = value.strip().lower()
    if s in {"all", "0"}:
        return None
    units = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}
    if s[-1] in units:
        try:
            return float(s[:-1]) * units[s[-1]]
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


@trace.command("search")
@click.option("--tool", default=None, help="Filter by MCP tool name.")
@click.option("--server", default=None, help="Filter by MCP server name.")
@click.option(
    "--status", type=click.Choice(["all", "ok", "error"]), default="all", show_default=True
)
@click.option(
    "--error-type",
    "error_type",
    default=None,
    help="Filter by error.type (e.g. tool_error, rate_limited).",
)
@click.option("--since", default=None, help="Time window (e.g. 15m, 1h, 24h, 7d).")
@click.option(
    "--query", "-q", default=None, help="Keyword search across name, tool, server, error, trace_id."
)
@click.option("--limit", default=30, type=int, show_default=True)
@click.option("--json", "as_json", is_flag=True, help="Emit raw JSON spans.")
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_search(
    tool: str | None,
    server: str | None,
    status: str,
    error_type: str | None,
    since: str | None,
    query: str | None,
    limit: int,
    as_json: bool,
    db: str | None,
) -> None:
    """Search local MCP spans from the CLI (like ``vercel traces search``)."""
    store = _resolve_store(db)
    spans = store.list_spans(
        limit=limit,
        tool=tool,
        server=server,
        status=status,
        search=query,
        since_seconds=_parse_since(since),
    )
    if error_type:
        spans = [s for s in spans if s.error_type == error_type]
    if as_json:
        click.echo(json.dumps([s.to_dict() for s in spans], indent=2))
        return

    console = Console()
    if not spans:
        console.print("[dim]No matching MCP spans found.[/dim]")
        return
    table = Table(title=f"MCP Spans ({len(spans)})", show_lines=False)
    table.add_column("Status")
    table.add_column("Method", style="dim")
    table.add_column("Tool / Target", style="bold magenta")
    table.add_column("Server")
    table.add_column("Latency", justify="right")
    table.add_column("Error", style="red")
    table.add_column("Trace ID", style="dim")
    for s in spans:
        table.add_row(
            "[red]ERROR[/red]" if s.status == "error" else "[green]OK[/green]",
            s.mcp_method or s.name,
            s.tool_name or s.resource_uri or s.prompt_name or "-",
            s.server_name or "-",
            f"{s.duration_ms:.1f}ms",
            s.error_type or "-",
            s.trace_id[:12],
        )
    console.print(table)


@trace.command("mcp-server")
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_mcp_server(db: str | None) -> None:
    """Run SuperTrace itself as a local stdio MCP server for Trace-Driven Development."""
    from superqode.supertrace.sdk import build_supertrace_mcp_server

    store = _resolve_store(db)
    server = build_supertrace_mcp_server(store=store)
    server.run(transport="stdio")


@trace.command("clear")
@click.option("--db", default=None, help="Override local SQLite trace database path.")
def trace_clear(db: str | None) -> None:
    """Clear all local SuperTrace MCP spans."""
    store = _resolve_store(db)
    deleted = store.clear()
    click.echo(f"Deleted {deleted} spans from {store.db_path}")
