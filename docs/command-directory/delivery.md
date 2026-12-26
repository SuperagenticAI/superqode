# Delivery and review CLI options

Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.

## `sq benchmark`

`sq benchmark [OPTIONS] COMMAND [ARGS]...`

Run coding harness benchmarks.

## `sq benchmark compare`

`sq benchmark compare [OPTIONS] MANIFEST`

Run a pinned comparison with matched models and executable graders.

| Option | Purpose or constraint |
| --- | --- |
| `--repetitions INTEGER RANGE` | Repetitions [default: 3, 1&lt;=x&lt;=20] |
| `--output FILE` | Output destination |
| `--dry-run` | Validate the plan without starting agents or graders. |
| `--artifacts DIRECTORY` | Preserve graded attempt workspaces outside the task seed directories. |

## `sq benchmark run`

`sq benchmark run [OPTIONS] TASKS_FILE`

Run benchmark tasks against harness CLIs.

| Option | Purpose or constraint |
| --- | --- |
| `--target [superqode, opencode, pi, deepagents]` | Target to run: superqode, opencode, pi, deepagents. Repeatable. |

## `sq desk`

`sq desk [OPTIONS] [COMMAND] [ARGS]...`

See what needs attention. Use sq quorum start to begin a task.

## `sq desk agents`

`sq desk agents [OPTIONS]`

Check installed agents and account hints.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--probe TEXT` | Run a live availability check |

## `sq desk alerts`

`sq desk alerts [OPTIONS]`

Show current review decisions.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk attach`

`sq desk attach [OPTIONS] ID`

Attach to a persistent shell. Enter ~. on a line by itself to detach.

| Option | Purpose or constraint |
| --- | --- |
| `--new` | Create a new terminal session |

## `sq desk capabilities`

`sq desk capabilities [OPTIONS]`

List agent actions and required fields.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk check`

`sq desk check [OPTIONS] FILE`

Recheck a pinned HTML element locally.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |
| `--selector TEXT` | Selector |

## `sq desk compare`

`sq desk compare [OPTIONS] GOAL`

Preview or run two builders and one reviewer on the same fixture.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |
| `--fingerprint TEXT` | Fingerprint from the reviewed preview |
| `--key TEXT` | Key |
| `--team TEXT` | Comma-separated agents, builder first |

## `sq desk events`

`sq desk events [OPTIONS] RUN`

Read new events after a cursor.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--cursor INTEGER` | Last consumed event or output position |

## `sq desk handoff`

`sq desk handoff [OPTIONS] ID`

Inspect the exact draft shared from a thread.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk host`

`sq desk host [OPTIONS]`

Pair, claim, browse or run through your Tailscale host.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--run-id TEXT` | Run id |
| `--path TEXT` | Path |
| `--key TEXT` | Key |
| `--job TEXT` | Host job identifier |
| `--project TEXT` | Project directory |
| `--prompt TEXT` | Prompt |
| `--profile TEXT` | Profile |
| `--code TEXT` | Code |
| `--origin TEXT` | Origin |
| `--id TEXT` | Identifier of the selected resource |
| `--op TEXT` | Operation to perform |

## `sq desk import`

`sq desk import [OPTIONS] FILE`

Preview a selected Codex or Claude JSONL history as a draft.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |

## `sq desk inbox`

`sq desk inbox [OPTIONS]`

List decisions in this checkout.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk issue`

`sq desk issue [OPTIONS] TEXT`

Preview an issue, then confirm its ID to create a worktree.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--id TEXT` | Identifier of the selected resource |
| `--confirm` | Confirm the reviewed operation |
| `--fetch` | Allow fetching remote details |

## `sq desk models`

`sq desk models [OPTIONS]`

Recommend installed local models or qualify one role.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--reviewer TEXT` | Installed Ollama tag to qualify as reviewer |
| `--writer TEXT` | Installed Ollama tag to qualify as writer |

## `sq desk preview`

`sq desk preview [OPTIONS] GOAL`

Preview the task and get a revision fingerprint.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--template TEXT` | Template |
| `--cap INTEGER` | Call limit |
| `--team TEXT` | Comma-separated agents, builder first |

## `sq desk proof`

`sq desk proof [OPTIONS] RUN`

