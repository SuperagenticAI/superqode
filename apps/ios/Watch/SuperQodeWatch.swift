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
          if !link.projects.isEmpty {
            Section {
              if link.projects.count == 1, let first = link.projects.first {
                NavigationLink {
                  ReplyScreen(link: link, row: first)
                } label: {
                  Label("New session", systemImage: "mic.fill")
                    .foregroundStyle(.purple)
                    .font(.headline)
                }
              } else {
                NavigationLink {
                  List {
                    Section("Choose project") {
                      ForEach(link.projects, id: \.self) { proj in
                        NavigationLink {
                          ReplyScreen(link: link, row: proj)
                        } label: {
                          Label(proj["name"] ?? "Project", systemImage: "folder")
                        }
                      }
                    }
                  }.navigationTitle("New session")
                } label: {
                  Label("New session", systemImage: "mic.fill")
                    .foregroundStyle(.purple)
                    .font(.headline)
                }
              }
            }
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
                          } else { FactoryRow(row: item) }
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

private struct ReplyScreen: View {
  @ObservedObject var link: PhoneLink
  let row: [String: String]
  @State private var text = ""
  @State private var sending = false
  @State private var result = ""
  @State private var saved = false
  @State private var confirming = false
  @State private var key = UUID().uuidString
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
  var body: some View {
    ScrollView {
      VStack(alignment: .leading) {
        Text(row["title"] ?? "").font(.headline)
        if !result.isEmpty { Text(result).font(.footnote) }
        if row["status"] == "needs_approval" {
          Label("Review this action on iPhone or Mac.", systemImage: "hand.raised").font(.footnote)
        }
        if !saved {
          Label(
            trial ? "Dictate factory goal" : isNewSession ? "Dictate coding prompt" : "Dictate reply",
            systemImage: "mic.fill"
          )
            .font(.caption2.weight(.semibold))
            .foregroundStyle(.purple)
          TextField(
            trial ? "Speak or type goal…" : isNewSession ? "What should Mac build?" : "Speak or type reply…",
            text: $text
          ).disabled(sending)
          if sending {
            ProgressView(trial || isNewSession ? "Starting…" : "Sending…").font(.caption2)
          }
          if !text.isEmpty && !sending { Text(text).font(.footnote) }
          if row["send"] == "yes" {
            Button(trial ? "Start trial on Mac" : isNewSession ? "Start on Mac" : "Send to Mac") { confirming = true }
              .tint(.purple)
              .disabled(invalid)
              .confirmationDialog(
                trial ? "Run trial on Mac? Model charges may apply." : isNewSession ? "Start this coding session on your Mac?" : "Run this reply on your Mac?",
                isPresented: $confirming,
                titleVisibility: .visible
              ) {
                Button("Run on Mac") { transfer(trial ? "trial" : isNewSession ? "new" : "send") }
              } message: { Text(text) }
          }
          if !trial && !isNewSession { Button("Save on iPhone") { transfer("draft") }.disabled(invalid) }
        }
      }
    }.onChange(of: text) { _, _ in key = UUID().uuidString }.navigationTitle(row["name"] ?? "Session")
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
