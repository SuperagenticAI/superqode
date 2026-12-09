# Quorum & Verify Commands

Zero-harness cross-model peer review and standalone SuperGauge real-app verification.

## `sq verify`

Run standalone deterministic SuperGauge verification (Live API, Pact/Contract, Browser E2E, Mobile E2E, optional Accessibility, Performance, and Security) with **zero login** and **zero Quorum requirement**.

```bash
sq verify
sq verify --config .superqode/verify.yaml --out .superqode/verify-runs/pr-42
```

Exits non-zero if any enabled deterministic gate or the human test seal fails, and writes an L2-conformant `record.yaml`.

---

## `sq quorum detect`

Lists unmodified official subscription-backed coding-agent CLIs detected on `PATH` (`antigravity`, `gemini`, `grok`, `codex`, `claude`, `copilot`, `kiro`, `muse`, `junie`, `opencode`, `amp`, `droid`, `qoder`, `qwen`, `kimi`, `mcode`, `zcode`).

Quorum automatically strips paid pay-per-token API key environment variables from child CLI subprocesses so every CLI runs strictly on its native subscription authentication.

```bash
sq quorum detect
```

## `sq quorum doctor`

Checks environment readiness across native CLIs, Node/`npx`, Playwright, `@playwright/mcp`, Pact, Mobile toolchains (`xcodebuild`/`adb`/`appium`), and `.superqode/test-seal.json`.

```bash
sq quorum doctor
```

## `sq quorum init`

Scaffolds `.superqode/quorum.yaml` (using detected native CLIs) and `.superqode/verify.yaml`.

```bash
sq quorum init [--force]
```

## `sq quorum setup`

Drops 100% repo-owned starter templates into your repository:
- `e2e/supergauge.fixture.ts` & `e2e/smoke.spec.ts` (Playwright fixture enforcing zero `pageerror`, `console.error`, failed `4xx`/`5xx` XHR, screenshots, and WCAG 2.2 AA + Agent ARIA checks)
- `contracts/api.pact.spec.ts` (consumer-driven contract starter)
- `perf/load.k6.js` (Grafana `k6` load & p95 latency gate)
- `.mcp.json` (`@playwright/mcp`) & `.claude/commands/quorum-verify.md`
- `.github/workflows/supergauge-verify.yml`

```bash
sq quorum setup --stack web,api,pact,perf,a11y --mcp --ci
```

## `sq quorum seal`

Human authorization guardrail for tests and Pact/OpenAPI contracts.

```bash
# Seal all protected tests and contracts under human authorization
sq quorum seal [--actor "Name <email>"]

# Verify sealed files have zero unauthorized modifications (CI gate)
sq quorum seal --check

# Human-approve and promote a staged agent test proposal into the repo & seal
sq quorum seal --approve <proposal-id>
```

## `sq quorum author`

Asks an independent native CLI to propose real, un-mocked tests based on the current git diff. **Never modifies sealed repository files directly**; writes staged files into `.superqode/quorum/proposals/<proposal-id>/files/` pending human approval.

```bash
sq quorum author --agent codex --focus playwright,api,pact
```

## `sq quorum review`

Runs blind parallel Round 1 + optional anonymized Round 2 peer review across installed native CLIs.

```bash
sq quorum review --agents claude,codex --policy severity-gated --base HEAD
```

Supported policies: `severity-gated` (default: blocks on `critical`/`high` issues), `unanimous`, `majority`.

## `sq quorum verify`

Runs cross-model blind review followed by the full deterministic SuperGauge verification suite, attaching `assurance.quorum_review` as an advisory measure in `record.yaml`.

```bash
sq quorum verify --agents claude,codex
sq quorum verify --skip-review
```

## `sq quorum status`

Displays the JSON state, ballots, and SuperGauge record path for the latest or a specific Quorum run.

```bash
sq quorum status [<run-id>]
```