Inspect a change or export a content-free receipt.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--public` | Omit private details from the receipt |

## `sq desk repair`

`sq desk repair [OPTIONS] URL`

Inspect a PR and try one repair on its checked-out HEAD.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |
| `--fingerprint TEXT` | Fingerprint from the reviewed preview |
| `--team TEXT` | Comma-separated agents, builder first |
| `--fetch` | Allow fetching remote details |

## `sq desk rpc`

`sq desk rpc [OPTIONS] ACTION [PAYLOAD]`

Machine interface. Pass - to read one JSON object from stdin.

## `sq desk schedule`

`sq desk schedule [OPTIONS]`

List schedules or save, enable, disable, tick or trigger one.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--phone` | Permit phone access to this schedule |
| `--key TEXT` | Key |
| `--minutes INTEGER` | Minutes |
| `--cap INTEGER` | Call limit |
| `--run TEXT` | Run |
| `--id TEXT` | Identifier of the selected resource |
| `--op TEXT` | Operation to perform |

## `sq desk search`

`sq desk search [OPTIONS] QUERY`

Find tasks, failures, tracked files and symbols.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk secret`

`sq desk secret [OPTIONS] ID`

Grant, revoke or use an existing macOS Keychain reference.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |
| `--variable TEXT` | Environment variable name for the approved tool |
| `--tool TEXT` | Tool |
| `--service TEXT` | Keychain service name |
| `--account TEXT` | Keychain account name |
| `--op TEXT` | Operation to perform |

## `sq desk serve`

`sq desk serve [OPTIONS]`

Run due enabled schedules for this checkout until stopped. No listener.

## `sq desk start`

`sq desk start [OPTIONS] GOAL`

Start an approved preview as a host-owned job.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--fingerprint TEXT` | Fingerprint from the reviewed preview |
| `--key TEXT` | Key |
| `--template TEXT` | Template |
| `--cap INTEGER` | Call limit |
| `--team TEXT` | Comma-separated agents, builder first |

## `sq desk status`

`sq desk status [OPTIONS] RUN`

Reconnect by run ID.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk stop`

`sq desk stop [OPTIONS] RUN`

Pause one in-flight run.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk terminal`

`sq desk terminal [OPTIONS]`

Manage an opt-in persistent local shell.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--cursor INTEGER` | Last consumed event or output position |
| `--seq INTEGER` | Terminal input sequence number |
| `--lease TEXT` | Lease returned when attaching to the terminal |
| `--text TEXT` | Text |
| `--id TEXT` | Identifier of the selected resource |
| `--op TEXT` | Operation to perform |

## `sq desk trees`

`sq desk trees [OPTIONS]`

Inspect worktrees or confirm repair or removal.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |
| `--target TEXT` | Target |
| `--head TEXT` | Head |
| `--path TEXT` | Path |
| `--measure` | Include worktree size measurements |
| `--op TEXT` | Operation to perform |

## `sq desk update`

`sq desk update [OPTIONS] FILE`

Verify a signed application and optionally stage it beside the current build.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--confirm` | Confirm the reviewed operation |
| `--fingerprint TEXT` | Fingerprint from the reviewed preview |

## `sq desk versions`

`sq desk versions [OPTIONS]`

Show build and protocol versions offline.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq desk watch`

`sq desk watch [OPTIONS]`

Inspect phone-visible Quorum status.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq gauge`

`sq gauge [OPTIONS] COMMAND [ARGS]...`

Emit and check Agent Quality Records.

## `sq gauge gate`

`sq gauge gate [OPTIONS] RECORD_PATH`

Exit non-zero when the record does not reach LEVEL. The CI verb.

| Option | Purpose or constraint |
| --- | --- |
| `--level [L1, L2, L3, L4]` | Level [default: L2] |
| `--quiet` | Reduce console output |
| `--require-ship` | Require L2 or higher and recorded ship approval. |
| `--factory-digest TEXT` | Require the record to bind this factory revision. |
| `--candidate-digest TEXT` | Require the record to bind this exact candidate. |
| `--verify-signature FILE` | Require decision.signature to verify with this PEM or base64 public key file. |
| `--acceptance DIRECTORY` | Require an independent certificate against trusted expected.json. |

## `sq gauge run`

`sq gauge run [OPTIONS]`

