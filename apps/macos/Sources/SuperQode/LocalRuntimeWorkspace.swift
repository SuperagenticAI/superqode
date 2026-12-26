import AppKit
import SwiftUI

/// Keep URL edits in a stable native field, including across hidden-page updates.
struct LocalRuntimeEndpointField: NSViewRepresentable {
  @Binding var value: String
  @Environment(\.isEnabled) private var enabled

  final class Coordinator: NSObject, NSTextFieldDelegate {
    var parent: LocalRuntimeEndpointField
    init(_ parent: LocalRuntimeEndpointField) { self.parent = parent }

    func controlTextDidChange(_ notification: Notification) {
      guard let field = notification.object as? NSTextField, field.isEnabled else { return }
      parent.value = field.stringValue
    }

    func update(_ field: NSTextField, parent: LocalRuntimeEndpointField, enabled: Bool) {
      self.parent = parent
      if field.stringValue != parent.value { field.stringValue = parent.value }
      if field.isEnabled != enabled { field.isEnabled = enabled }
      if !enabled && field.currentEditor() != nil { field.window?.makeFirstResponder(nil) }
    }
  }

  func makeCoordinator() -> Coordinator { Coordinator(self) }
  func makeNSView(context: Context) -> NSTextField {
    let field = NSTextField()
    field.identifier = NSUserInterfaceItemIdentifier("local.runtime.endpoint")
    field.setAccessibilityIdentifier("local.runtime.endpoint")
    field.placeholderString = "Local base URL, e.g. http://127.0.0.1:8000/v1"
    field.isEditable = true
    field.isSelectable = true
    field.isBezeled = true
    field.drawsBackground = true
    field.bezelStyle = .roundedBezel
    field.setContentHuggingPriority(.defaultLow, for: .horizontal)
    field.setAccessibilityLabel("Local base URL")
    field.delegate = context.coordinator
    context.coordinator.update(field, parent: self, enabled: enabled)
    return field
  }
  func updateNSView(_ field: NSTextField, context: Context) {
    context.coordinator.update(field, parent: self, enabled: enabled)
  }
}

@MainActor final class LocalRuntimeLibrary: ObservableObject {
  @Published var profiles: [[String: Any]] = []
  @Published var templates: [[String: Any]] = []
  @Published var performance: [String: Any] = [:]
  @Published var failure = ""
  func load(_ engine: Engine) async {
    do {
      let result = try await engine.call("local.runtimes.catalog") as? [String: Any] ?? [:]
      guard !Task.isCancelled else { return }
      profiles = result["profiles"] as? [[String: Any]] ?? []
      templates = result["templates"] as? [[String: Any]] ?? []
    } catch { if !Task.isCancelled { failure = error.localizedDescription } }
  }
  func refreshPerformance(_ engine: Engine) async {
    do {
      let value = try await engine.call("local.execution.status") as? [String: Any] ?? [:]
      guard !Task.isCancelled else { return }
      if !NSDictionary(dictionary: performance).isEqual(to: value) { performance = value }
    } catch { if !Task.isCancelled { failure = error.localizedDescription } }
  }
}

struct LocalRuntimeWorkspace: View {
  @EnvironmentObject var app: Workspace
  var active = true
  let exoOnly: Bool
  @State private var form: LocalRuntimeDraft
  init(active: Bool = true, form: LocalRuntimeDraft? = nil, exoOnly: Bool = false) {
    self.active = active
    self.exoOnly = exoOnly
    _form = State(initialValue: form ?? LocalRuntimeDraft())
  }
  @StateObject private var library = LocalRuntimeLibrary()
  @State private var restoringProfile = false
  private var template: String {
    get { form.template }
    nonmutating set { form.template = newValue }
  }
  private var identity: String {
    get { form.identity }
    nonmutating set { form.identity = newValue }
  }
  private var name: String {
    get { form.name }
    nonmutating set { form.name = newValue }
  }
  private var endpoint: String {
    get { form.endpoint }
    nonmutating set { form.endpoint = newValue }
  }
  private var context: Int {
    get { form.context }
    nonmutating set { form.context = newValue }
  }
  private var capability: String {
    get { form.capability }
    nonmutating set { form.capability = newValue }
  }
  private var apiKey: String {
    get { form.apiKey }
    nonmutating set { form.apiKey = newValue }
  }
  private var rememberKey: Bool {
    get { form.rememberKey }
    nonmutating set { form.rememberKey = newValue }
  }
  private var includeUsage: Bool {
    get { form.includeUsage }
    nonmutating set { form.includeUsage = newValue }
  }
  private var models: [[String: Any]] {
    get { form.models }
    nonmutating set { form.models = newValue }
  }
  private var model: String {
    get { form.model }
    nonmutating set { form.model = newValue }
  }
  private var coding: Bool {
    get { form.coding }
    nonmutating set { form.coding = newValue }
  }
  private var harness: String {
    get { form.harness }
    nonmutating set { form.harness = newValue }
  }
  @State private var harnesses: [[String: Any]] = []
  @State private var cluster: [String: Any] = [:]
  /// Every exo model on a node: running, downloaded or still downloading.
  @State private var exoModels: [[String: Any]] = []
  /// The downloaded exo model waiting for the Start confirmation.
  @State private var startCandidate = ""
  @State private var confirmStart = false
  @State private var busy = false
  @State private var message = ""
  @State private var setup: [String: Any] = [:]
  @State private var showSetup = false
  @State private var servers: [[String: Any]] = []
  @State private var serverAction: [String: Any]?
  @State private var serverConnection: String?
  @State private var operation = ""
  @State private var operationDetail: [String: Any] = [:]
  @State private var operationAfter = 0
  @State private var pollingOperation = false

