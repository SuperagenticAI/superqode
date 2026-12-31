# SuperQode for macOS public beta

## 2.53.3 (build 139)

This release includes the SuperQode 2.53.3 Python engine.

- Choose **Build and review** for a small edit. For documentation changes, Quorum can show reviewers exactly which line changed, including whether line endings were preserved.
- When a review pauses for evidence, open **Build review notes** to see what the reviewer needs. **No test stage** identifies runs that finished with review alone.
- Watch the current agent activity on SuperagentOS. Teams with parallel review enabled can challenge separate proposals at the same time.

## 2.53.2 (build 138)

This release includes the SuperQode 2.53.2 Python engine.

- Set **Reasoning** on individual Codex, Grok, Antigravity and Claude Code cards. Open **Advanced settings** to choose models and adjust **Time per call** without changing your CLI preferences.
- On SuperagentOS, Grok defaults to Grok 4.7 Build Fast with low reasoning effort. Review the selected machine’s CLI versions and confirm any missing installations before you start.
- If Antigravity updated itself in a managed VM, Quorum can restore a saved version that matches the installation record. It keeps the updated files.
- In a SuperagentOS **Plan → Build → Test** workflow, Build reviewers get the SuperGauge results for the current candidate. Test verifies the agreed candidate again. Review the evidence in **SuperTrace** before applying.

## 2.53.1 (build 137)

This bug-fix release bundles Python engine 2.53.1 and pairs with iOS, watchOS, and Widget Companion 0.3.1 (build 22).

- **Default-pair Companion Quorum launch:** Paired iPhones and iPads using default permissions can now launch Quorum workflows and Factory Quorum loops without granting Git staging (`review`). Approval-gated actions (Factory human gates and Apply) and project isolation remain enforced.
- **Per-device Remote permission toggles:** Open **Settings -> Remote** and expand **Permissions** under any paired device to toggle `tasks`, `cancel`, `steer`, `evaluate`, `approve`, `review`, `superagents`, `edit`, `queue`, `restore`, and `optimize` without re-pairing.
- **Paused workflow resume & scoped history:** Added lease-bound Quorum resume (`quorum.workflow.continue`) with stale-attempt checks and checkout-scoped listing before applying mobile history limits.
- **Companion `0.3.1` (build `22`):** Surfaces active and historical Quorum projects first, loads projects concurrently with a single Watch refresh, shows explicit history load errors with **Retry**, and adds **Resume workflow** for eligible paused or stopped runs.

## 2.53.0 (build 136)

This version syncs the macOS app version with bundled Python engine 2.53.0 and pairs with iOS, watchOS, and Widget Companion 0.3.0 (build 21).

- **Quorum multi-agent workflows** span US labs (Codex, Claude Code, Antigravity, Grok), China frontier CLIs (Qwen Code, Kimi Code), local AI engines (Ollama, LM Studio, llama.cpp, MLX), and isolated SuperagentOS VMs with digest-bound Apply, atomic rollback, macOS `kqueue` cutoff, and isolated recovery archives.
- **Persistent SuperagentOS coding threads** maintain a dedicated `/work/thread-*` workspace per conversation with native Codex session resume, 3-way Mac/VM sync, explicit Review & Apply, and verified VM workspace cleanup on thread delete.
- **Bidirectional Factory and Quorum bridge** imports `.superqode/factory.yaml` into Quorum with preserved human gates, launches Quorum loops directly from Factory Studio, and previews, saves, or exports portable Factory YAML.
- **New Thread, CLI catalog, Web Search & Composer** streamline onboarding with a branded connection picker, CLI discovery catalog, inline Web Search API key Save & Use with Return support, and a spacious expanded prompt box (80 pt to 220 pt).
- **Companion 0.3.0 (build 21)** adds SuperagentOS thread visibility, VM diff Review & Apply, Quorum workflow monitoring and launch, digest-bound Factory human-gate approvals, and Factory Quorum loops on iPhone and iPad.

## 0.8.58 (build 135)

This version bundles Python engine 2.52.0.

- Open SuperagentOS from Quorum, start a machine and check which agents are ready. Follow guest activity while reviewers work in parallel.
- Preview the Debate Room before starting a run. Read Markdown responses in the collaboration board and open SuperTrace from the sidebar to inspect run details.

## 0.8.55 (build 132)

This version targets Python engine 2.51.1. Publication is manual.

- Start with a local model and a suggested native harness. Check an edit on a sample file, or choose a private Factory worker.
- Use Project Desk to find decisions, inspect test evidence and reopen a run. Preview an installed Quorum team and a call budget before starting. Automatic team selection is optional.

- Explore four starter harnesses, run a sample, or build a Factory from the guided demo. The six feature destinations and connected prompt stay in place.
- [Run a task with Quorum](../../docs/local-workflows.md), follow repair rounds, and explicitly apply a reviewed candidate. The release panel never publishes a build. Try an installed Ollama model as a reviewer.
- Inspect Superagent recall, skip memory for one turn, draft a WorkOrder or save a verified decision with evidence. Queued work retains the selected controls.
- Ask and Auto-edit override previous conversation grants. Phone tasks use the Mac profile's permission level. A custom invitation can be read-only. Existing devices need a new custom pairing to administer Superagents and memory.

## 0.8.54 (build 131)

This version bundles Python engine 2.50.5. Publication is manual.

- **Phone task permissions**. Remote Access → Project access gains a "Phone task permissions" picker per shared connection: **Auto-edit** (default - edits run, shell commands ask) or **Full** (edits and commands run without prompts). Tasks and queued work started from your iPhone now run under the level the Mac chose; the phone can never raise its own permission, and each shared profile row shows its current level.
- **"Allow for this conversation" now lasts**. Conversation-scope approvals are remembered, so later turns of the same conversation - including replies sent from the iPhone - keep running in Full instead of resetting to Auto-edit. Switching a session back to Ask/Auto-edit re-enables prompts. MCP runs still require per-action decisions.
- No iOS changes: existing companion builds pick up both behaviors from the engine.

## 0.8.53 (build 130)

This version bundles Python engine 2.50.4. Publication is manual.

- **Manage Superagents from iPhone** (iOS 0.2.6, build 19). Paired iPhones can now create Superagents in shared Git repositories, rename them, edit role/memory/status, and delete them (delete requires the approval-grade device grant). New sessions started from the phone can bind to a Superagent, and Watch rows open a glanceable detail with handoff to iPhone.
- Security model unchanged: companion writes stay inside the device's shared-project grants, responses never expose repository paths or session internals, and every write keeps idempotency keys, audit logging, and revocation checks. Non-Git folders get a clean "continue as a session" error - never a silent `git init`.
- Older Macs degrade gracefully: the new iOS buttons hide unless the Mac advertises the `superagents_manage` capability.

## 0.8.52 (build 129)

This version bundles Python engine 2.50.4. Publication is manual.

- **New terminal-prompt Superagent avatar**. A 21st bot mark joins the picker: a chunky `>` chevron with an inked cursor block on a deep terminal-green tile, in the same filled-block style as the rest of the family. Existing Superagents keep their faces - the deterministic hash still covers the original 20 - and the new mark syncs to iPhone (iOS 0.2.5, build 18).

## 0.8.51 (build 128)

This version bundles Python engine 2.50.3. Publication is manual.

- **Superagent avatars sync across devices**. The chosen bot mark is now stored with the Superagent itself, so the iPhone shows the same face as the Mac. Choices made by earlier builds are published automatically on the next refresh; agents without an explicit choice keep the shared deterministic face.

## 0.8.50 (build 127)

This version bundles Python engine 2.50.3. Publication is manual.

- **Redesigned Superagent avatars**. The 20 robot faces are now minimal brand bot marks - flat geometric glyphs (dots, visors, orbits, brackets, signal bars) in the SuperQode purple/pink/orange family instead of cartoon faces. Existing Superagents keep their deterministic faces, matched on iOS.
- **Branded Superagent creation**. The create sheet shows a pulsing brand-gradient birth orb with a live name/role preview, brand-tinted surfaces and picker rings, and a SuperQode-purple Create action.
- **Quorum visibility & control**. Live progress polling in the review/workflow sheets, explicit failure reasons, running workflows no longer labeled "Failed", and delete for reviews/workflows with worktree cleanup and in-flight delete protection. Quorum is marked experimental in the hub and both run sheets.
- **Honest CLI wrapper errors**. Quota-exhausted, not-signed-in, and rate-limit CLI failures produce actionable messages; the workflow sheet lists unavailable CLIs with reasons and disables Run when none are installed.
- **Brand mark everywhere**. SuperQode's own harnesses (Core, WorkBench, RLM, Silicon, …) wear the brand mark instead of generic glyphs, including recorded routes with empty icon keys.
- **Top-bar visibility**. New harness + model connection pill and paired-device count (iPhone/Watch) in the toolbar.

## 0.8.46 (build 123)

This version bundles Python engine 2.50.1. Publication is manual.

- **Reorganized Sidebar Groups & Standalone Protocol Pages**. Organized navigation into **BUILD** (`Threads`, `Superagents`, `Quorum`), **Studios** (`Harness Studio`, `Factory Studio`, `Local AI`, `Recursive Agents`), **Quality** (`SuperTrace`, `Evaluate`, `Optimize`, `SuperClaw`), **Protocols** (`ACP`, `MCP`, `A2A` as separate standalone pages), and **All Features**.
- **Prominent Start Quorum Review Action**. Placed a direct **Start Quorum Review** button right below the detected CLIs on the Quorum page so starting a review is immediately obvious.

## 0.8.45 (build 122)

This version bundles Python engine 2.50.1. Publication is manual.

- **Cleaner Grouped Left Sidebar**. Simplified navigation into **BUILD** (`Threads`, `Superagents`, `Quorum`), collapsible **Studios** (`Harness Studio`, `Factory Studio`, `Local AI`), collapsible **Inspect & Quality** (`SuperTrace`, `SuperClaw`, `Quality`, `Protocols`), and a standalone **All Features** row.
- **Refined Native Styling & Superagent Management**. Replaced bright high-contrast gradients with subtle native macOS surfaces, renamed `MY AGENTS` to `SUPERAGENTS`, added **Delete Superagent** with confirmation (never touches Git files), and kept both **+ New Superagent** and **Quorum Review** pinned in the header.

## 0.8.44 (build 121)

This version bundles Python engine 2.50.1. Publication is manual.

- **🤖 Superagents & ⚖️ Quorum Visual Refresh**. Permanent sidebar and Home shortcuts for **🤖 Superagents** (purple-to-pink gradient) and **⚖️ Quorum** (pink-to-orange gradient), recent linked sessions directly inside Superagent cards, expandable Quorum receipts, and narrow-width toolbar menu polish.
- **Factory Compilation & SkillOpt Safeguards**. Fixed Quorum Factory preset compilation (`quorum-review` subscription route) and hardened SkillOpt evaluation against zero-score tie passes and held-out leakage.
- **iOS & watchOS `0.2.3 (build 15)`**. Matching 🤖 Superagents and ⚖️ Quorum branding, discoverable empty states before setup, improved Watch layouts, and automatic Quorum review refresh.

## 0.8.43 (build 120)

This version bundles Python engine 2.50.0. Publication is manual.

- **SuperQode Quorum × Superagents (Q0-Q5)**. Run independent Pair or Panel code reviews using your preauthenticated official CLIs (`agy`, `codex`, `grok`) with paid API-key stripping, read-only isolated snapshots, 5-criterion phase rubrics (`plan`, `build`, `qa`, `release`), opt-in bounded single-repair Factory loops, verified SpecMem lessons, and **Save as Factory…** preset generation.
- **Local-First SpecMem & Git-Backed Superagents**. Zero-LanceDB SQLite + FTS5 + SHA-256 freshness memory engine with repository/agent scoping, provenance, transactional correction/consolidation, Forget tombstones, and optional Memory Off / native CLI memory preservation.
- **Harness Studio & Factory Studio Navigation**. Added an always-visible top-level Studio switcher (**Threads**, **Harness Studio**, **Factory Studio**, **Local AI**), a redesigned Harness Studio bar with a **My Harnesses** quick-switcher, and a wider Factory Studio sidebar with sibling sub-navigation pills.
- **Themes, Inline Artifacts & Companion Continuity**. Added native themes, safe inline image artifact previews, CLI-only Mac project sharing, Git worktree support, iPhone Superagent memory & Quorum views (iOS `0.2.3` build `14`), and Apple Watch `"Quorum · Needs You"` alerts.