Evaluate a harness and emit a record.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--tasks PATH` | Tasks path [required] |
| `--provider TEXT` | Model provider [default: ollama] |
| `--model TEXT` | Model id, falls back to the spec's model policy. |
| `--repeat INTEGER` | Independent attempts per task. Values above 1 produce pass^k and pass@k. [default: 1] |
| `--profile TEXT` | Profile id [default: sg/coding-agent] |
| `--tier [T0, T1, T2]` | Tier [default: T1] |
| `--sealed / --unsealed` | Assert the held-out split was closed to anything that tunes. [default: unsealed] |
| `--canary TEXT` | Contamination probe task ids. Repeatable. |
| `--evaluator-independent` | Assert the grader saw only the artifact and resulting state. |
| `--ledger PATH` | Event ledger to reference. Defaults to .superqode/harness-protocol. |
| `--candidate TEXT` | Promotion candidate id, the record takes its actor and rollback target from it. |
| `--no-sources` | Skip the promotion, policy and ledger readers. |
| `--out PATH` | Out path |
| `--json` | Return machine-readable JSON |
| `--live / --dry-run` | Allow live execution [default: dry-run] |

## `sq gauge show`

`sq gauge show [OPTIONS] RECORD_PATH`

Print the record as a scorecard.

## `sq gauge verify`

`sq gauge verify [OPTIONS] RECORD_PATH`

Recompute what can be recomputed without re-running the agent.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification |

## `sq quorum`

`sq quorum [OPTIONS] COMMAND [ARGS]...`

Start with sq quorum start. Preview a goal, pick a team and review the result.

## `sq quorum author`

`sq quorum author [OPTIONS]`

Blindly author proposed tests into a staging area (never modifies sealed tests without human approval).

| Option | Purpose or constraint |
| --- | --- |
| `--agent TEXT` | Independent native CLI to author tests. [default: codex] |
| `--focus TEXT` | Target test layers. [default: selenium,api,contract] |
| `--base TEXT` | Git ref to diff against. [default: HEAD] |

## `sq quorum detect`

`sq quorum detect [OPTIONS]`

List installed official coding-agent CLIs ready for Quorum on this machine.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return agent IDs and supported roles. |

## `sq quorum doctor`

`sq quorum doctor [OPTIONS]`

Check native CLIs, Selenium, Python contracts, Mobile toolchains, and test seal.

## `sq quorum form`

`sq quorum form [OPTIONS]`

Propose a team without starting work. Only --planner makes model calls.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--template [plan, build, plan-build, build-test, plan-build-test, build-verify, standard, release]` | Steps for a new team. |
| `--planner TEXT` | Recursive selection via an allowed read-only CLI ID or recursive for the first eligible CLI (up to 3 calls). |
| `--allow TEXT` | Comma-separated approved agents for automatic selection. |
| `--max-calls INTEGER RANGE` | Total agent call cap including team formation. [1&lt;=x&lt;=100] |
| `--team TEXT` | Saved manual workflow (default), lead,reviewer,... or auto. [default: manual] |
| `--goal TEXT` | What should the team accomplish? [required] |

## `sq quorum init`

`sq quorum init [OPTIONS]`

Scaffold .superqode/quorum.yaml and .superqode/verify.yaml from detected native CLIs.

| Option | Purpose or constraint |
| --- | --- |
| `--force` | Overwrite existing .superqode/quorum.yaml and verify.yaml. |

## `sq quorum preview`

`sq quorum preview [OPTIONS]`

Preview steps and agents locally. Use 'form' for model-assisted selection.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--template [plan, build, plan-build, build-test, plan-build-test, build-verify, standard, release]` | Steps for a new team. |
| `--planner TEXT` | Recursive selection via an allowed read-only CLI ID or recursive for the first eligible CLI (up to 3 calls). |
| `--allow TEXT` | Comma-separated approved agents for automatic selection. |
| `--max-calls INTEGER RANGE` | Total agent call cap including team formation. [1&lt;=x&lt;=100] |
| `--team TEXT` | Saved manual workflow (default), lead,reviewer,... or auto. [default: manual] |
| `--goal TEXT` | What should the team accomplish? [required] |

## `sq quorum privacy`

`sq quorum privacy [OPTIONS]`

View retention and network policy. Deny blocks execution, including retries.

| Option | Purpose or constraint |
| --- | --- |
| `--network [deny, selected]` | Set this project's Quorum execution policy on this computer. |
| `--json` | Return machine-readable JSON |

## `sq quorum qualify-local`

`sq quorum qualify-local [OPTIONS] MODEL`

Check an installed Ollama model against a sample defect for read-only review.

## `sq quorum resume`

`sq quorum resume [OPTIONS] RUN_ID`

Resume a paused, failed, or interrupted workflow from its first non-completed stage.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--strict` | Enforce the stricter checks for this operation |

