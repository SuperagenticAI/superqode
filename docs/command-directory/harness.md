# Harnesses CLI options

Place each option after the command that lists it. In usage lines, brackets mark optional arguments. In option tables, a bracketed list gives the allowed values. Use `--help` at any level for installed defaults.

## `sq harness`

`sq harness [OPTIONS] COMMAND [ARGS]...`

Create, validate, and run SuperQode harness specs.

## `sq harness atif-recover`

`sq harness atif-recover [OPTIONS] SOURCE TARGET`

Consolidate complete v2 event lines offline without replaying actions.

## `sq harness audit-candidate`

`sq harness audit-candidate [OPTIONS]`

Audit a candidate HarnessSpec before accepting it.

| Option | Purpose or constraint |
| --- | --- |
| `--base PATH` | Base spec [required] |
| `--candidate PATH` | Candidate spec [required] |
| `--tasks PATH` | Tasks path |
| `--eval-result FILE` | Candidate `harness eval --json` result for held-in/held-out gates. Repeatable. |
| `--surfaces TEXT` | Comma-separated editable surfaces |
| `--protected-surfaces TEXT` | Comma-separated protected surfaces |
| `--max-candidate-edits INTEGER` | Max candidate edits |
| `--ledger PATH` | Ledger path [default: .superqode/self-improve/candidates.jsonl] |
| `--require-heldout` | Require a passing held-out eval gate |
| `--allow-protected-changes` | Do not reject solely because protected surfaces changed |
| `--allow-ungated` | Allow apply decisions without eval gates |
| `--record` | Append the audit decision to the candidate ledger |
| `--notes TEXT` | Notes to store when --record is used |
| `--json` | Emit JSON |

## `sq harness auto-bench`

`sq harness auto-bench [OPTIONS]`

Probe a model-backed harness and recommend next settings.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--tasks PATH` | Tasks path |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--live` | Call the configured model endpoint |
| `--json` | Emit JSON |

## `sq harness bench`

`sq harness bench [OPTIONS]`

Run a fixed-model, multi-harness reproducibility benchmark.

| Option | Purpose or constraint |
| --- | --- |
| `--manifest FILE` | Manifest path [required] |
| `--output DIRECTORY` | New directory for manifest, raw runs, scorecard, and checksums |
| `--live / --dry-run` | Override the manifest live setting |
| `--json` | Emit JSON |

## `sq harness bench-verify`

`sq harness bench-verify [OPTIONS] OUTPUT_DIR`

Verify a HarnessBench package without executing its model calls.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness candidates`

`sq harness candidates [OPTIONS] COMMAND [ARGS]...`

Manage native self-improvement candidate attempts.

## `sq harness candidates export`

`sq harness candidates export [OPTIONS]`

Export candidate history as optimizer trace-evidence markdown.

| Option | Purpose or constraint |
| --- | --- |
| `--ledger PATH` | Ledger path [default: .superqode/self-improve/candidates.jsonl] |
| `--output PATH` | Output destination |

## `sq harness candidates list`

`sq harness candidates list [OPTIONS]`

List recorded self-improvement candidates.

| Option | Purpose or constraint |
| --- | --- |
| `--ledger PATH` | Ledger path [default: .superqode/self-improve/candidates.jsonl] |
| `--json` | Emit JSON |

## `sq harness candidates show`

`sq harness candidates show [OPTIONS] CANDIDATE_ID`

Show one recorded self-improvement candidate.

| Option | Purpose or constraint |
| --- | --- |
| `--ledger PATH` | Ledger path [default: .superqode/self-improve/candidates.jsonl] |
| `--json` | Emit JSON |

## `sq harness compile`

`sq harness compile [OPTIONS]`

Print the effective HarnessSpec and resolved runtime policy.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--provider TEXT` | Provider used to resolve model policy |
| `--model TEXT` | Model used to resolve model policy |
| `--json` | Emit JSON |

## `sq harness current`

`sq harness current [OPTIONS]`

