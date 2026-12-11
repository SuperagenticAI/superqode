#!/usr/bin/env python3
"""Vendor reviewed SuperGauge contracts and fixtures; never downloads source."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "conformance/checker-version.json": "src/superqode/gauge/schema/checker-version.json",
    "conformance/app_verification.py": "src/superqode/gauge/app_verification.py",
    "schema/agent-quality-record.schema.json": "src/superqode/gauge/schema/agent-quality-record.schema.json",
    "schema/a2a-request.schema.json": "src/superqode/gauge/schema/a2a-request.schema.json",
    "schema/layer-result.schema.json": "src/superqode/gauge/schema/layer-result.schema.json",
    "conformance/fixtures/app-verification.json": "tests/fixtures/gauge-app-verification.json",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    revision = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    digests = {}
    for original, target in FILES.items():
        content = (source / original).read_bytes()
        destination = ROOT / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        digests[target] = hashlib.sha256(content).hexdigest()
    registry = {}
    for path in sorted((source / "measures").glob("*.md")):
        head = path.read_text().split("---", 2)[1]
        fields = dict(line.split(":", 1) for line in head.splitlines() if ":" in line)
        registry[path.stem] = fields["type"].strip()
    registry_path = "src/superqode/gauge/schema/measure-registry.json"
    content = (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode()
    (ROOT / registry_path).write_bytes(content)
    digests[registry_path] = hashlib.sha256(content).hexdigest()
    manifest = {
        "source": "https://github.com/SuperagenticAI/supergauge",
        "source_base_commit": revision,
        "source_has_uncommitted_changes": bool(
            subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True)
        ),
        "files": digests,
    }
    (ROOT / "src/superqode/gauge/schema/supergauge-contract.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
