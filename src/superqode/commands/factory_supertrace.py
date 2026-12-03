"""Factory run traces, export delivery and case drafting."""

import click

from .factory_operations import output, project_option


@click.group("traces")
def traces():
    """Inspect Factory WorkOrders, send OTLP and draft learning cases."""


@traces.command("list")
@project_option
@click.option("--limit", default=40, type=click.IntRange(1, 100))
@click.option("--offset", default=0, type=click.IntRange(min=0))
@click.option("--status")
@click.option("--search", default="")
@click.option("--revision", default="")
@click.option("--hours", default=0, type=int)
@output
def list_runs(project, **options):
    from superqode.factory.supertrace import runs

    return runs(project, **options)


@traces.command("show")
@project_option
@click.argument("run")
@click.option("--after", default=0, type=click.IntRange(min=0))
@click.option("--limit", default=250, type=click.IntRange(1, 1000))
@output
def show(project, run, after, limit):
    from superqode.factory.supertrace import inspect

    return inspect(project, run, after=after, limit=limit)


@traces.command("export")
@project_option
@click.argument("run")
@output
def export(project, run):
    """Write a portable, metadata-only OTLP JSON envelope to stdout."""
    from superqode.factory.supertrace_otlp import project as project_otlp

    return project_otlp(project, run)


@traces.command("preview")
@project_option
@click.argument("run")
@click.option("--destination", required=True)
@click.option("--endpoint", default="")
@click.option("--routing", default="")
@output
def preview(project, run, **options):
    from superqode.factory.supertrace_export import preview

    return preview(project, run, **options)


@traces.command("enqueue")
@project_option
@click.argument("run")
@click.option("--destination", required=True)
@click.option("--endpoint", default="")
@click.option("--routing", default="")
@click.option("--digest", "approved_digest", required=True)
@output
def enqueue(project, run, **options):
    from superqode.factory.supertrace_export import enqueue

    return enqueue(project, run, **options)


@traces.command("queue")
@project_option
@output
def queue(project):
    from superqode.factory.supertrace_export import queue

    return queue(project)


@traces.command("send")
@project_option
@click.argument("delivery")
@click.option(
    "--credential-env", help="Environment variable containing a destination token or secret key"
)
@click.option("--public-key-env", help="Environment variable containing a Langfuse public key")
@output
def send(project, delivery, credential_env, public_key_env):
    import os

    from superqode.factory.supertrace_export import send

    return send(
        project,
        delivery,
        credential=os.environ.get(credential_env, "") if credential_env else "",
        public_key=os.environ.get(public_key_env, "") if public_key_env else "",
    )


@traces.command("discard")
@project_option
@click.argument("delivery")
@output
def discard(project, delivery):
    from superqode.factory.supertrace_export import discard

    return discard(project, delivery)


@traces.command("draft-case")
@project_option
@click.argument("run")
@click.option("--task", "task_id", required=True)
@click.option(
    "--event", "event_id", default="", help="Exact WorkOrder event from the selected attempt"
)
@click.option("--kind", type=click.Choice(["benchmark", "regression"]), required=True)
@click.option("--expected", required=True)
@click.option(
    "--category",
    type=click.Choice(
        [
            "application_defect",
            "model_protocol",
            "authentication",
            "infrastructure",
            "policy",
            "evaluator",
        ]
    ),
)
@output
def draft_case(project, run, **options):
    from superqode.factory.supertrace_learning import draft

    return draft(project, run, **options)


@traces.command("withdraw-case")
@project_option
@click.argument("identity")
@click.option("--digest", "expected_digest", required=True)
@click.option("--reason", required=True)
@click.option("--confirm", "confirmed", is_flag=True)
@output
def withdraw_case(project, identity, **options):
    from superqode.factory.supertrace_learning import withdraw

    return withdraw(project, identity, **options)


@traces.group("rollout")
def rollout():
    """Review and monitor immutable candidate and baseline cohorts."""


@rollout.command("prepare")
@project_option
@click.option("--plan", "plan_id", required=True)
@click.option("--candidate", required=True)
@click.option("--receipt", required=True)
@click.option("--cap", default=3, type=click.IntRange(1, 10))
@click.option("--failure-limit", default=1, type=click.IntRange(1, 10))
@click.option("--confirm", "confirmed", is_flag=True)
@output
def prepare_rollout(project, **options):
    from superqode.factory.supertrace_rollout import prepare

    return prepare(project, **options)


@rollout.command("inspect")
@project_option
@click.argument("identity")
@output
def inspect_rollout(project, identity):
    from superqode.factory.supertrace_rollout import inspect

    return inspect(project, identity)


@rollout.command("queue")
@project_option
@click.argument("identity")
@click.option("--task", "task_text", help="Task for the new WorkOrder")
@click.option("--goal", "legacy_task", hidden=True, help="Alias for --task")
@click.option("--request-id", required=True)
@click.option("--cohort", required=True, type=click.Choice(["baseline", "candidate"]))
@click.option("--confirm", "confirmed", is_flag=True)
@output
def queue_rollout(project, identity, task_text, legacy_task, **options):
    from superqode.factory.supertrace_rollout import admit

    if bool(task_text) == bool(legacy_task):
        raise click.UsageError("Pass the task text with --task")
    return admit(project, identity, goal=task_text or legacy_task, **options)


@rollout.command("rollback")
@project_option
@click.argument("identity")
@click.option("--reason", required=True)
@click.option("--confirm", "confirmed", is_flag=True)
@output
def rollback_rollout(project, identity, **options):
    from superqode.factory.supertrace_rollout import rollback

    return rollback(project, identity, **options)
