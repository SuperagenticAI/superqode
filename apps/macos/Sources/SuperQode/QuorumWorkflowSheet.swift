import AppKit
import SwiftUI

/// Automated Plan -> Build -> Verify -> Release workflow over native subscription CLIs.
@MainActor
struct QuorumWorkflowSheet: View {
  @EnvironmentObject var app: Workspace
  @State private var localSeats: [[String: Any]] = []
  @State private var target = QuorumTarget()
  @State private var agentOptions = QuorumAgentOptions()
  private var optionMembers: [String] {
    var ids = [builder] + selectedReviewers
    if onExhaustion == "chair_resolve", !chair.isEmpty, !ids.contains(chair) { ids.append(chair) }
    return ids
  }
  @State private var previewTask: Task<Void, Never>?
  @State private var localLead = "codex"
  @State private var localReviewers: [String] = []
  @State private var localPhases: Set<String> = []
  @State private var localChecksOnly = false
  private var seats: [[String: Any]] {
    guard target.guest else { return localSeats }
    return [("codex", "OpenAI"), ("grok", "xAI"), ("antigravity", "Google"),
            ("claude", "Anthropic"), ("superqode", "SuperQode")].map { id, family in
      ["id": id, "family": family, "available": true, "builder": true,
       "name": id == "superqode" ? "SuperQode" : id.capitalized] as [String: Any]
    }
  }
  @State private var checksOnly = false
  @State private var automatic = false
  @State private var planning = false
  @State private var formationTask: Task<Void, Never>?
  @State private var preparing = false
  @State private var formationSpent = 0
  @State private var selectionSteps: [[String: Any]] = []
  @State private var editTeam = false
  @State private var excluded: Set<String> = []
  @State private var planner = ""
  @State private var draftBuilder = ""
  @State private var draftReviewers: [String] = []
  @State private var recommendation = ""
  @State private var proposedFor = ""
  @State private var saved = false
  @State private var builder = "codex"
  @State private var selectedReviewers: [String] = ["antigravity"]
  @State private var selectedPhases: Set<String> = ["plan", "build", "verify"]
  @State private var serialReviewers = true
  @State private var policy = "severity-gated"
  @State private var mode = "independent_parallel"
  @State private var onExhaustion = "pause"
  @State private var chair = ""
  @State private var maxRounds = 3
  @State private var maxProviderCalls = 24
  @State private var maxWallSeconds = 1800
  @State private var task = ""
  @State private var preview: [String: Any] = [:]
  @State private var result: [String: Any] = [:]
  @State private var loadingPreview = false
  @State private var running = false
  @State private var runID = ""
  @State private var workflowTask: Task<Void, Never>?
  @State private var progressTask: Task<Void, Never>?
  @State private var liveProgress: [String: Any] = [:]
  @State private var previewKey = ""
  @State private var viewingHistory = false
  @State private var confirmApply = false
  @State private var applying = false
  @State private var factory: [String: Any] = [:]
  @State private var confirmDeleteRun = false
  @State private var error = ""

  private var availableSeatIDs: [String] {
    let ids = seats.filter {
      ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true
    }.map { string($0, "id") }.filter { !$0.isEmpty }
    return ids
  }

  private func isReviewerAllowed(_ id: String) -> Bool {
    if id.hasPrefix("local-write-") || id == "kimi" { return false }
    if let seat = seats.first(where: { string($0, "id") == id }),
       let allowed = seat["reviewer_allowed"] as? Bool {
      return allowed
    }
    return true
  }

  private var builders: [String] {
    availableSeatIDs.filter { id in
      (!id.hasPrefix("local-") || id.hasPrefix("local-write-")) && seats.first(where: { string($0, "id") == id })?["builder"] as? Bool != false
    }
  }

  @State private var privacy: [String: Any] = [:]
  private var networkDenied: Bool { string(privacy, "network") == "deny" }

  private func updatePrivacy(_ value: String? = nil) async {
    let project = app.projectID
    var params = ["project": project]
    if let value { params["network"] = value }
    do {
      let response = try await app.engine.call("quorum.privacy", params) as? [String: Any] ?? [:]
      guard project == app.projectID else { return }
      privacy = response
      if value != nil { await refreshPreview() }
    } catch { self.error = error.localizedDescription }
  }

  private var privacyOptions: some View {
    DisclosureGroup(networkDenied ? "Network off · preview only" : "Privacy · selected providers may receive code") {
      VStack(alignment: .leading, spacing: 6) {
        Toggle("Block network-dependent Quorum work for this project", isOn: Binding(
          get: { networkDenied },
          set: { value in Task { await updatePrivacy(value ? "deny" : "selected") } }
        )).disabled(privacy["locked"] as? Bool == true || planning || running)
        ForEach(Array(previewRoutes.enumerated()), id: \.offset) { _, route in
          Text([seatName(string(route, "id")), string(route, "destination"), string(route, "permission"), string(route, "billing")]
            .filter { !$0.isEmpty }.joined(separator: " · "))
        }
        Text(string(privacy, "notice"))
        Text("Installation does not confirm sign-in or remaining quota.")
        Text("This controls Quorum launches. Local inference alone does not restrict tool or model server traffic.")
        Text(string(privacy, "retention"))
        if target.guest || string(result, "execution_target") == "superagentos" {
          Text("SuperagentOS retains guest spaces and checkpoints separately.")
        }
      }.font(.callout).foregroundStyle(.secondary).padding(.top, 6)
    }
  }

