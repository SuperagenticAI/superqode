# Tools and services CLI options

Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.

## `sq a2a-keys`

`sq a2a-keys [OPTIONS] COMMAND [ARGS]...`

Issue, inspect, and revoke A2A agent API keys.

## `sq a2a-keys credits`

`sq a2a-keys credits [OPTIONS] COMMAND [ARGS]...`

Manage hosted skill entitlements independently of signed keys.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Authoritative hosted credit database [required] |

## `sq a2a-keys credits grant`

`sq a2a-keys credits grant [OPTIONS] CUSTOMER`

Add credits and set CUSTOMER's explicit skill entitlement.

| Option | Purpose or constraint |
| --- | --- |
| `--credits INTEGER RANGE` | Allowance [x&gt;=0, required] |
| `--skill TEXT` | Skills [required]. Repeatable. |
| `--days INTEGER RANGE` | Days [default: 30, 1&lt;=x&lt;=365] |
| `--max-parallel INTEGER RANGE` | Max parallel [default: 1, 1&lt;=x&lt;=64] |

## `sq a2a-keys credits reconcile`

`sq a2a-keys credits reconcile [OPTIONS] CUSTOMER JOB`

Settle an uncertain JOB after externally verifying its outcome.

| Option | Purpose or constraint |
| --- | --- |
| `--charged INTEGER RANGE` | Charged [x&gt;=0, required] |
| `--reason TEXT` | Reason to record with the decision [required] |

## `sq a2a-keys credits show`

`sq a2a-keys credits show [OPTIONS] CUSTOMER`

Inspect available credits and outstanding reservations.

## `sq a2a-keys issue`

`sq a2a-keys issue [OPTIONS] CUSTOMER`

Mint a key for CUSTOMER.

| Option | Purpose or constraint |
| --- | --- |
| `--tier TEXT` | Tier recorded in the key [default: trial] |
| `--days INTEGER` | How long the key is valid [default: 30] |
| `--test-key` | Mint a sqk_test_ key instead of sqk_live_ |
| `--secret TEXT` | Signing secret (or set SUPERQODE_A2A_KEY_SECRET) |

## `sq a2a-keys secret`

`sq a2a-keys secret [OPTIONS]`

Print a new signing secret to set as SUPERQODE_A2A_KEY_SECRET.

## `sq a2a-keys status`

`sq a2a-keys status [OPTIONS]`

Show whether this environment can issue and verify keys.

| Option | Purpose or constraint |
| --- | --- |
| `--secret TEXT` | Signing secret (or set SUPERQODE_A2A_KEY_SECRET) |

## `sq a2a-keys verify`

`sq a2a-keys verify [OPTIONS] KEY`

Check whether KEY would be accepted right now.

| Option | Purpose or constraint |
| --- | --- |
| `--secret TEXT` | Signing secret (or set SUPERQODE_A2A_KEY_SECRET) |

## `sq daemon`

`sq daemon [OPTIONS]`

Run the SuperQode channel daemon (Telegram, Slack, Discord).

| Option | Purpose or constraint |
| --- | --- |
| `--telegram / --no-telegram` | Start only the named channels (combinable), --no-telegram excludes it |
| `--slack / --no-slack` | Start only the named channels (combinable), --no-slack excludes it |
| `--discord / --no-discord` | Start only the named channels (combinable), --no-discord excludes it |
| `--config PATH` | Channels config file (default ~/.superqode/channels.yaml) |
| `--check` | Validate configuration and tokens, then exit |

## `sq mcp`

`sq mcp [OPTIONS] [COMMAND] [ARGS]...`

Expose SuperQode harnesses over MCP (stdio by default).

| Option | Purpose or constraint |
| --- | --- |
| `--http` | Serve over streamable HTTP instead of stdio |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8765] |
| `--dir TEXT` | Directory of harness specs |

## `sq mcp list`

`sq mcp list [OPTIONS]`

Inspect shared MCP configuration, credentials are omitted.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Configuration file |
| `--cwd DIRECTORY` | Working directory [default: .] |
| `--connect` | Connect enabled servers and inspect live state. |

## `sq mcp login`

`sq mcp login [OPTIONS] SERVER`

Login one configured MCP server.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Configuration file |
| `--cwd DIRECTORY` | Working directory [default: .] |

## `sq mcp logout`

