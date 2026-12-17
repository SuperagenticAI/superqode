"""SuperGauge x-supergauge handler, verify-stage projection and merge guard, offline."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

from superqode.ofs import extensions
from superqode.ofs import supergauge
from superqode.ofs.planning import prepare
from superqode.ofs.supergauge import ofs_to_aqr
from superqode.ofs.validation import validate

FIXTURES = Path(__file__).parent / "fixtures" / "supergauge-ofs"
VENDORED = Path(supergauge.__file__).parent
VERSIONS = ["0.1", "0.2.0"]


@pytest.fixture(autouse=True)
def fresh_registry():
    extensions.REGISTRY.unregister(extensions.SUPERGAUGE_EXTENSION)
    yield
    extensions.REGISTRY.unregister(extensions.SUPERGAUGE_EXTENSION)


def factory(version):
    return FIXTURES / version / "factory"


def edit_factory(root, transform):
    path = root / "factory.yaml"
    data = yaml.safe_load(path.read_text())
    transform(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def test_vendored_files_record_the_pinned_tag():
    assert supergauge.SUPERGAUGE_COMMIT == "c9778d4299f231b0498217a8311988f446b81dfb"
    assert supergauge.SUPERGAUGE_TAG == "checker-v0.4.0"
    pinned = {
        "schema/x-supergauge.schema.json": "3965cd6e0b65882cdd1d58182fb052943aafa473c53de7826421b1cbc68fbec9",
        "ofs_to_aqr.py": None,
        "hooks/supergauge/hooks.json": "2e189da5352a9080f61a46c09c1e342a4f8b7fe79ab2be80255de2fc4da57e43",
        "hooks/supergauge/merge_guard.py": "baca32177c221e305c2dac9dbea9c18a856fcb040941a9bdee35e97c50ae515f",
    }
    for name, digest in pinned.items():
        if digest:
            assert hashlib.sha256((VENDORED / name).read_bytes()).hexdigest() == digest
    assert "c9778d4299f231b0498217a8311988f446b81dfb" in (VENDORED / "__init__.py").read_text()
    manifest = VENDORED / "checker-files.sha256"
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == supergauge.CHECKER_FILES_SHA256
    entries = dict(
        (line.split()[1], line.split()[0])
        for line in manifest.read_text().splitlines()
        if line.strip()
    )
    assert entries["conformance/check.py"] == supergauge.CHECKER_SHA256
    assert "Apache License" in (VENDORED / "LICENSE-APACHE-2.0.txt").read_text()


@pytest.mark.parametrize("version", VERSIONS)
def test_example_trees_are_valid_and_handled(version):
    report = validate(factory(version))
    result = report.to_dict()
    assert result["valid"], result
    assert result["supergauge"]["status"] == "handled"
    assert result["supergauge"]["handler_registered"] is True
    assert result["supergauge"]["declared"] is True
    assert "sg.checker-unpinned" not in {w.code for w in report.warnings}
    assert "extension.supergauge_unhandled" not in {w.code for w in report.warnings}


def test_handler_errors_invalidate_the_tree(tmp_path):
    root = tmp_path / "factory"
    shutil.copytree(factory("0.2.0"), root)
    edit_factory(root, lambda d: d["x-supergauge"].update(tier="T9"))
    report = validate(root)
    assert not report.valid
    assert "sg.schema" in {d.code for d in report.diagnostics}


def test_handler_detects_misplaced_and_missing_policy(tmp_path):
    root = tmp_path / "factory"
    shutil.copytree(factory("0.1"), root)
    edit_factory(root, lambda d: d.pop("x-supergauge"))
    report = validate(root)
    assert not report.valid
    assert "sg.policy-missing" in {d.code for d in report.diagnostics}


def test_unknown_profile_and_measure_are_errors(tmp_path):
    root = tmp_path / "factory"
    shutil.copytree(factory("0.1"), root)

    def change(d):
        d["x-supergauge"]["requiredMeasures"] = ["no.such_measure"]

    edit_factory(root, change)
    assert "sg.measure-unknown" in {d.code for d in validate(root).diagnostics}


def test_custom_handler_is_not_replaced():
    extensions.REGISTRY.register(extensions.SUPERGAUGE_EXTENSION, lambda tree, sites: [])
    supergauge.register_builtin()
    assert extensions.REGISTRY.handler(extensions.SUPERGAUGE_EXTENSION) is not supergauge.handler


@pytest.mark.parametrize("version", VERSIONS)
def test_projection_matches_expected_aqr(version):
    root = FIXTURES / version
    evidence = json.loads((root / "evidence.json").read_text())
    expected = json.loads((root / "expected-aqr.json").read_text())
    assert ofs_to_aqr.project(root / "factory", evidence) == expected


def test_projection_cli_runs_offline():
    root = FIXTURES / "0.2.0"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "superqode.ofs.supergauge.ofs_to_aqr",
            str(root / "factory"),
            str(root / "evidence.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == json.loads((root / "expected-aqr.json").read_text())


def test_merge_guard_fails_closed_without_configuration():
    guard = VENDORED / "hooks" / "supergauge" / "merge_guard.py"
    env = {k: v for k, v in os.environ.items() if not k.startswith("SUPERGAUGE_")}
    proc = subprocess.run(
        [sys.executable, str(guard)],
        input=json.dumps({"command": "gh pr merge 1"}),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["permission"] == "deny"
    proc = subprocess.run(
        [sys.executable, str(guard)],
        input=json.dumps({"command": "ls"}),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert json.loads(proc.stdout)["permission"] == "allow"


def test_merge_guard_denies_when_checker_is_missing(tmp_path):
    root = FIXTURES / "0.2.0"
    record = root / "expected-aqr.json"
    candidate = json.loads(record.read_text())["subject"]["candidate"]["id"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("SUPERGAUGE_")}
    env.update(
        SUPERGAUGE_CHECK=str(tmp_path / "missing-check.py"),
        SUPERGAUGE_RECORD=str(record),
        SUPERGAUGE_CANDIDATE="not-" + str(candidate),
    )
    proc = subprocess.run(
        [sys.executable, str(VENDORED / "hooks" / "supergauge" / "merge_guard.py")],
        input=json.dumps({"command": "git push origin main"}),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    result = json.loads(proc.stdout)
    assert result["permission"] == "deny"
    assert "stale" in result["userMessage"]


def test_hooks_example_still_blocks_planning_in_superqode():
    plan = prepare(factory("0.2.0"))
    assert "hooks_enforcement_adapter_required" in plan["blockers"]


@pytest.mark.parametrize("version", VERSIONS)
def test_example_checker_pin_matches_by_sha256(version):
    # PINNING.md section 6: the examples pin the release commit before the tag,
    # whose checker files are identical, so match the sha256, not the tag commit.
    policy = yaml.safe_load((factory(version) / "factory.yaml").read_text())["x-supergauge"]
    checker = policy["checker"]
    assert checker["tag"] == supergauge.SUPERGAUGE_TAG
    assert checker["sha256"] == supergauge.CHECKER_SHA256
    assert checker["commit"] in supergauge.ACCEPTED_CHECKER_COMMITS
    assert checker["commit"] == supergauge.CHECKER_RELEASE_COMMIT


@pytest.mark.parametrize("version", VERSIONS)
def test_placeholder_checker_pin_still_warns(tmp_path, version):
    root = tmp_path / "factory"
    shutil.copytree(factory(version), root)
    edit_factory(
        root,
        lambda d: d["x-supergauge"]["checker"].update(commit="0" * 40, sha256="0" * 64),
    )
    assert "sg.checker-unpinned" in {w.code for w in validate(root).warnings}


def test_merge_guard_must_live_on_a_factory_hook(tmp_path):
    root = tmp_path / "factory"
    shutil.copytree(factory("0.2.0"), root)
    worker = root / "workers" / "foreman" / "worker.md"
    text = worker.read_text()
    _, front, body = text.split("---\n", 2)
    data = yaml.safe_load(front)
    data["hooks"] = [
        {
            "format": "cursor",
            "path": "/etc/worker-hooks",
            "x-supergauge": {"kind": "merge-guard", "version": "1"},
        }
    ]
    worker.write_text("---\n" + yaml.safe_dump(data, sort_keys=False) + "---\n" + body)
    report = validate(root)
    assert not report.valid
    assert {
        ("sg.location", d.path, d.pointer) for d in report.diagnostics if d.code == "sg.location"
    } == {("sg.location", "workers/foreman/worker.md", "/hooks/0/x-supergauge")}


def test_merge_guard_not_strict_warns_on_the_hook_source(tmp_path):
    root = tmp_path / "factory"
    shutil.copytree(factory("0.2.0"), root)

    def loosen(data):
        data["hooks"][0]["strict"] = False

    edit_factory(root, loosen)
    report = validate(root)
    assert report.valid, report.diagnostics
    assert {(w.code, w.path, w.pointer) for w in report.warnings if w.code.startswith("sg.")} == {
        ("sg.guard-not-strict", "factory.yaml", "/hooks/0/x-supergauge")
    }
