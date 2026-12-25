import SwiftUI

/// Superagent state helpers on Workspace (macOS).
@MainActor extension Workspace {
  var activeSuperagent: [String: Any]? {
    guard !activeSuperagentID.isEmpty else { return nil }
    return superagents.first { string($0, "id") == activeSuperagentID }
  }

  func refreshSuperagents() async {
    guard connected else { superagents = []; return }
    if var rows = try? await engine.call("superagents.list", ["include_sessions": true]) as? [[String: Any]] {
      // One-time backfill: publish avatar choices stored locally by older
      // builds so the iPhone shows the same face without a local lookup.
      for (index, row) in rows.enumerated() {
        let id = string(row, "id")
        guard string(row, "avatar").isEmpty,
              let choice = SuperagentAvatar.localChoice(for: id) else { continue }
        let updated = try? await engine.call("superagents.update", ["id": id, "avatar": choice])
        if updated != nil { rows[index]["avatar"] = choice }
      }
      superagents = rows
      if !activeSuperagentID.isEmpty && !rows.contains(where: { string($0, "id") == activeSuperagentID }) {
        activeSuperagentID = ""
      }
    }
  }

  func recentAgentSessions(_ agent: [String: Any]) -> [[String: Any]] {
    let conversations = Set(agent["conversation_ids"] as? [String] ?? [])
    let project = string(agent, "project_id")
    return groupedRecentRuns(jobs.filter { row in
      string(row, "project") == project && string(row, "kind") == "task" &&
        (row["superagent_id"] == nil
          ? conversations.contains(string(row, "conversation_id", string(row, "id")))
          : string(row, "superagent_id") == string(agent, "id"))
    })
  }

  /// The Superagent bound to a conversation, if any. Uses the session links
  /// already fetched by `refreshSuperagents` (include_sessions), so the thread
  /// list can label Superagent sessions without extra engine calls.
  func superagent(forConversation conversationID: String) -> [String: Any]? {
    guard !conversationID.isEmpty else { return nil }
    if let row = jobs.first(where: { string($0, "conversation_id") == conversationID }),
       row["superagent_id"] != nil {
      return superagents.first { string($0, "id") == string(row, "superagent_id") }
    }
    return superagents.first { agent in
      (agent["conversation_ids"] as? [String] ?? []).contains(conversationID)
    }
  }

  /// Every conversation currently bound to a Superagent in the open project.
  var superagentConversationIDs: Set<String> {
    Set(jobs.filter { !string($0, "superagent_id").isEmpty }.map { string($0, "conversation_id") })
  }

  func selectSuperagent(_ agent: [String: Any], session: [String: Any]? = nil) {
    let id = string(agent, "id")
    let target = string(agent, "project_id")
    let path = string(agent, "repo_path")
    guard !id.isEmpty, !target.isEmpty, !path.isEmpty else { return }
    perform {
      if self.projectID != target {
        try await self.open(path, expectedProjectID: target, landing: .agentSpace)
      }
      guard self.projectID == target else { return }
      var job = ""
      if let session {
        let conversation = string(session, "conversation_id", string(session, "id"))
        let current = try await self.engine.call("superagents.get", ["id": id]) as? [String: Any]
        let linked = current?["sessions"] as? [[String: Any]] ?? []
        guard self.projectID == target,
              linked.contains(where: { string($0, "project_id") == target && string($0, "conversation_id") == conversation })
        else {
          self.notice = "This session is no longer linked. Refresh Superagents to see current sessions."
          await self.refreshSuperagents()
          return
        }
        job = string(session, "id")
      }
      self.selectJob(job, targetSection: "Workspace")
      self.activeSuperagentID = id
      self.superagentMode = job.isEmpty ? "select" : "inherit"
    }
  }

  func reviewRepository(of agent: [String: Any]) {
    let target = string(agent, "project_id")
    let path = string(agent, "repo_path")
    guard !target.isEmpty, !path.isEmpty else { return }
    perform {
      if self.projectID != target {
        try await self.open(path, expectedProjectID: target, landing: .agentSpace)
      }
      guard self.projectID == target else { return }
      self.section = "Quorum"
      self.showQuorumReview = true
    }
  }

  func detachToPlainSession() {
    activeSuperagentID = ""
    superagentMode = "detach"
    if !project.isEmpty {
      selectJob("", targetSection: "Workspace")
    }
  }

  func openCreateSuperagent(fromSession sessionID: String = "") {
    createSuperagentSessionID = sessionID
    showCreateSuperagent = true
  }

  func openSuperagentInspector(_ agentID: String = "") {
    let target = agentID.isEmpty ? activeSuperagentID : agentID
    guard !target.isEmpty else { return }
    inspectedSuperagentID = target
    showSuperagentInspector = true
  }

  func deleteSuperagent(_ agentID: String) {
    guard !agentID.isEmpty else { return }
    perform {
      _ = try await self.engine.call("superagents.delete", [
        "id": agentID,
        "clear_memory": true,
      ])
      if self.activeSuperagentID == agentID {
        self.activeSuperagentID = ""
        self.superagentMode = "detach"
      }
      if self.inspectedSuperagentID == agentID {
        self.inspectedSuperagentID = ""
        self.showSuperagentInspector = false
      }
      await self.refreshSuperagents()
    }
  }
}

/// Full-page flagship Superagents, SpecMem & Quorum workspace (accessible from the main sidebar & top bar).
struct SuperagentsHubView: View {
  @EnvironmentObject var app: Workspace
  var quorumOnly = false
  private var feature: CodingFeature { quorumOnly ? .quorum : .agents }
  @State private var historyError = ""
  @State private var quorumSeats: [[String: Any]] = []
  @State private var recentReceipts: [[String: Any]] = []
  @State private var recentWorkflows: [[String: Any]] = []
  @State private var loadingQuorum = false
  @State private var goal = ""

  private func previewTask() {
    app.quorumDraft = goal.trimmingCharacters(in: .whitespacesAndNewlines)
    app.showQuorumWorkflow = true
  }

