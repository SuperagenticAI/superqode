"""Expose the installed Codex CLI with its original arguments and terminal."""

import os
import subprocess

import click


class CodexCommand(click.Command):
    def parse_args(self, ctx, args):
        # Click would consume --help and the -- separator.
        ctx.args = args
        return args


@click.command(cls=CodexCommand)
@click.pass_context
def codex(ctx):
    """Run the installed Codex CLI with its native commands and options."""
    from superqode.runtime.codex_cli import codex_binary

    binary = codex_binary()
    if not binary:
        raise click.ClickException("Install Codex CLI or set SUPERQODE_CODEX_BIN.")
    argv = [binary, *ctx.args]
    try:
        if os.name != "nt":
            os.execv(binary, argv)
        ctx.exit(subprocess.run(argv, check=False).returncode)
    except OSError as exc:
        raise click.ClickException(f"Could not launch Codex CLI: {exc}") from exc
