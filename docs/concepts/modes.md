# Connection Methods and Vendors

SuperQode provides seven connection and interoperability methods: Local, ACP,
UHP, MCP, A2A, BYOK, and SDK runtimes. The `:connect` screen does not open on those
methods, because a method is a transport rather than a decision. It opens on
one question, who should run the coding loop, in three answers: use an agent
someone else built, run a SuperQode harness on a model you choose, or build a
harness for this repository. The methods above are how each answer is carried
out, and every vendor-specific command remains available for direct selection.

## Start With The Outcome

SuperQode has three related selectors:

| Goal | Open | What it selects |
| --- | --- | --- |
| Use a coding agent or model | `:connect` | Account, external coding agent, provider, model, or vendor runtime |
| Use a free coding route | `:free` | A ready account route or a current zero-price hosted model route |
| Change the complete working behavior | `:harness` | Built-in, project, vendor, ACP, optional, installed, or registry harness |
| Change only the execution backend | `:runtime list` | Native or framework-specific runtime adapter |

For a first session, run `superqode`, choose `:connect`, and start coding. Use
`:harness` when you want another agent or run contract. Building a custom
HarnessSpec is a later step.

If a harness is already selected, `:free` keeps that harness and opens an
actionable list of free hosted and ACP inference routes. Selecting a
row continues into the same provider/model picker used by `:connect`:

```text
:free                 # curated free and local routes
:free ready           # routes already configured on this machine
:free live openrouter # current zero-price OpenRouter model routes
```

Live catalog entries and provider limits can change. SuperQode shows their
source and uses the existing connector rather than executing instructions from
the remote catalog.

## Harness Choices

The `strands` profile runs AWS Strands in a separate environment with SuperQode's
governed tools. Use `:connect strands` after the explicit setup described in the
[Strands harness guide](../advanced/strands-harness.md); selecting the profile
does not install packages or start a model call.

The Harness Switcher is the centralized inventory for runnable harnesses:

```text
:harness
:harness all
:harness current
```

| Harness source | Examples | Ownership |
| --- | --- | --- |
| SuperQode native | Workbench, coding and no-tool templates, model presets | SuperQode owns the tool loop and HarnessSpec policy |
| Vendor coding agents | Codex, GitHub Copilot, Antigravity, Grok, Kimi Code, Qwen Code | Vendor runtime or first-party agent owns the underlying agent behavior |
| ACP agents | OpenCode, Claude Code, GLM Agent, Poolside, and the complete ACP catalog | External ACP process owns its agent loop |
| UHP servers | Any harness a Unified Harness Protocol server advertises | Remote server owns the harness, its tools, and its sandbox |
| Optional harness integrations | Hugging Face Tau, UHP | External harness runs through SuperQode's Harness Protocol adapter |
| Project HarnessSpecs | `harness.yaml`, `.superqode/harnesses/*.yaml` | Repository owns the complete run contract |
| Installed Python harnesses | Package-provided HarnessSpec and protocol adapters | Installed package owns the adapter; repository can still select policy |
| Registry harnesses | Harnesses installed from the SuperQode registry | Registry artifact becomes a local selectable harness |

Switching can preserve the current conversation or fork an independent branch:

```text
:harness switch workbench
:harness switch qwen-code --fork
:harness switch uhp
:sessions switch
```

## Connection Methods

| Method | Connects SuperQode to | Primary command | Execution ownership |
| --- | --- | --- | --- |
| Local | Ollama, LM Studio, MLX, DwarfStar, llama.cpp, vLLM, SGLang, TGI, or another OpenAI-compatible server | `:connect local` | SuperQode runs the harness and calls the local model |
| ACP | An external coding-agent process that implements Agent Client Protocol | `:connect acp` | The external agent owns its model and tool loop |
| BYOK | A hosted model provider using an API key supplied by the user | `:connect byok` | SuperQode runs the harness and calls the provider |
| SDK | A vendor agent SDK or authenticated client runtime | `:connect subscriptions`, then a product such as `:connect codex`, or use an explicit API-key runtime | The vendor runtime owns model access; SuperQode supplies session and policy controls |
| MCP | Tool and resource servers exposed through Model Context Protocol | `:mcp` | MCP extends the active harness or ACP agent; it is not a model connection |
| A2A | Remote agents exposed through Agent2Agent endpoints | `:connect a2a` | The remote agent owns its execution contract |
| UHP | Harnesses hosted on a Unified Harness Protocol server | `:connect uhp` | The server owns the harness, its tools, and its sandbox |

SuperQode also serves UHP with `superqode serve uhp` (one HarnessSpec, Core
class). See [Unified Harness Protocol](../providers/uhp.md).

### The Protocols screen

ACP, A2A, and UHP all connect something that owns its own agent loop, so they
share the fourth row of `:connect`:

```text
:connect protocols
```

