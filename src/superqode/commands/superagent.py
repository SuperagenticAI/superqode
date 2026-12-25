"""Small terminal client for the user's running local SuperQode engine."""

import json
import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import click


def default_state():
    if os.getenv("SUPERQODE_STATE_DIR"):
        return Path(os.environ["SUPERQODE_STATE_DIR"])
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/SuperQode"
    return Path.home() / ".superqode"


@contextmanager
def session():
    from superqode.desktop_service.daemon import connect

    state = click.get_current_context().find_root().meta["superagent_state"]
    try:
        sock, stream, _ = connect(state)
    except (ValueError, OSError) as exc:
        raise click.ClickException(
            f"Connect to a running SuperQode background engine. Check --state and engine version. {exc}"
        ) from exc
    with sock, stream:
        sock.settimeout(60)
        sequence = 0

        def call(method, params):
            nonlocal sequence
            sequence += 1
            request = dict(id=sequence, method=method, params=params)
            try:
                sock.sendall((json.dumps(request) + "\n").encode())
                row = json.loads(stream.readline(16 * 1024 * 1024))
            except (OSError, ValueError) as exc:
                raise click.ClickException(
                    "Engine disconnected. Inspect Activity before retrying."
                ) from exc
            if row.get("id") != sequence or "error" in row:
                raise click.ClickException(row.get("error") or "Unexpected response from engine.")
            return row["result"]

        checkout = Path.cwd().resolve()
        project = next(
            (p["id"] for p in call("projects.list", {}) if Path(p["path"]).resolve() == checkout),
            None,
        )
        if not project:
            raise click.ClickException("Open this checkout in SuperQode and run from its root.")
        yield call, project


@click.group()
@click.option(
    "--state",
    type=click.Path(path_type=Path),
    default=default_state,
    help="State directory of the running local background engine.",
)
@click.pass_context
def superagent(ctx, state):
    """Use repository engineers from the current checkout."""
    ctx.find_root().meta["superagent_state"] = state.expanduser().resolve()


@superagent.command("list")
@click.option("--json", "as_json", is_flag=True)
def list_agents(as_json):
    """List engineers for the current repository."""
    with session() as (call, project):
        agents = call("superagents.list", {"project": project})
        keys = (
            "id",
            "name",
            "role",
            "status",
            "memory_enabled",
            "preferred_harness",
            "preferred_provider",
            "preferred_model",
        )
        if as_json:
            click.echo(json.dumps([{k: a.get(k) for k in keys} for a in agents]))
        elif not agents:
            click.echo("Create an engineer in Superagents for this project.")
        else:
            for a in agents:
                click.echo(f"{a['id']} · {a['name']} · {a['status']} · {a['role']}")


def _selected_role(call, project, agent):
    row = next(
        (
            row
            for row in call("superagents.list", {"project": project})
            if row["id"] == agent and row["status"] == "active"
        ),
        {},
    )
    role = str(row.get("role") or "").strip()
    if not role:
        raise click.ClickException(
            "Choose an active engineer with a responsibility in this project."
        )
    return role


@superagent.command("preview")
@click.argument("agent")
@click.option("--task", required=True)
@click.option("--include-role", is_flag=True, help="Include the engineer’s current responsibility.")
def preview(agent, task, include_role):
    """Inspect bounded SpecMem recall and match reasons without a model call."""
    with session() as (call, project):
        click.echo(
            json.dumps(
                call(
                    "superagents.turn_preview",
                    dict(
                        project=project,
                        superagent_id=agent,
                        prompt=task,
                        include_role=_selected_role(call, project, agent) if include_role else "",
                    ),
                ),
                indent=2,
            )
        )


@superagent.command("start")
@click.argument("agent")
@click.option("--task", required=True)
@click.option(
    "--harness",
    default="core",
    show_default=True,
    help="A harness with session permission controls.",
)
@click.option("--provider", required=True)
@click.option("--model", required=True)
@click.option(
    "--skip-memory", is_flag=True, help="Disable SpecMem recall and learning for this task."
)
@click.option("--queue", is_flag=True, help="Save in the project queue without starting it.")
@click.option("--include-role", is_flag=True, help="Include the engineer’s current responsibility.")
def start(agent, task, harness, provider, model, skip_memory, queue, include_role):
    """Start an Ask-mode task on a chosen route. Provider usage may apply."""
    if include_role and skip_memory:
        raise click.UsageError("Choose either --include-role or --skip-memory for this task.")
    with session() as (call, project):
        params = dict(
            project=project,
            superagent_id=agent,
            superagent_mode="select",
            prompt=task,
            harness=harness,
            provider=provider,
            model=model,
            private_task=skip_memory,
            permission_mode="ask",
            interaction_mode="code",
            command_id=str(uuid.uuid4()),
        )
        if include_role:
            params["include_role"] = _selected_role(call, project, agent)
        choices = call("harnesses.list", {"project": project})
        if not any(
            row["id"] == harness and row.get("enforces_session_controls") for row in choices
        ):
            raise click.ClickException("Choose a harness that supports Ask, such as Core.")
        if not any(
            row["id"] == agent and row["status"] == "active"
            for row in call("superagents.list", {"project": project})
        ):
            raise click.ClickException("Select an active engineer from sq superagent list.")
        result = call("queue.add" if queue else "tasks.start", params)
        click.echo(
            ("Queued " if queue else "Started ")
            + result["id"]
            + " · Review permissions on the Mac."
        )


@superagent.command("draft")
@click.argument("agent")
@click.option("--task", required=True)
@click.option("--check", required=True, help="Acceptance command to record without running.")
@click.option("--minutes", type=click.IntRange(1, 60), default=10, show_default=True)
@click.option("--request-id", help="Use the same ID and inputs when retrying.")
def draft(agent, task, check, minutes, request_id):
    """Save a one-attempt WorkOrder under .superqode/workorders without starting it."""
    with session() as (call, project):
        record = call(
            "superagents.draft_workorder",
            dict(
                project=project,
                agent_id=agent,
                goal=task,
                check=check,
                max_seconds=minutes * 60,
                request_id=request_id or str(uuid.uuid4()),
            ),
        )
        click.echo(json.dumps(record))


@superagent.command("attention")
def attention():
    """List pending Factory, Quorum and memory decisions."""
    with session() as (call, project):
        data = call("attention.list", {"project": project})
        click.echo(json.dumps(data, indent=2))
