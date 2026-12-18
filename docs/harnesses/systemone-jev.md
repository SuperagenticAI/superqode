# SystemOne & Jev Tool Routing

**SystemOne** (`systemone`, alias `systemone-coding`) separates **code generation** from **bounded operational decisions**. Your coding model writes the code while an independent decision provider - **TypeSafe Jev**, **Google Gemini Decision**, or **OpenAI Decisions** - answers typed `ChoiceQuestion`, `ScoreQuestion`, and `NoulQuestion` packs for progressive tool discovery, tool gating, turn-stable tool routing, and query-aware context pruning (`src/superqode/systemone/`, `src/superqode/jev_tools/`, `src/superqode/harness/backends/systemone.py`).

---

## Architecture & Execution Loop

SystemOne runs in **three complementary modes**:

```mermaid
flowchart LR
    subgraph CodingSidecar["1. Coding Sidecar (systemone_template)"]
        Model["Coding Model<br/>(Workbench AgentLoop)"] --> Disc["Progressive Tool Discovery<br/>BM25 → Lexical → Jev Judge"]
        Disc --> Gate["Tool Gate (shadow / enforce)<br/>ALLOW | DENY | ASK"]
        Gate --> Exec["PermissionManager & Sandbox"]
    end

    subgraph ToolRouting["2. Jev Tool Routing (jev_tools)"]
        Turn["Turn Start"] --> Plan["ToolRouter.plan()<br/>1 parallel NoulQuestion per tool"]
        Plan --> Cache["TurnPlanCache (TTL 1800s)<br/>Preserves prompt-prefix cache"]
    end

    subgraph DecisionBackend["3. Standalone Decision Backend"]
        State["Structured State (<=32K chars)<br/>+ Secret Redaction"] --> Pack["Frozen QuestionPack<br/>(1 iteration, 0 tools)"]
        Pack --> Res["DecisionResult<br/>(decided | abstain)"]
    end
```

### 1. Coding Sidecar (`systemone_template`, `src/superqode/harness/templates.py`)
- Wraps the native `workbench` coding loop (`runtime.backend: builtin`) with `deferred_tools: all`, `agents[0].tools: ("full",)`, `systemone: {enabled: true, client: live, mode: shadow, tool_search_mode: shadow}`, and unified BM25 `tool_discovery`.
- **Tool Gate (`apply_systemone_gate`, `src/superqode/systemone/runtime.py`):** Runs inside `AgentLoop._check_tool_permission` strictly **after** deterministic hard denials. Evaluates `ToolGateState(tool, arguments, grant, policy, task, last_diff)` using `ToolGateThresholds(deny_noul=0.7, allow_noul=0.8, allow_risk_max=0.2, allow_confidence=0.75, noul_uncertain=(0.4, 0.6))`.

### 2. Standalone Decision Backend (`SystemOneHarnessBackend`, `src/superqode/harness/backends/systemone.py`)
- `runtime.backend: systemone`, `flavor: decision`. Single-iteration (`iterations=1, tool_calls_made=0`), zero-tool evaluation of a frozen YAML/JSON `QuestionPack` (`src/superqode/systemone/pack.py`).
- Built-in packs (`src/superqode/systemone/packs/`): `tool_gate.yaml`, `context_prune.yaml`, `factory_route.yaml`, `provider_check.yaml`, `rubric.yaml`.
- Question types (`src/superqode/systemone/types.py`): `ChoiceQuestion` (closed set up to 255 options), `ScoreQuestion` (ordered levels >= 2), `NoulQuestion` (0-1 probability; near `0.5` indicates uncertainty).
- Validates optional Draft 2020-12 `state_schema`, enforces a 32,000-char limit, and redacts secret-named fields and credential patterns before HTTP dispatch or trace recording.

### 3. Jev Tool Routing (`src/superqode/systemone/tool_router.py`, `src/superqode/jev_tools/`)
- **Turn-Stable Schema Pruning:** Sends one `NoulQuestion` per tool in a single parallel `client.evaluate()` call before step 1, producing an immutable `TurnToolPlan` cached in `TurnPlanCache(ttl_seconds=1800)` so every step in the turn sees an identical tool schema and preserves prompt-prefix caching.
- **Safety Floor (`DEFAULT_ALWAYS_KEEP`):** Core file/search/shell tools (`read`, `read_file`, `write`, `write_file`, `edit`, `edit_file`, `apply_patch`, `search_replace`, `grep`, `glob`, `list_dir`, `list_directory`, `bash`, `run_terminal_command`, `tool_search`) are never pruned. Default threshold `0.30`, timeout `1500ms`.
- **Python SDK, HTTP & MCP Service:** `JevToolRouting` / `JevToolRoutingClient` (`src/superqode/jev_tools/sdk.py`), Starlette HTTP+MCP server (`sq serve jev`, `GET /healthz`, `POST /v1/route-tools`, Streamable HTTP MCP at `/mcp`, `BearerTokenMiddleware` via `SUPERQODE_JEV_SERVICE_TOKEN`, limits `MAX_TOOLS=256`, `MAX_BODY_BYTES=2 MiB`), plus `CodexDynamicToolsAdapter` for Codex `thread/start`.

