import AppKit
import SwiftUI

enum ThreadListFilter: String, CaseIterable {
  case all = "All", working = "Working", needsYou = "Needs you", pinned = "Pinned", agents = "Agents"
  func matches(_ row: [String: Any], superagentConversations: Set<String> = []) -> Bool {
    switch self {
    case .all: return true
    case .working: return ["running", "queued", "cancelling"].contains(string(row, "status"))
    case .needsYou: return string(row, "status") == "needs_approval"
    case .pinned: return row["pinned"] as? Bool == true
    case .agents: return !string(row, "superagent_id").isEmpty || superagentConversations.contains(string(row, "conversation_id", string(row, "id")))
    }
  }
  static func search(_ query: String, in row: [String: Any]) -> Bool {
    let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines)
    return trimmed.isEmpty || [string(row, "conversation_title"), string(row, "title"),
      string(row, "kind"), string(row, "status"), ThreadStatusIndicator.title(string(row, "status")),
      HarnessIdentity.used(in: row).map(\.name).joined(separator: " ")]
      .joined(separator: " ").localizedCaseInsensitiveContains(trimmed)
  }
}

struct ThreadHarnessIcons: View {
  let row: [String: Any]
  var size: CGFloat = 24
  var limit = 2
  var body: some View {
    if !HarnessIdentity.used(in: row).isEmpty {
      HarnessIconStack(row: row, size: size, limit: limit, emphasizeCurrent: false).fixedSize()
    } else if string(row, "kind") == "evaluation" {
      Image(systemName: "checkmark.seal")
        .font(.system(size: size * 0.5)).frame(width: size, height: size)
        .foregroundStyle(.secondary).background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 6))
        .help("Evaluation thread").accessibilityLabel("Evaluation thread")
    } else if string(row, "kind") == "tool" {
      Image(systemName: "wrench.and.screwdriver")
        .font(.system(size: size * 0.5)).frame(width: size, height: size)
        .foregroundStyle(.secondary).background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 6))
        .help("Tool thread").accessibilityLabel("Tool thread")
    } else {
      // Workbench threads without a recorded harness still belong to SuperQode;
      // show the brand mark instead of a generic chip glyph.
      BrandMark()
        .frame(width: size * 0.68, height: size * 0.68)
        .frame(width: size, height: size)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: size * 0.28))
        .overlay(RoundedRectangle(cornerRadius: size * 0.28).strokeBorder(.primary.opacity(0.16)))
        .help("SuperQode Workbench").accessibilityLabel("SuperQode Workbench")
    }
  }
}

struct ThreadStatusIndicator: View {
  let status: String
  static func title(_ status: String) -> String {
    switch status {
    case "needs_approval": return "Needs you"
    case "running": return "Working"
    case "queued": return "Queued"
    case "cancelling": return "Stopping"
    case "completed": return "Done"
    case "failed": return "Failed"
    case "interrupted": return "Interrupted"
    case "cancelled": return "Stopped"
    default: return status.isEmpty ? "Recorded" : status.capitalized
    }
  }
  private static let attentionColor = adaptive(dark: (1, 0.64, 0.20), light: (0.62, 0.31, 0))
  private static let failureColor = adaptive(dark: (1, 0.38, 0.38), light: (0.74, 0.12, 0.18))
  private static let runningColor = adaptive(dark: (0.68, 0.42, 1.0), light: (0.48, 0.14, 0.86))
  private static let queuedColor = adaptive(dark: (0.50, 0.62, 1.0), light: (0.24, 0.36, 0.78))
  private static let doneColor = adaptive(dark: (0.24, 0.78, 0.52), light: (0.10, 0.54, 0.34))
  static func color(_ status: String) -> Color {
    switch status {
    case "needs_approval": return attentionColor
    case "running", "cancelling": return runningColor
    case "queued": return queuedColor
    case "completed": return doneColor
    case "failed", "interrupted": return failureColor
    default: return .secondary
    }
  }
  private static func adaptive(dark: (Double, Double, Double), light: (Double, Double, Double)) -> Color {
    Color(nsColor: NSColor(name: nil) { appearance in
      let rgb = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? dark : light
      return NSColor(srgbRed: rgb.0, green: rgb.1, blue: rgb.2, alpha: 1)
    })
  }
  var body: some View {
    Group {
      if status == "needs_approval" {
        FactoryStatusDot(status: .waitingHuman, size: 5.5)
      } else if status == "running" || status == "cancelling" {
        FactoryStatusDot(status: .running, size: 5.5)
      } else {
        Circle().frame(width: 5.5, height: 5.5).foregroundStyle(Self.color(status))
      }
    }.help(Self.title(status)).accessibilityLabel(Self.title(status))
  }
}

