# SuperQode Quorum

SuperQode Quorum runs multi-agent consensus workflows over your coding agents so every stage of a task goes through independent proposals, structured cross-review, blocking-defect repair, and verified voting before anything touches your checkout.

Instead of copying prompts, diffs, and session logs between separate coding tools by hand, Quorum automates the debate loop across the CLIs and local models you already use.

## Why Closed-Circuit Stages

Single-agent coding runs move quickly, yet one model regularly misses defects that another model catches immediately. Linear pipelines (sequential or parallel steps) organize tasks into stages, yet still lack a circular review-and-repair loop inside every stage.

Quorum places a governed consensus loop inside **Plan**, **Build**, **Verify / QA**, and **Release** stages:

```text
  Goal + Team
       |
       v
+-------------------------------------------------------------+
|  Closed-Circuit Stage Loop (Plan / Build / Verify / Gate)   |
|                                                             |
|  1. Blind / Independent Proposal or Single-Writer Build     |
|  2. Cross-Review Against Frozen 5-Criterion Phase Rubric    |
|  3. Blocking Defects Force Automatic Repair & Fresh Review  |
|  4. Exact Integer Voting & Agreement Score Check            |
+-------------------------------------------------------------+
       |
       v
  Protected SuperGauge Verification (Sealed Checks)
       |
       v
  Explicit Digest-Bound Apply (Mac, CLI, or iPhone/iPad)
```

Every stage runs under explicit call, round, and wall-clock budgets. A stage advances only when reviewers satisfy the configured voting policy, or pauses for human review when rounds or budgets expire.

## Supported Teams: Cross-Lab & Local AI

Quorum mixes any combination of supported builders and reviewers in the same workflow:

- **US Frontier CLIs:** OpenAI Codex (`codex`), Anthropic Claude Code (`claude`), Google Antigravity (`agy`), and xAI Grok (`grok`).
- **China Frontier CLIs:** Alibaba Qwen Code (`qwen`) and Moonshot Kimi Code (`kimi`). Kimi Code runs with automatic permissions in noninteractive prompt mode and is restricted to the Builder role until its CLI provides an enforced read-only review mode.
- **Local AI Engines:** Ollama, LM Studio, llama.cpp, and MLX on your Mac.

### Set reasoning and call limits on Mac

Select a team, then choose **Reasoning** on the Codex, Grok, Antigravity or Claude Code card. For example, you can give the builder more time to reason and use a lower effort for a quick review. Each choice follows the agent if you swap roles. It leaves the CLI’s own preferences unchanged.

In **Advanced settings**, choose a model for each supported agent and set **Time per call** for the team. The default is 10 minutes. Each call also ends when the overall workflow budget runs out. On SuperagentOS, Grok starts with `grok-4.7-build-fast` and low reasoning effort. **Use CLI model defaults** resets model choices and keeps the reasoning settings.

For a SuperagentOS run, check the CLI versions on the selected machine. Confirm any missing CLI installation and sign in inside the VM. If Antigravity updated itself, Quorum can restore a saved copy of the pinned version when it matches the VM’s installation record. Preview shows pending recovery. Starting the workflow performs it.

### Local Quorum on Mac (Local Writer & Local Reviewer)

You can run Quorum entirely on your Mac using local models, or pair a **Local Reviewer** alongside a US or China frontier CLI Builder:

- **Cross-engine local pairing:** Assign one local model as Builder and a different local model as Reviewer across **Ollama**, **LM Studio**, **llama.cpp**, or **MLX** (for example, one Ollama model building while an LM Studio model or a second Ollama tag reviews).
- **Separate writer and reviewer qualification:** Before joining a Quorum team, local writers pass literal-edit exercises and local reviewers pass known-defect detection checks (valid for 24 hours).
- **Strict self-review blocking:** Canonical model digest checks prevent the same model weights from reviewing themselves, even when exposed on two different local endpoints or ports.
- **Explicit local-only disclosure:** The macOS app checks every configured participant (including any Chair) before showing a local-only banner. Local AI seats run on **This Mac**; SuperagentOS VMs run official guest CLIs over offline VSOCK.

