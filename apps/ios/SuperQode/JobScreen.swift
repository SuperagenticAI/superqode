import SwiftUI
import UIKit

private struct PendingSend: Identifiable, Equatable {
  let id: String
  let text: String
  let skipMemory: Bool
  let connection: [String: JSONValue]?
}

extension RemoteRecord {
  static func assembledAnswer(_ events: [RemoteRecord]) -> String {
    var parts: [String] = []
    for event in events {
      let data = event.raw.object("data")
      if event.text("type") == "answer" {
        parts.append(data.text("text"))
        continue
      }
      guard event.text("type") == "harness_event" else { continue }
      let payload = data.object("payload")
      let text = payload.text("text", payload.text("content"))
      let name = data.text("event")
      if ["delta", "model_delta", "message.delta"].contains(name) {
        parts.append(text)
      } else if name == "message", !text.isEmpty {
        let joined = parts.joined()
        if joined.isEmpty { parts.append(text) }
        else if text.hasPrefix(joined) { parts = [text] }
        else if !joined.hasPrefix(text) { parts.append(text) }
      }
    }
    return parts.joined()
  }

}

struct JobScreen: View {
  let identity: String
  let following: SessionKey?
  @State private var newerTurn = ""
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.scenePhase) private var scenePhase
  @State private var shownID: String
  @State private var reply = ""
  @State private var pending: [PendingSend] = []
  @State private var showNewThread = false
  @FocusState private var composing: Bool
  @State private var pendingHold = false
  @State private var checkingAcceptance = false
  @State private var skipReplyMemory = false
  @State private var connections: [RemoteRecord] = []
  @State private var nextConnection: RemoteRecord?
  @State private var showModels = false
  @State private var modelChoices: [RemoteRecord] = []
  @State private var pendingHarness: RemoteRecord?
  @State private var detail: [String: JSONValue] = [:]
  init(identity: String, following: SessionKey? = nil) {
    self.following = following
    self.identity = identity
    _shownID = State(initialValue: identity)
  }
  @State private var events: [RemoteRecord] = []
  @State private var earlier: [RemoteRecord] = []
  @State private var historyCursor = ""
  @State private var eventCursor: Double = 0
  @State private var issue = ""
  @State private var loadGeneration = 0
  @State private var acting = false
  @State private var steering = ""
  @State private var steerKey = UUID().uuidString
  @State private var confirmApproval = false
  @State private var approvalSnapshot: [String: JSONValue] = [:]
  @State private var confirmStop = false
  @State private var showComparison = false
  @State private var comparisonData: [String: JSONValue] = [:]
  @State private var scrolledInitial = false
  @State private var followingBottom = true
  @State private var loadedTurn = ""
  @State private var historyTurn = ""
  @State private var replyConnection: [String: JSONValue]?
  @State private var scrollToAnchor = ""
  private var job: RemoteRecord { RemoteRecord(raw: detail) }
  private var guest: GuestDestination? { GuestDestination.from(job) }
  private var guestProfile: RemoteRecord? {
    store.profiles.first { $0.text("project") == job.text("project") && !$0.flag("local_only") }
  }
  private var canReplyHere: Bool {
    guest == nil || (guest?.complete == true && store.features.flag("superagentos_threads") && guestProfile != nil)
  }
  private var approvalRequest: [String: JSONValue] { detail.object("pending_approval") }
  /// Shown where the reply would be. Explicit errors stay visible even when the run is still marked complete.
  private var runProblem: String {
    let answer = assistantText.trimmingCharacters(in: .whitespacesAndNewlines)
    let explicit = events.compactMap { runEventProblem($0) }
    if let message = explicit.last(where: { answer.isEmpty || !answer.contains($0) }) {
      return message
    }
    if job.active || !answer.isEmpty { return "" }
    let output = events.compactMap { event -> String? in
      guard event.text("type") == "output" else { return nil }
      let text = event.raw.object("data").text("text", event.raw.object("data").text("message"))
        .trimmingCharacters(in: .whitespacesAndNewlines)
      return text.isEmpty ? nil : String(text.prefix(4000))
    }
    if !output.isEmpty { return String(output.suffix(8).joined(separator: "\n").prefix(4000)) }
    let result = detail.object("result").text("error", detail.object("result").text("message"))
      .trimmingCharacters(in: .whitespacesAndNewlines)
    if !result.isEmpty && result != "No result recorded" { return String(result.prefix(4000)) }
    if ["failed", "interrupted", "cancelled", "canceled"].contains(job.text("status")) {
      return "This run stopped before the agent wrote a response."
    }
    if job.text("status") == "completed" { return "The agent finished without a response." }
    return ""
  }
  private var harnessChangeNotice: String {
    guard let next = nextConnection else { return "" }
    let current = detail.object("request").text("harness")
    guard !current.isEmpty, next.id != current else { return "" }
    let name = next.text("name", next.id)
    return "Harness changed to \(name). The next message uses it."
  }
  private var showWorking: Bool {
    if store.isPreview && !approvalRequest.isEmpty { return false }
    return (job.active && !detail.flag("answered")) || acting || (!pending.isEmpty && !pendingHold)
  }
  private var workingStatus: String {
    let status = job.text("status")
    if ["needs_approval", "cancelling", "running", "queued"].contains(status) { return status }
    return "running"
  }
  private var activePlan: [PlanItem] {
    job.text("kind") == "task" ? PlanSnapshot.latest(events) : []
  }
  private var currentStats: CompanionRunStats {
    CompanionRunStats(detail: detail, response: assistantText)
  }
  private var imageArtifacts: [RemoteRecord] {
    events.filter { $0.text("type") == "artifact_image" }
  }
  private var memoryRecalls: [RemoteRecord] {
    events.filter { $0.text("type") == "memory_recalled" }
  }
  /// Tool calls, reasoning, and other events kept out of the reply.
  private var activityEvents: [RemoteRecord] {
    events.filter { event in
      event.text("type") != "answer"
        && event.text("type") != "artifact_image"
        && event.text("type") != "memory_recalled"
        && !(event.text("type") == "harness_event" && ["delta", "model_delta", "message.delta"].contains(event.raw.object("data").text("event")))
    }
  }
  /// One current action under the working bar, matching the macOS activity parser.
  private var currentActivity: String {
    if guest != nil {
      let phase = GuestDestination.progress(events)
      if !phase.isEmpty { return phase }
    }
    let starts = ["tool_call", "tool_start", "tool.requested", "tool.started", "tool.start", "tool_execution_start"]
    let updates = ["tool_update", "tool_call_update", "tool.updated", "tool.update", "tool_execution_update"]
    let ends = ["tool_result", "tool_end", "tool.completed", "tool.result", "tool.end", "tool_execution_end"]
    let terminal = ["completed", "failed", "cancelled", "canceled", "error", "done", "success", "succeeded", "interrupted"]
    var activeTools: [String: String] = [:]
    var order: [String] = []
    var finished = ""
    for event in events {
      let data = event.raw.object("data")
      let name = data.text("event", event.text("type"))
      if ["thinking", "reasoning", "model.thinking", "model.reasoning"].contains(name) {
        finished = "Thinking…"
      }
      if ["delta", "model_delta", "message.delta", "message", "answer"].contains(name) {
        finished = ""
      }
      guard (starts + updates + ends).contains(name) else { continue }
      let payload = data.object("payload").isEmpty ? data : data.object("payload")
      let id = payload.text("toolCallId", payload.text("tool_call_id", payload.text("call_id", payload.text("id", payload.text("tool_name", "anonymous")))))
      let action = toolAction(payload)
      let status = payload.text("status").lowercased()
      let done = terminal.contains(status) || (ends.contains(name) && (name != "tool.completed" || status.isEmpty))
      if done {
        let prior = activeTools.removeValue(forKey: id) ?? ""
        order.removeAll { $0 == id }
        let label = action.isEmpty ? prior : action
        if !label.isEmpty {
          let failed = ["failed", "error"].contains(status) || payload["success"] == .bool(false)
          let prefix = failed ? "Failed · " : ["cancelled", "canceled", "interrupted"].contains(status) ? "Stopped · " : "Finished · "
          finished = prefix + label
        }
      } else if !action.isEmpty {
        if activeTools[id] == nil { order.append(id) }
        activeTools[id] = action
      }
    }
    if let id = order.last, let action = activeTools[id] { return action }
    return finished
  }
  private func toolAction(_ payload: [String: JSONValue]) -> String {
    var sources = [payload]
    for key in ["rawInput", "raw_input", "arguments", "args", "input"] {
      let object = payload.object(key)
      if !object.isEmpty {
        sources.insert(object, at: 0)
        for nested in ["parameters", "arguments", "input"] {
          let inner = object.object(nested)
          if !inner.isEmpty { sources.insert(inner, at: 0) }
        }
      }
    }
    func value(_ keys: [String]) -> String {
      for source in sources {
        for key in keys {
          let candidate = source.text(key)
          if !candidate.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return candidate }
        }
      }
      return ""
    }
    let command = value(["command", "cmd", "command_line", "shell_command", "script"])
    if !command.isEmpty { return command }
    let title = value(["title", "tool_name", "name"])
    let path = value(["path", "file_path", "filePath", "target_file", "notebook_path"])
    if !path.isEmpty { return (title.isEmpty ? "File" : title) + " · " + path }
    let query = value(["query", "pattern", "url"])
    if !query.isEmpty { return title.isEmpty ? query : title + " · " + query }
    return title
  }
  private var assistantText: String { RemoteRecord.assembledAnswer(events) }

  var body: some View {
    ScrollViewReader { proxy in
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 18) {
          ConnectionStatus()
        if acting { ProgressView("Sending…") }
        if !issue.isEmpty { Label(issue, systemImage: "exclamationmark.triangle").font(.subheadline).foregroundStyle(CompanionTheme.warning) }
        CompanionCard {
          HStack {
            HarnessBadge(
              name: selectedRequestConnection?.text("name") ?? detail.object("request").text("harness", "Run"),
              iconKey: selectedRequestConnection?.text("icon_key") ?? ""
            )
            Spacer()
            Text(job.text("status").replacingOccurrences(of: "_", with: " ").capitalized)
              .font(.caption).foregroundStyle(job.text("status") == "needs_approval" ? CompanionTheme.warning : Color.secondary)
          }
          if let guest {
            GuestBadge(guest: guest)
            let phase = GuestDestination.progress(events)
            if job.active && !phase.isEmpty {
              Label(phase, systemImage: "waveform").font(.subheadline).foregroundStyle(.secondary)
            }
            GuestReviewCard(project: job.text("project"), jobID: shownID,
              receipt: detail.object("result").object("superagentos")) { await load() }.id(shownID)
          }
          if !job.mcpProgress.isEmpty {
            Label(job.mcpProgress, systemImage: "link").font(.subheadline.weight(.semibold))
            Text("Task " + job.text("mcp_task_id")).font(.caption.monospaced()).textSelection(.enabled)
            if job.text("status") == "interrupted" {
              Text("Review this attempt in MCP on your Mac before retrying.").font(.caption)
            }
          }
          Text(detail.object("request").text("model", "Agent-managed model")).font(.caption).foregroundStyle(.secondary)
          if !harnessChangeNotice.isEmpty {
            Label(harnessChangeNotice, systemImage: "arrow.triangle.2.circlepath")
              .font(.subheadline.weight(.semibold))
              .foregroundStyle(CompanionTheme.accent)
              .fixedSize(horizontal: false, vertical: true)
          }
          if !detail.object("remote_origin").isEmpty { Label("Requested from \(detail.object("remote_origin").text("name"))", systemImage: "iphone").font(.caption) }
        }
        if !historyCursor.isEmpty { Button("Load earlier turns") { Task { await loadHistory(before: historyCursor) } } }
        ForEach(earlier) { turn in
          let turnStats = CompanionRunStats(turn: turn)
          CompanionCard {
            HStack {
              Label("You", systemImage: "person.crop.circle").font(.caption).foregroundStyle(.secondary)
              Spacer()
              PrivateCopyButton(label: "Copy prompt") { turn.text("prompt") }
            }
            Text(turn.text("prompt")).textSelection(.enabled)
            SentTimeLabel(date: turnStats.sent)
            if !turn.text("response").isEmpty {
              Divider()
              HStack {
                Label(turn.text("harness", "Agent"), systemImage: "sparkles").font(.caption).foregroundStyle(CompanionTheme.accent)
                Spacer()
                PrivateCopyButton(label: "Copy response") { turn.text("response") }
              }
              AssistantText(text: turn.text("response")).equatable()
            }
            if !turn.text("error").isEmpty && !turn.text("response").contains(turn.text("error")) {
              Divider()
              Label("The agent could not complete this turn", systemImage: "exclamationmark.triangle")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(CompanionTheme.warning)
              Text(turn.text("error")).font(.subheadline).textSelection(.enabled)
            }
            CompanionRunStatsFooter(stats: turnStats)
          }
          if projectProfile != nil && !turn.id.isEmpty {
            CompanionTurnChangesCard(project: detail.text("project"), job: turn.id, status: turn.text("status"))
          }
        }
        if !detail.object("request").text("prompt").isEmpty {
          let currentPrompt = detail.object("request").text("prompt")
          CompanionCard {
            HStack {
              Label("You", systemImage: "person.crop.circle").font(.caption).foregroundStyle(.secondary)
              Spacer()
              PrivateCopyButton(label: "Copy prompt") { currentPrompt }
            }
            Text(currentPrompt).textSelection(.enabled)
            SentTimeLabel(date: currentStats.sent)
          }
        }
        if !activePlan.isEmpty {
          CompanionPlanCard(items: activePlan)
        }
        if !approvalRequest.isEmpty {
          approvalCard
            .id("approval")
        } else if job.text("status") == "needs_approval" {
          Label("Loading the exact approval request…", systemImage: "hourglass").foregroundStyle(CompanionTheme.warning)
            .id("approval")
        }
        if !assistantText.isEmpty || !runProblem.isEmpty {
          let currentAnswer = assistantText
          let problem = runProblem
          CompanionCard {
            HStack {
              Label("Agent", systemImage: "sparkles").font(.caption).foregroundStyle(CompanionTheme.accent)
              Spacer()
              if !currentAnswer.isEmpty {
                PrivateCopyButton(label: "Copy response") { currentAnswer }
              }
            }
            if !currentAnswer.isEmpty {
              AssistantText(text: currentAnswer).equatable()
            }
            if !problem.isEmpty {
              Label("The agent could not complete this run", systemImage: "exclamationmark.triangle")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(CompanionTheme.warning)
              Text(problem).font(.subheadline).textSelection(.enabled)
              Text("This run has not been restarted automatically.")
                .font(.caption).foregroundStyle(.secondary)
            }
            CompanionRunStatsFooter(stats: currentStats, active: job.active && !detail.flag("answered"))
          }
          .id("response")
        }
        ForEach(memoryRecalls) { recall in
          CompanionMemoryDisclosureCard(payload: recall.raw.object("data"))
        }
        ForEach(imageArtifacts) { artifact in
          CompanionArtifactImageCard(artifact: artifact.raw.object("data"))
        }
        if projectProfile != nil && job.text("kind") == "task" {
          CompanionTurnChangesCard(
            project: detail.text("project"),
            job: shownID,
            status: job.text("status"),
            active: job.active
          ) {
            Task { await load() }
          }
        }
        if projectProfile != nil {
          CompanionCard {
            NavigationLink("Export recorded evidence") { RecordedEvidenceExportScreen(project: detail.text("project"), job: shownID) }
            if job.text("kind") == "task", !job.active { NavigationLink("Handoff to a new thread") { ThreadHandoffScreen(project: detail.text("project"), job: shownID) } }
          }
        }
        ForEach(pending) { item in
          CompanionCard {
            Label("You", systemImage: "person.crop.circle").font(.caption).foregroundStyle(.secondary)
            Text(item.text).textSelection(.enabled)
            if item.skipMemory { Text("SpecMem skipped").font(.footnote).foregroundStyle(.secondary) }
            Text(pendingHold && !issue.isEmpty ? issue : (job.active ? "Sends when this turn finishes" : "Sending…"))
              .font(.caption).foregroundStyle(.secondary)
          }
        }
        if !detail.object("result").isEmpty, ["evaluation", "optimization"].contains(job.text("kind")) {
          EvaluationResultCard(result: detail.object("result")) { comparison in
            comparisonData = comparison
            showComparison = true
          }
        } else if !detail.object("result").isEmpty && job.text("kind") != "task" {
          CompanionCard {
            Label("Recorded result", systemImage: "doc.text").font(.headline)
            if !detail.object("result").text("summary").isEmpty { Text(detail.object("result").text("summary")) }
            JSONDetails(title: "Result details", value: .object(detail.object("result")))
            Text("Specialized configuration and management for this workflow remain on your Mac.").font(.caption).foregroundStyle(.secondary)
          }
        }
        if job.active, store.permissions.contains("steer"), detail.object("control_capabilities").flag("steer") {
          CompanionCard {
            Text("Guide the active run").font(.headline)
            TextField("Add direction without restarting", text: $steering, axis: .vertical).lineLimit(2...5).disabled(acting)
              .onChange(of: steering) { _, _ in if !acting { steerKey = UUID().uuidString } }
            Button("Send guidance") {
              let text = steering
              let key = steerKey
              Task {
                if await act("jobs.steer", ["id": .string(shownID), "text": .string(text)], key: key) {
                  steering = ""; steerKey = UUID().uuidString
                }
              }
            }.disabled(acting || !store.canMutate || steering.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          }
        }
        if projectProfile != nil, !job.active, job.text("kind") == "task" {
          NavigationLink { ProjectReviewScreen(project: job.text("project"), job: shownID) } label: { Label("Review this turn", systemImage: "text.magnifyingglass") }
        }
        if job.active, store.permissions.contains("cancel") {
          Button("Stop run", role: .destructive) { confirmStop = true }.disabled(acting || !store.canMutate)
        }
        Color.clear.frame(height: 1).id("bottom")
        }.padding(20)
      }
      .disabled(!detail.isEmpty && loadedTurn != shownID)
      .modifier(ConversationScrolling(followingBottom: $followingBottom))
      .onChange(of: events.count) { _, _ in
        if scrolledInitial && followingBottom && approvalRequest.isEmpty && scrollToAnchor.isEmpty {
          proxy.scrollTo("bottom", anchor: .bottom)
        }
      }
      // Issue one scroll after SwiftUI has inserted the current turn and its controls.
      .task(id: scrollToAnchor) {
        let anchor = scrollToAnchor
        guard !anchor.isEmpty else { return }
        await Task.yield()
        guard !Task.isCancelled, anchor == scrollToAnchor else { return }
        if anchor == "bottom" { followingBottom = true }
        proxy.scrollTo(anchor, anchor: anchor == "approval" ? .center : .bottom)
        scrollToAnchor = ""
      }
    }
    .scrollDismissesKeyboard(.interactively)
    .background(CompanionTheme.background)
      .safeAreaInset(edge: .bottom, spacing: 0) {
        VStack(spacing: 0) {
          if showWorking {
            CompanionWorkingCard(
              status: workingStatus,
              activity: currentActivity,
              started: CompanionRunStats.startDate(detail),
              waitingSince: CompanionRunStats.waitingSince(detail),
              planSummary: PlanSnapshot.compactLine(activePlan)
            )
              .padding(.horizontal, 12)
              .padding(.top, 8)
              .padding(.bottom, activityEvents.isEmpty ? 8 : 0)
          }
          if showWorking || !activityEvents.isEmpty {
            AgentActivityDisclosure(events: activityEvents)
              .padding(.horizontal, 12)
              .padding(.top, showWorking ? 6 : 8)
              .padding(.bottom, 8)
          }
          if job.text("kind") == "task" || detail.isEmpty { replyBar }
        }
        .background(CompanionTheme.background.ignoresSafeArea(edges: .bottom))
      }
      .navigationTitle(job.text("conversation_title", job.text("title", "Run")))
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        replyKeyboardSend
        ToolbarItemGroup(placement: .primaryAction) {
          if !approvalRequest.isEmpty {
            Button { scrollToAnchor = "approval" } label: { Image(systemName: "hand.raised.fill").foregroundStyle(CompanionTheme.warning) }
              .accessibilityLabel("Jump to approval")
          } else if !earlier.isEmpty || !assistantText.isEmpty {
            Button { scrollToAnchor = "bottom" } label: { Image(systemName: "arrow.down.circle") }
              .accessibilityLabel("Jump to latest")
          }
          if projectProfile != nil && store.permissions.contains("tasks") {
            Button("New thread") { showNewThread = true }
          }
        }
      }
      .refreshable { await load() }
      .task(id: "\(shownID)-\(scenePhase)") {
        guard scenePhase == .active else { return }
        if await followLatest() { return }
        await load()
        guard !Task.isCancelled else { return }
        await loadConnections()
        if store.isPreview && !approvalRequest.isEmpty { return }
        while !Task.isCancelled {
          do { try await Task.sleep(for: .seconds(job.active || !pending.isEmpty ? 1 : 8)) } catch { break }
          if let following, store.sessions.first(where: { $0.sessionKey == following })?.id != shownID,
            await followLatest() { return }
          await load()
        }
      }
      .navigationDestination(isPresented: $showComparison) { EvaluationComparisonScreen(comparison: comparisonData) }
      .confirmationDialog("Approve this exact action on your Mac?", isPresented: $confirmApproval, titleVisibility: .visible) {
        Button("Approve once") {
          let request = approvalSnapshot.text("request_id")
          Task {
            if await act("jobs.approve", ["id": .string(shownID), "request_id": .string(request), "allow": .bool(true)], key: "approve:\(shownID):\(request)") {
              CompanionHaptics.notify(.success)
            }
          }
        }
      } message: { Text("Approve \(approvalSnapshot.object("tool").text("tool", approvalSnapshot.object("tool").text("name", "this action"))) once. If the pending request changed, the Mac will reject this decision.") }
      .confirmationDialog("Stop this run?", isPresented: $confirmStop, titleVisibility: .visible) {
        Button("Stop run", role: .destructive) {
          Task {
            if await act("jobs.cancel", ["id": .string(shownID)], key: "cancel:\(shownID)") {
              CompanionHaptics.notify(.warning)
            }
          }
        }
      } message: { Text("Stopping cannot undo edits or commands already completed on the Mac.") }
      .sheet(isPresented: $showNewThread) {
        NavigationStack { ComposeTaskScreen(project: job.text("project")) }
      }
      .sheet(isPresented: $showModels) {
        MacModelChoiceSheet(choices: modelChoices) { model in
          let harness = pendingHarness
          showModels = false
          guard let harness else { return }
          Task { await commitHarness(harness, model: model) }
        }
      }
  }

  // Only session destinations follow. An Activity link identifies a specific historical run.
  private func followLatest() async -> Bool {
    guard let following, !store.isPreview, let api = store.api, !acting else { return false }
    let current = shownID
    guard let value = try? await api.rpc("threads.get", ["id": .string(current), "project": .string(following.project)]),
      !Task.isCancelled, shownID == current, !acting else { return false }
    let tip = RemoteRecord(raw: value.object)
    guard tip.sessionKey == following, !tip.flag("archived"), !tip.text("id").isEmpty, tip.id != current else { return false }
    if !followingBottom || replyConnection != nil || !pending.isEmpty || !reply.isEmpty || composing || confirmApproval || confirmStop || !steering.isEmpty {
      newerTurn = tip.id
      return false
    }
    showTurn(tip.id)
    return true
  }

  private func showTurn(_ id: String) {
    newerTurn = ""
    loadGeneration += 1
    scrolledInitial = false
    followingBottom = true
    nextConnection = nil
    replyConnection = nil
    shownID = id
  }

  private var replyBar: some View {
    VStack(alignment: .leading, spacing: 8) {
      if !job.text("superagent_id").isEmpty || skipReplyMemory {
        let engineer = store.superagents.first { $0.id == job.text("superagent_id") }
        Toggle(isOn: $skipReplyMemory) {
          Text((engineer?.text("name") ?? "Superagent") + " · Skip SpecMem for this reply")
            .font(.subheadline)
        }
        .accessibilityHint("Skips recall and learning for one reply. The transcript and vendor history are separate.")
      }
      if !newerTurn.isEmpty && !checkingAcceptance {
        Button("New turn on Mac · Review before sending") {
          reply = (pending.map(\.text) + [reply]).filter { !$0.isEmpty }.joined(separator: "\n")
          if pending.contains(where: { $0.skipMemory }) { skipReplyMemory = true }
          pending = []
          pendingHold = false
          issue = ""
          showTurn(newerTurn)
        }.disabled(acting || confirmApproval || confirmStop)
      }
      if let guest {
        Label(canReplyHere ? "\(GuestDestination.labels[guest.agent] ?? guest.agent) · \(guest.name)" :
                "Continue on your Mac or share the VM project.", systemImage: "lock.fill")
          .font(.caption.weight(.semibold)).foregroundStyle(.secondary)
      } else {
        replyHarness
      }
      replyInput
    }
    .padding(.horizontal, 12)
    .padding(.top, 8)
    .padding(.bottom, 6)
    .background(.bar)
  }

  private var replyHarness: some View {
    Menu {
      if connections.isEmpty {
        Button("Open the Mac once so its harnesses can be listed") {}.disabled(true)
      }
      ForEach(HarnessChoiceGroup.sections(connections)) { section in
        Section(section.title) {
          ForEach(section.rows) { choice in
            Button(connectionLabel(choice)) { Task { await chooseHarness(choice) } }
              .disabled(!HarnessChoiceGroup.readyOnMac(choice))
          }
        }
      }
    } label: {
      HStack(spacing: 6) {
        if let current = nextConnection ?? selectedRequestConnection {
          HarnessMark(name: current.text("name"), iconKey: current.text("icon_key"), size: 16)
        }
        Text(selectedConnectionLabel).lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
        Image(systemName: "chevron.up.chevron.down")
      }
      .font(.caption.weight(.semibold))
    }
    .accessibilityIdentifier("thread.harness")
    .accessibilityLabel("Harness")
    .accessibilityValue(selectedConnectionLabel)
    .accessibilityHint("Choose the harness and model for the next message")
    .disabled(loadedTurn != shownID || acting || !store.canMutate)
  }

  @ViewBuilder private var replyInput: some View {
    HStack(alignment: .bottom, spacing: 8) {
      TextField("Message", text: $reply, axis: .vertical)
        .lineLimit(1...5)
        .font(.body)
        .focused($composing)
        .padding(10)
        .background(CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 12))
        .accessibilityIdentifier("thread.message")
      Button { Task { await sendReply() } } label: {
        Image(systemName: "arrow.up.circle.fill").font(.title).frame(width: 44, height: 44)
      }
      .buttonStyle(.plain).foregroundStyle(CompanionTheme.accent)
      .keyboardShortcut(.return, modifiers: .command)
      .accessibilityLabel("Send")
      .accessibilityIdentifier("thread.send")
      .disabled(!canSendReply)
    }
    if pendingHold && !issue.isEmpty {
      Button(checkingAcceptance ? "Check Mac for this reply" : "Try again") {
        if checkingAcceptance, let first = pending.first {
          acting = true
          Task { await reconcile(first); acting = false }
        } else {
          pendingHold = false
          issue = ""
          Task { await deliverPending() }
        }
      }.disabled(acting).font(.subheadline.weight(.semibold))
    }
  }

  private var canSendReply: Bool {
    canReplyHere && !pendingHold && loadedTurn == shownID && newerTurn.isEmpty && !acting && !detail.isEmpty && store.canMutate
      && store.permissions.contains("tasks")
      && !reply.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
  }

  /// Stays on the keyboard. The bar below keeps the `thread.send` identifier.
  private var replyKeyboardSend: some ToolbarContent {
    ToolbarItemGroup(placement: .keyboard) {
      Button {
        Task { await sendReply() }
      } label: {
        Label("Send", systemImage: "arrow.up.circle.fill")
          .font(.headline)
          .frame(maxWidth: .infinity)
      }
      .buttonStyle(.borderedProminent)
      .disabled(!canSendReply)
      .accessibilityIdentifier("thread.send.keyboard")
      .accessibilityLabel("Send from keyboard")
    }
  }

  private var selectedConnectionLabel: String {
    if let nextConnection {
      let model = projectProfile?.text("model") ?? ""
      if nextConnection.text("model").isEmpty, !model.isEmpty, projectProfile?.text("provider") != "agent",
        HarnessChoiceGroup.groupID(nextConnection) == "harness" {
        return nextConnection.text("name") + " · " + model
      }
      return connectionLabel(nextConnection)
    }
    let request = detail.object("request")
    let harness = request.text("harness")
    let model = request.text("model")
    if harness.isEmpty { return "Harness" }
    return model.isEmpty ? harness : harness + " · " + model
  }

  private var selectedRequestConnection: RemoteRecord? {
    let current = detail.object("request").text("harness")
    return connections.first { $0.id == current }
  }

  private func connectionLabel(_ choice: RemoteRecord) -> String {
    let model = choice.text("model")
    let name = model.isEmpty ? choice.text("name") : choice.text("name") + " · " + model
    return HarnessChoiceGroup.readyOnMac(choice) ? name : name + " · Set up on the Mac"
  }

  private func loadConnections() async {
    guard guest == nil, let api = store.api, !store.isPreview, !job.text("project").isEmpty else { return }
    do {
      connections = try await api.rpc("project.connections", ["project": .string(job.text("project"))]).array.map { RemoteRecord(raw: $0.object) }
      if nextConnection == nil {
        let current = store.features.flag("session_replies") ? detail.object("request").text("harness")
          : projectProfile?.text("harness") ?? detail.object("request").text("harness")
        nextConnection = connections.first { $0.id == current }
      }
    } catch {
      if connections.isEmpty, detail.isEmpty { issue = error.localizedDescription }
    }
  }

  private var projectProfile: RemoteRecord? {
    store.profiles.first { $0.text("project") == job.text("project") }
  }

  private func chooseHarness(_ choice: RemoteRecord) async {
    guard !acting else { return }
    guard HarnessChoiceGroup.readyOnMac(choice) else {
      issue = "Set up this harness or connection on the Mac first"
      return
    }
    if HarnessChoiceGroup.needsConnectedModel(choice, profile: projectProfile) {
      await presentModels(for: choice)
      return
    }
    await commitHarness(choice, model: nil)
  }

  private func presentModels(for choice: RemoteRecord) async {
    guard let api = store.api, !acting else { return }
    acting = true
    defer { acting = false }
    do {
      let models = try await api.rpc("project.models", ["project": .string(job.text("project"))]).array.map { RemoteRecord(raw: $0.object) }
      if models.isEmpty {
        issue = "Connect a model on the Mac first. SuperQode harnesses use a model already set up there."
        return
      }
      if models.count == 1 {
        acting = false
        await commitHarness(choice, model: models[0])
        return
      }
      pendingHarness = choice
      modelChoices = models
      showModels = true
    } catch { issue = error.localizedDescription }
  }

  private func commitHarness(_ choice: RemoteRecord, model: RemoteRecord?) async {
    guard let api = store.api, !acting else { return }
    if store.features.flag("session_replies") {
      var selected: [String: JSONValue] = ["harness": .string(choice.id)]
      if let model {
        selected["provider"] = .string(model.text("provider"))
        selected["model"] = .string(model.text("model"))
      }
      replyConnection = selected
      nextConnection = RemoteRecord(raw: choice.raw.merging(selected) { _, new in new })
      CompanionHaptics.notify(.success)
      return
    }
    let previous = nextConnection
    nextConnection = choice
    acting = true
    issue = ""
    defer { acting = false }
    do {
      let provider = model?.text("provider") ?? choice.text("provider", "agent")
      let modelID = model?.text("model") ?? choice.text("model")
      _ = try await api.rpc("project.connection", [
        "project": .string(job.text("project")), "harness": .string(choice.id),
        "provider": .string(provider), "model": .string(modelID),
      ], key: "connection-" + UUID().uuidString)
      CompanionHaptics.notify(.success)
      await store.refresh()
    } catch {
      nextConnection = previous
      issue = error.localizedDescription
    }
  }

  private func sendReply() async {
    composing = false
    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    let text = reply.trimmingCharacters(in: .whitespacesAndNewlines)
    guard canSendReply else { return }
    CompanionHaptics.impact(.light)
    pending.append(PendingSend(id: UUID().uuidString, text: text, skipMemory: skipReplyMemory, connection: replyConnection))
    skipReplyMemory = false
    reply = ""
    pendingHold = false
    issue = ""
    scrollToAnchor = "bottom"
    await deliverPending()
  }

  private func deliverPending() async {
    guard loadedTurn == shownID, newerTurn.isEmpty, !acting, !pendingHold, let item = pending.first, !detail.isEmpty, !job.active else { return }
    guard let api = store.api else { return }
    acting = true
    defer { acting = false }
    do {
      let mode = detail.object("request").text("interaction_mode", "code")
      var params: [String: JSONValue] = [
        "prompt": .string(item.text), "parent_id": .string(shownID),
        "interaction_mode": .string(mode.isEmpty ? "code" : mode),
      ]
      if item.skipMemory { params["private_task"] = .bool(true) }
      if let guest {
        guard canReplyHere, let profile = guestProfile else { throw CompanionError("Continue this VM thread on your Mac.") }
        try guest.add(to: &params, profile: profile.id)
      } else if store.features.flag("session_replies") {
        if let connection = item.connection { params["reply_connection"] = .object(connection) }
      } else if let profile = projectProfile {
        params["profile"] = .string(profile.id)
      } else {
        throw CompanionError("Share this project on the Mac before sending.")
      }
      let result = try await api.rpc("tasks.start", params, key: item.id).object
      let next = result.text("id")
      guard !next.isEmpty else { throw CompanionError("The Mac returned no run ID. Check Activity before sending again.") }
      pending.removeAll { $0.id == item.id }
      issue = ""
      showTurn(next)
      await store.refreshActivity()
    } catch is CancellationError { }
    catch {
      let message = error.localizedDescription
      if message.localizedCaseInsensitiveContains("finished task") { return }
      if message.localizedCaseInsensitiveContains("uncertain") {
        await reconcile(item)
        return
      }
      issue = message
      pendingHold = true
    }
  }

  private func reconcile(_ item: PendingSend) async {
    checkingAcceptance = true
    pendingHold = true
    guard let api = store.api else { return }
    do {
      let status = try await api.rpc("companion.request_status", ["key": .string(item.id)]).object
      let next = status.object("result").text("id")
      if !next.isEmpty {
        checkingAcceptance = false
        pendingHold = false
        pending.removeAll { $0.id == item.id }
        issue = ""
        showTurn(next)
        await store.refreshActivity()
        return
      }
      // Retain the original idempotency key even if the first request is still in flight.
      checkingAcceptance = status.text("state") != "not_recorded"
      issue = checkingAcceptance
        ? "The Mac has not confirmed this reply. Check its status before sending again."
        : "No reply recorded yet. Retry with the same request ID."
    } catch {
      issue = error.localizedDescription
      pendingHold = true
    }
  }

  private var approvalCard: some View {
    let snapshot = approvalRequest
    return CompanionCard {
      Label("Your approval is needed", systemImage: "hand.raised.fill").font(.headline).foregroundStyle(CompanionTheme.warning)
      let tool = snapshot.object("tool")
      Text(tool.text("tool", tool.text("name", "Agent action"))).font(.headline)
      let arguments = tool.object("arguments").isEmpty ? tool.object("args") : tool.object("arguments")
      let command = arguments.text("command", arguments.text("cmd", arguments.text("command_line")))
      if !command.isEmpty {
        MobileCodeBlock(code: command, language: "bash")
      }
      let targetPath = arguments.text("path", arguments.text("file_path"))
      if !targetPath.isEmpty {
        Label(targetPath, systemImage: "doc.text").font(.caption.monospaced()).textSelection(.enabled)
      }
      JSONDetails(title: "Action details", value: .object(tool), identifier: "approval.action-details")
      HStack {
        Button("Approve once") { approvalSnapshot = snapshot; confirmApproval = true }.buttonStyle(CompanionPrimaryButton())
        Button("Deny", role: .destructive) {
          let request = snapshot.text("request_id")
          Task {
            if await act("jobs.approve", ["id": .string(shownID), "request_id": .string(request), "allow": .bool(false)], key: "deny:\(shownID):\(request)") {
              CompanionHaptics.notify(.warning)
            }
          }
        }
      }.disabled(acting || !store.canMutate || !store.permissions.contains("approve"))
    }
  }

  private func load() async {
    guard let api = store.api else { return }
    loadGeneration += 1
    let generation = loadGeneration
    let id = shownID
    do {
      // Catch up in bounded pages; never discard unseen events or replay a mutation.
      let advancing = loadedTurn != id
      var cursor = advancing ? 0 : eventCursor
      var merged = advancing ? [] : events
      var page = detail
      for _ in 0..<4 {
        page = try await api.rpc("jobs.get", ["id": .string(id), "after": .number(cursor)]).object
        guard !Task.isCancelled, generation == loadGeneration, id == shownID else { return }
        let next = page.records("events")
        if !next.isEmpty { merged.append(contentsOf: next) }
        cursor = page.number("next_sequence")
        if !page.flag("has_more_events") { break }
      }
      guard !Task.isCancelled, generation == loadGeneration, id == shownID else { return }
      if historyTurn != id, page.text("kind") == "task" {
        await loadHistory()
        guard !Task.isCancelled, generation == loadGeneration, id == shownID else { return }
      }
      loadedTurn = id
      events = merged
      eventCursor = cursor
      let previousApproval = approvalRequest.text("request_id")
      detail = page
      if !page.isEmpty {
        if followingBottom && !approvalRequest.isEmpty && (!scrolledInitial || previousApproval != approvalRequest.text("request_id")) {
          scrollToAnchor = "approval"
        } else if followingBottom && !scrolledInitial {
          scrollToAnchor = "bottom"
        }
        scrolledInitial = true
      }
      if !pendingHold { issue = "" }
      await deliverPending()
    } catch is CancellationError { }
    catch {
      guard !Task.isCancelled, generation == loadGeneration, id == shownID else { return }
      if detail.isEmpty || loadedTurn != id { issue = error.localizedDescription }
    }
  }
  private func loadHistory(before: String? = nil) async {
    guard let api = store.api else { return }
    do {
      var params: [String: JSONValue] = ["id": .string(shownID)]
      if let before { params["before"] = .string(before) }
      let generation = loadGeneration
      let history = try await api.rpc("conversations.get", params).object
      guard !Task.isCancelled, generation == loadGeneration else { return }
      let turns = history.records("turns")
      if before != nil {
        earlier = turns + earlier
      } else {
        let ids = Set(turns.map(\.id))
        earlier = earlier.filter { !ids.contains($0.id) } + turns
        historyTurn = shownID
      }
      if before != nil || earlier.count == turns.count { historyCursor = history.text("earlier") }
    } catch is CancellationError { }
    catch { issue = error.localizedDescription }
  }
  private func act(_ method: String, _ params: [String: JSONValue], key: String) async -> Bool {
    guard loadedTurn == shownID, let api = store.api, store.canMutate, !acting else { return false }
    acting = true; issue = ""
    defer { acting = false }
    do {
      _ = try await api.rpc(method, params, key: key)
      await load()
      await store.refreshActivity()
      return true
    } catch { issue = error.localizedDescription; return false }
  }
}

