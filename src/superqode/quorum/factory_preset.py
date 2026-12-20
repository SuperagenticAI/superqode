"""Q3: Save-as-Factory preset generator, validator, and non-destructive writer.

Generates a valid ``.superqode/factory.yaml`` from a Superagent Quorum configuration
(builder, reviewers, phases, auto_repair, max_iterations), validates it through
``factory.authoring.parse`` + ``factory.contracts.validate`` + ``factory.workflow.validate_composition``,
and refuses to silently overwrite an existing custom Factory configuration.
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Sequence

import yaml

from superqode.factory.authoring import parse as parse_factory_yaml
from superqode.factory.contracts import validate as validate_contracts
from superqode.factory.templates import factory_template
from superqode.factory.workflow import expand as expand_workflow
from superqode.factory.workflow import validate_composition

from .ballot import canonical_member_id, validate_panel
from .rubric import normalize_phase


def build_quorum_factory_definition(
    *,
    name: str = "quorum-superagent",
    builder: str = "antigravity",
    reviewers: Sequence[str] = ("codex",),
    phases: Sequence[str] = ("plan", "build", "qa", "release"),
    auto_repair: bool = True,
    max_iterations: int = 2,
) -> dict[str, Any]:
    """Build a schema-valid Software Factory definition backed by Quorum review stages."""
    builder_id = canonical_member_id(builder) or "antigravity"
    reviewer_ids = validate_panel(list(reviewers), builder=builder_id, policy="severity-gated")
    norm_phases = [normalize_phase(p) for p in phases] or ["build"]
    bounded_iters = min(max(int(max_iterations), 1), 2) if auto_repair else 1

    definition = factory_template(local=True)
    definition["metadata"]["name"] = str(name or "quorum-superagent").strip() or "quorum-superagent"
    definition["metadata"]["description"] = (
        f"Superagent Quorum workflow: builder={builder_id}, "
        f"reviewers={', '.join(reviewer_ids)}, phases={', '.join(norm_phases)}."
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

    stages: list[dict[str, Any]] = []
    prev_id: str | None = None

    if "plan" in norm_phases:
        stages.append(
            {
                "id": "plan",
                "role": "planner",
                "mode": "read_only",
                "harness": "coder",
                "outputs": {"plan": {"type": "text"}},
                "goal": (
                    f"Produce a concise implementation plan for {builder_id} covering requirements, "
                    "scope boundaries, and acceptance checks."
                ),
            }
        )
        prev_id = "plan"

    implement_stage: dict[str, Any] = {
        "id": "implement",
        "role": "implementer",
        "mode": "write",
        "harness": "coder",
        "outputs": {"patch": {"type": "text"}},
        "goal": f"Implement the authorized change cleanly as single writer ({builder_id}).",
    }
    if prev_id:
        implement_stage["depends_on"] = [prev_id]
        implement_stage["inputs"] = {"plan": {"stage": prev_id, "output": "plan"}}
    stages.append(implement_stage)

    review_stage: dict[str, Any] = {
        "id": "quorum-review",
        "role": "reviewer",
        "mode": "review",
        "harness": "quorum-reviewer",
        "depends_on": ["implement"],
        "inputs": {
            "candidate": {"stage": "implement", "output": "patch", "candidate_bound": True},
        },
        "outputs": {"decision": {"type": "review"}},
        "quorum": {
            "builder": builder_id,
            "members": list(reviewer_ids),
            "policy": "severity-gated",
            "phase": "build" if "build" in norm_phases else norm_phases[0],
            "max_review_rounds": 1 if len(reviewer_ids) == 1 else 2,
        },
        "goal": (
            f"Run independent Quorum review ({', '.join(reviewer_ids)}) over the exact candidate "
            "and return a typed review verdict."
        ),
    }
    stages.append(review_stage)

    if "qa" in norm_phases or "release" in norm_phases:
        verify_stage: dict[str, Any] = {
            "id": "verify",
            "role": "tester",
            "mode": "test",
            "harness": "coder",
            "depends_on": ["quorum-review"],
            "inputs": {
                "decision": {
                    "stage": "quorum-review",
                    "output": "decision",
                    "candidate_bound": True,
                }
            },
            "goal": ("Run protected verification checks and preserve human release authorization."),
        }
        if "release" in norm_phases:
            verify_stage["human_gate"] = True
        stages.append(verify_stage)

    definition["orchestration"]["stages"] = stages
    if auto_repair and bounded_iters >= 2:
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
    auto_repair: bool = True,
    max_iterations: int = 2,
) -> dict[str, Any]:
    """Generate and validate a Quorum Factory YAML preset without modifying the repository."""
    root_path = Path(root).resolve()
    target = root_path / ".superqode" / "factory.yaml"
    definition = build_quorum_factory_definition(
        name=name,
        builder=builder,
        reviewers=reviewers,
        phases=phases,
        auto_repair=auto_repair,
        max_iterations=max_iterations,
    )
    rendered = yaml.safe_dump(definition, sort_keys=False)

    # Validate via real Factory parser, contract validator, and revision loop expander.
    parsed = parse_factory_yaml(root_path, rendered)
    parsed_data = parsed[0] if isinstance(parsed, tuple) else parsed
    validate_contracts(parsed_data["orchestration"]["stages"])
    validate_composition(parsed_data)
    expanded = expand_workflow(parsed_data)

    existing_custom = target.is_file()
    existing_text = target.read_text(encoding="utf-8") if existing_custom else ""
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
        "expanded_stage_ids": [s["id"] for s in expanded],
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
    auto_repair: bool = True,
    max_iterations: int = 2,
    confirmed: bool = False,
    overwrite_custom: bool = False,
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
        auto_repair=auto_repair,
        max_iterations=max_iterations,
    )
    if preview["existing_custom"] and not overwrite_custom:
        raise ValueError(
            "An existing custom .superqode/factory.yaml is present; "
            "preserve it or explicitly pass overwrite_custom=True after reviewing the diff."
        )
    target = Path(preview["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(preview["yaml"], encoding="utf-8")
    return {
        **preview,
        "saved": True,
    }