struct SidebarView: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.openSettings) private var openSettings
  @State private var search = ""
  @State private var filter: ThreadListFilter = .all
  @FocusState private var searchFocused: Bool
  @State private var remoteRunning = false
  @State private var remoteDeviceCount = 0
  @State private var remoteStatusIssue = ""
  @State private var remoteBusy = false
  private var rows: [[String: Any]] {
    let bound = app.superagentConversationIDs
    return app.recentConversations.filter {
      filter.matches($0, superagentConversations: bound) && ThreadListFilter.search(search, in: $0)
    }
  }
  private func refreshRemoteStatus() async {
    guard app.connected else {
      remoteRunning = false
      remoteDeviceCount = 0
      remoteStatusIssue = "Mac service unavailable"
      return
    }
    let status: [String: Any]
    do {
      guard let result = try await app.engine.call("remote.status", [:]) as? [String: Any] else {
        remoteStatusIssue = "Remote status unavailable"
        return
      }
      status = result
      remoteStatusIssue = ""
    } catch {
      remoteStatusIssue = error.localizedDescription
      return
    }
    remoteRunning = status["running"] as? Bool == true
    KeepMacAwake.shared.sync(remoteRunning: remoteRunning)
    let devices = status["devices"] as? [[String: Any]] ?? []
    let now = Date().timeIntervalSince1970
    remoteDeviceCount = devices.filter { !($0["revoked"] is Double) && ($0["expires"] as? Double ?? 0) > now }.count
  }
  private func toggleRemote(_ on: Bool) async {
    guard !remoteBusy else { return }
    remoteBusy = true
    defer { remoteBusy = false }
    do {
      if on {
        _ = try await app.engine.call("remote.network.connect", [:])
        _ = try await app.engine.call("remote.start", [:])
      } else {
        _ = try await app.engine.call("remote.stop", [:])
      }
      KeepMacAwake.shared.sync(remoteRunning: on)
    } catch {
      app.notice = "Remote access · " + error.localizedDescription
    }
    await refreshRemoteStatus()
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      ScrollView {
        VStack(alignment: .leading, spacing: 10) {
          HStack(alignment: .center, spacing: 6) {
            BrandMark().frame(width: 19, height: 19)
            BrandWordmark()
            Spacer(minLength: 4)
            Button(action: app.toggleThreadsSidebar) {
              Image(systemName: "sidebar.left")
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(.secondary)
                .frame(width: 26, height: 24)
                .background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 6))
                .overlay(
                  RoundedRectangle(cornerRadius: 6)
                    .strokeBorder(Color.primary.opacity(0.14), lineWidth: 1)
                    .allowsHitTesting(false)
                )
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Hide threads sidebar (⌃⌘S) for more workspace")
            .accessibilityLabel("Hide threads sidebar")
            .accessibilityIdentifier("sidebar.hide")
          }.padding(.top, 4)
          WorkspaceNavigationRail()
          Divider()
          if app.project.isEmpty {
            Button(action: app.chooseProject) {
              Label("Open project", systemImage: "folder")
                .font(.system(size: 12, weight: .semibold)).lineLimit(1)
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(!app.connected || app.openingProject)
            .accessibilityIdentifier("sidebar.openProject")
            .accessibilityLabel("Open project")
          } else {
            HStack(spacing: 8) {
              Menu {
                Button("Open project…", action: app.chooseProject)
                Button("Create Superagent…") { app.openCreateSuperagent() }
                  .disabled(!app.connected || app.projectID.isEmpty)
                Divider()
                ForEach(app.projects, id: \.projectRowID) { row in
                  Button(string(row, "name", URL(fileURLWithPath: string(row, "path")).lastPathComponent)) {
                    app.openProjectInAgentSpace(string(row, "path"))
                  }
                }
              } label: {
                Label(string(app.project, "name", "Open project"), systemImage: "folder")
                  .font(.system(size: 12, weight: .semibold)).lineLimit(1)
              }.menuStyle(.borderlessButton)
              Spacer(minLength: 0)
              Button(action: app.chooseProject) { Image(systemName: "folder.badge.plus") }
                .buttonStyle(.plain).help("Open another project").accessibilityLabel("Open another project")
            }
          }
          SuperagentsSidebarSection()
          ParallelWorkspacesSidebarSection()
          HStack {
            Text("THREADS").font(.system(size: 10, weight: .bold)).tracking(1.4).foregroundStyle(.secondary)
            Text("\(app.recentConversations.count)").font(.system(size: 10, design: .monospaced)).foregroundStyle(.tertiary)
            Spacer()
            Button { app.section = "Threads" } label: { Image(systemName: "list.bullet") }
              .buttonStyle(.plain).help("Open the full thread library").accessibilityLabel("All threads")

          }
          HStack(spacing: 6) {
            Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
            TextField("Search threads or harnesses", text: $search).textFieldStyle(.plain).font(.system(size: 11))
              .focused($searchFocused)
              .onChange(of: app.threadSearchFocusRequest) { _, _ in searchFocused = true }
              .onExitCommand { search = ""; searchFocused = false }
              .help("Search threads (⌘G)")
              .accessibilityLabel("Search threads or harnesses")
            if !search.isEmpty {
              Button { search = "" } label: { Image(systemName: "xmark.circle.fill") }.buttonStyle(.plain).accessibilityLabel("Clear thread search")
            }
          }.padding(8).background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 7))
          FlowChips(spacing: 3) {
            ForEach(ThreadListFilter.allCases, id: \.self) { item in
              let count = (item == .working || item == .needsYou)
                ? app.recentConversations.filter { item.matches($0) }.count
                : 0
              Button { filter = item } label: {
                HStack(spacing: 4) {
                  Text(item.rawValue).font(.system(size: 10, weight: filter == item ? .semibold : .regular))
                  if count > 0 {
                    Text("\(count)")
                      .font(.system(size: 9, weight: .bold).monospacedDigit())
                      .foregroundStyle(.white)
                      .padding(.horizontal, 4.5)
                      .padding(.vertical, 1)
                      .background(item == .needsYou ? Brand.orange : Brand.purple, in: Capsule())
                  }
                }
                  .padding(.horizontal, 7).padding(.vertical, 5.5)
                  .foregroundStyle(filter == item ? Color.primary : .secondary)
                  .background(filter == item ? Color.primary.opacity(0.08) : Color.clear, in: RoundedRectangle(cornerRadius: 6))
              }.buttonStyle(.plain).accessibilityAddTraits(filter == item ? .isSelected : [])
            }
          }
        }.padding(.horizontal, 16).padding(.top, 16).padding(.bottom, 10)
        Divider().padding(.horizontal, 16)
          LazyVStack(spacing: 4) {
            if filter == .needsYou {
              ProjectDecisions(search: search, approvalsVisible: !rows.isEmpty)
                .id(app.projectID)
            } else if rows.isEmpty {
              VStack(alignment: .leading, spacing: 8) {
                Text(app.recentConversations.isEmpty ? "Start your first conversation" : "No matching threads").font(.system(size: 12, weight: .medium))
                Text(app.recentConversations.isEmpty ? "Connect an agent and describe a change in Agent Space." : "Try another filter or search by title or harness.")
                  .font(.caption).foregroundStyle(.secondary)
                if !app.recentConversations.isEmpty {
                  Button("Show all threads") { search = ""; filter = .all }.font(.caption).buttonStyle(.plain).foregroundStyle(Color.qAccent)
                }
              }.frame(maxWidth: .infinity, alignment: .leading).padding(12)
            }
            ForEach(rows, id: \.projectRowID) { row in
              ThreadSidebarRow(row: row).id(string(row, "conversation_id", string(row, "id")))
            }
          }.padding(10)
      }
      Divider().padding(.horizontal, 16)
      VStack(spacing: 8) {
        HStack(spacing: 8) {
          Button { app.settingsPage = 2; openSettings() } label: {
            HStack(spacing: 9) {
              ZStack(alignment: .bottomTrailing) {
                RoundedRectangle(cornerRadius: 7)
                  .fill((remoteRunning ? Color.green : Color.qAccent).opacity(0.14))
                  .frame(width: 28, height: 28)
                Image(systemName: "iphone.and.arrow.forward")
                  .font(.system(size: 13, weight: .semibold))
                  .foregroundStyle(remoteRunning ? Color.green : Color.qAccent)
                Circle()
                  .fill(remoteRunning ? Color.green : Color.red)
                  .frame(width: 7, height: 7)
                  .overlay(Circle().stroke(Color.qPanel, lineWidth: 1.5))
                  .offset(x: 2, y: 2)
              }
              VStack(alignment: .leading, spacing: 1) {
                HStack(spacing: 4) {
                  Label("iPhone & Watch", systemImage: "iphone").font(.system(size: 11.5, weight: .semibold)).lineLimit(1)
                }
                Text(
                  !remoteStatusIssue.isEmpty ? "Status unavailable" : remoteRunning
                    ? (remoteDeviceCount > 0 ? "On · \(remoteDeviceCount) paired" : "On · Ready to pair")
                    : (remoteDeviceCount > 0 ? "Off · \(remoteDeviceCount) paired" : "Off · Pair over Tailscale")
                )
                .font(.system(size: 10))
                .foregroundStyle(remoteRunning ? Color.green : .secondary)
                .lineLimit(1)
              }
              Spacer(minLength: 2)
            }
            .contentShape(Rectangle())
          }
          .buttonStyle(.plain)
          .help(remoteStatusIssue.isEmpty ? "Open iPhone & Apple Watch pairing and disconnect controls" : remoteStatusIssue)
          if remoteStatusIssue.isEmpty && (remoteRunning || remoteDeviceCount > 0) {
            Toggle("", isOn: Binding(
              get: { remoteRunning },
              set: { value in Task { await toggleRemote(value) } }
            ))
            .toggleStyle(.switch)
            .controlSize(.mini)
            .labelsHidden()
            .disabled(remoteBusy || !app.connected)
            .help(remoteRunning ? "Turn off iPhone & Watch remote access" : "Turn on iPhone & Watch remote access")
          } else {
            Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold)).foregroundStyle(.tertiary)
          }
        }
        .padding(.horizontal, 9).padding(.vertical, 7)
        .background((remoteRunning ? Color.green : Color.qAccent).opacity(0.06), in: RoundedRectangle(cornerRadius: 9))
        .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder((remoteRunning ? Color.green : Color.qAccent).opacity(0.22), lineWidth: 1))
        HStack(spacing: 10) {
          SettingsLink {
            Label("Settings", systemImage: "gearshape")
              .font(.system(size: 12, weight: .medium))
          }
          .buttonStyle(.plain)
          .help("Open SuperQode Settings (⌘,)")
          Spacer()
          Button(action: app.presentCommandPalette) {
            Text("⌘K")
              .font(.system(size: 11, weight: .medium, design: .monospaced))
              .foregroundStyle(.secondary)
              .padding(.horizontal, 6).padding(.vertical, 2)
              .background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 5))
          }
          .buttonStyle(.plain)
          .help("Command Palette (⌘K)")
        }
        .padding(.horizontal, 4)
      }
      .padding(.horizontal, 14).padding(.vertical, 10)
      HStack(spacing: 7) {
        Circle().fill(app.connected ? Color(red: 0.14, green: 0.64, blue: 0.42) : Brand.orange).frame(width: 6, height: 6)
        Text(app.connected ? "Local engine ready" : "Engine offline").font(.system(size: 10)).foregroundStyle(.secondary)
        Spacer()
        FactorySoundToggleButton()
      }.padding(.horizontal, 18).padding(.bottom, 12)
    }.frame(maxHeight: .infinity).background(Color.qPanel)
      .onChange(of: app.projectID) { _, _ in search = ""; filter = .all; Task { await refreshRemoteStatus(); await app.refreshSuperagents() } }
      .task(id: app.connected) { await refreshRemoteStatus(); await app.refreshSuperagents() }
  }
}

