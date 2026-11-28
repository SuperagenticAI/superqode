"""ACP protocol diagnostics alias; agent management stays under `agents`."""

import click
from pathlib import Path
from .agents import agents_doctor


@click.group()
def acp():
    """Inspect ACP protocol compatibility, including opt-in v2 Preview."""


acp.add_command(agents_doctor, "doctor")


@acp.command("protocol")
@click.argument("policy", required=False, type=click.Choice(["auto", "v1", "v2"]))
@click.option("--agent", required=True, help="ACP agent short name used by connect.")
@click.option(
    "--project-dir",
    "-d",
    type=click.Path(path_type=Path),
    default=".",
    help="Project whose protocol preference is inspected or saved.",
)
def acp_protocol(policy, agent, project_dir):
    """Inspect or save an agent's protocol policy for this project."""
    from superqode.acp.terminal import effective_policy, save_policy

    if policy:
        save_policy(project_dir, agent, policy)
    click.echo(
        f"ACP policy for {agent} in {project_dir.resolve()}: {effective_policy(project_dir, agent)}"
    )
    if policy:
        click.echo(
            "Applies to future terminal connections. Active sessions keep their negotiated version."
        )
