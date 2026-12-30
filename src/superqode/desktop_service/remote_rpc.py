"""Explicit companion API; never forward arbitrary desktop management calls."""

from __future__ import annotations

import json
from pathlib import Path
import time

from .remote_access import digest, text
from .remote_project import (
    context_paths,
    factory_list_snapshot,
    factory_run_snapshot,
    factory_trace_snapshot,
    fields,
    project_path,
    queue_snapshot,
    checkpoint_snapshot,
    turn_changes_snapshot,
    workorder_snapshot,
)

READS = {
    "project.connections": {"project"},
    "project.models": {"project"},
    "workspaces.browse": {"path"},
    "threads.list": {"project", "query", "view", "limit", "cursor"},
    "threads.get": {"project", "id"},
    "jobs.get": {"id", "after"},
    "conversations.get": {"id", "before"},
    "turns.changes": {"project", "job"},
    "git.status": {"project"},
    "files.list": {"project"},
    "files.read": {"project", "path"},
    "evals.inspect": {"profile", "tasks", "split"},
    "experiments.list": {"project"},
    "review.list": {"project", "scope", "job", "base_ref"},
    "review.diff": {"project", "scope", "job", "base_ref", "file_id"},
    "review.feedback": {
        "project",
        "scope",
        "job",
        "base_ref",
        "file_id",
        "snapshot_id",
        "hunk_id",
        "start",
        "end",
        "comment",
    },
    "checkpoints.list": {"project"},
    "checkpoints.diff": {"project", "id", "path"},
    "queue.list": {"project"},
    "workorders.snapshot": {"project"},
    "factory.list": {"project"},
    "factory.run.inspect": {"project", "run"},
    "factory.evidence.trace": {"project", "run"},
    "factory.team.inbox": {"project"},
    "context.preview": {"profile", "prompt", "context_files", "interaction_mode"},
    "superagents.list": {"project"},
    "superagents.get": {"id", "agent_id"},
    "superagents.memory.list": {"id", "agent_id", "include_history", "limit"},
    "superagents.memory.inspect": {"id", "agent_id", "memory_id"},
    "superagents.memory.explain": {"id", "agent_id", "job_id"},
    "superagents.consult": {
        "id",
        "agent_id",
        "target_agent_id",
        "requester_agent_id",
        "consult_chain",
        "query",
        "limit",
        "max_tokens",
    },
    "themes.resolve": {"id", "theme"},
    "artifacts.list": {"job", "job_id"},
    "artifacts.read": {"id", "artifact_id"},
    "quorum.activity": {"project"},
    "quorum.list": {"project", "conversation_id", "limit"},
}
WRITES = {
    "quorum.stop": ("cancel", {"project", "run_id"}),
    "quorum.preset": ("tasks", {"project", "id"}),
    "quorum.delete": ("review", {"project", "run_id"}),
    "review.stage": ("review", {"project", "scope", "job", "base_ref", "file_id", "snapshot_id"}),
    "project.connection": ("tasks", {"project", "harness", "provider", "model"}),
    "workspaces.open": ("tasks", {"path"}),
    "workspaces.create": ("tasks", {"parent", "name", "git_init"}),
    "attachments.upload": ("tasks", {"project", "filename", "data_base64", "mime"}),
    "threads.update": ("tasks", {"project", "id", "title", "pinned", "archived"}),
    "tasks.start": (
        "tasks",
        {
            "profile",
            "prompt",
            "parent_id",
            "interaction_mode",
            "context_files",
            "image_ids",
            "watch_reply",
            "execution_target",
            "superagentos",
            "guest_agent",
            "reply_connection",
            "superagent_id",
            "superagent_mode",
            "private_task",
        },
    ),
    "superagents.create": (
        "superagents",
        {"project", "session_id", "name", "role", "memory_enabled", "avatar"},
    ),
    "superagents.update": (
        "superagents",
        {"id", "agent_id", "name", "role", "avatar", "status", "memory_enabled"},
    ),
    # Deleting an identity is destructive; additionally require approval authority.
    "superagents.delete": ("superagents", {"id", "agent_id", "clear_memory"}),
    "superagents.memory.correct": (
        "superagents",
        {"id", "agent_id", "memory_id", "expected_revision", "content", "text", "reason"},
    ),
    "superagents.memory.forget": (
        "superagents",
        {"id", "agent_id", "memory_id", "expected_revision", "suppress"},
    ),
    "superagents.memory.consolidate": (
        "superagents",
        {"id", "agent_id", "dry_run", "synthesized_text", "source_ids", "synthesis_provider"},
    ),
    "superagents.memory.promote": (
        "superagents",
        {"id", "agent_id", "memory_id", "expected_revision"},
    ),
    "superagents.memory.accept": (
        "superagents",
        {"id", "agent_id", "memory_id"},
    ),
    "evaluations.start": ("evaluate", {"profile", "tasks", "tasks_hash", "live", "split"}),
    "optimizations.start": (
        "optimize",
        {"profile", "tasks", "tasks_hash", "live", "max_evals", "max_cost"},
    ),
    "jobs.approve": ("approve", {"id", "request_id", "allow"}),
    "jobs.cancel": ("cancel", {"id"}),
    "jobs.steer": ("steer", {"id", "text"}),
    "factory.launch": ("tasks", {"project", "revision", "goal", "source", "confirmed"}),
    "factory.cancel": ("cancel", {"project", "run"}),
    "factory.template.create": (
        "tasks",
        {"project", "template", "name", "include_verify", "include_gate", "replace"},
    ),
    "factory.gate": ("approve", {"project", "run", "stage", "gate_digest", "decision", "reason"}),
    "jobs.acp.control": ("cancel", {"id", "action", "session_id", "item_id"}),
}


