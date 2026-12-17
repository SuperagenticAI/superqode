"""The vendored SuperGauge checker is pinned, hashed and decides every level.

All fixtures are vendored under tests/fixtures/supergauge/<tag>; nothing here
reaches the network or a sibling checkout.
"""

from __future__ import annotations

import base64
import builtins
import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from superqode.gauge import levels
from superqode.gauge.pinned import CHECKER_PATH, checker
from superqode.gauge.version import CHECKER_SOURCE_TAG, CHECKER_SPEC_ID
from supergauge_checker import run_checker

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "src/superqode/gauge/schema/supergauge-contract.json").read_text())
CORPUS = ROOT / "tests/fixtures/supergauge" / CONTRACT["source_tag"]
EXPECTED = json.loads((CORPUS / "expected.json").read_text())
RELEASE_CASES = json.loads((CORPUS / "release-policy.json").read_text())


def _load(path: Path) -> dict:
    return checker().load(path)


def test_contract_pins_the_checker_tag_and_hashes_the_checker():
    assert CONTRACT["source_tag"] == CHECKER_SOURCE_TAG == CHECKER_SPEC_ID
    assert EXPECTED["commit"] == CONTRACT["source_base_commit"]
    files = CONTRACT["files"]
    checker_file = CHECKER_PATH.relative_to(ROOT).as_posix()
    assert checker_file in files
    assert "src/superqode/gauge/conformance/checker-version.json" in files
    for path, expected in files.items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == expected, path


def test_measure_registry_judged_ids_are_model_graded_by_the_checker():
    registry = json.loads((ROOT / "src/superqode/gauge/schema/measure-registry.json").read_text())
    judged = {key for key, kind in registry.items() if kind == "judged"}
    assert judged <= levels.MODEL_GRADED


@pytest.mark.parametrize("name", sorted(EXPECTED["examples"]))
def test_corpus_example_matches_the_upstream_checker(name, tmp_path):
    expected = EXPECTED["examples"][name]
    record = _load(CORPUS / "examples" / name)
    assert levels.highest_level(record) == expected["level"], levels.check_levels(record)
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record))
    release = run_checker(path, "--require-ship", "--quiet")
    assert (release.returncode == 0) == expected["release_permitted"], release.stdout


@pytest.mark.parametrize("case", RELEASE_CASES, ids=lambda c: c["name"])
def test_release_policy_corpus(case):
    record = case["record"]
    assert levels.highest_level(record) == case["level"]
    blockers = levels.release_failures(record)
    reached = levels.highest_level(record)
    if reached is None or levels.LEVELS.index(reached) < levels.LEVELS.index("L2"):
        blockers.append("release requires L2 or higher")
    assert (not blockers) == case["release_permitted"], blockers


def test_placeholder_and_truncated_signatures_do_not_reach_l4():
    record = _load(CORPUS / "examples" / "l4-passing.yaml")
    assert levels.highest_level(record) == "L4"
    for signature in ("placeholder", "ed25519:" + "ab" * 16, "ecdsa-p256:" + "aa" * 21):
        broken = copy.deepcopy(record)
        broken["decision"]["signature"] = signature
        assert levels.highest_level(broken) != "L4"
        assert any("signature" in item for item in levels.check_levels(broken)["L4"])


def test_l1_fails_closed_without_jsonschema(monkeypatch):
    record = _load(CORPUS / "examples" / "l4-passing.yaml")
    assert levels.highest_level(record) == "L4"
    real_import = builtins.__import__

    def no_jsonschema(name, *args, **kwargs):
        if name == "jsonschema" or name.startswith("jsonschema."):
            raise ImportError("jsonschema unavailable")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_jsonschema)
    failures = levels.check_levels(record)
    assert levels.JSONSCHEMA_MISSING in failures["L1"]
    assert levels.highest_level(record) is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(gates="not-a-list"),
        lambda r: r.update(measures=[{"id": "reliability.pass_hat_k", "value": 1, "k": "2"}]),
        lambda r: r["decision"].update(advisory_judges=["text"]),
        lambda r: r.update(decision="ship"),
    ],
)
def test_malformed_records_hold_instead_of_crashing(mutate):
    record = copy.deepcopy(_load(CORPUS / "examples" / "l4-passing.yaml"))
    mutate(record)
    assert levels.highest_level(record) in (None, "L1", "L2")
    assert isinstance(levels.release_failures(record), list)


def test_non_mapping_record_fails_every_level():
    assert levels.check_levels(["not", "a", "record"]) == {
        level: ["record must be a mapping"] for level in levels.LEVELS
    }
    assert levels.release_failures("ship") == ["record must be a mapping"]


def test_loading_the_checker_leaves_no_global_module_behind():
    import sys

    checker.cache_clear()
    checker()
    assert "app_verification" not in sys.modules


def test_pinned_cli_reports_levels(tmp_path):
    record = _load(CORPUS / "examples" / "l2-factory-ship.yaml")
    path = tmp_path / "record.yaml"
    path.write_text(yaml.safe_dump(record))
    proc = run_checker(path, "--level", "L2", "--require-ship")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "highest level met: L2" in proc.stdout


def test_p256_signature_vector_round_trips_through_the_pinned_checker(tmp_path):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    record = _load(CORPUS / "examples" / "l4-factory-signed-pr.yaml")
    private = ec.generate_private_key(ec.SECP256R1())
    key = tmp_path / "p256.b64"
    key.write_text(
        base64.b64encode(
            private.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
        ).decode()
    )
    signature = private.sign(checker().canonical_signing_bytes(record), ec.ECDSA(hashes.SHA256()))
    record["decision"]["signature"] = "ecdsa-p256:" + base64.b64encode(signature).decode()
    assert checker().verify_signature(record, key) == []
    record["decision"]["actor"] = "mallory"
    assert checker().verify_signature(record, key)
