import SwiftUI

struct SuperTraceAttemptsView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  var run: String
  var stage: String
  var cursor: Int
  var onCase: (String) -> Void

  @State private var attempts: [[String: Any]] = []
  @State private var expanded: Set<String> = []
  @State private var truncated = false
  @State private var error = ""
  @State private var loaded = false

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text("Attempts").font(.headline)
      if !loaded { ProgressView("Loading attempts…").controlSize(.small) }
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      if loaded && error.isEmpty && attempts.isEmpty {
        Text("No worker claimed this stage.").font(.caption).foregroundStyle(.secondary)
      }
      ForEach(attempts, id: \.superTraceID) { attempt in
        let id = string(attempt, "id")
        DisclosureGroup(isExpanded: expansion(for: id)) {
          attemptBody(attempt)
        } label: {
          attemptHeader(attempt)
        }
        .padding(9)
        .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
      }
      if truncated {
        Text("Showing the latest attempts. Earlier events are available in the timeline.")
          .font(.caption).foregroundStyle(.secondary)
      }
    }
    .task(id: "\(run)\n\(stage)\n\(cursor)") { await refresh() }
    .accessibilityIdentifier("superTraceAttempts")
  }

  private func expansion(for id: String) -> Binding<Bool> {
    Binding(get: { expanded.contains(id) }, set: { shown in
      if shown { expanded.insert(id) } else { expanded.remove(id) }
    })
  }

  private func attemptHeader(_ attempt: [String: Any]) -> some View {
    let count = attempt["attempt"] as? Int ?? 0
    let status = string(attempt, "status")
    return HStack(spacing: 8) {
      Text("Attempt \(count)").font(.callout.weight(.medium))
      Text(status.replacingOccurrences(of: "task.", with: "")
        .replacingOccurrences(of: "work.", with: "")
        .replacingOccurrences(of: "_", with: " ").capitalized)
        .font(.caption).foregroundStyle(attempt["ok"] as? Bool == false ? Color.orange : Color.secondary)
      Spacer()
      Text(duration(attempt["duration"])).font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
    }
  }

  private func attemptBody(_ attempt: [String: Any]) -> some View {
    let rows = attempt["activities"] as? [[String: Any]] ?? []
    let width = max(0.001, number(attempt["duration"]) ?? 0, rows.compactMap { row -> Double? in
      guard let start = number(row["start_offset"]), let span = number(row["duration"]) else { return nil }
      return start + span
    }.max() ?? 0)
    return VStack(alignment: .leading, spacing: 6) {
      if let reused = attempt["reused_from"] as? Int {
        Text("Reused evidence from attempt \(reused)").font(.caption).foregroundStyle(.secondary)
      }
      if !string(attempt, "worker").isEmpty {
        Text(string(attempt, "worker")).font(.caption2.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
      }
      if rows.isEmpty {
        Text("This attempt recorded no harness activity.").font(.caption).foregroundStyle(.secondary)
      }
      ForEach(rows, id: \.superTraceID) { row in activityRow(row, total: width) }
      if ["task.failed", "task.blocked", "task.retry_scheduled"].contains(string(attempt, "status")) {
        Button("Create regression from this attempt…") { onCase(string(attempt, "end_event")) }
          .buttonStyle(.borderless)
      }
      let unmatched = attempt["unmatched_ends"] as? Int ?? 0
      let earlier = attempt["earlier_activities"] as? Int ?? 0
      if unmatched > 0 {
        Text("\(unmatched) events arrived without a matching start.").font(.caption).foregroundStyle(.secondary)
      }
      if earlier > 0 {
        Text("\(earlier) earlier activities are available in the timeline.").font(.caption).foregroundStyle(.secondary)
      }
    }.padding(.top, 6)
  }

  private func activityRow(_ row: [String: Any], total: Double) -> some View {
    let kind = string(row, "kind")
    let status = string(row, "status")
    let tint: Color = status == "failed" ? .orange : (kind == "model" ? .purple : kind == "tool" ? .teal : .blue)
    let label = string(row, "name")
    let time = status == "open" ? "Open" : duration(row["duration"])
    return HStack(spacing: 8) {
      HStack(spacing: 5) {
        Image(systemName: kind == "model" ? "brain" : kind == "tool" ? "wrench" : "cpu")
          .foregroundStyle(tint).accessibilityHidden(true)
        Text(label.isEmpty ? kind.capitalized : label).lineLimit(1).help(label)
      }.font(.caption).frame(minWidth: 96, idealWidth: 132, maxWidth: 152, alignment: .leading)
      GeometryReader { box in
        if let start = number(row["start_offset"]), let span = number(row["duration"]) {
          let offset = box.size.width * CGFloat(min(start / total, 1))
          let barWidth = max(0, min(box.size.width - offset, max(2, box.size.width * CGFloat(span / total))))
          Capsule().fill(tint.opacity(0.74)).frame(width: barWidth, height: 6).offset(x: offset, y: 4)
        }
      }.frame(height: 14).accessibilityHidden(true)
      Text(time).font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
        .frame(width: 76, alignment: .trailing)
    }
    .accessibilityElement(children: .combine)
    .accessibilityHint(kind.capitalized + " · " + status.capitalized)
  }

  private func number(_ value: Any?) -> Double? {
    (value as? NSNumber)?.doubleValue
  }

  private func duration(_ value: Any?) -> String {
    number(value).map { $0.formatted(.number.precision(.fractionLength(0...3))) + " s" }
      ?? "Unknown"
  }

  private func refresh() async {
    let project = library.project
    do {
      let response = try await library.rpc(app.engine, "supertrace.stage", ["run": run, "task": stage])
      guard project == library.project, run == library.traceRun, !Task.isCancelled else { return }
      attempts = response["attempts"] as? [[String: Any]] ?? []
      if !loaded, let last = attempts.last { expanded = [string(last, "id")] }
      truncated = response["truncated"] as? Bool == true
      error = ""
      loaded = true
    } catch {
      if project == library.project, !Task.isCancelled {
        self.error = error.localizedDescription
        loaded = true
      }
    }
  }
}

private extension Dictionary where Key == String, Value == Any {
  var superTraceID: String { self["id"] as? String ?? "" }
}