`sq mcp logout [OPTIONS] SERVER`

Logout one configured MCP server.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Configuration file |
| `--cwd DIRECTORY` | Working directory [default: .] |

## `sq mcp reconnect`

`sq mcp reconnect [OPTIONS] SERVER`

Reconnect one configured MCP server.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Configuration file |
| `--cwd DIRECTORY` | Working directory [default: .] |

## `sq memory`

`sq memory [OPTIONS] COMMAND [ARGS]...`

Manage SuperQode agent memory.

## `sq memory doctor`

`sq memory doctor [OPTIONS]`

Check memory provider readiness.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq memory export`

`sq memory export [OPTIONS]`

Export memory provider data as JSON.

| Option | Purpose or constraint |
| --- | --- |
| `--provider TEXT` | Memory provider: local, specmem, mem0, cognee, or supermemory [default: local] |
| `-o, --output PATH` | Write JSON to file |

## `sq memory forget`

`sq memory forget [OPTIONS] MEMORY_ID`

Delete a local memory by id or unique prefix.

## `sq memory providers`

`sq memory providers [OPTIONS]`

List built-in memory providers and readiness.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq memory remember`

`sq memory remember [OPTIONS] TEXT`

Store an explicit local memory.

| Option | Purpose or constraint |
| --- | --- |
| `--kind TEXT` | Memory kind: preference, project, decision, procedure, note [default: note] |
| `--scope TEXT` | Memory scope: user, project, team [default: project] |
| `--tag TEXT` | Tag to attach. Repeatable. |

## `sq memory search`

`sq memory search [OPTIONS] QUERY`

Search memory.

| Option | Purpose or constraint |
| --- | --- |
| `--provider TEXT` | Memory provider: local, specmem, mem0, cognee, or supermemory [default: local] |
| `--limit INTEGER` | Limit [default: 8] |
| `--json` | Emit JSON |

## `sq memory status`

`sq memory status [OPTIONS]`

Show memory provider status.

| Option | Purpose or constraint |
| --- | --- |
| `--provider TEXT` | Memory provider: local, specmem, mem0, cognee, or supermemory [default: local] |
| `--json` | Emit JSON |

## `sq optimize`

`sq optimize [OPTIONS] COMMAND [ARGS]...`

SystemOne Tool Routing for local coding harnesses.

| Option | Purpose or constraint |
| --- | --- |
| `--decision-provider [typesafe, google, openai]` | Decision engine, API usage is billed separately |
| `--decision-model TEXT` | Decision model ID, independent of the coding model |
| `--reviewed-policy` | Acknowledge that the selected provider/model policy has been evaluated before enforcement. |

## `sq optimize bench`

`sq optimize bench [OPTIONS]`

Run the local labeled SystemOne Tool Routing benchmark.

| Option | Purpose or constraint |
| --- | --- |
| `--threshold FLOAT RANGE` | Threshold [default: 0.3, 0.0&lt;=x&lt;=1.0] |
| `--json` | Emit machine-readable results |

## `sq optimize disable`

`sq optimize disable [OPTIONS] [HARNESSES]...`

Remove selected managed launchers, or all launchers when omitted.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit machine-readable output |

## `sq optimize doctor`

`sq optimize doctor [OPTIONS] [HARNESS]`

Detect harnesses and show their integration method.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit machine-readable output |

## `sq optimize enable`

`sq optimize enable [OPTIONS] [HARNESSES]...`

Create managed &#42;-jev launchers without changing harness configuration.

| Option | Purpose or constraint |
| --- | --- |
| `--provider [openai, anthropic, google, xai]` | Provider for selected harnesses |
| `--model TEXT` | Model id, required for Pi and Google OpenCode |
| `--mode [shadow, enforce]` | Mode [default: shadow] |
| `--threshold FLOAT RANGE` | Threshold [default: 0.3, 0.0&lt;=x&lt;=1.0] |
| `--bin-dir DIRECTORY` | Launcher directory (default: ~/.local/bin) |
| `--json` | Emit machine-readable output |

## `sq optimize env`

`sq optimize env [OPTIONS] HARNESS`

Print the ephemeral launch configuration without starting anything.

