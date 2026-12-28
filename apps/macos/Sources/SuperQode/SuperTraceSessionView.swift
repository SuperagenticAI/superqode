import SwiftUI

enum SuperTraceSource: String, CaseIterable {
  case factory, coding, quorum, checks, imported

  var title: String {
    switch self {
    case .factory: "Factory runs"
    case .coding: "Coding sessions"
    case .quorum: "Quorum"
    case .checks: "Harness checks"
    case .imported: "Imported traces"
    }
  }
}

struct FactoryObserveView: View {
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool

  var body: some View {
    let isFactory = library.traceSource == .factory
    VStack(alignment: .leading, spacing: 12) {
      HStack(spacing: 12) {
        Picker("Trace source", selection: Binding(get: { library.traceSource }, set: library.selectTraceSource)) {
          ForEach(SuperTraceSource.allCases, id: \.self) { source in Text(source.title).tag(source) }
        }
        .labelsHidden()
        .pickerStyle(.segmented)
        .controlSize(.large)
        .accessibilityIdentifier("supertrace.sources")

        Spacer(minLength: 8)

        Button {
          library.navigation.select("TraceDestinations")
        } label: {
          Label("Export destinations", systemImage: "square.and.arrow.up")
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)

        Button {
          library.navigation.select("TraceFindings")
        } label: {
          Label("Findings", systemImage: "waveform.path.ecg")
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)
      }

      // Keep the destination tile grid only on Factory runs; keep Quorum and session traces clean.
      if isFactory {
        SuperTraceDestinationGrid(identifier: "supertrace.overview") { destination in
          library.traceDestination = destination
          library.navigation.select("TraceDestinations")
        }
      }
      Divider()
      ZStack {
        FactorySuperTraceView(library: library, active: active && isFactory)
          .modifier(FactoryPaneVisibility(active: active && isFactory))
        if library.traceSource == .quorum {
          QuorumTraceView(library: library, active: active)
        } else if library.traceSource == .imported {
          SuperTraceImportView(library: library, active: active)
        } else if !isFactory {
          SuperTraceSessionView(library: library, active: active, source: library.traceSource)
            .id(library.traceSource)
        }
      }
    }
  }
}

