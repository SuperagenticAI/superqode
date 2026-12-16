# Core, Workbench & No-Tool Harnesses

**Core**, **Workbench**, **Benchmark-Coding**, and **No-Tool** are SuperQode's native `builtin` harnesses. All four execute on the same deterministic `HarnessKernel` → `RuntimeHarnessBackend("builtin")` → `AgentLoop` engine (`src/superqode/harness/kernel.py`, `src/superqode/harness/backends/runtime.py`, `src/superqode/agent/loop.py`), differentiated strictly by their `HarnessSpec`, `NativeLoopPolicy`, and `ToolRegistry` profile.

---

## Architecture & Execution Loop

```mermaid
flowchart TD
    Spec["HarnessSpec YAML<br/>(core / workbench / no-tool)"] --> Kernel["HarnessKernel & HarnessSession<br/>(Governance, Hooks, Run Store)"]
    Kernel --> Backend["RuntimeHarnessBackend('builtin')<br/>(ModelPolicy + ToolRegistry + Sandbox Clamp)"]
    Backend --> Loop["AgentLoop<br/>(Streaming + DoomLoopGuard + Compaction)"]
    Loop --> Tools["Tool Batch Executor<br/>(Sequential if mutating or approvals enabled)"]
    Tools --> Pause{"Approval = ASK?"}
    Pause -->|Yes| Save["Save Approval Continuation<br/>approve_pending() / reject_pending()"]
    Pause -->|No| Loop
```

### Loop Mechanics (`src/superqode/agent/loop.py`, `src/superqode/agent/loop_policy.py`)
- **Iterations:** `max_iterations: 0` (unlimited) for `core`, `workbench`, and `no-tool`; runs until the model returns no tool calls, cancellation is triggered, or session token/cost caps (`SUPERQODE_MAX_SESSION_TOKENS`, `SUPERQODE_MAX_SESSION_COST_USD`) are reached.
- **`NativeLoopPolicy` Differences:**
  - **Core (`core_loop_policy()`):** `reminders=False`, `semantic_tool_retry=False`, `auto_continue_limit=0`, `peer_agents=False`, `mcp=False`. Tool contract: `core-tools-v1`.
  - **Workbench (`workbench_loop_policy()`):** `reminders=True`, `semantic_tool_retry=True` (`max_unexecuted_tool_intent_retries=1`), `auto_continue_limit=2` (auto-continues on `finish_reason == "length"`), `peer_agents=True`, `mcp=True`. Tool contract: `workbench-v1`.
  - **No-Tool (`flavor: no_tool`):** `tools_enabled=False`; single model pass with zero repository or tool access.
- **Parallel vs. Sequential Tool Dispatch (`_execute_tool_batch`):**
  - Tool batches execute concurrently via `asyncio.gather()` **only** when `parallel_tools=True`, `len(runnable) > 1`, **and every tool in the batch has `read_only=True`**.
  - Any batch containing a mutating tool (`edit`, `write`, `bash`, MCP) runs sequentially in assistant call order.
  - Because `AgentLoop` enforces read-only gating per batch, `runtime.backend == "builtin"` honours `model_policy.parallel_tools` (`True` on Core, Workbench, and SystemOne) across all approval profiles.

### Context & Memory Management
- **Adaptive Compaction (`AgentLoop._maybe_summarize()`):**
  - Enabled by default (`SUPERQODE_AUTO_COMPACT=0` disables it).
  - Threshold: `min(window - reserve, 200_000)` (overridable via `SUPERQODE_COMPACT_AT_TOKENS`), with `reserve = clamp(20% of window, 1024..16384)` and `keep_recent = clamp(40% of window, 1024..24576)`.
  - Pipeline: `BEFORE_COMPACT` hook → optional SystemOne Jev context prune (`SUPERQODE_JEV_CONTEXT`) → 9-section structured LLM compaction (`compaction.compact_history()`) → fallback mechanical prune-from-front (`_prune_stale_tool_outputs`).
- **Bounded Host Context Selection (`src/superqode/harness/context_policy.py`):**
  - `ContextPolicyEngine` stores oversized older tool outputs (`min_chars=4000`, `pressure_chars=24000`) in `ContextArtifactStore` (SQLite) and replaces them in `enforce` mode with `reference_excerpt()` pointers readable via `read_context_chunk`.
  - Oversized single tool outputs also spill to disk via `truncate_with_spill()` (default 100 KB cap).
