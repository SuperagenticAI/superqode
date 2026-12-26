import AppKit
import SwiftUI

@MainActor final class HarnessStudioLibrary: ObservableObject {
  @Published var text = "" { didSet { if text != oldValue { invalidate() } } }
  @Published var name = "my-harness" { didSet { if name != oldValue { expectedFileDigest = ""; invalidate() } } }
  @Published var source = "definition" { didSet { if source != oldValue { invalidate() } } }
  @Published var provider = "openai" { didSet { if provider != oldValue { invalidate() } } }
  @Published var model = "" { didSet { if model != oldValue { invalidate() } } }
  @Published var localEngine = "ollama" { didSet { if localEngine != oldValue { invalidate() } } }
  @Published var review: [String: Any] = [:]
  @Published var catalog: [[String: Any]] = []
  @Published var evidence: [[String: Any]] = []
  @Published var inspectedCheck: String?
  @Published var busy = false
  @Published var failure = ""
  @Published var message = ""
  @Published private(set) var project = ""
  @Published private(set) var expectedFileDigest = ""
  private var generation = 0
  private var drafts: [String: [String: String]] = [:]
  var editVersion: Int { generation }

  var route: [String: Any] {
    source == "local" ? ["source": source, "engine": localEngine, "model": model]
      : source == "provider" ? ["source": source, "provider": provider, "model": model] : ["source": source]
  }
  func invalidate() { generation += 1; review = [:]; message = ""; busy = false }
  func enter(_ identity: String) {
    guard identity != project else { return }
    if !project.isEmpty { drafts[project] = ["text": text, "name": name, "source": source, "provider": provider, "model": model, "engine": localEngine, "file": expectedFileDigest] }
    invalidate(); project = identity; busy = false; failure = ""; catalog = []; evidence = []; inspectedCheck = nil
    let draft = drafts[identity] ?? [:]
    text = draft["text"] ?? ""; name = draft["name"] ?? "my-harness"
    source = draft["source"] ?? "definition"; provider = draft["provider"] ?? "openai"
    model = draft["model"] ?? ""; localEngine = draft["engine"] ?? "ollama"; expectedFileDigest = draft["file"] ?? ""
  }
  @discardableResult func load(engine: Engine, reference: String = "core", revision: String = "", savedName: String = "") async -> Bool {
    invalidate(); let token = generation; let identity = project
    busy = true; failure = ""
    defer { if generation == token { busy = false } }
    do {
      var params: [String: Any] = ["project": identity, "reference": reference]
      if !revision.isEmpty { params["revision"] = revision; params["name"] = savedName }
      let result = try await engine.call("studio.open", params) as? [String: Any] ?? [:]
      guard generation == token, project == identity, !Task.isCancelled else { return false }
      text = string(result, "yaml"); name = string(result, "name")
      expectedFileDigest = string(result, "expected_file_digest")
      let selected = result["route"] as? [String: Any] ?? [:]
      source = string(selected, "source", "definition"); provider = string(selected, "provider", "openai")
      model = string(selected, "model"); localEngine = string(selected, "engine", "ollama")
      busy = false; review = [:]; message = revision.isEmpty ? "Preset loaded into the draft." : "Revision loaded. Validate and save to update the project definition."
    } catch { if generation == token, !Task.isCancelled { failure = error.localizedDescription }; return false }
    return true
  }
  func validate(engine: Engine) async {
    invalidate(); let token = generation; let identity = project
    busy = true; failure = ""
    defer { if generation == token { busy = false } }
    do {
      let result = try await engine.call("studio.inspect", ["project": identity, "name": name, "yaml": text, "route": route]) as? [String: Any] ?? [:]
      guard generation == token, project == identity, !Task.isCancelled else { return }
      text = string(result, "yaml"); review = result; busy = false
      message = "Definition validated without model calls. Review routes and capabilities before saving or checking."
    } catch { if generation == token, !Task.isCancelled { failure = error.localizedDescription } }
  }
  @discardableResult func save(engine: Engine, reason: String) async throws -> Bool {
    let identity = project; let token = generation
    let result = try await engine.call("studio.save", ["project": identity, "review": string(review, "review"), "digest": string(review, "digest"), "reason": reason, "expected_file_digest": expectedFileDigest]) as? [String: Any] ?? [:]
    guard project == identity, generation == token else { return false }
    expectedFileDigest = string(result, "digest"); review = [:]
    message = "Revision saved. Selecting or evaluating it is a separate action."
    await refresh(engine: engine)
    return project == identity && generation == token
  }
  func refresh(engine: Engine) async {
    let identity = project
    do {
      let rows = try await engine.call("studio.list", ["project": identity]) as? [[String: Any]] ?? []
      try Task.checkCancellation()
      let checks = try await engine.call("studio.evidence", ["project": identity]) as? [[String: Any]] ?? []
      guard project == identity, !Task.isCancelled else { return }
      if !NSArray(array: catalog).isEqual(to: rows) { catalog = rows }
      if !NSArray(array: evidence).isEqual(to: checks) { evidence = checks }
    } catch { if project == identity, !Task.isCancelled { failure = error.localizedDescription } }
  }
}

