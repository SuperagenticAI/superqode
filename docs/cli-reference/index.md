# CLI Reference

SuperQode provides a CLI for your portable coding agent harness: coding sessions, runtime management, provider setup, agents, and configuration. This reference documents the available commands, options, and usage patterns.

!!! note "Model names are for reference"
    Model identifiers in command examples and sample output across this reference
    are illustrative and change as providers release new models. Replace them with
    the latest model your provider offers; run `superqode models` for the live catalog.

---

## Command directory

For project engineers, see [Superagents](superagent-commands.md). Use these tables to check the spelling, arguments and options for each command.

- [Sessions, root flags and setup](../command-directory/sessions.md)
- [Models, providers, local inference and agents](../command-directory/models.md)
- [Tools, services, permissions and traces](../command-directory/tools.md)
- [Desk, Quorum, WorkOrders and verification](../command-directory/delivery.md)
- [Factory workflows and operations](../command-directory/factory.md)
- [Harness lifecycle and evaluation](../command-directory/harness.md)
- [Interactive terminal commands](../command-directory/terminal.md)

## Command Structure

```bash
superqode [OPTIONS] COMMAND [ARGS]...
```

!!! tip "Command alias"
    An installed SuperQode release also provides `sq` as an exact shortcut, so
    `sq harness list` and `superqode harness list` run the same command. This
    reference keeps the explicit `superqode` spelling for scripts and agents. If
    another program already provides `sq`, use `superqode` to avoid a `PATH`
    collision.

## Command Group References

| Group | Reference |
| --- | --- |
| `agents` | [Agent Commands](agents-commands.md) |
| `acp` | [ACP Protocol Commands](acp-commands.md) |
| `a2a-keys` | [A2A Keys Commands](a2a-keys-commands.md) |
| `auth` | [Auth Commands](auth-commands.md) |
| `benchmark` | [Benchmark Commands](benchmark-commands.md) |
| `codex` | [Codex Command](codex-command.md) |
| `config` | [Config Commands](config-commands.md) |
| `connect` | [Connect Commands](connect-commands.md) |
| `daemon` | [Daemon Command](daemon-command.md) |
| `doctor` | [Doctor Command](doctor-command.md) |
| `factory` | [Factory Commands](factory-commands.md) |
| `harness` | [Harness Commands](harness-commands.md) |
| `gauge` | [Gauge Commands](gauge-commands.md) |
| `hub` | [Hub Commands](hub-commands.md) |
| `init` | [Init Commands](init-commands.md) |
| `local` | [Local Commands](local-commands.md) |
| `mcp` | [MCP Command](mcp-command.md) |
| `memory` | [Memory Commands](memory-commands.md) |
| `models` | [Models Commands](models-commands.md) |
| `optimize` | [Jev Tool Routing Commands](optimize-commands.md) |
| `plugins` | [Plugins Commands](plugins-commands.md) |
| `policy` | [Policy Commands](policy-commands.md) |
| `profiles` | [Profiles and Tools Commands](profiles-commands.md) |
| `providers` | [Provider Commands](provider-commands.md) |
| `pydantic-coder` | [Pydantic Coder Commands](pydantic-coder-commands.md) |
| `desk` | [Project Desk](desk-commands.md) |
| `quorum` | [Quorum Commands](quorum-commands.md) |
| `runtime` | [Runtime Commands](runtime-commands.md) |
| `sandbox` | [Sandbox Commands](sandbox-commands.md) |
| `serve` | [Serve Commands](serve-commands.md) |
| `sessions` | [Sessions Commands](sessions-commands.md) |
| `share` | [Share Commands](share-commands.md) |
| `skillopt` | [SkillOpt Commands](skillopt-commands.md) |
| `skills` | [Skills Commands](skills-commands.md) |
| `tools` | [Tools Commands](tools-commands.md) |
| `theme` | [Theme Commands](theme-commands.md) |
| `trace` | [Trace Commands](trace-commands.md) |
| `trust` | [Trust Commands](trust-commands.md) |
| `update` | [Update Command](update-command.md) |
| `verify` | [Verify Command](verify-commands.md) |
| `websearch` | [Web Search Commands](websearch-commands.md) |
| `work` | [WorkOrder Commands](work-commands.md) |

