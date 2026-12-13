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
