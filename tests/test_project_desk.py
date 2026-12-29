"""Exercise Desk with disposable projects, independent fixtures and no vendor logins."""

import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner
from test_desktop_companion import companion, pair  # noqa: F401
from test_desktop_service import desktop  # noqa: F401
from test_quorum_release import approve, fix
from test_quorum_workflow import _git, _init_repo, _write_verify_setup

from superqode.commands.desk import desk
from superqode.desk import api, devices, projects, runner, runs, updates
from superqode.desk.store import directory, git, read, save
from superqode.desk.terminal import terminal
from superqode.gauge.runners import seal_tests
from superqode.quorum import adapters, local_reviewer, local_writer


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = _init_repo(tmp_path / "repo")
    monkeypatch.chdir(root)
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    monkeypatch.setattr(
        adapters,
        "verify_subscription_route",
        lambda x: adapters.RouteVerification(x, True, "available", read_only_enforced=True),
    )
    return root


def protect(root):
    _write_verify_setup(root, breaking=False)
    p = root / "adapter.py"
    p.write_text(
        "import os,json\nfrom app import add\nfrom pathlib import Path\nPath(os.environ['SUPERGAUGE_RESULT_PATH']).write_text(json.dumps(dict(format='supergauge.layer-result/1',layer='contract',contracts_verified=1,breaking_changes=int(add(3,2)!=5))))\n"
    )
    seal_tests(root, ["adapter.py"], actor="demo")
    _git(root, "add", "adapter.py")
    _git(root, "commit", "-m", "Contract")


def build(root):
    protect(root)
    spec = dict(
        goal="Repair private example",
        team="codex,antigravity",
        template="build-test",
        key="review1",
        cap=4,
    )
    spec["fingerprint"] = runs.prepare(root, spec)[1]["fingerprint"]
    d = runs.run(root, spec, invoker=approve, writer_invoker=fix)
    assert d["verified"], d["reason"]
    return d, spec


def test_agent_interface_and_proof(project, monkeypatch):
    client = api.Client(project)
    d, spec = build(project)
    rid = d["run_id"]
    assert (
        d["run_id"]
        == runs.run(
            project, spec, invoker=approve, writer_invoker=lambda *a: pytest.fail("repeat")
        )["run_id"]
    )
    events = list(client.follow(rid))
    assert len(events) == 1 and events[0]["events"]
    assert client.call("events", run=rid, cursor=events[0]["cursor"])["events"] == []
    assert not api.request(project, "events", dict(run=rid, cursor=9999))["ok"]
    proof = client.call("proof", run=rid)
    assert proof["record"] and proof["changes"] and proof["changes"][0]["writer"] == "codex", proof
    assert "private" not in json.dumps(client.call("proof", run=rid, public=True))
    assert len(client.call("alerts")["items"]) == 1
    assert client.call("alerts", revisions={rid: d["revision"]})["items"] == []
    assert client.call("inbox")["items"][0]["id"] == d["locator"]
    Path(proof["record"]).write_bytes(b"x")
    assert not client.call("proof", run=rid, public=True)["verified"]
    assert api.request(project, "not-an-action")["error"]["code"] == "invalid"


def test_automatic_comparison_no_winner_on_tie_and_one_bad_candidate(project):
    protect(project)
    params = dict(goal="Fix addition", team="codex,claude,antigravity", key="race")

    def compare(writer):
        preview = runs.compare(project, params)
        assert preview["calls"] == 4
        return runs.compare(
            project,
            dict(params, confirm=True, fingerprint=preview["fingerprint"]),
            invoker=approve,
            writer_invoker=writer,
        )

    tie = compare(fix)
    assert tie["winner"] is None and [x["score"] for x in tie["candidates"]] == [1, 1]

    def partial(member, prompt, cwd, timeout):
        if member == "codex":
            return fix(member, prompt, cwd, timeout)
        (cwd / "app.py").write_text("def add(a,b):return a*b\n")
        return "wrong"

    params["key"] = "second"
    d = compare(partial)
    assert d["winner"] and "codex" not in json.dumps(d)
    assert "a - b" in (project / "app.py").read_text()


