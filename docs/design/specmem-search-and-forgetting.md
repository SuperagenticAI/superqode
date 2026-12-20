# SpecMem • Local search, hardware and forgetting

Architecture decision for the [Superagents integration](specmem-superagents.md) · 20 December 2026

**Decision.** Remove LanceDB entirely from the proposed SpecMem distribution. Use SQLite for durable facts, revisions, links and deletion state. Use FTS5 for text in memories. Search current source with identifier indexes and file tools. Add optional local semantic search only where it earns its cost. Keep the service independent, usable offline on Mac and Linux without a vector database, model download or cloud key.

The prior design did not compare turbopuffer or validate hardware acceleration. This revision adds alternatives and a Mac functionality check. It makes no claim of measured speed, energy efficiency or superiority.

## 1. What should answer a search?

| Developer asks | First source | What the response should contain |
|---|---|---|
| Where is parseHTTPResponse defined? | Exact case-preserving symbol index, language server if available, then live files | Current definition and callers, with path and line verified against working tree |
| Where did we use retry_after or v2? | Exact token and path lookup, then bounded literal search | Occurrences including uncommitted changes. Short names work without trigrams |
| Why did we change timeout handling? | Full-text search of decisions, failures, tests and evidence, plus optional similarity | Cited reason, branch, date, affected code and current applicability |
| Has a similar failure happened under another name? | Normalized failure signature, linked symbol history and optional vector retrieval | Prior fix and smallest relevant check, with uncertain matches labeled |
| What did we decide before the migration? | Explicit historical query over permitted revisions | What was true then, with supersession clearly marked. Never include forgotten content |

**Indexing policy.** Keep canonical identifiers intact and generate search aliases for camel case, snake case, acronyms and path parts. Preserve exact qualified names to distinguish similarly named symbols. Resolve the current checkout before ranking. Use a compact dirty-file overlay while a background index catches up. Avoid ingesting full repositories into learned memory. Edits, observations and source code have different lifetimes.

**Query policy.** Filter by authorized workspace, repo, agent, record state, source grants and destination before collecting candidates. Check again before rendering or sending. Keep an exact match tier for explicit symbols. For mixed questions merge the remaining lexical, semantic and relation lists with reciprocal rank fusion, then check dependencies and deduplicate. A stale statement cannot become current by winning several lists. Return an empty result rather than fill a quota. Never let a shared search index expose cross-agent snippets, counts or suggestions.

## 2. Why SQLite and what competes with it

