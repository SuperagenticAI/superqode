import SwiftUI

struct SessionKey: Hashable {
  let project: String
  let conversation: String
}

extension RemoteRecord {
  var sessionKey: SessionKey {
    SessionKey(project: text("project"), conversation: text("conversation_id", id))
  }

  var sessionRank: (Int, Double, Double, String) {
    (active ? 1 : 0, raw.number("updated"), raw.number("created"), id)
  }

  static func recentSessions(_ jobs: [RemoteRecord], projects: [RemoteRecord]) -> [RemoteRecord] {
    let shared = Set(projects.map(\.id))
    var tips: [SessionKey: RemoteRecord] = [:]
    for job in jobs where job.text("kind") == "task" && shared.contains(job.sessionKey.project) {
      if let other = tips[job.sessionKey], other.sessionRank >= job.sessionRank { continue }
      tips[job.sessionKey] = job
    }
    return tips.values.filter { !$0.flag("archived") }.sorted { $0.sessionRank > $1.sessionRank }
  }
}

extension CompanionStore {
  var sessions: [RemoteRecord] { RemoteRecord.recentSessions(jobs, projects: projects) }

  func projectLabel(_ id: String) -> String {
    guard let name = projects.first(where: { $0.id == id })?.text("name") else { return "Unavailable project" }
    return projects.filter { $0.text("name") == name }.count > 1 ? "\(name) · \(id)" : name
  }
}

private struct OpenSession: Hashable {
  let id: String
  let key: SessionKey
}

private struct RepositoryBadge: View {
  var quorum = false
  var agentID = ""
  var avatar = ""

  /// Same djb2 hash as macOS RobotAvatars so a Superagent keeps the same face
  /// on every device when no explicit avatar was chosen on the Mac. An avatar
  /// synced from the service ("robot-07") always wins. The hash stays over the
  /// original 20 faces; robot-21 (terminal prompt) is picker opt-in only.
  private static func avatarAsset(seed: String, explicit: String = "") -> String {
    if explicit.hasPrefix("robot-"), let n = Int(explicit.dropFirst(6)), (1...21).contains(n) {
      return String(format: "Avatar-robot-%02d", n)
    }
    let hash = seed.unicodeScalars.reduce(5381) { (($0 << 5) &+ $0) &+ Int($1.value) }
    return String(format: "Avatar-robot-%02d", abs(hash) % 20 + 1)
  }

  var body: some View {
    Group {
      if quorum {
        Image(systemName: "checkmark.shield.fill")
          .font(.system(size: 18, weight: .semibold))
          .foregroundStyle(.orange)
          .frame(width: 38, height: 38)
          .background(LinearGradient(colors: [.pink, .orange],
                                     startPoint: .topLeading, endPoint: .bottomTrailing)
                        .opacity(0.22), in: RoundedRectangle(cornerRadius: 11))
      } else {
        Image(Self.avatarAsset(seed: agentID, explicit: avatar))
          .resizable().scaledToFit()
          .frame(width: 38, height: 38)
          .clipShape(RoundedRectangle(cornerRadius: 11))
      }
    }
    .accessibilityHidden(true)
  }
}

enum QuorumProjectOrder {
  static func sorted(_ projects: [RemoteRecord], workflows: [String: [RemoteRecord]],
                     activity: [String: [RemoteRecord]], receipts: [String: [RemoteRecord]]) -> [RemoteRecord] {
    func rank(_ item: RemoteRecord) -> Int {
      let runs = (workflows[item.id] ?? []) + (activity[item.id] ?? [])
      if runs.contains(where: { $0.active || $0.flag("running") || $0.flag("has_gate") }) { return 0 }
      if !runs.isEmpty || !(receipts[item.id] ?? []).isEmpty { return 1 }
      return 2
    }
    // Swift's stable sort preserves the project picker order within each group.
    return projects.sorted { rank($0) < rank($1) }
  }
}

struct SessionsScreen: View {
  @State private var opened: OpenSession?
  @EnvironmentObject private var store: CompanionStore
  @State private var query = ""
  @State private var project = ""
  @State private var viewMode = "sessions"
  @State private var inspectedSuperagent: RemoteRecord?
  @State private var composing: RemoteRecord?
  @State private var creatingSuperagent = false
  @State private var composingAgent: RemoteRecord?
  @State private var drafts = false
  @State private var settings = false

  private var filteredSuperagents: [RemoteRecord] {
    store.superagents.filter { agent in
      let projectID = agent.text("project_id")
      return (project.isEmpty || project == projectID) && (query.isEmpty ||
        [agent.text("name"), agent.text("role"), agent.text("repo_path"), store.projectLabel(projectID)]
          .contains { $0.localizedCaseInsensitiveContains(query) })
    }
  }