struct ThreadSidebarRow: View {
  @EnvironmentObject var app: Workspace
  let row: [String: Any]
  @State private var hovered = false
  private var identity: String { string(row, "conversation_id", string(row, "id")) }
  private var title: String { string(row, "conversation_title", string(row, "title", "Conversation")) }
  private var harnessLabel: String {
    return HarnessIdentity.current(in: row)?.name
      ?? (string(row, "kind") == "task" ? "Harness not recorded" : string(row, "kind").capitalized)
  }
  private var selected: Bool { app.selectedConversationID == identity }
  private var pinned: Bool { row["pinned"] as? Bool == true }
  private var status: String { string(row, "status") }
  private var statusTitle: String { ThreadStatusIndicator.title(status) }
  private var rowFill: Color {
    selected ? Color.primary.opacity(0.07) : hovered ? Color.primary.opacity(0.045) : .clear
  }
  private var destination: String {
    switch string(row, "kind") {
    case "tool": return "Tools"
    case "optimization", "tuning": return "Optimization"
    case "evaluation": return "Evaluations"
    default: return "Workspace"
    }
  }
  private var working: Bool {
    ["running", "needs_approval", "queued", "cancelling"].contains(status)
  }
  var body: some View {
    HStack(spacing: 2) {
      Button(action: openThread) { rowContent }
        .buttonStyle(.plain)
        .help(Text(verbatim: rowDescription))
        .accessibilityLabel(Text(verbatim: rowDescription))
        .accessibilityAddTraits(selected ? .isSelected : [])
      Button { app.deleteThread(row) } label: {
        Image(systemName: "trash")
          .font(.system(size: 12, weight: .medium))
          .foregroundStyle(working ? Color.secondary.opacity(0.35) : Color.secondary)
          .frame(width: 28, height: 32)
          .contentShape(Rectangle())
      }
      .buttonStyle(.plain)
      .disabled(working)
      .help(working ? "Stop this thread before deleting it" : "Delete thread")
      .accessibilityLabel("Delete " + title)
    }
    .padding(.trailing, 4)
    .background(rowFill, in: RoundedRectangle(cornerRadius: 8))
    .overlay(RoundedRectangle(cornerRadius: 8).stroke(selected ? Color.primary.opacity(0.18) : Color.clear))
    .onHover { value in hovered = value }
    .contextMenu {
      Button("Create Superagent from Session…") { app.openCreateSuperagent(fromSession: string(row, "id")) }
        .disabled(string(row, "kind") != "task" || !app.connected)
      Button("Send to thread…") { app.openSendToThread(source: string(row, "id")) }
        .disabled(string(row, "kind") != "task" || !["completed", "failed", "cancelled", "interrupted"].contains(status) || app.busy)
      Button("Delete Thread", role: .destructive) { app.deleteThread(row) }
        .disabled(working)
    }
  }
  private var unread: Bool { !selected && app.unreadThreads.contains(identity) }
  private var boundAgent: [String: Any]? { app.superagent(forConversation: identity) }
  private var rowDescription: String {
    var parts = [title, harnessLabel, statusTitle]
    if let agent = boundAgent { parts.append("Superagent " + string(agent, "name", "Superagent")) }
    if unread { parts.append("unread") }
    return parts.joined(separator: ", ")
  }
  private func openThread() {
    app.selectJob(string(row, "id"), targetSection: destination)
  }
  private var rowContent: some View {
    HStack(spacing: 9) {
      ThreadHarnessIcons(row: row, size: 27, limit: 2)
      VStack(alignment: .leading, spacing: 5) {
        titleLine
        statusLine
      }
    }.padding(.leading, 10).padding(.vertical, 11).frame(maxWidth: .infinity, alignment: .leading)
      .contentShape(Rectangle())
  }
  private var remoteOriginBadge: (String, String)? {
    guard let origin = row["remote_origin"] as? [String: Any], !origin.isEmpty else { return nil }
    let source = string(origin, "source").lowercased()
    let name = string(origin, "name", "iPhone")
    if source == "watch" { return ("⌚️", "Sent from Apple Watch via \(name)") }
    return ("📱", "Synced with \(name)")
  }
  private var statusEmoji: String {
    switch status {
    case "needs_approval": return "✋"
    case "running": return "⚡️"
    case "completed": return "✅"
    case "failed": return "⚠️"
    case "queued": return "⏳"
    case "cancelled", "cancelling": return "⏹️"
    default: return ""
    }
  }
  private var titleLine: some View {
    HStack(spacing: 5) {
      if unread {
        Circle().fill(Color.qAccent).frame(width: 7, height: 7).help("New activity since you last opened this thread")
      }
      Text(title).font(.system(size: 12, weight: selected || unread ? .semibold : .regular)).lineLimit(1)
      if let agent = boundAgent {
        let agentName = string(agent, "name", "Superagent")
        HStack(spacing: 3) {
          SuperagentAvatar.badge(for: agent, size: 12)
          Text(agentName).lineLimit(1).frame(maxWidth: 90, alignment: .leading)
        }
        .font(.system(size: 9.5, weight: .semibold))
        .foregroundStyle(Color.qAccent)
        .padding(.horizontal, 5).padding(.vertical, 1.5)
        .background(Color.qAccent.opacity(0.12), in: Capsule())
        .help("Superagent session · \(agentName)" + (agent["memory_enabled"] as? Bool == true ? " · memory on" : " · memory off"))
        .layoutPriority(1)
        .accessibilityLabel("Superagent session, \(agentName)")
      }
      Spacer(minLength: 0)
      if let badge = remoteOriginBadge {
        Text(badge.0).font(.system(size: 10)).help(badge.1)
      }
      if pinned { Image(systemName: "pin.fill").font(.system(size: 8)).foregroundStyle(.secondary) }
    }
  }
  private var statusLine: some View {
    HStack(spacing: 5) {
      Text(harnessLabel).lineLimit(1).foregroundStyle(.secondary).help("Last used harness: " + harnessLabel)
      Spacer(minLength: 2)
      if status == "needs_approval" {
        HStack(spacing: 3) {
          Text("✋")
          if let waiting = RunStats.waitingSince(row) {
            LiveElapsedText(prefix: "Needs you · ", since: waiting, compact: true)
          } else {
            Text("Needs you")
          }
        }
        .font(.system(size: 9.5, weight: .semibold))
        .foregroundStyle(Brand.orange)
        .padding(.horizontal, 6).padding(.vertical, 1.5)
        .background(Brand.orange.opacity(0.14), in: Capsule())
        .lineLimit(1).layoutPriority(1)
      } else {
        ThreadStatusIndicator(status: status)
        Group {
          if status == "running", let started = RunStats.startDate(row) {
            LiveElapsedText(prefix: "⚡️ ", since: started)
          } else {
            Text(statusEmoji.isEmpty ? statusTitle : "\(statusEmoji) \(statusTitle)")
          }
        }.foregroundStyle(ThreadStatusIndicator.color(status)).lineLimit(1).layoutPriority(1)
      }
    }.font(.system(size: 10))
  }
}