  private var quickTask: some View {
    VStack(alignment: .leading, spacing: 10) {
      Label("What would you like to change?", systemImage: "checkmark.shield")
        .font(.title3.bold())
      HStack {
        TextField("Fix a bug, add a feature or review a plan", text: $goal)
          .textFieldStyle(.roundedBorder).onSubmit { previewTask() }
          .accessibilityIdentifier("quorum.goal")
        Button("Preview team") { previewTask() }.buttonStyle(.borderedProminent)
      }
      HStack {
        Text("Preview is free. You choose when agents start.").foregroundStyle(.secondary)
        Spacer()
        Button("Project Desk") { app.showProjectDesk=true }.buttonStyle(.link)
        Button("Open CLI run…") {
          let panel = NSAlert()
          panel.messageText = "Open a Quorum run"
          panel.informativeText = "Paste the run ID or reference from this project."
          let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 330, height: 26))
          panel.accessoryView = field
          panel.window.initialFirstResponder = field
          panel.addButton(withTitle: "Open")
          panel.addButton(withTitle: "Cancel")
          guard panel.runModal() == .alertFirstButtonReturn else { return }
          let id = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
          guard !id.isEmpty else { return }
          app.workflowToOpen = id
          app.showQuorumWorkflow = true
        }.buttonStyle(.link)
      }.font(.callout)
    }.padding(16).outlinedSurface(radius: 12)
      .onChange(of: app.projectID) { _, _ in goal = "" }
  }
  @State private var retained: [[String: Any]] = []
  @State private var pendingCleanup: [String: Any]?

  private var retainedMemory: some View {
    DisclosureGroup("Private memory from deleted agents · \(retained.count)") {
      ForEach(Array(retained.enumerated()), id: \.offset) { _, row in
        HStack {
          Text("\(string(row, "name")) · \(row["private_records"] as? Int ?? 0) private records")
          Spacer()
          Button("Clear…", role: .destructive) { pendingCleanup = row }
        }
      }
    }.padding(12).outlinedSurface(radius: 12)
      .alert("Clear retained private memory?", isPresented: Binding(
        get: { pendingCleanup != nil }, set: { if !$0 { pendingCleanup = nil } }
      ), presenting: pendingCleanup) { row in
        Button("Cancel", role: .cancel) {}
        Button("Clear", role: .destructive) {
          let project = app.projectID
          app.perform {
            _ = try await app.engine.call("superagents.retained.clear", [
              "id": string(row, "id"), "project": project, "private_records": row["private_records"] as? Int ?? 0
            ])
            await loadHubData()
          }
        }
      } message: { row in
        Text("Remove \(row["private_records"] as? Int ?? 0) private records for \(string(row, "name"))? Shared decisions, other agents, exports and backups stay intact.")
      }
  }

  @State private var pendingDeleteAgent: [String: Any]?
  @State private var pendingDeleteWorkflow: [String: Any]?
  @State private var pendingDeleteReceipt: [String: Any]?

  private var columns: [GridItem] {
    app.superagents.count == 1
      ? [GridItem(.flexible())]
      : [GridItem(.adaptive(minimum: 340, maximum: 520), spacing: 14)]
  }

  private func loadHubData() async {
    guard app.connected else { recentReceipts = []; recentWorkflows = []; quorumSeats = []; return }
    guard quorumOnly else {
      let project = app.projectID
      retained = []
      await app.refreshSuperagents()
      guard !project.isEmpty, project == app.projectID else { return }
      do {
        let data = try await app.engine.call("superagents.retained", ["project": project]) as? [String: Any]
        if project == app.projectID { retained = data?["items"] as? [[String: Any]] ?? [] }
      } catch { if project == app.projectID { app.error = error.localizedDescription } }
      return
    }
    let project = app.projectID
    recentReceipts = []
    recentWorkflows = []
    guard !project.isEmpty else { return }
    loadingQuorum = true
    historyError = ""
    defer { loadingQuorum = false }
    do {
      let routes = try await app.engine.call("quorum.routes", ["all_agents": true, "include_local": true]) as? [String: Any]
      quorumSeats = routes?["seats"] as? [[String: Any]] ?? []
      let list = try await app.engine.call("quorum.list", [
        "project": app.projectID, "limit": 12,
      ]) as? [String: Any]
      guard app.projectID == project, !Task.isCancelled else { return }
      recentReceipts = list?["items"] as? [[String: Any]] ?? []
      let workflows = try? await app.engine.call("quorum.workflow.list", [
        "project": app.projectID, "limit": 8,
      ]) as? [String: Any]
      guard app.projectID == project, !Task.isCancelled else { return }
      recentWorkflows = workflows?["items"] as? [[String: Any]] ?? []
    } catch {
      guard app.projectID == project, !Task.isCancelled else { return }
      recentReceipts = []
      historyError = error.localizedDescription
    }
  }

  private func deleteWorkflowRun(_ run: [String: Any]) {
    let id = string(run, "run_id")
    guard !id.isEmpty, app.connected else { return }
    let project = app.projectID
    Task {
      do {
        _ = try await app.engine.call("quorum.workflow.delete", ["project": project, "run_id": id])
        await loadHubData()
      } catch {
        historyError = error.localizedDescription
      }
    }
  }

  private func deleteReviewReceipt(_ rec: [String: Any]) {
    let id = string(rec, "run_id")
    guard !id.isEmpty, app.connected else { return }
    let project = app.projectID
    Task {
      do {
        _ = try await app.engine.call("quorum.delete", ["project": project, "run_id": id])
        for (key, value) in app.quorumReceiptsByScope where string(value, "run_id") == id {
          app.quorumReceiptsByScope[key] = nil
        }
        await loadHubData()
      } catch {
        historyError = error.localizedDescription
      }
    }
  }

  private func tip(_ symbol: String, _ title: String, _ detail: String) -> some View {
    HStack(alignment: .top, spacing: 14) {
      Image(systemName: symbol).font(.title3).foregroundStyle(.secondary).frame(width: 24)
      VStack(alignment: .leading, spacing: 4) {
        Text(title).font(.headline)
        Text(detail).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }

  private var hubTitle: some View {
    HStack(spacing: 16) {
      feature.badge(48)
      VStack(alignment: .leading, spacing: 4) {
        HStack(spacing: 10) {
          Text(feature.rawValue).font(.system(size: 26, weight: .bold)).accessibilityAddTraits(.isHeader)
        }
        Text(quorumOnly
          ? "Review an existing diff or give agents one task to plan, build and check."
          : "Open a repository agent to continue a session, start a new one, or inspect its memory.")
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
    }
  }

  @ViewBuilder private var hubActions: some View {
    if app.connected && !app.projectID.isEmpty {
      HStack(spacing: 8) {
        if quorumOnly {
          Button { app.showQuorumWorkflow = true } label: {
            Label("Run a task together", systemImage: "arrow.triangle.branch")
          }.buttonStyle(.borderedProminent)
          Button { app.showQuorumReview = true } label: {
            Label("Review current changes", systemImage: "checkmark.shield")
          }.buttonStyle(.bordered)
        } else {
          Button { app.showQuorumReview = true } label: {
            Label("Quorum Review", systemImage: "checkmark.shield")
          }.buttonStyle(.bordered)
          Button { app.openCreateSuperagent() } label: {
            Label("New Superagent", systemImage: "plus")
          }.buttonStyle(.borderedProminent)
        }
      }
    }
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 22) {
        ViewThatFits(in: .horizontal) {
          HStack(spacing: 16) {
            hubTitle
            Spacer(minLength: 12)
            hubActions.fixedSize()
          }
          VStack(alignment: .leading, spacing: 12) {
            hubTitle
            hubActions.fixedSize()
          }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(18)
        .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Color.primary.opacity(0.09)))


        if !app.connected {
          Label("Waiting for the local service…", systemImage: "clock")
        } else if app.projectID.isEmpty {
          Button {
            app.chooseProject { path in
              app.perform {
                try await app.open(path, landing: .agentSpace)
                app.section = quorumOnly ? "Quorum" : "Superagents"
              }
            }
          } label: {
            Label("Open Git repository", systemImage: "folder.badge.plus")
          }.buttonStyle(.borderedProminent)
        }

        if !quorumOnly && !retained.isEmpty && app.connected { retainedMemory }
        if app.projectID.isEmpty && app.connected && (quorumOnly || app.superagents.isEmpty) {
          VStack(spacing: 18) {
            if quorumOnly {
              tip("person.2", "Choose reviewers", "Choose from Codex, Antigravity and Grok. The CLI that wrote the change sits out.")
              Divider()
              tip("doc.text.magnifyingglass", "Check the scope", "See which files each reviewer will receive before sending a snapshot.")
              Divider()
              tip("checklist", "Compare findings", "Read the verdict and each concern. Release reviews need at least two independent reviewers.")
            } else {
              tip("folder", "Choose a repository", "Open an existing Git project. Your regular threads stay available.")
              Divider()
              tip("person.crop.circle.badge.plus", "Continue across sessions", "Start with the repository name. Give the agent a role if you want one.")
              Divider()
              tip("brain", "Control what carries over", "Review saved decisions and verified checks. Correct outdated advice or forget an entry.")
            }
          }.padding(20).outlinedSurface(radius: 14)
        } else if quorumOnly && app.connected {
          quickTask
          VStack(alignment: .leading, spacing: 10) {
            HStack {
              Text("Your coding agents").font(.headline)
              Spacer()
              if loadingQuorum {
                ProgressView().controlSize(.small)
              } else {
                Button("Refresh") { Task { await loadHubData() } }.buttonStyle(.borderless)
              }
            }
            Text(quorumSeats.contains { $0["available"] as? Bool == true } ? "Detected on this Mac. Each agent uses its own sign-in." : "Install and sign in to two coding agents, then refresh.").foregroundStyle(.secondary)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 155), spacing: 10)]) {
            ForEach(Array(quorumSeats.filter { $0["available"] as? Bool == true }.enumerated()), id: \.offset) { _, seat in
              let id = string(seat, "id")
              let available = (seat["available"] as? Bool ?? seat["verified"] as? Bool) == true
              let status = string(seat, "status", "unavailable")
              HStack(spacing: 8) {
                HarnessIcon(identity: HarnessIdentity(seat), size: 28).opacity(available ? 1 : 0.45)
                VStack(alignment: .leading, spacing: 1) {
                  Text(id.capitalized).font(.system(size: 12.5, weight: .semibold))
                  Text(available ? "CLI available" : status.replacingOccurrences(of: "_", with: " ").capitalized)
                    .font(.caption2).foregroundStyle(.secondary)
                }
              }
              .frame(maxWidth: .infinity, alignment: .leading)
              .padding(10)
              .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 9))
              .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
            }
            }

          }.padding(16).outlinedSurface(radius: 12)
          if !historyError.isEmpty {
            Text(historyError).foregroundStyle(.orange)
          } else if recentReceipts.isEmpty && !loadingQuorum && !app.projectID.isEmpty {
            Text("No reviews yet. After a review, its verdict and findings will appear here.")
              .foregroundStyle(.secondary)
          }
        } else if !quorumOnly && app.connected && app.superagents.isEmpty && !app.projectID.isEmpty {
          Text("Start with a role such as test engineer. You can return to the same agent across threads.")
            .foregroundStyle(.secondary)
        } else if !quorumOnly && app.connected && !app.superagents.isEmpty {
          VStack(alignment: .leading, spacing: 10) {
            Text("YOUR SUPERAGENTS (\(app.superagents.count))")
              .font(.system(size: 11, weight: .bold))
              .tracking(1.3)
              .foregroundStyle(.secondary)
            LazyVGrid(columns: columns, alignment: .leading, spacing: 14) {
              ForEach(Array(app.superagents.enumerated()), id: \.offset) { _, agent in
                let id = string(agent, "id")
                let name = string(agent, "name", "Superagent")
                let role = string(agent, "role", "Coding Superagent")
                let repoName = URL(fileURLWithPath: string(agent, "repo_path")).lastPathComponent
                let harness = string(agent, "preferred_harness", "auto")
                let memEnabled = agent["memory_enabled"] as? Bool == true
                let provider = string(agent, "memory_provider", "specmem")
                let memCount = agent["memory_count"] as? Int ?? 0
                let isActive = app.activeSuperagentID == id
                let sessions = app.recentAgentSessions(agent)

                VStack(alignment: .leading, spacing: 12) {
                  HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 3) {
                      HStack(spacing: 9) {
                        SuperagentAvatar.badge(for: agent, size: 32)
                        Text(name).font(.headline)
                        if isActive {
                          Text("Active")
                            .font(.caption2.weight(.semibold))
                            .padding(.horizontal, 7).padding(.vertical, 2)
                            .background(Color.qAccent.opacity(0.16), in: Capsule())
                            .foregroundStyle(Color.qAccent)
                        }
                      }
                      if !role.isEmpty { Text(role).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
                    }
                    Spacer()
                    if !harness.isEmpty { Pill(title: harness.uppercased()) }
                  }

                  HStack(spacing: 12) {
                    Label(repoName, systemImage: "folder")
                      .font(.caption).foregroundStyle(.secondary)
                    Label(memEnabled ? (provider == "specmem" ? "\(memCount) memories" : provider) : "Memory off", systemImage: "brain")
                      .font(.caption).foregroundStyle(memEnabled ? Color.primary : Color.secondary)
                  }

                  if string(agent, "project_id") == app.projectID && string(agent, "status") == "active" {
                    EngineerWorkOrders(agentID: id, project: app.projectID).id([id, app.projectID])
                  }
                  Divider()

                  if !sessions.isEmpty {
                    Text("Recent sessions").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    ForEach(Array(sessions.prefix(3).enumerated()), id: \.offset) { _, session in
                      Button { app.selectSuperagent(agent, session: session) } label: {
                        HStack {
                          Image(systemName: "bubble.left").foregroundStyle(.secondary)
                          Text(string(session, "conversation_title", string(session, "title", "Session"))).lineLimit(1)
                          Spacer()
                          Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
                        }.contentShape(Rectangle())
                      }.buttonStyle(.plain)
                    }
                    if sessions.count > 3 {
                      Menu("More sessions (\(sessions.count - 3))") {
                        ForEach(Array(sessions.dropFirst(3).enumerated()), id: \.offset) { _, session in
                          Button(string(session, "conversation_title", string(session, "title", "Session"))) {
                            app.selectSuperagent(agent, session: session)
                          }
                        }
                      }
                    }
                    Divider()
                  }
                  HStack(spacing: 8) {
                    Button {
                      app.selectSuperagent(agent)
                    } label: {
                      Label("New session", systemImage: "plus")
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)

                    Button {
                      app.openSuperagentInspector(id)
                    } label: {
                      Label("Memory", systemImage: "brain")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)

                    Button {
                      app.reviewRepository(of: agent)
                    } label: {
                      Label("Quorum", systemImage: "checkmark.shield")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)

                    Spacer(minLength: 4)

                    Button(role: .destructive) {
                      app.perform {
                        let preview = try await app.engine.call("superagents.delete.preview",
                          ["id": string(agent, "id")]) as? [String: Any] ?? [:]
                        var snapshot = agent
                        snapshot["private_records"] = preview["private_records"]
                        pendingDeleteAgent = snapshot
                      }
                    } label: {
                      Image(systemName: "trash")
                        .font(.system(size: 12))
                        .foregroundStyle(.secondary)
                    }
                    .buttonStyle(.borderless)
                    .help("Delete \(name) (does not touch your Git repository)")
                    .accessibilityLabel("Delete \(name)")
                  }
                }
                .padding(16)
                .background(
                  isActive ? Color.qAccent.opacity(0.06) : Color.primary.opacity(0.025),
                  in: RoundedRectangle(cornerRadius: 12)
                )
                .overlay(
                  RoundedRectangle(cornerRadius: 12)
                    .strokeBorder(isActive ? Color.qAccent.opacity(0.45) : Color.primary.opacity(0.09), lineWidth: 1)
                )
              }
            }
          }
        }

        // Recent automated workflows
        if quorumOnly && !recentWorkflows.isEmpty {
          VStack(alignment: .leading, spacing: 10) {
            Text("RECENT WORKFLOWS")
              .font(.system(size: 11, weight: .bold))
              .tracking(1.3)
              .foregroundStyle(.secondary)
            VStack(spacing: 8) {
              ForEach(Array(recentWorkflows.enumerated()), id: \.offset) { _, run in
                let status = string(run, "status", "unknown")
                let reason = string(run, "reason")
                let stages = run["stages"] as? [[String: Any]] ?? []
                let calls = run["provider_calls"] as? Int ?? 0
                let maxCalls = run["max_provider_calls"] as? Int ?? 0
                DisclosureGroup {
                  VStack(alignment: .leading, spacing: 6) {
                    Text(string(run, "run_id")).font(.caption.monospaced()).foregroundStyle(.secondary)
                    if !reason.isEmpty { Text(reason) }
                    ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
                      HStack(spacing: 6) {
                        Text(string(stage, "id", "stage").uppercased()).font(.caption2.bold())
                        Text(string(stage, "status")).font(.caption2).foregroundStyle(.secondary)
                        if !string(stage, "reason").isEmpty {
                          Text(string(stage, "reason")).font(.caption2).foregroundStyle(.secondary).lineLimit(2)
                        }
                      }
                    }
                  }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                } label: {
                  HStack(spacing: 12) {
                    Text(status == "completed" ? (run["evidence_stale"] as? Bool == true ? "Stale" : run["verified"] as? Bool == true ? "Verified" : run["reviewed"] as? Bool == true ? "Reviewed" : "Completed") : status == "completed_with_dissent" ? "Dissent" : status == "paused" ? "Paused" : status == "running" ? "Running" : "Failed")
                      .font(.caption.weight(.bold))
                      .foregroundStyle(run["verified"] as? Bool == true ? .green : status == "paused" ? .orange : status == "running" ? Color.qAccent : .red)
                      .frame(width: 72, alignment: .leading)
                    VStack(alignment: .leading, spacing: 2) {
                      Text(string(run, "task", "Workflow")).font(.callout.weight(.semibold)).lineLimit(1)
                      if !reason.isEmpty { Text(reason).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
                    }
                    Spacer()
                    let planning = run["planner_calls"] as? Int ?? 0
                    Text("\(calls + planning)/\(maxCalls + planning) calls").font(.caption).foregroundStyle(.secondary)
                    Button { app.openSessionTrace(string(run, "run_id"), source: .quorum) } label: {
                      Image(systemName: "waveform.path.ecg")
                    }.help("Open in SuperTrace").accessibilityLabel("Open in SuperTrace")
                    Button("Open") { app.workflowToOpen = string(run, "run_id"); app.showQuorumWorkflow = true }
                    Button {
                      pendingDeleteWorkflow = run
                    } label: {
                      Image(systemName: "trash").font(.caption)
                    }
                    .buttonStyle(.borderless)
                    .foregroundStyle(.secondary)
                    .help("Delete this workflow run")
                    .disabled(status == "running")
                  }
                }
                .padding(12)
                .outlinedSurface(radius: 10)
              }
            }
          }
        }

        // Recent Quorum Reviews
        if quorumOnly && !recentReceipts.isEmpty {
          VStack(alignment: .leading, spacing: 10) {
            Text("RECENT QUORUM REVIEWS")
              .font(.system(size: 11, weight: .bold))
              .tracking(1.3)
              .foregroundStyle(.secondary)
            VStack(spacing: 8) {
              ForEach(Array(recentReceipts.enumerated()), id: \.offset) { _, rec in
                let dec = rec["decision"] as? [String: Any] ?? [:]
                let verdict = string(dec, "verdict", "PAUSED")
                let reason = string(dec, "reason")
                let members = (rec["members"] as? [String] ?? []).map(\.capitalized).joined(separator: ", ")
                let phase = string(rec, "phase", "build").uppercased()
                let isStale = rec["stale"] as? Bool == true
                let findingsCount = (rec["findings"] as? [[String: Any]] ?? []).count

                DisclosureGroup {
                  VStack(alignment: .leading, spacing: 8) {
                    Text(string(rec, "run_id")).font(.caption.monospaced()).foregroundStyle(.secondary)
                    if !reason.isEmpty { Text(reason) }
                    ForEach(Array((rec["findings"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, finding in
                      Text(string(finding, "severity").uppercased() + " · " + string(finding, "location")).bold()
                      Text(string(finding, "rationale"))
                    }
                  }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                } label: {
                HStack(spacing: 12) {
                  Text(verdict == "APPROVE" ? "Approved" : verdict == "REJECT" ? "Rejected" : verdict == "PAUSED" ? "Paused" : "Changes")
                    .font(.caption.weight(.bold))
                    .foregroundStyle(verdict == "APPROVE" ? .green : verdict == "PAUSED" ? .orange : .red)
                    .frame(width: 72, alignment: .leading)
                  VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                      Text(members.isEmpty ? "Quorum" : members).font(.callout.weight(.semibold))
                      Text("· \(phase)").font(.caption).foregroundStyle(.secondary)
                      if isStale {
                        Text("Stale")
                          .font(.caption2.weight(.semibold))
                          .padding(.horizontal, 6).padding(.vertical, 1)
                          .background(Color.orange.opacity(0.16), in: Capsule())
                          .foregroundStyle(.orange)
                      }
                    }
                    if !reason.isEmpty {
                      Text(reason).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                  }
                  Spacer()
                  Text("\(findingsCount) \(findingsCount == 1 ? "finding" : "findings")")
                    .font(.caption).foregroundStyle(.secondary)
                  Button {
                    pendingDeleteReceipt = rec
                  } label: {
                    Image(systemName: "trash").font(.caption)
                  }
                  .buttonStyle(.borderless)
                  .foregroundStyle(.secondary)
                  .help("Delete this review receipt")
                  }
                }
                .padding(12)
                .outlinedSurface(radius: 10)
              }
            }
          }
        }
      }
      .padding(28)
    }
    .task(id: "\(app.projectID)-\(app.connected)-\(app.showQuorumReview)-\(app.showQuorumWorkflow)") {
      if !app.showQuorumReview && !app.showQuorumWorkflow { await loadHubData() }
    }
    .alert(
      "Delete Superagent?",
      isPresented: Binding(
        get: { pendingDeleteAgent != nil },
        set: { if !$0 { pendingDeleteAgent = nil } }
      ),
      presenting: pendingDeleteAgent
    ) { agent in
      Button("Cancel", role: .cancel) { pendingDeleteAgent = nil }
      Button("Delete", role: .destructive) {
        let id = string(agent, "id")
        pendingDeleteAgent = nil
        app.deleteSuperagent(id)
      }
    } message: { agent in
      Text("Delete \"\(string(agent, "name", "Superagent"))\" and its \(agent["private_records"] as? Int ?? 0) private memory records? Shared decisions, other agents, transcripts, exports and Git files stay in place.")
    }
    .alert(
      "Delete workflow run?",
      isPresented: Binding(
        get: { pendingDeleteWorkflow != nil },
        set: { if !$0 { pendingDeleteWorkflow = nil } }
      ),
      presenting: pendingDeleteWorkflow
    ) { run in
      Button("Cancel", role: .cancel) { pendingDeleteWorkflow = nil }
      Button("Delete", role: .destructive) {
        pendingDeleteWorkflow = nil
        deleteWorkflowRun(run)
      }
    } message: { run in
      Text("Permanently remove \(string(run, "run_id")) including its stage artifacts and any leftover build worktrees. Your code files will not be touched.")
    }
    .alert(
      "Delete Quorum review?",
      isPresented: Binding(
        get: { pendingDeleteReceipt != nil },
        set: { if !$0 { pendingDeleteReceipt = nil } }
      ),
      presenting: pendingDeleteReceipt
    ) { rec in
      Button("Cancel", role: .cancel) { pendingDeleteReceipt = nil }
      Button("Delete", role: .destructive) {
        pendingDeleteReceipt = nil
        deleteReviewReceipt(rec)
      }
    } message: { rec in
      Text("Permanently remove the stored receipt \(string(rec, "run_id")) and its findings. Your code files will not be touched.")
    }
  }
}

