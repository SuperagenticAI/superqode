# Local workflows with SuperQode

Open a Git repository on your Mac. **Threads** starts with a prompt if a connection is ready. Use **What can I build with SuperQode?** for examples. The existing feature switcher keeps both Studios, Superagents, Quorum and Local AI in reach.

- **Harness Studio** lets you inspect the Core, WorkBench, PiPy and RLM definitions, test a sample or start a draft. Inspect the model and tool requirements before running a sample. A sample can use your selected provider.
- **Factory Studio** opens a guided demo and templates. Review the generated definition, checks and model choices before saving your own version.
- **Quorum** offers **Review current changes** for an existing diff and **Run a task together** for a new assignment. These have different inputs. A new build starts from a committed Git base. Pending edits stay in your checkout.

## One task from the terminal

Use the project root. To browse examples in the TUI, open `:explore` or jump straight to `:explore quorum`, `:explore factory` or `:explore harnesses`. For the commands below, replace `sq ` with `:`, for example `:quorum workflow preview`. To access the same workflow history as a standard Mac app installation, use the same checkout and set `SUPERQODE_STATE_DIR="$HOME/Library/Application Support/SuperQode"` in the shell. An existing `SUPERQODE_STATE_ROOT` overrides this for Quorum.

~~~sh
sq quorum detect
sq quorum workflow init --builder codex --reviewers antigravity
sq quorum workflow preview --json
~~~

Choose installed agents you have signed into. Preview checks available routes, minimum first-pass calls, the base, enabled verification layers and the local test seal. Exit code 2 means a route, budget, build base or check needs attention. A release workflow needs Build, Verify, configured checks and two independent reviewers. If you only want a review, remove Release. Fix a broken baseline before running checks. Inspect the test files before using `sq quorum seal`. Installation does not confirm login, entitlement, quota or billing. For release review, choose at least two independent reviewers and include `--include-release` during setup. Inspect `.superqode/workflow.yaml` before starting. Review provider limits, the command list in `.superqode/verify.yaml` and any test seals in a trusted checkout.

~~~sh
sq quorum workflow run --task "Prevent duplicate payments on retry and preserve the API" --strict --json
sq quorum workflow list
sq quorum workflow status RUN_ID
sq quorum workflow resume RUN_ID --strict --json
~~~

The Mac and generated YAML use sequential calls by default. To allow overlapping independent proposals and reviewer calls, turn off **Run one agent at a time** in Voting rules and limits or set `serial_reviewers: false`. The writer still works alone. Parallel calls can encounter vendor rate limits. They use the same total budget.

Replace `RUN_ID` with the saved ID. Resume only an interrupted or paused run after resolving its cause. The writer receives the original assignment and plan. Reviewers can request corrections. A failed application check can trigger another build and review within the budget. Missing tools, exhausted budgets and repeated blockers can stop the loop. If review stops after a confirmed write, resume rechecks the saved candidate and can retry review without invoking the writer again. A writer whose outcome is unknown requires inspection and a fresh run. Calls are reserved before invocation. A cancelled call can count against the budget.

**Read the receipt before applying.** Review rounds record ballots, findings and revisions. The finding ledger keeps separate entries when two reviewers report the same problem. An entry clears when that reviewer approves a later round of the same stage without repeating the issue. Separate fields describe the result.

| Field | Meaning |
| --- | --- |
| `status` | Completion, dissent or a stop requiring attention |
| `reviewed` | All configured stages met their review gates |
| `verified` | Configured QA passed for the reviewed snapshot |
| `release_ready` | An agreed build passed verification and the final release panel |
| `applied` | The candidate was copied into the live checkout |
| `apply_pending` | Apply was started. Inspect the checkout before further edits if confirmation was lost |
| `evidence_stale` | The saved verification record or evidence manifest is missing, changed or predates evidence tracking. Run a new workflow |

Run and resume normally return 0 for completion including advisory dissent. With `--strict` they require agreement, verification and release readiness if release was requested. A failed gate returns nonzero. Strict run requires QA configuration before starting. A run without automated checks may still offer manual Apply after agreement when release was not requested. Inspect this unverified diff carefully. Failed QA and dissent cannot authorize Apply.

~~~sh
sq quorum workflow apply RUN_ID --candidate EXACT_CANDIDATE_DIGEST
sq quorum workflow export RUN_ID > workflow.json
sq quorum workflow export RUN_ID --factory > proposed-factory.yaml
~~~

Use the full digest from status. Apply rechecks the source and candidate and leaves Git staging, commit, push and deployment to you. If exporting before Apply, write outside the working tree to avoid changing the source fingerprint. Workflow JSON carries reusable policy settings. Use `--config workflow.json` with preview and run. A Factory uses its own coder and supports a subset of the loop. Read differences and omissions on standard error before adopting the YAML. Approvals never transfer. Imported SuperClaw reports are evidence to inspect and cannot clear a release gate by themselves.

## Repository engineers

Open the checkout in the running local background engine. Use `sq superagent --state PATH list` for a custom engine directory.

~~~sh
sq superagent list
sq superagent attention
sq superagent preview AGENT_ID --task "Inspect the retry policy"
sq superagent draft AGENT_ID --task "Check payment retries" --check "pytest tests/test_retry.py" --minutes 10 --request-id retry-1
sq superagent start AGENT_ID --task "Inspect the retry policy" --provider ollama --model MODEL_TAG --queue --skip-memory
~~~

The **Needs you** filter groups thread approvals with links to Factory gates, proposed memories and recent Quorum decisions. Use `sq superagent attention` to list these project links.

Draft records the engineer ID and a one-attempt contract in `.superqode/workorders`. Review and start it manually through WorkOrders. Reuse the request ID only for the same submission. This link does not inject memory into a worker. Start creates an independent task with Ask permissions. Omit `--queue` to run it now. Skip memory disables SpecMem recall and learning for this turn. Existing transcripts, session history held by vendors and tool permissions are separate. Use `--include-role` on preview or start to include the current responsibility for one turn. The role is optional even with memory enabled. It cannot be combined with `--skip-memory`. After a verified build, you can explicitly save a decision with its run and candidate IDs to the active engineer or share it with the repository.

## Inference and remote access

Use **Test for Quorum** on an installed Ollama model or `sq quorum qualify-local MODEL_TAG`. The opt-in test sends a sample defect to `127.0.0.1:11434`. It downloads nothing. The returned reviewer ID is tied to the tested digest for 24 hours. Use it in `--reviewers`. Only one such seat is stored at a time. Passing this sample qualifies a read-only reviewer. It does not certify coding ability or independent model lineage.

Orchestration and history stay on your machine. Native agents can send prompts, code and evidence to their providers. Review snapshots and Git worktrees do not sandbox subprocesses or enforce offline operation. Use trusted tools and checks. Receipts can contain code and task text. Keep them private.

Optional iPhone access uses your Mac and your own Tailscale setup. Choose read-only access or grant specific capabilities under **Settings → Remote**. Superagent administration requires a custom invitation. The phone shows scoped workflow summaries. Inspect the full diff and apply on the Mac. Complex or stale Watch requests need review on the phone.
