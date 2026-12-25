import SwiftUI
import WatchConnectivity
import WatchKit

@main struct SuperQodeWatch: App {
  @StateObject private var link = PhoneLink()
  @Environment(\.scenePhase) private var phase
  var body: some Scene {
    WindowGroup {
      NavigationStack {
        List {
          let approvalRows = link.rows.filter { $0["status"] == "needs_approval" }
          if !approvalRows.isEmpty {
            Section("Needs Approval") {
              ForEach(approvalRows, id: \.self) { row in
                NavigationLink {
                  ReplyScreen(link: link, row: row)
                } label: {
                  VStack(alignment: .leading, spacing: 2) {
                    Label(row["name"] ?? "Session", systemImage: "hand.raised.fill")
                      .font(.caption2.weight(.semibold))
                      .foregroundStyle(.orange)
                    Text(row["title"] ?? "Pending action")
                      .font(.footnote)
                      .lineLimit(2)
                    Text("Review full diff on iPhone")
                      .font(.caption2)
                      .foregroundStyle(.secondary)
                  }
                }
              }
            }
          }
          if !link.quorum.isEmpty {
            Section("⚖️ Quorum") {
              ForEach(link.quorum, id: \.self) { item in
                VStack(alignment: .leading, spacing: 2) {
                  Label(item["project"] ?? "Project", systemImage: "checkmark.shield.fill")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(.orange)
                  let verdict = item["verdict"]
                  Text(verdict?.capitalized ?? "On hold")
                    .font(.footnote.weight(.semibold))
                  if item["canStop"] == "yes" {
                    Button("Stop",role:.destructive) {
                      link.send(item.merging(["action":"stopWork"]){_,new in new}){ _ in link.refresh() }
                    }
                  }
                  Text(item["detail"] ?? "Open on iPhone")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                }
              }
            }
          }
          if !link.superagents.isEmpty {
            Section("🤖 Superagents") {
              ForEach(link.superagents, id: \.self) { agent in
                NavigationLink {
                  SuperagentWatchDetail(agent: agent)
                } label: {
                  VStack(alignment: .leading, spacing: 2) {
                    Text(agent["name"] ?? "Superagent")
                      .font(.footnote.weight(.semibold)).lineLimit(2)
                    if agent["project"] != agent["name"] {
                      Text(agent["project"] ?? "").font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Label(agent["memories"] ?? "", systemImage: "brain")
                      .font(.caption2).foregroundStyle(LinearGradient(colors: [.purple, .pink],
                        startPoint: .leading, endPoint: .trailing))
                  }
                }
              }
            }
          }
          if !link.projects.isEmpty {
            NavigationLink {
              List(link.projects, id: \.self) { row in
                NavigationLink(row["name"] ?? "Project") { ReplyScreen(link: link, row: row) }
              }.navigationTitle("New session")
            } label: { Label("New session", systemImage: "plus") }
          }
          if !link.factories.isEmpty {
            let activeRuns = link.factories.filter { $0["kind"] == "progress" }.count
            Section {
              NavigationLink {
                List {
                  ForEach(["progress", "trial"], id: \.self) { kind in
                    let items = link.factories.filter { $0["kind"] == kind }
                    if !items.isEmpty {
                      Section(kind == "trial" ? "Start a trial" : "Active & recent") {
                        ForEach(items, id: \.self) { item in
                          if kind == "trial" {
                            NavigationLink { ReplyScreen(link: link, row: item) } label: { FactoryRow(row: item) }
                          } else {
                            NavigationLink { FactoryWatchDetailScreen(link: link, row: item) } label: { FactoryRow(row: item) }
                          }
                        }
                      }
                    }
                  }
                  Button("Refresh") { link.refresh() }
                }.navigationTitle("Factories")
              } label: {
                HStack {
                  Label("Factories", systemImage: "building.2")
                  Spacer()
                  if activeRuns > 0 {
                    Text("\(activeRuns)")
                      .font(.caption2.weight(.semibold))
                      .padding(.horizontal, 6).padding(.vertical, 2)
                      .background(Color.purple.opacity(0.25), in: Capsule())
                      .foregroundStyle(.purple)
                  }
                }
              }
            }
          }
          if link.rows.isEmpty && link.factories.isEmpty && link.projects.isEmpty {
            Text(link.hint).font(.footnote)
          } else if !link.rows.isEmpty {
            Section("Sessions") {
              ForEach(link.rows, id: \.self) { row in
                NavigationLink {
                  ReplyScreen(link: link, row: row)
                } label: {
                  VStack(alignment: .leading, spacing: 2) {
                    Text(row["name"] ?? "").font(.caption2.weight(.semibold)).foregroundStyle(.purple)
                    if let progress = row["progress"], !progress.isEmpty {
                      Text(progress).font(.caption2).foregroundStyle(.secondary)
                    }
                    Text(row["title"] ?? "").font(.footnote).lineLimit(2)
                    HStack(spacing: 4) {
                      Circle()
                        .fill(statusColor(row["status"] ?? ""))
                        .frame(width: 6, height: 6)
                      Text((row["status"] ?? "").replacingOccurrences(of: "_", with: " ").capitalized)
                      if let harness = row["harness"], !harness.isEmpty {
                        Text("· \(harness)")
                      }
                    }.font(.caption2).foregroundStyle(.secondary)
                  }
                }
              }
            }
          }
          if !link.rows.isEmpty {
            NavigationLink { SessionSearch(link: link) } label: {
              Label("Search on iPhone", systemImage: "magnifyingglass")
            }
          }
          Section {
            if !link.issue.isEmpty { Text(link.issue).font(.footnote).foregroundStyle(.orange) }
            Button("Refresh") { link.refresh() }
            if link.date != .distantPast {
              Text("Synced \(link.date, style: .relative) ago")
                .font(.caption2).foregroundStyle(.secondary)
                .listRowBackground(Color.clear)
            }
          }
        }.navigationTitle("SuperQode")
      }
      .task(id: phase) {
        guard phase == .active else { return }
        await link.connect()
      }
    }
  }
}

private struct SessionSearch: View {
  @ObservedObject var link: PhoneLink
  @State private var query = ""
  @State private var results = [[String: String]]()
  @State private var hint = ""
  @State private var searching = false

