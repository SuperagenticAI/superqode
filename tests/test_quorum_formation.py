import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from superqode.commands.quorum import quorum
from superqode.desktop_service.quorum_service import QuorumDesktopService
from superqode.quorum import adapters
from superqode.quorum.formation import form_team
from superqode.quorum.workflow import default_workflow_config, run_workflow, workflow_preflight
from test_quorum_workflow import _init_repo, _ballot


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = _init_repo(tmp_path / "repo")
    monkeypatch.chdir(root)
    monkeypatch.setattr(
        adapters,
        "verify_subscription_route",
        lambda member: adapters.RouteVerification(
            member, True, "available", read_only_enforced=True
        ),
    )
    monkeypatch.setattr(
        adapters, "invoke_native_cli", lambda *a, **k: pytest.fail("Unexpected agent")
    )
    return root


def test_manual_default_and_auto_parity(repo):
    runner = CliRunner()
    args = ["preview", "--goal", "Test", "--json"]
    missing = runner.invoke(quorum, args)
    assert missing.exit_code == 1 and "workflow init" in missing.output
    assert runner.invoke(quorum, ["workflow", "init"]).exit_code == 0
    saved = runner.invoke(quorum, args)
    assert json.loads(saved.output)["team"]["selection"] == "manual"
    pool = ["codex", "grok", "claude"]
    result = runner.invoke(quorum, args + ["--team", "auto", "--allow", ",".join(pool)])
    assert result.exit_code == 0, result.output
    info = json.loads(result.output)
    service = QuorumDesktopService(SimpleNamespace(project=lambda _: repo))
    team = service.handle(
        "workflow.form",
        dict(project="x", task="Test", allowed=pool, phases=["plan", "build", "verify"]),
    )
    assert team == info["team"]
    assert team["builder"] == "codex" and len(team["reviewers"]) == 2
    preview = service.handle("workflow.preview", dict(project="x", challenge=True, **team))
    assert preview["config"] == info["config"]
    assert preview["minimum_calls"] == info["minimum_calls"]


def test_recursive_planner_cannot_expand_scope(repo):
    replies = iter(
        [{"consult": True}, {"builder": "grok"}, {"builder": "codex", "reviewers": ["grok"]}]
    )

    def invoke(member, prompt, cwd, timeout_s):
        assert member == "codex" and not list(cwd.iterdir())
        return json.dumps(next(replies))

    team = form_team(repo, "test", ["plan"], ["codex", "grok"], planner="codex", invoke=invoke)
    assert team["planner_calls"] == 3
    for invalid in ["unknown", "codex"]:
        with pytest.raises(ValueError, match="ineligible"):
            form_team(
                repo,
                "test",
                ["plan"],
                ["codex", "grok"],
                planner="codex",
                invoke=lambda *a, **k: json.dumps(dict(builder="codex", reviewers=[invalid])),
            )
    with pytest.raises(ValueError, match="two reviewers"):
        form_team(repo, "test", ["release"], ["codex", "grok"])


def _plan_grade(verdict="APPROVE", summary="counterexample", label="MET"):
    from superqode.quorum.rubric import get_phase_rubric

    return _ballot(verdict, criteria={c.id: label for c in get_phase_rubric("plan")}).replace(
        "reviewed", summary
    )


def test_challenge_follows_sealed_proposals(repo, tmp_path):
    calls = []

    def read(member, prompt, cwd, timeout):
        calls.append(member)
        if len(calls) <= 2:
            assert "sealed-" not in prompt
            return "sealed-" + member
        if len(calls) <= 4:
            assert "sealed-" in prompt and "sealed-" + member not in prompt
            assert "counterexample-secret" not in prompt
            return _plan_grade(summary="counterexample-secret")
        if len(calls) == 5:
            assert prompt.count("counterexample") == 2
            return "approved plan"
        assert "approved plan" in prompt and prompt.count("counterexample-secret") == 2
        return _plan_grade()

    config = default_workflow_config(phases=["plan"], challenge=True)
    run = run_workflow(repo, config, "test", state_root=tmp_path / "state", invoker=read)
    assert run["status"] == "completed", run
    assert len(calls) == workflow_preflight(repo, config)["minimum_calls"] == 7
    assert calls[-2:] == ["codex", "antigravity"]
    plan = run["stages"][0]
    assert all(p["member"] != p["peer_grade"]["member_id"] for p in plan["proposals"])
    assert plan["rounds"][0]["scoring"]["whole_review_approvals"] == 2


