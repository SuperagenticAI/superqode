# SuperTrace

SuperTrace is the run history for Software Factory. It records how each
WorkOrder ran, shows it in Factory Studio and the CLI, and can export a
metadata-only trace to an OpenTelemetry-compatible destination when you ask.

## What SuperTrace records

For every Factory run, SuperTrace keeps a project-local record in the existing
WorkOrder store under `.superqode/`:

- Stage attempts with start and end times, retries and outcomes.
- Harness runs, model requests and tool calls, each with timing and status.
- Token counts and cost, when the harness reports them.
- References to verification, delivery and monitor receipts.

Harness activity passes through an allowlist before it is stored. Only short
labels (provider, harness, model and tool names), numbers and statuses are kept.
Prompts, tool arguments, tool output and file contents are never stored in the
trace record. Factory Studio also shows the task text and stage errors stored in
the WorkOrder itself, which stay local.

The same history appears in Factory Studio under **Observe → SuperTrace**. The
Attention Inbox opens a run at the exact stage or receipt that needs attention.
From a failed attempt you can draft a regression or benchmark case for review.

## What leaves the machine

Nothing leaves the machine unless you export. An exported trace is OTLP
metadata only:

| Attribute group | Examples |
| --- | --- |
| Span structure | trace and span IDs, parent links, start and end times, status |
| Operations | fixed names for workflow, harness, model and tool activity |
| Usage | input and output token counts, cost |
| Identity | the WorkOrder ID as the conversation and session ID, a hashed stage key, the attempt number |
| Failures | an `error.type` value such as `stage_failed` or `task.failed` |
| Resource | `service.name`, `service.version` and the SuperTrace scope |

Provider, model, runtime, harness and tool labels stay in the local trace.
Prompts, tool arguments, tool output, source code, error text, WorkOrder task
text and protected check definitions stay on the machine.

## Export is opt-in

Export is a deliberate, three-step action:

1. **Preview** shows the destination, endpoint, span count and payload size, and
   returns a digest for that exact payload.
2. **Queue** stores the previewed payload in a project-local outbox. It only
   accepts the digest from the preview.
3. **Send** makes the network request, using a credential you supply for that
   send.

Endpoints must use HTTPS, or HTTP on a loopback address for a local receiver.
Credentials are never written to the outbox, the trace record or the exported
payload. Redirects are not followed.

Use **Save JSON** in the app, or `sq factory traces export`, to get the same
metadata-only payload as a local file without any network request.
Run `:factory traces --help` in the terminal UI to see the available commands.

## Span conventions

Spans follow the OpenTelemetry GenAI semantic conventions, which are still under
development upstream, and add OpenInference attributes for destinations that
read them.

| Span | Name | Key attributes |
| --- | --- | --- |
| Run | `invoke_workflow superqode-factory` | `gen_ai.operation.name`, `gen_ai.conversation.id`, `session.id` |
| Stage attempt | `factory.stage_attempt` | `superqode.attempt`, `superqode.stage.key` |
| Harness | `invoke_agent superqode` | `gen_ai.agent.name` |
| Model | `chat` | `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `llm.token_count.*`, `llm.cost.total` |
| Tool | `execute_tool` | `gen_ai.operation.name` |
| Verification | `factory.verification` | linked to the run span |

Every span carries `openinference.span.kind`. Failed spans carry `error.type`
and an error status. Model and harness spans are `CLIENT` spans. All other spans
are `INTERNAL`.
The workflow span reports successful execution after all stages succeed or are
skipped. It reports an error for a failed or cancelled WorkOrder, including a
cancellation between stages. Verification has its own span and outcome.

## Destinations

| Destination | Default endpoint | Credential | Extra setting |
| --- | --- | --- | --- |
| OpenTelemetry Collector | `http://127.0.0.1:4318/v1/traces` | Optional bearer token | None |
| LangSmith | `https://api.smith.langchain.com/otel/v1/traces` | API key | Project name |
| Langfuse | `https://cloud.langfuse.com/api/public/otel/v1/traces` | Public key and secret key | None |
| Arize Phoenix | `http://127.0.0.1:6006/v1/traces` | Optional bearer token | Project name |
| Logfire | `https://logfire-us.pydantic.dev/v1/traces` | Write token | None |
| MLflow | `http://127.0.0.1:5000/v1/traces` | Optional bearer token | Experiment ID (required) |

The default endpoints are examples for the primary cloud region or a local
receiver. For another region or a self-hosted server, enter the full
`/v1/traces` URL of that deployment.