## `sq quorum review`

`sq quorum review [OPTIONS]`

Run a fast cross-model blind review over the current git diff.

| Option | Purpose or constraint |
| --- | --- |
| `--agents TEXT` | Comma-separated native CLIs (e.g. antigravity,opencode,codex). |
| `--policy [severity-gated, unanimous, majority]` | Consensus rule. |
| `--base TEXT` | Git ref to diff against. [default: HEAD] |
| `--config PATH` | Configuration file |
| `--open` | Open the visual HTML report in your browser. |

## `sq quorum run`

`sq quorum run [OPTIONS]`

Run the saved team or an explicit roster. Applying is always separate.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--template [plan, build, plan-build, build-test, plan-build-test, build-verify, standard, release]` | Steps for a new team. |
| `--planner TEXT` | Recursive selection via an allowed read-only CLI ID or recursive for the first eligible CLI (up to 3 calls). |
| `--allow TEXT` | Comma-separated approved agents for automatic selection. |
| `--max-calls INTEGER RANGE` | Total agent call cap including team formation. [1&lt;=x&lt;=100] |
| `--team TEXT` | Saved manual workflow (default), lead,reviewer,... or auto. [default: manual] |
| `--goal TEXT` | What should the team accomplish? [required] |
| `--request-id TEXT` | Idempotency key for a run. Repeat identical input to reopen it. |
| `--no-input` | Run without prompts (already the default). |
| `--strict` | Require verified agreement. |

## `sq quorum seal`

`sq quorum seal [OPTIONS]`

Human authorization guardrail: seal tests &amp; Pact contracts so AI agents cannot tamper with them.

| Option | Purpose or constraint |
| --- | --- |
| `--check` | Verify sealed tests &amp; contracts without modifying seal. |
| `--approve TEXT` | Human-approve &amp; promote an agent test proposal ID. |
| `--actor TEXT` | Human approver identity (defaults to git user.name/email). |

## `sq quorum setup`

`sq quorum setup [OPTIONS]`

Drop repo-owned Python browser tests, contracts, MCP, and CI templates into the project.

| Option | Purpose or constraint |
| --- | --- |
| `--stack TEXT` | Comma-separated layers to scaffold (web, api, pact, a11y). [default: web,api,pact,a11y] |
| `--mcp / --no-mcp` | Wire Python QA MCP + Claude slash command. [default: mcp] |
| `--ci / --no-ci` | Generate GitHub Actions SuperGauge gate. [default: ci] |
| `--force` | Overwrite existing scaffolded files. |

## `sq quorum start`

`sq quorum start [OPTIONS] [GOAL]`

Choose a team for a goal. Nothing runs before confirmation.

| Option | Purpose or constraint |
| --- | --- |
| `--team TEXT` | Lead,reviewer. Omit to choose installed agents. |
| `--preview` | Stop after the free local preview. |

## `sq quorum status`

`sq quorum status [OPTIONS] [RUN_ID]`

Inspect the latest or a specific Quorum run (external state root + legacy fallback).

## `sq quorum stop`

`sq quorum stop [OPTIONS] RUN_ID`

Request cancellation of a CLI or Mac workflow in this checkout.

## `sq quorum trace`

`sq quorum trace [OPTIONS] RUN_ID`

Inspect saved SuperTrace activity for this project's Quorum run.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--public` | Output a content-free JSON summary for sharing. |

## `sq quorum verify`

`sq quorum verify [OPTIONS]`

Run cross-model blind review + deterministic SuperGauge real-app verification.

| Option | Purpose or constraint |
| --- | --- |
| `--agents TEXT` | Comma-separated native CLIs (e.g. antigravity,opencode,codex). |
| `--verify-config PATH` | Verification configuration path |
| `--skip-review` | Run deterministic SuperGauge verification only. |
| `--base TEXT` | Base ref [default: HEAD] |
| `--open` | Open the visual HTML report in your browser. |

## `sq quorum watch`

`sq quorum watch [OPTIONS] RUN_ID`

Follow a saved workflow until it stops or the watch timeout expires.

| Option | Purpose or constraint |
| --- | --- |
| `--jsonl` | One JSON object per observed state change. |
| `--timeout INTEGER RANGE` | Timeout [default: 300, 1&lt;=x&lt;=86400] |

## `sq quorum workflow`

