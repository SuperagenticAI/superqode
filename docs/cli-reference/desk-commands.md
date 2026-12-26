# Project Desk

Open a Git checkout on your Mac and press **⌥⌘I**. Enter one goal and choose **Preview team**. Check the agent cards and call limit, then start when ready. Manual selection is the default. Choose **Automatic** only if you want help assigning the team.

From the same checkout in Terminal, run `sq desk` for decisions or start with one goal.

```sh
sq quorum start "Prevent duplicate orders on retry" --preview
```

Remove `--preview` to get a confirmation prompt. The first team member builds. A different agent reviews. Default planning with two eligible coding agents includes independent proposals, peer critiques and two votes on the same revision. A blocking defect can stop the run. See [Quorum](quorum-commands.md) for templates and voting rules.

![Project Desk with three example decisions](../images/desk/inbox.png)

## Come back to a result

Choose an inbox row to inspect the work. **SuperTrace** shows the proposals, revisions and votes. **Evidence** accepts the run reference copied from the CLI. Check three separate results.

- **Review** records agreement. A team can approve a change before it has passed a test.
- **Execution** records the protected checks. Review the log, exact candidate and test configuration. A suite result applies to the candidate as a whole. It does not measure coverage of every changed line.
- **Delivery** tells you whether the candidate was applied to this checkout. Applying is a separate action. Desk never pushes a PR.

```sh
sq desk search "checkout"
sq desk status RUN
sq desk proof RUN
sq desk proof RUN --public --json
```

Replace `RUN` with a run ID or locator. The public receipt contains statuses, revision number and counts. Private output can include code, paths, goals and reviewer comments. Keep it local.

## Use models already on this Mac

Choose **Agents → Find local models**. Test one writer and one reviewer with different model digests. The writer must pass two literal-edit exercises. The reviewer must detect a known bug. A failed test withholds that role. The recommendation is based on model size and a local memory estimate. It is not a quality score.

```sh
sq desk models
sq desk models --writer WRITER_TAG
sq desk models --reviewer REVIEWER_TAG
sq quorum detect
```

Use exact installed Ollama tags. Each qualification runs a small local test and expires after 24 hours. In Quorum choose **Build + Test** with protected checks for a short local task. The editor can make one exact replacement per invocation in an eligible tracked text file. It cannot run model-provided commands. Same-family models may share errors. Local roles run serially. The model server runs on loopback, normally port 11434. `SUPERQODE_OLLAMA_PORT` changes only the port.

**Privacy** controls Quorum execution. Deny blocks agents and repository checks, including local runs. Selected vendor CLIs, configured verification commands, user-run tools and the optional GitHub fetch can use their own network connections. Only run trusted project checks. There is no SuperQode cloud relay, account or hosted scheduler.

![Manual Quorum preview with fixture agents](../images/desk/quorum.png)

## Other actions when you need them

| Goal | Mac | CLI |
| --- | --- | --- |
| Check availability | Agents → Check sign-in | `sq desk agents` or `sq desk agents --probe codex` |
| Copy visible history | Import history → choose one Codex or Claude JSONL file | `sq desk import FILE --confirm` |
| Inspect a handoff | Send to thread → edit the draft | `sq desk handoff THREAD_ID` |
| Start from a bug | Issues & PRs → preview the text and checklist | `sq desk issue "Handle empty cart"`, then repeat with `--id ID --confirm` |
| Inspect a failing PR | Paste its github.com pull URL and preview the requested fields | `sq desk repair URL`, then `--fetch --team BUILDER,REVIEWER` and finally `--confirm --fingerprint PIN` |
| Compare two candidates | Compare builds → select two builders and a reviewer | `sq desk compare "Fix the cart" --team A,B,C`, then repeat with `--confirm --fingerprint PIN` |
| Recover moved work | Worktrees → Locate moved worktree | `sq desk trees --op repair --path OLD --target NEW --confirm` |
| Reconnect a shell | Terminal → attach | `sq desk attach NAME --new`, detach with `~.` on its own line and reconnect with `sq desk attach NAME` |
| Check a visual element | UI check → choose tracked HTML → pin an element → compare after edit | `sq desk check FILE --selector 'SELECTOR'` |
| Verify an update | Updates → select a local signed app | `sq desk update FILE`, then repeat with `--confirm --fingerprint PIN` |

An import creates an editable copy. It never resumes a vendor session or sends a message. File references are names only. Inspect the preview before sharing. A search reads the selected project's current records and tracked files on demand. Symbol matches use source declarations in supported languages. Search does not keep a separate index.

A repair needs the failing PR head checked out locally, a clean source tree, `gh` access and sealed checks that fail locally. It allows one build and review, then checks the head again. Recheck the remote head before any later publication. Comparison reserves four agent calls and uses the same protected suite for both candidates. Only one passing candidate can win. A tie leaves both available for inspection.

UI check renders local HTML with inline styling in temporary WebKit storage. Page scripts, remote resources and form values are excluded. Inspect 390 and 1024 point layouts. The saved selector checks structure. Visual correctness and keyboard usability still require inspection.

## Automate a reviewed task

Save from **Schedules** using a verified run. Every schedule starts disabled. It repeats Build and Test with the original build team and pinned checks. Enable it in the app to run while this project is open, or use the CLI for a host that stays running.

