import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from click.testing import CliRunner

from superqode.commands.quorum import quorum
from superqode.desktop_service.service import DesktopService
from superqode.gauge.runners import seal_tests
from superqode.quorum.superagentos import _install_patch, probe_guest_agents
from superqode.quorum.workflow import (
    apply_workflow,
    default_workflow_config,
    run_workflow,
    workflow_config_from_dict,
    workflow_preflight,
)
from superqode.sandbox.superagentos import (
    SuperagentOSBackend,
    SuperagentOSError,
    Cancelled,
    project_bundle,
)
from saos_control import control  # noqa: F401
from test_quorum_workflow import _init_repo, _git, _write_verify_setup


def config(**options):
    return default_workflow_config(
        execution_target="superagentos",
        superagentos={"machine": "dev", **options},
        reviewers=["grok", "antigravity"],
        serial_reviewers=False,
    )


def test_guest_inventory_checks_the_requested_cli_without_vendor_auth(monkeypatch):
    monkeypatch.setattr(
        SuperagentOSBackend, "status", lambda *_: {"power": "running", "network": "nat"}
    )

    def check(_self, machine, args, **_):
        assert machine == "dev"
        name = args[3]
        assert args == ["saos", "ready", "--agent", name, "--json"]
        checks = [
            {"name": "bash", "status": "ok"},
            {"name": "git", "status": "ok"},
            {"name": "gh", "status": "missing", "required": False},
            {"name": name, "status": "missing" if name == "claude" else "ok"},
            {"name": name + ".auth", "status": "unchecked", "required": False},
        ]
        if name == "grok":
            checks.append({"name": "grok.credentials", "status": "unavailable"})
        ready = name in {"agy", "codex"}
        return {"exit_code": int(not ready), "stdout": json.dumps(dict(ready=ready, checks=checks))}

    monkeypatch.setattr(SuperagentOSBackend, "exec", check)
    rows = {row["id"]: row for row in probe_guest_agents("dev")["agents"]}
    assert rows["antigravity"]["installed"] and rows["codex"]["ready"]
    assert rows["claude"]["status"] == "not_installed" and not rows["claude"]["installed"]
    assert rows["grok"]["installed"] and rows["grok"]["status"] == "needs_login"
    assert not rows["grok"]["ready"]


def test_streaming_and_matching(control):
    guest = SuperagentOSBackend()
    events = []
    result = guest.exec("dev", ["stream"], on_event=lambda *args: events.append(args))
    assert result["stdout"] == "aé" and result["stderr"] == "diagnostic"
    assert events[0] == ("progress", {"phase": "started"})
    assert b"".join(data for name, data in events if name == "stdout") == "aé".encode()
    with pytest.raises(SuperagentOSError, match="ID"):
        guest.exec("dev", ["wrong-id"])


@pytest.mark.parametrize("loose", ["socket", "dir", "file", "owner", "link"])
def test_security(control, loose, monkeypatch):
    if loose == "socket":
        control.path.chmod(0o640)
    elif loose == "dir":
        control.root.chmod(0o750)
    elif loose == "owner":
        monkeypatch.setattr("os.getuid", lambda: 500000)
    else:
        path = control.root / "other"
        if loose == "link":
            path.symlink_to(control.path)
        else:
            path.touch(mode=0o600)
        monkeypatch.setenv("SAOS_MAC_CONTROL_SOCK", str(path))
    with pytest.raises(SuperagentOSError, match="Unsafe"):
        SuperagentOSBackend().ping()
    assert not control.requests


@pytest.mark.parametrize("cancel", [True, False])
def test_close_on_timeout_or_cancellation(control, cancel):
    stop = threading.Event()
    backend = SuperagentOSBackend(timeout=3 if cancel else 0.2, cancel_event=stop)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(backend.exec, "dev", ["wait"])
        assert control.started.wait(1)
        if cancel:
            stop.set()
        with pytest.raises(Cancelled if cancel else TimeoutError):
            future.result(timeout=2)
        assert control.disconnected.wait(1)


def test_manifest_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "Library/Application Support/SuperagentOS"
    machine = home / "Machines/dev"
    machine.mkdir(parents=True)
    (machine / "machine.json").write_text('{"name":"Debian","token":"hidden"}')
    other = home / "Machines/broken"
    other.mkdir()
    (other / "machine.json").write_text("{")
    (home / "Machines/link").symlink_to(machine)
    service = DesktopService(root=tmp_path / "desktop")
    try:
        data = service.dispatch("quorum.superagentos.machines", {})
        assert not data["connected"] and not data["control_socket_available"]
        assert data["installed_machines"] == [dict(name="Debian", id="dev", power="unknown")]
        assert "v0.2.0" in data["guidance"]
    finally:
        service.close()