| Option | Purpose or constraint |
| --- | --- |
| `--provider [openai, anthropic, google, xai]` | Model provider |
| `--port INTEGER RANGE` | Port [default: 8787, 1&lt;=x&lt;=65535] |
| `--model TEXT` | Model id (required by Pi) |
| `--json` | Return machine-readable JSON |

## `sq optimize mcp`

`sq optimize mcp [OPTIONS]`

Run SystemOne Tool Routing as a local MCP server over stdio.

## `sq optimize run`

`sq optimize run [OPTIONS] HARNESS [HARNESS_ARGS]...`

Start the local gateway and run HARNESS, pass harness flags after --.

| Option | Purpose or constraint |
| --- | --- |
| `--provider [openai, anthropic, google, xai]` | Upstream model provider |
| `--model TEXT` | Model id (required by Pi) |
| `--upstream TEXT` | Override the provider API origin |
| `--mode [shadow, enforce]` | Mode [default: shadow] |
| `--threshold FLOAT RANGE` | Threshold [default: 0.3, 0.0&lt;=x&lt;=1.0] |
| `--port INTEGER RANGE` | Gateway port, 0 chooses a free port [default: 0, 0&lt;=x&lt;=65535] |

## `sq optimize setup`

`sq optimize setup [OPTIONS] [HARNESS]`

Check local readiness and print non-persistent launch commands.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Model id used to validate the Pi adapter |
| `--threshold FLOAT RANGE` | Threshold [default: 0.3, 0.0&lt;=x&lt;=1.0] |
| `--no-live` | Skip the one-call decision connectivity check |
| `--json` | Emit machine-readable output |

## `sq optimize status`

`sq optimize status [OPTIONS]`

Show managed Jev launcher configuration and file health.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit machine-readable output |

## `sq optimize uninstall`

`sq optimize uninstall [OPTIONS]`

Remove every managed Jev launcher and its non-secret preferences.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit machine-readable output |

## `sq optimize verify`

`sq optimize verify [OPTIONS] HARNESS`

Verify the local adapter and decision-provider path for HARNESS.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Model id required to validate the Pi adapter |
| `--threshold FLOAT RANGE` | Threshold [default: 0.3, 0.0&lt;=x&lt;=1.0] |
| `--json` | Emit machine-readable output |

## `sq plugins`

`sq plugins [OPTIONS] COMMAND [ARGS]...`

Inspect SuperQode plugin manifests.

## `sq plugins add`

`sq plugins add [OPTIONS] SOURCE`

Install a local plugin directory or plugin.json.

## `sq plugins disable`

`sq plugins disable [OPTIONS] PLUGIN_ID`

Disable a plugin id for this project.

## `sq plugins doctor`

`sq plugins doctor [OPTIONS] [PATH]`

Validate all discoverable plugin manifests, or one path.

| Option | Purpose or constraint |
| --- | --- |
| `--runtime` | Trust-gated import and activation check for discovered extensions |

## `sq plugins enable`

`sq plugins enable [OPTIONS] PLUGIN_ID`

Enable a plugin id for this project.

## `sq plugins list`

`sq plugins list [OPTIONS]`

List discoverable plugins.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |
| `--all` | Include disabled plugins |

## `sq plugins show`

`sq plugins show [OPTIONS] PLUGIN_ID`

Show one plugin manifest.

## `sq plugins validate`

`sq plugins validate [OPTIONS] PATH`

Validate a plugin manifest file.

## `sq policy`

`sq policy [OPTIONS] COMMAND [ARGS]...`

Explain contextual policy and credential-safe execution controls.

## `sq policy explain`

`sq policy explain [OPTIONS] {request, response, tool_call, tool_result, promotion}`

Explain a read-only projected policy decision.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repo [default: .] |
| `--tool TEXT` | Tool |
| `--tool-group TEXT` | Tool group |
| `--host TEXT` | Host |
| `--risk TEXT` | Risk |
| `--provider TEXT` | Model provider |
| `--runtime TEXT` | Runtime identifier |
| `--arg TEXT` | Projected key=value argument. Repeatable. |
| `--json` | Emit JSON |

## `sq policy init`

`sq policy init [OPTIONS]`

Create .superqode/policy.yaml with secure builder defaults.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repo [default: .] |
| `--force` | Replace an existing project policy |

## `sq policy show`

`sq policy show [OPTIONS]`

Show merged layers, redacted credential bindings, and guardrails.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repo [default: .] |
| `--json` | Emit JSON |

