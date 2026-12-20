# SuperQode Quorum for Superagents

**Final implementation plan after Codex and Antigravity review · Conditional go**

Start Q0. Ship Q1 only after B1–B5 pass and one real subscription-backed pair is demonstrated. Q1 performs a manual review on Mac. Automatic edits start in Q2 under separate authorization. This document supersedes the earlier review briefs and simulator where they differ. It describes planned behavior, not implemented features.

Reviewed against the SuperQode working tree at 5b0f1d32 and SuperGauge at c9778d4. Existing sessions, non-Quorum Factory workflows, memory providers and release requirements remain intact.

## The first experience

A developer finishes a change with Antigravity, selects **Quorum → Review latest change** beside Memory, and chooses Codex. The Mac shows the exact scope, intended vendor and any excluded or unreviewable content before disclosure. Remember preferences per Superagent only on explicit opt-in. No new thread, permanent reviewer, Factory setup or SuperQode login is required.

One compact card appears in the existing conversation. Show the reviewer, candidate, review verdict, coverage, verification and next action separately. For example:

> **Changes requested · Codex**  
> A correction from 30 to 60 can leave both values active during consolidation.  
> All 12 changed files reviewed · 1 required check failed  
> **Inspect evidence** · Review again

Offer Cancel during execution. If the candidate changes, mark the old result Stale. If evidence is unavailable, say what is missing. A positive reviewer opinion can be displayed alongside “Verification pending” but cannot produce a green overall result. The first release never writes code, starts repairs, commits, publishes or creates a Factory. It does not display a fabricated agreement percentage for one reviewer.

## Ownership and execution

| Owner | Responsibility |
| --- | --- |
| Superagent | Git repository, conversation, authorized writer and user preferences |
| Quorum | Independent reviews, typed findings, receipts and deterministic workflow recommendations |
| Software Factory | Existing dependencies, single writer, bounded revisions, protected checks, human inbox and delivery |
| SuperQode verification runners | Execute checks on the exact candidate and collect evidence |
| SuperGauge | Record format, profiles, conformance and release rules |
| SpecMem | Later, optional verified lessons with provenance, correction, freshness and forgetting |

Solo remains the default. Pair has one builder and one distinct reviewer. Panel adds a second independent reviewer. The builder never votes. Use one engine from the standalone CLI, desktop service and Factory. Keep human team assignments distinct from model reviewers. Keep normal subscription sign-in inside each vendor CLI. No SuperQode auth proxy, credential copying, API fallback or separate decision service.

## Q0 · Freeze the contract and close five blockers

### B1 · Invalid reviews cannot advance

Validate the requested panel, unique canonical identities, roles, supported policy and required ballot fields before scoring. Reject empty panels, duplicates, self-review, unknown labels, malformed or contradictory ballots, missing seats and nonzero exits even with valid-looking stdout. Keep execution failures distinct from valid disagreement. Never convert failures into a soft request for changes. Preserve every real objection even when another seat fails.

Every automated path, including CLI exit status and Factory, must use the same strict decision. No policy, including majority, can override a blocker, REJECT or explicit REQUEST_CHANGES. Optional suggestions belong on APPROVE. Update the old low-severity REQUEST_CHANGES expectation and document this compatibility change. Existing terminal entry points stay available.

**Exit tests** — All timeouts, malformed JSON, invalid severity, duplicate aliases, missing reviewer, nonzero exit with valid JSON, two approvals plus a high blocker, and an explicit change request without high severity must all prevent advancement. Include clean approval, approval with advisory notes and an empty panel as controls.

### B2 · Prove subscription routing and isolation

Reuse providers/subscription_env.py and its child environment cleanup, retaining protection across vendors. Strip unrelated credentials as well. Require affirmative evidence of the selected account and route before sending repository content. A binary on PATH, a cleaned environment or a plan label alone does not prove billing. Show Unverified and disable that seat if the route cannot be established. No silent substitutions.

Target Antigravity builder and Codex reviewer first. Qualify the reverse direction separately, then Grok. Treat vendor read-only or planning switches as additional controls. Check support against installed versions. Run each reviewer in an isolated read-only snapshot with separate scratch output, no shared Git metadata, writable original checkout, release credentials, sibling projects, private memories or protected test access. Prevent inherited tools and prior sessions from bypassing these restrictions. Reject unexpected writes or missing isolation. Use workspace delta checks as detection in addition to enforced boundaries.

**Exit tests** — Stub processes receive no diversion variables, including CODEX_API_KEY, OPENAI_BASE_URL and GROK_CODE_XAI_API_KEY. An unverified route gets no code. Attempts to modify a snapshot or original file cannot change the user's tree. Before launch, document one end-to-end pair on a disposable repo using verified subscription routes, approved test accounts and an isolated reviewer. No current pairing is presumed qualified.