### Global Options

| Option | CLI | Description |
|--------|-----|-------------|
| `--version` | superqode | Show version and exit |
| `--help` | superqode | Show help message and exit |
| `--tui` | superqode | Force the Textual TUI (default) |
| `-p`, `--print` | superqode | Run one headless coding task and print the response |
| `--mode json` | superqode | Run one headless task and emit structured JSON |
| `--mode jsonl` | superqode | Emit ordered, flushed progress events and a final result as JSON Lines |
| `--continue` | superqode | Continue the latest non-archived session in this project |
| `--debug` | superqode | Write redacted diagnostics to `.superqode/logs/debug.log` |
| `--log-file` | superqode | Choose a private diagnostic log file; implies `--debug` |
| `--harness` | superqode | Select `core` (default), `workbench`, or a HarnessSpec path |
| `--profile` | superqode | Select a legacy task profile such as `plan` or `review` |
| `--provider` | superqode | Override provider for headless mode |
| `--model` | superqode | Override model for headless mode |
| `--resume` | superqode | Reopen a stored session interactively, or continue it with a headless prompt |
| `--fork` | superqode | Fork a stored session interactively, or continue the fork with a headless prompt |
| `--approval-mode` | superqode | Set the TUI or supported headless approval policy: `ask`, `auto`, or `deny` |
| `--interaction-mode` | superqode | Set the startup TUI interaction mode: `build` or `plan` |
| `--theme`, `--use-theme` | superqode | Select a palette, light/dark pair, or explicit JSON path for this launch |
| `--changes` | superqode | Control post-run change output: `summary`, `files`, `diff`, or `none` |

### Headless SuperQode

Use `superqode` directly for one-shot coding harness tasks:

```bash
superqode doctor
superqode -p "summarize this repository"
superqode -p --harness workbench "use the full native toolset"
superqode -p --changes files "make the small docs fix"
superqode -p --changes none "answer without a change footer"
superqode --mode json --profile plan "plan the auth refactor"
superqode -p --resume abc123 "continue from the last turn"
superqode --continue -p "continue the most recent task"
superqode --mode jsonl "review this repository"
superqode -p --fork abc123 "try a safer implementation"
```

Root options can sit before or after the prompt. These three lines run the same
task. Releases before this change read the options only in the first two forms,
so put them before the prompt when you need to support an older install:

```bash
superqode --provider doubleword --model Amazon-FMR/Ergo --approval-mode auto -p "summarize this repository"
superqode -p --provider doubleword --model Amazon-FMR/Ergo --approval-mode auto "summarize this repository"
superqode -p "summarize this repository" --provider doubleword --model Amazon-FMR/Ergo --approval-mode auto
```

Only SuperQode's own root options are moved. Subcommands such as
`superqode providers models doubleword` and `superqode connect byok ...` are
never rewritten, and everything after a bare `--` stays part of the prompt.

Continuation restores the saved connection; explicit provider and model
selections still take precedence. The saved runtime overrides general defaults
unless `--runtime` is supplied. Headless forks support native SuperQode and
Codex CLI sessions: native history is copied into a branch, while Codex creates
a separate native thread. Other backends require their own fork command and
produce setup guidance rather than a partial local copy.

For an unattended task, `--approval-mode` applies to supported host permission
adapters. `ask` stops when consent is required and reports `needs_approval`;
`auto` approves otherwise permitted requests while retaining deny rules and
profile restrictions; `deny` blocks tool access. The choice applies to this
invocation, so continuation needs an explicit choice again. For example:

