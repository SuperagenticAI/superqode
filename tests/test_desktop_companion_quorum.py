"""Paired-device flows through the actual Companion boundary, without network or vendor calls."""

import json
import threading

import pytest
import yaml

from saos_control import control  # noqa: F401
from test_desktop_companion import companion, enable_remote, pair, pair_opt_in  # noqa: F401
from test_desktop_service import desktop, wait_job  # noqa: F401
from test_desktop_thread_spaces import guest  # noqa: F401
from test_quorum_release import approve, fix
from test_quorum_workflow import _ballot, _plan_config

from superqode.desktop_service import remote_quorum as mobile
from superqode.desktop_service.remote_access import DEFAULT_PERMISSIONS
from superqode.quorum import workflow
from superqode.quorum.factory_preset import save_factory_preset, import_factory_to_quorum_config

PERMISSIONS = ["read", "tasks", "review", "approve", "cancel"]
LAUNCH = dict(task="Correct the operator", template="build", builder="codex", reviewers=["grok"])
VM = dict(machine="dev", network_mode="offline", auto_start=False)
THREAD = dict(
    guest_agent="codex", prompt="Continue", execution_target="superagentos", superagentos=VM
)


def phone(guest, permissions=PERMISSIONS):
    access = enable_remote(guest.service)
    profile = access.handle(
        "remote.profiles.save",
        dict(
            project=guest.project,
            name="Development",
            harness="core",
            provider="ollama",
            model="fixture",
            local_only=False,
        ),
    )
    _, device = pair(access, profile, permissions)
    return access, device, profile["id"]


@pytest.mark.parametrize("method", [*mobile.READS, *mobile.WRITES])
def test_device_project_grant_and_fields(companion, method):
    _, project, _, profile, access = companion
    _, device = pair(access, profile, PERMISSIONS)
    with pytest.raises(PermissionError):
        access.rpc(device, method, {"project": "other"}, "denied")
    with pytest.raises(PermissionError):
        access.rpc(device, method, {}, "missing")
    with pytest.raises(ValueError, match="Unsupported"):
        access.rpc(device, method, {"project": project["id"], "extra": True}, "extra")


@pytest.mark.parametrize("method", [*mobile.WRITES, "quorum.stop"])
def test_permission_and_key_required(companion, method):
    _, project, _, profile, access = companion
    args = {"project": project["id"]}
    _, read_only = pair(access, profile, ["read"])
    with pytest.raises(PermissionError):
        access.rpc(read_only, method, args, "read-only")
    _, full = pair(access, profile, PERMISSIONS)
    with pytest.raises(ValueError, match="idempotency"):
        access.rpc(full, method, args)


def test_default_pair_can_launch_without_granting_review(companion, monkeypatch):
    service, project, _, profile, access = companion
    _, device = pair(access, profile)
    catalog = access.rpc(device, "companion.catalog", {})
    assert catalog["features"]["quorum_workflows_tasks_only"]
    assert catalog["features"]["quorum_workflow_continue"]
    assert catalog["permissions"] == sorted(DEFAULT_PERMISSIONS)
    assert "review" not in catalog["permissions"]
    queued = []
    monkeypatch.setattr(service, "_background", queued.append)
    monkeypatch.setattr(service.quorum, "routes", ready_seats)
    args = dict(project=project["id"])
    receipt = access.rpc(device, "quorum.workflow.run", dict(args, **LAUNCH), "launch")
    assert receipt["running"] and len(queued) == 1
    for method in ("quorum.delete", "quorum.preset", "review.stage"):
        with pytest.raises(PermissionError):
            access.rpc(device, method, args, "denied")


