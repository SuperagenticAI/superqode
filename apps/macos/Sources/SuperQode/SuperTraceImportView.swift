import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct SuperTraceImportView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool

  private struct Preview: Identifiable {
    let id: String
    let name: String
    let file: String
    let traces: Int
    let spans: Int
    let failed: Int
  }

  @State private var preview: Preview?
  @State private var rows: [[String: Any]] = []
  @State private var nextOffset: Int?
  @State private var trace: [String: Any] = [:]
  @State private var revision = UUID()
  @State private var loading = false
  @State private var busy = false
  @State private var confirmingRemoval = false
  @State private var removalID: String?
  @State private var error = ""
  @State private var importError = ""

  private var selected: String {
    get { library.traceImport }
    nonmutating set { library.traceImport = newValue }
  }

  private var run: [String: Any] {
    let details = trace["run"] as? [String: Any] ?? [:]
    return string(details, "id") == selected ? details : [:]
  }
  private var activity: [[String: Any]] { trace["activity"] as? [[String: Any]] ?? [] }

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Button("Import trace from file…", systemImage: "square.and.arrow.down") { chooseFile() }
          .buttonStyle(.borderedProminent).disabled(busy || library.project.isEmpty)
          .accessibilityIdentifier("supertrace.import.choose")
        Spacer()
        if loading || (busy && preview == nil) { ProgressView().controlSize(.small) }
      }
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      if rows.isEmpty && run.isEmpty && !loading {
        ContentUnavailableView("No imported traces", systemImage: "waveform.path", description: Text("Choose an OTLP JSON file from a coding agent or collector."))
      } else {
        HSplitView {
          traceList.frame(minWidth: 210, idealWidth: 240, maxWidth: 320)
          traceDetail.frame(minWidth: 320, maxWidth: .infinity, maxHeight: .infinity)
        }
      }
    }
    .task(id: [library.project, String(active), revision.uuidString]) {
      if active { await loadList() }
    }
    .task(id: [library.project, String(active), selected, revision.uuidString]) {
      if active { await loadTrace() }
    }
    .onChange(of: active) { _, shown in
      if !shown { preview = nil; confirmingRemoval = false }
    }
    .sheet(item: $preview) { value in importSheet(value) }
    .confirmationDialog("Remove imported trace?", isPresented: $confirmingRemoval, titleVisibility: .visible,
      presenting: removalID) { id in
      Button("Remove trace", role: .destructive) {
        let ticket = library.navigation.ticket()
        Task { await removeTrace(id, ticket: ticket) }
      }
    } message: { _ in
      Text("This removes the imported timeline from this project. Regression cases are saved separately.")
    }
  }

  private var traceList: some View {
    ScrollView {
      LazyVStack(alignment: .leading, spacing: 6) {
        ForEach(rows, id: \.projectRowID) { row in
          let id = row.projectRowID
          Button {
            library.traceImport = id
          } label: {
            VStack(alignment: .leading, spacing: 4) {
              if let start = row["started_at"] as? Double {
                Text(Date(timeIntervalSince1970: start), format: .dateTime.month().day().hour().minute().second())
                  .font(.callout.weight(.medium))
              }
              Text(statusLine(row)).font(.caption).foregroundStyle(.secondary)
            }.frame(maxWidth: .infinity, alignment: .leading).padding(8)
              .background(id == selected ? Color.accentColor.opacity(0.12) : Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
          }.buttonStyle(.plain).accessibilityAddTraits(id == selected ? .isSelected : [])
        }
        if let offset = nextOffset {
          Button("Load more") { Task { await loadList(offset: offset) } }.disabled(loading)
        }
      }.padding(.trailing, 8)
    }
  }

  private var traceDetail: some View {
    ScrollView {
      LazyVStack(alignment: .leading, spacing: 10) {
        if run.isEmpty {
          if selected.isEmpty { ContentUnavailableView("Select a trace", systemImage: "waveform.path") }
          else if error.isEmpty { ProgressView("Loading trace…") }
        } else {
          HStack {
            VStack(alignment: .leading, spacing: 4) {
              Text("Imported trace").font(.title2.weight(.semibold))
              Text(statusLine(run)).font(.callout).foregroundStyle(.secondary)
              Text(string(run, "id")).font(.caption2.monospaced()).textSelection(.enabled)
            }
            Spacer()
            Button("Remove…") {
              removalID = string(run, "id")
              confirmingRemoval = true
            }.disabled(busy)
          }
          if string(run, "status") == "failed" {
            SuperTraceRegressionCases(library: library, active: active, run: selected, imported: true)
              .id(selected)
          }
          Divider()
          Text("Timeline").font(.headline)
          ForEach(activity, id: \.projectRowID) { span in
            spanRow(span)
          }
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 10)
    }
  }

  private func spanRow(_ span: [String: Any]) -> some View {
    HStack(alignment: .firstTextBaseline, spacing: 10) {
      if let start = span["started_at"] as? Double {
        Text(Date(timeIntervalSince1970: start), format: .dateTime.hour().minute().second())
          .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
      }
      VStack(alignment: .leading, spacing: 3) {
        Text(string(span, "title")).font(.callout.weight(.medium))
        let time = span["duration_seconds"] as? Double ?? 0
        let tokens = ["input", "output"].compactMap { direction in
          (span["tokens_" + direction] as? Int).map { "\($0.formatted()) \(direction) tokens" }
        }
        Text(([string(span, "status").capitalized, time.formatted(.number.precision(.fractionLength(3))) + " s"] + tokens).joined(separator: " · "))
          .font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
    }.padding(7)
      .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
      .padding(.leading, CGFloat(min(span["depth"] as? Int ?? 0, 6)) * 12)
  }

  private func statusLine(_ row: [String: Any]) -> String {
    let spans = row["span_count"] as? Int ?? 0
    let failed = row["failed_spans"] as? Int ?? 0
    return [string(row, "status").capitalized, "\(spans) spans", failed > 0 ? "\(failed) failed" : ""]
      .filter { !$0.isEmpty }.joined(separator: " · ")
  }

  private func importSheet(_ value: Preview) -> some View {
    VStack(alignment: .leading, spacing: 14) {
      Text("Review trace import").font(.title2.bold())
      Text(value.name).lineLimit(2).textSelection(.enabled)
      Text("\(value.traces) traces · \(value.spans) spans · \(value.failed) failed traces")
        .font(.callout.weight(.semibold))
      Text("SuperQode saves timing, span relationships, statuses, and reported token counts in this project. Prompts, tool content, and free-text attributes are excluded.")
        .font(.callout).foregroundStyle(.secondary)
      if !importError.isEmpty { FactoryNoticeBanner(text: importError, isFailure: true) }
      HStack {
        Button("Cancel") { preview = nil }.keyboardShortcut(.cancelAction).disabled(busy)
        Spacer()
        Button("Import metadata") {
          let ticket = library.navigation.ticket()
          Task { await save(value, ticket: ticket) }
        }
          .buttonStyle(.borderedProminent).disabled(busy)
          .accessibilityIdentifier("supertrace.import.confirm")
      }
    }.padding(24).frame(width: 450).interactiveDismissDisabled(busy)
  }

  private func chooseFile() {
    let ticket = library.navigation.ticket()
    let panel = NSOpenPanel()
    panel.allowedContentTypes = [.json]
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = false
    panel.prompt = "Preview trace"
    guard panel.runModal() == .OK, let url = panel.url else { return }
    Task { await previewFile(url, ticket: ticket) }
  }

  private func previewFile(_ url: URL, ticket: FactoryNavigation.Ticket) async {
    guard isCurrent(ticket) else { return }
    busy = true
    error = ""
    importError = ""
    defer { busy = false }
    do {
      let limit = 512 * 1024
      let info = try url.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey])
      guard info.isRegularFile == true, let size = info.fileSize, (1...limit).contains(size) else {
        throw EngineError(message: "Choose one OTLP JSON file up to 512 KiB.")
      }
      let handle = try FileHandle(forReadingFrom: url)
      defer { try? handle.close() }
      guard let data = try handle.read(upToCount: limit + 1), data.count <= limit else {
        throw EngineError(message: "Choose one OTLP JSON file up to 512 KiB.")
      }
      let file = data.base64EncodedString()
      let result = try await library.rpc(app.engine, "supertrace.imports.preview", ["file": file])
      guard isCurrent(ticket) else { return }
      preview = Preview(id: string(result, "digest"), name: url.lastPathComponent, file: file,
        traces: result["traces"] as? Int ?? 0, spans: result["spans"] as? Int ?? 0,
        failed: result["failed_traces"] as? Int ?? 0)
    } catch {
      if isCurrent(ticket) { self.error = error.localizedDescription }
    }
  }

  private func save(_ value: Preview, ticket: FactoryNavigation.Ticket) async {
    guard isCurrent(ticket) else { return }
    busy = true
    importError = ""
    defer { busy = false }
    do {
      let result = try await library.rpc(app.engine, "supertrace.imports.save",
        ["file": value.file, "digest": value.id, "confirmed": true])
      guard isCurrent(ticket) else { return }
      selected = (result["ids"] as? [String])?.first ?? ""
      preview = nil
      revision = UUID()
    } catch {
      if isCurrent(ticket) { importError = error.localizedDescription }
    }
  }

  private func removeTrace(_ run: String, ticket: FactoryNavigation.Ticket) async {
    guard isCurrent(ticket), !run.isEmpty else { return }
    busy = true
    defer { busy = false }
    do {
      _ = try await library.rpc(app.engine, "supertrace.imports.remove", ["run": run, "confirmed": true])
      guard isCurrent(ticket) else { return }
      rows.removeAll { $0.projectRowID == run }
      if selected == run { trace = [:]; selected = "" }
      revision = UUID()
    } catch {
      if isCurrent(ticket) { self.error = error.localizedDescription }
    }
  }

  private func loadList(offset: Int = 0) async {
    let ticket = library.navigation.ticket()
    loading = true
    error = ""
    defer { if isCurrent(ticket), !Task.isCancelled { loading = false } }
    do {
      let result = try await library.rpc(app.engine, "supertrace.imports.list", ["offset": offset])
      guard isCurrent(ticket), !Task.isCancelled else { return }
      let page = result["items"] as? [[String: Any]] ?? []
      rows = offset == 0 ? page : rows + page.filter { row in !rows.contains { $0.projectRowID == row.projectRowID } }
      nextOffset = result["next_offset"] as? Int
      if selected.isEmpty { selected = rows.first?.projectRowID ?? "" }
    } catch {
      if isCurrent(ticket), !Task.isCancelled { self.error = error.localizedDescription }
    }
  }

  private func loadTrace() async {
    let ticket = library.navigation.ticket()
    let id = selected
    if string(run, "id") != id { trace = [:] }
    guard !id.isEmpty else { return }
    do {
      let result = try await library.rpc(app.engine, "supertrace.imports.inspect", ["run": id])
      guard isCurrent(ticket), selected == id, !Task.isCancelled else { return }
      trace = result
    } catch {
      if isCurrent(ticket), selected == id, !Task.isCancelled { self.error = error.localizedDescription }
    }
  }

  private func isCurrent(_ ticket: FactoryNavigation.Ticket) -> Bool {
    library.navigation.isCurrent(ticket) && library.traceSource == .imported
  }
}
