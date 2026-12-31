# SuperQode for macOS

See the [macOS user guide](../../docs/apps/macos.md) and [companion access](../../docs/apps/companion.md).

**From this checkout**, open a Git project and press **⌥⌘I** for [Project Desk](../../docs/cli-reference/desk-commands.md). Type a goal, preview the team, and confirm when ready. Return here for decisions, diffs and protected checks. The CLI shares this state with the Mac.

The harness layer for coding agents. A native workspace for coding, reviewing changes, exploring Harness Hub, evaluating results and improving harnesses.

Normal launch stays on Welcome until you open a folder or choose a recent project.
Launch and project opening do not inventory model caches or probe a remembered
connection. Discover models explicitly in Local AI or connection setup. New
threads start disconnected; choose an agent or local model before sending.
Opening an existing thread restores its recorded connection where supported.
Live agent activity shows the current command or file target across supported
runtime event shapes.

For supported bundled ACP agents, choose **Install agent** in connection setup.
SuperQode downloads Node.js from nodejs.org or uses uv to download Astral's
python-build-standalone. The app reuses the runtime across projects
and keeps agent packages private to each project. Open **Manage installation**
to change the runtime version. After switching, run **Check connection** again.
SuperQode pins the direct agent packages. npm and uv resolve their dependencies
during installation, and package installers can execute vendor code.
Follow the agent's setup instructions for any model, API key or account it requires.

Open an ACP card in **Harness Hub**, then choose **Open agent setup**.
On Apple Silicon, SuperQode can install the official Goose CLI and verify its
archive before using it. Use **Configure Goose** or **Configure Fast Agent** to
open the agent's setup command in the project terminal. SuperQode checks the
ACP session after setup exits successfully.

