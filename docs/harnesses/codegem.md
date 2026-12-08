# CodeGem Harness

**CodeGem** (`codegem`, alias `code-gem`) is SuperQode's minimal six-tool native Python coding harness engineered exclusively for **Google Gemini (3/4)** and **local/hosted Gemma (3/4)** model families (`src/superqode/codegem/`, `src/superqode/harness/codegem_adapter.py`, `src/superqode/harness/backends/codegem.py`).

---

## Architecture & Execution Loop

```mermaid
flowchart TD
    Host["SuperQode CLI / TUI / HarnessKernel"] --> Adapter["CodeGemHarnessProtocolAdapter<br/>(Subclasses PiPyHarnessProtocolAdapter)"]
    Adapter --> Session["PiPyCodingSession<br/>(codegem-jsonl-v1, max_turns=64)"]
    Session --> Stream["CodeGemStream<br/>(HTTP/2 SSE Gemini API | Local NDJSON/SSE)"]
    Stream --> Rec["Reconcile & Order Tool Calls<br/>(thoughtSignature preserved verbatim)"]
    Rec --> Tools["6 Fixed Tools:<br/>read, search (parallel) | write, edit, python, bash (sequential)"]
    Tools --> Emb["Optional Local EmbeddingGemma<br/>(Matryoshka SQLite Index, MPS/CUDA/CPU)"]
```

### Loop Mechanics (`src/superqode/harness/codegem_adapter.py`, `src/superqode/codegem/provider.py`)
- **PiPy Core Substrate:** `CodeGemHarnessProtocolAdapter` subclasses `PiPyHarnessProtocolAdapter` and drives `PiPyCodingSession` / `AgentHarness` with `CodeGemStream`, `build_prompt()` (`src/superqode/codegem/prompt.py`), and `create_tools()` (`src/superqode/codegem/tools.py`). Default `max_turns: 64`.
- **Wire Protocols:**
  - **Gemini API:** Streams via `streamGenerateContent?alt=sse` over a persistent `httpx.AsyncClient` with HTTP/2 when `h2` is installed (`stream: false` uses `generateContent`). Tool calls execute strictly after the complete model turn finishes.
  - **Local Gemma:** Streams via `local_response()` supporting Ollama native `/api/chat` NDJSON and OpenAI-compatible SSE (`/v1/chat/completions`) with JSON fallback.
- **Tool Modes (`tool_mode: auto | native | json`):** Gemma 4 uses native tool calls and system role; Gemma 3 sets `system_role=False` (folding system instructions into the first user turn) and structured JSON tool mode (`_TOOL_RESPONSE_SCHEMA`).
- **Prompt Construction:** Combines `SYSTEM_PROMPT`, working directory, and ancestor-to-cwd `AGENTS.md` and `GEMINI.md` files (strict 32,768-byte cap per file).

### Context & Memory Management
- **Exact-Resume Signed History (`codegem-jsonl-v1`):**
  - Sessions persist under `.superqode/codegem/sessions/` (overridable via `runtime.config.session_root`) and support **`exact-resume`**.
  - `gemini_contents()` preserves `AssistantMessage.provider_content` verbatim - including part order, `functionCall` IDs, and Gemini **`thoughtSignature`** blocks - across disk resume.
  - Switching models mid-session raises `ValueError("Start a new CodeGem session when changing the model")` so signed history is never corrupted.
- **Family-Aware Compaction:**
  - Gemini 4: `reserve_tokens = 65,536`, `keep_recent_tokens = 32,768`.
  - Other Gemini: `reserve_tokens = 32,768`, `keep_recent_tokens = 8,192`.
  - Local Gemma: `reserve_tokens = 8,192`, `keep_recent_tokens = 8,192` (clamped to `context_window // 4`).
- **Automatic Local Context Discovery:** `discover_server_context()` queries `GET /v1/models` (`max_model_len`) for `vllm` and `GET /props` (`n_ctx`) for `llamacpp` when `context_window` is unset; otherwise local Gemma defaults to `min(context_window or 32768, 32768)`.