struct SessionDevicePresencePill: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.openSettings) private var openSettings
  @State private var remoteRunning = false
  @State private var phoneSynced = false
  @State private var sharing = false
  @State private var deviceCount = 0
  @State private var watchPaired = false
  @ObservedObject private var keepAwake = KeepMacAwake.shared

  private func refresh() async {
    guard app.connected else { remoteRunning = false; phoneSynced = false; deviceCount = 0; watchPaired = false; return }
    guard let status = try? await app.engine.call("remote.status", [:]) as? [String: Any] else {
      remoteRunning = false
      phoneSynced = false
      deviceCount = 0
      watchPaired = false
      return
    }
    let running = status["running"] as? Bool == true
    let now = Date().timeIntervalSince1970
    let devices = (status["devices"] as? [[String: Any]] ?? []).filter {
      !($0["revoked"] is Double) && ($0["expires"] as? Double ?? 0) > now
    }
    deviceCount = devices.count
    watchPaired = devices.contains { string($0, "name").lowercased().contains("watch") }
    let profiles = status["profiles"] as? [[String: Any]] ?? []
    let projectProfileID = profiles.first { string($0, "project") == app.projectID }.map { string($0, "id") }
    let sharedToDevice = projectProfileID.map { pid in
      devices.contains { ($0["profiles"] as? [String] ?? []).contains(pid) }
    } ?? false
    remoteRunning = running
    phoneSynced = running && (sharedToDevice || devices.contains {
      $0["all_sessions"] as? Bool == true && !(($0["excluded_projects"] as? [String] ?? []).contains(app.projectID))
    }
      || (app.projectID.isEmpty && !devices.isEmpty))
  }

  private var canShareFromHere: Bool {
    remoteRunning && !phoneSynced && !app.projectID.isEmpty
  }

  private var tooltip: String {
    let awakeNote = keepAwake.assertionActive ? " Mac stays awake." : ""
    let deviceNote = deviceCount > 0
      ? " \(deviceCount) device\(deviceCount == 1 ? "" : "s") paired\(watchPaired ? " (incl. Apple Watch)" : "")."
      : ""
    if phoneSynced {
      return "Remote access enabled for a paired device.\(deviceNote)\(awakeNote) Click to manage."
    }
    if canShareFromHere {
      return "Share this project to paired iPhones. Manage session and project access separately.\(deviceNote)\(awakeNote)"
    }
    if remoteRunning {
      return "Private Tailscale connection is on.\(deviceNote)\(awakeNote) Click to manage phones."
    }
    return "On this Mac.\(deviceNote) Click to connect an iPhone or Apple Watch over your Tailscale account."
  }

  private func shareOrManage() async {
    if !canShareFromHere {
      app.settingsPage = 2
      openSettings()
      return
    }
    if sharing { return }
    sharing = true
    defer { sharing = false }
    do {
      let result = try await app.engine.call("remote.projects.share", ["project": app.projectID]) as? [String: Any] ?? [:]
      if result["ok"] as? Bool == true {
        app.notice = "Project access updated. Manage paired devices in Remote Access."
        await refresh()
        return
      }
      if result["skipped"] != nil {
        app.settingsPage = 2
        openSettings()
        return
      }
      let issue = string(result, "issue")
      app.notice = issue.isEmpty ? "This project could not be shared." : issue
    } catch {
      app.notice = error.localizedDescription
    }
  }

  var body: some View {
    Button {
      Task { await shareOrManage() }
    } label: {
      HStack(spacing: 6) {
        HStack(spacing: 4) {
          Circle().fill(Color.green).frame(width: 6, height: 6)
          Image(systemName: "laptopcomputer")
          ViewThatFits(in: .horizontal) {
            Text("MAC").fixedSize()
            Color.clear.frame(width: 0, height: 0)
          }
        }
        .foregroundStyle(.green)
        Text("·").foregroundStyle(.tertiary)
        HStack(spacing: 3) {
          Image(systemName: "iphone")
            .foregroundStyle(phoneSynced ? Color.green : Color.secondary.opacity(0.4))
          if deviceCount > 0 {
            Text("\(deviceCount)")
              .foregroundStyle(phoneSynced ? Color.green : Color.secondary)
              .help("\(deviceCount) paired device\(deviceCount == 1 ? "" : "s")")
          }
          if watchPaired {
            Image(systemName: "applewatch")
              .foregroundStyle(phoneSynced ? Color.green : Color.secondary.opacity(0.4))
              .help("Apple Watch paired")
          }
        }
        if canShareFromHere {
          Text(sharing ? "Sharing" : "Share")
        }
        if keepAwake.assertionActive {
          Image(systemName: "moon.zzz.fill")
            .foregroundStyle(Color.qAccent)
        }
      }
      .font(.system(size: 10.5, weight: .semibold))
      .padding(.horizontal, 9).padding(.vertical, 4)
      .background((phoneSynced ? Color.green : Color.primary).opacity(0.08), in: Capsule())
      .overlay(
        Capsule().strokeBorder((phoneSynced ? Color.green : Color.primary).opacity(0.18), lineWidth: 1)
      )
    }
    .buttonStyle(.plain)
    .help(tooltip)
    .accessibilityLabel(tooltip)
    .task(id: "\(app.connected)-\(app.projectID)-\(app.section)") { await refresh() }
  }
}

