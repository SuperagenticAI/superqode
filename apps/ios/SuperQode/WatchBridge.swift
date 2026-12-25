import AppIntents
import SwiftUI
import UserNotifications
import WatchConnectivity

/// Only the paired phone talks to the Mac. Credentials remain on the phone.
@MainActor final class WatchBridge: NSObject, WCSessionDelegate {
  static let shared = WatchBridge()
  func intentStore() async -> CompanionStore? {
    let current = store ?? CompanionStore.live
    guard !current.isPreview else { return nil }
    if !current.paired { await current.restore() }
    return current
  }

  static func latestAnswer(api: any CompanionTransport, id: String) async throws -> ([String: JSONValue], String) {
    var cursor = 0.0
    var events: [RemoteRecord] = []
    for _ in 0..<16 {
      try Task.checkCancellation()
      let page = try await api.rpc("jobs.get", ["id": .string(id), "after": .number(cursor)]).object
      events += page.records("events")
      if !page.flag("has_more_events") { return (page, RemoteRecord.assembledAnswer(events)) }
      let next = page.number("next_sequence")
      guard next > cursor else { break }
      cursor = next
    }
    throw CompanionError("Open this long reply on iPhone.")
  }

  weak var store: CompanionStore?
  private var last: [[String: String]]?
  private var lastSent = Date.distantPast

  func start(_ store: CompanionStore) {
    self.store = store
    guard WCSession.isSupported() else { return }
    WCSession.default.delegate = self
    WCSession.default.activate()
  }

  func publish(force: Bool = false) {
    guard WCSession.isSupported(), let store else { return }
    let session = WCSession.default
    guard session.activationState == .activated, session.isPaired, session.isWatchAppInstalled else { return }
    let rows = store.watchRows + store.watchFactoryRows + store.watchProjectRows
      + store.watchSuperagentRows + store.watchQuorumRows
    guard force || last != rows || Date().timeIntervalSince(lastSent) > 60 else { return }
    do {
      try session.updateApplicationContext(store.watchSnapshot)
      last = rows
      lastSent = Date()
    } catch { last = nil }
  }

  nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
    Task { @MainActor in self.publish(force: true) }
  }
  nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
    Task { @MainActor in self.publish(force: true) }
  }
  nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}
  nonisolated func sessionDidDeactivate(_ session: WCSession) { session.activate() }

  nonisolated func session(_ session: WCSession, didReceiveMessage message: [String: Any],
    replyHandler: @escaping ([String: Any]) -> Void) {
    let input = message as? [String: String] ?? [:]
    Task { @MainActor in
      guard let store = self.store else {
        replyHandler(["error": "Open SuperQode on your iPhone once to initialize."]); return
      }
      if !store.paired && !store.isPreview {
        await store.restore()
      }
      if input["action"] == "refresh" {
        guard store.watchEnabled, !store.isPreview else { replyHandler(store.watchSnapshot); return }
        if !store.reachable { await store.refresh() }
        await store.refreshActivity()
        await store.refreshWatchReviews()
        if store.watchFactories { await store.refreshFactories() }
        self.publish(force: true)
        replyHandler(store.watchSnapshot)
        return
      }
      if input["action"] == "stopWork" {
        guard store.watchEnabled, let project=input["projectID"],let run=input["id"],
              let row=store.workReviews[project]?.first(where:{$0.id == run && $0.text("status") == "running"}),
              input["revision"] == String(Int(row.raw.number("revision"))) else {
          replyHandler(["error":"Refresh this run on your iPhone."]);return
        }
        let stopped=await store.workAction(project,row,stop:true)
        replyHandler(stopped ? store.watchSnapshot : ["error":"Check the run on your iPhone."])
        return
      }
      if input["action"] == "search" {
        guard store.watchEnabled, store.paired, !store.isPreview else {
          replyHandler(["error": "Check Watch sharing on iPhone."]); return
        }
        await store.refreshActivity()
        replyHandler(["matches": store.watchMatches(String((input["query"] ?? "").prefix(100)))])
        return
      }
      if input["action"] == "read" {
        guard store.watchEnabled, !store.isPreview,
          let id = input["id"], !id.isEmpty,
          let api = store.api else {
          replyHandler(["reply": "", "status": input["status"] ?? ""]); return
        }
        do {
          if !store.reachable && store.paired { await store.refresh() }
          let (job, rawAnswer) = try await WatchBridge.latestAnswer(api: api, id: id)
          guard store.watchEnabled, store.paired, !store.isPreview else {
            replyHandler(["reply": ""]); return
          }
          let status = job.text("status")
          let cleaned = WatchBridge.compactForWatch(rawAnswer)
          let filesCount = job.object("changes").records("files").count
          replyHandler([
            "reply": cleaned,
            "progress": RemoteRecord(raw: job).mcpProgress,
            "status": status,
            "files": filesCount > 0 ? "\(filesCount) file\(filesCount == 1 ? "" : "s") changed" : "",
          ])
        } catch {
          replyHandler(["reply": "Open this reply on iPhone.", "status": input["status"] ?? ""])
        }
        return
      }
      if input["action"] == "read_factory" {
        guard store.watchEnabled, !store.isPreview,
          let project = input["project"], !project.isEmpty,
          let runID = input["id"], !runID.isEmpty,
          let api = store.api else {
          replyHandler(["stages": [], "status": input["status"] ?? ""]); return
        }
        do {
          if !store.reachable && store.paired { await store.refresh() }
          let detail = try await api.rpc("factory.run.inspect", [
            "project": .string(project),
            "run": .string(runID),
          ]).object
          let order = detail.object("work_order")
          let status = order.text("status", input["status"] ?? "")
          let stages: [[String: String]] = order.records("tasks").prefix(12).map { task in
            let st = task.text("status")
            let meta = task.raw.object("metadata")
            let isGate = meta.flag("human_gate") && meta.object("gate_approval").isEmpty
            let glyph = isGate ? "✋" : (st == "succeeded" || st == "completed") ? "✅" : st == "running" ? "⚡️" : (st == "failed" || st == "error") ? "⚠️" : "○"
            return [
              "title": String(task.text("title", task.text("task_id")).prefix(50)),
              "status": isGate ? "Gate (Review on iPhone)" : st.replacingOccurrences(of: "_", with: " ").capitalized,
              "glyph": glyph,
            ]
          }
          replyHandler(["stages": stages, "status": status])
        } catch {
          replyHandler(["stages": [], "status": input["status"] ?? ""])
        }
        return
      }
      if input["action"] == "approval" {
        guard store.watchEnabled, !store.isPreview,
          let id = input["id"], !id.isEmpty,
          let api = store.api else {
          replyHandler(["request": ""]); return
        }
        do {
          if !store.reachable && store.paired { await store.refresh() }
          let job = try await api.rpc("jobs.get", ["id": .string(id), "after": .number(0)]).object
          let requestID = job.text("pending_request_id")
          let pending = job.object("pending_approval")
          guard store.watchEnabled, store.paired, !requestID.isEmpty,
            pending.text("request_id") == requestID else {
            replyHandler(["request": "", "status": job.text("status")]); return
          }
          let tool = pending.object("tool")
          let preview = tool.text("preview")
          replyHandler([
            "request": requestID,
            "title": String(tool.text("title", tool.text("tool", tool.text("name", "Permission request"))).prefix(200)),
            "preview": String(preview.prefix(400)),
            "status": job.text("status"),
            "canApprove": store.canApproveFromWatch(id) && WatchBridge.completeApproval(preview) ? "yes" : "no",
          ])
        } catch {
          replyHandler(["request": ""])
        }
        return
      }
      if input["action"] == "approve" {
        guard let id = input["id"], !id.isEmpty,
          let requestID = input["request"], !requestID.isEmpty,
          let allow = input["allow"], allow == "yes" || allow == "no",
          store.canApproveFromWatch(id), let api = store.api else {
          replyHandler(["error": "Review this action on your iPhone."]); return
        }
        do {
          if !store.reachable && store.paired { await store.refresh() }
          // Revalidate the exact pending request on the Mac before deciding; a
          // changed or answered request must never accept a stale Watch tap.
          let job = try await api.rpc("jobs.get", ["id": .string(id), "after": .number(0)]).object
          let pending = job.object("pending_approval")
          let preview = pending.object("tool").text("preview")
          guard store.canApproveFromWatch(id), job.text("pending_request_id") == requestID,
            pending.text("request_id") == requestID, WatchBridge.completeApproval(preview),
            preview == input["preview"] else {
            replyHandler(["error": "This request changed. Refresh on iPhone."]); return
          }
          _ = try await api.rpc("jobs.approve", [
            "id": .string(id), "request_id": .string(requestID), "allow": .bool(allow == "yes"),
          ], key: "watch-\(allow == "yes" ? "approve" : "deny"):\(id):\(requestID)")
          replyHandler(["decided": true, "allow": allow])
          await store.refreshActivity()
          self.publish(force: true)
        } catch {
          replyHandler(["error": "Check Activity on iPhone before retrying."])
        }
        return
      }
      do {
        if !store.reachable && store.paired { await store.refresh() }
        if input["action"] == "trial" {
          let result = try await store.launchTrial(project: input["project"] ?? "", revision: input["id"] ?? "",
            goal: input["text"] ?? "", watch: true, key: input["key"] ?? "")
          replyHandler(["started": result.flag("started"), "prepared": !result.text("run").isEmpty])
          await store.refreshFactories()
          return
        }
        if input["action"] == "new" {
          guard let key = input["key"], UUID(uuidString: key) != nil,
            let text = input["text"]?.trimmingCharacters(in: .whitespacesAndNewlines),
            !text.isEmpty, text.count <= 2000,
            let project = input["project"], !project.isEmpty,
            store.canStartNewFromWatch(project: project),
            let api = store.api,
            let profile = store.profiles.first(where: { $0.text("project") == project }) else {
            throw CompanionError("Check shared projects on your iPhone.")
          }
          let result = try await api.rpc("tasks.start", [
            "profile": .string(profile.id),
            "prompt": .string(text),
            "interaction_mode": .string("code"),
          ], key: "watch-new-" + key)
          guard !result.object.text("id").isEmpty else { throw CompanionError("Check Sessions on iPhone.") }
          replyHandler(["started": true])
          await store.refreshActivity()
          self.publish(force: true)
          return
        }
        var draft = try store.watchDraft(input)
        if input["action"] == "send" {
          guard let key = input["key"], UUID(uuidString: key) != nil, let api = store.api,
            let parent = draft.parent, store.canSendFromWatch(parent) else {
            throw CompanionError("Review this reply on your iPhone.")
          }
          var params: [String: JSONValue] = [
            "parent_id": .string(parent), "watch_reply": .bool(true),
            "prompt": .string(draft.prompt), "interaction_mode": .string("code"),
          ]
          if !store.features.flag("session_replies") {
            guard let profile = store.profiles.first(where: { $0.text("project") == draft.project }) else {
              throw CompanionError("Review this reply on your iPhone.")
            }
            params["profile"] = .string(profile.id)
          }
          let result = try await api.rpc("tasks.start", params, key: "watch-" + key)
          guard !result.object.text("id").isEmpty else { throw CompanionError("Check Activity on iPhone.") }
          replyHandler(["started": true])
          await store.refreshActivity()
          self.publish(force: true)
          return
        }
        guard let api = store.api, let id = draft.parent else { throw CompanionError("Reconnect on iPhone.") }
        let job = try await api.rpc("jobs.get", ["id": .string(id), "after": .number(0)]).object
        guard store.watchEnabled, store.reachable, store.address == draft.origin, job.text("project") == draft.project,
          job.text("id") == id, !job.flag("archived") else { throw CompanionError("Check the session on iPhone.") }
        draft.mode = job.object("request").text("interaction_mode", "code")
        try await store.drafts.save(draft)
        store.watchDraftID = draft.id
        replyHandler(["saved": true])
      } catch {
        replyHandler(["error": input["action"] == "trial" ? "Check Factories on iPhone before retrying." : input["action"] == "send" ? "Check Activity on iPhone before retrying." : "Check this session and Drafts on iPhone."])
      }
    }
  }

  /// Strip fenced code blocks and compress whitespace so responses read cleanly on Apple Watch.
  nonisolated static func completeApproval(_ value: String) -> Bool {
    let text = value.trimmingCharacters(in: .whitespacesAndNewlines)
    return !text.isEmpty && value.count <= 400 && !text.hasSuffix("…")
      && !text.hasSuffix("...") && !text.localizedCaseInsensitiveContains("truncated")
  }

  nonisolated static func compactForWatch(_ text: String, maxLength: Int = 900) -> String {
    guard !text.isEmpty else { return "" }
    let noCode = text.replacingOccurrences(
      of: "```[\\s\\S]*?```",
      with: "[code block · view on iPhone]",
      options: .regularExpression
    )
    let collapsed = noCode
      .components(separatedBy: .newlines)
      .map { $0.trimmingCharacters(in: .whitespaces) }
      .filter { !$0.isEmpty }
      .joined(separator: "\n")
    if collapsed.count <= maxLength { return collapsed }
    return String(collapsed.prefix(maxLength - 1)) + "…"
  }
}

