"""User-defined workflow builder and multi-harness bench CLI commands."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import click
import yaml

from superqode.factory.definition import (
    load_factory,
    project_path,
    stage_task_role,
    validate_definition,
)


def _load_mutable_factory(project: str) -> tuple[Path, dict[str, Any]]:
    root = Path(project).resolve()
    definition = load_factory(root=root)
    if definition.legacy:
        raise ValueError(
            "Routing-only factory.yaml cannot be edited as a workflow. "
            "Initialize a FactorySpec first with `sq factory init`."
        )
    return definition.path, definition.data


def _save_factory(path: Path, data: dict[str, Any]) -> None:
    validate_definition(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


@click.group("workflow")
def workflow():
    """Inspect and edit your repo-baked custom Factory workflow stages."""
    pass


@workflow.command("show")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def workflow_show(project: str, json_output: bool):
    """Show the current workflow stages, roles, dependencies, and human gates."""
    try:
        _, data = _load_mutable_factory(project)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    harnesses = data["inference"]["harnesses"]
    rows = []
    for stage in data["orchestration"]["stages"]:
        mapped = stage_task_role(stage).value
        binding = harnesses.get(stage["harness"], {})
        rows.append(
            {
                "id": stage["id"],
                "role": stage["role"],
                "execution_role": mapped,
                "mode": stage.get("mode", ""),
                "harness": stage["harness"],
                "model": binding.get("model", ""),
                "depends_on": stage.get("depends_on", []),
                "human_gate": bool(stage.get("human_gate", False)),
                "when": stage.get("when"),
            }
        )
    if json_output:
        click.echo(json.dumps({"name": data["metadata"]["name"], "stages": rows}, indent=2))
        return

    click.echo(f"Workflow: {data['metadata']['name']} ({len(rows)} stages)")
    for row in rows:
        deps = ", ".join(row["depends_on"]) if row["depends_on"] else "start"
        gate = " [HUMAN GATE]" if row["human_gate"] else ""
        cond = f" [when {row['when']['input']}={row['when']['equals']}]" if row["when"] else ""
        click.echo(
            f"  - {row['id']} (role={row['role']} -> {row['execution_role']}, "
            f"harness={row['harness']}, after={deps}){gate}{cond}"
        )


@workflow.command("add-stage")
@click.argument("stage_id")
@click.option(
    "--role",
    required=True,
    help="Custom or built-in stage role (e.g. triage, security-review, implement)",
)
@click.option("--goal", required=True, help="Instruction goal for this stage")
@click.option(
    "--mode",
    type=click.Choice(["read_only", "write", "review", "test"]),
    default=None,
    help="Optional explicit execution mode overriding role inference",
)
@click.option("--harness", default="coder", help="Harness binding id from inference.harnesses")
@click.option("--after", default="", help="Comma-separated upstream stage IDs")
@click.option("--gate/--no-gate", default=False, help="Require human approval at this stage")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def workflow_add_stage(
    stage_id: str,
    role: str,
    goal: str,
    mode: str | None,
    harness: str,
    after: str,
    gate: bool,
    project: str,
    json_output: bool,
):
    """Add a custom stage to .superqode/factory.yaml and validate the workflow."""
    try:
        path, data = _load_mutable_factory(project)
        stage: dict[str, Any] = {
            "id": stage_id,
            "role": role,
            "goal": goal,
            "harness": harness,
        }
        if mode:
            stage["mode"] = mode
        deps = [item.strip() for item in after.split(",") if item.strip()]
        if deps:
            stage["depends_on"] = deps
        if gate:
            stage["human_gate"] = True
        data["orchestration"]["stages"].append(stage)
        _save_factory(path, data)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    result = {
        "added": stage_id,
        "role": role,
        "execution_role": stage_task_role(stage).value,
        "path": str(path),
    }
    if json_output:
        click.echo(json.dumps(result, indent=2))
    else:
        click.echo(
            f"Added stage '{stage_id}' (role={role} -> {result['execution_role']}) to {path}"
        )


@workflow.command("remove-stage")
@click.argument("stage_id")
@click.option("--project", default=".", type=click.Path(file_okay=False))
def workflow_remove_stage(stage_id: str, project: str):
    """Remove a stage from .superqode/factory.yaml (fails if other stages depend on it)."""
    try:
        path, data = _load_mutable_factory(project)
        stages = data["orchestration"]["stages"]
        remaining = [s for s in stages if s["id"] != stage_id]
        if len(remaining) == len(stages):
            raise ValueError(f"Stage '{stage_id}' not found")
        data["orchestration"]["stages"] = remaining
        _save_factory(path, data)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Removed stage '{stage_id}' from {path}")


@workflow.command("connect")
@click.argument("stage_id")
@click.option("--after", required=True, help="Upstream stage ID that must finish first")
@click.option("--project", default=".", type=click.Path(file_okay=False))
def workflow_connect(stage_id: str, after: str, project: str):
    """Connect STAGE_ID to run after an upstream stage (with cycle checking)."""
    try:
        path, data = _load_mutable_factory(project)
        stage = next((s for s in data["orchestration"]["stages"] if s["id"] == stage_id), None)
        if stage is None:
            raise ValueError(f"Stage '{stage_id}' not found")
        deps = list(stage.get("depends_on", []))
        if after not in deps:
            deps.append(after)
        stage["depends_on"] = deps
        _save_factory(path, data)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Connected '{stage_id}' after '{after}' in {path}")


@workflow.command("set-gate")
@click.argument("stage_id")
@click.option("--on/--off", "enabled", default=True, help="Enable or disable human gate")
@click.option("--project", default=".", type=click.Path(file_okay=False))
def workflow_set_gate(stage_id: str, enabled: bool, project: str):
    """Enable or disable a human approval gate on STAGE_ID."""
    try:
        path, data = _load_mutable_factory(project)
        stage = next((s for s in data["orchestration"]["stages"] if s["id"] == stage_id), None)
        if stage is None:
            raise ValueError(f"Stage '{stage_id}' not found")
        stage["human_gate"] = bool(enabled)
        _save_factory(path, data)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Stage '{stage_id}' human_gate={'on' if enabled else 'off'} in {path}")


@workflow.command("archetype")
@click.argument(
    "name",
    type=click.Choice(
        ["amp-ship-fast", "warp-issue-to-pr", "parallel-review-qa", "kiro-full-loop"]
    ),
)
@click.option("--model", default="", help="Override frontier model for all harnesses")
@click.option("--owner", default="", help="Accountable owner for Ship/Show direct-to-main delivery")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def workflow_apply_archetype(name: str, model: str, owner: str, project: str, json_output: bool):
    """Apply a ready-to-customize industry workflow archetype to .superqode/factory.yaml."""
    from superqode.factory.demo import workflow_archetype

    try:
        root = Path(project).resolve()
        data = workflow_archetype(name, model=model, owner=owner)
        path = project_path(root, ".superqode/factory.yaml")
        path.parent.mkdir(parents=True, exist_ok=True)
        _save_factory(path, data)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    summary = {
        "archetype": name,
        "name": data["metadata"]["name"],
        "stages": [s["id"] for s in data["orchestration"]["stages"]],
        "delivery_mode": data["governance"].get("delivery", {}).get("mode", "pull_request"),
        "path": str(path),
    }
    if json_output:
        click.echo(json.dumps(summary, indent=2))
    else:
        click.echo(
            f"Applied archetype '{name}' ({len(summary['stages'])} stages, "
            f"delivery={summary['delivery_mode']}) to {path}"
        )


@click.command("bench")
@click.option("--project", default=".", type=click.Path(file_okay=False))
@click.option(
    "--harnesses",
    default="",
    help="Comma-separated harness spec names/paths to compare (defaults to Factory harnesses)",
)
@click.option(
    "--model", "model_ref", default="", help="Override provider/model for fair same-model bakeoff"
)
@click.option("--tasks", "tasks_path", default="", help="Benchmark tasks YAML file")
@click.option("--repetitions", default=1, type=int, help="Repetitions per task (1-10)")
@click.option(
    "--execute", is_flag=True, help="Actually run model calls (default previews the bakeoff plan)"
)
@click.option("--json", "json_output", is_flag=True, help="Emit JSON")
def bench(
    project: str,
    harnesses: str,
    model_ref: str,
    tasks_path: str,
    repetitions: int,
    execute: bool,
    json_output: bool,
):
    """Compare harnesses on your Factory tasks and produce a Pareto scorecard."""
    from superqode.factory.snapshot import resolve_factory

    root = Path(project).resolve()
    try:
        definition = load_factory(root=root)
        snapshot = resolve_factory(definition)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc

    selected = [h.strip() for h in harnesses.split(",") if h.strip()]
    if not selected:
        selected = list(snapshot.payload["harnesses"].keys())

    candidates = []
    for name in selected:
        spec = snapshot.payload["harnesses"].get(name)
        if spec is None:
            candidates.append(
                {"name": name, "backend": "external", "model": model_ref or "(from spec)"}
            )
        else:
            candidates.append(
                {
                    "name": name,
                    "backend": spec.get("runtime", {}).get("backend", "builtin"),
                    "model": model_ref or spec.get("model_policy", {}).get("primary", ""),
                }
            )

    resolved_tasks = tasks_path.strip()
    if resolved_tasks:
        tasks_candidate = Path(resolved_tasks).expanduser()
        if not tasks_candidate.is_absolute():
            project_candidate = root / tasks_candidate
            if project_candidate.is_file():
                tasks_candidate = project_candidate
        resolved_tasks = (
            str(tasks_candidate.resolve()) if tasks_candidate.is_file() else str(tasks_candidate)
        )
    else:
        default_bench = project_path(root, ".superqode/factory-benchmarks/tasks.yaml")
        if default_bench.is_file():
            resolved_tasks = str(default_bench)

    plan = {
        "format": "superqode.factory-bench/1",
        "project": str(root),
        "factory": snapshot.payload["definition"]["metadata"]["name"],
        "snapshot_digest": snapshot.digest,
        "tasks": resolved_tasks or "(not yet drafted; run `sq factory benchmark draft`)",
        "repetitions": max(1, min(10, repetitions)),
        "candidates": candidates,
        "executed": False,
    }

    if execute:
        if not resolved_tasks or not Path(resolved_tasks).is_file():
            raise click.ClickException(
                "No benchmark tasks file found. Pass --tasks <path> or draft one with `sq factory benchmark draft`."
            )
        from superqode.harness.bench import HarnessBenchManifest, run_harness_bench

        effective_model_ref = model_ref.strip() or (candidates[0]["model"] if candidates else "")
        provider_name = ""
        model_name = ""
        if "/" in effective_model_ref:
            provider_name, model_name = effective_model_ref.split("/", 1)
        elif candidates:
            first_spec = snapshot.payload["harnesses"].get(candidates[0]["name"]) or {}
            policy = first_spec.get("model_policy") or {}
            provider_name = str(policy.get("provider") or "").strip()
            model_name = str(policy.get("model") or effective_model_ref).strip()
        if not provider_name or not model_name:
            raise click.ClickException(
                "Benchmark execution requires a fixed provider/model. "
                "Pass --model provider/model (for example anthropic/claude-sonnet-4-6)."
            )

        run_id = f"bench-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
        run_root = project_path(root, f".superqode/factory-benchmarks/runs/{run_id}")
        specs_dir = run_root / "specs"
        output_dir = run_root / "scorecard"
        spec_paths: list[str] = []
        for candidate in candidates:
            name = candidate["name"]
            direct_path = Path(name).expanduser()
            if not direct_path.is_absolute():
                rel_candidate = root / direct_path
                if rel_candidate.is_file():
                    direct_path = rel_candidate
            if direct_path.is_file():
                spec_paths.append(str(direct_path.resolve()))
                continue
            resolved_spec = snapshot.payload["harnesses"].get(name)
            if resolved_spec is None:
                raise click.ClickException(
                    f"Harness '{name}' is neither a Factory harness binding nor an existing spec file."
                )
            specs_dir.mkdir(parents=True, exist_ok=True)
            spec_file = specs_dir / f"{name}.yaml"
            spec_file.write_text(yaml.safe_dump(resolved_spec, sort_keys=False), encoding="utf-8")
            spec_paths.append(str(spec_file.resolve()))

        if len(spec_paths) < 2:
            raise click.ClickException(
                "HarnessBench requires at least two harness specs to compare. "
                "Pass --harnesses a,b or define multiple harnesses in .superqode/factory.yaml."
            )

        manifest = HarnessBenchManifest(
            bench_id=f"{plan['factory']}-{run_id}",
            tasks=str(Path(resolved_tasks).expanduser().resolve()),
            specs=tuple(spec_paths),
            provider=provider_name,
            model=model_name,
            working_dir=str(root),
            repetitions=plan["repetitions"],
            live=True,
            manifest_dir=str(root),
        )
        try:
            report = asyncio.run(run_harness_bench(manifest, output_dir=output_dir, live=True))
        except Exception as exc:
            raise click.ClickException(str(exc)) from exc
        plan["executed"] = True
        plan["output_dir"] = str(output_dir)
        plan["report"] = report

    if json_output:
        click.echo(json.dumps(plan, indent=2))
        return

    click.echo(f"Factory Bench: {plan['factory']} ({plan['snapshot_digest'][:19]}...)")
    click.echo(f"Tasks: {plan['tasks']}  Repetitions: {plan['repetitions']}")
    for row in candidates:
        click.echo(f"  - {row['name']}  backend={row['backend']}  model={row['model']}")
    if not execute:
        click.echo(
            "Preview only (0 model calls). Pass --execute with a --tasks file to run the bakeoff."
        )
