"""Local navigation summaries. Each decision stays on its original surface."""


def decisions(service, project):
    service.project(project)
    items = []
    failures = []
    try:
        factory = service.dispatch("factory.inbox.list", {"project": project})
        if factory.get("total"):
            counts = factory["counts"]
            labels = {
                "needs_gate": "gates",
                "needs_answer": "questions",
                "needs_release": "release decisions",
                "learn_proposals": "proposals",
                "trace_findings": "findings",
            }
            items.append(
                {
                    "route": "factory",
                    "id": project,
                    "title": "Factory inbox",
                    "detail": " · ".join(
                        f"{counts[key]} {label}" for key, label in labels.items() if counts.get(key)
                    ),
                }
            )
    except Exception:
        failures.append("Factory Studio")
    try:
        runs = service.quorum.workflow_list({"project": project, "limit": 50})
        for run in runs["items"]:
            status = run["status"]
            if run.get("can_apply") and not run.get("applied"):
                detail = "Checks passed" if run.get("verified") else "No passing checks"
                detail += " · inspect before applying"
            elif status in {"paused", "failed", "completed_with_dissent"}:
                detail = run.get("reason") or status.replace("_", " ")
            else:
                continue
            items.append(
                {
                    "route": "quorum",
                    "id": run["run_id"],
                    "title": "Quorum · " + (run.get("task") or run["run_id"])[:90],
                    "detail": detail[:200],
                }
            )
    except Exception:
        failures.append("Quorum")
    try:
        seen = set()
        for agent in service.superagents.list({"project": project}):
            if agent["memory_provider"] != "specmem" or not agent["memory_enabled"]:
                continue
            repo = agent["repo_id"]
            store = service.superagents.store_for_repo(repo)
            scopes = [("agent", agent["id"])]
            if repo not in seen:
                scopes.append(("repo", repo))
                seen.add(repo)
            count = store.count_records(allowed_scopes=scopes, proposals_only=True)
            if count:
                items.append(
                    {
                        "route": "memory",
                        "id": agent["id"],
                        "title": agent["name"],
                        "detail": f"Proposed memories · {count} to review",
                    }
                )
    except Exception:
        failures.append("Superagents")
    return {"items": items, "unavailable": failures}
