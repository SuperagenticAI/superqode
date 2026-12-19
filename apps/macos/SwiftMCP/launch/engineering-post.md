# What crossing the Swift–Python boundary taught us about MCP

*Engineering post draft · Hold for the implementation to land*

A Swift client asked our Python MCP server to describe a harness that didn’t exist. The server replied with a clear “Unknown harness” message. The tool result still reported success.

A person reading the text would have understood. An agent checking the result flag could have carried on with a nonexistent harness. We changed the Python tool to return an MCP tool error and added assertions on both sides of the connection.

That small bug explains why we run our own compatibility tests alongside the official SDK’s conformance checks.

## One inspection, two connections

SuperQode’s Mac inspector uses the [official Swift SDK 1.0.0](https://github.com/modelcontextprotocol/swift-sdk/releases/tag/1.0.0). In the Mac app, an in-memory client submits a tool call to a local Swift server. It gets a task handle, subscribes to updates for that ID and waits for the structured result. The server uses a second client over Streamable HTTP to inspect our public Python service.

This design puts cancellation where the work lives. The local task can stop the inspection without giving the hosted endpoint authority over private jobs. It also means the public service doesn’t need to implement Tasks for the Mac to show progress. Hosts that launch the same server over stdio can use an inline response when they lack task support.

Our server publishes its latest completed report at `superqode://inspection/latest`. A new process starts with JSON null. A subscriber can follow changes, and an agent interested only in warnings can read `superqode://inspection/latest/warnings`. The report is intentionally session-scoped.

## Tests that cross the boundary

From a checkout with the project dependencies installed, run

```bash
apps/macos/SwiftMCP/check.sh > /tmp/mcp-compatibility.json
```

The Swift tests exercise task completion and cancellation with both the November 2025 handshake and July 2026 stateless protocols. They also check prompt completion, verified skill loading, form refusal and Apps resource reading.

The cross-language suite starts the actual Swift stdio server from Python. It separately checks the builtin harness bridge and the Silicon search and execute wrappers against a Swift fixture. A missing permission blocks execution. A mocked approval allows the expected tool and arguments.

In the other direction, Swift queries the Python harness server and a loopback instance of the hosted service. The suite checks the requests that arrived. One successful Monty query and one deliberately rejected query must produce exactly two tool calls. An accidental retry would fail the test.

## Where we drew the boundaries

The Mac app still supports macOS 14. The SDK requires 15, so the packaged app ships a separate helper with its own deployment target. If the helper starts a tool call and then fails, the Mac never silently replays it through the older JSON client.

The Apps check reads a document without executing HTML. Task notifications travel over the SDK’s subscription stream. The [Events extension and interactive Apps host bridge](https://github.com/modelcontextprotocol/swift-sdk/blob/main/ROADMAP.md) are separate work. We keep those operations disabled until the SDK ships them and our own tests cover the user-facing behavior.

The most useful question we ask after each SDK upgrade is simple. If a tool fails, can the next client tell?