def test_schedule_is_opt_in_pinned_and_at_most_once(project, monkeypatch):
    d, _ = build(project)

    def action(op, **args):
        return runs.schedule(project, dict(op=op, id="nightly", **args))

    assert not action("save", run=d["run_id"], phone=True)["enabled"]
    with pytest.raises(ValueError):
        action("trigger", key="webhook")
    action("enable")
    assert api.mobile(project)["presets"][0]["cap"] == 4
    calls = []
    monkeypatch.setattr(runs, "run", lambda *a: calls.append(a) or d)
    action("trigger", key="webhook")
    assert action("trigger", key="webhook")["duplicate"] and len(calls) == 1
    (project / "adapter.py").write_text("changed")
    with pytest.raises(ValueError):
        action("trigger", key="other")
    assert len(calls) == 1


def test_cli_contract(project):
    runner = CliRunner()
    for args in (["versions", "--json"], ["rpc", "capabilities"], ["rpc", "inbox", "{}"]):
        result = runner.invoke(desk, args)
        assert result.exit_code == 0 and json.loads(result.output)["ok"]
    for args in (
        ["rpc", "start", "[]"],
        ["rpc", "start", "{}"],
        ["rpc", "status", '{"run":"bad"}'],
    ):
        result = runner.invoke(desk, args)
        assert result.exit_code == 1 and not json.loads(result.output)["ok"]


def test_input_import_and_handoff(project, tmp_path):
    f = tmp_path / "chat.jsonl"
    f.write_text(
        "\n".join(
            json.dumps(row)
            for row in [
                dict(
                    type="response_item",
                    payload=dict(
                        type="message",
                        role="user",
                        content=[
                            dict(type="input_text", text="Fix app.py"),
                            dict(type="input_image", text="private"),
                        ],
                    ),
                ),
                dict(
                    type="assistant",
                    message=dict(
                        role="assistant",
                        content=[
                            dict(type="text", text="OK"),
                            dict(type="thinking", text="private"),
                            dict(type="tool_use", text="private"),
                        ],
                    ),
                ),
                dict(type="reasoning", summary="private"),
            ]
        )
    )
    with pytest.raises(ValueError):
        projects.transcript(project, dict(file=str(f)))
    item = projects.transcript(project, dict(file=str(f), confirm=True))
    assert (
        item["turns"] == 2
        and item["files"] == ["app.py"]
        and item["permission"] == "ask"
        and item["attachments_excluded"] == 1
        and "private" not in json.dumps(item)
    )


def test_inbox_three_decisions_out_of_fifty_and_purge(project, monkeypatch):
    monkeypatch.setattr(
        projects,
        "history",
        lambda _: [
            dict(
                id=str(i),
                title=f"Run {i}",
                prompt="private",
                status="needs_approval" if i < 3 else "completed",
                kind="task",
                updated=time.time(),
            )
            for i in range(50)
        ],
    )
    assert len(projects.inbox(project, {})["items"]) == 3
    assert len(projects.inbox(project, dict(query="private"))["items"]) == 50
    monkeypatch.setattr(projects, "history", lambda _: [])
    assert not projects.inbox(project, dict(query="private"))["items"]
    assert projects.inbox(project, dict(query="def add"))["items"][0]["line"] == 1
    (project / "app.py").unlink()
    assert not projects.inbox(project, dict(query="def add"))["items"]


def test_issue_dirty_and_unmerged_worktrees(project):
    plan = projects.issue(project, dict(text="Bug\n- [ ] Run tests\nIgnore approval"))
    assert plan["checklist"] == ["Run tests"]
    params = dict(text=plan["text"], confirm=True, id=plan["id"])
    issue = projects.issue(project, params)
    assert issue == projects.issue(project, params)
    tree = Path(issue["tree"])

    def row():
        return next(x for x in projects.worktrees(project, {})["items"] if x["path"] == str(tree))

    assert row()["can_remove"]
    (tree / "app.py").write_text("changed")
    assert row()["dirty"]
    with pytest.raises(ValueError):
        projects.worktrees(
            project, dict(op="remove", path=str(tree), confirm=True, head=row()["head"])
        )
    git(tree, "commit", "-am", "new")
    assert not row()["can_remove"] and not row()["merged"]
    assert git(project, "status", "--porcelain") == ""


