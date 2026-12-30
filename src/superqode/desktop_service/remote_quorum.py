"""Mac-owned routes for paired Companion clients. Never forward arbitrary workflow options."""

from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

from .remote_access import text
from .remote_project import fields
from .thread_spaces import binding
from superqode.quorum.workflow import can_continue_workflow, human_gate_digest
from superqode.sandbox.superagentos import identifier

AGENTS = ("codex", "claude", "antigravity", "grok")
MAX_FRAME = 384 * 1024
READS = {
    "quorum.superagentos.machines": {"project"},
    "quorum.superagentos.agent_check": {"project", "machine", "members"},
    "threads.superagentos.preview": {"project", "job_id"},
    "quorum.workflow.get": {"project", "run_id"},
    "quorum.workflow.options": {"project"},
    "quorum.factory.inspect": {"project"},
}
WRITES = {
    "threads.superagentos.apply": ("approve", {"project", "job_id", "patch_sha256"}),
    "quorum.workflow.run": (
        "tasks",
        {
            "project",
            "task",
            "builder",
            "reviewers",
            "template",
            "factory_preset",
            "factory_digest",
            "execution_target",
            "superagentos",
        },
    ),
    "quorum.workflow.continue": ("tasks", {"project", "run_id", "resume_count"}),
    "quorum.workflow.resume": ("approve", {"project", "run_id", "stage_id", "gate_digest"}),
    "quorum.workflow.apply": ("approve", {"project", "run_id", "expected_digest"}),
}
TEMPLATES = {"plan": ["plan"], "build": ["plan", "build", "verify"], "verify": ["plan", "qa"]}


def _size(value):
    return len(json.dumps(value, allow_nan=False).encode())


def bounded(access, result):
    # Measure the serialized, redacted response, including escaping of Unicode.
    if _size(access.clean(result)) > MAX_FRAME:
        raise ValueError("This review is too large for Companion. Open it on the Mac.")
    return result