OpenTelemetry Collector and MLflow receive OTLP JSON. The other destinations
receive OTLP protobuf. The macOS app bundles the protobuf runtime. For the CLI,
install the `observability` extra to send protobuf.

## Use the CLI

```bash
sq factory traces list
sq factory traces show WORK_ID
sq factory traces export WORK_ID > trace.json
sq factory traces preview WORK_ID --destination langfuse
sq factory traces enqueue WORK_ID --destination langfuse --digest DIGEST
sq factory traces send DELIVERY_ID \
  --credential-env LANGFUSE_SECRET_KEY --public-key-env LANGFUSE_PUBLIC_KEY
```

`--credential-env` and `--public-key-env` take the name of an environment
variable, so the secret never appears in the command line or shell history. Any
variable name works. The names above are conventions, not requirements. Set the
variable in the shell that runs `sq`:

```bash
export LANGFUSE_PUBLIC_KEY="YOUR_PUBLIC_KEY"
export LANGFUSE_SECRET_KEY="YOUR_SECRET_KEY"
```

For LangSmith pass the API key variable, for Logfire pass the write token
variable, and for the other destinations pass a bearer token variable only if
your receiver requires one. Set the project name, or the MLflow experiment ID,
with `--routing` on `preview` and `enqueue`. See the
[Factory commands reference](../cli-reference/factory-commands.md#supertrace) for
every option.

## Use the macOS app

In Factory Studio, open **Observe → SuperTrace** or search for **Open SuperTrace**
in ⌘K. The destination tiles open setup details and the project delivery queue.
To send a trace, select a run and choose **Export trace**. Pick a destination,
check the endpoint, choose **Preview export**, then **Queue export**. Enter the
credential and choose **Send** from the queue. The app keeps the credential in
memory for that send only.

### Findings and reviewed lessons

Open **Observe → Findings** to review recurring Factory failures, expired
worker leases, stalled progress after a completed operation, protected
verification holds, and changes in stage failure rates across Factory
revisions. Findings use a bounded project-local sample. Each card links to its
stage, receipt, or trace. A failed coding session can appear here after you
enable session traces for this project. Imported-trace findings use the
metadata you explicitly saved.

For a recurring Factory failure, choose **Create regression** to record the
expected behavior and use the existing experiment workflow. Choose **Review
as lesson** to write stage guidance yourself. Approved lessons are scoped to
the Factory, stage, and harness binding. New compatible WorkOrders pin the
current lesson digests. Withdrawing a lesson takes it out of future admissions.
Previously admitted WorkOrders retain their pinned guidance. Benchmark trials
and scoped rollout comparisons use their own pinned contracts.

The Findings and Economics views show reported spend and reporting coverage.
Cost per ship requires complete coverage. The Pareto chart uses harness
cohorts with full cost coverage. The project-scoped Factory MCP tool
`factory_supertrace_findings` reads structural Factory findings.

### Follow a milestone to delivery

Open **Evaluate → Milestones** to record a specification and owner, link a
GitHub or Linear issue, and attach WorkOrders. The milestone shows the stage
waiting for attention, current verification and delivery receipts, and the
PR recorded by Factory. **Copy status update** gives you the WorkOrder,
candidate, verification, and delivery references for sharing in a ticket.
**Refresh from GitHub** uses the locally authenticated GitHub CLI to check
the recorded PR on demand. A changed PR head is flagged so reviewers can see
when the PR has moved beyond the delivery commit.

Use **Load issue for review** in the milestone editor to read a GitHub issue
from the project's origin or an issue in an accessible Linear workspace. Review
the returned text and acceptance criteria before saving. **Queue work** shows the
task, compiled stages, and Factory revision before a WorkOrder is admitted. The
queued WorkOrder appears in the milestone with its own verification and delivery
receipts.

After delivering a verified candidate to a GitHub PR, choose **Review GitHub
Check**. Publishing requires a GitHub credential with Checks write access on the
repository. An installation token can be entered for that request. SuperQode
checks the exact delivery tree, verification receipt, SuperGauge verdict, and
current PR head before publishing. **Review issue update** previews a structural
status comment for the linked issue. The GitHub CLI uses the local identity for
GitHub issue comments. Linear uses the API key supplied for the request or
`LINEAR_API_KEY` in the running engine's environment.

### Share workflow reviews

Open **Attention Inbox → Team reviews** on the Factory host. Use private Remote
Access to share the project with a paired device and grant approval permission
to eligible reviewers. Assign a waiting gate to a reviewer. On the companion,
open the matching project and choose the stage under **Team reviews**. Gate
decisions are attributed to the authenticated device and appear in the host's
decision history. The host can reassign a waiting gate when a device is revoked
or unavailable. Release signing stays with the existing pinned authority.
Enable **Share progress with paired project members** on a milestone to show
its title, WorkOrders, and receipt status in the companion's Factory view.

### Measure the rollout

Expand **Rollout scorecard** under the scoped rollout. Queue the same work in
the baseline and candidate cohorts to compare matched results. The scorecard
shows verified deliveries, time to verified PR, target-stage failures, rework,
reported review time, cost coverage, and post-delivery check outcomes for matched runs. Optional human
review minutes come from the Factory's recorded business outcome. Post-delivery
checks run from a disposable checkout of the recorded commit so their results
can be attributed to the delivered revision.

### Coding sessions and harness checks

Choose **View trace** in a coding thread or beside a result in **Harness Studio
→ Check evidence**. You can also choose **Coding sessions** or **Harness
checks** in SuperTrace. Choose **Enable session traces for this project** to
view its existing local records. This choice is saved on the Mac and applies
to sessions using local models, API keys, subscriptions or ACP. The timeline uses activity retained by the app,
including tool activity and approvals from connected ACP agents. Native
runtimes can also report individual model calls. Token usage, cost and activity
duration appear when the runtime records them. Use **Open coding turn** for the
original conversation and output.

Finished sessions can be saved as OTLP JSON or sent through the project
delivery queue. Exports contain metadata from recorded activity. Prompts, tool
arguments, output and private runtime labels stay local.

**Turn off session traces** closes this view and pauses queued session exports
for the project. Your Agent Activity history remains available in the original
threads. You can discard queued exports from the project outbox.

### Import an external trace

In **Observe → SuperTrace**, choose **Imported traces → Import trace from file**.
Select one OTLP/HTTP JSON file up to 512 KiB, with up to 100 traces and
2,000 spans. The preview shows the trace and span counts and how many traces
have a failed root span. Choose **Import metadata** to save it to the open
project. A second import of the same trace metadata reuses the saved entry.

The imported timeline keeps span relationships, timings, statuses, recognized
operation types and reported token counts. It uses local identifiers and
discards span names, free-text attributes, events, links and raw file content.
Choose **Remove** on an imported trace to delete its timeline from the project.

### Create a regression case from a coding session

Open a failed coding session or a failed imported trace and choose
**Create regression case**. Select a failure category and write the expected
behavior. **Save regression case** separately approves using the structural
failure record and your description as evaluation evidence. The approved case
is stored separately from the imported timeline.

For an application defect or model protocol failure, choose **Set up
experiment**, select a Factory binding, and provide a reviewed held-in suite
task that reproduces the issue. The existing comparison runs that task against
the baseline and candidate before using held-out tasks. A candidate proceeds
only if the held-in task fails on the baseline and passes on the candidate.
Choose **Withdraw** on the case to stop authorizing future experiments.

### Recorded CLI harness runs

Export one saved harness run as metadata-only OTLP JSON:

```bash
sq harness observability export RUN_ID --otlp-json > trace.json
```

Use `--store` if the run uses a different harness store. This explicit command
reads the saved run and writes JSON to stdout. It starts no recorders or sinks.
An OTLP/HTTP JSON receiver can ingest the file.

## Local-first MCP observability (`supertrace` / `sq trace`)

SuperTrace also ships an open-source, vendor-neutral OpenTelemetry tracer, OTLP
receiver, and analytics dashboard for **any** Model Context Protocol (MCP)
server or client. It does not require SuperQode to be your coding agent and does
not send tool arguments or outputs to any cloud service.

### Install SuperTrace

Install SuperTrace with the dedicated `--supertrace` flag:

```bash
curl -fsSL https://superqode.dev/install.sh | sh -s -- --supertrace
```

Or run with zero installation via `uvx`:

```bash
uvx --from superqode supertrace ui
```

### Standard OpenTelemetry MCP semantic conventions

Every MCP span stored in your local SQLite WAL database
(`~/.superqode/supertrace/traces.db`, override via `SUPERTRACE_DB`) follows the
OpenTelemetry GenAI and MCP semantic conventions:

| Attribute | Purpose |
| --- | --- |
| `mcp.method.name` | JSON-RPC method (`tools/call`, `resources/read`, `prompts/get`, `server/discover`, `initialize`) |
| `gen_ai.tool.name` / `gen_ai.prompt.name` | Invoked tool or prompt name |
| `mcp.protocol.version` | Negotiated MCP protocol version |
| `mcp.session.id` | MCP session identifier |
| `mcp.resource.uri` | Target resource URI |
| `mcp.transport` | `stdio`, `streamable-http`, `sse`, or `monty` |
| `error.type` | Classified protocol error (`tool_error`, `rate_limited`, `timeout`, `validation_error`, `auth_error`, `sandbox_denied`, `jsonrpc_*`) |

SuperTrace propagates W3C `traceparent` via MCP `params._meta` and HTTP headers
so client and server spans stitch into one distributed waterfall. Even when an
MCP HTTP route returns `200 OK`, SuperTrace inspects JSON-RPC responses and SSE
`data:` frames for `result.isError: true` and JSON-RPC error objects so tool
failures are never misreported as successes.

### Three ways to trace any MCP server

1. **Built-in local OTLP/HTTP receiver (`POST /v1/traces`):** Point any
   OpenTelemetry-instrumented MCP server (official MCP TypeScript or Python SDK,
   Vercel `mcp-handler`, or custom OTel exporter) at SuperTrace:

   ```bash
   supertrace ui
   export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4319"
   ```

2. **Zero-code wrappers for existing stdio and HTTP MCP servers:**

   ```bash
   # Wrap any stdio MCP server (Claude Desktop, Cursor, Zed, Codex)
   supertrace wrap -- npx -y @modelcontextprotocol/server-filesystem .

   # Proxy any Streamable HTTP MCP server
   supertrace proxy --target http://127.0.0.1:8000/mcp --host 127.0.0.1 --port 8787
   ```

3. **One-line Python SDK wrapper (`wrap_mcp_server`):**

   ```python
   from mcp.server.mcpserver import MCPServer
   from superqode.supertrace import wrap_mcp_server

   mcp = wrap_mcp_server(MCPServer("acme-devtools-mcp"))


   @mcp.tool()
   async def search_docs(query: str) -> dict:
       return {"query": query, "hits": 3}
   ```

### Localhost UI, CLI search, MCP server, and macOS app

- **Localhost dashboard (`supertrace ui`):** Opens `http://127.0.0.1:4319` with
  offline-ready KPIs (volume, failure rate, HTTP 200 tool failures, P50/P75/P95
  latency, Monty Code Mode calls), call volume and error charts, latency by tool,
  failure reasons, client breakdown, time-window filters (`15m`, `1h`, `24h`,
  `7d`, `All`), distributed trace waterfall drawer, and OTLP import/export.
- **CLI analytics and search:**

  ```bash
  supertrace mcp
  supertrace search --status error --error-type rate_limited --since 1h
  supertrace import traces.json
  supertrace export --out supertrace-otlp.json
  supertrace clear
  ```

- **Trace-Driven Development MCP server (`supertrace mcp-server`):** Exposes
  four read-only tools (`supertrace_analytics`, `supertrace_failing_tools`,
  `supertrace_search_spans`, `supertrace_get_trace`) over stdio so coding agents
  can inspect failing MCP spans directly while fixing your server.
- **SuperQode for macOS:** Open the top-level **SuperTrace** sidebar tab (right
  after Optimization) for a pure black native Swift Charts view of the same local
  SQLite store.
- **Privacy-first export:** `supertrace export` strips raw tool inputs, outputs,
  and error messages by default (metadata-only OTLP JSON). Pass
  `--include-payloads` only when you explicitly want local previews included.
- **Disable automatic SuperQode instrumentation:** Set `SUPERTRACE_DISABLE=1` to
  opt out of local MCP span recording inside SuperQode harnesses.

### Try SuperTrace via the hosted read-only MCP demo (`mcp.superqode.dev`)

To preview SuperTrace without installing anything first, connect any MCP client
to the public hosted read-only server at `https://mcp.superqode.dev` and call
the `supertrace_demo` tool (or the `try_supertrace` prompt). It serves a
curated, in-memory sample dataset and generates ready-to-paste local setup
configs (`claude-desktop`, `cursor`, `claude-code`, `codex`, `superqode`,
`python-sdk`). No real user traces are ever collected or stored remotely.

```bash
# Inspect sample silent HTTP 200 isError failures
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"supertrace_demo","arguments":{"mode":"errors"}}}' | jq

# Generate a local setup config for Cursor or Claude Desktop
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"supertrace_demo","arguments":{"mode":"setup","client":"cursor"}}}' | jq
```