## 0.8.42 (build 119)

This version bundles Python engine 2.49.0. Publication is manual.

- **One native RLM harness**. Connect, Harness Switcher, Harness Studio, Harness Hub, and Recursive agents now show a single **RLM** harness instead of separate preset rows. Choose **This Mac**, **Docker**, or **Monty** inside project settings (`.superqode/rlm.yaml`).
- **Automatic INTELLECT-4 optimization**. Selecting `prime-intellect/intellect-4` or `prime-intellect/intellect-4:free` on OpenRouter enables persistent async Python (`ipython` + `wait`), exact-match edits, durable background shell jobs, recoverable child agents, kernel-preserving compaction, and `:free` no-fallback protection.
- **Improved Recursive agents & Agents Inspector**. View active tools, shared call usage across the session family, live child results, and conversation-scoped controls. External agents (A2A) remain optional and off by default.

## 0.8.41 (build 118)

This version bundles Python engine 2.48.1. Publication is manual.

- Streamable HTTP MCP connections use `httpx2.Timeout`, so Silicon and other HTTP MCP servers can connect from the bundled engine.

## 0.8.40 (build 117)

This version bundles Python engine 2.48.0. Publication is manual.

- The Mac MCP page uses the official Swift SDK 1.0.0 on macOS 15 or later for hosted discovery, inspection tasks and private harness tasks. macOS 14 keeps the JSON client.
- **Run inspection** checks SuperQode's public endpoint as a local MCP task. Progress, cancellation and a copyable report stay on the Mac.
- **Private harness tasks** copies a one-minute stdio configuration for `SuperQodeMCP --runs`. Approvals stay on the Mac or an authorized iPhone. After an engine restart, interrupted runs need a reviewed retry.
- Events and interactive Apps HTML remain disabled.

## 0.8.39 (build 116)

This version bundles Python engine 2.47.0. Publication is manual.

- Workbench uses the updated Monty runtime for read-only Code Mode programs.
- Concurrent tool calls retain their identities and interrupted model streams report failures.
- Compact catalogs and experimental background compaction remain off by default. ATIF v2 export is available separately through the Python CLI.

## 0.8.38 (build 115)

This version bundles Python engine 2.46.1. Publication is manual.

- Local coding offers 1K, 2K, 4K and 8K output limits, with 2K selected by default.
- Local summaries are bounded, loaded server context is respected, and DS4 desktop thinking defaults to Off.
- Workbench respects compact model-family defaults. Streamed harness errors are reported as failures.
- Qwen4 thinking uses native Ollama levels. CodeGem can fall back to JSON tools after an explicit native parser rejection.
- LiteRT-LM is available as an experimental compatible-server template. It does not install packages or download models.

## 0.8.37 (build 114)

This version bundles Python engine 2.46.0. Publication is manual.

- **DwarfStar · DS4 is a first-class Local AI engine** beside MLX, Ollama, and LM Studio. Existing `ds4-server` builds and configured `ds4flash.gguf` weights are detected without a new setup, a configured model stays selectable while the server is stopped, and **Start coding** can launch and bind it.
- Configure DS4 from Local AI with setup guidance for an existing upstream build, optional vision encoder, and SSD streaming. SuperQode still does not build DwarfStar or download weights automatically.

## 0.8.35 (build 112)

This version bundles Python engine 2.43.1. Publication is manual.

- A long Grok CLI reply keeps its opening. Token fragments are folded before the 1,200-event window, so the transcript no longer starts mid-sentence. The note that the latest part of the reply is showing appears only when the reply text itself does not fit.

## 0.8.34 (build 111)

This version bundles Python engine 2.43.1. Publication is manual.

- Installed CLIs includes Grok CLI beside Grok (ACP). Grok CLI runs the installed `grok` CLI with your `grok login`, the same way as Codex CLI and Antigravity CLI. The iPhone CLIs tab lists both once this Mac build is running.

## 0.8.33 (build 110)

This version bundles Python engine 2.43.1. Publication is manual.

- A local Gemma model on CodeGem can save a Google API key on the Local model screen. Image, speech, music, video, and research requests call the Gemini API CLI with that key.

## 0.8.32 (build 109)

This version bundles Python engine 2.43.1. Publication is manual.

- CodeGem calls the Gemini API CLI with an AI Studio key. Images, speech, music, video, analysis, captions, decisions, and Deep Research stay on disk. The helper accepts that key only.

## 0.8.31 (build 108)

This version bundles Python engine 2.43.0. Publication is manual.

- The iPhone Native list shows SuperQode harnesses only. Workbench is recommended, then SystemOne, Core, PiPy, RLM, No-Tool, Apple on-device, CodeGem, and Silicon. Other integrations stay on the Mac.
- Pairing a phone adds new projects automatically. They start on Workbench. An installed CLI with a subscription stays available on the phone.
- The Mac status pill shares the open project in one click. Removing a project, or turning it off for one phone, keeps it from coming back on its own. The share limit stays at 20 projects.

## 0.8.21 (build 98) - prepared for release

This version is configured to bundle Python engine 2.38.0. Publication is manual.

- Open **Evaluations → Security review · SuperClaw → Review reports…** to inspect a SuperClaw JSON report without adding another sidebar item.
- Choose **Demo reports** for passing and failing offline mock reports generated in the cloud. The app checks their recorded hashes; the examples are labelled as demonstrations rather than vendor security results.
- Review failed checks, severity, OWASP identifiers, evidence and remediation. Incomplete and not-run reports remain separate from passed checks.
- Larger, colour-coded controls distinguish **Review reports** (purple), **Import report** (blue) and **Demo reports** (orange), with icons and text labels.
- The reviewer does not launch agents, install SuperClaw, execute report commands, fetch URLs or open referenced trace files. Imported reports remain unverified advisory evidence.
- Developer previews using `SUPERQODE_STATE_DIR` keep draft recovery beside their isolated engine state.

## Main source validation (unreleased)

Main prepares Python engine 2.38.0 and SuperGauge checker 0.3.0 for local tests. Rebuild the native app and its bundled engine from this source to exercise these changes; an existing downloaded app does not update from Git. No native app release or tag is created.


## 0.8.19 (build 96)

This version is configured to bundle Python engine 2.37.20.

- Open **Factory Studio → Build → Open Factory Spec** to create and run a disposable OFS factory, review its human gate, and inspect its definition, execution receipts, and candidate patch.
- The demonstration uses a real native worker in a private repository clone, with clearly labelled scripted decisions and no API key requirement. It leaves the selected project unchanged and does not publish the candidate.
- The Python package includes the OFS preview CLI, schema validation, supported local execution profile, automation intake, schedules, and benchmarks. See the OFS implementation guide for execution limits.

## 0.8.13 (build 90)

This build bundles Python engine 2.37.13.

- **~9× faster cold start over persistent HTTP/2.** Doubleword, Amazon Bedrock API key, OpenAI, Anthropic (`/v1/messages`), OpenRouter, DeepSeek, Z.AI, Qwen/Alibaba, Moonshot, Meta, Together, Fireworks, Baseten, and Modal stream directly over a persistent HTTP/2 `httpx` pool without importing LiteLLM (`SUPERQODE_DISABLE_FAST_HTTP=1` opts out).
- **Snappier macOS token streaming.** Active transcript updates poll at 30 ms (~33 fps) instead of 100 ms.
- **OpenRouter live models, exact cost & reasoning.** OpenRouter now supports live `/v1/models` discovery, exact `usage.cost` reporting, `HTTP-Referer` / `X-Title` headers, and PiPy reasoning effort.
- **Consistent `.gitignore` enforcement & dangerous-only guardrails.** `list_directory` and PiPy search honor `.gitignore` everywhere, and Auto/Full mode runs silently while only prompting on genuinely dangerous commands (`rm -rf`, `git push`, `git reset --hard`, `git clean -f`, `DROP TABLE/DATABASE`, `sudo`, `chmod 777`, `mkfs`, `dd`), honoring **Allow for this conversation**.

## 0.8.12 (build 89)

This build bundles Python engine 2.37.12.

- **Cleaner Amazon Ergo conversations.** Streamed token-by-token tool-call JSON fragments (including `path`, `file_path`, `pattern`, `query`, `old_string`, `new_string`, and `<tool_call>`/`<ctrl>` tags) are filtered after coalescing so tool calls stay in **Agent activity** instead of appearing in the conversation area.
- **Lower token spend on 1M-context models and Doubleword.** Doubleword prompt caching defaults to `5m` TTL on the stable system prefix only (instead of `1h` 2× writes every turn), auto-compaction caps at 200k tokens by default (`SUPERQODE_COMPACT_AT_TOKENS` overrides), per-tool output caps at 32 KB, and optional session guardrails (`SUPERQODE_MAX_SESSION_TOKENS`, `SUPERQODE_MAX_SESSION_COST_USD`) are available.
- **Instant Doubleword Connect when keyed & Amazon Bedrock Ergo parity.** Keyed Doubleword accounts prefetch in the background at launch, and the **Amazon** provider (`AWS_BEARER_TOKEN_BEDROCK`) now supports `AWS_REGION`, Ergo reasoning effort, the 4096-token output floor, prompt caching, and catalog cost tracking.

## 0.8.11 (build 88)

This build bundles Python engine 2.37.9.

- Open **Doubleword** or **Amazon** in Connect. The model list leads with **Amazon Ergo**. On Doubleword the row is titled Amazon Ergo and the id underneath is `Amazon-FMR/Ergo`. On Amazon the rows are titled Amazon Ergo 1.0 (Global), Amazon Ergo 1.0 (US), and Amazon Ergo 1.0. A search for “Argo” does not match; the model name is Ergo. The row is there before you paste a key.
- New Workbench conversations start on **Full**. Tools run without a permission prompt. Ask and Auto-edit remain in the picker. Plan mode still does not edit files or run commands. Saved Ask and Auto-edit choices move to Full once; a choice you make after that stays.
- Tool calls show in **Agent activity**, with the command or path on the row. A model that echoes those arguments into the reply, including Amazon Ergo, no longer puts that JSON in the conversation. Thinking notes are counted in the activity header.

## 0.8.10 (build 87)

This build bundles Python engine 2.37.8.

- Open **Doubleword** in Connect. SuperQode shows the same warmup animation used for a local model, with “Painting the latest Doubleword models,” and waits for Doubleword’s live model and price list before the picker appears. People who never open Doubleword do not call it.

## 0.8.9 (build 86)

This build bundles Python engine 2.37.7.

- Open **Connect** and choose a provider. The model list comes from models.dev. After you enter or restore an API key, SuperQode also reads that provider's own model list. Amazon Ergo appears on Doubleword as `Amazon-FMR/Ergo` when the key can list it, and on Amazon, OpenRouter, and Hugging Face from the models.dev catalog. You do not type the id by hand.

## 0.8.8 (build 85)

This build bundles Python engine 2.37.6.

- Open **Observe → Findings** to inspect recurring failures, stalled progress, and verification holds. Follow each finding to its evidence, then review it as a regression case or lesson for future compatible WorkOrders.
- Use **Evaluate → Milestones** to review a linked GitHub or Linear issue, queue a WorkOrder against the reviewed Factory revision, and follow verification through delivery. Preview GitHub Checks and issue status updates before sending.
- Assign waiting gates in **Attention Inbox → Team reviews** and review attributed decisions from authorised paired devices.
- Compare matched baseline and candidate runs in the rollout scorecard, with reported coverage for delivery, lead time, review effort, cost, and post-delivery checks.

## 0.8.7 (build 84)

This build bundles Python engine 2.37.5 with the updated SuperTrace desktop features.

- Open **Factory Studio → Observe → SuperTrace** to find WorkOrder traces, opt-in coding session traces, and export destinations.
- Preview OTLP JSON and approve the import to save trace timing, span relationships, statuses, and token counts to the project. Imported prompts and tool content are excluded.
- Create a reviewed regression case from a failed coding session or imported trace, then link it to an experiment that checks the baseline and candidate behavior.

## 0.8.6 (build 83)

This build is configured to bundle Python engine 2.37.5.

- Open **Factory Studio → Evaluate → SuperTrace** to inspect WorkOrder runs, stage attempts, model and tool activity, and verification receipts.
- Save OTLP JSON or preview, queue, and send a trace to an OpenTelemetry-compatible receiver. The export keeps model, provider, harness, runtime, and tool names local.
- Draft reviewed learning cases from failed attempts and use them to evaluate improvements before rolling out a candidate.
- Cancelled WorkOrders report an error in exported traces, including cancellations between stages.

