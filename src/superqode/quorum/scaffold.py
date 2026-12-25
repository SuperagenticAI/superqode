"""Batteries-included QA scaffolding (`sq quorum setup`) and environment checks (`sq quorum doctor`)."""

from __future__ import annotations

import json
from importlib.util import find_spec
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from superqode.gauge.runners import verify_test_seal
from .adapters import detect_exposed_api_keys, detect_native_clis


@dataclass
class DoctorCheck:
    name: str
    ok: bool
    detail: str
    install_hint: str = ""


def run_doctor(root: str | Path) -> list[DoctorCheck]:
    """Check native CLIs, Python QA tools, mobile toolchains, and test seal."""
    root_path = Path(root).resolve()
    checks: list[DoctorCheck] = []

    clis = detect_native_clis()
    if clis:
        names = ", ".join(f"{c.member_id} ({c.family})" for c in clis)
        checks.append(DoctorCheck("Native coding CLIs", True, names))
    else:
        checks.append(
            DoctorCheck(
                "Native coding CLIs",
                False,
                "None detected on PATH",
                "Install at least 2 official CLIs (claude, codex, gemini)",
            )
        )

    checks.append(
        DoctorCheck(
            "Selenium (optional)",
            find_spec("selenium") is not None,
            "Chrome browser checks",
            "python3 -m pip install selenium",
        )
    )
    path = root_path / ".mcp.json"
    configured = path.exists() and "qa_mcp.py" in path.read_text()
    checks.append(
        DoctorCheck(
            "Python QA MCP (.mcp.json)",
            configured,
            "configured" if configured else "optional",
            "sq quorum setup --mcp",
        )
    )
    checks.append(
        DoctorCheck(
            "Python MCP package (optional)",
            find_spec("mcp") is not None,
            "Verification report reader",
            "python3 -m pip install mcp",
        )
    )

    xcode = shutil.which("xcodebuild")
    adb = shutil.which("adb")
    appium = shutil.which("appium")
    mobile_bits = [n for n, v in (("xcodebuild", xcode), ("adb", adb), ("appium", appium)) if v]
    checks.append(
        DoctorCheck(
            "Mobile E2E toolchain (optional)",
            bool(mobile_bits),
            ", ".join(mobile_bits) if mobile_bits else "none detected (iOS/Android optional)",
            "Install Xcode CLI / Android platform-tools / Appium if testing mobile",
        )
    )

    seal = verify_test_seal(root_path)
    checks.append(
        DoctorCheck(
            "Human Test & Contract Seal",
            seal.sealed and seal.passed,
            seal.summary,
            "sq quorum seal",
        )
    )

    exposed_keys = detect_exposed_api_keys()
    checks.append(
        DoctorCheck(
            "Subscription-Only Guardrail (No API Key Burn)",
            len(exposed_keys) == 0,
            (
                "No paid API key env vars in shell; CLIs will use native subscriptions."
                if not exposed_keys
                else f"Detected {', '.join(exposed_keys)} in shell (Quorum automatically strips them from child CLIs to prevent API billing)."
            ),
            "Unset unused API keys in your shell to avoid accidental pay-per-token billing",
        )
    )
    return checks


BROWSER_FIXTURE = '''"""Collect Chrome performance and console events from a Selenium session."""
import json


def counters(events, console):
    requests, aborted, downloads, complete = {}, [], {}, []
    failures = 0
    for event in events:
        record = json.loads(event["message"])["message"]
        method, data = record["method"], record["params"]
        if method == "Network.requestWillBeSent":
            requests[data["requestId"]] = data["request"]["url"]
        elif method == "Network.responseReceived":
            response = data["response"]
            failures += int(response["status"] >= 400 and "favicon.ico" not in response["url"])
        elif method == "Network.loadingFailed":
            if data.get("errorText") == "net::ERR_ABORTED":
                aborted.append(requests.get(data["requestId"]))
            else:
                failures += 1
        elif method in ("Page.downloadWillBegin", "Browser.downloadWillBegin"):
            downloads[data["guid"]] = data["url"]
        elif method in ("Page.downloadProgress", "Browser.downloadProgress") and data["state"] == "completed":
            if data["guid"] in downloads:
                complete.append(downloads.pop(data["guid"]))
    for url in aborted:
        if url and url in complete:
            complete.remove(url)
        else:
            failures += 1
    errors = [e.get("source") for e in console if e["level"] == "SEVERE"]
    return dict(page_errors=errors.count("javascript"), console_errors=errors.count("console-api"),
                failed_requests=failures)
'''

BROWSER_SMOKE = """import json
import os
from pathlib import Path
from supergauge_fixture import counters


def test_home():
    from selenium import webdriver
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.set_capability("goog:loggingPrefs", {"browser": "ALL", "performance": "ALL"})
    with webdriver.Chrome(options=options) as driver:
        driver.get(os.getenv("BASE_URL", "http://127.0.0.1:3000"))
        proof = Path(os.getenv("SUPERGAUGE_PROOF_DIR", ".superqode/verify-proof/browser"))
        proof.mkdir(parents=True, exist_ok=True)
        if not driver.save_screenshot(str(proof / "home.png")):
            raise RuntimeError("Screenshot failed")
        passed = driver.find_element("tag name", "body").is_displayed()
        for element in driver.find_elements("css selector", "button,a[href],input,select,textarea,[role=button]"):
            if element.is_displayed():
                passed &= bool(element.accessible_name)
                if element.tag_name == "button":
                    passed &= min(element.size.values()) >= 24
        stats = counters(driver.get_log("performance"), driver.get_log("browser"))
        passed &= not any(stats.values())
        report = dict(format="supergauge.layer-result/1", layer="browser", journeys_total=1,
                      journeys_passed=int(passed), **stats)
        Path(os.getenv("SUPERGAUGE_RESULT_PATH", "browser.json")).write_text(json.dumps(report))
        if not passed:
            raise AssertionError(report)


if __name__ == "__main__":
    test_home()
"""