def test_checks_only_requires_proof_and_skips_extra_agent_round(repo, tmp_path):
    from superqode.gauge.runners import seal_tests
    from test_quorum_release import fix, approve
    from test_quorum_workflow import _write_verify_setup, _git

    cfg = default_workflow_config(phases=["build", "verify"], checks_only=True)
    assert workflow_preflight(repo, cfg)["blockers"]
    _write_verify_setup(repo, breaking=False)
    seal_tests(repo, ["adapter.py"], actor="pytest")
    _git(repo, "add", "adapter.py")
    _git(repo, "commit", "-m", "independent contract")
    assert workflow_preflight(repo, cfg)["minimum_calls"] == 2
    run = run_workflow(
        repo, cfg, "fix add", state_root=tmp_path / "state", invoker=approve, writer_invoker=fix
    )
    assert run["verified"] and run["reviewed"] and run["can_apply"], run["reason"]
    assert run["provider_calls"] == 2 and run["stages"][-1]["resolution"] == "checks"


def test_cli_run_no_provider_calls_outside_pinned_team(repo, monkeypatch, tmp_path):
    import importlib
    from test_quorum_release import fix, approve

    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    cli = importlib.import_module("superqode.commands.quorum")
    monkeypatch.setattr(
        cli,
        "run_workflow",
        lambda root, cfg, goal, **kw: run_workflow(
            root, cfg, goal, invoker=approve, writer_invoker=fix, **kw
        ),
    )
    runner = CliRunner()
    result = runner.invoke(
        quorum,
        ["run", "--team", "codex,grok", "--template", "build", "--goal", "fix add", "--json"],
    )
    assert result.exit_code == 0, (result.output, result.exception)
    state = json.loads(result.output)
    assert state["team"]["reviewers"] == ["grok"] and not state["applied"]
    status = runner.invoke(quorum, ["status", state["run_id"]])
    assert json.loads(status.output)["run_id"] == state["run_id"]
    assert "a - b" in (repo / "app.py").read_text()


def test_machine_caller_retries_and_watch(repo, monkeypatch, tmp_path):
    from test_quorum_release import approve, fix
    import importlib

    cli = importlib.import_module("superqode.commands.quorum")
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    called = []

    def start(root, cfg, goal, **kw):
        called.append(goal)
        return run_workflow(root, cfg, goal, invoker=approve, writer_invoker=fix, **kw)

    monkeypatch.setattr(cli, "run_workflow", start)
    args = [
        "run",
        "--team",
        "auto",
        "--allow",
        "codex,grok",
        "--template",
        "build",
        "--json",
        "--no-input",
        "--request-id",
        "local-42",
        "--goal",
        "fix add",
    ]
    runner = CliRunner()
    first = runner.invoke(quorum, args)
    assert first.exit_code == 0, (first.output, first.exception)
    repeat = runner.invoke(quorum, args)
    run_id = json.loads(first.output)["run_id"]
    assert json.loads(repeat.output)["run_id"] == run_id
    conflict = runner.invoke(quorum, [*args[:-1], "different goal"])
    assert conflict.exit_code == 1 and "different inputs" in conflict.output
    watch = runner.invoke(quorum, ["watch", run_id, "--jsonl"])
    assert json.loads(watch.output)["status"] == "completed"
    assert called == ["fix add"]