private struct SuperTraceSessionView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool
  let source: SuperTraceSource

  @State private var rows: [[String: Any]] = []
  @State private var nextOffset: Int?
  @State private var trace: [String: Any] = [:]
  @State private var listError = ""
  @State private var traceError = ""
  @State private var loading = false
  @State private var refresh = UUID()
  @State private var exporting = false
  @State private var accessBusy = false
  @State private var accessError = ""

  private var enabled: Bool { library.sessionTraceEnabled == true }
  private var run: [String: Any] { trace["run"] as? [String: Any] ?? [:] }
  private var activity: [[String: Any]] { trace["activity"] as? [[String: Any]] ?? [] }
  private var usage: [String: Any] { trace["usage"] as? [String: Any] ?? [:] }
  private var traceActive: Bool { trace["active"] as? Bool == true }
  private var truncated: Bool { trace["truncated"] as? Bool == true }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      if !accessError.isEmpty { FactoryNoticeBanner(text: accessError, isFailure: true) }
      if enabled {
        HSplitView {
          sessionList.frame(minWidth: 210, idealWidth: 245, maxWidth: 325)
          sessionDetail.frame(minWidth: 330, maxWidth: .infinity, maxHeight: .infinity)
        }
      } else {
        accessPrompt
      }
    }
    .task(id: [library.project, String(active)]) {
      guard active, !library.project.isEmpty else { return }
      await loadAccess()
    }
    .task(id: [library.project, library.traceThread, String(active), String(enabled), refresh.uuidString]) {
      guard active, enabled, !library.project.isEmpty else { return }
      await loadList()
    }
    .task(id: [library.project, library.traceJob, String(active), String(enabled), refresh.uuidString]) {
      guard active, enabled, !library.traceJob.isEmpty else { return }
      if string(run, "id") != library.traceJob { trace = [:] }
      await inspect()
      while traceActive && traceError.isEmpty && !Task.isCancelled {
        do { try await Task.sleep(for: .seconds(3)) } catch { break }
        await inspect()
      }
    }
    .onChange(of: library.traceJob) { _, _ in exporting = false }
    .onChange(of: active) { _, shown in if !shown { exporting = false } }
    .onChange(of: enabled) { _, allowed in
      if !allowed { exporting = false; trace = [:]; rows = []; nextOffset = nil }
    }
    .sheet(isPresented: $exporting) {
      SuperTraceExportSheet(library: library, run: library.traceJob, initialDestination: library.traceDestination, session: true)
        .environmentObject(app)
    }
  }

  private var accessPrompt: some View {
    VStack(alignment: .leading, spacing: 10) {
      Label("Session traces", systemImage: "waveform.path").font(.headline)
      Text("Show this project’s existing local Agent Activity and harness checks in SuperTrace. You decide when to save or send a trace.")
        .font(.callout).foregroundStyle(.secondary)
      if library.sessionTraceEnabled == nil {
        if accessError.isEmpty { ProgressView("Checking trace access…").controlSize(.small) }
        else { Button("Retry") { Task { await loadAccess() } } }
      } else {
        Button("Enable session traces for this project") { Task { await setAccess(true) } }
          .buttonStyle(.borderedProminent).disabled(accessBusy)
          .accessibilityIdentifier("supertrace.enableSessions")
      }
    }.padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
  }

  private var sessionList: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text(source.title).font(.headline)
        Spacer()
        Button { refresh = UUID() } label: { Image(systemName: "arrow.clockwise") }
          .help("Refresh session traces").accessibilityLabel("Refresh session traces").disabled(loading)
      }
      if !library.traceThread.isEmpty {
        Button("Show all coding sessions") { library.traceThread = "" }
      }
      Button("Turn off session traces") { Task { await setAccess(false) } }
        .buttonStyle(.borderless).disabled(accessBusy).accessibilityIdentifier("supertrace.disableSessions")
      if !listError.isEmpty { FactoryNoticeBanner(text: listError, isFailure: true) }
      if rows.isEmpty && listError.isEmpty && !loading {
        Text(source == .coding ? "Run a coding turn to see its trace." : "Run a check in Harness Studio to see its trace.")
          .font(.caption).foregroundStyle(.secondary)
      }
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 6) {
          ForEach(rows, id: \.projectRowID) { row in
            let selected = library.traceJob == row.projectRowID
            Button { library.traceJob = row.projectRowID } label: {
              HStack(alignment: .top, spacing: 8) {
                if source == .coding { HarnessIconStack(row: row, size: 22, limit: 1) }
                VStack(alignment: .leading, spacing: 4) {
                  Text(string(row, "title", "Untitled run")).lineLimit(2).font(.callout.weight(.medium))
                  Text(displayStatus(string(row, "status"))).font(.caption).foregroundStyle(.secondary)
                }
              }.frame(maxWidth: .infinity, alignment: .leading).padding(8)
                .background(selected ? Color.accentColor.opacity(0.12) : Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
            }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
          }
          if let offset = nextOffset {
            Button("Load more") { Task { await loadList(offset: offset) } }.disabled(loading)
          }
        }
      }
    }.padding(.trailing, 10)
  }

  private var sessionDetail: some View {
    ScrollView {
      LazyVStack(alignment: .leading, spacing: 12) {
        if !traceError.isEmpty { FactoryNoticeBanner(text: traceError, isFailure: true) }
        if run.isEmpty && traceError.isEmpty {
          if library.traceJob.isEmpty {
            ContentUnavailableView("Select a trace", systemImage: "waveform.path")
          } else {
            ProgressView("Loading trace…")
          }
        }
        if !run.isEmpty {
          summary
          if source == .coding, !traceActive, string(run, "id") == library.traceJob,
            ["failed", "regressed"].contains(string(run, "status")) {
            SuperTraceRegressionCases(library: library, active: active, run: string(run, "id"), imported: false)
              .id(string(run, "id"))
          }
          Divider()
          Text("Timeline").font(.headline)
          if truncated {
            Text("This trace reached the activity limit. Open the original session for more.").font(.caption).foregroundStyle(.secondary)
          }
          if (trace["unmatched_finishes"] as? Int ?? 0) > 0 {
            Text("Some events have no recorded start time.").font(.caption).foregroundStyle(.secondary)
          }
          if activity.isEmpty {
            Text(traceActive ? "Waiting for recorded activity…" : "This run has no recorded tool or model activity.")
              .font(.caption).foregroundStyle(.secondary)
          }
          ForEach(activity, id: \.projectRowID) { item in
            activityRow(item)
          }
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding(.leading, 12).padding(.trailing, 6)
    }
  }

  private var summary: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(alignment: .top, spacing: 8) {
        if source == .coding { HarnessIconStack(row: run, size: 28, limit: 1) }
        Text(string(run, "title", "Session trace")).font(.title2.weight(.semibold))
      }
      HStack(spacing: 8) {
        Text(displayStatus(string(run, "status")))
        if !string(run, "protocol").isEmpty {
          let version = (run["protocol_version"] as? Int).map { " v\($0)" } ?? ""
          Text(string(run, "protocol") + version)
        }
        if let duration = duration(run) { Text(duration) }
      }.font(.callout).foregroundStyle(.secondary)
      let route = [string(run, "harness"), string(run, "provider"), string(run, "model")].filter { !$0.isEmpty }
      if !route.isEmpty { Text(route.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary) }
      if !string(run, "revision").isEmpty {
        Text("Revision " + string(run, "revision").prefix(20)).font(.caption.monospaced()).textSelection(.enabled)
      }
      let tokenParts = [("tokens_in", "input"), ("tokens_out", "output")].compactMap { key, label in
        (usage[key] as? Int).map { "\($0.formatted()) \(label)" }
      }
      let tokens = (usage["total_tokens"] as? Int)?.formatted()
        ?? (tokenParts.isEmpty ? "Not reported" : tokenParts.joined(separator: " / "))
      let cost = (usage["cost"] as? NSNumber).map {
        $0.doubleValue.formatted(.currency(code: string(usage, "cost_currency", "USD")))
      } ?? "Not reported"
      Text("Tokens \(tokens)  ·  Cost \(cost)").font(.caption).foregroundStyle(.secondary)
      HStack {
        if source == .coding {
          Button("Open coding turn") { app.selectJob(library.traceJob, targetSection: "Workspace") }
        } else {
          Button("Open check evidence") {
            app.harnessStudio.enter(app.projectID)
            app.harnessStudio.inspectedCheck = library.traceJob
            app.section = "Harness Studio"
          }
        }
        Button("Export trace…") { exporting = true }.disabled(traceActive || truncated)
      }.buttonStyle(.bordered)
    }
  }

  private func activityRow(_ item: [String: Any]) -> some View {
    HStack(alignment: .firstTextBaseline, spacing: 10) {
      if let time = item["time"] as? Double, item["time_unreported"] as? Bool != true {
        Text(Date(timeIntervalSince1970: time), format: .dateTime.hour().minute().second())
          .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
      }
      VStack(alignment: .leading, spacing: 3) {
        Text(string(item, "title")).font(.callout.weight(.medium)).textSelection(.enabled)
        let labels = [string(item, "kind").capitalized, string(item, "agent"), displayStatus(string(item, "status")), duration(item) ?? ""]
        Text(labels.filter { !$0.isEmpty }.joined(separator: " · "))
          .font(.caption).foregroundStyle(.secondary)
      }
      Spacer(minLength: 0)
    }.padding(8).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
  }

  private func duration(_ row: [String: Any]) -> String? {
    guard let start = row["started_at"] as? Double, let end = row["finished_at"] as? Double, end >= start else { return nil }
    return (end - start).formatted(.number.precision(.fractionLength(2))) + " s"
  }

  private func displayStatus(_ value: String) -> String {
    value.replacingOccurrences(of: "_", with: " ").capitalized
  }

  private func loadAccess() async {
    accessError = ""
    do { try await library.loadSessionTraceAccess(app.engine) }
    catch { if !Task.isCancelled { accessError = error.localizedDescription } }
  }

  private func setAccess(_ allowed: Bool) async {
    guard !accessBusy, !library.project.isEmpty else { return }
    accessBusy = true; accessError = ""
    defer { accessBusy = false }
    do { try await library.setSessionTraceAccess(app.engine, enabled: allowed) }
    catch { if !Task.isCancelled { accessError = error.localizedDescription } }
  }

  private func loadList(offset: Int = 0) async {
    let project = library.project
    let thread = library.traceThread
    loading = true; listError = ""
    defer { if !Task.isCancelled, library.project == project, library.traceThread == thread { loading = false } }
    do {
      let reply = try await library.rpc(app.engine, "supertrace.sessions.list",
        ["source": source.rawValue, "thread": thread, "offset": offset])
      guard library.project == project, library.traceThread == thread, library.traceSource == source, !Task.isCancelled else { return }
      let page = reply["items"] as? [[String: Any]] ?? []
      rows = offset == 0 ? page : rows + page.filter { row in !rows.contains { $0.projectRowID == row.projectRowID } }
      nextOffset = reply["next_offset"] as? Int
      if library.traceJob.isEmpty, let first = rows.first { library.traceJob = first.projectRowID }
    } catch {
      if library.project == project, library.traceThread == thread, !Task.isCancelled { listError = error.localizedDescription }
    }
  }

  private func inspect() async {
    let project = library.project, job = library.traceJob
    traceError = ""
    do {
      let reply = try await library.rpc(app.engine, "supertrace.sessions.inspect", ["run": job])
      guard library.project == project, library.traceJob == job, library.traceSource == source, !Task.isCancelled else { return }
      trace = reply
    } catch {
      if library.project == project, library.traceJob == job, !Task.isCancelled { traceError = error.localizedDescription }
    }
  }
}

