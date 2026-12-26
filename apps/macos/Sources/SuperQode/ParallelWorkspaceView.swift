import SwiftUI

/// The "New thread" affordance, shared by the tab bar `+` and the Threads page.
/// A menu so a fresh parallel workspace is always one click away, while the
/// common case (a new thread in the current workspace) stays the first item.
struct NewThreadMenu<MenuLabel: View>: View {
  @EnvironmentObject var app: Workspace
  @ViewBuilder let label: () -> MenuLabel

  init(app: EnvironmentObject<Workspace> = EnvironmentObject(), @ViewBuilder label: @escaping () -> MenuLabel) {
    self._app = app
    self.label = label
  }

  private var enabled: Bool { app.workspaceCommand(.newTask)?.isEnabled == true }

  var body: some View {
    Menu {
      Button { app.runWorkspaceCommand(.newTask) } label: {
        Label("New thread here", systemImage: "square.and.pencil")
      }
      .disabled(!enabled)
      Button("New parallel workspace…") { app.showParallelWorkspace = true }
        .help("Isolated Git worktree + branch: run another agent without touching this workspace")
    } label: { label() }
  }
}

/// Creates a fresh parallel workspace: a new Git worktree + branch from the
/// repository's committed HEAD, with no quoted conversation. Reuses the reviewed
/// fork pipeline on the engine (digest check, project lease, crash recovery).
struct ParallelWorkspaceView: View {
  @EnvironmentObject var app: Workspace
  @DialogDismiss private var dismiss
  @State private var title = "Parallel task"
  @State private var branch = "superqode/parallel-" + String(UUID().uuidString.prefix(8)).lowercased()
  @State private var failure = ""
  @State private var busy = false
  @State private var closed = false

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      PageTitle(eyebrow: "Run agents side by side", title: "New parallel workspace",
        subtitle: "A separate working directory and Git branch on this Mac. Create it when the source is idle, then run both agents independently.")
      TextField("Task name", text: $title).controlSize(.large).textFieldStyle(.roundedBorder)
      TextField("New Git branch", text: $branch).controlSize(.large).textFieldStyle(.roundedBorder)
      Text("Files start at the repository's committed HEAD. Pending edits, ignored files, credentials and agent sessions are not copied. Nothing leaves your Mac.")
        .font(.callout).foregroundStyle(.secondary)
      if busy { ProgressView("Creating the isolated workspace…") }
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
      Spacer()
      HStack {
        Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
        Spacer()
        Button("Create workspace") { create() }
          .buttonStyle(BrandButtonStyle())
          .disabled(busy || app.projectID.isEmpty
            || title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || branch.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      }
      Text("The workspace opens with an empty composer. Choose its agent and subscription, then describe the task. Merge its branch with Git when you are ready.")
        .font(.caption).foregroundStyle(.secondary)
    }
    .padding(24).frame(width: 620, height: 480)
    .onDisappear { closed = true }
  }

  private func create() {
    busy = true; failure = ""
    let project = app.projectID
    let name = title.trimmingCharacters(in: .whitespacesAndNewlines)
    let ref = branch.trimmingCharacters(in: .whitespacesAndNewlines)
    Task {
      defer { busy = false }
      do {
        // No source conversation id → the engine plans a fresh workspace from HEAD.
        let preview = try await app.engine.call("threads.fork.preview",
          ["project": project, "title": name, "branch": ref]) as? [String: Any] ?? [:]
        guard !closed, app.projectID == project else { return }
        if !string(preview, "blocked_reason").isEmpty {
          failure = string(preview, "blocked_reason")
          return
        }
        let result = try await app.engine.call("threads.fork.create", [
          "project": project,
          "title": string(preview, "title"), "branch": string(preview, "branch"),
          "fork_id": string(preview, "fork_id"), "expected_digest": string(preview, "digest"),
        ]) as? [String: Any] ?? [:]
        guard !closed, app.projectID == project else { return }
        app.showParallelWorkspace = false
        try await app.openForkWorkspace(result)
      } catch { failure = error.localizedDescription }
    }
  }
}

/// Sidebar fleet view: sibling worktrees forked from the current repository, so
/// you can jump between agents working the same repo in isolated worktrees.
struct ParallelWorkspacesSidebarSection: View {
  @EnvironmentObject var app: Workspace

  private var siblings: [[String: Any]] {
    app.forkWorkspaces.filter {
      string($0, "project") != app.projectID
        && string($0, "state") == "ready"
    }
  }

  var body: some View {
    if !siblings.isEmpty {
      VStack(alignment: .leading, spacing: 6) {
        HStack {
          Text("PARALLEL WORKSPACES")
            .font(.system(size: 10, weight: .bold)).tracking(1.4).foregroundStyle(.secondary)
          Text("\(siblings.count)")
            .font(.system(size: 10, design: .monospaced)).foregroundStyle(.tertiary)
          Spacer()
          Button { app.showParallelWorkspace = true } label: {
            Image(systemName: "plus").font(.system(size: 11, weight: .semibold))
          }
          .buttonStyle(.plain)
          .disabled(!app.connected || app.projectID.isEmpty)
          .help("New parallel workspace")
          .accessibilityLabel("New parallel workspace")
        }
        ForEach(siblings, id: \.projectRowID) { fork in
          Button { app.perform { try await app.openForkWorkspace(fork) } } label: {
            HStack(spacing: 7) {
              Image(systemName: "arrow.triangle.branch")
                .font(.system(size: 11)).foregroundStyle(Color.qAccent)
              VStack(alignment: .leading, spacing: 1) {
                Text(string(fork, "title")).font(.system(size: 12, weight: .medium)).lineLimit(1)
                Text(string(fork, "branch")).font(.system(size: 10, design: .monospaced))
                  .foregroundStyle(.secondary).lineLimit(1)
              }
              Spacer(minLength: 0)
            }
            .contentShape(Rectangle())
          }
          .buttonStyle(.plain)
          .help("Open " + string(fork, "title"))
        }
      }
    }
  }
}
