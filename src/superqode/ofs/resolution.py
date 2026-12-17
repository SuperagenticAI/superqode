"""OFS-specific inheritance; never changes native HarnessSpec inheritance."""

from copy import deepcopy


def overlay(parent, child):
    result = deepcopy(parent)
    for key, value in child.items():
        if key == "harness":
            previous = result.get("harness", {})
            resolved = deepcopy(previous)
            for field, setting in value.items():
                if setting is not None or field in {"auth", "reasoningLevel"}:
                    resolved[field] = deepcopy(setting)
            result.pop("model", None)
            result[key] = resolved
        elif key == "model" and value is not None:
            result.pop("harness", None)
            result[key] = value
        elif key == "requiredRepos":
            entries = result.get(key, []) + deepcopy(value)
            result[key] = [
                entry for index, entry in enumerate(entries) if entry not in entries[:index]
            ]
        elif value is not None or key not in {"model", "runner", "networkPolicy"}:
            result[key] = deepcopy(value)
    return result


def resolve(tree):
    factory = tree.factory
    shared = {
        key: factory[key] for key in ("networkPolicy", "secrets", "mcpServers") if key in factory
    }
    defaults = overlay(shared, factory["workerDefaults"])
    workers = {
        name: overlay(defaults, resource.data) for name, resource in tree.group("worker").items()
    }
    for name, settings in workers.items():
        settings["workerRole"] = settings.get("workerRole") or "custom"
        settings["instructions"] = tree.group("worker")[name].body
        visible = {
            r.data["name"]: r for r in tree.group("skill").values() if r.path.startswith("skills/")
        }
        visible.update(
            {
                r.data["name"]: r
                for r in tree.group("skill").values()
                if r.path.startswith(f"workers/{name}/skills/")
            }
        )
        settings["skills"] = {key: resource.body for key, resource in sorted(visible.items())}
    foreman = next(name for name, worker in workers.items() if worker["workerRole"] == "foreman")
    if factory.get("schemaVersion") == "0.2.0":
        from .hooks import effective_hooks

        # OFS 0.2.0: the worker list (or workerDefaults) followed by Factory-level hooks.
        for name, sources in effective_hooks(tree).items():
            workers[name]["effectiveHooks"] = sources
    automations = {}
    for name, resource in tree.group("automation").items():
        settings = resource.data
        if "stage" in settings:
            automations[name] = deepcopy(settings)
        else:
            worker = settings.get("worker", foreman)
            automations[name] = overlay(workers[worker], settings)
            automations[name]["worker"] = worker
        automations[name]["prompt"] = resource.body
    scorer_defaults = overlay(shared, factory.get("scorerDefaults", {}))
    scorers = {
        name: overlay(scorer_defaults, resource.data)
        for name, resource in tree.group("scorer").items()
    }
    for name, settings in scorers.items():
        settings["rubric"] = tree.group("scorer")[name].body
    return {"workers": workers, "foreman": foreman, "automations": automations, "scorers": scorers}
