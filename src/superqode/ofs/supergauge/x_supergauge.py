#!/usr/bin/env python3
"""Validate x-supergauge extension sites in an Open Factory Spec tree.

    python examples/ofs/x_supergauge.py examples/ofs/0.2.0/factory

Reference logic for an OFS extension handler. diagnostics_for_sites() takes the
captured sites (any objects or dicts with path, pointer and value) and returns
plain diagnostic dicts {severity, code, path, pointer, message}, so a host such
as SuperQode's extensions.REGISTRY handler can wrap them in its own Diagnostic
type. Needs pyyaml; jsonschema is required for full validation and its absence
is reported as an error (fail closed).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

# Vendored into SuperQode: paths point at the copies beside this file instead of
# the SuperGauge repository root.
HERE = Path(__file__).resolve().parent
SCHEMA = HERE / "schema" / "x-supergauge.schema.json"
MEASURES = HERE / "measures"
FLOORS = HERE / "profiles" / "floors"
KEY = "x-supergauge"

STAGE_POINTER = re.compile(r"^(/blueprint)(/stages/[^/]+)+/x-supergauge$")
HOOK_POINTER = re.compile(r"^(/workerDefaults)?/hooks/\d+/x-supergauge$")


def _get(site: Any, name: str) -> Any:
    return site.get(name) if isinstance(site, dict) else getattr(site, name)


def _escape(part: Any) -> str:
    return str(part).replace("~", "~0").replace("/", "~1")


def _walk(value: Any, path: str, pointer: str, found: list[dict]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_pointer = pointer + "/" + _escape(key)
            if key == KEY:
                found.append({"path": path, "pointer": child_pointer, "value": child})
                continue
            _walk(child, path, child_pointer, found)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            _walk(child, path, f"{pointer}/{i}", found)


def _frontmatter(text: str) -> Any:
    import yaml

    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return yaml.safe_load(match.group(1)) if match else None


def load_tree(root: Path) -> dict[str, Any]:
    """Map relative path to parsed document for the resources that can carry x- keys."""
    import yaml

    docs: dict[str, Any] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.suffix == ".yaml":
            docs[rel] = yaml.safe_load(path.read_text(encoding="utf-8"))
        elif path.name in {"worker.md", "automation.md", "scorer.md"}:
            docs[rel] = _frontmatter(path.read_text(encoding="utf-8"))
    return docs


def collect_sites(docs: dict[str, Any]) -> list[dict]:
    found: list[dict] = []
    for rel, doc in docs.items():
        _walk(doc, rel, "", found)
    return found


def _node(doc: Any, pointer: str) -> Any:
    node = doc
    for part in pointer.strip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[int(part)] if isinstance(node, list) else node.get(part)
    return node


def diagnostics_for_sites(sites: list[Any], docs: dict[str, Any] | None = None) -> list[dict]:
    diags: list[dict] = []

    def add(severity: str, code: str, site: Any, message: str) -> None:
        diags.append({
            "severity": severity,
            "code": code,
            "path": _get(site, "path") if site is not None else "factory.yaml",
            "pointer": _get(site, "pointer") if site is not None else "",
            "message": message,
        })

    try:
        import jsonschema
    except ImportError:
        add("error", "sg.schema-unavailable", None, "jsonschema is not installed; x-supergauge values were not validated")
        jsonschema = None
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    policies, stages, guards = [], [], []
    for site in sites:
        value, path, pointer = _get(site, "value"), _get(site, "path"), _get(site, "pointer")
        if jsonschema is not None:
            errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(value), key=str)
            if errors:
                best = jsonschema.exceptions.best_match(errors)
                where = "/".join(map(str, best.absolute_path)) or "(value)"
                add("error", "sg.schema", site, f"{where}: {best.message}")
                continue
        kind = value.get("kind") if isinstance(value, dict) else None
        if kind == "policy":
            if path != "factory.yaml" or pointer != "/x-supergauge":
                add("error", "sg.location", site, "a policy belongs at the factory.yaml root (/x-supergauge)")
            policies.append(site)
        elif kind == "verify-stage":
            if path != "factory.yaml" or not STAGE_POINTER.match(pointer):
                add("error", "sg.location", site, "verify-stage belongs on a blueprint stage")
            stages.append(site)
        elif kind == "merge-guard":
            if path != "factory.yaml" or not HOOK_POINTER.match(pointer):
                add("error", "sg.location", site, "merge-guard belongs on a factory hook source (OFS 0.2.0 hooks)")
            else:
                guards.append(site)
        elif kind == "task-set":
            if not re.match(r"^benchmarks/[^/]+/suite\.yaml$", path) or pointer != "/x-supergauge":
                add("error", "sg.location", site, "task-set belongs at the root of a benchmark suite.yaml")
        if path.startswith("scorers/"):
            add("error", "sg.scorer-gate", site, "scorers are advisory; they cannot carry SuperGauge policy or gates")

    if not policies:
        add("error", "sg.policy-missing", None, "no x-supergauge policy at the factory.yaml root")
        return diags
    if len(policies) > 1:
        for site in policies[1:]:
            add("error", "sg.policy-duplicate", site, "only one x-supergauge policy is allowed")
    policy = _get(policies[0], "value")
    if not stages:
        add("error", "sg.verify-stage-missing", policies[0], "no blueprint stage is marked kind: verify-stage")

    profile = policy.get("profile", "")
    if FLOORS.is_dir() and not (FLOORS / f"{profile[3:]}.yaml").is_file():
        add("error", "sg.profile-unknown", policies[0], f"no published floors for {profile}")
    if MEASURES.is_dir():
        for mid in policy.get("requiredMeasures", []):
            if not (MEASURES / f"{mid}.md").is_file() and not mid.startswith("x-"):
                add("error", "sg.measure-unknown", policies[0], f"requiredMeasures: {mid} is not a registered measure")

    factory = (docs or {}).get("factory.yaml") or {}
    version = str(factory.get("schemaVersion", ""))
    if guards:
        for site in guards:
            source = _node(factory, _get(site, "pointer").rsplit("/", 1)[0]) if factory else None
            if isinstance(source, dict) and source.get("strict") is not True:
                add("warning", "sg.guard-not-strict", site, "merge-guard hook source should set strict: true")
    elif policy.get("requireShip") and version and version != "0.1":
        add("warning", "sg.guard-missing", policies[0], "requireShip is set but no hook source is marked merge-guard; enforce in CI instead")
    if policy.get("tier") == "T2" and factory:
        stages_doc = json.dumps((factory.get("blueprint") or {}))
        if '"gates"' not in stages_doc:
            add("error", "sg.t2-human-gate", policies[0], "T2 requires a human gate in the blueprint")
    if "0" * 40 == str((policy.get("checker") or {}).get("commit")):
        add("warning", "sg.checker-unpinned", policies[0], "checker.commit is a placeholder; pin the real tag commit and sha256")
    return diags


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    docs = load_tree(Path(argv[0]))
    diags = diagnostics_for_sites(collect_sites(docs), docs)
    print(json.dumps(diags, indent=2))
    return 1 if any(d["severity"] == "error" for d in diags) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