### Self-Review Prevention & Subscription Filtering

- **Canonical self-review ban:** Quorum resolves CLI aliases and local model digests across endpoints so a builder never grades or votes on its own work.
- **Subscription environment hardening:** Child CLI subprocesses strip paid pay-per-token API key, auth token, and custom endpoint environment overrides so official CLIs authenticate through their own signed-in subscription accounts.
- **Secret exclusion:** Reviewer snapshots omit `.env*`, `.pem`, `.key`, `id_rsa`, `credentials.json`, and related secret files before any agent starts.

## How Each Stage Works

### 1. Plan (Blind First, Then Peer-Graded)

With two or more agents and **Independent first** enabled:

1. Both agents draft independently in separate workspaces without seeing each other's output.
2. Each agent grades the peer draft against the frozen 5-criterion Plan rubric (`correctness`, `scope_security`, `verification`, `requirements_coverage`, `risk_mitigation`).
3. Both critiques feed into synthesis, and both agents vote independently on the combined plan.
4. Advancement requires approval from both voters, `MET` on the three mandatory criteria (`correctness`, `scope_security`, `verification`), at least 8 of 10 total ratings `MET`, and zero open blockers or pending items.

### 2. Build (Single-Writer Lease & Frozen Diff Review)

1. Exactly one authorized builder edits an isolated Git worktree under a project writer lease. Your main checkout remains untouched during execution.
2. After the builder finishes, Quorum freezes the working-tree diff and creates isolated read-only snapshots for each reviewer with filesystem tamper checks.
3. Reviewers grade the frozen diff against the 5-criterion Build rubric (`correctness`, `scope_security`, `verification`, `maintainability`, `edge_cases`) and emit structured ballots (`APPROVE`, `REQUEST_CHANGES`, or `REJECT`) with explicit `blocking_issues`.
4. Any blocking defect forces an automatic repair round and a fresh cross-review against the updated diff.

### 3. Verify / QA & Protected SuperGauge Checks

- **Test (`checks_only`):** Executes sealed SuperGauge project checks against the exact reviewed candidate digest.
- **Verify:** Combines sealed checks with an independent team QA review (`correctness`, `scope_security`, `verification`, `reproduction_evidence`, `regression_safety`).
- **Release (opt-in strict gate):** Requires at least two independent reviewers, unanimous approval, and 100% rubric support (`correctness`, `scope_security`, `verification`, `rollback_readiness`, `human_authority`) to record `no_objection`. Quorum never pushes code or publishes releases automatically.

### 4. Scoring, Budgets & Exhaustion Policies

- **Voting policies:** `severity-gated` (default), `unanimous`, or `majority`.
- **Exact integer thresholds:** Criterion support is checked with exact integer math (`met * 100 >= expected * target_pct`). Missing rubric labels default to `PENDING` so denominators remain constant.
- **Agreement score:** Computed across panels of two or more reviewers as the fraction of criteria with matching labels.
- **Hard caps and recovery:** Every workflow enforces `max_rounds`, `max_provider_calls`, and `max_wall_seconds`. When limits are reached, Quorum follows `on_exhaustion` (`pause` by default, or `chair_resolve` / `accept_with_dissent`) and supports cancellation and resume.

## Software Factory Integration

Quorum and Software Factory work in both directions:

- **Import a saved Factory into Quorum:** Open **Quorum** on Mac and select your project's `.superqode/factory.yaml`. Quorum converts each stage into a closed-circuit review loop while preserving `human_gate` approval pauses and protected SuperGauge checks.
- **Launch from Factory Studio:** Click **Run with Quorum Loop** directly inside Factory Studio.
- **Save or export as Factory YAML:** Preview your Quorum team, policy, round limits, and target as a `.superqode/factory.yaml` definition, save it to the project (with diff preview and overwrite protection), or export a portable YAML copy.

