"""Batteries-included QA scaffolding (`sq quorum setup`) and environment checks (`sq quorum doctor`)."""

from __future__ import annotations

import json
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
    """Check native CLIs, Playwright/MCP, Pact, Selenium, mobile toolchains, and test seal."""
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

    node = shutil.which("node")
    npx = shutil.which("npx")
    checks.append(
        DoctorCheck(
            "Node.js / npx (Playwright & @playwright/mcp)",
            bool(node and npx),
            f"node={node or 'missing'}, npx={npx or 'missing'}",
            "brew install node",
        )
    )

    pw_local = (root_path / "node_modules" / ".bin" / "playwright").exists() or bool(
        shutil.which("playwright")
    )
    checks.append(
        DoctorCheck(
            "Playwright runner",
            pw_local,
            "installed" if pw_local else "not installed in project/PATH",
            "npm i -D @playwright/test && npx playwright install chromium",
        )
    )

    mcp_configured = (root_path / ".mcp.json").exists() and "@playwright/mcp" in (
        root_path / ".mcp.json"
    ).read_text(encoding="utf-8", errors="ignore")
    checks.append(
        DoctorCheck(
            "Playwright MCP (.mcp.json)",
            mcp_configured,
            "configured in .mcp.json" if mcp_configured else "not wired yet",
            "sq quorum setup --mcp",
        )
    )

    pact_bin = shutil.which("pact-broker") or shutil.which("pact-verifier")
    pact_local = (root_path / "node_modules" / "@pact-foundation").exists()
    checks.append(
        DoctorCheck(
            "Pact / Contract toolchain (optional)",
            bool(pact_bin or pact_local),
            "installed" if (pact_bin or pact_local) else "not detected (enable if using Pact)",
            "npm i -D @pact-foundation/pact  # or: pip install pact-python",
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


PLAYWRIGHT_FIXTURE_TS = """import { test as base, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

/**
 * SuperGauge zero-mock Browser & Accessibility fixture.
 * Automatically fails tests on uncaught pageerror, console.error, or 4xx/5xx XHR/fetch.
 * Saves deterministic visual proof screenshots to SUPERGAUGE_PROOF_DIR.
 */
export const test = base.extend<{
  supergaugeErrors: { pageErrors: string[]; consoleErrors: string[]; failedRequests: string[] };
}>({
  supergaugeErrors: async ({ page }, use, testInfo) => {
    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    const failedRequests: string[] = [];
    const abortedRequests: string[] = [];
    const downloads = new Map<string, import('@playwright/test').Download[]>();

    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('download', (download) => {
      const pending = downloads.get(download.url()) || [];
      pending.push(download);
      downloads.set(download.url(), pending);
    });
    page.on('requestfailed', (req) => {
      // Chromium aborts the navigation when a response becomes a download.
      if (req.failure()?.errorText === 'net::ERR_ABORTED') abortedRequests.push(req.url());
      else failedRequests.push(req.url());
    });
    page.on('response', (resp) => {
      if (resp.status() >= 400 && !resp.url().includes('favicon.ico')) {
        failedRequests.push(`${resp.status()} ${resp.url()}`);
      }
    });

    await use({ pageErrors, consoleErrors, failedRequests });
    for (const url of abortedRequests) {
      const download = downloads.get(url)?.shift();
      if (!download || (await download.failure()) !== null) failedRequests.push(url);
    }
    await testInfo.attach('supergauge-runtime', {
      body: Buffer.from(JSON.stringify({page_errors: pageErrors.length, console_errors: consoleErrors.length, failed_requests: failedRequests.length})),
      contentType: 'application/json',
    });

    const proofDir = process.env.SUPERGAUGE_PROOF_DIR || '.superqode/verify-proof/browser';
    fs.mkdirSync(proofDir, { recursive: true });
    const safeName = testInfo.title.replace(/[^a-z0-9-_]+/gi, '_').toLowerCase();
    await page.screenshot({ path: path.join(proofDir, `${safeName}.png`), fullPage: true });

    if (process.env.SUPERGAUGE_FAIL_ON_PAGE_ERROR !== '0') {
      expect(pageErrors, `Uncaught pageerror(s): ${pageErrors.join('; ')}`).toEqual([]);
    }
    if (process.env.SUPERGAUGE_FAIL_ON_CONSOLE_ERROR !== '0') {
      expect(consoleErrors, `console.error(s): ${consoleErrors.join('; ')}`).toEqual([]);
    }
    if (process.env.SUPERGAUGE_FAIL_ON_FAILED_REQUESTS !== '0') {
      expect(failedRequests, `Failed network request(s): ${failedRequests.join('; ')}`).toEqual([]);
    }
  },
});

/**
 * Optional Human WCAG 2.2 AA + Agent Accessibility (AX) check:
 * 1) Verifies every visible interactive control has an accessible name/role (screen readers + @playwright/mcp).
 * 2) Checks WCAG 2.2 SC 2.5.8 Target Size Minimum (>= 24x24 CSS px) for UK FCA Consumer Duty / Equality Act readiness.
 */
export async function assertAgentAccessibility(page: import('@playwright/test').Page) {
  const report = await page.evaluate(() => {
    const selectors = 'button, a[href], input:not([type="hidden"]), select, textarea';
    const els = Array.from(document.querySelectorAll<HTMLElement>(selectors)).filter(
      (el) => el.offsetParent !== null
    );
    const unlabeled = els
      .filter((el) => {
        const text = (el.innerText || '').trim();
        const aria = (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || '').trim();
        const title = (el.getAttribute('title') || el.getAttribute('placeholder') || '').trim();
        return !text && !aria && !title;
      })
      .map((el) => el.outerHTML.slice(0, 120));
    const undersized = els
      .filter((el) => el.tagName === 'BUTTON')
      .filter((el) => {
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && (rect.width < 24 || rect.height < 24);
      })
      .map((el) => el.outerHTML.slice(0, 120));
    return { unlabeled, undersized };
  });
  expect(report.unlabeled, `Unlabeled interactive controls (breaks WCAG & Agent AX): ${report.unlabeled.join(', ')}`).toEqual([]);
  expect(report.undersized, `Buttons smaller than 24x24px (WCAG 2.2 SC 2.5.8): ${report.undersized.join(', ')}`).toEqual([]);
}

export { expect };
"""

SMOKE_SPEC_TS = """import { test, expect, assertAgentAccessibility } from './supergauge.fixture';

test('home page loads cleanly with zero runtime or network errors', async ({ page, supergaugeErrors }) => {
  const baseUrl = process.env.BASE_URL || 'http://127.0.0.1:3000';
  await page.goto(baseUrl, { waitUntil: 'networkidle' });
  await expect(page.locator('body')).toBeVisible();
  // Optional: enforce Human + Agent Accessibility (ARIA labels on interactive controls)
  await assertAgentAccessibility(page);
  expect(supergaugeErrors.pageErrors).toHaveLength(0);
});
"""

PACT_STARTER_TS = """/**
 * Consumer-Driven Contract Test starter (Pact).
 * Sealed by human authorization (`sq quorum seal`) so AI coding agents cannot
 * silently alter response schemas or break downstream consumers.
 */
import assert from 'node:assert/strict';

async function verifyContract() {
  const baseUrl = process.env.BASE_URL || 'http://127.0.0.1:3000';
  const res = await fetch(`${baseUrl}/health`);
  assert.equal(res.status, 200, 'GET /health must return HTTP 200');
  const body = await res.json();
  assert.equal(typeof body.status, 'string', 'Contract requires string field `status`');
  console.log('Contract verified: GET /health');
}

verifyContract().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""

K6_STARTER_JS = """import http from 'k6/http';
import { check, sleep } from 'k6';

/**
 * SuperGauge Performance Gate (Grafana k6).
 * Fails deterministically if p95 latency > 500ms or HTTP error rate >= 1%.
 */
export const options = {
  vus: 10,
  duration: '15s',
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
  },
};

export default function () {
  const baseUrl = __ENV.BASE_URL || 'http://127.0.0.1:3000';
  const res = http.get(`${baseUrl}/health`);
  check(res, { 'status is 200': (r) => r.status === 200 });
  sleep(0.5);
}
"""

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
      - uses: actions/setup-node@v4
        with:
          node-version: '20'
      - name: Install SuperQode (SuperGauge CLI)
        run: pip install superqode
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
    """Drop repo-owned Playwright, Pact, @playwright/mcp, Claude command, and CI templates."""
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
        _write("e2e/supergauge.fixture.ts", PLAYWRIGHT_FIXTURE_TS)
        _write("e2e/smoke.spec.ts", SMOKE_SPEC_TS)

    if "pact" in stack_set or "contract" in stack_set:
        _write("contracts/api.pact.spec.ts", PACT_STARTER_TS)

    if "perf" in stack_set or "k6" in stack_set:
        _write("perf/load.k6.js", K6_STARTER_JS)

    if include_mcp:
        mcp_path = root_path / ".mcp.json"
        existing: dict[str, Any] = {}
        if mcp_path.exists():
            try:
                existing = json.loads(mcp_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        servers = existing.setdefault("mcpServers", {})
        if "playwright" not in servers or force:
            servers["playwright"] = {
                "command": "npx",
                "args": ["-y", "@playwright/mcp@latest"],
            }
            mcp_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
            written.append(".mcp.json")
        _write(".claude/commands/quorum-verify.md", CLAUDE_SLASH_CMD)

    if include_ci:
        _write(".github/workflows/supergauge-verify.yml", GITHUB_WORKFLOW_YML)

    return written
