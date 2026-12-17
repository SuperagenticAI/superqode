"""Tests for Sprint 3: Credential-split PR delivery, Amp Ship/Show direct-to-main, Inbox, and TUI Studio."""
# ruff: noqa: F811

import json
import subprocess

from click.testing import CliRunner
import pytest

from test_factory_definition import project, git, rewrite  # noqa: F401
from test_factory_verification import make_completed, simulated_probes  # noqa: F401
from test_factory_gauge_release import _authority
from test_factory_release import signed
from superqode.commands.factory import factory
from superqode.factory import delivery, inbox, release, verification
from superqode.widgets.factory_studio import render_workflow_flowchart


def test_credential_split_pr_branch_delivery_and_supergauge_receipt(
    project, monkeypatch, simulated_probes
):
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "pull_request",
                "owner": "alice@superqode.dev",
                "target_branch": "main",
                "branch_prefix": "superqode/pr/",
                "git_mode": "fork",
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    verification.verify_factory(run, root=root)

    # Attention Inbox should show this run in needs_release with SHIP verdict
    board = inbox.collect_inbox(root)
    assert board["counts"]["needs_release"] == 1
    item = board["buckets"]["needs_release"][0]
    assert item["verdict"] == "ship"
    assert item["delivery_mode"] == "pull_request"

    # Deliver as local PR branch (no remote push in unit test)
    res = delivery.deliver_pull_request(run, root=root, push=False, open_pr=False)
    assert res["mode"] == "pull_request"
    assert res["git_mode"] == "fork"
    assert res["credential_split"] is True
    assert res["branch"].startswith("superqode/pr/")
    assert res["owner"] == "alice@superqode.dev"

    # Verify branch commit carries SuperGauge trailers and main was untouched
    msg = git(root, "log", "-1", "--pretty=%B", res["branch"])
    assert "SuperGauge-Verdict: ship" in msg
    assert "SuperQode-Owner: alice@superqode.dev" in msg
    assert (root / "app.py").read_text() == "answer = 42\n"

    # Persisted AQR receipt exists and marks delivery_target = pull_request
    receipt_data = json.loads(open(res["receipt_path"], encoding="utf-8").read())
    assert receipt_data["subject"]["candidate"]["delivery_target"] == "pull_request"

    # Delivered run clears from Attention Inbox
    assert inbox.collect_inbox(root)["counts"]["needs_release"] == 0


def test_amp_direct_main_ship_and_one_click_rollback(project, monkeypatch, simulated_probes):
    key = _authority(project)
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "direct_main",
                "owner": "priya@superqode.dev",
                "target_branch": "main",
                "auto_ship_low_risk": False,
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    # Ensure main branch exists cleanly
    current_branch = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if current_branch != "main":
        git(root, "branch", "-M", "main")
    baseline_head = git(root, "rev-parse", "HEAD")

    verification.verify_factory(run, root=root)

    # Without approval and auto_ship_low_risk=False, direct_main must block
    with pytest.raises(ValueError, match="Release authorization is required"):
        delivery.deliver_direct_main(run, root=root, push=False, require_approval=True)

    # Authorize with P-256 signature and ship directly to main
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    release.authorize_release(run, signed(challenge, key), root=root)

    res = delivery.deliver_direct_main(run, root=root, push=False, show_mode=True)
    assert res["mode"] == "show"
    assert res["branch"] == "main"
    assert res["owner"] == "priya@superqode.dev"
    assert res["rollback_commit"] == baseline_head
    assert git(root, "rev-parse", "HEAD") == res["commit"]
    assert (root / "app.py").read_text() == "print(43)\n"
    assert "SuperGauge Attestation" in res["summary_markdown"]

    # One-click rollback returns main cleanly to baseline_head
    reverted = delivery.revert_delivery(run, root=root)
    assert reverted["strategy"] == "fast-rewind"
    assert git(root, "rev-parse", "HEAD") == baseline_head
    assert (root / "app.py").read_text() == "answer = 42\n"


