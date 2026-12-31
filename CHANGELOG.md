# Changelog

All notable changes to SuperQode will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.53.3] - 2026-12-31

- **Quorum for small edits.** Choose **Build and review** directly on the Mac setup screen to skip planning. For documentation-only changes, reviewers get a comparison against the Git base. A one-line edit shows which line changed and whether the other lines stayed identical.
- **Clearer review decisions.** When reviewers approve a patch but still need verification evidence, Quorum identifies the reviewer and shows their notes. The Mac app distinguishes review-only runs from runs that passed automated tests.
- **More focused planning.** Agents get guidance to follow project instructions, check existing test coverage and keep acceptance criteria tied to the goal. Independent peer challenges can run concurrently when parallel review is enabled.
- **macOS 2.53.3 (build 139)** bundles the matching Python 2.53.3 engine.

## [2.53.2] - 2026-12-30

- **Quorum reasoning controls.** Choose reasoning effort on each Codex, Grok, Antigravity or Claude Code card. Use **Advanced settings** to choose models and set a time limit per call for this workflow.
- **Faster Grok reviews on SuperagentOS.** The Mac app starts Grok in the VM with `grok-4.7-build-fast` and low reasoning effort. You can change both before starting.
- **VM readiness and recovery.** Check CLI versions and install missing agents with confirmation. Quorum checks support for the selected options before sending the project. If Antigravity updates itself, Quorum can restore a verified copy of the pinned VM version while retaining the updated files.
- **SuperGauge evidence during Build.** In SuperagentOS **Plan → Build → Test** runs, reviewers see check results for the exact patch they review. The Test stage checks the agreed patch again. Inspect the evidence in SuperTrace before you apply.
- **macOS 2.53.2 (build 138)** bundles the matching Python 2.53.2 engine.

## [2.53.1] - 2026-12-30

- **Companion Quorum launch on default pairings:** Default paired iPhone and iPad devices can launch new Quorum workflows and Factory Quorum loops with standard task access while keeping Git staging (`review`), Factory gate approvals, and Apply (`approve`) strictly separated.
- **Resume paused Quorum workflows from iPhone:** Added lease-bound `quorum.workflow.continue` with strict attempt checking (`resume_count`), uncommitted-change guidance, and clear Mac-inspection notices for failed runs.
- **Active-first Quorum history & concurrent preloading:** Projects with running workflows, pending gates, or Quorum history surface first in **Sessions -> Quorum**, load concurrently up to four projects at a time, publish refreshed Watch counts once complete, filter checkout-scoped runs before applying history limits, and show explicit errors with **Retry** when loading fails.
- **macOS per-device permission toggles (`2.53.1`, build `137`):** Added a **Permissions** section under each paired device in **Settings -> Remote** with toggles for `tasks`, `cancel`, `steer`, `evaluate`, `approve`, `review`, `superagents`, `edit`, `queue`, `restore`, and `optimize` so permissions can be adjusted or downgraded to read-only without re-pairing.
- **iOS, watchOS, and Widget Companion `0.3.1` (build `22`):** Ships with default-pair Quorum launch, active-first project ordering, paused workflow resume, explicit history error recovery, and synchronized Watch updates.

## [2.53.0] - 2026-12-29

- **Quorum multi-agent workflows** expand across US labs (Codex, Claude Code, Antigravity, Grok), China frontier CLIs (Qwen Code, Kimi Code), Local AI engines (Ollama, LM Studio, llama.cpp, MLX), and isolated SuperagentOS VMs. Apply is digest-bound with atomic rollback, coordinated macOS `kqueue` cutoff, isolated recovery archives, and hardened subscription environment filtering.
- **Persistent SuperagentOS coding threads** keep a dedicated `/work/thread-*` workspace per conversation with native Codex session resumption, 3-way Mac/VM synchronization, explicit Review & Apply, and verified workspace cleanup on thread delete.
- **Bidirectional Software Factory and Quorum bridge** lets you import `.superqode/factory.yaml` into Quorum with preserved human-approval gates, launch Quorum loops directly from Factory Studio, and preview, save, or export portable Factory YAML.
- **macOS app `2.53.0` (build `136`)** syncs its version with the bundled Python engine and introduces a redesigned New Thread connection picker, CLI discovery catalog, inline Web Search key setup, and a more spacious expanded prompt box.
- **iOS, watchOS, and Widget Companion `0.3.0` (build `21`)** adds SuperagentOS thread visibility, VM diff Review & Apply, Quorum workflow monitoring and launch, digest-bound Factory human-gate approvals, and Factory Quorum loop launches.

## [2.52.0] - 2026-12-28

- **Quorum** runs reviewers in parallel by default on SuperagentOS. Guest workflows report snapshot transfers, review forks, agent activity and trace exports. Grok and Antigravity support headless reviews in plan mode.
- **macOS public beta 0.8.58 (build 135)** adds a SuperagentOS setup wizard and live machine panel. Preview a Debate Room, follow the team’s discussion in Markdown and inspect runs in SuperTrace.

## [2.51.1] - 2026-12-25

- **Windows CLI compatibility** restores command discovery for Project Desk and Quorum. Workspace writers use native Windows file locking. Persistent terminals explain when a macOS or Linux host is required.
- Includes the [2.51.0 release](https://github.com/SuperagenticAI/superqode/releases/tag/v2.51.0) with Quorum, Project Desk, local AI and Superagent improvements.

## [2.51.0] - 2026-12-25

- **Quorum** starts with a goal and an installed team. Manual selection is the default. Preview a template, permissions and call limits before starting. Automatic team selection and recursive planning are optional. Two eligible agents can propose independently, critique, grade and vote on the same revision. Blocking findings require repair and fresh review within the run budget. Inspect the candidate before applying it.
- **Project Desk** brings decisions, worktrees and run evidence together. Use `sq desk` to check what needs attention. SuperTrace records proposals, grades and votes. Review, protected checks and delivery each have their own status.
- **Local AI** recommends Core or Silicon using the task and context budget. Use `sq local start --preview` to check fit, `sq local check` for a disposable edit, or `sq local trending` to request public catalog results. Quick start supports Ollama, LM Studio, llama.cpp and MLX. Regular search stays local unless you request an online source.
- **Harness Studio and Superagents** add starter exercises, repository-specific recall previews, per-turn memory controls and WorkOrder drafts. Use `sq superagent attention` to find pending approvals, proposed memories and review decisions.
- **Factory** can draft with a local model and bind a private Core or Silicon coding worker. Review the draft before activating it.
- **Companion** defaults new sharing to a selected project. New controlled phone tasks default to Ask. Explicit permission limits override previous approvals. Managing engineers and memory requires its own grant. iPhone and Watch can show shared Quorum activity. Access depends on explicit grants and your own network.
- **Python tooling** replaces the Node-based interoperability examples and CI installer. The optional browser checks use Selenium.
- **Apple builds** target macOS 0.8.55 (132) and iOS and watchOS 0.2.7 (20). Apple downloads are distributed separately.

## [2.50.5] - 2026-12-23

- **Mac controls how much a phone task may do**. Each shared connection gains a Mac-only `companion_permission` setting - **Auto-edit** (default, unchanged) or **Full**. Tasks and queued work started from the iPhone now run under that setting instead of a hardcoded auto-edit, so with Full both edits and shell commands run without prompts. The queue guard that previously refused any Full entry from a phone now allows it only when the Mac set that connection to Full; a phone can never raise its own permission, and phone-originated saves keep the Mac's choice. Remote Access → Project access gains a "Phone task permissions" picker, and each shared profile row shows its current level. No iOS changes required.
- **"Allow for this conversation" now lasts**. Approving with conversation scope is remembered in the database, so every later turn of that conversation starts in Full - including replies sent from the iPhone, which previously reset to Auto-edit each turn. Switching a running session to Full persists the same way; switching back to Ask/Auto-edit clears it. MCP runs still require per-action decisions, Plan/Chat modes are unchanged, and harness-denied actions stay denied.
- **macOS public beta `0.8.53 (build 130)` → `0.8.54 (build 131)`** bundles the companion-permission engine. Publication is manual.

## [2.50.4] - 2026-12-23

- **Superagent avatars sync across devices**. The chosen bot mark is now stored with the Superagent itself: the desktop service gains a validated `avatar` column (with migration for existing databases) returned in listings, macOS publishes the chosen avatar at creation and backfills choices made by earlier builds on the next refresh, and the iPhone reads the same value in the Superagents list and memory sheet. Both devices now show the same face; agents without an explicit choice keep the shared deterministic fallback.
- **iOS feature-parity audit completeness**. The parity inventory now documents the Superagents and Quorum sections (phone: browse and memory management; Mac: creation, consolidation, consultation, and review runs), restoring a passing audit.
- **macOS public beta `0.8.50 (build 127)` → `0.8.51 (build 128)`** bundles the avatar-sync engine (stamped `2.50.3`, code-identical to `2.50.4`). Publication is manual.
- **iOS/watchOS companion `0.2.4 (build 16)` → `0.2.4 (build 17)`** reads the synced avatar. Uploaded to the App Store for TestFlight verification.

## [2.50.3] - 2026-12-23

- **macOS public beta `0.8.49 (build 126)` → `0.8.50 (build 127)`** bundles Python engine `2.50.3`:
  - **Quorum visibility & control**: live progress polling in the review/workflow sheets (`quorum.status` / `quorum.workflow.status`), explicit failure reasons instead of silent failures, running workflows no longer labeled "Failed", and delete for reviews/workflows (macOS + iOS swipe-to-delete) with worktree cleanup and in-flight delete protection.
  - **Quorum marked experimental**: badge + warning banner in the hub, both run sheets, and the iOS Quorum tab.
  - **Honest CLI wrapper errors**: quota-exhausted, not-signed-in, and rate-limit CLI failures now produce actionable messages; workflow sheet lists unavailable CLIs with reasons and disables Run when none are installed.
  - **Redesigned Superagent avatars**: the 20 robot faces are now minimal brand bot marks in the Grok/OpenAI agent-glyph style - flat single-weight geometry (dots, visors, orbits, brackets, signal bars) in the SuperQode purple/pink/orange family, no cartoon faces. Deterministic ids unchanged, so existing Superagents keep their faces on macOS and iOS.
  - **Branded Superagent creation**: the create sheet gains a pulsing brand-gradient birth orb with live name/role preview, brand-tinted panel and picker rings, and a SuperQode-purple Create action (honors Reduce Motion and contrast settings).
  - **Brand mark everywhere**: SuperQode's own harnesses (Core, WorkBench, RLM, Silicon, …) wear the brand mark instead of generic glyphs in threads/harness badges, including recorded routes with empty icon keys.
  - **Top-bar visibility**: new harness + model connection pill and paired-device count (iPhone/Watch) in the toolbar.
- **iOS/watchOS companion `0.2.3 (build 15)` → `0.2.4 (build 16)`**: matching redesigned bot avatars and Quorum experimental labeling. Publication follows macOS beta verification.

## [2.50.2] - 2026-12-22

- **⚖️ Quorum Automated Workflows**. Multi-stage Plan → Build → Verify workflow engine with writer-lease single-writer safety, budget/cancel gates, operation-based build apply with per-path conflict detection, and resume of paused/failed/interrupted runs; macOS workflow sheet with run/resume/cancel and recent-workflow history.
- **Standalone SpecMem 1.0.0 Core Sync**. `superqode.memory.specmem_core` synced with standalone SpecMem 1.0.0.
- **Live Quorum Save-as-Factory** and benchmark documentation updates, including the reproducible 35-trial Terminal-Bench 2.1 harness comparison (`docs/benchmarks/terminal-bench-2026-12-22/`).
- **macOS public beta `0.8.48 (build 125)` → `0.8.49 (build 126)`** bundles Python engine `2.50.2`, including the Quorum workflow resume race fix (resume state re-read under the writer lease) and Resume for interrupted runs.

## [2.50.1] - 2026-12-20

- **🤖 Superagents & ⚖️ Quorum UX Polish**. Permanent macOS sidebar & Home shortcuts, brand gradient styling, recent linked sessions inside Superagent cards, expandable Quorum receipts, and always-discoverable iPhone/Watch Superagents & Quorum surfaces (`0.2.3` build `15`).
- **Quorum Factory Compilation & Correctness Fixes**. Fixed Quorum-generated `.superqode/factory.yaml` compilation through `compile_factory`, hardened review scoring, stale-approval invalidation, cross-repo memory boundaries, and SkillOpt evaluation safeguards.
- **Standalone SpecMem Core Parity**. Verified 100% parity with standalone `specmem` `1.0.0a3` (`scripts/sync_specmem_core.py`).
- **macOS public beta `0.8.44 (build 121)`** bundles Python engine `2.50.1`.

## [2.50.0] - 2026-12-20

- **SuperQode Quorum × Superagents (Q0-Q5)**. Implemented fail-closed multi-agent Quorum review over preauthenticated official CLIs (`agy`, `codex`, `grok`) with paid API-key environment stripping, isolated read-only reviewer snapshots, symlink-safe candidate capture, external receipts, bounded opt-in single-repair loops, frozen 5-criterion phase rubrics (`plan`, `build`, `qa`, `release`), **Save as Factory…** preset compilation, B6 actual-executed property/invariant verification evidence, verified SpecMem lesson ingestion, and Q5 Solo/Pair/Panel replay benchmark, Cohen's kappa L3 calibration, and offline GEPA instruction evaluation.
- **Local-First SpecMem & Git-Backed Superagents**. Added standalone SQLite + FTS5 + SHA-256 freshness SpecMem (`specmem_core.py`) with repository/agent scoping, provenance, transactional correction/consolidation, Forget suppression tombstones, cross-agent consults, and Agent Spaces.
- **macOS, iOS & watchOS UX Upgrades**. Added an always-visible top-level Studio switcher across Threads, Harness Studio, Factory Studio, and Local AI; redesigned Harness Studio with a **My Harnesses** switcher; widened Factory Studio navigation with sibling sub-navigation tabs; added native themes, inline CLI switching, and safe inline image artifacts; fixed CLI-only Mac project sharing, worktree inclusion, iPhone foreground chat continuity, and Watch reply confirmations; added read-only project-scoped Quorum views on iPhone and `"Quorum · Needs You"` alerts on Apple Watch.
- **Release versions**. Python/PyPI `2.50.0`, macOS public beta `0.8.43 (build 120)`, and iOS/watchOS companion `0.2.3 (build 14)`.

## [2.49.0] - 2026-12-20

- **One unified, model-aware RLM harness**. Consolidated the native RLM variants (`rlm-host`, `rlm-docker`, `rlm-monty`, `rlm-hybrid`, `rlm-hybrid-docker`, `rlm-selective`) into a single `rlm` harness across CLI, TUI, Harness Hub, macOS, and iOS. Legacy names and saved sessions remain resolvable for compatibility while no longer cluttering pickers or minting random profile YAML files. Project defaults now persist in `.superqode/rlm.yaml` with content-addressed launch snapshots outside harness discovery.
- **INTELLECT-4 RLM optimization**. Automatic adaptation on OpenRouter's `prime-intellect/intellect-4` and `prime-intellect/intellect-4:free` routes activates a persistent top-level `await` Python kernel (Host and Docker), `ipython` + event-driven `wait(timeout)`, unique-match `await edit(...)`, durable `await rlm.shell.run(...)`, recoverable `await rlm.agent.spawn(...)`, single-action-per-turn enforcement, evaluation sampling defaults (`temperature=1.0`, `top_p=0.95`), `tool_choice="none"` compaction that retains live kernel state, a family-wide 4-stream admission cap, and `:free` protection against silent paid fallback.
- **RLM paper alignment**. Large user inputs (>32,000 characters) and tool outputs (>20,000 UTF-8 bytes) stay outside the model window behind branch-scoped SQLite `obs-*` handles (`history.text(id)`, `history.read(...)`) alongside persistent Python `context`, `llm_query`, and `llm_query_batched`.
- **CLI and macOS RLM experience**. Added `--rlm-adaptation`, `--rlm-boundary`, and `--rlm-max-calls` to `sq harness run rlm`. Redesigned macOS Recursive Agents, RLM settings & budgets, and the workspace Agents Inspector with live child results, shared call meters, conversation-scoped controls, and optional A2A collapsed off by default.
- **Release workflow**. Flipped `.github/workflows/publish.yml` so PyPI and GitHub Release publication runs immediately without waiting on verification suites; opt-in post-publish tests run afterward when requested.
- **macOS public beta 0.8.42 (build 119)** is prepared for manual release with Python engine 2.49.0.

## [2.48.1] - 2026-12-19

- **HTTP MCP timeouts**. Streamable HTTP MCP connections pass `httpx2.Timeout` to the MCP SDK client. Silicon search and execute, other harness HTTP MCP servers, PiPy and CodeGem MCP, CLI, and TUI connections can reach those servers again. Stdio, SSE, and the Swift SuperQodeMCP helper were already unaffected.
- **macOS public beta 0.8.41 (build 118)** is prepared for manual release with Python engine 2.48.1.

## [2.48.0] - 2026-12-19

- **Swift MCP inspector**. The packaged Mac app uses the official Swift SDK 1.0.0 for hosted discovery, tool listing, explicit Monty queries, inspection tasks and private harness tasks on macOS 15+. The app stays at macOS 14 and keeps the JSON client for older systems. Events and interactive Apps HTML remain disabled.
- **MCP inspection tasks**. **MCP → Run inspection** starts a local task against SuperQode's public endpoint, follows progress, and can cancel or copy a report. The same check is available from `SuperQodeMCP --serve` and `--audit`.
- **Private harness tasks**. On a packaged Mac with the background engine, **MCP → Private harness tasks** copies a one-minute stdio configuration for `SuperQodeMCP --runs`. Durable task IDs reuse the desktop job record, survive helper reconnects, and keep approvals on the Mac or an authorized iPhone. Interrupted runs need a reviewed retry after an engine restart.
- **Companion progress**. The iPhone job screen, and the paired Watch when sharing is enabled, show the MCP attempt number and recorded event count. The iOS companion stays at 0.2.2 (build 13).
- **Hosted Server Card**. The local hosted MCP server publishes `/mcp/server-card`. The public Cloud Run service still needs a separate backend deploy before the live card matches discovery.
- **Compatibility harness**. Mac CI runs the Swift and Python MCP interoperability checks and packages `SuperQodeMCP` with the Swift SDK license notices.
- **macOS public beta 0.8.40 (build 117)** is prepared for manual release with Python engine 2.48.0.
- **macOS public beta 0.8.37 (build 114)** bundling Python engine 2.46.0. DwarfStar · DS4 is a first-class Local AI engine beside MLX, Ollama, and LM Studio. Existing `ds4-server` builds and configured `ds4flash.gguf` weights are detected without a new setup, stopped configurations stay selectable, and Start coding can launch and bind them. No automatic DwarfStar build or weight download.
- **macOS public beta 0.8.35 (build 112)** bundling Python engine 2.43.1. A long Grok CLI reply keeps its opening. Token fragments are folded before the 1,200-event window. The Mac says the reply was cut only when the reply text itself does not fit.
- **macOS public beta 0.8.34 (build 111)** bundling Python engine 2.43.1. Installed CLIs includes Grok CLI beside Grok (ACP). Grok CLI runs the installed `grok` CLI on the X/SuperGrok login, the same way as Codex CLI and Antigravity CLI. The iPhone lists both on the CLIs tab.
- **macOS public beta 0.8.33 (build 110)** bundling Python engine 2.43.1. Local Gemma on CodeGem can save a Google API key on the Local model screen. Image, speech, music, video, and research requests call the Gemini API CLI with that key.
- **macOS public beta 0.8.32 (build 109)** bundling Python engine 2.43.1. CodeGem calls the Gemini API CLI with an AI Studio key for images, speech, music, video, analysis, captions, decisions, and Deep Research.
- **macOS public beta 0.8.31 (build 108)** and **iOS companion 0.2.2 (build 13)**. The phone Native list shows SuperQode harnesses only, with Workbench recommended. Pairing adds new Mac projects automatically and starts them on Workbench. Installed CLIs with a subscription stay on the CLIs tab. The Mac status pill can share the open project in one click. Agent activity stays folded until opened. A run that stops without an answer shows the reason in the reply. Changing harness updates the thread. Send stays on the iPhone keyboard, and the Watch keeps Speak and Send at the top of a reply.

## [2.47.0] - 2026-12-18

- **Harness trajectories**. Optional local ATIF v2 capture, recovery and v1.8 dual export. Tool identities survive parallel execution and ACP forwarding. SuperTrace can correlate actions using opaque identifiers.
- **Programmable harnesses**. Opt-in compact catalogs and experimental Workbench background compaction, explicit RLM semantic query controls and updated macOS Monty packaging. See the [guide](https://github.com/SuperagenticAI/superqode/blob/v2.47.0/docs/advanced/atif.md).
- **macOS public beta 0.8.39 (build 116)** is prepared for manual release with Python engine 2.47.0.

## [2.46.1] - 2026-12-18

### Fixed

- Respect loaded local-model context instead of shrinking it to an approximate memory suggestion; bound local coding output and maintenance summaries.
- Allow Workbench's local model-family prompt defaults to apply while preserving explicit harness overrides.
- Propagate streamed harness failures instead of recording successful desktop runs.
- Preserve Qwen4's native Ollama thinking levels and CodeGem's smaller per-call summary limits. Fall back to JSON tools only after an explicit Ollama native parser rejection.

### Added

- macOS 0.8.38 (build 115): local output-limit picker and DS4, Gemma and Qwen4 thinking controls.
- Experimental LiteRT-LM compatible-server preset with manual setup guidance and no automatic downloads.

## [2.46.0] - 2026-12-18

### Added

- **DwarfStar (DS4) is a first-class Local AI engine.** Local Quick Start and the macOS Local AI start screen list DS4 beside MLX, Ollama, and LM Studio. Existing `ds4-server` builds and configured DeepSeek V4 Flash weights are discovered without a new setup, a configured GGUF stays selectable while the server is stopped, and Start coding can launch and bind the running model. No automatic DwarfStar build or weight download is added.
- **DeepSeek V4.1 Flash support in DS4.** DS4 accepts V4.1 model IDs and display names, advertises vision only when the loaded server reports image input, and sends native `reasoning_effort` values instead of Anthropic `budget_tokens`, including `off` and V4.1 numeric effort levels from 1 to 100. `local serve ds4`, the TUI command parser, reviewed workbench plans, and the macOS configuration screen add first-class `--vision` and `--ssd-streaming` options.

## [2.45.0] - 2026-12-18

### Added

- **`gemini-decision-2` for SystemOne (opt-in).** The Google SystemOne provider now accepts `gemini-decision-2` alongside `gemini-decision-1`, which stays the default. The new model is selectable in configuration, connection profiles and `:systemone tune`, and the official-contract, provider-API and provider-configuration suites cover it. Review its confidence calibration against labeled examples in shadow mode before enabling enforcement.
- **Gemini decision-model shadow comparison runner.** `scripts/compare_gemini_decisions.py` evaluates `gemini-decision-1` and `gemini-decision-2` side by side over labeled `factory_route` examples in shadow mode; nothing is enforced and no policy changes. It writes `report.md`, `report.json` and `evaluations.jsonl` with accuracy, coverage, abstention, Brier score, ECE, cross-model agreement and latency, and supports `--client stub` for an offline plumbing check, `--examples` for your own labels (the `:systemone tune` import format) and `--repetitions` for stability checks. A live 28-example, 2-repetition run decided every non-abstained case correctly for both models with zero errors; `gemini-decision-2` showed lower Brier (0.0028 vs 0.0047) and ECE (0.0491 vs 0.0517) and abstained on the two ambiguous local-routing rows. The bundled starter labels in `tests/fixtures/systemone/factory-route-comparison.jsonl` are a plumbing fixture: human-review labels before treating results as adoption evidence.

## [2.44.0] - 2026-12-17

### Added

- **SuperGauge levels come from the pinned checker.** `sq gauge gate`, Factory release checks and the A2A audit now run SuperGauge `conformance/check.py` from `checker-v0.4.0`, vendored byte for byte, in place of a hand-maintained copy of its rules. A placeholder or truncated signature fails L4. The contract lock records the tag and hashes the checker, its version file and a vendored conformance corpus, and `scripts/sync_supergauge_contract.py --ref <tag>` reads every file from the tag itself. L1 fails closed when `jsonschema` is missing, and a malformed record holds at the level it breaks instead of raising. Drift tests no longer depend on a local SuperGauge checkout.
- **Signed release records.** A Factory release challenge now asks the pinned P-256 signer to sign the RFC 0010 JCS bytes of the final SuperGauge record. The record keeps `decision.actor` as the emitting service (`service:superqode-gauge`), names the human approver in `decision.approver`, records `decision.signing` (`scheme: jcs`, `keyid`, human `signer`) and puts the challenge digest in `decision.approval.challenge_digest` instead of `decision.reasons`. `authorize` embeds `decision.signature` (`ecdsa-p256`) only after the pinned checker 0.4.0 verifies it. `sq factory release-record` exports it and `sq gauge gate --verify-signature KEY` checks it. Challenges issued by earlier engines, unsigned records and older sorted-keys signatures keep working. The Mac app needs no change because it signs the challenge message as given.
- **Real SuperGauge evidence from Factory verification.** Worker shells now run with push and release credentials removed (tokens, SSH agent, askpass, environment git config, publish and signing keys) on core bash, shell sessions, CodeGem and ACP spawns, while every other variable is kept. The worker sandbox also hides on-disk credential stores such as `~/.ssh` when network access is allowed, and each task workspace records the credential boundary evidence or withholds it when host credentials could remain reachable. `delivery.credential_split` is emitted from it, delivery records and attestations read it instead of an unconditional true, and missing evidence holds the verdict. Factory verification can repeat each acceptance case via `release_gauge.repeats` or `sq factory verify --repeats` (opt-in, default one attempt) and reports `reliability.pass_hat_k` only when every repeat completes, so clean repeated runs reach L3; a case that is not stable across attempts holds. The SuperGauge A2A record call reports `interop.agent_card_fresh` when the record binds the Agent Card it just fetched, computed from the fetched bytes and never by fetching a URL from the record.
- **SuperGauge `x-supergauge` handler for Open Factory Spec trees.** SuperQode vendors the `x-supergauge` schema, validator, verify stage mapping (`ofs_to_aqr`), merge guard hook and profile and measure data from SuperGauge, now pinned to tag `checker-v0.4.0` at commit `c9778d4299f231b0498217a8311988f446b81dfb`. Following SuperGauge `conformance/PINNING.md` section 6, checker pins are matched by sha256 rather than by requiring the tag commit, and the SuperGauge examples, which now carry real pins to the release commit before the tag, no longer warn `sg.checker-unpinned`. A built-in handler validates declared `x-supergauge` extensions, so they report as `handled`. SuperGauge errors invalidate the tree and SuperGauge warnings are reported as warnings. The verify stage mapping and merge guard are optional and are not run automatically.
- **Open Factory Spec 0.2.0 validation.** `python -m superqode.ofs` validates OFS 0.1 and 0.2.0 trees, selecting the pinned schemas from the declared `schemaVersion`. OFS 0.1 trees keep their previous results. Hooks are parsed, checked for repository and path rules, and resolved per worker. They are reported with a warning and block planning with `hooks_enforcement_adapter_required`, because SuperQode does not enforce OFS hook sources yet. Shared component `extends` references fail with `shared_component.unresolved` instead of being dropped. Reports list `x-` extensions, and the built-in handler validates `x-supergauge` declarations.

## [2.43.1] - 2026-12-16

### Added

- **CodeGem Gemini API CLI is API-key only.** Calls use an AI Studio key (`GEMINI_API_KEY` or the saved Google API key). Antigravity, Google One, OAuth access tokens, the CLI keychain, and `files register` are rejected. `research` stays on Deep Research. `decide` defaults to `gemini-decision-2` and `music` to `lyria-4`. `doctor --online` checks `gemini-4-hydrogen`. `help schema` and `help usage` write discovery files instead of returning them to the model.

## [2.43.0] - 2026-12-15

### Added

- **Workbench `run_code`.** Persistent `pydantic-monty` 1.7.0 Code Mode REPL with a read-only `/workspace`, `sq.*` read helpers, bounded read-only `sq.ask_subagent`, and typed `mcp.<server>.<tool>(...)`. Nested calls stay inside `AgentLoop`. Raw `mcp_*` schemas stay hidden while `run_code` is available. Disable with `SUPERQODE_WORKBENCH_CODE_MODE=0`.

### Fixed

- **Monty stdout and nested approval.** `print()` from Code Mode stays off the host stdout. A nested call that needs approval is refused inside the snippet so the REPL can finish. Reconnecting Pure Mode closes the previous Monty pool before installing the next one.

## [2.42.5] - 2026-12-15

### Fixed

- **Workbench parallel read-only tool calls.** Removed the redundant `approval_profile != "deny"` override in `src/superqode/harness/backends/runtime.py` so `workbench_template()` honours `parallel_tools: True` for read-only tool batches across `balanced`, `auto`, `none`, and `deny` approval profiles (mutating and approval-gated calls remain serialized in `AgentLoop`).

## [2.42.4] - 2026-12-15

### Fixed

- **TUI `:remote` and `:mux` command dispatch.** Fixed the `_dispatch_remote` and `_dispatch_mux` method signatures to match `COMMAND_ROUTES` (`(self, args, log, cmd, c)`), and passed the SuperQode state root directory to `DesktopService(state_root)` in `TuiRemoteController._ensure_service()` so `:remote` and `:mux` work cleanly without crashing.

## [2.42.3] - 2026-12-15

### Fixed

- **TUI welcome rerender safety.** Guarded `_rerender_welcome()` and `_start_welcome_shimmer()` against clearing `ConversationLog` after other output has been written (and skipped the entrance shimmer in headless mode), fixing the TUI release contract gate and publishing `2.42.3` to PyPI.

## [2.42.2] - 2026-12-15

### Fixed

- **Refinement skill isolation.** `superqode.codegem.api.config.skill_directories()` now returns `()` when `configured=[]` is passed explicitly, keeping frozen refinement sessions isolated from built-in API skill directories and unblocking PyPI release `2.42.2`.

## [2.42.1] - 2026-12-15

### Fixed

- **PyPI release gate & docs style.** Fixed a public documentation style check violation in `docs/integrations/codegem-gemini-api-plan.md` so the full `v2.41.0` and `v2.42.0` TUI/CLI feature set (`:voice`, `:voice box`, `:attach`, `:factory studio`, `:factory space`, Multi-Repo Agent Spaces, connected footer polish, and multimodal attachments) publishes cleanly to PyPI.

## [2.42.0] - 2026-12-14

### Added

- **Multi-Repo Agent Spaces (`spaces.*`, `:factory space`, and macOS Factory Studio Agent Spaces panel).** Group multiple local repositories into one Agent Space with per-repo harness/subscription routing, auto-detected verification commands, goal impact discovery, topological dependency waves, and isolated per-repo Git worktrees with `.env` auto-sync.

### Fixed

- **Decluttered macOS Welcome screen.** Compacted header and remote Tailscale strip, removed the Factory Play Demo card from the Welcome view, and surfaced Start building and Recent projects immediately above the fold.
- **Restored collapsible Agent activity row** below responses in macOS Agent Space (collapsed by default, expands on click).
- **Mac-side Factory replacement for iOS companion.** `factory.template.create` now backs up an existing `.superqode/factory.yaml` to `.superqode/factory.yaml.bak` by default so existing iOS builds can create starter factories on any shared project without requiring an app update.

## [2.41.0] - 2026-12-14

### Added

- **Multimodal attachments (PDF, audio, video, images, docs) across backend, macOS, iOS, and TUI.** Bounded `attachments.upload` RPC (25 MB limit, auto-ignored `.superqode/uploads/`), native iOS `.fileImporter`, macOS paperclip menu and drag-and-drop, and TUI `:attach` + terminal drag-and-drop.
- **macOS Keep-Awake & Zero-Cloud Bring-Your-Own-Tailscale Trust Banner.** Native `IOPMAssertion` Keep-Awake toggle for unattended remote execution and prominent local-only Tailscale privacy indicators.
- **1-Click Git Worktree Isolation with `.env` Auto-Sync & Inline Diff Steering.** Isolated parallel agent worktrees (`worktree.create`/`list`/`remove`) with automatic `.env`/`.env.local` sync and inline diff comments on macOS.
- **Siri & Action Button AppIntents + Zero-Infra Background Watch Notifications.** Added `CheckSuperQodeStatusIntent`, `AskSuperQodeIntent`, `StartFactoryTrialIntent`, `ReadLatestSuperQodeReplyIntent`, local `UNUserNotificationCenter` alerts, and `BGAppRefreshTask` polling for locked iPhone and Apple Watch notifications.
- **TUI macOS Voice Dictation (`:voice` + `:voice box`).** Relaxed Kitty keyboard mode and restored cursor/focus during `:voice`, plus a native macOS Cocoa dictation popup (`:voice box`) that works in every terminal.

## [2.40.0] - 2026-12-14

### Added

- **Private TUI Remote Access (`:remote`).** Start the loopback-only Tailscale Serve listener directly from the terminal with Unicode QR pairing, explicit local approval (`:remote approve` / `:remote deny`), instant revocation (`:remote revoke`), and zero cloud relays.
- **Deep Software Factory integration across macOS, iOS, and Apple Watch.** Added `factory.cancel` to stop active trials from iPhone/iPad, `factory.template.create` for 3-tap guided starter factories on iOS, `remote.factory.grant_all` for 1-click Mac enablement, and stage-by-stage Factory detail viewing on Apple Watch.
- **Animated SUPERQODE ASCII entrance shimmer** on the TUI home screen (`render_welcome`) with zero blocking startup probes.

## [2.39.0] - 2026-12-14

### Added

- **Multi-Agent TUI Multiplexer (`:mux`).** Run and supervise multiple SuperQode agent panes with a collapsible Left Attention Rail (`✋` Needs you, `⚡️` Working, `✅` Done, `⚠️` Error), side-by-side split view (`:mux split`), zoomed focus (`:mux zoom`), priority jump (`:mux next`), optional per-pane git worktree isolation (`:mux new --worktree`, `:mux diff`, `:mux cleanup`), and OSC 7501 status emission (`SUPERQODE_OSC7501`).
- **CodeGem Gemini API CLI integration (`:codegem`).** Default-on, lazily installed `gemini-api` tool integration for media creation, understanding, transcription, and persistent background research jobs inside CodeGem.
- **Isolated SDK runtime installer.** `runtimes.status`, `runtimes.install`, and `runtimes.remove` desktop RPCs manage isolated venvs under `~/.superqode/runtimes/` for Google ADK, PydanticAI, OpenAI Agents SDK, and Claude Agent SDK, automatically wired into backend discovery.
- **Sandboxed mobile workspace browsing & full Mac model catalog on iOS.** `workspaces.browse`, `workspaces.open`, and `workspaces.create` plus full provider/model exposure (including Doubleword `Amazon-FMR/Ergo`, Cerebras, Alibaba, Moonshot, Google, Anthropic, OpenAI, and Ollama).

### Changed

- **macOS 0.8.26 & iOS/watchOS 0.2.0 companion improvements.** Clean 4-way connection separation (`Installed CLIs`, `Native harnesses`, `Protocols`, `SDKs`), BYOK homepage default harness set to `workbench`, decluttered macOS toolbar with Split View (`⌘\`), Focus Mode (`⌘.`), 1-click thread handoff in `Send to…`, and Apple Watch response reading + locked-iPhone support.

### Fixed

- Fixed Moonshot `kimi-k2.7-code` temperature shaping (`temperature=1.0`) in LiteLLM gateway.
- Updated TUI and environment variable reference documentation for `:codegem`, `:mux`, `SUPERQODE_CODEGEM_API_*`, and `SUPERQODE_OSC7501`.

## [2.38.0] - 2026-12-11

### Added

- Independent SuperGauge A2A audit/exchange profile behind `--supergauge-extension`, with activation confirmation, record preservation, and checker provenance.
- Checked application profile 0.2 with fresh native result reports, explicit coverage, candidate/configuration digests, and evidence manifests.

### Changed

- Missing/stale reports and zero-execution verification fail. Successful local checks produce hold records without asserting isolated release assurance.
- Bundle stable SuperGauge checker 0.3.0 and enable the SuperGauge extension on the hosted A2A endpoint.

### Fixed

- API verification summaries and coverage counts include command-based checks, not only the live HTTP transcript.
- Duplicate evidence file digests are recorded once so generated measures stay schema-valid.
- The generated Playwright runtime fixture treats completed downloads and navigation aborts as downloads instead of failed network requests.

## [2.37.20] - 2026-12-11

### Added

- **Open Factory Spec preview.** `python -m superqode.ofs` validates and inspects OFS definitions against nine pinned upstream schemas, resolves inheritance and scoped skills, and prepares digest-bound execution plans. The supported local runtime executes nested workflows, human gates, scorers, automation intake, UTC schedules, and benchmark matrices with durable receipts. Unsupported execution capabilities fail preflight. See [the implementation guide](docs/advanced/open-factory-spec.md) for the supported profile and limits.
- **Isolated OFS execution.** Explicit live execution uses the existing coding harness in a subprocess against a private repository clone and produces a candidate patch. Existing coding engine and harness implementations are unchanged. Approval, retry, cancellation, and source integrity checks remain explicit; OFS execution does not apply or publish a candidate automatically.
- **macOS Open Factory Spec demonstration.** Factory Studio now includes an OFS page with a disposable local factory, a real native worker, a human approval gate, and definition, receipt, and candidate patch views. Demo decisions are labelled as scripted, and the selected project stays unchanged. macOS source version is prepared as 0.8.19 (build 96); its distribution is a separate release.

## [2.37.19] - 2026-12-10

### Added

- **Work origin on Factory runs.** Every new run records whether the work came from an idea, a conversation, a tracker item, a failure, or a customer ask, with an optional link and note. `sq factory trial` and `sq factory compile` take `--origin`, `--origin-locator`, and `--origin-note`; `:factory trial` takes the same flags, and `--locator` and `--note` still work. GitHub and Linear intake record a tracker origin, monitor intake records a failure, and schedules record an idea. Links must be http or https without credentials, or a plain id such as `owner/repo#12`; intake drops a link it cannot accept and keeps the kind. The inbox, run list, and Factory Studio show the origin. The first planning stage gets one labelled line with the kind and link, and the note never reaches a model.
- **`body: omit` for GitHub and Linear intake.** The source starts work from the issue title and link only. The default still appends the issue body.

### Fixed

- **Installer parity.** The packaged installer includes the same SuperTrace options and completion messages as the hosted installer.

## [2.37.18] - 2026-12-08

### Added

- **Harbor and Harness Leaderboard preview for Workbench.** `sq harness run --atif PATH` writes an ATIF-v1.8 trajectory. `SUPERQODE_OFFLINE` or `HLB_OFFLINE` removes `web_search`, `web_fetch`, `fetch`, and `download` from the tool registry so `tool_search` cannot turn them back on. The optional `bench` extra installs `atif` for that check. Harbor itself stays a separate `uv tool install "harbor==0.23.0"` because it requires a newer LiteLLM than SuperQode.
- **ACP model selection for Harbor.** `session/new` advertises a model config option, and `session/set_config_option` applies it. Harbor 0.23 asks for that option before it sends the task.
- **Meter-shaped limits.** `HLB_CONTEXT_WINDOW`, `HLB_MAX_OUTPUT_TOKENS`, and `HLB_REASONING_EFFORT` are read alongside the `SUPERQODE_*` names. A known context window clamps the reply. Usage objects that say `input_tokens` and `output_tokens` count toward tokens and cost.
- **CLI help baseline.** The release contract now expects 491 help pages, including the 11 subscription-only native CLI adapters.

### Fixed

- **Release docs cover Quorum, Verify, and Harbor settings.** `sq quorum` and `sq verify` have CLI reference pages, and the TUI routes `:quorum` and `:verify` to those commands. The installation page lists the `bench` extra. The environment reference lists `SUPERQODE_CONTEXT_WINDOW`, `SUPERQODE_MAX_OUTPUT_TOKENS`, `SUPERQODE_ENABLE_SUMMARIZATION`, and `SUPERQODE_OFFLINE`.

## [2.37.17] - 2026-12-08

Tag v2.37.17 was not uploaded. The Codex release contract failed before PyPI upload. Those notes ship in 2.37.18.

## [2.37.16] - 2026-12-08

Tag v2.37.16 was not uploaded. The developer-workflow release contract still expected 480 help pages after eleven subscription-only native CLI adapters were added. The Harbor and Harness Leaderboard notes ship in 2.37.17.

## [2.37.15] - 2026-12-07

### Added

- **SuperTrace: Open-Source, Local-First OpenTelemetry MCP Observability (`supertrace` / `sq trace`).** Vendor-neutral local tracing for any MCP server or client using standard OpenTelemetry MCP semantic conventions (`mcp.method.name`, `gen_ai.tool.name`, `mcp.protocol.version`, `mcp.session.id`, `mcp.resource.uri`, `error.type`), W3C `traceparent` propagation via `_meta`, and protocol-level failure detection even on HTTP 200 (`isError: true`, JSON-RPC error codes, timeouts, Monty sandbox denials).
- **Localhost Analytics Dashboard + OTLP/HTTP Receiver (`supertrace ui`).** Serves an offline-ready local observability UI (`http://127.0.0.1:4319`) with KPI cards, call volume/error charts, P50/P75/P95 latency by tool, failure reasons, client breakdown, time-window filters (`15m`, `1h`, `24h`, `7d`), distributed trace waterfall drawer, metadata-only OTLP JSON export, and a built-in `POST /v1/traces` OTLP receiver.
- **Zero-Code MCP Wrappers, Python SDK & Trace-Driven MCP Server.** Added `supertrace wrap -- <stdio-cmd>`, `supertrace proxy --target <url>`, `supertrace search`, `supertrace mcp-server` (exposing local traces to coding agents over MCP), and `from superqode.supertrace import wrap_mcp_server` for any Python MCP SDK v2 `MCPServer`.
- **Native macOS SuperTrace Tab (`SuperQode for macOS 0.8.15` build 92).** Promoted SuperTrace to a top-level sidebar tab right after Optimization with a pure black UI, custom SuperTrace logo, native Swift Charts, failure/client panels, and waterfall viewer, plus `--supertrace` support in `install.sh`.

## [2.37.14] - 2026-12-06

### Added

- **MCP `2026-07-28` (`mcp==2.3.0`) + ACP `1.1` (`agent-client-protocol[http]==1.1.0`) + A2A `1.0` (`a2a-sdk[fastapi,sqlite]==1.4.0`) protocol stack upgrade.** Migrated all local and hosted MCP servers (`factory_server`, `harness_server`, `jev_router_server`, `desktop_service/acp_mcp`, and `mcp/client.py`) from legacy `fastmcp` to `mcp.server.mcpserver.MCPServer` (SDK v2), and updated local ACP server/client and `ReplayReader` for `agent-client-protocol==1.1.0`.
- **Hosted read-only MCP (`mcp.superqode.dev`) & ACP (`acp.superqode.dev`) on Cloud Run.** Mounted stateless, 100% read-only MCP `2026-07-28` (`/mcp/`, `/.well-known/mcp.json`, `server.json`, public `CacheHint`, MCP App UI card `ui://superqode/overview-card`, and sandboxed `pydantic-monty` `code_mode` with 8 MB RAM / 1 s timeout / zero OS/file/network access) and read-only ACP `1.1` (`/acp`, `/.well-known/acp.json`, slash commands `/shortlist`, `/blueprint`, `/validate`, `/audit`, `/help`) alongside A2A with host-based root routing and `Cache-Control: no-store` on `POST`.
- **Sandboxed MCP Code Mode (`mcp_code_mode`) for all SuperQode harnesses.** Added shared `pydantic-monty` MCP Code Mode (`src/superqode/mcp/code_mode.py`) to `HarnessMCPRuntime` (Workbench, Core, SystemOne, etc.), `PiPyMCPTools`, and `superqode serve mcp` so harnesses can search, compose, and filter calls across connected MCP servers in one turn without bloating context.
- **Workbench default in `auto` mode over local ACP (`superqode serve acp`).** Local stdio ACP now defaults to the Workbench harness in `auto` mode (no permission prompts for safe workspace reads, edits, or non-destructive commands; only destructive shell commands or sensitive file writes trigger ACP `request_permission`). Pass `--mode ask` to prompt on all approvals.

### Security

- **A2A `1.4.0` route & executor hardening.** Filtered out `a2a-sdk`'s multi-tenant `/{tenant}` catch-all mount so unknown paths return `404`, enforced max 8 message parts, and rejected `raw`/`url` parts on stateless public endpoints without echoing user input.
- **Post-deploy smoke test.** Added `scripts/check_hosted.py` to verify `/health`, `/.well-known/*`, MCP `2026-07-28` `server/discover`, Monty `code_mode` isolation (`/etc/passwd` blocked), A2A `404` isolation, and ACP `1.1` session lifecycle across `a2a.superqode.dev`, `mcp.superqode.dev`, and `acp.superqode.dev`.

## [2.37.13] - 2026-12-06

### Added

- **Direct persistent HTTP/2 HTTPX fast path for OpenAI-compatible and Anthropic providers.** Doubleword, Amazon Bedrock API key, OpenAI, Anthropic (`/v1/messages`), OpenRouter, DeepSeek, Z.AI, Qwen/Alibaba (`qwen-intl`, `qwen-cn`, `alibaba-token-plan`), Moonshot, Meta, Together, Fireworks, Baseten, and Modal now stream directly over a persistent HTTP/2 keep-alive `httpx.AsyncClient` without importing `litellm`, cutting ~800 to 1300 ms off every cold CLI command and isolated macOS turn and eliminating repeated TLS handshakes between tool calls. Set `SUPERQODE_DISABLE_FAST_HTTP=1` to force LiteLLM.
- **Snappier macOS token streaming.** Tightened active macOS transcript polling from 100 ms to 30 ms (~33 fps) so streamed replies feel immediate.
- **Consistent `.gitignore` enforcement across harnesses.** `list_directory` (flat and recursive) and PiPy's non-git search fallback now honor `.gitignore` via `PathFilter` so ignored build artifacts and secrets are never pulled into context.
- **Dangerous-only guardrails in interactive Auto mode.** SuperQode runs in Auto/Full mode by default without prompting on normal edits, builds, or tests. Interactive sessions only prompt on genuinely dangerous or irreversible commands (`rm -rf`, `git push`, `git reset --hard`, `git clean -f`, `DROP TABLE/DATABASE`, `sudo`, `chmod 777`, `mkfs`, `dd`), and honor "Allow for this conversation" once approved. Added an Auto-mode safety disclaimer to `README.md`.

## [2.37.12] - 2026-12-05

### Added

- **Amazon Ergo (`amazon` provider) full parity.** Bedrock API-key routes (`global.amazon.ergo-1.0`, `us.amazon.ergo-1.0`, `amazon.ergo-1.0`) now honor `AWS_REGION` when building the Bedrock OpenAI-compatible URL, pass `reasoning_effort` (including `none`) through `extra_body` and PiPy, apply the 4096-token Ergo reasoning floor on capped requests and `connect byok amazon`, attach prompt-cache markers, request streaming usage, and compute catalog cost when LiteLLM's cost map has no entry.

### Changed

- **Doubleword prefetches at startup when a key is configured.** Providers without a key are still skipped, and `SUPERQODE_MODEL_PREFETCH=on-demand` still disables startup prefetch. Opening Doubleword in Connect now returns instantly from the warmed cache instead of waiting on a forced network call.

### Fixed

- **Streamed Ergo tool-call JSON stays out of the macOS conversation area.** Both the macOS transcript coalescer and the desktop conversation store now filter tool-call JSON fragments (including `path`, `file_path`, `pattern`, `query`, `old_string`, `new_string`, and `<tool_call>`/`<ctrl>` tags) after coalescing token-by-token deltas instead of only on individual tokens.
- **Tighter token & cost defaults for 1M-context models and Doubleword.**
  - Doubleword explicit prompt caching now defaults to `5m` TTL (1.25× write instead of `1h`'s 2.0× write) on the stable system prefix only, so changing user/tool turns don't pay a cache-write tax every turn. Set `SUPERQODE_DOUBLEWORD_CACHE=implicit` (1.0× write, 0.30× read) or `1h` to override.
  - Default auto-compaction on 1M-context models now triggers at 200,000 tokens instead of ~984,000 tokens (`SUPERQODE_COMPACT_AT_TOKENS` overrides or disables with `full`/`0`).
  - Default per-tool terminal output ceiling lowered from 100 KB to 32 KB.
  - Added optional session spend/token guardrails via `SUPERQODE_MAX_SESSION_TOKENS` and `SUPERQODE_MAX_SESSION_COST_USD`.

## [2.37.11] - 2026-12-05

### Fixed

- **Crowded status bars keep the selected runtime readable.** The header now shortens the optional harness/session label before it truncates the runtime name, so `codex-sdk` is not shown as `codex-sd…`.
- **Root options work after the headless prompt.** `superqode -p "task" --provider X --model Y --approval-mode auto` used to treat the prompt as a command name and fold every later option into the prompt text, so the options were ignored. SuperQode's own root options are now read in any position, in the options-first, `-p` then options, and prompt-then-options forms. Subcommands, `--help`, bare `superqode`, and anything after `--` are untouched.
- **`superqode connect byok doubleword Amazon-FMR/Ergo` no longer reports an empty response.** The connection check asked for five tokens and Ergo spent them reasoning. Doubleword requests from that check now use the same output floor as chat.

### Changed

- **`superqode providers models doubleword` matches the Mac app.** Amazon Ergo is first with its published title, the key's live models are merged in, and realtime and flex prices are shown. Without a key it prints the saved catalog with Ergo first. `--json` adds `labels`, `live`, and `prices_usd_per_million_tokens`.

## [2.37.10] - 2026-12-05

### Fixed

- **Release checks follow the auto approval default.** The TUI status bar now shows AUTO when a session has not chosen Ask or Deny. The theme and developer-journey release tests expect that label. Tag v2.37.9 was not uploaded because those tests still required ASK.

## [2.37.9] - 2026-12-05

### Fixed

- **Amazon Ergo stays visible in the Mac model picker.** models.dev’s Doubleword catalog does not list Ergo, and build 87 only added it after a Doubleword key reached the engine. The picker now titles that row Amazon Ergo (`Amazon-FMR/Ergo`) and keeps it first, including before a key is pasted. The Amazon provider titles its rows Amazon Ergo 1.0 (Global), Amazon Ergo 1.0 (US), and Amazon Ergo 1.0 instead of the raw Bedrock ids.
- **SuperQode harnesses run tools without a permission prompt.** New conversations start on Full. A one-time migration moves saved Ask and Auto-edit choices to Full; choosing Ask or Auto-edit afterward still sticks. Full covers writes, shell, and other tools, including commands that used to ask again after “Allow for this conversation.” Plan mode and a harness that turns a tool off stay closed. The TUI approval default is auto. The phone companion and reviewed handoffs use the same default.
- **Tool-call text stays in Agent Activity.** When a model echoes tool arguments, including Amazon Ergo’s `<ctrl4>` fragments, that text is not shown as the reply. The structured tool call remains in Agent Activity, and thinking notes are counted instead of listed as raw JSON.

## [2.37.8] - 2026-12-05

### Added

- **Doubleword tariffs, Ergo context, and factory async tier.** A Doubleword key loads `GET /v1/models?include=pricing` and those prices replace the handwritten catalog for cost. Amazon Ergo (`Amazon-FMR/Ergo`) keeps its published 1M context. Long prompts on a cache-enabled model get an explicit one-hour cache marker. Factory WorkOrders send `service_tier: flex` and wait at least five minutes so the one-minute start target is not cut off. Interactive chat stays on realtime. OCR and other models with no realtime tariff stay out of the chat picker. `SUPERQODE_DOUBLEWORD_TIER` overrides the tier. `superqode providers models doubleword` prints that live list.
- **Model lists load at startup, never on the hot path.** The TUI and the Mac app list every provider with a key, except Doubleword, on background threads as they open. Opening one of those providers returns the saved list immediately; the provider's own list fills in behind it. Expired lists keep answering instantly while they refresh in the background, and a failed refresh keeps the last good list. `SUPERQODE_MODEL_PREFETCH=on-demand` skips that startup fetch. Doubleword is not fetched until someone opens it. The Mac app then shows the same warmup animation used for a local model, with “Painting the latest Doubleword models,” and waits for `GET /v1/models?include=pricing` (including a custom `DOUBLEWORD_BASE_URL`) before the model list appears. A Doubleword chat request still does not wait for prices.

### Fixed

- **Doubleword reasoning effort reaches the API.** LiteLLM's `drop_params` removed `reasoning_effort` for Doubleword model ids, so `none` never turned Ergo's thinking off. It is now sent in the request body.

## [2.37.7] - 2026-12-05

### Added

- **Connect model lists follow the provider API.** The macOS model picker still starts from models.dev. When an API key is saved or typed, it also reads that provider's own `/v1/models` list and shows chat models the public catalog has not caught up with. Amazon Ergo on Doubleword appears as `Amazon-FMR/Ergo` once the Doubleword key can list it. Amazon, OpenRouter, and Hugging Face already list Ergo from models.dev. Embedding and other non-chat ids are left out, and a failed host list leaves the saved catalog in place.

## [2.37.6] - 2026-12-05

### Added

- **SuperTrace Findings and reviewed lessons.** Inspect recurring failures and stalled runs with links to their evidence. Approve guidance for compatible future WorkOrders or withdraw it from future admissions.
- **Factory milestones and team reviews.** Review linked GitHub or Linear issues, queue pinned WorkOrders, inspect verification and delivery receipts, and attribute gate decisions to assigned reviewers. Preview and publish GitHub Checks for the verified PR head and structural issue updates.
- **Matched rollout scorecards.** Compare verified deliveries, lead time, review effort, reported cost, targeted failures, and evidence coverage across baseline and candidate cohorts.
- **OTLP export for recorded harness runs.** Use `sq harness observability export RUN_ID --otlp-json` to write trace metadata to stdout.

### Fixed

- Preserve the original vendor CLI error when macOS process cleanup races with the process exiting.

## [2.37.5] - 2026-12-03

### Added

- **SuperTrace in Factory Studio and the CLI.** Inspect WorkOrder attempts and verification receipts, export OTLP traces, and draft reviewed learning cases for evaluating Factory improvements.
- **Public A2A Factory trial.** Draft seven-layer Factory blueprints for local review, validate specs, and request static SuperGauge audits of submitted evidence.
- **SuperTrace observability guide (`docs/advanced/supertrace.md`).** Documents what SuperTrace records, what an export contains, the opt-in preview, queue and send steps, the supported destinations and how to pass credentials through environment variables.
- **`--task` option on `sq factory traces rollout queue` (`src/superqode/commands/factory_supertrace.py`).** Names the task for the queued WorkOrder. `--goal` remains as a hidden alias.
- **Destination mark notice (`apps/macos/resources/SUPERTRACE-LOGOS-NOTICE.txt`).** States that destination names and logos belong to their owners, implies no affiliation, and is bundled into the macOS app.

### Changed

- **SuperTrace OTLP spans use OpenTelemetry GenAI and OpenInference attributes.** Spans use fixed operation names and report usage, cost, timing and controlled failure types. Provider, model, runtime, harness and tool labels stay in the local trace. Cancelled WorkOrders report an error even when their last attempted stage succeeded.
- **Langfuse observation types are chosen from the span kind (`src/superqode/factory/supertrace_export.py`).** Verification spans now map to the evaluator type.
- **SuperTrace text uses "task" in place of "goal" (`apps/macos/Sources/SuperQode/FactorySuperTraceView.swift`, `apps/macos/Sources/SuperQode/SuperTraceRolloutView.swift`, `docs/cli-reference/factory-commands.md`).**

### Fixed

- **SuperTrace command discovery.** Added the trace commands to terminal completion and updated the CLI command count and help digests.

## [2.37.4] - 2026-12-02

### Fixed

- **Published Factory deliveries always roll back via revert commit (`src/superqode/factory/delivery.py`).** Checked the delivery receipt's `pushed` flag before selecting `fast-rewind`, ensuring published deliveries always create a safe `git revert` commit instead of rewriting shared branch history.
- **Full Draft 2020-12 SuperGauge JSON Schema validation and static-audit scope disclosure (`src/superqode/gauge/levels.py`, `src/superqode/gauge/schema/agent-quality-record.schema.json`, `src/superqode/a2a/factory_skills.py`).** Bundled the official `checker-v0.2.0` Agent Quality Record JSON Schema, validated incoming AQR payloads against it at `L1`, hardened downstream conformance checks against non-object/non-list malformed fields (`record_id: null`, string `assurance`), and surfaced explicit static-audit scope metadata (`signatureAuthenticated: false`, `auditScope`) on A2A `supergauge-audit` responses.
- **Relative `--tasks` path resolution in `sq factory bench --project` (`src/superqode/commands/factory_workflow.py`).** Resolved relative `--tasks` file paths against the `--project` root instead of the caller's working directory.
- **Release Publish CI contract fixes.** Updated stale test expectations in `tests/test_session_switchboard.py` (which blocked `v2.37.3` PyPI publication), `tests/test_kimi_k3_routes.py`, `tests/test_progressive_discovery.py`, and `apps/ios/SuperQode/FeatureParity.json` / `apps/ios/PARITY.md`, and wired `tests/test_factory_delivery_and_inbox.py` and `tests/test_a2a_factory_skills.py` into `.github/workflows/publish.yml`.

## [2.37.3] - 2026-12-02

### Fixed

- **Safe Factory rollback and branch-targeted reverts (`src/superqode/factory/delivery.py`).** Refuses to overwrite uncommitted local changes on the checked-out branch during both direct-to-main shipping and fast-rewind rollback (using `git read-tree -m -u` instead of `git reset --hard`), and reverts advanced delivery branches inside a temporary detached worktree so the currently checked-out branch and working tree remain untouched.
- **Enforced cryptographic release authorization on signed delivery (`src/superqode/factory/delivery.py`, `src/superqode/factory/verification.py`).** Preserved `READY_TO_MERGE` signed decisions in `prepare_verified_candidate` and revalidated release signatures via `require_authorization(order)` before delivery so expired or tampered approvals are always rejected.
- **Aligned A2A SuperGauge conformance audits with official `checker-v0.2.0` (`src/superqode/a2a/factory_skills.py`, `src/superqode/gauge/levels.py`).** Delegated `supergauge-audit` directly to `superqode.gauge.levels` (`supergauge`, object `profile`, `gates`, `measures`, `task_set`, `decision.signature` algorithm prefix pattern, and RFC 0005 integrity checks) so SuperQode's own emitted L2 Factory records pass at `L2` and malformed records are rejected at `L0`.
- **Repaired `sq factory bench --execute` (`src/superqode/commands/factory_workflow.py`).** Constructed a `HarnessBenchManifest`, materialized resolved Factory harness specs, and invoked `asyncio.run(run_harness_bench(...))` cleanly.
- **Release CI & lockfile parity.** Documented all 21 new Factory CLI commands in `docs/cli-reference/factory-commands.md`, added `amazon` and `doubleword` to `docs/concepts/modes.md`, registered all 21 `:factory ...` commands in `src/superqode/command_registry.py`, rebaselined `tests/test_cli_contract.py` (454 commands), and refreshed `uv.lock`.

## [2.37.2] - 2026-12-02

### Fixed

- **macOS public beta 0.8.2 (build 79)** bundling Python engine 2.37.2.
- **Doubleword logo & Model hosts placement.** Replaced the opaque PNG with Doubleword's vector cutout SVG (`Provider-doubleword.imageset/icon.svg`) so Light and Dark Mode render crisp DW cutouts, moved **Doubleword** to the top of **Model hosts** (`ProviderCategory.MODEL_HOSTS`), and prevented `"Doubleword"` from wrapping next to the British UK flag badge.
- **Amazon Ergo Bedrock API Key guidance.** Clarified that Amazon Ergo 1.0 uses an **Amazon Bedrock API key** (`AWS_BEARER_TOKEN_BEDROCK` from AWS Console -> Amazon Bedrock -> API keys) against `https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1` with cross-region profile IDs (`global.amazon.ergo-1.0` / `us.amazon.ergo-1.0`).

## [2.37.1] - 2026-12-02

### Added

- **macOS public beta 0.8.1 (build 78)** bundling Python engine 2.37.1.
- **Software Factory & SuperGauge A2A Service (`Agent Card v1.1`).** Upgraded the public A2A server (`src/superqode/a2a/factory_skills.py`, `src/superqode/a2a/server.py`, `examples/a2a/agent-card.json`) with three stateless, zero-model-spend skills alongside `harness-shortlist`: `factory-blueprint` (designs schema-validated `.superqode/factory.yaml` workflows across all 4 archetypes), `factory-validate` (static FactorySpec schema, stage-graph, and governance audit), and `supergauge-audit` (SuperGauge `checker-v0.2.0` Agent Quality Record conformance + RFC 0005 integrity checks and unified git diff test-preservation/secret/merge-risk auditing), plus friendly capability overview replies for exploratory probes.
- **Doubleword UK provider ("His Majesty's Token Service").** Added `doubleword` (`DOUBLEWORD_API_KEY`, `https://api.doubleword.ai/v1`, OpenAI-compatible with live `/v1/models` discovery) preloaded with all 19 official models (`moonshotai/Kimi-K3.1-Pro`, `zai-org/GLM-5.3`, `zai-org/GLM-5.3-Flash`, `deepseek-ai/DeepSeek-V4.1-Flash`, `meta/muse-spark-open`, `Qwen/Qwen3.8-27B-FP8`, and more), bundled Doubleword logo, and British UK Union Jack badge in macOS Connect.
- **Amazon US Lab & Amazon Ergo 1.0.** Added first-class `amazon` under **US Labs** (`AWS_BEARER_TOKEN_BEDROCK` against `https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1`) featuring Amazon Ergo 1.0 (1M context, 128K output, 400+ tok/s on Trainium3), and added Amazon Ergo support across `amazon-bedrock`, `openrouter` (`amazon/ergo-1.0`), and `huggingface` (`Amazon-FMR/Ergo`).

## [2.37.0] - 2026-12-02

### Added

- **macOS public beta 0.8.0 (build 77)** bundling Python engine 2.37.0.
- **Interactive Visual Software Factory Builder & Repo-Baked Custom Workflows.** Teams can now build and customize their own software factories directly in macOS **Factory Studio** or via `sq factory workflow` (`show`, `archetype`, `add-stage`, `remove-stage`, `connect`, `set-gate`). Lifted the fixed 4-role stage limit to arbitrary custom roles with explicit execution modes (`read_only`, `write`, `review`, `test`), parallel branching, and one-click industry archetypes (`amp-ship-fast`, `warp-issue-to-pr`, `parallel-review-qa`, `kiro-full-loop`) saved directly to `.superqode/factory.yaml`.
- **Owner-Accountable Ship / Show / Ask Delivery & 1-Click Rollback.** Added `governance.delivery` supporting Amp-style direct-to-main (`direct_main` / **Ship**) and **Show** delivery gated by deterministic SuperGauge verification alongside credential-split GitHub PRs (`pull_request` / **Ask**) and `local_apply`, with 1-click rollback via `sq factory ship`, `sq factory pr open`, `sq factory revert`, and macOS Factory Studio.
- **SuperGauge `checker-v0.2.0` Conformance & Verification 2.0 Probes.** Upgraded Factory verification to emit schema-valid `sg/software-factory` Agent Quality Records with RFC 0005 mechanical integrity enforcement, `sha256:`-prefixed digests, `subject.factory.blueprint_digest`, `subject.authority.grant_digest`, real event-log replay counts, automatic baseline test-preservation checks (`verification.tests_preserved`), property checks (`verification.property_checks`), formal invariants (`verification.formal_invariants`), and workflow path telemetry (`workflow.path_adherence`, `workflow.rework_loops`).
- **Unified Attention Inbox across macOS, TUI & CLI.** Added a 4-bucket triage queue (`Needs Answer`, `Needs Gate`, `Needs Release`, `Learn Proposals`) with live sidebar counts in macOS Factory Studio, a full-screen Textual Factory Studio (`sq factory studio` / `:factory studio`) with live stage flowchart and keyboard triage, and `sq factory inbox`.
- **Multi-Harness & Multi-Agent Stage Adapters + Clean-Context Stage Stash.** Factory stages can now bind built-in harnesses, ACP agents (`uhp`), Claude Agent SDK, Codex CLI/SDK, Copilot SDK, OpenAI Agents, ADK, Strands, PydanticAI, DeepAgents, PiPy, or read-only RLM stages, paired with clean-context per-stage handoff artifacts (`.superqode/workorders/<id>/stash/`) and tolerant structured-output extraction.
- **Economics Control Room, Post-Ship Monitor, Guarded Learn & Multi-Repo Discovery.** Added native Swift Charts Economics dashboards (`FactoryEconomicsView`, `sq factory metrics`, `sq factory graph`, `sq factory bench`), post-ship regression checks (`sq factory monitor`) surfaced directly in the Attention Inbox with 1-click revert, proposal-only steering updates (`sq factory learn propose`), and read-only multi-repo impact discovery (`sq factory discover`).

### Changed

- **Frontier-first Factory defaults.** New Factory templates and archetypes now default to frontier models (`default_route: best`) so teams start with high-reliability planning, coding, and review out of the box.

### Fixed

- **macOS `SuperGaugeView` AQR parsing.** Fixed `SuperGaugeView` to read canonical SuperGauge `id` and `result` fields, render `decision.advisory_judges`, and recognize the `sg/software-factory` profile.
- **Structured stage handoff extraction.** Stage and review parsers now strip `<think>` blocks, handle multiline or fenced JSON, pick the final valid payload, and auto-wrap flat single-object JSON responses cleanly.

## [2.36.6] - 2026-12-01

### Added

- **macOS public beta 0.7.8 (build 76)** bundling Python engine 2.36.6.
- **End-to-end prompt cache telemetry in the macOS turn footer.** `LiteLLMGateway`, `AgentLoop`, PiPy, `HarnessKernel`, `run_stats`, and macOS `RunStats` now track reported cached input tokens (`prompt_tokens_details.cached_tokens` / `cache_read_input_tokens`) and surface cache hit percentages directly in the turn footer (e.g. `12.4k in (78% cached) / 840 out`) with exact token counts on hover.
- **One-click live Z.AI connection check in Connect -> Z.AI.** Added a zero-token `GET /models` check (`providers.check` with `live: true`) verifying the selected Z.AI region (`api.z.ai` vs `open.bigmodel.cn`), API key, and GLM-5.3 availability with actionable diagnostics, and preselected `glm-5.3` by default on Z.AI.
- **Dual-model Z.AI utility routing.** When `SUPERQODE_UTILITY_PROVIDER` is unset, `zai/glm-5.3` (and GLM-5 flagship) sessions automatically route small utility calls (grading, memory extraction, summaries) to `zai/glm-5.3-flash` on the same key and region, with transparent fallback to the primary model.
- **Z.AI Web Search controls in macOS Settings.** Added inline **Recency** (`Any time`, `Past day`, `Past week`, `Past month`, `Past year`) and **Depth** (`Detailed` / `Compact`) pickers plus the active Z.AI region indicator on the Z.AI card in **Settings -> Web Search**, backed by `SUPERQODE_ZAI_SEARCH_RECENCY` and `SUPERQODE_ZAI_SEARCH_CONTENT_SIZE`.

### Changed

- **Removed tuned model-family harness presets and Local AI setup presets.** Removed the 13 model-pinned starter templates (`gemma4-coding`, `ds4-coding`, `qwen-coding`, `qwen4-coding`, `alibaba-token-plan-coding`, `glm-coding`, `glm53-coding`, `glm52-coding`, `minimax-coding`, `kimi-coding`, `kimi-k3-coding`, and variants), the **Tuned presets** (`harness-presets`) Connect row, and the Local AI `Fast` / `Balanced` / `Capable` setup preset cards while retaining automatic per-model runtime tuning in `model_policy`.

### Fixed

- `connect.websearch.test` now forwards the selected Z.AI regional endpoint (`ZAI_API_BASE`) and Z.AI search options when testing Z.AI Web Search from macOS Settings, and excludes `SUPERQODE_ZAI_SEARCH_RECENCY` / `SUPERQODE_ZAI_SEARCH_CONTENT_SIZE` from desktop job secret redaction.

## [2.36.5] - 2026-12-01

### Added

- **macOS public beta 0.7.7 (build 75)** bundling Python engine 2.36.5. Reorganized macOS Settings into native grouped tabs (**General**, **Web Search**, **Remote & Pro**), cleaned up Web Search with a segmented default-provider picker, clear Exa / Parallel / DuckDuckGo descriptions and inline per-provider Keychain key controls (removing the unnecessary **Install Exa package** button), and a test-provider selector next to **Test search**.
- **Deepened first-party Z.AI General API support (`glm-5.3`, `glm-5.3-flash`, Web Search & Web Reader, and macOS region selector).** Added `glm-5.3-flash` / `glm-5.3-flashx` catalog entries, `glm53-coding` starter harness template and `glm53` model route, `superqode auth login zai --region intl|cn` (`api.z.ai` vs `open.bigmodel.cn`) plus a matching macOS Connect region selector with explicit protection against restricted Coding Plan endpoints, Z.AI General API Web Search (`/api/paas/v4/web_search`) and Web Reader (`/api/paas/v4/reader`) inside `web_search` / `web_fetch` and macOS Settings, GLM-5.3 forced-thinking + preserved thinking (`clear_thinking: false`), PiPy reasoning support for `zai`, and actionable Z.AI authentication/balance error diagnostics.

### Fixed

- Fixed desktop job secret redaction in `desktop_service.service` so non-secret config environment variables (`SUPERQODE_WEB_SEARCH_PROVIDER`, `SUPERQODE_UTILITY_PROVIDER`, `OLLAMA_HOST`, `SUPERQODE_LOCAL_ENDPOINT`, `SUPERQODE_LOCAL_RUNTIME`) are excluded from `SUPERQODE_DESKTOP_KEY_VARS`. Agent runs now preserve `web_search · via Parallel` / `Exa` and URLs/text instead of replacing the provider name with `[REDACTED]`, while `PARALLEL_API_KEY`, `EXA_API_KEY`, and model keys remain redacted.
- Enforced Parallel's 1,000-character API minimum for `excerpt_settings.max_chars_per_result` and `max_chars_total` in `/v1/search` and `/v1/extract` while continuing to truncate returned excerpts locally to the model's budget (e.g. 450 characters for local models).

## [2.36.4] - 2026-12-01

### Added

- **Richer Exa and Parallel web search and page extraction.** `web_search` preserves multi-passage Exa highlights and Parallel markdown excerpts (up to 1,600 chars per result for cloud models; 450 chars for local models), surfaces publication dates (`Published: YYYY-MM-DD`), and supports `queries` (multi-query for Parallel), `include_domains`, `exclude_domains`, `after_date`, `max_age_hours`, and `lite` search type (`lite` on Exa 3.0, `turbo` on Parallel).
- **`web_fetch` cloud extraction fallback.** Public URLs that return HTTP 401/403/406/429/451/503 or an empty JS-rendered HTML shell can automatically fall back to Exa `/contents` or Parallel `/v1/extract` when a key is configured, while never sending localhost, private IPs, or authenticated requests to cloud APIs.
- **Alibaba Cloud Model Studio and Token Plan support.** `superqode auth login` adds `--region` / `--endpoint` and `sk-sp-` key prefix validation, persisting regional endpoints in `~/.superqode/auth.json` for `resolve_base_url()`. Added `qwen4-coding` and `alibaba-token-plan-coding` starter templates, enabled the subscription picker for Token Plan, and added PiPy reasoning resolution for `alibaba-token-plan`, `qwen-intl`, and `qwen-cn`.
- **macOS public beta 0.7.6 (build 74)** bundling Python engine 2.36.4. Settings > Web search adds clickable **Get key** dashboard links, custom test queries with date and excerpt previews, accurate **Remove key** state, custom-harness `web_search` detection, and `web_fetch · via Exa/Parallel` tool titles, alongside updated Alibaba Model Studio / Token Plan Connect routing and guidance.

### Changed

- Exa maps `fast`/`lite` to Exa 3.0's `lite` type, forwards `objective` to `highlights.query`, keeps the optional `exa-py` SDK path with full HTTP/SDK error parity and 1.x `search_and_contents` fallback, and uses a 60s timeout for `deep`.
- Parallel clamps every `search_queries` entry to <=200 chars at word boundaries to avoid `HTTP 422` validation errors, clamps `fetch_policy.max_age_seconds >= 600`, and adds readable `HTTP 402` (credits exhausted) and `HTTP 422` diagnostics.
- Factory Studio blocks `alibaba-token-plan` with clear guidance to use metered Model Studio keys (`qwen-intl` or `qwen-cn`) for autonomous trials, while compaction remains allowed on Token Plan.

### Fixed

- DuckDuckGo HTML parsing now uses `HTMLParser` so nested `<b>` tags never drop or misalign snippets across URLs, and falls back to the Instant Answer API on HTTP 202 bot-challenge pages.
- Desktop `job_environment()` always exports `SUPERQODE_WEB_SEARCH_PROVIDER` (including `auto`) so `~/.superqode/config.json` never overrides macOS Settings; `tool_call_event_data()` honors explicit `provider` tool arguments and readiness; `superqode websearch test` reports offline errors cleanly without tracebacks.
- Fixed dated `deepseek-v4-pro-*` reasoning effort, multipart system prompt explicit cache breakpoints, Token Plan regional error guidance, and `ALIBABA_TOKEN_PLAN_API_BASE` preservation in desktop jobs.

## [2.36.3] - 2026-11-30

### Added

- **Workbench is the recommended start.** `:connect` lists Workbench first. `superqode harness list` and the TUI harness catalog mark it as the recommended start. Workbench includes web search and the full native tool set, and can use MCP tools from servers you configure. A launch that does not name a harness still starts on Core. Core and PiPy keep their current tools.
- The connect root row is named **Connect models to SuperQode harnesses**.
- **macOS public beta 0.7.5 (build 73)** bundling Python engine 2.36.3. Workbench is marked Recommended in Connect, the composer, Harness Studio, and local-model start. Stop sits beside the activity bars. The composer names a saved Exa or Parallel key when that harness will use it, without showing the key. New conversations start in Auto-edit, and a one-time update moves a stored Ask choice to Auto-edit. Agent activity shows a web search with the provider that answered.

### Changed

- In the Mac app, native `web_search` and `web_fetch` run without an extra approval prompt outside Plan mode. Plan still omits them. Shell commands still ask on Auto-edit.
- Web search tool calls stream into agent activity with the provider name.

### Fixed

- A sandbox without network access (Docker, Podman, local OS sandbox, or read-only) now keeps `web_search`, `web_fetch`, and other network tools denied. A session allow rule no longer overrides a tool the sandbox denies.

## [2.36.2] - 2026-11-30

### Added

- **Web search providers.** `web_search` now picks Exa, Parallel, or DuckDuckGo through one provider registry. Auto tries Exa, then Parallel, then DuckDuckGo, and every result says which provider answered, with a note when it fell back. Keys are your own (BYOK): environment variables, `superqode websearch key`, or macOS Keychain in the app.
  - New `superqode websearch` commands (status, use, key, test), the `:websearch` TUI command, and a web search line in `superqode doctor`.
  - macOS Settings has a Web search section with provider choice, readiness, Keychain key storage, an optional Exa package install, and a test search. Tool results show "via provider".
  - Workbench now includes `web_search` and `web_fetch`, and the harness catalog lists the same tools the runtime loads. Custom harnesses opt in by listing the tools under `agents[].tools`.
- **macOS public beta 0.7.4 (build 72)** bundling Python engine 2.36.2. Adds Web search in Settings and shows which provider answered on tool results.
- **macOS public beta 0.7.3 (build 71)** bundling Python engine 2.36.1. Same app as 0.7.2, with the Swift MLX helper and its Metal library included.
- **macOS public beta 0.7.2 (build 70)** bundling Python engine 2.36.1.
  - ACP prompt-box permissions: Ask, Auto-edit, and Full for the conversation. Full allows project edits, commands, and other agent permission requests. Destructive commands still ask. Allow for this conversation approves the current action and selects Full.
  - macOS Dictation in the prompt box, a hideable thread sidebar, and Grok usage that reads plan limits or falls back to the latest session usage.
  - ACP connect requires a successful connection check before Use this connection. The app searches the usual Grok CLI and Antigravity CLI install directories, and the Grok CLI uses the Grok mark.

### Fixed

- A follow-up in the open conversation keeps the transcript on screen.
- ACP replies keep a paragraph break around tool calls and show each file edit once as a diff.
- An ACP terminal command sent as one packed string runs as an executable plus arguments.
- The approval bar stays hidden unless the engine is connected and the latest events are loaded.

## [2.36.1] - 2026-11-29

### Added

- **macOS public beta 0.7.1 (build 69)** bundling Python engine 2.36.1.

### Fixed

- Vendor CLI managers now reject `--always-approve`, `--dangerously-skip-permissions`, and `--dangerously-bypass-approvals-and-sandbox`, including `--flag=value` forms and abbreviations of those flag names. Codex manager arguments also reject `-c` and `--config` before `--`. Arguments after `--` still belong to the wrapped command.
- `SUPERQODE_GROK_BIN` and `SUPERQODE_AGY_BIN` now resolve the Grok and Antigravity CLIs the same way `SUPERQODE_CODEX_BIN` does, including absolute paths that are not on `PATH`. An invalid explicit path no longer falls back to another binary on `PATH`.
- Background action pool messages no longer say sign-in when the busy or missing action was a vendor CLI job.
- Grok session list parsing now splits columns on two or more spaces, so timestamps that contain spaces no longer shift later fields.
- Replaced remaining user-facing em dashes in the Antigravity permissions editor, artifact summaries, and attached-image notices.

## [2.36.0] - 2026-11-29

### Added

- **Google Antigravity CLI (`agy 1.5.x`) and Antigravity ACP (`agy acp`) daily-driver parity:**
  - Separated Path A (`antigravity-cli` subscription loop via `--input-format stream-json --output-format stream-json`, `--mode`, `--add-dir`, `--sandbox`, `--remote-agent`, `--remote-control`, `--project`, `--continue`, `--conversation`, `--settings`, `--json-schema`, `--disable-slash-commands`, `--print-timeout`, mid-turn `/btw` steering, and automatic one-shot routing for CLI-local slash commands like `/help`, `/usage`, `/config`, `/permissions`, `/skills`, `/hooks`, `/credits`) from Path B (`antigravity-acp` / `gemini-cli` official ACP servers with idle-aware prompt timeouts, `additionalDirectories`, live `available_commands_update`, live v1 `session/list` fallback, and interactive `session/request_permission` cards).
  - Full `:agy` and `:gemini` TUI command trees, universal `/` forwarding & live autocomplete (keeping `:` SuperQode-local), native Antigravity permissions editor (`~/.gemini/antigravity-cli/settings.json` and `<workspace>/.agents/settings.json`), live zero-token quota pill, Antigravity Artifacts viewer (macOS Inspector tab and `:agy artifacts view`), Antigravity brain session discovery/preview in external sessions, and interactive macOS management card (Update & refresh models, Remote Control, MCP, Plugins, Conversations).
- **Codex CLI (`codex 0.172.0`) and Grok CLI (`grok 1.0.92`) daily-driver parity:**
  - Direct `superqode codex [args…]` / `sq codex [args…]` passthrough alongside `:codex native` and macOS embedded terminal auto-focus; live ChatGPT/Codex quota pill, native `~/.codex/config.toml` / `.codex/config.toml` policy editor, managed `/plan` and `/review` routing, and interactive Codex ecosystem manager (Update & refresh models, Remote Control, MCP, Plugins using `codex plugin add`, Features, Cloud, Doctor, Apply diff).
  - Full Grok 1.0.92 runtime controls (`--reasoning-effort`, all 6 `--permission-mode` values including `bypassPermissions` and `plan`, `--sandbox`, `--add-dir`, `--agent`, `--worktree`, `--disable-web-search`, `--no-memory`, `--max-turns`), native `~/.grok/config.toml` / `.grok/config.toml` permissions editor (`[ui] permission_mode`, `[models] default_reasoning_effort`, `[permission] allow/deny/ask`), live Grok status/skills pill, native Grok slash commands (`/mcps`, `/plugins`, `/always-approve`, `/auto-review`, `/dashboard`, `/settings`, bundled skills), `:grok model` routing to the active native Grok runtime, updated `grok-4.7` fallback catalog, and interactive macOS Grok manager (MCP, Plugins, Sessions, Worktrees, Memory, Inspect, Doctor, Disk usage).
  - Multimodal image attachments and model-switching session continuity across `codex-cli`, `antigravity-cli`, and `grok-cli`.
- **macOS public beta 0.7.0 (build 68)** bundling Python engine 2.36.0: wider conversation canvas (`1260` pt), smoothly collapsing prompt composer into a compact working bar while an agent is running (with one-click **Reply / /btw** expansion and **Stop**), unified live quota/status pill for Antigravity, Codex, and Grok, native **Artifacts** inspector tab, and dual-path subscription cards with native permissions editors and ecosystem managers for Antigravity, Codex, and Grok.

### Fixed

- Fixed async `get_current_model()` coroutine handling in `acp/slash.py`, `StoredSession` field construction for v1 `session/list` fallback, and ACP probe capture of asynchronous `available_commands_update`.
- Fixed macOS model switching and restoring default model to preserve the same native thread/session across Codex, Antigravity, and Grok.

## [2.35.0] - 2026-11-28

### Added

- ACP terminal controls: saved project/agent protocol policies, explicit CLI policy flags, negotiated-version and fallback status, foreground/background and child-session activity, typed configuration, session paging/resume/close, and capability-gated cancellation in both the TUI and interactive CLI.
- Terminal clients advertise `auth.terminal` and offer `:acp auth` or `/auth`, which lists sign-in methods and prints the exact terminal command for terminal methods. Session lists are readable with a next-page hint, and activity and status show when v2 replay is in progress or complete. Terminal and macOS protocol policies are stored separately and this is documented.
- Scoped HTTP MCP host tools and coordinated permission prompts for terminal clients; ACP terminal contracts now also gate publication.

### Fixed

- The saved terminal protocol policy store closes its SQLite connections.
- Never resubmit an accepted ACP v2 task after an empty OpenCode answer. Local busy guards preserve the existing connection and background work; explicit session close stops owned background work.
- Terminal v1 connections and v1 fallback retain scoped file access and explicit approval for file writes and terminal execution.

## [2.34.1] - 2026-11-28

### Added

- **ACP agent editor MCP server passthrough (`session.mcp`):** `superqode serve acp` now advertises `capabilities.session.mcp` (`stdio` and `http`) in ACP v2, validates and passes client-supplied `mcpServers` into the harness session on both `session/new` and `session/resume` without expanding `${VAR}` in literal editor credentials or persisting them to the session ledger, and clears omitted `mcpServers` on resume per the ACP v2 specification. Also passes `mcp_servers` into the harness spec on ACP v1 `session/new`.
- **ACP v2 `session/list` cursor pagination:** Added deterministic keyset cursor pagination (`updatedAt DESC, sessionId ASC`) with `nextCursor` continuation tokens, `cwd` filter binding, child-session exclusion, and `-32602` validation on invalid or mismatched cursors.

### Fixed

- Guarded ACP v2 `initialize` fallback checks in `ACPv2ClientMixin._initialize_v2` against non-object JSON-RPC responses so malformed results raise a clean `-32602` `ProtocolError` instead of an `AttributeError`.

## [2.34.0] - 2026-11-28

### Added

- **ACP v2 Preview client and dual-stack agent server (`schema-v2.0.0-beta.4`):**
  - Opt-in ACP v2 client negotiation in `ACPClient` (`SUPERQODE_ACP_PROTOCOL_VERSION=2` or per-connection `protocol_policy`), with bounded single-reconnect v1 fallback during `initialize` and strict v2 mode (`protocol_policy="v2"`).
  - Separated prompt acceptance (`submit_prompt` / `idempotencyKey`) from foreground `state_update` completion, per-session entity state reduction (whole-message replacement, chunks, explicit `null` patch clears, plans, base64 display terminals, child-session attribution), `session/resume` + `replay_complete`, typed `configOptions` (including booleans), and private SQLite submission outbox.
  - Dual-stack `superqode serve acp` (`--protocol-version auto|1|2`) serving both ACP v1 and ACP v2 over one stdio entry point, with atomic SQLite session/history/idempotency ledger, ordered held prompts, all seven baseline session methods, semantic error states, and subagent/background task handles.
  - Added `superqode acp doctor [AGENT] --live --protocol-version 2` protocol diagnostics and Desktop authenticated loopback HTTP MCP host-tool bridge (`HostMcpBridge`).
  - Added macOS protocol controls (per-agent/project **Auto · Prefer v2**, **ACP v1 · Compatibility**, and **ACP v2 · Preview (required)** picker, actual-negotiation status badge with fallback explanation, safe cross-version session handoff, and foreground/background activity controls).
- Prepared macOS source for public beta 0.6.0 (build 67), bundling Python engine 2.34.0. Signed macOS installers are distributed separately.

### Fixed

- Automatic v1 fallback now handles legacy v1 ACP agents (such as `openhands acp`) that echo `protocolVersion: 2` while returning a v1-shaped `InitializeResponse`, while strict v2 mode still rejects them.
- `superqode acp doctor --live` now reports `not negotiated` (`None`) instead of an optimistic version number when startup fails before handshake completion.
- Eliminated Factory Studio / coding tab-bar relayout churn, repeated `UserDefaults` reads in `acpPolicy`, and the root `minWidth` `AttributeGraph` cycle during macOS workspace navigation.
- Cleaned up repository root community docs (moved into `.github/` with updated relative links) and removed unused `dev-notes/` and unreferenced image assets.

## [2.33.3] - 2026-11-26

### Added

- Add Pydantic Coder as an experimental ACP agent in the CLI, TUI and macOS
  catalog. Its pinned Pydantic AI v2 SDKs install in a separate environment,
  with model selection, explicit tool approvals, MCP and resumable sessions.
  The Mac app can use its configured OpenAI, Anthropic and Google API keys.

- Disposable first-run Factory sample in CLI, TUI and macOS Welcome/Describe,
  with protected diagnostic probes and explicit model execution through trials.
- Private local draft checkpoints and shared trial summaries covering changes,
  protected verification, reported usage and remaining human release steps.

- Shared Factory getting-started checklist in `sq factory start`, `:factory start`
  and macOS Factory Studio, with explicit next actions for model setup, host
  prerequisites, protected acceptance checks and a verified first trial.
- Local and frontier model setup guidance that separates drafting from execution
  bindings and explains private-route restrictions without inference calls.
- Reviewable benchmark datasets from past runs, with pinned starting revisions,
  isolated replay, and cost or latency optimization objectives under held-out gates.
- Protected acceptance probe files for the Factory demo.
- Prepared macOS source for public beta 0.5.2 (build 59), bundling engine
  2.33.3. Signed macOS installers are distributed separately.

### Fixed

- Benchmark history withholds task text containing common credential formats or
  configured secret values, and dataset export rejects those tasks before saving.

- RLM Factory drafts preserve existing execution models, budgets, permissions,
  workflow contracts and release policy, and report ignored workflow overrides.
- Terminal Factory model setup reaches the shared model checker instead of the
  route list. Factory initialization directs users to the first-run checklist.
- First-run progress requires matching protected verification evidence and a
  current application baseline; unsaved drafts stay at review and save.
- Factory worker commands require OS isolation, with actionable sandbox setup
  guidance when the host cannot provide it.
- Equal-quality, lower-cost candidates can qualify for manual promotion when the
  configured objective is cost and the required held-out evidence is complete.

## [2.33.1] - 2026-11-25

- Fixed TUI startup crash (`ImportError: cannot import name '_cube' from 'superqode.app'`)
  by re-exporting `_cube` from `superqode.app` and importing colour helpers directly from
  `superqode.launch_splash` in `superqode.app.colormode`.

## [2.33.0] - 2026-11-25

- Added **On-Demand Software Factory with Recursive Language Models (RLM)**
  (`sq factory describe --rlm`, `:factory describe --rlm`, and **Build On-Demand
  Software Factory** in macOS Factory Studio): lazily mounts any repository as
  read-only `RLMContext` inside the sandboxed Monty REPL (with optional bounded
  recursive sub-queries), detects real stacks, regression test commands, and
  high-risk paths, and proposes a validated 7-layer `FactorySpec` plus tailored
  skills while preserving `release_authority`.
- Added the smart conditional **`triage-spec-build`** starter blueprint
  (`triage -> conditional spec human gate -> implement -> verify human gate`),
  so clear bugs take the fast path while ambiguous features pause for human
  specification approval before implementation.
- Added deterministic **5-Dimension Merge Risk Assessment** (Alignment, Impact,
  Verification, Rollback cost, Error detection) inside SuperGauge verification
  and trial inspection, reusable built-in **`merge-risk`** and
  **`ui-verification`** (Web/Playwright, macOS, CLI presets) Factory skills,
  **Visual Proof** artifact collection, and one-click PR handoff Markdown.
- Added a standalone 5-slide **Interactive Software Factory Tour** (available
  from the Welcome screen and Factory Studio header) and a collapsible
  **Next-Step Progress Strip** in the macOS app.
- Accelerated TUI startup by 14x (64x faster checkpoint loading moved off the
  UI thread) and added a zero-dependency animated spinning SuperQode launch
  splash before Textual mounts.

## [2.32.5] - 2026-11-25

- Added first-class **Google Antigravity (ACP)** subscription connection
  (`:connect antigravity-acp`) over `agy acp`, with live model discovery
  including Gemini 4 Neon and per-model reasoning effort levels.
- Added full **Alibaba Cloud Model Studio Token Plan** support across CLI, TUI
  and desktop: graduated `:connect plan-alibaba-models`, added Singapore
  (International) and Beijing (China) region selection via
  `ALIBABA_TOKEN_PLAN_API_BASE`, and enabled live `/v1/models` discovery for
  Token Plan accounts using `sk-sp-` keys.
- Polished the macOS workspace for more reading and editing space, promoted
  Alibaba Token Plan to a standalone provider and New Thread shortcut, and
  unified live status indicators, sticky permission approvals, and diff badges
  across the macOS app.

## [2.32.4] - 2026-11-24

- Antigravity CLI (`antigravity-cli`) now streams live thinking, tool and text
  deltas via `--output-format stream-json`, keeps a warm persistent multi-turn
  worker alive for fast follow-ups with prompt-cache reuse, parses modern `agy`
  model listings, and infers per-model effort tiers without spawning dozens of
  probe processes.
- CodeGem is now the default harness for Google Gemini and Gemma models across
  CLI, TUI and the macOS app (explicit harness choices remain respected).
- Optimized CodeGem and native Gemini 4 / Gemma 4 execution: enabled live
  thought streaming (`includeThoughts`), pooled HTTP/2 keep-alive clients
  (`h2>=4.1.0`), live streamed tool output, pure-Python `search` fallback when
  `rg` is absent, parallel read-only tool batches (`read`/`search`), Gemini
  4-aware compaction budgets with fast low-effort summaries, and `gemini-4-carbon`
  profile support.
- Added persisted reasoning effort controls across all interfaces: `--effort`
  and `SUPERQODE_REASONING_EFFORT` in the CLI, `:effort` in the TUI, and a
  Thinking level picker in the macOS composer.
- Disabled remote LiteLLM cost-map fetches by default to eliminate first-turn
  network stalls on Core/BYOK routes.

## [2.32.3] - 2026-11-23

- Factory workflow detection from natural-language descriptions now strips
  punctuation so prompts like `"Use Kanban, please."`, `"We do scrum."` and
  `"Build, test."` resolve cleanly to the right starter workflow.
- Protected Factory probes now support `stdout_contains` substring expectations
  alongside exact `stdout` matches, matching the Factory Studio Acceptance UI
  while rejecting empty or missing output assertions.
- Updated Factory CLI reference (`sq factory describe --apply`), macOS README
  and developer walkthrough docs to match the seven-starter and revision-cost
  behavior.

## [2.32.2] - 2026-11-23

- Factory starters now include Build test deploy, Kanban, Scrum, XP and Lean,
  alongside Fix and verify and Continuous outcomes. `sq factory workflows` and
  `:factory workflows` list each starter and its stages.
- `sq factory describe` and `:factory describe` draft starter settings from a
  description with no model. Words in the description pick the workflow, and
  `--workflow NAME` is used when they do not. A private route that rejects a
  cloud drafting model falls back to that starter. Nothing is written to
  `factory.yaml` until `describe --apply DIGEST --confirm`.
- The CLI help contract includes `sq factory workflows`. Tag v2.32.1 was not
  uploaded.

## [2.32.1] - 2026-11-23

- Factory starters now include Build test deploy, Kanban, Scrum, XP and Lean,
  alongside Fix and verify and Continuous outcomes. `sq factory workflows` and
  `:factory workflows` list each starter and its stages.
- `sq factory describe` and `:factory describe` draft starter settings from a
  description with no model. Words in the description pick the workflow, and
  `--workflow NAME` is used when they do not. A private route that rejects a
  cloud drafting model falls back to that starter. Nothing is written to
  `factory.yaml` until `describe --apply DIGEST --confirm`.

## [2.32.0] - 2026-11-22

- New Software Factory: describe how your team works and SuperQode builds a
  versioned, customer-operated factory around Warp's seven Factory Stack
  layers (factories-as-code, data and context, compute, inference,
  improvement, orchestration, access), with governance across all of them.
  It starts with the Fix and verify and Continuous outcomes templates.
- SuperGauge is the release check. Each verification produces a SuperGauge
  record bound to the factory revision and the exact candidate, with a ship,
  hold or reject verdict. Model judges can hold or reject, never approve. A
  release still needs a signed human decision.
- Acceptance checks are hidden from coding agents. Evaluator files are removed
  from worker copies, reads and edits are blocked and recorded, and the OS
  sandbox masks them when `SUPERQODE_SANDBOX` is on.
- Requirement to evidence tracing shows checks as passed, failed, blocked or
  never ran, and requirements as covered, failed, blocked or uncovered.
- Readiness runs your project's own build, start and health checks and labels
  each finding configured, execution-tested or quality-evaluated, without a
  score.
- AI-drafted verifier setups are saved only after review, explainable intake
  receipts cover GitHub, Linear, monitors and schedules, and outcome reports
  compare revisions including failed attempts and optimization cost.
- Portable export packages the factory files, snapshot and checksums so the
  factory can be taken elsewhere. Running it on another platform still needs
  an adapter.
- New CLI commands: `sq factory init --template`, `show`, `describe`,
  `sources`, `check`, `trial`, `decide` and `intake tick`. The TUI gains
  `:factory status`, `init`, `describe`, `check`, `trial`, `run`, `evidence`
  and `decide`; the previous session view is now `:factory session`.
- The Mac app adds Factory Studio with Build, Test, Improve, Export and Manage.

## [2.31.24] - 2026-11-20

- Approving a tool call now continues the turn. Before, after you allowed a
  paused tool call in Ask mode (the Mac app, `/approve` in the terminal, ACP
  editors and channels), SuperQode showed the tool's raw output as the answer
  and stopped without the model seeing it. The output now goes back to the
  model, which answers your question. This affected every model.
- The Mac app stops the working bar as soon as the answer arrives, instead of
  waiting for the engine to save the checkpoint and close its worker. A
  message sent in that moment waits for the workspace instead of being
  ignored.
- Thinking levels now reach Gemini 3 and Gemini 4 models on the Google API key
  route, so `model_policy.reasoning` in a harness file applies there. Gemini 4
  models on this route also get the 1.0 default temperature Google recommends
  and a thought signature on earlier tool calls that lack one.
- macOS 0.4.22 (build 48) bundles Python engine 2.31.24.

## [2.31.23] - 2026-11-19

- Add Gemini 4 Neon (`gemini-4-neon`) to the Google provider, CodeGem and the
  terminal model pickers. It lists after Gemini 4 Hydrogen and before Gemini 4
  Argon, with a 1,048,576 token context window, a 65,536 token output limit,
  thinking levels `low`, `medium`, `high` (default) and `xhigh`, and paid tier
  prices of $3.00 input, $0.15 cached input and $15.00 output per 1M tokens.
- The Google model list in the Mac Catalog examples menu and the terminal
  pickers now adds new Gemini chat models from the cached models.dev catalog
  after the reviewed list, so a Gemini launch shows up without a release. Up
  to four are added, newest first, when they support tool calling and were
  released no more than 60 days before the newest reviewed model or later.
  Gemini 1.x and 2.x, `-latest` aliases, retired ids and embedding, image,
  speech, live, video and research models are left out. The reviewed ids stay
  first, so the default is unchanged. With no cache the list is as before.
- `qwen4-max` and `qwen4-max-preview` use Alibaba's published 1,000,000-token
  context when the model catalog has no usable row. Compaction no longer
  starts at about 8K. Prices stay in the Model Studio console.
- The shell and the Mac Model Studio screen say that a workspace URL from the
  region you chose receives new features. The shared host remains the default.
- The macOS welcome screen asks for a project before any connection. Alibaba
  Cloud Model Studio is a short note there, under Your agent, and on
  Subscription models.
- macOS 0.4.20 (build 46) bundles Python engine 2.31.23.

## [2.31.22] - 2026-11-18

- First PyPI release with the Alibaba Model Studio and Qwen4-Max path.
  2.31.21 was tagged but not published, so its changes listed below ship in
  this release.
- Model Studio pay-as-you-go uses the OpenAI-compatible URL from the region
  the user chose. The macOS app does not select a region. `QWEN_INTL_API_BASE`
  sets that URL for the `qwen-intl` provider in the terminal.
- Document `SUPERQODE_NONINTERACTIVE` in the environment variable reference.
- Qwen Code docs name the **Use this connection** button correctly and no
  longer say the macOS picker shows context, tool and thinking metadata.
- macOS 0.4.19 (build 45) bundles Python engine 2.31.22.

## [2.31.21] - 2026-11-17

Tagged but not published to PyPI. Its changes ship in 2.31.22.

- The macOS welcome Start building card opens a project from anywhere on the
  card. Local model and API key stay separate actions. With no project open,
  the sidebar project row is the same full-width control.
- Connect Qwen4-Max on Alibaba Model Studio. International and China catalogs
  lead with `qwen4-max`, unset thinking stays at low, and a short output cap
  is raised so thinking does not erase the answer. `qwen4-max-preview` stays
  on Token Plan until 25 November 2026 and is refused on pay-as-you-go.
- Add an interactive Alibaba Token Plan connection (`alibaba-token-plan`,
  `sk-sp-` keys). Headless runs and batch jobs refuse that key. Pasting a plan
  key on International switches to Token Plan. Coding Plan remains Qwen Code
  `/auth`.
- macOS 0.4.18 (build 44) bundles Python engine 2.31.21.

## [2.31.20] - 2026-11-16

- Fall back to indentation-tolerant matching when an edit's search text differs
  from the file only in leading whitespace, so small local models can apply
  one-line fixes.
- Raise the local runtime tool check budget to 512 completion tokens, so models
  that think before calling a tool (for example Qwen3.6-35B-A3B on exo) pass.
- Fix exo model discovery and add reviewed handoffs (macOS 0.4.16). For exo
  profiles, `local.runtimes.probe` returns `exo_models` with `running`,
  `downloaded` or `downloading` status, nodes, progress, size and context read
  from exo's `GET /state` (falling back to `GET /v1/models?status=downloaded`),
  and the cluster includes per-node name, chip and memory. `models` stays
  limited to running models, and a failed `/state` no longer falls back to the
  whole exo catalogue. New `local.runtimes.exo.start` starts a downloaded model
  as a cancellable job through exo's `GET /instance/previews`,
  `POST /place_instance` and `GET /instance/await` (timeout up to 300 seconds).
  New `handoff.targets`, `handoff.preview` and `handoff.start` routes hand a
  finished coding turn from any harness to a target id such as `exo:<profile>`,
  keeping the turn's harness when it can run on a local model and using Core
  otherwise. They replace `local.runtimes.handoff.preview` and
  `local.runtimes.handoff.start`, which accepted only Apple turns. The Mac app
  adds a **Send to…** menu next to **Switch harness…** and in the run header.
- macOS 0.4.17 (build 43) bundles Python engine 2.31.20.
- Make project harnesses easy to find and switch in the Mac app (macOS 0.4.15).
  `harnesses.list` and `local.models.harnesses` rows now include `profile`,
  `source` (`project`, `user`, `built-in`, or `studio` for a saved Harness
  Studio revision), `based_on`, `based_on_name`, `apple_compatible` and `path`.
  The composer gains **Switch harness…**, the harness chooser lists **This
  project** first, the Apple card on Local AI Start offers project harnesses
  based on Silicon, and the composer chip names the active harness.
- Add Silicon options to Harness Studio (macOS 0.4.14). New `studio.silicon.options`
  and `studio.silicon.apply` desktop service routes read and edit Silicon MCP,
  Monty Code Mode, Apple Container check and `fail_on_error` settings in the draft
  YAML and return a diff for review. Saving still goes through Studio validation.
- Open ACP agent setup directly from Harness Hub and display the agent's actual
  setup status and installation errors.
- On Apple Silicon, install a verified Goose CLI release from ACP setup.
  Configure Goose and Fast Agent in the project terminal, then recheck the
  connection when setup completes.

## [2.31.19] - 2026-11-15

- Surface exo and Swift MLX on the macOS Local AI Start screen, show Silicon
  Harness by name, and show installation and download progress in the dialog.
- Align the Python MLX installer and text extra on `mlx-lm==0.32.2`. Vision
  support is available in the separate `mlx-vlm` extra.
- Bundle Monty 1.x in the Mac app for opt-in Silicon Code Mode. Standalone
  installations use the optional `monty` extra.
- Identify Astral's python-build-standalone as the source of macOS managed ACP
  Python installations.
- Label the source of the Apple model's context limit, and show exo's
  advertised models if cluster status is temporarily unavailable.
- macOS 0.4.12 (build 38) bundles Python engine 2.31.19.

## [2.31.18] - 2026-11-15

### Added

- Swift MLX streams cached Qwen3 text models on Apple Silicon with macOS 27 or later. Use it for chat, Silicon Harness coding, or local model comparisons.
- Silicon Harness uses Apple Foundation Models for scoped repository edits and configured checks. Local AI can start a managed MLX server and hand off completed Apple turns to a configured exo runtime.
- Silicon verification can run selected Linux checks in Apple Container on Apple Silicon with macOS 26 or later. Each check uses a cached image pinned by digest and a disposable copy of the files listed in its HarnessSpec. The optional Monty runtime supports scoped Python and permission-checked tool calls.
- The macOS app installs its own Node.js or Python for supported bundled ACP agents. Agent packages are isolated per project, and users can select a supported runtime version in agent setup. A failed reinstall keeps the previous working installation.

### Fixed

- Cline setup installs the official `cline` npm package and checks its ACP entry point.
- Silicon reports a failed run when a configured check fails and `fail_on_error` is enabled.
- macOS 0.4.11 (build 37) bundles Python engine 2.31.18.

## [2.31.17] - 2026-11-14

### Added

- SystemOne supports Google Gemini Decision and OpenAI Decisions alongside TypeSafe Jev. Choose the decision provider separately from the coding model in the CLI, TUI, and Mac app.

### Fixed

- Mac Agent activity shows SystemOne tool decisions as they stream. The setup screen shows provider logos and available models, and saving decision keys to Keychain is opt-in.
- The TUI command list and dispatcher expose SystemOne decision evaluation, provider listing, and the decision routing server.
- SystemOne provider links and environment variables are covered in the reference, and the connection menu fits narrow terminals.
- macOS 0.4.10 (build 36) bundles Python engine 2.31.17.

## [2.31.16] - 2026-11-14

### Added

- SystemOne decision engines for Google Gemini Decision 1 and OpenAI Decisions with GPT-6 Luna, alongside existing TypeSafe Jev support. CLI, terminal UI and macOS offer separate decision-provider/model selection and retain independent coding-model settings.
- Provider-aware tool routing, discovery, context pruning, rubric grading and GEPA Tune. Native setup includes provider documentation, explicit connectivity checks, session-only or Keychain keys, and project-scoped harness profiles. Routing launchers retain decision settings without credentials.
- Shadow defaults for new Google/OpenAI policies, explicit reviewed enforcement, strict native response translation, bounded evaluation deadlines and conservative handling of refusals, safety blocks and invalid responses. Existing Jev commands and custom SystemOne-compatible endpoints remain available.

- Opt-in private decision API records across CLI, TUI and macOS, including outcomes, retries, timeouts, cancellations and safe usage telemetry. Checked-in cloud validation includes per-case results and simulated API-call metadata.

### Changed

- macOS 0.4.9 (build 35) bundles Python engine 2.31.16. SystemOne setup uses provider and model buttons, Keychain saving is opt-in, and connection cards wrap their text.
- Unavailable subscription model options are labeled Coming soon.

### Fixed

- SystemOne tool decisions reach streaming clients. Mac Agent activity shows the tool, provider, model, HTTP result, and recommendation for each recorded check.
- Decision API setup now checks all three question types with synthetic input. Official documentation examples have independent contract tests. All providers bound response reads and reject malformed JSON; retry waits honor server instructions, and key, quota and model-access errors include setup guidance. macOS decision setup shows provider marks.
- Decision recording preserves typed answer identifiers and token counters for replay while redacting credentials. Failed records cannot replay as successful decisions. App-managed decision credentials are removed from model-spawned shell environments.

## [2.31.15] - 2026-11-13

### Changed

- macOS 0.4.8 (build 34) bundles Python engine 2.31.15.
- The Mac conversation leaves more room for messages with a compact composer and collapsible agent activity.
- The Mac API-key picker labels its shortlist Selected providers and lists Ollama Cloud under All providers and in search.
- Connection setup across the CLI, TUI and Mac explains which integrations reuse existing CLI credentials, require sign-in or terminal setup, or use an API key.
- This Python release also ships the local model quick-start improvements listed under 2.31.14.

### Fixed

- Amp's ACP check distinguishes adapter readiness from verified account and model access. Headless CLI requests that need interactive ACP setup point to the corresponding TUI command.

## [2.31.14] - 2026-11-13

### Changed

- macOS 0.4.7 (build 33) bundles Python engine 2.31.14.
- The Mac Local AI screen has a simple Start tab: Apple's on-device model first, then Ollama and LM Studio with one-tap Install, Get Ollama or Start, your Mac's chip, memory and a comfortable model size, and one model list with Fits, Tight and Too large ratings. A compact harness menu (Core is recommended) sits next to Start coding, and returning users get a one-tap Continue.
- Runtimes and performance, the model library, comparisons, model routes, harness compatibility and Apple model settings moved to a separate Advanced tab.
- The welcome screen, the Local model tile, the Connect sheet and the harness-first path open the same Start view and keep the existing warm-up animation.
- `local.models.quickstart.catalog` reports a `capacity` summary and one `starter` model; `local.models.harnesses` marks Core as `recommended` and lists it first.

## [2.31.13] - 2026-11-13

### Changed

- macOS 0.4.6 (build 32) bundles Python engine 2.31.13.
- The Mac API-key screen searches providers and models, shows provider logos, and keeps the model and key on one page.

### Fixed

- Opening a provider or closing Connect finishes the click before the sheet changes, so the spinning wait cursor does not stay up.

## [2.31.12] - 2026-11-13

### Added

- macOS Bring your own key lists Google, Anthropic, OpenAI, xAI (Grok), and Meta beside the Chinese providers and aggregators.
- Harness Hub has a Protocols button for ACP, A2A, and Unified Harness Protocol connections.

### Changed

- macOS 0.4.5 (build 31) bundles Python engine 2.31.12.
- The agent activity log stays open while an agent is working.

### Fixed

- Apple on-device Check availability reports a result. Use for chat and Use for development stay available while Ollama or LM Studio is running, and choosing the Apple on-device harness selects the system model.
- fast-agent setup can install the current release from the app with the included uv and Python. A connection check no longer resolves that package while the network is disabled.

## [2.31.10] - 2026-11-13

### Added

- macOS API-key setup can open Alibaba Model Studio Token Plan and Coding Plan configuration. Qwen Code `/auth` selects the plan, region, and key. Core and other SuperQode harnesses continue to use regional metered API keys.

### Changed

- macOS 0.4.4 (build 30) bundles Python engine 2.31.10. Model Studio setup displays advertised context and output limits, tool support, unknown pricing, and models that require thinking.
- Antigravity Managed Agent appears in the API-key harness catalog and Harness Hub, separate from subscription sign-in.

### Fixed

- Local AI keeps unsaved Quick Start, installed-model and runtime-profile settings in memory when navigating away, without keeping hidden forms in the layout or saving unsaved keys to disk.
- macOS reuses catalog menus instead of rebuilding large menus during navigation. The native smoke check verifies unsaved runtime endpoints across navigation while retaining the existing responsiveness limits.
- Model Studio thinking controls recognize DeepSeek V4 Pro and V4.1 Flash 1017 aliases. DeepSeek V4 Pro sends high effort for low or medium and max for xhigh. Workspace model discovery reports available capabilities and limits without inventing missing metadata.
- A Local AI profile save keeps the profile id and Keychain account it started with if navigation replaces the page before the save finishes.
- Harness Hub lists `superqode -p --connect antigravity-managed` for Google's hosted agent. That route is a runtime connection, not a HarnessSpec.

## [2.31.9] - 2026-11-12

### Added

- Alibaba Cloud Model Studio workspace discovery in the CLI and terminal UI. SuperQode labels example models as unverified when it cannot load the workspace catalog.
- macOS 0.4.3 (build 29) adds a Model Studio workspace URL field and a model picker that can load the catalog before you save a key.
- Browse installed Codex, Grok, and Antigravity commands in the macOS app, or access their native commands and help from the terminal UI.
- Configure Google's hosted Antigravity Managed Agent with a Gemini API key.

### Changed

- macOS Local AI Quick Start shows Apple Foundation Models, runtime choices, and performance information together.

### Fixed

- Metered Model Studio routes translate thinking settings for the supported Qwen, GLM, and DeepSeek models and capture token usage from streamed responses.

## [2.31.8] - 2026-11-12

### Fixed

- macOS 0.4.2 (build 28) closes Apple Foundation Models helpers before the desktop worker exits and uses the current generation options initializer on newer Apple SDKs.
- Antigravity model pickers on macOS and in the terminal accept model IDs with display names from current CLI releases.
- macOS Codex controls load local plugin marketplaces and give slower Apps catalog pages time to return, including when advancing to the next page.

## [2.31.7] - 2026-11-12

### Added

- macOS 0.4.1 (build 27): Apple Foundation Models provide on-device chat, structured output and permission-controlled file tools on supported Macs with Apple Intelligence enabled.
- macOS agent controls show installed Codex and Antigravity models and settings, run supported read-only CLI commands and open the vendor CLI in a project terminal.
- Local runtime profiles, hardware-aware setup presets and isolated model and harness comparisons share the desktop engine's execution and context limits.
- macOS 0.4.0 (build 26): Local AI connects in three steps. Choose a harness, choose an installed Ollama or LM Studio model, then Start coding. Download stays separate. Optional harnesses, including DeepSeek, install into Application Support and are checked on the coding job's Python path. The home screen does not ask for Python, uv, or a terminal command. The selected local model is warmed before the first prompt. Replies stay visible, including a DeepSeek reply that arrives as one message. Ollama thinking stays off unless a reasoning effort is set. Context and server settings stay on Context and server…, not on the required connect steps. Send stays available after Start coding, including while a local server job is running. Sidebar threads can be deleted.
- macOS: Recursive agents is a main left-rail tab, not an item inside Advanced. Command-K finds it as Recursive agents. It stays off the new-thread grid, Local AI, and Getting started. Three cards explain host Python, Docker, and read-only Monty. Choosing one opens the existing model step. Docker is disabled when the daemon is down. Install Monty uses the app installer and does not add a Local AI row. Allow other agents… opens the existing routing form and leaves agent-to-agent off until a peer is saved. An Agents inspector on an RLM or DeepSeek thread shows the boundary, the current limits, and recorded child agents. Follow-up, steer, cancel, goal, and autonomous gates queue only while a host or Docker worker is already running. Monty refuses them. The page does not start a worker, serve A2A, or import the DeepSeek plugin market.

### Fixed

- macOS asks before a slash command replaces an unsent draft, and Codex model inventories advance to the next page.
- CodeGem, Gemini and MLX handle streaming completion and output limits more consistently. Local context probes avoid serial delays.

## [2.31.6] - 2026-11-10

### Added

- macOS 0.3.9 (build 25): the new-thread connection grid fits small screens, and the composer collapses to a slim Not connected bar until a connection is chosen.
- A curated local starter registry with explicit catalog-verified status, official Ollama and LM Studio tags, memory thresholds and opt-in Mac evaluation evidence. Your Mac suggestions prefer fitting tested entries only for the same engine, memory tier and sufficient tested context, with the existing verified fallback otherwise. All shipped entries remain catalog-verified.
- Advanced CLI `superqode local eval` and `local promote`: five fixed coding/tool tasks, real fixture edits and test execution after explicit consent, bounded turns/retries, local JSON evidence and explicit scoped promotion. No model was run on the build box. [Mac commands and limitations](docs/local/model-evaluation.md).
- Native small-local-model lean prompts and compact core schemas, schema-checked argument repair, explicit text-call recovery and at most two corrective retries per user run. Local-only counters are visible in doctor JSON and the context status tool. External harnesses retain their own behavior.

- macOS Advanced: Harnesses on local models, separate from newcomer Local AI. Pick SuperQode Core, a reviewed OpenCode version 1 ACP build or a reviewed Goose version 1 ACP build and an already loaded Ollama or LM Studio model. Review per-launch settings and send your first message to start a thread.
- Local harness catalog, preflight, launch and status RPCs with project-scoped profiles, fixed loopback endpoints, shared context/output budgets, conservative loaded-window fit checks and per-worker credential isolation. Continuations revalidate the same immutable configuration.
- The Advanced local harness catalog now shows only documented local integrations with a wired adapter: SuperQode Core, stable OpenCode 1.19.5+ within major 1 and stable Goose 1.58.0+ within major 1. Unwired integrations and unverified versions are hidden across the RPC catalog, saved profiles and Swift picker. Missing binaries retain an installation link.
- An official-source [local harness support audit](docs/integrations/local-harness-support.md), with machine-readable evidence, covers all bundled ACP descriptors, native runtimes and built-in/optional harnesses. Documented support alone does not create a runnable adapter.

- macOS 0.3.8 (build 24): a newcomer Local AI screen from Local model and Models, with Ollama and LM Studio detection, reviewed runtime installation, server controls and model downloads with progress. Other runtimes remain under Advanced.
- Your Mac panel, approximate Fits/Tight/Too large working-set guidance, refreshed starter suggestions and an amber responsible-use notice with a Learn more sheet.
- A shared local context, output and KV cache contract with conservative hardware limits, LM Studio v1 loaded-context parsing, tool-schema-aware request estimates and complete-old-turn trimming before send. Oversized current prompts get actionable errors.

- macOS: new threads offer connection tiles for an existing agent, a SuperQode harness, a local model, an API key, ACP, protocols, a custom harness and SystemOne. All connections remains one click away.
- macOS: Send to Thread previews editable, bounded conversation context for another thread or a new thread. Choose the whole conversation or a starting turn and optionally include safe changed-file names. Existing draft text and the destination agent session are preserved. Nothing is sent automatically. Open it from thread actions or with Command-Shift-T.

### Fixed

- Goose local launches now use its documented native Ollama or LM Studio provider. Ollama receives the contract's input limit as num_ctx; LM Studio uses its own chat-completions provider. Provider selection, token limits and private config agree without generic OpenAI-model-name routing.

- Model-family defaults no longer silently raise the selected Ollama context. App-started Ollama uses quantized KV cache and Flash Attention; adopted servers keep their settings.
- Reviewed LM Studio Stop uses its CLI instead of requiring an owned PID. Unload frees model memory without deleting downloaded files.
- macOS bundling refreshes engine distribution metadata from the packaged source version so an older base runtime cannot advertise a stale engine version.

- macOS: getting-started and connection-health links open All connections instead of jumping straight to subscriptions.

### Notes

- The newcomer Local AI layout, connection-grid Local model and guided setup are unchanged; only the starter catalog reads scoped local evaluation evidence. No global harness config files are edited. Configuration/preflight is not a model quality or tool-calling guarantee; external tools and extensions can still access the network.
- Included in macOS 0.3.9 (build 25) with engine 2.31.6; no installer, signing or notarization was produced here.

## [2.31.5] - 2026-11-09

### Added

- Desktop engine Git actions for the macOS app: status, drafted commit
  messages, commit, push, branch creation and pull requests through the
  user's own Git and GitHub CLI setup, with plain error messages.
- Per-turn changed files with line counts, run timing (`started_at`,
  `finished_at`) and reported usage in job details and conversation history.

### Fixed

- Commit paths are validated against the project root (no absolute paths,
  `..`, `.` or symlinks leading outside), `.superqode/` project state is never
  listed or staged, and projects below the repository top level use
  project-relative paths.
- Git actions hold the project writer lease, so they cannot overlap an agent
  run in the same project.
- Token usage reported by ACP agents (usage updates and result stats) is kept
  with the run without double counting.
- Agent clients no longer fall back to the home folder as their working
  directory, which could trigger macOS privacy prompts.
- Cancelling a run whose process group already exited no longer fails on macOS.

## [2.31.4] - 2026-11-05

### Added

- Independent input-fixture copies and fresh harness state for evaluation tasks
  and optimization candidates, with isolation evidence and repository graders.
- Reviewed repository verifier commands, file assertions and protected test paths;
  native suite contents are pinned at submission before execution.
- Local Quick Start model-size suggestions, context and tool-call probes, expanded
  local model search and regional provider setup guidance.

### Fixed

- macOS navigation preserves composer and file editors, applies pane changes
  together and keeps covered review/transcript panes mounted when returning from Files.
- Response formatting and review preparation run away from the UI thread;
  unchanged state avoids redraws and recovery writes coalesce in the background.
- Closed engine pipes report a recoverable error instead of terminating the app.
- Harness badges consistently identify routes; new conversations remain explicitly
  disconnected until a connection is chosen.

## [2.31.3] - 2026-11-04

### Added

- Project-scoped Local Quick Start in the Mac app, with reviewed runtime setup,
  model downloads and bounded Core read-tool verification. Setup progress can be
  reopened, and failed steps require an explicit retry.
- Clear local CLI, SDK and installer prerequisites for supported agent connections,
  with installation rechecks and sign-in recovery guidance.

### Fixed

- Forced vendor sign-in waits for successful CLI completion instead of accepting
  an existing or partially written credential file. EOF no longer starves process
  completion, and cancellation stops the sign-in process.
- Failed, cancelled, incomplete and schema-invalid harness executions cannot pass
  an evaluation or local coding check merely by producing matching output.
- Local model inventory skips linked directories and external file targets;
  GGUF memory estimates recognise underscore-separated size and quantization names.
- Welcome does not inventory model caches or probe a remembered account. Blank
  conversations require an explicit connection; opening the local model picker
  discovers installed models on demand.
- Native workspace recovery uses login-session file protection so saved drafts
  remain readable after atomic writes on macOS, with private file permissions.

Ships alongside macOS **0.3.4 / build 20**, Public Beta. Super Agent and Pro remain
previews. Optional runtimes and model weights require their own setup.

## [2.31.2] - 2026-11-03

### Added

- Reviewed DS4 setup in the native Local AI workbench: select an existing
  executable and downloaded GGUF, configure context and disk-KV directory/limit,
  then explicitly start a loopback server. Reviewed settings are remembered.
- DS4 model selection and endpoint binding for supported native harnesses,
  readiness checks, recorded operation output and guarded app-owned Stop.
- Custom DS4 executable support in the shared server manager and discovery of
  GGUF weights in the conventional DS4 checkout. Default CLI/TUI behavior stays
  unchanged. Contradictory DeepSeek model aliases are excluded from selection.

### Changed

- Agent Activity starts collapsed to leave space for the conversation. Animated
  Working text and the moving progress bar remain visible while a run is active.
- Harness Hub cards and details use available bundled vendor logos, including
  Codex, Claude, Factory Droid and OpenCode.

Ships alongside macOS **0.3.3 / build 19**, Public Beta. DS4 and weights are
installed separately; opening or reviewing setup does not build, download or
start inference. Server setup/lifecycle tests do not certify DeepSeek coding
quality. Super Agent remains a preview, and Monty is not bundled.

## [2.31.1] - 2026-11-02

### Added

- Desktop Code, Plan and Chat controls, with per-task Ask, Auto-edit and Full
  permissions on runtimes that enforce them. Unsupported controls are rejected
  before execution. Full resets to Ask for the next new conversation.
- Reviewed draft isolation in a Git worktree, preserving source-only context
  files and unrelated drafts while transferring the prompt and staged images.
- Super Agent preview proposals bound to the selected provider and model,
  disabled saved revisions, explicit enablement and repository navigation pins.
- Native file mentions, image paste and drops, and a compact Git change summary.

Ships alongside macOS **0.3.1 / build 17**, Public Beta. Super Agent uses builtin
tools with recursion off. Its optional Monty check prints a template; Monty is
not bundled, and no live Monty execution is claimed for the macOS release.

## [2.31.0] - 2026-11-02

### Added

- Native Harness Studio for importing/editing HarnessSpecs, saving immutable
  revisions and running bounded read/edit checks before selecting a revision.
- Thread search, pinning, archives, reviewed text sharing, worktree forks,
  cross-project agent activity and explicitly connected external Codex history.
- Searchable ACP agent catalog with guided setup, diagnostics, authentication
  and interrupted-task recovery, plus opt-in background engine execution.
- Local-model discovery, reviewed GGUF/MLX downloads, isolated MLX setup,
  server controls, shared Hub cache configuration and compatibility checks.
- Strands harness support across ACP, CLI, TUI and the native app, with a
  separately installed runtime and governed tool approval bridge.

### Fixed

- Keep normal launch on Welcome until the user explicitly opens a project,
  and show command/file targets in live activity across supported runtimes.
- Update the CLI help and harness catalog contracts for the Strands commands,
  and seed native smoke fixtures using the packaged Python engine.
- Refresh compatible MCP authorization and JOSE dependencies, and patch file
  locking and tracing dependencies in the bundled Mac runtime.
- Pin compatible, patched client and locking versions in the isolated Strands
  setup without changing its tool approval boundary.

Ships alongside macOS **0.3.0 / build 16**, Public Beta. Harness Studio checks
use a restricted read/edit profile; external history imports reviewed text,
not live sessions. Background execution is opt-in and cannot survive engine or
Mac loss. Pro remains an illustrative preview, not a commercial verifier.

## [2.30.0] - 2026-10-28

### Added

- Harness engineering workflows for suite diagnostics, held-in/held-out evaluation,
  multiple candidate comparisons and project experiment history.
- Guided native decision tuning with saved experiments, labels and rationales,
  uncertainty selection, random audit samples and sealed-test evidence.
- Credential-free setup checks and offline synthetic tuning practice so developers
  can explore the workflow before configuring a model or paying for execution.

### Fixed

- Reject candidate adoption based on incomplete, ungraded, smoke-only,
  contradictory or regressed held-out evidence. Accepted experiment candidates
  do not automatically overwrite or activate a project harness.
- Drain desktop background writers before database shutdown, reject new work
  while closing, and improve ACP, Codex and terminal subprocess cleanup.
- Update compatible Authlib, certificate trust, DNS and filesystem dependencies.

This is the Python publication of the harness changes prepared under 2.26.0,
alongside the macOS 0.2.0/build 14 Public Beta. See the
[macOS beta notes](apps/macos/BETA-NOTES.md) for supported behavior and limitations.

## [2.26.0] - 2026-10-27

### Added

- Credential-free first evaluation setup checks and offline synthetic tuning
  practice, with explicit separation from measured quality and live adoption.
- Native harness suite diagnostics, evaluation split selection, multiple candidate
  comparison, project experiment history and direct advanced workflow access.

- A native decision tuning screen using shared sealed-round services, with
  project-owned saved experiments, uncertainty/audit selection, labels/rationales
  and verified candidate decisions.

### Fixed

- Close the desktop database after background writers and cancellation helpers
  have drained; reject new work during shutdown and make repeated close safe.
- Refresh Authlib, certificate trust, DNS and filesystem dependency security floors
  for both Python installs and the bundled Mac runtime.
- Reap ACP and Codex subprocesses and close input streams before loop shutdown;
  reject worker exits without valid terminal results.
- Patch Authlib to 1.9.1 in the hash-verified bundled Mac runtime overlays.
- Reject Omni candidate adoption when held-out evidence is incomplete, ungraded,
  smoke-only, contradictory or regressed, even if aggregate scores claim success.

## [2.25.0] - 2026-10-27

### Added

- Native per-conversation drafts, navigation history, transcript reading positions
  and local recovery for unsaved file edits, with explicit conflict handling.
- A scoped native Review workspace for turn checkpoints, uncommitted changes and
  branch comparisons, with revision-bound line feedback, saved notes and guarded
  whole-file staging that preserves unrelated index entries and local edits.
- Automated FTPS publication of signed, notarized Mac installers, versioned
  archives and permanent latest downloads, with remote and public hash checks.
  Credentials are loaded outside the repository or from environment variables.

- A native evaluation and held-out optimizer comparison inspector with candidate
  selection, task search, regression/improvement/incomplete-evidence filters,
  grading reasons, and reported cost/time differences. Saved and imported result
  reviews flag smoke-only checks, inconsistent grading and incomplete coverage.

- A native Mac command palette on Command-K for searching actions, recent runs
  and recent projects. Native menu actions share the palette's command definitions,
  shortcuts and availability checks. Unavailable actions explain their prerequisites.

### Fixed

- Native follow-up and compaction runs retain stable conversation identity,
  including historical runs outside the recent activity list.
- Native Review hunk scroll anchors are distinct from line identifiers, keeping
  changed lines visible when navigating a diff.

- Native Mac packaging omits Tcl/Tk extension-development archives and linker
  configuration scripts, and seals embedded frameworks before their Python
  runtime container. Runtime libraries, resources and license notices are retained.

- The native Mac app drains paginated activity for completed runs and for runs
  finishing with unread events, including cancellation while output is draining.
  Failed activity loads can resume from the last cursor with Retry. Follow scrolling
  keeps working after the rolling activity buffer fills, and the conversation
  indicates when export contains older events.

## [2.24.0] - 2026-10-18

This release adds experimental Harness2 task refinement with CLI and TUI
workflows for CodeGem, local Gemma, and Gemini.

### Added

- Experimental native Harness2 task refinement over CodeGem, with sequential and
  parallel schedules, bounded prose candidates, isolated source copies, saved
  evidence, cancellation/resume, public checks, and explicit patch application.
- A Harness Hub refinement panel for planning, progress, saved-result inspection,
  resume, and application, with a guide and local Gemma configuration example.

### Fixed

- CodeGem now includes the configured agent system prompt and supports explicit
  tool-free sessions for refinement editors.
- Candidate audits reject empty held-out evidence, incomplete outcomes, and
  unmatched candidates. Promotion resolves portable scorecard paths and rejects
  non-finite scores.
- Refinement `apply` no longer overwrites or, on rollback, deletes Git-ignored
  files: candidate changes follow the source's ignore rules, and apply refuses
  symlinked destinations and new files that already exist in the source.
- Refinement snapshots exclude more credential files, including SSH keys,
  `*.p12`/`*.pfx`, `.netrc`, `.npmrc`, `.pypirc`, `.git-credentials`,
  `*.tfstate*`, `credentials*.json`, `service-account*.json`,
  `.docker/config.json`, and `.kube/`, `.gnupg/`, and `.aws/` directories.

## [2.23.1] - 2026-10-18

This patch release fixes `harness init --template codegem` and adds a CodeGem recommended models guide.

### Added

- A CodeGem recommended models guide (`docs/advanced/codegem-models.md`) that
  helps you choose a Gemini or Gemma model and gives a starting configuration
  for each.

### Fixed

- `superqode harness init --template` now accepts every registered template,
  including `codegem`. The choices were a hardcoded list that had fallen behind
  the template registry; they are now derived from it.

## [2.23.0] - 2026-10-18

This release adds Gemini streaming, Gemma route fixes, vLLM support, Gemma on the Gemini API, and pricing and catalog updates.

### Added

- Stream CodeGem Gemini replies with `streamGenerateContent` (server-sent
  events), on by default and controlled by the `stream` setting. Text appears
  live while the stored model turn keeps every part and thought signature as
  received. Retries apply only before the first chunk, dropped streams resume
  from the last long decode checkpoint, and continuation hops stream too.
  Gemini 4 uses Google's 64K streaming output default.
- Run CodeGem with Gemma 4 on the Gemini API (`gemma-4-31b-it`,
  `gemma-4-26b-a4b-it`, google provider), with Google's documented `minimal`
  and `high` thinking levels.
- Run CodeGem local Gemma on vLLM, with the vLLM Gemma 4 recipe documented.
  With vLLM and llama.cpp, CodeGem reads the server's real context size.
- Add `gemini-3.1-flash-lite` and `gemini-3.1-pro-preview-customtools` to the
  Google catalog.

### Changed

- Default change: Gemma 4 thinking is now off by default on local routes
  (Ollama, vLLM and llama.cpp). Turn it on with the reasoning setting.
- Default change: CodeGem Gemini replies now stream by default. Set `stream`
  to false to restore single-response requests.
- Local Gemma tool calls carry IDs and tool results are paired by
  `tool_call_id` and ordered to match the calls. Arguments are objects on
  Ollama and JSON strings on Chat Completions, as the OpenAI spec requires.
- Gemma 4 tool-returned images stay inside the tool message instead of a
  synthetic user turn.
- Gemma thinking is sent the same way on Ollama and Chat Completions routes
  and defaults to off, matching the Gemma 4 template and Ollama. Thinking from
  earlier user turns is no longer resent.
- Gemma 3 system prompts are folded into the first user turn.
- Gemma sampling uses Ollama's official defaults (temperature 1.0, top_p 0.95,
  top_k 64) only when none is set; Gemma 3 previously used temperature 0.2.

### Fixed

- Gemini cost estimates charge cached tokens at Google's published cache rates,
  apply the Gemini 3.1 Pro long-context tier, and follow scheduled price
  changes for Argon, Gemini 3.8 Flash and Gemini 3.6 Flash.
- Correct the Gemini 3.6 Flash price to $0.75 input and $3.75 output per 1M tokens.

### Security

- Require `claude-agent-sdk>=0.2.121` to pick up the fix for
  GHSA-h4mw-j7qp-8mwm.

## [2.22.0] - 2026-10-17

This release makes CodeGem more reliable with Gemini and adds support for Gemini 4 Argon.

### Fixed

- Retry CodeGem Gemini requests on HTTP 429 and 5xx and on transient
  network errors, with bounded exponential backoff and jitter. Google's
  `RetryInfo` delay and `Retry-After` are honoured. Attempts are configurable
  with `max_attempts`, `retry_initial_delay` and `retry_max_delay`, logged per
  attempt, and included in the final error message.
- Stop forcing a high thinking level on Gemini 3 models. CodeGem now leaves
  Google's per-model default in place, accepts `low`, `medium` and `high` for
  Gemini 4 Argon through the normal reasoning setting, and rejects levels a
  model does not document, such as `minimal` on Argon, with the supported list.
  An explicit `thinking_config` still wins.
- Prepare CodeGem for Gemini 4 Argon: a 20 minute default timeout, the
  documented `medium` thinking level, and long decode within the 32,768 token
  non-streaming request cap. `CONTINUATION` hops are joined
  into one signed model turn, and a `MAX_TOKENS` reply with a continuation
  token resumes with a higher limit up to `max_output_tokens_ceiling`.
- Handle Gemini finish reasons explicitly. A malformed function call or an
  empty candidate is retried once. Safety, recitation, blocklist and blocked
  prompts report a readable reason. Unknown response parts are skipped instead
  of ending the turn, and are replayed exactly with their thought signatures.
- Stop sending `temperature`, `top_p`, `top_k` and `candidate_count` to
  Gemini 4 Argon, which Google documents as ignoring sampling parameters. A
  configured value is dropped with a one-time warning. Local Gemma keeps its
  sampling settings.
- Never send `thinkingBudget` to Gemini 4, or together with `thinkingLevel` to
  any model. A raw `thinking_config` with both keeps the level and warns.
- Make the Windows MCP panel test poll for the detail text instead of
  asserting after a single pause.
- Make the Windows theme install test poll the worker instead of cancelling it
  on timeout, so it runs on Windows again rather than being skipped.

### Changed

- Retire the deprecated `gemini-3.7-flash` and `gemini-3.5-flash` from the
  Google catalog and pickers. Saved configs naming them are mapped to
  `gemini-3.8-flash` and `gemini-3.6-flash` with a notice.

## [2.21.1] - 2026-10-15

Publishes the file protection, task verification, route review, and terminal
improvements described under 2.21.0. Version 2.21.0 was tagged but was not
published to PyPI; install 2.21.1 to receive these improvements.

## [2.21.0] - 2026-10-14

This release improves file conflict handling, task verification, route switching,
and stopping commands in the terminal.

### Added

- Editable first-task prompts for exploring a project or fixing a small bug.
- A route review before switching an active connection to different execution
  controls or transcript replay. Cancel keeps the current connection.
- A task-review status showing when recorded checks match the final Git-visible
  workspace snapshot, with explicit limits for ignored files and external state.
- Benchmark dry runs to check setup before starting agents, and optional saved
  attempt workspaces for inspecting successful, failed, or timed-out changes.

### Fixed

- Require a read before replacing existing files with Core, PiPy, and CodeGem
  full-file write tools. Reject intervening content changes even when file
  modification times are unchanged.
- Preserve permission bits during supported atomic file replacements and avoid
  overwriting a file that appeared during creation.
- Stop ordinary descendant processes on POSIX when PiPy or CodeGem commands are
  cancelled or time out, including when output and process lifetimes differ.
- Keep test exit codes and workspace evidence available in PiPy task reviews.
- Preserve reported token and cost fields in headless JSON without treating
  missing costs or incomplete usage as verified totals.
- Avoid a local embedding progress-lock failure when the terminal captures stderr.

### Changed

- Clarify approval ownership, filesystem access, resume behavior, and recovery
  limits for each execution route.
- Correct catalog lifecycle labels and remove misleading default verification dates.

## [2.20.0] - 2026-10-13

This CodeGem release brings together the Gemini and Gemma coding harness
introduced in 2.19.0 with terminal integration, Gemini 4 Argon support, and
local Gemma improvements.

### Added

- CodeGem, a native Python harness dedicated to Gemini and Gemma coding, with
  six bounded tools: read, write, edit, search, Python, and Bash.
- Gemini-native conversation handling, resumable sessions, and Gemma tool-call
  capability detection with a validated JSON fallback.
- CodeGem in the terminal connection menu alongside Core, RLM, PiPy, Workbench
  and SystemOne, with focused Gemini and local Gemma model choices.
- Gemini 4 Argon in the Google model catalog and terminal model lists.
- Optional local EmbeddingGemma semantic code search, plus reproducible setup,
  cross-runtime validation, and benchmark guides for Ollama, LM Studio, and
  llama.cpp.
- Installed `superqode-codegem-index` and `superqode-codegem-download` commands
  for local retrieval and verified model downloads without a source checkout.
- CodeGem quick starts, model/runtime configuration guidance, transparent
  evaluation notes, and catalog metadata for first-time users.
- Multi-file coding validation with API compatibility and input validation checks.

### Changed

- Use the cross-platform Ollama `gemma4:12b` model in the CodeGem example;
  Apple Silicon users can select the MLX-specific tag when it is available.

### Fixed

- Cancel CodeGem requests using the active terminal session ID.
- Preserve tool-result IDs when compatible servers receive results in a different order.
- Route terminal image attachments to CodeGem's Gemini and Ollama providers.
- Keep local context, output and compaction budgets bounded for imported Gemma models.
- Run local EmbeddingGemma inference outside the terminal event loop.
- Support semantic search scoped to one file and ignore stale or replaced source paths.
- Recognize the native RLM Python tools and Monty boundary in harness diagnostics.
- Include Gemini thinking tokens in estimated API costs rather than displaying zero.
- Preserve source-view scroll position across file reloads, theme refreshes,
  and workspace resize events.

## [2.19.0] - 2026-10-13

### Added

- CodeGem, a native Python harness dedicated to Gemini and Gemma coding, with
  six bounded tools, Gemini-native conversation handling, and Gemma tool-call
  capability detection plus a validated JSON fallback.
- Optional local EmbeddingGemma semantic code search and reproducible setup,
  cross-runtime validation, and benchmark guides for Ollama, LM Studio, and
  llama.cpp.
- Installed `superqode-codegem-index` and `superqode-codegem-download` commands
  for local retrieval and verified model downloads without a source checkout.
- CodeGem quick starts, model/runtime configuration guidance, transparent
  evaluation notes, and catalog metadata for first-time users.

### Changed

- Use the cross-platform Ollama `gemma4:12b` model in the CodeGem example;
  Apple Silicon users can select the MLX-specific tag when it is available.

### Fixed

- Preserve source-view scroll position across file reloads, theme refreshes,
  and workspace resize events.

## [2.18.0] - 2026-10-12

### Added

- Read-only file and diff browsing in the main workspace, with a persistent
  file navigator, labeled sidebar sections, four pinned previews, per-file
  reading positions, and optional source/conversation split on wide terminals.
- Contents and Changes controls with explicit working-tree, staged and latest
  task baselines, plus file search, go-to-line, section paging, copy and reload.
  Narrow terminals use a temporary full-width navigator. Vim motions scroll
  the visible reader when Vim mode is enabled.
- Black sidebar surfaces in dark themes and bold language icons/badges in file,
  search, context and change lists, without requiring a patched terminal font.
- A persistent Sidebar toggle in the header, also available with `Ctrl+B`.
- Keep the composer visible when files open. A labeled Show / Hide prompt
  button at the top of the file viewer and `F4` shortcut toggle it alongside
  an open file, preserving the draft and reading position.
- A wider sidebar resize target with a visible grip and Narrow / Widen buttons
  for adjusting its width without dragging. Resize colors follow the theme.

### Fixed

- Keep approval requests, agent questions, and connection setup visible when
  returning from file review, while preserving the task draft.
- Keep sidebar selection, source syntax, code backgrounds and line numbers
  aligned with the active theme, including live theme changes. Recognize more
  source filenames instead of falling back to plain text.
- Parse Git status without dropping filename characters or misclassifying
  unstaged files. Preserve spaces, Unicode and renamed paths; preview untracked
  text files and select the correct change row with mouse or keyboard.
- Ignore stale file/diff loads after another selection or return to Chat.
  Preserve task drafts and transcript reading positions while browsing.
- Bound source loading and preview caches, and defer hidden harness discovery.
  Keep the sidebar opt-in and the existing connection workflow.

## [2.17.1] - 2026-10-12

### Added

- In Vim mode, compose the current draft with `Ctrl+E` or `:edit external` in
  your configured editor, retaining Markdown and returning to Insert mode for
  review before sending. Respect external-editor shortcut overrides.

### Fixed

- Preserve task drafts, cursor positions and selections across Vim commands
  and transcript searches, including Escape, connection setup and disabling
  Vim. Save the task rather than the temporary command line for draft recovery.
- Make Vim pane return (`l` or `Ctrl+W l`) work from the sidebar, keep editable
  search fields on their own typing keys, and honor `Ctrl+F` paging in Normal
  mode. Vim-off navigation, shortcut configuration, approvals and the
  `:connect` workflow retain their existing behavior.
- Interpret `/help` and other command-like text as transcript searches when
  explicitly entered in Vim Search mode.

## [2.17.0] - 2026-10-12

### Added

- Show an explicit Vim input state in the header: OFF, NORMAL, INSERT,
  COMMAND or SEARCH. Keep the state visible alongside task and approval modes
  in narrow terminals and connected sessions.

### Fixed

- Let real terminal Enter and control keys reach their normal handlers in Vim
  Normal mode, restoring keyboard selection in `:connect` without changing
  the connection workflow. Route Vim navigation and numeric choices to the
  visible picker, and keep setup text prompts editable.
- Accept zero in buffered numeric choices so rows such as 10 can be selected
  with the keyboard, with Vim enabled or disabled.
- Keep sidebar visibility under user control. Connection updates and session
  or harness status pages no longer open the sidebar or switch its active tab.
- Use readable theme colours for sidebar filenames, file icons, folder names,
  preview labels, search results and Git changes. Repaint retained sidebar
  panels and code previews when themes change while preserving focus,
  selected files, the current view and prompt drafts.

## [2.16.0] - 2026-10-12

### Fixed

- Keep keyboard and mouse selection on the visible TUI page after Back, Help
  and picker transitions. Discard buffered numbers from a previous mouse-selected
  page without removing prompt drafts.
- Ignore catalogue loads and delayed provider refreshes after their page is
  closed or replaced, including later visits to the same catalogue.
- Cancel pending first-task guide returns when connection setup is abandoned,
  while retaining the guide's return after successful setup.
- Retain keyboard focus inside an active interactive model picker, and remove
  the previous picker when another page replaces it.
- Stop and reap shell command trees on timeout or cancellation so child
  commands cannot keep running or hold Windows working directories open.

## [2.15.1] - 2026-10-12

### Added

- Python and uv compatibility checks across supported Python 3.12 to 3.13,
  operating systems and current allowed dependencies, with advisory probes
  for newer interpreters.

### Fixed

- Replace generic TUI command descriptions with actionable help shared by
  `:help`, autocomplete and the command palette. Keep command-root searches
  separate from commands that merely share a prefix.
- Return to the guided first task after connection, login and model selection
  finish, preserving the task and workspace draft. Cancelling the connection
  browser clears the pending return; running still requires validation,
  attached project context and an explicit Run action.
- Use a published, pinned setup-uv action in Python compatibility checks and
  exercise installer contracts in that workflow. Keep installation examples
  and recovery instructions on the supported Python 3.13 interpreter.
- Keep the headless output regression tests compatible with both older and
  current Click releases, including independent stdout and stderr capture.
- Select Python 3.13 in the installer, use monotonic timing without requiring
  an active event loop, and close agent configuration file handles promptly.
- Exit and clean up the TUI when terminal input closes, including piped input
  and detached POSIX terminals, instead of retaining an invisible session.
- Bound the live transcript to 3,000 rendered lines while retaining recorded
  messages for copy and export, and adjust reading anchors when lines roll off.
- Make local-model and DS4 warmup opt-in and preserve Ollama's server keep-alive
  policy unless a caller or environment setting explicitly overrides it.
- Reduce concurrent dependency builds, downloads and unpacking for contributor
  environments on laptops and smaller machines.
- Keep Windows task undo, redo and storage-failure rollback consistent with
  native file permissions. Poll idle Windows stdin pipes without blocking,
  and retain code-search content when only Git's POSIX grep is installed.

## [2.15.0] - 2026-10-11

### Added

- Appearance controls for a blinking or steady prompt cursor and terminal
  mouse reporting, with live preview and saved preferences.
- Reusable JSON appearance exports with a bundled schema, and theme exports
  in native SuperQode or Pi format.
- Optional Vim panel navigation with j/k, gg/G and Ctrl+U/Ctrl+D page keys,
  including searchable lists, dropdowns and read-only previews. Editable
  fields keep ordinary typing; declared panel actions support key overrides.
- Connection capability inspection through `:connect capabilities`, showing
  which controls are native, negotiated or owned by the connected agent.
- An MCP connection panel (`:mcp panel`) with server status, tool inventory
  and retry controls.

### Changed

- Make the existing guided first task prominent on the welcome screen, with
  clearer first-use copy and connection setup steps.
- Include theme export and Vim panel regressions in the automated terminal
  and cross-platform connection checks.

### Fixed

- Preserve existing configuration when saving Vim preferences encounters
  invalid JSON, an oversized document or a write failure. Merge valid settings
  atomically and show a session-only warning when persistence fails.
- Require a JSON boolean for saved Vim preferences so string values such as
  `"false"` do not unexpectedly enable Vim mode.
- Highlight the first hotkey result on opening the panel, retain drafts when
  closing panels and keep workspace decisions isolated from panel typing.
- Keep theme and appearance exports bounded, validated and safe from
  accidental overwrites, including Pi-format colour conversion.
- Expose theme export and compatibility consistently in CLI help, TUI help,
  completion and the command palette.
- Initialize MCP status and controls when the panel opens, and apply Vim
  preview jumps immediately so delayed refreshes cannot reorder navigation.

## [2.14.0] - 2026-10-11

### Added

- Ordered JSONL headless lifecycle events, machine-readable setup errors,
  project-scoped `--continue`, private redacted debug logs and terminal diagnostics.
- Searchable `:hotkeys` with scoped overrides for declared app, composer and
  modal actions. Remove the ambiguous application Ctrl+D log shortcut.
- Trusted Markdown project commands with literal arguments and permission
  scopes that can only narrow native harness tool access.

### Changed

- Share command metadata between dispatch, completion, help and the palette;
  remove shadowed routes and make `:help <command>` searchable by command root.
- Resolve native model defaults from configured credentials and installed
  local models, and make doctor report the same selection and setup state.
- Load command implementations lazily for fast version/help output and remove
  the fixed half-second TUI launch delay.
- Make `:compact` summarize immediately with optional instructions while
  retaining the full transcript and resuming from saved compacted context.

### Fixed

- Replace destructive Git-based checkpoints and the incomplete redo path with
  durable guarded task snapshots. Preserve earlier edits, index state and
  commit history; refuse to overwrite newer file edits.
- Persist file-by-file review undo alongside whole-task recovery, and roll
  restoration back when checkpoint storage fails.
- Preserve the launch profile and billing choice when continuing native
  Codex sessions; distinguish vendor identity from runnable harness names.
- Use native Codex branching for headless forks and retain the source session.
  Restore the saved runtime when general project or environment defaults change.
- Persist final replies in non-streaming native sessions so continued tasks
  and forks retain the complete conversation.
- Apply explicit headless approval choices through supported permission
  adapters, reject unenforceable modes, and report approval blocks clearly.
- Support debug logging on Windows with Python 3.12 as well as 3.13.
- Save an original-history recovery branch before a successful rewind.
- Keep the transcript and draft intact when rewinding stored session history
  fails, and report the error without a success notification.
- Use `:approval ask|auto|deny` for tool approval policy, with consistent help,
  completion and command-palette entries. Show the current policy in the header
  separately from Chat, Build or Plan mode.

## [2.13.0] - 2026-10-10

### Added

- Central appearance settings (`:settings` or `:appearance`) for themes,
  automatic light/dark pairs, compact spacing, reduced animation and simple
  terminal status icons.
- Live theme preview across the actual workspace with reversible Escape and a
  compact F4 view; Light/Dark filters, favorites, recent choices, next and
  previous theme cycling, and undo to the previous theme.
- A visual theme customizer with live readability checks and private native
  JSON save/export.
- Four bundled light palettes (Paper Light, Solar Dawn, Nordic Snow, Sakura
  Light), giving 87 distinct theme choices with the offline catalog.
- `:trial`, a guided first task connecting harness discovery, setup
  diagnostics, project context, normal prompt execution and result review.
- `:feedback`, developer-reviewed local feedback bundles with bounded
  diagnostic metadata, error summaries and credential/path redaction. Bundles
  stay on your machine; nothing is uploaded.
- Follow terminal light/dark changes live through DEC mode 2031 colour scheme
  reports, and query the terminal background through tmux passthrough as well
  as directly.
- Warnings in the importer, CLI import and customizer when readability
  correction changes a colour.
- Letter-key alternatives in the gallery (e, w, f) and appearance screens (w)
  for terminals that intercept F3, F4 or Ctrl+S.

### Changed

- New users without a saved theme follow the terminal (`auto`), using the
  reported background (OSC 11) and COLORFGBG by the xterm 16-colour
  convention; saved choices are unchanged and dark terminals still get the
  SuperQode palette.
- Query terminal colours on scheme change, or every 30 seconds when the
  terminal does not report changes, instead of every 3 seconds; check the
  active theme file once per second without resolving paths on every check.
- Dependency security updates across the lock file, including PyJWT, nltk,
  GitPython, mlflow, anyio, cryptography, urllib3, litellm, mcp, pillow and
  pyasn1.

### Fixed

- Honour NO_COLOR and TERM=dumb in the TUI as well as the launch banner, and
  use 256-colour or 16-colour output when the terminal does not report
  truecolor.
- Resolve inline y/n/a approval keys before composer text insertion.
- Keep workspace approval, plan and navigation keys from acting behind modal
  editors and theme previews.
- Follow the terminal (`auto`) when saved theme preferences cannot be read,
  instead of failing on unreadable or deeply nested config.
- Windows path handling for long trial-context ids and file names Windows
  cannot create.
- Hold a DEC 2031 colour scheme report split across reads instead of leaking
  it as keystrokes, and turn mode 2031 off on every exit path.
- Wait for restored session state on startup instead of a fixed delay.
- Keep catalog themes visible while previewing without installing them, and
  record catalog light/dark appearance correctly.
- Return private copies of cached catalog themes so edits cannot alter the
  cache.
- Expand quoted file references so attachments with spaces and special
  characters resolve to the intended project file.
- Keep result and Activity text readable on light and dark palettes.
- Fall back to an exclusive file create when hard links are unsupported, so
  no-overwrite exports work on FAT and network filesystems.

## [2.12.0] - 2026-10-10

### Added

- Show the current theme in the header. Click the theme label to open the
  searchable gallery; automatic selections also show an Auto indicator.
- Confirm theme changes with a visible connection-style notification near
  the prompt, preserving the draft and recording the result in Activity.

### Fixed

- Keep the welcome headline, repository name, logo, header controls and
  prompt labels readable across dark and light themes.
- Use theme colors for success, warning and error notifications, and retain
  full prompt contrast while the agent is working.
- Keep Connect, Harness Hub and Exit accessible in narrow terminals by
  placing theme and session details on a second header row when needed.
- Respect sidebar navigation when a deferred startup callback requests
  composer focus.

### Changed

- Use SuperQode as the default theme when no saved selection exists, while
  continuing to restore valid saved themes on startup.

## [2.11.0] - 2026-10-10

### Added

- Searchable theme gallery with 83 palette choices, live code/tool/diff previews,
  an import dialog and the complete offline collection of 71 Awesome Pi themes.
  Install individual palettes or the whole collection from the TUI or CLI.
- Native and Pi JSON theme import, validation and export; light/dark appearance
  pairs, terminal-aware system/auto modes, temporary startup overrides and live
  reload of custom palettes. Bundle the upstream palette licenses and schema.
- Developer trial guidance and regression coverage for installation, connection
  discovery, keyboard navigation, draft recovery and theme workflows.

### Fixed

- Repaint retained transcripts, syntax highlighting, exports and open previews
  when changing themes. Validate text contrast across hover/active surfaces,
  including middle-gray terminal backgrounds.
- Keep edited catalog palettes selectable and retain description-only changes.
  Explicitly saving a project-file palette installs a user copy so it survives
  restart; symlinked palettes retain hot reload after atomic replacement.
- Handle malformed, deeply nested, oversized and overlong-integer JSON without
  crashing theme import or preferences. Installed theme names take precedence
  over same-named project files; explicit paths still select files.
- Decode delayed and interrupted terminal color reports without leaking RGB
  fragments into the composer or swallowing typed keys, navigation and paste.
- Focus the composer immediately at startup and prevent hidden sidebar views
  from taking focus. Preserve prompts when connection setup is needed and keep
  drafts when cancelling questions, approvals or active work.
- Discard pending transcript follow-scrolls and feedback reveals after the user locks the reading
  position, including the Windows theme-switch ordering found by release CI.
- Ignore late file-completion results after the composer is removed during
  teardown, preserving the normal completion worker error reporting.
- Make Ctrl+C interrupt active work and use a two-press idle exit; improve
  command search ranking, narrow-terminal Harness Hub controls and scrolling.

### Changed

- Require Textual 8.2.8 or newer to match the TUI APIs used by the application.
- Add theme and developer-journey regressions to CI and the release gate.
- Put installation and connection first in Quick Start and document supported
  theme workflows and the remaining live-provider and terminal trial scope.

## [2.10.1] - 2026-10-09

### Fixed

- Selecting an approval mode clears an earlier blanket runtime Allow all grant,
  so returning to ASK displays received Codex approval requests again. Codex
  status reports the host mode, blanket grant, exact-scope consents and CLI
  version. Document request-dependent approval choices and demo limitations.

## [2.10.0] - 2026-10-09

### Fixed

- Codex CLI and SDK share valid approval decisions, user questions and MCP
  elicitation handling. Both apply policy preflight and pin the human reviewer,
  including per-app overrides. Commandless network approvals display structured
  destinations; unsupported strict host policies block tasks up front.
- Session consent binds every action argument and the current policy. Persistent
  Codex rule changes require a second confirmation. Dynamic tool calls use the
  host executor and invocation-scoped receipts.
- Correct per-app reviewer override serialization; exclude changing approval
  timestamps from exact-scope consent. SDK request exceptions cancel or return
  JSON-RPC errors without stopping the SDK reader.
- History falls back to thread reads when paging is advertised but unimplemented.
  Fresh detached reviews create a separate thread and preserve unsaved originals.
- Optional mention catalogs are cached and lookup errors preserve the prompt.
  Read-only SDK inventories remain available under strict host network policy.
- Document the local server environment variable and check reference coverage
  in main CI and the publish gate.
- Session approval consent ignores changes to Codex's explanation while
  retaining the action scope. Descendant listings require installed-schema
  support, and history on a fresh thread displays a clean empty-state message.

### Added

- Installed CLI schema discovery gates experimental controls. Native dynamic
  tools expose project memory, WorkOrder inspection and governed host MCP tools.
- Named permission profiles, granular/untrusted policies, MCP OAuth and forms,
  typed skill/app mentions, earlier tool history and separate read-only reviews.
- Native run state, hook events, typed errors and context-window reporting.
- Mediated permission preset, schema-checked next-turn options, native session
  and fork identities, and account rate-limit pools. Reviewer status remains
  unconfirmed until a thread reports it.
- Explicit loopback Codex app-server attachment with version checks and detach
  behavior that preserves the user's listener.
- Daily pinned/latest Codex compatibility CI and expanded live protocol release
  gates with isolated storage and no model inference.

## [2.9.10] - 2026-10-08

### Fixed

- Selecting or resuming Codex bypasses the host harness without replacing the
  saved SuperQode selection with `core`. Returning to the builtin runtime
  restores that selection; Codex remains the displayed execution owner.
- Per-turn Codex stats and completion summaries retain cached and reasoning
  token counts without adding these subsets to the total again.
- Read-only Codex controls avoid initializing busy-state UI watchers. The
  slash-runtime picker regression tests now also gate publication.

## [2.9.1] - 2026-10-08

### Fixed

- Codex thread start/resume/fork send the CLI's hyphenated sandbox modes;
  turn overrides retain the separate tagged policy format. Tools-off requests
  select read-only even when another sandbox was previously chosen.
- Native Codex sessions retain their actual thread ID, billing route and Codex
  home in the project session index. Sessions remain listable and resumable
  after reconnect without an API key or a silent replacement thread.
- Codex approvals receive the project permission manager and file-change paths.
  Every reported path is checked; missing paths decline. Host restrictions that
  the native protocol cannot guarantee stop execution before task creation.
  Status and documentation identify Codex as policy owner and describe the
  approval forwarding boundary.
- Codex turn usage counts model/tool iterations from cumulative totals. Missing
  usage stays unknown and subscription turns do not estimate API charges.
- Omnigent imports map `codex-native` to `codex-cli`. Updated picker expectations,
  defensive sidebar state handling and file shortcut hints match the TUI.
- Image symlink loops retain their validation error on Python 3.13 as well as
  earlier Python versions.
- The supervision strip reuses an existing WorkOrder database in read-only mode
  without initializing its schema or changing its permissions on each poll.

### Changed

- Publication now requires pinned Codex 0.160.0 sandbox schema and live protocol
  checks, plus native runtime/session/policy, TUI and Herdr regression contracts.
  Protocol checks use isolated storage without credentials or model inference.

## [2.9.0] - 2026-10-08

### Added

- Shared `:codex help` and completion catalog, with native ChatGPT browser/device
  sign-in, fresh chats, unarchive, Plan mode, approval policy, usage, Codex-owned
  skills/MCP/plugins/apps/hooks/features/config inspection, CLI doctor diagnostics,
  descendant agents, background terminals and cancellation controls.
- Full Codex 0.160.0 CLI and slash-command coverage audit documenting supported,
  partial and deferred integrations.

### Fixed

- Selecting Codex CLI or SDK clears an active repository harness override;
  startup ignores saved project defaults for direct Codex routes. Harness status
  and the sidebar report Codex instead of a nearby `harness.yaml`.
- Codex session listings show full IDs and pagination with retained filters.
  Resume supports `--last`, fork defaults to the active thread, and native review
  supports branch/commit targets. Session mutations refuse running tasks, and
  archiving the active thread detaches it before the next prompt.

## [2.8.0] - 2026-10-08

### Added

- Native Codex CLI runtime using the user's installed executable and a persistent
  asynchronous stdio app-server connection, without the optional Python SDK.
  Codex owns its tools, sandbox, skills, MCP configuration and login storage.
- Streaming Codex text, public reasoning summaries, plans, tool activity, file
  changes, usage and rate limits in the TUI, with approvals, user questions,
  cancellation, steering and native review.
- Asynchronous Codex account, model and session controls, plus startup, RPC and
  turn timing diagnostics.

### Changed

- `:connect` now offers **Connect to an existing harness** → **Subscriptions** →
  separate **Codex CLI** and **Codex SDK** entries. Reconnect retains the selected
  route, and the Harness Hub and command completion expose both choices.
- `:connect codex` selects the installed CLI; `:connect codex-sdk` selects the
  optional Python SDK. Both subscription routes verify ChatGPT authentication
  before thread creation and prompts, without automatic API billing fallback.

### Notes

- The native CLI integration still uses Codex's supported app-server protocol.
  Model and service latency still apply; faster inference is not guaranteed.
- MCP elicitation forms and URL flows currently cancel with a visible message;
  additional permission-profile requests decline.

## [2.7.1] - 2026-10-07

### Fixed

- Pasting output with tilde markers and image filenames no longer triggers an
  uncaught home-directory lookup. Malformed image URLs, unresolved home paths,
  invalid completion paths and image symlink loops fail safely while retaining
  the composer draft. The file sidebar also tolerates unresolvable entries.

## [2.7.0] - 2026-10-07

### Added

- Live Runs, Approvals and Delivery overview with `Ctrl+O`, `:runs`,
  `:approvals` and `:delivery`, plus a persistent navigation and queue strip.
  Inspect reported main/child-agent state and project WorkOrders while retaining
  the composer draft and cursor.
- WorkOrder Delivery inspection connects candidate changes, recorded checks,
  human review and separate, confirmed merge/rollback actions to existing
  repository acceptance checks.
- Large-paste folding with paged previews, removal and exact-content expansion
  on send. Unsent folded text recovers through the existing private draft store.
- Explicit local shell-output preview and excerpt staging through `:output`.
  Staging adds context to the next draft without sending it.
- Versioned Omnigent import compatibility receipts identifying mapped fields,
  preservation without enforcement, unsupported fields and behavioral changes.
- `harness drift --require-complete` returns exit code 2 for incomplete static
  verification when no known drift already requires exit code 1.

### Fixed

- Contextual ASK approvals carry single-use receipts scoped to invocation,
  arguments and policy revision. DENY remains final; changed requests require
  fresh consent and unavailable original policy scope blocks resumption.
- Dynamic MCP calls use the governed call/result boundary, including policy
  suppression before disallowed result persistence or exposure.
- Drift checks resolve harness backends through the execution registry and
  distinguish unknown backends from missing dependencies or unknown readiness.
  Unknown checks no longer produce a clean report or an all-matched summary.

### Changed

- Mark the model-to-harness route in `:connect` as Recommended.
- Bound composer previews, queue previews and submitted-message rendering while
  retaining full message evidence. Folded payloads and shell-output handles have
  explicit size limits; serialized draft recovery is bounded to 32 MiB.
- Drift JSON retains its existing fields and adds completeness, known drift and
  static-verification indicators. Default exit behavior remains unchanged.

### Notes

- Overview telemetry depends on what each runtime reports. Vendor-native
  prompts outside those interfaces remain in their vendor UI.
- Import receipts and static drift checks do not certify runtime equivalence,
  credential readiness or live behavioral capability support.

## [2.6.1] - 2026-10-05

### Fixed

- Inspecting RLM profiles, routing or peers before the first task now creates
  a session for the selected harness. Switching profiles no longer reuses a
  shared inspection worker or fails with "Changing an RLM profile requires a
  new session" because of retained history from an earlier connection.
- Inspection retains an existing session identity and does not call a model.

## [2.6.0] - 2026-10-05

### Added

- Durable branch-scoped RLM history with searchable, paged observations and
  experimental selective context projection. Full session records remain intact.
- One inference ledger and call allowance shared by root, recursive coding
  children and semantic queries, with reported token and USD thresholds,
  restart persistence and explicit unknown-usage reconciliation.
- Experimental Python+Bash RLM profiles for host and Docker. Both tools share
  the persistent environment and sandbox. Command jobs have bounded durable
  output, idempotent admission, deadlines, process-group cancellation and
  explicit recovery when the outcome is unknown.
- RLM settings in `:connect`, with tool surface, sandbox, observations and
  inference limits. Inspect profiles, family usage, history and command jobs
  while the resident worker is running. A2A remains opt-in and retains its
  separate hosted credit policy.
- A coding profile pilot runner with fresh workspaces, independent graders,
  per-attempt usage and offline execution fixtures. Experimental profiles have
  no demonstrated model quality or cost improvement yet.

### Changed

- Native Python remains the default RLM surface. Monty stays a read-only
  research profile; Python+Bash requires host POSIX process groups or Docker.
- RLM run reports include recursive inference usage. Missing provider prices
  and remote A2A usage are shown as unknown instead of zero cost.

## [2.5.6] - 2026-10-04

### Added

- Optional A2A delegation inside native RLM's existing Python tool, with durable
  task handles, bounded context and results, restart reconciliation and explicit
  hosted credit admission. Routes and paid fallback remain off by default.
- Open **Optional A2A** in the Harness Hub or `:rlm a2a` to configure peers,
  key environment references and credit limits. Save project profiles or branch
  into a new session; inspect the active worker policy, remote tasks and usage.
- Choose RLM from `:connect` to see host, Docker and Monty execution choices
  alongside optional A2A setup before continuing the model connection flow.
- Retained agent inboxes and explicit child continuations, root-wide semantic
  subcall admission, and Monty resource limits and persistent checkpoints.
- Hosted specialist entitlements, durable customer credit reservations and
  unverified remote evidence receipts in the existing WorkOrder acceptance flow.

### Notes

- Paid hosted execution remains disabled on the public Cloud Run catalogue.
  The hosted specialist implementation supports a single durable host pilot;
  multi-instance Cloud Run execution requires a shared durable backend.
- Hosted service setup requires a signing secret, customer credits, durable
  task and credit stores, and an isolated read-only specialist harness.
- Native RLM and WorkOrders retain their existing execution and acceptance paths.
  Real workload cost and coding-quality measurements remain outstanding.

## [2.5.5] - 2026-10-04

### Added

- Open `:work view ID` for live task dependencies, assigned predecessor evidence,
  recovery outcomes, acceptance output and candidate review in the TUI.
- Run existing WorkOrder actions without leaving the inspector. An explicit
  Interrupt control stops its own worker process; stale leases and unknown
  outcomes still require recovery and, when necessary, reconciliation.
- Open `:context evidence` to inspect native Core/hosted PiPy decisions,
  proposed excerpts, bounded originals and persisted cache reuse after a new step.
- Add a small real coding WorkOrder demo with an investigator dependency and
  deterministic acceptance test. Setup is offline; Execute uses the chosen
  provider. Recovery requires the explicit `--recovery` flag.

### Hardened

- Record reuse admissions only after invocation identity, current ownership,
  configuration and workspace checks. Recovery views exclude private outcomes.
- Require a complete, integrity-checked candidate preview and a human reason
  for TUI approval. Atomically check both candidate identity and digest to reject
  approval races, including replacement candidates with identical patch bytes.
- Recheck current permissions on each evidence page. Bound previews, preserve
  keyboard focus and draft text, and support 80-column terminal layouts.
- Gate releases on mounted TUI workflows and real PiPy process interruption,
  restart and committed-call reuse tests with deterministic model responses.

### Notes

- Recovery, evidence reuse and context/Jev selection remain opt-in. Context
  selection defaults to `off`; shadow mode preserves baseline output. No model
  routing, price optimization or external harness context-parity claim is added.
- Live Pi/Jev coding-quality comparisons and net-benefit measurements remain
  outstanding. These changes expose and harden the existing execution contracts.

## [2.5.4] - 2026-10-03

### Fixed

- Preserve Core's baseline tool-output bounding in context shadow mode while
  retaining durable evidence references. Only enforce mode substitutes excerpts.
- Reuse Jev context selections across small assistant continuations and restart.
  Align cache validity with selection triggers; changed tasks, instructions,
  evidence, errors and tool calls invalidate prior decisions.

### Notes

- Context selection remains opt-in and defaults to `off`. Shadow mode records
  proposed excerpts; only enforce mode applies them. Jev selection remains
  experimental, with bounded calls and conservative fallback.

## [2.5.3] - 2026-10-03

### Highlights

- Harden WorkOrder submission, lifecycle replay and predecessor evidence reuse.
  Add opt-in context controls compatible with Jev's bounded decision approach,
  shared by Core and hosted PiPy. Core remains the default harness.
- Context selection defaults to `off`; predecessor evidence reuse requires
  `--reuse-evidence`. Start with `mode: shadow` and `selector: rules` to inspect
  proposed excerpts without changing the prompt or calling a selector service.

### Added

- Retry-safe WorkOrder admission with `--request-id`: matching requests return
  the existing order, while changed contracts fail. Creation and queueing commit
  atomically. Persisted event sequences support restartable cursor replay.
- Durable, sanitized context references with bounded retrieval, integrity
  checks, owner isolation and current permission checks. Context projections
  preserve original session history and protected instructions and evidence.
- Opt-in predecessor evidence catalogs with source and lineage freshness checks,
  exposed through `sq work evidence` and assigned worker retrieval.
- Optional bounded Jev context selection with evidence previews, decision reuse,
  local triggers, timeouts and call limits. Failures retain evidence; unreserved
  selector calls are disabled in cost/token-capped WorkOrders.
- Typed Pydantic tools for the PiPy SDK, inherited project resources and opt-in
  conditional instruction matching in hosted PiPy.
- An offline hardening demo at `examples/workorders/hardening_demo.py` and
  context diagnostics in run history and matched benchmark reports.

### Fixed

- Validate recovery operation identity before reusing saved outcomes. Strengthen
  matched benchmark grading, protected graders, model identity and accounting.
- Include `:work evidence` in TUI completion and run native context and WorkOrder
  contract checks before publishing. Align commit-hook formatting with locked CI.

### Notes

- Jev selection is experimental and requires a working System One connection.
  The rule-based demo requires no model key and makes no inference calls.
- Evidence freshness and reported findings do not replace acceptance tests or
  candidate review. Character reductions are not measured provider-token savings.
- This release does not claim complete Pi parity or live Pi/Jev superiority.

## [2.5.2] - 2026-10-03

### Fixed

- Send configured MCP servers in the ACP protocol format, including required
  argument, environment, and header lists, so OpenCode accepts session setup.
- Report ACP startup failures with the failed method and validation details,
  close the failed process, and avoid misleading connected or empty-turn messages
  when no prompt was sent.

## [2.5.1] - 2026-10-03

### Fixed

- Capture local MCP server stderr so FastMCP startup banners and logs cannot
  overwrite the TUI during agent runs. Preserve a diagnostic tail and keep tool
  connections active.

## [2.5.0] - 2026-10-02

### Highlights

- This release focuses on a polished TUI and the developer experience around it: themes, the multiline composer, connect menus, tool controls, and sessions. SuperQode remains the harness layer for coding agents.
- PiPy is SuperQode's Pi-inspired Pythonic harness, and it is separate from the Pi coding agent. Connect PiPy with `:connect harness-pipy`. Connect the Pi coding agent with `:connect acp pi`. PiPy includes shared MCP, images through the provider gateway, and OAuth identity and refresh hardening. Monty programs and coding WorkOrder recovery stay opt-in.
- When the SuperQode TUI runs inside a Herdr pane, Herdr shows idle, working, and blocked status for approvals and questions. SuperQode detects Herdr automatically. Outside Herdr, that reporter stays inactive.

### Notes

- PiPy covers a tested subset of pi behaviour. It is not a universal replacement for the pi product.
- A live Pi cost or speed comparison is not part of this release.
- Session resume keeps the selected harness and model. Local model connect and warmup, and `sq mcp list`, `login`, `logout`, and `reconnect`, are unchanged.

## [2.4.44] - 2026-10-02

### Fixed

- Show `:work programs`, `:work program-run`, `:work invocations`, `:work reconcile`, and `:benchmark compare` in the TUI command list.
- Run `:benchmark compare` through the same CLI path as `:benchmark run`.

## [2.4.43] - 2026-10-02

### Added

- Share MCP configuration and client controls with hosted PiPy, including
  deferred discovery, background connections and shared OAuth credentials.
- Add optional Monty tool programs with bounded native read batches and
  branch-local values, plus opt-in PiPy coding WorkOrder process recovery.
- Add offline PiPy SDK examples and repeated, independently graded benchmark
  comparisons. Live competitor benchmarking remains deferred.

### Changed

- Describe PiPy as a Pi-inspired Pythonic version in the TUI harness pickers.

### Fixed

- Preserve supported PiPy input and tool images through the provider gateway.
- Validate MCP OAuth identity and callbacks, serialize credential refresh, and
  check current policy and workspace state before reusing saved outcomes.

## [2.4.42] - 2026-10-02

### Fixed

- Distinguish exhausted API quota from temporary rate limits, skip futile quota
  retries, and avoid repeating rate-limited streams as non-streaming requests.
- Route GPT-6.1 Sol and GPT-6 Astra through OpenAI Responses for Core tool calls,
  preserve native streaming and reasoning effort with older LiteLLM catalogs,
  omit unsupported sampling controls, and report invalid requests immediately
  instead of repeating them without streaming.
- Allow read-only shell commands to discard output through `/dev/null` while
  continuing to block device writes and require approval for file writes.
- Keep experimental subscription guidance concise and remove internal adapter
  and testing details from the connection picker.
- Explain that a denied tool call does not imply all repository access is blocked.

## [2.4.41] - 2026-10-01

### Fixed

- Guard Copilot account connections against model-provider environment overrides,
  including when an explicit GitHub identity token is supplied.
- Require a live ChatGPT account check for Codex subscription connections before
  creating a thread and before each prompt; mask inherited API keys and restrict
  the app-server login method. Explicit runtime connections retain agent-managed
  authentication.
- Keep transport, authentication, requested billing and verification separate in
  saved routes. Migrate old ACP authentication values without implying plan
  verification, restore runtime/model choices, and stop unsupported reconnects
  instead of falling back to a previously used BYOK route.
- Describe external harness accounts as agent-managed with unverified billing.
  Reject legacy interactive plan routes in headless commands before any model call.

## [2.4.40] - 2026-10-01

### Changed

- Add Use your subscription (Experimental) to the SuperQode model-source
  picker. All provider cards say Partner integration in progress and show
  information only, preserving the current connection. Claude/Anthropic is
  excluded. Existing native plan shortcuts remain compatible.
- Classify Warp Agent under Closed harnesses: its server-side agent harness
  is proprietary, while its client remains open source under AGPL-3.0.
- Alphabetize Subscription, Open harnesses and Closed harnesses connection
  lists by their displayed names, keeping the Browse ACP shortcut last.

## [2.4.39] - 2026-10-01

### Fixed

- Size the prompt composer from its rendered wrapping, including wide and
  combining characters, and update its height after terminal resizes.
- Retrieve background runtime-cleanup failures and await previously detached
  runtimes even when the active runtime fails to close. Keep connection switching
  usable when asynchronous cleanup fails outside a running UI loop.

## [2.4.38] - 2026-10-01

### Added

- Run SuperQode inside Herdr with automatic working, idle, approval and question
  status reporting, plus harness, model and session details.
- Restore durable interactive conversations after a Herdr server restart,
  preserving the harness, model, runtime, approval policy and plan/build mode.
  Update restore commands when switching or forking sessions, and replace stale
  commands with a fresh launch when the active backend cannot resume.
- Open saved conversations with `superqode --resume <session-id>` or fork them
  with `superqode --fork <session-id>`. Set startup decisions with
  `--approval-mode ask|auto|deny` and `--interaction-mode build|plan`.
- Document setup, status semantics, pane input, restoration and troubleshooting
  in the Herdr integration guide and CLI reference. Add Herdr checks to the
  Linux, macOS and Windows CI matrix.

### Fixed

- Prevent nested coding agents, SDKs and shell tools from claiming their
  parent's Herdr pane. Keep reporting bounded and release pane authority when
  SuperQode exits.

### Known limitations

- Herdr's built-in agent registry does not yet include SuperQode. Launch it
  normally inside a pane and use pane input; `agent start --kind`,
  `agent prompt` and `agent send-keys` require an upstream registry entry.
- Conversation restoration requires a durable SuperQode session and Herdr
  0.9.2 or later. Unsupported backends reopen a fresh TUI. Native lifecycle
  and restart tests passed with Herdr 0.9.3 on macOS; Linux and Windows checks
  are configured in CI.

## [2.4.37] - 2026-10-01

### Added

- Connect Muse Code’s native session host to the TUI prompt, including streamed responses, tool approvals, cancellation and successive prompts. Start the host on demand and show an actionable error if Muse rejects a saved login.

### Known limitations

- Muse Code can reject a detected saved credential as “not logged in”. Refresh the login in the vendor CLI before retrying. Live authenticated model responses were not verified for this release; protocol and TUI regression tests passed.

### Fixed

- Dismiss the welcome screen after a successful agent or model connection,
  including self-contained vendor runtimes such as Antigravity CLI. Preserve
  existing conversation history and prompt drafts; cancelled or failed setup
  can still return to the welcome screen.

## [2.4.36] - 2026-10-01

### Fixed

- Show each coding agent once in the Harness Hub, omitting duplicate ACP
  listings when a primary agent connection exists. Remove the ACP suffix from
  remaining Hub names while preserving explicit ACP connections.
- Label local Harness Hub availability as Available and Setup required instead
  of Ready and Needs setup. Explain that availability checks run locally and
  authentication and connectivity are verified when connecting. Keep Needs a
  model for built-in harnesses awaiting model selection.
- Refresh the publication-safe Hub catalog and document the simplified agent
  listings and local availability labels.

## [2.4.35] - 2026-09-30

### Fixed

- Remove numbered turn banners from the transcript, keeping the clean user
  heading and prompt rail.
- Label shell tool actions as Run, and keep failed tools compact with a red
  cross and a clickable numbered detail view. Show failure cards only in
  verbose mode while retaining recorded command, output, and exit metadata.
- Move the moving three-dot working indicator into the empty prompt box. Keep
  drafts editable, pause its timer while typing or unfocused, and restore the
  usual prompt hint after work or when an approval needs an answer.
  Use a bright theme accent for the label and random theme colors for the dots.
- Show the keyboard selection on Free, Budget, and other BYOK model rows,
  keeping the highlighted model visible when navigating across groups.
- Preserve tool-call IDs across Core harness turns, saved sessions, and context
  compaction. Repair matching legacy tool results before sending history so
  strict providers such as OpenRouter do not reject subsequent prompts.
- Show branded top and bottom animations for three seconds when a run starts,
  then in one-second bursts every five seconds, keeping live status visible
  between bursts. Pause animations when the terminal loses focus and stop burst
  timers when the run ends.
- Refresh catalogs once at startup instead of hourly, and load LiteLLM only
  when needed by a selected connection instead of preloading on every launch.
- Run file searches, previews, filesystem autocomplete, and Git diff collection
  away from the TUI event loop. Reuse short-lived completion metadata, discard
  stale results, and keep typing responsive while slow filesystem work finishes.
- Stream directory-search files and retain only the first 50 preview lines
  instead of allocating whole files for those operations.
- Keep local warmup enabled, clearly label questions waiting for model readiness,
  and retain queued questions when warmup fails. Use one Ollama availability check
  and disable reasoning only for its tiny warmup request.
- Pass Ollama context and GPU options through LiteLLM without a nested options
  object that the server ignores; preserve explicit caller settings.

## [2.4.34] - 2026-09-30

### Fixed

- Keep context preview open while removing references, with Delete to remove and
  Enter to inspect; preserve draft text, cursor and prompt focus on return.
- Keep connection-search navigation separate from detail scrolling, open selected
  Activity actions with Enter, and restore prompt focus after closing panels.
- Quiet routine success popups while retaining Activity receipts and actionable
  error feedback.

### Added

- Workspace draft recovery with debounced private saves of text, cursor and
  attachment references, plus focus-aware panel shortcut hints.
- Offline real-PTY checks for paste, newline encodings, resize, Escape and OSC 52
  clipboard output, with a live-terminal compatibility checklist.
- Keyboard and draft-preservation regression checks, plus a CI responsiveness gate
  with downloadable timing reports for small and large terminal sizes.

## [2.4.33] - 2026-09-30

### Added

- Task-scoped per-file diff review and guarded undo that preserve pre-existing
  staged and unstaged edits without changing Git's index.
- `:context next` to inspect the draft, staged references, available instructions
  and tools, with reference removal controls.
- `:connect retry` and connection-catalog retry controls that preserve drafts,
  conversation content and search filters.
- Repeatable local TUI responsiveness probe for streaming, long history, typing,
  scrolling and terminal resizing.

### Fixed

- Keep previous direct-model session state when replacement initialization fails,
  and defer ACP teardown until the replacement model has initialized.
- Scroll long Activity evidence and fit diff-review controls in small terminals.
- Show observed tool execution and approval/question waits in the live indicator.
- Scan only new streamed markdown characters while buffering unfinished code.

## [2.4.32] - 2026-09-30

### Added

- Task outcomes in Activity with recorded file changes, diff previews and
  terminal command results.
- Paged conversation history with earlier/later navigation, full transcript
  copy and search across restored messages.
- `:queue send` to resume queued messages after cancellation.

### Fixed

- Keep the composer editable during runs and preserve unfinished drafts when
  queued messages are delivered or approval prompts are answered.
- Pause queued messages after cancellation until explicitly resumed.
- Restore conversation content, prompt drafts and scroll position after
  connection setup, including successful connection changes.
- Fit connection navigation in 80×24 terminals and allow long connection
  details to scroll while keeping action buttons visible.
- Show authentication status consistently across connection types and compact
  terminal widths.
- Prevent connection and runtime switches from interrupting active work.

## [2.4.31] - 2026-09-30

### Added

- Searchable connection catalog covering harnesses and ACP agents, with project
  favorites, recent connections, setup guidance and draft-preserving navigation.
- `:connect status` and explicit connection checks that distinguish configured
  credentials, local server/model reachability, generation and tool calling.
- Local model tool probes that validate function names and arguments without
  executing tools, plus optional live connection tests and cross-platform CI.
- `:harness switch acp:<name> --fresh` to start without previous conversation
  context, including resetting an existing warm ACP session before sending.
- `gauge gate --require-ship` to require L2 readiness and recorded ship approval.

### Changed

- Label Build your own harness as Advanced in connection and setup guidance.
- Keep SDK/CLI and ACP account verification within their owning runtimes;
  explicit direct-model inference checks send no project context.

### Fixed

- Avoid reporting saved credentials as verified provider readiness, and discard
  diagnostic results after the selected route or harness changes.
- Cancel native turns reliably and preserve cooperative ACP sessions, with
  bounded recovery for unresponsive agents and protection against stale timers.
- Refresh connection-menu configuration after rapid same-size edits on
  filesystems with coarse timestamps, and validate connection controls on Windows.
- Bound ACP conversation replay to the selected agent and 12,000 content
  characters, and allow explicit tool tests for unfamiliar local model names.

## [2.4.30] - 2026-09-29

### Added

- Gemini CLI subscription discovery with Google sign-in setup and explicit
  vendor-agent alternatives in the native harness model-source menu.
- Account connections for OpenCode, fast-agent, Pi and omp, including
  fast-agent Codex plan launch settings and reconnect support.
- Native MiniMax Token Plan model access with a separate validated subscription
  credential and endpoint.

### Fixed

- Keep subscription credentials separate from general API billing. Z.AI and
  Alibaba Coding Plan choices explain supported-agent setup; Kimi and Copilot
  alternatives explicitly identify their vendor harness.
- Preserve the current agent and credentials when model setup fails, and
  restore the saved native harness and exact model route on reconnect.
- Retain ACP registry package versions, launch arguments, scoped environment
  defaults and user-defined command overrides. Binary-only agents show
  matching platform download and checksum guidance.
- Apply subscription billing guards after child-environment overlays and keep
  explicit Copilot tokens scoped to Copilot. OAuth/local agent health checks
  require only explicitly declared environment variables.
- Target the active Python environment and installed SuperQode version in SDK
  setup hints; keep public installation guidance independent of the exporting
  machine's installed extras.
- Prevent interactive account and plan shortcuts from falling through to an
  unrelated default provider in headless mode.
- Correct connection documentation, readiness guidance, Gemini discovery and
  Qoder/Poolside capability declarations, and refresh the published Hub catalog.

## [2.4.29] - 2026-09-29

### Added

- Composer image attachments for direct Chat, built-in coding, and image-capable
  ACP agents, with visible removal controls, bounded image payloads, and draft
  restoration after rejected requests.
- `:voice` / `:dictate` and a command-palette entry for OS dictation guidance;
  dictated text remains editable before submission.

### Changed

- Repository navigation keeps its selected tab and prompt draft, supports
  contextual Ctrl+F file search, and gives keyboard and mouse access to search
  results. Code-search selections reveal the matching preview line.
- Filename indexing starts when search is opened rather than during startup.
  Code search is debounced, cancels superseded work, and prunes ignored trees
  before traversal.
- Command palette and prompt history overlays adapt to smaller terminals and
  selected themes. History search ranks fuzzy matches and shows snippets around
  matches, including those later in multiline prompts.
- Clipboard image capture runs away from the TUI event loop.

### Fixed

- Terminal image drops are staged before composer insertion. Absolute paths
  cannot be mistaken for slash commands, and prompts containing image paths
  send native image payloads with their text. Quoted and escaped filenames are
  supported; missing images retain the draft with a readable error.
- Delayed focus callbacks no longer interrupt sidebar browsing. Escape restores
  focus through search, preview, Files, and the prompt.
- Alt+A approves a ready plan even with the composer focused; otherwise it
  retains its return-to-agent behavior.
- Dispatch palette entries from their own command definitions, wire previously
  unhandled entries, and remove the duplicate context entry.
- Keep image files out of text-reference expansion and preserve drafts when
  attachments are added or removed.

## [2.4.28] - 2026-09-29

### Added

- A faster, more expressive terminal workflow: searchable prompt history,
  shell-style Up/Down history navigation with draft restoration, slash-command
  suggestions, F1 help, and an expanded leader-key menu.
- One-keystroke code extraction with Ctrl+Y, leader `y`, `:yank`, and
  `:copy code`; the final fenced code block is copied exactly, including
  language tags such as `c++`.
- A dedicated agent-workspace return path through Alt+A, leader `a`, and
  `:agent`, restoring the live conversation after command and picker screens.
- Clearer live-run chrome, turn separators and timestamps, context usage in the
  status bar, repository branch details on the welcome screen, and richer
  connected-session hints.

### Changed

- Harness selection now accepts exact names, prefixes, and substrings, keeps
  keyboard navigation visually stable, and improves setup guidance for
  integrations that cannot launch directly.
- Prompt history is de-duplicated during navigation and search, malformed UTF-8
  is handled safely, and initial loading reads only a bounded tail of the
  history file instead of scanning it all on the TUI thread.
- Local connection detection is briefly cached to keep repeated connect-menu
  renders responsive, while git branch detection reads local repository
  metadata without invoking a subprocess.
- Command suggestions now work consistently with both `:` and `/` prefixes.

### Fixed

- History search now reads the history manager's entries correctly instead of
  failing when opened from its shortcut or command.
- Agent-workspace shortcuts now target a real action and restore even an empty
  conversation cleanly.
- Ctrl+G remains reserved for stashing prompt drafts and no longer conflicts
  with returning to the agent workspace.
- Code yank selects the last fenced block rather than the first and supports
  non-word language identifiers.

## [2.4.27] - 2026-09-29

### Added

- `Browse ACP agents →` cross-link row on the Open harnesses connect menu so
  the ACP registry (fast-agent, Deep Agents Code, OpenCode) is one click away
  instead of hunted for.

### Changed

- Catalog copy now states the transport up front: `Deep Agents Code (ACP · own
  login)`, `Deep Agents Code + my model (ACP attach)`, and
  `fast-agent (ACP · bring key or local model)` each say the agent owns
  tools/journal and name their `acp:` alias. `deepagents-code` also dropped out
  of the vendor ACP agent name set, since it is listed as an ACP agent already.
- Model, session and ACP lifecycle notices render as meta lines with icons
  (🧠 model, 🚀 start, 🔗 reuse, ⚡ ready) instead of plain info text.
- Sending a new prompt or command resumes transcript auto-follow, so results
  land in view rather than below the fold after a long output (e.g. `:help`
  then `:agy models`).

### Fixed

- `:prime` connect failures report the underlying error and suggest re-running
  `:prime models` instead of dying silently from the model picker.
- Selecting a Prime Agent model clears the catalog from the transcript so the
  success receipt starts on a clean view; failures still keep the list above the
  error.
- `:agy models` shows a thinking indicator while the model list is fetched.

## [2.4.26] - 2026-09-29

### Added

- Route the Z.AI general API to GLM-5.3 (`zai/glm-5.3`, 1M context) with
  `zai/glm-5.2` / `5.1` / `5` fallbacks, plus `glm53` / `glm53-zai` aliases.
  The `:connect zcode` setup card now detects an installed `zcode` binary and
  prints the source-install command otherwise.
- ACP empty-turn failures now name the likely missing piece per agent
  (deepagents-code auth/install, deepagents LangChain provider package,
  fast-agent setup, registry install command otherwise); `fastagent` is
  accepted as an alias for `fast-agent`.

## [2.4.25] - 2026-09-29

### Changed

- Restrain purple in the default theme to the brand accent only. `info` (and
  the `cyan`/`teal` aliases that most command hints and key labels render
  through) is now slate, and `primary_bright` is lifted to `#b794f6` for
  contrast on dark surfaces. Links follow `info` rather than brand purple.
- Simplify the welcome screen: drop the current-workspace and "browse it like
  a browser" blocks, and surface `:theme` / `:connect` / `:help` as clickable
  command links.

## [2.4.24] - 2026-09-28

### Changed

- Align accent and info colors toward purple across the TUI theme and design
  system (cyan/teal info tones remapped).

### Fixed

- Make `:grok models` / `:grok model` a keyboard-accessible vendor picker
  (arrows, Enter, numbers) with correct CLI order and labels, then connect
  via `:grok api`. The static panel ignored keyboard input, and `:grok model`
  reused the BYOK list which rebucketed subscription ids into Free/Recommended
  with fake $0 prices.

## [2.4.23] - 2026-09-28

### Added

- Reviewed, opt-in managed install recipes for bundled agents and open
  harnesses (fail-closed on registry identity mismatch), including new
  omp.sh, mistral-vibe, and deepagents-code entries.
- Harness Hub template support with refreshed hub catalog export.
- Expanded TUI coverage: mounted-app, smoke, harness hub/connect screen, and
  clickable-command tests.

### Changed

- Harden Harness Hub / Connect pickers, dialogs, formatting, and startup
  helpers across TUI mixins and widgets.
- Refresh Harness Hub docs, modes, TUI, and hub CLI reference.

### Fixed

- Block remote registries from self-granting automatic install execution;
  only reviewed SuperQode recipes are runnable, with explicit rejection
  reasons on identity mismatch.

## [2.4.22] - 2026-09-27

### Added

- Canonical local provider order: Ollama -> LM Studio -> llama.cpp -> SGLang ->
  vLLM -> MLX.
- `superqode local install` / `:local install` with plan -> confirm -> run ->
  verify flow (model weights remain a separate step).
- Missing local runtimes route to an install card in the TUI.
- LM Studio headless-first install plus PATH resolution via
  `runtime_executable`.
- Optional isolated uv venvs for SGLang and vLLM under
  `~/.superqode/runtimes/`.
- Compact CONNECT and LOCAL provider pickers.

### Changed

- Remove stale LM Studio copy that still pointed at `npx lmstudio install-cli`
  or "open the app first" after the CLI-missing early return; messaging now
  matches the headless `install_plan` / `:local install` path.
- Clarify that SGLang and vLLM use install and printed next steps rather than
  `:local serve`.

## [2.4.20] - 2026-09-27

### Added

- Searchable paginated Session Browser for `:sessions` / `:resume`, with
  Continue last, availability/preview probes, and per-project UI state.
- A shared session resume descriptor classifies stored conversations as exact
  resume, context replay, or unavailable and exposes recovery guidance in the
  Session Browser.

### Changed

- Session discovery and per-page resume probes now run away from the Textual
  event loop, with an immediate loading screen for large session stores.
- Session switching stages a replacement runtime and commits it only after a
  successful resume; strict ACP resume no longer silently creates a new session.

### Fixed

- Repair stale Continue last pointers, exclude sessions explicitly owned by a
  different project, preserve preferred sidebar width across terminal clamps,
  and write per-project UI state atomically and only after intentional resizing.

## [2.4.19] - 2026-09-27

### Added

- Live Bash and Python tool previews use SuperQode-themed syntax colors while
  keeping the exact command/code available for copying.
- Stable prompt lifecycle: while an agent works, the composer remains visible
  with branded working state but is disabled to prevent accidental input; it
  re-enables for required approvals/questions and when the turn finishes.
- Refined input styling: rounded borders with subtle zinc idle frame and signature
  purple focus accent.
- Session file markers: successful edit/write tool calls mark files in the
  sidebar file tree (`●` / `●n`) with a session count in the title, without
  stealing the current sidebar view; `:disconnect` clears the markers.
- Workspace discovery: welcome screen links Files & changes / Ctrl+B to the
  lightweight sidebar, and the sidebar close control is clickable.
- Keyboard-operable picker cards: Codex model, local dependency, and stopped
  local-server setup cards support Up/Down + Enter at app level and full
  row-click selection.
- Multiline composer input: Shift+Enter, Alt+Enter, and Ctrl+J insert a
  newline (replacing the active selection) without changing Enter-to-submit,
  and the shortcut is documented in the `:help` keyboard table.
- Persistent plan review panel: a completed planning turn stays visible as a
  decision card (goal plus READY FOR REVIEW / APPROVED / EXECUTING state)
  with clickable Approve / Edit / Reject actions and Alt+A · Alt+E · Alt+R
  hints; the approved plan artifact renders in the `:plan review` output.
- Clickable transcript follow control: scrolling up locks the viewport and
  shows a "new lines · Ctrl+End to follow" indicator that returns to the
  live tail on click; submitting a prompt or starting a new turn resumes
  follow automatically.
- Plan execution contract: `:plan approve` (or `:plan run`) binds the next
  run to the exact reviewed plan text as implementation context, and the
  approved plan is preserved until execution completes.
- Mode-aware composer titles: the input border shows Chat, Plan · review
  before build, or Task, including the Vim NORMAL/INSERT state when the
  Vim experience is enabled.

### Changed

- Cache tool-preview and fenced-code lexer lookup, keep large code blocks
  unwrapped, and stop inactive animation refresh timers. Both branded working
  bars remain available without consuming refresh cycles while idle.
- Bound historical tool output in memory and spill oversized latest output to
  a temporary disk-backed buffer, preserving exact `:copy output` behavior.
- Close autocomplete while the composer is disabled and show a clickable
  `↓ Latest` control when a completed response is positioned at its beginning.

### Fixed

- Starting a conversation now makes it the navigation root, and Back is hidden
  while work is active, preventing stale setup history from replacing the live
  or completed transcript.
- Long completed Markdown/code responses re-anchor at their agent heading after
  completion chrome and final layout settle, without changing render behavior.
- Key B and Left Arrow navigate back when the prompt is empty, while Backspace
  strictly edits prompt text and never triggers TUI back navigation; sidebar
  default width is 34.
- Local dependency install ordering shows copy/recheck before manual/cancel.
- Keep the manual transcript reading lock authoritative over temporary
  auto-scroll writes from pickers, streaming, status, and reveal cards, and
  skip completion-reveal jumps while the user is inspecting older output.

## [2.4.18] - 2026-09-26

### Improved

- Polish the TUI transcript with distinct user and agent turns, remove repeated
  connection chrome after the first prompt, and reveal long completed answers
  from their beginning instead of leaving readers at the response tail.
- Restyle notifications and command autocomplete with the SuperQode brand
  palette, a true-black completion surface, complete command discovery, and
  Left Arrow navigation matching the visible Back control.
- Apply the selected `:theme` palette to new agent code blocks, tool activity,
  apply-patch previews, and addition/deletion indicators.

### Fixed

- Preserve subscription identity in the TUI instead of presenting connected
  plan sessions as BYOK, including reconnect and status-bar state.

## [2.4.17] - 2026-09-26

### Added

- Add an in-app file editor and richer sidebar, preview, and streaming behavior
  to keep common development work inside the TUI.
- Add bundled definitions for seven more ACP agents and combine them with the
  current official ACP registry in the live harness picker.

### Improved

- Complete slash-command autocomplete coverage and merge live harness context
  into suggestions for smoother command discovery.
- Preserve repository, install, setup, and open-source metadata when generating
  the public Harness Hub while keeping its checked-in catalog deterministic.

### Fixed

- Restore session titles, harnesses, models, timestamps, working directories,
  and transcripts without importing duplicate sessions or showing placeholder
  `Untitled`, `unknown`, or current-time metadata.
- Exclude user-local agent definitions and transient installed/recent badges
  from the published Harness Hub snapshot.

## [2.4.16] - 2026-09-25

### Changed

- Monty v1 support for the optional `monty` extra (research/eval RLM and
  `python_repl`). Pin `pydantic-monty>=1.0.0,<2`. Idle checkpoint dumps from
  `session.dump()` restore with `load_session` (not `load_snapshot`). Map the
  user-facing `max_duration_secs` tool parameter to Monty v1
  `ResourceLimits.max_feed_duration_secs`. Docs drop "experimental" for Monty
  and note that dump format is not cross-major compatible.

## [2.4.15] - 2026-09-25

### Added

- Opt-in Jev context prune at the compaction boundary
  (`SUPERQODE_JEV_CONTEXT=shadow|enforce`). Shadow records which old tool
  outputs the latest request still needs and leaves the prompt unchanged.
  Enforce stubs an output only when Jev is confidently finished with it, the
  cut is at least 25%, and the result fits the window. The model reads the
  saved output back with `read_context_chunk`, which appears only after a
  stub. Unset leaves the existing compaction path unchanged.
- Opt-in conditional `AGENTS.md` sections (`SUPERQODE_CONDITIONAL_INSTRUCTIONS=1`).
  A `<!-- sq:when -->` block reloads into the pinned system prompt before
  each model call, including the first turn, when a path, tool, or task
  matches. Unset keeps every instruction file in the prompt as written.

## [2.4.14] - 2026-09-25

### Fixed

- A2A registry routes and stores peers by normalized URL instead of Agent Card
  `name`, so two cards that share a display name cannot collide into the wrong
  peer. Alias lookups that match more than one URL are rejected. Legacy
  name-keyed `.superqode/a2a_agents.json` files migrate to URL keys on load
  (arXiv:2609.27624).

## [2.4.13] - 2026-09-24

### Fixed

- Escape during a harness turn aborts the live run instead of only logging
  "Cancel requested...". PiPy stops the model call and kills a running shell
  command. Prime Agent, DeepSeek Harness, and RLM Code receive the same abort.
  The composer unlocks for every busy harness session.
- PiPy bash no longer reads the TUI keyboard, so a shell `read` cannot pin the
  turn open.

## [2.4.12] - 2026-09-24

### Improved

- Group `:sessions` and the resume picker by harness, with model · topic · age
  rows under each header and keyboard navigation that skips header rows.
- Replay the full restored chat transcript into ConversationLog on
  `:sessions switch` / `:resume`, including best-effort PiPy external JSONL.
- Show harness · provider/model · session short label in the status bar after
  resume.
- Add `:sessions rename <id-or-name> <title>` and support `:resume latest`
  (or a single listed session) for low-friction switching.

### Fixed

- Dual-write BYOK HarnessSpec and PiPy sessions into SessionManager so
  `:sessions` lists them after disconnect, with human labels such as
  `PiPy · gpt-4.1 · refactor auth · 2h ago`.
- Make `:sessions switch` / `:resume` restore harness, provider/model, working
  directory, and the same harness or PiPy transcript. Missing API keys or
  harnesses fail with a clear message instead of a blank session.
- Make `:pipy resume <n|path>` reopen a prior PiPy session into the live chat
  and register it for `:sessions`.

## [2.4.11] - 2026-09-23

### Improved

- Show ACP and BYOK tool actions and shell commands while they run, including
  in calm output mode, and retain command details across sparse status updates.
- Stream SDK and agent installer output with elapsed-time progress, cancellation,
  verification, retry, and copyable recovery commands.
- Clarify connection setup, picker navigation, permission decisions, and
  non-blocking transition feedback while preserving SuperQode's visual identity.
- Make queued prompts explicit and add controls to edit, reorder, or steer a
  supported agent's active turn.

## [2.4.10] - 2026-09-21

### Jev Tool Routing  -  Developer Preview

- Route tool catalogues once per turn through Jev in the native SuperQode loop
  or a local OpenAI, Anthropic, or native Gemini gateway, with shadow mode, a
  core-tool safety floor, stable turn caching, and fail-open behavior.
- Launch Codex, Claude Code, OpenCode, Grok Build, Pi, and SuperQode through
  non-persistent local adapters. Codex is explicitly gateway-limited when its
  subscription service injects hidden tools; Antigravity remains detect-only.
- Use the provider-neutral `superqode.jev_tools` Python API, Codex app-server
  dynamic-tool adapter, local stdio MCP server, or authenticated HTTP/MCP
  service. Cloud Run deployment artifacts are included but hosting is optional.
- `superqode optimize setup` performs a non-persistent readiness and Jev
  connectivity check. `superqode optimize verify <harness>` validates the
  adapter, controlled schema reduction, and turn-cache reuse without spending
  coding-model tokens or claiming synthetic savings as harness results.
- Aggregate gateway reports expose tool and schema-byte reduction without
  persisting prompts, tool arguments, request bodies, or credentials.
- OpenCode and Pi use their native Gemini transports so Gemini 3 thought
  signatures survive tool-call round trips. Generated profiles contain only a
  local placeholder; the gateway owns and injects the real `GEMINI_API_KEY`.
- `superqode optimize enable` creates separate managed `*-jev` launchers backed
  by non-secret 0600 preferences. `status`, `disable`, and `uninstall` complete
  the reversible lifecycle, and Harness Hub exposes the same Jev routing entry.

## [2.4.9] - 2026-09-20

### Changed
- Install banner and welcome screen call out Smart Decisions with Jev and SystemOne Harness beside ACP / A2A / UHP.
- Shortcut bar adds `🧭 :systemone` next to connect, hub, home, and help.

## [2.4.8] - 2026-09-20

### 🧠 SystemOne Tune

- 🎯 Fully unlabeled datasets now use an active-learning loop: Jev ranks the
  development pool by uncertainty, adds a random audit example and a random
  sealed example, and asks for only 2 to 20 judgments per round.
- 🔁 Tune sessions persist accepted and rejected candidates across rounds. A
  pending decision can be resumed without repeating GEPA or Jev calls.
- 🧪 Developers can explicitly accept a small candidate as experimental while the
  existing evidence threshold remains required for verified adoption.
- 💾 Pool predictions are cached for rejected rounds, and each round keeps its own
  GEPA output, evaluation journal, held-out comparison, and report.
- 🎬 A checked-in unlabeled routing pool and demo guide exercise the complete
  acquire, label, optimize, accept/reject, and resume workflow.

### 🛠️ Fixed

- 🏠 SystemOne Tune preferences are best-effort, so a read-only user directory no
  longer blocks preparing, labeling, or starting an experiment.
- 🔓 Custom no-auth SystemOne endpoints no longer incorrectly require
  `TYPESAFE_API_KEY`, including in the TUI preflight.
- 📊 The Tune pilot gate counts both search and validation rows as
  optimizer-visible development evidence. The checked-in 35-development / 35-test
  routing dataset is no longer misclassified as having only 27 development rows.

## [2.4.7] - 2026-09-20

### Fixed
- SystemOne Tune now explains when `TYPESAFE_API_KEY` or the reflection provider key (OpenAI, Anthropic, Gemini) is missing, instead of Start looking like a no-op.

## [2.4.6] - 2026-09-19

### SystemOne Tune

- Remember the reflection model (OpenAI, Anthropic, Gemini, or any provider/model) across Install and TUI restart via `~/.superqode/tune-preferences.json`.
- Probe GEPA as soon as `:systemone tune` opens; highlight Install before you fill the form.
- After Install, refresh imports so a TUI restart is only needed when this process still cannot load GEPA.
- Default Gemini reflection model stays `gemini/gemini-3.6-flash` (2.5 is retired for new users).

## [2.4.5] - 2026-09-19

### SystemOne Tune

- Improve a fixed Choice decision pack from reviewed examples with GEPA, then compare the candidate on held-out data before you use it.
- CLI: `superqode harness tune` with guided labeling, `--demo`, `--resume`, and optional `--setup` for the pinned GEPA runtime.
- TUI: `:systemone tune`, plus **Improve decisions** on SystemOne in Harness Hub.
- Experiments stage `candidate-pack.yaml`, `candidate-harness.yaml`, `changes.diff`, and `report.json` under `.superqode/tuning` without changing the active harness.
- Small pilots stay labeled as pilots; adoption still requires human review.

### Usage

```sh
# Optional once: install pinned tuning support, then restart SuperQode
superqode harness tune --setup

# Guided flow, or a demo routing dataset
superqode harness tune
superqode harness tune --demo --live

# From reviewed examples
superqode harness tune --spec examples/harnesses/systemone-factory-route.yaml \
  --data reviewed-tickets.csv --input request --label route \
  --max-evals 120 --max-reflection-cost 2 --live

# TUI
:systemone tune
```

Live Jev evaluations still need `TYPESAFE_API_KEY`. Reflection uses a separate configured model or API key.

## [2.4.4] - 2026-09-19

### Progressive tool discovery

- 🔍 Catalogue → search → rank → Jev → activate → permission → execute, without loading every tool schema into context.
- 🚀 SystemOne ships unified BM25 retrieval, an eight-candidate shortlist, Jev shadow judging, and deferred MCP tools by default.
- 🛡️ Search never grants permission and never executes. Activation only reveals the chosen schema for the next model step.
- 🧩 Bring your own retrieval backend while SuperQode owns lifecycle, activation, permissions, and traces.
- 💻 Inspect the live path in the TUI with `:systemone`, `:systemone discovery`, or the `:discovery` alias.

### Usage

- Launch SystemOne with progressive discovery already enabled:

  ```sh
  superqode --tui --harness systemone
  ```

- Or pick SystemOne from `:connect` → Connect a harness with your model.
- Live Jev evaluations still require `TYPESAFE_API_KEY` before launching the TUI.

## [2.4.3] - 2026-09-18

### Fixed

- SystemOne now appears after Workbench in the `:connect` harness picker.
  Selecting it activates the SystemOne coding harness before model selection.
- Agent Card publication checks confirm failed HEAD requests with GET and
  tolerate temporary host errors while preserving failures for confirmed missing
  images and card mismatches.

### Usage

- In the TUI, open `:connect`, choose "Connect a harness with your model",
  then select "SystemOne" and connect your coding model.
- Direct selection remains available with `:harness use systemone`.
  Live Jev evaluations require `TYPESAFE_API_KEY` before launching the TUI.

## [2.4.2] - 2026-09-18

### Added

- Selectable SystemOne coding harness with Jev shadow tool gates and deferred
  tool discovery, alongside the existing standalone decision backend.
- Opt-in Jev tool-search reranking over a bounded candidate set, explicit
  abstention, lexical fallback on evaluation errors, and separate sanitized
  discovery traces. Schema activation does not grant execution permission.

### Usage

- Launch with `superqode --harness systemone` or select `:harness use systemone`
  in a connected coding session. Live Jev evaluations require `TYPESAFE_API_KEY`.
- Tool gates and discovery default to shadow mode. Set
  `SUPERQODE_SYSTEMONE_TOOL_SEARCH=rerank` to let Jev select a deferred schema;
  uncertain decisions activate nothing and evaluation errors retain lexical search.
- Set `SUPERQODE_SYSTEMONE_TRACE_DIR` to record discovery evidence under
  `tool-search/`, separately from permission calibration traces.

### Validation

- SystemOne, tool discovery, harness and TUI regressions: 299 passed, 4 skipped.
- Live Jev tool-selection accuracy and threshold calibration remain to be evaluated.

## [2.4.1] - 2026-09-18

### Added

- Theme-aware Jev JSON replies with highlighted decisions, key fields, numeric
  values, and abstentions; System One Models on the welcome screen.
- A SystemOne model route in `:connect`, with Jev, API-key setup guidance, and
  direct decision-pack sessions.
- Opt-in Jev shadow tool checks with `:systemone shadow` or
  `SUPERQODE_SYSTEMONE_MODE=shadow`. Jev recommendations do not change existing
  permission decisions in this mode.
- Sanitized decision traces with full typed answers, probability distributions,
  confidence, policy and permission outcomes, thresholds, and truncation markers.
- Distribution diagnostics for near ties and spread, plus `harness decision-report`
  for policy or explicit human-label comparisons, confidence buckets, and offline
  confidence threshold sweeps. Reports do not apply thresholds or infer safety
  from confidence or successful execution.

### Fixed

- Jev decision sessions initialize provider/model and usage identity instead of
  reporting unknown. The decision-session top bar shows only `SystemOne · Jev`,
  omitting runtime, harness, BUILD mode, and usage details.
- Jev JSON replies open at the top of the response card. Final completion output
  no longer scrolls to the bottom; the next task restores normal scrolling.

## [2.4.0] - 2026-09-18

### Jev integration

SuperQode 2.4.0 adds a general decision harness for Jev, native tool-permission
checks, labelled decision evaluations, and opt-in rubric grading. Coding models
continue to generate code; Jev supplies typed decisions that SuperQode validates
and applies through explicit policies.

### Added

- **General decision harness.** The `systemone` backend evaluates reviewed
  Choice, Score, and Noul question packs. Input schemas, confidence thresholds,
  abstention, and pack hashes make each decision inspectable and reproducible.
  Examples cover ticket triage, factory-route suggestions, and tool permissions.
- **Native tool-permission checks.** `:systemone live` enables Jev checks in
  Core/BYOK sessions. Hard policy denials remain authoritative; model ASK uses
  the approval flow even for otherwise auto-allowed tools. Client failures are
  visible and fall back to the existing permission policy.
- **Direct decision sessions.** `:systemone connect <pack>` and
  `:connect systemone <pack>` connect the TUI directly to Jev without a coding
  provider. Status distinguishes a decision session from the tool-check sidecar.
- **Labelled evaluations.** `harness eval` supports exact typed output labels
  and explicit evaluator results. Scorecards include coverage, accuracy among
  graded cases, abstentions, errors, dataset hashes, and decision evidence.
  Synthetic routing and tool-permission starter datasets include held-in and
  held-out splits.
- **Rubric grading.** `SUPERQODE_RUBRIC_GRADER=systemone` uses Jev verdicts in
  the native rubric revision loop. A `jev_rubric` task evaluator judges another
  harness's response. Headless JSON exposes `rubric_result`.
- **Transport and observability.** Live decisions report returned model, HTTP
  status, latency, and available token usage. Configurable compatible endpoints,
  stub clients, sanitized recordings, and replay support development and testing.

### Changed

- Invalid, uncertain, or unavailable rubric judgments are explicitly `ungraded`.
  Utility-grader errors no longer count as `satisfied`. Headless runs with an
  unsatisfied or ungraded rubric report `success: false` and exit with code 2.
- Legacy evaluation tasks retain their non-empty smoke check, now identified as
  `smoke_only`. Use labelled or rubric evaluators for stronger assessment.

### Reliability

- Tool-gate pack 1.1.0 requires low destructive and exfiltration risk before
  auto-approval. Uncertain risk cannot produce ALLOW.
- Live criteria serialization matches the API contract. Evaluation deadlines
  include retries, and recording failures do not discard valid decisions.
- Input redaction covers common credential fields, headers, command flags,
  URL credentials, and private-key blocks. Offline policies remain respected.

### Scope

Jev integration is opt-in and requires separate TypeSafe credentials for live
use. The native gate does not intercept external agent runtimes. Route decisions
are suggestions; automatic factory routing and automatic LLM fallback are not
included. Starter datasets are examples, not published accuracy benchmarks.

See [the Jev integration guide](docs/advanced/systemone.md) and
[2.4.0 release notes](docs/advanced/release-2.4.0.md) for setup and migration.

## [2.3.2] - 2026-09-13

A remote UHP bind no longer serves the harness catalog without a bearer.

### 🔐 UHP security

- A remote bind no longer serves the harness catalog without a bearer.
  Architecture section 5 of the specification allows one unauthenticated
  route, discovery, so opening the catalog left the bind failing the suite's
  authentication checks and disclosing the harness id, the model list and the
  harness configuration to anyone who found the host. The new
  `serve uhp --public-catalog` flag restores the old behaviour for anyone who
  wants it, and says in its help what it costs. Present since `serve uhp`
  shipped in 2.2.2.

### 🧩 Unified Harness Protocol

- Core conformance is now measured by HarnessRouter rather than by us. Their
  `conformance-measure` workflow ran suite `2026.9.12` against
  `uhp.superqode.dev` itself at class full: core passed 40 of 40, including
  both authentication checks. The badge and report are on the UHP conformance
  page. Extended stays out of reach on that host, because artifact retrieval
  is deferred and session listing is off wherever one bearer is shared.

### 📦 Packaging

- The `uhp` extra is recorded in `uv.lock`. It has been declared in
  `pyproject.toml` since 2.2.4, so a locked install of the extra resolved
  against a lock file that did not know it existed.
- The `uhp` extra is listed in the installation reference.

## [2.3.1] - 2026-09-13

A saved UHP connection is now scoped to the server it was saved against.

### 🔐 UHP security

- A saved UHP connection no longer applies to a different server. The bearer,
  the selected harness and the token cap were resolved field by field with no
  regard for which host they were saved against, so connecting to a second
  server sent it the credential saved for the first. A `chrn_` id carried the
  same way named a harness that server had never heard of. Explicit arguments
  and environment variables are unchanged, and reconnecting to the saved
  server still uses everything saved for it. Present since the UHP client
  shipped in 2.2.1.

## [2.3.0] - 2026-09-13

The UHP server release. `serve uhp` serves session listing, inspection and
turn history, so a client can find a session it did not record and rebuild its
transcript. Core conformance stays at 40 of 40 with no skips.

### 🧩 Unified Harness Protocol

- **Sessions are inspectable.** `GET /v1/sessions` lists them newest first,
  with cursor pagination that states the end of the listing instead of leaving
  a client to infer it from a short page. `GET /v1/sessions/{id}` returns one,
  and `GET /v1/sessions/{id}/turns` returns its ordered task history, each
  turn carrying its response id, status, prompt and answer.
- **Session listing is off on a shared bind.** The capability follows whether
  the bind takes a caller-supplied provider key. One bearer shared by every
  caller means a session list would hand each of them the others' prompts and
  answers, so the public bind reports `session_listing: false` and answers
  404, which is what a Core server does. A local bind reports it true.
- Resuming a UHP session against a Core server no longer fails with an opaque
  transport error. Turn history is an Extended surface, so a Core server
  answering 404 there is correct and means there is no history to read. The
  client now says the route cannot resume that session instead of reporting a
  server failure.

## [2.2.5] - 2026-09-13

SuperQode's UHP server adopts protocol `2026-09-12` and passes the UHP
conformance suite at class core, 40 of 40 checks with no skips. Every
capability it advertises it now implements, cancellation included.

### 🧩 Unified Harness Protocol

- **UHP `2026-09-12`.** The client targets it and the server serves it
  alongside `2026-08-11`, from one code path, because the newer version is
  additive. The server echoes the version the caller asked for; a caller who
  names none gets the default, which is now `2026-09-12`.
- The client drops to `2026-08-11` by itself when a server answers
  `unsupported_protocol_version`, so an older server still works.
- Discovery reports `plugins: false`. The chapter is new in `2026-09-12` and
  belongs to class Full, and a capability a server does not implement is
  reported false instead of omitted.
- **Six specification requirements the Core suite does not reach.** A response
  now names the harness that served it when the request named none; a
  `previous_response_id` the server no longer retains is `404 session_expired`
  instead of a quiet new session; a model the harness cannot serve is
  `422 model_unavailable` instead of being echoed back as the model that ran;
  session ids carry the specified `hsess` prefix; a repeated `Idempotency-Key`
  waits for the first run instead of returning its in-flight record; and
  `timeout_seconds`, `max_step`, `max_output_tokens` and `background` are
  honoured instead of being accepted and dropped. Work stopped at a budget
  reports `incomplete`, never `completed`.
- **Cancellation stops the work.** `POST /v1/responses/{id}/cancel` and the
  session equivalent now abort the running turn and wait for it to be over
  before answering, so the response they return is already terminal. Both
  previously marked the record and left the agent running, which on a BYOK
  host meant a cancelled task kept spending the caller's key. A caller
  blocked on the task it cancelled gets the cancelled response instead of a
  dropped request.
- **Conformant at class core.** `serve uhp` passes the UHP conformance suite
  40 of 40, no failures and no skips, measured against suite `2026.9.12`. The
  report is in `docs/assets/`. The class named in the discovery
  document is now one the suite backs.

## [2.2.4] - 2026-09-13

Hosting a UHP harness gets its own install extra, so `serve uhp` no longer
asks for the A2A stack. `scripts/run_uhp_conformance.sh` runs the HarnessRouter
conformance suite against a local bind.

### 🧩 Unified Harness Protocol

- New `superqode[uhp]` extra: FastAPI and uvicorn, the two packages
  `serve uhp` needs. Hosting a UHP harness no longer means installing
  `superqode[a2a]` and its unrelated A2A stack. The client needs neither,
  because httpx and httpx-sse are core dependencies.
- `serve uhp` without those packages now names the extra to install. It exited
  with a raw `ModuleNotFoundError` traceback.
- `Dockerfile.uhp` installs `.[uhp]` instead of `.[a2a]`.
- `scripts/run_uhp_conformance.sh` stands up a local bind and runs the
  HarnessRouter conformance suite against it, in a scratch directory. The
  suite is a stock UHP client and does not send `X-Provider-Api-Key`, so a
  BYOK bind cannot be measured directly.

## [2.2.3] - 2026-09-13

Credential handling fixes for the UHP client and the BYOK server bind shipped
in 2.2.2. Anyone who used `connect uhp` on 2.2.2 should upgrade. No API
changed and no protocol behaviour changed: the Core conformance result is the
same 38/40.

### 🔐 UHP security

- The client sends `X-Provider-Api-Key` on task submission only. Earlier
  releases attached it more broadly than needed. It is also withheld from a
  remote plaintext `http://` origin, with a warning.
- A caller's model key no longer races with another caller's on a bind serving
  more than one at a time.
- `Dockerfile.uhp` takes the bearer from the environment instead of the
  command line.
- On a remote bind each session gets its own directory under the working
  directory, so callers cannot read each other's files or session transcripts.
  A local bind still runs in the directory it was given.
- Request metadata can no longer set harness runtime controls such as
  `agent_max_iterations`. Caller context is still passed through.
- Bearer comparison is constant time.

## [2.2.2] - 2026-09-12

The installed CLI can complete a harness turn against a BYOK UHP host such as
`uhp.superqode.dev`. The client sends the caller's provider key
(`GEMINI_API_KEY` / `GOOGLE_API_KEY` when the provider is Google). The public
Core bind stays catalog-open and does not attach a model key. A separate Cloud
Run image (`Dockerfile.uhp`) deploys that bind without touching A2A.

### 🧩 Unified Harness Protocol

- `UHPClient` and `harness run uhp` send `X-Provider-Api-Key` from the
  caller's environment so a remote Core host can run a turn without a
  server-side `GEMINI_API_KEY`.
- Remote `serve uhp --allow-remote` requires `--api-key`. Catalog GETs stay
  public; `POST /v1/responses` without the caller provider key returns
  `missing_provider_key` and does not start LiteLLM.
- Public bind defaults: provider `google`, model `gemini-flash-latest`, harness
  `chrn_superqode_core`. Image and Cloud Build files are `Dockerfile.uhp` and
  `cloudbuild.uhp.yaml` (service `superqode-uhp`).

## [2.2.1] - 2026-09-12

Local UHP for the package cut: SuperQode speaks it as a client (connect, run,
file upload and artifact download) and as a native Core server that binds one
HarnessSpec. Harness stop reasons map to UHP failed or incomplete instead of an
empty completed response. The same cut includes A2ABreak card-review and
contextId hardening. A public UHP host (GoDaddy) and Google Cloud infra stay for
2.3.0.

### 🧩 Unified Harness Protocol

- Client path: `superqode connect uhp` discovers a server and selects a harness;
  `harness run uhp` runs tasks through the same session, event and evidence model
  as a local harness.
- File upload and artifact download: `--file` / `input_files=` send local files
  through `POST /v1/files`; `--download-dir` and `download_citations` write
  `container_file_citation` artifacts back to disk.
- Native server: `superqode serve uhp --spec harness.yaml` exposes one configured
  HarnessSpec over UHP Core. Complementary to HarnessRouter (a multi-backend
  runner), not a substitute for it.
- Harness `stopped_reason` values such as `error`, `blocked` and `loop_detected`
  map to UHP `failed`; `needs_approval` and `max_iterations` map to `incomplete`.
  An empty provider failure is no longer reported as `completed`.
- The server advertises `conformance_class: core`. That names the surface it
  implements; it is not a UHP conformance-suite certificate.

### 🔐 A2ABreak hardening

- Card review on connect/inspect surfaces SuperOptiX-aligned findings, and
  `contextId` plus task ACL bind to the caller principal (protocol gaps, not
  product CVEs).

## [2.2.0] - 2026-09-07

Every Harness Hub record now states the language its harness is implemented in,
taken from the project's own build manifest rather than its marketing, and that
fact is filterable from the terminal, the CLI and the website. The same pass
found install commands that fetched the wrong software and corrected them.

### 🔤 Implementation language

- Hub records carry `language`, `language_confidence` and `language_evidence`.
  The schema moves to 1.6.
- "Confirmed" comes from a build manifest, GitHub's language breakdown, or a
  statement by the vendor. "Inferred" is read off what a closed-source product
  ships, such as an npm wrapper over platform binaries or Cargo target triples
  in an installer, and every surface marks it as such.
- `superqode hub` prints a language column and takes `--language`, whose
  choices come from the catalogue and so cannot drift from it.
- `superqode hub show` reports the language, how firmly it is known, and the
  evidence behind it.
- `:hub` filters by language from named buttons that wrap across rows, so no
  language sits off the right edge of an 80-column terminal.
- New `:connect by-language` screen. It browses every route by what the harness
  is written in: SuperQode's own harnesses, vendor subscriptions, key harnesses
  and the ACP registry.

### 🔭 Hub

- Inspecting a harness shows its language, the one command that launches it,
  and a Links block carrying the official repository. Several entries repeat a
  single URL across repository, homepage and docs; those now collapse to one
  row instead of printing the same address three times.
- The preview pane keeps what you need to choose and start. Setup steps, tools,
  policies and commands moved behind Inspect. Warnings stay in the preview,
  since hiding a sandbox caveat behind a keypress is not a summary.
- ACP agents left `:hub`. `:connect acp` already reaches every one of them and
  marks what is installed, so listing them twice made the Hub twice as long
  without saying anything new.
- Presets left `:hub` too. They are tunings of the four built-in harnesses
  rather than harnesses in their own right; `:harness switch <preset>` and the
  preset menu still reach them.
- The Hub opens on All. It previously switched itself to Ready whenever
  anything was installed, which read as a short catalogue rather than a
  filtered one.
- Entries are ordered alphabetically with nothing promoted, and the list
  returns to the top when the view changes.

### 🔧 Install commands and repository URLs

- Three commands installed unrelated software: `cargo install fount` fetched a
  Fountain screenplay editor, `npm install -g crow-cli` a Crystal transpiler,
  and `pipx install goose-ai` a placeholder package. `cagent` and `kimi-cli`
  had the same collision on npm.
- Eight more named packages that do not exist: `qoder-cli`, `sigit`,
  `vtcode-acp`, `@poolsideai/pool`, `cagent`, `stakpak`, `code-assistant` and
  `stdio-bus`.
- Gemini CLI, Auggie and Kimi were published under the `@anthropic-ai/` scope,
  which belongs to another vendor and carries no such packages. One of the
  three was a live `npx` invocation rather than documentation.
- Seven repository URLs answered 404 or named the wrong project. OpenCode
  pointed at the archived 2024 Go project, which also reported the wrong
  language for it.

## [2.1.0] - 2026-09-06

Adds `sq gauge`, which writes an Agent Quality Record for a release decision.
`harness eval` reports how a harness scored; the record states what was checked
before a change shipped, which conditions had to hold, who accepted the result,
and what to revert to.

### 🧭 Agent Quality Records

- New `sq gauge` command group with `run`, `gate`, `show` and `verify`.
- `sq gauge run` evaluates a harness and emits a record in the format published
  at [SuperGauge](https://github.com/SuperagenticAI/supergauge), an open
  specification any tool may implement.
- `sq gauge gate record.yaml --level L2` exits non-zero below the level a
  profile requires. This is the command intended for a pipeline step.
- `sq gauge show` prints the record as a scorecard: subject, authority, task
  set, measures, gates, verdict and level.
- `sq gauge verify` recomputes the harness digest against the spec on disk and
  confirms the referenced ledger is present. A digest mismatch means the spec
  moved after the record was written.

### 📐 What the record reports

- The record introduces no new measurement. It projects state SuperQode already
  holds: `task.completion` and the split counts from `harness eval`, the three
  `efficiency.*_per_success` values from the usage aggregate that command
  already reports, and a sha256 of the spec file as `subject.harness_digest`.
- `subject.authority` records what the agent was permitted to do, read from
  `execution_policy.sandbox`, the network policy and the agent tool lists. The
  specification requires this because a record naming the agent without naming
  its permissions can be structurally valid and substantively wrong.
- `--repeat k` runs independent attempts per task and adds
  `reliability.pass_hat_k` and `reliability.pass_at_k`. Working state is reset
  between attempts, without which the measure would be unsound.
- Measures appear only where the run produced them. An evaluation without
  `--repeat` carries no reliability measure and stops at L2.

### 🔗 Evidence read from existing stores

- The promotion registry supplies `decision.actor` and the rollback target. The
  target is the base digest, the version in force before the candidate, since
  that is what a reader needs when the candidate turns out to be wrong.
  `--candidate <id>` selects a specific promotion.
- Governance decisions become the `policy.hard_rules` gate. Recorded `policy.*`
  events are read from the ledger when present; otherwise the policy in force is
  evaluated per phase.
- The harness protocol ledger is referenced with its event count, which
  conformance level L4 requires so a third party knows the size of what they are
  being invited to replay. `--ledger PATH` overrides the default.
- Each reader degrades to nothing when its store is absent, which lowers the
  level the record reaches and never fails the run. `--no-sources` turns all
  three off.

### 🚦 Gates and judges

- A gate is deterministic. `add_gate` raises on `answer.grounded` and
  `robustness.multi_turn` instead of accepting a model-graded measure quietly,
  because a judge varies between runs and can be influenced by the system it
  grades.
- Level checks live in `superqode.gauge.levels` and mirror the published
  conformance suite, so a record SuperQode emits is judged by the rules a third
  party would apply.

### 📚 Documentation

- New guide: [Agent Quality Records](docs/advanced/agent-quality-record.md).
- New CLI reference: [`sq gauge`](docs/cli-reference/gauge-commands.md).

## [2.0.1] - 2026-09-02

A maintenance release covering the install experience and the OpenCode ACP
model picker.

### 📦 Easy Installation

- The one-line installer no longer prints the package manager's dependency
  wall. Several hundred resolved packages scrolling past read like a failure,
  so the installer now shows the SuperQode mark and a progress bar that reports
  the stage it has actually reached.
- Package manager output is captured to a log and printed in full when a step
  fails, so a real error is never hidden by the quieter presentation.
- `SUPERQODE_INSTALL_VERBOSE=1` streams everything as it happens.
- Colour and animation appear only when the output is a terminal. Piping the
  installer into a file or a CI log gives plain text, `NO_COLOR` is honoured,
  non-UTF8 locales get an ASCII progress bar, and narrow terminals get shorter
  captions and a compact wordmark.
- The installer closes with the SuperQode wordmark in the colours sampled from
  the product mark, then the commands to run.
- `SUPERQODE_EXTRAS` and `SUPERQODE_VERSION` behave exactly as before, and the
  progress line now names the version and extras being installed.

### 🔌 OpenCode ACP Model Loading Enhancements

- Fixed the model picker offering models OpenCode cannot run. Discovery padded
  the list from OpenCode's own models.dev cache, which carries the whole
  catalogue rather than what the installation will route, so selecting one of
  the added entries returned a provider error, an empty response or a rate
  limit on the first prompt. The OpenCode CLI is now the authority on which
  models exist, and the cache only fills in names, context windows and pricing.
- The picker lists every model OpenCode offers with the free ones first,
  instead of filtering to a free subset that could hide usable models or come
  back empty when pricing metadata was missing.
- The catalogue is fetched off the UI thread behind a placeholder frame. The
  ACP agent list no longer stays frozen on screen for a second or two before
  the picker replaces it.
- The background agent registry refresh no longer repaints over the model
  picker while a model is being chosen.
- Choosing a model now reports through a notification that clears itself rather
  than a dialog that waits for a keypress. The transcript still records it.
- When OpenCode reports no models at all, the picker offers OpenCode's
  configured default so the session can still start.

## [2.0.0] - 2026-09-02

SuperQode v2, the harness interoperability layer for coding agents. This
release marks the milestone rather than a code change: 2.0.0 ships the same
code as 0.2.120, and names what the 0.2.x line grew into. Everything below is
available on install.

### 🛰️ Agent2Agent

- A published Agent Card advertises JSON-RPC and HTTP+JSON across A2A 1.0 and
  0.3 from a single document, so one card registers on Gemini Enterprise,
  Microsoft Foundry and Bedrock AgentCore.
- A hosted agent runs at `a2a.superqode.dev`. Ask it which coding agent or
  harness fits a set of constraints and it answers from the Harness Hub with
  licence and setup detail. SuperQode's own harnesses are excluded from the
  ranking and the reply discloses the exclusion.
- Zero failures against the official A2A Technology Compatibility Kit
  maintained under the Linux Foundation: 100% of MUST and 100% of MAY
  requirements, 73 of 73 MUST exercised, 96.4% overall.
- Signed API keys carry a customer, a tier and an expiry, and verify with a
  signature check and a clock comparison rather than a database lookup.
- A remote bind serves the shortlist alone. Running a harness over the wire
  needs `--expose-harness`, a named `--spec` and a `--token`, so no repository
  leaves your machine by default.
- As a client, SuperQode reads OAuth, device code, client credentials, mutual
  TLS and API key schemes from a card, and ships an inspector and a conformance
  pack for debugging an integration you do not control.

### 🔌 Protocols

- **ACP** reaches 49 agents in the Hub. Codex, Claude, Copilot, Cursor, Grok,
  Antigravity, Prime Agent, Muse Code and Kiro connect on plans you already
  hold; OpenCode, Cline, OpenHands, Kimi Code, Qwen Code, Goose, Amp, Devin,
  Factory, Pi and fast-agent connect with a key or a local model.
- **UHP** is supported as a client, so a harness hosted elsewhere joins the
  switcher and the Hub and returns work through the same session, event and
  evidence model. Every submission carries an idempotency key.
- **MCP** tool servers attach to a harness under the same permissions and
  approvals as everything else.

### 🧭 Harness Hub

- 104 harnesses, 64 of them open source, each with runtime, provenance, licence
  and setup, in the terminal with `:hub` and on the web.
- The whole catalogue is available as a single JSON fetch for agents and
  scripts.

### 🧱 HarnessSpec

- One portable YAML file covers runtime, model policy, tools, memory, search,
  sandbox, approvals, workflow and evidence, versioned in your repository.
- Start from a wizard, a template, or what the repository already contains:
  `AGENTS.md`, `CLAUDE.md`, Cursor rules and Copilot instructions convert into
  an inspectable spec you own.
- A drift check confirms the harness that resolved is the one the spec
  declared, comparing runtime, sandbox, tools, shell and write stances and the
  evidence store, and exits non-zero so it can gate a pipeline.

### 📊 Evaluate and optimize

- **GEPA Omni** generates candidates, mines failures and selects on a Pareto
  frontier behind a sealed held-out gate.
- **HarnessBench** packs a manifest, a scorecard and drift checks so a result
  is reproducible from a different checkout.
- **SkillOpt** improves reusable skills and recipes under the same gates.
- Evaluation records behaviour and leaves the live spec alone. Candidates stay
  reviewable artifacts and reach production only when you promote them.

### 🧠 Memory

- Memory is a provider interface selected in configuration: a local store ships
  by default, with SpecMem, Mem0, Cognee and Supermemory as options. The
  harness declares which one it uses, so memory is part of the versioned
  artifact.

### 💻 Terminal and CLI

- A coding agent in its own right, in the terminal and from the command line,
  with a headless mode for CI.
- Durable sessions with compaction, forking, resume and a session tree.
- Approvals and permissions are policy. Execution runs on the local OS or in
  Docker, Podman, E2B, Daytona, Modal or Vercel sandboxes.
- **WorkOrders** give dependency-aware tasks isolated worktrees, bounded
  workers, crash recovery, acceptance checks and an explicit human decision
  before delivery.

### 🖥️ Models

- Local inference on Ollama, MLX, LM Studio, vLLM, SGLang, TGI, llama.cpp and
  DwarfStar, with an offline Airplane Mode.
- 45 providers in the built-in registry, hosted on your own key or local on
  your own machine.

### 📦 Install

- `curl -fsSL https://superqode.dev/install.sh | sh`, or
  `uv tool install superqode`. Python 3.12+, on macOS, Linux and Windows
  through WSL2. Apache-2.0 throughout.

## [0.2.120] - 2026-09-02

### Changed

- The OpenCode ACP picker lists free models from OpenCode's live catalog
  (CLI plus OpenCode's own models.dev cache). Paid models are omitted.
  The list opens at the top so free models are visible without scrolling
  up. Subscription ACP and `:connect acp` share this picker.

## [0.2.119] - 2026-09-02

### Changed

- Restored the OpenCode model picker from before 0.2.118. The loading
  frame that replaced the ACP catalog while models were fetched is
  removed.

## [0.2.118] - 2026-09-02

### Fixed

- Choosing OpenCode from `:connect acp` no longer leaves the ACP agent
  catalog on screen while `opencode models` runs. The list is replaced
  with a loading frame, models are fetched without blocking the UI, and
  a background catalog refresh cannot paint the registry back over the
  picker.

## [0.2.117] - 2026-09-02

### Fixed

- The A2A connect screen reads JSON-RPC 1.0 stream wrappers
  (`artifactUpdate`, `statusUpdate`, `task`). SendStreamingMessage to
  `a2a.superqode.dev` completed with no visible text because the parser
  only knew A2A 0.3 `kind: artifact-update` shapes.
- The completed-status event that restates the shortlist is no longer
  concatenated onto the artifact, so the same catalogue does not appear
  twice in one reply.

### Added

- Clear / new conversation on the A2A screen (`n`, Clear button) wipes
  the window and starts a new `contextId`.
- Copy button and `ctrl+y` push the last reply to the OS clipboard. The
  `y` binding was swallowed by the message field.
- Catalogue-only cards state that anonymous calls are a Hub shortlist,
  not a model, and that a real model chat needs a `SUPERQODE_API_KEY`
  from https://superqode.dev. That env var is accepted as the A2A client
  Bearer when the A2A-specific token vars are unset.
- Pushing a `v*` tag runs `.github/workflows/publish.yml`: it uploads
  that tag to PyPI with `PYPI_API_TOKEN` and opens the matching GitHub
  release. It does not run on ordinary commits.

### Changed

- Public documentation URLs now point at `https://docs.superqode.dev` rather
  than the GitHub Pages host. The Hub snapshot, README, PyPI metadata and the
  welcome interoperability line (`Local · ACP · MCP · A2A · UHP · BYOK`)
  follow that host.
- README Hub counts match the published catalog (104 harnesses, 64 open
  source). Quick start lists the four entry points. Docs home links the
  live A2A agent.

## [0.2.116] - 2026-09-02

### Fixed

- The public A2A client default is `https://a2a.superqode.dev`. It had been
  left on the Render pilot after the Cloud Run cutover, so `:connect a2a`
  with no URL talked to a second live agent.
- Agent Card discovery on the server answers `HEAD` and CORS preflight
  (`OPTIONS`). Registries probe with HEAD, and the SDK routes were GET-only,
  which made `HEAD /.well-known/agent-card.json` 404 on Cloud Run. `/health`
  now accepts HEAD as well.
- Shortlist reply metadata is camelCase (`superqodeSkill`,
  `superqodeShortlist`, `superqodeUnderstood`, and the nested shortlist
  fields). The harness path already used `superqodeSessionId`; the public
  skill did not, and a strict 1.0 client can reject snake_case keys
  anywhere in a response.

## [0.2.115] - 2026-08-31

### Added

- `superqode serve a2a --anonymous-per-minute`, `--keyed-per-minute` and
  `--global-per-day` expose the request ceilings that were previously fixed in
  code. Zero removes a ceiling. The A2A TCK sends several hundred requests and
  could not complete against the ten-per-minute anonymous default.
- `scripts/a2a_tck_sut.py` answers the message ids in the A2A TCK's
  `docs/SUT_REQUIREMENTS.md` with the replies its reference System Under Test
  returns. Those requirements sit outside the specification and a working agent
  fails them by doing real work. The script sits outside the installed package
  because replying to a fixture means changing behaviour according to a
  client-supplied message id, which a published agent must never do. A
  certification run calls no model and touches no repository.
- The Agent Card endpoint sends `Cache-Control`, `ETag` and `Last-Modified`,
  and answers a conditional request with `304 Not Modified` (specification
  section 8.6.1). `card_cache_max_age` sets the window and defaults to 300
  seconds.

- A `Dockerfile` at the repository root builds the public A2A endpoint for
  Cloud Run. It installs only the `a2a` extra, binds the port Cloud Run
  injects, and serves the Hub shortlist skill alone, because a remote bind
  without `--expose-harness` does not run harnesses. Task records are kept in
  memory, since the container filesystem is per-instance and does not survive a
  restart.

### Fixed

- Response metadata used `superqode_session_id`. The specification requires
  camelCase JSON field names (section 5.5), and a strict client rejects any
  snake_case key. It is now `superqodeSessionId`.
- A JSON-RPC request carrying a media type other than JSON returned
  `ParseError (-32700)`, which reports malformed JSON rather than a media type
  the endpoint does not accept. It now returns `ContentTypeNotSupportedError
  (-32005)`. A request with no `Content-Type` header is still accepted.
- The 0.3 discovery path `/.well-known/agent.json` was subject to the
  authentication and rate-limit path, unlike the 1.0 filename beside it. Both
  are now treated as card routes.
- Tests read the builtin model catalogue unless they ask for live data. A test
  that loaded models.dev data left it in a module global, so a later assertion
  about builtin metadata was answered from whatever catalogue the machine had
  fetched. The Z.AI GLM-5.2 pricing assertion failed in continuous integration
  for that reason while passing in isolation.

### Changed

- `superqode serve a2a` scores 100% MUST and 100% MAY against the official A2A
  TCK on JSONRPC and HTTP+JSON. See the provider documentation for scope and
  for how to reproduce the run.
- The hosted installer moved to `https://superqode.dev/install.sh`. The script
  itself is unchanged and still lives at `install/install.sh`. The README, the
  documentation and both copies of the script now quote the new address. The
  previous address remains served so existing links keep working.

## [0.2.114] - 2026-08-30

### Added

- `superqode connect a2a --header NAME:VALUE` sends extra request headers and
  stores them with the connection. Secrets in header names are redacted in
  inspect output.
- Inspect reports advertised `securitySchemes` and whether the card requires
  them.
- `superqode connect a2a --conformance --no-send` checks the card without
  sending a task.
- Agent Card discovery falls back to `/.well-known/agent.json` after a 404 on
  `agent-card.json`.
- Connect reads `APIKeySecurityScheme` from the card and names the header or
  query parameter to pass. Header keys are sent as headers; query keys are
  appended to request URLs. When the card does not also ask for HTTP Bearer,
  the token field is that key. HTTP Basic takes `--token` as `user:password`.
- When a card requires OAuth or OIDC, `connect a2a` reuses a stored access
  token, refreshes it, or uses client credentials. Otherwise it opens a
  browser using PKCE. The redirect URI is fixed at
  `http://localhost:19876/a2a/oauth/callback` and the callback port does not
  walk. Dynamic client registration posts to the authorization server, not
  the agent origin. Device code is used when there is no local display and
  the server advertises it. Tokens and the registered client sit under
  `~/.superqode/a2a-oauth/` and in the OS keyring when one is available.
  `--logout` deletes them and revokes them at the identity provider when the
  token response advertised `revocation_endpoint`. `--no-oauth` skips the
  browser but still uses a stored token or client credentials.
- `connect a2a --tls-cert` and `--tls-key` send a mutual TLS client
  certificate when the card advertises `mutualTLS`.
- Inspect redacts credential-shaped values in response bodies and secret
  query parameters in URLs.
- The `:connect` → Protocols → A2A screen (and `:connect a2a`) shows origin,
  credential, and purple chips for OAuth, Headers, mTLS, and Inspect. Send on
  that screen is the chat with the remote agent and keeps the same
  `contextId` thread. Cards that advertise streaming stream their replies.
  Skill examples fill the message box. Use saves the connection in place;
  Back returns. y copies the last reply, r resends, Esc stops a wait. A
  host that sits idle for 8s is named as possibly cold-starting. The main
  SuperQode prompt stays ACP or local. `:a2a call <name>` reaches a saved
  agent.
- `:connect a2a <url>` and `:a2a connect <url>` open the A2A screen with the
  origin filled in. `--inspect` and `--conformance` stay on the CLI.
  `:a2a list` and `:a2a call` read `~/.superqode/a2a.json` and send the saved
  credential, headers, and mTLS cert. CLI `--send` uses the same reply text
  as the TUI chat.

- ACP plan updates fill the pinned live plan panel. An agent's plan arrives in
  the protocol's own shape, so it now renders with per-task status icons and a
  done count instead of a one-line task count that scrolled away.
- The `:connect` splash prints the wordmark while the interface starts, so the
  terminal is never blank during launch. `SUPERQODE_NO_SPLASH=1` turns it off,
  and it stays silent when output is redirected.
- The status bar shows a refresh indicator while the models.dev and ACP
  registry catalogues update behind the first frame.

### Changed

- Getting started, the TUI command list, and the connection methods page name
  `:connect a2a` as the way to fetch an Agent Card. The A2A smoke-client
  example no longer exports a token as if one were required.
- The UHP connect screen uses readable text, does not prefill a default host,
  and opens on a bare `:connect uhp <url>`. The command palette and the
  theme, hub, and model pickers use the same black/purple surfaces as A2A.
  Clickable chrome uses an arrow, not an underline.
- `:connect` asks who should run the loop in friendlier copy. Existing agents
  lead with Codex, Claude Code, Copilot, Grok, and Devin. Detected sources
  are chips you can click. Protocols is **Reach a remote agent with
  protocols**. Gemini CLI is no longer a SuperQode connect route; Google's
  agent is Antigravity.
- The Harness Hub title matches the A2A/Connect chrome. Inspect stays on the
  Hub. Documentation URLs are not OSC-8 links. `ACTIVE` is purple. Filters are
  chips with `s`/`c`/`n` keys. Narrow terminals stack a short detail pane
  under the list instead of hiding it. Detected chips stay on `:connect`;
  they are not on the Hub.
  Plain `:hub` opens on Ready when this machine has a usable harness. SuperQode
  harnesses without a connected model show **needs a model** and **Choose
  model**, not a fake Ready/Use.
- Finished state changes are acknowledged in a modal rather than a toast. An
  agent connecting, a model becoming ready, and a failure now open a centred
  dialog that waits for Enter, Esc, or Close. A flow that announces more than
  once reuses the open dialog, so connecting an agent still costs one
  dismissal. Progress notes stay out of the way and do not ask to be
  acknowledged.
- Disconnect is offered whenever a harness, provider, or runtime is live, not
  only when a model is connected.
- `list_runtimes()` no longer runs vendor CLIs or imports optional SDKs to
  build its listing. Selecting a runtime used to run `agy --version`,
  `devin version`, and `devin auth status` first, which blocked the terminal
  for seconds. Pass `probe=True` for the deep status, which
  `superqode runtime list` and `harness drift` still do.
- The ACP agent picker paints from a short-lived catalogue snapshot and
  revalidates it in the background, so moving the highlight no longer re-reads
  every agent file and re-scans PATH. The highlight follows its agent by
  identity, so a newly installed agent cannot shift the selection onto a
  neighbour.
- The sidebar file search prunes ignored directories during the walk instead of
  filtering them afterwards.
- The five ACP model pickers share one commit path, and the picker box clears
  when a model is chosen.

### Fixed

- Clicking a row in an ACP model picker selects that model. The click was never
  recognised as a pick, so the terminal drag-selected the text instead.
- Typing a model number above five reaches that model instead of being sent to
  the agent as a prompt, and a typed number now wins over the highlighted row.
- Back from a protocol screen returns to the Protocols listing rather than the
  connect root, and the listing is interactive again. UHP had the same bug.
- Picker navigation keeps the highlighted row on screen for pickers whose rows
  are a single line.

## [0.2.113] - 2026-08-29

### Added

- `superqode connect a2a` fetches an Agent Card, reports the binding it will
  speak, and can send one message. The connection is saved at
  `~/.superqode/a2a.json`. Open cards need no token.
- `:connect a2a` opens a TUI screen for the agent origin and an optional
  Bearer, lists the skills on the card, and can send one test message. The
  same screen is on `:connect protocols` and on `:a2a connect` with no URL.
- `superqode connect a2a --inspect` prints the binding SuperQode chose, the
  interfaces it skipped, and the last HTTP request and response. The TUI
  screen keeps the same trace in an inspect pane. A card with no speakable
  interface lists each advertised binding and why it was skipped.
- `superqode connect a2a --conformance` runs four client checks against a
  card: fetch, shape, binding, and one task. It does not save the
  connection. The TUI screen exposes the same pack as Check. The pack says
  whether SuperQode can talk to the card, not whether the agent is
  A2A-spec complete.

### Changed

- An open A2A Agent Card advertises the Bearer scheme without
  `securityRequirements`. Host platforms that treat that field as mandatory
  can register with no credential. Requirements are set only when
  `allow_anonymous=False`.
- The public A2A smoke client runs without `SUPERQODE_A2A_TOKEN`. A token is
  still accepted when present.
- The A2A client speaks the first advertised interface it can: JSON-RPC 1.0,
  JSON-RPC 0.3, or HTTP+JSON 1.0. It no longer requires HTTP+JSON 1.0.

## [0.2.112] - 2026-08-25

### Added

- Headlong is indexed under Ecosystem watch. It is a weaker Hub case than
  jcode's, not the same one: no ACP server, MCP server, SDK, or task-runner
  API. `ada hello` is a one-shot observation sent into a standing mind that
  may not reply, not a task call with a result contract, which is why it
  reads stronger than ZCode's no-surface-at-all case but has no buildable
  route the way jcode does.

## [0.2.111] - 2026-08-25

### Added

- `superqode serve a2a --no-task-store` keeps A2A task records in memory. The
  SQLite task store exists so a client can reconnect and collect the result of
  a long task, which is worth nothing where responses are immediate and the
  filesystem does not survive a deploy. Writing it there also made the
  durability the documentation promised untrue on such a host.
- `docs/cli-reference/a2a-keys-commands.md` documents the `a2a-keys` group. It
  leads with the distinction between the single server-side signing secret and
  the many keys minted from it, because a key signed with a different secret
  fails verification and looks identical to a correct one.
- `SUPERQODE_A2A_KEY_SECRET` and `SUPERQODE_A2A_REVOKED_KEYS` are in the
  environment variable reference.

### Changed

- A2A has its own entry in the documentation navigation. It previously sat
  three levels down as the last item under Protocol Connections, below the
  agent and model catalogues, and is still listed there so the protocol
  inventory stays complete.
- The `SUPERQODE_A2A_TOKEN` reference no longer claims the token is required
  for non-loopback binding. That stopped being true when remote binds began
  serving the shortlist skill anonymously.

### Fixed

- `a2a-keys` is reachable from the terminal interface as `:a2a-keys`. The group
  shipped in 0.2.110 with a CLI entry point and no TUI counterpart, so typing
  it returned an unknown command.
- `scripts/check_published_agent_card.py` no longer fails a build when the
  icon host cannot be reached. A 404 or a non-image response is still a defect
  and still fails; a DNS failure or timeout says nothing about the card, and
  the card fetch beside it already tolerated the same condition.
- Developer machine paths no longer appear in tests or repository assets. One
  of them was a hardcoded fallback to a local install, which made a skip guard
  resolve differently on that machine than in CI.

## [0.2.110] - 2026-08-24

The release where the A2A surface became something you can hand to a customer.
It gains a skill that answers without a repository, per-customer API keys,
request limits, and a safety default that changes what a remote bind serves.

### Added

- A2A now serves JSON-RPC alongside HTTP+JSON, and answers A2A 0.3 as well as
  1.0. The Agent Card advertises all three interfaces with JSON-RPC first,
  because that is the default binding for A2A clients and the one host
  platforms document. Gemini Enterprise, Microsoft Foundry and Bedrock
  AgentCore all accept a 0.3 card, so a single published document now satisfies
  every registration path.
- A second skill, `harness-shortlist`, answers questions about which coding
  agents and harnesses to consider. It reads the curated Harness Hub, so it
  needs no repository, no sandbox and no model call for anonymous callers.
  SuperQode entries are held back from the ranking and disclosed separately,
  because published readiness is derived from integration level and would
  otherwise promote our own harnesses on every request.
- Per-customer API keys through `superqode a2a-keys`. A key is signed rather
  than stored, so verifying one is a signature check and a clock comparison
  with no lookup. Keys carry a customer, tier and expiry, and are revoked
  before expiry by adding their key id to `SUPERQODE_A2A_REVOKED_KEYS`. Nothing
  persists, which matters on a host whose filesystem does not survive a deploy.
- Request limits, held in memory, covering a per-caller window and a daily
  ceiling across every caller. A caller over its window receives `429` with
  `Retry-After`. Discovery and health are exempt, so a host platform polling
  the Agent Card cannot be throttled into a failed registration.
- Requests from keyed callers are read by a model before ranking, which turns
  a sentence such as "we can only use models we host ourselves" into
  constraints that substring matching cannot recover. The model is never sent
  the catalogue and never asked to name a harness, so it cannot introduce a
  claim the Hub does not record. A failed call falls back to the keyword
  parser, and the reply metadata carries `superqode_understood`.
- `scripts/check_published_agent_card.py`, run in CI, compares the published
  Agent Card against the checked-in artifact field by field and confirms that
  `iconUrl` resolves to an image. The discovery origin is a static host
  deployed separately from the A2A server, and nothing previously stopped the
  two from disagreeing.

### Changed

- **A remote bind now serves the shortlist skill only.** The harness skill is
  omitted from the Agent Card, and a request that names it is refused. A
  bearer token is shared by everyone holding it, so serving the harness
  remotely gave every holder the same working directory under whatever the
  bound spec permitted, and the default coding template permits shell access
  and writes with `sandbox: local`. To restore the previous behaviour, pass
  `--expose-harness` with both `--spec` and a token. Anyone running
  `serve a2a --allow-remote` today will see the harness skill disappear from
  their card after upgrading.
- A remote bind no longer requires a token when it serves the shortlist alone.
  Authentication is now required in proportion to what a deployment exposes,
  which is also what makes the agent registrable on platforms whose
  registration offers OAuth or nothing and has no field for a bearer token.
- The Agent Card version is a stable value in `superqode.a2a.server` and no
  longer follows the package version. A2A defines that field as the version of
  the agent, and deriving it from the package tied republication of the card to
  the release cadence. The running build is reported at `GET /health` as
  `superqode_version`.
- The exported Agent Card is serialised the way the server serves it. The
  previous protobuf conversion silently dropped the 0.3 discovery fields, so a
  published card promised less than the running server answered.
- HarnessBench records paths relative to its manifest. Absolute paths pinned a
  scorecard to one machine's directory layout, so a published result carried
  the operator's home directory and the same benchmark run from a different
  checkout produced a different fingerprint.

### Fixed

- The DeepAgents backend failed on every Google model with "Unable to infer
  model provider". LangChain names that provider `google_genai`, and SuperQode
  was passing its own provider id through unchanged. Vertex and Mistral had the
  same mismatch.

## [0.2.109] - 2026-08-22

### Added

- The UHP connect screen takes a token cap beside the server address, so a
  task refused for its budget can be fixed without leaving the terminal
  interface. 0.2.108 added the cap but exposed it only on
  `superqode connect uhp --max-output-tokens`, which left the TUI able to
  surface the failure and unable to correct it. The field prefills from the
  saved connection, and clearing it removes the cap.

## [0.2.108] - 2026-08-22

### Added

- `:connect` offers a fourth choice, **Connect to existing agent protocols**,
  for a coding loop that lives behind a wire rather than in a product you name.
  It lists Agent Client Protocol (ACP), Agent2Agent (A2A), and Unified Harness
  Protocol (UHP). MCP is deliberately absent: it extends whatever harness is
  running rather than owning a loop, so it stays on `:mcp`. A2A is discovery
  for now, because operations against a published agent card need a bearer
  token the card does not carry.
- The UHP row opens a screen that takes a server address, lists what the server
  advertises, and switches to the harness you pick, with a mouse or the
  keyboard. The address is prefilled with HarnessRouter Community Edition's
  Docker location, including the path prefix, so a local container needs no
  typing. Discovery runs in a worker, so a server that never answers cannot
  freeze the terminal.
- `superqode connect uhp --max-output-tokens N` caps the token budget for one
  task. Some providers check affordability against the budget a task reserves
  rather than what it uses, and refuse a large reservation outright, so a
  one-word prompt could fail with a number nobody chose. The cap is saved with
  the connection; `SUPERQODE_UHP_MAX_OUTPUT_TOKENS` sets it per shell. Without
  one, no budget is sent and the server's own default applies.

### Fixed

- Switching to a harness the server owns leaves the session able to send.
  0.2.107 stopped asking for a local model on those harnesses, and that prompt
  was also what connected the session, so `:harness switch uhp` went active
  and then refused every message with "Not connected".
- The UHP connect screen paints every surface. Textual gives `Input`,
  `OptionList`, `Button`, and `Footer` their own panels regardless of the
  screen background, so setting only the screen left grey widgets on black.

## [0.2.107] - 2026-08-22

### Fixed

- Switching to a harness the server owns no longer asks for a local model.
  `:harness switch uhp` fell through to the model step because a UHP harness
  declares no local model policy, so it collected a setting the run never
  used. A harness whose spec reports `policy_owner: server` now skips that
  step.
- The harness summary states where a remote harness gets its tools. Switching
  to a UHP harness reported "Tools: none, so it can discuss code but not
  change it", which describes what SuperQode contributes locally rather than
  what the harness can do. The remote agent has its own tools, so the row now
  reads "the server's, along with its sandbox and approvals".

## [0.2.106] - 2026-08-22

### Fixed

- A UHP task runs on the model the server's harness is configured with.
  `superqode harness run` defaults `--model`, and that default was being sent
  to the server, overriding the remote harness's own model with one the
  server had no integration for. The first task on a freshly connected server
  failed with a request for a provider serving a model the user never chose.
  Only an explicit `--model` on the command line now overrides the server;
  `SUPERQODE_MODEL` is a local default for SuperQode's own harnesses and no
  longer reaches a remote harness.

### Changed

- The `model.requested` event reports `(server default)` on a UHP run where
  the server chooses the model, rather than naming a model SuperQode did not
  send.
- The UHP guide states that the workspace belongs to the server. The harness
  runs in its own workspace inside the server and SuperQode does not upload
  local files, so a prompt about "this repository" describes the server's
  workspace. UHP's file input endpoint is not used yet.

## [0.2.105] - 2026-08-22

### Added

- A harness on a UHP server is now a normal SuperQode harness. Once
  `superqode connect uhp` has selected one, `uhp` appears in the harness
  switcher, the Hub, and the catalog, so `:harness switch uhp` and
  `superqode harness run uhp` work like any other route. The TUI and the
  harness kernel run backends rather than protocol adapters, so this adds a
  `uhp` runtime backend beside the existing protocol adapter.
- The `uhp` backend reports itself unavailable, with the command to run, until
  a server address and a harness id are both configured. Availability tracks
  configuration rather than an installed package.

### Fixed

- `:connect uhp` connects instead of only reporting an already-saved
  connection. `:connect uhp <url>` now reaches the UHP path; any argument
  previously cleared the profile lookup and the command fell through to the
  BYOK provider picker, which read `uhp` as a model provider.
- A UHP conversation continues between turns in the TUI. The harness backend
  runs outside the protocol controller, so nothing persisted the response id
  that threads a conversation; it is now stored per session under
  `.superqode/uhp/sessions/`. A first turn no longer fails on a resume that
  has nothing to resume.

## [0.2.104] - 2026-08-22

### Added

- SuperQode speaks the Unified Harness Protocol (UHP) `2026-08-11` as a
  client. `superqode connect uhp --base-url <url>` reads the server's
  discovery document, lists the harnesses it advertises, and selects one.
  A saved connection registers the `uhp` route, so
  `superqode harness run uhp` runs the task on the server and returns its
  work through the same session, event, and evidence model as a local
  harness. `:connect uhp` runs the same discovery from the TUI.
- `superqode.harness.uhp_client` is a standalone UHP client with no
  SuperQode types in its signatures: protocol discovery, harness listing and
  configuration, blocking and streaming task submission, session turns and
  files, file download, and response and session cancellation. Server errors
  raise the six typed classes the specification defines.
- `UHPHarnessProtocolAdapter` normalizes a UHP stream into the canonical
  event vocabulary, including text deltas, reasoning, tool calls and their
  results, and produced files as artifacts. It declares `steer` and
  `checkpoint` unsupported, because UHP has no operation for either.
- Adapters can report durable state through a new `session_state` hook. The
  protocol controller persists it after each turn, so a UHP conversation
  continues across a process restart instead of silently starting over.

### Fixed

- `harness protocol list` and `harness run` reject a UHP route that is not
  ready. A connection without a selected harness reports what to run rather
  than appearing available and failing during the task.
- `superqode connect uhp --harness <id>` exits non-zero and saves nothing
  when the server does not advertise that id, instead of reporting a
  connected server.

### Security

- The UHP connection at `~/.superqode/uhp.json` is created with owner-only
  permissions rather than being widened and then narrowed. A key supplied
  through `SUPERQODE_UHP_API_KEY` is never copied into that file, and
  stripping it does not discard a different key saved earlier with
  `--api-key`.
- Every UHP task submission carries an `Idempotency-Key`, so a retried
  request cannot start a second agent in the same workspace. Every request
  carries `UHP-Version`, so a server cannot silently answer at another
  version.
- A dropped stream no longer abandons a running task. SuperQode re-reads the
  response, which the specification makes the source of truth after a
  disconnect, and cancels the task explicitly when it is still running.

## [0.2.103] - 2026-08-21

### Changed

- Open and Closed harnesses are now the default connect layout. `:connect
  agents` lists Subscriptions, ACP, Open harnesses, and Closed harnesses
  instead of collapsing the last two into a single Other harnesses row. Open
  vs Closed is the harness licence, not the model family. `:connect
  other-harnesses` still works and opens the Open list, and
  `SUPERQODE_CONNECT_MENU=v1` or `"connect_menu": "v1"` in
  `~/.superqode/config.json` restores the previous layout.
- The Warp Agent row states why it stays an Ecosystem watch entry rather than
  an attach. Warp Agent's loop runs server-side and its open client is
  AGPL-3.0, so there is no component to embed and no protocol to speak.
  SuperQode will revisit an attach when an ACP surface or licence terms make
  one clean.

## [0.2.102] - 2026-08-19

### Added

- `:connect fx` attaches Vercel Labs' experimental fx agent over `fx acp`
  after a local `fx login`. The Subscriptions row spends the signed-in
  Vercel team's AI Gateway credits and strips a leftover
  `AI_GATEWAY_API_KEY` so the session cannot divert onto metered key
  billing. `:connect fx-key` on Open injects that Gateway key into the
  fx ACP child only, with no local model and no SuperQode BYOK picker.
  `:connect acp fx` remains available. `:fx`, `:fx login`, `:fx connect`,
  and `:fx status` are the TUI command surface.

## [0.2.101] - 2026-08-19

### Added

- `:connect kimi-code-key` connects instead of printing a setup card. It
  declared a Moonshot key, a BYOK provider, and a local list while sitting on
  the setup-card route, so none of that was reachable. It now attaches over ACP
  on an exported `MOONSHOT_API_KEY` or `KIMI_API_KEY`, and asks for a model
  otherwise.
- `:connect prime-agent-key` runs Prime Agent on the model you pick. Its
  `vendor-key-rpc` route was never implemented, so its declared provider lists
  were unreachable. A cloud provider's key now reaches the Prime process
  through its child environment, and a local pick is registered in Prime's own
  `models.json`, which is the mechanism Prime documents for custom
  OpenAI-compatible endpoints. Its local list is narrowed to the engines
  SuperQode can resolve a base URL for.

### Fixed

- Every attaching row reports whether its agent can actually start. 0.2.100
  added probes for Factory, Junie, Qoder, and Poolside, but the rest still fell
  through to a default that reports ready on any machine, so the list promised
  a connection that failed at the attach. The probe reads the command the ACP
  registry launches rather than the agent's name, because the two differ: Pi
  attaches through `pi-acp` and fast-agent through `uvx`.

## [0.2.100] - 2026-08-18

### Added

- Open rows that end in an ACP attach now connect instead of printing a setup
  card. `:connect opencode-key`, `:connect fast-agent`, and `:connect pi` ask
  for a key or local model and hand it to the agent's own loop.
  `:connect grok-key` and `:connect qwen-code-key` attach straight away when
  the harness's own key is already exported, and ask for a model otherwise.
  Credentials go to the agent process only, never into the SuperQode
  environment, and a key is passed only under a variable that is known to be
  read: the one the catalog records for that harness, or the provider's own
  documented variable for a model-agnostic agent. Picking a local endpoint that
  neither names still attaches the agent and says the model has to be set
  inside it.
- The model step hides a row that offers nothing. Grok Build's key is xAI's
  own, so its screen lists Local without an empty BYOK picker behind it.
- `:connect poolside-key` offers the local endpoint its row already promised.
  Poolside names the variable for a standalone endpoint, so it now takes the
  same attach path: the exported key connects directly, and a local pick sets
  `POOLSIDE_STANDALONE_BASE_URL`.
- Open and Closed rows show the harness licence, so `AGPL-3.0` and `MIT` are
  told apart in the picker. A licence SuperQode has not verified draws no
  badge rather than an empty one.

### Fixed

- Qoder and Poolside report whether their CLI is installed. Every other vendor
  row probes PATH, so those two claimed to be ready on any machine and then
  failed at the attach.
- A key-harness session is no longer dropped when the harness id differs from
  the catalog row id. The session recorded only the row id, while a harness
  switch answers in the harness namespace. Matching also stopped using a
  suffix test, which made a `my-tau` harness match `tau`.
- Six visible rows told the Hub nothing about themselves, so `:hub` and
  `hub list --openness` disagreed with the Open and Closed lists about the same
  harness. A test now requires every drawn row to state its openness in both
  places.

- `:connect muse-key` no longer answers `Unsupported external CLI profile`.
  The Closed key row shares Muse's `external-cli` connector, which matched only
  the account row by id, so `META_API_KEY` was never read. It now asks for the
  key and then states that Muse Code is run directly.
- Open rows are selectable from the shell. `--connect` and tab completion
  validate against the flat profile list, which carried the Closed catalog rows
  but not the Open ones, so `--connect droid-key` worked while
  `--connect tau` was rejected as an invalid choice.
- Vendor key rows find a key stored with `superqode auth login`. Only
  `droid-key` named its provider, so `poolside-key` skipped the credential
  store and asked for `POOLSIDE_API_KEY` again.
- The API Key Required card no longer recommends a login for a provider that
  does not exist. `login_id` was guessed from the variable name, so
  `junie-key` printed `superqode auth login jetbrains` and `qoder-key` printed
  `superqode auth login qoder`, both of which answer `Unknown provider`.
- `docs/assets/harness-hub.json` includes the Junie record. The published
  snapshot was exported before that profile landed, and a test now compares it
  against the generated index.

### Changed

- `connect_menu` is read once per config file rather than on every picker row,
  keyed by modification time and size so an edit still takes effect. The TUI
  and the flag now resolve `~/.superqode/config.json` through one helper.
- Connect helpers are called directly instead of through `getattr` probes.
  The indirection let a rename silently no-op at some call sites and fall back
  to inline state clearing at others.

## [0.2.99] - 2026-08-17

### Added

- Open and Closed connect lists for existing harnesses. Subscriptions stay
  sign-in plans; Open is OSI-licensed harnesses with a key or local model;
  Closed is proprietary harnesses with that vendor's key. `Other harnesses`
  remains the v1 label. Set `SUPERQODE_CONNECT_MENU=v2` to use the new
  categories, or `"connect_menu": "v2"` in `~/.superqode/config.json`.
- Visible Open rows for Tau, DeepSeek Harness, DeepAgents SDK, OpenCode,
  Prime Agent, jcode, Grok Build, Qwen Code, fast-agent, Pi, Goose, Cline,
  OpenHands, Mistral Vibe, Hermes Agent, Letta Code, Warp Agent, and Kimi Code.
- Visible Closed rows for Factory Droid, Junie, Muse Code, Qoder CLI,
  Poolside, and ZCode (inspect only).
- Letta Code (`:connect letta`) and Warp Agent CLI (`:connect warp`) as Open
  setup cards. Junie is on Subscriptions (`:connect junie`) and Closed
  (`:connect junie-key`).

### Fixed

- Selecting an Open/Closed setup-card row no longer crashes. The card used a
  missing theme color.
- Picker rows no longer emit OSC-8 `superqode://pick/` links, so terminals
  stop covering the list with a ⌘-click tooltip. The ↗ stays as the click cue;
  a click still selects the row by its `[n]` header.

## [0.2.98] - 2026-08-16

### Added

- Added support for Gemini 3.7 Flash (`gemini-3.7-flash`) in the Google BYOK catalog, default model constants, and TUI model pickers.
- Dynamic models.dev Gemini model discovery so newly fetched Gemini models from `models.dev` are preserved instead of filtered out.

### Improved

- Upgraded calm mode tool activity presentation in TUI:
  - Tool arguments (e.g. bash commands, file paths, search patterns) are preserved across execution so tool completion lines always show their target (e.g., `✓ run pytest...` or `✓ edit src/app.py`).
  - Clear checkmark (`✓`) and failure (`✗`) indicators replace repeating ambiguous `✷` symbols.
  - Live bottom status throbber displays active tool verb and target details (e.g., `⚡ Run: pytest tests/...` or `📄 Read: models.py…`).

## [0.2.97] - 2026-08-16

### Added

- First-party support for LangChain DeepAgents, through the two routes it
  actually ships as. `deepagents` is a selectable harness backed by the
  DeepAgents SDK, so the runtime adapter that already existed is now visible in
  `:hub`, in the harness picker, in `:connect other-harnesses`, and in
  `superqode hub list` instead of being reachable only by hand-writing a spec
  with `runtime.backend: deepagents`. `deepagents-code` connects the prebuilt
  `dcode` terminal coding agent over its own ACP server, placing it in the Hub
  next to Codex and Claude Code. `superqode harness init <name> --template
  deepagents` starts a repository-owned spec from the same preset.
- The Harness Hub can filter to open-source harnesses. Openness describes the
  harness implementation rather than SuperQode's route to it, so OpenCode over
  ACP, Codex as a vendor connection, DeepAgents as an optional runtime, and
  Aider on the ecosystem watchlist all answer the same question without leaving
  the category that explains how to connect them. Press `o` in `:hub`, or use
  `superqode hub list --openness open`. Records gained `openness`, `license`,
  and `repository` fields, taking the Hub index to schema 1.5.
- Openness resolves from four sources in precedence order: a license verified
  against the project's published metadata, the `open-source` tag already
  carried by the bundled ACP catalog, the `harness_openness` field already
  curated on vendor connection profiles, and SuperQode's own Apache-2.0 source.
  Anything none of them can answer stays blank and reads as "Not published".
  A source-available license is not reported as open source, and a repository's
  own HarnessSpec is never given a license SuperQode has no way to know.

### Fixed

- The DeepAgents backend could not drive a local Ollama model. It treated any
  colon in a model name as a provider separator, but Ollama writes its version
  tag that way, so `qwen3.5:2b` lost its prefix and LangChain reported
  `Unable to infer model provider`. Since SuperQode splits provider from model
  before a request reaches a backend, only an exact `<provider>:` prefix now
  counts as already qualified. Verified end to end against a live local model.

### Changed

- The welcome screen headline reads "THE HARNESS LAYER FOR CODING AGENTS",
  matching the README, the website, and the PyPI description. It was the last
  surface still saying "unified", so the product described itself one way on
  first launch and another way everywhere else. The narrow-terminal fallback
  drops to "THE HARNESS LAYER" for the same reason.
- Vendor rows on the Subscriptions screen are named for the product alone.
  `Codex subscription`, `Cursor subscription`, `Amp subscription`,
  `Grok subscription`, `Factory Droid subscription`, and `Kiro subscription`
  become `Codex`, `Cursor`, `Amp`, `Grok`, `Factory Droid`, and `Kiro`. Nine of
  the fifteen rows already read that way, so the screen was inconsistent, and
  the heading above them already says these are subscriptions. Profile ids and
  every `:connect <id>` command are unchanged. The plan-menu route `plan-grok`
  keeps the name `Grok subscription`, which now also removes a collision where
  two different profiles answered to the same label.
- The `deepagents` extra now requires `deepagents>=0.7.0,<0.8.0`. An
  out-of-range install reports a version problem naming the required range
  rather than claiming the package is missing.

## [0.2.96] - 2026-08-15

### Added

- `superqode harness drift` checks whether a harness does what its spec
  declares. `doctor` answers whether a harness can run; drift answers whether
  the harness that resolved is the one the spec described. Seven declarations
  are compared against what actually resolves: the runtime backend, the sandbox
  provider, every declared tool, the shell and write stances against the tools
  that need them, the event store behind declared observability, and whether a
  checks block promising to fail a run has any step to fail on. Exits non-zero
  on drift so it can gate a pipeline, with `--json` for automation and
  `:harness drift` in the terminal.
- Tools published by an MCP server are reported as supplied at run time rather
  than counted as drift, because a static check cannot see a server that has
  not connected yet.
- Aider, Crush, Plandex, and Roo Code are indexed in the Harness Hub under
  Ecosystem watch, taking the public catalog to 94 entries.

### Fixed

- A HarnessSpec declaring a tool that cannot be resolved was silently losing it.
  `ToolRegistry.filtered` keeps only the names that exist and drops the rest
  without complaint, so a typo removed a tool with no warning anywhere. Drift
  now reports it.

### Changed

- The Omnigent comparison page states where each project is stronger instead of
  declining to compare them. It covers the distinction between conformance
  benchmarking, which asks whether a harness is honest, and outcome
  benchmarking, which asks whether it is good.

## [0.2.95] - 2026-08-15

### Added

- The Harness Hub, a full-screen terminal browser for every harness SuperQode
  can run, opened with `:hub` or the `⚓ Hub` button in the top toolbar. It
  supports search, filters (Ready, Needs setup, Your harnesses, Coming soon),
  and a details pane covering runtime, provenance, continuity, declared tools,
  policies, installation and authentication steps, and the TUI and shell
  commands for each entry. Clicking a row selects and previews it; activating a
  harness requires the explicit Use button or Enter on the highlighted row, so
  browsing with a mouse never switches harness by accident.
- Every HarnessSpec entry also carries the commands that measure and improve
  it, shown as Evaluate and Optimize blocks beside the commands that run it.
  Vendor and ACP entries show neither, because the connected agent owns its own
  loop.
- `sq hub`, `sq hub list`, and `sq hub show` expose the same inventory to
  scripts and documentation builds. `--json` emits a versioned index and
  `--public` produces a publication-safe snapshot whose readiness is structural
  rather than measured on the exporting machine.
- `:activity` and focused result screens, so a consequential outcome no longer
  depends on the bottom of the transcript. Results remain revisitable for the
  session with their primary recovery or next-step action.
- Cursor, Amp, Muse Code, Prime Agent, Devin, Factory Droid, Kiro, and the GLM
  Coding Plan appear as vendor entries in the harness picker.
- ZCode and jcode are indexed under Ecosystem watch. Neither is runnable from
  SuperQode, and each entry states why: ZCode documents no ACP server, headless
  CLI, or external SDK, while jcode documents a headless `jcode run`, a
  TypeScript SDK, and a versioned harness API, so a route is buildable once one
  is implemented and tested.

### Fixed

- Streamed tool calls are merged back into whole calls. Providers that send a
  tool call's name and id in the first delta and then dribble the arguments
  JSON across later deltas (llama.cpp) produced one usable call plus a run of
  nameless ones, which executed, failed, and returned a null name that the
  server rejected outright. Deltas are now grouped by `index`, falling back to
  `id` and then to the previous append behaviour, so providers that send a
  finished call per chunk (Ollama, Gemini) are unaffected and parallel tool
  calls stay separate.
- Tool-call normalization preserves the streamed `index` and omits null `name`
  and `id` values instead of writing them into the message sent back to the
  provider.
- Opening the harness picker or the Hub no longer blocks the terminal for
  seconds. Checking whether one optional Python package was installed went
  through a probe of every runtime, which shelled out to each vendor CLI.

### Changed

- `:hub` opens the Harness Hub. Model search has the explicit name
  `:local search <model>`, with `:hub model <model>` kept as a migration alias.

### Added

- DeepSeek Harness runs as an optional harness backend
  (`runtime.backend: deepseek-harness`, installed with
  `uv tool install "superqode[deepseek-harness]"`). DeepSeek keeps ownership of
  its agent loop, tools, prompts, compaction, and sandbox; SuperQode launches
  the runtime and normalizes its JSON-RPC stream into harness events. The
  `deepseek-harness-sdk` distribution ships DeepSeek's compiled TypeScript
  runtime as a Python platform wheel, so the route needs no Node.js. The
  dependency is marked for the three platforms DeepSeek publishes wheels for
  (macOS arm64, Linux x86_64/aarch64) and reports as missing elsewhere.
- A `deepseek-harness` preset in the harness catalogue and
  `harness list-templates`, selectable from `:connect` under Other Harnesses or
  with `:harness switch deepseek-harness`. It needs no harness file and no
  Cordis composition, because the SDK injects DeepSeek's own bundled
  composition. `dsh` and `deepseek` resolve to the same preset, and
  `runtime.backend: dsh` keeps working.
- A connected local or OpenAI-compatible route is bridged onto the runtime's
  endpoint configuration, so connecting to `ollama/qwen3.5:9b` and switching to
  this harness runs on Ollama. The DeepSeek route name is preserved because the
  bundled composition registers only `deepseek-official`. Providers with their
  own wire format, such as Anthropic and Google, are left alone.

### Notes

- DeepSeek Harness executes its own tools, so SuperQode approval profiles do not
  gate them. Use `DSH_PERMISSION_MODE` for the control the runtime enforces. The
  preset defaults it to `workspace-write` and carries a selection warning.
- DeepSeek Harness is an upstream developer preview; the SDK pin
  (`>=0.1.0rc6,<0.2.0`) should move deliberately.

## [0.2.93] - 2026-08-12

### Added

- The Grok headless subscription runtime (`:runtime grok-cli`) now projects
  SuperQode allow/deny patterns onto Grok's `--allow`/`--deny` rule DSL when
  a permission manager is available (TUI PureMode, headless, and harness
  backend). Unknown globs are dropped rather than guessed.

### Changed

- Grok routes are named as four distinct products: Grok Build over ACP
  (`:connect grok`), the headless vendor loop (`:runtime grok-cli`), SuperQode
  harness on the plan (`:grok api`, the `grok-cli` provider), and xAI BYOK.
  Subscriptions still open ACP. The `grok-cli` runtime is print/CI only.
- The Grok subscription catalog prefers `~/.grok/models_cache.json` when it
  is a recent session cache, then the CLI chat-proxy `/models` endpoint, then
  `grok models`. The shipped fallback default is grok-4.6. `grok-build`
  remains a CLI alias. `:grok models` names the source it actually used.

### Fixed

- `:runtime grok-cli` now renders the full `grok -p --output-format
  streaming-json` stream: tool calls, tool results, plans, usage, errors,
  and spend fields on `end`. Previously only text, thought, and end survived,
  so Grok appeared to think and then answer with no tools. SIGINT/SIGTERM
  (exit 130/143) is cancelled, not failed.
- SuperQode `deny` maps to Grok `dontAsk`. The old `plan` mapping was a
  documented no-op. `ask` maps to Grok's classifier (`auto`) rather than
  `acceptEdits`. The first-turn notice says rules bind, not per-tool prompts.
- `:grok api` reads the current `~/.grok/auth.json` schema
  (`{issuer}::{client_id}` plus the legacy sign-in URL), prefers `expires_at`
  (hours, not a 7-day mtime guess), never copies `refresh_token`, and
  re-reads the CLI file only to refresh a snapshot that `:grok api` already
  imported. Status and models cannot silently re-import a token after
  `:grok api off`.
- `:grok status` no longer probes the live catalog on the TUI event loop.

## [0.2.92] - 2026-08-12

### Added

- The Docker and Monty execution profiles ship as built-in harness templates.
  `rlm-docker` and `rlm-monty` are selectable with `:harness switch`, so an
  isolated RLM kernel no longer requires hand-authoring a harness
  specification. Repository-owned specifications remain the way to tune the
  limits each profile enforces.

### Changed

- The RLM sandbox status names the profiles that exist rather than only the
  one in use, and `:rlm sandbox <profile>` points at the built-in template
  that selects it instead of describing a file to edit.
- The built-in RLM harness description names its host, Docker and Monty
  execution profiles.

### Fixed

- The missing-Monty error suggested an installation command that cannot reach
  a `uv tool` environment, which is how the documented installation path
  installs SuperQode.

## [0.2.91] - 2026-08-11

### Added

- The native RLM example now includes a checked-in Pydantic Monty HarnessSpec
  for restricted, read-only repository analysis with persistent Python context
  and bounded semantic subcalls.

### Changed

- The RLM example guide now separates Monty analysis from Docker coding and
  documents the public TUI commands for inspecting and managing resident RLM
  sessions without including recording-specific instructions.

## [0.2.90] - 2026-08-11

### Added

- Native RLM root sessions now run in a resident Python worker. The terminal
  can detach without cancelling the turn, then replay and follow the same
  command after reconnecting. One root worker owns the complete recursive
  agent tree and its global depth, child and parallelism limits.
- `:rlm status`, `:rlm attach`, `:rlm detach` and `:rlm stop` expose the
  resident lifecycle in the TUI. An RLM demo fixture documents the
  one-tool workflow, Docker profile and operational commands.

### Changed

- Product framing now describes SuperQode as the unified harness layer for
  coding agents. The README, documentation, package metadata, ACP listing and
  TUI distinguish SuperQode's open-source layer from the native, open-source,
  proprietary, local and hosted agents it can run or connect.
- Docker Python cells now enforce their configured deadline against the real
  in-container kernel process. A timed-out kernel is replaced and restores the
  last completed checkpoint. Kernel output and checkpoint payloads are bounded
  before crossing the runtime protocol.
- Semantic subcall usage and quota consumption persist beside the RLM session,
  so restarting a resident worker cannot reset host-enforced limits.
- Resident worker manifests contain only portable public configuration; live
  control-plane objects and private metadata never cross the process boundary.

### Fixed

- Provider failures in PiPy-backed harnesses now emit a visible protocol error
  instead of ending as an empty successful run.

## [0.2.89] - 2026-08-11

### Added

- Native RLM Python observations are bounded before entering the root model's
  history. Large values remain available when assigned in the persistent
  namespace and can be inspected through smaller slices.
- Detached Docker workers publish their real container identity. Session
  recovery verifies both the worker request and the live container before
  reattaching, and reports the child as interrupted when either cannot be
  verified.

### Changed

- Docker RLM sessions start without network access unless `allow_network` is
  explicitly enabled. Setting `allow_write: false` mounts the repository
  read-only, which also blocks direct Python writes that bypass `workspace`.
- RLM capability metadata, `:rlm help`, and `:rlm sandbox doctor` now report the
  implemented host, Docker, and Monty profiles rather than the original
  host-only state. Docker read, shell, and command rules are described as
  guardrails because unrestricted container Python can call `open` and
  `subprocess` directly.

### Fixed

- `context.read()` can no longer bypass context include, exclude, binary, or
  file-count policy by naming a repository path directly.
- A detached worker with zero remaining recursion depth no longer resets to the
  default depth of three.
- Failed and timed-out semantic subcalls count against the host-owned call
  quota, and `:rlm usage` measures the context policy configured for the active
  session.

## [0.2.88] - 2026-08-11

### Fixed

- Local models outside a hardcoded family allowlist were silently denied tool
  definitions, so an agentic request came back as prose describing the command
  the model would have run, with nothing executed. Tool gating now asks the
  running provider what a model supports, falls back to the model registry, and
  only withholds tools on an explicit denial. A model the runtime cannot
  describe is sent tools and allowed to fail loudly, because a false negative
  here is invisible while a false positive is a diagnosable server error.
  Ollama reports this through the capability list on `/api/show`; providers that
  forward tool definitions verbatim are recorded once, as providers, rather than
  as the models they happen to serve today.
  This affected every harness built on the shared runtime, including Core and
  Workbench. Harnesses with their own runtimes, such as RLM, PiPy and Tau, were
  never involved, and hosted models were never gated this way.
- `vllm`, `sglang` and `tgi` refused to probe tool support for any model whose
  name was unfamiliar, and reported the same guess in their model listings.
  These runtimes pass tool definitions through to the model, so the probe now
  runs and the listing reflects the server contract.

### Added

- `SUPERQODE_CAPABILITY_TIMEOUT` bounds how long a local runtime is given to
  answer a capability question. It defaults to 2 seconds, and a timeout leaves
  the model treated as tool-capable rather than silently downgraded.

## [0.2.87] - 2026-08-10

### Fixed

- The DwarfStar (ds4) model picker listed the same model twice. ds4-server
  advertises both `deepseek-v4-flash` and `deepseek-v4-pro` whatever shape the
  build actually loaded, stamping each entry with the loaded shape's name, so
  one of the two rows was a phantom pointing at weights that were not there.
  The reported name now resolves which shape is real. Aliases that only toggle
  thinking, such as `deepseek-chat` and the GLM and Laguna variants, share a
  name legitimately and are still listed in full.
- Models Ollama serves in its native non-GGUF format were degraded to a
  4096-token, tool-less, text-only listing. Their `/api/tags` entries carry
  empty family, size and quantization fields and no context length, so the
  name-based heuristics fell through to their defaults. Such entries are now
  filled in from `/api/show`, which reports the truth for any architecture.
  Self-describing GGUF entries are untouched and cost no extra request.
- `get_model_info()` guessed from the model name while holding the `/api/show`
  payload, so a model could list with its real context window and then resolve
  at 4096 tokens on connect. It now reads the declared capabilities and the
  architecture-scoped context length, with a Modelfile `num_ctx` taking
  precedence because that is what the server will apply.
- Tool-calling support was refused without being tested for any architecture
  missing from a hardcoded family allowlist, which no model released after that
  list was written could join. Ollama's declared capabilities are now
  authoritative, and the probe runs; the name heuristic remains the fallback
  for older Ollama builds that omit the field.

## [0.2.86] - 2026-08-10

### Added

- Semantic subcalls in the RLM Python namespace: `llm_query(prompt, context=...)`
  asks a model one bounded question about text the environment already holds,
  and `llm_query_batched(prompts)` runs several concurrently while preserving
  input order. Answers are handles with a compact representation, so a long
  answer stays in the environment as data instead of being copied into the root
  conversation. This is distinct from `rlm.run`, which starts a full child
  coding session.
- `:rlm usage` reports the costs the RLM layer owns: subcalls against their
  quota, child agents by status with their tokens and cost, and the size of the
  corpus in scope. It states that root conversation usage is reported by the
  harness rather than silently omitting it.
- A `context` object in the RLM Python namespace holding the repository as data:
  `len(context)` sizes the corpus from directory metadata without reading it,
  `select()` narrows a view without disturbing the original, and `chunk()`
  returns slices that carry their file, index and offsets so answers over chunks
  can be traced back to their source. Discovery respects `.gitignore` when git
  can answer and skips binaries, bounded by `context_*` keys under
  `runtime.config`. Under the `docker` profile the sandbox is served by the
  host, which reads the same bind-mounted files, so discovery and chunking have
  one implementation rather than two that can drift.
- Subcall limits are owned by the host rather than the namespace, since the
  model writes the Python that calls them: one shared quota per session covering
  both single calls and batches, plus batch size, concurrency, prompt and
  response size, timeout, token budget and a model allowlist, configured under
  `runtime.config` with `subcall_*` keys. Subcall usage is accounted separately
  from root and child-agent usage. Under the `docker` profile the query leaves
  the boundary because provider credentials never enter it, and the host
  enforces the same quota.

- A `monty` sandbox profile, the research and evaluation tier, running the
  persistent interpreter inside Monty: no subprocess, no real filesystem and no
  third-party imports. Persistent Python state, `context`, `llm_query` and
  `workspace.read` all work, while `shell.run`, `workspace.write` and
  `workspace.edit` refuse by name with the reason. Completion gates refuse
  rather than escaping to the host, since a gate outside the profile would
  verify the wrong machine, and recursion is absent rather than half-wired
  because Monty has no processes. Checkpoints are Monty snapshots, so restoring
  one never has the host deserialize anything. Needs `superqode[monty]`.
- The built-in `rlm` harness is now named as the production recursive route in
  the README, the harness catalogue and the RLM routes comparison, which
  previously described three routes without mentioning it at all. RLM Code is
  described by the job it is better at, research and evaluation, rather than as
  a competing coding harness, and stays available and addressable exactly as
  before.
- `size()` on context, chunks and subcall responses, which behaves identically
  under every profile. Monty does not dispatch `len()` to a user class, so code
  meant to run everywhere uses `size()` instead.

### Fixed

- The tools catalog listed the Monty tool as `monty_python_repl`; it registers
  as `python_repl`. The inventory check that would have caught this only runs
  when the optional dependency is installed.
- The Monty `python_repl` tool works again. `pydantic-monty` changed shape:
  `Monty` is now a worker-pool context manager rather than something
  constructed with the code, so every call raised
  `Monty.__new__() takes 0 positional arguments`. The tool now uses
  `Monty()`, `checkout()` and `feed_run()`, and the optional dependency floor
  moves to the version that API exists in. The break was invisible because
  those tests skip whenever the optional dependency is absent, which is the
  default.

## [0.2.85] - 2026-08-10

### Added

- The native RLM harness is addressable from the connect flow with
  `:connect harness-rlm`, listed directly after Core.
- The RLM kernel honours a sandbox profile resolved from `runtime.config` over
  the harness execution policy. `workspace` and `shell` enforce read, write and
  shell permissions, a command allowlist, compound-command rules and an
  environment allowlist. Child agents inherit the profile, and it travels in the
  detached worker request so a child rebuilds it in its own process. These are
  guardrails against mistakes, not isolation: unrestricted Python can still
  reach the host, so `host` remains the only profile this build runs and
  requesting another refuses to start the session instead of silently
  downgrading it.
- `:rlm sandbox` reports the active boundary and `:rlm sandbox doctor` probes
  for Docker.
- A `docker` sandbox profile that runs the persistent Python interpreter inside
  a container instead of in the SuperQode process. One container per root
  session with a separate kernel per agent, the repository bind-mounted, the
  kernel server mounted read-only, non-root with a read-only root filesystem,
  all capabilities dropped, `no-new-privileges`, memory, CPU and process limits,
  no Docker socket, no host environment beyond `env_allowlist`, and networking
  off unless the profile allows it. Completion gates run inside the same
  boundary, checkpoints are written and restored only inside it so the host
  never unpickles sandbox state, and `rlm.run` reaches the supervisor over the
  kernel channel so provider credentials and recursion limits stay on the host.
  Reopening a session reattaches to its container by label and restores each
  kernel before the first execution.
- Explicit `WorkerIdentity`, `SandboxIdentity` and `KernelIdentity` records. A
  host worker and the sandbox owning its Python kernel fail independently, so
  recovery now asks the subsystem that owns an execution whether it survived
  rather than trusting a process id. Journals written before this release
  recover unchanged and need no migration.

### Fixed

- Harnesses that execute on the host now state their permissions on every
  activation route. The warning was attached to the harness picker only, so
  `:harness switch` and the new `:connect harness-*` rows activated RLM, PiPy
  and Prime Agent Python without repeating it.

## [0.2.84] - 2026-08-09

### Added

- A first-party `rlm` harness with exactly one model-facing tool: a persistent
  Python environment. Repository reads, searches, edits and commands are
  performed through Python objects rather than separate model tool schemas.
- Native RLM Harness Protocol streaming, process-lifetime Python state,
  workspace-scoped JSONL sessions, TUI/catalog selection, explicit host
  permission warnings, and independent state under `~/.superqode/rlm/`.
- Live child RLM sessions created through `rlm.run()` and `rlm.run_batch()`,
  with parent/child ancestry, handles, bounded parallelism and recursion,
  follow-up messages, steering, waiting, cancellation, deletion, Harness
  Protocol lifecycle evidence, and `:rlm` TUI commands.
- Durable RLM child journals recover completed results and mark unfinished work
  as interrupted after a process restart. Persisted goals and bounded
  autonomous completion gates can retry a native RLM turn from real host
  verification while preserving `python` as the only model-facing tool.
- Automatic RLM kernel checkpoints restore independently serializable Python
  variables after restart while safely skipping live handles, modules, locks
  and corrupt values that cannot cross a process boundary.
- Real-provider child RLMs run in detached Python workers with atomic request,
  result and control files. Supervisor journals reattach live workers after a
  TUI restart, validate worker identity before trusting a PID, preserve global
  recursion depth and model overrides, and route follow-up, steer and cancel
  operations across the process boundary.

## [0.2.83] - 2026-08-08

### Changed

- The Prime Agent subscription entry and `:prime connect` now use
  `prime-agent-python-client` over native RPC. The independent ACP route
  remains available with `:connect acp prime-agent`.
- Prime Agent Python RPC sessions show a `PY RPC` badge in the TUI and preserve
  pinned model, goal, autonomous-gate, and recursion-depth launch settings.

### Fixed

- `superqode --harness prime-agent.yaml` now connects the selected HarnessSpec
  before the first TUI prompt instead of reporting `Not connected`.
- `:harness switch ./prime-agent.yaml` now activates the Python RPC backend
  immediately rather than routing the spec's provider/model through BYOK.

## [0.2.82] - 2026-08-08

### Changed

- SuperQode now requires `prime-agent-python-client` 0.2.x, bringing the
  hardened Python RPC lifecycle, cancellation, capability, event-helper, and
  structured-logging APIs into the Prime Agent harness integration.
- Release metadata is aligned at 0.2.82 after the invalid 0.2.81 tag was
  rejected by the release tag gate.

## [0.2.80] - 2026-08-08

### Fixed

- `superqode harness run --stream` prints normalized `model_delta` output from
  the Prime Agent RPC backend and other rich streaming backends. The command
  previously rendered only the legacy `delta` event name, so a successful live
  Prime run appeared as a blank line.

## [0.2.79] - 2026-08-08

### Added

- The independently reusable
  [`prime-agent-python-client`](https://github.com/SuperagenticAI/prime-agent-python-client),
  consumed by SuperQode as a published dependency, provides a native async
  Python host for Prime Agent RPC mode with strict JSONL
  framing, correlated requests, typed high-level session operations, streamed
  events, UI responses, bounded diagnostics, version compatibility metadata,
  cancellation, and robust subprocess shutdown.
- A `prime-agent` HarnessSpec backend that makes the RPC client available to
  SuperQode's CLI/TUI and normalizes Prime model, reasoning, tool, lifecycle,
  usage, and error events without discarding their original payloads.

### Fixed

- ACP clients retain Prime Agent's `session_info_update` metadata so downstream
  consumers can observe the session identity and Prime-specific capabilities.

## [0.2.78] - 2026-08-07

### Fixed

- The vendor model picker keeps the highlighted row on screen and accepts a
  click anywhere on the row. Both were fine for a vendor with a handful of
  models and broke on a longer catalog.
- ACP sessions report the connected agent as the active harness in the status
  bar instead of the native profile.

### Added

- `:prime local` registers the local model servers SuperQode can see with Prime
  Agent, leaving providers it did not discover untouched.
- `:prime login` hands the terminal to Prime Agent for its own sign-in.
- `:prime models` opens the model picker, and `:prime model <provider/id>` sets
  one directly.

## [0.2.77] - 2026-08-07

Fixes the Prime Agent connection shipped in 0.2.76. Connecting without first
choosing a model launched the agent with a model literally named `auto`, which
sent the session to a provider the user had never selected and failed on a
missing key. Prime Agent also now appears in the Subscriptions group of
`:connect`, because what its login buys is a model on a plan you already pay
for.

### Fixed

- Prime Agent connects when no model has been chosen. `auto` is SuperQode's
  internal marker for "no model selected", and the Prime route forwarded it as
  a real model id, so every default connection ran
  `prime-agent --mode acp --model auto` and reported "No API key found" for
  whichever provider Prime resolved that against. The marker now resolves to
  unset in `split_selector`, so a bare `:prime connect` starts Prime on its own
  default and a pinned selection is still honored. `default` and `none` are
  treated the same way, and a provider with an unset model keeps the provider.

### Added

- Prime Agent is listed under `:connect` in Subscriptions alongside Codex,
  Cursor, Muse Code and Grok. It reaches the same ACP route as `:prime connect`,
  and readiness detects the binary together with any credential, whether that is
  Prime's own auth file, a provider key in the environment, or a local provider
  in `models.json`.
- Documentation states that this login cannot be run from SuperQode. Prime Agent
  has no `login` subcommand and exposes `/login` only inside its own interactive
  terminal, so the flow is to run `prime-agent`, sign in there, and return.
  SuperQode then detects the stored credential.

### Notes

- Prime Agent is deliberately excluded from the subscription key-stripping
  policy. That policy exists for vendors like Muse Code, where an environment
  key silently overrides an account session. Prime Agent's auth file takes
  priority over environment variables, so there is no billing diversion to
  prevent, and stripping keys would break its documented environment-key route.

## [0.2.76] - 2026-08-07

Prime Intellect's Prime Agent is a supported coding agent. It connects over ACP
with no adapter, and `:prime` gives it the same command surface the other vendor
agents have. Prime Agent is a Recursive Language Model harness: a persistent
IPython kernel is the model's only tool, and sub-agents are spawned from code.
It joins RLM Code and the recursive tools as a third RLM route, with different
tradeoffs rather than as a replacement for either.

### Added

- Prime Intellect's [Prime Agent](https://github.com/PrimeIntellect-ai/prime-agent)
  is a connectable ACP agent. It ships in the agent catalog as
  `prime-agent --mode acp`, so `:connect acp prime-agent` and the agent picker
  reach it without an adapter. Prime Agent is an RLM harness whose only
  model-facing tool is a persistent IPython kernel.
- `:prime` command surface: `connect`, `models [search]`, `model`, `status`,
  `login` and `help`, with `:prime-agent` as an alias. `:prime models` reads the
  installed CLI's catalog and groups it by provider; `:prime status` reports the
  binary, version, which provider logins exist, and any local providers, without
  reading credentials.
- `:prime model` pins a selection and reconnects. Prime Agent fixes its model at
  process startup and advertises no `availableModels` over ACP, so the selection
  travels as `--provider` and `--model` launch arguments rather than through
  `session/set_model`.
- `:prime agents` shows Prime's live sessions with the RLM subagent tree,
  indented by recursion depth. `:prime schedule`, `:prime packages`,
  `:prime doctor` and `:prime update` cover the rest of its background surface.
- `:prime depth`, `:prime goal` and `:prime autonomous` pin the RLM settings
  Prime only accepts at process start. Goal and autonomous become launch
  arguments; depth has no flag and is passed as `RLM_MAX_DEPTH` on the agent
  process. `:prime depth 0` disables recursion, which drops the sub-agent
  instructions from Prime's system prompt.
- ACP connections accept per-agent environment overrides, so a setting an agent
  reads only at startup no longer requires changing SuperQode's own environment.
  The value is part of the client cache key, so changing it starts a fresh
  process instead of reusing one launched with the previous value.
- Prime Agent provider documentation covering install, authentication, GitHub
  Copilot model entitlement, local Ollama models that need no API key, the
  unsandboxed execution model, and how the route compares with RLM Code and the
  recursive tools.
- RLM routes comparison covering recursion model, context strategy, execution
  safety, self-modification and instrumentation across RLM Code, Prime Agent and
  the recursive tools.

### Fixed

- ACP JSON-RPC errors keep the detail the agent supplied. Only `error.message`
  was surfaced, so an agent reporting "No API key found for the selected model"
  in `error.data.details` reached the user as "Internal error". Every ACP agent
  benefits.
- `ACPStats.stop_reason` is populated. The field existed but was never assigned,
  so callers reading stats saw an empty string even after a clean `end_turn`.

## [0.2.75] - 2026-08-07

Meta's Muse Code is a supported connection. It sits under `:connect` →
Subscriptions alongside Codex, Cursor and Copilot, and SuperQode reads the
credential Muse already stores rather than managing Meta's authentication
itself.

### Added

- Muse Code connection profile, reachable as `:connect muse` or from the
  Subscriptions screen. Muse Code 0.1.0 exposes no ACP server, so it connects
  as an external CLI: SuperQode reports what is installed and signed in, and
  hands off to `muse` rather than claiming to drive its tool loop.
- `:muse` reports readiness (`:muse status` is the same screen), and
  `:muse login` runs Meta's own `muse login`. Sign-in is detected first, so an
  existing session is never disturbed, and the browser only opens after an
  explicit confirmation.
- Readiness distinguishes owning Muse Code from being able to run it. The
  binary alone files it as one step away; a credential is either a stored
  `muse login` session or `META_API_KEY`.
- `META_API_KEY` is registered with the subscription billing policy. Muse
  reads it ahead of any account login, so a key left in the environment
  silently moves an account session onto per-token billing, and SuperQode now
  says so. `META_MODEL_API_KEY` is deliberately excluded: it belongs to the
  `meta` BYOK provider, which Muse never reads.
- Muse's credential store is resolved the way Muse resolves it, through
  `MUSE_AUTH_PATH` and `XDG_CONFIG_HOME` before `~/.config`. Reading only the
  last of those reported a signed-in user as unauthenticated.

### Notes

- Meta requires a payment method before a Muse session survives. Without one,
  Muse removes the credential it just stored and signs the user back out on
  the next run, which reads as a login that silently did nothing. The connect
  screen states this up front rather than leaving it to be discovered.
- Muse Code ships for macOS and Linux, so the profile reports as unavailable
  on Windows instead of offering an installer that cannot run there.
- SuperQode never implements Meta's OAuth and never copies a Muse token. The
  vendor CLI owns its credential store throughout.

### Changed

- Connect screens open on a clean view for every transition, back returns to
  the list a choice was made from, and picker rows carry a clickable arrow.

## [0.2.74] - 2026-08-05

SuperQode runs on native Windows. Every change is guarded by a platform check,
so the POSIX code paths are the ones that already shipped: no macOS or Linux
behaviour changes in this release.

### Fixed

- SuperQode did not start at all on native Windows. `superqode.main` imports
  the WorkOrder queue, which imported `fcntl` at module scope, so every
  command including `--help` failed with `ModuleNotFoundError: No module named
  'fcntl'`. The import is now guarded, as are the POSIX-only `pty`, `termios`
  and `fcntl` imports in the TUI slash commands and the PTY shell widget.
- Advisory file locking works on Windows through `msvcrt.locking`. This covers
  the WorkOrder worker lock, the channels daemon lock, WorkOrder integration
  and harness promotion. Integration previously refused to run on Windows and
  promotion silently skipped locking.
- `os.uname()` in the subscription login flow raised `AttributeError` on
  Windows. It now reads `sys.platform`.
- Stopping a local model server used `os.killpg` and `signal.SIGKILL`, neither
  of which exists on Windows.
- The PiPy bash tool ran `/bin/bash -c`, which does not exist on Windows. The
  default now falls back to the platform command processor. An explicitly
  passed shell still wins.

### Known limitations

- The embedded PTY shell widget needs `pty.openpty()` and `os.fork()`, so it
  is unavailable on Windows and reports that rather than failing obscurely.
  Run shell commands with the `>` prefix, or use WSL for an inline terminal.
- The `curl | sh` installer remains POSIX only. Install with uv on Windows.

## [0.2.73b1] - 2026-08-05

Pre-release used to validate the Windows fixes above on a real Windows machine
before they reached the stable channel. Same changes as 0.2.74.

## [0.2.72] - 2026-08-05

### Added

- Once a session is running, the bar under the prompt offers what to do with
  it: `:memory`, `:eval`, `:skills` and `:harness`, all clickable. Evaluating
  and optimising had no entry point anywhere in the TUI.
- Clickable text is purple, so a link is distinguishable from ordinary text.
  Controls that end something keep their own colour.
- The SuperQode wordmark goes home when clicked, the way a site logo does.

### Fixed

- Clicking a row in a provider or model picker typed its number into the
  prompt box instead of selecting it. Those pickers buffer typed digits so
  multi-digit indexes can be entered, and clicks were being buffered too.
- The Copilot models row connected through the legacy BYOK route, which lists
  what the catalogue believes Copilot offers in general rather than what a
  plan may use. Both Copilot rows now ask the signed-in account.

### Changed

- The home screen drops the next-step block and the keyboard list. The prompt
  placeholder names the first command and the bar under it carries the same
  commands as controls, so the home screen was repeating its own chrome.

## [0.2.71] - 2026-08-05

### Fixed

- The Copilot models row in the subscription menu connected through the legacy
  BYOK route, which lists what models.dev believes Copilot offers in general
  rather than what a plan may actually use. Both Copilot rows now take the
  vendor route, which asks the signed-in account.

### Changed

- Once a session is running, the bar under the prompt offers what to do with
  it: `:memory`, `:eval`, `:skills` and `:harness`, all clickable. Evaluating
  and optimising had no entry point anywhere in the TUI. The bar keeps
  offering only `:connect` until something is connected, and trims from the
  middle on a narrow terminal so the way out and `:help` always survive.
- The home screen is the product and one line on how to drive it. The next
  step block and the keyboard list left it: the prompt placeholder names the
  first command and the bar under it carries them as clickable controls, so
  the home screen was repeating its own chrome.
- The SuperQode wordmark in the status bar goes home when clicked, the way a
  site logo does.
- TUI update. Connect, disconnect, back and exit are controls in the status
  bar, picker rows are clickable across their width with a click dot to aim
  at, long lists keep a uniform two-line rhythm, and the home screen and
  prompt box were tidied. Session commands are offered as `:compact`,
  `:fork`, `:tree`, `:resume` and `:sessions`; the slash forms still run.

## [0.2.70] - 2026-08-04

### Added

- Connect/disconnect and exit controls lead the status bar, where a browser
  puts its toolbar, with the identity, model and session state following.
  Clicking either during a run asks before cancelling it; neither asks when the
  agent is idle. On a crowded row the labels shorten and then the controls
  drop, session control last.
- Session commands are offered with a colon only: `:compact`, `:fork`,
  `:tree`, `:resume` and `:sessions`. The slash forms still run, but they are
  no longer suggested, because `/` opens a search in Vim mode and the same
  word meant two things depending on the mode.
- Every option in a picker carries a click dot in a fixed column, so there is
  somewhere deliberate to aim rather than a row to discover. The whole row
  still works. The provider list keeps its own status glyphs instead, where a
  second circle would be ambiguous.
- The hints bar sits tight under the prompt and carries connect/disconnect,
  home and help. Mode, harness, work and memory left it, and every remaining
  entry is clickable; previously mode, work and memory silently ignored clicks
  while their neighbours did not.
- The home screen says both input styles work in one line, and the
  `:home`/`:explore` reminder is gone: both are reachable from the bar under
  the prompt, so repeating them on the home screen was noise.
- The mode and Vim badges no longer render as filled colour blocks. Reverse
  video reads as an alert; the row already uses colour to carry state.
- Browser-style back. Screens record where the user came from, and a `← Back`
  control appears in the status bar while there is somewhere to return to.
  Unlike Esc, which follows a screen's declared parent, this walks the path
  actually taken.
- Picker rows are clickable across their whole width. Long lists keep a uniform two-line rhythm:
  only the highlighted row spends more than one line on its description.
- The hints bar and the status bar connection are clickable. The connection
  slot shows `:connect` when nothing is connected and `:disconnect` once
  something is, so ending a session is as findable as starting one. Clicking
  `:disconnect` during a run asks before cancelling it; typing the command is
  unchanged. The connected home screen offers `:disconnect` too.
- The home screen mentions Vim mode, which was only discoverable from the docs.
- `:pipy` command surface for the PiPy harness, alongside `:tau`, `:agy` and the
  rest: `:pipy help`, `session`, `compact`, `tree`, `fork`, `resume`, `new`,
  `name`, `model`, `export`, `skill` and `prompt`. The catalogue, the help text
  and the completions are all generated from PiPy's own declared command table,
  so they cannot drift apart. `:pi` is an alias. `:pipy export` writes beside the session rather
  than into the working directory.

### Changed

- The `:connect` pickers show every option's description, not only the
  highlighted one, so the choices can be compared without arrowing through
  them. The highlighted row is marked `← SELECTED` again, alongside the arrow.
- Picker numbers are right-aligned, so a list running past `[9]` keeps its
  labels in one column.

### Fixed

- PiPy started a new session on every turn, so a conversation lost its history
  one prompt at a time while the catalog advertised exact resume. The kernel
  builds a fresh backend per request, and nothing in the request carried a
  session path, so every turn fell through to creating a session. A SuperQode
  session id now maps to its PiPy session on disk.
- Long descriptions in the `:connect` pickers wrapped back to column zero,
  where they collided with the next row. They now hang-indent under the row
  they belong to, wrapped to the width of the conversation log rather than the
  terminal.
- `LICENSE` was missing the Apache appendix, so no copyright holder was named
  in it. The boilerplate is now present and filled in.
- `LICENSE` and `NOTICE` are declared through `license-files` instead of
  relying on setuptools' default glob, so the MIT attribution that
  `superqode.pipy` requires cannot silently stop shipping.
- The PiPy lazy-import test ran its subprocess without the parent's
  `sys.path`, so on a checkout with no install it failed with
  `ModuleNotFoundError` and read as a litellm regression. It now passes the
  path through and fails with a message naming the real cause.

## [0.2.69] - 2026-08-03

### Added

- **PiPy harness** - a native Python harness inspired by
  [pi](https://github.com/earendil-works/pi): event-first agent loop with
  parallel tool execution, mid-run steering, an append-only session tree, and
  pi's tool surface and prompt shape. Select it with `--harness pipy` (aliases
  `pi`, `pi-python`) or from the TUI harness picker.
- PiPy sessions are byte-compatible with pi's version 3 JSONL format and are
  stored separately under `~/.superqode/pipy/sessions/`, so switching harnesses
  never disturbs another harness's history. PiPy also reads an existing
  repository's `.pi/skills`, `.pi/prompts`, `AGENTS.md` and `CLAUDE.md`, and
  never writes to `~/.pi/`.
- `SUPERQODE_PIPY_DIR` and `SUPERQODE_PIPY_SESSION_DIR` relocate PiPy state.
- `SUPERQODE_PURE_PERMISSIONS_HEADLESS` gates unattended runs of a harness that
  has no approvals or sandbox.

### Changed

- PiPy runs tools with the permissions of the process, with no approval
  prompts, no sandbox and no network policy, matching pi. This is the opposite
  posture to every other native harness, so the harness picker warns before it
  is selected. `core` remains the default harness and is unchanged.

### Documentation

- [PiPy](docs/advanced/pipy.md) covers the permission posture, session layout,
  switch behaviour and commands.

## [0.2.68] - 2026-08-01

### Added

- **A2A 1.0 harness server** - `superqode serve a2a` exposes a versioned
  HarnessSpec over the official A2A HTTP+JSON protocol (discovery Agent Card,
  tasks, streaming, cancellation, subscriptions, and bearer auth).
- **Durable A2A task store** - Completed A2A task records use the SDK SQLite
  `DatabaseTaskStore` (`--task-store`), separate from SuperQode harness evidence
  (`--harness-store` / `--store`).
- **Path-aware A2A client** - Discovery routes operations to the Agent Card
  `supportedInterfaces` URL, including path-prefixed deployments such as
  `/superqode/a2a`.
- **Agent Card export** - `--export-agent-card` writes the exact runtime card
  for static publication; the checked-in publication artifact lives under
  `examples/a2a/`.
- **Experimental QM packaging** - Copy-ready tool/skill bootstrap for YC QM
  agent computers, plus an independent TypeScript A2A interop client under
  `examples/qm-deployment-layer/`.

### Fixed

- **A2A interface URL routing** - Clients no longer post to the discovery origin
  when the card advertises a different operational path.
- **Agent Card product metadata** - Runtime skill and bearer text stay aligned
  with the public SuperQode card (product-facing skill name/description).
- **Node interop test skip** - The TypeScript A2A client test requires Node 22+
  for native type stripping instead of failing on older Node.

### Documentation

- **A2A provider guide** - Public preview status, durability model, publishing
  workflow, and experimental multiplayer-computer packaging notes.
- **`SUPERQODE_A2A_TOKEN`** - Documented for remote A2A binding and operation
  auth.

## [0.2.67] - 2026-08-01

### Added

- **Progressive TUI discovery** - `:tour` tracks the path from connection to
  evaluation, while `:explore` reports agents, models, harnesses, tools,
  memory, safety, evaluation, optimization, and delivery without crowding the
  normal coding screen.
- **Ownership-based connection flow** - `:connect` now starts with three
  outcome-level choices: use an existing harness, run a SuperQode harness with
  a chosen model, or build a repository-owned HarnessSpec.
- **Repository harness onboarding** - Existing AGENTS.md, CLAUDE.md, Cursor
  rules, Copilot instructions, and agent YAML can become an inspectable local
  HarnessSpec. Presets, the existing wizard, and a minimal scaffold are
  available from the same flow.
- **TUI evaluation entry point** - `:eval` explains the task and rubric
  contract or runs the existing harness evaluation command.

### Fixed

- **Harness creation preserves existing work** - Imports, preset clones, and
  blank scaffolds refuse to overwrite an existing HarnessSpec.
- **Discovery state follows real usage** - Commands already used are no longer
  suggested, and successful evaluations complete the evaluation milestone.
- **Capability counts reflect actual inventory** - Agent totals use vendor
  profiles rather than category rows, MCP servers are included with tools, and
  ready built-in capabilities contribute to active totals.
- **Connected TUI screens stay compact** - Returning users receive an
  operational home instead of repeated onboarding, connection pickers explain
  only the highlighted choice, and `:explore` keeps one category open at a
  time.
- **Grok subscription credentials are verified before connection** - Selecting
  `grok-cli` through the BYOK picker now refreshes the local CLI session token
  before reporting success, and expired sessions produce actionable login
  guidance instead of an OpenAI API-key error.

## [0.2.66] - 2026-07-30

### Fixed

- **The home screen buried its own footer.** A blank line only appears
  between two rendered blocks when the preceding block's text ends with a
  trailing newline, and one section ended with two, stacking three blank
  lines between "Next step" and the `Ctrl+K` footer. Every section now ends
  with exactly one, so spacing is consistent throughout and the whole screen
  dropped from 34 lines to 27, with the footer visible without scrolling on
  a normal terminal.
- **"Terminal-first · Any agent or model" and "Interoperability: ..." had no
  gap.** Every other tagline pairing had one; these were the only two lines
  running directly into each other. Fixed to match.
- **The status bar did not use the terminal's width.** Identity and
  connection state sat at the left edge and the mode badge sat right next to
  it, leaving the rest of a wide row empty. Session state (mode, plan,
  context usage, cost) is now a second cluster right-aligned to the far edge,
  so the row uses the full width instead of stopping partway across it.

## [0.2.65] - 2026-07-30

### Fixed

- **Secondary text is now readable in every theme.** The palette bridge mapped
  the flat render-time colours onto the wrong rungs of each theme's text scale:
  prose used the `text_dim` step and faint text used `text_ghost`, while
  `text_muted`, the step meant for prose, went unused. On the SuperQode theme
  secondary text measured 4.35:1 against the background, below the 4.5:1 WCAG
  needs for body text, and faint text measured 2.72:1. On Dracula the same bug
  put faint text at **1.56:1**, effectively invisible. Each rung now shifts up
  one, which fixes every theme at once. The brand gradient is untouched, and a
  test asserts it verbatim so contrast work can never dilute the identity.
- **`:theme` looked like it did nothing.** It correctly replaced all 21 palette
  colours, but `refresh()` cannot recolour text whose styles were resolved when
  it was written, so the screen kept the old palette. The home screen is now
  rebuilt from source, so a theme change is visible immediately. A conversation
  is never cleared for a cosmetic command: when a transcript is present the
  command explains that earlier output keeps its original colours and that
  `:home` repaints in full.

### Added

- **`scripts/show_theme_contrast.py`** prints a theme's text colours as real
  terminal swatches with their measured contrast ratio, because a colour change
  is hard to judge from a diff.

## [0.2.64] - 2026-07-30

Hotfix for 0.2.63, which shipped a GitHub Copilot CLI route that could not
serve a turn.

### Fixed

- **The Copilot CLI subscription route could not answer anything.**
  `copilot-cli` and `grok-cli` were missing from the set of self-contained
  runtimes, and that set is what decides whether a runtime auto-connects.
  `:connect copilot` therefore reported `Already on runtime 'copilot-cli'` and
  returned without connecting, so the next message failed with
  `Not connected. Call connect() first.` Both runtimes are now declared
  self-contained, because the vendor login supplies auth and model.
- **The runtime rejected the registry's arguments.** Once it did try to connect,
  it failed with `unexpected keyword argument 'gateway'`. The runtime registry
  passes shared plumbing to every runtime, which a vendor CLI does not need; it
  is now accepted and ignored, as the other runtimes already did. The required
  `run()` and `run_streaming()` methods were also missing.
- **Sign-in notifications never fired.** Passing a keyword through the UI
  thread helper raised `TypeError`, because it forwards positional arguments
  only. Every success and failure notification would have failed.
- **Mouse-drag copy stopped working.** A duplicate clipboard helper shadowed the
  existing one. The duplicate is gone.
- **The Copilot entry described a route it no longer uses.** Its description
  still said it falls back to "the official CLI over ACP".
- **Subscription entries now state the route they actually take.** The Grok
  entry read "via the official CLI" while the profile runs `grok agent stdio`,
  which is ACP; Cursor and Kiro named the sign-in but no transport, which read
  the same way. Users choose from this text, so every entry now says whether it
  connects over ACP, a vendor SDK, or a vendor CLI, and a test keeps the wording
  and the connector in step.

### Added

- **You can see whether the Copilot CLI is signed in.** There is no
  `copilot whoami`, and the token is held in the OS credential store, so the
  only honest check is a short handshake with the CLI. It runs in the background
  after connect and reports signed in, needs sign-in, or, when nothing could be
  established, says so rather than guessing. `:copilot login` is offered inline
  when sign-in is needed. `SUPERQODE_COPILOT_AUTH_PROBE_TIMEOUT` bounds it.
- **The one-time device code copies itself.** The code is pulled out of the
  vendor CLI output, placed on your clipboard, and confirmed, instead of having
  to be transcribed by hand from a scrolling log. Works over SSH through OSC 52.
- **Sign-in raises a notification.** Completing or failing a sign-in now shows a
  toast, so the result is not something you have to scroll back to find.

## [0.2.63] - 2026-07-29

### Added

- **`superqode update`** - Upgrade SuperQode from inside SuperQode. The command
  detects how it was installed rather than assuming one package manager:
  `uv tool upgrade superqode` for a uv tool install (which keeps the extras it
  was installed with), a targeted `uv pip install --upgrade` for a virtual
  environment, pip when uv is absent, and a refusal that points at `git pull`
  when running from a checkout. `--check` reports without installing,
  `--version` pins or rolls back, and `-y` skips the prompt.
- **Subscription CLI runtimes** - `copilot-cli` and `grok-cli` drive the
  vendor's own non-interactive mode with structured output, so a subscription
  runs on the vendor's CLI instead of ACP. `SUPERQODE_VENDOR_CLI_TIMEOUT`
  (default 900s) bounds one turn.

### Changed

- **Subscriptions never route through ACP** - The ACP channel is a separate
  connection source, so listing the same vendor in both duplicated it.
  `:connect copilot` now prefers the Copilot SDK and otherwise uses the Copilot
  CLI directly. `:copilot cli` means the plain CLI; ACP now needs `:copilot acp`
  or `:connect acp copilot` by name.
- **Subscriptions never spend an API key** - Vendor CLIs generally prefer an
  exported API key over their own login, so a key left in a shell could quietly
  move a subscription session onto per-token billing. Subscription routes now
  start the vendor process without those variables and report which ones were
  ignored. **Your own environment is never modified**: only the copy handed to
  that one subprocess omits them, so BYOK and every other tool keep working
  unchanged. `COPILOT_GITHUB_TOKEN` is honoured, since it is supplied on purpose.
- **Approval mode maps to the vendor's own permission setting** - A headless
  CLI cannot prompt per tool call, so the mode is translated into the vendor's
  vocabulary for the whole turn and stated on the first turn instead of being
  applied quietly. Grok maps `auto`/`ask`/`deny` to `bypassPermissions`,
  `acceptEdits`, and `plan`. Copilot's CLI requires `--allow-all-tools` for
  non-interactive use and offers no gradation, so it says so and points at the
  SDK or ACP routes for per-tool prompts.

### Removed

- **Gemini CLI is no longer a subscription profile** - It is an enterprise and
  API-key route, and Google has moved consumer plans to Antigravity. A
  subscription entry must never put the user on metered API billing. The agent
  stays reachable through the ACP channel with `:connect acp gemini`.

## [0.2.62] - 2026-07-29

### Fixed

- **Connected ACP agents no longer answer "integration coming soon"** - Three
  separate hardcoded lists decided which agents could actually run: a set of 19
  short names in the message dispatch, a tuple of 23 in the unified runner, and
  a command chain naming each agent individually. The registry ships 46 agents,
  so half of them connected successfully, reported a ready ACP session, and
  then refused the first prompt. Depending on which list was missed, the agent
  answered "integration coming soon", was silently executed as the **opencode**
  CLI, or was rejected as "Unsupported ACP agent type". GitHub Copilot, Cursor,
  Droid, Kiro, GLM, Qwen, Cline, Kilo, and 15 others were affected. Routing now
  keys off the ACP protocol the agent declares, and the launch command comes
  from the agent's own registry entry, so a newly added agent works without
  editing the dispatch.

## [0.2.61] - 2026-07-29

### Added

- **One GitHub Copilot entry that picks the installed route** - The
  Subscriptions screen offers a single Copilot choice. It prefers the official
  Python SDK when the extra is installed and otherwise uses an installed
  Copilot CLI over GitHub's ACP server, so a CLI-only account is usable
  immediately instead of being blocked behind an SDK setup prompt. When both
  are present the SDK reuses the installed CLI, which skips its first-use
  runtime download and shares the same `copilot login` state.
- **`:copilot login`** - Runs GitHub's official OAuth device flow after an
  explicit confirmation, shows the URL and code inside the TUI, does not open a
  browser automatically, and reconnects on success.
- **`:copilot mode`** - Picks the Copilot CLI session mode (Agent, Plan, or the
  experimental Autopilot) from the modes the CLI advertises. Short names, full
  ACP mode URIs, and displayed names are all accepted. Session modes work on
  every Copilot plan, including Free, where model selection is unavailable.

### Fixed

- **Headless runs no longer hang on an inherited stdin** - `superqode -p` read
  stdin whenever it was not a TTY, and `read()` blocks until EOF. CI runners,
  process supervisors, editors, and agent harnesses routinely hand a child an
  open pipe nobody ever closes, so the process waited forever. Readability is
  now polled first (`SUPERQODE_STDIN_WAIT`, default 0.2s): a real pipe such as
  `cat file | superqode -p "review"` still works, while an idle inherited stdin
  returns in well under a second instead of never.
- **A failed headless run explains itself** - `run_headless` reports failure by
  returning a response carrying the reason rather than raising, so the reason
  was never printed. The run ended with a blank line and a bare exit code 1.
  The error is now written to stderr.
- **An ACP profile no longer answers as a different vendor** - `--connect` sets
  an environment hint read only by the TUI, so a one-shot `--connect
  copilot-cli` silently fell through to the default provider and model and
  answered from OpenAI. Headless use of an interactive ACP profile now exits
  with a usage error naming the profile.
- **`:copilot model` no longer reports a selection that never happened** - The
  Copilot CLI answers `session/set_model` with success even for an id the
  account cannot use, and the guard against that was skipped when the account
  advertised no catalog at all. A plan with no selectable models (Copilot Free)
  now reports that Copilot chooses the model itself, instead of confirming a
  change that had no effect.
- **`:copilot models` explains an empty catalog** - Reporting "no models were
  returned" read like a failure on plans where Copilot always picks the model.
  It now says so and points at the session controls that do apply.
- **`:copilot sessions` and `:copilot resume` name their requirement** - Both
  are SDK features and failed on a CLI-only install with an internal runtime
  error. They now report that the SDK extra is required and print the install
  command.
- **`:copilot version` tolerates a missing stream** - Reading the CLI version
  raised `AttributeError` when the process reported no stderr.
- **Corrected the documented ACP connect command** - `superqode --connect acp
  copilot` exited with "No such command"; the working form is `superqode
  connect acp copilot`.

### Changed

- **Claude Pro and Max are no longer connection profiles** - Anthropic
  documents those subscriptions for its own first-party clients and bills API
  usage separately, so Claude is reached through BYOK or the
  `claude-agent-sdk` runtime with an API key. `:harness switch claude` resolves
  only to the API-key runtime.
- **External installers are manual-only in the connection flow** - Only
  SuperQode's own Python extras install automatically, and the executor
  regenerates the command from an allow-list rather than trusting UI state.
  npm, curl-to-shell, and vendor-agent installers show their exact command
  instead of running it.

## [0.2.60] - 2026-07-29

### Fixed

- **GitHub Copilot SDK no longer freezes the terminal** - Three separate calls
  blocked the UI event loop, and each one looked like a hang rather than an
  error. The first prompt built `CopilotClient` inline, and that constructor
  downloads the pinned Copilot CLI through a blocking request with a 120 second
  timeout and three retries: roughly 13 seconds of frozen terminal on a fast
  link, and minutes behind a corporate proxy. The client is now built off the
  event loop, and the first turn says the download is happening instead of
  showing nothing.
- **Copilot permission prompts no longer deadlock** - The SDK awaits its
  permission handler on the event loop, while SuperQode's approval bridge
  blocks until you answer the prompt. Deciding inline meant the approval card
  could never render and the keypress could never be read, so every request
  froze until the bridge timed out and denied it. Decisions now resolve on a
  worker thread, matching the Claude Agent SDK runtime.
- **`GH_TOKEN` and `GITHUB_TOKEN` are no longer sent to Copilot** - Both are
  normally plain git PATs with no Copilot entitlement, and `gh`, CI, and most
  enterprise setups export one. Forwarding it made the SDK start its runtime
  with `--no-auto-login`, bypassing a working `copilot login` and stalling on
  an account that could not authenticate. Only `COPILOT_GITHUB_TOKEN` is
  forwarded now, and `:copilot status` reports when the others are present and
  ignored.
- **A failed turn explains itself** - A Copilot turn that could not start,
  timed out, or errored ended with an empty response and no message, which is
  indistinguishable from a hang. Failures now end the turn with the reason and
  the command that addresses it. This applies to every self-contained runtime,
  not only Copilot.

### Added

- **The GitHub Copilot CLI route is back in the Connect picker** -
  `:connect copilot-cli` and `:copilot cli` run the official CLI over ACP, so
  the vendor CLI owns authentication and its own agent loop. It was previously
  reachable only as a hidden compatibility alias. This is the route to use on
  Copilot Business and Enterprise seats, on networks that block the SDK runtime
  download, and anywhere `copilot login` already works but the SDK does not.
  `:connect copilot-acp` and `:copilot acp` still work as older aliases.
- **`SUPERQODE_COPILOT_TIMEOUT`** is documented and validated. It sets the
  per-turn idle wait in seconds and defaults to `600`.

## [0.2.59] - 2026-07-28

### Changed

- **`:connect` opens on five options instead of twelve** - The connect screen
  listed every method and every vendor product in one flat list, which is a lot
  to read before your first connection. It now opens on `Local`, `ACP (Agent
  Client Protocol)`, `BYOK (Bring Your Own Key)`, `Subscriptions`, and `Other
  harnesses`. Enter on `Subscriptions` opens the vendor screen, and Esc there
  returns to the root screen instead of leaving the connect flow. Arrow keys,
  number keys, and typed names work the same as before, and every product is
  still reachable directly, so `:connect codex` never needs a detour through
  the submenu. Completion order, the command suggester, and the palette entry
  follow the same order as the screen.

### Added

- **Gemini CLI, Devin, and GLM CLI are first-class connection profiles** -
  `:connect gemini-cli` starts `gemini --acp`, `:connect devin` starts
  `devin acp`, and `:connect glm-cli` starts the community `glm-acp-agent`.
  All three were reachable only through the generic ACP picker before. Each
  shows live install status on the Subscriptions screen with the exact command
  that fixes a missing CLI, and each has its own provider guide.
- **`:connect subscriptions`** opens the vendor screen directly, and
  `superqode --connect subscriptions` opens it at startup.

## [0.2.58] - 2026-07-28

### Fixed

- **`:connect acp devin` reported "integration coming soon" on the first
  message** - Connecting succeeded, because the connect path reads the agent
  catalog generically, but sending a message did not. Message dispatch is
  gated by three separate hardcoded agent lists in `agent_run.py`, and Devin
  was in none of them: the dispatch allowlist fell through to the
  "coming soon" notice, the unified-runner tuple would have dropped Devin to a
  legacy subprocess path, and the command-resolution chain ends in an
  "Unsupported ACP agent type" error rather than a generic fallback. Devin now
  resolves to `devin acp` with a binary check and install hints, and reads no
  API key, since the official CLI owns sign-in through `devin auth login`.

  This gap is not specific to Devin. The agent catalog ships roughly 45 ACP
  entries while these lists cover 22, so other catalog agents can still
  connect and then report the same notice. Consolidating the three lists into
  a single lookup against the registry's `run_command` is left as separate
  work.

## [0.2.57] - 2026-07-27

### Added

- **`devin-cli` runtime** - Cognition's Devin CLI can now be used as a
  SuperQode harness for unattended work (`:runtime devin-cli`,
  `superqode --runtime devin-cli`), driving Devin's documented single-turn
  print mode. The ACP route (`:connect acp devin`) remains the better choice
  for interactive use: `devin acp` surfaces structured tool calls, diffs, and
  permission requests, while `--print` emits prose only. Pick the runtime when
  you want Devin behind `superqode run`, benchmarks, or scripted turns.
  Sessions carry across turns: the runtime pins the id reported by
  `devin list --format json` and resumes it with `--resume`, falling back to
  `--continue` when that listing is not in a recognised shape. The official CLI
  owns sign-in (`devin auth login`) and SuperQode never reads or copies its
  credentials.

  Because a `--print` turn is unattended, an approval prompt would block with
  nobody to answer it, so the runtime starts Devin in `bypass` mode and pairs
  it with `--sandbox` wherever Devin supports sandboxing - macOS, and Linux
  with `bubblewrap` and `socat`. Windows never receives the flag, since Devin
  refuses to start rather than run unsandboxed. Override with
  `SUPERQODE_DEVIN_CLI_PERMISSION_MODE` and `SUPERQODE_DEVIN_CLI_SANDBOX`;
  setting the latter to `1` never forces sandboxing onto a platform that
  cannot honour it.

### Changed

- **Devin's ACP catalog entry is no longer a stub** - The agent picker showed
  no install line for Devin at all, because the entry carried an empty install
  command. It now declares the official installer, documents `devin auth login`
  as a prerequisite for the ACP handshake, and covers model selection
  (`--model opus|sonnet|gpt|codex|gemini|swe`), permission modes, and the
  three-level config precedence (`~/.config/devin/config.json`,
  `.devin/config.json`, `.devin/config.local.json`). Devin's `mcpServers` block
  shares Claude Code's schema shape, so MCP servers generally transfer between
  them. Devin also picked up a catalog icon and colour instead of falling back
  to the generic agent glyph.

## [0.2.56] - 2026-07-27

### Fixed

- **`:connect byok <provider> <model>` with a namespaced model id** - The
  `provider/model` form was resolved before the `provider model` form, so a
  model id containing a slash was split at the wrong place:
  `:connect byok baseten moonshot-ai/Kimi-K3` read the provider as
  `baseten moonshot-ai` and failed with a misleading "not available from the
  current models.dev catalog". This affected most open-weight ids, including
  every Kimi K3 route and anything under `meta-llama/` or `zai-org/`.
  Whitespace is unambiguous, so it is now resolved first; the single-token
  `provider/model` form is unchanged.

### Changed

- **The provider picker no longer lists the whole models.dev catalog** -
  models.dev synthesizes a definition for every provider it knows and they all
  default to the Model Hosts category, so 16 curated hosts were buried under
  roughly 140 long-tail entries. The default view now shows the curated hosts,
  led by Baseten, Fireworks AI, Together AI, Modal, and OpenRouter, and
  collapses the rest behind `:connect byok all`. This is display grouping only:
  the catalog is still pulled from models.dev, every provider stays connectable
  by name, and a refresh continues to add new providers and models with no
  manual curation. Any collapsed host whose API key is already set in the
  environment is shown regardless, so a provider you already use never looks
  unsupported.

## [0.2.55] - 2026-07-27

### Added

- **Kimi K3 across every host serving its open weights** - Moonshot published
  the K3 weights on 2026-07-26, so the same model is now served by several
  providers under a different id each. SuperQode offers the verified id for
  `moonshot`, `baseten`, `fireworks`, `together`, `openrouter`, `siliconflow`,
  and self-hosted `vllm` / `sglang`. Whichever route is used, the existing
  `kimi` model pack still applies, so maximum reasoning and parallel tools
  follow the model rather than the provider.
- **Baseten provider** - First-class OpenAI-compatible host (`BASETEN_API_KEY`,
  `https://inference.baseten.co/v1`), a day-0 host for Kimi K3 with 1M context
  and native vision. Previously reachable only as a models.dev long-tail entry
  with no curated metadata or example models.
- **Modal provider** - Serverless GPU platform. Modal gives you your own
  deployed endpoint rather than a shared inference API, so it ships without a
  default base URL: point `MODAL_BASE_URL` at the deployment you created.
- **Install a missing ACP agent from the picker** - Selecting an agent that is
  not installed now offers to run its installer. SuperQode runs named
  package-manager installs (`npm`, `cargo`, `go`, `uv tool`, `pipx`, `brew`)
  and never runs installers that pipe a remote script into a shell, because
  agreeing to install an agent is not agreement to execute an unreviewable
  remote script. Failures print the installer's own output and stop, with no
  retry, no sudo, and no changes to the user's toolchain.
- **Keyboard selection for vendor model lists** - `:agy models`, `:claude
  model`, `:copilot models`, and `:tau models` printed plain lists that
  required retyping an id; `:claude model` printed numbers that did nothing.
  All four now share one picker with arrows, Enter, and number selection.

### Changed

- **`:connect acp` lists the whole registry** - The default view showed only
  featured agents, hiding roughly two thirds of the catalogue behind
  `:connect acp all`. The full list is now the default, with
  `:connect acp featured` and `:connect acp enterprise` to narrow it.
- **Choosing to install a runtime yourself links the vendor's documentation** -
  The manual choice now notes that SuperQode's command can go out of date and
  links the vendor's own install documentation where one is known.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry,
  installer example, and package checks to `0.2.55`.

### Fixed

- **The ACP picker kept its view while navigating** - Arrow keys redrew the
  list with default arguments, so moving the highlight inside a filtered view
  silently reverted it to the default one.
- **`pip install` in an agent's registry entry is reported, not run** - A bare
  `pip install` targets whichever pip is first on PATH. SuperQode names the
  `uv pip install` equivalent instead of running it or rewriting the command
  the registry declared.

## [0.2.54] - 2026-07-27

### Changed

- **Leaving the install prompt goes to the connection screen** - Declining an
  install returned to the runtime picker, which only re-offered the runtime
  that had just been declined, and choosing to install manually printed the
  command and stopped there. Cancel, Esc, and "I will install it myself" now
  all land on `:connect`. The manual choice writes its command after that
  screen, so the command stays on view to copy.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry,
  installer example, and package checks to `0.2.54`.

## [0.2.53] - 2026-07-27

### Fixed

- **Keyboard navigation on the missing-runtime install prompt** - The arrow
  keys did nothing and Enter could be swallowed before reaching the prompt.
  The prompt input routes arrow keys and Enter through its own per-picker
  dispatch chains, which the new prompt was not part of, so only the number
  keys worked. Both chains now delegate to the prompt registry, so every
  prompt registered there gets arrows and Enter without a further branch.
- **Typing a runtime name selected the wrong runtime** - Enter on the runtime
  picker acted on the highlighted row and discarded whatever name had been
  typed, so `claude-agent-sdk` would connect to the first entry in the list
  instead, and an uninstalled runtime never opened its install prompt. Typed
  text is now resolved instead of being thrown away.
- **Esc on the install prompt** - It dismissed the prompt without running the
  prompt's cancel behavior, so it did not return to the runtime picker the way
  the Cancel option does. Both paths now behave identically.

### Changed

- **Release metadata** - Bumped package, runtime, lockfile, ACP registry,
  installer example, and package checks to `0.2.53`.

## [0.2.52] - 2026-07-27

### Added

- **Install a missing runtime without leaving the TUI** - Choosing a runtime
  whose Python extra is not installed now opens a keyboard-navigable prompt
  (install for me / install it myself / cancel) instead of printing a command
  and stopping. Choosing to install runs it against the interpreter SuperQode
  is running from, verifies the package is importable afterwards, and connects
  without a restart.
- **Transcript search without Vim mode** - `Ctrl+F` and `:search <text>` reuse
  the existing Vim search engine, which was previously reachable only through
  `/` in Vim normal mode. A bare `:search` advances to the next match.
- **`:keys` keyboard reference** - Generated from the app's own bindings, so it
  cannot drift from the keys that are actually bound.
- **Reword the previous prompt** - `Ctrl+P` and `:edit` load your last message
  back into the input. `:retry` still resends it unchanged.
- **`high-contrast` theme** - An accessibility palette for low vision and bright
  rooms, held to WCAG AAA (7:1) for every text tone and AA (4.5:1) for the
  semantic colours by test. `NO_COLOR` is documented and now covered by a
  regression test.

### Changed

- **`:disconnect` disconnects** - It previously only reset the view: BYOK,
  local, and self-contained SDK sessions live on a separate object that was
  never torn down, so the badge cleared while the runtime stayed connected. It
  now cancels and closes the runtime, detaches the harness, clears the runtime
  and harness environment variables, and returns to a freshly launched state.
- **`:home` no longer looks disconnected** - It deliberately keeps the session
  warm, so it now leaves the live model and provider on screen instead of
  blanking a badge that described a connection still running. It also stops
  resetting the session execution mode out from under that live session.
- **Modal prompts declare their behavior once** - New prompt registry holding
  the Enter, typed-answer, Esc, arrow, and number-key behavior of a prompt in a
  single registration, replacing five hand-edited dispatch sites per prompt.
  The missing-dependency prompt is migrated; the remaining prompts continue to
  use the previous path.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry,
  installer example, and package checks to `0.2.52`.

## [0.2.51] - 2026-07-26

### Fixed

- **`codex-sdk` extra installed an old SuperQode** - `openai-codex` published
  only pre-releases below `0.2.0` and then jumped to its first stable release,
  `0.144.4`, which tracks the Codex CLI version line. The previous
  `>=0.1.0b2,<0.2.0` pin therefore matched pre-releases only, and uv does not
  accept pre-releases for transitive dependencies. Rather than failing,
  `uv tool install "superqode[codex-sdk]"` backtracked past every current
  release and installed `0.1.37`. Both the `codex-sdk` and `vendor-sdks` extras
  now require `openai-codex>=0.144.4,<1.0.0`, so the extra resolves against the
  stable SDK without a `--prerelease` flag.

### Changed

- **Welcome screen** - The welcome panel offers a single next step, `:connect`,
  in place of the previous three-row `:connect` / `:harness` / `:work` block.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry,
  installer example, and package checks to `0.2.51`.

### Added

- **SuperQode website links** - Linked <https://super-agentic.ai/superqode/>
  from the README header, badges, and footer, the documentation home page and
  its badge row, the MkDocs footer icons, and the PyPI `Homepage` metadata.

## [0.2.50] - 2026-07-26

### Added

- **GEPA Omni harness optimization** - Added guarded complete-HarnessSpec
  exploration across GEPA, AutoResearch, and GEPA MetaHarness, followed by a
  fresh continuation phase, candidate policy audit, and sealed held-out gate.
- **Subscription-plus-local experiment** - Added a reproducible runner, pinned
  GEPA commit, local `qwen3.5:9b` harness, bounded evaluation contracts, and a
  detailed release experiment showing 24 optimizer evaluations and a held-out
  improvement from `0.0` to `1.0` without an Anthropic API key.
- **GEPA Omni field report** - Added a personal, reproducible account of the
  integration, the bounded subscription-plus-local experiment, its measured
  results, and the limitations that keep the feature experimental.

### Changed

- **Omni accounting** - Aggregate evaluation counts and proposer cost across
  all explorers and the continuation phase instead of reporting only the final
  continuation engine.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry,
  installer example, and package checks to `0.2.50`.

## [0.2.40] - 2026-07-25

### Added

- **One place for coding agents** - Discover and switch between SuperQode harnesses, vendor agents, ACP agents, optional integrations, and model presets from the unified TUI.
- **Kimi Code and Qwen Code** - Connect to both first-party coding agents directly, alongside Codex, Claude, Antigravity, Grok, GitHub Copilot, and Z.AI.
- **Broader model access** - Added first-class NVIDIA and Poolside BYOK routes while retaining the complete models.dev provider catalog.

### Changed

- **Clearer agent discovery** - Organized the Connect experience into US Coding Agents, China Coding Agents, and Other Integrations, with improved navigation and session continuity.

## [0.2.39] - 2026-07-25

### Added

- **Discoverable optional harnesses** - Added a visible Other Harnesses entry to the Connect picker, with Hugging Face Tau, live setup status, keyboard access, and command completion.
- **Complete harness discovery** - Added direct access from Connect and the Harness Switcher to recommended, optional, project, registry, and installed Python harness integrations.
- **Native Tau commands** - Added `:tau login`, `:tau use`, status, provider, model, session, logout, and retry commands so SuperQode users can configure, connect, and operate Tau without leaving the TUI.

### Changed

- **GitHub Copilot connection** - Made the official Copilot SDK the single primary Copilot entry, retained ACP as an advanced route, and kept legacy shortcuts compatible but hidden.
- **Connection ordering** - Moved GitHub Copilot to the bottom of the Connect picker and placed Other Harnesses immediately above it.
- **Unified harness picker** - Made `:harness` and `:harness switch` open the complete keyboard-driven inventory of vendor coding agents, HarnessSpecs, optional integrations, model presets, and project harnesses, with direct aliases such as `:harness switch codex`.
- **README presentation** - Improved the opening banner, product introduction, documentation calls to action, badges, and installation visibility.
- **Release metadata** - Bumped package, lockfile, ACP registry, installer example, and package checks to `0.2.39`.

## [0.2.38] - 2026-07-25

### Added

- **Tau harness backend** - Added Tau as an optional selectable harness backend with adapter, templates, discovery, and catalog availability status in the TUI, plus the `tau` install extra.
- **One-line POSIX installer** - Added a sudo-free installer that bootstraps `uv` when missing, installs SuperQode into an isolated tool environment, and supports upgrades, extras, and version pins.

### Changed

- **Calmer thinking animation** - Slowed the TUI thinking bars and spinner, made every turn begin with `Thinking` exactly once, and shuffled the remaining slower progress phrases independently for each turn.
- **Installer URL** - Moved the hosted installer to `https://super-agentic.ai/superqode.sh` and updated the README and documentation to match.
- **macOS install fix** - Constrained `litellm` below 1.92 so macOS installs resolve, since 1.92+ dropped macOS wheels.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry, and package checks to `0.2.38`.

## [0.2.37] - 2026-07-24

### Added

- **Runnable MCP harness example** - Added a local stdio MCP documentation server and HarnessSpec that demonstrate MCP tool discovery and execution without an external service.
- **MCP compatibility documentation** - Documented the separate MCP client, harness bridge, and harness-serving surfaces, including their current runtime ownership and protocol support.

### Changed

- **Standalone FastMCP server** - Migrated `superqode mcp` and `superqode serve harness` from the FastMCP 1.0 copy bundled in the MCP Python SDK to Prefect's stable standalone FastMCP 3.4.4 framework.
- **MCP dependency safety** - Bounded the direct MCP Python SDK dependency below v2 while its breaking protocol stack remains prerelease, preventing an unplanned production upgrade.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry, and package checks to `0.2.37`.

## [0.2.36] - 2026-07-24

### Added

- **Google-hosted Antigravity runtime** - Added `:antigravity managed` and the `antigravity-managed` runtime for the Gemini Interactions API, including typed SSE events, hosted environment and conversation continuation, model selection, system instructions, and per-interaction token budgets without using `agy` account credentials.
- **Antigravity runtime controls** - Added model and thinking-effort selection for CLI and SDK turns, plus custom-agent selection for signed-in CLI turns through `:antigravity model`, `:antigravity effort`, and `:antigravity agent`.
- **Native `:agy` command family** - Added discoverable TUI commands and contextual completion for Antigravity CLI agents, models, changelog, version/update/install, plugin management, runtime controls, and external interactive-session launch/resume handoffs.
- **Antigravity SDK parity** - Added SuperQode approval policy bridging, backend cancellation, exact token usage, SDK thinking levels, project skill discovery, and stdio or Streamable HTTP MCP configuration.
- **Antigravity no-tool enforcement** - Model-only headless profiles now disable the Antigravity SDK's built-in tools and subagents at the SDK capability layer.

### Changed

- **Antigravity ecosystem support** - Updated the optional local SDK to `google-antigravity` 0.1.8, documented the July 2026 CLI, SDK, Antigravity 2.0, and Managed Agents capability map, and corrected the Google managed-harness interaction request to the current API schema.
- **Antigravity SDK compatibility** - Selected protobuf 7.35 or newer for the 0.1.8 SDK's generated descriptors and declared incompatible optional-extra combinations so uv rejects them during resolution instead of installing an SDK that fails to import.
- **Managed runtime identity** - The TUI now clears stale BYOK identity when connecting to a self-contained runtime, identifies the Antigravity-owned harness and managed agent in the status bar, labels hosted approval ownership accurately, and supplies an explicit identity contract so the remote agent does not probe its sandbox to answer runtime questions.
- **Google BYOK model catalog** - Curated the Google picker to show current coding and agent models newest first, led by Gemini 3.6 Flash, and removed deprecated, superseded, alias, embedding, image, and other non-chat entries.
- **Documentation coverage** - Added a product capability reference, surfaced Poolside Laguna S 2.1 on the documentation home page, and linked public capabilities to their implementation guides.
- **Connection documentation** - Added one connection reference for Local, ACP, BYOK, SDK, MCP, and A2A methods, with direct product shortcuts and complete built-in provider, local engine, and bundled ACP agent inventories.
- **Documentation style** - Replaced generic marketing headings with technical headings and expanded the public documentation check to reject selected formulaic marketing phrases.
- **Release metadata** - Bumped the package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, plugin documentation, and generated product images to `0.2.36`.

## [0.2.35] - 2026-07-24

### Added

- **Poolside Laguna S 2.1 local inference** - Added first-class support for the official `laguna-s-2.1-Q4_K_M.gguf` through DwarfStar and llama.cpp, including standard Hugging Face cache discovery, a portable model alias, runtime-specific launch settings, model policy, tool guidance, and local setup documentation.
- **Laguna connection variants** - Added distinct DwarfStar entries for the request-controlled, chat, and reasoner behaviors so the TUI exposes each API mode with a clear name while sharing one downloaded GGUF.

### Changed

- **Local model connection flow** - Moved llama.cpp discovery into its own model selection screen, aligned DwarfStar and llama.cpp managed launches around the shared Laguna artifact, and documented the current llama.cpp compatibility requirement.
- **Release metadata** - Bumped the package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, plugin documentation, and generated product images to `0.2.35`.

### Fixed

- **DwarfStar Laguna startup** - Rebuilds an existing DwarfStar checkout when requested, detects stale or incompatible binaries, and avoids presenting the same server model as indistinguishable duplicate TUI entries.
- **Portable model paths** - Removed reliance on a user-specific model directory. Laguna now resolves from the standard Hugging Face cache, configured cache roots, `SUPERQODE_LAGUNA_GGUF`, or an explicit GGUF path.

## [0.2.34] - 2026-07-23

### Changed

- **Product positioning** - Defined SuperQode as Agent Engineering for an organization-owned code factory. Added concrete Code Engineering and Code Factory concepts, retained Harness Engineering as the technical discipline, aligned the README, documentation, package metadata, and TUI, and documented the problem SuperQode solves without removing existing technical guidance.
- **Release metadata** - Bumped the package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, and plugin documentation to `0.2.34`.

## [0.2.33] - 2026-07-23

### Added

- **Subscription runtime integration** - Added optional SDK and ACP paths for GitHub Copilot, including account-scoped model discovery, streamed runtime events, permission handling, session controls, terminal connection profiles, and technical documentation.

### Changed

- **Release metadata** - Bumped the package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, and plugin documentation to `0.2.33`.

## [0.2.32] - 2026-07-23

### Added

- **Unified TUI transition feedback** - Added responsive notifications, persistent transcript receipts, deduplication, focus restoration, and status synchronization for model, agent, provider, local runtime, harness, session, and interaction mode changes. Connection failures now provide prominent recovery guidance, and local models report selected and ready states separately.
- **Optional vendor SDK bundle** - Added the `vendor-sdks` extra for Codex, Claude Agent, and Antigravity SDK runtimes, plus environment-aware `superqode runtime setup` and `:runtime setup` guidance. The default installation remains lightweight, and external Grok and Antigravity subscription CLIs retain their own installation and authentication flows.
- **Durable harness switching** - Added `:harness switch <name>` with same-session context replay, persistent harness transition history, explicit `--fork` branching, harness continuity states, `superqode harness current`, and a harness-aware `:sessions switch` picker.
- **Interactive Harness Switcher** - Added a responsive `:harness` and `:harness switch` picker with active-harness state, readiness and continuity details, keyboard and Vim navigation, direct switch or fork actions, complete-catalog toggling, inspection, cancellation, and fresh-runtime confirmation.
- **ACP registry and runtime catalog** - Connected the official ACP Registry to a durable local cache and bundled offline catalog, corrected current ACP launch commands, expanded automatic discovery, added Devin, Kilo, Harn, Cortex Code, DeepAgents, GLM Agent, CodeBuddy Code, and Dirac definitions, and grouped the TUI into installed, featured, enterprise, and complete catalog views.

### Changed

- **Release metadata** - Bumped the package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, and plugin documentation to `0.2.32`.

## [0.2.31] - 2026-07-22

### Changed

- **Product positioning** - Established SuperQode as the Agent Engineering framework for your code, with a concise message centered on reliable coding agents, portable harnesses, context, memory, tools, control loops, and freedom to use any agent or model.
- **Product surfaces** - Aligned the README, documentation home page, concepts, getting started, harness engineering, Software Factory, and Omnigent relationship pages around the terminal-first Agent Engineering product theme. Reworked the TUI home screen with current workspace state, context-aware next steps, a concise task prompt, WorkOrder navigation, and an explicit interoperability summary for Local, ACP, MCP, A2A, BYOK, and SDK integrations.
- **Vim-like terminal navigation** - Expanded the optional Vim mode into persistent Normal, Insert, Command, and Search states with visible mode status, transcript and pane navigation, `j` and `k` picker control, search traversal, leader access, command history, repeat, and an in-product tutor.
- **Documentation style** - Replaced conversational and promotional wording with direct technical descriptions and expanded the public documentation check to reject en and em dashes.
- **Release metadata** - Bumped the package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, and plugin documentation to `0.2.31`.

## [0.2.30] - 2026-07-22

### Added

- **Durable WorkOrder kernel** - Added repository-scoped WorkOrders with dependency-aware tasks, atomic worker claims, concurrency limits, leases, heartbeats, bounded retries, stale-worker recovery, typed artifacts, append-only events, deterministic acceptance commands, and explicit accept/reject/cancel decisions.
- **Terminal WorkOrder execution** - Added `sq work` commands to create, queue, run, inspect, recover, check, and decide work. Ready tasks execute through their assigned HarnessSpecs in a reusable WorkOrder-scoped Git worktree when available, preserve patch and harness run/session evidence, and keep acceptance decisions in the terminal without requiring a web or mobile control plane.
- **Verified WorkOrder delivery** - Added content-addressed integration candidates, source-drift and file-conflict detection, exact-patch review and approval, crash-recoverable merge intent, post-apply tree verification, guarded rollback, and explicit managed-worktree cleanup. Delivery never stages or commits the user's checkout.
- **Live WorkOrder cancellation** - Running WorkOrder processes now observe durable cancellation and cancel the active harness coroutine instead of only updating task state in SQLite.
- **Parallel isolated WorkOrders** - Added bounded `max_workers` fan-out, one detached Git worktree per task attempt, exact-tree dependency fan-in, process-locked patch integration, deterministic overlapping-file conflict gates, and cleanup across every WorkOrder-owned worktree.
- **Portable WorkOrder state** - Isolated worktrees and their session registry now honor `SUPERQODE_HOME`, allowing terminal workers to run on CI, container, and enterprise hosts where the operating-system home directory is read-only.
- **No-tool runtime compatibility** - Normalized the documented `sandbox: none` spelling through the local capability profile while preserving the HarnessSpec's stricter no-read, no-write, and no-shell execution policy.
- **Offline release smoke provider** - Connected the packaged synthetic passthrough and silent gateways to HarnessSpec execution so CI can exercise complete harness and WorkOrder plumbing without credentials or network access.
- **Workspace-scoped harness sessions** - Relative HarnessSpec session storage now resolves inside the active task workspace, preventing unrelated repositories or repeated test runs from sharing session history.
- **Role-aware WorkOrder pipelines** - Added investigator, implementer, synthesizer, reviewer, tester, and custom task contracts; bounded dependency evidence propagation; evidence-only workspace enforcement; typed review artifacts; structured approval/changes-requested verdicts; and a review gate that low-level completion cannot bypass.
- **Headless worker service** - Added a persistent terminal-first WorkOrder worker with stable identities, duplicate-process locks, bounded global concurrency, per-WorkOrder admission limits, automatic stale-lease recovery, graceful signal draining, ephemeral CI limits, and durable atomic heartbeat snapshots.
- **Live terminal cockpit** - Added `sq work watch` and `sq work workers` for task DAG state, attempts, lease time, budgets, review/check/integration gates, artifact counts, worker health, and the latest append-only lifecycle events, including a JSON snapshot for external monitoring.
- **Enforced WorkOrder accounting** - Added normalized per-run and cumulative token, cost, tool-call, iteration, and latency evidence; fail-closed task-boundary budget gates; role-derived or explicit task risk admission; terminal usage inspection; read-only policy simulation; and observed-versus-limit cockpit visibility.
- **Layered contextual governance** - Added organization, project, HarnessSpec, WorkOrder, and session policy layers with deny-overrides decisions across request, response, tool-call, tool-result, and promotion phases; added read-only terminal explanations and runtime decision evidence.
- **Credential-safe execution** - Added secure WorkOrder shell defaults, project network guardrails, model-supplied credential-header blocking, and symbolic host-bound credential injection for `fetch` and `web_fetch` without exposing secret values in model context or evidence.
- **Reproducible HarnessBench** - Added fixed-model multi-harness manifests, repeated raw runs, variance and Pareto scorecards, source fingerprints, artifact checksums, Markdown reports, and offline tamper verification.
- **Guarded harness delivery** - Added audited staging, digest-addressed rollback snapshots, deterministic WorkOrder canaries, live held-out HarnessBench activation gates, contextual promotion policy, atomic activation, and rollback protection against later human changes.
- **Software Factory product guide** - Reframed the Software Factory as the umbrella over HarnessSpecs, runtime portability, interactive coordination, durable WorkOrders, workers, evidence, verified delivery, evaluation, and guarded optimization; added a complete builder quickstart, operator runbook, plain-language reliability concepts, and a neutral guide to shared and different Omnigent ideas.

### Changed

- **Release metadata** - Bumped package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, and plugin documentation to `0.2.30` for the complete pre-`0.3.0` validation release.

## [0.2.25] - 2026-07-21

### Added

- **RLM Code v0.1.11 integration** - Added an optional `rlm-code` HarnessSpec backend and Harness Protocol adapter that preserve RLM Code as the recursive execution engine while normalizing context selection, REPL steps, root/submodel usage, LID exposure metrics, and native JSONL trajectories into SuperQode evidence.
- **RLM Code LID example and guide** - Added a Docker-first, read-only `rlm-code-lid` HarnessSpec plus installation, configuration, architecture, conformance, evaluation, optimization, safety, demo, and limitations documentation.
### Changed

- **Release metadata** - Bumped package, runtime, lockfile, ACP registry, package checks, extension compatibility examples, and plugin documentation to `0.2.25`.

## [0.2.24] - 2026-07-19

### Added

- **`sq` command shortcut** - Installed packages and standalone archives now expose `sq` as an equivalent, human-friendly shortcut for every `superqode` CLI command while retaining the canonical executable for scripts and agents.
- **Catalog visibility tiers** - Harness catalog records now distinguish recommended, user-owned, specialized, and pinned compatibility entries without changing direct name or path resolution.

### Changed

- **Focused TUI harness picker** - Bare `:harness` and `:harness use` autocomplete now show maintained families, general workflows, and user harnesses; `:harness all` opens the complete keyboard-navigable catalog, while CLI `harness list` remains complete and adds `--recommended`.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry, package checks, and extension compatibility examples to `0.2.24`.

## [0.2.23] - 2026-07-19

### Added

- **Stable model-family routes** - Added an explicit curated route registry and a `kimi-coding` family harness that tracks the validated stable Kimi release without requiring a new harness name for every model launch.
- **Unified harness catalog** - Made built-in model templates directly selectable alongside Core, Workbench, discovered files, registry entries, and Python adapters; catalog records now expose category, provider, model, and pinned/deprecated state.
- **TUI harness picker and autocomplete** - Bare `:harness` now opens the shared keyboard-navigable catalog, and `use`, `show`, and `customize` complete dynamically from the same source used by CLI listing and resolution.
- **Editable preset copies** - Added `:harness customize <name> [output.yaml]` to safely create a project-owned copy without overwriting an existing file.

### Changed

- **Direct model-aware activation** - `--harness kimi-coding` now supplies its curated provider/model when those flags were not explicitly set, and TUI activation connects the preset's exact target directly.
- **Pinned K3 compatibility** - Retained `kimi-k3-coding` as a frozen reproducibility preset while recommending the maintained `kimi-coding` family route for normal use.
- **Release metadata** - Bumped package, runtime, lockfile, ACP registry, package checks, and extension compatibility examples to `0.2.23`.

## [0.2.22] - 2026-07-18

### Added

- **Kimi K3 first-party support** - Added Moonshot's global OpenAI-compatible API route, K3 and current Kimi model metadata, API-key aliases, provider discovery, and a `kimi-k3-coding` harness with 1M context, max reasoning, parallel tools, cache-friendly history, and coding-model fallbacks.
- **Complete Kimi K3 guide** - Documented Moonshot API and Kimi Code subscription boundaries, setup, pricing, model IDs, reasoning, streaming, tools, vision and video, structured output, Partial Mode, context caching, open-weight status, benchmark interpretation, supported feature gaps, and troubleshooting.

### Fixed

- **K3 request compatibility** - Preserved `reasoning_content` across tool turns, normalized K3 to its current max-only reasoning contract, removed incompatible sampling overrides, and translated completion limits to `max_completion_tokens` on streaming and non-streaming requests.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, ACP registry metadata, release-package check, and extension compatibility examples to `0.2.22`.

## [0.2.21] - 2026-07-13

### Added

- **Harness Protocol v1** - Added a versioned internal lifecycle, canonical durable event envelope, capability contract, portable session export, shared controller, and Core, direct-Python, and ACP reference adapters.
- **Harness adapter conformance** - Added a reusable conformance API and `superqode harness protocol describe|conformance` commands covering ordering, terminal states, message preservation, persistence, export, resume, and checkpoints.
- **Python harness packages** - Added `superqode.harnesses` entry-point discovery, automatic function-to-adapter wrapping, failure isolation, unified list/show/run commands, named conformance checks, and a real install/run/uninstall package fixture.
- **Extensible native Core** - Added the public Python `Extension` API and `superqode.extensions` package entry-point contract for opt-in tools, TUI commands, skills, lifecycle hooks, bounded context, permission rules, and providers while preserving Core's four-tool default.
- **Runtime plugin activation checks** - Added `superqode plugins doctor --runtime` to import trusted contributions and report active capabilities, skipped extensions, compatibility failures, and isolated activation errors.
- **Extension examples and package conformance** - Added manifest-based and Python-package references plus three independent tool, policy, and skill distributions, an upgrade fixture, and a temporary-environment lifecycle checker under `examples/extensions/`.

### Changed

- **Functional plugin manifests** - Existing `plugin.json` contributions now activate in native Core and headless runs instead of remaining declarative-only; project-local executable contributions remain trust-gated and enable/disable changes rebuild the active native runtime.
- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, ACP registry metadata, and extension package compatibility declarations to `0.2.21`.

## [0.2.20] - 2026-07-13

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.20`.

### Fixed

- **Clean-install Ollama tool calls** - Bypassed LiteLLM's optional proxy MCP handler for SuperQode-managed tools so standard `uv tool install superqode` environments no longer require the undeclared FastAPI proxy dependency to call Ollama or other tool-capable providers.
- **MLX installation prompt** - Fixed Enter being intercepted by stale local-provider picker state, so the confirmed `mlx-lm` installation now starts; the prompt also explains how to copy the exact command into another terminal and reconnect manually.
- **DS4 managed-server guidance** - Made manual startup the recommended path, documented exactly what the experimental managed start launches and stores, and now shows `:local stop ds4` after SuperQode starts the server.
- **Local server guidance** - Made user-managed servers the preferred workflow across local providers, refreshed Ollama, LM Studio, MLX, DS4, llama.cpp, vLLM, SGLang, and TGI commands from their current vendor documentation, and kept SuperQode-managed startup as a clearly secondary convenience fallback.
- **Commands inside model pickers** - Digits in commands such as `:local stop ds4` are no longer intercepted as numeric model selections, so managed local servers can be stopped directly from the active picker.

## [0.2.19] - 2026-07-13

### Added

- **Guided subscription sign-in** - Added consent-gated Codex and Grok CLI login flows that surface device-auth instructions in the TUI and resume the requested connection after successful authentication.
- **Visible TUI version** - Added the installed SuperQode version beside the product name in the persistent top status line so users can immediately identify the build they are running.

### Changed

- **Answer-focused conversation styling** - Replaced the heavy boxed `YOU` prompt with a compact purple `▌ You` transcript row and a restrained aubergine highlight behind only the prompt text, added an explicit accented `✦ Answer · agent` rule, kept the response directly beneath that marker and moved completion metadata after it, deduplicated repeated ACP context updates, and made mode, token, and completion chrome visually quieter.
- **Quieter startup and context chrome** - Moved local-model warmup progress into the transient activity indicator, collapsed successful connection startup into one dim readiness line, kept failures visible as warnings, and moved ACP context usage exclusively into a compact persistent top-line meter.
- **Compact top status header** - Consolidated version, connection/model, specialized runtime, mode, usage, cost, and plan state into one responsive line; disconnected sessions show a quiet `No model` state, while default-runtime noise, the redundant home-screen `SUPERQODE` badge, and the persistent marketing tagline are omitted.
- **Clearer TUI status feedback** - Added a small breathing row above the compact header, switched its session token figure from character-count estimates to exact provider-reported streaming usage when available, and surfaced local connection failures through a persistent error entry, focused recovery prompt, and prominent error notification.
- **Complete TUI command autocomplete** - Kept every matching `:` command keyboard-reachable through the paged completion panel, synchronized dispatcher aliases across both completion surfaces, and added live ACP agent shortcuts, including discovered or custom agents, to suggestions.
- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.19`.

### Fixed

- **Mouse selection clipboard copy** - Restored Textual's name-based `TextSelected` dispatch after the mixin refactor so dragging across selectable TUI text copies the selection again.
- **Streaming token totals** - Preserved terminal provider usage chunks across LiteLLM, Ollama, MLX, the agent loop, and Pure Mode so the final dim completion line shows the real per-turn token total.

## [0.2.18] - 2026-07-12

### Added

- **First-party Z.AI GLM support** - Added the `zai` BYOK provider on Z.AI's general OpenAI-compatible API, direct CLI/TUI connection surfaces, GLM-5.2 reasoning and streamed-tool-call shaping, current GLM-5.x model metadata, and mocked plus opt-in live protocol coverage. The restricted GLM Coding Plan endpoint is intentionally excluded.
- **GLM-5.2 coding harness** - Added the `glm52-coding` template with first-party Z.AI routing, GLM-family policy tuning, 1M context, max reasoning, parallel native tools, and GLM-5.1/5 fallbacks.

### Changed

- **Maintainable CLI and TUI entry points** - Split the oversized Textual application into focused mixins and moved inline Click command groups into dedicated command modules while preserving existing imports, method signatures, command ordering, options, and help output.
- **Focused helper and harness modules** - Split the remaining TUI helper catch-all into cohesive helper mixins and organized the harness CLI into a small command package whose largest module is roughly 600 lines.
- **CLI compatibility contract** - Added a regression test covering all 208 commands and the byte-identical rendered help tree so future structural changes cannot silently alter the public CLI.
- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.18`.

## [0.2.17] - 2026-07-12

### Fixed

- **Conservative fast-chat routing** - Only greetings, social openers, and runtime identity questions now disable repository tools. Open-ended questions such as "Which tests are failing?" remain on the tool-capable path, and empty model responses are no longer replaced with a fabricated greeting.
- **Subscription runtime reliability** - Antigravity CLI readiness now validates the minimum compatible version, runtime doctor distinguishes installed from ready, stderr is drained concurrently, SDK resources are closed during switching and shutdown, and Antigravity structured thinking/tool events reach the TUI.
- **Accurate Grok ownership and discovery** - Current help surfaces identify Grok Build as xAI's ACP harness and `:grok api` as the native SuperQode opt-in. CLI model discovery runs off the UI thread, ignores failed command output, and no longer invents capabilities for unknown models.
- **Codex protocol fallback** - Safe Codex metadata reads fall back from a newer incompatible local CLI to the SDK-pinned app-server. Set `SUPERQODE_CODEX_PREFER_LOCAL_CLI=0` to use the pinned server from startup; agent turns are never replayed automatically.
- **Release tag gate** - Tag builds now wait for lint, tests, and packaging, then verify the tag matches all package and ACP release metadata.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.17`.

## [0.2.16] - 2026-07-11

### Added

- **Google Antigravity CLI runtime** - Added a first-class `antigravity-cli` runtime that uses the official `agy` headless interface and its Google Sign-In session. OAuth credentials remain owned by `agy` and the operating system keyring.
- **Google Antigravity SDK runtime** - Added an optional `antigravity-sdk` runtime for API-key users, including normalized text, thinking, tool-call, tool-result, and completion events.
- **Explicit Antigravity harness routes** - Added commands for the signed-in Antigravity harness, the API-key Antigravity SDK harness, and the SuperQode harness with Google BYOK. Provider documentation now identifies harness ownership, authentication, event support, and security boundaries.

### Fixed

- **Antigravity workspace isolation** - SuperQode now passes the exact Antigravity project ID for the active repository and resumes only the conversation ID mapped to that resolved working directory. The adapter no longer uses global `agy --continue`, preventing conversation and tool-path leakage between repositories.
- **Accurate Antigravity connection status** - Antigravity connection panels now report Google Sign-In or Gemini API-key authentication and show Antigravity commands. They no longer display Codex authentication, model resolution, or `:codex` guidance.
- **Picker selection visibility** - Keyboard-driven pickers keep the complete selected block visible after layout. Selecting a connection replaces the picker before rendering its result, so setup guidance and connection details cannot remain below the viewport.

### Changed

- **Codex and Grok CLI integration** - Improved Codex compatibility, active model discovery, completion behavior, Grok subscription model discovery, and connection guidance across the TUI and documentation.
- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.16`.

### Fixed

- **Grok subscription picker shows the CLI's real model catalog** - The `grok-cli` model list was a hardcoded snapshot, so models the signed-in Grok CLI offers (for example the new `grok-composer` family) never appeared in SuperQode. The picker now sources the catalog from `grok models` (cached per session, in the CLI's own order, with curated metadata for known ids) and falls back to the builtin snapshot when the CLI is missing or logged out.

### Added

- **Connect by model name alone** - `:connect gpt-5.6` now resolves the hosting provider from the catalog and connects. First-party curated providers are preferred over gateway mirrors, so `:connect muse-spark-1.1` goes to Meta, not a reseller; when a model still has several curated routes (e.g. `grok-4.5` via the xAI API or the Grok subscription), the exact `:connect provider/model` commands are listed instead of guessing. Unknown tokens keep the existing provider-models fallback.
- **Auth-store hint in the API-key panel** - The "API Key Required" guidance now also offers `superqode auth login <provider>` (masked prompt, saved to `~/.superqode/auth.json`, 0600) so users can store a key without leaving the TUI workflow or editing shell config.

### Changed

- **Newest models first, everywhere** - BYOK shortlists and full catalogs, the Codex account model picker, and the OpenCode model picker now order entries newest-release-first. Rolling `-latest` aliases stay in the list and win date ties but no longer replace real models - the old exclusive-alias rule hid the brand-new GPT-5.6 family behind stale `gpt-5.x-chat-latest` entries. Realtime audio models are excluded from chat pickers.

### Fixed

- **Codex subscription compatibility and completion** - SuperQode now retries a bundled Codex app-server that cannot parse a newer global reasoning setting (such as `ultra`) with a process-local compatible `xhigh` override, leaving the user's global config unchanged. The live prompt now pages through every `:codex` subcommand and completes effort values, cached model IDs, and sandbox modes.
- **Current local Codex model catalogue** - When the installed standalone Codex CLI is newer than the Python SDK's bundled app-server, SuperQode now uses it for the subscription runtime. `:codex model` / `:codex models` therefore show the account's current models (including GPT-5.6 where enabled), the active-model badge reflects the model actually resolved by the thread, and newly advertised `max` / `ultra` effort levels are available when supported.
- **`:quit` quits from anywhere** - The harness wizard and pending agent questions consumed typed input before the command dispatcher, so `:quit` mid-wizard became a wizard answer instead of quitting. Typed commands now always win: the wizard passes every `:`/`/`/`!` line through to the dispatcher (keeping only its own `:cancel`/`:back` words), and agent questions pass the quit family through while still accepting free-text answers. Covered by unit tests and a mounted-TUI test that types `:quit` mid-wizard.
- **Feedback is always visible in the TUI** - Picker scroll helpers left the log's follow-mode disabled after arrow navigation, so anything written afterwards (Codex "not installed" errors, the "API Key Required" panel, setup guidance) landed invisibly below the fold and Enter looked dead. The helpers now restore follow-mode, and feedback panels anchor the viewport to the *start* of the message so tall panels on short terminals show their heading first. Covered by mounted-TUI regression tests for the Codex profile and BYOK key-guidance flows.

## [0.2.14] - 2026-07-10

### Fixed

- **Picker feedback messages always visible** - Selecting a needs-setup profile (e.g. "Grok subscription" without a `grok login`) wrote its error and guidance lines below the picker while the viewport stayed pinned to the picker top - Enter looked dead. `add_error` / `add_info` / `add_success` / `add_system` and shell output now re-enable follow-scroll and force the log to reveal the message. Covered by a mounted-TUI regression test that drives the real key flow.
- **`add_warning` implemented** - Five call sites (DS4 health, live-model notices) referenced a `ConversationLog.add_warning` that did not exist and would have crashed with `AttributeError` when reached.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.14`.

## [0.2.13] - 2026-07-10

### Added

- **Meta listed under US Labs** - Meta now has a curated Tier 1 registry entry (`META_MODEL_API_KEY`, `https://api.meta.ai/v1`) so it appears with the other US labs in the provider picker instead of the auto-synthesized models.dev tail (which defaults to Model Hosts / Tier 2). Routing is unchanged: OpenAI-compatible per-request, model list follows models.dev.

### Fixed

- **CI lint gate green again** - `ruff format` applied to eleven files that had drifted from the formatter (harness self-improvement modules, provider registry/models, Grok tests, and completion surfaces); `ruff format --check` failed the lint job on `main` since 0.2.12.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.13`.

## [0.2.12] - 2026-07-10

### Fixed

- **`:acp grok` connects ACP again** - Bare agent names after `:acp` (e.g. `:acp grok`, `:acp opencode`) route to the ACP connect path, same as `:connect acp grok`, instead of printing "Unknown".
- **Model-identity questions no longer force the full tool path** - Prompts like "which coding model are you using" skip tool schemas (word-boundary keyword check so "coding" is not treated as "code"), and the system prompt states the active SuperQode provider/model so the answer is fast and accurate on the subscription harness.
- **Subscription "Hello" no longer multi-minute repo scans** - The fast chat path (short system prompt, no tool schemas, no repo reminders) now applies to cloud providers including `grok-cli`, not only local models. Expanded greeting detection (`Hello there`, etc.) and a hard guard ignores hallucinated tool calls on fast-chat turns so a coding model cannot invent a list_directory storm after a greeting. Plan mode, prompt-format tool calling, and hook processing keep their own tool-call flow (the guard applies only to fast-chat turns), and identity questions that name code artifacts (e.g. "which model file defines the user class") still take the full tool path.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.12`.

## [0.2.11] - 2026-07-10

### Changed

- **`:connect grok` is SuperQode harness on subscription** - The Grok subscription profile now imports the official CLI `grok login` session and connects the `grok-cli` provider so SuperQode owns the agent loop (tools, memory, harness). Grok Build as an external agent remains available via `:connect acp grok` (`grok agent stdio`). `:grok connect` / `:grok api` share the harness path.
- **Grok CLI chat proxy version header** - `grok-cli` requests now send `x-grok-client-version` from the installed Grok CLI (or a minimum floor), fixing HTTP 426 responses that reported version `(none)`.
- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.11`.

## [0.2.9] - 2026-07-09

### Added

- **Grok subscription profile (`:connect grok`)** - New connection profile that runs xAI's official Grok Build coding agent through its native ACP server (`grok agent stdio`) on an eligible SuperGrok/X Premium+ account. Includes agent-registry and discovery entries, a `:grok` command surface (`connect`, `status`, `login`, `help`), completion/suggestion wiring, and docs across the provider, CLI-reference, connection-profiles, and TUI pages.
- **Opt-in direct API on the Grok subscription (`:grok api`)** - Explicitly imports the local `grok login` session token into SuperQode's 0600 auth store and connects the new `grok-cli` provider against the CLI chat proxy xAI documents (`https://cli-chat-proxy.grok.com/v1`), sending the required `X-XAI-Token-Auth` and `x-grok-model-override` headers. `:grok api off` removes the token; `:grok status` reports token state. The default ACP path still never reads the CLI's credentials.
- **Grok 4.5 in the xAI BYOK catalog** - Added `grok-4.5` (500K context, reasoning efforts, vision), `grok-4.3` (1M context), and `grok-build-0.1` with current pricing; refreshed registry example models, base URL, and docs links.
- **`ProviderDef.extra_headers`** - Curated providers can now declare required HTTP headers (with a `{model}` placeholder) applied per-request by the LiteLLM gateway, and can opt into per-request `api_base`/`api_key` routing without env mutation.

### Fixed

- **Stale models.dev cache hiding new models** - A months-old on-disk models.dev cache no longer replaces newer curated builtin model lists (it previously hid day-one models like `grok-4.5` and mispriced lookups via fuzzy matching). Live provider lists now only override builtins when they are at least as new by release date.
- **Retired xAI models removed** - Dropped `grok-3`, `grok-3-mini`, `grok-2`, and `grok-beta` from the BYOK pickers to match xAI's current catalog; video-generation models are now excluded from chat model lists.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.9`.

## [0.2.8] - 2026-07-07

### Added

- **Self-improving harness loop** - Added `harness mine-failures`, `harness logbook`, and `harness improve` workflows for mining failures, maintaining repo-local harness memory, exporting bounded improvement projects, and feeding evidence into candidate generation.
- **Candidate audit and ledger** - Added `harness audit-candidate` plus `harness candidates list/show/export` to record accepted and rejected harness candidates, detect protected-surface edits, permission widening, weakened checks, duplicate rejected edits, and missing held-out gates.
- **Held-in / held-out eval splits** - Added split-aware eval tasks and `harness eval --split {all,held-in,held-out}` so candidate improvements can be gated separately from training/proposal tasks.
- **Harness usage metrics** - Harness runs and eval scorecards now aggregate token, latency, and cost metrics where providers expose them.
- **Self-improvement docs** - Documented the end-to-end loop, optimization policy fields, candidate audit gates, candidate ledger, and logbook pruning.

### Changed

- **Release metadata** - Bumped the package version, runtime `__version__`, lockfile package entry, and ACP registry metadata to `0.2.8`.

## [0.2.7] - 2026-07-05

### Fixed

- **Fresh installs with agent-client-protocol 0.11** - `superqode serve acp` failed to start on new installs after the `agent-client-protocol` library released 0.11.0, which removed `session/set_model` and its schema types from the protocol. The ACP server now works on both 0.10 and 0.11, and the dependency is capped at `<0.12` so future protocol changes cannot break released artifacts.

### Changed

- **Release metadata** - Bumped the package version and runtime `__version__` to `0.2.7`.

## [0.2.6] - 2026-07-04

### Added

- **Harbor / Terminal-Bench compatibility for the ACP agent** - The ACP server now honors Harbor's `HARBOR_ACP_REQUESTED_MODEL` environment variable when resolving the session model and implements ACP `session/set_model`, so `harbor run --agent acp` can drive SuperQode on Terminal-Bench using the benchmark's `--model` flag with no wrapper code.
- **Harness template selection over ACP** - `SUPERQODE_ACP_SPEC` (and `serve acp --spec`) now accepts `template:<name>` to pin any built-in harness template for a session without a spec file, enabling harness-variant comparisons in benchmark containers.
- **`benchmark-coding` template** - An autonomous variant of the coding harness for unattended benchmark runs: yolo approvals, and a system stance that never asks the user questions, investigates recoverable state exhaustively (reflog, stashes, backups), always applies a concrete attempt, and verifies before finishing.
- **ACP Agent Server documentation** - Added the ACP Agent Server guide covering editor setup, harness and model resolution, template selection, and running SuperQode on Terminal-Bench with Harbor, plus `serve acp` CLI reference coverage.

### Changed

- **Release metadata** - Bumped the package version and runtime `__version__` to `0.2.6`.

## [0.2.4] - 2026-07-04

### Added

- **ACP agent server** - `superqode serve acp` runs SuperQode as an Agent Client Protocol agent over stdio, so ACP clients such as Zed, JetBrains IDEs, and Neovim can drive SuperQode as their coding agent. Each session resolves a HarnessSpec from `--spec`, the session directory's `superqode.local.yaml` / `harness.yaml`, the conventional harness directories, or the built-in coding template; provider/model resolve from flags, `SUPERQODE_ACP_PROVIDER` / `SUPERQODE_ACP_MODEL`, or the spec's `model_policy.primary`. Prompt turns stream harness model deltas, thinking, and tool calls as ACP session updates, harness tool approvals are relayed as ACP permission requests (allow once / always / reject), and `session/cancel` stops the running turn. The initialize response advertises a terminal auth method that runs `superqode local init --repo .` as the setup experience, as required for ACP registry listing.
- **ACP registry submission assets** - Added `install/acp-registry/superqode/` with the `agent.json` manifest (uvx distribution), monochrome 16×16 icon matching the SuperQode logo, and registry README, ready to copy into a fork of `agentclientprotocol/registry`.
- **Scalable brand logo** - Added `assets/superqode-logo.svg`, a compact vector version of the SuperQode logo with the brand gradient, for docs, README, and website use.

### Changed

- **Release metadata** - Bumped the package version and runtime `__version__` to `0.2.4`.

## [0.2.3] - 2026-06-24

### Added

- **TUI harness wizard** - Added a step-by-step `:harness wizard` flow for creating starter HarnessSpec files from the TUI, plus `:harness init` / flag shortcuts using the same wizard builder as the CLI.
- **TUI CLI parity** - Exposed the remaining CLI command surface in the TUI command list and routed unsupported subcommands through the CLI runner so CLI-only workflows can be launched from the TUI.
- **First harness documentation** - Documented the TUI and CLI wizard path for creating, loading, checking, and running a first HarnessSpec in a few steps.

### Fixed

- **Smoke script source checkout support** - Made the Omnigent agent-session smoke script import SuperQode reliably when run directly from a checkout.
- **Harness model routing** - Made `model_policy.primary` override the active TUI connection for harness runs while preserving valid Ollama model tags such as `*-mlx`.
- **Harness wizard defaults** - Made Enter-through defaults in the TUI wizard create a runnable Qwen local harness with an explicit `ollama/qwen3-coder` model policy.
- **Harness wizard final prompt** - Treated `yes`/`no` typed on the output-file step as the final load answer so the wizard no longer stores `yes` as a filename and loops back to the output prompt.
- **Harness wizard output paths** - Picked the next available default output path such as `harness-2.yaml` when `harness.yaml` already exists, preventing default runs from bouncing back to the output prompt.
- **Harness wizard loading** - Fixed the final “Load this harness now?” step so loaded harnesses remain visible after reconnect/disconnect state changes, and stale `SUPERQODE_HARNESS` paths no longer crash Pure Mode startup.
- **Harness streaming** - Forwarded builtin harness `model_delta` events through Pure Mode so TUI harness runs no longer report `chunks=0` when the model did stream content.

### Changed

- **Release metadata** - Bumped the package version and runtime `__version__` to `0.2.3`.

## [0.2.0] - 2026-06-23

### Changed

- **Beta launch** - Marked this release as the first public beta for the SuperQode harness engineering framework without requiring pre-release install flags.
- **uv-first project workflow** - Updated contributor docs and GitHub Actions to install, lint, test, build, and deploy through uv.
- **Installation docs** - Removed the unavailable curl installer path and aligned README and docs installation guidance around `uv tool install`, `uvx`, source checkouts, and the official uv documentation.
- **Latest-release install docs** - Updated first-time install commands to use unpinned `uv tool install "superqode"` and `uvx "superqode"` so new users get the latest release from PyPI.
- **Documentation theme** - Enabled both light and dark documentation modes with scheme-specific homepage colors.
- **Documentation homepage polish** - Reduced the homepage title scale, added a feature reference map, documented Harness Independence and Local Dynamic Workflows with RLM in feature lists, and added a CLI reference coverage test for top-level command groups.
- **Release metadata** - Bumped the package version and runtime `__version__` to `0.2.0`.

## [0.1.49] - 2026-06-22

### Fixed

- **Installation docs** - Corrected the pip installation examples in the README and getting-started guide so they no longer repeat the `uv tool install` command.

### Changed

- **Release metadata** - Bumped the package version and runtime `__version__` to `0.1.49`.

## [0.1.48] - 2026-06-22

### Changed

- **Release verification** - Audited documented CLI examples against the real command surface, clarified CLI versus TUI connect behavior, and replaced stale model examples with placeholders or current CLI-advertised examples.
- **Airplane Mode readiness** - Restored compatibility aliases for optional semantic search checks so `superqode local airplane doctor` reports a clear optional-dependency warning instead of an internal import warning.
- **Release metadata** - Bumped the package version and runtime `__version__` to `0.1.48`.

## [0.1.47] - 2026-06-22

### Changed

- **Release positioning** - Updated README and docs positioning around SuperQode as a harness engineering framework for coding agents, optimized for local and open models.
- **Documentation launch polish** - Reworked the docs homepage CTAs, hero copy, local-first quickstart path, and CLI reference coverage for daemon, MCP, skills, SkillOpt, and tools.
- **Provider examples** - Replaced stale hosted-model identifiers in docs with provider/model placeholders and guidance to use current provider model listings.

### Removed

- **Stale marketing assets** - Removed unreferenced header/screenshot images and generated `.DS_Store` files from the release tree.

## [0.1.45] - 2026-06-18

### Added

- **Optional semantic code search** - Added a first-class `semantic_search` tool backed by `cocoindex-code`, registered only when the optional `superqode[semantic]` extra is installed. The tool searches AST-chunked code by intent, supports language/path filters and offset pagination, runs read-only under the existing search permission group, and keeps the heavy indexing/embedding work in the CocoIndex daemon.
- **CocoIndex Code MCP path** - Documented `ccc mcp` as the lightweight MCP integration path for sharing one semantic index across SuperQode and other agents. The MCP configuration guide now includes a ready-to-use `cocoindex-code` stdio server example and notes the MCP `search` parameters.
- **Local-model semantic search guidance** - Documented local Ollama embeddings with `nomic-embed-text`, low-overhead search defaults (`refresh=false` / `refresh_index=false` for repeated searches), index freshness tradeoffs, and optional local harness wiring for DS4/Gemma-style coding harnesses.
- **Semantic search docs** - Added the advanced Semantic Code Search guide and linked it from the tools catalog and documentation navigation.

### Changed

- **Slim semantic dependency** - The `semantic` extra now depends on slim `cocoindex-code>=0.2.35,<0.3` instead of the `[full]` extra, avoiding a default torch/sentence-transformers install in the SuperQode environment. Users who want offline Hugging Face sentence-transformers can still install `cocoindex-code[full]` explicitly.
- **Release metadata** - Bumped the package version and runtime `__version__` to `0.1.45`.

## [0.1.44] - 2026-06-16

### Added

- **Composable harness specs** - Harness YAML now supports top-level `inherits` and `extends` for built-in templates or relative spec files. Specs are resolved at load time, mapping fields are deep-merged, list fields replace the base list, and recursive inheritance has cycle and depth protection.
- **Minimal inherited harness generation** - `superqode harness init --minimal` writes a compact spec that inherits from the selected template. `superqode local doctor --generate ... --minimal` and `superqode local init --minimal` preserve local-model tuning as overrides while keeping the generated YAML small enough for teams to own.
- **Harness readiness testing** - `superqode harness test` performs a fast smoke path across spec loading, doctor checks, kernel initialization, and optional live model prompting. JSON output includes a compact failure digest with likely failure category, implicated components, evidence, and suggested next checks.
- **Harness eval scorecards and variants** - `superqode harness eval` runs task files against one or more specs, compares variants against a baseline, reports pass/fail/skipped counts, score deltas, and regressions, and supports dry runs for CI wiring before a live endpoint is available.
- **Model auto-bench wrapper** - `superqode harness auto-bench` reuses the smoke and eval paths to give a first-run recommendation for local or hosted model setup. Dry runs explain how to proceed, while live failures surface the same digest format as `harness test`.
- **Local harness registry** - `superqode harness registry publish`, `list`, and `install` provide a local share hub under `~/.superqode/harness-registry`, giving teams a low-risk path to publish validated HarnessSpec files before introducing any remote registry.
- **Harness-as-a-service alias** - `superqode serve harness --spec ...` and `--dir ...` expose HarnessSpec workflows through the existing MCP harness server with a command shaped around serving one harness or a directory of harnesses.
- **Meta-harness optimization bridge** - `superqode harness optimize` exports a HarnessSpec and eval task file into a `superagentic-metaharness` project, can run an optional backend such as Codex, Gemini, Omnigent, or fake, writes default trace evidence from the spec, tasks, and optional previous test or eval JSON, exposes `optimize-inspect` and `optimize-ledger`, surfaces the latest ledger in the TUI harness sidebar, and only applies the best candidate spec when `--apply` is passed.
- **Local-first product strategy note** - Added `product/local-first-strategy.md` to capture the current local model CLI surface, near-term direction, and success criteria for local-first harness workflows.
- **Live tool progress and runtime footer in channels** - While the agent works, the "Working on it" message is edited in place with the running tool and call count. Telegram, Slack, and Discord each use their native update path, and the final reply carries a compact `model · cwd` footer.
- **Hermes Agent via ACP, verified end to end** - `uv tool install 'hermes-agent[acp]'`, local OpenAI-compatible server configuration in `~/.hermes/config.yaml`, `superqode agents doctor hermes --live`, and TUI connection through `:connect acp hermes`.
- **Daemon and chat channels** - `superqode daemon` supervises long local runs from Telegram, Slack, or Discord, supports chat steering, relays tool approvals, adds status controls, uses allowlist-first security, and keeps one agent session per chat.
- **Local Agentic Coding positioning** - SuperQode now names its category as agentic software engineering on open models running on your own hardware, with the term carried through the docs and `superqode local` CLI.
- **TUI `:local` command** - The Local Stack Doctor is available inside the TUI through `:local` and `:local doctor`, with non-blocking rendering, `:local packs`, autocomplete, and help integration.
- **Local Stack Doctor** - `superqode local doctor` detects hardware, inference engines, downloaded models, and repository fit, then recommends a tuned local stack and can generate a ready-to-run harness routed to the right provider.
- **Recommendation matrix as data** - Hardware tiers map to ranked engines and models in shipped `stack_matrix.yaml`, with user overrides through `~/.superqode/stack_matrix.yaml`.
- **Model policy packs** - Shipped tuned defaults for open-model families such as `gemma4`, `qwen3`, `qwen-coder`, `ds4`, `devstral`, `gpt-oss`, and `glm`, with user overrides under `~/.superqode/model-packs/`.
- **Local bench** - `superqode local bench` reports time-to-first-token and decode tokens per second against running OpenAI-compatible endpoints.
- **MLX server lifecycle** - `superqode providers mlx server --model <hf-id>` starts `mlx_lm.server`; `superqode providers mlx doctor` checks install and live endpoint readiness.
- **Utility model routing** - `SUPERQODE_UTILITY_PROVIDER` can route small quality-tolerant calls such as grading, memory extraction, and summaries to a cheaper provider or the on-device Apple Foundation Model.
- **`get_context_remaining`** - A read-only tool reports live context window, estimated usage, and remaining budget before automatic compaction.

### Changed

- **Harness docs and CLI reference** - Documented inheritance, minimal init, harness testing, eval scorecards, auto-bench, meta-harness optimization, local registry commands, and the `serve harness` alias in the advanced harness guide and CLI reference.
- **Local model workflow continuity** - The new inherited local harness output builds on the recent local stack work: model inventory, local server lifecycle, local search/inference support, benchmark commands, and CI-focused lint cleanup remain available through the same generated HarnessSpec contract.
- **Release metadata** - Bumped the package version and runtime `__version__` to `0.1.44`.

## [0.1.41] - 2026-06-10

### Added

- **`apply_patch` (patch envelopes)** - native support for the `*** Begin Patch` envelope format that GPT-5.x and local gpt-oss models are trained to emit: Add/Delete/Update File, `*** Move to:` renames, `@@` locators, EOF anchors, multi-file patches with all-or-nothing validation, fuzzy context matching (exact → trailing-whitespace → trimmed), markdown-fence/prose stripping, and workspace + post-edit-verification integration. Bash invocations of `apply_patch <<EOF` heredocs are intercepted and routed to the real tool. Registered in every tool profile.
- **`shell_session` (interactive processes)** - open persistent PTY-backed processes (REPLs, dev servers, debuggers, prompts), `write` to stdin, `poll` new output, `list`, `kill`. Bounded per-call waits with early return on settled output, 2MB rolling buffers with spill-to-disk on return, session reaping, and atexit cleanup so no orphan processes outlive superqode.
- **`view_image` (multimodal context)** - attach local png/jpg/gif/webp files to the conversation as OpenAI-style `image_url` parts for vision-capable models (including local multimodal models like Gemma 4). Image attachments are token-counted at a flat charge instead of their base64 length, stripped before LLM summarization, and pruned (pixels only) once they age out of the protected context window.
- **In-run steering** - `AgentLoop.steer()` injects user messages between iterations of a *live* run (and keeps the run going if a message arrives as the model finishes), instead of waiting for the whole run to complete. Thread-safe; peers and UIs share the same mechanism.
- **Auto-continue on token-limit cuts** - when a response stops with `finish_reason="length"`, the loop asks the model to continue from exactly where it stopped (default 2 continues, `max_auto_continues`), joining the parts into one answer; streaming continues across responses.
- **System reminders** - synthetic `<system-reminder>` notes attached to outgoing requests only (never persisted): files changed externally since last read (each change announced once), and stale-todo nudges (rate-limited). `SUPERQODE_REMINDERS=0` disables.
- **Deferred tool loading + `tool_search`** - `SUPERQODE_DEFERRED_TOOLS=auto|all|<names>` hides heavy tool schemas (web, images, sessions, LSP, MCP, agents) from the prompt until the model activates them via a lexical `tool_search`; activated schemas appear on the next call. `auto` applies only to local providers, where schema budget matters most.
- **Peer agents** - long-lived multi-agent suite: `spawn_agent`, `send_input` (steers a busy peer's live run; `interrupt=true` cancels and redirects), `wait_agent`, `list_agents`, `close_agent`. Peers are long-lived AgentLoops with their own context; one level deep (peers cannot spawn peers).
- **Background bash** - `bash` gains `run_in_background`: starts the command as a persistent session and returns its `session_id` immediately for later `shell_session` poll/write/kill.
- **Turn diff** - per-turn aggregate of file changes ("Turn changed 3 file(s) (+45/-12): …") emitted to the thinking trace; the combined diff is retained on `AgentLoop.last_turn_diff` for UIs and hooks.
- **Shell env policy** - `SUPERQODE_SHELL_ENV_POLICY=filter-secrets` strips secret-looking variables (`*KEY*`, `*TOKEN*`, `*SECRET*`, `*PASSWORD*`, …) from model-spawned commands, with `SUPERQODE_SHELL_ENV_ALLOW` exceptions.
- **Exec policy rules** - declarative allow/deny/ask rules for shell commands in `.superqode/execpolicy.yaml` (project), `~/.superqode/execpolicy.yaml` (user), or `SUPERQODE_EXEC_POLICY` (explicit): glob or `re:` patterns, first match wins. User `allow` skips the prompt but can never override built-in dangerous-command denies.
- **Automatic memory (opt-in)** - `SUPERQODE_AUTO_MEMORY=1` extracts durable preferences/facts/decisions from completed runs in a background task and stores them in the local memory provider (deduplicated, tagged `auto`), where `:memory search` already looks.
- **Automatic memory recall (opt-in)** - `SUPERQODE_AUTO_RECALL=1` completes the loop: at run start the local memory store is searched with the prompt and the top hits (max 4, relevance-floored) ride along as a clearly labeled `<system-reminder>`, once per prompt, never persisted to history. Only the user-level local store is read, so untrusted repository content can never enter the agent's context through recall.
- **`request_permissions`** - the model can make one justified request for session-scoped tool permissions; approval through the normal prompt upgrades those tools from ask-each-time to allowed (hard denies are never overridable, grants clear with the session).
- **`--output-schema`** - headless runs pin the final answer to a JSON Schema: schema embedded in the prompt, lenient extraction + validation, one automatic corrective retry, exit code `2` on validation failure; `--mode json` gains `structured_output`/`schema_errors`/`schema_valid`.
- **`--rubric`** - self-grading quality gate for headless runs (inline text or `@file`): a separate grader judges the final answer and "needs revision" feedback re-enters the loop (`rubric`/`max_rubric_rounds` on `AgentConfig` for programmatic use; grader fails open).
- **HTML session export** - `superqode sessions export <id> --format html` renders a self-contained, dark-mode, shareable transcript page.
- **`tool_call_format: prompt`** - harness model policy now wires through to behavior: tool schemas render into the system prompt and `<tool_call>{…}</tool_call>` blocks are extracted from response text and executed like native calls - for local models with no native tool-calling head (`compact-json`/`strict-json` remain native arg-style hints).
- **TUI live steering** - typing while a builtin (local/BYOK) run is active now steers the *current* run between tool calls (`↪ steering the current run`); non-steerable connections keep the type-ahead queue.
- **Documentation** - five new procedural guides (Inside the Agent Loop, Tools Catalog, Policies & Safety, Multi-Agent Workflows, Headless & CI) plus a complete Environment Variables reference, all in the docs nav.

### Changed

- **Documentation quality pass** - every code fence now carries a syntax-highlighting language tag; em-dashes and typographic ellipses removed site-wide; landing page gains a numbered progressive learning path and a complete runtime table (codex-sdk, claude-agent-sdk); TUI reference documents live steering, `:context`, `:thinking`, `:queue`, `:workspace`, and `:memory`; serve commands reference now covers the MCP server and A2A server API accurately; tools-system page modernized and cross-linked with the Tools Catalog; strict `mkdocs build` passes clean.
- **Documentation redesign** - full-width landing page rebuilt to the Material/FastAPI standard: single compact logo hero with gradient title, badge row, action buttons, a 60-second quickstart, eight icon feature cards, tabbed live examples (TUI/headless/harness/CI), and a guided learning path; custom brand palette (light and dark) via Material's supported hooks; Inter + JetBrains Mono typography; the 1,151-line CSS override sheet replaced by a 151-line brand layer; sidebar no longer force-expands; placeholder Google Analytics and the cookie-consent banner removed.
- **Positioning and completeness** - product positioning updated everywhere (docs landing, site description, README): "the portable coding agent harness framework; define your harness or bring your own; any provider, any model, any runtime, any protocol; optimized for local agentic AI"; the product banner returns to the home page under the hero; dark mode switches to warm amber accents (bright purple was harsh on dark backgrounds); "Three Connection Modes" becomes "Connection Modes" with a fourth SDK mode documented (Codex SDK via ChatGPT subscription, Claude Agent SDK via Claude subscription or Anthropic API key, Antigravity handoff); all 27 previously undocumented `SUPERQODE_*` environment variables added to the reference, bringing code-to-docs coverage of env vars, tools, and CLI commands to 100%.

- **Spill-to-disk tool output** - oversized bash/tool output is saved in full to `~/.superqode/tool-output` (7-day retention, `SUPERQODE_TOOL_OUTPUT_DIR` to relocate); the model gets a head/tail preview plus the file path and can `read_file`/`grep` the rest instead of re-running the command. A loop-level guard applies the same bound to tools that don't self-limit (MCP, web). Spilled paths are always readable by read/search tools.
- **Bounded, numbered reads** - `read_file` returns up to 2000 lines / 50KB by default with `N: ` line-number prefixes, clamps overlong lines (minified JS), rejects binary/image files with a clear message, and tells the model exactly how to continue (`start_line=<next>`); accepts `file_path`/`offset`/`limit` aliases that local models trained on other harnesses emit. Edit matching gains a fallback that strips pasted line-number prefixes.
- **Doom-loop guard** - the Nth consecutive identical tool call (default 3; `doom_loop_threshold` / `SUPERQODE_DOOM_LOOP_THRESHOLD`) is intercepted with corrective feedback instead of executing again; if the model immediately repeats the same call, the run stops with `stopped_reason="loop_detected"`.
- **Tool-argument repair** - malformed tool-call arguments (markdown fences, Python-dict syntax, trailing commas, double-encoded JSON, prose around the object) are repaired; unrecoverable arguments return a corrective error to the model instead of silently executing the tool with `{}`.
- **Rate-limit retry** - transient overload errors (429/503/529/overloaded) retry with exponential backoff, honoring `Retry-After`/`retry-after-ms` headers (`SUPERQODE_RATE_LIMIT_RETRIES`, default 3); long provider-requested pauses surface instead of hanging the session.
- **Tool-output pruning** - a free pre-compaction stage stubs stale tool outputs older than the protected recent window before paying for LLM summarization (the current turn's results are always protected); often avoids the summarization call entirely on local models.

### Changed

- **Mutation-safe parallel tools** - tools now carry a `read_only` flag; a turn's tool calls run concurrently only when every call is read-only. Any batch containing an edit/write/bash/MCP call runs sequentially in call order, so concurrent file mutations can no longer race.
- **Streaming bash drains to EOF** - output beyond the model-sized cap no longer stops the reader (which could deadlock chatty processes on full pipes); streams are drained, the full output (up to 5MB) is spilled, and the preview stays bounded.

## [0.1.40] - 2026-06-09

### Added

- **Multi-repo search** - `:workspace add|remove|list` registers repositories (persisted in `~/.superqode/workspace.json`); grep/glob gain an `all_repos` fan-out that searches every registered repo in one ripgrep pass, labeling matches by repo. Absolute paths are honored inside the workspace and permission-gated outside it (`SUPERQODE_ALLOW_EXTERNAL_SEARCH`).
- **Harness over MCP** - `superqode mcp` (stdio, or `--http`) exposes HarnessSpec workflows as MCP tools (`list_harnesses`, `describe_harness`, `run_harness`) for any MCP client, alongside the existing A2A and ACP servers.
- **Adaptive context compaction** - compaction threshold and kept-recent window now auto-scale to the model's real context window and run by default (`SUPERQODE_AUTO_COMPACT=0` to disable).
- **Local context-window detection** - probes the live server for the *loaded* window per backend (Ollama `/api/ps`, llama.cpp `/props`, LM Studio `/api/v1/models`, vLLM/DS4 `/v1/models`). New `:context` command to show/pin/re-detect the window.
- **Post-edit verification** - fast per-file diagnostics (ruff/py_compile, eslint, gofmt, JSON/YAML) run after the agent edits a file, with findings fed back so it self-corrects (`SUPERQODE_VERIFY_EDITS`, `SUPERQODE_FORMAT_ON_EDIT`).
- **Dangling tool-call repair** - synthesizes a tool result for any unanswered tool call (interrupted/cancelled/malformed/resumed), keeping the message history provider-valid.
- **Thinking-log verbosity** - `:thinking normal|verbose|off` (Ctrl+T cycles); calm default folds iterations into a live status with a tidy per-tool trace.
- Documentation: new *Local Context & Compaction* and *Multi-Repo Search & Edit Safety* guides; harness-over-MCP docs.

### Changed

- **Search tools** - grep/glob now spawn ripgrep directly with structured `--json` output (no shell), report truncation/partial results, and steer the model toward subagents for open-ended search.
- **Welcome screen & input box** - responsive centered layout, refreshed messaging, thicker titled prompt box, and trimmed hints bar.

### Fixed

- Streaming agent loop now compacts context - local/BYOK sessions no longer overflow the window (the streaming path previously never compacted).

## [0.1.39] - 2026-06-06

### Added

- **Plan mode** - new `plan_mode` config flag that blocks tool execution in the agent loop, allowing side-effect-free planning and review before any action is taken.
- **Memory system overhaul** - new provider-based memory architecture with `LocalAgentMemoryProvider`, `SpecMemProvider`, `Mem0Provider`, `CogneeProvider`, and `SupermemoryProvider`. Configurable via `memory:` section in `superqode.yaml` with provider-specific settings.
- **Project trust system** - per-user trust store (`~/.superqode/trust.json`) for project workspaces, with risk signal detection for plugins, MCP configs, and hooks. Mark projects trusted/safe via `set_project_trust()`.
- **Transcript export** - conversation transcripts can now be exported to portable JSON/text formats via `transcript_export.py`.
- **Session share artifacts** - new `share_artifacts` module for sharing session context across agents.
- **Pure mode** - `pure_mode.py` for restricted/safe agent operation.
- **Developer workflow documentation** - new `docs/developer-workflows.md` guide.
- **Plan mode tests** (`test_agent_loop_harness.py`), **memory tests** (`test_agent_memory.py`), **project trust tests** (`test_project_trust.py`), **developer workflow doc tests** (`test_developer_workflow_docs.py`), and expanded runtime tests.

### Changed

- `AgentLoop` now checks `config.plan_mode` before executing tools, returning a denied result when active.
- Memory `__init__.py` exports a unified `create_memory_provider()` factory and `available_memory_providers()` discovery function.
- Slash completions, TUI widgets, and QE commands updated for plan mode awareness.

## [0.1.38] - 2026-06-06

### Added

- **OpenAI Codex SDK runtime** (`codex-sdk`) - drive OpenAI Codex from SuperQode using your ChatGPT/Codex login (`~/.codex`), no API key required. A self-contained runtime that owns its own model and auth, with streamed harness events, tool cards, and approval prompts. Models `gpt-5.5` / `gpt-5.4` / `gpt-5.4-mini`. Install with `pip install "superqode[codex-sdk]"`.
- **`:codex` command surface** - `status`, `models`, `model`, `effort`, `sandbox`, `review`, `compact`, plus full thread/session management (`thread`, `sessions`, `resume`, `fork`, `rename`, `archive`, `account`).
- **Claude Agent SDK runtime** (`claude-agent-sdk`) - drive Claude Code from SuperQode using your Anthropic API key (`ANTHROPIC_API_KEY`); the adapter maps the SDK's message/block and permission shapes to SuperQode's harness, with tool cards and approvals. Install with `pip install "superqode[claude-agent-sdk]"` (plus the Claude Code CLI).
- **`:claude` command surface** - `status`, `model`, `permission`, `sessions`, `commands`, `review`.
- **Connection profiles in `:connect`** - product/account-first connection sources (ACP agent, BYOK provider, Local model, Codex subscription, Claude Agent SDK, Antigravity CLI, Advanced runtime) with per-source availability detection, so picking *what* to connect to is separated from the underlying execution engine (`providers/connection_profiles.py`).
- **Antigravity CLI handoff** (`:antigravity` / `:agy`) - `status`, `migrate`, `launch` for Google's local `agy` CLI, offered as a recommended Gemini CLI migration path.
- **Programmatic SDK helpers** - `superqode.codex` (`run_codex`, `stream_codex`, `codex_session`) and `superqode.claude` (`run_claude`, `stream_claude`, `claude_session`) for running Codex/Claude one-shot, streaming typed harness events, or in multi-turn sessions without hand-building an `AgentConfig`. See `examples/codex_sdk_quickstart.py`.
- **Runtime + model status badges** in the TUI status bar, so the active runtime (e.g. `codex-sdk`) and model are always visible.

### Changed

- **`:connect` is now product-first** - the menu leads with the connection source (ACP → BYOK → Local → Codex → Claude → Antigravity → Advanced); the raw runtime/engine picker moved under *Advanced runtime*.
- **`:runtime`** extended to select the new self-contained runtimes (`codex-sdk`, `claude-agent-sdk`) alongside `builtin` / `openai-agents` / `pydanticai` / `adk`, with `:runtime list` reporting availability.
- Prompt completion and slash-command surfaces updated for the new `:codex`, `:claude`, `:antigravity`, and `:connect <source>` commands.
- Dependencies: `openai-codex` pinned to `>=0.1.0b2,<0.2.0`; added `claude-agent-sdk>=0.2.9,<0.3.0` (under the `claude-agent-sdk` extra).

## [0.1.36] - 2026-06-03

### Added

- **Local OS command sandbox** confining shell commands with the operating system's own isolation - macOS Seatbelt (`sandbox-exec`) and Linux Bubblewrap (`bwrap`). Modes via `SUPERQODE_SANDBOX` (`off`, `workspace-write`, `read-only`, `danger-full-access`) and the `:sandbox` command. See [Safety & Permissions](docs/advanced/safety-permissions.md#local-command-sandbox-os-level).
- **Command safety classification** that auto-runs known read-only commands (no prompt), gates writes/network, and blocks destructive ones. Obfuscation-aware: commands are canonicalised before analysis, and dynamic constructs (`$(...)`, backticks, `eval`, pipe-to-shell) can never be classified safe.
- **Network destination allowlist** so trusted installs (PyPI, npm, crates, GitHub, …) run without prompts while arbitrary egress is gated. Extendable via `SUPERQODE_NET_ALLOW`; `SUPERQODE_NET_STRICT` denies untrusted destinations.
- **Rewind & transcript overlay** (`Ctrl+R`, double-`Esc`, or `:rewind`) that truncates the agent's stored history to an earlier message and reloads it for editing.
- **`@` file mentions** - a live fuzzy file picker in the prompt that inlines referenced file contents on submit.
- **Live streaming markdown** so assistant responses render formatted as they stream.
- **`:theme`** picker with multiple accent themes (persisted to `~/.superqode/config.json`).
- **`:export`** to write the conversation to a self-contained HTML file.
- **`:compare <models>`** to re-run the last message across several models/runtimes concurrently and read the answers side by side.
- **`create_skill` tool** making the agent self-extensible - it can author a new `SKILL.md` that is hot-loaded and immediately invocable.
- **BYOK via models.dev** - a dynamic provider catalog and on-the-fly provider synthesis (`providers/catalog.py`, `providers/dynamic.py`) so any models.dev provider can be connected with an API key, with new models appearing without manual edits. Live `/v1/models` discovery (`providers/live_models.py`) lists a provider's currently-available models.
- **Hugging Face model toolchain** (`providers/huggingface/fetch.py`, `convert.py`) - Hub search, dry-run size preview, resumable downloads, local cache scan/delete, and MLX convert + upload. The converter auto-detects text (mlx-lm) vs multimodal (mlx-vlm) models.
- **`superqode models` command group** - `hub`, `download`, `show`, `providers`, `convert-mlx`, `cached`, `rm`, plus `connect setup` guidance.
- **In-process MLX engine** (`providers/local/mlx_engine.py`, `_mlx_worker.py`) with a family-aware tool-call parser (`mlx_tools.py`) for Qwen / Gemma / generic-JSON formats.
- **Gemma-optimized harness profiles** - the model policy routes the whole tool-capable Gemma family (Gemma 3 and 4) to a Gemma-tuned profile (minimal system prompt, strict-JSON tool calls).

### Changed

- Unified the product tagline to **"Your Portable Coding Agent Harness"** across the TUI welcome screen, README, docs, and package metadata, with a refreshed welcome subheading.
- Updated the README header image and documentation logo.
- **Family-based local tool gating** - Gemma 3/4, Qwen 2.5/3, and Llama 3.1+/4 get tools; Gemma 1/2 and Llama 3.0 do not. The agent loop falls back to family detection for custom local tags not in the model registry.
- **Gemma context windows** - modern Gemma (3/4) now use a practical 32K `num_ctx` (matching the Llama/Qwen treatment) instead of the legacy 8K, and Ollama reports their true 128K capability; Gemma 1/2 stay at 8K.
- Dependencies: `mlx-lm` pinned to `>=0.31` (adds Gemma 4 support) and `mlx-vlm` added for multimodal models.

### Fixed

- Rewrote the optional `python_repl` (Monty) tool against the real `pydantic-monty` API; it previously targeted a non-existent API and failed at runtime. Each call now runs in a fresh, fully isolated sandbox (no host filesystem, network, or third-party imports), and the `pydantic-monty` version constraint was corrected.
- **Ollama models not listing** in the TUI - model parsing crashed on `"families": null` (returned by many Ollama models), making model discovery silently return an empty list.
- **Could not exit the TUI from selection pickers** (local LM Studio / MLX / Ollama, BYOK, ACP) - `:exit` / `:quit` / `:q` now work from any picker, and a command/shell line typed inside a picker is no longer swallowed by item selection.
- **TUI freeze on quit** - the exit sequence cancelled Textual's own message pump (via `asyncio.all_tasks()`), freezing the app so it had to be killed; it now shuts down cleanly.

## [0.1.35] - 2026-06-02

### Added

- `codex-sdk` runtime backend for the official OpenAI Codex Python SDK, available through `superqode[codex-sdk]`, runtime selection, HarnessSpec backend selection, normalized harness events, and documented install/use guidance.
- Codex SDK runtime tests covering registry integration, missing-extra behavior, response translation, streaming deltas, and permission callback handling.
- Runtime documentation that explicitly states `reference/codex/sdk/python` is reference material only; SuperQode uses the published `openai-codex` package.

### Changed

- TUI output polish for cleaner final-message rendering, tool/log presentation, command completion behavior, and conversation-history ergonomics.
- Runtime and harness backend documentation now include `codex-sdk` alongside builtin, ADK, OpenAI Agents, DeepAgents, and PydanticAI.

### Fixed

- Slash command completion now exposes the long-form `:connect` command reliably instead of depending on ambiguous one-letter aliases.
- Codex SDK runtime unresolved `ASK` approvals are rejected by default until interactive approval bridging is implemented, avoiding silent auto-approval.

## [0.1.34] - 2026-05-31

### Added

- Local code search for DS4/local models: `SUPERQODE_SEARCH_ROOTS` allowlists extra **read-only** repo roots (outside the working directory, `os.pathsep`-separated) that search/read tools (`repo_search`, `grep`, `glob`, `code_search`, `read_file`, `list_directory`) may access - so a local model can search a downloaded/cloned repo. Writes, edits, and shell stay confined to the working directory. See [Local Code Search](docs/providers/local.md#local-code-search-no-web-access).
- `code_search` (semantic symbol/definition/reference search) added to the DS4/local tool profile.
- DS4/local system prompts now steer toward local search (`repo_search`/`grep`/`code_search`/`read_file`) and state that no web access is available; configured search roots are listed in the prompt.
- DS4 connect now warms the model (one-token request) with a live elapsed-time indicator, so the user's first real prompt isn't the one paying DS4's one-time cold-load cost. Opt out with `SUPERQODE_DS4_WARMUP=0`.

### Changed

- DS4 model context window now reflects the live `ds4-server --ctx` value reported via `/v1/models` instead of a hardcoded 1M default, so iteration/compaction budgets match the running server.
- `web_search` now degrades gracefully when offline/network-restricted: it returns actionable guidance to use local search tools instead of a raw error.

### Fixed

- `grep` tool passed `--git-ignore` (not a valid ripgrep flag), which made ripgrep exit with an error that was swallowed as "No matches found"; removed the flag and surfaced real search-command failures.
- ACP runs no longer fail when the selected model is the catalog-fallback "OpenCode Default" (`opencode/auto`): the placeholder is normalized so the agent uses its own default model instead of returning an empty response.
- **OpenCode model selection** now takes effect: opencode ignores the `model` field in `session/new` and always started on its default (so every pick ran `big-pickle`). The ACP client now follows up with `session/set_model` for the requested, advertised model after creating the session.

## [0.1.27] - 2026-05-23

### Added

- SuperTUI slash-command improvements for runtime, harness, status, usage, sessions, MCP, and approval workflows.
- OpenAI Agents runtime event mapping for richer tool-search, MCP, and result graph events.

### Changed

- BYOK provider model lists now prefer current models.dev data and replace stale built-in model lists when live data is available.
- Google BYOK defaults now expose only the current Gemini Pro and Flash choices: `gemini-3.1-pro-preview` and `gemini-flash-latest`.
- DS4 documentation now positions DS4 as the preferred local DeepSeek V4 Flash path over generic MLX serving.

### Fixed

- MCP auth storage now respects runtime `HOME` changes and skips unusable keyring backends cleanly.
- CI formatting drift in harness, main CLI, TUI, and harness spec tests.

## [0.1.26] - 2026-05-20

### Added

- Harness event graph persistence for file and SQLite stores, with typed nodes and edges derived from normalized harness events.
- `superqode harness events` and `superqode harness graph` commands for inspecting persisted run timelines and graph structure.
- `superqode harness doctor` for preflight checks across backend installation, spec compatibility, sandbox policy, event-store readiness, rich-event support, approvals, and MCP config paths.
- Rich PydanticAI harness streaming that maps `run_stream_events` into model, tool, result, and approval graph events.
- Rich OpenAI Agents SDK harness streaming that maps SDK stream events into model, tool, approval, and sandbox graph events.
- Rich DeepAgents harness streaming that maps graph streams into model, tool, subagent, memory, sandbox, and result graph events.
- Ready-to-run harness examples for builtin coding, no-tool reasoning, PydanticAI, DeepAgents, OpenAI Agents SDK, Google ADK, Gemma4, and DS4.
- Documentation page for choosing, validating, running, and customizing harness examples.

## [0.1.25] - 2026-05-20

### Added

- PydanticAI runtime support with optional `superqode[pydanticai]` and `superqode[pydanticai-logfire]` extras.
- SuperQode tool bridge for PydanticAI using JSON-schema tool definitions.
- PydanticAI harness backend support for coding specs, no-tool specs, streaming, deferred approvals, native MCP config loading, fallback models, typed-output-friendly runs, and Logfire tracing.
- Prefect and DBOS durable execution wrappers through `runtime.config.pydanticai.durable`.
- Runtime backend documentation for PydanticAI configuration, capabilities, and limits.

### Changed

- Runtime backend documentation is now included in the MkDocs navigation.

### Fixed

- PydanticAI backend capability notes now reflect implemented durable wrapper support.
- Fixed a stale troubleshooting anchor in the documentation.

## [0.1.24] - 2026-05-19

### Added

- HarnessSpec v2 API with declarative specs, built-in templates, YAML/JSON loading, and a compiler bridge to the existing headless profile path.
- Harness kernel and sessions with run storage, typed events, typed output parsing, model policy resolution, sandbox policy helpers, and workflow modes for single, chain, parallel, router, orchestrator, and evaluator-optimizer runs.
- CLI surface for harness specs:
  - `superqode harness list-templates`
  - `superqode harness list-backends`
  - `superqode harness init`
  - `superqode harness validate`
  - `superqode harness inspect`
  - `superqode harness run`
- First-class harness backend names for `builtin`, `adk`, `openai-agents`, `deepagents`, and `pydanticai`.
- Backend streaming contract with normalized delta and end events.
- Gemma4, DS4, DS4 fast local, coding, and no-tool harness templates.
- No-tool model-only flavor for runs that intentionally avoid tools, filesystem access, shell access, and hidden repository context.
- Harness-backed approval flow for OpenAI Agents SDK pauses, including pending approval events, JSON output, TUI `:approve`, and TUI `:reject`.
- Backend capability inspection for HarnessSpec runs, including `superqode harness inspect`, backend availability lookup, approval support reporting, and early warnings for unsupported backend/spec combinations.
- Model-policy compatibility warnings for harness backends that may not honor reasoning, temperature, or max-iteration constraints.
- HarnessSpec JSON Schema output via `superqode harness validate --schema`.
- `SQLiteHarnessStore` for indexed harness sessions, runs, and events.
- `superqode.patch_harness` namespace for legacy patch validation primitives, with compatibility re-exports from `superqode.harness`.

### Changed

- Product documentation now positions SuperQode around harnesses, runtimes, model policy, sandbox policy, typed outputs, workflows, and run/session storage.
- Runtime-backed harness execution now applies effective model policy for prompt level, tool profile, reasoning, temperature, iteration limits, and session history.

### Fixed

- DS4 and Gemma4 local policies now clamp reasoning and tool-call behavior for compact local model execution.
- Harness backend registry now exposes optional framework adapters explicitly instead of hiding them behind a generic runtime wrapper.

## [0.1.23] - 2026-05-18

### Added

- **Pluggable agent runtime** (`superqode.runtime`): the agent loop is now a swappable backend. Choose with `--runtime`, `superqode.yaml: runtime:`, or `SUPERQODE_RUNTIME=`. CLI > YAML > env > builtin default.
- **Three runtimes shipped**:
  - `builtin`: wraps SuperQode's native AgentLoop (default; zero behavior change for existing users).
  - `adk`: Google Agent Development Kit (`pip install superqode[adk]`, requires `google-adk>=1.33.0,<2.0`). Bridges SuperQode tools as ADK `BaseTool` subclasses.
  - `openai-agents`: OpenAI Agents SDK (`pip install superqode[openai-agents]`, requires `openai-agents>=0.17.2`). Bridges tools as `FunctionTool`s with real `needs_approval` HITL, native MCP support, `LitellmModel` for non-OpenAI providers, JSONL session persistence via `SuperQodeSession(SessionABC)`.
- **CLI**: `superqode runtime list` (status table with `--json`), `superqode runtime doctor [name]` (probes optional deps + module imports), `superqode runtime doctor agents-md` (resolved instruction chain).
- **TUI**: `/runtime list`, `/runtime <name>` (mid-session swap), runtime badge in the status bar.
- **HITL for OpenAI Agents**: `:approve [N] [always]` / `:reject [N] [always] ["message"]` slash commands surface pending tool approvals; runs paused with `stopped_reason="needs_approval"` are auto-announced in the conversation log.
- **SandboxAgent integration** for `openai-agents` runtime: recognizes 9 sandbox backends (`local`, `docker` ship in-SDK; `e2b`, `daytona`, `modal`, `vercel`, `runloop`, `blaxel`, `cloudflare` recognized with install hints). When `sandbox_backend` is set, constructs `SandboxAgent` with a `Manifest` that mounts the working directory.
- **AGENTS.md compatibility** with OpenAI Agents SDK conventions: AGENTS.md is canonical; CLAUDE.md is a legacy fallback only loaded when AGENTS.md is absent in the same directory. Deeper-nested files take precedence (parent → child concatenation order).
- New extras in `pyproject.toml`: `adk`, `openai-agents` (with `[litellm]` sub-extra transparently pulled in).
- `docs/runtimes.md`: user-facing documentation for runtime selection.

### Fixed

- AGENTS.md / CLAUDE.md ordering: when both existed in the same directory, CLAUDE.md was previously appended *after* AGENTS.md, effectively overriding it. Now AGENTS.md wins.

### Changed

- `__version__` aligned with `pyproject.toml` (was `0.1.20`, now matches the package version).
- README key-features table gained a "Pluggable runtimes" row.

## [0.1.11] - 2026-02-07

### Fixed

- OpenAI BYOK routing for newer Codex models (`gpt-5.3-codex`) with provider-qualified model handling.
- OpenAI BYOK fallback behavior when account/model rollout differs (retry path to compatible Codex model IDs).
- BYOK streaming empty-response fallback to non-streaming completion to avoid silent failures.

### Changed

- Updated BYOK + ACP model catalogs to include `gpt-5.3-codex` and `claude-opus-4-6` and highlight them as latest/new in picker logic.
- Refreshed default model recommendations and aliases for OpenAI/Anthropic.

## [0.1.9] - 2026-01-31

### Added

- **Amp ACP Support**: Full integration with [Amp](https://ampcode.com) AI coding agent via [acp-amp](https://github.com/SuperagenticAI/acp-amp) adapter
  - New agent definition: `ampcode.com.toml`
  - TUI support: `:connect` → ACP → Amp
  - CLI support: `superqode connect acp amp`
  - Multi-turn conversations with thread continuity
  - MCP server integration
  - Install via `uv tool install acp-amp` or `npm install -g @superagenticai/acp-amp`

### Changed

- Updated ACP agent count from 14 to 15 official agents
- Added Amp to agent registry, icons, and routing

## [0.1.7] - 2026-01-30
- Add Kimi K2.5 Free model to OpenCode ACP/BYOK lists and mappings.
- Set OpenCode ACP session model when selected (avoid default fallback).
- Remove hardcoded model query interception so the agent answers directly.

## [0.1.5] - 2026-01-28
- Expand QE role job descriptions for power roles (unit, integration, api, ui, accessibility, security, usability).
- Highlight power roles in TUI role listing and selection with customization tips.
- Show power-role customization tips after project initialization.

## [0.1.6] - 2026-01-29
- FastAgent command fix.
- MLX model listing and timeout improvements.

## [0.1.4] - 2026-01-26

### Fixed

- Fixed slow binary startup time by switching to One-Dir bundle format.
- Resolved Pydantic `OSError` in PyInstaller builds.
- Fixed `install.sh` to work without `sudo` and handle path correctly.

### Changed

- Renamed QIR (Quality Investigation Report) to QR (Quality Report) for consistency.
- Simplified GitHub Action by removing `deep` mode and adding `run-linter` option.
- Added explicit security tester warnings in GitHub Action.
- Updated release packaging script to bundle supporting scripts.

## [0.1.3] - 2026-01-25

### Changed

- Version bump to 0.1.3

## [0.1.2] - 2026-01-24

### Changed

- Version bump to 0.1.2

## [0.1.0] - 2026-01-23

### Added

- **SuperQode TUI**: Interactive terminal UI for development and exploratory QE workflows
- **Automation CLI**: CI/CD entry points for automated project checks
- **Ephemeral Workspace Model**: Sandbox-first execution with automatic revert
  - Snapshot isolation (file-based)
  - Git snapshot isolation (stash-based)
  - Git worktree isolation (for deeper sandboxing)
- **Multi-Agent QE Architecture**: Multiple agents cross-validate findings
- **Quality Reports (QRs)**: Forensic artifacts documenting issues and fixes
- **Role-Based Testing**: Configurable QE personas (security_tester, api_tester, unit_tester, etc.)
- **Provider Abstraction**: BYOK support for multiple LLM providers
  - LiteLLM gateway (Anthropic, OpenAI, Google, etc.)
  - Ollama support for local models
  - OpenResponses gateway for community models
- **Allow Suggestions Mode**: Optional mode for agents to propose and verify fixes
- **Noise Filtering**: Configurable false-positive filtering for QE findings
- **Constitution System**: Guardrails for agent behavior

### Configuration

- `superqode.yaml` project configuration
- `superqode-template.yaml` full configuration template
- Environment variable support (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, etc.)
- User config (`~/.superqode.yaml`) with project overrides

### Known Limitations

- Test coverage is limited; contributions welcome
- Documentation is evolving; some features may have sparse docs
- Enterprise features require additional licensing

### Security

- All changes are sandboxed; production code is never modified by default
- Human-in-the-loop approval required for all suggestions
- Self-hosted, privacy-first design

### License

- Released under AGPL-3.0
