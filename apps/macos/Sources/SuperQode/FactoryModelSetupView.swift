import SwiftUI

struct FactoryModelSetupView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var studio: FactoryStudioLibrary
  @ObservedObject var models: FactoryModelSetupLibrary
  var idle: Bool
  var executionOnly = false
  @State private var pendingDialog = ""
  @State private var cloudReviewProject = ""
  @State private var cloudReviewVersion = 0
  @State private var executionBinding = ""
  @State private var executionReference = ""
  @State private var executionProject = ""
  @State private var executionVersion = 0
  @State private var testingDoubleword = false
  @State private var testedDoublewordRoute = ""
  @State private var doublewordTest: [String: Any] = [:]

  private var connected: Bool { !app.provider.isEmpty && app.provider != "acp" && !app.model.isEmpty }
  private var privacyBlocked: Bool {
    ([models.drafting] + models.execution).contains { string($0, "state") == "privacy-blocked" }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Label("Factory models", systemImage: "cpu").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        Spacer()
        Menu {
          Button("Cloud API key…") { app.openConnections("source:key", returningTo: "Factory Studio") }
          Button("Local model…") { app.openConnections("source:local", returningTo: "Factory Studio") }
        } label: {
          Label("Add connection…", systemImage: "plus").font(.system(size: 15, weight: .medium))
            .padding(.horizontal, 4).padding(.vertical, 3)
        }
        .controlSize(.large).fixedSize().disabled(!idle)
      }
      if !executionOnly {
        VStack(alignment: .leading, spacing: 6) {
          Text("Drafting model").font(.system(size: 16, weight: .semibold))
          Text(models.draftingReference.isEmpty ? "Local repository inspection" : models.draftingReference)
            .font(.callout).textSelection(.enabled)
          ViewThatFits(in: .horizontal) {
            HStack { draftingButtons }
            VStack(alignment: .leading) { draftingButtons }
          }
          if models.drafting["eligible"] as? Bool == false { status(models.drafting) }
        }
      }
      ForEach(Array(models.execution.enumerated()), id: \.offset) { _, row in
        executionCard(row)
      }
      if !string(models.report, "execution_error").isEmpty {
        Text(string(models.report, "execution_error")).font(.body).foregroundStyle(.orange)
      } else if models.execution.isEmpty && !models.checking {
        Text("No execution models yet. Draft a Factory or choose a template.")
          .font(.body).foregroundStyle(.secondary)
      }
      if !executionOnly {
        Button("Edit execution models") { studio.navigation.select("Configuration") }
          .disabled(!idle)
      }
      Button(models.checking ? "Refreshing…" : "Refresh connections") {
        Task { await models.inspect(engine: app.engine, yaml: studio.text, checkConnections: true) }
      }
      .buttonStyle(.link)
      .disabled(!idle || models.checking)
      .accessibilityIdentifier("factory.models.check")
      if privacyBlocked {
        Button("Review cloud permission…") {
          cloudReviewProject = studio.project; cloudReviewVersion = studio.version
          pendingDialog = "cloud"
        }
          .disabled(!idle || studio.text.isEmpty)
          .accessibilityIdentifier("factory.models.cloudPermission")
      }
      if !models.failure.isEmpty { Text(models.failure).font(.body).foregroundStyle(.orange) }
    }
    .padding(18).brandSurface().font(.system(size: 14)).controlSize(.large)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier(executionOnly ? "factory.models.execution" : "factory.models.setup")
    .task(id: studio.project + "\n" + models.draftingReference) {
      guard models.project == studio.project, models.report.isEmpty else { return }
      await models.inspect(engine: app.engine, yaml: studio.text)
    }
    .onChange(of: studio.project) { _, _ in pendingDialog = ""; executionBinding = ""; doublewordTest = [:] }
    .onChange(of: studio.text) { _, _ in pendingDialog = ""; executionBinding = ""; doublewordTest = [:] }
    .onChange(of: app.credentialGeneration) { _, _ in doublewordTest = [:] }
    .factoryConfirmation(
      isPresented: Binding(get: { !pendingDialog.isEmpty }, set: { if !$0 { pendingDialog = "" } }),
      title: pendingDialog == "cloud" ? "Allow cloud models in this Factory draft?" : "Change this draft's execution model?",
      message: pendingDialog == "cloud"
        ? "This permits cloud models for drafting and execution under the best route. Future confirmed model calls may send your description, draft and task context to the selected provider. Review the definition before saving; existing runs keep their pinned policy."
        : "Set binding \(executionBinding) to \(executionReference) in the editor. Other bindings, the drafting model and cloud permissions stay as configured. Review and save before running. Confirmed cloud trials may transmit task context and incur provider charges.",
      kind: pendingDialog == "cloud" ? .caution : .draft,
      badges: pendingDialog == "cloud"
        ? [FactoryConfirmBadge(label: "Route: best", symbol: "cloud", color: Brand.orange)]
        : [FactoryConfirmBadge(label: executionBinding.isEmpty ? "Binding" : executionBinding, symbol: "cpu", color: Brand.purple)],
      confirmTitle: pendingDialog == "cloud" ? "Set draft route to best" : "Use " + executionReference,
      onCancel: { pendingDialog = ""; executionBinding = "" },
      onConfirm: {
        let mode = pendingDialog
        pendingDialog = ""
        if mode == "cloud" {
          let identity = cloudReviewProject; let source = cloudReviewVersion
          Task {
            guard idle, studio.project == identity, studio.version == source else { return }
            await studio.edit(engine: app.engine, controls: ["default_route": "best"])
            await models.inspect(engine: app.engine, yaml: studio.text)
          }
        } else if mode == "execution" {
          let binding = executionBinding; let reference = executionReference
          executionBinding = ""
          guard !binding.isEmpty, idle, studio.project == executionProject, studio.version == executionVersion else { return }
          let identity = studio.project; let source = studio.version
          Task {
            guard studio.project == identity, studio.version == source else { return }
            await studio.edit(engine: app.engine, controls: ["binding": binding, "model": reference])
            await models.inspect(engine: app.engine, yaml: studio.text)
          }
        }
      }
    )
  }

  private func executionCard(_ row: [String: Any]) -> some View {
    let binding = string(row, "binding")
    let provider = string(row, "provider")
    let reference = string(row, "reference")
    let model = string(row, "model")
    let connection = app.providers.first { string($0, "id") == provider } ?? [:]
    let keySource = string(connection, "credential_source")
    let selectedTest = testedDoublewordRoute == binding + "\n" + reference
    let result = selectedTest ? doublewordTest : [:]
    let state = string(row, "state")
    let blocked = ["privacy-blocked", "unsupported"].contains(state)
    let canUseCurrent = connected && row["fallback"] as? Bool != true
      && reference != app.provider + "/" + app.model
    let canRestoreKey = app.savedCredentialProviders.contains(provider)
      && (keySource != "desktop session" || result["ready"] as? Bool == false)
    let providerName = string(connection, "name", provider == "doubleword" ? "Doubleword" : provider)
    let modelName = model == "Amazon-FMR/Ergo" ? "Amazon Ergo" : model
    return VStack(alignment: .leading, spacing: 8) {
      ViewThatFits(in: .horizontal) {
        HStack(spacing: 12) {
          executionIdentity(model: modelName, provider: providerName, binding: binding, fallback: row["fallback"] as? Bool == true)
          Spacer(minLength: 8)
          executionActions(provider: provider, binding: binding, reference: reference, connection: connection,
                           blocked: blocked, canUseCurrent: canUseCurrent, canRestoreKey: canRestoreKey)
        }
        VStack(alignment: .leading, spacing: 10) {
          executionIdentity(model: modelName, provider: providerName, binding: binding, fallback: row["fallback"] as? Bool == true)
          executionActions(provider: provider, binding: binding, reference: reference, connection: connection,
                           blocked: blocked, canUseCurrent: canUseCurrent, canRestoreKey: canRestoreKey)
        }
      }
      executionStatus(result: result, state: state, source: keySource, checking: selectedTest && testingDoubleword)
      if !result.isEmpty {
        DisclosureGroup("Test details") {
          VStack(alignment: .leading, spacing: 4) {
            Text(["endpoint_host", "tier", "credential_source"]
              .map { string(result, $0) }.filter { !$0.isEmpty }.joined(separator: " · "))
            Text(string(result, "message"))
          }.textSelection(.enabled)
        }.font(.body).foregroundStyle(.secondary)
      } else if blocked {
        status(row)
      }
    }
    .padding(14)
    .background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 10))
  }

  private func executionIdentity(model: String, provider: String, binding: String, fallback: Bool) -> some View {
    HStack(spacing: 12) {
      ProviderMark(providerID: provider).frame(width: 32, height: 32).accessibilityHidden(true)
      VStack(alignment: .leading, spacing: 5) {
        Text(model.isEmpty ? "Choose a model" : model)
          .font(.system(size: 16, weight: .semibold)).fixedSize(horizontal: false, vertical: true)
        Text([provider, binding, fallback ? "Fallback" : ""].filter { !$0.isEmpty }.joined(separator: " · "))
          .font(.system(size: 14)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
    }.textSelection(.enabled)
  }

  private func executionActions(provider: String, binding: String, reference: String,
                                connection: [String: Any], blocked: Bool, canUseCurrent: Bool,
                                canRestoreKey: Bool) -> some View {
    HStack(spacing: 8) {
      if provider == "doubleword" && !blocked {
        Button("Test") { Task { await testDoubleword(binding: binding, reference: reference) } }
          .disabled(testingDoubleword)
          .accessibilityLabel("Test Factory connection")
          .help("Send a short prompt using this saved Factory model. The test sends no project content.")
      }
      if connection["key_supported"] as? Bool == true || provider == "doubleword" {
        Button(connection["credential_configured"] as? Bool == true ? "Update key…" : "Connect…") {
          app.openConnections("source:key:" + provider, returningTo: "Factory Studio")
        }
      } else if connection["local"] as? Bool == true {
        Button("Connect…") { app.openConnections("source:local", returningTo: "Factory Studio") }
      }
      if canUseCurrent || canRestoreKey {
        Menu {
          if canRestoreKey {
            Button("Use Keychain key") {
              Task {
                if await app.restoreSavedProviderKey(provider) == false {
                  app.openConnections("source:key:" + provider, returningTo: "Factory Studio")
                }
              }
            }
          }
          if canUseCurrent {
            Button("Use chat model for this binding…") {
              executionBinding = binding; executionReference = app.provider + "/" + app.model
              executionProject = studio.project; executionVersion = studio.version
              pendingDialog = "execution"
            }
          }
        } label: {
          Image(systemName: "ellipsis.circle")
        }.fixedSize().accessibilityLabel("More connection actions")
      }
    }.font(.system(size: 15, weight: .medium)).controlSize(.large).fixedSize().disabled(!idle)
  }

  private func executionStatus(result: [String: Any], state: String, source: String, checking: Bool) -> some View {
    let ready = result["ready"] as? Bool == true
    let failed = !result.isEmpty && !ready
    let label: String
    if checking { label = "Testing connection…" }
    else if ready { label = "Verified" }
    else if let http = result["http_status"] as? Int { label = "Test failed · HTTP \(http)" }
    else if failed { label = "Test failed" }
    else if state == "privacy-blocked" { label = "Cloud access blocked" }
    else if state == "unsupported" { label = "Unavailable in Factory" }
    else if source == "desktop session" { label = "App session key · Not tested" }
    else if source == "existing local configuration" { label = "CLI or environment key · Not tested" }
    else if state == "missing-credential" || source == "not configured" { label = "API key needed" }
    else { label = "Not tested" }
    let needsKey = label == "API key needed"
    let icon = ready ? "checkmark.circle.fill" : failed ? "exclamationmark.triangle.fill"
      : checking ? "arrow.triangle.2.circlepath" : needsKey ? "key.fill" : "info.circle"
    let color: Color = ready ? .green : failed || needsKey ? .orange : .secondary
    return Label(label, systemImage: icon)
      .font(.system(size: 14, weight: .medium)).foregroundStyle(color)
      .padding(.horizontal, 10).padding(.vertical, 5)
      .background(color.opacity(0.10), in: RoundedRectangle(cornerRadius: 7))
  }

  private func testDoubleword(binding: String, reference: String) async {
    guard !testingDoubleword else { return }
    let project = studio.project
    let version = studio.version
    let credentials = app.credentialGeneration
    testingDoubleword = true
    testedDoublewordRoute = binding + "\n" + reference
    doublewordTest = [:]
    defer { testingDoubleword = false }
    let result: [String: Any]
    do {
      result = try await app.engine.call("factory.models.test", [
        "project": project, "binding": binding, "reference": reference,
      ], timeout: .seconds(105)) as? [String: Any] ?? [:]
    } catch {
      result = ["message": error.localizedDescription]
    }
    if studio.project == project, studio.version == version, app.credentialGeneration == credentials {
      doublewordTest = result
    }
  }

  @ViewBuilder private var draftingButtons: some View {
    Button("Continue without a model") { models.draftingReference = "" }
      .disabled(!idle || models.draftingReference.isEmpty)
      .accessibilityIdentifier("factory.models.noModel")
    if connected {
      Button("Use connected model for drafting") {
        models.useConnected(provider: app.provider, model: app.model, harness: app.harness)
      }.disabled(!idle)
        .help("Use \(app.provider)/\(app.model) to design the Factory")
        .accessibilityIdentifier("factory.models.useConnected")
    }
  }

  private func status(_ row: [String: Any]) -> some View {
    Text(string(row, "message"))
      .font(.body)
      .foregroundStyle(row["eligible"] as? Bool == false ? Color.orange : Color.secondary)
      .fixedSize(horizontal: false, vertical: true)
  }
}