`sq quorum workflow [OPTIONS] COMMAND [ARGS]...`

Automated multi-stage agent workflow (plan -&gt; build -&gt; verify -&gt; release).

## `sq quorum workflow apply`

`sq quorum workflow apply [OPTIONS] RUN_ID`

Apply a reviewed candidate to this checkout without committing.

| Option | Purpose or constraint |
| --- | --- |
| `--candidate TEXT` | Exact candidate_digest shown by workflow status. [required] |

## `sq quorum workflow export`

`sq quorum workflow export [OPTIONS] RUN_ID`

Print a reusable workflow configuration without task text or approval records.

| Option | Purpose or constraint |
| --- | --- |
| `--factory` | Generate a Factory preset. Review differences before saving. |

## `sq quorum workflow init`

`sq quorum workflow init [OPTIONS]`

Write a starter .superqode/workflow.yaml.

| Option | Purpose or constraint |
| --- | --- |
| `--builder TEXT` | Single authorized writer CLI. [default: codex] |
| `--reviewers TEXT` | Comma-separated reviewer CLIs. [default: antigravity] |
| `--include-release` | Include a release consensus stage (requires at least two reviewers). |
| `--force` | Overwrite an existing workflow config. |

## `sq quorum workflow list`

`sq quorum workflow list [OPTIONS]`

List workflow runs for this repository.

| Option | Purpose or constraint |
| --- | --- |
| `--limit INTEGER` | Limit [default: 20] |

## `sq quorum workflow preview`

`sq quorum workflow preview [OPTIONS]`

Check routes, budget and verification without invoking a model.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Configuration file [default: .superqode/workflow.yaml] |
| `--json` | Return machine-readable JSON |

## `sq quorum workflow resume`

`sq quorum workflow resume [OPTIONS] RUN_ID`

Resume a paused, failed, or interrupted workflow from its first non-completed stage.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |
| `--strict` | Enforce the stricter checks for this operation |

## `sq quorum workflow run`

`sq quorum workflow run [OPTIONS]`

Run a full automated workflow and print its receipt state.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Path to the workflow YAML config. [default: .superqode/workflow.yaml] |
| `--task TEXT` | Task for the automated workflow. [required] |
| `--json` | Emit the complete workflow receipt. |
| `--strict` | Require verified agreement and release readiness when requested. |

## `sq quorum workflow status`

`sq quorum workflow status [OPTIONS] RUN_ID`

Print full state for a workflow run.

## `sq work`

`sq work [OPTIONS] COMMAND [ARGS]...`

Create, schedule, inspect, and decide durable WorkOrders.

| Option | Purpose or constraint |
| --- | --- |
| `--store FILE` | WorkOrder SQLite store [default: .superqode/workorders/store.sqlite3] |

## `sq work add-task`

`sq work add-task [OPTIONS] WORK_ORDER_ID GOAL`

Add a dependency-aware task to a draft WorkOrder.

| Option | Purpose or constraint |
| --- | --- |
| `--task-id TEXT` | Task id [required] |
| `--title TEXT` | Title |
| `--role [investigator, implementer, synthesizer, reviewer, tester, custom]` | Role [default: implementer] |
| `--risk [auto, low, medium, high, critical]` | Task risk, auto derives it from the worker role [default: auto] |
| `--depends-on TEXT` | Depends on. Repeatable. |
| `--harness TEXT` | Select a harness |
| `--provider TEXT` | Model provider |
| `--model TEXT` | Model identifier |
| `--runtime TEXT` | Runtime identifier |
| `--acceptance-test TEXT` | Acceptance test. Repeatable. |
| `--max-attempts INTEGER RANGE` | Max attempts [default: 2, x&gt;=1] |
| `--json` | Emit JSON |

## `sq work approve`

`sq work approve [OPTIONS] WORK_ORDER_ID`

Approve completed work or the exact prepared merge candidate.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: human] |
| `--reason TEXT` | Reason to record with the decision |
| `--candidate-digest TEXT` | Require the exact inspected candidate digest |
| `--candidate-id TEXT` | Require the exact inspected candidate artifact |
| `--json` | Emit JSON |

## `sq work artifact-add`

`sq work artifact-add [OPTIONS] WORK_ORDER_ID`

Attach a typed plan, patch, review, check, cost, or log artifact.