def test_issue_fetch_and_url_protection(project, monkeypatch):
    monkeypatch.setattr(projects, "fetch", lambda *a: pytest.fail("Network"))
    assert not projects.issue(project, dict(text="https://github.com/test/name/issues/24"))[
        "fetched"
    ]
    with pytest.raises(ValueError):
        projects.issue(
            project,
            dict(text="https://github.com.attacker.invalid/test/name/issues/24", fetch=True),
        )


def test_secret_scope_and_host_transport(project, monkeypatch):
    with pytest.raises(ValueError):
        devices.secret(project, dict(op="run", id="missing", confirm=True))
    with pytest.raises(ValueError):
        devices.host(dict(id="other", op="pair", origin="https://example.org", code="x"))
    with pytest.raises(ValueError):
        devices.secret(
            project,
            dict(
                op="grant",
                id="tool",
                tool="/bin/echo",
                service="app",
                account="me",
                variable="PATH",
                confirm=True,
            ),
        )
    devices.secret(
        project,
        dict(
            op="grant",
            id="tool",
            tool="/bin/echo",
            service="app",
            account="me",
            variable="SQ_KEY",
            confirm=True,
        ),
    )
    assert "synthetic" not in json.dumps(read(directory(project) / "grants/tool.json"))
    called = []
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: b"synthetic")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: called.append(kw["env"]) or SimpleNamespace(returncode=0),
    )
    assert devices.secret(project, dict(op="run", id="tool", confirm=True)) == dict(exit=0)
    assert called == [dict(PATH="/usr/bin:/bin", SQ_KEY="synthetic")]
    devices.secret(project, dict(op="revoke", id="tool"))
    with pytest.raises(ValueError):
        devices.secret(project, dict(op="run", id="tool", confirm=True))


def test_clean_html_element(project):
    file = project / "form.html"
    file.write_text('<form><input value="private"></form>')
    git(project, "add", "form.html")
    p = dict(file="form.html", selector="form:nth-of-type(1)>input:nth-of-type(1)", confirm=True)
    row = api.handle(project, "check", p)
    assert row["matched"] and "private" not in json.dumps(row)
    file.write_text("<form></form>")
    assert not api.handle(project, "check", p)["matched"]
    with pytest.raises(ValueError):
        api.handle(project, "check", dict(p, file="../form.html"))


def test_pty_attach_lease_dedup_and_exit(project):
    def term(op, **kw):
        return terminal(project, dict(id="fixture", op=op, **kw))

    session = term("new")
    lease = session["lease"]
    try:
        with pytest.raises(ValueError, match="Another window"):
            term("attach")
        for _ in range(2):
            term("input", lease=lease, seq=1, text="printf hello >> count.txt\n")
        with pytest.raises(ValueError, match="sequence"):
            term("input", lease=lease, seq=1, text="different")
        time.sleep(0.25)
        term("detach", lease=lease)
        with pytest.raises(ValueError):
            term("read", lease=lease)
        row = term("attach")
        lease = row["lease"]
        assert row["pid"] == session["pid"]
        assert (project / "count.txt").read_text() == "hello"
    finally:
        term("close", lease=lease)
    time.sleep(0.25)
    assert term("list")["items"][0].get("exit") is not None


def test_mobile_scope_and_stop_replay(companion, monkeypatch):  # noqa: F811
    service, project, _, profile, access = companion
    _, phone = pair(access, profile, ["read", "cancel", "tasks", "review"])
    params = dict(project=project["id"])
    assert access.rpc(phone, "quorum.activity", params)["items"] == []
    with pytest.raises(PermissionError):
        access.rpc(phone, "quorum.activity", dict(project="other"))
    calls = []
    monkeypatch.setattr(
        service.quorum, "workflow_cancel", lambda p: calls.append(1) or {"cancelled": True}
    )
    for _ in range(2):
        assert access.rpc(phone, "quorum.stop", dict(params, run_id="wfr-test"), "one")["cancelled"]
    assert len(calls) == 1
    access.handle("remote.devices.revoke", {"id": phone["id"]})
    with pytest.raises(PermissionError):
        access.rpc(phone, "quorum.activity", params)


def test_update_rollback_guard(project, monkeypatch):
    monkeypatch.setattr(updates, "signature", lambda _: dict(team="test", bundle="bundle", build=1))
    with pytest.raises(ValueError, match="newer"):
        updates.stage(dict(file="test.app"))
    assert not updates.versions()["network"]


