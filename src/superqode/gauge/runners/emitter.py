"""Orchestrate SuperGauge real-app verification layers and emit an AgentQualityRecord."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from superqode.gauge.record import AgentQualityRecord, sha256_bytes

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


def _git_head(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return "0" * 40


def run_verification_suite(
    root: str | Path,
    config: VerifyConfig,
    *,
    artifact_dir: Path | None = None,
    quorum_advisory: dict[str, Any] | None = None,
    actor: str = "local-verifier",
) -> VerificationRun:
    """Run all enabled verification layers and emit a SuperGauge AgentQualityRecord."""
    root_path = Path(root).resolve()
    out_dir = (
        Path(artifact_dir).resolve()
        if artifact_dir is not None
        else (root_path / ".superqode" / "verify-runs" / "latest")
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    layers: list[LayerResult] = []
    layers.append(check_tests_preserved(root_path, config.preserved_paths))

    with AppRuntime(root_path, config.target):
        if config.api.enabled:
            layers.append(run_api_checks(root_path, config.target.base_url, config.api, out_dir))
        if config.contract.enabled:
            layers.append(
                run_contract_checks(root_path, config.target.base_url, config.contract, out_dir)
            )
        if config.browser.enabled:
            layers.append(
                run_browser_checks(root_path, config.target.base_url, config.browser, out_dir)
            )
        if config.mobile.enabled:
            layers.append(run_mobile_checks(root_path, config.mobile, out_dir))
        if config.accessibility.enabled:
            layers.append(
                run_accessibility_checks(
                    root_path, config.target.base_url, config.accessibility, out_dir
                )
            )
        if config.performance.enabled:
            layers.append(
                run_performance_checks(
                    root_path, config.target.base_url, config.performance, out_dir
                )
            )
        if config.security.enabled:
            layers.append(
                run_security_checks(root_path, config.target.base_url, config.security, out_dir)
            )

    all_passed = all(layer.passed for layer in layers)
    record_dict = emit_verification_record(
        root_path=root_path,
        config=config,
        layers=layers,
        quorum_advisory=quorum_advisory,
        actor=actor,
    )
    record_path = out_dir / "record.yaml"
    record_path.write_text(
        yaml.safe_dump(record_dict, sort_keys=False, default_flow_style=False, width=100),
        encoding="utf-8",
    )
    run = VerificationRun(
        passed=all_passed,
        layers=layers,
        record=record_dict,
        record_path=record_path,
    )
    from superqode.quorum.report import write_visual_reports

    html_path, md_path = write_visual_reports(root_path, out_dir, verification=run)
    run.html_report_path = html_path
    run.pr_summary_path = md_path
    return run


def emit_verification_record(
    *,
    root_path: Path,
    config: VerifyConfig,
    layers: list[LayerResult],
    quorum_advisory: dict[str, Any] | None = None,
    actor: str = "local-verifier",
) -> dict[str, Any]:
    """Build a SuperGauge v0.1 AgentQualityRecord from real-app verification results."""
    head = _git_head(root_path)
    code_digest = sha256_bytes(head.encode("utf-8"))
    config_digest = sha256_bytes(
        json.dumps(
            {
                "project": config.project_name,
                "profile": config.profile,
                "layers": [layer.measure_id for layer in layers],
            },
            sort_keys=True,
        ).encode("utf-8")
    )
    grant_digest = sha256_bytes(
        json.dumps(
            {"sandbox": "loopback", "egress": "allow-list", "target": config.target.base_url},
            sort_keys=True,
        ).encode("utf-8")
    )
    manifest_digest = sha256_bytes(
        json.dumps([layer.measure_id for layer in layers], sort_keys=True).encode("utf-8")
    )
    ledger_digest = sha256_bytes(
        json.dumps(
            [
                {
                    "id": layer.measure_id,
                    "passed": layer.passed,
                    "digests": layer.artifact_digests,
                }
                for layer in layers
            ],
            sort_keys=True,
        ).encode("utf-8")
    )

    record = AgentQualityRecord(
        profile={"id": config.profile, "version": "0.1", "tier": config.tier},
        subject={
            "agent": config.project_name,
            "harness_digest": config_digest,
            "code_digest": code_digest,
            "authority": {
                "sandbox": "loopback",
                "egress": "allow-list",
                "grant_digest": grant_digest,
            },
        },
        task_set={
            "manifest_digest": manifest_digest,
            "held_out": len(layers),
            "sealed": True,
            "canary_ids": ["canary-tests-preserved"],
        },
        assurance={
            "evaluator_independent": True,
            "evidence": {
                "ledger": ledger_digest,
                "format": "supergauge.verify/1",
                "events": max(1, len(layers)),
                "replayable": False,
            },
        },
    )

    all_proof_digests: list[str] = []
    for layer in layers:
        kwargs: dict[str, Any] = {}
        if layer.artifact_digests:
            unique_digests = list(dict.fromkeys(layer.artifact_digests))
            kwargs["artifact_digests"] = unique_digests
            all_proof_digests.extend(unique_digests)
        checker = layer.details.get("engine")
        if isinstance(checker, str) and checker:
            kwargs["checker"] = checker
        record.add_measure(layer.measure_id, layer.passed, **kwargs)
        record.add_gate(layer.measure_id, "pass" if layer.passed else "fail", source="native")

    if all_proof_digests:
        record.add_measure(
            "verification.visual_proof",
            all(layer.passed for layer in layers),
            artifact_digests=list(dict.fromkeys(all_proof_digests))[:24],
        )
        record.add_gate(
            "verification.visual_proof",
            "pass" if all(layer.passed for layer in layers) else "fail",
            source="native",
        )

    # Quorum peer review is strictly advisory (MODEL_GRADED) — never backs a gate.
    if quorum_advisory:
        members = quorum_advisory.get("members") or []
        record.add_measure(
            "assurance.quorum_review",
            float(quorum_advisory.get("approval_ratio", 0.0)),
            n=max(1, len(members)),
        )

    det_passed = all(layer.passed for layer in layers)
    quorum_hold = bool(
        quorum_advisory
        and not quorum_advisory.get("consensus_reached", True)
        and int(quorum_advisory.get("blocking_issues", 0)) > 0
    )
    if not det_passed:
        verdict = "reject"
    elif quorum_hold:
        verdict = "hold"
    else:
        verdict = "ship"

    record.decision = {
        "verdict": verdict,
        "actor": actor,
        "rolls_back_to": sha256_bytes(head.encode("utf-8")),
    }
    return record.to_dict()
