# Local Commands

The `superqode local` command group is the local-first toolkit: detect hardware, find and serve models, generate a transparent starter harness, and check readiness. Local inference uses your hardware. Connected services and delegated calls can incur charges.

Start with the [Local AI walkthrough](../local/index.md). For runtime-specific installation and endpoints see [Local providers](../providers/local.md).

!!! warning "Local Model Safety"
    Local model servers can put sustained load on CPU, GPU, memory, battery, disk, and cooling systems. Use local models responsibly. If your hardware is constrained, choose a smaller model, reduce context, reduce concurrency, or use a hosted/BYOK provider. Run `superqode local doctor`, `superqode local guardrails`, and `superqode local airplane health` before sustained workloads.

```bash
superqode local COMMAND [OPTIONS]
```

## Command Summary

| Command | Purpose |
| --- | --- |
| `start` | Preview a local configuration or open an interactive session |
| `check` | Test reading and editing on a disposable fixture |
| `trending` | Query the public Hugging Face catalogue without downloading weights |
| `setup` | TUI-first guide for model download, serving, context, harness, and smoke |
| `install` | Install a missing runtime with platform-specific guidance and next steps |
| `init` | Generate a starter harness for this repo (doctor + smoke + write) |
| `doctor` | Detect hardware/engines/models and recommend a local stack |
| `build` | Guided local harness builder without live model calls |
| `search` | Find a model and how to get it on every engine (size + fit) |
| `labs` | Browse trusted models.dev model labs |
| `migrate` | Dry-run migration plan for prompts, skills, and existing harnesses |
| `pack init` | Create a project-owned model policy pack |
| `packs` | List model-policy packs (per model family) |
| `serve` | Start a local model server as a managed daemon |
| `servers` | Show status of every known local server |
| `stop` | Stop a server SuperQode started |
| `models` | List chat-capable models on running servers |
| `warm` | Preload a model and report first-token latency |
| `smoke` | Non-destructive coding-readiness smoke test |
| `bench` | Measure TTFT and decode speed |
| `eval` | Advanced opt-in five-task local coding evaluation with JSON evidence |
| `promote` | Explicitly import a complete passing Mac evaluation into the local starter registry |
| `optimize` | Benchmark candidates and recommend role routing |
| `guardrails` | Recommend conservative runtime limits for this machine |
| `airplane` | Prepare and verify strict offline local coding sessions |

---

## Discover, check and start

