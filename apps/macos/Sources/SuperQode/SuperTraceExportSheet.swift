import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct SuperTraceExportSheet: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss
  @ObservedObject var library: FactoryStudioLibrary
  let run: String
  var initialDestination: SuperTraceDestination = .otlp
  var session = false

  private struct Destination {
    let id: String
    let endpoint: String
    let routing: String

    init(_ value: [String: Any]) {
      id = string(value, "id")
      endpoint = string(value, "endpoint")
      routing = string(value, "routing")
    }
  }
  @State private var destinations: [Destination] = []
  @State private var selected = "otlp"
  @State private var endpoint = ""
  @State private var routing = ""
  @State private var credential = ""
  @State private var publicKey = ""
  @State private var preview: [String: Any] = [:]
  @State private var deliveries: [[String: Any]] = []
  @State private var busy = false
  @State private var error = ""
  @State private var savedName = ""

  private var destination: Destination? { destinations.first { $0.id == selected } }
  private var sourceMethod: String { session ? "supertrace.sessions." : "supertrace." }
  private var missingCredential: Bool {
    (selected == "langsmith" || selected == "logfire" || selected == "langfuse") &&
      (credential.isEmpty || (selected == "langfuse" && publicKey.isEmpty))
  }
  private var credentialLabel: String {
    switch selected {
    case "langsmith": "API key"
    case "langfuse": "Secret key"
    case "logfire": "Write token"
    default: "Bearer token (optional)"
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Text("Export trace").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction).accessibilityIdentifier("superTraceExportDone")
      }
      HStack {
        Text("Export timing, status, token counts and cost. Model, provider, harness and tool names stay in SuperTrace.")
          .font(.callout).foregroundStyle(.secondary)
        Spacer()
        Button("Save JSON…") { Task { await download() } }
          .accessibilityIdentifier("superTraceSaveJSON").disabled(busy)
      }
      if !savedName.isEmpty {
        Label("Saved " + savedName, systemImage: "checkmark.circle").font(.caption).foregroundStyle(.secondary)
      }
      ScrollView {
        VStack(alignment: .leading, spacing: 14) {
          SuperTraceDestinationGrid(
            identifier: "supertrace.export",
            destinations: destinations.compactMap { SuperTraceDestination(rawValue: $0.id) },
            selected: SuperTraceDestination(rawValue: selected), disabled: busy
          ) { destination in
            choose(destinations.first { $0.id == destination.id })
          }
          VStack(alignment: .leading, spacing: 9) {
            TextField("OTLP trace endpoint", text: $endpoint).controlSize(.large).textFieldStyle(.roundedBorder)
              .accessibilityIdentifier("superTraceEndpoint")
            if let label = destination?.routing, !label.isEmpty {
              TextField(label, text: $routing).controlSize(.large).textFieldStyle(.roundedBorder)
            }
            if selected == "langfuse" {
              TextField("Public key", text: $publicKey).controlSize(.large).textFieldStyle(.roundedBorder)
            }
            SecureField(credentialLabel, text: $credential).controlSize(.large).textFieldStyle(.roundedBorder)
            HStack {
              Button("Preview export") { Task { await requestPreview() } }
                .disabled(busy || endpoint.isEmpty)
              if !preview.isEmpty {
                let count = preview["span_count"] as? Int ?? 0
                let size = preview["bytes"] as? Int ?? 0
                Text("\(count) spans · \(size.formatted()) bytes").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                Spacer()
                Button("Queue export") { Task { await queueExport() } }
                  .buttonStyle(.borderedProminent).disabled(busy)
              }
            }
          }
          if busy { ProgressView().controlSize(.small) }
          if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
          Divider()
          deliveryHistory
        }.padding(.trailing, 3)
      }
    }.padding(22).frame(width: 575, height: 560)
    .task {
      await perform {
        let rows = try await library.rpc(app.engine, "supertrace.presets")
        guard !Task.isCancelled else { return }
        destinations = (rows["destinations"] as? [[String: Any]] ?? []).map(Destination.init)
        choose(destinations.first { $0.id == initialDestination.id } ?? destinations.first)
        try? await library.loadSessionTraceAccess(app.engine)
        try await refreshQueue()
      }
    }
    .onChange(of: endpoint) { _, _ in preview = [:] }
    .onChange(of: routing) { _, _ in preview = [:] }
  }

  private var deliveryHistory: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Project delivery queue").font(.headline)
      if deliveries.isEmpty {
        Text("No trace exports queued.").font(.caption).foregroundStyle(.secondary)
      }
      ForEach(Array(deliveries.enumerated()), id: \.offset) { _, row in
        let state = string(row, "state")
        let host = string(row, "endpoint")
        let id = string(row, "id")
        let rowKind = string(row, "destination")
        let sessionPaused = string(row, "source") == "desktop-session" && library.sessionTraceEnabled != true
        HStack {
          SuperTraceDeliverySummary(row: row)
          Spacer()
          if ["pending", "retry", "sending"].contains(state) {
            if sessionPaused {
              Text("Enable session traces to send").font(.caption).foregroundStyle(.secondary)
            } else if rowKind == selected && endpoint == host && routing == string(row, "routing") {
              Button(state == "pending" ? "Send" : "Retry") { Task { await send(id) } }
                .disabled(busy || missingCredential)
            } else {
              Button("Use destination") {
                choose(destinations.first { $0.id == rowKind })
                endpoint = host
                routing = string(row, "routing")
              }.disabled(busy)
            }
            Button("Discard", role: .destructive) { Task { await discard(id) } }
              .disabled(busy)
          }
        }.padding(8).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 7))
      }
    }
  }

  private func choose(_ item: Destination?) {
    guard let item else { return }
    selected = item.id; endpoint = item.endpoint; routing = ""
    credential = ""; publicKey = ""; preview = [:]; error = ""
  }

  private var exportParams: [String: Any] {
    ["run": run, "destination": selected, "endpoint": endpoint, "routing": routing]
  }

  private func requestPreview() async {
    let selection = exportParams
    await perform {
      let result = try await library.rpc(app.engine, sourceMethod + "preview", selection)
      guard string(selection, "destination") == selected, string(selection, "endpoint") == endpoint,
        string(selection, "routing") == routing else { return }
      preview = result
    }
  }

  private func queueExport() async {
    var params = exportParams
    params["digest"] = string(preview, "id")
    await perform {
      _ = try await library.rpc(app.engine, sourceMethod + "enqueue", params)
      preview = [:]
      try await refreshQueue()
    }
  }

  private func send(_ id: String) async {
    let token = credential
    let key = publicKey
    credential = ""; publicKey = ""
    await perform {
      _ = try await library.rpc(app.engine, "supertrace.send",
        ["delivery": id, "credential": token, "public_key": key])
      try await refreshQueue()
    }
  }

  private func discard(_ id: String) async {
    await perform {
      _ = try await library.rpc(app.engine, "supertrace.discard", ["delivery": id])
      try await refreshQueue()
    }
  }

  private func download() async {
    let identity = library.project
    await perform {
      let result = try await library.rpc(app.engine, sourceMethod + "download", ["run": run])
      guard identity == library.project, let payload = result["json"] as? String, !Task.isCancelled else { return }
      let panel = NSSavePanel()
      panel.allowedContentTypes = [.json]
      panel.nameFieldStringValue = "supertrace.json"
      panel.canCreateDirectories = true
      panel.begin { choice in
        guard choice == .OK, let url = panel.url else { return }
        Task { @MainActor in
          guard library.project == identity else { return }
          do {
            try Data(payload.utf8).write(to: url, options: .atomic)
            savedName = url.lastPathComponent
          } catch { self.error = error.localizedDescription }
        }
      }
    }
  }

  private func refreshQueue() async throws {
    let result = try await library.rpc(app.engine, "supertrace.queue")
    deliveries = result["items"] as? [[String: Any]] ?? []
  }

  private func perform(_ operation: () async throws -> Void) async {
    guard !busy else { return }
    busy = true
    error = ""
    defer { busy = false }
    do { try await operation() }
    catch { if !Task.isCancelled { self.error = error.localizedDescription } }
  }
}
