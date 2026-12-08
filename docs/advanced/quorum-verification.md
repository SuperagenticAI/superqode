# Quorum & Real-App Verification

**SuperQode Quorum** brings independent cross-model peer review and deterministic **SuperGauge** real-app verification into the coding workflows your team already uses, with **zero custom agent harness**, **zero auth proxying**, and **zero vendor lock-in**.

## Core Principles

1. **Native CLIs own their own loop & auth:** Quorum invokes the unmodified official binaries already installed on your machine (`claude`, `codex`, `gemini`, `opencode`). SuperQode never extracts, stores, or proxies vendor OAuth tokens.
2. **Real-app verification over mocked unit tests:** SuperGauge (`sg/app-verification`) gates releases on deterministic checks against the real running application: Live HTTP APIs, Consumer-Driven Contracts (Pact/OpenAPI), Browser E2E (Playwright/Selenium), Mobile E2E (XCUITest/Appium/Android), plus optional Performance (`k6`), Shift-Left Security, and Human WCAG 2.2 AA + Agent Accessibility (ARIA).
3. **Human-authorized test & contract seal:** AI coding agents cannot silently weaken or rewrite tests/contracts to match buggy code. Sealed tests and Pact contracts are cryptographically hashed in `.superqode/test-seal.json`; any unauthorized edit deterministically fails `verification.tests_preserved`.
4. **Advisory Quorum, deterministic gates:** Cross-model peer review (`assurance.quorum_review`) is strictly advisory (`type: judged`) and may hold a candidate for human review, but only deterministic SuperGauge gates can clear a release (`ship`).

---

## Quick Start (60 Seconds)

```bash
# 1. Check installed native CLIs and QA toolchains
sq quorum doctor

# 2. Initialize .superqode/quorum.yaml and .superqode/verify.yaml
sq quorum init

# 3. Scaffold repo-owned Playwright, Pact, k6, @playwright/mcp, Claude command & GitHub Action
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
| **Security *(optional)*** | `verification.security_scan` | Shift-left secret scanning, SCA, SAST, or OWASP DAST (`gitleaks`, `semgrep`, `npm audit`, OWASP ZAP) |

Every run emits an **L2-conformant SuperGauge `AgentQualityRecord`** (`record.yaml`) that can be independently validated with `supergauge/conformance/check.py --level L2 --require-ship`.