  private var quorumProjects: [RemoteRecord] {
    guard viewMode == "quorum" else { return [] }
    return (store.features.flag("quorum_workflows") ? store.toolProjects : store.projects).filter {
      (project.isEmpty || $0.id == project) &&
      (query.isEmpty || store.projectLabel($0.id).localizedCaseInsensitiveContains(query))
    }
  }

  private var matches: [RemoteRecord] {
    store.sessions.filter { job in
      let id = job.sessionKey.project
      return (project.isEmpty || project == id) && (query.isEmpty ||
        [job.text("conversation_title"), job.text("title"), store.projectLabel(id)]
          .contains { $0.localizedCaseInsensitiveContains(query) })
    }
  }

  var body: some View {
    let rows = matches
    let choices = store.toolProjects.filter { project.isEmpty || $0.id == project }
    List {
      Section {
        ConnectionStatus()
        if store.watchDraftID != nil {
          Button("Review draft from Apple Watch") { drafts = true }
        }
        if !store.reachable {
          Button("Reconnect to Mac") { Task { await store.refresh() } }
          Text("Check Tailscale on both devices and make sure your Mac is awake.").font(.caption)
        }
        if store.jobs.contains(where: { $0.text("status") == "needs_approval" }) {
          Button { store.activityFilter = "Approvals"; store.selectedTab = 1 } label: {
            Label("Review pending actions", systemImage: "hand.raised.fill").foregroundStyle(CompanionTheme.warning)
          }
        }
        if store.permissions.contains("tasks"), !choices.isEmpty || store.projects.isEmpty {
          Button {
            composing = choices.first ?? RemoteRecord(raw: ["id": .string("")])
          } label: { newLabel }
            .accessibilityIdentifier("sessions.new")
        }
      }.listRowBackground(CompanionTheme.panel)
      Picker("View", selection: $viewMode) {
        Text("Sessions").tag("sessions")
        Text("Superagents").tag("superagents")
        Text("Quorum").tag("quorum")
      }
      .pickerStyle(.segmented)
      .listRowBackground(Color.clear)
      .listRowInsets(EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0))
      if store.projects.count > 1 {
        Picker("Project", selection: $project) {
          Text("All projects").tag("")
          ForEach(store.projects) { Text(store.projectLabel($0.id)).tag($0.id) }
        }.listRowBackground(CompanionTheme.panel)
      }
      if viewMode == "quorum" {
        Section {
          Label(store.features.flag("quorum_workflows")
            ? "Start a workflow or tap a run to see progress, resume work or review an approval."
            : "Review progress and stop work on your Mac. Only approved presets can start from this device.", systemImage:"checkmark.shield")
            .font(.callout).foregroundStyle(.secondary)
        }
        .listRowBackground(Color.orange.opacity(0.08))
        let shared = QuorumProjectOrder.sorted(quorumProjects, workflows: store.quorumWorkflows,
          activity: store.workReviews, receipts: store.quorumReceipts)
        if shared.isEmpty {
          ContentUnavailableView("No matching projects", systemImage: "checkmark.shield",
            description: Text(project.isEmpty && query.isEmpty
              ? "Share project tools for this device in Remote settings on your Mac."
              : "Clear the search or select All projects to see other workflows."))
        }
        ForEach(shared) { item in
          QuorumHistory(project: item.id)
        }
      } else if viewMode == "superagents" {
        let agents = filteredSuperagents
        if canManageSuperagents {
          Section {
            Button {
              creatingSuperagent = true
            } label: {
              Label("New Superagent", systemImage: "plus").font(.headline)
                .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 6)
            }
            .disabled(!store.canMutate)
            .accessibilityIdentifier("superagents.new")
          } footer: {
            Text("Creates a persistent helper for a shared Git repository on your Mac. Your code never leaves the Mac.")
          }.listRowBackground(CompanionTheme.panel)
        }
        if agents.isEmpty {
          ContentUnavailableView(
            store.superagents.isEmpty ? "No Superagents yet" : "No matching Superagents",
            systemImage: "sparkles.rectangle.stack",
            description: Text(store.superagents.isEmpty
              ? (canManageSuperagents ? "Tap New Superagent to create one for a shared Git repository." : "Open Superagents on your Mac and create one for a shared repository.")
              : "Try clearing the search or project filter.")
          )
        } else {
          Section("Repository Superagents") {
            ForEach(agents) { agent in
              superagentRow(agent)
            }
          }.listRowBackground(CompanionTheme.panel)
        }
      } else {
        if let first = rows.first {
          Section(query.isEmpty ? "Continue" : "Best recent match") { sessionRow(first) }
            .listRowBackground(CompanionTheme.accent.opacity(0.10))
          if rows.count > 1 {
            Section("Recent") {
              ForEach(rows.dropFirst()) { sessionRow($0) }
            }.listRowBackground(CompanionTheme.panel)
          }
        } else if store.reachable {
          ContentUnavailableView(store.projects.isEmpty ? "No shared projects" : "No recent sessions",
            systemImage: "bubble.left.and.bubble.right",
            description: Text(store.projects.isEmpty ? "Start a session on your Mac. In Remote Access, check that this iPhone can sync sessions or has a shared project." : "Find older sessions in Explore or start a new session."))
        }
        NavigationLink("Browse all projects and older sessions") { ProjectsScreen() }.accessibilityIdentifier("sessions.projects")
          .listRowBackground(Color.clear)
      }
    }
    .scrollContentBackground(.hidden).background(CompanionTheme.background)
    .navigationTitle("Sessions").searchable(text: $query, prompt: viewMode == "quorum" ? "Search projects" : viewMode == "superagents" ? "Search Superagents" : "Search recent sessions and projects")
    .navigationDestination(item: $opened) { selection in
      JobScreen(identity: selection.id, following: selection.key)
    }
    .toolbar {
      ToolbarItem(placement: .topBarLeading) {
        Button { settings = true } label: {
          HStack(spacing: 6) {
            Image(systemName: store.reachable ? "desktopcomputer" : "wifi.exclamationmark")
            Text(store.macName).lineLimit(1).truncationMode(.tail)
          }.font(.subheadline)
        }.accessibilityLabel(store.macName + ", Mac and settings")
      }
      ToolbarItem(placement: .topBarTrailing) {
        Button { drafts = true } label: { Label("Drafts", systemImage: "tray.full") }
          .accessibilityIdentifier("sessions.drafts")
      }
    }
    .onChange(of: store.projects) { _, items in if !items.contains(where: { $0.id == project }) { project = "" } }
    .onChange(of: viewMode) { _, _ in query = "" }
    .sheet(item: $inspectedSuperagent) { agent in
      NavigationStack {
        CompanionSuperagentMemorySheet(agent: agent) { chosen in
          inspectedSuperagent = nil
          composingAgent = chosen
        }
      }
    }
    .sheet(isPresented: $creatingSuperagent) {
      NavigationStack { CompanionSuperagentEditor(initialProject: project) }
    }
    .sheet(item: $composingAgent) { agent in
      NavigationStack {
        ComposeTaskScreen(project: agent.text("project_id"), superagentID: agent.id)
      }
    }
    .sheet(item: $composing) { item in NavigationStack { ComposeTaskScreen(project: item.id) } }
    .sheet(isPresented: $drafts, onDismiss: { store.watchDraftID = nil }) { NavigationStack { DraftsScreen() } }
    .sheet(isPresented: $settings) {
      NavigationStack { CompanionSettingsScreen().toolbar {
        ToolbarItem(placement: .confirmationAction) { Button("Done") { settings = false } }
      } }
    }
    // List creates sections lazily. Load off-screen projects too so a run can surface at the top.
    .task(id: store.reachable ? quorumProjects.map(\.id) : []) {
      await store.preloadQuorumReceipts(for: quorumProjects)
    }
    .refreshable {
      await store.refresh()
      await store.preloadQuorumReceipts(for: quorumProjects)
    }
  }

  private var newLabel: some View {
    Label("New session", systemImage: "square.and.pencil").font(.headline)
      .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 6)
  }

  /// Superagent administration is separate from starting a task.
  private var canManageSuperagents: Bool {
    store.permissions.contains("superagents") && store.features.flag("superagents_manage")
      && !store.toolProjects.isEmpty
  }

  private func sessionRow(_ job: RemoteRecord) -> some View {
    let key = job.sessionKey
    return Button {
      opened = OpenSession(id: job.id, key: key)
    } label: {
      VStack(alignment: .leading, spacing: 3) {
        HStack {
          Label(store.projectLabel(key.project), systemImage: "folder")
          Spacer()
          if job.raw.number("updated") > 0 {
            Text(Date(timeIntervalSince1970: job.raw.number("updated")), style: .relative)
          }
        }.font(.caption).foregroundStyle(.secondary)
        if let guest = GuestDestination.from(job) { GuestBadge(guest: guest) }
        JobRow(job: job)
      }.padding(.vertical, 4)
    }.buttonStyle(.plain).accessibilityIdentifier("session." + key.conversation)
  }

  private func superagentRow(_ agent: RemoteRecord) -> some View {
    let memoryEnabled = agent.flag("memory_enabled")
    let memoryCount = Int(agent.raw.number("memory_count"))
    let projectID = agent.text("project_id")
    return Button {
      inspectedSuperagent = agent
    } label: {
      HStack(spacing: 12) {
        RepositoryBadge(agentID: agent.id, avatar: agent.text("avatar"))
        VStack(alignment: .leading, spacing: 3) {
          Text(agent.text("name", "Superagent"))
            .font(.headline)
            .foregroundStyle(.primary)
          Text(store.projectLabel(projectID))
            .font(.caption)
            .foregroundStyle(.secondary)
          if !agent.text("role").isEmpty {
            Text(agent.text("role"))
              .font(.caption)
              .foregroundStyle(.secondary)
              .lineLimit(1)
          }
        }
        Spacer()
        VStack(alignment: .trailing, spacing: 2) {
          Text(memoryEnabled ? "\(memoryCount) memories" : "Memory off")
            .font(.caption.weight(.medium))
            .foregroundStyle(memoryEnabled ? CompanionTheme.accent : .secondary)
          Image(systemName: "chevron.right")
            .font(.caption2)
            .foregroundStyle(.tertiary)
        }
      }
      .padding(.vertical, 4)
    }
    .buttonStyle(.plain)
    .accessibilityIdentifier("superagent." + agent.id)
  }
}