- **Context Handles (`src/superqode/harness/context_handles.py`):**
  - Supports `file:`, `repo:`, `diff:`, `run:`, and `artifact:` handles (up to `2 MB` per handle) with `peek_context_handle`, `grep_context_handle`, and `chunk_context_handle` (`12,000` chars/chunk).
- **Continuity:** `context-replay` via JSONL session files under `.superqode/sessions` (`session_history_limit: 20` for Core/Workbench, `8` for No-Tool).

### Tool Discovery & Toolsets (`src/superqode/tools/base.py`)
- **Core (`tool_profile: core`):** 4 tools: `read`, `write`, `edit`, `bash`.
- **Workbench (`tool_profile: coding` filtered by `workbench_template`):** 17 direct tools (`read_file`, `write_file`, `list_directory`, `edit_file`, `insert_text`, `patch`, `multi_edit`, `grep`, `glob`, `local_code_search`, `repo_search`, `code_search`, `bash`, `todo_write`, `todo_read`, `web_search`, `web_fetch`), plus **`run_code`** (persistent `pydantic-monty>=1.7.0` Code Mode REPL with read-only `/workspace`, `sq.*` read helpers + bounded read-only `sq.ask_subagent`, and typed `mcp.<server>.<tool>(...)` when MCP servers are attached, suppressing raw `mcp_*` schemas from the top-level tool list while routing every nested call through `AgentLoop._execute_tool`). Disable with `SUPERQODE_WORKBENCH_CODE_MODE=0`.
- **No-Tool (`tool_profile: none`):** Empty `ToolRegistry`.

### Recovery & Error Handling
- **`DoomLoopGuard`:** Blocks the 3rd consecutive identical tool call with corrective guidance; further repeats raise `DoomLoopAbort`.
- **Dangling Tool Call Repair:** `repair_dangling_tool_calls()` synthesizes short error tool results for unanswered calls after interrupts or approval pauses.
- **Approval Pause/Resume:** `ToolApprovalRequired` saves completed tool outputs and `call_index` (`_save_approval_continuation`) so `HarnessSession.approve_pending()` / `reject_pending()` resumes mid-batch without repeating executed tools.
- **Streaming Fallback:** If streaming fails or yields empty output, retries once with non-streaming completion.

### Permission & Sandbox Model (`src/superqode/harness/compiler.py`, `src/superqode/harness/sandbox.py`)
- `compile_to_headless_profile()` compiles `ExecutionPolicySpec` (`allow_read`, `allow_write`, `allow_shell`, `allow_network`, `allowed_commands`, `permission_rules`) into `PermissionConfig`. Closed spec gates cannot be reopened by session overlays.
- **Sandbox Clamping (`apply_backend_permissions`):** Supports `local`, `local-os` (macOS Seatbelt / Linux Bubblewrap, no network), `read-only`, `no-shell`, `git-worktree`, `docker` (no network), `podman`, `apple-container`, and remote sandboxes (`e2b`, `daytona`, `modal`, `vercel`, `runloop`, `agentcore`, `langsmith`, `remote`).
- **Shell Guard (`_reject_unsafe_shell`):** Rejects compound operators (`&&`, `||`, `;`, `|`, `>`, `<`, backticks, `$(`) unless `allow_compound_commands: true`.

---

## Apple Silicon & Local Hardware Support

Core, Workbench, and No-Tool route through `LiteLLMGateway` (supporting `ollama`, `lmstudio`, `local-openai`) and also support Apple on-device providers (`apple-foundation`, `swift-mlx`) when tool counts fit the Apple IPC contract (<= 5 tools: `core` with 4 tools fits directly). For small local models, `harness/model_policy.py` auto-selects compact profiles (`ds4-coding`, `laguna-coding`, `gemma4-coding`) with `SystemPromptLevel.MINIMAL` and `parallel_tools=False`. For dedicated on-device Apple Silicon defaults (no shell, no network, 76% context projection), see [Apple Silicon & Local Harnesses](apple-silicon-local.md).

---

## How They Differ from Other Native Harnesses

| Feature | Core | Workbench | No-Tool | RLM | PiPy | SystemOne |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Tools** | 4 (`read/write/edit/bash`) | 17 + web + MCP | 0 | 1 (`python`) | 4 + MCP bridge | Deferred `full` + Jev judge |
| **Approvals & Sandbox** | Full (`balanced` + OS/Docker/Apple Container) | Full (`balanced` + checks) | Denied | Host / Docker / Monty (no prompts) | Pure host + contextual policy | Shadow-by-default + hard policy |
| **Best Use Case** | Lean, low-overhead coding & clean benchmarks | Full daily repository engineering | Pure model-only ablation baseline | Long-horizon recursive code & data analysis | Pi-compatible lossless tree sessions | Bounded decision gating & tool pruning |