### Exact Six-Tool Surface & Local EmbeddingGemma Retrieval
- **`TOOL_NAMES = ("read", "write", "edit", "search", "python", "bash")` (`src/superqode/codegem/tools.py`):**
  - `read` and `search` run `"parallel"`; `write`, `edit`, `python`, and `bash` run `"sequential"`.
  - **No MCP:** `CodeGemHarnessProtocolAdapter` explicitly rejects `mcp` / `mcp_servers` to keep the tool surface minimal and predictable.
  - `python` runs `[sys.executable, "-u", "-c", code]`; `bash` runs `[bash, "--noprofile", "--norc", "-c", command]`. Default process timeout `60s` (max `300s`), `16,000`-byte inline output cap (spills full output to `codegem-output-*.txt`), and process-group kill (`os.killpg`) on timeout/abort.
- **Local EmbeddingGemma Semantic Search (`src/superqode/codegem/retrieval.py`):**
  - Enabled on `search(semantic=True)`. `EmbeddingClient` enforces `"embeddinggemma" in model.lower()`, loopback-only `base_url` (`localhost`, `127.0.0.1`, `::1`), and Matryoshka dimensions `{128, 256, 512, 768}` (default `256`).
  - Backends: `sentence-transformers` (default `google/embeddinggemma-2`, auto-selects `cuda` → `mps` → `cpu`), `ollama` (`/api/embed`, default `embeddinggemma-2`), or `openai` (`/v1/embeddings`).
  - `CodeGemIndex` indexes Git-tracked files (`git ls-files`), chunking Python by AST functions (else 40-line windows / 32-line stride, 10,000-chunk cap) into `.superqode/codegem/search.sqlite3`.

### Recovery & Error Handling
- **HTTP Retries & Backoff:** Retries `{429, 500, 502, 503, 504}` and `httpx.TransportError` up to `max_attempts: 4` with jittered exponential backoff (`1s..60s`), honoring `google.rpc.RetryInfo.retryDelay` and `Retry-After`.
- **Continuation Hops & Stream Resume:** Follows Gemini continuation tokens up to `max_continuation_hops: 64` (doubling `max_output_tokens` up to `131,072` for Gemini 4) and resumes dropped SSE streams from the last checkpoint up to `max_stream_resumes: 8`. Retries once on malformed function calls or empty responses.
- **Request Cost Reservation:** Opt-in `GeminiRequestBudget` (`src/superqode/codegem/request_budget.py`) reserves worst-case USD before HTTP dispatch for non-streaming experiments.
- **Cancellation:** `AbortSignal` polled every 50ms across network requests and subprocesses.

### Permission & Sandbox Model
- **Strict Host-Only Contract (`src/superqode/harness/backends/codegem.py`):** Runs with host process permissions (`sandbox: none`, `approval_profile: none`). Rejects specs requesting unsupported sandbox/approval profiles, enforces coarse `allow_read`/`allow_write`/`allow_shell` flags via `PermissionError`, and wraps all 6 tools with `guard_pipy_tools` for active contextual policy governance.

---

## Apple Silicon & Local Hardware Support

- **Local Runtimes:** Native support for `ollama` (`:11434`, sends `num_ctx`, `think`, and tool images), `lmstudio` (`:1234/v1`), `llamacpp` (`:8080/v1`), and `vllm` (`:8000/v1`, sends `chat_template_kwargs.enable_thinking`).
- **Apple Silicon / Metal (MPS):** EmbeddingGemma `sentence-transformers` auto-detects `torch.backends.mps.is_available()` (`device: auto | mps | cuda | cpu`) with macOS Textual-safe `tqdm` handling. Supports `gemma4:12b-mlx` on Ollama for Apple Silicon.
- **Pinned SHA-256 GGUF Downloader (`superqode-codegem-download`):** Downloads verified GGUF weights (`google/gemma-4-26B-A4B-it-qat-q4_0-gguf`, ~14.4 GB; `ggml-org/embeddinggemma-2-GGUF` BF16; `ggml-org/embeddinggemma-300M-GGUF` Q8_0) and generates an Ollama `Modelfile` with `PARAMETER num_ctx 32768`.