### B3 · Freeze the right change and persist evidence outside the repo

For manual review acquire a short project lease. For completion-triggered capture later, freeze before releasing the existing writer lease. Materialize a consistent snapshot outside the service lock, verify it against the source before releasing the lease, and never hold the lease through vendor calls. The lease cannot prevent external edits. Detect races during capture and recheck the intended tree before applying a result.

Identify the baseline explicitly. Include tracked edits, intended authorized new files, renames, deletions and relevant binary metadata. Respect ignored paths, secret filters, size limits and unrelated work. If attribution to the last turn is uncertain, show the actual working-tree scope and let the user narrow it. Never silently claim a truncated or excluded required path was reviewed. Chunk by file and dependencies or pause with incomplete_coverage. Track delivery and reviewer coverage by path and chunk, without claiming proof of model comprehension.

Persist a versioned receipt at `<state_root>/quorum/<repo_id>/<run_id>/`. Bind repository, conversation, phase, base, candidate manifest digest, policy and rubric digests, panel, attempt ID, execution state, ballots, evidence references, findings and disposition. Criteria are optional in Pair and required in Panel. Keep initial and revised votes separate. Preserve stable finding IDs and closure evidence. Keep raw transcripts out of shared memory. Make CLI status and reports resolve the new location and retain read access to legacy runs.

**Exit tests** — Exercise a 40 KB change with a defect at the end, a new untracked file, ignored secret, deletion, rename, unrelated edit and concurrent mutation. No review artifacts appear in git status. Reject stale or late results after cancellation, restart, candidate change or panel change. No repeated provider call on restart without authorization.

### B4 · Adapt to Factory without spending a repair on failure

Implement one Quorum reviewer behind the existing typed review stage. The adapter must satisfy both the stage output and SUPERQODE_REVIEW contract. Keep them consistent. Bind the full receipt to the reviewed candidate outside the capped summary and issue list.

| Outcome | Factory behavior |
| --- | --- |
| Approved with optional suggestions | approved with issues = [], advisory notes in summary and receipt |
| Valid actionable changes | changes_requested with at least one concrete issue and receipt references |
| Infrastructure failure, incomplete coverage, missing checks or stale result | Persist quorum_paused with reason and receipt ID. Stop through an explicit runner error path. Do not emit a repair verdict. |
| Explicit rejection or exhausted repair budget | Stop and escalate to the user |

An absent payload currently yields a generic error. Do not assume it provides resumability. Test retry of the same review on the same immutable candidate without rerunning the builder. If necessary, add a narrow runner translation for the pause before considering any new workflow state.

**Exit tests** — Approved with advisory notes passes contracts.check_value. Timeout on review-r1 never starts implement-r2 or consumes a repair. A valid defect starts exactly one authorized repair in a test workflow. The CLI, app and Factory agree on the same receipt.

### B5 · Preserve SuperGauge assurance

Keep uncalibrated Quorum evidence in a linked receipt. Map identified reviewer dispositions to no_objection, hold or reject. Record missing execution as a hold reason without inventing a model identity. No reviewer can authorize shipping. Maintain standalone local verification's existing assurance limits. Do not convert a local successful check into SHIP.

For the new path, emit assurance.quorum_review only with the required pinned judge identity, model and genuine blind human calibration. If the selected profile requires evidence that is missing, hold. Never remove a mandatory measure or lower the configured level. Reviewer agreement is not human_agreement_kappa. Define panel calibration before claiming it.

**Exit tests** — Compare an otherwise eligible L3 fixture before and after linking an uncalibrated receipt. No missing-judge failure or assurance downgrade merely from the link. A judged measure without required calibration still fails L3. A required missing measure holds. Unanimous votes cannot override a failed check, changed artifact or missing human authorization.

## Delivery milestones

| Phase | Scope | Acceptance boundary |
| --- | --- | --- |
| Q0 | B1–B5, shared receipt, adapter and regression fixtures | All five gates pass independently. Document tested subscription routes and remaining unavailable seats. |
| Q1 | Mac Pair, one manual Build review against a frozen candidate | Catch a known defect and accept a clean control. No edits, unsolicited provider calls, peer debate or percentage scoring. Test cancellation, restart, thread switching and stale results. |
| Q2 | Opt-in automatic repair using the existing Factory revision loop | At most two implementation attempts including the original. One authorized writer, one repair and one independent re-review. No nested retries. A second unresolved dispute goes to the user. |
| Q3 | Panel, Plan/Build/QA/Release choices, Save as Factory | Blind first ballots, one bounded anonymized challenge when needed, independent retest and visible unresolved dissent. Preview and validate generated config. Preserve custom graphs, human gates and existing approvals. |
| Q4 | B6 evidence improvements, optional verified SpecMem lessons, iPhone and Watch | No fabricated counts, stale proof or private-memory leakage. Phone shows authorized decisions. Watch shows Needs You and Open on iPhone. Read permission never expands authority. |
| Q5 | Replay benchmark, human calibration and optional GEPA optimization | Compare matched Solo, Pair and Panel runs on unseen faults and clean controls. No false advances on seeded hard stops. No automatic changes to policy or billing. |