/// Header button that shows or hides the threads column. Clearly labeled and
/// highlighted so users can collapse or restore the sidebar at a glance.
struct ThreadsSidebarToggle: View {
  @EnvironmentObject var app: Workspace
  var body: some View {
    let collapsed = app.threadsSidebarCollapsed
    let attention = collapsed ? app.threadsAttention : .none
    Button(action: app.toggleThreadsSidebar) {
      HStack(spacing: 5) {
        Image(systemName: "sidebar.left")
          .font(.system(size: 11.5, weight: .semibold))
          .overlay(alignment: .topTrailing) {
            if attention != .none {
              Circle().fill(color(attention)).frame(width: 7, height: 7)
                .overlay(Circle().stroke(Color.qPanel, lineWidth: 1))
                .offset(x: 4, y: -3)
            }
          }
        Text(collapsed ? "Show threads" : "Hide threads")
          .font(.system(size: 11.5, weight: .semibold))
          .lineLimit(1)
      }
      .foregroundStyle(collapsed ? Color.qAccent : Color.primary)
      .padding(.horizontal, 9).padding(.vertical, 4)
      .background(
        collapsed ? Color.qAccent.opacity(0.13) : Color.primary.opacity(0.07),
        in: RoundedRectangle(cornerRadius: 7)
      )
      .overlay(
        RoundedRectangle(cornerRadius: 7)
          .strokeBorder(
            collapsed ? Color.qAccent.opacity(0.45) : Color.primary.opacity(0.18),
            lineWidth: 1
          )
          .allowsHitTesting(false)
      )
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .help((collapsed ? "Show Threads sidebar (⌃⌘S)" : "Hide Threads sidebar (⌃⌘S)")
      + (attention == .none ? "" : "\n" + attention.label))
    .accessibilityLabel(collapsed ? "Show threads" : "Hide threads")
    .accessibilityValue(attention.label)
    .accessibilityIdentifier("toolbar.toggleThreadsSidebar")
  }
  private func color(_ attention: ThreadsAttention) -> Color {
    switch attention {
    case .needsApproval: return .orange
    case .unread: return Color.qAccent
    case .running: return .green
    case .none: return .clear
    }
  }
}


/// Read-only links alongside thread approvals. Opening a link never grants an action.
private struct ProjectDecisions: View {
  @EnvironmentObject private var app: Workspace
  let search: String
  let approvalsVisible: Bool
  @State private var items = [[String: Any]]()
  @State private var failure = ""
  @State private var loading = true