Show the effective harness for the current project.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness decision`

`sq harness decision [OPTIONS]`

Evaluate a decision pack using your selected provider's API key.

| Option | Purpose or constraint |
| --- | --- |
| `--provider [typesafe, google, openai]` | Model provider [default: typesafe] |
| `--model TEXT` | Model identifier |
| `--pack TEXT` | Pack [default: factory_route] |
| `-p, --prompt TEXT` | Text or JSON state. This explicit command makes a metered decision request. [required] |
| `--timeout-ms INTEGER RANGE` | Timeout ms [default: 5000, 1&lt;=x&lt;=60000] |
| `--record-dir DIRECTORY` | Opt in to private, redacted API records, including failures and retries |

## `sq harness decision-providers`

`sq harness decision-providers [OPTIONS]`

List supported decision engines without making network requests.

## `sq harness decision-report`

`sq harness decision-report [OPTIONS] TRACE_DIR`

Compare intended decisions with policy or explicit human labels (JSON).

| Option | Purpose or constraint |
| --- | --- |
| `--reference [policyAction, humanAction]` | Reference [default: policyAction] |
| `--allow-confidence FLOAT RANGE` | Recompose recorded answers at this confidence threshold, repeat to compare. [0&lt;=x&lt;=1] |

## `sq harness diff`

`sq harness diff [OPTIONS] LEFT RIGHT`

Show policy, tool, and agent differences between two HarnessSpecs.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness doctor`

`sq harness doctor [OPTIONS]`

Diagnose a harness spec before running it.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--runtime TEXT` | Override runtime or backend |
| `--sandbox TEXT` | Override sandbox backend |
| `--store PATH` | Override harness event store directory |
| `--json` | Emit JSON |

## `sq harness drain`

`sq harness drain [OPTIONS]`

Execute pending durable inputs for one harness session.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--session TEXT` | Harness session id to drain [required] |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--limit INTEGER` | Maximum inputs to drain [default: 1] |
| `--owner-id TEXT` | Drain worker owner id |
| `--lease-seconds INTEGER` | Claim lease duration [default: 300] |
| `--json` | Emit JSON |

## `sq harness drift`

`sq harness drift [OPTIONS]`

Check whether a harness does what its spec declares.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--json` | Emit JSON |
| `--require-complete` | Exit 2 when static verification is incomplete |

## `sq harness eval`

`sq harness eval [OPTIONS]`

Run a HarnessSpec eval scorecard across tasks and variants.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required]. Repeatable. |
| `--tasks PATH` | Tasks path [required] |
| `--variant PATH` | Variant paths. Repeatable. |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--split [all, held-in, held-out]` | Run all tasks, held-in tasks, or held-out tasks [default: all] |
| `--live` | Execute tasks against the model endpoint |
| `--allow-regressions` | Do not fail when a variant regresses a task the baseline solved (seesaw gate) |
| `--json` | Emit JSON |
| `--recovery-store PATH` | Checkpoint live evaluation cases in a WorkOrder SQLite store |

## `sq harness eval-packs`

`sq harness eval-packs [OPTIONS] [PACK]`

List bundled HarnessSpec eval packs, or show one pack path.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness events`

`sq harness events [OPTIONS] RUN_ID`

Show normalized events for a harness run.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--after INTEGER` | First event index [default: 0] |
| `--json` | Emit JSON |

## `sq harness evidence`

`sq harness evidence [OPTIONS] RUN_ID`

Show a readable evidence report for a harness run.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--json` | Emit JSON |

## `sq harness explain`

`sq harness explain [OPTIONS]`

Explain in plain English what a harness lets the model do, and why.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--provider TEXT` | Provider used to resolve model policy |
| `--model TEXT` | Model used to resolve model policy |
| `--json` | Emit JSON |

## `sq harness fork`

`sq harness fork [OPTIONS] RUN_ID`

Fork a persisted harness run by copying its event prefix.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--after INTEGER` | Copy events through this event index |
| `--session TEXT` | Session id for the forked run |
| `--json` | Emit JSON |

## `sq harness graph`

`sq harness graph [OPTIONS] [RUN_ID]`

