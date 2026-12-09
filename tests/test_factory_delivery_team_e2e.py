"""A reviewed issue moves through Factory admission, team gate, verification and delivery."""

import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from superqode.desktop_service.service import DesktopService
from superqode.factory import delivery, issue_tracking, monitor_learn, verification
from superqode.factory.rollout_scorecard import compare
from superqode.factory.runtime import factory_store
from superqode.workorders import runner
from test_desktop_companion import ORIGIN, pair
from test_factory_definition import git, project, rewrite  # noqa: F401
from test_factory_gauge_release import _authority
from test_factory_release import signed
from test_factory_verification import simulated_probes  # noqa: F401


REPO = "example/factory-demo"
ISSUE = f"https://github.com/{REPO}/issues/7"
PR = f"https://github.com/{REPO}/pull/11"


def test_issue_to_verified_pr_and_team_decision(project, tmp_path, monkeypatch, simulated_probes):
    git(project, "remote", "add", "origin", f"https://github.com/{REPO}.git")
    evaluator = project / "protected/probes.json"
    evaluator.parent.mkdir()
    evaluator.write_text(
        json.dumps(
            {
                "format": "superqode.factory-probes/1",
                "cases": [{"id": "answer", "argv": ["python", "app.py"], "stdout": "43\n"}],
            }
        )
    )
    git(project, "add", "protected/probes.json")
    git(project, "commit", "-qm", "Pin acceptance checks")
    rewrite(
        project,
        lambda d: (
            d["data_context"]["files"].update(
                probes={"path": "protected/probes.json", "purpose": "evaluator"}
            ),
            d["improvement"]["checks"]["regression"].update(evaluator="probes"),
        ),
    )
    key = _authority(project)
    checks, comments = [], []
    pr_head = ""

    def github(root, path, *, method="GET", body=None, token=""):
        assert root == project and token in {"", "installation-test"}
        if path == f"repos/{REPO}/issues/7" and method == "GET":
            return {"html_url": ISSUE, "title": "Correct the answer", "body": "Print 43."}
        if path == "user":
            return {"id": 1}
        if path == f"repos/{REPO}/pulls/11":
            return {"html_url": PR, "head": {"sha": pr_head}}
        if "/check-runs?" in path:
            return {"check_runs": checks}
        if path == f"repos/{REPO}/check-runs" and method == "POST":
            check = {"id": 111, **body}
            checks.append(check)
            return check
        if path == f"repos/{REPO}/issues/7/comments?per_page=50&page=1":
            return comments
        if path == f"repos/{REPO}/issues/7/comments" and method == "POST":
            comment = {"id": 222, "user": {"id": 1}, **body}
            comments.append(comment)
            return comment
        raise AssertionError((path, method))

    monkeypatch.setattr(issue_tracking, "github", github)
    service = DesktopService(tmp_path / "team-workflow")
    try:
        selected = service.open_project(str(project))
        project_id = selected["id"]

        def rpc(method, **params):
            return service.dispatch("factory." + method, {"project": project_id, **params})

        access = service.companion
        access.config.update(enabled=True, private_url=ORIGIN)
        access.server = SimpleNamespace(running=True, stop=lambda: None)
        profile = access.handle(
            "remote.profiles.save",
            {
                "project": project_id,
                "name": "Shared Factory",
                "harness": "core",
                "provider": "ollama",
                "model": "fixture",
                "local_only": False,
            },
        )
        _, reviewer = pair(access, profile, ["read", "approve"])
        _, other = pair(access, profile, ["read", "approve"])
        _, viewer = pair(access, profile, ["read"])

        issue = rpc("milestones.issue.inspect", url=ISSUE)
        assert issue["body"] == "Print 43."
        milestone = rpc(
            "milestones.save",
            title="Private milestone title",
            owner="Team owner",
            spec=issue["body"],
            link=issue["url"],
            confirmed=True,
        )
        milestones = {"id": milestone["id"]}
        goal = "Print 43. Private WorkOrder text."
        reviewed = rpc("milestones.work.preview", **milestones, goal=goal)
        assert "verify" in reviewed["stages"]
        assert not factory_store(project, read_only=True).path.exists()
        request = {
            **milestones,
            "goal": goal,
            "digest": reviewed["digest"],
            "request_id": "issue-7-run",
            "confirmed": True,
        }
        queued = rpc("milestones.work.queue", **request)
        assert queued["state"] == "queued"
        assert rpc("milestones.work.queue", **request)["deduplicated"]
        with pytest.raises(ValueError, match="different review"):
            rpc("milestones.work.queue", **{**request, "goal": "Another task."})
        run = queued["run"]
        assert rpc("milestones.list")["items"][0]["work_orders"][0]["id"] == run
        assert not access.rpc(viewer, "factory.team.inbox", {"project": project_id})["milestones"]
        rpc(
            "milestones.save",
            **milestones,
            digest=milestone["digest"],
            title="Shared release",
            spec="Private acceptance criteria",
            link=ISSUE,
            confirmed=True,
            shared=True,
        )
        public = access.rpc(viewer, "factory.team.inbox", {"project": project_id})["milestones"][0]
        assert public["title"] == "Shared release" and public["work_orders"][0]["id"] == run
        assert "Private" not in json.dumps(public)

        async def execute(order, task, *, working_directory, **kwargs):
            if task.task_id == "implement":
                (working_directory / "app.py").write_text("print(43)\n")
            return {
                "content": "Agent evidence",
                "stopped_reason": "complete",
                "cost_usd": 0.01,
                "tool_calls": 1,
            }

        monkeypatch.setattr(runner, "_execute_harness_task", execute)
        store = factory_store(project)
        asyncio.run(runner.run_until_idle(store, work_order_id=run))
        (gate,) = rpc("team.inbox")["gates"]
        action = {k: gate[k] for k in ("run", "stage", "gate_digest")}
        with pytest.raises(ValueError, match="paired reviewer"):
            rpc("team.assign", **action, reviewer=viewer["id"], confirmed=True)
        assert (
            rpc("team.assign", **action, reviewer=reviewer["id"], confirmed=True)["gates"][0][
                "assignee"
            ]
            == reviewer["id"]
        )
        companion_args = {"project": project_id, **action}
        assert access.rpc(reviewer, "factory.team.inbox", {"project": project_id})["gates"][0][
            "can_decide"
        ]
        assert not access.rpc(other, "factory.team.inbox", {"project": project_id})["gates"][0][
            "can_decide"
        ]
        with pytest.raises(PermissionError, match="assigned"):
            access.rpc(
                other, "factory.gate", {**companion_args, "decision": "approve"}, "wrong-reviewer"
            )
        with pytest.raises(PermissionError, match="assigned"):
            rpc("gate", **action, decision="approve")
        access.rpc(
            reviewer, "factory.gate", {**companion_args, "decision": "approve"}, "yes-review"
        )
        assert rpc("team.inbox")["decisions"][0]["decision"] == "approve"
        decisions = access.rpc(viewer, "factory.team.inbox", {"project": project_id})["decisions"]
        assert decisions[0]["reviewer"] == reviewer["name"]
        assert (
            store.get(run).tasks[-1].metadata["gate_approval"]["actor"]
            == "companion:" + reviewer["id"]
        )
        asyncio.run(runner.run_until_idle(store, work_order_id=run))
        verification.verify_factory(run, root=project)
        challenge = rpc("release.challenge", run=run, key_id="owner")
        rpc("release.authorize", run=run, proof=signed(challenge, key))

        original_git = delivery._git
        original_run = subprocess.run

        def git_offline(root, *args):
            if args[0] == "push":
                return ""
            return original_git(root, *args)

        def pr_offline(command, *args, **kwargs):
            if command[:3] == ["gh", "pr", "create"]:
                return SimpleNamespace(returncode=0, stdout=PR, stderr="")
            return original_run(command, *args, **kwargs)

        monkeypatch.setattr(delivery, "_git", git_offline)
        monkeypatch.setattr(delivery.subprocess, "run", pr_offline)
        recorded = rpc("delivery.pr", run=run, push=True, draft=True, require_approval=True)
        assert recorded["pr_url"] == PR
        pr_head = recorded["commit"]
        preview = rpc("milestones.check.preview", **milestones, run=run)
        confirm_check = {
            **milestones,
            "run": run,
            "digest": preview["digest"],
            "confirmed": True,
            "credential": "installation-test",
        }
        assert rpc("milestones.check.publish", **confirm_check)["commit"] == pr_head
        assert rpc("milestones.check.publish", **confirm_check)["deduplicated"]
        check_row = rpc("milestones.list")["items"][0]["work_orders"][0]
        assert check_row["github_check_url"].endswith("check_run_id=111")
        assert "Private" not in json.dumps(checks)
        pr_head = "1" * 40
        with pytest.raises(ValueError, match="head has changed"):
            rpc("milestones.check.publish", **confirm_check)
        assert len(checks) == 1

        status = rpc("milestones.issue.preview", **milestones)
        assert PR in status["body"] and "Private" not in status["body"]
        rpc("milestones.issue.publish", **milestones, digest=status["digest"], confirmed=True)
        rpc("milestones.issue.publish", **milestones, digest=status["digest"], confirmed=True)
        assert len(comments) == 1
        monitor = monitor_learn.run_monitor_check(
            run,
            root=project,
            command=f'{sys.executable} -c \'import pathlib; assert pathlib.Path("app.py").read_text() == "print(43)\\n"\'',
        )
        assert monitor["passed"] and monitor["checkout_commit"] == recorded["commit"]
        summary = compare([("candidate", "matched", store.get(run), {"target_failure": False})])
        assert summary["all"]["candidate"]["verified_ships"] == 1
        assert summary["all"]["candidate"]["monitor_passed"] == 1
        assert summary["all"]["candidate"]["cost_usd"]["covered"] == 1
        assert summary["all"]["candidate"]["verified_pr_minutes"]["covered"] == 1
        assert summary["pairs"] == 0
    finally:
        service.close()


