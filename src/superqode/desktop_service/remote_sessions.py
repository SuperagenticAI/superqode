"""Device-scoped conversation access, independent of project tool grants."""

from __future__ import annotations

import json

from .remote_access import text

# Deliberately exclude files, factories, reviews, queue, Superagent memories, and arbitrary task creation.
SESSION_METHODS = {
    "projects.list",
    "jobs.list",
    "jobs.get",
    "conversations.get",
    "threads.get",
    "threads.list",
    "tasks.start",
    "jobs.approve",
    "jobs.cancel",
    "jobs.steer",
    "project.connections",
    "companion.request_status",
    "themes.resolve",
    "artifacts.list",
    "artifacts.read",
}
CLI_ROUTES = {
    "connection:codex",
    "connection:grok-cli",
    "connection:grok",
    "connection:antigravity",
}


def projects_for(access, device):
    """Include only task-bearing projects. An excluded ancestor excludes its forks."""
    if device["id"] not in access.config.get("session_devices", []):
        return set()
    rows = access.service._all(
        "SELECT DISTINCT project FROM jobs WHERE kind='task' AND project!='local-model-workspace'"
    )
    parents = {
        row["project"]: row["source_project"]
        for row in access.service._all("SELECT project,source_project FROM thread_forks")
    }
    excluded = access._unshared_projects() | {"local-model-workspace"}
    prefix = device["id"] + "\n"
    excluded.update(
        key[len(prefix) :]
        for key in access.config.get("unshared_grants", [])
        if isinstance(key, str) and key.startswith(prefix)
    )
    allowed = set()
    for row in rows:
        project = row["project"]
        visited = set()
        while project:
            if project in visited or project in excluded:
                break
            visited.add(project)
            project = parents.get(project)
        else:
            allowed.add(row["project"])
    return allowed


def require_mac_reply(service, project, parent):
    """The Companion cannot select a guest target. Never default a VM thread to the host."""
    from .thread_spaces import binding

    with service.lock:
        # binding indexes historical runs too. Older and interrupted VM turns
        # can have a recorded target without a persistent workspace row.
        if binding(service, project, parent) or service._all(
            """SELECT 1 FROM thread_runs parent
               JOIN thread_runs turn ON turn.project=parent.project
                 AND turn.conversation=parent.conversation
               JOIN jobs j ON j.id=turn.job AND j.project=turn.project
               WHERE parent.project=? AND parent.job=? AND (
                 json_extract(j.request, '$.execution_target')='superagentos' OR
                 json_extract(j.result, '$.execution_target')='superagentos' OR
                 json_extract(j.request, '$.harness') LIKE 'superagentos:%'
               ) LIMIT 1""",
            (project, parent),
        ):
            raise ValueError("This thread runs in SuperagentOS. Continue it on your Mac.")


def reply_profile(access, device, request, projects, profiles):
    """Resolve on the Mac. A phone can never supply its own route, command or endpoint."""
    parent = text(request.get("parent_id"), "a parent session")
    rows = access.service._all(
        "SELECT project,request FROM jobs WHERE id=? AND kind='task'", (parent,)
    )
    if not rows or rows[0]["project"] not in projects:
        raise PermissionError("This session is no longer shared")
    project = rows[0]["project"]
    require_mac_reply(access.service, project, parent)
    original = json.loads(rows[0]["request"])
    grant = next((p for p in profiles if p["project"] == project), None)
    choice = request.pop("reply_connection", None)
    if choice is not None:
        if (
            request.get("watch_reply")
            or not isinstance(choice, dict)
            or set(choice) - {"harness", "provider", "model"}
        ):
            raise ValueError("Choose an allowed reply connection")
        harness = text(choice.get("harness"), "a harness", 500)
        if grant:
            return access.resolve_connection(device, {**choice, "project": project})
        if harness not in CLI_ROUTES:
            raise PermissionError("Select a shared Mac connection")
        route = next(
            (
                r
                for r in access.connection_choices(project)
                if r["id"] == harness and r["available"]
            ),
            None,
        )
        if not route:
            raise ValueError("Set up this CLI on the Mac first")
        return {**route, "project": project, "harness": harness, "local_only": False}
    if grant:
        # Never revive a previously allowed route on a restricted profile.
        fields = ("harness", "provider", "model")
        if all(original.get(k) == grant[k] for k in fields):
            return grant
        if grant["local_only"] or original.get("harness") not in access._effective_allowed(grant):
            raise PermissionError("Choose an allowed connection for this reply")
        resolved = access.resolve_connection(
            device,
            {"project": project, **{k: original.get(k) for k in fields}},
        )
        if any(original.get(k) != resolved[k] for k in fields):
            raise ValueError("The original model changed. Choose a connection for this reply.")
        return resolved
    # Only resume the already-admitted route, revalidated by validate_profile at launch.
    return {
        "project": project,
        "local_only": False,
        **{k: original.get(k) for k in ("harness", "provider", "model")},
    }
