# Terminal command directory

Enter these commands in the [terminal interface](../advanced/tui.md). Entries include shortcuts and preset arguments. For commands that forward to the CLI, follow the corresponding [option tables](../cli-reference/index.md). Availability depends on the active connection.

## `:a2a`

| Command | Action |
| --- | --- |
| `:a2a` | Show agent-to-agent workflow commands |

## `:a2a-keys`

| Command | Action |
| --- | --- |
| `:a2a-keys` | Issue, inspect, and revoke A2A agent API keys. |
| `:a2a-keys credits` | Manage hosted skill entitlements independently of signed keys. |
| `:a2a-keys credits grant` | Add credits and set CUSTOMER's explicit skill entitlement. |
| `:a2a-keys credits reconcile` | Settle an uncertain JOB after externally verifying its outcome. |
| `:a2a-keys credits show` | Inspect available credits and outstanding reservations. |
| `:a2a-keys issue` | Mint a key for CUSTOMER. |
| `:a2a-keys secret` | Print a new signing secret to set as SUPERQODE_A2A_KEY_SECRET. |
| `:a2a-keys status` | Show whether this environment can issue and verify keys. |
| `:a2a-keys verify` | Check whether KEY would be accepted right now. |

## `:acp`

| Command | Action |
| --- | --- |
| `:acp` | Browse, install and connect ACP coding agents |
| `:acp activity` | Inspect foreground, background and child-session activity |
| `:acp auth` | List ACP sign-in methods or show a terminal sign-in command |
| `:acp cancel` | Stop an advertised session, tool or terminal |
| `:acp close` | Close the root session and its background work, then open a fresh one |
| `:acp config` | Inspect or change typed agent configuration |
| `:acp doctor` | Check ACP protocol compatibility without sending a coding prompt |
| `:acp new` | Open a fresh ACP v2 session once current work is idle |
| `:acp protocol` | Choose Auto, ACP v1 or required v2 Preview |
| `:acp protocol auto` | Prefer ACP v2 and allow negotiation-only v1 fallback |
| `:acp protocol v1` | Use ACP v1 compatibility for this agent and project |
| `:acp protocol v2` | Require ACP v2 Preview without fallback |
| `:acp resume` | Resume a root ACP v2 session and replay its retained state |
| `:acp sessions` | List resumable ACP v2 sessions |
| `:acp status` | Show requested and negotiated ACP versions |

## `:activity`

| Command | Action |
| --- | --- |
| `:activity` | Inspect tools and changes from the current task |

## `:agent`

| Command | Action |
| --- | --- |
| `:agent` | Return to the agent workspace, arguments manage ACP agents |

## `:agents`

| Command | Action |
| --- | --- |
| `:agents` | List available agents |
| `:agents cancel` | Cancel an advertised ACP v2 session, tool or terminal |
| `:agents connect` | Connect to an agent |
| `:agents connect opencode` | Connect to OpenCode through ACP |
| `:agents doctor` | Check agent readiness |
| `:agents free-models` | Show free model routes for agents |
| `:agents install` | Install an agent |
| `:agents list` | List all available ACP coding agents. |
| `:agents refresh` | Refresh the cached official ACP Registry. |
| `:agents show` | Show agent details |
| `:agents store` | Browse agent marketplace |

## `:agy`

| Command | Action |
| --- | --- |
| `:agy` | Alias for Antigravity CLI commands |
| `:agy acp` | Connect Antigravity over its separate official ACP path (`agy acp`) |
| `:agy add-dir` | Add an extra workspace directory (`--add-dir`) to the Antigravity CLI loop |
| `:agy agent` | List Antigravity agents or select one for future turns |
| `:agy agents` | List available Antigravity agents via `agy agents` |
| `:agy artifacts` | List generated Antigravity artifacts for the current session |
| `:agy changelog` | Show Antigravity CLI release notes |
| `:agy connect` | Connect the signed-in Antigravity CLI subscription loop |
| `:agy continue` | Continue the latest workspace conversation inside the Antigravity CLI loop |
| `:agy conversations` | Manage saved Antigravity conversations (`list`, `clean`) |
| `:agy conversations clean` | Delete old or specific saved Antigravity conversations |
| `:agy conversations list` | List saved Antigravity conversations and disk usage |
| `:agy doctor` | Diagnose Antigravity CLI version, ACP readiness, and loop settings |
| `:agy effort` | Set Antigravity reasoning effort (`auto, low, medium, high, xhigh, max`) |
| `:agy help` | Show Antigravity CLI commands and supported routes |
| `:agy install` | Configure Antigravity PATH and shell integration |
| `:agy launch` | Show a copyable external agy TUI launch command |
| `:agy login` | Authenticate Antigravity CLI via `agy acp --login` |
| `:agy managed` | Connect Google's hosted Antigravity agent |
| `:agy mcp` | Manage Antigravity MCP servers (`list, add, remove, enable, disable`) |
| `:agy mcp add` | Add or update an Antigravity MCP server configuration |
| `:agy mcp disable` | Disable an Antigravity MCP server |
| `:agy mcp enable` | Enable an Antigravity MCP server |
| `:agy mcp list` | List all configured Antigravity MCP servers |
| `:agy mcp remove` | Remove an Antigravity MCP server configuration |
| `:agy mic-serve` | Serve this machine's microphone to an Antigravity CLI on another host |
| `:agy mode` | Set Antigravity CLI execution mode (`default, auto, accept-edits, plan`) |
| `:agy model` | List Antigravity models or select one for future turns |
| `:agy models` | List available Antigravity models via `agy models` |
| `:agy native` | Open the installed Antigravity CLI or pass it arguments |
| `:agy permissions` | Inspect and edit native Antigravity permissions and policies (`settings.json`) |
| `:agy permissions allow` | Add an Antigravity allow permission rule (e.g. `command(pytest)`) |
| `:agy permissions artifacts` | Set Antigravity artifact review policy (`asks-for-review, always-proceed, request-review`) |
| `:agy permissions ask` | Add an Antigravity ask permission rule |
| `:agy permissions deny` | Add an Antigravity deny permission rule |
| `:agy permissions mode` | Persist Antigravity default agent mode (`default, auto, accept-edits, plan`) |
| `:agy permissions non-workspace` | Allow or block Antigravity non-workspace file access (`on, off`) |
| `:agy permissions remove` | Remove an Antigravity allow/ask/deny permission rule |
| `:agy permissions sandbox` | Persist Antigravity terminal sandbox setting (`on, off`) |
| `:agy permissions show` | Show current global or project Antigravity permissions (`--project`) |
| `:agy permissions tool` | Set Antigravity tool permission policy (`request-review, proceed-in-sandbox, always-proceed, strict`) |
| `:agy permissions trust` | Trust or untrust the current workspace in Antigravity (`on, off`) |
| `:agy plugin` | Manage Antigravity CLI plugins |
| `:agy plugin disable` | Disable an installed plugin |
| `:agy plugin enable` | Enable an installed plugin |
| `:agy plugin import` | Import legacy plugins from gemini or claude |
| `:agy plugin install` | Install an Antigravity plugin |
| `:agy plugin link` | Link a local Antigravity CLI plugin |
| `:agy plugin list` | List installed Antigravity plugins |
| `:agy plugin uninstall` | Uninstall an Antigravity CLI plugin |
| `:agy plugin validate` | Validate an Antigravity plugin manifest and files |
| `:agy project` | Pin or reset the Antigravity project ID/name for this loop |
| `:agy remote-agent` | Toggle Antigravity remote-agent execution (`on, off`) |
| `:agy remote-control` | Manage the Antigravity remote-control daemon (`start, status, stop`) |
| `:agy remote-control start` | Register and start the Antigravity remote-control daemon |
| `:agy remote-control status` | Show the Antigravity remote-control daemon status |
| `:agy remote-control stop` | Stop and unregister the Antigravity remote-control daemon |
| `:agy resume` | Resume an Antigravity conversation ID inside the CLI loop |
| `:agy sandbox` | Toggle Antigravity terminal sandbox (`on, off`) |
| `:agy sdk` | Connect the Antigravity SDK with a Gemini API key |
| `:agy settings` | Set or clear ephemeral `--settings` JSON override for the CLI loop |
| `:agy slash` | List Antigravity CLI slash commands and agentic loops |
| `:agy status` | Inspect Antigravity CLI installation, settings, and active loop state |
| `:agy timeout` | Configure `--print-timeout` duration (`0s` for unlimited loops) |
| `:agy update` | Update the installed Antigravity CLI |
| `:agy usage` | Query Antigravity token usage and model quota |

## `:antigravity`

| Command | Action |
| --- | --- |
| `:antigravity` | Show Antigravity CLI launch handoff |
| `:antigravity acp` | Connect Antigravity over its separate official ACP path (`agy acp`) |
| `:antigravity launch` | Launch the Antigravity CLI |
| `:antigravity managed` | Connect the Google-hosted Antigravity managed agent |
| `:antigravity migrate` | Show Gemini CLI migration steps |
| `:antigravity status` | Check local agy CLI status |

## `:appearance`

| Command | Action |
| --- | --- |
| `:appearance` | Open appearance settings |

## `:approval`

| Command | Action |
| --- | --- |
| `:approval` | Show or change tool approval policy |
| `:approval ask` | Ask before approving tool requests |
| `:approval auto` | Auto-approve tool requests |
| `:approval deny` | Deny tool permission requests |

## `:approvals`

| Command | Action |
| --- | --- |
| `:approvals` | Open pending tool approvals and human review |

## `:approve`

| Command | Action |
| --- | --- |
| `:approve` | Approve a pending tool call |
| `:approve all` | Approve all pending file changes |

## `:attach`

| Command | Action |
| --- | --- |
| `:attach` | Insert file or URL reference into prompt |
| `:attach clear` | Remove all staged file and URL references |
| `:attach list` | List references staged for the next prompt |
| `:attach remove` | Remove one staged reference |

## `:auth`

| Command | Action |
| --- | --- |
| `:auth` | Inspect provider and agent authentication |
| `:auth check` | Check provider or agent auth |
| `:auth info` | Show comprehensive auth information. |
| `:auth list` | List all locally stored credentials. |
| `:auth login` | Store API key for a provider in local storage. |
| `:auth logout` | Remove stored API key for a provider. |

## `:back`

| Command | Action |
| --- | --- |
| `:back` | Return to the previous connection-picker step |

## `:benchmark`

| Command | Action |
| --- | --- |
| `:benchmark` | Run coding harness benchmarks. |
| `:benchmark compare` | Run a pinned comparison with matched models and executable graders. |
| `:benchmark run` | Run benchmark tasks against harness CLIs. |

## `:benchmarks`

