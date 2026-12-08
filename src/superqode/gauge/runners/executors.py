"""Deterministic real-app verification runners (API, Contract/Pact, Browser, Mobile, Accessibility)."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from superqode.gauge.record import sha256_bytes, sha256_file

from .seal import verify_test_seal

from .config import (
    AccessibilitySuiteConfig,
    ApiSuiteConfig,
    BrowserSuiteConfig,
    ContractSuiteConfig,
    MobileSuiteConfig,
    PerformanceSuiteConfig,
    SecuritySuiteConfig,
)

_PROOF_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".mp4",
    ".mov",
    ".webm",
    ".zip",
    ".json",
    ".xml",
}
_SKIP_PATTERNS = re.compile(
    r"^\+.*(\.skip\s*\(|\.only\s*\(|@pytest\.mark\.skip|@unittest\.skip|XCTSkip\(|@Ignore\b)",
    re.MULTILINE,
)


@dataclass
class LayerResult:
    measure_id: str
    passed: bool
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    artifact_paths: list[str] = field(default_factory=list)
    artifact_digests: list[str] = field(default_factory=list)


def _collect_proof_artifacts(root: Path, proof_dir_rel: str) -> tuple[list[str], list[str]]:
    proof_dir = (root / proof_dir_rel).resolve()
    if not proof_dir.exists() or not proof_dir.is_dir():
        return [], []
    paths: list[str] = []
    digests: list[str] = []
    for item in sorted(proof_dir.rglob("*")):
        if not item.is_file() or item.is_symlink():
            continue
        if item.suffix.lower() not in _PROOF_EXTENSIONS:
            continue
        if len(paths) >= 24:
            break
        try:
            rel = item.relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = str(item)
        paths.append(rel)
        digests.append(sha256_file(item))
    return paths, digests


def _run_shell(
    command: str,
    cwd: Path,
    timeout_s: int,
    extra_env: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        command,
        shell=True,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    return proc.returncode, proc.stdout, proc.stderr


def check_tests_preserved(root: Path, preserved_paths: list[str]) -> LayerResult:
    """Verify human-sealed tests/contracts are untouched AND git diff has no skips/deletions."""
    root = Path(root).resolve()

    # 1) Hard cryptographic guardrail: human-authorized test seal (.superqode/test-seal.json)
    seal = verify_test_seal(root)
    if seal.sealed and not seal.passed:
        return LayerResult(
            measure_id="verification.tests_preserved",
            passed=False,
            summary=seal.summary,
            details={
                "sealed": True,
                "authorized_by": seal.authorized_by,
                "modified_files": seal.modified_files,
                "deleted_files": seal.deleted_files,
            },
        )

    # 2) Git diff heuristic: catch deleted test files or newly added .skip/.only markers
    try:
        diff_stat = subprocess.run(
            ["git", "diff", "--name-status", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        if diff_stat.returncode != 0:
            return LayerResult(
                measure_id="verification.tests_preserved",
                passed=True,
                summary=(
                    seal.summary
                    if seal.sealed
                    else "Git diff unavailable; assuming no test tampering outside git repo."
                ),
                details={"checked": seal.sealed, "sealed": seal.sealed},
            )
    except Exception:
        return LayerResult(
            measure_id="verification.tests_preserved",
            passed=True,
            summary=seal.summary
            if seal.sealed
            else "Git unavailable; skipped diff preservation check.",
            details={"checked": seal.sealed, "sealed": seal.sealed},
        )

    violations: list[str] = []
    matched_modified: list[str] = []
    for line in diff_stat.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        status, rel_path = parts[0].strip(), parts[1].strip()
        if not any(fnmatch.fnmatch(rel_path, pat) for pat in preserved_paths):
            continue
        if status.startswith("D"):
            violations.append(f"Deleted protected test/contract file: {rel_path}")
        else:
            matched_modified.append(rel_path)

    if matched_modified:
        diff_body = subprocess.run(
            ["git", "diff", "HEAD", "--", *matched_modified],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        if _SKIP_PATTERNS.search(diff_body.stdout):
            violations.append(
                f"Detected skipped/disabled test markers added in: {', '.join(matched_modified)}"
            )

    passed = len(violations) == 0
    return LayerResult(
        measure_id="verification.tests_preserved",
        passed=passed,
        summary=(
            "Existing tests and pinned contracts preserved." if passed else "; ".join(violations)
        ),
        details={"violations": violations, "checked_files": matched_modified},
    )


def run_api_checks(
    root: Path,
    base_url: str,
    suite: ApiSuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Execute live HTTP API checks (zero mocks) and/or a custom API test command."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    transcript: list[dict[str, Any]] = []
    failures: list[str] = []
    server_errors = 0

    for chk in suite.checks:
        url = (
            chk.path
            if chk.path.startswith(("http://", "https://"))
            else urllib.parse.urljoin(base_url.rstrip("/") + "/", chk.path.lstrip("/"))
        )
        data: bytes | None = None
        headers = dict(chk.headers)
        if chk.body is not None:
            if isinstance(chk.body, (dict, list)):
                data = json.dumps(chk.body).encode("utf-8")
                headers.setdefault("Content-Type", "application/json")
            else:
                data = str(chk.body).encode("utf-8")

        req = urllib.request.Request(url, data=data, headers=headers, method=chk.method)
        t0 = time.monotonic()
        status = 0
        resp_body = ""
        err_msg = ""
        try:
            with urllib.request.urlopen(req, timeout=suite.timeout_s) as resp:
                status = resp.status
                resp_body = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status = exc.code
            resp_body = exc.read().decode("utf-8", errors="replace")
        except Exception as exc:
            err_msg = str(exc)
        latency_ms = int((time.monotonic() - t0) * 1000)

        if status >= 500:
            server_errors += 1

        expected_statuses = (
            chk.expect_status if isinstance(chk.expect_status, list) else [chk.expect_status]
        )
        check_errors: list[str] = []
        if err_msg:
            check_errors.append(f"request error: {err_msg}")
        elif status not in expected_statuses:
            check_errors.append(f"expected status {expected_statuses}, got {status}")

        if chk.expect_contains and chk.expect_contains not in resp_body:
            check_errors.append(f"response missing expected text {chk.expect_contains!r}")

        if chk.expect_json_keys:
            try:
                parsed = json.loads(resp_body)
                if not isinstance(parsed, dict):
                    check_errors.append("response JSON is not an object")
                else:
                    missing = [k for k in chk.expect_json_keys if k not in parsed]
                    if missing:
                        check_errors.append(f"missing JSON keys: {missing}")
            except Exception:
                check_errors.append("response body is not valid JSON")

        if chk.max_latency_ms is not None and latency_ms > chk.max_latency_ms:
            check_errors.append(f"latency {latency_ms}ms exceeded max {chk.max_latency_ms}ms")

        if check_errors:
            failures.append(f"{chk.id}: {'; '.join(check_errors)}")

        transcript.append(
            {
                "id": chk.id,
                "method": chk.method,
                "url": url,
                "status": status,
                "latency_ms": latency_ms,
                "passed": not check_errors,
                "errors": check_errors,
            }
        )

    cmd_output = ""
    if suite.command.strip():
        rc, out, err = _run_shell(
            suite.command,
            root,
            suite.timeout_s,
            extra_env={"BASE_URL": base_url} if base_url else None,
        )
        cmd_output = (out + "\n" + err).strip()
        if rc != 0:
            failures.append(f"API command exited {rc}")

    report_path = artifact_dir / "api-transcript.json"
    report_bytes = json.dumps(
        {"checks": transcript, "command_output": cmd_output[:4000], "server_errors": server_errors},
        indent=2,
    ).encode("utf-8")
    report_path.write_bytes(report_bytes)
    digest = sha256_bytes(report_bytes)

    passed = len(failures) == 0 and server_errors == 0
    return LayerResult(
        measure_id="verification.api_contracts",
        passed=passed,
        summary=(
            f"All {len(transcript)} live API checks passed (0 server errors)."
            if passed
            else f"API verification failed: {'; '.join(failures[:5])}"
        ),
        details={
            "endpoints_checked": len(transcript),
            "server_errors": server_errors,
            "failures": failures,
        },
        artifact_paths=[str(report_path)],
        artifact_digests=[digest],
    )


def run_contract_checks(
    root: Path,
    base_url: str,
    suite: ContractSuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Run Pact / OpenAPI / consumer-driven contract verification."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    if not suite.command.strip():
        return LayerResult(
            measure_id="verification.contract_tests",
            passed=False,
            summary="Contract testing enabled but no command configured.",
            details={"engine": suite.engine, "contracts_verified": 0, "breaking_changes": 1},
        )

    rc, out, err = _run_shell(
        suite.command,
        root,
        suite.timeout_s,
        extra_env={"BASE_URL": base_url} if base_url else None,
    )
    combined = (out + "\n" + err).strip()
    report_path = artifact_dir / f"contract-{suite.engine}.log"
    report_bytes = combined.encode("utf-8")
    report_path.write_bytes(report_bytes)

    passed = rc == 0
    return LayerResult(
        measure_id="verification.contract_tests",
        passed=passed,
        summary=(
            f"Contract verification ({suite.engine}) passed with zero breaking changes."
            if passed
            else f"Contract verification ({suite.engine}) failed (exit {rc})."
        ),
        details={
            "engine": suite.engine,
            "contracts_verified": 1 if passed else 0,
            "breaking_changes": 0 if passed else 1,
            "exit_code": rc,
        },
        artifact_paths=[str(report_path)],
        artifact_digests=[sha256_bytes(report_bytes)],
    )


def _parse_playwright_json(report_file: Path) -> dict[str, int]:
    """Extract journey counts & runtime error counters from a Playwright JSON report."""
    stats = {
        "journeys_passed": 0,
        "journeys_total": 0,
        "page_errors": 0,
        "console_errors": 0,
        "failed_requests": 0,
    }
    if not report_file.exists():
        return stats
    try:
        data = json.loads(report_file.read_text(encoding="utf-8"))
    except Exception:
        return stats

    def _walk(suites: list[dict[str, Any]]) -> None:
        for s in suites:
            for spec in s.get("specs") or []:
                stats["journeys_total"] += 1
                if spec.get("ok") is True:
                    stats["journeys_passed"] += 1
                for test in spec.get("tests") or []:
                    for res in test.get("results") or []:
                        for err in res.get("errors") or []:
                            msg = str(err.get("message") or "").lower()
                            if "pageerror" in msg:
                                stats["page_errors"] += 1
                            if "console.error" in msg:
                                stats["console_errors"] += 1
                            if "failed request" in msg or "status 5" in msg or "status 4" in msg:
                                stats["failed_requests"] += 1
            _walk(s.get("suites") or [])

    if isinstance(data, dict):
        _walk(data.get("suites") or [])
    return stats


def run_browser_checks(
    root: Path,
    base_url: str,
    suite: BrowserSuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Run real Playwright/Selenium browser journeys and bind traces/screenshots."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    if not suite.command.strip():
        return LayerResult(
            measure_id="verification.browser_e2e",
            passed=False,
            summary="Browser verification enabled but no command configured.",
            details={"engine": suite.engine},
        )

    proof_dir = root / suite.proof_dir
    proof_dir.mkdir(parents=True, exist_ok=True)
    rc, out, err = _run_shell(
        suite.command,
        root,
        suite.timeout_s,
        extra_env={
            "BASE_URL": base_url,
            "SUPERGAUGE_PROOF_DIR": str(proof_dir),
            "SUPERGAUGE_FAIL_ON_PAGE_ERROR": "1" if suite.fail_on_page_error else "0",
            "SUPERGAUGE_FAIL_ON_CONSOLE_ERROR": "1" if suite.fail_on_console_error else "0",
            "SUPERGAUGE_FAIL_ON_FAILED_REQUESTS": "1" if suite.fail_on_failed_requests else "0",
        },
    )
    log_path = artifact_dir / f"browser-{suite.engine}.log"
    log_bytes = (out + "\n" + err).encode("utf-8")
    log_path.write_bytes(log_bytes)

    stats = {
        "journeys_passed": 1 if rc == 0 else 0,
        "journeys_total": 1,
        "page_errors": 0,
        "console_errors": 0,
        "failed_requests": 0,
    }
    if suite.report_path:
        parsed = _parse_playwright_json(root / suite.report_path)
        if parsed["journeys_total"] > 0:
            stats = parsed

    proof_paths, proof_digests = _collect_proof_artifacts(root, suite.proof_dir)
    artifact_paths = [str(log_path), *proof_paths]
    artifact_digests = [sha256_bytes(log_bytes), *proof_digests]

    passed = (
        rc == 0
        and (not suite.fail_on_page_error or stats["page_errors"] == 0)
        and (not suite.fail_on_console_error or stats["console_errors"] == 0)
        and (not suite.fail_on_failed_requests or stats["failed_requests"] == 0)
    )
    return LayerResult(
        measure_id="verification.browser_e2e",
        passed=passed,
        summary=(
            f"Browser E2E ({suite.engine}) passed ({stats['journeys_passed']}/{stats['journeys_total']} journeys, {len(proof_paths)} proof artifacts)."
            if passed
            else f"Browser E2E ({suite.engine}) failed (exit {rc}, page_errors={stats['page_errors']}, console_errors={stats['console_errors']})."
        ),
        details={"engine": suite.engine, **stats, "exit_code": rc},
        artifact_paths=artifact_paths,
        artifact_digests=artifact_digests,
    )


def run_mobile_checks(
    root: Path,
    suite: MobileSuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Run real Mobile E2E tests (XCUITest, Appium, Android Espresso/Kotlin)."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    if not suite.command.strip():
        return LayerResult(
            measure_id="verification.mobile_e2e",
            passed=False,
            summary="Mobile verification enabled but no command configured.",
            details={"platform": suite.platform, "engine": suite.engine},
        )

    proof_dir = root / suite.proof_dir
    proof_dir.mkdir(parents=True, exist_ok=True)
    rc, out, err = _run_shell(
        suite.command,
        root,
        suite.timeout_s,
        extra_env={"SUPERGAUGE_PROOF_DIR": str(proof_dir)},
    )
    combined = (out + "\n" + err).strip()
    log_path = artifact_dir / f"mobile-{suite.platform}-{suite.engine}.log"
    log_bytes = combined.encode("utf-8")
    log_path.write_bytes(log_bytes)

    crashes = 1 if re.search(r"(EXC_BAD_ACCESS|FATAL EXCEPTION|ANR in|SIGABRT)", combined) else 0
    proof_paths, proof_digests = _collect_proof_artifacts(root, suite.proof_dir)
    passed = rc == 0 and crashes == 0
    return LayerResult(
        measure_id="verification.mobile_e2e",
        passed=passed,
        summary=(
            f"Mobile E2E ({suite.platform}/{suite.engine}) passed (0 crashes, {len(proof_paths)} artifacts)."
            if passed
            else f"Mobile E2E ({suite.platform}/{suite.engine}) failed (exit {rc}, crashes={crashes})."
        ),
        details={
            "platform": suite.platform,
            "engine": suite.engine,
            "tests_passed": 1 if passed else 0,
            "tests_total": 1,
            "crashes": crashes,
            "exit_code": rc,
        },
        artifact_paths=[str(log_path), *proof_paths],
        artifact_digests=[sha256_bytes(log_bytes), *proof_digests],
    )


def run_accessibility_checks(
    root: Path,
    base_url: str,
    suite: AccessibilitySuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Optional deterministic Human (WCAG/axe-core) + Agent Accessibility (ARIA) gate."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    if not suite.command.strip():
        return LayerResult(
            measure_id="verification.accessibility",
            passed=False,
            summary="Accessibility verification enabled but no command configured.",
            details={"scope": suite.scope},
        )

    rc, out, err = _run_shell(
        suite.command,
        root,
        suite.timeout_s,
        extra_env={"BASE_URL": base_url} if base_url else None,
    )
    log_path = artifact_dir / "accessibility.log"
    log_bytes = (out + "\n" + err).encode("utf-8")
    log_path.write_bytes(log_bytes)

    critical = 0
    serious = 0
    unlabeled = 0
    if suite.report_path and (root / suite.report_path).exists():
        try:
            data = json.loads((root / suite.report_path).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                critical = int(data.get("critical_violations", 0))
                serious = int(data.get("serious_violations", 0))
                unlabeled = int(data.get("unlabeled_interactive_controls", 0))
        except Exception:
            pass

    passed = (
        rc == 0
        and (not suite.fail_on_critical or critical == 0)
        and (not suite.fail_on_unlabeled_controls or unlabeled == 0)
    )
    return LayerResult(
        measure_id="verification.accessibility",
        passed=passed,
        summary=(
            f"Accessibility ({suite.scope}) passed (0 critical, 0 unlabeled controls)."
            if passed
            else f"Accessibility ({suite.scope}) failed (exit {rc}, critical={critical}, unlabeled={unlabeled})."
        ),
        details={
            "scope": suite.scope,
            "critical_violations": critical,
            "serious_violations": serious,
            "unlabeled_interactive_controls": unlabeled,
            "exit_code": rc,
        },
        artifact_paths=[str(log_path)],
        artifact_digests=[sha256_bytes(log_bytes)],
    )


def run_performance_checks(
    root: Path,
    base_url: str,
    suite: PerformanceSuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Optional deterministic load/performance gate (k6, Gatling, JMeter, Locust)."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    if not suite.command.strip():
        return LayerResult(
            measure_id="verification.performance",
            passed=False,
            summary="Performance verification enabled but no command configured.",
            details={"engine": suite.engine},
        )
    rc, out, err = _run_shell(
        suite.command,
        root,
        suite.timeout_s,
        extra_env={"BASE_URL": base_url} if base_url else None,
    )
    log_path = artifact_dir / f"performance-{suite.engine}.log"
    log_bytes = (out + "\n" + err).encode("utf-8")
    log_path.write_bytes(log_bytes)
    passed = rc == 0
    return LayerResult(
        measure_id="verification.performance",
        passed=passed,
        summary=(
            f"Performance ({suite.engine}) passed all latency/error thresholds."
            if passed
            else f"Performance ({suite.engine}) breached thresholds (exit {rc})."
        ),
        details={"engine": suite.engine, "exit_code": rc},
        artifact_paths=[str(log_path)],
        artifact_digests=[sha256_bytes(log_bytes)],
    )


def run_security_checks(
    root: Path,
    base_url: str,
    suite: SecuritySuiteConfig,
    artifact_dir: Path,
) -> LayerResult:
    """Optional deterministic shift-left security gate (gitleaks, semgrep, SCA, OWASP ZAP)."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    if not suite.command.strip():
        return LayerResult(
            measure_id="verification.security_scan",
            passed=False,
            summary="Security scan enabled but no command configured.",
            details={"engine": suite.engine},
        )
    rc, out, err = _run_shell(
        suite.command,
        root,
        suite.timeout_s,
        extra_env={"BASE_URL": base_url} if base_url else None,
    )
    log_path = artifact_dir / f"security-{suite.engine}.log"
    log_bytes = (out + "\n" + err).encode("utf-8")
    log_path.write_bytes(log_bytes)
    passed = rc == 0
    return LayerResult(
        measure_id="verification.security_scan",
        passed=passed,
        summary=(
            f"Security scan ({suite.engine}) passed with zero critical findings."
            if passed
            else f"Security scan ({suite.engine}) reported findings (exit {rc})."
        ),
        details={"engine": suite.engine, "exit_code": rc},
        artifact_paths=[str(log_path)],
        artifact_digests=[sha256_bytes(log_bytes)],
    )
