# Pydantic Coder & PydanticAI Backend

SuperQode provides **two distinct Pydantic-powered harness paths**, both grounded in `pydantic-ai`:

1. **Pydantic Coder (`src/superqode/pydantic_coder/`):** A standalone, isolated Python 3.13 **ACP connector** wrapping `pydantic-ai-harness[coder,acp]` with read-only defaults and explicit ACP approvals.
2. **PydanticAI Harness Backend (`src/superqode/harness/backends/pydanticai.py`, `src/superqode/runtime/pydanticai.py`):** A native `HarnessSpec` runtime (`runtime.backend: pydanticai`) that runs `pydantic_ai.Agent` over SuperQode's `ToolRegistry` with `DeferredToolRequests` approvals, `FallbackModel` chains, optional Prefect/DBOS durable execution, and Logfire tracing.

---

## Architecture & Execution Loop

```mermaid
flowchart LR
    subgraph ACP["1. Pydantic Coder (ACP Connector)"]
        Launcher["superqode-pydantic-coder<br/>(os.execve, whitelisted env)"] --> Worker["Isolated Python 3.13 Venv<br/>pydantic-ai-harness==0.75.0"]
        Worker --> Agent1["pydantic_ai.Agent<br/>Coder(sub_agents=False)<br/>Permissions(mode='read-only')"]
        Agent1 --> Store["FileSessionStore<br/>(project-scoped, 32 MB cap)"]
    end

    subgraph Backend["2. PydanticAI Harness Backend"]
        Spec["HarnessSpec<br/>(runtime.backend: pydanticai)"] --> RT["PydanticAIRuntime<br/>(Agent + FallbackModel)"]
        RT --> Bridge["SuperQodePydanticAIToolset<br/>(Bridges ToolRegistry + Permission.ASK)"]
        RT --> Durable["Optional PrefectAgent / DBOSAgent<br/>+ Optional Logfire Tracing"]
    end
```

### 1. Pydantic Coder (ACP Connector — `src/superqode/pydantic_coder/`)
- **Isolated Runtime:** Managed in `~/.superqode/runtimes/pydantic-coder/` with pinned versions (`pydantic-ai-harness[coder,acp]==0.75.0`, `pydantic-ai-slim[openai,anthropic,google,mcp]==2.75.0`, `agent-client-protocol==0.11.1`) verified by `worker.py --check` and recorded in `superqode-pydantic-coder.json`.
- **Launcher & Loop:** `launcher.py` (`superqode-pydantic-coder`) uses `os.execve` with a whitelisted environment (`BASE_VARIABLES` + OpenAI/Anthropic/Google keys + `SUPERQODE_PYDANTIC_CODER_MODEL`). `worker.py` runs `run_acp_stdio_sync()` with `Coder(sub_agents=False)`, `Permissions(mode="read-only")`, and `UsageLimits(request_limit=40, tool_calls_limit=80)`.
- **Context & Memory:** `FileSessionStore` persists project-scoped sessions under `sessions/<sha256(project_path)>/<sha256(session_id)>.json` with atomic temp-file writes, `0o700` directory permissions, and a hard **32 MB** per-session storage cap.
- **Toolset & MCP:** Uses `pydantic_ai_harness.Coder` + `LocalWorkspaceBackend(project)`. Client-supplied ACP MCP servers (`StdioTransport`, `StreamableHttpTransport`, `SSETransport`) are attached as `MCPToolset(...).prefixed(f"mcp_{index}").approval_required()`.
- **Permissions & Security:** Starts in `read-only` mode; file writes, shell commands, and all MCP calls require explicit ACP approval. Enforces single-project binding (`Path(session.cwd).resolve() != project` raises `ValueError`). Approved commands execute as the host user (no OS sandbox).

### 2. PydanticAI Harness Backend (`runtime.backend: pydanticai`)
- **Capabilities (`src/superqode/harness/backends/pydanticai.py`):** `supports_coding=True`, `supports_no_tool=True`, `supports_streaming=True`, `supports_approvals=True`, `supports_sandbox=False`, `supports_shell=True`, `supports_mcp=True`, `supports_typed_output=True`, `supports_workflow_children=True`, `event_detail="rich"`.
- **Execution & Streaming (`src/superqode/runtime/pydanticai.py`):** Constructs `pydantic_ai.Agent(..., output_type=[str, DeferredToolRequests])` bounded by `UsageLimits(request_limit=config.max_iterations)`. `run_harness_events()` streams `agent.run_stream_events()` into normalized SuperQode `HarnessEvent`s (`model_request`, `model_delta`, `tool_call`, `tool_result`, `model_result`, `approval_required`, `runtime_error`).
- **Toolset Bridge (`src/superqode/runtime/tool_bridge_pydanticai.py`):** `SuperQodePydanticAIToolset(AbstractToolset)` exposes SuperQode's `ToolRegistry` with raw JSON Schema parameters directly to `pydantic_ai`. Native MCP toolsets load via `runtime.config.pydanticai.mcp_config_path`.
- **Approval Pause/Resume & Fallbacks:**
  - `Permission.DENY` returns an error `ToolResult`; `Permission.ASK` raises `ApprovalRequired`, pausing into `DeferredToolRequests` + `_pending_messages`, resumed via `approve_and_resume()` / `reject_and_resume()` (`DeferredToolResults` / `ToolDenied`).
  - `model_policy.fallbacks` compiles into `pydantic_ai.models.fallback.FallbackModel`.