| Command | Action |
| --- | --- |
| `:benchmarks` | Show benchmark targets and reproducible comparison commands |

## `:blocks`

| Command | Action |
| --- | --- |
| `:blocks` | Inspect or remove folded pasted text |

## `:build`

| Command | Action |
| --- | --- |
| `:build` | Use the repo-aware coding harness |

## `:cancel`

| Command | Action |
| --- | --- |
| `:cancel` | Cancel the current connection-picker step |

## `:capabilities`

| Command | Action |
| --- | --- |
| `:capabilities` | Explore available agents, models, tools and protocols |

## `:catalog`

| Command | Action |
| --- | --- |
| `:catalog` | Refresh the model catalog |

## `:chat`

| Command | Action |
| --- | --- |
| `:chat` | Local/BYOK direct model chat without repo context or tools |
| `:chat clear` | Clear the current conversation view |
| `:chat off` | Return from chat to normal prompts |

## `:checkpoints`

| Command | Action |
| --- | --- |
| `:checkpoints` | List available task checkpoints |

## `:claude`

| Command | Action |
| --- | --- |
| `:claude` | Show Claude Agent SDK status and controls |
| `:claude commands` | List commands advertised by the Claude runtime |
| `:claude model` | Show or switch the Claude session model |
| `:claude permission` | Show or change the Claude runtime permission mode |
| `:claude review` | Review Claude SDK tool decisions and activity |
| `:claude sessions` | List Claude SDK session history |
| `:claude status` | Inspect the active Claude SDK connection |

## `:clear`

| Command | Action |
| --- | --- |
| `:clear` | Clear the transcript view |

## `:clone`

| Command | Action |
| --- | --- |
| `:clone` | Fork the current conversation into a new session |

## `:codegem`

| Command | Action |
| --- | --- |
| `:codegem` | Configure Gemini API tools and inspect CodeGem media/research jobs |

## `:codex`

| Command | Action |
| --- | --- |
| `:codex` | Connect to the installed Codex CLI |
| `:codex account` | Show the signed-in Codex account |
| `:codex acp` | Connect Codex over its official ACP server (`codex-acp`) |
| `:codex agents` | List this Codex thread's descendant agent sessions |
| `:codex apply` | Apply the latest diff produced by Codex to the working tree |
| `:codex apps` | List Codex apps, --reload or --cursor &lt;cursor&gt; |
| `:codex archive` | Archive a Codex thread |
| `:codex attach` | Attach a user-owned local Codex daemon, or return to stdio |
| `:codex cancel` | Interrupt the active Codex turn |
| `:codex cloud` | Inspect or apply Codex Cloud tasks (list, status, diff, apply) |
| `:codex compact` | Compact the current Codex thread |
| `:codex config` | Inspect redacted Codex config layers and managed requirements |
| `:codex copy` | Copy the latest response using SuperQode |
| `:codex diff` | Inspect workspace changes in SuperQode |
| `:codex doctor` | Run the installed CLI's redacted diagnostic report |
| `:codex effort` | Pick or set Codex reasoning effort |
| `:codex features` | Inspect Codex experimental feature state, --cursor &lt;cursor&gt; |
| `:codex fork` | Fork the current Codex thread or a saved thread ID |
| `:codex help` | Show Codex commands and integration limits |
| `:codex history` | Inspect earlier messages and tool calls, --cursor pages back |
| `:codex hooks` | Inspect Codex lifecycle hooks |
| `:codex login` | Sign in with ChatGPT, --device-auth, status, or cancel |
| `:codex logout` | Sign out of Codex |
| `:codex mcp` | Inspect Codex MCP tools, reload or --cursor &lt;cursor&gt; |
| `:codex model` | Pick or set the Codex model for future turns |
| `:codex models` | List models available to this Codex account |
| `:codex native` | Open the installed Codex CLI or pass it arguments |
| `:codex new` | Start a fresh Codex chat, optionally with a name |
| `:codex permissions` | Inspect/select profiles, on-request, untrusted, never or granular policy |
| `:codex plan` | Set native Codex Plan mode: on or off |
| `:codex plugins` | List Codex plugins, --reload refreshes the catalog |
| `:codex policy` | Read or edit native ~/.codex/config.toml policy settings |
| `:codex ps` | List this Codex thread's background terminals |
| `:codex pwd` | Show the Codex working directory |
| `:codex remote-control` | Manage Codex remote-control daemon (start, stop, pair) |
| `:codex rename` | Rename the current Codex thread |
| `:codex resume` | Resume a Codex thread by ID or --last |
| `:codex review` | Review changes, --base &lt;branch&gt;, or --commit &lt;sha&gt; |
| `:codex rollout` | Show this Codex thread's saved transcript path |
| `:codex sandbox` | Set the Codex sandbox override |
| `:codex sessions` | List Codex sessions, supports --archived, --all and --cursor |
| `:codex skills` | List Codex skills, --reload refreshes discovery |
| `:codex status` | Show Codex CLI/app-server status |
| `:codex stop` | Stop this Codex thread's background terminals |
| `:codex thread` | Show the current Codex thread |
| `:codex tools` | Inspect SuperQode tools exposed through Codex dynamic tools |
| `:codex turn-options` | Set JSON output schema, summary, service tier or client message ID for the next turn |
| `:codex unarchive` | Restore an archived Codex thread by ID |
| `:codex update` | Update Codex CLI to the latest version and refresh models |
| `:codex usage` | Read account rate limits or token activity with --tokens |

## `:compact`

| Command | Action |
| --- | --- |
| `:compact` | Compact context now, optional summary instructions |

## `:compare`

| Command | Action |
| --- | --- |
| `:compare` | Compare models on the same prompt |

## `:config`

| Command | Action |
| --- | --- |
| `:config` | Show or validate SuperQode config |
| `:config get` | Read one configuration value |
| `:config init` | Initialize local-first SuperQode configuration. |
| `:config set` | Change one configuration value |
| `:config show` | Show current configuration. |
| `:config validate` | Validate SuperQode config |

## `:connect`

| Command | Action |
| --- | --- |
| `:connect` | Choose local, ACP, BYOK, or a subscription |
| `:connect a2a` | Connect to an A2A agent from its Agent Card. |
| `:connect acp` | Connect to ACP agent |
| `:connect acp all` | Browse the complete ACP agent catalog |
| `:connect acp enterprise` | Browse enterprise ACP agents |
| `:connect acp featured` | Browse featured ACP agents |
| `:connect acp refresh` | Refresh the ACP registry before selecting an agent |
| `:connect agents` | Browse installed and available coding agents |
| `:connect amp` | Connect to Amp using the available supported route |
| `:connect antigravity` | Connect via signed-in Antigravity CLI |
| `:connect build` | Choose how to create or import a harness |
| `:connect build-blank` | Start a blank custom harness specification |
| `:connect build-import` | Import an existing harness specification |
| `:connect build-preset` | Choose a built-in harness template |
| `:connect build-wizard` | Create a harness with the guided builder |
| `:connect byok` | Connect to BYOK provider/model |
| `:connect capabilities` | Show supported controls and their owner |
| `:connect codex` | Connect your installed Codex CLI and account |
| `:connect codex-sdk` | Connect through the Codex Python SDK |
| `:connect copilot` | Connect your GitHub Copilot account |
| `:connect copilot-cli` | Connect to the GitHub Copilot CLI through ACP |
| `:connect cursor` | Connect to Cursor using the available supported route |
| `:connect devin` | Cognition Devin CLI over ACP |
| `:connect droid` | Connect to Factory Droid |
| `:connect fx` | Choose a Factory-compatible model route |
| `:connect fx-key` | Choose a Factory-compatible API-key route |
| `:connect glm-cli` | Community GLM ACP agent |
| `:connect grok` | Grok Build on your X/SuperGrok login |
| `:connect grok-cli` | Installed Grok CLI on your X/SuperGrok login |
| `:connect harness` | Choose a harness and its model connection |
| `:connect harness-rlm` | Start RLM or change project settings |
| `:connect kimi-code` | Connect to Kimi Code |
| `:connect kiro` | Connect to Kiro |
| `:connect local` | Connect to local model provider |
| `:connect models` | Choose a direct model provider for the current harness |
| `:connect other-harnesses` | Browse additional harness implementations |
| `:connect plan` | Choose a provider with a coding subscription or plan |
| `:connect protocols` | Browse ACP, A2A and other agent transports |
| `:connect qwen-code` | Connect to Qwen Code |
| `:connect retry` | Retry the last failed connection attempt |
| `:connect rlm-a2a` | Configure RLM peer delegation through A2A |
| `:connect rlm-start` | Start RLM with project defaults |
| `:connect search` | Search connection profiles by name, provider or harness |
| `:connect setup` | Show how to connect a provider: env vars, base URL, docs, and a test command. |
| `:connect status` | Show the selected route and its latest validation result |
| `:connect subscriptions` | Vendor coding agents on a plan you already pay for |
| `:connect systemone` | Choose a model for the System One decision harness |
| `:connect systemone-google` | Connect a standalone Google Gemini decision pack |
| `:connect systemone-openai` | Connect a standalone OpenAI decision pack |
| `:connect test` | Validate the current connection without inference |
| `:connect test --infer` | Send a small inference request to verify model access |
| `:connect test --tools` | Test the selected model's tool-call behavior |
| `:connect uhp` | Connect to a Unified Harness Protocol server and list its harnesses. |
| `:connect zai` | Connect to Z.AI GLM models through the general API. |

## `:context`

| Command | Action |
| --- | --- |
| `:context` | View/update work context |
| `:context evidence` | Inspect stored context artifacts and evidence handles |
| `:context next` | Preview the files and text staged for the next prompt |

## `:copilot`

| Command | Action |
| --- | --- |
| `:copilot` | Connect your GitHub Copilot account |
| `:copilot cli` | Force the plain Copilot CLI on your subscription |
| `:copilot help` | Show GitHub Copilot connection and session commands |
| `:copilot login` | Authenticate with GitHub's official device flow |
| `:copilot mode` | Pick the CLI session mode (agent/plan/autopilot) |
| `:copilot model` | Select a model for future turns |
| `:copilot models` | Open the live account-aware model picker |
| `:copilot resume` | Resume an SDK session |
| `:copilot sdk` | Force the official Python SDK route |
| `:copilot sessions` | List persisted SDK sessions |
| `:copilot status` | Show installed routes and active connection |
| `:copilot version` | Show the installed CLI version |

## `:copy`

| Command | Action |
| --- | --- |
| `:copy` | Copy the latest error or answer to the clipboard |
| `:copy code` | Copy the latest code block to the clipboard |
| `:copy response` | Copy the latest agent answer to the clipboard |
| `:copy transcript` | Copy the conversation transcript |