def test_preflight_no_host_fallback(control, tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "project")
    monkeypatch.setattr(
        "superqode.quorum.adapters.verify_subscription_route", lambda *_: pytest.fail("host")
    )
    control.machine.update(power="stopped")
    assert "Start" in workflow_preflight(repo, config())["blockers"][0]
    assert (
        "nat"
        in workflow_preflight(repo, config(network_mode="nat", auto_start=True))["blockers"][0]
    )
    assert not any(r["op"] == "start" for r in control.requests)
    control.missing.add("agy")
    info = workflow_preflight(repo, config(auto_start=True))
    assert control.machine["power"] == "running"
    route = next(r for r in info["routes"] if r["id"] == "antigravity")
    assert not route["available"] and "saos agent run agy -- login" in route["reason"]
    with pytest.raises(ValueError, match="saos setup"):
        run_workflow(repo, config(), "task", state_root=tmp_path / "state")
    assert not control.archives


@pytest.mark.parametrize(
    "bad",
    [
        {"network_mode": "auto"},
        {"space": "../escape"},
        {"machine": "-x"},
        {"verifier_isolation": "host"},
        {"auto_start": "false"},
    ],
)
def test_config(bad):
    with pytest.raises(ValueError):
        config(**bad)
    assert workflow_config_from_dict(config().to_dict()) == config()
    assert default_workflow_config().execution_target == "local"


def test_archive_and_patch_reject_links(tmp_path):
    root = _init_repo(tmp_path / "repo")
    (root / "leak").symlink_to(root / "app.py")
    with pytest.raises(ValueError, match="symlink"):
        project_bundle(root)
    for name, mode in [(".env", "100644"), ("linked", "120000"), ("../escape", "100644")]:
        patch = f"diff --git a/{name} b/{name}\nnew file mode {mode}\n--- /dev/null\n+++ b/{name}\n@@ -0,0 +1 @@\n+payload\n"
        with pytest.raises(ValueError):
            _install_patch(root, patch, "HEAD")
        assert not (root / name).exists()


@pytest.mark.parametrize("mode", ["overlay_fork", "ephemeral_vm"])
def test_guest_workflow(control, tmp_path, monkeypatch, mode):
    root = _init_repo(tmp_path / "project")
    state = tmp_path / "state"
    _write_verify_setup(root, breaking=False)
    with (root / "adapter.py").open("a") as file:
        file.write("import sys\nprint('passed check')\nprint('diagnostic',file=sys.stderr)\n")
    seal_tests(root, ["adapter.py"], actor="pytest")
    for name in [".env", ".env.local", "private.key", "credentials.json", "auth.json"]:
        (root / name).write_text("HOST_SECRET")
    _git(
        root,
        "add",
        "adapter.py",
        ".env",
        ".env.local",
        "private.key",
        "credentials.json",
        "auth.json",
    )
    _git(root, "commit", "-m", "sealed check")
    for var in ["OPENAI_API_KEY", "XAI_API_KEY", "GOOGLE_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"]:
        monkeypatch.setenv(var, "HOST_SECRET")
    progress = []
    control.reject_once = mode == "overlay_fork"
    result = run_workflow(
        root,
        config(verifier_isolation=mode),
        "Fix add",
        state_root=state,
        progress=lambda p: progress.append(json.loads(json.dumps(p))),
    )
    assert result["status"] == "completed", (
        result["reason"],
        result["stages"][-1].get("verification"),
    )
    assert result["verified"] and result["can_apply"]
    assert "a - b" in (root / "app.py").read_text()
    assert all(sorted(files) == ["adapter.py", "app.py"] for files in control.archives)
    assert "HOST_SECRET" not in json.dumps(control.requests)
    assert {c for c, *_ in control.agents} == {"codex", "grok", "agy"}
    for client, flags, space, machine in control.agents:
        if space == "quorum":
            assert client == "codex" and "workspace-write" in flags
        else:
            assert {"codex": "read-only", "grok": "plan", "agy": "plan"}[client] in flags
    assert control.destroyed == (["disposable"] if mode == "ephemeral_vm" else [])
    if mode == "ephemeral_vm":
        assert any(m == "disposable" for *_, m in control.agents)
    else:
        assert not [
            p.name for p in (control.root / "dev").iterdir() if p.name.startswith("review-")
        ]
        assert not list((control.root / "dev" / ".tmp").glob("sq-check-*"))
    assert any(p["agents"]["codex"]["state"] == "building" for p in progress)
    assert result["superagentos"]["saos_run_ids"] and result["superagentos"]["saos_traces"]
    assert sum(s["calls"] for s in result["agents"].values()) == result["provider_calls"]
    events = result["collaboration_events"]
    assert {
        "proposal",
        "vote",
        "frozen_diff",
        "request",
        "response",
        "checkpoint",
        "saos_exec",
        "verification",
    } <= {e["action"] for e in events}
    assert any(
        "passed check" in e.get("stdout", "") and "diagnostic" in e["stderr"] for e in events
    )
    if control.reject_once:
        assert control.writes == 2 and any(e.get("location") == "app.py:2" for e in events)
    trace = state / result["repo_id"] / result["run_id"] / "supertrace.json"
    assert json.loads(trace.read_text())["collaboration_events"] == events
    with pytest.raises(ValueError):
        apply_workflow(root, result["run_id"], "wrong", state_root=state)
    apply_workflow(root, result["run_id"], result["candidate_digest"], state_root=state)
    assert "a + b" in (root / "app.py").read_text()
    assert json.loads(trace.read_text())["collaboration_events"][-1]["action"] == "applied"