Show a planned HarnessSpec graph or persisted event graph for a run.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--json` | Emit JSON |

## `sq harness import-agent`

`sq harness import-agent [OPTIONS] AGENT_YAML`

Compile a concise SuperQode agent.yaml into a HarnessSpec.

| Option | Purpose or constraint |
| --- | --- |
| `-o, --output PATH` | Harness spec file to write [default: harness.yaml] |
| `--name TEXT` | Override the generated HarnessSpec name |
| `--force` | Overwrite an existing spec file |

## `sq harness import-omnigent`

`sq harness import-omnigent [OPTIONS] AGENT_YAML`

Convert an Omnigent agent.yaml into a SuperQode HarnessSpec.

| Option | Purpose or constraint |
| --- | --- |
| `-o, --output PATH` | Harness spec file to write [default: harness.yaml] |
| `--name TEXT` | Override the generated HarnessSpec name |
| `--force` | Overwrite an existing spec file |

## `sq harness improve`

`sq harness improve [OPTIONS]`

Improve a HarnessSpec using mined failures, logbook memory, and regression gates.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--tasks PATH` | Tasks path [required] |
| `--from-failures FILE` | Failure report from `harness mine-failures`. Repeatable. |
| `--logbook-dir DIRECTORY` | Logbook dir [default: .superqode/self-improve/logbook] |
| `--candidate-ledger PATH` | JSONL ledger for accepted and rejected harness candidates [default: .superqode/self-improve/candidates.jsonl] |
| `--surfaces TEXT` | Comma-separated harness surfaces the optimizer may edit |
| `--protected-surfaces TEXT` | Comma-separated surfaces requiring explicit human review |
| `--project-dir PATH` | Self-improvement meta-harness project directory to create |
| `--backend TEXT` | Meta-harness backend [default: fake] |
| `--budget INTEGER` | Proposal budget [default: 1] |
| `--run-name TEXT` | Run name [default: superqode-improve] |
| `--metaharness-bin TEXT` | Metaharness bin [default: metaharness] |
| `--export-only` | Only create the meta-harness project |
| `--apply` | Apply the best candidate harness.yaml |
| `--allow-protected-changes` | Allow audited protected-surface changes during --apply |
| `--allow-ungated-apply` | Allow --apply without a passing held-out eval gate |
| `--output PATH` | Where --apply writes the improved spec (default: --spec path) |
| `--force` | Overwrite project dir or output spec when needed |
| `--trace-evidence PATH` | Trace evidence |
| `--test-result FILE` | Previous `harness test --json` output to include as trace evidence. Repeatable. |
| `--eval-result FILE` | Previous `harness eval --json` output to include as trace evidence. Repeatable. |
| `--objective TEXT` | Override the meta-harness objective |
| `--hosted` | Pass --hosted to metaharness backends that support it |
| `--oss` | Pass --oss to metaharness backends that support it |
| `--local-provider [ollama, lmstudio]` | Local provider |
| `--model TEXT` | Model identifier |
| `--proposal-timeout FLOAT` | Time limit for a proposal |
| `--search-mode [hill-climb, frontier]` | Search mode [default: hill-climb] |
| `--proposal-batch-size INTEGER` | Proposals per batch [default: 1] |
| `--selection-policy [single, pareto]` | Selection policy [default: single] |
| `--json` | Emit JSON |

## `sq harness inbox`

`sq harness inbox [OPTIONS] COMMAND [ARGS]...`

Manage durable harness session inputs.

## `sq harness inbox add`

`sq harness inbox add [OPTIONS]`

Admit a prompt to a durable harness session inbox.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--session TEXT` | Harness session id [required] |
| `--prompt TEXT` | Prompt to admit [required] |
| `--delivery [queue, steer, admit-only]` | How the input should be delivered by a future drain [default: queue] |
| `--id TEXT` | Stable input id for exact retry |
| `--json` | Emit JSON |

## `sq harness inbox list`

`sq harness inbox list [OPTIONS]`

List durable harness session inputs.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--session TEXT` | Filter by harness session id |
| `--status [pending, running, done, failed]` | Filter by input status |
| `--json` | Emit JSON |

## `sq harness inbox recover`

`sq harness inbox recover [OPTIONS]`

Recover stale running inbox inputs back to pending.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--session TEXT` | Filter by harness session id |
| `--stale-after INTEGER` | Recover running inputs older than this many seconds [default: 300] |
| `--json` | Emit JSON |

## `sq harness init`

`sq harness init [OPTIONS] [NAME]`

Scaffold a harness spec and local agent directories.

| Option | Purpose or constraint |
| --- | --- |
| `-t, --template [silicon, strands, core, systemone, workbench, coding, benchmark-coding, no-tool, pipy, codegem, rlm, prime-agent-python, tau, uhp, deepseek-harness, deepagents]` | Built-in template name [default: coding] |
| `-o, --output PATH` | Harness spec file to write [default: harness.yaml] |
| `--preset [single, plan-implement-review, fix-and-verify, parallel-review, security-review, release-check, router, evaluator-optimizer]` | Apply a workflow preset to the generated HarnessSpec |
| `--force` | Overwrite an existing spec file |
| `--minimal` | Write a small spec that inherits from the selected template |

## `sq harness inspect`

`sq harness inspect [OPTIONS]`

Inspect a HarnessSpec and backend capability compatibility.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--runtime TEXT` | Override runtime or backend |
| `--sandbox TEXT` | Override sandbox backend |
| `--json` | Emit JSON |

