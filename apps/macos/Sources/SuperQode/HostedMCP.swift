import Foundation

/// Only the public hosted inspector uses this client. Private tools stay in the engine.
struct HostedMCP {
  static let endpoint = URL(string: "https://mcp.superqode.dev/mcp")!
  static let wireVersion = "2026-07-28"
  static let bundledHelper: URL? = {
    guard #available(macOS 15, *),
      let executable = Bundle.main.executableURL else { return nil }
    let url = executable.deletingLastPathComponent().appendingPathComponent("SuperQodeMCP")
    return FileManager.default.isExecutableFile(atPath: url.path) ? url : nil
  }()

  var helper: URL? = bundledHelper
  var session: URLSession = .shared

  struct Catalog: Decodable {
    let protocolVersion: String
    let serverVersion: String
    let tools: [MCPToolSummary]
    let advertisedExtensions: [String]?
  }

  enum Failure: LocalizedError {
    case invalid, limit, helperFailed, rpc(Int), http(Int)
    var errorDescription: String? {
      switch self {
      case .invalid: return "Invalid response from the hosted MCP server."
      case .limit: return "Hosted MCP request or response exceeded the inspector limits."
      case .helperFailed: return "The Swift MCP request failed. Check your connection."
      case .rpc(let code): return "MCP error \(code)"
      case .http(429): return "Public MCP request limit reached. Wait one minute before trying again."
      case .http(let code): return "MCP server returned HTTP \(code)"
      }
    }
  }

  func catalog() async throws -> Catalog {
    let catalog: Catalog
    if let helper {
      let data = try await Self.invoke(helper, request: ["version": 1, "operation": "catalog"])
      catalog = try JSONDecoder().decode(Catalog.self, from: data)
    } else {
      let discovery = try await post("server/discover")
      guard let versions = discovery["supportedVersions"] as? [String],
        versions.contains(Self.wireVersion) else { throw Failure.invalid }
      let meta = discovery["_meta"] as? [String: Any]
      let info = meta?["io.modelcontextprotocol/serverInfo"] as? [String: Any]
      var tools = [MCPToolSummary]()
      var cursors = Set<String>()
      var params = [String: Any]()
      while true {
        let page = try await post("tools/list", params)
        guard let items = page["tools"] as? [[String: Any]] else { throw Failure.invalid }
        tools += try JSONDecoder().decode([MCPToolSummary].self,
          from: JSONSerialization.data(withJSONObject: items))
        guard tools.count <= 512 else { throw Failure.limit }
        guard let next = page["nextCursor"] else { break }
        guard let cursor = next as? String, cursors.insert(cursor).inserted, cursors.count < 32
          else { throw Failure.invalid }
        params = ["cursor": cursor]
      }
      catalog = Catalog(protocolVersion: Self.wireVersion, serverVersion: info?["version"] as? String ?? "",
                        tools: tools, advertisedExtensions: nil)
    }
    guard !catalog.protocolVersion.isEmpty, Set(catalog.tools.map(\.name)).count == catalog.tools.count,
      !catalog.tools.contains(where: { $0.name.isEmpty }) else { throw Failure.invalid }
    return catalog
  }

  func codeMode(_ code: String) async throws -> (isError: Bool, output: String) {
    guard (1...8192).contains(code.utf8.count) else { throw Failure.limit }
    let result: [String: Any]
    if let helper {
      let data = try await Self.invoke(helper, request: ["version": 1, "operation": "code_mode", "code": code])
      guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        else { throw Failure.invalid }
      result = object
    } else {
      result = try await post("tools/call", ["name": "code_mode", "arguments": ["code": code]])
    }
    guard result["content"] is [Any], result["isError"] == nil || result["isError"] is Bool
      else { throw Failure.invalid }
    let data = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
    return (result["isError"] as? Bool ?? false, String(decoding: data, as: UTF8.self))
  }

  // macOS 14 and unpackaged SwiftPM builds use the hosted server's JSON response mode.
  private func post(_ method: String, _ params: [String: Any] = [:]) async throws -> [String: Any] {
    var request = URLRequest(url: Self.endpoint, timeoutInterval: 20)
    request.httpMethod = "POST"
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    request.setValue("application/json, text/event-stream", forHTTPHeaderField: "Accept")
    request.setValue(method, forHTTPHeaderField: "Mcp-Method")
    request.setValue(Self.wireVersion, forHTTPHeaderField: "Mcp-Protocol-Version")
    request.setValue(params["name"] as? String, forHTTPHeaderField: "Mcp-Name")
    let id = UUID().uuidString
    var body = params
    body["_meta"] = ["io.modelcontextprotocol/protocolVersion": Self.wireVersion,
                     "io.modelcontextprotocol/clientCapabilities": [String: Any]()] as [String: Any]
    request.httpBody = try JSONSerialization.data(withJSONObject:
      ["jsonrpc": "2.0", "id": id, "method": method, "params": body])
    let (data, response) = try await session.data(for: request)
    guard let http = response as? HTTPURLResponse else { throw Failure.invalid }
    guard (200..<300).contains(http.statusCode) else { throw Failure.http(http.statusCode) }
    guard data.count <= 1 << 20 else { throw Failure.limit }
    guard let envelope = try JSONSerialization.jsonObject(with: data) as? [String: Any],
      envelope["jsonrpc"] as? String == "2.0", envelope["id"] as? String == id else { throw Failure.invalid }
    if let error = envelope["error"] as? [String: Any] { throw Failure.rpc(error["code"] as? Int ?? -1) }
    guard let result = envelope["result"] as? [String: Any] else { throw Failure.invalid }
    return result
  }

  // Never retry with the other transport after launch. The tool may have already run.
  private static func invoke(_ url: URL, request: [String: Any]) async throws -> Data {
    let data = try JSONSerialization.data(withJSONObject: request)
    let child = Process(), input = Pipe(), output = Pipe()
    child.executableURL = url
    child.standardInput = input
    child.standardOutput = output
    child.standardError = FileHandle.nullDevice
    child.environment = [:]
    child.currentDirectoryURL = URL(fileURLWithPath: "/")
    try Task.checkCancellation()
    try child.run()
    let stop = { @Sendable in if child.isRunning { child.terminate() } }
    return try await withTaskCancellationHandler {
      let deadline = DispatchWorkItem(block: stop)
      DispatchQueue.global().asyncAfter(deadline: .now() + 25, execute: deadline)
      defer { deadline.cancel() }
      let response: Data = try await withCheckedThrowingContinuation { continuation in
        DispatchQueue.global(qos: .userInitiated).async {
          do {
            let writer = input.fileHandleForWriting
            _ = fcntl(writer.fileDescriptor, F_SETNOSIGPIPE, 1)
            try writer.write(contentsOf: data)
            try writer.close()
            let bytes = try output.fileHandleForReading.readToEnd() ?? Data()
            child.waitUntilExit()
            if child.terminationStatus == 75 { throw Failure.http(429) }
            guard child.terminationStatus == 0 else { throw Failure.helperFailed }
            continuation.resume(returning: bytes)
          } catch {
            stop()
            continuation.resume(throwing: error)
          }
        }
      }
      try Task.checkCancellation()
      return response
    } onCancel: { stop() }
  }
}