  var body: some View {
    List {
      TextField("Project or title", text: $query).onSubmit { search() }
      Button("Search recent sessions") { search() }.disabled(searching || query.isEmpty)
      if searching { ProgressView() }
      if !hint.isEmpty { Text(hint).font(.footnote) }
      ForEach(results, id: \.self) { row in
        NavigationLink { ReplyScreen(link: link, row: row) } label: {
          VStack(alignment: .leading) {
            Text(row["name"] ?? "").font(.caption2).foregroundStyle(.purple)
            Text(row["title"] ?? "Session").lineLimit(2)
          }
        }
      }
    }
    .navigationTitle("Sessions")
    .onChange(of: link.rows) { _, _ in results = [] }
  }

  private func search() {
    let value = query.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !searching, !value.isEmpty else { return }
    searching = true
    results = []
    hint = ""
    link.send(["action": "search", "query": value]) { response in
      searching = false
      guard !link.rows.isEmpty else { return }
      results = response["matches"] as? [[String: String]] ?? []
      hint = response["error"] as? String ?? (results.isEmpty ? "No recent matches. Try Explore on iPhone." : "")
    }
  }
}

private func statusColor(_ status: String) -> Color {
  switch status.lowercased() {
  case "running", "working", "in_progress": return .purple
  case "completed", "done", "passed": return .green
  case "needs_approval", "needs_review": return .orange
  case "failed", "error": return .red
  default: return .secondary
  }
}

/// Glanceable agent status. Memory bodies never reach the Watch; management
/// and conversations stay on iPhone per the SpecMem design rules.
private struct SuperagentWatchDetail: View {
  let agent: [String: String]
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 8) {
        Text(agent["name"] ?? "Superagent").font(.headline)
        Text(agent["project"] ?? "").font(.caption2).foregroundStyle(.secondary)
        Label(agent["memories"] ?? "", systemImage: "brain")
          .font(.caption2).foregroundStyle(LinearGradient(colors: [.purple, .pink],
            startPoint: .leading, endPoint: .trailing))
        Text("Open Superagents on iPhone to start a session, edit memory, or manage this agent.")
          .font(.caption2).foregroundStyle(.secondary)
      }
      .frame(maxWidth: .infinity, alignment: .leading)
    }
    .navigationTitle("Superagent")
  }
}

private struct FactoryRow: View {
  let row: [String: String]
  var body: some View {
    VStack(alignment: .leading, spacing: 3) {
      Text(row["name"] ?? "").font(.caption2.weight(.semibold)).foregroundStyle(.purple)
      Text(row["title"] ?? "").font(.footnote).lineLimit(3)
      HStack(spacing: 4) {
        Circle()
          .fill(statusColor(row["status"] ?? ""))
          .frame(width: 6, height: 6)
        Text(row["status"] ?? "")
      }.font(.caption2).foregroundStyle(.secondary)
    }
  }
}

private struct FactoryWatchDetailScreen: View {
  @ObservedObject var link: PhoneLink
  let row: [String: String]
  @State private var stages: [[String: String]] = []
  @State private var liveStatus = ""
  @State private var loading = false

  private func loadStages() {
    guard let id = row["id"], !id.isEmpty, let project = row["project"], !project.isEmpty else { return }
    loading = true
    link.send(["action": "read_factory", "id": id, "project": project, "status": row["status"] ?? ""]) { reply in
      loading = false
      if let rows = reply["stages"] as? [[String: String]] {
        stages = rows
      }
      if let st = reply["status"] as? String, !st.isEmpty {
        if liveStatus == "running" && (st == "completed" || st == "succeeded") {
          WKInterfaceDevice.current().play(.success)
        } else if st == "needs_review" {
          WKInterfaceDevice.current().play(.notification)
        }
        liveStatus = st
      }
    }
  }

  var body: some View {
    List {
      Section {
        VStack(alignment: .leading, spacing: 4) {
          Text(row["title"] ?? "Factory run").font(.headline)
          HStack(spacing: 5) {
            Circle()
              .fill(statusColor(liveStatus.isEmpty ? (row["status"] ?? "") : liveStatus))
              .frame(width: 6, height: 6)
            Text((liveStatus.isEmpty ? (row["status"] ?? "") : liveStatus).replacingOccurrences(of: "_", with: " ").capitalized)
              .font(.caption2).foregroundStyle(.secondary)
            Spacer()
            if loading { ProgressView().controlSize(.mini) }
          }
        }
      }
      if !stages.isEmpty {
        Section("Stages") {
          ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
            HStack(alignment: .top, spacing: 6) {
              Text(stage["glyph"] ?? "○").font(.footnote)
              VStack(alignment: .leading, spacing: 2) {
                Text(stage["title"] ?? "Stage").font(.footnote.weight(.medium))
                Text(stage["status"] ?? "").font(.caption2).foregroundStyle(.secondary)
              }
            }
          }
        }
      } else if !loading {
        Section {
          Text("Tap Refresh to load stage status from Mac.")
            .font(.caption2).foregroundStyle(.secondary)
        }
      }
      Section {
        Button("Refresh stages") { loadStages() }.tint(.purple)
      }
    }
    .navigationTitle(row["name"] ?? "Factory")
    .task { loadStages() }
  }
}

private struct ReplyScreen: View {
  @ObservedObject var link: PhoneLink
  let row: [String: String]
  @State private var text = ""
  @State private var sending = false
  @State private var result = ""
  @State private var saved = false
  @State private var confirming = false
  @State private var key = UUID().uuidString
  @State private var latestReply = ""
  @State private var liveStatus = ""
  @State private var filesNote = ""
  @State private var loadingReply = false
  @State private var approvalRequest = ""
  @State private var approvalTitle = ""
  @State private var approvalPreview = ""
  @State private var canApprove = false
  @State private var deciding = false
  @State private var confirmDecision: Bool?
  @FocusState private var typing: Bool
  private var trial: Bool { row["kind"] == "trial" }
  private var isNewSession: Bool { row["kind"] == "new" }
  private var invalid: Bool {
    sending || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || text.count > 2000
  }

