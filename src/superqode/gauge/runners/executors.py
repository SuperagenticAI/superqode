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
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from superqode.gauge.record import sha256_bytes, sha256_file

from .seal import verify_test_seal
from .reporting import read_report
from superqode.gauge.app_verification import LAYERS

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


command_transcript: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "command_transcript", default=None
)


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
    if (transcript := command_transcript.get()) is not None:
        transcript.append(dict(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr))
    return proc.returncode, proc.stdout, proc.stderr


def check_tests_preserved(root: Path, preserved_paths: list[str]) -> LayerResult:
    """Verify human-sealed tests/contracts are untouched AND git diff has no skips/deletions."""
    root = Path(root).resolve()

    # 1) Hard cryptographic guardrail: human-authorized test seal (.superqode/test-seal.json)
    seal = verify_test_seal(root)
    if not seal.sealed or seal.checked_count == 0:
        return LayerResult(
            "verification.tests_preserved",
            False,
            "A nonempty reviewed test/config baseline is required; run sq quorum seal.",
            details={"sealed": seal.sealed},
        )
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
    started_ns = time.time_ns()
    transcript: list[dict[str, Any]] = []
    failures: list[str] = []
    if not suite.checks and not suite.command.strip():
        failures.append("API layer has no checks or command")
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
    command_checks = 0
    command_artifacts = []
    if suite.command.strip() and not suite.report_path:
        failures.append("API command requires report_path")
    if suite.command.strip() and suite.report_path:
        rc, out, err = _run_shell(
            suite.command,
            root,
            suite.timeout_s,
            extra_env={
                "BASE_URL": base_url,
                "SUPERGAUGE_RESULT_PATH": str(root / suite.report_path),
            },
        )
        cmd_output = (out + "\n" + err).strip()
        if rc != 0:
            failures.append(f"API command exited {rc}")
        try:
            result = read_report(root / suite.report_path, started_ns=started_ns, layer="api")
            command_checks = result["endpoints_checked"]
            server_errors += result["server_errors"]
            command_artifacts = [str(root / suite.report_path)]
        except (ValueError, OSError, KeyError, TypeError) as exc:
            failures.append(f"API command evidence: {exc}")

    report_path = artifact_dir / "api-transcript.json"
    report_bytes = json.dumps(
        {"checks": transcript, "command_output": cmd_output[:4000], "server_errors": server_errors},
        indent=2,
    ).encode("utf-8")
    report_path.write_bytes(report_bytes)
    digest = sha256_bytes(report_bytes)

    passed = len(failures) == 0 and server_errors == 0
    total_checks = len(transcript) + command_checks
    return LayerResult(
        measure_id="verification.api_contracts",
        passed=passed,
        summary=(
            f"All {total_checks} API checks passed (0 server errors)."
            if passed
            else f"API verification failed: {'; '.join(failures[:5])}"
        ),
        details={
            "endpoints_checked": total_checks,
            "engine": "http" if not suite.command.strip() else "custom",
            "server_errors": server_errors,
            "failures": failures,
        },
        artifact_paths=[str(report_path), *command_artifacts],
        artifact_digests=[digest, *(sha256_file(path) for path in command_artifacts)],
    )


def _run_reported_layer(
    root: Path, base_url: str, suite: Any, artifact_dir: Path, layer: str
) -> LayerResult:
    """Run a trusted local command and validate its newly written result document."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    measure_id, count, zeros = LAYERS[layer]
    engine = str(getattr(suite, "engine", "axe-aria"))
    if not suite.command.strip() or not suite.report_path:
        return LayerResult(
            measure_id,
            False,
            f"{layer} requires command and report_path",
            details={"engine": engine, "evidence_error": "Missing command or result report path"},
        )
    started_ns = time.time_ns()
    env = {"BASE_URL": base_url, "SUPERGAUGE_RESULT_PATH": str(root / suite.report_path)}
    proof_dir = getattr(suite, "proof_dir", "")
    if proof_dir:
        (root / proof_dir).mkdir(parents=True, exist_ok=True)
        env["SUPERGAUGE_PROOF_DIR"] = str(root / proof_dir)
    (root / suite.report_path).parent.mkdir(parents=True, exist_ok=True)
    if layer == "browser" and engine == "playwright":
        env["PLAYWRIGHT_JSON_OUTPUT_FILE"] = str(root / suite.report_path)
    details: dict[str, Any] = {"engine": engine}
    if layer == "mobile":
        details["platform"] = suite.platform
    if layer == "accessibility":
        details["scope"] = suite.scope
    try:
        rc, out, err = _run_shell(suite.command, root, suite.timeout_s, extra_env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        rc, out, err = 1, "", str(exc)
    log_path = artifact_dir / f"{layer}-{engine}.log"
    log_bytes = (out + "\n" + err).encode("utf-8")
    log_path.write_bytes(log_bytes)
    paths = [str(log_path)]
    digests = [sha256_bytes(log_bytes)]
    error = ""
    try:
        if not suite.report_path:
            raise ValueError("report_path is required")
        report = root / suite.report_path
        details.update(read_report(report, started_ns=started_ns, layer=layer))
        paths.append(str(report))
        digests.append(sha256_file(report))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        error = str(exc)
        details["evidence_error"] = error
    passed = rc == 0 and not error and all(details.get(z) == 0 for z in zeros)
    if layer in {"browser", "mobile"}:
        passed = passed and details.get(
            "journeys_passed" if layer == "browser" else "tests_passed"
        ) == details.get(count)
    if proof_dir:
        proof_paths, proof_digests = _collect_proof_artifacts(root, proof_dir)
        for path, digest in zip(proof_paths, proof_digests):
            artifact = Path(path) if Path(path).is_absolute() else root / path
            if artifact.stat().st_mtime_ns >= started_ns:
                paths.append(path)
                digests.append(digest)
    details["exit_code"] = rc
    return LayerResult(
        measure_id,
        passed,
        f"{layer}: " + ("verified" if passed else error or f"checks failed (exit {rc})"),
        details,
        paths,
        digests,
    )


def run_contract_checks(
    root: Path, base_url: str, suite: ContractSuiteConfig, artifact_dir: Path
) -> LayerResult:
    return _run_reported_layer(root, base_url, suite, artifact_dir, "contract")


def run_browser_checks(
    root: Path, base_url: str, suite: BrowserSuiteConfig, artifact_dir: Path
) -> LayerResult:
    return _run_reported_layer(root, base_url, suite, artifact_dir, "browser")


def run_mobile_checks(root: Path, suite: MobileSuiteConfig, artifact_dir: Path) -> LayerResult:
    return _run_reported_layer(root, "", suite, artifact_dir, "mobile")


def run_accessibility_checks(
    root: Path, base_url: str, suite: AccessibilitySuiteConfig, artifact_dir: Path
) -> LayerResult:
    return _run_reported_layer(root, base_url, suite, artifact_dir, "accessibility")


def run_performance_checks(
    root: Path, base_url: str, suite: PerformanceSuiteConfig, artifact_dir: Path
) -> LayerResult:
    return _run_reported_layer(root, base_url, suite, artifact_dir, "performance")


def run_security_checks(
    root: Path, base_url: str, suite: SecuritySuiteConfig, artifact_dir: Path
) -> LayerResult:
    return _run_reported_layer(root, base_url, suite, artifact_dir, "security")
