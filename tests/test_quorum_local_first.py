"""Local-only regression tests for task ownership, cost and trust. No real agents."""

import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from superqode.desktop_service.quorum_service import QuorumDesktopService
from superqode.gauge.runners import seal_tests
from superqode.gauge.runners.reporting import read_report
from superqode.quorum import adapters
from superqode.quorum.formation import form_team
from superqode.quorum.privacy import policy
from superqode.quorum.workflow import (
    default_workflow_config,
    run_workflow,
    load_workflow_run,
    list_workflow_runs,
    _snapshot_workspace,
)
from test_quorum_release import approve, fix
from test_quorum_workflow import _ballot, _init_repo, _git, _write_verify_setup

cli = importlib.import_module("superqode.commands.quorum")


@pytest.fixture
def local(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "project")
    monkeypatch.chdir(repo)
    home = tmp_path / "engine"
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(home))
    monkeypatch.setattr(
        adapters,
        "verify_subscription_route",
        lambda x: adapters.RouteVerification(x, True, "available", read_only_enforced=True),
    )
    monkeypatch.setattr(
        cli,
        "run_workflow",
        lambda *a, **k: run_workflow(*a, invoker=approve, writer_invoker=fix, **k),
    )
    return repo, QuorumDesktopService(SimpleNamespace(root=home, project=lambda _: repo))


def test_cli_start_decline_and_private_receipt_across_clients(local, monkeypatch, tmp_path):
    repo, svc = local
    goal = "never-share-this-example /private/fake.env EXTRA_SECRET=synthetic"
    runner = CliRunner()
    args = ["start", goal, "--team", "codex,grok"]
    declined = runner.invoke(cli.quorum, args, input="n\n")
    assert declined.exit_code == 0, declined.output
    assert not list_workflow_runs(repo)
    result = runner.invoke(
        cli.quorum, ["run", "--goal", goal, "--team", "codex,grok", "--template", "build", "--json"]
    )
    assert result.exit_code == 0, (result.output, result.exception)
    state = json.loads(result.output)
    assert state["reviewed"] and not state["verified"]
    assert state["usage"]["used"] == 2 and state["usage"]["cost"] is None
    args = {"project": "a", "run_id": state["locator"]}
    desktop = svc.handle("workflow.status", args)
    assert desktop["task"] == goal and desktop["revision"] == state["revision"]
    summary = svc.handle("workflow.summary", args)
    out = runner.invoke(cli.quorum, ["trace", state["locator"], "--public"])
    assert json.loads(out.output) == summary
    for value in [
        "never-share",
        "synthetic",
        "codex",
        "app.py",
        "/private",
        str(repo),
        state["run_id"],
    ]:
        assert value not in out.output
    with pytest.raises(ValueError, match="original project"):
        load_workflow_run(tmp_path, state["locator"])


def test_native_replay_and_cli_status_use_the_same_receipt(local):
    repo, svc = local
    params = dict(
        project="p",
        task="fix",
        builder="codex",
        reviewers=["grok"],
        phases=["build"],
        run_id="wfr-native",
    )
    state = svc.workflow_run(params, invoker=approve, writer_invoker=fix)

    def never(*a):
        pytest.fail("Duplicate call")

    assert (
        svc.workflow_run(params, invoker=never, writer_invoker=never)["revision"]
        == state["revision"]
    )
    with pytest.raises(ValueError, match="different inputs"):
        svc.workflow_run(dict(params, task="other"), invoker=never, writer_invoker=never)
    out = CliRunner().invoke(cli.quorum, ["status", state["locator"]])
    assert json.loads(out.output)["task"] == "fix"
    assert len(list_workflow_runs(repo)) == 1