CONTRACT_STARTER = """import json
import os
from pathlib import Path
from urllib.request import urlopen


def test_health():
    with urlopen(os.getenv("BASE_URL", "http://127.0.0.1:3000").rstrip("/") + "/health", timeout=10) as response:
        ok = response.status == 200 and isinstance(json.load(response).get("status"), str)
    report = dict(format="supergauge.layer-result/1", layer="contract",
                  contracts_verified=1, breaking_changes=int(not ok))
    Path(os.getenv("SUPERGAUGE_RESULT_PATH", "contract.json")).write_text(json.dumps(report))
    if not ok:
        raise AssertionError("Expected a 200 response with a string status")


if __name__ == "__main__":
    test_health()
"""

PERFORMANCE_STARTER = """import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen


def request(_):
    start = time.monotonic()
    with urlopen(os.getenv("BASE_URL", "http://127.0.0.1:3000"), timeout=10) as response:
        response.read()
    return time.monotonic() - start


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=10) as pool:
        durations = sorted(pool.map(request, range(100)))
    failed = durations[94] >= 0.5
    report = dict(format="supergauge.layer-result/1", layer="performance",
                  checks_total=len(durations), thresholds_failed=int(failed))
    Path(os.getenv("SUPERGAUGE_RESULT_PATH", "performance.json")).write_text(json.dumps(report))
    raise SystemExit(int(failed))
"""

QA_MCP = '''"""Read existing local verification evidence without running project commands."""
from pathlib import Path
from mcp.server.fastmcp import FastMCP

server = FastMCP("SuperGauge")


@server.tool()
def verification_report() -> str:
    """Read the latest SuperGauge verification record."""
    root = Path(__file__).resolve().parent
    report = (root / "verify-runs/latest/record.yaml").resolve()
    if not report.is_relative_to(root) or not report.is_file():
        return "No verification report available"
    return report.read_text()[:50000]


if __name__ == "__main__":
    server.run()
'''


CLAUDE_SLASH_CMD = """---
description: Run cross-model Quorum review and deterministic SuperGauge live verification (API, Pact/Contract, Browser, Mobile)
---

Run the SuperGauge verification loop without modifying any human-sealed test or contract files:

1. Run `sq verify` to execute live API, Pact/Contract, Browser E2E, and Mobile gates.
2. If you want an independent second model to review the diff, run `sq quorum review`.
3. NEVER edit sealed test or contract files under `e2e/`, `contracts/`, or `pacts/` directly.
   If new tests are needed, run `sq quorum author` so a human can review and approve them via `sq quorum seal --approve <proposal-id>`.
"""

GITHUB_WORKFLOW_YML = """name: SuperGauge Verification Gate

on:
  pull_request:
    branches: [main]

jobs:
  supergauge-verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Install SuperQode (SuperGauge CLI)
        run: python -m pip install superqode selenium
      - name: Verify human test & contract seal + run live verification
        run: sq verify --config .superqode/verify.yaml
      - name: Upload SuperGauge Agent Quality Record & visual proof
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: supergauge-quality-record
          path: |
            .superqode/verify-runs/latest/record.yaml
            .superqode/verify-proof/
"""


def scaffold_qa_stack(
    root: str | Path,
    *,
    stacks: list[str],
    include_mcp: bool = True,
    include_ci: bool = True,
    force: bool = False,
) -> list[str]:
    """Drop repo-owned Python browser, contract, MCP, Claude command, and CI templates."""
    root_path = Path(root).resolve()
    written: list[str] = []
    stack_set = {s.strip().lower() for s in stacks if s.strip()}

    def _write(rel: str, content: str) -> None:
        dest = root_path / rel
        if dest.exists() and not force:
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written.append(rel)

    if "web" in stack_set or "browser" in stack_set or "a11y" in stack_set:
        _write("e2e/supergauge_fixture.py", BROWSER_FIXTURE)
        _write("e2e/test_smoke.py", BROWSER_SMOKE)

    if "pact" in stack_set or "contract" in stack_set:
        _write("contracts/test_api.py", CONTRACT_STARTER)

    if "perf" in stack_set or "k6" in stack_set:
        _write("perf/load.py", PERFORMANCE_STARTER)

    if include_mcp:
        mcp_path = root_path / ".mcp.json"
        existing: dict[str, Any] = {}
        if mcp_path.exists():
            try:
                existing = json.loads(mcp_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError("Fix .mcp.json before enabling QA MCP") from exc
        servers = existing.setdefault("mcpServers", {})
        _write(".superqode/qa_mcp.py", QA_MCP)
        if "supergauge" not in servers or force:
            servers["supergauge"] = {"command": "python3", "args": [".superqode/qa_mcp.py"]}
            mcp_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
            written.append(".mcp.json")
        _write(".claude/commands/quorum-verify.md", CLAUDE_SLASH_CMD)

    if include_ci:
        _write(".github/workflows/supergauge-verify.yml", GITHUB_WORKFLOW_YML)

    return written
