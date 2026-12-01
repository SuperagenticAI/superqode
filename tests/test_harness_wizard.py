"""Tests for the interactive harness wizard builder."""

from __future__ import annotations

import pytest

from superqode.harness import (
    WizardAnswers,
    build_wizard_spec,
    harness_spec_to_dict,
    load_harness_spec,
    save_harness_spec,
)
from superqode.harness.spec import WorkflowMode


def test_wizard_coding_starter_sets_metadata():
    spec = build_wizard_spec(WizardAnswers(name="c", starter="coding"))
    assert spec.name == "c"
    assert spec.metadata["built_with"] == "harness wizard"


def test_wizard_workbench_starter():
    spec = build_wizard_spec(WizardAnswers(name="wb", starter="workbench"))
    assert spec.name == "wb"
    assert spec.metadata["template"] == "workbench"


def test_wizard_core_starter():
    spec = build_wizard_spec(WizardAnswers(name="co", starter="core"))
    assert spec.name == "co"
    assert spec.metadata["template"] == "core"


def test_wizard_permission_choices_apply():
    spec = build_wizard_spec(
        WizardAnswers(
            name="ro",
            starter="coding",
            allow_write=False,
            allow_shell=False,
        )
    )
    assert spec.execution_policy.allow_read is True
    assert spec.execution_policy.allow_write is False
    assert spec.execution_policy.allow_shell is False


def test_wizard_model_override():
    spec = build_wizard_spec(
        WizardAnswers(name="m", starter="coding", provider="lmstudio", model="qwen3-coder-30b")
    )
    assert spec.model_policy.primary == "lmstudio/qwen3-coder-30b"


def test_wizard_prompt_format_override():
    spec = build_wizard_spec(WizardAnswers(name="p", starter="coding", tool_call_format="prompt"))
    assert spec.model_policy.tool_call_format == "prompt"


def test_wizard_workflow_preset_builds_chain():
    spec = build_wizard_spec(
        WizardAnswers(name="team", starter="coding", workflow_preset="plan-implement-review")
    )
    assert spec.workflow.mode == WorkflowMode.CHAIN
    assert len(spec.agents) == 3
    assert {a.id for a in spec.agents} == {"planner", "implementer", "reviewer"}


def test_wizard_no_tool_stays_locked():
    spec = build_wizard_spec(
        WizardAnswers(name="think", starter="no-tool", allow_write=True, allow_shell=True)
    )
    assert spec.is_no_tool
    assert spec.execution_policy.allow_write is False
    assert spec.execution_policy.allow_shell is False


def test_wizard_unknown_starter_rejected():
    with pytest.raises(ValueError):
        build_wizard_spec(WizardAnswers(name="x", starter="does-not-exist"))


def test_wizard_spec_round_trips_to_yaml(tmp_path):
    spec = build_wizard_spec(
        WizardAnswers(name="rt", starter="coding", workflow_preset="plan-implement-review")
    )
    path = save_harness_spec(spec, tmp_path / "wizard.yaml")
    reloaded = load_harness_spec(path)
    assert harness_spec_to_dict(reloaded)["name"] == "rt"
    assert reloaded.workflow.preset == "plan-implement-review"
