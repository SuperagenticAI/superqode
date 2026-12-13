import importlib.util
from importlib import metadata
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def checker():
    path = Path(__file__).parents[1] / "apps/macos/scripts/check-runtime-dependencies.py"
    spec = importlib.util.spec_from_file_location("runtime_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check


def dist(name, version="1.0", requires=None):
    return SimpleNamespace(metadata={"Name": name}, version=version, requires=requires or [])


@pytest.mark.parametrize("manifest", [None, "invalid", "[]", '{"lock_sha256":"old"}'])
def test_stale_or_missing_runtime_cannot_skip_rebuild(tmp_path, manifest):
    script = Path(__file__).parents[1] / "apps/macos/scripts/check-runtime-lock.py"
    spec = importlib.util.spec_from_file_location("runtime_lock", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    lock = tmp_path / "uv.lock"
    lock.write_text("current lock")
    payload = tmp_path / "runtime"
    payload.mkdir()
    if manifest is not None:
        (payload / "manifest.json").write_text(manifest)
    assert not module.matches_lock(payload, lock)


def test_matching_lock_requires_an_executable_interpreter(tmp_path):
    script = Path(__file__).parents[1] / "apps/macos/scripts/check-runtime-lock.py"
    spec = importlib.util.spec_from_file_location("runtime_lock", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    lock = tmp_path / "uv.lock"
    lock.write_bytes(b"current lock")
    (tmp_path / "manifest.json").write_text(
        json.dumps({"lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest()})
    )
    assert not module.matches_lock(tmp_path, lock)
    python = tmp_path / "python/bin/python3"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\n")
    python.chmod(0o755)
    assert module.matches_lock(tmp_path, lock)
    lock.write_text("changed lock")
    assert not module.matches_lock(tmp_path, lock)


def test_empty_scan_cannot_claim_compatibility():
    assert checker()([])["errors"]


def test_overlay_order_and_transitive_extra_requirements():
    report = checker()(
        [
            dist("app", requires=["client[auth]>=1"]),
            dist("client", "1.1", ['keylib>=2; extra == "auth"']),
            dist("client", "1.0"),  # Shadowed base copy must not override the overlay.
            dist("keylib", "2.1"),
        ]
    )
    assert report == {"packages": 3, "requirements": 2, "errors": []}


def test_incompatible_overlay_and_missing_dependencies_are_reported():
    report = checker()([dist("app", requires=["sdk<2", "absent>=1"]), dist("sdk", "2.0")])
    assert len(report["errors"]) == 2


def test_reused_runtime_is_checked_against_current_engine_requirements(tmp_path):
    script = Path(__file__).parents[1] / "apps/macos/scripts/refresh-engine-metadata.py"
    spec = importlib.util.spec_from_file_location("refresh_metadata", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    backend = tmp_path / "backend"
    package = backend / "superqode"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('__version__ = "2.38.0"\n')
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "2.38.0"\ndependencies = ["mcp==2.3.0"]\n')
    module.refresh(tmp_path, project)
    engine = list(metadata.distributions(path=[str(backend)]))

    # An internally consistent older SDK still cannot satisfy the new engine.
    old = checker()([*engine, dist("mcp", "1.26.0")])
    assert old["errors"] == ["superqode: mcp 1.26.0 does not satisfy ==2.3.0"]
    missing = checker()([*engine, dist("mcp", "2.3.0", ["mcp-types==2.3.0"])])
    assert missing["errors"] == ["mcp: missing mcp-types"]
    refreshed = checker()(
        [*engine, dist("mcp", "2.3.0", ["mcp-types==2.3.0"]), dist("mcp-types", "2.3.0")]
    )
    assert refreshed["errors"] == []
