---
title: Hosted Protocols (A2A, MCP, ACP)
description: Connect to SuperQode's hosted read-only A2A 1.0, MCP 2026-07-28, and ACP 1.1 endpoints on Cloud Run, or run Workbench locally over ACP.
---

# Hosted Protocols (A2A, MCP, ACP)

SuperQode publishes three read-only protocol endpoints from a single hardened Cloud Run service (`superqode-a2a`). No API key is required to call the public endpoints.

| Protocol | Specification | SDK Pin | Public Endpoint | Discovery Document |
| --- | --- | --- | --- | --- |
| A2A (Agent2Agent) | `1.0` (with `0.3` compat) | `a2a-sdk[fastapi,sqlite]==1.4.0` | `https://a2a.superqode.dev` | `https://a2a.superqode.dev/.well-known/agent-card.json` |
| MCP (Model Context Protocol) | `2026-07-28` (SDK v2) | `mcp==2.3.0` | `https://mcp.superqode.dev` | `https://a2a.superqode.dev/.well-known/mcp.json` |
| ACP (Agent Client Protocol) | `1.1` (Streamable HTTP) | `agent-client-protocol[http]==1.1.0` | `https://acp.superqode.dev` | `https://a2a.superqode.dev/.well-known/acp.json` |

The legacy A2A discovery alias `https://a2a.superqode.dev/.well-known/agent.json` and the health endpoint `https://a2a.superqode.dev/health` are also available.

---

## Hosted vs. Local Boundary

SuperQode separates public hosted endpoints from local repository execution:

- **Hosted Cloud Run endpoints (`a2a.superqode.dev`, `mcp.superqode.dev`, `acp.superqode.dev`)** are 100% read-only and stateless. They expose Harness Hub shortlists, Software Factory blueprints, Factory Spec static validation, SuperGauge static audits, the independent SuperGauge record audit/exchange extension on A2A, the curated read-only SuperTrace demo and local setup generator (`supertrace_demo`), and sandboxed Monty `code_mode`. They have zero shell access, zero host filesystem access, and zero model spend on the server.
- **Local stdio ACP (`superqode serve acp`)** runs the **Workbench** coding harness on your own machine with your own repository and BYOK provider keys (or local Ollama). See [ACP Agent Server](../advanced/acp-agent-server.md).
- **Local MCP (`superqode mcp`)** exposes your repository's HarnessSpec workflows over local stdio or loopback HTTP. See [MCP Command](../cli-reference/mcp-command.md).

---

## Inspect MCP on a Mac

In the packaged Mac app on macOS 15 or later, open **MCP** and select **Run inspection**. The Mac starts a local MCP task and checks the public catalog, JSON overview, Apps document, prompt expansion and Server Card. On macOS 26 or later it also checks whether Foundation Models accepts the tool schemas. The check never invokes an AI model, runs the returned HTML or reads project files.

Opening the panel and running one inspection can use all ten anonymous requests in a minute. If you see HTTP 429, wait a minute before refreshing or running a query.

Use **Cancel** while the task is running. Expand **Catalog details** to see the returned names and URIs. **Copy report** copies the summary and any warnings. A missing Server Card means the inspector could not read the optional document at `/mcp/server-card`. The live discovery result remains authoritative.

To run the same check from another MCP host, select **Copy stdio config** and add the entry to that host. The tool is `inspect_superqode`. It only contacts SuperQode's public endpoint. Set `confirm` to true to ask for confirmation on clients with form elicitation. Read `superqode://inspection/latest` for the latest completed report in that process. Closing the process discards the result. The task ID cannot resume a private project job.

The hosted MCP server's protocol identity changes from `superqode` to `dev.superqode/hosted` to match the Server Card. Update any client checks that compare the exact server name when deploying this version. The endpoint and existing client configuration key stay the same.

## Private harness tasks on a Mac

Inspection tasks stay on the public endpoint. Private project work uses a separate local helper. On macOS 15 or later, enable the background engine, open a project, then open **MCP → Private harness tasks**. Enable copies a one-minute clipboard entry for `SuperQodeMCP --runs`. That client can submit Core prompts in Ask mode and poll the durable task. The desktop job is the receipt, so the helper can disconnect and reconnect with the same task ID.

Approve each action on the Mac or an authorized iPhone. The iPhone job screen shows the MCP attempt and event count. With Watch sharing enabled, the Watch shows the same progress. After an engine restart, interrupted runs stay interrupted until you review files on the Mac and retry or cancel. Retry repeats the original prompt and can duplicate side effects.

## Security and Hardening Controls

