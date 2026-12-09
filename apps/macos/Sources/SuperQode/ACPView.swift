import AppKit
import SwiftUI

struct ACPView: View {
  private static let hostedURLString = "https://acp.superqode.dev"
  private static let hostedAcpPathString = "https://acp.superqode.dev/acp"
  private static let discoveryURLString = "https://a2a.superqode.dev/.well-known/acp.json"
  private static let docsURLString = "https://docs.superqode.dev/advanced/acp-agent-server/"

  @State private var testingHosted = false
  @State private var hostedLive = false
  @State private var connectionID = ""
  @State private var agentName = "superqode"
  @State private var agentVersion = ""
  @State private var liveOutput = ""
  @State private var liveStatus = ""
  @State private var liveFailed = false
  @State private var copiedID = ""

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 24) {
        headerSection
        boundarySection
        liveHostedTesterSection
        localWorkbenchSection
      }
      .padding(28)
      .frame(maxWidth: 1120, alignment: .leading)
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    .task {
      await testHostedACP()
    }
  }

  private var headerSection: some View {
    HStack(alignment: .top, spacing: 16) {
      BrandMark().frame(width: 44, height: 44)
      VStack(alignment: .leading, spacing: 6) {
        HStack(spacing: 10) {
          Text("SuperQode ACP")
            .font(.system(size: 28, weight: .semibold))
          statusBadge
        }
        Text(
          "Agent Client Protocol 1.1 in two clean layers: a hosted read-only Streamable HTTP advisor at acp.superqode.dev (zero key, zero shell) and local Workbench over stdio for Zed, JetBrains, and Neovim in auto mode."
        )
        .font(.callout)
        .foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)
      }
      Spacer(minLength: 12)
      HStack(spacing: 8) {
        Button {
          copyToClipboard(Self.hostedURLString, id: "acp-url")
        } label: {
          Label(
            copiedID == "acp-url" ? "Copied URL" : "Copy ACP URL",
            systemImage: copiedID == "acp-url" ? "checkmark" : "doc.on.doc"
          )
        }
        .controlSize(.regular)

        if let url = URL(string: Self.discoveryURLString) {
          Link(destination: url) {
            Label("Open Discovery", systemImage: "arrow.up.right.square")
          }
          .buttonStyle(.bordered)
        }
      }
    }
  }

  private var statusBadge: some View {
    HStack(spacing: 6) {
      Circle()
        .fill(hostedLive ? Color.green : Color.orange)
        .frame(width: 8, height: 8)
      Text(hostedLive ? "Live · ACP 1.1\(agentVersion.isEmpty ? "" : " · v\(agentVersion)")" : "ACP 1.1")
        .font(.system(size: 11, weight: .semibold, design: .monospaced))
    }
    .padding(.horizontal, 10)
    .padding(.vertical, 5)
    .background((hostedLive ? Color.green : Color.orange).opacity(0.14), in: Capsule())
  }

  private var boundarySection: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("HOSTED VS. LOCAL WORKBENCH")
        .font(.system(size: 11, weight: .bold, design: .monospaced))
        .foregroundStyle(.secondary)

      HStack(alignment: .top, spacing: 12) {
        VStack(alignment: .leading, spacing: 8) {
          HStack {
            Text("Hosted Read-Only ACP 1.1")
              .font(.headline)
            Spacer()
            Pill(title: "Zero API Key", color: .green)
          }
          Text(Self.hostedURLString)
            .font(.system(size: 12, weight: .semibold, design: .monospaced))
            .textSelection(.enabled)
          Text(
            "Streamable HTTP endpoint for read-only slash commands (/shortlist, /blueprint, /validate, /audit, /help). Zero shell execution, zero repository access, and zero model spend on Cloud Run."
          )
          .font(.caption)
          .foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
          Text("Discovery: \(Self.discoveryURLString)")
            .font(.system(size: 11, design: .monospaced))
            .foregroundStyle(.secondary)
            .textSelection(.enabled)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.quaternary.opacity(0.32), in: RoundedRectangle(cornerRadius: 12))

        VStack(alignment: .leading, spacing: 8) {
          HStack {
            Text("Local Workbench over ACP")
              .font(.headline)
            Spacer()
            Pill(title: "Auto Mode · BYOK", color: .purple)
          }
          Text("uvx superqode==2.37.14 serve acp")
            .font(.system(size: 12, weight: .semibold, design: .monospaced))
            .textSelection(.enabled)
          Text(
            "Runs locally over stdio in Zed, JetBrains, or Neovim with your own API key (or Ollama). Safe reads, edits, and tests run automatically; only destructive shell commands (rm -rf, git push, reset --hard, DROP TABLE) or secret writes (.env, .ssh, .pem) prompt via request_permission."
          )
          .font(.caption)
          .foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
          Text("Pass --mode ask to require confirmation for every tool call.")
            .font(.system(size: 11, design: .monospaced))
            .foregroundStyle(.secondary)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.quaternary.opacity(0.32), in: RoundedRectangle(cornerRadius: 12))
      }
    }
  }

  private var liveHostedTesterSection: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("LIVE HOSTED ACP 1.1 CHECK")
            .font(.system(size: 11, weight: .bold, design: .monospaced))
            .foregroundStyle(.secondary)
          Text("Tests POST https://acp.superqode.dev/ (initialize) → POST /acp (session/new) → DELETE /acp cleanly.")
            .font(.caption)
            .foregroundStyle(.secondary)
        }
        Spacer()
        Button {
          Task { await testHostedACP() }
        } label: {
          Label(testingHosted ? "Testing…" : "Run Live ACP Test", systemImage: "play.fill")
        }
        .buttonStyle(.borderedProminent)
        .disabled(testingHosted)
      }

      HStack(spacing: 8) {
        Pill(title: "/shortlist", color: .blue)
        Pill(title: "/blueprint", color: .purple)
        Pill(title: "/validate", color: .green)
        Pill(title: "/audit", color: .orange)
        Pill(title: "/help", color: .secondary)
        if !connectionID.isEmpty {
          Text("Acp-Connection-Id: \(connectionID)")
            .font(.system(size: 11, design: .monospaced))
            .foregroundStyle(.secondary)
            .lineLimit(1)
        }
      }

      if !liveStatus.isEmpty {
        Text(liveStatus)
          .font(.system(size: 11.5, weight: .semibold, design: .monospaced))
          .foregroundStyle(liveFailed ? .orange : .green)
      }

      if !liveOutput.isEmpty {
        ScrollView {
          Text(liveOutput)
            .font(.system(size: 12, design: .monospaced))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12)
        }
        .frame(maxHeight: 190)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
        .overlay(
          RoundedRectangle(cornerRadius: 10)
            .stroke(liveFailed ? Color.orange.opacity(0.5) : Color.green.opacity(0.4), lineWidth: 1)
        )
      }
    }
    .padding(16)
    .background(.quaternary.opacity(0.28), in: RoundedRectangle(cornerRadius: 12))
  }

  private var localWorkbenchSection: some View {
    let zedSnippet = """
    {
      "agent_servers": {
        "SuperQode": {
          "command": "uvx",
          "args": ["superqode==2.37.14", "serve", "acp"],
          "env": {
            "SUPERQODE_ACP_PROVIDER": "openrouter",
            "SUPERQODE_ACP_MODEL": "anthropic/claude-sonnet-4.6",
            "OPENROUTER_API_KEY": "sk-or-..."
          }
        }
      }
    }
    """
    return VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("USE WORKBENCH LOCALLY IN ZED / JETBRAINS (~/.config/zed/settings.json)")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.secondary)
        Spacer()
        Button {
          copyToClipboard(zedSnippet, id: "zed-json")
        } label: {
          Label(copiedID == "zed-json" ? "Copied" : "Copy Zed Config", systemImage: copiedID == "zed-json" ? "checkmark" : "doc.on.doc")
        }
        .controlSize(.small)
        if let docsURL = URL(string: Self.docsURLString) {
          Link(destination: docsURL) {
            Label("ACP Server Docs", systemImage: "book")
          }
          .controlSize(.small)
        }
      }

      Text(zedSnippet)
        .font(.system(size: 12, design: .monospaced))
        .textSelection(.enabled)
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(.quaternary, lineWidth: 1))
    }
  }

  private func copyToClipboard(_ text: String, id: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(text, forType: .string)
    copiedID = id
  }

  private func testHostedACP() async {
    testingHosted = true
    liveFailed = false
    liveStatus = ""
    liveOutput = ""
    defer { testingHosted = false }
    let start = Date()
    do {
      guard let initURL = URL(string: Self.hostedURLString + "/"),
            let acpURL = URL(string: Self.hostedAcpPathString) else {
        throw URLError(.badURL)
      }
      var req = URLRequest(url: initURL)
      req.httpMethod = "POST"
      req.timeoutInterval = 20
      req.setValue("application/json", forHTTPHeaderField: "Content-Type")
      let initBody: [String: Any] = [
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": ["protocolVersion": 1, "clientCapabilities": [String: Any]()],
      ]
      req.httpBody = try JSONSerialization.data(withJSONObject: initBody)
      let (data, response) = try await URLSession.shared.data(for: req)
      guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
      let connID = http.value(forHTTPHeaderField: "Acp-Connection-Id") ?? ""
      connectionID = connID

      var sessionStatus = 0
      var deleteStatus = 0
      if !connID.isEmpty {
        var sessReq = URLRequest(url: acpURL)
        sessReq.httpMethod = "POST"
        sessReq.timeoutInterval = 20
        sessReq.setValue("application/json", forHTTPHeaderField: "Content-Type")
        sessReq.setValue(connID, forHTTPHeaderField: "Acp-Connection-Id")
        let sessBody: [String: Any] = [
          "jsonrpc": "2.0",
          "id": 2,
          "method": "session/new",
          "params": ["cwd": "/workspace", "mcpServers": []],
        ]
        sessReq.httpBody = try JSONSerialization.data(withJSONObject: sessBody)
        let (_, sessResp) = try await URLSession.shared.data(for: sessReq)
        sessionStatus = (sessResp as? HTTPURLResponse)?.statusCode ?? 0

        var delReq = URLRequest(url: acpURL)
        delReq.httpMethod = "DELETE"
        delReq.timeoutInterval = 20
        delReq.setValue(connID, forHTTPHeaderField: "Acp-Connection-Id")
        let (_, delResp) = try await URLSession.shared.data(for: delReq)
        deleteStatus = (delResp as? HTTPURLResponse)?.statusCode ?? 0
      }

      let ms = Int(Date().timeIntervalSince(start) * 1000)
      if let obj = try JSONSerialization.jsonObject(with: data) as? [String: Any] {
        if let res = obj["result"] as? [String: Any],
           let info = res["agentInfo"] as? [String: Any] {
          agentName = (info["name"] as? String) ?? "superqode"
          agentVersion = (info["version"] as? String) ?? ""
        }
        let pretty = try JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys])
        liveOutput = String(data: pretty, encoding: .utf8) ?? ""
      }
      hostedLive = http.statusCode == 200
      liveStatus = "OK initialize=\(http.statusCode), session/new=\(sessionStatus), DELETE=\(deleteStatus) (\(ms) ms)"
    } catch {
      liveFailed = true
      liveStatus = "Hosted ACP test failed"
      liveOutput = error.localizedDescription
    }
  }
}
