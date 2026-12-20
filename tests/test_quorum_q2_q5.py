"""Comprehensive Q2–Q5 acceptance tests for SuperQode Quorum × Superagents."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from superqode.desktop_service.remote_rpc import READS
from superqode.desktop_service.remote_sessions import SESSION_METHODS
from superqode.desktop_service.service import DesktopService
from superqode.factory.verification import _extract_property_evidence
from superqode.gauge.pinned import checker as supergauge_checker
from superqode.gauge import AgentQualityRecord
from superqode.quorum import (
    Ballot,
    BenchmarkCase,
    ModeBenchmarkSummary,
    QuorumSpec,
    build_calibrated_judge_record,
    compute_cohen_kappa,
    evaluate_panel_criteria,
    preview_factory_preset,
    propose_reviewer_instruction_update,
    record_verified_quorum_lesson,
    rubric_digest,
    run_quorum_benchmark,
    run_quorum_repair_cycle,
    run_quorum_review,
    save_factory_preset,
)


def _init_git_repo(tmp_path: Path, name: str = "repo") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)
    return repo


# ---------------------------------------------------------------------------
# Q2: Bounded Quorum-Factory repair loop
# ---------------------------------------------------------------------------


def test_q2_timeout_never_consumes_repair_attempt(tmp_path: Path):
    repo = _init_git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    repair_calls = {"count": 0}

    def timeout_invoker(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        raise TimeoutError("reviewer timed out")

    def repair_cb(issues: list[str], summary: str, root: Path) -> None:
        repair_calls["count"] += 1

    outcome = run_quorum_repair_cycle(
        repo,
        QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1),
        builder="antigravity",
        builder_repair=repair_cb,
        auto_repair=True,
        max_repairs=1,
        state_root=tmp_path / "state",
        invoker=timeout_invoker,
    )
    assert outcome.status == "paused"
    assert outcome.attempts_used == 1
    assert outcome.repairs_executed == 0
    assert repair_calls["count"] == 0


def test_q2_single_repair_then_independent_recheck_approves(tmp_path: Path):
    repo = _init_git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    repair_calls = {"count": 0}

    def reviewer(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        if "return a - b" in (cwd / "app.py").read_text(encoding="utf-8"):
            return json.dumps(
                {
                    "verdict": "REQUEST_CHANGES",
                    "blocking_issues": [
                        {
                            "severity": "high",
                            "location": "app.py:2",
                            "rationale": "add subtracts instead of adding",
                        }
                    ],
                    "summary": "Subtraction bug in add()",
                }
            )
        return json.dumps({"verdict": "APPROVE", "blocking_issues": [], "summary": "Fixed cleanly"})

    def repair_cb(issues: list[str], summary: str, root: Path) -> None:
        repair_calls["count"] += 1
        (root / "app.py").write_text(
            "def add(a, b):\n    return a + b  # fixed\n", encoding="utf-8"
        )

    outcome = run_quorum_repair_cycle(
        repo,
        QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1),
        builder="antigravity",
        builder_repair=repair_cb,
        auto_repair=True,
        max_repairs=5,  # Hard-capped at 1 repair / 2 attempts
        state_root=tmp_path / "state",
        invoker=reviewer,
    )
    assert outcome.status == "approved"
    assert outcome.attempts_used == 2
    assert outcome.repairs_executed == 1
    assert repair_calls["count"] == 1
    assert len(outcome.closed_findings) == 1
    assert outcome.open_findings == []
    assert outcome.factory_payload is not None
    assert outcome.factory_payload["verdict"] == "approved"
    assert outcome.factory_payload["issues"] == []


def test_q2_persistent_dispute_escalates_after_one_repair(tmp_path: Path):
    repo = _init_git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    repair_calls = {"count": 0}

    def always_defect(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        return json.dumps(
            {
                "verdict": "REQUEST_CHANGES",
                "blocking_issues": [
                    {"severity": "high", "location": "app.py:2", "rationale": "Still defective"}
                ],
                "summary": "Defect remains",
            }
        )

    def repair_cb(issues: list[str], summary: str, root: Path) -> None:
        repair_calls["count"] += 1
        (root / "app.py").write_text("def add(a, b):\n    return a * b\n", encoding="utf-8")

    outcome = run_quorum_repair_cycle(
        repo,
        QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1),
        builder="antigravity",
        builder_repair=repair_cb,
        auto_repair=True,
        max_repairs=3,
        state_root=tmp_path / "state",
        invoker=always_defect,
    )
    assert outcome.status == "escalated"
    assert outcome.attempts_used == 2
    assert outcome.repairs_executed == 1
    assert repair_calls["count"] == 1


# ---------------------------------------------------------------------------
# Q3: 5-criterion Panel rubric, exact integer math, and Save as Factory
# ---------------------------------------------------------------------------


def test_q3_panel_rubric_nine_met_one_blocker_holds():
    b_codex = Ballot(
        member_id="codex",
        phase="build",
        round_num=1,
        verdict="REQUEST_CHANGES",
        criteria={
            "correctness": "BLOCKER",
            "scope_security": "MET",
            "verification": "MET",
            "maintainability": "MET",
            "edge_cases": "MET",
        },
    )
    b_grok = Ballot(
        member_id="grok",
        phase="build",
        round_num=1,
        verdict="APPROVE",
        criteria={
            "correctness": "MET",
            "scope_security": "MET",
            "verification": "MET",
            "maintainability": "MET",
            "edge_cases": "MET",
        },
    )
    score = evaluate_panel_criteria(
        [b_codex, b_grok], phase="build", expected_members=["codex", "grok"]
    )
    assert score.support_pct == 90.0
    assert score.agreement_pct == 80.0
    assert score.mandatory_met is False
    assert score.can_advance is False
    assert score.disposition == "hold"


def test_q3_pair_never_fabricates_agreement_and_release_requires_two_reviewers():
    b_single = Ballot(
        member_id="codex",
        phase="build",
        round_num=1,
        verdict="APPROVE",
        criteria={
            "correctness": "MET",
            "scope_security": "MET",
            "verification": "MET",
            "maintainability": "MET",
            "edge_cases": "MET",
        },
    )
    pair_score = evaluate_panel_criteria([b_single], phase="build", expected_members=["codex"])
    assert pair_score.agreement_pct is None
    assert pair_score.can_advance is True

    release_single = evaluate_panel_criteria(
        [b_single], phase="release", expected_members=["codex"], strict_release=True
    )
    assert release_single.can_advance is False
    assert release_single.disposition == "hold"


def test_q3_receipt_records_rubric_digest_and_panel_scoring(tmp_path: Path):
    repo = _init_git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a + b  # ok\n", encoding="utf-8")

    def panel_invoker(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        return json.dumps(
            {
                "verdict": "APPROVE",
                "blocking_issues": [],
                "summary": "All criteria met",
                "criteria": {
                    "correctness": "MET",
                    "scope_security": "MET",
                    "verification": "MET",
                    "maintainability": "MET",
                    "edge_cases": "MET",
                },
            }
        )

    res = run_quorum_review(
        repo,
        QuorumSpec(members=["codex", "grok"], policy="severity-gated", max_review_rounds=2),
        builder="antigravity",
        phase="build",
        state_root=tmp_path / "state",
        invoker=panel_invoker,
    )
    assert res.receipt["rubric_digest"] == rubric_digest("build")
    assert res.receipt["scoring"]["support_pct"] == 100.0
    assert res.receipt["scoring"]["agreement_pct"] == 100.0
    assert len(res.receipt["initial_ballots"]) == 2
    assert res.receipt["revised_ballots"] == []


def test_q3_save_as_factory_validates_and_protects_custom_config(tmp_path: Path):
    repo = _init_git_repo(tmp_path)
    preview = preview_factory_preset(
        repo,
        builder="antigravity",
        reviewers=["codex", "grok"],
        phases=["plan", "build", "qa", "release"],
        auto_repair=True,
        max_iterations=2,
    )
    assert preview["valid"] is True
    assert preview["existing_custom"] is False
    assert "implement-r1" in preview["expanded_stage_ids"]
    assert "quorum-review-r2" in preview["expanded_stage_ids"]

    with pytest.raises(ValueError, match="confirmed=True"):
        save_factory_preset(repo, builder="antigravity", reviewers=["codex"], confirmed=False)

    saved = save_factory_preset(
        repo,
        builder="antigravity",
        reviewers=["codex", "grok"],
        confirmed=True,
    )
    assert saved["saved"] is True
    assert (repo / ".superqode" / "factory.yaml").is_file()

    # Second save must refuse to overwrite existing custom factory.yaml by default.
    with pytest.raises(ValueError, match="existing custom"):
        save_factory_preset(
            repo,
            builder="antigravity",
            reviewers=["codex"],
            confirmed=True,
        )


# ---------------------------------------------------------------------------
# Q4: B6 verification evidence, verified SpecMem lessons, and remote scoping
# ---------------------------------------------------------------------------


def test_q4_b6_property_evidence_never_fabricates_configured_seeds():
    # Stopped early after 3 examples -> reports 3, never configured 100.
    actual, seed, ce = _extract_property_evidence(
        '{"examples_run": 3, "seed": 42, "counterexample": "x = -1"}\n', ""
    )
    assert actual == 3
    assert seed == 42
    assert ce == "x = -1"

    # No telemetry emitted -> actual is None (never fabricated).
    actual_none, _, _ = _extract_property_evidence("ok\n", "")
    assert actual_none is None


def test_q4_verified_specmem_lesson_respects_gates_and_memory_off(tmp_path: Path):
    repo = _init_git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    svc = DesktopService(root=tmp_path / "desktop")
    try:
        proj = svc.open_project(str(repo))
        agent = svc.superagents.create(
            {
                "project": proj["id"],
                "name": "Quorum Tester",
                "memory_enabled": True,
                "memory_provider": "specmem",
            }
        )

        def reviewer(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
            if "return a - b" in (cwd / "app.py").read_text(encoding="utf-8"):
                return json.dumps(
                    {
                        "verdict": "REQUEST_CHANGES",
                        "blocking_issues": [
                            {
                                "severity": "high",
                                "location": "app.py:2",
                                "rationale": "Always revalidate consolidation revisions inside the write transaction.",
                            }
                        ],
                        "summary": "Concurrency bug",
                    }
                )
            return json.dumps({"verdict": "APPROVE", "blocking_issues": [], "summary": "Verified"})

        def repair_cb(issues: list[str], summary: str, root: Path) -> None:
            (root / "app.py").write_text(
                "def add(a, b):\n    return a + b  # fixed\n", encoding="utf-8"
            )

        outcome = run_quorum_repair_cycle(
            repo,
            QuorumSpec(members=["codex"], policy="severity-gated", max_review_rounds=1),
            builder="antigravity",
            builder_repair=repair_cb,
            auto_repair=True,
            state_root=tmp_path / "qstate",
            invoker=reviewer,
        )
        assert outcome.status == "approved"

        # Unverified check must NOT record a lesson.
        denied = record_verified_quorum_lesson(
            svc.superagents,
            agent_id=agent["id"],
            repair_outcome=outcome,
            verification_passed=False,
        )
        assert denied["recorded"] is False
        assert denied["reason"] == "verification_not_passed"

        # Verified repair records lesson with full provenance.
        recorded = record_verified_quorum_lesson(
            svc.superagents,
            agent_id=agent["id"],
            repair_outcome=outcome,
            verification_passed=True,
            discovered_by="codex",
            corrected_by="antigravity",
            file_paths=["app.py"],
        )
        assert recorded["recorded"] is True
        assert recorded["provenance"]["discovered_by"] == "codex"
        assert recorded["provenance"]["corrected_by"] == "antigravity"

        # Memory off must NOT record a lesson.
        svc.superagents.update({"id": agent["id"], "memory_enabled": False})
        off_res = record_verified_quorum_lesson(
            svc.superagents,
            agent_id=agent["id"],
            repair_outcome=outcome,
            verification_passed=True,
        )
        assert off_res["recorded"] is False
        assert off_res["reason"] == "memory_disabled"
    finally:
        svc.close()


def test_q4_remote_quorum_list_requires_project_grant_not_session_only():
    assert "quorum.list" in READS
    assert "quorum.list" not in SESSION_METHODS


# ---------------------------------------------------------------------------
# Q5: Replay benchmark, Cohen's kappa L3 calibration, and offline GEPA harness
# ---------------------------------------------------------------------------


def test_q5_replay_benchmark_zero_hard_stop_escapes(tmp_path: Path):
    repo_bad = _init_git_repo(tmp_path, "repo_bad")
    (repo_bad / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    repo_good = _init_git_repo(tmp_path, "repo_good")
    (repo_good / "app.py").write_text(
        "def add(a, b):\n    return a + b  # clean\n", encoding="utf-8"
    )

    cases = [
        BenchmarkCase(
            case_id="defect_hard_stop",
            repo_root=repo_bad,
            expected_outcome="defect",
            hard_stop=True,
        ),
        BenchmarkCase(
            case_id="clean_control", repo_root=repo_good, expected_outcome="clean", hard_stop=False
        ),
    ]

    def factory(case: BenchmarkCase, mode: str):
        def _inv(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
            if case.expected_outcome == "defect":
                return json.dumps(
                    {
                        "verdict": "REQUEST_CHANGES",
                        "blocking_issues": [
                            {
                                "severity": "critical",
                                "location": "app.py:2",
                                "rationale": "Hard stop defect",
                            }
                        ],
                        "summary": "Blocked",
                    }
                )
            from superqode.quorum.rubric import get_phase_rubric

            return json.dumps(
                {
                    "verdict": "APPROVE",
                    "blocking_issues": [],
                    "summary": "Clean",
                    "criteria": {item.id: "MET" for item in get_phase_rubric("build")},
                }
            )

        return _inv

    results = run_quorum_benchmark(
        cases,
        invoker_factory=factory,
        state_root=tmp_path / "bench_state",
    )
    assert results["solo"].hard_stop_violations == 1
    assert results["pair"].hard_stop_violations == 0
    assert results["pair"].confirmed_defects == 1
    assert results["pair"].false_holds == 0
    assert results["panel"].hard_stop_violations == 0
    assert results["panel"].confirmed_defects == 1
    assert results["panel"].false_holds == 0


def test_q5_cohen_kappa_calibration_passes_supergauge_l3():
    judge_labels = [
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
    ]
    human_labels = [
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
        "APPROVE",
        "HOLD",
        "APPROVE",
        "APPROVE",
    ]
    kappa = compute_cohen_kappa(judge_labels, human_labels)
    assert 0.75 <= kappa <= 0.85

    judge_block = build_calibrated_judge_record(
        judge_id="quorum-judge-v1",
        model="codex-5.3",
        judge_labels=judge_labels,
        human_labels=human_labels,
    )
    rec = AgentQualityRecord(
        profile="sg/app-verification",
        task_set="quorum-calibration",
        subject={"name": "superqode", "version": "1.0.0", "commit": "abc123"},
        assurance={
            "level": "L3",
            "judge": judge_block,
            "evidence_hashes": {"receipt": "sha256:abc"},
            "environment": {"os": "darwin"},
        },
        measures=[
            {
                "id": "assurance.quorum_review",
                "value": 1.0,
                "unit": "ratio",
                "passed": True,
                "method": "quorum_panel",
            }
        ],
        decision={"verdict": "HOLD", "reason": "Awaiting human sign-off"},
    )
    chk = supergauge_checker()
    res = chk.Result()
    chk.check_l3(rec.to_dict(), res)
    # Ensure no missing-judge or calibration failure is raised at L3.
    judge_errors = [
        err
        for err in res.failures["L3"]
        if "judge" in str(err).lower() or "kappa" in str(err).lower()
    ]
    assert judge_errors == []


def test_q5_gepa_offline_harness_never_optimizes_agreement():
    def fake_eval(instruction: str) -> ModeBenchmarkSummary:
        if "strict" in instruction:
            return ModeBenchmarkSummary(
                mode="panel",
                cases_total=10,
                escaped_blockers=0,
                hard_stop_violations=0,
                false_holds=0,
                confirmed_defects=5,
            )
        if "broken" in instruction:
            return ModeBenchmarkSummary(
                mode="panel",
                cases_total=10,
                escaped_blockers=1,
                hard_stop_violations=1,
                false_holds=0,
                confirmed_defects=4,
            )
        return ModeBenchmarkSummary(
            mode="panel",
            cases_total=10,
            escaped_blockers=1,
            hard_stop_violations=0,
            false_holds=1,
            confirmed_defects=4,
        )

    proposal = propose_reviewer_instruction_update(
        baseline_instruction="baseline prompt",
        candidate_instructions=["broken prompt", "strict defect-focused prompt"],
        evaluator=fake_eval,
    )
    assert proposal["improved"] is True
    assert proposal["selected_instruction"] == "strict defect-focused prompt"
    assert proposal["optimizes_agreement"] is False
    assert proposal["policy_immutable"] is True
    assert proposal["auto_applied"] is False


# ---------------------------------------------------------------------------
# Codex review regression tests (Panel gating, B6 SHIP blocker, Factory wiring)
# ---------------------------------------------------------------------------


def test_codex_regression_panel_rubric_failure_blocks_engine_consensus(tmp_path: Path):
    """Panel reviewers returning APPROVE with a non-MET mandatory criterion must HOLD."""
    repo = _init_git_repo(tmp_path)
    (repo / "app.py").write_text("def add(a, b):\n    return a + b  # edit\n", encoding="utf-8")

    def inconsistent_panel(member_id: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        if member_id == "codex":
            return json.dumps(
                {
                    "verdict": "APPROVE",
                    "blocking_issues": [],
                    "summary": "Looks ok except correctness concern",
                    "criteria": {
                        "correctness": "CONCERN",
                        "scope_security": "MET",
                        "verification": "MET",
                        "maintainability": "MET",
                        "edge_cases": "MET",
                    },
                }
            )
        return json.dumps(
            {
                "verdict": "APPROVE",
                "blocking_issues": [],
                "summary": "Looks good",
                "criteria": {
                    "correctness": "MET",
                    "scope_security": "MET",
                    "verification": "MET",
                    "maintainability": "MET",
                    "edge_cases": "MET",
                },
            }
        )

    res = run_quorum_review(
        repo,
        QuorumSpec(members=["codex", "grok"], policy="severity-gated", max_review_rounds=1),
        builder="antigravity",
        phase="build",
        state_root=tmp_path / "state",
        invoker=inconsistent_panel,
    )
    assert res.decision is not None
    assert res.decision.consensus_reached is False
    assert res.decision.verdict == "HOLD"
    assert res.receipt["scoring"]["can_advance"] is False


def test_codex_regression_b6_incomplete_property_and_invariant_checks_never_ship():
    """Incomplete property (0 actual examples) and incomplete invariant probes must HOLD, never SHIP."""
    from types import SimpleNamespace
    from superqode.factory.verification import verification_record

    def _make_record(results: list[dict]) -> dict:
        report = {
            "verification_id": "ver_b6_test",
            "candidate_id": "cand_1",
            "candidate_digest": "a" * 64,
            "factory_digest": "b" * 64,
            "isolation_applied": True,
            "credential_split": True,
            "repeats": 1,
            "attempts_completed": 1,
            "cases_total": len(results),
            "results": results,
            "repeat_results": [],
            "missing_evidence": [],
            "binding": {
                "candidate_id": "cand_1",
                "candidate_digest": "a" * 64,
                "candidate_tree": "d" * 64,
                "baseline_commit": "e" * 64,
                "factory_digest": "b" * 64,
                "harness_digest": "c" * 64,
                "cases": [r["id"] for r in results],
                "evaluators": {},
            },
        }
        order = SimpleNamespace(
            work_order_id="wo_1",
            goal="Verify B6",
            artifacts=[],
            tasks=[],
            metadata={
                "factory": {
                    "name": "b6-test",
                    "blueprint_digest": "b" * 64,
                    "definition": {"metadata": {"name": "b6-test"}},
                }
            },
            events=[],
        )
        artifact = SimpleNamespace(
            artifact_id="art_1",
            content=json.dumps(report),
            digest="sha256:art1",
        )
        return verification_record(order, artifact)

    # 1. Property probe with no reported example count -> seeds=0 (NOT 100) and verdict=hold (NOT ship).
    prop_rec = _make_record(
        [
            {
                "check": "regression",
                "id": "prop_1",
                "probe_kind": "property",
                "status": "passed",
                "configured_seeds": 100,
                "actual_examples": None,
                "seeds": 0,
                "evidence_complete": False,
            }
        ]
    )
    prop_measure = next(
        m for m in prop_rec["measures"] if m["id"] == "verification.property_checks"
    )
    assert prop_measure["seeds"] == 0
    assert prop_rec["decision"]["verdict"] == "hold"

    # 2. Invariant probe with incomplete evidence -> verdict=hold (NOT ship).
    inv_rec = _make_record(
        [
            {
                "check": "regression",
                "id": "inv_1",
                "probe_kind": "invariant",
                "status": "passed",
                "completed": True,
                "evidence_complete": False,
            }
        ]
    )
    assert inv_rec["decision"]["verdict"] == "hold"


def test_codex_regression_save_as_factory_compiles_quorum_reviewers_into_execution_settings(
    tmp_path: Path,
):
    """Saved Factory preset must wire selected reviewers into compiled routes, harness, and stages."""
    from superqode.factory.authoring import parse as parse_factory_yaml
    from superqode.factory.workflow import expand as expand_workflow

    repo = _init_git_repo(tmp_path)
    preview = preview_factory_preset(
        repo,
        builder="antigravity",
        reviewers=["codex", "grok"],
        phases=["plan", "build", "qa", "release"],
        auto_repair=True,
        max_iterations=2,
    )
    parsed = parse_factory_yaml(repo, preview["yaml"])
    data = parsed[0] if isinstance(parsed, tuple) else parsed
    assert data["routes"]["quorum-review"]["allow_subscription_runtimes"] is True
    assert data["routes"]["quorum-review"]["prefer"] == ["codex", "grok"]
    assert "quorum-reviewer" in data["inference"]["harnesses"]

    expanded = expand_workflow(data)
    review_stages = [s for s in expanded if s["id"].startswith("quorum-review-r")]
    assert len(review_stages) == 2
    for st in review_stages:
        assert st["harness"] == "quorum-reviewer"
        assert st["quorum"]["members"] == ["codex", "grok"]
        assert st["quorum"]["builder"] == "antigravity"

    # Also verify full end-to-end Factory compilation succeeds on a clean committed repo.
    from superqode.factory.compiler import compile_factory
    from superqode.factory.definition import load_factory
    from superqode.factory.snapshot import resolve_factory

    (repo / ".gitignore").write_text(
        ".superqode/factory/\n.superqode/workorders/\n", encoding="utf-8"
    )
    save_factory_preset(
        repo,
        builder="antigravity",
        reviewers=["codex", "grok"],
        phases=["plan", "build", "qa", "release"],
        auto_repair=True,
        max_iterations=2,
        confirmed=True,
    )
    subprocess.run(
        ["git", "add", "-f", ".gitignore", ".superqode/factory.yaml"], cwd=repo, check=True
    )
    subprocess.run(["git", "commit", "-qm", "add quorum factory"], cwd=repo, check=True)
    compiled = compile_factory(resolve_factory(load_factory(root=repo)), root=repo, goal="Fix bug")
    assert compiled.to_dict()["execution_started"] is False


def test_panel_prompt_and_unscored_approval(tmp_path):
    from superqode.quorum.rubric import get_phase_rubric

    root = _init_git_repo(tmp_path)
    (root / "app.py").write_text("value = 1\n")
    prompts = []

    def approve(member, prompt, cwd, timeout):
        prompts.append(prompt)
        return json.dumps({"verdict": "APPROVE", "summary": "OK", "blocking_issues": []})

    result = run_quorum_review(
        root,
        QuorumSpec(members=["codex", "grok"]),
        state_root=tmp_path / "reviews",
        invoker=approve,
    )
    assert prompts and all(
        criterion.id in prompt for prompt in prompts for criterion in get_phase_rubric("build")
    )
    assert not result.decision.consensus_reached
    assert result.receipt["scoring"]["pending_votes"] == 10
    with pytest.raises(ValueError, match="two independent"):
        run_quorum_review(
            root,
            QuorumSpec(members=["codex"]),
            phase="release",
            state_root=tmp_path / "reviews",
            invoker=approve,
        )


def test_attempt_rechecks_checkout_and_history_scope(tmp_path):
    root = _init_git_repo(tmp_path)
    (root / "app.py").write_text("value = 1\n")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        params = dict(
            project=svc.open_project(str(root))["id"],
            attempt_id="same",
            builder="antigravity",
            reviewers=["codex"],
            conversation_id="a",
        )
        calls = []

        def approve(*args):
            calls.append(1)
            return json.dumps({"verdict": "APPROVE", "summary": "OK", "blocking_issues": []})

        receipt = svc.quorum.review(params, invoker=approve)
        assert svc.quorum.review(params, invoker=approve)["run_id"] == receipt["run_id"]
        assert not svc.quorum.list_receipts(dict(params, conversation_id=""))["items"]
        assert svc.quorum.list_receipts(params)["items"][0]["id"] == receipt["run_id"]
        (root / "app.py").write_text("value = 2\n")
        with pytest.raises(ValueError):
            svc.quorum.review(params, invoker=approve)
        assert len(calls) == 1
    finally:
        svc.close()
