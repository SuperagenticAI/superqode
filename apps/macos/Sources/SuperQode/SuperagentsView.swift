import SwiftUI

/// Superagent state helpers on Workspace (macOS).
@MainActor extension Workspace {
  var activeSuperagent: [String: Any]? {
    guard !activeSuperagentID.isEmpty else { return nil }
    return superagents.first { string($0, "id") == activeSuperagentID }
  }

  func refreshSuperagents() async {
    guard connected else { superagents = []; return }
    if let rows = try? await engine.call("superagents.list", [:]) as? [[String: Any]] {
      superagents = rows
      if !activeSuperagentID.isEmpty && !rows.contains(where: { string($0, "id") == activeSuperagentID }) {
        activeSuperagentID = ""
      }
    }
  }

  func selectSuperagent(_ agent: [String: Any]) {
    let id = string(agent, "id")
    guard !id.isEmpty else { return }
    activeSuperagentID = id
    superagentMode = "select"
    let path = string(agent, "repo_path")
    if !path.isEmpty && string(agent, "project_id") != projectID {
      openProjectInAgentSpace(path)
    }
    section = "Workspace"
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
}

/// Full-page flagship Superagents, SpecMem & Quorum workspace (accessible from the main sidebar & top bar).
struct SuperagentsHubView: View {
  @EnvironmentObject var app: Workspace
  @State private var quorumSeats: [[String: Any]] = []
  @State private var recentReceipts: [[String: Any]] = []
  @State private var loadingQuorum = false

  private let columns = [
    GridItem(.adaptive(minimum: 320, maximum: 520), spacing: 14)
  ]