def _agent_ids(values):
    if (
        not isinstance(values, list)
        or not 1 <= len(values) <= len(AGENTS)
        or any(item not in AGENTS for item in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError("Choose supported, distinct coding agents.")
    return values


def machines(service):
    info = service.dispatch("quorum.superagentos.machines", {})
    connected = info.get("connected") is True
    items = []
    for row in info.get("machines", [])[:48] if connected else []:
        try:
            machine = identifier(row.get("id"))
        except ValueError:
            continue
        name = row.get("name")
        if not isinstance(name, str) or "/" in name or "\\" in name or not name.strip():
            name = machine
        if row.get("network") not in ("offline", "nat"):
            continue
        items.append(
            dict(
                id=machine,
                name=name[:80],
                power="running"
                if row.get("power") == "running"
                else "stopped"
                if row.get("power") == "stopped"
                else "unknown",
                network=row["network"],
            )
        )
    return dict(connected=connected, machines=items)


def check_agents(service, machine, members):
    wanted = _agent_ids(members)
    report = service.dispatch(
        "quorum.superagentos.agent_check", {"machine": identifier(machine), "members": wanted}
    )
    if (
        report.get("machine") != machine
        or report.get("power") != "running"
        or report.get("network") not in ("offline", "nat")
    ):
        raise ValueError("Choose a running SuperagentOS machine on the Mac.")
    agents = []
    for row in report.get("agents", [])[:4]:
        if row.get("id") in wanted:
            status = row.get("status")
            agents.append(
                dict(
                    id=row["id"],
                    ready=row.get("ready") is True,
                    installed=row.get("installed") is True,
                    status=status
                    if status in ("ready", "needs_login", "not_installed", "setup_needed")
                    else "unavailable",
                )
            )
    return dict(machine=machine, network=report["network"], power="running", agents=agents)


def guest_settings(service, raw, members):
    if not isinstance(raw, dict) or set(raw) - {"machine", "network_mode", "auto_start"}:
        raise ValueError("Choose a machine and network on the Mac.")
    machine = identifier(raw.get("machine"))
    network = raw.get("network_mode")
    auto = raw.get("auto_start", False)
    if network not in ("offline", "nat") or type(auto) is not bool:
        raise ValueError("Choose offline or NAT and an explicit auto-start setting.")
    selected = next((m for m in machines(service)["machines"] if m["id"] == machine), None)
    if not selected or selected["network"] != network:
        raise ValueError("Machine or network changed. Refresh the list on your device.")
    if selected["power"] == "running":
        check = check_agents(service, machine, members)
        if check["network"] != network or set(members) != {
            r["id"] for r in check["agents"] if r["ready"]
        }:
            raise ValueError("Choose ready guest CLIs on the selected machine.")
    elif selected["power"] != "stopped" or not auto:
        raise ValueError("Start this machine on the Mac first.")
    return dict(machine=machine, network_mode=network, auto_start=auto), selected["name"]


def validate_continuation(service, project, parent, machine):
    row = binding(service, project, parent)
    if not row or not row["identity"] or row["machine"] != machine:
        raise ValueError("Continue on the original SuperagentOS machine or start a new thread.")


def prepare_guest(service, request, profile):
    if profile.get("local_only"):
        raise PermissionError("Local-only profiles cannot run guest coding agents.")
    if request.get("interaction_mode", "code") != "code" or any(
        key in request
        for key in (
            "watch_reply",
            "context_files",
            "image_ids",
            "superagent_id",
            "superagent_mode",
            "reply_connection",
        )
    ):
        raise ValueError("Use Code with a shared project and a guest CLI.")
    agent = _agent_ids([request.pop("guest_agent", None)])[0]
    raw = request.get("superagentos")
    if "parent_id" in request:
        request["parent_id"] = text(request["parent_id"], "a parent session")
        machine = identifier(raw.get("machine") if isinstance(raw, dict) else None)
        validate_continuation(service, profile["project"], request["parent_id"], machine)
    settings, name = guest_settings(service, raw, [agent])
    request.update(
        harness="superagentos:" + agent,
        provider="agent",
        model=agent,
        superagentos={**settings, "name": name},
    )


def tag_jobs(service, rows):
    """Project just the guest route for list/detail. Never expose the full recorded request."""
    if not rows:
        return
    ids = {row["id"]: row for row in rows}
    slots = ",".join("?" for _ in ids)
    for info in service._all(
        f"""SELECT id, json_extract(request,'$.superagentos.machine') machine,
        coalesce(json_extract(result,'$.superagentos.machine_name'),json_extract(request,'$.superagentos.name')) name,
        json_extract(request,'$.superagentos.network_mode') network,
        json_extract(request,'$.harness') harness
        FROM jobs WHERE id IN ({slots}) AND json_extract(request,'$.execution_target')='superagentos'""",
        tuple(ids),
    ):
        name = str(info["name"] or info["machine"] or "SuperagentOS")
        ids[info["id"]]["guest"] = {
            "machine": info["machine"],
            "name": name[:80] if "/" not in name else "SuperagentOS",
            "network_mode": info["network"],
            "agent": str(info["harness"]).removeprefix("superagentos:"),
        }


def thread_review(service, request, apply):
    project = request["project"]
    job = text(request.get("job_id"), "a job ID")
    found = service._all(
        "SELECT result FROM jobs WHERE id=? AND project=? AND kind='task' AND status='completed'",
        (job, project),
    )
    if not found:
        raise ValueError("Choose a completed turn in this project.")
    receipt = json.loads(found[0]["result"] or "{}").get("superagentos") or {}
    if not receipt.get("has_changes"):
        raise ValueError("This turn has no VM changes to review.")
    args = {"project": project, "job_id": job}
    review = service.dispatch("threads.superagentos.preview", args)
    digest = review["patch_sha256"]
    if digest != receipt.get("patch_sha256") or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("VM changes no longer match this turn.")
    names = receipt.get("files_changed", [])
    diff = review["diff"]
    clipped = (
        len(names) > 200
        or any(len(n) > 400 for n in names)
        or _size(names) > 96 * 1024
        or _size(diff) > 256 * 1024
        or service.companion.clean(diff) != diff
    )
    if apply:
        if clipped or request.get("patch_sha256") != digest or review.get("applied"):
            raise ValueError("Review the full current VM patch before applying it.")
        result = service.dispatch("threads.superagentos.apply", {**args, "patch_sha256": digest})
        return dict(
            project=project,
            job_id=job,
            applied=result["applied"],
            patch_sha256=digest,
            warning=bool(result.get("apply_warning")),
        )
    display_names = []
    used = 0
    for name in names[:200]:
        used += _size(name[:400]) + 2
        if used > 96 * 1024:
            break
        display_names.append(name[:400])
    return dict(
        **args,
        patch_sha256=digest,
        files_changed=display_names,
        diff=diff[:16000] if clipped else diff,
        truncated=clipped,
        applied=bool(review.get("applied")),
    )


def inspect_factory(service, project):
    info = service.quorum.factory_inspect({"project": project})
    stages = info.get("stages", [])
    return {
        **fields(
            info, ("name", "valid", "exists", "stage_count", "closed_circuit_count", "digest")
        ),
        "stages": [
            {
                **fields(s, ("id", "phase", "title", "has_quorum", "human_gate")),
                "closed_circuit": bool(
                    (s.get("quorum") or {}).get("closed_circuit", s.get("has_quorum"))
                ),
            }
            for s in stages[:40]
        ],
        "truncated": len(stages) > 40,
    }


def local_seats(service):
    routes = service.quorum.routes({"seats": list(AGENTS)})["seats"]
    return [
        fields(s, ("id", "available", "builder", "reviewer_allowed"))
        for s in routes
        if s.get("id") in AGENTS
    ]


def launch_options(service, request):
    task = text(request.get("task"), "a workflow goal", 8000)
    builder = _agent_ids([request.get("builder")])[0]
    reviewers = _agent_ids(request.get("reviewers"))
    team = _agent_ids([builder, *reviewers])
    template = request.get("template", "build")
    preset = request.get("factory_preset", False)
    if type(preset) is not bool or template not in (*TEMPLATES, "factory"):
        raise ValueError("Choose a supported workflow template.")
    if preset and "template" in request and template != "factory":
        raise ValueError("Choose a single workflow template.")
    factory = preset or template == "factory"
    target = request.get("execution_target", "local")
    if target not in ("local", "superagentos") or (
        "superagentos" in request and target != "superagentos"
    ):
        raise ValueError("Choose This Mac or SuperagentOS.")
    project = request["project"]
    args = dict(
        project=project, task=task, builder=builder, reviewers=reviewers, execution_target=target
    )
    if target == "superagentos":
        settings, _ = guest_settings(service, request.get("superagentos"), team)
        args["superagentos"] = {**settings, "space": "quorum-" + secrets.token_hex(12)}
    else:
        seats = {s["id"]: s for s in local_seats(service) if s.get("available")}
        if not seats.get(builder, {}).get("builder") or any(
            not seats.get(r, {}).get("reviewer_allowed") for r in reviewers
        ):
            raise ValueError("Choose an available builder and reviewers on the Mac.")
    if factory:
        digest = text(request.get("factory_digest"), "the saved Factory digest", 80)
        imported = service.quorum.factory_import(
            {**args, "factory_digest": digest, "use_selected_team": True}
        )
        args["config"] = imported["config"]
    else:
        if "factory_digest" in request:
            raise ValueError("Select the saved Factory to use a Factory digest.")
        args["phases"] = TEMPLATES[template]
    return args


def _run_id(request):
    value = request.get("run_id")
    if not isinstance(value, str) or not re.fullmatch(r"wfr-[a-zA-Z0-9_-]{1,80}", value):
        raise ValueError("Choose a Quorum workflow in this project.")
    return value


def _workflow(service, project, run_id):
    data = service.quorum.workflow_status({"project": project, "run_id": run_id})
    if data.get("run_id") != run_id or data.get("workspace") != str(
        Path(service.project(project)).resolve()
    ):
        raise ValueError("Choose a workflow from this checkout.")
    return data


def workflow_snapshot(data):
    result = fields(
        data,
        (
            "run_id",
            "status",
            "running",
            "reviewed",
            "verified",
            "applied",
            "apply_pending",
            "writer_pending",
            "evidence_stale",
            "candidate_digest",
            "provider_calls",
            "max_provider_calls",
            "execution_target",
            "reason",
            "outcome",
        ),
    )
    result["resume_count"] = data.get("resume_count", 0)
    result["progress"] = fields(
        data.get("progress") or {},
        (
            "stage",
            "action",
            "step",
            "round",
            "total_rounds",
            "provider_calls",
            "max_provider_calls",
        ),
    )
    if result.get("status") == "paused" and "cancelled" in str(result.get("reason", "")).lower():
        result["status"] = "stopped"
    if result.get("status") == "running" and not result.get("running"):
        result["status"] = "interrupted"
    stages = data.get("stages", [])
    result["stage_count"] = len(data.get("config", {}).get("stages", [])) or len(stages)
    result["stages"] = []
    truncated = bool(data.get("rpc_truncated")) or len(stages) > 40
    diff = ""
    for stage in stages[:40]:
        short = fields(stage, ("id", "kind", "phase", "status", "resolution", "reason"))
        rounds = stage.get("rounds") or []
        short["rounds"] = []
        short["round_count"] = len(rounds)
        truncated |= len(rounds) > 10
        for record in rounds[-10:]:
            entry = fields(
                record,
                (
                    "round",
                    "verdict",
                    "approval_ratio",
                    "consensus_reached",
                    "blocking_count",
                    "reason",
                ),
            )
            ballots = record.get("ballots") or []
            findings = record.get("findings") or []
            truncated |= len(ballots) > 8 or len(findings) > 12
            entry["ballots"] = [
                fields(b, ("member_id", "verdict", "status", "summary")) for b in ballots[:8]
            ]
            entry["findings"] = [
                fields(f, ("member_id", "severity", "location", "rationale", "blocking"))
                for f in findings[:12]
            ]
            short["rounds"].append(entry)
        if stage.get("kind") == "build" and rounds:
            diff = rounds[-1].get("diff", "")
        if _size(short) > 100 * 1024 or _size(result) + _size(short) > 220 * 1024:
            short["rounds"] = []
            truncated = True
        result["stages"].append(short)
    if data.get("pending_human_gate") and not data.get("running"):
        gate = data["pending_human_gate"]
        definition = next(
            (s for s in data.get("config", {}).get("stages", []) if s.get("id") == gate), {}
        )
        result["pending_human_gate"] = {
            "stage_id": gate,
            "goal": str(definition.get("goal", ""))[:800],
            "gate_digest": human_gate_digest(data),
        }
        if stages:
            artifact = str(stages[-1].get("artifact", ""))
            result["gate_summary"] = artifact[:3000]
            truncated |= len(artifact) > 3000
    if diff and (data.get("can_apply") or data.get("pending_human_gate")):
        clipped = _size(result) + _size(diff) > MAX_FRAME - 4096
        result["diff"] = diff[:6000] if clipped else diff
        truncated |= clipped
    result["truncated"] = truncated
    result["can_apply"] = bool(
        data.get("can_apply")
        and result.get("candidate_digest")
        and diff
        and result.get("status") == "completed"
        and not data.get("apply_pending")
        and not (
            truncated or data.get("evidence_stale") or data.get("applied") or data.get("running")
        )
    )
    return result


def _schedule(service, method, args):
    """Only reserve/start under the Companion lock. Poll and Stop must stay responsive."""
    project = args["project"]
    run_id = args["run_id"]
    slot = (project, run_id)
    with service.lock:
        if service._closing or any(
            p == project and v == "running" for (p, _), v in service.mobile_workflows.items()
        ):
            raise ValueError("Wait for the current workflow in this project.")
        service.mobile_workflows[slot] = "running"

    def execute():
        try:
            service.dispatch(method, args)
        except Exception:
            with service.lock:
                service.mobile_workflows[slot] = "failed"
                failures = [k for k, v in service.mobile_workflows.items() if v == "failed"]
                for stale in failures[:-32]:
                    service.mobile_workflows.pop(stale, None)
        else:
            with service.lock:
                service.mobile_workflows.pop(slot, None)

    try:
        service._background(execute)
    except Exception:
        with service.lock:
            service.mobile_workflows.pop(slot, None)
        raise
    return dict(project=project, run_id=run_id, status="running", running=True)


def workflow_action(service, method, p):
    project = p["project"]
    if method == "quorum.workflow.run":
        args = launch_options(service, p)
        from superqode.quorum.privacy import require_execution

        require_execution(service.project(project), service.quorum.state_root)
        args["run_id"] = "wfr-" + secrets.token_hex(12)
        return _schedule(service, method, args)
    run_id = _run_id(p)
    with service.lock:
        pending = service.mobile_workflows.get((project, run_id))
    try:
        data = _workflow(service, project, run_id)
    except ValueError:
        if pending and method == "quorum.workflow.get":
            return dict(
                project=project,
                run_id=run_id,
                status=pending,
                running=pending == "running",
                reason="Starting on the Mac…"
                if pending == "running"
                else "Could not start. Check Quorum readiness on the Mac.",
            )
        raise ValueError("Workflow unavailable in this project.") from None
    result = workflow_snapshot(data)
    if service.companion.clean(result.get("diff", "")) != result.get("diff", ""):
        result.update(truncated=True, can_apply=False)
    if method == "quorum.workflow.get":
        if pending == "running":
            result.update(running=True, status="running", can_apply=False)
            result.pop("pending_human_gate", None)
        if pending == "failed":
            result["notice"] = (
                "The last request failed. Check the workflow on the Mac before retrying."
            )
        return result
    if (
        data.get("running")
        or pending == "running"
        or result["truncated"]
        or result.get("evidence_stale")
        or result.get("apply_pending")
    ):
        raise ValueError("Refresh the complete review on the Mac before continuing.")
    if method == "quorum.workflow.continue":
        count = p.get("resume_count")
        if not can_continue_workflow(data, count) or (
            data.get("status") == "running" and data.get("running") is not False
        ):
            raise ValueError(
                "The workflow changed or requires approval. Refresh before resuming it."
            )
        return _schedule(
            service,
            "quorum.workflow.resume",
            dict(project=project, run_id=run_id, expected_resume_count=count),
        )
    if method == "quorum.workflow.resume":
        gate = result.get("pending_human_gate")
        if (
            not gate
            or not gate["gate_digest"]
            or gate["stage_id"] != p.get("stage_id")
            or gate["gate_digest"] != p.get("gate_digest")
        ):
            raise ValueError("The Factory gate changed. Refresh before approving it.")
        return _schedule(
            service,
            method,
            dict(project=project, run_id=run_id, expected_gate_digest=gate["gate_digest"]),
        )
    if not result.get("can_apply") or p.get("expected_digest") != result["candidate_digest"]:
        raise ValueError("Review the current approved candidate before applying it.")
    applied = service.dispatch(
        method, dict(project=project, run_id=run_id, candidate_digest=p["expected_digest"])
    )
    return dict(
        project=project,
        run_id=run_id,
        applied=bool(applied.get("applied")),
        warning=bool(applied.get("apply_warning")),
    )


def execute(access, method, request):
    service = access.service
    project = request["project"]
    if method == "quorum.superagentos.machines":
        result = machines(service)
    elif method == "quorum.superagentos.agent_check":
        result = check_agents(service, request.get("machine"), request.get("members", list(AGENTS)))
    elif method.startswith("threads.superagentos."):
        result = thread_review(service, request, method.endswith(".apply"))
    elif method == "quorum.factory.inspect":
        result = inspect_factory(service, project)
    elif method == "quorum.workflow.options":
        result = {"agents": local_seats(service), "templates": list(TEMPLATES)}
    else:
        result = workflow_action(service, method, request)
    return bounded(access, result)
