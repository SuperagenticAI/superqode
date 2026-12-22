import SwiftUI

/// Automated Plan -> Build -> Verify -> Release workflow over native subscription CLIs.
struct QuorumWorkflowSheet: View {
  @EnvironmentObject var app: Workspace
  @State private var seats: [[String: Any]] = []
  @State private var builder = "codex"
  @State private var selectedReviewers: [String] = ["antigravity"]
  @State private var selectedPhases: Set<String> = ["plan", "build", "verify"]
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
  @State private var error = ""

  private var availableSeatIDs: [String] {
    let ids = seats.filter {
      ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true
    }.map { string($0, "id") }.filter { !$0.isEmpty }
    return ids.isEmpty ? ["codex", "antigravity", "grok"] : ids
  }

  private var orderedPhases: [String] {
    ["plan", "build", "verify", "release"].filter { selectedPhases.contains($0) }
  }

  private var configParams: [String: Any] {
    var params: [String: Any] = [
      "project": app.projectID,
      "builder": builder,
      "reviewers": selectedReviewers,
      "phases": orderedPhases,
      "policy": policy,
      "mode": mode,
      "on_exhaustion": onExhaustion,
      "max_rounds": maxRounds,
      "max_provider_calls": maxProviderCalls,
      "max_wall_seconds": maxWallSeconds,
    ]
    if !chair.isEmpty { params["chair"] = chair }
    return params
  }

  private var configKey: String {
    [builder, selectedReviewers.joined(separator: ","), orderedPhases.joined(separator: ","),
     policy, mode, onExhaustion, chair, String(maxRounds), String(maxProviderCalls)]
      .joined(separator: "|")
  }

  private var configValid: Bool {
    guard !app.projectID.isEmpty, !builder.isEmpty, !selectedReviewers.isEmpty,
      !orderedPhases.isEmpty, !selectedReviewers.contains(builder)
    else { return false }
    if selectedPhases.contains("release") && selectedReviewers.count < 2 { return false }
    if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" { return false }
    if onExhaustion == "chair_resolve" && chair.isEmpty { return false }
    return true
  }

  private var canRun: Bool {
    app.connected && !task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && configValid
      && !running
  }

  private func phaseButton(_ phase: String, _ title: String) -> some View {
    let selected = selectedPhases.contains(phase)
    return Button {
      if selected { selectedPhases.remove(phase) } else { selectedPhases.insert(phase) }
    } label: {
      Text(title).font(.caption.weight(.semibold))
        .padding(.horizontal, 10).padding(.vertical, 5)
        .background(selected ? Color.qAccent.opacity(0.16) : Color.primary.opacity(0.04),
                    in: RoundedRectangle(cornerRadius: 7))
        .overlay(RoundedRectangle(cornerRadius: 7)
          .strokeBorder(selected ? Color.qAccent : Color.primary.opacity(0.12), lineWidth: 1))
    }
    .buttonStyle(.plain)
    .disabled(running)
  }

  private func toggleReviewer(_ id: String) {
    if selectedReviewers.contains(id) {
      selectedReviewers.removeAll { $0 == id }
    } else {
      selectedReviewers.append(id)
    }
  }

