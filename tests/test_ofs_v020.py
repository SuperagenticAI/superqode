"""OFS v0.2.0 hooks, shared components, version selection and extension point."""

import hashlib
import json
from pathlib import Path
import shutil

import pytest
import yaml
from jsonschema import Draft202012Validator

from superqode.ofs import extensions
from superqode.ofs._schemas_v020 import SCHEMA_SHA256_V020, SCHEMA_TEXTS_V020, UPSTREAM_COMMIT_V020
from superqode.ofs.__main__ import main
from superqode.ofs.hooks import effective_hooks
from superqode.ofs.inspection import inspect
from superqode.ofs.planning import prepare
from superqode.ofs.resolution import resolve
from superqode.ofs.validation import validate

FIXTURES = Path(__file__).parent / "fixtures" / "ofs"
V01 = FIXTURES / "v0.1" / "reviewed-change"
HOOKS = FIXTURES / "v0.2.0" / "hooks"
SHARED = FIXTURES / "v0.2.0" / "shared-components"
GAUGE = FIXTURES / "v0.2.0" / "supergauge-extension"


@pytest.fixture
def hooks(tmp_path):
    destination = tmp_path / "hooks"
    shutil.copytree(HOOKS, destination)
    return destination


def edit(path, transform):
    if path.suffix == ".md":
        text = path.read_text()
        _, front, body = text.split("---\n", 2)
        data = yaml.safe_load(front) or {}
        transform(data)
        path.write_text("---\n" + yaml.safe_dump(data, sort_keys=False) + "---\n" + body)
    else:
        data = yaml.safe_load(path.read_text())
        transform(data)
        path.write_text(yaml.safe_dump(data, sort_keys=False))


def codes(report):
    return {d.code for d in report.diagnostics}


def warning_codes(report):
    return {w.code for w in report.warnings}


def test_v020_schemas_are_pinned_and_well_formed():
    assert len(SCHEMA_TEXTS_V020) == 9
    assert UPSTREAM_COMMIT_V020 == "b1eb020dfc8de1c475c6bfdc8d2a9b6274370785"
    for name, text in SCHEMA_TEXTS_V020.items():
        assert hashlib.sha256(text.encode()).hexdigest() == SCHEMA_SHA256_V020[name]
        Draft202012Validator.check_schema(json.loads(text))
    factory = json.loads(SCHEMA_TEXTS_V020["factory.schema.json"])
    assert factory["properties"]["schemaVersion"]["const"] == "0.2.0"


def test_v01_fixture_still_validates_against_v01_schemas():
    result = validate(V01).to_dict()
    assert result["valid"], result
    assert result["schema_version"] == "0.1"
    assert result["declared_schema_version"] == "0.1"
    assert result["upstream_commit"] == "a2e08ab586c0c962b19a74cec89781c8bd6f88fa"
    assert result["warnings"] == []
    assert result["supported_schema_versions"] == ["0.1", "0.2.0"]


def test_v020_fixture_without_new_fields_is_valid(tmp_path):
    destination = tmp_path / "plain"
    shutil.copytree(V01, destination)
    factory = destination / "factory.yaml"
    factory.write_text(
        factory.read_text().replace('schemaVersion: "0.1"', 'schemaVersion: "0.2.0"')
    )
    result = validate(destination).to_dict()
    assert result["valid"], result
    assert result["schema_version"] == "0.2.0"
    assert result["upstream_commit"] == UPSTREAM_COMMIT_V020


def test_unknown_schema_version_is_reported_clearly(hooks):
    edit(hooks / "factory.yaml", lambda d: d.update(schemaVersion="0.3.0"))
    report = validate(hooks)
    assert not report.valid
    assert codes(report) == {"version.unsupported"}
    result = report.to_dict()
    assert result["schema_version"] == "0.3.0"
    assert result["declared_schema_version"] == "0.3.0"
    assert result["upstream_commit"] is None


def test_hooks_in_v01_tree_are_rejected_with_version_message(tmp_path):
    destination = tmp_path / "old"
    shutil.copytree(HOOKS, destination)
    edit(destination / "factory.yaml", lambda d: d.update(schemaVersion="0.1"))
    report = validate(destination)
    assert not report.valid
    assert "version.hooks" in codes(report)


def test_shared_components_in_v01_tree_are_rejected_with_version_message(tmp_path):
    destination = tmp_path / "old-shared"
    shutil.copytree(SHARED, destination)
    edit(destination / "factory.yaml", lambda d: d.update(schemaVersion="0.1"))
    report = validate(destination)
    assert "version.shared_component" in codes(report)


def test_hooks_fixture_is_valid_and_warns_about_unsupported_enforcement():
    report = validate(HOOKS)
    assert report.valid, report.diagnostics
    warnings = [w for w in report.warnings if w.code == "hooks.unsupported_format"]
    assert len(warnings) == 3
    assert {(w.path, w.pointer) for w in warnings} == {
        ("factory.yaml", "/hooks/0"),
        ("factory.yaml", "/workerDefaults/hooks/0"),
        ("workers/reviewer/worker.md", "/hooks/0"),
    }
    assert {w.severity for w in warnings} == {"warning"}
    assert {w["severity"] for w in report.to_dict()["warnings"]} == {"warning"}


def test_effective_hooks_follow_v020_inheritance_and_order():
    tree = validate(HOOKS).tree
    effective = effective_hooks(tree)
    assert [h["path"] for h in effective["foreman"]] == [".cursor", "/etc/factory-hooks"]
    assert [h["path"] for h in effective["reviewer"]] == ["tools/hooks", "/etc/factory-hooks"]
    # An empty worker list clears workerDefaults but cannot remove Factory hooks.
    assert [h["path"] for h in effective["quiet"]] == ["/etc/factory-hooks"]
    resolved = resolve(tree)
    assert resolved["workers"]["reviewer"]["effectiveHooks"] == effective["reviewer"]