struct EvaluationResultCard: View {
  let result: [String: JSONValue]
  var onCompare: ([String: JSONValue]) -> Void = { _ in }
  var body: some View {
    CompanionCard {
      Label("Evaluation evidence", systemImage: "chart.bar.xaxis").font(.headline)
      let evidence = result.object("heldout_eval").isEmpty ? result : result.object("heldout_eval")
      if evidence["live"] == .bool(false) {
        Label("Setup validation only", systemImage: "info.circle").foregroundStyle(CompanionTheme.warning)
        Text("Skipped model calls do not measure harness quality.").font(.caption).foregroundStyle(.secondary)
      }
      let gate = result.object("adoption_gate")
      if !gate.isEmpty {
        Label(gate.flag("accepted") ? "Acceptance checks passed" : "Candidate held for review", systemImage: gate.flag("accepted") ? "checkmark.seal.fill" : "hand.raised.fill")
          .foregroundStyle(gate.flag("accepted") ? CompanionTheme.accent : .orange)
      }
      if !result.text("summary").isEmpty { Text(result.text("summary")) }
      let comparison = result.object("comparison")
      if comparison.flag("available") {
        if let first = comparison.records("candidates").first { OutcomeCounts(counts: first.raw.object("counts")) }
        Button { onCompare(comparison) } label: { Label("Compare task outcomes", systemImage: "arrow.left.arrow.right") }
      } else if !comparison.text("message").isEmpty { Text(comparison.text("message")).font(.caption).foregroundStyle(.secondary) }
      ForEach((evidence["variants"]?.array ?? []).enumerated().map { RemoteRecord(raw: $0.element.object.merging(["id": .string(String($0.offset))]) { old, _ in old }) }) { variant in
        VStack(alignment: .leading, spacing: 5) {
          Text(variant.text("name", variant.text("harness", "Variant"))).font(.subheadline.bold())
          Text("Passed \(Int(variant.raw.number("passed"))) · Failed \(Int(variant.raw.number("failed"))) · Skipped \(Int(variant.raw.number("skipped")))")
            .font(.caption).foregroundStyle(.secondary)
        }
      }
      JSONDetails(title: "Full evidence", value: .object(result))
      Text("Optimization candidates remain staged. Review and adoption happen on the Mac.").font(.caption).foregroundStyle(.secondary)
    }
  }
}

