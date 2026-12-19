import Foundation
import MCP

public enum Inspector {
    public enum Failure: Error { case invalidRequest, invalidCatalog, responseTooLarge }

    struct Catalog: Encodable {
        let protocolVersion: String
        let serverVersion: String
        let tools: [Tool]
        // Peer declarations are diagnostic only. A declaration does not enable a feature.
        let advertisedExtensions: [String]
    }

    public static func run(request: Data, endpoint: URL) async throws -> Data {
        struct Request: Decodable {
            let version: Int
            let operation: String
            let code: String?
        }
        let query = try JSONDecoder().decode(Request.self, from: request)
        guard query.version == 1,
              (query.operation == "catalog" && query.code == nil)
              || (query.operation == "code_mode" && (1...8192).contains(query.code?.utf8.count ?? 0))
        else { throw Failure.invalidRequest }

        let transport = HTTPClientTransport(
            endpoint: endpoint, maximumMessageLength: 1 << 20, opensStandaloneStream: false)
        let client = Client(name: "superqode-mac-inspector", version: "1")
        do {
            let info = try await client.connect(transport: transport)
            let data: Data
            if let code = query.code {
                let result = try await client.callTool(name: "code_mode", arguments: ["code": .string(code)])
                data = try JSONEncoder().encode(result)
            } else {
                let tools = try await catalog { try await client.listTools(cursor: $0) }
                data = try JSONEncoder().encode(Catalog(
                    protocolVersion: info.protocolVersion, serverVersion: info.serverInfo?.version ?? "",
                    tools: tools, advertisedExtensions: (info.capabilities.extensions ?? [:]).keys.sorted()))
            }
            guard data.count <= 1 << 20 else { throw Failure.responseTooLarge }
            await client.disconnect()
            return data
        } catch {
            await client.disconnect()
            throw error
        }
    }

    static func catalog(fetch: (String?) async throws -> ListTools.Result) async throws -> [Tool] {
        let tools: [Tool] = try await pages { cursor in
            let page = try await fetch(cursor)
            return (page.tools, page.nextCursor)
        }
        var names = Set<String>()
        guard tools.allSatisfy({ !$0.name.isEmpty && names.insert($0.name).inserted })
        else { throw Failure.invalidCatalog }
        return tools
    }

    static func pages<Item>(_ fetch: (String?) async throws -> ([Item], String?)) async throws -> [Item] {
        var items = [Item]()
        var seen = Set<String>()
        var cursor: String?
        for _ in 0..<32 {
            let (page, nextCursor) = try await fetch(cursor)
            guard items.count + page.count <= 512 else { throw Failure.invalidCatalog }
            items += page
            guard let next = nextCursor else { return items }
            guard seen.insert(next).inserted else { throw Failure.invalidCatalog }
            cursor = next
        }
        throw Failure.invalidCatalog
    }
}