| Row | Reaches | Command |
| --- | --- | --- |
| Agent Client Protocol (ACP) | A coding agent you run as a local process | `:connect protocol-acp` |
| Agent2Agent (A2A) | A remote agent from its Agent Card: open, Bearer, API key, or OAuth | `:connect protocol-a2a` |
| Unified Harness Protocol (UHP) | Harnesses on a UHP server, local or remote | `:connect protocol-uhp` |

`:connect a2a` fetches the card and can send one message. Open cards need no
token. The TUI screen takes Bearer, API key, HTTP Basic, OAuth, extra
headers, and mutual TLS the same way the CLI does. A Bearer is never written
into the card.

MCP is deliberately not on that screen. It extends whatever harness is already
running rather than owning a loop, so it stays on `:mcp`.

Harness Protocol is also supported for portable harness import and export. It
defines harness artifacts rather than an intelligence connection.

## TUI Connection Picker

Open the complete product-level picker:

```text
:connect
```

The root screen has three options, `agents`, `models`, and `build`, one per
rung of the ownership ladder. Open any of them directly:

```text
:connect agents
:connect models
:connect build
:connect harness-systemone
:connect systemone-models
:connect jev
```

`harness-systemone` selects the SystemOne harness, `systemone-models` opens its
model routes, and `jev` opens Jev Tool Routing setup. See the
[SystemOne guide](../advanced/systemone.md) and
[Jev Tool Routing guide](../advanced/jev-tool-routing.md).

Use `:connect systemone-google` for Gemini Decision or `:connect systemone-openai`
for OpenAI Decisions. Both use a decision API key. See the
[decision provider guide](../advanced/systemone-providers.md).

| Root option | What it asks | What it opens |
| --- | --- | --- |
| `:connect agents` | Use an agent you already have | Vendor coding agents, the full ACP catalog, and optional harness integrations |
| `:connect models` | Run a SuperQode harness on a model you choose | `:connect local` and `:connect byok` |
| `:connect build` | Build your own harness for this repository (Advanced) | Import, preset, wizard, and blank HarnessSpec routes |

Above the options, the root screen lists what it detected on this machine:
installed agents, running local engines, API keys already in the environment,
and agent configuration files in the repository. Nothing has to be read first
to find out what is usable here.

The existing-harness screen stays short by offering three categories:
`agent-subscriptions`, `agent-acp`, and `other-harnesses`. The subscription
screen keeps vendors in a stable order and shows the remaining setup directly
for the highlighted row. Other rows remain one-line choices. This prevents row
numbers from moving between machines while keeping installed and unavailable
routes clear without turning the picker into a catalogue page.

```text
:connect agent-subscriptions
:connect agent-acp
:connect other-harnesses
```

Each vendor row also carries badges for harness licence, model openness, and
transport, for example `open harness`, `open weights`, `ACP`. These are two
independent facts rather than one category: Codex ships an Apache-2.0 harness
that drives only OpenAI models, and Factory Droid is a closed harness that
runs whatever model you bring. Open and Closed rows add the SPDX licence to
that line when SuperQode has verified it, so `open harness · AGPL-3.0` and
`open harness · MIT` are told apart without leaving the picker. A blank licence
means unverified rather than absent, so no badge is drawn.

Row numbers are screen positions. The displayed number, arrow-key highlight,
mouse target, and typed number always select the same row. Named shortcuts such
as `:connect codex` remain stable regardless of row position.

When SuperQode owns the loop, the harness step is also directly addressable:

```text
:connect harness-core
:connect harness-rlm
:connect harness-workbench
:connect harness-pipy
:connect harness-codegem
:connect harness-presets
:connect harness-repo
```

The RLM entry opens native execution, experimental profiles and optional A2A
choices:

| Shortcut | Choice |
| --- | --- |
| `rlm-host` | Persistent Python with host permissions |
| `rlm-docker` | Persistent Python inside Docker |
| `rlm-monty` | Restricted read-only analysis |
| `rlm-hybrid` | Experimental Python+Bash on a POSIX host |
| `rlm-hybrid-docker` | Experimental Python+Bash inside Docker |
| `rlm-selective` | Experimental stored-observation projection |
| `rlm-settings` | Tools, execution, observations and shared inference limits |
| `rlm-a2a` | Explicit optional agent routing and hosted credit setup |

Each shortcut accepts `:connect <shortcut>`. See
[RLM profiles and budgets](../advanced/rlm-profiles.md) for settings and recovery.
 Use
`:connect rlm-a2a` to open peer and credit setup directly. A2A and paid routing
remain disabled until explicitly configured.

The model-source screen offers Local, BYOK and an experimental subscription
information menu for your selected SuperQode harness:

```text
:connect local
:connect byok
```