B6 is deferred only for richer runner instrumentation. Starting in Q0, insufficient evidence stays incomplete wherever required. Never rely on a configured seed count as proof. In Q4 collect actual executed counts, seeds, minimized failing examples and completed checker reports with bounds and pinned spec. A run stopped after three examples reports three or incomplete, never a configured 100.

## Decision rules

**Pair, Q1.** Ready requires one valid independent APPROVE, zero unresolved blockers, complete scoped coverage, a current candidate and passing required verification. No provider error, explicit veto or missing required evidence may be hidden. If checks are absent or unverified, show the review opinion and withhold verified readiness. Review does not itself authorize execution or delivery.

**Panel, Q3.** Freeze five criteria per phase before review. At least correctness, scope and security, and verification are mandatory. Each reviewer marks each criterion Met, Concern or Blocker and links evidence. Each mandatory criterion must be Met by each reviewer. Keep the whole-review verdict separate. Missing entries mean Pending. Do not shrink the denominator or count retries twice.

- Support is Met votes divided by expected criterion votes. Compare integers using `met * 100 >= expected * target_pct`. Pilot 80% for intermediate phases.
- Agreement is the fraction of criteria with identical labels across reviewers, including shared objections. It is diagnostic and unavailable with one reviewer.
- Whole-review approval is explicit approvals divided by expected reviewers. Every reviewer must approve for automatic advancement. Suggestions may remain advisory.
- A strict opt-in Release panel requires two independent approvals and 100% support to record no objection. Protected verification, the exact release artifact and human authorization still govern delivery.

Example — Nine Met votes and one Blocker across five criteria give 90% support and 80% agreement. Stop. Eight Met votes and two optional concerns also stop if any reviewer requests changes. A score displayed as 80% after rounding never overrides the exact comparison.

## What happens during debate

Plan maps user outcomes to acceptance examples. Build inspects the complete change. QA independently reproduces failures and runs approved tests on the old and fixed candidates when feasible. Release checks the actual build, verification record, rollback and human authority. A failed QA check returns to the authorized Build workflow only within budget.

Reviewers see claims and evidence after their independent votes, without peer identities or vote totals. Prefer a discriminating test over another round of persuasion. The builder supplies a fix or rebuttal. A trusted runner executes approved checks. Never execute reviewer prose automatically. Findings survive until independently resolved. Escalate persistent disputes with both arguments and the smallest decision needed.

Pilot the SpecMem correction race using two connections. Before correction handling is fixed, reproduce recall of 30 and 60. After repair require only 60, then test concurrent Forget separately. For Mac thread switching inspect the submitted agent ID as well as the visible badge. Only independently verified, scoped lessons may enter enabled memory, with provenance and revocation. Respect disabled and alternative memory providers.

Use known regression cases for development and unseen examples for evaluation. Measure missed blockers, false holds, confirmed defects, elapsed time, provider calls and human interventions. GEPA may later propose reviewer instructions under a separate evaluation budget. Never optimize agreement itself. Keep Jev outside subscription-only execution.

## Implementation references

- [Quorum engine](../../src/superqode/quorum/engine.py), [ballots](../../src/superqode/quorum/ballot.py), [adapters](../../src/superqode/quorum/adapters.py), [CLI](../../src/superqode/commands/quorum.py)
- [Subscription environment](../../src/superqode/providers/subscription_env.py), [project lease](../../src/superqode/desktop_service/ownership.py), [job completion](../../src/superqode/desktop_service/service.py), [workspace delta](../../src/superqode/workorders/integration.py)
- [Factory contract](../../src/superqode/factory/contracts.py), [revision loop](../../src/superqode/factory/workflow.py), [review runner](../../src/superqode/workorders/runner.py)
- [Gauge emitter](../../src/superqode/gauge/runners/emitter.py), [assurance checker](../../src/superqode/gauge/conformance/check.py), [verdict rules](../../src/superqode/gauge/verdict.py), [verification](../../src/superqode/factory/verification.py)
- [Mac Superagent strip](../../apps/macos/Sources/SuperQode/SuperagentsView.swift)
