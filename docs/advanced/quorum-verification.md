# Quorum & Real-App Verification

**SuperQode Quorum** brings independent cross-model peer review and deterministic **SuperGauge** real-app verification into the coding workflows your team already uses, with **zero custom agent harness**, **zero auth proxying**, and **zero vendor lock-in**.

## Core Principles

1. **Native CLIs own their own loop & auth:** Quorum invokes the unmodified official binaries already installed on your machine (`claude`, `codex`, `gemini`, `opencode`). SuperQode never extracts, stores, or proxies vendor OAuth tokens.
2. **Real-app verification over mocked unit tests:** SuperGauge (`sg/app-verification`) gates releases on deterministic checks against the real running application: Live HTTP APIs, Consumer-Driven Contracts (Pact/OpenAPI), Browser E2E (Playwright/Selenium), Mobile E2E (XCUITest/Appium/Android), plus optional Performance (`k6`), Shift-Left Security, and Human WCAG 2.2 AA + Agent Accessibility (ARIA).
3. **Human-authorized test & contract seal:** The baseline detects changes to tests/contracts; stronger adversarial protection requires separately protected custody. Sealed tests and Pact contracts are cryptographically hashed in `.superqode/test-seal.json`; any edit against that baseline deterministically fails `verification.tests_preserved`.
4. **Advisory Quorum, deterministic gates:** Cross-model peer review (`assurance.quorum_review`) is strictly advisory (`type: judged`) and may hold a candidate for human review, but only deterministic SuperGauge gates can clear a release (`ship`).

---

## Start with a preview

Run `sq quorum start --preview` in a Git checkout or enter a goal in **Quorum** on Mac. Preview uses local discovery. Manual team selection comes first. [See the command guide](../cli-reference/quorum-commands.md) for optional automation and network controls.

**Reviewed** records agreement. **Verified** requires fresh evidence from the protected suite on the candidate. Missing or changed evidence, skipped tests and stale candidates invalidate verification. A typed defect stays open without a failing check and a passing rerun after repair. Applying the candidate is a separate local action. A release check never publishes a release.

## Configure project checks

```bash
# 1. Check installed native CLIs and QA toolchains
sq quorum doctor

# 2. Initialize .superqode/quorum.yaml and .superqode/verify.yaml
sq quorum init

# 3. Scaffold repo-owned Python Selenium, contract, performance, QA MCP, Claude command & GitHub Action
sq quorum setup --stack web,api,pact,perf,a11y --mcp --ci

# 4. Human-authorize & seal the test and contract baseline
sq quorum seal

# 5. Run standalone SuperGauge verification (no login, no Quorum required)
sq verify

# 6. Or run cross-model blind review + SuperGauge verification together
sq quorum verify --agents claude,codex
```

---

## Human Test & Contract Authorization Guardrail

When an autonomous coding agent edits both implementation code and test/contract files in the same run, it can weaken assertions or relax Pact contracts to force a green build. SuperQode prevents this with a strict two-step separation:

1. **Sealing (`sq quorum seal`):** A human hashes all protected test & contract files (`e2e/**`, `contracts/**`, `pacts/**`, `tests/**`, `**/*.spec.ts`, `**/*.pact.json`) into `.superqode/test-seal.json` stamped with their identity (`git config user.name/email` or `--actor`).
2. **Proposal-only blind authoring (`sq quorum author`):** When an independent CLI (such as `codex` or `gemini`) authors new tests, it writes ONLY into `.superqode/quorum/proposals/<proposal-id>/files/` and never directly into the repo.
3. **Human approval (`sq quorum seal --approve <proposal-id>`):** After a human inspects the staged files, approval promotes them into the repository and updates `.superqode/test-seal.json`.

Any unapproved edit or deletion of a sealed test/contract file causes `sq verify` and `sq quorum seal --check` to fail deterministically.

---

## Verification Layers (`.superqode/verify.yaml`)

Enable only the layers that match your application surface:

| Layer | SuperGauge Measure | What It Verifies |
| :--- | :--- | :--- |
| **Test Preservation** | `verification.tests_preserved` | Human test seal intact + no deleted tests or added `.skip`/`.only` markers |
| **Live API** | `verification.api_contracts` | Real HTTP status, JSON schema keys, `401`/`403` auth boundaries, zero `5xx`, latency |
| **Contract / Pact** | `verification.contract_tests` | Pinned Pact, OpenAPI diff, or Protobuf consumer contracts with zero breaking changes |
| **Browser E2E** | `verification.browser_e2e` | Real Playwright or Selenium journeys, zero `pageerror`, `console.error`, or failed `4xx`/`5xx` XHR + visual proof digests |
| **Mobile E2E** | `verification.mobile_e2e` | Real XCUITest, Appium, or Android Espresso journeys with zero crashes/ANRs |
| **Accessibility *(optional)*** | `verification.accessibility` | Human WCAG 2.2 AA (`axe-core`, `24x24px` target size) + Agent ARIA tree (unlabeled interactive controls) |
| **Performance *(optional)*** | `verification.performance` | Grafana `k6`, Gatling, or JMeter p95 latency and error-rate thresholds |
| **Security *(optional)*** | `verification.security_scan` | Shift-left secret scanning, SCA, SAST, or OWASP DAST (`gitleaks`, `semgrep`, `pip-audit`, OWASP ZAP) |

Runs emit `sg/app-verification@0.2` records, a digest-bound evidence manifest,
and native reports. Local host checks do not establish sealed held-out tests or
independent evaluation, so successful checks carry a `hold` decision and usually
reach L1. Missing/stale reports, zero-test layers and missing baselines fail
verification. A release requires separately established higher assurance.

Command-based layers require a fresh `supergauge.layer-result/1` report at
`report_path`. The command receives `SUPERGAUGE_RESULT_PATH`. Exit zero alone
never supplies test counts or zero-error assertions. Native Playwright reports
remain readable when supplied with runtime-listener attachments. Newly generated Selenium checks write SuperGauge reports directly.

The test seal is hash-based change detection relative to a baseline. A baseline
writable by the candidate worker does not authenticate human approval; protect
that baseline outside the worker's write scope for stronger custody.

See [SuperGauge over A2A](supergauge-a2a.md) for the independent extension,
new adapter contract and the distinction between check success and release.
