import AppKit
import SwiftUI

/// Full-page Quorum onboarding, Tier-1 team formation, and live multi-agent Debate Room.
@MainActor
struct QuorumWorkspaceView: View {
  @EnvironmentObject var app: Workspace

  // Verified flagship CLIs grouped cleanly by US Labs and China Labs
  private static let tierOneOrder = ["codex", "claude", "antigravity", "grok"]
  private static let chinaLabOrder = ["qwen", "kimi"]
  private static let retiredAgents: Set<String> = ["gemini"]

  // Goal & workflow setup
  @State private var task = ""
  @State private var target = QuorumTarget()
  @State private var agentOptions = QuorumAgentOptions()
  private var optionMembers: [String] {
    var ids = [builder] + selectedReviewers
    if onExhaustion == "chair_resolve", !chair.isEmpty, !ids.contains(chair) { ids.append(chair) }
    return ids
  }
  @State private var localSeats: [[String: Any]] = []
  @State private var builder = "codex"
  @State private var selectedReviewers: [String] = ["grok", "antigravity"]
  @State private var selectedPhases: Set<String> = ["plan", "build"]
  @State private var checksOnly = false
  @State private var projectFactory: [String: Any] = [:]
  @State private var usingFactory = false
  @State private var useFactoryTeams = false
  @State private var showFactorySave = false
  @State private var serialReviewers = false
  @State private var policy = "severity-gated"
  @State private var mode = "independent_parallel"
  @State private var onExhaustion = "pause"
  @State private var chair = ""
  @State private var maxRounds = 3
  @State private var maxProviderCalls = 24
  @State private var maxWallSeconds = 1800
  @State private var showAdvanced = false
  @State private var rosterTab = "frontier"
  @State private var hasInitializedTeam = false
  @State private var targetGeneration = 0
  @State private var previewDemoTask: Task<Void, Never>?
  @State private var isDemoPreview = false
  @State private var privacy: [String: Any] = [:]

  // Preview & execution state
  @State private var preview: [String: Any] = [:]
  @State private var previewKey = ""
  @State private var previewError = ""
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
      ("claude", "Anthropic"),
      ("antigravity", "Google"),
      ("grok", "xAI"),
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

  private var allSeats: [[String: Any]] {
    let raw = target.guest ? guestSeatCatalog : localSeats
    return raw.filter { !Self.retiredAgents.contains(string($0, "id").lowercased()) }
  }

  private var availableSeatIDs: [String] {
    allSeats
      .filter { ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true }
      .map { string($0, "id") }
      .filter { !$0.isEmpty }
  }

  private var builders: [String] {
    availableSeatIDs.filter { id in
      (!id.hasPrefix("local-") || id.hasPrefix("local-write-"))
        && allSeats.first(where: { string($0, "id") == id })?["builder"] as? Bool != false
    }
  }

  /// Verified US Frontier CLIs (shown in the US Labs tab).
  private var frontierRosterSeats: [[String: Any]] {
    var rows: [[String: Any]] = []
    for id in Self.tierOneOrder {
      if let found = allSeats.first(where: { string($0, "id") == id }) {
        rows.append(found)
      } else {
        let family = id == "codex" ? "OpenAI" : id == "claude" ? "Anthropic" : id == "antigravity" ? "Google" : "xAI"
        rows.append([
          "id": id,
          "family": family,
          "available": target.guest,
          "builder": true,
          "name": agentDisplayName(id),
        ])
      }
    }
    return rows
  }

  /// Verified China Frontier CLIs (shown in the China Labs tab on This Mac).
  private var chinaRosterSeats: [[String: Any]] {
    var rows: [[String: Any]] = []
    for id in Self.chinaLabOrder {
      if let found = allSeats.first(where: { string($0, "id") == id }) {
        rows.append(found)
      } else {
        let family = id == "qwen" ? "Alibaba" : "Moonshot"
        rows.append([
          "id": id,
          "family": family,
          "available": false,
          "builder": true,
          "name": agentDisplayName(id),
        ])
      }
    }
    return rows
  }

  /// Any active Builder or Reviewer selected from a tab other than the one currently visible.
  private func selectedOtherTabSeats(excluding visibleIDs: Set<String>) -> [[String: Any]] {
    guard !target.guest else { return [] }
    let activeIDs = Set(optionMembers).subtracting(visibleIDs)
    guard !activeIDs.isEmpty else { return [] }
    return allSeats.filter { activeIDs.contains(string($0, "id")) }
  }

  private var detectedChinaCount: Int {
    guard !target.guest else { return 0 }
    return Self.chinaLabOrder.filter { availableSeatIDs.contains($0) }.count
  }

  private var qualifiedLocalCount: Int {
    guard !target.guest else { return 0 }
    return allSeats.filter { string($0, "id").hasPrefix("local-") }.count
  }

  private func seatCanonicalIdentity(_ id: String) -> String? {
    guard let seat = allSeats.first(where: { string($0, "id") == id }) else { return nil }
    let canon = string(seat, "canonical_identity")
    return canon.isEmpty ? nil : canon
  }

  private func isReviewerAllowed(_ id: String) -> Bool {
    if id.hasPrefix("local-write-") || id == "kimi" { return false }
    if let seat = allSeats.first(where: { string($0, "id") == id }),
       let allowed = seat["reviewer_allowed"] as? Bool {
      return allowed
    }
    return true
  }

  private var chairCandidates: [String] {
    availableSeatIDs.filter { !$0.hasPrefix("local-") && isReviewerAllowed($0) }
  }

  private var selectedTeamDataDestination: (label: String, isLocalOnly: Bool) {
    if target.guest {
      let name = target.selected?.name ?? "SuperagentOS VM"
      return ("SuperagentOS · \(name) (isolated guest VM)", false)
    }
    if usingFactory && useFactoryTeams {
      return ("This Mac · the saved stage teams receive scoped code", false)
    }
    var active = [builder] + selectedReviewers
    if onExhaustion == "chair_resolve" && !chair.isEmpty {
      active.append(chair)
    }
    let nonEmpty = active.filter { !$0.isEmpty }
    let hasExternal = nonEmpty.contains { !$0.hasPrefix("local-") }
    if !nonEmpty.isEmpty && !hasExternal {
      return ("100% local on This Mac (prompts stay on 127.0.0.1)", true)
    }
    let chairNote = (onExhaustion == "chair_resolve" && !chair.isEmpty && !chair.hasPrefix("local-"))
      ? " (including Chair)"
      : ""
    return ("This Mac · external vendor CLI(s) receive scoped code\(chairNote)", false)
  }

  private func seatTitle(_ id: String) -> String {
    if let seat = allSeats.first(where: { string($0, "id") == id }) {
      let custom = string(seat, "name")
      if !custom.isEmpty { return custom }
    }
    return agentDisplayName(id)
  }

  private var orderedPhases: [String] {
    ["plan", "build", "verify", "release"].filter { selectedPhases.contains($0) }
  }

  private var networkDenied: Bool { string(privacy, "network") == "deny" }
  private var previewRoutes: [[String: Any]] { preview["routes"] as? [[String: Any]] ?? [] }
  private var missingRoutes: [[String: Any]] { previewRoutes.filter { $0["available"] as? Bool != true } }
  private var blockers: [String] { preview["blockers"] as? [String] ?? [] }
  private var isViewingRun: Bool { running || !result.isEmpty || isDemoPreview }