/// Folded agent activity. The working line stays visible; the list opens on tap.
struct AgentActivityDisclosure: View {
  let events: [RemoteRecord]
  @State private var expanded = false

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      Button {
        withAnimation(.easeOut(duration: 0.2)) { expanded.toggle() }
      } label: {
        HStack(spacing: 8) {
          Image(systemName: "chevron.right")
            .font(.caption.weight(.bold))
            .rotationEffect(.degrees(expanded ? 90 : 0))
            .foregroundStyle(CompanionTheme.accent)
          Text("Agent activity")
            .font(.subheadline.weight(.medium))
          Spacer(minLength: 8)
          Text(summary)
            .font(.caption)
            .foregroundStyle(.secondary)
            .lineLimit(1)
        }
        .contentShape(Rectangle())
      }
      .buttonStyle(.plain)
      .accessibilityIdentifier("agent.activity")
      .accessibilityLabel(expanded ? "Hide agent activity" : "Show agent activity")
      if expanded {
        if events.isEmpty {
          Text("Activity appears here as the agent works.")
            .font(.caption)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
        } else {
          ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
              ForEach(events) { event in
                let row = activityEventSummary(event)
                VStack(alignment: .leading, spacing: 5) {
                  HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Image(systemName: row.symbol)
                      .font(.caption)
                      .foregroundStyle(row.tint)
                    Text(row.title)
                      .font(.caption.weight(.semibold))
                      .lineLimit(2)
                  }
                  if !row.subtitle.isEmpty {
                    Text(row.subtitle)
                      .font(.caption.monospaced())
                      .foregroundStyle(.secondary)
                      .lineLimit(4)
                      .textSelection(.enabled)
                  }
                  JSONDetails(title: "Details", value: .object(event.raw.object("data")))
                }
                .padding(.vertical, 4)
              }
            }
          }
          .frame(maxHeight: 280)
        }
      }
    }
    .padding(12)
    .frame(maxWidth: .infinity, alignment: .leading)
    .background(CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(CompanionTheme.accent.opacity(0.12)))
  }

  private var summary: String {
    if events.isEmpty { return "No events yet" }
    return events.count == 1 ? "1 event" : "\(events.count) events"
  }
}

