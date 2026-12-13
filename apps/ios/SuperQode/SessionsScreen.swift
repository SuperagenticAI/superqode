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

struct SessionsScreen: View {
  @State private var opened: OpenSession?
  @EnvironmentObject private var store: CompanionStore
  @State private var query = ""
  @State private var project = ""
  @State private var composing: RemoteRecord?
  @State private var drafts = false
  @State private var settings = false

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
    let choices = store.projects.filter { project.isEmpty || $0.id == project }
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
        if !choices.isEmpty && store.permissions.contains("tasks") {
          if choices.count == 1 {
            Button { composing = choices.first } label: { newLabel }
              .accessibilityIdentifier("sessions.new")
          } else {
            Menu {
              ForEach(choices) { item in
                Button(store.projectLabel(item.id)) { composing = item }
              }
            } label: { newLabel }.accessibilityIdentifier("sessions.new")
          }
        }
      }.listRowBackground(CompanionTheme.panel)
      if store.projects.count > 1 {
        Picker("Project", selection: $project) {
          Text("All projects").tag("")
          ForEach(store.projects) { Text(store.projectLabel($0.id)).tag($0.id) }
        }.listRowBackground(CompanionTheme.panel)
      }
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
          description: Text(store.projects.isEmpty ? "Open a project on your Mac. In Settings → Remote, choose Share beside this device." : "Find older sessions in Explore or start a new session."))
      }
      NavigationLink("Browse all projects and older sessions") { ProjectsScreen() }.accessibilityIdentifier("sessions.projects")
        .listRowBackground(Color.clear)
    }
    .scrollContentBackground(.hidden).background(CompanionTheme.background)
    .navigationTitle("Sessions").searchable(text: $query, prompt: "Search recent sessions and projects")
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
    .sheet(item: $composing) { item in NavigationStack { ComposeTaskScreen(project: item.id) } }
    .sheet(isPresented: $drafts, onDismiss: { store.watchDraftID = nil }) { NavigationStack { DraftsScreen() } }
    .sheet(isPresented: $settings) {
      NavigationStack { CompanionSettingsScreen().toolbar {
        ToolbarItem(placement: .confirmationAction) { Button("Done") { settings = false } }
      } }
    }
    .refreshable { await store.refresh() }
  }

  private var newLabel: some View {
    Label("New session", systemImage: "square.and.pencil").font(.headline)
      .frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 6)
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
        JobRow(job: job)
      }.padding(.vertical, 4)
    }.buttonStyle(.plain).accessibilityIdentifier("session." + key.conversation)
  }
}
