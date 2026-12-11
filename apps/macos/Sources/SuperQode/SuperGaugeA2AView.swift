import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct SuperGaugeA2AView: View {
  @EnvironmentObject var app: Workspace
  @StateObject private var library: SuperGaugeA2ALibrary
  @State private var pendingOperation: String?
  @State private var fileError = ""

  @MainActor init(library: SuperGaugeA2ALibrary? = nil) {
    _library = StateObject(wrappedValue: library ?? SuperGaugeA2ALibrary())
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack(alignment: .top, spacing: 12) {
        Image(systemName: "checkmark.seal").font(.title2).foregroundStyle(Color.qAccent)
        VStack(alignment: .leading, spacing: 5) {
          Text("SuperGauge A2A Extension").font(.title3.weight(.semibold))
          Text("Audit a quality record and exchange its evidence with another agent.")
            .font(.callout).foregroundStyle(.secondary)
        }
        Spacer()
        if library.busy { ProgressView().controlSize(.small) }
        Link("Guide", destination: URL(string: "https://docs.superqode.dev/advanced/supergauge-a2a/")!)
      }
      endpointSection
      Divider()
      documentsSection.disabled(library.busy)
      DisclosureGroup("Expected candidate and configuration") {
        VStack(alignment: .leading, spacing: 8) {
          Text("These defaults come from the imported record. Enter independently known digests to check the change you expect.")
            .font(.caption).foregroundStyle(.secondary)
          TextField("Expected candidate digest (sha256:…)", text: $library.candidateDigest)
            .accessibilityIdentifier("supergauge.a2a.candidate")
          TextField("Expected configuration digest (sha256:…)", text: $library.configDigest)
        }.textFieldStyle(.roundedBorder).disabled(library.busy).padding(.top, 8)
      }
      HStack(spacing: 10) {
        Button("Audit Record") { submit("audit-record") }
          .buttonStyle(.borderedProminent).disabled(!library.canAudit)
          .accessibilityIdentifier("supergauge.a2a.audit")
        Button("Exchange Record") { submit("exchange-record") }
          .buttonStyle(.bordered).disabled(!library.canExchange)
          .accessibilityIdentifier("supergauge.a2a.exchange")
        if !library.supported { Text("Discover a compatible agent to enable audit and exchange.").font(.caption).foregroundStyle(.secondary) }
      }
      if !library.error.isEmpty { Text(library.error).font(.callout).foregroundStyle(.red).textSelection(.enabled) }
      if !fileError.isEmpty { Text(fileError).font(.callout).foregroundStyle(.red).textSelection(.enabled) }
      if !library.result.isEmpty { resultSection }
      Text("Auditing checks submitted data. It does not run tests, replay evidence, authenticate signatures, or authorize a release.")
        .font(.caption).foregroundStyle(.secondary)
    }
    .padding(18).outlinedSurface(radius: 12)
    .accessibilityIdentifier("supergauge.a2a.panel")
    .confirmationDialog("Send quality record to this agent?", isPresented: Binding(
      get: { pendingOperation != nil }, set: { if !$0 { pendingOperation = nil } }
    ), titleVisibility: .visible) {
      Button("Send to Agent") {
        guard let operation = pendingOperation else { return }
        pendingOperation = nil
        Task { await library.submit(operation, engine: app.engine, allowRemote: true) }
      }
      Button("Cancel", role: .cancel) { pendingOperation = nil }
    } message: {
      Text("Send \(library.recordName)\(library.manifestText.isEmpty ? "" : " and its manifest") to \(library.endpoint)? Review imported evidence before sharing it.")
    }
  }

  private var endpointSection: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Receiving agent").font(.callout.weight(.medium))
      HStack {
        TextField("A2A endpoint URL", text: $library.endpoint).textFieldStyle(.roundedBorder)
          .accessibilityIdentifier("supergauge.a2a.endpoint")
        Button("Discover") { Task { await library.discover(app.engine) } }
          .disabled(library.busy).accessibilityIdentifier("supergauge.a2a.discover")
      }
      HStack(spacing: 12) {
        Button("Public agent") { library.endpoint = "https://a2a.superqode.dev" }
        Button("Local agent") { library.endpoint = "http://127.0.0.1:8787" }
        if !library.discovery.isEmpty {
          Label(library.supported ? "Extension available" : "Extension unavailable", systemImage: library.supported ? "checkmark.circle" : "exclamationmark.circle")
            .foregroundStyle(library.supported ? Color.green : Color.orange)
          Text(library.discovery["binding"] as? String ?? "").foregroundStyle(.secondary)
        }
      }.font(.caption).buttonStyle(.borderless)
    }.disabled(library.busy)
  }

  private var documentsSection: some View {
    VStack(alignment: .leading, spacing: 10) {
      ViewThatFits(in: .horizontal) {
        HStack { importButtons }
        VStack(alignment: .leading) { importButtons }
      }
      Text(library.recordName + " · " + library.manifestName).font(.caption).foregroundStyle(.secondary)
      if !library.recordID.isEmpty { Text(library.recordID).font(.system(.caption, design: .monospaced)).textSelection(.enabled) }
      if library.isExample {
        Label("Synthetic example · no application checks were run", systemImage: "info.circle")
          .font(.caption).foregroundStyle(.orange)
      }
      if !library.recordText.isEmpty {
        DisclosureGroup("Inspect submitted documents") {
          CodeBlock(text: library.recordText).frame(height: 180)
          if !library.manifestText.isEmpty { CodeBlock(text: library.manifestText).frame(height: 110) }
        }.font(.callout)
      }
    }
  }

  @ViewBuilder private var importButtons: some View {
    Button("Choose Record…") { chooseFile(manifest: false) }
    Button("Choose Manifest…") { chooseFile(manifest: true) }.disabled(library.recordText.isEmpty)
    if !library.manifestText.isEmpty {
      Button("Remove Manifest") { Task { await library.clearManifest(app.engine) } }
    }
    Button("Load Example") { Task { await library.loadExample(app.engine) } }
      .accessibilityIdentifier("supergauge.a2a.example")
  }

  private var resultSection: some View {
    VStack(alignment: .leading, spacing: 12) {
      Divider()
      Text(library.findings.isEmpty ? "Audit completed" : "Findings need review").font(.headline)
      Text("Received from \(library.response["endpoint"] as? String ?? "")").font(.caption).foregroundStyle(.secondary)
      ForEach([("schema", "Record schema"), ("profile", "Profile coverage"), ("manifestDigest", "Manifest digest"), ("signature", "Signature authentication"), ("evidenceReplay", "Evidence replay")], id: \.0) { key, title in
        HStack {
          Text(title).font(.callout)
          Spacer()
          Text(library.checks[key] ?? "unknown").font(.system(.callout, design: .monospaced))
            .foregroundStyle(library.checks[key] == "pass" ? Color.green : library.checks[key] == "fail" ? Color.red : Color.secondary)
        }
      }
      if library.response["recordPreserved"] as? Bool == true {
        Label("Submitted record and manifest preserved", systemImage: "checkmark.circle").foregroundStyle(.green).font(.callout)
      }
      ForEach(Array(library.findings.enumerated()), id: \.offset) { _, finding in
        Text(finding).font(.callout).foregroundStyle(.orange).textSelection(.enabled)
      }
      Label("Release authorization: Not granted", systemImage: "lock.shield").font(.callout.weight(.medium))
      ViewThatFits(in: .horizontal) {
        HStack { exportButtons }
        VStack(alignment: .leading) { exportButtons }
      }
      DisclosureGroup("Inspect result JSON") { CodeBlock(text: library.resultJSON).frame(height: 220) }
    }.accessibilityIdentifier("supergauge.a2a.result")
  }

  @ViewBuilder private var exportButtons: some View {
    Button("Save Audit Result…") { save(library.resultJSON, name: "supergauge-audit.json") }
    if !library.exchangedRecord.isEmpty {
      Button("Save Exchanged Record…") { save(library.exchangedRecord, name: "supergauge-record.json") }
    }
    if let manifest = library.result["manifestJson"] as? String {
      Button("Save Exchanged Manifest…") { save(manifest, name: "supergauge-manifest.json") }
    }
  }

  private func submit(_ operation: String) {
    if library.requiresRemoteConsent { pendingOperation = operation }
    else { Task { await library.submit(operation, engine: app.engine) } }
  }

  private func chooseFile(manifest: Bool) {
    guard !library.busy else { return }
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false; panel.allowsMultipleSelection = false
    panel.title = manifest ? "Choose an evidence manifest" : "Choose a quality record"
    panel.allowedContentTypes = [.json, .yaml, .plainText]
    if panel.runModal() == .OK, let url = panel.url {
      fileError = ""
      Task { await library.importFile(url, manifest: manifest, engine: app.engine) }
    }
  }

  private func save(_ text: String, name: String) {
    let panel = NSSavePanel(); panel.nameFieldStringValue = name; panel.allowedContentTypes = [.json]
    if panel.runModal() == .OK, let url = panel.url {
      do { try text.write(to: url, atomically: true, encoding: .utf8); fileError = "" }
      catch { fileError = error.localizedDescription }
    }
  }
}