| Option | Purpose or constraint |
| --- | --- |
| `--kind TEXT` | Kind [required] |
| `--task TEXT` | Task to perform |
| `--path TEXT` | Artifact path |
| `--content TEXT` | Content |
| `--digest TEXT` | Expected digest |
| `--actor TEXT` | Actor [default: human] |
| `--json` | Emit JSON |

## `sq work artifacts`

`sq work artifacts [OPTIONS] WORK_ORDER_ID`

List typed artifacts attached to a WorkOrder.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq work cancel`

`sq work cancel [OPTIONS] WORK_ORDER_ID`

Cancel unfinished work and release every task lease.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: human] |
| `--reason TEXT` | Reason to record with the decision |
| `--json` | Emit JSON |

## `sq work check`

`sq work check [OPTIONS] WORK_ORDER_ID`

Run deterministic WorkOrder acceptance commands.

| Option | Purpose or constraint |
| --- | --- |
| `--timeout INTEGER RANGE` | Timeout [default: 300, x&gt;=1] |
| `--json` | Emit JSON |

## `sq work claim`

`sq work claim [OPTIONS] [WORK_ORDER_ID]`

Atomically claim the next dependency-ready task.

| Option | Purpose or constraint |
| --- | --- |
| `--worker TEXT` | Worker id [required] |
| `--lease INTEGER RANGE` | Lease returned when attaching to the terminal [default: 300, x&gt;=1] |
| `--json` | Emit JSON |

## `sq work cleanup`

`sq work cleanup [OPTIONS] WORK_ORDER_ID`

Remove a terminal WorkOrder's managed integration worktree.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: human] |
| `--json` | Emit JSON |

## `sq work complete`

`sq work complete [OPTIONS] WORK_ORDER_ID TASK_ID`

Complete a leased task and persist its run lineage.

| Option | Purpose or constraint |
| --- | --- |
| `--worker TEXT` | Worker id [required] |
| `--run-id TEXT` | Run id |
| `--session-id TEXT` | Session id |
| `--json` | Emit JSON |

## `sq work create`

`sq work create [OPTIONS] GOAL`

Create a WorkOrder with one primary implementation task.

| Option | Purpose or constraint |
| --- | --- |
| `--repo DIRECTORY` | Repository [default: .] |
| `--acceptance-test TEXT` | Required acceptance command. Repeatable. |
| `--harness TEXT` | Select a harness [default: coding] |
| `--harness-version TEXT` | Harness version for the WorkOrder |
| `--provider TEXT` | Model provider |
| `--model TEXT` | Model identifier |
| `--runtime TEXT` | Runtime identifier |
| `--task-id TEXT` | Task id [default: primary] |
| `--task-title TEXT` | Task title [default: Implementation] |
| `--role [investigator, implementer, synthesizer, reviewer, tester, custom]` | Role [default: implementer] |
| `--risk [auto, low, medium, high, critical]` | Task risk, auto derives it from the worker role [default: auto] |
| `--max-attempts INTEGER RANGE` | Max attempts [default: 2, x&gt;=1] |
| `--max-cost FLOAT RANGE` | Max cost [x&gt;=0] |
| `--max-tokens INTEGER RANGE` | Max tokens [x&gt;=1] |
| `--max-seconds INTEGER RANGE` | Max seconds [x&gt;=1] |
| `--max-workers INTEGER RANGE` | Max workers [default: 1, x&gt;=1] |
| `--max-tool-calls INTEGER RANGE` | Max tool calls [x&gt;=1] |
| `--max-risk [low, medium, high, critical]` | Highest task risk the WorkOrder may admit |
| `--queue / --draft` | Queue immediately instead of leaving a draft [default: draft] |
| `--request-id TEXT` | Stable key for retry-safe creation in this store |
| `--reuse-evidence` | Publish predecessor evidence with source validity checks |
| `--json` | Emit JSON |

## `sq work diff`

`sq work diff [OPTIONS] WORK_ORDER_ID`

Print the exact integration candidate awaiting approval.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq work events`

`sq work events [OPTIONS] WORK_ORDER_ID`

Show the append-only WorkOrder decision timeline.

| Option | Purpose or constraint |
| --- | --- |
| `--limit INTEGER RANGE` | Limit [x&gt;=1] |
| `--after-sequence INTEGER RANGE` | Page committed events after a store-local cursor [x&gt;=0] |
| `--json` | Emit JSON |

## `sq work evidence`

`sq work evidence [OPTIONS] WORK_ORDER_ID`

