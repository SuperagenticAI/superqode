# Trace Commands (`superqode trace` / `supertrace`)

SuperTrace provides open-source, local-first OpenTelemetry observability for
Model Context Protocol (MCP) servers and clients. All commands are available
through both `superqode trace` (`sq trace`) and the standalone `supertrace`
command.

See [SuperTrace](../advanced/supertrace.md) for the architecture, semantic
conventions, Python SDK wrapper, and macOS app workflow.

## Commands

| Command | Description |
| --- | --- |
| `superqode trace ui` | Launch the local SuperTrace dark waterfall dashboard and OTLP/HTTP receiver (`POST /v1/traces` on `127.0.0.1:4319`) |
| `superqode trace mcp` | Print MCP analytics summary (calls, error rate, HTTP 200 `isError` failures, P50/P75/P95 latency) |
| `superqode trace search` | Search recorded MCP spans by server, tool, method, status, error type, client, or time window |
| `superqode trace wrap` | Wrap any local stdio MCP server and record OpenTelemetry MCP spans with zero code changes |
| `superqode trace proxy` | Proxy a Streamable HTTP or SSE MCP server and record spans, including HTTP 200 `isError` tool failures |
| `superqode trace mcp-server` | Run the read-only local SuperTrace MCP server over stdio for Trace-Driven Development |
| `superqode trace import` | Import an OTLP/HTTP JSON trace file into the local SuperTrace SQLite store |
| `superqode trace export` | Export local SuperTrace spans as metadata-only OTLP JSON (or pass `--include-payloads`) |
| `superqode trace clear` | Clear recorded spans from the local SuperTrace SQLite store |

## Examples

```bash
# Start the local dashboard + OTLP receiver (http://127.0.0.1:4319)
superqode trace ui

# Print analytics summary
superqode trace mcp

# Search failing tool spans from the last hour
superqode trace search --status error --since 1h

# Wrap any stdio MCP server
superqode trace wrap -- npx -y @modelcontextprotocol/server-filesystem .

# Proxy a Streamable HTTP MCP server
superqode trace proxy --target http://127.0.0.1:8000/mcp --host 127.0.0.1 --port 8787

# Start the local read-only MCP server for coding agents
superqode trace mcp-server

# Import and export OTLP JSON
superqode trace import traces.json
superqode trace export --out supertrace-otlp.json

# Clear local traces
superqode trace clear
```