/// 100% local on-device notifications (zero cloud push relay).
/// When the iPhone is locked, iOS automatically mirrors these alerts to Apple Watch with haptics.
@MainActor final class CompanionNotifications {
  static let shared = CompanionNotifications()
  private var requested = false
  private var seededJobs = false
  private var seededFactories = false
  private var lastJobStatus: [String: String] = [:]
  private var lastFactoryStatus: [String: String] = [:]

  func requestAuthorizationIfNeeded() {
    guard !requested else { return }
    requested = true
    UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { _, _ in }
  }

  func observe(jobs: [RemoteRecord], projectLabel: (String) -> String) {
    if !seededJobs {
      for job in jobs { lastJobStatus[job.id] = job.text("status") }
      seededJobs = true
      return
    }
    for job in jobs {
      let current = job.text("status")
      let previous = lastJobStatus[job.id] ?? ""
      lastJobStatus[job.id] = current
      guard current != previous else { continue }
      let project = projectLabel(job.sessionKey.project)
      let title = job.text("conversation_title", job.text("title", "Coding session"))
      if current == "needs_approval" {
        post(id: "job-approval-" + job.id, title: "✋ Approval needed · \(project)", body: title)
      } else if current == "completed" && ["running", "queued", "needs_approval"].contains(previous) {
        post(id: "job-done-" + job.id, title: "✅ Task finished · \(project)", body: title)
      } else if (current == "failed" || current == "error") && ["running", "queued"].contains(previous) {
        post(id: "job-fail-" + job.id, title: "⚠️ Task failed · \(project)", body: title)
      }
    }
  }

