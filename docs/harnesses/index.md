# SuperQode Native Harnesses

SuperQode ships a family of **first-party, open-source native harnesses** built directly into the `superqode` runtime (`src/superqode/harness/catalog.py`, `src/superqode/harness/templates.py`). Each harness is a complete, inspectable execution loop with its own tool surface, context/memory management, recovery semantics, permission/sandbox contract, and reproducible evaluation commands.

This section provides **leaderboard-ready, source-grounded documentation** for external benchmark teams, enterprise reviewers, and harness engineers evaluating SuperQode.

---

## Native Harness Comparison Matrix

| Harness | ID(s) / Aliases | Runtime Backend | Default Tools | Continuity & Session Format | Sandbox / Permissions | Primary Strength & When to Choose |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **[Core](core-and-workbench.md)** | `core` (`minimal`) | `builtin` (`HarnessKernel` → `AgentLoop`) | 4 (`read`, `write`, `edit`, `bash`) | `context-replay` (JSONL) | `local` / `balanced` approvals; clamps to `local-os`, `docker`, `apple-container` | Default lean coding loop with minimal prompt overhead and strict approval gating. Best general-purpose baseline. |
| **[Workbench](core-and-workbench.md)** | `workbench` (`coding`, `native`, `build`), `benchmark-coding` | `builtin` (`HarnessKernel` → `AgentLoop`) | 17 coding + web tools + MCP | `context-replay` (JSONL) | `local` / `balanced` (`yolo` in `benchmark-coding`) | Full-featured daily coding harness with web search, MCP, auto-continue, semantic tool retry, and `checks.enabled: true`. Recommended starting point. |
| **[RLM Workbench & Architect](rlm.md)** | `rlm`, `rlm-docker`, `rlm-monty`, `rlm-hybrid`, `rlm-hybrid-docker`, `rlm-selective` | `rlm` (resident root worker over `PiPyCodingSession`) | 1 (`python`) or 2 (`python`, `bash` in hybrid) | `context-replay` + `serializable-checkpoint` (`.kernel.pkl` / Monty dump) | Host (`pure_permissions`), Docker (network off), or Pydantic Monty (read-only) | Context-as-data recursive coding (`RLMContext`), persistent Python kernel, recursive child agents (`rlm.run`), batched `llm_query`, and SQLite budget accounting. |
| **[PiPy](pipy.md)** | `pipy` (`pi`, `pi-python`) | `pipy` (`superqode.pipy` → `AgentHarness`) | 4 (`read`, `bash`, `edit`, `write`) + MCP bridge (`mcp_search`, `mcp_call`, `mcp_code_mode`) | `exact-resume` (`pi-jsonl-v3` append-only tree) | Host (`pure_permissions`) + hosted contextual policy (`guard_pipy_tools`) | Pi-inspired Pythonic loop with lossless tree compaction, mid-run steering, optional Monty `python_program`, and WorkOrder replay recovery. |
| **[SystemOne & Jev](systemone-jev.md)** | `systemone` (`systemone-coding`), plus `flavor: decision` | `builtin` sidecar or `systemone` standalone | `full` (deferred via BM25 → lexical → Jev judge) | `context-replay` (JSONL) | Shadow-by-default; hard denials bypass SystemOne; fail-open | Separates coding model from bounded decision provider (TypeSafe Jev, Gemini Decision, OpenAI Decisions) for progressive tool discovery, tool gating, and context pruning. |
| **[Apple Silicon & Local](apple-silicon-local.md)** | `apple-local`, `silicon` | `builtin` (`core_loop_policy`, `silicon-v1`) | 3 (`read`, `write`, `edit`) or 4 (`read`, `search`, `edit`, `write`) | `context-replay` (JSONL) | `local` / `balanced`, **no shell, no network**; host checks in OS sandbox or Apple Container | Built for small local models and Apple Silicon: Apple Foundation Models, Swift MLX, 70% unified-memory contract, 76% context projection, and exo cluster handoffs. |
| **[CodeGem](codegem.md)** | `codegem` (`code-gem`) | `codegem` (`CodeGemStream` over `PiPyCodingSession`) | 6 (`read`, `write`, `edit`, `search`, `python`, `bash`) | `exact-resume` (`codegem-jsonl-v1` with verbatim `thoughtSignature`) | Host (`pure_permissions`) + contextual policy | Purpose-built for Google Gemini (3/4) and local Gemma (3/4) with signed Gemini history, local EmbeddingGemma semantic search, and HTTP/2 continuation hops. |
| **[Pydantic Coder & PydanticAI](pydantic-coder.md)** | `pydantic-coder` (ACP), `runtime.backend: pydanticai` | Isolated ACP worker or `PydanticAIRuntime` | `Coder` workspace tools or bridged `ToolRegistry` | `FileSessionStore` (32 MB cap) or `DeferredToolRequests` | Read-only default + ACP approvals (`pydantic-coder`); `Permission.ASK` pause/resume (`pydanticai`) | Typed PydanticAI agent execution with `FallbackModel`, optional Prefect/DBOS durable wrappers, and Logfire tracing. |
| **[No-Tool](core-and-workbench.md#no-tool-harness)** | `no-tool` (`no_tool`) | `builtin` (`flavor: no_tool`) | 0 (none) | `context-replay` | `sandbox: none`, `approval_profile: deny` | Pure model-only reasoning baseline with zero repository or tool access for clean model-vs-harness ablations. |

---

## How SuperQode Optimizes Harnesses

SuperQode treats harness optimization as an **auditable, evidence-gated engineering discipline** that separates execution, measurement, optimization, and promotion. Every optimizer enforces a **never-mutates-live-spec** contract: candidates are staged in isolated directories, audited against safety policies, and gated on sealed held-out tasks.

```mermaid
flowchart LR
    Run["1. Run & Mine Failures<br/>sq harness eval / mine-failures"] --> Opt["2. Optimize Candidate<br/>GEPA Omni / Meta-Harness /<br/>SkillOpt / SystemOne Tune"]
    Opt --> Audit["3. Deterministic Safety Audit<br/>audit-candidate (no protected edits,<br/>no permission widening)"]
    Audit --> Bench["4. Sealed Held-Out Gate<br/>sq harness bench / sq gauge run"]
    Bench --> Promote["5. Staged Rollout<br/>stage → canary → activate / rollback"]
```

### 1. Guarded GEPA Omni (`sq harness optimize-omni`)
Optimizes complete `HarnessSpec` YAML files across `split: held-in` tasks while keeping `split: held-out` tasks completely sealed (`src/superqode/harness/omni.py`):
- **`--engine omni` (default):** Runs **GEPA**, **AutoResearch**, and **GEPA meta-harness** in parallel during exploration (default per-explorer budget = `max_evals / 4`), then continues from the strongest candidate with `--continuation-engine gepa`.
- **Policy-gated rollouts:** Every proposed YAML candidate is parsed and audited before execution; invalid, out-of-scope, protected-surface, permission-widening, or check-weakening candidates immediately score `0`.
- **Artifacts:** Staged under `.superqode/harness-optimizations/<spec>-<timestamp>/` (`baseline/harness.yaml`, `staged/best_harness.yaml`, `evals/`, `report.json`, `report.md`). Exits with code `2` on held-out regression.

### 2. Meta-Harness Outer Loop (`sq harness optimize`)
Integrates with `superagentic-metaharness` (`src/superqode/harness/optimize.py`) to export a bounded project (`baseline/harness.yaml`, `eval-tasks.yaml`, `tasks.json`, `trace-evidence.md`), run hill-climb or frontier/Pareto search across `codex`, `gemini`, `omnigent`, or `fake` backends, and inspect ledgers with `sq harness optimize-inspect` / `sq harness optimize-ledger`.

### 3. Auditable Self-Improvement Loop (`sq harness improve`)
Mines structured failure records from `harness test`, `harness eval`, and Harbor/Terminal-Bench runs (`src/superqode/harness/self_improve.py`):
- Deduplicates failure fingerprints into `.superqode/self-improve/logbook/failure_patterns.yaml`.
- Tracks every accepted/rejected candidate diff in `.superqode/self-improve/candidates.jsonl` to prevent retrying previously rejected diffs (`duplicate_rejected_candidate`).
- Enforces `optimization.editable_surfaces` and `optimization.protected_surfaces` (`execution_policy`, `checks`, `approvals`, `sandbox`) via `sq harness audit-candidate`.

### 4. Candidate Promotion Lifecycle (`sq harness promote`)
Append-only promotion registry at `.superqode/harnesses/promotions.jsonl` with SHA-256 pre-promotion rollback snapshots (`src/superqode/harness/promotion.py`):
- **`stage` → `canary` → `activate` (or `rollback`)**.
- Canary routing is deterministic (`sha256(workorder_id)[:8] % 100 < percent`).
- `activate` requires a live held-out HarnessBench scorecard with matching SHA-256 digests, zero regressions, `candidate.score.mean >= base.score.mean`, and contextual governance approval, then atomically swaps the spec via `os.replace`.

### 5. Skill Optimization & SystemOne Tune
- **SkillOpt (`sq skills optimize` / `sq skillopt`):** Optimizes `.agents/skills/*/SKILL.md` using GEPA or Omni (`--candidate-selection pareto`, `--frontier-type hybrid`, `--max-edits 8`) without overwriting live skills.
- **SystemOne Tune (`sq harness tune`):** Uses GEPA to optimize text leaves of a fixed `ChoiceQuestion` pack (supports TypeSafe Jev, Gemini Decision, or OpenAI Decisions as scorer), including multi-round active learning (`--batch-size 5`) and a >=30 dev + >=30 sealed verification gate.

---

## Reproducible Evaluation & Leaderboard Commands

Both `superqode` and `sq` map identically to `superqode.main:cli_main`.

### 1. Head-to-Head Harness Comparison (HarnessBench)
Compare any two or more harnesses on identical tasks and identical model/provider:

```bash
# Export frozen HarnessSpec files from built-in templates
sq harness init core --template core -o core.yaml
sq harness init rlm --template rlm -o rlm.yaml
sq harness init pipy --template pipy -o pipy.yaml
sq harness init codegem --template codegem -o codegem.yaml

# Run a reproducible HarnessBench package and verify SHA-256 checksums
sq harness bench --manifest harnessbench.yaml --output results/comparison --live
sq harness bench-verify results/comparison
```

### 2. SuperGauge Agent Quality Records (L1-L4)
Emit a machine-verifiable SuperGauge `0.1` `AgentQualityRecord` with sealed held-out splits, canary checks, and pass^k reliability (`src/superqode/gauge/levels.py`):

```bash
# Emit an L2/L3-conformant AgentQualityRecord
sq gauge run \
  --spec core.yaml \
  --tasks eval-tasks.yaml \
  --provider openai \
  --model gpt-4o-mini \
  --repeat 5 \
  --live \
  --sealed \
  --canary tsk_c1 --canary tsk_c2 \
  --evaluator-independent \
  --out record.yaml

# Enforce L2 or L3 conformance and inspect scorecard
sq gauge gate record.yaml --level L2 --require-ship
sq gauge show record.yaml
sq gauge verify record.yaml --spec core.yaml
```

### 3. Real-App Verification & Cross-Model Quorum
Verify real application changes with cryptographic test seals, Playwright/Pact/API gates, and optional blind cross-model review ([Quorum & Real-App Verification](../advanced/quorum-verification.md)):

```bash
# Standalone deterministic L2 SuperGauge verification
sq verify --config .superqode/verify.yaml

# Cross-model blind review + deterministic SuperGauge verification
sq quorum verify --agents claude,codex --base HEAD
```

---

## Explore Each Native Harness

- [Core, Workbench & No-Tool](core-and-workbench.md)
- [RLM Workbench & RLM Architect](rlm.md)
- [PiPy](pipy.md)
- [SystemOne & Jev Tool Routing](systemone-jev.md)
- [Apple Silicon & Local Harnesses (`apple-local` & `silicon`)](apple-silicon-local.md)
- [CodeGem](codegem.md)
- [Pydantic Coder & PydanticAI Backend](pydantic-coder.md)
