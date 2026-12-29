import SwiftUI

/// Inline Local AI Models panel inside Quorum's Form your team card (no modal popup).
/// Lets users browse Ollama, LM Studio, MLX, and llama.cpp models on This Mac and
/// pick different local models as Builder and Reviewer with one click.
@MainActor
struct QuorumLocalModelsPanel: View {
  @EnvironmentObject private var app: Workspace

  @Binding var builder: String
  @Binding var selectedReviewers: [String]
  var isLocalTargetActive: () -> Bool = { true }
  var targetGeneration: () -> Int = { 0 }
  let onSeatsChanged: () async -> Void

  @State private var selectedEngine = "ollama"
  @State private var loading = false
  @State private var qualifyingKey = ""
  @State private var engines: [[String: Any]] = []
  @State private var qualifiedReviewers: [[String: Any]] = []
  @State private var qualifiedWriters: [[String: Any]] = []
  @State private var statusNote = ""
  @State private var error = ""

  private var activeEngineRow: [String: Any]? {
    engines.first { string($0, "engine") == selectedEngine } ?? engines.first
  }

  private func qualifiedWriterID(engine: String, model: String) -> String? {
    qualifiedWriters.first {
      string($0, "engine", "ollama") == engine && string($0, "model") == model
    }.map { string($0, "id") }
  }

  private func qualifiedReviewerID(engine: String, model: String) -> String? {
    qualifiedReviewers.first {
      string($0, "engine", "ollama") == engine && string($0, "model") == model
    }.map { string($0, "id") }
  }

  private func canonicalIdentity(engine: String, port: Int, model: String, record: [String: Any]? = nil) -> String {
    if let record {
      let existing = string(record, "canonical_identity")
      if !existing.isEmpty { return existing }
    }
    if engine == "ollama", let record {
      let digest = string(record, "digest")
      if !digest.isEmpty { return "ollama:\(digest.lowercased())" }
    }
    return "loopback:127.0.0.1:\(port):\(model.trimmingCharacters(in: .whitespacesAndNewlines).lowercased())"
  }

  private func reviewerIDsMatching(identity: String) -> Set<String> {
    guard !identity.isEmpty else { return [] }
    return Set(qualifiedReviewers.compactMap { row in
      let rowIdentity = canonicalIdentity(
        engine: string(row, "engine", "ollama"),
        port: row["port"] as? Int ?? 0,
        model: string(row, "model"),
        record: row
      )
      return rowIdentity == identity ? string(row, "id") : nil
    })
  }