[SQLite core is public domain](https://www.sqlite.org/copyright.html). [FTS5](https://www.sqlite.org/fts5.html) offers BM25 ranking, phrase and prefix search and an optional trigram tokenizer. A transaction can update the authoritative record, links, text index and pending work together. This reduces failure cases during correction, offline use and forgetting. The local scale, install size and operational simplicity motivate this choice. There is no evidence here that it is the fastest engine on Apple Silicon.

| Option | Strength | Decision and reason to reconsider |
|---|---|---|
| SQLite B-trees and FTS5 | Durable records and text search in a process already shipping Python | Default for memory. Benchmark write contention, index growth, Unicode and tail latency before scaling |
| [ripgrep](https://github.com/BurntSushi/ripgrep) | Live regex and literal search, respects ignore files | Reuse where present, with a bounded native file-scan fallback. Enforce exclusions independently |
| [Zoekt](https://github.com/sourcegraph/zoekt) | Trigram index for repeated code searches | Candidate for large, frequently searched monorepos. Requires index maintenance and a live-change overlay |
| [Tantivy](https://github.com/quickwit-oss/tantivy/blob/main/ARCHITECTURE.md) | Rust full-text engine with BM25 and specialized indexing | Evaluate when a dedicated text index beats tuned FTS5 enough to justify a new package, index lifecycle and deletion path |
| Exact vector scan | Simple baseline over a filtered contiguous matrix, easy to check for correctness | First semantic implementation. Cost rises linearly with allowed vectors and dimensions |
| [sqlite-vec](https://github.com/asg017/sqlite-vec) | Small portable C extension colocated with records | Candidate only. Upstream warns of pre-1.0 changes. Requires signed app packaging and extension review. Do not enable arbitrary extension loading |
| [USearch](https://github.com/unum-cloud/usearch), [hnswlib](https://github.com/nmslib/hnswlib), [Faiss](https://github.com/facebookresearch/faiss) | Alternative native vector indexes and exact or approximate retrieval options | Compare against exact recall on filtered data when scan cost becomes material. Require deletion, compaction, update and rebuild tests per implementation |
| [Qdrant](https://github.com/qdrant/qdrant) | Dedicated filtered vector service | Existing SpecMem option for users managing infrastructure. Keep optional and outside the base runtime |
| [turbopuffer](https://turbopuffer.com/docs/architecture) | Remote search using object storage, namespaces and cache locality | Candidate for an explicitly connected organization-scale index. A remote dependency would break offline first use |

**What to borrow from turbopuffer.** Its [hybrid search guide](https://turbopuffer.com/docs/hybrid) combines BM25 and vector results. The [Cursor case study](https://marketplace.turbopuffer.com/customers/cursor) describes per-user and codebase separation at large scale. Apply the same ideas locally with independent authorized partitions, compact projections, batched updates, a bounded cache for active repos and recomputable indexes for cold ones. A local SSD and OS page cache serve a different workload from distributed object storage. Do not build a distributed service for a single Mac.

For a future hosted adapter, request explicit consent for the exact fields leaving the machine, including embeddings and query text. Keep credentials and permission decisions local. Prefer opaque IDs with local hydration. Require partition-scoped queries and deletes, durable retries, and confirmation after revocation. [Deleting a namespace](https://turbopuffer.com/docs/delete-namespace) is a whole-partition operation, inappropriate for a single memory in a shared collection. No hosted adapter is required at launch.

## 3. Apple Silicon first, portable by construction

| Stage | macOS | Linux |
|---|---|---|
| Core | Ship a verified SQLite build in the app runtime. Keep calls off the SwiftUI main actor | Test Python distributions on arm64 and x86-64. Feature-probe SQLite, FTS5 and deletion behavior at startup |
| Changed files | Coalesce [FSEvents](https://developer.apple.com/library/archive/documentation/Darwin/Conceptual/FSEvents_ProgGuide/TechnologyOverview/TechnologyOverview.html) and check Git state after wake and checkout | Use [inotify](https://www.man7.org/linux/man-pages/man7/inotify.7.html) where available. Reconcile after queue overflow. For both platforms support an on-demand Git diff fallback |
| Optional embeddings | Use a signed local helper with [Core ML](https://developer.apple.com/documentation/coreml/mlcomputeunits) for a compatible model. Let the OS select CPU, GPU or Neural Engine | Use the same tokenizer, pooling, normalization and model revision with an optional [ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/) CPU backend |
| Optional similarity | Use batched [Accelerate](https://developer.apple.com/documentation/accelerate) CPU matrix products on contiguous normalized vectors. Compare with GPU only for batches that amortize dispatch | Use the available optimized CPU math backend. Avoid requiring CUDA or a GPU |
| Resource limits | Drop idle model and vector caches under pressure. Pause bulk embeddings under [Low Power Mode](https://developer.apple.com/documentation/xcode/responding-to-power-notifications) or serious thermal pressure | Respect host CPU and memory limits. Use bounded background workers and yield to builds and inference |

**Practical sizing.** At 384 dimensions, 10,000 float32 vectors use about 14.6 MiB before metadata or model weights. At 100,000 they use about 146.5 MiB. Float16 halves that payload. Compare ranking quality before choosing reduced precision. Avoid Python objects per vector, repeated copies across process boundaries and keeping every repo resident. An 8 GB Mac running a local coding model must retain usable exact search even if embeddings are suspended.

**Operational rules.** Save the record and text index together. Index semantic projections asynchronously by record revision and model fingerprint. Reject late writes after a forget or permissions change. A model mismatch disables similarity until the correct index is ready. Verify equivalent rankings on a small reference set across platforms. A model file and tokenizer require their own redistribution review. No silent downloads.

**Functional check on this machine.** On arm64 macOS 27.0, SuperQode development Python with SQLite 3.49.1 indexed the single synthetic line `parseHTTPResponse retry_after v2` in two disposable FTS5 tables. Quoted MATCH gave these results.

| Term | unicode61 | trigram |
|---|---|---|
| HTTP | Miss | Hit |
| retry | Hit | Hit |
| v2 | Hit | Miss |
| retry_after | Hit | Hit |

The default tokenizer splits punctuation, so its final hit alone does not prove literal underscore equality. Trigrams omit short MATCH terms. Both tables accepted FTS5 secure deletion. After deleting the row, checkpointing and reopening, neither returned a hit for retry. This checks logical behavior only. It does not verify physical erasure, signed app support, Linux parity or performance.

**SQLite release gate.** Start with a single serialized writer and short transactions on a local filesystem. Default to rollback journaling until verified concurrency requires WAL. SQLite documents a [WAL-reset issue and fixed releases](https://sqlite.org/wal.html) affecting concurrent writes or checkpoints on multiple connections. Require a fixed build such as 3.51.3 or later, or a verified backport, before using concurrent WAL. The development runtime version alone does not establish that fix.

Gate sensitive persistent FTS5 indexes separately on SQLite 3.54.0 or a verified secure-delete backport. Until then use a rebuildable in-memory index or bounded exact lookup. Revoke recall and delete transactionally. Schedule compaction outside the foreground Forget action. Never promise erasure of backups, exports or vendor memory.

## 4. Forgetting must be a visible product feature

Make the controls available from a message, a memory detail and the Superagent header. Keep permanent actions out of a generic archive menu.

| Action | Expected result |
|---|---|
| **Correct** | Supersede a wrong statement. Keep prior context available only in history |
| **Stop using** | Reversibly exclude from automatic recall and suggestions. Show under Hidden |
| **Forget this** | Permanently remove the selected managed memory and invalidate its derivatives. Preview shared copies and retained sources |
| **Forget this session’s memories** | Remove records derived from the session, recompute mixed summaries from permitted sources and exclude the session from future extraction. Offer transcript deletion separately |
| **Never learn from this** | Store an exclusion for a session, path pattern or repo. Offer a separate action to clear prior material |
| **Private task** | Disable managed recall and capture for this task. Explain separately what the CLI itself saves |
| **Clear agent memory** | Preview counts for private and shared data. Clear owned memory and detach shared sources. An agent cannot delete another owner’s records |
| **Memory off** | Stop reads, writes, tools, indexing and queued learning for the agent. Retain existing data until the user chooses deletion |

**Example confirmation**

> Forget “Checkout retries use seconds”?
>
> Atlas will stop using it immediately. We’ll delete the saved memory and refresh two summaries. The original chat and repository files will stay.
>
> ☑ Exclude this source from future learning
>
> **Forget**     Cancel

For external copies, show the provider and what deletion can be verified. If an older chat on a third-party CLI already contains the information, offer **Continue in a fresh session** without that history. Do not inject the old conversation through handoff, resume summaries, automated context attachments or cached tool results. A model can independently rediscover a fact from current source. Do not promise that no future response can mention it.

### Deletion sequence

1. Authorize the action and check the expected revision. Resolve all permitted derivatives through provenance. Abort a stale request rather than deleting an unseen correction.
2. In one transaction advance the memory generation, block retrieval, remove body and FTS entries, invalidate dependent records and queue cleanup using opaque IDs. Maintain only the minimal suppression metadata needed to prevent replay. Do not put the forgotten text into logs, receipts or retry payloads.
3. Invalidate in-flight results before delivery. Evict application caches, vector rows, old index generations, summaries, snippets and pending exports. Rebuild shared summaries from surviving sources. If an index supports only logical deletion, compact or rebuild it before marking cleanup complete.
4. Enable both [FTS5 secure-delete](https://www.sqlite.org/fts5.html#the_secure_delete_configuration_option) and [SQLite secure_delete](https://www.sqlite.org/pragma.html#pragma_secure_delete) on supported builds. FTS5 requires SQLite 3.42 or newer for this option. On unsupported builds keep private text out of persistent FTS and use a bounded fallback. With WAL, retry busy checkpoints after readers exit. Track the difference between blocked recall and completed file cleanup.
5. Send invalidations to paired devices and deletion requests to capable upstream stores. Retry after reconnect. Report **Removed locally**, **Device offline**, **Provider deletion pending**, **Deletion unavailable** or **Confirmed** accurately. Reconcile a restored backup against deletion state before allowing recall, or quarantine the restore when that state is unavailable.
6. Explain limits. Previously exported files, user-managed backups, filesystem snapshots, third-party retention and already delivered model input are outside direct control. Never claim forensic SSD erasure. For high-sensitivity material, prefer avoiding persistence in the first place.

**Retention.** Save decisions and verified lessons until corrected or forgotten. Keep transient evidence references only as long as useful. Offer automatic expiry for task notes, with choices such as 7, 30 or 90 days. Expiration uses the same deletion workflow. Pinning never overrides a deletion request or revocation.

## 5. Removing LanceDB from the project

The upstream [repository license](https://github.com/lancedb/lancedb/blob/main/LICENSE) is Apache-2.0. The zero-dependency decision follows the project owner’s preference for independence. No conclusion about proprietary restrictions is required.

1. Replace the direct construction in `specmem/client/client.py` and its local-extras gate. Make `MemoryBank` support text-only operation without invoking an embedding provider. Preserve the old public client where possible.
2. Remove the adapter, exports, lazy loader, registry branch, default settings and hints from `specmem/vectordb`, `specmem/core/config.py` and CLI paths. Remove the dependency from all extras and regenerate the lock. Check for transitive packages including lance-namespace and lance-namespace-urllib3-client. Remove PyArrow only if no other feature requires it.
3. Update example configs, installation docs, templates, tests, demo fixtures and CI. Check source, resolved dependencies, built wheel, optional extras and packaged Mac inventory. A clean offline install must initialize, ingest, recall, correct and forget without any Lance component.
4. Preserve old workspaces untouched. Offer rebuild from original specs or a previously exported neutral file. Surface records that exist only in legacy data and cannot be recovered from source. Never auto-delete, silently convert or claim a complete migration without reconciliation. Do not ship a legacy reader that reintroduces the dependency.

### Later evaluation

Compare Mac arm64 under battery and power, including a memory-constrained device running a coding model, with Linux arm64 and x86-64. Measure cold start, warm p50/p95, time to first useful result, index lag, CPU time, peak resident memory, energy, storage growth and passing coding tasks. Compare exact-only, FTS5 plus aliases, trigram subsets, live scan, specialized code indexes and optional semantic retrieval under identical permissions. Test deletions during streaming, failed checkpoints, crashes, stale imports, restored backups and offline device reconnection. Treat any post-forget managed recall as a release blocker.
