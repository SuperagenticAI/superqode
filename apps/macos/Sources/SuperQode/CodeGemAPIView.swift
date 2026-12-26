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
  @State private var apiKeyInput = ""
  @State private var showKeyForm = false
  @State private var keySaved = false
  @State private var savingKey = false
  @State private var credential = ""
  @State private var triedRestore = false

  var body: some View {
    GroupBox("CodeGem · Gemini API CLI tools") {
      VStack(alignment: .leading, spacing: 10) {
        HStack(spacing: 10) {
          Toggle("Enable Gemini API tools", isOn: Binding(
            get: { enabled },
            set: { value in enabled = value; Task { await save(value) } }
          )).disabled(!loaded || busy)
          Spacer()
          Pill(
            title: state + (version.isEmpty ? "" : " · " + version),
            color: state == "Ready" ? .green : state == "Disabled" ? .secondary : .qAccent
          )
          Button("Refresh") { Task { await refresh() } }
            .buttonStyle(.bordered).controlSize(.small).disabled(busy)
        }
        Text("Ask CodeGem to generate or edit images, create speech, music, or video, analyze PDFs and screenshots, or run background research. Uses your Google API key (GOOGLE_API_KEY or GEMINI_API_KEY) and works even when CodeGem codes with a local Gemma model.")
          .font(.callout).foregroundStyle(.secondary)
        if enabled {
          Text("Tip: No manual CLI setup required. SuperQode automatically downloads and verifies the latest official gemini-api release on first use. Toggle off anytime to disable downloads and API tool calls.")
            .font(.caption).foregroundStyle(.secondary)
          HStack(alignment: .top, spacing: 6) {
            Image(systemName: "info.circle").foregroundStyle(.secondary).padding(.top, 1)
            Text("Cost notice: Downloads and status checks are free. When CodeGem triggers a Gemini API CLI operation (image, speech, music, video, or research), usage is billed directly to your Google API account separately from your coding model.")
              .font(.caption).foregroundStyle(.secondary)
          }
          .padding(8)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 8))
        }
        if keySaved {
          HStack(spacing: 8) {
            Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
            Text("Google API key saved securely in Keychain. CodeGem is ready to use Gemini API CLI.")
              .font(.caption.weight(.medium))
          }
          .padding(9)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Color.green.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
          .transition(.move(edge: .top).combined(with: .opacity))
        }
        if enabled && (state == "Needs API key" || credential == "missing" || showKeyForm) {
          VStack(alignment: .leading, spacing: 8) {
            Text(state == "Needs API key" ? "Add your Google API key to enable Gemini API CLI" : "Update Google API key")
              .font(.caption.weight(.semibold))
            HStack(spacing: 8) {
              SecureField("Paste Google API key (AIza…)", text: $apiKeyInput).controlSize(.large)
                .textFieldStyle(.roundedBorder)
                .disabled(savingKey)
              Button {
                Task { await saveAPIKey() }
              } label: {
                if savingKey { ProgressView().controlSize(.small) }
                else { Label("Save key", systemImage: "key.fill") }
              }
              .buttonStyle(.borderedProminent)
              .controlSize(.small)
              .disabled(savingKey || apiKeyInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
            Text("Stored securely in macOS Keychain. Never written to project files, prompts, or logs.")
              .font(.caption2).foregroundStyle(.secondary)
          }
          .padding(10)
          .background(Color.qAccent.opacity(0.07), in: RoundedRectangle(cornerRadius: 9))
          .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.qAccent.opacity(0.25), lineWidth: 1))
          .transition(.opacity.combined(with: .scale(scale: 0.98)))
        } else if enabled && loaded {
          Button {
            withAnimation(.spring(response: 0.32, dampingFraction: 0.8)) { showKeyForm = true }
          } label: {
            Label("Update Google API key…", systemImage: "key")
              .font(.caption)
          }
          .buttonStyle(.plain)
          .foregroundStyle(Color.qAccent)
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
      credential = string(result, "credential_source")
      failure = string(result, "error")
      jobs = result["jobs"] as? [[String: Any]] ?? []; loaded = true
      if credential == "missing" && !triedRestore {
        triedRestore = true
        if await app.restoreSavedProviderKey("google") { await refresh() }
      }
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
  private func saveAPIKey() async {
    let trimmed = apiKeyInput.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !trimmed.isEmpty else { return }
    savingKey = true
    failure = ""
    defer { savingKey = false }
    do {
      try await app.storeProviderCredential("google", key: trimmed, remember: true)
      apiKeyInput = ""
      await refresh()
      withAnimation(.spring(response: 0.35, dampingFraction: 0.78)) {
        showKeyForm = false
        keySaved = true
      }
      Task {
        try? await Task.sleep(for: .seconds(5))
        withAnimation(.easeOut(duration: 0.25)) { keySaved = false }
      }
    } catch {
      failure = error.localizedDescription
    }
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