def test_low_risk_auto_ship_mode_ships_straight_to_main_after_supergauge_ship(
    project, monkeypatch, simulated_probes
):
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "direct_main",
                "owner": "amp-owner@superqode.dev",
                "target_branch": "main",
                "auto_ship_low_risk": True,
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    if git(root, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        git(root, "branch", "-M", "main")
    verification.verify_factory(run, root=root)

    preview = delivery.build_delivery_preview(run, root=root)
    assert preview["merge_risk"]["overall"] == "low"
    assert preview["can_auto_ship_low_risk"] is True

    # CLI `sq factory ship` works cleanly with zero PR review friction once SuperGauge says SHIP
    cli = CliRunner()
    out = cli.invoke(factory, ["ship", run, "--project", str(root), "--json"])
    assert out.exit_code == 0, out.output
    data = json.loads(out.output)
    assert data["mode"] == "direct_main"
    assert data["owner"] == "amp-owner@superqode.dev"
    assert (root / "app.py").read_text() == "print(43)\n"


def test_cli_inbox_and_tui_flowchart_rendering(project, monkeypatch, simulated_probes):
    root, store, run = make_completed(project, monkeypatch)
    verification.verify_factory(run, root=root)

    cli = CliRunner()
    res = cli.invoke(factory, ["inbox", "--project", str(root), "--json"])
    assert res.exit_code == 0, res.output
    payload = json.loads(res.output)
    assert payload["total"] == 1
    assert payload["counts"]["needs_release"] == 1

    chart = render_workflow_flowchart(root, run)
    assert "✓ investigate" in chart
    assert "✓ implement" in chart
    assert "SuperGauge Protected Verification" in chart


def test_rollback_protects_dirty_worktree_and_reverts_target_branch_not_checked_out(
    project, monkeypatch, simulated_probes
):
    key = _authority(project)
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "direct_main",
                "owner": "priya@superqode.dev",
                "target_branch": "main",
                "auto_ship_low_risk": False,
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    if git(root, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        git(root, "branch", "-M", "main")
    verification.verify_factory(run, root=root)
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    release.authorize_release(run, signed(challenge, key), root=root)

    shipped = delivery.deliver_direct_main(run, root=root, push=False)
    assert (root / "app.py").read_text() == "print(43)\n"

    # 1. Uncommitted local edits on main must NOT be wiped by rollback
    (root / "app.py").write_text("print('unsaved local work')\n")
    with pytest.raises(ValueError, match="uncommitted changes"):
        delivery.revert_delivery(run, root=root)
    assert (root / "app.py").read_text() == "print('unsaved local work')\n"
    assert git(root, "rev-parse", "refs/heads/main") == shipped["commit"]

    # Restore clean working tree and advance main with another commit
    git(root, "checkout", "--", "app.py")
    (root / "notes.txt").write_text("followup commit on main\n")
    git(root, "add", "notes.txt")
    git(root, "commit", "-qm", "Advance main")
    advanced_main = git(root, "rev-parse", "refs/heads/main")

    # 2. Switch to another branch with local edits; rollback must revert `main`, NOT `feature-work`
    git(root, "checkout", "-qb", "feature-work")
    (root / "feature.txt").write_text("my feature branch commit\n")
    git(root, "add", "feature.txt")
    git(root, "commit", "-qm", "Feature work")
    feature_head = git(root, "rev-parse", "refs/heads/feature-work")
    (root / "feature.txt").write_text("uncommitted feature edit\n")

    reverted = delivery.revert_delivery(run, root=root)
    assert reverted["strategy"] == "git-revert"
    assert reverted["branch"] == "main"
    assert git(root, "rev-parse", "--abbrev-ref", "HEAD") == "feature-work"
    assert git(root, "rev-parse", "refs/heads/feature-work") == feature_head
    assert (root / "feature.txt").read_text() == "uncommitted feature edit\n"
    new_main = git(root, "rev-parse", "refs/heads/main")
    assert new_main != advanced_main
    assert git(root, "show", f"{new_main}:app.py") == "answer = 42"
    assert git(root, "show", f"{new_main}:notes.txt") == "followup commit on main"


def test_signed_delivery_revalidates_expired_authorization(project, monkeypatch, simulated_probes):
    import time

    key = _authority(project)
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "direct_main",
                "owner": "priya@superqode.dev",
                "target_branch": "main",
                "auto_ship_low_risk": False,
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    if git(root, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        git(root, "branch", "-M", "main")
    verification.verify_factory(run, root=root)
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    release.authorize_release(run, signed(challenge, key), root=root)

    # Fast-forward wall clock past challenge expiry: delivery MUST reject expired signature
    future = challenge["challenge"]["expires_at"] + 30
    monkeypatch.setattr(release.time, "time", lambda: future)
    with pytest.raises(ValueError, match="expired"):
        delivery.deliver_direct_main(run, root=root, push=False, require_approval=True)


def test_factory_bench_execute_invokes_async_harness_bench_with_manifest(
    project, monkeypatch, tmp_path
):
    from superqode.harness import bench as harness_bench

    # Define two harnesses in factory.yaml so HarnessBench can compare them
    rewrite(
        project,
        lambda d: d["inference"]["harnesses"].update(
            {"alt-coder": dict(d["inference"]["harnesses"]["coder"])}
        ),
    )
    tasks_file = project / "bench_tasks.yaml"
    tasks_file.write_text("tasks:\n  - id: t1\n    prompt: say hi\n", encoding="utf-8")

    captured: dict = {}

    async def fake_run_harness_bench(manifest, *, output_dir, live=None, **kwargs):
        captured["manifest"] = manifest
        captured["output_dir"] = output_dir
        captured["live"] = live
        return {"status": "passed", "winner": "coder", "output_dir": str(output_dir)}

    monkeypatch.setattr(harness_bench, "run_harness_bench", fake_run_harness_bench)

    # Invoke from a different working directory with a project-relative --tasks path
    monkeypatch.chdir(tmp_path)
    cli = CliRunner()
    res = cli.invoke(
        factory,
        [
            "bench",
            "--project",
            str(project),
            "--harnesses",
            "coder,alt-coder",
            "--model",
            "anthropic/claude-sonnet-4-6",
            "--tasks",
            "bench_tasks.yaml",
            "--execute",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["executed"] is True
    assert data["report"]["winner"] == "coder"
    manifest = captured["manifest"]
    assert manifest.provider == "anthropic"
    assert manifest.model == "claude-sonnet-4-6"
    assert len(manifest.specs) == 2
    assert captured["live"] is True


def test_a2a_supergauge_audit_accepts_superqode_emitted_l2_record(
    project, monkeypatch, simulated_probes
):
    from superqode.a2a.factory_skills import audit_supergauge

    (project / "test_app.py").write_text("def test_baseline():\n    assert 42 > 0\n")
    git(project, "add", "test_app.py")
    git(project, "commit", "-qm", "Keep regression test in the baseline")
    root, store, run = make_completed(project, monkeypatch)
    verified = verification.verify_factory(run, root=root, repeats=2)
    record = verified["record"]
    md, receipt = audit_supergauge(json.dumps(record))
    assert receipt["outcome"] == "noFindings", receipt
    assert receipt["violationCount"] == 0
    assert receipt["highestLevelMet"] == "L3"
    assert receipt["authorizationGranted"] is False
    assert receipt["signatureAuthenticated"] is False
    assert receipt["staticReleaseEligible"] is True
    assert receipt["profile"] == "sg/software-factory"
    assert receipt["outcome"] in md


def test_published_delivery_rollback_uses_revert_commit_not_rewind(
    project, monkeypatch, simulated_probes
):
    from superqode.factory.snapshot import canonical, digest

    key = _authority(project)
    rewrite(
        project,
        lambda d: d["governance"].update(
            delivery={
                "mode": "direct_main",
                "owner": "priya@superqode.dev",
                "target_branch": "main",
                "auto_ship_low_risk": False,
            }
        ),
    )
    root, store, run = make_completed(project, monkeypatch)
    if git(root, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        git(root, "branch", "-M", "main")
    verification.verify_factory(run, root=root)
    challenge = release.issue_challenge(run, root=root, key_id="owner")
    release.authorize_release(run, signed(challenge, key), root=root)
    shipped = delivery.deliver_direct_main(run, root=root, push=False)

    # Model a receipt marked as already pushed to a shared remote
    pushed_receipt = {**shipped, "pushed": True}
    store.add_artifact(
        run,
        kind="factory_delivery",
        content=canonical(pushed_receipt),
        digest=digest(canonical(pushed_receipt)),
        metadata={"mode": "direct_main", "branch": "main", "commit": shipped["commit"]},
        actor="owner:priya@superqode.dev",
    )

    reverted = delivery.revert_delivery(run, root=root)
    assert reverted["strategy"] == "git-revert"
    new_head = git(root, "rev-parse", "refs/heads/main")
    # Delivered commit remains in history (no history rewrite), and app.py is restored
    assert git(root, "rev-parse", f"{new_head}^") == shipped["commit"]
    assert (root / "app.py").read_text() == "answer = 42\n"