The **Use your subscription (Experimental)** option labels all providers
**Partner integration in progress**. Selecting a card shows information and
keeps your current connection. Claude/Anthropic subscriptions are excluded.
`:connect plan-alibaba-models` connects directly to Alibaba Cloud Model Studio
Token Plan (`alibaba-token-plan`, using an `sk-sp-` Token Plan key and official
regional Token Plan endpoints). Remaining experimental information cards are
directly reachable as `:connect plan-grok-experimental`,
`:connect plan-kimi-models`, `:connect plan-minimax-experimental` and
`:connect plan-chatgpt`, which say Partner integration in progress and keep
connection state unchanged.

Vendor subscriptions remain under **Existing harnesses → Subscriptions**. Older direct
plan shortcuts remain compatible with saved configurations. `:connect plan`
opens the experimental information menu. Existing native MiniMax and Grok
shortcuts preserve the selected harness. Older agent shortcuts explicitly select the vendor harness,
and API-credit shortcuts retain BYOK billing.

```text
:connect plan-zai
:connect plan-grok
:connect plan-copilot
:connect plan-moonshot
:connect plan-qwen
:connect plan-opencode
:connect plan-ollama-cloud
:connect plan-deepseek
:connect plan-minimax
```

MiniMax uses the separate `minimax-token-plan` provider, an `sk-cp` credential
in `MINIMAX_TOKEN_PLAN_API_KEY` or local auth storage, and
`https://api.minimax.io/v1`. General MiniMax/OpenAI keys cannot substitute.
See the [connection setup guide](../advanced/connection-profiles.md) for
plan-specific instructions and upstream references.

Older vendor-agent shortcuts remain directly reachable for compatibility.
They are omitted from the model-source screen:

| Account alternative | Direct profile |
| --- | --- |
| Codex | `:connect plan-agent-codex` |
| Grok Build | `:connect plan-agent-grok` |
| Cursor | `:connect plan-agent-cursor` |
| Amp | `:connect plan-agent-amp` |
| Antigravity | `:connect plan-agent-antigravity` |
| Muse Code | `:connect plan-agent-muse` |
| Prime Agent | `:connect plan-agent-prime-agent` |
| Gemini CLI | `:connect plan-agent-gemini-cli` |
| Devin | `:connect plan-agent-devin` |
| Factory Droid | `:connect plan-agent-droid` |
| Kiro | `:connect plan-agent-kiro` |
| GLM Agent | `:connect plan-agent-glm-cli` |
| Qwen Code | `:connect plan-agent-qwen-code` |
| Deep Agents Code | `:connect plan-agent-deepagents-code` |
| Junie | `:connect plan-agent-junie` |
| fx | `:connect plan-agent-fx` |

OpenCode, fast-agent, Pi and omp offer an account option after selecting their
Open harness. Direct shortcuts are `:connect account-opencode-key`, `:connect account-fast-agent`,
`:connect account-pi` and `:connect account-omp`. These use the agent's own account/model settings.
fast-agent uses `codexplan`; run `fast-agent auth provider login codex` first.
BYOK/local choices remain available where the harness supports them.

The build screen leads with importing, because a repository that already has
agent configuration does not need to author anything:

```text
:connect build-import
:connect build-preset
:connect build-wizard
:connect build-blank
```

| Build route | Starting point |
| --- | --- |
| `:connect build-import` | `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.cursor/rules`, Copilot instructions, or `agent.yaml` |
| `:connect build-preset` | A tuned built-in template, cloned into `.superqode/harnesses/` |
| `:connect build-wizard` | Guided questions, for a harness with no existing configuration |
| `:connect build-blank` | A minimal valid `harness.yaml` for people who know the schema |

Imported and cloned specs are written into the repository as YAML, so they are
versioned, reviewable, and evaluable like any other source file.

`:connect agents` opens the vendor submenu. Every product on it is also a
direct profile, so the submenu never becomes a required step:

```text
:connect codex
:connect cursor
:connect amp
:connect antigravity
:connect antigravity-acp
:connect muse
:connect grok
:connect copilot
:connect devin
:connect droid
:connect kiro
:connect glm-cli
:connect qwen-code
:connect kimi-code
:connect deepagents-code
:connect junie
:connect fx
:fx
```

Only vendor-plan and vendor-managed sign-in routes appear in this submenu.
API-key-only routes remain under `:connect byok`; transport alternatives such
as the Copilot CLI remain in the ACP picker. Factory Droid's own key is a
Closed harness (`:connect droid-key`), not a Subscriptions row and not
SuperQode BYOK. Junie has both: `:connect junie` on Subscriptions and
`:connect junie-key` on Closed.

The rest of the existing-harness screen depends on the connect menu flag
(`SUPERQODE_CONNECT_MENU` or `connect_menu` in `~/.superqode/config.json`).
`v1` (the compiled default) keeps **Other harnesses**. `v2` replaces that
row with **Open harnesses** and **Closed harnesses**:

