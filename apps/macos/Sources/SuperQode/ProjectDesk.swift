import AppKit
import SwiftUI

private enum DeskPage: String, CaseIterable, Identifiable {
  case inbox = "Inbox"
  case agents = "Agents"
  case history = "Import history"
  case issue = "Issues & PRs"
  case changes = "Compare builds"
  case evidence = "Evidence"
  case trees = "Worktrees"
  case preview = "UI check"
  case terminal = "Terminal"
  case devices = "My devices"
  case schedule = "Schedules"
  case privacy = "Keychain"
  case updates = "Updates"
  var id: String { rawValue }
  var icon: String {
    switch self {
    case .inbox: return "tray"
    case .agents: return "person.2"
    case .history: return "square.and.arrow.down"
    case .issue: return "list.bullet.clipboard"
    case .changes: return "square.split.2x1"
    case .evidence: return "checkmark.seal"
    case .trees: return "arrow.triangle.branch"
    case .preview: return "macwindow"
    case .terminal: return "terminal"
    case .devices: return "desktopcomputer"
    case .schedule: return "calendar"
    case .privacy: return "key"
    case .updates: return "shippingbox"
    }
  }
}

struct ProjectDesk: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss
  @State private var page = DeskPage.inbox
  @State private var query = ""
  @State private var goal = ""
  @State private var inboxGoal = ""
  @State private var roster = [String]()
  private var team: String { roster.joined(separator: ",") }
  @State private var reference = ""
  @State private var file = ""
  @State private var detail = ""
  @State private var fields = [String: String]()
  @State private var data = [String: Any]()
  @State private var extra = [String: Any]()
  @State private var busy = false
  @State private var error = ""
  @State private var checked: Date?
  @State private var allowPhone = false
  @State private var key = UUID().uuidString
  @State private var confirmDelete: [String: Any]?
  private var items: [[String: Any]] { data["items"] as? [[String: Any]] ?? [] }
  private var project: String { string(app.project, "path") }
  private func field(_ key: String) -> Binding<String> {
    Binding(get: { fields[key] ?? "" }, set: { fields[key] = $0 })
  }

  var body: some View {
    HStack(spacing: 0) {
      VStack(alignment: .leading, spacing: 12) {
        Label("Project desk", systemImage: "square.grid.2x2.fill").font(.title3.bold())
        Text(URL(fileURLWithPath: project).lastPathComponent).foregroundStyle(.secondary).lineLimit(
          1)
        ScrollView {
          VStack(alignment: .leading, spacing: 3) {
            ForEach(DeskPage.allCases) { item in
              if item == .changes || item == .terminal || item == .privacy {
                Divider().padding(.vertical, 6)
              }
              Button {
                page = item
              } label: {
                Label(item.rawValue, systemImage: item.icon).frame(
                  maxWidth: .infinity, alignment: .leading
                )
                .padding(8).background(
                  page == item ? Color.teal.opacity(0.18) : .clear,
                  in: RoundedRectangle(cornerRadius: 8)
                )
                .contentShape(Rectangle())
              }.buttonStyle(.plain).disabled(busy)
            }
          }
        }
        Label("On this Mac", systemImage: "lock.shield").font(.caption).foregroundStyle(.secondary)
      }.padding(16).frame(width: 194).background(.quaternary.opacity(0.45))
      Divider()
      VStack(alignment: .leading, spacing: 16) {
        HStack {
          Text(page.rawValue).font(.title2.bold())
          Spacer()
          if busy { ProgressView().controlSize(.small) }
          Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
        }
        if !error.isEmpty {
          Label(error, systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
            .textSelection(.enabled)
        }
        ScrollView {
          VStack(alignment: .leading, spacing: 14) {
            switch page {
            case .inbox: inbox
            case .agents: agents
            case .history: history
            case .issue, .changes: tasks
            case .trees: trees
            case .terminal: DeskTerminal().environmentObject(app)
            case .devices: devices
            case .evidence, .schedule: records
            case .privacy, .updates: settings
            case .preview: DeskPreview().environmentObject(app)
            }
          }.frame(maxWidth: .infinity, alignment: .leading).padding(2)
        }.disabled(busy)
      }.padding(22).textFieldStyle(.roundedBorder)
    }
    .frame(minWidth: 820, idealWidth: 900, minHeight: 620, idealHeight: 685)
    .task(id: page) {
      data = [:]
      goal = ""
      key = UUID().uuidString
      extra = [:]
      error = ""
      file = ""
      fields = [:]
      detail = ""
      checked = nil
      if page == .inbox { refresh() }
      if page == .agents { call("agents") }
      if page == .issue || page == .changes {
        roster = []
        call("agents") { result in
          extra = result
          var ids = [String]()
          for role in roles {
            let choice = candidates(for: role).first { !ids.contains(string($0, "id")) }
            ids.append(choice.map { string($0, "id") } ?? "")
          }
          roster = ids
        }
      }
      if page == .trees { call("trees") }
      if page == .devices { call("host") }
      if page == .schedule { call("schedule") }
      if page == .updates { call("versions") }
    }
    .onChange(of: app.projectID) { _, _ in dismiss() }
    .alert(
      "Remove this clean merged worktree?",
      isPresented: Binding(get: { confirmDelete != nil }, set: { if !$0 { confirmDelete = nil } }),
      presenting: confirmDelete
    ) { row in
      Button("Cancel", role: .cancel) {}
      Button("Remove", role: .destructive) {
        call(
          "trees",
          [
            "op": "remove", "path": string(row, "path"), "head": string(row, "head"),
            "confirm": true,
          ]
        ) { _ in call("trees") }
      }
    } message: { row in
      Text(string(row, "path") + "\nThe branch stays in Git.")
    }
  }
  private func call(
    _ action: String, _ args: [String: Any] = [:], _ completion: (([String: Any]) -> Void)? = nil
  ) {
    guard !busy else { return }
    let id = app.projectID
    busy = true
    error = ""
    Task {
      do {
        let response =
          try await app.engine.call(
            "desk." + action, args.merging(["project": id]) { _, b in b }, timeout: .seconds(1800))
          as? [String: Any] ?? [:]
        busy = false
        guard id == app.projectID else { return }
        checked = Date()
        if let completion { completion(response) } else { data = response }
      } catch {
        busy = false
        self.error = error.localizedDescription
      }
    }
  }
  private func refresh() {
    call(query.isEmpty ? "inbox" : "search", ["query": query])
  }
  private func newTask(_ text: String, run: String = "") {
    app.quorumDraft = text
    app.workflowToOpen = run
    dismiss()
    Task {
      try? await Task.sleep(for: .milliseconds(250))
      app.showQuorumWorkflow = true
    }
  }
  private var inbox: some View {
    VStack(alignment: .leading, spacing: 14) {
      VStack(alignment: .leading, spacing: 10) {
        Label("What would you like to change?", systemImage: "checkmark.shield").font(.headline)
        HStack {
          TextField("Describe one goal", text: $inboxGoal).onSubmit { newTask(inboxGoal) }
          Button("Preview team") { newTask(inboxGoal) }.disabled(
            inboxGoal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
          ).buttonStyle(.borderedProminent)
        }
        Text("No calls until you start. You decide what to apply.").font(.callout).foregroundStyle(
          .secondary)
      }.padding(16).background(Color.teal.opacity(0.09), in: RoundedRectangle(cornerRadius: 14))
      HStack {
        TextField("Find a task, file, symbol or failure", text: $query).onSubmit { refresh() }
        Button(query.isEmpty ? "Refresh" : "Search") { refresh() }
      }
      HStack {
        Text(query.isEmpty ? "Needs your attention" : "Results").font(.headline)
        Spacer()
        if let checked {
          Text(checked, style: .relative).font(.caption).foregroundStyle(.secondary)
        }
      }
      if items.isEmpty && !busy {
        Label(
          query.isEmpty ? "You’re all caught up." : "No matches in this project.",
          systemImage: "checkmark.circle"
        ).foregroundStyle(.secondary)
      }
      ForEach(Array(items.enumerated()), id: \.offset) { _, row in
        Button {
          open(row)
        } label: {
          HStack {
            Image(systemName: string(row, "kind") == "quorum" ? "person.2.fill" : "doc.text")
            VStack(alignment: .leading, spacing: 5) {
              Text(string(row, "title")).fontWeight(.medium).lineLimit(2)
              Text(
                [
                  string(row, "next"), string(row, "owner"),
                  "\((row["age_seconds"] as? Int ?? 0)/60)m",
                ].joined(separator: " · ")
              ).font(.callout).foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: "chevron.right")
          }.padding(12).outlinedSurface(radius: 10).contentShape(Rectangle())
        }.buttonStyle(.plain)
      }
    }
  }
  private func open(_ row: [String: Any]) {
    switch string(row, "kind") {
    case "quorum": newTask("", run: string(row, "id"))
    case "factory":
      app.section = "Factory Studio"
      dismiss()
    case "job":
      app.selectJob(string(row, "id"), targetSection: "Workspace")
      dismiss()
    case "issue":
      app.openProjectInAgentSpace(string(row, "path"))
      dismiss()
    default:
      app.selectedFile = String(string(row, "path").dropFirst(project.count + 1))
      app.workbenchDrawer = "Files"
      app.drawerExpanded = true
      app.section = "Workspace"
      dismiss()
    }
  }

  private var agents: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(
        "Installed agents use their own accounts. Check a supported sign-in only when you need it."
      ).foregroundStyle(.secondary)
      ForEach(Array(items.enumerated()), id: \.offset) { _, row in
        let id = string(row, "id")
        HStack {
          HarnessIcon(
            identity: HarnessIdentity([
              "id": id.hasPrefix("local-") ? "ollama" : id, "name": id.capitalized,
            ]), size: 30)
          VStack(alignment: .leading) {
            Text(
              string(row, "name", id) + " · "
                + string(row, "account").replacingOccurrences(of: "_", with: " ")
            ).bold()
            Text(string(row, "reason")).font(.caption).foregroundStyle(.secondary)
          }
          Spacer()
          if ["codex", "claude"].contains(id) {
            Button("Check sign-in") { call("agents", ["probe": id]) }
          }
        }
      }
      Divider()
      Label("Use models already on this Mac", systemImage: "desktopcomputer").font(.headline)
      Button("Find local models") { call("models") { extra = $0 } }
      if let models = extra["models"] as? [String] {
        Text(
          "Qualification uses small examples on loopback. Only a qualified writer can edit one tracked file per call."
        ).font(.callout)
        ForEach(models, id: \.self) { name in
          HStack {
            Text(name + (name == string(extra, "recommended") ? " · Recommended" : ""))
            Spacer()
            Button("Test writer") { qualify(name, "writer") }
            Button("Test reviewer") { qualify(name, "reviewer") }
          }
        }
        if models.isEmpty { Text("No compatible model found. Check Local AI.") }
      }
      Text(detail).foregroundStyle(.secondary)
    }
  }
  private func qualify(_ name: String, _ role: String) {
    call("models", [role: name]) { d in
      detail =
        "\(name) · \(role) · \(d["elapsed_ms"] as? Int ?? 0) ms · "
        + (role == "writer"
          ? "2/2 edits" : "Known defect found")
        + " · \(d["requested_context"] as? Int ?? 0) requested context"
      call("agents")
    }
  }
  private var history: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text(
        "Choose a Codex or Claude JSONL file. Only visible messages become an editable draft. The original agent session stays separate."
      )
      Button("Choose history file…") {
        let panel = NSOpenPanel()
        if panel.runModal() == .OK, let url = panel.url {
          call("import", ["file": url.path, "confirm": true]) { d in
            data = d
            detail = string(d, "text")
          }
        }
      }
      if !detail.isEmpty {
        Text(
          "\(string(data,"source")) · \(data["turns"] as? Int ?? 0) turns · \(data["attachments_excluded"] as? Int ?? 0) attachments excluded"
        )
        if data["truncated"] as? Bool == true {
          Text("Only the last 12,000 bytes fit.").foregroundStyle(.secondary)
        }
        Text((data["files"] as? [String] ?? []).joined(separator: ", ")).font(.caption)
        TextEditor(text: $detail).font(.body.monospaced()).frame(height: 270)
        Button("Add to a new draft · Ask") {
          if app.addSharedThreadContext(detail, project: app.projectID, target: "") {
            app.permissionMode = "ask"
            dismiss()
          } else {
            error = "Finish the current task before importing."
          }
        }.buttonStyle(.borderedProminent)
      }
    }
  }
  private var roles: [String] {
    page == .changes ? ["Builder A", "Builder B", "Reviewer"] : ["Builder", "Reviewer"]
  }
  private var readyTeam: Bool {
    roster.count == roles.count && !roster.contains("") && Set(roster).count == roles.count
  }
  private func candidates(for role: String) -> [[String: Any]] {
    let installed = extra["items"] as? [[String: Any]] ?? []
    return installed.filter { row in
      row["available"] as? Bool == true
        && (role == "Reviewer"
          ? !string(row, "id").hasPrefix("local-write-") : row["writer"] as? Bool == true)
    }
  }
  private var teamPicker: some View {
    VStack(alignment: .leading, spacing: 10) {
      ForEach(roles.indices, id: \.self) { i in
        let role = roles[i]
        let options = candidates(for: role)
        let id = roster.indices.contains(i) ? roster[i] : ""
        let name = string(
          options.first(where: { string($0, "id") == id }) ?? [:], "name", "Choose an agent")
        HStack {
          Text(role).frame(width: 92, alignment: .leading)
          if !id.isEmpty {
            HarnessIcon(
              identity: HarnessIdentity([
                "id": id.hasPrefix("local-") ? "ollama" : id, "name": name,
              ]), size: 24)
          }
          Menu(name) {
            ForEach(Array(options.enumerated()), id: \.offset) { _, option in
              Button(string(option, "name")) {
                guard roster.indices.contains(i) else { return }
                let next = string(option, "id")
                if let j = roster.firstIndex(of: next), j != i {
                  let canSwap = candidates(for: roles[j]).contains { string($0, "id") == id }
                  roster[j] = canSwap ? id : ""
                }
                roster[i] = next
              }
            }
          }.frame(maxWidth: 220)
        }
      }
      if !readyTeam && !busy {
        Button("Check available agents") { page = .agents }.buttonStyle(.link)
      }
    }
  }

  private var tasks: some View {
    VStack(alignment: .leading, spacing: 12) {
      let comparison = page == .changes
      let pr = goal.contains("github.com/") && goal.contains("/pull/")
      Text(
        comparison
          ? "Two builders, one independent reviewer and the same sealed checks. Four calls at most. A tie leaves both patches separate."
          : "Paste an issue or GitHub URL. Issue text grants no permissions. A PR repair runs once against its checked-out head and never pushes."
      )
      TextField(comparison ? "Goal" : "Issue text or GitHub URL", text: $goal, axis: .vertical)
        .lineLimit(2...6)
      if comparison || pr {
        teamPicker
      }
      let type = comparison ? "compare" : pr ? "repair" : "issue"
      Button("Preview") {
        call(type, ["text": goal, "goal": goal, "url": goal, "team": team, "key": key])
      }.disabled(
        goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
          || ((comparison || pr) && !readyTeam))
      if let destination = data["destination"] as? String {
        Text(
          "Read " + ((data["fields"] as? [String]) ?? []).joined(separator: ", ") + " from "
            + destination
        ).textSelection(.enabled)
        Button("Fetch from GitHub") {
          call(type, ["url": goal, "text": goal, "team": team, "fetch": true])
        }
      }
      if let checklist = data["checklist"] as? [String] {
        Text(string(data, "text")).textSelection(.enabled)
        ForEach(Array(checklist.enumerated()), id: \.offset) { _, step in
          Label(step, systemImage: "square")
        }
        if let tree = data["tree"] as? String {
          Button("Open worktree") {
            app.openProjectInAgentSpace(tree)
            dismiss()
          }
        } else {
          Button("Create isolated worktree") {
            call(
              "issue", ["text": string(data, "text"), "id": string(data, "id"), "confirm": true])
          }
        }
      }
      if let pin = data["fingerprint"] as? String {
        Text("Commit " + String(string(data, "head", string(data, "base")).prefix(12))).font(
          .body.monospaced())
        Text((data["failed"] as? [String] ?? []).joined(separator: ", "))
        Button(comparison ? "Compare · up to 4 calls" : "Reproduce and repair · up to 2 calls") {
          call(
            type,
            [
              "goal": goal, "url": goal, "team": team, "key": key, "fetch": true,
              "fingerprint": pin, "confirm": true,
            ])
        }.buttonStyle(.borderedProminent)
      }
      Text(string(data, "reason")).font(.headline)
      ForEach(Array((data["candidates"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) {
        index, row in
        HStack {
          Label(
            "Candidate \(index+1)",
            systemImage: row["pass_gate"] as? Bool == true ? "checkmark.seal" : "pause.circle")
          Text(row["pass_gate"] as? Bool == true ? "Passed" : "Needs work")
          Spacer()
          Button("Inspect") { newTask("", run: string(row, "run")) }
        }
      }
      if let id = data["winner"] as? String { Button("Inspect winner") { newTask("", run: id) } }
      if let id = data["run"] as? String {
        Button("Inspect review and checks") { newTask("", run: id) }
      }
      if let diff = data["patch"] as? String {
        Text(diff).font(.body.monospaced()).textSelection(.enabled)
      }
    }.onChange(of: goal) { _, _ in
      data = [:]
      key = UUID().uuidString
    }.onChange(of: team) { _, _ in
      data = [:]
      key = UUID().uuidString
    }
  }
  private var trees: some View {
    VStack(alignment: .leading, spacing: 12) {
      Button("Refresh disk usage") { call("trees", ["measure": true]) }
      ForEach(Array(items.enumerated()), id: \.offset) { _, row in
        VStack(alignment: .leading, spacing: 5) {
          Text(string(row, "branch", "Detached")).font(.headline)
          Text(string(row, "path")).font(.caption).textSelection(.enabled)
          let size =
            (row["bytes"] as? Int64).map {
              ByteCountFormatter.string(fromByteCount: $0, countStyle: .file)
            } ?? "Size unknown"
          Text(
            [
              string(row, "owner"), String(string(row, "base").prefix(8)), size,
              row["dirty"] as? Bool == false ? "Clean" : "Check changes",
              row["merged"] as? Bool == true ? "Merged" : "Unmerged",
            ].joined(separator: " · ")
          ).foregroundStyle(.secondary)
          if row["can_remove"] as? Bool == true {
            Button("Remove worktree…", role: .destructive) { confirmDelete = row }
          }
          if row["missing"] as? Bool == true {
            Button("Locate moved worktree…") {
              let panel = NSOpenPanel()
              panel.canChooseDirectories = true
              panel.canChooseFiles = false
              if panel.runModal() == .OK, let url = panel.url {
                call(
                  "trees",
                  [
                    "op": "repair", "path": string(row, "path"), "target": url.path,
                    "confirm": true,
                  ]
                ) { _ in call("trees") }
              }
            }
          }
        }.padding(10).frame(maxWidth: .infinity, alignment: .leading).outlinedSurface(radius: 10)
      }
    }
  }

  private var records: some View {
    VStack(alignment: .leading, spacing: 12) {
      TextField("Run ID or locator", text: $reference)
      if page == .evidence {
        Button("Inspect evidence") { call("proof", ["run": reference]) }
        if let summary = data["summary"] as? [String: Any] {
          Text(
            [string(summary, "review"), string(summary, "execution"), string(summary, "delivery")]
              .joined(separator: " · ")
          ).font(.headline)
          Text("Base " + string(data, "base")).font(.caption.monospaced()).textSelection(.enabled)
          Text(string(data, "candidate")).font(.caption.monospaced()).textSelection(.enabled)
          Text(string(data, "inspect")).font(.callout.monospaced()).textSelection(.enabled)
          if let path = data["record"] as? String {
            Text(path).textSelection(.enabled).font(.caption)
          }
          ForEach(Array((data["changes"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) {
            _, h in
            Text(
              "\(string(h,"file")) \(string(h,"hunk")) · \(string(h,"writer")) → \((h["reviewers"] as? [String] ?? []).joined(separator:", "))"
            )
            Text(
              h["suite_passed"] as? Bool == true
                ? "Candidate suite passed" : "No current passing suite"
            ).font(.caption).foregroundStyle(.secondary)
            ForEach(Array((h["findings"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) {
              _, f in
              Text(string(f, "rationale") + " · " + string(f, "status")).foregroundStyle(.secondary)
            }
          }
          Button("Save redacted receipt…") {
            let panel = NSSavePanel()
            panel.nameFieldStringValue = "quorum-proof.json"
            if panel.runModal() == .OK, let url = panel.url {
              do {
                try JSONSerialization.data(
                  withJSONObject: summary, options: [.prettyPrinted, .sortedKeys]
                ).write(to: url, options: .atomic)
              } catch { self.error = error.localizedDescription }
            }
          }
          Text(string(data, "patch")).textSelection(.enabled).font(.body.monospaced())
        }
      } else {
        Text(
          "Save a daily protected build with the original team. Enable it here to run while this project is open. For a terminal-only host, run sq desk serve."
        ).foregroundStyle(.secondary)
        TextField("Short schedule name", text: field("id"))
        Toggle(
          "Allow paired devices with task and review grants to start this preset", isOn: $allowPhone
        )
        Button("Save disabled · 4 calls per run") {
          call(
            "schedule",
            ["id": field("id").wrappedValue, "op": "save", "run": reference, "phone": allowPhone]
          ) { _ in call("schedule") }
        }
        ForEach(Array(items.enumerated()), id: \.offset) { _, item in
          let enabled = item["enabled"] as? Bool == true
          let spec = item["spec"] as? [String: Any] ?? [:]
          VStack(alignment: .leading) {
            HStack {
              Text(string(item, "id")).bold()
              Spacer()
              Button(enabled ? "Disable" : "Enable") {
                call(
                  "schedule",
                  [
                    "op": enabled ? "disable" : "enable", "id": string(item, "id"),
                    "on_mac": !enabled,
                  ]
                ) {
                  _ in call("schedule")
                }
              }
            }
            Text(string(spec, "goal")).lineLimit(3)
            Text(
              "\(spec["cap"] as? Int ?? 0) calls · \((spec["team"] as? [String] ?? []).joined(separator:", ")) · \(string(item,"base").prefix(10))"
            )
            if let next = item["next"] as? Double {
              Text(Date(timeIntervalSince1970: next), style: .relative)
            }
          }.padding(12).outlinedSurface(radius: 10)
        }
      }
    }
  }
  private var devices: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text(
        "Pair through your own tailnet. Files and agents stay on the host. No repository is uploaded."
      )
      ForEach(Array(items.enumerated()), id: \.offset) { _, row in
        Button(string(row, "id") + " · " + string(row, "origin")) {
          fields = ["id": string(row, "id")]
          detail = ""
          extra = [:]
          key = UUID().uuidString
          host("catalog")
        }
      }
      TextField(
        "Device nickname",
        text: Binding(
          get: { fields["id"] ?? "" },
          set: {
            fields = ["id": $0]
            extra = [:]
            detail = ""
            key = UUID().uuidString
          }))
      DisclosureGroup("Pair another Mac") {
        TextField("https://machine.tailnet.ts.net", text: field("origin"))
        SecureField("One-time pairing code", text: field("code"))
        HStack {
          Button("Request pairing") { host("pair") }
          Button("Finish after Mac approval") { host("claim") }
          Button("Forget locally") { host("forget") }
        }
      }
      Button("Refresh shared projects") { host("catalog") }
      if let receipt = extra["received"] as? Double {
        Text(Date(timeIntervalSince1970: receipt), style: .relative)
      }
      let result = extra["result"] as? [String: Any] ?? [:]
      ForEach(Array((result["profiles"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) {
        _, row in
        Button(string(row, "name") + " · " + string(row, "permission_note")) {
          fields["scope"] = string(row, "project")
          fields["profile"] = string(row, "id")
          host("files")
        }
      }
      if !field("profile").wrappedValue.isEmpty {
        Label(
          field("id").wrappedValue + " · " + field("scope").wrappedValue,
          systemImage: "desktopcomputer")
        if let names = extra["result"] as? [String] {
          DisclosureGroup("Files on host · \(names.count)") {
            ForEach(names.prefix(100), id: \.self) { name in
              Button(name) {
                fields["path"] = name
                host("preview")
              }.buttonStyle(.link)
            }
          }
        }
        TextField("Project-relative file", text: field("path"))
        Button("Preview file") { host("preview") }
        TextField("Task on this host", text: field("prompt"))
        Button("Start task on selected host") { host("run") }.disabled(
          field("prompt").wrappedValue.isEmpty)
      }
      TextField("Reconnect by job ID", text: field("job"))
      Button("Check job") { host("status") }
      Text(detail).textSelection(.enabled).font(.body.monospaced())
    }
  }
  private func host(_ op: String) {
    var params: [String: Any] = fields
    params["op"] = op
    params["key"] = key
    call("host", params) { row in
      fields["code"] = ""
      extra = row
      if let r = row["result"] as? [String: Any], op == "run", let job = r["id"] as? String {
        fields["job"] = job
        key = UUID().uuidString
        fields["prompt"] = ""
      }
      if op == "pair" {
        detail = "Approve this device on the other Mac."
      } else if op == "claim" || op == "forget" {
        detail =
          row["pending"] as? Bool == true ? "Waiting for approval." : "Device list refreshed."
        call("host")
      } else if op == "catalog" {
        detail = ""
      } else if let value = row["result"],
        let bytes = try? JSONSerialization.data(
          withJSONObject: value, options: [.prettyPrinted, .fragmentsAllowed])
      {
        detail = String(decoding: bytes.prefix(16000), as: UTF8.self)
      }
    }
  }
  private var settings: some View {
    VStack(alignment: .leading, spacing: 12) {
      if page == .updates {
        Text(
          "Mac \(string(data,"mac")) · Engine \(string(data,"engine")) · iPhone \(string(data,"phone"))"
        ).font(.headline)
        Text(string(data, "schema") + " · No automatic update requests.")
        Button("Check downloaded app…") {
          let panel = NSOpenPanel()
          if panel.runModal() == .OK, let url = panel.url {
            file = url.path
            call("update", ["file": file]) { extra = $0 }
          }
        }
        if let next = extra["proposed"] as? [String: Any] {
          Text(
            "Verified update " + string(next, "version") + " · Keep " + string(extra, "rollback")
              + " for rollback.")
          Button("Install beside the current app") {
            call(
              "update",
              ["file": file, "fingerprint": string(extra, "fingerprint"), "confirm": true]
            ) {
              detail = string($0, "installed")
              extra = [:]
            }
          }
        }
      } else {
        Text(
          "Grant one trusted executable access to an existing Keychain item for this project on this Mac. Never paste a secret here. Other workers receive no grant."
        )
        TextField("Reference name", text: field("id"))
        TextField("Keychain service", text: field("service"))
        TextField("Keychain account", text: field("account"))
        TextField("Absolute executable path", text: field("tool"))
        TextField("Variable, e.g. BUILD_TOKEN", text: field("variable"))
        Button("Grant only this tool") {
          var params: [String: Any] = fields
          params["op"] = "grant"
          params["confirm"] = true
          call("secret", params) { _ in
            detail =
              "Granted. Use sq desk secret " + field("id").wrappedValue
              + " --op run --confirm to launch it."
          }
        }
        Button("Revoke", role: .destructive) {
          call("secret", ["id": field("id").wrappedValue, "op": "revoke"]) { _ in
            detail = "Grant removed."
          }
        }
      }
      Text(detail).textSelection(.enabled)
    }
  }
}

private struct DeskTerminal: View {
  @EnvironmentObject var app: Workspace
  @State private var id = "project"
  @State private var input = ""
  @State private var output = ""
  @State private var state: [String: Any] = [:]
  @State private var error = ""
  @State private var sending = false
  private var lease: String { string(state, "lease") }
  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text(
        "An optional shell on this Mac. Detach to keep it running after closing the app. Reattach by name within this project."
      )
      HStack {
        TextField("Terminal name", text: $id).disabled(!lease.isEmpty)
        if lease.isEmpty {
          Button("New shell") { Task { await send("new") } }
          Button("Attach") { Task { await send("attach") } }
        } else {
          Button("Detach") { Task { await send("detach") } }
          Button("End shell", role: .destructive) { Task { await send("close") } }
        }
      }.disabled(sending)
      Text(error).foregroundStyle(.orange)
      Text(String(output.suffix(14000))).font(.body.monospaced()).textSelection(.enabled)
        .padding(12).frame(maxWidth: .infinity, minHeight: 270, alignment: .bottomLeading)
        .background(.black.opacity(0.12), in: RoundedRectangle(cornerRadius: 10))
      TextField("Command", text: $input).onSubmit { Task { await send("input") } }.disabled(
        lease.isEmpty || sending)
    }.task(id: lease) {
      while !lease.isEmpty && !Task.isCancelled {
        do { try await Task.sleep(for: .seconds(1)) } catch { return }
        if !sending { await send("read") }
      }
    }.onDisappear {
      let token = lease
      let project = app.projectID
      if !token.isEmpty {
        Task {
          _ = try? await app.engine.call(
            "desk.terminal", ["project": project, "op": "detach", "id": id, "lease": token])
        }
      }
    }
  }
  private func send(_ op: String) async {
    guard !sending else { return }
    sending = true
    defer { sending = false }
    let args: [String: Any] = [
      "project": app.projectID, "op": op, "id": id, "lease": lease,
      "cursor": state["cursor"] as? Int ?? 0, "seq": (state["seq"] as? Int ?? 0) + 1,
      "text": input + "\n",
    ]
    do {
      let row = try await app.engine.call("desk.terminal", args) as? [String: Any] ?? [:]
      if op == "input" { input = "" }
      if op == "attach" || op == "new" { output = "" }
      output = String((output + string(row, "text")).suffix(65536))
      state = op == "close" || op == "detach" ? [:] : row
      error =
        row["exit"] != nil
        ? "Shell exited."
        : row["wake_gap"] as? Bool == true
          ? "Host resumed after a gap. Check output before continuing." : ""
    } catch {
      state = [:]
      self.error = error.localizedDescription
    }
  }
}