/// Quick access to existing agents below the permanent navigation links.
struct SuperagentsSidebarSection: View {
  @EnvironmentObject var app: Workspace
  @State private var expanded = true

  var body: some View {
    if !app.projectID.isEmpty && !app.superagents.isEmpty {
      VStack(alignment: .leading, spacing: 6) {
        HStack {
          Button { expanded.toggle() } label: {
            HStack(spacing: 4) {
              Image(systemName: expanded ? "chevron.down" : "chevron.right")
                .font(.system(size: 9, weight: .semibold))
                .foregroundStyle(.tertiary)
              Text("SUPERAGENTS")
                .font(.system(size: 10, weight: .bold))
                .tracking(1.4)
                .foregroundStyle(.secondary)
              if !app.superagents.isEmpty {
                Text("\(app.superagents.count)")
                  .font(.system(size: 10, design: .monospaced))
                  .foregroundStyle(.tertiary)
              }
            }
          }
          .buttonStyle(.plain)
          Spacer()
          Button { app.openCreateSuperagent() } label: {
            Image(systemName: "plus")
              .font(.system(size: 11, weight: .semibold))
          }
          .buttonStyle(.plain)
          .disabled(!app.connected || app.projectID.isEmpty)
          .help("Create a Superagent for this Git repository")
          .accessibilityLabel("Create Superagent")
        }
        if expanded {
          ForEach(Array(app.superagents.enumerated()), id: \.offset) { _, agent in
            let id = string(agent, "id")
            let name = string(agent, "name", "Superagent")
            let repoName = URL(fileURLWithPath: string(agent, "repo_path")).lastPathComponent
            let selected = app.activeSuperagentID == id
            let memEnabled = agent["memory_enabled"] as? Bool == true
            let memCount = agent["memory_count"] as? Int ?? 0
            HStack(spacing: 6) {
              Button { app.selectSuperagent(agent, session: app.recentAgentSessions(agent).first) } label: {
                HStack(spacing: 7) {
                  SuperagentAvatar.badge(for: agent, size: 20)
                  VStack(alignment: .leading, spacing: 1) {
                    Text(name).font(.system(size: 12, weight: selected ? .semibold : .medium)).lineLimit(1)
                    Text(memEnabled ? "\(repoName) · \(memCount) memories" : "\(repoName) · Memory off")
                      .font(.system(size: 10)).foregroundStyle(.secondary).lineLimit(1)
                  }
                  Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
              }
              .buttonStyle(.plain)
              Button { app.openSuperagentInspector(id) } label: {
                Image(systemName: "brain")
                  .font(.system(size: 11))
                  .foregroundStyle(.secondary)
                  .frame(width: 24, height: 24)
              }
              .buttonStyle(.plain)
              .help("Inspect \(name)'s memories")
              .accessibilityLabel("Inspect \(name) memory")
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 5)
            .background(selected ? Color.qAccent.opacity(0.12) : Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(selected ? Color.qAccent.opacity(0.45) : Color.clear, lineWidth: 1))
          }
        }
      }
      .padding(.bottom, 4)
    }
  }
}

private struct EngineerBrief: View {
  @ObservedObject var draftStore: DraftStore
  @EnvironmentObject var app: Workspace
  let id: String
  let role: String
  @State private var brief = ""
  @State private var reasons: [String] = []

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text("Next turn · \(app.connectionDisplayName)").font(.headline)
      Text("Permissions · \(app.enforcesSessionControls ? app.permissionMode : "Managed by agent")")
      if !role.isEmpty {
        Toggle("Include responsibility for this turn", isOn: Binding(
          get: { app.includedAgentRole == role },
          set: { app.includedAgentRole = $0 ? role : "" }
        )).disabled(app.skipAgentMemory)
        Text(role).foregroundStyle(.secondary)
      }
      ScrollView {
        Text(brief).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
        ForEach(Array(reasons.enumerated()), id: \.offset) { _, reason in
          Text(reason).foregroundStyle(.secondary)
        }
      }.frame(maxHeight: 220)
      Text("SpecMem rechecks this draft at send time. Resumed sessions may skip duplicate context. Vendor history and local transcripts are separate.")
        .font(.callout).foregroundStyle(.secondary)
    }.frame(width: 410).padding(18)
      .task(id: [id, app.projectID, app.includedAgentRole, String(app.skipAgentMemory), draftStore.text]) {
        reasons = []
        guard !app.skipAgentMemory else { brief = "SpecMem recall and learning are off for this turn."; return }
        brief = "Checking context…"
        do {
          try await Task.sleep(nanoseconds: 180_000_000)
          let result = try await app.engine.call("superagents.turn_preview", [
            "project": app.projectID, "superagent_id": id, "prompt": app.draft, "include_role": app.includedAgentRole
          ]) as? [String: Any] ?? [:]
          guard !Task.isCancelled else { return }
          let text = string(result, "brief")
          brief = text.isEmpty ? "No matching memory for this draft." : text
          let info = result["explain"] as? [String: Any] ?? [:]
          reasons = (info["items"] as? [[String: Any]] ?? []).map {
            ([$0["kind"] as? String ?? "Memory"] + ($0["match_reasons"] as? [String] ?? [])).joined(separator: " · ")
          }
        } catch { if !Task.isCancelled { brief = error.localizedDescription } }
      }
  }
}

