import AppKit
import SwiftUI

/// Full-page Quorum onboarding, team formation, and live multi-agent collaboration studio.
@MainActor
struct QuorumWorkspaceView: View {
  @EnvironmentObject var app: Workspace

  // Goal & workflow setup
  @State private var task = ""
  @State private var target = QuorumTarget()
  @State private var localSeats: [[String: Any]] = []
  @State private var builder = "codex"
  @State private var selectedReviewers: [String] = ["grok", "antigravity"]
  @State private var selectedPhases: Set<String> = ["plan", "build"]
  @State private var checksOnly = false
  @State private var serialReviewers = false
  @State private var policy = "severity-gated"
  @State private var mode = "independent_parallel"
  @State private var onExhaustion = "pause"
  @State private var chair = ""
  @State private var maxRounds = 3
  @State private var maxProviderCalls = 24
  @State private var maxWallSeconds = 1800
  @State private var showAdvanced = false
  @State private var privacy: [String: Any] = [:]

  // Preview & execution state
  @State private var preview: [String: Any] = [:]
  @State private var previewKey = ""
  @State private var loadingPreview = false
  @State private var previewTask: Task<Void, Never>?

  @State private var runID = ""
  @State private var result: [String: Any] = [:]
  @State private var running = false
  @State private var liveProgress: [String: Any] = [:]
  @State private var workflowTask: Task<Void, Never>?
  @State private var progressTask: Task<Void, Never>?
  @State private var confirmApply = false
  @State private var applying = false
  @State private var confirmDeleteRun = false
  @State private var error = ""

  // Recent history
  @State private var recentWorkflows: [[String: Any]] = []
  @State private var loadingHistory = false
  @State private var pendingDeleteWorkflow: [String: Any]?

  private var guestSeatCatalog: [[String: Any]] {
    [
      ("codex", "OpenAI"),
      ("grok", "xAI"),
      ("antigravity", "Google"),
      ("claude", "Anthropic"),
      ("superqode", "SuperQode"),
    ].map { id, family in
      [
        "id": id,
        "family": family,
        "available": true,
        "builder": true,
        "name": agentDisplayName(id),
      ] as [String: Any]
    }
  }

  private var seats: [[String: Any]] {
    target.guest ? guestSeatCatalog : localSeats
  }

  private var availableSeatIDs: [String] {
    seats
      .filter { ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true }
      .map { string($0, "id") }
      .filter { !$0.isEmpty }
  }

  private var builders: [String] {
    availableSeatIDs.filter { id in
      (!id.hasPrefix("local-") || id.hasPrefix("local-write-"))
        && seats.first(where: { string($0, "id") == id })?["builder"] as? Bool != false
    }
  }

  private var orderedPhases: [String] {
    ["plan", "build", "verify", "release"].filter { selectedPhases.contains($0) }
  }

