"""Harness execution and run-history commands."""

import json
from pathlib import Path

import click

from ._group import harness


def _write_atif(path, events, **kwargs):
    """Write one ATIF trajectory. Returns the path string, or None when unset."""
    if path is None:
        return None
    from superqode.harness.atif_export import build_atif_trajectory, write_atif_trajectory

    write_atif_trajectory(path, build_atif_trajectory(events, **kwargs))
    return str(path)


def _protocol_usage(events) -> dict:
    for event in reversed(events):
        if getattr(event, "type", "") != "model.completed":
            continue
        usage = event.data.get("usage") if isinstance(event.data, dict) else None
        if isinstance(usage, dict):
            return usage
    return {}


def _protocol_stopped_reason(events) -> str | None:
    for event in reversed(events):
        if getattr(event, "type", "") == "model.completed":
            reason = event.data.get("stopped_reason") if isinstance(event.data, dict) else None
            if reason:
                return str(reason)
        if getattr(event, "type", "") == "run.completed":
            status = event.data.get("status") if isinstance(event.data, dict) else None
            if status:
                return str(status)
    return None


@harness.command("run")
@click.argument("reference", required=False)
@click.argument("task", required=False)
@click.option("--spec", "spec_path", type=click.Path(exists=True, path_type=Path))
@click.option("--prompt", "-p", help="Prompt to run")
@click.option("--provider", envvar="SUPERQODE_PROVIDER", default="openai", show_default=True)
@click.option(
    "--model", "model_name", envvar="SUPERQODE_MODEL", default="gpt-4o-mini", show_default=True
)
@click.option("--runtime", "runtime_name", default=None, help="Override runtime or backend")
@click.option(
    "--decision-provider",
    type=click.Choice(["typesafe", "google", "openai"]),
    default=None,
    help="SystemOne decision engine, independent of the coding provider. New selections use shadow mode.",
)
@click.option(
    "--decision-model", default=None, help="Model for the selected SystemOne decision engine"
)
@click.option(
    "--decision-mode", type=click.Choice(["shadow", "enforce"]), default="shadow", show_default=True
)
@click.option(
    "--reviewed-decision-policy",
    is_flag=True,
    help="Acknowledge evaluation of this decision provider/model policy before enforcement",
)
@click.option("--session", "session_id", default=None, help="Reuse a harness session id")
@click.option(
    "--store",
    "store_kind",
    type=click.Choice(["memory", "file", "sqlite"]),
    default=None,
    help="Override observability.run_store",
)
@click.option(
    "--working-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=Path("."),
    show_default=False,
)
@click.option("--sandbox", "sandbox_backend", default="local", show_default=True)
@click.option(
    "--rlm-adaptation",
    type=click.Choice(["auto", "generic"]),
    help="Use model-aware RLM tools or the generic Python interface.",
)
@click.option(
    "--rlm-boundary",
    type=click.Choice(["host", "docker", "monty"]),
    help="Native RLM execution environment for this run.",
)
@click.option(
    "--rlm-max-calls",
    type=click.IntRange(min=1),
    help="Shared RLM model-call ceiling for this run.",
)
@click.option("--stream", is_flag=True, help="Print normalized stream events")
@click.option(
    "--single-step",
    is_flag=True,
    help="Force one prompt through the harness kernel, ignoring non-single workflow topology",
)
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
@click.option(
    "--atif-v2",
    type=click.Path(file_okay=False, path_type=Path),
    metavar="DIR",
    help="Capture private ATIF v2 events and trajectories (requires superqode[atif]).",
)
@click.option(
    "--atif-messages",
    is_flag=True,
    help="Include filtered visible prompt and answer in v2. Review before sharing.",
)
@click.option(
    "--atif",
    "atif_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write an ATIF-v1.8 trajectory JSON file for this run",
)
@click.option(
    "--file",
    "input_files",
    multiple=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Upload a local file to a UHP harness (repeatable; UHP route only)",
)
@click.option(
    "--download-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Write UHP artifact citations into this directory after the run",
)
def harness_run(
    reference,
    task,
    spec_path,
    prompt,
    input_files,
    download_dir,
    provider,
    model_name,
    runtime_name,
    decision_provider,
    decision_model,
    decision_mode,
    reviewed_decision_policy,
    session_id,
    store_kind,
    working_dir,
    sandbox_backend,
    rlm_adaptation,
    rlm_boundary,
    rlm_max_calls,
    stream,
    single_step,
    json_output,
    atif_path,
    atif_v2,
    atif_messages,
):
    """Run a HarnessSpec or installed Python harness."""
    import asyncio

    from superqode.harness import (
        WorkflowMode,
        create_harness_store,
        init_harness,
        load_harness_spec,
        run_workflow,
        workflow_steps_from_spec,
    )

    if reference and spec_path:
        raise click.UsageError("Pass either a harness name/path or --spec, not both")
    if task and prompt and task != prompt:
        raise click.UsageError("Pass the task as an argument or --prompt, not both")
    prompt = prompt or task
    if reference and Path(reference).is_file():
        spec_path = Path(reference)
        reference = None
    if not prompt:
        raise click.UsageError("A task is required; pass it as an argument or --prompt")
    if not reference and spec_path is None:
        raise click.UsageError("A harness name/path or --spec is required")

    if atif_messages and atif_v2 is None:
        raise click.UsageError("--atif-messages requires --atif-v2")

    def exported(answers=None):
        if not archive:
            return {}
        paths = archive.finish(answers)
        if not json_output:
            for path in paths:
                click.echo(f"ATIF v2 {path['trajectory']}", err=True)
        return {"atif_v2": paths}

    async def _run_spec():
        from superqode.harness.catalog import resolve_harness

        spec = (
            load_harness_spec(spec_path)
            if spec_path is not None
            else resolve_harness(reference, root=working_dir).spec
        )
        if rlm_boundary or rlm_adaptation or rlm_max_calls:
            from superqode.rlm.settings import configured

            if spec.runtime.backend != "rlm" or (runtime_name and runtime_name != "rlm"):
                raise click.UsageError("--rlm-* options require the native RLM harness")
            config = dict(spec.runtime.config)
            if rlm_adaptation:
                config["adaptation"] = rlm_adaptation
            if rlm_boundary:
                config.update(sandbox=rlm_boundary, allow_network=False)
            if rlm_max_calls:
                budget = dict(config.get("budget") or {})
                budget["max_calls"] = min(
                    int(budget.get("max_calls") or rlm_max_calls), rlm_max_calls
                )
                config["budget"] = budget
            spec = configured(spec, config)
        if decision_provider:
            from dataclasses import replace
            from superqode.systemone.providers import get_provider

            definition = get_provider(decision_provider)
            if decision_model and decision_model not in definition.models:
                raise click.ClickException("Unsupported decision model")
            if decision_mode == "enforce" and not reviewed_decision_policy:
                raise click.UsageError(
                    "Evaluate this provider/model policy first, then explicitly use --reviewed-decision-policy for enforcement"
                )
            spec = replace(
                spec,
                metadata={**spec.metadata, "decision_provider_pinned": True},
                systemone=replace(
                    spec.systemone,
                    enabled=True,
                    client="live",
                    provider=definition.id,
                    model=decision_model or definition.model,
                    endpoint=definition.endpoint,
                    api_key_env=definition.api_key_env,
                    mode=decision_mode,
                    policy_reviewed=reviewed_decision_policy,
                ),
            )
        elif decision_model or reviewed_decision_policy or decision_mode != "shadow":
            raise click.UsageError("Use --decision-provider with decision-model and policy options")
        store = create_harness_store(
            store_kind or spec.observability.run_store,
            (
                Path(spec.context.session_storage) / "store.sqlite3"
                if (store_kind or spec.observability.run_store) == "sqlite"
                else Path(spec.context.session_storage)
            ),
        )
        kernel = await init_harness(spec, store=store)
        run_as_workflow = (not single_step) and spec.workflow.mode != WorkflowMode.SINGLE
        if run_as_workflow and stream:
            raise click.ClickException(
                "--stream is only available for single-step harness runs; "
                "omit --stream or pass --single-step."
            )
        if run_as_workflow:
            steps = workflow_steps_from_spec(spec, prompt)
            workflow_result = await run_workflow(
                kernel,
                steps,
                provider=provider,
                model=model_name,
                runtime=runtime_name,
                working_directory=working_dir,
                sandbox_backend=sandbox_backend,
                session_id=session_id,
            )
            v2_output = exported({r.run_id: r.content for r in workflow_result.results})
            atif_written = None
            if atif_path is not None and workflow_result.results:
                for index, item in enumerate(workflow_result.results, start=1):
                    dest = (
                        atif_path
                        if len(workflow_result.results) == 1
                        else atif_path.with_name(f"{atif_path.stem}-{index}{atif_path.suffix}")
                    )
                    written = _write_atif(
                        dest,
                        item.events,
                        prompt=prompt,
                        final_message=item.content,
                        session_id=item.session_id,
                        trajectory_id=item.run_id,
                        harness=spec.name,
                        provider=provider,
                        model=model_name,
                        prompt_tokens=item.tokens_in,
                        completion_tokens=item.tokens_out,
                        cost_usd=item.cost_usd,
                    )
                    atif_written = atif_written or written
            if json_output:
                click.echo(
                    json.dumps(
                        {
                            "content": workflow_result.content,
                            "session_id": workflow_result.session_id,
                            "run_id": workflow_result.run_id,
                            "harness": spec.name,
                            "workflow": {
                                "mode": workflow_result.mode.value,
                                "result_count": len(workflow_result.results),
                                "result_run_ids": [item.run_id for item in workflow_result.results],
                                "failures": list(workflow_result.failures),
                            },
                            "results": [
                                {
                                    "content": item.content,
                                    "session_id": item.session_id,
                                    "run_id": item.run_id,
                                    "tool_calls_made": item.tool_calls_made,
                                    "iterations": item.iterations,
                                    "stopped_reason": item.response.stopped_reason,
                                }
                                for item in workflow_result.results
                            ],
                            **({"atif": atif_written} if atif_written else {}),
                            **v2_output,
                        },
                        indent=2,
                    )
                )
            else:
                click.echo(workflow_result.content)
                click.echo(
                    f"\nWorkflow run: {workflow_result.run_id} "
                    f"({workflow_result.mode.value}, {len(workflow_result.results)} result(s))"
                )
            return workflow_result
        session_obj = await kernel.session(session_id)
        if stream:
            events = []
            async for event in session_obj.stream(
                prompt,
                provider=provider,
                model=model_name,
                runtime=runtime_name,
                working_directory=working_dir,
                sandbox_backend=sandbox_backend,
            ):
                item = event.to_dict()
                events.append(item)
                if json_output:
                    click.echo(json.dumps(item))
                elif event.type in {"delta", "model_delta"}:
                    click.echo(event.data.get("text", ""), nl=False)
            v2_output = exported()
            if json_output and v2_output:
                click.echo(json.dumps({"type": "atif.exported", "data": v2_output}))
            _write_atif(
                atif_path,
                events,
                prompt=prompt,
                session_id=session_id,
                harness=spec.name,
                provider=provider,
                model=model_name,
            )
            if json_output:
                return None
            click.echo()
            return {"events": events}
        result = await session_obj.prompt(
            prompt,
            provider=provider,
            model=model_name,
            runtime=runtime_name,
            working_directory=working_dir,
            sandbox_backend=sandbox_backend,
        )
        v2_output = exported({result.run_id: result.content})
        pending_approvals = list(session_obj.pending_approvals())
        atif_written = _write_atif(
            atif_path,
            result.events,
            prompt=prompt,
            final_message=result.content,
            session_id=result.session_id,
            trajectory_id=result.run_id,
            harness=result.spec.name,
            provider=provider,
            model=model_name,
            prompt_tokens=result.tokens_in,
            completion_tokens=result.tokens_out,
            cost_usd=result.cost_usd,
        )
        if json_output:
            click.echo(
                json.dumps(
                    {
                        "content": result.content,
                        "session_id": result.session_id,
                        "run_id": result.run_id,
                        "tool_calls_made": result.tool_calls_made,
                        "iterations": result.iterations,
                        "harness": result.spec.name,
                        "stopped_reason": result.response.stopped_reason,
                        "provider": _observed_model_identity(result)[0],
                        "model": _observed_model_identity(result)[1],
                        "requested_provider": provider,
                        "requested_model": model_name,
                        "tokens_in": result.tokens_in,
                        "tokens_out": result.tokens_out,
                        "total_tokens": result.total_tokens,
                        "cost_usd": result.cost_usd,
                        "cost_currency": result.response.cost_currency,
                        "pending_approvals": pending_approvals,
                        **({"atif": atif_written} if atif_written else {}),
                        **v2_output,
                        "context_events": [
                            event.to_dict()
                            for event in result.events
                            if event.type in {"context.selection", "context.retrieval"}
                        ],
                    },
                    indent=2,
                )
            )
        else:
            click.echo(result.content)
            if result.response.stopped_reason == "needs_approval" and pending_approvals:
                click.echo("Approval required:")
                for entry in pending_approvals:
                    tool = entry.get("tool_name") or "<unknown>"
                    args_preview = str(entry.get("arguments", {}))
                    if len(args_preview) > 120:
                        args_preview = args_preview[:117] + "..."
                    click.echo(f"  [{entry.get('index', 0)}] {tool} {args_preview}")
                click.echo("Use the TUI to approve or reject the paused tool call.")
        return result

    async def _run_adapter():
        from superqode.harness import (
            HarnessCreateRequest,
            HarnessMessage,
            HarnessProtocolController,
            create_harness_store,
            load_harness_adapter,
        )

        adapter = load_harness_adapter(reference)
        resolved_store_kind = store_kind or "file"
        store_path = (
            Path(".superqode/sessions/store.sqlite3")
            if resolved_store_kind == "sqlite"
            else Path(".superqode/sessions")
        )
        store = create_harness_store(resolved_store_kind, store_path)
        controller = HarnessProtocolController([adapter], store=store)
        if session_id and store.get_session(session_id) is not None:
            session = await controller.resume(session_id)
        else:
            # A remote harness carries its own model. Passing this command's
            # default would silently override it, so the adapter is told
            # whether the model was actually asked for.
            source = click.get_current_context().get_parameter_source("model_name")
            model_explicit = getattr(source, "name", "") == "COMMANDLINE"
            session = await controller.create(
                HarnessCreateRequest(
                    harness_id=adapter.descriptor.id,
                    provider=provider,
                    model=model_name,
                    working_directory=working_dir,
                    session_id=session_id,
                    metadata={"model_explicit": model_explicit},
                )
            )
        events = []
        message_meta = {}
        if input_files:
            message_meta["uhp_input_files"] = [str(path) for path in input_files]
        if download_dir is not None:
            message_meta["uhp_download_dir"] = str(download_dir)
        send_message = (
            HarnessMessage("user", prompt, metadata=message_meta) if message_meta else prompt
        )
        async for event in controller.send(session, send_message):
            events.append(event)
            if archive and getattr(adapter, "_kernel", None) is None:
                archive(event)
            if stream:
                if json_output:
                    click.echo(json.dumps(event.to_dict()))
                elif event.type == "message.delta":
                    click.echo(event.data.get("text", ""), nl=False)
        terminal = events[-1] if events else None
        if terminal is None or terminal.type != "run.completed":
            detail = terminal.data.get("error") if terminal is not None else "no events"
            raise RuntimeError(f"Harness run failed: {detail}")
        assistant = next(
            (
                event
                for event in reversed(events)
                if event.type == "message.created" and event.data.get("role") == "assistant"
            ),
            None,
        )
        content = str(assistant.data.get("content") or "") if assistant else ""
        v2_output = exported({key: content for key in archive.runs} if archive else None)
        usage = _protocol_usage(events)
        descriptor_meta = {}
        started = next((event for event in events if event.type == "run.started"), None)
        if started is not None:
            descriptor = started.data.get("descriptor") if isinstance(started.data, dict) else None
            if isinstance(descriptor, dict) and isinstance(descriptor.get("metadata"), dict):
                descriptor_meta = descriptor["metadata"]
        atif_written = _write_atif(
            atif_path,
            events,
            prompt=prompt,
            final_message=content,
            session_id=session.session_id,
            trajectory_id=terminal.run_id,
            harness=str(descriptor_meta.get("spec") or adapter.descriptor.id),
            provider=provider,
            model=model_name,
            prompt_tokens=usage.get("input_tokens"),
            completion_tokens=usage.get("output_tokens"),
            cost_usd=usage.get("cost_usd"),
        )
        if stream:
            if not json_output:
                click.echo()
            return events
        if json_output:
            click.echo(
                json.dumps(
                    {
                        "content": content,
                        "session_id": session.session_id,
                        "run_id": terminal.run_id,
                        "harness": adapter.descriptor.id,
                        "tokens_in": usage.get("input_tokens"),
                        "tokens_out": usage.get("output_tokens"),
                        "total_tokens": usage.get("total_tokens"),
                        "cost_usd": usage.get("cost_usd"),
                        "stopped_reason": _protocol_stopped_reason(events),
                        **({"atif": atif_written} if atif_written else {}),
                        **v2_output,
                        "events": [event.to_dict() for event in events],
                    },
                    indent=2,
                )
            )
        else:
            click.echo(content)
            click.echo(f"\nRun: {terminal.run_id}  Session: {session.session_id}")
        return events

    try:
        # Strands executes as a catalog HarnessSpec through HarnessKernel;
        # it is not an independently installed Harness Protocol adapter.
        catalog_spec = reference and reference.strip().lower() in {"strands", "aws-strands"}
        from contextlib import nullcontext
        from superqode.harness.atif_v2 import Archive

        if atif_v2 and atif_path:
            click.echo(
                "Legacy --atif is a separate content-bearing export. Keep it private.", err=True
            )
        with Archive(atif_v2, prompt, atif_messages) if atif_v2 else nullcontext() as archive:
            asyncio.run(_run_spec() if spec_path is not None or catalog_spec else _run_adapter())
    except Exception as exc:
        if json_output:
            click.echo(json.dumps({"error": str(exc), "success": False}, indent=2))
        else:
            click.echo(f"Error: {exc}", err=True)
        raise click.Abort() from exc


