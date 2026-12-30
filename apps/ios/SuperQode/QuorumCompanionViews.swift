import SwiftUI

/// The list is intentionally brief. Only the detail RPC can authorize an action.
struct WorkflowState {
  let data: [String: JSONValue]
  var gate: [String: JSONValue] { data.object("pending_human_gate") }
  var running: Bool { data.flag("running") || data.text("status") == "running" }
  var completeReview: Bool {
    !running && !data.flag("truncated") && !data.flag("evidence_stale")
      && !data.flag("apply_pending") && !data.flag("applied")
  }
  var canResume: Bool {
    completeReview && data.text("status") == "paused"
      && !gate.text("gate_digest").isEmpty && !gate.text("stage_id").isEmpty
  }
  var retryable: Bool {
    completeReview && !data.flag("has_gate") && data["pending_human_gate"] == nil
      && !data.flag("writer_pending")
      && ["paused", "stopped", "cancelled", "canceled", "interrupted"].contains(data.text("status"))
  }
  var canContinue: Bool {
    guard case .number(let count) = data["resume_count"], count >= 0, Int(exactly: count) != nil else {
      return false
    }
    return retryable
  }
  var needsCleanCheckout: Bool {
    let reasons = [data.text("reason")] + stages.map { $0.text("reason") }
    return reasons.contains { $0.localizedCaseInsensitiveContains("uncommitted") }
  }
  var canApply: Bool {
    completeReview && data.text("status") == "completed" && data.flag("can_apply")
      && !data.text("candidate_digest").isEmpty && !data.text("diff").isEmpty
  }
  var title: String {
    if running { return "Running" }
    if data.flag("stopped") { return "Stopped" }
    if data.flag("applied") { return "Completed" }
    if !completeReview { return "Review on Mac" }
    if data.flag("has_gate") || !gate.isEmpty { return "Needs Approval" }
    if data.flag("can_apply") { return "Ready to Apply" }
    switch data.text("status") {
    case "cancelled", "stopped", "interrupted", "canceled": return "Stopped"
    default: return data.text("status", "Waiting").replacingOccurrences(of: "_", with: " ").capitalized
    }
  }
  var tint: Color {
    if running { return CompanionTheme.accent }
    return title == "Completed" ? .green : CompanionTheme.warning
  }
  var stages: [RemoteRecord] { data.records("stages") }
  var summary: String {
    let total = max(Int(data.number("stage_count")), stages.count)
    let rounds = stages.reduce(0) { sum, stage in
      sum + Int(stage.raw["round_count"]?.number ?? stage.raw.number("rounds"))
    }
    let ratio = data["agreement"] ?? stages.last?.raw.records("rounds").last?.raw["approval_ratio"]
    let agreement = ratio.map { " · \((100 * $0.number).rounded().formatted())% agreement" } ?? ""
    return "\(stages.count)/\(total) stages · \(rounds) \(rounds == 1 ? "round" : "rounds")" + agreement
  }
}

struct WorkflowRow: View {
  let run: RemoteRecord
  var body: some View {
    let state = WorkflowState(data: run.raw)
    VStack(alignment: .leading, spacing: 7) {
      HStack {
        Text(state.title).font(.caption.bold()).foregroundStyle(state.tint)
          .padding(.horizontal, 9).padding(.vertical, 5).background(state.tint.opacity(0.12), in: Capsule())
        Spacer()
        Text(String(run.id.suffix(8))).font(.caption.monospaced()).foregroundStyle(.secondary)
      }
      let progress = run.raw.object("progress")
      if state.running && !progress.isEmpty {
        let parts = ["stage", "action", "step"].map { progress.text($0) }.filter { !$0.isEmpty }
        Text(parts.joined(separator: " · ")).font(.subheadline)
        if progress.number("round") > 0 {
          Text("Round \(Int(progress.number("round"))) of \(Int(progress.number("total_rounds")))").font(.caption)
        }
      }
      if run.raw.number("stage_count") > 0 {
        ProgressView(value: Double(state.stages.count), total: max(run.raw.number("stage_count"), Double(state.stages.count)))
      }
      if !state.stages.isEmpty || run.raw.number("stage_count") > 0 {
        Text(state.summary).font(.subheadline)
      } else if !run.text("tests").isEmpty {
        Text(run.text("tests")).font(.subheadline)
      }
      let budget = run.raw["max_provider_calls"]?.number ?? run.raw.number("limit")
      if budget > 0 {
        let calls = run.raw["provider_calls"]?.number ?? run.raw.number("calls")
        Text("\(Int(calls)) of \(Int(budget)) calls")
          .font(.caption).foregroundStyle(.secondary)
      }
    }.padding(.vertical, 5)
  }
}