  private var matches: [[String: Any]] {
    items.filter {
      search.isEmpty || [string($0, "title"), string($0, "detail"), string($0, "route")]
        .joined(separator: " ").localizedCaseInsensitiveContains(search)
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Project decisions").font(.headline)
        Spacer()
        Button { Task { await refresh() } } label: { Image(systemName: "arrow.clockwise") }
          .buttonStyle(.plain).disabled(loading).accessibilityLabel("Refresh project decisions")
      }
      if loading { ProgressView().controlSize(.small) }
      if !failure.isEmpty { Text(failure).font(.callout).foregroundStyle(.orange) }
      if !loading && matches.isEmpty && !approvalsVisible && failure.isEmpty {
        Text(search.isEmpty ? "No pending decisions found" : "No matching decisions")
          .font(.callout).foregroundStyle(.secondary)
      }
      ForEach(Array(matches.enumerated()), id: \.offset) { _, item in
        Button { open(item) } label: {
          VStack(alignment: .leading, spacing: 3) {
            Text(string(item, "title")).font(.callout.weight(.semibold)).lineLimit(2)
            Text(string(item, "detail")).font(.callout).foregroundStyle(.secondary).lineLimit(3)
          }.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
        }.buttonStyle(.plain).help(string(item, "detail"))
      }
      if approvalsVisible { Text("Thread approvals").font(.headline) }
    }
    .padding(6)
    .task(id: [app.connected, app.showSuperagentInspector, app.showQuorumWorkflow, app.section == "Factory Studio"]) {
      if !app.showSuperagentInspector && !app.showQuorumWorkflow { await refresh() }
    }
  }

