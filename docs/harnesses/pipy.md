# PiPy Harness

**PiPy** (`pipy`, aliases `pi`, `pi-python`) is SuperQode's Pi-inspired native Python coding harness (`src/superqode/pipy/`, `src/superqode/harness/pipy_*.py`). It provides a clean, standalone agent loop with lossless append-only session trees (`pi-jsonl-v3`), mid-run steering, shared MCP discovery and `mcp_code_mode`, optional Pydantic Monty program composition, and deterministic WorkOrder replay recovery.

---

## Architecture & Execution Loop

```mermaid
flowchart TD
    Host["SuperQode HarnessKernel / CLI / TUI"] --> Adapter["PiPyHarnessProtocolAdapter<br/>(Harness Protocol v1)"]
    Adapter --> Session["PiPyCodingSession<br/>(pi-jsonl-v3 Tree + Resources)"]
    Session --> Harness["AgentHarness<br/>(idle | turn | compaction | branch_summary)"]
    Harness --> Loop["pipy/loop.py (_run_loop)<br/>Streaming + Steering + Follow-up"]
    Loop --> Gov["guard_pipy_tools()<br/>(Contextual Policy Governance)"]
    Gov --> Tools["Native Tools (read/bash/edit/write)<br/>+ PiPyMCPTools + Optional Monty python_program"]
```

### Layering & Loop Mechanics (`src/superqode/pipy/loop.py`, `src/superqode/pipy/harness.py`)
- **Clean Separation:** `superqode.app` → `superqode.harness` → `superqode.pipy` → `superqode.pipy.ai`. The standalone `superqode.pipy` package does not import Textual, approval managers, or the workbench tool registry.
- **Inner Loop (`_run_loop`):** Runs while `has_more_tool_calls or pending`. Polls `get_steering_messages()` mid-run so users or controllers can steer an active execution without aborting, and polls `get_follow_up_messages()` once the inner loop settles.
- **Stateful Session Brain (`AgentHarness`):** Rebuilds each turn's `TurnState` directly from the append-only session tree; manages phases (`idle`, `turn`, `compaction`, `branch_summary`), `steer()`, `follow_up()`, `compact()`, `navigate_tree()`, `abort()`, and `max_turns` (`0` = unbounded).
- **Parallel vs. Sequential Tool Execution:** Defaults to `tool_execution: "parallel"`. `_execute_tool_calls` prepares/validates calls sequentially (so `before_tool_call` hooks see assistant order), runs parallel-safe tools concurrently via `asyncio.gather()`, and appends `ToolResultMessage` in original assistant order. Falls back to sequential if `tool_execution == "sequential"` or any called tool sets `execution_mode == "sequential"` (e.g., MCP tools or active recovery mode).
- **Truncation Guard:** If `message.stop_reason == "length"`, `_fail_tool_calls_from_truncated_message` fails all tool calls in that turn without executing them.
- **Prompt Construction (`src/superqode/pipy/system_prompt.py`):** Assembles preamble, visible tool snippets, deduplicated guidelines (`BASH_EXPLORATION_GUIDELINE` when `bash` is active without `grep`/`find`/`ls`), `AGENTS.override.md` > `AGENTS.md` / `CLAUDE.md`, `.pi/skills/**/SKILL.md`, `.pi/prompts/*.md`, `SYSTEM.md`, `APPEND_SYSTEM.md`, and working directory.

### Context & Memory Management
- **Lossless Tree Sessions (`pi-jsonl-v3`, `src/superqode/pipy/session/jsonl.py`):**
  - Append-only JSONL under `~/.superqode/pipy/sessions/--<cwd>--/<timestamp>_<id>.jsonl` (`SESSION_FORMAT_VERSION = 3`).
  - Records typed entries (`MessageEntry`, `ThinkingLevelChangeEntry`, `ModelChangeEntry`, `ActiveToolsChangeEntry`, `ContextEditEntry`, `UsageEntry`, `CompactionEntry`, `BranchSummaryEntry`, `CustomEntry`, `LabelEntry`, `LeafEntry`).
  - Indexed via `superqode-index.json` for **`exact-resume`** continuity.
- **Lossless Compaction (`src/superqode/pipy/compaction.py`):**
  - `CompactionSettings(enabled=True, reserve_tokens=16384, keep_recent_tokens=20000)`.
  - Triggers when `context_tokens > min(context_window - reserve_tokens, 200_000)` (`SUPERQODE_COMPACT_AT_TOKENS`). Appends a `CompactionEntry` rather than deleting history.
- **Hosted Context Policy (`src/superqode/harness/pipy_context.py`):**
  - `PiPyContextHost` hooks `context`, `system_prompt`, and `tool_result` with configurable `mode: off | shadow | enforce`, `selector: rules | jev`, `conditional_instructions: true` (`sq:when` blocks), and `read_context_chunk` backed by `~/.superqode/context/artifacts.sqlite3`.

### Tool Discovery & Toolset
- **Native Coding Tools (`src/superqode/pipy/tools/registry.py`):**
  - Default `CODING_TOOL_NAMES`: `("read", "bash", "edit", "write")`.
  - Full native set: `("read", "bash", "edit", "write", "grep", "find", "ls")`.
  - Read-only set: `("read", "grep", "find", "ls")`.
  - Supports Pydantic-validated custom tools via `create_typed_tool`.
