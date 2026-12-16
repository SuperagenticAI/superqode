"""Value-redacted inspection, explicitly separate from runtime capability."""

from .validation import validate


def inspect(root="."):
    report = validate(root)
    result = report.to_dict()
    result["format"] = "superqode.ofs-inspection/1"
    result["runtime_blockers"] = ["Run the OFS planner to assess execution adapter capabilities."]
    if not report.valid:
        return result
    tree = report.tree
    foreman = next(
        name
        for name, resource in tree.group("worker").items()
        if resource.data.get("workerRole") == "foreman"
    )
    result["foreman"] = foreman
    result["workers"] = {}
    skills = tree.group("skill").values()
    for name, resource in tree.group("worker").items():
        visible = {r.data["name"]: r.path for r in skills if r.path.startswith("skills/")}
        visible.update(
            {
                r.data["name"]: r.path
                for r in skills
                if r.path.startswith("workers/" + name + "/skills/")
            }
        )
        result["workers"][name] = {
            "role": resource.data.get("workerRole") or "custom",
            "skills": visible,
        }
        if "blueprint" not in tree.factory:
            result["workers"][name]["spawnable_by"] = resource.data.get("spawnableBy", [foreman])

    stages = []

    def scope(node, parent=None):
        for name, stage in node["stages"].items():
            edge = stage["to"]
            stages.append(
                {
                    "name": name,
                    "scope": parent,
                    "worker": stage["worker"],
                    "session": "inline" if stage["worker"] == node["worker"] else "child_run",
                    "nested": "stages" in stage,
                    "conditional_edges": isinstance(edge, list),
                    "gate_count": len(stage.get("gates", {})),
                }
            )
            if "stages" in stage:
                scope(stage, name)

    if "blueprint" in tree.factory:
        scope(tree.factory["blueprint"])
    result["stages"] = stages
    if tree.factory.get("schemaVersion") == "0.2.0":
        from .hooks import hooks_summary, shared_references

        result["hooks"] = hooks_summary(tree)
        result["shared_components"] = [
            {key: ref[key] for key in ("path", "pointer", "kind")}
            for ref in shared_references(tree)
        ]
    result["runner_platforms"] = {
        name: resource.data.get("platform", {}).get("os", "linux")
        for name, resource in tree.group("runner").items()
    }
    result["inspection_notice"] = (
        "Prompts, rubrics, secret bindings, MCP values and extension payloads are not emitted. Validation does not establish runtime support or absence of secrets in source files."
    )
    return result
