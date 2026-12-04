import SwiftUI

struct FactorySuperTraceView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  var active: Bool

  @State private var runs: [[String: Any]] = []
  @State private var nextOffset: Int?
  @State private var statusFilter = ""
  @State private var query = ""
  @State private var revision = ""
  @State private var hours = 0
  @State private var trace: [String: Any] = [:]
  @State private var events: [[String: Any]] = []
  @State private var stageFilter = ""
  @State private var cursor = 0
  @State private var hasMore = false
  @State private var receipt: [String: Any]?
  @State private var cases: [[String: Any]] = []
  @State private var expected = ""
  @State private var caseKind = ""
  @State private var caseCategory = ""
  @State private var caseEvent = ""
  @State private var withdrawing: [String: Any] = [:]
  @State private var withdrawalReason = ""
  @State private var exporting = false
  @State private var loading = false
  @State private var error = ""
  @State private var loadToken = UUID()

  private var selection: String { library.traceRun }
  private var selectedRun: [String: Any] { trace["run"] as? [String: Any] ?? [:] }
  private var stages: [[String: Any]] { trace["stages"] as? [[String: Any]] ?? [] }
  private var receipts: [[String: Any]] { trace["receipts"] as? [[String: Any]] ?? [] }
  private var canDraft: Bool {
    guard !stageFilter.isEmpty else { return false }
    return events.contains {
      string($0, "task") == stageFilter &&
        ["task.completed", "task.failed", "task.blocked", "task.retry_scheduled"].contains(string($0, "kind"))
    }
  }
  private var canRegress: Bool {
    events.contains {
      string($0, "task") == stageFilter &&
        ["task.failed", "task.blocked", "task.retry_scheduled"].contains(string($0, "kind"))
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("Export destinations").font(.headline)
      SuperTraceDestinationGrid(identifier: "supertrace.overview") { destination in
        library.traceDestination = destination
        library.navigation.select("TraceDestinations")
      }
      Divider()
      HSplitView {
        runList.frame(minWidth: 210, idealWidth: 245, maxWidth: 325)
        runDetail.frame(minWidth: 330, maxWidth: .infinity, maxHeight: .infinity)
      }
    }
    .task(id: [library.project, String(active), statusFilter, query, revision, String(hours)]) {
      guard active else { return }
      do { try await Task.sleep(for: .milliseconds(180)) } catch { return }
      await loadRuns()
    }
    .task(id: library.project + String(active) + selection) {
      guard active else { return }
      await loadTrace()
      while !Task.isCancelled && FactoryStatus(raw: string(selectedRun, "status")).isActive {
        do { try await Task.sleep(for: .seconds(5)) } catch { break }
        if !loading && !hasMore && !Task.isCancelled { await loadTrace(append: true) }
      }
    }
    .onChange(of: library.traceFocus) { _, focus in stageFilter = focus }
    .task(id: "\(library.project)\n\(active)\n\(selection)\n\(library.traceReceipt)") {
      guard active, !selection.isEmpty, !library.traceReceipt.isEmpty else { return }
      let target = library.traceReceipt
      await openReceipt(target)
      if !Task.isCancelled, library.traceReceipt == target { library.traceReceipt = "" }
    }
    .onChange(of: selection) { _, _ in stageFilter = library.traceFocus; receipt = nil; cases = []; withdrawing = [:] }
    .onChange(of: active) { _, shown in if !shown { exporting = false; caseKind = "" } }
    .sheet(isPresented: $exporting) {
      SuperTraceExportSheet(library: library, run: selection, initialDestination: library.traceDestination)
        .environmentObject(app)
    }
    .sheet(isPresented: Binding(get: { receipt != nil }, set: { if !$0 { receipt = nil } })) {
      VStack(alignment: .leading, spacing: 14) {
        HStack {
          Text("Run evidence").font(.title2.bold())
          Spacer()
          Button("Done") { receipt = nil }.keyboardShortcut(.cancelAction)
        }
        if receipt?["historical"] as? Bool == true {
          Text("This receipt refers to an earlier verification result.").font(.caption).foregroundStyle(.secondary)
        }
        ScrollView {
          Text(receipt?["content"] as? String ?? pretty(receipt ?? [:]))
            .font(.system(.body, design: .monospaced))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
      }.padding(22).frame(minWidth: 550, idealWidth: 700, minHeight: 360)
    }
    .sheet(isPresented: Binding(get: { !caseKind.isEmpty }, set: { if !$0 { caseKind = "" } })) {
      caseSheet
    }
    .sheet(isPresented: Binding(get: { !withdrawing.isEmpty }, set: { if !$0 { withdrawing = [:] } })) {
      withdrawalSheet
    }
  }

  private var runList: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Factory runs").font(.headline)
        Spacer()
        Button {
          Task { await loadRuns(); await loadTrace() }
        } label: {
          Image(systemName: "arrow.clockwise")
        }.help("Refresh Factory runs").accessibilityLabel("Refresh Factory runs")
      }
      TextField("Search tasks or WorkOrder IDs", text: $query).textFieldStyle(.roundedBorder)
      Picker("Status", selection: $statusFilter) {
        Text("All statuses").tag("")
        Text("Queued").tag("queued")
        Text("Running").tag("running")
        Text("Waiting for approval").tag("waiting_for_human")
        Text("Checking").tag("checking")
        Text("Reviewing").tag("reviewing")
        Text("Blocked").tag("blocked")
        Text("Failed").tag("failed")
        Text("Merged").tag("merged")
        Text("Cancelled").tag("cancelled")
      }.pickerStyle(.menu)
      Picker("Activity", selection: $hours) {
        Text("All activity").tag(0)
        Text("Last day").tag(24)
        Text("Last week").tag(168)
        Text("Last 30 days").tag(720)
      }.pickerStyle(.menu)
      TextField("Factory revision prefix", text: $revision).textFieldStyle(.roundedBorder)
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 6) {
          ForEach(runs, id: \.traceRowID) { run in
            let id = string(run, "id")
            Button {
              library.traceFocus = ""
              library.traceRun = id
              stageFilter = ""
            } label: {
              VStack(alignment: .leading, spacing: 5) {
                Text(string(run, "goal", id)).lineLimit(2).font(.callout.weight(.medium))
                HStack {
                  let state = FactoryStatus(raw: string(run, "status"))
                  Label(state.label, systemImage: state.symbol).font(.caption2).foregroundStyle(state.color)
                  Spacer(minLength: 4)
                  Text(String(id.suffix(8))).font(.caption2.monospaced()).foregroundStyle(.secondary)
                }
              }.padding(9).frame(maxWidth: .infinity, alignment: .leading)
                .background(selection == id ? Color.accentColor.opacity(0.15) : Color.primary.opacity(0.035), in: RoundedRectangle(cornerRadius: 8))
                .contentShape(Rectangle())
            }.buttonStyle(.plain)
          }
          if runs.isEmpty {
            Text(loading ? "Loading runs…" : "No runs match this status.").font(.callout).foregroundStyle(.secondary)
          }
          if let offset = nextOffset {
            Button("Load older runs") { Task { await loadRuns(offset: offset) } }.padding(.vertical, 4)
          }
        }
      }
    }.padding(.trailing, 10)
  }

  @ViewBuilder private var runDetail: some View {
    if selection.isEmpty {
      VStack(alignment: .leading, spacing: 10) {
        if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
        ContentUnavailableView("Select a Factory run", systemImage: "point.3.connected.trianglepath.dotted",
          description: Text("Review stages, attempts and evidence from the same WorkOrder."))
      }.frame(maxWidth: .infinity, maxHeight: .infinity)
    } else {
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 16) {
          if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
          if selectedRun.isEmpty {
            if loading { ProgressView("Loading trace…") }
          } else {
            runHeader
            stageSection
            if !stageFilter.isEmpty {
              SuperTraceAttemptsView(library: library, run: selection, stage: stageFilter, cursor: cursor) { event in
                startCase("regression", event: event)
              }
                .id(selection + "\n" + stageFilter)
            }
            if !receipts.isEmpty { evidenceSection }
            timelineSection
          }
        }.padding(.leading, 12).padding(.trailing, 6).padding(.bottom, 14)
      }
    }
  }

  private var runHeader: some View {
    VStack(alignment: .leading, spacing: 9) {
      Text(string(selectedRun, "goal", selection)).font(.title2.weight(.semibold)).textSelection(.enabled)
      HStack(spacing: 10) {
        let state = FactoryStatus(raw: string(selectedRun, "status"))
        Label(state.label, systemImage: state.symbol).foregroundStyle(state.color)
        Text(selection).font(.caption.monospaced()).textSelection(.enabled)
      }.font(.callout)
      if let attention = selectedRun["attention"] as? [[String: Any]], !attention.isEmpty {
        let first = attention[0]
        let id = string(first, "task")
        let status = FactoryStatus(raw: string(first, "status")).label
        HStack {
          Button(status + " · " + id) { library.traceFocus = id; stageFilter = id }
            .buttonStyle(.borderless)
          Text(string(first, "reason")).lineLimit(2)
        }.font(.caption).foregroundStyle(.secondary)
      }
      let revisionDigest = string(selectedRun, "revision")
      if !revisionDigest.isEmpty {
        Text("Factory revision " + String(revisionDigest.prefix(19)))
          .font(.caption2.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
      }
      let usage = selectedRun["usage"] as? [String: Any] ?? [:]
      let cost = (usage["cost_usd"] as? NSNumber).map { $0.doubleValue.formatted(.currency(code: "USD")) } ?? "unknown"
      let tokens = (usage["total_tokens"] as? NSNumber).map { $0.intValue.formatted() } ?? "unknown"
      Text("Tokens \(tokens)  ·  Model spend \(cost)").font(.caption).foregroundStyle(.secondary)
      if let rollout = selectedRun["rollout"] as? [String: Any] {
        Text(string(rollout, "cohort").capitalized + " cohort · " + String(string(rollout, "id").suffix(10)))
          .font(.caption2.monospaced()).foregroundStyle(.secondary)
      }
      HStack {
        Button("Open WorkOrder") {
          library.run = selection
          library.navigation.select("Runs")
        }
        Button("Export trace…") { exporting = true }
          .accessibilityIdentifier("superTraceExport")
      }.buttonStyle(.bordered)
    }
  }

  private var stageSection: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Stages").font(.headline)
        Spacer()
        if !stageFilter.isEmpty {
          Button("Show all") { stageFilter = ""; library.traceFocus = "" }
            .buttonStyle(.borderless)
        }
      }
      ForEach(stages, id: \.traceRowID) { stage in
        let id = string(stage, "id")
        let state = FactoryStatus(raw: string(stage, "status"))
        Button {
          stageFilter = stageFilter == id ? "" : id
          library.traceFocus = stageFilter
        } label: {
          HStack {
            Image(systemName: state.symbol).foregroundStyle(state.color)
            VStack(alignment: .leading, spacing: 3) {
              Text(string(stage, "origin", id)).font(.callout.weight(.medium))
              if id != string(stage, "origin") {
                Text(id).font(.caption2.monospaced()).foregroundStyle(.secondary)
              }
            }
            Spacer()
            Text(state.label).font(.caption)
            if let count = stage["attempts"] as? Int, count > 0 {
              Text("Attempts \(count)").font(.caption2)
            }
            let duration = (stage["duration_seconds"] as? NSNumber).map {
              $0.doubleValue.formatted(.number.precision(.fractionLength(0...2))) + " s"
            } ?? "Unknown time"
            Text(duration).font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
          }.padding(8)
            .background(stageFilter == id ? Color.accentColor.opacity(0.13) : Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
            .contentShape(Rectangle())
        }.buttonStyle(.plain)
      }
    }
  }

  private var evidenceSection: some View {
    VStack(alignment: .leading, spacing: 7) {
      Text("Evidence").font(.headline)
      ForEach(receipts, id: \.traceRowID) { item in
        Button {
          Task { await openReceipt(string(item, "id")) }
        } label: {
          HStack {
            Image(systemName: "doc.text.magnifyingglass")
            Text(evidenceTitle(string(item, "kind")))
            let verdict = string(item, "verdict")
            if !verdict.isEmpty { Text(verdict.capitalized).foregroundStyle(.secondary) }
            Spacer()
            Text(String(string(item, "digest").prefix(10))).font(.caption2.monospaced()).foregroundStyle(.secondary)
            Image(systemName: "chevron.right").font(.caption2)
          }
          .padding(.vertical, 4)
          .contentShape(Rectangle())
        }.buttonStyle(.plain)
      }
    }
  }

  private func openReceipt(_ id: String) async {
    let run = selection
    let identity = library.project
    do {
      let result = try await library.rpc(app.engine, "supertrace.receipt", ["run": run, "receipt": id])
      if selection == run, library.project == identity, !Task.isCancelled { receipt = result }
    } catch {
      if selection == run, library.project == identity, !Task.isCancelled {
        self.error = error.localizedDescription
      }
    }
  }

  private var timelineSection: some View {
    VStack(alignment: .leading, spacing: 7) {
      HStack {
        Text(stageFilter.isEmpty ? "Timeline" : "Timeline · " + stageFilter).font(.headline)
        Spacer()
      }
      if canDraft {
        HStack {
          if canRegress {
            Button("Create regression case…") { startCase("regression") }
          }
          Button("Save as benchmark task…") { startCase("benchmark") }
        }.buttonStyle(.bordered)
      }
      let relatedCases = cases.filter {
        stageFilter.isEmpty || string($0["source"] as? [String: Any] ?? [:], "task") == stageFilter
      }
      ForEach(relatedCases, id: \.traceRowID) { draft in
        HStack {
          VStack(alignment: .leading, spacing: 3) {
            Text(string(draft, "expected")).font(.caption).lineLimit(2)
            let count = draft["family_run_count"] as? Int ?? 0
            if count > 1 { Text("Observed in \(count) reviewed runs").font(.caption2).foregroundStyle(.secondary) }
          }
          Spacer()
          if draft["withdrawn"] as? Bool == true {
            Text("Withdrawn").font(.caption).foregroundStyle(.secondary)
              .help(string(draft, "withdrawal_reason"))
          } else if draft["optimizable"] as? Bool == true {
            Button("Set up experiment") { openCase(draft) }
            Button("Withdraw…") { withdrawing = draft; withdrawalReason = "" }.buttonStyle(.borderless)
          } else {
            Text(string(draft, "category").capitalized).font(.caption).foregroundStyle(.secondary)
          }
          if let experiments = draft["experiments"] as? [[String: Any]], !experiments.isEmpty {
            Menu("Experiments") {
              ForEach(experiments, id: \.traceRowID) { experiment in
                let id = string(experiment, "id")
                let compared = experiment["compared"] as? Bool == true
                Button((compared ? "Comparison " : "Experiment ") + String(id.suffix(10))) {
                  Task { await openExperiment(id, compared: compared) }
                }
              }
            }.fixedSize()
          }
        }.padding(6).background(Color.accentColor.opacity(0.08), in: RoundedRectangle(cornerRadius: 6))
      }
      let visible = events.filter { event in
        let kind = string(event, "kind")
        return (stageFilter.isEmpty || string(event, "task") == stageFilter)
          && !["task.heartbeat", "work.heartbeat"].contains(kind)
      }
      if visible.isEmpty {
        Text("No recorded activity for this selection.").font(.caption).foregroundStyle(.secondary)
      }
      ForEach(visible, id: \.traceRowID) { event in
        let details = event["details"] as? [String: Any] ?? [:]
        HStack(alignment: .top, spacing: 10) {
          if let time = event["time"] as? Double {
            Text(Date(timeIntervalSince1970: time), format: .dateTime.month().day().hour().minute().second())
              .font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
          }
          VStack(alignment: .leading, spacing: 3) {
            let kind = string(details, "phase", string(event, "kind"))
            Text(kind.replacingOccurrences(of: "_", with: " ").replacingOccurrences(of: ".", with: " · "))
              .font(.caption.weight(.semibold))
            let note = [
              string(event, "task"),
              (details["attempt"] as? Int).map { "Attempt \($0)" } ?? "",
              string(details, "model", string(details, "tool")),
              string(details, "status"),
              string(details, "reason", string(details, "error"))
            ].filter { !$0.isEmpty }
            if !note.isEmpty {
              Text(note.joined(separator: "  ·  ")).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
            }
          }
          Spacer()
        }.padding(7).background(Color.primary.opacity(0.035), in: RoundedRectangle(cornerRadius: 6))
      }
      if hasMore {
        Button("Load more events") { Task { await loadTrace(append: true) } }.disabled(loading)
      }
    }
  }

  private func startCase(_ kind: String, event: String = "") {
    expected = ""; caseCategory = ""; caseEvent = event; caseKind = kind
  }

  private var caseSheet: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(caseKind == "regression" ? "Create regression case" : "Save as benchmark task").font(.title2.bold())
      Text(stageFilter).font(.caption.monospaced()).foregroundStyle(.secondary)
      if caseKind == "regression" {
        Picker("Failure category", selection: $caseCategory) {
          Text("Choose a category").tag("")
          Text("Application defect").tag("application_defect")
          Text("Model protocol").tag("model_protocol")
          Text("Authentication").tag("authentication")
          Text("Infrastructure").tag("infrastructure")
          Text("Policy").tag("policy")
          Text("Evaluator").tag("evaluator")
        }
      }
      TextField("What should this stage do?", text: $expected, axis: .vertical).lineLimit(3...6)
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      HStack {
        Button("Cancel") { caseKind = "" }.keyboardShortcut(.cancelAction)
        Spacer()
        Button("Save case") { Task { await draftCase() } }
          .buttonStyle(.borderedProminent)
          .disabled(expected.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ||
            (caseKind == "regression" && caseCategory.isEmpty) || loading)
      }
    }.padding(24).frame(minWidth: 430)
  }

  private var withdrawalSheet: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text("Withdraw learning case").font(.title2.bold())
      Text("Future experiments and candidate admissions will pause. The case and its past evidence remain available.")
        .font(.caption).foregroundStyle(.secondary)
      TextField("Reason", text: $withdrawalReason, axis: .vertical).lineLimit(2...4)
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      HStack {
        Button("Cancel") { withdrawing = [:] }.keyboardShortcut(.cancelAction)
        Spacer()
        Button("Withdraw", role: .destructive) { Task { await withdrawCase() } }
          .disabled(loading || withdrawalReason.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      }
    }.padding(24).frame(minWidth: 430)
  }

  private func withdrawCase() async {
    let run = selection
    let project = library.project
    let id = string(withdrawing, "id")
    error = ""
    do {
      _ = try await library.rpc(app.engine, "supertrace.case.withdraw", [
        "run": run, "id": id, "digest": string(withdrawing, "digest"),
        "reason": withdrawalReason, "confirmed": true
      ])
      let refreshed = try await library.rpc(app.engine, "supertrace.case.list", ["run": run])
      guard project == library.project, run == selection else { return }
      cases = refreshed["items"] as? [[String: Any]] ?? []
      if string(library.traceLearningCase, "id") == id { library.traceLearningCase = [:] }
      withdrawing = [:]
    } catch { if project == library.project, run == selection { self.error = error.localizedDescription } }
  }

  private func openCase(_ draft: [String: Any]) {
    library.traceLearningCase = draft
    library.navigation.select("Improve")
  }

  private func openExperiment(_ identity: String, compared: Bool) async {
    let ticket = library.navigation.ticket()
    await library.openImprovement(engine: app.engine, id: identity)
    guard library.navigation.isCurrent(ticket), string(library.improvementPlan, "id") == identity else { return }
    library.navigation.select(compared ? "ImproveEvidence" : "Improve")
  }

  private func loadRuns(offset: Int = 0) async {
    let identity = library.project
    let filter = (statusFilter, query, revision, hours)
    guard !identity.isEmpty else { return }
    do {
      var params: [String: Any] = ["offset": offset, "search": filter.1, "revision": filter.2, "hours": filter.3]
      if !filter.0.isEmpty { params["status"] = filter.0 }
      let reply = try await library.rpc(app.engine, "supertrace.runs", params)
      guard library.project == identity, filter == (statusFilter, query, revision, hours), !Task.isCancelled else { return }
      let items = reply["items"] as? [[String: Any]] ?? []
      runs = offset == 0 ? items : runs + items.filter { item in !runs.contains { $0.traceRowID == item.traceRowID } }
      nextOffset = reply["next_offset"] as? Int
      if selection.isEmpty, let first = runs.first { library.traceRun = first.traceRowID }
    } catch {
      if library.project == identity, !Task.isCancelled { self.error = error.localizedDescription }
    }
  }

  private func loadTrace(append: Bool = false) async {
    let identity = library.project
    let run = selection
    guard !run.isEmpty, !identity.isEmpty else { return }
    let token = UUID()
    loadToken = token
    loading = true
    error = ""
    if !append {
      if string(selectedRun, "id") != run { trace = [:]; events = [] }
      cursor = 0; hasMore = false
      stageFilter = library.traceFocus
    }
    defer { if token == loadToken { loading = false } }
    do {
      let reply = try await library.rpc(app.engine, "supertrace.inspect", ["run": run, "after": cursor])
      guard library.project == identity, selection == run, token == loadToken, !Task.isCancelled else { return }
      trace = reply
      let next = reply["events"] as? [[String: Any]] ?? []
      events = append ? events + next : next
      cursor = reply["cursor"] as? Int ?? 0
      hasMore = reply["has_more"] as? Bool ?? false
      if !append {
        let list = try await library.rpc(app.engine, "supertrace.case.list", ["run": run])
        guard library.project == identity, selection == run, token == loadToken, !Task.isCancelled else { return }
        cases = list["items"] as? [[String: Any]] ?? []
      }
    } catch {
      if library.project == identity, selection == run, token == loadToken, !Task.isCancelled {
        self.error = error.localizedDescription
      }
    }
  }

  private func draftCase() async {
    let run = selection
    let identity = library.project
    let kind = caseKind
    loading = true
    error = ""
    defer { if library.project == identity { loading = false } }
    do {
      let reply = try await library.rpc(app.engine, "supertrace.case.draft",
        ["run": run, "task": stageFilter, "kind": kind, "expected": expected,
         "category": kind == "regression" ? caseCategory : "", "event": caseEvent])
      guard selection == run, library.project == identity, caseKind == kind else { return }
      cases.removeAll { $0.traceRowID == reply.traceRowID }
      cases.insert(reply, at: 0)
      caseKind = ""
    } catch { if selection == run, library.project == identity { self.error = error.localizedDescription } }
  }

  private func evidenceTitle(_ kind: String) -> String {
    switch kind {
    case "factory_quality_record": "SuperGauge decision"
    case "factory_verification": "Verification coverage"
    case "factory_delivery": "Delivery receipt"
    case "factory_monitor_receipt": "Monitor receipt"
    case "integration_candidate": "Integration candidate"
    default: kind.replacingOccurrences(of: "factory_", with: "").replacingOccurrences(of: "_", with: " ").capitalized
    }
  }
}

extension Dictionary where Key == String, Value == Any {
  fileprivate var traceRowID: String { self["id"] as? String ?? "" }
}