- **Shared MCP Bridge (`src/superqode/harness/pipy_mcp.py`):**
  - Connects configured MCP servers in the background and exposes 3 sequential tools:
    1. `mcp_search` — deferred schema discovery (`superqode.tools.discovery.retrieve`).
    2. `mcp_call` — schema-validated execution of MCP tools, resources (including typed `ImageContent`), and prompts.
    3. `mcp_code_mode` — short Python scripts inside a `pydantic-monty` sandbox calling `mcp_search` and `mcp_call`.
- **Optional Monty Program Composition (`src/superqode/harness/pipy_program.py`):**
  - Enabled via `runtime.config.monty.enabled: true`. Exposes `python_program` composing read-only native tools and up to 32 explicit `read_only: true` MCP tools with `tool_call`, `tool_parallel` (1–8 calls), `tool_search`, and `store`/`load` persisted in `CustomEntry` (`16 KB`/value, `32 KB` total).

### Recovery & Error Handling
- **WorkOrder Recovery (`src/superqode/harness/pipy_recovery.py`):**
  - Opt-in via `runtime.config.recovery.enabled: true`.
  - Records `pipy.run.start` and `pipy.model/<index>` with workspace fingerprints, forces sequential tool execution during recovery, rewinds the session leaf on retry, and replays committed `AssistantMessage` completions with original tool-call IDs.
  - Marks incomplete streams as uncertain and raises `PiPyRecoveryRequired` (`stopped_reason="recovery_required"`). Enforces WorkOrder `max_cost_usd` and `max_tokens` budgets.
- **Cancellation:** `AbortController` / `AbortSignal` (`src/superqode/pipy/signals.py`) wired through `PiPyHarnessProtocolAdapter.cancel()`.

### Permission & Sandbox Model
- **Pure Host Permissions (`src/superqode/pipy/permissions.py`):** `PURE_PI_PERMISSIONS` runs tools with host process permissions (`supports_approvals=False`, `supports_sandbox=False`), matching `pi`.
- **Hosted Contextual Governance (`src/superqode/harness/pipy_governance.py`):** `guard_pipy_tools()` wraps every `AgentTool` in `_GovernedAgentTool`, blocking model-supplied secret headers (`block_model_credentials`) and evaluating active contextual policies on both `tool_call` and `tool_result` before recovery commits outputs.

---

## Apple Silicon & Local Hardware Support

`GatewayStream` (`src/superqode/pipy/ai/gateway.py`) bridges SuperQode's LiteLLM gateway to PiPy's event stream, supporting local Ollama, LM Studio, llama.cpp, and OpenAI-compatible Apple Silicon servers as well as all cloud providers.

---

## How PiPy Differs from Other Native Harnesses

- **vs. Core:** Both expose 4 core tools (`read`, `bash`, `edit`, `write`), but PiPy uses lossless `pi-jsonl-v3` tree sessions with `exact-resume`, branch navigation (`/tree`, `/fork`), mid-run steering, MCP `mcp_code_mode`, and pure host permissions (no approval prompts).
- **vs. CodeGem:** CodeGem builds on `PiPyCodingSession` but specializes exclusively for Gemini/Gemma with 6 tools (`+search`, `+python`), verbatim Gemini `thoughtSignature` history, and local EmbeddingGemma retrieval.
- **vs. RLM:** PiPy uses direct file/shell tools rather than a persistent Python kernel and recursive child agent trees.

---

## Optimization & Evaluation

```bash
# 1. Headless smoke test (requires explicit pure-permissions opt-in)
SUPERQODE_PURE_PERMISSIONS_HEADLESS=1 sq -p --harness pipy \
  --provider anthropic --model claude-sonnet-4-6 \
  "Summarize this repository in 5 bullets"

# 2. Export spec and run HarnessBench against Core
sq harness init pipy --template pipy -o pipy.yaml
sq harness init core --template core -o core.yaml
sq harness bench --manifest harnessbench.yaml --output results/pipy-vs-core --live
sq harness bench-verify results/pipy-vs-core

# 3. Optimize PiPy harness spec or skills with GEPA Omni
sq harness optimize-omni --spec pipy.yaml --tasks eval-tasks.yaml --live

# 4. Emit SuperGauge L2 AgentQualityRecord + Real-App Verification
sq gauge run --spec pipy.yaml --tasks eval-tasks.yaml \
  --repeat 5 --live --sealed --canary tsk_c1 --evaluator-independent --out pipy-record.yaml
sq gauge gate pipy-record.yaml --level L2 --require-ship
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML)

```yaml
version: 1
name: pipy-custom
inherits: pipy
description: PiPy harness with contextual policy, Monty read-only program composition, and recovery.
flavor: coding

runtime:
  backend: pipy
  config:
    context:
      mode: shadow                # off | shadow | enforce
      selector: rules             # rules | jev
      conditional_instructions: true
    monty:
      enabled: true
      mcp_tools: []               # Up to 32 read_only: true MCP tool entries
    recovery:
      enabled: true

model_policy:
  primary: openai/gpt-4o-mini
  profile: pipy
  config:
    system_level: core
    tool_profile: core
    parallel_tools: true

execution_policy:
  sandbox: none
  approval_profile: none
  allow_read: true
  allow_write: true
  allow_shell: true
  allow_network: true

agents:
  - id: pipy
    role: implementation
    tools: [read, bash, edit, write]
```

**Supported Providers & Models:** All providers supported by SuperQode's LiteLLM gateway (`anthropic`, `openai`, `google`, `deepseek`, `openrouter`, `xai`, `alibaba`, `ollama`, `lmstudio`, `local-openai`), including multimodal image inputs.
