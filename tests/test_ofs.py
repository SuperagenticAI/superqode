"""OFS document and tree semantics, independent of live native factory runs."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml
from jsonschema import Draft202012Validator

from superqode.ofs._schemas import SCHEMA_SHA256, SCHEMA_TEXTS, UPSTREAM_COMMIT
from superqode.ofs.__main__ import main
from superqode.ofs.inspection import inspect
from superqode.ofs.reader import mapping
from superqode.ofs.validation import validate


def write(root, path, data, body=None):
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False)
    destination.write_text("---\n" + text + "---\n" + body if body is not None else text)


@pytest.fixture
def factory(tmp_path):
    write(
        tmp_path,
        "factory.yaml",
        {
            "schemaVersion": "0.1",
            "name": "test",
            "repositories": [],
            "workerDefaults": {"model": "auto"},
        },
    )
    write(tmp_path, "workers/foreman/worker.md", {"workerRole": "foreman"}, "Coordinate work.\n")
    return tmp_path


def change(root, transform):
    data = yaml.safe_load((root / "factory.yaml").read_text())
    transform(data)
    write(root, "factory.yaml", data)


def blueprint(root, stages=None):
    change(
        root,
        lambda d: d.update(
            blueprint={
                "worker": "foreman",
                "start": {"to": "prepare"},
                "stages": stages
                or {"prepare": {"worker": "foreman", "prompt": "Prepare", "to": "end"}},
            }
        ),
    )


def codes(root):
    return {d.code for d in validate(root).diagnostics}


def test_minimal_tree_and_example_are_valid_without_execution(factory):
    for root in (factory, Path(__file__).parents[1] / "examples/ofs/reviewed-change"):
        result = validate(root).to_dict()
        assert result["valid"], result
        assert not result["execution_started"] and not result["execution_supported"]
        assert result["upstream_commit"] == UPSTREAM_COMMIT


def test_all_pinned_schemas_are_well_formed_and_preserve_source_hashes():
    assert len(SCHEMA_TEXTS) == 9
    for name, text in SCHEMA_TEXTS.items():
        assert hashlib.sha256(text.encode()).hexdigest() == SCHEMA_SHA256[name]
        Draft202012Validator.check_schema(json.loads(text))


@pytest.mark.parametrize(
    "raw",
    [
        "schemaVersion: '0.1'\nschemaVersion: '0.1'\n",
        "[]\n",
        "scalar\n",
        "date: 2026-12-10\n",
        "value: .nan\n",
        "value: &recursive {again: *recursive}\n",
        "? [complex, key]\n: value\n",
        "---\nname: a\n---\nname: b\n",
    ],
)
def test_invalid_yaml_is_rejected_without_echoing_source(factory, raw):
    (factory / "factory.yaml").write_text(raw)
    result = validate(factory)
    assert not result.valid
    assert result.diagnostics[0].code == "yaml"


@pytest.mark.parametrize(
    "text", ["workerRole: foreman", "---\nworkerRole: foreman\n", "\ufeff---\n---\n"]
)
def test_markdown_fences_are_required(factory, text):
    (factory / "workers/foreman/worker.md").write_text(text)
    assert "frontmatter" in codes(factory)


def test_crlf_and_comments_only_frontmatter(factory):
    write(factory, "workers/helper/worker.md", {}, "Help")
    (factory / "workers/helper/worker.md").write_bytes(
        b"---\r\n# inherit defaults\r\n---\r\nRaw **body**\r\n"
    )
    report = validate(factory)
    assert report.valid
    assert report.tree.group("worker")["helper"].body == "Raw **body**\n"


@pytest.mark.parametrize(
    "metadata",
    [{"workerRole": "FOREMAN"}, {"unknown": True}, {"model": "a", "harness": {"type": "b"}}],
)
def test_strict_worker_core_schema(factory, metadata):
    write(factory, "workers/foreman/worker.md", metadata, "body")
    assert any(code.startswith("schema.") for code in codes(factory))


def test_unknown_extensions_are_preserved_and_not_interpreted(factory):
    change(
        factory,
        lambda d: d.update(
            {"x-custom": {"prompt": {"file": "/outside/secret"}, "token": "private-marker"}}
        ),
    )
    result = validate(factory)
    assert result.valid
    assert result.tree.factory["x-custom"]["token"] == "private-marker"
    assert "private-marker" not in json.dumps(inspect(factory))


@pytest.mark.parametrize("role", [None, "custom"])
def test_exactly_one_foreman_required(factory, role):
    write(factory, "workers/foreman/worker.md", {"workerRole": role}, "body")
    assert "workers.foreman" in codes(factory)


def test_duplicate_foreman_and_unknown_spawn_parent(factory):
    write(
        factory,
        "workers/second/worker.md",
        {"workerRole": "foreman", "spawnableBy": ["missing"]},
        "body",
    )
    assert {"workers.foreman", "reference.worker"} <= codes(factory)


def test_spawning_defaults_and_empty_allowlist(factory):
    write(factory, "workers/open/worker.md", {}, "body")
    write(factory, "workers/closed/worker.md", {"spawnableBy": []}, "body")
    result = inspect(factory)
    assert result["workers"]["open"]["spawnable_by"] == ["foreman"]
    assert result["workers"]["closed"]["spawnable_by"] == []


def test_spawnable_by_forbidden_with_blueprint(factory):
    blueprint(factory)
    write(factory, "workers/helper/worker.md", {"spawnableBy": []}, "body")
    assert "workers.spawning" in codes(factory)


@pytest.mark.parametrize(
    "mutate,expected",
    [
        (lambda b: b.update(worker="missing"), "blueprint.foreman"),
        (lambda b: b["start"].update(to="end"), "blueprint.start"),
        (lambda b: b["stages"]["prepare"].update(to="missing"), "blueprint.edge"),
        (lambda b: b["stages"]["prepare"].update(to="prepare"), "blueprint.reachability"),
        (lambda b: b["stages"]["prepare"].update(worker="missing"), "reference.worker"),
    ],
)
def test_blueprint_cross_file_invariants(factory, mutate, expected):
    blueprint(factory)
    change(factory, lambda d: mutate(d["blueprint"]))
    assert expected in codes(factory)


def test_loops_and_disconnected_direct_entry_stages_are_valid(factory):
    blueprint(factory)
    change(
        factory,
        lambda d: d["blueprint"]["stages"].update(
            {
                "prepare": {
                    "worker": "foreman",
                    "prompt": "prepare",
                    "to": [
                        {"stage": "prepare", "when": "revise"},
                        {"stage": "end", "when": "done"},
                    ],
                },
                "direct": {"worker": "foreman", "prompt": "direct", "to": "end"},
            }
        ),
    )
    write(
        factory,
        "automations/direct/automation.md",
        {"stage": "direct", "triggers": [{"provider": "custom", "event": "ready"}]},
        "Start",
    )
    assert validate(factory).valid


def test_nested_scopes_and_session_classification(factory):
    write(factory, "workers/helper/worker.md", {}, "body")
    blueprint(
        factory,
        {
            "prepare": {
                "worker": "helper",
                "start": {"to": "inner"},
                "stages": {"inner": {"worker": "helper", "prompt": "inner", "to": "end"}},
                "to": "end",
            }
        },
    )
    result = inspect(factory)
    assert result["valid"]
    assert [stage["session"] for stage in result["stages"]] == ["child_run", "inline"]
    assert result["stages"][1]["scope"] == "prepare"


def test_nested_scope_cannot_reuse_foreman(factory):
    blueprint(
        factory,
        {
            "prepare": {
                "worker": "foreman",
                "start": {"to": "inner"},
                "stages": {"inner": {"worker": "foreman", "prompt": "inner", "to": "end"}},
                "to": "end",
            }
        },
    )
    assert "blueprint.containment" in codes(factory)


def test_stage_names_are_globally_unique(factory):
    write(factory, "workers/helper/worker.md", {}, "body")
    blueprint(
        factory,
        {
            "prepare": {
                "worker": "helper",
                "start": {"to": "duplicate"},
                "stages": {"duplicate": {"worker": "helper", "prompt": "x", "to": "end"}},
                "to": "end",
            },
            "duplicate": {"worker": "foreman", "prompt": "x", "to": "end"},
        },
    )
    assert "blueprint.identity" in codes(factory)


@pytest.mark.parametrize(
    "path", ["../outside.md", "/etc/passwd", "stages/../../outside.md", "stages\\outside.md"]
)
def test_prompt_path_cannot_escape(factory, path):
    blueprint(factory)
    change(factory, lambda d: d["blueprint"]["stages"]["prepare"].update(prompt={"file": path}))
    assert "path" in codes(factory)


def test_arbitrary_inside_root_prompt_is_captured_and_changes_digest(factory):
    blueprint(factory)
    (factory / "custom.md").write_text("first")
    change(
        factory, lambda d: d["blueprint"]["stages"]["prepare"].update(prompt={"file": "custom.md"})
    )
    first = validate(factory)
    assert first.valid and first.tree.files["custom.md"] == b"first"
    (factory / "custom.md").write_text("second")
    assert validate(factory).tree.digest != first.tree.digest


@pytest.mark.parametrize("link_path", ["workers/foreman/worker.md", "runners", "custom.md"])
def test_symlinks_are_rejected(factory, tmp_path, link_path):
    target = tmp_path / "outside"
    target.write_text("---\nworkerRole: foreman\n---\nbody")
    path = factory / link_path
    if path.exists():
        path.unlink()
    path.symlink_to(target)
    if link_path == "custom.md":
        blueprint(factory)
        change(
            factory,
            lambda d: d["blueprint"]["stages"]["prepare"].update(prompt={"file": "custom.md"}),
        )
    assert not validate(factory).valid


def test_fifo_is_rejected_without_open_blocking(factory):
    os.mkfifo(factory / "workers/foreman/pipe")
    assert "file" in codes(factory)


def test_file_limit_and_non_utf8_resource(factory, monkeypatch):
    import superqode.ofs.reader as reader

    monkeypatch.setattr(reader, "MAX_FILE_BYTES", 10)
    assert "limit" in codes(factory)
    monkeypatch.undo()
    (factory / "workers/foreman/worker.md").write_bytes(b"\xff")
    assert "encoding" in codes(factory)


def test_runner_references_include_defaults_and_scorers(factory):
    change(factory, lambda d: d["workerDefaults"].update(runner="missing"))
    assert "reference.runner" in codes(factory)
    write(
        factory,
        "runners/missing.yaml",
        {"platform": {"os": "linux", "linux": {"dockerImage": "test"}}},
    )
    assert validate(factory).valid


def test_multiforge_and_required_repository_disambiguation(factory):
    change(
        factory,
        lambda d: d.update(
            codeForges=["github", "gitlab"],
            repositories=[
                {"owner": "acme", "name": "api", "codeForge": "github"},
                {"owner": "acme", "name": "api", "codeForge": "gitlab", "deferred": True},
            ],
        ),
    )
    write(
        factory,
        "workers/helper/worker.md",
        {"requiredRepos": [{"owner": "acme", "name": "api"}]},
        "body",
    )
    assert "repositories.ambiguous" in codes(factory)
    write(
        factory,
        "workers/helper/worker.md",
        {"requiredRepos": [{"owner": "acme", "name": "api", "codeForge": "gitlab"}]},
        "body",
    )
    assert validate(factory).valid
    write(
        factory,
        "workers/helper/worker.md",
        {"requiredRepos": [{"owner": "acme", "name": "missing"}]},
        "body",
    )
    assert "reference.repository" in codes(factory)


@pytest.mark.parametrize(
    "data,expected",
    [
        ({"worker": "missing", "triggers": [{"provider": "x", "event": "x"}]}, "reference.worker"),
        ({"stage": "missing", "triggers": [{"provider": "x", "event": "x"}]}, "reference.stage"),
        (
            {"stage": "prepare", "model": "auto", "triggers": [{"provider": "x", "event": "x"}]},
            "schema.not",
        ),
        ({"triggers": [{"provider": "schedule", "event": "cron_fired"}]}, "schema.required"),
        (
            {"triggers": [{"provider": "x", "event": "x", "schedule": {"cron": "@daily"}}]},
            "schema.not",
        ),
        (
            {
                "triggers": [
                    {"provider": "schedule", "event": "cron_fired", "schedule": {"cron": "@daily"}}
                ]
                * 2
            },
            "automation.schedule",
        ),
    ],
)
def test_automation_rules(factory, data, expected):
    write(factory, "automations/start/automation.md", data, "Start")
    assert expected in codes(factory)


@pytest.mark.parametrize(
    "header",
    [
        "Authorization",
        "Cookie",
        "proxy-authorization",
        "X-Api-Key",
        "bad header",
        "X-Event\nInjected",
    ],
)
def test_delivery_header_cannot_be_credential_header(factory, header):
    write(
        factory, "webhooks/source.yaml", {"secretName": "HOOK_SECRET", "deliveryIdHeader": header}
    )
    assert "webhook.delivery_header" in codes(factory)


def scorer():
    return {
        "name": "Quality",
        "scopeMode": "task",
        "labels": [{"value": "pass", "score": 1}, {"value": "fail", "score": 0}],
        "passingScore": 1,
    }


@pytest.mark.parametrize(
    "mutate,body,expected",
    [
        (lambda d: None, "", "scorer.rubric"),
        (
            lambda d: d.update(
                labels=[{"value": "same", "score": 1}, {"value": "same", "score": 0}]
            ),
            "rubric",
            "scorer.labels",
        ),
        (lambda d: d.update(passingScore=0), "rubric", "scorer.labels"),
        (lambda d: d.update(stages=["missing"]), "rubric", "schema.oneOf"),
    ],
)
def test_scorer_rules(factory, mutate, body, expected):
    data = scorer()
    mutate(data)
    write(factory, "scorers/quality/scorer.md", data, body)
    assert expected in codes(factory)


def test_scorer_names_and_targets(factory):
    data = scorer()
    data.pop("scopeMode")
    data["stages"] = ["missing"]
    write(factory, "scorers/a/scorer.md", data, "rubric")
    write(factory, "scorers/b/scorer.md", data, "rubric")
    assert {"reference.stage", "evaluation.identity"} <= codes(factory)


def test_benchmark_manifest_matrix_and_exact_commit_pins(factory):
    suite = {
        "name": "Replay",
        "worker": "foreman",
        "tasks": ["first"],
        "configurations": [
            {"name": "baseline", "workers": [{"worker": "foreman", "model": "auto"}]}
        ],
    }
    task = {
        "title": "Task",
        "prompt": "Request",
        "successCriteria": "Expected",
        "startingRepoRefs": ["github:acme/api@" + "a" * 40],
    }
    write(factory, "benchmarks/replay/suite.yaml", suite)
    assert "benchmark.tasks" in codes(factory)
    write(factory, "benchmarks/replay/tasks/first.yaml", task)
    assert validate(factory).valid
    task["startingRepoRefs"] = ["github:acme/api@main"]
    write(factory, "benchmarks/replay/tasks/first.yaml", task)
    assert any(c.startswith("schema.") for c in codes(factory))


def test_orphan_benchmark_task(factory):
    write(
        factory,
        "benchmarks/orphan/tasks/first.yaml",
        {"title": "Task", "prompt": "Request", "successCriteria": "Expected"},
    )
    assert "benchmark.suite" in codes(factory)


def test_worker_local_skills_shadow_shared_skills(factory):
    write(factory, "skills/check/SKILL.md", {"name": "check", "description": "shared"}, "shared")
    write(
        factory,
        "workers/foreman/skills/check/SKILL.md",
        {"name": "check", "description": "local"},
        "local",
    )
    result = inspect(factory)
    assert result["valid"]
    assert result["workers"]["foreman"]["skills"] == {
        "check": "workers/foreman/skills/check/SKILL.md"
    }


def test_inspection_does_not_emit_sensitive_values(factory, capsys):
    change(
        factory,
        lambda d: d.update(
            mcpServers={
                "example": {
                    "url": "https://invalid.example",
                    "headers": {"Authorization": "secret-marker"},
                }
            }
        ),
    )
    assert main(["inspect", str(factory), "--json"]) == 0
    result = capsys.readouterr().out
    assert "secret-marker" not in result
    assert not json.loads(result)["execution_supported"]
    change(factory, lambda d: d.update(unknown="invalid-private-value"))
    assert main(["validate", str(factory), "--json"]) == 1
    assert "invalid-private-value" not in capsys.readouterr().out


def test_validation_has_no_execution_network_or_write_paths(factory, monkeypatch):
    import socket

    def forbidden(*args, **kwargs):
        pytest.fail("Offline OFS validation attempted an external side effect")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    original_open = os.open

    def readonly(path, flags, *args, **kwargs):
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", readonly)
    assert validate(factory).valid


def test_standalone_import_does_not_load_native_engines():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import superqode.ofs; assert not any(n.startswith(('superqode.harness', 'superqode.factory', 'superqode.workorders', 'litellm')) for n in sys.modules)",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_yaml_parser_does_not_mutate_native_yaml_loader():
    assert yaml.safe_load("value: first\nvalue: second\n") == {"value": "second"}
    with pytest.raises(ValueError):
        mapping("value: first\nvalue: second\n", "test.yaml")


def test_snapshot_is_repeatable_and_extensions_change_digest(factory):
    before = validate(factory).tree.digest
    assert validate(factory).tree.digest == before
    change(factory, lambda d: d.update({"x-example": {"opaque": "preserved"}}))
    assert validate(factory).tree.digest != before


@pytest.mark.parametrize(
    "data",
    [
        {"platform": {"os": "linux"}},
        {"platform": {"os": "windows", "linux": {"dockerImage": "test"}}},
        {"platform": {"os": "macos", "linux": {"dockerImage": "test"}}},
        {"platform": {"os": "linux", "linux": {"dockerImage": "test"}, "mac": {}}},
    ],
)
def test_runner_platform_rules(factory, data):
    write(factory, "runners/test.yaml", data)
    assert any(code.startswith("schema.") for code in codes(factory))


@pytest.mark.parametrize(
    "data",
    [
        {"authMode": "signature", "secretName": "HOOK_SECRET"},
        {"authMode": "token", "secretName": "HOOK_SECRET", "signatureScheme": "github"},
        {"authMode": "token"},
    ],
)
def test_webhook_authentication_declarations(factory, data):
    write(factory, "webhooks/test.yaml", data)
    assert any(code.startswith("schema.") for code in codes(factory))


@pytest.mark.parametrize(
    "limit,value", [("MAX_ENTRIES", 2), ("MAX_TOTAL_BYTES", 10), ("MAX_DEPTH", 1)]
)
def test_tree_resource_limits_fail_closed(factory, monkeypatch, limit, value):
    import superqode.ofs.reader as reader

    monkeypatch.setattr(reader, limit, value)
    assert not validate(factory).valid


def test_resource_files_cannot_hide_in_wrong_layout(factory):
    write(factory, "workers/nested/extra/worker.md", {}, "body")
    assert "layout" in codes(factory)


def test_benchmark_duplicate_variants_and_unknown_workers(factory):
    variant = {"name": "same", "workers": [{"worker": "missing", "model": "auto"}]}
    write(
        factory,
        "benchmarks/replay/suite.yaml",
        {"name": "Replay", "scopeMode": "task", "configurations": [variant, variant]},
    )
    assert {"benchmark.configurations", "reference.worker"} <= codes(factory)


def test_unnamed_runner_identity_is_rejected(factory):
    write(factory, "runners/.yaml", {"platform": {"os": "macos"}})
    assert "identity" in codes(factory)
