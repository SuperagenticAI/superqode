# Models and agents CLI options

Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.

## `sq acp`

`sq acp [OPTIONS] COMMAND [ARGS]...`

Inspect ACP protocol compatibility, including opt-in v2 Preview.

## `sq acp doctor`

`sq acp doctor [OPTIONS] AGENT`

Check ACP agent install, setup, and optional protocol health.

| Option | Purpose or constraint |
| --- | --- |
| `--live` | Start the ACP agent and check protocol support |
| `--timeout FLOAT` | Live protocol check timeout [default: 10.0] |
| `--json` | Emit JSON |
| `--protocol-version INTEGER RANGE` | Request ACP 1 or opt-in Preview 2, report any v1 fallback [1&lt;=x&lt;=2] |
| `--protocol [auto, v1, v2]` | Connection policy, v2 verifies Preview without v1 fallback. |

## `sq acp protocol`

`sq acp protocol [OPTIONS] [auto, v1, v2]`

Inspect or save an agent's protocol policy for this project.

| Option | Purpose or constraint |
| --- | --- |
| `--agent TEXT` | ACP agent short name used by connect. [required] |
| `-d, --project-dir PATH` | Project whose protocol preference is inspected or saved. [default: .] |

## `sq agents`

`sq agents [OPTIONS] COMMAND [ARGS]...`

Manage ACP (Agent-Client Protocol) coding agents.

## `sq agents connect`

`sq agents connect [OPTIONS] AGENT`

Connect to an ACP coding agent. (Deprecated: use 'superqode connect acp' instead)

| Option | Purpose or constraint |
| --- | --- |
| `-d, --project-dir DIR` | Project directory to work in |
| `--protocol [auto, v1, v2]` | ACP connection policy, v2 requires Preview without fallback. |

## `sq agents doctor`

`sq agents doctor [OPTIONS] AGENT`

Check ACP agent install, setup, and optional protocol health.

| Option | Purpose or constraint |
| --- | --- |
| `--live` | Start the ACP agent and check protocol support |
| `--timeout FLOAT` | Live protocol check timeout [default: 10.0] |
| `--json` | Emit JSON |
| `--protocol-version INTEGER RANGE` | Request ACP 1 or opt-in Preview 2, report any v1 fallback [1&lt;=x&lt;=2] |
| `--protocol [auto, v1, v2]` | Connection policy, v2 verifies Preview without v1 fallback. |

## `sq agents free-models`

`sq agents free-models [OPTIONS]`

List free-tier models discovered across all installed ACP agents.

| Option | Purpose or constraint |
| --- | --- |
| `--agent TEXT` | Only show free models from this agent (identity or short_name) |
| `--refresh` | Skip the discovery cache and re-probe live |
| `--json` | Emit JSON instead of a table |

## `sq agents install`

`sq agents install [OPTIONS] AGENT`

Install an ACP coding agent.

## `sq agents list`

`sq agents list [OPTIONS]`

List all available ACP coding agents.

| Option | Purpose or constraint |
| --- | --- |
| `--store` | Show agent store interface |
| `--protocol [acp, external]` | Filter by protocol. The active agents command currently lists ACP agents. |
| `--supported` | Accepted for compatibility, ACP agents are shown. |
| `--tier [featured, enterprise, all]` | Filter the missing-agent catalog. Installed agents are always shown. [default: all] |
| `--refresh` | Refresh the official ACP Registry cache first. |

## `sq agents refresh`

`sq agents refresh [OPTIONS]`

Refresh the cached official ACP Registry.

## `sq agents show`

`sq agents show [OPTIONS] AGENT`

Show detailed information about a specific agent.

## `sq agents store`

`sq agents store [OPTIONS]`

Show the beautiful agent store interface.

## `sq codex`

`sq codex [OPTIONS]`

Run the installed Codex CLI with its native commands and options.

## `sq hub`

`sq hub [OPTIONS] [COMMAND] [ARGS]...`