---

## No-Tool Harness

`no-tool` (`no_tool_template` in `src/superqode/harness/templates.py`) sets `flavor: no_tool`, `sandbox: none`, `approval_profile: deny`, and `tools: ()`. Use it in HarnessBench or `sq gauge run` to measure raw model reasoning accuracy against tool-augmented harnesses (`core`, `workbench`, `rlm`, `pipy`) on the exact same prompt set.

---

## Optimization & Self-Improvement

Because Core and Workbench run directly on `HarnessSpec` YAML, they are first-class targets for all SuperQode optimizers:
- **GEPA Omni:** `sq harness optimize-omni --spec core.yaml --tasks eval-tasks.yaml --live` (mutates only `editable_surfaces`, never touches `execution_policy`, `checks`, `approvals`, or `sandbox`).
- **Self-Improvement Loop:** `sq harness mine-failures` → `sq harness improve --spec workbench.yaml --tasks eval-tasks.yaml` → `sq harness audit-candidate` → `sq harness promote stage/canary/activate`.

---

## Reproducible Evaluation & Benchmark Commands

```bash
# 1. Headless smoke test
sq -p --harness core --provider openai --model gpt-4o-mini "Summarize this repository in 5 bullets"
sq -p --harness workbench --provider anthropic --model claude-sonnet-4-6 "Fix failing unit tests"
sq -p --harness no-tool --provider openai --model gpt-4o-mini "Explain the time complexity of Timsort"

# 2. Export specs and run HarnessBench head-to-head
sq harness init core --template core -o core.yaml
sq harness init workbench --template workbench -o workbench.yaml
sq harness bench --manifest harnessbench.yaml --output results/core-vs-workbench --live
sq harness bench-verify results/core-vs-workbench

# 3. Emit L2/L3 SuperGauge AgentQualityRecord
sq gauge run --spec core.yaml --tasks eval-tasks.yaml \
  --provider openai --model gpt-4o-mini --repeat 5 --live --sealed \
  --canary tsk_c1 --evaluator-independent --out core-record.yaml
sq gauge gate core-record.yaml --level L2 --require-ship

# 4. Terminal-Bench 2.1 via Harbor over ACP (Workbench)
harbor run -d terminal-bench/terminal-bench-2-1 -a acp \
  --ak registry_entry_path=install/acp-registry/superqode/agent.json \
  --ak auth_policy=disabled \
  --ak permission_mode=allow \
  -m openai/deepseek-ai/DeepSeek-V4.1-Flash \
  --ae SUPERQODE_ACP_SPEC=template:workbench \
  --ae SUPERQODE_ACP_PROVIDER=openai \
  --ae SUPERQODE_ACP_MODEL=deepseek-ai/DeepSeek-V4.1-Flash \
  --ae OPENAI_API_KEY="$OPENAI_API_KEY" -k 1 -n 1 -o jobs/tb21-workbench

# 5. Real-app verification after edits
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML)

```yaml
version: 1
name: core-custom
inherits: core   # or: workbench, benchmark-coding, no-tool
description: Lean four-tool coding harness with local-os sandbox and held-out optimization policy.
flavor: coding

runtime:
  backend: builtin

model_policy:
  primary: anthropic/claude-sonnet-4-6
  profile: core
  config:
    system_level: core        # core | full | minimal | no_tool
    tool_profile: core        # core | coding | full | apple-local | silicon | none
    max_iterations: 0         # 0 = unlimited
    session_history_limit: 20
    parallel_tools: true

execution_policy:
  sandbox: local-os           # local | local-os | docker | podman | apple-container | read-only
  approval_profile: balanced  # balanced | yolo | deny | none
  allow_read: true
  allow_write: true
  allow_shell: true
  allow_network: false

agents:
  - id: coder
    role: implementation
    tools: [read, write, edit, bash]

checks:
  enabled: true
  fail_on_error: false
  timeout_seconds: 300

optimization:
  enabled: true
  require_human_apply: true
  editable_surfaces: [context, workflow, model_policy, agents.tools]
  protected_surfaces: [execution_policy, checks, approvals, sandbox]
  heldout_fraction: 0.3
```

**Supported Providers & Models:** All LiteLLM-backed cloud and local providers (`anthropic`, `openai`, `google`, `openrouter`, `deepseek`, `xai`, `alibaba`/`qwen-intl`/`qwen-cn`, `ollama`, `lmstudio`, `local-openai`), plus `apple-foundation` and `swift-mlx` on macOS.