def test_detect_json_stays_local(repo, monkeypatch):
    import importlib

    cli = importlib.import_module("superqode.commands.quorum")
    monkeypatch.setattr(
        cli, "detect_native_clis", lambda: [SimpleNamespace(member_id="codex", family="openai")]
    )
    result = CliRunner().invoke(quorum, ["detect", "--json"])
    assert result.exit_code == 0
    first = json.loads(result.output)["agents"][0]
    assert first["id"] == "codex" and first["builder"] and first["planner"]


def test_model_planner_must_be_explicit_and_allowed(repo, monkeypatch):
    args = ["--team", "auto", "--allow", "codex,grok", "--goal", "Plan a migration", "--json"]
    runner = CliRunner()
    assert runner.invoke(quorum, ["preview", *args, "--planner", "recursive"]).exit_code != 0
    assert runner.invoke(quorum, ["form", *args, "--planner", "claude"]).exit_code != 0
    calls = []

    def respond(member, prompt, cwd, timeout_s):
        calls.append(member)
        return json.dumps(
            {"builder": "grok", "reviewers": ["codex"], "reason": "Review migration safety"}
        )

    monkeypatch.setattr(adapters, "invoke_native_cli", respond)
    result = runner.invoke(quorum, ["form", *args, "--planner", "recursive"])
    assert result.exit_code == 0, result.output
    assert calls == ["codex"] and json.loads(result.output)["team"]["builder"] == "grok"


def test_paused_task_returns_one_json_document(repo, monkeypatch, tmp_path):
    import importlib
    from test_quorum_release import fix

    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    cli = importlib.import_module("superqode.commands.quorum")

    def exhausted(*args, **kwargs):
        raise RuntimeError("Grok subscription usage is exhausted. Try again in 1 day.")

    monkeypatch.setattr(
        cli,
        "run_workflow",
        lambda root, cfg, goal, **kw: run_workflow(
            root, cfg, goal, invoker=exhausted, writer_invoker=fix, **kw
        ),
    )
    result = CliRunner().invoke(
        quorum,
        ["run", "--team", "codex,grok", "--template", "build", "--goal", "fix add", "--json"],
    )
    assert result.exit_code == 1
    state = json.loads(result.output)
    assert state["status"] == "paused"
    assert "Try again in 1 day" in state["reason"]


@pytest.mark.parametrize(
    "failure",
    [
        "missing-grade",
        "lead-veto",
        "peer-veto",
        "pending",
        "malformed",
        "chair",
        "mandatory",
        "threshold",
    ],
)
def test_mutual_plan_cannot_advance_without_both_votes(repo, tmp_path, failure):
    def read(member, prompt, cwd, timeout):
        if "participant in" in prompt:
            return "draft"
        if "anonymous peer proposal" in prompt:
            return _ballot() if failure == "missing-grade" else _plan_grade()
        if "lead/synthesizer" in prompt:
            return "shared plan"
        if "designated Quorum chair" in prompt:
            pytest.fail("A chair cannot override a mutual plan")
        if failure in {"mandatory", "threshold"}:
            vote = json.loads(_plan_grade())
            if failure == "mandatory" and member == "codex":
                vote["criteria"]["verification"] = "CONCERN"
            if failure == "threshold":
                vote["criteria"].update(risk_mitigation="CONCERN", requirements_coverage="CONCERN")
            return json.dumps(vote)
        if failure == "malformed":
            return "ok"
        if failure == "pending":
            return _plan_grade(label="PENDING")
        if (member == "codex") == (failure == "lead-veto"):
            return _plan_grade("REQUEST_CHANGES")
        return _plan_grade()

    config = default_workflow_config(
        phases=["plan", "build"],
        challenge=True,
        max_rounds=1,
        on_exhaustion="chair_resolve" if failure == "chair" else "accept_with_dissent",
        chair="codex" if failure == "chair" else "",
    )
    run = run_workflow(
        repo,
        config,
        "test",
        state_root=tmp_path / "state",
        invoker=read,
        writer_invoker=lambda *args: pytest.fail("Build ran before agreement"),
    )
    assert run["status"] == "paused" and len(run["stages"]) == 1
    assert not run["can_apply"]