## `sq sandbox`

`sq sandbox [OPTIONS] COMMAND [ARGS]...`

Inspect and run sandbox execution backends.

## `sq sandbox doctor`

`sq sandbox doctor [OPTIONS] [BACKEND]`

Show setup status for sandbox providers.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq sandbox run`

`sq sandbox run [OPTIONS] {local, local-os, docker, podman, apple-container, e2b, daytona, modal, vercel} COMMAND...`

Run a command in a local or explicitly configured cloud sandbox provider.

| Option | Purpose or constraint |
| --- | --- |
| `--cwd DIRECTORY` | Working directory [default: &lt;bound method Path.cwd of &lt;class 'pathlib.Path'&gt;&gt;] |
| `--timeout INTEGER` | Timeout [default: 300] |
| `--image TEXT` | Image [default: python:3.12-slim] |
| `--json` | Emit JSON |

## `sq serve`

`sq serve [OPTIONS] COMMAND [ARGS]...`

Server commands for IDE and web integration.

| Option | Purpose or constraint |
| --- | --- |
| `--decision-provider [typesafe, google, openai]` | Decision engine, API usage is billed separately |
| `--decision-model TEXT` | Decision model ID, independent of the coding model |
| `--reviewed-policy` | Acknowledge that the selected provider/model policy has been evaluated before enforcement. |

## `sq serve a2a`

`sq serve a2a [OPTIONS]`

Expose a HarnessSpec as an A2A 1.0 HTTP+JSON agent.

| Option | Purpose or constraint |
| --- | --- |
| `--spec FILE` | Path to the specification |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-5.4] |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8000] |
| `--public-url TEXT` | Public A2A interface URL advertised in the Agent Card |
| `--working-dir DIRECTORY` | Working directory for this operation [default: .] |
| `--harness-store, --store FILE` | SQLite store for SuperQode sessions, runs, events, and evidence [default: .superqode/a2a/store.sqlite3] |
| `--task-store FILE` | SQLite store for A2A task lookup, listing, and restart recovery [default: .superqode/a2a/tasks.sqlite3] |
| `--no-task-store` | Keep A2A task records in memory. Suitable where responses are immediate and the filesystem does not survive a deploy. |
| `--token TEXT` | Bearer token for A2A operations |
| `--allow-remote` | Allow binding outside localhost |
| `--expose-harness` | Serve the harness skill on a remote bind. Requires --spec, because the bound spec decides what an accepted request may do. |
| `--export-agent-card FILE` | Write the runtime Agent Card to a JSON file and exit |
| `--anonymous-per-minute INTEGER` | Requests per minute allowed for a caller with no credential (default 10). Zero removes the ceiling. A conformance suite sends hundreds of requests and is throttled by the default. |
| `--keyed-per-minute INTEGER` | Requests per minute allowed for a caller presenting a valid key (default 60). |
| `--global-per-day INTEGER` | Requests per day across every caller (default 5000). Zero removes the ceiling. |
| `--credit-store PATH` | Authoritative hosted task credit database |
| `--paid-harness` | Require customer skill entitlement and durable credit admission |
| `--task-credits INTEGER RANGE` | Bounded hosted task credit tariff [default: 1, x&gt;=1] |
| `--no-understand` | Disable model-backed shortlist query interpretation (keeps public host strictly zero-LLM). |
| `--max-request-bytes INTEGER RANGE` | Pre-parse HTTP request body size cap in bytes (default 262144, 0 disables). [0&lt;=x&lt;=16000000] |
| `--supergauge-extension` | Enable independent SuperGauge record audit/exchange over A2A. |

## `sq serve acp`

`sq serve acp [OPTIONS]`

Run SuperQode's Workbench harness as an ACP agent on stdio (Zed, JetBrains, Neovim, ...).

| Option | Purpose or constraint |
| --- | --- |
| `--harness TEXT` | Pin a catalog harness, for example strands, without creating a spec file |
| `--spec PATH` | Path to the specification |
| `--dir DIRECTORY` | Harness dir |
| `--provider TEXT` | Model provider |
| `--model TEXT` | Model identifier |
| `--protocol-version [auto, 1, 2]` | Serve both ACP versions, or restrict new connections to one version [default: auto] |
| `--mode [auto, ask]` | Approval mode: 'auto' runs Workbench without prompts except for destructive actions, 'ask' prompts for all approvals. [default: auto] |

## `sq serve api`

`sq serve api [OPTIONS]`

Serve the local session switchboard API.

| Option | Purpose or constraint |
| --- | --- |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8766] |
| `--storage-dir TEXT` | Storage dir [default: .superqode/sessions] |
| `--allow-remote` | Allow binding to non-loopback hosts |
| `--token TEXT` | Optional bearer token for browser/mobile clients |

## `sq serve decisions`

`sq serve decisions [OPTIONS]`

Serve the Jev Tool Routing HTTP API and MCP endpoint.

| Option | Purpose or constraint |
| --- | --- |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8080] |
| `--jev-timeout-ms INTEGER RANGE` | Jev timeout ms [default: 1500, x&gt;=1] |
| `--allow-remote` | Allow binding outside localhost |

## `sq serve harness`

`sq serve harness [OPTIONS]`

Expose HarnessSpec workflows as MCP tools.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification |
| `--dir PATH` | Harness dir |
| `--http` | Serve over streamable HTTP instead of stdio |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8765] |

## `sq serve jev`

`sq serve jev [OPTIONS]`

Serve the Jev Tool Routing HTTP API and MCP endpoint.

| Option | Purpose or constraint |
| --- | --- |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8080] |
| `--jev-timeout-ms INTEGER RANGE` | Jev timeout ms [default: 1500, x&gt;=1] |
| `--allow-remote` | Allow binding outside localhost |

## `sq serve optimize`

`sq serve optimize [OPTIONS]`

Run the local multi-protocol Jev Tool Routing gateway.

| Option | Purpose or constraint |
| --- | --- |
| `--upstream TEXT` | Upstream [required] |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8787] |
| `--mode [shadow, enforce]` | Mode [default: shadow] |
| `--threshold FLOAT RANGE` | Threshold [default: 0.3, 0.0&lt;=x&lt;=1.0] |
| `--jev-timeout-ms INTEGER RANGE` | Jev timeout ms [default: 1500, x&gt;=1] |
| `--turn-ttl INTEGER RANGE` | Turn ttl [default: 1800, x&gt;=1] |
| `--upstream-key-env TEXT` | Environment variable containing the upstream provider API key |
| `--upstream-key-header [auto, authorization, x-api-key, x-goog-api-key]` | Authentication header, auto recognizes api.anthropic.com [default: auto] |
| `--allow-remote` | Allow binding outside localhost |

## `sq serve status`

`sq serve status [OPTIONS]`

Show status of running servers.

| Option | Purpose or constraint |
| --- | --- |
| `--project PATH` | Project root directory [default: .] |

## `sq serve uhp`

`sq serve uhp [OPTIONS]`

Expose a HarnessSpec as a native UHP 2026-08-11 HTTP server.

| Option | Purpose or constraint |
| --- | --- |
| `--spec FILE` | Path to the specification |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Default model id advertised and used |
| `--host TEXT` | Host [default: 127.0.0.1] |
| `--port INTEGER` | Port [default: 8787] |
| `--working-dir DIRECTORY` | Working directory for this operation [default: .] |
| `--api-key TEXT` | Bearer token. Required with --allow-remote. Catalog GETs stay public. |
| `--allow-remote` | Allow binding outside localhost |
| `--public-catalog` | Serve the harness catalog without a bearer. Architecture section 5 allows only discovery unauthenticated, so this leaves the bind non-conformant. |
| `--harness-id TEXT` | Override the advertised harness id (must match ^chrn_) |

## `sq serve web`

`sq serve web [OPTIONS]`

Start the web server for browser-based TUI.

| Option | Purpose or constraint |
| --- | --- |
| `-p, --port INTEGER` | Port for web server (default: 8080) [default: 8080] |
| `-h, --host TEXT` | Host to bind to (default: 127.0.0.1) [default: 127.0.0.1] |
| `--project PATH` | Project root directory [default: .] |
| `--no-open` | Don't open browser automatically |
| `--allow-remote` | Allow binding to non-loopback hosts such as 0.0.0.0 |
| `--token TEXT` | Use a specific web access token |

## `sq skillopt`

`sq skillopt [OPTIONS] COMMAND [ARGS]...`

Optimize markdown skills with bounded edits and eval gates.

## `sq skillopt check`

`sq skillopt check [OPTIONS]`

Check a candidate skill against the bounded-edit safety gate.

| Option | Purpose or constraint |
| --- | --- |
| `--baseline PATH` | Baseline path [required] |
| `--candidate PATH` | Candidate path [required] |
| `--max-edits INTEGER` | Max edits [default: 4] |
| `--max-bytes INTEGER` | Max bytes [default: 50000] |
| `--json` | Emit JSON |

## `sq skillopt export`

`sq skillopt export [OPTIONS] SKILL`

Export a SkillOpt-style workspace for one SuperQode skill.

| Option | Purpose or constraint |
| --- | --- |
| `--tasks PATH` | Tasks path [required] |
| `--project PATH` | Project directory [required] |
| `--root PATH` | Root [default: .] |
| `--harness PATH` | Select a harness |
| `--max-edits INTEGER` | Max edits [default: 4] |
| `--live-eval` | Put --live in the generated harness eval gate |
| `--force` | Overwrite an existing project directory |
| `--json` | Emit JSON |

## `sq skills`

`sq skills [OPTIONS] COMMAND [ARGS]...`

Manage and optimize SuperQode markdown skills.

## `sq skills optimize`

`sq skills optimize [OPTIONS] SKILL`

Optimize a markdown skill with a staged GEPA or Omni run.

| Option | Purpose or constraint |
| --- | --- |
| `--engine [gepa, autoresearch, gepa-meta-harness, omni]` | Select the local inference engine [default: gepa] |
| `--continuation-engine [gepa, autoresearch, gepa-meta-harness]` | Fresh engine used for Omni's continuation phase [default: gepa] |
| `--harness PATH` | Select a harness [required] |
| `--tasks PATH` | Tasks path [required] |
| `--output PATH` | Directory for staged optimization artifacts |
| `--root PATH` | Root [default: .] |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--reflection-lm TEXT` | Reflection lm [default: openai/gpt-5.1] |
| `--max-metric-calls INTEGER` | Max metric calls [default: 20] |
| `--max-candidate-proposals INTEGER` | Max candidate proposals |
| `--max-reflection-cost FLOAT` | Max reflection cost |
| `--max-token-cost FLOAT` | Optimizer-model USD cap, divided across Omni stages |
| `--explore-max-evals INTEGER` | Per-engine Omni exploration eval budget (default: total budget / 4) |
| `--optimizer-model TEXT` | Claude model used by GEPA's agent engines [default: claude-sonnet-4-6] |
| `--optimizer-effort TEXT` | Claude CLI effort for agent engines |
| `--agent-sandbox / --no-agent-sandbox` | OS-sandbox GEPA agent-engine subprocesses [default: agent-sandbox] |
| `--minibatch-size INTEGER` | Minibatch size |
| `--max-workers INTEGER` | Max workers [default: 1] |
| `--seed INTEGER` | Seed [default: 0] |
| `--max-edits INTEGER` | Max edits [default: 8] |
| `--candidate-selection [pareto, current_best, epsilon_greedy, top_k_pareto]` | Candidate selection [default: pareto] |
| `--frontier-type [instance, objective, hybrid, cartesian]` | Frontier type [default: hybrid] |
| `--acceptance [strict_improvement, improvement_or_equal]` | Acceptance [default: strict_improvement] |
| `--cache-evaluation` | Enable GEPA candidate/example cache |
| `--use-merge` | Enable GEPA merge proposals across frontier candidates |
| `--max-merge-invocations INTEGER` | Max merge invocations [default: 5] |
| `--live` | Execute eval tasks against the configured model |
| `--force` | Overwrite an existing output directory |
| `--json` | Emit JSON |

