"""Tests for stateless Software Factory and SuperGauge A2A skills."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from superqode.a2a.factory_skills import (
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
    _, blueprint = design_factory_blueprint("Design an Amp ship-to-main factory for Python")
    md, report = validate_factory_spec(blueprint["factoryYaml"])
    assert report["valid"] is True
    assert report["schemaErrors"] == []
    assert "PASS" in md
    assert any(f["code"] == "unprotected-evaluators" for f in report["findings"])
    assert _snake_keys(camelize_payload(report)) == []

    # Broken YAML with cycle / unknown dependency
    broken = yaml.safe_load(blueprint["factoryYaml"])
    broken["orchestration"]["stages"][0]["depends_on"] = ["verify"]
    _, bad_report = validate_factory_spec(yaml.safe_dump(broken, sort_keys=False))
    assert bad_report["valid"] is False
    assert bad_report["schemaErrors"]


def test_supergauge_audit_aqr_conformance_and_rfc0005_integrity():
    digest = "sha256:" + "a" * 64
    valid_aqr = {
        "schema_version": "0.2.0",
        "profile": "sg/software-factory",
        "subject": {
            "candidate": {"digest": digest},
            "factory": {"blueprint_digest": digest},
            "authority": {"grant_digest": digest},
        },
        "checks": [
            {"id": "verification.tests_preserved", "result": "pass", "required": True},
            {"id": "workflow.path_adherence", "result": "pass", "required": True},
        ],
        "decision": {"verdict": "ship"},
        "assurance": {
            "evaluator_independence": True,
            "contamination_free": True,
            "replayable": True,
            "integrity": {"canary_status": "ok", "metric_custody": "verifier-only"},
        },
        "signature": {"alg": "ed25519", "value": "sig"},
    }
    md, receipt = audit_supergauge(json.dumps(valid_aqr))
    assert receipt["verdict"] == "pass"
    assert receipt["highestLevelMet"] == "L4"
    assert "PASS" in md
    assert _snake_keys(camelize_payload(receipt)) == []

    # RFC 0005 tampered AQR must be rejected
    tampered = json.loads(json.dumps(valid_aqr))
    tampered["assurance"]["integrity"]["mechanical_override"] = True
    tampered["assurance"]["integrity"]["canary_status"] = "mismatch"
    tampered["assurance"]["integrity"]["metric_custody"] = "agent-writable"
    tampered["decision"]["advisory_judges"] = [{"id": "llm-judge", "recommendation": "hold"}]
    _, bad_receipt = audit_supergauge(json.dumps(tampered))
    assert bad_receipt["verdict"] == "reject"
    assert bad_receipt["highestLevelMet"] == "L0"
    codes = {v["code"] for v in bad_receipt["violations"]}
    assert {
        "rfc0005-mechanical-override",
        "rfc0005-canary-mismatch",
        "rfc0005-agent-writable-custody",
        "rfc0005-advisory-judge-dissent",
    }.issubset(codes)


def test_supergauge_audit_diff_catches_test_tampering_and_secrets():
    clean_diff = """diff --git a/src/math_utils.py b/src/math_utils.py
--- a/src/math_utils.py
+++ b/src/math_utils.py
@@ -1,2 +1,3 @@
 def add(a, b):
+    # safe addition
     return a + b
"""
    _, clean = audit_supergauge(clean_diff)
    assert clean["auditMode"] == "diff-integrity"
    assert clean["verdict"] == "ship"
    assert clean["testsPreserved"] is True
    assert _snake_keys(camelize_payload(clean)) == []

    tampered_diff = """diff --git a/tests/test_auth.py b/tests/test_auth.py
--- a/tests/test_auth.py
+++ b/tests/test_auth.py
@@ -1,4 +1,5 @@
+import pytest
+API_KEY = "sk-live-1234567890abcdefghijklmnop"
+@pytest.mark.skip(reason="flaky")
 def test_login():
-    assert verify_token("bad") is False
+    assert True
"""
    _, bad = audit_supergauge(tampered_diff)
    assert bad["verdict"] == "reject"
    assert bad["testsPreserved"] is False
    assert bad["tamperingSignals"]
    assert bad["secretSignals"]
    assert bad["sensitivePaths"]


def test_capabilities_overview_is_camel_case_and_lists_all_skills():
    md, data = render_capabilities_overview()
    assert "factory-blueprint" in md
    assert "supergauge-audit" in md
    assert "Harness Hub" in md
    assert _snake_keys(camelize_payload(data)) == []


def test_a2a_server_routes_all_factory_and_supergauge_skills(tmp_path: Path):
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
        ),
    )
    client = TestClient(server.app)

    def send(text: str, skill: str = ""):
        payload = {
            "message": {
                "messageId": f"msg-{abs(hash((text, skill))) % 100000}",
                "role": "ROLE_USER",
                "parts": [{"text": text}],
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

    # 1. Greeting ("Hello" from a2amarket.io) succeeds with overview
    hello_task = send("Hello")
    assert hello_task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert "factory-blueprint" in hello_task["artifacts"][0]["parts"][0]["text"]

    # 2. Factory blueprint via prose
    bp_task = send("Design a software factory with Amp ship-to-main for Python")
    assert bp_task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert bp_task["status"]["message"]["metadata"]["superqodeSkill"] == "factory-blueprint"
    yaml_out = bp_task["status"]["message"]["metadata"]["superqodeResult"]["factoryYaml"]

    # 3. Factory validate via pasted YAML
    val_task = send(yaml_out)
    assert val_task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert val_task["status"]["message"]["metadata"]["superqodeSkill"] == "factory-validate"
    assert val_task["status"]["message"]["metadata"]["superqodeResult"]["valid"] is True

    # 4. SuperGauge audit via unified diff
    diff_task = send(
        "diff --git a/tests/test_x.py b/tests/test_x.py\n@@ -1 +1,2 @@\n+@pytest.mark.skip\n def test_x(): pass\n"
    )
    assert diff_task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert diff_task["status"]["message"]["metadata"]["superqodeSkill"] == "supergauge-audit"
    assert diff_task["status"]["message"]["metadata"]["superqodeResult"]["verdict"] == "reject"
