"""Device-specific grants for the current saved Factory Studio definition."""

import json
import time

from . import factory_studio
from .remote_access import digest, text


def review(service, project):
    path = factory_studio._target(service.project(project))
    if not path.is_file():
        raise ValueError("Save a factory in Factory Studio first")
    return service.dispatch(
        "factory.inspect", {"project": project, "yaml": factory_studio._text(path)}
    )


def configure(access, params):
    """Mac only. Review the exact definition before granting a device permission."""
    service = access.service
    device = text(params.get("id"), "a device")
    project = text(params.get("project"), "a project")
    mode = params.get("mode", "review")
    if mode == "off":
        service._write(
            "DELETE FROM companion_factories WHERE device=? AND project=?", (device, project)
        )
        access._audit(device, "factory.off", project)
        return {"mode": "off"}
    rows = service._all(
        "SELECT * FROM companion_devices WHERE id=? AND revoked IS NULL AND expires>?",
        (device, time.time()),
    )
    if not rows or "tasks" not in json.loads(rows[0]["permissions"]):
        raise PermissionError("Allow coding tasks on this device first")
    profile = next((p for p in access.profiles(rows[0]) if p["project"] == project), None)
    if not profile or profile["local_only"]:
        raise PermissionError(
            "Factory models need a shared project without a Local only restriction"
        )
    value = review(service, project)
    revision = value["snapshot_digest"]
    if mode == "review":
        return {
            "name": value["name"],
            "revision": revision,
            "stages": len(value["stages"]),
            "models": sorted(set(value["binding_models"].values())),
        }
    if mode not in ("phone", "watch") or params.get("revision") != revision:
        raise ValueError("Factory changed. Review the saved revision again.")
    service._write(
        "INSERT OR REPLACE INTO companion_factories VALUES(?,?,?,?,?,?)",
        (device, project, revision, value["name"], len(value["stages"]), mode),
    )
    access._audit(device, "factory." + mode, project)
    return {"mode": mode}


def grant(access, device, project):
    if not any(p["project"] == project and not p["local_only"] for p in access.profiles(device)):
        return {}
    rows = access.service._all(
        "SELECT name,revision,stages,mode FROM companion_factories WHERE device=? AND project=?",
        (device["id"], project),
    )
    return rows[0] if rows else {}


def launch(access, device, request, key):
    service = access.service
    project = request["project"]
    source = request.get("source")
    allowed = grant(access, device, project)
    if (
        not allowed
        or source not in ("phone", "watch")
        or (source == "watch" and allowed["mode"] != "watch")
    ):
        raise PermissionError("Allow this device to start trials in Remote on the Mac")
    if request.get("confirmed") is not True:
        raise ValueError("Confirm this trial before starting")
    goal = text(request.get("goal"), "a trial goal", 2000)
    value = review(service, project)
    if (
        request.get("revision") != allowed["revision"]
        or value["snapshot_digest"] != allowed["revision"]
    ):
        raise PermissionError("Review the changed factory in Remote on the Mac")
    command = f"companion:{device['id']}:{key}"
    trial = service.dispatch(
        "factory.trial",
        {
            "project": project,
            "review": value["review"],
            "digest": value["digest"],
            "goal": goal,
            "request_id": digest(command),
            "confirmed": True,
        },
    )
    run = trial["work_order"]["work_order_id"]
    try:
        job = service.dispatch(
            "factory.action.start",
            {
                "project": project,
                "factory_action": "worker",
                "run": run,
                "confirmed": True,
                "command_id": command,
            },
        )
    except Exception:
        # Admission is durable. Never encourage re-submission after a worker failure.
        return {"project": project, "run": run, "started": False}
    return {"project": project, "run": run, "id": job["id"], "started": True}


STARTER_TEMPLATES = {
    "feature-tests": {
        "title": "Feature + Tests",
        "description": "Implement a feature and verify with automated checks.",
        "stages": [
            {"id": "implement", "title": "Implement feature", "kind": "code"},
            {"id": "verify", "title": "Run tests and checks", "kind": "verify"},
        ],
    },
    "bugfix-regression": {
        "title": "Bug Fix + Regression",
        "description": "Reproduce the bug, fix root cause, and add a regression test.",
        "stages": [
            {"id": "implement", "title": "Diagnose and fix bug", "kind": "code"},
            {"id": "verify", "title": "Verify regression test", "kind": "verify"},
        ],
    },
    "security-audit": {
        "title": "Security Audit + Patch",
        "description": "Audit for security issues, patch findings, and verify.",
        "stages": [
            {"id": "implement", "title": "Audit and patch security issues", "kind": "code"},
            {"id": "verify", "title": "Verify security fixes", "kind": "verify"},
        ],
    },
    "refactor-verify": {
        "title": "Refactor + Verify",
        "description": "Clean up structure while keeping behavior and tests green.",
        "stages": [
            {"id": "implement", "title": "Refactor target module", "kind": "code"},
            {"id": "verify", "title": "Run full verification", "kind": "verify"},
        ],
    },
}


