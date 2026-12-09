import SwiftUI

struct SuperTraceFindingsView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool

  @State private var snapshot: [String: Any] = [:]
  @State private var lessons: [[String: Any]] = []
  @State private var selection: Review?
  @State private var text = ""
  @State private var category = ""
  @State private var busy = false
  @State private var failure = ""
  @State private var editError = ""

  private struct Review: Identifiable {
    enum Action: Equatable { case regression, lesson, withdraw }
    let action: Action
    let item: [String: Any]
    var id: String { string(item, "id") }
    var title: String {
      switch action {
      case .regression: "Create regression case"
      case .lesson: "Approve stage lesson"
      case .withdraw: "Withdraw lesson"
      }
    }
  }

  private var findings: [[String: Any]] { snapshot["items"] as? [[String: Any]] ?? [] }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        HStack {
          VStack(alignment: .leading, spacing: 4) {
            Label("SuperTrace Findings", systemImage: "waveform.path.ecg").font(.title2.bold())
            Text(coverage).font(.caption).foregroundStyle(.secondary)
          }
          Spacer()
          Button {
            Task { await refresh() }
          } label: {
            Label("Refresh", systemImage: "arrow.clockwise")
          }.disabled(busy)
        }
        if !failure.isEmpty { FactoryNoticeBanner(text: failure, isFailure: true) }
        if snapshot.isEmpty && failure.isEmpty {
          ProgressView("Checking Factory runs…").controlSize(.small)
        } else if findings.isEmpty && !snapshot.isEmpty {
          Label("No findings in the sampled runs", systemImage: "checkmark.circle")
            .foregroundStyle(.secondary)
        }
        ForEach(findings, id: \.findingID) { finding in
          findingCard(finding)
        }
        if !lessons.isEmpty {
          Text("Reviewed lessons").font(.headline)
          ForEach(lessons, id: \.findingID) { lesson in
            lessonCard(lesson)
          }
        }
      }.padding(.bottom, 20)
    }
    .task(id: [library.project, String(active)]) {
      guard active, !library.project.isEmpty else { return }
      while !Task.isCancelled {
        if !busy && selection == nil { await refresh() }
        do { try await Task.sleep(for: .seconds(20)) } catch { return }
      }
    }
    .onChange(of: active) { _, shown in if !shown { selection = nil } }
    .sheet(item: $selection) { review in
      reviewSheet(review)
    }
  }

  private var coverage: String {
    guard !snapshot.isEmpty else { return "Factory activity for this project" }
    let scanned = snapshot["runs_scanned"] as? Int ?? 0
    let days = snapshot["window_days"] as? Int ?? 30
    let limit = snapshot["truncated"] as? Bool == true ? " (sample limit reached)" : ""
    let cost = snapshot["cost"] as? [String: Any] ?? [:]
    let amount = (cost["reported_usd"] as? NSNumber).map {
      $0.doubleValue.formatted(.currency(code: "USD"))
    } ?? "Unavailable"
    let complete = cost["complete_runs"] as? Int ?? 0
    let partial = cost["partial_runs"] as? Int ?? 0
    return "\(scanned) runs over \(days) days\(limit) · Reported spend \(amount) · \(complete) complete, \(partial) partial"
  }

  private func findingCard(_ finding: [String: Any]) -> some View {
    let evidence = finding["evidence"] as? [[String: Any]] ?? []
    let source = string(finding, "source")
    let hasLesson = lessons.contains { string($0, "finding") == finding.findingID && $0["withdrawn"] as? Bool != true }
    return VStack(alignment: .leading, spacing: 8) {
      Text(string(finding, "title")).font(.headline)
      Text(string(finding, "detail")).font(.callout).foregroundStyle(.secondary)
      ForEach(Array(evidence.enumerated()), id: \.offset) { _, row in
        HStack {
          Button(string(row, "run")) {
            library.openObservation(row, source: source)
          }.buttonStyle(.link).font(.caption.monospaced())
          Text(string(row, "task")).font(.caption)
          Spacer()
          if let revision = row["revision"] as? String {
            Text(String(revision.prefix(19))).font(.caption2.monospaced()).foregroundStyle(.secondary)
          }
        }
      }
      if finding["can_review"] as? Bool == true {
        HStack {
          Button("Create regression…") { begin(.regression, finding) }
          if source == "factory" && !hasLesson { Button("Review as lesson…") { begin(.lesson, finding) } }
        }.buttonStyle(.bordered)
      }
    }.padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
  }

  private func lessonCard(_ lesson: [String: Any]) -> some View {
    let withdrawn = lesson["withdrawn"] as? Bool == true
    return VStack(alignment: .leading, spacing: 6) {
      HStack {
        Text(string(lesson, "stage") + " · " + string(lesson, "binding")).font(.headline)
        Spacer()
        if withdrawn {
          Text("Withdrawn").font(.caption).foregroundStyle(.secondary)
        } else {
          Button("Withdraw…", role: .destructive) { begin(.withdraw, lesson) }
            .buttonStyle(.bordered)
        }
      }
      Text(string(lesson, "text")).textSelection(.enabled)
      if let source = (lesson["evidence"] as? [[String: Any]])?.first {
        Button("Open source trace") {
          library.openWorkOrderTrace(string(source, "run"), stage: string(source, "task"))
        }.buttonStyle(.link)
      }
    }.padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
  }

  private func begin(_ action: Review.Action, _ item: [String: Any]) {
    text = ""; category = ""; editError = ""
    selection = Review(action: action, item: item)
  }

  private func reviewSheet(_ review: Review) -> some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(review.title).font(.title2.bold())
      switch review.action {
      case .regression:
        Text("Describe the expected behavior before creating an evaluation case.")
        SuperTraceFailureCategoryPicker(selection: $category)
        TextField("Expected behavior", text: $text, axis: .vertical).lineLimit(4...7)
      case .lesson:
        Text("New compatible WorkOrders will include your approved guidance in the stage prompt.")
        TextField("Guidance for the next run", text: $text, axis: .vertical).lineLimit(4...7)
      case .withdraw:
        Text("Future WorkOrders will omit this lesson. Already queued WorkOrders retain their pinned guidance.")
        Text(string(review.item, "text")).foregroundStyle(.secondary)
      }
      if !editError.isEmpty { FactoryNoticeBanner(text: editError, isFailure: true) }
      HStack {
        Button("Cancel") { selection = nil }.keyboardShortcut(.cancelAction).disabled(busy)
        Spacer()
        Button(review.title, role: review.action == .withdraw ? .destructive : nil) {
          Task { await save(review) }
        }
        .buttonStyle(.borderedProminent)
        .disabled(busy || (review.action != .withdraw && text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          || (review.action == .regression && category.isEmpty))
      }
    }.padding(24).frame(minWidth: 460, idealWidth: 530)
  }

  private func refresh() async {
    guard !busy else { return }
    let ticket = library.navigation.ticket()
    do {
      let diagnostics = try await library.rpc(app.engine, "supertrace.findings")
      let reviewed = try await library.rpc(app.engine, "supertrace.lessons.list")
      guard library.navigation.isCurrent(ticket), !Task.isCancelled else { return }
      snapshot = diagnostics
      lessons = reviewed["items"] as? [[String: Any]] ?? []
      failure = ""
    } catch {
      if library.navigation.isCurrent(ticket), !Task.isCancelled { failure = error.localizedDescription }
    }
  }

  private func save(_ review: Review) async {
    let ticket = library.navigation.ticket()
    guard active, !busy else { return }
    busy = true
    editError = ""
    defer { busy = false }
    do {
      if review.action == .withdraw {
        _ = try await library.rpc(app.engine, "supertrace.lessons.withdraw", [
          "id": review.id, "digest": string(review.item, "digest"), "confirmed": true
        ])
      } else if let first = (review.item["evidence"] as? [[String: Any]])?.first {
        if review.action == .lesson {
          _ = try await library.rpc(app.engine, "supertrace.lessons.approve", [
            "finding": review.id, "evidence": first, "text": text, "confirmed": true
          ])
        } else {
          let source = string(review.item, "source")
          let method = switch source {
          case "coding": "supertrace.sessions.case.draft"
          case "imported": "supertrace.imports.case.draft"
          default: "supertrace.case.draft"
          }
          let saved = try await library.rpc(app.engine, method, [
            "run": string(first, "run"), "task": string(first, "task"), "event": string(first, "event"),
            "kind": "regression", "expected": text, "category": category, "confirmed": true
          ])
          guard library.navigation.isCurrent(ticket) else { return }
          selection = nil
          if saved["optimizable"] as? Bool == true {
            library.traceLearningCase = saved
            library.navigation.select("Improve")
          } else {
            library.openObservation(first, source: source)
          }
          return
        }
      }
      guard library.navigation.isCurrent(ticket) else { return }
      selection = nil
      busy = false
      await refresh()
    } catch {
      if library.navigation.isCurrent(ticket) { editError = error.localizedDescription }
    }
  }
}

private extension Dictionary where Key == String, Value == Any {
  var findingID: String { string(self, "id") }
}