Discover every harness available through SuperQode.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit the versioned Hub index |
| `-s, --search TEXT` | Search the catalog |
| `--readiness [ready, setup-required, not-supported]` | Filter by current readiness |
| `--category TEXT` | Filter by exact Hub category |
| `--language [typescript, python, rust, unknown, go, javascript, kotlin, zig, python/rust, python/swift, shell, typescript/rust]` | Filter by the language the harness is implemented in |
| `--openness [open, source-available, closed]` | Filter by open-source, source-available, or proprietary implementation |
| `--public` | Exclude repository and user-registry harnesses for publication |

## `sq hub list`

`sq hub list [OPTIONS]`

List or search the complete Harness Hub.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit the versioned Hub index |
| `-s, --search TEXT` | Search the catalog |
| `--readiness [ready, setup-required, not-supported]` | Filter by current readiness |
| `--category TEXT` | Filter by exact Hub category |
| `--language [typescript, python, rust, unknown, go, javascript, kotlin, zig, python/rust, python/swift, shell, typescript/rust]` | Filter by the language the harness is implemented in |
| `--openness [open, source-available, closed]` | Filter by open-source, source-available, or proprietary implementation |
| `--public` | Exclude repository and user-registry harnesses for publication |

## `sq hub show`

`sq hub show [OPTIONS] HARNESS_ID`

