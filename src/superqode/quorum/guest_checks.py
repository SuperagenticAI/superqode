"""SuperGauge bridge executed by the guest's installed Python, outside project imports."""

from __future__ import annotations

import argparse
from contextlib import contextmanager, suppress
from dataclasses import asdict
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, TYPE_CHECKING

from superqode.gauge.runners import load_verify_config, run_verification_suite
from superqode.gauge.runners.emitter import VerificationRun, required_verification_layers, _encoded
from superqode.gauge.record import sha256_bytes
from superqode.gauge.runners.executors import LayerResult, command_transcript
from superqode.sandbox.superagentos import project_bundle

if TYPE_CHECKING:
    from .superagentos import GuestWorkflow


@contextmanager
def capture_checks():
    outputs = []
    token = command_transcript.set(outputs)
    try:
        yield outputs
    finally:
        command_transcript.reset(token)


def _digest(root: Path) -> str:
    return hashlib.sha256(gzip.decompress(project_bundle(root))).hexdigest()


_STAGE_REQUEST = (
    "import os, sys, tempfile; "
    "fd, path = tempfile.mkstemp(prefix='sq-check-', suffix='.json'); "
    "os.fchmod(fd, 0o600); "
    "f = os.fdopen(fd, 'wb'); f.write(sys.stdin.buffer.read()); f.close(); "
    "print(os.path.realpath(path))"
)
_CLEANUP_REQUEST = (
    "import os, sys; p = sys.argv[1]; os.path.lexists(p) and not os.path.islink(p) and os.unlink(p)"
)


def guest_main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--request-file")
    args = parser.parse_args(argv)
    root = Path.cwd().resolve(strict=True)
    if args.request_file:
        req_path = Path(args.request_file)
        if req_path.is_symlink() or not req_path.is_absolute():
            raise ValueError("Invalid verification request path.")
        resolved = req_path.resolve(strict=True)
        if resolved.is_relative_to(root):
            raise ValueError("Keep verification request outside the workspace.")
        try:
            with os.fdopen(os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
                request = json.load(handle)
        finally:
            resolved.unlink(missing_ok=True)
    else:
        request = json.load(sys.stdin)
    if _digest(root) != request["snapshot"]:
        raise ValueError("Verifier fork does not match the frozen candidate.")
    # Never follow links created by a writer when installing the independent seal.
    folder = root / ".superqode"
    folder.mkdir(mode=0o700)
    (folder / "test-seal.json").write_text(request["seal"])
    with tempfile.TemporaryDirectory() as tmp, capture_checks() as outputs:
        config = Path(tmp) / "verify.yaml"
        config.write_text(request["config"])
        directory = Path(tmp) / "proof"
        run = run_verification_suite(root, load_verify_config(config), artifact_dir=directory)
        print(
            json.dumps(
                dict(
                    passed=run.passed,
                    record=run.record,
                    outputs=outputs,
                    manifest=json.loads((directory / "evidence-manifest.json").read_bytes()),
                )
            )
        )


def validate_guest_config(config) -> None:
    # A project may configure environment overrides for local checks. Never
    # carry an authorization header or provider credential to a guest.
    from .adapters import BLOCKED_API_KEY_ENV_VARS

    if any(
        k.upper() in BLOCKED_API_KEY_ENV_VARS
        or any(s in k.upper() for s in ("TOKEN", "SECRET", "PASSWORD", "API_KEY"))
        for k in config.target.env
    ) or any(
        k.lower() in {"authorization", "cookie", "x-api-key"}
        for check in config.api.checks
        for k in check.headers
    ):
        raise ValueError("Remove credential overrides from guest verification settings.")


def run_guest_checks(
    guest: GuestWorkflow, tree: Path, directory: Path, timeout: int, outputs: list[dict[str, Any]]
) -> VerificationRun:
    ctx = guest.ctx
    config_path = ctx.root / ctx.config.verify_config
    config = load_verify_config(config_path)
    validate_guest_config(config)
    # Send only typed check inputs. Comments and unknown YAML fields can contain
    # unrelated local settings and have no role in the verified configuration.
    encoded_config = _encoded(asdict(config))
    data = json.dumps(
        dict(
            config=encoded_config.decode(),
            snapshot=_digest(tree),
            seal=(ctx.root / ".superqode/test-seal.json").read_text(),
        )
    ).encode()
    with guest.verifier(tree):
        req_path = guest.execute(["python3", "-I", "-c", _STAGE_REQUEST], timeout=30, stdin=data)[
            "stdout"
        ].strip()
        if not req_path.startswith("/") or "\n" in req_path or "\0" in req_path:
            raise ValueError("Invalid guest verification request path.")
        try:
            result = guest.tracked(
                "",
                [
                    "python3",
                    "-I",
                    "-m",
                    "superqode.quorum.guest_checks",
                    "--request-file",
                    req_path,
                ],
                timeout,
            )
        finally:
            with suppress(Exception):
                guest.backend.exec(
                    guest.machine,
                    ["python3", "-I", "-c", _CLEANUP_REQUEST, req_path],
                    timeout_sec=10,
                )
    proof = json.loads(result["stdout"])
    manifest, record = proof["manifest"], proof["record"]
    if manifest["config_digest"] != sha256_bytes(encoded_config):
        raise ValueError("Guest checks used different verification settings.")
    if manifest["format"] != "supergauge.verify/1" or manifest[
        "required_layers"
    ] != required_verification_layers(config):
        raise ValueError("SuperGauge verification layers do not match the project configuration.")
    from superqode.gauge.app_verification import LAYERS

    layers = [LayerResult(**item) for item in manifest["layers"]]
    expected = [
        "verification.tests_preserved",
        *[LAYERS[name][0] for name in manifest["required_layers"]],
    ]
    if [layer.measure_id for layer in layers] != expected:
        raise ValueError("Missing required guest verification evidence.")
    outputs.extend(proof["outputs"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "record.yaml"
    path.write_text(json.dumps(record))
    (directory / "evidence-manifest.json").write_text(json.dumps(manifest))
    passed = (
        proof["passed"] is True
        and all(layer.passed is True for layer in layers)
        and record["decision"]["verdict"] != "reject"
    )
    return VerificationRun(passed, layers, record, path)


if __name__ == "__main__":
    guest_main()