  private var profiles: [[String: Any]] {
    exoOnly ? library.profiles.filter { string($0, "template") == "exo" } : library.profiles
  }
  private var selected: [String: Any] { profiles.first { string($0, "id") == identity } ?? [:] }
  private var jobRunning: Bool { ["queued", "running", "cancelling", "needs_approval"].contains(string(operationDetail, "status")) }
  private var projectReady: Bool { !app.projectID.isEmpty && !app.openingProject }
  private var modelVerified: Bool { template != "exo" || !cluster.isEmpty }

  var body: some View {
    content
    .task(id: String(active) + "\n" + String(app.connected)) {
      guard active, app.connected else { return }
      await library.load(app.engine)
      guard !Task.isCancelled else { return }
      if exoOnly {
        if template != "exo" {
          if let profile = profiles.first { select(profile) }
          else { configureTemplate("exo") }
        }
      } else {
        await refreshServers()
      }
      if projectReady { await loadHarnesses() }
      await restoreOperation()
      while !Task.isCancelled {
        await library.refreshPerformance(app.engine)
        await pollOperation()
        do { try await Task.sleep(for: .seconds(2)) } catch { return }
      }
    }
    .onChange(of: app.projectID) { _, _ in models = []; model = ""; Task { await loadHarnesses() } }
    .onChange(of: active) { _, visible in
      if !visible { serverAction = nil; serverConnection = nil; showSetup = false; benchmark = false }
    }
    .centeredDialog(isPresented: Binding(get: { serverAction != nil }, set: { if !$0 { serverAction = nil } }),
      title: "Review local operation", onDismiss: { Task { await refreshServers() } }) {
      if let serverAction { LocalModelActionView(request: serverAction).environmentObject(app) }
    }
    .centeredDialog(isPresented: Binding(get: { serverConnection != nil }, set: { if !$0 { serverConnection = nil } }),
      title: "Use a local model") {
      if let serverConnection { LocalModelConnectionView(engine: serverConnection, project: app.projectID).environmentObject(app) }
    }
    .centeredDialog(isPresented: $showSetup, title: "Review runtime installation") {
      VStack(alignment: .leading, spacing: 16) {
        Text("Install " + string(setup, "name")).font(.title2)
        Text(string(setup, "guidance"))
        ForEach(setup["commands"] as? [String] ?? [], id: \.self) { command in
          Text(command).font(.caption.monospaced()).textSelection(.enabled)
        }
        Text("Homebrew changes its managed installation. Stopping can leave partial packages; retry the reviewed install to finish. No model weights or provider keys are used.").font(.caption).foregroundStyle(.secondary)
        HStack {
          Button("Cancel") { showSetup = false }
          Spacer()
          Button("Install runtime") { startInstall() }.buttonStyle(BrandButtonStyle())
            .disabled(setup["automatic"] as? Bool != true || busy || app.anyActive)
        }
      }.padding(24).frame(width: 650)
    }
    .alert("Start this model in exo?", isPresented: $confirmStart) {
      Button("Start model") { startExoModel(startCandidate) }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text("exo places \(startCandidate) on your cluster with its own placement and loads it. It uses memory on your nodes until you stop it in exo. If a node it uses is missing part of the model, exo downloads that part first. Stopping here stops waiting; exo may keep loading.")
    }
    .centeredDialog(isPresented: $benchmark, title: "Local benchmarks") {
      ToolsView(workflow: "local bench").environmentObject(app).frame(width: 920, height: 680)
    }
  }
  @State private var benchmark = false

