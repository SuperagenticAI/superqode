import SwiftUI

struct SuperTraceRolloutView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let eligible: Bool
  @State private var rows: [[String: Any]] = []
  @State private var selected = ""
  @State private var cap = 3
  @State private var failureLimit = 1
  @State private var goal = ""
  @State private var cohort = "candidate"
  @State private var reason = ""
  @State private var confirming = ""
  @State private var busy = false
  @State private var error = ""
  @State private var requestID = UUID().uuidString

  private var plan: String { string(library.improvementPlan, "id") }
  private var rollout: [String: Any] { rows.first { string($0, "id") == selected } ?? [:] }
  private var state: String { string(rollout, "state") }
  private var canQueue: Bool {
    !busy && !selected.isEmpty && !goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
      (cohort == "baseline" || state == "observing")
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Scoped rollout").font(.headline)
        Spacer()
        Button("Refresh") { Task { await perform { try await refresh() } } }.disabled(busy)
      }
      if eligible {
        VStack(alignment: .leading, spacing: 6) {
          Text("Use the approved comparison to pin baseline and candidate cohorts for new WorkOrders.")
            .font(.caption).foregroundStyle(.secondary)
          Stepper("Candidate WorkOrder cap: \(cap)", value: $cap, in: 1...10)
          Stepper("Pause at \(failureLimit) stage failures", value: $failureLimit, in: 1...cap)
          Button("Review rollout…") { confirming = "prepare" }.disabled(busy)
        }
        .onChange(of: cap) { _, value in failureLimit = min(failureLimit, value) }
      }
      if !rows.isEmpty {
        Picker("Rollout", selection: $selected) {
          ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
            let id = string(row, "id")
            Text(String(id.suffix(10))).tag(id)
          }
        }
        rolloutStatus
        HStack {
          Picker("Revision", selection: $cohort) {
            Text("Candidate").tag("candidate")
            Text("Baseline").tag("baseline")
          }.pickerStyle(.segmented)
          TextField("WorkOrder task", text: $goal).textFieldStyle(.roundedBorder)
          Button("Queue WorkOrder…") { confirming = "admit" }.disabled(!canQueue)
        }
        if state != "rolled_back" {
          HStack {
            TextField("Rollback reason", text: $reason).textFieldStyle(.roundedBorder)
            Button("Roll back candidate…", role: .destructive) { confirming = "rollback" }
              .disabled(busy || reason.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          }
        }
      }
      if busy { ProgressView().controlSize(.small) }
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
    }
    .task(id: plan) {
      rows = []; selected = ""; error = ""
      if !plan.isEmpty { await perform { try await refresh() } }
    }
    .confirmationDialog(confirmationTitle, isPresented: Binding(
      get: { !confirming.isEmpty }, set: { if !$0 { confirming = "" } }
    ), titleVisibility: .visible) {
      Button(confirmationTitle, role: confirming == "rollback" ? .destructive : nil) {
        let action = confirming
        confirming = ""
        Task { await execute(action) }
      }
      Button("Cancel", role: .cancel) { confirming = "" }
    } message: {
      Text(confirmationDetail)
    }
  }

  private var rolloutStatus: some View {
    VStack(alignment: .leading, spacing: 6) {
      let used = rollout["candidate_runs"] as? Int ?? 0
      let maximum = rollout["cap"] as? Int ?? 0
      let failures = rollout["candidate_failures"] as? Int ?? 0
      Text(state.replacingOccurrences(of: "_", with: " ").capitalized + " · \(used)/\(maximum) candidate runs · \(failures) stage failures")
        .font(.callout.weight(.medium))
      if let stages = rollout["target_stages"] as? [String], !stages.isEmpty {
        Label(stages.joined(separator: ", "), systemImage: "scope")
          .font(.caption.monospaced()).foregroundStyle(.secondary)
          .accessibilityLabel("Monitored stages: \(stages.joined(separator: ", "))")
      }
      if !string(rollout, "reason").isEmpty {
        Text(string(rollout, "reason")).font(.caption).foregroundStyle(.orange)
      }
      let runs = rollout["runs"] as? [[String: Any]] ?? []
      ForEach(Array(runs.enumerated()), id: \.offset) { _, row in
        let run = string(row, "run")
        HStack {
          Text(string(row, "cohort").capitalized + " · " + string(row, "status").capitalized)
            .font(.caption)
          Spacer()
          if !run.isEmpty {
            Button("Open trace") {
              library.openWorkOrderTrace(run)
            }.buttonStyle(.borderless)
          }
        }
      }
    }.padding(9).background(Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 7))
  }

  private var confirmationTitle: String {
    switch confirming {
    case "prepare": "Approve scoped rollout"
    case "admit": "Queue " + cohort + " WorkOrder"
    case "rollback": "Pause candidate cohort"
    default: "Confirm rollout action"
    }
  }

  private var confirmationDetail: String {
    switch confirming {
    case "prepare": "Pin both snapshots and pause candidate intake after a verification hold or the chosen failure threshold."
    case "admit": "Queue the requested WorkOrder on the pinned " + cohort + " snapshot."
    case "rollback": "Pause new candidate WorkOrders. The pinned baseline remains available."
    default: ""
    }
  }

  private func execute(_ action: String) async {
    let identity = library.project
    let currentPlan = plan
    await perform {
      switch action {
      case "prepare":
        let result = try await library.rpc(app.engine, "improvement.rollout.prepare", [
          "plan": currentPlan, "candidate": library.improvementCandidate,
          "comparison_job": library.improvementComparisonJob, "cap": cap,
          "failure_limit": failureLimit, "confirmed": true
        ])
        guard library.project == identity, plan == currentPlan else { return }
        selected = string(result, "id")
      case "admit":
        _ = try await library.rpc(app.engine, "supertrace.rollout.admit", [
          "rollout": selected, "goal": goal, "cohort": cohort,
          "request_id": requestID, "confirmed": true
        ])
        guard library.project == identity, plan == currentPlan else { return }
        requestID = UUID().uuidString
        goal = ""
      case "rollback":
        _ = try await library.rpc(app.engine, "supertrace.rollout.rollback", [
          "rollout": selected, "reason": reason, "confirmed": true
        ])
        guard library.project == identity, plan == currentPlan else { return }
        cohort = "baseline"
      default: return
      }
      try await refresh()
    }
  }

  private func refresh() async throws {
    let activePlan = plan
    let project = library.project
    let reply = try await library.rpc(app.engine, "supertrace.rollout.list", ["plan": activePlan])
    guard library.project == project, plan == activePlan, !Task.isCancelled else { return }
    let items = reply["items"] as? [[String: Any]] ?? []
    rows = items
    if !items.contains(where: { string($0, "id") == selected }) {
      selected = items.first.map { string($0, "id") } ?? ""
    }
  }

  private func perform(_ operation: () async throws -> Void) async {
    guard !busy else { return }
    busy = true; error = ""
    defer { busy = false }
    do { try await operation() }
    catch { if !Task.isCancelled { self.error = error.localizedDescription } }
  }
}