Inspect predecessor evidence, current source validity and bounded content.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Dependent task whose assigned evidence to inspect [required] |
| `--read TEXT` | Read one assigned evidence reference |
| `--offset INTEGER RANGE` | Offset [default: 0, x&gt;=0] |
| `--limit INTEGER RANGE` | Limit [default: 4000, 1&lt;=x&lt;=12000] |
| `--workspace DIRECTORY` | Workspace |
| `--json` | Return machine-readable JSON |

## `sq work fail`

`sq work fail [OPTIONS] WORK_ORDER_ID TASK_ID`

Fail a leased task, optionally scheduling another attempt.

| Option | Purpose or constraint |
| --- | --- |
| `--worker TEXT` | Worker id [required] |
| `--error TEXT` | Error [required] |
| `--run-id TEXT` | Run id |
| `--retry / --no-retry` | Control whether to retry [default: retry] |
| `--json` | Emit JSON |

## `sq work heartbeat`

`sq work heartbeat [OPTIONS] WORK_ORDER_ID TASK_ID`

Renew a running task lease.

| Option | Purpose or constraint |
| --- | --- |
| `--worker TEXT` | Worker id [required] |
| `--lease INTEGER RANGE` | Lease returned when attaching to the terminal [default: 300, x&gt;=1] |
| `--json` | Emit JSON |

## `sq work invocations`

`sq work invocations [OPTIONS] WORK_ORDER_ID`

Inspect committed and uncertain execution outcomes.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Task to perform |
| `--json` | Return machine-readable JSON |

## `sq work list`

`sq work list [OPTIONS]`

List local WorkOrders.

| Option | Purpose or constraint |
| --- | --- |
| `--status [draft, queued, running, reviewing, checking, ready_to_merge, merging, blocked, accepted, merged, rolled_back, rejected, failed, cancelled]` | Status |
| `--json` | Emit JSON |

## `sq work merge`

`sq work merge [OPTIONS] WORK_ORDER_ID`

Apply the approved candidate without staging or committing user files.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: human] |
| `--cleanup` | Remove the managed worktree after merge |
| `--json` | Emit JSON |

## `sq work policy`

`sq work policy [OPTIONS] WORK_ORDER_ID`

Explain or simulate WorkOrder budget and risk gates without mutation.

| Option | Purpose or constraint |
| --- | --- |
| `--phase [admission, completion]` | Phase [default: admission] |
| `--task TEXT` | Evaluate a specific task |
| `--risk [low, medium, high, critical]` | Simulate a task risk without changing the WorkOrder |
| `--add-cost FLOAT RANGE` | Add cost [default: 0.0, x&gt;=0] |
| `--add-tokens INTEGER RANGE` | Add tokens [default: 0, x&gt;=0] |
| `--add-tool-calls INTEGER RANGE` | Increase the tool call budget [default: 0, x&gt;=0] |
| `--json` | Emit JSON |

## `sq work prepare`

`sq work prepare [OPTIONS] WORK_ORDER_ID`

Build a content-addressed candidate and check target conflicts.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: integration] |
| `--json` | Emit JSON |

## `sq work program-run`

`sq work program-run [OPTIONS] WORK_ORDER_ID`

Run a read-only PiPy tool program as a leased WorkOrder task.

| Option | Purpose or constraint |
| --- | --- |
| `--code FILE` | Code path [required] |
| `--program-id TEXT` | Program id [default: primary] |
| `--worker TEXT` | Worker id |
| `--json` | Return machine-readable JSON |

## `sq work programs`

`sq work programs [OPTIONS] WORK_ORDER_ID`

Inspect saved Monty program checkpoints without exposing their contents.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Task to perform |
| `--json` | Return machine-readable JSON |

## `sq work queue`

`sq work queue [OPTIONS] WORK_ORDER_ID`