### Context & Memory Management
- **Query-Aware Context Prune (`src/superqode/systemone/context_prune.py`):** Controlled by `SUPERQODE_JEV_CONTEXT` (`off | shadow | enforce`). Runs at the compaction boundary using `context_prune.yaml` (`keep_below=0.4`, `min_reduction=0.25`, `max_candidates=24`).
- Evaluates old, large tool outputs outside `keep_recent_tokens` (without sending raw tool bodies in decision state). In `enforce` mode, replaces pruned outputs with `[context chunk <id>: ...]` stubs while storing originals in `ContextArtifactStore` recoverable via `read_context_chunk`. User and assistant messages stay verbatim.

### Tool Discovery Pipeline (`src/superqode/tools/discovery.py`)
- Pipeline: `catalogue → search → rank → judge (Jev/SystemOne) → activate → permission → execute`.
- Default `systemone` template: `BM25Searcher` (`k1=1.5, b=0.75`, `exact_name_boost=4.0`, limit 20) → `LexicalSearcher` fallback → score ranker (top 8 candidates) → SystemOne judge (`ChoiceQuestion("tool")` with `"none"` abstain + `NoulQuestion("necessary")`; requires `confidence >= 0.75`, `necessary >= 0.8`, top-2 margin `>= 0.1`) → activates up to 3 tools. MCP servers register as deferred `MCPProxyTool` (`mcp__<server>__<tool>`).

### Recovery, Safety & Permission Model
- **Fail-Open Coding Sidecars:** Timeouts, transport errors, missing keys, `SchemaViolation`, or Airplane Mode fail open: `ToolRouter.plan()` returns the full catalogue, `apply_systemone_gate()` falls back to standard permissions (`GateAction.ASK`), `select_discovery_tools()` keeps BM25/lexical results, and `apply_context_prune()` falls back to normal compaction.
- **Shadow-by-Default & Policy Review Gate:** `mode: shadow` logs `intendedAction` vs `policyAction` without altering execution. Non-TypeSafe providers (`google`, `openai`) are forced to `shadow` across tool gate, tool routing, and tool search (and blocked from `enforce` context pruning) unless `policy_reviewed: true` / `--reviewed-policy` is explicitly set.
- **Hard Denials Stay Deterministic:** Hard YAML/hook/PermissionManager denials never call SystemOne, and discovery/routing never grant execution permission. Trace files are written with `0o600` permissions and secret redaction.

---

## Apple Silicon & Local Hardware Support

SystemOne pairs cleanly with **local Apple Silicon coding models** (Ollama, LM Studio, mlx-lm, vLLM Metal): progressive tool discovery (`deferred_tools: all`) and Jev Tool Routing shrink the tool schema footprint sent to small local context windows while delegating bounded decisions to a fast decision endpoint. In strict offline Airplane Mode (`airplane: skip`), SystemOne sidecars fail open cleanly without blocking local coding.

---

## Optimization: SystemOne Tune (GEPA)

**SystemOne Tune** (`src/superqode/systemone/tune.py`, `sq harness tune`) uses pinned GEPA (`GEPA_REQUIREMENT`) to optimize the text leaves of a single `ChoiceQuestion` while keeping labels, schema, transport, and `decision_policy` frozen:
- Supports any decision provider (`typesafe`, `google`, `openai`) as scorer independently of the reflection LM.
- Supports one-shot and **multi-round active learning** (`--batch-size 5`, automatically triggered when imported labels are empty).
- **Verification Gate:** Acceptance requires >= 30 dev + >= 30 sealed examples, improved sealed score, zero individual regressions, and zero eval errors (never mutates active harness routes; stages under `.superqode/tuning/`).

---

The Harbor and Harness Lens submission profile, with source-linked dimensions, is in [SystemOne submission profile](systemone-submission.md).

## Reproducible Evaluation & Benchmark Commands