@MainActor extension Workspace {
  func openSessionTrace(_ job: String, source: SuperTraceSource, thread: String = "") {
    guard connected, !projectID.isEmpty, !job.isEmpty, !openingProject, !restoringNavigation else { return }
    factoryStudio.enter(projectID)
    factoryStudio.traceSource = source
    factoryStudio.traceJob = job
    factoryStudio.traceThread = thread
    showWelcome = false
    section = "SuperTrace"
  }
}

/// Top-level unified SuperTrace hub surfacing Quorum, coding sessions, MCP telemetry, and Factory traces.
@MainActor
struct SuperTraceHubView: View {
  enum Tab: String, CaseIterable, Identifiable {
    case quorum = "Quorum"
    case coding = "Coding Sessions"
    case mcp = "MCP Telemetry"
    case factory = "Factory"
    case checks = "Checks"
    case imported = "Imported"

    var id: String { rawValue }
    var icon: String {
      switch self {
      case .quorum: "person.3.fill"
      case .coding: "terminal"
      case .mcp: "puzzlepiece.extension"
      case .factory: "building.2"
      case .checks: "checkmark.seal"
      case .imported: "tray.and.arrow.down"
      }
    }
  }

  @EnvironmentObject private var app: Workspace
  @State private var tab: Tab = .quorum
  @State private var showDestinations = false

