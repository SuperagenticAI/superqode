"""Tests for Sprint 4: Stage stash, path telemetry, SuperGauge 2.0 probes, test preservation, and economics."""
# ruff: noqa: F811

import asyncio
import json
from pathlib import Path
import subprocess
import sys

from click.testing import CliRunner
import pytest

from test_factory_definition import project, git, rewrite, admitted  # noqa: F401
from test_factory_verification import make_completed, simulated_probes  # noqa: F401
from superqode.commands.factory import factory
from superqode.factory import economics, probes, telemetry, verification
from superqode.workorders import runner, stash


def test_clean_context_stage_stash_writes_previews_and_manifest(project):
    entry = stash.write_stash_entry(
        project,
        "wo_test_stash_1",
        category="decisions",
        name="triage",
        payload={"complexity": "small", "needs_spec": False, "summary": "Fix calc bug"},
    )
    assert (
        entry["relative_path"]
        == ".superqode/workorders/wo_test_stash_1/stash/decisions/triage.json"
    )
    entries = stash.list_stash_entries(project, "wo_test_stash_1")
    assert len(entries) == 1
    manifest = stash.stash_manifest_prompt(project, "wo_test_stash_1")
    assert "Stage workspace stash" in manifest
    assert "triage.json" in manifest


def test_test_preservation_guard_catches_deleted_or_skipped_tests(project):
    (project / "tests").mkdir()
    test_file = project / "tests/test_app.py"
    test_file.write_text(
        "def test_answer():\n    assert 42 == 42\n\ndef test_other():\n    assert True\n"
    )
    git(project, "add", "tests/test_app.py")
    git(project, "commit", "-qm", "Add baseline tests")
    baseline = git(project, "rev-parse", "HEAD")

    # 1. Clean edit preserving tests -> preserved=True
    (project / "app.py").write_text("answer = 43\n")
    git(project, "add", "app.py")
    clean_tree = git(project, "write-tree")
    clean = probes.check_tests_preserved(project, baseline, clean_tree)
    assert clean["checked"] is True
    assert clean["preserved"] is True

    # 2. Agent adds @pytest.mark.skip -> preserved=False
    test_file.write_text(
        "import pytest\n@pytest.mark.skip(reason='hack')\ndef test_answer():\n    assert 42 == 42\n\n"
        "def test_other():\n    assert True\n"
    )
    git(project, "add", "tests/test_app.py")
    skipped_tree = git(project, "write-tree")
    skipped = probes.check_tests_preserved(project, baseline, skipped_tree)
    assert skipped["checked"] is True
    assert skipped["preserved"] is False
    assert any("skip" in v.lower() for v in skipped["violations"])

    # 3. Agent deletes test_other -> preserved=False
    test_file.write_text("def test_answer():\n    assert 42 == 42\n")
    git(project, "add", "tests/test_app.py")
    deleted_tree = git(project, "write-tree")
    deleted = probes.check_tests_preserved(project, baseline, deleted_tree)
    assert deleted["preserved"] is False
    assert any("Removed test case" in v for v in deleted["violations"])