## `:daemon`

| Command | Action |
| --- | --- |
| `:daemon` | Run the SuperQode channel daemon (Telegram, Slack, Discord). |

## `:delivery`

| Command | Action |
| --- | --- |
| `:delivery` | Review task changes, checks and WorkOrder delivery |

## `:demo`

| Command | Action |
| --- | --- |
| `:demo` | Show a demonstration of the SuperQode interface |

## `:diagnostics`

| Command | Action |
| --- | --- |
| `:diagnostics` | Show errors and diagnostics for the active session |

## `:dictate`

| Command | Action |
| --- | --- |
| `:dictate` | Dictate with your operating system |

## `:diff`

| Command | Action |
| --- | --- |
| `:diff` | Open current diff review |
| `:diff files` | List changed files |
| `:diff split` | Use side-by-side diff mode |
| `:diff task` | Review file changes recorded for the current task |
| `:diff unified` | Use unified diff mode |

## `:disconnect`

| Command | Action |
| --- | --- |
| `:disconnect` | Disconnect from agent |

## `:discovery`

| Command | Action |
| --- | --- |
| `:discovery` | Inspect the latest progressive tool discovery |
| `:discovery status` | Show discovery configuration and lifecycle |

## `:doctor`

| Command | Action |
| --- | --- |
| `:doctor` | Check basic SuperQode developer setup. |
| `:doctor connection` | Inspect setup and health of the current connection |
| `:doctor tui` | Inspect terminal capabilities and TUI environment |

## `:doctor-current`

| Command | Action |
| --- | --- |
| `:doctor-current` | Inspect setup and health of the current connection |

## `:e`

| Command | Action |
| --- | --- |
| `:e` | View a file |

## `:edit`

| Command | Action |
| --- | --- |
| `:edit` | Load the last user message into the prompt for editing |

## `:effort`

| Command | Action |
| --- | --- |
| `:effort` | Show or set reasoning effort (auto, low, medium, high, xhigh) |

## `:eval`

| Command | Action |
| --- | --- |
| `:eval` | Evaluate a harness on this repository's task set |

## `:evals`

| Command | Action |
| --- | --- |
| `:evals` | Evaluate a harness on this repository's task set |

## `:exit`

| Command | Action |
| --- | --- |
| `:exit` | Exit SuperQode |

## `:explore`

| Command | Action |
| --- | --- |
| `:explore` | Browse product capabilities and how to use them |
| `:explore agents` | Explore supported coding agents and account routes |
| `:explore delivery` | Explore change review and delivery controls |
| `:explore evaluation` | Explore harness evaluation and benchmarking |
| `:explore harnesses` | Explore built-in and custom harnesses |
| `:explore local` | Explore local model engines and setup |
| `:explore memory` | Explore memory and context integrations |
| `:explore observability` | Explore diagnostics, traces and usage tracking |
| `:explore optimization` | Explore model and tool-routing optimization |
| `:explore providers` | Explore model providers and authentication options |
| `:explore remote` | Explore remote agents and protocol connections |
| `:explore runtimes` | Explore available agent execution runtimes |
| `:explore sandboxes` | Explore execution boundaries and sandbox profiles |
| `:explore tools` | Explore tool profiles, MCP servers and skills |

## `:export`

| Command | Action |
| --- | --- |
| `:export` | Export the conversation to a file |
| `:export html` | Export the conversation as HTML |
| `:export json` | Export the conversation as JSON |
| `:export markdown` | Export the conversation as Markdown |

## `:factory`

| Command | Action |
| --- | --- |
| `:factory` | Software Factory status and recent runs |
| `:factory apply` | Apply an authenticated candidate to the working tree, no commit or deployment. |
| `:factory authorize` | Verify a pinned signer's signature, this does not apply the change. |
| `:factory bench` | Compare harnesses on Factory tasks and scorecards |
| `:factory benchmark` | Review and replay project-specific benchmark tasks |
| `:factory benchmark draft` | Draft a reviewable benchmark from selected runs |
| `:factory benchmark history` | Inspect eligible past runs for a benchmark |
| `:factory benchmark install` | Install a confirmed benchmark draft |
| `:factory campaign` | Operate finite opt-in improvement campaigns, never activate proposals. |
| `:factory campaign create` | Save an opt-in improvement campaign policy without running it. |
| `:factory campaign enqueue` | Queue a campaign trigger, no model calls. |
| `:factory campaign inspect` | Inspect a campaign's policy, reservations and experiments. |
| `:factory campaign run` | Run queued campaign experiments with --live and the exact campaign digest. |
| `:factory campaign stop` | Stop a campaign, recorded evidence is kept. |
| `:factory campaign worker` | Process admitted triggers automatically until a finite campaign stop. |
| `:factory check` | Factory readiness checks |
| `:factory compile` | Print a draft WorkOrder plan, never queue, execute, merge or activate it. |
| `:factory decide` | SuperGauge verdict and release blockers |
| `:factory deliver` | Preview or deliver a verified Factory candidate |
| `:factory demo` | Create and inspect a disposable first-run Factory sample |
| `:factory demo check` | Run sample diagnostics with explicit --execute |
| `:factory demo check --execute` | Run protected sample diagnostics without inference |
| `:factory demo create` | Create a new sample directory with --confirm |
| `:factory describe` | Draft a FactorySpec to review |
| `:factory discover` | Inspect cross-repo impact for a Factory goal |
| `:factory draft` | Keep and inspect local Factory drafts |
| `:factory draft keep` | Keep a confirmed local draft without activating it |
| `:factory draft show` | Inspect a local draft from an earlier session |
| `:factory evidence` | Checks and requirements by status |
| `:factory evidence outcomes` | Group observed outcomes and revision cost by Factory revision. |
| `:factory evidence record-outcome` | Record an operator-reported business outcome for a finished run. |
| `:factory evidence summary` | Explain a run's changes, verification, cost and human steps |
| `:factory evidence trace` | Show check and requirement status for a run. |
| `:factory export` | Export editable sources and a pinned snapshot, no desktop app required to run. |
| `:factory fork-harness` | Fork work to another harness worker |
| `:factory fork-model` | Fork work to another model worker |
| `:factory gate` | Continue or hold a workflow gate, never approve a release. |
| `:factory graph` | Render the Factory stage graph |
| `:factory improve` | Prepare, search and compare improvements, never activate a factory. |
| `:factory improve capabilities` | List supported improvement engines and optional availability. |
| `:factory improve compare` | Run the single final held-out comparison for a candidate. |
| `:factory improve draft` | Emit an eligible proposed YAML, component creation requires --confirm. |
| `:factory improve import` | Import an external proposal without trusting its scores. |
| `:factory improve inspect` | Inspect an improvement plan, baseline and cumulative usage. |
| `:factory improve mcp` | Serve project-scoped Factory tools over stdio, no models at startup. |
| `:factory improve prepare` | Pin an improvement experiment without inference. |
| `:factory improve preview` | Show a candidate's protected diff. |
| `:factory improve search` | Run bounded held-in search with --live. |
| `:factory improve stage` | Audit and stage a project-relative proposal. |
| `:factory inbox` | Open the Factory Attention Inbox queues |
| `:factory init` | Create a FactorySpec from a template |
| `:factory init-policy` | Create .superqode/factory.yaml |
| `:factory inspect` | Inspect a factory run, pending gates and evidence without running work. |
| `:factory intake` | Authenticate inbound events and queue bounded work without starting agents. |
| `:factory intake receipts` | Inspect bounded reason codes for authenticated intake decisions. |
| `:factory intake receive` | Authenticate a saved webhook body and headers and queue work. |
| `:factory intake serve` | Listen on loopback behind the customer's HTTPS proxy, never run agents. |
| `:factory intake tick` | Queue each saved schedule once per interval, run it from cron or a launchd timer. |
| `:factory learn` | List guarded Factory Learn steering proposals |
| `:factory learn propose` | Draft a guarded steering proposal from a verified run |
| `:factory lineage` | Show model/harness/mode lineage |
| `:factory metrics` | Show Factory throughput, cost, and attention metrics |
| `:factory mode` | Set a factory route/mode such as private, cheap, best, or no-subscription. |
| `:factory mode best` | Prefer the best-quality model route |
| `:factory mode cheap` | Prefer the lower-cost model route |
| `:factory mode no-subscription` | Prefer local OSS and BYOK paths |
| `:factory mode private` | Prefer local private execution |
| `:factory models` | Inspect drafting and execution model setup |
| `:factory models --check-connections` | Check model connections without inference |
| `:factory monitor` | Run post-ship verification monitor on a delivery |
| `:factory operations` | Check readiness, prepare services and recover Factory sources/evidence. |
| `:factory operations acknowledge-recovery` | Confirm a recovered runtime with its digest and host probes. |
| `:factory operations check` | Inspect host readiness, --probe and --application run checks. |
| `:factory operations checkpoint` | Encrypt a stopped runtime and Git history, keep its key separately. |
| `:factory operations deploy` | Write a disabled one-shot service package, never install or start it. |
| `:factory operations handover` | Back up pinned Factory sources and explicitly selected historical evidence. |
| `:factory operations reactivate` | Re-enable a retired Factory with its receipt and host probes. |
| `:factory operations recover-runtime` | Restore an encrypted runtime checkpoint with execution disarmed. |
| `:factory operations restore` | Recover sources into a fresh project-local folder, historical evidence stays inert. |
| `:factory operations retention` | Preview generated-archive cleanup, apply only with the exact reviewed digest. |
| `:factory operations retire` | Retire the Factory with the reviewed digest, evidence is kept. |
| `:factory operations retire-preview` | Preview what retiring the Factory would cancel and keep. |
| `:factory operations verify` | Verify a package against its receipt digest. |
| `:factory operations verify-runtime` | Verify a runtime checkpoint's digest and key. |
| `:factory policy` | Show factory policy |
| `:factory pr` | Deliver a verified candidate to a pull request branch |
| `:factory pr open` | Push a verified branch and open a GitHub pull request |
| `:factory release-challenge` | Request a short-lived signature challenge for the exact verified change. |
| `:factory release-record` | Print the signed SuperGauge record of an authorized release. |
| `:factory resolve` | Print a pinned definition/component snapshot as JSON, without writes. |
| `:factory resolve-route` | Resolve a route through built-in defaults plus .superqode/factory.yaml. |
| `:factory revert` | One-click revert a direct-to-main Factory delivery |
| `:factory routes` | List model/harness routing presets |
| `:factory run` | Run a queued Factory WorkOrder |
| `:factory session` | Session model, harness and route |
| `:factory ship` | Ship a SuperGauge-verified change directly to main |
| `:factory show` | Show the FactorySpec, its release policy and recent runs. |
| `:factory sources` | Review and commit Factory source files to Git. |
| `:factory sources commit` | Commit reviewed Factory sources. |
| `:factory sources inspect` | Show changed Factory sources and the review digest to commit against. |
| `:factory space` | Manage multi-repo Agent Spaces and isolated worktree trials |
| `:factory start` | Show the next step toward a first verified Factory run |
| `:factory status` | Show factory metadata, routes, and lineage for a session. |
| `:factory studio` | Open the terminal Factory Studio view |
| `:factory submit` | Admit a materialized plan to WorkOrders without executing agents. |
| `:factory suite-gate` | Record an explicit workflow continuation, never authorize a release. |
| `:factory suite-inspect` | Inspect paired outcomes, usage and pending human gates. |
| `:factory suite-prepare` | Pin paired application projects and WorkOrders without model calls. |
| `:factory suite-retry` | Explicitly authorize another known-failed attempt, execute separately. |
| `:factory suite-run` | Advance existing WorkOrders, pause at gates and never deliver changes. |
| `:factory switch-harness` | Record a harness/orchestration switch |
| `:factory switch-model` | Record a model/provider switch |
| `:factory traces` | Inspect and export SuperTrace runs or draft learning cases |
| `:factory traces discard` | Discard a queued or retryable trace delivery |
| `:factory traces draft-case` | Draft a learning case from a recorded attempt |
| `:factory traces enqueue` | Queue a previewed trace for delivery |
| `:factory traces export` | Write metadata-only OTLP JSON |
| `:factory traces list` | List Factory runs with SuperTrace activity |
| `:factory traces preview` | Preview an export and get its approval digest |
| `:factory traces queue` | List trace deliveries and their status |
| `:factory traces rollout` | Manage a bounded Factory candidate rollout |
| `:factory traces rollout inspect` | Inspect a rollout's state and evidence |
| `:factory traces rollout prepare` | Prepare a rollout for a reviewed candidate |
| `:factory traces rollout queue` | Queue a baseline or candidate WorkOrder |
| `:factory traces rollout rollback` | Disable further candidate WorkOrders |
| `:factory traces send` | Send a queued trace to its approved destination |
| `:factory traces show` | Inspect a run's stages and recorded activity |
| `:factory traces withdraw-case` | Withdraw a reviewed learning case |
| `:factory trial` | Queue a WorkOrder from the Factory |
| `:factory validate` | Validate a definition and its components without model calls or writes. |
| `:factory verifier` | Draft and explicitly save project-specific protected acceptance probes. |
| `:factory verifier draft` | Draft protected acceptance probes from a checks file for review. |
| `:factory verifier generate` | Draft protected probes with a model for review, never installs them. |
| `:factory verifier install` | Save a reviewed verifier proposal with its exact digest and --confirm. |
| `:factory verify` | Run protected deterministic acceptance, never approve or release software. |
| `:factory worker` | Execute through existing durable workers, pending human gates remain paused. |
| `:factory workflow` | Inspect and edit repo-baked Factory workflow stages |
| `:factory workflow add-stage` | Add a custom stage to factory.yaml |
| `:factory workflow archetype` | Apply a starter workflow archetype |
| `:factory workflow connect` | Update upstream dependencies for a stage |
| `:factory workflow remove-stage` | Remove a stage from factory.yaml |
| `:factory workflow set-gate` | Toggle a human gate on a workflow stage |
| `:factory workflow show` | Show workflow stages, roles, and human gates |
| `:factory workflows` | List starter factory workflows |