/// Compact strip shown above the Mac composer when a Superagent is active.
struct SuperagentActiveBanner: View {
  @State private var showBrief = false
  @EnvironmentObject var app: Workspace

  var body: some View {
    if let agent = app.activeSuperagent {
      let id = string(agent, "id")
      let name = string(agent, "name", "Superagent")
      let repoName = URL(fileURLWithPath: string(agent, "repo_path")).lastPathComponent
      let memEnabled = agent["memory_enabled"] as? Bool == true
      let memCount = agent["memory_count"] as? Int ?? 0
      HStack(spacing: 8) {
        SuperagentAvatar.badge(for: agent, size: 18)
        VStack(alignment: .leading, spacing: 1) {
          Text("\(name) · \(repoName)").font(.callout.weight(.semibold)).lineLimit(1)
          Text(memEnabled ? "\(memCount) memories" : "Memory off")
            .font(.callout).foregroundStyle(.secondary)
        }
        Spacer(minLength: 4)
        if memEnabled || !string(agent, "role").isEmpty {
          Button("Context…") { showBrief = true }
            .popover(isPresented: $showBrief) {
              EngineerBrief(draftStore: app.draftStore, id: id, role: string(agent, "role")).environmentObject(app)
            }
        }
        if memEnabled || app.skipAgentMemory {
          Toggle("Skip memory", isOn: $app.skipAgentMemory)
            .toggleStyle(.checkbox)
            .help("Skip SpecMem recall and learning for this turn. Vendor history and the local transcript are separate.")
        }
        Menu {
          Button("Manage memory…") { app.openSuperagentInspector(id) }
          Divider()
          Button("Review current changes…") { app.showQuorumReview = true }
          Button("Run a task together…") { app.showQuorumWorkflow = true }
          Divider()
          Button("Start plain session") { app.detachToPlainSession() }
        } label: {
          Image(systemName: "ellipsis.circle")
        }
        .menuStyle(.borderlessButton).fixedSize()
        .accessibilityLabel("Superagent actions")
        .help("Manage memory, use Quorum or start a plain session")
      }
      .onChange(of: id) { _, _ in showBrief = false; app.includedAgentRole = "" }
      .padding(.horizontal, 10)
      .padding(.vertical, 6)
      .background(Color.qAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 8))
      .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.qAccent.opacity(0.22), lineWidth: 1))
    } else if !app.projectID.isEmpty {
      HStack(spacing: 8) {
        Image(systemName: "sparkles")
          .font(.system(size: 11, weight: .semibold))
          .foregroundStyle(Color.qAccent)
        Text("Superagents & Quorum")
          .font(.system(size: 11.5, weight: .medium))
          .foregroundStyle(.secondary)
        Spacer(minLength: 4)
        Button { app.openCreateSuperagent() } label: {
          Label("New Superagent", systemImage: "plus")
        }
        .buttonStyle(.bordered)
        .controlSize(.mini)
        .disabled(!app.connected)
        Button { app.showQuorumReview = true } label: {
          Label("Quorum Review", systemImage: "checkmark.shield")
        }
        .buttonStyle(.bordered)
        .controlSize(.mini)
        .disabled(!app.connected)
        .help("Review latest change with an independent subscription CLI (Pair or Panel)")
      }
      .padding(.horizontal, 10)
      .padding(.vertical, 6)
      .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 8))
      .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
    }
  }
}

/// Quiet "Used N memories · View sources" disclosure rendered inside a conversation.
struct SuperagentMemoryDisclosureView: View {
  @EnvironmentObject var app: Workspace
  let data: [String: Any]
  @State private var expanded = false

  private var agentID: String { string(data, "agent_id") }
  private var items: [[String: Any]] { data["items"] as? [[String: Any]] ?? [] }
  private var stale: [[String: Any]] { data["stale"] as? [[String: Any]] ?? [] }

  var body: some View {
    if !items.isEmpty || !stale.isEmpty {
      VStack(alignment: .leading, spacing: 6) {
        HStack(spacing: 8) {
          Button { expanded.toggle() } label: {
            HStack(spacing: 5) {
              Image(systemName: "brain.head.profile")
                .font(.system(size: 11))
                .foregroundStyle(Color.qAccent)
              Text(
                items.isEmpty
                  ? "\(stale.count) stale \(stale.count == 1 ? "memory" : "memories") withheld"
                  : "Used \(items.count) \(items.count == 1 ? "memory" : "memories")"
              )
              .font(.caption.weight(.semibold))
              Text("· View sources")
                .font(.caption)
                .foregroundStyle(.secondary)
              Image(systemName: expanded ? "chevron.up" : "chevron.down")
                .font(.system(size: 9, weight: .semibold))
                .foregroundStyle(.tertiary)
            }
          }
          .buttonStyle(.plain)
          Spacer()
          if !agentID.isEmpty {
            Button("Inspect") { app.openSuperagentInspector(agentID) }
              .buttonStyle(.borderless)
              .font(.caption)
          }
        }
        if expanded {
          ForEach(Array(items.enumerated()), id: \.offset) { _, item in
            HStack(spacing: 6) {
              Text(string(item, "kind", "memory").replacingOccurrences(of: "_", with: " "))
                .font(.caption2.weight(.semibold))
                .padding(.horizontal, 5).padding(.vertical, 1.5)
                .background(Color.qAccent.opacity(0.12), in: Capsule())
              Text(string(item, "id"))
                .font(.caption2.monospaced())
                .foregroundStyle(.secondary)
              Text(string(item, "verification", "unverified").replacingOccurrences(of: "_", with: " "))
                .font(.caption2)
                .foregroundStyle(.secondary)
              Spacer()
            }
          }
          ForEach(Array(stale.enumerated()), id: \.offset) { _, item in
            HStack(spacing: 6) {
              Image(systemName: "exclamationmark.triangle.fill")
                .font(.caption2)
                .foregroundStyle(.orange)
              Text("Withheld (stale): \(string(item, "reason", "Checkout changed"))")
                .font(.caption2)
                .foregroundStyle(.secondary)
            }
          }
        }
      }
      .padding(9)
      .frame(maxWidth: .infinity, alignment: .leading)
      .outlinedSurface(radius: 8)
    }
  }
}

/// Per-Superagent robot avatar storage with deterministic fallback for existing agents.
/// Choices are bundled bot artwork ids ("robot-07"), not Apple emoji. Legacy
/// emoji choices migrate deterministically to a robot mark.
enum SuperagentAvatar {
  static var palette: [String] { RobotAvatars.ids }

  private static let storageKey = "superqode.superagent.avatars.v1"

  static func avatarID(for agent: [String: Any]) -> String {
    let id = string(agent, "id")
    let name = string(agent, "name", "Superagent")
    // Synced choice from the service wins so every device shows the same face.
    let synced = string(agent, "avatar")
    if RobotAvatars.ids.contains(synced) { return synced }
    return avatarID(id: id, fallbackSeed: name)
  }

  /// Locally stored choice from builds before avatar sync, resolved to a bot mark.
  static func localChoice(for id: String) -> String? {
    guard !id.isEmpty else { return nil }
    let map = UserDefaults.standard.dictionary(forKey: storageKey) as? [String: String] ?? [:]
    guard let saved = map[id], !saved.isEmpty else { return nil }
    if RobotAvatars.ids.contains(saved) { return saved }
    return RobotAvatars.deterministicID(seed: saved)
  }

  static func avatarID(id: String, fallbackSeed: String = "") -> String {
    let map = UserDefaults.standard.dictionary(forKey: storageKey) as? [String: String] ?? [:]
    if !id.isEmpty, let saved = map[id], !saved.isEmpty {
      if RobotAvatars.ids.contains(saved) { return saved }
      // Legacy emoji choice: keep the agent's face stable across the migration.
      return RobotAvatars.deterministicID(seed: saved)
    }
    return RobotAvatars.deterministicID(seed: id.isEmpty ? fallbackSeed : id)
  }

  static func set(_ avatarID: String, for id: String) {
    guard !id.isEmpty, RobotAvatars.ids.contains(avatarID) else { return }
    var map = UserDefaults.standard.dictionary(forKey: storageKey) as? [String: String] ?? [:]
    map[id] = avatarID
    UserDefaults.standard.set(map, forKey: storageKey)
  }

  static func random() -> String {
    palette.randomElement() ?? "robot-01"
  }

  @ViewBuilder
  static func badge(for agent: [String: Any], size: CGFloat = 32) -> some View {
    RobotAvatars.tile(avatarID(for: agent), size: size)
  }

  @ViewBuilder
  static func badge(id: String, size: CGFloat = 32) -> some View {
    RobotAvatars.tile(id, size: size)
  }
}

/// Branded "new agent" orb: slow gradient rings pulsing around the chosen bot
/// mark, matching the model-warmup / Factory action orb language. Draws only
/// inside its Canvas and honors Reduce Motion, Increased Contrast and the
/// animated-interface preference.
private struct SuperagentBirthOrb: View {
  let avatarID: String
  var size: CGFloat = 92
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @Environment(\.colorSchemeContrast) private var contrast
  @AppStorage("animatedInterface") private var animated = true

  private var motion: Bool { animated && !reduceMotion }
  private var emphasized: Bool { contrast == .increased }

  var body: some View {
    ZStack {
      if motion {
        TimelineView(.animation(minimumInterval: 1.0 / 30)) { timeline in
          Canvas { context, canvasSize in
            let time = timeline.date.timeIntervalSinceReferenceDate
            let center = CGPoint(x: canvasSize.width / 2, y: canvasSize.height / 2)
            let maxR = min(canvasSize.width, canvasSize.height) * 0.48
            let baseR = min(canvasSize.width, canvasSize.height) * 0.30
            let colors: [Color] = emphasized
              ? [.primary, .primary, .primary]
              : [Brand.purple, Brand.pink, Brand.orange]
            for index in 0..<3 {
              let phase = (time / 2.6 + Double(index) / 3).truncatingRemainder(dividingBy: 1)
              let radius = baseR + phase * (maxR - baseR)
              var ring = Path()
              ring.addEllipse(in: CGRect(
                x: center.x - radius, y: center.y - radius,
                width: radius * 2, height: radius * 2))
              context.stroke(
                ring,
                with: .color(colors[index % colors.count].opacity((1 - phase) * 0.55)),
                lineWidth: max(1.2, size * 0.02))
            }
            let spin = time.truncatingRemainder(dividingBy: 2.4) / 2.4
            var arc = Path()
            arc.addArc(
              center: center,
              radius: baseR + (maxR - baseR) * 0.45,
              startAngle: .degrees(spin * 360 - 90),
              endAngle: .degrees(spin * 360 + 76),
              clockwise: false)
            context.stroke(
              arc,
              with: .linearGradient(
                Gradient(colors: colors),
                startPoint: CGPoint(x: 0, y: canvasSize.height),
                endPoint: CGPoint(x: canvasSize.width, y: 0)),
              style: StrokeStyle(lineWidth: max(2, size * 0.035), lineCap: .round))
          }
        }
      } else {
        Circle()
          .stroke(
            emphasized ? AnyShapeStyle(Color.primary.opacity(0.35)) : AnyShapeStyle(Brand.gradient.opacity(0.45)),
            lineWidth: max(2, size * 0.03))
          .padding(size * 0.08)
      }
      SuperagentAvatar.badge(id: avatarID, size: size * 0.56)
    }
    .frame(width: size, height: size)
    .accessibilityHidden(true)
  }
}