  private func loadHubData() async {
    guard app.connected else { return }
    loadingQuorum = true
    defer { loadingQuorum = false }
    await app.refreshSuperagents()
    if let routeRes = try? await app.engine.call("quorum.routes", [:]) as? [String: Any] {
      quorumSeats = routeRes["seats"] as? [[String: Any]] ?? []
    }
    if !app.projectID.isEmpty,
      let listRes = try? await app.engine.call("quorum.list", [
        "project": app.projectID,
        "limit": 6,
      ]) as? [String: Any] {
      recentReceipts = listRes["items"] as? [[String: Any]] ?? []
    } else {
      recentReceipts = []
    }
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 22) {
        // Hero Header
        HStack(alignment: .top, spacing: 16) {
          PageTitle(
            eyebrow: "Superagents · SpecMem · Quorum",
            title: "Superagents",
            subtitle: "Git-backed coding agents with local-first SpecMem memory and multi-model Quorum review across your preauthenticated CLIs."
          )
          Spacer(minLength: 12)
          HStack(spacing: 10) {
            Button {
              app.showQuorumReview = true
            } label: {
              Label("Quorum Review", systemImage: "checkmark.shield")
                .font(.system(size: 13, weight: .semibold))
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
            .disabled(!app.connected || app.projectID.isEmpty)

            Button {
              app.openCreateSuperagent()
            } label: {
              Label("New Superagent", systemImage: "plus")
                .font(.system(size: 13, weight: .semibold))
            }
            .buttonStyle(BrandButtonStyle())
            .disabled(!app.connected || app.projectID.isEmpty)
          }
          .padding(.top, 6)
        }

        // Quorum Preauthenticated CLI Status Bar
        VStack(alignment: .leading, spacing: 10) {
          HStack {
            Label("Quorum Reviewers (Preauthenticated Official CLIs)", systemImage: "checkmark.shield.fill")
              .font(.system(size: 13, weight: .semibold))
              .foregroundStyle(Color.qAccent)
            Spacer()
            if loadingQuorum {
              ProgressView().controlSize(.small)
            } else {
              Button("Refresh") { Task { await loadHubData() } }
                .buttonStyle(.borderless)
                .font(.caption)
            }
          }
          HStack(spacing: 10) {
            ForEach(Array(quorumSeats.enumerated()), id: \.offset) { _, seat in
              let id = string(seat, "id")
              let available = (seat["available"] as? Bool ?? seat["verified"] as? Bool) == true
              let status = string(seat, "status", "unavailable")
              HStack(spacing: 8) {
                Circle()
                  .fill(available ? Color.green : Color.orange)
                  .frame(width: 8, height: 8)
                VStack(alignment: .leading, spacing: 1) {
                  Text(id.capitalized).font(.system(size: 12.5, weight: .semibold))
                  Text(available ? "Available · Subscription CLI" : status.replacingOccurrences(of: "_", with: " ").capitalized)
                    .font(.caption2).foregroundStyle(.secondary)
                }
              }
              .padding(.horizontal, 12)
              .padding(.vertical, 8)
              .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 9))
              .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
            }
            Spacer()
            Button {
              app.showQuorumReview = true
            } label: {
              Text("Review latest change →")
                .font(.system(size: 12.5, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .disabled(!app.connected || app.projectID.isEmpty)
          }
        }
        .padding(14)
        .outlinedSurface(radius: 12)

        // Superagents Board
        if app.projectID.isEmpty {
          VStack(spacing: 12) {
            Image(systemName: "folder.badge.plus")
              .font(.system(size: 32))
              .foregroundStyle(.secondary)
            Text("Open a Git repository to create Superagents")
              .font(.headline)
            Text("Superagents bind persistent SpecMem memory and multi-model Quorum reviews to a repository.")
              .font(.callout).foregroundStyle(.secondary)
          }
          .frame(maxWidth: .infinity)
          .padding(36)
          .outlinedSurface(radius: 14)
        } else if app.superagents.isEmpty {
          VStack(spacing: 16) {
            Image(systemName: "sparkles")
              .font(.system(size: 36))
              .foregroundStyle(Color.qAccent)
            Text("Create your first Superagent")
              .font(.title2.bold())
            Text("Give this repository a persistent agent identity with local-first SpecMem memory (zero cloud lock-in, full provenance, Correct & Forget) and independent Quorum reviews across Codex, Antigravity, and Grok.")
              .font(.callout)
              .foregroundStyle(.secondary)
              .multilineTextAlignment(.center)
              .frame(maxWidth: 560)
            HStack(spacing: 12) {
              Button {
                app.openCreateSuperagent()
              } label: {
                Label("Create Superagent", systemImage: "plus")
                  .font(.system(size: 13.5, weight: .semibold))
              }
              .buttonStyle(BrandButtonStyle())

              Button {
                app.showQuorumReview = true
              } label: {
                Label("Run Quorum Review", systemImage: "checkmark.shield")
                  .font(.system(size: 13.5, weight: .semibold))
              }
              .buttonStyle(.bordered)
              .controlSize(.large)
            }
          }
          .frame(maxWidth: .infinity)
          .padding(36)
          .outlinedSurface(radius: 14)
        } else {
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
                let memCount = agent["memory_count"] as? Int ?? 0
                let isActive = app.activeSuperagentID == id

                VStack(alignment: .leading, spacing: 12) {
                  HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 3) {
                      HStack(spacing: 7) {
                        Circle()
                          .fill(isActive ? Color.qAccent : (memEnabled ? Color.green : Color.secondary))
                          .frame(width: 8, height: 8)
                        Text(name).font(.headline)
                        if isActive {
                          Text("Active")
                            .font(.caption2.weight(.semibold))
                            .padding(.horizontal, 7).padding(.vertical, 2)
                            .background(Color.qAccent.opacity(0.16), in: Capsule())
                            .foregroundStyle(Color.qAccent)
                        }
                      }
                      Text(role).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer()
                    Pill(title: harness.uppercased())
                  }

                  HStack(spacing: 12) {
                    Label(repoName, systemImage: "folder")
                      .font(.caption).foregroundStyle(.secondary)
                    Label(memEnabled ? "SpecMem · \(memCount) memories" : "Memory off", systemImage: "brain")
                      .font(.caption).foregroundStyle(memEnabled ? Color.primary : Color.secondary)
                  }

                  Divider()

                  HStack(spacing: 8) {
                    Button {
                      app.selectSuperagent(agent)
                      app.section = "Workspace"
                    } label: {
                      Label("Open in Threads", systemImage: "bubble.left.and.bubble.right")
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
                      app.selectSuperagent(agent)
                      app.showQuorumReview = true
                    } label: {
                      Label("Quorum", systemImage: "checkmark.shield")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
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

        // Recent Quorum Reviews
        if !recentReceipts.isEmpty {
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
                  Button("Inspect") {
                    app.showQuorumReview = true
                  }
                  .buttonStyle(.bordered)
                  .controlSize(.mini)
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
    .task(id: app.projectID) {
      await loadHubData()
    }
  }
}

/// Collapsible Superagents section in the Mac sidebar (always discoverable when a project is open).
struct SuperagentsSidebarSection: View {
  @EnvironmentObject var app: Workspace
  @State private var expanded = true

  var body: some View {
    if !app.projectID.isEmpty {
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
          if app.superagents.isEmpty {
            Button { app.openCreateSuperagent() } label: {
              HStack(spacing: 6) {
                Image(systemName: "sparkles")
                  .font(.system(size: 11, weight: .semibold))
                  .foregroundStyle(Color.qAccent)
                Text("New Superagent")
                  .font(.system(size: 12, weight: .medium))
                Spacer()
                Text("SpecMem")
                  .font(.system(size: 10))
                  .foregroundStyle(.secondary)
              }
              .padding(.horizontal, 8)
              .padding(.vertical, 6)
              .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 8))
              .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(!app.connected)
          } else {
            ForEach(Array(app.superagents.enumerated()), id: \.offset) { _, agent in
              let id = string(agent, "id")
              let name = string(agent, "name", "Superagent")
              let repoName = URL(fileURLWithPath: string(agent, "repo_path")).lastPathComponent
              let selected = app.activeSuperagentID == id
              let memEnabled = agent["memory_enabled"] as? Bool == true
              let memCount = agent["memory_count"] as? Int ?? 0
              HStack(spacing: 6) {
                Button { app.selectSuperagent(agent) } label: {
                  HStack(spacing: 7) {
                    Circle()
                      .fill(selected ? Color.qAccent : (memEnabled ? Color.green.opacity(0.75) : Color.secondary.opacity(0.4)))
                      .frame(width: 7, height: 7)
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
                .help("Inspect \(name)'s SpecMem memories")
                .accessibilityLabel("Inspect \(name) memory")
              }
              .padding(.horizontal, 8)
              .padding(.vertical, 5)
              .background(selected ? Color.qAccent.opacity(0.12) : Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 8))
              .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(selected ? Color.qAccent.opacity(0.45) : Color.clear, lineWidth: 1))
            }
          }
        }
      }
      .padding(.bottom, 4)
    }
  }
}

/// Compact strip shown above the Mac composer when a Superagent is active.
struct SuperagentActiveBanner: View {
  @EnvironmentObject var app: Workspace

  var body: some View {
    if let agent = app.activeSuperagent {
      let id = string(agent, "id")
      let name = string(agent, "name", "Superagent")
      let repoName = URL(fileURLWithPath: string(agent, "repo_path")).lastPathComponent
      let memEnabled = agent["memory_enabled"] as? Bool == true
      let memCount = agent["memory_count"] as? Int ?? 0
      HStack(spacing: 8) {
        Circle().fill(Color.qAccent).frame(width: 7, height: 7)
        Text("\(name) · \(repoName)")
          .font(.system(size: 11.5, weight: .semibold))
          .lineLimit(1)
        Text(memEnabled ? "Memory · SpecMem (\(memCount))" : "Memory · Off")
          .font(.system(size: 11))
          .foregroundStyle(.secondary)
          .lineLimit(1)
        Spacer(minLength: 4)
        Button("Memory") { app.openSuperagentInspector(id) }
          .buttonStyle(.bordered)
          .controlSize(.mini)
        Button("Quorum") { app.showQuorumReview = true }
          .buttonStyle(.bordered)
          .controlSize(.mini)
          .help("Review latest change with an independent subscription CLI")
        Button("Plain Session") { app.detachToPlainSession() }
          .buttonStyle(.borderless)
          .font(.system(size: 11))
          .foregroundStyle(.secondary)
          .help("Start a clean ordinary session without Superagent memory")
      }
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

/// Sheet to create a Git-backed Superagent from the current repo or an existing session.
struct CreateSuperagentSheet: View {
  @EnvironmentObject var app: Workspace
  @State private var name = ""
  @State private var role = ""
  @State private var error = ""
  @State private var saving = false

  private var suggestedName: String {
    let base = string(app.project, "name")
    return base.isEmpty ? "Atlas" : base
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(app.createSuperagentSessionID.isEmpty ? "New Superagent" : "Create Superagent from Session")
        .font(.title3.bold())
      Text("A Superagent is a named engineering agent bound to one Git repository with inspectable local SpecMem memory on this Mac.")
        .font(.callout)
        .foregroundStyle(.secondary)
      TextField("Name (e.g. \(suggestedName))", text: $name)
        .textFieldStyle(.roundedBorder)
      TextField("Optional role (e.g. Checkout & payments engineer)", text: $role)
        .textFieldStyle(.roundedBorder)
      HStack(spacing: 6) {
        Image(systemName: "internaldrive").foregroundStyle(Color.qAccent)
        Text("Memory · SpecMem on this Mac (private by default, outside Git)")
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
          .disabled(saving || app.projectID.isEmpty)
          .keyboardShortcut(.defaultAction)
      }
    }
    .padding(20)
    .frame(width: 440)
    .onAppear {
      if name.isEmpty { name = suggestedName }
    }
  }

  private func create() {
    saving = true
    error = ""
    Task {
      defer { saving = false }
      do {
        var params: [String: Any] = [
          "project": app.projectID,
          "name": name.trimmingCharacters(in: .whitespacesAndNewlines),
          "role": role.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if !app.createSuperagentSessionID.isEmpty {
          params["session_id"] = app.createSuperagentSessionID
        }
        let created = try await app.engine.call("superagents.create", params) as? [String: Any] ?? [:]
        await app.refreshSuperagents()
        app.activeSuperagentID = string(created, "id")
        app.showCreateSuperagent = false
        app.notice = "Created Superagent \(string(created, "name", name)) with local SpecMem memory."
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
          Text(memoryEnabled ? "SpecMem on this Mac · outside Git" : "Memory is off for this Superagent")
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
            Text("Read-only recall across repositories. Neither SpecMem store is modified.")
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
  @State private var showFindings = false
  @State private var factoryPreview: [String: Any] = [:]
  @State private var showFactorySheet = false
  @State private var factoryStatus = ""
  @State private var error = ""

  private var scopeKey: String { "\(app.projectID)|\(app.selectedJob)" }
  private var selectedReviewer: String { selectedReviewers.first ?? "codex" }
  private var selectedSeat: [String: Any]? {
    seats.first { string($0, "id") == selectedReviewer }
  }
  private var selectedSeatAvailable: Bool {
    guard !selectedReviewers.isEmpty else { return false }
    if panelMode && selectedReviewers.count < 2 { return false }
    return selectedReviewers.allSatisfy { id in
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
    error = ""
    defer { loadingPreview = false }
    do {
      let routeRes = try await app.engine.call("quorum.routes", [:]) as? [String: Any] ?? [:]
      seats = routeRes["seats"] as? [[String: Any]] ?? []
      if !selectedSeatAvailable,
        let firstAvailable = seats.first(where: { ($0["available"] as? Bool ?? $0["verified"] as? Bool) == true }) {
        selectedReviewers = [string(firstAvailable, "id", "codex")]
      }
      preview = try await app.engine.call("quorum.preview", ["project": app.projectID]) as? [String: Any] ?? [:]
      receipt = app.quorumReceiptsByScope[scopeKey] ?? [:]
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
    let builder = app.harness.isEmpty ? app.provider : app.harness
    Task {
      do {
        factoryStatus = ""
        let res = try await app.engine.call("quorum.factory.preview", [
          "project": app.projectID,
          "builder": builder.isEmpty ? "antigravity" : builder,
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

  private func confirmSaveAsFactory() {
    guard app.connected, !app.projectID.isEmpty else { return }
    let builder = app.harness.isEmpty ? app.provider : app.harness
    Task {
      do {
        _ = try await app.engine.call("quorum.factory.save", [
          "project": app.projectID,
          "builder": builder.isEmpty ? "antigravity" : builder,
          "reviewers": selectedReviewers,
          "phases": ["plan", "build", "qa", "release"],
          "auto_repair": true,
          "max_iterations": 2,
          "confirmed": true,
        ])
        factoryStatus = "Saved .superqode/factory.yaml"
        showFactorySheet = false
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  private func cancelReview() {
    let attempt = activeAttemptID
    reviewTask?.cancel()
    running = false
    activeAttemptID = ""
    if !attempt.isEmpty, app.connected {
      Task { _ = try? await app.engine.call("quorum.cancel", ["attempt_id": attempt]) }
    }
  }

  private func startReview() {
    guard !running, !app.projectID.isEmpty, selectedSeatAvailable else { return }
    let attempt = "att_" + UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12)
    activeAttemptID = attempt
    running = true
    error = ""
    reviewTask?.cancel()
    let expectedDigest = string(preview, "candidate_manifest_digest")
    let paths = includedPaths
    let builder = app.harness.isEmpty ? app.provider : app.harness
    let currentScope = scopeKey
    let reviewersToRun = selectedReviewers
    let phaseToRun = selectedPhase
    reviewTask = Task {
      defer {
        running = false
        activeAttemptID = ""
      }
      do {
        var params: [String: Any] = [
          "project": app.projectID,
          "reviewers": reviewersToRun,
          "builder": builder,
          "phase": phaseToRun,
          "selected_paths": paths,
          "candidate_manifest_digest": expectedDigest,
          "attempt_id": attempt,
        ]
        if !app.selectedJob.isEmpty {
          params["conversation_id"] = app.selectedJob
        }
        let result = try await app.engine.call("quorum.review", params) as? [String: Any] ?? [:]
        guard !Task.isCancelled else { return }
        receipt = result
        app.quorumReceiptsByScope[currentScope] = result
      } catch is CancellationError {
        self.error = "Quorum review cancelled."
      } catch {
        self.error = error.localizedDescription
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("Quorum · Review latest change")
            .font(.title3.bold())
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

      // Mode (Pair / Panel) and Phase (Plan / Build / QA / Release) controls.
      HStack(spacing: 12) {
        Picker("Mode", selection: $panelMode) {
          Text("Pair (1)").tag(false)
          Text("Panel (2+)").tag(true)
        }
        .pickerStyle(.segmented)
        .frame(width: 170)
        .onChange(of: panelMode) { _, isPanel in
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
        .frame(width: 240)

        Spacer()
        Button("Save as Factory…") {
          previewSaveAsFactory()
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .disabled(running || !selectedSeatAvailable)
      }

      if !factoryStatus.isEmpty {
        Label(factoryStatus, systemImage: "checkmark.circle.fill")
          .font(.caption).foregroundStyle(.green)
      }

      if !error.isEmpty {
        Label(error, systemImage: "exclamationmark.triangle.fill")
          .font(.caption).foregroundStyle(.orange)
      }

      // Reviewer seat picker with honest CLI status (vendor owns authentication).
      VStack(alignment: .leading, spacing: 6) {
        Text(panelMode
          ? "Independent reviewers (select 2+ preauthenticated official CLIs)"
          : "Independent reviewer (preauthenticated official CLI)")
          .font(.caption.weight(.semibold))
          .foregroundStyle(.secondary)
        HStack(spacing: 8) {
          ForEach(Array(seats.enumerated()), id: \.offset) { _, seat in
            let id = string(seat, "id")
            let available = (seat["available"] as? Bool ?? seat["verified"] as? Bool) == true
            let status = string(seat, "status", "unavailable")
            let isSelected = selectedReviewers.contains(id)
            Button {
              toggleReviewer(id)
            } label: {
              HStack(spacing: 6) {
                Circle()
                  .fill(available ? Color.green : Color.orange)
                  .frame(width: 7, height: 7)
                VStack(alignment: .leading, spacing: 1) {
                  Text(id.capitalized).font(.caption.weight(.semibold))
                  Text(available ? "Available" : status.replacingOccurrences(of: "_", with: " ").capitalized)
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
          Text("Scope disclosed to \(selectedReviewer.capitalized)")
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

      HStack {
        if running {
          ProgressView().controlSize(.small)
          Text("Reviewing frozen snapshot with \(selectedReviewer.capitalized)…")
            .font(.caption).foregroundStyle(.secondary)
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
    .frame(width: 580)
    .task { await loadPreflight() }
    .sheet(isPresented: $showFactorySheet) {
      VStack(alignment: .leading, spacing: 12) {
        Text("Save as Software Factory")
          .font(.headline)
        if factoryPreview["existing_custom"] as? Bool == true {
          Label("An existing custom .superqode/factory.yaml was detected and will be preserved.", systemImage: "exclamationmark.triangle.fill")
            .font(.caption).foregroundStyle(.orange)
        } else {
          Text("Validated .superqode/factory.yaml preview:")
            .font(.caption).foregroundStyle(.secondary)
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
        HStack {
          Spacer()
          Button("Cancel") { showFactorySheet = false }
          Button("Save .superqode/factory.yaml") { confirmSaveAsFactory() }
            .buttonStyle(.borderedProminent)
            .disabled(factoryPreview["existing_custom"] as? Bool == true)
        }
      }
      .padding(16)
      .frame(width: 520)
    }
  }
}