private struct CompanionMemoryEntry: Identifiable, Equatable {
  let id: String
  let record: [String: JSONValue]
  let applicability: [String: JSONValue]

  init(raw: [String: JSONValue]) {
    let rec = raw.object("record")
    self.record = rec
    self.applicability = raw.object("applicability")
    self.id = rec.text("id", UUID().uuidString)
  }
}

private struct CompanionSuperagentMemorySheet: View {
  let agent: RemoteRecord
  var onNewSession: (RemoteRecord) -> Void = { _ in }
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  @State private var items: [CompanionMemoryEntry] = []
  @State private var quorumItems: [RemoteRecord] = []
  @State private var loading = true
  @State private var busy = false
  @State private var error = ""
  @State private var editingRecord: CompanionMemoryEntry?
  @State private var editDraft = ""
  @State private var editReason = ""
  @State private var pendingForget: CompanionMemoryEntry?
  @State private var editingAgent = false
  @State private var confirmingDelete = false

  /// Always render the freshest roster copy so edits made here show immediately.
  private var current: RemoteRecord { store.superagents.first { $0.id == agent.id } ?? agent }
  private var canManage: Bool {
    store.canMutate && store.permissions.contains("superagents") && store.features.flag("superagents_manage")
  }

  var body: some View {
    List {
      Section {
        HStack(spacing: 12) {
          RepositoryBadge(agentID: agent.id, avatar: agent.text("avatar"))
          VStack(alignment: .leading, spacing: 4) {
            Text(current.text("name", "Superagent")).font(.headline)
            if !current.text("role").isEmpty {
              Text(current.text("role")).font(.subheadline).foregroundStyle(.secondary)
            }
            Text(current.flag("memory_enabled")
              ? "SpecMem · \(items.count) active memories"
              : "Memory is turned off for this Superagent")
              .font(.caption)
              .foregroundStyle(.secondary)
            if current.text("status") == "paused" {
              Text("Paused — resume before starting work").font(.caption).foregroundStyle(CompanionTheme.warning)
            }
          }
        }
        .padding(.vertical, 2)
      }.listRowBackground(CompanionTheme.panel)

      if store.canMutate && store.permissions.contains("tasks") {
        Section {
          Button {
            onNewSession(current)
          } label: {
            Label("Start New Session", systemImage: "square.and.pencil")
          }
          .disabled(current.text("status") != "active" && !current.text("status").isEmpty)
          .accessibilityIdentifier("superagent.newsession")
        }.listRowBackground(CompanionTheme.panel)
      }
      if canManage {
        Section {
          Button {
            editingAgent = true
          } label: {
            Label("Edit Superagent", systemImage: "pencil")
          }
          .accessibilityIdentifier("superagent.edit")
          if store.permissions.contains("approve") {
            Button(role: .destructive) {
              confirmingDelete = true
            } label: {
              Label("Delete Superagent", systemImage: "trash")
            }
            .accessibilityIdentifier("superagent.delete")
          }
        }.listRowBackground(CompanionTheme.panel)
      }

      if !error.isEmpty {
        Section {
          Text(error).font(.caption).foregroundStyle(CompanionTheme.warning)
        }.listRowBackground(CompanionTheme.panel)
      }

      if !quorumItems.isEmpty {
        Section("Quorum Reviews") {
          ForEach(quorumItems.prefix(3)) { rec in
            quorumRow(rec)
          }
        }.listRowBackground(CompanionTheme.panel)
      }

      if loading {
        Section {
          HStack(spacing: 8) {
            ProgressView()
            Text("Loading memories…").font(.subheadline).foregroundStyle(.secondary)
          }
        }.listRowBackground(CompanionTheme.panel)
      } else if items.isEmpty {
        ContentUnavailableView(
          "No memories yet",
          systemImage: "brain",
          description: Text("Verified checks, file findings, and explicit notes remembered by this Superagent appear here.")
        )
      } else {
        Section("Memories") {
          ForEach(items) { entry in
            memoryRow(entry)
          }
        }.listRowBackground(CompanionTheme.panel)
      }
    }
    .scrollContentBackground(.hidden)
    .background(CompanionTheme.background)
    .navigationTitle("Memory")
    .navigationBarTitleDisplayMode(.inline)
    .toolbar {
      ToolbarItem(placement: .confirmationAction) {
        Button("Done") { dismiss() }
      }
    }
    .task {
      await loadMemories()
      quorumItems = await store.loadQuorumReceipts(project: agent.text("project_id"))
    }
    .refreshable {
      await loadMemories()
      quorumItems = await store.loadQuorumReceipts(project: agent.text("project_id"))
    }
    .sheet(item: $editingRecord) { entry in
      let rec = entry.record
      NavigationStack {
        Form {
          Section("Corrected memory") {
            TextEditor(text: $editDraft).frame(minHeight: 110)
          }
          Section("Reason (optional)") {
            TextField("Why this changed", text: $editReason)
          }
        }
        .navigationTitle("Correct Memory")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
          ToolbarItem(placement: .cancellationAction) {
            Button("Cancel") { editingRecord = nil }
          }
          ToolbarItem(placement: .confirmationAction) {
            Button("Save") {
              Task { await saveCorrection(record: rec) }
            }
            .disabled(busy || !store.canMutate || editDraft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          }
        }
      }
    }
    .sheet(isPresented: $editingAgent) {
      NavigationStack { CompanionSuperagentEditor(agent: current) }
    }
    .confirmationDialog(
      "Delete this Superagent?",
      isPresented: $confirmingDelete,
      titleVisibility: .visible
    ) {
      Button("Delete and Clear Memories", role: .destructive) {
        Task {
          busy = true
          let ok = await store.deleteSuperagent(id: agent.id, clearMemory: true)
          busy = false
          if ok { dismiss() } else { error = "Could not delete this Superagent on the Mac." }
        }
      }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text("This removes the Superagent and its memories on your Mac. Your Git repository and code files are not touched.")
    }
    .confirmationDialog(
      "Forget this memory?",
      isPresented: Binding(
        get: { pendingForget != nil },
        set: { if !$0 { pendingForget = nil } }
      ),
      titleVisibility: .visible
    ) {
      Button("Forget Permanently", role: .destructive) {
        if let entry = pendingForget {
          let rec = entry.record
          pendingForget = nil
          Task { await forgetMemory(record: rec) }
        }
      }
      Button("Cancel", role: .cancel) { pendingForget = nil }
    } message: {
      Text("This permanently removes the memory and prevents this Superagent from learning it again from the same source.")
    }
  }

