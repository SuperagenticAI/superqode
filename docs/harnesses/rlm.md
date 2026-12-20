# RLM Workbench & RLM Architect

SuperQode's **Native RLM (Recursive Language Model)** harness (`rlm`) implements a context-as-data recursive coding architecture with one persistent Python kernel per agent, recursive child agents (`rlm.run`), batched semantic subcalls (`llm_query` / `llm_query_batched`), and tree-wide SQLite budget accounting (`src/superqode/harness/rlm_adapter.py`, `src/superqode/rlm/`).

See [RLM settings and INTELLECT-4](../advanced/rlm-profiles.md) for the CLI, TUI and macOS setup, free-route safeguards and async tools.

SuperQode also ships **RLM Architect** (`src/superqode/factory/rlm_architect.py`), an on-demand read-only recursive inspector that analyzes repositories under `MontyKernelBackend` to synthesize schema-validated 7-layer `FactorySpec` blueprints.

---

## Architecture & Execution Loop

```mermaid
flowchart TD
    Client["CLI / TUI / HarnessKernel"] --> Adapter["RLMHarnessProtocolAdapter<br/>(rlm_adapter.py)"]
    Adapter --> Root["Resident Root Worker<br/>(RootRuntimeClient, ~/.superqode/rlm/runtime)"]
    Root --> Session["RLMCodingSession (over PiPyCodingSession)<br/>Wrapped by RLMBudget (SQLite)"]
    Session --> Kernel["Persistent Python Kernel<br/>(Host | Docker | Pydantic Monty)"]
    Kernel --> Ctx["context (RLMContext)<br/>Lazy repo/doc handles"]
    Kernel --> Sub["llm_query / llm_query_batched<br/>(SubcallExecutor, semaphore=4)"]
    Kernel --> Child["rlm.run / rlm.run_batch<br/>(AgentSupervisor, max_depth=3, max_children=8)"]
    Session --> Gate{"Completion Gates<br/>(autonomous_max_rounds=3)"}
    Gate -->|Fail + rounds left| Session
    Gate -->|Pass| Done["Run Complete"]
```

### Loop Mechanics (`src/superqode/harness/rlm_adapter.py`, `src/superqode/rlm/coding_session.py`)
- **Resident Root Worker:** By default in CLI/TUI (`resident_root: true`), `RLMHarnessProtocolAdapter` attaches to a detached local resident root worker (`RootRuntimeClient`). Closing the TUI detaches without killing the kernel, active commands, or child agents; the single resident root owns all tree-wide caps (`max_depth`, `max_children`, `max_parallel`).
- **Inner Loop:** `RLMCodingSession` subclasses `PiPyCodingSession` and wraps `AgentHarness`, with every model call routed through `RLMBudget.wrap()` across lanes (`root`, `child`, `semantic`).
- **Turn & Completion Gate Verification:** Each user prompt runs 1 round by default, or up to `autonomous_max_rounds` (default `3`) when `policy.autonomous` and `policy.gates` are configured. After each model turn, the adapter verifies:
  1. No active local children (`AgentSupervisor.snapshots()` in `queued`/`running` → `RequiredChildIncomplete`).
  2. No incomplete remote A2A delegations (`RequiredDelegationIncomplete`).
  3. No unfinished durable Bash jobs (`CommandIncomplete`).
  4. If autonomous gates are enabled, runs `run_completion_gates()` (default `gate_timeout: 120s`, executed inside the sandbox when isolated) and feeds `gate_feedback(results)` into the next round on failure.
- **Concurrency:**
  - Python cells execute sequentially in the persistent kernel (`parallel_tools: false`, `python_timeout: 120s`, clamped `1..3600s`).
  - Child agents (`AgentSupervisor`): defaults `max_depth: 3`, `max_children: 8`, `max_parallel: 4`.
  - Semantic subcalls (`SubcallExecutor`): `llm_query_batched()` runs concurrently via `asyncio.Semaphore(4)` preserving input order (`max_calls: 64`, `max_batch: 16`, `max_prompt_chars: 200_000`, `max_response_chars: 200_000`, `timeout: 120s`).
  - Durable Bash jobs (`commands.start` / `commands.run`): mutating commands serialize across the family; `read_only=True` jobs run concurrently.