- **No remote command execution:** Cloud Run starts `superqode serve a2a` without `--expose-harness`. Harness execution is disabled on remote binds.
- **Sandboxed MCP `code_mode`:** Runs read-only Python queries inside `pydantic-monty==1.0.0` with an 8 MB RAM limit, a 1 second execution timeout, a 16 KB output ceiling, and no OS, subprocess, filesystem, or network access. Calls such as `open("/etc/passwd").read()` fail inside the interpreter.
- **A2A route and input hardening:** The `a2a-sdk` multi-tenant `/{tenant}` catch-all mount is filtered out so unknown paths return HTTP `404`. Stateless public endpoints enforce a maximum of 8 message parts and reject `raw` and `url` parts without echoing user input.
- **Transport headers and caching:** Discovery endpoints (`/.well-known/*`) return `Cache-Control: public, max-age=300`. All `POST` responses return `Cache-Control: no-store`.

---

## Live Verification Calls

Run these commands directly against the production endpoints. No API key is needed.

### 1. Health and Discovery

```bash
curl -s https://a2a.superqode.dev/health | jq
curl -s https://a2a.superqode.dev/.well-known/agent-card.json | jq '.name, .version, .supportedInterfaces'
curl -s https://a2a.superqode.dev/.well-known/mcp.json | jq
curl -s https://a2a.superqode.dev/.well-known/acp.json | jq
```

### 2. MCP `2026-07-28` (`mcp.superqode.dev`)

Discover capabilities and public cache hints:

```bash
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'Mcp-Method: server/discover' \
  -H 'Mcp-Protocol-Version: 2026-07-28' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "server/discover",
    "params": {
      "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}
      }
    }
  }' | jq
```

List read-only tools (`harness_shortlist`, `factory_blueprint`, `factory_validate`, `supergauge_audit`, `supertrace_demo`, `superqode_overview`, `code_mode`):

```bash
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' | jq '.result.tools[].name'
```

Run a read-only Python query in Monty `code_mode`:

```bash
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
      "name": "code_mode",
      "arguments": {
        "code": "[s[\"id\"] for s in overview().get(\"skills\", [])]"
      }
    }
  }' | jq
```

Verify that filesystem access is blocked inside `code_mode` (returns `"isError": true`):

```bash
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{
    "jsonrpc": "2.0",
    "id": 4,
    "method": "tools/call",
    "params": {
      "name": "code_mode",
      "arguments": {
        "code": "open(\"/etc/passwd\").read()"
      }
    }
  }' | jq '.result.isError'
```

Preview curated SuperTrace MCP observability traces and generate a local setup config via `supertrace_demo` (read-only, zero user data stored):

```bash
curl -s -X POST https://mcp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{
    "jsonrpc": "2.0",
    "id": 5,
    "method": "tools/call",
    "params": {
      "name": "supertrace_demo",
      "arguments": {
        "mode": "setup",
        "client": "claude-desktop"
      }
    }
  }' | jq
```

Connect from Claude Desktop, Cursor, Zed, or SuperQode's `.superqode/mcp.json`:

```json
{
  "mcpServers": {
    "superqode-public": {
      "transport": "http",
      "url": "https://mcp.superqode.dev/mcp"
    }
  }
}
```

### 3. ACP `1.1` Read-Only Advisor (`acp.superqode.dev`)

Initialize an ACP `1.1` Streamable HTTP connection:

```bash
curl -i -s -X POST https://acp.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": 1, "clientCapabilities": {}}
  }'
```

The response includes an `Acp-Connection-Id` header. Use it with `POST https://acp.superqode.dev/acp` for `session/new` and `session/prompt` (supporting `/shortlist`, `/blueprint`, `/validate`, `/audit`, and `/help`), and `DELETE https://acp.superqode.dev/acp` to close the connection.

### 4. A2A `1.0` (`a2a.superqode.dev`)

Send a JSON-RPC `SendMessage` request for a Software Factory blueprint:

```bash
curl -s -X POST https://a2a.superqode.dev/ \
  -H 'Content-Type: application/json' \
  -d '{
    "jsonrpc": "2.0",
    "id": "1",
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "m1",
        "role": "ROLE_USER",
        "parts": [
          {"text": "Design an Issue-to-PR software factory for a Python FastAPI repo"}
        ]
      }
    }
  }' | jq
```

The hosted card also advertises the independent SuperGauge audit/exchange
extension:

```bash
curl -s https://a2a.superqode.dev/.well-known/agent-card.json \
  | jq '.capabilities.extensions'
```

See [SuperGauge over A2A](../advanced/supergauge-a2a.md) for the activation
header and `audit-record` / `exchange-record` requests.

### 5. Automated Smoke Test

From a checkout of the SuperQode repository, run the bundled post-deploy verification script:

```bash
python scripts/check_hosted.py
```

---

## Related Guides

- [ACP Agent Server (Local Workbench over ACP)](../advanced/acp-agent-server.md)
- [MCP Configuration and Monty Code Mode](../configuration/mcp-config.md)
- [MCP Command (`superqode mcp`)](../cli-reference/mcp-command.md)
- [A2A Protocol Guide](../providers/a2a.md)
