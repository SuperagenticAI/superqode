import SwiftUI

/// Side-by-side live view of a second coding thread (e.g., Codex + Antigravity / Grok / Workbench).
struct ParallelThreadSplitPane: View {
  @EnvironmentObject var app: Workspace
  @Binding var splitJobID: String
  let close: () -> Void

  @State private var detail: [String: Any] = [:]
  @State private var messages: [(id: String, role: String, text: String)] = []
  @State private var loading = false

  private var otherThreads: [[String: Any]] {
    app.jobs.filter {
      string($0, "kind") == "task" && string($0, "id") != app.selectedJob
    }
  }

  private var activeRow: [String: Any]? {
    if !splitJobID.isEmpty, let match = otherThreads.first(where: { string($0, "id") == splitJobID }) {
      return match
    }
    return otherThreads.first
  }

  private var effectiveID: String {
    activeRow.map { string($0, "id") } ?? ""
  }

  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 8) {
        Menu {
          if otherThreads.isEmpty {
            Text("No other threads yet")
          } else {
            ForEach(otherThreads.prefix(15), id: \.projectRowID) { row in
              let id = string(row, "id")
              let title = string(row, "title", "Untitled thread")
              let harness = string(row, "harness")
              let status = string(row, "status")
              Button {
                splitJobID = id
              } label: {
                Text("\(statusGlyph(status)) \(title)\(harness.isEmpty ? "" : " · \(harness)")")
              }
            }
          }
          Divider()
          Button("New parallel thread", systemImage: "plus") {
            let prev = app.selectedJob
            app.runWorkspaceCommand(.newTask)
            if !prev.isEmpty { splitJobID = prev }
          }
        } label: {
          HStack(spacing: 6) {
            if let row = activeRow {
              Text(statusGlyph(string(row, "status")))
              Text(string(row, "title", "Parallel thread"))
                .font(.caption.weight(.semibold))
                .lineLimit(1)
              let harness = string(row, "harness")
              if !harness.isEmpty {
                Text(harness)
                  .font(.caption2)
                  .padding(.horizontal, 5).padding(.vertical, 1)
                  .background(Color.qAccent.opacity(0.16), in: Capsule())
                  .foregroundStyle(Color.qAccent)
              }
            } else {
              Label("Choose parallel thread", systemImage: "rectangle.split.2x1")
                .font(.caption.weight(.semibold))
            }
          }
        }
        .menuStyle(.borderlessButton)
        .fixedSize(horizontal: false, vertical: true)

        Spacer(minLength: 4)

        if !effectiveID.isEmpty {
          Button {
            let previous = app.selectedJob
            app.selectJob(effectiveID)
            if !previous.isEmpty && previous != effectiveID {
              splitJobID = previous
            }
          } label: {
            Image(systemName: "arrow.left.arrow.right")
          }
          .buttonStyle(.borderless)
          .help("Swap this thread into the main composer")
        }

        Button(action: close) {
          Image(systemName: "xmark")
        }
        .buttonStyle(.borderless)
        .help("Close split view")
      }
      .padding(.horizontal, 12)
      .padding(.vertical, 8)
      .background(Color.qPanel)

      Divider()

      if effectiveID.isEmpty {
        VStack(spacing: 10) {
          Image(systemName: "rectangle.split.2x1")
            .font(.title2)
            .foregroundStyle(.secondary)
          Text("Run agents side by side")
            .font(.headline)
          Text("Start a second thread with Codex, Antigravity, Grok, or Workbench and watch both live.")
            .font(.caption)
            .foregroundStyle(.secondary)
            .multilineTextAlignment(.center)
            .frame(maxWidth: 260)
          Button("New parallel thread", systemImage: "plus") {
            let prev = app.selectedJob
            app.runWorkspaceCommand(.newTask)
            if !prev.isEmpty { splitJobID = prev }
          }
          .buttonStyle(.borderedProminent)
          .controlSize(.small)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .padding(20)
      } else {
        ScrollView {
          VStack(alignment: .leading, spacing: 12) {
            if loading && messages.isEmpty {
              ProgressView("Loading thread…").controlSize(.small)
            } else if messages.isEmpty {
              Text("No output yet.")
                .font(.caption)
                .foregroundStyle(.secondary)
            } else {
              ForEach(messages, id: \.id) { msg in
                VStack(alignment: .leading, spacing: 4) {
                  Text(msg.role == "user" ? "Prompt" : "Agent")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(msg.role == "user" ? Color.qAccent : .secondary)
                  Text(msg.text)
                    .font(.system(size: 13))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(10)
                .background(
                  msg.role == "user" ? Color.qAccent.opacity(0.08) : Color.primary.opacity(0.03),
                  in: RoundedRectangle(cornerRadius: 8)
                )
              }
            }
          }
          .padding(12)
        }
      }
    }
    .task(id: effectiveID) {
      await pollThread()
    }
  }

  private func statusGlyph(_ status: String) -> String {
    switch status {
    case "needs_approval": return "✋"
    case "running", "queued": return "⚡️"
    case "completed": return "✅"
    case "failed", "error": return "⚠️"
    default: return "○"
    }
  }

  private func pollThread() async {
    guard !effectiveID.isEmpty else {
      messages = []
      return
    }
    while !Task.isCancelled {
      await loadSnapshot(jobID: effectiveID)
      let status = string(detail, "status")
      let active = ["running", "queued", "needs_approval"].contains(status)
      try? await Task.sleep(for: .seconds(active ? 2 : 6))
    }
  }

  private func loadSnapshot(jobID: String) async {
    loading = true
    defer { loading = false }
    guard let job = try? await app.engine.call("jobs.get", ["id": jobID]) as? [String: Any] else {
      return
    }
    detail = job
    var parsed: [(id: String, role: String, text: String)] = []
    if let req = job["request"] as? [String: Any] {
      let prompt = string(req, "prompt")
      if !prompt.isEmpty {
        parsed.append((id: "prompt-\(jobID)", role: "user", text: prompt))
      }
    }
    if let events = try? await app.engine.call("events.list", ["job": jobID, "after": 0, "limit": 200]) as? [[String: Any]] {
      var answer = ""
      for ev in events {
        let type = string(ev, "type")
        let data = ev["data"] as? [String: Any] ?? [:]
        let payload = data["payload"] as? [String: Any] ?? data
        if type == "answer" || string(data, "event") == "model_delta" {
          answer += string(payload, "text")
        }
      }
      let trimmed = answer.trimmingCharacters(in: .whitespacesAndNewlines)
      if !trimmed.isEmpty {
        parsed.append((id: "answer-\(jobID)", role: "assistant", text: trimmed))
      }
    }
    messages = parsed
  }
}
