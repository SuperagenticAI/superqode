"""Exit tests for SuperQode Quorum Q0 (B1-B5) and Q1 (Desktop Pair mode)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

from superqode.desktop_service.service import DesktopService
from superqode.factory.contracts import REVIEW, check_value
from superqode.gauge.levels import check_levels
from superqode.gauge.verdict import decide
from superqode.quorum import (
    Ballot,
    BlockingIssue,
    IsolationViolationError,
    QuorumPausedError,
    QuorumRejectedError,
    QuorumSpec,
    UnverifiedRouteError,
    evaluate_quorum,
    invoke_native_cli,
    parse_ballot_from_text,
    quorum_result_to_factory_review,
    quorum_result_to_gauge_dispositions,
    run_quorum_review,
    subscription_only_env,
    validate_panel,
)


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@superqode.local")
    _git(path, "config", "user.name", "SuperQode Test")
    (path / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "initial")
    return path


# --- Q0-B1: Invalid reviews cannot advance -----------------------------------


def test_b1_panel_validation_rejects_empty_duplicates_and_self_review():
    with pytest.raises(ValueError, match="at least one"):
        validate_panel([])
    with pytest.raises(ValueError, match="Duplicate"):
        validate_panel(["codex", "codex-cli"])
    with pytest.raises(ValueError, match="Self-review"):
        validate_panel(["antigravity", "codex"], builder="agy")
    with pytest.raises(ValueError, match="Unsupported"):
        validate_panel(["codex"], policy="random")


def test_b1_timeouts_malformed_nonzero_and_majority_blocker_never_approve(tmp_path):
    # All timeouts -> PAUSED, never APPROVE.
    def timeout_invoker(member, prompt, cwd, timeout_s):
        raise TimeoutError("timed out")

    spec = QuorumSpec(members=["codex", "grok"], policy="severity-gated", max_review_rounds=1)
    res_to = run_quorum_review(
        tmp_path, spec, diff_text="+x = 1", state_root=tmp_path / "state", invoker=timeout_invoker
    )
    assert res_to.decision is not None
    assert res_to.decision.consensus_reached is False
    assert res_to.decision.verdict == "PAUSED"
    assert res_to.decision.execution_failed is True

    # Malformed JSON and invalid severity -> malformed, never APPROVE.
    bad_json = parse_ballot_from_text("codex", "build", 1, "not json at all")
    bad_sev = parse_ballot_from_text(
        "grok",
        "build",
        1,
        json.dumps(
            {
                "verdict": "REQUEST_CHANGES",
                "blocking_issues": [{"severity": "urgent", "location": "a.py", "rationale": "x"}],
            }
        ),
    )
    assert not bad_json.is_valid and not bad_sev.is_valid
    dec_bad = evaluate_quorum([bad_json, bad_sev], policy="severity-gated")
    assert dec_bad.consensus_reached is False and dec_bad.execution_failed is True

    # Majority policy with 2 approvals + 1 high blocker MUST hold.
    b1 = Ballot("codex", "build", 1, "APPROVE", summary="ok")
    b2 = Ballot("antigravity", "build", 1, "APPROVE", summary="ok")
    b3 = Ballot(
        "grok",
        "build",
        1,
        "REQUEST_CHANGES",
        blocking_issues=[BlockingIssue("high", "auth.py:12", "missing auth check")],
        summary="missing auth",
    )
    dec_maj = evaluate_quorum([b1, b2, b3], policy="majority")
    assert dec_maj.consensus_reached is False
    assert dec_maj.verdict == "HOLD"
    assert dec_maj.blocking_count == 1

    # Missing expected reviewer seat -> PAUSED.
    dec_missing = evaluate_quorum([b1], policy="severity-gated", expected_members=["codex", "grok"])
    assert dec_missing.consensus_reached is False
    assert dec_missing.missing_members == ["grok"]
    assert dec_missing.execution_failed is True

    # Contradictory APPROVE with critical issue -> malformed.
    contradictory = parse_ballot_from_text(
        "codex",
        "build",
        1,
        json.dumps(
            {
                "verdict": "APPROVE",
                "blocking_issues": [
                    {"severity": "critical", "location": "x.py", "rationale": "bug"}
                ],
                "summary": "LGTM",
            }
        ),
    )
    assert not contradictory.is_valid


# --- Q0-B2: Subscription env cleanup, nonzero exit, and reviewer isolation ---


def test_b2_subscription_env_and_nonzero_exit_and_write_isolation(tmp_path, monkeypatch):
    dirty_env = {
        "PATH": os.environ.get("PATH", ""),
        "OPENAI_API_KEY": "sk-test",
        "CODEX_API_KEY": "sk-codex",
        "OPENAI_BASE_URL": "https://evil.example",
        "GROK_CODE_XAI_API_KEY": "xai-key",
        "SUPERQODE_SPECMEM_DB": "/tmp/private.sqlite3",
        "SAFE_VAR": "keep-me",
    }
    clean = subscription_only_env("codex", dirty_env)
    for forbidden in (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "OPENAI_BASE_URL",
        "GROK_CODE_XAI_API_KEY",
        "SUPERQODE_SPECMEM_DB",
    ):
        assert forbidden not in clean
    assert clean["SAFE_VAR"] == "keep-me"

    # Official CLI availability check never inspects credential files; non-zero exit MUST fail.
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    stub = fake_bin / "codex"
    stub.write_text('#!/bin/sh\necho \'{"verdict":"APPROVE","summary":"ok"}\'\nexit 1\n')
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}:{os.environ.get('PATH', '')}")
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))

    # Non-zero exit WITH valid JSON on stdout MUST fail (never approve).
    with pytest.raises(RuntimeError, match="exited with code 1"):
        invoke_native_cli("codex", "review", tmp_path)

    # Reviewer writing to isolated workspace raises IsolationViolationError & leaves repo untouched.
    repo = _init_repo(tmp_path / "repo")
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    def rogue_writer(member, prompt, cwd, timeout_s):
        (cwd / "pwned.txt").write_text("rogue write", encoding="utf-8")
        return json.dumps({"verdict": "APPROVE", "summary": "LGTM"})

    spec = QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1)
    res = run_quorum_review(repo, spec, state_root=tmp_path / "state", invoker=rogue_writer)
    assert res.decision is not None and res.decision.consensus_reached is False
    assert res.ballots_by_round[0][0].status == "isolation_violation"
    assert not (repo / "pwned.txt").exists()


# --- Q0-B3: Complete snapshot, external receipt, secret filter, coverage -----


def test_b3_external_receipt_untracked_files_secret_filter_and_truncation(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "app.py").write_text("def add(a, b):\n    return a * b\n", encoding="utf-8")
    (repo / "new_module.py").write_text("def helper():\n    return 42\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET_TOKEN=supersecret\n", encoding="utf-8")

    seen_prompts: list[str] = []

    def ok_invoker(member, prompt, cwd, timeout_s):
        seen_prompts.append(prompt)
        return json.dumps({"verdict": "APPROVE", "summary": "Clean"})

    state_root = tmp_path / "external_state"
    spec = QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1)
    res = run_quorum_review(repo, spec, state_root=state_root, invoker=ok_invoker)

    # Receipt is persisted OUTSIDE the repo; git status has zero .superqode/quorum files.
    assert str(res.run_dir).startswith(str(state_root.resolve()))
    assert (res.run_dir / "receipt.json").is_file()
    assert not (repo / ".superqode" / "quorum").exists()
    assert "new_module.py" in seen_prompts[0]
    assert "SECRET_TOKEN" not in seen_prompts[0]
    assert any(
        e["path"] == ".env" and e["reason"] == "secret_filtered"
        for e in res.receipt["coverage"]["excluded_paths"]
    )

    # Oversized diff (> max_prompt_chars) MUST pause with incomplete_coverage, never APPROVE.
    big_diff = "+" + ("x" * 45_000)
    res_big = run_quorum_review(
        repo,
        spec,
        diff_text=big_diff,
        state_root=state_root,
        max_prompt_chars=10_000,
        invoker=ok_invoker,
    )
    assert res_big.coverage_complete is False
    assert res_big.decision is not None and res_big.decision.consensus_reached is False
    assert res_big.decision.verdict == "PAUSED"


# --- Q0-B4 & Q0-B5: Factory adapter & SuperGauge L3 preservation ------------


def test_b4_factory_adapter_contracts_and_no_repair_on_pause(tmp_path):
    state_root = tmp_path / "state"
    spec = QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1)

    # 1. Approved with advisory notes passes contracts.check_value (issues == []).
    res_ok = run_quorum_review(
        tmp_path,
        spec,
        diff_text="+x = 1",
        state_root=state_root,
        invoker=lambda m, p, c, t: json.dumps(
            {
                "verdict": "APPROVE",
                "blocking_issues": [
                    {"severity": "low", "location": "a.py:1", "rationale": "naming"}
                ],
                "summary": "Good",
            }
        ),
    )
    factory_ok = quorum_result_to_factory_review(res_ok)
    assert factory_ok["verdict"] == "approved"
    assert factory_ok["issues"] == []
    check_value({"type": "review"}, factory_ok)

    # 2. Timeout / infrastructure failure raises QuorumPausedError (never changes_requested).
    def fail_timeout(m, p, c, t):
        raise TimeoutError("timeout")

    res_paused = run_quorum_review(
        tmp_path, spec, diff_text="+x = 1", state_root=state_root, invoker=fail_timeout
    )
    with pytest.raises(QuorumPausedError):
        quorum_result_to_factory_review(res_paused)

    # 3. Actionable defect maps cleanly to changes_requested and passes contracts.check_value.
    res_changes = run_quorum_review(
        tmp_path,
        spec,
        diff_text="+x = 1",
        state_root=state_root,
        invoker=lambda m, p, c, t: json.dumps(
            {
                "verdict": "REQUEST_CHANGES",
                "blocking_issues": [
                    {"severity": "high", "location": "a.py:2", "rationale": "race"}
                ],
                "summary": "Fix race",
            }
        ),
    )
    factory_changes = quorum_result_to_factory_review(res_changes)
    assert factory_changes["verdict"] == "changes_requested"
    assert len(factory_changes["issues"]) == 1
    check_value({"type": "review"}, factory_changes)

    # 4. Explicit REJECT raises QuorumRejectedError.
    res_rej = run_quorum_review(
        tmp_path,
        spec,
        diff_text="+x = 1",
        state_root=state_root,
        invoker=lambda m, p, c, t: json.dumps(
            {"verdict": "REJECT", "blocking_issues": [], "summary": "Unsafe"}
        ),
    )
    with pytest.raises(QuorumRejectedError):
        quorum_result_to_factory_review(res_rej)


def test_b5_supergauge_dispositions_and_l3_preserved(tmp_path):
    state_root = tmp_path / "state"
    spec = QuorumSpec(members=["codex", "grok"], policy="severity-gated", max_review_rounds=1)

    def mixed_invoker(member, prompt, cwd, timeout_s):
        if member == "codex":
            return json.dumps({"verdict": "APPROVE", "summary": "ok"})
        raise TimeoutError("grok timed out")

    res = run_quorum_review(
        tmp_path, spec, diff_text="+x = 1", state_root=state_root, invoker=mixed_invoker
    )
    judges, hold_reasons = quorum_result_to_gauge_dispositions(res)
    assert judges == [{"id": "quorum:codex", "model": "codex", "verdict": "no_objection"}]
    assert any("grok" in r for r in hold_reasons)

    # Missing seat forces HOLD even when deterministic gate passes.
    verdict = decide(
        gates=[{"id": "tests", "result": "pass"}],
        hold_reasons=hold_reasons,
        judges=judges,
    )
    assert verdict["verdict"] == "hold"

    # Uncalibrated quorum_receipt linked outside `measures` does NOT trigger L3 missing-judge failure.
    minimal_record = {
        "schema_version": "0.1.0",
        "measures": [{"id": "verification.unit_tests", "value": 1.0}],
        "assurance": {},
        "quorum_receipt": res.advisory_summary,
    }
    l3_failures = check_levels(minimal_record)["L3"]
    assert not any(
        "model-graded measures reported without a judge record" in f for f in l3_failures
    )


# --- Q1: Desktop Service Quorum Pair flow ------------------------------------


def test_q1_desktop_quorum_preview_review_and_staleness(tmp_path):
    repo = _init_repo(tmp_path / "q1-repo")
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    service = DesktopService(tmp_path / "state")
    try:
        proj = service.dispatch("projects.open", {"path": str(repo)})["id"]
        preview = service.dispatch("quorum.preview", {"project": proj})
        assert preview["has_changes"] is True
        assert "app.py" in preview["included_paths"]

        receipt = service.quorum.review(
            {
                "project": proj,
                "reviewers": ["codex"],
                "builder": "antigravity",
                "phase": "build",
                "candidate_manifest_digest": preview["candidate_manifest_digest"],
            },
            invoker=lambda m, p, c, t: json.dumps(
                {
                    "verdict": "REQUEST_CHANGES",
                    "blocking_issues": [
                        {
                            "severity": "high",
                            "location": "app.py:2",
                            "rationale": "subtracts instead of adds",
                        }
                    ],
                    "summary": "Wrong operator",
                }
            ),
        )
        assert receipt["decision"]["verdict"] == "HOLD"
        assert receipt["stale"] is False
        assert Path(receipt["receipt_path"]).is_file()

        # Backend cancel invalidates an in-flight review cleanly.
        import threading

        started = threading.Event()
        release = threading.Event()

        def slow_invoker(m, p, c, t):
            started.set()
            release.wait(timeout=2.0)
            return json.dumps({"verdict": "APPROVE", "summary": "late ok"})

        box: dict = {}

        def _run():
            box["receipt"] = service.quorum.review(
                {
                    "project": proj,
                    "reviewers": ["codex"],
                    "builder": "antigravity",
                    "attempt_id": "att_cancel_1",
                },
                invoker=slow_invoker,
            )

        t = threading.Thread(target=_run)
        t.start()
        assert started.wait(timeout=2.0)
        cancel_res = service.dispatch("quorum.cancel", {"attempt_id": "att_cancel_1"})
        assert cancel_res["cancelled"] is True
        release.set()
        t.join(timeout=5.0)
        assert box["receipt"]["decision"]["verdict"] == "PAUSED"
        assert box["receipt"]["stale"] is True

        # Editing the file after review marks the stored receipt stale when listed.
        (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        listed = service.dispatch("quorum.list", {"project": proj})["items"]
        assert len(listed) >= 1
        assert all(item["stale"] is True for item in listed)
    finally:
        service.close()
