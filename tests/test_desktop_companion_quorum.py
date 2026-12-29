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
from test_quorum_workflow import _ballot

from superqode.desktop_service import remote_quorum as mobile
from superqode.quorum import workflow
from superqode.quorum.factory_preset import save_factory_preset, import_factory_to_quorum_config

PERMISSIONS = ["read", "tasks", "review", "approve", "cancel"]
LAUNCH = dict(task="Correct the operator", template="build", builder="codex", reviewers=["grok"])
VM = dict(machine="dev", network_mode="offline", auto_start=False)
THREAD = dict(
    guest_agent="codex", prompt="Continue", execution_target="superagentos", superagentos=VM
)


def phone(guest):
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
    _, device = pair(access, profile, PERMISSIONS)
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
    if method == "quorum.workflow.run":
        _, tasks = pair(access, profile, ["read", "tasks"])
        with pytest.raises(PermissionError, match="reviews"):
            access.rpc(tasks, method, args, "no-review")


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
    access, device, _ = phone(guest)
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
    access, device, _ = phone(guest)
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