  func observe(factories: [FactoryPage], projectLabel: (String) -> String) {
    if !seededFactories {
      for page in factories {
        for run in page.runs { lastFactoryStatus[run.id] = run.text("status") }
      }
      seededFactories = true
      return
    }
    for page in factories {
      let project = projectLabel(page.id)
      for run in page.runs {
        let current = run.text("status")
        let previous = lastFactoryStatus[run.id] ?? ""
        lastFactoryStatus[run.id] = current
        guard current != previous else { continue }
        let goal = run.text("goal", "Factory trial")
        if run.needsFactoryReview && previous != "needs_review" {
          post(id: "factory-gate-" + run.id, title: "✋ Factory gate waiting · \(project)", body: goal)
        } else if (current == "completed" || current == "succeeded") && ["running", "queued", "reviewing", "checking", "merging"].contains(previous) {
          post(id: "factory-done-" + run.id, title: "🏭 Factory finished · \(project)", body: goal)
        }
      }
    }
  }

  private func post(id: String, title: String, body: String) {
    let content = UNMutableNotificationContent()
    content.title = title
    content.body = body
    content.sound = .default
    let request = UNNotificationRequest(identifier: id, content: content, trigger: nil)
    UNUserNotificationCenter.current().add(request)
  }
}

/// Siri, Shortcuts & iPhone Action Button support (also reachable from Siri on Apple Watch).
struct CheckSuperQodeStatusIntent: AppIntent {
  static let title: LocalizedStringResource = "Check SuperQode Status"
  static let description = IntentDescription("Check active coding sessions, pending approvals, and Software Factory trials running on your paired workstation.")
  static let openAppWhenRun = false