Show one harness and its setup or continuity information.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq local`

`sq local [OPTIONS] COMMAND [ARGS]...`

Local Agentic Coding: tune SuperQode for the machine in front of you.

## `sq local airplane`

`sq local airplane [OPTIONS] COMMAND [ARGS]...`

Prepare and verify strict offline local coding sessions.

## `sq local airplane doctor`

`sq local airplane doctor [OPTIONS]`

Check Airplane Mode readiness without writing files.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Working repository that remains writable [default: .] |
| `--ref DIRECTORY` | Extra local repository/search root to check. Repeatable. |
| `--json` | Emit report as JSON |

## `sq local airplane health`

`sq local airplane health [OPTIONS]`

Show best-effort thermal, memory, battery, and load signals.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit health data as JSON |

## `sq local airplane index`

`sq local airplane index [OPTIONS]`

Build or rebuild the local SQLite code-search index.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Working repository that owns the index [default: .] |
| `--ref DIRECTORY` | Extra local repository/search root to index. Repeatable. |
| `--json` | Emit report as JSON |

## `sq local airplane models`

`sq local airplane models [OPTIONS]`

Show neutral model-fit suggestions for this machine.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit model fit data as JSON |

## `sq local airplane prepare`

`sq local airplane prepare [OPTIONS]`

Write a strict no-network Airplane Mode harness and manifest.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Working repository that remains writable [default: .] |
| `--ref DIRECTORY` | Extra local repository/search root to make readable. Repeatable. |
| `--output FILE` | Harness file to write [default: superqode.airplane.yaml] |
| `--model TEXT` | Explicit provider/model for the offline harness |
| `--pack TEXT` | Model policy pack for the harness |
| `--name TEXT` | Harness name [default: airplane-coder] |
| `--index / --no-index` | Build the local SQLite code index during prepare [default: index] |
| `--force` | Overwrite an existing harness |
| `--json` | Emit report as JSON |

## `sq local airplane smoke`

`sq local airplane smoke [OPTIONS]`

Fast offline smoke test for search roots and network-denial policy.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Working repository that remains writable [default: .] |
| `--ref DIRECTORY` | Extra local repository/search root to check. Repeatable. |
| `--json` | Emit report as JSON |

## `sq local bench`

`sq local bench [OPTIONS]`

Measure TTFT and decode speed on local endpoints with a coding prompt.

| Option | Purpose or constraint |
| --- | --- |
| `--endpoint URL` | OpenAI-compatible base URL (default: every running engine the doctor finds) |
| `--model TEXT` | Model id to bench (repeatable) |
| `--max-tokens INTEGER` | Max tokens [default: 256] |
| `--api-key TEXT` | Bearer token if the endpoint needs one |
| `--agentic` | Also probe tool-call, edit-format, shell-call, and context-recall behavior |
| `--json` | Emit results as JSON |

## `sq local build`

`sq local build [OPTIONS]`

Guided local harness builder without live model calls.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repository to analyze and generate a harness for [default: .] |
| `--model TEXT` | Target model id |
| `--endpoint URL` | Target local/OpenAI-compatible endpoint |
| `--pack TEXT` | Model policy pack to use |
| `--output FILE` | Harness file to write [default: superqode.local.yaml] |
| `--write-pack` | Write a generated pack when one is missing |
| `--dry-run` | Plan only, do not write harness or pack files |
| `--force` | Overwrite existing harness/pack files |
| `--json` | Emit build report as JSON |

## `sq local check`

`sq local check [OPTIONS]`

Try a disposable read/edit task, up to six model turns. No shell or project files.

| Option | Purpose or constraint |
| --- | --- |
| `--engine [ollama, lmstudio, mlx, llama.cpp]` | Select the local inference engine [required] |
| `--model TEXT` | Exact model ID on the running local server [required] |
| `--harness [core, silicon, pipy, workbench]` | Select a harness [default: core] |
| `--json` | Return machine-readable JSON |

## `sq local doctor`

`sq local doctor [OPTIONS]`

Detect hardware, engines, and downloaded models, recommend a local stack.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit the full report as JSON |
| `--repo DIRECTORY` | Repository to size for local model and harness recommendations |
| `--guardrails` | Include conservative local runtime guardrails in the report and generated harness |
| `--generate PATH` | Write a tuned harness spec for the recommended stack |
| `--name TEXT` | Name for the generated harness [default: local-coder] |
| `--pack TEXT` | Model policy pack for generated harness |
| `--minimal` | Generated harness inherits from coding template |

## `sq local eval`

`sq local eval [OPTIONS]`

Advanced: run five fixed coding tasks on a local model, with local JSON evidence.

| Option | Purpose or constraint |
| --- | --- |
| `--engine [ollama, lmstudio]` | Select the local inference engine [required] |
| `--registry-model TEXT` | Curated id, for example qwen3.5:4b [required] |
| `--model TEXT` | Exact runtime id, required for an LM Studio loaded alias |
| `--base-url TEXT` | Literal loopback endpoint, defaults to the selected engine |
| `--context INTEGER RANGE` | Lower the shared context contract [512&lt;=x&lt;=262144] |
| `--output FILE` | Output destination [required] |
| `--allow-execution` | Consent to running model-written Python with your user permissions, not an OS sandbox |

## `sq local guardrails`

`sq local guardrails [OPTIONS]`

Recommend conservative local runtime limits for this machine.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit guardrails as JSON |
| `--repo DIRECTORY` | Repository to include when capping context and concurrency |

## `sq local init`

`sq local init [OPTIONS]`

Initialize a local coding harness for this repository.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repository to tune the harness for [default: .] |
| `--output FILE` | Harness file to write [default: superqode.local.yaml] |
| `--engine TEXT` | Local engine to smoke test |
| `--model TEXT` | Model id to smoke test |
| `--pack TEXT` | Model policy pack for generated harness |
| `--skip-smoke` | Generate the harness without running smoke |
| `--minimal` | Generated harness inherits from coding template |
| `-y, --yes` | Overwrite existing harness file |
| `--json` | Emit summary as JSON |

## `sq local install`

`sq local install [OPTIONS] {ollama, lmstudio, llama.cpp, sglang, vllm, mlx}`

Install a local runtime, then show how to start coding (no model downloads).

| Option | Purpose or constraint |
| --- | --- |
| `--dry-run` | Show the installation plan without running it |
| `--json` | Print the plan as JSON without installing |
| `-y, --yes` | Run the displayed installation without prompting |

## `sq local labs`

`sq local labs [OPTIONS] [LAB]`

Discover local-friendly model labs from models.dev.

| Option | Purpose or constraint |
| --- | --- |
| `--limit INTEGER` | Maximum models to show [default: 12] |
| `--refresh` | Refresh the models.dev cache |
| `--json` | Emit labs or models as JSON |

## `sq local migrate`

`sq local migrate [OPTIONS]`

Dry-run migration plan for prompts, skills, and harnesses.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repository whose prompts, skills, and harnesses should be analyzed [default: .] |
| `--endpoint URL` | Target local/OpenAI-compatible endpoint |
| `--model TEXT` | Target model id |
| `--json` | Emit the migration plan as JSON |

## `sq local models`

`sq local models [OPTIONS] [ENGINE]`

List chat-capable models for local providers.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit models as JSON |

## `sq local optimize`

`sq local optimize [OPTIONS]`

Benchmark candidates and recommend role-specific local model routing.

| Option | Purpose or constraint |
| --- | --- |
| `--endpoint URL` | OpenAI-compatible base URL (default: every running engine the doctor finds) |
| `--model TEXT` | Candidate model id (repeatable) |
| `--role TEXT` | Workflow role to optimize (default: planner, implementer, reviewer, utility). Repeatable. |
| `--repo DIRECTORY` | Repository to size when scoring local model routes |
| `--max-tokens INTEGER` | Max tokens [default: 384] |
| `--api-key TEXT` | Bearer token if the endpoint needs one |
| `--generate PATH` | Write a role-routed harness spec from the recommendations |
| `--name TEXT` | Name for the generated harness [default: local-optimized] |
| `--json` | Emit report as JSON |

## `sq local pack`

`sq local pack [OPTIONS] COMMAND [ARGS]...`

Create and manage project-owned model policy packs.

## `sq local pack init`

`sq local pack init [OPTIONS] [NAME]`

Create a user-owned model policy pack without probing a live model.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Target model id to match |
| `--endpoint URL` | Target endpoint hint |
| `--from-smoke FILE` | Saved `superqode local smoke --json` payload to derive conservative defaults |
| `--output FILE` | Pack YAML path (default: ~/.superqode/model-packs/&lt;name&gt;.yaml) |
| `--force` | Overwrite an existing pack file |
| `--dry-run` | Print the draft without writing it |
| `--json` | Emit the draft as JSON |

## `sq local packs`

`sq local packs [OPTIONS]`

List model policy packs (shipped plus ~/.superqode/model-packs/).

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit packs as JSON |

## `sq local promote`

`sq local promote [OPTIONS] REPORT`

Advanced: explicitly import a passing Mac evaluation into your local registry.

## `sq local search`

`sq local search [OPTIONS] QUERY`

Search the trusted catalog for a model and how to get it.

| Option | Purpose or constraint |
| --- | --- |
| `--hub` | Also search Hugging Face live (trusted publishers) |
| `--gguf` | With --hub: only GGUF (Ollama / llama.cpp) |
| `--mlx` | With --hub: only MLX (Apple Silicon) |
| `--json` | Emit results as JSON |

## `sq local serve`

`sq local serve [OPTIONS] {ollama, lmstudio, llama.cpp, mlx, ds4}`

Start a local model server as a managed background daemon.

| Option | Purpose or constraint |
| --- | --- |
| `-m, --model TEXT` | Model id / weight path (required for mlx/llama.cpp, selects a GGUF for DwarfStar) |
| `-p, --port INTEGER` | Port (default: engine default) |
| `--host TEXT` | Bind host (default: 127.0.0.1) |
| `--ctx INTEGER` | Context window (where the engine supports it) |
| `--kv-cache [auto, f16, q8_0, q4_0]` | KV cache type for Ollama/llama.cpp, quantized caches enable Flash Attention [default: auto] |
| `--no-wait` | Return immediately, do not wait for readiness |
| `--build` | (ds4) Build the ds4-server binary first if missing |
| `--allow-download` | (mlx) Permit downloading the model from Hugging Face if not cached |
| `--vision TEXT` | (ds4) Path to a compatible vision encoder GGUF (passed as --vision FILE) |
| `--ssd-streaming` | (ds4) Enable SSD streaming for large or memory-tight models |
| `--extra TEXT` | Extra flag passed to the server (repeatable) |

## `sq local servers`

`sq local servers [OPTIONS]`

Show the status of every known local server (running, managed, pid).

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit status as JSON |

## `sq local setup`

`sq local setup [OPTIONS] [QUERY]`

Show a TUI-first local model setup path without taking action.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repository to size for context and harness recommendations [default: .] |
| `--json` | Emit the guide as JSON |

## `sq local smoke`

`sq local smoke [OPTIONS]`

Run a non-destructive local coding readiness smoke test.

| Option | Purpose or constraint |
| --- | --- |
| `--engine TEXT` | Local engine id (default: first running server) |
| `--endpoint TEXT` | OpenAI-compatible base URL |
| `--model TEXT` | Model id (default: first served chat model) |
| `--repo DIRECTORY` | Repository to label in the report |
| `--api-key TEXT` | Bearer token if the endpoint needs one |
| `--max-tokens INTEGER` | Max tokens [default: 384] |
| `--json` | Emit report as JSON |

## `sq local start`

`sq local start [OPTIONS]`

Open the terminal with an installed local model and a lightweight native harness.

| Option | Purpose or constraint |
| --- | --- |
| `--engine [ollama, lmstudio, mlx, llama.cpp]` | Select the local inference engine |
| `--model TEXT` | An installed model name or exact ID |
| `--harness [auto, core, silicon, pipy, workbench, rlm]` | Select a harness [default: auto] |
| `--task [code, search, factory]` | Task to perform [default: code] |
| `--preview` | Show the setup without starting a server or session |
| `--json` | Preview the setup as JSON |

## `sq local stop`

`sq local stop [OPTIONS] {ollama, lmstudio, llama.cpp, mlx, ds4}`

Stop a server SuperQode started (adopted servers are left untouched).

## `sq local trending`

`sq local trending [OPTIONS] [QUERY]`

Query the public Hugging Face catalog for trending models. No downloads.

| Option | Purpose or constraint |
| --- | --- |
| `--format [mlx, gguf]` | Kind [default: gguf] |
| `--json` | Return machine-readable JSON |

## `sq local warm`

`sq local warm [OPTIONS] {ollama, lmstudio, llama.cpp, mlx, ds4}`

Preload a local model and report first-token latency.

| Option | Purpose or constraint |
| --- | --- |
| `-m, --model TEXT` | Model id to preload (default: first served model) |
| `--max-tokens INTEGER` | Max tokens [default: 8] |

## `sq models`

`sq models [OPTIONS] [COMMAND] [ARGS]...`

Browse the full models.dev catalog (5000+ models, 130+ providers).

| Option | Purpose or constraint |
| --- | --- |
| `-s, --search TEXT` | Filter by name/id/provider substring |
| `-p, --provider TEXT` | Only this provider id |
| `--cap TEXT` | Capability filter: tools, vision, reasoning, code, long, json |
| `--free` | Only free models ($0 in/out) |
| `--max-price FLOAT` | Max input price ($/1M tokens) |
| `--curated` | Only curated/recommended providers |
| `--sort [provider, price, context]` | Sort [default: provider] |
| `--limit INTEGER` | Max rows (0 = all) [default: 50] |
| `--refresh` | Force-refresh the models.dev catalog |
| `--live` | Query the provider's own /v1/models endpoint (freshest, needs --provider) |
| `--json` | Emit JSON |

## `sq models cached`

`sq models cached [OPTIONS]`

List models in the local Hugging Face cache (largest first).

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq models convert-mlx`

