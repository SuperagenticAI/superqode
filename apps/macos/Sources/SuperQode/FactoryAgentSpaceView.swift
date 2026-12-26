import AppKit
import SwiftUI

/// Multi-Repo Agent Space manager: group local repositories once, assign per-repo harnesses
/// or subscriptions, discover which repos a goal impacts, and prepare isolated Git worktrees
/// across all impacted repos without touching main checkouts.
struct FactoryAgentSpaceSheet: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.dismiss) private var dismiss

  @State private var spaces: [[String: Any]] = []
  @State private var selectedSpaceID = ""
  @State private var runs: [[String: Any]] = []
  @State private var busy = false
  @State private var notice = ""
  @State private var errorText = ""

  // Create form
  @State private var showingCreator = false
  @State private var newName = ""
  @State private var newRepos: [DraftSpaceRepo] = []

  // Run / discover form
  @State private var goal = ""
  @State private var discovery: [String: Any]?

  private var selectedSpace: [String: Any]? {
    spaces.first { string($0, "id") == selectedSpaceID } ?? spaces.first
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Label("Multi-Repo Agent Spaces", systemImage: "square.stack.3d.up")
          .font(.title3.bold())
        Spacer()
        Button {
          newName = ""
          newRepos = []
          if !app.project.isEmpty {
            let p = string(app.project, "path")
            if !p.isEmpty {
              newRepos.append(DraftSpaceRepo(path: p, role: string(app.project, "name"), harness: "workbench"))
            }
          }
          showingCreator.toggle()
        } label: {
          Label(showingCreator ? "Back to spaces" : "New Agent Space", systemImage: showingCreator ? "chevron.left" : "plus")
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.small)
        Button("Done") { dismiss() }
          .controlSize(.small)
      }

      Text("Group your local repos once (for example core + web + SDK). Each repo can use its own CLI subscription or model, and every multi-repo trial runs in isolated Git worktrees without copying local credential files.")
        .font(.callout).foregroundStyle(.secondary)

      if !errorText.isEmpty {
        Label(errorText, systemImage: "exclamationmark.triangle")
          .font(.caption).foregroundStyle(.orange)
      }
      if !notice.isEmpty {
        Label(notice, systemImage: "checkmark.circle.fill")
          .font(.caption).foregroundStyle(.green)
      }

      Divider()

      if showingCreator {
        creatorView
      } else {
        spacesContentView
      }
    }
    .padding(20)
    .frame(minWidth: 740, minHeight: 540)
    .task { await reload() }
  }

  private var creatorView: some View {
    VStack(alignment: .leading, spacing: 12) {
      TextField("Agent Space name (e.g. SuperQode Product)", text: $newName).controlSize(.large)
        .textFieldStyle(.roundedBorder)

      HStack {
        Text("Repositories (\(newRepos.count))").font(.headline)
        Spacer()
        Button {
          pickRepoFolders()
        } label: {
          Label("Add repo folders…", systemImage: "folder.badge.plus")
        }
      }

      if newRepos.isEmpty {
        Text("Click Add repo folders… to pick 2 or more local repositories.")
          .font(.callout).foregroundStyle(.secondary)
          .frame(maxWidth: .infinity, minHeight: 120)
      } else {
        ScrollView {
          VStack(spacing: 8) {
            ForEach($newRepos) { $repo in
              HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 2) {
                  Text((repo.path as NSString).lastPathComponent).font(.subheadline.weight(.semibold))
                  Text((repo.path as NSString).abbreviatingWithTildeInPath)
                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                .frame(width: 190, alignment: .leading)
                TextField("Role (e.g. API, Web, SDK)", text: $repo.role).controlSize(.large)
                  .textFieldStyle(.roundedBorder)
                TextField("Harness (e.g. codex-cli, workbench)", text: $repo.harness).controlSize(.large)
                  .textFieldStyle(.roundedBorder)
                  .frame(width: 165)
                Button(role: .destructive) {
                  newRepos.removeAll { $0.id == repo.id }
                } label: {
                  Image(systemName: "trash")
                }
                .buttonStyle(.plain)
              }
              .padding(8)
              .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8))
            }
          }
        }
      }

      Spacer()
      HStack {
        Spacer()
        Button("Cancel") { showingCreator = false }
        Button("Save Agent Space") {
          Task { await saveNewSpace() }
        }
        .buttonStyle(.borderedProminent)
        .disabled(busy || newName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || newRepos.isEmpty)
      }
    }
  }

  private var spacesContentView: some View {
    HStack(alignment: .top, spacing: 16) {
      VStack(alignment: .leading, spacing: 8) {
        Text("Saved Spaces").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
        if spaces.isEmpty {
          Text("No Agent Spaces yet.\nClick New Agent Space to group your repos.")
            .font(.caption).foregroundStyle(.secondary)
            .padding(.top, 8)
        } else {
          ScrollView {
            VStack(alignment: .leading, spacing: 6) {
              ForEach(Array(spaces.enumerated()), id: \.offset) { _, sp in
                let sid = string(sp, "id")
                let repos = sp["repositories"] as? [[String: Any]] ?? []
                Button {
                  selectedSpaceID = sid
                  discovery = nil
                  Task { await reloadRuns() }
                } label: {
                  VStack(alignment: .leading, spacing: 2) {
                    Text(string(sp, "name", sid)).font(.subheadline.weight(.semibold))
                    Text("\(repos.count) repo\(repos.count == 1 ? "" : "s")")
                      .font(.caption).foregroundStyle(.secondary)
                  }
                  .frame(maxWidth: .infinity, alignment: .leading)
                  .padding(8)
                  .background(
                    (selectedSpace.map { string($0, "id") } == sid ? Color.qAccent.opacity(0.18) : Color.qPanel),
                    in: RoundedRectangle(cornerRadius: 8)
                  )
                }
                .buttonStyle(.plain)
              }
            }
          }
        }
      }
      .frame(width: 190)

      Divider()

      if let space = selectedSpace {
        let sid = string(space, "id")
        let repos = space["repositories"] as? [[String: Any]] ?? []
        ScrollView {
          VStack(alignment: .leading, spacing: 14) {
            HStack {
              Text(string(space, "name", sid)).font(.headline)
              Spacer()
              Button(role: .destructive) {
                Task { await deleteSelected(sid) }
              } label: {
                Label("Delete", systemImage: "trash")
              }
              .controlSize(.small)
            }

            VStack(alignment: .leading, spacing: 6) {
              ForEach(Array(repos.enumerated()), id: \.offset) { _, r in
                HStack(spacing: 8) {
                  Image(systemName: "folder.fill").foregroundStyle(Color.qAccent)
                  VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 6) {
                      Text(string(r, "id")).font(.subheadline.weight(.medium))
                      if !string(r, "harness").isEmpty {
                        Text(string(r, "harness"))
                          .font(.caption2.weight(.semibold))
                          .padding(.horizontal, 6).padding(.vertical, 2)
                          .background(Color.qAccent.opacity(0.14), in: Capsule())
                      }
                      if !string(r, "verify").isEmpty {
                        Text(string(r, "verify"))
                          .font(.caption2.monospaced())
                          .foregroundStyle(.secondary)
                      }
                    }
                    Text((string(r, "path") as NSString).abbreviatingWithTildeInPath)
                      .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                  }
                  Spacer()
                }
                .padding(8)
                .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8))
              }
            }

            VStack(alignment: .leading, spacing: 8) {
              Text("Run a cross-repo goal").font(.subheadline.weight(.semibold))
              WritingField("Describe a feature touching one or more repos…", text: $goal, size: .goal)
              HStack(spacing: 8) {
                Button("Discover impacted repos") {
                  Task { await discover(sid) }
                }
                .disabled(busy || goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                Button("Prepare isolated worktree trial") {
                  Task { await prepareTrial(sid) }
                }
                .buttonStyle(.borderedProminent)
                .disabled(busy || goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
              }
            }

            if let disc = discovery {
              let impacted = disc["impacted"] as? [[String: Any]] ?? []
              let conf = disc["confidence"] as? Double ?? 0
              VStack(alignment: .leading, spacing: 4) {
                Text("Impact preview (confidence \(Int(conf * 100))%)").font(.caption.weight(.semibold))
                if impacted.isEmpty {
                  Text("No strong token match; preparing a trial will include all repos in this space.")
                    .font(.caption).foregroundStyle(.secondary)
                } else {
                  ForEach(Array(impacted.enumerated()), id: \.offset) { _, row in
                    Text("• \(string(row, "id")) (\(string(row, "harness"))) · score \(row["score"] ?? 0)")
                      .font(.caption)
                  }
                }
              }
              .padding(10)
              .background(Color.qAccent.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
            }

            if !runs.isEmpty {
              VStack(alignment: .leading, spacing: 8) {
                Text("Multi-Repo Trials").font(.subheadline.weight(.semibold))
                ForEach(Array(runs.enumerated()), id: \.offset) { _, run in
                  let runID = string(run, "id")
                  let runRepos = run["repositories"] as? [[String: Any]] ?? []
                  VStack(alignment: .leading, spacing: 6) {
                    HStack {
                      Text(string(run, "goal")).font(.subheadline.weight(.medium)).lineLimit(1)
                      Spacer()
                      Text(string(run, "status").uppercased())
                        .font(.caption2.weight(.bold))
                        .foregroundStyle(string(run, "status") == "cleaned" ? Color.secondary : Color.green)
                      if string(run, "status") != "cleaned" {
                        Button("Clean worktrees") {
                          Task { await cleanupRun(runID) }
                        }
                        .controlSize(.mini)
                      }
                    }
                    ForEach(Array(runRepos.enumerated()), id: \.offset) { _, rr in
                      HStack(spacing: 6) {
                        Text("Wave \((rr["wave"] as? Int ?? 0) + 1)")
                          .font(.caption2.monospaced()).foregroundStyle(.secondary)
                        Text(string(rr, "id")).font(.caption.weight(.semibold))
                        if !string(rr, "branch").isEmpty {
                          Text(string(rr, "branch")).font(.caption2.monospaced()).foregroundStyle(Color.qAccent)
                        }
                        Spacer()
                        if !string(rr, "worktree_path").isEmpty && string(run, "status") != "cleaned" {
                          Button("Open in Workspace") {
                            app.openProjectInAgentSpace(string(rr, "worktree_path"))
                            dismiss()
                          }
                          .controlSize(.mini)
                        }
                      }
                    }
                  }
                  .padding(10)
                  .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8))
                }
              }
            }
          }
        }
      } else {
        Text("Select or create an Agent Space to orchestrate work across multiple repositories.")
          .font(.callout).foregroundStyle(.secondary)
          .frame(maxWidth: .infinity, maxHeight: .infinity)
      }
    }
  }

  private func pickRepoFolders() {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.allowsMultipleSelection = true
    panel.prompt = "Add to Agent Space"
    guard panel.runModal() == .OK else { return }
    for url in panel.urls {
      let path = url.path
      if !newRepos.contains(where: { $0.path == path }) {
        newRepos.append(DraftSpaceRepo(path: path, role: url.lastPathComponent, harness: "workbench"))
      }
    }
  }

  private func reload() async {
    busy = true; errorText = ""
    defer { busy = false }
    do {
      let res = try await app.engine.call("spaces.list", [:]) as? [String: Any] ?? [:]
      spaces = res["spaces"] as? [[String: Any]] ?? []
      if selectedSpaceID.isEmpty, let first = spaces.first {
        selectedSpaceID = string(first, "id")
      }
      await reloadRuns()
    } catch { errorText = error.localizedDescription }
  }

  private func reloadRuns() async {
    guard !selectedSpaceID.isEmpty else { runs = []; return }
    do {
      let res = try await app.engine.call("spaces.runs", ["id": selectedSpaceID]) as? [String: Any] ?? [:]
      runs = res["runs"] as? [[String: Any]] ?? []
    } catch { }
  }

  private func saveNewSpace() async {
    busy = true; errorText = ""; notice = ""
    defer { busy = false }
    do {
      let payload: [[String: Any]] = newRepos.map {
        ["path": $0.path, "role": $0.role, "harness": $0.harness]
      }
      let saved = try await app.engine.call(
        "spaces.save",
        ["name": newName, "repositories": payload]
      ) as? [String: Any] ?? [:]
      selectedSpaceID = string(saved, "id")
      showingCreator = false
      notice = "Saved Agent Space '\(string(saved, "name"))'."
      await reload()
    } catch { errorText = error.localizedDescription }
  }

  private func discover(_ sid: String) async {
    busy = true; errorText = ""
    defer { busy = false }
    do {
      discovery = try await app.engine.call("spaces.discover", ["id": sid, "goal": goal]) as? [String: Any]
    } catch { errorText = error.localizedDescription }
  }

  private func prepareTrial(_ sid: String) async {
    busy = true; errorText = ""; notice = ""
    defer { busy = false }
    do {
      let trial = try await app.engine.call("spaces.prepare_trial", ["id": sid, "goal": goal]) as? [String: Any] ?? [:]
      notice = "Prepared isolated worktrees for trial \(string(trial, "id"))."
      await reloadRuns()
    } catch { errorText = error.localizedDescription }
  }

  private func cleanupRun(_ runID: String) async {
    busy = true; errorText = ""; notice = ""
    defer { busy = false }
    do {
      _ = try await app.engine.call("spaces.cleanup_trial", ["run_id": runID, "force": true])
      notice = "Cleaned up worktrees for trial \(runID)."
      await reloadRuns()
    } catch { errorText = error.localizedDescription }
  }

  private func deleteSelected(_ sid: String) async {
    busy = true; errorText = ""; notice = ""
    defer { busy = false }
    do {
      _ = try await app.engine.call("spaces.delete", ["id": sid])
      selectedSpaceID = ""
      discovery = nil
      notice = "Deleted Agent Space."
      await reload()
    } catch { errorText = error.localizedDescription }
  }
}

private struct DraftSpaceRepo: Identifiable {
  let id = UUID()
  var path: String
  var role: String
  var harness: String
}