```text
:connect other-harnesses
:connect open-harnesses
:connect closed-harnesses
:connect letta
:connect warp
```

Under `v2` the two category rows carry the same `agent-` prefix as the
subscription and ACP rows, so every existing-harness category is selectable by
its registry id as well as its short alias:

```text
:connect agent-open-harnesses
:connect agent-closed-harnesses
```

The Open harnesses menu also includes **Browse ACP agents →**
(also reachable through `:connect open-browse-acp`). This opens the [ACP agent picker](../providers/acp.md),
where each agent owns its authentication, model, and tool loop.

Open is OSI-licensed harnesses, including integrations that accept a key or
local model and setup-card rows for independently run tools. Closed is
proprietary harnesses on that vendor's key. A setup card is discoverable and
actionable, but does not imply that SuperQode can drive the harness yet.

| Open harness | License | Direct selection | What the row does today |
| --- | --- | --- | --- |
| Tau | MIT | `:connect tau` | Switches to the hosted Tau adapter, then asks for a key or local model |
| DeepSeek Harness | MIT | `:connect deepseek-harness` | Switches to the hosted adapter, then DeepSeek BYOK or a local OpenAI-compatible URL |
| DeepAgents SDK | MIT | `:connect deepagents` | Switches to the SDK adapter, then Anthropic, Google, or a documented local extra |
| Deep Agents Code | MIT | `:connect deepagents-code-key` | Asks for a key or local model, then attaches Deep Agents Code over ACP with it |
| OpenCode | MIT | `:connect opencode-key` | Asks for a key or local model, then attaches OpenCode over ACP with it |
| Prime Agent | MIT | `:connect prime-agent-key` | Asks for a key or local model, then runs Prime through its Python RPC backend |
| jcode | MIT | `:connect jcode` | Setup card |
| Grok Build | Apache-2.0 | `:connect grok-key` | Attaches on an exported `GROK_CODE_XAI_API_KEY`, otherwise asks for a local endpoint |
| ZCode | Apache-2.0 | `:connect zcode` | Guided source setup; native connection waits on a verified machine-readable CLI contract |
| Exo | MIT | `:connect exoharness` | Guided prerequisite and reviewed-script setup; Exo continues to own its event log and sandbox lifecycle |
| Qwen Code | Apache-2.0 | `:connect qwen-code-key` | Attaches on an exported `QWEN_API_KEY` or `DASHSCOPE_API_KEY`, otherwise asks for a model |
| fast-agent | Apache-2.0 | `:connect fast-agent` | Asks for a key or local model, then attaches fast-agent over ACP with it |
| Pi | MIT | `:connect pi` | Asks for a key or local model, then attaches Pi over ACP with it |
| Oh My Pi (`omp`) | MIT | `:connect omp` | Installs or attaches OMP over native ACP, with key and local-model routes available |
| Goose | Apache-2.0 | `:connect goose-key` | Setup card |
| Cline | Apache-2.0 | `:connect cline-key` | Setup card |
| OpenHands | MIT | `:connect openhands-key` | Setup card |
| Mistral Vibe | Apache-2.0 | `:connect mistral-vibe-key` | Setup card |
| Hermes Agent | MIT | `:connect hermes-key` | Setup card |
| Letta Code | Apache-2.0 | `:connect letta` | Setup card |
| Warp Agent | AGPL-3.0 | `:connect warp` | Setup card |
| Kimi Code | MIT | `:connect kimi-code-key` | Attaches on an exported `MOONSHOT_API_KEY` or `KIMI_API_KEY`, otherwise asks for a model |
| fx | Apache-2.0 | `:connect fx-key` | Attaches on `AI_GATEWAY_API_KEY` (or `fx setup`). No local model or SuperQode BYOK picker |

When a reviewed package-manager recipe exists, the setup screen offers
**Install and continue** and resumes the exact route selected before setup.
This covers the SuperQode extras for Tau, DeepSeek Harness, DeepAgents, and
RLM Code; ACP installations for OpenCode, Qwen Code, fast-agent, Pi, Oh My Pi, Cline,
Mistral Vibe, Hermes, and Deep Agents Code; and the standalone Letta Code CLI.
Remote shell scripts, source builds, and unreviewed registry commands are
displayed for manual review but never run by SuperQode.

Eleven rows connect today. Tau, DeepSeek Harness, and DeepAgents switch to a
SuperQode-hosted adapter and then run the model you choose. OpenCode, Grok
Build, Qwen Code, Kimi Code, fast-agent, Pi, Oh My Pi, Prime Agent, and fx keep their
own loop: the model step only decides which credentials they are handed, and
SuperQode passes those to the agent process alone rather than exporting them
into your shell. fx skips the model picker entirely and injects
`AI_GATEWAY_API_KEY` into the child. Prime is reached over its Python RPC
backend rather than ACP, so a local pick is registered in Prime's own
`models.json` instead of being passed as an environment variable.