## `sq harness list`

`sq harness list [OPTIONS]`

List built-in, file, registry, and installed Python harnesses.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |
| `--recommended` | Show the curated picker view instead of the complete compatibility catalog |

## `sq harness list-backends`

`sq harness list-backends [OPTIONS]`

List available harness runtime backends.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness list-templates`

`sq harness list-templates [OPTIONS]`

List built-in harness templates.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness logbook`

`sq harness logbook [OPTIONS] COMMAND [ARGS]...`

Manage the file-backed self-improvement logbook.

## `sq harness logbook export`

`sq harness logbook export [OPTIONS]`

Export the logbook as optimizer trace-evidence markdown.

| Option | Purpose or constraint |
| --- | --- |
| `--dir DIRECTORY` | Logbook dir [default: .superqode/self-improve/logbook] |
| `--output PATH` | Write markdown evidence to this file instead of stdout |

## `sq harness logbook prune`

`sq harness logbook prune [OPTIONS]`

Prune stale or low-confidence self-improvement memory.

| Option | Purpose or constraint |
| --- | --- |
| `--dir DIRECTORY` | Logbook dir [default: .superqode/self-improve/logbook] |
| `--min-count INTEGER` | Min count [default: 1] |
| `--max-patterns INTEGER` | Max patterns |
| `--keep-status TEXT` | Status to retain, repeatable [default: active, pinned] |
| `--dry-run` | Report pruning without writing |
| `--json` | Emit JSON |

## `sq harness logbook show`

`sq harness logbook show [OPTIONS]`

Show the self-improvement logbook.

| Option | Purpose or constraint |
| --- | --- |
| `--dir DIRECTORY` | Logbook dir [default: .superqode/self-improve/logbook] |
| `--json` | Emit JSON |

## `sq harness logbook update`

`sq harness logbook update [OPTIONS]`

Merge mined failures into the self-improvement logbook.

| Option | Purpose or constraint |
| --- | --- |
| `--from-failures FILE` | Failure report from `harness mine-failures`. Repeatable. |
| `--dir DIRECTORY` | Logbook dir [default: .superqode/self-improve/logbook] |
| `--json` | Emit JSON |

## `sq harness mine-failures`

`sq harness mine-failures [OPTIONS]`

Mine structured failure records from harness test/eval JSON outputs.

| Option | Purpose or constraint |
| --- | --- |
| `--test-result FILE` | Previous `harness test --json` output to mine. Repeatable. |
| `--eval-result FILE` | Previous `harness eval --json` output to mine. Repeatable. |
| `--harbor-run PATH` | Harbor/Terminal-Bench style run JSON, JSONL, or directory to mine. Repeatable. |
| `--output PATH` | Output destination [default: .superqode/self-improve/failures.json] |
| `--json` | Emit JSON |

## `sq harness observability`

`sq harness observability [OPTIONS] COMMAND [ARGS]...`

Inspect and export harness observability artifacts.

## `sq harness observability export`

`sq harness observability export [OPTIONS] RUN_ID`

Export a harness run tree to local JSONL and optional configured sinks.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--output PATH` | Output directory for JSON/JSONL observability artifacts |
| `--json` | Emit JSON |
| `--otlp-json` | Print metadata-only OTLP JSON without sending it |

## `sq harness observability status`

`sq harness observability status [OPTIONS]`

Show local and optional external observability sink status.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification |
| `--json` | Emit JSON |

## `sq harness optimize`

`sq harness optimize [OPTIONS]`

Optimize a HarnessSpec through an optional meta-harness project.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--tasks PATH` | Tasks path [required] |
| `--project-dir PATH` | Meta-harness project directory to create |
| `--backend TEXT` | Meta-harness backend [default: fake] |
| `--budget INTEGER` | Proposal budget [default: 1] |
| `--run-name TEXT` | Run name [default: superqode-optimize] |
| `--metaharness-bin TEXT` | Metaharness bin [default: metaharness] |
| `--export-only` | Only create the meta-harness project |
| `--apply` | Apply the best candidate harness.yaml |
| `--output PATH` | Where --apply writes the optimized spec (default: --spec path) |
| `--force` | Overwrite project dir or output spec when needed |
| `--trace-evidence PATH` | Trace evidence |
| `--test-result FILE` | Previous `harness test --json` output to include as trace evidence. Repeatable. |
| `--eval-result FILE` | Previous `harness eval --json` output to include as trace evidence. Repeatable. |
| `--objective TEXT` | Override the meta-harness objective |
| `--hosted` | Pass --hosted to metaharness backends that support it |
| `--oss` | Pass --oss to metaharness backends that support it |
| `--local-provider [ollama, lmstudio]` | Local provider |
| `--model TEXT` | Model identifier |
| `--proposal-timeout FLOAT` | Time limit for a proposal |
| `--search-mode [hill-climb, frontier]` | Search mode [default: hill-climb] |
| `--proposal-batch-size INTEGER` | Proposals per batch [default: 1] |
| `--selection-policy [single, pareto]` | Selection policy [default: single] |
| `--json` | Emit JSON |

