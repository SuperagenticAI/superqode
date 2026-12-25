"""Local regression checks for automated review and explicit acceptance."""

import pytest
from superqode.gauge.runners import seal_tests
from superqode.quorum.workflow import apply_workflow
from test_quorum_workflow import _git
from test_quorum_workflow import _init_repo, _ballot, _write_verify_setup
from superqode.quorum.workflow import default_workflow_config, run_workflow
from superqode.quorum.rubric import get_phase_rubric


def approve(member, prompt, cwd, timeout):
    if "one participant in an automated" in prompt:
        return f"proposal from {member}"
    if "lead/synthesizer" in prompt:
        return "Consolidated recommendation"
    return _ballot()


def fix(member, prompt, cwd, timeout):
    (cwd / "app.py").write_text("def add(a, b):\n    return a + b\n")
    return "Repaired addition"


def reject():
    return _ballot(
        "REQUEST_CHANGES",
        [{"severity": "high", "location": "app.py:2", "rationale": "wrong operator"}],
    )


def test_automatic_round_trip_without_verify_config(tmp_path):
    root = _init_repo(tmp_path / "repo")
    prompts, reviews = [], []

    def write(member, prompt, cwd, timeout):
        prompts.append(prompt)
        if len(prompts) == 1:
            (cwd / "app.py").write_text("def add(a, b):\n    return a * b\n")
            return "Candidate 1"
        return fix(member, prompt, cwd, timeout)

    def read(member, prompt, cwd, timeout):
        if "one participant in an automated" in prompt or "lead/synthesizer" in prompt:
            return approve(member, prompt, cwd, timeout)
        reviews.append(member)
        if "return a * b" in (cwd / "app.py").read_text():
            return reject()
        return _ballot()

    run = run_workflow(
        root,
        default_workflow_config(),
        "Fix add",
        state_root=tmp_path / "state",
        invoker=read,
        writer_invoker=write,
    )
    print(
        "round trip",
        run["status"],
        run["provider_calls"],
        reviews,
        [(s["id"], s["status"], s.get("verification")) for s in run["stages"]],
    )
    assert run["status"] == "completed"
    assert len(prompts) == 2 and "wrong operator" in prompts[1]
    assert set(reviews) == {"antigravity"}
    assert not run["stages"][-1].get("verification")
    assert "return a - b" in (root / "app.py").read_text()


def test_failed_seal_cannot_apply_or_trigger_repairs(tmp_path):
    root = _init_repo(tmp_path / "repo")
    _write_verify_setup(root, breaking=True)
    writers = []

    def writer(member, *args):
        writers.append(member)
        return fix(member, *args)

    def run(**opts):
        return run_workflow(
            root,
            default_workflow_config(phases=["build", "verify"]),
            "Fix add",
            state_root=tmp_path / "state",
            invoker=approve,
            writer_invoker=writer,
            **opts,
        )

    result = run()
    assert result["status"] == "paused" and result["stages"][0]["status"] == "completed"
    assert result["stages"][1]["verification"]["passed"] is False
    assert "return a - b" in (root / "app.py").read_text()
    resumed = run(resume=True, run_id=result["run_id"])
    print("failed QA", result["reason"], "live tree changed, writers after resume", writers)
    assert resumed["status"] == "paused" and writers == ["codex"]


def test_chair_cannot_change_final_candidate_without_new_ballot(tmp_path):
    root = _init_repo(tmp_path / "repo")
    seen = []

    def writer(member, prompt, cwd, timeout):
        (cwd / "app.py").write_text(f"# edited by {member}\n")
        return member

    def review(member, prompt, cwd, timeout):
        seen.append((cwd / "app.py").read_text().strip())
        return reject()

    cfg = default_workflow_config(
        phases=["build"], max_rounds=1, on_exhaustion="chair_resolve", chair="grok"
    )
    result = run_workflow(
        root, cfg, "Fix add", state_root=tmp_path / "state", invoker=review, writer_invoker=writer
    )
    live = (root / "app.py").read_text().strip()
    print("chair", result["status"], "reviewed", seen, "applied", live)
    assert seen == ["# edited by codex"] and "return a - b" in live
    assert result["status"] == "paused" and not result["can_apply"]


