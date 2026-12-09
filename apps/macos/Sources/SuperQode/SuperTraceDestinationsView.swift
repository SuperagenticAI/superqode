import SwiftUI

enum SuperTraceDestination: String, CaseIterable, Identifiable {
  case otlp, langsmith, langfuse, phoenix, logfire, mlflow

  var id: String { rawValue }
  var title: String {
    switch self {
    case .otlp: "OpenTelemetry"
    case .langsmith: "LangSmith"
    case .langfuse: "Langfuse"
    case .phoenix: "Arize Phoenix"
    case .logfire: "Logfire"
    case .mlflow: "MLflow"
    }
  }
  var credentialRequirement: String {
    switch self {
    case .langsmith: "API key"
    case .langfuse: "Public key and secret key"
    case .logfire: "Write token"
    default: "Optional bearer token"
    }
  }
}

struct SuperTraceDestinationGrid: View {
  let identifier: String
  var destinations = SuperTraceDestination.allCases
  var selected: SuperTraceDestination? = nil
  var disabled = false
  let onSelect: (SuperTraceDestination) -> Void

  var body: some View {
    LazyVGrid(columns: Array(repeating: GridItem(.flexible(minimum: 0), spacing: 8), count: 3), spacing: 8) {
      ForEach(destinations) { destination in
        let isSelected = destination == selected
        nativeButton(identifier + "." + destination.id, action: { onSelect(destination) },
          padded: false, title: destination.title) {
          HStack(spacing: 6) {
            logo(destination)
            Text(destination.title).font(.caption.weight(.semibold))
              .lineLimit(1).minimumScaleFactor(0.8)
          }
          .frame(maxWidth: .infinity, minHeight: 36, alignment: .leading)
          .padding(.horizontal, 8)
          .background(isSelected ? Color.accentColor.opacity(0.15) : Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 7))
          .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(isSelected ? Color.accentColor : .clear, lineWidth: 1))
          .contentShape(Rectangle())
        }
        .accessibilityAddTraits(isSelected ? .isSelected : [])
        .help(destination.title)
        .disabled(disabled)
      }
    }
  }

  @ViewBuilder private func logo(_ destination: SuperTraceDestination) -> some View {
    if destination == .otlp {
      Image(systemName: "point.3.connected.trianglepath.dotted")
        .frame(width: 23, height: 22).accessibilityHidden(true)
    } else {
      Image("SuperTrace-" + destination.id).resizable().scaledToFit()
        .frame(width: destination == .logfire || destination == .mlflow ? 45 : 23, height: 22)
        .accessibilityHidden(true)
    }
  }
}

struct SuperTraceDeliverySummary: View {
  let row: [String: Any]

  var body: some View {
    let destination = string(row, "destination")
    let title = SuperTraceDestination(rawValue: destination)?.title ?? destination
    VStack(alignment: .leading, spacing: 3) {
      Text(title + " · " + string(row, "state").capitalized).font(.callout.weight(.medium))
      Text(string(row, "endpoint")).font(.caption2.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
      if !string(row, "detail").isEmpty {
        Text(string(row, "detail")).font(.caption).foregroundStyle(.secondary)
      }
    }
  }
}

struct SuperTraceDestinationsView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool

  @State private var presets: [[String: Any]] = []
  @State private var deliveries: [[String: Any]] = []
  @State private var refreshing = false
  @State private var refresh = UUID()
  @State private var error = ""
  @State private var exporting = false

  private var destination: SuperTraceDestination { library.traceDestination }
  private var session: Bool { [.coding, .checks].contains(library.traceSource) }
  private var run: String {
    if library.traceSource == .imported { return "" }
    return session ? library.traceJob : library.traceRun
  }
  private var preset: [String: Any] { presets.first { string($0, "id") == destination.id } ?? [:] }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        SuperTraceDestinationGrid(identifier: "supertrace.destinations", selected: destination) {
          library.traceDestination = $0
        }
        destinationDetails
        Divider()
        deliveryHistory
      }.padding(.trailing, 4)
    }
    .task(id: "\(active)\n\(library.project)\n\(refresh)") {
      guard active, !library.project.isEmpty else { return }
      await load()
    }
    .onChange(of: active) { _, shown in if !shown { exporting = false } }
    .sheet(isPresented: $exporting, onDismiss: { refresh = UUID() }) {
      SuperTraceExportSheet(library: library, run: run, initialDestination: destination, session: session)
        .environmentObject(app)
    }
  }

  private var destinationDetails: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text(destination.title).font(.headline)
      LabeledContent("Credentials", value: destination.credentialRequirement)
      if let endpoint = preset["endpoint"] as? String {
        LabeledContent("Default endpoint") {
          Text(endpoint).font(.callout.monospaced()).textSelection(.enabled)
        }
      }
      if let routing = preset["routing"] as? String, !routing.isEmpty {
        LabeledContent("Destination setting", value: routing + (destination == .mlflow ? " (required)" : " (optional)"))
      }
      if session && library.sessionTraceEnabled != true {
        Button("Open session trace settings") { library.navigation.select("SuperTrace") }
      } else if run.isEmpty {
        Button("Choose a run") {
          if library.traceSource == .imported { library.selectTraceSource(.factory) }
          library.navigation.select("SuperTrace")
        }
      } else {
        Button("Export selected run…") { exporting = true }
      }
    }.frame(maxWidth: .infinity, alignment: .leading).padding(14).brandSurface()
  }

  private var deliveryHistory: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Project delivery queue").font(.headline)
        Spacer()
        Button { refresh = UUID() } label: { Image(systemName: "arrow.clockwise") }
          .accessibilityLabel("Refresh trace deliveries").help("Refresh trace deliveries").disabled(refreshing)
      }
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      if refreshing { ProgressView().controlSize(.small) }
      if deliveries.isEmpty && !refreshing && error.isEmpty {
        Text("No trace exports queued.").font(.caption).foregroundStyle(.secondary)
      }
      ForEach(deliveries, id: \.projectRowID) { row in
        SuperTraceDeliverySummary(row: row)
          .frame(maxWidth: .infinity, alignment: .leading).padding(8)
          .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
      }
    }
  }

  private func load() async {
    let identity = library.project
    refreshing = true; error = ""
    defer { if library.project == identity, !Task.isCancelled { refreshing = false } }
    do {
      if session { try? await library.loadSessionTraceAccess(app.engine) }
      let catalog = try await library.rpc(app.engine, "supertrace.presets")
      guard library.project == identity, !Task.isCancelled else { return }
      presets = catalog["destinations"] as? [[String: Any]] ?? []
      let queue = try await library.rpc(app.engine, "supertrace.queue")
      guard library.project == identity, !Task.isCancelled else { return }
      deliveries = queue["items"] as? [[String: Any]] ?? []
    } catch {
      if library.project == identity, !Task.isCancelled { self.error = error.localizedDescription }
    }
  }
}