def test_v01_resolution_is_unchanged():
    resolved = resolve(validate(V01).tree)
    assert all("effectiveHooks" not in worker for worker in resolved["workers"].values())


def test_inspection_reports_hooks_without_hook_paths(capsys):
    result = inspect(HOOKS)
    assert result["hooks"]["effective_counts"] == {"foreman": 2, "quiet": 1, "reviewer": 2}
    assert result["hooks"]["enforced"] is False
    assert result["hooks"]["supported_formats"] == []
    assert "/etc/factory-hooks" not in json.dumps(result)


def test_planning_blocks_unsupported_hook_enforcement():
    plan = prepare(HOOKS)
    assert "hooks_enforcement_adapter_required" in plan["blockers"]
    assert "hooks_enforcement_adapter_required" not in prepare(V01)["blockers"]


@pytest.mark.parametrize(
    "source,code",
    [
        ({"format": "cursor", "path": "relative/hooks"}, "hooks.path"),
        (
            {
                "format": "cursor",
                "repository": {"owner": "acme-eng", "name": "storefront"},
                "path": "../outside",
            },
            "hooks.path",
        ),
        (
            {
                "format": "cursor",
                "repository": {"owner": "acme-eng", "name": "storefront"},
                "path": "/absolute",
            },
            "hooks.path",
        ),
        (
            {
                "format": "cursor",
                "repository": {"owner": "other", "name": "repo"},
                "path": ".cursor",
            },
            "hooks.repository",
        ),
    ],
)
def test_hook_location_rules(hooks, source, code):
    edit(hooks / "factory.yaml", lambda d: d.update(hooks=[source]))
    report = validate(hooks)
    assert not report.valid
    assert code in codes(report)


def test_allow_deferred_requires_repository(hooks):
    edit(
        hooks / "factory.yaml",
        lambda d: d.update(hooks=[{"format": "cursor", "path": "/hooks", "allowDeferred": True}]),
    )
    assert not validate(hooks).valid


def test_unknown_hook_fields_are_rejected(hooks):
    edit(
        hooks / "factory.yaml",
        lambda d: d.update(hooks=[{"format": "cursor", "path": "/hooks", "command": "x"}]),
    )
    assert "schema.additionalProperties" in codes(validate(hooks))


def test_shared_components_fail_instead_of_being_dropped():
    report = validate(SHARED)
    assert not report.valid
    unresolved = [d for d in report.diagnostics if d.code == "shared_component.unresolved"]
    assert {(d.path, d.pointer) for d in unresolved} == {
        ("workers/task-worker/worker.md", "/extends"),
        ("factory.yaml", "/blueprint/stages/engineering/extends"),
    }
    with pytest.raises(ValueError):
        prepare(SHARED)


def test_malformed_shared_reference_fails_schema(tmp_path):
    destination = tmp_path / "bad-shared"
    shutil.copytree(SHARED, destination)
    edit(
        destination / "workers/task-worker/worker.md",
        lambda d: d.update(extends="elsewhere/task-worker"),
    )
    assert "schema.pattern" in codes(validate(destination))


def test_supergauge_extension_is_preserved_and_reported_unhandled():
    # Without the built-in SuperGauge handler, a declared extension stays opaque.
    extensions.REGISTRY.unregister(extensions.SUPERGAUGE_EXTENSION)
    extensions.BUILTIN_SUPERGAUGE = False
    try:
        result = validate(GAUGE).to_dict()
    finally:
        extensions.BUILTIN_SUPERGAUGE = True
    assert result["valid"], result
    assert result["supergauge"]["status"] == "declared_unhandled"
    assert result["supergauge"]["locations"] == [
        {"path": "factory.yaml", "pointer": "/x-supergauge"}
    ]
    assert "extension.supergauge_unhandled" in {w["code"] for w in result["warnings"]}
    assert "placeholder" not in json.dumps(result["extensions"])


def test_registered_supergauge_handler_receives_sites_and_can_reject():
    from superqode.ofs.validation import Diagnostic

    seen = []

    def handler(tree, sites):
        seen.extend(sites)
        return [
            Diagnostic(sites[0].path, "supergauge.example", "Rejected by handler", sites[0].pointer)
        ]

    extensions.REGISTRY.register(extensions.SUPERGAUGE_EXTENSION, handler)
    try:
        report = validate(GAUGE)
    finally:
        extensions.REGISTRY.unregister(extensions.SUPERGAUGE_EXTENSION)
    assert len(seen) == 1 and seen[0].value == {"placeholder": True}
    assert report.extensions["supergauge"]["status"] == "handled"
    assert "supergauge.example" in codes(report)
    assert "extension.supergauge_unhandled" not in warning_codes(report)


def test_failing_supergauge_handler_fails_closed():
    def handler(tree, sites):
        raise RuntimeError("boom")

    extensions.REGISTRY.register(extensions.SUPERGAUGE_EXTENSION, handler)
    try:
        report = validate(GAUGE)
    finally:
        extensions.REGISTRY.unregister(extensions.SUPERGAUGE_EXTENSION)
    assert "extension.supergauge_error" in codes(report)


def test_cli_prints_version_and_warnings(capsys):
    assert main(["validate", str(HOOKS)]) == 0
    out = capsys.readouterr().out
    assert "OFS v0.2.0 document validation: valid" in out
    assert "warning [hooks.unsupported_format]" in out
    assert main(["validate", str(V01)]) == 0
    assert "OFS v0.1 document validation: valid" in capsys.readouterr().out