struct FactoryQuorumLink: View {
  @EnvironmentObject private var store: CompanionStore
  let project: String
  let info: [String: JSONValue]

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text(info.text("name", "Saved Factory")).font(.headline)
      let count = Int(info.number("closed_circuit_count"))
      if count > 0 {
        Label("Closed-circuit Quorum · \(count) \(count == 1 ? "stage" : "stages")",
              systemImage: "arrow.triangle.2.circlepath").font(.caption.bold()).foregroundStyle(CompanionTheme.accent)
      }
      if info.flag("valid") && !info.flag("truncated") {
        NavigationLink { QuorumLaunchView(project: project, factory: true) } label: {
          Label("Run with Quorum Loop", systemImage: "play.circle.fill")
        }.disabled(!store.canLaunchWorkflow(project))
        if let issue = store.workflowAccessIssue(project) {
          Text(issue).font(.footnote).foregroundStyle(.secondary)
        }
      } else {
        Text("Review this Factory in Factory Studio on the Mac.").font(.footnote).foregroundStyle(CompanionTheme.warning)
      }
    }
  }
}

struct QuorumLaunchView: View {
  @EnvironmentObject private var store: CompanionStore
  let project: String
  @State private var goal = ""
  @State private var template: String
  @State private var target: GuestDestination?
  @State private var local: [RemoteRecord] = []
  @State private var guest: [RemoteRecord] = []
  @State private var factoryInfo: [String: JSONValue] = [:]
  @State private var builder = ""
  @State private var reviewers = Set<String>()
  @State private var launching = false
  @State private var loading = true
  @State private var issue = ""
  @State private var destination: String?
  @State private var attempt: SubmissionAttempt?

  init(project: String, factory: Bool = false) {
    self.project = project
    _template = State(initialValue: factory ? "factory" : "build")
  }

  private var seats: [RemoteRecord] { target == nil ? local : guest }
  private var builders: [RemoteRecord] { seats.filter { target != nil || $0.flag("builder") } }
  private var choices: [RemoteRecord] {
    seats.filter { $0.id != builder && (target != nil || $0.flag("reviewer_allowed")) }
  }
  private var factoryReady: Bool {
    factoryInfo.flag("valid") && !factoryInfo.flag("truncated") && !factoryInfo.text("digest").isEmpty
  }
  private var canStart: Bool {
    store.canLaunchWorkflow(project) && !launching && !loading && !goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
      && goal.count <= 8000 && builders.contains { $0.id == builder }
      && !reviewers.isEmpty && reviewers.isSubset(of: Set(choices.map(\.id)))
      && (template != "factory" || factoryReady)
  }