Validate and queue a draft or blocked WorkOrder.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq work reconcile`

`sq work reconcile [OPTIONS] WORK_ORDER_ID TASK_ID INVOCATION_ID`

Record a verified outcome or an explicit retry decision, then use resume.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [required] |
| `--reason TEXT` | External lookup evidence or operator decision [required] |
| `--result FILE` | Result file |
| `--allow-retry` | Explicitly authorize retry of this uncertain invocation |
| `--workspace TEXT` | Verified workspace fingerprint for a recovered harness outcome |

## `sq work recover`

`sq work recover [OPTIONS] [WORK_ORDER_ID]`

Recover tasks whose worker heartbeat or lease expired.

| Option | Purpose or constraint |
| --- | --- |
| `--stale-after INTEGER RANGE` | Stale after [default: 300, x&gt;=0] |
| `--json` | Emit JSON |

## `sq work reject`

`sq work reject [OPTIONS] WORK_ORDER_ID`

Reject a WorkOrder while preserving all evidence.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: human] |
| `--reason TEXT` | Reason to record with the decision |
| `--json` | Emit JSON |

## `sq work resume`

`sq work resume [OPTIONS] WORK_ORDER_ID`

Return blocked work to the dependency queue.

| Option | Purpose or constraint |
| --- | --- |
| `--task TEXT` | Task to perform |
| `--actor TEXT` | Actor [default: human] |
| `--json` | Emit JSON |

## `sq work rollback`

`sq work rollback [OPTIONS] WORK_ORDER_ID`

Reverse a merge only if no later target changes would be overwritten.

| Option | Purpose or constraint |
| --- | --- |
| `--actor TEXT` | Actor [default: human] |
| `--reason TEXT` | Reason to record with the decision |
| `--json` | Emit JSON |

## `sq work run`

`sq work run [OPTIONS] WORK_ORDER_ID`

Run dependency-ready tasks through their assigned HarnessSpecs.

| Option | Purpose or constraint |
| --- | --- |
| `--worker TEXT` | Worker id |
| `--max-tasks INTEGER RANGE` | Max tasks [default: 0, x&gt;=0] |
| `--lease INTEGER RANGE` | Lease returned when attaching to the terminal [default: 300, x&gt;=1] |
| `--provider TEXT` | Override task and harness provider |
| `--model TEXT` | Override task and harness model |
| `--runtime TEXT` | Override task and harness runtime |
| `--sandbox TEXT` | Override the harness sandbox |
| `--isolation [auto, worktree, none]` | Allocate a Git worktree automatically when possible [default: auto] |
| `--retry / --no-retry` | Control whether to retry [default: retry] |
| `--json` | Emit JSON |

## `sq work status`

`sq work status [OPTIONS] WORK_ORDER_ID`

Show one WorkOrder, its tasks, budgets, and decision.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq work tree`

`sq work tree [OPTIONS] WORK_ORDER_ID`

Render task dependencies and worker state.

## `sq work usage`

`sq work usage [OPTIONS] WORK_ORDER_ID`

Show normalized cost, token, tool, and latency accounting.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq work watch`

`sq work watch [OPTIONS] WORK_ORDER_ID`

Watch tasks, leases, gates, evidence, and worker health live.

| Option | Purpose or constraint |
| --- | --- |
| `--interval FLOAT RANGE` | Interval [default: 1.0, x&gt;=0.1] |
| `--events INTEGER RANGE` | Event limit [default: 8, x&gt;=1] |
| `--follow / --once` | Refresh until the WorkOrder is terminal [default: follow] |
| `--clear / --no-clear` | Clear the terminal between refreshes [default: clear] |
| `--json` | Emit one JSON snapshot |

## `sq work worker`

`sq work worker [OPTIONS] [WORK_ORDER_ID]`

Run a persistent headless worker for one WorkOrder or the global queue.

| Option | Purpose or constraint |
| --- | --- |
| `--id TEXT` | Stable worker service identity |
| `--concurrency INTEGER RANGE` | Concurrency [default: 1, 1&lt;=x&lt;=64] |
| `--poll FLOAT RANGE` | Poll [default: 1.0, x&gt;=0.05] |
| `--lease INTEGER RANGE` | Lease returned when attaching to the terminal [default: 300, x&gt;=1] |
| `--stale-after INTEGER RANGE` | Stale after [default: 300, x&gt;=0] |
| `--provider TEXT` | Override task and harness provider |
| `--model TEXT` | Override task and harness model |
| `--runtime TEXT` | Override task and harness runtime |
| `--sandbox TEXT` | Override the harness sandbox |
| `--isolation [auto, worktree, none]` | Isolation [default: auto] |
| `--retry / --no-retry` | Control whether to retry [default: retry] |
| `--once` | Drain claimable work, then exit |
| `--max-tasks INTEGER RANGE` | Max tasks [default: 0, x&gt;=0] |
| `--json` | Emit final worker stats as JSON |

## `sq work workers`

`sq work workers [OPTIONS]`

Inspect durable worker heartbeats for this WorkOrder store.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |
