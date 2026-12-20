# One native RLM harness

Choose **RLM** in Connect, then select a model. **RLM settings and budgets**
controls the execution environment, tool surface, model adaptation, observations
and shared allowance. The TUI also opens this screen with `:rlm settings`.
The macOS app offers the same controls through Connect or Recursive agents.
Save defaults to update `.superqode/rlm.yaml` for future sessions. The TUI's
**Start new session** uses a content-addressed launch snapshot outside harness
discovery. It leaves project defaults unchanged. Existing workers keep their
configuration. Start a fresh session after changing a boundary or model.

## Start on macOS

Open a project and choose **Recursive agents**. Check where Python will run,
then select **Choose a model and start**. You can copy the example task
before choosing a model. Send it from the workspace when ready.

| Where Python runs | When to choose it |
| --- | --- |
| This Mac | Trusted projects that need your existing development tools. Python runs with your account permissions. |
| Docker | Code changes and tests inside a container. Edits affect mounted files. Container networking starts off. |
| Monty | Read-only code exploration and semantic questions without shell commands or edits. |

**Edit settings** controls the shared call budget and child limits. Set depth
to zero for direct work without child agents. A zero call limit means unlimited.
A cloud model receives the data supplied to it in all three environments.

Open **Agents** in the workspace to see the active tools, call usage, child
tasks and result previews. Follow-ups on a completed turn with the same model
and unchanged harness reuse the RLM session. A different model or changed
settings can start a fresh session with a transcript handoff. Live Python
objects depend on the worker remaining available.

Keep **External agents (A2A)** off for normal recursion. Enable it only to
delegate to a separate agent server. Check the data you share and the
server's charges. Hosted peer credits are separate from model usage.

## INTELLECT-4 on OpenRouter

Configure OpenRouter in the model picker or supply `OPENROUTER_API_KEY` in
your environment. For a disposable project with Docker running, try

```bash
sq harness run rlm "Inspect target.py, fix clamp and verify the bounds." \
  --provider openrouter --model prime-intellect/intellect-4:free \
  --rlm-boundary docker --rlm-adaptation auto --rlm-max-calls 12
```

The free route requests zero input/output prices and disables fallback. A 429
can interrupt a run. Review any changes before retrying. The unsuffixed model
is a separate, paid choice. Both send context to a cloud provider. Docker
isolates the Python process and disables its network by default. Its writable
workspace is the real project. Host Python has your account's permissions.

Automatic mode selects persistent async Python for the exact paid and free
INTELLECT-4 IDs on OpenRouter when using Python on Host or Docker. Monty
stays read-only. Explicit Python+Bash keeps its existing tools. Use
`--rlm-adaptation generic` or **Generic Python** to compare the original loop.
Use `:rlm tools` to check the active tools and `:rlm usage` to inspect usage.

## How the loop works

The [RLM paper](https://arxiv.org/abs/2512.24601) motivates keeping long
inputs in the environment, slicing them in Python, and making semantic
subcalls over selected data. In the adaptive loop with history access, user
inputs over 32,000 characters become bounded previews with an ID. Load the
full string via `history.text(id)`. Tool results above 20,000 UTF-8 bytes
expose both ends and a retrieval handle, subject to kernel capture limits.
The original transcript stays on disk. Use `context` for repository data,
`llm_query` for interpretation and `llm_query_batched` for independent
questions.

The [training harness](https://github.com/PrimeIntellect-ai/nano-rlm)
uses ipython and wait. [Prime Agent](https://github.com/PrimeIntellect-ai/prime-agent)
uses python_repl and a different set of Python helpers. SuperQode follows
the training interface for selected operations, reusing its existing
supervisor, command broker and branch-scoped history. One native action is
allowed per turn. An ipython cell can combine several operations.

```python
source = workspace.read("target.py")
print(source[:2000])
job = await rlm.shell.run("python -m unittest", yield_after=1)
if job.running:
    job = await job.result(yield_after=20)
print(job.exit_code, job.text)
```

Use `await edit(path, old_str, new_str)` for a unique replacement. An
ambiguous match leaves the file intact. `await rlm.agent.spawn(task, name)`
returns a child handle. Collect its answer with `await child.result()`.
The separate wait tool wakes on new completions, messages or timeout.
Child and job IDs allow lookup during the session. Requests share up to four
inference slots and respect stricter budget settings. Model handoffs retain
the kernel and request a text summary without executable actions.

## Terminal shortcuts

Use `:connect rlm-start` to choose a model, `:connect rlm-settings` to
change project defaults and `:connect rlm-a2a` for external agents.
Earlier shortcuts and saved files still resolve when requested directly.

Python+Bash needs POSIX process groups on the host. On Windows, select Docker.
Bash must be installed in the selected environment. Monty remains a read-only
research profile with no shell, writes or coding children. It supports history
reads, context exploration and semantic queries. A combined Monty and Docker
execution profile is future work.

## Harness configuration

These fields belong under a native RLM HarnessSpec's `runtime.config`:

```yaml
runtime:
  backend: rlm
  config:
    adaptation: auto
    sandbox: docker
    allow_network: false
    tool_surface: python-bash
    observations: selective
    recent_messages: 12
    observation_chars: 2000
    budget:
      max_calls: 100
      max_tokens: 200000
      max_cost_usd: 5.0
```

Limits of zero mean unlimited. These limits apply to the complete session
family: root inference, recursive coding children and semantic queries. Existing
semantic-subcall quotas remain additional limits. The shared allowance persists
across worker restarts and explicit child continuations.

The call allowance is checked atomically before inference. Token and USD limits
are thresholds over provider-reported usage, not absolute billing caps: the
current request can cross a threshold. With either threshold enabled, concurrent
inference waits for a live request to settle before admission. An interrupted
request requires explicit usage reconciliation. Missing token or price
reports block further calls under the corresponding threshold. Known cost and
unknown reports are shown separately, including in run statistics.

A2A stays off by default. It is selected separately through `:rlm a2a`, with
explicit peers and key environment references. Hosted credits have their own
admission policy and are not converted into model USD. Remote token and USD
usage remains unknown. This release requires no Cloud Run changes for native
profiles; hosted paid execution still depends on the service's existing setup.

## History and selective observations

The persistent Python namespace offers branch-scoped history:

```python
matches = history.search("failing assertion", limit=10)
page = history.read(matches[0]["id"], start=0, size=4000)
history.stats()
```

History includes original tool output and pre-compaction messages from the
current branch. Handles from another branch cannot be read. Selective mode
projects a provider-facing copy: large tool results become compact receipts and
bounded previews, and older assistant responses become history references. It
preserves user instructions, roles and tool-call/result identities. Full session
records remain intact and readable through history handles. This is an
experimental retrieval strategy; reducing visible output can also hurt quality.

## Durable Bash jobs

Bash and Python share the same workspace, job ledger and sandbox. Python can
manage a job without placing all its output into the conversation:

```python
job = commands.run("python3 -m pytest -q", request_id="check-auth", timeout=120)
job.status()
job.wait(timeout=5)
job.read(stream="stdout", start=0, size=4000)
```

The Bash tool exposes run/start, status, read, wait, cancel and list. A command
returns a compact receipt; read retrieves a bounded page. Captured output has a
per-stream bound and reports omitted characters. Reusing a request ID with the
same inputs returns the existing job; changed inputs are refused. Timeouts and
cancellation stop the process group, including descendants.

Mutating commands serialize across the family. Explicit `read_only` jobs can
run together; this is a caller declaration, not filesystem isolation. Convenience
workspace writes also wait for a clear command lease. Raw Python filesystem or
subprocess operations and the legacy `shell.run` bypass this coordination.
Host Python is unrestricted. Use Docker for a boundary; these APIs are guardrails.

The broker filters credential-named environment variables. Host Python can
still access the SuperQode process environment directly. Docker keeps provider
credentials and inference on the host, and Monty exposes neither the filesystem
nor subprocesses. An interrupted job retains an unknown outcome and a workspace
lease; SuperQode never automatically retries its side effects.

## Inspect and recover from the TUI

```text
:rlm tools
:rlm budget
:rlm budget unresolved [offset]
:rlm usage
:rlm history failing assertion
:rlm history read <id> [start] [size]
:rlm jobs
:rlm job status <id>
:rlm job read <id> stdout [start] [size]
:rlm job cancel <id>
```

Operational inspection remains available during a model turn. Outstanding or
unknown jobs prevent acceptance until they are settled. Inspect partial writes
before explicitly recording a verified interrupted outcome:

```text
:rlm job reconcile <id> <returncode> <verification reason>
:rlm budget reconcile <call-id> <tokens> <USD> <verification reason>
```

A surviving command must be cancelled first. Budget reconciliation refuses a
live inference request; stop it and verify its provider usage before recording
values. Reconciliation is an audit record, not a retry or a billing refund.

## Compare profiles before claiming savings

The [coding pilot example](https://github.com/SuperagenticAI/superqode/tree/main/examples/rlm-profile-eval)
compares profiles using fresh workspaces, fixed model selection, alternating
profile order, independent graders inside the selected execution boundary and per-attempt family usage. Offline mode
uses scripted edits and only checks execution plumbing. To compare adaptive
and generic Python on INTELLECT-4, pass `--profiles python generic`. The bundled tasks are
small bug fixes; broader repository tasks and repeated live measurements are
needed before claiming a quality or cost advantage.

Continual harness refinement, speculative execution and persistent agency are
not supported by these profiles.