  private var content: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Text(exoOnly ? "exo cluster" : "Runtimes & performance").font(.title2.weight(.semibold))
        Spacer()
        if !exoOnly { Button("Refresh runtimes") { Task { await refreshServers() } } }
      }
      if !exoOnly {
        LocalExecutionPanel(value: library.performance) { limit in
          app.perform {
            _ = try await app.engine.call("local.execution.configure", ["concurrency": limit])
            await library.refreshPerformance(app.engine)
          }
        }
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 230), spacing: 10)], spacing: 10) {
          ForEach(servers, id: \.projectRowID) { row in
            LocalServerCard(row: row, onOperation: { serverAction = $0 }, onConnect: { serverConnection = $0 })
          }
        }
      }
      if !exoOnly || template == "exo" { runtimePanel }
      else if library.failure.isEmpty { ProgressView("Loading exo setup…") }
      if !operation.isEmpty { operationPanel }
      if !library.failure.isEmpty { Text(library.failure).foregroundStyle(.orange).textSelection(.enabled) }
      HStack {
        Button("Harness evaluations") { app.section = "Evaluations" }.disabled(!projectReady)
        Button("Local benchmarks") { benchmark = true }.disabled(!projectReady)
      }
    }
  }

  private func refreshServers() async {
    do {
      let result = try await app.engine.call("local.models.servers") as? [[String: Any]] ?? []
      if !Task.isCancelled { servers = result }
    } catch { if !Task.isCancelled { library.failure = error.localizedDescription } }
  }

  private var runtimePanel: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Text(exoOnly ? "Connect to exo on this Mac" : "Other local inference servers").font(.title3.weight(.semibold))
        Spacer()
        Button("New profile") {
          if exoOnly { configureTemplate("exo") }
          else { reset() }
        }.disabled(busy || form.saving)
      }
      Text("Keep your existing server. Profiles connect only to this Mac's loopback addresses; redirects and remote hosts are refused.")
        .font(.caption).foregroundStyle(.secondary)
      if !profiles.isEmpty {
        ScrollView(.horizontal) {
          HStack {
            ForEach(profiles, id: \.projectRowID) { row in
              Button(string(row, "name")) { select(row) }.buttonStyle(.bordered)
                .tint(identity == string(row, "id") ? Color.qAccent : .secondary)
                .disabled(form.saving)
            }
          }
        }
      }
      HStack {
        if !exoOnly { CatalogPopup(label: "Setup template", options: [
          CatalogPopupOption(id: "exo", title: "exo cluster"),
          CatalogPopupOption(id: "vllm-metal", title: "vLLM Metal"),
          CatalogPopupOption(id: "omlx", title: "oMLX"),
          CatalogPopupOption(id: "jan", title: "Jan"),
          CatalogPopupOption(id: "gpt4all", title: "GPT4All"),
          CatalogPopupOption(id: "litert", title: "LiteRT-LM (experimental)"),
          CatalogPopupOption(id: "custom", title: "Other compatible server"),
        ], selection: $form.template, placeholder: "Choose a setup template")
        .onChange(of: template) { _, next in
          if restoringProfile { restoringProfile = false; return }
          configureTemplate(next)
        } }
        TextField("Profile name", text: $form.name).controlSize(.large).textFieldStyle(.roundedBorder)
      }
      LocalRuntimeEndpointField(value: $form.endpoint).frame(maxWidth: .infinity).frame(height: 24)
      HStack {
        SecureField("Local API key (optional)", text: $form.apiKey).controlSize(.large).textFieldStyle(.roundedBorder)
        Toggle("Save in Keychain", isOn: $form.rememberKey).toggleStyle(.checkbox)
      }
      if selected["key_configured"] as? Bool == true {
        HStack {
          Text("A key is configured for this app session.").font(.caption).foregroundStyle(.secondary)
          Button("Remove key") { removeKey() }.font(.caption).disabled(busy)
        }
      } else if selected["remember_key"] as? Bool == true {
        Button("Use saved key", action: useSavedKey).font(.caption).disabled(busy)
      }
      HStack {
        Text("Context cap").font(.caption)
        CatalogPopup(label: "Context cap", options: [2048, 4096, 8192, 16384, 32768, 65536].map {
          CatalogPopupOption(id: String($0), title: $0.formatted())
        }, selection: Binding(get: { String(context) }, set: { if let value = Int($0) { context = value } }), placeholder: "Choose a context cap")
        Text("Tool support").font(.caption)
        CatalogPopup(label: "Tool capability", options: [
          CatalogPopupOption(id: "unknown", title: "Unknown · check first"),
          CatalogPopupOption(id: "yes", title: "Declared supported"),
          CatalogPopupOption(id: "no", title: "Chat only"),
        ], selection: $form.capability, placeholder: "Choose tool support")
      }
      Toggle("Request token usage from this server", isOn: $form.includeUsage).font(.caption)
      Text("Disable usage reporting only if an older server rejects stream_options. Missing token counts are shown as unknown.")
        .font(.caption2).foregroundStyle(.secondary)
      Text("Set the context to what the server actually loaded. A model's advertised maximum is not its loaded memory allocation. Keys stay in this session or your Mac Keychain.")
        .font(.caption).foregroundStyle(.secondary)
      HStack {
        Button("Save profile") { saveProfile() }.buttonStyle(BrandButtonStyle()).disabled(busy || jobRunning)
        Button("Check server & models") { probe() }.disabled(busy || !savedReady || jobRunning)
        Button("Installation & setup…") { reviewInstall() }.disabled(busy || !savedReady || app.anyActive)
        if let guide = guideURL { Link("Vendor guide", destination: guide) }
      }
      if template == "exo" {
        if cluster.isEmpty {
          Text("On your network · Start exo on this Mac and join your cluster before checking the server.")
            .font(.caption).foregroundStyle(.secondary)
        } else {
          exoClusterSummary
        }
        if !exoModels.isEmpty { exoModelList }
      }
      if !models.isEmpty {
        Divider()
        CatalogPopup(label: template == "exo" ? "Running model" : "Advertised model", options: models.map {
          CatalogPopupOption(id: string($0, "id"), title: string($0, "id"))
        }, selection: $form.model, placeholder: "Choose a model")
        if let row = models.first(where: { string($0, "id") == model }) {
          Text("Context cap: \(row["context"] ?? context) · " + string(row, "context_source")).font(.caption).foregroundStyle(.secondary)
        }
        Toggle("Use a coding harness", isOn: $form.coding)
        if coding {
          Picker("Harness", selection: $form.harness) {
            ForEach(harnesses.filter { $0["selectable"] as? Bool == true }, id: \.projectRowID) { row in Text(string(row, "name")).tag(string(row, "id")) }
          }
          Text("Run the read-only tool check first. It inspects generated-data arguments without executing tools or reading project files.").font(.caption).foregroundStyle(.secondary)
        }
        HStack {
          Button("Warm model") { startWarmup() }.disabled(busy || !savedReady || !projectReady || model.isEmpty || !modelVerified || app.anyActive)
          Button("Run tool check") { startCheck() }.disabled(busy || !savedReady || !projectReady || model.isEmpty || !modelVerified || app.anyActive || capability == "no")
          Spacer()
          Button(coding ? "Use for coding" : "Use for chat") { connect() }.buttonStyle(BrandButtonStyle())
            .disabled(busy || !savedReady || !projectReady || model.isEmpty || !modelVerified || app.anyActive || (coding && !toolCheckPassed))
        }
        if !projectReady { Text("Open a project to run a check or start a conversation.").font(.caption).foregroundStyle(.secondary) }
        if template == "exo" {
          Text("To send a finished coding turn to exo, use Send to… in the conversation. It lists running models that passed the tool check.")
            .font(.caption).foregroundStyle(.secondary)
        }
      }
      if !message.isEmpty { Text(message).font(.callout).foregroundStyle(.secondary).textSelection(.enabled) }
      if busy { ProgressView("Working with local runtime…").controlSize(.small) }
    }.padding(18).brandSurface().disabled(busy || form.saving)
  }

  private var guideURL: URL? {
    let row = library.templates.first { string($0, "id") == template } ?? [:]
    guard let url = URL(string: string(row, "docs_url")), url.scheme == "https" else { return nil }
    return url
  }
  private var toolCheckPassed: Bool {
    let checks = selected["checks"] as? [String: [String: Any]] ?? [:]
    return checks[model]?["tool_call_success"] as? Bool == true
  }
  private var operationPanel: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        if jobRunning { ProgressView().controlSize(.small) }
        Text(string(operationDetail, "title", "Local operation") + " · " + string(operationDetail, "status"))
        Spacer()
        if jobRunning { Button("Stop") { app.perform { _ = try await app.engine.call("jobs.cancel", ["id": operation]) } } }
      }
      let result = operationDetail["result"] as? [String: Any] ?? [:]
      if result["exo_started"] != nil {
        Text(string(result, "message", "exo is running this model.")).font(.callout)
      }
      if let check = result["verification"] as? [String: Any] {
        Text(check["tool_call_success"] as? Bool == true ? "Tool shape check passed. Coding quality still needs evaluation." : "The model did not produce the expected tool call. Use chat or review its parser/model setup.")
          .font(.callout)
        if !string(result, "verification_stale").isEmpty { Text(string(result, "verification_stale")).foregroundStyle(.orange) }
      }
      DisclosureGroup("Operation output") {
        Text((operationDetail["events"] as? [[String: Any]] ?? []).suffix(40).compactMap { row -> String? in
          let data = row["data"] as? [String: Any] ?? [:]
          return data["text"] as? String ?? data["message"] as? String
        }.joined(separator: "\n")).font(.caption.monospaced()).textSelection(.enabled)
      }
    }.padding(16).brandSurface()
  }
  private func action(_ work: @escaping @MainActor () async throws -> Void) {
    busy = true; library.failure = ""
    Task { defer { busy = false }; do { try await work() } catch { library.failure = error.localizedDescription } }
  }
  private func configureTemplate(_ next: String) {
    guard let row = library.templates.first(where: { string($0, "id") == next }) else { return }
    restoringProfile = template != next
    template = next
    identity = UUID().uuidString.lowercased()
    name = string(row, "name")
    endpoint = string(row, "endpoint")
    context = row["context"] as? Int ?? 8192
    capability = next == "gpt4all" ? "no" : "unknown"
    apiKey = ""; rememberKey = false; models = []; model = ""; setup = [:]; cluster = [:]; exoModels = []
    includeUsage = row["include_usage"] as? Bool ?? true
    coding = false
    message = ""
    setOperation("")
  }

  private func reset() {
    guard !form.saving else { return }
    identity = UUID().uuidString.lowercased(); name = "Local server"; template = "custom"
    endpoint = "http://127.0.0.1:8000/v1"; context = 8192; capability = "unknown"
    apiKey = ""; rememberKey = false; includeUsage = true; models = []; model = ""; coding = false; setup = [:]; cluster = [:]; exoModels = []
    setOperation("")
  }
  private func select(_ row: [String: Any]) {
    guard !form.saving else { return }
    let next = string(row, "template", "custom")
    restoringProfile = template != next; template = next
    identity = string(row, "id"); name = string(row, "name"); endpoint = string(row, "endpoint")
    context = row["context"] as? Int ?? 8192; includeUsage = row["include_usage"] as? Bool ?? true; rememberKey = row["remember_key"] as? Bool == true
    capability = row["tools"] as? Bool == true ? "yes" : row["tools"] as? Bool == false ? "no" : "unknown"
    models = []; model = ""; apiKey = ""; setup = [:]; cluster = [:]; exoModels = []
    Task { await restoreOperation() }
  }
  private var savedReady: Bool {
    let savedCapability = selected["tools"] as? Bool == true ? "yes" : selected["tools"] as? Bool == false ? "no" : "unknown"
    return !selected.isEmpty && name == string(selected, "name") && endpoint == string(selected, "endpoint")
      && context == (selected["context"] as? Int) && template == string(selected, "template", "custom")
      && capability == savedCapability && includeUsage == (selected["include_usage"] as? Bool ?? true) && apiKey.isEmpty && rememberKey == (selected["remember_key"] as? Bool == true)
  }
  private func saveProfile() {
    guard !form.saving else { return }
    let profileID = identity
    let profileName = name
    let profileTemplate = template
    let profileEndpoint = endpoint
    let profileContext = context
    let profileCapability = capability
    let profileRemember = rememberKey
    let profileUsage = includeUsage
    let keyValue = apiKey
    let savedRow = selected
    form.saving = true
    action {
      defer { form.saving = false }
      var params: [String: Any] = ["id": profileID, "name": profileName, "template": profileTemplate, "endpoint": profileEndpoint, "context": profileContext, "remember_key": profileRemember, "include_usage": profileUsage]
      if profileCapability == "unknown" { params["tools"] = NSNull() }
      else { params["tools"] = profileCapability == "yes" }
      if profileRemember && keyValue.isEmpty && savedRow["key_configured"] as? Bool == true && savedRow["remember_key"] as? Bool != true {
        throw EngineError(message: "Reenter the local key to save it in Keychain. It can stay in the current session without saving.")
      }
      let saved = try await app.engine.call("local.runtimes.save", params) as? [String: Any] ?? [:]
      let savedEndpoint = string(saved, "endpoint", profileEndpoint)
      if !profileRemember && keyValue.isEmpty {
        let store = app.credentialStore; let account = "local-runtime:" + profileID
        try await Task.detached { try store.remove(account) }.value
      }
      if !keyValue.isEmpty {
        let store = app.credentialStore; let account = "local-runtime:" + profileID
        if profileRemember { try await Task.detached { try store.save(account, key: keyValue) }.value }
        else { try await Task.detached { try store.remove(account) }.value }
        _ = try await app.engine.call("local.runtimes.key", ["id": profileID, "key": keyValue])
      }
      await library.load(app.engine)
      guard identity == profileID else { return }
      endpoint = savedEndpoint
      if !keyValue.isEmpty { apiKey = "" }
      await loadHarnesses(); message = "Profile saved. Check the server to choose a model."
    }
  }
  private func useSavedKey() {
    let profileID = identity
    let store = app.credentialStore
    action {
      guard let key = try await Task.detached(operation: {
        try store.read("local-runtime:" + profileID)
      }).value else {
        throw EngineError(message: "The saved key is missing. Enter the key to reconnect.")
      }
      _ = try await app.engine.call("local.runtimes.key", ["id": profileID, "key": key, "restore": true])
      await library.load(app.engine)
      if identity == profileID { message = "Saved key is available for this session." }
    }
  }

  private func removeKey() {
    action {
      let profileID = identity
      let store = app.credentialStore; let account = "local-runtime:" + profileID
      try await Task.detached { try store.remove(account) }.value
      _ = try await app.engine.call("local.runtimes.key", ["id": profileID, "key": NSNull()])
      await library.load(app.engine)
      guard identity == profileID else { return }
      apiKey = ""
    }
  }
  private func probe() {
    cluster = [:]; exoModels = []
    action {
      let result = try await app.engine.call("local.runtimes.probe", ["id": identity]) as? [String: Any] ?? [:]
      let previous = model
      models = result["models"] as? [[String: Any]] ?? []
      model = models.contains(where: { string($0, "id") == previous }) ? previous : models.first.map { string($0, "id") } ?? ""
      cluster = result["cluster"] as? [String: Any] ?? [:]
      exoModels = result["exo_models"] as? [[String: Any]] ?? []
      if let error = result["cluster_error"] as? String { message = error; return }
      if template == "exo" {
        message = ExoModelRows.message(running: models.count, all: exoModels)
        return
      }
      message = models.isEmpty ? "Server answered but advertised no chat models. Load a model in the vendor app, then check again." : "Server models found. No model prompt was sent."
    }
  }
  private var exoClusterSummary: some View {
    VStack(alignment: .leading, spacing: 4) {
      Text(ExoModelRows.clusterLine(cluster)).font(.caption).foregroundStyle(.secondary)
      ForEach(cluster["nodes"] as? [[String: Any]] ?? [], id: \.projectRowID) { node in
        Text(ExoModelRows.nodeLine(node)).font(.caption).foregroundStyle(.secondary)
          .accessibilityIdentifier("local.exo.node")
      }
    }
  }
  private var exoModelList: some View {
    VStack(alignment: .leading, spacing: 6) {
      Text("Models on your cluster").font(.headline)
      ForEach(exoModels, id: \.projectRowID) { row in
        HStack(spacing: 10) {
          VStack(alignment: .leading, spacing: 2) {
            Text(string(row, "id")).font(.callout.monospaced()).lineLimit(1).truncationMode(.middle)
            Text(ExoModelRows.detail(row)).font(.caption).foregroundStyle(.secondary).lineLimit(1)
          }
          Spacer(minLength: 8)
          Text(ExoModelRows.status(row)).font(.caption.weight(.semibold))
            .foregroundStyle(string(row, "status") == "running" ? Color.qAccent : Color.secondary)
          if string(row, "status") == "downloaded" {
            Button("Start") { startCandidate = string(row, "id"); confirmStart = true }
              .disabled(busy || jobRunning || !savedReady || !projectReady || app.anyActive)
              .help(projectReady ? "Ask exo to load this model on your cluster" : "Open a project first")
          }
        }.accessibilityIdentifier("local.exo.model")
      }
      Text("Only running models can be checked and used. The list shows what exo reports in its cluster state.")
        .font(.caption2).foregroundStyle(.secondary)
    }.padding(.top, 4)
  }
  private func startExoModel(_ candidate: String) {
    guard !candidate.isEmpty else { return }
    action {
      let job = try await app.engine.call("local.runtimes.exo.start", ["id": identity, "project": app.projectID, "model": candidate, "command_id": UUID().uuidString]) as? [String: Any] ?? [:]
      setOperation(string(job, "id")); await pollOperation()
    }
  }
  private func connect() {
    action {
      let project = app.projectID
      let profileID = identity
      let selectedModel = model
      let useCoding = coding
      let result = try await app.engine.call("local.runtimes.use", ["id": profileID, "project": project, "model": selectedModel, "harness": useCoding ? harness : "no-tool"]) as? [String: Any] ?? [:]
      guard project == app.projectID, !app.openingProject, profileID == identity, selectedModel == model, !app.anyActive else {
        message = "The selection changed while connecting. Choose the model again for this project."
        return
      }
      app.chooseHarness(string(result, "harness")); app.chooseModelRoute(string(result, "provider"), string(result, "model"))
      app.interactionMode = useCoding ? "code" : "chat"; app.section = "Workspace"
    }
  }
  private func startWarmup() {
    action {
      let job = try await app.engine.call("local.runtimes.warm", ["id": identity, "project": app.projectID, "model": model, "command_id": UUID().uuidString]) as? [String: Any] ?? [:]
      setOperation(string(job, "id")); await pollOperation()
    }
  }
  private func startCheck() {
    action {
      let job = try await app.engine.call("local.runtimes.test", ["id": identity, "project": app.projectID, "model": model, "command_id": UUID().uuidString]) as? [String: Any] ?? [:]
      setOperation(string(job, "id")); await pollOperation()
    }
  }
  private func reviewInstall() {
    action {
      setup = try await app.engine.call("local.runtimes.setup.plan", ["id": identity]) as? [String: Any] ?? [:]
      if setup["automatic"] as? Bool == true { showSetup = true }
      else { message = string(setup, "guidance") }
    }
  }
  private func startInstall() {
    showSetup = false
    action {
      let job = try await app.engine.call("local.runtimes.setup.start", ["id": identity, "project": app.projectID, "expected_digest": string(setup, "digest"), "command_id": UUID().uuidString]) as? [String: Any] ?? [:]
      setOperation(string(job, "id")); await pollOperation()
    }
  }
  private func loadHarnesses() async {
    guard projectReady else { harnesses = []; return }
    let project = app.projectID
    do {
      let rows = try await app.engine.call("local.runtimes.harnesses", ["id": identity, "project": project]) as? [[String: Any]] ?? []
      guard project == app.projectID, !Task.isCancelled else { return }
      harnesses = rows
    }
    catch { /* A new, unsaved profile can still be edited. */ }
  }
  private func restoreOperation() async {
    setOperation(string(selected, "last_operation_job", string(selected, "last_check_job")))
    await pollOperation()
  }
  private func setOperation(_ id: String) {
    guard operation != id else { return }
    operation = id; operationAfter = 0; operationDetail = [:]
  }
  private func pollOperation() async {
    guard !operation.isEmpty, !pollingOperation else { return }
    pollingOperation = true
    defer { pollingOperation = false }
    let id = operation
    do {
      var next = try await app.engine.call("jobs.get", ["id": id, "after": operationAfter]) as? [String: Any] ?? [:]
      guard id == operation, !Task.isCancelled else { return }
      let page = try JobEventPage(next, after: operationAfter)
      operationAfter = page.nextSequence
      let previous = operationDetail["events"] as? [[String: Any]] ?? []
      next["events"] = Array((previous + page.events).suffix(40))
      let wasRunning = !operationDetail.isEmpty && jobRunning
      let finished = (operationDetail.isEmpty || jobRunning) && !["queued", "running", "cancelling", "needs_approval"].contains(string(next, "status"))
      if !NSDictionary(dictionary: operationDetail).isEqual(to: next) { operationDetail = next }
      if finished { await library.load(app.engine) }
      // A model exo just started appears in the running list after a fresh check.
      if finished && wasRunning && template == "exo"
        && (next["result"] as? [String: Any])?["exo_started"] != nil && !busy { probe() }
    } catch { if !Task.isCancelled { library.failure = error.localizedDescription } }
  }
}