func runEventProblem(_ event: RemoteRecord) -> String? {
  let data = event.raw.object("data")
  func clip(_ text: String) -> String? {
    let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
    if trimmed.isEmpty || trimmed == "No result recorded" { return nil }
    return String(trimmed.prefix(4000))
  }
  func first(_ value: [String: JSONValue], _ keys: [String]) -> String? {
    for key in keys {
      if let text = clip(value.text(key)) { return text }
    }
    return nil
  }
  if event.text("type") == "error" {
    return first(data, ["message", "error", "text"])
  }
  guard event.text("type") == "harness_event" else { return nil }
  let name = data.text("event").lowercased()
  let payload = data.object("payload")
  if ["error", "failure", "failed", "exception"].contains(name) || name.contains("error") {
    return first(payload, ["message", "error", "text"]) ?? first(data, ["message", "error", "text"])
  }
  let update = payload.object("update")
  if update.text("stopReason") == "error" {
    return first(update, ["message", "error", "text"]) ?? "The agent stopped because of an error."
  }
  return nil
}

struct ActivityEventSummary: Equatable {
  let title: String
  let subtitle: String
  let symbol: String
  let tint: Color
}

func activityEventSummary(_ event: RemoteRecord) -> ActivityEventSummary {
  let type = event.text("type")
  let data = event.raw.object("data")
  let name = data.text("event", type)
  let payload = data.object("payload").isEmpty ? data : data.object("payload")
  let status = payload.text("status").lowercased()
  if name == "superagentos.status" {
    return ActivityEventSummary(title: "SuperagentOS · " + payload.text("phase").capitalized,
      subtitle: payload.text("detail"), symbol: "lock.shield", tint: CompanionTheme.accent)
  }
  if type == "error" || ["error", "failure", "failed"].contains(name) {
    return ActivityEventSummary(
      title: "Error",
      subtitle: data.text("message", payload.text("message", payload.text("text"))),
      symbol: "exclamationmark.triangle.fill",
      tint: CompanionTheme.warning)
  }
  if type == "approval" {
    let tool = data.object("tool")
    return ActivityEventSummary(
      title: "Approval requested · " + tool.text("tool", tool.text("name", "Action")),
      subtitle: tool.object("arguments").text("command", tool.object("arguments").text("path")),
      symbol: "hand.raised.fill",
      tint: CompanionTheme.warning)
  }
  if name == "plan" {
    let count = payload["entries"]?.array.count ?? 0
    return ActivityEventSummary(
      title: "Plan updated",
      subtitle: count > 0 ? "\(count) step\(count == 1 ? "" : "s")" : "",
      symbol: "checklist",
      tint: CompanionTheme.accent)
  }
  if ["thinking", "reasoning", "model.thinking", "model.reasoning"].contains(name) {
    return ActivityEventSummary(
      title: "Reasoning",
      subtitle: payload.text("text", data.text("message")),
      symbol: "brain",
      tint: .secondary)
  }
  let toolName = payload.text("title", payload.text("tool_name", payload.text("name")))
  let args = payload.object("arguments").isEmpty ? payload.object("args") : payload.object("arguments")
  let detail = args.text("command", args.text("path", args.text("file_path", payload.text("path", data.text("message")))))
  if !toolName.isEmpty {
    let failed = ["failed", "error"].contains(status) || payload["success"] == .bool(false)
    let done = ["completed", "done", "success", "succeeded"].contains(status) || name.hasSuffix("end") || name.hasSuffix("result")
    return ActivityEventSummary(
      title: toolName,
      subtitle: detail,
      symbol: failed ? "xmark.circle.fill" : done ? "checkmark.circle.fill" : "wrench.and.screwdriver",
      tint: failed ? .red : done ? Color(red: 0.14, green: 0.64, blue: 0.42) : CompanionTheme.accent)
  }
  return ActivityEventSummary(
    title: name.replacingOccurrences(of: "_", with: " ").replacingOccurrences(of: ".", with: " ").capitalized,
    subtitle: data.text("message"),
    symbol: "circle.fill",
    tint: .secondary)
}