  private func memoryRow(_ entry: CompanionMemoryEntry) -> some View {
    let rec = entry.record
    let app = entry.applicability
    let stale = app.text("status") == "stale"
    let kind = rec.text("kind", "note").replacingOccurrences(of: "_", with: " ").capitalized
    let verification = rec.text("verification", "unverified").replacingOccurrences(of: "_", with: " ")
    let rev = Int(rec.number("revision"))
    return VStack(alignment: .leading, spacing: 6) {
      HStack(spacing: 6) {
        Text(kind)
          .font(.caption2.weight(.semibold))
          .padding(.horizontal, 6)
          .padding(.vertical, 2)
          .background(CompanionTheme.accent.opacity(0.14), in: Capsule())
          .foregroundStyle(CompanionTheme.accent)
        Text(verification)
          .font(.caption2)
          .foregroundStyle(.secondary)
        if stale {
          Text("Stale")
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(CompanionTheme.warning.opacity(0.16), in: Capsule())
            .foregroundStyle(CompanionTheme.warning)
        }
        Spacer()
        Text("rev \(rev)")
          .font(.caption2.monospacedDigit())
          .foregroundStyle(.tertiary)
      }
      Text(rec.text("text"))
        .font(.subheadline)
        .textSelection(.enabled)
      if stale, !app.text("reason").isEmpty {
        Text(app.text("reason"))
          .font(.caption2)
          .foregroundStyle(CompanionTheme.warning)
      }
      if canManage {
        HStack(spacing: 14) {
          Button("Correct") {
            editDraft = rec.text("text")
            editReason = ""
            editingRecord = entry
          }
          .font(.caption.weight(.medium))
          .disabled(busy || !store.canMutate)

          Button("Forget", role: .destructive) {
            pendingForget = entry
          }
          .font(.caption.weight(.medium))
          .disabled(busy || !store.canMutate)
        }
        .padding(.top, 2)
      } else {
        Text("Read-only access on this device")
          .font(.caption2)
          .foregroundStyle(.tertiary)
      }
    }
    .padding(.vertical, 4)
  }