/// Sheet to create a Git-backed Superagent from the current repo or an existing session.
struct CreateSuperagentSheet: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.colorScheme) private var scheme
  @Environment(\.colorSchemeContrast) private var contrast
  @State private var name = ""
  @State private var role = ""
  @State private var selectedAvatar = SuperagentAvatar.random()
  @State private var error = ""
  @State private var saving = false

  private var suggestedName: String {
    let base = string(app.project, "name")
    return base.isEmpty ? "Atlas" : base
  }

  private let avatarColumns = Array(repeating: GridItem(.flexible(), spacing: 8), count: 5)

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 14) {
        SuperagentBirthOrb(avatarID: selectedAvatar)
        VStack(alignment: .leading, spacing: 3) {
          Text(app.createSuperagentSessionID.isEmpty ? "New Superagent" : "Create Superagent from Session")
            .font(.caption.weight(.semibold))
            .foregroundStyle(.secondary)
          Text(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? suggestedName
            : name.trimmingCharacters(in: .whitespacesAndNewlines))
            .font(.title3.bold())
            .foregroundStyle(contrast == .increased
              ? AnyShapeStyle(Color.primary)
              : AnyShapeStyle(Brand.wordmarkGradient(scheme)))
            .lineLimit(1)
          Text(role.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            ? "Sessions and memory stay together for this Git repository."
            : role.trimmingCharacters(in: .whitespacesAndNewlines))
            .font(.caption)
            .foregroundStyle(.secondary)
            .lineLimit(2)
        }
        Spacer(minLength: 0)
      }
      .padding(14)
      .background(
        RoundedRectangle(cornerRadius: 14, style: .continuous)
          .fill(Color.qPanel)
          .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
              .fill(LinearGradient(
                colors: [Brand.purple.opacity(0.10), Brand.pink.opacity(0.05), Brand.orange.opacity(0.07)],
                startPoint: .topLeading, endPoint: .bottomTrailing))
              .opacity(contrast == .increased ? 0 : 1)
          )
      )
      .overlay(
        RoundedRectangle(cornerRadius: 14, style: .continuous)
          .strokeBorder(
            contrast == .increased
              ? AnyShapeStyle(Color.primary.opacity(0.4))
              : AnyShapeStyle(Brand.gradient.opacity(0.25)),
            lineWidth: 1)
      )
      VStack(alignment: .leading, spacing: 6) {
        Text("Avatar")
          .font(.caption.weight(.semibold))
          .foregroundStyle(.secondary)
        LazyVGrid(columns: avatarColumns, spacing: 8) {
          ForEach(SuperagentAvatar.palette, id: \.self) { avatarID in
            let isSelected = selectedAvatar == avatarID
            Button {
              selectedAvatar = avatarID
            } label: {
              SuperagentAvatar.badge(id: avatarID, size: 40)
                .frame(maxWidth: .infinity)
                .frame(height: 48)
                .background(
                  isSelected ? Brand.purple.opacity(0.12) : Color.primary.opacity(0.04),
                  in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                )
                .overlay(
                  RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .strokeBorder(
                      isSelected
                        ? (contrast == .increased
                          ? AnyShapeStyle(Color.primary)
                          : AnyShapeStyle(Brand.gradient))
                        : AnyShapeStyle(Color.primary.opacity(0.1)),
                      lineWidth: isSelected ? 1.5 : 1)
                )
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Bot avatar \(avatarID.replacingOccurrences(of: "robot-", with: ""))")
            .accessibilityAddTraits(isSelected ? [.isSelected] : [])
          }
        }
      }
      TextField("Name (e.g. \(suggestedName))", text: $name)
        .textFieldStyle(.roundedBorder)
      TextField("Optional role (e.g. Checkout & payments engineer)", text: $role)
        .textFieldStyle(.roundedBorder)
      HStack(spacing: 6) {
        Image(systemName: "internaldrive").foregroundStyle(Brand.pink)
        Text("Memory stays on this Mac, outside Git.")
          .font(.caption).foregroundStyle(.secondary)
      }
      if !error.isEmpty {
        Label(error, systemImage: "exclamationmark.triangle.fill")
          .font(.caption).foregroundStyle(.orange)
      }
      HStack {
        Spacer()
        Button("Cancel") { app.showCreateSuperagent = false }
          .keyboardShortcut(.cancelAction)
        Button("Create Superagent") { create() }
          .buttonStyle(.borderedProminent)
          .tint(Brand.purple)
          .disabled(saving || app.projectID.isEmpty)
          .keyboardShortcut(.defaultAction)
      }
    }
    .padding(20)
    .frame(width: 460)
    .onAppear {
      if name.isEmpty { name = suggestedName }
      selectedAvatar = SuperagentAvatar.random()
    }
  }

  private func create() {
    saving = true
    error = ""
    let chosenAvatar = selectedAvatar
    Task {
      defer { saving = false }
      do {
        var params: [String: Any] = [
          "project": app.projectID,
          "name": name.trimmingCharacters(in: .whitespacesAndNewlines),
          "role": role.trimmingCharacters(in: .whitespacesAndNewlines),
          "avatar": chosenAvatar,
        ]
        if !app.createSuperagentSessionID.isEmpty {
          params["session_id"] = app.createSuperagentSessionID
        }
        let created = try await app.engine.call("superagents.create", params) as? [String: Any] ?? [:]
        let createdID = string(created, "id")
        if !createdID.isEmpty {
          SuperagentAvatar.set(chosenAvatar, for: createdID)
        }
        await app.refreshSuperagents()
        app.showCreateSuperagent = false
        if app.createSuperagentSessionID.isEmpty {
          app.selectSuperagent(created)
        } else {
          app.section = "Superagents"
        }
        app.notice = "Created Superagent \(string(created, "name", name)) with local memory."
      } catch {
        self.error = error.localizedDescription
      }
    }
  }
}

/// Full local Memory Inspector sheet for inspecting, adding, correcting, and forgetting memories.
struct SuperagentMemoryInspectorSheet: View {
  @EnvironmentObject var app: Workspace
  @State private var agent: [String: Any] = [:]
  @State private var items: [[String: Any]] = []
  @State private var includeHistory = false
  @State private var newMemory = ""
  @State private var error = ""
  @State private var loading = false
  @State private var pendingForget: [String: Any]?
  @State private var pendingCorrect: [String: Any]?
  @State private var correctionText = ""
  @State private var confirmClear = false
  @State private var statusNote = ""
  @State private var consolidating = false
  @State private var showConsult = false
  @State private var consultTargetID = ""
  @State private var consultQuery = ""
  @State private var consultResult: [String: Any] = [:]
  @State private var consulting = false

  private var agentID: String { app.inspectedSuperagentID }
  private var memoryEnabled: Bool { agent["memory_enabled"] as? Bool == true }
  private var otherSuperagents: [[String: Any]] {
    app.superagents.filter { string($0, "id") != agentID }
  }