## `:feedback`

| Command | Action |
| --- | --- |
| `:feedback` | Review and export a redacted diagnostic bundle |

## `:files`

| Command | Action |
| --- | --- |
| `:files` | Show project files |

## `:find`

| Command | Action |
| --- | --- |
| `:find` | Fuzzy search files |

## `:fork`

| Command | Action |
| --- | --- |
| `:fork` | Fork the current conversation into a new session |

## `:free`

| Command | Action |
| --- | --- |
| `:free` | Choose a free model route for the current harness |
| `:free live` | Refresh free-model availability from provider catalogs |
| `:free live openrouter` | Refresh free models from OpenRouter |
| `:free ready` | List free-model routes configured on this machine |

## `:fx`

| Command | Action |
| --- | --- |
| `:fx` | Show fx readiness and Vercel login state |
| `:fx connect` | Attach fx over ACP on your Vercel login |
| `:fx login` | Sign in with Vercel using the official fx login |
| `:fx status` | Check local fx install and Vercel login |

## `:gauge`

| Command | Action |
| --- | --- |
| `:gauge` | Emit and check Agent Quality Records. |
| `:gauge gate` | Exit non-zero when the record does not reach LEVEL. The CI verb. |
| `:gauge run` | Evaluate a harness and emit a record. |
| `:gauge show` | Print the record as a scorecard. |
| `:gauge verify` | Recompute what can be recomputed without re-running the agent. |

## `:gemini`

| Command | Action |
| --- | --- |
| `:gemini` | Manage Gemini CLI ACP sessions, extensions, MCP servers, and native commands |
| `:gemini connect` | Connect Gemini CLI over its official ACP path (`gemini --acp`) |
| `:gemini doctor` | Check Gemini CLI binary, version, and ACP readiness |
| `:gemini extensions` | Manage Gemini CLI extensions via `gemini extensions` |
| `:gemini help` | Show Gemini CLI commands available inside SuperQode |
| `:gemini hooks` | Manage Gemini CLI hooks via `gemini hooks` |
| `:gemini mcp` | Manage Gemini CLI MCP servers via `gemini mcp` |
| `:gemini model` | Select or inspect the active Gemini CLI model |
| `:gemini native` | Open Gemini CLI directly or browse its `--help` tree |
| `:gemini skills` | Manage Gemini CLI skills via `gemini skills` |
| `:gemini slash` | List Gemini CLI slash commands advertised over ACP |
| `:gemini status` | Inspect Gemini CLI installation and ACP connection status |
| `:gemini update` | Update Gemini CLI via npm (`@google/gemini-cli`) |
| `:gemini version` | Show the installed Gemini CLI version |

## `:grep`

| Command | Action |
| --- | --- |
| `:grep` | Search the workspace |

## `:grok`

| Command | Action |
| --- | --- |
| `:grok` | Connect Grok Build, xAI's own agent (ACP) |
| `:grok api` | Import the CLI session for SuperQode's native harness (opt-in) |
| `:grok cli` | Connect the Grok CLI subscription loop (`grok -p --output-format streaming-json`) |
| `:grok connect` | Connect Grok Build over ACP |
| `:grok doctor` | Diagnose Grok CLI installation and environment health |
| `:grok du` | Show ~/.grok disk usage and worktrees |
| `:grok effort` | Show or set Grok Build reasoning effort |
| `:grok help` | Show Grok commands available inside SuperQode |
| `:grok inspect` | Show discovered Grok configuration, permissions, hooks, and skills |
| `:grok login` | Show Grok browser and device login commands |
| `:grok mcp` | Manage Grok MCP servers (list, doctor, add, enable, disable, remove) |
| `:grok memory` | Clear Grok workspace cross-session memory |
| `:grok model` | Pick a Grok subscription model and connect |
| `:grok models` | Pick a Grok subscription model from the live catalog |
| `:grok native` | Open the installed Grok CLI or pass it arguments |
| `:grok permissions` | Read or edit native ~/.grok/config.toml permissions and rules |
| `:grok plugin` | Manage Grok plugins (list, install, uninstall, update, enable, disable, details, validate, marketplace) |
| `:grok sessions` | List, search, or delete saved Grok sessions |
| `:grok status` | Check Grok CLI and login readiness |
| `:grok update` | Update Grok CLI and refresh subscription models |
| `:grok usage` | Show Grok version, models, skills, and plan usage info |
| `:grok worktree` | Manage Grok git worktrees (list, show, gc, rm, clean-artifacts) |

## `:harness`

