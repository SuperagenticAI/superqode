import AppKit
import SwiftUI

/// CodeGem-only settings. Rendering this panel never downloads a CLI or calls Google.
struct CodeGemAPIView: View {
  @EnvironmentObject var app: Workspace
  @State private var enabled = true
  @State private var loaded = false
  @State private var state = "Not installed"
  @State private var version = ""
  @State private var jobs: [[String: Any]] = []
  @State private var failure = ""
  @State private var busy = false

  var body: some View {
    GroupBox("CodeGem · Gemini API tools") {
      VStack(alignment: .leading, spacing: 10) {
        Toggle("Enable Gemini API tools", isOn: Binding(
          get: { enabled },
          set: { value in enabled = value; Task { await save(value) } }
        )).disabled(!loaded || busy)
        Text("Generate media, understand files and research while coding. The latest CLI downloads only when first needed. API usage is separate from the coding model.")
          .font(.caption).foregroundStyle(.secondary)
        HStack {
          Text(state + (version.isEmpty ? "" : " · " + version)).font(.caption)
          Spacer()
          Button("Refresh") { Task { await refresh() } }.disabled(busy)
        }
        if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
        ForEach(jobs, id: \.apiJobID) { job in
          VStack(alignment: .leading, spacing: 6) {
            Text(string(job, "operation") + " · " + string(job, "status")).font(.headline)
            Text(string(job, "job_id")).font(.caption).textSelection(.enabled)
            HStack {
              Button("Status") { Task { await act("status", job) } }
              Button("Collect") { Task { await act("collect", job) } }
              Button("Cancel job") { Task { await act("cancel", job) } }
            }.disabled(busy)
            ForEach(Array((job["artifacts"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, artifact in
              CodeGemArtifactPreview(artifact: artifact).environmentObject(app)
              Button("Open " + string(artifact, "path")) { Task { await open(artifact) } }
            }
            if let result = job["result_path"] as? String {
              Button("Open report") { Task { await open(["path": result]) } }
            }
          }.padding(.vertical, 6)
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding(8)
    }.task(id: app.projectID) { loaded = false; await refresh() }
  }

  private func refresh() async {
    guard !app.projectID.isEmpty else { return }
    let identity = app.projectID
    do {
      let result = try await app.engine.call("codegem.api.status", ["project": identity]) as? [String: Any] ?? [:]
      guard identity == app.projectID else { return }
      enabled = result["enabled"] as? Bool ?? true
      state = string(result, "status"); version = string(result, "version")
      failure = string(result, "error")
      jobs = result["jobs"] as? [[String: Any]] ?? []; loaded = true
    } catch { failure = error.localizedDescription }
  }
  private func save(_ value: Bool) async {
    busy = true; defer { busy = false }
    do {
      _ = try await app.engine.call("codegem.api.settings", ["project": app.projectID, "enabled": value])
      await refresh()
    } catch { failure = error.localizedDescription }
  }
  private func act(_ action: String, _ job: [String: Any]) async {
    busy = true; defer { busy = false }
    do {
      _ = try await app.engine.call("codegem.api.job", ["project": app.projectID, "action": action, "job_id": string(job, "job_id")])
      await refresh()
    } catch { failure = error.localizedDescription }
  }
  private func open(_ artifact: [String: Any]) async {
    do {
      let result = try await app.engine.call("codegem.api.artifact", ["project": app.projectID, "path": string(artifact, "path")]) as? [String: Any] ?? [:]
      if let path = result["path"] as? String { NSWorkspace.shared.open(URL(fileURLWithPath: path)) }
    } catch { failure = error.localizedDescription }
  }
}

private extension Dictionary where Key == String, Value == Any {
  var apiJobID: String { self["job_id"] as? String ?? "" }
}

private struct CodeGemArtifactPreview: View {
  @EnvironmentObject var app: Workspace
  let artifact: [String: Any]
  @State private var image: NSImage?
  var body: some View {
    Group {
      if let image {
        Image(nsImage: image).resizable().scaledToFit().frame(maxWidth: 360, maxHeight: 200)
          .accessibilityLabel(string(artifact, "path"))
      }
    }.task(id: string(artifact, "path")) {
      guard string(artifact, "mime_type").hasPrefix("image/"),
        (artifact["size_bytes"] as? Int ?? 0) < 20_000_000 else { return }
      do {
        let result = try await app.engine.call("codegem.api.artifact", ["project": app.projectID, "path": string(artifact, "path")]) as? [String: Any] ?? [:]
        if let path = result["path"] as? String { image = NSImage(contentsOfFile: path) }
      } catch { image = nil }
    }
  }
}
