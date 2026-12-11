"""Configuration schema for standalone SuperGauge real-app verification loops."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class TargetConfig:
    base_url: str = ""
    start_command: str = ""
    health_url: str = ""
    startup_timeout_s: int = 30
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class ApiCheck:
    id: str
    method: str = "GET"
    path: str = "/"
    headers: dict[str, str] = field(default_factory=dict)
    body: Any = None
    expect_status: int | list[int] = 200
    expect_json_keys: list[str] = field(default_factory=list)
    expect_contains: str = ""
    max_latency_ms: int | None = None


@dataclass
class ApiSuiteConfig:
    enabled: bool = False
    command: str = ""
    checks: list[ApiCheck] = field(default_factory=list)
    timeout_s: int = 60
    report_path: str = ""


@dataclass
class ContractSuiteConfig:
    enabled: bool = False
    engine: str = "pact"  # pact | openapi-diff | buf | custom
    command: str = ""
    contract_paths: list[str] = field(default_factory=list)
    timeout_s: int = 120
    report_path: str = ""


@dataclass
class BrowserSuiteConfig:
    enabled: bool = False
    engine: str = "playwright"  # playwright | selenium | custom
    command: str = ""
    report_path: str = ""
    proof_dir: str = ".superqode/verify-proof/browser"
    fail_on_page_error: bool = True
    fail_on_console_error: bool = True
    fail_on_failed_requests: bool = True
    timeout_s: int = 300


@dataclass
class MobileSuiteConfig:
    enabled: bool = False
    platform: str = "ios"  # ios | android | cross-platform
    engine: str = "xcuitest"  # xcuitest | appium | espresso | detox
    command: str = ""
    proof_dir: str = ".superqode/verify-proof/mobile"
    timeout_s: int = 600
    report_path: str = ""


@dataclass
class AccessibilitySuiteConfig:
    enabled: bool = False
    scope: str = "human+agent"  # human | agent | human+agent
    command: str = ""
    report_path: str = ""
    fail_on_critical: bool = True
    fail_on_unlabeled_controls: bool = True
    timeout_s: int = 180


@dataclass
class PerformanceSuiteConfig:
    enabled: bool = False
    engine: str = "k6"  # k6 | gatling | jmeter | locust | custom
    command: str = ""
    timeout_s: int = 300
    report_path: str = ""


@dataclass
class SecuritySuiteConfig:
    enabled: bool = False
    engine: str = "gitleaks"  # gitleaks | semgrep | owasp-zap | npm-audit | pip-audit | custom
    command: str = ""
    timeout_s: int = 180
    report_path: str = ""


@dataclass
class VerifyConfig:
    project_name: str = "app"
    profile: str = "sg/app-verification"
    tier: str = "T1"
    target: TargetConfig = field(default_factory=TargetConfig)
    api: ApiSuiteConfig = field(default_factory=ApiSuiteConfig)
    contract: ContractSuiteConfig = field(default_factory=ContractSuiteConfig)
    browser: BrowserSuiteConfig = field(default_factory=BrowserSuiteConfig)
    mobile: MobileSuiteConfig = field(default_factory=MobileSuiteConfig)
    accessibility: AccessibilitySuiteConfig = field(default_factory=AccessibilitySuiteConfig)
    performance: PerformanceSuiteConfig = field(default_factory=PerformanceSuiteConfig)
    security: SecuritySuiteConfig = field(default_factory=SecuritySuiteConfig)
    preserved_paths: list[str] = field(
        default_factory=lambda: [
            "tests/**",
            "e2e/**",
            "pacts/**",
            "contracts/**",
            "**/*.spec.ts",
            "**/*.spec.js",
            "**/*.pact.json",
        ]
    )
    required_layers: list[str] = field(default_factory=list)
    omitted_layers: dict[str, str] = field(default_factory=dict)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def load_verify_config(path: str | Path) -> VerifyConfig:
    """Load `.superqode/verify.yaml` into a typed VerifyConfig."""
    file_path = Path(path)
    raw = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {file_path}")

    t_raw = _as_dict(raw.get("target"))
    target = TargetConfig(
        base_url=str(t_raw.get("base_url") or ""),
        start_command=str(t_raw.get("start_command") or ""),
        health_url=str(t_raw.get("health_url") or ""),
        startup_timeout_s=int(t_raw.get("startup_timeout_s", 30)),
        env={str(k): str(v) for k, v in _as_dict(t_raw.get("env")).items()},
    )

    api_raw = _as_dict(raw.get("api"))
    api_checks: list[ApiCheck] = []
    for item in api_raw.get("checks") or []:
        if not isinstance(item, dict):
            continue
        api_checks.append(
            ApiCheck(
                id=str(item.get("id") or f"check-{len(api_checks) + 1}"),
                method=str(item.get("method") or "GET").upper(),
                path=str(item.get("path") or "/"),
                headers={str(k): str(v) for k, v in _as_dict(item.get("headers")).items()},
                body=item.get("body"),
                expect_status=item.get("expect_status", 200),
                expect_json_keys=[str(k) for k in (item.get("expect_json_keys") or [])],
                expect_contains=str(item.get("expect_contains") or ""),
                max_latency_ms=(
                    int(item["max_latency_ms"]) if item.get("max_latency_ms") is not None else None
                ),
            )
        )
    api = ApiSuiteConfig(
        report_path=str(api_raw.get("report_path") or ""),
        enabled=bool(api_raw.get("enabled", bool(api_checks or api_raw.get("command")))),
        command=str(api_raw.get("command") or ""),
        checks=api_checks,
        timeout_s=int(api_raw.get("timeout_s", 60)),
    )

    c_raw = _as_dict(raw.get("contract"))
    contract = ContractSuiteConfig(
        report_path=str(c_raw.get("report_path") or ""),
        enabled=bool(c_raw.get("enabled", bool(c_raw.get("command")))),
        engine=str(c_raw.get("engine") or "pact"),
        command=str(c_raw.get("command") or ""),
        contract_paths=[str(p) for p in (c_raw.get("contract_paths") or [])],
        timeout_s=int(c_raw.get("timeout_s", 120)),
    )

    b_raw = _as_dict(raw.get("browser"))
    browser = BrowserSuiteConfig(
        enabled=bool(b_raw.get("enabled", bool(b_raw.get("command")))),
        engine=str(b_raw.get("engine") or "playwright"),
        command=str(b_raw.get("command") or ""),
        report_path=str(b_raw.get("report_path") or ""),
        proof_dir=str(b_raw.get("proof_dir") or ".superqode/verify-proof/browser"),
        fail_on_page_error=bool(b_raw.get("fail_on_page_error", True)),
        fail_on_console_error=bool(b_raw.get("fail_on_console_error", True)),
        fail_on_failed_requests=bool(b_raw.get("fail_on_failed_requests", True)),
        timeout_s=int(b_raw.get("timeout_s", 300)),
    )

    m_raw = _as_dict(raw.get("mobile"))
    mobile = MobileSuiteConfig(
        report_path=str(m_raw.get("report_path") or ""),
        enabled=bool(m_raw.get("enabled", bool(m_raw.get("command")))),
        platform=str(m_raw.get("platform") or "ios"),
        engine=str(m_raw.get("engine") or "xcuitest"),
        command=str(m_raw.get("command") or ""),
        proof_dir=str(m_raw.get("proof_dir") or ".superqode/verify-proof/mobile"),
        timeout_s=int(m_raw.get("timeout_s", 600)),
    )

    a_raw = _as_dict(raw.get("accessibility"))
    accessibility = AccessibilitySuiteConfig(
        enabled=bool(a_raw.get("enabled", False)),
        scope=str(a_raw.get("scope") or "human+agent"),
        command=str(a_raw.get("command") or ""),
        report_path=str(a_raw.get("report_path") or ""),
        fail_on_critical=bool(a_raw.get("fail_on_critical", True)),
        fail_on_unlabeled_controls=bool(a_raw.get("fail_on_unlabeled_controls", True)),
        timeout_s=int(a_raw.get("timeout_s", 180)),
    )

    p_raw = _as_dict(raw.get("performance"))
    performance = PerformanceSuiteConfig(
        report_path=str(p_raw.get("report_path") or ""),
        enabled=bool(p_raw.get("enabled", False)),
        engine=str(p_raw.get("engine") or "k6"),
        command=str(p_raw.get("command") or ""),
        timeout_s=int(p_raw.get("timeout_s", 300)),
    )

    s_raw = _as_dict(raw.get("security"))
    security = SecuritySuiteConfig(
        report_path=str(s_raw.get("report_path") or ""),
        enabled=bool(s_raw.get("enabled", False)),
        engine=str(s_raw.get("engine") or "gitleaks"),
        command=str(s_raw.get("command") or ""),
        timeout_s=int(s_raw.get("timeout_s", 180)),
    )

    preserved = raw.get("preserved_paths")
    return VerifyConfig(
        required_layers=[str(x) for x in raw.get("required_layers", [])],
        omitted_layers={str(k): str(v) for k, v in _as_dict(raw.get("omitted_layers")).items()},
        project_name=str(raw.get("project_name") or file_path.parent.parent.name or "app"),
        profile=str(raw.get("profile") or "sg/app-verification"),
        tier=str(raw.get("tier") or "T1"),
        target=target,
        api=api,
        contract=contract,
        browser=browser,
        mobile=mobile,
        accessibility=accessibility,
        performance=performance,
        security=security,
        preserved_paths=(
            [str(p) for p in preserved]
            if isinstance(preserved, list)
            else VerifyConfig().preserved_paths
        ),
    )


STARTER_VERIFY_YAML = """# SuperGauge Real-App Verification Config (zero-login, repo-owned)
project_name: my-app
profile: sg/app-verification
tier: T1