`sq models convert-mlx [OPTIONS] HF_PATH`

Convert a Hugging Face model to MLX (optionally upload to your repo).

| Option | Purpose or constraint |
| --- | --- |
| `--q-bits [4, 8]` | Q bits [default: 8] |
| `--no-quantize` | Convert without quantizing (full precision) |
| `--out PATH` | Output dir |
| `--upload TEXT` | Push to this HF repo (needs write token) |

## `sq models download`

`sq models download [OPTIONS] REPO_ID`

Download a model from the Hugging Face Hub and make it locally usable.

| Option | Purpose or constraint |
| --- | --- |
| `--to [auto, ollama, mlx, transformers]` | Where to make the model usable (auto-detected by default) [default: auto] |
| `--quant TEXT` | GGUF quantization to pick (ollama target) [default: Q4_K_M] |
| `--dir PATH` | Download into this directory |
| `--name TEXT` | Ollama model name to register as |
| `--register / --no-register` | Register GGUF with Ollama (ollama target) [default: register] |
| `-y, --yes` | Skip the size confirmation prompt |

## `sq models hub`

`sq models hub [OPTIONS] [QUERY]`

Search the Hugging Face Hub for downloadable models.

| Option | Purpose or constraint |
| --- | --- |
| `--gguf` | Only GGUF models (Ollama / llama.cpp) |
| `--mlx` | Only MLX models (Apple Silicon) |
| `--sort [downloads, likes, trending_score, created_at]` | Sort [default: downloads] |
| `--limit INTEGER` | Limit [default: 25] |
| `--json` | Emit JSON |

