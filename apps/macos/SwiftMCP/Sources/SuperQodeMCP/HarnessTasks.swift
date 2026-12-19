import Foundation
import MCP

/// The desktop database owns the task. This stdio process can disappear after any request.
enum HarnessTasks {
    private static func requireTasks(_ context: Server.HandlerContext) throws {
        guard context.protocolVersion == "2026-07-28",
              context.clientCapabilities?.extensions?[ExtensionID.tasks] != nil else {
            throw MCPError.missingRequiredClientCapabilities(
                .init(extensions: [ExtensionID.tasks: [:]]), message: "Declare the Tasks extension")
        }
    }

    static func server() async -> Server {
        let server = Server(name: "dev.superqode/runs", version: "1.0.0",
            capabilities: .init(tools: .init(), extensions: [ExtensionID.tasks: [:]]),
            configuration: .init(protocolVersions: ["2026-07-28"]))
        await server.setHandler(for: ListTools.self) { _, _ in
            .init(tools: [
                Tool(name: "run_harness",
                     description: "Run the configured Mac project in Ask mode. Reuse request_id for delivery retries. Poll tasks/get. Only the user can approve actions.",
                     inputSchema: ["type": "object", "properties": [
                        "prompt": ["type": "string", "minLength": 1, "maxLength": 100000],
                        "request_id": ["type": "string", "minLength": 1, "maxLength": 128]],
                        "required": ["prompt", "request_id"], "additionalProperties": false],
                     execution: .taskRequired),
                Tool(name: "list_harness_runs", description: "Recover recent task IDs for this configuration.")
            ])
        }
        await server.setHandler(for: CallTool.self) { params, context in
            let args = params.arguments ?? [:]
            if params.name == "list_harness_runs", args.isEmpty {
                let data = try await request(["action": "list"])
                return .init(content: [.text(String(decoding: data, as: UTF8.self))])
            }
            try requireTasks(context)
            guard params.name == "run_harness", args.count == 2,
                  let prompt = args["prompt"]?.stringValue, (1...100000).contains(prompt.count),
                  let key = args["request_id"]?.stringValue, (1...128).contains(key.count) else {
                throw MCPError.invalidParams("Supply a prompt and a stable request_id")
            }
            let data = try await request(["action": "submit", "prompt": prompt, "request_id": key])
            return try JSONDecoder().decode(CallTool.Result.self, from: data)
        }
        await server.setHandler(for: GetTask.self) { params, context in
            try requireTasks(context)
            let data = try await request(["action": "get", "taskId": params.taskID])
            return try JSONDecoder().decode(TaskSnapshot.self, from: data)
        }
        await server.setHandler(for: CancelTask.self) { params, context in
            try requireTasks(context)
            _ = try await request(["action": "cancel", "taskId": params.taskID])
            return .init()
        }
        await server.setHandler(for: UpdateTask.self) { _, context in
            try requireTasks(context)
            throw MCPError.invalidParams("Review pending actions on Mac or an authorized iPhone")
        }
        return server
    }

    private static func request(_ fields: [String: String]) async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .utility).async {
                continuation.resume(with: Result { try exchange(fields) })
            }
        }
    }

    private static func exchange(_ fields: [String: String]) throws -> Data {
        let runtime = Bundle.main.executableURL!.deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Resources/runtime")
        let process = Process()
        process.executableURL = runtime.appendingPathComponent("python/bin/python3")
        process.arguments = ["-I", "-B", "-c",
            "import sys; sys.path.insert(0,sys.argv[1]); from superqode.desktop_service.mcp_runs import bridge; bridge()",
            runtime.appendingPathComponent("backend").path]
        process.currentDirectoryURL = runtime
        let input = Pipe(), output = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        try process.run()
        try input.fileHandleForWriting.write(contentsOf: JSONEncoder().encode(fields))
        try input.fileHandleForWriting.close()
        let data = try output.fileHandleForReading.readToEnd() ?? Data()
        process.waitUntilExit()
        guard process.terminationStatus == 0,
              let reply = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw MCPError.internalError("Reconnect the SuperQode background engine and retry with the same request_id")
        }
        if let error = reply["error"] as? String { throw MCPError.invalidParams(error) }
        guard let result = reply["result"] else { throw MCPError.internalError("Missing engine reply") }
        return try JSONSerialization.data(withJSONObject: result)
    }
}