  private func loadMemories() async {
    guard let api = store.api else { loading = false; return }
    loading = true
    error = ""
    defer { loading = false }
    do {
      let result = try await api.rpc("superagents.memory.list", [
        "agent_id": .string(agent.id),
        "limit": .number(50),
      ])
      items = (result.object["items"]?.array ?? []).map { CompanionMemoryEntry(raw: $0.object) }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func saveCorrection(record: [String: JSONValue]) async {
    guard let api = store.api else { return }
    busy = true
    error = ""
    defer { busy = false }
    let memoryID = record.text("id")
    let rev = Int(record.number("revision"))
    do {
      _ = try await api.rpc(
        "superagents.memory.correct",
        [
          "agent_id": .string(agent.id),
          "memory_id": .string(memoryID),
          "expected_revision": .number(Double(rev)),
          "content": .string(editDraft.trimmingCharacters(in: .whitespacesAndNewlines)),
          "reason": .string(editReason.trimmingCharacters(in: .whitespacesAndNewlines)),
        ],
        key: "correct:\(agent.id):\(memoryID):\(rev):\(UUID().uuidString)"
      )
      editingRecord = nil
      await loadMemories()
      await store.refreshActivity()
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func forgetMemory(record: [String: JSONValue]) async {
    guard let api = store.api else { return }
    busy = true
    error = ""
    defer { busy = false }
    let memoryID = record.text("id")
    let rev = Int(record.number("revision"))
    do {
      _ = try await api.rpc(
        "superagents.memory.forget",
        [
          "agent_id": .string(agent.id),
          "memory_id": .string(memoryID),
          "expected_revision": .number(Double(rev)),
          "suppress": .bool(true),
        ],
        key: "forget:\(agent.id):\(memoryID):\(rev):\(UUID().uuidString)"
      )
      await loadMemories()
      await store.refreshActivity()
    } catch {
      self.error = error.localizedDescription
    }
  }
}

/// Create or edit a repository Superagent on the paired Mac. Provider switching
/// and CLI memory policy stay on the Mac; this covers identity, memory and status.
private struct CompanionSuperagentEditor: View {
  var agent: RemoteRecord? = nil
  var initialProject: String = ""
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  @State private var name: String
  @State private var role: String
  @State private var projectID: String
  @State private var memoryEnabled: Bool
  @State private var status: String
  @State private var busy = false
  @State private var error = ""

  init(agent: RemoteRecord? = nil, initialProject: String = "") {
    self.agent = agent
    self.initialProject = initialProject
    _name = State(initialValue: agent?.text("name") ?? "")
    _role = State(initialValue: agent?.text("role") ?? "")
    _projectID = State(initialValue: agent?.text("project_id") ?? initialProject)
    _memoryEnabled = State(initialValue: agent?.flag("memory_enabled") ?? true)
    _status = State(initialValue: agent?.text("status", "active") ?? "active")
  }

  private var choices: [RemoteRecord] { store.toolProjects }
  private var canSave: Bool {
    !busy && store.canMutate && store.permissions.contains("superagents")
      && (agent != nil || !projectID.isEmpty)
  }

  var body: some View {
    Form {
      if agent == nil {
        Section {
          Picker("Project", selection: $projectID) {
            Text("Choose…").tag("")
            ForEach(choices) { Text(store.projectLabel($0.id)).tag($0.id) }
          }
        } header: {
          Text("Repository")
        } footer: {
          Text("Superagents need a Git repository shared with this \(CompanionDevice.name). Non-Git folders continue as ordinary sessions.")
        }
      } else {
        Section("Repository") {
          Text(store.projectLabel(projectID)).foregroundStyle(.secondary)
        }
      }
      Section("Identity") {
        TextField("Name (optional)", text: $name)
          .accessibilityIdentifier("superagent.name")
        TextField("Role, e.g. Checkout specialist", text: $role)
          .accessibilityIdentifier("superagent.role")
      }
      Section {
        Toggle("SpecMem memory", isOn: $memoryEnabled)
      } footer: {
        Text("Remembers verified checks and notes for this repository. You can correct or forget anything later.")
      }
      if agent != nil {
        Section("Status") {
          Picker("Status", selection: $status) {
            Text("Active").tag("active")
            Text("Paused").tag("paused")
            Text("Archived").tag("archived")
          }.pickerStyle(.segmented)
        }
      }
      if !error.isEmpty {
        Section {
          Text(error).font(.caption).foregroundStyle(CompanionTheme.warning).textSelection(.enabled)
        }
      }
    }
    .navigationTitle(agent == nil ? "New Superagent" : "Edit Superagent")
    .navigationBarTitleDisplayMode(.inline)
    .toolbar {
      ToolbarItem(placement: .cancellationAction) {
        Button("Cancel") { dismiss() }.disabled(busy)
      }
      ToolbarItem(placement: .confirmationAction) {
        Button(agent == nil ? "Create" : "Save") { Task { await save() } }
          .disabled(!canSave)
          .accessibilityIdentifier("superagent.save")
      }
    }
    .onAppear {
      if projectID.isEmpty { projectID = choices.first?.id ?? "" }
    }
  }

  private func save() async {
    busy = true
    error = ""
    defer { busy = false }
    let trimmedName = name.trimmingCharacters(in: .whitespacesAndNewlines)
    let trimmedRole = role.trimmingCharacters(in: .whitespacesAndNewlines)
    do {
      if let agent {
        _ = try await store.updateSuperagent(id: agent.id, fields: [
          "name": .string(trimmedName.isEmpty ? agent.text("name", "Superagent") : trimmedName),
          "role": .string(trimmedRole),
          "memory_enabled": .bool(memoryEnabled),
          "status": .string(status),
        ])
      } else {
        _ = try await store.createSuperagent(
          project: projectID, name: trimmedName, role: trimmedRole, memoryEnabled: memoryEnabled)
      }
      dismiss()
    } catch {
      self.error = error.localizedDescription
    }
  }
}

private struct QuorumHistory: View {
  @EnvironmentObject private var store: CompanionStore
  let project: String
  @State private var loading = false
  @State private var refreshID = UUID()
  @State private var issue = ""
  private var supportsWorkflows: Bool {
    store.features.flag("quorum_workflows") && store.toolProjects.contains { $0.id == project }
  }
  private var workflows: [RemoteRecord] {
    let recent = store.quorumWorkflows[project] ?? []
    guard supportsWorkflows else { return recent }
    let known = Set(recent.map(\.id))
    return recent + (store.workReviews[project] ?? []).filter { !known.contains($0.id) }
  }

  var body: some View {
    Section {
      if !store.reachable {
        Text("Reconnect to view reviews.")
      } else if store.isPreview {
        Text("Run a review on a paired Mac to see results here.")
      } else {
        if supportsWorkflows {
          NavigationLink { QuorumLaunchView(project: project) } label: {
            Label("New Quorum workflow", systemImage: "plus.circle")
          }.disabled(!store.canLaunchWorkflow(project))
          if let help = store.workflowAccessIssue(project) {
            Text(help)
              .font(.caption).foregroundStyle(.secondary)
          }
        }
        if let items = store.quorumReceipts[project] {
          history(items)
        } else if let error = store.quorumListIssues[project], !loading {
          Label("Couldn’t load Quorum history", systemImage: "exclamationmark.triangle")
            .foregroundStyle(CompanionTheme.warning)
          Text(error).font(.footnote).foregroundStyle(.secondary)
          Button("Retry", action: reload)
        } else {
          ProgressView("Loading reviews…")
        }
      }
    } header: {
      HStack { RepositoryBadge(quorum: true); Text(store.projectLabel(project)) }
    }
    .listRowBackground(CompanionTheme.panel)
    .task(id: store.reachable ? refreshID : nil) {
      guard store.reachable, !store.isPreview else { return }
      if loading {
        _ = await store.loadQuorumReceipts(project: project)
        loading = false
      }
      while store.reachable && !Task.isCancelled {
        await store.syncWork(project)
        do { try await Task.sleep(for: .seconds(10)) } catch { return }
        if supportsWorkflows { _ = await store.loadQuorumReceipts(project: project, publish: false) }
      }
    }
  }

  private func reload() {
    loading = true
    refreshID = UUID()
  }

  @ViewBuilder private func history(_ items: [RemoteRecord]) -> some View {
    Group {
        HStack {
          if let stamp=store.workSync[project] { Text("Updated \(stamp,style:.relative) ago").font(.caption) }
          else { Text("Workflow status unavailable").font(.caption) }
          Spacer()
          Button("Refresh", action: reload).disabled(loading)
        }
        ForEach(supportsWorkflows ? [] : store.workReviews[project] ?? []) { row in
          VStack(alignment:.leading,spacing:5){
            Text(row.text("status").capitalized+" · "+row.text("tests")).font(.headline)
            Text("\(Int(row.raw.number("calls")))/\(Int(row.raw.number("limit"))) calls").font(.caption)
            Text(row.text("grades")).font(.caption)
            if row.text("status")=="running" && store.permissions.contains("cancel"){
              Button("Stop",role:.destructive){Task{
                let ok=await store.workAction(project,row,stop:true)
                issue=ok ? "Stop requested.":"Refresh to confirm the run status."
              }}
            }
          }
        }
        if store.permissions.isSuperset(of:["tasks","review"]) {
          ForEach(store.workPresets[project] ?? []) { row in
            Button("Start \(row.id) · up to \(Int(row.raw.number("cap"))) calls") {
              Task {
                let ok=await store.workAction(project,row,stop:false)
                issue=ok ? "Request received.":"Check the Mac before retrying."
              }
            }
          }
        }
        ForEach(workflows) { run in
          if supportsWorkflows {
            NavigationLink { QuorumDetailView(project: project, runID: run.id) } label: {
              WorkflowRow(run: run)
            }
          } else {
            DisclosureGroup {
              Text(run.id).font(.caption.monospaced())
              Text(run.flag("reviewed") ? "Reviewers agreed" : "No agreement recorded")
              Text(run.flag("verified") ? "Automated checks passed" : "No passing verification")
              if run.flag("evidence_stale") {
                Label("Verification evidence changed. Review on Mac.", systemImage: "exclamationmark.triangle")
              }
              Text(run.flag("apply_pending") ? "Apply unconfirmed. Inspect the Mac." :
                run.flag("applied") ? "Applied on Mac" : "Not applied")
              Text(run.flag("release_ready") ? "Release ready" : "Release not cleared")
              ForEach(run.raw.records("stages")) { stage in
                Text("\(stage.id.capitalized) · \(stage.text("status")) · \(Int(stage.raw.number("rounds"))) rounds")
              }
              Text("Inspect changes and take action on your Mac.").foregroundStyle(.secondary)
            } label: {
              VStack(alignment: .leading) {
                Label("Workflow · \(run.text("status").replacingOccurrences(of: "_", with: " "))", systemImage: "checkmark.shield")
                Text("\(Int(run.raw.number("provider_calls"))) of \(Int(run.raw.number("max_provider_calls"))) calls").font(.subheadline).foregroundStyle(.secondary)
              }
            }
          }
        }
        if items.isEmpty && workflows.isEmpty && (store.workReviews[project] ?? []).isEmpty {
          Text(supportsWorkflows ? "No workflows yet." : "No reviews yet. Start one on your Mac.").foregroundStyle(.secondary)
        }
        ForEach(items) { item in
          quorumRow(item)
            .swipeActions(edge: .trailing, allowsFullSwipe: false) {
              if store.canMutate && store.permissions.contains("review") {
                Button(role: .destructive) {
                  Task {
                    let ok = await store.deleteQuorumReceipt(
                      project: project, runID: item.text("run_id"))
                    issue = ok ? "" : "Could not delete this review on the Mac."
                  }
                } label: {
                  Label("Delete", systemImage: "trash")
                }
              }
            }
        }
        if !issue.isEmpty {
          Text(issue).font(.caption).foregroundStyle(.orange)
        }
    }
  }
}

@ViewBuilder
private func quorumRow(_ rec: RemoteRecord) -> some View {
    let dec = rec.raw.object("decision")
    let verdict = dec.text("verdict", "PAUSED")
    let members: [String] = (rec.raw["members"]?.array ?? []).compactMap { val in
      if case .string(let s) = val { return s.capitalized }
      return nil
    }
    let isStale = rec.flag("stale")
    let title = verdict == "APPROVE" ? "Reviewer approved" : (verdict == "REJECT" ? "Rejected" : (verdict == "PAUSED" ? "Paused" : "Changes requested"))
    let tint: Color = verdict == "APPROVE" ? .green : (verdict == "PAUSED" ? .orange : .red)
    let reason = dec.text("reason")
    VStack(alignment: .leading, spacing: 3) {
      HStack {
        Text(title)
          .font(.subheadline.weight(.semibold))
          .foregroundStyle(tint)
        Spacer()
        if isStale {
          Text("Stale").font(.caption2).foregroundStyle(.orange)
        }
      }
      Text(members.isEmpty ? "Independent reviewer" : members.joined(separator: ", "))
        .font(.caption).foregroundStyle(.secondary)
      if !reason.isEmpty {
        Text(reason).font(.caption2).foregroundStyle(.secondary).lineLimit(2)
      }
    }
  }