[**Download the latest public beta (GitHub Releases)**](https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg) · [SHA-256 checksum](https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg.sha256) · [All releases](https://github.com/SuperagenticAI/superqode/releases)

Or install with Homebrew:

```sh
brew install --cask superagenticai/tap/superqode
```

**Apple Silicon · macOS 14 or later · Signed and notarized · Python engine included**

On the welcome guide, **Build your factory** opens Factory Studio for the project you already have open. With no project open, it asks you to choose a folder first.

## Guided Factory setup and presentation demo

Factory Studio's Describe page shows one step at a time: Describe, Connect,
Review, Run and Verify. Use the map to revisit a step. Model selection, source
review, protected acceptance, worker execution and release decisions keep their
existing engine contracts. Advanced setup contains the detailed model controls,
local draft recovery and all workflow starters.

Choose **Play demo** from Welcome, or **Demo** in Factory Studio, to present the
checkout-total Factory without opening a repository or connecting a model.
Use Play/Pause, Next, Back and Restart; Left/Right arrows step through the story
and Escape closes it. Playback stops at Human review until you choose **Approve
demo repair**. Motion respects the macOS Reduce Motion setting, and playback
pauses when the window loses focus.

This is a scripted illustration with zero model calls and zero file changes.
Its results do not create SuperGauge evidence or authorize a release. At the end,
you can explicitly create a disposable real sample and run a normal agent trial.

## Navigation

Use **New thread** or ⌘N to start coding. **Harness Studio** opens the native catalogue. Choose **Connected** to browse other agents or **My harnesses** to edit definitions. Recursive agents and Local AI remain accessible from the studio. **Factory Studio** opens its dedicated workspace.

**SuperTrace** opens MCP activity and links directly to factory traces. **Quality** groups Evaluations and Optimization with shortcuts to Benchmarks and SuperGauge. **Protocols** groups MCP, ACP and A2A. Search **Features** for a page or tool category and pin up to three additional pages.

To allow mobile trials, save and review the factory in the active project. Open **Settings → Remote** and expand **Factory trials** under the paired device. Review the revision and model list, then allow the phone alone or the phone and Watch. This grant permits new goals and model spend under the saved factory configuration. Local only shares cannot authorize factory execution. To withdraw access, choose **Disable trial launches**. Unsharing the project also removes the grant.

## SuperClaw security report review

Open **SuperClaw** in the sidebar or choose **Review reports…** in **Quality → Evaluations**.

Choose **Demo reports** for passing or failing offline mock reports generated in
GitHub Actions. These are scripted examples, not vendor security results. The app
verifies the bundled report hashes against their cloud generation record.

Choose **Import report…** for a local `superclaw-report/v1` JSON report, up to 1 MB.
Select a scenario to review failed checks, severity, OWASP identifiers, recorded
evidence and suggested remediation. **Show passing checks** reveals the other
observations. **Report details** contains the tool version, generation time,
permission policy and file digest. Incomplete and not-run reports stay distinct
from passed checks.

The reviewer reads JSON as data. It does not launch SuperClaw or an agent, install
packages, fetch report URLs, open referenced trace files or execute commands.
Imported reports are labelled as unverified evidence; producer identity and log
signatures are not verified. Reports do not authorize Factory release decisions.

## SuperGauge A2A Extension

Open **A2A → SuperGauge A2A Extension**. Choose **Try an Example**
to load synthetic evidence and discover the selected agent, then **Audit Record**
or **Exchange Record**. The example does not represent executed application checks. Sending to a
remote agent requires confirmation of the destination and selected documents.

For your own evidence, choose a JSON or YAML quality record and an optional
manifest, each up to 256 KB. The expected candidate and configuration digests
start with the record's values; replace them with independently known digests
to check the change you expect. **On this Mac** selects `http://127.0.0.1:8787`
for an already running A2A server. Discovery must confirm extension support
before audit and exchange are enabled.

Results separate schema, profile, manifest and binding findings from unchecked
signatures and evidence replay. Save the audit result or exchanged documents
with the export buttons. An audit never grants release authorization.

## Start coding

1. Open the DMG, drag SuperQode to Applications and launch it from Applications.
2. Choose **Open project** and select a repository you can safely work in.
3. Choose **Connect** and select an agent or model you already use.
4. Describe a small task, press **Enter** to send (**Shift-Enter** adds a line), review permissions and inspect the changes.

No SuperQode account, App Store installation or separate Python installation is required. External coding agents and local model servers may need their own setup. Their authentication, privacy terms, subscriptions and usage charges apply.

The welcome page and **Help → Getting Started & Learning** guide you through coding, review and more advanced capabilities. The Home button returns to Welcome without closing your project or discarding drafts.

## Start a Quorum task

Open a Git project, choose **Quorum**, enter a goal and select a team. Set
**Reasoning** on each Codex, Grok, Antigravity or Claude Code card. Expand
**Advanced settings** to change models or the team's **Time per call**.
The workflow's remaining time still limits each call.

For a small edit, choose **Build and review** to skip planning. For an
automated check as well, choose **All templates → Build → Test** with a
sealed SuperGauge suite. If the workflow pauses for evidence, open
**Build review notes** under **Deliverables & Verification** to see which
check the reviewer needs.

For SuperagentOS, check the CLI versions on the selected VM. Confirm any
missing CLI installation and sign in on the VM. Check the team, privacy
summary and call range in the preview. Choose **Start Quorum**
when ready. Inspect the candidate and the check results in **SuperTrace**
before you apply the change.

Use **Privacy** to prevent new Quorum agent and check launches for this repository.
You can still preview teams and inspect traces. Local inference alone cannot
guarantee that tools stay offline. This setting is scoped to Quorum. See the
[CLI guide](../../docs/cli-reference/quorum-commands.md) for reopening, stopping
and sharing a summary of the same run.

### Run a Software Factory through Quorum

Save the definition in **Factory Studio**, then choose **Run with Quorum Loop**.
You can also select the project's **Software Factory** card in Quorum. Enter the
goal and review the stage list, team, machine and budget before starting. Use
**Use the agents saved for each stage** to keep different teams across stages.

Quorum follows dependency order. Each stage proposes an artifact, gathers
independent votes and checks the acceptance criteria. Blocking findings can
trigger repair and another vote within the stage and call limits. A paired
implementation and revision review share one candidate. A human gate pauses
after agreement until you choose **Approve and resume**. Applying the final
candidate remains a separate action.

Factory check names are requirements for review. Configure protected checks
in `.superqode/verify.yaml` for automated verification. Use Studio's native
runner for conditional branches or multiple independent writers.

To save a reusable loop, choose a built-in template with reviewers and CLI
agents, then **Save or export Factory…**. Add acceptance criteria and choose
**Preview YAML**. **Export YAML…** writes a separate copy. **Save Factory** saves
the definition to this project. Inspect the diff before replacing an existing
definition. With a saved Factory selected, **Export Factory…** copies the saved
YAML, including custom stages and checks. The template
saves the execution target type. Select a machine and sign in separately on
each Mac. Quorum uses the stage limits in the YAML. A native Factory revision
loop supports up to two iterations.

## Run a coding thread in SuperagentOS

For a regular coding thread, choose **New Thread → More options → SuperagentOS**
or click **This Mac** in the composer. You can start without configuring a Mac
model, harness or Quorum workflow. Select a VM, check its network mode and pick
one installed CLI. For example, select Codex and click **Use Codex for this thread**.
Use **Install & sign in…** for sign-in instructions inside the VM. **Close** or
Escape dismisses destination setup without switching the thread.

The first VM turn imports a filtered copy of your project over VSOCK. The
thread keeps its Agent Space under `/work/thread-…` on that VM. Click the copy
icon in the composer to copy the path. Follow-ups reuse the directory, including
unapplied edits and installed dependencies. Codex resumes its saved session ID.
Other CLIs use recent conversation context. Start a new thread to use a different
VM. Threads created before persistence get a new binding on the next VM turn.
Older per-turn copies are left alone.

Mac-only changes sync before each subsequent VM turn. If the same file changed
differently on both sides, reconcile it in the VM or on your Mac before retrying.
**Review VM changes…** shows outstanding edits against the last synchronized
files. **Apply to This Mac** writes only the reviewed changes. SuperQode checks
the affected files again before writing. Check source files and messages for
embedded credentials before sending. An online VM can contact the CLI provider.

Closing a tab or archiving keeps the workspace. **Delete Thread** offers to
remove it too. The option starts unchecked when edits may be pending. Cleanup
waits for a running VM and checks the workspace identity and contents again.
Look under **Threads → VM cleanup** for pending requests. Removing a workspace
leaves the Mac checkout, VM, CLI account, vendor history and separate checkpoints
intact.

## Composer controls and isolated drafts

For supported harnesses choose **Code**, **Plan** or **Chat** beside the composer.
New Code conversations start in **Ask**. Edits and commands require approval.
**Auto-edit** allows edits while keeping command approval. **Full** permits
enabled tools without prompts. Explicit choices for existing conversations
are preserved. Plan inspects without writes, shell or network tools. Chat
answers without tools. External tools and agent processes can have their own
permissions. These controls do not provide operating system isolation.

The Worktree button leaves ignored `.env`, `.env.local` and `.npmrc` files behind.
Use **Worktree → Choose local files** to include specific files once. An agent
in that checkout can read those copies. Version hints may travel automatically.
Git still checks out tracked files, including any credentials committed to Git.

In **Superagents**, deleting an agent previews its private memory count even
after memory was turned off. **Private memory from deleted agents** appears
when an earlier deletion left records behind. Inspect the count and confirm
each cleanup individually. Shared decisions, transcripts, exports and backups
have independent lifetimes.

Use `@` to attach an available project file, paste an image, or drop supported
files into the composer. **Tasks → Isolate draft in a worktree** creates a branch
from the current commit and moves your unsent prompt, images and available file
attachments there. Uncommitted files remain in the source checkout; attachments
missing from the worktree stay with its source draft. Review before pressing Send.

**Super Agent** is a preview for drafting a harness and repository navigation
layout. Review the proposal, save a revision with a reason, then explicitly enable
it if a provider and model are bound. Generated harnesses use builtin tools with
recursion off. The optional Monty check only prints a next-prompt template; it does
not launch agents or install a plugin. The Mac app bundles Monty 1.x.

## Start with a local model

Choose **Local AI** under **More options** in New Thread. The
newcomer screen focuses on Ollama and LM Studio. It shows your Mac's chip,
memory and macOS, detects installed engines and presents model suggestions
with approximate working-set ratings. Fits includes weights, context/KV cache,
buffers and headroom against an estimated Metal budget.

If neither engine is installed, review and explicitly approve LM Studio's
official headless installer, or use **Get Ollama** and re-detect after installing.
Homebrew remains an option when present. Nothing installs or downloads just
because you open the screen. Review each start, download and load step. Model
download progress is shown in-app. LM Studio owns its transfers, so cancelling
the observer does not cancel its download manager.

Open a project to finish the context/tool readiness check on generated data.
Requested context and reported loaded context are distinct. One contract limits
context, output and KV cache; long requests include tool schemas in estimates,
trim complete older turns when possible and otherwise ask you to shorten the
prompt or start a new thread. These are conservative estimates, not exact
model tokenization. **Start coding** chooses Core and the checked model without
sending a coding prompt.

**Unload** frees model memory without deleting downloaded weights. **Stop**
stops an app-started server; LM Studio may retain loaded models in its daemon,
so unload them too. Existing servers are adopted without changing their settings.
The amber notice and **Learn more** cover memory, heat, battery and responsible
use. Models run on this Mac, but tools and configured services may use the network.
Open **Model library** to filter offline suggestions, load trending models or
search Hugging Face and LM Studio. Its **Tools** menu includes storage, Hub access,
compatibility and benchmarks. **Engines** manages runtime setup. **Advanced**
contains custom profiles, Apple helpers, comparisons and routing.
See the [Model library guide](../../docs/local/library.md). See the 0.4.0 release smoke checklist in [BETA-NOTES.md](BETA-NOTES.md). The 0.3.9 checklist remains below it.

Recommended search includes Hugging Face families. Select an exact GGUF or MLX
conversion to review its immutable revision, files and download size. Original
FP8/BF16 weights are not presented as ready-to-run GGUFs. DS4 recommendations open
the existing reviewed setup flow for your own executable and weights.

Provider setup highlights Chinese providers and aggregators with official docs,
key variable names and default endpoints. **Qwen China API** and **Qwen International
API** keep separate credentials. These are metered API routes; Coding Plan and
Token Plan keys belong in Qwen Code's interactive `/auth` flow.

### Local response limits

The local model composer offers **Output: 1K / 2K / 4K / 8K**, with 2K selected
by default. This limits generated tokens per model call, including reasoning;
it does not reduce the conversation context or cap the whole coding task.
Use 4K or 8K when a larger edit needs more output. A coding task can make several
tool/model calls and bounded continuation requests.

DS4 also offers a Thinking menu. Desktop tasks default to Off for
responsive coding; raise it explicitly for harder work. Local compaction summaries
are limited to 1K tokens. Context uses the loaded runtime's advertised window
unless an explicit saved or task limit lowers it.

These limits reduce unnecessary generation, but model size, prompt processing,
and hardware still determine latency and power use.

## Your first harness check · no API key needed

1. Open a project and choose **Evaluations** under **Improve & more**.
2. Choose a built-in harness and a bundled suite such as **decision-routing**.
3. Leave **Live evaluation** off and choose **Check setup**. This validates the
   configuration without model calls. The tasks are skipped; it is not a quality score.
4. Open **Optimization → More harness workflows → Tune routing decisions from
   examples** and choose **Try practice examples · no calls**. Label the synthetic
   examples and reopen the saved round to learn the workflow. Practice cannot run
   live optimization or authorize adoption.
5. For real measurements, prepare your own graded tasks/examples, configure the
   required local model or provider keys, and explicitly authorize live execution.
   Review budgets, missing evidence and regressions before saving a candidate.

**Help → Getting Started & Learning → Harnesses** offers the same path inside the
app. Preparing an experiment or opening a screen does not start a live run.

## Choose your connection

**Harness Studio** is a primary sidebar destination for editing/importing a
HarnessSpec, validating without model calls, saving immutable revisions and
reviewing repeated read/edit checks. Choose a local model or provider route,
then select a saved revision for Agent Space. Unsaved Studio drafts last for the
current app session; saved revisions persist. Repeated checks use a restricted
read/edit profile, excluding source hooks, MCP, delegates, fallbacks and shell
execution. These checks do not certify the complete harness.

**Harness Hub** is available directly in the sidebar. Its **Build a harness**,
**Agent runtimes** and **ACP agents** actions also appear in Command-K.
Agent runtimes lists all 28 registered runtime/backend IDs, with setup status
and the supported selection path for each. See the
[complete runtime inventory](../../docs/integrations/runtimes-harnesses.md).

ACP agents now appear in a searchable icon grid with launcher/verification
filters. Open a card for guided setup, or explore the separate clients/ecosystem
directory. Threads show the distinct harnesses used, including multiple icons
after switching agents.

**Agent activity** brings app-owned threads across projects into one priority
view, with opt-in native alerts. Fork a finished thread into a new Git worktree,
review its context draft and integrate clean committed changes explicitly.

**All work** now combines the app-owned activity surface with an **External history**
tab. Connect a Codex session folder explicitly, browse/search its metadata and
review a text handoff into a new or idle thread's draft. Source files remain
unchanged; recorded external history does not imply live status or native resume.

New Thread and Getting Started offer the same four choices.

- **SuperQode harnesses** lets you pair a built-in harness with a local model or provider key.
- **Coding agent CLIs** shows direct tools under **Signed in** and **Installed on this Mac**. Open **Other CLIs** to discover more tools, including a separate **Via ACP** list. Search by name, command or adapter. **Signed in** uses local sign-in evidence. Antigravity appears under installed tools when SuperQode finds `agy`, even if its version check fails. Use **Refresh** after installing, updating or signing in.
- **Protocols** opens ACP for local agent processes, MCP for tools and client setup, or A2A for remote agents. UHP is available under Other protocols.
- **Model providers & hosts** accepts provider keys, including OpenRouter, Baseten, Doubleword, Fireworks AI and Together AI. Alibaba Model Studio is available here too.

Find **SuperagentOS**, **Local AI**, **SystemOne**, the harness builder, SDKs and the full catalog under **More options**.

Select a CLI to see **Where to run**. **This Mac** is selected by default. Codex, Claude Code, Antigravity and Grok can also run as native CLIs in **SuperagentOS**. Choose a machine and confirm the guest CLI, which has its own sign-in. The external sandbox preview is informational only.

Choosing a SuperQode harness in Connect or **Switch harness…** opens **Where to run** every time, including when you choose the current harness again. Restoring a conversation and sending a message keep your settings. The harness runs on **This Mac** with a local or hosted model. Choose **SuperagentOS** in setup or click **This Mac** in the composer to switch to a guest CLI. This uses the guest CLI’s own model, tools and sign-in. The SuperQode harness and its web search stay on the Mac.

Use the machine dropdown or click a machine card when one to four machines are available. Start the machine to see installed, supported CLIs. Pick a CLI and confirm its name and machine before sending. **Installed** reports a local check of the guest binary. It does not verify vendor sign-in.

For a first machine, open SuperagentOS, enable Local control, create and start a machine with Online (NAT) networking, and run `saos setup` in its Console. Click **Refresh** in SuperQode and open **Install & sign in…** for the sign-in commands to run in the VM.

Workbench, SystemOne and other native harnesses with the web search tool also show optional search setup. **Continue** keeps the current choice. DuckDuckGo works without a key. Pick Exa, Parallel or Z.AI to use an existing key or save a new one in macOS Keychain. **Skip** discards a pending change. Click **Search · DuckDuckGo** (or the active provider) inside the prompt box or below the compact reply field to reopen the picker. **All search settings…** and **⌘, → Web Search** provide key management, Auto and provider tests. Changes apply to new runs across projects. Plan and Chat keep search off. CLI, ACP and guest agents manage their own tools and search settings.

Connection options depend on the runtime. Supported ACP agents expose model, mode, configuration and slash-command controls when advertised. Resume and remote cancellation also depend on the selected runtime. Existing terminal credentials remain supported, and optional app-managed provider keys can be saved in macOS Keychain.

Choose **Agent controls** beside the composer for CLI settings and commands.
Codex CLI exposes account models, reasoning effort, native Plan mode, sandbox
and approval settings. Antigravity CLI loads `agy models` and supports model,
agent and reasoning effort overrides (effort requires agy 1.1.5 or newer).
Grok CLI loads its subscription model catalog; Grok Build and other ACP agents
use the models, configuration choices and slash commands advertised by their
session. Copilot uses its account catalog, including plans where Copilot chooses
the model. Refreshing these catalogs does not send a coding prompt.

The panel also reads Codex inventories (sessions, usage, skills, plugins, apps,
hooks, features, permissions, MCP and redacted configuration) and Antigravity
agents, plugins, release notes and help. **Vendor CLI** lists commands from the
installed Codex, Grok or Antigravity binary. Browse into a command for its usage
and flags, supply arguments, and choose **Run in terminal**. **Open interactive
CLI** starts the vendor's terminal interface for slash commands and sessions.
**Managed Agent** opens setup for Google's hosted Antigravity route with a Gemini
API key. The interactive CLI is a
separate vendor conversation with its own tools and permissions; it does not
change the model override or transcript of the current SuperQode thread.
Unknown/custom ACP launchers are never guessed into interactive commands.
Install/sign-in guidance remains in Connect, and new threads still start without
a connection. Nothing installs, authenticates or starts an interactive CLI just
by opening Agent controls.

Account sign-in shows agent progress and device-code instructions, with a manual
browser link when the agent prints an HTTPS login address. Failed sign-in stays
visible with recovery guidance and a retry action. Codex SDK uses the installed
Codex CLI login; a forced sign-in waits for the CLI to finish successfully rather
than accepting a credentials file left by an earlier login. Closing an unfinished
sign-in cancels its process. A completed sign-in leaves a confirmation in Connect;
choose **Use this connection** to continue.

Connection setup names missing local components and links to vendor installation
documentation. **Sign in** stays disabled when its vendor CLI is missing, and
**Use this connection** stays disabled when its execution runtime is missing.
After installing, choose **Check installation again**. An installed SDK can use
an existing vendor login without a standalone CLI. Optional Python SDKs must be
included in the app's engine; installing packages into an unrelated Python
environment does not update the app.
Reviewed agent installs also check for their package manager, such as Node.js
and npm, uv or Bun. If it is missing, the install action is disabled and links
to its official setup documentation.

ACP setup now includes explicit official-registry refresh, reviewed installation,
advertised agent/terminal sign-in and startup verification. Add, edit or remove
project-scoped custom ACP launch commands from the same flow. Engine and writer
leases protect restart recovery, and interrupted tasks are available for review
without automatic replay.

**Pydantic Coder - Experimental** is available in the shared ACP agent catalog.
Choose **Install agent**, **Check connection**, then **Use this connection**.
Its Pydantic AI Harness 0.75.0 runtime installs separately from the bundled
engine. OpenAI, Anthropic and Google keys configured in SuperQode are passed to
the connector; choose the model in Agent controls. Writes, shell commands and
MCP tool calls request approval, and sessions can resume after a process
restart. This uses the coding engine behind Pax; Pax's own terminal UI and
plugins are separate. Approved shell commands run on your Mac as your user.

You can change agents within the same conversation. SuperQode keeps the local transcript and sends bounded conversation context to the selected agent. Returning to an agent resumes its compatible session when available. Agent permissions and authentication remain separate; historical images may need reattaching, and long handoffs may omit messages from agent context while retaining them in your local history.

Selecting a connection does not automatically install an agent, download weights or start a paid model call. Model tests, evaluation and optimization can incur provider charges; review their prompts and budgets before starting.

Use **Share to thread** on a finished conversation to preview recorded text and
append it to a new or idle thread's draft in the same project. Review and send
from the destination. Existing drafts are preserved; attachments and provider
sessions are not transferred. Sharing adds text to a draft and does not start
automatic agent-to-agent communication.

## Local AI and background work

**Local AI** is directly available in the sidebar and Command-K, including before
project selection. Search the shared TUI catalog or Hugging Face, review exact
GGUF/MLX files and download size, configure a supported server and select an
advertised local model for a native harness. LM Studio-compatible search uses
Hugging Face artifacts. Context/KV controls follow each runtime's capabilities.
Downloads and setup have recorded output, progress and cancellation. Available
formats, context sizes and cache settings depend on the selected server and model.

**DwarfStar · DS4** sits beside MLX, Ollama, and LM Studio in **Local AI**. It
uses your separately installed `ds4-server` and downloaded GGUF weights, such
as `ds4flash.gguf`. A configured model is listed even while the server is
stopped, and **Start coding** can launch and bind it. Choose **Set up DS4…** or
**Configure DS4…** to select the executable and weights, set context, the
disk-KV cache directory/limit, an optional vision encoder, and SSD streaming,
then review the exact local command before running it. The last reviewed
configuration is remembered. The setup screen links to the upstream
[antirez/ds4](https://github.com/antirez/ds4) guide. This UI does not build
DwarfStar or download weights. The server binds to loopback on port 8000; an
existing server keeps its current settings. Once ready, choose **Use model…**
to bind an advertised model to a supported harness, or **Check…** for explicit
readiness checks. Stop is available only for an app-owned process.

**Storage & Hub access…** configures a shared Hub cache location and verifies a
Hugging Face token, with optional macOS Keychain storage. **Harness compatibility…**
shows every registered runtime and saved check evidence. A running server's
**Check…** offers model-format probes or a bounded Core read-tool roundtrip on
generated data; these remain distinct from full coding quality. MLX installation
now uses its own environment rather than modifying the app's packages. TUI users
can use `:local serve ollama --ctx 16384 --kv-cache q8_0` or `ctx=16384 kv=q8_0`
in the inline start prompt.

While idle, **Settings → Local engine → Keep agent work running when the app
quits** opts into the private background engine. Reopening reconnects to ongoing
work without replaying prompts. App terminals close on quit; engine/Mac loss
still interrupts work.

## Your daily workspace

- **Threads:** search complete project thread metadata, pin or rename conversations,
  archive/restore finished work and return to older drafts. **Connection Diagnostics**
  shows startup evidence and advertised agent capabilities.
- **Agent Space:** stream responses, inspect tool activity, approve or deny actions, continue supported sessions and use direct Chat mode.
- **Review:** inspect turn checkpoints, uncommitted layers and committed branch diffs; select lines and add revision-bound feedback to a follow-up draft.
- **Files:** browse and edit source, create files, inspect diffs, stage or unstage changes and create local commits after confirmation.
- **Context:** attach project text or images, preview selected context and manage supported context-window and compaction controls.
- **Tasks:** prepare independent tasks, reorder the queue and explicitly start work. Failed tasks pause the queue; interrupted work is not automatically replayed.
- **Checkpoints:** inspect recorded changes and use guarded restoration, undo and redo.
- **Terminal:** run interactive project commands in the integrated native terminal.

**Settings → Appearance** offers Dark, Light or System appearance and a separate
native accent choice: Graphite (the neutral default), System, Purple, Blue, Teal
or a custom color. Accent labels adapt for contrast against light/dark surfaces.
Navigation stays neutral; harness identities retain their icons, while approvals
and errors keep distinct status colors. These Mac accent preferences are saved
locally and do not import or change the TUI's full theme catalog or custom files.

The navigation rail names **Harness Hub**, **Harness Studio**, **Super Agent**,
**Evaluations**, **Optimization**, **Local AI** and **Tools** directly. **Threads**
returns to the conversation workbench. **Features** opens the complete feature
browser. Repository shortcuts remain in the workbench's action menu.

The open thread gives its transcript and composer the full workbench width by
default. Agent activity starts collapsed above the composer; expand it to inspect
the recorded events. Working text and the moving bar remain visible while a run
is active. The read-only inspector opens only on request using
**Changes** or **Review**, never automatically when a task completes. On smaller
windows, **Hide changes** returns to the conversation. The inspector defaults to **This turn**,
which reads recorded checkpoint changes. **Project changes** explicitly shows the
current project's uncommitted edits; unrelated edits are not attributed to the
selected agent. Empty or unavailable turn evidence never silently falls back to
project changes. **Open full review** keeps line feedback, revision checks,
staging and branch comparison available.

**Files**, **Terminal**, **Tasks** and **Checkpoints** open project-scoped panels
without changing the selected thread. Expand a panel to focus on editing, then
restore the conversation. Shells and queued work still require explicit start.
The composer's route chip controls the next message; its menu contains connection
management. An offline engine disables Send and keeps the unsent draft.
**Switch harness…** beside the chip opens the harness chooser for the current
conversation. Harness files from the repository appear first under **This
project**. A harness that fits the current model returns you to the same
conversation and applies from your next message. Other harnesses continue to
model setup.

The sidebar is dedicated to project threads. Search by title or harness, or filter
**All**, **Working**, **Needs you** and **Pinned**. Threads show recorded harness
icons, mixed-harness history and readable status. Older records without harness
metadata show a neutral icon rather than guessing from the model.

Conversation tabs also show harness identity and status, stay in opening order,
group turns from the same conversation, and are remembered per project. Use
**Control-Tab** and **Control-Shift-Tab** to switch between open tabs. Closing a tab
keeps its conversation, unsent draft and running work; reopen it from the sidebar
or the full thread library. The plus button starts a new conversation.

**Command-K** opens the command palette. Search actions,
the twelve most recent runs in the current project, or eight recent projects.
Use Up/Down and Return to choose, or Escape to close and return to the previous
control. Unavailable actions show what they need. Menu actions and palette actions
share their shortcuts and availability rules.

The app includes session continuity and draft recovery:
conversation-specific drafts, Back/Forward navigation, file-edit recovery and
reading anchors.

The app also includes a native review workspace,
with file/hunk navigation and guarded staging of a reviewed file.

## Harness Hub, evaluation and optimization

**Harness Hub** lets you explore shared harness definitions and choose a setup for coding, evaluation or optimization. Your project can keep its own inspectable HarnessSpec.

**Evaluations** compares baselines and candidates, including per-task outcomes, costs and regressions. Review setup before authorizing live execution.

The app includes a task comparison inspector for evaluation and
optimizer held-out results. Choose a candidate, search task IDs, filter
regressions/improvements/incomplete evidence, and inspect reasons and reported
cost/time changes. Unknown usage remains unknown; smoke-only checks do not count
as task-quality improvements.

**Optimization** supports bounded Omni experiments, candidate diffs and reviewed adoption of a validated harness revision.

**Tools** provides typed command forms for additional workflows, including WorkOrders, skills, memory, MCP, refinement, promotion, local engines, model downloads and other optimizers. Some advanced capabilities use these forms rather than dedicated graphical dashboards.

## Appearance and accessibility

Choose dark, light or system appearance in Settings. SuperQode's purple, pink and orange branding adapts for readable text. Gradient responses are optional; source code and diffs keep plain text colors. Animations respect Reduce Motion, materials respect Reduce Transparency and Increased Contrast uses system text colors.

## Data and permissions

Projects and history remain on your Mac. Requests and explicitly attached context go directly to your selected provider or remote agent. There is no SuperQode cloud-history account. Local application data is stored under `~/Library/Application Support/SuperQode`.

Agents and terminal commands run with your Mac user's access; the app is not an operating-system sandbox. Use trusted agents and a backed-up repository, review commands and inspect changes. History and evidence exports may contain private project content, so review them before sharing.

macOS privacy prompts (for example Music, Photos, Contacts or control of another app) come from macOS, not from SuperQode, when an agent or a command reaches a protected folder or app. Open a single project folder rather than your home folder, Desktop, Documents, Downloads, Music, Pictures, Movies or the iCloud Drive root, and SuperQode asks before opening one of those. If a prompt appears anyway, choose Don't Allow unless you expected the agent to need that access. You can review choices later in System Settings > Privacy & Security.

## Beta notes and feedback

Some integrations and advanced workflows are experimental, and full terminal feature parity is not included. This build supports Apple Silicon. Intel Macs are not included. Private iPhone access uses your own Tailscale account and stays on this Mac. Updates are manual: quit SuperQode and replace it with a newer download.

Read the [beta notes](BETA-NOTES.md), [verify the checksum](https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg.sha256), or [report an issue](https://github.com/SuperagenticAI/superqode/issues). Include app, macOS and agent versions and remove credentials and private project content from reports.

## Build from source

For the full Python, macOS, Homebrew tap, and Apple Companion release workflow, see [RELEASING.md](../../RELEASING.md).

Requires Xcode with the macOS SDK, Apple Silicon and macOS 14 or later. Packaging the [Swift MCP helper](SwiftMCP/README.md) requires Swift 6.2.3 or newer. The packaged hosted MCP inspector and private harness tasks use the helper on macOS 15 and later. macOS 14 and standalone SwiftPM builds use the JSON client.

Create the isolated engine environment and payload from the repository root:

```sh
UV_PROJECT_ENVIRONMENT=apps/macos/.build-venv uv sync --frozen --no-dev --no-editable --python 3.13
python3 apps/macos/scripts/bundle-runtime.py
python3 apps/macos/scripts/make-icon.py
apps/macos/scripts/build-app.sh
open apps/macos/release/SuperQode.app
# Optional local installers:
apps/macos/scripts/package-distribution.sh
```

SwiftPM pins SwiftTerm for the AppKit project terminal; its license is bundled with the app. The runtime builder pins the compatible Omni optimizer revision and records dependencies and source provenance. Model weights, user configuration and credentials are excluded from the bundle. Python is an execution dependency; all desktop presentation, navigation, lifecycle, dialogs and integration are Swift.

To build a shareable release in one step (signs, notarizes, staples, verifies and writes `SuperQode-X.Y.Z-arm64.dmg.sha256` next to the DMG):

```sh
SIGNING_IDENTITY="Developer ID Application: Name (TEAMID)" apps/macos/scripts/release.sh
```

It needs a Developer ID Application certificate in Keychain and a notary profile created once with `xcrun notarytool store-credentials superqode-notary --apple-id YOU --team-id TEAMID`. Set `UPLOAD=1` to also publish to superqode.dev, or `SKIP_ENGINE=1` to reuse the existing Python payload when it matches `uv.lock`. A changed dependency lock, missing manifest, or missing interpreter automatically rebuilds the payload. Every build applies the runtime patches and validates the current engine's requirements before signing.

The release build includes the [Swift MLX helper](SwiftMLX/README.md). Building it needs the macOS 27 SDK and the Xcode Metal Toolchain component. Set `SUPERQODE_INCLUDE_SWIFT_MLX=1` to include it in a development app build. On Apple Silicon with macOS 27 or later, open **Local AI → Advanced → Swift MLX** to use a cached Qwen3 model or review a starter download.

For development, `swift build --package-path apps/macos` builds the executable. The packaging script selects full Xcode when available and places compiler caches inside `.build`. `CONFIGURATION=debug apps/macos/scripts/build-app.sh` packages a debug build. Open `Package.swift` in Xcode to work on the native sources.


### Factory Studio

**Factory Studio** in the Harnesses navigation group edits the same seven-layer
FactorySpec used by `sq factory`. It provides seven workflow starters, description-based
local drafting, explicit AI-assisted
proposals, workflow preview, validation, definition diffs, revision history,
pinned trials, stage gates and protected verification evidence. Model execution
uses the existing desktop job engine; generation and execution require explicit
actions. Draft edits never change an existing trial.

Factory Studio has a dedicated sidebar for **Build, Test, Improve, Export and
Manage**. Description, configuration, workflow, acceptance and source editing
occupy separate pages. Advanced tools remain directly accessible. Saving asks
for a revision reason only when needed. Factory mode replaces the broader
application navigation rail; Home returns to other features. Unapplied settings
and source drafts survive page changes. See [the developer flow](../../examples/factory/DEVELOPER-FLOW.md).

**Export → Portable package** creates a plain ZIP of editable declared sources,
the resolved snapshot, checksums and headless operating instructions. The app
need not remain open on the target host. An appropriate reviewed SuperQode CLI
runtime is still required; another vendor's platform needs an explicitly tested
adapter. See [portability](../../examples/factory/PORTABILITY.md).

Before preparing a deliverable trial, add protected evaluator probes and a pinned
release authority. The app can explicitly enroll a Secure Enclave P-256 key,
protected by user presence, and add its public key to the draft. Review and save
that policy. After verification, inspect the exact candidate diff, authenticate a
short-lived signature and explicitly apply the approved patch to the working tree.
Commit, push and deployment remain separate actions. The Python engine verifies
the signature; the signing UI follows Apple's
[Secure Enclave key protection](https://developer.apple.com/documentation/security/protecting-keys-with-the-secure-enclave).
No key is enrolled or accessed just by opening Studio.

See [Factory commands](../../docs/cli-reference/factory-commands.md) for policy,
probe format, release protocol and current execution limits. For source development,
`SUPERQODE_SOURCE_ROOT` explicitly selects that checkout's `.venv` and `src` rather
than a bundled runtime; packaged apps continue to use their bundled engine.


Factory Studio's **Manage → Source control** page reviews and commits the saved definition
and declared components, including supported ignored `.superqode` source files.
It runs a local commit as an existing engine job, with a separate Git index so
unrelated staged work is preserved. Runtime stores, session history, generated
snapshots and credentials remain excluded. Review and commit sources before
preparing a trial; existing trials keep their original HEAD baseline. Commit
signing and hooks use the user's Git configuration. Nothing is pushed or deployed.
See the [Factory source-control contract](../../examples/factory/README.md#version-sources-from-the-native-app).


### Factory Trial Suites

**Factory Studio → Test → Trial suites** now provides reusable paired workflow replay
and a comparison scorecard. Prepare isolated projects from committed application
inputs, run the existing workers and protected verifier, review each gate's patch
and evidence, and continue explicitly. Known failures have bounded operator
retries; uncertain outcomes still require reconciliation. History preserves
verified outcomes, usage, failures and operator decisions. No suite action signs
or applies a candidate. See [Trial Suites](../../examples/factory/README.md#reusable-trial-suites)
for the schema, pinned inputs, aggregate budgets and current fixture limits.

Inside **Trial suites → Failures & proposals**, scan recorded failures, review
their tentative classification and create a bounded stage-goal or model-binding
experiment. Repeated scans deduplicate evidence and identify reused outcomes.
Load the proposal into the suite editor, run explicitly, then link only matching
paired results. Scanning and proposal creation make no model calls. Links retain
ties, regressions and holds and grant no adoption or release authority. See
[failure triage](../../examples/factory/README.md#failure-inbox-and-reviewed-experiments).

### SuperTrace

In **Factory Studio → Observe → SuperTrace**, filter runs by task, status, recent activity or pinned revision. You can also search for **Open SuperTrace** in ⌘K. Select a stage to compare attempts and see model and tool timing on a shared scale. The event timeline and evidence remain linked to the same WorkOrder. **Inspect trace** in the Attention Inbox opens the associated stage or verification or monitor receipt. The Learn Inbox links completed comparisons back to their source trace. Older runs show their recorded lifecycle and receipts. Harness detail depends on the events emitted by the runtime.

- **Destinations** shows OpenTelemetry, LangSmith, Langfuse, Arize Phoenix, Logfire and MLflow before the first run. Choose a tile to inspect its endpoint requirements and the project delivery queue. From a selected WorkOrder, **Export trace** previews the span count and payload size. Use **Save JSON** for a local file, or queue the reviewed payload and send it with the destination's credentials. Credentials are used for the send. The queue shows receiver failures and retry state.
- **Coding sessions** and **Harness checks** let you opt in per project to viewing activity already recorded by the desktop engine. Use **View trace** beside a coding turn or a Harness Studio check to open it directly. Connected ACP agents show the tool, approval and lifecycle events they report. Finished sessions use the same metadata-only export queue as Factory runs. **Turn off session traces** hides session activity and pauses pending session exports.
- **Create regression case** or **Save as benchmark task** saves an evidence reference and your expected outcome. Start from a specific failed attempt to retain its exact event. Classify regressions so auth, infrastructure, policy and evaluator failures stay out of optimizer inputs. In **Set up experiment**, map it to a held-in task in a graded suite and select a disposable fixture. Preview the metric allocation for native evaluator-optimizer, GEPA, MetaHarness or Omni. A regression replay must fail on the baseline and pass on the candidate before the sealed comparison opens. Later experiments in that case family need fresh held-out examples. Withdraw a reviewed case from its trace to pause future experiments and admissions that depend on it.
- **Scoped rollout** under comparison evidence pins the passed proposal and its baseline to a capped set of new WorkOrders. It pauses candidate intake after the chosen stage-failure threshold, a verification hold or a failed monitor check. Use the same view to inspect the cohort or pause it manually.

In **Optimize → Campaigns**, prepare a campaign from the saved opt-in policy, review and admit evidence, run one experiment or start the bounded worker, and drain it from the same page. Campaigns show measured spend and link back to comparison evidence. The existing reviewed-failure trigger uses reviewed Trial Suite evidence.

The equivalent headless commands are under `sq factory traces`. The base CLI supports OTLP/HTTP JSON for OpenTelemetry and MLflow. Install the `observability` extra to send protobuf to managed trace endpoints. The macOS app bundles the protobuf runtime.

### Guarded Factory improvement

**Factory Studio → Build → Workflow** previews explicit input/output contracts,
conditional stages and bounded implementation/review loops. **Improve → Workflow experiment** exports a goal-only
experiment for an entry, dependent or reviewer stage into Trial Suites, then
prepare and run it explicitly. The scorecard exposes validated handoffs,
candidate bindings and durable skipped-stage receipts. See
[workflow composition](../../examples/factory/WORKFLOW-COMPOSITION.md) for the
supported schema and limits.

**Factory Studio → Improve** pins a saved Factory, selected harness, graded suite
and disposable fixture. Choose harness instructions, an explicitly bound skill,
a primary model route, or an ungated workflow entry-stage goal.
Create a project skill and binding from **Create skill & bind to draft**, then
review and save the draft before using it. Bound Markdown bodies are appended
to harness system instructions; they grant no tools or scripts.
Edit or import a proposal, or explicitly run native evaluator-optimizer, GEPA,
MetaHarness or Omni portfolio search on held-in examples. Choose the engine before preparation and inspect
shared request accounting from **Improve → Comparison evidence → Refresh usage**.
The adapters permit harness instruction/role/description edits, skill body
edits with frontmatter fixed, a model from explicitly pinned choices, or one
entry-stage goal. Tools, context paths, permissions, graph, gates, criteria and
release policy stay fixed. Evidence-only stages must preserve the copied fixture.
Route receipts bind each variant's actual model; stage receipts bind its native
WorkOrder prompt. A separate held-out comparison must show a
strictly better pass rate with no regressions and complete required budget evidence.

Comparison history survives reopening. An exact completed engine job and matching
receipt are required before adopting a proposal into the draft. Save, commit and
new-trial preparation remain explicit. A process-group watchdog enforces the
selected wall-time ceiling. Unknown usage holds required-budget decisions.
No optional optimizer is installed automatically. Reflection, search scoring and
the final comparison now share token/USD/tool accounting and one wall deadline.
Uncertain usage stops admission and adoption; in-flight overruns remain visible.
See [shared optimiser metering](../../examples/factory/OPTIMIZER-METERING.md).
See [Factory improvement contracts](../../examples/factory/README.md#export-and-optimizer-contracts)
for scope and evidence limits. This is selected-harness output evaluation, not
whole-Factory certification; copied fixtures are not an OS sandbox.

### Factory operations

**Factory Studio → Manage → Operations** checks the current host, runs protected synthetic
isolation probes, prepares disabled launchd/systemd worker packages, and creates
verified Factory source recovery/evidence archives. Restore writes into a new
folder and keeps historical evidence inert. Retention previews and explicitly
deletes only generated archives, with an unchanged inventory required.

Starting a generated worker requires an operator action, passing actual-host
probes and the pinned engine, Factory and application commit. It prepares fresh
target-local work from the selected goal, preserves gates and never imports a
source-machine queue. No service is installed or activated by Studio. Actual
Linux workers require actual Linux validation. The separate encrypted runtime
checkpoint restores supported instances to their absent original path, with
execution disarmed until host checks and reconciliation. **Runtime recovery &
retirement** also reviews cancellation of pending work while retaining evidence. See
[the operations runbook](../../examples/factory/CUSTOMER-OPERATIONS.md).

Factory tabs retain unsaved forms and the source editor when switching pages.
Completed background actions leave a newer tab choice in place; their recorded
results remain available to open explicitly. Hidden editors cannot take keyboard
focus.