## Isolated Execution in SuperagentOS

Instead of running external CLIs on your host Mac, switch **Where to run** to a running **SuperagentOS** VM:

- Communicates over the private `0700` Unix control socket and offline VSOCK (`network_mode: offline` by default; `--saos-network nat` requires explicit selection).
- Transfers filtered repository bundles (excluding `.git`, `.env`, keys, and secrets) into isolated Agent Spaces.
- Runs per-round read-only checkpoints (`overlay_fork`) or disposable verification VMs (`ephemeral_vm`).
- Pulls the reviewed candidate diff back into an isolated local worktree for explicit Apply.

```bash
sq quorum run \
  --goal "Fix the retry idempotency check" \
  --team codex,grok,antigravity \
  --target superagentos \
  --saos-machine dev \
  --saos-space quorum \
  --saos-verifier-isolation overlay_fork
```

## Atomic Digest-Bound Apply & SuperTrace

- **Explicit Apply only:** Nothing modifies your repository until you approve **Apply** against the exact reviewed `candidate_digest`.
- **Concurrent-edit safety:** Before replacing any file, Apply validates expected original contents and file modes, monitors concurrent saves on macOS with `kqueue`, retains displaced originals in recovery archives stored outside deletable run folders, and rolls back atomically on filesystem errors.
- **SuperTrace:** Open **SuperTrace** in the top-level macOS sidebar (or run `sq quorum trace RUN_ID`) to inspect every proposal, critique, per-criterion ballot, blocking finding, repair round, and guest VM receipt, or export complete JSON traces.
- **Shared Mac and CLI state:** Both clients share `~/Library/Application Support/SuperQode/quorum` on macOS. Paste an `sqrun-v1...` locator from the CLI into **Quorum -> Open CLI run** on Mac to monitor or resume the same run.
- **Per-repository privacy and public summaries:** Run `sq quorum privacy --network deny` to block external launches per repository, or `sq quorum trace RUN_ID --public` to export a content-free `superqode.quorum-summary/1` JSON containing only status flags and counts.
- **Verified SpecMem lessons:** When a Quorum repair resolves a defect and passes independent verification, repository-scoped lessons with full provenance (discoverer, fixer, verifier) can feed into local SpecMem while honoring Forget tombstones.

## Mobile Approvals on iPhone & iPad (Companion v0.3.0)

Paired over your own Tailscale network with SuperQode `2.53.0+` on Mac:

- Launch new Quorum runs (built-in templates or your saved Factory) on This Mac or SuperagentOS.
- Follow live stage progress, round agreement, ballots, and findings.
- Approve paused Factory human gates with digest binding (`Approve stage and resume`).
- Stop active runs and explicitly Review & Apply approved candidates when your device pairing has Approval access.

## Quick Start

### macOS App

Install via Homebrew or download the notarized DMG from [GitHub Releases](https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg):

```bash
brew install --cask superagenticai/tap/superqode
```

Open a Git project, select **Quorum** in the sidebar, enter a goal, choose your Builder and Reviewers (US labs, China labs, or Local AI), select **This Mac** or **SuperagentOS**, preview the team or Debate Room, and click **Start Quorum**.

### Command Line

```bash
# Preview the team, stages, and call budget locally (0 model calls)
sq quorum start "Prevent duplicate orders on retry" --team codex,claude --preview

# Run a Plan -> Build -> Verify workflow
sq quorum run --goal "Prevent duplicate orders on retry" --team codex,claude

# Inspect trace and apply the exact reviewed candidate digest
sq quorum trace RUN_ID
sq quorum workflow apply RUN_ID --candidate DIGEST
```

For full CLI flags, templates, and JSON schemas, see [Quorum & Verify Commands](cli-reference/quorum-commands.md).
