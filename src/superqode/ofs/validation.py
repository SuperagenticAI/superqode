"""Pinned schema checks and OFS cross-file invariants; never admits execution."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re

from jsonschema import Draft202012Validator
from referencing import Registry, Resource as SchemaResource

from ._schemas import SCHEMA_TEXTS, UPSTREAM_COMMIT
from ._schemas_v020 import SCHEMA_TEXTS_V020, UPSTREAM_COMMIT_V020
from .extensions import extension_report
from .hooks import check_hooks, hook_declarations, shared_references
from .reader import InvalidTree, Reader, Tree

# Declared schemaVersion -> (schema texts, pinned upstream commit).
SCHEMA_SETS = {
    "0.1": (SCHEMA_TEXTS, UPSTREAM_COMMIT),
    "0.2.0": (SCHEMA_TEXTS_V020, UPSTREAM_COMMIT_V020),
}


@dataclass(frozen=True)
class Diagnostic:
    path: str
    code: str
    message: str
    pointer: str = ""
    severity: str = "error"


@dataclass
class Report:
    diagnostics: list[Diagnostic] = field(default_factory=list)
    tree: Tree | None = field(default=None, repr=False)
    warnings: list[Diagnostic] = field(default_factory=list)
    schema_version: str | None = None
    extensions: dict | None = field(default=None, repr=False)

    @property
    def valid(self):
        return self.tree is not None and not self.diagnostics

    def add(self, path, code, message, pointer=""):
        if len(self.diagnostics) < 100:
            self.diagnostics.append(Diagnostic(path, code, message, pointer))

    def warn(self, path, code, message, pointer=""):
        if len(self.warnings) < 100:
            self.warnings.append(Diagnostic(path, code, message, pointer, "warning"))

    def to_dict(self):
        if self.schema_version is None:
            version, upstream_commit = "0.1", SCHEMA_SETS["0.1"][1]
        elif self.schema_version in SCHEMA_SETS:
            version, upstream_commit = self.schema_version, SCHEMA_SETS[self.schema_version][1]
        else:
            version, upstream_commit = self.schema_version, None
        result = {
            "format": "superqode.ofs-validation/1",
            "schema_version": version,
            "upstream_commit": upstream_commit,
            "valid": self.valid,
            "diagnostics": [vars(d) for d in self.diagnostics],
            "resources": {kind: len(items) for kind, items in sorted(self.tree.resources.items())}
            if self.tree
            else {},
            "source_digest": self.tree.digest if self.tree else None,
            "execution_supported": None,
            "execution_assessed": False,
            "execution_started": False,
        }
        # Added for v0.2.0 reporting; the v0.1 fields above keep their meaning.
        result["declared_schema_version"] = self.schema_version
        result["supported_schema_versions"] = list(SCHEMA_SETS)
        result["warnings"] = [vars(w) for w in self.warnings]
        if self.extensions is not None:
            result.update(self.extensions)
        return result


def _schemas(version="0.1"):
    schemas = {name: json.loads(text) for name, text in SCHEMA_SETS[version][0].items()}
    registry = Registry()
    for name, schema in schemas.items():
        registry = registry.with_resource(name, SchemaResource.from_contents(schema))
    return {
        name.removesuffix(".schema.json"): Draft202012Validator(schema, registry=registry)
        for name, schema in schemas.items()
    }


def _declared_version(tree):
    version = tree.factory.get("schemaVersion")
    return version if isinstance(version, str) else None


def _v01_only_fields(report):
    """Explain v0.2.0 fields used under schemaVersion 0.1 instead of a bare schema error."""
    tree = report.tree
    for path, pointer, _sources, _scope in hook_declarations(tree):
        report.add(
            path,
            "version.hooks",
            'hooks requires schemaVersion "0.2.0"; OFS 0.1 does not accept hooks',
            pointer,
        )
    for ref in shared_references(tree):
        report.add(
            ref["path"],
            "version.shared_component",
            'Shared components (extends) require schemaVersion "0.2.0"',
            ref["pointer"],
        )


def _shared_components(report):
    for ref in shared_references(report.tree):
        report.add(
            ref["path"],
            "shared_component.unresolved",
            "SuperQode cannot resolve shared components; the referenced component is not "
            "available locally and is not omitted silently",
            ref["pointer"],
        )


def _extensions(report):
    summary, sites, handler = extension_report(report.tree)
    report.extensions = summary
    if sites and handler is None:
        for site in sites:
            report.warn(
                site.path,
                "extension.supergauge_unhandled",
                "x-supergauge is declared but no SuperGauge handler is registered; "
                "the extension is preserved and not interpreted",
                site.pointer,
            )
    elif sites:
        try:
            produced = handler(report.tree, sites) or []
        except Exception:  # A handler failure must not pass silently.
            report.add(sites[0].path, "extension.supergauge_error", "SuperGauge handler failed")
            return
        for item in produced:
            if isinstance(item, Diagnostic) and item.severity == "warning":
                report.warn(item.path, item.code, item.message, item.pointer)
                continue
            if not isinstance(item, Diagnostic):
                report.add(
                    sites[0].path,
                    "extension.supergauge_error",
                    "SuperGauge handler returned an invalid diagnostic",
                )
                continue
            report.add(item.path, item.code, item.message, item.pointer)


def validate(root=".") -> Report:
    report = Report()
    try:
        report.tree = Reader(root).load()
    except InvalidTree as exc:
        report.add(exc.path, exc.code, exc.message)
        return report
    report.schema_version = _declared_version(report.tree)
    if report.schema_version is not None and report.schema_version not in SCHEMA_SETS:
        report.add(
            "factory.yaml",
            "version.unsupported",
            "Unsupported OFS schemaVersion; supported versions are 0.1 and 0.2.0",
            "/schemaVersion",
        )
        return report
    version = report.schema_version or "0.1"
    validators = _schemas(version)
    for kind, resources in sorted(report.tree.resources.items()):
        if kind == "skill":
            continue
        for resource in resources.values():
            for error in validators[kind].iter_errors(resource.data):
                pointer = "/" + "/".join(
                    str(p).replace("~", "~0").replace("/", "~1") for p in error.absolute_path
                )
                # Never echo values, enum candidates, prompts or credential material.
                report.add(
                    resource.path,
                    "schema." + str(error.validator),
                    "OFS schema constraint failed: " + str(error.validator),
                    pointer,
                )
    if version == "0.1":
        _v01_only_fields(report)
    elif not report.diagnostics:
        _shared_components(report)
    if not report.diagnostics:
        _invariants(report)
    if not report.diagnostics and version == "0.2.0":
        check_hooks(report)
    if not report.diagnostics:
        from .supergauge import register_builtin

        register_builtin()
        _extensions(report)
        if version == "0.2.0":
            from .hooks import hooks_summary

            summary = hooks_summary(report.tree)
            for item in summary["declared"]:
                if not item["supported"]:
                    report.warn(
                        item["path"],
                        "hooks.unsupported_format",
                        "SuperQode does not enforce OFS hook sources; this hook is reported, "
                        "not applied, and planning blocks execution for affected workers",
                        item["pointer"],
                    )
    return report


def _targets(edges):
    return [edges] if isinstance(edges, str) else [edge["stage"] for edge in edges]


def _blueprint(report, foreman):
    tree = report.tree
    blueprint = tree.factory.get("blueprint")
    if blueprint is None:
        return {}
    workers, stages, containment = tree.group("worker"), {}, {}
    if blueprint["worker"] != foreman:
        report.add("factory.yaml", "blueprint.foreman", "Root blueprint worker must be the foreman")

    def scope(node, ancestry=()):
        owner = node["worker"]
        if owner not in workers:
            report.add("factory.yaml", "reference.worker", "Blueprint references an unknown worker")
        siblings = node["stages"]
        entry = _targets(node["start"]["to"])
        if any(target not in siblings for target in entry):
            report.add("factory.yaml", "blueprint.start", "Scope entry must target a sibling stage")
        graph = {}
        for name, stage in siblings.items():
            if name in stages:
                report.add(
                    "factory.yaml", "blueprint.identity", "Stage names must be globally unique"
                )
            stages[name] = stage
            if stage["worker"] not in workers:
                report.add("factory.yaml", "reference.worker", "Stage references an unknown worker")
            graph[name] = _targets(stage["to"])
            if any(target != "end" and target not in siblings for target in graph[name]):
                report.add(
                    "factory.yaml",
                    "blueprint.edge",
                    "Stage edges must target sibling stages or end",
                )
            if "stages" in stage:
                child = stage["worker"]
                containment.setdefault(owner, set()).add(child)
                if child == foreman or child in (*ancestry, owner):
                    report.add(
                        "factory.yaml",
                        "blueprint.containment",
                        "Nested worker containment must be acyclic and exclude the root foreman",
                    )
                scope(stage, (*ancestry, owner))
        seen, pending = set(), list(entry)
        while pending:
            name = pending.pop()
            if name not in seen:
                seen.add(name)
                pending.extend(graph.get(name, []))
        if "end" not in seen:
            report.add(
                "factory.yaml",
                "blueprint.reachability",
                "Every scope must have a path from start to end",
            )

    scope(blueprint)
    done, active = set(), set()

    def acyclic(worker):
        if worker in active:
            return False
        if worker in done:
            return True
        active.add(worker)
        for child in containment.get(worker, ()):
            if not acyclic(child):
                return False
        active.remove(worker)
        done.add(worker)
        return True

    if not all(acyclic(worker) for worker in containment):
        report.add(
            "factory.yaml", "blueprint.containment", "Worker containment graph contains a cycle"
        )
    return stages


def _invariants(report):
    tree = report.tree
    factory = tree.factory
    workers, runners = tree.group("worker"), tree.group("runner")
    foremen = [
        name for name, resource in workers.items() if resource.data.get("workerRole") == "foreman"
    ]
    foreman = foremen[0] if len(foremen) == 1 else None
    if foreman is None:
        report.add(
            "factory.yaml", "workers.foreman", "Factory must contain exactly one foreman worker"
        )
    stages = _blueprint(report, foreman)
    forges = factory.get("codeForges", [])
    repositories = factory["repositories"]

    def forge(repo):
        return repo.get("codeForge", forges[0] if len(forges) == 1 else None)

    if len(forges) > 1 and any("codeForge" not in repo for repo in repositories):
        report.add(
            "factory.yaml",
            "repositories.forge",
            "Repositories must specify codeForge when multiple forges are declared",
        )

    def runner_reference(path, data):
        if data.get("runner") is not None and data["runner"] not in runners:
            report.add(path, "reference.runner", "Runner reference must match a runner file")

    def required_repos(path, data):
        for requested in data.get("requiredRepos", []):
            matches = [
                repo
                for repo in repositories
                if (repo["owner"], repo["name"]) == (requested["owner"], requested["name"])
            ]
            identities = {forge(repo) for repo in matches}
            if len(identities) > 1 and "codeForge" not in requested:
                report.add(
                    path,
                    "repositories.ambiguous",
                    "Repository reference requires a codeForge to disambiguate",
                )
            if (
                not matches
                or "codeForge" in requested
                and not any(forge(repo) == requested["codeForge"] for repo in matches)
            ):
                report.add(
                    path,
                    "reference.repository",
                    "Required repository must be declared in factory.yaml",
                )

    for key in ("workerDefaults", "scorerDefaults"):
        runner_reference("factory.yaml", factory.get(key, {}))
    for name, resource in workers.items():
        data = resource.data
        runner_reference(resource.path, data)
        required_repos(resource.path, data)
        if "spawnableBy" in data:
            if "blueprint" in factory:
                report.add(
                    resource.path,
                    "workers.spawning",
                    "spawnableBy is forbidden when a blueprint is declared",
                )
            if any(parent not in workers for parent in data["spawnableBy"]):
                report.add(
                    resource.path,
                    "reference.worker",
                    "spawnableBy must reference existing sibling workers",
                )

    for resource in tree.group("automation").values():
        data = resource.data
        runner_reference(resource.path, data)
        required_repos(resource.path, data)
        if "stage" in data and data["stage"] not in stages:
            report.add(
                resource.path, "reference.stage", "Automation stage must exist in the blueprint"
            )
        if "stage" not in data and data.get("worker", foreman) not in workers:
            report.add(resource.path, "reference.worker", "Automation worker must exist")
        unnamed = sum(
            1
            for trigger in data["triggers"]
            if "schedule" in trigger and trigger["schedule"].get("name") is None
        )
        if unnamed > 1:
            report.add(
                resource.path,
                "automation.schedule",
                "At most one inline schedule per automation may omit its name",
            )

    for resource in tree.group("webhook").values():
        header = resource.data.get("deliveryIdHeader")
        if header is not None and (
            re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", header) is None
            or header.lower()
            in {
                "authorization",
                "proxy-authorization",
                "cookie",
                "set-cookie",
                "x-api-key",
                "api-key",
            }
        ):
            report.add(
                resource.path,
                "webhook.delivery_header",
                "Delivery identity must use a non-credential HTTP header",
            )

    def target(resource):
        data = resource.data
        for worker in data.get("workers", [data["worker"]] if "worker" in data else []):
            if worker not in workers:
                report.add(
                    resource.path,
                    "reference.worker",
                    "Evaluation target must reference an existing worker",
                )
        for stage in data.get("stages", [data["stage"]] if "stage" in data else []):
            if stage not in stages:
                report.add(
                    resource.path,
                    "reference.stage",
                    "Evaluation target must reference an existing blueprint stage",
                )

    for kind in ("scorer", "benchmark-suite"):
        names = set()
        for identity, resource in tree.group(kind).items():
            data = resource.data
            target(resource)
            runner_reference(resource.path, data)
            if data["name"] in names:
                report.add(
                    resource.path,
                    "evaluation.identity",
                    "Evaluation display names must be unique within their resource kind",
                )
            names.add(data["name"])
            if kind == "scorer":
                if not resource.body.strip():
                    report.add(resource.path, "scorer.rubric", "Scorer rubric must be non-empty")
                labels = data["labels"]
                values = [label["value"] for label in labels]
                passing = [label["score"] >= data["passingScore"] for label in labels]
                if len(values) != len(set(values)) or not any(passing) or all(passing):
                    report.add(
                        resource.path,
                        "scorer.labels",
                        "Labels must be unique and include passing and failing classifications",
                    )
            else:
                runner_reference(resource.path, data.get("correctnessScorer", {}))
                actual = {
                    key.split("/", 1)[1]
                    for key in tree.group("benchmark-task")
                    if key.split("/", 1)[0] == identity
                }
                if set(data.get("tasks", [])) != actual:
                    report.add(
                        resource.path,
                        "benchmark.tasks",
                        "Suite manifest and task files must correspond exactly",
                    )
                variants = [variant["name"] for variant in data.get("configurations", [])]
                if len(variants) != len(set(variants)):
                    report.add(
                        resource.path,
                        "benchmark.configurations",
                        "Configuration names must be unique within a suite",
                    )
                for variant in data.get("configurations", []):
                    for override in variant.get("workers", []):
                        if override["worker"] not in workers:
                            report.add(
                                resource.path,
                                "reference.worker",
                                "Benchmark overrides must reference existing workers",
                            )
    for identity, resource in tree.group("benchmark-task").items():
        if identity.split("/", 1)[0] not in tree.group("benchmark-suite"):
            report.add(
                resource.path, "benchmark.suite", "Benchmark tasks require a parent suite manifest"
            )

    skill_names = set()
    for resource in tree.group("skill").values():
        data = resource.data
        # Discover names for OFS precedence, without claiming full Agent Skills validation.
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            report.add(resource.path, "skill.name", "Skill frontmatter requires a non-empty name")
            continue
        parts = resource.path.split("/")
        scope = parts[1] if parts[0] == "workers" else None
        if scope is not None and scope not in workers:
            report.add(
                resource.path, "reference.worker", "Worker-scoped skills require an existing worker"
            )
        key = scope, name
        if key in skill_names:
            report.add(
                resource.path,
                "skill.identity",
                "Skill names must be unique within a visibility scope",
            )
        skill_names.add(key)
