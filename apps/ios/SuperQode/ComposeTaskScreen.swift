import SwiftUI
import UIKit
import UniformTypeIdentifiers

private struct StagedAttachment: Identifiable, Equatable {
  let id: String
  let name: String
  let data: Data
  let mime: String
  let kind: String

  var icon: String {
    switch kind {
    case "pdf": return "doc.richtext"
    case "audio": return "waveform"
    case "video": return "film"
    case "image": return "photo"
    default: return "doc.text"
    }
  }

  var sizeLabel: String {
    ByteCountFormatter.string(fromByteCount: Int64(data.count), countStyle: .file)
  }

  static func classify(url: URL) -> (kind: String, mime: String) {
    let ext = url.pathExtension.lowercased()
    let mime = UTType(filenameExtension: ext)?.preferredMIMEType ?? "application/octet-stream"
    switch ext {
    case "pdf": return ("pdf", mime)
    case "mp3", "wav", "m4a", "ogg", "flac", "aac": return ("audio", mime)
    case "mp4", "mov", "webm": return ("video", mime)
    case "png", "jpg", "jpeg", "webp", "gif": return ("image", mime)
    default: return ("document", mime)
    }
  }
}

struct ComposeTaskScreen: View {
  let project: String
  private var parent: String? { draft.parent }
  var superagentID: String? = nil
  var onSubmitted: () -> Void = {}
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  @Environment(\.scenePhase) private var scenePhase
  @State private var activeProject: String
  @State private var draft: LocalDraft
  @State private var submitting = false
  @State private var issue = ""
  @State private var macRefused = false
  @State private var submitted = false
  @State private var startedRun: OpenedRun?
  @State private var discard = false
  @State private var showFiles = false
  @State private var showContext = false
  @State private var showingAttachments = false
  @State private var connections: [RemoteRecord] = []
  @State private var harnessChoice = ""
  @State private var choosingHarness = false
  @State private var showHarnesses = false
  @State private var harnessTab = 0
  @State private var harnessQuery = ""
  @State private var showUnavailableHarnesses = false
  @State private var harnessNotice = ""
  @State private var pushModelForHarnessID: String?
  @State private var showModels = false
  @State private var modelChoices: [RemoteRecord] = []
  @State private var showProjectPicker = false
  @State private var showFileImporter = false
  @State private var stagedAttachments: [StagedAttachment] = []
  @FocusState private var editing: Bool
  init(project: String, parent: String? = nil, restored: LocalDraft? = nil, enqueue: Bool = false, superagentID: String? = nil, onSubmitted: @escaping () -> Void = {}) {
    self.project = project
    self.superagentID = superagentID
    self.onSubmitted = onSubmitted
    let initialProject = restored?.project ?? project
    _activeProject = State(initialValue: initialProject)
    var initial = restored ?? LocalDraft(project: initialProject, parent: parent)
    if restored == nil { initial.enqueue = enqueue; initial.superagentID = superagentID }
    _draft = State(initialValue: initial)
  }
  private var boundEngineer: String? {
    if let selected = draft.superagentID, !selected.isEmpty { return selected }
    guard draft.enqueue != true, let parent,
          let turn = store.jobs.first(where: { $0.id == parent && $0.text("project") == activeProject })
    else { return nil }
    let id = turn.text("superagent_id")
    return id.isEmpty ? nil : id
  }
  private var profiles: [RemoteRecord] { store.profiles.filter { $0.text("project") == activeProject } }
  private var profile: RemoteRecord? { profiles.first { $0.id == draft.profile } ?? profiles.first }
  private var frozen: Bool { draft.attempt != nil || submitted }
  private var wrongMac: Bool { !draft.origin.isEmpty && draft.origin != store.address }
  private var supportedMode: Bool {
    draft.mode == "code" || (draft.mode == "plan" && profile?.flag("enforces_controls") == true)
      || (draft.mode == "chat" && profile?.flag("chat") == true)
  }
  private var supportsGuest: Bool {
    parent == nil && boundEngineer == nil && draft.enqueue != true && profile?.flag("local_only") == false
      && store.features.flag("superagentos_threads") && (draft.images ?? []).isEmpty
      && stagedAttachments.isEmpty && (draft.contextFiles ?? []).isEmpty
  }
  private var canSend: Bool {
    !submitting && store.canMutate && store.permissions.contains("tasks")
      && (draft.guest == nil || (supportsGuest && draft.guest?.complete == true))
      && (draft.enqueue != true || store.permissions.contains("queue")) && !wrongMac && supportedMode
      && !(draft.mode == "chat" && !(draft.contextFiles ?? []).isEmpty) && !draft.profile.isEmpty
      && !draft.prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && draft.prompt.count <= 32000
  }