struct JSONDetails: View {
  let title: String
  let value: JSONValue
  var identifier: String? = nil
  @State private var expanded = false
  @State private var formatted = ""
  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      Button {
        expanded.toggle()
      } label: {
        HStack {
          Text(title).font(.caption)
          Spacer()
          Image(systemName: expanded ? "chevron.down" : "chevron.forward")
            .font(.caption2.weight(.semibold))
        }.contentShape(Rectangle())
      }
      .buttonStyle(.plain)
      .accessibilityValue(Text(expanded ? "Expanded" : "Collapsed"))
      .accessibilityIdentifier(identifier ?? title)
      if expanded && !formatted.isEmpty {
        Text(formatted).font(.system(.caption2, design: .monospaced)).textSelection(.enabled)
          .accessibilityIdentifier((identifier ?? title) + ".payload")
      }
    }
      .task(id: expanded ? value : .null) {
        guard expanded else { formatted = ""; return }
        let current = value
        let rendered = await Task.detached(priority: .utility) { current.pretty }.value
        guard !Task.isCancelled else { return }
        formatted = rendered
      }
  }
}


/// Only user scrolling changes follow mode. Streaming text and keyboard layout
/// must not turn it off while a reply is growing.
private struct ConversationScrolling: ViewModifier {
  @Binding var followingBottom: Bool
  @State private var interacting = false

