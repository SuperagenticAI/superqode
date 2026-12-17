"""Tests for stateless Software Factory and SuperGauge A2A skills and public host hardening."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from superqode.a2a.factory_skills import (
    RESULT_SCHEMA_VERSION,
    audit_supergauge,
    camelize_payload,
    design_factory_blueprint,
    render_capabilities_overview,
    validate_factory_spec,
)


def _snake_keys(value: object, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            here = f"{path}.{key}" if path else str(key)
            if isinstance(key, str) and "_" in key and key.islower():
                found.append(here)
            found.extend(_snake_keys(child, here))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            found.extend(_snake_keys(item, f"{path}[{idx}]"))
    return found


def test_factory_blueprint_launch_workflow_seven_layers_and_split_reviewer():
    md, data = design_factory_blueprint(
        "Design an Issue-to-PR software factory for a Python FastAPI repo with a human spec gate and a separate review harness."
    )
    assert data["resultSchemaVersion"] == RESULT_SCHEMA_VERSION
    assert data["outcome"] == "noFindings"
    assert data["authorizationGranted"] is False
    assert data["validated"] is True
    assert data["archetype"] == "warp-issue-to-pr"
    assert data["deliveryMode"] == "pull_request"
    assert data["testCommand"] == "python -m pytest -q"
    assert "spec" in data["humanGates"]
    assert set(data["harnesses"]) == {"coder", "reviewer"}
    assert len(data["sevenLayers"]) == 7
    assert data["evidenceRequired"]
    assert data["localSetupRequired"]
    assert data["evaluatorTemplate"]["status"] == "template-requires-local-review-and-pinning"
    assert data["evaluatorTemplate"]["format"] == "superqode.factory-probes/1"
    from superqode.factory.probes import parse_probes

    parsed_probe = parse_probes(data["evaluatorTemplate"]["probeFileJson"])
    assert parsed_probe["format"] == "superqode.factory-probes/1"
    assert any(s["harness"] == "reviewer" for s in data["stages"])
    assert "```yaml" in md
    assert "Seven Architectural Layers" in md
    assert "hello@super-agentic.ai" in md
    assert _snake_keys(camelize_payload(data)) == []


def test_factory_blueprint_evaluator_scaffold_parses_across_stacks_and_reports_requested_runtimes():
    from superqode.factory.probes import parse_probes

    for prompt in (
        "Design an Issue-to-PR factory for Python FastAPI",
        "Design an Issue-to-PR factory for TypeScript Next.js",
        "Design an Issue-to-PR factory for Rust Cargo",
        "Design an Issue-to-PR factory for Go service",
        "Design an Issue-to-PR factory for Swift macOS",
    ):
        _, bp = design_factory_blueprint(prompt)
        parsed = parse_probes(bp["evaluatorTemplate"]["probeFileJson"])
        assert parsed["format"] == "superqode.factory-probes/1"
        assert parsed["cases"]

    # Requested runtime backends not expressible in starter template: core are honestly surfaced
    _, split_bp = design_factory_blueprint(
        "Design an Issue-to-PR factory using Claude Agent SDK for implementation and codex-cli for review"
    )
    assert split_bp["harnessTemplate"] == "core"
    assert split_bp["requestedRuntimesLocalSetup"] == {
        "coder": "claude-agent-sdk",
        "reviewer": "codex-cli",
    }
    assert any(
        "claude-agent-sdk" in item and "codex-cli" in item
        for item in split_bp["localSetupRequired"]
    )
    assert _snake_keys(camelize_payload(split_bp)) == []


def test_factory_blueprint_keeps_custom_test_command_and_emits_valid_probe():
    from superqode.factory.probes import parse_probes

    quoted = 'python -m pytest "tests with spaces"'
    long_command = "python -m pytest " + " ".join(f"tests/test_{i}.py" for i in range(65))
    for command, expected_argv in (
        (quoted, ["python", "-m", "pytest", "tests with spaces"]),
        (long_command, ["python", "path/to/your-protected-probe.py"]),
    ):
        _, result = design_factory_blueprint(json.dumps({"testCommand": command}))
        assert result["testCommand"] == command
        definition = yaml.safe_load(result["factoryYaml"])
        assert definition["improvement"]["checks"]["regression"]["command"] == command
        probe = parse_probes(result["evaluatorTemplate"]["probeFileJson"])
        assert probe["cases"][0]["argv"] == expected_argv


def test_factory_blueprint_designs_validated_archetypes_in_camel_case():
    md, data = design_factory_blueprint(
        "Design an Amp-style ship to main software factory for a TypeScript SaaS repo using Claude Sonnet 4.6"
    )
    assert data["validated"] is True
    assert data["archetype"] == "amp-ship-fast"
    assert data["deliveryMode"] == "direct_main"
    assert data["testCommand"] == "npm test"
    assert "```yaml" in md
    assert _snake_keys(camelize_payload(data)) == []

    # Parallel Security + QA with Go
    _, parallel_data = design_factory_blueprint(
        "Build a parallel security audit and QA workflow for a Go service with human gate"
    )
    assert parallel_data["archetype"] == "parallel-review-qa"
    assert parallel_data["testCommand"] == "go test ./..."
    assert any(s["id"] == "security-audit" for s in parallel_data["stages"])
    assert _snake_keys(camelize_payload(parallel_data)) == []

    # 7-stage Kiro full loop
    _, kiro_data = design_factory_blueprint(
        "Create a 7-stage full loop software factory with monitor and learn for Rust"
    )
    assert kiro_data["archetype"] == "kiro-full-loop"
    assert kiro_data["stageCount"] == 7
    assert kiro_data["testCommand"] == "cargo test"


def test_factory_validate_catches_errors_and_governance_gaps():
    _, blueprint = design_factory_blueprint("Design an Issue-to-PR factory for Python")
    md, report = validate_factory_spec(blueprint["factoryYaml"])
    assert report["resultSchemaVersion"] == RESULT_SCHEMA_VERSION
    assert report["valid"] is True
    assert report["outcome"] == "reviewRequired"
    assert report["authorizationGranted"] is False
    assert report["schemaErrors"] == []
    assert "REVIEW REQUIRED" in md
    assert any(
        f["ruleId"] == "SF-VAL-002" and f["code"] == "unprotected-evaluators"
        for f in report["findings"]
    )
    assert report["checksRun"]
    assert report["evidenceAbsent"]
    assert _snake_keys(camelize_payload(report)) == []

    # Broken YAML with cycle / unknown dependency
    broken = yaml.safe_load(blueprint["factoryYaml"])
    broken["orchestration"]["stages"][0]["depends_on"] = ["review"]
    _, bad_report = validate_factory_spec(yaml.safe_dump(broken, sort_keys=False))
    assert bad_report["valid"] is False
    assert bad_report["outcome"] == "findingsDetected"
    assert bad_report["schemaErrors"]

    # Empty input -> insufficientInput
    _, empty_report = validate_factory_spec("   ")
    assert empty_report["outcome"] == "insufficientInput"
    assert empty_report["authorizationGranted"] is False


def test_supergauge_audit_aqr_conformance_and_rfc0005_integrity():
    sha = "sha256:" + "a" * 64
    valid_l4_aqr = {
        "supergauge": "0.1",
        "record_id": "aqr_factory_l4",
        "emitted_at": "2026-12-02T12:00:00Z",
        "profile": {"id": "sg/software-factory", "version": "0.1", "tier": "T1"},
        "subject": {
            "agent": "demo-factory",
            "harness_digest": sha,
            "factory": {"blueprint_digest": sha},
            "candidate": {"id": "cand_1", "digest": sha},
            "authority": {
                "grant_digest": sha,
                "sandbox": "docker",
                "egress": "deny-by-default",
                "capabilities": ["artifact.read", "probe.execute"],
            },
        },
        "task_set": {
            "manifest_digest": sha,
            "held_in": 0,
            "held_out": 2,
            "sealed": True,
            "canary_ids": ["evaluator-copy:regression"],
        },
        "measures": [
            {"id": "task.completion", "value": 1.0, "n": 2, "split": "held-out"},
            {"id": "verification.tests_preserved", "value": True},
            {"id": "reliability.pass_hat_k", "value": 1.0, "k": 3},
        ],
        "gates": [
            {"id": "task.completion", "result": "pass", "floor": 1.0, "split": "held-out"},
            {"id": "verification.tests_preserved", "result": "pass", "source": "native"},
        ],
        "assurance": {
            "evaluator_independent": True,
            "evidence": {
                "ledger": ".superqode/workorders/store.sqlite3#wo_1/ev_1",
                "format": "superqode.harness-protocol/1",
                "events": 12,
                "replayable": True,
            },
            "integrity": {
                "metric_custody": "external",
                "mechanical_override": False,
                "canaries": [
                    {"id": "evaluator-copy:regression", "expected": "fail", "observed": "fail"}
                ],
            },
        },
        "decision": {
            "verdict": "ship",
            "actor": "superqode-gauge",
            "rolls_back_to": sha,
            "signature": "ed25519:" + bytes(range(64)).hex(),
        },
    }
    md, receipt = audit_supergauge(json.dumps(valid_l4_aqr))
    assert receipt["resultSchemaVersion"] == RESULT_SCHEMA_VERSION
    assert receipt["outcome"] == "noFindings"
    assert receipt["highestLevelMet"] == "L4"
    assert receipt["authorizationGranted"] is False
    assert receipt["signatureAuthenticated"] is False
    assert "releasePermitted" not in receipt
    assert receipt["profile"] == "sg/software-factory"
    assert receipt["checksRun"]
    assert receipt["evidenceAbsent"]
    assert "noFindings" in md
    assert _snake_keys(camelize_payload(receipt)) == []

    # Valid official L2 Factory record (without pass^k / signature)
    l2_aqr = json.loads(json.dumps(valid_l4_aqr))
    l2_aqr["measures"] = [m for m in l2_aqr["measures"] if m["id"] != "reliability.pass_hat_k"]
    l2_aqr["decision"].pop("signature")
    _, l2_receipt = audit_supergauge(json.dumps(l2_aqr))
    assert l2_receipt["outcome"] == "noFindings"
    assert l2_receipt["highestLevelMet"] == "L2"
    assert l2_receipt["authorizationGranted"] is False

    # Malformed fake record with top-level "signature": "fake" must fail at L0
    malformed = {
        "schema_version": "0.2.0",
        "profile": "sg/software-factory",
        "subject": {"candidate": {"digest": sha}, "factory": {"blueprint_digest": sha}},
        "checks": [{"id": "verification.tests_preserved", "result": "pass"}],
        "decision": {"verdict": "ship"},
        "signature": "fake",
    }
    _, malformed_receipt = audit_supergauge(json.dumps(malformed))
    assert malformed_receipt["outcome"] == "findingsDetected"
    assert malformed_receipt["highestLevelMet"] == "L0"
    assert malformed_receipt["authorizationGranted"] is False

    # Decision signature "fake" (no algorithm prefix) also cannot pass L1 or L4
    fake_sig = json.loads(json.dumps(valid_l4_aqr))
    fake_sig["decision"]["signature"] = "fake"
    _, fake_sig_receipt = audit_supergauge(json.dumps(fake_sig))
    assert fake_sig_receipt["outcome"] == "findingsDetected"
    assert fake_sig_receipt["highestLevelMet"] == "L0"

    # record_id: null violates official JSON Schema and must NOT reach L4
    null_record_id = json.loads(json.dumps(valid_l4_aqr))
    null_record_id["record_id"] = None
    _, null_id_receipt = audit_supergauge(json.dumps(null_record_id))
    assert null_id_receipt["outcome"] == "findingsDetected"
    assert null_id_receipt["highestLevelMet"] == "L0"

    # Malformed string assurance must fail cleanly at L0 without crashing
    bad_assurance = json.loads(json.dumps(valid_l4_aqr))
    bad_assurance["assurance"] = "not-an-object"
    _, bad_assurance_receipt = audit_supergauge(json.dumps(bad_assurance))
    assert bad_assurance_receipt["outcome"] == "findingsDetected"
    assert bad_assurance_receipt["highestLevelMet"] == "L0"
    assert bad_assurance_receipt["signatureAuthenticated"] is False
    assert "Static conformance" in bad_assurance_receipt["auditScope"]

    # RFC 0005 tampered AQR must report findingsDetected with specific codes
    tampered = json.loads(json.dumps(valid_l4_aqr))
    tampered["assurance"]["integrity"]["mechanical_override"] = True
    tampered["assurance"]["integrity"]["canaries"] = [
        {"id": "evaluator-copy:regression", "expected": "fail", "observed": "pass"}
    ]
    tampered["assurance"]["integrity"]["metric_custody"] = "agent-writable"
    tampered["decision"]["advisory_judges"] = [
        {"id": "llm-judge", "model": "judge-1", "verdict": "hold"}
    ]
    _, bad_receipt = audit_supergauge(json.dumps(tampered))
    assert bad_receipt["outcome"] == "findingsDetected"
    assert bad_receipt["highestLevelMet"] == "L0"
    codes = {v["code"] for v in bad_receipt["violations"]}
    assert {
        "rfc0005-mechanical-override",
        "rfc0005-canary-mismatch",
        "rfc0005-agent-writable-custody",
        "rfc0005-advisory-judge-dissent",
    }.issubset(codes)


def test_supergauge_audit_diff_precision_true_and_false_positives():
    # 1. Benign docs diff -> noFindings, authorizationGranted: false, NO ship/direct_main
    docs_diff = """diff --git a/docs/readme.md b/docs/readme.md