## 0.8.5 (build 82)

Version 0.8.5 (build 82) bundles Python engine 2.37.4.

## 0.8.4 (build 81)

Version 0.8.4 (build 81) bundles Python engine 2.37.3.

- **Cleaner left navigation rail.** Moved **Tools** and **Super Agent** into **Features** while keeping **Recursive agents**, **Evaluations**, **Optimization**, **Local AI**, and **A2A** directly in the left rail.
- **Factory Studio navigation & clarity improvements.** Clicking **Threads** in the Factory Studio toolbar now returns straight to your project's Threads workspace instead of the Welcome screen, and Factory Studio groups are renamed from **Test** / **Improve** to **Evaluate** / **Optimize**.
- **Fixed UI wrapping in Economics and Optimizer cards.** Fixed the wrapped `"Win / dow"` segmented control label in **Economics Control Room** (with adaptive KPI cards) and prevented `"MetaHarness"` from hyphenating onto two lines inside **Optimizer engine** cards.
- **Improved Blueprint `Add Stage` builder.** Auto-slugifies stage IDs and roles (showing a live slug preview), accepts optional goals with sensible defaults, keeps the composer open on validation errors, and renders inline success/error feedback banners directly in **Live Blueprint**.
- **Bundled Python engine 2.37.3.** Includes safe Factory rollback without clobbering dirty worktrees or wrong branches, enforced signature revalidation on signed deliveries, official SuperGauge `checker-v0.2.0` A2A alignment, and working `sq factory bench --execute`.

## 0.8.3 (build 80)

Version 0.8.3 (build 80) bundles Python engine 2.37.2.

- **New A2A tab in the left sidebar (right after Local AI).** Inspect SuperQode's live **Agent Card (`v1.1`)** fetched from `https://superqode.dev/.well-known/agent-card.json`, browse all 4 public A2A skills (`factory-blueprint`, `factory-validate`, `supergauge-audit`, `harness-shortlist`), open **A2A Market** and **Microsoft Foundry** directly with their logos and endpoint URLs, copy ready-to-run JSON-RPC `curl` snippets, and invoke live A2A calls straight from the built-in playground.
- **Fixed connection card heading truncation.** Removed unconditional single-line clipping from `ConnectionCardLabel` so multi-word headings in **New Thread / Choose a connection** (such as `"Connect models to SuperQode harness"`, `"Connect to an existing harness"`, and `"Build your own harness (HarnessSpec)"`) wrap cleanly without ellipsis while keeping `"Doubleword"` and its British UK flag badge on one crisp line.

## 0.8.2 (build 79)

Version 0.8.2 (build 79) bundles Python engine 2.37.2.

- Fixed the **Doubleword** icon in Dark Mode using the official vector cutout SVG, moved **Doubleword** to the first slot under **Model hosts**, and tightened card title layout so `"Doubleword"` stays on one clean line alongside the British UK flag badge.
- Clarified **Amazon** API key setup for **Amazon Ergo 1.0** (`AWS_BEARER_TOKEN_BEDROCK` from AWS Console > Amazon Bedrock > API keys, using `global.amazon.ergo-1.0` or `us.amazon.ergo-1.0`).

## 0.8.1 (build 78)

Version 0.8.1 (build 78) bundles Python engine 2.37.1.

- **Doubleword UK ("His Majesty's Token Service") in Connect.** Added **Doubleword** under **UK & Other Labs** with its official logo, British UK Union Jack badge, `DOUBLEWORD_API_KEY` support (`api.doubleword.ai/v1`), live `/v1/models` discovery, and all 19 announced open-weight models (`Kimi K3.1 Pro`, `GLM 5.3`, `GLM 5.3 Flash`, `DeepSeek V4.1 Flash`, `Muse Spark Open`, `Qwen3.8 27B`, and more).
- **Amazon US Lab & Amazon Ergo 1.0.** Added **Amazon** directly under **US Labs** with single-key Amazon Bedrock API Key (`AWS_BEARER_TOKEN_BEDROCK`) support preselecting **Amazon Ergo 1.0** (`global.amazon.ergo-1.0`, 1M context, 400+ tok/s on Trainium3), and added Amazon Ergo across Amazon Bedrock, OpenRouter (`amazon/ergo-1.0`), and Hugging Face (`Amazon-FMR/Ergo`).
- **Software Factory & SuperGauge A2A Service (`Agent Card v1.1`).** Added `factory-blueprint`, `factory-validate`, and `supergauge-audit` stateless A2A skills alongside `harness-shortlist`.

## 0.8.0 (build 77)

Version 0.8.0 (build 77) bundles Python engine 2.37.0.

- **Interactive Visual Software Factory Builder.** Upgraded the Factory Studio Blueprint canvas into a live workflow builder where you can switch between 4 ready-to-run industry archetypes (**Amp Ship -> Main**, **Issue -> PR**, **Parallel Security + QA**, and **7-Stage Full Loop**), add custom stages with parallel upstream branches inline, toggle Human Gates, edit stage goals, and pick your delivery mode (**Ship -> Main**, **Show**, **Ask -> PR**, or **Local Apply**) with every change validated and saved straight to `.superqode/factory.yaml`.
- **Unified Attention Inbox with Live Sidebar Badge.** Added **Inbox** as the top Factory Studio workspace with live pending counts and 1-click actions for **Needs Answer**, **Needs Gate**, **Needs Release**, **Post-Ship Monitor Regressions** (with **1-Click Revert**), and **Learn Proposals**.
- **Native Swift Charts Economics Control Room.** Added **Economics** in Factory Studio tracking verified ship rate, cost per verified change, median cycle time, human attention minutes, daily throughput trends, and multi-harness Pareto comparisons.
- **SuperGauge `checker-v0.2.0` & Fixed SuperGauge Inspector.** Aligned Factory verification with `sg/software-factory` (test-preservation checks, property & invariant probes, workflow path adherence, and RFC 0005 mechanical integrity) and fixed `SuperGaugeView` to display canonical check `id`/`result` values and advisory judges accurately.
- **Frontier-first Factory defaults & multi-harness stages.** New factories default to frontier models (`default_route: best`) and support mixing built-in harnesses, ACP agents, Claude Agent SDK, Codex, Copilot SDK, OpenAI Agents, ADK, Strands, PydanticAI, DeepAgents, and read-only RLM stages in one workflow.

## 0.7.8 (build 76)

Version 0.7.8 (build 76) bundles Python engine 2.36.6.

- Added prompt-cache hit telemetry (`tokens_cached`) to the turn footer and tooltip (e.g. `12.4k in (78% cached) / 840 out`) so multi-turn coding sessions with Z.AI GLM-5.3 preserved thinking (`clear_thinking: false`) and other caching providers show real cache savings.
- Added a one-click **Test Z.AI connection** check inside **Connect > Z.AI** to verify the selected International (`api.z.ai`) or China Mainland (`open.bigmodel.cn`) region, key validity, and GLM-5.3 readiness without spending tokens, and preselected `glm-5.3` by default.
- Added automatic dual-model Z.AI utility routing so `glm-5.3` sessions run small utility tasks (summaries, memory extraction, grading) on `glm-5.3-flash` using the same key and region, falling back automatically if needed.
- Added inline Z.AI **Recency** and **Depth** controls plus the active region label on the Z.AI card in **Settings > Web Search**, and forwarded the chosen Z.AI region during **Test search**.
- Removed tuned model-family harness presets (**Tuned presets** in Connect and the 13 model-pinned templates) and Local AI `Fast` / `Balanced` / `Capable` setup preset cards to simplify Connect and Local Quick Start while keeping automatic per-model runtime tuning intact.

## 0.7.7 (build 75)

Version 0.7.7 (build 75) bundles Python engine 2.36.5.

- Fixed desktop job redaction so `SUPERQODE_WEB_SEARCH_PROVIDER` (and other non-secret provider/runtime config env vars) is no longer treated as a secret; agent activity and tool results now display `web_search · via Parallel` / `Exa` cleanly instead of `[REDACTED]`, while API keys remain strictly redacted.
- Redesigned macOS Settings into native grouped tabs (**General**, **Web Search**, and **Remote & Pro**). The **Web Search** tab replaces the cluttered form and optional **Install Exa package** prompt with a segmented provider selector, clear Exa / Parallel / DuckDuckGo provider cards with inline per-provider Keychain key entry and one-click **Use**, and a test-provider selector next to **Test search**.
- Parallel `/v1/search` and `/v1/extract` requests now keep `max_chars_per_result` and `max_chars_total` at or above Parallel's 1,000-character API floor while still truncating excerpts locally to the model's exact context budget (including 450-character local-model limits).
- Deepened first-party Z.AI General API support: `glm-5.3` and multimodal `glm-5.3-flash` (1M context) with preserved thinking (`clear_thinking: false`), `glm53-coding` harness template, International (`api.z.ai`) and China Mainland (`open.bigmodel.cn`) region selector in both macOS Connect and CLI login, Z.AI Web Search & Web Reader (`/api/paas/v4/web_search` & `/reader`) in Settings > Web Search and `web_fetch`, and clearer Z.AI error guidance while keeping the GLM Coding Plan endpoint boundary intact.

## 0.7.6 (build 74)

Version 0.7.6 (build 74) bundles Python engine 2.36.4.

- Web search returns rich multi-passage excerpts and publication dates from Exa and Parallel, supports domain/date/freshness filters and multi-query Parallel searches, and adds automatic Exa `/contents` and Parallel `/v1/extract` fallback in `web_fetch` for blocked or JS-rendered public docs.
- Settings > Web search adds clickable API-key dashboard links, custom test queries with date and excerpt previews, accurate Remove key state, and custom-harness `web_search` detection.
- Always exports the macOS Web search provider choice (including Auto) to agent jobs so a CLI config cannot silently override Settings.
- Alibaba Cloud Model Studio and Token Plan support across Connect, local auth, and Factory Studio: clearer `sk-sp-` key and retired preview model hints, Token Plan routing fixes, and clear guidance that Factory Studio autonomous trials require metered `qwen-intl` or `qwen-cn` keys.

## 0.7.5 (build 73)

Version 0.7.5 (build 73) bundles Python engine 2.36.3.

- Workbench is the recommended harness in Connect, the composer, Harness Studio, and local-model start. The description says web search and MCP are enabled, with the full native tool set.
- The connect card is named Connect models to SuperQode harnesses.
- Stop sits beside the activity bars.
- When a harness will use a saved Exa or Parallel key, the composer says so without showing the key.
- New conversations start in Auto-edit. A one-time update moves a stored Ask choice to Auto-edit. Chat and Plan stay on Ask.
- Agent activity shows a web search with the provider that answered.

## 0.7.4 (build 72)

Version 0.7.4 (build 72) bundles Python engine 2.36.2.

- Web search in Settings: choose Auto, Exa, Parallel, or DuckDuckGo, save your own API keys in Keychain, and run a test search. Tool results show which provider answered.
- The bundled engine adds `superqode websearch`, the `:websearch` TUI command, a web search line in `superqode doctor`, and Workbench `web_search` / `web_fetch`.

## 0.7.3 (build 71)

Version 0.7.3 (build 71) bundles Python engine 2.36.1.

- Same app as 0.7.2, with the Swift MLX helper and its Metal library included.

## 0.7.2 (build 70)

Version 0.7.2 (build 70) bundles Python engine 2.36.1.

- ACP agents have Ask, Auto-edit, and Full in the prompt box. Full allows edits and commands for that conversation without a prompt. Destructive commands still ask. An open approval can allow the rest of the conversation.
- A follow-up stays in the open conversation instead of blanking the transcript.
- A file edit in a reply shows once as a colored diff, with a break around the tool call.
- A shell line packed into one string starts as a program and arguments.
- The prompt box can start macOS Dictation, and the thread list can be hidden.
- Grok usage shows plan limits, or the latest session usage when plan limits are absent.
- An ACP agent must pass Check connection before it can be used. The app looks for Grok CLI and Antigravity CLI in their usual install directories.

## 0.7.1 (build 69)

Version 0.7.1 (build 69) bundles Python engine 2.36.1.

- Bundled engine includes vendor CLI manager argument hardening, `SUPERQODE_GROK_BIN` and `SUPERQODE_AGY_BIN` binary overrides, clearer background action messages, and Grok session list parsing that keeps spaced timestamps in the date column.
- Antigravity permissions editor copy no longer uses an em dash.