  private func builderMatches(identity: String) -> Bool {
    guard !identity.isEmpty,
          let current = qualifiedWriters.first(where: { string($0, "id") == builder }) else { return false }
    let currentIdentity = canonicalIdentity(
      engine: string(current, "engine", "ollama"),
      port: current["port"] as? Int ?? 0,
      model: string(current, "model"),
      record: current
    )
    return currentIdentity == identity
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      // 4 Engine Selector Pills (Ollama, LM Studio, MLX, llama.cpp)
      HStack(spacing: 8) {
        ForEach(Array(engines.enumerated()), id: \.offset) { _, row in
          let eng = string(row, "engine")
          let label = string(row, "label")
          let running = row["running"] as? Bool == true
          let count = (row["models"] as? [String] ?? []).count
          let active = selectedEngine == eng
          Button {
            selectedEngine = eng
            error = ""
          } label: {
            HStack(spacing: 6) {
              Circle()
                .fill(running ? Color.green : Color.secondary.opacity(0.45))
                .frame(width: 7, height: 7)
              Text(label)
                .font(.system(size: 13, weight: active ? .bold : .medium))
                .foregroundStyle(active ? .primary : .secondary)
              if running && count > 0 {
                Text("\(count)")
                  .font(.system(size: 11, weight: .semibold, design: .monospaced))
                  .foregroundStyle(.secondary)
              }
            }
            .padding(.horizontal, 11).padding(.vertical, 6)
            .background(Color.qPanel, in: Capsule())
            .overlay(
              Capsule().strokeBorder(
                active ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
                lineWidth: active ? 1.25 : 1
              )
            )
          }
          .buttonStyle(.plain)
        }
        Spacer(minLength: 4)
        Button {
          app.section = "Local AI"
        } label: {
          Label("Manage Servers", systemImage: "slider.horizontal.below.rectangle")
            .font(.system(size: 12.5, weight: .medium))
        }
        .buttonStyle(.bordered)
        .controlSize(.small)

        Button {
          Task { await refresh() }
        } label: {
          Image(systemName: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .disabled(loading || !qualifyingKey.isEmpty)
        .help("Refresh local AI engines")
      }

      Text("Pick one local model as Builder and a different local (or frontier) model as Reviewer. First click runs a quick accuracy check.")
        .font(.system(size: 12.5))
        .foregroundStyle(.secondary)

      if !statusNote.isEmpty {
        HStack(spacing: 8) {
          Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
          Text(statusNote).font(.system(size: 12.5))
        }
        .padding(.horizontal, 10).padding(.vertical, 7)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.green.opacity(0.45), lineWidth: 1))
      }

      if !error.isEmpty {
        HStack(spacing: 8) {
          Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
          Text(error).font(.system(size: 12.5)).foregroundStyle(.orange).textSelection(.enabled)
        }
        .padding(.horizontal, 10).padding(.vertical, 7)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.orange.opacity(0.5), lineWidth: 1))
      }

      if loading && engines.isEmpty {
        HStack(spacing: 8) {
          ProgressView().controlSize(.small)
          Text("Detecting Ollama, LM Studio, MLX, and llama.cpp on localhost...")
            .font(.system(size: 13))
            .foregroundStyle(.secondary)
        }
        .padding(14)
      } else if let row = activeEngineRow {
        let engine = string(row, "engine")
        let label = string(row, "label")
        let port = row["port"] as? Int ?? 0
        let running = row["running"] as? Bool == true
        let models = row["models"] as? [String] ?? []
        let startHint = string(row, "start_hint")

        if !running || models.isEmpty {
          VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
              Circle().fill(running ? Color.orange : Color.secondary.opacity(0.45)).frame(width: 8, height: 8)
              Text(running ? "\(label) is running on 127.0.0.1:\(port) with no loaded models" : "\(label) is not running on 127.0.0.1:\(port)")
                .font(.system(size: 14, weight: .semibold))
            }
            Text(running
              ? (engine == "lmstudio"
                ? "Load a downloaded model in LM Studio (or enable just-in-time loading), then click Refresh."
                : "Load or pull a model in \(label), then click Refresh.")
              : startHint)
              .font(.system(size: 12.5))
              .foregroundStyle(.secondary)
              .textSelection(.enabled)
            HStack(spacing: 8) {
              Button("Open Local AI") { app.section = "Local AI" }
                .buttonStyle(.borderedProminent)
                .controlSize(.small)
              Button("Refresh") { Task { await refresh() } }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
          }
          .padding(14)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
          .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
        } else {
          VStack(spacing: 9) {
            ForEach(models, id: \.self) { model in
              localModelRow(engine: engine, label: label, port: port, model: model)
            }
          }
        }
      }
    }
    .task {
      await refresh(selectRunning: true)
    }
  }

  private func localModelRow(engine: String, label: String, port: Int, model: String) -> some View {
    let writerID = qualifiedWriterID(engine: engine, model: model)
    let reviewerID = qualifiedReviewerID(engine: engine, model: model)
    let rowIdentity = canonicalIdentity(engine: engine, port: port, model: model)
    let isBuilder = (writerID != nil && builder == writerID) || builderMatches(identity: rowIdentity)
    let isReviewer = reviewerID != nil && selectedReviewers.contains(reviewerID!)
    let testingBuilder = qualifyingKey == "\(engine):\(model):builder"
    let testingReviewer = qualifyingKey == "\(engine):\(model):reviewer"
    let busyAny = !qualifyingKey.isEmpty
    let qualifiedAny = writerID != nil || reviewerID != nil

    return HStack(spacing: 12) {
      HarnessIcon(identity: HarnessIdentity(["id": "ollama"]), size: 34)

      VStack(alignment: .leading, spacing: 3) {
        HStack(spacing: 7) {
          Text(model)
            .font(.system(size: 15, weight: .bold))
            .lineLimit(1)
          if qualifiedAny {
            Circle().fill(Color.green).frame(width: 7, height: 7)
          }
        }
        Text("\(label) · 127.0.0.1:\(port)" + (qualifiedAny ? " · Verified" : " · Click Builder or Reviewer to verify"))
          .font(.system(size: 12))
          .foregroundStyle(.secondary)
          .lineLimit(1)
      }

      Spacer(minLength: 8)

      Button {
        Task { await pickRole(engine: engine, label: label, port: port, model: model, role: "builder") }
      } label: {
        HStack(spacing: 5) {
          if testingBuilder { ProgressView().controlSize(.mini) }
          Text(testingBuilder ? "Testing..." : (isBuilder ? "Builder ✓" : "Builder"))
            .font(.system(size: 13, weight: isBuilder ? .bold : .medium))
            .foregroundStyle(isBuilder ? .primary : .secondary)
        }
        .padding(.horizontal, 12).padding(.vertical, 7)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
        .overlay(
          RoundedRectangle(cornerRadius: 8, style: .continuous)
            .strokeBorder(
              isBuilder ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.16)),
              lineWidth: isBuilder ? 1.3 : 1
            )
        )
      }
      .buttonStyle(.plain)
      .disabled(busyAny)

      Button {
        Task { await pickRole(engine: engine, label: label, port: port, model: model, role: "reviewer") }
      } label: {
        HStack(spacing: 5) {
          if testingReviewer { ProgressView().controlSize(.mini) }
          Text(testingReviewer ? "Testing..." : (isReviewer ? "Reviewer ✓" : "Reviewer"))
            .font(.system(size: 13, weight: isReviewer ? .bold : .medium))
            .foregroundStyle(isReviewer ? .primary : .secondary)
        }
        .padding(.horizontal, 12).padding(.vertical, 7)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
        .overlay(
          RoundedRectangle(cornerRadius: 8, style: .continuous)
            .strokeBorder(
              isReviewer ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.16)),
              lineWidth: isReviewer ? 1.3 : 1
            )
        )
      }
      .buttonStyle(.plain)
      .disabled(busyAny || isBuilder)
      .opacity(isBuilder ? 0.4 : 1)
    }
    .padding(.horizontal, 14).padding(.vertical, 10)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
  }

  private func refresh(selectRunning: Bool = false) async {
    loading = true
    error = ""
    defer { loading = false }
    do {
      let res = try await app.engine.call("quorum.local_engines", [:], timeout: .seconds(15)) as? [String: Any] ?? [:]
      engines = res["engines"] as? [[String: Any]] ?? []
      qualifiedReviewers = res["qualified_reviewers"] as? [[String: Any]] ?? []
      qualifiedWriters = res["qualified_writers"] as? [[String: Any]] ?? []
      if selectRunning {
        if let current = engines.first(where: { string($0, "engine") == selectedEngine }),
           current["running"] as? Bool == true && !(current["models"] as? [String] ?? []).isEmpty {
          return
        }
        if let firstReady = engines.first(where: {
          $0["running"] as? Bool == true && !($0["models"] as? [String] ?? []).isEmpty
        }) {
          selectedEngine = string(firstReady, "engine", "ollama")
        }
      }
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func pickRole(engine: String, label: String, port: Int, model: String, role: String) async {
    guard qualifyingKey.isEmpty else { return }
    let startGen = targetGeneration()
    error = ""
    statusNote = ""

    let targetIdentity = canonicalIdentity(engine: engine, port: port, model: model)

    if role == "builder" {
      if let existingID = qualifiedWriterID(engine: engine, model: model) {
        let matchingReviewers = reviewerIDsMatching(identity: targetIdentity)
        selectedReviewers.removeAll { matchingReviewers.contains($0) }
        builder = existingID
        await onSeatsChanged()
        return
      }
    } else {
      if builderMatches(identity: targetIdentity) {
        error = "This local model endpoint is already selected as Builder. Choose a different model for Reviewer."
        return
      }
      if let existingID = qualifiedReviewerID(engine: engine, model: model) {
        if selectedReviewers.contains(existingID) {
          selectedReviewers.removeAll { $0 == existingID }
        } else {
          let matchingReviewers = reviewerIDsMatching(identity: targetIdentity)
          selectedReviewers.removeAll { matchingReviewers.contains($0) }
          selectedReviewers.append(existingID)
        }
        await onSeatsChanged()
        return
      }
    }

    qualifyingKey = "\(engine):\(model):\(role)"
    defer { qualifyingKey = "" }
    do {
      let record = try await app.engine.call(
        "quorum.qualify_local",
        ["project": app.projectID, "engine": engine, "model": model, "role": role],
        timeout: .seconds(210)
      ) as? [String: Any] ?? [:]
      guard isLocalTargetActive(), targetGeneration() == startGen else { return }
      let seatID = string(record, "id")
      let elapsed = record["elapsed_ms"] as? Int ?? 0
      let recIdentity = canonicalIdentity(engine: engine, port: port, model: model, record: record)
      await refresh()
      guard isLocalTargetActive(), targetGeneration() == startGen else { return }
      if role == "builder" {
        let matchingReviewers = reviewerIDsMatching(identity: recIdentity)
        selectedReviewers.removeAll { matchingReviewers.contains($0) }
        if !seatID.isEmpty { builder = seatID }
      } else if !seatID.isEmpty && !builderMatches(identity: recIdentity) {
        let matchingReviewers = reviewerIDsMatching(identity: recIdentity)
        selectedReviewers.removeAll { matchingReviewers.contains($0) }
        selectedReviewers.append(seatID)
      }
      await onSeatsChanged()
      statusNote = "\(label) · \(model) passed verification in \(String(format: "%.1fs", Double(elapsed) / 1000.0)) and joined as \(role.capitalized)."
    } catch {
      guard isLocalTargetActive(), targetGeneration() == startGen else { return }
      self.error = error.localizedDescription
    }
  }
}
