"""Q3: Save-as-Factory preset generator, validator, and non-destructive writer.

Generates a valid ``.superqode/factory.yaml`` from a Superagent Quorum configuration
(builder, reviewers, phases, auto_repair, max_iterations), validates it through
``factory.authoring.parse`` + ``factory.contracts.validate`` + ``factory.workflow.validate_composition``,
and refuses to silently overwrite an existing custom Factory configuration.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import tempfile
import re
from pathlib import Path
from typing import Any, Sequence

import yaml

from .ballot import canonical_member_id, validate_panel
from .rubric import normalize_phase


def _safe_factory_name(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", str(raw or "").strip().lower()).strip("-")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = "quorum-" + (cleaned or "factory")
    return cleaned[:64].rstrip("-") or "quorum-factory"


def build_quorum_factory_definition(
    *,
    name: str = "quorum-superagent",
    builder: str = "antigravity",
    reviewers: Sequence[str] = ("codex",),
    phases: Sequence[str] = ("plan", "build", "qa", "release"),
    policy: str = "severity-gated",
    auto_repair: bool = True,
    max_iterations: int = 2,
    execution_target: str = "local",
    acceptance_criteria: Sequence[str] = (),
    checks_only: bool = False,
) -> dict[str, Any]:
    """Build a schema-valid Software Factory definition with closed-circuit Quorum loops on every stage."""
    builder_id = canonical_member_id(builder) or "antigravity"
    reviewer_ids = validate_panel(list(reviewers), builder=builder_id, policy=policy)
    norm_phases = ["qa" if p == "verify" else normalize_phase(p) for p in phases] or ["build"]
    if not 1 <= max_iterations <= 8:
        raise ValueError("Choose between 1 and 8 Quorum rounds.")
    if any(m.startswith("local-") for m in [builder_id, *reviewer_ids]):
        raise ValueError(
            "Select CLI agents to save a portable Factory. Local model qualifications stay on this Mac."
        )
    rounds = max_iterations if auto_repair else 1
    # The native Factory DAG supports two iterations. Quorum uses the per-stage cap.
    bounded_iters = min(rounds, 2)
    target_mode = (
        "superagentos" if str(execution_target or "").strip().lower() == "superagentos" else "local"
    )
    criteria_list = [str(c).strip() for c in acceptance_criteria if str(c).strip()]
    if len(criteria_list) > 12 or sum(map(len, criteria_list)) > 6000:
        raise ValueError("Use up to 12 criteria totaling at most 6000 characters.")

    from superqode.factory.templates import factory_template

    definition = factory_template(local=True)
    definition["metadata"]["name"] = _safe_factory_name(name)
    definition["metadata"]["description"] = (
        f"Closed-circuit Quorum Software Factory: builder={builder_id}, "
        f"reviewers={', '.join(reviewer_ids)}, phases={', '.join(norm_phases)}, "
        f"target={target_mode}."
    )

    # Wire selected Quorum reviewers into actual compiled execution settings (routes + harnesses).
    # Use an explicit subscription-enabled Quorum default route so the Factory compiler permits
    # subscription runtimes while still keeping the existing no-subscription route intact.
    definition["default_route"] = "quorum-review"
    definition.setdefault("routes", {})["quorum-review"] = {
        "allow_cloud": True,
        "allow_subscription_runtimes": True,
        "prefer": list(reviewer_ids),
        "harness": "quorum-reviewer",
    }
    base_harness = dict(
        definition["inference"]["harnesses"].get("coder") or {"template": "default"}
    )
    definition["inference"]["harnesses"]["quorum-reviewer"] = {
        **base_harness,
        "model": f"subscription/{reviewer_ids[0]}",
    }

    def _stage_quorum(phase_name: str, *, include_producers: bool = False) -> dict[str, Any]:
        block: dict[str, Any] = {
            "builder": builder_id,
            "members": list(reviewer_ids),
            "policy": policy,
            "phase": phase_name,
            "max_review_rounds": rounds,
            "max_repairs": rounds - 1,
            "closed_circuit": True,
            "execution_target": target_mode,
        }
        if checks_only and phase_name == "qa":
            block.update(checks_only=True, closed_circuit=False)
        if include_producers:
            block["producers"] = [builder_id]
        if criteria_list:
            block["acceptance_criteria"] = list(criteria_list)
        return block

    stages: list[dict[str, Any]] = []
    prev_id: str | None = None

    if "plan" in norm_phases:
        stages.append(
            {
                "id": "plan",
                "title": "Plan (Closed-Circuit Quorum)",
                "role": "planner",
                "mode": "read_only",
                "harness": "coder",
                "outputs": {"plan": {"type": "text"}},
                "quorum": _stage_quorum("plan", include_producers=True),
                "goal": ("Agree on requirements, scope boundaries and acceptance checks."),
            }
        )
        prev_id = "plan"

    if "build" in norm_phases:
        implement_stage: dict[str, Any] = {
            "id": "implement",
            "title": "Build (Authorized Single Writer)",
            "role": "implementer",
            "mode": "write",
            "harness": "coder",
            "outputs": {"patch": {"type": "text"}},
            "quorum": _stage_quorum("build", include_producers=True),
            "goal": "Implement the authorized change as the single writer.",
        }
        if prev_id:
            implement_stage["depends_on"] = [prev_id]
            implement_stage["inputs"] = {"plan": {"stage": prev_id, "output": "plan"}}
        stages.append(implement_stage)

        review_stage: dict[str, Any] = {
            "id": "quorum-review",
            "title": "Cross-Review Gate (Closed-Circuit Quorum)",
            "role": "reviewer",
            "mode": "review",
            "harness": "quorum-reviewer",
            "depends_on": ["implement"],
            "inputs": {
                "candidate": {"stage": "implement", "output": "patch", "candidate_bound": True},
            },
            "outputs": {"decision": {"type": "review"}},
            "quorum": _stage_quorum("build"),
            "goal": (
                "Run independent Quorum review over the frozen diff "
                "against acceptance criteria and return a typed review verdict."
            ),
        }
        stages.append(review_stage)

    for phase, identifier, goal in [
        ("qa", "verify", "Verify the candidate and report evidence from protected checks."),
        (
            "release",
            "release",
            "Assess release readiness, risk and rollback. Require human approval.",
        ),
    ]:
        if phase not in norm_phases:
            continue
        stage = {
            "id": identifier,
            "goal": goal,
            "harness": "coder",
            "mode": "test" if phase == "qa" else "read_only",
            "role": "tester" if phase == "qa" else "release-manager",
            "quorum": _stage_quorum(phase, include_producers=True),
        }
        if stages:
            stage["depends_on"] = [stages[-1]["id"]]
        if phase == "release":
            stage["human_gate"] = True
        stages.append(stage)
    if not stages:
        raise ValueError("Choose one or more workflow stages.")
    definition["orchestration"]["stages"] = stages
    if "build" in norm_phases and auto_repair and bounded_iters >= 2:
        definition["orchestration"]["revision_loop"] = {
            "implement": "implement",
            "review": "quorum-review",
            "max_iterations": bounded_iters,
        }
    else:
        definition["orchestration"].pop("revision_loop", None)

    definition["governance"]["budget"]["max_workers"] = 1
    return definition


def preview_factory_preset(
    root: str | Path,
    *,
    name: str = "quorum-superagent",
    builder: str = "antigravity",
    reviewers: Sequence[str] = ("codex",),
    phases: Sequence[str] = ("plan", "build", "qa", "release"),
    policy: str = "severity-gated",
    auto_repair: bool = True,
    max_iterations: int = 2,
    execution_target: str = "local",
    acceptance_criteria: Sequence[str] = (),
    checks_only: bool = False,
) -> dict[str, Any]:
    """Generate and validate a Quorum Factory YAML preset without modifying the repository."""
    root_path = Path(root).resolve()
    target = root_path / ".superqode" / "factory.yaml"
    if target.resolve() != target:
        raise ValueError("Review the Factory definition inside the checkout without symlinks.")
    definition = build_quorum_factory_definition(
        name=name,
        builder=builder,
        reviewers=reviewers,
        phases=phases,
        policy=policy,
        auto_repair=auto_repair,
        max_iterations=max_iterations,
        execution_target=execution_target,
        acceptance_criteria=acceptance_criteria,
        checks_only=checks_only,
    )
    rendered = yaml.safe_dump(definition, sort_keys=False)

    # Validate via real Factory parser, contract validator, and revision loop expander.
    from superqode.factory.authoring import parse as parse_factory_yaml
    from superqode.factory.contracts import validate as validate_contracts
    from superqode.factory.workflow import expand as expand_workflow
    from superqode.factory.workflow import validate_composition

    parsed = parse_factory_yaml(root_path, rendered)
    parsed_data = parsed[0] if isinstance(parsed, tuple) else parsed
    validate_contracts(parsed_data["orchestration"]["stages"])
    validate_composition(parsed_data)
    expanded = expand_workflow(parsed_data)

    existing_custom = target.is_file()
    if existing_custom and target.stat().st_size > 250000:
        raise ValueError("Review the existing Factory in Studio before replacing it.")
    existing_text = target.read_bytes().decode("utf-8") if existing_custom else ""
    diff_text = "".join(
        difflib.unified_diff(
            existing_text.splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile=".superqode/factory.yaml (existing)",
            tofile=".superqode/factory.yaml (quorum preset)",
        )
    )

    return {
        "valid": True,
        "path": str(target),
        "existing_custom": existing_custom,
        "expected_file_digest": hashlib.sha256(existing_text.encode()).hexdigest()
        if existing_custom
        else "",
        "preview_digest": hashlib.sha256(
            f"{existing_custom}\0{existing_text}\0{rendered}".encode()
        ).hexdigest(),
        "omissions": [
            "Quorum loops use the saved team and policy. Evidence and prior approvals do not transfer.",
            "Factory Studio lets you customize stage harnesses, protected checks, budgets, and human gates.",
            "The review route permits vendor subscription calls. Review inference routes before running.",
        ],
        "expanded_stage_ids": [s["id"] for s in expanded],
        "closed_circuit_stages": [
            s["id"]
            for s in definition["orchestration"]["stages"]
            if s.get("quorum", {}).get("closed_circuit")
        ],
        "yaml": rendered,
        "diff": diff_text,
    }


def save_factory_preset(
    root: str | Path,
    *,
    name: str = "quorum-superagent",
    builder: str = "antigravity",
    reviewers: Sequence[str] = ("codex",),
    phases: Sequence[str] = ("plan", "build", "qa", "release"),
    policy: str = "severity-gated",
    auto_repair: bool = True,
    max_iterations: int = 2,
    execution_target: str = "local",
    acceptance_criteria: Sequence[str] = (),
    checks_only: bool = False,
    confirmed: bool = False,
    overwrite_custom: bool = False,
    preview_digest: str = "",
) -> dict[str, Any]:
    """Write a validated Quorum Factory preset to ``.superqode/factory.yaml``.

    Requires explicit ``confirmed=True``. Refuses to overwrite an existing custom
    ``.superqode/factory.yaml`` unless ``overwrite_custom=True`` is explicitly passed.
    """
    if confirmed is not True:
        raise ValueError("Confirm saving the Factory preset with confirmed=True")
    preview = preview_factory_preset(
        root,
        name=name,
        builder=builder,
        reviewers=reviewers,
        phases=phases,
        policy=policy,
        auto_repair=auto_repair,
        max_iterations=max_iterations,
        execution_target=execution_target,
        acceptance_criteria=acceptance_criteria,
        checks_only=checks_only,
    )
    if preview_digest and preview_digest != preview["preview_digest"]:
        raise ValueError("The Factory changed. Preview it again before saving.")
    if preview["existing_custom"] and not overwrite_custom:
        raise ValueError(
            "An existing custom .superqode/factory.yaml is present; "
            "preserve it or explicitly pass overwrite_custom=True after reviewing the diff."
        )
    if preview["existing_custom"]:
        # Studio archives both revisions when replacing a definition.
        from superqode.factory.authoring import save_definition

        save_definition(
            root,
            preview["yaml"],
            expected_file_digest=preview["expected_file_digest"],
            reason="Save a reviewed Quorum template as a Software Factory.",
        )
    else:
        # First export should produce just the portable YAML. Publish exclusively so a
        # concurrently created definition is never replaced by an unconfirmed write.
        path = Path(preview["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as handle:
            handle.write(preview["yaml"].encode())
            handle.flush()
            os.fsync(handle.fileno())
            os.link(handle.name, path)
    return {
        **preview,
        "saved": True,
    }


def _read_project_factory(root):
    """Read once, validate with Studio and resolve dependencies in a stable order."""
    from superqode.factory.authoring import parse, read_text
    from superqode.factory.definition import stage_task_role
    from superqode.workorders.models import WorkTaskRole

    root = Path(root).resolve()
    path = root / ".superqode" / "factory.yaml"
    if path.resolve() != path or not path.is_file():
        raise ValueError(
            "Choose a saved .superqode/factory.yaml inside this checkout without symlinks."
        )
    text = read_text(path)
    data, _ = parse(root, text)
    flow = data["orchestration"]
    pending = list(flow["stages"])
    done = set()
    stages = []
    built = False
    while pending:
        ready = next((st for st in pending if set(st.get("depends_on", [])) <= done), None)
        if ready is None:
            raise ValueError("Check the Factory stage dependencies.")
        pending.remove(ready)
        done.add(ready["id"])
        role = stage_task_role(ready)
        writer = role == WorkTaskRole.IMPLEMENTER
        q = ready.get("quorum", {})
        phase = q.get("phase") or (
            "build" if writer else "qa" if built or role == WorkTaskRole.TESTER else "plan"
        )
        if (
            not q.get("phase")
            and not built
            and role == WorkTaskRole.TESTER
            and any(stage_task_role(st) == WorkTaskRole.IMPLEMENTER for st in pending)
        ):
            # Test-first factories draft the failing test as a proposal for the sole writer.
            phase = "plan"
            ready = {
                **ready,
                "goal": (
                    "Propose the failing test for the next writer to add before implementation. "
                    + ready["goal"]
                ),
            }
        built |= writer
        stages.append(
            {
                **ready,
                "phase": phase,
                "writer": writer,
                "title": ready.get("title", ready["id"]),
                "has_quorum": bool(q),
                "human_gate": bool(ready.get("human_gate")),
            }
        )
    info = {
        "exists": True,
        "valid": True,
        "path": str(path),
        "digest": hashlib.sha256(text.encode()).hexdigest(),
        "name": data["metadata"]["name"],
        "description": data["metadata"].get("description", ""),
        "stages": stages,
        "stage_count": len(stages),
        "closed_circuit_count": sum(
            st.get("quorum", {}).get("closed_circuit", st["has_quorum"]) for st in stages
        ),
        "checks": sorted(data["improvement"]["checks"]),
        "acceptance_checks": flow["acceptance_checks"],
        "requirements_count": len(data["data_context"].get("requirements", {})),
        "has_revision_loop": bool(flow.get("revision_loop")),
    }
    return data, info


def inspect_project_factory(root: str | Path) -> dict[str, Any]:
    path = Path(root).resolve() / ".superqode" / "factory.yaml"
    if not path.is_file():
        return {"exists": False, "path": str(path)}
    try:
        return _read_project_factory(root)[1]
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return {"exists": True, "valid": False, "path": str(path), "error": str(exc)}


def import_factory_to_quorum_config(
    root: str | Path,
    *,
    builder: str = "codex",
    reviewers: Sequence[str] = ("grok",),
    policy: str = "severity-gated",
    execution_target: str = "local",
    superagentos: dict[str, Any] | None = None,
    use_selected_team: bool = True,
    max_rounds: int = 3,
    on_exhaustion: str = "pause",
    chair: str = "",
    max_provider_calls: int = 24,
    serial_reviewers: bool | None = None,
    max_wall_seconds: int = 1800,
    timeout_s: int = 300,
    factory_digest: str = "",
    mode: str = "independent_parallel",
) -> dict[str, Any]:
    """Compile Studio goals and approval gates without granting new provider or shell access."""
    from .workflow import StageSpec, WorkflowConfig, normalize_workflow_config

    data, info = _read_project_factory(root)
    if factory_digest and info["digest"] != factory_digest:
        raise ValueError("Factory changed on disk. Reload its template before running.")
    if not reviewers:
        raise ValueError("Choose an independent reviewer.")
    requirements = data["data_context"].get("requirements", {})
    flow = data["orchestration"]
    loop = flow.get("revision_loop", {})
    by_id = {s["id"]: s for s in info["stages"]}
    qa_modes = {
        s.get("quorum", {}).get("checks_only", False) for s in info["stages"] if s["phase"] == "qa"
    }
    if len(qa_modes) > 1:
        raise ValueError("Use one verification mode for all Factory verification stages.")
    # A single-round exported template has the same typed review even without a DAG loop.
    review = by_id.get("quorum-review", {})
    if not loop and (
        by_id.get("implement", {}).get("writer")
        and review.get("depends_on") == ["implement"]
        and review.get("mode") == "review"
        and review.get("quorum", {}).get("phase") == "build"
    ):
        loop = {"implement": "implement", "review": "quorum-review", "max_iterations": 1}
    stages = []
    for raw in info["stages"]:
        sid = raw["id"]
        if raw.get("when"):
            raise ValueError(
                f"{sid} has a conditional dependency. Use Factory Studio for conditional stages."
            )
        if sid == loop.get("review"):
            continue
        group = [raw]
        if sid == loop.get("implement"):
            group.append(by_id[loop["review"]])
        blocks = [st.get("quorum", {}) for st in group]
        for block in blocks:
            if block.get("execution_target", execution_target) != execution_target:
                raise ValueError(f"Choose {block['execution_target']} for Factory stage {sid}.")
        q = {key: value for block in blocks for key, value in block.items()}
        producers, panel = [builder], list(reviewers)
        if not use_selected_team:
            producers = q.get("producers") or [q.get("builder") or builder]
            panel = q.get("members") or panel
        parts = []
        checks = []
        for item in group:
            parts.append(item["goal"])
            for key, req in requirements.items():
                if item["id"] in req["stages"]:
                    parts.append(f"{key}: {req['description']}")
                    checks.extend(req["checks"])
            checks.extend(item.get("checks", []))
            parts.extend(item.get("quorum", {}).get("acceptance_criteria", []))
        checks.extend(flow["acceptance_checks"])
        if checks:
            parts.append(
                "Acceptance checks (require evidence, never assume they ran): "
                + ", ".join(dict.fromkeys(checks))
            )
        goal = "\n".join(dict.fromkeys(parts))
        if len(goal) > 8192:
            raise ValueError(f"Shorten the combined requirements for {sid} to 8192 characters.")
        rounds = min(
            min(
                max_rounds,
                block.get("max_review_rounds", max_rounds),
                block.get("max_repairs", max_rounds - 1) + 1,
            )
            for block in blocks
        )
        if sid == loop.get("implement") and "max_review_rounds" not in q:
            rounds = min(rounds, loop["max_iterations"])
        if raw["writer"] and not raw.get("permissions", {}).get(
            "allow_write", data["governance"]["permissions"].get("allow_write", False)
        ):
            raise ValueError(f"Factory permissions disallow the writer in {sid}.")
        stages.append(
            StageSpec(
                id=sid,
                phase=raw["phase"],
                kind="build" if raw["writer"] else "consensus",
                producers=producers,
                reviewers=panel,
                policy=q.get("policy", policy),
                mode=mode if raw["phase"] == "plan" else "producer_first",
                max_rounds=rounds,
                timeout_s=timeout_s,
                goal=goal,
                human_gate=any(item.get("human_gate") for item in group),
            )
        )
    cfg = normalize_workflow_config(
        WorkflowConfig(
            name=info["name"],
            execution_target=execution_target,
            superagentos=superagentos or {},
            stages=stages,
            policy=policy,
            on_exhaustion=on_exhaustion,
            chair=chair,
            max_rounds=max_rounds,
            max_provider_calls=max_provider_calls,
            challenge=mode == "independent_parallel" and any(st.phase == "plan" for st in stages),
            checks_only=True in qa_modes,
            max_wall_seconds=max_wall_seconds,
            timeout_s=timeout_s,
            serial_reviewers=(
                execution_target != "superagentos" if serial_reviewers is None else serial_reviewers
            ),
        )
    )
    return {"factory": info, "config": cfg.to_dict()}


def workflow_factory_preview(root, run):
    """Derive a Factory preset from an agreed workflow without recreating prior authority."""
    if not run.get("reviewed"):
        raise ValueError("Finish reviewing the workflow before creating a Factory.")
    stages = run["config"]["stages"]
    build = next((stage for stage in stages if stage["kind"] == "build"), None)
    if not build or any(m.startswith("local-") for m in build["reviewers"]):
        raise ValueError(
            "Factory presets need a build and native CLI reviewers. Export the exact workflow instead."
        )
    return preview_factory_preset(
        root,
        name=run["config"]["name"],
        builder=build["producers"][0],
        reviewers=build["reviewers"],
        policy=build["policy"],
        phases=[stage["phase"] for stage in stages],
        checks_only=run["config"].get("checks_only") is True,
        auto_repair=build["max_rounds"] > 1,
        max_iterations=build["max_rounds"],
        execution_target=str(run["config"].get("execution_target") or "local"),
    )
