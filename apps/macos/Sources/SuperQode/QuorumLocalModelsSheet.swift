import SwiftUI

/// Lets users discover and qualify local Ollama, LM Studio, MLX, and llama.cpp models as Quorum seats.
@MainActor
struct QuorumLocalModelsSheet: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss

  let onUpdated: (String?, String?) -> Void

  @State private var loading = false
  @State private var qualifyingKey = ""
  @State private var engines: [[String: Any]] = []
  @State private var selectedModels: [String: String] = [:]
  @State private var qualifiedReviewer: [String: Any]?
  @State private var qualifiedWriter: [String: Any]?
  @State private var feedback = ""
  @State private var error = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      HStack(alignment: .top, spacing: 14) {
        ZStack {
          RoundedRectangle(cornerRadius: 12, style: .continuous)
            .fill(Color.qPanel)
            .frame(width: 44, height: 44)
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.3))
          Image(systemName: "cpu.fill")
            .font(.system(size: 20, weight: .semibold))
            .foregroundStyle(Brand.gradient)
        }

        VStack(alignment: .leading, spacing: 4) {
          Text("Local AI Models for Quorum")
            .font(.title2.bold())
          Text("Use Ollama, LM Studio, MLX, or llama.cpp running on 127.0.0.1 as a local Reviewer or Builder on This Mac. Each model passes a quick accuracy check before joining.")
            .font(.callout)
            .foregroundStyle(.secondary)
        }

        Spacer(minLength: 10)

        Button {
          dismiss()
          app.section = "Local AI"
        } label: {
          Label("Open Local AI", systemImage: "slider.horizontal.below.rectangle")
        }
        .buttonStyle(.bordered)
        .controlSize(.large)

        Button {
          Task { await refresh() }
        } label: {
          Label(loading ? "Checking..." : "Refresh", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .controlSize(.large)
        .disabled(loading || !qualifyingKey.isEmpty)

        Button("Done") {
          dismiss()
        }
        .keyboardShortcut(.cancelAction)
        .buttonStyle(.borderedProminent)
        .controlSize(.large)
      }

      if qualifiedReviewer != nil || qualifiedWriter != nil {
        activeSeatsStrip
      }

      if !feedback.isEmpty {
        HStack(spacing: 8) {
          Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
          Text(feedback).font(.callout).foregroundStyle(.primary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.green.opacity(0.45), lineWidth: 1))
      }

      if !error.isEmpty {
        HStack(spacing: 8) {
          Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
          Text(error).font(.callout).foregroundStyle(.orange).textSelection(.enabled)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.orange.opacity(0.5), lineWidth: 1))
      }

      ScrollView {
        VStack(spacing: 12) {
          if loading && engines.isEmpty {
            HStack(spacing: 10) {
              ProgressView().controlSize(.small)
              Text("Probing Ollama, LM Studio, MLX, and llama.cpp on localhost...")
                .font(.callout)
                .foregroundStyle(.secondary)
            }
            .padding(24)
          } else {
            ForEach(Array(engines.enumerated()), id: \.offset) { _, row in
              engineCard(row)
            }
          }
        }
      }
    }
    .padding(24)
    .frame(width: 780, height: 640)
    .task {
      await refresh()
    }
  }

  private var activeSeatsStrip: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Qualified local seats ready for Quorum")
        .font(.system(size: 13, weight: .semibold))
        .foregroundStyle(.secondary)
      HStack(spacing: 10) {
        if let rev = qualifiedReviewer {
          activeSeatPill(role: "reviewer", title: "Reviewer", record: rev)
        }
        if let writer = qualifiedWriter {
          activeSeatPill(role: "builder", title: "Builder", record: writer)
        }
        Spacer()
      }
    }
    .padding(12)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.2))
  }

  private func activeSeatPill(role: String, title: String, record: [String: Any]) -> some View {
    let eng = engineDisplayName(string(record, "engine", "ollama"))
    let model = string(record, "model")
    return HStack(spacing: 8) {
      Circle().fill(Color.green).frame(width: 7, height: 7)
      Text("\(title): \(eng) · \(model)")
        .font(.system(size: 13, weight: .semibold))
      Button {
        Task { await clearRole(role) }
      } label: {
        Image(systemName: "xmark.circle.fill")
          .foregroundStyle(.secondary)
      }
      .buttonStyle(.plain)
      .help("Remove this local \(title.lowercased()) seat")
    }
    .padding(.horizontal, 11).padding(.vertical, 6)
    .background(Color.primary.opacity(0.04), in: Capsule())
  }

  private func engineCard(_ row: [String: Any]) -> some View {
    let engine = string(row, "engine")
    let label = string(row, "label", engineDisplayName(engine))
    let port = row["port"] as? Int ?? 0
    let running = row["running"] as? Bool == true
    let models = row["models"] as? [String] ?? []
    let startHint = string(row, "start_hint")
    let selected = selectedModels[engine] ?? models.first ?? ""
    let busyReview = qualifyingKey == "\(engine):reviewer"
    let busyBuild = qualifyingKey == "\(engine):builder"
    let busyAny = !qualifyingKey.isEmpty

    return VStack(alignment: .leading, spacing: 12) {
      HStack(spacing: 10) {
        Circle()
          .fill(running ? Color.green : Color.secondary.opacity(0.45))
          .frame(width: 9, height: 9)
        Text(label)
          .font(.system(size: 16.5, weight: .bold))
        Text("127.0.0.1:\(port)")
          .font(.system(size: 12.5, design: .monospaced))
          .foregroundStyle(.secondary)
        Spacer()
        Text(running ? (models.isEmpty ? "Running · load a model" : "Running · \(models.count) \(models.count == 1 ? "model" : "models")") : "Stopped")
          .font(.system(size: 12.5, weight: .semibold))
          .foregroundStyle(running ? Color.green : Color.secondary)
          .padding(.horizontal, 10).padding(.vertical, 4)
          .background(Color.qPanel, in: Capsule())
          .overlay(Capsule().strokeBorder((running ? Color.green : Color.primary).opacity(0.25), lineWidth: 1))
      }

      if running && !models.isEmpty {
        HStack(spacing: 10) {
          Picker("Model", selection: Binding(
            get: { selectedModels[engine] ?? models.first ?? "" },
            set: { selectedModels[engine] = $0 }
          )) {
            ForEach(models, id: \.self) { m in
              Text(m).tag(m)
            }
          }
          .labelsHidden()
          .controlSize(.large)
          .disabled(busyAny)

          Button {
            Task { await qualify(engine: engine, model: selected, role: "reviewer") }
          } label: {
            HStack(spacing: 6) {
              if busyReview { ProgressView().controlSize(.mini) }
              Text(busyReview ? "Testing..." : "Qualify as Reviewer")
                .font(.system(size: 13, weight: .semibold))
            }
            .padding(.horizontal, 12).padding(.vertical, 7)
            .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.25))
          }
          .buttonStyle(.plain)
          .disabled(busyAny || selected.isEmpty)

          Button {
            Task { await qualify(engine: engine, model: selected, role: "builder") }
          } label: {
            HStack(spacing: 6) {
              if busyBuild { ProgressView().controlSize(.mini) }
              Text(busyBuild ? "Testing..." : "Qualify as Builder")
                .font(.system(size: 13, weight: .medium))
            }
          }
          .buttonStyle(.bordered)
          .controlSize(.large)
          .disabled(busyAny || selected.isEmpty)
        }
      } else {
        Text(running ? "Server is running on port \(port). Load a local model in \(label), then click Refresh." : startHint)
          .font(.system(size: 13))
          .foregroundStyle(.secondary)
          .textSelection(.enabled)
      }
    }
    .padding(16)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.primary.opacity(0.14), lineWidth: 1))
  }

  private func engineDisplayName(_ engine: String) -> String {
    switch engine.lowercased() {
    case "lmstudio": return "LM Studio"
    case "mlx", "mlx-lm": return "MLX"
    case "llama.cpp", "llamacpp": return "llama.cpp"
    default: return "Ollama"
    }
  }

  private func refresh() async {
    loading = true
    error = ""
    defer { loading = false }
    do {
      let res = try await app.engine.call("quorum.local_engines", [:], timeout: .seconds(15)) as? [String: Any] ?? [:]
      let rows = res["engines"] as? [[String: Any]] ?? []
      engines = rows
      qualifiedReviewer = res["qualified_reviewer"] as? [String: Any]
      qualifiedWriter = res["qualified_writer"] as? [String: Any]
      for row in rows {
        let eng = string(row, "engine")
        let models = row["models"] as? [String] ?? []
        if let first = models.first, selectedModels[eng] == nil || !models.contains(selectedModels[eng] ?? "") {
          selectedModels[eng] = first
        }
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func qualify(engine: String, model: String, role: String) async {
    qualifyingKey = "\(engine):\(role)"
    feedback = ""
    error = ""
    defer { qualifyingKey = "" }
    do {
      let record = try await app.engine.call(
        "quorum.qualify_local",
        ["project": app.projectID, "engine": engine, "model": model, "role": role],
        timeout: .seconds(210)
      ) as? [String: Any] ?? [:]
      let seatID = string(record, "id")
      let elapsed = record["elapsed_ms"] as? Int ?? 0
      feedback = "Passed accuracy check in \(String(format: "%.1fs", Double(elapsed) / 1000.0)): \(engineDisplayName(engine)) · \(model) is ready as a \(role.capitalized)."
      await refresh()
      onUpdated(role == "builder" ? seatID : nil, role == "reviewer" ? seatID : nil)
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func clearRole(_ role: String) async {
    error = ""
    feedback = ""
    do {
      _ = try await app.engine.call("quorum.clear_local", ["role": role], timeout: .seconds(15))
      await refresh()
      onUpdated(nil, nil)
    } catch {
      self.error = error.localizedDescription
    }
  }
}
