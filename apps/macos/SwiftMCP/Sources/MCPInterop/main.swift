import Inspector
import Foundation
import MCP
import System
import Synchronization

enum Failure: Error { case mismatch(String) }

func check(_ ok: Bool, _ detail: String) throws {
    if !ok { throw Failure.mismatch(detail) }
}

func serve() async throws {
    let server = Server(name: "swift-fixture", version: "1")
    await server.addTool(Tool(
        name: "lookup", description: "Look up a fixed test record",
        inputSchema: ["type": "object", "properties": ["key": ["type": "string"]],
                      "required": ["key"]]
    )) { args, _ in
        .text("record-" + (args["key"]?.stringValue ?? "missing"))
    }
    try await server.start(transport: StdioTransport())
    try await server.waitUntilFinished()
}

func hosted(port: UInt16) async throws {
    let client = Client(name: "superqode-probe", version: "1")
    let endpoint = URL(string: "http://127.0.0.1:\(port)/")!
    let info = try await client.connect(transport: HTTPClientTransport(endpoint: endpoint))
    try check(info.protocolVersion == "2026-07-28", info.protocolVersion)
    let names = try await client.listTools().tools.map(\.name)
    try check(names.contains("code_mode") && names.contains("harness_shortlist"), "hosted tools")
    let resources = try await client.listResources().resources
    try check(resources.contains { $0.uri == "superqode://overview" }, "overview")
    let prompts = try await client.listPrompts().prompts
    try check(prompts.contains { $0.name == "try_supertrace" }, "prompt")
    let card = try await client.readResource(uri: "ui://superqode/overview-card")
    try check(card.contents.first?.mimeType == "text/html;profile=mcp-app", "MCP App resource")
    await client.disconnect()

    // Run the production inspector with a local endpoint. Only this fixture can supply a port.
    func request(_ operation: String, code: String? = nil) async throws -> [String: Any] {
        var values: [String: Any] = ["operation": operation, "version": 1]
        values["code"] = code
        let data = try await Inspector.run(
            request: JSONSerialization.data(withJSONObject: values), endpoint: endpoint)
        guard let reply = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw Failure.mismatch("invalid inspector reply")
        }
        return reply
    }
    let catalog = try await request("catalog")
    let tools = catalog["tools"] as? [[String: Any]]
    try check(catalog["protocolVersion"] as? String == info.protocolVersion &&
              tools?.compactMap { $0["name"] as? String } == names, "inspector discovery")
    let good = try await request("code_mode", code: "6 * 7")
    let content = good["structuredContent"] as? [String: Any]
    try check(content?["result"] as? Int == 42 && good["isError"] as? Bool != true, "Monty expected 42")
    let bad = try await request("code_mode", code: " ")
    try check(bad["isError"] as? Bool == true, "expected tool error")
    let updates = Mutex<[Inspection.Update]>([])
    try await Inspection.run(endpoint: endpoint) { update in
        updates.withLock { $0.append(update) }
    }
    let history = updates.withLock { $0 }
    guard let summary = history.last?.report else { throw Failure.mismatch("no task report") }
    try check(history.first?.state == "working" && history.last?.state == "completed" &&
              Set(history.map(\.taskID)).count == 1, "inspection task lifecycle")
    try check(summary.warnings.isEmpty, summary.warnings.joined(separator: ", "))
    try check(summary.tools == names, "task catalog")
    let report: [String: Any] = [
        "inspection": summary.checks, "task_states": history.map(\.state),
        "protocol": info.protocolVersion, "tools": names, "resources": resources.map(\.uri),
        "prompts": prompts.map(\.name), "advertised": catalog["advertisedExtensions"] ?? [],
    ]
    try FileHandle.standardOutput.write(contentsOf: JSONSerialization.data(withJSONObject: report))
}

func harness(python: String) async throws {
    let process = Process(), input = Pipe(), output = Pipe()
    process.executableURL = URL(fileURLWithPath: python)
    process.arguments = ["-m", "superqode.mcp.harness_server", "--dir", "examples/harnesses"]
    process.standardInput = input
    process.standardOutput = output
    try process.run()
    defer { if process.isRunning { process.terminate() } }
    let client = Client(name: "superqode-probe", version: "1")
    let info = try await client.connect(transport: StdioTransport(
        input: FileDescriptor(rawValue: output.fileHandleForReading.fileDescriptor),
        output: FileDescriptor(rawValue: input.fileHandleForWriting.fileDescriptor)))
    let names = try await client.listTools().tools.map(\.name)
    try check(info.protocolVersion == "2026-07-28", info.protocolVersion)
    let list = try await client.callTool(name: "list_harnesses")
    try check(!list.isError && list.content.compactMap(\.textValue).joined().contains("mcp-docs"), "list")
    let detail = try await client.callTool(name: "describe_harness", arguments: ["harness": "mcp-docs"])
    try check(!detail.isError && detail.content.compactMap(\.textValue).joined().contains("Runtime: builtin"), "describe")
    let missing = try await client.callTool(name: "describe_harness", arguments: ["harness": "missing-probe"])
    try check(missing.isError, "unknown harness must be a tool error")
    try check(Set(names).isSuperset(of: ["list_harnesses", "describe_harness", "run_harness", "code_mode"]),
              "missing harness tools")
    await client.disconnect()
    try input.fileHandleForWriting.close()
    process.waitUntilExit()
    try check(process.terminationStatus == 0, "server exit")
}

do {
    switch CommandLine.arguments.count {
    case 1:
        try await serve()
    case 3:
        guard let port = UInt16(CommandLine.arguments[2]) else { throw Failure.mismatch("invalid port") }
        try await harness(python: CommandLine.arguments[1])
        try await hosted(port: port)
    default:
        throw Failure.mismatch("expected a Python executable and a loopback port")
    }
} catch {
    FileHandle.standardError.write(Data("Probe failed: \(error)\n".utf8))
    exit(1)
}