## `sq models providers`

`sq models providers [OPTIONS]`

List every provider in the catalog (curated marked with &#42;).

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq models rm`

`sq models rm [OPTIONS] PATTERN`

Delete cached models whose id contains PATTERN (frees disk).

| Option | Purpose or constraint |
| --- | --- |
| `-y, --yes` | Skip confirmation |

## `sq models show`

`sq models show [OPTIONS] MODEL_REF`

Show details for a model. MODEL_REF is `provider/model` or a model id.

## `sq providers`

`sq providers [OPTIONS] COMMAND [ARGS]...`

Manage BYOK (Bring Your Own Key) providers.

## `sq providers doctor`

`sq providers doctor [OPTIONS] [PROVIDER_ID]`

Show provider configuration status and setup hints.

| Option | Purpose or constraint |
| --- | --- |
| `--live` | Run live local-provider health checks |
| `--json` | Emit JSON |

## `sq providers ds4`

`sq providers ds4 [OPTIONS] {doctor, list, server}`

Manage the local DS4 (DeepSeek V4 / V4.1) server.

| Option | Purpose or constraint |
| --- | --- |
| `--host TEXT` | Override DS4 base URL (else uses DS4_HOST or default) |

## `sq providers guide`

`sq providers guide [OPTIONS] [PROVIDER_ID]`

Show provider setup and model quality labels.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq providers list`

`sq providers list [OPTIONS]`

List available BYOK providers.

| Option | Purpose or constraint |
| --- | --- |
| `--category [us, china, other-labs, model-hosts, local, free]` | Filter by category |
| `--tier [1, 2, local]` | Filter by tier |
| `--configured` | Show only configured providers |

## `sq providers mlx`

`sq providers mlx [OPTIONS] {server, doctor, check, list, models, setup}`

Manage a local mlx_lm.server (the WWDC-blessed MLX stack on Apple Silicon).

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | HF model id (for example mlx-community/...) |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8080] |
| `--extra-arg TEXT` | Extra flag passed through to mlx_lm.server (repeatable) |