  private func load() async {
    guard !agentID.isEmpty, app.connected else { return }
    loading = true
    error = ""
    defer { loading = false }
    do {
      agent = try await app.engine.call("superagents.get", ["id": agentID]) as? [String: Any] ?? [:]
      let res = try await app.engine.call("superagents.memory.list", [
        "agent_id": agentID,
        "include_history": includeHistory,
      ]) as? [String: Any] ?? [:]
      items = res["items"] as? [[String: Any]] ?? []
    } catch {
      self.error = error.localizedDescription
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("\(string(agent, "name", "Superagent")) · Memory")
            .font(.title3.bold())
          let provider = string(agent, "memory_provider", "specmem")
          Text(memoryEnabled
            ? (provider == "specmem" ? "SpecMem on this Mac · outside Git" : "Memory provider · " + provider)
            : "Memory is off for this Superagent")
            .font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        Toggle("Memory enabled", isOn: Binding(
          get: { memoryEnabled },
          set: { enabled in
            Task {
              _ = try? await app.engine.call("superagents.update", [
                "id": agentID,
                "memory_enabled": enabled,
              ])
              await app.refreshSuperagents()
              await load()
            }
          }
        ))
        .toggleStyle(.switch)
        .controlSize(.small)
        Button("Done") { app.showSuperagentInspector = false }
          .keyboardShortcut(.cancelAction)
      }
      if !error.isEmpty {
        Label(error, systemImage: "exclamationmark.triangle.fill")
          .font(.caption).foregroundStyle(.orange)
      }
      if !statusNote.isEmpty {
        Label(statusNote, systemImage: "checkmark.circle.fill")
          .font(.caption).foregroundStyle(Color.qAccent)
      }
      HStack(spacing: 8) {
        TextField("Save a verified decision or repo note…", text: $newMemory)
          .textFieldStyle(.roundedBorder)
          .disabled(!memoryEnabled)
        Button("Remember") {
          let text = newMemory.trimmingCharacters(in: .whitespacesAndNewlines)
          guard !text.isEmpty else { return }
          newMemory = ""
          Task {
            do {
              _ = try await app.engine.call("superagents.memory.remember", [
                "agent_id": agentID,
                "content": text,
                "kind": "decision",
              ])
              await app.refreshSuperagents()
              await load()
            } catch {
              self.error = error.localizedDescription
            }
          }
        }
        .buttonStyle(.borderedProminent)
        .disabled(!memoryEnabled || newMemory.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      }
      HStack {
        Toggle("Show superseded history", isOn: $includeHistory)
          .onChange(of: includeHistory) { _, _ in Task { await load() } }
          .font(.caption)
        Spacer()
        if !otherSuperagents.isEmpty {
          Button("Consult another…") {
            if consultTargetID.isEmpty, let first = otherSuperagents.first {
              consultTargetID = string(first, "id")
            }
            consultResult = [:]
            showConsult = true
          }
          .buttonStyle(.borderless)
          .font(.caption)
        }
        Button(consolidating ? "Consolidating…" : "Consolidate") {
          Task {
            consolidating = true
            error = ""
            statusNote = ""
            defer { consolidating = false }
            do {
              let res = try await app.engine.call("superagents.memory.consolidate", [
                "agent_id": agentID,
              ]) as? [String: Any] ?? [:]
              let merged = res["merged_count"] as? Int ?? 0
              let active = res["active_count"] as? Int ?? items.count
              statusNote = merged > 0
                ? "Consolidated \(merged) duplicate \(merged == 1 ? "memory" : "memories") (\(active) active)."
                : "Already compact (\(active) active \(active == 1 ? "memory" : "memories"))."
              await app.refreshSuperagents()
              await load()
            } catch {
              self.error = error.localizedDescription
            }
          }
        }
        .buttonStyle(.borderless)
        .font(.caption)
        .disabled(!memoryEnabled || consolidating || items.isEmpty)
        Button("Clear agent memory", role: .destructive) { confirmClear = true }
          .buttonStyle(.borderless)
          .font(.caption)
          .disabled(items.isEmpty)
      }
      Divider()
      if loading && items.isEmpty {
        ProgressView("Loading memories…").frame(maxWidth: .infinity, minHeight: 220)
      } else if items.isEmpty {
        Text("No saved memories yet. Verified checks and decisions you save appear here with checkout staleness checks.")
          .font(.callout).foregroundStyle(.secondary)
          .frame(maxWidth: .infinity, minHeight: 220, alignment: .center)
      } else {
        ScrollView {
          VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(items.enumerated()), id: \.offset) { _, entry in
              let rec = entry["record"] as? [String: Any] ?? [:]
              let applicability = string(entry, "applicability", "current")
              let appReason = string(entry, "applicability_reason")
              VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                  Text(string(rec, "kind", "decision").replacingOccurrences(of: "_", with: " "))
                    .font(.caption2.weight(.semibold))
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Color.qAccent.opacity(0.14), in: Capsule())
                  Text(string(rec, "scope", "agent"))
                    .font(.caption2).foregroundStyle(.secondary)
                  Text("rev \(rec["revision"] as? Int ?? 1)")
                    .font(.caption2.monospaced()).foregroundStyle(.tertiary)
                  if applicability == "stale" {
                    Label("Stale", systemImage: "exclamationmark.triangle.fill")
                      .font(.caption2.weight(.semibold)).foregroundStyle(.orange)
                  }
                  Spacer()
                  if string(rec, "status") == "proposed" {
                    Button("Accept") {
                      Task {
                        error = ""
                        statusNote = ""
                        do {
                          _ = try await app.engine.call("superagents.memory.accept", [
                            "agent_id": agentID,
                            "memory_id": string(rec, "id"),
                          ])
                          statusNote = "Accepted imported memory."
                          await app.refreshSuperagents()
                          await load()
                        } catch {
                          self.error = error.localizedDescription
                        }
                      }
                    }
                    .buttonStyle(.borderedProminent).controlSize(.mini)
                  }
                  if string(rec, "status") != "superseded" && string(rec, "status") != "proposed" && string(rec, "scope") == "agent" {
                    Button("Share with repo") {
                      Task {
                        error = ""
                        statusNote = ""
                        do {
                          _ = try await app.engine.call("superagents.memory.promote", [
                            "agent_id": agentID,
                            "memory_id": string(rec, "id"),
                            "expected_revision": rec["revision"] as? Int ?? 1,
                          ])
                          statusNote = "Shared with all worktrees in this repository."
                          await app.refreshSuperagents()
                          await load()
                        } catch {
                          self.error = error.localizedDescription
                        }
                      }
                    }
                    .buttonStyle(.borderless).font(.caption)
                  }
                  if string(rec, "status") != "superseded" {
                    Button("Correct") {
                      correctionText = string(rec, "text")
                      pendingCorrect = rec
                    }
                    .buttonStyle(.borderless).font(.caption)
                  }
                  Button("Forget", role: .destructive) { pendingForget = rec }
                    .buttonStyle(.borderless).font(.caption)
                }
                Text(string(rec, "text"))
                  .font(.callout)
                  .textSelection(.enabled)
                if !appReason.isEmpty {
                  Text(appReason).font(.caption2).foregroundStyle(.secondary)
                }
              }
              .padding(10)
              .frame(maxWidth: .infinity, alignment: .leading)
              .outlinedSurface(radius: 8)
            }
          }
        }
      }
    }
    .padding(18)
    .frame(width: 600, height: 480)
    .task(id: agentID) { await load() }
    .alert("Forget this memory?", isPresented: Binding(
      get: { pendingForget != nil },
      set: { if !$0 { pendingForget = nil } }
    )) {
      Button("Forget", role: .destructive) {
        guard let target = pendingForget else { return }
        pendingForget = nil
        Task {
          do {
            _ = try await app.engine.call("superagents.memory.forget", [
              "agent_id": agentID,
              "memory_id": string(target, "id"),
              "expected_revision": target["revision"] as? Int ?? 1,
            ])
            await app.refreshSuperagents()
            await load()
          } catch {
            self.error = error.localizedDescription
          }
        }
      }
      Button("Cancel", role: .cancel) { pendingForget = nil }
    } message: {
      Text("This Superagent will stop using it immediately. The original chat and repository files stay intact.")
    }
    .alert("Clear this Superagent's private memories?", isPresented: $confirmClear) {
      Button("Clear", role: .destructive) {
        Task {
          _ = try? await app.engine.call("superagents.memory.clear", ["agent_id": agentID])
          await app.refreshSuperagents()
          await load()
        }
      }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text("Removes all private memories owned by this Superagent. Repository files and other agents' memories remain untouched.")
    }
    .sheet(isPresented: Binding(
      get: { pendingCorrect != nil },
      set: { if !$0 { pendingCorrect = nil } }
    )) {
      VStack(alignment: .leading, spacing: 12) {
        Text("Correct Memory").font(.headline)
        TextEditor(text: $correctionText)
          .font(.body)
          .frame(height: 110)
          .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.primary.opacity(0.15)))
        HStack {
          Spacer()
          Button("Cancel") { pendingCorrect = nil }
          Button("Save Correction") {
            guard let target = pendingCorrect else { return }
            let updated = correctionText.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !updated.isEmpty else { return }
            pendingCorrect = nil
            Task {
              do {
                _ = try await app.engine.call("superagents.memory.correct", [
                  "agent_id": agentID,
                  "memory_id": string(target, "id"),
                  "expected_revision": target["revision"] as? Int ?? 1,
                  "content": updated,
                ])
                await load()
              } catch {
                self.error = error.localizedDescription
              }
            }
          }
          .buttonStyle(.borderedProminent)
        }
      }
      .padding(16)
      .frame(width: 420)
    }
    .sheet(isPresented: $showConsult) {
      VStack(alignment: .leading, spacing: 12) {
        HStack {
          VStack(alignment: .leading, spacing: 2) {
            Text("Consult Another Superagent").font(.headline)
            Text("Read-only recall across repositories. Neither agent’s memory changes.")
              .font(.caption).foregroundStyle(.secondary)
          }
          Spacer()
          Button("Done") { showConsult = false }
        }
        Picker("Target Superagent", selection: $consultTargetID) {
          ForEach(Array(otherSuperagents.enumerated()), id: \.offset) { _, candidate in
            Text(string(candidate, "name", "Superagent")).tag(string(candidate, "id"))
          }
        }
        HStack(spacing: 8) {
          TextField("Ask about conventions, APIs, or verified checks…", text: $consultQuery)
            .textFieldStyle(.roundedBorder)
          Button(consulting ? "Consulting…" : "Consult") {
            let q = consultQuery.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !q.isEmpty, !consultTargetID.isEmpty else { return }
            Task {
              consulting = true
              error = ""
              defer { consulting = false }
              do {
                consultResult = try await app.engine.call("superagents.consult", [
                  "target_agent_id": consultTargetID,
                  "requester_agent_id": agentID,
                  "query": q,
                  "limit": 4,
                ]) as? [String: Any] ?? [:]
              } catch {
                self.error = error.localizedDescription
              }
            }
          }
          .buttonStyle(.borderedProminent)
          .disabled(consulting || consultQuery.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        let consultItems = consultResult["items"] as? [[String: Any]] ?? []
        let brief = string(consultResult, "brief")
        if !consultItems.isEmpty {
          ScrollView {
            VStack(alignment: .leading, spacing: 6) {
              ForEach(Array(consultItems.enumerated()), id: \.offset) { _, entry in
                let rec = entry["record"] as? [String: Any] ?? [:]
                VStack(alignment: .leading, spacing: 3) {
                  Text(string(rec, "kind", "note").replacingOccurrences(of: "_", with: " "))
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(Color.qAccent)
                  Text(string(rec, "text"))
                    .font(.callout)
                    .textSelection(.enabled)
                }
                .padding(8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .outlinedSurface(radius: 6)
              }
            }
          }
          .frame(maxHeight: 200)
          HStack {
            Spacer()
            Button("Add to Draft") {
              if !brief.isEmpty {
                let prefix = app.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "" : "\n\n"
                app.draft += prefix + brief
                showConsult = false
                app.showSuperagentInspector = false
              }
            }
            .buttonStyle(.borderedProminent)
            .disabled(brief.isEmpty)
          }
        } else if !consultResult.isEmpty {
          Text("No matching current memories found in \(string(consultResult, "consulted_agent_name", "that Superagent")).")
            .font(.callout).foregroundStyle(.secondary)
        }
      }
      .padding(16)
      .frame(width: 480)
    }
  }
}

/// Compact native macOS MenuBarExtra popover for live status, approvals, and Superagents.
struct SuperQodeMenuBarView: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.openWindow) private var openWindow

  private func bringToFront() {
    openWindow(id: "main")
    NSApp.activate(ignoringOtherApps: true)
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Label("SuperQode", systemImage: "sparkles.rectangle.stack")
          .font(.headline)
        Spacer()
        Text(app.showsWorking ? "Running" : app.connected ? "Ready" : "Starting")
          .font(.caption)
          .foregroundStyle(app.showsWorking ? Color.qAccent : .secondary)
      }
      if app.pendingApprovalRequestID != nil {
        Button {
          bringToFront()
        } label: {
          Label("Action awaiting approval", systemImage: "hand.raised.fill")
            .foregroundStyle(.orange)
        }
        .buttonStyle(.borderedProminent)
        .tint(.orange)
      }
      if !app.superagents.isEmpty {
        Divider()
        Text("Superagents").font(.caption).foregroundStyle(.secondary)
        ForEach(Array(app.superagents.prefix(5).enumerated()), id: \.offset) { _, agent in
          let id = string(agent, "id")
          let name = string(agent, "name", "Superagent")
          let memOn = agent["memory_enabled"] as? Bool == true
          let count = agent["memory_count"] as? Int ?? 0
          Button {
            app.inspectedSuperagentID = id
            app.showSuperagentInspector = true
            bringToFront()
          } label: {
            HStack {
              Text(name).lineLimit(1)
              Spacer()
              Text(memOn ? "\(count) mem" : "off")
                .font(.caption2).foregroundStyle(.secondary)
            }
          }
          .buttonStyle(.plain)
        }
      }
      Divider()
      Button("Open SuperQode") { bringToFront() }
      Button("Quit SuperQode") { NSApp.terminate(nil) }
    }
    .padding(12)
    .frame(width: 240)
  }
}

/// Q1/Q3 macOS Pair & Panel Mode: manual review sheet with pre-disclosure scope, honest CLI status, and Save as Factory.
struct QuorumPairReviewSheet: View {
  @EnvironmentObject var app: Workspace
  @State private var seats: [[String: Any]] = []
  @State private var selectedReviewers: [String] = ["codex"]
  @State private var selectedPhase = "build"
  @State private var panelMode = false
  @State private var preview: [String: Any] = [:]
  @State private var receipt: [String: Any] = [:]
  @State private var loadingPreview = false
  @State private var running = false
  @State private var activeAttemptID = ""
  @State private var reviewTask: Task<Void, Never>?
  @State private var progressTask: Task<Void, Never>?
  @State private var liveProgress: [String: Any] = [:]
  @State private var confirmDeleteReceipt = false
  @State private var showFindings = false
  @State private var factoryPreview: [String: Any] = [:]
  @State private var showFactorySheet = false
  @State private var savingFactory = false
  @State private var factorySaved = false
  @State private var overwriteCustomFactory = false
  @State private var factoryError = ""
  @State private var error = ""

  private var scopeKey: String { "\(app.projectID)|\(app.selectedJob)" }
  private var reviewerNames: String { selectedReviewers.map { $0.capitalized }.joined(separator: ", ") }
  private var selectedReviewer: String { selectedReviewers.first ?? "codex" }
  private var selectedSeat: [String: Any]? {
    seats.first { string($0, "id") == selectedReviewer }
  }
  private var selectedSeatAvailable: Bool {
    guard !selectedReviewers.isEmpty, !string(preview, "builder").isEmpty else { return false }
    if (panelMode || selectedPhase == "release") && selectedReviewers.count < 2 { return false }
    return selectedReviewers.allSatisfy { id in
      guard id != string(preview, "builder") else { return false }
      guard let seat = seats.first(where: { string($0, "id") == id }) else { return false }
      return (seat["available"] as? Bool ?? seat["verified"] as? Bool) == true
    }
  }
  private var includedPaths: [String] {
    preview["included_paths"] as? [String] ?? []
  }
  private var excludedPaths: [[String: Any]] {
    preview["excluded_paths"] as? [[String: Any]] ?? []
  }
  private var coverageComplete: Bool {
    preview["coverage_complete"] as? Bool ?? true
  }
  private var hasChanges: Bool {
    preview["has_changes"] as? Bool ?? false
  }