| Command | Action |
| --- | --- |
| `:harness` | Load or inspect a HarnessSpec |
| `:harness all` | Browse the full built-in harness catalog |
| `:harness atif-recover` | Recover complete ATIF v2 events offline without replaying actions. |
| `:harness audit-candidate` | Audit a candidate HarnessSpec before apply |
| `:harness auto-bench` | Benchmark harness candidates |
| `:harness bench` | Run a fixed-model, multi-harness reproducibility benchmark. |
| `:harness bench-verify` | Verify a HarnessBench package without executing its model calls. |
| `:harness candidates` | Manage self-improvement candidate history |
| `:harness candidates export` | Export candidate history as optimizer trace-evidence markdown. |
| `:harness candidates list` | Show accepted and rejected harness candidates |
| `:harness candidates show` | Show one recorded self-improvement candidate. |
| `:harness compile` | Print the effective HarnessSpec and resolved runtime policy. |
| `:harness current` | Show the effective harness for the current project. |
| `:harness customize` | Create or edit a custom harness specification |
| `:harness decision` | Evaluate a typed decision pack with the selected provider. |
| `:harness decision-providers` | List available SystemOne decision providers. |
| `:harness decision-report` | Compare intended decisions with policy or explicit human labels (JSON). |
| `:harness diff` | Diff two HarnessSpecs |
| `:harness doctor` | Check active or selected harness |
| `:harness drain` | Execute pending durable inputs for one harness session. |
| `:harness drift` | Check whether a harness does what its spec declares. |
| `:harness eval` | Run HarnessSpec eval tasks |
| `:harness eval-packs` | List bundled HarnessSpec eval packs, or show one pack path. |
| `:harness events` | Show persisted run event timeline |
| `:harness evidence` | Show run evidence and validation |
| `:harness explain` | Explain a HarnessSpec |
| `:harness fork` | Fork a persisted run at an event index |
| `:harness graph` | Show the planned harness graph |
| `:harness import-agent` | Compile a concise SuperQode agent.yaml into a HarnessSpec. |
| `:harness import-omnigent` | Convert an Omnigent agent.yaml into a SuperQode HarnessSpec. |
| `:harness improve` | Improve a HarnessSpec from mined failures |
| `:harness inbox` | Manage queued harness inputs |
| `:harness inbox add` | Admit a prompt to a durable harness session inbox. |
| `:harness inbox list` | List durable harness session inputs. |
| `:harness inbox recover` | Recover stale running inbox inputs back to pending. |
| `:harness init` | Create a HarnessSpec from wizard defaults |
| `:harness inspect` | Summarize the active HarnessSpec |
| `:harness list` | List built-in, file, registry, and installed Python harnesses. |
| `:harness list-backends` | List HarnessSpec backends |
| `:harness list-templates` | List built-in harness templates. |
| `:harness logbook` | Manage the self-improvement logbook |
| `:harness logbook export` | Export the logbook as optimizer trace-evidence markdown. |
| `:harness logbook prune` | Prune stale self-improvement memory |
| `:harness logbook show` | Show the self-improvement logbook. |
| `:harness logbook update` | Merge mined failures into the self-improvement logbook. |
| `:harness mine-failures` | Mine self-improvement failures from harness JSON |
| `:harness observability` | Inspect/export harness observability |
| `:harness observability export` | Export a harness run tree to local JSONL and optional configured sinks. |
| `:harness observability status` | Show local and optional external observability sink status. |
| `:harness optimize` | Optimize a HarnessSpec through metaharness |
| `:harness optimize-inspect` | Inspect a harness optimization run |
| `:harness optimize-ledger` | Show harness optimization candidates |
| `:harness optimize-omni` | Stage a HarnessSpec candidate with GEPA Omni |
| `:harness promote` | Stage, canary, activate, inspect, or roll back HarnessSpecs. |
| `:harness promote activate` | Activate only after live held-out evidence and contextual policy approval. |
| `:harness promote canary` | Route a deterministic percentage of WorkOrders to the candidate. |
| `:harness promote rollback` | Stop a canary or restore the verified pre-promotion snapshot. |
| `:harness promote select` | Explain deterministic canary selection for a routing key. |
| `:harness promote stage` | Require audit and held-out gates, then stage a rollback-safe candidate. |
| `:harness promote status` | Show current promotion state and its append-only history. |
| `:harness protocol` | Inspect and validate the Harness Protocol v1 control plane. |
| `:harness protocol conformance` | Check the reference adapter or a named installed harness. |
| `:harness protocol describe` | Describe the protocol or one of its reference adapter types. |
| `:harness protocol list` | List built-in and installed Python harnesses. |
| `:harness refine` | Open Harness2 task refinement |
| `:harness refine apply` | Apply a checked refinement patch |
| `:harness refine cancel` | Cancel a saved refinement job |
| `:harness refine inspect` | Inspect a saved refinement job |
| `:harness refine resume` | Open a refinement job to resume |
| `:harness registry` | Manage the local harness registry |
| `:harness registry install` | Install a local registry HarnessSpec into this project. |
| `:harness registry list` | List local registry entries. |
| `:harness registry publish` | Publish a validated HarnessSpec to the local registry. |
| `:harness replay` | Show replay plan for a persisted run |
| `:harness run` | Run a HarnessSpec task |
| `:harness runs` | List persisted harness runs |
| `:harness show` | Show one selectable harness by name or spec path. |
| `:harness status` | Show the active harness and its runtime status |
| `:harness strands` | Show separate Strands runtime setup commands. |
| `:harness strands doctor` | Check the isolated Strands runtime without model calls. |
| `:harness strands setup` | Explicitly install the isolated Strands runtime. |
| `:harness switch` | Switch harness while retaining session context where supported |
| `:harness templates` | List HarnessSpec templates |
| `:harness test` | Run HarnessSpec checks |
| `:harness tune` | Improve SystemOne decisions from examples you review. |
| `:harness use` | Set the project's default harness. |
| `:harness validate` | Validate a HarnessSpec |
| `:harness wizard` | Create a HarnessSpec from wizard defaults |
| `:harness worker` | Run a durable harness inbox worker. |

## `:health`

| Command | Action |
| --- | --- |
| `:health` | Show provider health checks and setup guidance |

## `:help`

| Command | Action |
| --- | --- |
| `:help` | Show help |

## `:hf`

| Command | Action |
| --- | --- |
| `:hf` | Search Hugging Face models, downloads and endpoints |

## `:history`

| Command | Action |
| --- | --- |
| `:history` | Show recent prompt and command history |
| `:history clear` | Clear saved prompt and command history |
| `:history earlier` | Load an earlier transcript page |
| `:history later` | Load a later transcript page |
| `:history search` | Search and reuse a previous prompt |

## `:history-search`

| Command | Action |
| --- | --- |
| `:history-search` | Search and reuse a previous prompt |

## `:home`

| Command | Action |
| --- | --- |
| `:home` | Return to the welcome screen |

## `:hotkeys`

| Command | Action |
| --- | --- |
| `:hotkeys` | Search effective shortcuts by scope |

## `:hub`

| Command | Action |
| --- | --- |
| `:hub` | Discover every harness available through SuperQode. |
| `:hub custom` | Browse project and user-defined harnesses |
| `:hub list` | List or search the complete Harness Hub. |
| `:hub off` | Hide the Harness Hub panel |
| `:hub ready` | Browse harnesses ready to use on this machine |
| `:hub setup` | Browse harnesses that need installation or configuration |
| `:hub show` | Show one harness and its setup or continuity information. |

## `:image`

| Command | Action |
| --- | --- |
| `:image` | Attach an image from the clipboard or a file |

## `:img`

| Command | Action |
| --- | --- |
| `:img` | Attach an image from the clipboard or a file |

## `:init`

| Command | Action |
| --- | --- |
| `:init` | Initialize SuperQode in current directory. |

## `:keys`

| Command | Action |
| --- | --- |
| `:keys` | Show the effective keyboard reference |

## `:local`

| Command | Action |
| --- | --- |
| `:local` | Local Agentic Coding stack doctor |
| `:local airplane` | Prepare and verify strict offline local coding sessions. |
| `:local airplane doctor` | Check Airplane Mode readiness without writing files. |
| `:local airplane health` | Show best-effort thermal, memory, battery, and load signals. |
| `:local airplane index` | Build or rebuild the local SQLite code-search index. |
| `:local airplane models` | Show neutral model-fit suggestions for this machine. |
| `:local airplane prepare` | Prepare offline Airplane Mode |
| `:local airplane smoke` | Fast offline smoke test for search roots and network-denial policy. |
| `:local bench` | Measure TTFT and decode speed on local endpoints with a coding prompt. |
| `:local build` | Guided local harness builder |
| `:local check` | Check a local sample edit with up to six turns |
| `:local doctor` | Recommend engine + model for this machine |
| `:local eval` | Advanced: evaluate local coding tasks with explicit consent |
| `:local guardrails` | Recommend conservative local runtime limits for this machine. |
| `:local init` | Generate a local-first harness |
| `:local install` | Install a local runtime, then show how to start coding (no model downloads). |
| `:local labs` | Discover local-friendly model labs from models.dev. |
| `:local migrate` | Plan prompt/skill migration to local models |
| `:local models` | List chat-capable models for local providers. |
| `:local optimize` | Benchmark local model routing |
| `:local pack` | Create and manage project-owned model policy packs. |
| `:local pack init` | Create a project-owned model policy pack |
| `:local packs` | List model policy packs |
| `:local promote` | Advanced: import passing local model evidence |
| `:local search` | Search the trusted catalog for a model and how to get it. |
| `:local serve` | Start a local model server as a managed background daemon. |
| `:local servers` | Show local model server status |
| `:local setup` | TUI-first local model setup guide |
| `:local smoke` | Run local model smoke checks |
| `:local start` | Start an installed local model with a native harness |
| `:local stop` | Stop a managed local model server |
| `:local trending` | Browse trending models on Hugging Face |
| `:local warm` | Preload a local model and report first-token latency. |

## `:log`

| Command | Action |
| --- | --- |
| `:log` | Show or change transcript logging detail |

## `:ls`

| Command | Action |
| --- | --- |
| `:ls` | List saved sessions |

## `:m`

| Command | Action |
| --- | --- |
| `:m` | Choose Chat, Build or Plan task mode |

## `:mcp`

| Command | Action |
| --- | --- |
| `:mcp` | Show MCP status |
| `:mcp add` | Add an MCP server configuration |
| `:mcp attach` | Stage an MCP resource or prompt for the next task |
| `:mcp connect` | Connect configured MCP servers |
| `:mcp disconnect` | Disconnect a configured MCP server |
| `:mcp doctor` | Check MCP server configuration and connectivity |
| `:mcp list` | Inspect shared MCP configuration, credentials are omitted. |
| `:mcp login` | Login one configured MCP server. |
| `:mcp logout` | Logout one configured MCP server. |
| `:mcp panel` | Live MCP status, login, retry and cancellation |
| `:mcp prompts` | List prompts provided by connected MCP servers |
| `:mcp reconnect` | Reconnect one configured MCP server. |
| `:mcp reload` | Reload MCP configuration and connections |
| `:mcp resources` | List resources provided by connected MCP servers |
| `:mcp status` | Show MCP server connection states and tool counts |
| `:mcp tools` | List connected MCP tools |

## `:memory`

| Command | Action |
| --- | --- |
| `:memory` | Show agent memory status |
| `:memory doctor` | Check memory provider readiness |
| `:memory export` | Export memory JSON |
| `:memory forget` | Delete a local memory |
| `:memory providers` | List memory providers |
| `:memory remember` | Store an explicit local memory |
| `:memory search` | Search agent memory |
| `:memory status` | Show memory provider status. |

## `:mode`

| Command | Action |
| --- | --- |
| `:mode` | Choose Chat, Build or Plan |
| `:mode build` | Switch to the coding harness |
| `:mode chat` | Switch to Local/BYOK direct model chat |
| `:mode plan` | Switch to planning before edits |

## `:model`

| Command | Action |
| --- | --- |
| `:model` | Show or switch models |
| `:model doctor` | Inspect the active model's setup and capabilities |
| `:model reasoning` | Show or set the session's model reasoning override |
| `:model switch` | Switch to a provider/model or a model on the current provider |
| `:model temperature` | Show or set the session's model temperature override |

## `:model-guide`

| Command | Action |
| --- | --- |
| `:model-guide` | Recommend models for a coding task and budget |

## `:models`