  private var library: FactoryStudioLibrary { app.factoryStudio }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      // Clean unified top bar with SuperQode brand-bordered tabs, zero export-logo wall
      VStack(alignment: .leading, spacing: 14) {
        HStack(alignment: .center, spacing: 14) {
          Image("SuperTraceMark")
            .resizable()
            .scaledToFit()
            .frame(width: 44, height: 44)
            .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.5))

          VStack(alignment: .leading, spacing: 3) {
            Text("SuperTrace")
              .font(.system(size: 26, weight: .bold))
            Text("Inspect every Quorum debate, coding session, MCP call, and verification trace locally.")
              .font(.system(size: 14))
              .foregroundStyle(.secondary)
          }

          Spacer(minLength: 12)

          if !app.projectID.isEmpty {
            Button {
              showDestinations = true
            } label: {
              Label("Export Destinations", systemImage: "square.and.arrow.up")
                .font(.system(size: 13, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
          }
        }

        ScrollView(.horizontal, showsIndicators: false) {
          HStack(spacing: 8) {
            ForEach(Tab.allCases) { item in
              let selected = tab == item
              Button {
                tab = item
                syncSource(for: item)
              } label: {
                HStack(spacing: 7) {
                  Image(systemName: item.icon)
                    .font(.system(size: 13, weight: .semibold))
                  Text(item.rawValue)
                    .font(.system(size: 14, weight: selected ? .bold : .medium))
                }
                .foregroundStyle(selected ? .primary : .secondary)
                .padding(.horizontal, 14).padding(.vertical, 8)
                .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
                .overlay(
                  RoundedRectangle(cornerRadius: 9, style: .continuous)
                    .strokeBorder(
                      selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
                      lineWidth: selected ? 1.25 : 1
                    )
                )
              }
              .buttonStyle(.plain)
            }
          }
        }
      }
      .padding(.horizontal, 24)
      .padding(.top, 20)
      .padding(.bottom, 14)

      Divider()

      Group {
        switch tab {
        case .mcp:
          SuperTraceMCPView()
        case .quorum:
          if app.projectID.isEmpty {
            noProjectPrompt
          } else {
            QuorumTraceView(library: library, active: true)
              .padding(24)
          }
        case .factory:
          if app.projectID.isEmpty {
            noProjectPrompt
          } else {
            FactorySuperTraceView(library: library, active: true)
              .padding(24)
          }
        case .imported:
          if app.projectID.isEmpty {
            noProjectPrompt
          } else {
            SuperTraceImportView(library: library, active: true)
              .padding(24)
          }
        case .coding, .checks:
          if app.projectID.isEmpty {
            noProjectPrompt
          } else {
            SuperTraceSessionView(library: library, active: true, source: tab == .coding ? .coding : .checks)
              .id(tab)
              .padding(24)
          }
        }
      }
      .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
    .sheet(isPresented: $showDestinations) {
      VStack(alignment: .leading, spacing: 14) {
        HStack {
          Text("Export Destinations").font(.title2.bold())
          Spacer()
          Button("Done") { showDestinations = false }.keyboardShortcut(.cancelAction)
        }
        SuperTraceDestinationsView(library: library, active: showDestinations)
          .environmentObject(app)
      }
      .padding(22)
      .frame(width: 780, height: 600)
    }
    .onAppear {
      if !app.projectID.isEmpty {
        library.enter(app.projectID)
        switch library.traceSource {
        case .quorum: tab = .quorum
        case .coding: tab = .coding
        case .factory: tab = .factory
        case .checks: tab = .checks
        case .imported: tab = .imported
        }
      } else {
        tab = .mcp
      }
    }
  }

  private var noProjectPrompt: some View {
    VStack(spacing: 14) {
      Image(systemName: "folder.badge.questionmark")
        .font(.system(size: 34))
        .foregroundStyle(.secondary)
      Text("Open a Git repository to view project traces")
        .font(.title3.weight(.semibold))
      Text("MCP Telemetry is always available in the tab above even without an open repository.")
        .font(.callout)
        .foregroundStyle(.secondary)
      Button {
        app.chooseProject { path in
          app.perform {
            try await app.open(path, landing: .agentSpace)
            app.section = "SuperTrace"
          }
        }
      } label: {
        Label("Open Git Repository", systemImage: "folder.badge.plus")
          .font(.system(size: 15, weight: .semibold))
          .padding(.horizontal, 10).padding(.vertical, 4)
      }
      .buttonStyle(.borderedProminent)
      .controlSize(.large)
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity)
  }

  private func syncSource(for item: Tab) {
    switch item {
    case .quorum: library.selectTraceSource(.quorum)
    case .coding: library.selectTraceSource(.coding)
    case .factory: library.selectTraceSource(.factory)
    case .checks: library.selectTraceSource(.checks)
    case .imported: library.selectTraceSource(.imported)
    case .mcp: break
    }
  }
}