def test_mac_device_permissions_are_local_and_effective_on_refresh(companion):
    service, _, _, profile, access = companion
    _, device = pair(access, profile)
    _, second = pair(access, profile)
    method = "remote.devices.permissions"
    request = dict(id=device["id"], permissions=["tasks", "review", "tasks"])
    with pytest.raises(PermissionError):
        access.rpc(device, method, request, "local-only")
    for invalid in (["bad"], ["tasks", {}], None, "tasks"):
        with pytest.raises(ValueError):
            service.dispatch(method, dict(request, permissions=invalid))
    updated = service.dispatch(method, request)
    assert updated["id"] == device["id"] and "token_hash" not in updated
    assert updated["permissions"] == ["read", "review", "tasks"]
    assert access.rpc(device, "companion.catalog", {})["permissions"] == updated["permissions"]
    assert access.rpc(second, "companion.catalog", {})["permissions"] == sorted(DEFAULT_PERMISSIONS)
    assert (
        len(
            service._all(
                "SELECT seq FROM companion_audit WHERE device=? AND action='permissions'",
                (device["id"],),
            )
        )
        == 1
    )
    with pytest.raises(ValueError, match="changed"):
        service.dispatch(method, dict(request, expected_permissions=sorted(DEFAULT_PERMISSIONS)))
    assert service.dispatch(method, dict(request, permissions=[]))["permissions"] == ["read"]
    access.handle("remote.devices.revoke", {"id": device["id"]})
    with pytest.raises(ValueError, match="active"):
        service.dispatch(method, request)
    service._write("UPDATE companion_devices SET expires=0 WHERE id=?", (second["id"],))
    with pytest.raises(ValueError, match="active"):
        service.dispatch(method, dict(request, id=second["id"]))


def test_session_only_device_and_local_only_profile(companion):
    service, project, _, profile, access = companion
    session_device = pair_opt_in(access)
    access.config["session_devices"] = [session_device["id"]]
    request = dict(project=project["id"])
    for method in mobile.READS:
        with pytest.raises(PermissionError):
            access.rpc(session_device, method, request)
    service._write(
        "INSERT INTO local_model_bindings VALUES(?,?,?,?,?)",
        (project["id"], "core", "ollama", "fixture", "http://127.0.0.1:11434/v1"),
    )
    local = access.handle("remote.profiles.save", {**profile, "local_only": True})
    _, device = pair(access, local, PERMISSIONS)
    with pytest.raises(PermissionError):
        access.rpc(device, "tasks.start", dict(THREAD, profile=local["id"]), "guest")
    with pytest.raises(PermissionError):
        access.rpc(device, "quorum.workflow.run", dict(request, **LAUNCH), "launch")
    with pytest.raises(PermissionError):
        access.rpc(device, "quorum.workflow.resume", dict(request, run_id="wfr-test"), "resume")
    with pytest.raises(PermissionError):
        access.rpc(
            device,
            "quorum.workflow.continue",
            dict(request, run_id="wfr-test", resume_count=0),
            "continue",
        )


def test_machine_readiness_no_start_or_path(guest):
    access, device, _ = phone(guest)
    args = dict(project=guest.project)
    guest.control.machine.update(name="/private/host", power="stopped")
    result = access.rpc(device, "quorum.superagentos.machines", args)
    assert result == dict(
        connected=True, machines=[dict(id="dev", name="dev", network="offline", power="stopped")]
    )
    check = "quorum.superagentos.agent_check"
    with pytest.raises(ValueError):
        access.rpc(device, check, dict(args, machine="dev"))
    assert guest.control.machine["power"] == "stopped"
    guest.control.machine["power"] = "running"
    guest.control.missing.add("codex")
    statuses = access.rpc(device, check, dict(args, machine="dev"))
    assert [a["id"] for a in statuses["agents"]] == list(mobile.AGENTS)
    assert not statuses["agents"][0]["ready"]
    assert "login_cmd" not in json.dumps(statuses)
    for members in ([], ["unknown"], ["codex", "codex"], "codex"):
        with pytest.raises(ValueError):
            access.rpc(device, check, dict(args, machine="dev", members=members))