def test_denied_project_never_launches_agent_or_planner(local, monkeypatch):
    repo, svc = local

    def forbidden(*a, **kw):
        pytest.fail("No external work authorized")

    monkeypatch.setattr(adapters, "invoke_native_cli", forbidden)
    runner = CliRunner()
    assert runner.invoke(cli.quorum, ["privacy", "--network", "deny"]).exit_code == 0
    assert not svc.handle("privacy", dict(project="a"))["execution_allowed"]
    for cmd in ("run", "form"):
        out = runner.invoke(
            cli.quorum,
            [
                cmd,
                "--team",
                "auto",
                "--planner",
                "recursive",
                "--allow",
                "codex,grok",
                "--goal",
                "test",
                "--json",
            ],
        )
        assert out.exit_code == 1 and "network access is off" in out.output
    with pytest.raises(ValueError, match="network access is off"):
        svc.handle(
            "workflow.form",
            dict(
                project="a",
                task="goal",
                phases=["build"],
                allowed=["codex", "grok"],
                planner="codex",
            ),
        )
    from superqode.quorum.author import author_blind_tests

    with pytest.raises(ValueError, match="network access is off"):
        author_blind_tests(repo, invoker=forbidden)
    cfg = default_workflow_config(phases=["build"])
    for resume in (False, True):
        with pytest.raises(ValueError, match="network access is off"):
            run_workflow(
                repo, cfg, "task", invoker=forbidden, writer_invoker=forbidden, resume=resume
            )
    monkeypatch.setenv("SUPERQODE_QUORUM_NETWORK", "deny")
    assert svc.handle("privacy", dict(project="a", network="selected"))["locked"]
    assert policy(repo)["network"] == "deny"
    monkeypatch.delenv("SUPERQODE_QUORUM_NETWORK")
    assert policy(repo)["network"] == "deny"


def test_ignored_files_never_enter_readonly_reviews(local, tmp_path):
    repo, _ = local
    for name in [".env", ".env.local", ".npmrc", ".netrc", ".pypirc"]:
        (repo / name).write_text("synthetic")
    preview = _snapshot_workspace(repo, tmp_path / "preview")
    assert (preview / "app.py").is_file()
    assert not any(
        (preview / x).exists() for x in [".env", ".env.local", ".npmrc", ".netrc", ".pypirc"]
    )


def test_planning_lost_ack_is_not_replayed(local, monkeypatch):
    count = []

    def lost(*args, **kwargs):
        count.append(1)
        raise RuntimeError("429 · retry later")

    monkeypatch.setattr(adapters, "invoke_native_cli", lost)
    args = [
        "run",
        "--team",
        "auto",
        "--planner",
        "recursive",
        "--allow",
        "codex,grok",
        "--goal",
        "test",
        "--request-id",
        "a",
        "--json",
    ]
    first, second = [CliRunner().invoke(cli.quorum, args) for _ in range(2)]
    assert first.exit_code == second.exit_code == 1 and len(count) == 1
    assert "429" in first.output and "already started" in second.output


@pytest.mark.parametrize("tamper", ["candidate", "seal", "test", "none", "applied", "evidence"])
def test_defect_requires_red_then_green_and_fresh_evidence(local, tamper):
    repo, _ = local
    _write_verify_setup(repo, breaking=True)
    (repo / "adapter.py").write_text(
        "import os,json\nfrom pathlib import Path\nfrom app import add\n"
        "Path(os.environ['SUPERGAUGE_RESULT_PATH']).write_text(json.dumps(dict("
        "format='supergauge.layer-result/1',layer='contract',contracts_verified=1,"
        "breaking_changes=int(add(4,3)!=7))))\n"
    )
    seal_tests(repo, ["adapter.py"], actor="fixture")
    _git(repo, "add", "adapter.py")
    _git(repo, "commit", "-m", "Fixture")

    def write(member, prompt, cwd, timeout):
        if "a - b" in (cwd / "app.py").read_text():
            (cwd / "app.py").write_text("def add(a,b): return a*b\n")
            return "first"
        return fix(member, prompt, cwd, timeout)

    def reviewer(member, prompt, cwd, timeout):
        if "a*b" in (cwd / "app.py").read_text():
            return _ballot(
                "APPROVE",
                [
                    dict(
                        kind="bug",
                        severity="low",
                        location="app.py:1",
                        rationale="multiply",
                        expected="7",
                        observed="12",
                    )
                ],
            )
        return _ballot()

    cfg = default_workflow_config(
        phases=["build", "verify"], checks_only=True, max_provider_calls=4
    )
    result = run_workflow(repo, cfg, "Fix addition", invoker=reviewer, writer_invoker=write)
    assert result["verified"] and result["can_apply"], (
        result["reason"],
        result["defect_witnesses"],
    )
    assert result["defect_witnesses"][0]["reproduced"]
    assert result["usage"]["used"] == 4
    if tamper == "none":
        return
    if tamper == "candidate":
        (Path(result["stages"][0]["worktree"]) / "app.py").write_text("modified")
    if tamper == "applied":
        from superqode.quorum.workflow import apply_workflow

        apply_workflow(repo, result["locator"], result["candidate_digest"])
        assert load_workflow_run(repo, result["locator"])["verified"]
        (repo / "app.py").write_text("modified")
    if tamper == "evidence":
        Path(result["stages"][-1]["verification"]["record_path"]).unlink()
    if tamper == "test":
        (repo / "adapter.py").unlink()
    if tamper == "seal":
        (repo / ".superqode/test-seal.json").unlink()
    saved = load_workflow_run(repo, result["locator"])
    assert saved["evidence_stale"] and not saved["verified"] and not saved["can_apply"]
    assert not list_workflow_runs(repo)[0]["verified"]