  private func refresh() async {
    let project = app.projectID
    loading = true
    failure = ""
    defer { if !Task.isCancelled { loading = false } }
    guard app.connected, !project.isEmpty else {
      items = []
      failure = "Connect and open a project to check decisions."
      return
    }
    do {
      let data = try await app.engine.call("attention.list", ["project": project]) as? [String: Any] ?? [:]
      guard !Task.isCancelled, app.projectID == project else { return }
      items = data["items"] as? [[String: Any]] ?? []
      let unavailable = data["unavailable"] as? [String] ?? []
      if !unavailable.isEmpty { failure = "Could not check " + unavailable.joined(separator: ", ") }
    } catch {
      if !Task.isCancelled { items = []; failure = error.localizedDescription }
    }
  }

  private func open(_ item: [String: Any]) {
    guard app.connected, !app.projectID.isEmpty else { return }
    switch string(item, "route") {
    case "factory":
      app.factoryStudio.enter(app.projectID)
      app.factoryStudio.navigation.select("Inbox")
      app.showWelcome = false
      app.section = "Factory Studio"
    case "memory":
      app.openSuperagentInspector(string(item, "id"))
    case "quorum":
      app.workflowToOpen = string(item, "id")
      app.showQuorumWorkflow = true
    default: break
    }
  }
}