The remaining rows print a setup card naming the key or local model to
configure in the harness itself. Every id in the table also works as
`superqode --connect <id>` and completes in the TUI.

A key is only ever passed under a variable that is known to be read: the one
the catalog records for that harness, or the provider's own documented variable
for a model-agnostic agent. When you pick a local endpoint that neither names,
the agent still attaches and SuperQode says the model has to be set inside it,
rather than exporting an endpoint under a name the agent ignores.

Pre-ladder names still resolve, so muscle memory and older documentation keep
working. `:connect subscriptions` lands on the vendor subscription screen, and
`:connect local`, `:connect byok`, and `:connect acp` go straight to their
screens without passing through the root question.

The root picker is intentionally shorter than the full catalogs. Inside the
TUI, `:explore` shows every capability category with its live state on this
machine, and `:tour` shows the ownership ladder with each rung ticked off as
you complete it. The following commands show the same authoritative inventory
from the shell:

```bash
superqode agents list --protocol acp
superqode providers list
superqode runtime list
```

## Named Product and Vendor Routes

Several vendors can be reached through more than one method. Choose the route
that matches the account, runtime, and harness ownership required for the task.

| Vendor or product | Available routes | Direct selection |
| --- | --- | --- |
| OpenAI Codex | Codex CLI, Codex SDK, Codex ACP, OpenAI BYOK | `:connect codex`, `:connect codex-sdk`, `:connect acp codex`, `:connect byok openai <model>` |
| Anthropic Claude | Claude Agent SDK, Anthropic BYOK | `:runtime claude-agent-sdk`, `:connect byok anthropic <model>` |
| Google Antigravity | Authenticated Antigravity CLI runtime and native ACP session | `:connect antigravity`, `:connect antigravity-acp` |
| Google Gemini | Gemini CLI Google sign-in, Google AI Studio BYOK, Google ADK runtime | `:connect gemini-cli`, `:connect acp gemini`, `:connect byok google <model>`, `:runtime adk` |
| GitHub Copilot | Copilot SDK, Copilot CLI ACP | `:connect copilot`, `:connect copilot-cli`, `:connect acp copilot` |
| xAI Grok | Grok CLI, Grok Build ACP, Grok subscription models, xAI BYOK | `:connect grok-cli`, `:connect grok`, `:runtime grok-cli`, `:grok api [model]`, `:connect byok xai <model>` |
| OpenCode | OpenCode ACP, OpenCode Zen BYOK | `:connect acp opencode`, `:connect byok opencode <model>` |
| Z.AI GLM | Z.AI BYOK, GLM Coding Plan ACP | `:connect byok zai <model>`, `:connect glm-cli`, `:connect acp glm` |
| Poolside | Pool CLI ACP, Laguna S 2.1 through DwarfStar or llama.cpp | `:connect acp poolside`, `:connect local ds4 laguna-s-2.1` |
| Moonshot AI Kimi | Kimi Code ACP, Moonshot BYOK | `:connect kimi-code`, `:connect byok moonshot kimi-k3` |
| Alibaba Qwen | Qwen Code ACP, Model Studio for the region you choose, China, Token Plan, older DashScope, local Qwen models | `:connect qwen-code`, `:connect byok qwen-intl qwen4-max`, `:connect byok alibaba-token-plan qwen4-max`, `:connect byok alibaba <model>`, `:connect local ollama qwen3:8b` |
| LangChain [DeepAgents](../providers/deepagents.md) | Deep Agents Code ACP, DeepAgents SDK runtime, bare Deep Agent ACP | `:connect deepagents-code`, `superqode harness run deepagents "..."`, `:connect acp deepagents` |
| DeepSeek | DeepSeek BYOK, local DeepSeek and DS4 model paths | `:connect byok deepseek <model>`, `:connect local ds4 <model>` |
| Mistral AI | Mistral Vibe ACP, Mistral BYOK, local Mistral models | `:connect acp mistral-vibe`, `:connect byok mistral <model>` |
| MiniMax | Token Plan subscription, general API BYOK, local models | `:connect plan-minimax`, `:connect byok minimax <model>`, `:connect local <provider> <model>` |
| Meta | [Muse Code](../providers/muse-code.md) sign-in, Meta first-party BYOK, local Meta model paths | `:connect muse`, `:connect muse-key`, `:connect byok meta muse-spark-1.1`, `:connect local <provider> <model>` |
| Cursor | Cursor subscription through Cursor CLI ACP | `:connect cursor`, `:connect acp cursor` |
| Amp | Amp subscription through its ACP adapter | `:connect amp`, `:connect acp amp` |
| Cline | Cline CLI ACP | `:connect acp cline` |
| Factory | Factory Droid subscription through ACP, or `FACTORY_API_KEY` on Closed | `:connect droid`, `:connect droid-key`, `:connect acp droid` |
| Qoder | Qoder CLI personal access token on Closed | `:connect qoder-key` |
| Poolside | Poolside API key or local OpenAI-compat on Closed | `:connect poolside-key` |
| Z.AI | Open-source ZCode desktop, browser, and terminal harness; guided setup while native connection is pending | `:connect zcode` |
| Exo | Open-source recursive harness; reviewed manual setup while its machine connector is pending | `:connect exoharness` |
| Cognition | Devin ACP, Devin CLI runtime | `:connect devin`, `:connect acp devin`, `:runtime devin-cli` |
| JetBrains | Junie on a JetBrains AI plan, or `JETBRAINS_API_KEY` on Closed | `:connect junie`, `:connect junie-key`, `:connect acp junie` |
| Vercel fx | fx ACP on a Vercel login, or `AI_GATEWAY_API_KEY` on Open | `:connect fx`, `:connect fx-key`, `:connect acp fx` |
| Letta | Letta Code on Open: Letta Cloud, a provider key, or a local model | `:connect letta` |
| Warp | Warp Agent CLI on Open: Warp account or `WARP_API_KEY` | `:connect warp` |
| Amazon | Amazon Bedrock BYOK, Kiro/Amazon Q Developer subscription through ACP | `:connect byok amazon-bedrock <model>`, `:connect kiro`, `:connect acp kiro` |