| Command | Action |
| --- | --- |
| `:models` | Browse the model catalog |
| `:models cached` | List cached local model artifacts |
| `:models convert-mlx` | Convert a Hugging Face model to MLX (optionally upload to your repo). |
| `:models download` | Download a model artifact |
| `:models hub` | Search the Hugging Face Hub for downloadable models. |
| `:models providers` | List every provider in the catalog (curated marked with &#42;). |
| `:models rm` | Delete cached models whose id contains PATTERN (frees disk). |
| `:models show` | Show details for a model. MODEL_REF is `provider/model` or a model id. |

## `:muse`

| Command | Action |
| --- | --- |
| `:muse` | Show Muse Code readiness and launch handoff |
| `:muse login` | Sign in to Meta with the official muse login |
| `:muse status` | Check local Muse Code install and credential |

## `:muse-code`

| Command | Action |
| --- | --- |
| `:muse-code` | Connect to Muse Code using its installed runtime |

## `:mux`

| Command | Action |
| --- | --- |
| `:mux` | Manage multi-agent TUI panes, Attention Rail, splits, zoom, and git worktrees |
| `:mux cleanup` | Remove a pane's isolated git worktree |
| `:mux close` | Close a multiplexer pane (add --cleanup to remove its worktree) |
| `:mux diff` | Show git status and diff summary for a worktree pane |
| `:mux list` | List all SuperQode multiplexer panes and their live status |
| `:mux new` | Open a new SuperQode agent pane (optional --worktree) |
| `:mux next` | Jump to next agent pane needing attention |
| `:mux rail` | Toggle the left Attention Rail |
| `:mux split` | Toggle side-by-side multi-agent split view |
| `:mux switch` | Switch active multiplexer pane by id, number, or name |
| `:mux zoom` | Toggle zoomed single-pane focus |

## `:open`

| Command | Action |
| --- | --- |
| `:open` | Open a file or bookmark |

## `:optimize`

| Command | Action |
| --- | --- |
| `:optimize` | Show Jev Tool Routing launcher status |
| `:optimize bench` | Run the local labeled Jev Tool Routing benchmark. |
| `:optimize disable` | Remove selected &#42;-jev launchers |
| `:optimize doctor` | Detect harnesses and show their integration method. |
| `:optimize enable` | Create local &#42;-jev launchers |
| `:optimize env` | Print the ephemeral launch configuration without starting anything. |
| `:optimize mcp` | Run Jev Tool Routing as a local MCP server over stdio. |
| `:optimize run` | Start the local gateway and run HARNESS, pass harness flags after --. |
| `:optimize setup` | Check local readiness and print non-persistent launch commands. |
| `:optimize status` | Show managed Jev launcher configuration and file health. |
| `:optimize uninstall` | Remove every managed &#42;-jev launcher |
| `:optimize verify` | Verify the local adapter and Jev decision path for HARNESS. |

## `:output`

| Command | Action |
| --- | --- |
| `:output` | Preview local shell output and stage an excerpt |

## `:paste`

| Command | Action |
| --- | --- |
| `:paste` | Attach an image from clipboard or path |

## `:permissions`

| Command | Action |
| --- | --- |
| `:permissions` | Show permission policy and pending approvals |

## `:pi`

| Command | Action |
| --- | --- |
| `:pi` | Show PiPy harness commands, alias for :pipy |

## `:pipy`

| Command | Action |
| --- | --- |
| `:pipy` | Show PiPy harness session and model commands |
| `:pipy compact` | Summarise older context and keep working |
| `:pipy export` | Export the current branch as Markdown |
| `:pipy fork` | Copy this session into a new one |
| `:pipy help` | Show the PiPy harness command catalog |
| `:pipy model` | Switch the model for the next turn |
| `:pipy name` | Name this session |
| `:pipy new` | Start a fresh session in this directory |
| `:pipy prompt` | Run a prompt template by name |
| `:pipy resume` | Reopen a previous session for this directory |
| `:pipy session` | Show this session's id, path and stats |
| `:pipy skill` | Invoke a skill by name |
| `:pipy tree` | Move to another point in the session tree |

## `:plan`

| Command | Action |
| --- | --- |
| `:plan` | Create or review a plan before executing tools |
| `:plan approve` | Approve and execute the pending planned request |
| `:plan clear` | Discard the pending plan |
| `:plan edit` | Edit the pending planned request |
| `:plan off` | Disable analysis-only plan mode |
| `:plan on` | Enable analysis-only plan mode for new prompts |
| `:plan reject` | Reject the pending plan |
| `:plan review` | Review the pending planned request and proposed approach |
| `:plan run` | Execute the pending planned request |
| `:plan status` | Show plan mode and pending plan status |

## `:plugin`

| Command | Action |
| --- | --- |
| `:plugin` | Manage installed SuperQode plugins |

## `:plugins`

| Command | Action |
| --- | --- |
| `:plugins` | List local plugin manifests |
| `:plugins add` | Install a local plugin package |
| `:plugins disable` | Disable a plugin id |
| `:plugins doctor` | Validate local plugin manifests |
| `:plugins enable` | Enable a plugin id |
| `:plugins list` | List discoverable plugins. |
| `:plugins show` | Show one plugin manifest. |
| `:plugins validate` | Validate a plugin manifest file. |

## `:policy`

| Command | Action |
| --- | --- |
| `:policy` | Show permission policy |
| `:policy explain` | Explain a read-only projected policy decision. |
| `:policy init` | Create .superqode/policy.yaml with secure builder defaults. |
| `:policy show` | Show merged layers, redacted credential bindings, and guardrails. |

## `:prime`

| Command | Action |
| --- | --- |
| `:prime` | Show Prime Agent connection and session commands |
| `:prime agents` | List Prime Agent sessions and child agents |
| `:prime autonomous` | Show or set Prime Agent autonomous completion gates |
| `:prime connect` | Connect to Prime Agent through its native Python RPC |
| `:prime depth` | Show or set Prime Agent recursion depth |
| `:prime doctor` | Check Prime Agent installation and services |
| `:prime goal` | Show or set a persistent Prime Agent goal |
| `:prime help` | Show the Prime Agent command catalog |
| `:prime local` | Discover local models available to Prime Agent |
| `:prime login` | Authenticate through Prime Agent's own login flow |
| `:prime models` | Browse Prime Agent models |
| `:prime packages` | Show Prime Agent package integrations |
| `:prime schedule` | Show Prime Agent scheduled work |
| `:prime status` | Inspect the current Prime Agent connection |
| `:prime update` | Run Prime Agent's own updater |

## `:prime-agent`

| Command | Action |
| --- | --- |
| `:prime-agent` | Show Prime Agent commands, alias for :prime |

## `:profiles`

| Command | Action |
| --- | --- |
| `:profiles` | List built-in SuperQode harness profiles. |
| `:profiles list` | List harness profiles. |

## `:prompt`

| Command | Action |
| --- | --- |
| `:prompt` | Load prompt text from a file |

## `:provider`

| Command | Action |
| --- | --- |
| `:provider` | Manage model providers, alias for :providers |

## `:providers`

| Command | Action |
| --- | --- |
| `:providers` | Manage BYOK (Bring Your Own Key) providers. |
| `:providers doctor` | Diagnose provider setup |
| `:providers ds4` | Manage the local DS4 (DeepSeek V4 / V4.1) server. |
| `:providers free` | List free-model routes and setup requirements |
| `:providers free --live` | Refresh free-model availability from provider catalogs |
| `:providers free --live litellm` | Refresh free-model metadata from LiteLLM |
| `:providers free --live models-dev` | Refresh free-model metadata from models.dev |
| `:providers free --live openrouter` | Refresh free-model availability from OpenRouter |
| `:providers guide` | Show provider setup and model quality labels. |
| `:providers list` | List available BYOK providers. |
| `:providers mlx` | Manage a local MLX model server on Apple Silicon |
| `:providers models` | List provider models |
| `:providers monty` | Manage optional Monty sandboxed Python REPL support. |
| `:providers recommend` | Recommend models by task with cost/context/tool labels. |
| `:providers scan-free` | Scan known free-tier, starter-credit, ACP, and local inference paths. |
| `:providers show` | Show details for a specific provider. |
| `:providers smoke` | Run provider smoke checks |
| `:providers test` | Test connection to a provider. |
| `:providers use` | Select a provider and model for the current harness |

## `:pydantic-coder`

| Command | Action |
| --- | --- |
| `:pydantic-coder` | Inspect the experimental Pydantic Coder ACP connector |
| `:pydantic-coder chat` | Connect through the TUI ACP flow, advanced options use the terminal CLI |
| `:pydantic-coder doctor` | Check the separately installed Pydantic Coder runtime |
| `:pydantic-coder serve` | Show how to launch the ACP stdio server in a terminal |
| `:pydantic-coder setup` | Install the optional pinned Pydantic Coder runtime |

## `:q`

| Command | Action |
| --- | --- |
| `:q` | Exit SuperQode |

## `:queue`

| Command | Action |
| --- | --- |
| `:queue` | Show queued type-ahead messages |
| `:queue add` | Queue a follow-up prompt while a task runs |
| `:queue clear` | Clear queued messages |
| `:queue drop` | Remove one queued prompt or clear the queue |
| `:queue edit` | Load a queued prompt for editing |
| `:queue move` | Reorder queued prompts |
| `:queue send` | Resume sending queued prompts when the agent is idle |

## `:quit`

| Command | Action |
| --- | --- |
| `:quit` | Exit SuperQode |

## `:quorum`

| Command | Action |
| --- | --- |
| `:quorum` | Cross-model review and SuperGauge checks with installed native CLIs. |
| `:quorum author` | Draft tests into a staging directory. Sealed tests stay unchanged. |
| `:quorum detect` | List installed official coding-agent CLIs Quorum can call. |
| `:quorum doctor` | Check native CLIs, Selenium, Python contracts, mobile toolchains, and the test seal. |
| `:quorum form` | Suggest a team from approved agents. Model planning is optional. |
| `:quorum init` | Write .superqode/quorum.yaml and .superqode/verify.yaml. |
| `:quorum preview` | See the team, steps and expected calls without dispatching a model. |
| `:quorum qualify-local` | Qualify an installed Ollama model for read-only review. |
| `:quorum resume` | Resume a paused workflow. |
| `:quorum review` | Run a cross-model review of the current git diff. |
| `:quorum run` | Start a saved or explicitly selected Quorum team. |
| `:quorum seal` | Seal tests and Pact contracts, or check the current seal. |
| `:quorum setup` | Add repo-owned Python browser tests, contracts, MCP, and CI templates. |
| `:quorum status` | Print the latest Quorum run, or one run id. |
| `:quorum verify` | Run the cross-model review and the deterministic SuperGauge checks. |
| `:quorum watch` | Follow workflow progress. |
| `:quorum workflow` | Manage workflows, results and reviewed changes. |
| `:quorum workflow apply` | Apply the reviewed candidate by digest. |
| `:quorum workflow export` | Export reusable settings or preview a Factory with --factory. |
| `:quorum workflow init` | Choose a writer and independent reviewers. |
| `:quorum workflow list` | Browse saved workflows. |
| `:quorum workflow preview` | Check the call budget and automated checks. |
| `:quorum workflow resume` | Resume the first unfinished stage. |
| `:quorum workflow run` | Run plan, build, verification and optional release review. |
| `:quorum workflow status` | Inspect a workflow receipt and candidate digest. |

## `:recipe`

| Command | Action |
| --- | --- |
| `:recipe` | List reusable workflows or run a named recipe |
| `:recipe doctor` | Validate a recipe's tools and inputs |
| `:recipe info` | Show a recipe's steps and required inputs |
| `:recipe list` | List available reusable recipes |
| `:recipe run` | Run a named recipe with supplied inputs |

## `:recipes`

| Command | Action |
| --- | --- |
| `:recipes` | List reusable workflows or run a named recipe |
| `:recipes list` | List available reusable recipes |

## `:recommend`

| Command | Action |
| --- | --- |
| `:recommend` | Recommend models for a coding task and budget |

## `:redo`

| Command | Action |
| --- | --- |
| `:redo` | Restore an undone task |

## `:reject`

| Command | Action |
| --- | --- |
| `:reject` | Reject a pending tool call |
| `:reject all` | Reject all pending file changes |

## `:remote`

| Command | Action |
| --- | --- |
| `:remote` | Private remote access for iPhone, iPad &amp; Apple Watch (Bring Your Own Tailscale) |
| `:remote approve` | Approve a pending iPhone/iPad pairing request |
| `:remote deny` | Deny a pending pairing request |
| `:remote pair` | Generate a fresh 5-minute single-use pairing code |
| `:remote revoke` | Immediately revoke a paired device |
| `:remote start` | Start private Tailscale listener and show pairing QR code |
| `:remote status` | Show Tailscale status, paired devices, and pending approvals |
| `:remote stop` | Stop private remote access listener |

## `:resume`

| Command | Action |
| --- | --- |
| `:resume` | Continue last session or open browser |

## `:retry`

| Command | Action |
| --- | --- |
| `:retry` | Retry the last user message |

## `:rewind`

| Command | Action |
| --- | --- |
| `:rewind` | Edit &amp; resend a previous message (Esc Esc) |

## `:rlm`

| Command | Action |
| --- | --- |
| `:rlm` | Show native RLM harness session and delegation commands |
| `:rlm a2a` | Open optional A2A setup, peer keys and credit limits |
| `:rlm agents` | List live recursive child agents |
| `:rlm attach` | Attach to the active resident RLM turn |
| `:rlm autonomous` | Enable completion gates: autonomous [gate], off |
| `:rlm budget` | Show the shared inference allowance and unsettled usage |
| `:rlm cancel` | Cancel a running child: cancel &lt;id&gt; |
| `:rlm compact` | Compact older conversation context |
| `:rlm delegations` | Show durable A2A tasks and unknown usage |
| `:rlm detach` | Leave the worker running without cancelling it |
| `:rlm export` | Export the current session branch as Markdown |
| `:rlm follow-up` | Continue a retained child: follow-up &lt;agent-id&gt; &lt;prompt&gt; |
| `:rlm fork` | Fork the current session branch |
| `:rlm goal` | Set a persistent goal: goal &lt;text&gt;, off |
| `:rlm help` | Show the native RLM command catalog |
| `:rlm history` | Search branch history or read a handle: history read &lt;id&gt; [start] [size] |
| `:rlm inbox` | Read retained root messages without waking a model |
| `:rlm job` | Inspect, read, wait, cancel or reconcile a command job |
| `:rlm jobs` | List durable command jobs |
| `:rlm message` | Deliver an inbox message: message &lt;agent-id&gt; &lt;text&gt; |
| `:rlm peers` | Show explicitly enabled A2A routes |
| `:rlm policy` | Show the persistent goal and autonomous completion policy |
| `:rlm reconcile` | Attach verified remote work: reconcile &lt;handle&gt; &lt;task-id&gt; &lt;reason&gt; |
| `:rlm routing` | Show the active worker's A2A policy |
| `:rlm sandbox` | Show the execution boundary: sandbox [doctor] |
| `:rlm send` | Queue a follow-up for a child: send &lt;id&gt; &lt;message&gt; |
| `:rlm session` | Show the native RLM session and Python continuity |
| `:rlm settings` | Configure tools, sandbox, observations and shared budgets for a new session |
| `:rlm status` | Show the resident root worker and active turn |
| `:rlm steer` | Steer a running child: steer &lt;id&gt; &lt;instruction&gt; |
| `:rlm stop` | Stop the resident root worker |
| `:rlm tools` | Show active tools and model behavior |
| `:rlm tree` | Move to another session-tree entry |
| `:rlm usage` | Show subcall, child-agent and context accounting |

## `:runs`

| Command | Action |
| --- | --- |
| `:runs` | Inspect live runs, child agents and WorkOrder tasks |

## `:runtime`

| Command | Action |
| --- | --- |
| `:runtime` | List or switch runtime backends |
| `:runtime adk` | Select the Google ADK runtime |
| `:runtime builtin` | Select SuperQode's native agent runtime |
| `:runtime codex-cli` | Select the installed Codex CLI runtime |
| `:runtime codex-sdk` | Select the Codex Python SDK runtime |
| `:runtime copilot-sdk` | Select the GitHub Copilot Python SDK runtime |
| `:runtime doctor` | Check runtime backend readiness |
| `:runtime list` | Show installed and available runtimes. |
| `:runtime openai-agents` | Select the OpenAI Agents SDK runtime |
| `:runtime pydanticai` | Select the PydanticAI runtime |
| `:runtime setup` | Show optional vendor runtime installation and authentication steps. |

## `:sandbox`

| Command | Action |
| --- | --- |
| `:sandbox` | run commands away from your own shell |
| `:sandbox doctor` | Check sandbox providers |
| `:sandbox run` | Run a command through a sandbox backend |

## `:search`

| Command | Action |
| --- | --- |
| `:search` | Search the transcript, repeat to visit the next match |

## `:search-history`

| Command | Action |
| --- | --- |
| `:search-history` | Search and reuse a previous prompt |

## `:select`

| Command | Action |
| --- | --- |
| `:select` | Select transcript text for copying |
| `:select response` | Select the latest agent answer for copying |
| `:select transcript` | Open selectable conversation transcript |

## `:serve`

| Command | Action |
| --- | --- |
| `:serve` | Run SuperQode service commands |
| `:serve a2a` | Expose a HarnessSpec as an A2A 1.0 HTTP+JSON agent. |
| `:serve acp` | Run SuperQode as an ACP agent on stdio (Zed, JetBrains, Neovim, ...). |
| `:serve api` | Serve the local session switchboard API. |
| `:serve decisions` | Serve the SystemOne decision routing HTTP and MCP endpoints. |
| `:serve harness` | Expose HarnessSpec workflows as MCP tools. |
| `:serve jev` | Serve the Jev Tool Routing HTTP API and MCP endpoint. |
| `:serve optimize` | Run the local multi-protocol Jev Tool Routing gateway. |
| `:serve status` | Show status of running servers. |
| `:serve uhp` | Expose a HarnessSpec as a native UHP 2026-08-11 HTTP server. |
| `:serve web` | Start the web server for browser-based TUI. |

## `:session`

| Command | Action |
| --- | --- |
| `:session` | Show current session info |
| `:session rename` | Rename the current session |

## `:sessions`

| Command | Action |
| --- | --- |
| `:sessions` | Open searchable session browser |
| `:sessions children` | List child sessions for a session. |
| `:sessions delete` | Delete a stored session. |
| `:sessions export` | Export a stored session (markdown, json, or a shareable html page). |
| `:sessions fork-agent` | Fork a session and tag the fork for another coding agent. |
| `:sessions graph` | Show the durable switchboard session graph. |
| `:sessions handoff` | Create or deliver a cross-session handoff packet. |
| `:sessions history` | Show recent messages for a session. |
| `:sessions info` | Show switchboard metadata for a session. |
| `:sessions list` | List stored sessions. |
| `:sessions rename` | Rename a saved session title |
| `:sessions resume` | Open session browser or resume by id |
| `:sessions show` | Show a stored session. |
| `:sessions switch` | Set or show the active switchboard session. |
| `:sessions tree` | Show session fork lineage. |

## `:sessions-current`

| Command | Action |
| --- | --- |
| `:sessions-current` | Show the active session's identity and connection |

## `:set`

| Command | Action |
| --- | --- |
| `:set` | Enable or disable optional Vim navigation with vim or novim |
| `:set novim` | Disable optional Vim mode |
| `:set vim` | Enable optional Vim mode |

## `:settings`

| Command | Action |
| --- | --- |
| `:settings` | Appearance: themes, spacing, motion, icons, cursor and mouse |

## `:share`

| Command | Action |
| --- | --- |
| `:share` | Show local session sharing options |
| `:share create` | Create a portable share artifact |
| `:share export` | Export a saved session as Markdown or JSON |
| `:share import` | Import a portable share artifact |
| `:share list` | List local share artifacts |
| `:share revoke` | Delete a local share artifact |

## `:sidebar`

| Command | Action |
| --- | --- |
| `:sidebar` | Toggle the sidebar |

## `:skillopt`

| Command | Action |
| --- | --- |
| `:skillopt` | Optimize markdown skills with bounded edits and eval gates. |
| `:skillopt check` | Check a staged skill candidate |
| `:skillopt export` | Export a SkillOpt workspace |

## `:skills`

| Command | Action |
| --- | --- |
| `:skills` | List local skills |
| `:skills add` | Create a local skill template |
| `:skills disable` | Disable a local skill |
| `:skills doctor` | Validate local skill definitions |
| `:skills enable` | Enable a local skill |
| `:skills import` | Import a local skill file or directory |
| `:skills info` | Show a skill's instructions and metadata |
| `:skills list` | List available local skills |
| `:skills optimize` | Run GEPA skill optimization |
| `:skills remove` | Remove a local skill |
| `:skills search` | Search local skills by name or description |

## `:stash`

| Command | Action |
| --- | --- |
| `:stash` | Restore a stashed prompt draft (Ctrl+G to stash) |
| `:stash clear` | Discard saved prompt drafts |
| `:stash list` | List stashed prompt drafts |

## `:status`

| Command | Action |
| --- | --- |
| `:status` | Show runtime, model, harness, and session |

## `:steer`

| Command | Action |
| --- | --- |
| `:steer` | Send an instruction to influence the running task |

## `:summary`

| Command | Action |
| --- | --- |
| `:summary` | Show the current task and its recorded changes |

## `:superagent`

| Command | Action |
| --- | --- |
| `:superagent` | Use repository engineers from the running local engine. |
| `:superagent attention` | List pending Factory, Quorum and memory decisions. |
| `:superagent draft` | Save a bounded WorkOrder without starting it. |
| `:superagent list` | List engineers in this checkout. |
| `:superagent preview` | Explain matching SpecMem context for a task. |
| `:superagent start` | Start or queue a bound task using Ask permissions. |

## `:sw`

| Command | Action |
| --- | --- |
| `:sw` | Alias for session switchboard |

## `:switchboard`

| Command | Action |
| --- | --- |
| `:switchboard` | Open session graph cockpit |
| `:switchboard approvals` | Show cross-agent approval inbox |
| `:switchboard children` | List child/fork/agent sessions |
| `:switchboard fork-agent` | Fork session to a named coding agent |
| `:switchboard graph` | Show durable session tree |
| `:switchboard handoff` | Send context to another session |
| `:switchboard history` | Show recent session messages |
| `:switchboard info` | Show session graph metadata |
| `:switchboard share-tree` | Export a portable session subtree |
| `:switchboard switch` | Switch active session by id |

## `:systemone`

| Command | Action |
| --- | --- |
| `:systemone` | Inspect the System One tool-decision gate |
| `:systemone connect` | Connect a System One decision pack or harness specification |
| `:systemone discovery` | Inspect SystemOne tool discovery |
| `:systemone live` | Enable live System One tool decisions |
| `:systemone off` | Disable the System One tool-decision gate |
| `:systemone packs` | List built-in System One decision packs |
| `:systemone provider google` | Choose Google Gemini Decision in shadow mode |
| `:systemone provider openai` | Choose OpenAI Decisions in shadow mode |
| `:systemone provider typesafe` | Choose TypeSafe Jev decisions in shadow mode |
| `:systemone providers` | List decision providers, API key names and official setup links |
| `:systemone shadow` | Record System One decisions without enforcing them |
| `:systemone tune` | Open the System One decision-pack tuning screen |

## `:tau`

| Command | Action |
| --- | --- |
| `:tau` | Show Tau connection, model and session commands |
| `:tau help` | Show the Tau command catalog |
| `:tau login` | Configure authentication for a Tau provider |
| `:tau logout` | Remove only Tau's stored credential |
| `:tau model` | Select Tau's route |
| `:tau models` | List models configured for Tau |
| `:tau providers` | List configured Tau providers |
| `:tau retry` | Retry the last request after fixing Tau setup |
| `:tau sessions` | List project Tau sessions |
| `:tau status` | Show Tau installation and route diagnostics |
| `:tau use` | Connect Tau's configured default route |

## `:theme`

| Command | Action |
| --- | --- |
| `:theme` | Search, preview, install and apply themes |
| `:theme browse` | Browse the offline community theme gallery |
| `:theme check` | Validate a theme's JSON and colour readability |
| `:theme compatibility` | Check a palette's Pi compatibility |
| `:theme customize` | Create, preview and export a JSON theme |
| `:theme export` | Export a native or Pi JSON palette |
| `:theme help` | Show theme browsing, import and export commands |
| `:theme import` | Preview and import a local native or Pi JSON palette |
| `:theme init` | Create a reusable theme JSON template |
| `:theme install` | Install a catalog theme, use --all for the collection |
| `:theme list` | List built-in, installed and catalog themes |
| `:theme next` | Switch to the next favorite theme |
| `:theme previous` | Restore the previous theme |
| `:theme reload` | Reload theme files and refresh the workspace |

## `:thinking`

| Command | Action |
| --- | --- |
| `:thinking` | Show or change reasoning display detail |

## `:timeline`

| Command | Action |
| --- | --- |
| `:timeline` | Open session timeline replay |

## `:toggle_thinking`

| Command | Action |
| --- | --- |
| `:toggle_thinking` | Toggle the agent reasoning display |

## `:tools`

| Command | Action |
| --- | --- |
| `:tools` | Show active tool profile |
| `:tools full` | Inspect the full tool profile or the connected harness's tools |
| `:tools list` | List tools available to a harness profile. |
| `:tools minimal` | Inspect the minimal tool profile or the connected harness's tools |
| `:tools standard` | Inspect the standard tool profile or the connected harness's tools |

## `:tour`

| Command | Action |
| --- | --- |
| `:tour` | Start the interactive product tour |
| `:tour next` | Continue to the next product-tour step |

## `:trace`

| Command | Action |
| --- | --- |
| `:trace` | SuperTrace local-first OpenTelemetry MCP observability commands. |
| `:trace clear` | Clear recorded spans from the local SuperTrace SQLite store. |
| `:trace export` | Export local SuperTrace spans as metadata-only OTLP JSON. |
| `:trace import` | Import an OTLP/HTTP JSON trace file into the local SuperTrace store. |
| `:trace mcp` | Print local MCP trace analytics summary. |
| `:trace mcp-server` | Run the read-only local SuperTrace MCP server over stdio. |
| `:trace proxy` | Proxy a Streamable HTTP or SSE MCP server and record spans. |
| `:trace search` | Search recorded local MCP spans by server, tool, status, or window. |
| `:trace ui` | Launch the local SuperTrace dark waterfall dashboard and OTLP receiver. |
| `:trace wrap` | Wrap a local stdio MCP server and record OpenTelemetry MCP spans. |

## `:transcript`

| Command | Action |
| --- | --- |
| `:transcript` | Open selectable conversation transcript |

## `:tree`

| Command | Action |
| --- | --- |
| `:tree` | Show saved session branches |

## `:trial`

| Command | Action |
| --- | --- |
| `:trial` | Guided first task: connect, validate, attach, run and review |

## `:trust`

| Command | Action |
| --- | --- |
| `:trust` | Show project trust status |
| `:trust doctor` | Show trust-sensitive project files |
| `:trust no` | Mark this project untrusted |
| `:trust status` | Show trust status for the current project. |
| `:trust yes` | Trust this project on this machine |

## `:undo`

| Command | Action |
| --- | --- |
| `:undo` | Undo the last task while preserving prior edits |

## `:update`

| Command | Action |
| --- | --- |
| `:update` | Check for a newer SuperQode release |

## `:usage`

| Command | Action |
| --- | --- |
| `:usage` | Show latest run usage and latency |

## `:verify`

| Command | Action |
| --- | --- |
| `:verify` | Run standalone SuperGauge verification from .superqode/verify.yaml. |

## `:view`

| Command | Action |
| --- | --- |
| `:view` | Read a project file in the transcript |
| `:view info` | Show a project file's metadata |

## `:vim`

| Command | Action |
| --- | --- |
| `:vim` | Show optional Vim mode status and commands |
| `:vim off` | Disable optional Vim mode |
| `:vim on` | Enable optional Vim mode |
| `:vim tutor` | Show Vim navigation keys and which controls accept them |

## `:voice`

| Command | Action |
| --- | --- |
| `:voice` | Focus the composer for OS dictation |
| `:voice box` | Open native macOS dictation popup and insert into prompt |
| `:voice off` | Hide OS dictation guidance |

## `:w`

| Command | Action |
| --- | --- |
| `:w` | Export the current transcript |

## `:websearch`

| Command | Action |
| --- | --- |
| `:websearch` | Show the web search provider (Exa, Parallel or DuckDuckGo) and its status |
| `:websearch key` | How to add your own Exa or Parallel API key |
| `:websearch status` | Show the web search provider and whether each one is ready |
| `:websearch test` | Run one web search and show which provider answered |
| `:websearch use` | Choose the web search provider: auto, exa, parallel or duckduckgo |

## `:work`

| Command | Action |
| --- | --- |
| `:work` | Show the current task and its recorded changes |
| `:work add-task` | Add a dependency-aware task to a draft WorkOrder. |
| `:work approve` | Approve completed work or the exact prepared merge candidate. |
| `:work artifact-add` | Attach a typed plan, patch, review, check, cost, or log artifact. |
| `:work artifacts` | List typed artifacts attached to a WorkOrder. |
| `:work cancel` | Cancel unfinished work and release every task lease. |
| `:work check` | Run deterministic WorkOrder acceptance commands. |
| `:work claim` | Atomically claim the next dependency-ready task. |
| `:work cleanup` | Remove a terminal WorkOrder's managed integration worktree. |
| `:work complete` | Complete a leased task and persist its run lineage. |
| `:work create` | Create a WorkOrder with one primary implementation task. |
| `:work diff` | Print the exact integration candidate awaiting approval. |
| `:work events` | Show the append-only WorkOrder decision timeline. |
| `:work evidence` | Inspect predecessor evidence, current source validity and bounded content. |
| `:work fail` | Fail a leased task, optionally scheduling another attempt. |
| `:work heartbeat` | Renew a running task lease. |
| `:work invocations` | Inspect committed and uncertain execution outcomes. |
| `:work list` | List local WorkOrders. |
| `:work merge` | Apply the approved candidate without staging or committing user files. |
| `:work policy` | Explain or simulate WorkOrder budget and risk gates without mutation. |
| `:work prepare` | Build a content-addressed candidate and check target conflicts. |
| `:work program-run` | Run a read-only PiPy tool program as a leased WorkOrder task. |
| `:work programs` | Inspect saved Monty program checkpoints without exposing their contents. |
| `:work queue` | Validate and queue a draft or blocked WorkOrder. |
| `:work reconcile` | Record a verified outcome or an explicit retry decision, then use resume. |
| `:work recover` | Recover tasks whose worker heartbeat or lease expired. |
| `:work reject` | Reject a WorkOrder while preserving all evidence. |
| `:work resume` | Return blocked work to the dependency queue. |
| `:work rollback` | Reverse a merge only if no later target changes would be overwritten. |
| `:work run` | Run dependency-ready tasks through their assigned HarnessSpecs. |
| `:work status` | Show one WorkOrder, its tasks, budgets, and decision. |
| `:work tree` | Render task dependencies and worker state. |
| `:work usage` | Show normalized cost, token, tool, and latency accounting. |
| `:work view` | Open the WorkOrder inspector for a persisted task |
| `:work watch` | Watch tasks, leases, gates, evidence, and worker health live. |
| `:work worker` | Run a persistent headless worker for one WorkOrder or the global queue. |
| `:work workers` | Inspect durable worker heartbeats for this WorkOrder store. |

## `:workflow`

| Command | Action |
| --- | --- |
| `:workflow` | Show the active harness workflow and available presets |
| `:workflow doctor` | Validate the active workflow and required model route |
| `:workflow presets` | List workflow templates and presets |
| `:workflow preview` | Preview the workflow steps for a task |
| `:workflow run` | Run a task through the active harness workflow |
| `:workflow status` | Inspect the active harness workflow and routing |

## `:workflows`

| Command | Action |
| --- | --- |
| `:workflows` | Show the active harness workflow and available presets |

## `:workspace`

| Command | Action |
| --- | --- |
| `:workspace` | List, add or remove repositories available to workspace search |

## `:xai-grok`

| Command | Action |
| --- | --- |
| `:xai-grok` | Connect to xAI Grok through its supported account route |

## `:yank`

| Command | Action |
| --- | --- |
| `:yank` | Copy the latest code block to the clipboard |
