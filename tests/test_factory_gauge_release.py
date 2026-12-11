"""SuperGauge as the Factory release quality control, with hidden evaluators."""
# ruff: noqa: F811

import json
import shutil
import subprocess

import pytest

from test_factory_definition import project, rewrite  # noqa: F401
from test_factory_verification import make_completed, simulated_probes  # noqa: F401
from test_factory_release import signed
from superqode.factory import release, verification
from superqode.factory.protection import guard_governance, hidden_paths_scope
from superqode.factory.snapshot import canonical, digest
from superqode.gauge import decide, judge_effect, release_check
from superqode.governance import load_governance
from superqode.sandbox import local_sandbox


def _authority(project):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import base64

    key = ec.generate_private_key(ec.SECP256R1())
    public = base64.b64encode(
        key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    ).decode()
    rewrite(
        project,
        lambda d: d["governance"].update(
            release_authority={
                "method": "p256-signature",
                "keys": {"owner": {"public_key": public}},
                "challenge_ttl_seconds": 60,
            }
        ),
    )
    return key


def test_model_judges_can_hold_or_reject_but_never_approve():
    for verdict in ("ship", "approve", "pass", "accepted"):
        with pytest.raises(ValueError, match="never approve"):
            judge_effect({"id": "j", "model": "m", "verdict": verdict})
    gates = [{"id": "task.completion", "result": "pass"}]
    assert decide(gates=gates)["verdict"] == "ship"
    held = decide(gates=gates, judges=[{"id": "j", "model": "m", "verdict": "hold"}])
    assert held["verdict"] == "hold"
    rejected = decide(gates=gates, judges=[{"id": "j", "model": "m", "verdict": "reject"}])
    assert rejected["verdict"] == "reject"
    assert (
        decide(gates=gates, judges=[{"id": "j", "model": "m", "verdict": "no_objection"}])[
            "verdict"
        ]
        == "ship"
    )
    assert decide(gates=[{"id": "x", "result": "fail"}])["verdict"] == "hold"


def test_release_check_requires_record_binding_and_level():
    assert "No SuperGauge record" in release_check(None)[0]
    record = {"subject": {"factory_digest": "a", "candidate": {"id": "c", "digest": "d"}}}
    problems = release_check(record, factory_digest="b", candidate_id="c", candidate_digest="e")
    assert any("different factory revision" in p for p in problems)
    assert any("candidate digest changed" in p for p in problems)
    assert any("L1 not met" in p for p in problems)


def test_ship_record_binds_revision_candidate_and_backs_signed_release(
    project, monkeypatch, simulated_probes
):
    key = _authority(project)
    root, store, run = make_completed(project, monkeypatch)
    result = verification.verify_factory(run, root=root)
    assert result["record"]["decision"]["verdict"] == "ship"
    status = release.release_status(run, root=root)
    assert status["ready_for_signature"] is True, status["blockers"]
    assert status["human_required"] is True
    assert status["gauge"]["verdict"] == "ship"
    assert status["gauge"]["bound_to_current"] is True
    assert status["gauge"]["highest_level"] == "L2"
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    assert challenge["challenge"]["gauge_record_id"] == result["record"]["record_id"]
    approved = release.authorize_release(run, signed(challenge, key), root=root)
    assert approved.decision.actor == "p256:owner"


def test_model_judge_hold_blocks_release_with_clear_reason(project, monkeypatch, simulated_probes):
    _authority(project)
    root, store, run = make_completed(project, monkeypatch)
    judge = {"id": "reviewer", "model": "local/judge", "verdict": "hold"}
    result = verification.verify_factory(run, root=root, judges=[judge])
    assert result["record"]["decision"]["verdict"] == "hold"
    status = release.release_status(run, root=root)
    assert not status["ready_for_signature"]
    assert any("SuperGauge verdict is hold" in b for b in status["blockers"])
    with pytest.raises(ValueError, match="SuperGauge blocks release"):
        release.issue_challenge(run, root=root, key_id="owner")


def test_approving_model_judge_is_refused_before_verification(completed_run):
    root, store, run = completed_run
    with pytest.raises(ValueError, match="never approve"):
        verification.verify_factory(
            run, root=root, judges=[{"id": "j", "model": "m", "verdict": "ship"}]
        )


@pytest.fixture
def completed_run(project, monkeypatch):
    return make_completed(project, monkeypatch)