  var body: some View {
    Form {
      Section(store.projectLabel(project)) {
        Picker("Workflow", selection: $template) {
          Text("Plan").tag("plan")
          Text("Plan, build & verify").tag("build")
          Text("Plan & review").tag("verify")
          if factoryReady || template == "factory" { Text("Saved Factory").tag("factory") }
        }
        if template == "factory" {
          if factoryReady {
            Text(factoryInfo.text("name")).font(.headline)
            ForEach(factoryInfo.records("stages")) { stage in
              Label(stage.text("title", stage.id), systemImage: stage.flag("human_gate") ? "hand.raised" :
                      stage.flag("closed_circuit") ? "arrow.triangle.2.circlepath" : "circle")
                .font(.subheadline)
            }
            Text("The selected team will run these stages and pause for human gates.").font(.footnote)
          } else if !loading {
            Text("Refresh the saved Factory on the Mac.").foregroundStyle(CompanionTheme.warning)
          }
        }
        TextField("What should the team do?", text: $goal, axis: .vertical).lineLimit(3...10)
        if goal.count > 8000 { Text("Use up to 8,000 characters.").foregroundStyle(CompanionTheme.warning) }
      }
      Section("Where to run") {
        GuestDestinationPicker(project: project, target: $target, team: true) { agents in guest = agents }
      }
      Section("Team") {
        if loading { ProgressView("Loading available agents…") }
        Picker("Builder", selection: $builder) {
          Text("Choose").tag("")
          ForEach(builders) { agent in Text(GuestDestination.labels[agent.id] ?? agent.id).tag(agent.id) }
        }
        if !builder.isEmpty {
          Text("Reviewers").font(.subheadline.bold())
          ForEach(choices) { row in
            Toggle(GuestDestination.labels[row.id] ?? row.id, isOn: Binding(
              get: { reviewers.contains(row.id) },
              set: { if $0 { reviewers.insert(row.id) } else { reviewers.remove(row.id) } }))
          }
        }
        if !loading && (builders.isEmpty || choices.isEmpty || seats.count < 2) {
          Text("Set up at least two available CLIs on this target from the Mac.").font(.footnote).foregroundStyle(.secondary)
        }
      }
      Section {
        if !issue.isEmpty { Text(issue).foregroundStyle(CompanionTheme.warning) }
        if let help = store.workflowAccessIssue(project) {
          Text(help).font(.footnote).foregroundStyle(.secondary)
        }
        Button(launching ? "Starting…" : "Start Quorum") { Task { await launch() } }.disabled(!canStart)
      } footer: {
        Text("Uses the selected CLIs’ signed-in accounts. Changes stay separate until you review and apply them.")
      }
    }
    .disabled(launching)
    .navigationTitle("New Quorum workflow").navigationBarTitleDisplayMode(.inline)
    .navigationDestination(item: $destination) { id in QuorumDetailView(project: project, runID: id) }
    .onChange(of: target?.machine) { _, _ in guest = []; builder = ""; reviewers = [] }
    .onChange(of: builder) { _, selected in reviewers.remove(selected) }
    .task { await load() }
    .refreshable { await load() }
  }

  private func load() async {
    loading = true
    defer { loading = false }
    issue = ""
    do {
      factoryInfo = (try? await store.projectRequest("quorum.factory.inspect", project: project)) ?? [:]
      try Task.checkCancellation()
      let response = try await store.projectRequest("quorum.workflow.options", project: project)
      local = response.records("agents").filter { $0.flag("available") }
    } catch { if !Task.isCancelled { issue = error.localizedDescription } }
  }

  private func launch() async {
    guard canStart else { return }
    launching = true
    defer { launching = false }
    var fields: [String: JSONValue] = [
      "task": .string(goal), "template": .string(template), "builder": .string(builder),
      "reviewers": .array(reviewers.sorted().map(JSONValue.string)),
      "execution_target": .string(target == nil ? "local" : "superagentos")
    ]
    if let target { fields["superagentos"] = target.settings }
    if template == "factory" {
      fields["factory_preset"] = .bool(true)
      fields["factory_digest"] = .string(factoryInfo.text("digest"))
    }
    if attempt?.params != fields {
      attempt = SubmissionAttempt(key: UUID().uuidString, params: fields, method: "quorum.workflow.run")
    }
    guard let attempt else { return }
    do {
      let result = try await store.projectRequest("quorum.workflow.run", project: project, fields: fields, key: attempt.key)
      guard !result.text("run_id").isEmpty else { throw CompanionError("Check the workflow on your Mac.") }
      destination = result.text("run_id")
      self.attempt = nil
      issue = ""
    } catch { issue = error.localizedDescription }
  }
}

struct QuorumDetailView: View {
  @EnvironmentObject private var store: CompanionStore
  let project: String
  let runID: String
  @State private var data: [String: JSONValue] = [:]
  @State private var issue = ""
  @State private var notice = ""
  @State private var busy = false
  @State private var reading = false
  @State private var confirming = false
  @State private var reviewedDigest = ""
  @State private var attempt: SubmissionAttempt?
  @Environment(\.scenePhase) private var scenePhase

  private var state: WorkflowState { WorkflowState(data: data) }
  private var approve: Bool { store.canMutate && store.permissions.contains("approve") }
  private var locked: Bool { busy || reading || !issue.isEmpty || !approve }

