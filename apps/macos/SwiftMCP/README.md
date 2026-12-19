# Swift MCP inspector, private harness tasks and compatibility tests

The packaged Mac app uses the official [Swift SDK 1.0.0](https://github.com/modelcontextprotocol/swift-sdk/releases/tag/1.0.0) for hosted discovery, tool listing, explicit Monty queries, inspection tasks and private harness tasks on macOS 15+. The app stays at macOS 14. Its hosted JSON client covers older systems and builds without the helper. The label beside **Live Tools** shows which client is in use.

## Use the inspector

Open **MCP → Run inspection** on a packaged Mac build. The helper starts an in-memory Swift MCP server, verifies the bundled skill and submits `inspect_superqode`. The same process follows the returned task handle, subscribes to task notifications, checks the final result against the latest resource and disconnects. The UI shows the task ID and lets you cancel or copy a report. Closing the panel cancels the inspection. Reports live in memory for the session.

```bash
# Read public metadata and stream newline-delimited JSON
/Applications/SuperQode.app/Contents/MacOS/SuperQodeMCP --audit

# Run as a stdio server for one MCP host
/Applications/SuperQode.app/Contents/MacOS/SuperQodeMCP --serve
```

Use **Copy stdio config** for the actual app location. The stdio server accepts no destination override. A client can pass `{"confirm":true}` to request a form before reading the public service. Decline or missing form support prevents that call. The default read-only operation needs no confirmation. Clients without task support can receive an inline result.

The server publishes `review_inspection` with argument completion, the verified `inspect-superqode` skill and a static Apps document. Subscribe to `superqode://inspection/latest` to receive updates when a report completes. Read `superqode://inspection/latest/{section}` with tools, prompts, resources, checks or warnings. A fresh session returns JSON null. A completed report can contain warnings. Native HTML execution and the Events extension remain disabled.

## Private harness tasks

On a packaged Mac with the background engine enabled, open a project and use **Private harness tasks** on the MCP page. Enable copies a stdio configuration for `SuperQodeMCP --runs`. Anyone with that configuration can submit Core prompts in Ask mode, read answers and cancel their own runs. Paste it only into a trusted local MCP client. The Mac clipboard clears after one minute.

The helper talks only to the local desktop engine. It requires MCP `2026-07-28` and the Tasks extension. `run_harness` needs a prompt and a stable `request_id`. Reusing the same request ID and prompt returns the existing task. `list_harness_runs` recovers recent task IDs after the helper process exits. Poll `tasks/get` for progress. Approvals stay on the Mac or an authorized iPhone. Interrupted runs need a reviewed retry on the Mac.

```bash
/Applications/SuperQode.app/Contents/MacOS/SuperQodeMCP --runs
```

Set `SUPERQODE_MCP_GRANT` and `SUPERQODE_MCP_STATE` from the copied configuration. The iPhone job screen and, with Watch sharing enabled, the paired Watch show the attempt number and recorded event count.

## Run the checks

On macOS 15+ with Swift 6.2.3+ and the repository Python environment, run from the repository root

```bash
uv sync --locked --extra dev --extra a2a --python 3.13
apps/macos/SwiftMCP/check.sh > /tmp/mcp-compatibility.json
swift test --build-system native --package-path apps/macos --filter 'HostedMCPTests|MCPInspectionTests'
```

Set `PYTHON` to use an alternate project interpreter. SwiftPM may download pinned dependencies during the first build. The checks use in-memory transports, subprocess pipes and an ephemeral loopback port. No account, public endpoint, project server configuration or model is required. An intentional blank Monty query exercises a tool failure and can log a Python traceback. The command exits nonzero on failure. The Mac CI workflow retains the JSON report.

| Check | Evidence |
|---|---|
| Swift tests | Pagination, duplicate names, repeated cursors, operation allowlist, real task handles, result and cancellation under 2025-11-25 and 2026-07-28 |
| builtin | The Python harness bridge discovers a Swift stdio tool and checks the returned record |
| silicon | The actual search and execute wrappers enforce the allowlist and require permission. Only the approval decision is mocked |
| swift_clients | Swift calls the Python harness over stdio and the local hosted app over HTTP. Verifies missing harness errors, routing headers, discovery, prompts, resources, the Apps card MIME type, structured Monty output and exactly two calls including the deliberate error |
| inspector_stdio | Python starts the real helper, checks the fresh session and verifies that unsupported confirmation blocks a call |
| Mac tests | macOS 14 JSON path, pagination, tool errors, UTF-8 size limit and no replay after helper failure |

The report distinguishes observed checks and advertised server capabilities from the reviewed SDK inventory in [compatibility.json](compatibility.json). Only the four cross-language checks produce JSON results. Swift unit tests run first and print to stderr. These checks do not certify full MCP conformance.

## Release boundaries

Only `SuperQodeMCP` ships. The separate `MCPInterop` test executable can launch a Python fixture and connect to loopback. The shipping helper has a fixed HTTPS destination. Without arguments it accepts one version 1 JSON request on stdin. Its operation must be `catalog` or `code_mode`. The latter requires a code string of at most 8,192 UTF-8 bytes. The helper writes one catalog or MCP tool result on stdout. Code stays out of command-line arguments. `--serve` and `--audit` inspect the public endpoint. `--runs` starts the private harness task server and reads the local engine. The app terminates the process on cancellation or after 25 seconds for single requests and 45 seconds for inspections and never replays a failed request through the other client.

The Python engine keeps ownership of private MCP connections, tool permissions, credentials, job persistence and companion grants. The test profile enables networking only in memory to exercise Silicon's existing policy. No default profile changes. A failed harness lookup, load or run now reports an MCP tool error. Consumers should inspect `isError` before reading output.

## Upgrade checklist

1. Update the exact dependency, regenerate Package.resolved and review the [upstream roadmap](https://github.com/modelcontextprotocol/swift-sdk/blob/main/ROADMAP.md). The harness rejects an SDK version mismatch with the reviewed inventory.
2. Keep extension declarations informational until both peers support a tested revision. The inspector refuses arbitrary method dispatch. Test new operations explicitly before expanding its allowlist.
3. For [Events](https://github.com/modelcontextprotocol/swift-sdk/issues/376), test cursor recovery, replay, duplicates, gaps, authorization expiry and unsubscribe. Persistent streams require a longer-lived owner than the one-shot inspector.
4. For [Apps](https://github.com/modelcontextprotocol/swift-sdk/issues/232), test isolated rendering, origin and content policies, host initialization, visibility and approval before allowing view-initiated tools. Reading an HTML resource does not authorize rendering it.
5. Keep task IDs scoped to the current principal and reconcile with durable engine jobs before exposing tasks to companion devices. Inspection reports stay local to the helper. Private harness tasks use the desktop job record, survive helper reconnects and require a reviewed retry after an engine interruption.
6. Run both test commands, build the signed bundle, check launch on macOS 14 and exercise the helper on 15+. Verify the JSON route never retries an uncertain Swift call.