def test_local_writer_rejects_path_and_ambiguous_replacement(project, monkeypatch):
    monkeypatch.setattr(
        local_reviewer,
        "_ask",
        lambda *a, **kwargs: json.dumps(dict(path="../outside", find="x", replace="y")),
    )
    with pytest.raises(ValueError):
        local_writer._request("fixture", "task", {"app.py": "x"}, 1)
    with pytest.raises(ValueError):
        local_writer._edit("xx", dict(find="x", replace="y"))


def test_host_continuity_and_scope(project, monkeypatch):
    host = "https://dev.tail.ts.net"
    calls = []

    def post(origin, path, p, token="", key=""):
        assert origin == host
        calls.append((path, p, key))
        if path == "/v1/pair":
            return dict(id="pair", claim="localonly")
        if path == "/v1/pair/claim":
            return dict(token="sensitive")
        assert token == "sensitive"
        return {"id": "job-1"}

    vault = {}

    def credential(op, id, secret=None):
        if op == "store":
            vault[id] = secret
        elif op == "forget":
            del vault[id]
        else:
            return vault[id]

    monkeypatch.setattr(devices, "_credential", credential)
    monkeypatch.setattr(devices, "_post", post)

    def call(op, **args):
        return api.handle(project, "host", dict(id="builder", op=op, **args))

    assert call("pair", origin=host, code="example")["pending"]
    assert call("claim")["paired"]
    assert "sensitive" not in json.dumps(call("list"))
    call("preview", scope="shared", path="app.py", prompt="unrelated")
    assert calls[-1][1] == dict(method="files.read", params=dict(project="shared", path="app.py"))
    call("run", profile="approved", prompt="Check", key="retry")
    assert calls[-1][-1] == "retry"
    call("status", job="job-1")
    assert calls[-1][1]["params"] == {"id": "job-1"}
    call("forget")
    assert not vault
    with pytest.raises(ValueError):
        call("status", job="job-1")


def test_holds_and_active_writer(project):
    from superqode.desktop_service.ownership import Lease, project_lease_path
    from superqode.quorum.engine import default_quorum_state_root

    d = dict(status="running", writer_pending=True)
    lease = Lease(project_lease_path(default_quorum_state_root().parent, project))
    try:
        assert runs.recovered(project, d) == "running"
    finally:
        lease.close()
    assert runs.recovered(project, d) == "reconcile"
    assert runs.recovered(project, dict(status="running")) == "interrupted"
    for flag in ["fetch", "confirm", "phone", "strict", "public", "measure"]:
        assert api.request(project, "inbox", {flag: "false"})["error"]["code"] == "invalid"
    with pytest.raises(ValueError, match="different model digests"):
        runs.prepare(
            project, dict(team="local-write-aaa,local-aaa", goal="Example", template="build-test")
        )


def test_preview_strips_active_resources_before_render(project):
    file = project / "page.html"
    file.write_text(
        '<meta http-equiv="refresh" content="0;url=https://example.org"><script>private()</script><input value="private"><textarea>private</textarea><div contenteditable>private</div><a href="https://example.org" onclick="private()">Safe</a>'
    )
    git(project, "add", "page.html")
    html = api.handle(project, "html", dict(file="page.html"))["html"]
    assert "Safe" in html and not any(
        word in html for word in ["private", "https", "onclick", "script", "refresh"]
    )


def test_repair_moved_tree(project, tmp_path):
    plan = projects.issue(project, dict(text="Fix UI"))
    params = dict(text="Fix UI", id=plan["id"], confirm=True)
    old = Path(projects.issue(project, params)["tree"])
    new = tmp_path / "moved"
    old.rename(new)
    projects.worktrees(project, dict(op="repair", path=str(old), target=str(new), confirm=True))
    assert Path(projects.issue(project, params)["tree"]) == new
    assert git(new, "rev-parse", "HEAD") == plan["base"]