  private var networkDenied: Bool { string(privacy, "network") == "deny" }
  private var previewRoutes: [[String: Any]] { preview["routes"] as? [[String: Any]] ?? [] }
  private var missingRoutes: [[String: Any]] { previewRoutes.filter { $0["available"] as? Bool != true } }
  private var blockers: [String] { preview["blockers"] as? [String] ?? [] }
  private var isViewingRun: Bool { running || !result.isEmpty }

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
      "max_provider_calls": max(1, maxProviderCalls),
      "max_wall_seconds": maxWallSeconds,
      "timeout_s": 300,
    ]
    if target.guest { params["superagentos"] = target.parameters }
    if onExhaustion == "chair_resolve" && !chair.isEmpty { params["chair"] = chair }
    return params
  }

  private var configKey: String {
    [
      target.key,
      String(checksOnly),
      builder,
      selectedReviewers.joined(separator: ","),
      orderedPhases.joined(separator: ","),
      policy,
      mode,
      String(serialReviewers),
      onExhaustion,
      chair,
      String(maxRounds),
      String(maxProviderCalls),
      String(maxWallSeconds),
      app.projectID,
    ].joined(separator: "|")
  }

  private var configValid: Bool {
    guard target.valid else { return false }
    guard !app.projectID.isEmpty, builders.contains(builder), !selectedReviewers.isEmpty,
      selectedReviewers.allSatisfy(availableSeatIDs.contains),
      !orderedPhases.isEmpty, !selectedReviewers.contains(builder)
    else { return false }
    if selectedPhases.contains("release") && selectedReviewers.count < 2 { return false }
    if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" { return false }
    if onExhaustion == "chair_resolve" && chair.isEmpty { return false }
    return true
  }

  private var canRun: Bool {
    !networkDenied
      && app.connected
      && !task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
      && configValid
      && !running
      && previewKey == configKey
      && missingRoutes.isEmpty
      && blockers.isEmpty
      && (preview["requires_apply"] as? Bool != true || !string(preview, "base_commit").isEmpty)
      && preview["budget_sufficient"] as? Bool == true
      && !loadingPreview
      && !applying
  }

  private var resumableStatus: Bool {
    let status = string(result, "status")
    return result["writer_pending"] as? Bool != true
      && (status == "paused" || status == "failed" || status == "running")
      && !runID.isEmpty
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 24) {
        headerBar

        if !error.isEmpty {
          HStack(spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill")
              .font(.system(size: 18))
              .foregroundStyle(.orange)
            Text(error)
              .font(.system(size: 14, weight: .medium))
              .foregroundStyle(.orange)
              .textSelection(.enabled)
            Spacer()
            Button("Dismiss") { error = "" }
              .buttonStyle(.bordered)
              .controlSize(.small)
          }
          .padding(14)
          .background(Color.orange.opacity(0.10), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        }

        if !app.connected {
          HStack(spacing: 12) {
            ProgressView()
            Text("Connecting to local SuperQode engine...")
              .font(.title3.weight(.medium))
              .foregroundStyle(.secondary)
          }
          .padding(24)
        } else if app.projectID.isEmpty {
          emptyProjectOnboarding
        } else if isViewingRun {
          activeRunView
        } else {
          composeWorkspace
          if !recentWorkflows.isEmpty {
            recentRunsSection
          }
        }
      }
      .padding(28)
      .frame(maxWidth: 1180, alignment: .leading)
      .frame(maxWidth: .infinity, alignment: .center)
    }
    .alert("Apply this candidate to your checkout?", isPresented: $confirmApply) {
      Button("Cancel", role: .cancel) {}
      Button("Apply changes") { applyCandidate() }
    } message: {
      Text(result["verified"] as? Bool == true
        ? "Your Mac will recheck the reviewed candidate and your checkout. No Git commit or push will be created."
        : "No automated checks passed. Apply these changes only after inspecting the diff.")
    }
    .alert("Delete this Quorum run?", isPresented: $confirmDeleteRun) {
      Button("Cancel", role: .cancel) {}
      Button("Delete", role: .destructive) { deleteActiveRun() }
    } message: {
      Text("Remove this run, its trace, and its isolated worktree. Applied changes and SuperagentOS guest spaces remain.")
    }
    .alert(
      "Delete Quorum run?",
      isPresented: Binding(
        get: { pendingDeleteWorkflow != nil },
        set: { if !$0 { pendingDeleteWorkflow = nil } }
      ),
      presenting: pendingDeleteWorkflow
    ) { run in
      Button("Cancel", role: .cancel) {}
      Button("Delete", role: .destructive) { deleteHistoryRun(run) }
    } message: { run in
      Text("Remove \"\(string(run, "task", string(run, "run_id")))\" and its local evidence?")
    }
    .onDisappear {
      previewTask?.cancel()
      progressTask?.cancel()
    }
    .task(id: [app.projectID, String(app.connected)]) {
      guard app.connected else { return }
      target.regenerateSpace(projectPath: string(app.project, "path"))
      if !app.quorumDraft.isEmpty {
        task = app.quorumDraft
        app.quorumDraft = ""
      }
      await loadInitial()
      if !app.workflowToOpen.isEmpty {
        let id = app.workflowToOpen
        app.workflowToOpen = ""
        await reopen(id)
      }
    }
    .onChange(of: configKey) { _, _ in
      previewTask?.cancel()
      if !running && !isViewingRun {
        preview = [:]
        previewKey = ""
        previewTask = Task {
          if target.guest { try? await Task.sleep(for: .milliseconds(250)) }
          guard !Task.isCancelled else { return }
          await refreshPreview()
        }
      }
    }
  }

  // MARK: - Header

  private var headerBar: some View {
    HStack(alignment: .center, spacing: 16) {
      CodingFeature.quorum.badge(50)
      VStack(alignment: .leading, spacing: 4) {
        HStack(spacing: 10) {
          Text("Quorum")
            .font(.system(size: 28, weight: .bold))
            .accessibilityAddTraits(.isHeader)
          if !app.projectID.isEmpty {
            Text(URL(fileURLWithPath: string(app.project, "path")).lastPathComponent)
              .font(.system(size: 13, weight: .semibold, design: .monospaced))
              .padding(.horizontal, 10).padding(.vertical, 4)
              .background(Color.primary.opacity(0.07), in: Capsule())
          }
        }
        Text("Have multiple coding agents plan, build, and cross-review one goal. You decide what gets applied.")
          .font(.system(size: 15))
          .foregroundStyle(.secondary)
      }
      Spacer(minLength: 16)
      if app.connected && !app.projectID.isEmpty {
        HStack(spacing: 10) {
          if isViewingRun {
            Button {
              resetToComposer()
            } label: {
              Label("New Quorum Task", systemImage: "plus.circle.fill")
                .font(.system(size: 14, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .disabled(running || applying)
          } else {
            Button {
              app.showQuorumReview = true
            } label: {
              Label("Review Current Diff", systemImage: "checkmark.shield")
                .font(.system(size: 14, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.large)

            Button {
              openRunByIDPrompt()
            } label: {
              Label("Open Run ID...", systemImage: "magnifyingglass")
                .font(.system(size: 14, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
          }
        }
      }
    }
  }

  // MARK: - Empty Project Onboarding

  private var emptyProjectOnboarding: some View {
    VStack(alignment: .leading, spacing: 24) {
      VStack(alignment: .leading, spacing: 12) {
        Text("Start your first multi-agent Quorum")
          .font(.system(size: 24, weight: .bold))
        Text("Open any Git repository to let Codex, Grok, Antigravity, and Claude collaborate on your Mac or inside an isolated SuperagentOS VM.")
          .font(.system(size: 16))
          .foregroundStyle(.secondary)
        Button {
          app.chooseProject { path in
            app.perform {
              try await app.open(path, landing: .agentSpace)
              app.section = "Quorum"
            }
          }
        } label: {
          Label("Open Git Repository", systemImage: "folder.badge.plus")
            .font(.system(size: 16, weight: .semibold))
            .padding(.horizontal, 12).padding(.vertical, 6)
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.large)
      }
      .padding(24)
      .frame(maxWidth: .infinity, alignment: .leading)
      .outlinedSurface(radius: 16)

      HStack(alignment: .top, spacing: 16) {
        onboardingStep("1", "Describe one goal", "Pick a template like Plan -> Build or Plan -> Build -> Test.")
        onboardingStep("2", "Pick target & team", "Choose This Mac or an isolated SuperagentOS VM, then pick your Builder and Reviewers.")
        onboardingStep("3", "Watch consensus live", "Follow each agent's turn, inspect agreement scores, and apply changes only when you approve.")
      }
    }
  }

  private func onboardingStep(_ num: String, _ title: String, _ detail: String) -> some View {
    VStack(alignment: .leading, spacing: 10) {
      Text("STEP \(num)")
        .font(.system(size: 12, weight: .bold, design: .monospaced))
        .foregroundStyle(.teal)
      Text(title).font(.system(size: 17, weight: .bold))
      Text(detail).font(.system(size: 14)).foregroundStyle(.secondary)
    }
    .padding(18)
    .frame(maxWidth: .infinity, alignment: .topLeading)
    .outlinedSurface(radius: 14)
  }

  // MARK: - Full-Page Compose Workspace

  private var composeWorkspace: some View {
    VStack(alignment: .leading, spacing: 20) {
      // 1. BIG Goal Prompt Box + 1-click Workflow Templates
      VStack(alignment: .leading, spacing: 14) {
        HStack {
          Text("1. Describe what the team should build or review")
            .font(.title3.weight(.bold))
          Spacer()
          if loadingPreview {
            HStack(spacing: 6) {
              ProgressView().controlSize(.small)
              Text("Checking readiness...").font(.callout).foregroundStyle(.secondary)
            }
          }
        }

        WritingField(
          "For example: Add floor division and edge-case tests to calculator.py, or audit auth token handling for security gaps.",
          text: $task,
          size: .goal,
          label: "Quorum goal"
        )
        .accessibilityIdentifier("quorum.workflow.goal")

        VStack(alignment: .leading, spacing: 8) {
          Text("Workflow template").font(.system(size: 13, weight: .semibold)).foregroundStyle(.secondary)
          HStack(spacing: 12) {
            templateCard(.plan, title: "Plan only", detail: "Draft & debate a plan")
            templateCard(.planBuild, title: "Plan -> Build", detail: "Plan, build & cross-review")
            templateCard(.planBuildTest, title: "Plan -> Build -> Test", detail: "Build with SuperGauge checks")
            templateCard(.release, title: "Release gate", detail: "Full verify & release review")
          }
        }
      }
      .padding(20)
      .outlinedSurface(radius: 16)

      // 2. Spacious 2-Column Setup: Where to Run + Form Your Team
      ViewThatFits(in: .horizontal) {
        HStack(alignment: .top, spacing: 18) {
          executionCard.frame(maxWidth: .infinity)
          teamBuilderCard.frame(maxWidth: .infinity)
        }
        VStack(alignment: .leading, spacing: 18) {
          executionCard
          teamBuilderCard
        }
      }

      // 3. Clear Readiness & Prominent Launch Bar
      launchActionBar
    }
  }

  private func templateCard(_ template: QuorumTemplate, title: String, detail: String) -> some View {
    let selected = selectedPhases == template.phases && checksOnly == template.testsOnly
    return Button {
      selectedPhases = template.phases
      checksOnly = template.testsOnly
    } label: {
      VStack(alignment: .leading, spacing: 4) {
        HStack(spacing: 6) {
          Image(systemName: selected ? "checkmark.circle.fill" : "circle")
            .font(.system(size: 15))
            .foregroundStyle(selected ? Color.teal : Color.secondary.opacity(0.5))
          Text(title)
            .font(.system(size: 15, weight: .bold))
            .foregroundStyle(.primary)
            .lineLimit(1)
        }
        Text(detail)
          .font(.system(size: 13))
          .foregroundStyle(.secondary)
          .lineLimit(2)
      }
      .padding(.horizontal, 14).padding(.vertical, 12)
      .frame(maxWidth: .infinity, minHeight: 68, alignment: .leading)
      .background(selected ? Color.teal.opacity(0.11) : Color.primary.opacity(0.03),
                  in: RoundedRectangle(cornerRadius: 11, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 11, style: .continuous)
          .strokeBorder(selected ? Color.teal.opacity(0.75) : Color.primary.opacity(0.12),
                        lineWidth: selected ? 1.8 : 1)
      )
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
  }

  private var executionCard: some View {
    QuorumExecutionTarget(
      target: $target,
      routes: previewRoutes,
      members: [builder] + selectedReviewers
    )
    .onChange(of: target.guest) { _, isGuest in
      error = ""
      if isGuest {
        serialReviewers = false
        target.regenerateSpace(projectPath: string(app.project, "path"))
        if !guestSeatCatalog.contains(where: { string($0, "id") == builder }) {
          builder = "codex"
        }
        let validGuestIDs = Set(guestSeatCatalog.map { string($0, "id") })
        selectedReviewers = selectedReviewers.filter { validGuestIDs.contains($0) && $0 != builder }
        if selectedReviewers.isEmpty {
          selectedReviewers = ["grok", "antigravity"].filter { $0 != builder }
        }
      } else {
        target.connected = false
        serialReviewers = true
        Task { await loadLocalSeats() }
      }
    }
  }

  private var teamBuilderCard: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Label("Form your team", systemImage: "person.3.fill")
          .font(.title3.weight(.semibold))
        Spacer()
        if !target.guest {
          Button {
            Task { await loadLocalSeats(); await refreshPreview() }
          } label: {
            Label("Refresh", systemImage: "arrow.clockwise")
          }
          .buttonStyle(.bordered)
          .controlSize(.regular)
        }
      }

      // 1-click Team Presets
      HStack(spacing: 8) {
        teamPresetButton("Codex + Grok + Antigravity", lead: "codex", reviewers: ["grok", "antigravity"])
        teamPresetButton("Codex + Claude", lead: "codex", reviewers: ["claude"])
        teamPresetButton("Grok + Codex", lead: "grok", reviewers: ["codex"])
      }

      Text("Pick one Builder (Lead) who writes code and at least one independent Reviewer.")
        .font(.system(size: 13))
        .foregroundStyle(.secondary)

      // Spacious visual agent cards with real logos and direct Lead / Reviewer buttons
      VStack(spacing: 10) {
        let displaySeats = seats.filter {
          target.guest || ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true
        }
        if displaySeats.isEmpty {
          Text("No coding agents detected yet. Sign in to two CLIs on this Mac or switch to SuperagentOS.")
            .font(.system(size: 14))
            .foregroundStyle(.orange)
            .padding(.vertical, 12)
        } else {
          ForEach(Array(displaySeats.enumerated()), id: \.offset) { _, seat in
            let id = string(seat, "id")
            let isBuilder = builder == id
            let isReviewer = selectedReviewers.contains(id)
            let canBuild = builders.contains(id)
            let family = string(seat, "family", "CLI")
            let route = previewRoutes.first { string($0, "id") == id }
            let routeReady = route?["available"] as? Bool

            HStack(spacing: 12) {
              HarnessIcon(
                identity: HarnessIdentity(["id": id.hasPrefix("local-") ? "ollama" : id]),
                size: 36
              )
              VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                  Text(agentDisplayName(id))
                    .font(.system(size: 16, weight: .bold))
                  if let routeReady {
                    Circle()
                      .fill(routeReady ? Color.green : Color.orange)
                      .frame(width: 8, height: 8)
                  }
                }
                Text(family + (target.guest ? " · Guest CLI" : " · Local CLI"))
                  .font(.system(size: 13))
                  .foregroundStyle(.secondary)
              }
              Spacer(minLength: 8)

              Button {
                selectBuilder(id)
              } label: {
                Text(isBuilder ? "Builder ✓" : "Builder")
                  .font(.system(size: 13, weight: .semibold))
                  .padding(.horizontal, 12).padding(.vertical, 7)
                  .background(isBuilder ? Color.indigo : Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                  .foregroundStyle(isBuilder ? .white : .primary)
              }
              .buttonStyle(.plain)
              .disabled(!canBuild)

              Button {
                toggleReviewer(id)
              } label: {
                Text(isReviewer ? "Reviewer ✓" : "Reviewer")
                  .font(.system(size: 13, weight: .semibold))
                  .padding(.horizontal, 12).padding(.vertical, 7)
                  .background(isReviewer ? Color.teal : Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                  .foregroundStyle(isReviewer ? .white : .primary)
              }
              .buttonStyle(.plain)
              .disabled(isBuilder || id.hasPrefix("local-write-"))
            }
            .padding(.horizontal, 14).padding(.vertical, 10)
            .background(
              isBuilder
                ? Color.indigo.opacity(0.09)
                : (isReviewer ? Color.teal.opacity(0.09) : Color.primary.opacity(0.025)),
              in: RoundedRectangle(cornerRadius: 11, style: .continuous)
            )
            .overlay(
              RoundedRectangle(cornerRadius: 11, style: .continuous)
                .strokeBorder(
                  isBuilder
                    ? Color.indigo.opacity(0.55)
                    : (isReviewer ? Color.teal.opacity(0.55) : Color.primary.opacity(0.10)),
                  lineWidth: (isBuilder || isReviewer) ? 1.5 : 1
                )
            )
          }
        }
      }
    }
    .padding(18)
    .outlinedSurface(radius: 14)
  }

  private func teamPresetButton(_ title: String, lead: String, reviewers: [String]) -> some View {
    let available = Set(availableSeatIDs)
    let supported = builders.contains(lead) && reviewers.allSatisfy(available.contains)
    let active = builder == lead && Set(selectedReviewers) == Set(reviewers)
    return Button {
      builder = lead
      selectedReviewers = reviewers
    } label: {
      Text(title)
        .font(.system(size: 12, weight: .semibold))
        .padding(.horizontal, 10).padding(.vertical, 6)
        .background(active ? Color.teal.opacity(0.16) : Color.primary.opacity(0.05), in: Capsule())
        .overlay(Capsule().strokeBorder(active ? Color.teal.opacity(0.6) : Color.primary.opacity(0.10)))
    }
    .buttonStyle(.plain)
    .disabled(!supported)
    .opacity(supported ? 1 : 0.45)
  }

  private func selectBuilder(_ id: String) {
    let previous = builder
    builder = id
    if let i = selectedReviewers.firstIndex(of: id) {
      if previous.hasPrefix("local-write-") {
        selectedReviewers.remove(at: i)
      } else {
        selectedReviewers[i] = previous
      }
    }
    if chair == id { chair = "" }
  }

  private func toggleReviewer(_ id: String) {
    guard id != builder else { return }
    if selectedReviewers.contains(id) {
      selectedReviewers.removeAll { $0 == id }
    } else {
      selectedReviewers.append(id)
    }
  }

  // MARK: - Launch Bar & Optional Advanced Settings

  private var launchActionBar: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(alignment: .center, spacing: 16) {
        VStack(alignment: .leading, spacing: 5) {
          let reviewerText = selectedReviewers.isEmpty ? "Choose at least one reviewer" : selectedReviewers.map(agentDisplayName).joined(separator: ", ")
          Text("\(agentDisplayName(builder)) (Builder) + \(reviewerText) (Reviewers)")
            .font(.system(size: 16, weight: .bold))
          HStack(spacing: 10) {
            Text(target.guest
              ? "SuperagentOS · \(target.selected?.name ?? "Select machine") · \(serialReviewers ? "Sequential" : "Parallel forks")"
              : "This Mac · \(serialReviewers ? "Sequential" : "Parallel")")
            if let minimum = preview["minimum_calls"] as? Int {
              Text("· \(minimum) to \(maxProviderCalls) calls · up to \(maxWallSeconds / 60) min")
            }
          }
          .font(.system(size: 14))
          .foregroundStyle(.secondary)
        }

        Spacer(minLength: 12)

        Button {
          withAnimation(.easeInOut(duration: 0.2)) { showAdvanced.toggle() }
        } label: {
          Label(showAdvanced ? "Hide options" : "Options & privacy", systemImage: "slider.horizontal.3")
            .font(.system(size: 14, weight: .medium))
        }
        .buttonStyle(.bordered)
        .controlSize(.large)

        Button {
          startWorkflow()
        } label: {
          HStack(spacing: 8) {
            Image(systemName: "play.fill")
            Text("Start Quorum")
          }
          .font(.system(size: 16, weight: .bold))
          .padding(.horizontal, 18).padding(.vertical, 8)
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.large)
        .disabled(!canRun)
      }

      // Concise blockers (only shown when something actually blocks Start)
      if !blockers.isEmpty || !missingRoutes.isEmpty {
        VStack(alignment: .leading, spacing: 6) {
          ForEach(blockers, id: \.self) { reason in
            Label(reason, systemImage: "exclamationmark.triangle.fill")
              .font(.system(size: 14))
              .foregroundStyle(.orange)
          }
          ForEach(Array(missingRoutes.enumerated()), id: \.offset) { _, route in
            let reason = string(route, "reason")
            if !blockers.contains(reason) && !reason.isEmpty {
              Label(reason, systemImage: "exclamationmark.triangle")
                .font(.system(size: 13))
                .foregroundStyle(.orange)
                .textSelection(.enabled)
            }
          }
          Button("Check readiness again") {
            Task { await refreshPreview() }
          }
          .buttonStyle(.bordered)
          .controlSize(.regular)
          .disabled(loadingPreview)
        }
        .padding(12)
        .background(Color.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
      } else if task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
        Text("Enter your goal in the box above to enable Start Quorum.")
          .font(.system(size: 14))
          .foregroundStyle(.secondary)
      }

      if showAdvanced {
        Divider()
        advancedSettingsPanel
      }
    }
    .padding(20)
    .outlinedSurface(radius: 16)
  }

  private var advancedSettingsPanel: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 20) {
        Toggle("Run reviewers one at a time (sequential)", isOn: $serialReviewers)
          .toggleStyle(.switch)
          .font(.system(size: 14))
        Toggle("Block network-dependent Quorum runs", isOn: Binding(
          get: { networkDenied },
          set: { value in Task { await updatePrivacy(value ? "deny" : "selected") } }
        ))
        .toggleStyle(.switch)
        .font(.system(size: 14))
        .disabled(privacy["locked"] as? Bool == true)
      }

      HStack(spacing: 16) {
        Picker("Voting policy", selection: $policy) {
          Text("Severity gated").tag("severity-gated")
          Text("Unanimous").tag("unanimous")
          Text("Majority").tag("majority")
        }.controlSize(.large)

        Picker("First round", selection: $mode) {
          Text("Independent parallel").tag("independent_parallel")
          Text("Producer first").tag("producer_first")
        }.controlSize(.large)

        Picker("On exhaustion", selection: $onExhaustion) {
          Text("Pause for decision").tag("pause")
          Text("Chair resolves").tag("chair_resolve")
          Text("Accept with dissent").tag("accept_with_dissent")
        }.controlSize(.large)

        if onExhaustion == "chair_resolve" {
          Picker("Chair", selection: $chair) {
            Text("Choose chair").tag("")
            ForEach(builders, id: \.self) { id in Text(agentDisplayName(id)).tag(id) }
          }.controlSize(.large)
        }
      }

      HStack(spacing: 24) {
        Stepper("Max rounds: \(maxRounds)", value: $maxRounds, in: 1...8).font(.system(size: 14))
        Stepper("Call limit: \(maxProviderCalls)", value: $maxProviderCalls, in: 2...100).font(.system(size: 14))
        Stepper("Wall limit: \(maxWallSeconds / 60) min", value: $maxWallSeconds, in: 300...7200, step: 300).font(.system(size: 14))
      }
    }
    .padding(.top, 4)
  }

  // MARK: - Active Run & Results Stage

  private var activeRunView: some View {
    VStack(alignment: .leading, spacing: 20) {
      // Top Goal & Action Strip
      VStack(alignment: .leading, spacing: 14) {
        HStack(alignment: .top, spacing: 14) {
          VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 10) {
              let status = running ? "running" : string(result, "status", "running")
              let tint: Color = status.hasPrefix("completed") ? .green : (status == "running" ? .teal : (status == "paused" ? .orange : .red))
              HStack(spacing: 6) {
                if running {
                  ProgressView().controlSize(.mini)
                } else {
                  Circle().fill(tint).frame(width: 8, height: 8)
                }
                Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
                  .font(.system(size: 13, weight: .bold))
                  .foregroundStyle(tint)
              }
              .padding(.horizontal, 10).padding(.vertical, 4)
              .background(tint.opacity(0.14), in: Capsule())

              if !runID.isEmpty {
                Text(runID)
                  .font(.system(size: 13, design: .monospaced))
                  .foregroundStyle(.secondary)
                  .textSelection(.enabled)
              }
            }

            Text(string(result, "task", task))
              .font(.system(size: 20, weight: .bold))
              .textSelection(.enabled)

            if running {
              Text(progressSummary)
                .font(.system(size: 14))
                .foregroundStyle(.secondary)
            } else if !string(result, "reason").isEmpty {
              Text(string(result, "reason"))
                .font(.system(size: 14))
                .foregroundStyle(string(result, "status") == "failed" ? .red : .secondary)
                .textSelection(.enabled)
            }
          }

          Spacer(minLength: 12)

          HStack(spacing: 10) {
            if !runID.isEmpty {
              Button {
                app.openSessionTrace(runID, source: .quorum)
              } label: {
                Label("SuperTrace", systemImage: "waveform.path.ecg")
              }
              .buttonStyle(.bordered)
              .controlSize(.large)
              .disabled(applying)
            }

            if running {
              Button(role: .destructive) {
                cancelWorkflow()
              } label: {
                Label("Stop Run", systemImage: "stop.fill")
              }
              .buttonStyle(.bordered)
              .controlSize(.large)
            } else {
              if resumableStatus {
                Button {
                  resumeWorkflow()
                } label: {
                  Label("Resume", systemImage: "play.fill")
                }
                .buttonStyle(.bordered)
                .controlSize(.large)
                .disabled(!app.connected)
              }
              if result["can_apply"] as? Bool == true {
                Button {
                  confirmApply = true
                } label: {
                  Label("Apply Changes...", systemImage: "checkmark.circle.fill")
                    .font(.system(size: 14, weight: .bold))
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(applying || !app.connected)
              }
              Button(role: .destructive) {
                confirmDeleteRun = true
              } label: {
                Image(systemName: "trash")
              }
              .buttonStyle(.bordered)
              .controlSize(.large)
              .disabled(applying)
              .help("Delete this Quorum run")
            }
          }
        }

        if !running && !result.isEmpty {
          Divider()
          QuorumOutcome(run: result)
        }
      }
      .padding(20)
      .outlinedSurface(radius: 16)

      // Animated Active-Turn Stage + Agreement Score + Expandable Agent Outputs + Team Discussion
      if !result.isEmpty {
        QuorumCollaborationBoard(run: result, showFeed: true)
      } else {
        HStack(spacing: 12) {
          ProgressView()
          Text("Starting agents and preparing isolated Agent Space...")
            .font(.system(size: 15, weight: .medium))
            .foregroundStyle(.secondary)
        }
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .leading)
        .outlinedSurface(radius: 14)
      }

      // Stage deliverables (Plans, Diffs, Findings, Checks)
      if let stages = result["stages"] as? [[String: Any]], !stages.isEmpty {
        VStack(alignment: .leading, spacing: 14) {
          Text("Deliverables & Verification")
            .font(.title3.weight(.bold))
          ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
            VStack(alignment: .leading, spacing: 10) {
              HStack {
                Text(string(stage, "id", "stage").capitalized)
                  .font(.system(size: 16, weight: .bold))
                Text(string(stage, "status").capitalized)
                  .font(.system(size: 13, weight: .semibold))
                  .foregroundStyle(.secondary)
                Spacer()
                if !string(stage, "build_diff_path").isEmpty {
                  Button("Reveal patch in Finder") {
                    NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: string(stage, "build_diff_path"))])
                  }
                  .buttonStyle(.bordered)
                  .controlSize(.regular)
                }
              }
              WorkflowRoundDetails(stage: stage, evidenceStale: result["evidence_stale"] as? Bool == true)
              if !string(stage, "artifact").isEmpty {
                DisclosureGroup(string(stage, "kind") == "build" ? "Full proposed changes" : "Shared plan") {
                  ScrollView {
                    Text(string(stage, "artifact"))
                      .font(.system(size: 14, design: string(stage, "kind") == "build" ? .monospaced : .default))
                      .textSelection(.enabled)
                      .frame(maxWidth: .infinity, alignment: .leading)
                  }
                  .frame(maxHeight: 320)
                  .padding(.top, 6)
                }
                .font(.system(size: 14, weight: .semibold))
              }
            }
            .padding(16)
            .outlinedSurface(radius: 14)
          }
          if let findings = result["finding_ledger"] as? [[String: Any]], !findings.isEmpty {
            WorkflowFindings(items: findings)
              .padding(16)
              .outlinedSurface(radius: 14)
          }
        }
      }
    }
  }

  private var progressSummary: String {
    let step = string(liveProgress, "step")
    let stage = string(liveProgress, "stage").uppercased()
    let member = agentDisplayName(string(liveProgress, "member"))
    let calls = liveProgress["provider_calls"] as? Int ?? 0
    let maxCalls = liveProgress["max_provider_calls"] as? Int ?? maxProviderCalls
    let budget = maxCalls > 0 ? " · \(calls)/\(maxCalls) calls" : ""
    switch step {
    case "agent_call": return "\(stage): \(member) is taking its turn\(budget)..."
    case "build_call": return "\(stage): \(member) is writing the patch\(budget)..."
    case "build_review": return "\(stage): independent reviewers are voting\(budget)..."
    default: return "Coordinating team\(budget)..."
    }
  }

  // MARK: - Recent Runs

  private var recentRunsSection: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Recent Quorum runs")
          .font(.title3.weight(.bold))
        Spacer()
        if loadingHistory {
          ProgressView().controlSize(.small)
        } else {
          Button("Refresh") { Task { await loadHistory() } }
            .buttonStyle(.bordered)
            .controlSize(.regular)
        }
      }

      VStack(spacing: 10) {
        ForEach(Array(recentWorkflows.enumerated()), id: \.offset) { _, run in
          let id = string(run, "run_id")
          let status = string(run, "status", "unknown")
          let isGuest = string(run, "execution_target") == "superagentos"
          let tint: Color = run["verified"] as? Bool == true || status == "completed" ? .green : (status == "paused" ? .orange : (status == "running" ? .teal : .red))
          HStack(spacing: 14) {
            Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
              .font(.system(size: 13, weight: .bold))
              .foregroundStyle(tint)
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(tint.opacity(0.12), in: Capsule())
              .frame(width: 96, alignment: .center)

            VStack(alignment: .leading, spacing: 4) {
              Text(string(run, "task", id))
                .font(.system(size: 15, weight: .semibold))
                .lineLimit(1)
              HStack(spacing: 8) {
                Label(isGuest ? "SuperagentOS" : "This Mac", systemImage: isGuest ? "lock.shield" : "laptopcomputer")
                  .font(.system(size: 12, weight: .medium))
                  .foregroundStyle(isGuest ? .indigo : .secondary)
                Text("· \(run["provider_calls"] as? Int ?? 0)/\(run["max_provider_calls"] as? Int ?? 0) calls")
                  .font(.system(size: 12))
                  .foregroundStyle(.secondary)
                if !string(run, "reason").isEmpty {
                  Text("· " + string(run, "reason"))
                    .font(.system(size: 12))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                }
              }
            }

            Spacer(minLength: 8)

            Button {
              Task { await reopen(id) }
            } label: {
              Text("Open")
                .font(.system(size: 13, weight: .semibold))
            }
            .buttonStyle(.bordered)
            .controlSize(.regular)

            Button {
              app.openSessionTrace(id, source: .quorum)
            } label: {
              Label("SuperTrace", systemImage: "waveform.path.ecg")
                .font(.system(size: 13, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.regular)

            Button(role: .destructive) {
              pendingDeleteWorkflow = run
            } label: {
              Image(systemName: "trash")
            }
            .buttonStyle(.borderless)
            .foregroundStyle(.secondary)
            .disabled(status == "running")
          }
          .padding(14)
          .outlinedSurface(radius: 12)
        }
      }
    }
  }

  // MARK: - Actions & RPCs

  private func loadInitial() async {
    await updatePrivacy()
    await loadLocalSeats()
    await loadHistory()
    await refreshPreview()
  }

  private func loadLocalSeats() async {
    guard app.connected, !app.projectID.isEmpty else { return }
    do {
      let routeRes = try await app.engine.call("quorum.routes", ["include_local": true, "all_agents": true]) as? [String: Any] ?? [:]
      localSeats = routeRes["seats"] as? [[String: Any]] ?? []
      if !target.guest {
        if !builders.contains(builder), let first = builders.first { builder = first }
        selectedReviewers = selectedReviewers.filter { availableSeatIDs.contains($0) && $0 != builder }
        if selectedReviewers.isEmpty {
          selectedReviewers = Array(availableSeatIDs.filter { $0 != builder && !$0.hasPrefix("local-write-") }.prefix(2))
        }
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func loadHistory() async {
    let project = app.projectID
    guard app.connected, !project.isEmpty else { recentWorkflows = []; return }
    loadingHistory = true
    defer { loadingHistory = false }
    if let workflows = try? await app.engine.call("quorum.workflow.list", ["project": project, "limit": 12]) as? [String: Any],
       project == app.projectID {
      recentWorkflows = workflows["items"] as? [[String: Any]] ?? []
    }
  }

  private func updatePrivacy(_ value: String? = nil) async {
    let project = app.projectID
    guard !project.isEmpty else { return }
    var params = ["project": project]
    if let value { params["network"] = value }
    do {
      let response = try await app.engine.call("quorum.privacy", params) as? [String: Any] ?? [:]
      guard project == app.projectID else { return }
      privacy = response
      if value != nil { await refreshPreview() }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func refreshPreview() async {
    let key = configKey
    previewKey = ""
    preview = [:]
    loadingPreview = false
    guard !isViewingRun, app.connected, configValid else { return }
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

  private func startWorkflow() {
    guard canRun else { return }
    let id = "wfr-" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12)
    runID = id
    running = true
    result = [:]
    liveProgress = [:]
    error = ""
    workflowTask?.cancel()
    progressTask?.cancel()
    let project = app.projectID
    var params = configParams
    params["project"] = project
    params["team"] = [
      "selection": "manual",
      "planner": "",
      "planner_calls": 0,
      "selection_steps": [],
      "builder": builder,
      "reviewers": selectedReviewers,
      "reason": "",
    ] as [String: Any]
    params["task"] = task.trimmingCharacters(in: .whitespacesAndNewlines)
    params["run_id"] = id
    progressTask = Task { await pollProgress(id: id, project: project) }
    workflowTask = Task {
      defer {
        if runID == id {
          running = false
          progressTask?.cancel()
          liveProgress = [:]
          Task { await loadHistory() }
        }
      }
      do {
        let response = try await app.engine.call(
          "quorum.workflow.run", params, timeout: .seconds(7320)
        ) as? [String: Any] ?? [:]
        guard !Task.isCancelled, runID == id else { return }
        if response.isEmpty {
          self.error = "Quorum workflow returned an empty result. Check engine status and resume or retry."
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

  private func reopen(_ id: String) async {
    let project = app.projectID
    runID = id
    error = ""
    do {
      let state = try await app.engine.call("quorum.workflow.status", [
        "project": project, "run_id": id,
      ]) as? [String: Any] ?? [:]
      guard project == app.projectID, runID == id else { return }
      runID = string(state, "run_id", id)
      result = state
      running = state["running"] as? Bool == true
      if running {
        progressTask?.cancel()
        progressTask = Task { await pollProgress(id: runID, project: project) }
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func pollProgress(id: String, project: String) async {
    while !Task.isCancelled && runID == id {
      if let state = try? await app.engine.call("quorum.workflow.status", [
        "project": project, "run_id": id,
      ]) as? [String: Any], !state.isEmpty {
        guard running, runID == id else { return }
        if (state["revision"] as? Int ?? 0) >= (result["revision"] as? Int ?? 0) {
          result = state
        }
        if state["running"] as? Bool == false && workflowTask == nil {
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

  private func cancelWorkflow() {
    let id = runID
    let project = app.projectID
    guard !id.isEmpty, app.connected else { return }
    Task {
      do {
        _ = try await app.engine.call("quorum.workflow.cancel", ["project": project, "run_id": id])
      } catch {
        self.error = error.localizedDescription
      }
    }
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
          Task { await loadHistory() }
        }
      }
      do {
        let response = try await app.engine.call(
          "quorum.workflow.resume", ["project": project, "run_id": id], timeout: .seconds(7320)
        ) as? [String: Any] ?? [:]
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

  private func applyCandidate() {
    let id = runID
    let project = app.projectID
    let digest = string(result, "candidate_digest")
    applying = true
    Task {
      defer { applying = false }
      do {
        let response = try await app.engine.call("quorum.workflow.apply", [
          "project": project, "run_id": id, "candidate_digest": digest,
        ]) as? [String: Any] ?? [:]
        guard id == runID, project == app.projectID else { return }
        result = response
        error = ""
        await loadHistory()
      } catch {
        guard id == runID, project == app.projectID else { return }
        self.error = error.localizedDescription
      }
    }
  }

  private func deleteActiveRun() {
    let id = string(result, "run_id", runID)
    guard !id.isEmpty, app.connected else { return }
    let project = app.projectID
    Task {
      do {
        _ = try await app.engine.call("quorum.workflow.delete", ["project": project, "run_id": id])
        resetToComposer()
        await loadHistory()
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  private func deleteHistoryRun(_ run: [String: Any]) {
    let id = string(run, "run_id")
    guard !id.isEmpty, app.connected else { return }
    let project = app.projectID
    Task {
      do {
        _ = try await app.engine.call("quorum.workflow.delete", ["project": project, "run_id": id])
        await loadHistory()
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  private func resetToComposer() {
    progressTask?.cancel()
    workflowTask?.cancel()
    running = false
    result = [:]
    liveProgress = [:]
    runID = ""
    error = ""
    if target.guest {
      target.regenerateSpace(projectPath: string(app.project, "path"))
    }
    Task { await refreshPreview() }
  }

  private func openRunByIDPrompt() {
    let panel = NSAlert()
    panel.messageText = "Open a Quorum run"
    panel.informativeText = "Paste the run ID or reference from this project."
    let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 340, height: 26))
    panel.accessoryView = field
    panel.window.initialFirstResponder = field
    panel.addButton(withTitle: "Open")
    panel.addButton(withTitle: "Cancel")
    guard panel.runModal() == .alertFirstButtonReturn else { return }
    let id = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !id.isEmpty else { return }
    Task { await reopen(id) }
  }
}
