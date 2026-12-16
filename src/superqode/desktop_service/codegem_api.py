"""CodeGem-only control surface. Status/settings are strictly offline."""

from pathlib import Path

from superqode.codegem.api.config import set_enabled
from superqode.codegem.api.runner import API, safe_path


def _session_google_key(service):
    credentials = getattr(service, "credentials", None)
    if not isinstance(credentials, dict):
        return ""
    value = credentials.get("google")
    return value.strip() if isinstance(value, str) else ""


def _status(service, result):
    # The Mac app keeps the Google key in the engine session and Keychain.
    # A local Gemma connection does not put that key in the process environment,
    # so the panel would otherwise keep asking after the key is saved.
    if _session_google_key(service) and result.get("credential_source") == "missing":
        result["credential_source"] = "AI Studio API key"
        if result.get("status") == "Needs API key":
            result["status"] = "Ready" if result.get("version") else "Not installed"
    return result


def handle(service, method, params):
    root = service.project(params["project"])
    api = API(root)
    if method == "codegem.api.status":
        return _status(service, api.doctor())
    if method == "codegem.api.settings":
        if type(params.get("enabled")) is not bool:
            raise ValueError("enabled must be true or false")
        set_enabled(root, params["enabled"], scope="project")
        return _status(service, api.doctor())
    if method == "codegem.api.jobs":
        return {"jobs": api.store.list()}
    if method == "codegem.api.job":
        return api.job(params["action"], params["job_id"])
    if method == "codegem.api.artifact":
        path = safe_path(root, params["path"])
        tracked = {a["path"] for j in api.store.list() for a in j.get("artifacts", [])}
        tracked.update(j["result_path"] for j in api.store.list() if j.get("result_path"))
        if str(path.relative_to(Path(root).resolve())) not in tracked or not path.is_file():
            raise ValueError("Choose a recorded CodeGem artifact")
        return {"path": str(path)}
    raise ValueError("Unknown CodeGem API method")