def cancel_run(access, device, request):
    """Cancel an active Factory trial run on a shared project."""
    service = access.service
    project = text(request.get("project"), "a project")
    run = text(request.get("run"), "a factory run")
    if not any(p["project"] == project for p in access.profiles(device)):
        raise PermissionError("This project is not shared with this device")
    result = service.dispatch("factory.cancel", {"project": project, "run": run})
    access._audit(device["id"], "factory.cancel", project, run)
    return {
        **(result if isinstance(result, dict) else {}),
        "project": project,
        "run": run,
        "cancelled": True,
    }


def create_from_template(access, device, request):
    """Create a starter Factory definition in a shared project from a curated mobile template."""
    service = access.service
    project = text(request.get("project"), "a project")
    profile = next((p for p in access.profiles(device) if p["project"] == project), None)
    if not profile:
        raise PermissionError("This project is not shared with this device")
    if profile.get("local_only"):
        raise PermissionError(
            "Factory templates require a shared project without Local only restriction"
        )
    template_id = text(request.get("template"), "a starter template")
    spec = STARTER_TEMPLATES.get(template_id)
    if not spec:
        raise ValueError(f"Unknown factory template: {template_id}")
    root = service.project(project)
    target = factory_studio._target(root)
    replace = request.get("replace", True) is not False
    if target.is_file():
        if not replace:
            raise ValueError(
                "This project already has a saved factory. Turn on Replace existing factory to overwrite it (a backup is saved as factory.yaml.bak)."
            )
        backup = target.with_suffix(".yaml.bak")
        backup.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
    name = text(request.get("name") or spec["title"], "a factory name", 80)
    include_verify = request.get("include_verify", True) is not False
    include_gate = request.get("include_gate", True) is not False
    harness = profile.get("harness") or "workbench"
    lines = [
        f"name: {json.dumps(name)}",
        f"description: {json.dumps(spec['description'])}",
        "stages:",
        "  - id: implement",
        f"    title: {json.dumps(spec['stages'][0]['title'])}",
        f"    harness: {json.dumps(harness)}",
    ]
    if include_verify:
        lines.extend(
            [
                "  - id: verify",
                f"    title: {json.dumps(spec['stages'][1]['title'])}",
                f"    harness: {json.dumps(harness)}",
                "    depends_on: [implement]",
            ]
        )
    if include_gate:
        dep = "verify" if include_verify else "implement"
        lines.extend(
            [
                "  - id: review",
                '    title: "Human approval gate"',
                "    kind: gate",
                f"    depends_on: [{dep}]",
            ]
        )
    yaml_text = "\n".join(lines) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml_text, encoding="utf-8")
    access._audit(device["id"], "factory.template.create", project, template_id)
    return {
        "project": project,
        "name": name,
        "template": template_id,
        "path": str(target.relative_to(root)),
        "created": True,
    }


def enable_all_for_device(access, params):
    """Mac-only 1-click helper: allow a paired device to run Factory trials on all shared projects with saved factories."""
    device = text(params.get("id"), "a device")
    mode = params.get("mode", "watch")
    if mode not in ("phone", "watch", "off"):
        raise ValueError("Choose phone, watch, or off")
    rows = access.service._all(
        "SELECT * FROM companion_devices WHERE id=? AND revoked IS NULL AND expires>?",
        (device, time.time()),
    )
    if not rows:
        raise ValueError("Device not found or expired")
    enabled = []
    for profile in access.profiles(rows[0]):
        pid = profile["project"]
        if mode == "off":
            configure(access, {"id": device, "project": pid, "mode": "off"})
            continue
        if profile.get("local_only"):
            continue
        try:
            rev = review(access.service, pid)
            configure(
                access,
                {"id": device, "project": pid, "mode": mode, "revision": rev["snapshot_digest"]},
            )
            enabled.append(pid)
        except (ValueError, PermissionError):
            continue
    return {"mode": mode, "projects": enabled}