### Context & Memory Management
- **Context-as-Data (`RLMContext`, `src/superqode/rlm/context.py`):** Exposed as `context` inside Python. `len(context)` and `context.size()` inspect metadata lazily without loading file contents into the prompt. Methods: `files()`, `select(*patterns)`, `search(pattern, limit=200)`, `read(path)`, `chunk(size=...)` returning `ContextChunk` with `.labelled()`. Defaults: `max_files: 2000`, `max_file_bytes: 512_000`, `max_total_bytes: 20_000_000`.
- **Kernel Checkpoints & Sidecars:**
  - Transcripts under `~/.superqode/rlm/sessions/<workspace>/<session>.jsonl`.
  - Sidecar ledgers: `.agents.jsonl` (child journal), `.policy.json` (goal/gates), `.budget.sqlite3` (family inference ledger), `.commands.sqlite3` (durable Bash jobs), `.history.sqlite3` (branch-scoped history), `.delegations.sqlite3` (optional A2A).
  - Serializable variables checkpoint to `.kernel.pkl` (max `64 MiB`; in Docker, pickling/unpickling happens strictly inside the container). Under Monty, state uses `session.dump()` / `load_session` (no pickle).
- **Selective Observations:** Projects provider-facing messages via `history.project()`, replacing large tool outputs and older turns with compact receipts while keeping full branch history queryable via `history.search()`, `history.read()`, and `history.stats()` (`recent_messages: 12`, `observation_chars: 2000`).
- **Continuity:** `context-replay` with `kernel_continuity: serializable-checkpoint`.

### Model behavior

Select `rlm` and choose an execution environment in RLM settings.
Automatic mode adapts to OpenRouter INTELLECT-4 on host and Docker with
`ipython` and `wait`. Advanced settings include a separate Bash tool
and selective observations. See [RLM settings](../advanced/rlm-profiles.md).

### Recovery & Error Handling
- **Subcall Fault Isolation:** Oversized prompts, timeouts, or provider failures return `RLMResponse(error=...)` without crashing the batch; quota is atomically persisted.
- **SQLite Budget Reconciliation (`RLMBudget`):** Uses `BEGIN IMMEDIATE` across processes. When `max_tokens` or `max_cost_usd` is enabled, crashed calls or unknown token/cost reports halt further admissions until reconciled with `:rlm budget reconcile`.
- **Crash & Timeout Recovery:** If the resident worker dies mid-command, active descendants/commands are marked `interrupted` (never auto-retried; require `:rlm job reconcile`). In Docker, a cell timeout kills the kernel and restores the last completed `.kernel.pkl` on the next call.
- **Fail-Closed Sandbox:** `RLMSandboxConfig.require_available()` raises `SandboxUnavailableError` instead of silently downgrading to host.

### Permission & Sandbox Model (`src/superqode/rlm/sandbox.py`)
- **Approvals:** `supports_approvals: false` (`approval_profile: none`).
- **Host (`rlm`):** Runs with host process permissions (`pure_permissions: true`).
- **Docker:** One container per root session (or per child with `sandbox_granularity: child`), `/workspace` bind-mounted, read-only root FS, dropped Linux capabilities, `no-new-privileges`, memory/CPU/PID limits, no Docker socket, network disabled by default. `rlm.run` and `llm_query` proxy back to the host so API keys and quotas never enter the container.
- **Monty:** Requires `superqode[monty]`. `shell.run`, `workspace.write`, `workspace.edit`, `rlm.run`, and completion gates all refuse. Defaults: `monty_max_workers: 4`, `monty_memory_bytes: 64 MiB`, `monty_recursion_depth: 256`, `monty_suspensions: 512`.

---

## RLM Architect (On-Demand Factory Blueprint Generator)

`src/superqode/factory/rlm_architect.py` uses read-only `RLMContext` (excluding `.superqode/**`, `.git/**`, `.env*`, `*.pem`, `*.key`, and lockfiles) inside `MontyKernelBackend` (with pure-Python fallback) plus up to 2 bounded `llm_query` subcalls to inspect a repository and emit a schema-validated 7-layer `FactorySpec` without mutating disk.

For local recursive dynamic coding on the `builtin` engine (`context_handle`, `spawn_harness`, `dynamic_workflow_script`), see [Local Recursive Dynamic Coding](../local-recursive-dynamic-coding.md).

