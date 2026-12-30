<p align="center">
  <a href="https://superqode.dev"><img src="assets/superqode-logo.png" alt="SuperQode" width="104"></a>
</p>

<h1 align="center">SuperQode</h1>

<h3 align="center">The harness layer for coding agents.</h3>

<p align="center">
  Discover, build, run, evaluate and optimize coding-agent harnesses.<br>
  Interoperable over ACP, A2A, MCP and UHP: drive any coding agent, and be called as one.
</p>

<p align="center">
  <a href="https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg"><img src="https://img.shields.io/badge/Download%20for%20macOS-Latest%20Public%20Beta-7c3aed?style=for-the-badge" alt="Download SuperQode for macOS, latest public beta"></a>
  &nbsp;
  <a href="https://superqode.dev/#macos"><img src="https://img.shields.io/badge/Explore%20the-Mac%20App-1f2937?style=for-the-badge" alt="Explore the Mac app"></a>
</p>

<p align="center">
  Apple Silicon &nbsp;·&nbsp; macOS 14 or later &nbsp;·&nbsp; Signed and notarized &nbsp;·&nbsp; No Python installation required<br>
  <code>brew install --cask superagenticai/tap/superqode</code>
</p>

<p align="center">
  <a href="apps/macos/README.md">Mac app guide</a>
  &nbsp;·&nbsp;
  <a href="https://apps.apple.com/us/app/superqode/id6832075087">iPhone, iPad &amp; Watch (App Store)</a>
  &nbsp;·&nbsp;
  <a href="https://superqode.dev/hub">Harness Hub</a>
  &nbsp;·&nbsp;
  <a href="#terminal-and-cli-optional">Terminal and CLI</a>
  &nbsp;·&nbsp;
  <a href="https://github.com/SuperagenticAI/superqode/issues">Beta feedback</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-green?style=flat-square" alt="License"></a>
  <a href="https://github.com/SuperagenticAI/superqode/stargazers"><img src="https://img.shields.io/github/stars/SuperagenticAI/superqode?style=flat-square&color=f59e0b" alt="Stars"></a>
</p>

## What is SuperQode?

Picking a capable model does not give you a dependable coding system. The
**harness** decides what the agent sees, which tools it may use, how it
remembers, what it is allowed to change, and how its work gets verified. That
layer is usually owned by a vendor, hidden, and hard to measure.

SuperQode makes the harness a repository-owned artifact you can read, version,
test, and improve. One portable `HarnessSpec` controls the runtime, model
policy, tools, memory, search, sandbox, approvals, workflow, and evidence.

Connect the coding agents you already pay for, run local or hosted models, run
multi-agent consensus in Quorum, isolate work in SuperagentOS VMs, or build
your own harness and Software Factory. Everything runs through the same
inspectable local-first contract across macOS, CLI/TUI, and iPhone/iPad/Watch.

## Start with the Mac app

1. Install with Homebrew (`brew install --cask superagenticai/tap/superqode`) or [download the latest macOS DMG](https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg) and drag **SuperQode** to **Applications**.
2. Open a project and choose **Connect** (⌘N) to pick a SuperQode harness, an installed coding CLI, a protocol server (ACP, MCP, A2A), a model provider, or a local AI server.
3. Run turns directly on your Mac or inside an isolated **SuperagentOS** VM with persistent per-thread workspaces and explicit Review & Apply.
4. Describe a small change, review permissions, and inspect the diff before keeping the result.

The app bundles its Python engine. You do not need to install Python, use the Mac App Store, or create a SuperQode account. External agents and local model servers may require their own setup. Provider subscriptions and usage charges still apply.

