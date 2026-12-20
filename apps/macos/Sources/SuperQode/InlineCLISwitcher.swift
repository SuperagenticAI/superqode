import AppKit
import SwiftUI

/// Compact inline switcher for Codex, Grok, and Antigravity CLIs right inside the composer.
struct InlineCLISwitcher: View {
  @EnvironmentObject var app: Workspace
  @State private var previousHarness: String?
  @State private var previousProvider: String = ""
  @State private var previousModel: String = ""

  private struct CLIOption: Identifiable {
    let id: String
    let label: String
    let route: [String: Any]
    let available: Bool
    let verified: Bool
  }

  private var cliOptions: [CLIOption] {
    let order: [(ids: [String], label: String)] = [
      (["connection:codex"], "Codex"),
      (["connection:grok-cli", "connection:grok"], "Grok"),
      (["connection:antigravity"], "Antigravity"),
    ]
    var results: [CLIOption] = []
    for entry in order {
      if let route = app.harnesses.first(where: { entry.ids.contains(string($0, "id")) }) {
        let id = string(route, "id")
        let available = route["available"] as? Bool != false
        let meta = app.connectionMetadata[id]
        let verified = meta?["connected"] as? Bool == true
        results.append(
          CLIOption(id: id, label: entry.label, route: route, available: available, verified: verified)
        )
      }
    }
    return results
  }

  private func select(_ option: CLIOption) {
    guard option.id != app.harness, !app.active, !app.busy else { return }
    if !app.connectionDisconnected {
      previousHarness = app.harness
      previousProvider = app.provider
      previousModel = app.model
    }
    app.chooseConnection(option.route)
  }

  private func undoSwitch() {
    guard let prev = previousHarness, !app.active, !app.busy else { return }
    previousHarness = nil
    if let route = app.harnesses.first(where: { string($0, "id") == prev }) {
      app.chooseConnection(route)
    } else {
      app.chooseHarness(prev, restoreRemembered: false)
      app.provider = previousProvider
      app.model = previousModel
      app.savePreferences()
    }
  }

  var body: some View {
    if !cliOptions.isEmpty && app.connected {
      HStack(spacing: 4) {
        ForEach(cliOptions) { option in
          let active = !app.connectionDisconnected && app.harness == option.id
          Button {
            select(option)
          } label: {
            HStack(spacing: 4) {
              Circle()
                .fill(
                  !option.available
                    ? Color.secondary.opacity(0.4)
                    : (option.verified ? Color.green : Color.qAccent)
                )
                .frame(width: 5.5, height: 5.5)
              Text(option.label)
                .font(.system(size: 11, weight: active ? .semibold : .medium))
                .lineLimit(1)
            }
            .padding(.horizontal, 7)
            .padding(.vertical, 3.5)
            .background(
              active ? Color.qAccent.opacity(0.18) : Color.primary.opacity(0.045),
              in: Capsule()
            )
            .overlay(
              Capsule()
                .strokeBorder(
                  active ? Color.qAccent.opacity(0.55) : Color.primary.opacity(0.08),
                  lineWidth: 1
                )
            )
          }
          .buttonStyle(.plain)
          .disabled(!option.available || app.active || app.busy)
          .help(
            !option.available
              ? "\(option.label) is not installed on this Mac"
              : (active
                ? "\(option.label) is active for the next message"
                : "Switch next message to \(option.label) (keeps draft and history)")
          )
          .accessibilityIdentifier("composer.cli.\(option.label.lowercased())")
        }
        if previousHarness != nil && !app.active && !app.busy {
          Button("Undo") { undoSwitch() }
            .buttonStyle(.borderless)
            .font(.system(size: 10.5, weight: .medium))
            .foregroundStyle(.secondary)
            .help("Restore the previous CLI for the next message")
        }
      }
    }
  }
}

/// Optional Agent Space home folder picker (lazily lists subfolders without indexing files).
struct AgentSpaceHomeSettings: View {
  @EnvironmentObject var app: Workspace
  @State private var homePath = ""
  @State private var available = false
  @State private var entries: [[String: Any]] = []
  @State private var loaded = false

  private func refresh() async {
    guard app.connected else { return }
    if let res = try? await app.engine.call("agent_space.home.list", [:]) as? [String: Any] {
      homePath = string(res, "path")
      available = res["available"] as? Bool == true
      entries = res["entries"] as? [[String: Any]] ?? []
      loaded = true
    }
  }

  private func chooseFolder() {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.allowsMultipleSelection = false
    panel.prompt = "Use as Agent Space"
    if panel.runModal() == .OK, let url = panel.url {
      app.perform {
        _ = try await app.engine.call("agent_space.home.set", ["path": url.path])
        await refresh()
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text(homePath.isEmpty ? "No Agent Space folder chosen" : homePath)
            .font(homePath.isEmpty ? .callout : .caption.monospaced())
            .foregroundStyle(homePath.isEmpty ? .secondary : .primary)
            .lineLimit(1)
            .truncationMode(.middle)
          if !homePath.isEmpty && !available {
            Text("Folder moved or unavailable. Choose Locate… to reconnect.")
              .font(.caption)
              .foregroundStyle(.orange)
          }
        }
        Spacer()
        Button(homePath.isEmpty ? "Choose Agent Space…" : (available ? "Change…" : "Locate…")) {
          chooseFolder()
        }
        .controlSize(.small)
        if !homePath.isEmpty {
          Button("Clear", role: .destructive) {
            app.perform {
              _ = try await app.engine.call("agent_space.home.set", ["path": ""])
              await refresh()
            }
          }
          .controlSize(.small)
        }
      }
      Text("Optional starting directory for your repositories and folders. Subfolders are discovered lazily without indexing files or expanding iPhone browsing permissions.")
        .font(.caption)
        .foregroundStyle(.secondary)
      if available && !entries.isEmpty {
        ScrollView(.horizontal, showsIndicators: false) {
          HStack(spacing: 6) {
            ForEach(Array(entries.prefix(12).enumerated()), id: \.offset) { _, entry in
              let name = string(entry, "name")
              let path = string(entry, "path")
              let isGit = entry["is_git"] as? Bool == true
              Button {
                app.openProjectInAgentSpace(path)
              } label: {
                HStack(spacing: 4) {
                  Image(systemName: isGit ? "arrow.triangle.branch" : "folder")
                    .font(.system(size: 10))
                    .foregroundStyle(isGit ? Color.qAccent : .secondary)
                  Text(name).font(.caption).lineLimit(1)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(Color.primary.opacity(0.05), in: Capsule())
              }
              .buttonStyle(.plain)
            }
          }
        }
      }
    }
    .task(id: app.connected) {
      if !loaded { await refresh() }
    }
  }
}