  @ViewBuilder func body(content: Content) -> some View {
    if #available(iOS 18, *) {
      content
        .defaultScrollAnchor(.bottom, for: .initialOffset)
        .onScrollPhaseChange { _, phase, context in
          if phase == .idle && interacting {
            followingBottom = context.geometry.contentSize.height - context.geometry.visibleRect.maxY < 64
          }
          interacting = phase == .interacting || phase == .decelerating
          if phase == .interacting { followingBottom = false }
        }
        .onScrollGeometryChange(for: Bool.self) { geometry in
          geometry.contentSize.height - geometry.visibleRect.maxY < 64
        } action: { _, nearBottom in
          if interacting { followingBottom = nearBottom }
        }
    } else {
      content.defaultScrollAnchor(.bottom)
        .simultaneousGesture(DragGesture(minimumDistance: 8).onChanged { gesture in
          if gesture.translation.height > 8 { followingBottom = false }
        })
    }
  }
}

/// Inline preview card for validated image artifacts served by the paired Mac.
private struct CompanionArtifactImageCard: View {
  @EnvironmentObject private var store: CompanionStore
  let artifact: [String: JSONValue]
  @State private var image: UIImage?
  @State private var loading = false
  @State private var error = ""
  @State private var showFull = false

  private var artifactID: String { artifact.text("id") }
  private var filename: String { artifact.text("filename", "image.png") }
  private var title: String { artifact.text("title", filename) }
  private var width: Double { artifact.number("width") }
  private var height: Double { artifact.number("height") }
  private var byteSize: Int64 { Int64(artifact.number("byte_size")) }
  private var aspectRatio: CGFloat {
    guard width > 0, height > 0 else { return 4.0 / 3.0 }
    return min(max(CGFloat(width / height), 0.5), 2.2)
  }

