"""OFS v0.2.0 hook sources and shared component references.

Hooks are parsed, checked against the cross-file rules in the specification and
resolved per worker. SuperQode does not enforce OFS hook sources yet, so every
effective hook source is reported as unsupported and planning blocks execution
rather than running a worker without its declared hooks.

Shared component references (``extends``) are detected and reported. SuperQode has
no shared component source, so an authored reference is an error, never a silent
omission.
"""

from __future__ import annotations

from copy import deepcopy
import re

# Hook formats SuperQode can enforce. Empty until an adapter exists.
SUPPORTED_HOOK_FORMATS: frozenset[str] = frozenset()

_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_SHARED_WORKER = re.compile(r"^warp/[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*@")


def _absolute(path: str) -> bool:
    return path.startswith("/") or path.startswith("\\\\") or bool(_DRIVE.match(path))


def hook_declarations(tree):
    """Yield (path, pointer, sources, scope) for each declared hook list."""
    factory = tree.factory
    if "hooks" in factory:
        yield "factory.yaml", "/hooks", factory["hooks"], "factory"
    defaults = factory.get("workerDefaults", {})
    if isinstance(defaults, dict) and "hooks" in defaults:
        yield "factory.yaml", "/workerDefaults/hooks", defaults["hooks"], "workerDefaults"
    for resource in tree.group("worker").values():
        if "hooks" in resource.data:
            yield resource.path, "/hooks", resource.data["hooks"], "worker"


def check_hooks(report) -> None:
    """Cross-file hook rules: repository attachment and path shape."""
    tree = report.tree
    factory = tree.factory
    forges = factory.get("codeForges", [])
    repositories = factory.get("repositories", [])

    def forge(repo):
        return repo.get("codeForge", forges[0] if len(forges) == 1 else None)

    for path, pointer, sources, _scope in hook_declarations(tree):
        if not isinstance(sources, list):
            continue
        for index, source in enumerate(sources):
            if not isinstance(source, dict) or not isinstance(source.get("path"), str):
                continue
            where = f"{pointer}/{index}"
            location = source["path"]
            repository = source.get("repository")
            if isinstance(repository, dict):
                matches = [
                    repo
                    for repo in repositories
                    if (repo.get("owner"), repo.get("name"))
                    == (repository.get("owner"), repository.get("name"))
                ]
                if not matches or (
                    "codeForge" in repository
                    and not any(forge(repo) == repository["codeForge"] for repo in matches)
                ):
                    report.add(
                        path,
                        "hooks.repository",
                        "Hook repository must be attached to the Factory in factory.yaml",
                        where + "/repository",
                    )
                elif len({forge(repo) for repo in matches}) > 1 and "codeForge" not in repository:
                    report.add(
                        path,
                        "hooks.repository_ambiguous",
                        "Hook repository reference requires a codeForge to disambiguate",
                        where + "/repository",
                    )
                segments = location.split("/")
                if (
                    _absolute(location)
                    or "\\" in location
                    or ".." in segments
                    or any(segment == "" for segment in segments)
                ):
                    report.add(
                        path,
                        "hooks.path",
                        "Hook path in a repository must be relative, use / separators "
                        "and contain no .. segment",
                        where + "/path",
                    )
            elif not _absolute(location):
                report.add(
                    path,
                    "hooks.path",
                    "Hook path without a repository must be absolute for the runner OS",
                    where + "/path",
                )


def effective_hooks(tree) -> dict[str, list[dict]]:
    """Effective ordered hook sources per worker: worker list, then Factory list."""
    factory = tree.factory
    factory_hooks = factory.get("hooks") or []
    default_hooks = (factory.get("workerDefaults") or {}).get("hooks") or []
    result = {}
    for name, resource in tree.group("worker").items():
        own = resource.data["hooks"] if "hooks" in resource.data else default_hooks
        result[name] = deepcopy(list(own or [])) + deepcopy(list(factory_hooks))
    return result


def hooks_summary(tree) -> dict:
    """Value-light summary of declared hooks and SuperQode enforcement support."""
    declared = []
    for path, pointer, sources, scope in hook_declarations(tree):
        if not isinstance(sources, list):
            continue
        for index, source in enumerate(sources):
            if not isinstance(source, dict):
                continue
            declared.append(
                {
                    "path": path,
                    "pointer": f"{pointer}/{index}",
                    "scope": scope,
                    "format": source.get("format"),
                    "strict": bool(source.get("strict", False)),
                    "onAsk": source.get("onAsk", "deny"),
                    "allowDeferred": bool(source.get("allowDeferred", False)),
                    "in_repository": isinstance(source.get("repository"), dict),
                    "supported": source.get("format") in SUPPORTED_HOOK_FORMATS,
                }
            )
    effective = effective_hooks(tree)
    unsupported = sorted(
        name
        for name, sources in effective.items()
        if any(
            s.get("format") not in SUPPORTED_HOOK_FORMATS for s in sources if isinstance(s, dict)
        )
    )
    return {
        "declared": declared,
        "effective_counts": {name: len(sources) for name, sources in sorted(effective.items())},
        "supported_formats": sorted(SUPPORTED_HOOK_FORMATS),
        "workers_with_unsupported_hooks": unsupported,
        "enforced": not unsupported,
    }


def shared_references(tree) -> list[dict]:
    """Locate shared component references: worker/blueprint/stage extends and shared staffing."""
    found = []

    def add(path, pointer, kind, reference):
        found.append({"path": path, "pointer": pointer, "kind": kind, "reference": reference})

    for resource in tree.group("worker").values():
        if "extends" in resource.data:
            add(resource.path, "/extends", "worker", resource.data["extends"])

    def scope(node, pointer):
        if not isinstance(node, dict):
            return
        if "extends" in node:
            add("factory.yaml", pointer + "/extends", "blueprint", node["extends"])
        worker = node.get("worker")
        if isinstance(worker, str) and _SHARED_WORKER.match(worker):
            add("factory.yaml", pointer + "/worker", "worker", worker)
        staffing = node.get("staffing")
        if isinstance(staffing, dict):
            for stage, worker in staffing.items():
                if isinstance(worker, str) and _SHARED_WORKER.match(worker):
                    add("factory.yaml", pointer + "/staffing/" + str(stage), "worker", worker)
        stages = node.get("stages")
        if isinstance(stages, dict):
            for name, stage in stages.items():
                scope(stage, pointer + "/stages/" + str(name).replace("~", "~0").replace("/", "~1"))

    if "blueprint" in tree.factory:
        scope(tree.factory["blueprint"], "/blueprint")
    return found