## `sq harness optimize-inspect`

`sq harness optimize-inspect [OPTIONS] RUN_DIR`

Inspect a meta-harness optimization run summary.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness optimize-ledger`

`sq harness optimize-ledger [OPTIONS] RUN_DIR`

Show the candidate ledger from a meta-harness optimization run.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness optimize-omni`

`sq harness optimize-omni [OPTIONS]`

Optimize a complete HarnessSpec with GEPA's guarded Omni pipeline.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--tasks PATH` | Tasks path [required] |
| `--output PATH` | Directory for staged HarnessSpec optimization artifacts |
| `--engine [gepa, autoresearch, gepa-meta-harness, omni]` | Select the local inference engine [default: omni] |
| `--continuation-engine [gepa, autoresearch, gepa-meta-harness]` | Continuation engine [default: gepa] |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Runtime identifier |
| `--working-dir DIRECTORY` | Working directory for this operation [default: .] |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--reflection-lm TEXT` | Reflection lm [default: openai/gpt-5.1] |
| `--optimizer-model TEXT` | Optimizer model [default: claude-sonnet-4-6] |
| `--optimizer-effort TEXT` | Optimizer effort |
| `--max-evals INTEGER` | Max evals [default: 20] |
| `--explore-max-evals INTEGER` | Explore max evals |
| `--max-token-cost FLOAT` | Max token cost |
| `--max-workers INTEGER` | Max workers [default: 1] |
| `--agent-sandbox / --no-agent-sandbox` | Agent sandbox [default: agent-sandbox] |
| `--live` | Execute real HarnessSpec eval rollouts |
| `--force` | Override the default safeguard for this operation |
| `--json` | Return machine-readable JSON |

## `sq harness promote`

`sq harness promote [OPTIONS] COMMAND [ARGS]...`

Stage, canary, activate, inspect, or roll back HarnessSpecs.

## `sq harness promote activate`

`sq harness promote activate [OPTIONS] CANDIDATE_ID`

Activate only after live held-out evidence and contextual policy approval.

| Option | Purpose or constraint |
| --- | --- |
| `--evidence FILE` | Live held-out HarnessBench scorecard [required]. Repeatable. |
| `--registry PATH` | Registry location [default: .superqode/harnesses/promotions.jsonl] |
| `--repo DIRECTORY` | Repo [default: .] |
| `--actor TEXT` | Actor [required] |
| `--reason TEXT` | Reason to record with the decision |
| `--json` | Emit JSON |

## `sq harness promote canary`

`sq harness promote canary [OPTIONS] CANDIDATE_ID`

Route a deterministic percentage of WorkOrders to the candidate.

| Option | Purpose or constraint |
| --- | --- |
| `--percent INTEGER RANGE` | Percent [1&lt;=x&lt;=99, required] |
| `--registry PATH` | Registry location [default: .superqode/harnesses/promotions.jsonl] |
| `--actor TEXT` | Actor [required] |
| `--reason TEXT` | Reason to record with the decision |
| `--json` | Emit JSON |

## `sq harness promote rollback`

`sq harness promote rollback [OPTIONS] CANDIDATE_ID`

Stop a canary or restore the verified pre-promotion snapshot.

| Option | Purpose or constraint |
| --- | --- |
| `--registry PATH` | Registry location [default: .superqode/harnesses/promotions.jsonl] |
| `--actor TEXT` | Actor [required] |
| `--reason TEXT` | Reason to record with the decision [required] |
| `--json` | Emit JSON |

## `sq harness promote select`

`sq harness promote select [OPTIONS] BASE_SPEC`

Explain deterministic canary selection for a routing key.

| Option | Purpose or constraint |
| --- | --- |
| `--key TEXT` | Stable WorkOrder/session routing key [required] |
| `--registry PATH` | Registry location [default: .superqode/harnesses/promotions.jsonl] |
| `--json` | Emit JSON |

## `sq harness promote stage`

`sq harness promote stage [OPTIONS]`

Require audit and held-out gates, then stage a rollback-safe candidate.

| Option | Purpose or constraint |
| --- | --- |
| `--base FILE` | Base [required] |
| `--candidate FILE` | Candidate [required] |
| `--tasks FILE` | Tasks [required] |
| `--eval-result FILE` | Eval results [required]. Repeatable. |
| `--ledger PATH` | Ledger [default: .superqode/self-improve/candidates.jsonl] |
| `--registry PATH` | Registry location [default: .superqode/harnesses/promotions.jsonl] |
| `--actor TEXT` | Actor [required] |
| `--reason TEXT` | Reason to record with the decision |
| `--json` | Emit JSON |

## `sq harness promote status`

`sq harness promote status [OPTIONS] CANDIDATE_ID`

Show current promotion state and its append-only history.

| Option | Purpose or constraint |
| --- | --- |
| `--registry PATH` | Registry location [default: .superqode/harnesses/promotions.jsonl] |
| `--json` | Emit JSON |

## `sq harness protocol`

`sq harness protocol [OPTIONS] COMMAND [ARGS]...`

Inspect and validate the Harness Protocol v1 control plane.

## `sq harness protocol conformance`

`sq harness protocol conformance [OPTIONS] [HARNESS_ID]`

Check the reference adapter or a named installed harness.

| Option | Purpose or constraint |
| --- | --- |
| `--provider TEXT` | Model provider [default: conformance] |
| `--model TEXT` | Model identifier [default: deterministic] |
| `--working-dir DIRECTORY` | Working directory for this operation [default: .] |
| `--json` | Emit JSON |

## `sq harness protocol describe`

`sq harness protocol describe [OPTIONS] [ADAPTER_ID]`

Describe the protocol or one of its reference adapter types.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness protocol list`