  private func transfer(_ action: String) {
    sending = true
    link.send(["action": action, "text": text, "project": row["project"] ?? "", "id": row["id"] ?? "", "key": key]) { reply in
      sending = false
      if reply["started"] as? Bool == true {
        saved = true
        result = "Running on Mac"
        WKInterfaceDevice.current().play(.success)
      } else if reply["prepared"] as? Bool == true {
        saved = true
        result = "Prepared. Check Factory Studio on Mac."
        WKInterfaceDevice.current().play(.success)
      } else if reply["saved"] as? Bool == true {
        saved = true
        result = "Open Drafts on iPhone to review and send."
        WKInterfaceDevice.current().play(.success)
      } else {
        result = reply["error"] as? String ?? "Check Activity on iPhone."
        WKInterfaceDevice.current().play(.failure)
      }
    }
  }
  @State private var liveProgress = ""
  private func loadLatestReply() {
    guard !trial, !isNewSession, let id = row["id"], !id.isEmpty else { return }
    loadingReply = true
    link.send(["action": "read", "id": id, "project": row["project"] ?? "", "status": row["status"] ?? ""]) { reply in
      loadingReply = false
      let text = (reply["reply"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
      if !text.isEmpty { latestReply = text }
      let st = reply["status"] as? String ?? ""
      if !st.isEmpty {
        if liveStatus == "running" && st == "completed" {
          WKInterfaceDevice.current().play(.success)
        }
        liveStatus = st
      }
      if let value = reply["progress"] as? String { liveProgress = value }
      filesNote = reply["files"] as? String ?? ""
      if st == "needs_approval" { loadApproval() }
      else if !st.isEmpty { approvalRequest = "" }
    }
  }

  /// Fetch the exact pending request so a Watch decision always names the
  /// action the Mac is waiting on (stale requests are rejected by the Mac).
  private func loadApproval() {
    guard !trial, !isNewSession, let id = row["id"], !id.isEmpty, !deciding else { return }
    link.send(["action": "approval", "id": id]) { reply in
      let request = reply["request"] as? String ?? ""
      if request != approvalRequest || (reply["preview"] as? String ?? "") != approvalPreview {
        confirmDecision = nil
      }
      approvalRequest = request
      approvalTitle = reply["title"] as? String ?? ""
      approvalPreview = reply["preview"] as? String ?? ""
      canApprove = reply["canApprove"] as? String == "yes"
      if let st = reply["status"] as? String, !st.isEmpty { liveStatus = st }
    }
  }

  private func decide(_ allow: Bool) {
    guard canApprove, !approvalRequest.isEmpty, !deciding else { return }
    deciding = true
    link.send(["action": "approve", "id": row["id"] ?? "", "request": approvalRequest, "preview": approvalPreview,
               "allow": allow ? "yes" : "no"]) { reply in
      deciding = false
      if reply["decided"] as? Bool == true {
        approvalRequest = ""
        result = allow ? "Approved on Mac" : "Denied on Mac"
        WKInterfaceDevice.current().play(allow ? .success : .failure)
        loadLatestReply()
      } else {
        result = reply["error"] as? String ?? "Check Activity on iPhone."
        WKInterfaceDevice.current().play(.failure)
        loadApproval()
      }
    }
  }

  private var sendAction: String { trial ? "trial" : isNewSession ? "new" : "send" }
  private var sendTitle: String { trial ? "Start trial" : isNewSession ? "Start" : "Send" }
  private var sendConfirmation: String {
    let name = row["name"] ?? ""
    let title = row["title"] ?? ""
    return "\(name) · \(title)\n\(text)"
  }

  private var speakTitle: String {
    trial ? "Speak a goal" : isNewSession ? "Speak a prompt" : "Speak a reply"
  }

  /// The system input sheet's Send action, and the button under the field, share this path.
  private func submitText() {
    guard !invalid else { return }
    if row["send"] == "yes" {
      typing = false
      confirming = true
    } else if !trial && !isNewSession {
      transfer("draft")
    }
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 8) {
        Text(row["title"] ?? "").font(.headline)
        if !trial && !isNewSession {
          statusRow
          let progress = liveProgress.isEmpty ? row["progress"] ?? "" : liveProgress
          if !progress.isEmpty {
            Text(progress).font(.caption2)
            if (liveStatus.isEmpty ? row["status"] : liveStatus) == "interrupted" {
              Text("Review on Mac.").font(.caption)
            }
          }
        }
        if !result.isEmpty { Text(result).font(.footnote) }
        if (liveStatus.isEmpty ? row["status"] : liveStatus) == "needs_approval" {
          approvalCard
        }
        if !saved { composeBox }
        if !trial && !isNewSession { latestResponse }
      }
    }
    .confirmationDialog(sendTitle + "?", isPresented: $confirming, titleVisibility: .visible) {
      Button(sendTitle) { if !invalid && !sending { transfer(sendAction) } }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text(sendConfirmation)
    }
    .confirmationDialog(
      confirmDecision == true ? "Approve this action on your Mac?" : "Deny this action?",
      isPresented: Binding(get: { confirmDecision != nil }, set: { if !$0 { confirmDecision = nil } }),
      titleVisibility: .visible
    ) {
      if confirmDecision == true {
        Button("Approve once") { decide(true) }
      } else {
        Button("Deny", role: .destructive) { decide(false) }
      }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text(approvalTitle.isEmpty ? "Pending action" : approvalTitle)
    }
    .task { loadLatestReply() }
    .onChange(of: text) { _, _ in key = UUID().uuidString }
    .navigationTitle(row["name"] ?? "Session")
  }