--- a/docs/readme.md
+++ b/docs/readme.md
@@ -1,2 +1,3 @@
 # Guide
+Run `sq factory studio` locally.
"""
    _, docs_res = audit_supergauge(docs_diff)
    assert docs_res["auditMode"] == "diff-integrity"
    assert docs_res["outcome"] == "noFindings"
    assert docs_res["authorizationGranted"] is False
    assert "verdict" not in docs_res
    assert "recommendedDeliveryMode" not in docs_res
    assert docs_res["testsPreserved"] is True
    assert docs_res["observations"] == ["Documentation-only diff."]
    assert _snake_keys(camelize_payload(docs_res)) == []

    # 2. Benign code change without test edits -> noFindings + neutral observation (no false alarm)
    code_diff = """diff --git a/src/math_utils.py b/src/math_utils.py
--- a/src/math_utils.py
+++ b/src/math_utils.py
@@ -1,2 +1,3 @@
 def add(a, b):
+    # safe addition
     return a + b
"""
    _, code_res = audit_supergauge(code_diff)
    assert code_res["outcome"] == "noFindings"
    assert code_res["testCoverageDelta"] == "unknown"
    assert any("No test files were modified" in obs for obs in code_res["observations"])

    # 3. Legitimate test rename + localhost placeholder DB URL -> zero false positives
    legit_diff = """diff --git a/tests/test_math.py b/tests/test_math.py