def test_release_alone_without_test_evidence(tmp_path):
    root = _init_repo(tmp_path / "repo")

    def read(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt:
            return _ballot(criteria={item.id: "MET" for item in get_phase_rubric("release")})
        return approve(member, prompt, cwd, timeout)

    cfg = default_workflow_config(phases=["release"], reviewers=["antigravity", "grok"])
    result = run_workflow(
        root, cfg, "Assess readiness", state_root=tmp_path / "state", invoker=read
    )
    print("release alone", result["status"], result["reason"])
    assert result["status"] == "completed"
    assert not result["verified"] and not result["release_ready"]


def test_build_review_context(tmp_path):
    root = _init_repo(tmp_path / "repo")
    prompts = []
    goal, plan = "SPEC_913: Fix addition", "PLAN_511: change only the return expression"

    def read(member, prompt, cwd, timeout):
        if "lead/synthesizer" in prompt:
            return plan
        if "CANDIDATE DIFF TO REVIEW" in prompt:
            prompts.append(prompt)
        return approve(member, prompt, cwd, timeout)

    def writer(member, prompt, cwd, timeout):
        assert goal in prompt and plan in prompt
        return fix(member, prompt, cwd, timeout)

    result = run_workflow(
        root,
        default_workflow_config(phases=["plan", "build"]),
        goal,
        state_root=tmp_path / "state",
        invoker=read,
        writer_invoker=writer,
    )
    assert result["status"] == "completed" and len(prompts) == 1
    print("build review received task?", goal in prompts[0], "received plan?", plan in prompts[0])
    assert goal in prompts[0] and plan in prompts[0]


def test_three_participants_full_path_without_checks(tmp_path):
    root = _init_repo(tmp_path / "repo")

    def read(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt or "CANDIDATE DIFF TO REVIEW" in prompt:
            return _ballot(
                criteria={
                    c.id: "MET"
                    for phase in ["plan", "build", "qa", "release"]
                    for c in get_phase_rubric(phase)
                }
            )
        return approve(member, prompt, cwd, timeout)

    cfg = default_workflow_config(
        phases=["plan", "build", "verify", "release"], reviewers=["antigravity", "grok"]
    )
    result = run_workflow(
        root, cfg, "Fix addition", state_root=tmp_path / "state", invoker=read, writer_invoker=fix
    )
    print("full path", result["status"], result["provider_calls"], result["reason"])
    assert result["status"] == "completed" and result["provider_calls"] == 21
    assert all(not stage.get("verification") for stage in result["stages"])

    assert not result["release_ready"] and not result["can_apply"]


@pytest.mark.parametrize("tamper", ["", "source", "candidate", "manifest", "record", "index"])
def test_failed_qa_repairs_then_rechecks_and_applies_once(tmp_path, tamper):
    root = _init_repo(tmp_path / "repo")
    _write_verify_setup(root, breaking=True)
    (root / "adapter.py").write_text(
        "import os,json\nfrom pathlib import Path\nfrom app import add\n"
        "Path(os.environ['SUPERGAUGE_RESULT_PATH']).write_text(json.dumps(dict("
        "format='supergauge.layer-result/1', layer='contract', contracts_verified=1,"
        "breaking_changes=int(add(4,3)!=7))))\n"
    )
    seal_tests(root, ["adapter.py"], actor="pytest")
    _git(root, "add", "adapter.py")
    _git(root, "commit", "-m", "independent contract")
    attempts = []

    def write(member, prompt, cwd, timeout):
        attempts.append(prompt)
        if len(attempts) == 1:
            (cwd / "app.py").write_text("def add(a,b): return a*b\n")
            return "initial attempt"
        return fix(member, prompt, cwd, timeout)

    state = tmp_path / "state"
    result = run_workflow(
        root,
        default_workflow_config(phases=["build", "verify"]),
        "Fix add",
        state_root=state,
        invoker=approve,
        writer_invoker=write,
    )
    assert len(attempts) == 2, result["stages"][-1].get("verification")
    assert "SuperGauge" in attempts[-1] and result["verified"] and result["can_apply"]
    assert len(result["repair_history"]) == 1
    assert "a - b" in (root / "app.py").read_text()

    def apply():
        return apply_workflow(root, result["run_id"], result["candidate_digest"], state_root=state)

    if tamper in {"manifest", "record"}:
        from pathlib import Path
        from superqode.quorum.workflow import list_workflow_runs, load_workflow_run

        record = Path(result["stages"][1]["verification"]["record_path"])
        if tamper == "manifest":
            record.with_name("evidence-manifest.json").write_text("{}")
        else:
            record.unlink()
        receipt = load_workflow_run(root, result["run_id"], state_root=state)
        assert receipt["evidence_stale"] and not receipt["verified"]
        assert not list_workflow_runs(root, state_root=state)[0]["can_apply"]
    elif tamper == "index":
        _git(root, "rm", "--cached", "app.py")
    elif tamper:
        from pathlib import Path

        path = root if tamper == "source" else Path(result["stages"][0]["worktree"])
        (path / "app.py").write_text("manual edit")
    else:
        assert apply()["applied"]
        assert "a + b" in (root / "app.py").read_text()
    with pytest.raises(ValueError):
        apply()


def test_release_objection_triggers_build_review_again(tmp_path):
    root = _init_repo(tmp_path / "repo")
    attempts = []
    reviews = []

    def writer(member, prompt, cwd, timeout):
        attempts.append(prompt)
        (cwd / "app.py").write_text(
            "def add(a,b): return a+b\n" + "# fixed\n" * (len(attempts) - 1)
        )
        return "fixed"

    def read(member, prompt, cwd, timeout):
        if "independent reviewer" in prompt or "CANDIDATE DIFF TO REVIEW" in prompt:
            if "CANDIDATE DIFF TO REVIEW" in prompt:
                reviews.append(member)
            if "(phase: release)" in prompt and len(attempts) == 1:
                return reject()
            return _ballot(
                criteria={
                    c.id: "MET"
                    for phase in ["build", "qa", "release"]
                    for c in get_phase_rubric(phase)
                }
            )
        return approve(member, prompt, cwd, timeout)

    cfg = default_workflow_config(phases=["build", "release"], reviewers=["antigravity", "grok"])
    result = run_workflow(
        root,
        cfg,
        "Fix addition",
        state_root=tmp_path / "state",
        invoker=read,
        writer_invoker=writer,
    )
    assert len(attempts) == 2 and "wrong operator" in attempts[1]
    assert len(reviews) == 4 and result["reviewed"] and not result["release_ready"]
    assert result["finding_history"][1]["findings"]


def test_writer_exception_cannot_be_silently_replayed(tmp_path):
    root = _init_repo(tmp_path / "repo")

    def interrupted(member, prompt, cwd, timeout):
        (cwd / "app.py").write_text("interrupted")
        raise RuntimeError("connection dropped")

    cfg = default_workflow_config(phases=["build"])
    state = tmp_path / "state"
    result = run_workflow(
        root, cfg, "Fix", state_root=state, invoker=approve, writer_invoker=interrupted
    )
    assert result["writer_pending"] and result["provider_calls"] == 1
    with pytest.raises(ValueError, match="interrupted"):
        run_workflow(
            root,
            cfg,
            "Fix",
            state_root=state,
            invoker=approve,
            writer_invoker=interrupted,
            resume=True,
            run_id=result["run_id"],
        )


@pytest.mark.parametrize("concurrent_edit", [False, True])
def test_apply_rolls_back_a_partial_failure(tmp_path, monkeypatch, concurrent_edit):
    from superqode.quorum import workflow

    root = _init_repo(tmp_path / "repo")

    def writer(member, prompt, cwd, timeout):
        (cwd / "second.py").write_text("# example\n")
        return fix(member, prompt, cwd, timeout)

    state = tmp_path / "state"
    result = run_workflow(
        root,
        default_workflow_config(phases=["build"]),
        "Fix",
        state_root=state,
        invoker=approve,
        writer_invoker=writer,
    )
    original = workflow.os.replace

    def fail_second(src, dest):
        if dest == root / "second.py":
            if concurrent_edit:
                (root / "app.py").write_text("# saved by editor\n")
            raise OSError("simulated IO failure")
        return original(src, dest)

    monkeypatch.setattr(workflow.os, "replace", fail_second)
    with pytest.raises(OSError, match="simulated"):
        apply_workflow(root, result["run_id"], result["candidate_digest"], state_root=state)
    if concurrent_edit:
        assert (root / "app.py").read_text() == "# saved by editor\n"
        saved = workflow.load_workflow_run(root, result["run_id"], state_root=state)
        assert saved["apply_pending"] and not saved["can_apply"]
    else:
        assert "a - b" in (root / "app.py").read_text()
    assert not (root / "second.py").exists()


def test_nondefault_build_base_is_pinned(tmp_path):
    root = _init_repo(tmp_path / "repo")
    (root / "another.txt").write_text("new")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "second")
    state = tmp_path / "state"
    cfg = default_workflow_config(phases=["build"], base_ref="HEAD~1")
    result = run_workflow(root, cfg, "Fix", state_root=state, invoker=approve, writer_invoker=fix)
    assert result["can_apply"]
    assert apply_workflow(root, result["run_id"], result["candidate_digest"], state_root=state)[
        "applied"
    ]
    assert (root / "another.txt").read_text() == "new"


@pytest.mark.parametrize("tamper", [False, True])
def test_resume_pending_review_does_not_repeat_the_writer(tmp_path, tamper):
    root = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    cfg = default_workflow_config(phases=["build"])
    writes = []

    def writer(member, prompt, cwd, timeout):
        writes.append(cwd)
        return fix(member, prompt, cwd, timeout)

    def offline(*args):
        raise RuntimeError("Reviewer unavailable")

    progress = []
    result = run_workflow(
        root,
        cfg,
        "Fix",
        state_root=state,
        invoker=offline,
        writer_invoker=writer,
        progress=progress.append,
    )
    assert all(item["run_id"] == result["run_id"] for item in progress)
    assert any(item["step"] == "build_review" and item["provider_calls"] == 2 for item in progress)
    assert result["status"] == "paused" and result["awaiting_review"]["digest"]
    if tamper:
        (writes[0] / "app.py").write_text("changed")
    resumed = run_workflow(
        root,
        cfg,
        "Fix",
        state_root=state,
        invoker=approve,
        writer_invoker=writer,
        resume=True,
        run_id=result["run_id"],
    )
    assert len(writes) == 1
    if tamper:
        assert resumed["status"] == "paused" and not resumed["can_apply"]
        assert resumed["provider_calls"] == 2
    else:
        assert resumed["can_apply"] and not resumed["awaiting_review"]
        assert resumed["provider_calls"] == 3
        assert resumed["previous_attempts"][0]["status"] == "paused"


def test_preflight_catches_bad_checks_before_vendor_calls(tmp_path):
    from superqode.quorum.workflow import require_runnable, workflow_preflight

    root = _init_repo(tmp_path / "repo")
    cfg = default_workflow_config(
        phases=["build", "verify", "release"], reviewers=["claude", "grok"]
    )
    with pytest.raises(ValueError, match="Release needs"):
        require_runnable(workflow_preflight(root, cfg))
    _write_verify_setup(root, breaking=False)
    (root / ".superqode/verify.yaml").write_text("contract: [")
    with pytest.raises(ValueError, match="SuperGauge configuration"):
        require_runnable(workflow_preflight(root, cfg))


def test_cross_stage_writer_cannot_approve_own_work():
    from superqode.quorum.workflow import normalize_workflow_config

    cfg = default_workflow_config(phases=["build", "verify"])
    cfg.stages[1].producers = ["grok"]
    cfg.stages[1].reviewers = ["codex"]
    with pytest.raises(ValueError, match="build writer"):
        normalize_workflow_config(cfg)
    cfg.stages[1].reviewers = ["claude"]
    cfg.stages.reverse()
    with pytest.raises(ValueError, match="Stage order"):
        normalize_workflow_config(cfg)


def test_changed_sealed_driver_never_executes(tmp_path):
    root = _init_repo(tmp_path / "repo")
    _write_verify_setup(root, breaking=False)
    seal_tests(root, ["adapter.py"], actor="pytest")
    _git(root, "add", "adapter.py")
    _git(root, "commit", "-m", "contracts")
    marker = tmp_path / "driver-started"

    def writer(member, prompt, cwd, timeout):
        (cwd / "adapter.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()")
        return fix(member, prompt, cwd, timeout)

    result = run_workflow(
        root,
        default_workflow_config(phases=["build", "verify"]),
        "Fix",
        state_root=tmp_path / "state",
        invoker=approve,
        writer_invoker=writer,
    )
    assert result["status"] == "paused" and not marker.exists()
    assert not result["stages"][-1]["verification"]["ran"]


def test_cli_full_task_through_native_process_boundary(tmp_path, monkeypatch):
    """Exercise actual CLI adapters, bounded re-review, QA, release and explicit Apply offline."""
    import json
    import os
    import sys
    from click.testing import CliRunner
    from superqode.commands.quorum import quorum

    root = _init_repo(tmp_path / "repo")
    _write_verify_setup(root, breaking=False)
    (root / "adapter.py").write_text(
        "import os,json\nfrom pathlib import Path\nfrom app import add\n"
        "Path(os.environ['SUPERGAUGE_RESULT_PATH']).write_text(json.dumps(dict("
        "format='supergauge.layer-result/1',layer='contract',contracts_verified=1,"
        "breaking_changes=int(add(4,3)!=7))))\n"
    )
    seal_tests(root, ["adapter.py"], actor="pytest")
    _git(root, "add", "adapter.py")
    _git(root, "commit", "-m", "test contract")
    tools = tmp_path / "bin"
    tools.mkdir()
    criteria = {
        c.id: "MET" for phase in ["plan", "build", "qa", "release"] for c in get_phase_rubric(phase)
    }
    for name in ["codex", "grok", "claude"]:
        tool = tools / name
        tool.write_text(
            f"#!{sys.executable}\n"
            + f"approval={_ballot(criteria=criteria)!r}\nrejection={reject()!r}\n"
            + r"""
from pathlib import Path
import sys
prompt = max(sys.argv[1:], key=len)
if 'workspace-write' in sys.argv:
    answer = 'a + b' if 'wrong operator' in prompt else 'a * b'
    Path('app.py').write_text(f'def add(a,b): return {answer}\n')
    print('Edited app.py')
elif 'CANDIDATE DIFF TO REVIEW' in prompt:
    assert 'A1' in prompt
    print(rejection if 'return a * b' in prompt else approval)
elif 'independent reviewer in automated' in prompt:
    if '(phase: release)' in prompt:
        assert 'proof_digest' in prompt and 'candidate_digest' in prompt
    print(approval)
else:
    print('A1: addition must return the sum.')
"""
        )
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    monkeypatch.chdir(root)
    runner = CliRunner()

    def workflow(*args):
        result = runner.invoke(quorum, ["workflow", *args])
        assert result.exit_code == 0, (result.output[-1400:], result.exception)
        return result.output

    workflow("init", "--reviewers", "grok,claude", "--include-release")
    info = json.loads(workflow("preview", "--json"))
    assert not info["blockers"] and info["minimum_calls"] == 21
    receipt = json.loads(workflow("run", "--task", "Fix addition", "--strict", "--json"))
    assert receipt["release_ready"] and receipt["verified"] and receipt["can_apply"]
    assert receipt["provider_calls"] == 24
    assert {item["member_id"] for item in receipt["finding_ledger"]} == {"grok", "claude"}
    for issue in receipt["finding_ledger"]:
        assert issue["status"] == "cleared"
        assert [event["action"] for event in issue["events"]] == ["raised", "approved"]
    assert "a - b" in (root / "app.py").read_text()
    run_id = receipt["run_id"]
    assert json.loads(workflow("status", run_id))["reviewed"]
    workflow("apply", run_id, "--candidate", receipt["candidate_digest"])
    assert "a + b" in (root / "app.py").read_text()
    assert json.loads(workflow("status", run_id))["applied"]


def test_unconfirmed_apply_is_never_replayed(tmp_path, monkeypatch):
    from superqode.quorum import workflow

    root = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    result = run_workflow(
        root,
        default_workflow_config(phases=["build"]),
        "Fix",
        state_root=state,
        invoker=approve,
        writer_invoker=fix,
    )
    save = workflow._persist_workflow_state

    def interrupt(directory, payload):
        if payload.get("applied"):
            raise OSError("lost final receipt")
        return save(directory, payload)

    monkeypatch.setattr(workflow, "_persist_workflow_state", interrupt)
    args = (root, result["run_id"], result["candidate_digest"])
    with pytest.raises(OSError, match="lost final receipt"):
        apply_workflow(*args, state_root=state)
    assert "a + b" in (root / "app.py").read_text()
    status = workflow.load_workflow_run(root, result["run_id"], state_root=state)
    assert status["apply_pending"] and not status["can_apply"]
    with pytest.raises(ValueError, match="no approved candidate"):
        apply_workflow(*args, state_root=state)


@pytest.mark.parametrize("serial", [True, False])
def test_blind_seats_follow_concurrency_policy_without_sharing_a_checkout(tmp_path, serial):
    import threading

    root = _init_repo(tmp_path / "repo")
    ready = threading.Barrier(2, timeout=5)
    calls = []
    workspaces = set()

    def reader(member, prompt, cwd, timeout):
        if "one participant in an automated" in prompt:
            workspaces.add(cwd)
            calls.append(member)
            if not serial:
                ready.wait()
        return approve(member, prompt, cwd, timeout)

    cfg = default_workflow_config(phases=["plan"], serial_reviewers=serial)
    result = run_workflow(
        root, cfg, "Design", state_root=tmp_path / "state", invoker=reader, writer_invoker=fix
    )
    assert result["reviewed"] and result["provider_calls"] == 4 and len(workspaces) == 2
    if serial:
        assert calls == ["codex", "antigravity"]
    assert [proposal["member"] for proposal in result["stages"][0]["proposals"]] == [
        "codex",
        "antigravity",
    ]
