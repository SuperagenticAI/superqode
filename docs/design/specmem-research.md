# SpecMem research • What helps a coding agent finish the next task?

Research snapshot, 20 December 2026 · [Integration design and release gates](specmem-superagents.md)

**Decision.** Make SpecMem the default local memory for new Superagents. Keep it independently installable. Build around a question a developer can verify - *does the lesson from the last fix still apply to this checkout?* Launch against that standard. No independent ranking, performance measurements or product trials are claimed here.

This review compares public documentation, source, vendor experiments and research papers with the two local repositories. It covers direct competitors, built-in memory, reusable engines, and adjacent code and workflow tools. Proprietary internals, private deployments and every new fork cannot be exhaustively verified. Entries below distinguish documented behavior from proposed design. There is no honest universal score combining these systems.

## 1. MeMoon claim audit

[HarnessRouter’s leaderboard](https://harnessrouter.ai/memory) reports the following. All six numbers are vendor reports. The four BEAM rows are sizes of the same benchmark.

| Evaluation | Reported score | What the task tests |
|---|---:|---|
| [LongMemEval-S](https://arxiv.org/abs/2410.10813) | 97.4 | Memory over 500 chat questions including updates, time and abstention |
| [LoCoMo](https://arxiv.org/abs/2402.17753) | 96.66 | Long conversational histories. HarnessRouter reports 1,540 questions |
| [BEAM](https://arxiv.org/abs/2510.27246) 100K / 500K / 1M / 10M | 84.28 / 80.99 / 82.17 / 74.96 | Reasoning over long generated conversations at four context scales |

**Is it number one?** Its table puts MeMoon first among the published figures HarnessRouter selected. The table itself says competitors used different setups. The 0.4-point gap to the next LongMemEval figure is equivalent to two questions on a single 500-item pass. That arithmetic does not establish statistical separation. The paired outcomes, model settings, budgets and grading are needed. None of these tasks requires shipping a valid patch against a changing repository. I found no basis for declaring a coding leader here.

**What the team actually did.** Its [technical retrospective](https://harnessrouter.ai/blog/memoon-under-the-hood) describes over 135 experimental steps, development and held-out questions, fresh controls, predefined acceptance criteria, two final runs and counting persistent call failures as misses. These are useful practices. Repeated development against public tasks and a described full-set replication still warrant a fresh, untouched test set. The team reports its largest gain came from changing answer formatting to help the judge. Summary usefulness also changed with the answering model. Measure writer, retriever, context assembly and solver independently. I could read the indexed retrospective and leaderboard but could not verify the linked run-level detail pages or independently reproduce per-question results.

| HarnessRouter design | What SpecMem should adopt | Where coding changes the design |
|---|---|---|
| Recall before answering, capture after a turn, independent of harness | Shared lifecycle and clear ownership | Observe verified tool outcomes, code edits and test failures during a run. Some CLIs expose only final text |
| Typed facts, episodes, procedures, evidence and relationships | Separate evidence from derived guidance | Connect requirements, paths, symbols, dependencies, failures, fixes and checks |
| Distinct validity and recording times, contradictions and supersession | Preserve corrections and support historical queries | Two branches can both be correct today. Validity also depends on ancestry, content and environment |
| ContextualGraph and Gremlin++ combine search and traversals | Query exact identifiers and neighboring evidence together | Start with typed relations and bounded joins. No custom query language in the minimum install |
| Extensible schema and membership per memory | Explicit scopes and provider capabilities | A phone pairing, CLI switch or repo dependency cannot grant another agent’s private memory |
| History remains available when a fact is hidden | Separate historical inspection from active recall | Add true user-requested deletion of managed copies and derived indexes, with external retention disclosed |

The [self-hosted engine guide](https://github.com/HarnessRouter/harnessrouter/blob/main/docs/memories-engines.md) is especially important. It routes personal facts to Mem0, changing relationships to Graphiti, work improvement including coding to Hindsight, and editable documents to ReMe. Hosted MeMoon is distinct. Running Community Edition with Hindsight would test Hindsight through that integration. It would not reproduce the MeMoon result. Test both separately when accessible. Consider a Harness Memories adapter after checking capabilities and protocol conformance. SuperQode’s existing UHP connection alone proves no memory interoperability.

## 2. Coding evidence that changes the design

These are findings reported by the authors, with different models and task populations. Treat preprints as design leads, not replicated product guarantees.

| Source | Finding and limitation | Integration decision |
|---|---|---|
| [VibeMemBench](https://arxiv.org/abs/2609.23570) | 111 targets from 90 repos with 3,634 prior trajectories. Targets were selected for helpful history under a reference setup. Even there, 11 of 12 solver/system pairs failed to beat matched memory-off | Keep an off baseline and a manually selected evidence condition. Detect when the right lesson exists but never reaches the solver |
| [MemDev-Bench](https://arxiv.org/abs/2610.27524) | 555 base tasks, 4,869 historical tasks. Memory can improve localization and editing yet cause failures when agents reuse even related history uncritically | Measure regressions on previously solved tasks. Require revalidation and return an empty result when appropriate |
| [SWE-ContextBench](https://arxiv.org/abs/2602.08316) | Related tasks from 51 repos in nine languages test accurate reuse | Store the process that found a fix, its preconditions and the smallest decisive check |
| [MemTrace](https://arxiv.org/abs/2610.04838) | Reconstructs state from compact anchors to evidence after repository changes | Check symbol, file and test dependencies before restoring prior state. Compare directly with this close research precedent |
| [REM](https://arxiv.org/abs/2610.27377) | Separates phase-level experience from implementation details delivered when struggling | Offer deeper evidence once on repeated failures or explicit request. Gate on actual events exposed by the CLI |
| [CoReMem](https://arxiv.org/abs/2611.17316) | Studies the future value of repository locations and executable checks including actor training and cost | Log the cost of writing and reading. Do not attribute training gains to a drop-in store |
| [SWE-Bench-CL](https://arxiv.org/abs/2507.00014) | Chronological task streams and transfer metrics | Test retention after changes, reversions and conflicting branches, with future evidence excluded |
| [Agent Memory Bench](https://github.com/GiulioDER/agent-memory-bench) | Execution grading with contradictory, missing, superseded and adjacent history. Public run reports no significant winner, a small grid and pre-ingested history | Use its negative controls. Also measure online writing, consolidation and removal, which that run omits |
| [MemSkill](https://arxiv.org/abs/2602.02474) | Explores updating the skills used to manage memory | Version extraction policies. Replay candidates offline before changing what is captured |

**Why these findings can coexist.** Having useful history, finding it and using it correctly are different problems. A system can locate the right incident but suggest a command from the wrong release. A model can also waste time reading correct background it already knew. The target is more passing tasks at comparable cost, with a low rate of damage to previously passing tasks.

## 3. Competitive landscape

The last column is a SpecMem design response. A missing capability in this table means it was outside the comparison or unverified. Links point to primary project material wherever possible.

### Coding products and local developer tools

| System | Publicly visible approach | SpecMem response |
|---|---|---|
| [Supermemory for coding agents](https://supermemory.ai/coding-agents/) | Carries decisions and debugging history across tools and offers codebase indexing | Strong direct hosted comparator. Keep it selectable and distinguish learned lessons from checked-in instructions |
| [Codex](https://github.com/openai/codex/blob/main/codex-rs/memories/README.md) | Staged processing of prior runs, selected summaries and memory citations | Deduplicate native summaries. Keep evidence IDs and show what crossed a CLI boundary |
| [Claude Code](https://code.claude.com/docs/en/how-claude-code-works) | Bounded startup memory file and additional topic files | Import selected topics with origin. Avoid another giant startup prompt |
| [Cursor](https://cursor.com/changelog/page/16) | User review of automatically proposed memories | Show uncertain decisions as suggestions. Require review before widening scope |
| [Devin / Cascade](https://docs.devin.ai/desktop/cascade) | Memories participate in ongoing planning alongside workflows in the documented legacy surface | Keep task state, reusable workflows and durable decisions separate |
| [Kiro steering](https://kiro.dev/docs/steering/) | File-match and manual inclusion rules | Preserve applicability conditions when importing specs and rules |
| [Grok Build](https://x.ai/build) and [Antigravity](https://antigravity.google/docs/artifacts/) | Project instructions and skills in Grok, structured outputs in Antigravity | Use supported artifacts, instructions and session events. No assumption of equivalent native memory APIs |
| [Claude-Mem](https://github.com/thedotmack/claude-mem/blob/main/docs/public/usage/search-tools.mdx) | Compact search hits, nearby timeline and full detail | Give agents cheap pointers first and charge detail against the same budget |
| [Engram](https://github.com/Gentleman-Programming/engram) | Local SQLite and FTS5, CLI and MCP | Match low installation friction. Make exact search useful offline |
| [OMEGA](https://github.com/omega-memory/omega-memory) | Local coding memory and multi-agent coordination | Compare contention, ownership and shared decisions with two live agents |
| [Serena](https://github.com/oraios/serena/blob/main/docs/02-usage/040_workflow.md) | Project-oriented tools and memories | Connect remembered intent to current symbol locations |
| [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) | Persistent graph across code, docs and infrastructure with test selection | Evaluate impact coverage against SpecMem’s requirement-to-test links |
| [Context Mode](https://github.com/mksglu/context-mode/blob/main/README.md) | Project-local session continuity and indexed context | Retain pointers to large outputs and scoped excerpts instead of replaying logs |
| [Basic Memory](https://github.com/basicmachines-co/basic-memory) | Linked, editable Markdown with local export | Offer a readable export and a lossless machine format |
| [MemPalace](https://github.com/MemPalace/mempalace) | Navigable organization of retained conversation history | Test recovery of exact past evidence without automatically archiving all chats |
| [NeuroMCP](https://github.com/AdelElo13/neuromcp) | Hybrid search, consolidation and governance | Publish separate retrieval and execution results with denominators |

### Reusable memory engines and infrastructure

| System | Relevant approach | SpecMem response |
|---|---|---|
| [Hindsight](https://hindsight.vectorize.io/guides/2026/05/04/guide-crewai-memory-with-hindsight) | Memory banks and separate retain, recall and reflect operations | First new alternate provider to investigate. Scope banks per principal and repo |
| [Zep / Graphiti](https://help.getzep.com/v2/graphiti/getting-started/overview) | Temporal graph of related facts | Preserve conflicting branch histories and distinguish what was known at the time |
| [Mem0](https://docs.mem0.ai/platform/quickstart) | Fact operations and metadata filters | Preserve existing integration, verify server-side isolation and deletion |
| [Cognee](https://docs.cognee.ai/cognee-cloud/overview) | Connected data transformed into a reusable graph | Keep as optional knowledge source and verify dataset scope before automatic reads |
| [ReMe](https://github.com/HarnessRouter/harnessrouter/blob/main/docs/memories-engines.md) | Linked Markdown in the HarnessRouter integration | Support previewable imports without executing embedded instructions |
| [Letta](https://docs.letta.com/configuration/memory) | Git-backed memory files and background review | Give people diffs and rollback. Do not commit private memory to the source repo |
| [Mastra](https://mastra.ai/docs/memory/observational-memory) | Observation and reflection compress long conversations | Separate quick evidence capture and optional expensive synthesis |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/persistence) | Thread checkpoints and cross-thread stores | Separate resumable sessions from long-lived lessons |
| [OpenViking](https://github.com/volcengine/OpenViking/blob/main/docs/en/concepts/03-context-layers.md) | Tiered context detail | Return a short index, then a concise lesson, then original evidence |
| [EverOS](https://github.com/EverMind-AI/EverOS/blob/main/docs/how-memory-works.md) | Event boundaries and memory pipelines | Split incidents on changes in goal, failing check or checkout |
| [MemOS](https://github.com/MemTensor/MemOS/blob/main/docs/en/open_source/home/architecture.md) | Scheduling across memory types | Keep indexing and consolidation off the interactive path |
| [Memvid](https://github.com/memvid) | Portable file-oriented memory | Make exports portable without carrying credentials or embeddings |
| [MCP reference memory](https://github.com/modelcontextprotocol/servers/blob/main/src/memory/README.md) | Simple entities, relationships and observations | Provide a small tool surface and enforce permissions outside tool inputs |
| [AWS AgentCore](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/memory-strategies.html) and [Google Memory Bank](https://docs.cloud.google.com/gemini/platform/scale/memory-bank) | Managed strategies and generated long-term memories | Expose capabilities and data destinations. No managed service required for local use |

**Comparison priority.** First compare built-in CLI memory alone, files alone, current SuperQode local memory, current SpecMem packs, Engram, Claude-Mem, Supermemory, Hindsight, MeMoon if available and the proposed SpecMem. Next add the existing Mem0 and Cognee adapters, temporal graph engines and code-indexing comparators. A source index, a memory engine and an entire hosted agent need separate comparisons whenever the solver cannot be held constant.

## 4. Later evaluation, designed now

1. Freeze an unseen chronological test set by repository and time. Exclude future commits, target PRs, future issue comments, hidden checks and derived summaries from every index. Lock configuration before opening final results. Record model, CLI build, native memory settings, permissions, token and time budgets.
2. Run matched tasks from identical initial worktrees. Compare no memory, native defaults, repository instructions, cost-matched unrelated context, expert-selected evidence and each system. Separate fixed-history retrieval from online learning. Run both identical-reader and native-product tracks. Label closed systems with uncontrolled differences.
3. Include recurring failures, renamed symbols, branch forks, reverts, changed dependency versions, a wrong prior fix, cross-CLI handoff, a secret in tool output, revoked sharing and forgotten memories. Include tasks with no useful history.
4. Primary endpoint is hidden executable checks passed per task. Publish wins, regressions, unchanged successes and unchanged failures. Report paired uncertainty grouped by repository, repeated seeds, latency percentiles, calls, tokens, full write/read costs, disk and peak RAM. Score stale guidance, unsupported claims, useful abstention, evidence correctness and unauthorized disclosure separately. An access violation blocks release regardless of averages.
5. Ablate exact search, semantic search, graph neighbors, freshness checks, failure-triggered recall and synthesis independently. Track where a useful record was lost. Publish scripts, safe fixtures, run manifests, raw outcomes, failures and conflicts of interest. A general chat leaderboard can supplement this evidence.

No benchmark was run. The next deliverable is a verified local integration that can produce these traces without collecting private project content.
