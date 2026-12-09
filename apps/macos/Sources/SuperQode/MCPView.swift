import AppKit
import SwiftUI

struct MCPToolSummary: Identifiable, Equatable {
  let id: String
  let name: String
  let title: String
  let description: String
}

struct MCPView: View {
  private static let baseURLString = "https://mcp.superqode.dev"
  private static let endpointURLString = "https://mcp.superqode.dev/mcp"
  private static let discoveryURLString = "https://a2a.superqode.dev/.well-known/mcp.json"
  private static let docsURLString = "https://docs.superqode.dev/integrations/hosted-protocols/"

  @State private var loadingDiscover = false
  @State private var discoverLive = false
  @State private var protocolVersion = "2026-07-28"
  @State private var serverVersion = ""
  @State private var tools: [MCPToolSummary] = []
  @State private var discoverError = ""

  @State private var codeSnippet = "[s[\"id\"] for s in overview().get(\"skills\", [])]"
  @State private var runningCode = false
  @State private var codeOutput = ""
  @State private var codeIsError = false
  @State private var codeMeta = ""
  @State private var copiedID = ""

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 24) {
        heroBanner
        flowDiagram
        montyPlayground
        toolsGrid
        connectSection
      }
      .padding(28)
      .frame(maxWidth: 1120, alignment: .leading)
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    .task {
      await fetchDiscoveryAndTools()
    }
  }

  private var heroBanner: some View {
    HStack(alignment: .top, spacing: 16) {
      BrandMark().frame(width: 44, height: 44)
      VStack(alignment: .leading, spacing: 6) {
        HStack(spacing: 10) {
          Text("SuperQode MCP")
            .font(.system(size: 28, weight: .semibold))
          HStack(spacing: 6) {
            Circle()
              .fill(discoverLive ? Color.green : Color.orange)
              .frame(width: 8, height: 8)
            Text(discoverLive ? "Live · \(protocolVersion)\(serverVersion.isEmpty ? "" : " · v\(serverVersion)")" : "MCP \(protocolVersion)")
              .font(.system(size: 11, weight: .semibold, design: .monospaced))
          }
          .padding(.horizontal, 10)
          .padding(.vertical, 5)
          .background((discoverLive ? Color.green : Color.orange).opacity(0.14), in: Capsule())
        }
        Text("Hosted read-only Model Context Protocol 2026-07-28 server at mcp.superqode.dev with dynamic Monty code_mode.")
          .font(.callout)
          .foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
      }
      Spacer(minLength: 12)
      HStack(spacing: 8) {
        Button {
          copyToClipboard(Self.endpointURLString, id: "mcp-url")
        } label: {
          Label(copiedID == "mcp-url" ? "Copied URL" : "Copy MCP URL", systemImage: copiedID == "mcp-url" ? "checkmark" : "doc.on.doc")
        }
        .controlSize(.regular)

        if let url = URL(string: Self.discoveryURLString) {
          Link(destination: url) {
            Label("Open Discovery", systemImage: "arrow.up.right.square")
          }
          .buttonStyle(.bordered)
        }

        Button {
          Task { await fetchDiscoveryAndTools() }
        } label: {
          Image(systemName: "arrow.clockwise")
        }
        .disabled(loadingDiscover)
        .buttonStyle(.bordered)
        .help("Refresh live server/discover and tools/list")
      }
    }
  }

  private var flowDiagram: some View {
    HStack(spacing: 12) {
      flowNode(
        icon: "network",
        accent: .purple,
        title: "Streamable HTTP",
        subtitle: "mcp.superqode.dev/mcp"
      )
      Image(systemName: "arrow.right")
        .font(.system(size: 13, weight: .semibold))
        .foregroundStyle(.secondary)
      flowNode(
        icon: "bolt.shield.fill",
        accent: .green,
        title: "Monty Sandbox",
        subtitle: "8 MB RAM · 1 s · No OS/FS"
      )
      Image(systemName: "arrow.right")
        .font(.system(size: 13, weight: .semibold))
        .foregroundStyle(.secondary)
      flowNode(
        icon: "checkmark.seal.fill",
        accent: .blue,
        title: "Read-Only Skills",
        subtitle: "CacheHint 5m · UI Card"
      )
      Image(systemName: "arrow.right")
        .font(.system(size: 13, weight: .semibold))
        .foregroundStyle(.secondary)
      flowNode(
        icon: "laptopcomputer",
        accent: .orange,
        title: "Local Harnesses",
        subtitle: "Auto mcp_code_mode"
      )
    }
  }

  private var montyPlayground: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(alignment: .center) {
        HStack(spacing: 8) {
          Image(systemName: "play.rectangle.fill")
            .font(.system(size: 16))
            .foregroundStyle(Color.purple)
          Text("Dynamic Monty Code Mode")
            .font(.headline)
        }
        Spacer()
        HStack(spacing: 8) {
          presetButton("List Skills", icon: "list.bullet", code: "[s[\"id\"] for s in overview().get(\"skills\", [])]")
          presetButton("Shortlist Python", icon: "sparkles", code: "[c[\"name\"] for c in shortlist(\"python coding agent\").get(\"candidates\", [])[:5]]")
          presetButton("Block /etc/passwd", icon: "lock.shield", code: "open(\"/etc/passwd\").read()")
        }
      }

      TextEditor(text: $codeSnippet)
        .font(.system(size: 13.5, design: .monospaced))
        .frame(height: 82)
        .padding(10)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(.quaternary, lineWidth: 1))

      HStack(spacing: 12) {
        Button {
          Task { await runLiveCodeMode() }
        } label: {
          Label(runningCode ? "Running in Monty…" : "Run Live Query", systemImage: "play.fill")
        }
        .buttonStyle(.borderedProminent)
        .disabled(runningCode || codeSnippet.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)

        if !codeMeta.isEmpty {
          HStack(spacing: 6) {
            Image(systemName: codeIsError ? "shield.lefthalf.filled" : "checkmark.circle.fill")
            Text(codeMeta)
              .font(.system(size: 12, weight: .semibold, design: .monospaced))
          }
          .foregroundStyle(codeIsError ? .orange : .green)
        }
        Spacer()
        Text("Helpers: overview() · shortlist() · blueprint() · validate() · audit()")
          .font(.system(size: 11, design: .monospaced))
          .foregroundStyle(.secondary)
      }

      if !codeOutput.isEmpty {
        ScrollView {
          Text(codeOutput)
            .font(.system(size: 12.5, design: .monospaced))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(14)
        }
        .frame(maxHeight: 220)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
        .overlay(
          RoundedRectangle(cornerRadius: 10)
            .stroke(codeIsError ? Color.orange.opacity(0.5) : Color.green.opacity(0.45), lineWidth: 1)
        )
      }
    }
    .padding(20)
    .background(.quaternary.opacity(0.24), in: RoundedRectangle(cornerRadius: 14))
  }

  private var toolsGrid: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("LIVE TOOLS (\(tools.count))")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.secondary)
        if !discoverError.isEmpty {
          Text(discoverError)
            .font(.caption)
            .foregroundStyle(.orange)
        }
        Spacer()
      }

      if tools.isEmpty {
        Text(loadingDiscover ? "Connecting to mcp.superqode.dev…" : "Click Refresh to inspect live tools.")
          .font(.callout)
          .foregroundStyle(.secondary)
          .padding(16)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(.quaternary.opacity(0.28), in: RoundedRectangle(cornerRadius: 12))
      } else {
        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
          ForEach(tools) { tool in
            HStack(alignment: .top, spacing: 10) {
              Image(systemName: iconForTool(tool.name))
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(tool.name == "code_mode" ? Color.purple : Color.green)
                .frame(width: 28, height: 28)
                .background((tool.name == "code_mode" ? Color.purple : Color.green).opacity(0.14), in: RoundedRectangle(cornerRadius: 7))
              VStack(alignment: .leading, spacing: 3) {
                Text(tool.name)
                  .font(.system(size: 13, weight: .semibold, design: .monospaced))
                Text(tool.title)
                  .font(.caption)
                  .foregroundStyle(.secondary)
                  .lineLimit(1)
              }
              Spacer(minLength: 0)
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(.quaternary.opacity(0.28), in: RoundedRectangle(cornerRadius: 12))
            .help(tool.description)
          }
        }
      }
    }
  }

  private var connectSection: some View {
    let mcpJSON = """
    {
      "mcpServers": {
        "superqode": { "transport": "http", "url": "https://mcp.superqode.dev/mcp" }
      }
    }
    """
    return HStack(alignment: .top, spacing: 16) {
      VStack(alignment: .leading, spacing: 8) {
        HStack {
          Text("CONNECT CLIENT")
            .font(.system(size: 11, weight: .bold, design: .monospaced))
            .foregroundStyle(.secondary)
          Spacer()
          Button {
            copyToClipboard(mcpJSON, id: "mcp-json")
          } label: {
            Label(copiedID == "mcp-json" ? "Copied" : "Copy JSON", systemImage: copiedID == "mcp-json" ? "checkmark" : "doc.on.doc")
          }
          .buttonStyle(.bordered)
          .controlSize(.small)
        }
        Text(mcpJSON)
          .font(.system(size: 12, design: .monospaced))
          .textSelection(.enabled)
          .padding(12)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
          .overlay(RoundedRectangle(cornerRadius: 10).stroke(.quaternary, lineWidth: 1))
      }
      .frame(maxWidth: .infinity)

      VStack(alignment: .leading, spacing: 10) {
        Text("LINKS")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.secondary)
        if let url = URL(string: Self.discoveryURLString) {
          Link(destination: url) {
            Label("Open /.well-known/mcp.json", systemImage: "arrow.up.right.square")
              .frame(maxWidth: .infinity, alignment: .leading)
          }
          .buttonStyle(.bordered)
        }
        if let docs = URL(string: Self.docsURLString) {
          Link(destination: docs) {
            Label("Hosted Protocols Docs", systemImage: "book")
              .frame(maxWidth: .infinity, alignment: .leading)
          }
          .buttonStyle(.bordered)
        }
      }
      .frame(width: 240)
    }
  }

  private func flowNode(icon: String, accent: Color, title: String, subtitle: String) -> some View {
    HStack(spacing: 10) {
      Image(systemName: icon)
        .font(.system(size: 16, weight: .semibold))
        .foregroundStyle(accent)
        .frame(width: 32, height: 32)
        .background(accent.opacity(0.14), in: RoundedRectangle(cornerRadius: 8))
      VStack(alignment: .leading, spacing: 2) {
        Text(title)
          .font(.system(size: 12.5, weight: .semibold))
          .lineLimit(1)
        Text(subtitle)
          .font(.system(size: 11, design: .monospaced))
          .foregroundStyle(.secondary)
          .lineLimit(1)
      }
      Spacer(minLength: 0)
    }
    .padding(.horizontal, 12)
    .padding(.vertical, 10)
    .frame(maxWidth: .infinity)
    .background(.quaternary.opacity(0.28), in: RoundedRectangle(cornerRadius: 12))
  }

  private func iconForTool(_ name: String) -> String {
    switch name {
    case "code_mode": return "chevron.left.forwardslash.chevron.right"
    case "harness_shortlist": return "list.star"
    case "factory_blueprint": return "building.2"
    case "factory_validate": return "checkmark.shield"
    case "supergauge_audit": return "gauge.with.dots.needle.67percent"
    default: return "sparkles"
    }
  }

  private func presetButton(_ label: String, icon: String, code: String) -> some View {
    Button {
      codeSnippet = code
    } label: {
      Label(label, systemImage: icon)
    }
    .buttonStyle(.bordered)
    .controlSize(.small)
  }

  private func copyToClipboard(_ text: String, id: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(text, forType: .string)
    copiedID = id
  }

  private func postMCP(method: String, params: [String: Any], headers: [String: String] = [:]) async throws -> [String: Any] {
    guard let url = URL(string: Self.baseURLString + "/") else { throw URLError(.badURL) }
    var req = URLRequest(url: url)
    req.httpMethod = "POST"
    req.timeoutInterval = 20
    req.setValue("application/json", forHTTPHeaderField: "Content-Type")
    req.setValue("application/json, text/event-stream", forHTTPHeaderField: "Accept")
    for (k, v) in headers { req.setValue(v, forHTTPHeaderField: k) }
    req.httpBody = try JSONSerialization.data(withJSONObject: ["jsonrpc": "2.0", "id": 1, "method": method, "params": params])
    let (data, _) = try await URLSession.shared.data(for: req)
    guard let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
      throw URLError(.cannotParseResponse)
    }
    return obj
  }

  private func fetchDiscoveryAndTools() async {
    loadingDiscover = true
    discoverError = ""
    defer { loadingDiscover = false }
    do {
      let discover = try await postMCP(
        method: "server/discover",
        params: [
          "_meta": [
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": [String: Any](),
          ]
        ],
        headers: ["Mcp-Method": "server/discover", "Mcp-Protocol-Version": "2026-07-28"]
      )
      if let result = discover["result"] as? [String: Any] {
        if let versions = result["supportedVersions"] as? [String], let first = versions.first {
          protocolVersion = first
        }
        if let meta = result["_meta"] as? [String: Any],
           let info = meta["io.modelcontextprotocol/serverInfo"] as? [String: Any],
           let ver = info["version"] as? String {
          serverVersion = ver
        }
        discoverLive = true
      }

      let toolsResp = try await postMCP(method: "tools/list", params: [:])
      if let result = toolsResp["result"] as? [String: Any],
         let rawTools = result["tools"] as? [[String: Any]] {
        tools = rawTools.compactMap { item in
          guard let name = item["name"] as? String else { return nil }
          return MCPToolSummary(
            id: name,
            name: name,
            title: (item["title"] as? String) ?? name,
            description: (item["description"] as? String) ?? ""
          )
        }
      }
    } catch {
      discoverError = error.localizedDescription
    }
  }

  private func runLiveCodeMode() async {
    runningCode = true
    codeOutput = ""
    codeMeta = ""
    codeIsError = false
    defer { runningCode = false }
    let start = Date()
    do {
      let resp = try await postMCP(
        method: "tools/call",
        params: ["name": "code_mode", "arguments": ["code": codeSnippet]]
      )
      let ms = Int(Date().timeIntervalSince(start) * 1000)
      if let result = resp["result"] as? [String: Any] {
        let isErr = (result["isError"] as? Bool) ?? false
        codeIsError = isErr
        codeMeta = isErr ? "Blocked in Monty (\(ms) ms)" : "OK (\(ms) ms)"
        let pretty = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
        codeOutput = String(data: pretty, encoding: .utf8) ?? ""
      }
    } catch {
      codeIsError = true
      codeMeta = "Request failed"
      codeOutput = error.localizedDescription
    }
  }
}