  private func load() async {
    guard app.connected, !app.projectID.isEmpty else { return }
    error = ""
    do {
      let routeRes = try await app.engine.call("quorum.routes", [:]) as? [String: Any] ?? [:]
      seats = routeRes["seats"] as? [[String: Any]] ?? []
      let preferred = app.harness.isEmpty ? app.provider : app.harness
      if !preferred.isEmpty && preferred != builder { builder = preferred }
      let available = availableSeatIDs
      if !available.contains(builder), let first = available.first { builder = first }
      let candidates = available.filter { $0 != builder }
      if selectedReviewers.isEmpty || selectedReviewers.contains(builder) {
        selectedReviewers = Array(candidates.prefix(1))
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func refreshPreview() async {
    guard app.connected, !app.projectID.isEmpty, configValid else { preview = [:]; return }
    loadingPreview = true
    defer { loadingPreview = false }
    do {
      preview = try await app.engine.call("quorum.workflow.preview", configParams) as? [String: Any] ?? [:]
      if error == "Choose at least two reviewers for a release workflow." {
        error = ""
      }
    } catch {
      preview = [:]
      self.error = error.localizedDescription
    }
  }

  private func startWorkflow() {
    guard canRun else { return }
    let id = "wfr-" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12)
    runID = id
    running = true
    result = [:]
    error = ""
    workflowTask?.cancel()
    let project = app.projectID
    var params = configParams
    params["project"] = project
    params["task"] = task.trimmingCharacters(in: .whitespacesAndNewlines)
    params["run_id"] = id
    workflowTask = Task {
      defer {
        if runID == id { running = false }
      }
      do {
        let response = try await app.engine.call(
          "quorum.workflow.run", params, timeout: .seconds(3600)) as? [String: Any] ?? [:]
        guard !Task.isCancelled, runID == id else { return }
        result = response
      } catch is CancellationError {
        return
      } catch {
        guard runID == id else { return }
        self.error = error.localizedDescription
      }
    }
  }

  private func cancelWorkflow() {
    let id = runID
    workflowTask?.cancel()
    running = false
    if !id.isEmpty, app.connected {
      Task {
        _ = try? await app.engine.call("quorum.workflow.cancel", [
          "project": app.projectID, "run_id": id,
        ])
      }
    }
  }

  private var resumableStatus: Bool {
    let status = string(result, "status")
    // "running" here means an interrupted run (e.g. the engine crashed or the app
    // restarted mid-run); the service rejects resumes of genuinely active runs.
    return (status == "paused" || status == "failed" || status == "running") && !runID.isEmpty
  }

  private func resumeWorkflow() {
    guard app.connected, resumableStatus, !running else { return }
    let id = runID
    running = true
    error = ""
    workflowTask?.cancel()
    let project = app.projectID
    workflowTask = Task {
      defer { if runID == id { running = false } }
      do {
        let response = try await app.engine.call(
          "quorum.workflow.resume", ["project": project, "run_id": id],
          timeout: .seconds(3600)) as? [String: Any] ?? [:]
        guard !Task.isCancelled, runID == id else { return }
        result = response
      } catch is CancellationError {
        return
      } catch {
        guard runID == id else { return }
        self.error = error.localizedDescription
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("Quorum · Automated workflow")
            .font(.title3.bold())
          Text("Blind proposals, cross-review, bounded rounds, single writer per build, and fail-closed gates.")
            .font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        Button("Done") {
          cancelWorkflow()
          app.showQuorumWorkflow = false
        }
        .keyboardShortcut(.cancelAction)
      }

      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          if !error.isEmpty {
            Label(error, systemImage: "exclamationmark.triangle.fill")
              .font(.caption).foregroundStyle(.orange)
          }

          VStack(alignment: .leading, spacing: 8) {
            Text("Task").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            TextEditor(text: $task)
              .font(.callout)
              .frame(minHeight: 70, maxHeight: 110)
              .padding(6)
              .outlinedSurface(radius: 8)
              .disabled(running)
          }

          VStack(alignment: .leading, spacing: 8) {
            Text("Agents").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            HStack(spacing: 12) {
              Picker("Builder / writer", selection: $builder) {
                ForEach(availableSeatIDs, id: \.self) { id in
                  Text(id.capitalized).tag(id)
                }
              }
              .pickerStyle(.menu)
              .frame(width: 190)
              .disabled(running)
              .onChange(of: builder) { _, newValue in
                selectedReviewers.removeAll { $0 == newValue }
                if chair == newValue { chair = "" }
                if selectedReviewers.isEmpty, let fallback = availableSeatIDs.first(where: { $0 != newValue }) {
                  selectedReviewers = [fallback]
                }
              }

              Picker("Chair (optional)", selection: $chair) {
                Text("None").tag("")
                ForEach(availableSeatIDs, id: \.self) { id in
                  Text(id.capitalized).tag(id)
                }
              }
              .pickerStyle(.menu)
              .frame(width: 170)
              .disabled(running)
            }

            Text("Independent reviewers").font(.caption2).foregroundStyle(.secondary)
            HStack(spacing: 8) {
              ForEach(availableSeatIDs, id: \.self) { id in
                let isBuilder = id == builder
                let isSelected = selectedReviewers.contains(id)
                Button { toggleReviewer(id) } label: {
                  HStack(spacing: 5) {
                    Circle().fill(isBuilder ? Color.orange : Color.green).frame(width: 7, height: 7)
                    Text(id.capitalized).font(.caption.weight(.semibold))
                  }
                  .padding(.horizontal, 9).padding(.vertical, 5)
                  .background(isSelected ? Color.qAccent.opacity(0.14) : Color.primary.opacity(0.04),
                              in: RoundedRectangle(cornerRadius: 7))
                  .overlay(RoundedRectangle(cornerRadius: 7)
                    .strokeBorder(isSelected ? Color.qAccent : Color.primary.opacity(0.12), lineWidth: 1))
                }
                .buttonStyle(.plain)
                .disabled(running || isBuilder)
              }
            }
          }
          .padding(12)
          .outlinedSurface(radius: 10)

          VStack(alignment: .leading, spacing: 8) {
            Text("Stages").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            HStack(spacing: 8) {
              phaseButton("plan", "Plan")
              phaseButton("build", "Build")
              phaseButton("verify", "Verify")
              phaseButton("release", "Release")
              Spacer()
              if loadingPreview { ProgressView().controlSize(.small) }
            }
            if let stages = preview["stages"] as? [[String: Any]], !stages.isEmpty {
              Text(stages.map { "\(string($0, "id")) [\(string($0, "mode"))]" }.joined(separator: "  →  "))
                .font(.caption2.monospaced()).foregroundStyle(.secondary)
            }
            if selectedPhases.contains("release") && selectedReviewers.count < 2 {
              Label("Release requires at least two independent reviewers.", systemImage: "exclamationmark.triangle")
                .font(.caption2).foregroundStyle(.orange)
            }
            if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" {
              Label("Release cannot advance with recorded dissent; choose pause or chair resolution.", systemImage: "exclamationmark.triangle")
                .font(.caption2).foregroundStyle(.orange)
            }
            if selectedPhases.contains("release") && selectedReviewers.count < 2 {
              EmptyView()
            }
          }
          .padding(12)
          .outlinedSurface(radius: 10)

          VStack(alignment: .leading, spacing: 8) {
            Text("Consensus & hard gates").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            HStack(spacing: 12) {
              Picker("Mode", selection: $mode) {
                Text("Independent first").tag("independent_parallel")
                Text("Producer first").tag("producer_first")
              }.pickerStyle(.menu).frame(width: 180)
              Picker("Policy", selection: $policy) {
                Text("Severity gated").tag("severity-gated")
                Text("Unanimous").tag("unanimous")
                Text("Majority").tag("majority")
              }.pickerStyle(.menu).frame(width: 150)
              Picker("On exhaustion", selection: $onExhaustion) {
                Text("Pause").tag("pause")
                Text("Chair resolves").tag("chair_resolve")
                Text("Accept with dissent").tag("accept_with_dissent")
              }.pickerStyle(.menu).frame(width: 170)
            }.disabled(running)

            HStack(spacing: 14) {
              Stepper("Rounds \(maxRounds)", value: $maxRounds, in: 1...8).font(.caption)
              Stepper("Calls \(maxProviderCalls)", value: $maxProviderCalls, in: 1...100).font(.caption)
              Stepper("Wall \(maxWallSeconds)s", value: $maxWallSeconds, in: 60...7200, step: 60).font(.caption)
            }.disabled(running)

            if onExhaustion == "chair_resolve" && chair.isEmpty {
              Label("Choose a chair agent for chair_resolve.", systemImage: "exclamationmark.triangle")
                .font(.caption2).foregroundStyle(.orange)
            }
          }
          .padding(12)
          .outlinedSurface(radius: 10)

          if !result.isEmpty {
            let status = string(result, "status", "unknown")
            let stages = result["stages"] as? [[String: Any]] ?? []
            VStack(alignment: .leading, spacing: 8) {
              HStack {
                Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
                  .font(.callout.weight(.semibold))
                  .foregroundStyle(status.hasPrefix("completed") ? .green : status == "paused" ? .orange : .red)
                Text(string(result, "run_id")).font(.caption.monospaced()).foregroundStyle(.secondary)
                Spacer()
                Text("\(result["provider_calls"] as? Int ?? 0)/\(result["max_provider_calls"] as? Int ?? 0) calls")
                  .font(.caption).foregroundStyle(.secondary)
              }
              if !string(result, "reason").isEmpty {
                Text(string(result, "reason")).font(.caption).foregroundStyle(.secondary)
              }
              ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
                VStack(alignment: .leading, spacing: 3) {
                  HStack(spacing: 6) {
                    Text(string(stage, "id", "stage").uppercased()).font(.caption.bold())
                    Text(string(stage, "status")).font(.caption).foregroundStyle(.secondary)
                    if !string(stage, "resolution").isEmpty {
                      Text("· \(string(stage, "resolution"))").font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Text("\((stage["rounds"] as? [[String: Any]] ?? []).count) round(s)")
                      .font(.caption2).foregroundStyle(.secondary)
                  }
                  Text(string(stage, "reason")).font(.caption2).foregroundStyle(.secondary)
                  if !string(stage, "worktree").isEmpty {
                    Text("Worktree: \(string(stage, "worktree"))")
                      .font(.caption2.monospaced()).foregroundStyle(.secondary)
                      .textSelection(.enabled)
                  }
                  if !string(stage, "build_diff_path").isEmpty {
                    Text("Diff: \(string(stage, "build_diff_path"))")
                      .font(.caption2.monospaced()).foregroundStyle(.secondary)
                      .textSelection(.enabled)
                  }
                  if let conflicts = stage["conflicting_paths"] as? [String], !conflicts.isEmpty {
                    Text("Blocked paths: \(conflicts.joined(separator: ", "))")
                      .font(.caption2).foregroundStyle(.orange)
                  }
                  if !string(stage, "artifact").isEmpty {
                    DisclosureGroup("Artifact") {
                      Text(string(stage, "artifact"))
                        .font(.caption2.monospaced())
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }.font(.caption2)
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

      HStack {
        if running {
          ProgressView().controlSize(.small)
          Text("Running workflow \(runID.isEmpty ? "…" : runID)…")
            .font(.caption).foregroundStyle(.secondary)
          Spacer()
          Button("Cancel", role: .destructive) { cancelWorkflow() }
        } else {
          Spacer()
          if resumableStatus {
            Button("Resume") { resumeWorkflow() }
              .buttonStyle(.bordered)
              .disabled(!app.connected || running)
          }
          Button(result.isEmpty ? "Run workflow" : "Run again") { startWorkflow() }
            .buttonStyle(.borderedProminent)
            .disabled(!canRun)
        }
      }
    }
    .padding(18)
    .frame(width: 760, height: 720)
    .task {
      await load()
      await refreshPreview()
    }
    .onChange(of: configKey) { _, _ in
      Task { await refreshPreview() }
    }
  }
}