  private func toggleReviewer(_ id: String) {
    if !panelMode {
      selectedReviewers = [id]
      return
    }
    if selectedReviewers.contains(id) {
      if selectedReviewers.count > 1 {
        selectedReviewers.removeAll { $0 == id }
      }
    } else {
      selectedReviewers.append(id)
    }
  }

  private func loadPreflight() async {
    guard app.connected, !app.projectID.isEmpty else { return }
    loadingPreview = true
    preview = [:]
    error = ""
    defer { loadingPreview = false }
    do {
      let routeRes = try await app.engine.call("quorum.routes", ["all_agents": true]) as? [String: Any] ?? [:]
      seats = routeRes["seats"] as? [[String: Any]] ?? []
      preview = try await app.engine.call("quorum.preview", [
        "project": app.projectID,
        "builder": app.harness.isEmpty ? app.provider : app.harness,
        "conversation_id": app.selectedJob,
      ]) as? [String: Any] ?? [:]
      if string(preview, "builder").isEmpty {
        error = "Select the author’s CLI in Threads before starting an independent review."
      }
      if !selectedSeatAvailable {
        selectedReviewers = seats.filter {
          ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true &&
            string($0, "id") != string(preview, "builder")
        }.prefix(panelMode ? 2 : 1).map { string($0, "id") }
      }
      receipt = [:]
      if let listRes = try? await app.engine.call("quorum.list", [
        "project": app.projectID,
        "conversation_id": app.selectedJob,
        "limit": 1,
      ]) as? [String: Any],
        let persisted = (listRes["items"] as? [[String: Any]])?.first {
        receipt = persisted
        app.quorumReceiptsByScope[scopeKey] = persisted
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func previewSaveAsFactory() {
    guard app.connected, !app.projectID.isEmpty else { return }
    let builder = string(preview, "builder")
    factorySaved = false
    overwriteCustomFactory = false
    factoryError = ""
    Task {
      do {
        let res = try await app.engine.call("quorum.factory.preview", [
          "project": app.projectID,
          "builder": builder,
          "reviewers": selectedReviewers,
          "phases": ["plan", "build", "qa", "release"],
          "auto_repair": true,
          "max_iterations": 2,
        ]) as? [String: Any] ?? [:]
        factoryPreview = res
        showFactorySheet = true
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  private func saveAsFactory() {
    guard app.connected, !app.projectID.isEmpty, !savingFactory else { return }
    let builder = string(preview, "builder")
    savingFactory = true
    factoryError = ""
    Task {
      defer { savingFactory = false }
      do {
        let res = try await app.engine.call("quorum.factory.save", [
          "project": app.projectID,
          "builder": builder,
          "reviewers": selectedReviewers,
          "phases": ["plan", "build", "qa", "release"],
          "auto_repair": true,
          "max_iterations": 2,
          "confirmed": true,
          "overwrite_custom": overwriteCustomFactory,
        ]) as? [String: Any] ?? [:]
        factoryPreview = res
        factorySaved = (res["saved"] as? Bool) ?? true
      } catch {
        factoryError = error.localizedDescription
      }
    }
  }

  private func cancelReview() {
    let attempt = activeAttemptID
    reviewTask?.cancel()
    progressTask?.cancel()
    running = false
    activeAttemptID = ""
    liveProgress = [:]
    if !attempt.isEmpty, app.connected {
      Task { _ = try? await app.engine.call("quorum.cancel", ["attempt_id": attempt]) }
    }
  }

  private var progressLabel: String {
    let step = string(liveProgress, "step")
    switch step {
    case "snapshot":
      let files = liveProgress["files"] as? Int ?? 0
      return "Snapshot frozen · \(files) file\(files == 1 ? "" : "s") · starting \(reviewerNames)…"
    case "round_start", "ballot":
      let round = liveProgress["round"] as? Int ?? 1
      let total = liveProgress["total_rounds"] as? Int ?? 1
      let ballots = liveProgress["ballots"] as? [[String: Any]] ?? []
      let members = liveProgress["members"] as? [String] ?? []
      let done = ballots.map { string($0, "member") }
      let waiting = members.filter { !done.contains($0) }.map(\.capitalized)
      let base = "Round \(round)/\(total) · \(ballots.count)/\(max(members.count, 1)) ballots in"
      return waiting.isEmpty ? base + " · deciding…" : base + " · waiting on " + waiting.joined(separator: ", ")
    case "round_decided":
      return "Round \(liveProgress["round"] as? Int ?? 1) decided: \(string(liveProgress, "verdict")) · finalizing…"
    default:
      return "Reviewing frozen snapshot with \(reviewerNames)…"
    }
  }

  private func pollProgress(attempt: String, project: String) async {
    while !Task.isCancelled && activeAttemptID == attempt {
      if let res = try? await app.engine.call("quorum.status", [
        "project": project, "attempt_id": attempt,
      ]) as? [String: Any],
        let prog = res["progress"] as? [String: Any], !prog.isEmpty {
        guard activeAttemptID == attempt else { return }
        liveProgress = prog
      }
      do { try await Task.sleep(for: .seconds(2)) } catch { return }
    }
  }

  private func deleteReceipt() {
    let id = string(receipt, "run_id")
    guard !id.isEmpty, app.connected else { return }
    let project = app.projectID
    let scope = scopeKey
    Task {
      do {
        _ = try await app.engine.call("quorum.delete", ["project": project, "run_id": id])
        receipt = [:]
        showFindings = false
        app.quorumReceiptsByScope[scope] = nil
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  private func startReview() {
    guard !running, !app.projectID.isEmpty, selectedSeatAvailable else { return }
    let attempt = "att_" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12)
    activeAttemptID = attempt
    running = true
    error = ""
    liveProgress = [:]
    reviewTask?.cancel()
    progressTask?.cancel()
    let expectedDigest = string(preview, "candidate_manifest_digest")
    let paths = includedPaths
    let builder = string(preview, "builder")
    let currentScope = scopeKey
    let reviewersToRun = selectedReviewers
    let phaseToRun = selectedPhase
    let project = app.projectID
    let job = app.selectedJob
    reviewTask = Task {
      defer {
        if activeAttemptID == attempt {
          running = false
          activeAttemptID = ""
          progressTask?.cancel()
          liveProgress = [:]
        }
      }
      do {
        var params: [String: Any] = [
          "project": project,
          "reviewers": reviewersToRun,
          "builder": builder,
          "phase": phaseToRun,
          "selected_paths": paths,
          "candidate_manifest_digest": expectedDigest,
          "attempt_id": attempt,
        ]
        if !job.isEmpty {
          params["conversation_id"] = job
        }
        progressTask = Task { await pollProgress(attempt: attempt, project: project) }
        let result = try await app.engine.call("quorum.review", params, timeout: .seconds(420)) as? [String: Any] ?? [:]
        guard !Task.isCancelled, currentScope == scopeKey else { return }
        if result.isEmpty {
          self.error = "Quorum review returned an empty receipt. The engine may have stopped mid-review; check Threads/engine status and try again."
          return
        }
        receipt = result
        app.quorumReceiptsByScope[currentScope] = result
      } catch is CancellationError {
        return
      } catch {
        guard activeAttemptID == attempt else { return }
        self.error = error.localizedDescription
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          HStack(spacing: 8) {
            Text("Quorum · Review latest change")
              .font(.title3.bold())
          }
          Text(panelMode
            ? "Panel mode: multiple independent subscription CLIs review a frozen snapshot with 5-criterion scoring."
            : "Pair mode: one independent subscription CLI reviews a frozen snapshot. No edits or Factory setup.")
            .font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        Button("Done") {
          cancelReview()
          app.showQuorumReview = false
        }
        .keyboardShortcut(.cancelAction)
      }

      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          // Mode (Pair / Panel) and Phase (Plan / Build / QA / Release) controls.
          HStack(spacing: 12) {
            Picker("Mode", selection: $panelMode) {
              Text("Pair (1)").tag(false)
              Text("Panel (2+)").tag(true)
            }
            .pickerStyle(.segmented)
            .frame(width: 170)
            .onChange(of: panelMode) { _, isPanel in
              if !isPanel && selectedPhase == "release" { selectedPhase = "build" }
              if !isPanel, selectedReviewers.count > 1 {
                selectedReviewers = [selectedReviewers[0]]
              }
            }

            Picker("Phase", selection: $selectedPhase) {
              Text("Plan").tag("plan")
              Text("Build").tag("build")
              Text("QA").tag("qa")
              Text("Release").tag("release")
            }
            .pickerStyle(.segmented)
            .frame(width: 260)
            .onChange(of: selectedPhase) { _, phase in
              if phase == "release" { panelMode = true }
            }
          }.disabled(running)

          HStack {
            if selectedPhase == "release" || panelMode {
              Text("Select at least two independent reviewers.").font(.caption)
            }
            Spacer()
            Button("Save as Factory…") {
              previewSaveAsFactory()
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(running || !selectedSeatAvailable)
          }

          if !error.isEmpty {
            Label(error, systemImage: "exclamationmark.triangle.fill")
              .font(.caption).foregroundStyle(.orange)
          }

          // Reviewer seat picker with honest CLI status (vendor owns authentication).
          VStack(alignment: .leading, spacing: 6) {
            Text(panelMode
              ? "Reviewers"
              : "Reviewer")
              .font(.caption.weight(.semibold))
              .foregroundStyle(.secondary)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 145))]) {
              ForEach(Array(seats.enumerated()), id: \.offset) { _, seat in
                let id = string(seat, "id")
                let available = (seat["available"] as? Bool ?? seat["verified"] as? Bool) == true
                let status = string(seat, "status", "unavailable")
                let isWriter = id == string(preview, "builder")
                let isSelected = selectedReviewers.contains(id)
                Button {
                  toggleReviewer(id)
                } label: {
                  HStack(spacing: 6) {
                    HarnessIcon(identity: HarnessIdentity(seat), size: 24).opacity(available ? 1 : 0.45)
                    VStack(alignment: .leading, spacing: 1) {
                      Text(id.capitalized).font(.caption.weight(.semibold))
                      Text(isWriter ? "Author" : available ? "Available" : status.replacingOccurrences(of: "_", with: " ").capitalized)
                        .font(.caption2).foregroundStyle(.secondary)
                    }
                  }
                  .padding(.horizontal, 10)
                  .padding(.vertical, 6)
                  .background(
                    isSelected ? Color.qAccent.opacity(0.14) : Color.primary.opacity(0.04),
                    in: RoundedRectangle(cornerRadius: 8)
                  )
                  .overlay(
                    RoundedRectangle(cornerRadius: 8)
                      .strokeBorder(isSelected ? Color.qAccent : Color.primary.opacity(0.12), lineWidth: 1)
                  )
                }
                .buttonStyle(.plain)
                .disabled(running || isWriter || !available)
              }
            }
            if let seat = selectedSeat, !((seat["available"] as? Bool ?? seat["verified"] as? Bool) == true) {
              Text(string(seat, "reason", "Install and sign in to this official CLI first."))
                .font(.caption2).foregroundStyle(.orange)
            }
          }

          // Pre-disclosure scope preview.
          VStack(alignment: .leading, spacing: 6) {
            HStack {
              Text("Review scope · \(reviewerNames)")
                .font(.caption.weight(.semibold)).foregroundStyle(.secondary)
              Spacer()
              Button("Refresh scope") { Task { await loadPreflight() } }
                .buttonStyle(.borderless).font(.caption)
                .disabled(loadingPreview || running)
            }
            if loadingPreview {
              ProgressView("Inspecting working tree…").controlSize(.small)
            } else if !hasChanges {
              Text("No local changes found to review in this repository.")
                .font(.caption).foregroundStyle(.secondary)
            } else {
              Text("\(includedPaths.count) changed \(includedPaths.count == 1 ? "file" : "files") · \(excludedPaths.count) excluded (secrets/internal)")
                .font(.caption)
              if !includedPaths.isEmpty {
                Text(includedPaths.prefix(5).joined(separator: ", ") + (includedPaths.count > 5 ? " +\(includedPaths.count - 5) more" : ""))
                  .font(.caption2.monospaced())
                  .foregroundStyle(.secondary)
                  .lineLimit(2)
              }
              if !excludedPaths.isEmpty {
                let excludedNames = excludedPaths.prefix(3).map { string($0, "path") }.filter { !$0.isEmpty }
                if !excludedNames.isEmpty {
                  Text("Excluded: \(excludedNames.joined(separator: ", "))")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
                    .lineLimit(1)
                }
              }
              if !coverageComplete {
                Label("Change exceeds single-review prompt ceiling and will pause with incomplete_coverage.", systemImage: "exclamationmark.triangle")
                  .font(.caption2).foregroundStyle(.orange)
              }
            }
          }
          .padding(10)
          .frame(maxWidth: .infinity, alignment: .leading)
          .outlinedSurface(radius: 8)

          // Compact Quorum result card (no fabricated agreement % for single reviewer).
          if !receipt.isEmpty {
            let dec = receipt["decision"] as? [String: Any] ?? [:]
            let verdict = string(dec, "verdict", "PAUSED")
            let reason = string(dec, "reason")
            let findings = receipt["findings"] as? [[String: Any]] ?? []
            let isStale = receipt["stale"] as? Bool == true
            let cov = receipt["coverage"] as? [String: Any] ?? [:]
            let covComplete = cov["complete"] as? Bool ?? false
            let reviewedCount = covComplete ? (cov["included_paths"] as? [String] ?? []).count : 0
            let recordedMembers = (receipt["members"] as? [String] ?? []).map(\.capitalized)
            let recordedLabel = recordedMembers.isEmpty ? "Unknown reviewer" : recordedMembers.joined(separator: ", ")
            let verifiedChecks = receipt["verification_passed"] as? Bool == true

            VStack(alignment: .leading, spacing: 8) {
              HStack(spacing: 8) {
                Text(verdict == "APPROVE" ? "Reviewer approved" : verdict == "REJECT" ? "Rejected" : verdict == "PAUSED" ? "Paused" : "Changes requested")
                  .font(.callout.weight(.semibold))
                  .foregroundStyle(
                    verdict == "APPROVE"
                      ? (verifiedChecks ? Color.green : Color.qAccent)
                      : verdict == "PAUSED" ? Color.orange : Color.red
                  )
                Text("· \(recordedLabel)")
                  .font(.caption).foregroundStyle(.secondary)
                if isStale {
                  Text("Stale")
                    .font(.caption2.weight(.semibold))
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Color.orange.opacity(0.16), in: Capsule())
                    .foregroundStyle(.orange)
                }
                Spacer()
                Text(verifiedChecks ? "Verified" : "Verification pending")
                  .font(.caption2).foregroundStyle(.secondary)
              }
              if recordedMembers.count >= 2, let scoring = receipt["scoring"] as? [String: Any] {
                let supportPct = Int((scoring["support_pct"] as? Double ?? 0).rounded())
                let agreementPct = scoring["agreement_pct"] as? Double
                HStack(spacing: 12) {
                  Text("Support \(supportPct)%")
                    .font(.caption2.weight(.semibold))
                  if let agr = agreementPct {
                    Text("Agreement \(Int(agr.rounded()))%")
                      .font(.caption2).foregroundStyle(.secondary)
                  }
                }
              }
              if let top = findings.first {
                Text("[\(string(top, "severity").uppercased())] \(string(top, "location")): \(string(top, "rationale"))")
                  .font(.callout)
                  .lineLimit(3)
              } else if !reason.isEmpty {
                Text(reason).font(.callout).foregroundStyle(.secondary)
              }
              HStack(spacing: 12) {
                Text("\(reviewedCount) \(reviewedCount == 1 ? "file" : "files") reviewed · \(findings.count) \(findings.count == 1 ? "finding" : "findings")")
                  .font(.caption2).foregroundStyle(.secondary)
                Spacer()
                if !findings.isEmpty {
                  Button(showFindings ? "Hide evidence" : "Inspect evidence") {
                    showFindings.toggle()
                  }
                  .buttonStyle(.borderless).font(.caption)
                }
                Button("Delete", role: .destructive) {
                  confirmDeleteReceipt = true
                }
                .buttonStyle(.borderless).font(.caption)
              }
              if showFindings && !findings.isEmpty {
                Divider()
                ScrollView {
                  VStack(alignment: .leading, spacing: 6) {
                    ForEach(Array(findings.enumerated()), id: \.offset) { _, f in
                      VStack(alignment: .leading, spacing: 2) {
                        Text("[\(string(f, "severity").uppercased())] \(string(f, "location"))")
                          .font(.caption2.weight(.semibold))
                          .foregroundStyle(f["blocking"] as? Bool == true ? .orange : .secondary)
                        Text(string(f, "rationale"))
                          .font(.caption)
                          .textSelection(.enabled)
                      }
                    }
                  }
                }
                .frame(maxHeight: 140)
              }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .outlinedSurface(radius: 10)
          }

        }
      }
      HStack {
        if running {
          ProgressView().controlSize(.small)
          Text(progressLabel)
            .font(.caption).foregroundStyle(.secondary)
            .lineLimit(2)
          Spacer()
          Button("Cancel", role: .destructive) {
            cancelReview()
          }
        } else {
          Spacer()
          Button(receipt.isEmpty ? "Review latest change" : "Review again") {
            startReview()
          }
          .buttonStyle(.borderedProminent)
          .disabled(!selectedSeatAvailable || !hasChanges || loadingPreview)
        }
      }
    }
    .padding(18)
    .frame(width: 580, height: 600)
    .task { await loadPreflight() }
    .alert("Delete this Quorum review?", isPresented: $confirmDeleteReceipt) {
      Button("Cancel", role: .cancel) {}
      Button("Delete", role: .destructive) { deleteReceipt() }
    } message: {
      Text("The stored receipt and its findings will be permanently removed.")
    }
    .sheet(isPresented: $showFactorySheet) {
      let existingCustom = factoryPreview["existing_custom"] as? Bool == true
      VStack(alignment: .leading, spacing: 12) {
        Text("Save as Software Factory")
          .font(.headline)
        Text("Creates a validated .superqode/factory.yaml wiring your selected Quorum reviewers and revision loop into Factory Studio.")
          .font(.callout)
          .foregroundStyle(.secondary)
        if existingCustom && !factorySaved {
          Label("An existing custom .superqode/factory.yaml was detected.", systemImage: "exclamationmark.triangle.fill")
            .font(.caption).foregroundStyle(.orange)
          Toggle("Overwrite existing .superqode/factory.yaml", isOn: $overwriteCustomFactory)
            .font(.caption)
        } else {
          Text(factorySaved ? "Saved .superqode/factory.yaml" : "Validated .superqode/factory.yaml")
            .font(.caption).foregroundStyle(factorySaved ? .green : .secondary)
        }
        ScrollView {
          Text(string(factoryPreview, "yaml"))
            .font(.caption2.monospaced())
            .frame(maxWidth: .infinity, alignment: .leading)
            .textSelection(.enabled)
        }
        .frame(maxHeight: 240)
        .padding(8)
        .outlinedSurface(radius: 8)
        if !factoryError.isEmpty {
          Label(factoryError, systemImage: "exclamationmark.triangle.fill")
            .font(.caption).foregroundStyle(.orange)
        }
        if factorySaved {
          Label("Saved to .superqode/factory.yaml. Commit the file before running a reproducible Factory trial.", systemImage: "checkmark.circle.fill")
            .font(.caption).foregroundStyle(.green)
        }
        HStack {
          Button("Cancel") { showFactorySheet = false }
          Spacer()
          if factorySaved {
            Button("Open Factory Studio") {
              showFactorySheet = false
              app.section = "Factory Studio"
            }
            .buttonStyle(.borderedProminent)
          } else {
            Button(savingFactory ? "Saving…" : "Save .superqode/factory.yaml") {
              saveAsFactory()
            }
            .buttonStyle(.borderedProminent)
            .disabled(savingFactory || (existingCustom && !overwriteCustomFactory))
          }
        }
      }
      .padding(16)
      .frame(width: 540)
    }
  }
}


/// Drafts are explicit local contracts. Worker admission and execution remain in Tools.
private struct EngineerWorkOrders: View {
  @EnvironmentObject private var app: Workspace
  let agentID: String
  let project: String
  @State private var expanded = false
  @State private var goal = ""
  @State private var check = ""
  @State private var minutes = 10
  @State private var request = UUID().uuidString
  @State private var busy = false
  @State private var orders = [[String: Any]]()
  @State private var failure = ""
  @State private var receipt = ""

  var body: some View {
    DisclosureGroup("WorkOrders", isExpanded: $expanded) {
      VStack(alignment: .leading, spacing: 10) {
        ForEach(Array(orders.prefix(3).enumerated()), id: \.offset) { _, item in
          Text("\(string(item, "status").capitalized) · \(string(item, "goal"))")
            .lineLimit(2)
        }
        TextField("Goal for this engineer", text: $goal, axis: .vertical).lineLimit(2...4)
        TextField("Acceptance command", text: $check)
        Stepper("Time limit · \(minutes) min", value: $minutes, in: 1...60)
        Text("Core · 1 worker · 1 attempt · 30 tool calls")
        Text("Saves a draft in .superqode/workorders. The engineer is linked by ID. No memory is copied and no commands run until you start work separately.")
          .foregroundStyle(.secondary)
        if !failure.isEmpty { Text(failure).foregroundStyle(.orange) }
        if !receipt.isEmpty {
          Text(receipt).textSelection(.enabled)
        }
        HStack {
          Button("Save draft") { save() }.buttonStyle(.borderedProminent)
            .disabled(goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
              || check.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          Button("Open WorkOrders") { app.openTools("work") }
        }
      }
      .textFieldStyle(.roundedBorder).padding(.top, 8).disabled(busy)
      .onChange(of: [goal, check, String(minutes)]) { _, _ in request = UUID().uuidString }
    }
    .task(id: expanded) { if expanded { await refresh() } }
  }

  private func refresh() async {
    do {
      let data = try await app.engine.call("workorders.snapshot", ["project": project]) as? [String: Any]
      if !Task.isCancelled {
        orders = (data?["items"] as? [[String: Any]] ?? []).filter { string($0, "superagent_id") == agentID }
      }
    } catch { if !Task.isCancelled { failure = error.localizedDescription } }
  }

  private func save() {
    guard project == app.projectID, !busy else { return }
    busy = true
    failure = ""
    receipt = ""
    Task {
      defer { busy = false }
      do {
        let data = try await app.engine.call("superagents.draft_workorder", [
          "project": project, "agent_id": agentID, "goal": goal, "check": check,
          "max_seconds": minutes * 60, "request_id": request
        ]) as? [String: Any] ?? [:]
        receipt = "\(string(data, "status").capitalized) · \(string(data, "work_order_id"))"
        goal = ""
        check = ""
        await refresh()
      } catch { failure = error.localizedDescription }
    }
  }
}