@harness.command("atif-recover")
@click.argument("source", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("target", type=click.Path(dir_okay=False, path_type=Path))
def harness_atif_recover(source, target):
    """Consolidate complete v2 event lines offline without replaying actions."""
    from superqode.harness.atif_v2 import recover_file

    try:
        recover_file(source, target)
    except Exception as exc:
        raise click.ClickException(
            "Recovery failed. Check the SDK, input and unused destination."
        ) from exc
    click.echo(str(target))


@harness.command("events")
@click.argument("run_id")
@click.option(
    "--store",
    "store_path",
    type=click.Path(path_type=Path),
    default=Path(".superqode/sessions"),
    show_default=True,
    help="Harness store directory",
)
@click.option("--after", type=int, default=0, show_default=True, help="First event index")
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def harness_events(run_id, store_path, after, json_output):
    """Show normalized events for a harness run."""
    from superqode.harness import FileHarnessStore

    store = FileHarnessStore(store_path)
    try:
        events = store.get_events(run_id, after=after)
    except KeyError as exc:
        raise click.ClickException(str(exc)) from exc

    payload = [event.to_dict() for event in events]
    if json_output:
        click.echo(json.dumps(payload, indent=2))
        return

    for index, event in enumerate(events, start=after):
        preview = (
            event.data.get("text") or event.data.get("status") or event.data.get("error") or ""
        )
        preview = str(preview).replace("\n", " ")
        if len(preview) > 100:
            preview = preview[:97] + "..."
        suffix = f"  {preview}" if preview else ""
        click.echo(f"{index:04d}  {event.type}{suffix}")


@harness.command("runs")
@click.option(
    "--store",
    "store_path",
    type=click.Path(path_type=Path),
    default=Path(".superqode/sessions"),
    show_default=True,
    help="Harness store directory",
)
@click.option("--session", "session_id", default=None, help="Filter by session id")
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def harness_runs(store_path, session_id, json_output):
    """List persisted harness runs."""
    from superqode.harness import FileHarnessStore

    store = FileHarnessStore(store_path)
    runs = store.list_runs(session_id=session_id)
    payload = [run.to_dict() for run in runs]
    if json_output:
        click.echo(json.dumps(payload, indent=2))
        return
    if not runs:
        click.echo("No harness runs found.")
        return
    for run in runs[:25]:
        workflow = " workflow" if run.metadata.get("workflow") else ""
        click.echo(
            f"{run.run_id}  {run.status:<14}  {run.harness:<22}  "
            f"{run.runtime:<14}  {run.prompt_preview}{workflow}"
        )


def _observed_model_identity(result):
    identities = {
        (str(e.data["provider"]), str(e.data["model"]))
        for e in getattr(result, "events", ())
        if "model" in e.type and e.data.get("provider") and e.data.get("model")
    }
    return next(iter(identities)) if len(identities) == 1 else (None, None)