/// Text for the exo panel, kept pure so the wording can be tested.
enum ExoModelRows {
  static func clusterLine(_ cluster: [String: Any]) -> String {
    let count = cluster["node_count"] as? Int ?? 0
    var line = "On your network · \(count) " + (count == 1 ? "node" : "nodes")
    if cluster["installed_memory_bytes"] is NSNumber {
      line += " · " + localBytes(cluster["installed_memory_bytes"]) + " installed"
    }
    if cluster["available_memory_bytes"] is NSNumber {
      line += " · " + localBytes(cluster["available_memory_bytes"]) + " available"
    }
    return line
  }

  static func nodeLine(_ node: [String: Any]) -> String {
    var parts = [string(node, "name", string(node, "id"))]
    if !string(node, "chip").isEmpty { parts.append(string(node, "chip")) }
    if node["ram_total_bytes"] is NSNumber {
      var memory = localBytes(node["ram_total_bytes"]) + " memory"
      if node["ram_available_bytes"] is NSNumber {
        memory += ", " + localBytes(node["ram_available_bytes"]) + " available"
      }
      parts.append(memory)
    }
    return parts.joined(separator: " · ")
  }

  static func status(_ row: [String: Any]) -> String {
    switch string(row, "status") {
    case "running": return "Running"
    case "downloaded": return "Downloaded"
    case "downloading":
      if let progress = row["progress"] as? NSNumber {
        return "Downloading \(Int((progress.doubleValue * 100).rounded()))%"
      }
      return "Downloading"
    default: return string(row, "status")
    }
  }