  var body: some View {
    List {
      Section(store.projectLabel(project)) {
        if !issue.isEmpty {
          Text(issue).foregroundStyle(CompanionTheme.warning)
          Button("Refresh workflow") { Task { await refresh() } }
        }
        if !notice.isEmpty { Text(notice).font(.subheadline) }
        if data.isEmpty && issue.isEmpty { ProgressView("Checking your Mac…") }
        if !data.isEmpty {
          WorkflowRow(run: RemoteRecord(raw: data))
          if !data.text("reason").isEmpty { Text(data.text("reason")).font(.subheadline) }
          if !data.text("notice").isEmpty { Text(data.text("notice")).foregroundStyle(CompanionTheme.warning) }
          if data.flag("applied") { Label("Applied to Mac", systemImage: "checkmark.circle.fill").foregroundStyle(.green) }
          if state.running && store.permissions.contains("cancel") {
            Button("Stop workflow", role: .destructive) { Task { await submit("quorum.stop") } }
              .disabled(busy || reading || !store.canMutate)
          }
          if data.flag("truncated") || data.flag("evidence_stale") || data.flag("apply_pending") {
            Text("Review the full current evidence on the Mac before continuing.").foregroundStyle(CompanionTheme.warning)
          } else if data.flag("writer_pending") && !state.running {
            Text("A writer was interrupted. Inspect the isolated worktree on your Mac before starting a new review.")
              .foregroundStyle(CompanionTheme.warning)
          } else if !state.running && data.text("status") == "failed" {
            Text("Inspect the failure on your Mac before resuming.")
              .font(.footnote).foregroundStyle(.secondary)
          } else if state.retryable {
            if state.needsCleanCheckout {
              Text("Commit or stash the uncommitted changes on your Mac before resuming.")
                .font(.footnote).foregroundStyle(CompanionTheme.warning)
            }
            if let help = store.workflowAccessIssue(project, continuing: true) {
              Label(help, systemImage: "lock").font(.footnote).foregroundStyle(.secondary)
            } else if state.canContinue, let count = data["resume_count"] {
              Button {
                Task { await submit("quorum.workflow.continue", ["resume_count": count]) }
              } label: {
                Label("Resume workflow", systemImage: "play.circle")
              }.disabled(busy || reading || !issue.isEmpty)
            } else {
              Text("Refresh this workflow or resume it on the Mac.").font(.footnote)
            }
          }
        }
      }
      ForEach(state.stages) { stage in WorkflowStageSection(stage: stage) }
      if !data.text("gate_summary").isEmpty {
        Section("Stage result") { Text(data.text("gate_summary")).font(.subheadline).textSelection(.enabled) }
      }
      if !data.text("diff").isEmpty {
        Section("Review changes") { PatchText(diff: data.text("diff")) }
      }
      if !state.gate.isEmpty {
        Section("Factory approval") {
          Text(state.gate.text("stage_id")).font(.headline)
          if !state.gate.text("goal").isEmpty { Text(state.gate.text("goal")).font(.subheadline) }
          let fields = state.gate.filter { ["stage_id", "gate_digest"].contains($0.key) }
          Button("Approve stage and resume") {
            Task { await submit("quorum.workflow.resume", fields) }
          }.disabled(locked || !state.canResume || localOnly)
          if localOnly {
            Text("This project is local-only. Review this stage on the Mac.").font(.footnote)
          } else { permissionGuide }
        }
      } else if state.canApply {
        Section {
          Button("Review & Apply") {
            reviewedDigest = data.text("candidate_digest")
            confirming = true
          }.disabled(locked)
          permissionGuide
        } footer: {
          Text("Applies the reviewed changes to \(store.projectLabel(project)) on your Mac.")
        }
      }
      if busy { ProgressView("Waiting for the Mac…") }
    }
    .navigationTitle("Quorum").navigationBarTitleDisplayMode(.inline)
    .refreshable { await refresh() }
    .task(id: store.reachable && scenePhase == .active) {
      guard store.reachable, scenePhase == .active else { return }
      await refresh()
    }
    .task(id: shouldPoll) {
      while shouldPoll && !Task.isCancelled {
        do { try await Task.sleep(for: .seconds(state.running ? 3 : 10)) } catch { break }
        await refresh()
      }
    }
    .confirmationDialog("Apply these changes to \(store.projectLabel(project)) on the Mac?", isPresented: $confirming, titleVisibility: .visible) {
      Button("Apply to Mac") {
        let digest = reviewedDigest
        Task { await submit("quorum.workflow.apply", ["expected_digest": .string(digest)]) }
      }
    }
  }