  @ViewBuilder private var composerContent: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Button("Close") { dismiss() }.disabled(submitting).accessibilityIdentifier("composer.close")
        Spacer()
      }
      ConnectionStatus()
      if !store.reachable { Button("Try again") { Task { await store.refresh() } } }
      if wrongMac { Text("This draft belongs to another Mac. Pair that Mac to submit it.").foregroundStyle(CompanionTheme.warning) }
      if submitted {
        Label("Your task was accepted by the Mac", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
      } else if frozen {
        if !issue.isEmpty { Label(issue, systemImage: "exclamationmark.triangle").font(.subheadline).foregroundStyle(CompanionTheme.warning).textSelection(.enabled) }
        pendingRequestCard
      } else {
        if let parent, let turn = store.jobs.first(where: { $0.id == parent }) {
          Text(turn.text("conversation_title", turn.text("title", "Continue session")))
            .font(.headline).lineLimit(2)
        }
        connectionCard
        if draft.guest == nil, draft.mode == "code", let note = profile?.text("permission_note"), !note.isEmpty {
          Label(note, systemImage: "hand.raised").font(.subheadline).foregroundStyle(.secondary)
        }
        if let agentID = boundEngineer {
          superagentBindingCard(agentID)
        }
        if draft.guest == nil {
          let attachmentCount = (draft.contextFiles?.count ?? 0) + (draft.images?.count ?? 0) + stagedAttachments.count
          DisclosureGroup("Attachments (files, PDF, audio, video, images) · \(attachmentCount)", isExpanded: $showingAttachments) {
            multimodalAttachmentsCard
            contextCard
            MobileImageAttachments(draft: $draft, frozen: frozen || submitting)
          }.font(.subheadline)
        }
        promptField
          .frame(maxWidth: .infinity, maxHeight: .infinity)
          .layoutPriority(1)
        if !store.permissions.contains("tasks") {
          Text("Allow coding tasks when pairing this \(CompanionDevice.name) on the Mac to send work.")
            .font(.caption).foregroundStyle(CompanionTheme.warning)
        }
        if !issue.isEmpty {
          Label(issue, systemImage: "exclamationmark.triangle").font(.caption).foregroundStyle(CompanionTheme.warning).textSelection(.enabled)
        }
      }
    }
    .padding(.horizontal, 16)
    .padding(.top, 4)
    .frame(maxWidth: 760)
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
    .background(CompanionTheme.background)
    .safeAreaInset(edge: .bottom, spacing: 0) {
      if !frozen && !submitted { sendBar }
    }
  }

  var body: some View {
    composerContent
    .navigationTitle(workspaceName.isEmpty ? (draft.enqueue == true ? "Queue a task" : parent == nil ? "New thread" : "Continue conversation") : workspaceName)
      .navigationBarTitleDisplayMode(.inline)
      .toolbar { composerKeyboardSend }
      .interactiveDismissDisabled(submitting)
      .sheet(isPresented: $showHarnesses) { harnessSheet }
      .sheet(isPresented: $showModels) {
        MacModelChoiceSheet(
          choices: modelChoices,
          currentProvider: profile?.text("provider") ?? "",
          currentModel: profile?.text("model") ?? ""
        ) { model in
          showModels = false
          guard let harness = selectedHarness else { return }
          Task { await commitHarness(harness, model: model) }
        }
      }
      .sheet(isPresented: $showProjectPicker) {
        MacWorkspaceBrowserSheet(currentProjectID: activeProject) { pickedID, pickedProfileID in
          showProjectPicker = false
          activeProject = pickedID
          var next = pickedID == draft.project ? draft : LocalDraft(project: pickedID, parent: nil)
          next.prompt = draft.prompt
          next.mode = draft.mode
          next.profile = pickedProfileID
          next.origin = draft.origin
          draft = next
          harnessChoice = ""
          Task {
            await store.refresh()
            if draft.profile.isEmpty { draft.profile = profiles.first?.id ?? "" }
            await loadConnections()
          }
        }
      }
      .sheet(isPresented: $showFiles) { NavigationStack { ContextFilesScreen(profile: draft.profile, initial: draft.contextFiles ?? []) { draft.contextFiles = $0 } } }
      .sheet(isPresented: $showContext) { NavigationStack { ContextPreviewScreen(params: ["profile": .string(draft.profile), "prompt": .string(draft.prompt), "interaction_mode": .string(draft.mode), "context_files": .array((draft.contextFiles ?? []).map(JSONValue.string))]) } }
      .fileImporter(
        isPresented: $showFileImporter,
        allowedContentTypes: [.pdf, .audio, .movie, .mpeg4Movie, .quickTimeMovie, .plainText, .json, .commaSeparatedText, .yaml, .image],
        allowsMultipleSelection: true
      ) { result in
        handleImportedFiles(result)
      }
      .task {
        if activeProject.isEmpty, let first = store.toolProjects.first {
          activeProject = first.id
          var next = LocalDraft(project: first.id, parent: parent)
          next.prompt = draft.prompt
          next.mode = draft.mode
          next.origin = draft.origin
          draft = next
        }
        if draft.profile.isEmpty, parent != nil || (!store.isPreview && profiles.count >= 1) {
          draft.profile = profiles.first?.id ?? ""
        }
        await loadConnections()
      }
      .onChange(of: profiles.map(\.id)) { _, _ in
        guard draft.profile.isEmpty, !store.isPreview, let first = profiles.first else { return }
        draft.profile = first.id
      }
      .navigationDestination(item: $startedRun) { run in
        let key = store.jobs.first(where: { $0.id == run.id })?.sessionKey ?? SessionKey(project: activeProject, conversation: run.id)
        JobScreen(identity: run.id, following: key)
      }
      .task {
        if draft.origin.isEmpty { draft.origin = store.address }
      }
      .task(id: draft) {
        guard !submitted, !submitting, !store.isPreview else { return }
        do {
          try await Task.sleep(for: .milliseconds(350))
          try Task.checkCancellation()
          guard !submitted, !submitting else { return }
          try await store.drafts.save(draft)
        } catch is CancellationError { }
        catch { issue = "Draft could not be saved: " + error.localizedDescription }
      }
      .onDisappear { saveOnExit() }
      .onChange(of: scenePhase) { _, phase in if phase != .active { saveOnExit() } }
      .onChange(of: profile) { _, _ in if !frozen && !supportedMode { draft.mode = "code" } }
      .confirmationDialog("Discard this saved request?", isPresented: $discard, titleVisibility: .visible) {
        Button("Discard draft", role: .destructive) { Task {
          do { try await store.drafts.remove(draft.id); submitted = true; dismiss() }
          catch { issue = error.localizedDescription }
        } }
      } message: { Text("This removes the draft on this \(CompanionDevice.name). It does not cancel a task the Mac may already have accepted. Check Activity before starting another.") }
  }

  private var promptField: some View {
    ZStack(alignment: .topLeading) {
      if draft.prompt.isEmpty {
        Text(parent == nil ? "What would you like to build?" : "What should change next?")
          .foregroundStyle(.secondary)
          .padding(.horizontal, 6)
          .padding(.vertical, 8)
          .allowsHitTesting(false)
      }
      TextEditor(text: $draft.prompt)
        .font(.body)
        .scrollContentBackground(.hidden)
        .focused($editing)
        .disabled(frozen || submitting)
        .accessibilityLabel("Task prompt")
        .accessibilityIdentifier("composer.prompt")
    }
    .padding(12)
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    .background(CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 16))
    .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(Color.primary.opacity(0.12)))
  }

  private var sendBar: some View {
    VStack(spacing: 6) {
      if draft.prompt.count > 28_000 {
        Text("\(draft.prompt.count.formatted()) / 32,000")
          .font(.caption2.monospacedDigit())
          .foregroundStyle(.secondary)
          .frame(maxWidth: .infinity, alignment: .trailing)
      }
      Button {
        beginSend()
      } label: {
        Label(draft.enqueue == true ? "Add to queue" : "Send", systemImage: "arrow.up")
      }
      .buttonStyle(CompanionPrimaryButton())
      .keyboardShortcut(.return, modifiers: .command)
      .accessibilityIdentifier("composer.send")
      .accessibilityLabel(draft.enqueue == true ? "Add to queue" : "Send")
      .disabled(!canSend || submitting)
    }
    .padding(.horizontal, 16)
    .padding(.top, 8)
    .padding(.bottom, 8)
    .background(CompanionTheme.background)
  }

  /// Stays on the keyboard so Send is reachable while the prompt is focused.
  /// The full-width control keeps the `composer.send` identifier the UI tests use.
  private var composerKeyboardSend: some ToolbarContent {
    ToolbarItemGroup(placement: .keyboard) {
      if draft.guest != nil {
        Button("Change VM") { editing = false }.disabled(submitting)
      }
      Button {
        beginSend()
      } label: {
        Label(draft.enqueue == true ? "Add to queue" : "Send", systemImage: "arrow.up.circle.fill")
          .font(.headline)
          .frame(maxWidth: .infinity)
      }
      .buttonStyle(.borderedProminent)
      .disabled(!canSend || submitting)
      .accessibilityIdentifier("composer.send.keyboard")
      .accessibilityLabel(draft.enqueue == true ? "Add to queue from keyboard" : "Send from keyboard")
    }
  }

  private func beginSend() {
    editing = false
    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    Task { await submit() }
  }

  private var workspaceName: String {
    activeProject.isEmpty ? "" : store.projectLabel(activeProject)
  }
  private var isNativeHarness: Bool {
    guard let selected = selectedHarness else { return false }
    return HarnessChoiceGroup.groupID(selected) == "harness"
  }
  private var projectPickerPill: some View {
    Button { showProjectPicker = true } label: {
      HStack(spacing: 8) {
        Image(systemName: "folder.fill").foregroundStyle(CompanionTheme.accent)
        Text(workspaceName.isEmpty ? "Choose or create Mac folder…" : workspaceName)
          .font(.subheadline.weight(.semibold))
          .foregroundStyle(.primary)
          .lineLimit(1)
        Spacer()
        Text(workspaceName.isEmpty ? "Browse" : "Change")
          .font(.caption.weight(.medium))
          .foregroundStyle(CompanionTheme.accent)
        Image(systemName: "chevron.right").font(.caption2).foregroundStyle(.secondary)
      }
      .padding(.horizontal, 12).padding(.vertical, 9)
      .background(CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 12))
      .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(Color.primary.opacity(0.10)))
    }
    .buttonStyle(.plain)
    .disabled(frozen || submitting)
    .accessibilityIdentifier("composer.connection")
  }

  private var harnessPillButton: some View {
    Button {
      harnessNotice = ""
      if let selected = selectedHarness {
        harnessTab = HarnessChoiceGroup.groupID(selected) == "harness" ? 1 : 0
      } else {
        harnessTab = 1
      }
      showHarnesses = true
    } label: {
      HStack(spacing: 6) {
        if let selected = selectedHarness {
          if HarnessChoiceGroup.groupID(selected) == "harness" {
            SuperQodeMark(size: 16)
          } else {
            Text(CompanionVisuals.providerEmoji(selected.id + " " + selected.text("name"))).font(.caption)
          }
          Text(selected.text("name")).font(.subheadline.weight(.medium)).lineLimit(1)
        } else if let profile {
          Text(companionConnectionTitle(profile)).font(.subheadline.weight(.medium)).lineLimit(1)
        } else {
          Text("Choose harness").font(.subheadline.weight(.medium))
        }
        Image(systemName: "chevron.down").font(.caption2).foregroundStyle(.secondary)
      }
      .padding(.horizontal, 11).padding(.vertical, 8)
      .background(CompanionTheme.panel, in: Capsule())
      .overlay(Capsule().strokeBorder(CompanionTheme.accent.opacity(0.30)))
    }
    .buttonStyle(.plain)
    .disabled(frozen || submitting || choosingHarness || connections.isEmpty)
    .accessibilityIdentifier("composer.harness")
  }

  private var modelPillButton: some View {
    let prov = profile?.text("provider") ?? ""
    let mod = profile?.text("model") ?? ""
    let title = (mod.isEmpty || prov == "agent") ? "Choose model" : mod
    return Button {
      Task { await openStandaloneModelPicker() }
    } label: {
      HStack(spacing: 5) {
        Text(CompanionVisuals.providerEmoji(prov)).font(.caption)
        Text(title).font(.subheadline.weight(.medium)).lineLimit(1)
        Image(systemName: "chevron.down").font(.caption2).foregroundStyle(.secondary)
      }
      .padding(.horizontal, 11).padding(.vertical, 8)
      .background(CompanionTheme.panel, in: Capsule())
      .overlay(Capsule().strokeBorder(Color.primary.opacity(0.14)))
    }
    .buttonStyle(.plain)
    .disabled(frozen || submitting || choosingHarness)
    .accessibilityIdentifier("composer.model")
  }

  private var connectionCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      if parent == nil && !store.isPreview {
        projectPickerPill
      }
      if supportsGuest {
        GuestDestinationPicker(project: activeProject, target: $draft.guest, compact: editing && draft.guest?.complete == true)
          .id(activeProject).disabled(frozen || submitting || choosingHarness)
          .onChange(of: draft.guest != nil) { _, enabled in if enabled { draft.mode = "code" } }
      } else if draft.guest != nil {
        Text("This VM is unavailable for this project.").foregroundStyle(CompanionTheme.warning)
        Button("Switch to This Mac") { draft.guest = nil }
      }
      if draft.guest == nil { macConnection }
    }
  }

  @ViewBuilder private var macConnection: some View {
    if !connections.isEmpty || profile != nil {
      HStack(spacing: 8) {
        harnessPillButton
        if isNativeHarness { modelPillButton }
        Spacer(minLength: 0)
        if choosingHarness { ProgressView().controlSize(.small) }
      }
    }
    Picker("Mode", selection: $draft.mode) {
      Text("Code").tag("code")
      Text("Plan").tag("plan").disabled(profile?.flag("enforces_controls") != true)
      Text("Chat").tag("chat").disabled(profile?.flag("chat") != true)
    }.pickerStyle(.segmented).disabled(frozen || submitting)
      .accessibilityIdentifier("composer.mode")
  }

  /// Shows which repository Superagent will receive this task and its memory.
  private func superagentBindingCard(_ agentID: String) -> some View {
    let agent = store.superagents.first { $0.id == agentID }
    return VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 8) {
      Image(systemName: "sparkles")
        .foregroundStyle(CompanionTheme.accent)
      VStack(alignment: .leading, spacing: 1) {
        Text(agent?.text("name", "Superagent") ?? "Superagent")
          .font(.subheadline.weight(.semibold)).lineLimit(1)
        Text(draft.skipAgentMemory == true ? "SpecMem skipped" : agent == nil ? "Memory settings unavailable" : agent?.flag("memory_enabled") == true ? "SpecMem enabled" : "SpecMem off")
          .font(.caption2).foregroundStyle(.secondary)
      }
      Spacer(minLength: 0)
      if !frozen && !submitting {
        Button("Plain session") {
          draft.superagentID = nil
          draft.parent = nil
          draft.skipAgentMemory = nil
        }
          .font(.caption)
          .buttonStyle(.borderless)
          .accessibilityHint("Starts an ordinary session without Superagent memory")
      }
      }
      if agent == nil || agent?.flag("memory_enabled") == true || draft.skipAgentMemory == true {
        Toggle("Skip SpecMem for this task", isOn: Binding(
          get: { draft.skipAgentMemory == true }, set: { draft.skipAgentMemory = $0 }
        )).disabled(frozen || submitting)
        if draft.skipAgentMemory == true {
          Text("The transcript and vendor history are separate.").font(.footnote).foregroundStyle(.secondary)
        }
      }
    }
    .padding(.horizontal, 12).padding(.vertical, 8)
    .background(CompanionTheme.accent.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    .accessibilityIdentifier("composer.superagent")
  }

  private var multimodalAttachmentsCard: some View {
    CompanionCard {
      Label("PDF, audio, video & documents", systemImage: "doc.badge.plus").font(.headline)
      if !stagedAttachments.isEmpty {
        VStack(alignment: .leading, spacing: 6) {
          ForEach(stagedAttachments) { item in
            HStack(spacing: 8) {
              Image(systemName: item.icon).foregroundStyle(CompanionTheme.accent)
              VStack(alignment: .leading, spacing: 1) {
                Text(item.name).font(.caption.weight(.medium)).lineLimit(1)
                Text("\(item.kind.uppercased()) · \(item.sizeLabel)").font(.caption2).foregroundStyle(.secondary)
              }
              Spacer()
              Button {
                stagedAttachments.removeAll { $0.id == item.id }
              } label: {
                Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
              }
              .buttonStyle(.plain)
              .disabled(frozen || submitting)
            }
            .padding(.horizontal, 10).padding(.vertical, 6)
            .background(Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
          }
        }
      }
      Button("Attach PDF, audio, video, or doc") { showFileImporter = true }
        .disabled(frozen || submitting || activeProject.isEmpty || !store.reachable)
        .accessibilityIdentifier("composer.attachMultimodal")
      Text("Uploaded directly to your Mac workspace (.superqode/uploads/) over Tailscale. Up to 25 MB per file, zero cloud.")
        .font(.caption).foregroundStyle(.secondary)
    }
  }

  private func handleImportedFiles(_ result: Result<[URL], Error>) {
    switch result {
    case .failure(let error):
      issue = error.localizedDescription
    case .success(let urls):
      let maxBytes = 25 * 1024 * 1024
      for url in urls {
        let accessed = url.startAccessingSecurityScopedResource()
        defer { if accessed { url.stopAccessingSecurityScopedResource() } }
        do {
          let data = try Data(contentsOf: url)
          if data.isEmpty {
            issue = "\(url.lastPathComponent) is empty."
            continue
          }
          if data.count > maxBytes {
            issue = "\(url.lastPathComponent) exceeds the 25 MB attachment limit."
            continue
          }
          let info = StagedAttachment.classify(url: url)
          let item = StagedAttachment(
            id: UUID().uuidString,
            name: url.lastPathComponent,
            data: data,
            mime: info.mime,
            kind: info.kind
          )
          stagedAttachments.append(item)
        } catch {
          issue = "Could not read \(url.lastPathComponent): \(error.localizedDescription)"
        }
      }
    }
  }

  private var contextCard: some View {
    CompanionCard {
      Label("Reference files", systemImage: "paperclip").font(.headline)
      ForEach(draft.contextFiles ?? [], id: \.self) { path in Text(path).font(.caption.monospaced()).lineLimit(2) }
      Button((draft.contextFiles ?? []).isEmpty ? "Attach project files" : "Change attachments") { showFiles = true }
        .disabled(frozen || submitting || draft.profile.isEmpty || draft.mode == "chat" || !store.reachable || !store.features.flag("context_files"))
      if !(draft.contextFiles ?? []).isEmpty {
        Button("Review prepared context") { showContext = true }.disabled(submitting || draft.profile.isEmpty || draft.prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || draft.mode == "chat" || !store.reachable)
        Button("Remove attachments", role: .destructive) { draft.contextFiles = [] }.disabled(frozen || submitting)
      }
      Text(draft.mode == "chat" ? "Project reference files require Code or Plan. Remove attachments or change mode before sending." : "Choose a connection, then attach up to ten project text files. Credentials and sensitive paths are excluded.").font(.caption).foregroundStyle(.secondary)
    }
  }

  private var pendingRequestCard: some View {
    CompanionCard {
      Label("Your request is saved", systemImage: "arrow.triangle.2.circlepath").font(.headline)
      Text(macRefused
        ? "The Mac answered with an error, so this was not a dropped connection. Check its status, then retry with the same request ID."
        : "The connection may have dropped after the Mac accepted it. Check its status first. A retry uses the same request ID.")
        .font(.subheadline).foregroundStyle(.secondary)
      Button("Check request status") { Task { await reconcile() } }
        .buttonStyle(CompanionPrimaryButton())
        .disabled(submitting || !store.canMutate || !store.features.flag("request_reconciliation") || wrongMac)
      Button("Retry the same request") { Task { await submit() } }.disabled(submitting || !store.canMutate || wrongMac)
      Button("Discard saved draft", role: .destructive) { discard = true }.disabled(submitting)
      if submitting { ProgressView() }
    }
  }

  private var selectedHarness: RemoteRecord? {
    let current = harnessChoice.isEmpty ? profile?.text("harness") ?? "" : harnessChoice
    return connections.first { $0.id == current }
  }

  private var harnessSheet: some View {
    let q = harnessQuery.trimmingCharacters(in: .whitespacesAndNewlines)
    let matching = connections.filter { row in
      q.isEmpty || row.text("name").localizedCaseInsensitiveContains(q)
        || row.id.localizedCaseInsensitiveContains(q)
        || row.text("description").localizedCaseInsensitiveContains(q)
    }
    let isSDK: (RemoteRecord) -> Bool = { row in
      let id = row.id.lowercased()
      let name = row.text("name").lowercased()
      return id.contains("sdk") || name.contains("sdk") || id.contains("adk") || id.contains("pydantic")
    }
    let nativeRows = HarnessChoiceGroup.curated(matching).filter { HarnessChoiceGroup.groupID($0) == "harness" }
    let protocolRows = matching.filter { ["acp", "protocol"].contains(HarnessChoiceGroup.groupID($0)) }
    let sdkRows = matching.filter { HarnessChoiceGroup.groupID($0) != "harness" && !["acp", "protocol"].contains(HarnessChoiceGroup.groupID($0)) && isSDK($0) }
    let cliRows = matching.filter { HarnessChoiceGroup.groupID($0) != "harness" && !["acp", "protocol"].contains(HarnessChoiceGroup.groupID($0)) && !isSDK($0) }
    let readyCLIs = cliRows.filter { HarnessChoiceGroup.readyOnMac($0) }
    let unavailableCLIs = cliRows.filter { !HarnessChoiceGroup.readyOnMac($0) }

    return NavigationStack {
      List {
        Section {
          Picker("Type", selection: $harnessTab) {
            Text("CLIs").tag(0)
            Text("Native").tag(1)
            Text("Protocols").tag(2)
            Text("SDKs").tag(3)
          }
          .pickerStyle(.segmented)
          .listRowBackground(Color.clear)
          .listRowInsets(EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0))
        }
        if !harnessNotice.isEmpty {
          Section {
            Label(harnessNotice, systemImage: "info.circle")
              .font(.caption)
              .foregroundStyle(CompanionTheme.warning)
          }
        }
        if harnessTab == 0 {
          Section {
            if readyCLIs.isEmpty {
              Text("No external CLIs detected as ready on your Mac. Switch to Native to use your API keys or Ollama models.")
                .font(.callout).foregroundStyle(.secondary)
            } else {
              ForEach(readyCLIs) { choice in
                harnessPickerRow(choice, ready: true, native: false)
              }
            }
          } header: {
            Text("Installed CLIs on Mac")
          } footer: {
            Text("Uses an installed CLI that already has a subscription. Sign-in stays on the Mac.")
          }
          if !unavailableCLIs.isEmpty {
            Section {
              DisclosureGroup("Not installed on Mac (\(unavailableCLIs.count))", isExpanded: $showUnavailableHarnesses) {
                ForEach(unavailableCLIs) { choice in
                  harnessPickerRow(choice, ready: false, native: false)
                }
              }
            }
          }
        } else if harnessTab == 1 {
          Section {
            ForEach(nativeRows) { choice in
              harnessPickerRow(choice, ready: HarnessChoiceGroup.readyOnMac(choice), native: true)
            }
          } header: {
            Text("SuperQode Native Harnesses")
          } footer: {
            Text("Workbench is the recommended start and uses a model connected on your Mac. Installed CLIs with a subscription are on the CLIs tab.")
          }
        } else if harnessTab == 2 {
          Section {
            if protocolRows.isEmpty {
              Text("No ACP, A2A, or UHP agents configured on your Mac yet.")
                .font(.callout).foregroundStyle(.secondary)
            } else {
              ForEach(protocolRows) { choice in
                harnessPickerRow(choice, ready: HarnessChoiceGroup.readyOnMac(choice), native: false)
              }
            }
          } header: {
            Text("ACP · A2A · UHP")
          } footer: {
            Text("Coding agents and remote endpoints connected over open agent protocols.")
          }
        } else {
          Section {
            if sdkRows.isEmpty {
              Text("No SDK runtimes configured on your Mac. Install them under Connections → SDKs & Runtimes on your Mac.")
                .font(.callout).foregroundStyle(.secondary)
            } else {
              ForEach(sdkRows) { choice in
                harnessPickerRow(choice, ready: HarnessChoiceGroup.readyOnMac(choice), native: false)
              }
            }
          } header: {
            Text("SDKs & Runtimes (Advanced)")
          } footer: {
            Text("Requires API key and SDK installation on your Mac first.")
          }
        }
      }
      .searchable(text: $harnessQuery, prompt: "Search CLIs or harnesses")
      .navigationTitle("Choose Harness")
      .navigationBarTitleDisplayMode(.inline)
      .navigationDestination(item: $pushModelForHarnessID) { harnessID in
        MacModelChoiceList(
          choices: modelChoices,
          currentProvider: profile?.text("provider") ?? "",
          currentModel: profile?.text("model") ?? ""
        ) { model in
          pushModelForHarnessID = nil
          showHarnesses = false
          if let harness = connections.first(where: { $0.id == harnessID }) {
            Task { await commitHarness(harness, model: model) }
          }
        }
      }
      .toolbar {
        ToolbarItem(placement: .cancellationAction) {
          Button("Close") { showHarnesses = false }
        }
      }
    }
  }

  private func harnessPickerRow(_ choice: RemoteRecord, ready: Bool, native: Bool) -> some View {
    let isSelected = choice.id == (selectedHarness?.id ?? "")
    let subtitleText: String = {
      if !ready { return "Set up on your Mac first" }
      let desc = choice.text("description")
      if !desc.isEmpty { return desc }
      return native ? "SuperQode native · BYOK or local" : "Ready on Mac"
    }()
    return Button {
      guard ready else {
        harnessNotice = "Install or sign in to \(choice.text("name")) on your Mac first."
        return
      }
      harnessNotice = ""
      if native {
        Task { await handleNativePickInSheet(choice) }
      } else {
        showHarnesses = false
        harnessChoice = choice.id
        Task { await commitHarness(choice, model: nil) }
      }
    } label: {
      HStack(spacing: 12) {
        if native {
          SuperQodeMark(size: 24)
        } else {
          Text(CompanionVisuals.providerEmoji(choice.id + " " + choice.text("name"))).font(.title3)
        }
        VStack(alignment: .leading, spacing: 2) {
          HStack(spacing: 6) {
            Text(choice.text("name"))
              .foregroundStyle(ready ? .primary : .secondary)
              .font(.body.weight(isSelected ? .semibold : .regular))
              .lineLimit(1)
            if ready && !native {
              Circle().fill(Color.green).frame(width: 7, height: 7)
            }
            if native && HarnessChoiceGroup.isRecommended(choice) {
              Text("Recommended")
                .font(.caption2.weight(.semibold))
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(CompanionTheme.accent.opacity(0.15), in: Capsule())
                .foregroundStyle(CompanionTheme.accent)
            }
          }
          Text(subtitleText)
            .font(.caption)
            .foregroundStyle(.secondary)
            .lineLimit(2)
        }
        Spacer(minLength: 8)
        if isSelected {
          Image(systemName: "checkmark").foregroundStyle(CompanionTheme.accent).fontWeight(.semibold)
        } else if native && ready {
          Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
        }
      }
      .frame(maxWidth: .infinity, alignment: .leading)
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .accessibilityIdentifier("harness.choice." + choice.id)
  }

  private func loadConnections() async {
    guard let api = store.api, !store.isPreview, !activeProject.isEmpty else { return }
    do {
      connections = try await api.rpc("project.connections", ["project": .string(activeProject)]).array.map { RemoteRecord(raw: $0.object) }
      if harnessChoice.isEmpty { harnessChoice = profile?.text("harness") ?? "" }
    } catch { }
  }

  private func handleNativePickInSheet(_ choice: RemoteRecord) async {
    guard let api = store.api else { return }
    choosingHarness = true
    defer { choosingHarness = false }
    do {
      let models = try await api.rpc("project.models", ["project": .string(activeProject)]).array.map { RemoteRecord(raw: $0.object) }
      if models.isEmpty {
        harnessNotice = "Connect an API provider or Ollama model on your Mac first."
        return
      }
      modelChoices = models
      pushModelForHarnessID = choice.id
    } catch {
      harnessNotice = error.localizedDescription
    }
  }

  private func openStandaloneModelPicker() async {
    guard let api = store.api, !activeProject.isEmpty else { return }
    choosingHarness = true
    defer { choosingHarness = false }
    do {
      let models = try await api.rpc("project.models", ["project": .string(activeProject)]).array.map { RemoteRecord(raw: $0.object) }
      if models.isEmpty {
        issue = "Connect an API provider or Ollama model on your Mac first."
        return
      }
      modelChoices = models
      showModels = true
    } catch { issue = error.localizedDescription }
  }

  private func commitHarness(_ choice: RemoteRecord, model: RemoteRecord?) async {
    guard let api = store.api, !choosingHarness, !activeProject.isEmpty else { return }
    choosingHarness = true
    defer { choosingHarness = false }
    do {
      let provider = model?.text("provider") ?? choice.text("provider", "agent")
      let modelID = model?.text("model") ?? choice.text("model")
      _ = try await api.rpc("project.connection", [
        "project": .string(activeProject), "harness": .string(choice.id),
        "provider": .string(provider), "model": .string(modelID),
      ], key: "connection-" + UUID().uuidString)
      await store.refresh()
      draft.profile = profiles.first?.id ?? draft.profile
      harnessChoice = choice.id
    } catch { issue = error.localizedDescription }
  }

  private func saveOnExit() {
    guard !submitted, !submitting, !store.isPreview else { return }
    let snapshot = draft
    Task { try? await store.drafts.save(snapshot) }
  }
  private func open(_ identity: String) async {
    submitted = true
    onSubmitted()
    try? await store.drafts.remove(draft.id)
    if draft.attempt?.method == "queue.add" { dismiss(); return }
    startedRun = OpenedRun(id: identity)
    await store.refreshActivity()
  }
  private func submit() async {
    guard let api = store.api, store.canMutate, store.permissions.contains("tasks"), !wrongMac, !submitting, !draft.isExperiment, draft.fileEdit == nil else { return }
    guard draft.enqueue != true || store.permissions.contains("queue") else { return }
    guard draft.attempt != nil || supportedMode else { return }
    submitting = true; issue = ""; macRefused = false
    defer { submitting = false }
    if draft.attempt == nil {
      var params: [String: JSONValue] = ["profile": .string(draft.profile), "prompt": .string(draft.prompt), "interaction_mode": .string(draft.mode)]
      if let guest = draft.guest {
        guard supportsGuest else { issue = "Choose an available VM on your Mac."; return }
        do { try guest.add(to: &params, profile: draft.profile) }
        catch { issue = error.localizedDescription; return }
      }
      if draft.enqueue != true, let parent = draft.parent { params["parent_id"] = .string(parent) }
      if let agentID = draft.superagentID, !agentID.isEmpty {
        params["superagent_id"] = .string(agentID)
      }
      if draft.skipAgentMemory == true { params["private_task"] = .bool(true) }
      if let paths = draft.contextFiles, !paths.isEmpty { params["context_files"] = .array(paths.map(JSONValue.string)) }
      do {
        for index in (draft.images ?? []).indices {
          guard let image = draft.images?[index], image.macID == nil else { continue }
          let bytes = try await store.drafts.imageData(draft: draft.id, image: image)
          let result = try await api.rpc("images.upload", ["project": .string(activeProject), "name": .string(image.name), "data": .string(bytes.base64EncodedString())], key: image.id).object
          guard !result.text("id").isEmpty else { throw CompanionError("The Mac did not confirm the image upload.") }
          draft.images?[index].macID = result.text("id")
          try await store.drafts.save(draft)
        }
      } catch { issue = error.localizedDescription; return }
      let images = (draft.images ?? []).compactMap(\.macID)
      if !images.isEmpty { params["image_ids"] = .array(images.map(JSONValue.string)) }
      if !stagedAttachments.isEmpty {
        var uploadedLines: [String] = []
        do {
          for item in stagedAttachments {
            let result = try await api.rpc(
              "attachments.upload",
              [
                "project": .string(activeProject),
                "filename": .string(item.name),
                "data_base64": .string(item.data.base64EncodedString()),
                "mime": .string(item.mime),
              ],
              key: "att-" + item.id
            ).object
            let path = result.text("path")
            guard !path.isEmpty else {
              throw CompanionError("The Mac did not confirm uploading \(item.name).")
            }
            uploadedLines.append("- [\(item.kind)] \(path)")
          }
        } catch { issue = error.localizedDescription; return }
        if !uploadedLines.isEmpty {
          let basePrompt = draft.prompt.trimmingCharacters(in: .whitespacesAndNewlines)
          let block = "Attached files in workspace:\n" + uploadedLines.joined(separator: "\n")
          params["prompt"] = .string(basePrompt + "\n\n" + block)
        }
      }
      draft.attempt = SubmissionAttempt(key: UUID().uuidString, params: params, method: draft.enqueue == true ? "queue.add" : "tasks.start")
    }
    guard let attempt = draft.attempt else { return }
    do {
      try await store.drafts.save(draft)
      let result = try await api.rpc(attempt.method ?? "tasks.start", attempt.params, key: attempt.key).object
      guard !result.text("id").isEmpty else { throw CompanionError("The Mac returned no run ID. Check the saved request status before retrying.") }
      await open(result.text("id"))
    } catch let error as CompanionError {
      issue = error.localizedDescription
      macRefused = !error.transport && error.status != 0
    } catch { issue = error.localizedDescription }
  }
  private func reconcile() async {
    guard let api = store.api, let attempt = draft.attempt, !submitting else { return }
    submitting = true; issue = ""; macRefused = false
    defer { submitting = false }
    do {
      let status = try await api.rpc("companion.request_status", ["key": .string(attempt.key)]).object
      let identity = status.object("result").text("id")
      if !identity.isEmpty { await open(identity) }
      else { issue = status.text("state") == "not_recorded"
        ? "The Mac has not recorded this request. Retrying with its original ID is safe."
        : "The outcome is still uncertain. Check Activity or inspect the Mac before starting another task." }
    } catch let error as CompanionError {
      issue = error.localizedDescription
      macRefused = !error.transport && error.status != 0
    } catch { issue = error.localizedDescription }
  }
}