  @MainActor func perform() async throws -> some IntentResult & ProvidesDialog {
    guard let store = await WatchBridge.shared.intentStore() else {
      return .result(dialog: "Open SuperQode on your iPhone to connect to your Mac over Tailscale.")
    }
    if !store.paired {
      return .result(dialog: "SuperQode is not paired with a Mac yet. Open SuperQode on your iPhone to scan your Mac QR code.")
    }
    await store.refreshActivity()
    let active = store.jobs.filter { $0.active }.count
    let approvals = store.jobs.filter { $0.text("status") == "needs_approval" }.count
    let activeFactories = store.factories.flatMap(\.activeRuns).count
    var parts: [String] = []
    if approvals > 0 {
      parts.append("\(approvals) approval\(approvals == 1 ? "" : "s") waiting")
    }
    if active > 0 {
      parts.append("\(active) coding session\(active == 1 ? "" : "s") running")
    }
    if activeFactories > 0 {
      parts.append("\(activeFactories) Software Factory trial\(activeFactories == 1 ? "" : "s") active")
    }
    if parts.isEmpty {
      return .result(dialog: "All quiet on your Mac. No active SuperQode runs or pending approvals.")
    }
    return .result(dialog: IntentDialog(stringLiteral: "SuperQode on your Mac: " + parts.joined(separator: ", ") + "."))
  }
}

struct AskSuperQodeIntent: AppIntent {
  static let title: LocalizedStringResource = "Ask SuperQode"
  static let description = IntentDescription("Send a coding prompt to your paired workstation over private Tailscale.")
  static let openAppWhenRun = false

  @Parameter(title: "Prompt")
  var prompt: String

  @MainActor func perform() async throws -> some IntentResult & ProvidesDialog {
    let text = prompt.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !text.isEmpty, text.count <= 2000 else {
      return .result(dialog: "Tell me what you want SuperQode to build or fix on your Mac.")
    }
    guard let store = await WatchBridge.shared.intentStore(), store.paired, let api = store.api else {
      return .result(dialog: "Open SuperQode on your iPhone to connect to your Mac over Tailscale.")
    }
    if !store.reachable { await store.refresh() }
    guard store.canMutate, store.permissions.contains("tasks"),
      let profile = store.profiles.first else {
      return .result(dialog: "Share a project and allow coding tasks in SuperQode on your Mac first.")
    }
    let key = "siri-ask-" + UUID().uuidString
    do {
      let res = try await api.rpc("tasks.start", [
        "profile": .string(profile.id),
        "prompt": .string(text),
        "interaction_mode": .string("code"),
      ], key: key).object
      guard !res.text("id").isEmpty else {
        return .result(dialog: "Could not start the session. Check SuperQode on your iPhone.")
      }
      await store.refreshActivity()
      WatchBridge.shared.publish(force: true)
      let projectName = store.projectLabel(profile.text("project"))
      return .result(dialog: IntentDialog(stringLiteral: "Started on your Mac in \(projectName)."))
    } catch {
      return .result(dialog: IntentDialog(stringLiteral: "Could not reach your Mac: \(error.localizedDescription)"))
    }
  }
}

