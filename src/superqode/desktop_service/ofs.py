"""Project-scoped macOS OFS demo bridge; isolated from native coding jobs."""

import json
import threading
import time

_lock = threading.Lock()
_operations = {}


def handle(service, method, params):
    from superqode.ofs import demo

    project = params["project"]
    service.project(project)
    if method != "ofs.demo.get":
        with service.lock:
            if service._closing:
                raise ValueError("The desktop engine is shutting down")
    service._write(
        "CREATE TABLE IF NOT EXISTS ofs_desktop_demos(id TEXT PRIMARY KEY,project TEXT,manifest TEXT,created REAL)"
    )
    if method == "ofs.demo.create":
        if params.get("confirmed") is not True:
            raise ValueError("Create the disposable OFS demo explicitly")
        manifest = demo.create(service.root / "ofs-demos")
        service._write(
            "INSERT INTO ofs_desktop_demos VALUES(?,?,?,?)",
            (manifest["id"], project, json.dumps(manifest), time.time()),
        )
        return {**demo.inspect(manifest), "operation_busy": False}
    identity = params.get("demo")
    rows = service._all(
        "SELECT manifest FROM ofs_desktop_demos WHERE project=?"
        + (" AND id=?" if identity else " ORDER BY created DESC LIMIT 1"),
        (project, identity) if identity else (project,),
    )
    if not rows:
        if method == "ofs.demo.get" and not identity:
            return {"available": True, "mode": "deterministic_demo", "operation_busy": False}
        raise ValueError("OFS demo does not belong to this project")
    manifest = json.loads(rows[0]["manifest"])
    key = str(service.root), manifest["id"]
    if method == "ofs.demo.advance":
        if params.get("confirmed") is not True:
            raise ValueError("Start the OFS demo explicitly")
        with _lock:
            if not _operations.get(key, {}).get("busy"):
                _operations[key] = {"busy": True, "error": ""}

                def run():
                    error = ""
                    try:
                        demo.advance(manifest)
                    except Exception:
                        error = "OFS demonstration did not complete. Create a new demo to retry."
                    finally:
                        with _lock:
                            _operations[key] = {"busy": False, "error": error}

                service._background(run)
    elif method == "ofs.demo.answer":
        if params.get("confirmed") is not True:
            raise ValueError("Respond to the OFS gate explicitly")
        with _lock:
            if _operations.get(key, {}).get("busy"):
                raise ValueError("Wait for the demo to pause before responding")
        response = params.get("response", "")
        if response not in {"approved", "revise"}:
            raise ValueError("Choose approved or revise for this deterministic demo")
        demo.answer(manifest, params.get("token", ""), response)
    elif method != "ofs.demo.get":
        raise ValueError("Unknown OFS demo method")
    with _lock:
        operation = dict(_operations.get(key, {"busy": False, "error": ""}))
    return {
        **demo.inspect(manifest),
        "operation_busy": operation["busy"],
        "operation_error": operation["error"],
    }