struct HarnessStudioView: View {
  @EnvironmentObject var app: Workspace
  @ObservedObject var library: HarnessStudioLibrary
  var active = true
  @State private var narrowEditor = false
  @State private var showModel = false
  @State private var tab = "Start"
  @State private var inspecting = ""
  @State private var inspectYAML = ""
  @State private var pendingPreset = ""
  @State private var pendingRevision = ""
  @State private var pendingName = ""
  @State private var pendingProject = ""
  @State private var trySample = false
  @State private var confirmPreset = false
  private static let starters = [
    ("core", "Core", "hammer", "Read, write, edit and run commands with a small tool set."),
    ("workbench", "WorkBench", "wrench.and.screwdriver", "Search across a repository, apply patches and use MCP tools."),
    ("pipy", "PiPy", "arrow.triangle.branch", "Steer a running task and branch a session to try another approach."),
    ("rlm", "RLM", "square.stack.3d.up", "Break large investigations into recursive subtasks.")
  ]
  @State private var preset = "core"
  @State private var reason = ""
  @State private var checkSheet = false
  @State private var siliconSheet = false
  @State private var availableModels: [String] = []
  @State private var serverFailure = ""
  @State private var serverGeneration = 0
  private var inspection: [String: Any] { library.review["inspection"] as? [String: Any] ?? [:] }
  private var idle: Bool { !app.anyActive && !app.busy && !library.busy }

  private static let studioTabs: [(id: String, title: String, icon: String)] = [
    ("Start", "Start", "sparkles"),
    ("Definition", "Editor", "doc.text"),
    ("Revisions", "Revisions", "clock.arrow.circlepath"),
    ("Evidence", "Evidence", "checkmark.shield"),
  ]

  private func tabBadgeCount(_ id: String) -> Int {
    if id == "Revisions" { return library.catalog.count }
    if id == "Evidence" { return library.evidence.count }
    return 0
  }

