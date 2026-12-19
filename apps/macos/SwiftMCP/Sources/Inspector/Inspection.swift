import Foundation
import MCP

/// A read-only SuperQode server. Only the app and the CLI choose the destination.
public enum Inspection {
    public static let endpoint = URL(string: "https://mcp.superqode.dev/mcp")!
    public static let toolName = "inspect_superqode"
    public enum Failure: Error { case rateLimited }
    public static let retryMessage = "Public MCP request limit reached. Wait one minute before trying again."
    static let latestURI = "superqode://inspection/latest"
    private actor Latest {
        private var report: Report?
        func store(_ value: Report) { report = value }
        func read(_ section: String?) throws -> String {
            guard let report else { return "null" }
            let data = try JSONEncoder().encode(report)
            guard let section else { return String(decoding: data, as: UTF8.self) }
            let lists = ["tools": report.tools, "prompts": report.prompts, "resources": report.resources,
                         "checks": report.checks, "warnings": report.warnings]
            guard let values = lists[section] else { throw MCPError.invalidParams("Unknown report section") }
            return String(decoding: try JSONEncoder().encode(values), as: UTF8.self)
        }
    }

    static let viewURI = "ui://superqode/inspection.html"
    static let guide = """
    ---
    name: inspect-superqode
    description: Inspect SuperQode's public MCP service and interpret the compatibility report.
    ---
    Run inspect_superqode once. Wait for its task result. Report the negotiated protocol,
    catalog counts and failed checks. A resource with the MCP Apps MIME type proves only
    that the document can be retrieved. Do not execute its HTML or follow embedded links.
    Distinguish the local inspection task from remote job support.
    """

    public struct Report: Codable, Sendable {
        public let protocolVersion: String
        public let tools: [String]
        public let prompts: [String]
        public let resources: [String]
        public let checks: [String]
        public let warnings: [String]
        public var summary: String {
            (["MCP \(protocolVersion) · \(tools.count) tools · \(prompts.count) prompts · \(resources.count) resources"]
             + checks.map { "✓ " + $0 } + warnings.map { "• " + $0 }).joined(separator: "\n")
        }
    }

    public static func server(endpoint: URL = endpoint) async throws -> Server {
        let server = Server(name: "dev.superqode/inspector", version: "1.0.0")
        let tasks = TaskManager(configuration: .init(
            defaultTimeToLive: .seconds(300), pollInterval: .milliseconds(150), maximumActiveTasks: 4))
        await server.serveTasks(with: tasks)
        let latest = Latest()
        await server.addResource(Resource(name: "latest-inspection", uri: latestURI,
            description: "Most recent completed report in this session, or null before the first run.",
            mimeType: "application/json")) { _ in
            [.text(try await latest.read(nil), uri: latestURI, mimeType: "application/json")]
        }
        let template = "superqode://inspection/latest/{section}"
        try await server.addResourceTemplate(Resource.Template(uriTemplate: template, name: "inspection-section",
            mimeType: "application/json")) { uri, variables, _ in
            [.text(try await latest.read(variables["section"]), uri: uri, mimeType: "application/json")]
        }
        await server.addCompletion(for: .resource(uri: template), argument: "section") { params, _ in
            Complete.Result(values: ["tools", "prompts", "resources", "checks", "warnings"].filter {
                $0.hasPrefix(params.argument.value.lowercased())
            })
        }
        await server.setHandler(for: SubscribeToResource.self) { _, _ in .init() }
        await server.setHandler(for: UnsubscribeFromResource.self) { _, _ in .init() }
        let skill = try SkillPackage(path: "superqode/inspect-superqode",
                                     files: ["SKILL.md": Data(guide.utf8)])
        await server.serveSkills([skill])
        let view = try UIResource(uri: viewURI, name: "inspection", html: """
            <!doctype html><html lang="en"><meta charset="utf-8"><title>SuperQode inspection</title>
            <main><h2>Reading an inspection</h2><p>Check the protocol date and the number of tools,
            prompts and resources in the tool result. Review warnings before enabling a workflow.</p>
            <p>Task status belongs to the local inspector. The public endpoint only supplies data.</p></main></html>
            """, title: "Reading an inspection", ui: UIResourceMetadata(prefersBorder: true))
        await server.serveAppResources([view])
        await server.addPrompt(Prompt(name: "review_inspection", description: "Review an MCP report",
            arguments: [.init(name: "focus", description: "Topic", isRequired: false)])) { args, _ in
            let focus = args["focus"] ?? "compatibility"
            return GetPrompt.Result(messages: [.user(
                "Run inspect_superqode once and explain the findings for \(focus). Separate observed checks from warnings.")])
        }
        await server.addCompletion(for: .prompt(named: "review_inspection"), argument: "focus") { params, _ in
            Complete.Result(values: ["compatibility", "tools", "resources", "prompts"].filter {
                $0.hasPrefix(params.argument.value.lowercased())
            })
        }
        var tool = Tool(name: toolName, description: "Read the public SuperQode MCP catalog and inspect its resources and prompts.",
            inputSchema: ["type": "object", "properties": [
                "confirm": ["type": "boolean", "description": "Request explicit confirmation before connecting"]
            ], "additionalProperties": false],
            execution: .taskOptional)
        tool.ui = UIToolMetadata(resourceURI: view.uri)
        await server.addTool(tool) { [weak server] args, context in
            guard args.keys.allSatisfy({ $0 == "confirm" }),
                  args["confirm"] == nil || args["confirm"]?.boolValue != nil else {
                throw MCPError.invalidParams("Only an optional boolean confirm is accepted")
            }
            guard let server else { throw MCPError.internalError("Inspector stopped") }
            return try await context.runAsTask { task in
                if args["confirm"]?.boolValue == true {
                    guard task.handlerContext.clientCapabilities?.elicitation?.form != nil else {
                        return .error("This client cannot request confirmation. No connection made.")
                    }
                    let reply = try await task.requestElicitation(
                        message: "Check SuperQode's public MCP service now?",
                        requestedSchema: Elicitation.RequestedSchema(
                            properties: ["connect": ["type": "boolean"]], requiredProperties: ["connect"]))
                    guard reply.action == .accept, reply.content?["connect"]?.boolValue == true else {
                        return .error("Inspection declined. No connection made.")
                    }
                }
                let report: Report
                do {
                    report = try await inspect(endpoint) { index, message in
                        try Task.checkCancellation()
                        await task.setStatusMessage(message)
                        try await task.reportProgress(Double(index), total: 6, message: message)
                    }
                } catch MCPError.transportError(let status as HTTPStatusError) where status.statusCode == 429 {
                    return .error(retryMessage)
                }
                let result = try CallTool.Result.structured(report, content: [.text(report.summary)])
                try Task.checkCancellation()
                await latest.store(report)
                try? await server.notify(ResourceUpdatedNotification.message(uri: latestURI))
                return result
            }
        }
        return server
    }