  private func loadImage() async {
    guard !artifactID.isEmpty, let api = store.api, !store.isPreview, !loading else { return }
    loading = true
    error = ""
    defer { loading = false }
    do {
      let result = try await api.rpc("artifacts.read", ["id": .string(artifactID)]).object
      guard let data = Data(base64Encoded: result.text("data_base64")),
        let decoded = UIImage(data: data) else {
        error = "Preview unavailable"
        return
      }
      image = decoded
    } catch {
      self.error = error.localizedDescription
    }
  }

  var body: some View {
    CompanionCard {
      ZStack {
        RoundedRectangle(cornerRadius: 10)
          .fill(Color.primary.opacity(0.05))
          .aspectRatio(aspectRatio, contentMode: .fit)
        if let image {
          Image(uiImage: image)
            .resizable()
            .scaledToFit()
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .onTapGesture { showFull = true }
        } else if loading {
          ProgressView("Loading preview…")
        } else {
          VStack(spacing: 8) {
            Image(systemName: "photo").font(.title2).foregroundStyle(.secondary)
            Text(error.isEmpty ? "Preview unavailable" : error)
              .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
            Button("Retry") { Task { await loadImage() } }
              .buttonStyle(.bordered).controlSize(.small)
          }
          .padding(12)
        }
      }
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text(title).font(.caption.weight(.semibold)).lineLimit(1)
          if width > 0 && height > 0 {
            Text("\(Int(width)) × \(Int(height)) · \(ByteCountFormatter.string(fromByteCount: byteSize, countStyle: .file))")
              .font(.caption2).foregroundStyle(.secondary)
          }
        }
        Spacer()
        if let image {
          ShareLink(item: Image(uiImage: image), preview: SharePreview(title, image: Image(uiImage: image))) {
            Label("Save", systemImage: "square.and.arrow.up").font(.caption.weight(.semibold))
          }
        }
      }
    }
    .task(id: artifactID) { await loadImage() }
    .sheet(isPresented: $showFull) {
      NavigationStack {
        Group {
          if let image {
            Image(uiImage: image).resizable().scaledToFit().padding()
          }
        }
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
          ToolbarItem(placement: .cancellationAction) {
            Button("Done") { showFull = false }
          }
          if let image {
            ToolbarItem(placement: .primaryAction) {
              ShareLink(item: Image(uiImage: image), preview: SharePreview(title, image: Image(uiImage: image)))
            }
          }
        }
      }
    }
  }
}

