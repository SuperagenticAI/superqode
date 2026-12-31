import AppKit
import SwiftUI

/// Project-scoped Quorum receipts remain the source of truth for SuperTrace.
@MainActor
struct QuorumTraceView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool
  @State private var runs: [[String: Any]] = []
  @State private var run: [String: Any] = [:]
  @State private var error = ""
  @State private var showCalls = true
  @State private var selectedStage = ""
  @State private var refresh = 0

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack(spacing: 10) {
        Picker("Run", selection: $library.traceJob) {
          if library.traceJob.isEmpty { Text("Choose a Quorum run").tag("") }
          ForEach(Array(runs.enumerated()), id: \.offset) { _, item in
            let isGuest = string(item, "execution_target") == "superagentos"
            let envPrefix = isGuest ? "[SuperagentOS] " : "[This Mac] "
            Text(envPrefix + String(string(item, "task").prefix(52)) + " · " + string(item, "created_at").prefix(16))
              .tag(string(item, "run_id"))
          }
        }
        .labelsHidden()
        .controlSize(.large)
        .disabled(runs.isEmpty)

        Button {
          refresh += 1
        } label: {
          Label("Refresh", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .controlSize(.large)

        if !run.isEmpty {
          Button {
            exportTrace()
          } label: {
            Label("Export JSON", systemImage: "square.and.arrow.up")
          }
          .buttonStyle(.bordered)
          .controlSize(.large)
          .help("Save this private trace including prompts, responses, patches and check output.")

          Button {
            app.workflowToOpen = string(run, "run_id")
            app.section = "Quorum"
          } label: {
            Label("Open in Quorum", systemImage: "arrow.up.forward.app")
          }
          .buttonStyle(.borderedProminent)
          .controlSize(.large)
        }
      }
      if !error.isEmpty { Text(error).foregroundStyle(.orange) }
      if !run.isEmpty {
        ScrollView {
          QuorumTraceDetail(run: run, showCalls: $showCalls, selectedStage: $selectedStage)
            .id(string(run, "run_id"))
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
    .task(id: [app.projectID, String(active), String(refresh)]) {
      guard active else { return }
      await list()
    }
    .task(id: [app.projectID, library.traceJob, String(active), String(refresh)]) {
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

  private func exportTrace() {
    let panel = NSSavePanel()
    panel.nameFieldStringValue = string(run, "run_id") + ".json"
    panel.message = "Private trace with code, reviews, prompts and test output"
    guard panel.runModal() == .OK, let url = panel.url else { return }
    do {
      let statePath = string(run, "state_path")
      if !statePath.isEmpty,
         FileManager.default.isReadableFile(atPath: statePath),
         let diskData = try? Data(contentsOf: URL(fileURLWithPath: statePath)),
         !diskData.isEmpty {
        try diskData.write(to: url, options: .atomic)
        error = ""
        return
      }
      if run["rpc_truncated"] as? Bool == true {
        error = "Full trace file on disk is unavailable (\(statePath.isEmpty ? "no state path" : statePath)). Refusing to silently export a clipped RPC projection."
        return
      }
      let data = try JSONSerialization.data(withJSONObject: run, options: [.prettyPrinted, .sortedKeys])
      try data.write(to: url, options: .atomic)
      error = ""
    } catch { self.error = error.localizedDescription }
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
    let needsProof = !QuorumReviewStatus.missingEvidence(run).isEmpty
    let reviewOnly = QuorumReviewStatus.reviewOnly(run)
    HStack {
      Label(agreed ? "Agreed" : needsProof ? "Needs evidence" : "No agreement",
            systemImage: agreed ? "person.2.fill" : "pause.circle")
      Spacer()
      if reviewOnly && !verified {
        Label("No test stage", systemImage: "doc.text").foregroundStyle(.secondary)
      } else {
        Label(verified ? "Checks passed" : "Unverified", systemImage: verified ? "checkmark.seal.fill" : "exclamationmark.triangle")
          .foregroundStyle(verified ? Color.teal : Color.orange)
      }
      Spacer()
      Label(pending ? "Apply unconfirmed" : applied ? "Applied" : "Not applied", systemImage: applied ? "checkmark.circle" : "tray")
    }.font(.callout.weight(.medium))
  }
}

struct QuorumRunTeam: View {
  let run: [String: Any]
  var body: some View {
    let team = run["team"] as? [String: Any] ?? [:]
    let agents = run["agents"] as? [String: [String: Any]] ?? [:]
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
          QuorumMemberMark(id: id, seat: agents[id], size: 30)
          VStack(alignment: .leading, spacing: 2) {
            Text(agentFloorLabel(id, agents: agents)).bold().lineLimit(1)
            Text((planner == id ? "Planner · " : "") + (builder ? "Lead" : "Reviewer"))
              .foregroundStyle(.secondary).font(.caption)
          }
          Spacer()
        }.padding(10).background((builder ? Color.indigo : Color.teal).opacity(0.10), in: RoundedRectangle(cornerRadius: 12))
      }
    }
  }
}

@MainActor
struct QuorumTraceDetail: View {
  let run: [String: Any]
  @Binding var showCalls: Bool
  @Binding var selectedStage: String
  @State private var member = ""
  @State private var round = 0
  @State private var query = ""
  @State private var guestOnly = false

  private var events: [[String: Any]] {
    run["collaboration_events"] as? [[String: Any]] ?? run["events"] as? [[String: Any]] ?? []
  }
  private var isSuperagentOS: Bool { string(run, "execution_target") == "superagentos" }
  private var matching: [Int] {
    let search = query.trimmingCharacters(in: .whitespacesAndNewlines)
    let calls = ["agent_call", "build_call", "request", "response"]
    let guestActions = Set(["saos_push", "saos_exec", "saos_trace", "checkpoint", "pull_diff", "ephemeral_create", "ephemeral_destroy"])
    let rows = events
    return rows.indices.filter { i in
      let item = rows[i]
      if guestOnly && !guestActions.contains(string(item, "action")) { return false }
      if !member.isEmpty && member != string(item, "member") { return false }
      if !selectedStage.isEmpty && selectedStage != string(item, "stage") { return false }
      if round > 0, (item["round"] as? Int) != round { return false }
      if !search.isEmpty { return pretty(item).localizedCaseInsensitiveContains(search) }
      return showCalls || !calls.contains(string(item, "action"))
    }
  }

  private var agentsMap: [String: [String: Any]] {
    run["agents"] as? [String: [String: Any]] ?? [:]
  }

  private var activity: some View {
    let stages = Set(events.map { string($0, "stage") }.filter { !$0.isEmpty }).sorted()
    let members = Set(events.map { string($0, "member") }.filter { !$0.isEmpty }).sorted()
    let rounds = Set(events.compactMap { $0["round"] as? Int }.filter { $0 > 0 }).sorted()
    let indices = matching
    let agents = agentsMap
    return VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Activity").font(.headline)
        Text("\(indices.count) of \(events.count)").monospacedDigit().foregroundStyle(.secondary)
        Spacer()
        if isSuperagentOS {
          Toggle("Guest VM events only", isOn: $guestOnly)
        }
        Toggle("Include calls", isOn: $showCalls)
      }
      TextField("Search prompts, findings, files, guest runs and check output", text: $query)
        .textFieldStyle(.roundedBorder)
      HStack {
        Picker("Agent", selection: $member) {
          Text("All").tag("")
          ForEach(members, id: \.self) { Text(agentFloorLabel($0, agents: agents)).tag($0) }
        }
        Picker("Stage", selection: $selectedStage) {
          Text("All").tag("")
          ForEach(stages, id: \.self) { Text($0.capitalized).tag($0) }
        }
        Picker("Round", selection: $round) {
          Text("All").tag(0)
          ForEach(rounds, id: \.self) { Text(String($0)).tag($0) }
        }
        Button("Clear") { member = ""; selectedStage = ""; round = 0; query = ""; guestOnly = false }
      }
      if indices.isEmpty { Text("No matching activity").foregroundStyle(.secondary) }
      LazyVStack(alignment: .leading, spacing: 8) {
        ForEach(indices, id: \.self) { i in QuorumEventRow(event: events[i], agents: agents) }
      }
    }
  }

  var body: some View {
    let team = run["team"] as? [String: Any] ?? [:]
    let planner = team["planner_calls"] as? Int ?? 0
    let stages = run["stages"] as? [[String: Any]] ?? []
    let repairs = run["repair_history"] as? [[[String: Any]]] ?? []
    let calls = (run["provider_calls"] as? Int ?? 0) + planner
    let cap = (run["max_provider_calls"] as? Int ?? 0) + planner
    VStack(alignment: .leading, spacing: 14) {
      Text(string(run, "task")).font(.title3.bold()).textSelection(.enabled)
      QuorumCollaborationBoard(run: run, showFeed: false)
      if string(run,"status") != "running" { QuorumOutcome(run: run) }
      HStack {
        Label(string(run, "status").capitalized, systemImage: "circle.dotted")
        Spacer()
        Text("\(calls)/\(cap) calls · \(planner) planning · \(repairs.count) repairs").monospacedDigit()
      }
      if !string(team, "reason").isEmpty { Text(string(team, "reason")).foregroundStyle(.secondary) }
      if !string(run, "reason").isEmpty { Text(QuorumReviewStatus.message(for: run)).textSelection(.enabled) }
      if run["evidence_stale"] as? Bool == true { Text("Evidence changed. Run fresh checks.").foregroundStyle(.orange) }
      if !events.isEmpty {
        activity
        Divider()
      }
      ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
        VStack(alignment: .leading, spacing: 9) {
          HStack {
            Text(string(stage, "id").capitalized).font(.headline)
            Spacer()
            Text(string(stage, "status").capitalized).foregroundStyle(.secondary)
          }
          WorkflowRoundDetails(
            stage: stage,
            evidenceStale: run["evidence_stale"] as? Bool == true,
            agents: agentsMap
          )
          if !string(stage, "artifact").isEmpty {
            let artifact = string(stage, "artifact")
            let isBuild = string(stage, "kind") == "build"
            DisclosureGroup(string(stage, "phase") == "plan" ? "Shared plan" : "Stage output") {
              if isBuild {
                ResponseCodeBlock(language: "diff", code: artifact)
                  .padding(.top, 6)
              } else {
                ResponseDocument(text: artifact)
                  .padding(.top, 6)
              }
            }
          }
        }.padding(14).outlinedSurface(radius: 12)
      }
      ForEach(Array(repairs.enumerated()), id: \.offset) { index, attempt in
        DisclosureGroup("Before repair \(index + 1)") {
          ForEach(Array(attempt.enumerated()), id: \.offset) { _, stage in
            Text(string(stage,"reason"))
            WorkflowRoundDetails(stage: stage, evidenceStale: true, agents: agentsMap)
          }
        }
      }
      if let findings = run["finding_ledger"] as? [[String: Any]], !findings.isEmpty {
        WorkflowFindings(items: findings)
      }
      Text(string(run,"run_id")).textSelection(.enabled).font(.caption.monospaced()).foregroundStyle(.secondary)
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
}

