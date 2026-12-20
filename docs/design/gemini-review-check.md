# SuperQode design review • Independent check of Gemini’s critique

20 December 2026 · SuperQode 5b0f1d32 · Review only

**Verdict.** Proceed with continuity fixes and a local memory prototype. Resolve deletion, authorization and evidence boundaries before automatic learning. The review identified real integration gaps. Its estimates, device timing claims and some proposed remedies go beyond the evidence. The findings below describe the reviewed revision. The implementation notes that follow supersede the earlier open decisions.

## Phase 0 implementation notes

- **Mac** — Quick pairing can grant session access across folders with one approval. Existing devices retain their previous scope. A per-device switch enables all-session sync, and a folder exclusion removes automatic access. Project grants still control standalone task creation, file access and factories. The Mac reports pairing separately from reachability. Tailscale is still the transport.
- **iPhone** — The deployment target stays at iOS 17. The conversation keeps loaded turns during refresh, stops following while reading history and checks for a newer turn before sending. A compatible Mac resolves the next turn’s route without rewriting the shared project profile. Older hosts still use the existing project picker behavior.
- **Watch** — Twelve recent conversations sync through iPhone. Search uses the phone’s recent activity, so older threads beyond that window still need Explore on iPhone. Sending requires confirmation. The bridge and Siri assemble pages with the iPhone parser. A long or stalled page sequence stops after at most sixteen calls.
- **Memory** — Empty or ambiguous local IDs cannot erase records. Supermemory and Cognee operations use project-specific defaults. Single-record deletion stays disabled for Cognee. Vendor memory preferences remain unchanged. The standalone core and Superagents are subsequent work.

### Device verification still required

1. Pair over Tailscale on a Mac with only subscription CLIs. Open unrelated folders and a fork. Check that a restricted phone sees neither an excluded source nor its automatic forks. Revoke the phone during refresh.
2. On iOS 17 and a current iPhone, read earlier turns, background the app, start a new turn on Mac and resume. Verify the reading position, draft, selected route, approval controls and Jump to latest. Confirm the shared project route stays unchanged.
3. On a paired Watch, dictate a search outside the snapshot, cancel a send and check that no job starts. Confirm once and verify one job. Disconnect the phone and verify stale status. Try a multi-page answer and check Siri from a cold launch.

## Four recommendations

| Decision | Recommendation | Acceptance criterion |
|---|---|---|
| iOS target | Retain iOS 17. Use newer scroll APIs conditionally on iOS 18+. Keep a stable message anchor and offset fallback for 17. The build SDK and deployment target are separate decisions. | Open, scroll up, lock and unlock, switch apps, receive another turn and load earlier history on both OS generations. Restore the same passage and draft. |
| Remote | Fix existing Tailscale pairing first. Then add optional nearby discovery with Bonjour and authenticated pairing. Keep hosted relay and push separate opt-ins for a later release. | A CLI-only Mac works without a second model or API key. Remote off stops all companion routes. Picking a Mac home folder never silently broadens phone browsing rights. |
| Idle learning | Allow optional on-device summarization after deterministic capture works. Reuse the existing Apple model helper when available. Never fall back to cloud. | Unavailable model, battery pressure or canceled work leaves evidence intact. An inferred summary cannot turn an unverified claim into a passed test. |
| Watch | Default to Needs You, pinned agents and around 10–15 recents. Preserve access to older sessions through lightweight search via the reachable phone. Offer Open on iPhone for full history. | An older unpinned authorized session can be found without Settings. The phone rechecks access independently of the recent list. Every actual send has a clear confirmation. |

