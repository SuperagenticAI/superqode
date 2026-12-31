# Quorum & Verify Commands

## Start with one goal

On Mac, open a Git project and choose **Quorum**. Enter your goal, select **Preview team** and check the agent cards. **Manual** starts selected. **Edit team** changes the builder or reviewers and can save this team for the project. Choose **Start Quorum** when ready. For an existing diff, choose **Review changes**.

From a terminal in the checkout, run one command. Pick a builder and a different reviewer from the installed agents. Confirm only after reviewing the steps, permissions and call limit.

```bash
sq quorum start "Prevent duplicate orders on retry"
```

To stop at a free local preview, use `--preview`. For scripts, use `preview` and `run` with an explicit team. The first name is the builder.

```bash
sq quorum start "Prevent duplicate orders on retry" --team codex,claude --preview
sq quorum detect --json
sq quorum preview --goal "Prevent duplicate orders on retry" --team codex,claude
sq quorum run --goal "Prevent duplicate orders on retry" --team codex,claude --request-id checkout-1
```

Use `sq quorum workflow init --builder codex --reviewers claude` to save a CLI workflow. Omitting `--team` uses that project's `.superqode/workflow.yaml`. Existing workflow files keep their configured stages. The Mac's local team preset is separate from this file.

### Choosing steps

New teams default to Plan → Build → Verify. Select **Templates** or pass `--template` with an explicit roster or automatic selection.

| Template | What happens |
| --- | --- |
| `plan` | Independent proposals, peer challenges and a reviewed plan |
| `build` | One writer creates a separate candidate, then peers review it |
| `plan-build` | Approve the plan before building and reviewing |
| `build-test`, `plan-build-test` | Run sealed project checks after the reviewed build, without a second model assessment |
| `build-verify`, `standard` | Include a team assessment and run configured checks. Standard adds planning |
| `release` | Full sequence with two independent release reviewers and mandatory verification |

Test requires a configured, sealed SuperGauge suite. Verify can give an advisory review when tests are unavailable. Use `--strict` to require verified agreement. The results separate approval, test success and application. Approval never publishes a release. Inspect the candidate before running `sq quorum workflow apply RUN_ID --candidate DIGEST`.

For a small edit, choose **Build and review** on Mac or use `--template build`. For documentation-only changes, Quorum compares the candidate with the Git base and shares observations with reviewers. For a one-line README edit, reviewers can see the changed line number and whether the other lines stayed identical. This comparison does not count as a passing SuperGauge test.

If Build pauses after an approval, check the reviewer's notes in SuperTrace. Each reviewer must also mark the required criteria as met. If a required test is missing, add it to your project checks, review the updated test seal and start a new run.

### Two-agent planning

Select **Plan** and keep **Independent first** on Mac, or use a CLI template that includes Plan. With two coding agents, the same rule applies to manual and automatic teams. For an older saved YAML workflow, set top-level `challenge: true` with `mode: independent_parallel` on the plan stage. Check `plan_voters` in `sq quorum workflow preview --json` before starting.

1. Both agents draft in separate workspaces. Neither sees the other draft until both finish.
2. Each grades the other draft against five criteria. Both critiques reach the lead together. These grades inform the synthesis and do not authorize work.
3. Both agents independently vote on the same combined plan. Each must approve and mark correctness, scope and security, and verification as MET. At least 8 of 10 ratings must be MET. A blocker, pending rating, missing ballot or veto prevents advancement.
4. A revision requires two fresh votes. If the team runs out of rounds or calls, it pauses. Neither a chair nor an option to accept dissent can waive the two votes. Only the other agent reviews the builder’s code.

A first-round plan costs seven agent calls. A revision and two new votes add three. Plan → Build → Test needs at least nine calls with configured checks. Plan → Build → Verify needs at least thirteen. Calls are agent invocations, and token usage varies.

Expand **Peer grades** entries and the final votes to compare ratings on Mac. In CLI JSON, inspect the plan stage’s `proposals[].peer_grade` and each round’s `plan`, `plan_voters`, `ballots` and `scoring`.

### Optional automatic team

