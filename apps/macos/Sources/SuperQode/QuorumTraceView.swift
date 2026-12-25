import SwiftUI

/// Project-scoped Quorum receipts remain the source of truth for SuperTrace.
struct QuorumTraceView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool
  @State private var runs: [[String: Any]] = []
  @State private var run: [String: Any] = [:]
  @State private var error = ""
  @State private var showCalls = false
  @State private var selectedStage = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Picker("Run", selection: $library.traceJob) {
          if library.traceJob.isEmpty { Text("Choose a run").tag("") }
          ForEach(Array(runs.enumerated()), id: \.offset) { _, item in
            Text(String(string(item, "task").prefix(52)) + " · " + string(item, "created_at").prefix(16))
              .tag(string(item, "run_id"))
          }
        }.disabled(runs.isEmpty)
        Button("Refresh", systemImage: "arrow.clockwise") { Task { await list() } }
        if !run.isEmpty {
          Button("Open review") {
            app.workflowToOpen = string(run, "run_id")
            app.showQuorumWorkflow = true
          }
        }
      }
      if !error.isEmpty { Text(error).foregroundStyle(.orange) }
      if !run.isEmpty {
        ScrollView {
          QuorumTraceDetail(run: run, showCalls: $showCalls, selectedStage: $selectedStage)
            .padding(.trailing, 6)
        }
      } else if runs.isEmpty {
        ContentUnavailableView {
          Label("No Quorum runs yet", systemImage: "person.2")
        } description: {
          Text("Choose a goal and a team to trace their work here.")
        } actions: {
          Button("New Quorum task") { app.workflowToOpen = ""; app.showQuorumWorkflow = true }
            .disabled(app.projectID.isEmpty || !app.connected)
        }
      } else { ProgressView() }
    }
    .task(id: [app.projectID, String(active)]) {
      guard active else { return }
      await list()
    }
    .task(id: [app.projectID, library.traceJob, String(active)]) {
      run = [:]; selectedStage = ""
      let id = library.traceJob, project = app.projectID
      guard active, !id.isEmpty, !project.isEmpty else { return }
      do {
        repeat {
          let data = try await app.engine.call("quorum.workflow.status", ["project": project, "run_id": id]) as? [String: Any] ?? [:]
          guard !Task.isCancelled, id == library.traceJob, app.projectID == project else { return }
          run = data
          error = ""
          guard string(data, "status") == "running" else { break }
          try await Task.sleep(for: .seconds(2))
        } while !Task.isCancelled
      } catch { if !Task.isCancelled { self.error = error.localizedDescription } }
    }
  }

  private func list() async {
    let project = app.projectID
    guard !project.isEmpty else { runs = []; return }
    do {
      let data = try await app.engine.call("quorum.workflow.list", ["project": project, "limit": 50]) as? [String: Any]
      guard !Task.isCancelled, app.projectID == project else { return }
      runs = data?["items"] as? [[String: Any]] ?? []
      if !runs.contains(where: { string($0, "run_id") == library.traceJob }) {
        library.traceJob = runs.first.map { string($0, "run_id") } ?? ""
      }
    } catch { if !Task.isCancelled { self.error = error.localizedDescription } }
  }
}

struct QuorumOutcome: View {
  let run: [String: Any]
  var body: some View {
    let verified = run["verified"] as? Bool == true && run["evidence_stale"] as? Bool != true
    let agreed = run["reviewed"] as? Bool == true
    let applied = run["applied"] as? Bool == true
    let pending = run["apply_pending"] as? Bool == true
    HStack {
      Label(agreed ? "Agreed" : "No agreement", systemImage: agreed ? "person.2.fill" : "pause.circle")
      Spacer()
      Label(verified ? "Checks passed" : "Unverified", systemImage: verified ? "checkmark.seal.fill" : "exclamationmark.triangle")
        .foregroundStyle(verified ? Color.teal : Color.orange)
      Spacer()
      Label(pending ? "Apply unconfirmed" : applied ? "Applied" : "Not applied", systemImage: applied ? "checkmark.circle" : "tray")
    }.font(.callout.weight(.medium))
  }
}

struct QuorumRunTeam: View {
  let run: [String: Any]
  var body: some View {
    let team = run["team"] as? [String: Any] ?? [:]
    let config = run["config"] as? [String: Any] ?? [:]
    let stages = config["stages"] as? [[String: Any]] ?? []
    let lead = (stages.first { string($0, "kind") == "build" } ?? stages.first)?["producers"] as? [String] ?? []
    let planner = string(team, "planner")
    let ids = ([planner, string(team, "builder")] + lead + (team["reviewers"] as? [String] ?? []) +
      stages.flatMap { ($0["participants"] as? [String] ?? []) + ($0["reviewers"] as? [String] ?? []) })
      .filter { !$0.isEmpty }
    let roster = ids.reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
    LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: max(1, min(roster.count, 3))), alignment: .leading) {
      ForEach(roster, id: \.self) { id in
        let builder = lead.contains(id) || id == string(team, "builder")
        HStack(spacing: 10) {
          HarnessIcon(identity: HarnessIdentity(["id": id]), size: 30)
          VStack(alignment: .leading, spacing: 2) {
            Text(id.capitalized).bold()
            Text((planner == id ? "Planner · " : "") + (builder ? "Lead" : "Reviewer"))
              .foregroundStyle(.secondary).font(.caption)
          }
          Spacer()
        }.padding(10).background((builder ? Color.indigo : Color.teal).opacity(0.10), in: RoundedRectangle(cornerRadius: 12))
      }
    }
  }
}

