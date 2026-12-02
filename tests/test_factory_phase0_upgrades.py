"""Tests for Sprint 2 (Phase 0): custom workflows, frontier defaults, ACP/RLM adapters, and handoffs."""
# ruff: noqa: F811

import json

from click.testing import CliRunner
import pytest
import yaml

from test_factory_definition import project, git, rewrite, resolved  # noqa: F401
from superqode.commands.factory import factory
from superqode.factory.compiler import SUPPORTED_FACTORY_BACKENDS, compile_factory
from superqode.factory.contracts import extract_review_payload, extract_stage_output
from superqode.factory.definition import stage_task_role, validate_definition
from superqode.factory.templates import (
    DEFAULT_FRONTIER_MODEL,
    SECONDARY_LOCAL_MODEL,
    factory_template,
    resolve_default_model,
)
from superqode.workorders.models import WorkTaskRole


def test_frontier_first_defaults_with_secondary_local_option(monkeypatch):
    for key in (
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "DASHSCOPE_API_KEY",
        "ZAI_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    model, route = resolve_default_model()
    assert model == DEFAULT_FRONTIER_MODEL
    assert route == "best"

    data = factory_template("fix-and-verify")
    assert data["default_route"] == "best"
    assert data["inference"]["harnesses"]["coder"]["model"] == DEFAULT_FRONTIER_MODEL

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-env-only")
    assert resolve_default_model() == ("openai/gpt-5.3-codex", "best")

    local_model, local_route = resolve_default_model(prefer_local=True)
    assert local_model == SECONDARY_LOCAL_MODEL
    assert local_route == "no-subscription"

    local_data = factory_template("fix-and-verify", local=True)
    assert local_data["default_route"] == "no-subscription"
    assert local_data["inference"]["harnesses"]["coder"]["model"] == SECONDARY_LOCAL_MODEL


def test_user_defined_custom_roles_modes_and_parallel_branches(project):
    def customize(data):
        data["default_route"] = "best"
        data["governance"]["budget"]["max_workers"] = 2
        data["orchestration"]["stages"] = [
            {
                "id": "triage",
                "role": "triage",
                "goal": "Classify incoming ticket",
                "harness": "coder",
                "outputs": {
                    "decision": {
                        "type": "json",
                        "fields": {"needs-security": {"type": "boolean"}},
                    }
                },
            },
            {
                "id": "build-fix",
                "role": "patch-builder",
                "mode": "write",
                "goal": "Write the patch",
                "harness": "coder",
                "depends_on": ["triage"],
                "inputs": {"triage": {"stage": "triage", "output": "decision"}},
            },
            {
                "id": "security-audit",
                "role": "security-review",
                "goal": "Audit patch for vulnerabilities",
                "harness": "coder",
                "depends_on": ["build-fix"],
                "inputs": {"triage": {"stage": "triage", "output": "decision"}},
                "when": {"input": "triage", "field": "needs-security", "equals": True},
                "outputs": {"verdict": {"type": "review"}},
            },
            {
                "id": "qa-pass",
                "role": "qa-runner",
                "mode": "test",
                "goal": "Run verification suite",
                "harness": "coder",
                "depends_on": ["build-fix"],
            },
            {
                "id": "monitor-followup",
                "role": "monitor",
                "goal": "Check post-ship telemetry",
                "harness": "coder",
                "depends_on": ["qa-pass"],
            },
        ]

    rewrite(project, customize)
    plan = compile_factory(resolved(project), root=project, goal="Harden checkout flow")
    by_id = {task.task_id: task for task in plan.work_order.tasks}

    assert by_id["triage"].role == WorkTaskRole.INVESTIGATOR
    assert by_id["triage"].metadata["factory_role"] == "triage"
    assert not plan.harnesses["triage"]["execution_policy"]["allow_write"]

    assert by_id["build-fix"].role == WorkTaskRole.IMPLEMENTER
    assert plan.harnesses["build-fix"]["execution_policy"]["allow_write"]

    assert by_id["security-audit"].role == WorkTaskRole.REVIEWER
    assert not plan.harnesses["security-audit"]["execution_policy"]["allow_write"]

    assert by_id["qa-pass"].role == WorkTaskRole.TESTER
    assert not plan.harnesses["qa-pass"]["execution_policy"]["allow_write"]

    # Unknown custom role fails closed to read-only INVESTIGATOR
    assert by_id["monitor-followup"].role == WorkTaskRole.INVESTIGATOR
    assert not plan.harnesses["monitor-followup"]["execution_policy"]["allow_write"]
    assert stage_task_role({"role": "learn"}) == WorkTaskRole.INVESTIGATOR


@pytest.mark.parametrize("backend", ["uhp", "claude-agent-sdk", "codex-cli", "strands", "rlm"])
def test_compiler_supports_acp_sdk_and_rlm_stage_adapters(project, backend):
    assert backend in SUPPORTED_FACTORY_BACKENDS
    component = project / f".superqode/{backend}.yaml"
    extra = "  config:\n    adapter: acp\n" if backend == "uhp" else ""
    component.write_text(
        f"inherits: core\nruntime:\n  backend: {backend}\n{extra}"
        "model_policy:\n  primary: anthropic/claude-sonnet-4-6\n"
    )
    rewrite(
        project,
        lambda d: (
            d.update(default_route="best"),
            d["inference"]["harnesses"].update(
                ext={"path": f".superqode/{backend}.yaml", "model": "anthropic/claude-sonnet-4-6"}
            ),
            d["orchestration"]["stages"][0].update(harness="ext"),
        ),
    )
    plan = compile_factory(resolved(project), root=project, goal="Run multi-harness stage")
    task = plan.work_order.tasks[0]
    assert task.runtime == backend
    assert task.metadata["factory_backend"] == backend


def test_compiler_blocks_read_only_rlm_on_write_stage(project):
    component = project / ".superqode/rlm.yaml"
    component.write_text(
        "inherits: core\nruntime:\n  backend: rlm\n"
        "recursion:\n  enabled: true\n  write_policy: deny\n"
        "model_policy:\n  primary: anthropic/claude-sonnet-4-6\n"
    )
    rewrite(
        project,
        lambda d: (
            d.update(default_route="best"),
            d["inference"]["harnesses"].update(
                **{
                    "rlm-agent": {
                        "path": ".superqode/rlm.yaml",
                        "model": "anthropic/claude-sonnet-4-6",
                    }
                }
            ),
            d["orchestration"]["stages"][1].update(harness="rlm-agent"),
        ),
    )
    with pytest.raises(ValueError, match="cannot run a write stage"):
        compile_factory(resolved(project), root=project, goal="Should reject RLM write stage")


def test_tolerant_stage_handoff_extraction_handles_real_world_model_outputs():
    declarations = {
        "decision": {
            "type": "json",
            "fields": {
                "complexity": {"type": "string", "enum": ["small", "medium", "large"]},
                "needs-spec": {"type": "boolean"},
                "summary": {"type": "string"},
            },
        }
    }

    # 1. Thinking block + multiline fenced JSON after marker
    text_fenced = (
        "<think>Let me analyze this carefully.\n"
        'SUPERQODE_OUTPUT: {"decision":{"complexity":"large","needs-spec":true,"summary":"draft"}}\n'
        "</think>\n"
        "Investigation complete.\n"
        "SUPERQODE_OUTPUT:\n"
        "```json\n"
        '{\n  "decision": {\n    "complexity": "small",\n    "needs-spec": false,\n    "summary": "One-line bug fix"\n  }\n}\n'
        "```\n"
    )
    assert extract_stage_output({}, text_fenced, declarations) == {
        "decision": {"complexity": "small", "needs-spec": False, "summary": "One-line bug fix"}
    }

    # 2. Model echoed example earlier, then emitted real line last
    text_echoed = (
        'Example format: SUPERQODE_OUTPUT: {"decision":{"complexity":"large","needs-spec":true,"summary":"example"}}\n'
        'SUPERQODE_OUTPUT: {"decision":{"complexity":"medium","needs-spec":true,"summary":"Needs API design"}}\n'
    )
    assert extract_stage_output({}, text_echoed, declarations) == {
        "decision": {"complexity": "medium", "needs-spec": True, "summary": "Needs API design"}
    }

    # 3. Flat JSON keys auto-wrapped into sole declared JSON output
    text_flat = 'SUPERQODE_OUTPUT: {"complexity":"small","needs-spec":false,"summary":"Simple fix"}'
    assert extract_stage_output({}, text_flat, declarations) == {
        "decision": {"complexity": "small", "needs-spec": False, "summary": "Simple fix"}
    }

    # 4. Fenced JSON block with no SUPERQODE_OUTPUT prefix
    text_bare_fence = (
        "Here is my triage decision:\n"
        '```json\n{"complexity": "small", "needs-spec": false, "summary": "No spec required"}\n```\n'
    )
    assert extract_stage_output({}, text_bare_fence, declarations) == {
        "decision": {"complexity": "small", "needs-spec": False, "summary": "No spec required"}
    }

    # 5. Tolerant review payload with thinking + multiline JSON
    review_text = (
        "<think>Checking diff...</think>\n"
        "SUPERQODE_REVIEW:\n"
        '{\n  "verdict": "approved",\n  "summary": "Clean fix",\n  "issues": []\n}\n'
    )
    assert extract_review_payload({}, review_text) == {
        "verdict": "approved",
        "summary": "Clean fix",
        "issues": [],
    }


def test_cli_workflow_builder_and_bench_preview(project):
    runner = CliRunner()

    added = runner.invoke(
        factory,
        [
            "workflow",
            "add-stage",
            "security-audit",
            "--role",
            "security-review",
            "--goal",
            "Check auth and secrets",
            "--after",
            "implement",
            "--gate",
            "--project",
            str(project),
            "--json",
        ],
    )
    assert added.exit_code == 0, added.output
    payload = json.loads(added.output)
    assert payload["execution_role"] == "reviewer"

    shown = runner.invoke(factory, ["workflow", "show", "--project", str(project), "--json"])
    assert shown.exit_code == 0, shown.output
    stages = json.loads(shown.output)["stages"]
    assert any(s["id"] == "security-audit" and s["human_gate"] is True for s in stages)

    toggled = runner.invoke(
        factory, ["workflow", "set-gate", "security-audit", "--off", "--project", str(project)]
    )
    assert toggled.exit_code == 0, toggled.output

    removed = runner.invoke(
        factory, ["workflow", "remove-stage", "security-audit", "--project", str(project)]
    )
    assert removed.exit_code == 0, removed.output

    # Ensure factory.yaml stayed schema-valid
    validate_definition(yaml.safe_load((project / ".superqode/factory.yaml").read_text()))

    bench = runner.invoke(factory, ["bench", "--project", str(project), "--json"])
    assert bench.exit_code == 0, bench.output
    bench_data = json.loads(bench.output)
    assert bench_data["format"] == "superqode.factory-bench/1"
    assert bench_data["executed"] is False
    assert bench_data["candidates"]
