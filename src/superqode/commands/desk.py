"""Simple project actions and a versioned JSON bridge for agents."""

import json
import time
import uuid
from pathlib import Path

import click

from superqode.desk.api import request


@click.group(invoke_without_command=True)
@click.pass_context
def desk(ctx):
    """See what needs attention. Use sq quorum start to begin a task."""
    if ctx.invoked_subcommand is None:
        output("inbox", {}, False)


def output(action, p, as_json):
    reply = request(Path.cwd(), action, p)
    if as_json:
        click.echo(json.dumps(reply))
    elif not reply["ok"]:
        click.echo(reply["error"]["message"], err=True)
    else:
        data = reply["result"]
        if action in {"inbox", "search"}:
            if not data["items"]:
                click.echo(
                    "No matches."
                    if action == "search"
                    else "Nothing needs your attention. Start with sq quorum start."
                )
            for item in data["items"]:
                click.echo(
                    f"{item['next']} · {item['title']} · {item['owner']} · {item['age_seconds'] // 60}m\n  {item['id']}"
                )
        elif action == "agents":
            for item in data["items"]:
                click.echo(f"{item['id']} · {item['account']} · {item['reason']}")
        elif action == "preview":
            click.echo(" → ".join(r["id"] for r in data["routes"]))
            click.echo(
                f"{data['base_commit'][:12]} · {data['minimum_calls']} calls minimum · {data['minimum_calls'] + data['remaining_calls']} cap"
            )
            if data["blockers"]:
                click.echo("\n".join(data["blockers"]))
            else:
                click.echo(
                    f"Use the same goal and options with sq desk start --fingerprint {data['fingerprint']}"
                )
        elif action == "proof" and not p.get("public"):
            verdict = data["summary"]
            click.echo(" · ".join(verdict[k] for k in ("review", "execution", "delivery")))
            click.echo(data["inspect"])
            if data["record"]:
                click.echo(data["record"])
            click.echo(data["patch"])
        elif action == "status":
            click.echo(data["status"] + " · " + data["run"])
            if data.get("reason"):
                click.echo(data["reason"])
        elif action == "models" and "recommended" in data:
            if data["recommended"]:
                click.echo("Recommended · " + data["recommended"])
            for name in data["models"]:
                click.echo("  " + name)
            click.echo(
                "Test two different models with sq desk models --writer NAME and --reviewer NAME in separate commands."
                if data["models"]
                else "No compatible local models detected."
            )
        elif action == "start":
            click.echo(f"{data['status']} · sq desk status {data['run']}")
        elif action in ("handoff", "import"):
            click.echo(
                f"Copied draft · Ask · {data.get('turns')} turns · {data.get('attachments_excluded', 0)} attachments omitted · {data['remaining']} bytes left\n{data['text']}"
            )
        elif action == "terminal" and "text" in data:
            click.echo(data["text"] + f"\nLease {data['lease']} · Next sequence {data['seq'] + 1}")
        else:
            click.echo(json.dumps(data, indent=2, ensure_ascii=False))
    if not reply["ok"]:
        raise click.exceptions.Exit(1)
    return reply["result"]


@desk.command("rpc")
@click.argument("action")
@click.argument("payload", required=False, default="{}")
def rpc(action, payload):
    """Machine interface. Pass - to read one JSON object from stdin."""
    try:
        data = json.loads(click.get_text_stream("stdin").read() if payload == "-" else payload)
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        click.echo(
            json.dumps(
                dict(
                    schema="superqode.desk/1",
                    ok=False,
                    error=dict(code="invalid", message="Pass a JSON object."),
                )
            )
        )
        raise click.exceptions.Exit(1)
    output(action, data, True)


@desk.command("serve")
def serve():
    """Run due enabled schedules for this checkout until stopped. No listener."""
    while True:
        for row in request(Path.cwd(), "schedule")["result"]["items"]:
            if row["enabled"] and row["next"] <= time.time():
                click.echo(
                    json.dumps(request(Path.cwd(), "schedule", dict(id=row["id"], op="tick")))
                )
        time.sleep(30)


