# Apple Silicon & Local Harnesses (`apple-local` & `silicon`)

SuperQode ships two purpose-built local coding harnesses - **Apple On-Device (`apple-local`)** and **Silicon Harness (`silicon`)** - engineered for Apple Silicon unified memory, on-device Apple Foundation Models, native Swift MLX, and small quantized local models (`src/superqode/harness/templates.py`, `src/superqode/harness/silicon.py`, `src/superqode/local/`).

---

## Architecture & Execution Loop

```mermaid
flowchart TD
    Spec["apple-local / silicon HarnessSpec<br/>(max_iterations=8, parallel_tools=false, no shell/network)"] --> Runtime["RuntimeHarnessBackend('builtin')<br/>+ Apple IPC Contract Preflight (<=5 tools)"]
    Runtime --> Providers{"Local Provider"}
    Providers --> AFM["apple-foundation<br/>(SuperQodeAppleModel stdio v2, macOS 26+)"]
    Providers --> SMLX["swift-mlx<br/>(SuperQodeSwiftMLX Qwen3, macOS 27+)"]
    Providers --> OAI["Loopback Servers<br/>(Ollama, LM Studio, mlx-lm, llama.cpp, vLLM Metal, exo)"]
    Runtime --> Proj["silicon.project_context()<br/>(Compacts at 76% capacity)"]
    Runtime --> Checks["silicon.run_checks()<br/>(OS Sandbox or Apple Container @sha256)"]
```

### Loop Mechanics (`src/superqode/harness/templates.py`, `src/superqode/harness/backends/runtime.py`)
- Both `apple-local` and `silicon` run on `runtime.backend: builtin` with `core_loop_policy()`, `system_level: minimal`, `max_iterations: 8`, `session_history_limit: 8`, and `parallel_tools: false`.
- **Tool Contracts:** `core-tools-v1` for `apple-local` and `silicon-v1` for `silicon`.
- **Apple Foundation Models (`src/superqode/local/apple.py`, `apple_sessions.py`):**
  - Invokes the bundled native stdio helper `SuperQodeAppleModel` (`SUPERQODE_APPLE_HELPER`) on macOS 26+ with Apple Intelligence enabled (`apple-foundation/system-on-device`).
  - Streams NDJSON v2 events (`metadata`, `text`, `tool_calls`, `error`, `done`; 180s per-line timeout; 512 KiB request cap).
  - The native helper **only proposes tool calls**; validated calls execute on SuperQode's host executor and replay as native transcript entries. Zero file writes happen inside the helper.
  - Session pool keeps up to 2 idle helpers per event loop (30s TTL); errors, cancellations, or tool handoffs terminate the helper cleanly.
- **Native Swift MLX (`src/superqode/local/swift_mlx.py`):**
  - Provider `swift-mlx` (starter `mlx-community/Qwen3-0.6B-4bit`), requiring Apple Silicon (`arm64`), macOS 27+, and `SuperQodeSwiftMLX`.
  - Loads cached Qwen3 safetensors snapshots, verifies weights fit within `70%` of `available_memory_gb`, and reuses weights across requests via the session pool. Context capped at `min(8192, min(32768, max_position_embeddings))`.
- **Runtime Accelerator (`src/superqode/harness/accelerator.py`):** Singleton `Accelerator` handles background `ThreadPoolExecutor(4)` prewarming (`LiteLLMGateway.prewarm()`), tool definition caching, MD5 message caching (`max_cache_size=1000`), and `@lru_cache(32)` system prompt caching to minimize cold-start latency.

### Context & Memory Management
- **Silicon Context Projection (`src/superqode/harness/silicon.py`):**
  - Replaces standard LLM compaction on `silicon-v1`. When `estimate_tokens(messages, framing) >= capacity * 0.76`, collapses prior tool turns into a bounded `Local continuation record` (last 8 tool call summaries, path <= 110 chars, preview <= 140 chars, total <= 1,200 chars, plus previous user request <= 300 chars) while preserving system/developer instructions and the latest user message.