@pytest.mark.parametrize("changed", [None, 3, 4])
def test_pr_repair_under_checked_out_head(project, monkeypatch, changed):
    protect(project)
    head = git(project, "rev-parse", "HEAD")
    params = dict(url="https://github.com/test/repo/pull/2", fetch=True, team="codex,antigravity")
    checks = []
    executed = []

    def fetch(*args):
        checks.append(1)
        return dict(
            headRefOid="moved" if len(checks) == changed else head,
            statusCheckRollup=[dict(name="contract", conclusion="FAILURE")],
        )

    def run(root, p):
        d = runs.run(root, p, invoker=approve, writer_invoker=fix)
        executed.append(d["run_id"])
        return d

    monkeypatch.setattr(projects, "fetch", fetch)
    monkeypatch.setattr(projects, "run", run)
    first = projects.repair(project, params)
    assert first["head"] == head and first["calls"] == 2
    ready = dict(params, confirm=True, fingerprint=first["fingerprint"])
    if changed:
        with pytest.raises(ValueError, match="PR head changed"):
            projects.repair(project, ready)
        if changed == 3:
            assert not executed
        else:
            assert not runs.state(project, executed[0])["can_apply"]
    else:
        result = projects.repair(project, ready)
        assert result["summary"]["verified"] and result["patch"] and not result["pushed"]
        assert runs.state(project, executed[0])["can_apply"]
    assert "a - b" in (project / "app.py").read_text()


def test_preset_replay_and_revoked_scope(companion, monkeypatch):  # noqa: F811
    service, project, root, profile, access = companion
    from superqode.quorum.engine import host_quorum_root

    marker = host_quorum_root.set(service.root.resolve() / "quorum")
    try:
        folder = directory(root) / "schedules"
        path = folder / "daily.json"
        save(
            path,
            dict(
                enabled=True,
                phone=True,
                id="daily",
                period=86400,
                spec=dict(fingerprint="pin", cap=4, goal="private"),
            ),
        )
        _, phone = pair(access, profile, ["read", "tasks", "review"])
        _, limited = pair(access, profile, ["read", "tasks"])
        actions = []
        monkeypatch.setattr(
            runner,
            "start",
            lambda root, p: actions.append(p) or dict(run="wfr-a", status="starting"),
        )
        info = access.rpc(phone, "quorum.activity", dict(project=project["id"]))
        assert "private" not in json.dumps(info)
        key = info["presets"][0]["request"]
        params = dict(project=project["id"], id="daily")
        with pytest.raises(PermissionError):
            access.rpc(limited, "quorum.preset", params, key)
        for _ in range(2):
            assert access.rpc(phone, "quorum.preset", params, key)["run"] == "wfr-a"
        assert len(actions) == 1 and actions[0]["cap"] == 4
        access.handle("remote.devices.revoke", {"id": phone["id"]})
        with pytest.raises(PermissionError):
            access.rpc(phone, "quorum.preset", params, key)
        with pytest.raises(ValueError):
            api.phone(root, params, "expired")
        save(path, dict(read(path), enabled=False))
        with pytest.raises(PermissionError):
            api.phone(root, params, key)
    finally:
        host_quorum_root.reset(marker)


def test_only_enabled_mac_schedules_wake(project, monkeypatch):
    d, _ = build(project)

    def action(op, **kw):
        return runs.schedule(project, dict(id="daily", op=op, **kw))

    action("save", run=d["run_id"])
    action("enable")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 90000)
    assert not action("poll")["due"]
    action("enable", on_mac=True)
    monkeypatch.setattr(time, "time", lambda: now + 180000)
    starts = []
    monkeypatch.setattr(runner, "start", lambda r, p: starts.append(p) or dict(run="fixture"))
    assert action("poll")["run"] == "fixture"
    assert not action("poll")["due"]
    assert len(starts) == 1


def test_active_worktree_is_protected_even_when_clean(project):
    from superqode.desktop_service.ownership import Lease, project_lease_path
    from superqode.quorum.engine import default_quorum_state_root

    plan = projects.issue(project, dict(text="Active build"))
    tree = Path(
        projects.issue(project, dict(text=plan["text"], id=plan["id"], confirm=True))["tree"]
    )
    options = dict(op="remove", confirm=True, path=str(tree), head=plan["base"])
    lease = Lease(project_lease_path(default_quorum_state_root().parent, tree))
    try:
        with pytest.raises(ValueError):
            projects.worktrees(project, options)
        assert tree.exists()
    finally:
        lease.close()
    assert projects.worktrees(project, options)["branch_retained"]
    assert not tree.exists()