def test_guest_turn_followup_and_review(guest):
    access, device, profile = phone(guest)
    guest.write = lambda tree: (tree / "app.py").write_text("from guest\n")
    params = dict(THREAD, profile=profile)
    first = access.rpc(device, "tasks.start", params, "first")
    assert first == access.rpc(device, "tasks.start", params, "first")
    job = wait_job(guest.service, first["id"], timeout=25)
    assert job["status"] == "completed", job
    detail = access.rpc(device, "jobs.get", {"id": job["id"]})
    assert detail["guest"] == dict(
        machine="dev", name="Debian", network_mode="offline", agent="codex"
    )
    assert detail["result"]["superagentos"]["has_changes"]
    assert access.rpc(device, "jobs.list", {})[0]["guest"] == detail["guest"]
    assert (
        access.rpc(device, "threads.list", {"project": guest.project})["items"][0]["guest"]
        == detail["guest"]
    )
    args = dict(project=guest.project, job_id=job["id"])
    preview = access.rpc(device, "threads.superagentos.preview", args)
    assert preview["files_changed"] == ["app.py"] and "+from guest" in preview["diff"]
    assert not preview["truncated"] and not preview["applied"]
    with pytest.raises(ValueError):
        access.rpc(device, "threads.superagentos.preview", dict(args, job_id="missing"))
    with pytest.raises(ValueError):
        access.rpc(device, "threads.superagentos.apply", dict(args, patch_sha256="0" * 64), "stale")
    assert "from guest" not in (guest.checkout / "app.py").read_text()
    args["patch_sha256"] = preview["patch_sha256"]
    result = access.rpc(device, "threads.superagentos.apply", args, "apply")
    assert result["applied"] and result == access.rpc(
        device, "threads.superagentos.apply", args, "apply"
    )
    assert (guest.checkout / "app.py").read_text() == "from guest\n"
    assert access.rpc(device, "jobs.get", {"id": job["id"]})["result"]["superagentos"]["applied"]
    reply = dict(params, parent_id=job["id"])
    for index, bad in enumerate(
        [
            dict(reply, superagentos=dict(VM, machine="other")),
            dict(reply, watch_reply=True),
            dict(THREAD, parent_id=job["id"]),
            dict(profile=profile, prompt="next", parent_id=job["id"]),
            dict(prompt="next", parent_id=job["id"]),
            dict(profile=profile, prompt="next", parent_id=job["id"], watch_reply=True),
        ]
    ):
        with pytest.raises((PermissionError, ValueError)):
            access.rpc(device, "tasks.start", bad, f"rejected-{index}")
    guest.write = None
    follow = access.rpc(device, "tasks.start", reply, "next")
    assert wait_job(guest.service, follow["id"], timeout=25)["status"] == "completed"
    assert len(guest.turns) == 2 and guest.turns[0][0] == guest.turns[1][0]
    assert "resume" in guest.turns[1][1]


def test_only_explicit_valid_guest_routes(guest):
    access, device, profile = phone(guest)
    guest.control.missing.add("codex")
    for index, overrides in enumerate(
        [
            {},
            dict(execution_target="local"),
            dict(guest_agent="unknown"),
            dict(interaction_mode="chat"),
            dict(superagentos=dict(VM, machine="../dev")),
            dict(superagentos=dict(VM, auto_start="false")),
            dict(superagentos=dict(VM, network_mode="nat")),
            dict(superagentos=dict(VM, network_mode="wifi")),
            dict(superagentos=dict(VM, space="custom")),
            dict(watch_reply=True),
        ]
    ):
        with pytest.raises((ValueError, PermissionError)):
            access.rpc(
                device,
                "tasks.start",
                dict(THREAD, profile=profile, **overrides),
                f"invalid-{index}",
            )
    assert not guest.turns