struct QuorumTraceDetail: View {
  let run: [String: Any]
  @Binding var showCalls: Bool
  @Binding var selectedStage: String

  var body: some View {
    let team = run["team"] as? [String: Any] ?? [:]
    let planner = team["planner_calls"] as? Int ?? 0
    let stages = run["stages"] as? [[String: Any]] ?? []
    let repairs = run["repair_history"] as? [[[String: Any]]] ?? []
    let events = run["events"] as? [[String: Any]] ?? []
    let names = Array(Set(events.map { string($0, "stage") })).sorted()
    let calls = (run["provider_calls"] as? Int ?? 0) + planner
    let cap = (run["max_provider_calls"] as? Int ?? 0) + planner
    VStack(alignment: .leading, spacing: 14) {
      Text(string(run, "task")).font(.title3.bold()).textSelection(.enabled)
      QuorumRunTeam(run: run)
      if string(run,"status") != "running" { QuorumOutcome(run: run) }
      HStack {
        Label(string(run, "status").capitalized, systemImage: "circle.dotted")
        Spacer()
        Text("\(calls)/\(cap) calls · \(planner) planning · \(repairs.count) repairs").monospacedDigit()
      }
      if !string(team, "reason").isEmpty { Text(string(team, "reason")).foregroundStyle(.secondary) }
      if !string(run, "reason").isEmpty { Text(string(run, "reason")).textSelection(.enabled) }
      if run["evidence_stale"] as? Bool == true { Text("Evidence changed. Run fresh checks.").foregroundStyle(.orange) }
      ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
        VStack(alignment: .leading, spacing: 9) {
          HStack {
            Text(string(stage, "id").capitalized).font(.headline)
            Spacer()
            Text(string(stage, "status").capitalized).foregroundStyle(.secondary)
          }
          WorkflowRoundDetails(stage: stage, evidenceStale: run["evidence_stale"] as? Bool == true)
          if !string(stage, "artifact").isEmpty {
            DisclosureGroup(string(stage,"phase") == "plan" ? "Shared plan" : "Stage output") {
              Text(string(stage, "artifact")).textSelection(.enabled)
            }
          }
        }.padding(14).outlinedSurface(radius: 12)
      }
      ForEach(Array(repairs.enumerated()), id: \.offset) { index, attempt in
        DisclosureGroup("Before repair \(index + 1)") {
          ForEach(Array(attempt.enumerated()), id: \.offset) { _, stage in
            Text(string(stage,"reason"))
            WorkflowRoundDetails(stage: stage, evidenceStale: true)
          }
        }
      }
      if let findings = run["finding_ledger"] as? [[String: Any]], !findings.isEmpty {
        WorkflowFindings(items: findings)
      }
      if !events.isEmpty {
        Divider()
        HStack {
          Text("Activity").font(.headline)
          Picker("Stage", selection: $selectedStage) {
            Text("All stages").tag("")
            ForEach(names, id: \.self) { Text($0.capitalized).tag($0) }
          }.labelsHidden().frame(maxWidth: 160)
          Spacer()
          Toggle("Include calls", isOn: $showCalls)
        }
        ForEach(Array(events.enumerated().reversed()), id: \.offset) { _, event in
          if (selectedStage.isEmpty || selectedStage == string(event, "stage")) &&
              (showCalls || !["agent_call","build_call"].contains(string(event, "action"))) {
            QuorumEventRow(event: event)
          }
        }
      }
      Text(string(run,"run_id")).textSelection(.enabled).font(.caption.monospaced()).foregroundStyle(.secondary)
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
}

private struct QuorumEventRow: View {
  let event: [String: Any]
  var body: some View {
    let member = string(event,"member")
    let detail = string(event,"detail")
    let draft = string(event,"draft")
    VStack(alignment: .leading, spacing: 4) {
      HStack {
        Text(String(string(event,"time").dropFirst(11).prefix(8)) + " UTC").font(.caption.monospaced()).foregroundStyle(.secondary)
        if !member.isEmpty {
          HarnessIcon(identity: HarnessIdentity(["id": member]), size: 18)
          Text(member.capitalized).bold()
        }
        Text(string(event,"stage").capitalized + " · " + string(event,"action").replacingOccurrences(of: "_", with: " "))
        if !draft.isEmpty { Text("on " + draft.capitalized + "’s draft") }
        Spacer()
        Text(string(event,"verdict")).font(.caption.bold())
      }
      if !detail.isEmpty { Text(detail).font(.callout).textSelection(.enabled).foregroundStyle(.secondary) }
      Divider()
    }
  }
}