- **Unified Memory & Working-Set Contract (`src/superqode/local/context_contract.py`):**
  - `memory_fit()` computes `weights + kv_cache + buffers + headroom` against **70% of unified memory** on Apple Silicon (`85%` on non-Apple). KV cache bytes/element: `q8_0 = 1.125 B`, `q4_0 = 0.625 B`, default `2.0 B`. Ratings: `Fits` (<= 90% budget), `Tight` (<= 100%), `Too large` (> 100%). MoE models count total resident weights.
  - `choose_contract()` halves context down to a `4096` floor until `rating == "Fits"` and persists per-model atomic JSON contracts under `~/.superqode/local-context/<sha256>.json`.
  - `guard_request()` drops only complete oldest user turns (never partial tool chains) when requests exceed budget.
  - **Apple Foundation Models:** Default 4,096-token context (up to OS-reported limit; macOS 26.4+ checks native `sdk_prompt_tokens`), output cap `min(max_tokens or 512, 2048)`, refuses oversized history instead of silently truncating.

### Tool Discovery & Exact Toolset
- **`apple-local` (3 tools):** `read`, `write`, `edit`.
- **`silicon` (4 tools default):** `read`, `search`, `edit`, `write`.
  - `SiliconSearch` (`search`, `src/superqode/tools/silicon.py`): wraps `GrepTool` with `MAX_RESULTS = 20` and `1,800`-byte UTF-8 preview truncation. When `runtime.config.silicon_mcp` is configured, supports `scope: "repo" | "mcp"` to discover top 3 allowlisted MCP tools.
  - `SiliconExecute` (`execute`, opt-in): invokes one allowlisted `server/tool` with explicit `Permission.ALLOW`, 25s timeout, and 1,800-byte preview.
  - `SiliconCodeExecute` (opt-in via `runtime.config.silicon_mcp_code: true`): Monty-sandboxed Python snippet (`maxLength: 3000`, `deadline_seconds: 10`, `MAX_CALLS: 1`).
- **Apple IPC Preflight (`src/superqode/local/apple_contract.py`):** Enforces <= 5 distinct tools, JSON Schema depth <= 8, <= 32 object properties, no `$ref`/unions/`additionalProperties: true`, text-only, temperature clamped `0.0..1.0`, and strict separation of tool calling vs `json_schema` output.

### Permission, Sandbox & Host Verification Model
- **Zero Shell / Zero Network by Default:** Both `apple-local` and `silicon` set `allow_read: true`, `allow_write: true`, **`allow_shell: false`**, **`allow_network: false`**, `approval_profile: balanced`.
- **Isolated Helper Environment:** `SuperQodeAppleModel` inherits only `PATH`, `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, and `__CF_USER_TEXT_ENCODING` - zero API keys.
- **Host Verification Checks (`silicon.run_checks()`):** Runs `checks.custom_steps` strictly outside the model's tool loop, either in the local OS sandbox (`MODE_WORKSPACE_WRITE`, `allow_network=False`, stripped env, `SIGKILL` process-group timeout) or inside **Apple Container** (`src/superqode/sandbox/apple_container.py`: macOS 26+ `container` CLI, OCI image pinned by `@sha256:<64 hex>`, `O_NOFOLLOW` file staging, `--rm --network none --no-dns --read-only --tmpfs /tmp --cpus 1 --memory 512M`).
- **Loopback Enforcement (`src/superqode/local/runtimes.py`):** Restricts external local servers to `127.0.0.1` / `localhost` / `[::1]` with no redirects or embedded credentials.

---

## Apple Silicon Hardware Matrix & Local Engines

`src/superqode/local/hardware.py` detects chip generation (`M1`-`M5+`), unified memory tiers (`apple_16`, `apple_32`, `apple_48`, `apple_64`, `apple_128`), macOS version, and `neural_accelerators` (**M5+ on macOS 26.2+**).

| Local Engine / Runtime | Default Endpoint | Key Capabilities |
| :--- | :--- | :--- |
| **Apple Foundation Models** | Native stdio (`SuperQodeAppleModel`) | Zero-download macOS 26+ on-device model (`apple-foundation/system-on-device`). |
| **Swift MLX** | Native stdio (`SuperQodeSwiftMLX`) | macOS 27+ Apple Silicon Qwen3 safetensors with 70% memory validation. |
| **Ollama** | `http://127.0.0.1:11434/v1` | Supports MLX runtime on Ollama 0.19+ with >32 GB Apple Silicon unified memory. |
| **Official MLX (`mlx-lm`)** | `http://127.0.0.1:8080/v1` | Managed via `sq local serve mlx --model <hf-id>`. |
| **LM Studio / llama.cpp** | `:1234/v1` / `:8081/v1` | Local GGUF and MLX serving with loopback verification. |
| **vLLM Metal / oMLX** | `http://127.0.0.1:8000/v1` | High-throughput local Metal serving. |
| **exo Cluster** | `http://127.0.0.1:52415/v1` | Distributed Apple Silicon cluster discovery (`GET /state`, `POST /place_instance`, `Send to…` handoffs). |