def test_vm_clipped_preview_is_read_only(guest, monkeypatch):
    access, device, _ = phone(guest)
    guest.write = lambda tree: (tree / "app.py").write_text("pending\n")
    job = guest.turn()
    params = dict(project=guest.project, job_id=job["id"])
    original = guest.service.dispatch

    def huge(method, p):
        result = original(method, p)
        if method == "threads.superagentos.preview":
            result["diff"] = "💻" * 200000
        return result

    monkeypatch.setattr(guest.service, "dispatch", huge)
    preview = access.rpc(device, "threads.superagentos.preview", params)
    assert preview["truncated"] and len(json.dumps(preview).encode()) < mobile.MAX_FRAME
    with pytest.raises(ValueError):
        access.rpc(
            device,
            "threads.superagentos.apply",
            dict(params, patch_sha256=preview["patch_sha256"]),
            "clipped",
        )


def ready_seats(params):
    return dict(
        seats=[
            dict(
                id=agent,
                available=True,
                builder=True,
                reviewer_allowed=True,
                binary_path="/private/hidden",
            )
            for agent in mobile.AGENTS
        ]
    )


def test_factory_launch_through_companion_and_reviewed_apply(guest, monkeypatch):
    access, device, _ = phone(guest, DEFAULT_PERMISSIONS)
    service = guest.service
    args = dict(project=guest.project)
    monkeypatch.setattr(service.quorum, "routes", ready_seats)
    options = access.rpc(device, "quorum.workflow.options", args)
    assert "build" in options["templates"] and len(options["agents"]) == 4
    assert "/private/" not in json.dumps(options)
    assert not access.rpc(device, "quorum.factory.inspect", args)["exists"]
    save_factory_preset(guest.checkout, phases=["build"], confirmed=True, max_iterations=1)
    info = access.rpc(device, "quorum.factory.inspect", args)
    assert info["valid"] and info["closed_circuit_count"] > 0
    assert info["closed_circuit_count"] == sum(s["closed_circuit"] for s in info["stages"])
    assert "path" not in info and "goal" not in info["stages"][0]
    launch = dict(
        LAUNCH, **args, template="factory", factory_digest=info["digest"], factory_preset=True
    )
    run = service.quorum.workflow_run
    queued = []
    monkeypatch.setattr(service, "_background", queued.append)
    monkeypatch.setattr(
        service.quorum, "workflow_run", lambda p: run(p, invoker=approve, writer_invoker=fix)
    )
    with pytest.raises(ValueError):
        access.rpc(device, "quorum.workflow.run", dict(launch, factory_digest="outdated"), "old")
    receipt = access.rpc(device, "quorum.workflow.run", launch, "run")
    assert receipt == access.rpc(device, "quorum.workflow.run", launch, "run") and len(queued) == 1
    ref = dict(args, run_id=receipt["run_id"])
    assert access.rpc(device, "quorum.workflow.get", ref)["running"]
    queued.pop()()
    detail = access.rpc(device, "quorum.workflow.get", ref)
    assert detail["status"] == "completed" and detail["can_apply"], detail
    assert "a + b" in detail["diff"]
    assert detail["stages"][0]["rounds"][0]["ballots"][0]["verdict"] == "APPROVE"
    assert "raw_output" not in json.dumps(detail) and "workspace" not in detail
    legacy = access.rpc(device, "quorum.list", args)
    assert legacy["workflows"][0]["run_id"] == ref["run_id"] and "items" in legacy
    assert "candidate_digest" not in json.dumps(legacy)
    with pytest.raises(ValueError, match="approved candidate"):
        access.rpc(device, "quorum.workflow.apply", dict(ref, expected_digest="outdated"), "bad")
    assert "a - b" in (guest.checkout / "app.py").read_text()
    params = dict(ref, expected_digest=detail["candidate_digest"])
    applied = access.rpc(device, "quorum.workflow.apply", params, "apply")
    assert applied["applied"] and len(json.dumps(applied)) < 512
    assert applied == access.rpc(device, "quorum.workflow.apply", params, "apply")
    assert "a + b" in (guest.checkout / "app.py").read_text()