def test_vm_test_template_passes_frozen_results_and_per_agent_flags(control, tmp_path):
    root = _init_repo(tmp_path / "sample")
    _write_verify_setup(root, breaking=False)
    with (root / "adapter.py").open("a") as out:
        out.write("print('private-verification-output')\n")
    seal_tests(root, ["adapter.py"], actor="pytest")
    _git(root, "add", "adapter.py")
    _git(root, "commit", "-m", "baseline")
    cfg = default_workflow_config(
        execution_target="superagentos",
        superagentos={"machine": "dev"},
        reviewers=["grok", "antigravity"],
        checks_only=True,
        agent_options={
            "grok": {"model": "grok-4.7-build-fast", "reasoning_effort": "low"},
            "codex": {"reasoning_effort": "medium"},
            "antigravity": {"reasoning_effort": "high"},
        },
    )
    result = run_workflow(root, cfg, "Fix add", state_root=tmp_path / "state")
    assert result["verified"] and result["can_apply"], result["reason"]
    assert result["agents"]["grok"]["reasoning_effort"] == "low"
    for client, flags, *_ in control.agents:
        if client == "grok":
            assert flags[:4] == ["--model", "grok-4.7-build-fast", "--reasoning-effort", "low"]
        elif client == "agy":
            assert flags[:2] == ["--effort", "high"]
        elif client == "codex":
            assert flags[:3] == ["exec", "-c", 'model_reasoning_effort="medium"']
    events = result["collaboration_events"]
    checks = [e for e in events if e["action"] == "build_checks"]
    assert len(checks) == 1
    assert checks[0]["candidate_digest"] == result["candidate_digest"]
    assert [e["stage"] for e in events if e["action"] == "check_output"] == ["build", "verify"]
    requests = [
        e
        for e in events
        if e["stage"] == "build" and e["action"] == "request" and e["member"] != "codex"
    ]
    assert {e["member"] for e in requests} == {"grok", "antigravity"}
    for request in requests:
        assert checks[0]["verification"]["proof_digest"] in request["prompt"]
        assert "adapter.py" in request["prompt"] and "Protected paths" in request["prompt"]
        assert "Shell commands are unavailable" in request["prompt"]
        assert "private-verification-output" not in request["prompt"]