@desk.command("attach")
@click.argument("id")
@click.option("--new", is_flag=True)
def attach(id, new):
    """Attach to a persistent shell. Enter ~. on a line by itself to detach."""
    from superqode.desk.terminal import terminal

    root = Path.cwd()
    try:
        data = terminal(root, dict(op="new" if new else "attach", id=id))
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if "exit" in data:
        raise click.ClickException("Terminal exited.")
    lease = data["lease"]
    try:
        import select
        import sys

        while "exit" not in data:
            click.echo(data["text"], nl=False)
            p = dict(op="read", lease=lease, id=id, cursor=data["cursor"])
            if select.select([sys.stdin], [], [], 0.25)[0]:
                text = sys.stdin.readline()
                if not text or text.rstrip() == "~.":
                    break
                p.update(op="input", text=text, seq=data["seq"] + 1)
            data = terminal(root, p)
    finally:
        if "exit" not in data:
            terminal(root, dict(id=id, op="detach", lease=lease))


SPECS = {
    "agents": ("Check installed agents and account hints.", "", "probe"),
    "models": ("Recommend installed local models or qualify one role.", "", "writer reviewer"),
    "search": ("Find tasks, failures, tracked files and symbols.", "query", ""),
    "inbox": ("List decisions in this checkout.", "", ""),
    "issue": (
        "Preview an issue, then confirm its ID to create a worktree.",
        "text",
        "fetch confirm id",
    ),
    "repair": (
        "Inspect a PR and try one repair on its checked-out HEAD.",
        "url",
        "fetch team fingerprint confirm",
    ),
    "import": ("Preview a selected Codex or Claude JSONL history as a draft.", "file", "confirm"),
    "handoff": ("Inspect the exact draft shared from a thread.", "id", ""),
    "trees": (
        "Inspect worktrees or confirm repair or removal.",
        "",
        "op measure path head target confirm",
    ),
    "preview": ("Preview the task and get a revision fingerprint.", "goal", "team cap template"),
    "start": (
        "Start an approved preview as a host-owned job.",
        "goal",
        "team cap template key fingerprint",
    ),
    "status": ("Reconnect by run ID.", "run", ""),
    "events": ("Read new events after a cursor.", "run", "cursor"),
    "stop": ("Pause one in-flight run.", "run", ""),
    "compare": (
        "Preview or run two builders and one reviewer on the same fixture.",
        "goal",
        "team key fingerprint confirm",
    ),
    "proof": ("Inspect a change or export a content-free receipt.", "run", "public"),
    "schedule": (
        "List schedules or save, enable, disable, tick or trigger one.",
        "",
        "op id run cap minutes key phone",
    ),
    "secret": (
        "Grant, revoke or use an existing macOS Keychain reference.",
        "id",
        "op account service tool variable confirm",
    ),
    "terminal": ("Manage an opt-in persistent local shell.", "", "op id text lease seq cursor"),
    "host": (
        "Pair, claim, browse or run through your Tailscale host.",
        "",
        "op id origin code profile prompt project job key path run_id",
    ),
    "check": ("Recheck a pinned HTML element locally.", "file", "selector confirm"),
    "versions": ("Show build and protocol versions offline.", "", ""),
    "update": (
        "Verify a signed application and optionally stage it beside the current build.",
        "file",
        "fingerprint confirm",
    ),
    "capabilities": ("List agent actions and required fields.", "", ""),
    "alerts": ("Show current review decisions.", "", ""),
    "watch": ("Inspect phone-visible Quorum status.", "", ""),
}


def register(action, help_text, arg, options):
    def cmd(as_json, **kwargs):
        params = {k: v for k, v in kwargs.items() if v is not None and v is not False}
        if action == "start" and "key" not in params and not as_json:
            params["key"] = uuid.uuid4().hex
        if action == "compare" and "key" not in params:
            params["key"] = (
                "compare-"
                + __import__("hashlib")
                .sha256(json.dumps([params.get("team"), params.get("goal")]).encode())
                .hexdigest()[:16]
            )
        output(action, params, as_json)

    if arg:
        cmd = click.argument(arg)(cmd)
    for key in options.split():
        cmd = click.option(
            "--" + key.replace("_", "-"),
            is_flag=key in {"measure", "confirm", "public", "phone", "fetch"},
            type=int if key in {"cap", "seq", "cursor", "minutes"} else None,
        )(cmd)
    cmd = click.option("--json", "as_json", is_flag=True)(cmd)
    desk.command(action, help=help_text)(cmd)


for name, spec in SPECS.items():
    register(name, *spec)
