"""Run local verification and emit records with explicit evidence and authority."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from superqode.gauge.app_verification import LAYERS
from superqode.gauge.record import AgentQualityRecord, sha256_bytes, sha256_file
from .config import VerifyConfig
from .executors import (
    LayerResult,
    check_tests_preserved,
    run_accessibility_checks,
    run_api_checks,
    run_browser_checks,
    run_contract_checks,
    run_mobile_checks,
    run_performance_checks,
    run_security_checks,
)
from .runtime import AppRuntime


@dataclass
class VerificationRun:
    passed: bool
    layers: list[LayerResult] = field(default_factory=list)
    record: dict[str, Any] = field(default_factory=dict)
    record_path: Path | None = None
    html_report_path: Path | None = None
    pr_summary_path: Path | None = None


def _encoded(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def candidate_snapshot(root: Path, config: VerifyConfig, out_dir: Path) -> dict[str, Any]:
    """Digest tracked and nonignored source bytes, including dirty/untracked files."""
    excluded = [
        out_dir.resolve(),
        (root / ".superqode/verify-runs").resolve(),
        (root / ".superqode/verify-proof").resolve(),
    ]
    for name in LAYERS:
        suite = getattr(config, name)
        for key in ("report_path", "proof_dir"):
            rel = getattr(suite, key, "")
            if rel:
                excluded.append((root / rel).resolve())
    proc = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
        capture_output=True,
    )
    names = (
        [x.decode("utf-8", errors="surrogateescape") for x in proc.stdout.split(b"\0") if x]
        if proc.returncode == 0
        else [
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if not any(
                part in {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
                for part in p.relative_to(root).parts
            )
            and (p.is_file() or p.is_symlink())
        ]
    )
    entries = []
    for rel in sorted(set(names)):
        path = root / rel
        if any(
            path.resolve() == excluded_path or excluded_path in path.resolve().parents
            for excluded_path in excluded
        ):
            continue
        if path.is_symlink():
            entries.append(
                {"path": rel, "kind": "symlink", "digest": sha256_bytes(os.readlink(path).encode())}
            )
        elif path.is_file():
            entries.append(
                {
                    "path": rel,
                    "kind": "file",
                    "digest": sha256_file(path),
                    "executable": bool(path.stat().st_mode & 0o111),
                }
            )
        elif path.is_dir():
            raise ValueError("Materialize submodule/directory candidates before verification")
        else:
            entries.append({"path": rel, "kind": "deleted"})
    return {"format": "supergauge.candidate/1", "files": entries}


def required_verification_layers(config: VerifyConfig) -> list[str]:
    """Validate suite selection without starting a server or executing commands."""
    enabled = [name for name in LAYERS if getattr(config, name).enabled]
    required = config.required_layers or enabled
    if (
        not required
        or any(name not in LAYERS for name in required)
        or len(set(required)) != len(required)
    ):
        raise ValueError(
            "required_layers must name at least one unique supported verification layer"
        )
    if any(name not in enabled for name in required):
        raise ValueError("Every required verification layer must be enabled")
    if any(name not in required for name in enabled):
        raise ValueError("Every enabled verification layer must be required")
    return list(required)


def run_verification_suite(
    root: str | Path,
    config: VerifyConfig,
    *,
    artifact_dir: Path | None = None,
    quorum_advisory: dict[str, Any] | None = None,
    actor: str = "local-verifier",
) -> VerificationRun:
    root_path = Path(root).resolve()
    out_dir = (
        Path(artifact_dir).resolve()
        if artifact_dir
        else root_path / ".superqode/verify-runs/latest"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    before = candidate_snapshot(root_path, config, out_dir)
    required = required_verification_layers(config)
    layers = [check_tests_preserved(root_path, config.preserved_paths)]
    runners = {
        "api": run_api_checks,
        "contract": run_contract_checks,
        "browser": run_browser_checks,
        "mobile": run_mobile_checks,
        "accessibility": run_accessibility_checks,
        "performance": run_performance_checks,
        "security": run_security_checks,
    }
    try:
        with AppRuntime(root_path, config.target):
            for name in required:
                suite = getattr(config, name)
                if name == "mobile":
                    result = runners[name](root_path, suite, out_dir)
                else:
                    result = runners[name](root_path, config.target.base_url, suite, out_dir)
                layers.append(result)
    except (OSError, RuntimeError, TimeoutError, subprocess.TimeoutExpired) as exc:
        present = {layer.measure_id for layer in layers}
        for name in required:
            if LAYERS[name][0] not in present:
                layers.append(LayerResult(LAYERS[name][0], False, f"Runner failed: {exc}"))
    # Test commands must not rewrite the candidate or the approved test baseline.
    preserved_after = check_tests_preserved(root_path, config.preserved_paths)
    if not preserved_after.passed:
        layers[0] = preserved_after
    if before != candidate_snapshot(root_path, config, out_dir):
        layers[0] = LayerResult(
            "verification.tests_preserved", False, "Candidate content changed during verification"
        )
    manifest = {
        "format": "supergauge.verify/1",
        "candidate": before,
        "candidate_digest": sha256_bytes(_encoded(before)),
        "config_digest": sha256_bytes(_encoded(asdict(config))),
        "required_layers": required,
        "layers": [asdict(layer) for layer in layers],
    }
    manifest_path = out_dir / "evidence-manifest.json"
    manifest_path.write_bytes(_encoded(manifest))
    record = emit_verification_record(
        root_path=root_path,
        config=config,
        layers=layers,
        quorum_advisory=quorum_advisory,
        actor=actor,
        manifest_path=manifest_path,
        manifest=manifest,
    )
    record_path = out_dir / "record.yaml"
    record_path.write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    run = VerificationRun(
        all(layer.passed for layer in layers) and record["decision"]["verdict"] != "reject",
        layers,
        record,
        record_path,
    )
    from superqode.quorum.report import write_visual_reports

    run.html_report_path, run.pr_summary_path = write_visual_reports(
        root_path, out_dir, verification=run
    )
    return run


def emit_verification_record(
    *,
    root_path: Path,
    config: VerifyConfig,
    layers: list[LayerResult],
    quorum_advisory: dict[str, Any] | None = None,
    actor: str = "local-verifier",
    manifest_path: Path | None = None,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if manifest is None or manifest_path is None:
        raise ValueError("Verification records require a stored evidence manifest")
    candidate_digest = manifest["candidate_digest"]
    config_digest = manifest["config_digest"]
    required = manifest["required_layers"]
    record = AgentQualityRecord(
        profile={"id": config.profile, "version": "0.2", "tier": config.tier},
        subject={
            "agent": config.project_name,
            "harness_digest": config_digest,
            "code_digest": candidate_digest,
            "candidate": {"id": "working-tree", "digest": candidate_digest},
            "authority": {
                "sandbox": "host",
                "grant_digest": sha256_bytes(
                    _encoded(
                        {
                            "uid": os.geteuid(),
                            "cwd": str(root_path),
                            "sandbox": "host",
                            "network": "inherited",
                        }
                    )
                ),
            },
        },
        task_set={
            "manifest_digest": config_digest,
            "held_in": len(required),
            "held_out": 0,
            "sealed": False,
            "canary_ids": [],
        },
        assurance={
            "evaluator_independent": False,
            "integrity": {"metric_custody": "agent-writable", "hermetic_workspace": False},
            "evidence": {
                "ledger": str(manifest_path),
                "format": "supergauge.verify/1",
                "events": len(layers),
                "replayable": False,
            },
        },
    )
    for layer in layers:
        details = {
            k: v
            for k, v in layer.details.items()
            if k in {"engine", "platform", "scope"} or type(v) is int and k not in {"exit_code"}
        }
        # Only registered numeric evidence fields belong in the AQR. Diagnostics stay in the manifest.
        numeric_fields = {
            "endpoints_checked",
            "server_errors",
            "contracts_verified",
            "breaking_changes",
            "journeys_total",
            "journeys_passed",
            "page_errors",
            "console_errors",
            "failed_requests",
            "tests_total",
            "tests_passed",
            "crashes",
            "checks_total",
            "critical_violations",
            "serious_violations",
            "unlabeled_interactive_controls",
            "thresholds_failed",
            "critical_findings",
            "high_findings",
        }
        details = {
            k: v
            for k, v in details.items()
            if k in {"engine", "platform", "scope"} or k in numeric_fields
        }
        record.add_measure(
            layer.measure_id,
            layer.passed,
            artifact_digests=list(dict.fromkeys(layer.artifact_digests)) or None,
            **details,
        )
        record.add_gate(layer.measure_id, "pass" if layer.passed else "fail", source="native")
    proof = []
    for layer in layers:
        for path, digest in zip(layer.artifact_paths, layer.artifact_digests):
            if Path(path).suffix.lower() in {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".mp4",
                ".webm",
                ".mov",
                ".zip",
            }:
                proof.append(digest)
    if "browser" in required or "mobile" in required:
        record.add_measure(
            "verification.visual_proof", bool(proof), artifact_digests=sorted(set(proof)) or None
        )
        record.add_gate("verification.visual_proof", "pass" if proof else "fail", source="native")
    if quorum_advisory:
        judge_info = quorum_advisory.get("judge") if isinstance(quorum_advisory, dict) else None
        is_calibrated = (
            isinstance(judge_info, dict)
            and bool(judge_info.get("id"))
            and bool(judge_info.get("model"))
            and judge_info.get("human_agreement_kappa") is not None
        )
        if is_calibrated:
            record.assurance["judge"] = dict(judge_info)
            record.add_measure(
                "assurance.quorum_review",
                float(quorum_advisory.get("approval_ratio", 0)),
                n=max(1, len(quorum_advisory.get("members") or [])),
            )
    passed = all(layer.passed for layer in layers) and not (
        ("browser" in required or "mobile" in required) and not proof
    )
    record.decision = {
        "verdict": "hold" if passed else "reject",
        "actor": actor,
        "rationale": "Local checks do not establish sealed held-out tests, independent evaluation, or release authorization.",
    }
    result = record.to_dict()
    if quorum_advisory:
        # Link uncalibrated Quorum receipt outside `measures` so L3 conformance is preserved.
        result["quorum_receipt"] = dict(quorum_advisory)
    result["verification"] = {
        "required_layers": required,
        "omitted_layers": {
            name: config.omitted_layers.get(name, "Not enabled in this verification policy")
            for name in LAYERS
            if name not in required
        },
        "config_digest": config_digest,
        "evidence_manifest_digest": sha256_file(manifest_path),
    }
    seal = root_path / ".superqode/test-seal.json"
    if seal.is_file():
        result["verification"]["baseline_digest"] = sha256_file(seal)
    return result