`sq harness protocol list [OPTIONS]`

List built-in and installed Python harnesses.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness refine`

`sq harness refine [OPTIONS] [COMMAND] [ARGS]...`

Refine a task harness, inspect/cancel/resume/apply saved jobs with subcommands.

| Option | Purpose or constraint |
| --- | --- |
| `--spec TEXT` | Harness name or YAML path [default: codegem] |
| `--task-file FILE` | Task file |
| `--prompt TEXT` | Task text instead of --task-file |
| `--source DIRECTORY` | Source [default: .] |
| `--output PATH` | Output destination |
| `--provider TEXT` | Model provider [default: ollama] |
| `--model TEXT` | Explicit solver/editor model, or the harness primary model |
| `--method [harness2]` | Refinement method [default: harness2] |
| `--mode [parallel, sequential]` | Mode |
| `--k INTEGER RANGE` | K [1&lt;=x&lt;=4] |
| `--max-parallel INTEGER RANGE` | Max parallel [1&lt;=x&lt;=4] |
| `--max-seconds FLOAT RANGE` | Max seconds [x&gt;=0.1] |
| `--max-sessions INTEGER RANGE` | Max sessions [x&gt;=1] |
| `--max-turns INTEGER RANGE` | Max turns [1&lt;=x&lt;=128] |
| `--max-output-tokens INTEGER RANGE` | Max output tokens [128&lt;=x&lt;=32768] |
| `--check TEXT` | Explicit public check command, parsed as argv without a shell. Repeatable. |
| `--protect TEXT` | Relative source file the solver must not change. Repeatable. |
| `--dry-run` | Preview the operation |
| `--json` | Return machine-readable JSON |

## `sq harness refine apply`

`sq harness refine apply [OPTIONS] OUTPUT`

Explicitly apply the checked patch to its unchanged original source.

## `sq harness refine cancel`

`sq harness refine cancel [OPTIONS] OUTPUT`

## `sq harness refine inspect`

`sq harness refine inspect [OPTIONS] OUTPUT`

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Return machine-readable JSON |

## `sq harness refine resume`

`sq harness refine resume [OPTIONS] OUTPUT`

| Option | Purpose or constraint |
| --- | --- |
| `--retry-interrupted` | Retry only after reconciling uncertain prior tool effects |
| `--max-seconds FLOAT RANGE` | Max seconds [default: 900, x&gt;=0.1] |
| `--max-sessions INTEGER RANGE` | Max sessions [default: 64, x&gt;=1] |
| `--json` | Return machine-readable JSON |

## `sq harness registry`

`sq harness registry [OPTIONS] COMMAND [ARGS]...`

Publish, list, and install local HarnessSpec registry entries.

## `sq harness registry install`

`sq harness registry install [OPTIONS] NAME`

Install a local registry HarnessSpec into this project.

| Option | Purpose or constraint |
| --- | --- |
| `-o, --output PATH` | Output destination [default: harness.yaml] |
| `--registry PATH` | Registry location |
| `--force` | Overwrite output |
| `--json` | Emit JSON |

## `sq harness registry list`

`sq harness registry list [OPTIONS]`

List local registry entries.

| Option | Purpose or constraint |
| --- | --- |
| `--registry PATH` | Registry location |
| `--json` | Emit JSON |

## `sq harness registry publish`

`sq harness registry publish [OPTIONS] SPEC_PATH`

Publish a validated HarnessSpec to the local registry.

| Option | Purpose or constraint |
| --- | --- |
| `--name TEXT` | Registry entry name |
| `--registry PATH` | Registry location |
| `--force` | Replace an existing registry entry |
| `--json` | Emit JSON |

## `sq harness replay`

`sq harness replay [OPTIONS] RUN_ID`

Show a replay plan for a persisted harness run.

| Option | Purpose or constraint |
| --- | --- |
| `--execute` | Re-run the prompt instead of only showing the replay plan |
| `--spec PATH` | Path to the specification |
| `--prompt TEXT` | Exact prompt to replay when the run did not store one |
| `--provider TEXT` | Provider override for --execute |
| `--model TEXT` | Model override for --execute |
| `--runtime TEXT` | Runtime override for --execute |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--json` | Emit JSON |