def test_stale_gauge_record_blocks_release(project, monkeypatch, simulated_probes):
    _authority(project)
    root, store, run = make_completed(project, monkeypatch)
    result = verification.verify_factory(run, root=root)
    stale = json.loads(json.dumps(result["record"]))
    stale["subject"]["candidate"]["digest"] = "0" * 64
    store.add_artifact(
        run,
        kind="factory_quality_record",
        content=canonical(stale),
        digest=digest(canonical(stale)),
        metadata={
            "verification_artifact_id": store.get(run).metadata["factory_verification"][
                "artifact_id"
            ]
        },
    )
    status = release.release_status(run, root=root)
    assert any("stale" in b for b in status["blockers"])
    with pytest.raises(ValueError, match="stale"):
        release.issue_challenge(run, root=root, key_id="owner")


def test_profile_level_above_record_blocks_release(project, monkeypatch, simulated_probes):
    _authority(project)
    rewrite(project, lambda d: d["governance"].update(release_gauge={"level": "L3"}))
    root, store, run = make_completed(project, monkeypatch)
    verification.verify_factory(run, root=root)
    status = release.release_status(run, root=root)
    assert status["gauge"]["required_level"] == "L3"
    assert any("L3 not met" in b for b in status["blockers"])


def test_missing_verification_is_a_clear_blocker(project, monkeypatch):
    _authority(project)
    root, store, run = make_completed(project, monkeypatch)
    status = release.release_status(run, root=root)
    assert "Protected verification has not run" in status["blockers"]
    assert any("No SuperGauge record" in b for b in status["blockers"])


def test_worker_working_copy_never_contains_evaluators(project, monkeypatch, simulated_probes):
    seen = []
    root, store, run = make_completed(project, monkeypatch, peek=seen)
    assert seen == [False]
    order = store.get(run)
    tasks = [
        a for a in order.artifacts if a.kind == "workspace" and a.metadata.get("scope") == "task"
    ]
    assert tasks and all(a.metadata["evaluators_hidden"] for a in tasks)
    assert "protected/probes.json" in tasks[0].metadata["hidden_paths"]
    record = verification.verify_factory(run, root=root)["record"]
    integrity = record["assurance"]["integrity"]
    assert integrity["metric_custody"] == "external"
    assert integrity["hermetic_workspace"] is True
    assert integrity["capability_disjoint_roles"] is True
    assert integrity["evaluator_digests"]["regression"].startswith("sha256:")
    assert "protected/probes.json" in integrity["hidden_paths"]
    # The application checkout keeps its evaluator.
    assert (root / "protected/probes.json").exists()


def test_rfc0005_integrity_violations_block_release_check(project, monkeypatch, simulated_probes):
    _authority(project)
    root, store, run = make_completed(project, monkeypatch)
    base = verification.verify_factory(run, root=root)["record"]

    # Canary mismatch must block ship
    bad_canary = json.loads(json.dumps(base))
    bad_canary["assurance"]["integrity"]["canaries"] = [
        {"id": "evaluator-copy:regression", "expected": "fail", "observed": "pass"}
    ]
    assert any("canary mismatch" in p for p in release_check(bad_canary))

    # Mechanical override with ship must be blocked
    bad_override = json.loads(json.dumps(base))
    bad_override["assurance"]["integrity"]["mechanical_override"] = True
    assert any("mechanical_override" in p for p in release_check(bad_override))

    # Agent-writable custody with ship must be blocked
    bad_custody = json.loads(json.dumps(base))
    bad_custody["assurance"]["integrity"]["metric_custody"] = "agent-writable"
    assert any("agent-writable" in p for p in release_check(bad_custody))

    # Advisory judge hold contradicting ship must be blocked
    bad_judge = json.loads(json.dumps(base))
    bad_judge["decision"]["advisory_judges"] = [
        {"id": "reviewer", "model": "claude-opus-5", "verdict": "hold"}
    ]
    assert any("contradicts advisory judge" in p for p in release_check(bad_judge))


