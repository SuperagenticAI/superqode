import AppKit
import SwiftUI

struct HarnessTaskPanel: View {
  @EnvironmentObject private var app: Workspace
  let helper: URL
  @State private var config: [String: Any] = [:]
  @State private var runs: [[String: Any]] = []
  @State private var message = ""
  @State private var busy = false

  var body: some View {
    GroupBox {
      VStack(alignment: .leading, spacing: 10) {
        if app.projectID.isEmpty {
          Text("Open a project to configure private MCP Tasks.")
        } else if !app.backgroundEngineMode {
          Text("Enable the background engine in Settings to keep runs active when you close the Mac app.")
        } else {
          if config.isEmpty {
            Text("Core · Ask · \(app.provider) · \(app.model)")
            Button("Enable and copy private MCP configuration") { enable() }
              .disabled(app.model.isEmpty || app.provider == "agent")
          } else {
            HStack {
              Text("Core · Ask · \(string(config, "provider")) · \(string(config, "model"))")
              Button("Revoke", role: .destructive) {
                if app.confirm("Revoke MCP access?", "Clients lose access immediately. Existing runs continue and can be stopped here.", button: "Revoke") {
                  change("disable")
                }
              }
            }
          }
          Text("Review approvals in Workspace or on an authorized iPhone. Enable Watch sharing on iPhone to monitor recent runs.")
            .font(.caption).foregroundStyle(.secondary)
          ForEach(runs.indices, id: \.self) { index in
            row(runs[index])
          }
          if !message.isEmpty { Text(message).font(.callout).textSelection(.enabled) }
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding(8).disabled(busy)
    } label: { Label("Private harness tasks", systemImage: "lock.shield") }
    .task(id: "\(app.projectID)-\(app.backgroundEngineMode)") {
      runs = []; config = [:]; message = ""
      guard app.backgroundEngineMode, !app.projectID.isEmpty else { return }
      while !Task.isCancelled {
        if !busy { await refresh() }
        do { try await Task.sleep(for: .seconds(3)) } catch { return }
      }
    }
  }

  private func row(_ run: [String: Any]) -> some View {
    let meta = run["_meta"] as? [String: Any]
    let info = meta?["dev.superqode/run"] as? [String: Any] ?? [:]
    let job = string(info, "job")
    let id = string(run, "taskId")
    let params = ["taskId": id, "job": job]
    return HStack {
      Button("Open \(id.prefix(8))") { app.selectJob(job, targetSection: "Workspace") }
      Text(string(run, "statusMessage")).font(.callout)
      Spacer()
      if string(info, "state") == "interrupted" && !config.isEmpty {
        Button("Retry…") {
          if app.confirm("Retry task \(id.prefix(8)) from the beginning?",
            "Review the previous run and files first. This repeats the original prompt and may duplicate side effects or model charges. Approvals start fresh.", button: "Retry") {
            change("retry", params)
          }
        }
      }
      if string(run, "status") == "working" {
        Button("Cancel", role: .destructive) { change("stop", params) }
      }
    }
  }

  private func enable() {
    let params = ["harness": "core", "provider": app.provider, "model": app.model]
    guard app.confirm("Allow private MCP tasks in \(string(app.project, "path"))?",
      "Anyone with this configuration can submit prompts, read answers and cancel their runs. Core can read project files and send context to \(app.provider) using \(app.model). Model charges may apply. Paste only into a trusted local MCP client. The clipboard clears after one minute.", button: "Enable and copy") else { return }
    change("enable", params)
  }

  private func change(_ action: String, _ fields: [String: String] = [:]) {
    let project = app.projectID
    busy = true
    Task {
      defer { busy = false }
      do {
        var params = fields
        params["project"] = project
        let reply = try await app.engine.call("mcp.runs." + action, params) as? [String: Any] ?? [:]
        message = ""
        if action == "enable" {
          let entry: [String: Any] = ["command": helper.path, "args": ["--runs"],
            "env": ["SUPERQODE_MCP_GRANT": string(reply, "token"), "SUPERQODE_MCP_STATE": string(reply, "state")]]
          let data = try JSONSerialization.data(withJSONObject: ["mcpServers": ["superqode-runs": entry]], options: [.prettyPrinted, .withoutEscapingSlashes])
          let board = NSPasteboard.general
          board.prepareForNewContents(with: .currentHostOnly)
          let copied = board.setString(String(decoding: data, as: UTF8.self), forType: .string)
          message = copied ? "Private configuration copied. Paste into your trusted client now." : "Copy failed. Revoke and try again."
          let version = board.changeCount
          Task {
            try? await Task.sleep(for: .seconds(60))
            if NSPasteboard.general.changeCount == version { NSPasteboard.general.clearContents() }
          }
        }
        await refresh()
      } catch { message = error.localizedDescription }
    }
  }

  private func refresh() async {
    let project = app.projectID
    do {
      let reply = try await app.engine.call("mcp.runs.review", ["project": project]) as? [String: Any] ?? [:]
      guard !Task.isCancelled, project == app.projectID else { return }
      config = reply["config"] as? [String: Any] ?? [:]
      runs = reply["runs"] as? [[String: Any]] ?? []
    } catch { if !Task.isCancelled { message = error.localizedDescription } }
  }
}