  private func shareSummary() {
    let id = runID
    Task {
      do {
        let value = try await app.engine.call("quorum.workflow.summary", ["project": app.projectID, "run_id": id])
        guard runID == id else { return }
        export("quorum-summary.json", data: try JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys]))
      } catch { self.error = error.localizedDescription }
    }
  }

  private var runPrivacy: some View {
    DisclosureGroup("Privacy and sharing") {
      VStack(alignment: .leading, spacing: 6) {
        let preflight = result["preflight"] as? [String: Any] ?? [:]
        ForEach(Array((preflight["routes"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, row in
          Text([string(row, "id"), string(row, "destination"), string(row, "permission")].joined(separator: " · "))
        }
        Text("The full trace can include task text, code, reviews and test output.").font(.callout)
        Text(string(privacy, "retention"))
        if target.guest || string(result, "execution_target") == "superagentos" {
          Text("SuperagentOS retains guest spaces and checkpoints separately.")
            .font(.callout)
            .foregroundStyle(.secondary)
        }
        Text("Summary includes only status, check flags and counts.").font(.caption)
        Button("Save public summary…") { shareSummary() }
        if !string(result, "locator").isEmpty {
          Text("sq quorum trace " + string(result, "locator")).font(.caption.monospaced()).textSelection(.enabled)
        }
      }.padding(.top, 6)
    }
  }


  private func seatName(_ id: String) -> String {
    string(seats.first { string($0, "id") == id } ?? [:], "name", id.capitalized)
  }

  private var unavailableSeats: [[String: Any]] {
    seats.filter { ($0["available"] as? Bool ?? $0["verified"] as? Bool) != true }
  }

  private var noInstalledSeats: Bool {
    !seats.isEmpty && unavailableSeats.count == seats.count
  }

  private var orderedPhases: [String] {
    ["plan", "build", "verify", "release"].filter { selectedPhases.contains($0) }
  }

  private var configParams: [String: Any] {
    var params: [String: Any] = [
      "project": app.projectID,
      "execution_target": target.guest ? "superagentos" : "local",
      "checks_only": checksOnly && selectedPhases.contains("verify"),
      "challenge": selectedPhases.contains("plan") && mode == "independent_parallel",
      "builder": builder,
      "reviewers": selectedReviewers,
      "phases": orderedPhases,
      "policy": policy,
      "mode": mode,
      "serial_reviewers": serialReviewers,
      "on_exhaustion": onExhaustion,
      "max_rounds": maxRounds,
      "max_provider_calls": max(1, maxProviderCalls - formationSpent),
      "max_wall_seconds": maxWallSeconds,
      "timeout_s": agentOptions.timeout,
      "agent_options": agentOptions.parameters(optionMembers, guest: target.guest),
    ]
    if target.guest { params["superagentos"] = target.parameters }
    if onExhaustion == "chair_resolve" && !chair.isEmpty { params["chair"] = chair }
    return params
  }

  private var configKey: String {
    [target.key, String(checksOnly), builder, selectedReviewers.joined(separator: ","), orderedPhases.joined(separator: ","),
     policy, mode, String(serialReviewers), onExhaustion, chair, String(maxRounds), String(maxProviderCalls - formationSpent), String(maxWallSeconds), agentOptions.key(optionMembers, guest: target.guest), app.projectID]
      .joined(separator: "|")
  }

  private var configValid: Bool {
    guard target.valid else { return false }
    guard !automatic || (!planning && proposedFor == proposalKey && !recommendation.isEmpty) else { return false }
    guard !app.projectID.isEmpty, builders.contains(builder), !selectedReviewers.isEmpty,
      selectedReviewers.allSatisfy({ availableSeatIDs.contains($0) && isReviewerAllowed($0) }),
      !orderedPhases.isEmpty, !selectedReviewers.contains(builder)
    else { return false }
    if builder == "kimi" && orderedPhases.contains(where: { $0 != "build" }) { return false }
    if selectedPhases.contains("release") && selectedReviewers.count < 2 { return false }
    if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" { return false }
    if onExhaustion == "chair_resolve" && (chair.isEmpty || !isReviewerAllowed(chair)) { return false }
    return true
  }

  private var previewRoutes: [[String: Any]] { preview["routes"] as? [[String: Any]] ?? [] }
  private var missingRoutes: [[String: Any]] { previewRoutes.filter { $0["available"] as? Bool != true } }

  private var blockers: [String] { preview["blockers"] as? [String] ?? [] }

  private var canRun: Bool {
    !networkDenied && maxProviderCalls > formationSpent && app.connected && !task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && configValid
      && !running && !noInstalledSeats && previewKey == configKey && missingRoutes.isEmpty && blockers.isEmpty
      && (preview["requires_apply"] as? Bool != true || !string(preview, "base_commit").isEmpty)
      && preview["budget_sufficient"] as? Bool == true && !loadingPreview && !applying
  }

  private func phaseButton(_ phase: String, _ title: String) -> some View {
    let selected = selectedPhases.contains(phase)
    return Button {
      if selected { selectedPhases.remove(phase) } else { selectedPhases.insert(phase) }
    } label: {
      HStack(spacing: 5) {
        Image(systemName: selected ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(selected ? Color.teal : Color.secondary)
        Text(title).font(.system(size: 15, weight: .semibold))
      }
        .padding(.horizontal, 14).padding(.vertical, 9)
        .background(selected ? Color.teal.opacity(0.12) : Color.primary.opacity(0.04),
                    in: RoundedRectangle(cornerRadius: 7))
        .overlay(RoundedRectangle(cornerRadius: 7)
          .strokeBorder(selected ? Color.teal.opacity(0.55) : Color.primary.opacity(0.12), lineWidth: 1))
    }
    .buttonStyle(.plain)
    .accessibilityAddTraits(selected ? .isSelected : [])
    .disabled(running)
  }

  private func switchTarget(_ guest: Bool) {
    error = ""
    recommendation = ""
    chair = ""
    planner = ""
    automatic = false
    if guest {
      localLead = builder
      localReviewers = selectedReviewers
      localPhases = selectedPhases
      localChecksOnly = checksOnly
      serialReviewers = false
      target.regenerateSpace(projectPath: string(app.project, "path"))
      let savedTeam = UserDefaults.standard.dictionary(forKey: presetKey)
      builder = savedTeam?["lead"] as? String ?? "codex"
      selectedReviewers = savedTeam?["reviewers"] as? [String] ?? ["grok", "antigravity"]
      if let phases = savedTeam?["phases"] as? [String] {
        selectedPhases = Set(phases)
        checksOnly = savedTeam?["checks"] as? Bool ?? false
      }
    } else {
      target.connected = false
      serialReviewers = true
      builder = localLead
      selectedReviewers = localReviewers
      selectedPhases = localPhases
      checksOnly = localChecksOnly
    }
  }

  private func toggleReviewer(_ id: String) {
    if selectedReviewers.contains(id) {
      selectedReviewers.removeAll { $0 == id }
    } else {
      selectedReviewers.append(id)
    }
  }

  private func load(resetBuilder: Bool = true) async {
    guard app.connected, !app.projectID.isEmpty else { return }
    guard !target.guest else { return }
    error = ""
    do {
      let routeRes = try await app.engine.call("quorum.routes", ["include_local": true, "all_agents": true]) as? [String: Any] ?? [:]
      localSeats = routeRes["seats"] as? [[String: Any]] ?? []
      guard !target.guest else { return }
      let preferred = app.harness.isEmpty ? app.provider : app.harness
      if resetBuilder && !preferred.isEmpty && preferred != builder { builder = preferred }
      if resetBuilder, let preset = UserDefaults.standard.dictionary(forKey: presetKey),
         let lead = preset["lead"] as? String, let reviewers = preset["reviewers"] as? [String],
         let phases = preset["phases"] as? [String] {
        builder = lead
        selectedReviewers = reviewers
        selectedPhases = Set(phases)
        checksOnly = preset["checks"] as? Bool ?? false
        if !builders.contains(lead) || !reviewers.allSatisfy(availableSeatIDs.contains) {
          editTeam = true
          error = "A saved agent is unavailable. Choose a replacement or refresh your agents."
        }
        return
      }
      if !resetBuilder { return }
      let available = builders
      if !available.contains(builder), let first = available.first { builder = first }
      let candidates = availableSeatIDs.filter { $0 != builder && !$0.hasPrefix("local-write-") }
      selectedReviewers = selectedReviewers.filter { availableSeatIDs.contains($0) && $0 != builder }
      if selectedReviewers.isEmpty {
        selectedReviewers = Array(candidates.prefix(1))
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func refreshPreview() async {
    let key = configKey
    previewKey = ""
    preview = [:]
    loadingPreview = false
    guard !viewingHistory, !running, app.connected, configValid else { return }
    loadingPreview = true
    defer { if key == configKey { loadingPreview = false } }
    do {
      let response = try await app.engine.call("quorum.workflow.preview", configParams, timeout: .seconds(180))
      guard !Task.isCancelled, key == configKey else { return }
      preview = response as? [String: Any] ?? [:]
      if target.guest, let info = preview["superagentos"] as? [String: Any],
         let power = info["power"] as? String,
         let index = target.machines.firstIndex(where: { $0.id == target.machine }) {
        target.machines[index].power = power
      }
      previewKey = key
      error = ""
    } catch {
      if !Task.isCancelled, key == configKey { self.error = error.localizedDescription }
    }
  }

  private func reopen(_ id: String) async {
    let project = app.projectID
    viewingHistory = true
    runID = id
    do {
      let state = try await app.engine.call("quorum.workflow.status", [
        "project": project, "run_id": id
      ]) as? [String: Any] ?? [:]
      guard project == app.projectID, runID == id else { return }
      runID = string(state, "run_id", id)
      result = state
      running = state["running"] as? Bool == true
      if running { progressTask = Task { await pollProgress(id: runID, project: project) } }
    } catch { self.error = error.localizedDescription }
  }

  private func applyCandidate() {
    let id = runID
    let project = app.projectID
    let digest = string(result, "candidate_digest")
    applying = true
    Task {
      defer { applying = false }
      do {
        let response = try await app.engine.call("quorum.workflow.apply", [
          "project": project, "run_id": id, "candidate_digest": digest
        ]) as? [String: Any] ?? [:]
        guard id == runID, project == app.projectID else { return }
        result = response
        error = ""
      } catch {
        guard id == runID, project == app.projectID else { return }
        self.error = error.localizedDescription
        // Never replay an ambiguous Apply. Inspect the persisted receipt.
        if let state = try? await app.engine.call("quorum.workflow.status", [
          "project": project, "run_id": id
        ]) as? [String: Any], id == runID, project == app.projectID {
          result = state
        }
      }
    }
  }

  private func export(_ name: String, data: Data) {
    let panel = NSSavePanel()
    panel.nameFieldStringValue = name
    guard panel.runModal() == .OK, let url = panel.url else { return }
    do { try data.write(to: url, options: .atomic) }
    catch { self.error = error.localizedDescription }
  }

  @ViewBuilder private var evidence: some View {
    let config = result["config"] as? [String: Any] ?? [:]
    let stages = config["stages"] as? [[String: Any]] ?? []
    let build = stages.first { string($0, "kind") == "build" }
    let repairs = result["repair_history"] as? [[[String: Any]]] ?? []
    let verified = result["verified"] as? Bool == true
    Text(string(result, "task")).font(.headline).textSelection(.enabled)
    QuorumCollaborationBoard(run: result)
    runPrivacy
    if let roster = result["team"] as? [String: Any], !string(roster, "reason").isEmpty {
      DisclosureGroup("Why this team?") { Text(string(roster, "reason")).textSelection(.enabled) }
    }
    if !running {
      QuorumOutcome(run: result)
      if stages.contains(where: { string($0, "phase") == "release" }) {
        Text(result["release_ready"] as? Bool == true ? "Release ready" : "Release not cleared")
      }
    }
    if !string(result, "candidate_digest").isEmpty {
      Text("Candidate \(string(result, "candidate_digest").prefix(19)) · \(Int(result["elapsed_seconds"] as? Double ?? 0))s active")
        .font(.callout.monospacedDigit()).foregroundStyle(.secondary).textSelection(.enabled)
    }
    WorkflowFindings(items: result["finding_ledger"] as? [[String: Any]] ?? [])
    ForEach(Array(repairs.enumerated()), id: \.offset) { index, previous in
      DisclosureGroup("Repair \(index + 1)") {
        ForEach(Array(previous.enumerated()), id: \.offset) { _, stage in
          Text(string(stage, "reason"))
          WorkflowRoundDetails(stage: stage)
        }
      }
    }
    if !running && result["writer_pending"] as? Bool == true {
      Text("The writer stopped without a confirmed result. Inspect the worktree and start a fresh review.").foregroundStyle(.orange)
    }
    if !running && !config.isEmpty {
      HStack {
        Button("Export workflow…") {
          do { export("workflow.json", data: try JSONSerialization.data(withJSONObject: config, options: [.prettyPrinted, .sortedKeys])) }
          catch { self.error = error.localizedDescription }
        }
        if let build, result["reviewed"] as? Bool == true,
           !(build["reviewers"] as? [String] ?? []).contains(where: { $0.hasPrefix("local-") }) {
          Button("Preview as Factory") {
            let id = runID
            Task {
              do {
                let value = try await app.engine.call("quorum.factory.preview", [
                  "project": app.projectID, "run_id": id
                ]) as? [String: Any] ?? [:]
                if id == runID { factory = value }
              } catch { self.error = error.localizedDescription }
            }
          }
        }
        if !verified {
          Button("SuperGauge checks") { app.showQuorumWorkflow = false; app.openTools("gauge") }
        }
      }
      if stages.contains(where: { string($0, "phase") == "release" }) {
        Button("Review SuperClaw reports") { app.showQuorumWorkflow = false; app.section = "SuperClaw" }
          .help("Imported reports are for inspection. They do not verify this candidate.")
      }
      if !factory.isEmpty {
        ForEach(factory["omissions"] as? [String] ?? [], id: \.self) { note in
          Text(note).foregroundStyle(.secondary)
        }
        DisclosureGroup("Generated Factory YAML") {
          ScrollView([.horizontal, .vertical]) {
            Text(string(factory, "yaml")).font(.body.monospaced()).textSelection(.enabled)
          }.frame(height: 180)
        }
        DisclosureGroup("Definition changes") {
          ScrollView([.horizontal, .vertical]) {
            Text(string(factory, "diff")).font(.body.monospaced()).textSelection(.enabled)
          }.frame(height: 180)
        }
        Button("Save Factory definition…") {
          export("factory.yaml", data: Data(string(factory, "yaml").utf8))
        }
      }
    }
  }

  private func startWorkflow() {
    guard canRun else { return }
    let id = "wfr-" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12)
    runID = id
    running = true
    result = [:]
    factory = [:]
    liveProgress = [:]
    error = ""
    workflowTask?.cancel()
    progressTask?.cancel()
    let project = app.projectID
    var params = configParams
    params["project"] = project
    params["team"] = ["selection": automatic ? (planner.isEmpty ? "local" : "recursive") : "manual",
                      "planner": automatic ? planner : "", "planner_calls": formationSpent, "selection_steps": automatic ? selectionSteps : [],
                      "builder": builder, "reviewers": selectedReviewers, "reason": recommendation] as [String: Any]
    params["task"] = task.trimmingCharacters(in: .whitespacesAndNewlines)
    params["run_id"] = id
    progressTask = Task { await pollProgress(id: id, project: project) }
    workflowTask = Task {
      defer {
        if runID == id {
          running = false
          progressTask?.cancel()
          liveProgress = [:]
        }
      }
      do {
        let response = try await app.engine.call(
          "quorum.workflow.run", params, timeout: .seconds(7320)) as? [String: Any] ?? [:]
        guard !Task.isCancelled, runID == id else { return }
        if response.isEmpty {
          self.error = "Quorum workflow returned an empty result. The engine may have stopped mid-run; check engine status and resume or retry."
          return
        }
        result = response
      } catch is CancellationError {
        return
      } catch {
        guard runID == id else { return }
        self.error = error.localizedDescription
      }
    }
  }

  private var teamCalls: Int {
    (result["team"] as? [String: Any])?["planner_calls"] as? Int ?? formationSpent
  }

  private var progressLabel: String {
    let step = string(liveProgress, "step")
    let stage = string(liveProgress, "stage")
    let member = string(liveProgress, "member").capitalized
    let calls = liveProgress["provider_calls"] as? Int ?? 0
    let maxCalls = liveProgress["max_provider_calls"] as? Int ?? 0
    let budget = maxCalls > 0 ? " · \(calls + teamCalls)/\(maxCalls + teamCalls) calls" : ""
    switch step {
    case "stage_start":
      return "Starting \(stage.uppercased()) stage\(budget)…"
    case "agent_call":
      let label = string(liveProgress, "activity")
      let activity = label.hasPrefix("propose") ? "independent proposal" :
        label.hasPrefix("grade_") ? "grading the other draft" :
        label.hasPrefix("vote_") ? "voting on the shared plan" :
        label.hasPrefix("challenge") ? "peer challenge" :
        label.hasPrefix("synthesize") ? "combining proposals" : "review"
      return "\(stage.uppercased()): \(member) working\(activity.isEmpty ? "" : " (\(activity))")\(budget)…"
    case "build_call":
      return "\(stage.uppercased()): \(member) building the candidate\(budget)…"
    case "build_review":
      let round = liveProgress["round"] as? Int ?? 0
      let ballots = liveProgress["ballots"] as? [[String: Any]] ?? []
      let members = liveProgress["members"] as? [String] ?? []
      if !members.isEmpty {
        return "\(stage.uppercased()) review round \(round): \(ballots.count)/\(members.count) ballots\(budget)…"
      }
      return "\(stage.uppercased()): reviewing build candidate\(budget)…"
    default:
      return "Running workflow \(runID.isEmpty ? "…" : runID)…"
    }
  }

  private func pollProgress(id: String, project: String) async {
    while !Task.isCancelled && runID == id {
      if let state = try? await app.engine.call("quorum.workflow.status", [
        "project": project, "run_id": id,
      ]) as? [String: Any], !state.isEmpty {
        // Never overwrite the final RPC result with a stale in-flight snapshot.
        guard running, runID == id else { return }
        if (state["revision"] as? Int ?? 0) < (result["revision"] as? Int ?? 0) { try? await Task.sleep(for: .seconds(2)); continue }
        result = state
        if viewingHistory && state["running"] as? Bool == false {
          running = false
          return
        }
        if let prog = state["progress"] as? [String: Any], !prog.isEmpty {
          liveProgress = prog
        }
      }
      do { try await Task.sleep(for: .seconds(2)) } catch { return }
    }
  }

  private func deleteRun() {
    let id = string(result, "run_id", runID)
    guard !id.isEmpty, app.connected else { return }
    let project = app.projectID
    Task {
      do {
        _ = try await app.engine.call("quorum.workflow.delete", ["project": project, "run_id": id])
        result = [:]
        liveProgress = [:]
        runID = ""
        if viewingHistory { app.showQuorumWorkflow = false }
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  private func cancelWorkflow() {
    let id = runID
    let project = app.projectID
    guard !id.isEmpty, app.connected else { return }
    Task {
      do {
        _ = try await app.engine.call("quorum.workflow.cancel", [
          "project": project, "run_id": id
        ])
      } catch { self.error = error.localizedDescription }
    }
  }

  private var resumableStatus: Bool {
    let status = string(result, "status")
    // "running" here means an interrupted run (e.g. the engine crashed or the app
    // restarted mid-run); the service rejects resumes of genuinely active runs.
    return result["writer_pending"] as? Bool != true && (status == "paused" || status == "failed" || status == "running") && !runID.isEmpty
  }

  private func resumeWorkflow() {
    guard app.connected, resumableStatus, !running else { return }
    let id = runID
    running = true
    error = ""
    liveProgress = [:]
    workflowTask?.cancel()
    progressTask?.cancel()
    let project = app.projectID
    progressTask = Task { await pollProgress(id: id, project: project) }
    workflowTask = Task {
      defer {
        if runID == id {
          running = false
          progressTask?.cancel()
          liveProgress = [:]
        }
      }
      do {
        let response = try await app.engine.call(
          "quorum.workflow.resume", ["project": project, "run_id": id],
          timeout: .seconds(7320)) as? [String: Any] ?? [:]
        guard !Task.isCancelled, runID == id else { return }
        if response.isEmpty {
          self.error = "Quorum workflow resume returned an empty result. Check engine status and try again."
          return
        }
        result = response
      } catch is CancellationError {
        return
      } catch {
        guard runID == id else { return }
        self.error = error.localizedDescription
      }
    }
  }

  private var pool: [String] { availableSeatIDs.filter { !excluded.contains($0) } }
  private var proposalKey: String { [app.projectID, task, planner, orderedPhases.joined(), pool.joined(separator: ",")].joined(separator: "|") }
  private var presetKey: String { (target.guest ? "quorum.guest." : "quorum.manual.") + app.projectID }
  private var needsTeam: Bool { automatic && (proposedFor != proposalKey || recommendation.isEmpty) }
  private var canForm: Bool {
    app.connected && !task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
    !networkDenied && !orderedPhases.isEmpty && pool.count >= (selectedPhases.contains("release") ? 3 : 2) &&
    pool.contains(where: builders.contains) && !planning && !preparing && !running &&
    maxProviderCalls - formationSpent > (planner.isEmpty ? 0 : 3)
  }

  private func formAndPreview(start: Bool) {
    guard canForm else { return }
    preparing = true
    formationTask = Task {
      defer { preparing = false }
      await suggest(start: start)
    }
  }

  private func suggest(start: Bool = false) async {
    let key = proposalKey
    planning = true
    error = ""
    recommendation = ""
    defer { planning = false }
    do {
      let params: [String: Any] = ["project": app.projectID, "task": task, "allowed": pool,
                                  "phases": orderedPhases, "planner": planner,
                                  "max_calls": maxProviderCalls - formationSpent, "report_usage": true,
                                  "checks_only": checksOnly && selectedPhases.contains("verify")]
      let response = try await app.engine.call("quorum.workflow.form", params, timeout: .seconds(130)) as? [String: Any] ?? [:]
      guard !Task.isCancelled else { return }
      guard let attempted = response["planner_calls"] as? Int else {
        throw EngineError(message: "Could not confirm team selection.")
      }
      formationSpent += attempted
      if let failure = response["formation_error"] as? String {
        error = failure
        if attempted > 0 { error += " Team selection used \(attempted) calls." }
        return
      }
      guard automatic, key == proposalKey, let ids = response["reviewers"] as? [String] else { return }
      builder = string(response, "builder")
      selectedReviewers = ids
      selectionSteps = response["selection_steps"] as? [[String: Any]] ?? []
      recommendation = string(response, "reason")
      proposedFor = key
      planning = false
      await refreshPreview()
      if start && !Task.isCancelled && key == proposalKey {
        if canRun { startWorkflow() }
        else if error.isEmpty { error = "Team selected. Resolve the checks below before starting." }
      }
    } catch {
      if !Task.isCancelled {
        if !planner.isEmpty && planning {
          formationSpent += 3
          self.error = error.localizedDescription + " Reserved three calls from the limit because usage could not be confirmed."
        } else { self.error = error.localizedDescription }
      }
    }
  }

  private func member(_ id: String, _ role: String) -> some View {
    VStack(alignment: .leading, spacing: 7) {
      HStack(spacing: 9) {
        QuorumMemberMark(id: id, seat: seats.first { string($0, "id") == id }, size: 30)
        VStack(alignment: .leading, spacing: 2) {
          Text(seatName(id)).font(.system(size: 16, weight: .semibold)).lineLimit(2)
          Text(role + " · " + string(seats.first { string($0,"id") == id } ?? [:], "family", "unknown") + (target.guest ? " · SuperagentOS" : " · This Mac"))
            .font(.system(size: 14)).foregroundStyle(.secondary).lineLimit(2)
        }
        if running && string(liveProgress, "member") == id {
          ProgressView().controlSize(.small)
        } else if !availableSeatIDs.contains(id) {
          Image(systemName: "exclamationmark.circle").foregroundStyle(.orange)
        }
        Spacer()
      }
      if !running && !viewingHistory {
        QuorumReasoningPicker(options: $agentOptions, id: id, guest: target.guest)
          .disabled(planning || preparing)
      }
    }.padding(10)
      .background((role == "Reviewer" ? Color.teal : Color.indigo).opacity(0.11), in: RoundedRectangle(cornerRadius: 10))
  }

  @ViewBuilder private var team: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Team").font(.title3.weight(.semibold))
        Spacer()
        Picker("Team selection", selection: $automatic) {
          Text("Manual").tag(false)
          Text("Automatic").tag(true)
        }.labelsHidden().pickerStyle(.segmented).controlSize(.large).frame(width: 264).disabled(planning || target.guest)
          .onChange(of: automatic) { _, value in
            if value { draftBuilder = builder; draftReviewers = selectedReviewers }
            else if !target.guest { builder = draftBuilder; selectedReviewers = draftReviewers }
            recommendation = ""
            error = ""
            Task { await refreshPreview() }
          }
      }
      if availableSeatIDs.count >= 2 && !builders.isEmpty {
        if automatic {
          Picker("Choose the team with", selection: $planner) {
            Text("Local rules · no planning calls").tag("")
            ForEach(seats.filter { $0["read_only_enforced"] as? Bool == true && pool.contains(string($0, "id")) && builders.contains(string($0, "id")) }.map { string($0, "id") }, id: \.self) { id in
              Label("Recursive · " + seatName(id), systemImage: "person.2").tag(id)
            }
          }
          DisclosureGroup("Eligible agents · \(pool.count)") {
            ForEach(availableSeatIDs, id: \.self) { id in
              Toggle(isOn: Binding(get: { !excluded.contains(id) }, set: { included in
                if included { excluded.remove(id) } else { excluded.insert(id); if planner == id { planner = "" } }
              })) {
                HStack {
                  QuorumMemberMark(id: id, seat: seats.first { string($0, "id") == id }, size: 20)
                  Text(seatName(id))
                }
              }
            }
          }
          if !planner.isEmpty {
            HStack {
              QuorumMemberMark(id: planner, seat: seats.first { string($0, "id") == planner }, size: 25)
              Text(seatName(planner) + " selects from eligible agents using your goal and top-level file names. Up to 3 calls from your budget.").foregroundStyle(.secondary)
            }
          }
          if needsTeam {
            Text("Starting lets the chosen team work on your project. Vendor usage applies.").font(.callout).foregroundStyle(.secondary)
            if pool.count < (selectedPhases.contains("release") ? 3 : 2) {
              Text("Include enough agents for a lead and independent review.").foregroundStyle(.orange)
            } else if !planner.isEmpty && maxProviderCalls - formationSpent <= 3 {
              Text("Increase the call limit or choose local rules.").foregroundStyle(.orange)
            }
          }
          if proposedFor == proposalKey && !recommendation.isEmpty {
            Text(recommendation).foregroundStyle(.secondary)
            teamSummary
            Button("Edit this team") { editTeam = true; draftBuilder = builder; draftReviewers = selectedReviewers; automatic = false }
          }
        } else {
          teamSummary
          DisclosureGroup("Edit team", isExpanded: $editTeam) {
            VStack(alignment: .leading, spacing: 10) {
              Picker(selectedPhases.contains("build") ? "Builder" : "Lead", selection: $builder) {
                ForEach(builders, id: \.self) { id in Text(seatName(id)).tag(id) }
              }.onChange(of: builder) { old, new in
                guard !automatic else { return }
                if let i = selectedReviewers.firstIndex(of: new) {
                  if !isReviewerAllowed(old) {
                    selectedReviewers.remove(at: i)
                  } else {
                    selectedReviewers[i] = old
                  }
                }
                selectedReviewers.removeAll { !isReviewerAllowed($0) }
                if chair == new { chair = "" }
              }
              ForEach(selectedReviewers.filter { !availableSeatIDs.contains($0) }, id: \.self) { id in
                Button("Remove unavailable reviewer · " + seatName(id)) { toggleReviewer(id) }
              }
              Text("Reviewers").font(.subheadline.bold())
              ForEach(availableSeatIDs.filter { $0 != builder && isReviewerAllowed($0) }, id: \.self) { id in
                Toggle(isOn: Binding(get: { selectedReviewers.contains(id) }, set: { _ in toggleReviewer(id) })) {
                  HStack {
                    QuorumMemberMark(id: id, seat: seats.first { string($0, "id") == id }, size: 20)
                    Text(seatName(id))
                  }
                }
              }
              Button(saved ? "Saved for this project" : "Save team and steps") {
                UserDefaults.standard.set(["lead": builder, "reviewers": selectedReviewers, "phases": orderedPhases, "checks": checksOnly] as [String: Any], forKey: presetKey)
                saved = true
              }.disabled(!configValid || saved)
            }.padding(.top, 6)
          }
        }
      }
    }.padding(14).outlinedSurface(radius: 12)
  }

  private var teamSummary: some View {
    let columns = optionMembers.count < 3
      ? Array(repeating: GridItem(.flexible(), spacing: 10, alignment: .topLeading), count: optionMembers.count)
      : [GridItem(.adaptive(minimum: 222), spacing: 10, alignment: .topLeading)]
    return LazyVGrid(columns: columns, alignment: .leading, spacing: 10) {
      ForEach(optionMembers, id: \.self) { id in
        if id == builder {
          member(id, selectedPhases.contains("build") ? "Builder" : "Lead")
        } else {
          member(id, selectedReviewers.contains(id) ? "Reviewer" : "Chair")
        }
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 12) {
        Image(systemName: "person.2.badge.gearshape.fill")
          .font(.title2).foregroundStyle(.teal)
          .frame(width: 40, height: 40).background(.teal.opacity(0.12), in: RoundedRectangle(cornerRadius: 12))
        VStack(alignment: .leading, spacing: 2) {
          HStack(spacing: 8) {
            Text(running ? "Team at work" : result.isEmpty ? "New Quorum task" : "Quorum results")
              .font(.title2.bold())
          }
          Text("Your team works separately. You decide which changes to apply.")
            .font(.body).foregroundStyle(.secondary)
        }
        Spacer()
        Button(running ? "Close and keep running" : "Done") {
          progressTask?.cancel()
          app.showQuorumWorkflow = false
        }
        .keyboardShortcut(.cancelAction)
      }

      ScrollView {
        VStack(alignment: .leading, spacing: 12) {

          if !error.isEmpty {
            Label(error, systemImage: "exclamationmark.triangle.fill")
              .font(.body).foregroundStyle(.orange)
          }

          if running && result.isEmpty {
            Text(task).font(.headline).textSelection(.enabled)
            HStack {
              ProgressView().controlSize(.small)
              Text(progressLabel).foregroundStyle(.secondary)
            }
            if !viewingHistory { teamSummary }
            Text("You can return to this run from Quorum. Changes stay in the review checkout until you apply them.")
              .foregroundStyle(.secondary)
          }
          if !running && !viewingHistory && result.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
              Text("What should the team accomplish?").font(.title3.weight(.semibold))
              WritingField("For example, prevent duplicate orders when checkout is retried.",
                text: $task, size: .goal, label: "Goal")
                .accessibilityIdentifier("quorum.workflow.goal")
                .disabled(running)
            }

            QuorumExecutionTarget(target: $target, routes: previewRoutes,
              members: [builder] + selectedReviewers)
              .disabled(planning)
              .onChange(of: target.guest) { _, guest in switchTarget(guest) }
            team.controlSize(.large).font(.system(size: 14))
            QuorumAgentSettings(options: $agentOptions, members: optionMembers,
              guest: target.guest, wallSeconds: maxWallSeconds)
              .disabled(planning)
            if target.guest && checksOnly && selectedPhases.contains("verify") {
              Text("SuperGauge checks each build before review and tests the approved change again.")
                .font(.caption).foregroundStyle(.secondary)
            }
            if preview["same_family"] as? Bool == true {
              Label("Some models share a family. Independent votes may share blind spots.",systemImage:"person.2").font(.callout).foregroundStyle(.secondary)
            }
            privacyOptions

            VStack(alignment: .leading, spacing: 8) {
              HStack {
                Text("Steps").font(.title3.weight(.semibold))
                Spacer()
                Menu("Templates") {
                  ForEach(QuorumTemplate.allCases) { template in
                    Button(template.rawValue) {
                      selectedPhases = template.phases
                      checksOnly = template.testsOnly
                    }
                  }
                }.controlSize(.large).fixedSize()
              }
              HStack(spacing: 8) {
                phaseButton("plan", "Plan")
                phaseButton("build", "Build")
                phaseButton("verify", checksOnly ? "Test" : "Verify")
                phaseButton("release", "Release check")
                Spacer()
                if loadingPreview { ProgressView().controlSize(.small) }
              }
              if selectedPhases.contains("verify") {
                Toggle("Tests only · skip the extra team assessment", isOn: $checksOnly).toggleStyle(.switch).font(.system(size: 14))
              }
              if selectedPhases.contains("plan") && mode == "independent_parallel" {
                if (preview["plan_voters"] as? [String])?.count == 2 {
                  Label("Each agent grades the other’s draft. Both must approve the shared plan before work continues.", systemImage: "person.2.fill")
                    .font(.callout).foregroundStyle(.secondary)
                } else {
                  Text(selectedReviewers.allSatisfy { $0.hasPrefix("local-") } ? "The lead proposes a plan for local review." : "Agents draft independently and challenge each other’s plans before voting.")
                    .font(.callout).foregroundStyle(.secondary)
                }
              }
              if orderedPhases.isEmpty {
                Label("Choose at least one stage.", systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
              } else if selectedReviewers.isEmpty {
                Text("Select an independent reviewer above.").foregroundStyle(.orange)
              } else if selectedPhases.contains("release") {
                Text("Release reviews readiness. Publishing stays in your hands.").foregroundStyle(.secondary)
              }
              if selectedPhases.contains("release") && selectedReviewers.count < 2 && !automatic {
                Label("Release requires at least two independent reviewers.", systemImage: "exclamationmark.triangle")
                  .font(.callout).foregroundStyle(.orange)
              }
              if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" {
                Label("Choose Pause or Chair resolves for a release review.", systemImage: "exclamationmark.triangle")
                  .font(.callout).foregroundStyle(.orange)
              }

            }
            .padding(12)
            .outlinedSurface(radius: 10)

            VStack(alignment: .leading, spacing: 8) {
              if builders.isEmpty || availableSeatIDs.count < 2 {
                Text("Connect two coding agents to get started. Sign in to a CLI or qualify a reviewer in Local AI.").foregroundStyle(.orange)
                Button("Refresh agents") { Task { await load(resetBuilder: false); await refreshPreview() } }
                  .disabled(loadingPreview)
              }
              if needsTeam {
                Label("Up to \(maxProviderCalls) calls including team selection · \(maxWallSeconds / 60) min workflow limit", systemImage: "clock")
              } else if let minimum = preview["minimum_calls"] as? Int {
                Label("\(minimum + formationSpent)–\(maxProviderCalls) calls · up to \(maxWallSeconds / 60) min · vendor usage applies", systemImage: "clock")
                let base = string(preview, "base_commit")
                if selectedPhases.contains("build") && base.isEmpty {
                  Text("Build needs a committed Git base. Choose Plan alone or commit your starting point.").foregroundStyle(.orange)
                } else {
                  Text("\(URL(fileURLWithPath: string(app.project, "path")).lastPathComponent) · \(string(preview, "base_ref")) \(base.prefix(10))").foregroundStyle(.secondary)
                }
                if minimum + formationSpent > maxProviderCalls {
                  Text("Raise the call limit below or remove a stage or reviewer.").foregroundStyle(.orange)
                }
                if blockers.isEmpty && preview["checks_configured"] as? Bool != true {
                  Text("Automated tests won’t run. Select Verify and configure SuperGauge to include them.").foregroundStyle(.orange)
                }
                if preview["source_dirty"] as? Bool == true {
                  Text("Build starts from the Git base. Pending edits are excluded.").foregroundStyle(.secondary)
                }
              }
              ForEach(blockers, id: \.self) { reason in
                Label(reason, systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
                  .fixedSize(horizontal: false, vertical: true)
              }
              if !missingRoutes.isEmpty || !blockers.isEmpty {
                ForEach(Array(missingRoutes.enumerated()), id: \.offset) { _, route in
                  if !target.guest || (!string(route, "reason").contains("saos setup") && !blockers.contains(string(route, "reason"))) {
                    Text(string(route, "reason")).foregroundStyle(.orange)
                  }
                }
                HStack {
                  Button("Check again") { Task { await load(resetBuilder: false); await refreshPreview() } }
                    .disabled(loadingPreview)
                  if blockers.contains(where: { $0.contains("SuperGauge") || $0.contains("seal") }) {
                    Button("Open SuperGauge") { app.showQuorumWorkflow = false; app.openTools("gauge") }
                  }
                }
              }
              DisclosureGroup("Voting rules and limits") {
                VStack(alignment: .leading, spacing: 10) {
                  if onExhaustion == "chair_resolve" {
                    Picker("Chair", selection: $chair) {
                      Text("Select").tag("")
                      ForEach(builders, id: \.self) { id in Text(seatName(id)).tag(id) }
                    }
                  }
                  if (preview["plan_voters"] as? [String])?.count == 2 {
                    Text("Plan requires both votes, all required criteria and at least 8 of 10 ratings met. A blocker or pending rating pauses progress. The chair can’t override this vote.")
                      .font(.callout).foregroundStyle(.secondary)
                  }
                  Toggle("Run one agent at a time", isOn: $serialReviewers)
                    .help("Keep calls sequential for vendor rate limits. Turn off to allow concurrent independent reviews.")
                  Picker("First round", selection: $mode) {
                    Text("Independent first").tag("independent_parallel")
                    Text("Producer first").tag("producer_first")
                  }.pickerStyle(.menu)
                  Picker("Policy", selection: $policy) {
                    Text("Severity gated").tag("severity-gated")
                    Text("Unanimous").tag("unanimous")
                    Text("Majority").tag("majority")
                  }.pickerStyle(.menu)
                  Picker("On exhaustion", selection: $onExhaustion) {
                    Text("Pause").tag("pause")
                    Text("Chair resolves").tag("chair_resolve")
                    Text("Accept with dissent").tag("accept_with_dissent")
                  }.pickerStyle(.menu)
                }.disabled(running)

                LazyVGrid(columns: [GridItem(.adaptive(minimum: 175))], alignment: .leading) {
                  Stepper("Rounds \(maxRounds)", value: $maxRounds, in: 1...8).font(.body)
                  Stepper("Calls \(maxProviderCalls)", value: $maxProviderCalls, in: 1...100).font(.body)
                  Stepper("Wall \(maxWallSeconds)s", value: $maxWallSeconds, in: 60...7200, step: 60).font(.body)
                }.disabled(running)

              }
              if onExhaustion == "chair_resolve" && chair.isEmpty {
                Label("Choose a chair in Agents to resolve disagreements.", systemImage: "exclamationmark.triangle")
                  .font(.callout).foregroundStyle(.orange)
              }
            }
            .padding(12)
            .outlinedSurface(radius: 10)

          }
          if !result.isEmpty {
            evidence
            let status = string(result, "status", "unknown")
            let stages = result["stages"] as? [[String: Any]] ?? []
            VStack(alignment: .leading, spacing: 8) {
              HStack {
                Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
                  .font(.callout.weight(.semibold))
                  .foregroundStyle(status.hasPrefix("completed") ? .green : status == "paused" ? .orange : .red)
                Text(string(result, "run_id")).font(.body.monospaced()).foregroundStyle(.secondary)
                Spacer()
                Text("\((result["provider_calls"] as? Int ?? 0) + teamCalls)/\((result["max_provider_calls"] as? Int ?? 0) + teamCalls) calls")
                  .font(.body).foregroundStyle(.secondary)
              }
              if !string(result, "reason").isEmpty {
                if status == "failed" || status == "paused" {
                  Label(QuorumReviewStatus.message(for: result), systemImage: "exclamationmark.triangle.fill")
                    .font(.body).foregroundStyle(status == "failed" ? .red : .orange)
                } else {
                  Text(QuorumReviewStatus.message(for: result)).font(.body).foregroundStyle(.secondary)
                }
              }
              ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
                VStack(alignment: .leading, spacing: 3) {
                  HStack(spacing: 6) {
                    Text(string(stage, "id", "stage").uppercased()).font(.body.bold())
                    Text(string(stage, "status")).font(.body).foregroundStyle(.secondary)
                    if !string(stage, "resolution").isEmpty {
                      Text("· " + string(stage, "resolution").replacingOccurrences(of: "_", with: " "))
                        .font(.body).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Text("\((stage["rounds"] as? [[String: Any]] ?? []).count) round(s)")
                      .font(.callout).foregroundStyle(.secondary)
                  }
                  if string(stage, "reason") != string(result, "reason") {
                    Text(string(stage, "reason")).font(.callout).foregroundStyle(.secondary)
                  }
                  if !string(stage, "worktree").isEmpty {
                    Text("Worktree: \(string(stage, "worktree"))")
                      .font(.callout.monospaced()).foregroundStyle(.secondary)
                      .textSelection(.enabled)
                  }
                  if !string(stage, "build_diff_path").isEmpty {
                    Button("Show full patch in Finder") {
                      NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: string(stage, "build_diff_path"))])
                    }.buttonStyle(.bordered)
                  }
                  if let conflicts = stage["conflicting_paths"] as? [String], !conflicts.isEmpty {
                    Text("Blocked paths: \(conflicts.joined(separator: ", "))")
                      .font(.callout).foregroundStyle(.orange)
                  }
                  WorkflowRoundDetails(stage: stage, evidenceStale: result["evidence_stale"] as? Bool == true)
                  if !string(stage, "artifact").isEmpty {
                    DisclosureGroup(string(stage, "kind") == "build" ? "Review proposed changes" : (string(stage, "phase") == "plan" ? "Shared plan" : "Stage artifact")) {
                      Text(string(stage, "artifact"))
                        .font(.callout.monospaced())
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }.font(.callout)
                  }
                }
                .padding(9)
                .outlinedSurface(radius: 8)
              }
            }
            .padding(12)
            .outlinedSurface(radius: 10)
          }
        }
      }

      .disabled(preparing)
      HStack {
        if !runID.isEmpty && !result.isEmpty {
          Button("SuperTrace", systemImage: "waveform.path.ecg") {
            app.showQuorumWorkflow = false
            app.openSessionTrace(runID, source: .quorum)
          }.disabled(applying)
        }
        if running {
          ProgressView().controlSize(.small)
          Text(progressLabel)
            .font(.body).foregroundStyle(.secondary)
            .lineLimit(2)
          Spacer()
          Button("Cancel run", role: .destructive) { cancelWorkflow() }
        } else {
          if result.isEmpty && !runID.isEmpty {
            Button("Check saved run") { Task { await reopen(runID) } }.disabled(!app.connected)
          }
          if !result.isEmpty {
            Button("Delete run", role: .destructive) { confirmDeleteRun = true }
              .buttonStyle(.borderless).font(.body).disabled(applying)
          }
          Spacer()
          if resumableStatus {
            Button("Resume") { resumeWorkflow() }
              .buttonStyle(.bordered)
              .disabled(!app.connected || running)
          }
          if result["can_apply"] as? Bool == true {
            Button("Apply changes…") { confirmApply = true }
              .buttonStyle(.borderedProminent).disabled(applying || !app.connected)
          }
          if !viewingHistory && result.isEmpty {
            if task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
              Text("Enter a goal to get started").font(.callout).foregroundStyle(.secondary)
            }
            if preparing {
              ProgressView().controlSize(.small)
              Text("Choosing agents and checking limits…")
            } else if needsTeam {
              Button("Preview team") { formAndPreview(start: false) }.disabled(!canForm)
              Button("Form team and start") { formAndPreview(start: true) }
                .controlSize(.large).buttonStyle(.borderedProminent).disabled(!canForm)
            } else {
              Button { startWorkflow() } label: {
                Label("Start Quorum", systemImage: "arrow.right.circle.fill")
              }.controlSize(.large).buttonStyle(.borderedProminent).disabled(!canRun)
            }
          } else if !viewingHistory {
            Button("New task") { formationSpent = 0; automatic = false; planner = ""; result = [:]; factory = [:]; runID = ""; error = ""; task = "" }
              .disabled(applying)
          }
        }
      }
    }
    .padding(18)
    .frame(width: min(860, (NSScreen.main?.visibleFrame.width ?? 840) - 80),
           height: min(820, (NSScreen.main?.visibleFrame.height ?? 820) - 100))
    .alert("Delete this workflow run?", isPresented: $confirmDeleteRun) {
      Button("Cancel", role: .cancel) {}
      Button("Delete", role: .destructive) { deleteRun() }
    } message: {
      Text("Remove this run, its evidence and its isolated worktree. Applied changes, separate exports, guest spaces, backups and vendor records remain.")
    }
    .alert("Apply this candidate to your checkout?", isPresented: $confirmApply) {
      Button("Cancel", role: .cancel) {}
      Button("Apply changes") { applyCandidate() }
    } message: {
      Text(result["verified"] as? Bool == true
        ? "The Mac will recheck the reviewed version and your checkout. No commit or release will be created."
        : "No automated checks passed. Apply these changes only after inspecting the diff.")
    }
    .onDisappear { progressTask?.cancel(); formationTask?.cancel(); previewTask?.cancel() }
    .onChange(of: app.projectID) { _, _ in app.showQuorumWorkflow = false }
    .task {
      task = app.quorumDraft
      app.quorumDraft = ""
      await updatePrivacy()
      let saved = app.workflowToOpen
      app.workflowToOpen = ""
      if !saved.isEmpty { await reopen(saved); return }
      await load()
      await refreshPreview()
    }
    .onChange(of: configKey) { _, _ in
      saved = false
      previewTask?.cancel()
      if !preparing && !running {
        preview = [:]
        previewKey = ""
        previewTask = Task {
          if target.guest { try? await Task.sleep(for: .milliseconds(300)) }
          guard !Task.isCancelled else { return }
          await refreshPreview()
        }
      }
    }
  }
}