- **Durable Execution & Observability:**
  - `runtime.config.pydanticai.durable`: `"prefect"` (`PrefectAgent`) or `"dbos"` (`DBOSAgent`).
  - `observability.traces: true` or `runtime.config.pydanticai.logfire`: enables Logfire tracing (`send_to_logfire`, `service_name`, `environment`).

---

## Apple Silicon & Local Hardware Support

- **PydanticAI Backend (`runtime.backend: pydanticai`):** Local providers (`ollama` and any OpenAI-compatible Apple Silicon server via `local_endpoint(provider)`) route through `OpenAIChatModel` + `OpenAIProvider(base_url=endpoint, api_key="superqode-local")`.
- **Pydantic Coder (ACP):** Runs on macOS/Linux in an isolated Python 3.13 venv; targets `openai:`, `anthropic:`, and `google:` models.

---

## How Pydantic Coder / PydanticAI Differs from Other Native Harnesses

- **vs. Core / Workbench (`builtin`):** Uses `pydantic_ai.Agent` as the execution engine, unlocking PydanticAI's `DeferredToolRequests`, `FallbackModel`, Prefect/DBOS durable execution wrappers, and Logfire instrumentation.
- **vs. PiPy / CodeGem / RLM:** Enforces strict approval gating (`Permissions(mode="read-only")` in Pydantic Coder; `Permission.ASK` pause/resume in `pydanticai` backend) rather than pure host permissions.

---

## Optimization & Evaluation Commands

```bash
# 1. Setup, verify, and run Pydantic Coder (ACP)
sq pydantic-coder setup
sq pydantic-coder doctor
sq pydantic-coder chat --project-dir . --model openai:gpt-4.1

# 2. Run a PydanticAI HarnessSpec headlessly and benchmark against Core
sq harness eval --spec pydanticai-harness.yaml --variant core.yaml --tasks eval-tasks.yaml --live
sq harness bench --manifest harnessbench.yaml --output results/pydanticai-vs-core --live
sq harness bench-verify results/pydanticai-vs-core

# 3. Optimize a PydanticAI HarnessSpec with GEPA Omni
sq harness optimize-omni --spec pydanticai-harness.yaml --tasks eval-tasks.yaml --live

# 4. Emit SuperGauge L2 AgentQualityRecord + Real-App Verification
sq gauge run --spec pydanticai-harness.yaml --tasks eval-tasks.yaml \
  --repeat 3 --live --sealed --canary tsk_c1 --evaluator-independent --out pydanticai-record.yaml
sq gauge gate pydanticai-record.yaml --level L2 --require-ship
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML for `pydanticai` Backend)

```yaml
version: 1
name: pydanticai-coding
description: PydanticAI native harness backend with FallbackModel, approvals, and optional Prefect/DBOS durability.
flavor: coding

runtime:
  backend: pydanticai
  config:
    pydanticai:
      # durable: prefect          # optional: prefect | dbos
      # mcp_config_path: .mcp.json
      logfire:
        send_to_logfire: if-token-present
        service_name: superqode-pydanticai

model_policy:
  primary: openai/gpt-4.1
  fallbacks:
    - anthropic/claude-sonnet-4-6
  config:
    max_iterations: 40

execution_policy:
  sandbox: local
  approval_profile: balanced
  allow_read: true
  allow_write: true
  allow_shell: true
  allow_network: false

agents:
  - id: coder
    role: implementation
    tools: [read, write, edit, bash]

observability:
  events: true
  traces: false
```

**Supported Providers & Models:**
- **Pydantic Coder (ACP):** `openai:`, `anthropic:`, `google:` (default `openai:gpt-4.1`).
- **PydanticAI Backend:** `openai`, `anthropic`, `google`/`gemini`, `groq`, `mistral`, `cohere`, `bedrock`, `ollama`, `huggingface`, plus any local OpenAI-compatible endpoint.