private struct CompanionMemoryDisclosureCard: View {
  let payload: [String: JSONValue]
  @State private var expanded = false

  private var agentName: String { payload.text("agent_name", "Superagent") }
  private var items: [[String: JSONValue]] {
    (payload["items"]?.array ?? []).map(\.object)
  }
  private var staleCount: Int { Int(payload.number("stale_count")) }

  var body: some View {
    if !items.isEmpty {
      CompanionCard {
        Button {
          withAnimation(.easeInOut(duration: 0.16)) { expanded.toggle() }
        } label: {
          HStack(spacing: 8) {
            Image(systemName: "sparkles.rectangle.stack")
              .foregroundStyle(CompanionTheme.accent)
            Text("Used \(items.count) \(items.count == 1 ? "memory" : "memories") from \(agentName)")
              .font(.caption.weight(.medium))
              .foregroundStyle(.secondary)
            if staleCount > 0 {
              Text("· \(staleCount) stale skipped")
                .font(.caption2)
                .foregroundStyle(CompanionTheme.warning)
            }
            Spacer()
            Image(systemName: expanded ? "chevron.up" : "chevron.down")
              .font(.caption2)
              .foregroundStyle(.secondary)
          }
        }
        .buttonStyle(.plain)

        if expanded {
          Divider()
          VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
              VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                  Text(item.text("kind", "note").replacingOccurrences(of: "_", with: " ").capitalized)
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(CompanionTheme.accent)
                  if !item.text("verification").isEmpty {
                    Text(item.text("verification").replacingOccurrences(of: "_", with: " "))
                      .font(.caption2)
                      .foregroundStyle(.secondary)
                  }
                }
                Text(item.text("text"))
                  .font(.caption)
                  .foregroundStyle(.primary)
                  .textSelection(.enabled)
              }
            }
          }
        }
      }
    }
  }
}