```bash
superqode -p --connect codex --approval-mode auto "make the requested small edit"
superqode -p --continue --approval-mode auto "verify the previous edit"
```

Custom HarnessSpecs own their permission policy, and runtimes that cannot
enforce the selected mode reject the option before starting a task. Vendor
CLI modes are projected to the vendor's own flags when supported. Codex
cannot enforce every host deny rule through its approval protocol; it refuses
such policies and directs you to a governed runtime or managed requirements.

Profiles:

| Profile | Purpose |
|---------|---------|
| `build` | Full-access implementation work |
| `plan` | Read-only planning; shell requires approval and is denied in headless mode |
| `review` | Read-only code review |

Inspect the tools and permissions for a profile:

```bash
superqode profiles list
superqode tools list --profile build
superqode tools list --profile plan --json
```

`repo_search` is available in coding profiles for broad codebase exploration. It combines ranked file matches, literal content matches, and symbol matches into one compact tool result.

Headless runs keep output clean by default. SuperQode prints the model response and then a compact change footer like `Changes: 2 files (+18 -3)` when the agent modified the workspace. Use `--changes files` to show the file list, `--changes diff` to show the patch, or `--changes none` to hide the footer.

Model selection respects explicit flags and environment variables, model-aware
harness targets, and saved session connections. Otherwise it uses a saved
configured connection, a provider with a configured credential, or an installed
model discovered from a running local server. With no configured model,
headless mode stops with setup guidance. `superqode doctor --json` reports the
same default selection. A configured credential is not proof that inference
will succeed; doctor does not generate text or execute agent tools.

In `json` mode, stdout contains one result or error object. In `jsonl` mode,
every line is a JSON object with `type`, `sequence` and `timestamp`. Records
include `superqode.session_start`, `superqode.runtime_start`, native
`superqode.tool_start`/`superqode.tool_end`, `superqode.progress`, and a terminal
`superqode.result` or `superqode.error`. This is a lifecycle event stream;
model text is delivered in the final result. External runtimes currently
report final results, while custom harnesses can also report normalized
`superqode.harness_event` records. Tool arguments, tool output and extended
reasoning are omitted from the diagnostic stream.