def test_rpc_live_and_cli(control, tmp_path, monkeypatch):
    root = _init_repo(tmp_path / "project")
    monkeypatch.chdir(root)
    runner = CliRunner()
    preview = runner.invoke(
        quorum,
        [
            "preview",
            "--team",
            "codex,grok,antigravity",
            "--goal",
            "Fix add",
            "--target",
            "superagentos",
            "--saos-machine",
            "dev",
            "--saos-space",
            "quorum",
            "--saos-verifier-isolation",
            "overlay_fork",
            "--json",
        ],
    )
    assert preview.exit_code == 0, preview.output
    assert json.loads(preview.output)["execution_target"] == "superagentos"
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        project = svc.open_project(str(root))["id"]
        assert svc.dispatch("quorum.superagentos.status", {})["app_version"] == "0.2.0"
        assert svc.dispatch("quorum.superagentos.machines", {})["machines"] == [control.machine]
        args = dict(project=project, run_id="wfr-guest")
        control.hold = True
        with ThreadPoolExecutor() as pool:
            future = pool.submit(
                svc.dispatch,
                "quorum.workflow.run",
                dict(
                    args,
                    task="Fix add",
                    execution_target="superagentos",
                    superagentos={"machine": "dev"},
                    reviewers=["grok", "antigravity"],
                    phases=["plan"],
                ),
            )
            try:
                assert control.started.wait(5)
                live = svc.dispatch("quorum.workflow.status", args)
                assert live["progress"]["agents"]["codex"]["state"] == "planning"
                assert live["supertrace"]["execution_target"] == "superagentos"
            finally:
                control.release.set()
            assert future.result()["status"] == "completed"
        assert svc.dispatch("quorum.workflow.status", args)["supertrace"]["collaboration_events"]
    finally:
        svc.close()


def test_dispose_on_error(control, tmp_path):
    root = _init_repo(tmp_path / "project")
    _write_verify_setup(root, breaking=False)
    seal_tests(root, ["adapter.py"], actor="pytest")
    _git(root, "add", "adapter.py")
    _git(root, "commit", "-m", "checks")
    control.fail_check = True
    result = run_workflow(
        root, config(verifier_isolation="ephemeral_vm"), "Fix", state_root=tmp_path / "state"
    )
    assert result["status"] == "paused" and not result["can_apply"]
    assert control.destroyed == ["disposable"]


def test_read_only_violation(control, tmp_path):
    control.mutate_reader = True
    result = run_workflow(
        _init_repo(tmp_path / "repo"), config(), "Fix", state_root=tmp_path / "state"
    )
    assert result["status"] == "paused" and "read-only" in result["reason"]
    assert not control.writes


@pytest.mark.parametrize(
    ("lead", "client", "flag"),
    [
        ("codex", "codex", "workspace-write"),
        ("antigravity", "agy", "--output-format"),
        ("grok", "grok", "bypassPermissions"),
        ("claude", "claude", "acceptEdits"),
        ("superqode", "superqode", "build"),
    ],
)
def test_only_chosen_lead_can_write(control, tmp_path, lead, client, flag):
    root = _init_repo(tmp_path / "project")
    reviewers = [name for name in ("claude", "superqode", "grok") if name != lead][:2]
    cfg = default_workflow_config(
        builder=lead,
        reviewers=reviewers,
        phases=["build"],
        execution_target="superagentos",
        superagentos={"machine": "dev"},
    )
    run = run_workflow(root, cfg, "Fix", state_root=tmp_path / "state")
    assert run["can_apply"] and not run["applied"], run["reason"]
    assert control.writes == 1
    writer, *readers = control.agents
    assert writer[0] == client and flag in writer[1] and writer[2] == "quorum"
    assert "--sandbox" not in writer[1] or client == "codex"
    assert {item[0] for item in readers} == set(reviewers)
    for name, flags, space, _ in readers:
        assert space.startswith("review-")
        assert "plan" in flags


def test_dispose_on_cancellation(control, tmp_path):
    root = _init_repo(tmp_path / "project")
    stop = threading.Event()
    control.wait_for_verifier = True
    with ThreadPoolExecutor() as pool:
        future = pool.submit(
            run_workflow,
            root,
            config(verifier_isolation="ephemeral_vm"),
            "Fix",
            state_root=tmp_path / "state",
            cancel_event=stop,
        )
        try:
            assert control.started.wait(8)
        finally:
            stop.set()
        result = future.result(timeout=4)
    assert result["status"] == "paused" and not result["can_apply"]
    assert control.disconnected.wait(1)
    assert control.destroyed == ["disposable"]


def test_no_secret_env_or_privacy_override(control, tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="locale"):
        SuperagentOSBackend().exec("dev", ["echo"], env={"OPENAI_API_KEY": "do-not-send"})
    monkeypatch.setenv("SUPERQODE_QUORUM_NETWORK", "deny")
    root = _init_repo(tmp_path / "project")
    assert workflow_preflight(root, config(auto_start=True))["blockers"]
    with pytest.raises(ValueError, match="network"):
        run_workflow(root, config(), "Fix", state_root=tmp_path / "state")
    assert not control.requests