struct WorkflowFindings: View {
  let items: [[String: Any]]
  var body: some View {
    if !items.isEmpty {
      let open = items.filter { string($0, "status") == "open" }.count
      DisclosureGroup("Reviewer findings · \(open) open · \(items.count - open) cleared") {
        ForEach(Array(items.enumerated()), id: \.offset) { _, item in
          VStack(alignment: .leading, spacing: 5) {
            Text([string(item, "stage"), string(item, "member_id"), string(item, "criterion"),
                  string(item, "location")].filter { !$0.isEmpty }.joined(separator: " · ")).bold()
            Text(string(item, "rationale"))
            let events = item["events"] as? [[String: Any]] ?? []
            ForEach(Array(events.enumerated()), id: \.offset) { _, event in
              let round = event["round"] as? Int ?? 0
              let attempt = (event["attempt"] as? Int ?? 0) + 1
              Text("Attempt \(attempt) · round \(round) · \(string(event, "action"))")
                .font(.callout).foregroundStyle(.secondary)
              if !string(event, "reason").isEmpty && string(event, "action") == "approved" {
                Text(string(event, "reason")).font(.callout)
              }
            }
          }.textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 6)
        }
      }
    }
  }
}

private struct PlanBallots: View {
  let round: [String: Any]
  let agents: [String: [String: Any]]
  var body: some View {
    ForEach(Array((round["ballots"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, ballot in
      PlanBallotRow(ballot: ballot, agents: agents)
    }
  }
}

private struct PlanBallotRow: View {
  let ballot: [String: Any]
  let agents: [String: [String: Any]]
  var draftAuthor = ""
  var body: some View {
    let id = string(ballot, "member_id")
    let labels = ballot["criteria"] as? [String: String] ?? [:]
    DisclosureGroup {
      VStack(alignment: .leading, spacing: 5) {
        Text(string(ballot, "error").isEmpty ? string(ballot, "summary") : string(ballot, "error"))
        ForEach(Array((ballot["proposed_edits"] as? [String] ?? []).enumerated()), id: \.offset) { _, edit in
          Label(edit, systemImage: "pencil")
        }
        ForEach(QuorumTemplate.planCriteria, id: \.self) { key in
          HStack {
            Text(key.replacingOccurrences(of: "_", with: " ").capitalized)
            Spacer()
            Text(labels[key] ?? "PENDING").font(.caption.bold())
              .foregroundStyle(labels[key] == "MET" ? Color.teal : Color.orange)
          }
        }
      }.textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
    } label: {
      HStack {
        QuorumMemberMark(id: id, seat: agents[id], size: 21)
        Text(agentFloorLabel(id, agents: agents)).bold()
        if !draftAuthor.isEmpty {
          Text("on " + agentFloorLabel(draftAuthor, agents: agents) + "’s draft").foregroundStyle(.secondary)
        }
        Text(string(ballot, "verdict").replacingOccurrences(of: "_", with: " ").capitalized)
        Spacer()
        Text(QuorumTemplate.planGrade(labels)).monospacedDigit()
      }
    }.font(.callout)
  }
}

struct WorkflowRoundDetails: View {
  let stage: [String: Any]
  var evidenceStale = false
  var agents: [String: [String: Any]] = [:]
  var body: some View {
    let rounds = stage["rounds"] as? [[String: Any]] ?? []
    let proposals = stage["proposals"] as? [[String: Any]] ?? []
    if proposals.contains(where: { $0["peer_grade"] != nil }) {
      Text("Peer grades").font(.headline)
      if let comparison = QuorumTemplate.draftComparison(proposals) {
        Text(comparison).font(.callout).foregroundStyle(.secondary)
      }
      ForEach(Array(proposals.enumerated()), id: \.offset) { _, item in
        if let grade = item["peer_grade"] as? [String: Any] {
          PlanBallotRow(ballot: grade, agents: agents, draftAuthor: string(item, "member"))
        }
      }
      Divider()
    }
    if !proposals.isEmpty {
      DisclosureGroup("Independent proposals · \(proposals.count)") {
        ForEach(Array(proposals.enumerated()), id: \.offset) { _, item in
          VStack(alignment: .leading, spacing: 5) {
            Text(agentFloorLabel(string(item, "member"), agents: agents)).bold()
            Text(string(item, "text"))
            if item["peer_grade"] == nil && !string(item, "challenge").isEmpty {
              Text("Challenge from " + agentFloorLabel(string(item, "critic"), agents: agents)).bold()
              Text(string(item, "challenge")).foregroundStyle(.secondary)
            }
          }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
        }
      }
    }
    if let last = rounds.last, last["plan_voters"] != nil {
      Divider()
      Label(last["consensus_reached"] as? Bool == true ? "Both approved the plan" : "Plan needs agreement",
            systemImage: last["consensus_reached"] as? Bool == true ? "checkmark.seal.fill" : "pause.circle")
        .font(.headline)
      if let digest = last["artifact_digest"] as? String {
        Text("Plan revision " + digest).font(.caption.monospaced()).textSelection(.enabled)
      }
      if let score = last["scoring"] as? [String: Any] {
        Text(QuorumTemplate.summary(score)).font(.callout).monospacedDigit()
        if score["can_advance"] as? Bool == false { Text(string(score, "reason")).foregroundStyle(.secondary) }
      }
      ForEach(Array(rounds.dropLast().enumerated()), id: \.offset) { index, previous in
        DisclosureGroup("Earlier plan · Round " + String(index + 1)) {
          Text(string(previous, "plan")).textSelection(.enabled)
          PlanBallots(round: previous, agents: agents)
        }
      }
      PlanBallots(round: last, agents: agents)
    } else if let last = rounds.last {
      let review = last["quorum"] as? [String: Any] ?? [:]
      if let score = (last["scoring"] ?? review["scoring"]) as? [String: Any] {
        Text(QuorumTemplate.summary(score)).font(.callout.weight(.medium)).monospacedDigit()
      }
      ForEach(Array((last["ballots"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, ballot in
        let id = string(ballot, "member_id")
        let open = QuorumReviewStatus.openRequirements(ballot["criteria"] as? [String: String] ?? [:])
        HStack {
          QuorumMemberMark(id: id, seat: agents[id], size: 21)
          Text(agentFloorLabel(id, agents: agents)).bold()
          if string(ballot, "verdict") == "APPROVE" && !open.isEmpty {
            Text("Needs " + open.joined(separator: ", ")).foregroundStyle(.orange)
          } else {
            Text(string(ballot, "verdict").replacingOccurrences(of: "_", with: " ").capitalized)
          }
        }
        if !open.isEmpty && !string(ballot, "summary").isEmpty {
          DisclosureGroup(string(stage, "phase").capitalized + " review notes · " + agentShortName(id)) {
            Text(string(ballot, "summary")).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
          }
        }
      }
    }
    if let verification = stage["verification"] as? [String: Any] {
      if evidenceStale {
        Label("Saved evidence changed. Run fresh checks.", systemImage: "exclamationmark.triangle")
          .foregroundStyle(.orange)
      } else if verification["ran"] as? Bool == false {
        Text("SuperGauge could not start").foregroundStyle(.orange)
      } else {
        Text(verification["passed"] as? Bool == true ? "SuperGauge passed" : "SuperGauge did not pass")
      }
      if !string(verification, "error").isEmpty {
        Text(string(verification, "error")).textSelection(.enabled).foregroundStyle(.orange)
      }
      if !evidenceStale && !string(verification, "record_path").isEmpty {
        Button("Show check report in Finder") {
          NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: string(verification, "record_path"))])
        }
      }
      ForEach(Array((verification["layers"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, layer in
        Label(string(layer, "summary"), systemImage: layer["passed"] as? Bool == true
          ? "checkmark.circle" : "exclamationmark.triangle")
          .textSelection(.enabled)
      }
    }
    if !rounds.isEmpty && rounds.last?["plan_voters"] == nil {
      DisclosureGroup("Review history") {
        ForEach(Array(rounds.enumerated()), id: \.offset) { index, round in
          VStack(alignment: .leading, spacing: 4) {
            Text("Round \(index + 1) · \(string(round, "verdict"))").bold()
            Text(string(round, "reason"))
            ForEach(Array((round["ballots"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, ballot in
              let memberLabel = agentFloorLabel(string(ballot, "member_id"), agents: agents)
              Text("\(memberLabel) · \(string(ballot, "verdict")) · \(string(ballot, "summary"))")
                .foregroundStyle(.secondary)
            }
            if !string(round, "writer_summary").isEmpty { Text(string(round, "writer_summary")) }
            ForEach(Array((round["findings"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, finding in
              let memberLabel = agentFloorLabel(string(finding, "member_id"), agents: agents)
              Text([string(finding, "finding_id"), memberLabel, string(finding, "location"), string(finding, "rationale")]
                .filter { !$0.isEmpty }.joined(separator: " · "))
            }
          }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
        }
      }
    }
  }
}
