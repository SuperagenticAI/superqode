"""``superqode websearch``: choose a web search provider and add your own key.

Providers: Exa and Parallel (your API key), DuckDuckGo (no key). Keys are read
from the provider's environment variable first, then from the local
credential store in ``~/.superqode/auth.json``. Keys are never printed.
"""

from __future__ import annotations

import asyncio
import os
import json

import click

from superqode.tools.web_search import providers as web


def render_status(report: dict) -> list[str]:
    """Plain-text status lines shared by the CLI and the TUI."""
    lines = [
        f"Web search: {report['effective_label']}"
        + (" (auto)" if report["selected"] == "auto" else f" (selected: {report['selected']})"),
    ]
    for row in report["providers"]:
        mark = "ready" if row["ready"] else "not ready"
        lines.append(f"  {row['label']:<11} {mark:<10} {row['detail']}")
    if report.get("warning"):
        lines.append("  " + report["warning"])
    lines.append(
        "Change it: superqode websearch use auto|exa|parallel|zai|duckduckgo. "
        "Add a key: superqode websearch key exa|parallel|zai."
    )
    return lines


@click.group("websearch", invoke_without_command=True)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON")
@click.pass_context
def websearch(ctx, as_json):
    """Show and change the web search provider used by the web_search tool."""
    if ctx.invoked_subcommand is None:
        report = web.status()
        if as_json:
            click.echo(json.dumps(report, indent=2))
            return
        for line in render_status(report):
            click.echo(line)


@websearch.command("status")
@click.option("--json", "as_json", is_flag=True, help="Emit JSON")
def status_cmd(as_json):
    """Show the active provider and whether each provider is ready."""
    report = web.status()
    if as_json:
        click.echo(json.dumps(report, indent=2))
        return
    for line in render_status(report):
        click.echo(line)


@websearch.command("use")
@click.argument("provider", type=click.Choice(["auto", *web.PROVIDER_IDS]))
def use_cmd(provider):
    """Choose the provider: auto, exa, parallel, or duckduckgo."""
    choice = web.save_choice(provider)
    click.echo(f"Web search provider set to {choice}.")
    report = web.status()
    if report.get("warning"):
        click.echo(report["warning"])
    if web.configured_choice()[1] == web.PROVIDER_ENV:
        click.echo(f"Note: {web.PROVIDER_ENV} is set and overrides this choice.")


@websearch.command("key")
@click.argument("provider", type=click.Choice(["exa", "parallel", "zai"]))
@click.option("--clear", is_flag=True, help="Remove the saved key")
def key_cmd(provider, clear):
    """Save your own API key for a provider in ~/.superqode/auth.json."""
    definition = web.get_provider(provider)
    if clear:
        web.save_key(provider, None)
        click.echo(f"Removed the saved {definition.label} key.")
        return
    value = click.prompt(f"{definition.label} API key (from {definition.key_url})", hide_input=True)
    try:
        web.save_key(provider, value)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(f"Saved your {definition.label} key in ~/.superqode/auth.json.")
    if any(os.environ.get(name) for name in definition.key_envs):
        click.echo(f"Note: {definition.key_envs[0]} is set and is used first.")


@websearch.command("test")
@click.argument("query", required=False, default="latest Python release notes")
@click.option(
    "--provider",
    type=click.Choice(["auto", *web.PROVIDER_IDS]),
    default="auto",
    show_default=True,
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON")
def test_cmd(query, provider, as_json):
    """Run one search and show which provider answered. May use API credits."""
    try:
        outcome = asyncio.run(web.run_search(query, 3, requested=provider))
    except Exception as exc:
        raise click.ClickException(
            f"Web search failed ({type(exc).__name__}): check network access or API key."
        ) from None
    if as_json:
        click.echo(
            json.dumps(
                {
                    "provider": outcome.provider,
                    "notes": outcome.notes,
                    "attempted": outcome.attempted,
                    "results": [r.__dict__ for r in outcome.results],
                },
                indent=2,
            )
        )
        return
    click.echo(f"Search results for: {query} (via {outcome.provider})")
    for note in outcome.notes:
        click.echo(f"Note: {note}")
    for index, result in enumerate(outcome.results, 1):
        date_suffix = f" ({result.published_date})" if result.published_date else ""
        click.echo(f"{index}. {result.title}{date_suffix}\n   {result.url}")
        if result.snippet:
            preview = " ".join(result.snippet.split())
            if len(preview) > 180:
                preview = preview[:179].rstrip() + "…"
            click.echo(f"   {preview}")