  private var minimumRequiredCalls: Int {
    preview["minimum_calls"] as? Int ?? 0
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
      "max_provider_calls": maxProviderCalls,
      "max_wall_seconds": maxWallSeconds,
      "timeout_s": agentOptions.timeout,
      "agent_options": agentOptions.parameters(optionMembers, guest: target.guest),
    ]
    if target.guest { params["superagentos"] = target.parameters }
    if onExhaustion == "chair_resolve" && !chair.isEmpty { params["chair"] = chair }
    return params
  }

  private var startBlockerMessage: String? {
    if !app.connected { return "Waiting for local SuperQode engine..." }
    if app.projectID.isEmpty { return "Open a Git repository first." }
    if networkDenied { return "Network-dependent Quorum runs are blocked in Privacy options." }
    if task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
      return "Enter a goal above to start Quorum."
    }
    if target.guest {
      if !target.connected { return "Open SuperagentOS.app and leave Local control on." }
      if target.selected == nil { return "Select a SuperagentOS machine." }
      if !target.valid { return "Enter a simple Agent Space name (letters, numbers, hyphens)." }
    }
    if !target.guest && localSeats.isEmpty { return "Detecting local coding agents..." }
    if !builders.contains(builder) { return "Select an available Builder agent." }
    if selectedReviewers.isEmpty { return "Select at least one Reviewer agent." }
    if selectedReviewers.contains(builder) { return "Builder and Reviewer must be different agents." }
    if let badReviewer = selectedReviewers.first(where: { !isReviewerAllowed($0) }) {
      return "\(seatTitle(badReviewer)) is Builder-only and cannot serve as Reviewer."
    }
    if let unavailable = selectedReviewers.first(where: { !availableSeatIDs.contains($0) }) {
      return "\(seatTitle(unavailable)) is not ready on this target."
    }
    if let builderCanon = seatCanonicalIdentity(builder),
       let dupRev = selectedReviewers.first(where: { seatCanonicalIdentity($0) == builderCanon }) {
      return "\(seatTitle(builder)) and \(seatTitle(dupRev)) share the same local model endpoint. Choose two distinct models."
    }
    if orderedPhases.isEmpty { return "Pick a workflow template." }
    if builder == "kimi" && orderedPhases.contains(where: { $0 != "build" }) {
      return "Kimi Code can only run in Build-only workflows until CLI-enforced read-only mode is available."
    }
    if selectedPhases.contains("release") && selectedReviewers.count < 2 && !(usingFactory && useFactoryTeams) {
      return "Release gate requires at least two independent reviewers."
    }
    if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" {
      return "Release gate requires Pause or Chair resolution instead of Accept with dissent."
    }
    if onExhaustion == "chair_resolve" && (chair.isEmpty || !chairCandidates.contains(chair)) {
      return "Choose a Chair agent in Options & privacy, or switch 'If rounds exhaust' to Pause."
    }
    if !previewError.isEmpty {
      return "Readiness check failed: \(previewError)"
    }
    if loadingPreview || previewKey != configKey {
      return "Checking team and repository readiness..."
    }
    if minimumRequiredCalls > 0 && maxProviderCalls < minimumRequiredCalls {
      return "This workflow needs at least \(minimumRequiredCalls) calls (current call limit is \(maxProviderCalls))."
    }
    if let firstBlocker = blockers.first { return firstBlocker }
    if let missing = missingRoutes.first {
      let reason = string(missing, "reason")
      return reason.isEmpty ? "\(agentShortName(string(missing, "id"))) is not ready on the selected target." : reason
    }
    if preview["requires_apply"] as? Bool == true && string(preview, "base_commit").isEmpty {
      return "Build requires at least one Git commit in this repository."
    }
    return nil
  }

  private var canRun: Bool {
    configValid && previewKey == configKey && startBlockerMessage == nil && !running && !applying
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
          HStack(spacing: 12) {
            Image(systemName: "exclamationmark.triangle.fill")
              .font(.system(size: 18))
              .foregroundStyle(.orange)
            Text(error)
              .font(.system(size: 14, weight: .medium))
              .foregroundStyle(.primary)
              .textSelection(.enabled)
            Spacer()
            Button("Dismiss") { error = "" }
              .buttonStyle(.bordered)
              .controlSize(.small)
          }
          .padding(14)
          .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
          .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.orange.opacity(0.65), lineWidth: 1.5))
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
    .sheet(isPresented: $showFactorySave) {
      QuorumFactorySaveSheet(parameters: configParams, source: usingFactory ? projectFactory : nil) {
        Task { await refreshFactory() }
      }
    }
    .onDisappear {
      previewTask?.cancel()
      progressTask?.cancel()
      previewDemoTask?.cancel()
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
              .background(Color.qPanel, in: Capsule())
              .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))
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
              Label(isDemoPreview ? "Back to Setup" : "New Quorum Task", systemImage: isDemoPreview ? "chevron.left" : "plus.circle.fill")
                .font(.system(size: 14, weight: .semibold))
                .padding(.horizontal, 12).padding(.vertical, 6)
            }
            .buttonStyle(.plain)
            .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.25))
            .disabled((running && !isDemoPreview) || applying)
          } else {
            Button {
              launchDemoPreview()
            } label: {
              Label("Preview Debate Room", systemImage: "sparkles")
                .font(.system(size: 14, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
            .help("See the animated Debate Room, Agreement Score, and Agent Outputs without running live models.")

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
      VStack(alignment: .leading, spacing: 14) {
        Text("Start your first multi-agent Quorum")
          .font(.system(size: 24, weight: .bold))
        Text("Open any Git repository to let Codex, Claude Code, Google Antigravity, and Grok collaborate on your Mac or inside an isolated SuperagentOS VM.")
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
            .font(.system(size: 16, weight: .bold))
            .padding(.horizontal, 18).padding(.vertical, 10)
        }
        .buttonStyle(.plain)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.3))
      }
      .padding(24)
      .frame(maxWidth: .infinity, alignment: .leading)
      .outlinedSurface(radius: 16)

      HStack(alignment: .top, spacing: 16) {
        onboardingStep("1", "Describe one goal", "Pick a template like Plan -> Build or Plan -> Build -> Test.")
        onboardingStep("2", "Pick target & team", "Choose This Mac or SuperagentOS, then pick your Builder and Reviewers.")
        onboardingStep("3", "Watch the live debate", "See each agent take turns, track panel agreement, and inspect every trace in SuperTrace.")
      }
    }
  }

  private func onboardingStep(_ num: String, _ title: String, _ detail: String) -> some View {
    VStack(alignment: .leading, spacing: 10) {
      Text("STEP \(num)")
        .font(.system(size: 12, weight: .bold, design: .monospaced))
        .foregroundStyle(Brand.gradient)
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

        VStack(alignment: .leading, spacing: 10) {
          HStack {
            Text("Workflow template").font(.system(size: 13.5, weight: .semibold)).foregroundStyle(.secondary)
            Spacer()
            Button(usingFactory ? "Export Factory…" : "Save or export Factory…") { showFactorySave = true }
              .accessibilityIdentifier("quorum.factory.save")
              .disabled(usingFactory ? string(projectFactory, "digest").isEmpty : selectedReviewers.isEmpty || builder.isEmpty)
              .help(usingFactory ? "Export the saved Factory YAML with all custom stages." : "Preview YAML, save to this project or export a copy.")
            Menu("All templates") {
              ForEach(QuorumTemplate.allCases) { tpl in
                Button {
                  usingFactory = false
                  selectedPhases = tpl.phases
                  checksOnly = tpl.testsOnly
                } label: {
                  Text(tpl.rawValue)
                }
              }
            }
            .controlSize(.regular)
            .fixedSize()
          }
          LazyVGrid(columns: [GridItem(.adaptive(minimum: 172), spacing: 10)], spacing: 10) {
            templateCard(.plan, title: "Plan only", detail: "Discuss a plan")
            templateCard(.build, title: "Build and review", detail: "Small edits · skip planning")
            templateCard(.planBuild, title: "Plan → Build", detail: "Plan, build and review")
            templateCard(.planBuildTest, title: "Plan → Build → Test", detail: "Run SuperGauge checks")
            templateCard(.release, title: "Release gate", detail: "Verify and review release")
          }
          if projectFactory["exists"] as? Bool == true {
            QuorumFactoryCard(info: projectFactory, selected: usingFactory, useFactoryTeams: $useFactoryTeams,
              stages: preview["stages"] as? [[String: Any]] ?? [],
              choose: chooseFactory, reload: { Task { await refreshFactory() } })
          }
          if !usingFactory && selectedPhases == QuorumTemplate.build.phases {
            Text("Reviewers see the diff and a file comparison for documentation edits. Choose Build → Test under All templates to run SuperGauge.")
              .font(.caption).foregroundStyle(.secondary)
          } else if target.guest && checksOnly && selectedPhases.contains("verify") {
            Text("SuperGauge checks each build before review and tests the approved change again.")
              .font(.caption).foregroundStyle(.secondary)
          }
        }
      }
      .padding(20)
      .outlinedSurface(radius: 16)

      // 2. Spacious 2-Column Setup: Where to Run + Tier-1 Team Builder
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

      // 3. Clear Readiness & Prominent Brand-Bordered Launch Bar
      launchActionBar
    }
  }

  private func templateCard(_ template: QuorumTemplate, title: String, detail: String) -> some View {
    let selected = !usingFactory && selectedPhases == template.phases && checksOnly == template.testsOnly
    return Button {
      usingFactory = false
      selectedPhases = template.phases
      checksOnly = template.testsOnly
    } label: {
      VStack(alignment: .leading, spacing: 5) {
        HStack(spacing: 7) {
          Image(systemName: selected ? "checkmark.circle.fill" : "circle")
            .font(.system(size: 15))
            .foregroundStyle(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.45)))
          Text(title)
            .font(.system(size: 15, weight: .bold))
            .foregroundStyle(.primary)
            .lineLimit(1)
            .minimumScaleFactor(0.82)
        }
        Text(detail)
          .font(.system(size: 13))
          .foregroundStyle(.secondary)
          .lineLimit(2)
      }
      .padding(.horizontal, 14).padding(.vertical, 12)
      .frame(maxWidth: .infinity, minHeight: 72, alignment: .leading)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 11, style: .continuous)
          .strokeBorder(
            selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
            lineWidth: selected ? 1.25 : 1
          )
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
      targetGeneration += 1
      if isGuest {
        rosterTab = "frontier"
        serialReviewers = false
        target.regenerateSpace(projectPath: string(app.project, "path"))
        let validGuestIDs = Set(guestSeatCatalog.map { string($0, "id") })
        if !validGuestIDs.contains(builder) {
          builder = "codex"
        }
        selectedReviewers = selectedReviewers.filter { validGuestIDs.contains($0) && $0 != builder }
        if selectedReviewers.isEmpty {
          selectedReviewers = ["grok", "antigravity"].filter { $0 != builder }
        }
        if !chair.isEmpty && !validGuestIDs.contains(chair) {
          chair = ""
        }
      } else {
        target.connected = false
        serialReviewers = true
        Task { await loadLocalSeats() }
      }
    }
  }

  private func agentTermsNote(for id: String) -> String? {
    switch id {
    case "claude":
      return "Check Anthropic terms before automated use."
    case "antigravity":
      return "Check Google terms; use with Antigravity harness only."
    case "kimi":
      return "Builder only: Kimi CLI runs with automatic permissions in prompt mode."
    default:
      return nil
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
            Task { await loadLocalSeats(refreshReadiness: true); await refreshPreview() }
          } label: {
            Image(systemName: "arrow.clockwise")
          }
          .buttonStyle(.bordered)
          .controlSize(.regular)
          .help("Refresh detected coding agents and clear cached sign-in status")
        }
      }

      // Persistent selected team and data-destination banner visible from every tab
      VStack(alignment: .leading, spacing: 5) {
        let dest = selectedTeamDataDestination
        HStack(spacing: 8) {
          Image(systemName: dest.isLocalOnly ? "lock.shield.fill" : (target.guest ? "desktopcomputer" : "network"))
            .font(.system(size: 12.5))
            .foregroundStyle(dest.isLocalOnly ? Color.green : Color.secondary)
          Text(dest.label)
            .font(.system(size: 12.5, weight: .semibold))
            .foregroundStyle(dest.isLocalOnly ? .primary : .secondary)
          Spacer()
        }
        let chairSummary = (onExhaustion == "chair_resolve" && !chair.isEmpty)
          ? "  ·  Chair: \(seatTitle(chair))"
          : ""
        Text(
          "Builder: \(builder.isEmpty ? "None" : seatTitle(builder))  ·  Reviewers: \(selectedReviewers.isEmpty ? "None selected" : selectedReviewers.map(seatTitle).joined(separator: ", "))\(chairSummary)"
        )
        .font(.system(size: 12))
        .foregroundStyle(.secondary)
        .lineLimit(2)
      }
      .padding(.horizontal, 12).padding(.vertical, 9)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 9, style: .continuous))
      .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).strokeBorder(Color.primary.opacity(0.10), lineWidth: 1))

      // Prominent inline 3-tab switcher on This Mac: US Labs, China Labs, and Local AI Models
      if !target.guest {
        HStack(spacing: 10) {
          rosterTabButton(
            id: "frontier",
            icon: "terminal",
            title: "US Labs",
            badge: "Codex · Claude · Antigravity · Grok"
          )
          rosterTabButton(
            id: "china",
            icon: "globe.asia.australia",
            title: "China Labs",
            badge: detectedChinaCount > 0 ? "\(detectedChinaCount) ready · Qwen · Kimi" : "Qwen Code · Kimi Code"
          )
          rosterTabButton(
            id: "local",
            icon: "cpu",
            title: "Local AI Models",
            badge: qualifiedLocalCount > 0 ? "\(qualifiedLocalCount) verified" : "Ollama · LM Studio · MLX · llama.cpp"
          )
        }
      }

      if target.guest || rosterTab == "frontier" {
        // Clean 1-click Team Presets (neutral surface + brand border when active)
        FlowLayout(spacing: 8) {
          teamPresetButton("Codex + Grok + Antigravity", lead: "codex", reviewers: ["grok", "antigravity"])
          teamPresetButton("Codex + Claude", lead: "codex", reviewers: ["claude"])
          teamPresetButton("Claude + Codex + Grok", lead: "claude", reviewers: ["codex", "grok"])
        }

        Text("Pick one Builder (writes code) and at least one independent Reviewer. You can mix seats across tabs.")
          .font(.system(size: 13))
          .foregroundStyle(.secondary)

        // US Labs 4-Agent Roster
        VStack(spacing: 10) {
          ForEach(Array(frontierRosterSeats.enumerated()), id: \.offset) { _, seat in
            agentSelectionRow(seat)
          }
        }

        // Selected seats from China Labs or Local AI remain visible when mixing teams
        let crossTabSeats = selectedOtherTabSeats(excluding: Set(Self.tierOneOrder))
        if !crossTabSeats.isEmpty {
          VStack(alignment: .leading, spacing: 8) {
            Text("Also active in this team")
              .font(.system(size: 12.5, weight: .semibold))
              .foregroundStyle(.secondary)
            ForEach(Array(crossTabSeats.enumerated()), id: \.offset) { _, seat in
              agentSelectionRow(seat)
            }
          }
        }

        if !target.guest {
          // Clear, prominent inline callout to switch to Local AI Models in the same window
          Button {
            withAnimation(.easeInOut(duration: 0.18)) { rosterTab = "local" }
          } label: {
            HStack(spacing: 12) {
              Image(systemName: "cpu.fill")
                .font(.system(size: 18))
                .foregroundStyle(Brand.gradient)
              VStack(alignment: .leading, spacing: 2) {
                Text("Want to use local models instead, or mix local + frontier?")
                  .font(.system(size: 14, weight: .bold))
                  .foregroundStyle(.primary)
                Text("Run Ollama, LM Studio, MLX, or llama.cpp as a local Builder or Reviewer right on This Mac.")
                  .font(.system(size: 12.5))
                  .foregroundStyle(.secondary)
              }
              Spacer()
              HStack(spacing: 4) {
                Text("Local AI Models")
                  .font(.system(size: 13, weight: .semibold))
                Image(systemName: "arrow.right")
                  .font(.system(size: 12, weight: .semibold))
              }
              .foregroundStyle(Brand.gradient)
            }
            .padding(.horizontal, 14).padding(.vertical, 12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.2))
            .contentShape(Rectangle())
          }
          .buttonStyle(.plain)
        } else {
          Text("China Labs (Qwen Code, Kimi Code) and Local GPU models run on This Mac.")
            .font(.system(size: 12))
            .foregroundStyle(.secondary)
        }
      } else if rosterTab == "china" {
        FlowLayout(spacing: 8) {
          teamPresetButton("Kimi + Qwen (Build)", lead: "kimi", reviewers: ["qwen"], phasesOverride: ["build"])
          teamPresetButton("Qwen + Codex", lead: "qwen", reviewers: ["codex"])
          teamPresetButton("Kimi + Qwen + Codex (Build)", lead: "kimi", reviewers: ["qwen", "codex"], phasesOverride: ["build"])
        }

        Text("Verified official CLIs from Alibaba (Qwen Code) and Moonshot (Kimi Code). Sign in via each CLI (`qwen` /auth, `kimi` /login); mix freely with US Labs or Local AI.")
          .font(.system(size: 13))
          .foregroundStyle(.secondary)

        VStack(spacing: 10) {
          ForEach(Array(chinaRosterSeats.enumerated()), id: \.offset) { _, seat in
            agentSelectionRow(seat)
          }
        }

        let crossTabSeats = selectedOtherTabSeats(excluding: Set(Self.chinaLabOrder))
        if !crossTabSeats.isEmpty {
          VStack(alignment: .leading, spacing: 8) {
            Text("Also active in this team")
              .font(.system(size: 12.5, weight: .semibold))
              .foregroundStyle(.secondary)
            ForEach(Array(crossTabSeats.enumerated()), id: \.offset) { _, seat in
              agentSelectionRow(seat)
            }
          }
        }
      } else {
        // Inline Local AI Models panel right inside the same window
        QuorumLocalModelsPanel(
          builder: $builder,
          selectedReviewers: $selectedReviewers,
          isLocalTargetActive: { !target.guest },
          targetGeneration: { targetGeneration }
        ) {
          await loadLocalSeats()
          await refreshPreview()
        }
        let activeCLIs = optionMembers.filter { QuorumAgentOptions.efforts[$0] != nil }
        if !activeCLIs.isEmpty {
          Text("Also active in this team").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
          ForEach(activeCLIs, id: \.self) { id in
            if let seat = allSeats.first(where: { string($0, "id") == id }) {
              agentSelectionRow(seat)
            }
          }
        }
      }
      Divider()
      QuorumAgentSettings(options: $agentOptions, members: optionMembers,
        guest: target.guest, wallSeconds: maxWallSeconds)
    }
    .padding(18)
    .outlinedSurface(radius: 14)
  }

  private func rosterTabButton(id: String, icon: String, title: String, badge: String) -> some View {
    let active = rosterTab == id
    return Button {
      withAnimation(.easeInOut(duration: 0.16)) { rosterTab = id }
    } label: {
      HStack(spacing: 8) {
        Image(systemName: icon)
          .font(.system(size: 14, weight: .semibold))
          .foregroundStyle(active ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary))
        VStack(alignment: .leading, spacing: 1) {
          Text(title)
            .font(.system(size: 14, weight: active ? .bold : .semibold))
            .foregroundStyle(active ? .primary : .secondary)
          Text(badge)
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
            .lineLimit(1)
        }
        Spacer(minLength: 4)
      }
      .padding(.horizontal, 13).padding(.vertical, 9)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 10, style: .continuous)
          .strokeBorder(
            active ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
            lineWidth: active ? 1.25 : 1
          )
      )
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
  }

  private func agentSelectionRow(_ seat: [String: Any]) -> some View {
    let id = string(seat, "id")
    let isLocal = id.hasPrefix("local-")
    let isBuilder = builder == id
    let isReviewer = selectedReviewers.contains(id)
    let showReasoning = optionMembers.contains(id) && QuorumAgentOptions.efforts[id] != nil
    let available = availableSeatIDs.contains(id)
    let canBuild = builders.contains(id)
    let reviewerAllowed = isReviewerAllowed(id)
    let family = string(seat, "family", isLocal ? "Local Model" : "CLI")
    let displayName = string(seat, "name").isEmpty ? agentDisplayName(id) : string(seat, "name")
    let route = previewRoutes.first { string($0, "id") == id }
    let routeReady = route?["available"] as? Bool
    let status = string(seat, "status")
    let account = string(seat, "account")
    let installed = seat["installed"] as? Bool ?? available
    let seatReason = string(seat, "reason")
    let terms = agentTermsNote(for: id)

    let statusBadge: (text: String, color: Color)? = {
      if routeReady == true { return nil }
      if account == "auth_required" || status == "auth_required" || status == "sign_in_required" {
        return ("Sign in required", .orange)
      }
      if account == "quota_exhausted" || status == "quota_exhausted" {
        return ("Usage exhausted", .orange)
      }
      if account == "rate_limited" || status == "rate_limited" {
        return ("Rate limited", .orange)
      }
      if !available {
        return (installed ? "Unavailable" : "Not installed", .secondary)
      }
      return nil
    }()

    let identity = HStack(spacing: 12) {
      QuorumMemberMark(id: id, seat: seat, size: 36)
        .opacity(available ? 1 : 0.45)

      VStack(alignment: .leading, spacing: 3) {
        HStack(spacing: 7) {
          Text(displayName)
            .font(.system(size: 16, weight: .bold))
            .foregroundStyle(available ? .primary : .secondary)
            .lineLimit(1)
          if let routeReady {
            Circle()
              .fill(routeReady ? Color.green : Color.orange)
              .frame(width: 7, height: 7)
          }
          if let badge = statusBadge {
            Text(badge.text)
              .font(.system(size: 11.5, weight: .semibold))
              .foregroundStyle(badge.color)
          }
        }
        let model = showReasoning ? agentOptions.model(id, guest: target.guest) : ""
        let detail = model.isEmpty ? (target.guest ? "SuperagentOS" : "Local CLI") : model
        Text(isLocal ? family : "\(family) · \(detail)")
          .font(.system(size: 12.5))
          .foregroundStyle(.secondary)
          .lineLimit(2)
        if !available && installed && !seatReason.isEmpty {
          Text(seatReason)
            .font(.system(size: 11.5))
            .foregroundStyle(.orange)
            .lineLimit(2)
        } else if let terms {
          Text(terms)
            .font(.system(size: 11.5))
            .foregroundStyle(.secondary.opacity(0.85))
            .lineLimit(2)
        }
        if showReasoning {
          QuorumReasoningPicker(options: $agentOptions, id: id, guest: target.guest)
            .padding(.top, 2)
        }
      }
    }
    let roles = HStack(spacing: 8) {
      Button {
        selectBuilder(id)
      } label: {
        Text(isBuilder ? "Builder ✓" : "Builder")
          .font(.system(size: 13, weight: isBuilder ? .bold : .medium))
          .foregroundStyle(isBuilder ? .primary : .secondary)
          .frame(width: 86).padding(.vertical, 7)
          .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
          .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
              .strokeBorder(
                isBuilder ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.16)),
                lineWidth: isBuilder ? 1.3 : 1
              )
          )
      }
      .buttonStyle(.plain)
      .disabled(!canBuild)
      .opacity(canBuild ? 1 : 0.4)

      Button {
        toggleReviewer(id)
      } label: {
        Text(isReviewer ? "Reviewer ✓" : "Reviewer")
          .font(.system(size: 13, weight: isReviewer ? .bold : .medium))
          .foregroundStyle(isReviewer ? .primary : .secondary)
          .frame(width: 100).padding(.vertical, 7)
          .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
          .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
              .strokeBorder(
                isReviewer ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.16)),
                lineWidth: isReviewer ? 1.3 : 1
              )
          )
      }
      .buttonStyle(.plain)
      .disabled(!available || isBuilder || !reviewerAllowed)
      .opacity((!available || isBuilder || !reviewerAllowed) ? 0.4 : 1)
      .help(reviewerAllowed ? "Assign as independent Reviewer" : "Builder only until CLI-enforced read-only mode is available.")
    }
    .fixedSize()
    return ViewThatFits(in: .horizontal) {
      HStack(spacing: 10) {
        identity.frame(minWidth: 228, idealWidth: 228, maxWidth: .infinity, alignment: .leading)
        roles
      }
      VStack(alignment: .leading, spacing: 10) {
        identity
        roles.frame(maxWidth: .infinity, alignment: .trailing)
      }
    }
    .padding(.horizontal, 14).padding(.vertical, 11)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 11, style: .continuous)
        .strokeBorder(Color.primary.opacity(0.12), lineWidth: 1)
    )
  }

  private func teamPresetButton(_ title: String, lead: String, reviewers: [String], phasesOverride: Set<String>? = nil) -> some View {
    let available = Set(availableSeatIDs)
    let supported = builders.contains(lead) && reviewers.allSatisfy { available.contains($0) && isReviewerAllowed($0) }
    let active = builder == lead && Set(selectedReviewers) == Set(reviewers) && (phasesOverride == nil || selectedPhases == phasesOverride)
    return Button {
      builder = lead
      selectedReviewers = reviewers
      if let phasesOverride {
        usingFactory = false
        selectedPhases = phasesOverride
        checksOnly = false
      }
    } label: {
      Text(title)
        .font(.system(size: 12.5, weight: active ? .bold : .medium))
        .foregroundStyle(active ? .primary : .secondary)
        .padding(.horizontal, 11).padding(.vertical, 6)
        .background(Color.qPanel, in: Capsule())
        .overlay(
          Capsule().strokeBorder(
            active ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
            lineWidth: active ? 1.2 : 1
          )
        )
    }
    .buttonStyle(.plain)
    .disabled(!supported)
    .opacity(supported ? 1 : 0.4)
  }

  private func selectBuilder(_ id: String) {
    let previous = builder
    builder = id
    if let canon = seatCanonicalIdentity(id) {
      selectedReviewers.removeAll { seatCanonicalIdentity($0) == canon }
    }
    if let i = selectedReviewers.firstIndex(of: id) {
      if previous.hasPrefix("local-write-") || !isReviewerAllowed(previous) {
        selectedReviewers.remove(at: i)
      } else if let prevCanon = seatCanonicalIdentity(previous), prevCanon == seatCanonicalIdentity(id) {
        selectedReviewers.remove(at: i)
      } else {
        selectedReviewers[i] = previous
      }
    }
    if chair == id { chair = "" }
  }

  private func toggleReviewer(_ id: String) {
    guard id != builder, isReviewerAllowed(id) else { return }
    if let bCanon = seatCanonicalIdentity(builder), bCanon == seatCanonicalIdentity(id) { return }
    if selectedReviewers.contains(id) {
      selectedReviewers.removeAll { $0 == id }
    } else {
      if let canon = seatCanonicalIdentity(id) {
        selectedReviewers.removeAll { seatCanonicalIdentity($0) == canon }
      }
      selectedReviewers.append(id)
    }
  }

  // MARK: - Launch Bar & Optional Advanced Settings

  private var launchActionBar: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(alignment: .center, spacing: 16) {
        VStack(alignment: .leading, spacing: 5) {
          let reviewerText = selectedReviewers.isEmpty
            ? "Choose at least one reviewer"
            : selectedReviewers.map(seatTitle).joined(separator: ", ")
          Text("\(seatTitle(builder)) (Builder) + \(reviewerText) (Reviewers)")
            .font(.system(size: 16, weight: .bold))
          HStack(spacing: 8) {
            Text(target.guest
              ? "SuperagentOS · \(target.selected?.name ?? "Select machine")"
              : "This Mac")
            if let minimum = preview["minimum_calls"] as? Int {
              Text("· \(minimum) min / \(maxProviderCalls) limit · up to \(maxWallSeconds / 60) min")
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
          .foregroundStyle(canRun ? Color.white : Color.secondary)
          .padding(.horizontal, 22).padding(.vertical, 12)
          .background(
            canRun ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.08)),
            in: RoundedRectangle(cornerRadius: 11, style: .continuous)
          )
        }
        .buttonStyle(.plain)
        .disabled(!canRun)
      }

      if let reason = startBlockerMessage {
        HStack(spacing: 10) {
          Image(systemName: task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "info.circle" : "exclamationmark.triangle.fill")
            .foregroundStyle(task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? Color.secondary : Color.orange)
          Text(reason)
            .font(.system(size: 14))
            .foregroundStyle(task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? Color.secondary : Color.orange)
            .textSelection(.enabled)
          Spacer()
          if builder == "kimi" && orderedPhases.contains(where: { $0 != "build" }) {
            Button("Switch to Build only") {
              usingFactory = false
              selectedPhases = ["build"]
              checksOnly = false
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.small)
          }
          if minimumRequiredCalls > 0 && maxProviderCalls < minimumRequiredCalls {
            Button("Raise limit to \(minimumRequiredCalls)") {
              maxProviderCalls = minimumRequiredCalls
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.small)
          }
          if !previewError.isEmpty || !blockers.isEmpty || !missingRoutes.isEmpty {
            Button(previewError.isEmpty ? "Check again" : "Retry check") {
              Task { await loadLocalSeats(refreshReadiness: true); await refreshPreview() }
            }
              .buttonStyle(.bordered)
              .controlSize(.small)
              .disabled(loadingPreview)
          }
        }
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
      Toggle("Block network-dependent Quorum runs for this project", isOn: Binding(
        get: { networkDenied },
        set: { value in Task { await updatePrivacy(value ? "deny" : "selected") } }
      ))
      .toggleStyle(.switch)
      .font(.system(size: 14))
      .disabled(privacy["locked"] as? Bool == true)

      HStack(spacing: 16) {
        Picker("Voting policy", selection: $policy) {
          Text("Severity gated").tag("severity-gated")
          Text("Unanimous").tag("unanimous")
          Text("Majority").tag("majority")
        }.controlSize(.large)

        Picker("If rounds exhaust", selection: $onExhaustion) {
          Text("Pause for decision").tag("pause")
          Text("Chair resolves").tag("chair_resolve")
          Text("Accept with dissent").tag("accept_with_dissent")
        }.controlSize(.large)

        if onExhaustion == "chair_resolve" {
          Picker("Chair", selection: $chair) {
            Text("Choose chair").tag("")
            ForEach(chairCandidates, id: \.self) { id in Text(seatTitle(id)).tag(id) }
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

  // MARK: - Active Run & Debate Room View

  private var activeRunView: some View {
    VStack(alignment: .leading, spacing: 20) {
      VStack(alignment: .leading, spacing: 14) {
        HStack(alignment: .top, spacing: 14) {
          VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 10) {
              let status = running ? "running" : string(result, "status", "running")
              let dot: Color = status.hasPrefix("completed") ? .green : (status == "running" ? Brand.pink : (status == "paused" ? .orange : .red))
              HStack(spacing: 6) {
                if running {
                  ProgressView().controlSize(.mini)
                } else {
                  Circle().fill(dot).frame(width: 8, height: 8)
                }
                Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
                  .font(.system(size: 13, weight: .bold))
              }
              .padding(.horizontal, 11).padding(.vertical, 5)
              .background(Color.qPanel, in: Capsule())
              .overlay(
                Capsule().strokeBorder(
                  running ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(dot.opacity(0.6)),
                  lineWidth: 1.2
                )
              )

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
              Text(QuorumReviewStatus.message(for: result))
                .font(.system(size: 14))
                .foregroundStyle(string(result, "status") == "failed" ? Color.red : Color.secondary)
                .textSelection(.enabled)
            }
          }

          Spacer(minLength: 12)

          HStack(spacing: 10) {
            if isDemoPreview {
              if !running {
                Button {
                  launchDemoPreview()
                } label: {
                  Label("Replay Preview", systemImage: "arrow.counterclockwise")
                    .font(.system(size: 14, weight: .semibold))
                }
                .buttonStyle(.bordered)
                .controlSize(.large)
              }
            } else {
              if !runID.isEmpty {
                Button {
                  app.openSessionTrace(runID, source: .quorum)
                } label: {
                  Label("Open in SuperTrace", systemImage: "waveform.path.ecg")
                    .font(.system(size: 14, weight: .semibold))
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
                    Label(result["pending_human_gate"] == nil ? "Resume" : "Approve and resume", systemImage: "play.fill")
                  }
                  .buttonStyle(.bordered)
                  .controlSize(.large)
                  .disabled(!app.connected)
                }
                if result["can_apply"] as? Bool == true {
                  Button {
                    confirmApply = true
                  } label: {
                    HStack(spacing: 6) {
                      Image(systemName: "checkmark.circle.fill")
                      Text("Apply Changes...")
                    }
                    .font(.system(size: 14, weight: .bold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 16).padding(.vertical, 9)
                    .background(Brand.gradient, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
                  }
                  .buttonStyle(.plain)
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
        }

        if !running && !result.isEmpty {
          Divider()
          QuorumOutcome(run: result)
          if result["can_apply"] as? Bool == true {
            applyEvidenceStrip
          }
        }
        if isDemoPreview {
          HStack(spacing: 8) {
            Image(systemName: "sparkles")
              .foregroundStyle(Brand.gradient)
            Text("Simulated UI preview using a predetermined SuperagentOS example (zero live model calls).")
              .font(.system(size: 12.5, weight: .medium))
              .foregroundStyle(.secondary)
          }
          .padding(.horizontal, 12).padding(.vertical, 8)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 8))
        }
      }
      .padding(20)
      .outlinedSurface(radius: 16)

      // Animated Debate Room + Agreement Score + Expandable Agent Outputs + Live Transcript
      if !result.isEmpty {
        QuorumCollaborationBoard(run: result, showFeed: true)
      } else {
        HStack(spacing: 14) {
          ProgressView()
          VStack(alignment: .leading, spacing: 3) {
            Text(target.guest
              ? "Connecting to SuperagentOS (\(target.selected?.name ?? "VM"))..."
              : "Convening your agent team...")
              .font(.system(size: 16, weight: .semibold))
            Text(target.guest
              ? "Pushing filtered project snapshot into /work/\(target.space) over private VSOCK and saving base checkpoint. Your Mac checkout stays untouched."
              : "Preparing isolated workspace and starting the first turn. Full traces remain available in SuperTrace.")
              .font(.system(size: 13.5))
              .foregroundStyle(.secondary)
          }
        }
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .leading)
        .outlinedSurface(radius: 14)
      }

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
              WorkflowRoundDetails(
                stage: stage,
                evidenceStale: result["evidence_stale"] as? Bool == true,
                agents: result["agents"] as? [String: [String: Any]] ?? [:]
              )
              if !string(stage, "artifact").isEmpty {
                let artifact = string(stage, "artifact")
                let isBuild = string(stage, "kind") == "build"
                DisclosureGroup(isBuild ? "Full proposed changes" : "Shared plan") {
                  if isBuild {
                    ResponseCodeBlock(language: "diff", code: artifact)
                      .padding(.top, 6)
                  } else {
                    ScrollView {
                      ResponseDocument(text: artifact)
                        .padding(.vertical, 6)
                    }
                    .frame(maxHeight: 380)
                  }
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

  private var applyEvidenceStrip: some View {
    let stages = result["stages"] as? [[String: Any]] ?? []
    let buildStage = stages.first { string($0, "kind") == "build" } ?? [:]
    let digest = string(result, "candidate_digest", string(buildStage, "candidate_digest"))
    let shortDigest = digest.isEmpty ? "" : String(digest.prefix(19))
    let agentsMap = result["agents"] as? [String: [String: Any]] ?? [:]
    let reviewers = agentsMap.keys.filter { string(agentsMap[$0] ?? [:], "role") != "lead" }
      .sorted().map { agentFloorLabel($0, agents: agentsMap) }
    let verified = result["verified"] as? Bool == true && result["evidence_stale"] as? Bool != true
    return HStack(spacing: 12) {
      Image(systemName: verified ? "checkmark.seal.fill" : "doc.text.magnifyingglass")
        .foregroundStyle(verified ? Color.green : Color.orange)
      VStack(alignment: .leading, spacing: 2) {
        Text("Reviewed candidate ready for explicit Apply")
          .font(.system(size: 13, weight: .bold))
        HStack(spacing: 8) {
          if !shortDigest.isEmpty {
            Text("Digest \(shortDigest)")
              .font(.system(size: 11.5, design: .monospaced))
          }
          if !reviewers.isEmpty {
            Text("· Reviewed by \(reviewers.joined(separator: ", "))")
              .font(.system(size: 11.5))
          }
          Text(verified ? "· SuperGauge checks passed" : "· Unverified (inspect diff before Apply)")
            .font(.system(size: 11.5, weight: .medium))
            .foregroundStyle(verified ? Color.green : Color.orange)
        }
        .foregroundStyle(.secondary)
      }
      Spacer()
    }
    .padding(.horizontal, 12).padding(.vertical, 9)
    .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 9))
    .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
  }

  private var progressSummary: String {
    let step = string(liveProgress, "step")
    let stage = string(liveProgress, "stage").uppercased()
    let rawMember = string(liveProgress, "member")
    let agentsMap = result["agents"] as? [String: [String: Any]] ?? [:]
    let member = rawMember.isEmpty ? "" : agentFloorLabel(rawMember, agents: agentsMap)
    let calls = liveProgress["provider_calls"] as? Int ?? 0
    let maxCalls = liveProgress["max_provider_calls"] as? Int ?? maxProviderCalls
    let budget = maxCalls > 0 ? " · \(calls)/\(maxCalls) calls" : ""
    switch step {
    case "agent_call": return "\(stage): \(member) has the floor\(budget)..."
    case "build_call": return "\(stage): \(member) is building the candidate patch\(budget)..."
    case "build_review": return "\(stage): reviewers are evaluating the candidate\(budget)..."
    default: return "Coordinating agent debate\(budget)..."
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
          let dot: Color = run["verified"] as? Bool == true || status == "completed" ? .green : (status == "paused" ? .orange : (status == "running" ? Brand.pink : .red))
          HStack(spacing: 14) {
            HStack(spacing: 6) {
              Circle().fill(dot).frame(width: 7, height: 7)
              Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
                .font(.system(size: 13, weight: .semibold))
            }
            .padding(.horizontal, 10).padding(.vertical, 5)
            .background(Color.qPanel, in: Capsule())
            .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))
            .frame(width: 112, alignment: .leading)

            VStack(alignment: .leading, spacing: 4) {
              Text(string(run, "task", id))
                .font(.system(size: 15, weight: .semibold))
                .lineLimit(1)
              HStack(spacing: 8) {
                Label(isGuest ? "SuperagentOS" : "This Mac", systemImage: isGuest ? "lock.shield" : "laptopcomputer")
                  .font(.system(size: 12, weight: .medium))
                  .foregroundStyle(.secondary)
                if let summary = run["agents_summary"] as? [[String: Any]], !summary.isEmpty {
                  let labels = summary.map { item -> String in
                    let mdl = string(item, "model", string(item, "display_name"))
                    let eng = string(item, "engine_label")
                    if !mdl.isEmpty { return eng.isEmpty ? mdl : "\(eng) · \(mdl)" }
                    return agentShortName(string(item, "id"))
                  }
                  Text("· " + labels.joined(separator: " + "))
                    .font(.system(size: 12, weight: .medium))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                }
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

            Button("Open") { Task { await reopen(id) } }
              .buttonStyle(.bordered)
              .controlSize(.regular)

            Button {
              app.openSessionTrace(id, source: .quorum)
            } label: {
              Label("SuperTrace", systemImage: "waveform.path.ecg")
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

  private func chooseFactory() {
    guard projectFactory["valid"] as? Bool == true,
      let stages = projectFactory["stages"] as? [[String: Any]] else { return }
    usingFactory = true
    useFactoryTeams = false
    selectedPhases = Set(stages.map { string($0, "phase") == "qa" ? "verify" : string($0, "phase") })
    let rules = stages.compactMap { $0["quorum"] as? [String: Any] }
    checksOnly = rules.contains { $0["checks_only"] as? Bool == true }
    if let first = rules.first {
      if let destination = first["execution_target"] as? String {
        target.guest = destination == "superagentos"
      }
      if let lead = first["builder"] as? String,
         let panel = first["members"] as? [String], !panel.isEmpty,
         rules.allSatisfy({ string($0, "builder") == lead && ($0["members"] as? [String]) == panel }) {
        builder = lead
        selectedReviewers = panel
      }
      if let cap = rules.compactMap({ $0["max_review_rounds"] as? Int }).max() { maxRounds = cap }
      if let rule = first["policy"] as? String { policy = rule }
    }
  }

  private func refreshFactory() async {
    let project = app.projectID
    guard !project.isEmpty else { return }
    do {
      let response = try await app.engine.call("quorum.factory.inspect", ["project": project])
      guard !Task.isCancelled, project == app.projectID else { return }
      projectFactory = response as? [String: Any] ?? [:]
      let requested = app.factoryQuorumProject == project
      if requested { app.factoryQuorumProject = "" }
      if requested || usingFactory {
        if projectFactory["valid"] as? Bool == true {
          chooseFactory()
        } else {
          usingFactory = false
          self.error = string(projectFactory, "error", "Save the Factory definition in Factory Studio first.")
        }
      }
    } catch {
      if !Task.isCancelled { self.error = error.localizedDescription }
    }
  }

  private func loadInitial() async {
    await updatePrivacy()
    await loadLocalSeats()
    await loadHistory()
    await refreshFactory()
    await refreshPreview()
  }

  private func loadLocalSeats(refreshReadiness: Bool = false) async {
    guard app.connected, !app.projectID.isEmpty else { return }
    do {
      var params: [String: Any] = ["include_local": true, "all_agents": true]
      if refreshReadiness { params["refresh_readiness"] = true }
      let routeRes = try await app.engine.call("quorum.routes", params) as? [String: Any] ?? [:]
      localSeats = (routeRes["seats"] as? [[String: Any]] ?? []).filter {
        !Self.retiredAgents.contains(string($0, "id").lowercased())
      }
      if !target.guest {
        let tierAvailable = Self.tierOneOrder.filter { availableSeatIDs.contains($0) }
        if !hasInitializedTeam {
          hasInitializedTeam = true
          if !builders.contains(builder) {
            builder = tierAvailable.first(where: builders.contains) ?? builders.first ?? ""
          }
          selectedReviewers = selectedReviewers.filter {
            availableSeatIDs.contains($0) && $0 != builder && isReviewerAllowed($0)
          }
          if selectedReviewers.isEmpty {
            let preferred = tierAvailable.filter { $0 != builder && isReviewerAllowed($0) }
            let fallback = availableSeatIDs.filter { $0 != builder && isReviewerAllowed($0) }
            selectedReviewers = Array((preferred.isEmpty ? fallback : preferred).prefix(2))
          }
        } else {
          // After initial onboarding, never auto-insert cloud agents on refresh;
          // only drop vanished/invalid seats and preserve intentional local-only edits.
          if !builder.isEmpty && !builders.contains(builder) {
            builder = ""
          }
          let builderCanon = seatCanonicalIdentity(builder)
          selectedReviewers = selectedReviewers.filter { rev in
            availableSeatIDs.contains(rev)
              && rev != builder
              && isReviewerAllowed(rev)
              && (builderCanon == nil || seatCanonicalIdentity(rev) != builderCanon)
          }
          if !chair.isEmpty && !chairCandidates.contains(chair) {
            chair = ""
          }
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

  private var configKey: String {
    [
      target.key,
      usingFactory ? string(projectFactory, "digest") + String(useFactoryTeams) : "builtin",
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
      String(maxWallSeconds), agentOptions.key(optionMembers, guest: target.guest),
      app.projectID,
    ].joined(separator: "|")
  }

  private var configValid: Bool {
    guard target.valid else { return false }
    guard !app.projectID.isEmpty, builders.contains(builder), !selectedReviewers.isEmpty,
      selectedReviewers.allSatisfy({ availableSeatIDs.contains($0) && isReviewerAllowed($0) }),
      !orderedPhases.isEmpty, !selectedReviewers.contains(builder)
    else { return false }
    if let bCanon = seatCanonicalIdentity(builder),
       selectedReviewers.contains(where: { seatCanonicalIdentity($0) == bCanon }) {
      return false
    }
    if builder == "kimi" && orderedPhases.contains(where: { $0 != "build" }) {
      return false
    }
    if selectedPhases.contains("release") && selectedReviewers.count < 2 && !(usingFactory && useFactoryTeams) { return false }
    if selectedPhases.contains("release") && onExhaustion == "accept_with_dissent" { return false }
    if onExhaustion == "chair_resolve" && (chair.isEmpty || !chairCandidates.contains(chair)) {
      return false
    }
    return true
  }

  private func refreshPreview() async {
    let key = configKey
    previewKey = ""
    previewError = ""
    preview = [:]
    loadingPreview = false
    guard !isViewingRun, app.connected, configValid else { return }
    loadingPreview = true
    defer { if key == configKey { loadingPreview = false } }
    do {
      var params = configParams
      if usingFactory {
        params["factory_digest"] = string(projectFactory, "digest")
        params["use_selected_team"] = !useFactoryTeams
        let imported = try await app.engine.call("quorum.factory.import", params) as? [String: Any]
        guard !Task.isCancelled, key == configKey else { return }
        guard let config = imported?["config"] as? [String: Any] else {
          previewError = "The Factory returned no stages. Reload its definition."
          return
        }
        params["config"] = config
      }
      let response = try await app.engine.call("quorum.workflow.preview", params, timeout: .seconds(180))
      guard !Task.isCancelled, key == configKey else { return }
      preview = response as? [String: Any] ?? [:]
      if target.guest, let info = preview["superagentos"] as? [String: Any],
         let power = info["power"] as? String,
         let index = target.machines.firstIndex(where: { $0.id == target.machine }) {
        target.machines[index].power = power
      }
      previewKey = key
      previewError = ""
      error = ""
    } catch {
      if !Task.isCancelled, key == configKey {
        previewError = error.localizedDescription
        self.error = error.localizedDescription
      }
    }
  }

  private func startWorkflow() {
    guard canRun, !usingFactory || preview["config"] is [String: Any] else { return }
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
    if usingFactory { params["config"] = preview["config"] }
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
    if usingFactory && useFactoryTeams { params.removeValue(forKey: "team") }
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
    previewDemoTask?.cancel()
    isDemoPreview = false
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

  /// Animated interactive preview of the Debate Room so you can inspect turns, agreement scores,
  /// and expandable outputs without running live models.
  private func launchDemoPreview() {
    previewDemoTask?.cancel()
    isDemoPreview = true
    running = true
    runID = "demo-preview"
    error = ""
    let spaceName = target.space
    let machineName = target.selected?.name ?? "Qorum"

    func snapshot(phase: Int) -> [String: Any] {
      let now = Date().timeIntervalSince1970
      let codexActive = phase == 0 || phase == 2
      let grokActive = phase == 1 || phase == 3
      let agyActive = phase == 1 || phase == 3
      let done = phase >= 4

      let codexSeat: [String: Any] = [
        "role": "lead",
        "state": codexActive ? (phase == 0 ? "planning" : "building") : "idle",
        "calls": phase >= 2 ? 2 : 1,
        "elapsed_ms": phase >= 2 ? 29400 : 14200,
        "current_action": phase == 0 ? "Drafting implementation plan..." : (phase == 2 ? "Writing floor division patch in /work/\(spaceName)..." : "Candidate patch frozen and shared with reviewers"),
      ].merging(codexActive ? ["started_at": now] : [:]) { _, new in new }

      let grokSeat: [String: Any] = [
        "role": "reviewer",
        "state": grokActive ? (phase == 1 ? "challenging" : "reviewing") : (done ? "approved" : "idle"),
        "calls": phase >= 3 ? 2 : (phase >= 1 ? 1 : 0),
        "elapsed_ms": phase >= 3 ? 52100 : (phase >= 1 ? 24800 : 0),
        "current_action": phase == 1 ? "Challenging Codex's plan on ZeroDivisionError edge cases..." : (phase == 3 ? "Auditing candidate diff on isolated OverlayFS fork..." : (done ? "Approved (5/5 criteria met)" : "Waiting for Builder turn")),
      ].merging(grokActive ? ["started_at": now] : [:]) { _, new in new }

      let agySeat: [String: Any] = [
        "role": "reviewer",
        "state": agyActive ? (phase == 1 ? "challenging" : "reviewing") : (done ? "approved" : "idle"),
        "calls": phase >= 3 ? 2 : (phase >= 1 ? 1 : 0),
        "elapsed_ms": phase >= 3 ? 46300 : (phase >= 1 ? 21500 : 0),
        "current_action": phase == 1 ? "Checking scope and unit test coverage..." : (phase == 3 ? "Verifying diff on separate OverlayFS fork..." : (done ? "Approved (5/5 criteria met)" : "Waiting for Builder turn")),
      ].merging(agyActive ? ["started_at": now] : [:]) { _, new in new }

      var events: [[String: Any]] = [
        [
          "time": "2026-12-28T18:50:12Z",
          "stage": "plan",
          "round": 1,
          "member": "codex",
          "action": "proposal",
          "detail": "Add floor division (`//` and `floordiv`) to calculator.py, preserve ZeroDivisionError handling, update help text, and add unit tests.",
          "response": "# Plan: Add Floor Division\n\n1. Support `//` operator and `floordiv(a, b)` inside `AdvancedCalculator`.\n2. Keep `ZeroDivisionError` behavior consistent with `divide()`.\n3. Add 6 unit tests covering positive, negative, float, and zero-divisor cases.",
        ],
      ]
      if phase >= 1 {
        events.append([
          "time": "2026-12-28T18:50:36Z",
          "stage": "plan",
          "round": 1,
          "member": "grok",
          "draft": "codex",
          "action": "challenge",
          "detail": "Good minimal scope. Also assert negative floor rounding (`-7 // 2 == -4`) and reject boolean operands explicitly.",
          "response": "Reviewed Codex's plan against calculator.py.\n- Scope is tight and safe.\n- Suggest adding an explicit test for negative floor division (`-7 // 2 == -4`) and updating README examples.",
        ])
        events.append([
          "time": "2026-12-28T18:50:41Z",
          "stage": "plan",
          "round": 1,
          "member": "antigravity",
          "draft": "codex",
          "action": "challenge",
          "detail": "Aligned with Codex and Grok. Confirm `print_help()` stays alphabetically grouped with existing arithmetic ops.",
          "response": "Confirmed scope matches repository layout. Adding help output assertion in test_calculator.py will guard against regressions.",
        ])
      }
      if phase >= 2 {
        events.append([
          "time": "2026-12-28T18:51:04Z",
          "stage": "build",
          "round": 1,
          "member": "codex",
          "action": "frozen_diff",
          "files_changed": ["calculator.py", "test_calculator.py"],
          "detail": "Implemented `floordiv(a, b)` and `//` operator in calculator.py with 6 unit tests in test_calculator.py.",
          "diff": "diff --git a/calculator.py b/calculator.py\n--- a/calculator.py\n+++ b/calculator.py\n@@ -42,6 +42,10 @@ class AdvancedCalculator:\n+    def floordiv(self, a, b):\n+        if b == 0:\n+            raise ZeroDivisionError(\"Cannot divide by zero\")\n+        return a // b\n",
        ])
      }
      var stages: [[String: Any]] = []
      if phase >= 3 {
        let grokCriteria = ["correctness": "MET", "scope_security": "MET", "verification": "MET", "maintainability": "MET", "edge_cases": "MET"]
        let agyCriteria = ["correctness": "MET", "scope_security": "MET", "verification": done ? "MET" : "PENDING", "maintainability": "MET", "edge_cases": "MET"]
        events.append([
          "time": "2026-12-28T18:51:28Z",
          "stage": "build",
          "round": 1,
          "member": "grok",
          "action": "vote",
          "vote": "APPROVE",
          "criteria": grokCriteria,
          "detail": "All 5 criteria met. Clean diff, negative floor edge cases covered, zero out-of-scope edits.",
        ])
        if done {
          events.append([
            "time": "2026-12-28T18:51:34Z",
            "stage": "build",
            "round": 1,
            "member": "antigravity",
            "action": "vote",
            "vote": "APPROVE",
            "criteria": agyCriteria,
            "detail": "Verified on isolated OverlayFS fork. All criteria met and help text matches tests.",
          ])
        }
        let ballots: [[String: Any]] = done
          ? [
            ["member_id": "grok", "verdict": "APPROVE", "criteria": grokCriteria, "summary": "Clean minimal patch; all edge cases covered."],
            ["member_id": "antigravity", "verdict": "APPROVE", "criteria": agyCriteria, "summary": "Verified on isolated OverlayFS fork; ready to apply."],
          ]
          : [
            ["member_id": "grok", "verdict": "APPROVE", "criteria": grokCriteria, "summary": "Clean minimal patch; all edge cases covered."],
          ]
        stages = [[
          "id": "build",
          "kind": "build",
          "phase": "build",
          "status": done ? "completed" : "running",
          "rounds": [[
            "round": 1,
            "consensus_reached": done,
            "approval_ratio": done ? 1.0 : 0.5,
            "scoring": [
              "met_votes": done ? 10 : 5,
              "expected_votes": 10,
              "whole_review_approvals": done ? 2 : 1,
              "expected_reviewers": 2,
              "blocker_votes": 0,
            ],
            "ballots": ballots,
          ]],
        ]]
      }

      return [
        "run_id": "demo-preview",
        "task": "Preview: Add floor division (`//`) and unit tests to calculator.py (simulated live UI preview, zero model calls)",
        "status": done ? "completed" : "running",
        "stage": phase < 2 ? "plan" : "build",
        "round": 1,
        "execution_target": "superagentos",
        "superagentos": [
          "name": machineName,
          "os_version": "0.6.1",
          "space": spaceName,
          "network_mode": "nat",
          "verifier_isolation": "overlay_fork",
          "checkpoints": phase >= 2 ? ["sq-demo-base", "sq-demo-build-0-1"] : ["sq-demo-base"],
          "saos_run_ids": Array(["saos-run-01", "saos-run-02", "saos-run-03", "saos-run-04", "saos-run-05"].prefix(phase + 1)),
          "saos_traces": Array(repeating: ["event": "exec"] as [String: Any], count: (phase + 1) * 3),
          "current_activity": [
            "detail": phase == 0
              ? "Running saos agent run codex over VSOCK in /work/\(spaceName)"
              : (phase == 1
                ? "Forked OverlayFS branches for Grok & Antigravity peer review"
                : (phase == 2
                  ? "Codex writing candidate patch in /work/\(spaceName) -> saving build checkpoint"
                  : (phase == 3
                    ? "Verifying frozen diff on isolated OverlayFS forks & exporting guest traces"
                    : "Pulled frozen diff (2 files) from /work/\(spaceName) · host Mac checkout untouched"))),
            "space": spaceName,
          ],
        ],
        "agents": ["codex": codexSeat, "grok": grokSeat, "antigravity": agySeat],
        "collaboration_events": events,
        "stages": stages,
        "reviewed": done,
        "verified": done,
        "can_apply": false,
        "reason": done ? "Interactive UI preview complete. Click Back to Setup to launch a real Quorum." : "",
      ]
    }

    result = snapshot(phase: 0)
    previewDemoTask = Task {
      for phase in 1...4 {
        try? await Task.sleep(for: .seconds(2.4))
        guard !Task.isCancelled, isDemoPreview else { return }
        withAnimation(.spring(response: 0.45, dampingFraction: 0.8)) {
          result = snapshot(phase: phase)
          if phase == 4 { running = false }
        }
      }
    }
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
