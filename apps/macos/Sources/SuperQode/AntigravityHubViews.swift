import AppKit
import SwiftUI

/// Identify which vendor quota/usage lookup applies to the active connection.
func quotaBadgeVendor(harness: String, provider: String, routes: [[String: Any]]) -> String {
  let route = routes.first { string($0, "id") == harness } ?? [:]
  let fields = [
    harness,
    string(route, "agent_id"),
    string(route, "runtime"),
    string(route, "subscription_vendor"),
    string(route, "name"),
    provider,
  ].map { $0.lowercased() }
  if fields.contains(where: { $0.contains("antigravity") }) { return "antigravity" }
  if fields.contains(where: { $0.contains("codex") }) { return "codex" }
  if fields.contains(where: { $0.contains("grok") || $0 == "x.ai" }) { return "grok" }
  return ""
}

/// Compact live quota & status pill for Antigravity, Codex, and Grok (zero token cost).
struct AntigravityQuotaBadge: View {
  @EnvironmentObject var app: Workspace
  @State private var compact = ""
  @State private var responseText = ""
  @State private var errorText = ""
  @State private var loading = false
  @State private var showPopover = false
  @State private var loadedKey = ""

  private var vendor: String {
    quotaBadgeVendor(harness: app.harness, provider: app.provider, routes: app.harnesses)
  }

  private var title: String {
    switch vendor {
    case "codex": return "Codex Quota"
    case "grok": return "Grok Usage & Limits"
    default: return "Antigravity Quota"
    }
  }

  private var defaultBadgeText: String {
    switch vendor {
    case "codex": return "Codex Quota"
    case "grok": return "Grok Usage"
    default: return "Quota"
    }
  }

  private var helpText: String {
    switch vendor {
    case "codex": return "Live ChatGPT/Codex rate limits from `codex app-server`"
    case "grok": return "Live Grok usage, limits, model, and CLI status"
    default: return "Live Antigravity model quota from `agy --print /usage`"
    }
  }

  private var badgeTaskID: String {
    vendor + "\n" + app.harness + "\n" + app.provider + "\n" + app.projectID
  }

  var body: some View {
    if !vendor.isEmpty && app.connected {
      badgeButton
        .buttonStyle(.plain)
        .help(helpText)
        .popover(isPresented: $showPopover, arrowEdge: .top) {
          popoverContent
        }
        .task(id: badgeTaskID) {
          reloadIfNeeded()
        }
    }
  }

  private var badgeButton: some View {
    Button(action: openPopover) {
      badgeLabel
    }
  }