target:
  base_url: "http://127.0.0.1:3000"
  # Optional: boot your real app locally before verification runs
  # start_command: "npm run dev -- --port 3000"
  # health_url: "http://127.0.0.1:3000/health"
  startup_timeout_s: 30

# Layer 1: Live HTTP API verification (zero mocks)
api:
  enabled: true
  checks:
    - id: health-check
      method: GET
      path: /health
      expect_status: 200

# Layer 2: Consumer-Driven Contract Tests (Pact / OpenAPI — contracts AI cannot break)
contract:
  enabled: false
  engine: pact
  # command: "python scripts/contract-adapter.py"
  # report_path: ".superqode/verify-proof/contract-result.json"
  contract_paths:
    - "pacts/**"
    - "contracts/**"

# Layer 3: Real Browser E2E (Playwright or Selenium)
browser:
  enabled: false
  engine: playwright
  # command: "npx playwright test --reporter=json"
  # report_path: "playwright-report/results.json"
  # Use the generated SuperGauge runtime-listener fixture with the JSON reporter.
  proof_dir: ".superqode/verify-proof/browser"
  fail_on_page_error: true
  fail_on_console_error: true
  fail_on_failed_requests: true

# Layer 4: Real Mobile E2E (XCUITest / Appium / Android Espresso)
mobile:
  enabled: false
  platform: ios
  engine: xcuitest
  # command: "xcodebuild test -scheme MyApp -destination 'platform=iOS Simulator,name=iPhone 16'"
  # report_path: ".superqode/verify-proof/mobile-result.json"
  proof_dir: ".superqode/verify-proof/mobile"

# Optional Layer 5: Human WCAG + Agent Accessibility (AX / semantic ARIA tree)
accessibility:
  enabled: false
  scope: human+agent
  # command: "python scripts/accessibility-adapter.py"
  # report_path: ".superqode/verify-proof/accessibility-result.json"
  fail_on_critical: true
  fail_on_unlabeled_controls: true
"""