  /// Needs-you card: the exact pending action, with Approve/Deny only when the
  /// iPhone opted into Watch actions and the Mac granted approval permission.
  private var approvalCard: some View {
    VStack(alignment: .leading, spacing: 6) {
      Label(approvalTitle.isEmpty ? "Waiting for approval" : approvalTitle, systemImage: "hand.raised.fill")
        .font(.caption.weight(.semibold)).foregroundStyle(.orange)
      if !approvalPreview.isEmpty {
        Text(approvalPreview).font(.callout.monospaced()).fixedSize(horizontal: false, vertical: true)
          .foregroundStyle(.secondary)
      }
      if deciding {
        ProgressView("Sending decision…").font(.caption2)
      } else if canApprove && !approvalRequest.isEmpty {
        Button { confirmDecision = true } label: {
          Label("Approve", systemImage: "checkmark.circle.fill").frame(maxWidth: .infinity)
        }.buttonStyle(.borderedProminent).tint(.green)
        Button { confirmDecision = false } label: {
          Label("Deny", systemImage: "xmark.circle").frame(maxWidth: .infinity)
        }.buttonStyle(.bordered).tint(.red)
        Text("Review the full diff on iPhone or Mac.").font(.caption2).foregroundStyle(.secondary)
      } else {
        Text("Review this action on iPhone or Mac.").font(.caption2).foregroundStyle(.secondary)
        Button { loadApproval() } label: {
          Label("Refresh", systemImage: "arrow.clockwise").font(.caption2)
        }.buttonStyle(.plain).foregroundStyle(.purple)
      }
    }
    .padding(8)
    .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
  }

  private var statusRow: some View {
    HStack(spacing: 5) {
      Circle()
        .fill(statusColor(liveStatus.isEmpty ? (row["status"] ?? "") : liveStatus))
        .frame(width: 6, height: 6)
      Text((liveStatus.isEmpty ? (row["status"] ?? "") : liveStatus).replacingOccurrences(of: "_", with: " ").capitalized)
        .font(.caption2).foregroundStyle(.secondary)
      Spacer()
      if loadingReply {
        ProgressView().controlSize(.mini)
      } else {
        Button { loadLatestReply() } label: {
          Image(systemName: "arrow.clockwise").font(.caption2)
        }
        .buttonStyle(.plain)
        .foregroundStyle(.purple)
      }
    }
  }

  /// Speak opens the system sheet. Its Send key opens confirmation for actions on the Mac. The button under the field is the same action if that key only closes the sheet.
  private var composeBox: some View {
    VStack(alignment: .leading, spacing: 8) {
      Button { typing = true } label: {
        Label(speakTitle, systemImage: "mic.fill")
          .frame(maxWidth: .infinity)
      }
      .buttonStyle(.borderedProminent)
      .tint(.purple)
      .disabled(sending)
      TextField(
        trial ? "Speak or type a goal" : isNewSession ? "Speak or type a prompt" : "Speak or type a reply",
        text: $text
      )
      .focused($typing)
      .submitLabel(.send)
      .onSubmit { submitText() }
      .disabled(sending)
      if sending {
        ProgressView(trial || isNewSession ? "Starting…" : "Sending…").font(.caption2)
      }
      if text.count > 2000 {
        Text("Shorten to 2,000 characters.").font(.caption2).foregroundStyle(.orange)
      }
      if row["send"] == "yes" {
        Button(sendTitle) { submitText() }
          .buttonStyle(.borderedProminent)
          .tint(.purple)
          .disabled(invalid)
      }
      if !trial && !isNewSession {
        Button("Save draft") { transfer("draft") }
          .buttonStyle(.bordered)
          .disabled(invalid || sending)
      }
    }
  }