Choose **Automatic** on Mac. Pick **Local rules** or a **Recursive** planner, check **Eligible agents**, then choose **Form team and start**. This authorizes Quorum to send the task to the selected team. Choose **Preview team** to inspect or edit the roster first. The local selector makes no model calls. It prefers the first eligible writer and considers model families, available review modes and task complexity. Qualify local writers and reviewers separately in [Project Desk](desk-commands.md#use-models-already-on-this-mac). Each local role uses a distinct model digest. Review the suggestion or edit it before starting.

```bash
sq quorum form --goal "Check migration safety" --team auto --allow codex,claude,grok --json
sq quorum run --goal "Check migration safety" --team auto --allow codex,claude,grok --template plan --request-id migration-1 --json
sq quorum watch RUN_ID --jsonl
sq quorum status RUN_ID
sq quorum resume RUN_ID --json
```

Adding `--planner codex` to `form` or `run` authorizes up to three extra planning calls to that allowed CLI. The planner sees the goal, up to 60 non-hidden top-level names, steps and eligible agents. It can request one independent assessment before choosing. `--planner recursive` uses the first eligible read-only CLI in the allow-list. Use `form` first and pass the resulting IDs as a manual roster to pin the selection. `run --team auto` chooses and starts in one invocation. A repeated request ID reopens the recorded workflow, and conflicting inputs are rejected. Watch reports saved state changes until completion or timeout.

Review and build agents may send project data to their vendor. Installed CLIs manage their own authentication. Separate working directories protect the original checkout from ordinary edits. They are not an OS sandbox. A voting panel reports the number of ratings met separately from whole-review approvals. With a single reviewer there is no panel score.

### Privacy on this computer

Open **Privacy** in the task preview or use the commands below. The local setting applies to this Git repository and its worktrees.

```bash
sq quorum privacy
sq quorum privacy --network deny
sq quorum privacy --network selected
```

**Selected** is the default. Starting a run authorizes selected vendor CLIs and configured checks, which may use the network. Check their destinations before starting. **Deny** refuses new Quorum launches, including planners, external agents, retries and repository verification. Free preview and local history remain available. Use `SUPERQODE_QUORUM_NETWORK=deny` to force the restriction for a process. Stop any in-flight work separately. Quorum cannot guarantee offline execution by external tools, so it refuses those launches even with a local reviewer. Other apps, ordinary threads and operating system networking remain independent.

### Trace a run and limit usage

Use **SuperTrace** on a Quorum run or choose **Factory Studio → SuperTrace → Quorum**. Select a recent run, expand the grades and votes, or filter Activity by stage. **Include calls** shows individual agent starts. Quorum records the agents’ returned proposals, critiques, ratings, decisions, fixes and checks. These are local workflow records, not vendor session logs. Keep the project state private if your goal or output contains sensitive data.

```bash
sq quorum run --team auto --planner recursive --allow codex,antigravity --template plan-build-test --max-calls 12 --strict --goal "Fix the boundary check"
sq quorum trace RUN_ID
sq quorum trace RUN_ID --json
```

Open the same checkout. Paste the `sqrun-v1.…` locator or run ID into **Quorum → Open CLI run** on Mac. Copy the trace command under **Privacy and sharing** to go back to the terminal. Both clients read the same state. A project lease serializes writers. Use `sq quorum stop RUN_ID` to request a stop from either client. Review the final status before resuming.

On macOS both clients default to `~/Library/Application Support/SuperQode/quorum`. No old runs are moved. Inspect an older standalone CLI store with `SUPERQODE_STATE_ROOT="$HOME/.superqode" sq quorum trace RUN_ID`. An explicit state root selects a separate store, including its privacy settings. Keep both clients on the same root.

**Save public summary** or `sq quorum trace RUN_ID --public` produces only status flags and counts. The ordinary trace and JSON can include the goal, repository paths, candidate code, agent output and test results. Deleting a local run leaves separate exports, backups, vendor records and applied changes intact.

JSON `usage.used` includes team planning, workflow calls and resumed attempts. `usage.limit` is the combined ceiling. `usage.cost` remains null when the bill is unknown. The budget counts agent invocations. Vendor tools may make multiple model requests in one invocation. Repeated requests with the same request ID reopen the recorded result. Investigate an interrupted planner before authorizing a fresh ID.

A correctness defect belongs in `blocking_issues` with `kind: bug`, a location, expected behavior and observed behavior. Low-severity bugs still require repair, independent review and a protected check that failed before repair and passed afterward. Missing proof leaves the run paused. The check demonstrates a change in the protected layer. Review the failing case to confirm that it represents the reported defect. Keep optional suggestions in `proposed_edits`. A reviewed change without configured tests remains unverified.

## `sq verify`

Run standalone deterministic SuperGauge verification (Live API, Pact/Contract, Browser E2E, Mobile E2E, optional Accessibility, Performance, and Security) with **zero login** and **zero Quorum requirement**.

```bash
sq verify
sq verify --config .superqode/verify.yaml --out .superqode/verify-runs/pr-42
```

Exits non-zero if any enabled deterministic gate or the human test seal fails, and writes an L2-conformant `record.yaml`.

---

## `sq quorum detect`

Lists unmodified official subscription-backed coding-agent CLIs detected on `PATH` (`antigravity`, `gemini`, `grok`, `codex`, `claude`, `copilot`, `kiro`, `muse`, `junie`, `opencode`, `amp`, `droid`, `qoder`, `qwen`, `kimi`, `mcode`, `zcode`).

Quorum automatically strips paid pay-per-token API key environment variables from child CLI subprocesses so every CLI runs strictly on its native subscription authentication.

```bash
sq quorum detect
sq quorum detect --json
```

## `sq quorum doctor`

Checks environment readiness across native CLIs, Python Selenium and MCP, Mobile toolchains (`xcodebuild`/`adb`/`appium`), and `.superqode/test-seal.json`.

```bash
sq quorum doctor
```

## `sq quorum init`

Scaffolds `.superqode/quorum.yaml` (using detected native CLIs) and `.superqode/verify.yaml`.

```bash
sq quorum init [--force]
```

## `sq quorum setup`

Creates Python QA templates in your project.

- `e2e/supergauge_fixture.py` and `e2e/test_smoke.py` use Python Selenium and Chrome for runtime errors, screenshots and basic accessibility checks.
- `contracts/test_api.py` checks the live health endpoint.
- `perf/load.py` checks response times with Python's standard library.
- `.superqode/qa_mcp.py` reads the latest local report through MCP. Setup adds its entry to `.mcp.json` and provides a Claude verification command.
- `.github/workflows/supergauge-verify.yml` runs verification in CI.

Install optional browser and report tools with `python3 -m pip install selenium mcp` in your project environment. Ensure Chrome is available. Review the generated files before sealing them. Existing third-party MCP entries and test files stay in place.

```bash
sq quorum setup --stack web,api,pact,perf,a11y --mcp --ci
```

## `sq quorum seal`

Human authorization guardrail for tests and Pact/OpenAPI contracts.

```bash
# Seal all protected tests and contracts under human authorization
sq quorum seal [--actor "Name <email>"]

# Verify sealed files have zero unauthorized modifications (CI gate)
sq quorum seal --check

# Human-approve and promote a staged agent test proposal into the repo & seal
sq quorum seal --approve <proposal-id>
```

## `sq quorum author`

Asks an independent native CLI to propose real, un-mocked tests based on the current git diff. **Never modifies sealed repository files directly**; writes staged files into `.superqode/quorum/proposals/<proposal-id>/files/` pending human approval.

```bash
sq quorum author --agent codex --focus selenium,api,contract
```

## `sq quorum review`

Runs blind parallel Round 1 + optional anonymized Round 2 peer review across installed native CLIs.

```bash
sq quorum review --agents claude,codex --policy severity-gated --base HEAD
```

Supported policies: `severity-gated` (default: blocks on `critical`/`high` issues), `unanimous`, `majority`.

## `sq quorum verify`

Runs cross-model blind review followed by the full deterministic SuperGauge verification suite, attaching `assurance.quorum_review` as an advisory measure in `record.yaml`.

```bash
sq quorum verify --agents claude,codex
sq quorum verify --skip-review
```

## `sq quorum status`

Displays the JSON state, ballots, and SuperGauge record path for the latest or a specific Quorum run.

```bash
sq quorum status [<run-id>]
```

## Control scaffolding and verification

Inspect the checkout before running `sq quorum setup`. Use `--no-ci` to omit the generated GitHub Actions gate and `--no-mcp` to skip the QA MCP and Claude command integration. Review generated files before committing. Pass `--verify-config PATH` to `sq quorum verify` for a specific verification configuration. Use `--skip-review` for deterministic verification alone.

`sq quorum run --no-input` makes the default noninteractive behaviour explicit. Running the workflow and applying its result are separate actions. See [Quorum options](../command-directory/delivery.md#sq-quorum) and [repository network controls](../configuration/environment-variables.md#project-desk-and-quorum).