The **public beta** supports Apple Silicon Macs running macOS 14 or later. See the [beta notes](apps/macos/BETA-NOTES.md), [GitHub Releases](https://github.com/SuperagenticAI/superqode/releases), and [SHA-256 checksum](https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg.sha256).

## Code, measure and improve in one workspace

- **Code and review:** stream agent responses, approve tools, edit source, inspect Git changes, and use the integrated terminal.
- **Bring your connection:** discover installed coding CLIs, configure Web Search inline, connect subscription-backed routes, provider keys, or local models.
- **Continue across agents:** keep your local conversation when changing agents, with bounded context handoffs and compatible session resume where supported.
- **Factory Studio:** build a software factory, configure its harness and model, compare an improvement, and export it.
- **Multi-agent Quorum:** run independent Builder and Reviewer teams across US labs (Codex, Claude Code, Antigravity, Grok), China CLIs (Qwen Code, Kimi Code), local AI engines (Ollama, LM Studio, llama.cpp, MLX), and SuperagentOS VMs with digest-bound Apply and atomic recovery.
- **Persistent SuperagentOS VM threads:** bind a coding thread to its own `/work/thread-*` Agent Space with 3-way Mac/VM sync and explicit Review & Apply back to your Mac.
- **Factory <-> Quorum bridge:** import `.superqode/factory.yaml` into Quorum with preserved human approval gates, launch Quorum loops from Factory Studio, and save or export portable Factory YAML.
- **iPhone, iPad & Apple Watch Companion:** continue threads, inspect SuperagentOS VM diffs, monitor and launch Quorum runs, approve Factory gates, and explicitly apply reviewed changes over your own Tailscale network.
- **[Local workflows](docs/local-workflows.md)** · Inspect harnesses, assign a repository engineer, or have Quorum review and verify a change before you apply it.
- **Harness Hub, Evaluate & Optimize:** explore shared harness definitions, compare baseline and candidate outcomes, and adopt validated revisions.
- **Keep control:** inspect recorded work in SuperTrace, manage queued tasks, and use guarded checkpoints for recovery.

Projects and history remain on your Mac. Requests and selected context go to the agent or provider you choose.

> **Auto Mode & Safety Notice:** SuperQode runs in **Auto / Full mode by default** across the macOS app, TUI, and CLI so coding agents can read, edit, build, and run tests without constant permission prompts. Interactive sessions only pause for high-risk commands (such as `rm -rf`, `git push`, `git reset --hard`, `git clean -f`, `DROP TABLE/DATABASE`, `sudo`, `chmod 777`, `mkfs`, `dd`, or shell-piped remote scripts), and honor **Allow for this conversation** once approved. Because agents execute file changes and shell commands automatically with your user account's access, run SuperQode in a safe, backed-up, version-controlled, or sandboxed environment. Switch to **Ask** mode (`--approval-mode ask`, or **Ask** in the TUI / macOS picker) if you want manual confirmation for every tool call.

## Watch the demo (Mac, iPhone &amp; Apple Watch)

See private, zero-cloud **Coding Harnesses and Software Factories** running on Mac, iPhone, and Apple Watch hardware over your own Tailscale network:

<p align="center">
  <a href="https://www.youtube.com/watch?v=O5_9dajPmRI">
    <img src="assets/superqode-ios-watch-demo.png" alt="Watch SuperQode Coding Harnesses and Software Factories on iOS and Apple Watch" width="840">
  </a>
</p>

<p align="center">
  <a href="https://www.youtube.com/watch?v=O5_9dajPmRI"><strong>▶ Watch on YouTube</strong></a>
  &nbsp;·&nbsp;
  <a href="https://apps.apple.com/us/app/superqode/id6832075087">Download on the App Store (iOS &amp; watchOS)</a>
  &nbsp;·&nbsp;
  <a href="https://super-agentic.ai/resources/super-posts/superqode-harnesses-and-factories-on-ios-and-watchos">Read the launch post</a>
</p>

## Terminal and CLI (optional)

```bash
curl -fsSL https://superqode.dev/install.sh | sh
```

The installer pulls the latest release from PyPI into an isolated environment,
installs [uv](https://docs.astral.sh/uv/) when needed, and never uses `sudo`.
Already have uv? Run `uv tool install --python 3.13 superqode` instead.

Open any repository and start:

```bash
cd your-project
superqode
```

Connect something, then work normally:

```text
:connect                # local models, ACP agents, BYOK, or a vendor plan
:connect codex          # or claude, copilot, grok, kimi-code, qwen-code, fx
```

```text
Summarize this repository and identify the smallest safe improvement.
```

Prefer a single headless task?

```bash
superqode --print "fix the failing test and summarize the change"
```

`sq` is a shorter alias for every `superqode` command. Remove it any time with
`uv tool uninstall superqode`.

Four ways in, from the same install:

```text
superqode                                      # coding agent TUI
:connect acp opencode                          # drive any ACP agent
:connect ollama                                # local models / airplane mode
superqode connect a2a --url https://a2a.superqode.dev
```

Open `:theme` to search and preview 87 palette choices, including the complete
offline Awesome Pi collection. Enter installs and applies a palette; `:theme
import` opens a preview dialog for your own JSON file. Use `superqode theme
install --all` to install the whole collection. See [Themes](docs/advanced/themes.md)
for light/system modes, custom palettes, and live reload.

### Live hardware demo

Watch SuperQode Coding Harnesses and Software Factories running across Mac, iPhone, and Apple Watch over private Tailscale:

- [Watch on YouTube](https://www.youtube.com/watch?v=O5_9dajPmRI)
- [Download for iPhone, iPad & Apple Watch on the App Store](https://apps.apple.com/us/app/superqode/id6832075087)
- [Read the launch post](https://super-agentic.ai/resources/super-posts/superqode-harnesses-and-factories-on-ios-and-watchos)

## SuperQode Quorum: Automated Multi-Agent Consensus

One coding model regularly misses defects that another model catches immediately. SuperQode Quorum replaces manual copy-pasting between coding agents with a governed closed-circuit debate loop at every stage (**Plan**, **Build**, **Verify**, and **Release**).

```text
  Blind Propose / Build -> 5-Criterion Cross-Review -> Blocking Repair -> Agreement Vote -> Sealed Check -> Digest-Bound Apply
```

- **Mix any team:** combine US CLIs (`Codex`, `Claude Code`, `Antigravity`, `Grok`), China CLIs (`Qwen Code`, `Kimi Code` as Builder), and Local AI (`Ollama`, `LM Studio`, `llama.cpp`, `MLX`) with canonical self-review prevention and subscription environment filtering.
- **Local Quorum on Mac:** run two distinct local models across Ollama, LM Studio, llama.cpp, or MLX, or attach a qualified Local Reviewer to audit a frontier CLI builder.
- **Run on Mac or SuperagentOS:** isolate builds in a Git worktree on your Mac or inside an offline **SuperagentOS** VM over private VSOCK with overlay forks and disposable verifier VMs.
- **Connect Software Factories & Companion:** import `.superqode/factory.yaml` into Quorum with human gates preserved, export back to Factory YAML, inspect every vote in **SuperTrace**, and approve gates or diffs from Mac, CLI (`sq quorum`), or iPhone/iPad.

[Read the Quorum Guide](docs/quorum.md) · [Explore SuperQode Quorum](https://superqode.dev/quorum) · [CLI Reference](docs/cli-reference/quorum-commands.md)

In the Mac app, set **Reasoning** on each supported agent’s card. Open **Advanced settings** to choose models and a time limit per call. These choices apply only to this Quorum workflow.

## CodeGem for Gemini and Gemma

CodeGem is SuperQode's native six-tool Python harness for Google's model
families. Use Gemini through the Google API or run Gemma locally; add local
EmbeddingGemma when semantic code search helps. The same harness exposes
`read`, `write`, `edit`, `search`, `python`, and `bash`.

For a quick local demo, install [Ollama](https://ollama.com), download Gemma 4,
then run CodeGem in your own project. No SuperQode source checkout is needed:

```bash
ollama pull gemma4:12b
cd your-project
superqode harness run codegem "Explain the project and suggest one small improvement" \
  --provider ollama --model gemma4:12b --working-dir .
```

For Gemini, set `GEMINI_API_KEY` or `GOOGLE_API_KEY` and set
`GEMINI_MODEL` to a current model ID, then use `--provider google --model "$GEMINI_MODEL"`.
EmbeddingGemma is an optional local
dependency (`superqode[semantic-local]`) for semantic indexing and retrieval;
the ordinary CodeGem install does not download embedding weights. CodeGem runs
its tools with the SuperQode process's host permissions, so review the task and
use a trusted checkout. See the [CodeGem setup and validation guide](docs/advanced/codegem.md)
for Gemini setup, alternative Gemma runtimes, hardware tuning, and measured
results.

## The Harness Hub

`:hub` opens a browsable catalog of available harnesses: SuperQode's native
harnesses, vendor coding agents, the full ACP registry, optional runtimes,
model presets, and the HarnessSpecs your own repository defines. The same
catalog is on the web at [superqode.dev/hub](https://superqode.dev/hub).

```text
:hub                    # browse, search, and filter every route
:harness switch codex   # change harness; continuity depends on the route
:harness switch rlm --fork   # or branch into an independent attempt
```

Filter the catalog to see which harnesses are open source. Press `o` in the
Hub, or ask from the command line:

```bash
sq hub list --openness open
sq hub show deepagents
sq hub list --json          # the same catalog, for scripts and dashboards
```

Openness describes the harness implementation, never SuperQode's route to it.
A license SuperQode cannot verify is reported as unknown rather than guessed.

## Bring Your Own Agent, or Build One

Connect an agent that already exists:

| Route | Examples |
| --- | --- |
| Vendor plans | Codex, Claude, GitHub Copilot, Grok, Devin, Factory Droid, Kiro |
| ACP agents | OpenCode, Goose, Cline, OpenHands, Deep Agents Code, and the full registry |
| Optional runtimes | LangChain DeepAgents, Hugging Face Tau, DeepSeek Harness, PydanticAI, Google ADK, OpenAI Agents SDK |
| Local models | Ollama, LM Studio, MLX, DS4, llama.cpp, vLLM, SGLang, TGI |

Or write your own. Start from the wizard, a template, or plain YAML:

```bash
superqode harness wizard
superqode harness init my-coder --template coding --output harness.yaml
superqode harness doctor --spec harness.yaml
superqode harness run --spec harness.yaml --prompt "review this repository"
```

Runnable examples live in [`examples/harnesses`](examples/harnesses). An
independently installed Python harness needs one async function and one entry
point to join the catalog:

```toml
[project.entry-points."superqode.harnesses"]
my-harness = "my_package:run"
```

### Native RLM

`rlm` is the built-in recursive harness. The model gets one executable tool and
a persistent Python environment, and builds context by writing Python instead of
calling separate search, edit, and shell tools:

```python
chunks = context.select("src/**/*.py").chunk(size=8000)
answers = llm_query_batched([chunk.labelled() for chunk in chunks])

children = rlm.run_batch(["Inspect the implementation", "Inspect the tests"])
results = rlm.wait_all(children)
```

It runs on the host, in a container with `sandbox: docker`, or inside a
no-filesystem interpreter with `sandbox: monty`.
See [Native RLM](https://docs.superqode.dev/advanced/rlm/).

## Evaluate and Optimize

### Improve decisions with SystemOne Tune

Teach SystemOne how your team routes or judges work from reviewed examples, then compare the candidate on held-out data before you use it:

```sh
superqode harness tune --setup          # once: install pinned GEPA support
superqode harness tune                  # guided labeling + experiment
superqode harness tune --demo --live    # small synthetic routing demo

# From a repository checkout: uncertainty-ranked, multi-round demo
superqode harness tune --data examples/tune/factory-route-active.csv \
  --batch-size 5 --max-evals 30 --max-reflection-cost 0.50
```

In the TUI, run `:systemone tune` or open **Improve decisions** on SystemOne in Harness Hub. See the [SystemOne Tune guide](https://docs.superqode.dev/advanced/systemone-tune/).

Treat the harness the way you treat the rest of your code: measure it, then gate
changes against repeatable tasks.

```bash
superqode harness test --spec harness.yaml
superqode harness eval --spec harness.yaml --tasks eval-tasks.yaml
superqode harness eval --spec harness.yaml --variant candidate.yaml --tasks eval-tasks.yaml
```

Evaluation records behavior and never edits the spec. Optimization is a separate
outer loop, worth reaching for only once the tasks and scoring represent the
behavior that matters:

```bash
superqode harness optimize-omni --spec harness.yaml --tasks eval-tasks.yaml --max-evals 20
superqode harness promote stage
```

Candidates stay reviewable artifacts. GEPA Omni stages its selected HarnessSpec
separately, audits the mutation surfaces it is allowed to touch, and runs a
sealed held-out gate without replacing the live specification.

See the [evaluation and optimization guide](docs/advanced/harness-optimization.md)
and [Harness Promotion](docs/advanced/harness-promotion.md).

For one coding task, experimental [Harness2 refinement](docs/advanced/harness2.md)
tries instruction changes through CodeGem with Gemini or local Gemma. Start it
with `superqode harness refine` or `:harness refine` in the TUI, inspect the
selected patch and checks, then explicitly apply it.

### Terminal-Bench 2.1 harness study (22 December 2026)

A small independent study compared five harnesses driving the same hosted
Qwen4-35B-A3B deployment with matched inference settings on seven pinned
Terminal-Bench 2.1 tasks, graded by the official verifiers through Harbor
0.23.0. The SuperQode entry is the WorkBench ACP harness
(`SUPERQODE_ACP_SPEC=template:workbench`), not the CLI or TUI.

| Harness | Light study (2 easy tasks) | Main study (5 hard tasks) | Combined |
| --- | --- | --- | --- |
| **SuperQode WorkBench** | 2/2 | **2/5** (+1 invalid) | **4/7 (57%)** |
| Codex | 2/2 | 1/5 | 3/7 (43%) |
| Grok Build | 2/2 | 1/5 | 3/7 (43%) |
| Pi | 2/2 | 0/5 | 2/7 (29%) |
| OpenCode | 2/2 | 0/5 | 2/7 (29%) |

This is one attempt per cell, not an official Terminal-Bench submission, and
"Codex" means the Codex CLI driving Qwen rather than OpenAI's flagship models.
Every trial, log and verifier reward is pinned in a hash manifest; run
`python3 docs/benchmarks/terminal-bench-2026-12-22/verify_results.py` to
recompute the totals from the evidence. See the
[full report](https://docs.superqode.dev/benchmarks/terminal-bench-2026-12-22/REPORT/)
and the [reproduction guide](docs/benchmarks/terminal-bench-2026-12-22/README.md).


### Release records

Evaluation says how a harness scored. A record says what was checked before a
change shipped, which conditions had to hold, who accepted it, and what to
revert to.

```bash
sq gauge run --spec harness.yaml --tasks eval-tasks.yaml --out record.yaml
sq gauge gate record.yaml --level L2      # the CI verb
```

The format is [SuperGauge](https://github.com/SuperagenticAI/supergauge), an open
specification any tool may implement. SuperQode computes nothing new for it: the
record projects the eval result, the execution policy, the governance decisions,
the promotion registry and the event ledger it already holds. See
[Agent Quality Records](docs/advanced/agent-quality-record.md).

## Local and Open Models

Follow the [Local AI guide](docs/local/index.md) to select an engine, check a sample edit and start a session. On [macOS](docs/apps/macos.md), browse the [Model library](docs/local/library.md) or configure access for [iPhone and iPad](docs/apps/companion.md) and [Apple Watch](docs/apps/watch.md).

SuperQode is tuned for the cases where context, tool calling, and search decide
whether an agent works at all:

- **Auto context management** detects the loaded context window and compacts
  before overflow.
- **Context economy** uses bounded reads, line-numbered output, continue hints,
  spill files, and stale-output pruning.
- **Local search** registers repositories with `:workspace add`, searches with
  ripgrep, and adds semantic indexes when needed.
- **Airplane Mode** prepares a strict offline harness with network tools removed.
- **Post-edit verification** feeds fast per-file checks back to the agent so it
  can correct itself before moving on.
- **Resilient tool calls** repair malformed calls and block no-progress loops.

```bash
superqode local init --repo .     # detect hardware, generate a starter harness
superqode providers scan-free     # find current zero-price model routes
```

Local inference uses real CPU, GPU, memory, and battery. Prefer smaller models
or hosted providers when a machine is constrained.

## Code Factory Workflows

For work that has to finish across several harnesses, use a durable WorkOrder
with bounded workers, isolated worktrees, crash recovery, acceptance checks, and
an explicit human delivery decision:

```bash
sq work create "Implement and review the authentication fix" \
  --repo . --harness coding \
  --acceptance-test "uv run pytest -q tests/test_auth.py" --queue
sq work worker --id builder-01 --concurrency 2
sq work approve work_... --actor maintainer
sq work merge work_... --actor maintainer --cleanup
```

Read the [Code Factory guide](https://docs.superqode.dev/advanced/software-factory/).

## Serve a Harness Over A2A

Everything above describes SuperQode as something you run. It also runs as an
[Agent2Agent](https://a2a-protocol.org/) agent that other systems call, which is
how a harness reaches an orchestrator, a multiplayer agent computer, or a host
platform such as Gemini Enterprise or Microsoft Foundry.

```bash
superqode serve a2a --spec harness.yaml
```

Discovery is a published Agent Card. One card advertises JSON-RPC and HTTP+JSON
across A2A 1.0 and 0.3, so a single document satisfies every registration path.
The public SuperQode agent runs at
[`a2a.superqode.dev`](https://a2a.superqode.dev/.well-known/agent-card.json) and you
can call it today:

```bash
superqode connect a2a --url https://a2a.superqode.dev
```

Or use the A2A project's official CLI ([`a2a`](https://github.com/a2aproject/a2a-cli)):

```bash
a2a card get -a https://a2a.superqode.dev
a2a send -a https://a2a.superqode.dev \
  "Which harness should we shortlist for a Python monorepo?"
```

It scores 100% of MUST and 100% of MAY against the
[Technology Compatibility Kit](https://github.com/a2aproject/a2a-tck) the A2A
project maintains under the Linux Foundation, on the JSON-RPC and HTTP+JSON
transports the card declares. Reproducing that run is documented in the A2A
guide.

A remote bind is deliberate about what it exposes. It serves the
`harness-shortlist` skill, which answers questions about which coding agents and
harnesses to consider from the curated Harness Hub without touching a
repository. Running harnesses remotely requires opting in with `--expose-harness`
and naming the spec, because the spec decides what an accepted request may do.

Callers are identified by signed API keys that carry a customer, tier and
expiry, and are verified without a database:

```bash
superqode a2a-keys issue "Acme Corp" --tier one-off --days 30
```

The hosted card also advertises the independent SuperGauge record audit/exchange
extension; see [SuperGauge over A2A](docs/advanced/supergauge-a2a.md).

Read the [A2A guide](docs/providers/a2a.md).

## Serve a Harness Over UHP

The same install that drives a remote UHP server can also expose a local
HarnessSpec so other UHP clients call SuperQode:

Serving needs the `uhp` extra (FastAPI and uvicorn). The client side needs
nothing extra.

```bash
uv tool install --python 3.13 'superqode[uhp]'
superqode serve uhp --spec harness.yaml --port 8787
superqode connect uhp --base-url http://127.0.0.1:8787
superqode harness run uhp --prompt "summarise this repository"
```

`serve uhp` binds one HarnessSpec and is complementary to HarnessRouter, which
wraps third-party CLIs as a catalog. It passes the UHP conformance suite at
class core, 40 of 40 checks with no skips, and serves protocol `2026-09-12`
alongside `2026-08-11`.

The public hostname for that bind is [`uhp.superqode.dev`](https://uhp.superqode.dev/v1/uhp).
Anonymous callers get discovery and the static harness catalog (no model call).
A harness turn requires a SuperQode UHP API key and the caller's own provider
key. SuperQode does not pay for that model. Until the hostname is mapped, use
local `serve uhp` as above.

Read the [UHP guide](docs/providers/uhp.md).

## Harness Execution Model

```text
1. SPEC       Choose coding, no-tool, local-model, or custom behavior
2. MODEL      Resolve local or hosted model policy
3. RUNTIME    Run on builtin, an SDK, ACP, or another backend
4. TOOLS      Attach file, search, edit, shell, MCP, or no tools
5. SESSION    Stream events, persist history, and compact context
6. OUTPUT     Return text, typed data, workflow results, and validation
```

Sessions are durable and the harness is replaceable. Switching keeps the session
ID and replays stored context through the newly selected harness.

SuperQode also normalizes each runtime's own stream into one event graph, so a
run is inspectable the same way regardless of the framework underneath:

| Backend | Rich graph events |
| --- | --- |
| `builtin` | Model requests, deltas, tool calls, results, approvals, final output |
| `deepagents` | Model deltas, tools, subagents, memory, sandbox events, final output |
| `codex-sdk` | Model deltas, command output, patches, file changes, completion |
| `openai-agents` | Model deltas, tool calls, results, approvals, sandbox markers |
| `pydanticai` | Model deltas, tool calls, results, approval pauses, final output |
| `adk` | Run and stream events using the shared graph storage contract |

```bash
superqode harness events <run-id>
superqode harness graph <run-id> --json
```

## Documentation

| Guide | What it covers |
| --- | --- |
| [Mac app guide](apps/macos/README.md) | Install, connect and start coding on macOS |
| [Website](https://superqode.dev/#macos) | Mac app download, requirements and beta details |
| [Terminal quick start](https://docs.superqode.dev/getting-started/quickstart/) | Optional TUI and CLI installation |
| [Harness Hub](https://docs.superqode.dev/harness-hub/) | Browsing, filtering, and the published catalog |
| [Connection Methods](docs/concepts/modes.md) | Local, ACP, BYOK, SDK, MCP, A2A, and UHP routes |
| [A2A Agents](docs/providers/a2a.md) | Serving a harness over A2A, skills, API keys, and the Agent Card |
| [UHP](docs/providers/uhp.md) | Client connect/run, file upload, and native `serve uhp` (Core class) |
| [Developer Workflows](docs/developer-workflows.md) | The complete TUI and CLI command set |
| [Harness System](docs/advanced/harness-system.md) | HarnessSpec fields, runtimes, and policy |
| [Harness Protocol](docs/advanced/harness-protocol.md) | The versioned session and evidence contract |
| [Bring Your Own Harness](docs/getting-started/bring-your-own-harness.md) | Templates, wizard, and repository specs |

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](.github/CONTRIBUTING.md).

```bash
git clone https://github.com/SuperagenticAI/superqode
cd superqode
uv sync --extra dev --extra docs
uv run pytest
```

## License

[Apache-2.0](LICENSE), built by [Superagentic AI](https://super-agentic.ai/).
