#!/usr/bin/env python3
"""Vendor a reviewed SuperGauge checker tag; never downloads source.

Reads every file from one git ref of a local SuperGauge clone (default: the
checker tag), so uncommitted changes in that clone never leak into SuperQode.
The vendored files are written byte for byte and their SHA-256 digests are
recorded in src/superqode/gauge/schema/supergauge-contract.json, which the
contract test checks. The corpus expectations are produced by running the
upstream checker itself at that ref.

    python scripts/sync_supergauge_contract.py --source ../supergauge --ref checker-v0.5.0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "src/superqode/gauge/schema/supergauge-contract.json"
FILES = {
    "conformance/check.py": "src/superqode/gauge/conformance/check.py",
    "conformance/checker-version.json": "src/superqode/gauge/conformance/checker-version.json",
    "conformance/app_verification.py": "src/superqode/gauge/app_verification.py",
    "schema/agent-quality-record.schema.json": "src/superqode/gauge/schema/agent-quality-record.schema.json",
    "schema/a2a-request.schema.json": "src/superqode/gauge/schema/a2a-request.schema.json",
    "schema/layer-result.schema.json": "src/superqode/gauge/schema/layer-result.schema.json",
    "conformance/fixtures/app-verification.json": "tests/fixtures/gauge-app-verification.json",
}
LEVEL_LINE = "highest level met: "


def _git(source: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(source), *args])


def _corpus_dir(ref: str) -> str:
    return f"tests/fixtures/supergauge/{ref}"


def _expected(checkout: Path, examples: list[str]) -> dict[str, dict]:
    """Run the upstream checker at the ref over each example."""
    checker = checkout / "conformance" / "check.py"
    expected = {}
    for name in examples:
        record = checkout / "conformance" / "examples" / name
        report = subprocess.run(
            [sys.executable, str(checker), str(record)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        level = next(
            line.removeprefix(LEVEL_LINE).strip().split(" ", 1)[0]
            for line in report.splitlines()
            if line.startswith(LEVEL_LINE)
        )
        release = subprocess.run(
            [sys.executable, str(checker), str(record), "--require-ship", "--quiet"],
            capture_output=True,
            check=False,
        )
        expected[name] = {
            "level": None if level == "none" else level,
            "release_permitted": release.returncode == 0,
        }
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--ref", default="checker-v0.5.0")
    args = parser.parse_args()
    source = args.source.resolve()
    revision = _git(source, "rev-parse", f"{args.ref}^{{commit}}").decode().strip()
    digests = {}

    def vendor(original: str, target: str) -> None:
        content = _git(source, "show", f"{revision}:{original}")
        destination = ROOT / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        digests[target] = hashlib.sha256(content).hexdigest()

    for original, target in FILES.items():
        vendor(original, target)

    corpus = _corpus_dir(args.ref)
    examples = sorted(
        Path(path).name
        for path in _git(source, "ls-tree", "--name-only", revision, "conformance/examples/")
        .decode()
        .split()
        if path.endswith((".yaml", ".yml", ".json"))
    )
    for name in examples:
        vendor(f"conformance/examples/{name}", f"{corpus}/examples/{name}")
    vendor("conformance/fixtures/release-policy.json", f"{corpus}/release-policy.json")

    with tempfile.TemporaryDirectory() as directory:
        checkout = Path(directory)
        archive = _git(source, "archive", revision)
        subprocess.run(["tar", "-x", "-C", str(checkout)], input=archive, check=True)
        expected = _expected(checkout, examples)
        registry = {}
        for path in sorted((checkout / "measures").glob("*.md")):
            head = path.read_text().split("---", 2)[1]
            fields = dict(line.split(":", 1) for line in head.splitlines() if ":" in line)
            registry[path.stem] = fields["type"].strip()

    manifest_path = f"{corpus}/expected.json"
    content = (
        json.dumps({"ref": args.ref, "commit": revision, "examples": expected}, indent=2) + "\n"
    ).encode()
    (ROOT / manifest_path).write_bytes(content)
    digests[manifest_path] = hashlib.sha256(content).hexdigest()

    registry_path = "src/superqode/gauge/schema/measure-registry.json"
    content = (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode()
    (ROOT / registry_path).write_bytes(content)
    digests[registry_path] = hashlib.sha256(content).hexdigest()

    manifest = {
        "source": "https://github.com/SuperagenticAI/supergauge",
        "source_tag": args.ref,
        "source_base_commit": revision,
        "source_has_uncommitted_changes": False,
        "files": dict(sorted(digests.items())),
    }
    (ROOT / CONTRACT).write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