def test_linear_reads_exact_workspace_and_updates_same_comment(project, monkeypatch):
    from superqode.factory import milestones

    url = "https://linear.app/demo/issue/ENG-7/fix"
    issue = "b1000000-1111-1111-1111-111111111111"
    comment = "c1000000-1111-1111-1111-111111111111"
    viewer = "d1000000-1111-1111-1111-111111111111"
    saved = []

    def linear(query, variables, credential):
        assert credential == "ephemeral-test-key"
        if query.startswith("query Issue"):
            assert variables == {"key": "ENG-7"}
            return {
                "issue": {
                    "id": issue,
                    "identifier": "ENG-7",
                    "title": "Fix",
                    "description": "Print 43",
                    "url": url,
                }
            }
        if query.startswith("query Viewer"):
            return {"viewer": {"id": viewer}}
        if query.startswith("query Comments"):
            assert variables["id"] == issue
            return {"issue": {"comments": {"nodes": saved, "pageInfo": {"hasNextPage": False}}}}
        if query.startswith("mutation Create"):
            assert variables["id"] == issue
            saved.append({"id": comment, "body": variables["body"], "user": {"id": viewer}})
            return {"commentCreate": {"success": True}}
        raise AssertionError(query)

    monkeypatch.setattr(issue_tracking, "linear", linear)
    credentials = {"credential": "ephemeral-test-key"}
    with pytest.raises(ValueError, match="requested workspace"):
        issue_tracking.inspect_issue(project, url.replace("/demo/", "/outside/"), **credentials)
    milestone = milestones.save(
        project,
        identity="",
        expected="",
        title="Private title\nPrivate note",
        owner="",
        spec="Review first",
        link=url,
        runs=[],
        confirmed=True,
    )
    status = issue_tracking.preview_update(project, milestone["id"])
    for _ in range(2):
        issue_tracking.publish_update(
            project, milestone["id"], expected=status["digest"], confirmed=True, **credentials
        )
    assert len(saved) == 1
    assert "Private" not in saved[0]["body"]
