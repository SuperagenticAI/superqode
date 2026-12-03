import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct SuperTraceExportSheet: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss
  @ObservedObject var library: FactoryStudioLibrary
  let run: String

  private struct Destination: Identifiable {
    let id: String
    let name: String
    let endpoint: String
    let routing: String

    init(_ value: [String: Any]) {
      id = string(value, "id")
      name = string(value, "name")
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
          LazyVGrid(columns: [GridItem(.adaptive(minimum: 142), spacing: 8)], spacing: 8) {
            ForEach(destinations) { item in destinationTile(item) }
          }
          VStack(alignment: .leading, spacing: 9) {
            TextField("OTLP trace endpoint", text: $endpoint).textFieldStyle(.roundedBorder)
              .accessibilityIdentifier("superTraceEndpoint")
            if let label = destination?.routing, !label.isEmpty {
              TextField(label, text: $routing).textFieldStyle(.roundedBorder)
            }
            if selected == "langfuse" {
              TextField("Public key", text: $publicKey).textFieldStyle(.roundedBorder)
            }
            SecureField(credentialLabel, text: $credential).textFieldStyle(.roundedBorder)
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
        choose(destinations.first)
        try await refreshQueue()
      }
    }
    .onChange(of: endpoint) { _, _ in preview = [:] }
    .onChange(of: routing) { _, _ in preview = [:] }
  }

  private func destinationTile(_ item: Destination) -> some View {
    Button { choose(item) } label: {
      HStack(spacing: 6) {
        if item.id == "otlp" {
          Image(systemName: "point.3.connected.trianglepath.dotted").frame(width: 24, height: 24)
          Text(item.name).font(.caption.weight(.medium))
        } else if item.id == "logfire" || item.id == "mlflow" {
          Image("SuperTrace-" + item.id).resizable().scaledToFit()
            .frame(width: item.id == "mlflow" ? 74 : 58, height: 24)
          if item.id == "logfire" { Text(item.name).font(.caption.weight(.medium)) }
        } else {
          Image("SuperTrace-" + item.id).resizable().scaledToFit().frame(width: 24, height: 24)
          Text(item.name).font(.caption.weight(.medium))
        }
        Spacer(minLength: 0)
      }
      .accessibilityElement(children: .ignore)
      .accessibilityLabel(item.name)
      .padding(8).frame(maxWidth: .infinity)
      .background(selected == item.id ? Color.accentColor.opacity(0.15) : Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
      .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(selected == item.id ? Color.accentColor : Color.clear))
      .contentShape(Rectangle())
    }.buttonStyle(.plain).disabled(busy)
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
        let name = destinations.first { $0.id == rowKind }?.name ?? rowKind
        HStack {
          VStack(alignment: .leading, spacing: 3) {
            Text(name + " · " + state.capitalized).font(.callout.weight(.medium))
            Text(host).font(.caption2.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
            if !string(row, "detail").isEmpty {
              Text(string(row, "detail")).font(.caption).foregroundStyle(.secondary)
            }
          }
          Spacer()
          if ["pending", "retry", "sending"].contains(state) {
            if rowKind == selected && endpoint == host && routing == string(row, "routing") {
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
      let result = try await library.rpc(app.engine, "supertrace.preview", selection)
      guard string(selection, "destination") == selected, string(selection, "endpoint") == endpoint,
        string(selection, "routing") == routing else { return }
      preview = result
    }
  }

  private func queueExport() async {
    var params = exportParams
    params["digest"] = string(preview, "id")
    await perform {
      _ = try await library.rpc(app.engine, "supertrace.enqueue", params)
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
      let result = try await library.rpc(app.engine, "supertrace.download", ["run": run])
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