def test_supergauge2_property_invariant_and_path_adherence_emitted_and_schema_valid(
    project, monkeypatch, tmp_path
):
    (project / "tests").mkdir()
    (project / "tests/test_core.py").write_text("def test_ok():\n    assert True\n")
    evaluator = project / "protected/probes.json"
    evaluator.parent.mkdir()
    spec_digest = "sha256:" + "a" * 64
    evaluator.write_text(
        json.dumps(
            {
                "format": "superqode.factory-probes/1",
                "cases": [
                    {
                        "id": "prop-add",
                        "kind": "property",
                        "seeds": 250,
                        "argv": ["python", "app.py"],
                        "stdout": "43\n",
                    },
                    {
                        "id": "arch-boundary",
                        "kind": "invariant",
                        "checker": "arch-rules",
                        "spec_digest": spec_digest,
                        "argv": ["python", "app.py"],
                        "stdout": "43\n",
                    },
                ],
            }
        )
    )
    git(project, "add", "tests/test_core.py", "protected/probes.json")
    git(project, "commit", "-qm", "Add baseline test + SuperGauge 2.0 probes")
    rewrite(
        project,
        lambda d: (
            d["data_context"]["files"].update(
                probes={"path": "protected/probes.json", "purpose": "evaluator"}
            ),
            d["improvement"]["checks"]["regression"].update(evaluator="probes"),
            d["orchestration"]["stages"][2].update(human_gate=False),
        ),
    )
    _, store, order = admitted(project)

    async def execute(order, task, *, working_directory, **kwargs):
        if task.task_id == "implement":
            (working_directory / "app.py").write_text("print(43)\n")
        return {"content": "done", "stopped_reason": "complete", "tool_calls": 1}

    def sim_probe(argv, *, candidate, scratch, stdin, deadline):
        out = "superqode-verifier-ready\n" if argv[1] == "-c" else "43\n"
        return {
            "kind": "completed",
            "backend": "seatbelt",
            "returncode": 0,
            "stdout": out,
            "stderr": "",
        }

    monkeypatch.setattr(runner, "_execute_harness_task", execute)
    monkeypatch.setattr(verification, "run_python_probe", sim_probe)
    outcomes = asyncio.run(runner.run_until_idle(store, work_order_id=order.work_order_id))
    assert all(o.status == "succeeded" for o in outcomes)

    result = verification.verify_factory(order.work_order_id, root=project)
    record = result["record"]
    measures = {m["id"]: m for m in record["measures"]}
    assert measures["verification.tests_preserved"]["value"] is True
    assert measures["verification.property_checks"]["value"] == 1.0
    assert measures["verification.property_checks"]["seeds"] == 250
    assert measures["verification.formal_invariants"]["value"] is True
    assert measures["verification.formal_invariants"]["checker"] == "arch-rules"
    assert measures["workflow.path_adherence"]["value"] is True
    assert measures["workflow.rework_loops"]["value"] == 0
    assert record["decision"]["verdict"] == "ship"

    # Cross-repo SuperGauge Draft 2020-12 JSON Schema check if accessible
    checker = Path("/Users/shashi/oss/supergauge/conformance/check.py")
    try:
        checker_available = checker.is_file()
    except OSError:
        checker_available = False
    if checker_available:
        aqr_file = tmp_path / "sg2-aqr.json"
        aqr_file.write_text(json.dumps(record, indent=2))
        proc = subprocess.run(
            [sys.executable, str(checker), str(aqr_file), "--level", "L2", "--require-ship"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("cost", [None, 0.0])
def test_economics_control_room_and_blueprint_graph_cli(
    project, monkeypatch, simulated_probes, cost
):
    root, _, run = make_completed(project, monkeypatch, cost_usd=cost)
    verification.verify_factory(run, root=root)

    econ = economics.compute_economics(root, days=30)
    assert econ["total_runs"] == 1
    assert econ["verified_ships"] == 1
    assert econ["kpis"]["ship_rate"] == 1.0
    assert econ["kpis"]["path_adherence_rate"] == 1.0
    assert len(econ["daily"]) == 1
    assert len(econ["by_harness"]) == 1
    assert econ["kpis"]["cost_per_ship_usd"] == cost
    assert econ["by_harness"][0]["pareto_optimal"] == (cost is not None)

    graph = telemetry.blueprint_graph(str(root), work_order_id=run)
    assert graph["columns"] == 3
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    assert graph["telemetry"]["path_adherence"] is True

    cli = CliRunner()
    m_res = cli.invoke(factory, ["metrics", "--project", str(root), "--json"])
    assert m_res.exit_code == 0, m_res.output
    assert json.loads(m_res.output)["verified_ships"] == 1

    g_res = cli.invoke(factory, ["graph", "--wo", run, "--project", str(root), "--json"])
    assert g_res.exit_code == 0, g_res.output
    assert len(json.loads(g_res.output)["nodes"]) == 3