  private var shouldPoll: Bool {
    store.reachable && scenePhase == .active && (state.running || !state.gate.isEmpty)
  }

  private var localOnly: Bool {
    store.profiles.contains { $0.text("project") == project && $0.flag("local_only") }
  }

  @ViewBuilder private var permissionGuide: some View {
    if !approve {
      Label("Allow approvals for this device in Remote settings on your Mac.", systemImage: "lock")
        .font(.footnote).foregroundStyle(.secondary)
    }
  }

  private func refresh() async {
    guard !reading, !busy, !confirming else { return }
    reading = true
    defer { reading = false }
    do {
      let result = try await store.projectRequest("quorum.workflow.get", project: project,
        fields: ["run_id": .string(runID)])
      guard result.text("run_id") == runID else { throw CompanionError("Refresh this workflow on your Mac.") }
      data = result
      issue = ""
    } catch { if !Task.isCancelled { issue = error.localizedDescription } }
  }

  private func submit(_ method: String, _ params: [String: JSONValue] = [:]) async {
    guard !busy, !reading, store.canMutate else { return }
    if method == "quorum.workflow.continue" {
      guard state.canContinue, params["resume_count"] == data["resume_count"],
            store.workflowAccessIssue(project, continuing: true) == nil else { return }
    }
    var fields = params
    fields["run_id"] = .string(runID)
    if attempt?.method != method || attempt?.params != fields {
      attempt = SubmissionAttempt(key: UUID().uuidString, params: fields, method: method)
    }
    guard let attempt else { return }
    busy = true
    defer { busy = false }
    do {
      let response = try await store.projectRequest(method, project: project, fields: fields, key: attempt.key)
      self.attempt = nil
      if method == "quorum.stop" {
        notice = response.flag("cancelled") ? "Stop requested." : "The Mac hasn’t confirmed the stop."
      } else if method == "quorum.workflow.apply" {
        notice = response.flag("warning") ? "Check the recovery notice on the Mac." :
          (response.flag("applied") ? "Changes applied." : "Check the Apply result on the Mac.")
      } else { notice = ""; data = response }
      busy = false
      await refresh()
      _ = await store.loadQuorumReceipts(project: project, publish: false)
    } catch { issue = error.localizedDescription }
  }
}

private struct WorkflowStageSection: View {
  let stage: RemoteRecord
  var body: some View {
    Section {
      Text(stage.text("status").replacingOccurrences(of: "_", with: " ").capitalized).font(.subheadline.bold())
      if !stage.text("reason").isEmpty { Text(stage.text("reason")).font(.footnote) }
      ForEach(Array(stage.raw.records("rounds").enumerated()), id: \.offset) { index, round in
        let number = Int(round.raw["round"]?.number ?? Double(index + 1))
        DisclosureGroup("Round \(number) · \(round.text("verdict", "Review"))") {
          Text("\(round.raw.number("approval_ratio").formatted(.percent)) agreement · \(Int(round.raw.number("blocking_count"))) blocking")
            .font(.footnote.bold())
          if !round.text("reason").isEmpty { Text(round.text("reason")).font(.footnote) }
          ForEach(Array(round.raw.records("ballots").enumerated()), id: \.offset) { _, ballot in
            VStack(alignment: .leading, spacing: 4) {
              Text(ballot.text("member_id") + " · " + ballot.text("verdict", ballot.text("status"))).bold()
              Text(ballot.text("summary"))
            }.font(.footnote)
          }
          ForEach(Array(round.raw.records("findings").enumerated()), id: \.offset) { _, finding in
            VStack(alignment: .leading, spacing: 4) {
              Label(finding.text("severity", "Finding") + " · " + finding.text("member_id"),
                    systemImage: finding.flag("blocking") ? "exclamationmark.octagon" : "flag")
              Text(finding.text("location")).font(.caption.monospaced())
              Text(finding.text("rationale"))
            }.font(.footnote)
          }
        }
      }
    } header: { Text(stage.id.replacingOccurrences(of: "_", with: " ")) }
  }
}