```bash
# 1. Inspect available decision providers
sq harness decision-providers

# 2. Run SystemOne with separate coding and decision providers
sq harness run systemone \
  --provider anthropic --model claude-sonnet-4-6 \
  --decision-provider typesafe --decision-model jev-1.13.0 \
  --prompt "Inspect the repository and summarize test coverage gaps"

# 3. Standalone typed decision evaluation
sq harness decision --provider typesafe --pack tool_gate \
  --prompt '{"tool":"bash","arguments":{"command":"rm -rf build"}}'

# 4. Inspect shadow decision agreement reports
sq harness decision-report .superqode/systemone-traces --reference humanAction

# 5. Optimize a decision pack with SystemOne Tune (GEPA)
sq harness tune --pack factory_route --demo --decision-provider typesafe --max-evals 60 --live

# 6. Run Jev Tool Routing service (HTTP + Streamable HTTP MCP) & benchmarks
sq optimize doctor
sq optimize bench
sq serve jev

# 7. HarnessBench & SuperGauge L2 verification
sq harness init systemone --template systemone -o systemone.yaml
sq gauge run --spec systemone.yaml --tasks eval-tasks.yaml \
  --repeat 3 --live --sealed --canary tsk_c1 --evaluator-independent --out systemone-record.yaml
sq gauge gate systemone-record.yaml --level L2 --require-ship
sq verify --config .superqode/verify.yaml
```

---

## Configuration Reference (`HarnessSpec` YAML)

```yaml
version: 1
name: systemone-custom
inherits: systemone
description: SystemOne coding harness with BM25→Jev progressive tool discovery and shadow gating.
flavor: coding

runtime:
  backend: builtin

model_policy:
  primary: anthropic/claude-sonnet-4-6
  profile: workbench
  config:
    system_level: full
    tool_profile: coding
    deferred_tools: all
    max_iterations: 0
    session_history_limit: 20

systemone:
  enabled: true
  client: live                    # stub | replay | live
  provider: typesafe              # typesafe | google | openai
  model: jev-1.13.0               # jev-1.13.0 | jev-1.14.0 | gemini-decision-1 | gemini-decision-2 | gpt-6-luna
  api_key_env: TYPESAFE_API_KEY   # TYPESAFE_API_KEY | GEMINI_API_KEY | OPENAI_API_KEY
  mode: shadow                    # shadow | enforce
  tool_search_mode: shadow        # off | shadow | rerank
  policy_reviewed: false
  pack: tool_gate
  timeout_ms: 5000
  airplane: skip

tool_discovery:
  enabled: true
  mode: unified                   # legacy | shadow | unified
  search:
    backend: bm25
    limit: 20
    on_error: fallback
    fallback_chain: [bm25, lexical]
  rank:
    backend: score
    candidate_limit: 8
    exact_name_boost: 4.0
  judge:
    backend: jev
    mode: shadow
  activation:
    limit: 3
  mcp:
    mode: deferred_tools

agents:
  - id: coder
    role: implementation
    tools: [full]
```

**Supported Decision Providers:**
- `typesafe`: TypeSafe Jev (`jev-1.13.0`, `jev-1.14.0`) via `TYPESAFE_API_KEY` (or custom SystemOne-compatible endpoint).
- `google`: Google Gemini Decision (`gemini-decision-1`, `gemini-decision-2`) via `GEMINI_API_KEY`. `gemini-decision-2` is opt-in: review its confidence calibration against labeled examples (shadow mode + `:systemone tune`) before enabling enforcement.
- `openai`: OpenAI Decisions (`gpt-6-luna`) via `OPENAI_API_KEY`.

**Comparing Gemini decision models (shadow calibration):**

```bash
export GEMINI_API_KEY=...
python scripts/compare_gemini_decisions.py --output ./decision-comparison-run1
# offline plumbing check (no key, no network):
python scripts/compare_gemini_decisions.py --client stub --output ./decision-comparison-stub
```

The runner evaluates `gemini-decision-1` and `gemini-decision-2` side by side over labeled
`factory_route` examples in shadow mode; nothing is enforced. It writes `report.md`,
`report.json`, and `evaluations.jsonl` with accuracy, coverage, abstention, Brier score,
ECE, cross-model agreement, and latency. Use `--examples your-labels.jsonl` (same format as
`:systemone tune` imports) and `--repetitions 3` for a sturdier comparison. The bundled
starter set (`tests/fixtures/systemone/factory-route-comparison.jsonl`) is a plumbing
fixture: human-review its labels before treating results as adoption evidence.