## `sq providers models`

`sq providers models [OPTIONS] PROVIDER_ID`

List current models for a provider.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq providers monty`

`sq providers monty [OPTIONS] {check, smoke, setup}`

Manage optional Monty sandboxed Python REPL support.

## `sq providers recommend`

`sq providers recommend [OPTIONS] [TASK]`

Recommend models by task with cost/context/tool labels.

| Option | Purpose or constraint |
| --- | --- |
| `--limit INTEGER` | Maximum recommendations [default: 8] |
| `--json` | Emit JSON |

## `sq providers scan-free`

`sq providers scan-free [OPTIONS]`

Scan known free-tier, starter-credit, ACP, and local inference paths.

| Option | Purpose or constraint |
| --- | --- |
| `--provider TEXT` | Filter by provider id or name |
| `--access [api-key, account, acp, local, routed]` | Filter by access path |
| `--kind [free-tier, monthly-credits, free-models, trial-credits, local]` | Filter by offer type |
| `--live` | Query live model/pricing catalogs instead of only the curated fallback |
| `--source [openrouter, models-dev, litellm]` | Live source to query, repeatable. Defaults to all live sources. |
| `--limit INTEGER` | Maximum live rows [default: 100] |
| `--configured` | Only show offers ready on this machine |
| `--json` | Emit JSON |

## `sq providers show`

`sq providers show [OPTIONS] PROVIDER_ID`

Show details for a specific provider.

## `sq providers smoke`

`sq providers smoke [OPTIONS] PROVIDER_ID`

Run an opt-in local provider smoke check.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Model to check |
| `--run` | Run a real local completion |
| `--prompt TEXT` | Prompt for --run [default: Reply with: ok] |
| `--no-tool-test` | Skip the provider-specific tool-calling probe |
| `--json` | Emit JSON |

## `sq providers test`

`sq providers test [OPTIONS] PROVIDER_ID`

Test connection to a provider.

| Option | Purpose or constraint |
| --- | --- |
| `-m, --model TEXT` | Model to test with |

## `sq pydantic-coder`

`sq pydantic-coder [OPTIONS] COMMAND [ARGS]...`

Install, check or serve the experimental Pydantic Coder ACP agent.

## `sq pydantic-coder chat`

`sq pydantic-coder chat [OPTIONS]`

Chat over ACP with explicit permission prompts.

| Option | Purpose or constraint |
| --- | --- |
| `--project-dir DIRECTORY` | Project dir |
| `--model TEXT` | Advertised provider:model |
| `--resume TEXT` | Resume this project's saved ACP session |

## `sq pydantic-coder doctor`

`sq pydantic-coder doctor [OPTIONS]`

Verify installed packages without downloading or calling a model.

| Option | Purpose or constraint |
| --- | --- |
| `--python PATH` | Interpreter |

## `sq pydantic-coder serve`

`sq pydantic-coder serve [OPTIONS]`

Serve Pydantic Coder over ACP stdio.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Default provider:model |

## `sq pydantic-coder setup`

`sq pydantic-coder setup [OPTIONS]`

Explicitly install the pinned SDKs into a private environment.

| Option | Purpose or constraint |
| --- | --- |
| `--python PATH` | Python in a separate virtual environment |

## `sq runtime`

`sq runtime [OPTIONS] COMMAND [ARGS]...`

Manage the agent runtime backend.

## `sq runtime doctor`

`sq runtime doctor [OPTIONS] [NAME]`

Probe a runtime's optional dependencies and report what loads.

## `sq runtime list`

`sq runtime list [OPTIONS]`

Show installed and available runtimes.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq runtime setup`