  @ViewBuilder private var latestResponse: some View {
    if !latestReply.isEmpty {
      VStack(alignment: .leading, spacing: 4) {
        Text("LATEST RESPONSE")
          .font(.system(size: 9, weight: .semibold))
          .foregroundStyle(.purple)
        Text(latestReply)
          .font(.footnote)
          .fixedSize(horizontal: false, vertical: true)
        if !filesNote.isEmpty {
          Text("\(filesNote) · View diff on iPhone")
            .font(.caption2)
            .foregroundStyle(.secondary)
        }
      }
      .padding(8)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(Color.purple.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
    } else if !loadingReply && (liveStatus == "completed" || row["status"] == "completed") {
      Text("Tap ↻ to load the latest response.")
        .font(.caption2).foregroundStyle(.secondary)
    }
  }
}

@MainActor private final class PhoneLink: NSObject, ObservableObject, WCSessionDelegate {
  @Published var hint = "Open SuperQode on iPhone to sync sessions."
  @Published var factories = [[String: String]]()
  @Published var projects = [[String: String]]()
  @Published var superagents = [[String: String]]()
  @Published var quorum = [[String: String]]()
  @Published var rows = [[String: String]]()
  @Published var date = Date.distantPast
  @Published var issue = ""
  private var refreshing = false
  override init() {
    super.init()
    WCSession.default.delegate = self
  }
  // A newly paired watch may launch before the connectivity daemon is ready.
  // Retry activation only. A draft or command always requires a user action.
  func connect() async {
    for delay in [2, 4, 8, 16] {
      guard WCSession.default.activationState != .activated else { break }
      WCSession.default.activate()
      do { try await Task.sleep(for: .seconds(delay)) } catch { return }
      if WCSession.default.activationState == .activated { return }
    }
    refresh()
  }
  func apply(_ data: [String: Any]) {
    if let rows = data["rows"] as? [[String: String]], let date = data["date"] as? Date {
      hint = data["hint"] as? String ?? "Open SuperQode on iPhone to sync sessions."
      factories = data["factories"] as? [[String: String]] ?? []
      projects = data["projects"] as? [[String: String]] ?? []
      superagents = data["superagents"] as? [[String: String]] ?? []
      quorum = data["quorum"] as? [[String: String]] ?? []
      self.rows = rows
      self.date = date
      issue = ""
      publishGlance()
    } else if let error = data["error"] as? String { issue = error }
  }
  /// Share only counts with the watch-face complication. Titles, diffs and
  /// memory bodies stay inside the app; the face shows when the sync happened.
  private func publishGlance() {
    let needsYou = rows.filter { $0["status"] == "needs_approval" }.count + quorum.filter { ["HOLD", "REJECT", "PAUSED", "RECONCILE", "FAILED", "INTERRUPTED"].contains($0["verdict"] ?? "") }.count
    let running = rows.filter { ["running", "queued", "in_progress"].contains($0["status"] ?? "") }.count
    WatchGlance.publish(needsYou: needsYou, running: running, synced: date)
  }
  func send(_ request: [String: String], completion: @escaping @MainActor ([String: Any]) -> Void) {
    guard WCSession.default.activationState == .activated, WCSession.default.isReachable else {
      completion(["error": "Open SuperQode on your nearby iPhone."]); return
    }
    WCSession.default.sendMessage(request, replyHandler: { result in
      Task { @MainActor in completion(result) }
    }, errorHandler: { _ in
      Task { @MainActor in completion(["error": "iPhone did not respond. Check your phone."]) }
    })
  }
  func refresh() {
    guard !refreshing else { return }
    guard WCSession.default.activationState == .activated else {
      issue = "Connecting to iPhone…"
      WCSession.default.activate()
      return
    }
    refreshing = true
    send(["action": "refresh"]) { result in
      self.refreshing = false
      self.apply(result)
    }
  }
  nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
    Task { @MainActor in
      guard state == .activated else {
        self.issue = "Open SuperQode on iPhone, then tap Refresh."
        return
      }
      self.apply(session.receivedApplicationContext)
      self.refresh()
    }
  }
  nonisolated func sessionReachabilityDidChange(_ session: WCSession) {
    Task { @MainActor in
      if session.activationState == .activated && session.isReachable { self.refresh() }
    }
  }
  nonisolated func session(_ session: WCSession, didReceiveApplicationContext data: [String: Any]) {
    Task { @MainActor in self.apply(data) }
  }
}