## `sq tools`

`sq tools [OPTIONS] COMMAND [ARGS]...`

Inspect coding harness tools.

## `sq tools list`

`sq tools list [OPTIONS]`

List tools available to a harness profile.

| Option | Purpose or constraint |
| --- | --- |
| `--profile TEXT` | Harness profile to inspect [default: build] |
| `--json` | Emit JSON |

## `sq trace`

`sq trace [OPTIONS] COMMAND [ARGS]...`

SuperTrace: local-first OpenTelemetry MCP tracer and dashboard.

## `sq trace clear`

`sq trace clear [OPTIONS]`

Clear all local SuperTrace MCP spans.

| Option | Purpose or constraint |
| --- | --- |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace export`

`sq trace export [OPTIONS]`

Export local SuperTrace MCP spans as standard OTLP/HTTP JSON.

| Option | Purpose or constraint |
| --- | --- |
| `--out FILE` | Out path |
| `--include-payloads` | Include local tool input/output previews (metadata-only by default). |
| `--limit INTEGER` | Limit [default: 2000] |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace import`

`sq trace import [OPTIONS] PATH`

Import a standard OpenTelemetry OTLP JSON trace file into SuperTrace.

| Option | Purpose or constraint |
| --- | --- |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace mcp`

`sq trace mcp [OPTIONS]`

Show local MCP observability analytics (volume, errors, P50/P75/P95 latency).

| Option | Purpose or constraint |
| --- | --- |
| `--server TEXT` | Filter by server name. |
| `--limit INTEGER` | Max tools/spans to display. [default: 20] |
| `--json` | Emit raw JSON analytics. |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace mcp-server`

`sq trace mcp-server [OPTIONS]`

Run SuperTrace itself as a local stdio MCP server for Trace-Driven Development.

| Option | Purpose or constraint |
| --- | --- |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace proxy`

`sq trace proxy [OPTIONS]`

Proxy any Streamable HTTP MCP server and record local OTel spans.

| Option | Purpose or constraint |
| --- | --- |
| `--target TEXT` | Upstream Streamable HTTP MCP server URL. [required] |
| `--host TEXT` | Local listen host. [default: 127.0.0.1] |
| `--port INTEGER` | Local listen port. [default: 8787] |
| `--server TEXT` | Display name for the MCP server. |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace search`

`sq trace search [OPTIONS]`

Search local MCP spans from the CLI (like ``vercel traces search``).

| Option | Purpose or constraint |
| --- | --- |
| `--tool TEXT` | Filter by MCP tool name. |
| `--server TEXT` | Filter by MCP server name. |
| `--status [all, ok, error]` | Status [default: all] |
| `--error-type TEXT` | Filter by error.type (e.g. tool_error, rate_limited). |
| `--since TEXT` | Time window (e.g. 15m, 1h, 24h, 7d). |
| `-q, --query TEXT` | Keyword search across name, tool, server, error, trace_id. |
| `--limit INTEGER` | Limit [default: 30] |
| `--json` | Emit raw JSON spans. |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace ui`

`sq trace ui [OPTIONS]`

Launch the local SuperTrace MCP observability UI + OTLP receiver.

| Option | Purpose or constraint |
| --- | --- |
| `--host TEXT` | Loopback bind host. [default: 127.0.0.1] |
| `--port INTEGER` | HTTP UI + OTLP port. [default: 4319] |
| `--no-open` | Do not automatically open the browser. |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq trace wrap`

`sq trace wrap [OPTIONS] [COMMAND]...`

Wrap any stdio MCP server with zero code changes (``sq trace wrap -- &lt;cmd&gt;``).

| Option | Purpose or constraint |
| --- | --- |
| `--server TEXT` | Display name for the MCP server. |
| `--client TEXT` | Client label. [default: mcp-client] |
| `--db TEXT` | Override local SQLite trace database path. |

## `sq websearch`

`sq websearch [OPTIONS] [COMMAND] [ARGS]...`

Show and change the web search provider used by the web_search tool.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq websearch key`

`sq websearch key [OPTIONS] {exa, parallel, zai}`

Save your own API key for a provider in ~/.superqode/auth.json.

| Option | Purpose or constraint |
| --- | --- |
| `--clear` | Remove the saved key |

## `sq websearch status`

`sq websearch status [OPTIONS]`

Show the active provider and whether each provider is ready.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq websearch test`

`sq websearch test [OPTIONS] [QUERY]`

Run one search and show which provider answered. May use API credits.

| Option | Purpose or constraint |
| --- | --- |
| `--provider [auto, exa, parallel, zai, duckduckgo]` | Model provider [default: auto] |
| `--json` | Emit JSON |

## `sq websearch use`

`sq websearch use [OPTIONS] {auto, exa, parallel, zai, duckduckgo}`

Choose the provider: auto, exa, parallel, or duckduckgo.