struct StartFactoryTrialIntent: AppIntent {
  static let title: LocalizedStringResource = "Start SuperQode Factory Trial"
  static let description = IntentDescription("Launch an authorized Software Factory trial on your paired workstation over private Tailscale.")
  static let openAppWhenRun = false

  @Parameter(title: "Goal")
  var goal: String

  @MainActor func perform() async throws -> some IntentResult & ProvidesDialog {
    let text = goal.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !text.isEmpty, text.count <= 2000 else {
      return .result(dialog: "Tell me the goal for your Software Factory trial.")
    }
    guard let store = await WatchBridge.shared.intentStore(), store.paired else {
      return .result(dialog: "Open SuperQode on your iPhone to connect to your Mac over Tailscale.")
    }
    if !store.reachable { await store.refresh() }
    await store.refreshFactories()
    guard let page = store.factories.first(where: { !$0.launch.isEmpty }) else {
      return .result(dialog: "No Factory trials are enabled yet. Enable them in Settings Remote on your Mac.")
    }
    do {
      let res = try await store.launchTrial(
        project: page.id,
        revision: page.launch.text("revision"),
        goal: text,
        watch: false,
        key: UUID().uuidString
      )
      let name = page.launch.text("name", "Software Factory")
      if res.flag("started") {
        await store.refreshFactories()
        return .result(dialog: IntentDialog(stringLiteral: "Started \(name) trial on your Mac."))
      }
      return .result(dialog: IntentDialog(stringLiteral: "Prepared \(name) trial. Review it in Factory Studio on your Mac."))
    } catch {
      return .result(dialog: IntentDialog(stringLiteral: "Could not start Factory trial: \(error.localizedDescription)"))
    }
  }
}

struct ReadLatestSuperQodeReplyIntent: AppIntent {
  static let title: LocalizedStringResource = "Read Latest SuperQode Reply"
  static let description = IntentDescription("Read the latest coding agent response from your paired workstation aloud.")
  static let openAppWhenRun = false

  @MainActor func perform() async throws -> some IntentResult & ProvidesDialog {
    guard let store = await WatchBridge.shared.intentStore(), store.paired, let api = store.api else {
      return .result(dialog: "Open SuperQode on your iPhone to connect to your Mac over Tailscale.")
    }
    if !store.reachable { await store.refresh() }
    await store.refreshActivity()
    guard let latest = store.sessions.first else {
      return .result(dialog: "There are no shared SuperQode sessions on your Mac yet.")
    }
    do {
      let (job, answer) = try await WatchBridge.latestAnswer(api: api, id: latest.id)
      let reply = WatchBridge.compactForWatch(answer, maxLength: 420)
      if reply.isEmpty {
        let st = job.text("status", "active").replacingOccurrences(of: "_", with: " ")
        return .result(dialog: IntentDialog(stringLiteral: "The latest session is currently \(st) with no written reply yet."))
      }
      return .result(dialog: IntentDialog(stringLiteral: reply))
    } catch {
      return .result(dialog: IntentDialog(stringLiteral: "Could not read the latest reply: \(error.localizedDescription)"))
    }
  }
}