Apple documents [Smart Stack Live Activities on iOS 18 and watchOS 11](https://developer.apple.com/videos/play/wwdc2024/10068/). They can supplement the existing app on supported devices. [WatchConnectivity](https://developer.apple.com/documentation/watchconnectivity/transferring-data-with-watch-connectivity) can wake a reachable companion in the background. Keep responses short and asynchronous. No fixed 15-second guarantee or universal 65 KB limit is assumed. [Local network access](https://developer.apple.com/documentation/bundleresources/information-property-list/nslocalnetworkusagedescription) needs disclosure. [Background pushes](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app) can be delayed or dropped. Do not promise five-second setup, immediate wake or continuous background delivery.

## Findings against the code

### 1. CLI memory and prompt routing — confirmed integration gap

[Codex host tools](../../src/superqode/runtime/codex_host_tools.py) call the provider factory without naming a provider. It defaults to local. [Reminders](../../src/superqode/agent/reminders.py) explicitly instantiate local memory. Resolve both, automatic extraction and future tools through one scoped agent choice including Off. Keep a vendor’s independent memory setting unless the owner changes it. The [Swift MCP helper](../../apps/macos/SwiftMCP/README.md) exposes an inspection service today. Private memory needs its own authenticated, job-scoped interface before that transport can be reused.

Parse commands before context assembly. Skip control turns and structured review routes. Favor on-demand reads and a small optional opening brief where supported. The original plan already guards command routing. [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) depends on an identical prefix. Adding context to a new user turn does not necessarily invalidate the earlier conversation prefix. Treat native persistence as possible and measure each CLI. Recheck a brief after checkout changes or revocation. Never preserve stale advice for cache efficiency.

### 2. Learning and evaluation — confirmed limits

[Codex](../../src/superqode/runtime/codex_events.py) allows a missing exit code on a completed tool. [Grok](../../src/superqode/runtime/vendor_cli.py) and [Antigravity](../../src/superqode/runtime/antigravity_cli.py) have result paths without a normalized exit code. Link calls and results by ID. Require a known check, checkout, explicit outcome and coverage of the intended tests. Even exit zero can mean no tests ran. Store unknown where evidence is missing.

[Harness²](../../src/superqode/harness/refinement/models.py) rejects non-CodeGem backends. [Trace cases](../../src/superqode/factory/supertrace_learning.py) have review, outcome and binding requirements. [Promotion](../../src/superqode/harness/promotion.py) targets actual HarnessSpecs. Retain these paths for supported workloads. Do not make ordinary Superagent learning depend on them. Use a separate authorized desktop evidence view. [Apple model availability](../../apps/macos/Sources/SuperQodeAppleModel/AppleModel.swift) and [structured generations](../../apps/macos/Sources/SuperQodeAppleModel/AppleConversation.swift) are reusable. Model availability and compute cost still matter.

### 3. Automatic sharing — reproduced with a qualification

[Remote access](../../src/superqode/desktop_service/remote_access.py) rejects an agent-managed provider as a default Workbench model, then tries a prior compatible profile. With no fallback the project opens but auto-sharing fails. The service records a pending issue. The Mac setup should present it. The 20-profile cap and fork/worktree skip are intentional in [current tests](../../tests/test_desktop_companion.py).

Introduce authorized session discovery independently of profiles. Keep explicit exclusions. Validate the actual Mac route again for replies. Do not globally weaken the model validator, allow the phone to nominate an arbitrary executable, or simply remove the profile limit. [Remote roots](../../src/superqode/desktop_service/remote_workspaces.py) govern browsing and creation. A local home folder can be suggested there without automatically granting access.

### 4. iPhone continuity — confirmed mechanism, device reproduction pending

[JobScreen](../../apps/ios/SuperQode/JobScreen.swift) clears events, history, cursors and detail when its task starts with an active scene. It does not wipe all state on every phase. Loading history then shifts the visible content. The initial scroll targets a pending approval only. A separate project.connection call changes project-level state. Keep the conversation’s visible rows stable, update the active job incrementally, reset only its cursor on change, and scope new CLI choices to the next turn. Test this before deciding whether a screen rewrite is necessary.

### 5. Deletion and packaging — address before new memory UI

- **Reproduced data loss.** [Local forget](../../src/superqode/memory/providers.py) matches every ID for an empty string and every shared prefix for an ambiguous one. Require a nonempty exact ID or uniquely resolved prefix. Reject ambiguity without writing. Add a two-record regression test.
- **Upstream scope.** Cognee passes a record ID as a dataset. [Cognee documents dataset-wide deletion](https://docs.cognee.ai/api-reference/forget/forget-data%3A-one-item-a-dataset-its-memory-only-or-everything). Disable single-record deletion until the installed SDK’s semantics and receipt are verified. Supermemory search omits the write-side container filter. Require provider-side partition tests. No actual hosted deletion or disclosure was tested.
- **Runtime.** The packaged Python tree has SQLite 3.49.1, FTS5 and core secure deletion off by default. [SQLite’s security notes](https://www.sqlite.org/cves.html) identify CVE-2026-119374 involving a corrupted FTS5 index under secure deletion, fixed in 3.54.0. [WAL reset](https://sqlite.org/wal.html) is a separate issue. Version 3.51.3 alone does not clear both. Use an up-to-date patched build with both fixes or verified backports. Until then keep sensitive FTS indexes ephemeral or use bounded exact lookup. Rebuild and VACUUM on every Forget is expensive and cannot establish forensic erasure. Block recall transactionally, invalidate derivatives and verify cleanup after restart.
- **Service.** Keep all retrieval, model work and index maintenance outside the admission lock in [DesktopService.start](../../src/superqode/desktop_service/service.py). Respect [Mac signing](../../apps/macos/scripts/sign-bundle.py). Native extensions require packaging review. The existing [extra conflicts](../../pyproject.toml) support isolating optional providers.

### 6. Watch and App Intents — confirmed paths, timing claims unproven

[Watch submit](../../apps/ios/Watch/SuperQodeWatch.swift) calls transfer directly when sending is enabled. The confirmation state is unused. [WatchBridge](../../apps/ios/SuperQode/WatchBridge.swift) reads a single event page with fewer answer variants than iPhone. It limits draft eligibility to six recent rows. The Watch receives projects without rendering a project picker. Reuse one answer assembler and enforce grants independently of the visible list. Four intents depend on a shared store started by [app tasks](../../apps/ios/SuperQode/SuperQodeCompanionApp.swift). Cold-start failure is plausible and needs a terminated-app test before being called universal.

### 7. Remote and privacy — keep current boundaries

Expose existing Keep Mac Awake and actual device state. A LAN path still needs authenticated identity and revocation. A relay cannot execute on a sleeping Mac. The original proposal already separated hosted connectivity from private access. Keep that distinction and update disclosures before offering any hosted route.

### 8. CLI switching, themes, images and cross-repo work — accept selectively

[Route probes](../../src/superqode/desktop_service/connection_probe.py) distinguish configured from verified access. Use Installed, Access unverified and Ready honestly. Start with curated accessible themes. Preview only explicitly attributed, validated image outputs. A changed image in a diff may be a private fixture or an unrelated edit. Keep consultation asynchronous, bounded and single-hop. Existing project concurrency checks can reject new work. Deadlock is a design risk for future blocking waits, not a reproduced current failure.

## Verification performed

- Nine existing auto-share tests passed, with 35 unrelated tests deselected. They assert today’s limitations. They do not establish that all-session continuity works.
- A synthetic provider=agent project with no fallback hit the connect-a-model error. An empty-ID forget on a temporary two-record store left zero records. No real memories or profiles were changed.
- The Mac runtime interpreter reported Python 3.13.6 and SQLite 3.49.1. A temporary in-memory FTS5 table opened successfully. This is not a signed distribution test.
- No live device, Siri, Watch, hosted-provider, performance or end-to-end tests were run. Treat estimates and performance targets as hypotheses.

**First release test.** Pair a new CLI-only Mac, open 25 unrelated folders including a worktree and a non-Git folder, and confirm all authorized sessions appear. Check an excluded session remains hidden. Read older code while a new turn arrives, then lock and unlock. Confirm Watch replies exactly once. Separately prove blank and ambiguous memory IDs cannot remove any record.