  static func detail(_ row: [String: Any]) -> String {
    var parts: [String] = []
    if row["size_bytes"] is NSNumber { parts.append(localBytes(row["size_bytes"])) }
    if let context = row["context"] as? Int { parts.append("context cap \(context.formatted())") }
    let nodes = row["nodes"] as? [String] ?? []
    if !nodes.isEmpty { parts.append("on " + nodes.joined(separator: ", ")) }
    return parts.joined(separator: " · ")
  }

  static func message(running: Int, all: [[String: Any]]) -> String {
    if running > 0 { return "exo models found. Choose a running model, then run the tool check. No model prompt was sent." }
    if all.contains(where: { string($0, "status") == "downloaded" }) {
      return "No model is running in exo. Start a downloaded model below, then run the tool check."
    }
    if all.isEmpty { return "exo has no downloaded models yet. Download one in exo, then check again." }
    return "exo is still downloading. Check again when a download finishes."
  }
}

struct AppleContextLabel: View {
  let status: [String: Any]

  var body: some View {
    if let context = status["context"] as? Int, let source = status["context_source"] as? String {
      Text("Context: \(context.formatted()) tokens · " + source)
        .font(.caption).foregroundStyle(.secondary)
    }
  }
}

struct AppleLocalModelPanel: View {
  @EnvironmentObject var app: Workspace
  let project: String
  var active = true
  let onUse: () -> Void
  @State private var status: [String: Any] = [:]
  @State private var checking = false
  @State private var failure = ""
  @State private var checkedNote = ""
  /// A click during an in-flight check still reports when that check finishes.
  @State private var announceResult = false
  @State private var appleHarness = ""

