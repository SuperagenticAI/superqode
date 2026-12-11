"""Regression checks for imported profile records and runner evidence."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from superqode.gauge.levels import highest_level
from superqode.gauge.runners.config import ApiSuiteConfig, BrowserSuiteConfig, VerifyConfig
from superqode.gauge.runners.executors import run_api_checks, run_browser_checks
from superqode.gauge.runners.emitter import candidate_snapshot, run_verification_suite
from superqode.gauge.runners.seal import seal_tests

CASES = json.loads((Path(__file__).parent / "fixtures/gauge-app-verification.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_imported_profile_vectors(case):
    assert highest_level(case["record"]) == case["level"]


def test_empty_api_cannot_pass(tmp_path):
    assert not run_api_checks(tmp_path, "", ApiSuiteConfig(enabled=True), tmp_path / "out").passed


@pytest.mark.parametrize("report", ["missing.json", "stale.json"])
def test_browser_requires_fresh_report(tmp_path, report):
    (tmp_path / "stale.json").write_text("{}")
    suite = BrowserSuiteConfig(
        enabled=True, command=f'{shlex.quote(sys.executable)} -c "print(123)"', report_path=report
    )
    result = run_browser_checks(tmp_path, "", suite, tmp_path / "out")
    assert not result.passed
    assert "evidence_error" in result.details


def test_enabled_zero_layers_rejected(tmp_path):
    with pytest.raises(ValueError, match="at least one"):
        run_verification_suite(tmp_path, VerifyConfig())


def test_candidate_binding_includes_dirty_and_untracked_content(tmp_path):
    source = tmp_path / "app.py"
    source.write_text("value = 1")
    config = VerifyConfig()
    first = candidate_snapshot(tmp_path, config, tmp_path / "out")
    source.write_text("value = 2")
    assert candidate_snapshot(tmp_path, config, tmp_path / "out") != first


def test_local_results_do_not_claim_isolated_release(tmp_path):
    script = tmp_path / "api-check.py"
    script.write_text(
        'import json, os\nfrom pathlib import Path\nPath(os.environ["SUPERGAUGE_RESULT_PATH"]).write_text(json.dumps({"format":"supergauge.layer-result/1","layer":"api","endpoints_checked":1,"server_errors":0}))\n'
    )
    config = VerifyConfig(
        api=ApiSuiteConfig(
            enabled=True,
            command=f"{shlex.quote(sys.executable)} {script.name}",
            report_path="result.json",
        )
    )
    seal_tests(tmp_path, ["*.py"], actor="reviewer")
    run = run_verification_suite(tmp_path, config, artifact_dir=tmp_path / "out")
    assert run.passed
    api_result = next(
        layer for layer in run.layers if layer.measure_id == "verification.api_contracts"
    )
    assert api_result.details["endpoints_checked"] == 1
    assert api_result.summary == "All 1 API checks passed (0 server errors)."
    assert run.record["decision"]["verdict"] == "hold"
    assert not run.record["task_set"]["sealed"]
    assert not run.record["assurance"]["evaluator_independent"]
    assert highest_level(run.record) == "L1"
    assert "Conformance <code>L1</code>" in run.html_report_path.read_text()
    manifest = json.loads((tmp_path / "out/evidence-manifest.json").read_text())
    assert manifest["candidate_digest"] == run.record["subject"]["candidate"]["digest"]


def test_vendored_contract_content_matches_lock():
    import hashlib

    root = Path(__file__).resolve().parents[1]
    lock = json.loads((root / "src/superqode/gauge/schema/supergauge-contract.json").read_text())
    for path, expected in lock["files"].items():
        assert hashlib.sha256((root / path).read_bytes()).hexdigest() == expected


def test_identical_evidence_files_produce_schema_valid_measure(tmp_path):
    from superqode.gauge.record import sha256_bytes
    from superqode.gauge.runners.emitter import emit_verification_record
    from superqode.gauge.runners.executors import LayerResult

    paths = [tmp_path / "first.json", tmp_path / "second.json"]
    for path in paths:
        path.write_text('{"checks": 1}')
    content_digest = sha256_bytes(paths[0].read_bytes())
    layer = LayerResult(
        "verification.api_contracts",
        True,
        "API checks passed",
        {"endpoints_checked": 1, "server_errors": 0},
        [str(path) for path in paths],
        [content_digest, content_digest],
    )
    manifest = {
        "candidate_digest": "sha256:" + "a" * 64,
        "config_digest": "sha256:" + "b" * 64,
        "required_layers": ["api"],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    record = emit_verification_record(
        root_path=tmp_path,
        config=VerifyConfig(api=ApiSuiteConfig(enabled=True)),
        layers=[layer],
        manifest_path=manifest_path,
        manifest=manifest,
    )
    assert record["measures"][0]["artifact_digests"] == [content_digest]
    assert highest_level(record) == "L1"
    assert layer.artifact_paths == [str(path) for path in paths]
    assert layer.artifact_digests == [content_digest, content_digest]


@pytest.mark.parametrize(
    "layer", ["api", "contract", "browser", "mobile", "accessibility", "performance", "security"]
)
def test_report_contract_rejects_zero_execution(tmp_path, layer):
    from superqode.gauge.app_verification import LAYERS
    from superqode.gauge.runners.reporting import read_report

    _, count, zeros = LAYERS[layer]
    report = {
        "format": "supergauge.layer-result/1",
        "layer": layer,
        count: 0,
        **{key: 0 for key in zeros},
    }
    if layer == "browser":
        report["journeys_passed"] = 0
    if layer == "mobile":
        report["tests_passed"] = 0
    path = tmp_path / "result.json"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="positive"):
        read_report(path, started_ns=0, layer=layer)