## `sq harness run`

`sq harness run [OPTIONS] [REFERENCE] [TASK]`

Run a HarnessSpec or installed Python harness.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification |
| `-p, --prompt TEXT` | Prompt to run |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--decision-provider [typesafe, google, openai]` | SystemOne decision engine, independent of the coding provider. New selections use shadow mode. |
| `--decision-model TEXT` | Model for the selected SystemOne decision engine |
| `--decision-mode [shadow, enforce]` | Decision mode [default: shadow] |
| `--reviewed-decision-policy` | Acknowledge evaluation of this decision provider/model policy before enforcement |
| `--session TEXT` | Reuse a harness session id |
| `--store [memory, file, sqlite]` | Override observability.run_store |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--rlm-adaptation [auto, generic]` | Use model-aware RLM tools or the generic Python interface. |
| `--rlm-boundary [host, docker, monty]` | Native RLM execution environment for this run. |
| `--rlm-max-calls INTEGER RANGE` | Shared RLM model-call ceiling for this run. [x&gt;=1] |
| `--stream` | Print normalized stream events |
| `--single-step` | Force one prompt through the harness kernel, ignoring non-single workflow topology |
| `--json` | Emit JSON |
| `--atif-v2 DIR` | Capture private ATIF v2 events and trajectories (requires superqode[atif]). |
| `--atif-messages` | Include filtered visible prompt and answer in v2. Review before sharing. |
| `--atif FILE` | Write an ATIF-v1.8 trajectory JSON file for this run |
| `--file FILE` | Upload a local file to a UHP harness (repeatable, UHP route only) |
| `--download-dir DIRECTORY` | Write UHP artifact citations into this directory after the run |

## `sq harness runs`

`sq harness runs [OPTIONS]`

List persisted harness runs.

| Option | Purpose or constraint |
| --- | --- |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--session TEXT` | Filter by session id |
| `--json` | Emit JSON |

## `sq harness show`

`sq harness show [OPTIONS] REFERENCE`

Show one selectable harness by name or spec path.

| Option | Purpose or constraint |
| --- | --- |
| `--json` | Emit JSON |

## `sq harness strands`

`sq harness strands [OPTIONS] COMMAND [ARGS]...`

Install or check the separate Strands harness environment.

## `sq harness strands doctor`

`sq harness strands doctor [OPTIONS]`

Check the runtime without installing packages or calling a model.

| Option | Purpose or constraint |
| --- | --- |
| `--python PATH` | Interpreter |

## `sq harness strands setup`

`sq harness strands setup [OPTIONS]`

Explicitly install the pinned Strands runtime using uv.

| Option | Purpose or constraint |
| --- | --- |
| `--python PATH` | Python in a separate virtual environment |

## `sq harness test`

`sq harness test [OPTIONS] [SPEC_ARG]`

Run a fast HarnessSpec smoke test with a failure digest.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Harness spec file |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--prompt TEXT` | Prompt [default: Reply with exactly: superqode harness ok] |
| `--live` | Actually call the configured model endpoint |
| `--json` | Emit JSON |