Product names in this table identify connection paths, not bundled
subscriptions. Authentication and usage terms remain controlled by each
vendor.

## ACP Coding Agents

The experimental `pydantic-coder` connector uses the coding engine behind Pax
through a separately installed runtime. Use `:connect acp pydantic-coder`, or see
the [Pydantic Coder commands](../cli-reference/pydantic-coder-commands.md) for
setup, model selection and session recovery.

ACP connects SuperQode to an external coding-agent harness. The agent manages
its own model calls and can expose file editing, shell execution, MCP tools, and
agent-specific commands. SuperQode supplies the terminal interface, session
switching, harness selection, policy controls, and normalized events supported
by the adapter.

Open the ACP picker:

```text
:connect acp
:connect acp enterprise
:connect acp all
```

The default view contains installed and featured agents. The `all` form opens
the complete live registry.

Connect directly:

```text
:connect acp opencode
:connect acp poolside
:connect acp glm
```

The bundled offline catalog contains the following agents. The `all` picker can
also include additional entries from the official ACP registry and user
definitions.

| Agent | Identifier | Agent | Identifier |
| --- | --- | --- | --- |
| Agoragentic | `agoragentic` | Google Antigravity | `antigravity` |
| AgentPool | `agentpool` | Amp | `amp` |
| Auggie (Augment Code) | `auggie` | AutoDev Xiuper | `autodev` |
| Blackbox AI | `blackbox` | Bub | `bub` |
| cagent | `cagent` | Claude Code | `claude` |
| Cline | `cline` | Code Assistant | `codeassistant` |
| CodeBuddy Code | `codebuddy` | Codex | `codex` |
| Corust Agent | `corust` | DimCode | `dimcode` |
| GitHub Copilot | `copilot` | Cortex Code | `cortex` |
| crow-cli | `crow` | Cursor | `cursor` |
| DeepAgents | `deepagents` | Deep Agents Code | `deepagents-code` |
| Devin | `devin` | Dirac | `dirac` |
| Factory Droid | `droid` | fast-agent | `fast-agent` |
| fount | `fount` | fx | `fx` |
| Gemini CLI | `gemini` | GLM Agent | `glm` |
| Goose | `goose` | Grok Build | `grok` |
| Harn | `harn` | Hermes Agent | `hermes` |
| JetBrains Junie | `junie` | Kilo | `kilo` |
| Kimchi | `kimchi` | MiniMax Code | `minimax` |
| Kimi Code | `kimi` | Kiro CLI | `kiro` |
| LLMling-Agent | `llmlingagent` | Minion Code | `minion` |
| Mistral Vibe | `mistral-vibe` | OpenClaw | `openclaw` |
| Nova | `nova` | OpenCode | `opencode` |
| OpenHands | `openhands` | Pi | `pi` |
| Poolside | `poolside` | Prime Agent | `prime-agent` |
| Qoder CLI | `qoder` | Qwen Code | `qwen` |
| siGit Code | `sigit` | Stakpak | `stakpak` |
| stdio Bus | `stdio-bus` | VT Code | `vtcode` |


Inspect installation and authentication requirements:

```bash
superqode agents show poolside
superqode agents doctor poolside
superqode agents doctor poolside --live
```

See [ACP Agents](../providers/acp.md) for registry behavior, configuration, and
protocol details.

## BYOK Providers

BYOK connects SuperQode directly to a hosted model API. API keys are read from
environment variables or SuperQode's local credential store. Secrets do not
need to be placed in a HarnessSpec.