  private var studioNavigationBar: some View {
    HStack(spacing: 8) {
      HStack(spacing: 6) {
        ForEach(Self.studioTabs, id: \.id) { item in
          let selected = tab == item.id
          let count = tabBadgeCount(item.id)
          nativeButton("harness.studio.tab." + item.id, action: { tab = item.id }, padded: false, title: item.title) {
            HStack(spacing: 6) {
              Image(systemName: item.icon)
                .font(.system(size: 15, weight: .semibold))
              Text(item.title)
                .font(.system(size: 15, weight: selected ? .semibold : .medium))
              if count > 0 {
                Text("\(count)")
                  .font(.system(size: 13, weight: .semibold).monospacedDigit())
                  .padding(.horizontal, 6)
                  .padding(.vertical, 1.5)
                  .background(
                    selected ? Color.qAccent.opacity(0.22) : Color.primary.opacity(0.08),
                    in: Capsule()
                  )
              }
            }
            .foregroundStyle(Color.primary)
            .padding(.horizontal, 13)
            .padding(.vertical, 10)
            .background(
              selected ? Color.qAccent.opacity(0.14) : Color.clear,
              in: RoundedRectangle(cornerRadius: 8)
            )
            .overlay(
              RoundedRectangle(cornerRadius: 8)
                .strokeBorder(selected ? Color.qAccent.opacity(0.35) : Color.clear, lineWidth: 1)
            )
          }
          .accessibilityAddTraits(selected ? .isSelected : [])
        }
      }
      .padding(4)
      .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 10))

    }
  }

  private func choosePreset(_ id: String, revision: String = "", name: String = "", sample: Bool = false) {
    trySample = sample
    pendingPreset = id
    pendingRevision = revision
    pendingName = name
    pendingProject = app.projectID
    if library.text.isEmpty { loadPreset() } else { confirmPreset = true }
  }

  private func loadPreset() {
    guard active, pendingProject == app.projectID, pendingProject == library.project else { return }
    let sample = trySample
    let ref = pendingPreset
    let revision = pendingRevision
    let name = pendingName
    if ref == "import-file" { importYAML(); return }
    let project = app.projectID
    Task {
      guard project == library.project else { return }
      guard await library.load(engine: app.engine, reference: ref, revision: revision, savedName: name) else { return }
      guard active, project == app.projectID, library.failure.isEmpty else { return }
      if revision.isEmpty { preset = ref }
      reason = ""
      tab = "Definition"
      if sample {
        await library.validate(engine: app.engine)
        guard active, project == app.projectID, tab == "Definition", !library.review.isEmpty else { return }
        if !idle {
          library.message = "Sample prepared. Wait for the current task to finish, then choose Try on sample."
        } else if inspection["ok"] as? Bool == true {
          checkSheet = true
        } else {
          library.message = "Review the model and tools, then validate again to prepare a sample."
          if narrowEditor { showModel = true }
        }
      }
    }
  }

  private var start: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        if !library.text.isEmpty {
          HStack {
            VStack(alignment: .leading) {
              Text("Current draft").foregroundStyle(.secondary)
              Text(library.name).font(.headline).lineLimit(1)
            }
            Spacer()
            Button("Continue editing") { tab = "Definition" }.buttonStyle(BrandButtonStyle())
          }.padding(16).brandSurface()
        }
        Text("Choose a starting point").font(.title2.bold())
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 14), count: 2), spacing: 14) {
          ForEach(Self.starters, id: \.0) { item in
            VStack(alignment: .leading, spacing: 10) {
              Label(item.1, systemImage: item.2).font(.title2.weight(.semibold))
              Text(item.3).font(.system(size: 15)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true).frame(minHeight: 48, alignment: .top)
              Spacer(minLength: 0)
              FactoryActionRow {
                Button("Inspect") { inspecting = item.0 }
                  .buttonStyle(.bordered).accessibilityLabel("Inspect " + item.1)
                  .popover(isPresented: Binding(get: { inspecting == item.0 }, set: { if !$0 { inspecting = "" } })) {
                    VStack(alignment: .leading, spacing: 10) {
                      Text(item.1 + " · Preset").font(.title2.bold())
                      Text("Review the tools and model defaults. Create a draft to validate this route and try it on disposable files.")
                        .foregroundStyle(.secondary)
                      ScrollView([.vertical, .horizontal]) {
                        Text(inspectYAML).font(.body.monospaced()).textSelection(.enabled)
                      }
                      HStack {
                        Button("Create draft") { inspecting = ""; choosePreset(item.0) }
                        Button("Try on sample…") { inspecting = ""; choosePreset(item.0, sample: true) }
                          .buttonStyle(BrandButtonStyle())
                          .accessibilityIdentifier("studio.sample." + item.0)
                          .disabled(!idle)
                      }
                    }.padding(18).frame(width: 480, height: 410)
                      .task(id: app.projectID + item.0) {
                        inspectYAML = "Loading…"
                        do {
                          let answer = try await app.engine.call("studio.open", [
                            "project": app.projectID, "reference": item.0
                          ]) as? [String: Any] ?? [:]
                          if !Task.isCancelled && inspecting == item.0 { inspectYAML = string(answer, "yaml") }
                        } catch { if !Task.isCancelled { inspectYAML = error.localizedDescription } }
                      }
                  }
                Button("Start with " + item.1) { choosePreset(item.0) }
                  .buttonStyle(BrandButtonStyle())
                  .accessibilityIdentifier("studio.start." + item.0)
              }.controlSize(.large).disabled(library.busy)
            }.padding(16).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading).brandSurface()
          }
        }
        Text("Opening a preset makes a draft. Validation checks its configuration without sending a model prompt.")
          .foregroundStyle(.secondary)
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 165))]) {
          Button("All presets") { tab = "Definition" }
          Button("Import YAML…") { choosePreset("import-file") }
          Button("Create harness…") { app.section = "Super Agent" }
          Button("Saved revisions") { tab = "Revisions" }
          Button("Open Factory Studio") { app.section = "Factory Studio" }
        }.buttonStyle(.bordered).controlSize(.large).disabled(library.busy)
      }.padding(4)
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      PageTitle(eyebrow: "SuperQode", title: "Harness Studio",
        subtitle: "Choose how your agent works, check its tools and save a reusable revision.")
      ScrollView(.horizontal) { studioNavigationBar }
        .fixedSize(horizontal: false, vertical: true)
      if !library.failure.isEmpty { Text(library.failure).foregroundStyle(.orange).textSelection(.enabled) }
      if !library.message.isEmpty { Text(library.message).font(.callout).foregroundStyle(.secondary) }
      if tab == "Definition" && (preset == "codegem" || app.harness == "codegem") {
        DisclosureGroup("CodeGem connection") { CodeGemAPIView().environmentObject(app) }
      }
      if tab == "Start" { start }
      else if tab == "Definition" { definition }
      else if tab == "Revisions" { revisions }
      else { evidence }
    }.padding(narrowEditor ? 14 : 28)
      .background(GeometryReader { geometry in
        Color.clear.onAppear { narrowEditor = geometry.size.width < 810 }
          .onChange(of: geometry.size.width) { _, width in narrowEditor = width < 810 }
      })
      .alert("Replace the current draft?", isPresented: $confirmPreset) {
        Button("Cancel", role: .cancel) {}
        Button("Replace draft", role: .destructive) { loadPreset() }
      } message: { Text("Unsaved edits will be lost. Saved revisions stay available.") }
      .onChange(of: app.projectID) { _, _ in
        confirmPreset = false
        inspecting = ""
        inspectYAML = ""
        reason = ""
        checkSheet = false
        showModel = false
        siliconSheet = false
        pendingProject = ""
        tab = "Start"
      }
      .onChange(of: active) { _, visible in
        if !visible {
          if checkSheet { checkSheet = false }
          if siliconSheet { siliconSheet = false }
          library.inspectedCheck = nil
        }
      }
      .task(id: app.projectID + "\n" + String(active)) {
        guard active else { return }
        library.enter(app.projectID)
        guard !app.projectID.isEmpty else { return }
        if library.inspectedCheck != nil { tab = "Evidence" }
        if !library.text.isEmpty && tab == "Start" { tab = "Definition" }
        await library.refresh(engine: app.engine)
      }
      .centeredDialog(isPresented: $checkSheet, title: "Review harness check", onDismiss: { Task { await library.refresh(engine: app.engine) } }) {
        HarnessStudioCheckView(project: library.project, review: library.review).environmentObject(app)
      }
      .centeredDialog(isPresented: $siliconSheet, title: "Silicon options") {
        SiliconOptionsView(project: library.project, name: library.name, yaml: library.text, onApply: { edited in
          library.text = edited
          library.message = "Silicon options applied to the draft. Validate and save a revision to keep them."
        }).environmentObject(app)
      }
      .centeredDialog(isPresented: Binding(get: { library.inspectedCheck != nil }, set: { if !$0 { library.inspectedCheck = nil } }), title: "Harness check evidence", onDismiss: { Task { await library.refresh(engine: app.engine) } }) {
        if let job = library.inspectedCheck { HarnessStudioEvidenceView(job: job).environmentObject(app) }
      }
  }

  private var definition: some View {
    HSplitView {
      VStack(alignment: .leading, spacing: 12) {
        if narrowEditor {
          Button("Model and validation details…") { showModel = true }
            .popover(isPresented: $showModel) { modelDetails.frame(width: 360, height: 450).padding(12) }
        }
        HStack {
          CatalogPopup(label: "Start from", options: app.pickerHarnesses.filter {
            string($0, "desktop_kind").isEmpty
          }.map { CatalogPopupOption(id: string($0, "id"), title: app.harnessPickerTitle($0)) }, selection: $preset)
            .frame(width: 210)
          Button("Load") { choosePreset(preset) }.disabled(library.busy)
          Button("Import…") { choosePreset("import-file") }.disabled(library.busy)
        }
        TextField("Harness name", text: $library.name).controlSize(.large).textFieldStyle(.roundedBorder)
        SourceEditor(text: $library.text, path: library.name + ".yaml", editable: true,
          documentID: "harness-studio:" + app.projectID, active: active)
          .brandSurface()
        Text("Validate, then enter a reason to save. Unsaved drafts last for this session.").font(.callout).foregroundStyle(.secondary)
        WritingField("Reason for this revision", text: $reason, size: .note)
        ScrollView(.horizontal) { HStack {
          Button("Validate definition") { Task { await library.validate(engine: app.engine) } }.buttonStyle(.bordered).disabled(library.busy || library.text.isEmpty || library.source == "agent")
          Button("Save revision") { save() }.buttonStyle(BrandButtonStyle()).disabled(!idle || library.review.isEmpty || reason.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          Button("Try on sample…") { checkSheet = true }.disabled(!idle || library.review.isEmpty || inspection["ok"] as? Bool != true)
          if library.busy { ProgressView().controlSize(.small) }
        }
        }.fixedSize(horizontal: false, vertical: true)
      }.controlSize(.large).frame(minWidth: 400).padding(.trailing, narrowEditor ? 0 : 16)
      if !narrowEditor { modelDetails }
    }
  }

  private var modelDetails: some View {
      ScrollView {
        VStack(alignment: .leading, spacing: 16) {
          Text("Model source").font(.title3.bold())
          CatalogPopup(label: "Source", options: [
            CatalogPopupOption(id: "definition", title: "From definition"),
            CatalogPopupOption(id: "local", title: "Local server"),
            CatalogPopupOption(id: "provider", title: "Provider configuration"),
            CatalogPopupOption(id: "agent", title: "Agent-owned"),
          ], selection: $library.source, placeholder: "Choose a source")
          if library.source == "local" {
            Picker("Runtime", selection: $library.localEngine) {
              Text("Ollama").tag("ollama"); Text("LM Studio").tag("lmstudio"); Text("MLX").tag("mlx"); Text("DwarfStar").tag("ds4"); Text("llama.cpp").tag("llama.cpp")
            }.controlSize(.large).onChange(of: library.localEngine) { _, _ in availableModels = []; serverFailure = "" }
            HStack {
              TextField("Served model ID", text: $library.model).textFieldStyle(.roundedBorder).controlSize(.large)
              Button("Load models") { loadModels() }
            }
            if !availableModels.isEmpty {
              CatalogPopup(label: "Available models", options: availableModels.map {
                CatalogPopupOption(id: $0, title: $0)
              }, selection: $library.model, placeholder: "Choose a model")
            }
            if !serverFailure.isEmpty { Text(serverFailure).font(.callout).foregroundStyle(.orange) }
            Button("Open Local AI") { app.section = "Models" }
          } else if library.source == "provider" {
            CatalogPopup(label: "Provider", options: app.providers.map {
              CatalogPopupOption(id: string($0, "id"), title: string($0, "name"))
            }, selection: $library.provider, placeholder: "Choose a provider")
            TextField("Model ID", text: $library.model).textFieldStyle(.roundedBorder).controlSize(.large)
            Button("Provider credentials…") { app.openConnections("source:key") }
          } else if library.source == "agent" {
            Text("Configure the agent’s model through its connection and advertised controls.").font(.callout).foregroundStyle(.secondary)
            Button("Open agent connections") { app.openConnections() }
          }
          if isSiliconDraft(library.text) {
            Divider(); Text("Silicon options").font(.headline)
            Text("Turn on MCP, Monty Code Mode or Apple Container checks without editing the YAML by hand.")
              .font(.callout).foregroundStyle(.secondary)
            Button("Silicon options…") { siliconSheet = true }
              .disabled(library.busy || library.text.isEmpty)
              .help("Edit Silicon settings in this draft. You review the changes before they are applied.")
          }
          if !library.review.isEmpty {
            Divider(); Text("Validation & routes").font(.headline)
            let capabilities = inspection["capabilities"] as? [String: Any] ?? [:]
            HStack { Pill(title: string(library.review, "backend")); Pill(title: string(capabilities, "availability", "unknown")) }
            ForEach(Array((library.review["routes"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { _, row in
              VStack(alignment: .leading, spacing: 3) { Text(string(row, "role")).font(.callout.bold()); Text(string(row, "model")).font(.callout.monospaced()).textSelection(.enabled) }
            }
            let selected = library.review["route"] as? [String: Any] ?? [:]
            if !string(selected, "endpoint").isEmpty { Text(string(selected, "endpoint")).font(.callout.monospaced()).textSelection(.enabled) }
            Text("Tools: " + (library.review["tools"] as? [String] ?? []).joined(separator: ", ")).font(.callout)
            if let count = library.review["apple_tool_count"] as? Int {
              Text("Apple tool budget · \(count) of 5").font(.callout).foregroundStyle(.secondary)
            }
            DisclosureGroup("Execution policy") { CodeBlock(text: pretty(library.review["policy"] ?? [:])) }
            ForEach(library.review["warnings"] as? [String] ?? [], id: \.self) { Text($0).font(.callout).foregroundStyle(.orange) }
            Text("Definition digest: " + String(string(library.review, "digest").prefix(12))).font(.callout.monospaced())
          } else { Text("Validate to inspect the resolved model route, execution policy and backend capabilities. Validation sends no prompts.").font(.callout).foregroundStyle(.secondary) }
        }.padding(.leading, 16)
      }.frame(minWidth: 260, idealWidth: 320, maxWidth: 400)
  }

  private var revisions: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack { Text("Immutable definition snapshots").font(.headline); Spacer(); Button("Refresh") { Task { await library.refresh(engine: app.engine) } } }
      ScrollView {
        VStack(alignment: .leading, spacing: 14) {
          if library.catalog.isEmpty { Text("Save a revision from the Definition tab to begin its history.").foregroundStyle(.secondary) }
          ForEach(library.catalog, id: \.projectRowID) { harness in
            Text(string(harness, "id")).font(.headline)
            ForEach(harness["revisions"] as? [[String: Any]] ?? [], id: \.projectRowID) { version in
              VStack(alignment: .leading, spacing: 10) {
                HStack {
                  Text(String(string(version, "id").prefix(12))).font(.callout.monospaced())
                  if version["current"] as? Bool == true { Pill(title: "Project definition") }
                  if version["intact"] as? Bool != true { Pill(title: "Changed / unavailable") }
                  Spacer()
                  if let time = version["created"] as? Double { Text(Date(timeIntervalSince1970: time), style: .date).font(.callout) }
                }
                Text(string(version, "reason")).font(.callout)
                HStack {
                  Button("Load into draft") {
                    choosePreset("core", revision: string(version, "id"), name: string(harness, "id"))
                  }
                  Button("Use this revision") { use(version, name: string(harness, "id"), evaluate: false) }
                  Button("Evaluate…") { use(version, name: string(harness, "id"), evaluate: true) }
                }.disabled(!idle || version["intact"] as? Bool != true)
              }.padding(14).brandSurface()
            }
          }
        }
      }
    }
  }
  private var evidence: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack { Text("Checks tied to a definition digest").font(.headline); Spacer(); Button("Refresh") { Task { await library.refresh(engine: app.engine) } } }
      Text("A reduced-profile check measures the selected backend/model’s read/edit path. Full harness evaluation and adoption use separate evidence.").font(.callout).foregroundStyle(.secondary)
      ScrollView {
        VStack(spacing: 12) {
          if library.evidence.isEmpty { Text("Validate a definition, then prepare a read or edit check.").foregroundStyle(.secondary) }
          ForEach(library.evidence, id: \.projectRowID) { row in
            let result = row["result"] as? [String: Any] ?? [:]
            let summary = result["summary"] as? [String: Any] ?? [:]
            HStack {
              VStack(alignment: .leading, spacing: 5) {
                Text(string(row, "title")).font(.headline)
                Text("Definition " + String(string(row, "source_digest").prefix(12))).font(.callout.monospaced())
                if let count = summary["attempts"] as? Int { Text("\(summary["passed"] as? Int ?? 0)/\(count) checks passed · includes failed attempts").font(.callout) }
              }
              Spacer()
              Pill(title: string(row, "status"))
              Button("Inspect") { library.inspectedCheck = string(row, "id") }
              Button("View trace", systemImage: "waveform.path") {
                app.openSessionTrace(string(row, "id"), source: .checks)
              }.accessibilityIdentifier("studio.supertrace." + string(row, "id"))
            }.padding(16).brandSurface()
          }
        }
      }
    }
  }

  private func save() {
    library.busy = true
    let project = app.projectID; let version = library.editVersion
    Task {
      defer { if library.project == project, library.editVersion == version { library.busy = false } }
      do {
        guard try await library.save(engine: app.engine, reason: reason) else { return }
        guard app.projectID == project, library.editVersion == version else { return }
        let definitions = try await app.engine.call("harnesses.list", ["project": project]) as? [[String: Any]] ?? []
        guard app.projectID == project, library.editVersion == version else { return }
        app.harnesses = definitions + app.harnesses.filter { !string($0, "desktop_kind").isEmpty }
        tab = "Revisions"
      } catch { if library.project == project, library.editVersion == version { library.failure = error.localizedDescription } }
    }
  }
  private func use(_ version: [String: Any], name: String, evaluate: Bool) {
    library.busy = true
    let project = app.projectID; let editVersion = library.editVersion
    Task {
      defer { if library.project == project, library.editVersion == editVersion { library.busy = false } }
      do {
        let result = try await app.engine.call("studio.use", ["project": project, "name": name, "revision": string(version, "id")]) as? [String: Any] ?? [:]
        let definitions = try await app.engine.call("harnesses.list", ["project": project]) as? [[String: Any]] ?? []
        guard app.projectID == project, library.editVersion == editVersion, !app.anyActive else { return }
        app.harnesses = definitions + app.harnesses.filter { !string($0, "desktop_kind").isEmpty }
        app.chooseHarness(string(result, "reference"))
        let route = result["route"] as? [String: Any] ?? [:]
        let provider = string(route, "provider")
        let model = string(route, "model")
        if !provider.isEmpty && !model.isEmpty {
          app.chooseModelRoute(provider, model, preserveHarness: provider == "apple-foundation")
        }
        app.section = evaluate ? "Evaluations" : "Workspace"
        app.notice = "Saved revision selected. No prompt has been sent."
      } catch { if library.project == project, library.editVersion == editVersion { library.failure = error.localizedDescription } }
    }
  }
  private func loadModels() {
    serverGeneration += 1; let generation = serverGeneration
    let engine = library.localEngine; let project = library.project
    Task {
      do {
        let result = try await app.engine.call("local.models.available", ["engine": engine]) as? [String: Any] ?? [:]
        guard serverGeneration == generation, library.localEngine == engine, library.project == project else { return }
        availableModels = result["models"] as? [String] ?? []; serverFailure = ""
      } catch { if serverGeneration == generation, library.localEngine == engine, library.project == project { serverFailure = error.localizedDescription } }
    }
  }
  private func importYAML() {
    let panel = NSOpenPanel(); panel.canChooseDirectories = false; panel.allowsMultipleSelection = false
    if panel.runModal() == .OK, let url = panel.url {
      do {
        let size = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? Int.max
        guard size <= 250_000 else { throw EngineError(message: "Choose a UTF-8 definition smaller than 250 KB.") }
        let bytes = try Data(contentsOf: url)
        guard bytes.count <= 250_000, let text = String(data: bytes, encoding: .utf8) else { throw EngineError(message: "Choose a UTF-8 definition smaller than 250 KB.") }
        library.text = text; library.failure = ""
        library.name = "imported-harness"
        library.source = "definition"
        reason = ""
        tab = "Definition"
      } catch { library.failure = error.localizedDescription }
    }
  }
}