struct SuperQodeAppShortcuts: AppShortcutsProvider {
  static var appShortcuts: [AppShortcut] {
    AppShortcut(
      intent: CheckSuperQodeStatusIntent(),
      phrases: [
        "Check \(.applicationName) status",
        "What is \(.applicationName) doing",
        "Check my \(.applicationName) agents",
      ],
      shortTitle: "SuperQode Status",
      systemImageName: "waveform.path"
    )
    AppShortcut(
      intent: AskSuperQodeIntent(),
      phrases: [
        "Ask \(.applicationName)",
        "Start coding in \(.applicationName)",
      ],
      shortTitle: "Ask SuperQode",
      systemImageName: "sparkles"
    )
    AppShortcut(
      intent: StartFactoryTrialIntent(),
      phrases: [
        "Start a \(.applicationName) factory trial",
        "Run a \(.applicationName) factory",
      ],
      shortTitle: "Start Factory Trial",
      systemImageName: "building.2"
    )
    AppShortcut(
      intent: ReadLatestSuperQodeReplyIntent(),
      phrases: [
        "Read latest \(.applicationName) reply",
        "What did \(.applicationName) reply",
      ],
      shortTitle: "Read Latest Reply",
      systemImageName: "text.bubble"
    )
  }
}

extension CompanionStore {
  static let live = CompanionStore()

  func canSendFromWatch(_ id: String) -> Bool {
    watchEnabled && watchSending && canMutate && features.flag("watch_reply") && permissions.contains("tasks")
      && sessions.contains { $0.id == id && $0.text("status") == "completed" }
  }

  /// Approvals reuse the same explicit Watch-actions opt-in as replies; the Mac
  /// still requires the approval-grade pairing grant and the exact request ID.
  func canApproveFromWatch(_ id: String) -> Bool {
    watchEnabled && watchSending && canMutate && permissions.contains("approve")
      && sessions.contains { $0.id == id }
  }

  func canStartNewFromWatch(project: String) -> Bool {
    watchEnabled && watchSending && canMutate && permissions.contains("tasks")
      && projects.contains { $0.id == project }
      && profiles.contains { $0.text("project") == project }
  }

  var watchProjectRows: [[String: String]] {
    guard watchEnabled, watchSending, paired, !isPreview, reachable, permissions.contains("tasks") else { return [] }
    return projects.filter { p in profiles.contains { $0.text("project") == p.id } }.prefix(6).map { p in
      ["project": p.id, "id": "new-" + p.id, "name": String(projectLabel(p.id).prefix(60)),
       "title": "New session", "status": "Ready", "kind": "new", "send": "yes"]
    }
  }

  var watchSuperagentRows: [[String: String]] {
    guard watchEnabled, paired, !isPreview, reachable else { return [] }
    let shared = Set(projects.map(\.id))
    return superagents.filter { shared.contains($0.text("project_id")) }.prefix(6).map { agent in
      let memOn = agent.flag("memory_enabled")
      let count = Int(agent.raw.number("memory_count"))
      return [
        "id": agent.id,
        "name": String(agent.text("name", "Superagent").prefix(50)),
        "project": String(projectLabel(agent.text("project_id")).prefix(50)),
        "memories": memOn ? "\(count) memories" : "Memory off",
      ]
    }
  }

  var watchQuorumRows: [[String: String]] {
    guard watchEnabled, paired, !isPreview, reachable else { return [] }
    var alerts: [[String: String]] = []
    for projectID in watchReviewProjects {
      for run in (workReviews[projectID] ?? []).prefix(3) {
        alerts.append(["id":run.id,"projectID":projectID,"project":String(projectLabel(projectID).prefix(50)),
                       "verdict":run.text("status").uppercased(),"revision":String(Int(run.raw.number("revision"))),
                       "detail":String((run.text("tests")+" "+run.text("grades")).prefix(180)),
                       "canStop":permissions.contains("cancel") && run.text("status")=="running" ? "yes":"no"])
      }
      if (workReviews[projectID] ?? []).isEmpty, let run = quorumWorkflows[projectID]?.first, ["failed", "paused"].contains(run.text("status")) {
        alerts.append(["id": run.id, "project": String(projectLabel(projectID).prefix(50)),
                       "verdict": run.text("status").uppercased(), "detail": "Workflow · Open Sessions on iPhone"])
      }
      guard let latest = quorumReceipts[projectID]?.first, !latest.flag("stale") else { continue }
      let verdict = latest.raw.object("decision").text("verdict", "")
      if verdict == "HOLD" || verdict == "REJECT" || verdict == "PAUSED" {
        alerts.append([
          "id": latest.raw.text("run_id", projectID),
          "project": String(projectLabel(projectID).prefix(50)),
          "verdict": verdict,
          "detail": "iPhone → Sessions → Quorum",
        ])
      }
    }
    return Array(alerts.prefix(4))
  }