  private var available: Bool { flag(status, "available") }
  private var utility: Bool { flag(status, "utility_enabled") }
  /// A local server job stays up while Ollama or LM Studio is running. It must not block Apple.
  private var agentBusy: Bool {
    app.jobs.contains {
      string($0, "kind") != "local"
        && ["running", "needs_approval", "queued", "cancelling"].contains(string($0, "status"))
    }
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack(spacing: 8) {
        AppleDeviceMark().fill(.primary).frame(width: 22, height: 22)
          .accessibilityHidden(true)
        Text("Apple on-device model").font(.headline)
        Spacer()
        Button(checking ? "Checking…" : "Check availability") { Task { await refresh(announce: true) } }
          .disabled(checking)
      }
      Text(string(status, "guidance", "Requires macOS 26 or later and Apple Intelligence on a supported Mac."))
        .font(.callout).foregroundStyle(.secondary)
      AppleContextLabel(status: status)
      if !checkedNote.isEmpty {
        Text(checkedNote).font(.callout).textSelection(.enabled)
          .accessibilityIdentifier("local.appleStatus")
      }
      if !failure.isEmpty { Text(failure).font(.caption).foregroundStyle(.orange).textSelection(.enabled) }
      if !app.appleProjectHarnesses.isEmpty {
        Picker("Harness:", selection: Binding(get: { app.appleHarnessChoice(appleHarness) }, set: { appleHarness = $0 })) {
          Text("Silicon Harness").tag("silicon")
          ForEach(app.appleProjectHarnesses, id: \.projectRowID) { row in
            Text(string(row, "name", string(row, "id")) + " · This project").tag(string(row, "id"))
          }
        }
        .pickerStyle(.menu).fixedSize().disabled(checking)
        .accessibilityIdentifier("local.apple.harnessPicker")
      }
      HStack {
        if let url = URL(string: string(status, "docs_url")), url.scheme == "https" {
          Link("Apple setup guide", destination: url).font(.caption)
        }
        Spacer()
        Button("Use for chat") { use(development: false) }.disabled(checking)
        Button("Use with Silicon Harness") { use(development: true) }
          .buttonStyle(BrandButtonStyle()).disabled(checking)
      }
      DisclosureGroup("Apple model settings") {
        Text("Silicon Harness uses your project’s file permissions for focused repository edits and checks.")
          .font(.caption).foregroundStyle(.secondary)
        Toggle("Use for optional summaries and utility tasks", isOn: Binding(get: { utility }, set: { enabled in
          app.perform {
            let result = try await app.engine.call("local.apple.utility", ["enabled": enabled]) as? [String: Any] ?? [:]
            status["utility_enabled"] = result["utility_enabled"] as? Bool == true
          }
        })).disabled(checking || (!available && !utility))
      }
    }.padding(16).brandSurface()
      .accessibilityIdentifier("local.appleModel")
      .task(id: String(active) + "\n" + String(app.connected)) {
        if appleHarness.isEmpty { appleHarness = LocalAISetupMemory.appleHarness(project: project) }
        if active && app.connected { await refresh(announce: false) }
      }
  }

  private func use(development: Bool) {
    if let reason = useBlocker() {
      failure = reason
      return
    }
    let chosen = app.appleHarnessChoice(appleHarness)
    app.chooseAppleModel(development: development, codingHarness: chosen)
    if development { LocalAISetupMemory.saveAppleHarness(chosen, project: project) }
    app.notice = development
      ? "Using Apple's on-device model for development."
      : "Using Apple's on-device model for chat."
    failure = ""
    onUse()
  }

  private func useBlocker() -> String? {
    if !app.connected {
      return "The local engine is not running. Open a project, then check again."
    }
    if status.isEmpty {
      return "Check availability first, then choose chat or development."
    }
    if !available {
      return string(status, "guidance", "Apple's on-device model is not available on this Mac.")
    }
    if project.isEmpty || project != app.projectID {
      return "Open a project before using Apple's on-device model."
    }
    if app.openingProject {
      return "Wait until the project finishes opening, then try again."
    }
    if agentBusy {
      return "Finish the current run, then use Apple's on-device model."
    }
    return nil
  }

  private func refresh(announce: Bool) async {
    if announce { announceResult = true }
    guard !checking else { return }
    if !app.connected {
      let message = "The local engine is not running. Open a project, then check again."
      failure = message
      if announceResult {
        checkedNote = message
        announceResult = false
      }
      return
    }
    checking = true
    defer { checking = false }
    do {
      let result = try await app.engine.call("local.apple.status") as? [String: Any] ?? [:]
      guard !Task.isCancelled else { return }
      status = result
      failure = ""
      guard announceResult else { return }
      announceResult = false
      let time = Date.now.formatted(date: .omitted, time: .standard)
      checkedNote = flag(result, "available")
        ? "Checked at \(time). Apple's on-device model is ready."
        : "Checked at \(time). " + string(result, "guidance", "Apple's on-device model is not available on this Mac.")
    } catch {
      if !Task.isCancelled {
        failure = error.localizedDescription
        if announceResult {
          checkedNote = failure
          announceResult = false
        }
      }
    }
  }
}

/// JSON booleans arrive as Bool. NSNumber is accepted so a bridge flag cannot leave the buttons inert.
private func flag(_ row: [String: Any], _ key: String) -> Bool {
  if let value = row[key] as? Bool { return value }
  if let value = row[key] as? NSNumber { return value.boolValue }
  return false
}