struct HarnessStudioCheckView: View {
  @EnvironmentObject var app: Workspace
  @DialogDismiss private var dismiss
  let project: String
  let review: [String: Any]
  @State private var check = "read"
  @State private var repeats = 1
  @State private var plan: [String: Any] = [:]
  @State private var busy = false
  @State private var failure = ""
  @State private var closed = false
  @State private var command = UUID().uuidString
  @State private var generation = 0
  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      Text("Review a bounded harness check").font(.title2)
      Text("Uses disposable generated files with this backend and model. Source hooks, MCP, delegation, fallbacks and shell are excluded.").foregroundStyle(.secondary)
      Picker("Check", selection: $check) { Text("Read tool roundtrip").tag("read"); Text("Read, edit & syntax check").tag("edit") }.pickerStyle(.segmented).disabled(busy)
      Stepper("Attempts: \(repeats)", value: $repeats, in: 1...5).disabled(busy)
      Button("Prepare check") {
        generation += 1; let token = generation; let selectedCheck = check; let count = repeats
        busy = true; plan = [:]; failure = ""
        Task {
          defer { busy = false }
          do {
            let value = try await app.engine.call("studio.check.prepare", ["project": project, "review": string(review, "review"), "digest": string(review, "digest"), "check": selectedCheck, "repeats": count]) as? [String: Any] ?? [:]
            guard !closed, token == generation, selectedCheck == check, count == repeats else { return }; plan = value
          } catch { failure = error.localizedDescription }
        }
      }.disabled(busy)
      if !plan.isEmpty {
        Text(string(plan, "title")).font(.headline)
        Text(string(plan, "scope")).font(.callout).foregroundStyle(.secondary)
        Text("Definition: " + String(string(plan, "source_digest").prefix(12))).font(.callout.monospaced())
        CodeBlock(text: pretty(plan["route"] ?? [:])).frame(height: 110)
      }
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange) }
      Spacer()
      HStack {
        Button("Cancel") { closed = true; dismiss() }.keyboardShortcut(.cancelAction); Spacer()
        Button("Run reviewed check") {
          busy = true
          Task {
            defer { busy = false }
            do {
              let result = try await app.engine.call("studio.check.start", ["project": project, "plan": string(plan, "plan"), "digest": string(plan, "digest"), "command_id": command]) as? [String: Any] ?? [:]
              guard !closed else { return }; app.notice = "Harness check started. Inspect it in Harness Studio → Evidence. Run " + String(string(result, "id").prefix(8)); dismiss()
            } catch { failure = error.localizedDescription }
          }
        }.buttonStyle(BrandButtonStyle()).disabled(plan.isEmpty || busy || app.projectID != project || app.anyActive)
      }
    }.padding(24).frame(width: 760, height: 560)
      .onChange(of: check) { _, _ in generation += 1; plan = [:]; command = UUID().uuidString }
      .onChange(of: repeats) { _, _ in generation += 1; plan = [:]; command = UUID().uuidString }
      .onDisappear { closed = true }
  }
}