def test_real_factory_approval_is_bound_under_lease(guest, monkeypatch):
    access, device, profile_id = phone(guest)
    service = guest.service
    root = guest.checkout
    save_factory_preset(root, phases=["plan"], confirmed=True)
    path = root / ".superqode/factory.yaml"
    data = yaml.safe_load(path.read_text())
    data["orchestration"]["stages"][0].update(goal="Review the plan", human_gate=True)
    path.write_text(yaml.safe_dump(data))
    config = workflow.workflow_config_from_dict(
        import_factory_to_quorum_config(root, mode="producer_first")["config"]
    )

    def invoke(member, prompt, cwd, timeout_s):
        return _ballot() if member == "grok" else "proposal"

    kwargs = dict(state_root=service.quorum.state_root, invoker=invoke, writer_invoker=fix)
    paused = workflow.run_workflow(root, config, "Review", **kwargs)
    ref = dict(project=guest.project, run_id=paused["run_id"])
    detail = access.rpc(device, "quorum.workflow.get", ref)
    gate = detail["pending_human_gate"]
    assert gate["stage_id"] == "plan" and gate["gate_digest"]
    params = dict(ref, stage_id="plan", gate_digest=gate["gate_digest"])
    _, tasks = pair(access, {"id": profile_id}, ["read", "tasks"])
    with pytest.raises(PermissionError):
        access.rpc(tasks, "quorum.workflow.resume", params, "no-approval")
    with pytest.raises(ValueError, match="requires approval"):
        access.rpc(tasks, "quorum.workflow.continue", dict(ref, resume_count=0), "pending")
    with pytest.raises(ValueError, match="workflow changed"):
        workflow.run_workflow(
            root,
            config,
            "Review",
            resume=True,
            run_id=paused["run_id"],
            expected_resume_count=0,
            **kwargs,
        )
    for index, change in enumerate([dict(stage_id="other"), dict(gate_digest="expired")]):
        with pytest.raises(ValueError, match="gate changed"):
            access.rpc(device, "quorum.workflow.resume", {**params, **change}, f"invalid-{index}")
    with pytest.raises(ValueError, match="gate changed"):
        workflow.run_workflow(
            root,
            config,
            "Review",
            resume=True,
            run_id=paused["run_id"],
            expected_gate_digest="stale",
            **kwargs,
        )
    queued = []
    monkeypatch.setattr(service, "_background", queued.append)
    receipt = access.rpc(device, "quorum.workflow.resume", params, "resume")
    assert (
        receipt == access.rpc(device, "quorum.workflow.resume", params, "resume")
        and len(queued) == 1
    )
    queued.pop()()
    done = access.rpc(device, "quorum.workflow.get", ref)
    assert done["status"] == "completed" and "pending_human_gate" not in done, done


def test_shared_checkout_history_is_filtered_before_limit(companion):
    service, project, root, profile, access = companion
    _, device = pair(access, profile)
    args = dict(project=project["id"])
    directory = service.quorum.state_root / workflow._repo_storage_key(root.resolve())
    for index in range(17):
        run_id = f"wfr-visible-{index}"
        state = dict(
            run_id=run_id, created_at=f"2026-12-{index + 1:02}", status="paused", stages=[]
        )
        if index == 0:
            state["workspace"] = str(root.resolve())
        elif index == 1:
            state["workspace"] = str(root.parent / "different")
        folder = directory / run_id
        folder.mkdir(parents=True)
        (folder / "state.json").write_text(json.dumps(state))
    assert len(service.quorum.workflow_list(args)["items"]) == 16
    for method, key in [("quorum.list", "workflows"), ("quorum.activity", "items")]:
        rows = access.rpc(device, method, args)[key]
        assert [r["run_id"] for r in rows] == ["wfr-visible-0"]