  var watchSnapshot: [String: Any] {
    let hint: String
    if !paired || isPreview { hint = "Connect your Mac in SuperQode on iPhone." }
    else if !watchEnabled { hint = "On iPhone, tap your Mac name and enable Show recent sessions." }
    else if !reachable { hint = "Check Tailscale on iPhone and wake your Mac." }
    else if projects.isEmpty { hint = "Open a project on your Mac. It shows up here automatically." }
    else { hint = "Start a session on Watch, iPhone, or Mac." }
    return ["rows": watchRows, "factories": watchFactoryRows, "projects": watchProjectRows,
            "superagents": watchSuperagentRows, "quorum": watchQuorumRows,
            "date": lastConnected ?? Date.distantPast, "hint": hint]
  }

  var watchFactoryRows: [[String: String]] {
    guard watchEnabled, watchFactories, paired, !isPreview, reachable else { return [] }
    var trials = [[String: String]]()
    var available = [[String: String]]()
    for page in factories where projects.contains(where: { $0.id == page.id }) {
      let name = String(projectLabel(page.id).prefix(60))
      if page.launch.text("mode") == "watch" && permissions.contains("tasks") {
        available.append(["project": page.id, "id": page.launch.text("revision"), "name": name,
          "title": String(page.launch.text("name").prefix(70)), "status": "Start trial", "kind": "trial", "send": "yes"])
      }
      for run in page.activeRuns.prefix(3) + page.runs.filter({ !$0.factoryActive && !$0.needsFactoryReview }).prefix(1) {
        let total = Int(run.raw.number("stage_count"))
        let done = Int(run.raw.number("completed_count"))
        trials.append(["project": page.id, "id": run.id, "name": name,
          "title": String(run.text("goal").prefix(100)), "kind": "progress",
          "status": run.factoryStatus + (total > 0 ? " · \(done)/\(total)" : "")])
      }
    }
    return Array(trials.prefix(8)) + available
  }

  var watchRows: [[String: String]] { watchMatches("") }

  func watchMatches(_ query: String) -> [[String: String]] {
    guard watchEnabled, paired, !isPreview, reachable else { return [] }
    let matches = sessions.filter { row in
      query.isEmpty || projectLabel(row.sessionKey.project).localizedCaseInsensitiveContains(query)
        || row.text("conversation_title", row.text("title")).localizedCaseInsensitiveContains(query)
    }
    return matches.prefix(12).map { row in
      ["id": row.id, "harness": String(row.text("harness").prefix(40)), "project": row.sessionKey.project, "name": String(projectLabel(row.sessionKey.project).prefix(90)),
       "title": String(row.text("conversation_title", row.text("title", "Session")).prefix(100)),
       "progress": row.mcpProgress, "status": row.text("status"), "send": canSendFromWatch(row.id) ? "yes" : "no",
       "approve": canApproveFromWatch(row.id) ? "yes" : "no"]
    }
  }

  func watchDraft(_ input: [String: String]) throws -> LocalDraft {
    guard input["action"] == "draft" || input["action"] == "send", let text = input["text"]?.trimmingCharacters(in: .whitespacesAndNewlines),
      !text.isEmpty, text.count <= 2000, let project = input["project"], let id = input["id"],
      watchEnabled, paired, !isPreview, reachable,
      sessions.contains(where: { $0.id == id && $0.sessionKey.project == project }),
      permissions.contains("tasks") else { throw CompanionError("Check the latest session on your iPhone.") }
    var draft = LocalDraft(project: project, parent: id)
    draft.prompt = text
    draft.origin = address
    return draft
  }
}
