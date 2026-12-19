import Foundation
import Testing
import MCP
@testable import Inspector

@Test func catalogFollowsCursors() async throws {
    let tools = try await Inspector.catalog { cursor in
        let name = cursor ?? "first"
        return .init(tools: [Tool(name: name, description: nil, inputSchema: [:])],
                     nextCursor: cursor == nil ? "second" : nil)
    }
    #expect(tools.map(\.name) == ["first", "second"])
}

@Test func repeatedCursorIsRejected() async {
    await #expect(throws: Inspector.Failure.invalidCatalog) {
        _ = try await Inspector.catalog { _ in .init(tools: [], nextCursor: "loop") }
    }
}

@Test func duplicateToolsAreRejected() async {
    let tool = Tool(name: "lookup", description: nil, inputSchema: [:])
    await #expect(throws: Inspector.Failure.invalidCatalog) {
        _ = try await Inspector.catalog { _ in .init(tools: [tool, tool]) }
    }
}

@Test(arguments: ["2025-11-25", "2026-07-28"])
func taskLifecycle(version: String) async throws {
    let server = Server(info: .init(name: "tasks", version: "1"),
                        configuration: .init(protocolVersions: [version]))
    await server.serveTasks(with: TaskManager(configuration: [.pollInterval(.milliseconds(20))]))
    await server.addTool(Tool(name: "report", description: "Fixture",
                              inputSchema: ["type": "object"], execution: .taskOptional)) { _, context in
        try await context.runAsTask { task in
            await task.setStatusMessage("Checking")
            return .text("done")
        }
    }
    await server.addTool(Tool(name: "wait", description: "Cancellation fixture",
                              inputSchema: ["type": "object"], execution: .taskOptional)) { _, context in
        try await context.runAsTask { _ in
            try await Task.sleep(for: .seconds(30))
            return .text("unexpected")
        }
    }
    let (local, remote) = InMemoryTransport.makePair()
    try await server.start(transport: remote)
    let client = Client(name: "test", version: "1", configuration: [.tasks(augmentation: .whenSupported)])
    let info = try await client.connect(transport: local)
    #expect(info.protocolVersion == version)
    _ = try await client.listTools()
    guard case .task(let handle) = try await client.submitToolCall(name: "report") else {
        Issue.record("Expected a task handle")
        return
    }
    let result = try await handle.result()
    #expect(result.content.first?.textValue == "done")
    if case .task(let pending) = try await client.submitToolCall(name: "wait") {
        try await pending.cancel()
        let status = try await pending.snapshot().status
        #expect(status == .cancelled)
    } else {
        Issue.record("Expected a cancellable task")
    }
    await client.disconnect()
    await server.stop()
}

@Test(arguments: ["events/list", "events/stream", "ui/initialize", "tools/call", "run_harness"])
func undeployedOperationsAreRejected(operation: String) async throws {
    let request = try JSONSerialization.data(withJSONObject: ["version": 1, "operation": operation])
    await #expect(throws: Inspector.Failure.invalidRequest) {
        _ = try await Inspector.run(request: request, endpoint: URL(string: "http://127.0.0.1:1/")!)
    }
}

@Test func inspectorServerFeatures() async throws {
    let server = try await Inspection.server(endpoint: URL(string: "http://127.0.0.1:1/")!)
    let (local, remote) = InMemoryTransport.makePair()
    try await server.start(transport: remote)
    let client = Client(name: "inspection-test", version: "1", capabilities: [.ui, .elicitation],
                        configuration: [.tasks(augmentation: .whenSupported)])
    await client.setElicitationHandler { _, _ in .decline }
    _ = try await client.connect(transport: local)
    let tools = try await client.listTools().tools
    let view = try #require(tools.first?.ui?.resourceURI)
    let document = try await client.readAppResource(uri: view)
    #expect(document.html.contains("Reading an inspection"))
    let page = try await client.listSkills()
    let entry = try #require(page.skills.first)
    let guide = try await client.loadSkill(entry)
    #expect(guide.content.contains("inspect_superqode"))
    let completion = try await client.complete(promptName: "review_inspection", argumentName: "focus",
                                               argumentValue: "res")
    #expect(completion.completion.values == ["resources"])
    let prompt = try await client.getPrompt(name: "review_inspection", arguments: ["focus": "resources"])
    #expect(prompt.messages.first?.content.textValue?.contains("resources") == true)
    let result = try await client.callTool(name: Inspection.toolName, arguments: ["confirm": true])
    #expect(result.isError)
    #expect(result.content.first?.textValue?.contains("declined") == true)
    await client.disconnect()
    await server.stop()
}