## 0.7.0 (build 68)

Version 0.7.0 (build 68) bundles Python engine 2.36.0.

- **Wider conversation area & collapsing prompt composer:** Expanded the coding transcript column to 1260 pt and smoothly collapsed the prompt box into a compact working bar while an agent is actively running (with live quota pill, one-click **Reply / /btw** expand, and **Stop**), gliding smoothly back open when the turn completes.
- **Google Antigravity daily-driver parity:** Unified Google Subscription card switching cleanly between Antigravity CLI Loop (`agy` stream-json) and Antigravity ACP (`agy acp`), native `~/.gemini/antigravity-cli/settings.json` / `.agents/settings.json` permissions editor, live zero-token quota pill, native **Artifacts** inspector tab (Markdown & image previews), inline `/` slash-command autocomplete, multimodal image attachments, and an interactive CLI & Ecosystem Manager (Update & refresh models, Remote Control, MCP, Plugins, Conversations).
- **Codex 0.172 and Grok 1.0.92 daily-driver parity:** Dual-path subscription cards (CLI Loop vs ACP), live ChatGPT/Codex quota pill and Grok status/skills pill, native `config.toml` permissions & policy editors (`~/.codex/config.toml` and `~/.grok/config.toml`), interactive ecosystem managers (Update & refresh models, Remote Control, MCP, Plugins, Features, Cloud, Sessions, Worktrees, Memory, Inspect, Doctor), multimodal image attachments, and preserved threads when switching models or restoring default.
- **Embedded vendor terminal polish:** Auto-focuses the embedded terminal on launch, forwards selected model and effort, and exposes the command/flag runner for all vendor CLIs.

## 0.6.0 (build 67)

Version 0.6.0 (build 67) bundles Python engine 2.34.0.

- **ACP v2 Preview support and protocol controls:** per-agent/project **Auto · Prefer v2**, **ACP v1 · Compatibility**, and **ACP v2 · Preview (required)** selection in the composer, agent setup, and settings; actual negotiated-version status badge with clickable provenance and fallback notice; policy-bound connection checks; safe cross-version session handoff; and an activity panel with foreground/background status, child-agent transcripts, display terminals, and capability-gated item stop controls.
- Authenticated loopback HTTP MCP host-tool bridge preserves Desktop workspace path checks and native approval modals for v2 agents advertising HTTP MCP.
- Automatic v1 fallback now gracefully handles legacy v1 agents that echo `protocolVersion: 2` with a v1 initialization payload.
- Eliminated Factory Studio / tab-bar relayout churn and root `minWidth` `AttributeGraph` cycles for smoother section navigation.

## 0.5.9 (build 66)

Version 0.5.9 (build 66) bundles Python engine 2.33.3.

- Protected acceptance integrity: repository test commands stay self-checks, and SuperGauge requires independently reviewed behavioral expectations in **Acceptance checks** rather than mutable test-script wrappers.
- Preserved existing custom evaluator files during scaffolding by using exclusive file creation and explicit idle locking.
- Pinned automatic SuperGauge verification to the original trial run ID so switching selected trials during execution never verifies a different trial, and fixed `activeAction` cleanup after automatic verification finishes.

## 0.5.8 (build 65)

Version 0.5.8 (build 65) bundles Python engine 2.33.3.

- Automatic SuperGauge evaluator setup: applying an RLM Factory proposal or loading a workflow starter now automatically scaffolds `.superqode/evaluators/regression.json` and binds it to your Factory draft when a Python check script is present, so SuperGauge runs cleanly on the very first trial without manual verifier setup.
- Fixed verifier proposal JSON parsing in `verifiers.py` to extract JSON objects even when cloud models wrap them in markdown fences or explanatory text.

## 0.5.7 (build 64)

Version 0.5.7 (build 64) bundles Python engine 2.33.3.

- Approving a Factory human gate now automatically continues remaining stages and automatically runs SuperGauge verification once all stages complete (when protected evaluators are configured).
- Running ready stages now automatically transitions into SuperGauge verification when all stages finish cleanly with protected probes configured.
- Replaced the flat primary trial action buttons (**Run ready stages**, **Verify with SuperGauge**, **Add SuperGauge probes**, and **Authenticate approval**) with a larger, high-contrast purple primary button so the next action stands out immediately.
- Expanded **Prepare protected verifiers** by default on the Acceptance page and surfaced a direct **Add SuperGauge probes** action on trials whose snapshot has no protected evaluator yet.

## 0.5.6 (build 63)

Version 0.5.6 (build 63) bundles Python engine 2.33.3.

- Removed the hardcoded Grok CLI shortcut from Factory Studio Step 2 so onboarding stays provider-neutral with **Cloud API key** (Google Gemini, Claude, OpenAI, xAI, DeepSeek, Token Plans, and 40+ providers) and optional **Local model**.
- Factory Studio now checks model credentials automatically in Step 2 and flags missing or expired subscription sessions before building, saving, or running a trial.
- Added Return-key submit support in the API key field so connecting a provider takes a single keystroke or click.

## 0.5.5 (build 62)

Version 0.5.5 (build 62) bundles Python engine 2.33.3.

- Fixed **Use provider** in the API-key connection dialog (including Google Gemini 4 Neon) to use native AppKit click dispatch, auto-select the top model when opening a provider, surface connection errors clearly, and always close cleanly back to Factory Studio.
- Fixed Factory Studio onboarding silently falling back to `ollama/qwen3-coder` when connecting external CLI agents or updating an existing draft: Step 2 now offers direct 1-click **Grok 4.7 (Grok CLI)**, **Cloud API key** (auto-binding the connected model straight into your Factory draft), and optional **Local model**, and warns inline if a draft is still bound to `ollama/qwen3-coder`.

## 0.5.4 (build 61)

Version 0.5.4 (build 61) bundles Python engine 2.33.3.

- Cloud-first Factory onboarding: **Subscription / CLI** (Grok CLI, Codex, Claude, Antigravity) and **Cloud API key** (Gemini, Claude, OpenAI, xAI) are now the default preferred model choices in Factory Studio, with local models clearly optional. Connected models are selected automatically, new drafts default to the cloud `best` route, and `coder` binds straight to your chosen model.
- Streamlined from-scratch flow: one-click **Build my Factory**, one-click **Save Factory**, inline **Commit Factory files**, and direct trial preparation without blocking on manual probe setup first.
- Workflow starters, model setup, the getting-started checklist, and full Factory navigation are now always visible when scrolling down instead of hidden behind a collapsed toggle.

## 0.5.3 (build 60)

Version 0.5.3 (build 60) bundles Python engine 2.33.3.

- Factory Describe now opens with a focused, five-step journey: Describe, Connect, Review, Run and Verify. An interactive map shows your location and evidence-based milestones; detailed setup and all workflow starters remain available under Advanced setup.
- Added **Watch a Factory work**, an interactive presentation available from Welcome and Factory Studio without a project or model connection. Play, pause, step back or restart a checkout-total repair, and approve the demo's human-review step before the illustrated verification continues.
- Presentation mode stays labelled **Scripted demo**, makes no model calls, changes no files and creates no quality record or release authority. Its final step can create the existing real sample for an actual agent trial.
- Added animated transitions, active-step feedback, keyboard demo controls and Reduce Motion support. The progress strip no longer duplicates the guided Describe map.

## 0.5.2 (build 59)

Version 0.5.2 (build 59) bundles Python engine 2.33.3.

- Added **Pydantic Coder - Experimental** in the ACP agent catalog, using the coding engine behind Pax. Install its pinned runtime separately, check the connection and choose a model in Agent controls. Tool approvals, MCP and resumable sessions are supported; Pax's own terminal UI and plugins are separate.

- **Try a disposable Factory sample** from Welcome or Describe creates a separate tiny app, protected checks and a committed baseline. Run sample diagnostics without inference, then connect a model for a real repair trial.
- **Keep draft for next time** and **Restore local draft** preserve valid YAML, its description and drafting selection across sessions without activating it. Trials add a short summary of changes, verification, reported cost and remaining human steps.
- Each execution binding can explicitly use the connected model, and setup findings link to the corresponding configuration or connection screen.

- Factory Studio adds a **Your first verified run** checklist with links to definition review, execution models, host checks, protected acceptance and trial evidence. Isolation and application checks ask for confirmation before running.
- Model setup separates the optional drafting model from execution bindings, with Local AI and frontier-provider connection shortcuts that return to Factory Studio. Connection checks send no inference prompts, and private routes require an explicit change before cloud use.
- The getting-started guide places protected acceptance before a trial, counts matching verification evidence, and rejects stale results after project, draft or model changes. A prepared improvement plan is labeled as prepared.
- RLM drafts preserve existing Factory models, budgets, permissions, workflow and release policy, with proposed instruction changes available for review.
- Trial suites can draft reviewed datasets from past runs and replay each task from its pinned starting commit. Cost and latency optimization require held-out evidence and manual promotion.
- The bundled engine adds `sq factory start` and `:factory start`, fixes terminal model setup routing, ships protected demo probes, and explains Linux sandbox prerequisites when isolation is unavailable.

## 0.5.1 (build 58)

Version 0.5.1 (build 58) bundles Python engine 2.33.1.

- Fixed a bug in Factory Studio's confirmation sheet where confirming **Run ready stages**, **Verify**, **Approve**, **Apply**, **Run suite**, or **Save verifiers** cleared the pending action before executing it (returning `Unsupported factory action`).
- Improved Factory Studio first-open responsiveness by replacing `Canvas` emblem rendering with native SwiftUI `Shape` paths, eliminating redundant `@Published` invalidations on initial project entry, and staging initial pane mount across run-loop frames.
- Bundles Python engine `2.33.1`, which fixes the `sq` / `superqode` TUI startup `ImportError` for `_cube`.

## 0.5.0 (build 57)

Version 0.5.0 (build 57) bundles Python engine 2.33.0.

- Added **On-Demand Software Factory with Recursive Language Models (RLM)** in **Factory Studio -> Build -> Describe**: inspects any repository read-only inside the bundled Monty REPL, detects your stack, test commands, and high-risk paths, and drafts a tailored, reviewable `factory.yaml` with interactive skill checkboxes and an instant jump to the editable **Definition** page.
- Added a standalone **5-slide Interactive Software Factory Tour** (accessible directly from the **Welcome** screen or Factory Studio header, with an interactive Triage routing toggle, keyboard arrow stepping, and Auto-play) and a collapsible **Next-Step Progress Strip** tracking five real milestones.
- Added the conditional **`Triage, spec & build`** two-gate starter blueprint (`triage -> conditional spec human gate -> implement -> verify human gate`) with plain-English conditional branching badges in **Workflow**.
- Added deterministic **5-Dimension Merge Risk Assessment** (*Alignment, Impact, Verification, Rollback cost, Error detection*) inside **SuperGauge**, one-click built-in **`merge-risk`** and **`ui-verification`** Factory skills (Web/Playwright, macOS, CLI presets), a **Visual Proof** gallery in Trial `Changes & Checks`, and one-click **Copy PR handoff summary**.
- Eliminated the multi-second TUI startup stall on repositories with saved checkpoints and added an animated spinning SuperQode launch splash.

## 0.4.30 (build 56)

Version 0.4.30 (build 56) bundles Python engine 2.32.5.

- Added first-class **Google Antigravity (ACP)** subscription support with live model discovery (including Gemini 4 Neon) and per-model reasoning effort selection.
- Added standalone **Alibaba Token Plan** support with a dedicated provider card, New Thread / Connect shortcut, Singapore (International) and Beijing (China) region switcher, and live coding model discovery for `sk-sp-` Token Plan keys.
- Gave the conversation and response area more breathing room with a wider layout, cleaner neutral response cards, slimmer chrome, and a compact foldable Agent activity bar.
- Unified live status colors, pulsing indicators and subtle sound cues across **Threads sidebar** (with live `Working` / `Needs you` count pills), **All work** (clickable metric filter cards), **Task Queue**, and **Settings**; added a sticky amber **Permission Approval Bar** with `⏎` / `⎋` keycap hints above the composer, keycap shortcut badges in **Command Palette (`⌘K`)**, and colored `+N` / `-M` and change-type badges in **Changes** and **Review**.

## 0.4.29 (build 55)

Version 0.4.29 (build 55) bundles Python engine 2.32.4.