See the [first session guide](../local/index.md) for prerequisites and the [command tables](../command-directory/models.md#sq-local) for all options.

```bash
sq local trending qwen --format gguf --json
sq local models
sq local start --task code --preview
sq local check --engine ollama --model qwen3:8b --harness core
sq local start --engine ollama --model qwen3:8b --harness core
```

- **Trending** sends an optional query to Hugging Face. Choose `gguf` (default) or `mlx`. Results carry estimated fit and remain untested. If the catalogue fails, inspect installed models locally.
- **Start** selects installed weights on Ollama, LM Studio, MLX or llama.cpp. Use `--task code` or `--task search` and choose `auto`, `core`, `silicon`, `pipy`, `workbench` or `rlm` for the harness. Both `--preview` and `--json` stop before launch. The Factory task prints a suggested `sq factory describe` invocation with a local worker. It does not launch a worker.
- **Check** requires the running engine and exact model ID. Choose Core (default), Silicon, PiPy or Workbench. The model gets up to six turns on generated files, without shell access or project files. Inspect the individual checks with `--json`. A failed verification returns a nonzero status.

If several installed models match, specify both the engine and exact ID. Quick start checks endpoint overrides against the default HTTP loopback port. For alternate ports, use a [custom local profile](../advanced/local-runtime-workspace.md) and verify the endpoint before sending a prompt.

Use `--minimal` on doctor or init to inherit the coding template when generating a harness. Airplane preparation builds a search index by default. Use `--no-index` to skip it or `--index` to request it explicitly.

## Advanced model evidence

See [Local model evaluation](../local/model-evaluation.md) for exact Mac commands,
consent, retained fixtures and the scope of Tested status. `local eval` executes
model-written Python with user permissions, not in an OS sandbox. It is distinct
from the non-destructive `local smoke` probe. Nothing is automatically promoted or
uploaded. All shipped starter entries remain catalog-verified.

## Getting Started

### `local install`

Install runtime dependencies separately from model weights:

```bash
superqode local install ollama
superqode local install lmstudio
superqode local install llama.cpp --dry-run
superqode local install sglang --json
```

The six primary runtimes are supported: `ollama`, `lmstudio`, `llama.cpp`,
`sglang`, `vllm`, and `mlx`. The command displays the exact installation plan
before asking to run it. `--yes` skips that question; `--dry-run` and `--json`
never install anything. An already installed runtime is left in place.

In the TUI, use `:local install <engine>` or select a missing provider through
`:connect local`. Available automatic installs show progress, cancellation,
and retry actions, then return to provider setup. The copied command is also
available for use in another terminal.

Ollama and llama.cpp use Homebrew where available. LM Studio uses its official
headless installer on macOS/Linux; the desktop app is optional. MLX installs
into SuperQode's Python environment on Apple Silicon. On Linux with `uv` and
`nvidia-smi`, SGLang and vLLM install into separate environments under
`~/.superqode/runtimes/`. Driver compatibility must match the vendor requirements.
Other platforms and accelerators receive vendor installation guidance. Linux
Ollama installation that may request sudo stays in the user's terminal.

Installation does not download model weights or run inference. Next steps show
how to acquire/select a model, start the server, connect, and enter `:build`.
SGLang/vLLM server launch remains manual, with model and tool-parser placeholders.

### `local setup`

The recommended first command for new local-model users. It does not download
models or start servers; it prints a TUI-first path that tells you what to run:

```bash
superqode local setup qwen3-coder --repo .
```

In the TUI, use:

```text
:local setup qwen3-coder --repo .
```

The guide sequences model search, explicit download, server start, context
choice, harness build, and smoke test. It also repeats the product contract:
packs are starter templates, not a finished harness. Build or bring your own
harness, then tune prompts, skills, memory, routing, and context to your repo.

### `local airplane`

Prepare a strict offline coding harness for the current repo plus optional
read-only reference repos.

```bash
superqode local airplane doctor --repo . --ref ~/src/reference
superqode local airplane prepare --repo . --ref ~/src/reference --model ollama/qwen3:8b
superqode local airplane index --repo . --ref ~/src/reference
superqode local airplane smoke --repo . --ref ~/src/reference
superqode local airplane models
superqode local airplane health
```

Inside the TUI, use the same subcommands after `:local`:

```text
:local airplane doctor --repo . --ref ~/src/reference
:local airplane prepare --repo . --ref ~/src/reference --model ollama/qwen3:8b --force
:local airplane smoke --repo . --ref ~/src/reference
:harness superqode.airplane.yaml
```

`prepare` writes `superqode.airplane.yaml`,
`.superqode/airplane/manifest.json`, and by default
`.superqode/code-search.sqlite3`. The harness sets `allow_network: false`,
blocks network/fetch/download categories, and advertises only local coding and
local search tools.

| Subcommand | Purpose |
| --- | --- |
| `doctor` | Check local roots, ripgrep, semantic search, model fit, and health warnings |
| `prepare` | Write the no-network harness and manifest |
| `index` | Build or rebuild the SQLite FTS5 local code-search index |
| `smoke` | Check local readiness and the saved harness's declared network/model policy |
| `models` | Show neutral "fits this machine" suggestions |
| `health` | Show memory, swap, battery, CPU, and temperature signals where available |

`smoke` inspects the harness recorded by `prepare` (inside the project) or
`superqode.airplane.yaml`. It fails the policy check if the harness is missing,
allows network tools, or declares cloud primary/fallback models. This is a
static readiness check, not a test of operating-system egress isolation. Review
server URLs, shell commands, MCP, delegation and tool configuration separately;
a local primary model alone does not establish fully offline execution.

### `local init`

The one-command path: detect hardware, recommend a trusted model, run a smoke test, and write a starter `superqode.local.yaml` that you own and can edit.

```bash
superqode local init --repo .
superqode local init --repo . --pack minimax-m1 --skip-smoke
superqode --harness superqode.local.yaml
```

| Option | Description |
| --- | --- |
| `--repo DIRECTORY` | Repository to size the harness for (default `.`) |
| `--output FILE` | Harness file to write (default `superqode.local.yaml`) |
| `--engine TEXT` | Local engine to smoke test |
| `--model TEXT` | Model id to smoke test |
| `--pack TEXT` | Model policy pack to write into the harness |
| `--skip-smoke` | Generate the harness without running smoke |
| `-y, --yes` | Overwrite an existing harness file |
| `--json` | Emit summary as JSON |

### `local doctor`

Detect hardware, installed engines, and downloaded models, then recommend the best engine + model for this machine (preferring what you already have).

```bash
superqode local doctor --repo .
superqode local doctor --generate superqode.local.yaml
superqode local doctor --generate superqode.local.yaml --pack minimax-m1
```

| Option | Description |
| --- | --- |
| `--json` | Emit the full report as JSON |
| `--repo DIRECTORY` | Repository to size recommendations for |
| `--guardrails` | Include conservative runtime guardrails |
| `--generate PATH` | Write a starter harness spec for the recommended stack |
| `--name TEXT` | Name for the generated harness (default `local-coder`) |
| `--pack TEXT` | Model policy pack to write into the generated harness |

---

### `local build`

Guided local harness builder. It runs the migration scan, selects or drafts a
model pack, generates a harness with that pack, and prints the final live smoke
commands. It does not call a model. The result is intended to be customized:
shipped packs are starting points, not proof that a model is optimized for your
repo.

```bash
superqode local build --repo . --model MiniMaxAI/MiniMax-M1 --pack minimax-m1
superqode local build --repo . --model MiniMaxAI/MiniMax-M1 --dry-run
```

| Option | Description |
| --- | --- |
| `--repo DIRECTORY` | Repository to analyze and generate for |
| `--model TEXT` | Target model id |
| `--endpoint URL` | Target local/OpenAI-compatible endpoint |
| `--pack TEXT` | Model policy pack to use |
| `--output FILE` | Harness file to write |
| `--write-pack` | Write a generated pack when missing |
| `--dry-run` | Plan only, write nothing |
| `--force` | Overwrite existing harness/pack files |
| `--json` | Emit build report as JSON |

## Finding Models

### `local search`

Find models matching a query in the trusted catalog. Each result includes
native download commands for compatible Ollama, llama.cpp, LM Studio, and MLX
engines. It also reports the `superqode models download` alternative, estimated
size, local availability, and approximate memory fit. The `--hub` option queries
current releases from trusted Hugging Face publishers.

```bash
superqode local search qwen3-coder
superqode local search glm --hub
superqode local search minimax --hub
superqode local search qwen3-coder --hub --gguf
```

| Option | Description |
| --- | --- |
| `--hub` | Also search Hugging Face live (trusted publishers) |
| `--gguf` | With `--hub`: only GGUF (Ollama / llama.cpp) |
| `--mlx` | With `--hub`: only MLX (Apple Silicon) |
| `--json` | Emit results as JSON |

In the TUI, use `:local search <name>` or enter `:hub` model-search mode and type a model name.

### `local labs`

Browse local-friendly model labs from models.dev (GLM, MiniMax, Qwen, Gemma, DeepSeek, Mistral). Use it before downloading weights.

```bash
superqode local labs
superqode local labs minimax
superqode local labs alibaba
```

| Option | Description |
| --- | --- |
| `--limit INTEGER` | Maximum models to show (default `12`) |
| `--refresh` | Refresh the models.dev cache |
| `--json` | Emit labs or models as JSON |

### `local migrate`

Dry-run migration plan for project prompts, skills, role files, existing
harnesses, and config. It does not rewrite files.

```bash
superqode local migrate --repo .
superqode local migrate --repo . --endpoint http://localhost:8000/v1 --model MiniMaxAI/MiniMax-M1
superqode local migrate --repo . --json
```

| Option | Description |
| --- | --- |
| `--repo DIRECTORY` | Repository to analyze (default `.`) |
| `--endpoint URL` | Target local/OpenAI-compatible endpoint |
| `--model TEXT` | Target model id |
| `--json` | Emit the migration plan as JSON |

### `local packs`

List model-policy packs (shipped plus `~/.superqode/model-packs/`). A pack carries starter defaults for one open-model family; reference one from a harness with `model_policy.pack`, then override it in your own harness as you learn what your model and repo need.

```bash
superqode local packs
```

| Option | Description |
| --- | --- |
| `--json` | Emit packs as JSON |

### `local pack init`

Create a user-owned pack without probing a live model. Use `--dry-run` while
planning, then write the pack when you are ready. Later, after a live smoke run,
pass the saved `smoke --json` payload with `--from-smoke` to derive conservative
defaults from measured behavior.

```bash
superqode local pack init --model MiniMaxAI/MiniMax-M1 --dry-run
superqode local pack init --model MiniMaxAI/MiniMax-M1
superqode local pack init --from-smoke smoke.json --output .superqode/model-packs/my-model.yaml
```

| Option | Description |
| --- | --- |
| `NAME` | Optional pack name |
| `--model TEXT` | Target model id to match |
| `--endpoint URL` | Endpoint hint to include in match terms/notes |
| `--from-smoke FILE` | Saved `local smoke --json` payload |
| `--output FILE` | Pack YAML path |
| `--force` | Overwrite an existing pack |
| `--dry-run` | Print the draft without writing |
| `--json` | Emit the draft as JSON |

---

## Servers

MLX and llama.cpp serve one model per process; Ollama and LM Studio run as
background apps. `serve` is an explicit start command: it launches a managed
daemon that survives SuperQode exiting, records pid/log metadata under
`~/.superqode/servers/`, and can be stopped with `superqode local stop
<engine>`. If a server is already answering on the target port, SuperQode
adopts it for status display and does not restart or kill it.

Nothing in `local init`, `local build`, `local migrate`, or `local smoke`
starts a model server for you. They print the command to run. In the TUI, direct
MLX/llama.cpp model selection asks before starting a one-model server; type
`manual` if you prefer to run the command yourself.

### `local serve`

```bash
superqode local serve ollama
superqode local serve ds4 --ctx 32768
superqode local serve ds4 --model laguna-s-2.1 --ctx 32768 --build
superqode local serve llama.cpp --model laguna-s-2.1 --ctx 32768
superqode local serve mlx --model mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit --port 8090
superqode local serve llama.cpp --model /path/to/model.gguf --ctx 16384
```

| Option | Description |
| --- | --- |
| `-m, --model TEXT` | Model id / weight path (required for `mlx` and `llama.cpp`; selects a GGUF for DwarfStar) |
| `-p, --port INTEGER` | Port (default: engine default) |
| `--host TEXT` | Bind host (default `127.0.0.1`) |
| `--ctx INTEGER` | Context window (where the engine supports it) |
| `--kv-cache [auto\|f16\|q8_0\|q4_0]` | Typed Ollama/llama.cpp KV cache request; quantized cache requests enable Flash Attention. Existing servers keep their settings. |
| `--no-wait` | Return immediately, do not wait for readiness |
| `--build` | (ds4) Build the `ds4-server` binary first if missing |
| `--allow-download` | (mlx) Permit downloading the model from Hugging Face if not cached |
| `--vision PATH` | (ds4) Vision encoder GGUF passed as `--vision FILE` (for example DeepSeek V4.1 vision) |
| `--ssd-streaming` | (ds4) Enable SSD streaming for large or memory-tight models |
| `--extra TEXT` | Extra flag passed to the server (repeatable) |

Engines: `ollama`, `lmstudio`, `mlx`, `ds4`, `llama.cpp`.

For Laguna S 2.1, the alias `laguna-s-2.1` resolves Poolside's GGUF from the
standard Hugging Face cache for both DwarfStar and llama.cpp. Set
`SUPERQODE_LAGUNA_GGUF` to use another location. The same GGUF can be shared,
but only one server should load it at a time on a 128 GB Mac.

The llama.cpp engine must be a current build with Poolside Laguna support.
Older builds can reject the model or the managed reasoning flag. Upgrade
llama.cpp before starting the managed server, or use the Poolside fork.

Download once into the standard cache, then test each engine separately:

```bash
hf download poolside/Laguna-S-2.1-GGUF laguna-s-2.1-Q4_K_M.gguf

superqode local serve ds4 --model laguna-s-2.1 --ctx 32768 --build
superqode providers smoke ds4 --model laguna-s-2.1 --run
superqode local stop ds4

superqode local serve llama.cpp --model laguna-s-2.1 --ctx 32768
superqode providers smoke llamacpp --model laguna-s-2.1 --run
superqode local stop llama.cpp
```

For DwarfStar, `--build` runs an incremental build even when the binary already
exists. A Laguna launch requires the `laguna-s2.1` branch in `~/oss/ds4`.
When connected, SuperQode labels the request-controlled, chat, and reasoner
aliases separately even though they use the same GGUF.

For DS4, the managed default is conservative: `--ctx 32768` plus disk KV cache
under `~/.superqode/ds4-kv`. Use `--ctx 100000` for long coding sessions when
memory headroom allows. Think Max needs `--ctx 393216` or higher. Vision and SSD
streaming are first-class DS4 options:

```bash
superqode local serve ds4 --ctx 32768 \
  --model /path/to/deepseek-v4.1-flash.gguf \
  --vision /path/to/vision-encoder.gguf \
  --ssd-streaming
```

Advanced DS4 flags can still be passed with repeated `--extra`, for example
`--extra=--ssd-streaming-cache-experts --extra=32GB`.

For MLX, SuperQode refuses a missing Hugging Face model by default because
starting `mlx_lm.server` could trigger a multi-GB download. Use
`--allow-download` only when you are comfortable with that.

### `local servers`

Show the status of every known local server (running, managed, pid).

```bash
superqode local servers
```

| Option | Description |
| --- | --- |
| `--json` | Emit status as JSON |

### `local stop`

Stop a server SuperQode started (adopted servers are left untouched).

```bash
superqode local stop mlx
```

### `local models`

List chat-capable models on running local servers (embedding/reranker models are hidden). Omit the engine to scan every running server.

```bash
superqode local models
superqode local models ollama
```

| Option | Description |
| --- | --- |
| `--json` | Emit models as JSON |

---

## Readiness And Performance

### `local warm`

Preload a model and report first-token latency. Run it before a session so the first real prompt does not pay the model-load cost. A high TTFT here usually means the context window is too large for the hardware.

TUI generation warmup is enabled by default. Questions entered while the model warms remain queued and send after readiness. If warmup fails or times out, reconnect and use `:queue send` to resume retained questions. Set `SUPERQODE_LOCAL_WARMUP=0` for manual control. DS4 uses its separate warmup setting.

```bash
superqode local warm ollama --model qwen3:8b
```

| Option | Description |
| --- | --- |
| `-m, --model TEXT` | Model id to preload (default: first served model) |
| `--max-tokens INTEGER` | Tokens to generate (default `8`) |

Warmup environment variables:

| Variable | Default | Description |
| --- | --- | --- |
| `SUPERQODE_LOCAL_WARMUP` | `1` | Set to `0`, `false`, `no`, or `off` to disable automatic TUI warmup |
| `SUPERQODE_LOCAL_WARMUP_TIMEOUT` | `45` | Seconds to wait before warmup is skipped |

### `local smoke`

Non-destructive coding-readiness check: server reachable, chat model loaded (not embedding-only), context window detected, TTFT/decode measured, and clean tool-call/patch output on a tiny prompt. Never reads or edits your repo.

```bash
superqode local smoke --repo .
```

| Option | Description |
| --- | --- |
| `--engine TEXT` | Local engine id (default: first running server) |
| `--endpoint TEXT` | OpenAI-compatible base URL |
| `--model TEXT` | Model id (default: first served chat model) |
| `--repo DIRECTORY` | Repository to label in the report |
| `--api-key TEXT` | Bearer token if the endpoint needs one |
| `--max-tokens INTEGER` | Tokens to generate (default `384`) |
| `--json` | Emit report as JSON |

### `local bench`

Measure first-output latency and a token-rate estimate with a coding prompt.
Without `--endpoint`, benches the first model of every running engine.
TTFT includes thinking or tool data; JSON `first_text_s` records visible text
separately. `completion_tokens` uses server-reported usage and is `null` when
unavailable. `output_chunks` counts streamed fragments, not tokens. Decode
estimates use reported tokens and client timing; missing usage produces `n/a`.

```bash
superqode local bench
superqode local bench --endpoint http://localhost:11434/v1 --agentic
```

| Option | Description |
| --- | --- |
| `--endpoint URL` | OpenAI-compatible base URL (default: every running engine) |
| `--model TEXT` | Model id to bench (repeatable) |
| `--max-tokens INTEGER` | Tokens to generate (default `256`) |
| `--api-key TEXT` | Bearer token if the endpoint needs one |
| `--agentic` | Also probe tool-call, edit-format, shell-call, context-recall |
| `--json` | Emit results as JSON |

### `local optimize`

Benchmark candidate models and recommend role-specific routing (planner / implementer / reviewer / utility), optionally writing a role-routed harness.

```bash
superqode local optimize --repo .
superqode local optimize --generate superqode.local.yaml
```

| Option | Description |
| --- | --- |
| `--endpoint URL` | OpenAI-compatible base URL (default: every running engine) |
| `--model TEXT` | Candidate model id (repeatable) |
| `--role TEXT` | Workflow role to optimize (default: all four roles) |
| `--repo DIRECTORY` | Repository to size when scoring routes |
| `--max-tokens INTEGER` | Tokens to generate (default `384`) |
| `--api-key TEXT` | Bearer token if the endpoint needs one |
| `--generate PATH` | Write a role-routed harness spec |
| `--name TEXT` | Name for the generated harness (default `local-optimized`) |
| `--json` | Emit report as JSON |

### `local guardrails`

Recommend conservative runtime limits (context cap, worker concurrency, memory headroom) for this machine.

```bash
superqode local guardrails --repo .
```

| Option | Description |
| --- | --- |
| `--json` | Emit guardrails as JSON |
| `--repo DIRECTORY` | Repository to include when capping context and concurrency |

---

## Related

- [Local Providers](../providers/local.md): the guided local-coding walkthrough.
- [Local Agentic Coding](../local-agentic-coding.md): the local-first positioning.
- [Local Stack Doctor](../advanced/local-stack.md): how the recommendation matrix works.
- [Harness Commands](harness-commands.md): the `superqode harness` group.
