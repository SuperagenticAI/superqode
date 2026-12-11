"""
SuperQode Server Commands.

Start various SuperQode servers:
- Web server for browser-based TUI
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import click

from superqode.systemone.cli import decision_options, apply_selection, credential_status
from rich.console import Console

from superqode.enterprise import require_enterprise

console = Console()


@click.group()
@click.pass_context
@decision_options
def serve(ctx: click.Context, decision_provider, decision_model, reviewed_policy):
    """Server commands for IDE and web integration."""
    apply_selection(decision_provider, decision_model, reviewed_policy)
    if ctx.invoked_subcommand in {
        "api",
        "harness",
        "acp",
        "a2a",
        "uhp",
        "optimize",
        "jev",
        "decisions",
    }:
        return
    if not require_enterprise("Server integrations"):
        raise SystemExit(1)


@serve.command("optimize")
@click.option("--upstream", required=True, envvar="SUPERQODE_GATEWAY_UPSTREAM")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8787, show_default=True, type=int)
@click.option(
    "--mode",
    type=click.Choice(["shadow", "enforce"]),
    default="shadow",
    show_default=True,
)
@click.option("--threshold", default=0.30, show_default=True, type=click.FloatRange(0.0, 1.0))
@click.option("--jev-timeout-ms", default=1500, show_default=True, type=click.IntRange(min=1))
@click.option("--turn-ttl", default=1800, show_default=True, type=click.IntRange(min=1))
@click.option(
    "--upstream-key-env",
    default="",
    help="Environment variable containing the upstream provider API key",
)
@click.option(
    "--upstream-key-header",
    type=click.Choice(["auto", "authorization", "x-api-key", "x-goog-api-key"]),
    default="auto",
    show_default=True,
    help="Authentication header; auto recognizes api.anthropic.com",
)
@click.option("--allow-remote", is_flag=True, help="Allow binding outside localhost")
def serve_optimize(
    upstream: str,
    host: str,
    port: int,
    mode: str,
    threshold: float,
    jev_timeout_ms: int,
    turn_ttl: int,
    upstream_key_env: str,
    upstream_key_header: str,
    allow_remote: bool,
):
    """Run the local multi-protocol Jev Tool Routing gateway."""
    import os

    is_loopback = host in {"127.0.0.1", "localhost", "::1"}
    if not is_loopback and not allow_remote:
        raise click.ClickException("Use --allow-remote to bind outside localhost.")
    if upstream_key_env and not os.environ.get(upstream_key_env, "").strip():
        raise click.ClickException(f"{upstream_key_env} is not set")

    try:
        import uvicorn
    except ImportError as exc:
        raise click.ClickException(
            "Tool gateway dependencies are missing; reinstall superqode"
        ) from exc

    from superqode.systemone.tool_router import ToolRoutingSettings, build_tool_router
    from superqode.tool_gateway import (
        GatewayConfig,
        ToolRequestRouter,
        TurnPlanCache,
        create_tool_gateway_app,
    )

    settings = ToolRoutingSettings(
        mode=mode,
        threshold=threshold,
        timeout_ms=jev_timeout_ms,
    )
    router = build_tool_router(settings)
    request_router = (
        ToolRequestRouter(router, cache=TurnPlanCache(ttl_seconds=turn_ttl)) if router else None
    )
    if request_router is None:
        console.print(
            f"[yellow]{credential_status()[0].api_key_env} is not set; starting in transparent passthrough mode.[/yellow]"
        )
    api_key = os.environ.get(upstream_key_env, "").strip() if upstream_key_env else ""
    try:
        app = create_tool_gateway_app(
            GatewayConfig(
                upstream=upstream,
                upstream_api_key=api_key,
                upstream_api_key_header=upstream_key_header,
            ),
            request_router,
        )
    except (RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    console.print(f"[cyan]SuperQode SystemOne Tool Routing: http://{host}:{port}/v1[/cyan]")
    console.print(f"[dim]Upstream: {upstream} · routing: {mode if router else 'passthrough'}[/dim]")
    if allow_remote:
        console.print(
            "[yellow]Remote gateway enabled; protect this endpoint and its keys.[/yellow]"
        )
    uvicorn.run(app, host=host, port=port, log_level="info")


@serve.command("jev")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8080, envvar="PORT", show_default=True, type=int)
@click.option("--jev-timeout-ms", default=1500, show_default=True, type=click.IntRange(min=1))
@click.option("--allow-remote", is_flag=True, help="Allow binding outside localhost")
def serve_jev(host: str, port: int, jev_timeout_ms: int, allow_remote: bool) -> None:
    """Serve the Jev Tool Routing HTTP API and MCP endpoint.

    HTTP clients use POST /v1/route-tools. MCP clients use /mcp. Remote
    binds require SUPERQODE_JEV_SERVICE_TOKEN in addition to TYPESAFE_API_KEY.
    """
    import os

    is_loopback = host in {"127.0.0.1", "localhost", "::1"}
    if not is_loopback and not allow_remote:
        raise click.ClickException("Use --allow-remote to bind outside localhost.")
    if not credential_status()[1]:
        raise click.ClickException(f"{credential_status()[0].api_key_env} is required")
    token = os.getenv("SUPERQODE_JEV_SERVICE_TOKEN", "").strip()
    if not is_loopback and not token:
        raise click.ClickException("SUPERQODE_JEV_SERVICE_TOKEN is required for a remote bind")

    import uvicorn

    from superqode.jev_tools.service import RoutingCoordinator, create_jev_service_app

    try:
        coordinator = RoutingCoordinator(timeout_ms=jev_timeout_ms)
        app = create_jev_service_app(coordinator=coordinator, token=token)
    except (RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(f"[cyan]SystemOne Tool Routing API: http://{host}:{port}/v1/route-tools[/cyan]")
    console.print(f"[cyan]SystemOne Tool Routing MCP: http://{host}:{port}/mcp[/cyan]")
    uvicorn.run(app, host=host, port=port, log_level="info")


@serve.command("web")
@click.option("--port", "-p", default=8080, help="Port for web server (default: 8080)")
@click.option("--host", "-h", default="127.0.0.1", help="Host to bind to (default: 127.0.0.1)")
@click.option("--project", type=click.Path(exists=True), default=".", help="Project root directory")
@click.option("--no-open", is_flag=True, help="Don't open browser automatically")
@click.option(
    "--allow-remote",
    is_flag=True,
    help="Allow binding to non-loopback hosts such as 0.0.0.0",
)
@click.option("--token", default=None, help="Use a specific web access token")
def serve_web(
    port: int,
    host: str,
    project: str,
    no_open: bool,
    allow_remote: bool,
    token: Optional[str],
):
    """Start the web server for browser-based TUI.

    Run SuperQode's TUI interface in your web browser.

    Examples:

        superqode serve web                  # Start on localhost:8080

        superqode serve web -p 3000          # Use custom port

        superqode serve web -h 0.0.0.0 --allow-remote
    """
    from superqode.server import start_server

    project_root = Path(project).resolve()

    console.print(f"[cyan]Starting SuperQode web server on http://{host}:{port}[/cyan]")
    if allow_remote:
        console.print("[yellow]Remote web serving enabled. Use only on trusted networks.[/yellow]")

    try:
        start_server(
            host=host,
            port=port,
            project_path=project_root,
            require_auth=True,
            auth_token=token,
            allow_remote=allow_remote,
            open_browser=not no_open,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


@serve.command("harness")
@click.option("--spec", "spec_path", type=click.Path(exists=True, path_type=Path), default=None)
@click.option("--dir", "harness_dir", type=click.Path(path_type=Path), default=None)
@click.option("--http", is_flag=True, help="Serve over streamable HTTP instead of stdio")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8765, show_default=True, type=int)
def serve_harness(
    spec_path: Optional[Path], harness_dir: Optional[Path], http: bool, host: str, port: int
):
    """Expose HarnessSpec workflows as MCP tools.

    This is a friendly alias over `superqode mcp`; use --spec for one harness
    file or --dir for a directory of harness specs.
    """
    from superqode.mcp.harness_server import run_server

    if spec_path and harness_dir:
        raise click.ClickException("Pass either --spec or --dir, not both.")
    if spec_path:
        console.print(f"[cyan]Serving harness MCP tools from {spec_path.parent}[/cyan]")
        console.print(f"[dim]Use harness name: {spec_path.stem}[/dim]")
        run_server("http" if http else "stdio", host, port, str(spec_path.parent))
        return
    console.print(
        f"[cyan]Serving harness MCP tools from {harness_dir or 'default harness directories'}[/cyan]"
    )
    run_server("http" if http else "stdio", host, port, str(harness_dir) if harness_dir else None)


@serve.command("acp")
@click.option(
    "--harness",
    "harness_ref",
    default="",
    envvar="SUPERQODE_ACP_HARNESS",
    help="Pin a catalog harness, for example strands, without creating a spec file",
)
@click.option("--spec", "spec_path", type=click.Path(exists=True, path_type=Path), default=None)
@click.option(
    "--dir", "harness_dir", type=click.Path(file_okay=False, path_type=Path), default=None
)
@click.option("--provider", default="", envvar="SUPERQODE_ACP_PROVIDER")
@click.option("--model", default="", envvar="SUPERQODE_ACP_MODEL")
@click.option(
    "--protocol-version",
    type=click.Choice(["auto", "1", "2"]),
    default="auto",
    show_default=True,
    help="Serve both ACP versions, or restrict new connections to one version",
)
@click.option(
    "--mode",
    "approval_mode",
    type=click.Choice(["auto", "ask"]),
    default="auto",
    envvar="SUPERQODE_ACP_MODE",
    show_default=True,
    help="Approval mode: 'auto' runs Workbench without prompts except for destructive actions; 'ask' prompts for all approvals.",
)
def serve_acp(
    spec_path: Optional[Path],
    harness_dir: Optional[Path],
    provider: str,
    model: str,
    harness_ref: str,
    protocol_version: str = "auto",
    approval_mode: str = "auto",
):
    """Run SuperQode's Workbench harness as an ACP agent on stdio (Zed, JetBrains, Neovim, ...).

    Defaults to the Workbench harness in ``auto`` mode (no permission prompts
    unless a command or write is destructive). Pass ``--mode ask`` to prompt
    for all tool approvals, or ``--spec`` / ``--harness`` to override.
    """
    import asyncio

    from superqode.acp.server import run_acp_server

    if sum(bool(value) for value in (spec_path, harness_dir, harness_ref)) > 1:
        raise click.ClickException("Pass only one of --harness, --spec or --dir.")
    if harness_ref:
        from superqode.harness.catalog import resolve_harness

        try:
            resolve_harness(harness_ref)
        except (ValueError, FileNotFoundError) as exc:
            raise click.ClickException(str(exc)) from exc
    # stdout carries JSON-RPC, so any human-facing output must go to stderr.
    click.echo(
        f"SuperQode ACP agent listening on stdio (harness={harness_ref or 'workbench'}, mode={approval_mode})",
        err=True,
    )
    try:
        asyncio.run(
            run_acp_server(
                spec_path=spec_path,
                harness_dir=harness_dir,
                harness=harness_ref,
                provider=provider,
                model=model,
                protocol_version=protocol_version,
                approval_mode=approval_mode,
            )
        )
    except KeyboardInterrupt:
        pass


@serve.command("a2a")
@click.option("--spec", "spec_path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--provider", default="openai", envvar="SUPERQODE_PROVIDER", show_default=True)
@click.option(
    "--model", "model_name", default="gpt-5.4", envvar="SUPERQODE_MODEL", show_default=True
)
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8000, show_default=True, type=int)
@click.option(
    "--public-url", default=None, help="Public A2A interface URL advertised in the Agent Card"
)
@click.option(
    "--working-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=Path("."),
)
@click.option(
    "--harness-store",
    "--store",
    "store_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=Path(".superqode/a2a/store.sqlite3"),
    show_default=True,
    help="SQLite store for SuperQode sessions, runs, events, and evidence",
)
@click.option(
    "--task-store",
    "task_store_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=Path(".superqode/a2a/tasks.sqlite3"),
    show_default=True,
    help="SQLite store for A2A task lookup, listing, and restart recovery",
)
@click.option(
    "--no-task-store",
    is_flag=True,
    help=(
        "Keep A2A task records in memory. Suitable where responses are "
        "immediate and the filesystem does not survive a deploy."
    ),
)
@click.option("--token", envvar="SUPERQODE_A2A_TOKEN", help="Bearer token for A2A operations")
@click.option("--allow-remote", is_flag=True, help="Allow binding outside localhost")
@click.option(
    "--expose-harness",
    is_flag=True,
    help=(
        "Serve the harness skill on a remote bind. Requires --spec, because the "
        "bound spec decides what an accepted request may do."
    ),
)
@click.option(
    "--export-agent-card",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the runtime Agent Card to a JSON file and exit",
)
@click.option(
    "--anonymous-per-minute",
    type=int,
    default=None,
    help=(
        "Requests per minute allowed for a caller with no credential "
        "(default 10). Zero removes the ceiling. A conformance suite sends "
        "hundreds of requests and is throttled by the default."
    ),
)
@click.option(
    "--keyed-per-minute",
    type=int,
    default=None,
    help="Requests per minute allowed for a caller presenting a valid key (default 60).",
)
@click.option(
    "--global-per-day",
    type=int,
    default=None,
    help="Requests per day across every caller (default 5000). Zero removes the ceiling.",
)
@click.option(
    "--credit-store",
    type=click.Path(path_type=Path),
    help="Authoritative hosted task credit database",
)
@click.option(
    "--paid-harness",
    is_flag=True,
    help="Require customer skill entitlement and durable credit admission",
)
@click.option(
    "--task-credits",
    default=1,
    type=click.IntRange(min=1),
    help="Bounded hosted task credit tariff",
)
@click.option(
    "--no-understand",
    is_flag=True,
    help="Disable model-backed shortlist query interpretation (keeps public host strictly zero-LLM).",
)
@click.option(
    "--max-request-bytes",
    type=click.IntRange(min=0, max=16_000_000),
    default=None,
    envvar="SUPERQODE_A2A_MAX_REQUEST_BYTES",
    help="Pre-parse HTTP request body size cap in bytes (default 262144; 0 disables).",
)
@click.option(
    "--supergauge-extension",
    is_flag=True,
    help="Enable independent SuperGauge record audit/exchange over A2A.",
)
def serve_a2a(
    spec_path: Optional[Path],
    provider: str,
    model_name: str,
    host: str,
    port: int,
    public_url: Optional[str],
    working_dir: Path,
    store_path: Path,
    task_store_path: Path,
    no_task_store: bool,
    token: Optional[str],
    allow_remote: bool,
    expose_harness: bool,
    export_agent_card: Optional[Path],
    anonymous_per_minute: Optional[int],
    keyed_per_minute: Optional[int],
    global_per_day: Optional[int],
    credit_store: Optional[Path],
    paid_harness: bool,
    task_credits: int,
    no_understand: bool,
    max_request_bytes: Optional[int],
    supergauge_extension: bool,
):
    """Expose a HarnessSpec as an A2A 1.0 HTTP+JSON agent."""
    import asyncio

    from superqode.a2a import create_a2a_server
    from superqode.a2a.keys import SECRET_ENV as KEY_SECRET_ENV
    from superqode.a2a.keys import resolve_secret as resolve_key_secret

    is_loopback = host in {"127.0.0.1", "localhost", "::1"}
    if not is_loopback and not allow_remote:
        raise click.ClickException("Use --allow-remote to bind outside localhost.")
    key_secret = resolve_key_secret()
    if paid_harness and (credit_store is None or not key_secret):
        raise click.ClickException(
            "--paid-harness requires --credit-store and SUPERQODE_A2A_KEY_SECRET."
        )

    # A remote endpoint shares one token among every caller, so the harness
    # skill would hand all of them the same working directory with whatever
    # the bound spec permits.  The default template allows shell and writes
    # with sandbox "local", which is no isolation at all.  Remote binds
    # therefore serve the shortlist skill only unless asked otherwise, and
    # asking requires naming the spec so the policy is a deliberate choice.
    harness_skill_enabled = True
    if not is_loopback:
        if expose_harness and spec_path is None:
            raise click.ClickException(
                "--expose-harness requires --spec. Serving the default coding "
                "harness remotely would allow shell access and writes with no "
                "sandbox isolation."
            )
        harness_skill_enabled = expose_harness
        if harness_skill_enabled and not token and not (paid_harness and key_secret):
            # The harness runs work and spends money, so it is never anonymous.
            raise click.ClickException(
                "Serving the harness remotely requires --token or SUPERQODE_A2A_TOKEN."
            )
        if not harness_skill_enabled:
            console.print(
                "[yellow]Remote bind: serving public Factory, SuperGauge, and shortlist skills only. "
                "Pass --expose-harness with --spec to also run harnesses.[/yellow]"
            )
            if not token and not key_secret:
                console.print(
                    "[yellow]No credential configured: every caller is anonymous. "
                    f"Set {KEY_SECRET_ENV} to accept customer keys.[/yellow]"
                )
    elif expose_harness:
        console.print(
            "[yellow]--expose-harness only affects remote binds; loopback already "
            "serves the harness skill.[/yellow]"
        )
    advertised_url = public_url or f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}"
    if not is_loopback and not public_url:
        console.print(
            "[yellow]No --public-url supplied; the Agent Card advertises a loopback URL.[/yellow]"
        )

    understand_env = os.environ.get("SUPERQODE_A2A_UNDERSTAND_REQUESTS", "").strip().lower()
    understand_requests = not no_understand and understand_env not in {"0", "false", "no", "off"}

    try:
        server = asyncio.run(
            create_a2a_server(
                supergauge_extension_enabled=supergauge_extension,
                spec=spec_path,
                server_url=advertised_url,
                provider=provider,
                model=model_name,
                working_directory=working_dir.resolve(),
                store_path=store_path,
                task_store_path=None if no_task_store else task_store_path,
                bearer_token=token,
                key_secret=key_secret,
                harness_skill_enabled=harness_skill_enabled,
                anonymous_per_minute=anonymous_per_minute,
                keyed_per_minute=keyed_per_minute,
                global_per_day=global_per_day,
                credit_store_path=credit_store,
                require_harness_entitlement=paid_harness,
                harness_credit_cost=task_credits,
                understand_requests=understand_requests,
                max_request_bytes=max_request_bytes,
            )
        )
    except (RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    if export_agent_card is not None:
        export_agent_card.parent.mkdir(parents=True, exist_ok=True)
        export_agent_card.write_text(server.agent_card_json(), encoding="utf-8")
        console.print(f"[green]Wrote Agent Card to {export_agent_card}[/green]")
        return

    console.print(f"[cyan]Serving SuperQode A2A 1.0 on http://{host}:{port}[/cyan]")
    console.print("[dim]Agent Card: /.well-known/agent-card.json[/dim]")
    try:
        server.run(host=host, port=port)
    except KeyboardInterrupt:
        console.print("\n[dim]A2A server stopped.[/dim]")


@serve.command("uhp")
@click.option("--spec", "spec_path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--provider", default="openai", envvar="SUPERQODE_PROVIDER", show_default=True)
@click.option(
    "--model",
    "model_name",
    default="",
    envvar="SUPERQODE_MODEL",
    help="Default model id advertised and used",
)
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8787, show_default=True, type=int)
@click.option(
    "--working-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=Path("."),
)
@click.option(
    "--api-key",
    envvar="SUPERQODE_UHP_API_KEY",
    default=None,
    help="Bearer token. Required with --allow-remote. Catalog GETs stay public.",
)
@click.option("--allow-remote", is_flag=True, help="Allow binding outside localhost")
@click.option(
    "--public-catalog",
    is_flag=True,
    help="Serve the harness catalog without a bearer. Architecture section 5 allows\n    only discovery unauthenticated, so this leaves the bind non-conformant.",
)
@click.option(
    "--harness-id",
    default=None,
    help="Override the advertised harness id (must match ^chrn_)",
)
def serve_uhp(
    spec_path: Optional[Path],
    provider: str,
    model_name: str,
    host: str,
    port: int,
    working_dir: Path,
    api_key: Optional[str],
    allow_remote: bool,
    public_catalog: bool,
    harness_id: Optional[str],
):
    """Expose a HarnessSpec as a native UHP 2026-08-11 HTTP server.

    This is SuperQode's own harness speaking UHP — complementary to
    HarnessRouter, not a multi-backend runner replacement.
    """
    from superqode.harness.uhp_server import MissingUHPServerDependency, create_uhp_server

    is_loopback = host in {"127.0.0.1", "localhost", "::1"}
    if not is_loopback and not allow_remote:
        raise click.ClickException("Use --allow-remote to bind outside localhost.")
    if allow_remote and not (api_key or "").strip():
        raise click.ClickException(
            "Remote UHP bind requires --api-key / SUPERQODE_UHP_API_KEY. "
            "Catalog GETs stay public; harness turns need the bearer and "
            "the caller's X-Provider-Api-Key."
        )

    try:
        server = create_uhp_server(
            spec=spec_path,
            provider=provider,
            model=model_name,
            working_directory=working_dir.resolve(),
            api_key=api_key,
            harness_id=harness_id,
            public_catalog=public_catalog,
            require_caller_provider_key=allow_remote,
        )
    except MissingUHPServerDependency as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(
        f"[cyan]Serving SuperQode UHP {server.discovery_document()['default_version']} "
        f"on http://{host}:{port}[/cyan]"
    )
    console.print(
        f"[dim]Discovery: /v1/uhp · harness: {server.config.harness_id} · "
        f"class: {server.config.conformance_class}[/dim]"
    )
    console.print(
        "[dim]Complementary to HarnessRouter: native SuperQode harness bind, "
        "not a multi-backend wrapper.[/dim]"
    )
    try:
        server.run(host=host, port=port)
    except KeyboardInterrupt:
        console.print("\n[dim]UHP server stopped.[/dim]")


@serve.command("api")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8766, show_default=True, type=int)
@click.option("--storage-dir", default=".superqode/sessions", show_default=True)
@click.option("--allow-remote", is_flag=True, help="Allow binding to non-loopback hosts")
@click.option("--token", default=None, help="Optional bearer token for browser/mobile clients")
def serve_api(host: str, port: int, storage_dir: str, allow_remote: bool, token: Optional[str]):
    """Serve the local session switchboard API."""
    from superqode.server.api import run_session_api

    if host not in {"127.0.0.1", "localhost", "::1"} and not allow_remote:
        raise click.ClickException("Use --allow-remote to bind outside localhost.")
    if allow_remote:
        console.print(
            "[yellow]Remote API serving enabled. Use --token on trusted networks.[/yellow]"
        )
    console.print(f"[cyan]Serving SuperQode session API on http://{host}:{port}[/cyan]")
    console.print(
        "[dim]Endpoints: /health, /sessions, /sessions/graph, /sessions/{id}/history[/dim]"
    )
    try:
        run_session_api(host=host, port=port, storage_dir=storage_dir, token=token)
    except KeyboardInterrupt:
        console.print("\n[dim]Session API stopped.[/dim]")


@serve.command("status")
@click.option("--project", type=click.Path(exists=True), default=".", help="Project root directory")
def serve_status(project: str):
    """Show status of running servers."""
    import socket

    project_root = Path(project).resolve()

    console.print()
    console.print("[bold]SuperQode Server Status[/bold]")
    console.print()

    # Check LSP TCP port
    lsp_port = 9000
    lsp_running = False
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        result = sock.connect_ex(("127.0.0.1", lsp_port))
        lsp_running = result == 0
        sock.close()
    except Exception:
        pass

    if lsp_running:
        console.print(f"[green]LSP Server:[/green] Running on port {lsp_port}")
    else:
        console.print(f"[dim]LSP Server:[/dim] Not running (stdio mode doesn't show here)")

    # Check web server port
    web_port = 8080
    web_running = False
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        result = sock.connect_ex(("127.0.0.1", web_port))
        web_running = result == 0
        sock.close()
    except Exception:
        pass

    if web_running:
        console.print(f"[green]Web Server:[/green] Running on port {web_port}")
    else:
        console.print(f"[dim]Web Server:[/dim] Not running")

    console.print()


serve.add_command(serve_jev, name="decisions")
