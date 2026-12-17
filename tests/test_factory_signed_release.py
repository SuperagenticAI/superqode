"""Signed SuperGauge records from an authenticated P-256 release decision."""

from __future__ import annotations

import base64
import copy
import json

from click.testing import CliRunner
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import pytest

from test_factory_definition import project, rewrite  # noqa: F401
from test_factory_gauge_release import _authority
from test_factory_release import signed
from test_factory_verification import make_completed, simulated_probes  # noqa: F401
from superqode.commands.factory import factory
from superqode.commands.gauge import gauge
from superqode.factory import release, verification
from superqode.factory.snapshot import canonical
from superqode.gauge.levels import check_levels
from superqode.gauge.signing import (
    EMITTER_ACTOR,
    challenge_digest,
    keyid_for_public_key,
    signing_bytes,
    verify_record,
)
from supergauge_checker import run_checker


def _public(key) -> str:
    return base64.b64encode(
        key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    ).decode()


@pytest.fixture
def verified(project, monkeypatch, simulated_probes):  # noqa: F811
    key = _authority(project)
    root, store, run = make_completed(project, monkeypatch)
    result = verification.verify_factory(run, root=root)
    return root, store, run, key, result["record"]


def test_verification_record_names_the_emitter_not_a_human(verified):
    *_, record = verified
    assert record["decision"]["actor"] == EMITTER_ACTOR
    assert "signature" not in record["decision"]


def test_challenge_message_is_the_final_record_signing_bytes(verified, tmp_path):
    root, store, run, key, record = verified
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    final = challenge["record"]
    assert base64.b64decode(challenge["message"]) == signing_bytes(final)
    decision = final["decision"]
    assert decision["actor"] == EMITTER_ACTOR
    assert decision["approver"] == "human:owner"
    assert decision["signing"] == {
        "scheme": "jcs",
        "keyid": keyid_for_public_key(_public(key)),
        "signer": "human:owner",
    }
    assert decision["approval"]["challenge_digest"] == challenge_digest(challenge["challenge"])
    assert all("release-challenge:" not in reason for reason in decision["reasons"])
    assert final["record_id"] == record["record_id"]
    path = tmp_path / "final.json"
    path.write_text(json.dumps(final))
    upstream = run_checker(path, "--signing-payload")
    assert upstream.returncode == 0, upstream.stderr
    assert upstream.stdout.encode() == signing_bytes(final)


def test_signed_record_round_trips_and_tampering_fails(verified, tmp_path):
    root, store, run, key, _ = verified
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    approved = release.authorize_release(run, signed(challenge, key), root=root)
    record = approved.metadata["factory_release"]["record"]
    assert record["decision"]["signature"].startswith("ecdsa-p256:")
    assert record["decision"]["actor"] == EMITTER_ACTOR
    assert record["decision"]["approver"] == "human:owner"
    assert record["decision"]["signing"]["scheme"] == "jcs"
    assert verify_record(record, _public(key)) == []
    assert not check_levels(record)["L1"] and not check_levels(record)["L2"]
    assert "record is unsigned" not in check_levels(record)["L4"]
    assert release.release_status(run, root=root)["signed_record"] is True

    key_file = tmp_path / "owner.p256.b64"
    key_file.write_text(_public(key))
    record_file = tmp_path / "signed.json"
    record_file.write_text(json.dumps(record))
    cli = CliRunner()
    ok = cli.invoke(
        gauge, ["gate", str(record_file), "--level", "L2", "--verify-signature", str(key_file)]
    )
    assert ok.exit_code == 0, ok.output
    assert "signature  valid" in ok.output
    upstream = run_checker(record_file, "--level", "L2", "--verify-signature", str(key_file))
    assert upstream.returncode == 0, upstream.stdout + upstream.stderr

    tampered = copy.deepcopy(record)
    tampered["decision"]["actor"] = "p256:mallory"
    bad_file = tmp_path / "tampered.json"
    bad_file.write_text(json.dumps(tampered))
    bad = cli.invoke(
        gauge, ["gate", str(bad_file), "--level", "L2", "--verify-signature", str(key_file)]
    )
    assert bad.exit_code == 1
    assert "signature invalid" in bad.output
    assert run_checker(bad_file, "--verify-signature", str(key_file)).returncode == 1

    other = ec.generate_private_key(ec.SECP256R1())
    wrong_key = tmp_path / "other.p256.b64"
    wrong_key.write_text(_public(other))
    wrong = cli.invoke(gauge, ["gate", str(record_file), "--verify-signature", str(wrong_key)])
    assert wrong.exit_code == 1

    exported = cli.invoke(factory, ["release-record", run, "--project", str(root)])
    assert exported.exit_code == 0, exported.output
    assert json.loads(exported.output) == record


def test_signature_for_one_challenge_cannot_authorize_another(verified):
    root, store, run, key, _ = verified
    first = release.issue_challenge(run, root=root, key_id="owner")
    second = release.issue_challenge(run, root=root, key_id="owner")
    replay = {
        "challenge_id": second["challenge"]["id"],
        "signature": signed(first, key)["signature"],
    }
    with pytest.raises(ValueError, match="invalid"):
        release.authorize_release(run, replay, root=root)


def test_legacy_challenge_signature_still_authorizes_without_a_signed_record(verified):
    root, store, run, key, _ = verified
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    legacy = key.sign(canonical(challenge["challenge"]).encode(), ec.ECDSA(hashes.SHA256()))
    proof = {
        "challenge_id": challenge["challenge"]["id"],
        "signature": base64.b64encode(legacy).decode(),
    }
    approved = release.authorize_release(run, proof, root=root)
    assert approved.decision.actor == "p256:owner"
    assert "record" not in approved.metadata["factory_release"]
    assert release.require_authorization(approved) == "p256:owner"
    assert release.release_status(run, root=root)["signed_record"] is False


def test_gate_without_signature_option_ignores_signatures(tmp_path):
    record_file = tmp_path / "r.json"
    record_file.write_text(json.dumps({"decision": {"verdict": "hold"}}))
    result = CliRunner().invoke(gauge, ["gate", str(record_file), "--level", "L1", "--quiet"])
    assert result.exit_code == 1
    assert "signature" not in result.output