```text
:connect byok
:connect byok openai <model>
:connect byok anthropic <model>
```

The built-in provider registry contains these hosted routes:

| Provider | Identifier | Provider | Identifier |
| --- | --- | --- | --- |
| Anthropic | `anthropic` | OpenAI | `openai` |
| Google AI Studio | `google` | Meta | `meta` |
| xAI | `xai` | NVIDIA API Catalog | `nvidia` |
| Poolside | `poolside` | Mistral AI | `mistral` |
| DeepSeek | `deepseek` | Z.AI general API | `zai` |
| Zhipu AI | `zhipu` | Alibaba DashScope | `alibaba` |
| Qwen China API | `qwen-cn` | Qwen Model Studio | `qwen-intl` |
| Alibaba Token Plan | `alibaba-token-plan` | | |
| MiniMax | `minimax` | Moonshot AI | `moonshot` |
| SiliconFlow | `siliconflow` | Baidu | `baidu` |
| ByteDance Doubao | `doubao` | OpenRouter | `openrouter` |
| Together AI | `together` | Groq | `groq` |
| Fireworks AI | `fireworks` | Hugging Face | `huggingface` |
| Cerebras | `cerebras` | Perplexity | `perplexity` |
| Cohere | `cohere` | Amazon Bedrock | `amazon-bedrock` |
| Amazon (Bedrock API Key) | `amazon` | Doubleword | `doubleword` |
| OpenCode Zen | `opencode` | GitHub Copilot model endpoint | `github-copilot` |
| Azure OpenAI | `azure` | Google Vertex AI | `vertex` |
| Cloudflare AI Gateway | `cloudflare` | Baseten | `baseten` |
| Modal | `modal` |  |  |

Doubleword (`doubleword`, `DOUBLEWORD_API_KEY`, `https://api.doubleword.ai/v1`)
is an OpenAI-compatible host. It is not listed in the background. Opening it
in Connect reads `/v1/models?include=pricing` before the model picker appears,
and the Mac app shows the local-model warmup animation while that call runs.
Those tariffs are then used for cost. Amazon Ergo is
`Amazon-FMR/Ergo` and keeps its published 1M context. Interactive chat stays
on realtime. A Factory WorkOrder sends `service_tier: flex` (the async price) and waits at least five minutes for that call.
The 24-hour batch API is a separate JSONL job and is not used for tool loops.
Long prompts on a cache-enabled model get an explicit `cache_control` marker
with a one-hour TTL. Set `SUPERQODE_DOUBLEWORD_TIER` to override the tier.

Factory (`factory`) is a harness-only credential slot for
`:connect droid-key` (`superqode auth login factory`). It is not listed
under `:connect byok`.

The `grok-cli` *provider* is an authenticated subscription route used by
`:grok api`; it is not an API-key BYOK provider. The `grok-cli` *runtime* is
the headless `grok -p` vendor loop (`:runtime grok-cli`).

Check provider setup and discover current models:

```bash
superqode providers list
superqode providers doctor openai
superqode providers guide openai
superqode models --provider openai
```

Model lists change more frequently than released documentation. The
authoritative current inventory is the in-product catalog:

```bash
superqode models
superqode models --provider <provider>
superqode providers list
```

The picker combines curated built-in routes with live discovery where a
provider exposes it. Harness model policy can then pin a primary model and
fallbacks without changing the connection documentation.

See [BYOK Providers](../providers/byok.md) for API-key variables and detailed
provider configuration.

## Local Providers

Local mode connects to a server running on the current machine or on private
infrastructure.

| Local route | Identifier | Typical use |
| --- | --- | --- |
| Ollama | `ollama` | Local model management and serving |
| Ollama Cloud | `ollama-cloud` | Ollama-hosted model route |
| LM Studio | `lmstudio` | Desktop model serving |
| MLX | `mlx` | Apple Silicon inference |
| Swift MLX | `swift-mlx` | Cached Qwen3 text checkpoints through the native helper on Apple Silicon with macOS 27 or later |
| vLLM | `vllm` | High-throughput model serving |
| DwarfStar | `ds4` | Laguna S 2.1, DeepSeek V4 Flash, and DeepSeek V4.1 Flash (optional vision) |
| SGLang | `sglang` | Structured and high-throughput serving |
| Hugging Face TGI | `tgi` | Text Generation Inference |
| llama.cpp server | `llamacpp` | GGUF and CPU-first inference |
| Custom OpenAI-compatible server | `openai-compatible` | Private or vendor-specific endpoints |

Open the local picker or select a provider directly:

```text
:connect local
:connect local ollama qwen3:8b
:connect local ds4 laguna-s-2.1
```

See [Local Providers](../providers/local.md) for setup, server lifecycle, model
selection, and hardware guidance.

## SDK Runtimes

SDK runtimes embed or call a vendor execution engine while preserving
SuperQode's terminal, sessions, approvals, plans, and evidence surface.