from . import remote_editing, remote_quorum, remote_sessions

READS.update(remote_quorum.READS)
WRITES.update(remote_quorum.WRITES)
READS.update(remote_editing.READS)
WRITES.update(remote_editing.WRITES)


def available_profiles(access, device):
    return [
        {
            **{
                k: p[k]
                for k in ("id", "name", "project", "harness", "provider", "model", "local_only")
            },
            "evaluation": p["evaluation"],
            "chat": bool(p["native"] and p["provider"].lower() != "agent" and p["model"]),
            "optimization": bool(
                p["native"]
                and not p["local_only"]
                and p["reflection_model"]
                and p["optimizer_model"]
            ),
            "enforces_controls": p["enforces_controls"],
            "permission_note": (
                "Full · Edits and commands run without prompts"
                if p.get("companion_permission") == "full"
                else "Ask · Approve edits and commands on the Mac"
                if p.get("companion_permission") == "ask"
                else "Auto-edit · Ask before shell commands"
                if p.get("companion_permission") == "auto-edit"
                else "Ask · Confirm edits and shell commands"
            )
            if p["enforces_controls"]
            else "This agent manages its own permissions on the Mac",
        }
        for p in access.profiles(device)
    ]


def dispatch(access, device, method, params, key):
    if device.get("revoked"):
        raise PermissionError("This device's pairing has been revoked")
    if not access.config.get("enabled") and method != "companion.catalog":
        raise PermissionError("Remote access is turned off on this Mac")
    service = access.service
    profiles = access.profiles(device)
    projects = {p["project"] for p in profiles}
    scoped_projects = set()
    if method in remote_sessions.SESSION_METHODS:
        scoped_projects = remote_sessions.projects_for(access, device) - projects
        projects.update(scoped_projects)
    permissions = set(json.loads(device["permissions"]))
    if "read" not in permissions:
        raise PermissionError("This device does not have read access")
    if method == "companion.request_status":
        if not isinstance(params, dict) or set(params) != {"key"}:
            raise ValueError("Provide the original request ID")
        key = text(params["key"], "the original request ID", 128)
        saved = service._all(
            "SELECT result FROM companion_commands WHERE device=? AND key=?",
            (device["id"], key),
        )
        if not saved:
            return {"state": "not_recorded"}
        if saved[0]["result"] is not None:
            result = json.loads(saved[0]["result"])
            if (
                isinstance(result, dict)
                and result.get("project")
                and result["project"] not in projects
            ):
                raise PermissionError("This project is no longer shared")
            if isinstance(result, dict) and result.get("id"):
                rows = service._all("SELECT project,kind FROM jobs WHERE id=?", (result["id"],))
                if rows:
                    row = rows[0]
                    if row["project"] not in projects or (
                        row["project"] in scoped_projects and row["kind"] != "task"
                    ):
                        raise PermissionError("This job's project is no longer shared")
                    if row["project"] in scoped_projects:
                        return {"state": "completed", "result": {"id": result["id"]}}
            if isinstance(result, dict) and result.get("project") in scoped_projects:
                raise PermissionError("Project tools are no longer shared")
            return {"state": "completed", "result": result}
        accepted = service._all(
            "SELECT id,project,kind FROM jobs WHERE json_extract(request,'$.command_id')=? LIMIT 1",
            (f"companion:{device['id']}:{key}",),
        )
        if accepted:
            if accepted[0]["project"] not in projects or (
                accepted[0]["project"] in scoped_projects and accepted[0]["kind"] != "task"
            ):
                raise PermissionError("This job's project is no longer shared")
            return {"state": "accepted", "result": {"id": accepted[0]["id"]}}
        return {"state": "uncertain"}
    if method == "companion.catalog":
        return {
            "protocol": 1,
            "device": {"id": device["id"], "name": device["name"], "expires": device["expires"]},
            "permissions": sorted(permissions),
            "profiles": available_profiles(access, device),
            "suites": [
                {k: p[k] for k in ("id", "name", "description", "tasks")}
                for p in service.dispatch("evals.packs", {})
            ],
            "features": {
                "request_reconciliation": True,
                "watch_reply": True,
                "quorum_activity": True,
                "quorum_presets": True,
                "quorum_workflows": True,
                "quorum_workflows_tasks_only": True,
                "quorum_workflow_continue": True,
                "superagentos_threads": True,
                "session_replies": True,
                "all_sessions": device["id"] in access.config.get("session_devices", []),
                "threads": ["search", "pagination", "rename", "pin", "archive"],
                "tasks": True,
                "evaluations": True,
                "optimization": "Staged candidates only; adoption stays on the Mac",
                "files": "Read only",
                "terminal": False,
                "provider_setup": "On the Mac",
                "push_notifications": False,
                "project_inspection": ["review", "checkpoints", "queue", "workorders", "factory"],
                "turn_changes": True,
                "factory_gates": True,
                "factory_launch": True,
                "factory_cancel": True,
                "superagents": True,
                "superagents_consult": True,
                "superagents_manage": "superagents" in permissions,
                "remote_enabled": bool(access.config.get("enabled")),
                "route": {
                    "mode": "private_tailnet" if access.config.get("enabled") else "off",
                    "relay_enabled": False,
                    "local_first": True,
                },
                "factory_templates": True,
                "multimodal_attachments": True,
                "factory_team_inbox": True,
                "context_files": True,
                "editing": True,
                "image_upload": True,
                "queue_management": True,
                "checkpoint_restore": True,
                "review_stage": True,
                "themes": True,
                "inline_artifacts": True,
            },
        }
    if method == "projects.list":
        return [
            {"id": p["id"], "name": p["name"]}
            for p in service.dispatch(method, {})
            if p["id"] in projects
        ]
    if method == "jobs.list":
        if not projects:
            return []
        # Apply the device scope before the recency limit. Private runs must
        # never displace shared sessions from the phone and Watch.
        slots = ",".join("?" for _ in projects)
        scope = f"project IN ({slots})"
        values = tuple(projects)
        if scoped_projects:
            limited = ",".join("?" for _ in scoped_projects)
            scope += f" AND (kind='task' OR project NOT IN ({limited}))"
            values += tuple(scoped_projects)
        rows = service._all(
            f"SELECT id FROM jobs WHERE {scope} AND "
            "(status IN ('running','needs_approval','queued','cancelling') OR "
            f"id IN (SELECT id FROM jobs WHERE {scope} ORDER BY updated DESC LIMIT 100)) "
            "ORDER BY updated DESC",
            (*values, *values),
        )
        summaries = service.job_summaries(identities=[row["id"] for row in rows])
        visible = {row["id"]: row for row in summaries if row["project"] in projects}
        remote_quorum.tag_jobs(service, list(visible.values()))
        return [visible[row["id"]] for row in rows if row["id"] in visible]
    if method not in READS and method not in WRITES:
        raise PermissionError("This action is not available through the companion API")
    allowed = READS.get(method) if method in READS else WRITES[method][1]
    if not isinstance(params, dict) or set(params) - allowed:
        raise ValueError("Unsupported parameters for this companion action")
    request = dict(params)
    if "live" in request and type(request["live"]) is not bool:
        raise ValueError("Live execution requires an explicit true or false value")
    if method == "jobs.approve" and type(request.get("allow")) is not bool:
        raise ValueError("Approve or deny this exact pending request explicitly")
    permission = WRITES[method][0] if method in WRITES else "read"
    if method == "superagents.delete" and "approve" not in permissions:
        raise PermissionError("Deleting a Superagent also requires approval access")
    if permission not in permissions:
        raise PermissionError("Allow this action in the Mac's device pairing permissions first")
    if method == "quorum.preset" and "review" not in permissions:
        raise PermissionError("Allow reviews before starting a Mac preset.")
    mobile_work = method in remote_quorum.READS or method in remote_quorum.WRITES
    if mobile_work:
        shared = next((p for p in profiles if p["project"] == request.get("project")), None)
        if not shared:
            raise PermissionError("Choose a shared project for this action.")
        if shared["local_only"] and method in {
            "quorum.workflow.run",
            "quorum.workflow.resume",
            "quorum.workflow.continue",
        }:
            raise PermissionError("A local-only profile cannot launch subscription agents.")
    guest = method == "tasks.start" and request.get("execution_target") == "superagentos"
    if method == "tasks.start":
        if guest and ("profile" not in request or "watch_reply" in request):
            raise PermissionError(
                "A SuperagentOS turn requires a shared project on iPhone or iPad."
            )
        if not guest and (
            request.get("execution_target", "local") != "local"
            or "superagentos" in request
            or "guest_agent" in request
        ):
            raise ValueError("Choose an explicit SuperagentOS target for a guest CLI.")
    job = None
    profile = None
    if method == "tasks.start" and "profile" not in request:
        if not profiles and not scoped_projects:
            raise PermissionError("No shared session")
        if "image_ids" in request or "context_files" in request:
            raise PermissionError("Attachments require a project profile")
        if "superagent_id" in request or "superagent_mode" in request:
            raise PermissionError("Managing Superagent bindings requires a project profile")
        profile = remote_sessions.reply_profile(access, device, request, projects, profiles)
        request["project"] = profile["project"]
    elif "reply_connection" in request:
        raise ValueError("Choose a session before changing the reply connection")
    if "profile" in request:
        # Pop once. Doing it inside the scan removes the id on the first miss,
        # so every shared project after the first raises KeyError.
        chosen = request.pop("profile")
        profile = next((p for p in profiles if p["id"] == chosen), None)
        if not profile:
            raise PermissionError("This connection was removed or is not shared with this device")
        request["project"] = profile["project"]
    if "project" in request and request["project"] not in projects:
        raise PermissionError("This project is not shared with this device")
    if method == "project.connections":
        if request["project"] in scoped_projects:
            return [
                c
                for c in access.connection_choices(request["project"])
                if c["id"] in remote_sessions.CLI_ROUTES
            ]
        return access.phone_connection_choices(device, request["project"])
    if method == "project.models":
        return access.model_choices(request["project"])
    if method == "workspaces.browse":
        from . import remote_workspaces

        return remote_workspaces.browse(access, device, request)
    if (
        method
        in {
            "turns.changes",
            "review.list",
            "review.diff",
            "review.feedback",
            "review.stage",
            "checkpoints.list",
            "checkpoints.diff",
            "queue.list",
            "workorders.snapshot",
            "factory.list",
            "factory.launch",
            "factory.cancel",
            "factory.template.create",
            "factory.run.inspect",
            "factory.evidence.trace",
            "factory.gate",
            "factory.team.inbox",
            "quorum.list",
            "quorum.activity",
            "quorum.stop",
            "quorum.preset",
        }
        and "project" not in request
    ):
        raise ValueError("Choose a shared project")
    if method in {"tasks.start", "queue.add"}:
        if "private_task" in request and not isinstance(request["private_task"], bool):
            raise ValueError("Choose whether to skip memory")
        if request.get("superagent_id"):
            agent = service.superagents.handle(
                "get", {"id": request["superagent_id"]}, allowed_projects={request["project"]}
            )
            if agent.get("project_id") != request["project"]:
                raise PermissionError("Choose an engineer for this shared project.")
    if method == "turns.changes":
        turn_id = text(request.get("job"), "a turn ID")
        found = service._all("SELECT project FROM jobs WHERE id=?", (turn_id,))
        if not found or found[0]["project"] not in projects:
            raise PermissionError("This run is not in a shared project")
        if found[0]["project"] != request["project"]:
            raise PermissionError("This run belongs to another project")
        request["job"] = turn_id
    if method in {"factory.run.inspect", "factory.evidence.trace"}:
        request["run"] = text(request.get("run"), "a factory run ID", 200)
    if method == "factory.gate":
        request["run"] = text(request.get("run"), "a factory run ID", 200)
        request["stage"] = text(request.get("stage"), "a factory stage ID", 200)
        request["gate_digest"] = text(request.get("gate_digest"), "a gate digest", 200)
        if request.get("decision") not in {"approve", "hold"}:
            raise ValueError("Choose approve or hold for this factory gate")
        reason = request.get("reason", "")
        if not isinstance(reason, str) or len(reason) > 1000:
            raise ValueError("Enter a gate reason using at most 1000 characters")
        request["reason"] = reason.strip()
    if "id" in request and not (
        method.startswith("checkpoints.")
        or method.startswith("queue.")
        or method.startswith("images.")
        or method.startswith("superagents.")
        or method.startswith("themes.")
        or method.startswith("artifacts.")
        or method == "quorum.preset"
    ):
        identity = text(request["id"], "a job ID")
        found = service._all("SELECT project,kind FROM jobs WHERE id=?", (identity,))
        if (
            not found
            or found[0]["project"] not in projects
            or (found[0]["project"] in scoped_projects and found[0]["kind"] != "task")
        ):
            raise PermissionError("This run is not in a shared project")
        if "project" in request and request["project"] != found[0]["project"]:
            raise PermissionError("This run belongs to another project")
        job = identity
    if method == "files.read":
        relative = text(request.get("path"), "a project file path", 1000)
        if Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise ValueError("Choose a relative path inside the shared project")
    if method == "checkpoints.diff":
        request["path"] = project_path(request.get("path"))
        request["id"] = text(request.get("id"), "a checkpoint ID", 200)
    remote_editing.prepare(access, device, method, request, profile, permissions)
    if "context_files" in request:
        request["context_files"] = context_paths(request["context_files"])
        if request.get("interaction_mode") == "chat" and request["context_files"]:
            raise ValueError("Use Code or Plan to attach project reference files")
        from .context import attach_project_text

        attach_project_text(
            service.project(request["project"]),
            text(request.get("prompt"), "a prompt", 32000),
            request["context_files"],
        )
    if method == "context.preview":
        if not profile:
            raise ValueError("Choose a shared connection to preview context")
        request["prompt"] = text(request.get("prompt"), "a prompt", 32000)
        request["harness"] = profile["harness"]
    if method.startswith("eval") or method == "optimizations.start":
        if not profile or not profile["evaluation"]:
            raise ValueError("Choose a native evaluation-capable connection shared by the Mac")
        suites = {p["id"] for p in service.dispatch("evals.packs", {})}
        if request.get("tasks") not in suites:
            raise ValueError("Choose a bundled suite; custom verifier setup stays on the Mac")
        if profile["local_only"]:
            from superqode.harness.eval import eval_pack_path, load_eval_tasks

            suite = load_eval_tasks(eval_pack_path(request["tasks"]))
            if suite["variants"] or any(
                (task.get("evaluator") or {}).get("type") in {"jev_rubric", "systemone_rubric"}
                for task in suite["tasks"]
            ):
                raise ValueError(
                    "This suite has alternate harnesses or a model-based grader whose local routes are not verified. Choose a deterministic single-harness suite for Local only."
                )
        if request.get("live") is True and not request.get("tasks_hash"):
            raise ValueError(
                "Review the suite and its verifier commands before starting a live run"
            )
    if method in WRITES:
        key = text(key, "an idempotency key", 128)
        signature = digest(json.dumps([method, params], sort_keys=True, separators=(",", ":")))
        previous = service._all(
            "SELECT signature,result FROM companion_commands WHERE device=? AND key=?",
            (device["id"], key),
        )
        if previous:
            if previous[0]["signature"] != signature:
                raise ValueError("This request ID was already used for another action")
            if previous[0]["result"] is None:
                raise ValueError(
                    "The earlier request has an uncertain outcome. Refresh activity before sending another request."
                )
            return json.loads(previous[0]["result"])
        if method.endswith(".start"):
            if not profile:
                raise ValueError("Choose a connection shared by the Mac")
            # Session-only replies were checked while resolving reply_profile.
            # For a shared project, check the parent before any route or watch checks.
            if method == "tasks.start" and "profile" in params and request.get("parent_id"):
                parent = text(request["parent_id"], "a parent session")
                if not service._all(
                    "SELECT 1 FROM jobs WHERE id=? AND project=? AND kind='task'",
                    (parent, profile["project"]),
                ):
                    raise PermissionError("Continue a conversation in the same shared project")
                if not guest:
                    remote_sessions.require_mac_reply(service, profile["project"], parent)
            # Revalidate the route and local endpoint at execution time, not just pairing.
            if guest:
                remote_quorum.prepare_guest(service, request, profile)
            else:
                profile = access.validate_profile(profile)
                request.update({k: profile[k] for k in ("harness", "provider", "model")})
            request.update(
                command_id=f"companion:{device['id']}:{key}",
                remote_origin={"device": device["id"], "name": device["name"]},
            )
            if method == "tasks.start":
                request["prompt"] = text(request.get("prompt"), "a prompt", 32000)
                mode = request.get("interaction_mode", "code")
                if mode not in {"code", "chat", "plan"}:
                    raise ValueError("Choose Code, Plan or Chat")
                if mode == "chat" and (
                    not profile["native"]
                    or profile["provider"].lower() == "agent"
                    or not profile["model"]
                ):
                    raise ValueError(
                        "Direct Chat requires a local or API model connection. Use Code for conversations with this agent."
                    )
                if not guest and profile["enforces_controls"]:
                    # The Mac chooses how much a phone task may do without prompts.
                    request["permission_mode"] = profile.get("companion_permission") or "ask"
                if "watch_reply" in request:
                    if request.pop("watch_reply") is not True or not request.get("parent_id"):
                        raise ValueError("Choose a completed coding session on the watch")
                    prior = service._all(
                        "SELECT request FROM jobs WHERE id=? AND project=? AND kind='task' AND status='completed'",
                        (request["parent_id"], profile["project"]),
                    )
                    original = json.loads(prior[0]["request"]) if prior else {}
                    if (
                        mode != "code"
                        or original.get("interaction_mode", "code") != "code"
                        or not prior
                        or any(
                            original.get(k) != profile[k] for k in ("harness", "provider", "model")
                        )
                    ):
                        raise ValueError("Review the session and connection on your iPhone first")
                    request["remote_origin"]["source"] = "watch"
            elif method == "optimizations.start":
                if profile["local_only"]:
                    raise ValueError(
                        "Local-only optimization is not enabled: the optimizer needs separately verified local reflection and optimization routes"
                    )
                if not profile["reflection_model"] or not profile["optimizer_model"]:
                    raise ValueError(
                        "Configure the reflection and optimization models on the Mac first"
                    )
                request.update(
                    reflection_model=profile["reflection_model"],
                    optimizer_model=profile["optimizer_model"],
                    method="omni",
                )
                count, cost = request.get("max_evals", 4), request.get("max_cost", 1)
                if (
                    type(count) is not int
                    or not 1 <= count <= 20
                    or type(cost) not in {int, float}
                    or not 0 < cost <= 10
                ):
                    raise ValueError("Use 1 to 20 evaluations and a positive cost budget up to $10")
        # Reserve before execution: a crash must not replay a tool decision or command.
        service._write(
            "INSERT INTO companion_commands VALUES(?,?,?,NULL,?)",
            (device["id"], key, signature, time.time()),
        )
    try:
        if mobile_work:
            result = remote_quorum.execute(access, method, request)
        elif method in {"quorum.activity", "quorum.stop", "quorum.preset"}:
            from superqode.desk.api import mobile, phone
            from superqode.quorum.engine import host_quorum_root

            project = request["project"]
            marker = host_quorum_root.set(service.root.resolve() / "quorum")
            try:
                root = service.project(project)
                if method == "quorum.activity":
                    result = mobile(root)
                elif method == "quorum.stop":
                    result = service.quorum.workflow_cancel(request)
                else:
                    result = phone(root, request, key)
                result = dict(result, project=project)
            finally:
                host_quorum_root.reset(marker)
        elif method == "project.connection":
            result = access.update_connection(device, request)
        elif method == "workspaces.open":
            from . import remote_workspaces

            result = remote_workspaces.open_folder(access, device, request)
        elif method == "workspaces.create":
            from . import remote_workspaces

            result = remote_workspaces.create_project(access, device, request)
        elif method == "attachments.upload":
            from . import remote_attachments

            result = remote_attachments.upload_remote(access, device, request)
        elif method == "factory.launch":
            from .remote_factory import launch

            result = launch(access, device, request, key)
        elif method == "factory.cancel":
            from .remote_factory import cancel_run

            result = cancel_run(access, device, request)
        elif method == "factory.template.create":
            from .remote_factory import create_from_template

            result = create_from_template(access, device, request)
        elif method.startswith("superagents."):
            result = service.superagents.handle(
                method.removeprefix("superagents."),
                request,
                allowed_projects=projects,
            )
        elif method == "themes.resolve":
            from .themes import resolve_desktop_theme

            result = resolve_desktop_theme(
                str(request.get("id") or request.get("theme") or "superqode")
            )
        elif method == "artifacts.list":
            from .artifacts import list_job_artifacts

            result = list_job_artifacts(
                service,
                job_id=str(request.get("job") or request.get("job_id") or ""),
                allowed_projects=projects,
            )
        elif method == "artifacts.read":
            from .artifacts import read_artifact

            result = read_artifact(
                service,
                artifact_id=str(request.get("id") or request.get("artifact_id") or ""),
                allowed_projects=projects,
            )
        elif method in {"factory.team.inbox", "factory.gate"}:
            from . import factory_team

            project = request["project"]
            if method == "factory.team.inbox":
                result = factory_team.inbox(access, project, device=device)
            else:
                result = {
                    **factory_team.decide(service.project(project), request, device=device),
                    "project": project,
                }
        else:
            result = remote_editing.execute(access, device, method, request, profiles)
    except BaseException:
        if method in WRITES:
            access._audit(device["id"], method + ":failed", request.get("project", ""), job or "")
        raise
    if method in remote_editing.WRITES and isinstance(result, dict):
        result = {**result, "project": request["project"]}
    if method == "quorum.list" and not request.get("conversation_id"):
        # Pairing grants read access to summaries for this exact checkout only.
        # Never transmit prompts, paths, provider output or candidate digests.
        summaries = service.quorum.workflow_list(
            {"project": request["project"], "limit": 5, "scoped_only": True}
        )
        result["workflows"] = [
            {
                **{
                    key: item[key]
                    for key in (
                        "run_id",
                        "status",
                        "verified",
                        "reviewed",
                        "applied",
                        "release_ready",
                        "provider_calls",
                        "max_provider_calls",
                    )
                },
                "apply_pending": bool(item.get("apply_pending")),
                "stopped": item.get("status") == "paused"
                and "cancelled" in str(item.get("reason", "")).lower(),
                "evidence_stale": bool(item.get("evidence_stale")),
                **fields(item, ("can_apply", "has_gate", "agreement", "stage_count")),
                "stages": [
                    {k: stage[k] for k in ("id", "status", "rounds")} for stage in item["stages"]
                ],
            }
            for item in summaries["items"]
            if item.get("scoped")
        ]
    if method == "threads.list":
        remote_quorum.tag_jobs(service, result.get("items", []))
    if method == "jobs.get":
        remote_quorum.tag_jobs(service, [result])
        result["pending_request_id"] = service.pending.get(job)
        result["pending_approval"] = None
        if result["pending_request_id"]:
            pending = service._all(
                "SELECT payload FROM events WHERE job=? AND json_extract(payload,'$.type')='approval' ORDER BY seq DESC LIMIT 1",
                (job,),
            )
            if pending:
                approval = json.loads(pending[0]["payload"]).get("data", {})
                if approval.get("request_id") == result["pending_request_id"]:
                    result["pending_approval"] = approval
        capabilities = service._all(
            "SELECT payload FROM events WHERE job=? AND json_extract(payload,'$.type')='control_capabilities' ORDER BY seq DESC LIMIT 1",
            (job,),
        )
        result["control_capabilities"] = (
            json.loads(capabilities[0]["payload"]).get("data", {}) if capabilities else {}
        )
        result["remote_origin"] = result["request"].get("remote_origin")
        # Do not send worker internals, snapshots or arbitrary recorded request fields.
        result["request"] = {
            k: v
            for k, v in result["request"].items()
            if k
            in {
                "prompt",
                "provider",
                "model",
                "harness",
                "parent_id",
                "interaction_mode",
                "execution_target",
                "remote_origin",
            }
        }
    if method == "context.preview":
        result = {k: result.get(k) for k in ("prompt", "files", "image_count")}
    elif method == "turns.changes" and isinstance(result, dict):
        result = turn_changes_snapshot(result)
    elif method == "factory.list" and isinstance(result, dict):
        from .remote_factory import grant

        result = factory_list_snapshot(result)
        if "tasks" in permissions and (factory := grant(access, device, request["project"])):
            result["launch"] = factory
    elif method == "factory.run.inspect" and isinstance(result, dict):
        result = factory_run_snapshot(result)
    elif method == "factory.evidence.trace" and isinstance(result, dict):
        result = factory_trace_snapshot(result)
    elif method.startswith("queue.") and isinstance(result, dict) and "items" in result:
        result = queue_snapshot(result)
    elif method == "workorders.snapshot":
        result = workorder_snapshot(result)
    elif method == "checkpoints.list":
        result = checkpoint_snapshot(result)
    if method in WRITES:
        safe = access.clean(result)
        service._write(
            "UPDATE companion_commands SET result=? WHERE device=? AND key=?",
            (json.dumps(safe, default=str), device["id"], key),
        )
        access._audit(
            device["id"],
            method,
            request.get("project", ""),
            (result.get("id", "") if isinstance(result, dict) else "") or job or "",
        )
    return result