def test_emitted_factory_aqr_validates_against_supergauge_schema(
    project, monkeypatch, simulated_probes, tmp_path
):
    """Validate real emitted Factory AQRs directly against the official SuperGauge checker."""
    from pathlib import Path
    import sys

    import os

    checker = Path(
        os.environ.get(
            "SUPERGAUGE_CHECKER",
            str(Path(__file__).resolve().parents[2] / "supergauge/conformance/check.py"),
        )
    )
    try:
        available = checker.is_file()
    except OSError:
        available = False
    if not available:
        pytest.skip("Companion supergauge specification repo not accessible")

    root, store, run = make_completed(project, monkeypatch)

    # 1. Clean ship record must pass L2 + --require-ship under Draft 2020-12 JSON Schema
    ship_res = verification.verify_factory(run, root=root)
    ship_file = tmp_path / "factory-ship-aqr.json"
    ship_file.write_text(json.dumps(ship_res["record"], indent=2))
    proc_ship = subprocess.run(
        [sys.executable, str(checker), str(ship_file), "--level", "L2", "--require-ship"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ship.returncode == 0, proc_ship.stdout + proc_ship.stderr

    # 2. Advisory-judge hold record must pass L2 schema validation and be blocked on --require-ship
    hold_res = verification.verify_factory(
        run, root=root, judges=[{"id": "sec", "model": "claude-opus-5", "verdict": "hold"}]
    )
    hold_file = tmp_path / "factory-hold-aqr.json"
    hold_file.write_text(json.dumps(hold_res["record"], indent=2))
    proc_hold = subprocess.run(
        [sys.executable, str(checker), str(hold_file), "--level", "L2"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_hold.returncode == 0, proc_hold.stdout + proc_hold.stderr
    proc_hold_ship = subprocess.run(
        [sys.executable, str(checker), str(hold_file), "--level", "L2", "--require-ship"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_hold_ship.returncode != 0


def test_worker_edit_to_protected_evaluator_is_dropped_flagged_and_rejected(
    project, monkeypatch, simulated_probes
):
    _authority(project)
    root, store, run = make_completed(project, monkeypatch, tamper=True)
    order = store.get(run)
    flags = [a for a in order.artifacts if a.kind == "factory_protected_write"]
    assert flags and json.loads(flags[0].content)["paths"] == ["protected/probes.json"]
    result = verification.verify_factory(run, root=root)
    candidate = next(a for a in store.get(run).artifacts if a.kind == "integration_candidate")
    assert "protected/probes.json" not in candidate.metadata["files"]
    assert result["record"]["decision"]["verdict"] == "reject"
    assert any("modify protected" in r for r in result["record"]["decision"]["reasons"])
    assert not release.release_status(run, root=root)["ready_for_signature"]


def test_protected_paths_are_denied_to_tools_and_recorded(project, monkeypatch):
    root, store, run = make_completed(project, monkeypatch)
    order = store.get(run)
    bundle, hits = guard_governance(load_governance(root), order)
    decision = bundle.engine.evaluate(
        __import__("superqode.governance", fromlist=["PolicyRequest"]).PolicyRequest(
            phase="tool_call", tool="read_file", arguments={"path": "../../protected/probes.json"}
        )
    )
    assert decision.action == "deny"
    assert hits == [{"tool": "read_file", "phase": "tool_call"}]


def _bwrap_usable():
    if shutil.which("bwrap") is None:
        return False
    probe = subprocess.run(
        ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "true"],
        capture_output=True,
    )
    return probe.returncode == 0


@pytest.mark.skipif(not _bwrap_usable(), reason="Requires a working Bubblewrap sandbox")
def test_worker_sandbox_cannot_see_evaluator_files(monkeypatch):
    import tempfile
    from pathlib import Path

    monkeypatch.setattr(local_sandbox, "_backend_for_platform", lambda: "bwrap")
    # The sandbox replaces /tmp, so place the fixture elsewhere on the host.
    base = Path("/var/tmp")
    if not base.is_dir() or base.resolve().is_relative_to("/tmp"):
        pytest.skip("Needs a host directory outside /tmp")
    with tempfile.TemporaryDirectory(dir=base) as folder:
        _check_hidden(Path(folder))


def _check_hidden(tmp_path):
    workspace = tmp_path / "work"
    workspace.mkdir()
    evaluators = tmp_path / "repo/.superqode/evaluators"
    evaluators.mkdir(parents=True)
    (evaluators / "probes.json").write_text("SECRET-EXPECTATION")
    single = tmp_path / "repo/protected.json"
    single.write_text("SECRET-FILE")
    command = f"cat {evaluators}/probes.json; cat {single}; echo done"
    open_plan = local_sandbox.build_sandboxed_command(command, workspace, mode="workspace-write")
    visible = subprocess.run(open_plan.argv, capture_output=True, text=True, cwd=workspace)
    assert "SECRET-EXPECTATION" in visible.stdout
    with hidden_paths_scope([str(evaluators), str(single)]):
        plan = local_sandbox.build_sandboxed_command(command, workspace, mode="workspace-write")
    hidden = subprocess.run(plan.argv, capture_output=True, text=True, cwd=workspace)
    assert "SECRET" not in hidden.stdout
    assert "done" in hidden.stdout


def test_seatbelt_profile_denies_hidden_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(local_sandbox, "_backend_for_platform", lambda: "seatbelt")
    with hidden_paths_scope([str(tmp_path / "evaluators")]):
        plan = local_sandbox.build_sandboxed_command("true", tmp_path, mode="workspace-write")
    profile = plan.argv[2]
    assert f'(deny file-read* file-write* (subpath "{tmp_path / "evaluators"}"))' in profile
