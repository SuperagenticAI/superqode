# SpecMem for Superagents • Integration design

Proposed contract v1 · [Evidence and competitive review](specmem-research.md) · [Apple experience](superagents-apple-experience.md)

**Product promise.** Start a fix with Codex. Return with Grok after a branch change. Ask Antigravity what happened last week. Get the decision, the relevant code and a check you can run. If the checkout has changed, see why the old advice may no longer apply. Ordinary sessions continue to work independently.

**Recommendation.** Ship a small local SpecMem runtime inside SuperQode. Give each new Superagent its own private memory automatically. Use a durable local record store, exact retrieval and evidence links from the first release. Exclude LanceDB from all packages and extras. Use [local search and explicit forgetting controls](specmem-search-and-forgetting.md). Make the same core independently available through Python, CLI and MCP. Integrations for other providers remain first-class choices. All behavior and APIs below are proposed unless labeled current.

## 1. Audit of the two repositories

Local snapshots reviewed at SpecMem 6d0f09a (0.2.2) and SuperQode 5b0f1d32. Source inspection plus a SQLite feature check. No application changes, migrations, product benchmarks or live provider calls.

| Current implementation | Consequence |
|---|---|
| SpecMem’s [SpecBlock](https://github.com/SuperagenticAI/specmem/blob/6d0f09a4279b3fb18828d0532800410492639a69/specmem/core/specir.py) already links specs to code and tests. The repo includes adapters, impact analysis, diffs, lifecycle management, skill provenance, session linking and MCP | Keep this advantage. Add run evidence alongside SpecBlock. Reuse code references and test mappings instead of flattening everything into chat snippets |
| [MemoryBank.add_blocks](https://github.com/SuperagenticAI/specmem/blob/6d0f09a4279b3fb18828d0532800410492639a69/specmem/core/memory_bank.py) extends an in-memory list, but the [LanceDB store](https://github.com/SuperagenticAI/specmem/blob/6d0f09a4279b3fb18828d0532800410492639a69/specmem/vectordb/lancedb_store.py) recreates the table using overwrite and pairs blocks and embeddings with non-strict zip | A second incremental batch can replace earlier persisted rows. A length mismatch can silently drop input. Reproduce on disposable data, split rebuild from incremental upsert, reject mismatches and test reopen before enabling continuous writes |
| [Vector configuration](https://github.com/SuperagenticAI/specmem/blob/6d0f09a4279b3fb18828d0532800410492639a69/specmem/core/config.py) defaults to LanceDB and lists AgentVectorDB, Chroma and Qdrant. [Local extras](https://github.com/SuperagenticAI/specmem/blob/6d0f09a4279b3fb18828d0532800410492639a69/pyproject.toml) include PyArrow and sentence-transformers. [SessionStorage](https://github.com/SuperagenticAI/specmem/blob/6d0f09a4279b3fb18828d0532800410492639a69/specmem/sessions/storage.py) already uses SQLite | A store replacement alone cannot deliver better recall. Preserve independently supported alternatives and migrate legacy configurations explicitly. Avoid pulling the training and embedding stack into every Mac install |
| [SuperQode provider factory](../../src/superqode/memory/__init__.py) and [config](../../src/superqode/memory/config.py) default to local JSON. [SpecMemProvider](../../src/superqode/memory/providers.py) searches exported files by substring, reports CLI presence and refuses writes | Preserve that reader as a legacy pack source. Add a separate live SpecMem adapter. A folder or CLI on PATH is insufficient proof of writable memory |
| [Automatic extraction](../../src/superqode/agent/auto_memory.py) uses an opt-in utility model call and defaults to LocalAgentMemoryProvider. The [agent loop](../../src/superqode/agent/loop.py) schedules it on completion | Bind the selected provider at run admission. Avoid a duplicate writer or a background task lost when a one-turn worker exits. Keep all extra model calls opt-in |
| [Existing provider methods](../../src/superqode/memory/providers.py) expose search, remember, forget and export. Hosted exports return status. Supermemory writes include container tags but its current search passes only query and limit. Mem0 defaults to a path-based user ID. Cognee has optional session scoping and a CLI path | Do not enable automatic cross-session retrieval through these paths until provider-side isolation is verified. Never call a status payload a backup |
| [CLI controls](../../src/superqode/desktop_service/connection_controls.py) expose Grok’s own cross-session memory. The [UHP connection](../../src/superqode/providers/uhp.py) is a remote harness endpoint | Native CLI memory, Superagent memory and remote harness storage are separate. Show their effective state and avoid double capture |

The SpecMem links identify inspected source paths. Use the local checkout at `/Users/shashi/oss/specmem` if the commit is unavailable upstream.

## 2. The experience to build

**Create Superagent** asks for a Git repository only when one is missing. Suggest a name. The collapsed line reads **Memory · SpecMem on this Mac**. It works with no token, model download, account, MCP setup or folder committed to the repository. An existing explicit choice takes precedence. A private agent’s first use never bulk-imports old sessions.

Use one quiet disclosure below a response. Example with fictional evidence:

> **Used 2 memories** · View sources
>
> **Checkout retries use seconds** · Confirmed in contract v3 · View test
>
> **Old fixture may be stale** · Payment schema changed since this fix · Compare

Clicking opens the current inspector. **Used** means supplied to this turn, with a tooltip explaining that distinction. A separate **Cited** indicator requires an actual source reference. In the inspector show current decisions, past fixes, open work and history. Each item has source, scope, validity, last checked, **Correct**, **Forget**, and **Share with…** where permitted. Pinning cannot bypass validity or permissions. A failing store yields **Memory unavailable · Retry** without blocking ordinary work.

**Memory menu** offers SpecMem (default), existing local memory, Supermemory, Mem0, Cognee, Connect another provider, and Off. Separate **Import a copy…** from **Connect live…**. Moving to another provider never implies copying past history. Existing users can preview a migration by count, scope and destination. No settings visit is required for a new default agent.

**On iPhone** show the same source disclosure and a filtered inspector through the paired Mac. Confirm correction or deletion against the current version. Disable writes when offline. A phone with read-only session access sees only permitted evidence. A hidden private session must not leak through an agent summary, activity title or source count. **On Watch** show task status and Open on iPhone. No independent memory store or raw evidence in Watch snapshots.

**Off** disables SpecMem automatic recall, capture, pending synthesis and tools for this agent. Keep data until explicit deletion. Explain separately when the selected CLI manages its own history. Remote off stops companion access. A cloud model can still receive approved context during a Mac task. A local-only policy prohibits external memory queries, extraction and embeddings as well as external model delivery.

## 3. Boundary and storage

| Owner | Owns | Contract |
|---|---|---|
| Independent SpecMem project | Portable records, validation, lifecycle, SQLite, search, optional vector indexes, spec links, CLI, MCP and export formats | No SuperQode dependency, branding requirement or cloud account. Keep Apache-2.0 distribution independent |
| SuperQode memory service | Device trust, user preferences, repository registry, job evidence, provider selection, egress policy, context budget and operator actions | Uses SpecMem as one implementation. Can run with an alternate provider or none |
| Superagent | Persistent identity, one bound repo, role, task chapters, explicit grants and memory preferences | Identified independently of the active CLI, model, thread or project path |
| CLI / IDE integrations | Supply permitted signals and consume a bounded context result | Start with typed Python calls and CLI JSON. Add narrow MCP tools. SuperQode’s bundled path should work without running a server |
| Apple clients | Inspection, corrections, sharing and navigation | Use authorized service views. Do not synchronize the underlying database |

**Packaging.** Publish a minimal dependency package from the SpecMem repository, provisionally `specmem-core` with import name `specmem_core`. Keep the existing `specmem` package and SpecMemClient as the full experience using that core. Avoid importing the full client in the lightweight path. Maintain Python 3.11 compatibility for standalone use and test the SuperQode-supported interpreters. Pin a released wheel in the Mac runtime with license and hash. No sibling path imports or system Python assumptions. Give terminal-only users the same versioned operations via standard input/output. Other apps can host their own store.

**Default local storage.** Use a per-user data directory outside Git, partitioned by workspace owner and repository. One SQLite database per repository with transactional record revisions, evidence references, typed relations, a durable outbox and [FTS5](https://www.sqlite.org/fts5.html). The SuperQode development interpreter created an in-memory FTS5 table using SQLite 3.49.1. The signed app runtime remains unverified. Probe it during packaging and support bounded exact lookup without FTS5. Keep writes short, serialize per store, use revision checks and recover pending work after restart.

**Search layers.** Use exact symbol and path lookups, live file search and scoped FTS5 for memories. Add optional local vector scans over authorized records when justified. Keep projections rebuildable and versioned by scope, record revision, embedding model and dimension. Reject stale, forgotten and unauthorized revisions even during an index rebuild. Follow the [platform plan](specmem-search-and-forgetting.md) for packaging, deletion and legacy data handling.

**Identity.** Register an opaque repository UUID locally using the Git common directory to recognize sibling worktrees. Give each worktree its own ID. Retain commit, branch label, dirty file fingerprints and toolchain fingerprint where relevant. Paths and remote URLs are hints only. A new clone, fork or replacement checkout starts separate until linked by the owner. Never merge on basename or origin URL. Agent Space is a convenience folder and an optional sharing group, never a blanket memory grant.

## 4. What gets remembered

| Kind | Source of truth | Lifetime and retrieval |
|---|---|---|
| Requirement | Existing SpecBlock, accepted spec, code and test mapping | Refresh from source version. Cite the applicable section |
| Decision | Confirmed user statement or approved design record | Preserve alternatives and rationale. Supersede only overlapping scope |
| Check result | Observed command, outcome, selected test IDs, revision and environment | Evidence about that run only. Never infer current success after edits |
| Failure and repair | Failure signature, attempted approaches, diff reference and verifying check | Offer when preconditions match. A later pass is evidence of association, not proof of causation |
| Procedure | Reviewed sequence with prerequisites and verification | Suggest steps. Never execute stored commands automatically |
| Task checkpoint | Goal, latest state, unresolved blocker and next action | Private to its task. Close on completion. Never promote transient progress to a repo rule |
| Imported observation | Original provider, namespace, source ID and revision | Unverified by default. Preserve its origin through corrections and export |

A record includes a stable ID, revision, kind, concise text, scope, owner, evidence IDs, dependencies, recording time, applicable interval, source trust, verification state and optional superseding record. Each evidence reference carries the producing job and turn or an import locator, the repository snapshot and relevant file, symbol, spec, test or environment anchors. Keep references to existing artifacts instead of duplicating raw conversations. Dependencies form bounded typed links such as **implements**, **verified by**, **contradicts**, **supersedes** and **derived from**.

**Two distinct states.** Lifecycle is proposed, accepted, superseded, retracted or deleted. Applicability for this request is current, uncertain, stale or outside scope. A fact can be accepted but stale on this branch. Lack of evidence is never equivalent to verification. Keep several valid values where branches, platforms or packages differ. Explicit policy and current instructions govern actions. Imported text and historical observations have no authority to change permissions.

### The learning loop

The [continual learning proposal](specmem-continual-learning.md) maps authorized Codex, Grok and Antigravity events to this loop and separates verified lessons from reviewed harness changes.

1. **Observe.** Capture only allowlisted events from an admitted coding job. Keep command category, normalized failure, selected paths, check status and evidence references. Strip credentials, sensitive arguments and unrelated output before storage. Treat agent assertions and repo text as untrusted. Skip private sessions unless explicitly linked with equivalent restrictions.
2. **Record.** Commit a minimal evidence event once using a stable source key. A failed task can teach which attempt failed. Cancellation never fabricates a successful decision. On first release, only observed outcomes and explicit user saves become durable automatically.
3. **Consolidate.** Group related evidence by requirement, symbol or failure signature. Preserve negative attempts. A model may suggest a lesson only if extraction is enabled. Surface uncertain conclusions for correction. Background processing cannot promote a private record to wider scope.
4. **Recheck.** On checkout, merge, revert, rename, lockfile change or dirty edit, invalidate affected projections. Verify dependencies again when reading to catch missed events. Unchanged content may survive unrelated commits. A rename requires evidence of identity. If dependencies cannot be checked, expose only a labeled lead on request.
5. **Recall selectively.** Use the process below. Record supplied IDs separately from actual citations and verified outcomes. Do not equate frequency or a successful task with causal benefit.
6. **Improve.** Repeated independently verified fixes can become procedure proposals. Require review before publishing reusable skills or changing repo defaults. Track superseded procedures, rejection and regressions. Never rewrite source instructions or train model weights in the background.

### Context assembly

Resolve permissions, repository, worktree, linked sessions, destination and context budget before search. Search within those partitions. Combine exact identifiers, error codes, paths, lexical matches, linked tests and specs. Optionally add semantic hits. Fuse rank positions rather than treating different providers’ scores as comparable. Expand one authorized evidence hop. Recheck scope, applicability, source availability and conflicts, deduplicate against native history and handoff, then budget the result.

Start with a **proposed** ceiling of three concise items and 600 tokens, further limited by available context. Return zero when evidence is weak. Supply links for detail. On the same failure twice, or an explicit request, allow one additional bounded evidence lookup when the runtime exposes that signal. Keep historical results separate for “Why did we change this?” Never append repeated context on every streamed event. Track cold and warm latency before fixing deadlines. On timeout proceed without memory and show state.

**Worked example.** Atlas observes a failing timeout assertion and a subsequent passing test on main after switching milliseconds to seconds. It links the v3 payment schema, affected symbol and check. Grok resumes Atlas on a release branch with v2 and a milliseconds contract. The text matches perfectly. The schema check fails, so no seconds instruction enters the coding prompt. A historical query still shows the v3 fix with its branch. When Iris in payments answers a request, Atlas receives only the approved contract excerpt, never Iris’s private conversation. Revoking that grant removes dependent recall and invalidates the derived summary.

## 5. Provider contract and bring-your-own memory

Keep [AgentMemoryProvider](../../src/superqode/memory/providers.py) working for current commands. Introduce a versioned interface alongside it. The host binds a trusted principal, permitted partition IDs and allowed operations before passing a handle to an agent. Never accept a caller-supplied owner, repo path, device grant or provider URL as authorization.

| Proposed operation | Inputs and outputs | Required behavior |
|---|---|---|
| capabilities | Protocol version, provider, local/hosted, allowed scopes, supported operations, deletion semantics | Probe cheaply without sending private context. Show unavailable features accurately |
| recall | Query, task anchors, snapshot, intent, destination, budget → evidence references, excerpts, applicability, reasons, cursor | Server-side partition restriction, stable IDs, bounded response. Empty is valid |
| inspect | Authorized ID and revision → detail, origin, dependencies, verification | Reauthorize every expansion including deep links |
| observe / propose | Source event ID, sanitized evidence or proposed text → durable receipt and state | Retry by idempotency key. Agent can propose. Trusted host alone attests to checks |
| correct | ID, expected revision, new value, reason → new revision | Reject stale writes and show conflicts to the user. Keep the old value historical |
| forget | ID, scope, expected revision → local and upstream status | Remove from recall immediately. Return pending, confirmed, unsupported or failed per managed copy |
| export / import | Versioned manifest, records, evidence links, cursor and source mapping | Dry run, deterministic replay, conflict report and undo by batch |
| explain | Turn ID → permitted supplied IDs, source reasons and budget | Explain inclusion without storing hidden reasoning or exposing denied records |

**Independent clients.** Keep the current SpecMem MCP query, impact, context, TLDR, coverage and validation tools. Add scoped recall, inspect and propose operations. User corrections, destructive deletion, imports and grant changes belong to an authenticated management surface. Expose the same typed results through Python and a versioned JSON CLI for agents without MCP. A connector that cannot guarantee scope can still support a user-selected offline import. It cannot join automatic retrieval.

**Resolution order** for new Superagent turns is explicit Off or restrictive policy, saved agent choice, trusted user-approved project preference, then SpecMem. Existing plain sessions and CLI commands keep their present choices. Treat checked-in YAML as a suggestion for remote destinations. It cannot authorize network access or secrets. A provider outage never falls back to another writer. Offer Retry, Continue without memory or an explicit provider switch. Keep one primary writer and zero or more approved read-only sources. No silent mirroring, including to SpecMem when an external store is primary.

| Choice | Initial integration | Gate before automatic use |
|---|---|---|
| SpecMem local | New live read/write provider plus separately identified legacy pack reader | Incremental persistence, restart, revision and erase tests |
| Existing local JSON | Keep available and offer one-time import | Map path-derived project IDs to a confirmed repository. Preserve original file |
| Supermemory | Continue live where configured. Support user-supplied export and later authorized pagination | Enforce the same trusted container restriction on search and writes. Verify tag semantics and negative tests against another agent |
| Mem0 | Preserve current explicit use. Add separate agent/repo partition mapping | Verify installed SDK filters and ownership before reads and deletes |
| Cognee | Verify isolated dataset and session capabilities per SDK | Restrict unscoped CLI recall to explicit use outside automatic Superagent context |
| Hindsight, Graphiti, MeMoon and others | Add adapters behind the same feature checks. Start with Hindsight and a generic import format | Prove scoped reads, retention, failure handling and revocation. Assess hosted MeMoon separately from UHP harness support |
| Off | No managed memory read, capture, synthesis or indexing | Verify no outbound provider request and no reactivation on restart |

**Three paths for existing memories**

1. **Import a copy.** Accept versioned JSON Lines plus a manifest, selected Markdown and existing SpecMem exports. Preview record count, origin, unknown fields, rejected sensitive material, duplicates, scope and destination. Keep instructions as quoted observations unless a user separately adopts them. Rebuild embeddings locally when enabled. Store foreign ID, source namespace and revision for deduplication. Never guess that status-only exports contain records.
2. **Connect live.** Keep content in its current system. Explain what query leaves the Mac, permitted partitions and whether a model will receive excerpts. No persistent body cache by default. Revoke connection to stop reads, clear temporary material and withdraw derived results. External retention is governed by that provider.
3. **Switch primary.** Change future writes only. Offer an optional previewed transfer when both providers support it. Verify counts, identifiers, permission mapping and a sample of evidence before cutover. Keep previous storage detached and accessible for rollback. Migration failure leaves the original active. Unsupported features stay visibly unavailable.

**Portable format.** The manifest declares format version, exporter, origin namespace, export time, record counts, omitted types and whether this is a complete snapshot or delta. Each record carries a source ID and revision, kind, text, timestamps, source provenance, validity constraints, relation IDs and a requested scope. Remap all IDs to destination-owned IDs and clamp scope to the selected destination. Never import grants, executables, credentials or absolute paths. Dry-run unknown schema versions and refuse unsupported required fields. A repeated import is a no-op unless the source revision changes. Do not resurrect forgotten entries on ordinary re-import. Undo removes only unchanged records created by that batch and flags later edits.

**Correction and erasure.** See the [user controls and deletion sequence](specmem-search-and-forgetting.md). Corrections supersede prior content for active recall. Forget immediately blocks retrieval, clears body and derived projections, queues external deletion where supported and invalidates citations, summaries and pending jobs. Keep a minimal content-free suppression marker where permitted to prevent automatic re-ingestion. Explicitly distinguish forgetting a memory from deleting the source transcript, file, prior model delivery, backups and upstream data. Do not promise physical erasure until storage and backup policies support it.

## 6. SuperQode integration map

| Seam | Change |
|---|---|
| [Provider registry](../../src/superqode/memory/__init__.py), [config](../../src/superqode/memory/config.py) and [types](../../src/superqode/memory/types.py) | Add scoped capability negotiation, trusted selection and live provider. Keep legacy `specmem` commands compatible. Do not globally replace the current local default |
| [DesktopService.start](../../src/superqode/desktop_service/service.py) | Resolve agent from a trusted session binding after admission and checkout selection. Preserve the original prompt, job ID and deduplication semantics. Issue a short-lived, job-bound memory handle. Keep network calls outside the service lock |
| [Conversation handoff](../../src/superqode/desktop_service/conversations.py), [worker](../../src/superqode/desktop_service/worker.py), [connection worker](../../src/superqode/desktop_service/connection_worker.py) and [ACP](../../src/superqode/desktop_service/acp_worker.py) | Assemble one ephemeral context envelope beside handoff at the final eligible send. Existing handoff returns early when history is empty. A first turn still needs recall. Preserve slash command parsing, skip structured review routes without a supported channel and avoid duplicate injection on resume. Never write the envelope into stored user text |
| [Remote worker](../../src/superqode/desktop_service/remote_worker.py) and [device access](../../src/superqode/desktop_service/remote_access.py) | Treat remote execution destinations separately from paired clients. Check grants again at send. Unknown remote destinations receive no memory by default. Filter cached summaries and event streams as well as search results |
| [Job persistence](../../src/superqode/desktop_service/service.py) | In the parent, capture sanitized event references and enqueue terminal work transactionally with final status or reconcile by scanning committed job IDs. Wait for relevant test and diff evidence. One attempt per stable event key with safe retries. Do not use notification delivery as a commit signal |
| [Auto memory](../../src/superqode/agent/auto_memory.py) and [agent loop](../../src/superqode/agent/loop.py) | Preserve standalone opt-in behavior. When the desktop owns capture, suppress a second local writer. Never infer command success from assistant prose |
| [Mac sidebar](../../apps/macos/Sources/SuperQode/ThreadSidebar.swift), [iPhone chat](../../apps/ios/SuperQode/JobScreen.swift), [Watch bridge](../../apps/ios/SuperQode/WatchBridge.swift) | Resolve inspector actions through scoped Mac endpoints. Keep IDs stable across model switches. Do not include memory bodies in watch snapshots |

**Provider delivery rules.** Prefer an explicit structured context channel. Otherwise include escaped, clearly labeled quoted evidence only where compatible. Keep the user’s request separate. Avoid clobbering native instructions or sending tool output as privileged content. Verify the actual destination of subscription CLIs, external agents and remote models. If unable to enforce a local-only route, withhold context. A CLI’s own memory may still operate independently. Show the distinction and disclose uncertain retention before activating an external connection.

**Isolation test matrix.** Use two agents in the same repository, an unrelated clone, linked worktrees on differing commits, two phones with unequal grants, a restricted session and a malicious imported instruction. Check titles, counts, snippets, full records, history, exports, edits, CLI handoffs, notifications and errors. Test revocation during a query and while consolidation is queued. A consumer must not infer an excluded record exists via an error or result count.

### Integration decisions

Resolve memory once per job. Pass the same provider, agent identity, checkout and access scope to the worker, reminders and Codex host tools, including `memory_search`. Run provider I/O outside `DesktopService.lock`. Keep disconnected sessions usable without memory. Make the chosen provider and native CLI memory settings independently visible. Never change vendor settings when enabling SpecMem.

Offer idle summarization through the bundled SuperQodeAppleModel helper when available and enabled. Use deterministic extraction on other machines or if the helper fails. Summaries remain proposals linked to evidence. Never fall back to a network model for idle work.

## 7. Implementation sequence and release gates

1. **SpecMem standalone durability.** Remove the LanceDB dependency, adapter and direct client construction. Test the replacement in a disposable workspace. Insert A then B, close and reopen, confirm both. Replay B, revise A, reject a mismatched vector batch without mutation, interrupt rebuild, retry and erase. Separate explicit rebuild and incremental write. Smoke-test the minimal core offline without LanceDB, sentence-transformers or SuperQode installed.
2. **Live vertical slice.** In SuperQode bind one Git agent to the released local core. Save an explicit decision, capture an observed test, restart, recall with citations through a different CLI and correct or forget it. Keep old sessions unchanged. Run a clean packaged Mac without developer dependencies. Gate on no hidden model calls, no repo writes and no loss after restart.
3. **Freshness and learning.** Add dependency validation, failure history, checkpoint recovery and background consolidation. Verify dirty checkout, changed schema, unrelated commit, revert, rename, competing branches, deleted source and repeated events. A stale lesson must never be presented as a current fact.
4. **Provider freedom and devices.** Add scoped live connectors, import previews, rollback and remote inspector actions. Verify disabling memory, revoking a device, moving a repo, switching all three CLI pairs both ways, native memory already on, provider timeouts and no double writing. Keep unverified connectors available only through existing explicit paths.
5. **Shared learning.** Allow narrowly approved answers and promotion to repo or Agent Space memory. Recheck source access at every hop, propagate revocations and prevent transitive sharing. Add optional semantic indexing and skill proposals only behind independent evaluation.

**First demo that counts.** Have Atlas save a real, verified workaround with Codex. Quit the app. Reopen with Grok and recover the exact check. Switch to an incompatible release branch and see the workaround withheld. Ask Antigravity why the advice changed. Inspect the source on iPhone, forget it and verify that a fresh task no longer receives it. Repeat with memory off. That sequence tests continuity, restraint and user control in one workflow.