def test_task_continue_binds_attempt_under_writer_lease(guest, monkeypatch):
    from superqode.desktop_service import quorum_service

    access, _, profile_id = phone(guest)
    _, device = pair(access, {"id": profile_id}, ["read", "tasks"])
    service = guest.service
    queued = []
    monkeypatch.setattr(service, "_background", queued.append)
    cancel = threading.Event()

    def stop(member, prompt, cwd, timeout):
        cancel.set()
        return "proposal"

    def invoke(member, prompt, cwd, timeout):
        return _ballot() if "independent reviewer" in prompt else "proposal"

    cfg = workflow.workflow_config_from_dict(_plan_config())
    kwargs = dict(state_root=service.quorum.state_root, lease_root=service.root, writer_invoker=fix)
    state = workflow.run_workflow(
        guest.checkout, cfg, "Plan", invoker=stop, cancel_event=cancel, **kwargs
    )
    ref = dict(project=guest.project, run_id=state["run_id"])
    get = "quorum.workflow.get"
    method = "quorum.workflow.continue"
    detail = access.rpc(device, get, ref)
    assert detail["status"] in ("paused", "stopped") and detail["resume_count"] == 0
    for ix, count in enumerate((None, -1, False, 0.0, "0", 1)):
        with pytest.raises(ValueError, match="workflow changed"):
            access.rpc(device, method, dict(ref, resume_count=count), f"bad-{ix}")
    request = dict(ref, resume_count=0)
    receipt = access.rpc(device, method, request, "continue")
    assert receipt == access.rpc(device, method, request, "continue") and len(queued) == 1
    with pytest.raises(ValueError):
        access.rpc(device, method, request, "already-running")

    # The Mac advances and stops again before the queued phone command takes the lease.
    cancel.clear()
    advanced = workflow.run_workflow(
        guest.checkout,
        cfg,
        "Plan",
        resume=True,
        run_id=state["run_id"],
        invoker=stop,
        cancel_event=cancel,
        **kwargs,
    )
    assert advanced["resume_count"] == 1
    observed = []

    def run(*args, **params):
        observed.append(params["expected_resume_count"])
        return workflow.run_workflow(*args, **params, invoker=invoke, writer_invoker=fix)

    monkeypatch.setattr(quorum_service, "run_workflow", run)
    queued.pop()()
    rejected = access.rpc(device, get, ref)
    assert observed == [0] and rejected["resume_count"] == 1 and rejected["notice"]
    access.rpc(device, method, dict(ref, resume_count=1), "fresh")
    queued.pop()()
    done = access.rpc(device, get, ref)
    assert observed == [0, 1] and done["resume_count"] == 2 and done["status"] == "completed", done


@pytest.mark.parametrize(
    "flag",
    ["running", "writer_pending", "applied", "apply_pending", "evidence_stale", "rpc_truncated"],
)
def test_non_gate_continue_rejects_unavailable_run(companion, monkeypatch, flag):
    service, project, root, profile, access = companion
    _, device = pair(access, profile, ["read", "tasks"])
    ref = dict(project=project["id"], run_id="wfr-test", resume_count=0)
    state = dict(ref, status="paused", workspace=str(root.resolve()))
    state[flag] = True
    monkeypatch.setattr(service.quorum, "workflow_status", lambda _: state)
    with pytest.raises(ValueError):
        access.rpc(device, "quorum.workflow.continue", ref, "unavailable")


@pytest.mark.parametrize("status", ["paused", "stopped", "cancelled", "interrupted", "running"])
def test_task_retry_of_stopped_or_interrupted_run(companion, monkeypatch, status):
    service, project, root, profile, access = companion
    _, device = pair(access, profile, ["read", "tasks"])
    ref = dict(project=project["id"], run_id="wfr-interrupted", resume_count=3)
    state = dict(ref, status=status, running=False, workspace=str(root.resolve()))
    monkeypatch.setattr(service.quorum, "workflow_status", lambda _: state)
    queued = []
    monkeypatch.setattr(service, "_background", queued.append)
    result = access.rpc(device, "quorum.workflow.continue", ref, "retry")
    assert result["running"] and len(queued) == 1