---

## How CodeGem Differs from Other Native Harnesses

- **vs. PiPy:** CodeGem shares `PiPyCodingSession` but specializes exclusively for Gemini/Gemma - preserving verbatim Gemini `thoughtSignature` wire history, adding `search` (with EmbeddingGemma) and `python`, and handling Gemini continuation hops and Gemma 3/4 tool dialects.
- **vs. Core / Workbench:** No MCP or approval prompts; optimized for maximum Gemini/Gemma wire fidelity and zero prompt bloat.
- **vs. Apple-Local / Silicon:** CodeGem includes `python` and `bash` host tools and targets larger local Gemma 4 models (e.g., 12B-26B) or hosted Gemini 3/4, whereas `apple-local`/`silicon` prohibit shell/network for tiny on-device models.

---

## Optimization & Evaluation Commands

```bash
# 1. Run CodeGem with local Gemma 4 (Ollama) or hosted Gemini
sq harness run codegem "Fix the failing parser tests" \
  --provider ollama --model gemma4:12b --working-dir .

sq harness run codegem "Refactor authentication middleware" \
  --provider google --model gemini-4-argon --working-dir .

# 2. Export spec and benchmark CodeGem vs Core in HarnessBench
sq harness init codegem --template codegem -o codegem.yaml
sq harness init core --template core -o core.yaml
sq harness bench --manifest harnessbench.yaml --output results/codegem-vs-core --live
sq harness bench-verify results/codegem-vs-core

# 3. Optimize CodeGem prompts/context policy with GEPA Omni
sq harness optimize-omni --spec codegem.yaml --tasks eval-tasks.yaml \
  --provider google --model gemini-4-argon --live

# 4. SuperGauge L2 AgentQualityRecord + Real-App Verification
sq gauge run --spec codegem.yaml --tasks eval-tasks.yaml \
  --provider google --model gemini-4-argon --repeat 3 --live --sealed \
  --canary tsk_c1 --evaluator-independent --out codegem-record.yaml
sq gauge gate codegem-record.yaml --level L2 --require-ship
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML)

```yaml
version: 1
name: codegem-custom
inherits: codegem
description: Six-tool Gemini/Gemma harness with local EmbeddingGemma semantic search.
flavor: coding

runtime:
  backend: codegem
  config:
    max_turns: 64
    tool_mode: auto             # auto | native | json
    stream: true
    max_attempts: 4
    max_continuation_hops: 64
    max_stream_resumes: 8
    embedding:
      provider: ollama          # sentence-transformers | ollama | openai
      model: embeddinggemma-2
      base_url: http://localhost:11434
      dimensions: 256           # 128 | 256 | 512 | 768

model_policy:
  primary: google/gemini-4-argon   # or ollama/gemma4:12b, lmstudio/..., llamacpp/..., vllm/...
  profile: codegem
  reasoning: medium                # low | medium | high | xhigh (family-dependent)

execution_policy:
  sandbox: none
  approval_profile: none
  allow_read: true
  allow_write: true
  allow_shell: true
  allow_network: true

agents:
  - id: codegem
    role: implementation
    tools: [read, write, edit, search, python, bash]
```

**Supported Providers & Models (`src/superqode/codegem/profiles.py`):**
- **Google Gemini API (`google` / `gemini`):** `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-argon`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-pro` (`-preview`, `-preview-customtools`), `gemini-3-flash`, `gemini-3-pro`, `gemini-3.1-flash-lite`, plus hosted `gemma-4-*` (`gemma-4-31b-it`, `gemma-4-26b-a4b-it`).
- **Local Gemma (`ollama`, `lmstudio`, `llamacpp`, `vllm`):** Gemma 4 (native tools, system role) and Gemma 3 (JSON tool mode).
