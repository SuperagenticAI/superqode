"""Tests for automated stage-based Quorum workflows."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from superqode.desktop_service.service import DesktopService
from superqode.quorum.workflow import (
    WorkflowConfig,
    apply_workflow,
    default_workflow_config,
    list_workflow_runs,
    load_workflow_run,
    run_workflow,
    workflow_config_from_dict,
)


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@superqode.local")
    _git(path, "config", "user.name", "SuperQode Test")
    (path / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "initial")
    return path


def _ballot(
    verdict: str = "APPROVE", blocking: list[dict] | None = None, criteria: dict | None = None
) -> str:
    payload: dict = {
        "verdict": verdict,
        "blocking_issues": blocking or [],
        "summary": "reviewed",
    }
    if criteria is not None:
        payload["criteria"] = criteria
    return json.dumps(payload)


@pytest.mark.parametrize("needs_proof", [False, True])
def test_build_document_review_uses_frozen_evidence(tmp_path: Path, needs_proof):
    repo = _init_repo(tmp_path / "repo")
    original = b"# Example\n\none\ntwo\nthree\n## Run\nexample\n"
    revised = original.replace(b"## Run", b"## Quick Start")
    (repo / "README.md").write_bytes(original)
    (repo / "index.md").write_text("private preamble\n[Run](./README.md#RUN)")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "docs")
    prompts = {}
    writes = []

    def write(member, prompt, cwd, timeout_s):
        writes.append(member)
        (cwd / "README.md").write_bytes(revised)
        return "Changed the heading."

    def review(member, prompt, cwd, timeout_s):
        prompts[member] = prompt
        return _ballot(
            criteria={
                "correctness": "MET",
                "scope_security": "MET",
                "verification": "CONCERN" if member == "antigravity" and needs_proof else "MET",
                "maintainability": "MET",
                "edge_cases": "MET",
            }
        )

    config = default_workflow_config(
        builder="codex", reviewers=["grok", "antigravity"], phases=["build"]
    )
    state = tmp_path / "state"
    result = run_workflow(
        repo,
        config,
        "Rename Run to Quick Start.",
        state_root=state,
        invoker=review,
        writer_invoker=write,
    )
    assert writes == ["codex"], result["reason"]
    assert set(prompts) == {"grok", "antigravity"}, result["reason"]
    trace = json.loads(
        (state / result["repo_id"] / result["run_id"] / "supertrace.json").read_text()
    )
    (check,) = [e for e in trace["collaboration_events"] if e["action"] == "document_checks"]
    evidence = check["verification"]
    (doc,) = evidence["documents"]
    assert doc["only_changed_line"] == 6
    assert doc["all_other_lines_byte_identical"] and doc["line_ending_preserved"]
    assert doc["markdown_files_containing_anchor_text"] == 1
    for prompt in prompts.values():
        assert evidence["candidate_digest"] in prompt
        assert "INDEPENDENT DOCUMENT CHECKS" in prompt and "private preamble" not in prompt
        assert "Shell commands are unavailable" in prompt
    assert (repo / "README.md").read_bytes() == original
    assert not result["verified"]
    if needs_proof:
        assert result["status"] == "paused" and not result["can_apply"]
        assert result["stages"][-1]["resolution"] == "needs_verification"
        assert "antigravity" in result["reason"] and "grok" not in result["reason"]
    else:
        assert result["can_apply"] and result["candidate_digest"] == check["candidate_digest"]
        assert "No test stage" in result["reason"]


def test_document_checks_distinguish_line_endings_mixed_and_stale_changes(tmp_path: Path):
    import hashlib

    from superqode.quorum.build_evidence import document_evidence

    root = _init_repo(tmp_path / "repo")
    path = root / "README.md"
    path.write_bytes(b"## Run\nend\n")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "docs")
    path.write_bytes(b"## Run\r\nend\n")
    files = {"README.md": {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "exec": 0}}
    check = document_evidence(root, "HEAD", "snapshot", files)["documents"][0]
    assert not check["line_ending_preserved"]
    assert check["markdown_files_containing_anchor_text"] == 0
    assert document_evidence(root, "HEAD", "snapshot", dict(files, **{"app.py": None})) is None
    path.write_bytes(b"## Changed\n")
    with pytest.raises(ValueError, match="Candidate changed"):
        document_evidence(root, "HEAD", "snapshot", files)


def test_only_safe_sealed_test_names_are_in_scope_guidance(tmp_path: Path):
    from superqode.quorum.workflow import _scope_guidance

    repo = _init_repo(tmp_path / "repo")
    (repo / "AGENTS.md").write_text("private project details")
    seal = repo / ".superqode/test-seal.json"
    seal.parent.mkdir()
    (repo / "credentials.json").write_text("private data")
    (repo / "link.py").symlink_to(repo / "app.py")
    files = {
        p: "private checksum" for p in ["app.py", "credentials.json", "../other.py", "link.py"]
    }
    seal.write_text(json.dumps({"files": files, "actor": "private name"}))
    guidance = _scope_guidance(repo, True)
    assert "app.py" in guidance and "AGENTS.md" in guidance
    assert all(word not in guidance for word in ("private", "credentials", "other.py", "link.py"))
    assert "app.py" not in _scope_guidance(repo, False)
    seal.write_text("invalid")
    assert "app.py" not in _scope_guidance(repo, True)


@pytest.mark.parametrize("serial", [False, True])
def test_three_agent_challenges_follow_panel_policy_and_keep_drafts_separate(tmp_path, serial):
    import threading

    repo = _init_repo(tmp_path / "repo")
    barrier = threading.Barrier(3, timeout=5)
    calls = []
    peers = {"grok": "codex", "antigravity": "grok", "codex": "antigravity"}

    def read(member, prompt, cwd, timeout_s):
        if "one participant in an automated" in prompt:
            return "draft-" + member
        if "Challenge this anonymous proposal" in prompt:
            assert prompt.count("draft-") == 1 and "draft-" + peers[member] in prompt
            assert "objection-" not in prompt
            calls.append((member, cwd))
            if not serial:
                barrier.wait()
            return "objection-" + member
        if "lead/synthesizer" in prompt:
            assert len(calls) == 3 and prompt.count("objection-") == 3
            return "shared plan"
        return _ballot(
            criteria={
                "correctness": "MET",
                "scope_security": "MET",
                "verification": "MET",
                "requirements_coverage": "MET",
                "risk_mitigation": "MET",
            }
        )

    cfg = default_workflow_config(
        phases=["plan"], challenge=True, serial_reviewers=serial, reviewers=["grok", "antigravity"]
    )
    result = run_workflow(repo, cfg, "Small edit", state_root=tmp_path / "state", invoker=read)
    assert result["status"] == "completed", result["reason"]
    assert len({cwd for _, cwd in calls}) == 3
    assert result["provider_calls"] == 9
    if serial:
        assert [member for member, _ in calls] == list(peers)


def _plan_config(**overrides) -> dict:
    cfg = {
        "name": "test-plan",
        "max_provider_calls": 24,
        "max_wall_seconds": 300,
        "timeout_s": 10,
        "stages": [
            {
                "id": "plan",
                "kind": "consensus",
                "phase": "plan",
                "mode": "independent_parallel",
                "producers": ["codex"],
                "reviewers": ["antigravity"],
                "participants": ["codex", "antigravity"],
            }
        ],
    }
    cfg.update(overrides)
    return cfg


def test_plan_stage_blind_proposals_then_consensus(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    prompts: list[tuple[str, str]] = []

    def invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        prompts.append((member, prompt))
        if "one participant in an automated" in prompt:
            return f"proposal from {member}"
        if "lead/synthesizer" in prompt:
            assert "proposal from codex" in prompt
            assert "proposal from antigravity" in prompt
            return "synthesized plan"
        return _ballot("APPROVE")

    cfg = workflow_config_from_dict(_plan_config())
    state = run_workflow(
        repo,
        cfg,
        "Design the feature",
        state_root=tmp_path / "state",
        invoker=invoker,
        writer_invoker=lambda *a: "",
    )
    assert state["status"] == "completed"
    assert state["stages"][0]["status"] == "completed"
    assert state["stages"][0]["resolution"] == "consensus"
    assert state["stages"][0]["artifact"] == "synthesized plan"
    assert state["artifacts"]["plan"] == "synthesized plan"
    # The first two calls are blind proposals: neither contains the other's output.
    proposal_prompts = [p for _, p in prompts if "one participant in an automated" in p]
    assert len(proposal_prompts) == 2
    assert all("proposal from" not in p for p in proposal_prompts)
    # 2 proposals + 1 synthesis + 1 review = 4 provider calls.
    assert state["provider_calls"] == 4
    assert list_workflow_runs(repo, state_root=tmp_path / "state")[0]["run_id"] == state["run_id"]
    assert (
        load_workflow_run(repo, state["run_id"], state_root=tmp_path / "state")["status"]
        == "completed"
    )


def test_stagnation_stops_before_duplicate_review(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    calls: list[str] = []

    def invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        if "one participant in an automated" in prompt:
            calls.append("propose")
            return "unchanged plan"
        if "lead/synthesizer" in prompt:
            calls.append("synthesize")
            return "unchanged plan"
        if "independent reviewer" in prompt:
            calls.append("review")
            return _ballot(
                "REQUEST_CHANGES",
                [{"severity": "high", "location": "plan", "rationale": "missing detail"}],
            )
        calls.append("revise")
        return "unchanged plan"

    cfg = workflow_config_from_dict(_plan_config(max_rounds=3, on_exhaustion="pause"))
    state = run_workflow(
        repo,
        cfg,
        "Plan",
        state_root=tmp_path / "state",
        invoker=invoker,
        writer_invoker=lambda *a: "",
    )
    assert state["status"] == "paused"
    stage = state["stages"][0]
    assert len(stage["rounds"]) == 1
    assert "stagnated" in stage["reason"].lower()
    assert calls.count("review") == 1


def test_chair_resolution_records_dissent(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")

    def invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        if "one participant in an automated" in prompt:
            return "first plan"
        if "lead/synthesizer" in prompt:
            return "synthesized plan"
        if "independent reviewer" in prompt:
            return _ballot(
                "REQUEST_CHANGES",
                [{"severity": "high", "location": "plan", "rationale": "open risk"}],
            )
        if "designated Quorum chair" in prompt:
            assert member == "claude"
            return "chair final plan"
        return "revised plan"

    cfg = workflow_config_from_dict(
        _plan_config(
            max_rounds=1,
            on_exhaustion="chair_resolve",
            chair="claude",
        )
    )
    state = run_workflow(
        repo,
        cfg,
        "Plan",
        state_root=tmp_path / "state",
        invoker=invoker,
        writer_invoker=lambda *a: "",
    )
    assert state["status"] == "completed_with_dissent"
    stage = state["stages"][0]
    assert stage["resolution"] == "chair_resolve"
    assert stage["unresolved_dissent"] is True
    assert stage["artifact"] == "chair final plan"
    assert state["unresolved_dissent"] is True


def test_budget_exhaustion_fails_closed(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")

    def invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        if "one participant in an automated" in prompt:
            return "proposal"
        return _ballot("APPROVE")

    cfg = workflow_config_from_dict(_plan_config(max_provider_calls=2))
    state = run_workflow(
        repo,
        cfg,
        "Plan",
        state_root=tmp_path / "state",
        invoker=invoker,
        writer_invoker=lambda *a: "",
    )
    assert state["status"] == "paused"
    assert state["provider_calls"] == 2
    assert "budget" in state["stages"][0]["reason"].lower()


def test_config_rejects_unsafe_release_combinations():
    base = {
        "stages": [
            {
                "id": "release",
                "phase": "release",
                "producers": ["codex"],
                "reviewers": ["antigravity"],
            }
        ]
    }
    with pytest.raises(ValueError, match="two independent"):
        workflow_config_from_dict(base)
    with pytest.raises(ValueError, match="accept_with_dissent"):
        workflow_config_from_dict(
            {
                "on_exhaustion": "accept_with_dissent",
                "stages": [
                    {
                        "id": "release",
                        "phase": "release",
                        "producers": ["codex"],
                        "reviewers": ["antigravity", "grok"],
                    }
                ],
            }
        )
    with pytest.raises(ValueError, match="requires a chair"):
        workflow_config_from_dict(
            {
                "on_exhaustion": "chair_resolve",
                "stages": [
                    {
                        "id": "plan",
                        "phase": "plan",
                        "producers": ["codex"],
                        "reviewers": ["antigravity"],
                    }
                ],
            }
        )


def test_build_stage_single_writer_repair_then_approval(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    writer_calls: list[str] = []
    reviewer_calls: list[str] = []

    def writer(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        writer_calls.append(member)
        text = (cwd / "app.py").read_text(encoding="utf-8")
        if "return a * b" in text:
            (cwd / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            return "fixed add()"
        (cwd / "app.py").write_text("def add(a, b):\n    return a * b\n", encoding="utf-8")
        return "introduced add()"

    def reviewer(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        reviewer_calls.append(member)
        text = (cwd / "app.py").read_text(encoding="utf-8")
        if "return a * b" in text:
            return _ballot(
                "REQUEST_CHANGES",
                [{"severity": "high", "location": "app.py:2", "rationale": "multiplies"}],
            )
        return _ballot("APPROVE")

    cfg = workflow_config_from_dict(
        {
            "name": "build-only",
            "max_rounds": 3,
            "on_exhaustion": "pause",
            "stages": [
                {
                    "id": "build",
                    "kind": "build",
                    "phase": "build",
                    "producers": ["codex"],
                    "reviewers": ["antigravity"],
                }
            ],
        }
    )
    state = run_workflow(
        repo,
        cfg,
        "Fix add",
        state_root=tmp_path / "state",
        invoker=reviewer,
        writer_invoker=writer,
    )
    assert state["status"] == "completed"
    stage = state["stages"][0]
    assert len(stage["rounds"]) == 2
    assert stage["rounds"][0]["verdict"] == "HOLD"
    assert stage["rounds"][1]["verdict"] == "APPROVE"
    assert writer_calls == ["codex", "codex"]
    assert reviewer_calls == ["antigravity", "antigravity"]
    assert not state["applied"]
    state = apply_workflow(
        repo, state["run_id"], state["candidate_digest"], state_root=tmp_path / "state"
    )
    assert (repo / "app.py").read_text(encoding="utf-8").endswith("return a + b\n")


def test_desktop_workflow_rpc_preview_run_list_status(tmp_path: Path):
    root = _init_repo(tmp_path / "repo")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        project = svc.open_project(str(root))["id"]
        preview = svc.quorum.handle(
            "workflow.preview",
            {
                "project": project,
                "builder": "codex",
                "reviewers": ["antigravity"],
                "phases": ["plan"],
            },
        )
        assert preview["stages"][0]["id"] == "plan"
        assert preview["config"]["serial_reviewers"] is True
        parallel = svc.quorum.handle(
            "workflow.preview", {"project": project, "phases": ["plan"], "serial_reviewers": False}
        )
        assert parallel["serial_reviewers"] is False and parallel["minimum_calls"] == 4

        def invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
            if "one participant in an automated" in prompt:
                return "proposal"
            if "lead/synthesizer" in prompt:
                return "plan artifact"
            return _ballot("APPROVE")

        state = svc.quorum.workflow_run(
            {
                "project": project,
                "task": "Plan",
                "run_id": "rpc-test",
                "config": preview["config"],
            },
            invoker=invoker,
            writer_invoker=lambda *a: "",
        )
        assert state["status"] == "completed"
        listing = svc.quorum.handle("workflow.list", {"project": project})
        assert listing["items"][0]["run_id"] == state["run_id"]
        status = svc.quorum.handle(
            "workflow.status", {"project": project, "run_id": state["run_id"]}
        )
        assert status["status"] == "completed"
    finally:
        svc.close()


# ---------------------------------------------------------------------------
# Regression tests for the review follow-up: real verify execution, release,
# accept_with_dissent, cancellation + durable resume, build isolation, lease,
# blocking stagnation, and dissent labelling.
# ---------------------------------------------------------------------------

import subprocess
import sys
import threading
import time

from superqode.gauge.runners import seal_tests
from superqode.quorum.adapters import InvocationCancelled, _run_cli_process
from superqode.quorum.rubric import get_phase_rubric


def _consensus_stage(stage_id, phase, producers, reviewers, mode="independent_parallel", **kw):
    return {
        "id": stage_id,
        "kind": "consensus",
        "phase": phase,
        "mode": mode,
        "participants": list(dict.fromkeys([*producers, *reviewers])),
        "producers": producers,
        "reviewers": reviewers,
        **kw,
    }


def _build_stage(producers, reviewers, **kw):
    return {
        "id": "build",
        "kind": "build",
        "phase": "build",
        "mode": "producer_first",
        "participants": list(dict.fromkeys([*producers, *reviewers])),
        "producers": producers,
        "reviewers": reviewers,
        **kw,
    }


_BUILD_CRITERIA = {c.id: "MET" for c in get_phase_rubric("build")}
_QA_CRITERIA = {c.id: "MET" for c in get_phase_rubric("qa")}
_PLAN_CRITERIA = {c.id: "MET" for c in get_phase_rubric("plan")}


def _approve_ballot(
    member: str, phase: str = "plan", issues: list | None = None, criteria: dict | None = None
) -> str:
    return json.dumps(
        {
            "format": "superqode.quorum.ballot/1",
            "member_id": member,
            "phase": phase,
            "round": 1,
            "verdict": "APPROVE",
            "criteria": criteria or {},
            "blocking_issues": issues or [],
            "non_blocking_suggestions": [],
            "confidence": 0.9,
            "rationale": "Looks good.",
        }
    )


def _request_changes_ballot(member: str, rationale: str = "Blocking issue.") -> str:
    return json.dumps(
        {
            "format": "superqode.quorum.ballot/1",
            "member_id": member,
            "phase": "plan",
            "round": 1,
            "verdict": "REQUEST_CHANGES",
            "criteria": {},
            "blocking_issues": [
                {"severity": "high", "location": "app.py:2", "rationale": rationale}
            ],
            "non_blocking_suggestions": [],
            "confidence": 0.9,
            "rationale": "Blocking issue.",
        }
    )


def _write_verify_setup(repo: Path, *, breaking: bool) -> None:
    """Create a deterministic custom contract verification suite + test seal."""
    adapter = repo / "adapter.py"
    payload = (
        '{"format": "supergauge.layer-result/1", "layer": "contract", '
        '"contracts_verified": 1, "breaking_changes": %d}' % (1 if breaking else 0)
    )
    adapter.write_text(
        "import json, os\n"
        "from pathlib import Path\n"
        f"Path(os.environ['SUPERGAUGE_RESULT_PATH']).write_text({payload!r})\n",
        encoding="utf-8",
    )
    verify_dir = repo / ".superqode"
    verify_dir.mkdir(exist_ok=True)
    (verify_dir / "verify.yaml").write_text(
        "project_name: test-app\n"
        "profile: sg/app-verification\n"
        "tier: T1\n"
        "contract:\n"
        "  enabled: true\n"
        "  engine: custom\n"
        f"  command: {sys.executable} adapter.py\n"
        "  report_path: contract-result.json\n",
        encoding="utf-8",
    )
    seal_tests(repo, ["*.py"], actor="pytest")


def _verify_only_config(**overrides) -> WorkflowConfig:
    base = dict(max_rounds=2, max_provider_calls=20)
    base.update(overrides)
    return workflow_config_from_dict(
        {
            "stages": [_consensus_stage("verify", "qa", ["codex", "claude"], ["gemini", "grok"])],
            **base,
        }
    )


def test_verify_stage_runs_real_verification_and_passes(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    _write_verify_setup(repo, breaking=False)
    seen_prompts: list[str] = []

    qa_criteria = {c.id: "MET" for c in get_phase_rubric("qa")}

    def invoker(member, prompt, cwd, timeout):
        seen_prompts.append(prompt)
        if "independent reviewer" in prompt:
            return _approve_ballot(member, phase="qa", criteria=qa_criteria)
        if "blind proposal" in prompt:
            return f"Verification proposal from {member}."
        return "Synthesized verification report."

    state = run_workflow(
        repo,
        _verify_only_config(),
        "Verify the app",
        state_root=tmp_path / "state",
        invoker=invoker,
    )
    assert state["status"] == "completed"
    stage = state["stages"][0]
    verification = stage["verification"]
    assert verification["ran"] is True
    assert verification["passed"] is True
    # Regression: LayerResult exposes `summary`, not `detail`.
    assert verification["layers"][0]["summary"]
    assert "detail" not in verification["layers"][0]
    # The deterministic verification evidence is fed to the agents.
    assert any("deterministic_verification" in p for p in seen_prompts)


def test_verify_stage_failed_gate_pauses_before_agents(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    _write_verify_setup(repo, breaking=True)
    calls: list[str] = []

    def invoker(member, prompt, cwd, timeout):
        calls.append(member)
        return _approve_ballot(member, phase="qa")

    state = run_workflow(
        repo,
        _verify_only_config(),
        "Verify the app",
        state_root=tmp_path / "state",
        invoker=invoker,
    )
    assert state["status"] == "paused"
    assert "verification failed" in state["reason"]
    assert state["provider_calls"] == 0
    assert calls == []
    assert state["stages"][0]["verification"]["passed"] is False


def test_release_stage_execution_completes(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    criteria = {c.id: "MET" for c in get_phase_rubric("release")}

    def invoker(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt:
            return json.dumps(
                {
                    "format": "superqode.quorum.ballot/1",
                    "member_id": member,
                    "phase": "release",
                    "round": 1,
                    "verdict": "APPROVE",
                    "criteria": criteria,
                    "blocking_issues": [],
                    "non_blocking_suggestions": [],
                    "confidence": 0.95,
                    "rationale": "Release gate satisfied.",
                }
            )
        if "blind proposal" in prompt:
            return f"Release proposal from {member}."
        return "Synthesized release decision."

    cfg = workflow_config_from_dict(
        {
            "max_rounds": 2,
            "max_provider_calls": 20,
            "stages": [
                _consensus_stage("release", "release", ["codex", "claude"], ["gemini", "grok"])
            ],
        }
    )
    state = run_workflow(
        repo, cfg, "Decide release readiness", state_root=tmp_path / "state", invoker=invoker
    )
    assert state["status"] == "completed"
    assert state["stages"][0]["phase"] == "release"
    assert state["stages"][0]["resolution"] == "consensus"


def test_accept_with_dissent_execution(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")

    def invoker(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt:
            return _request_changes_ballot(member)
        if "blind proposal" in prompt:
            return f"Proposal from {member}."
        return "Synthesized artifact."

    cfg = workflow_config_from_dict(
        {
            "max_rounds": 1,
            "max_provider_calls": 20,
            "on_exhaustion": "accept_with_dissent",
            "stages": [_consensus_stage("plan", "plan", ["codex", "claude"], ["gemini", "grok"])],
        }
    )
    state = run_workflow(repo, cfg, "Plan", state_root=tmp_path / "state", invoker=invoker)
    assert state["status"] == "completed_with_dissent"
    assert state["stages"][0]["resolution"] == "accept_with_dissent"
    assert state["stages"][0]["unresolved_dissent"] is True
    assert state["had_dissent"] is True


def test_advisory_findings_do_not_label_run_as_dissent(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")

    def invoker(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt:
            return _approve_ballot(
                member,
                issues=[{"severity": "low", "location": "app.py:1", "rationale": "nit"}],
            )
        return "A solid plan."

    state = run_workflow(
        repo, _plan_config(), "Plan", state_root=tmp_path / "state", invoker=invoker
    )
    assert state["status"] == "completed"
    assert state["had_dissent"] is False
    # Advisory findings are still recorded for provenance.
    assert state["stages"][0]["findings"]


def test_cancel_pauses_then_durable_resume_completes(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    cfg = workflow_config_from_dict(
        {
            "max_rounds": 2,
            "max_provider_calls": 40,
            "stages": [
                _consensus_stage(
                    "plan", "plan", ["codex"], ["gemini", "grok"], mode="producer_first"
                ),
                _consensus_stage(
                    "verify", "qa", ["codex"], ["gemini", "grok"], mode="producer_first"
                ),
            ],
        }
    )
    cancel_ev = threading.Event()
    plan_calls_first: list[str] = []

    def cancelling_invoker(member, prompt, cwd, timeout):
        if "stage 'plan'" in prompt:
            plan_calls_first.append(prompt)
        if "stage 'verify'" in prompt and "independent reviewer" in prompt:
            cancel_ev.set()
            return _request_changes_ballot(member)
        if "independent reviewer" in prompt:
            return _approve_ballot(member, criteria=_PLAN_CRITERIA)
        return "Artifact text."

    first = run_workflow(
        repo,
        cfg,
        "Plan then verify",
        state_root=tmp_path / "state",
        invoker=cancelling_invoker,
        cancel_event=cancel_ev,
    )
    assert first["status"] == "paused"
    assert first["stages"][0]["status"] == "completed"  # plan finished
    run_id = first["run_id"]
    plan_calls_before = len(plan_calls_first)

    plan_calls_second: list[str] = []

    def approving_invoker(member, prompt, cwd, timeout):
        if "stage 'plan'" in prompt:
            plan_calls_second.append(prompt)
        if "independent reviewer" in prompt:
            if "stage 'verify'" in prompt:
                return _approve_ballot(member, phase="qa", criteria=_QA_CRITERIA)
            return _approve_ballot(member, criteria=_PLAN_CRITERIA)
        return "Artifact text."

    resumed = run_workflow(
        repo,
        cfg,
        "Plan then verify",
        state_root=tmp_path / "state",
        invoker=approving_invoker,
        run_id=run_id,
        resume=True,
    )
    assert resumed["status"] == "completed"
    assert resumed["resume_count"] == 1
    assert plan_calls_second == []  # completed plan stage was not re-executed
    assert len(plan_calls_first) == plan_calls_before
    assert resumed["provider_calls"] >= first["provider_calls"]
    assert [s["id"] for s in resumed["stages"]] == ["plan", "verify"]


def test_resume_rejects_changed_task_or_config(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    cfg = _plan_config(max_rounds=1)

    def invoker(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt:
            return _request_changes_ballot(member)
        return "Artifact."

    paused = run_workflow(
        repo, cfg, "Original task", state_root=tmp_path / "state", invoker=invoker
    )
    assert paused["status"] == "paused"
    with pytest.raises(ValueError, match="task changed"):
        run_workflow(
            repo,
            cfg,
            "Different task",
            state_root=tmp_path / "state",
            invoker=invoker,
            run_id=paused["run_id"],
            resume=True,
        )
    with pytest.raises(ValueError, match="config changed"):
        run_workflow(
            repo,
            _plan_config(max_rounds=2),
            "Original task",
            state_root=tmp_path / "state",
            invoker=invoker,
            run_id=paused["run_id"],
            resume=True,
        )


def _build_only_config(**overrides) -> WorkflowConfig:
    base = dict(max_rounds=3, max_provider_calls=30)
    base.update(overrides)
    return workflow_config_from_dict(
        {"stages": [_build_stage(["codex"], ["claude", "gemini"])], **base}
    )


def test_build_isolation_live_tree_untouched_until_guarded_apply(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    writer_cwds: list[Path] = []
    live_during_review: list[str] = []

    def writer(member, prompt, cwd, timeout):
        writer_cwds.append(Path(cwd))
        (Path(cwd) / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        return "fixed addition"

    def reviewer(member, prompt, cwd, timeout):
        live_during_review.append((repo / "app.py").read_text(encoding="utf-8"))
        return _approve_ballot(member, phase="build", criteria=_BUILD_CRITERIA)

    state = run_workflow(
        repo,
        _build_only_config(),
        "Fix addition",
        state_root=tmp_path / "state",
        invoker=reviewer,
        writer_invoker=writer,
    )
    assert state["status"] == "completed"
    # Builder only ever wrote inside the isolated worktree, never the live repo.
    assert all(cwd != repo for cwd in writer_cwds)
    assert all("a - b" in text for text in live_during_review)
    # A successful review leaves the live tree untouched until explicit apply.
    assert not state["applied"]
    state = apply_workflow(
        repo, state["run_id"], state["candidate_digest"], state_root=tmp_path / "state"
    )
    assert (repo / "app.py").read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"
    stage = state["stages"][0]
    assert stage["applied_paths"] == ["app.py"]
    assert "PROPOSED CHANGES" in stage["artifact"]
    assert "return a + b" in stage["artifact"]
    assert Path(stage["build_diff_path"]).exists()
    # Worktree is cleaned up after a successful apply.
    assert not Path(stage.get("worktree", tmp_path / "none")).exists()


def test_build_concurrent_user_edit_blocks_apply_without_clobbering(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")

    def writer(member, prompt, cwd, timeout):
        (Path(cwd) / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        return "fixed addition"

    def reviewer(member, prompt, cwd, timeout):
        # Simulate a human editing the live workspace while the build is in flight.
        (repo / "app.py").write_text(
            "def add(a, b):\n    return a - b  # human edit\n", encoding="utf-8"
        )
        return _approve_ballot(member, phase="build", criteria=_BUILD_CRITERIA)

    state = run_workflow(
        repo,
        _build_only_config(),
        "Fix addition",
        state_root=tmp_path / "state",
        invoker=reviewer,
        writer_invoker=writer,
    )
    assert state["status"] == "paused"
    assert "live workspace changed" in state["reason"]
    # The human edit is preserved; the candidate stays in the isolated worktree.
    assert "human edit" in (repo / "app.py").read_text(encoding="utf-8")
    worktree = Path(state["stages"][0]["worktree"])
    assert worktree.is_dir()
    assert "return a + b" in (worktree / "app.py").read_text(encoding="utf-8")


def test_build_pause_leaves_live_tree_untouched(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")

    def writer(member, prompt, cwd, timeout):
        (Path(cwd) / "app.py").write_text("def add(a, b):\n    return a * b\n", encoding="utf-8")
        return "attempted fix"

    def reviewer(member, prompt, cwd, timeout):
        return _request_changes_ballot(member)

    state = run_workflow(
        repo,
        _build_only_config(max_rounds=1),
        "Fix addition",
        state_root=tmp_path / "state",
        invoker=reviewer,
        writer_invoker=writer,
    )
    assert state["status"] == "paused"
    assert (repo / "app.py").read_text(encoding="utf-8") == "def add(a, b):\n    return a - b\n"
    assert Path(state["stages"][0]["worktree"]).is_dir()


def test_blocking_stagnation_despite_cosmetic_revisions(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    revision = {"n": 0}

    def invoker(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt:
            # Identical blocking finding every round (same id/location/severity/rationale).
            return _request_changes_ballot(member, rationale="Still wrong.")
        if "revise" in prompt.lower() or "feedback" in prompt.lower():
            revision["n"] += 1
            return f"Cosmetically different artifact revision {revision['n']}."
        return "Initial artifact."

    cfg = workflow_config_from_dict(
        {
            "max_rounds": 6,
            "max_provider_calls": 40,
            "stagnation_rounds": 1,
            "stages": [
                _consensus_stage(
                    "plan", "plan", ["codex"], ["gemini", "grok"], mode="producer_first"
                )
            ],
        }
    )
    state = run_workflow(repo, cfg, "Plan", state_root=tmp_path / "state", invoker=invoker)
    assert state["status"] == "paused"
    assert "stagnated" in state["reason"]
    # Stopped early (round 2) instead of burning all 6 rounds on cosmetic revisions.
    assert len(state["stages"][0]["rounds"]) == 2


def test_run_level_lease_excludes_other_writers(tmp_path: Path):
    from superqode.desktop_service.ownership import Lease, project_lease_path

    repo = _init_repo(tmp_path / "repo")
    state_root = tmp_path / "state"
    blocker = Lease(project_lease_path(state_root, repo))
    try:
        with pytest.raises(ValueError, match="still owns this workspace"):
            run_workflow(
                repo,
                _plan_config(),
                "Plan",
                state_root=state_root,
                invoker=lambda *a: _approve_ballot("x"),
            )
    finally:
        blocker.close()
    # Once the other writer releases, the workflow can acquire the lease and run.
    state = run_workflow(
        repo,
        _plan_config(),
        "Plan",
        state_root=state_root,
        invoker=lambda member, *a: _approve_ballot(member),
    )
    assert state["status"] == "completed"


def test_desktop_workflow_uses_engine_lease_namespace(tmp_path: Path):
    from superqode.desktop_service.ownership import Lease, project_lease_path
    from superqode.desktop_service.service import DesktopService

    svc = DesktopService(tmp_path / "desktop")
    try:
        repo = _init_repo(tmp_path / "repo")
        project = svc.open_project(str(repo))["id"]
        preview = svc.quorum.workflow_preview(
            {
                "project": project,
                "phases": ["plan"],
                "producers": ["codex"],
                "reviewers": ["claude", "gemini"],
            }
        )
        blocker = Lease(project_lease_path(svc.root, repo))
        try:
            with pytest.raises(ValueError, match="still owns this workspace"):
                svc.quorum.workflow_run(
                    {
                        "project": project,
                        "task": "Plan",
                        "run_id": "lease-test",
                        "config": preview["config"],
                    },
                    invoker=lambda *a: _approve_ballot("x"),
                    writer_invoker=lambda *a: "",
                )
        finally:
            blocker.close()
    finally:
        svc.close()


def test_cancellable_subprocess_terminates_in_flight():
    cancel_ev = threading.Event()
    timer = threading.Timer(0.3, cancel_ev.set)
    timer.start()
    started = time.monotonic()
    try:
        with pytest.raises(InvocationCancelled):
            _run_cli_process(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                cwd=Path.cwd(),
                env=dict(os.environ),
                timeout_s=30,
                cancel_event=cancel_ev,
                label="test",
            )
    finally:
        timer.cancel()
    assert time.monotonic() - started < 10  # interrupted, not run to the 30s timeout


def test_cancellable_subprocess_timeout_still_enforced():
    with pytest.raises(subprocess.TimeoutExpired) as timed_out:
        _run_cli_process(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            cwd=Path.cwd(),
            env=dict(os.environ),
            timeout_s=1,
            cancel_event=None,
            label="test",
        )
    assert "time.sleep" not in str(timed_out.value)


def test_resume_keeps_provider_call_budget(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    cfg = workflow_config_from_dict(
        {
            "max_rounds": 2,
            "max_provider_calls": 5,
            "stages": [
                _consensus_stage(
                    "plan", "plan", ["codex"], ["gemini", "grok"], mode="producer_first"
                ),
                _consensus_stage(
                    "verify", "qa", ["codex"], ["gemini", "grok"], mode="producer_first"
                ),
            ],
        }
    )
    cancel_ev = threading.Event()

    def first_invoker(member, prompt, cwd, timeout):
        if "stage 'verify'" in prompt and "independent reviewer" in prompt:
            cancel_ev.set()
            return _request_changes_ballot(member, rationale="pause")
        if "independent reviewer" in prompt:
            return _approve_ballot(member, criteria=_PLAN_CRITERIA)
        return "Artifact text."

    first = run_workflow(
        repo,
        cfg,
        "Plan then verify",
        state_root=tmp_path / "state",
        invoker=first_invoker,
        cancel_event=cancel_ev,
    )
    assert first["status"] == "paused"
    assert first["provider_calls"] == 5

    resumed_calls: list[str] = []

    def resumed_invoker(member, prompt, cwd, timeout):
        resumed_calls.append(member)
        return _approve_ballot(member, criteria=_QA_CRITERIA)

    resumed = run_workflow(
        repo,
        cfg,
        "Plan then verify",
        state_root=tmp_path / "state",
        invoker=resumed_invoker,
        run_id=first["run_id"],
        resume=True,
    )
    assert resumed["status"] == "paused"
    assert resumed["provider_calls"] == 5
    assert resumed_calls == []
    assert "budget exhausted" in resumed["reason"].lower()


def test_resume_recovers_interrupted_running_workflow(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    cfg = workflow_config_from_dict(
        {
            "max_rounds": 2,
            "max_provider_calls": 20,
            "stages": [
                _consensus_stage(
                    "plan", "plan", ["codex"], ["gemini", "grok"], mode="producer_first"
                ),
                _consensus_stage(
                    "verify", "qa", ["codex"], ["gemini", "grok"], mode="producer_first"
                ),
            ],
        }
    )

    def crashing_invoker(member, prompt, cwd, timeout):
        if "stage 'verify'" in prompt:
            raise KeyboardInterrupt("simulated engine loss")
        if "independent reviewer" in prompt:
            return _approve_ballot(member, criteria=_PLAN_CRITERIA)
        return "Artifact text."

    with pytest.raises(KeyboardInterrupt):
        run_workflow(
            repo,
            cfg,
            "Plan then verify",
            state_root=tmp_path / "state",
            invoker=crashing_invoker,
        )
    runs = list_workflow_runs(repo, state_root=tmp_path / "state")
    assert runs and runs[0]["status"] == "running"
    run_id = runs[0]["run_id"]
    plan_calls: list[str] = []

    def resuming_invoker(member, prompt, cwd, timeout):
        if "stage 'plan'" in prompt:
            plan_calls.append(prompt)
        if "independent reviewer" in prompt:
            if "stage 'verify'" in prompt:
                return _approve_ballot(member, phase="qa", criteria=_QA_CRITERIA)
            return _approve_ballot(member, criteria=_PLAN_CRITERIA)
        return "Artifact text."

    resumed = run_workflow(
        repo,
        cfg,
        "Plan then verify",
        state_root=tmp_path / "state",
        invoker=resuming_invoker,
        run_id=run_id,
        resume=True,
    )
    assert resumed["status"] == "completed"
    assert resumed["resume_count"] == 1
    assert plan_calls == []
    assert [s["id"] for s in resumed["stages"]] == ["plan", "verify"]


def test_build_apply_refuses_to_overwrite_preexisting_local_edits(tmp_path: Path):
    repo = _init_repo(tmp_path / "repo")
    live_wip = "def add(a, b):\n    return a * b  # local work in progress\n"
    (repo / "app.py").write_text(live_wip, encoding="utf-8")

    def writer(member, prompt, cwd, timeout):
        (Path(cwd) / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        return "implemented addition"

    def reviewer(member, prompt, cwd, timeout):
        return _approve_ballot(member, phase="build", criteria=_BUILD_CRITERIA)

    state = run_workflow(
        repo,
        _build_only_config(),
        "Fix addition",
        state_root=tmp_path / "state",
        invoker=reviewer,
        writer_invoker=writer,
    )
    assert state["status"] == "paused"
    assert "uncommitted changes" in state["reason"]
    assert state["stages"][0]["conflicting_paths"] == ["app.py"]
    assert (repo / "app.py").read_text(encoding="utf-8") == live_wip
    worktree = Path(state["stages"][0]["worktree"])
    assert "return a + b" in (worktree / "app.py").read_text(encoding="utf-8")