def test_template_validation_and_vm_target(guest, monkeypatch):
    access, device, _ = phone(guest)
    args = dict(LAUNCH, project=guest.project)
    service = guest.service
    monkeypatch.setattr(service.quorum, "routes", ready_seats)
    launched = []
    monkeypatch.setattr(service.quorum, "workflow_run", launched.append)
    monkeypatch.setattr(service, "_background", lambda fn: fn())
    invalid = [
        dict(task="   "),
        dict(task="x" * 8001),
        dict(builder="unknown"),
        dict(reviewers=["codex"]),
        dict(reviewers=[]),
        dict(reviewers=["grok", "grok"]),
        dict(template="external"),
        dict(factory_preset="yes"),
        dict(execution_target="cloud"),
        dict(superagentos=VM),
        dict(execution_target="superagentos", superagentos=dict(VM, network_mode="nat")),
    ]
    for index, update in enumerate(invalid):
        with pytest.raises(ValueError):
            access.rpc(device, "quorum.workflow.run", {**args, **update}, f"bad-{index}")
    assert not launched
    for name, phases in mobile.TEMPLATES.items():
        access.rpc(device, "quorum.workflow.run", dict(args, template=name), name)
        assert launched[-1]["phases"] == phases
    vm = dict(args, execution_target="superagentos", superagentos=VM)
    access.rpc(device, "quorum.workflow.run", vm, "in-vm")
    assert launched[-1]["superagentos"]["machine"] == "dev"
    assert launched[-1]["superagentos"]["space"].startswith("quorum-")


def test_workflow_scope_stop_and_mobile_frame(companion, monkeypatch):
    service, project, root, profile, access = companion
    _, device = pair(access, profile, PERMISSIONS)
    ref = dict(project=project["id"], run_id="wfr-test")
    state = dict(
        workspace="another",
        run_id="wfr-test",
        can_apply=True,
        status="completed",
        candidate_digest="digest",
        stages=[],
    )
    monkeypatch.setattr(service.quorum, "workflow_status", lambda p: state)
    with pytest.raises(ValueError):
        access.rpc(device, "quorum.workflow.get", ref)
    state["workspace"] = str(root.resolve())
    round_ = dict(
        round=1,
        diff="📋" * 100000,
        ballots=[dict(member_id="codex", verdict="APPROVE", raw_output="hidden")],
        findings=[dict(severity="high", rationale="review", blocking=True, private="hidden")] * 20,
    )
    state["stages"] = [dict(id="build", kind="build", rounds=[round_])]
    result = access.rpc(device, "quorum.workflow.get", ref)
    assert result["truncated"] and not result["can_apply"]
    assert (
        "hidden" not in json.dumps(result) and len(json.dumps(result).encode()) <= mobile.MAX_FRAME
    )
    assert result["stages"][0]["rounds"][0]["findings"][0]["blocking"]
    with pytest.raises(ValueError):
        access.rpc(
            device, "quorum.workflow.apply", dict(ref, expected_digest="digest"), "too-large"
        )
    signal = threading.Event()
    service.quorum._active_cancels["wfr-test"] = signal
    service.quorum._workflow_projects["wfr-test"] = "other"
    with pytest.raises(ValueError):
        access.rpc(device, "quorum.stop", ref, "wrong-project")
    assert not signal.is_set()
    service.quorum._workflow_projects["wfr-test"] = project["id"]
    assert access.rpc(device, "quorum.stop", ref, "stop")["cancelled"] and signal.is_set()
    assert "items" in access.rpc(device, "quorum.activity", dict(project=project["id"]))