- Gemini 4 Neon and Gemma models now route to the optimized **CodeGem** harness by default in the Connect flow, while explicit harness selections are preserved.
- Added a **Thinking** effort picker (`Low`, `Medium`, `High`, `XHigh` / model-appropriate tiers) directly in the chat composer with persisted preferences.
- Upgraded **Factory Studio** and **WorkOrders** to a decluttered Mission Control UI: unified semantic colors and pulsing status indicators for pending, queued, running, human-gate, completed (`succeeded`) and failed stages; a live 4-step lifecycle stepper (`Prepare → Run Stages → Verify → Ship`); connected stage pipeline cards with live mid-run polling; segmented `Pipeline / Changes & Checks / Diagnostics` tabs; live sidebar status dots; and subtle macOS sound + Trackpad haptic cues with a header mute toggle.
- Antigravity CLI connections now stream live thinking, tool activity and text immediately, keep warm multi-turn sessions alive, and probe available models without spawning per-model language servers.
- Bundled engine `2.32.4` enables HTTP/2 keep-alive pooling, live streamed tool output, parallel read-only tool batches, and Gemini 4-aware context compaction.

## 0.4.28 (build 54)

Version 0.4.28 (build 54) bundles Python engine 2.32.3.

- Replaced modal system alerts across Factory Studio with animated inline confirmation drawers and branded native confirmation sheets.
- Added animated Factory activity banners (matching Local AI's warm-up orb and thinking bar) for drafting, validation, stage runs, SuperGauge verification and Touch ID approval.
- Added a dedicated SuperGauge vector logo, animated precision dial and verdict card (`SHIP`, `HOLD`, `REJECT`) showing acceptance check counts, evaluator isolation, OS sandbox status and advisory model judges.
- Replaced Factory Studio navigation emojis with crisp vector marks, upgraded the Workflow view to a connected stage pipeline, and added visual cards for Native, GEPA, MetaHarness and Omni optimizers plus held-out pass rate deltas.

## 0.4.27 (build 53)

Version 0.4.27 (build 53) bundles Python engine 2.32.3.

- Protected probes created with **Stdout contains** in Factory Studio → Build → Acceptance checks now validate and execute cleanly during verification.
- Workflow auto-detection in **Build → Describe** now handles punctuation (commas, periods, exclamation marks) cleanly when matching Kanban, Scrum, XP, Lean or Build, test, deploy.

## 0.4.26 (build 52)

Version 0.4.26 (build 52) bundles Python engine 2.32.2.

- Describe a factory and get starter settings with no model. The words you use can pick Build test deploy, Kanban, Scrum, XP or Lean.
- Factory workflows are cards. After a definition loads, Back to workflows returns to them, and the next step tells you whether to check, save, review sources or prepare a trial.
- Choosing a local model from Factory Studio no longer waits for the coding warm-up.

## 0.4.25 (build 51)

Version 0.4.25 (build 51) bundles Python engine 2.32.0.

- The welcome guide adds Build your factory, which opens Factory Studio.

## 0.4.24 (build 50)

Version 0.4.24 (build 50) bundles Python engine 2.32.0.

- Choosing a harness and model in Factory Studio returns you to Factory Studio.
- Factory Studio marks Build, Test, Improve, Export and Manage with a few emoji.

## 0.4.23 (build 49)

Version 0.4.23 (build 49) bundles Python engine 2.32.0.

- New Factory Studio: build, test, improve, export and manage a software factory for your team.
- Releases are checked by SuperGauge and still need your signed decision.
- Acceptance checks stay hidden from coding agents, and results show passed, failed, blocked or never ran.
- Export a portable factory to take it wherever you work.

## 0.4.22 (build 48)

Version 0.4.22 (build 48) bundles Python engine 2.31.24.

- The working bar stops as soon as the answer arrives.
- Approving a tool call now continues the turn, so the model answers your question instead of stopping at the tool's output.
- Thinking levels set in a harness file now apply to Gemini models on the Google API key route.

## 0.4.21 (build 47)

Version 0.4.21 (build 47) bundles Python engine 2.31.23. It is a fresh build of the 0.4.20 changes below.

## 0.4.20 (build 46)

Version 0.4.20 (build 46) bundles Python engine 2.31.23.

- Gemini 4 Neon is in the Google menu, after Hydrogen and before Argon.
- New Gemini chat models from models.dev appear automatically after the reviewed list.
- `qwen4-max` and `qwen4-max-preview` use the published 1M context when the catalog has no usable row.
- The Model Studio screen says a workspace URL from the region you chose receives new features. The shared host remains the default.
- The welcome screen asks for a project before any connection. Alibaba Cloud Model Studio is a short note there, under Your agent, and on Subscription models.

## 0.4.19 (build 45)

Version 0.4.19 (build 45) bundles Python engine 2.31.22.

- **Connections** leads with Qwen4-Max. Paste the Model Studio endpoint for the region you chose in the console. The app does not pick a region. China and Token Plan stay separate.

## 0.4.18 (build 44)

Version 0.4.18 (build 44) bundles Python engine 2.31.21.

- The **Start building** card opens a project from anywhere on the card. **Local model** and **API key** stay separate. With no project open, the sidebar project row is the same full-width control.
- **Connections** leads with Qwen4-Max for a Singapore Model Studio API key. International and China list `qwen4-max` first. Thinking starts at low, and a short reply cap is raised so thinking does not erase the answer.
- Token Plan is its own connection. A key that starts with `sk-sp-` switches to Token Plan instead of being saved as pay-as-you-go. Headless runs and batch jobs refuse that key. Coding Plan stays on Qwen Code.

## 0.4.17 (build 43)

Version 0.4.17 (build 43) bundles Python engine 2.31.20.

- Edits from small local models now apply when they differ from the file only in indentation, so the Apple on-device model can fix a one-line bug and pass the project check.
- The local model tool check allows more tokens, so models that think before calling a tool, such as Qwen3.6-35B-A3B on an exo cluster, pass the check and become available in **Send to…**.

## 0.4.16 (build 42)

Version 0.4.16 (build 42) fixes the exo model list and adds **Send to…** for finished coding turns.

- **Local AI → Start → Set up exo cluster → Check server & models** now lists the models exo has on your nodes, read from exo's cluster state: **Running**, **Downloaded** or **Downloading** with progress, plus size, context cap and the nodes that hold each one. Each node shows its name, chip, and installed and available memory. Models that are only in exo's catalogue are no longer listed, and if exo's cluster state is unavailable you see that error instead of the whole catalogue.
- **Start** on a downloaded model asks for confirmation, then asks exo to place and load it with exo's own placement API. The start runs as a job you can stop, and it waits up to 300 seconds for the model. The model picker lists running models only, because only those can be checked and used.
- **Send to…** sits next to **Switch harness…** under the composer and in the run header of a finished coding turn. Its menu lists each saved exo profile, for example **exo cluster (localhost:52415)…**. A target that is not ready shows why, such as no running model or no passed tool check. Picking a target opens an editable preview with the objective and patch, a model picker and the harness the new run will use. **Send** starts a new run with permission prompts on. The turn's own harness is kept when it can run on a local model, so a project harness like silicon-demo keeps its checks; otherwise Core is used.
- **Send to…** replaces **Review Apple handoff…**, and it works for finished coding turns from any harness, not only Apple's on-device model.

## 0.4.15 (build 41)

Version 0.4.15 (build 41) makes project harnesses easy to find and switch.

- **Switch harness…** beside the composer's connection chip opens the harness chooser for the current conversation. A harness that fits the current model returns you to the same conversation and applies from your next message.
- The harness chooser lists harness files from the repository first, under **This project**, with **Based on** for harnesses that inherit another one. **Built-in** and **Agents and other harnesses** follow. A card that cannot use the current model says **Needs a different model** and continues to model setup.
- On **Local AI → Start**, the Apple on-device model card shows a **Harness:** menu when the project has a harness based on Silicon. SuperQode remembers the choice for the project.
- The composer chip names the active harness, for example **Apple on-device · silicon-demo**. Choosing Apple's model again keeps a harness based on Silicon instead of resetting to the default Apple harness.

## 0.4.14 (build 40)

Version 0.4.14 (build 40) adds Silicon options to Harness Studio.

- In **Harness Studio**, load a Silicon-based draft and choose **Silicon options…** to turn on MCP servers, Monty Code Mode, or Apple Container checks without editing YAML. Preview the YAML changes, apply them to the draft, then validate and save as usual.
- MCP stays off by default. The sheet shows the Apple tool count and warns before the harness would exceed five tools.
- Monty Code Mode is available only when MCP is on and Monty is installed. Apple Container checks need macOS 26 or later and Apple's `container` tool.

## 0.4.13 (build 39)

Version 0.4.13 (build 39) bundles the Python 2.31.19 engine with the macOS ACP fixes.

- ACP cards in **Harness Hub** open setup directly and show installation and connection status.
- On Apple Silicon, SuperQode can install and verify the official Goose CLI. Configure Goose or Fast Agent from the setup screen. The app checks the ACP session after setup finishes.

## 0.4.12 (build 38)

Version 0.4.12 (build 38) bundles Python engine 2.31.19.

- **Local AI → Start → Set up exo cluster** opens the exo setup directly. **Swift MLX** opens the native model page, and the Apple model card names Silicon Harness.
- Local installs and downloads show their progress and errors in the same dialog.
- The app bundles Monty for opt-in Silicon Code Mode and identifies Astral's python-build-standalone when installing managed Python for ACP agents.

## 0.4.11 (build 37)

Version 0.4.11 (build 37) bundles Python engine 2.31.18.

- SuperQode installs managed Node.js and Python for supported ACP agents. **Manage installation** lets you choose a supported version for the current project.
- **Local AI → Advanced → Swift MLX** runs cached Qwen3 text models on macOS 27 or later. Use the models for chat, Silicon Harness coding, and comparisons.
- Silicon Harness can run selected Linux checks in Apple Container on macOS 26 or later. The [verification guide](../../docs/advanced/local-runtime-workspace.md#apple-container-verification) shows the image and file settings.

## 0.4.10 (build 36)

Version 0.4.10 (build 36) bundles Python engine 2.31.17.

- The bundled engine includes the SystemOne terminal commands and narrow-terminal layout fixes.
- Choose TypeSafe Jev, Google Gemini Decision, or OpenAI Decisions separately from your coding model. Agent activity shows each SystemOne tool check and its outcome.

## 0.4.9 (build 35)

Version 0.4.9 (build 35) bundles Python engine 2.31.16.

- SystemOne supports TypeSafe Jev, Google Gemini Decision, and OpenAI Decisions. Choose the decision provider and model, then connect a separate coding model.
- Agent activity shows SystemOne tool decisions with the model, HTTP result, and shadow recommendation.
- Decision keys are saved to Keychain only when requested. Connection cards wrap long text, and unavailable subscription options say Coming soon.

## 0.4.8 (build 34)

Version 0.4.8 (build 34) bundles Python engine 2.31.15.

- The compact, resizable composer leaves more room for the conversation. Agent activity starts folded.
- The API-key picker uses Selected providers for the shortlist. Ollama Cloud is available under All providers and in search.
- Connection setup explains when to use existing CLI credentials, sign in, complete terminal setup, or provide an API key. Amp's ACP check reports adapter readiness separately from account and model access.

## 0.4.7 (build 33)

Version 0.4.7 (build 33) bundles Python engine 2.31.14.

- Local AI opens on a simple Start tab: Apple's on-device model first, then Ollama and LM Studio, your Mac's chip and memory, and one model list rated Fits, Tight or Too large.
- A compact harness menu (Core is recommended) sits next to Start coding, and returning users get a one-tap Continue.
- Runtimes, the model library, comparisons, model routes, harness compatibility and Apple model settings live in a separate Advanced tab.
- The welcome screen, the Local model tile, Connect and the harness-first path open the same Start view with the existing warm-up animation.

## 0.4.6 (build 32)

Version 0.4.6 (build 32) bundles Python engine 2.31.13.

- The API-key screen searches providers and models, shows provider logos, and keeps the model and key on one page.
- Opening a provider or closing Connect finishes the click before the sheet changes.

## 0.4.5 (build 31)

Version 0.4.5 (build 31) bundles Python engine 2.31.12.

- Bring your own key lists Google, Anthropic, OpenAI, xAI (Grok), and Meta beside the Chinese providers.
- Harness Hub opens ACP, A2A, and Unified Harness Protocol from Protocols.
- Agent activity stays visible while an agent is working.
- Apple on-device Check availability reports a result. Use for chat and Use for development stay available while a local model server is running.
- fast-agent installs from the setup screen with the app's uv and Python.

## 0.4.4 (build 30)

Version 0.4.4 (build 30) bundles Python engine 2.31.10.

- Local AI retains unsaved setup and runtime settings when navigating away, while removing hidden forms from layout. Unsaved keys stay in memory.
- Catalog menus reuse their entries to reduce navigation work. The Mac validation checklist still requires checking responsiveness on the final build.
- Model Studio setup shows available context/output limits, tool support, pricing caveats and required thinking. DeepSeek V4 Pro and V4.1 Flash 1017 use the supported thinking adapter.
- Antigravity Managed Agent appears in the API-key harness catalog and Harness Hub, separate from subscription sign-in.

## 0.4.3 (build 29)

Version 0.4.3 (build 29) bundles Python engine 2.31.9.

- Connect a metered Alibaba Cloud Model Studio workspace using its API key and endpoint. Load model IDs in the app before saving your key, then use Test model to verify inference.
- Find Apple Foundation Models, runtimes, and performance information in Local AI Quick Start.
- Browse commands from the installed Codex, Grok, and Antigravity CLIs. Set up Antigravity Managed Agent with a Gemini API key.

## 0.4.2 (build 28)

Version 0.4.2 (build 28) bundles Python engine 2.31.8.

- Apple on-device workers close their native model helpers when a job finishes.
- Antigravity model pickers display model names from current Antigravity CLI releases.
- Codex Plugins loads local marketplaces, and the Apps catalog allows more time for each page.

## 0.4.1 (build 27)

Version 0.4.1 (build 27) bundles Python engine 2.31.7.

- **Apple on-device** provides local chat, structured output and lightweight file tasks on supported Macs with macOS 26 or later and Apple Intelligence enabled.
- **Local AI → Advanced** adds runtime profiles, hardware-aware setup presets and isolated model and harness comparisons.
- **Agent controls** exposes models, settings and supported read-only commands for installed Codex and Antigravity CLIs, with an interactive vendor terminal for the full command tree.
- Slash commands ask before replacing a draft. Codex model lists can advance to the next page.

## 0.4.0 (build 26)

Native coding workspace for Apple Silicon Macs running macOS 14 or later. Intel Macs are not supported by this build. This is beta software, with manual updates and incomplete terminal feature parity.

## 0.4: local coding on this Mac

Version 0.4.0 (build 26) bundles Python engine 2.31.6. This packages the local-model work since 0.3.8, including the 0.3.9 preparation below. Recursive agents are a main tab on the left. Signing, notarization, and the public DMG happen separately. Announce this only after the signed build is the one you have run.

Connect on Local AI is three steps. Choose a harness that can run a model on this Mac. Choose an Ollama or LM Studio model that is already installed. Press Start coding. Download a model stays a separate action.

The app already contains Python and SuperQode. The home screen does not ask for Python, uv, or a terminal command. Optional harnesses, including DeepSeek Harness, install from the harness row into Application Support. The install is checked on the same Python path the coding job uses before that harness is treated as ready.

After Start coding, the app warms the selected local model so the first prompt is not the cold load. A reply is shown in the thread, including a DeepSeek reply that arrives as one message. Ollama thinking stays off unless a reasoning effort was set. Context and server settings stay on **Context and server…** on the model step. They are not a required connect step. A running server keeps the context it was started with until it is started again. The simple start path uses context 8192 and automatic KV cache.

Send stays available after Start coding, including while a local server job is still running. Each thread in the sidebar can be deleted. The conversation is the main surface.

Also in this build, from the 0.3.9 preparation: a compact new-thread connection grid, curated starter suggestions, lean prompts for small local models, and Advanced local harnesses for reviewed OpenCode and Goose.

## Advanced: Recursive agents

The left rail has a **Recursive agents** tab, and Command-K **Recursive agents** opens the same page. It is not inside Advanced, not on the new-thread grid, not on Local AI, and not on Getting started. Local AI’s harness list does not gain a Monty or Docker row.

The page explains three boundaries. It does not download a model, start a server, or send a prompt.

- **On this Mac.** Persistent Python. It runs as you, with no approval prompt. It can edit the project and start child agents. Template `rlm`.
- **In Docker.** The Python kernel runs in a container. Writes stay there. Networking is off. The card is disabled, with the reason, when Docker is not running. Template `rlm-docker`.
- **With Monty.** Read-only Python. No files, no shell, and no network. If Monty is not installed, **Install Monty** uses the same Application Support installer as DeepSeek and then checks that `pydantic_monty` loads. That is Monty 1.x. Strands keeps Monty 0.0.23 in its own runtime and is not a fourth card. Template `rlm-monty`.

Choosing a card selects that harness and opens the normal model step.

**Talk to another agent (A2A)** and **Set up A2A…** open the existing RLM routing form. A2A is the agent-to-agent protocol. It stays off until a peer is saved. Hosted peers and credit caps stay off. Protocols remains the way to call one Agent Card without RLM. This build does not open an A2A port.

The same page names DeepSeek and Super Agent. Super Agent still only drafts a reviewed harness and runs its check in Monty. Nothing is installed, and it does not load DeepSeek plugins. DeepSeek Harness remains a separate coding backend: DeepSeek owns the loop, and SuperQode hosts it. It is not the plugin market.

On an Agent Space thread whose harness is `rlm`, `rlm-docker`, `rlm-monty`, or DeepSeek, the inspector gains **Agents**. It shows which boundary is running, the current limits (depth 3, 8 children, 4 at once), whether agent-to-agent is on, and child agents already recorded. Follow-up, steer, cancel, goal, and autonomous gates are available only while a host or Docker worker is already running. Opening the panel does not start a worker. Autonomous gates stay off until turned on. Monty refuses those controls and says so. DeepSeek shows child start and finish events from the thread. Fork, export, tree, inbox, compact, history handles, and the rest of the terminal `:rlm` commands stay in the terminal.

## 0.4 release smoke checklist (on a Mac)

- Build with the normal Mac build script. Confirm About and Info.plist show 0.4.0 (26). The staged engine stays 2.31.6.
- New thread: the connection grid has no Recursive agents tile. Getting started does not mention it. Local AI harness chips include the native `rlm` backend and do not include With Monty or In Docker.
- Local AI: harness, then an installed model, then Start coding. Send works on the new thread, including while a local server job is running. **Context and server…** is on the model step only.
- The left rail **Recursive agents** tab and Command-K **Recursive agents** open the page. Advanced still contains only Local harnesses.
- With no project, the three choices stay disabled. With a project, On this Mac opens the model step on harness `rlm`. Docker is disabled when the daemon is down and says why. Monty offers Install Monty when `pydantic_monty` is missing, and that install does not add a Local AI row.
- Allow other agents… opens the routing form and does not turn agent-to-agent on by itself.
- On a non-RLM thread the inspector has Changes, Checks, and Evidence only. On an RLM thread it adds Agents. Refresh does not start a Python worker. Monty hides follow-up, steer, cancel, goal, and autonomous. A stopped host worker says those controls do not start one.
- Super Agent still drafts only. Open Super Agent and Open Local AI from the corner go to those existing screens.

## 0.3.9: local evaluation and native small-model reliability

The notes in this 0.3.9 section describe that preparation. The 0.4 section above is the current newcomer path.

The newcomer Local AI layout has no new controls, harness choices or evaluation workflow. Its suggestions now use a curated registry: all shipped models are catalog-verified, never labelled tested without an explicitly imported passing Mac run. Applicable tested choices take preference for the same engine and memory tier only, and still have to fit. Existing installed models and saved setup remain available.

Advanced CLI `superqode local eval` exercises five fixed coding/tool tasks and saves local JSON with outcomes, tool validity, timing, reported throughput, context, hardware and artifact metadata. `local promote` explicitly imports passing Mac evidence. Model-written Python executes with user permissions after `--allow-execution`; this is not an OS sandbox. Nothing uploads results or promotes automatically. See [exact Mac commands, evidence scope and limitations](../../docs/local/model-evaluation.md). No model was evaluated on the build box.

The native SuperQode engine automatically uses a minimal base prompt and a compact core toolset for local models at most 9B or effective context at most 8192. Custom/project instructions and permission checks remain. Fenced JSON, single quotes, trailing commas, explicit text calls and unambiguous argument aliases can be repaired. Invalid batches execute nothing, with at most two corrective retries in both run modes. Broad discovery/delegation is unavailable in lean mode; external harnesses are not changed. Lean status and local-only aggregate counters are in doctor JSON and the existing context status tool, not newcomer controls.

Included in app 0.3.9 (25) with engine 2.31.6. No Xcode build, Swift test, installer, signing or notarization was performed on the box.

## 0.3.9: Advanced local harnesses

**Advanced > Local harnesses**, Harness Hub and Command-K **Advanced: Harnesses on local models** open a separate page for experienced users. The Local model connection tile and newcomer Local AI screen have no new choices or harness picker.

Choose a harness and a model that is already loaded in Ollama or LM Studio. Preflight checks the binary, exact loaded identifier, compatible model listing, reported loaded context and approximate fit. A model must be marked Fits. A reachable/configurable pair is labelled Configured only after preflight passes; temporary model/server/fit failures are Preflight blocked. Unknown memory, an unreported context, an unloaded model or an unreachable server blocks launch. Fit accounts for the full loaded context and assumes an unquantized KV cache when the running server's cache format is unknown.

Review the per-launch configuration, write the first message, then choose **Start thread**. This action sends that message and can begin project work. Opening the page and preflight never install a harness, download or load a model, start an agent session or send a generation prompt. Each thread keeps a project-scoped configuration and rechecks it before each turn. A changed model, launch command or context budget requires a new reviewed launch. Identical reviewed pairs reuse the same immutable profile without sharing their thread sessions. No global config files or existing local model bindings are changed.

- **SuperQode harness:** the existing built-in Core runtime, using worker-scoped endpoint, context and output overrides. Other threads and saved model defaults are unaffected.
- **OpenCode stable 1.19.5+ within major 1 (ACP):** `opencode acp` with `OPENCODE_CONFIG_CONTENT`. The generated `sq-local` OpenAI-compatible provider is the only enabled provider; main and small-model selections use the same local model, context/output limits are explicit, tool calling is native and permissions ask. ACP must accept the selected local model before a prompt is sent. Older, prerelease, other-major and unparseable builds are hidden from this page.
- **Goose stable 1.58.0+ within major 1 (ACP):** `goose acp` with its native `ollama` provider and `OLLAMA_HOST`, or its native `lmstudio` provider and `LMSTUDIO_HOST`. `GOOSE_INPUT_LIMIT` maps the context contract to Ollama num_ctx. Model, context and output settings are process-scoped. Subagent defaults use the same local provider/model, approve mode is requested, tool shim is disabled and automatic session naming is disabled. A private GOOSE_PATH_ROOT under application storage starts with only the documented built-in developer extension. The preview includes its initial config.yaml, created only on launch. Global Goose extensions/config are not imported or rewritten; project instructions, commands and any later recipe-level overrides still need review.
- **Eligibility:** only documented local integrations with a reviewed adapter appear. Other integrations are hidden, not listed as unsupported choices. Codex CLI does officially support local models with `--oss`, but this launcher has no reviewed Responses/output-limit adapter, so it stays hidden. Missing installations for allowlisted harnesses are labelled Not installed with a documentation link.

Earlier unreleased Goose profiles require a fresh reviewed launch because provider settings changed. Their old private files are left intact.

Configured means settings and preflight passed, not that a model has demonstrated reliable tool use. Small models may fail coding tasks. External harness tools, extensions, recipes, plugins and shell commands can access the network or apply their own settings. SuperQode strips inherited provider credentials and common model-routing overrides from the worker, but this is not an OS sandbox or a guarantee that an external harness never accesses its own credential store.

Configuration evidence is recorded in [the full local harness audit](../../docs/integrations/local-harness-support.md) and its JSON companion. It covers all 57 ACP descriptors, 15 native runtimes and 30 built-in/optional harnesses, plus the requested reference-only integrations. Unverified evidence is labelled explicitly and never grants app eligibility.

- OpenCode v1.19.5 provider/config/ACP source: https://github.com/anomalyco/opencode/tree/v1.19.5/packages/opencode/src
- Goose v1.58.0 environment settings and providers: https://github.com/aaif-goose/goose/tree/v1.58.0/documentation/docs
- These are reviewed adapter version floors, not claims about the oldest upstream version with local support. Future major schemas and shared-server config propagation require a separate review.

This is unreleased preparation, with no version bump, new DMG, signing or notarization.

## Install and start

Download the notarized DMG from the official HTTPS download page, open it and drag SuperQode to Applications. Eject the disk image, then launch SuperQode from Applications. macOS may ask you to confirm opening a downloaded app; it should identify the developer and should not require bypassing security protections. If macOS reports damaged software or cannot verify the developer, stop and report it. Do not disable Gatekeeper or remove quarantine to make a public beta work.

Open a disposable or backed-up Git project, choose Connect, select the agent or model you already use, then ask for a small change. Review the diff. Existing agents may require their own installation, sign-in, subscription or API key. No installation or paid model call begins merely by opening the welcome page.

## Privacy, permissions and costs

- The app bundles its Python engine and communicates with it locally over private pipes. It does not require a SuperQode account or send history to a SuperQode cloud service.
- A paired iPhone reaches this Mac through your own Tailscale account. Projects, keys and history stay on the Mac. Cloud models still receive prompts from the providers you configured.
- Configured providers and remote agents receive the requests and context sent to them. Their privacy terms and billing apply. Evaluation and optimization can make multiple paid requests; review budgets before starting them.
- This app is not an OS sandbox. Agent tools and the terminal can run as your macOS user. Use trusted agents and repositories, review permissions and commands, and keep backups. A UI file boundary is not a security boundary for arbitrary shell commands.
- Optional app-managed credentials use macOS Keychain. Existing agent credentials are managed by those agents. Local application data is under `~/Library/Application Support/SuperQode`. Removing the app does not remove this data, Keychain entries or credentials stored by external agents.
- History, terminal output and evidence exports can contain private project content. Inspect and redact anything you choose to share. There is no automatic crash-report upload in this beta.

## Version 0.3.9

Version 0.3.9 (build 25) bundles Python engine 2.31.6. Signing, notarization and device verification happen separately from code preparation.

- A new thread with nothing connected shows the connection grid first. Its tiles and heading are compact so the grid fits small Mac screens, and the composer collapses to a slim Not connected bar until a connection is chosen. A draft, attachments, an existing thread or an offline local engine keep the full composer.
- Advanced > Local harnesses runs documented local-capable harnesses on a model loaded in Ollama or LM Studio, kept separate from the newcomer Local AI screen.
- Advanced CLI local evaluation and lean small-model tool reliability, described above.
- `apps/macos/scripts/release.sh` builds, signs, notarizes, staples and checksums the DMG in one command.

## Version 0.3.8

Version 0.3.8 (build 24) bundles Python engine 2.31.6. Signing, notarization and device verification happen separately from code preparation.

- Local model opens one guided Local AI screen for Ollama and LM Studio. It detects installations and offers the official LM Studio headless installer only after a reviewed, explicit action. Ollama links to its official download, with Homebrew offered when available.
- Review Start, Stop, model download, load and Unload operations in the app. Progress comes from the server. Stopping the LM Studio server does not unload its daemon's models; use Unload to release them. Cancelling the download observer does not cancel an LM Studio-owned transfer.
- Your Mac shows chip, unified memory and macOS. Starter suggestions use approximate weights, context/KV cache, buffers and headroom against an estimated Metal working-set budget. Ratings are not a guarantee. Qwen3-Coder-Next is only suggested at 96 GB and up.
- Context, output budget and KV cache share one contract. Loaded context is probed and reported separately from requested context. Unknown architecture metadata uses conservative estimates. Older history may be trimmed before a request; an oversized latest prompt fails clearly before sending.
- The amber notice explains local memory, heat, battery, downloads and responsibility. Models run on the Mac; tools and other configured services can still use the network.
- Guided LM Studio downloads and loads require its native REST v1 API (LM Studio 0.4 or newer). API access restrictions are reported; this flow does not collect a server authentication token.
- Advanced retains the existing workbench, storage, compatibility and other runtime controls.
- Bundling regenerates engine metadata to match packaged source, including older base payloads.

### Connection updates

- New-thread connection tiles make the supported setup paths visible at a glance. Choose an existing agent, a SuperQode harness, a local model, an API key, ACP, protocols, a custom harness or SystemOne, or browse All connections.
- Send to Thread (Command-Shift-T) adds an editable context draft to another thread or a new thread. Preview the whole conversation or start at a recorded turn, optionally include changed-file names, then review before sending. Existing drafts and the destination agent session stay intact. Long histories show an omission warning; attachments and permissions are not transferred.
- The getting-started and connection-health Connect links now open All connections, not only subscriptions.

## Version 0.3.7

Version 0.3.7 (build 23) bundles Python engine 2.31.5. It focuses on the
coding workspace.

- A new thread opens with a clear choice of agent and model. The getting
  started guide shows once and stays available from Learning.
- The message box is larger, grows with your text and can be resized. It
  keeps keyboard focus while the agent works.
- Prompts show when they were sent. Finished responses show how long the run
  took, when it finished, the model, and tokens and cost when the agent
  reports them. Runs over ACP now keep the usage the agent reports.
- Running threads show a live working time in the thread list and above the
  message box, and a waiting time while they need your approval.
  Notifications include the thread title and duration. Threads with news you
  have not opened show a dot.
- Each turn lists the files it changed, with line counts. A file opens its
  diff for that turn. Undo this turn restores the files from the turn's
  checkpoint after you confirm, and refuses when newer edits would be
  overwritten.
- Commit, push and open a pull request from a turn with your own Git setup:
  your config, keys, credential helper, signing and hooks. SuperQode never
  stores tokens and never force pushes. It warns before pushing to the
  default branch. Pull requests use the GitHub CLI when it is installed and
  signed in. SuperQode project state is never offered for commit, and Git
  actions wait while a run is active in the project.
- Agent plans and todo lists appear as a checklist in the thread. A slim
  line above the message box shows the connection and, when reported,
  context and usage limits, with a fix action when something is broken.
- Comment on diff hunks, collect the comments, and send them to the agent
  as one follow-up.
- Keyboard: Esc stops a run, Return and Esc answer a visible approval, Up
  restores your last prompt, Cmd J toggles the terminal, Cmd Option B review
  and Cmd G thread search. The threads column can be hidden with Control
  Cmd S and resized. Messages have copy buttons.
- The Mac stays awake while a run is active. You can turn this off in
  Settings. The display may still sleep.
- Opening a very broad folder, such as your home folder or Documents, asks
  for confirmation, and agents no longer fall back to your home folder as
  their working directory. This reduces macOS privacy prompts for Music,
  Photos and other folders.
- Moving between workspace sections stays responsive with long threads.

## Version 0.3.6

Version 0.3.6 (build 22) bundles Python engine 2.31.4. Private remote access
lets a paired iPhone open projects you share from this Mac. The phone uses your
own Tailscale account. SuperQode does not relay that connection, and public
Funnel stays off.

Share each project once. Show on iPhone chooses which paired phone can open
that project. A project shared later does not require pairing again. Each
project has one connection. Harness and model changes stay with that project,
including a change made on the phone.

Local inference only starts off. Off means the phone uses the harness and model
already chosen on this Mac. On means the phone may use only a model running on
this Mac. Connect this Mac starts Tailscale when it is already installed and
signed in, then publishes the private route.

A run started on the iPhone can open in the Mac discussion for the project that
is already open. The Dock icon is the black full-bleed SuperQode mark.

## Version 0.3.5

Version 0.3.5 (build 21) bundles Python engine 2.31.4. Workspace navigation
keeps the composer and file editor mounted, applies pane changes together and
keeps the transcript and review mounted beneath Files while suspending transcript
rendering on other feature pages. Response formatting and review
preparation run away from the UI thread. Recovery writes are coalesced in the
background, and unchanged model/file/Git state avoids unnecessary redraws.
Native menu actions avoid rebuilding recent history on each update, and accent
colour providers are reused while still following appearance and preference changes.
Switching Evaluations and Optimization keeps the suite form mounted, clears live-run
consent and rechecks suite diagnostics before a different experiment. Harness Studio
keeps its editing view mounted across project navigation, and inactive editors and
dialogs do not receive focus or run refresh work. Studio uses the same native
source editor as project files, with code colouring and revision-aware buffer updates.
Navigation changes refresh only views that read navigation state. Local AI retains
its search, filters and model results across page switches, with refresh tasks and
operation dialogs stopped while the page is hidden.
Navigation checks cover first-open and repeated navigation through workspace
panels and the main feature pages. Local readiness recognizes reasoning streams,
and read-tool evidence distinguishes an empty final reply from a marker reply.

Thread lists, tabs and the composer use consistent harness colour accents,
including monochrome agent marks such as OpenCode. New conversations stay
disconnected and show a neutral placeholder until a connection is chosen.
Light/dark palettes keep harness labels legible; custom harness colours remain
stable between launches. Badge colour identifies the harness, not its status.

Evaluation tasks and candidates now use independent copies of one captured input
fixture and fresh harness state. Repository graders can run reviewed commands,
assert file contents and reject changes to protected tests. Verifier commands are
shown before native live runs and suite contents are pinned at submission. Older
held-out reports without isolation evidence must be rerun before candidate adoption.
Copies are not an OS sandbox; trusted verifier commands run as your user.

Local Quick Start adds Fast, Balanced and Capable starting suggestions, tool-call
and context probes, and a Core read-tool check. Missing context and probe warnings
remain visible. Recommended search includes Hugging Face families and the DS4
route; original weights require an appropriate conversion rather than an automatic
GGUF download. Provider setup adds Qwen regional API choices, Chinese-provider
shortcuts, key/endpoint guidance and official docs. Qwen Code setup uses `/auth`
inside its interactive CLI.

Pro verification remains a preview. These changes do not replace project CI and QA.

Closed engine pipes report a recoverable connection error instead of allowing
SIGPIPE to terminate the Mac app during a send or cancellation race.

## Version 0.3.4

Version 0.3.4 (build 20) bundles Python engine 2.31.3. Connection setup now explains
missing CLIs, SDKs and package managers, offers installation rechecks, and keeps
sign-in open until the vendor finishes successfully. Failed sign-in can be retried;
cancellation stops the pending CLI.

Local Quick Start guides an explicitly selected model through reviewed setup,
download and a bounded read-only tool check on generated data. Reopening resumes
progress; failed steps require an explicit retry. The existing local-model picker
refreshes when opened, without scanning caches on Welcome. New blank conversations
start disconnected rather than inheriting a remembered account.

Evaluation and local checks reject incomplete or failed executions even when
output text matches. Local cache inventory avoids linked directories and external
file targets, GGUF estimates handle underscore-separated names, and saved workspace
recovery remains readable after atomic writes on macOS.

In version 0.3.4, generic evaluations do not create a fresh workspace for every task and
candidate. Runs that modify files can affect later trials; use disposable fixtures
and independently verify comparisons before adopting a candidate. Text-matching
graders alone do not establish that a code change passes project tests.

## Version 0.3.3

Version 0.3.3 (build 19) bundles Python engine 2.31.2. Agent Activity starts
collapsed so the conversation has more room; Working text and the moving bar
remain visible during a run. Harness Hub cards and details show available
vendor logos, including Codex, Claude, Factory Droid and OpenCode.

Local AI adds DS4 setup for DeepSeek V4. Select your existing ds4-server and
GGUF weights, configure context and disk-KV storage, review the command and
explicitly start a loopback server. The last reviewed settings are remembered.
An existing server keeps its own settings. Once ready, select an advertised
model for a supported harness or run an explicit readiness check. Only an
app-owned server can be stopped from the app.

DS4 installation and weight downloads remain separate. This release validates
setup and server lifecycle; it does not claim a verified real DeepSeek coding
run. Super Agent is still a preview, and Monty is not bundled.

## Version 0.3.2

Version 0.3.2 (build 18) bundles Python engine 2.31.1 and reorganizes the
workspace around conversations. The dedicated thread sidebar provides search,
status filters and harness identities. Persistent conversation tabs keep open
work accessible, including when switching agents.

The conversation and composer use the full workbench width by default. Changes,
Checks and Evidence open on request; completion never opens the inspector
automatically. Agent activity starts expanded, with animated Working text and
the moving progress bar while a run is active. Files, Terminal, Tasks and
Checkpoints open project panels without switching the selected thread. Full
Review retains revision-bound feedback, staging and branch comparisons.

Harness Hub, Harness Studio, Super Agent, Evaluations, Optimization, Local AI
and Tools remain visible by name. Navigation uses a neutral default appearance;
Settings offers native accent choices. Offline Send preserves the draft. This
release also fixes completed file mentions consuming Return, delayed image paste
attaching to the wrong draft, duplicated repository shortcuts and isolation of
filenames containing consecutive dots.

## Version 0.3.1

Version 0.3.1 (build 17) bundles Python engine 2.31.1. Supported harnesses
now expose Code, Plan and Chat, plus Ask, Auto-edit and Full permissions.
Unsupported controls are hidden and rejected by the engine. Plan restricts
writes, shell and network; Full does not reopen gates closed by the harness.
After starting a new conversation with Full, the next new-conversation draft
returns to Ask, including when navigation changes while Send is pending.

Isolate draft creates a Git worktree from the current commit and transfers
the unsent prompt, staged images and files available there. Uncommitted files
stay in the source checkout, and source-only attachments remain with its draft.
Nothing runs until you explicitly send the isolated task.

The composer adds file mentions, image paste and file drops, repository
navigation pins and a compact change summary. Agent progress uses a simple animated
Working status, with real command/file details below and raw events in the
expandable activity log. Super Agent is a reviewed
preview: proposals bind the selected provider and model, saved revisions
remain disabled until explicitly enabled, and generated harnesses use builtin
tools with recursion off. Its optional Monty check prints a template; it does
not call a model, launch a child agent or install a plugin. Monty is not bundled
in this release, so that check reports unavailable rather than using host Python.

## Version 0.3.0

Version 0.3.0 (build 16) bundles Python engine 2.31.0 and adds Harness Studio,
expanded thread organization and sharing, agent activity, reviewed external
history handoffs, guided ACP setup and recovery, opt-in background execution,
and a local-model workbench for discovery, downloads and server setup.

Strands is available through ACP, CLI, TUI and native connection guidance.
Its runtime is installed separately and preserves governed tool approvals.
Opening the app does not install runtimes, download model weights or start
paid model calls; setup and execution require explicit actions.

Harness Studio saves immutable revisions, while unsaved drafts last only for
the current session. Repeated checks use a restricted read/edit profile and
do not certify a complete harness. External history imports reviewed text,
not live sessions. Background execution requires opt-in and cannot survive
engine or Mac loss. Local compatibility checks are not coding-quality scores.
The Pro Settings section provides a link to the SuperQode website.

## Version 0.2.1

Version 0.2.1 (build 15) introduced the SuperQode Pro section in Settings.
The section now contains only a link to the SuperQode website, with no
commercial workflows or release-decision examples. The welcome tagline is
"The harness layer for coding agents". This version bundled Python engine 2.30.0.

Opening a project from Welcome now enters its workspace even if that project's
saved destination was Welcome. Saved tabs and drafts are preserved.

## Version 0.2.0

Source version 0.2.0 (build 14) presents the harness engineering update introduced
in 0.1.12 under the new macOS release version. This version preparation changes
metadata and documentation only; the bundled engine version is now 2.30.0.
Application behavior is unchanged. The update includes:

- Inspect suite hashes, held-in/held-out counts and smoke-only grading warnings
  before starting a run. Setup checks remain separate from quality measurements.
- Select development or validation splits and compare a baseline with up to eight
  explicitly selected candidate HarnessSpecs.
- Reopen evaluation and optimization evidence from project-specific experiment
  history without launching another run.
- Open harness creation, routing budgets, tuning, benchmarks, failure mining,
  candidate ledgers and revision lifecycle forms directly from experiment pages.
- Require complete, consistent, non-smoke held-out task evidence before an Omni
  candidate passes its gate or can be saved as a project harness. Older reports
  lacking this evidence require a new validation run.
- Credential-free harness setup checks, offline synthetic tuning practice and a
  dedicated harness learning path in the getting-started guide.
- A dedicated native tuning screen for saved rounds, uncertainty-based example
  selection, label/rationale review and verified candidate decisions.
- More complete agent subprocess shutdown and rejection of workers that exit
  without a valid terminal result.
- A hash-verified Authlib 1.9.1 security overlay for the bundled runtime.

Other advanced actions use the shared engine's typed forms; this version does not
claim full TUI parity. Setup checks and synthetic practice are not general
quality benchmarks or release approval.

## Version 0.1.11

Version 0.1.11 (build 12) bundles Python engine 2.25.0 and includes the
latest native session recovery and scoped review changes:

- Per-conversation composer drafts, project navigation history, transcript reading
  positions and local recovery of unsaved file edits, with conflict handling.
- A Review workspace for This turn, Uncommitted and Branch comparisons, with
  line feedback, saved feedback drafts and guarded whole-file staging.
- Stable conversation identity across follow-up and compaction runs.

It also retains the Command-K palette, paginated run activity with retry, and
evaluation and held-out optimization comparisons. Review feedback is saved as a
draft for a follow-up request; staging requires an explicit action. Recovery of
unsaved file edits offers conflict handling when files have changed on disk.

## What changed in this beta

- Clearer connection navigation, working dialog controls and simpler subscription and ACP selection.
- Faster composer and streaming updates, rendered Markdown, syntax-coloured code and grouped agent activity.
- Pure black and white appearance, readable branding and syntax-coloured source editing.
- Conversations stay together when switching agents, with compatible native session resume and portable context handoffs.

## Known limitations

Connection availability depends on the installed agent, its version, advertised capabilities and your account. Integrations and advanced workflows are experimental during the beta and may fail. A catalog entry does not guarantee compatibility with every account or agent version.

Full terminal parity is not included. Dedicated session fork/tree controls, global approval-mode switching and bespoke resource/optimizer dashboards are not part of this beta. Private iPhone access uses your own Tailscale account and stays on this Mac. Public tunnels are not used. Some advanced workflows use typed command forms. Resume, model configuration and cancellation depend on the selected runtime's capabilities.

## Update, report and recover

Updates are manual. Quit SuperQode, download the newer notarized beta and replace the app in Applications. Keep a backup before upgrading; do not assume a newer data format can be opened by an older app. There is no automatic updater or remote kill switch.

Report issues at https://github.com/SuperagenticAI/superqode/issues with the app version, macOS version, agent version and reproduction steps. Do not post API keys, transcripts or private code without reviewing them first. For sensitive security reports, use the repository's security reporting policy rather than posting exploit details publicly.

If a task fails, inspect its recorded status and Git diff before retrying. Interrupted runs are not automatically replayed. Stop using the beta on important repositories if you encounter data loss, unintended execution or an authentication/credential exposure issue, and report it.


## 0.3.9 release smoke checklist (on a Mac)

- Build in Xcode or with the normal Mac build script. Confirm About and Info.plist show 0.3.9 (25). Inspect the staged runtime: one superqode dist-info, version 2.31.6, matching manifest and imported source. Rebuild using an older base payload and confirm no 2.31.4 metadata remains.
- New thread: exercise every connection grid tile, Back and All connections. Local model opens the newcomer screen. API-key setup and existing agent routes still work.
- Send to thread: Command-Shift-T, whole history and starting turn, existing and new destination, existing draft preservation, omission warning and cancel. Confirm no prompt is sent until explicitly submitted.
- Local AI before opening a project: inspect device and engine detection, notice and Learn more. Ensure merely opening it never installs, downloads or sends a model request.
- With neither engine installed: review the LM Studio official installer command and consent, observe output and re-detect. Test failure/cancel/retry. Check Get Ollama and optional Homebrew. Test Ollama.app installed but never opened and lms outside PATH.
- For each engine: start on loopback, download a small suggested model and watch byte progress, close/reopen setup, cancel/retry, load and check requested versus actual context, finish the bounded check, then Start coding. No prompt should be sent by Start coding.
- Check fit guidance on 16, 24, 32, 48, 64 and 96 GB profiles. The 80B Q4 artifact must not show Fits on 64 GB. Check long context increases the estimate and unknown size is labelled unknown.
- Send a long tool-heavy thread: old complete turns may be trimmed, tool results must stay paired, output stays within the available window, and an oversized newest prompt gets a visible error. Confirm Ollama num_ctx does not jump to a family default.
- Unload and verify memory release without deleting weights. Stop app-started Ollama and LM Studio. Adopted Ollama must not be killed. For LM Studio, Stop only appears for an app-started server; unload separately if models remain resident.
- Open Advanced and verify other runtimes, library, storage and compatibility remain accessible. Run the new LocalModelTests on macOS. Check light/dark mode, keyboard focus, narrow-window scrolling and sheet dismissal.

### Advanced local harness smoke checks (on a Mac)

- Build and run the macOS app in Xcode. Verify Advanced > Local harnesses, Harness Hub and Command-K all reach the same separate page. Confirm the newcomer connection tile, Models and guided Local AI remain unchanged and show no harness options.
- Open Advanced without loaded models, with either server offline and with missing allowlisted binaries. Confirm honest status, installation links and disabled Start thread. Install an unwired integration or an older/prerelease/other-major OpenCode or Goose build; it must not appear as an unsupported row. Only SuperQode, reviewed OpenCode and reviewed Goose may appear. Merely opening or refreshing must not start an agent or send a generation request.
- Load a small tool-capable model in Ollama and LM Studio separately. Confirm exact loaded model identifiers, requested/loaded/use context, maximum output, Fits and the previewed loopback endpoint. Test a missing compatible model ID and a server that does not report loaded context; both must block.
- Select an oversized model, an unknown-size model and an excessive loaded context. Confirm launch is blocked rather than silently lowering the displayed memory estimate to a smaller request budget.
- For SuperQode, OpenCode 1.19.5+ within major 1 and Goose 1.58.0+ within major 1, review configuration and explicitly submit a harmless first message. Confirm a new thread opens using the selected harness/model, replies appear, permission prompts work and a second message resumes the same session. Never use an important repository for the first check.
- For OpenCode, check that ACP accepts the exact sq-local model and refusal stops before sending. Verify main and small-model settings remain local. For Goose, verify native provider `ollama`/`lmstudio`, host-only endpoint, matching main/subagent model, context/output limits and Ollama GOOSE_INPUT_LIMIT. The private config must select that same provider and enable only the developer extension. Global configuration must remain unchanged and approval behavior must work. Review any later extension or recipe changes.
- Switch to an unrelated thread and confirm its endpoint, keys, model and context are unchanged. Restart the app and reopen the local thread. Change/unload its model or stop its engine; continuation must block with a visible error, never fall back to a cloud model.
- Check configuration files before and after launch: global files must remain unchanged. Retry the same accepted launch command after a lost response and confirm no duplicate job. Exercise light/dark mode, narrow layout, keyboard access, project switching during preflight and draft preservation on launch failure.
- Run LocalHarnessNavigationTests and the existing macOS unit tests in Xcode. Python fixture tests cover configuration and thread routing, not real installed third-party harness versions or macOS compilation.

### Local model evaluation and reliability smoke checks (on a Mac)

- Build the bundled engine and app in Xcode. Exercise the connection grid and Send to Thread again. Confirm Local model still opens the same simple newcomer screen, with no new controls, harness choices or evaluation prompts. All shipped starter descriptions must be catalog-verified, with no fabricated Tested claim.
- On a disposable Mac account, follow the linked evaluation guide for Ollama and LM Studio separately. Explicitly consent, inspect all five task outcomes and retained fixtures, and confirm a failing/partial/simulated report cannot promote. Unknown token usage must stay null. No report may be overwritten automatically.
- Import a passing run, refresh Local AI and check only fitting tested suggestions for that engine/tier take priority. Other engines and lower-memory or larger-context setups must retain catalog-verified fallbacks. Installed models and saved selection must remain available. Inspect recorded artifact/quantization before interpreting Tested.
- In a disposable native local thread, check a 4B/9B model and an unknown-size alias at 8K context use the compact toolset. Check a larger model above 8K and a cloud thread keep their ordinary profiles. Ensure custom/project instructions remain and permission prompts still apply.
- Exercise fenced arguments, single quotes, trailing commas, an explicit text call and an unambiguous wrong argument name. Check repaired values, especially file content, are unchanged. Conflicting names and wrong types must not execute a tool. An invalid batch must not execute valid sibling edits either.
- Make the model return three invalid batches in streaming and non-streaming turns. Confirm exactly two corrective retries and a visible stop, no repeated mutations or infinite loop. Check doctor JSON and get_context_remaining report local counters and lean mode; no counters, prompts or results should be uploaded.