## `sq harness tune`

`sq harness tune [OPTIONS]`

Improve SystemOne decisions from examples you review.

| Option | Purpose or constraint |
| --- | --- |
| `--decision-provider [typesafe, google, openai]` | Decision provider |
| `--decision-model TEXT` | Decision model |
| `--setup` | Install tested tuning support into SuperQode's Python environment, makes no model calls. |
| `--spec FILE` | Path to the specification |
| `--pack TEXT` | Built-in pack ID or pack file. [default: factory_route] |
| `--data FILE` | Data |
| `--input TEXT` | Input column in the example file. [default: state] |
| `--label TEXT` | Expected-answer column, empty values are reviewed interactively. [default: label] |
| `--demo` | Use a small synthetic routing dataset (live experiment, not a benchmark). |
| `--resume DIRECTORY` | Resume annotation or inspect a completed experiment. |
| `--output PATH` | Output destination |
| `--reflection-lm TEXT` | Optional provider/model override, configured API providers are detected. |
| `--max-evals INTEGER RANGE` | Max evals [default: 120, x&gt;=1] |
| `--max-reflection-cost FLOAT RANGE` | Max reflection cost [default: 2.0, 0&lt;x&lt;=1000] |
| `--seed INTEGER` | Seed [default: 0] |
| `--batch-size INTEGER RANGE` | Examples to review per active-learning round. [default: 5, 2&lt;=x&lt;=20] |
| `--accept` | Accept a pending candidate. |
| `--reject` | Reject a pending candidate. |
| `--experimental` | Allow --accept before the candidate has enough evidence to be verified. |
| `--live` | Start model calls without the interactive start prompt. |
| `--json` | Machine-readable result, requires labeled examples and --live for new runs. |

## `sq harness use`

`sq harness use [OPTIONS] REFERENCE`

Set the project's default harness.

| Option | Purpose or constraint |
| --- | --- |
| `--config PATH` | Project configuration to update [default: superqode.yaml] |

## `sq harness validate`

`sq harness validate [OPTIONS] [SPEC_ARG]`

Validate a harness spec file.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Harness spec file |
| `--json` | Emit JSON |
| `--schema` | Emit HarnessSpec JSON Schema |

## `sq harness wizard`

`sq harness wizard [OPTIONS]`

Build a harness.yaml interactively (no hand-editing YAML required).

| Option | Purpose or constraint |
| --- | --- |
| `-o, --output PATH` | Harness spec file to write [default: harness.yaml] |
| `--force` | Overwrite an existing spec file |

## `sq harness worker`

`sq harness worker [OPTIONS]`

Run a durable harness inbox worker.

| Option | Purpose or constraint |
| --- | --- |
| `--spec PATH` | Path to the specification [required] |
| `--session TEXT` | Harness session id to drain [required] |
| `--provider TEXT` | Model provider [default: openai] |
| `--model TEXT` | Model identifier [default: gpt-4o-mini] |
| `--runtime TEXT` | Override runtime or backend |
| `--working-dir DIRECTORY` | Working directory for this operation |
| `--sandbox TEXT` | Sandbox backend [default: local] |
| `--store PATH` | Harness store directory [default: .superqode/sessions] |
| `--owner-id TEXT` | Worker owner id |
| `--lease-seconds INTEGER` | Claim lease duration [default: 300] |
| `--concurrency INTEGER` | Concurrent worker loops [default: 1] |
| `--poll-seconds FLOAT` | Idle poll delay [default: 2.0] |
| `--max-runs INTEGER` | Stop after this many claimed inputs |
| `--once` | Exit when no pending input is available |
| `--recover-stale / --no-recover-stale` | Recover stale [default: recover-stale] |
| `--stale-after INTEGER` | Recover running inputs older than this many seconds on startup [default: 300] |
| `--json` | Emit JSON when the worker exits |