def test_mutual_revision_needs_two_fresh_votes(repo, tmp_path):
    from test_quorum_release import fix

    votes = []

    def read(member, prompt, cwd, timeout):
        if "participant in" in prompt:
            return "draft"
        if "anonymous peer proposal" in prompt:
            return _plan_grade("REQUEST_CHANGES", "missing test")
        if "lead/synthesizer" in prompt:
            assert "missing test" in prompt
            return "old plan"
        if "lead/author" in prompt:
            assert "fix scope" in prompt
            return "updated plan"
        if "Vote independently" in prompt:
            votes.append(member)
            if "old plan" in prompt and member == "codex":
                return _plan_grade("REQUEST_CHANGES", "fix scope")
            return _plan_grade()
        assert member == "antigravity"
        return _ballot()

    def write(*args):
        assert votes == ["codex", "antigravity"] * 2
        assert "updated plan" in args[1]
        return fix(*args)

    config = default_workflow_config(phases=["plan", "build"], challenge=True, max_rounds=2)
    run = run_workflow(
        repo, config, "fix add", state_root=tmp_path / "state", invoker=read, writer_invoker=write
    )
    assert run["status"] == "completed", run["reason"]
    rounds = run["stages"][0]["rounds"]
    assert [r["plan"] for r in rounds] == ["old plan", "updated plan"]
    assert rounds[0]["artifact_digest"] != rounds[1]["artifact_digest"]
    for rnd in rounds:
        assert len(rnd["ballots"]) == 2
        assert {b["artifact_digest"] for b in rnd["ballots"]} == {rnd["artifact_digest"]}
    from superqode.quorum.workflow import _votes_match

    assert _votes_match(run["stages"][0])
    rounds[-1]["ballots"][0]["artifact_digest"] = rounds[0]["artifact_digest"]
    assert not _votes_match(run["stages"][0])


def test_desktop_and_cli_pair_gate(repo, tmp_path, monkeypatch):
    import importlib

    service = QuorumDesktopService(
        SimpleNamespace(root=tmp_path / "desktop", project=lambda _: repo)
    )
    params = dict(
        project="fixture",
        phases=["plan"],
        builder="codex",
        reviewers=["antigravity"],
        challenge=True,
    )
    preview = service.handle("workflow.preview", params)
    runner = CliRunner()
    args = ["--team", "codex,antigravity", "--template", "plan", "--goal", "demo"]
    cli_preview = json.loads(runner.invoke(quorum, ["preview", *args, "--json"]).output)
    assert cli_preview["plan_voters"] == preview["plan_voters"] == ["codex", "antigravity"]
    assert cli_preview["minimum_calls"] == preview["minimum_calls"] == 7
    assert runner.invoke(quorum, ["workflow", "init"]).exit_code == 0
    saved = json.loads(runner.invoke(quorum, ["workflow", "preview", "--json"]).output)
    assert saved["plan_voters"] == preview["plan_voters"]
    assert saved["minimum_calls"] == 13

    def read(member, prompt, cwd, timeout):
        if "participant in" in prompt:
            return member + " draft"
        if "lead/synthesizer" in prompt:
            return "shared plan"
        return _plan_grade()

    desktop = service.workflow_run(dict(params, task="demo"), invoker=read)
    assert desktop["stages"][0]["rounds"][0]["scoring"]["whole_review_approvals"] == 2
    cli = importlib.import_module("superqode.commands.quorum")
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "cli-state"))
    monkeypatch.setattr(
        cli,
        "run_workflow",
        lambda root, cfg, goal, **kw: run_workflow(root, cfg, goal, invoker=read, **kw),
    )
    result = runner.invoke(quorum, ["run", *args])
    assert result.exit_code == 0, result.output
    assert "2/2 approved" in result.output and "codex on antigravity" in result.output
    assert "antigravity on codex" in result.output


@pytest.mark.parametrize("repair", [True, False])
def test_low_severity_bug_requires_repair_and_independent_recheck(repo, tmp_path, repair):
    from test_quorum_release import fix

    calls = []

    def writer(member, prompt, cwd, timeout):
        calls.append(member)
        if len(calls) == 1:
            (cwd / "app.py").write_text("def add(a,b): return a * b\n")
            return "first attempt"
        assert "addition multiplies" in prompt
        return fix(member, prompt, cwd, timeout) if repair else "unchanged"

    def reviewer(member, prompt, cwd, timeout):
        calls.append(member)
        if "a * b" in (cwd / "app.py").read_text():
            return _ballot(
                "APPROVE",
                [
                    dict(
                        kind="bug",
                        severity="low",
                        location="app.py:1",
                        rationale="addition multiplies",
                        expected="7",
                        observed="12",
                    )
                ],
            )
        return _ballot("APPROVE")

    cfg = default_workflow_config(phases=["build"], max_provider_calls=5)
    result = run_workflow(
        repo,
        cfg,
        "fix addition",
        state_root=tmp_path / "state",
        invoker=reviewer,
        writer_invoker=writer,
    )
    # Peer approval alone cannot close a correctness issue without a failing
    # witness and a protected rerun on the repaired candidate.
    assert not result["can_apply"] and result["status"] == "paused"
    assert result["outcome"] == "unresolved_defect"
    assert calls == ["codex", "antigravity", "codex"] + (["antigravity"] if repair else [])
    assert result["finding_ledger"][0]["status"] == "open"
    assert [e["verdict"] for e in result["events"] if e["action"] == "vote"] == [
        "REQUEST_CHANGES"
    ] + (["APPROVE"] if repair else [])
    assert "a - b" in (repo / "app.py").read_text()


def test_combined_recursive_and_mutual_vote_trace(repo, tmp_path, monkeypatch):
    import importlib
    from test_quorum_release import fix
    from superqode.quorum.formation import form_team

    cli = importlib.import_module("superqode.commands.quorum")
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    choices = iter(
        [
            {"consult": True},
            dict(builder="codex", reviewers=["grok"]),
            dict(builder="codex", reviewers=["grok"], reason="team chosen"),
        ]
    )

    def planner(*a, **k):
        return json.dumps(next(choices))

    monkeypatch.setattr(
        "superqode.quorum.formation.form_team", lambda *a, **k: form_team(*a, invoke=planner, **k)
    )

    def read(member, prompt, cwd, timeout):
        if "one participant" in prompt:
            return "draft"
        if "lead/synthesizer" in prompt:
            return "joint plan"
        if "CANDIDATE DIFF" in prompt:
            return _ballot()
        return _plan_grade()

    monkeypatch.setattr(
        cli,
        "run_workflow",
        lambda root, cfg, goal, **kw: run_workflow(
            root, cfg, goal, invoker=read, writer_invoker=fix, **kw
        ),
    )
    runner = CliRunner()
    result = runner.invoke(
        quorum,
        [
            "run",
            "--goal",
            "sum",
            "--team",
            "auto",
            "--planner",
            "codex",
            "--allow",
            "codex,grok",
            "--template",
            "plan-build",
            "--max-calls",
            "12",
            "--json",
        ],
    )
    assert result.exit_code == 0, (result.output, result.exception)
    d = json.loads(result.output)
    assert d["provider_calls"] == d["max_provider_calls"] == 9
    assert d["events"][0]["action"] == "consult"
    assert d["events"][3]["planner_calls"] == 3
    assert d["events"][3]["detail"] == "team chosen"
    actions = [e["action"] for e in d["events"]]
    assert actions.count("peer_grade") == 2 and actions.count("vote") == 3
    assert actions.index("decision") < actions.index("implementation")
    trace = runner.invoke(quorum, ["trace", d["run_id"], "--json"])
    assert json.loads(trace.output)["events"] == d["events"]