---

## Apple Silicon & Local Hardware Support

Native RLM routes model calls through `superqode.pipy.ai.models.resolve_model()`, supporting local OpenAI-compatible servers (`ollama`, `lmstudio`, `local-openai`) on Apple Silicon and Linux. On macOS and Linux, POSIX process groups are supported natively for host `python-bash`; on Windows, choose Docker for Python + Bash.

---

## How RLM Differs from Other Native Harnesses

- **vs. Core / Workbench:** Instead of 4-17 discrete file/search tools and stuffing raw files into chat history, RLM exposes **one persistent Python kernel** where files are lazy `RLMContext` data objects and work fans out via `rlm.run()` and `llm_query_batched()`.
- **vs. PiPy:** RLM builds on `PiPyCodingSession` for transcripts and provider streaming, adding the persistent kernel, recursive child supervisor, SQLite budget ledger, and Docker/Monty kernel isolation.
- **vs. CodeGem / Apple-Local:** RLM is provider-agnostic and optimized for deep multi-file analysis, algorithmic refactors, and recursive decomposition rather than single-family signed history or 3-tool on-device budgets.

---

## Optimization & Evaluation

Optimize RLM specs (system instructions, recursion budgets, selective observation thresholds) while locking `execution_policy` and sandbox boundaries via `sq harness optimize-omni` or `sq harness improve`.

```bash
# 1. Headless smoke test (host requires explicit pure-permissions opt-in)
SUPERQODE_PURE_PERMISSIONS_HEADLESS=1 sq -p --harness rlm \
  --provider anthropic --model claude-sonnet-4-6 \
  "Use context.search() to map all CLI entry points and summarize them."

# 2. Isolated Docker or read-only Monty runs
sq harness run rlm --rlm-boundary docker --provider openai --model gpt-4o-mini "Run pytest and fix failures"
sq harness run rlm --rlm-boundary monty --provider openai --model gpt-4o-mini "Audit authentication flows (read-only)"

# 3. HarnessBench comparison (RLM vs Core)
# Save Docker settings for RLM before benchmarking.
sq harness init core --template core -o core.yaml
sq harness bench --manifest harnessbench.yaml --output results/rlm-vs-core --live
sq harness bench-verify results/rlm-vs-core

# 4. SuperGauge L2 AgentQualityRecord + Real-App Verification
sq gauge run --spec .superqode/rlm.yaml --tasks eval-tasks.yaml \
  --repeat 3 --live --sealed --canary tsk_c1 --evaluator-independent --out rlm-record.yaml
sq gauge gate rlm-record.yaml --level L2 --require-ship
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML)

```yaml
version: 1
name: isolated-review
inherits: rlm
description: Isolated recursive coding harness with Docker Python kernel and strict budget caps.
flavor: coding

runtime:
  backend: rlm
  config:
    sandbox: docker               # host | docker | monty
    sandbox_granularity: session  # session | child
    sandbox_image: python:3.12-slim
    allow_network: false
    allow_write: true
    tool_surface: python          # python | python-bash
    observations: transcript      # transcript | selective
    resident_root: true
    max_depth: 3
    max_children: 8
    max_parallel: 4
    autonomous_max_rounds: 3
    python_timeout: 120
    gate_timeout: 120
    max_checkpoint_bytes: 67108864
    budget:
      max_calls: 64
      max_tokens: 0
      max_cost_usd: 2.0

model_policy:
  primary: anthropic/claude-sonnet-4-6
  profile: rlm
  config:
    parallel_tools: false

execution_policy:
  sandbox: docker
  approval_profile: none
  allow_read: true
  allow_write: true
  allow_shell: true
  allow_network: false

agents:
  - id: rlm
    role: recursive-coding
    tools: [python]
```

**Supported Providers & Models:** Resolves `provider/model` via `superqode.pipy.ai.models.resolve_model()` across `anthropic` (`anthropic-messages`), `google` (`google-generative-ai`), and `openai-completions` (`openai`, `ollama`, `openrouter`, `zai`, `alibaba`, `qwen-intl`, `qwen-cn`, `doubleword`, `amazon`, and any OpenAI-compatible local/cloud provider). Reasoning levels (`off|minimal|low|medium|high|xhigh`) are forwarded for reasoning-capable providers.