@MainActor
struct QuorumEventRow: View {
  let event: [String: Any]
  var compact = false
  var agents: [String: [String: Any]] = [:]

  var body: some View {
    let member = string(event, "member")
    let action = string(event, "action")
    let verdict = string(event, "vote", string(event, "verdict")).capitalized
    let draft = string(event, "draft")
    let detail = string(event, "detail")
    let diff = string(event, "diff")
    VStack(alignment: .leading, spacing: 5) {
      HStack {
        Text(String(string(event, "time").dropFirst(11).prefix(8)) + " UTC")
          .font(.caption.monospaced()).foregroundStyle(.secondary)
        if !member.isEmpty {
          QuorumMemberMark(id: member, seat: agents[member], size: 18)
          Text(agentFloorLabel(member, agents: agents)).bold()
        }
        Text(string(event, "stage").capitalized + " · " + action.replacingOccurrences(of: "_", with: " "))
        if !draft.isEmpty { Text("on " + agentFloorLabel(draft, agents: agents) + "’s draft") }
        Spacer()
        if let number = event["round"] as? Int, number > 0 {
          Text("R\(number)").font(.caption.monospaced()).foregroundStyle(.secondary)
        }
        Text(verdict).font(.caption.bold())
          .foregroundStyle(["Approve", "Passed"].contains(verdict) ? Color.teal : Color.orange)
      }
      if action == "finding" {
        Text(string(event, "severity").capitalized + " · " + string(event, "location"))
          .font(.caption.monospaced()).foregroundStyle(.orange)
      }
      if !detail.isEmpty {
        Text(detail).font(.callout).textSelection(.enabled).foregroundStyle(.secondary)
          .lineLimit(compact ? 3 : nil)
      }
      if !diff.isEmpty {
        DisclosureGroup("Round diff · \((event["files_changed"] as? [String])?.count ?? 0) files") {
          ResponseCodeBlock(language: "diff", code: diff)
            .padding(.top, 6)
        }
      }
      if !compact {
        DisclosureGroup("Inspect " + action.replacingOccurrences(of: "_", with: " ")) {
          QuorumEventDetails(event: event)
        }
      }
      Divider()
    }
  }
}

@MainActor
private struct QuorumEventDetails: View {
  let event: [String: Any]
  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      ForEach(["prompt", "response", "local_edit_exchange", "stdout", "stderr", "receipt", "trace", "verification"], id: \.self) { key in
        if let value = event[key], !pretty(value).isEmpty {
          Text(key.capitalized).bold()
          Text(pretty(value)).font(.callout.monospaced()).textSelection(.enabled)
        }
      }
      DisclosureGroup("Event JSON") {
        Text(pretty(event)).font(.caption.monospaced()).textSelection(.enabled)
      }
    }.frame(maxWidth: .infinity, alignment: .leading).padding(8)
  }
}