`sq runtime setup [OPTIONS]`

Show optional vendor runtime installation and authentication steps.

## `sq superagent`

`sq superagent [OPTIONS] COMMAND [ARGS]...`

Use repository engineers from the current checkout.

| Option | Purpose or constraint |
| --- | --- |
| `--state PATH` | State directory of the running local background engine. [default: (dynamic)] |

## `sq superagent attention`

`sq superagent attention [OPTIONS]`

List pending Factory, Quorum and memory decisions.

## `sq superagent draft`

`sq superagent draft [OPTIONS] AGENT`

Save a one-attempt WorkOrder under .superqode/workorders without starting it.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Task to perform [required] |
| `--check TEXT` | Acceptance command to record without running. [required] |
| `--minutes INTEGER RANGE` | Minutes [default: 10, 1&lt;=x&lt;=60] |
| `--request-id TEXT` | Use the same ID and inputs when retrying. |

## `sq superagent list`

`sq superagent list [OPTIONS]`

List engineers for the current repository.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq superagent preview`

`sq superagent preview [OPTIONS] AGENT`

Inspect bounded SpecMem recall and match reasons without a model call.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Task to perform [required] |
| `--include-role` | Include the engineer’s current responsibility. |

## `sq superagent start`

`sq superagent start [OPTIONS] AGENT`

Start an Ask-mode task on a chosen route. Provider usage may apply.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Task to perform [required] |
| `--harness TEXT` | A harness with session permission controls. [default: core] |
| `--provider TEXT` | Model provider [required] |
| `--model TEXT` | Model identifier [required] |
| `--skip-memory` | Disable SpecMem recall and learning for this task. |
| `--queue` | Save in the project queue without starting it. |
| `--include-role` | Include the engineer’s current responsibility. |