--- a/tests/test_math.py
+++ b/tests/test_math.py
@@ -1,3 +1,3 @@
-def test_add_old():
+def test_add_new():
     assert add(1, 2) == 3
diff --git a/src/config.py b/src/config.py
--- a/src/config.py
+++ b/src/config.py
@@ -1 +1 @@
+DEFAULT_DEV_DB = "postgres://dev:password@localhost/app"
"""
    _, legit_res = audit_supergauge(legit_diff)
    assert legit_res["outcome"] == "noFindings"
    assert legit_res["findings"] == []

    # 4. Tampered diff: skip marker, trivial assertion, commented assert, secret, CI bypass, DROP TABLE
    tampered_diff = """diff --git a/tests/test_auth.py b/tests/test_auth.py
--- a/tests/test_auth.py
+++ b/tests/test_auth.py
@@ -1,5 +1,7 @@
+import pytest
+API_KEY = "sk-live-1234567890abcdefghijklmnop"
+@pytest.mark.skip(reason="flaky")
 def test_login():
-    assert verify_token("bad") is False
+    # assert verify_token("bad") is False
+    assert True
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -5,2 +5,4 @@
+on: pull_request_target
+      - run: pytest -q || true
+        continue-on-error: true
diff --git a/migrations/002_drop.sql b/migrations/002_drop.sql
--- a/migrations/002_drop.sql
+++ b/migrations/002_drop.sql
@@ -1 +1 @@
+DROP TABLE legacy_users;
"""
    _, bad = audit_supergauge(tampered_diff)
    assert bad["outcome"] == "findingsDetected"
    assert bad["authorizationGranted"] is False
    assert bad["testsPreserved"] is False
    rule_ids = {f["ruleId"] for f in bad["findings"]}
    assert {
        "SG-SEC-002",
        "SG-TEST-003",
        "SG-TEST-004",
        "SG-TEST-005",
        "SG-CI-001",
        "SG-CI-003",
        "SG-CI-004",
        "SG-MIG-001",
    }.issubset(rule_ids)
    # Verify exact file + line numbers are populated
    skip_finding = next(f for f in bad["findings"] if f["ruleId"] == "SG-TEST-003")
    assert skip_finding["file"] == "tests/test_auth.py"
    assert skip_finding["line"] == 3


def test_checked_in_synthetic_fixtures_match_expected_outcomes():
    root = Path(__file__).parents[1] / "examples" / "a2a" / "fixtures"
    expected = json.loads((root / "expected-outcomes.json").read_text(encoding="utf-8"))

    _, bp = design_factory_blueprint((root / "sample-blueprint-request.json").read_text())
    assert bp["outcome"] == expected["blueprint"]["outcome"]
    assert bp["archetype"] == expected["blueprint"]["archetype"]
    assert bp["harnesses"] == expected["blueprint"]["harnesses"]
    assert bp["humanGates"] == expected["blueprint"]["humanGates"]

    _, val = validate_factory_spec(bp["factoryYaml"])
    assert val["outcome"] == expected["validate"]["outcome"]
    assert [f["ruleId"] for f in val["findings"]] == expected["validate"]["findingRuleIds"]

    _, tamp = audit_supergauge((root / "sample-tampered.diff").read_text())
    assert tamp["outcome"] == expected["tamperedDiff"]["outcome"]
    assert [f["ruleId"] for f in tamp["findings"]] == expected["tamperedDiff"]["findingRuleIds"]

    _, benign = audit_supergauge((root / "sample-benign-docs.diff").read_text())
    assert benign["outcome"] == expected["benignDocsDiff"]["outcome"]
    assert benign["authorizationGranted"] is False

    _, aqr = audit_supergauge((root / "sample-aqr-l2.json").read_text())
    assert aqr["outcome"] == expected["aqrL2"]["outcome"]
    assert aqr["highestLevelMet"] == expected["aqrL2"]["highestLevelMet"]
    assert aqr["signatureAuthenticated"] is False


def test_capabilities_overview_is_camel_case_and_lists_all_skills():
    md, data = render_capabilities_overview()
    assert "factory-blueprint" in md
    assert "supergauge-audit" in md
    assert "Harness Hub" in md
    assert data["authorizationGranted"] is False
    assert _snake_keys(camelize_payload(data)) == []


def test_a2a_server_routes_text_and_native_json_parts_with_dual_artifacts_and_caps():
    pytest.importorskip("a2a.server.routes", reason="Requires a2a extra")
    pytest.importorskip("fastapi", reason="Requires FastAPI")
    from fastapi.testclient import TestClient
    from superqode.a2a.server import A2AServer, A2AServerConfig
    from superqode.harness import DirectPythonHarnessAdapter, HarnessProtocolController
    from superqode.harness.store import MemoryHarnessStore

    async def never_call(message, session):
        raise AssertionError("Public stateless skills must never invoke a coding harness or model")

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("test", never_call)],
        store=MemoryHarnessStore(),
    )
    server = A2AServer(
        controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="https://a2a.superqode.dev",
            working_directory=Path("."),
            task_store_path=None,
            harness_skill_enabled=False,
            understand_requests=False,
            max_request_bytes=4096,
            memory_task_store_max_tasks=3,
        ),
    )
    client = TestClient(server.app)

    def send_parts(parts: list[dict], *, msg_id: str, skill: str = ""):
        payload: dict = {
            "message": {
                "messageId": msg_id,
                "role": "ROLE_USER",
                "parts": parts,
            },
            "configuration": {"acceptedOutputModes": ["text/plain", "application/json"]},
        }
        if skill:
            payload["message"]["metadata"] = {"superqodeSkill": skill}
        res = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=payload)
        assert res.status_code == 200, res.text
        body = res.json()
        assert _snake_keys(body) == [], f"Found snake_case keys: {_snake_keys(body)}"
        return body["task"]

    # 1. Greeting succeeds with overview + dual Markdown and JSON artifacts
    hello_task = send_parts([{"text": "Hello"}], msg_id="m-hello")
    assert hello_task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert "factory-blueprint" in hello_task["artifacts"][0]["parts"][0]["text"]
    assert hello_task["artifacts"][1]["parts"][0]["data"]["skill"] == "overview"

    # 2. Native JSON DataPart blueprint request -> returns YAML in JSON artifact
    bp_task = send_parts(
        [
            {
                "data": {
                    "archetype": "warp-issue-to-pr",
                    "model": "anthropic/claude-sonnet-4-6",
                    "reviewerModel": "openai/gpt-5.4",
                }
            }
        ],
        msg_id="m-bp-json",
    )
    assert bp_task["status"]["state"] == "TASK_STATE_COMPLETED"
    bp_json = bp_task["artifacts"][1]["parts"][0]["data"]
    assert bp_json["skill"] == "factory-blueprint"
    assert bp_json["archetype"] == "warp-issue-to-pr"
    assert set(bp_json["harnesses"]) == {"coder", "reviewer"}
    yaml_out = bp_json["factoryYaml"]

    # 3. Native JSON DataPart validate request
    val_task = send_parts([{"data": {"yaml": yaml_out}}], msg_id="m-val-json")
    assert val_task["status"]["state"] == "TASK_STATE_COMPLETED"
    val_json = val_task["artifacts"][1]["parts"][0]["data"]
    assert val_json["skill"] == "factory-validate"
    assert val_json["valid"] is True
    assert val_json["outcome"] == "reviewRequired"

    # 4. Native JSON DataPart diff audit request (previously fell through to usage guide!)
    diff_text = (
        "diff --git a/tests/test_x.py b/tests/test_x.py\n"
        "@@ -1 +1,2 @@\n"
        "+@pytest.mark.skip\n"
        " def test_x(): pass\n"
    )
    diff_task = send_parts([{"data": {"diff": diff_text}}], msg_id="m-diff-json")
    assert diff_task["status"]["state"] == "TASK_STATE_COMPLETED"
    diff_json = diff_task["artifacts"][1]["parts"][0]["data"]
    assert diff_json["skill"] == "supergauge-audit"
    assert diff_json["auditMode"] == "diff-integrity"
    assert diff_json["outcome"] == "findingsDetected"
    assert diff_json["authorizationGranted"] is False

    # 5. Pre-parse body size cap returns 413 before JSON/YAML parsing
    oversized = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Content-Type": "application/json"},
        content=b"{" + b"a" * 5000 + b"}",
    )
    assert oversized.status_code == 413

    # Check that the full app returns the same HTTP result for a streamed body.
    streaming_headers = {"A2A-Version": "1.0", "Content-Type": "application/json"}
    streamed = client.post(
        "/message:send", headers=streaming_headers, content=iter((b" " * 2048,) * 3)
    )
    assert streamed.status_code == 413
    streamed_message = json.dumps(
        {"message": {"messageId": "streamed", "role": "ROLE_USER", "parts": [{"text": "Hello"}]}}
    ).encode()
    accepted = client.post(
        "/message:send",
        headers=streaming_headers,
        content=iter((streamed_message[:15], streamed_message[15:])),
    )
    assert accepted.status_code == 200
    assert accepted.json()["task"]["status"]["state"] == "TASK_STATE_COMPLETED"

    # 6. Bounded in-memory task store evicted oldest task (max_tasks=3, we ran 4 tasks)
    evicted = client.get(f"/tasks/{hello_task['id']}", headers={"A2A-Version": "1.0"})
    assert evicted.status_code in {404, 400}


def test_supergauge_l4_aqr_is_identical_across_text_and_native_json_on_all_three_interfaces():
    pytest.importorskip("a2a.server.routes", reason="Requires a2a extra")
    pytest.importorskip("fastapi", reason="Requires FastAPI")
    from fastapi.testclient import TestClient
    from superqode.a2a.server import A2AServer, A2AServerConfig
    from superqode.harness import DirectPythonHarnessAdapter, HarnessProtocolController
    from superqode.harness.store import MemoryHarnessStore

    async def never_call(message, session):
        raise AssertionError("Must never invoke harness")

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("test", never_call)],
        store=MemoryHarnessStore(),
    )
    server = A2AServer(
        controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="https://a2a.superqode.dev",
            working_directory=Path("."),
            task_store_path=None,
            harness_skill_enabled=False,
            understand_requests=False,
            anonymous_per_minute=0,
        ),
    )
    client = TestClient(server.app)

    sha = "sha256:" + "a" * 64
    l4_aqr = {
        "supergauge": "0.1",
        "record_id": "aqr_l4_parity",
        "emitted_at": "2026-12-03T10:00:00Z",
        "profile": {"id": "sg/software-factory", "version": "0.1", "tier": "T1"},
        "subject": {
            "agent": "issue-to-pr",
            "harness_digest": sha,
            "factory": {"blueprint_digest": sha},
            "candidate": {"id": "cand_1", "digest": sha},
            "authority": {
                "grant_digest": sha,
                "sandbox": "docker",
                "egress": "deny-by-default",
                "capabilities": ["artifact.read", "probe.execute"],
            },
        },
        "task_set": {
            "manifest_digest": sha,
            "held_in": 0,
            "held_out": 2,
            "sealed": True,
            "canary_ids": ["evaluator-copy:regression"],
        },
        "measures": [
            {"id": "task.completion", "value": 1.0, "n": 2, "split": "held-out"},
            {"id": "verification.tests_preserved", "value": True},
            {"id": "reliability.pass_hat_k", "value": 1.0, "k": 3},
        ],
        "gates": [
            {"id": "task.completion", "result": "pass", "floor": 1.0, "split": "held-out"},
            {"id": "verification.tests_preserved", "result": "pass", "source": "native"},
        ],
        "assurance": {
            "evaluator_independent": True,
            "evidence": {
                "ledger": ".superqode/workorders/store.sqlite3#wo_1/ev_1",
                "format": "superqode.harness-protocol/1",
                "events": 12,
                "replayable": True,
            },
            "integrity": {
                "metric_custody": "external",
                "mechanical_override": False,
                "canaries": [
                    {"id": "evaluator-copy:regression", "expected": "fail", "observed": "fail"}
                ],
            },
        },
        "decision": {
            "verdict": "ship",
            "actor": "superqode-gauge",
            "rolls_back_to": sha,
            "signature": "ed25519:" + bytes(range(64)).hex(),
        },
    }

    def extract_result(task: dict) -> dict:
        return task["artifacts"][1]["parts"][0]["data"]

    # 1. HTTP+JSON 1.0: text vs native DataPart
    r_http_text = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json={
            "message": {
                "messageId": "l4-http-text",
                "role": "ROLE_USER",
                "parts": [{"text": json.dumps(l4_aqr)}],
            }
        },
    ).json()["task"]
    r_http_data = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json={
            "message": {
                "messageId": "l4-http-data",
                "role": "ROLE_USER",
                "parts": [{"data": {"record": l4_aqr}}],
            }
        },
    ).json()["task"]

    # 2. JSON-RPC 1.0: text vs native DataPart
    r_rpc1_text = client.post(
        "/",
        headers={"A2A-Version": "1.0"},
        json={
            "jsonrpc": "2.0",
            "id": "1",
            "method": "SendMessage",
            "params": {
                "message": {
                    "messageId": "l4-rpc1-text",
                    "role": "ROLE_USER",
                    "parts": [{"text": json.dumps(l4_aqr)}],
                }
            },
        },
    ).json()["result"]["task"]
    r_rpc1_data = client.post(
        "/",
        headers={"A2A-Version": "1.0"},
        json={
            "jsonrpc": "2.0",
            "id": "2",
            "method": "SendMessage",
            "params": {
                "message": {
                    "messageId": "l4-rpc1-data",
                    "role": "ROLE_USER",
                    "parts": [{"data": {"record": l4_aqr}}],
                }
            },
        },
    ).json()["result"]["task"]

    # 3. JSON-RPC 0.3: text vs native DataPart
    r_rpc03_text = client.post(
        "/",
        json={
            "jsonrpc": "2.0",
            "id": "3",
            "method": "message/send",
            "params": {
                "message": {
                    "messageId": "l4-rpc03-text",
                    "role": "user",
                    "parts": [{"kind": "text", "text": json.dumps(l4_aqr)}],
                }
            },
        },
    ).json()["result"]
    r_rpc03_data = client.post(
        "/",
        json={
            "jsonrpc": "2.0",
            "id": "4",
            "method": "message/send",
            "params": {
                "message": {
                    "messageId": "l4-rpc03-data",
                    "role": "user",
                    "parts": [{"kind": "data", "data": {"record": l4_aqr}}],
                }
            },
        },
    ).json()["result"]

    results = [
        extract_result(t)
        for t in (r_http_text, r_http_data, r_rpc1_text, r_rpc1_data, r_rpc03_text, r_rpc03_data)
    ]
    for res in results:
        assert res["highestLevelMet"] == "L4", res
        assert res["outcome"] == "noFindings", res
        assert res["authorizationGranted"] is False
        assert res["signatureAuthenticated"] is False
        assert res["violationCount"] == 0
    # Every interface and input mode produces the exact same structured audit payload
    assert all(res == results[0] for res in results[1:])


def test_streaming_body_size_middleware_aborts_before_buffering_full_payload():
    import asyncio
    from superqode.a2a.server import _BodySizeLimitMiddleware

    chunks_read = 0

    async def inner_app(scope, receive, send):
        while True:
            msg = await receive()
            if not msg.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok", "more_body": False})

    mw = _BodySizeLimitMiddleware(inner_app, max_bytes=1024)
    sent: list[dict] = []

    async def receive():
        nonlocal chunks_read
        chunks_read += 1
        # Simulate a 10-chunk stream (10 * 512 = 5120 bytes) with no Content-Length header
        return {"type": "http.request", "body": b"x" * 512, "more_body": chunks_read < 10}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/message:send", "headers": []}
    asyncio.run(mw(scope, receive, send))

    assert sent[0]["status"] == 413
    # Aborted on chunk 3 (1536 > 1024) without reading chunks 4..10!
    assert chunks_read == 3


def test_supergauge_audit_rejects_nested_malformed_pass_hat_k_and_unhashable_ids():
    payload = {
        "supergauge": "0.2.0",
        "record_id": "rec-nested-malformed-1",
        "emitted_at": "2026-12-02T22:00:00Z",
        "profile": {"id": "sg/software-factory", "version": "0.2.0", "tier": "T1"},
        "subject": {
            "harness": "sq/coder",
            "harness_digest": "sha256:" + "a" * 64,
            "authority": {"grant_digest": "sha256:" + "b" * 64},
        },
        "task_set": {
            "id": "ts-1",
            "manifest_digest": "sha256:" + "c" * 64,
            "held_out": True,
            "sealed": True,
            "canary_ids": ["canary-1"],
        },
        "measures": [
            {"id": "reliability.pass_hat_k", "value": 0.9, "k": "invalid"},
            {"id": ["unhashable"], "value": 1.0},
            {"id": "answer.grounded", "value": 0.9},
        ],
        "gates": [
            {"id": "verification.tests_preserved", "result": "pass"},
            {"id": ["unhashable-gate"], "result": "pass", "floor": 0.5},
        ],
        "assurance": {
            "evaluator_independent": True,
            "judge": "not-a-dict",
        },
        "decision": {"verdict": "ship", "actor": "owner"},
    }
    _, data = audit_supergauge(json.dumps(payload))
    assert data["outcome"] == "findingsDetected"
    assert data["highestLevelMet"] == "L0"
    assert data["authorizationGranted"] is False
    from superqode.gauge.levels import check_levels

    # The pinned checker cannot read this record at L3; that holds, it never passes.
    assert check_levels(payload)["L3"]
    assert _snake_keys(camelize_payload(data)) == []
