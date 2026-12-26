# Factory CLI options

Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.

## `sq factory`

`sq factory [OPTIONS] COMMAND [ARGS]...`

Model- and harness-independent Code Factory commands.

## `sq factory apply`

`sq factory apply [OPTIONS] WORK_ORDER_ID`

Apply an authenticated candidate to the working tree, no commit or deployment.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--candidate-id TEXT` | Candidate id [required] |
| `--candidate-digest TEXT` | Candidate digest [required] |

## `sq factory authorize`

`sq factory authorize [OPTIONS] WORK_ORDER_ID`

Verify a pinned signer's signature, this does not apply the change.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--proof TEXT` | Signed proof JSON, relative to the project [required] |

## `sq factory bench`

`sq factory bench [OPTIONS]`

Compare harnesses on your Factory tasks and produce a Pareto scorecard.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--harnesses TEXT` | Comma-separated harness spec names/paths to compare (defaults to Factory harnesses) |
| `--model TEXT` | Override provider/model for fair same-model bakeoff |
| `--tasks TEXT` | Benchmark tasks YAML file |
| `--repetitions INTEGER` | Repetitions per task (1-10) [default: 1] |
| `--execute` | Actually run model calls (default previews the bakeoff plan) |
| `--json` | Emit JSON |

## `sq factory benchmark`

`sq factory benchmark [OPTIONS] COMMAND [ARGS]...`

Build reviewed workloads from past runs, execute through paired trials.

## `sq factory benchmark draft`

`sq factory benchmark draft [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--held-in TEXT` | Held in [required]. Repeatable. |
| `--held-out TEXT` | Held out [required]. Repeatable. |
| `--candidate TEXT` | Project-relative Factory definition or snapshot [required] |

## `sq factory benchmark history`

`sq factory benchmark history [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory benchmark install`

`sq factory benchmark install [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--proposal TEXT` | Reviewed project-relative proposal JSON [required] |
| `--digest TEXT` | Expected digest [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory campaign`

`sq factory campaign [OPTIONS] COMMAND [ARGS]...`

Operate finite opt-in improvement campaigns, never activate proposals.

## `sq factory campaign create`

`sq factory campaign create [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory campaign enqueue`

`sq factory campaign enqueue [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--kind TEXT` | Kind [required] |
| `--key TEXT` | Key [required] |
| `--source TEXT` | Source [required] |
| `--source-digest TEXT` | Source digest [required] |
| `--parent TEXT` | Parent |

## `sq factory campaign inspect`

`sq factory campaign inspect [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory campaign run`

`sq factory campaign run [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--live` | Allow live execution |

## `sq factory campaign stop`

`sq factory campaign stop [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |

## `sq factory campaign worker`

`sq factory campaign worker [OPTIONS] IDENTITY`

Process admitted triggers automatically until a finite campaign stop.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--live` | Allow live execution |

## `sq factory check`

`sq factory check [OPTIONS]`

Readiness with labelled findings: configured, execution_tested, quality_evaluated.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--probe` | Also run protected isolation probes, no models |
| `--application` | Run build, start, health and service checks |
| `--timeout INTEGER RANGE` | Timeout [default: 300, 1&lt;=x&lt;=1800] |
| `--json` | Emit JSON |

## `sq factory compile`

`sq factory compile [OPTIONS]`

Print a draft WorkOrder plan, never queue, execute, merge or activate it.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--spec TEXT` | Factory file, relative to the project [default: .superqode/factory.yaml] |
| `--goal TEXT` | Delivery goal for the draft WorkOrder [required] |
| `--origin [idea, conversation, tracker, failure, customer]` | Where this work came from [default: idea] |
| `--origin-locator TEXT` | Link or id for the origin |
| `--origin-note TEXT` | Pasted context for the origin |
| `--write-snapshot` | Also write the pinned bundle inside the project, does not submit work |

## `sq factory decide`

`sq factory decide [OPTIONS] WORK_ORDER_ID`

Show the release decision for a run and everything still missing.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory deliver`

`sq factory deliver [OPTIONS] WORK_ORDER_ID`

Deliver a SuperGauge-verified WorkOrder (PR Ask, Direct-to-Main Ship/Show, or local apply).

| Option | Purpose or constraint |
| --- | --- |
| `--mode [pull_request, direct_main, show, local_apply]` | Delivery mode (defaults to governance.delivery.mode in factory.yaml) |
| `--owner TEXT` | Accountable owner name/email |
| `--title TEXT` | Commit or pull request title |
| `--branch TEXT` | Branch name (for pull_request mode) |
| `--target-branch TEXT` | Target branch (default: main) |
| `--draft` | Open PR as draft (pull_request mode) |
| `--push / --no-push` | Push commit/branch to remote [default: no-push] |
| `--open-pr / --no-open-pr` | Run `gh pr create` when pushing a PR branch [default: open-pr] |
| `--require-approval / --allow-unapproved` | Require release signature unless low-risk auto-ship applies [default: require-approval] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory demo`

`sq factory demo [OPTIONS] COMMAND [ARGS]...`

Create a disposable sample and reproduce its defect before a real trial.

## `sq factory demo check`

`sq factory demo check [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--execute` | Run isolated sample probes without inference |

## `sq factory demo create`

`sq factory demo create [OPTIONS] DESTINATION`

| Option | Purpose or constraint |
| --- | --- |
| `--confirm` | Confirm the reviewed operation |
| `--model TEXT` | Model identifier [default: ollama/qwen3-coder] |
| `--allow-cloud` | Explicitly permit cloud execution models in this sample |

## `sq factory describe`

`sq factory describe [OPTIONS] [DESCRIPTION]`

Describe how the team works and draft a FactorySpec to review.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--model TEXT` | Optional drafting model as provider/model |
| `--workflow [fix-and-verify, triage-spec-build, continuous-outcomes, build-test-deploy, kanban, scrum, xp, lean]` | Starter when the description does not name one |
| `--rlm` | Inspect this repository with SuperQode's RLM context engine to build a repo-native Factory draft |
| `--local-worker [core, silicon]` | With --rlm and a local --model, also use it for the private coder stage. |
| `--apply TEXT` | Save a reviewed draft by its digest |
| `--reason TEXT` | Why the reviewed draft is being saved |
| `--confirm` | Confirm saving the reviewed draft |
| `--json` | Emit JSON |

## `sq factory discover`

`sq factory discover [OPTIONS] GOAL`

Discover impacted repositories across a multi-repo Factory surface.

| Option | Purpose or constraint |
| --- | --- |
| `--threshold FLOAT` | Confidence threshold before pausing for human confirmation [default: 0.5] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory draft`

`sq factory draft [OPTIONS] COMMAND [ARGS]...`

Keep and inspect a local Factory draft without activating it.

## `sq factory draft keep`

`sq factory draft keep [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--file TEXT` | Project-relative Factory draft YAML [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory draft show`

`sq factory draft show [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory evidence`

`sq factory evidence [OPTIONS] COMMAND [ARGS]...`

Trace acceptance evidence and compare observed revision outcomes.

## `sq factory evidence outcomes`

`sq factory evidence outcomes [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory evidence record-outcome`

`sq factory evidence record-outcome [OPTIONS] RUN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--observation TEXT` | Stable id for idempotent retries [required] |
| `--outcome [met, not_met, unknown]` | Outcome [required] |
| `--human-minutes FLOAT RANGE` | Human minutes [x&gt;=0] |
| `--actor TEXT` | Actor [required] |

## `sq factory evidence summary`

`sq factory evidence summary [OPTIONS] RUN`

Explain changes, protected evidence, reported cost and remaining human steps.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory evidence trace`

`sq factory evidence trace [OPTIONS] RUN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory export`

`sq factory export [OPTIONS]`

Export editable sources and a pinned snapshot, no desktop app required to run.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Require an already reviewed snapshot digest |

## `sq factory fork-harness`

`sq factory fork-harness [OPTIONS] [SOURCE_SESSION_ID]`

Fork work to another harness/orchestration style.

| Option | Purpose or constraint |
| --- | --- |
| `--harness TEXT` | Harness id/name [required] |
| `--role TEXT` | Factory worker role |
| `--session-id TEXT` | New fork session id |
| `--title TEXT` | Title for the fork |
| `--goal TEXT` | Goal appended as a handoff message |

## `sq factory fork-model`

`sq factory fork-model [OPTIONS] [SOURCE_SESSION_ID]`

Fork work to another model/provider while preserving graph lineage.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Provider/model reference [required] |
| `--role TEXT` | Factory worker role |
| `--session-id TEXT` | New fork session id |
| `--title TEXT` | Title for the fork |
| `--goal TEXT` | Goal appended as a handoff message |

## `sq factory gate`

`sq factory gate [OPTIONS] WORK_ORDER_ID STAGE`

Continue or hold a workflow gate, never approve a release.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--digest TEXT` | Gate digest from factory inspect [required] |
| `--decision [approve, hold]` | Decision [required] |
| `--actor TEXT` | Local audit attribution, not a release authorization [required] |
| `--reason TEXT` | Reason to record with the decision |

## `sq factory graph`

`sq factory graph [OPTIONS]`

Render the binding Factory workflow flowchart and live stage statuses.

| Option | Purpose or constraint |
| --- | --- |
| `--wo TEXT` | Overlay live stage statuses from a WorkOrder |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory improve`

`sq factory improve [OPTIONS] COMMAND [ARGS]...`

Prepare, search and compare improvements, never activate a factory.

## `sq factory improve capabilities`

`sq factory improve capabilities [OPTIONS]`

## `sq factory improve compare`

`sq factory improve compare [OPTIONS] PLAN CANDIDATE`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--live` | Allow live execution |

## `sq factory improve draft`

`sq factory improve draft [OPTIONS] PLAN CANDIDATE`

Emit an eligible proposed YAML, component creation requires --confirm.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--receipt TEXT` | Receipt [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory improve import`

`sq factory improve import [OPTIONS] PLAN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--engine [metaharness, omni]` | Select the local inference engine [required] |
| `--artifact TEXT` | Artifact [required] |

## `sq factory improve inspect`

`sq factory improve inspect [OPTIONS] PLAN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory improve mcp`

`sq factory improve mcp [OPTIONS]`

Serve project-scoped Factory tools over stdio, no models at startup.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--allow-execution` | Permit explicitly confirmed search/comparison calls |

## `sq factory improve prepare`

`sq factory improve prepare [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--binding TEXT` | Binding [required] |
| `--tasks TEXT` | Project-relative evaluation YAML [required] |
| `--fixture TEXT` | Disposable project directory, or @empty [required] |
| `--target-kind [harness, skill, route, workflow]` | Target kind [default: harness] |
| `--skill TEXT` | Skill |
| `--stage TEXT` | Stage |
| `--route-model TEXT` | Route models. Repeatable. |
| `--engine [evaluator-optimizer, gepa, metaharness, omni]` | Select the local inference engine [default: evaluator-optimizer] |
| `--reflection-model TEXT` | Reflection model |
| `--objective [quality, cost, latency]` | Objective [default: quality] |
| `--source-case TEXT` | Reviewed SuperTrace case id |
| `--source-case-digest TEXT` | Digest of the reviewed case |
| `--source-case-task TEXT` | Held-in evaluation task that reproduces the case |
| `--max-evals INTEGER RANGE` | Max evals [default: 4, 1&lt;=x&lt;=20] |
| `--max-seconds INTEGER RANGE` | Max seconds [default: 120, 1&lt;=x&lt;=600] |

## `sq factory improve preview`

`sq factory improve preview [OPTIONS] PLAN CANDIDATE`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory improve search`

`sq factory improve search [OPTIONS] PLAN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--live` | Allow live execution |

## `sq factory improve stage`

`sq factory improve stage [OPTIONS] PLAN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--file TEXT` | Project-relative proposal [required] |

## `sq factory inbox`

`sq factory inbox [OPTIONS]`

Show the Factory Attention Inbox (questions, gates, SuperGauge releases, Learn proposals).

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--limit INTEGER` | Maximum recent WorkOrders to scan [default: 50] |
| `--json` | Emit JSON |

## `sq factory init`

`sq factory init [OPTIONS]`

Create .superqode/factory.yaml as a full FactorySpec from a template.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--template [fix-and-verify, triage-spec-build, continuous-outcomes, build-test-deploy, kanban, scrum, xp, lean]` | Template [default: fix-and-verify] |
| `--force` | Replace an existing FactorySpec from the template |
| `--json` | Emit JSON |

## `sq factory init-policy`

`sq factory init-policy [OPTIONS]`

Create .superqode/factory.yaml: a full FactorySpec with local-first routes.

| Option | Purpose or constraint |
| --- | --- |
| `--force` | Overwrite an existing .superqode/factory.yaml |
| `--routes-only` | Write the older route-only policy instead of a FactorySpec |

## `sq factory inspect`

`sq factory inspect [OPTIONS] WORK_ORDER_ID`

Inspect a factory run, pending gates and evidence without running work.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |

## `sq factory intake`

`sq factory intake [OPTIONS] COMMAND [ARGS]...`

Authenticate inbound events and queue bounded work without starting agents.

## `sq factory intake receipts`

`sq factory intake receipts [OPTIONS]`

Inspect bounded reason codes for authenticated intake decisions.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory intake receive`

`sq factory intake receive [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--source [github, linear, monitor]` | Source [required] |
| `--body TEXT` | Project-relative raw webhook body [required] |
| `--headers TEXT` | Project-relative JSON headers [required] |

## `sq factory intake serve`

`sq factory intake serve [OPTIONS]`

Listen on loopback behind the customer's HTTPS proxy, never run agents.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--port INTEGER RANGE` | Port [default: 8767, 1024&lt;=x&lt;=65535] |

## `sq factory intake tick`

`sq factory intake tick [OPTIONS]`

Queue each saved schedule once per interval, run it from cron or a launchd timer.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory learn`

`sq factory learn [OPTIONS] COMMAND [ARGS]...`

Guarded continuous improvement from SuperGauge holds, failures, and review feedback.

## `sq factory learn propose`

`sq factory learn propose [OPTIONS]`

Synthesize ONE reviewable Learn proposal (never auto-adopted) into the Attention Inbox.

| Option | Purpose or constraint |
| --- | --- |
| `--target [workflow, skill, harness, route]` | Surface for the single bounded proposal [default: workflow] |
| `--runs INTEGER` | Recent WorkOrders to analyze [default: 20] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory lineage`

`sq factory lineage [OPTIONS] [SESSION_ID]`

Show model/harness/mode lineage for a session.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq factory metrics`

`sq factory metrics [OPTIONS]`

Show the 4 North-Star Factory Economics KPIs and harness Pareto breakdown.

| Option | Purpose or constraint |
| --- | --- |
| `--days INTEGER` | Lookback window in days (default: 30) [default: 30] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory mode`

`sq factory mode [OPTIONS] MODE [SESSION_ID]`

Set a factory route/mode such as private, cheap, best, or no-subscription.

| Option | Purpose or constraint |
| --- | --- |
| `--reason TEXT` | Why this factory mode was selected |
| `--json` | Emit JSON |

## `sq factory models`

`sq factory models [OPTIONS]`

Explain drafting and execution model setup without running the Factory.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--draft-model TEXT` | Optional drafting model as provider/model |
| `--check-connections` | Check configuration and discover local models, sends no inference prompt |
| `--json` | Emit JSON |

## `sq factory monitor`

`sq factory monitor [OPTIONS] WORK_ORDER_ID`

Run a post-ship Monitor check on a delivered Factory WorkOrder.

| Option | Purpose or constraint |
| --- | --- |
| `--command TEXT` | Post-ship health/regression command |
| `--timeout INTEGER` | Command timeout in seconds [default: 60] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory operations`

`sq factory operations [OPTIONS] COMMAND [ARGS]...`

Check readiness, prepare services and recover Factory sources/evidence.

## `sq factory operations acknowledge-recovery`

`sq factory operations acknowledge-recovery [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--probe` | Run a live availability check |

## `sq factory operations check`

`sq factory operations check [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--probe` | Execute protected synthetic isolation probes, no models |
| `--require-platform [Darwin, Linux]` | Require platform |
| `--application` | Run the project's build, start, health and service checks in a temporary checkout |
| `--timeout INTEGER RANGE` | Timeout [default: 300, 1&lt;=x&lt;=1800] |

## `sq factory operations checkpoint`

`sq factory operations checkpoint [OPTIONS]`

Encrypt a stopped runtime and Git history, keep its key separately.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory operations deploy`

`sq factory operations deploy [OPTIONS]`

Write a disabled one-shot service package, never install or start it.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--platform [Darwin, Linux]` | Target platform [required] |
| `--target-project TEXT` | Target project [required] |
| `--python TEXT` | Python [required] |
| `--reference TEXT` | One pinned WorkOrder id [required] |
| `--user TEXT` | User [default: superqode] |

## `sq factory operations handover`

`sq factory operations handover [OPTIONS]`

Back up pinned Factory sources and explicitly selected historical evidence.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--run TEXT` | Runs. Repeatable. |
| `--improvement TEXT` | Improvements. Repeatable. |

## `sq factory operations reactivate`

`sq factory operations reactivate [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--probe` | Run a live availability check |

## `sq factory operations recover-runtime`

`sq factory operations recover-runtime [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--archive FILE` | Runtime checkpoint archive [required] |
| `--key-file FILE` | File containing the recovery key [required] |
| `--digest TEXT` | Expected digest [required] |
| `--destination DIRECTORY` | Destination directory [required] |

## `sq factory operations restore`

`sq factory operations restore [OPTIONS] IDENTITY`

Recover sources into a fresh project-local folder, historical evidence stays inert.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--destination TEXT` | .superqode/factory-operations/restores/&lt;new-name&gt; [required] |

## `sq factory operations retention`

`sq factory operations retention [OPTIONS]`

Preview generated-archive cleanup, apply only with the exact reviewed digest.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--keep INTEGER` | Keep [default: 2] |
| `--days INTEGER` | Days [default: 30] |
| `--cutoff FLOAT` | Cutoff |
| `--apply-digest TEXT` | Apply exactly the reviewed inventory and cutoff |

## `sq factory operations retire`

`sq factory operations retire [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |

## `sq factory operations retire-preview`

`sq factory operations retire-preview [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory operations verify`

`sq factory operations verify [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |

## `sq factory operations verify-runtime`

`sq factory operations verify-runtime [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--archive FILE` | Runtime checkpoint archive [required] |
| `--key-file FILE` | File containing the recovery key [required] |
| `--digest TEXT` | Expected digest [required] |

## `sq factory policy`

`sq factory policy [OPTIONS]`

Show the project factory policy file and merged policy.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq factory pr`

`sq factory pr [OPTIONS] COMMAND [ARGS]...`

Credential-split GitHub pull request delivery for verified Factory runs.

## `sq factory pr open`

`sq factory pr open [OPTIONS] WORK_ORDER_ID`

Open a pull request from a SuperGauge-verified Factory candidate.

| Option | Purpose or constraint |
| --- | --- |
| `--title TEXT` | Pull request title |
| `--branch TEXT` | Branch name (auto-generated if omitted) |
| `--base TEXT` | Base branch (default: main) |
| `--owner TEXT` | Accountable owner name/email |
| `--draft` | Open as a draft pull request |
| `--push / --no-push` | Push branch and run `gh pr create` [default: push] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory release-challenge`

`sq factory release-challenge [OPTIONS] WORK_ORDER_ID`

Request a short-lived signature challenge for the exact verified change.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--key TEXT` | Signer id pinned in release_authority [required] |

## `sq factory release-record`

`sq factory release-record [OPTIONS] WORK_ORDER_ID`

Print the signed SuperGauge record of an authorized release.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--out TEXT` | Write the record here, relative to the project |

## `sq factory resolve`

`sq factory resolve [OPTIONS]`

Print a pinned definition/component snapshot as JSON, without writes.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--spec TEXT` | Factory file, relative to the project [default: .superqode/factory.yaml] |

## `sq factory resolve-route`

`sq factory resolve-route [OPTIONS] ROUTE`

Resolve a route through built-in defaults plus .superqode/factory.yaml.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq factory revert`

`sq factory revert [OPTIONS] WORK_ORDER_ID`

One-click rollback of a direct-to-main Factory delivery.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory routes`

`sq factory routes [OPTIONS]`

List built-in factory route presets.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq factory ship`

`sq factory ship [OPTIONS] WORK_ORDER_ID`

Ship a SuperGauge-verified change directly to main with owner accountability and 1-click rollback.

| Option | Purpose or constraint |
| --- | --- |
| `--owner TEXT` | Named accountable owner (Amp Ship/Show model) |
| `--title TEXT` | Commit message title |
| `--target-branch TEXT` | Target branch (default: main) |
| `--show` | Ship with async Show summary markdown |
| `--push / --no-push` | Push target branch to origin after landing [default: no-push] |
| `--require-approval / --allow-unapproved` | Require release signature unless low-risk auto-ship applies [default: require-approval] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory show`

`sq factory show [OPTIONS]`

Show the FactorySpec, its release policy and recent runs.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory sources`

`sq factory sources [OPTIONS] COMMAND [ARGS]...`

Review and commit Factory source files to Git.

## `sq factory sources commit`

`sq factory sources commit [OPTIONS]`

Commit reviewed Factory sources. Never pushes.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Digest from sources inspect [required] |
| `--path TEXT` | Reviewed source to commit [required]. Repeatable. |
| `--message TEXT` | Message [required] |
| `--confirm` | Confirm committing the reviewed sources |

## `sq factory sources inspect`

`sq factory sources inspect [OPTIONS]`

Show changed Factory sources and the review digest to commit against.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory start`

`sq factory start [OPTIONS]`

Show the next first-run step without changing files or calling models.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--check-connections` | Inspect credentials and local model availability without inference |
| `--json` | Emit JSON |

## `sq factory status`

`sq factory status [OPTIONS] [SESSION_ID]`

Show factory metadata, routes, and lineage for a session.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq factory studio`

`sq factory studio [OPTIONS]`

Launch the interactive full-screen Terminal Factory Studio (Inbox + Live Flowchart).

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory submit`

`sq factory submit [OPTIONS]`

Admit a materialized plan to WorkOrders without executing agents.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--plan TEXT` | Saved compiler JSON plan, relative to the project [required] |
| `--request-id TEXT` | Stable intake id, reuse it when retrying [required] |
| `--actor TEXT` | Local audit attribution [required] |

## `sq factory suite-gate`

`sq factory suite-gate [OPTIONS] SUITE_ID`

Record an explicit workflow continuation, never authorize a release.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--entry TEXT` | Entry [required] |
| `--stage TEXT` | Stage [required] |
| `--digest TEXT` | Expected digest [required] |
| `--decision [approve, hold]` | Decision [required] |
| `--reason TEXT` | Reason to record with the decision |

## `sq factory suite-inspect`

`sq factory suite-inspect [OPTIONS] SUITE_ID`

Inspect paired outcomes, usage and pending human gates.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory suite-prepare`

`sq factory suite-prepare [OPTIONS]`

Pin paired application projects and WorkOrders without model calls.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--suite TEXT` | Project-relative suite YAML [required] |

## `sq factory suite-retry`

`sq factory suite-retry [OPTIONS] SUITE_ID`

Explicitly authorize another known-failed attempt, execute separately.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--entry TEXT` | Entry [required] |
| `--stage TEXT` | Stage [required] |
| `--attempt INTEGER RANGE` | Attempt [x&gt;=1, required] |
| `--reason TEXT` | Reason to record with the decision [required] |

## `sq factory suite-run`

`sq factory suite-run [OPTIONS] SUITE_ID`

Advance existing WorkOrders, pause at gates and never deliver changes.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--live` | Allow live execution |

## `sq factory switch-harness`

`sq factory switch-harness [OPTIONS] HARNESS [SESSION_ID]`

Record that a session moved to another harness/orchestration style.

| Option | Purpose or constraint |
| --- | --- |
| `--reason TEXT` | Why this harness was selected |
| `--json` | Emit JSON |

## `sq factory switch-model`

`sq factory switch-model [OPTIONS] MODEL_REF [SESSION_ID]`

Record that a session moved to another model/provider/runtime.

| Option | Purpose or constraint |
| --- | --- |
| `--runtime TEXT` | Runtime/backend label |
| `--reason TEXT` | Why this model was selected |
| `--json` | Emit JSON |

## `sq factory traces`

`sq factory traces [OPTIONS] COMMAND [ARGS]...`

Inspect Factory WorkOrders, send OTLP and draft learning cases.

## `sq factory traces discard`

`sq factory traces discard [OPTIONS] DELIVERY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory traces draft-case`

`sq factory traces draft-case [OPTIONS] RUN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--task TEXT` | Task to perform [required] |
| `--event TEXT` | Exact WorkOrder event from the selected attempt |
| `--kind [benchmark, regression]` | Kind [required] |
| `--expected TEXT` | Expected [required] |
| `--category [application_defect, model_protocol, authentication, infrastructure, policy, evaluator]` | Category |

## `sq factory traces enqueue`

`sq factory traces enqueue [OPTIONS] RUN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--destination TEXT` | Destination directory [required] |
| `--endpoint TEXT` | Endpoint |
| `--routing TEXT` | Routing |
| `--digest TEXT` | Expected digest [required] |

## `sq factory traces export`

`sq factory traces export [OPTIONS] RUN`

Write a portable, metadata-only OTLP JSON envelope to stdout.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory traces list`

`sq factory traces list [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--limit INTEGER RANGE` | Limit [default: 40, 1&lt;=x&lt;=100] |
| `--offset INTEGER RANGE` | Offset [default: 0, x&gt;=0] |
| `--status TEXT` | Status |
| `--search TEXT` | Search |
| `--revision TEXT` | Revision |
| `--hours INTEGER` | Hours [default: 0] |

## `sq factory traces preview`

`sq factory traces preview [OPTIONS] RUN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--destination TEXT` | Destination directory [required] |
| `--endpoint TEXT` | Endpoint |
| `--routing TEXT` | Routing |

## `sq factory traces queue`

`sq factory traces queue [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory traces rollout`

`sq factory traces rollout [OPTIONS] COMMAND [ARGS]...`

Review and monitor immutable candidate and baseline cohorts.

## `sq factory traces rollout inspect`

`sq factory traces rollout inspect [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory traces rollout prepare`

`sq factory traces rollout prepare [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--plan TEXT` | Plan id [required] |
| `--candidate TEXT` | Candidate [required] |
| `--receipt TEXT` | Receipt [required] |
| `--cap INTEGER RANGE` | Call limit [default: 3, 1&lt;=x&lt;=10] |
| `--failure-limit INTEGER RANGE` | Failure limit [default: 1, 1&lt;=x&lt;=10] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory traces rollout queue`

`sq factory traces rollout queue [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--task TEXT` | Task for the new WorkOrder |
| `--request-id TEXT` | Request id [required] |
| `--cohort [baseline, candidate]` | Cohort [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory traces rollout rollback`

`sq factory traces rollout rollback [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--reason TEXT` | Reason to record with the decision [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory traces send`

`sq factory traces send [OPTIONS] DELIVERY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--credential-env TEXT` | Environment variable containing a destination token or secret key |
| `--public-key-env TEXT` | Environment variable containing a Langfuse public key |

## `sq factory traces show`

`sq factory traces show [OPTIONS] RUN`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--after INTEGER RANGE` | After [default: 0, x&gt;=0] |
| `--limit INTEGER RANGE` | Limit [default: 250, 1&lt;=x&lt;=1000] |

## `sq factory traces withdraw-case`

`sq factory traces withdraw-case [OPTIONS] IDENTITY`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--digest TEXT` | Expected digest [required] |
| `--reason TEXT` | Reason to record with the decision [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory trial`

`sq factory trial [OPTIONS] GOAL`

Compile the saved Factory for GOAL and queue one WorkOrder without running agents.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--request-id TEXT` | Stable intake id, reuse it when retrying |
| `--actor TEXT` | Local audit attribution [default: cli] |
| `--origin [idea, conversation, tracker, failure, customer]` | Where this work came from [default: idea] |
| `--origin-locator TEXT` | Link or id for the origin |
| `--origin-note TEXT` | Pasted context for the origin |
| `--json` | Emit JSON |

## `sq factory validate`

`sq factory validate [OPTIONS]`

Validate a definition and its components without model calls or writes.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--spec TEXT` | Factory file, relative to the project [default: .superqode/factory.yaml] |
| `--json` | Emit JSON |

## `sq factory verifier`

`sq factory verifier [OPTIONS] COMMAND [ARGS]...`

Draft and explicitly save project-specific protected acceptance probes.

## `sq factory verifier draft`

`sq factory verifier draft [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--checks TEXT` | Project-relative JSON map of check names to probe manifests [required] |

## `sq factory verifier generate`

`sq factory verifier generate [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--description TEXT` | Description [required] |
| `--provider TEXT` | Model provider [required] |
| `--model TEXT` | Model identifier [required] |
| `--live` | Authorize one drafting-model request, no probe execution |

## `sq factory verifier install`

`sq factory verifier install [OPTIONS]`

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--proposal TEXT` | Project-relative reviewed verifier proposal JSON [required] |
| `--digest TEXT` | Expected digest [required] |
| `--confirm` | Confirm the reviewed operation |

## `sq factory verify`

`sq factory verify [OPTIONS] WORK_ORDER_ID`

Run protected deterministic acceptance, never approve or release software.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--execute` | Authorize bounded application probe execution |
| `--timeout INTEGER RANGE` | Timeout [default: 120, 1&lt;=x&lt;=300] |
| `--repeats INTEGER RANGE` | Run each acceptance case this many times (default: release_gauge.repeats or 1). [1&lt;=x&lt;=5] |

## `sq factory worker`

`sq factory worker [OPTIONS] WORK_ORDER_ID`

Execute through existing durable workers, pending human gates remain paused.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project root, resolution stays inside this directory [default: .] |
| `--live` | Authorize agent execution, including possible provider charges |
| `--id TEXT` | Identifier of the selected resource [default: factory-worker] |
| `--concurrency INTEGER RANGE` | Concurrency [default: 1, 1&lt;=x&lt;=64] |
| `--once / --follow` | Drain ready work, or keep waiting for more work [default: once] |

## `sq factory workflow`

`sq factory workflow [OPTIONS] COMMAND [ARGS]...`

Inspect and edit your repo-baked custom Factory workflow stages.

## `sq factory workflow add-stage`

`sq factory workflow add-stage [OPTIONS] STAGE_ID`

Add a custom stage to .superqode/factory.yaml and validate the workflow.

| Option | Purpose or constraint |
| --- | --- |
| `--role TEXT` | Custom or built-in stage role (e.g. triage, security-review, implement) [required] |
| `--goal TEXT` | Instruction goal for this stage [required] |
| `--mode [read_only, write, review, test]` | Optional explicit execution mode overriding role inference |
| `--harness TEXT` | Harness binding id from inference.harnesses [default: coder] |
| `--after TEXT` | Comma-separated upstream stage IDs |
| `--gate / --no-gate` | Require human approval at this stage [default: no-gate] |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory workflow archetype`

`sq factory workflow archetype [OPTIONS] {amp-ship-fast, warp-issue-to-pr, parallel-review-qa, kiro-full-loop}`

Apply a ready-to-customize industry workflow archetype to .superqode/factory.yaml.

| Option | Purpose or constraint |
| --- | --- |
| `--model TEXT` | Override frontier model for all harnesses |
| `--owner TEXT` | Accountable owner for Ship/Show direct-to-main delivery |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory workflow connect`

`sq factory workflow connect [OPTIONS] STAGE_ID`

Connect STAGE_ID to run after an upstream stage (with cycle checking).

| Option | Purpose or constraint |
| --- | --- |
| `--after TEXT` | Upstream stage ID that must finish first [required] |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory workflow remove-stage`

`sq factory workflow remove-stage [OPTIONS] STAGE_ID`

Remove a stage from .superqode/factory.yaml (fails if other stages depend on it).

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory workflow set-gate`

`sq factory workflow set-gate [OPTIONS] STAGE_ID`

Enable or disable a human approval gate on STAGE_ID.

| Option | Purpose or constraint |
| --- | --- |
| `--on / --off` | Enable or disable human gate [default: on] |
| `--project DIRECTORY` | Project directory [default: .] |

## `sq factory workflow show`

`sq factory workflow show [OPTIONS]`

Show the current workflow stages, roles, dependencies, and human gates.

| Option | Purpose or constraint |
| --- | --- |
| `--project DIRECTORY` | Project directory [default: .] |
| `--json` | Emit JSON |

## `sq factory workflows`

`sq factory workflows [OPTIONS]`

List built-in factory workflows and the stages each one runs.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |
