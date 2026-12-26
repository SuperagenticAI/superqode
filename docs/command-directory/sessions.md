# Sessions and setup CLI options

Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.

## `sq`

`sq [OPTIONS] [COMMAND] [ARGS]...`

| Option | Purpose or constraint |
| --- | --- |
| `--version` | Show the version and exit. |
| `--tui` | Launch the Textual TUI interface |
| `-p, --print` | Run once and print response |
| `--mode [text, json, jsonl]` | Headless output mode [default: text] |
| `--profile TEXT` | Legacy headless profile (prefer --harness): build, plan, review, no-tool |
| `--plan` | Run headless prompt in plan-only mode |
| `--output-schema FILE` | JSON Schema file the headless answer must validate against |
| `--rubric TEXT` | Rubric text (or @file) the answer is self-graded against before finishing |
| `--provider TEXT` | Model provider |
| `--model TEXT` | Model name |
| `--harness TEXT` | Harness name or HarnessSpec YAML/JSON path (default: core, or codegem for Gemini/Gemma) |
| `--effort [auto, off, none, minimal, low, medium, high, xhigh, max, ultra]` | Reasoning/thinking effort for supported models (e.g. low/medium/high/xhigh for Gemini 4 Neon) |
| `--resume TEXT` | Resume a stored session, opens the TUI unless a headless prompt is supplied |
| `--continue` | Continue the latest session in this project |
| `--debug` | Write redacted diagnostics to a private local log |
| `--log-file FILE` | Diagnostic log path (implies --debug) |
| `--approval-mode [ask, auto, deny]` | Tool approval policy for the TUI and supported headless runtimes |
| `--interaction-mode [build, plan]` | Initial interactive task mode |
| `--fork TEXT` | Fork a stored session by id or unique prefix |
| `--theme, --use-theme TEXT` | Theme name, light/dark pair, or JSON file for this run, leaves saved preference intact |
| `--sandbox [local, read-only, no-shell, git-worktree, docker, e2b, daytona, modal, vercel, runloop, agentcore, langsmith, remote]` | Sandbox backend capability profile [default: local] |
| `--changes [summary, files, diff, none]` | How to show workspace changes after headless coding tasks [default: summary] |
| `-v, --verbose` | Show full tool outputs (equivalent to SUPERQODE_LOG_VERBOSITY=verbose) |
| `-q, --quiet` | Show only tool status (equivalent to SUPERQODE_LOG_VERBOSITY=minimal) |
| `--runtime [builtin, adk, openai-agents, pydanticai, codex-cli, codex-sdk, copilot-sdk, claude-agent-sdk, antigravity-sdk, antigravity-cli, antigravity-managed, devin-cli, muse, copilot-cli, grok-cli]` | Agent runtime backend (default: builtin). Non-builtin runtimes (adk, openai-agents, pydanticai, codex-sdk, copilot-sdk) require their optional extras. |
| `--connect SOURCE` | Connection source to start with: agents / models / build, a method such as local / acp / byok, or a product such as codex / grok / copilot / antigravity. Account routes can reuse a vendor CLI sign-in. Use the TUI for interactive ACP profiles, or 'superqode connect byok' to select a provider and model using your API key. |

## `sq auth`

`sq auth [OPTIONS] COMMAND [ARGS]...`

Manage API keys and view authentication status.

## `sq auth check`

`sq auth check [OPTIONS] PROVIDER_OR_AGENT`

Check auth status for a specific provider or agent.

## `sq auth info`

`sq auth info [OPTIONS]`

Show comprehensive auth information.

## `sq auth list`

`sq auth list [OPTIONS]`

List all locally stored credentials.

## `sq auth login`

`sq auth login [OPTIONS] PROVIDER`

Store API key (and optional regional endpoint) for a provider in local storage.

| Option | Purpose or constraint |
| --- | --- |
| `--region TEXT` | Region shortcut for Alibaba Token Plan (ap-southeast-1 or cn-beijing) or Z.AI (intl or cn). |
| `--endpoint TEXT` | Optional OpenAI-compatible regional endpoint URL to store alongside the key. |

## `sq auth logout`

`sq auth logout [OPTIONS] PROVIDER`

Remove stored API key for a provider.

## `sq config`

`sq config [OPTIONS] COMMAND [ARGS]...`

Manage SuperQode configuration.

## `sq config init`

`sq config init [OPTIONS]`

Initialize local-first SuperQode configuration.

| Option | Purpose or constraint |
| --- | --- |
| `-f, --force` | Overwrite existing configuration |

## `sq config show`

`sq config show [OPTIONS] [PATH]`

Show current configuration.

| Option | Purpose or constraint |
| --- | --- |
| `-f, --format [yaml, json, tree]` | Output format [default: yaml] |
| `-s, --section TEXT` | Show specific section (e.g., 'team.modes.dev') |

## `sq config validate`

`sq config validate [OPTIONS] [PATH]`

Validate configuration file.

| Option | Purpose or constraint |
| --- | --- |
| `--fix` | Attempt to fix common issues |

## `sq connect`

`sq connect [OPTIONS] COMMAND [ARGS]...`

Connect to ACP agents, BYOK or LOCAL providers, a UHP server, or an A2A agent.

## `sq connect a2a`

`sq connect a2a [OPTIONS]`

Connect to an A2A agent from its Agent Card.

| Option | Purpose or constraint |
| --- | --- |
| `--url URL` | Agent origin or Agent Card URL |
| `--token TOKEN` | Bearer credential for operations |
| `--header NAME:VALUE` | Extra request header. Repeatable. |
| `--send TEXT` | Send one message after discovery |
| `--save / --no-save` | Remember this connection [default: save] |
| `--inspect` | Show the binding choice, skipped interfaces, card-review findings, and last HTTP request/response |
| `--conformance` | Run SuperQode's client checks against this card (fetch, binding, one task) |
| `--no-send` | Skip the send check. Only applies with --conformance |
| `--oauth / --no-oauth` | When a card requires OAuth, open a browser (default: open) [default: oauth] |
| `--logout` | Delete stored OAuth tokens for this agent origin and revoke them at the identity provider if it advertises revocation_endpoint |
| `--tls-cert PATH` | Client certificate PEM for mutual TLS |
| `--tls-key PATH` | Client certificate private key PEM for mutual TLS |
| `--allow-origin HOST` | Permit this Agent Card origin. Repeatable. If any are set (or SUPERQODE_A2A_ALLOWED_ORIGINS), other origins are refused. |
| `--jws-trust-root PATH` | PEM or JWKS file used to root Agent Card JWS. A signature without a trust root is not identity. |
| `--json` | Emit JSON |

## `sq connect acp`

`sq connect acp [OPTIONS] AGENT`

Launch a coding agent over ACP using its own sign-in or model credentials.

| Option | Purpose or constraint |
| --- | --- |
| `-d, --project-dir DIR` | Project directory to work in |
| `--protocol [auto, v1, v2]` | Auto prefers v2 with v1 fallback, v2 requires Preview. Overrides saved policy. |

## `sq connect byok`

`sq connect byok [OPTIONS] PROVIDER MODEL`

Select a provider and model using your provider API key.

## `sq connect local`

`sq connect local [OPTIONS] PROVIDER MODEL`

Connect to a local/self-hosted provider/model.

## `sq connect setup`

`sq connect setup [OPTIONS] PROVIDER`

Show how to connect a provider: env vars, base URL, docs, and a test command.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq connect uhp`

`sq connect uhp [OPTIONS]`

Connect to a Unified Harness Protocol server and list its harnesses.

| Option | Purpose or constraint |
| --- | --- |
| `--base-url URL` | UHP server root, e.g. https://your-server |
| `--api-key KEY` | Bearer credential for the server |
| `--harness ID` | Harness id to select on that server |
| `--max-output-tokens N` | Cap the token budget for a task. Providers that bill up front refuse a request whose budget exceeds the balance. |
| `--save / --no-save` | Remember this connection [default: save] |
| `--json` | Emit JSON |

## `sq connect zai`

`sq connect zai [OPTIONS] MODEL`

Connect to Z.AI GLM models through the general API.

## `sq doctor`

`sq doctor [OPTIONS]`

Check basic SuperQode developer setup.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq help`

`sq help [OPTIONS]`

Show categorized help for all SuperQode CLI commands.

## `sq init`

`sq init [OPTIONS]`

Initialize SuperQode in current directory.

| Option | Purpose or constraint |
| --- | --- |
| `-f, --force` | Overwrite existing configuration |

## `sq profiles`

`sq profiles [OPTIONS] COMMAND [ARGS]...`

List built-in SuperQode harness profiles.

## `sq profiles list`

`sq profiles list [OPTIONS]`

List harness profiles.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq sessions`

`sq sessions [OPTIONS] COMMAND [ARGS]...`

Manage stored SuperQode coding sessions.

## `sq sessions children`

`sq sessions children [OPTIONS] [SESSION_ID]`

List child sessions for a session.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq sessions delete`

`sq sessions delete [OPTIONS] SESSION_ID`

Delete a stored session.

## `sq sessions export`

`sq sessions export [OPTIONS] SESSION_ID`

Export a stored session (markdown, json, or a shareable html page).

| Option | Purpose or constraint |
| --- | --- |
| `--format [markdown, json, html]` | Fmt [default: markdown] |
| `-o, --output PATH` | Write export to file |

## `sq sessions fork-agent`

`sq sessions fork-agent [OPTIONS] [SOURCE_SESSION_ID]`

Fork a session and tag the fork for another coding agent.

| Option | Purpose or constraint |
| --- | --- |
| `--agent TEXT` | Agent id/name receiving the fork [required] |
| `--session-id TEXT` | New fork session id |
| `--title TEXT` | Title for the fork |
| `--goal TEXT` | Goal appended as a handoff message |

## `sq sessions graph`

`sq sessions graph [OPTIONS]`

Show the durable switchboard session graph.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq sessions handoff`

`sq sessions handoff [OPTIONS] [SOURCE_SESSION_ID]`

Create or deliver a cross-session handoff packet.

| Option | Purpose or constraint |
| --- | --- |
| `--target-session-id TEXT` | Existing target session to receive the handoff |
| `--agent TEXT` | Target agent id/name |
| `--goal TEXT` | Goal for the receiving session/agent |
| `--reason TEXT` | Why the handoff is being made |
| `--deliver` | Append the handoff message to --target-session-id |
| `--json` | Emit JSON |

## `sq sessions history`

`sq sessions history [OPTIONS] [SESSION_ID]`

Show recent messages for a session.

| Option | Purpose or constraint |
| --- | --- |
| `--limit INTEGER` | Maximum messages to show [default: 20] |
| `--json` | Emit JSON |

## `sq sessions info`

`sq sessions info [OPTIONS] [SESSION_ID]`

Show switchboard metadata for a session.

## `sq sessions list`

`sq sessions list [OPTIONS]`

List stored sessions.

| Option | Purpose or constraint |
| --- | --- |
| `--limit INTEGER` | Maximum sessions to show [default: 20] |
| `--json` | Emit JSON |

## `sq sessions show`

`sq sessions show [OPTIONS] SESSION_ID`

Show a stored session.

| Option | Purpose or constraint |
| --- | --- |
| `--format [markdown, json]` | Fmt [default: markdown] |

## `sq sessions switch`

`sq sessions switch [OPTIONS] [SESSION_ID]`

Set or show the active switchboard session.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq sessions tree`

`sq sessions tree [OPTIONS]`

Show session fork lineage.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq share`

`sq share [OPTIONS] COMMAND [ARGS]...`

Create and import local portable session share artifacts.

## `sq share create`

`sq share create [OPTIONS] SESSION_ID`

Create a portable SuperQode share artifact.

| Option | Purpose or constraint |
| --- | --- |
| `-o, --output PATH` | Write artifact to this path |
| `--tree` | Include the session subtree graph |

## `sq share export`

`sq share export [OPTIONS] SESSION_ID`

Export a stored session as Markdown or JSON.

| Option | Purpose or constraint |
| --- | --- |
| `--format [markdown, json]` | Fmt [default: markdown] |
| `-o, --output PATH` | Write export to file [required] |

## `sq share import`

`sq share import [OPTIONS] ARTIFACT`

Import a portable share artifact into local sessions.

| Option | Purpose or constraint |
| --- | --- |
| `--session-id TEXT` | New session id to create |

## `sq share list`

`sq share list [OPTIONS]`

List managed local share artifacts.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq share revoke`

`sq share revoke [OPTIONS] ARTIFACT`

Delete a managed local share artifact.

## `sq theme`

`sq theme [OPTIONS] COMMAND [ARGS]...`

Browse, install, validate and create palettes without starting an agent.

## `sq theme browse`

`sq theme browse [OPTIONS] [QUERY]`

Find installed themes and the offline community collection.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq theme check`

`sq theme check [OPTIONS] PATH`

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq theme compatibility`

`sq theme compatibility [OPTIONS] PATH`

Report Pi export compatibility and omitted native information.

## `sq theme export`

`sq theme export [OPTIONS] NAME PATH`

Export an installed palette without overwriting an existing file.

| Option | Purpose or constraint |
| --- | --- |
| `--format [superqode, pi]` | Format name [default: superqode] |

## `sq theme import`

`sq theme import [OPTIONS] PATH`

## `sq theme init`

`sq theme init [OPTIONS] PATH`

| Option | Purpose or constraint |
| --- | --- |
| `--name TEXT` | Name [default: my-theme] |
| `--base TEXT` | Base [default: superqode] |

## `sq theme install`

`sq theme install [OPTIONS] [NAMES]...`

Install catalog palettes by name, preserving existing themes.

| Option | Purpose or constraint |
| --- | --- |
| `--all` | Install the entire offline collection. |

## `sq theme list`

`sq theme list [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq trust`

`sq trust [OPTIONS] COMMAND [ARGS]...`

Manage local project trust.

## `sq trust doctor`

`sq trust doctor [OPTIONS]`

Show trust-sensitive project-local files.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq trust no`

`sq trust no [OPTIONS]`

Mark the current project untrusted on this machine.

## `sq trust status`

`sq trust status [OPTIONS]`

Show trust status for the current project.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq trust yes`

`sq trust yes [OPTIONS]`

Trust the current project on this machine.

## `sq tui`

`sq tui [OPTIONS]`

Launch the Textual TUI interface.

## `sq update`

`sq update [OPTIONS]`

Update SuperQode to the latest released version.

| Option | Purpose or constraint |
| --- | --- |
| `--check` | Report the latest version without installing. |
| `--version TEXT` | Install an exact version. |
| `-y, --yes` | Do not ask for confirmation. |

## `sq verify`

`sq verify [OPTIONS]`

Standalone SuperGauge real-app verification loop (API, Pact/Contract, Browser, Mobile, A11y).

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Path to SuperGauge verification YAML config. [default: .superqode/verify.yaml] |
| `--out PATH` | Out dir |
| `--open` | Open the visual HTML report in your browser. |