| Runtime | Selection | Authentication |
| --- | --- | --- |
| Codex CLI | `:connect codex` | Guarded ChatGPT subscription login through the installed CLI |
| Codex SDK | `:connect codex-sdk` | Guarded ChatGPT subscription login through the Python SDK |
| GitHub Copilot | `:connect copilot` | GitHub Copilot account through the SDK or official CLI |
| Claude Agent SDK | `:runtime claude-agent-sdk` | Anthropic API key |
| Antigravity CLI | `:connect antigravity` | Google Sign-In through `agy` |
| Antigravity (ACP) | `:connect antigravity-acp` | Google Sign-In through `agy acp` (Gemini 4 Neon & effort controls) |
| Antigravity Managed Agent | `:connect antigravity-managed` | Gemini API key for Google's hosted sandbox |
| OpenAI Agents SDK | `:runtime openai-agents` | OpenAI provider credentials |
| Google ADK | `:runtime adk` | Google provider credentials |
| Pydantic AI | `:runtime pydanticai` | Credentials for the selected provider |

List the installed runtime adapters:

```bash
superqode runtime list
```

See [Runtime Backends](../runtimes.md) for optional dependencies, event
normalization, and runtime capability differences.

## MCP Tool Connections

MCP connects tools and resources to a SuperQode harness or to an ACP agent that
accepts MCP server definitions. MCP does not select a model.

```text
:mcp
:mcp list
:mcp doctor
```

Project and user MCP configuration can be stored in:

```text
.superqode/mcp.json
~/.superqode/mcp.json
~/.config/superqode/mcp.json
```

Enabled MCP servers are passed to compatible ACP sessions during
`session/new`. Restart the ACP session after changing MCP configuration.

See [MCP Configuration](../configuration/mcp-config.md) for transports and
configuration. See [MCP Command](../cli-reference/mcp-command.md) for the
harness server interface.

## A2A Agent Connections

A2A connects SuperQode to a remote agent from its published Agent Card. The
remote agent owns its execution contract.

```text
:connect a2a
:connect a2a https://a2a.superqode.dev
superqode connect a2a --url https://a2a.superqode.dev --inspect
superqode connect a2a --url https://a2a.superqode.dev --conformance
```

`:connect a2a` (and `:connect` → Protocols → A2A) opens a screen for the
origin and the credential the card asks for: empty for anonymous, Bearer,
API key, `user:password` for HTTP Basic, OAuth (browser or stored token),
extra headers, and mTLS cert/key. OAuth opens a browser at
`http://localhost:19876/a2a/oauth/callback`. Logout clears the stored
token. Check runs four client checks: fetch, shape, binding, one task. Open
cards need no token.

See [A2A Protocol](../providers/a2a.md).

## Connection Method Versus Harness

A connection chooses the model, external agent, provider, or runtime. A
HarnessSpec defines the controls applied to work:

- context and memory
- tools and skills
- model and runtime policy
- evaluation and acceptance gates
- budgets and permissions
- workflow and optimization settings

Switching a connection does not delete saved sessions or HarnessSpecs. Use
`:sessions` / `:sessions switch` to restore harness, provider/model, and
transcript for a saved session, and `:harness` to list or switch harnesses.

## Safety and Diagnostics

Connection alone does not grant capabilities. Effective access comes from the
active runtime, harness, provider, agent, and approval policy.

Use the relevant doctor command before important work:

```bash
superqode providers doctor openai
superqode agents doctor opencode --live
superqode harness doctor --spec harness.yaml
```

Review [Safety and Permissions](../advanced/safety-permissions.md) before
enabling shell or write access in important repositories.

## Related Documentation

- [Authentication](authentication.md)
- [Provider Configuration](../providers/index.md)
- [ACP Agents](../providers/acp.md)
- [BYOK Providers](../providers/byok.md)
- [Local Providers](../providers/local.md)
- [Runtime Backends](../runtimes.md)
- [Harness System](../advanced/harness-system.md)

### Native local runtime profiles

On macOS, **Local AI → Quick Start → Runtimes & performance** saves explicit loopback profiles
for vLLM Metal, oMLX, Jan and other compatible inference servers. The provider ID
is `local-openai`; each project binding selects its own endpoint and optional
session/Keychain key. Run the generated-data tool check before selecting a
coding harness. Server discovery sends no prompts or project files.

`apple-foundation` selects Apple's system on-device model through the bundled
native bridge. It requires an eligible Mac, macOS 26+ and Apple Intelligence
ready. Choose Direct Chat for text without tools, or **Apple on-device**
(`apple-local`) for focused coding with permission-controlled `read`, `write`
and `edit` tools. Shell and network tools remain disabled. It does not load
arbitrary downloaded models or fall back to a cloud model. The older optional
Python `apple-fm` utility route remains separate.