def test_skip_counts_never_pass(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(
        json.dumps(
            {
                "format": "supergauge.layer-result/1",
                "layer": "contract",
                "contracts_verified": 1,
                "breaking_changes": 0,
                "skipped": 1,
            }
        )
    )
    with pytest.raises(ValueError, match="skipped"):
        read_report(path, started_ns=0, layer="contract")


def test_planning_reserves_workflow_before_first_call(local):
    repo, svc = local
    with pytest.raises(ValueError, match="at least 12"):
        form_team(
            repo,
            "Fix",
            ["plan", "build"],
            ["codex", "grok"],
            planner="recursive",
            max_calls=11,
            invoke=lambda *a, **kw: pytest.fail("Unfunded planner call"),
        )
    with pytest.raises(ValueError, match="at least 12"):
        svc.handle(
            "workflow.form",
            dict(
                project="p",
                task="fix",
                allowed=["codex", "grok"],
                phases=["plan", "build"],
                planner="recursive",
                max_calls=11,
            ),
        )


@pytest.mark.parametrize("start_on_mac", [True, False])
def test_stop_from_other_client(local, start_on_mac):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    repo, svc = local
    active = threading.Event()
    proceed = threading.Event()

    def hold(*args, **kw):
        active.set()
        assert proceed.wait(8)
        return fix(*args, **kw)

    config = default_workflow_config(phases=["build"], reviewers=["grok"])
    params = dict(
        project="p",
        run_id="wfr-interop",
        task="fix",
        builder="codex",
        reviewers=["grok"],
        phases=["build"],
    )
    with ThreadPoolExecutor() as pool:
        if start_on_mac:
            worker = pool.submit(svc.workflow_run, params, invoker=approve, writer_invoker=hold)
        else:
            worker = pool.submit(
                run_workflow,
                repo,
                config,
                "fix",
                run_id=params["run_id"],
                invoker=approve,
                writer_invoker=hold,
            )
        try:
            assert active.wait(5)
            locator = load_workflow_run(repo, params["run_id"])["locator"]
            if start_on_mac:
                result = CliRunner().invoke(cli.quorum, ["stop", locator])
                assert result.exit_code == 0 and "Stop requested" in result.output
            else:
                assert svc.handle("workflow.cancel", dict(project="p", run_id=locator))["cancelled"]
        finally:
            proceed.set()
        state = worker.result()
        assert state["status"] in {"paused", "failed"}
        assert not state.get("can_apply")
        assert state["provider_calls"] == 1
    for action in ("trace", "watch", "stop"):
        wrong = CliRunner().invoke(cli.quorum, [action, "sqrun-v1.wrong.wfr-interop"])
        assert wrong.exit_code == 1 and "original project" in wrong.output


def test_planner_failure_counts_only_attempted_calls(local, monkeypatch):
    _, svc = local
    attempts = []

    def exhausted(*a, **k):
        attempts.append(1)
        raise RuntimeError("429 quota")

    monkeypatch.setattr(adapters, "invoke_native_cli", exhausted)
    params = dict(
        project="a",
        task="fix",
        phases=["build"],
        allowed=["codex", "grok"],
        planner="recursive",
        report_usage=True,
        max_calls=4,
    )
    assert svc.handle("workflow.form", params)["planner_calls"] == 0
    assert not attempts
    failed = svc.handle("workflow.form", dict(params, max_calls=5))
    assert failed == {"planner_calls": 1, "formation_error": "429 quota"}
    result = CliRunner().invoke(
        cli.quorum,
        [
            "run",
            "--team",
            "auto",
            "--planner",
            "recursive",
            "--allow",
            "codex,grok",
            "--goal",
            "test",
            "--max-calls",
            "5",
            "--template",
            "build",
            "--json",
        ],
    )
    data = json.loads(result.output)
    assert data["usage"] == dict(planner=1, used=1, limit=5, remaining=4, cost=None)
    assert len(attempts) == 2