  private var badgeLabel: some View {
    HStack(spacing: 4) {
      if loading {
        ProgressView().controlSize(.mini)
      } else {
        Image(systemName: "gauge.with.needle").font(.caption2)
      }
      Text(compact.isEmpty ? defaultBadgeText : compact)
        .font(.system(size: 11, design: .monospaced))
        .lineLimit(1)
    }
    .padding(.horizontal, 7).padding(.vertical, 3)
    .background(Color.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 6))
  }

  private func openPopover() {
    if compact.isEmpty && !loading { refresh() }
    showPopover = true
  }

  private func reloadIfNeeded() {
    let key = badgeTaskID
    guard key != loadedKey else { return }
    loadedKey = key
    compact = ""
    responseText = ""
    errorText = ""
    refresh()
  }

  private var popoverContent: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text(title).font(.headline)
        Spacer()
        Button(loading ? "Refreshing…" : "Refresh") { refresh() }
          .disabled(loading)
      }
      if !errorText.isEmpty {
        Text(errorText)
          .font(.caption)
          .foregroundStyle(.orange)
          .textSelection(.enabled)
          .frame(maxWidth: .infinity, alignment: .leading)
      } else if responseText.isEmpty {
        Text(loading ? "Checking live usage…" : "Click Refresh to check live usage and limits.")
          .font(.caption).foregroundStyle(.secondary)
      } else {
        Text(responseText)
          .font(.caption.monospaced())
          .textSelection(.enabled)
          .frame(maxWidth: .infinity, alignment: .leading)
      }
      if vendor == "grok" && !app.active && app.isManaged && responseText.contains("/usage") {
        HStack {
          Button("Stage /usage in prompt") {
            if app.stageAgentCommand("usage") { showPopover = false }
          }
          .controlSize(.small)
          Spacer()
        }
      }
    }
    .padding(14)
    .frame(width: 420)
  }

  private func refresh() {
    let activeVendor = vendor
    guard !loading, !activeVendor.isEmpty else { return }
    loading = true
    errorText = ""
    let project = app.projectID
    app.perform {
      defer { loading = false }
      do {
        let start = try await app.engine.call("vendor.quota", [
          "vendor": activeVendor, "project": project,
        ]) as? [String: Any] ?? [:]
        let opID = string(start, "id")
        guard !opID.isEmpty else { return }
        for _ in 0..<80 {
          let poll = try await app.engine.call("connect.auth.poll", ["id": opID]) as? [String: Any] ?? [:]
          let state = string(poll, "state")
          if state == "completed" {
            let result = poll["result"] as? [String: Any] ?? [:]
            if vendor == activeVendor {
              compact = string(result, "compact")
              responseText = string(result, "response")
              errorText = ""
            }
            return
          }
          if state != "running" {
            if vendor == activeVendor {
              let msg = (poll["messages"] as? [String] ?? []).last ?? "Could not load usage details."
              errorText = msg
            }
            return
          }
          try await Task.sleep(for: .milliseconds(250))
        }
        if vendor == activeVendor {
          errorText = "Usage check timed out. Click Refresh to try again."
        }
      } catch {
        if vendor == activeVendor {
          errorText = error.localizedDescription
        }
      }
    }
  }
}

