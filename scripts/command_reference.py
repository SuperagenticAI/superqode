"""Render the public Click and terminal registries without invoking commands."""

import argparse
from collections import defaultdict
from html import escape
from pathlib import Path

import click

from superqode.command_registry import COMMANDS, command_metadata
from superqode.main import cli_main

DEST = Path(__file__).resolve().parents[1] / "docs/command-directory"
SECTIONS = {
    "sessions": (
        "Sessions and setup",
        "sq auth config connect doctor help init profiles sessions share theme trust tui update verify",
    ),
    "models": (
        "Models and agents",
        "acp agents codex hub local models providers pydantic-coder runtime superagent",
    ),
    "tools": (
        "Tools and services",
        "a2a-keys daemon mcp memory optimize plugins policy sandbox serve skillopt skills tools trace websearch",
    ),
    "delivery": ("Delivery and review", "benchmark desk gauge quorum work"),
    "factory": ("Factory", "factory"),
    "harness": ("Harnesses", "harness"),
}


# Shared explanations for options that have no Click help text.
OPTION_HELP = {
    "project": "Project directory",
    "json": "Return machine-readable JSON",
    "confirm": "Confirm the reviewed operation",
    "working_dir": "Working directory for this operation",
    "reason": "Reason to record with the decision",
    "spec": "Path to the specification",
    "model": "Model identifier",
    "config": "Configuration file",
    "op": "Operation to perform",
    "live": "Allow live execution",
    "cwd": "Working directory",
    "team": "Comma-separated agents, builder first",
    "task": "Task to perform",
    "runtime": "Runtime identifier",
    "id": "Identifier of the selected resource",
    "fingerprint": "Fingerprint from the reviewed preview",
    "retry": "Control whether to retry",
    "registry": "Registry location",
    "output": "Output destination",
    "cap": "Call limit",
    "writer": "Installed Ollama tag to qualify as writer",
    "reviewer": "Installed Ollama tag to qualify as reviewer",
    "variable": "Environment variable name for the approved tool",
    "account": "Keychain account name",
    "service": "Keychain service name",
    "seq": "Terminal input sequence number",
    "cursor": "Last consumed event or output position",
    "lease": "Lease returned when attaching to the terminal",
    "measure": "Include worktree size measurements",
    "phone": "Permit phone access to this schedule",
    "job": "Host job identifier",
    "harness_version": "Harness version for the WorkOrder",
    "harness": "Select a harness",
    "engine": "Select the local inference engine",
    "verify_config": "Verification configuration path",
    "proposal_timeout": "Time limit for a proposal",
    "proposal_batch_size": "Proposals per batch",
    "method": "Refinement method",
    "add_tool_calls": "Increase the tool call budget",
    "archive": "Runtime checkpoint archive",
    "key_file": "File containing the recovery key",
    "digest": "Expected digest",
    "destination": "Destination directory",
    "provider": "Model provider",
    "public": "Omit private details from the receipt",
    "new": "Create a new terminal session",
    "strict": "Enforce the stricter checks for this operation",
    "fetch": "Allow fetching remote details",
    "dry_run": "Preview the operation",
    "quiet": "Reduce console output",
    "force": "Override the default safeguard for this operation",
    "probe": "Run a live availability check",
}


def clean(value):
    text = " ".join(value.split())
    return text.replace("—", "-").replace("–", "-").replace(";", ",").replace("|", ", ")


def prose(value):
    return escape(clean(value), quote=False).replace("*", "&#42;")


def commands(ctx):
    yield ctx
    if isinstance(ctx.command, click.Group):
        for name in ctx.command.list_commands(ctx):
            child = ctx.command.get_command(ctx, name)
            if child and not child.hidden:
                yield from commands(click.Context(child, info_name=name, parent=ctx))


def render():
    groups = {group: key for key, (_, names) in SECTIONS.items() for group in names.split()}
    pages = {
        key: [
            f"# {title} CLI options",
            "",
            "Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.",
            "",
        ]
        for key, (title, _) in SECTIONS.items()
    }
    for ctx in commands(click.Context(cli_main, info_name="sq", show_default=True)):
        cmd = ctx.command
        # Context.command_path may include parent options for nested groups.
        names = []
        parent = ctx
        while parent:
            names.insert(0, parent.info_name)
            parent = parent.parent
        path = " ".join(names)
        page = pages[groups[names[1] if len(names) > 1 else "sq"]]
        usage = clean(" ".join(cmd.collect_usage_pieces(ctx)))
        summary = (cmd.help or "").split("\n\n")[0]
        page.extend([f"## `{path}`", "", f"`{path} {usage}`", ""])
        if summary:
            page.extend([prose(summary), ""])
        rows = []
        for param in cmd.params:
            if not isinstance(param, click.Option) or param.hidden:
                continue
            label, detail = param.get_help_record(ctx)
            detail = detail.replace(' [default: ""]', "").removesuffix('[default: ""]')
            if not param.help:
                key = param.opts[0].lstrip("-").replace("-", "_")
                purpose = OPTION_HELP.get(key, param.name.replace("_", " ").capitalize())
                detail = f"{purpose} {detail}".strip()
            if param.multiple and "repeat" not in detail.lower():
                detail = detail.rstrip(".") + ". Repeatable."
            rows.append(f"| `{clean(label)}` | {prose(detail)} |")
        if rows:
            page.extend(["| Option | Purpose or constraint |", "| --- | --- |", *rows, ""])
    pages["terminal"] = [
        "# Terminal command directory",
        "",
        "Enter these commands in the [terminal interface](../advanced/tui.md). Entries include shortcuts and preset arguments. For commands that forward to the CLI, follow the corresponding [option tables](../cli-reference/index.md). Availability depends on the active connection.",
        "",
    ]
    metadata = command_metadata()
    by_root = defaultdict(list)
    for name in sorted(set(COMMANDS)):
        by_root[name.split()[0]].append(f"| `{name}` | {prose(metadata[name].description)} |")
    for root, rows in by_root.items():
        pages["terminal"].extend(
            [f"## `{root}`", "", "| Command | Action |", "| --- | --- |", *rows, ""]
        )
    return {DEST / f"{key}.md": "\n".join(lines) for key, lines in pages.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, content in render().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise SystemExit(f"Refresh {path.name} with python scripts/command_reference.py")
        else:
            path.write_text(content, encoding="utf-8")