```sh
sq desk schedule --op save --id daily --run RUN --minutes 1440 --cap 4
sq desk schedule --op enable --id daily
sq desk serve
```

The foreground worker checks for due tasks and opens no network listener. Stop it with Control-C. For an existing trusted webhook receiver, use `sq desk schedule --op trigger --id daily --key DELIVERY_ID`. Use one stable key per delivery. If execution is uncertain, inspect the recorded job before creating a different request. Time limits and call caps do not guarantee a dollar cost.

## Use your own Tailscale

Enable sharing in SuperQode on the host Mac and approve only the projects and permissions needed. In **My devices**, enter the private HTTPS address and one-time pairing code, approve on the host, then finish pairing. Choose a shared connection to preview individual files and run tasks there. No repository is synchronized. Pairing credentials use the Mac Keychain. Forget removes local access. Revoke on the host to invalidate a grant.

`sq desk host --help` lists the equivalent operations. To keep a pairing code out of shell history, send the JSON object to `sq desk rpc host -` on standard input. The pair operation needs `op`, `id`, `origin` and `code`. Use `claim`, `catalog`, `files`, `preview`, `run` and `status` with the same ID. A task requires a profile, prompt and unique request key. `request` looks up an uncertain request by key.

On iPhone, open the shared project's Quorum reviews. Refresh after the host wakes. Stop requires cancellation permission. Starting a preset requires both task and review permissions, an enabled schedule, and explicit Mac approval for phone use. Watch receives a limited snapshot via iPhone. Suspended devices have no guaranteed instant delivery.

The separate **Keychain** panel grants an existing item to one executable on this Mac in this checkout. The executable must be outside the project. Replacing it invalidates its grant. Grant only a tool you trust to receive the value. No secret is included in a task prompt or the recorded grant.

## Drive the same workflow from Python

`sq desk capabilities --json` describes the `superqode.desk/1` actions. `sq desk rpc ACTION -` reads a single JSON object and returns `ok` with `result` or `error`. Preserve the preview fingerprint and a unique, stable key across retries. For an approved example with a four-call ceiling and a configured test seal, use the following pattern.

```python
from pathlib import Path
from superqode.desk.api import Client

client = Client(Path.cwd())
task = dict(goal="Fix addition in app.py", team=["codex", "claude"], template="build-test", cap=4)
preview = client.preview(**task)
if preview["blockers"]:
    raise SystemExit("\n".join(preview["blockers"]))
# Start only after the caller approves this exact preview.
job = client.start(**task, fingerprint=preview["fingerprint"], key="addition-v1")
for page in client.follow(job["run"], cursor=0):
    for event in page["events"]:
        print(event["seq"], event.get("stage", ""))
    # Persist page["cursor"] only after processing the events.
print(client.call("proof", run=job["run"], public=True))
```

Use `client.pause(job["run"])` for a cooperative stop. Reconnect with the last processed cursor. The CLI returns immediately after starting a host worker. Reusing the same key with changed arguments is refused. An interrupted external write requires inspection. The app never silently resubmits it.

## Preview and follow a host job

Run these commands at the checkout root. Use `sq desk versions` to check the build and protocol offline. Inspect `sq desk inbox` for decisions, `sq desk alerts` for current review items and `sq desk watch` for the Quorum status visible on the phone.

```sh
sq desk agents
sq desk preview "Prevent duplicate orders on retry" --team codex,claude --cap 24
```

Replace the pair with two distinct available agents. The first builds and the others review. Review the base revision, checks, budget and blockers. Only after approving the preview, copy its exact fingerprint into the start command. Keep the goal, team, template and cap unchanged.

```sh
sq desk start "Prevent duplicate orders on retry" --team codex,claude --cap 24 \
  --fingerprint FINGERPRINT --key orders-1 --json
sq desk status RUN
sq desk events RUN --cursor 0 --json
```

Replace `RUN` with the returned ID. Advance the cursor after processing each page. Reuse the key only for an identical retry. If the checkout or choices change, preview again. Use `sq desk stop RUN` to request a cooperative pause. Inspect status and evidence before starting more work. A stop cannot undo completed changes.

## Persistent terminals and Keychain grants

On macOS or Linux, `sq desk terminal --op list` lists local shells. Use `sq desk attach NAME --new` to create a session and `sq desk attach NAME` to reconnect. For automation, identify the shell with `--id`. Use the lease from attach for input, supply `--text` with its sequence number `--seq` and track output with `--cursor`. Enter `~.` on its own line to detach and leave the session running. Close it explicitly when finished.

On macOS, `sq desk secret ID --op grant` binds an existing Keychain item to a trusted executable. Pass the service and account names with `--service` and `--account`, an absolute executable path outside the checkout with `--tool`, and a dedicated uppercase name ending in `_KEY`, `_TOKEN` or `_PASSWORD` with `--variable`. Never supply the secret value on the command line.

Review the tool before adding `--confirm`. Use `sq desk secret ID --op run --confirm` to approve one invocation. A changed host or executable requires a fresh review. Remove the grant with `sq desk secret ID --op revoke`. This preserves the Keychain item.

See [Desk options](../command-directory/delivery.md#sq-desk) for host jobs, schedule access and worktree operations.