def test_cli_workflow_run_and_explicit_apply(control, tmp_path, monkeypatch):
    root = _init_repo(tmp_path / "project")
    monkeypatch.chdir(root)
    monkeypatch.setenv("SUPERQODE_HOME", str(tmp_path / "home"))
    runner = CliRunner()
    assert (
        runner.invoke(quorum, ["workflow", "init", "--reviewers", "grok,antigravity"]).exit_code
        == 0
    )
    params = [
        "--target",
        "superagentos",
        "--saos-machine",
        "dev",
        "--saos-space",
        "quorum",
        "--saos-verifier-isolation",
        "ephemeral_vm",
        "--json",
    ]
    preview = runner.invoke(quorum, ["workflow", "preview", *params])
    assert preview.exit_code == 0 and json.loads(preview.output)["superagentos"]["machine"] == "dev"
    response = runner.invoke(quorum, ["workflow", "run", "--task", "Fix addition", *params])
    assert response.exit_code == 0, response.output
    state = json.loads(response.output)
    assert state["can_apply"] and "a - b" in (root / "app.py").read_text()
    assert control.destroyed == ["disposable"]
    apply = runner.invoke(
        quorum, ["workflow", "apply", state["run_id"], "--candidate", state["candidate_digest"]]
    )
    assert apply.exit_code == 0 and "a + b" in (root / "app.py").read_text()


def test_credential_overrides_block_before_upload(control, tmp_path):
    root = _init_repo(tmp_path / "repo")
    _write_verify_setup(root, breaking=False)
    with (root / ".superqode/verify.yaml").open("a") as config_file:
        config_file.write("target:\n  env:\n    OPENAI_API_KEY: LOCAL_VALUE\n")
    with pytest.raises(ValueError, match="credential overrides"):
        run_workflow(root, config(), "Fix", state_root=tmp_path / "state")
    assert not control.archives and "LOCAL_VALUE" not in json.dumps(control.requests)


def test_resume_uses_saved_guest_checkpoint(control, tmp_path):
    root = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    control.mutate_reader = True
    paused = run_workflow(root, config(), "Fix", state_root=state)
    assert paused["status"] == "paused"
    control.mutate_reader = False
    completed = run_workflow(
        root, config(), "Fix", state_root=state, run_id=paused["run_id"], resume=True
    )
    assert completed["status"] == "completed", completed["reason"]
    assert len(control.archives) == 1 and completed["resume_count"] == 1
    assert completed["superagentos"]["checkpoints"][0] == paused["superagentos"]["checkpoints"][0]
    assert any(e["action"] == "resumed" for e in completed["collaboration_events"])


def test_real_v061_paging_fresh_space_and_fork_cleanup(control, tmp_path):
    root = _init_repo(tmp_path / "project")
    state = tmp_path / "state"
    # Preflight must pass for a brand-new space name that does not exist yet.
    fresh = config(space="fresh-space")
    pre = workflow_preflight(root, fresh)
    assert not pre["blockers"] and all(r["available"] for r in pre["routes"])
    # Exercise >64 KiB stdout pagination via `saos output` and deferred fork cleanup
    # when a parallel reviewer briefly holds SuperagentOS usage.lock.
    control.large_proposal = True
    control.busy_unmount_once = True
    cfg = default_workflow_config(
        phases=["plan"],
        execution_target="superagentos",
        superagentos={"machine": "dev", "space": "fresh-space"},
        reviewers=["grok", "antigravity"],
        serial_reviewers=False,
    )
    result = run_workflow(root, cfg, "Plan changes", state_root=state)
    assert result["status"] == "completed", result["reason"]
    assert control.exec_timeouts and all(1 <= t <= 86400 for t in control.exec_timeouts)
    assert any(r["params"].get("argv", [])[:2] == ["saos", "output"] for r in control.requests)
    # Full >64 KiB proposal output must survive pagination into the lead synthesizer prompt.
    assert any("END_LARGE_PROPOSAL" in " ".join(flags) for _, flags, _, _ in control.agents)
    # Every read-only review-* overlay fork must be unmounted and deleted.
    leftovers = [p.name for p in (control.root / "dev").iterdir() if p.name.startswith("review-")]
    assert not leftovers and control.deleted_spaces
    assert not list((control.root / "dev" / ".tmp").glob("sq-check-*"))