/// Native Artifacts inspector tab reading Antigravity's `~/.gemini/antigravity-cli/brain/` artifacts.
struct AntigravityArtifactsInspectorView: View {
  @EnvironmentObject var app: Workspace
  @State private var artifacts: [[String: Any]] = []
  @State private var selectedPath = ""
  @State private var preview: [String: Any] = [:]
  @State private var loading = false
  @State private var failure = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Antigravity artifacts").font(.headline)
        Spacer()
        Button {
          loadList()
        } label: {
          Image(systemName: "arrow.clockwise")
        }.disabled(loading)
      }
      Text("Plans, walkthroughs, diagrams, and images generated by Antigravity.")
        .font(.caption).foregroundStyle(.secondary)

      if !failure.isEmpty {
        Text(failure).font(.caption).foregroundStyle(.orange).textSelection(.enabled)
      }

      if artifacts.isEmpty {
        Text(loading ? "Loading artifacts…" : "No Antigravity artifacts found yet.")
          .font(.caption).foregroundStyle(.secondary)
          .padding(.vertical, 8)
      } else {
        ScrollView {
          LazyVStack(alignment: .leading, spacing: 4) {
            ForEach(artifacts, id: \.projectRowID) { row in
              let rel = string(row, "relative_path")
              let kind = string(row, "kind")
              let selected = rel == selectedPath
              Button {
                selectedPath = rel
                loadPreview(rel)
              } label: {
                HStack(spacing: 6) {
                  Image(systemName: kind == "image" ? "photo" : "doc.richtext")
                    .font(.caption)
                    .foregroundStyle(selected ? Color.qAccent : Color.secondary)
                  VStack(alignment: .leading, spacing: 1) {
                    Text(string(row, "name")).font(.caption.weight(selected ? .semibold : .regular))
                      .lineLimit(1)
                    Text(rel).font(.caption2.monospaced()).foregroundStyle(.secondary).lineLimit(1)
                  }
                  Spacer(minLength: 0)
                }
                .padding(.horizontal, 8).padding(.vertical, 5)
                .background(selected ? Color.qAccent.opacity(0.12) : Color.clear, in: RoundedRectangle(cornerRadius: 6))
                .contentShape(Rectangle())
              }.buttonStyle(.plain)
            }
          }
        }.frame(maxHeight: 170).outlinedSurface(radius: 8)

        if !preview.isEmpty {
          Divider()
          ScrollView {
            VStack(alignment: .leading, spacing: 8) {
              Text(string(preview, "name")).font(.subheadline.weight(.semibold))
              if string(preview, "kind") == "image",
                 let data = Data(base64Encoded: string(preview, "data_base64")),
                 let nsImage = NSImage(data: data) {
                Image(nsImage: nsImage)
                  .resizable().scaledToFit()
                  .clipShape(RoundedRectangle(cornerRadius: 6))
              } else {
                ResponseDocument(text: string(preview, "content"))
              }
            }.padding(10).frame(maxWidth: .infinity, alignment: .leading)
          }.outlinedSurface(radius: 8)
        }
      }
      Spacer(minLength: 0)
    }
    .task(id: app.selectedJob) { loadList() }
  }

  private func loadList() {
    loading = true
    failure = ""
    let sessionID = string(app.detail["result"] as? [String: Any] ?? [:], "session_id")
    app.perform {
      defer { loading = false }
      do {
        var params: [String: Any] = ["project": app.projectID, "limit": 40]
        if !sessionID.isEmpty { params["conversation_id"] = sessionID }
        let res = try await app.engine.call("antigravity.artifacts.list", params) as? [String: Any] ?? [:]
        var rows = res["artifacts"] as? [[String: Any]] ?? []
        if rows.isEmpty && !sessionID.isEmpty {
          let all = try await app.engine.call("antigravity.artifacts.list", [
            "project": app.projectID, "limit": 40,
          ]) as? [String: Any] ?? [:]
          rows = all["artifacts"] as? [[String: Any]] ?? []
        }
        artifacts = rows
        if let first = rows.first, selectedPath.isEmpty {
          let rel = string(first, "relative_path")
          selectedPath = rel
          loadPreview(rel)
        }
      } catch {
        failure = error.localizedDescription
      }
    }
  }

  private func loadPreview(_ relativePath: String) {
    app.perform {
      do {
        let res = try await app.engine.call("antigravity.artifacts.read", [
          "project": app.projectID, "relative_path": relativePath,
        ]) as? [String: Any] ?? [:]
        if selectedPath == relativePath { preview = res }
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}

/// Interactive native managers for Antigravity CLI updates, MCP, Plugins, Remote Control & Conversations.
struct AntigravityManagementCard: View {
  @EnvironmentObject var app: Workspace
  @State private var busyAction = false
  @State private var outputText = ""
  @State private var failure = ""
  @State private var mcpTarget = ""
  @State private var pluginTarget = ""
  @State private var conversations: [[String: Any]] = []

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Antigravity CLI & Ecosystem Manager").font(.headline)
        Spacer()
        if busyAction { ProgressView().controlSize(.small) }
        Button("Update agy & refresh models") {
          runAction(category: "update", action: "update", arguments: [], refreshModelsAfter: true)
        }.disabled(busyAction || app.active)
      }
      Text("Manage MCP servers, plugins, remote-control daemon, conversations, and CLI updates without opening a terminal.")
        .font(.caption).foregroundStyle(.secondary)

      // Remote Control Daemon
      HStack(spacing: 8) {
        Text("Remote control").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        Button("Start") { runAction(category: "remote-control", action: "start") }.controlSize(.small).disabled(busyAction)
        Button("Status") { runAction(category: "remote-control", action: "status") }.controlSize(.small).disabled(busyAction)
        Button("Stop") { runAction(category: "remote-control", action: "stop") }.controlSize(.small).disabled(busyAction)
        Spacer()
      }

      // MCP Servers CRUD
      HStack(spacing: 6) {
        Text("MCP").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        TextField("server name or args", text: $mcpTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "mcp", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Enable") { runAction(category: "mcp", action: "enable", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Disable") { runAction(category: "mcp", action: "disable", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Remove") { runAction(category: "mcp", action: "remove", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      // Plugins CRUD
      HStack(spacing: 6) {
        Text("Plugins").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        TextField("plugin[@marketplace]", text: $pluginTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "plugin", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Install") { runAction(category: "plugin", action: "install", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Import Gemini") { runAction(category: "plugin", action: "import", arguments: ["gemini"]) }
          .controlSize(.small).disabled(busyAction)
        Button("Enable") { runAction(category: "plugin", action: "enable", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Disable") { runAction(category: "plugin", action: "disable", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      // Conversations list + quick copy/clean
      HStack(spacing: 8) {
        Text("Conversations").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        Button("Load saved conversations") {
          runAction(category: "conversations", action: "list")
        }.controlSize(.small).disabled(busyAction)
        Button("Clean old…") {
          guard app.confirm("Clean old Antigravity conversations?", "Runs `agy conversations clean`.", button: "Clean") else { return }
          runAction(category: "conversations", action: "clean")
        }.controlSize(.small).disabled(busyAction)
        Spacer()
      }

      if !conversations.isEmpty {
        LazyVStack(alignment: .leading, spacing: 4) {
          ForEach(conversations.prefix(12), id: \.projectRowID) { row in
            let id = string(row, "id")
            HStack(spacing: 8) {
              Text(id).font(.caption.monospaced()).lineLimit(1)
              Text(string(row, "summary")).font(.caption).foregroundStyle(.secondary).lineLimit(1)
              Spacer()
              Button("Copy ID") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(id, forType: .string)
                app.notice = "Copied conversation ID \(id)"
              }.controlSize(.mini)
            }.padding(.vertical, 2)
          }
        }.padding(8).outlinedSurface(radius: 6)
      }

      if !outputText.isEmpty {
        ScrollView {
          Text(outputText).font(.caption.monospaced()).textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
        }.frame(maxHeight: 140).padding(8).outlinedSurface(radius: 6)
      }
      if !failure.isEmpty {
        Text(failure).font(.caption).foregroundStyle(.orange).textSelection(.enabled)
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
  }

  private func splitArgs(_ text: String) -> [String] {
    text.split(whereSeparator: { $0.isWhitespace }).map(String.init)
  }

  private func runAction(
    category: String,
    action: String,
    arguments: [String] = [],
    refreshModelsAfter: Bool = false
  ) {
    busyAction = true
    failure = ""
    let project = app.projectID
    app.perform {
      defer { busyAction = false }
      do {
        let start = try await app.engine.call("antigravity.action.start", [
          "project": project,
          "category": category,
          "action": action,
          "arguments": arguments,
        ]) as? [String: Any] ?? [:]
        let opID = string(start, "id")
        guard !opID.isEmpty else { throw EngineError(message: "Could not start Antigravity action.") }
        for _ in 0..<240 {
          let poll = try await app.engine.call("connect.auth.poll", ["id": opID]) as? [String: Any] ?? [:]
          let state = string(poll, "state")
          if state == "completed" {
            let res = poll["result"] as? [String: Any] ?? [:]
            outputText = string(res, "text")
            if let rows = res["conversations"] as? [[String: Any]] {
              conversations = rows
            }
            if refreshModelsAfter {
              await app.checkManagedConnection()
            }
            return
          }
          if state != "running" {
            let msg = (poll["messages"] as? [String] ?? []).last ?? "Antigravity action failed."
            throw EngineError(message: msg)
          }
          try await Task.sleep(for: .milliseconds(250))
        }
        throw EngineError(message: "Antigravity action timed out.")
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}