struct HarnessStudioEvidenceView: View {
  @EnvironmentObject var app: Workspace
  let job: String
  @State private var detail: [String: Any] = [:]
  @State private var failure = ""
  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(string(detail, "title", "Harness check")).font(.title2)
      Pill(title: string(detail, "status", "Loading"))
      let result = detail["result"] as? [String: Any] ?? [:]
      let summary = result["summary"] as? [String: Any] ?? [:]
      if let count = summary["attempts"] as? Int {
        Text("\(summary["passed"] as? Int ?? 0)/\(count) attempts passed").font(.headline)
        if let interval = summary["wilson_95"] as? [Double], interval.count == 2 { Text(String(format: "95%% Wilson interval: %.0f–%.0f%% · limited to this check", interval[0]*100, interval[1]*100)).font(.callout).foregroundStyle(.secondary) }
        Text("Input tokens: \((summary["tokens_in"] as? Int).map(String.init) ?? "Unknown") · Output tokens: \((summary["tokens_out"] as? Int).map(String.init) ?? "Unknown")")
          .font(.callout)
      }
      Text(string(result, "note", "Preparing recorded evidence…")).font(.callout).foregroundStyle(.secondary)
      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          ForEach(Array((result["attempts"] as? [[String: Any]] ?? []).enumerated()), id: \.offset) { index, attempt in
            DisclosureGroup("Attempt \(index+1) · \(string(attempt, "status"))") { CodeBlock(text: pretty(attempt)) }
          }
          if result.isEmpty { Text(pretty(detail["events"] ?? [])).font(.callout.monospaced()).textSelection(.enabled) }
        }
      }
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange) }
      HStack { Text("Execution completion and check quality are separate.").font(.callout).foregroundStyle(.secondary); Spacer()
        Button("Cancel check") { app.perform { _ = try await app.engine.call("jobs.cancel", ["id": job]) } }
          .disabled(!["running", "queued", "needs_approval"].contains(string(detail, "status")))
      }
    }.padding(24).frame(width: 840, height: 620)
      .task {
        while !Task.isCancelled {
          do {
            let result = try await app.engine.call("jobs.get", ["id": job]) as? [String: Any] ?? [:]
            guard !Task.isCancelled else { return }; detail = result
            if !["running", "queued", "cancelling", "needs_approval"].contains(string(result, "status")) { return }
            try await Task.sleep(for: .seconds(1))
          } catch is CancellationError { return } catch { failure = error.localizedDescription; return }
        }
      }
  }
}