    private static func inspect(_ url: URL, progress: (Int, String) async throws -> Void) async throws -> Report {
        let client = Client(name: "superqode-audit", version: "1", capabilities: [.ui])
        do {
            try await progress(0, "Connecting to the public service")
            let info = try await client.connect(transport: HTTPClientTransport(
                endpoint: url, maximumMessageLength: 1 << 20, opensStandaloneStream: false))
            var checks = [String]()
            var warnings = [String]()
            try await progress(1, "Checking tool definitions")
            let tools = try await Inspector.catalog { try await client.listTools(cursor: $0) }
            let names = tools.map(\.name)
            let expected = ["harness_shortlist", "factory_blueprint", "factory_validate", "supergauge_audit",
                            "superqode_overview", "supertrace_demo", "code_mode"]
            let missing = expected.filter { !names.contains($0) }
            if missing.isEmpty { checks.append("All seven SuperQode tools listed") }
            else { warnings.append("Missing tools: " + missing.joined(separator: ", ")) }

            #if canImport(FoundationModels)
            if #available(macOS 26, *) {
                // Conversion only. These tools never enter a session or bypass the host approval path.
                let visible = tools.filter(\.isVisibleToModel)
                let unsupported = visible.filter { tool in
                    (try? Client.LanguageModelTool(tool, client: client, approval: { _, _ in false })) == nil
                }
                if unsupported.isEmpty {
                    checks.append("Foundation Models accepted \(visible.count) tool schemas")
                } else {
                    warnings.append("Unsupported Foundation Models schemas: " + unsupported.map(\.name).joined(separator: ", "))
                }
            }
            #endif
            try await progress(2, "Reading the overview")
            let resources: [Resource] = try await Inspector.pages { cursor in
                let page = try await client.listResources(cursor: cursor)
                return (page.resources, page.nextCursor)
            }
            if resources.contains(where: { $0.uri == "superqode://overview" }),
               let first = try await client.readResource(uri: "superqode://overview").contents.first,
               case .text(let text) = first.body,
               (try? JSONSerialization.jsonObject(with: Data(text.utf8))) is [String: Any] {
                checks.append("Overview returned a JSON object")
            } else { warnings.append("Overview missing or invalid") }

            try await progress(3, "Verifying the Apps resource")
            if let card = resources.first(where: { $0.uri == "ui://superqode/overview-card" }),
               let view = try? await client.readAppResource(uri: card.uri, listing: card), !view.html.isEmpty {
                checks.append("MCP Apps document retrieved without executing HTML")
            } else { warnings.append("Apps document missing or unreadable") }

            try await progress(4, "Checking prompt expansion")
            let prompts: [Prompt] = try await Inspector.pages { cursor in
                let page = try await client.listPrompts(cursor: cursor)
                return (page.prompts, page.nextCursor)
            }
            if prompts.contains(where: { $0.name == "compare_harnesses" }),
               let first = try await client.getPrompt(name: "compare_harnesses",
                   arguments: ["constraints": "inspection"]).messages.first,
               first.content.textValue?.contains("inspection") == true {
                checks.append("Prompt expanded the supplied argument")
            } else { warnings.append("Prompt expansion unavailable") }

            try await progress(5, "Comparing the Server Card with discovery")
            if let card = try? await ServerCard.fetch(from: ServerCard.url(forEndpoint: url)) {
                // Reuse connect's negotiated identity. Opening the catalog plus this inspection
                // must fit the public ten-request window, including the Server Card GET.
                let compatible = card.remotes?.contains {
                    $0.type == .streamableHTTP && ($0.supportedProtocolVersions?.contains(info.protocolVersion) ?? true)
                } == true
                if let peer = info.serverInfo, card.name == peer.name, card.version == peer.version, compatible {
                    checks.append("Server Card agrees with discovery")
                } else { warnings.append("Server Card identity or protocol differs from discovery") }
            } else { warnings.append("No readable Server Card at this endpoint") }
            try await progress(6, "Inspection complete")
            await client.disconnect()
            return Report(protocolVersion: info.protocolVersion, tools: names, prompts: prompts.map(\.name),
                          resources: resources.map(\.uri), checks: checks, warnings: warnings)
        } catch {
            await client.disconnect()
            throw error
        }
    }
}
