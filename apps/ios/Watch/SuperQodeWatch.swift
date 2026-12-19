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

private func statusColor(_ status: String) -> Color {
  switch status.lowercased() {
  case "running", "working", "in_progress": return .purple
  case "completed", "done", "passed": return .green
  case "needs_approval", "needs_review": return .orange
  case "failed", "error": return .red
  default: return .secondary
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
    }
  }

  private var sendAction: String { trial ? "trial" : isNewSession ? "new" : "send" }
  private var sendTitle: String { trial ? "Start trial" : isNewSession ? "Start" : "Send" }
  private var speakTitle: String {
    trial ? "Speak a goal" : isNewSession ? "Speak a prompt" : "Speak a reply"
  }

  /// The system input sheet's Send action, and the button under the field, share this path.
  private func submitText() {
    guard !invalid else { return }
    if row["send"] == "yes" {
      transfer(sendAction)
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
          Label("Review this action on iPhone or Mac.", systemImage: "hand.raised").font(.footnote)
        }
        if !saved { composeBox }
        if !trial && !isNewSession { latestResponse }
      }
    }
    .task { loadLatestReply() }
    .onChange(of: text) { _, _ in key = UUID().uuidString }
    .navigationTitle(row["name"] ?? "Session")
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

  /// Speak opens the system sheet. Its Send key submits. The button under the field is the same action if that key only closes the sheet.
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
      self.rows = rows
      self.date = date
      issue = ""
    } else if let error = data["error"] as? String { issue = error }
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