Dependency output belongs on stderr. Public errors include `error_code` and a
safe `error` message, without raw SDK request payloads. Debug logs are local
and redacted, with owner-only file permissions on POSIX systems. Windows
access depends on the directory's ACL; Python's file mode only controls the
read-only flag there. See [Python's permission documentation](https://docs.python.org/3.13/library/os.html#os.chmod).
Logs can still contain developer context; review them before sharing.

Session commands:

```bash
superqode sessions list
superqode sessions tree
superqode sessions show abc123
superqode sessions export abc123 --format markdown --output session.md
```

Code Factory routing and lineage:

```bash
superqode factory routes
superqode factory mode no-subscription
superqode factory switch-model ollama/qwen3-coder
superqode factory switch-harness review
superqode factory fork-model --model local/deepseek-coder --role coder
superqode factory lineage
```

Durable WorkOrders:

```bash
superqode work create "Implement and review the change" --repo . --queue
superqode work worker --id builder-01 --concurrency 2
superqode work watch work_...
superqode work check work_...
superqode work prepare work_...
superqode work diff work_...
superqode work approve work_... --actor maintainer
superqode work merge work_... --actor maintainer --cleanup
```

Portable session handoff:

```bash
superqode share create abc123
superqode share export abc123 --format markdown --output session.md
superqode share import .superqode/shares/share-abc123.superqode-share.json --session-id imported
superqode share list --json
superqode share revoke share-abc123.superqode-share.json
```

Project trust:

```bash
superqode trust status
superqode trust status --json
superqode trust doctor
superqode trust yes
superqode trust no
```

Plugin manifests and local plugin packages:

```bash
superqode plugins list
superqode plugins list --all --json
superqode plugins show my-plugin
superqode plugins validate .superqode/plugins/my-plugin/plugin.json
superqode plugins doctor
superqode trust yes
superqode plugins add ./my-plugin
superqode plugins disable my-plugin
superqode plugins enable my-plugin
```

Agent memory:

```bash
superqode memory status
superqode memory providers
superqode memory doctor
superqode memory remember "Use pnpm in this repo; do not use npm" --kind preference --tag tooling
superqode memory search "package manager"
superqode memory search "auth requirements" --provider specmem
superqode memory search "release checklist" --provider mem0
superqode memory search "release checklist" --provider cognee
superqode memory search "release checklist" --provider supermemory
superqode memory forget <id>
superqode memory export --provider local --output memory.json
```

`local` is the default provider. `specmem`, `mem0`, `cognee`, and
`supermemory` are opt-in providers configured under `memory.providers` in
`superqode.yaml`.

Skills and tool inspection:

```bash
superqode skills optimize review --harness harness.yaml --tasks eval-tasks.yaml --live
superqode skillopt check --baseline baseline/SKILL.md --candidate staged/best_skill.md
superqode tools list --profile build
```

Provider and model guidance:

```bash
superqode providers doctor openai --json
superqode providers guide openai
superqode providers guide ds4
superqode providers recommend coding
superqode providers recommend local
superqode providers recommend large-context --json
superqode providers scan-free --live --source openrouter
superqode -p --provider ds4 --model deepseek-v4-flash "summarize this repo"
# Attach an image in the TUI or Mac app (or use view_image on a server started with --vision)
superqode -p --provider ds4 --model deepseek-v4.1-flash "inspect this repository"
```

For DS4, start `ds4-server` separately and point SuperQode at its OpenAI-compatible endpoint with `DS4_HOST` if it is not running on `http://127.0.0.1:8000/v1`.

In the TUI, use `Ctrl+K` for the command palette or type `:status`, `:harness`, `:providers`, `:providers free --live openrouter`, `:recommend coding`, `:sandbox`, `:factory`, `:switchboard`, `:tree`, `:share`, `:trust`, `:plugins`, and `:benchmark`. Use `Ctrl+1` to open the persistent Harness sidebar tab.

Benchmark harness:

```bash
superqode benchmark run tasks.json --target superqode --target opencode --target pi --target deepagents
```

Build and understand a harness (no hand-written YAML):

```bash
superqode harness wizard                              # interactive builder
superqode harness explain --spec harness.yaml         # plain-English summary
superqode harness list-templates                      # model-family starters
```

Harness event graph:

```bash
superqode harness doctor --spec harness.yaml
superqode harness events <run-id>
superqode harness graph <run-id>
superqode harness graph <run-id> --json
```

Sandbox capability profiles:

```bash
superqode -p --sandbox read-only "review this repository"
superqode -p --sandbox no-shell "make a small docs edit"
superqode -p --sandbox git-worktree "try an isolated implementation"
superqode -p --sandbox docker "run tests in a container-isolated profile"
superqode -p --sandbox e2b "validate this patch in a remote sandbox profile"
superqode -p --sandbox daytona "prototype this change remotely"
superqode -p --sandbox modal "run a cloud sandbox validation"
superqode -p --sandbox vercel "run in a Vercel Sandbox profile"
superqode -p --sandbox runloop "validate in a Runloop devbox profile"
superqode -p --sandbox agentcore "validate in an AgentCore Code Interpreter profile"
superqode -p --sandbox langsmith "validate in a LangSmith sandbox profile"
```

Sandbox execution providers:

```bash
superqode sandbox doctor
superqode sandbox doctor e2b --json
superqode sandbox run docker --image python:3.12 -- pytest -q
superqode sandbox run e2b -- "pytest -q"
```

`docker` uses the local Docker CLI. `e2b`, `daytona`, `modal`, `runloop`, `agentcore`, and `langsmith` use optional Python SDKs when installed and authenticated. `vercel` uses the Vercel Sandbox CLI and token/OIDC authentication.

Remote control and harness serving:

```bash
superqode daemon --check
superqode daemon
superqode mcp --dir ./harnesses
superqode mcp --http --port 8765
```

---

## Command Groups

<div class="grid cards" markdown>

-   **Config Commands (superqode config)**

    ---

    Configuration management commands for viewing, validating, and modifying settings.

    [:octicons-arrow-right-24: Config Commands](config-commands.md)

-   **Provider Commands (superqode providers)**

    ---

    Commands for managing BYOK providers, testing connections, and listing available models.

    [:octicons-arrow-right-24: Provider Commands](provider-commands.md)

-   **Agents Commands (superqode agents)**

    ---

    Commands for listing, showing, and managing ACP coding agents.

    [:octicons-arrow-right-24: Agents Commands](agents-commands.md)

-   **Auth Commands (superqode auth)**

    ---

    Show authentication and security information for providers and agents.

    [:octicons-arrow-right-24: Auth Commands](auth-commands.md)


-   **Init Commands**

    ---

    Initialize SuperQode configuration for a project.

    [:octicons-arrow-right-24: Init Commands](init-commands.md)

-   **Connect Commands (superqode connect)**

    ---

    Connect to ACP agents, BYOK providers, local models, or self-contained runtimes.

    [:octicons-arrow-right-24: Connect Commands](connect-commands.md)

-   **Skills Commands (superqode skills)**

    ---

    Optimize project skills through staged eval-gated runs.

    [:octicons-arrow-right-24: Skills Commands](skills-commands.md)

-   **SkillOpt Commands (superqode skillopt)**

    ---

    Export SkillOpt-style workspaces and check bounded skill edits.

    [:octicons-arrow-right-24: SkillOpt Commands](skillopt-commands.md)

-   **Tools Commands (superqode tools)**

    ---

    Inspect builtin tools available to each harness profile.

    [:octicons-arrow-right-24: Tools Commands](tools-commands.md)

-   **Daemon Command (superqode daemon)**

    ---

    Run chat-channel remote control for long agent sessions.

    [:octicons-arrow-right-24: Daemon Command](daemon-command.md)

-   **MCP Command (superqode mcp)**

    ---

    Expose harness workflows as MCP tools.

    [:octicons-arrow-right-24: MCP Command](mcp-command.md)

-   **Model Commands (superqode models)**

    ---

    Browse 5000+ models from 130+ providers; search, download, and convert models.

    [:octicons-arrow-right-24: Model Commands](models-commands.md)

-   **Plugin Commands (superqode plugins)**

    ---

    Install, enable, disable, and validate plugin manifests.

    [:octicons-arrow-right-24: Plugin Commands](plugins-commands.md)

-   **Memory Commands (superqode memory)**

    ---

    Store and search agent memory across local and hosted providers.

    [:octicons-arrow-right-24: Memory Commands](memory-commands.md)

-   **Session Commands (superqode sessions)**

    ---

    List, inspect, export, and delete stored sessions.

    [:octicons-arrow-right-24: Session Commands](sessions-commands.md)

-   **Factory Commands (superqode factory)**

    ---

    Switch models, harnesses, and routes while preserving session graph lineage.

    [:octicons-arrow-right-24: Factory Commands](factory-commands.md)

-   **WorkOrder Commands (superqode work)**

    ---

    Schedule dependency-aware harness work with leases, evidence, checks, and decisions.

    [:octicons-arrow-right-24: WorkOrder Commands](work-commands.md)

-   **Share Commands (superqode share)**

    ---

    Create, import, and manage portable session artifacts.

    [:octicons-arrow-right-24: Share Commands](share-commands.md)

-   **Trust Commands (superqode trust)**

    ---

    Manage per-project trust for plugins and MCP operations.

    [:octicons-arrow-right-24: Trust Commands](trust-commands.md)

-   **Sandbox Commands (superqode sandbox)**

    ---

    Inspect sandbox providers and run commands in isolation.

    [:octicons-arrow-right-24: Sandbox Commands](sandbox-commands.md)

-   **Runtime Commands (superqode runtime)**

    ---

    List runtime backends and probe dependency readiness.

    [:octicons-arrow-right-24: Runtime Commands](runtime-commands.md)

</div>

---

## Quick Command Reference

### Session And Memory Commands

| Command | Description |
|---------|-------------|
| `superqode sessions list` | List saved sessions |
| `superqode sessions tree` | Show session branches and forks |
| `superqode factory routes` | List Code Factory routing presets |
| `superqode factory switch-model <provider/model>` | Record model/provider movement on a session |
| `superqode factory switch-harness <name>` | Record harness movement on a session |
| `superqode work create <goal> --queue` | Create and queue durable multi-harness work |
| `superqode work run <work-id>` | Execute dependency-ready WorkOrder tasks |
| `superqode work worker [work-id]` | Run a persistent terminal-first WorkOrder worker |
| `superqode work watch <work-id>` | Watch tasks, leases, gates, evidence, and events live |
| `superqode work check <work-id>` | Run deterministic WorkOrder acceptance commands |
| `superqode work prepare <work-id>` | Build and conflict-check the integration candidate |
| `superqode work merge <work-id>` | Apply the exact approved candidate safely |
| `superqode share create <session-id>` | Create a portable local session artifact |
| `superqode memory status` | Show memory provider status |
| `superqode memory remember "..."` | Store an explicit project fact or preference |

### Config Commands

| Command | Description |
|---------|-------------|
| `superqode config init` | Create `superqode.yaml` in the current directory (recommended) |
| `superqode config init --force` | Initialize config (overwrite if present) |
| `superqode harness wizard` | Build a harness spec interactively (no hand-written YAML) |
| `superqode harness init qwen-coding` | Create a harness spec from a model-family template |
| `superqode harness explain --spec <file>` | Explain in plain English what a harness lets the model do |
| `superqode harness validate --spec <file>` | Validate a harness spec |

The full `harness` command group (wizard, init, explain, compile, diff, run, runs, events, replay, inbox, worker, and more) is documented in [Harness Commands](harness-commands.md).

The full `local` command group (init, doctor, search, serve, servers, stop, models, warm, smoke, bench, labs, packs, optimize, guardrails) is documented in [Local Commands](local-commands.md).

### Provider Commands

| Command | Description |
|---------|-------------|
| `superqode providers list` | List available providers |
| `superqode providers show PROVIDER` | Show provider details |
| `superqode providers test PROVIDER` | Test provider connection |
| `superqode providers mlx ACTION` | Manage MLX models |

### Harness Commands

| Command | Description |
|---------|-------------|
| `superqode harness list` | List selectable harnesses and continuity states |
| `superqode harness current` | Show the effective project harness |
| `superqode harness list-templates` | List built-in harness templates |
| `superqode harness list-backends` | List harness runtime backends |
| `superqode harness import-agent <agent.yaml>` | Compile concise SuperQode agent spec to a harness |
| `superqode harness import-omnigent <agent.yaml>` | Convert an Omnigent agent spec to a SuperQode harness |
| `superqode harness inspect --spec <file>` | Show resolved harness policy |
| `superqode harness compile --spec <file>` | Compile effective harness settings |
| `superqode harness diff old.yaml new.yaml` | Compare two harness specs |
| `superqode harness runs` | List persisted harness runs |
| `superqode harness events <run-id>` | Show normalized run events |
| `superqode harness graph <run-id>` | Show event graph |
| `superqode harness evidence <run-id>` | Show run evidence receipt |
| `superqode harness replay <run-id>` | Replay or inspect a prior run |
| `superqode harness observability status` | Show local and optional external sink status |
| `superqode harness observability export <run-id>` | Export JSONL and OTEL-shaped trace artifacts |
| `superqode harness fork <run-id>` | Fork persisted run context |
| `superqode skills optimize <skill>` | Optimize a markdown skill with GEPA against harness eval tasks |

---

## Skill Commands

Optimize a markdown skill with GEPA and stage the result for review:

```bash
superqode skills optimize review \
  --engine gepa \
  --harness harness.yaml \
  --tasks eval-tasks.yaml \
  --live \
  --max-metric-calls 20
```

Install the optional dependency with `uv tool install "superqode[optimization]"`.
The command writes `staged/best_skill.md` and a report; it does not overwrite
the live skill. See [Skill Optimization](../advanced/skill-optimization.md).

---

## TUI Commands

When running the interactive TUI (`superqode`), prefix commands with `:`:

| TUI Command | Description |
|-------------|-------------|
| `:connect` or `:c` | Interactive connection picker (recommended) |
| `:connect acp opencode` | Connect directly to ACP agent |
| `:connect byok <provider> <model>` | Connect directly to BYOK provider |
| `:connect local <provider> <model>` | Connect directly to local model |
| `:plan <task>` | Ask for a plan only without native tool execution |
| `:plan approve` | Execute the last planned request with tools enabled |
| `:plan edit [task]` | Edit the pending planned request before execution |
| `:plan reject` | Clear the pending planned request |
| `:disconnect` | Disconnect current session |
| `:status` | Show session status |
| `:help` | Show help |
| `:quit` | Exit SuperQode |

---

## Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Execution error, unavailable runtime, or findings detected |
| `2` | Invalid usage, schema validation failure, or unmet rubric |
| `130` | Interrupted (Ctrl+C) |

---

## Environment Variables

| Variable | Description |
|----------|-------------|
| `ANTHROPIC_API_KEY` | Anthropic API key |
| `OPENAI_API_KEY` | OpenAI API key |
| `GOOGLE_API_KEY` | Google AI API key |
| `DEEPSEEK_API_KEY` | Deepseek API key |
| `GROQ_API_KEY` | Groq API key |
| `OPENROUTER_API_KEY` | OpenRouter API key |

---

## Detailed Command Reference

For detailed documentation of each command group:

- [Optimization Story](../advanced/optimization.md) - Choosing the right optimization layer
- [Config Commands](config-commands.md) - Configuration management
- [Provider Commands](provider-commands.md) - Provider management
- [Agents Commands](agents-commands.md) - ACP agent management
- [A2A Keys Commands](a2a-keys-commands.md) - API keys for a hosted A2A agent
- [Auth Commands](auth-commands.md) - Authentication and security
- [Web Search Commands](websearch-commands.md) - Web search provider and keys
- [Init Commands](init-commands.md) - Project initialization
- [Connect Commands](connect-commands.md) - Connection profiles and direct connect
- [Model Commands](models-commands.md) - Model catalog browsing and management
- [Plugin Commands](plugins-commands.md) - Plugin lifecycle management
- [Memory Commands](memory-commands.md) - Agent memory operations
- [Session Commands](sessions-commands.md) - Session listing and inspection
- [Factory Commands](factory-commands.md) - Model, harness, and route lineage
- [WorkOrder Commands](work-commands.md) - Durable task scheduling, evidence, and decisions
- [Gauge Commands](gauge-commands.md) - Emit and check Agent Quality Records
- [Quorum Commands](quorum-commands.md) - Cross-model review with installed native CLIs
- [Verify Command](verify-commands.md) - Standalone SuperGauge real-app verification
- [Share Commands](share-commands.md) - Portable session artifact management
- [Trust Commands](trust-commands.md) - Project trust management
- [Update Command](update-command.md) - Upgrade SuperQode to the latest release
- [Sandbox Commands](sandbox-commands.md) - Sandbox provider diagnostics
- [Runtime Commands](runtime-commands.md) - Runtime backend inspection