private struct MacWorkspaceBrowserSheet: View {
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  let currentProjectID: String
  let onPicked: (String, String) -> Void
  @State private var currentPath = ""
  @State private var parentPath = ""
  @State private var roots: [RemoteRecord] = []
  @State private var entries: [RemoteRecord] = []
  @State private var loading = false
  @State private var issue = ""
  @State private var showCreate = false
  @State private var newName = ""
  @State private var gitInit = true

  var body: some View {
    NavigationStack {
      List {
        if !issue.isEmpty {
          Section {
            Label(issue, systemImage: "exclamationmark.triangle")
              .font(.caption).foregroundStyle(CompanionTheme.warning)
          }
        }
        if currentPath.isEmpty {
          if !store.toolProjects.isEmpty {
            Section("Shared projects") {
              ForEach(store.toolProjects) { proj in
                Button {
                  let profID = store.profiles.first { $0.text("project") == proj.id }?.id ?? ""
                  onPicked(proj.id, profID)
                } label: {
                  HStack {
                    Label(store.projectLabel(proj.id), systemImage: "folder.fill")
                      .foregroundStyle(.primary)
                    Spacer()
                    if proj.id == currentProjectID {
                      Image(systemName: "checkmark").foregroundStyle(CompanionTheme.accent)
                    }
                  }
                }
              }
            }
          }
          Section {
            Button { showCreate = true } label: {
              Label("New project in ~/SuperQode", systemImage: "folder.badge.plus")
                .foregroundStyle(CompanionTheme.accent).fontWeight(.semibold)
            }
          } footer: {
            Text("Creates a new Git-initialized folder on your Mac and shares it automatically.")
          }
          if !roots.isEmpty {
            Section("Browse folders on Mac") {
              ForEach(roots) { root in
                Button {
                  Task { await browse(root.text("path")) }
                } label: {
                  HStack {
                    Label(root.text("name"), systemImage: "folder")
                      .foregroundStyle(.primary)
                    Spacer()
                    Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
                  }
                }
              }
            }
          }
        } else {
          Section {
            Button {
              Task { await browse(parentPath) }
            } label: {
              Label(parentPath.isEmpty ? "Back to roots" : "Up one folder", systemImage: "arrow.up.left")
            }
            Button { showCreate = true } label: {
              Label("New folder here…", systemImage: "folder.badge.plus")
                .foregroundStyle(CompanionTheme.accent)
            }
          }
          Section(currentPath) {
            if loading {
              ProgressView("Loading folders…")
            } else if entries.isEmpty {
              Text("No subfolders here yet.").foregroundStyle(.secondary)
            } else {
              ForEach(entries) { entry in
                HStack(spacing: 10) {
                  Button {
                    Task { await browse(entry.text("path")) }
                  } label: {
                    HStack(spacing: 8) {
                      Image(systemName: entry.flag("is_git") ? "folder.fill" : "folder")
                        .foregroundStyle(entry.flag("is_git") ? CompanionTheme.accent : .secondary)
                      VStack(alignment: .leading, spacing: 2) {
                        Text(entry.text("name")).foregroundStyle(.primary)
                        if entry.flag("is_git") {
                          Text("Git repository").font(.caption2).foregroundStyle(.secondary)
                        }
                      }
                      Spacer()
                    }.contentShape(Rectangle())
                  }.buttonStyle(.plain)
                  Button("Use") {
                    Task { await openFolder(entry.text("path")) }
                  }
                  .buttonStyle(.bordered)
                  .controlSize(.small)
                }
              }
            }
          }
        }
      }
      .navigationTitle("Project & Folder")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
      }
      .alert("New Project Folder", isPresented: $showCreate) {
        TextField("Folder name (e.g. expense-app)", text: $newName)
        Button("Create") { Task { await createFolder() } }
        Button("Cancel", role: .cancel) { newName = "" }
      } message: {
        Text(currentPath.isEmpty ? "Creates a Git-initialized folder inside ~/SuperQode on your Mac." : "Creates a Git-initialized folder inside \(currentPath).")
      }
      .task { await browse("") }
    }
  }

  private func browse(_ path: String) async {
    guard let api = store.api else { return }
    loading = true; issue = ""
    defer { loading = false }
    do {
      let res = try await api.rpc("workspaces.browse", ["path": .string(path)]).object
      currentPath = res.text("path")
      parentPath = res.text("parent")
      roots = res["roots"]?.array.map { RemoteRecord(raw: $0.object) } ?? roots
      entries = res["entries"]?.array.map { RemoteRecord(raw: $0.object) } ?? []
    } catch { issue = error.localizedDescription }
  }

  private func openFolder(_ path: String) async {
    guard let api = store.api else { return }
    loading = true; issue = ""
    defer { loading = false }
    do {
      let res = try await api.rpc("workspaces.open", ["path": .string(path)], key: "open-" + UUID().uuidString).object
      onPicked(res.text("project"), res.text("profile"))
    } catch { issue = error.localizedDescription }
  }

  private func createFolder() async {
    let trimmed = newName.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !trimmed.isEmpty, let api = store.api else { return }
    loading = true; issue = ""
    defer { loading = false }
    do {
      let res = try await api.rpc(
        "workspaces.create",
        ["parent": .string(currentPath), "name": .string(trimmed), "git_init": .bool(gitInit)],
        key: "create-" + UUID().uuidString
      ).object
      newName = ""
      onPicked(res.text("project"), res.text("profile"))
    } catch { issue = error.localizedDescription }
  }
}