**Starter Memory Footprints (`src/superqode/local/data/stack_matrix.yaml`):** `qwen3.5:4b` (4.0 GB), `qwen3.5:9b` (7.6 GB), `devstral-small-2:24b` (15.0 GB), `qwen3.6:27b` (19.0 GB), `qwen3.6:35b` (23.0 GB), `qwen3-coder-next:q4_K_M` (52.0 GB).

---

## Optimization & Evaluation Commands

For offline enforcement, [prepare and select the Airplane Mode harness](../advanced/airplane-mode.md). The diagnostic below only reports readiness.

```bash
# 1. Inspect hardware, local runtimes, and memory fit
sq local doctor
sq local packs
sq local airplane doctor   # Inspect offline readiness

# 2. Run apple-local or silicon headlessly
sq -p --harness apple-local "Fix the off-by-one bug in parser.py"
sq -p --harness silicon --provider ollama --model qwen3.5:9b "Add unit tests for date parsing"

# 3. Local smoke, eval, benchmark, and optimization workflow
sq local smoke --engine ollama --model qwen3.5:9b
sq harness init silicon --template silicon -o silicon.yaml
sq harness optimize-omni --spec silicon.yaml --tasks eval-tasks.yaml --provider ollama --model qwen3.5:9b --live

# 4. SuperGauge L2 AgentQualityRecord + Real-App Verification
sq gauge run --spec silicon.yaml --tasks eval-tasks.yaml \
  --provider ollama --model qwen3.5:9b --repeat 3 --live --sealed \
  --canary tsk_c1 --evaluator-independent --out silicon-record.yaml
sq gauge gate silicon-record.yaml --level L2 --require-ship
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML)

```yaml
version: 1
name: silicon-verified
inherits: silicon
description: Local Apple Silicon harness with bounded search, 76% context projection, and Apple Container checks.
flavor: coding

runtime:
  backend: builtin
  config:
    silicon_mcp: {}           # Optional allowlist: {server_name: [tool_a, tool_b]}
    silicon_mcp_code: false   # Set true to enable Monty SiliconCodeExecute

model_policy:
  primary: apple-foundation/system-on-device  # or ollama/qwen3.5:9b, swift-mlx/mlx-community/Qwen3-0.6B-4bit
  profile: silicon
  config:
    system_level: minimal
    tool_profile: silicon
    max_iterations: 8
    session_history_limit: 8
    parallel_tools: false

execution_policy:
  sandbox: local
  approval_profile: balanced
  allow_read: true
  allow_write: true
  allow_shell: false
  allow_network: false

agents:
  - id: coder
    role: focused development
    tools: [read, search, edit, write]

checks:
  enabled: true
  fail_on_error: true
  timeout_seconds: 120
  custom_steps:
    - name: pytest-isolated
      command: pytest -q
      enabled: true
      timeout: 120
      # Optional macOS 26+ Apple Container verification:
      # apple_container:
      #   image: python@sha256:<64-hex-digest>
      #   files: [src/, tests/, pyproject.toml]
```
