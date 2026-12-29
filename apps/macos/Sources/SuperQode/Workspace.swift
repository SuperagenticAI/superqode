import AppKit
import os
import SwiftUI
import UniformTypeIdentifiers

private let remoteSyncLog = Logger(subsystem: "dev.superqode.app", category: "remote-sync")

@MainActor final class DraftStore: ObservableObject {
  @Published var text = ""
  @Published var cursorPrefix = ""
}

@MainActor final class ReviewCommentStore: ObservableObject {
  @Published var drafts: [String: ReviewCommentDraft] = [:]
}

@MainActor private final class DialogAuditState: ObservableObject {
  @Published var shown = false
  @Published var nested = false
  @Published var title = "Dialog check"
  @Published var content = AnyView(EmptyView())
}
private struct DialogAuditHost: View {
  @ObservedObject var state: DialogAuditState
  var body: some View {
    Color.clear.centeredDialog(isPresented: $state.shown, title: state.title) {
      state.content.centeredDialog(isPresented: $state.nested, title: "Nested dialog check") {
        Text("Nested dialog").frame(width: 320, height: 120)
      }
    }
  }
}

/// The turn the open conversation should show. A running turn wins over a newer finished one.
func conversationTipID(jobs: [[String: Any]], conversationID: String, projectID: String) -> String {
  guard !conversationID.isEmpty else { return "" }
  let live: Set<String> = ["running", "needs_approval", "queued", "cancelling"]
  let turns = jobs.filter { row in
    let id = string(row, "id")
    let kind = string(row, "kind")
    return !id.isEmpty && string(row, "project", projectID) == projectID
      && string(row, "conversation_id", id) == conversationID && (kind.isEmpty || kind == "task")
  }
  guard let tip = turns.max(by: { jobRank($0, live: live) < jobRank($1, live: live) }) else { return "" }
  return string(tip, "id")
}

private func jobRank(_ row: [String: Any], live: Set<String>) -> (Int, Double, String) {
  (live.contains(string(row, "status")) ? 1 : 0, jobStamp(row), string(row, "id"))
}

func activeProjectRunRow(
  in jobs: [[String: Any]], projectID: String, excluding: String = ""
) -> [String: Any]? {
  let live: Set<String> = ["running", "needs_approval", "queued", "cancelling"]
  return jobs.filter { row in
    let id = string(row, "id")
    let kind = string(row, "kind")
    return !id.isEmpty && id != excluding && string(row, "project") == projectID
      && kind != "local" && live.contains(string(row, "status"))
  }.max {
    let left = jobStamp($0), right = jobStamp($1)
    return left == right ? string($0, "id") < string($1, "id") : left < right
  }
}

/// A phone run the Mac has not opened yet. A running turn wins over one that already finished.
func phoneTurnToOpen(
  jobs: [[String: Any]], projectID: String, seen: Set<String>, includeFinished: Bool
) -> String {
  guard !projectID.isEmpty else { return "" }
  let live: Set<String> = ["running", "needs_approval", "queued", "cancelling"]
  let arrived = jobs.filter { row in
    let id = string(row, "id")
    let kind = string(row, "kind")
    return !id.isEmpty && !seen.contains(id) && !string(row, "phone_origin").isEmpty
      && string(row, "project") == projectID
      && (kind.isEmpty || kind == "task")
      && (includeFinished || live.contains(string(row, "status")))
  }
  guard let tip = arrived.max(by: { jobRank($0, live: live) < jobRank($1, live: live) }) else {
    return ""
  }
  return string(tip, "id")
}

/// Show a phone run in the discussion when the Mac is not already working.
/// A busy Mac keeps a banner so its open turn stays put.
/// Folders that are too broad to be a project. Agents working from them walk
/// into macOS protected locations and cause privacy prompts.
func broadProjectFolderReason(_ path: String, home: String = NSHomeDirectory()) -> String? {
  let target = URL(fileURLWithPath: path).standardizedFileURL.resolvingSymlinksInPath().path
  let homePath = URL(fileURLWithPath: home).standardizedFileURL.resolvingSymlinksInPath().path
  if target == "/" { return "This is the root of your disk." }
  if target == homePath { return "This is your home folder." }
  if target == "/Users" || target == "/Volumes" || target == "/System" || target == "/Library" {
    return "This is a system folder."
  }
  let named: [(String, String)] = [
    ("Desktop", "Desktop"), ("Documents", "Documents"), ("Downloads", "Downloads"),
    ("Music", "Music"), ("Pictures", "Pictures"), ("Movies", "Movies"),
    ("Library/Mobile Documents/com~apple~CloudDocs", "iCloud Drive"), ("Library", "Library"),
  ]
  for (relative, name) in named where target == homePath + "/" + relative {
    return "This is your whole \(name) folder."
  }
  return nil
}

enum PhoneRunPresentation {
  case open, banner, none
}

func phoneRunPresentation(
  turn: String, conversation: String, selectedJob: String, selectedConversation: String,
  macActive: Bool
) -> PhoneRunPresentation {
  guard !turn.isEmpty, turn != selectedJob else { return .none }
  if !macActive { return .open }
  return conversation == selectedConversation ? .none : .banner
}

/// Harness and model chosen on the iPhone. Agent fields stay unset when the
/// shared project profile has no ACP options, so a profile update does not wipe them.
struct PhoneConnectionSelection: Equatable {
  var harness: String
  var provider: String
  var model: String
  var mode = ""
  var agentModel: String?
  var agentMode: String?
  var agentConfig: [String: String]?
}

func phoneConnection(fromProfile profile: [String: Any]) -> PhoneConnectionSelection? {
  guard string(profile, "source") == "phone" else { return nil }
  let harness = string(profile, "harness")
  guard !harness.isEmpty else { return nil }
  return PhoneConnectionSelection(
    harness: harness, provider: string(profile, "provider"), model: string(profile, "model"))
}

func phoneConnection(fromJobRequest request: [String: Any]) -> PhoneConnectionSelection? {
  let harness = string(request, "harness")
  guard !harness.isEmpty else { return nil }
  let options = request["acp_options"] as? [String: Any] ?? [:]
  return PhoneConnectionSelection(
    harness: harness,
    provider: string(request, "provider"),
    model: string(request, "model"),
    mode: string(request, "interaction_mode"),
    agentModel: string(options, "model"),
    agentMode: string(options, "mode"),
    agentConfig: (options["config"] as? [String: Any] ?? [:]).reduce(into: [:]) { result, entry in
      if let value = entry.value as? String { result[entry.key] = value }
      else if let value = entry.value as? Bool { result[entry.key] = value ? "true" : "false" }
    }
  )
}

/// Name and model recorded on a turn, for the open conversation.
func recordedConnectionLabel(request: [String: Any], harnesses: [[String: Any]]) -> String {
  let id = string(request, "harness")
  guard !id.isEmpty, id != "disconnected" else { return "" }
  let name = string(harnesses.first { string($0, "id") == id } ?? [:], "name", id)
  let options = request["acp_options"] as? [String: Any] ?? [:]
  let model = string(request, "model", string(options, "model"))
  guard !model.isEmpty else { return name }
  return name + " · " + model
}

private func jobStamp(_ row: [String: Any]) -> Double {
  let value = row["updated"] ?? row["created"]
  if let number = value as? Double { return number }
  if let number = value as? Int { return Double(number) }
  if let number = value as? NSNumber { return number.doubleValue }
  return 0
}

@MainActor final class Workspace: ObservableObject {
  let recoveryStore: WorkspaceRecoveryStore
  let preferences: UserDefaults
  var baseCommandCache: (state: [Bool], commands: [WorkspaceCommand])?
  lazy var threadNotifications: ThreadNotifications = {
    let alerts = ThreadNotifications(preferences: preferences)
    alerts.openThread = { [weak self] project, job in
      guard let self else { return }
      self.perform {
        let record = try await self.engine.call("jobs.get", ["id": job]) as? [String: Any] ?? [:]
        guard string(record, "project") == project,
          let destination = self.projects.first(where: { string($0, "id") == project }) else { return }
        if self.projectID != project { try await self.open(string(destination, "path"), expectedProjectID: project) }
        self.selectJob(job, targetSection: "Workspace")
        let title = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "SuperQode"
        NSApp.windows.first(where: { $0.title == title })?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
      }
    }
    return alerts
  }()
  @Published var threadTabsByProject: [String: [String]] = [:]
  var recoverySnapshot: WorkspaceRecoverySnapshot
  @Published var restoringNavigation = false
  var restoringComposer = false
  var composerConversationID = ""
  /// Incremented by Cmd G to move focus to the sidebar thread search.
  @Published var threadSearchFocusRequest = 0
  /// Threads column visibility and width, kept across launches.
  @Published var threadsSidebarCollapsed = UserDefaults.standard.bool(forKey: "nativeThreadsSidebarCollapsed") {
    didSet { UserDefaults.standard.set(threadsSidebarCollapsed, forKey: "nativeThreadsSidebarCollapsed") }
  }
  /// Threads with a finished run or an approval request the user has not opened yet.
  @Published var unreadThreads: Set<String> =
    Set(UserDefaults.standard.stringArray(forKey: "nativeUnreadThreads") ?? [])
  {
    didSet { UserDefaults.standard.set(Array(unreadThreads).sorted(), forKey: "nativeUnreadThreads") }
  }
  /// AppKit focus of the prompt editor. Not published: it must not re-render.
  var composerHasFocus = false
  var composerEditedAt = Date.distantPast
  /// True while the user is writing in the composer. Background polling must
  /// not switch threads under them; it shows a banner or waits instead.
  var userIsComposing: Bool {
    composerHasFocus && (!draftStore.text.isEmpty || Date().timeIntervalSince(composerEditedAt) < 3)
  }
  private var draftSaveTask: Task<Void, Never>?
  var recoverySaveTask: Task<Void, Never>?
  var recoverySaveGeneration = 0
  @Published var recoveryIssue = ""
  @Published var loadingConversationDraft = false
  @Published var selectedFile = "" { didSet { persistDestination() } }
  let navigation = WorkbenchNavigationStore()
  var navigationState: WorkbenchNavigationState {
    get { navigation.state }
    set { if navigation.state != newValue { navigation.state = newValue } }
  }
  var workbenchDrawer: String {
    get { navigationState.drawer }
    set {
      var next = navigationState; next.drawer = newValue
      if newValue == "Files" { next.filesMounted = true }
      if newValue.isEmpty { next.expanded = false }
      if next != navigationState { navigationState = next }
    }
  }
  var drawerExpanded: Bool {
    get { navigationState.expanded }
    set {
      var next = navigationState; next.expanded = newValue && !next.drawer.isEmpty
      if next != navigationState { navigationState = next }
    }
  }
  var inspectorVisible: Bool {
    get { navigationState.inspector }
    set {
      var next = navigationState; next.inspector = newValue
      guard next != navigationState else { return }
      navigationState = next
      persistDestination()
    }
  }
  func toggleWorkbenchDrawer(_ name: String) {
    var next = navigationState
    next.drawer = next.drawer == name ? "" : name
    next.expanded = name == "Files" && !next.drawer.isEmpty
    if name == "Files" { next.filesMounted = true }
    if next != navigationState { navigationState = next }
  }
  func resetWorkbenchPanels() {
    var next = navigationState
    next.drawer = ""; next.expanded = false; next.inspector = false; next.filesMounted = false; next.studioMounted = false; next.factoryMounted = false; next.modelsMounted = false; next.toolsMounted = false
    if next != navigationState { navigationState = next }
  }
  func toggleWorkbenchInspector() {
    var next = navigationState
    next.closeExpandedDrawer()
    next.inspector.toggle()
    navigationState = next
    persistDestination()
  }
  @Published var checkpointID = "" { didSet { persistDestination() } }
  @Published var checkpointPath = "" { didSet { persistDestination() } }
  @Published var reviewSelection = ReviewSelection() { didSet { persistDestination() } }

  init(recoveryStore: WorkspaceRecoveryStore? = nil, preferences: UserDefaults = .standard, engine: Engine? = nil) {
    let smokeRecovery = ProcessInfo.processInfo.environment["SUPERQODE_SMOKE_RECOVERY_DIRECTORY"].map { URL(fileURLWithPath: $0) }
    let store = recoveryStore ?? ((ProcessInfo.processInfo.arguments.contains("--smoke-test") || ProcessInfo.processInfo.arguments.contains("--factory-smoke-test") || ProcessInfo.processInfo.arguments.contains("--factory-demo-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-suite-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-feedback-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-optimization-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-operations-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-navigation-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-guided-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-acceptance-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-export-inspect") || ProcessInfo.processInfo.arguments.contains("--factory-ofs-inspect"))
      ? WorkspaceRecoveryStore(directory: smokeRecovery) : .applicationStore())
    self.recoveryStore = store
    self.preferences = preferences
    self.engine = engine ?? Engine()
    self.recoverySnapshot = store.load()
    self.fileDrafts = recoverySnapshot.editors
    self.recoveryIssue = store.loadIssue
    self.accentChoice = (NativeAccent(rawValue: preferences.string(forKey: NativeAccent.preferenceKey) ?? "") ?? .graphite).rawValue
    self.customAccentHex = preferences.string(forKey: NativeAccent.customKey) ?? "#777777"
    self.threadTabsByProject = preferences.dictionary(forKey: "nativeOpenThreadTabs") as? [String: [String]] ?? [:]
    PermissionMemory.migrateDefault(defaults: preferences)
  }
  let engine: Engine
  let harnessStudio = HarnessStudioLibrary()
  let factoryStudio = FactoryStudioLibrary()
  let terminals = ProjectTerminals()
  let credentialStore = CredentialStore()
  @Published var providers: [[String: Any]] = []
  /// Result of this launch's models.dev check: downloaded, fresh, offline, or empty.
  @Published private(set) var modelCatalogStatus = ""
  @Published private(set) var modelCatalogRevision = 0
  private var modelCatalogTask: Task<Void, Never>?
  private var welcomeProviderRoute: (provider: String, model: String)?
  @Published var savedCredentialProviders: [String] = []
  var needsSavedProviderKey: Bool {
    !isManaged && savedCredentialProviders.contains(provider) && providers.contains {
      string($0, "id") == provider && $0["credential_configured"] as? Bool != true
    }
  }
  @Published var routeStatus: [String: Any] = [:]
  @Published var openingProject = false
  @Published var showWelcome = true { didSet { persistDestination() } }
  @Published var starterTourRequested = false
  @Published var showLearningGuide = false
  @Published var settingsPage = 0
  var requestedToolArea: String?
  func openTools(_ area: String) {
    requestedToolArea = area
    section = "Tools"
  }
  @Published var showCommandPalette = false
  private weak var commandPaletteWindow: NSWindow?
  private weak var commandPaletteHostWindow: NSWindow?
  private weak var commandPaletteResponder: NSResponder?
  private var pendingPaletteAction: WorkspaceCommandAction?
  @Published var learningTopic = "Start coding"
  @Published var sendToThreadRequest: SendToThreadRequest?
  /// The reviewed handoff opened from a Send to… menu.
  @Published var handoffRequest: HandoffRequest?
  /// Send to… targets, shared by the composer and run header menus.
  let handoffTargets = HandoffTargetStore()
  @Published var showConnection = false
  @Published var showConnectionInspector = false
  /// Presents the fresh parallel-workspace dialog (new worktree + branch from HEAD).
  @Published var showParallelWorkspace = false
  @Published var threadGuests: [String: ThreadGuest] = [:]
  @Published var factoryQuorumProject = ""
  @Published var connectionStartPage = "menu:root"
  /// The Connect sheet was opened from the composer's Switch harness… button.
  @Published var connectionSwitchesHarness = false
  /// Screen to restore after Connect chooses a harness and model.
  /// Empty means the coding workspace, where a new thread starts.
  @Published var connectionReturnSection = ""

  func openConnections(_ page: String = "menu:root", returningTo section: String = "") {
    connectionStartPage = page
    connectionSwitchesHarness = false
    connectionReturnSection = section
    showConnection = true
  }
  /// Open the existing harness chooser for the current conversation.
  /// A harness that fits the current model returns straight to this thread.
  func openHarnessSwitcher() {
    connectionStartPage = "menu:harness"
    connectionSwitchesHarness = true
    connectionReturnSection = ""
    showConnection = true
  }
  /// Land on the screen that opened Connect. A coding start still opens the workspace.
  @discardableResult
  func finishConnectionSelection() -> Bool {
    let returning = connectionReturnSection
    connectionReturnSection = ""
    if !returning.isEmpty {
      section = returning
      showWelcome = false
      return true
    }
    section = "Workspace"
    return false
  }
  /// Local AI keeps a simple Start tab and a separate Advanced tab.
  @Published var localAITab = "start"
  @Published var localAIAdvancedTab = "apple"
  /// Open an Advanced Local AI page from any entry point, including the Connect sheet.
  func openLocalAIAdvanced(_ tab: String = "runtimes") {
    switch tab {
    case "models", "trending", "engines":
      localAITab = tab
    default:
      localAIAdvancedTab = tab
      localAITab = "advanced"
    }
    section = "Models"
  }
  @Published var agentModel = ""
  @Published var agentMode = ""
  @Published var acpProtocolChoices: [String: String] = [:]
  var acpPolicyCache: [String: String] = [:]
  var acpProtocolPolicy: ACPProtocolPolicy {
    get { acpPolicy(for: harness) }
    set { setACPPolicy(newValue, for: harness) }
  }
  var acpProtocolVersion: Int {
    get { acpProtocolPolicy.requestedVersion }
    set { acpProtocolPolicy = newValue == 1 ? .v1 : .automatic }
  }
  @Published var agentConfig: [String: String] = [:]
  @Published var connectionMetadata: [String: [String: Any]] = [:]
  @Published var forkWorkspaces: [[String: Any]] = []
  @Published var checkingConnection = false
  private var connectionGeneration = 0
  var agentSession: [String: Any] {
    let currentEvents = string(detail["request"] as? [String: Any] ?? [:], "harness") == harness ? events : []
    let event = currentEvents.last {
      string($0, "type") == "harness_event"
        && string($0["data"] as? [String: Any] ?? [:], "event") == "acp_session"
    }
    let cached = connectionMetadata[harness] ?? [:]
    let live = (event?["data"] as? [String: Any])?["payload"] as? [String: Any]
    let checkedAt = cached["checked_at"] as? Double ?? 0
    var session = live ?? [:]
    if let refreshed = cached["session"] as? [String: Any],
       live == nil || checkedAt > (live?["observed_at"] as? Double ?? 0) {
      session = refreshed
    }
    if harness.hasPrefix("local-harness:") {
      // This thread's reviewed model/config is fixed. Keep diagnostic capabilities,
      // but do not offer settings the engine deliberately refuses to override.
      session["models"] = [:] as [String: Any]
      session["modes"] = [:] as [String: Any]
      session["config_options"] = [] as [[String: Any]]
    }
    return session
  }
  var acpConnections: [[String: Any]] {
    var seen = Set<String>()
    return harnesses.filter { string($0, "desktop_kind") == "acp" }
      .sorted { string($0, "id").hasPrefix("acp:") && !string($1, "id").hasPrefix("acp:") }
      .filter { route in
        var semantics: [String: Any] = [
          "command": string(route, "command", string(route, "id")),
          "vendor": string(route, "subscription_vendor"), "env": route["extra_env"] ?? [:],
        ]
        if route["custom"] as? Bool == true { semantics["custom"] = string(route, "id") }
        if string(route, "command").isEmpty { semantics["unavailable"] = string(route, "id") }
        let key = (try? JSONSerialization.data(withJSONObject: semantics, options: .sortedKeys))
          .map { String(decoding: $0, as: UTF8.self) } ?? string(route, "id")
        return seen.insert(key).inserted
      }
  }
  var agentModels: [[String: Any]] {
    guard !harness.hasPrefix("local-harness:") else { return [] }
    let state = agentSession["models"] as? [String: Any] ?? [:]
    var live = state["availableModels"] as? [[String: Any]] ?? []
    if live.isEmpty {
      let option = (agentSession["config_options"] as? [[String: Any]] ?? []).first {
        string($0, "id") == "model" || string($0, "category") == "model"
      }
      live = (option?["options"] as? [[String: Any]] ?? []).flatMap {
        ($0["options"] as? [[String: Any]]) ?? [$0]
      }.compactMap { row in
        let id = string(row, "value")
        return id.isEmpty ? nil : ["id": id, "name": string(row, "name", id)]
      }
    }
    let cached = (connectionMetadata[harness]?["session"] as? [String: Any])?["models"] as? [String: Any] ?? [:]
    let catalog = cached["availableModels"] as? [[String: Any]]
      ?? connectionMetadata[harness]?["models"] as? [[String: Any]] ?? []
    let byID = catalog.reduce(into: [String: [String: Any]]()) { $0[$1.agentModelID] = $1 }
    return (live.isEmpty ? catalog : live).map { row in
      guard let metadata = byID[row.agentModelID] else { return row }
      return metadata.merging(row) { _, current in current }
    }.sorted {
      if ($0["free"] as? Bool == true) != ($1["free"] as? Bool == true) { return $0["free"] as? Bool == true }
      return string($0, "name", $0.agentModelID) < string($1, "name", $1.agentModelID)
    }
  }
  var selectedAgentModel: String {
    get { isACP ? agentModel : model }
    set {
      if isACP { agentModel = newValue } else { model = newValue }
      if let option = agentEffortOption, selectedAgentEffort.isEmpty {
        agentConfig.removeValue(forKey: string(option, "id"))
      }
    }
  }
  var agentEffortOption: [String: Any]? {
    guard var option = (agentSession["config_options"] as? [[String: Any]] ?? []).first(where: {
      string($0, "type") == "select" &&
        (string($0, "id") == "effort" || string($0, "category") == "thought_level")
    }) else { return nil }
    let models = agentSession["models"] as? [String: Any] ?? [:]
    let selected = selectedAgentModel.isEmpty ? string(models, "currentModelId") : selectedAgentModel
    let modelSettings = selected.isEmpty
      ? models["defaultModelSettings"] as? [String: Any]
      : agentModels.first(where: { $0.agentModelID == selected })
    if let model = modelSettings,
       let efforts = model["reasoning_efforts"] as? [String] {
      option["options"] = agentOptionValues(option).filter { efforts.contains(string($0, "value")) }
      if let current = model["current_reasoning_effort"] { option["currentValue"] = current }
    }
    return option
  }
  var agentConfigForTurn: [String: String] {
    var config = agentConfig.filter { !$0.value.isEmpty }
    if let option = agentEffortOption {
      let id = string(option, "id")
      if let value = config[id], !agentOptionValues(option).contains(where: { string($0, "value") == value }) {
        config.removeValue(forKey: id)
      }
    }
    return config
  }
  var selectedAgentEffort: String {
    guard let option = agentEffortOption else { return "" }
    return agentConfigForTurn[string(option, "id")] ?? ""
  }
  var acpConfigPayload: [String: Any] {
    var payload: [String: Any] = agentConfigForTurn
    for option in agentSession["config_options"] as? [[String: Any]] ?? [] where string(option, "type") == "boolean" {
      let id = string(option, "configId", string(option, "id"))
      if let value = agentConfig[id] { payload[id] = value == "true" }
    }
    return payload
  }
  var allowsManualAgentModel: Bool {
    isManaged && !isACP && !harness.hasPrefix("local-harness:")
      && (connectionMetadata[harness]?["allow_manual_model"] as? Bool ??
        ["codex-cli", "codex-sdk", "antigravity-cli", "grok-cli"].contains(
          string(harnesses.first { string($0, "id") == harness } ?? [:], "runtime")))
  }
  var agentCommands: [[String: Any]] {
    let currentEvents = string(detail["request"] as? [String: Any] ?? [:], "harness") == harness ? events : []
    let event = currentEvents.last {
      string($0, "type") == "harness_event"
        && string($0["data"] as? [String: Any] ?? [:], "event") == "commands"
    }
    let data = (event?["data"] as? [String: Any])?["payload"] as? [String: Any] ?? [:]
    let cached = connectionMetadata[harness] ?? [:]
    if let commands = (cached["session"] as? [String: Any])?["commands"] as? [[String: Any]],
       (cached["checked_at"] as? Double ?? 0) > (data["observed_at"] as? Double ?? 0) {
      return commands
    }
    return data["commands"] as? [[String: Any]]
      ?? agentSession["commands"] as? [[String: Any]] ?? []
  }
  private var verifiedRoute = ""
  private var connectionTestJob = ""
  private var connectionTestRoute = ""
  @Published private(set) var credentialGeneration = 0
  private var connectionTestGeneration = 0
  @Published var connected = false { didSet { if connected != oldValue { updateRunSleepGuard() } } }
  @Published var error: String?
  @Published var notice = ""
  var navigationHistory: [WorkspaceDestination] {
    get { navigation.history }
    set { if navigation.history != newValue { navigation.history = newValue } }
  }
  var forwardHistory: [WorkspaceDestination] {
    get { navigation.forwardHistory }
    set { if navigation.forwardHistory != newValue { navigation.forwardHistory = newValue } }
  }
  var section: String {
    get { navigationState.section }
    set {
      let previous = currentDestination
      var next = navigationState; next.select(newValue)
      guard next != navigationState else { return }
      let changedSection = newValue != section
      navigationState = next
      if changedSection && !restoringNavigation { recordNavigation(previous) }
      persistDestination()
    }
  }
  func goBack() {
    if showWelcome && !project.isEmpty {
      showWelcome = false
      return
    }
    travelHistory(forward: false)
  }
  func registerCommandPaletteWindow(_ window: NSWindow?) {
    commandPaletteHostWindow = window
  }
  func presentCommandPalette() {
    guard !showCommandPalette else { return }
    guard let window = commandPaletteHostWindow else { return }
    guard window.sheetParent == nil, window.attachedSheet == nil else {
      notice = "Close the current dialog before opening the command palette."
      return
    }
    window.makeKeyAndOrderFront(nil)
    commandPaletteWindow = window
    commandPaletteResponder = window.firstResponder
    pendingPaletteAction = nil
    showCommandPalette = true
  }
  func choosePaletteCommand(_ action: WorkspaceCommandAction) {
    guard workspaceCommand(action)?.isEnabled == true else { return }
    pendingPaletteAction = action
    showCommandPalette = false
  }
  func finishCommandPalette() {
    let action = pendingPaletteAction
    pendingPaletteAction = nil
    let window = commandPaletteWindow
    let responder = commandPaletteResponder
    commandPaletteWindow = nil
    commandPaletteResponder = nil
    // Present choosers and connection sheets only after the palette has closed.
    if let action { runWorkspaceCommand(action) }
    else if let window, let responder, window.isVisible { window.makeFirstResponder(responder) }
  }
  @Published var projects: [[String: Any]] = []
  @Published var project: [String: Any] = [:]
  @Published var harnesses: [[String: Any]] = []
  @Published var hub: [[String: Any]] = []
  @Published var models: [[String: Any]] = []
  @Published var hardware: [String: Any] = [:]
  @Published var packs: [[String: Any]] = []
  @Published var jobs: [[String: Any]] = [] { didSet { updateRunSleepGuard() } }
  @Published var executionRecovery: [String: Any] = [:]
  private var threadLibraries: [String: ThreadLibrary] = [:]
  func threadLibrary(for project: String) -> ThreadLibrary {
    if let library = threadLibraries[project] { return library }
    let library = ThreadLibrary()
    threadLibraries[project] = library
    return library
  }
  @Published var selectedJob = ""
  /// Stay on the latest turn of the open conversation as new messages arrive.
  private var followConversationTip = true
  private var seenPhoneJobs: Set<String> = []
  private var primedPhoneJobs = false
  @Published var detail: [String: Any] = [:]
  @Published var events: [[String: Any]] = []
  @Published private(set) var hasMoreRunEvents = false
  @Published private(set) var omittedRunEvents = 0
  @Published private(set) var eventStreamOpen = false
  @Published private(set) var activityLoadError = ""
  @Published var workSource = "app"
  @Published var backgroundEngineMode = false
  @Published var switchingBackgroundEngine = false
  private var eventCursor = 0
  @Published var git: [String: Any] = [:]
  @Published var files: [String] = []
  var fileDrafts: [String: FileEdit] = [:] {
    didSet {
      // Source text stays local to the editor; publish only changes to the draft list.
      if Set(oldValue.keys) != Set(fileDrafts.keys) { objectWillChange.send() }
      scheduleRecoverySave()
    }
  }
  @Published var capabilities: [String: Any] = [:]
  @Published var provider = "openai"
  @Published var model = ""
  struct NativeReasoningOption: Identifiable, Hashable {
    let value: String
    let label: String
    var id: String { value }
  }
  @Published var localOutputTokens = 2048
  var usesLocalCodingModel: Bool {
    !isManaged && ["ollama", "lmstudio", "mlx", "swift-mlx", "ds4", "llamacpp", "llama.cpp",
      "vllm", "sglang", "tgi", "local-openai", "apple-foundation", "apple-fm"].contains(provider.lowercased())
  }
  @Published var reasoningEffort = ""
  @Published var harness = "superqode"
  /// Last `connect.websearch.status` report. Empty until the composer or Settings loads it.
  @Published var webSearchStatus: [String: Any] = [:]
  var nativeReasoningOptions: [NativeReasoningOption] {
    guard !isManaged else { return [] }
    let normalizedProvider = provider.lowercased()
    if normalizedProvider == "ds4" {
      return [
        NativeReasoningOption(value: "", label: "Thinking: Default (Off)"),
        NativeReasoningOption(value: "off", label: "Thinking: Off"),
        NativeReasoningOption(value: "low", label: "Thinking: Low"),
        NativeReasoningOption(value: "medium", label: "Thinking: Medium"),
        NativeReasoningOption(value: "high", label: "Thinking: High"),
        NativeReasoningOption(value: "max", label: "Thinking: Max"),
      ]
    }
    if normalizedProvider == "ollama" && model.lowercased().hasPrefix("qwen4") {
      return [
        NativeReasoningOption(value: "", label: "Thinking: Default (Off)"),
        NativeReasoningOption(value: "off", label: "Thinking: Off"),
        NativeReasoningOption(value: "low", label: "Thinking: Low"),
        NativeReasoningOption(value: "high", label: "Thinking: High"),
        NativeReasoningOption(value: "max", label: "Thinking: XHigh"),
      ]
    }
    if normalizedProvider == "ollama" && model.lowercased().hasPrefix("gemma4") {
      return [
        NativeReasoningOption(value: "", label: "Thinking: Default (Off)"),
        NativeReasoningOption(value: "off", label: "Thinking: Off"),
        NativeReasoningOption(value: "high", label: "Thinking: On"),
      ]
    }
    guard normalizedProvider == "google" || normalizedProvider == "gemini" else { return [] }
    let name = model.lowercased().split(separator: "/").last.map(String.init) ?? ""
    guard name.hasPrefix("gemini-3") || name.hasPrefix("gemini-4") else { return [] }
    if name.hasPrefix("gemini-4-neon") || name.hasPrefix("gemini-4-hydrogen") {
      return [
        NativeReasoningOption(value: "", label: "Thinking: Default (High)"),
        NativeReasoningOption(value: "low", label: "Thinking: Low"),
        NativeReasoningOption(value: "medium", label: "Thinking: Medium"),
        NativeReasoningOption(value: "high", label: "Thinking: High"),
        NativeReasoningOption(value: "xhigh", label: "Thinking: XHigh"),
      ]
    }
    if name.hasPrefix("gemini-4-argon") || name.hasPrefix("gemini-3.8-flash")
      || name.hasPrefix("gemini-3.1-pro")
    {
      return [
        NativeReasoningOption(value: "", label: "Thinking: Default"),
        NativeReasoningOption(value: "low", label: "Thinking: Low"),
        NativeReasoningOption(value: "medium", label: "Thinking: Medium"),
        NativeReasoningOption(value: "high", label: "Thinking: High"),
      ]
    }
    if name.hasPrefix("gemini-3.6-flash") || name.hasPrefix("gemini-3.5-flash-lite")
      || name.hasPrefix("gemini-3-flash")
    {
      return [
        NativeReasoningOption(value: "", label: "Thinking: Default"),
        NativeReasoningOption(value: "minimal", label: "Thinking: Minimal"),
        NativeReasoningOption(value: "low", label: "Thinking: Low"),
        NativeReasoningOption(value: "medium", label: "Thinking: Medium"),
        NativeReasoningOption(value: "high", label: "Thinking: High"),
      ]
    }
    return [
      NativeReasoningOption(value: "", label: "Thinking: Default"),
      NativeReasoningOption(value: "low", label: "Thinking: Low"),
      NativeReasoningOption(value: "medium", label: "Thinking: Medium"),
      NativeReasoningOption(value: "high", label: "Thinking: High"),
    ]
  }
  var effectiveNativeReasoningEffort: String {
    guard nativeReasoningOptions.contains(where: { $0.value == reasoningEffort }) else { return "" }
    return reasoningEffort
  }
  let draftStore = DraftStore()
  let reviewCommentStore = ReviewCommentStore()
  /// Review comments waiting to be sent, per thread.
  lazy var pendingComments = PendingCommentStore(defaults: preferences)
  /// Plan and provider health derived from `events`, recomputed only when they change.
  let eventDerivations = EventDerivations()
  var draft: String {
    get { draftStore.text }
    set {
      guard draftStore.text != newValue else { return }
      draftStore.text = newValue
      scheduleDraftSave()
    }
  }
  @Published var interactionMode = "code" { didSet { scheduleDraftSave() } }
  @Published var permissionMode = PermissionMemory.fallback {
    didSet {
      guard !restoringComposer, !projectID.isEmpty else { return }
      guard PermissionMemory.modes.contains(permissionMode) else {
        permissionMode = PermissionMemory.fallback
        return
      }
      guard permissionMode != oldValue else { return }
      PermissionMemory.store(permissionMode, composerKey: composerKey, defaults: preferences)
      pushACPSessionPermission()
    }
  }
  @Published var repositoryPanels: [String] = []
  @Published var repositoryLayoutName = ""
  // Cursor notifications arrive for every keystroke and selection movement.
  // Keep them local to the composer rather than invalidating the workspace.
  var mentionPrefix: String {
    get { draftStore.cursorPrefix }
    set {
      guard draftStore.cursorPrefix != newValue else { return }
      draftStore.cursorPrefix = newValue
    }
  }
  @Published var contextWindow = "" { didSet { scheduleDraftSave() } }
  @Published var summarizeContext = false { didSet { scheduleDraftSave() } }
  @Published var contextFiles: [String] = [] { didSet { scheduleDraftSave() } }
  @Published var imageAttachments: [[String: Any]] = [] { didSet { scheduleDraftSave() } }
  @Published var taskQueue: [String: Any] = [:]
  private var lastQueueJob = ""
  @Published var accentChoice = NativeAccent.graphite.rawValue {
    didSet { preferences.set(accentChoice, forKey: NativeAccent.preferenceKey) }
  }
  @Published var customAccentHex = "#777777" {
    didSet { preferences.set(customAccentHex, forKey: NativeAccent.customKey) }
  }
  @Published var theme = "dark"
  @Published var superagents: [[String: Any]] = []
  @Published var activeSuperagentID = "" {
    didSet {
      if oldValue != activeSuperagentID {
        includedAgentRole = ""
      }
    }
  }
  @Published var skipAgentMemory = false {
    didSet {
      if skipAgentMemory { includedAgentRole = "" }
      if oldValue != skipAgentMemory { scheduleDraftSave() }
    }
  }
  @Published var includedAgentRole = ""
  @Published var superagentMode = "inherit"
  @Published var showCreateSuperagent = false
  @Published var createSuperagentSessionID = ""
  @Published var showSuperagentInspector = false
  @Published var inspectedSuperagentID = ""
  @Published var showQuorumReview = false
  @Published var workflowToOpen = ""
  @Published var quorumDraft = ""
  @Published var showProjectDesk = false
  @Published var showQuorumWorkflow = false
  @Published var quorumReceiptsByScope: [String: [String: Any]] = [:]
  @Published var busy = false
  @Published var candidate: [String: Any] = [:]
  private var poller: Task<Void, Never>?
  private var detailGeneration = 0
  private var detailRequests = Set<String>()
  private struct PreferenceWrite {
    var values: [(String, String)]
    var syncConnection: Bool
  }
  private var pendingPreferences: PreferenceWrite?
  private var writingPreferences = false
  private var projectGeneration = 0
  private var gitGeneration = 0
  private var filesGeneration = 0
  private var projectRefresh: Task<Void, Never>?
  var isACP: Bool {
    harnesses.first(where: { string($0, "id") == harness })?["desktop_kind"] as? String == "acp"
  }
  var isRemote: Bool {
    let kind = string(harnesses.first(where: { string($0, "id") == harness }) ?? [:], "kind")
    return kind == "uhp" || kind == "a2a"
  }
  var canContinueConversation: Bool {
    if string(detail, "kind") == "compaction" { return canContinue }
    let task = string(detail, "kind") == "task"
    let finished = ["completed", "failed", "cancelled", "interrupted"].contains(string(detail, "status"))
    return task && finished
  }
  var canContinue: Bool {
    let result = detail["result"] as? [String: Any] ?? [:]
    return string(detail, "status") == "completed"
      && (result["native_continuity"] as? Bool == true || result["acp_continuity"] as? Bool == true
        || result["remote_continuity"] as? Bool == true || result["vendor_continuity"] as? Bool == true)
  }
  @Published var conversationHistory: [[String: Any]] = []
  @Published var earlierHistory = ""
  @Published var loadingHistory = false
  private var restoreSelectedConnection = false
  private var adoptPhoneConnection = false
  func loadConversationHistory(earlier: Bool = false) async {
    let id = selectedJob
    let generation = detailGeneration
    guard !id.isEmpty, !loadingHistory else { return }
    loadingHistory = true
    defer { if generation == detailGeneration { loadingHistory = false } }
    do {
      var params: [String: Any] = ["id": id]
      if earlier { params["before"] = earlierHistory }
      let result = try await engine.call("conversations.get", params) as? [String: Any] ?? [:]
      guard id == selectedJob, generation == detailGeneration else { return }
      if loadingConversationDraft, let identity = result["conversation_id"] as? String, !identity.isEmpty {
        loadingConversationDraft = false
        restoreComposer(conversationID: identity)
        restoreSessionDestination()
      }
      let turns = result["turns"] as? [[String: Any]] ?? []
      // A follow-up already has the previous turns on screen. An empty page
      // must not replace them, or the conversation disappears until the next load.
      if !earlier && turns.isEmpty && !conversationHistory.isEmpty { return }
      conversationHistory = earlier ? turns + conversationHistory : turns
      earlierHistory = string(result, "earlier")
    } catch {
      if id == selectedJob, generation == detailGeneration { self.error = error.localizedDescription }
    }
  }
  var isManaged: Bool {
    isACP
      || harnesses.first(where: { string($0, "id") == harness })?["desktop_kind"] as? String
        == "connection"
  }
  var hasCLIControls: Bool {
    isManaged && !isRemote && !harness.hasPrefix("local-harness:")
      && !harness.hasPrefix("vendor-key:")
  }
  /// Ask, Plan, and Full are enforceable only when this backend pauses for them.
  var enforcesSessionControls: Bool {
    guard !isManaged, !connectionDisconnected else { return false }
    let row = harnesses.first { string($0, "id") == harness } ?? [:]
    return row["enforces_session_controls"] as? Bool == true
  }
  /// The route already chosen in the app, for a reviewed Super Agent draft.
  var reviewedModelRoute: [String: Any]? {
    let selected = model.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !selected.isEmpty, !isManaged, !connectionDisconnected else { return nil }
    switch provider {
    case "ollama", "lmstudio", "mlx", "ds4", "llama.cpp":
      return ["source": "local", "engine": provider, "model": selected]
    case "llamacpp":
      return ["source": "local", "engine": "llama.cpp", "model": selected]
    case "", "agent":
      return nil
    default:
      return ["source": "provider", "provider": provider, "model": selected]
    }
  }
  var connectionDisconnected: Bool { harness == "disconnected" }
  /// Detach the selected route without logging out of vendor-owned accounts or deleting history.
  func disconnectConnection() {
    welcomeProviderRoute = nil
    guard !anyActive, !busy else { return }
    chooseHarness("disconnected")
    provider = ""
    model = ""
    agentModel = ""
    agentMode = ""
    agentConfig = [:]
    connectionMetadata = [:]
    routeStatus = [:]
    savePreferences()
  }
  func chooseConnection(_ route: [String: Any], verified: [String: Any]? = nil) {
    guard !active, !busy else { notice = "Finish or stop the current response before switching agents."; return }
    let id = string(route, "id")
    if let index = harnesses.firstIndex(where: { string($0, "id") == id }) {
      harnesses[index] = route
    } else {
      harnesses.append(route)
    }
    chooseHarness(id)
    interactionMode = "code"
    finishConnectionSelection()
    if let verified, verifiedACPConnection(route: route, metadata: verified,
      policy: string(route, "desktop_kind") == "acp" ? acpPolicy(for: id) : nil, project: projectID) {
      connectionMetadata[id] = verified
      routeStatus = ["state": "connected", "message": string(verified, "message")]
    } else { perform { await self.checkManagedConnection() } }
  }
  func checkManagedConnection() async {
    guard isManaged, !projectID.isEmpty else { return }
    if isRemote || harness.hasPrefix("vendor-key:") {
      await checkRoute()
      return
    }
    let reference = harness
    let checkedProject = projectID
    let checkedPolicy = acpPolicy(for: reference)
    connectionGeneration += 1
    let generation = connectionGeneration
    checkingConnection = true
    routeStatus = ["state": "checking", "message": "Checking agent connection…"]
    var operation = ""
    defer { if generation == connectionGeneration { checkingConnection = false } }
    do {
      let response = try await engine.call("connect.auth.start", [
        "action": "probe", "project": projectID, "reference": reference,
        "protocol_policy": checkedPolicy.rawValue,
      ]) as? [String: Any] ?? [:]
      operation = string(response, "id")
      guard !operation.isEmpty else { throw EngineError(message: "Connection check could not start.") }
      for _ in 0..<200 {
        guard generation == connectionGeneration, reference == harness, checkedPolicy == acpPolicy(for: reference) else {
          _ = try? await engine.call("connect.auth.cancel", ["id": operation])
          return
        }
        let result = try await engine.call("connect.auth.poll", ["id": operation]) as? [String: Any] ?? [:]
        guard generation == connectionGeneration, reference == harness, checkedProject == projectID,
          checkedPolicy == acpPolicy(for: reference) else {
          _ = try? await engine.call("connect.auth.cancel", ["id": operation])
          return
        }
        if string(result, "state") == "completed" {
          let metadata = result["result"] as? [String: Any] ?? [:]
          connectionMetadata[reference] = metadata
          routeStatus = ["state": metadata["connected"] as? Bool == true ? "connected" : string(metadata, "state", "configured"),
                         "message": string(metadata, "message")]
          return
        }
        if string(result, "state") != "running" {
          throw EngineError(message: (result["messages"] as? [String] ?? []).last ?? "Connection check failed.")
        }
        try await Task.sleep(for: .milliseconds(250))
      }
      _ = try? await engine.call("connect.auth.cancel", ["id": operation])
      throw EngineError(message: "Connection check timed out. Check the agent's sign-in and try again.")
    } catch {
      if generation == connectionGeneration && reference == harness && checkedProject == projectID {
        var metadata = connectionMetadata[reference] ?? [:]
        metadata["last_check_error"] = error.localizedDescription
        connectionMetadata[reference] = metadata
        routeStatus = ["state": "connection-failed", "ready": false, "message": error.localizedDescription]
      }
    }
  }
  func cancelConnectionCheck() {
    guard checkingConnection else { return }
    connectionGeneration += 1
    checkingConnection = false
    routeStatus = ["state": "check-cancelled", "message": "Connection check cancelled. You can check again when ready."]
  }
  var projectID: String { string(project, "id") }
  var projectJobs: [[String: Any]] { jobs.filter { string($0, "project") == projectID } }
  var recentConversations: [[String: Any]] { groupedRecentRuns(projectJobs) }
  var selectedConversationID: String {
    if !composerConversationID.isEmpty { return composerConversationID }
    let selected = jobs.first { string($0, "id") == selectedJob } ?? [:]
    return string(selected, "conversation_id", selectedJob)
  }
  var active: Bool {
    let live: Set<String> = ["running", "needs_approval", "queued", "cancelling"]
    // A local server job stays running while Ollama or LM Studio is up. It is not an agent turn.
    if string(detail, "kind") == "local" { return false }
    let detailStatus = string(detail, "status")
    if !detailStatus.isEmpty { return live.contains(detailStatus) }
    guard !selectedJob.isEmpty, let row = jobs.first(where: { string($0, "id") == selectedJob }) else {
      return false
    }
    if string(row, "kind") == "local" { return false }
    return live.contains(string(row, "status"))
  }
  /// The agent has sent its final answer. The worker is only sealing the
  /// checkpoint and exiting, so it still holds the workspace, but nothing is
  /// working for the person any more.
  var turnAnswered: Bool {
    guard string(detail, "kind") == "task", activityStatus == "running" else { return false }
    if detail["answered"] as? Bool == true { return true }
    return events.suffix(8).contains { string($0, "type") == "result" }
  }
  /// Working indicators and Stop follow the answer, not the worker process.
  var showsWorking: Bool { active && !turnAnswered && !acpForegroundIdle }
  var finishingTurn: Bool { active && turnAnswered && !acpForegroundIdle }
  /// Detail loads after the jobs list. The working bar uses the list status until then.
  var activityStatus: String {
    let detailStatus = string(detail, "status")
    if !detailStatus.isEmpty { return detailStatus }
    guard !selectedJob.isEmpty, let row = jobs.first(where: { string($0, "id") == selectedJob }) else {
      return ""
    }
    return string(row, "status")
  }
  var anyActive: Bool {
    jobs.contains {
      ["running", "needs_approval", "queued", "cancelling"].contains(string($0, "status"))
    }
  }
  func hasActiveWork(project: String) -> Bool {
    jobs.contains { string($0, "project") == project && ["running", "needs_approval", "queued", "cancelling"].contains(string($0, "status")) }
  }
  var blockingProjectRun: [String: Any]? {
    activeProjectRunRow(in: jobs, projectID: projectID, excluding: selectedJob)
  }
  var selectedConversationActiveRun: [String: Any]? {
    guard let run = blockingProjectRun else { return nil }
    let conversation = selectedConversationID
    guard !conversation.isEmpty else { return nil }
    return string(run, "conversation_id", string(run, "id")) == conversation ? run : nil
  }
  func openActiveRun(_ run: [String: Any]) {
    let id = string(run, "id")
    guard !id.isEmpty else { return }
    selectJob(id, restoreConnection: false, conversationID: string(run, "conversation_id", id))
  }

  func perform(_ action: @escaping @MainActor () async throws -> Void) {
    Task { do { try await action() } catch { self.error = error.localizedDescription } }
  }
  func boot() async {
    guard !connected else { return }
    do {
      engine.onExit = { [weak self] in self?.connected = false }
      try engine.start()
      backgroundEngineMode = engine.backgroundMode
      _ = try await engine.call("hello")
      connected = true
      capabilities = try await engine.call("capabilities") as? [String: Any] ?? [:]
      let settings = try await engine.call("settings.get") as? [String: Any] ?? [:]
      // A fresh blank thread always starts without a remembered account.
      resetThreadConnection()
      theme = string(settings, "theme", "dark")
      reasoningEffort = string(settings, "reasoning_effort")
      if let limit = Int(string(settings, "local_output_tokens")), [1024, 2048, 4096, 8192].contains(limit) {
        localOutputTokens = limit
      }
      savedCredentialProviders = settings["credential_providers"] as? [String] ?? []
      // Load only the list of saved providers at launch. Reading a legacy
      // login-keychain item can show an access dialog even with a silent LAContext.
      await refreshProviders()
      projects = try await engine.call("projects.list") as? [[String: Any]] ?? []
      packs = try await engine.call("evals.packs") as? [[String: Any]] ?? []
      let args = ProcessInfo.processInfo.arguments
      try await openStartupProject(arguments: args)
      // Welcome must not inventory local model caches or probe a remembered account.
      // Local AI / connection setup performs that discovery on explicit navigation.
      // Hosted model lists other than Doubleword start in the background.
      // Doubleword waits until the person opens it.
      prepareModelCatalog()
      await refreshJobs()
      await refreshRemoteAccessState()
      poller = Task { [weak self] in
        var nextJobs = ContinuousClock.now
        while !Task.isCancelled {
          guard let self, self.connected else { return }
          // 30ms (~33fps) while streaming so tokens feel immediate instead of choppy.
          do { try await Task.sleep(for: self.active ? .milliseconds(30) : .seconds(1)) }
          catch { return }
          guard !Task.isCancelled else { return }
          if ContinuousClock.now >= nextJobs {
            await self.refreshJobs()
            // No phone checks at all while private remote access is off. The flag is
            // set at launch and whenever Remote Access settings start or stop it.
            if self.remoteAccessRunning && !self.projectID.isEmpty { await self.applyPhoneConnection() }
            nextJobs = ContinuousClock.now.advanced(by: self.anyActive ? .seconds(1) : .seconds(3))
          }
          if self.activityLoadError.isEmpty && (self.active || self.hasMoreRunEvents || self.eventStreamOpen) {
            await self.refreshDetail()
          }
        }
      }
      if args.contains("--factory-smoke-test") { await smokeFactoryStudio() }
      else if args.contains("--factory-ofs-inspect") { await inspectFactoryOFS() }
      else if args.contains("--factory-demo-inspect") { await inspectFactoryDemo() }
      else if args.contains("--factory-suite-inspect") { await inspectFactorySuite() }
      else if args.contains("--factory-feedback-inspect") { await inspectFactoryFeedback() }
      else if args.contains("--factory-export-inspect") { await inspectFactoryExport() }
      else if args.contains("--factory-acceptance-inspect") { await inspectFactoryAcceptance() }
      else if args.contains("--factory-navigation-inspect") || args.contains("--factory-guided-inspect") { await inspectFactoryNavigation() }
      else if args.contains("--factory-operations-inspect") { await inspectFactoryOperations() }
      else if args.contains("--factory-optimization-inspect") { await inspectFactoryOptimization() }
      else if args.contains("--smoke-test") {
        if args.contains("--welcome-only") { await smokeWelcomeStartup() }
        else { await smokeTest() }
      }
    } catch { self.error = error.localizedDescription }
  }
  func openStartupProject(arguments: [String]) async throws {
    // Loading recovery and recents must not navigate away from Welcome.
    // Explicit launch targets (including the smoke fixture) remain supported.
    guard let index = arguments.firstIndex(of: "--project"), arguments.count > index + 1,
      !arguments[index + 1].hasPrefix("--"), !arguments[index + 1].isEmpty else { return }
    try await open(arguments[index + 1])
  }
  func chooseProject() { chooseProject(openFolder: openProjectInAgentSpace) }

  func openProjectInAgentSpace(_ path: String) {
    perform { try await self.open(path, landing: .agentSpace) }
  }
  func openProjectInFactory(_ path: String) {
    perform { try await self.open(path, landing: .factory) }
  }

  func chooseProject(openFolder: (String) -> Void) {
    guard !openingProject, !restoringNavigation else { return }
    let panel = NSOpenPanel()
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.allowsMultipleSelection = false
    panel.prompt = "Open project"
    panel.message = "Choose the folder of one project, such as a Git repository. Avoid your home folder or folders like Documents, which can trigger macOS privacy prompts."
    guard panel.runModal() == .OK, let url = panel.url else { return }
    if let reason = broadProjectFolderReason(url.path),
      !confirm(
        "Open this folder as a project?", reason
          + " The agent may read files across it, and macOS can ask for access to Music, Photos, Contacts or other apps. Choose a single project folder inside it instead, or open it anyway.",
        button: "Open anyway")
    {
      return
    }
    openFolder(url.path)
  }
  enum ProjectLanding {
    case workspace
    case agentSpace
    case factory
  }

  func open(_ path: String, recordHistory: Bool = true, expectedProjectID: String? = nil,
    landing: ProjectLanding = .workspace) async throws {
    guard !openingProject else { throw EngineError(message: "Wait for the current project to finish opening.") }
    saveDraft(flush: false)
    let previous = currentDestination
    let savedDestinations = recoverySnapshot.projectDestinations
    projectGeneration += 1
    detailGeneration += 1
    connectionGeneration += 1
    checkingConnection = false
    let generation = projectGeneration
    openingProject = true
    defer {
      if generation == projectGeneration {
        openingProject = false
        loadingHistory = false
        persistDestination()
      }
    }
    // Load everything before replacing the visible project. A failed request
    // must leave the previous destination and both projects' drafts intact.
    let opened = try await engine.call("projects.open", ["path": path]) as? [String: Any] ?? [:]
    let openedID = string(opened, "id")
    guard !openedID.isEmpty else { throw EngineError(message: "The engine did not return a project identity.") }
    if let expectedProjectID, openedID != expectedProjectID {
      throw EngineError(message: "The project identity changed. Open it manually to inspect saved drafts.")
    }
    let nextProjects = try await engine.call("projects.list") as? [[String: Any]] ?? []
    let params: [String: Any] = ["project": openedID]
    let definitions = try await engine.call("harnesses.list", params) as? [[String: Any]] ?? []
    let index = try await engine.call("hub.list", params) as? [String: Any] ?? [:]
    let routes = try await engine.call("routes.list", params) as? [[String: Any]] ?? []
    let nextForks = try await engine.call("threads.fork.list", params) as? [[String: Any]] ?? []
    var nextHarnesses = definitions + routes
    for entry in UserDefaults.standard.stringArray(forKey: "nativeVendorKeys") ?? [] {
      if let key = try? credentialStore.read("vendor:" + entry, prompt: false),
        let route = try? await engine.call("connect.vendor.key", ["project": openedID, "entry": entry, "key": key]) as? [String: Any] {
        nextHarnesses.append(route)
      }
    }
    if UserDefaults.standard.bool(forKey: "nativeSystemOneKey"),
      let key = try? credentialStore.read("systemone", prompt: false) {
      _ = try? await engine.call("connect.systemone.key", ["key": key])
    }
    for provider in UserDefaults.standard.stringArray(forKey: "nativeSystemOneProviders") ?? [] {
      guard ["typesafe", "google", "openai"].contains(provider) else { continue }
      let identity = provider == "typesafe" ? "systemone" : "systemone:" + provider
      if let key = try? credentialStore.read(identity, prompt: false) {
        _ = try? await engine.call("connect.systemone.key", ["provider": provider, "key": key])
      }
    }
    await restoreWebSearchKeys()
    let settings = try await engine.call("settings.get") as? [String: Any] ?? [:]
    guard generation == projectGeneration else { return }
    if recordHistory { recordNavigation(previous) }
    let wasRestoring = restoringNavigation
    restoringNavigation = true
    defer { restoringNavigation = wasRestoring }
    activeSuperagentID = ""
    superagentMode = "inherit"
    includedAgentRole = ""
    skipAgentMemory = false
    project = opened
    forkWorkspaces = nextForks
    selectedJob = ""
    composerConversationID = ""
    loadingConversationDraft = false
    selectedFile = ""
    resetWorkbenchPanels()
    checkpointID = ""
    checkpointPath = ""
    reviewSelection = ReviewSelection()
    conversationHistory = []
    earlierHistory = ""
    loadingHistory = false
    contextFiles = []
    imageAttachments = []
    taskQueue = [:]
    executionRecovery = [:]
    lastQueueJob = ""
    detail = [:]
    events = []
    eventCursor = 0
    hasMoreRunEvents = false
    omittedRunEvents = 0
    eventStreamOpen = false
    activityLoadError = ""
    candidate = [:]
    git = [:]
    files = []
    repositoryPanels = []
    repositoryLayoutName = ""
    mentionPrefix = ""
    connectionMetadata = [:]
    projects = nextProjects
    harnesses = nextHarnesses
    hub = index["items"] as? [[String: Any]] ?? []
    if !connectionDisconnected, !harnesses.contains(where: { string($0, "id") == harness }), let first = definitions.first {
      harness = string(first, "id")
    }
    migrateLegacyDraft(settings: settings)
    restoreComposer(conversationID: "")
    section = "Workspace"
    if recordHistory, landing == .workspace, let saved = savedDestinations[projectID] {
      applyDestination(saved)
    }
    if landing == .factory { section = "Factory Studio" }
    showWelcome = false
    if selectedJob.isEmpty {
      resetThreadConnection()
      if let route = welcomeProviderRoute {
        welcomeProviderRoute = nil
        chooseModelRoute(route.provider, route.model)
        perform { await self.checkRoute() }
      }
    }
    perform {
      await self.refreshGit()
      await self.loadRepositoryLayout()
    }
    if isManaged && recordHistory { perform { await self.checkManagedConnection() } }
  }
  func chooseHarness(_ id: String, restoreRemembered: Bool = true) {
    if threadGuest != nil { chooseThreadGuest(nil) }
    let previousACP = isManaged
    let changed = harness != id
    if changed {
      rememberCurrentRoute()
      connectionGeneration += 1
      checkingConnection = false
      routeStatus = [:]
      agentModel = ""
      agentMode = ""
      agentConfig = [:]
    }
    harness = id
    if interactionMode == "plan" && !enforcesSessionControls { interactionMode = "code" }
    if changed && isManaged {
      provider = "agent"
      model = ""
    } else if changed && previousACP {
      provider = "openai"
      model = ""
    }
    if changed && restoreRemembered,
      let choices = preferences.dictionary(forKey: "nativeRouteChoices:" + projectID),
      let choice = choices[id] as? [String: Any] {
      provider = string(choice, "provider", provider)
      model = string(choice, "model", model)
      agentModel = string(choice, "agentModel")
      agentMode = string(choice, "agentMode")
      agentConfig = choice["agentConfig"] as? [String: String] ?? [:]
    }
    if id.hasPrefix("local-harness:"), let local = harnesses.first(where: { string($0, "id") == id }) {
      provider = string(local, "local_provider", provider)
      model = string(local, "local_model", model)
    }
    // Apple on-device always uses the system model, even when a remembered route names another provider.
    if id == "apple-local" {
      provider = "apple-foundation"
      model = "system-on-device"
    }
    savePreferences()
  }
  /// Load a just-connected local model so the first prompt does not wait on a cold start.
  func warmLocalModel(endpoint: String, model: String, server: String) async throws {
    let started = try await self.engine.call("local.models.warm", [
      "endpoint": endpoint, "model": model, "engine": server,
    ]) as? [String: Any] ?? [:]
    if string(started, "status") == "completed" { return }
    let id = string(started, "id")
    guard !id.isEmpty else { throw EngineError(message: "Could not warm the model.") }
    for _ in 0..<200 {
      try await Task.sleep(for: .seconds(1))
      try Task.checkCancellation()
      let status = try await self.engine.call("local.models.warm.status", ["id": id]) as? [String: Any] ?? [:]
      let state = string(status, "status")
      if state == "completed" { return }
      if state == "failed" {
        throw EngineError(message: string(status, "error", "The model did not finish warming up."))
      }
    }
    throw EngineError(message: "The model is still warming up. Your first question may take longer.")
  }
  func supportsCodeGem(provider: String, model: String) -> Bool {
    let normalizedProvider = provider.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    let name = model.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
      .split(separator: "/").last.map(String.init) ?? ""
    guard !name.isEmpty else { return false }
    if normalizedProvider == "google" || normalizedProvider == "gemini" {
      return name.hasPrefix("gemini") || name.hasPrefix("gemma-4-")
    }
    if ["ollama", "lmstudio", "llamacpp", "vllm"].contains(normalizedProvider) {
      return name.hasPrefix("gemma") || name.hasPrefix("codegemma")
    }
    return false
  }
  func chooseModelRoute(_ provider: String, _ model: String, preserveHarness: Bool = false) {
    if threadGuest != nil { chooseThreadGuest(nil) }
    // A Silicon-based coding harness, such as a project harness that inherits silicon, keeps Apple.
    let keepsAppleHarness = provider == "apple-foundation" && interactionMode != "chat"
      && harnessIsAppleCompatible(harness)
    let codeGemAvailable = harnesses.contains { string($0, "id") == "codegem" }
    let defaultSwitchableHarness = isManaged || connectionDisconnected
      || harness.hasPrefix("local-harness:")
      || ["workbench", "core", "superqode", "codegem", "apple-local", "no-tool"].contains(harness)
    if !preserveHarness && provider == "apple-foundation" && !keepsAppleHarness {
      chooseHarness(interactionMode == "chat" ? "no-tool" : "apple-local", restoreRemembered: false)
    } else if !preserveHarness && interactionMode != "chat" && codeGemAvailable
      && defaultSwitchableHarness && supportsCodeGem(provider: provider, model: model)
    {
      // Make CodeGem the de facto native harness for Google Gemini and Gemma models.
      chooseHarness("codegem", restoreRemembered: false)
    } else if !preserveHarness && (
      isManaged || connectionDisconnected || harness.hasPrefix("local-harness:")
        || (harness == "apple-local" && provider != "apple-foundation")
        || (harness == "codegem" && !supportsCodeGem(provider: provider, model: model))
    ) {
      chooseHarness(
        harnesses.first(where: { string($0, "id") == "workbench" })?.projectRowID
          ?? harnesses.first(where: { string($0, "id") == "core" })?.projectRowID
          ?? harnesses.first(where: { string($0, "desktop_kind").isEmpty })?.projectRowID ?? "workbench")
    }
    self.provider = provider
    self.model = model
    savePreferences()
  }
  func chooseAppleModel(development: Bool, codingHarness: String = "apple-local") {
    interactionMode = development ? "code" : "chat"
    chooseHarness(development ? codingHarness : "no-tool", restoreRemembered: false)
    provider = "apple-foundation"
    model = "system-on-device"
    savePreferences()
    finishConnectionSelection()
  }
  func clearLocalModelBinding() async throws {
    _ = try await engine.call("local.models.clear_binding", ["project": projectID, "provider": provider, "model": model])
    verifiedRoute = ""
    await checkRoute()
    notice = "Local endpoint binding cleared. Future requests use the provider configuration."
  }
  /// Whether private remote access is on. Set at launch and by Remote Access settings.
  @Published var remoteAccessRunning = false
  /// A phone run in a conversation the Mac does not have open. Shown as a banner, never auto-opened.
  @Published var phoneRunBanner: [String: Any] = [:]
  /// Last phone revision applied per project. Seeded from the engine on first sight so an
  /// older phone change never overwrites the Mac's saved harness at launch.
  private var appliedPhoneRevisions: [String: Int] = [:]
  private var applyingPhoneConnection = false

  func refreshRemoteAccessState() async {
    guard let status = try? await engine.call("remote.status") as? [String: Any] else { return }
    remoteAccessRunning = status["running"] as? Bool == true
    KeepMacAwake.shared.sync(remoteRunning: remoteAccessRunning)
    seedPhoneRevisions(status["profiles"] as? [[String: Any]] ?? [])
  }

  private func seedPhoneRevisions(_ profiles: [[String: Any]]) {
    for profile in profiles {
      let project = string(profile, "project")
      if !project.isEmpty && appliedPhoneRevisions[project] == nil {
        appliedPhoneRevisions[project] = (profile["revision"] as? NSNumber)?.intValue ?? 0
      }
    }
  }

  private func reportSyncIssue(_ message: String) {
    remoteSyncLog.error("\(message, privacy: .public)")
    notice = message
  }

  func syncSharedProjectConnection() async {
    guard remoteAccessRunning, !applyingPhoneConnection, !projectID.isEmpty, !connectionDisconnected else { return }
    let status: [String: Any]
    do { status = try await engine.call("remote.status") as? [String: Any] ?? [:] }
    catch { reportSyncIssue("Couldn’t check the phone's shared project. " + error.localizedDescription); return }
    guard let profiles = status["profiles"] as? [[String: Any]],
      let existing = profiles.first(where: { string($0, "project") == projectID }) else { return }
    if string(existing, "harness") == harness && string(existing, "provider") == provider
      && string(existing, "model") == model { return }
    do {
      let saved = try await engine.call("remote.profiles.save", [
        "project": projectID, "name": string(existing, "name", string(project, "name")),
        "harness": harness, "provider": provider, "model": model,
        // The engine treats a missing value as Local only. Keep the same default here.
        "local_only": existing["local_only"] as? Bool ?? true, "source": "mac",
      ]) as? [String: Any] ?? [:]
      appliedPhoneRevisions[projectID] = (saved["revision"] as? NSNumber)?.intValue
        ?? appliedPhoneRevisions[projectID]
    } catch {
      reportSyncIssue("The phone still uses the earlier harness for this project. " + error.localizedDescription)
    }
  }

  func applyPhoneConnection() async {
    guard !applyingPhoneConnection, !projectID.isEmpty else { return }
    let status: [String: Any]
    do { status = try await engine.call("remote.status") as? [String: Any] ?? [:] }
    catch { remoteSyncLog.error("remote.status failed: \(error.localizedDescription, privacy: .public)"); return }
    remoteAccessRunning = status["running"] as? Bool == true
    let profiles = status["profiles"] as? [[String: Any]] ?? []
    seedPhoneRevisions(profiles)
    guard remoteAccessRunning,
      let profile = profiles.first(where: { string($0, "project") == projectID }),
      let selection = phoneConnection(fromProfile: profile) else { return }
    let revision = (profile["revision"] as? NSNumber)?.intValue ?? 0
    guard revision > appliedPhoneRevisions[projectID, default: 0] else { return }
    appliedPhoneRevisions[projectID] = revision
    adoptPhoneSelection(selection)
  }

  /// Show the iPhone's harness and model on this Mac without writing that choice back as the Mac's.
  func adoptPhoneSelection(_ selection: PhoneConnectionSelection) {
    guard !selection.harness.isEmpty, !projectID.isEmpty else { return }
    applyingPhoneConnection = true
    defer { applyingPhoneConnection = false }
    if selection.harness != harness {
      chooseHarness(selection.harness, restoreRemembered: false)
    }
    provider = selection.provider
    model = selection.model
    if !selection.mode.isEmpty { interactionMode = selection.mode }
    if let agentModel = selection.agentModel { self.agentModel = agentModel }
    if let agentMode = selection.agentMode { self.agentMode = agentMode }
    if let agentConfig = selection.agentConfig { self.agentConfig = agentConfig }
    rememberCurrentRoute()
    savePreferences()
    if !harnesses.contains(where: { string($0, "id") == selection.harness }) {
      perform { try? await self.refreshDefinitions() }
    }
  }

  private func rememberCurrentRoute() {
    // Remember the route even before a project opens; the key matches the restore lookup.
    guard !harness.isEmpty else { return }
    let key = "nativeRouteChoices:" + projectID
    var choices = preferences.dictionary(forKey: key) ?? [:]
    choices[harness] = [
      "provider": provider, "model": model,
      "agentModel": agentModel, "agentMode": agentMode, "agentConfig": agentConfig,
      "acpProtocolPolicy": acpProtocolPolicy.rawValue,
    ]
    preferences.set(choices, forKey: key)
  }

  func openPhoneRun() {
    let id = string(phoneRunBanner, "id")
    let conversation = string(phoneRunBanner, "conversation_id", id)
    phoneRunBanner = [:]
    guard !id.isEmpty else { return }
    selectJob(
      id, restoreConnection: false, conversationID: conversation, targetSection: "Workspace",
      adoptPhone: true)
  }

  func savePreferences() {
    pendingPreferences = PreferenceWrite(
      values: [
        ("provider", provider),
        ("model", model),
        ("harness", harness),
        ("reasoning_effort", reasoningEffort),
        ("local_output_tokens", String(localOutputTokens)),
        ("theme", theme),
      ],
      // A phone selection must not be saved back over the shared project as the Mac's choice.
      syncConnection: !applyingPhoneConnection)
    guard !writingPreferences else { return }
    writingPreferences = true
    perform {
      defer { self.writingPreferences = false }
      while let snapshot = self.pendingPreferences {
        self.pendingPreferences = nil
        let touchesConnection = snapshot.values.contains { ["provider", "model", "harness"].contains($0.0) }
        for (key, value) in snapshot.values {
          _ = try await self.engine.call("settings.set", ["key": key, "value": value])
        }
        if touchesConnection && snapshot.syncConnection { await self.syncSharedProjectConnection() }
      }
    }
  }
  func scheduleDraftSave() {
    guard !restoringComposer, !loadingConversationDraft, !openingProject, !restoringNavigation else { return }
    draftSaveTask?.cancel()
    draftSaveTask = Task {
      do { try await Task.sleep(for: .milliseconds(300)) } catch { return }
      self.saveDraft(flush: false)
    }
  }
  func saveDraft(flush: Bool = true) {
    draftSaveTask?.cancel()
    guard !projectID.isEmpty, !loadingConversationDraft, !restoringComposer,
      !openingProject, !restoringNavigation else { return }
    recoverySnapshot.composers[composerKey] = composerRecovery
    persistDestination()
    if flush { flushRecovery() }
  }

  /// Move an unsent prompt into the workspace just opened by Isolate draft.
  func moveDraftToOpenedWorkspace(
    text: String, files: [String], images: [[String: Any]], fromProject: String,
    fromComposerKey: String
  ) {
    guard !projectID.isEmpty, projectID != fromProject else { return }
    let root = URL(fileURLWithPath: string(project, "path")).resolvingSymlinksInPath()
    let split = TaskIsolation.handoff(files: files) { relative in
      let target = root.appendingPathComponent(relative).resolvingSymlinksInPath()
      return target.path.hasPrefix(root.path + "/") && FileManager.default.fileExists(atPath: target.path)
    }
    restoringComposer = true
    draft = text
    contextFiles = split.files
    imageAttachments = images
    restoringComposer = false
    saveDraft()
    let sourceKey = fromComposerKey
    if var source = recoverySnapshot.composers[sourceKey] {
      if source.text == text { source.text = "" }
      if source.files == files { source.files = split.dropped }
      let carried = images.map { string($0, "id") }
      if source.images.map({ $0["id"] ?? "" }) == carried { source.images = [] }
      recoverySnapshot.composers[sourceKey] = source
      flushRecovery()
    }
    notice = split.dropped.isEmpty
      ? "Isolated workspace opened. The unsent draft is here."
      : "Isolated workspace opened. The unsent draft is here. Files that are not in this worktree stayed behind."
  }

  func refreshJobs() async {
    do {
      let nextJobs = try await engine.call("jobs.list") as? [[String: Any]] ?? []
      if !NSArray(array: jobs).isEqual(to: nextJobs) { jobs = nextJobs }
      let alerts = try await engine.call("notifications.poll", ["after": threadNotifications.cursor]) as? [String: Any] ?? [:]
      noteUnreadThreads(alerts)
      threadNotifications.consume(alerts, selected: selectedJob, jobs: jobs)
      if !projectID.isEmpty {
        let queuedProject = projectID
        let nextQueue = try await engine.call("queue.list", ["project": queuedProject]) as? [String: Any] ?? [:]
        guard queuedProject == projectID else { return }
        if !NSDictionary(dictionary: taskQueue).isEqual(to: nextQueue) { taskQueue = nextQueue }
        let recovery = try await engine.call("execution.recovery", ["project": queuedProject]) as? [String: Any] ?? [:]
        guard queuedProject == projectID else { return }
        if !NSDictionary(dictionary: executionRecovery).isEqual(to: recovery) { executionRecovery = recovery }
        let forks = try await engine.call("threads.fork.list", ["project": queuedProject]) as? [[String: Any]] ?? []
        guard queuedProject == projectID else { return }
        if !NSArray(array: forkWorkspaces).isEqual(to: forks) { forkWorkspaces = forks }
        if let queued = (taskQueue["items"] as? [[String: Any]] ?? []).first(where: {
          string($0, "state") == "running"
        }) {
          let job = string(queued, "job")
          // Wait while the user is typing; the next poll opens the queued run.
          if !job.isEmpty && job != lastQueueJob && !userIsComposing {
            lastQueueJob = job
            selectJob(job)
          }
        }
      }
      if !connectionTestJob.isEmpty,
        let test = jobs.first(where: { string($0, "id") == connectionTestJob }),
        !["running", "needs_approval", "queued", "cancelling"].contains(string(test, "status"))
      {
        let passed = string(test, "status") == "completed"
        if connectionTestRoute == provider + "\n" + model
          && connectionTestGeneration == credentialGeneration
        {
          verifiedRoute = passed ? connectionTestRoute : ""
          routeStatus = [
            "ready": passed, "state": passed ? "execution-verified" : "test-failed",
            "message": passed
              ? "Model test passed on this Mac."
              : "Model test did not complete successfully. Inspect the recorded run for details.",
          ]
        }
        connectionTestJob = ""
      }
      if !projectID.isEmpty {
        let phoneTurn = phoneTurnToOpen(
          jobs: jobs, projectID: projectID, seen: seenPhoneJobs, includeFinished: primedPhoneJobs)
        if !phoneTurn.isEmpty, phoneTurn != selectedJob {
          let row = jobs.first { string($0, "id") == phoneTurn } ?? [:]
          let conversation = string(row, "conversation_id", phoneTurn)
          var presentation = phoneRunPresentation(
            turn: phoneTurn, conversation: conversation, selectedJob: selectedJob,
            selectedConversation: selectedConversationID, macActive: active
          )
          // Never move the user to another thread while they are typing.
          if presentation == .open, userIsComposing, conversation != selectedConversationID {
            presentation = .banner
          }
          switch presentation {
          case .open:
            phoneRunBanner = [:]
            seenPhoneJobs.insert(phoneTurn)
            selectJob(
              phoneTurn, restoreConnection: false, conversationID: conversation,
              targetSection: "Workspace", adoptPhone: true)
          case .banner:
            phoneRunBanner = [
              "id": phoneTurn, "conversation_id": conversation,
              "title": string(row, "conversation_title", string(row, "title", "New run")),
            ]
          case .none:
            break
          }
        }
        for row in jobs where string(row, "project") == projectID && !string(row, "phone_origin").isEmpty {
          seenPhoneJobs.insert(string(row, "id"))
        }
        primedPhoneJobs = true
      }
      if followConversationTip, !busy, !selectedJob.isEmpty {
        let row = jobs.first { string($0, "id") == selectedJob } ?? [:]
        let conversation = string(row, "conversation_id", selectedJob)
        let project = string(row, "project", projectID)
        let tip = conversationTipID(jobs: jobs, conversationID: conversation, projectID: project)
        if !tip.isEmpty, tip != selectedJob {
          let tipRow = jobs.first { string($0, "id") == tip } ?? [:]
          selectJob(
            tip, restoreConnection: false, conversationID: conversation,
            adoptPhone: !string(tipRow, "phone_origin").isEmpty)
        }
      }
    } catch {
      self.error = error.localizedDescription
    }
  }
  /// Mark threads unread when a run finishes or needs approval out of view.
  func noteUnreadThreads(_ alerts: [String: Any]) {
    let viewing = (NSApp?.isActive == true) && !showWelcome && WorkspaceNavigationGroup.usesCodingWorkspace(section)
    var next = unreadThreads
    if viewing { next.remove(selectedConversationID) }
    for item in alerts["items"] as? [[String: Any]] ?? [] {
      guard ["completed", "needs_approval", "failed", "interrupted"].contains(string(item, "status"))
      else { continue }
      let job = string(item, "job")
      let row = jobs.first { string($0, "id") == job } ?? [:]
      let thread = string(row, "conversation_id", job)
      if viewing && thread == selectedConversationID { continue }
      next.insert(thread)
    }
    if next != unreadThreads { unreadThreads = next }
  }
  func markThreadRead(_ thread: String) {
    if unreadThreads.contains(thread) { unreadThreads.remove(thread) }
  }
  /// Reset composer routing only; running jobs retain their own connections.
  func resetThreadConnection() {
    chooseThreadGuest(nil)
    connectionGeneration += 1
    connectionTestGeneration += 1
    checkingConnection = false
    restoreSelectedConnection = false
    harness = "disconnected"
    provider = ""
    model = ""
    agentModel = ""
    agentMode = ""
    agentConfig = [:]
    connectionMetadata = [:]
    routeStatus = [:]
    verifiedRoute = ""
  }

  private func openedConversationTip(_ id: String) -> Bool {
    guard !id.isEmpty else { return false }
    guard jobs.contains(where: { string($0, "id") == id }) else { return true }
    let row = jobs.first { string($0, "id") == id } ?? [:]
    let conversation = string(row, "conversation_id", id)
    let project = string(row, "project", projectID)
    return conversationTipID(jobs: jobs, conversationID: conversation, projectID: project) == id
  }

  func selectJob(_ id: String, restoreConnection: Bool = true,
    conversationID: String? = nil, recordHistory: Bool = true, targetSection: String? = nil,
    adoptPhone: Bool = false) {
    // Reselecting the current recorded turn is navigation, not a reload. Keep
    // its transcript, connection and draft mounted. New-thread actions and
    // explicit restoration still perform the complete reset below.
    if !id.isEmpty, id == selectedJob, restoreConnection, recordHistory,
      !loadingConversationDraft, conversationID == nil || conversationID == composerConversationID {
      if let targetSection { section = targetSection }
      if showWelcome { showWelcome = false }
      return
    }
    saveDraft(flush: false)
    if recordHistory, id != selectedJob || targetSection.map({ $0 != section }) == true {
      recordNavigation(currentDestination)
    }
    let wasRestoring = restoringNavigation
    restoringNavigation = true
    defer { restoringNavigation = wasRestoring; persistDestination() }
    superagentMode = "inherit"
    includedAgentRole = ""
    activeSuperagentID = jobs.first(where: {
      !id.isEmpty && string($0, "id") == id && string($0, "project") == projectID
    }).map { string($0, "superagent_id") } ?? ""
    var nextNavigation = navigationState
    nextNavigation.closeExpandedDrawer()
    if nextNavigation != navigationState { navigationState = nextNavigation }
    detailGeneration += 1
    restoreSelectedConnection = restoreConnection && !adoptPhone
    adoptPhoneConnection = adoptPhone
    let summary = projectJobs.first { string($0, "id") == id }
    let identity = conversationID ?? summary.map { string($0, "conversation_id", id) }
    // A follow-up is a new turn in the conversation already on screen. Parking
    // the visible turn keeps the transcript mounted while the new turn loads.
    let continuingConversation = !id.isEmpty && id != selectedJob
      && identity == composerConversationID && !composerConversationID.isEmpty
      && !loadingConversationDraft
    if continuingConversation {
      retainVisibleTurn()
      conversationHistory.removeAll { string($0, "id") == id }
    } else {
      conversationHistory = []
      earlierHistory = ""
      loadingHistory = false
    }
    selectedJob = id
    followConversationTip = openedConversationTip(id)
    markThreadRead(identity ?? id)
    let wasLoadingDraft = loadingConversationDraft
    loadingConversationDraft = !id.isEmpty && identity == nil
    // Following a conversation to its newest turn keeps the same composer. Do
    // not reload it, so text typed while the agent works stays put.
    if wasLoadingDraft || loadingConversationDraft || (identity ?? id) != composerConversationID {
      restoreComposer(conversationID: identity ?? id)
    }
    if let summary { rememberThreadTab(summary) }
    restoreSessionDestination()
    if let targetSection { section = targetSection }
    detail = [:]
    events = []
    eventCursor = 0
    hasMoreRunEvents = !id.isEmpty
    omittedRunEvents = 0
    eventStreamOpen = false
    activityLoadError = ""
    candidate = [:]
    if id.isEmpty && restoreConnection {
      resetThreadConnection()
    }
    if !id.isEmpty && connected { perform { await self.refreshDetail() } }
  }

  /// Keep the turn that is on screen when a later turn in the same conversation opens.
  private func retainVisibleTurn() {
    let id = selectedJob
    guard !id.isEmpty, !conversationHistory.contains(where: { string($0, "id") == id }) else { return }
    let request = detail["request"] as? [String: Any] ?? [:]
    let prompt = string(request, "prompt")
    let response = RunStats.responseText(events)
    guard !prompt.isEmpty || !response.isEmpty else { return }
    var turn: [String: Any] = [
      "id": id,
      "prompt": prompt,
      "response": response,
      "harness": string(request, "harness", harness),
      "status": string(detail, "status"),
      "model": RunStats.model(request),
    ]
    if let started = detail["started_at"] ?? detail["created"] { turn["started_at"] = started }
    if let finished = detail["finished_at"] { turn["finished_at"] = finished }
    if let usage = (detail["result"] as? [String: Any])?["usage_summary"] { turn["usage"] = usage }
    conversationHistory.append(turn)
  }

  /// Show the message that was just accepted before its run record arrives.
  func stageFollowUpTurn(id: String, prompt: String) {
    guard selectedJob == id, detail.isEmpty, !prompt.isEmpty else { return }
    detail = [
      "id": id,
      "kind": "task",
      "status": "running",
      "project": projectID,
      "request": [
        "prompt": prompt,
        "harness": harness,
        "provider": provider,
        "model": model,
      ],
    ]
  }

  func refreshDetail() async {
    guard !selectedJob.isEmpty else { return }
    let id = selectedJob
    let generation = detailGeneration
    let requestKey = "\(generation):\(id)"
    guard detailRequests.insert(requestKey).inserted else { return }
    defer { detailRequests.remove(requestKey) }
    activityLoadError = ""
    do {
      // Bound work per refresh so selection, cancellation and typing stay responsive.
      // The poller continues draining even after the run becomes terminal.
      for _ in 0..<4 {
        try Task.checkCancellation()
        let cursor = eventCursor
        let result =
          try await engine.call("jobs.get", ["id": id, "after": cursor]) as? [String: Any] ?? [:]
        guard id == selectedJob, generation == detailGeneration else { return }
        guard string(result, "project") == projectID else {
          throw EngineError(message: "This run belongs to a different project. Choose a run in the current project.")
        }
        let page = try JobEventPage(result, after: cursor)
        let firstLoad = detail.isEmpty
        // Staged follow-ups already have a transcript before their first event page.
        if superagentMode == "inherit", let engineer = result["superagent_id"] as? String {
          activeSuperagentID = engineer
        }
        if firstLoad { rememberThreadTab(result) }
        if firstLoad, loadingConversationDraft, let identity = result["conversation_id"] as? String, !identity.isEmpty {
          loadingConversationDraft = false
          restoreComposer(conversationID: identity)
          restoreSessionDestination()
        }
        guard id == selectedJob, generation == detailGeneration else { return }
        if firstLoad && adoptPhoneConnection,
          string(result, "kind") == "task", let request = result["request"] as? [String: Any],
          let selection = phoneConnection(fromJobRequest: request) {
          adoptPhoneConnection = false
          restoreSelectedConnection = false
          adoptPhoneSelection(selection)
        } else if firstLoad && restoreSelectedConnection,
          string(result, "kind") == "task", let request = result["request"] as? [String: Any] {
          restoreSelectedConnection = false
          if let guest = ThreadGuest(request: request) {
            chooseThreadGuest(guest)
          } else {
            chooseThreadGuest(nil)
            chooseHarness(string(request, "harness", harness))
            provider = string(request, "provider", provider)
            model = string(request, "model", model)
            interactionMode = recoverySnapshot.composers[composerKey]?.mode ?? string(request, "interaction_mode", "code")
            let options = request["acp_options"] as? [String: Any] ?? [:]
            agentModel = string(options, "model")
            agentMode = string(options, "mode")
            // The saved per-project/agent preference selects the next session.
            // Historical requests keep their recorded protocol without changing it.
            agentConfig = (options["config"] as? [String: Any] ?? [:]).reduce(into: [:]) { result, entry in
              if let value = entry.value as? String { result[entry.key] = value }
              else if let value = entry.value as? Bool { result[entry.key] = value ? "true" : "false" }
            }
            savePreferences()
          }
        }
        let previousStatus = string(detail, "status")
        var metadata = result
        metadata.removeValue(forKey: "events")
        if !NSDictionary(dictionary: detail).isEqual(to: metadata) { detail = metadata }
        eventCursor = page.nextSequence
        hasMoreRunEvents = page.hasMore
        eventStreamOpen = page.streamOpen
        if !page.events.isEmpty { events += page.events }
        if firstLoad && string(metadata, "kind") == "task" {
          await loadConversationHistory()
          guard id == selectedJob, generation == detailGeneration else { return }
        }
        if events.count > 1200 {
          // A subscribed Grok CLI turn emits one event per token, with thinking
          // notes between fragments. Fold the reply first. Dropping the oldest
          // raw events starts the conversation in the middle of a sentence.
          let retained = retainRunEvents(events, limit: 1200)
          if retained.replyTruncated { omittedRunEvents += retained.omitted }
          events = retained.events
        }
        let status = string(metadata, "status")
        if status != previousStatus, ["completed", "failed", "cancelled"].contains(status) {
          scheduleProjectRefresh()
        }
        if !hasMoreRunEvents { break }
      }
    } catch {
      if id == selectedJob, generation == detailGeneration {
        // Keep the unread cursor and continuation state so Retry resumes here.
        activityLoadError = error.localizedDescription
      }
    }
  }
  private func scheduleProjectRefresh() {
    projectRefresh?.cancel()
    projectRefresh = Task {
      do { try await Task.sleep(for: .milliseconds(150)) } catch { return }
      await self.refreshGit()
      guard !Task.isCancelled else { return }
      self.loadFiles()
    }
  }
  func refreshGit() async {
    gitGeneration += 1
    let generation = gitGeneration
    let id = projectID
    guard !id.isEmpty else { return }
    do {
      let status = try await engine.call("git.status", ["project": id]) as? [String: Any] ?? [:]
      guard id == projectID, generation == gitGeneration, !Task.isCancelled else { return }
      if !NSDictionary(dictionary: git).isEqual(to: status) { git = status }
    } catch { if id == projectID, generation == gitGeneration, !Task.isCancelled { git = ["error": error.localizedDescription] } }
  }
  func refreshModels() async {
    do {
      let inventory = try await engine.call("models.list") as? [String: Any] ?? [:]
      models = inventory["models"] as? [[String: Any]] ?? []
      hardware = inventory["hardware"] as? [String: Any] ?? [:]
    } catch { self.error = error.localizedDescription }
  }
  func refreshDefinitions() async throws {
    let id = projectID
    guard !id.isEmpty else { return }
    let definitions =
      try await engine.call("harnesses.list", ["project": id]) as? [[String: Any]] ?? []
    let routes = try await engine.call("routes.list", ["project": id]) as? [[String: Any]] ?? []
    guard id == projectID else { return }
    harnesses = definitions + routes
  }
  func refreshProviders() async {
    do { providers = try await engine.call("providers.list", ["compact": true]) as? [[String: Any]] ?? [] } catch {
      self.error = error.localizedDescription
    }
  }
  /// Check models.dev once this launch. The provider list keeps using the saved catalog until this finishes.
  func prepareModelCatalog() {
    guard modelCatalogTask == nil else { return }
    modelCatalogTask = Task { [weak self] in
      guard let self else { return }
      let result = (try? await engine.call("providers.catalog.refresh")) as? [String: Any] ?? [:]
      let status = string(result, "status", "offline")
      if status == "downloaded" {
        await refreshProviders()
        modelCatalogRevision += 1
      }
      modelCatalogStatus = status
    }
  }
  func checkRoute() async {
    guard !connectionDisconnected else { routeStatus = [:]; return }
    if harness.hasPrefix("local-harness:") {
      let selected = harness
      do {
        let result = try await engine.call("local.harnesses.status", ["project": projectID, "harness": selected]) as? [String: Any] ?? [:]
        if harness == selected { routeStatus = result }
      } catch {
        if harness == selected { routeStatus = ["ready": false, "message": error.localizedDescription] }
      }
      return
    }
    if isManaged {
      let selected = harnesses.first(where: { string($0, "id") == harness }) ?? [:]
      routeStatus = [
        "state": "agent-managed",
        "message": selected["available"] as? Bool == true
          ? (isACP
            ? "ACP launcher detected. Sign-in is checked by the agent."
            : "Agent or server owns the model and tools. Access is checked when coding starts.")
          : string(selected, "issue", "Set up this agent before coding."),
      ]
      return
    }
    let route = provider + "\n" + model
    guard route != verifiedRoute else { return }
    let currentProvider = provider
    let currentModel = model
    do {
      let result =
        try await engine.call(
          "providers.check", ["provider": currentProvider, "model": currentModel, "project": projectID, "harness": harness]) as? [String: Any]
        ?? [:]
      if route == provider + "\n" + model { routeStatus = result }
    } catch {
      if route == provider + "\n" + model {
        routeStatus = ["ready": false, "message": error.localizedDescription]
      }
    }
  }
  func configureConnection(
    provider selectedProvider: String, model selectedModel: String, key: String, remember: Bool,
    workspaceEndpoint: String? = nil
  ) async throws {
    if let workspaceEndpoint {
      var params = ["provider": selectedProvider, "endpoint": workspaceEndpoint]
      if !key.isEmpty { params["key"] = key }
      _ = try await engine.call("providers.endpoint.set", params)
      verifiedRoute = ""
      credentialGeneration += 1
    }
    if !key.isEmpty {
      try await storeProviderCredential(selectedProvider, key: key, remember: remember)
    }
    let model = selectedModel.trimmingCharacters(in: .whitespacesAndNewlines)
    chooseModelRoute(selectedProvider, model)
    if projectID.isEmpty { welcomeProviderRoute = (selectedProvider, model) }
    await refreshProviders()
    await checkRoute()
  }
  func storeProviderCredential(_ selectedProvider: String, key: String, remember: Bool) async throws {
      _ = try await engine.call(
        "providers.credentials.set", ["provider": selectedProvider, "key": key])
      verifiedRoute = ""
      credentialGeneration += 1
      if remember {
        let store = credentialStore
        do {
          try await Task.detached {
            try store.save(
              selectedProvider, key: key.trimmingCharacters(in: .whitespacesAndNewlines))
          }.value
        } catch {
          await refreshProviders()
          throw EngineError(
            message:
              "The key is available for this session, but could not be remembered. Turn off Remember and retry. "
              + error.localizedDescription)
        }
        if !savedCredentialProviders.contains(selectedProvider) {
          savedCredentialProviders.append(selectedProvider)
        }
        _ = try await engine.call(
          "settings.set", ["key": "credential_providers", "value": savedCredentialProviders])
      } else if savedCredentialProviders.contains(selectedProvider) {
        let store = credentialStore
        try await Task.detached { try store.remove(selectedProvider) }.value
        savedCredentialProviders.removeAll { $0 == selectedProvider }
        _ = try await engine.call("settings.set", ["key": "credential_providers", "value": savedCredentialProviders])
      }
    await refreshProviders()
  }
  /// Reads a remembered key and installs it for this session. This is the point
  /// where Keychain may ask, because the person chose that provider.
  func restoreSavedProviderKey(_ provider: String) async -> Bool {
    let store = credentialStore
    do {
      guard let key = try await Task.detached(operation: { try store.read(provider) }).value,
        !key.isEmpty
      else { return false }
      _ = try await engine.call("providers.credentials.set", ["provider": provider, "key": key])
      credentialGeneration += 1
      if self.provider == provider { verifiedRoute = "" }
      await refreshProviders()
      if self.provider == provider { await checkRoute() }
      return true
    } catch {
      notice = error.localizedDescription
      return false
    }
  }
  func forgetCredential(_ provider: String) async throws {
    let store = credentialStore
    try await Task.detached { try store.remove(provider) }.value
    _ = try await engine.call("providers.credentials.set", ["provider": provider, "key": NSNull()])
    credentialGeneration += 1
    savedCredentialProviders.removeAll { $0 == provider }
    _ = try await engine.call(
      "settings.set", ["key": "credential_providers", "value": savedCredentialProviders])
    verifiedRoute = ""
    await refreshProviders()
    await checkRoute()
  }
  func testConnection() {
    guard !busy, !anyActive, !projectID.isEmpty else { return }
    guard
      confirm(
        "Test this model?",
        "Send a short prompt through the no-tool harness using \(provider) / \(model). Your provider may charge for this request. This test uses the selected project’s engine context.",
        button: "Test model")
    else { return }
    busy = true
    let selectedProvider = provider
    let selectedModel = model
    let generation = credentialGeneration
    perform {
      defer { self.busy = false }
      let response =
        try await self.engine.call(
          "tasks.start",
          [
            "project": self.projectID, "harness": "no-tool", "provider": selectedProvider,
            "model": selectedModel, "prompt": "Reply with: SuperQode connection ready.",
            "command_id": UUID().uuidString,
          ]) as? [String: Any] ?? [:]
      self.connectionTestJob = string(response, "id")
      self.connectionTestRoute = selectedProvider + "\n" + selectedModel
      self.connectionTestGeneration = generation
      self.verifiedRoute = ""
      self.routeStatus = ["state": "testing", "message": "Testing model execution…"]
      self.selectJob(self.connectionTestJob)
      await self.refreshJobs()
    }
  }
  func start(_ method: String, extra: [String: Any] = [:]) {
    guard !busy, method == "tuning.start" || !connectionDisconnected else { return }
    busy = true
    perform {
      defer { self.busy = false }
      var params: [String: Any] = [
        "project": self.projectID, "harness": self.harness, "provider": self.provider,
        "model": self.model, "command_id": UUID().uuidString,
      ]
      for (key, value) in extra { params[key] = value }
      let result = try await self.engine.call(method, params) as? [String: Any] ?? [:]
      self.selectJob(string(result, "id"))
      await self.refreshJobs()
      self.savePreferences()
    }
  }
  var canSubmitDraft: Bool {
    connected && !loadingConversationDraft && (threadGuest != nil || !connectionDisconnected) && !busy && !showsWorking && !acpForegroundIdle
      && !finishingTurn && blockingProjectRun == nil
      && !checkingConnection && !projectID.isEmpty && (threadGuest != nil || isManaged || !model.isEmpty)
      && detail["archived"] as? Bool != true
      && !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
  }
  /// `onSettled` reports whether the engine accepted the message. It is not
  /// called when send declines before starting (check `busy` afterwards).
  func send(continueSession: Bool, onSettled: (@MainActor (Bool) -> Void)? = nil) {
    guard connected else { notice = "The local engine is offline. Your draft is kept; reconnect before sending."; return }
    guard !acpForegroundIdle else {
      notice = acpBackgroundPending
        ? "Background work is still attached. Stop the remaining tasks or close the agent session before sending another turn. Your draft is kept."
        : "The current turn is finishing. Your draft is kept."
      return
    }

    guard detail["archived"] as? Bool != true else { notice = "Restore this archived thread before continuing."; return }
    guard !finishingTurn else {
      notice = "The previous turn is still finishing its checkpoint. Your draft is kept."
      return
    }
    if let blocking = blockingProjectRun {
      if selectedConversationActiveRun != nil {
        notice = "This thread is still working on a newer turn. Opened it — wait for it to finish before sending."
        openActiveRun(blocking)
      } else {
        let title = string(blocking, "title", "another thread")
        notice = "Another thread is still working in this project: “\(title)”. Open it or use Worktree for parallel work."
      }
      return
    }
    let guest = threadGuest
    if guest != nil && !imageAttachments.isEmpty {
      notice = "Remove image attachments or switch to This Mac. Guest CLIs support text and project files."
      return
    }
    guard !loadingConversationDraft, (guest != nil || !connectionDisconnected), !busy, !showsWorking, !checkingConnection, !projectID.isEmpty,
      (guest != nil || isManaged || !model.isEmpty), !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
    if interactionMode == "plan" && !enforcesSessionControls {
      notice = "Plan mode applies to a SuperQode harness that can enforce it. This agent uses its own tools and permissions."
      return
    }
    let submittedDraft = draft
    let submittedKey = composerKey
    let submittedConversation = composerConversationID
    let submittedRecord = composerRecovery
    let submittedEngineer = activeSuperagentID
    let submittedFiles = contextFiles
    let submittedImages = imageAttachments.map { string($0, "id") }
    let submittedPermission = permissionMode
    var extra: [String: Any] = [
      "prompt": submittedDraft, "context_files": submittedFiles, "interaction_mode": interactionMode,
      "context_window": contextWindow.isEmpty ? 0 : Int(contextWindow) ?? -1,
      "enable_summarization": summarizeContext,
      "image_ids": submittedImages,
    ]
    if usesLocalCodingModel { extra["max_tokens"] = localOutputTokens }
    if enforcesSessionControls { extra["permission_mode"] = submittedPermission }
    if !isManaged, !effectiveNativeReasoningEffort.isEmpty {
      extra["reasoning_effort"] = effectiveNativeReasoningEffort
    }
    if isManaged {
      extra["acp_options"] = sessionACPOptions(permission: submittedPermission)
    }
    if continueSession {
      extra["parent_id"] =
        string(detail, "kind") == "compaction"
        ? string(detail["result"] as? [String: Any] ?? [:], "source_job") : selectedJob
    }
    addAgentSettings(to: &extra)
    let submittedProject = projectID
    var params: [String: Any] = [
      "project": submittedProject, "harness": harness, "provider": provider,
      "model": model, "command_id": UUID().uuidString,
    ]
    params.merge(extra) { _, value in value }
    if let guest {
      for key in ["permission_mode", "acp_options", "agent_config", "reasoning_effort", "max_tokens"] {
        params.removeValue(forKey: key)
      }
      params["harness"] = "superagentos:" + guest.agent
      params["provider"] = "agent"
      params["model"] = guest.agent
      params["execution_target"] = "superagentos"
      params["superagentos"] = guest.settings
      params["interaction_mode"] = "code"
    }
    busy = true
    perform {
      var accepted = false
      defer {
        self.busy = false
        onSettled?(accepted)
      }
      let result = try await self.engine.call("tasks.start", params) as? [String: Any] ?? [:]
      let id = string(result, "id")
      guard !id.isEmpty else { throw EngineError(message: "The engine did not accept this message.") }
      accepted = true
      // A newly accepted Superagent turn creates the conversation binding on the
      // engine; re-pull the roster so the thread list labels it right away.
      if params["superagent_id"] != nil { await self.refreshSuperagents() }
      self.clearAcceptedSubmission(key: submittedKey, submitted: submittedRecord)
      StarterGuide.markCompleted()
      self.starterTourRequested = false
      // Acceptance belongs to the submitted conversation even if navigation changed.
      let destination = continueSession ? submittedConversation : id
      if let guest, !continueSession {
        self.threadGuests[WorkspaceRecoverySnapshot.key(project: submittedProject, conversation: id)] = guest
        self.threadGuests.removeValue(forKey: submittedKey)
      }
      if !continueSession {
        PermissionMemory.commitNewConversation(
          submittedPermission, project: submittedProject, conversation: destination,
          defaults: self.preferences)
      } else {
        PermissionMemory.store(
          submittedPermission,
          composerKey: WorkspaceRecoverySnapshot.key(
            project: submittedProject, conversation: destination),
          defaults: self.preferences)
      }
      guard self.projectID == submittedProject, self.composerKey == submittedKey else {
        await self.refreshJobs()
        return
      }
      // Clear only the accepted submission, preserving edits typed while starting.
      if self.composerRecovery == submittedRecord {
        self.skipAgentMemory = false
        self.includedAgentRole = ""
      }
      if self.draft == submittedDraft { self.draft = ""; self.saveDraft() }
      if self.contextFiles == submittedFiles { self.contextFiles = [] }
      if self.imageAttachments.map({ string($0, "id") }) == submittedImages {
        self.imageAttachments = []
      }
      let keptNewerDraft = !continueSession && !self.draft.isEmpty && self.draft != submittedDraft
      // Keep a newer new-task draft visible if the user typed while acceptance was pending.
      if keptNewerDraft {
        self.permissionMode = PermissionMemory.fallback
        self.notice = "Task started. Your newer draft is still in New conversation."
        await self.refreshJobs()
        return
      }
      self.selectJob(id, restoreConnection: false, conversationID: continueSession ? submittedConversation : id)
      self.activeSuperagentID = submittedEngineer
      if continueSession { self.stageFollowUpTurn(id: id, prompt: submittedDraft) }
      await self.refreshDetail()
      // The staged prompt keeps this from looking like the first load, so pull
      // the settled earlier turns without clearing what is already on screen.
      if continueSession && self.selectedJob == id { await self.loadConversationHistory() }
      await self.refreshJobs()
      self.savePreferences()
    }
  }
  func queueAction(_ method: String, extra: [String: Any] = [:]) {
    let project = projectID
    let submittedKey = composerKey
    let submitted = composerRecovery
    perform {
      var params = extra
      params["project"] = project
      _ = try await self.engine.call(method, params)
      if method == "queue.add" && self.composerKey == submittedKey && self.composerRecovery == submitted {
        self.skipAgentMemory = false
        self.includedAgentRole = ""
        self.notice = "Task added to the project queue"
      }
      await self.refreshJobs()
    }
  }
  private func addAgentSettings(to request: inout [String: Any]) {
    if skipAgentMemory { request["private_task"] = true }
    else if !includedAgentRole.isEmpty && !activeSuperagentID.isEmpty {
      request["include_role"] = includedAgentRole
    }
    if superagentMode == "detach" { request["superagent_mode"] = "detach" }
    // A continued thread inherits its authoritative engine binding. Only
    // explicitly select for a new task or a deliberate change of engineer.
    if !activeSuperagentID.isEmpty && (request["parent_id"] == nil || superagentMode == "select") {
      request["superagent_id"] = activeSuperagentID
      request["superagent_mode"] = "select"
    }
  }

  func enqueueDraft() {
    guard !connectionDisconnected else { notice = "Connect an agent before adding a task."; return }
    guard !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
    if interactionMode == "plan" && !enforcesSessionControls {
      notice = "Plan mode applies to a SuperQode harness that can enforce it. This agent uses its own tools and permissions."
      return
    }
    var extra: [String: Any] = [
      "prompt": draft, "harness": harness, "provider": provider, "model": model,
      "interaction_mode": interactionMode,
      "context_files": contextFiles, "image_ids": imageAttachments.map { string($0, "id") },
      "context_window": contextWindow.isEmpty ? 0 : Int(contextWindow) ?? -1,
      "enable_summarization": summarizeContext,
      "acp_options": sessionACPOptions(permission: permissionMode),
    ]
    if usesLocalCodingModel { extra["max_tokens"] = localOutputTokens }
    if enforcesSessionControls { extra["permission_mode"] = permissionMode }
    if !isManaged, !effectiveNativeReasoningEffort.isEmpty {
      extra["reasoning_effort"] = effectiveNativeReasoningEffort
    }
    addAgentSettings(to: &extra)
    queueAction("queue.add", extra: extra)
    notice = "Adding task to the project queue"
  }
  func attachImages() {
    let panel = NSOpenPanel()
    panel.allowedContentTypes = [.image]
    panel.allowsMultipleSelection = true
    panel.prompt = "Attach images"
    guard panel.runModal() == .OK else { return }
    let paths = panel.urls.map(\.path)
    let sourceComposerKey = composerKey
    perform {
      for path in paths { try await self.stageImage(path, for: sourceComposerKey) }
    }
  }
  func attachMultimodalFiles() {
    guard !projectID.isEmpty else { return }
    let panel = NSOpenPanel()
    panel.allowedContentTypes = [
      .pdf, .audio, .movie, .mpeg4Movie, .quickTimeMovie,
      .plainText, .json, .commaSeparatedText, .yaml,
    ]
    panel.allowsMultipleSelection = true
    panel.prompt = "Attach files"
    guard panel.runModal() == .OK else { return }
    uploadMultimodalURLs(panel.urls)
  }
  func uploadMultimodalURLs(_ urls: [URL]) {
    guard !projectID.isEmpty, !urls.isEmpty else { return }
    let targetProject = projectID
    let sourceComposerKey = composerKey
    perform {
      var lines: [String] = []
      let maxBytes = 25 * 1024 * 1024
      for url in urls {
        let data = try Data(contentsOf: url)
        guard !data.isEmpty else { continue }
        guard data.count <= maxBytes else {
          throw EngineError(message: "\(url.lastPathComponent) exceeds the 25 MB attachment limit.")
        }
        let mime = UTType(filenameExtension: url.pathExtension.lowercased())?.preferredMIMEType ?? "application/octet-stream"
        let item = try await self.engine.call(
          "attachments.upload",
          [
            "project": targetProject,
            "filename": url.lastPathComponent,
            "data_base64": data.base64EncodedString(),
            "mime": mime,
          ]
        ) as? [String: Any] ?? [:]
        let relPath = string(item, "path")
        let kind = string(item, "kind")
        if !relPath.isEmpty {
          lines.append("- [\(kind.isEmpty ? "file" : kind)] \(relPath)")
        }
      }
      guard !lines.isEmpty, self.composerKey == sourceComposerKey else { return }
      let block = lines.joined(separator: "\n")
      if self.draft.contains("Attached files in workspace:") {
        self.draft += "\n" + block
      } else if self.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
        self.draft = "Attached files in workspace:\n" + block + "\n\n"
      } else {
        self.draft += "\n\nAttached files in workspace:\n" + block
      }
      self.notice = "Attached \(lines.count) file\(lines.count == 1 ? "" : "s") into .superqode/uploads/"
    }
  }
  func stageImage(_ path: String, for sourceComposerKey: String) async throws {
    guard composerKey == sourceComposerKey else {
      notice = "The draft changed while loading the image. Attach it again in the intended thread."
      return
    }
    guard imageAttachments.count < 4 else { throw EngineError(message: "Attach up to four images.") }
    let item = try await engine.call("images.stage", ["path": path]) as? [String: Any] ?? [:]
    guard composerKey == sourceComposerKey else {
      notice = "The draft changed while loading the image. Attach it again in the intended thread."
      return
    }
    guard imageAttachments.count < 4 else { throw EngineError(message: "Attach up to four images.") }
    imageAttachments.append(item)
  }

  func pasteImage() {
    guard let image = NSImage(pasteboard: .general), let data = image.tiffRepresentation,
      let bitmap = NSBitmapImageRep(data: data),
      let png = bitmap.representation(using: .png, properties: [:])
    else {
      error = "No image is available on the clipboard."
      return
    }
    let path = FileManager.default.temporaryDirectory.appendingPathComponent(
      UUID().uuidString + ".png")
    let sourceComposerKey = composerKey
    perform {
      try png.write(to: path, options: .atomic)
      defer { try? FileManager.default.removeItem(at: path) }
      try await self.stageImage(path.path, for: sourceComposerKey)
    }
  }
  func attachFiles() {
    let panel = NSOpenPanel()
    panel.directoryURL = URL(fileURLWithPath: string(project, "path"))
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = true
    panel.prompt = "Attach project files"
    guard panel.runModal() == .OK else { return }
    let root = URL(fileURLWithPath: string(project, "path")).resolvingSymlinksInPath().path + "/"
    for url in panel.urls {
      let path = url.resolvingSymlinksInPath().path
      guard path.hasPrefix(root) else {
        error = "Attach files from the current project."
        continue
      }
      let relative = String(path.dropFirst(root.count))
      if !contextFiles.contains(relative) { contextFiles.append(relative) }
    }
  }
  func consumeFileDrop(_ providers: [NSItemProvider]) -> Bool {
    guard !projectID.isEmpty else { return false }
    let urls = providers.filter { $0.canLoadObject(ofClass: URL.self) }
    guard !urls.isEmpty else { return false }
    let sourceComposerKey = composerKey
    for provider in urls {
      _ = provider.loadObject(ofClass: URL.self) { object, _ in
        guard let url = object, url.isFileURL else { return }
        DispatchQueue.main.async {
          guard self.composerKey == sourceComposerKey else {
            self.notice = "The draft changed while loading the drop. Attach it again in the intended thread."
            return
          }
          self.attachDroppedFile(url.path)
        }
      }
    }
    return true
  }
  func attachDroppedFile(_ path: String) {
    var directory: ObjCBool = false
    guard FileManager.default.fileExists(atPath: path, isDirectory: &directory), !directory.boolValue else { return }
    let kind = (path as NSString).pathExtension.lowercased()
    if ["png", "jpg", "jpeg", "gif", "webp", "tif", "tiff", "heic"].contains(kind) {
      let sourceComposerKey = composerKey
      perform { try await self.stageImage(path, for: sourceComposerKey) }
      return
    }
    let multimodalExts: Set<String> = [
      "pdf", "mp3", "wav", "m4a", "ogg", "flac", "aac", "mp4", "mov", "webm",
    ]
    if multimodalExts.contains(kind) {
      uploadMultimodalURLs([URL(fileURLWithPath: path)])
      return
    }
    let root = URL(fileURLWithPath: string(project, "path")).resolvingSymlinksInPath().path + "/"
    let resolved = URL(fileURLWithPath: path).resolvingSymlinksInPath().path
    guard resolved.hasPrefix(root) else {
      let externalDocExts: Set<String> = ["txt", "md", "csv", "json", "yaml", "yml", "xml"]
      if externalDocExts.contains(kind) {
        uploadMultimodalURLs([URL(fileURLWithPath: path)])
        return
      }
      error = "Attach files from the current project, or drop a PDF, audio, video, image, or doc."
      return
    }
    let relative = String(resolved.dropFirst(root.count))
    if !contextFiles.contains(relative) { contextFiles.append(relative) }
  }
  var canSteer: Bool {
    guard string(detail, "status") == "running",
      let event = events.last(where: { string($0, "type") == "control_capabilities" }),
      let data = event["data"] as? [String: Any]
    else { return false }
    return data["steer"] as? Bool == true
  }
  func steerDraft() {
    let id = selectedJob
    let text = draft
    perform {
      _ = try await self.engine.call("jobs.steer", ["id": id, "text": text])
      self.notice = "Steering instruction sent. Check the stream for runtime acknowledgement."
    }
  }
  /// Options sent with an ACP or managed task. `session_permission` is how an
  /// ACP agent gets Ask, Auto-edit, or Full; the server rejects a top-level
  /// `permission_mode` for agents that enforce their own policy.
  func sessionACPOptions(permission: String) -> [String: Any] {
    var options: [String: Any] = [
      "model": agentModel, "mode": agentMode, "config": acpConfigPayload,
      "protocol_version": acpProtocolVersion,
      "protocol_policy": acpProtocolPolicy.rawValue,
    ]
    if isACP {
      options["session_permission"] = permission
      options["auto_edit_project_files"] = permission == "auto-edit" || permission == "full"
    }
    return options
  }
  /// Tell a live ACP turn about a picker change. The next tool in that turn
  /// uses the new mode. A card that is already on screen stays until it is answered.
  func pushACPSessionPermission() {
    let id = selectedJob
    guard !id.isEmpty, string(detail, "id") == id else { return }
    if permissionMode != "full", ["completed", "cancelled", "failed", "interrupted"].contains(string(detail, "status")) {
      perform { _ = try await self.engine.call("jobs.revoke_conversation", ["id": id]) }
      return
    }
    guard isACP else { return }
    let status = string(detail, "status")
    guard status == "running" || status == "needs_approval" else { return }
    let conversation = string(detail, "conversation_id")
    guard !conversation.isEmpty, conversation == composerConversationID else { return }
    let mode = permissionMode
    perform {
      do {
        _ = try await self.engine.call("jobs.session_permission", ["id": id, "mode": mode])
      } catch {
        let message = error.localizedDescription
        if message.contains("not waiting") || message.contains("already stopped") { return }
        throw error
      }
    }
  }
  func approve(_ requestID: String, allow: Bool, always: Bool = false, conversation: Bool = false) {
    let id = selectedJob
    let scope = conversation ? "conversation" : (always ? "always" : "once")
    if conversation && allow && permissionMode != "full" { permissionMode = "full" }
    perform {
      _ = try await self.engine.call(
        "jobs.approve",
        ["id": id, "request_id": requestID, "allow": allow, "scope": scope])
      await self.refreshDetail()
    }
  }
  func cancel() {
    let snapshot = ACPActivitySnapshot(events)
    if active, acpProtocolStatus.negotiated == 2, !snapshot.root.isEmpty {
      acpControl(snapshot.foreground == "idle" ? "close" : "cancel", session: snapshot.root)
      return
    }
    let id = selectedJob
    perform {
      _ = try await self.engine.call("jobs.cancel", ["id": id])
      await self.refreshDetail()
    }
  }
  func acpControl(_ action: String, session: String, item: String = "") {
    let id = selectedJob
    perform {
      _ = try await self.engine.call("jobs.acp.control", ["id": id, "action": action, "session_id": session, "item_id": item])
      await self.refreshDetail()
    }
  }
  @discardableResult
  func stageAgentCommand(_ name: String) -> Bool {
    guard draft.isEmpty || confirm(
      "Replace the current draft?",
      "The draft text will be replaced with /\(name).",
      button: "Replace draft"
    ) else { return false }
    draft = "/" + name + " "
    return true
  }

  func confirm(_ title: String, _ message: String, button: String = "Continue") -> Bool {
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = message
    alert.addButton(withTitle: button)
    alert.addButton(withTitle: "Cancel")
    return alert.runModal() == .alertFirstButtonReturn
  }
  func gitAction(_ method: String, message: String = "") {
    guard
      confirm(
        method == "git.stage" ? "Stage tracked changes?" : "Create local commit?",
        method == "git.stage"
          ? "Stage modifications and deletions of tracked files in this project." : message)
    else { return }
    perform {
      _ = try await self.engine.call(method, ["project": self.projectID, "message": message])
      await self.refreshGit()
    }
  }
  func inspectCandidate() {
    let id = selectedJob
    perform {
      let result =
        try await self.engine.call("optimizations.inspect", ["id": id]) as? [String: Any] ?? [:]
      if id == self.selectedJob { self.candidate = result }
    }
  }
  func saveCandidate() {
    let id = selectedJob
    let digest = string(candidate, "digest")
    guard
      confirm(
        "Save candidate harness?",
        "Create a new project harness from the validated candidate. Review the diff before continuing.",
        button: "Save harness")
    else { return }
    perform {
      let result =
        try await self.engine.call("harnesses.save_candidate", ["id": id, "digest": digest])
        as? [String: Any] ?? [:]
      self.notice = string(result, "message")
      self.harnesses =
        try await self.engine.call("harnesses.list", ["project": self.projectID])
        as? [[String: Any]] ?? []
      let routes =
        try await self.engine.call("routes.list", ["project": self.projectID]) as? [[String: Any]]
        ?? []
      self.harnesses += routes
    }
  }
  func exportEvidence() {
    guard !selectedJob.isEmpty else { return }
    let id = selectedJob
    perform {
      var after = 0
      var all: [[String: Any]] = []
      var record: [String: Any] = [:]
      while true {
        record =
          try await self.engine.call("jobs.get", ["id": id, "after": after]) as? [String: Any]
          ?? [:]
        let page = try JobEventPage(record, after: after)
        all += page.events
        after = page.nextSequence
        if !page.hasMore { break }
      }
      record["events"] = all
      let panel = NSSavePanel()
      panel.nameFieldStringValue = "superqode-\(id.prefix(12)).json"
      panel.allowedContentTypes = [.json]
      if panel.runModal() == .OK, let url = panel.url {
        try JSONSerialization.data(withJSONObject: record, options: [.prettyPrinted, .sortedKeys])
          .write(to: url, options: .atomic)
        self.notice =
          "Evidence exported. Review it before sharing; task output can contain project content."
      }
    }
  }
  var mentionQuery: String? { ComposerMentions.query(in: mentionPrefix) }
  var mentionMatches: [String] {
    guard let query = mentionQuery?.lowercased() else { return [] }
    var matches: [String] = []
    for path in files where query.isEmpty || path.lowercased().contains(query) {
      matches.append(path)
      if matches.count == 8 { break }
    }
    return matches
  }
  var slashCommandQuery: String? {
    guard isManaged, !agentCommands.isEmpty else { return nil }
    return ComposerSlashCommands.query(in: mentionPrefix)
  }
  var slashCommandMatches: [[String: Any]] {
    guard let query = slashCommandQuery else { return [] }
    return ComposerSlashCommands.matches(query: query, commands: agentCommands, limit: 10)
  }
  func noteComposerCursor(_ prefix: String) {
    guard prefix != mentionPrefix else { return }
    mentionPrefix = prefix
  }
  func acceptTopMentionIfNeeded() -> Bool {
    if let query = slashCommandQuery,
       !ComposerSlashCommands.isExactMatch(text: draft, prefix: mentionPrefix, commands: agentCommands),
       let top = slashCommandMatches.first {
      let name = string(top, "name")
      if !name.isEmpty {
        acceptSlashCommand(name)
        return true
      }
      let _ = query
    }
    guard !ComposerMentions.isComplete(text: draft, prefix: mentionPrefix, paths: files),
      let path = mentionMatches.first else { return false }
    acceptMention(path)
    return true
  }
  func acceptSlashCommand(_ name: String) {
    let next = ComposerSlashCommands.insert(text: draft, prefix: mentionPrefix, command: name)
    guard next != draft else { return }
    draft = next
    mentionPrefix = ""
  }
  func acceptMention(_ path: String) {
    let next = ComposerMentions.insert(text: draft, prefix: mentionPrefix, path: path)
    guard next != draft else { return }
    draft = next
    if !contextFiles.contains(path) { contextFiles.append(path) }
    mentionPrefix = ""
  }
  func loadRepositoryLayout() async {
    let id = projectID
    guard !id.isEmpty else {
      repositoryPanels = []
      repositoryLayoutName = ""
      return
    }
    do {
      let layout = try await engine.call("creator.layout", ["project": id]) as? [String: Any] ?? [:]
      guard id == projectID else { return }
      let raw = layout["panels"] as? [String]
        ?? (layout["panels"] as? [Any])?.compactMap { $0 as? String } ?? []
      repositoryLayoutName = string(layout, "name")
      repositoryPanels = RepositoryLayout.pinned(raw)
    } catch {
      guard id == projectID else { return }
      repositoryPanels = []
      repositoryLayoutName = ""
    }
  }
  func loadFiles() {
    filesGeneration += 1
    let generation = filesGeneration
    let id = projectID
    guard !id.isEmpty else { return }
    perform {
      let files = try await self.engine.call("files.list", ["project": id]) as? [String] ?? []
      guard id == self.projectID, generation == self.filesGeneration else { return }
      if self.files != files { self.files = files }
    }
  }
  func shutdown() {
    saveDraft()
    flushRecovery()
    poller?.cancel()
    projectRefresh?.cancel()
    terminals.stopAll()
    engine.stop()
  }

  /// Runs actual pipe commands against a disposable project, without calling a model.
  func smokeTest() async {
    var report: [String: Any] = ["native": true, "ui": "SwiftUI", "project": projectID]
    do {
      guard !projectID.isEmpty else { throw EngineError(message: "Smoke test requires --project") }
      let store = credentialStore
      defer { try? store.remove("openai") }
      try await configureConnection(
        provider: "openai", model: "gpt-4o-mini", key: "native-keychain-smoke-initial",
        remember: true)
      guard try store.read("openai") == "native-keychain-smoke-initial",
        savedCredentialProviders.contains("openai")
      else { throw EngineError(message: "Native Keychain save/read failed") }
      try await configureConnection(
        provider: "openai", model: "gpt-4o-mini", key: "native-keychain-smoke-updated",
        remember: true)
      guard try store.read("openai") == "native-keychain-smoke-updated" else {
        throw EngineError(message: "Native Keychain update failed")
      }
      try await forgetCredential("openai")
      guard try store.read("openai") == nil, !savedCredentialProviders.contains("openai") else {
        throw EngineError(message: "Native Keychain deletion failed")
      }
      try await configureConnection(
        provider: "openai", model: "gpt-4o-mini", key: "native-keychain-smoke-session",
        remember: false)
      guard try store.read("openai") == nil else {
        throw EngineError(message: "Session-only credential was persisted")
      }
      report["keychain"] = "passed; save/read/update/delete; isolated test item removed"
      report["session_credential"] = "configured without Keychain persistence"
      let openedFile =
        try await engine.call("files.read", ["project": projectID, "path": "README.md"])
        as? [String: Any] ?? [:]
      _ = try await engine.call(
        "files.write",
        [
          "project": projectID, "path": "README.md", "digest": string(openedFile, "digest"),
          "text": "# Native desktop smoke project\nEdited through the native file protocol.\n",
        ])
      let readBack =
        try await engine.call("files.read", ["project": projectID, "path": "README.md"])
        as? [String: Any] ?? [:]
      guard string(readBack, "text").contains("Edited through the native file protocol") else {
        throw EngineError(message: "Native file save failed")
      }
      report["file_edit"] = "passed; revision-guarded save and read-back"
      _ = try await engine.call(
        "files.create",
        ["project": projectID, "path": "Sources/New.swift", "text": "let ready = true\n"])
      _ = try await engine.call(
        "git.stage_file", ["project": projectID, "path": "Sources/New.swift"])
      _ = try await engine.call(
        "git.unstage_file", ["project": projectID, "path": "Sources/New.swift"])
      report["file_create_unstage"] = "passed; source file retained"
      let tools = try await engine.call("tools.catalog") as? [[String: Any]] ?? []
      guard tools.count > 100 else {
        throw EngineError(message: "Advanced workflow catalog missing")
      }
      report["native_tools"] = tools.count
      terminals.start(projectID, path: string(project, "path"), smoke: true)
      for _ in 0..<100 {
        if terminals.output(projectID).contains("native-project-pty") { break }
        try await Task.sleep(for: .milliseconds(50))
      }
      guard terminals.output(projectID).contains("native-project-pty") else {
        throw EngineError(message: "Native terminal PTY failed")
      }
      guard let terminalBackground = terminals.view(projectID)?.nativeBackgroundColor.usingColorSpace(.sRGB),
        terminalBackground.redComponent == 0, terminalBackground.greenComponent == 0,
        terminalBackground.blueComponent == 0 else { throw EngineError(message: "Terminal background is not pure black") }
      report["project_terminal"] = "passed; actual local PTY output on pure-black background"

      let queued =
        try await engine.call(
          "queue.add",
          [
            "project": projectID, "prompt": "Queued smoke draft", "harness": "core",
            "provider": "ollama", "model": "not-called",
          ]) as? [String: Any] ?? [:]
      let queue =
        try await engine.call("queue.list", ["project": projectID]) as? [String: Any] ?? [:]
      guard (queue["items"] as? [[String: Any]] ?? []).count == 1,
        queue["running"] as? Bool == false
      else { throw EngineError(message: "Task queue started without consent") }
      _ = try await engine.call("queue.remove", ["project": projectID, "id": string(queued, "id")])
      report["task_queue"] = "passed; durable draft waits for explicit start"

      guard NSImage(named: "BrandMark") != nil else {
        throw EngineError(message: "Bundled SuperQode brand asset is missing")
      }
      report["branding"] = "passed; native asset catalog brand mark loaded"
      for name in Set(BundledAgentIcons.assets.values) {
        guard NSImage(named: name) != nil else { throw EngineError(message: "Bundled agent icon missing: " + name) }
      }
      report["agent_icons"] = "passed; all \(Set(BundledAgentIcons.assets.values).count) bundled ACP glyphs loaded"
      report["performance"] = try await verifyResponsiveness()
      let coldNavigation = try await smokeNavigationResponsiveness()
      report["navigation_cold_performance"] = coldNavigation
      try requireResponsiveNavigation(coldNavigation)
      report["coding_inputs"] = try verifyCodingInputs()
      report["source_editor"] = try await verifySourceEditor()
      report["centered_dialogs"] = try await verifyCenteredDialogs()
      if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--snapshot-dir"),
        ProcessInfo.processInfo.arguments.count > index + 1
      {
        let destination = URL(fileURLWithPath: ProcessInfo.processInfo.arguments[index + 1])
        try captureLearningViews(directory: destination)
      }
      report["getting_started"] =
        "passed; native welcome, project steps and learning guide rendered"

      guard Sections.names.count == Sections.icons.count, Sections.names.contains("Checkpoints"),
        Sections.names.contains("Terminal")
      else { throw EngineError(message: "Native destination mapping is incomplete") }

      guard !showWelcome else {
        throw EngineError(message: "Opening a project did not enter its workspace")
      }
      let existingDraft = draft
      showWelcome = true
      try await openStartupProject(arguments: ["SuperQode"])
      try await Task.sleep(for: .milliseconds(350))
      guard showWelcome, draft == existingDraft else {
        throw EngineError(message: "Loading startup recovery navigated away from Welcome")
      }
      recoverySnapshot.projectDestinations[projectID] = WorkspaceDestination(
        projectID: projectID, projectPath: string(project, "path"), section: "Models")
      try await open(string(project, "path"), landing: .agentSpace)
      guard !showWelcome, section == "Workspace", draft == existingDraft else {
        throw EngineError(message: "Opening a recent project did not enter Agent Space with its draft")
      }
      report["welcome_navigation"] = "passed; opening a recent project with Local AI saved enters Agent Space and preserves its draft"
      let visible = conversationEvents(
        [
          ["type": "stage"], ["type": "approval"], ["type": "error"],
          ["type": "harness_event", "data": ["event": "tool_call"]],
          ["type": "harness_event", "data": ["event": "model_request"]],
          ["type": "future_event"],
          ["type": "output", "data": ["text": "command stdout"]],
        ], includeDetails: false)
      guard visible.map({ string($0, "type") }) == ["error", "activity_group"],
        let activity = (visible.last?["data"] as? [String: Any])?["events"] as? [[String: Any]],
        activity.count == 6, activity.contains(where: { string($0, "type") == "approval" })
      else { throw EngineError(message: "Conversation activity grouping lost events or showed permission history inline") }
      let coloured = NSAttributedString(highlightedSource("def greet():\n    return 'hello' # note", language: "python", dark: true, highContrast: false))
      var syntaxColours = Set<String>()
      coloured.enumerateAttribute(.foregroundColor, in: NSRange(location: 0, length: coloured.length)) { value, _, _ in
        if let color = value as? NSColor { syntaxColours.insert(color.description) }
      }
      let ordered = conversationEvents([
        ["type": "harness_event", "data": ["event": "tool_call"]],
        ["type": "answer", "data": ["text": "# Final response"]],
        ["type": "output", "data": ["text": "tool stdout"]],
      ], includeDetails: false)
      guard syntaxColours.count >= 4,
        ordered.map({ string($0, "type") }) == ["output", "activity_group"]
      else { throw EngineError(message: "Code colouring or activity footer order failed") }
      report["response_presentation"] = "passed; code has distinct token colours; activity stays after responses with raw tool logs preserved"
      let recents = groupedRecentRuns([
        ["id": "root", "kind": "task", "conversation_id": "root", "updated": 1.0],
        ["id": "follow-up", "kind": "task", "conversation_id": "root", "conversation_title": "Original request", "updated": 3.0],
        ["id": "other", "kind": "task", "conversation_id": "other", "updated": 2.0],
      ])
      func toolEvent(_ name: String, _ payload: [String: Any]) -> [String: Any] {
        ["type": "harness_event", "data": ["event": name, "payload": payload]]
      }
      var live = [toolEvent("tool_call", ["toolCallId": "a", "title": "Shell", "rawInput": ["command": "pytest -q"], "status": "in_progress"])]
      guard currentAgentActivity(live) == "pytest -q" else { throw EngineError(message: "Live command was not shown") }
      live.append(toolEvent("tool_update", ["toolCallId": "a", "status": "in_progress"]))
      live.append(toolEvent("tool_call", ["tool_call_id": "b", "arguments": ["command": "git diff"]]))
      guard currentAgentActivity(live) == "git diff" else { throw EngineError(message: "Latest command did not replace the previous line") }
      live.append(toolEvent("tool_result", ["tool_call_id": "b"]))
      guard currentAgentActivity(live) == "pytest -q" else { throw EngineError(message: "Pending command was lost after another tool finished") }
      live.append(toolEvent("tool_update", ["toolCallId": "a", "status": "completed"]))
      guard currentAgentActivity(live) == "Finished · pytest -q", recents.count == 2,
        string(recents[0], "id") == "follow-up", string(recents[0], "conversation_title") == "Original request"
      else { throw EngineError(message: "Completed commands were mislabeled or follow-ups duplicated recent rows") }
      report["conversation_recents_live_activity"] = "passed; one latest turn per parent conversation; single current command handles sparse ACP updates and completed tools"
      let installFixture: [String: Any] = ["route": ["id": "acp:install-check", "available": false],
        "install": ["command": "example install", "reference": "fixture"]]
      guard connectionInstallPlan(installFixture, routes: []) != nil,
        connectionInstallPlan(installFixture, routes: [["id": "acp:install-check", "available": true]]) == nil,
        connectionInstallPlan(["route": ["id": "acp:installed", "available": true], "install": ["command": "unused"]], routes: []) == nil
      else { throw EngineError(message: "Installed agents still show installation instructions") }
      report["installation_visibility"] = "passed; missing agent has setup instructions; installed and freshly installed agents hide them"
      let blocks = responseBlocks("# Heading\n\nA **bold** paragraph.\n\n- First\n\n```python\nprint('hello')\n```\n\n| A | B |\n| --- | --- |\n| 1 | 2 |")
      guard blocks == [.heading(1, "Heading"), .paragraph("A **bold** paragraph."), .item("•", "First"), .code("python", "print('hello')"), .table([["A", "B"], ["1", "2"]])],
        responseBlocks("```swift\nlet x = 1") == [.code("swift", "let x = 1")],
        String(responseInline("**Bold** and `code`").characters) == "Bold and code"
      else { throw EngineError(message: "Response Markdown rendering failed") }
      let selectedHarness = harness
      let selectedProvider = provider
      let selectedModel = model
      disconnectConnection()
      guard connectionDisconnected, model.isEmpty, agentModel.isEmpty else {
        throw EngineError(message: "Disconnect retained an active model selection")
      }
      chooseHarness(selectedHarness)
      provider = selectedProvider
      model = selectedModel
      savePreferences()
      report["conversation"] = "passed; rendered Markdown blocks and unfinished code fences; grouped activity preserves all events; approvals/errors visible; disconnect/reconnect clears selection"

      if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--snapshot-dir"),
        ProcessInfo.processInfo.arguments.count > index + 1 {
        let sample = "# Ready to build\n\nThe response now uses **readable formatting**, `inline code`, and [useful links](https://superqode.dev).\n\n## What changed\n\n- One clear conversation\n- Selectable, highlighted source code\n- Tool activity stays in one expandable section\n\n```python\ndef greet(name: str) -> str:\n    # Keep the greeting simple\n    return f\"Hello, {name}!\"\n\nassert greet('Ada') == 'Hello, Ada!'\n```\n\n> Review changes before committing them.\n\n| Check | Result |\n| --- | --- |\n| Formatting | Ready |\n| Code selection | Available |"
        for dark in [false, true] {
          let host = NSHostingView(rootView: VStack(alignment: .leading, spacing: 14) {
            AgentResponseView(text: sample)
            if dark {
              Text("Simulated SystemOne response").font(.caption).foregroundStyle(.secondary)
              AgentActivityView(events: [toolEvent("systemone.decision", [
                "tool": "read_file", "mode": "shadow", "provider": "google", "action": "allow",
                "evaluation": [
                  "status": "success", "http_status": 200, "requested_model": "gemini-decision-1",
                  "latency_ms": 241, "question_count": 6, "usage": ["input_tokens": 128],
                  "request_id": "fixture-request",
                ],
              ])], active: false, expanded: true)
            }
            AgentWorkingCard(status: "running", activity: currentAgentActivity([toolEvent("tool_call", ["tool_name": "bash", "args": ["command": "uv run pytest -q tests/test_desktop_studio_execution.py --disable-warnings"]])]))
          }.padding(24)
            .background(Color.qPanel).environment(\.colorScheme, dark ? .dark : .light))
          host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
          host.frame = NSRect(x: 0, y: 0, width: 780, height: 1050)
          let previewWindow = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
          previewWindow.appearance = host.appearance
          previewWindow.contentView = host
          previewWindow.orderFront(nil)
          defer { previewWindow.orderOut(nil); previewWindow.contentView = nil }
          host.layoutSubtreeIfNeeded()
          try await Task.sleep(for: .milliseconds(250))
          host.displayIfNeeded()
          guard let bitmap = host.bitmapImageRepForCachingDisplay(in: host.bounds) else {
            throw EngineError(message: "Response renderer could not produce a native preview")
          }
          host.cacheDisplay(in: host.bounds, to: bitmap)
          try bitmap.representation(using: .png, properties: [:])?.write(to:
            URL(fileURLWithPath: ProcessInfo.processInfo.arguments[index + 1])
              .appendingPathComponent(dark ? "response-dark.png" : "response-light.png"))
        }
      }
      let originalSection = section
      section = "Models"
      section = "Harness Hub"
      goBack()
      guard section == "Models" else { throw EngineError(message: "Back navigation failed") }
      section = originalSection
      navigationHistory = []
      report["navigation"] = "passed; previous section restored"
      for menu in ["root", "vendors", "protocols", "harness", "models", "build"] {
        let result =
          try await engine.call("connect.menu", ["project": projectID, "menu": menu])
          as? [String: Any] ?? [:]
        guard !(result["rows"] as? [[String: Any]] ?? []).isEmpty else {
          throw EngineError(message: "Connect menu is empty: " + menu)
        }
      }
      report["connect_menus"] =
        "passed; shared root, subscriptions, protocols, harness, model and build menus"
      if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--snapshot-dir"),
        ProcessInfo.processInfo.arguments.count > index + 1
      {
        let destination = URL(fileURLWithPath: ProcessInfo.processInfo.arguments[index + 1])
        for page in [
          "menu:root", "menu:vendors", "menu:protocols", "source:key", "source:local", "configure:wizard",
          "configure:rlm", "configure:rlm-routing", "systemone",
          "runtimes", "acp", "acp-clients", "custom-acp", "acp-setup-preview", "thread-identities-preview", "thread-identities-preview-light",
        ] {
          try await captureConnectionPage(page, directory: destination)
        }
        try await captureConnectionInspector(directory: destination)
      }
      report["harnesses"] = harnesses.count
      report["hub"] = hub.count
      report["packs"] = packs.count
      guard !harnesses.isEmpty, !hub.isEmpty, !packs.isEmpty else {
        throw EngineError(message: "Missing engine catalogs")
      }
      let result =
        try await engine.call(
          "checks.start",
          [
            "project": projectID, "command": "printf native-swift-smoke",
            "command_id": UUID().uuidString,
          ]) as? [String: Any] ?? [:]
      let id = string(result, "id")
      selectJob(id)
      for _ in 0..<100 {
        await refreshDetail()
        if string(detail, "status") == "completed" { break }
        try await Task.sleep(for: .milliseconds(100))
      }
      guard string(detail, "status") == "completed", pretty(events).contains("native-swift-smoke")
      else { throw EngineError(message: "Native command stream failed") }
      report["check"] = "passed"
      let setup =
        try await engine.call(
          "evaluations.start",
          [
            // Project opening now intentionally clears the composer route.
            // This setup-only check chooses its fixture harness explicitly.
            "project": projectID, "harness": "no-tool", "provider": "ollama",
            "model": "native-setup-only", "tasks": string(packs[0], "path"), "live": false,
            "command_id": UUID().uuidString,
          ]) as? [String: Any] ?? [:]
      let evaluationID = string(setup, "id")
      selectJob(evaluationID)
      for _ in 0..<100 {
        await refreshDetail()
        if string(detail, "status") == "completed" { break }
        try await Task.sleep(for: .milliseconds(100))
      }
      let evaluation = detail["result"] as? [String: Any] ?? [:]
      guard string(detail, "status") == "completed", evaluation["live"] as? Bool == false,
        !(evaluation["variants"] as? [[String: Any]] ?? []).isEmpty
      else { throw EngineError(message: "Native setup evaluation failed") }
      report["evaluation"] = "passed; model execution skipped"
      let diagnostics = try await engine.call("evals.inspect", [
        "project": projectID, "tasks": string(packs[0], "path"), "split": "all",
      ]) as? [String: Any] ?? [:]
      let experiments = try await engine.call("experiments.list", ["project": projectID]) as? [[String: Any]] ?? []
      guard (diagnostics["task_count"] as? Int ?? 0) > 0,
        !string(diagnostics, "tasks_hash").isEmpty,
        experiments.contains(where: { string($0, "id") == evaluationID })
      else { throw EngineError(message: "Native experiment diagnostics or history failed") }
      report["experiment_workflow"] = "passed; diagnostics and durable project history"
      let practice = try await engine.call("tuning.prepare", [
        "project": projectID, "practice": true,
      ]) as? [String: Any] ?? [:]
      let practiceID = string(practice, "id")
      let practiceRows = practice["review"] as? [[String: Any]] ?? []
      let practiceLabels = practice["labels"] as? [String] ?? []
      guard practice["synthetic_practice"] as? Bool == true,
        !practiceID.isEmpty, let firstExample = practiceRows.first,
        let firstLabel = practiceLabels.first else {
        throw EngineError(message: "Offline tuning practice did not prepare a review batch")
      }
      let judged = try await engine.call("tuning.label", [
        "project": projectID, "id": practiceID, "revision": string(practice, "revision"),
        "example": string(firstExample, "id"), "label": firstLabel,
        "rationale": "Local native release fixture",
      ]) as? [String: Any] ?? [:]
      guard (judged["review"] as? [[String: Any]] ?? []).count == practiceRows.count - 1 else {
        throw EngineError(message: "Offline tuning judgment was not saved")
      }
      do {
        _ = try await engine.call("tuning.start", [
          "project": projectID, "id": practiceID, "revision": string(judged, "revision"),
          "stage": "optimize", "live": true,
        ])
        throw EngineError(message: "Practice unexpectedly authorized a live optimizer")
      } catch let failure as EngineError {
        guard failure.message.contains("Practice is offline only") else { throw failure }
      }
      report["tuning_practice"] = "passed; credential-free prepare, saved judgment, live execution rejected"
      if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--snapshot-dir"),
        ProcessInfo.processInfo.arguments.count > index + 1 {
        let host = NSHostingView(rootView: TuningView(experimentID: practiceID)
          .environmentObject(self).environment(\.colorScheme, .dark).background(Color.black))
        host.frame = NSRect(x: 0, y: 0, width: 1000, height: 1000)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: .darkAqua)
        window.contentView = host
        window.orderFront(nil)
        defer { window.orderOut(nil); window.contentView = nil }
        try await Task.sleep(for: .seconds(1))
        host.layoutSubtreeIfNeeded()
        host.displayIfNeeded()
        guard let bitmap = host.bitmapImageRepForCachingDisplay(in: host.bounds) else {
          throw EngineError(message: "Native tuning screen could not render")
        }
        host.cacheDisplay(in: host.bounds, to: bitmap)
        guard let png = bitmap.representation(using: .png, properties: [:]) else {
          throw EngineError(message: "Native tuning screen could not encode")
        }
        try png.write(to: URL(fileURLWithPath: ProcessInfo.processInfo.arguments[index + 1])
          .appendingPathComponent("tuning-practice.png"))
      }
      do {
        _ = try await engine.call("files.read", ["project": projectID, "path": "../outside.txt"])
        throw EngineError(message: "File boundary was not enforced")
      } catch let failure as EngineError {
        guard failure.message != "File boundary was not enforced" else { throw failure }
        report["file_boundary"] = "passed"
      }
      chooseHarness(ProcessInfo.processInfo.environment["SUPERQODE_SMOKE_HARNESS"] ?? "no-tool")
      provider = "openai"
      model = "gpt-4o-mini"
      draft = "Reply using the local native test fixture."
      let previousJob = selectedJob
      send(continueSession: false)
      for _ in 0..<150 {
        if !busy && selectedJob != previousJob { break }
        try await Task.sleep(for: .milliseconds(100))
      }
      guard draft.isEmpty, selectedJob != previousJob else {
        throw EngineError(message: "Sending did not clear the submitted composer and select its conversation")
      }
      let taskID = selectedJob
      for _ in 0..<150 {
        await refreshDetail()
        if !active && !detail.isEmpty { break }
        try await Task.sleep(for: .milliseconds(100))
      }
      guard string(detail, "status") == "completed", pretty(events).contains("Native task fixture")
      else { throw EngineError(message: "Native model stream failed: " + pretty(detail["result"])) }
      let session = string(detail["result"] as? [String: Any] ?? [:], "session_id")
      draft = "Continue the same native session."
      send(continueSession: true)
      for _ in 0..<150 {
        if !busy && selectedJob != taskID { break }
        try await Task.sleep(for: .milliseconds(100))
      }
      guard draft.isEmpty, selectedJob != taskID else {
        throw EngineError(message: "Follow-up message did not leave the composer")
      }
      for _ in 0..<150 {
        await refreshDetail()
        if !active && !detail.isEmpty { break }
        try await Task.sleep(for: .milliseconds(100))
      }
      guard string(detail, "status") == "completed",
        session == string(detail["result"] as? [String: Any] ?? [:], "session_id")
      else { throw EngineError(message: "Native task continuation failed") }
      report["task_stream"] = "passed against loopback fixture"
      for _ in 0..<100 where loadingHistory {
        try await Task.sleep(for: .milliseconds(10))
      }
      guard conversationHistory.count == 1,
        string(conversationHistory.first ?? [:], "id") == taskID,
        string(conversationHistory.first ?? [:], "response").contains("Native task fixture") else {
        throw EngineError(message: "Earlier conversation turns were not loaded into the native UI")
      }
      report["continuation"] = "passed; native session preserved and earlier turns displayed"
      report["composer"] = "passed; submitted messages clear and follow-ups use the same session"
      for index in 0..<12 {
        selectJob(index.isMultiple(of: 2) ? evaluationID : taskID)
        await Task.yield()
      }
      selectJob(taskID)
      for _ in 0..<150 {
        await refreshDetail()
        if string(detail, "id") == taskID { break }
        try await Task.sleep(for: .milliseconds(20))
      }
      guard string(detail, "id") == taskID, string(detail, "status") == "completed" else {
        throw EngineError(message: "Rapid conversation switching lost the selected run")
      }
      let sequences = events.compactMap { $0["sequence"] as? Int }
      guard Set(sequences).count == sequences.count else {
        throw EngineError(message: "Stale conversation responses duplicated events")
      }
      for index in 0..<12 {
        model = "temporary-model-\(index)"
        savePreferences()
        await Task.yield()
      }
      model = "gpt-4o-mini"
      savePreferences()
      for _ in 0..<200 {
        if !writingPreferences { break }
        try await Task.sleep(for: .milliseconds(10))
      }
      let persisted = try await engine.call("settings.get") as? [String: Any] ?? [:]
      guard string(persisted, "model") == model, string(persisted, "harness") == harness,
        string(persisted, "provider") == provider else {
        throw EngineError(message: "Rapid route changes saved inconsistent preferences")
      }
      for _ in 0..<150 {
        if files.contains("Sources/New.swift") { break }
        try await Task.sleep(for: .milliseconds(20))
      }
      guard files.contains("Sources/New.swift") else {
        throw EngineError(message: "Completed task did not refresh the project file list")
      }
      report["rapid_switching"] = "passed; selected conversation, unique events and latest saved connection survive rapid changes"
      report["changes_refresh"] = "passed; task completion refreshes Git status and project files"
      let sourceProject = projectID
      let sourceRun = selectedJob
      let sourceDraft = draft
      let forkParameters: [String: Any] = ["project": sourceProject, "id": sourceRun,
        "title": "Alternative implementation", "branch": "superqode/native-fork"]
      let forkPlan = try await engine.call("threads.fork.preview", forkParameters) as? [String: Any] ?? [:]
      let fork = try await engine.call("threads.fork.create", forkParameters.merging([
        "fork_id": string(forkPlan, "fork_id"), "expected_digest": string(forkPlan, "digest")]) { _, value in value }) as? [String: Any] ?? [:]
      try await openForkWorkspace(fork, includeContext: true)
      guard projectID == string(fork, "project"), draft.contains("Shared thread context"),
        selectedJob.isEmpty, string(project, "name") == "Alternative implementation" else {
        throw EngineError(message: "Fork workspace did not retain its reviewed draft and destination")
      }
      let forkArguments = ProcessInfo.processInfo.arguments
      if let index = forkArguments.firstIndex(of: "--snapshot-dir"), forkArguments.count > index + 1 {
        try await Task.sleep(for: .milliseconds(250))
        try captureWindow(to: URL(fileURLWithPath: forkArguments[index + 1]).appendingPathComponent("fork-workspace.png"))
      }
      try await openForkSource(fork)
      guard projectID == sourceProject, selectedJob == sourceRun, draft == sourceDraft else {
        throw EngineError(message: "Returning from a fork changed the source destination or draft")
      }
      report["thread_forks"] = "passed; real isolated Git worktree, bounded draft context, source navigation and no automatic task execution"
      await refreshJobs()
      let args = ProcessInfo.processInfo.arguments
      report["harness_studio"] = try await smokeHarnessStudio()
      for tab in Sections.names {
        section = tab
        selectJob(tab == "Evaluations" ? evaluationID : taskID)
        await refreshDetail()
        try await Task.sleep(for: .milliseconds(350))
        if let index = args.firstIndex(of: "--snapshot-dir"), args.count > index + 1 {
          try captureWindow(
            to: URL(fileURLWithPath: args[index + 1]).appendingPathComponent(
              tab.lowercased().replacingOccurrences(of: " ", with: "-") + ".png"))
        }
      }
      report["native_workspace_screens"] = Sections.names
      let library = try await engine.call("threads.list", ["project": projectID]) as? [String: Any] ?? [:]
      guard let thread = (library["items"] as? [[String: Any]])?.first else {
        throw EngineError(message: "Recorded tasks are missing from the thread library")
      }
      let threadID = string(thread, "id")
      _ = try await engine.call("threads.update", ["project": projectID, "id": threadID, "title": "Native thread organization fixture", "pinned": true])
      let pinned = try await engine.call("threads.list", ["project": projectID, "view": "pinned"]) as? [String: Any] ?? [:]
      guard (pinned["items"] as? [[String: Any]])?.contains(where: { string($0, "conversation_title") == "Native thread organization fixture" }) == true else {
        throw EngineError(message: "Thread rename and pin did not persist through the native pipe")
      }
      _ = try await engine.call("threads.update", ["project": projectID, "id": threadID, "archived": true])
      let archived = try await engine.call("threads.get", ["project": projectID, "id": threadID]) as? [String: Any] ?? [:]
      guard archived["archived"] as? Bool == true else { throw EngineError(message: "Thread archive failed") }
      _ = try await engine.call("threads.update", ["project": projectID, "id": threadID, "archived": false])
      report["thread_library"] = "passed; full thread library, rename, pin, archive and restore over the native engine pipe"
      let snapshotIndex = args.firstIndex(of: "--snapshot-dir")
      let externalSnapshots = snapshotIndex.flatMap { args.count > $0 + 1 ? URL(fileURLWithPath: args[$0 + 1]) : nil }
      report["external_sessions"] = try await smokeExternalSessions(snapshotDirectory: externalSnapshots)
      report["local_model_workbench"] = try await smokeLocalModelWorkbench()
      if let externalSnapshots {
        try await captureConnectionPage("local-storage-hub", directory: externalSnapshots)
        try await captureConnectionPage("local-harness-compatibility", directory: externalSnapshots)
      }
      report["background_engine"] = try await smokeBackgroundEngine()
      let navigation = try await smokeNavigationResponsiveness()
      report["navigation_performance"] = navigation
      try requireResponsiveNavigation(navigation)
      if let index = args.firstIndex(of: "--snapshot-dir"), args.count > index + 1 {
        section = "Workspace"
        selectJob(taskID)
        await refreshDetail()
        let originalTheme = theme
        for appearance in ["light", "dark"] {
          theme = appearance
          try await Task.sleep(for: .milliseconds(350))
          let target = URL(fileURLWithPath: args[index + 1]).appendingPathComponent("workspace-" + appearance + ".png")
          try captureWindow(to: target)
          guard let bitmap = NSBitmapImageRep(data: try Data(contentsOf: target)),
            let pixel = bitmap.colorAt(x: 12, y: bitmap.pixelsHigh / 2)?.usingColorSpace(.sRGB) else {
            throw EngineError(message: "Theme background could not be inspected")
          }
          let channels = [pixel.redComponent, pixel.greenComponent, pixel.blueComponent]
          guard channels.allSatisfy({ appearance == "dark" ? $0 < 0.01 : $0 > 0.99 }) else {
            throw EngineError(message: "Workspace background is not pure black/white in " + appearance)
          }
        }
        if let window = NSApp.windows.first(where: { $0.isVisible && $0.frame.width > 600 }) {
          let originalFrame = window.frame
          defer { window.setFrame(originalFrame, display: true); section = "Workspace" }
          for width in [1024, 1440] {
            var frame = originalFrame
            frame.size = NSSize(width: CGFloat(width), height: 900)
            window.setFrame(frame, display: true)
            for appearance in ["light", "dark"] {
              // Let AppKit update popup button colors before mounting the
              // first destination. Changing both at once can capture stale text.
              section = "Workspace"
              theme = appearance
              try await Task.sleep(for: .milliseconds(500))
              for destination in ["Threads", "Harness Studio", "Factory Studio", "Superagents", "Quorum"] {
                section = destination
                try await Task.sleep(for: .milliseconds(350))
                let name = destination.lowercased().replacingOccurrences(of: " ", with: "-")
                try captureWindow(to: URL(fileURLWithPath: args[index + 1])
                  .appendingPathComponent("\(name)-\(appearance)-\(width).png"))
              }
            }
          }
        }
        theme = originalTheme
        report["pure_theme_surfaces"] = "passed; native workspace background pixels are pure white in light mode and pure black in dark mode"
      }
      report["passed"] = true
    } catch {
      report["passed"] = false
      report["error"] = error.localizedDescription
    }
    let output =
      ProcessInfo.processInfo.environment["SUPERQODE_SMOKE_REPORT"]
      ?? "/tmp/superqode-native-smoke.json"
    try? JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
      .write(to: URL(fileURLWithPath: output))
    shutdown()
    NSApp.terminate(nil)
  }
  private func verifyResponsiveness() async throws -> [String: Any] {
    let preview = Workspace()
    var workspaceChanges = 0
    let subscription = preview.objectWillChange.sink { workspaceChanges += 1 }
    for index in 0..<1000 {
      preview.draftStore.text = "Draft \(index)"
      preview.noteComposerCursor(preview.draftStore.text)
    }
    subscription.cancel()
    guard workspaceChanges == 0 else {
      throw EngineError(message: "Typing still invalidates the entire workspace")
    }
    let chunk = String(repeating: "x", count: 512)
    let deltas: [[String: Any]] = (0..<1200).map { _ in
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": chunk]]]
    }
    let start = ProcessInfo.processInfo.systemUptime
    let rows = displayEvents(deltas)
    let renderMS = (ProcessInfo.processInfo.systemUptime - start) * 1000
    guard rows.count == 1, string(rows[0]["data"] as? [String: Any] ?? [:], "text").count == 614400 else {
      throw EngineError(message: "Large streaming projection lost response text")
    }
    var worstTick = 0.0
    let heartbeat = Task {
      while !Task.isCancelled {
        let started = ProcessInfo.processInfo.systemUptime
        do { try await Task.sleep(for: .milliseconds(10)) } catch { return }
        worstTick = max(worstTick, ProcessInfo.processInfo.systemUptime - started)
      }
    }
    defer { heartbeat.cancel() }
    let richText = String(repeating: "## Result\n\nHello **world** with `code`.\n\n```swift\nlet value = 42\n```\n\n", count: 2500)
    let richStart = ProcessInfo.processInfo.systemUptime
    guard let prepared = await prepareResponseDocument(richText), prepared.blocks.count == 7500,
      let coloured = await prepareHighlightedSource(SourceHighlightKey(
        code: String(repeating: "let value = 42\n", count: 5000), language: "swift", highContrast: false)),
      coloured.characters.count == 75000 else {
      throw EngineError(message: "Background response formatting lost content")
    }
    let formattingMS = (ProcessInfo.processInfo.systemUptime - richStart) * 1000
    let reviewLines: [[String: Any]] = (0..<20_000).map { index in
      ["id": index, "kind": "add", "text": "A changed line with Chinese text 你好", "new_line": index + 1, "old_line": NSNull(), "no_newline": false]
    }
    let revision: [String: Any] = [
      "id": "performance-file", "path": "large.swift", "scope": "uncommitted", "layer": "unstaged", "label": "Large revision",
      "hunks": [["id": 0, "header": "@@ -0,0 +1,20000 @@", "lines": reviewLines]],
      "issue": "", "truncated": false, "can_stage": false,
    ]
    let reviewStart = ProcessInfo.processInfo.systemUptime
    let review = try await prepareReview(revision, decode: ReviewDocument.decode)
    guard review.hunks.first?.lines.count == 20_000 else {
      throw EngineError(message: "Background review preparation lost diff lines")
    }
    let reviewMS = (ProcessInfo.processInfo.systemUptime - reviewStart) * 1000
    let payload = String(repeating: "p", count: 512000)
    let saved = try await engine.call("settings.get") as? [String: Any] ?? [:]
    let previousDrafts = saved["drafts"] ?? [:]
    _ = try await engine.call("settings.set", ["key": "drafts", "value": ["performance-fixture": payload]])
    do {
      try await withThrowingTaskGroup(of: Void.self) { group in
        for _ in 0..<8 {
          group.addTask { _ = try await self.engine.call("settings.get", ["padding": payload]) }
        }
        try await group.waitForAll()
      }
    } catch {
      _ = try? await engine.call("settings.set", ["key": "drafts", "value": previousDrafts])
      throw error
    }
    _ = try await engine.call("settings.set", ["key": "drafts", "value": previousDrafts])
    heartbeat.cancel()
    await heartbeat.value
    guard worstTick < 0.25 else {
      throw EngineError(message: "Response formatting or engine I/O blocked the UI heartbeat for more than 250 ms")
    }
    return ["draft_edits": 1000, "workspace_invalidations": workspaceChanges,
            "stream_characters": 614400, "stream_projection_ms": renderMS,
            "formatted_response_bytes": richText.utf8.count, "response_formatting_ms": formattingMS,
            "review_lines": 20000, "review_preparation_ms": reviewMS,
            "engine_roundtrips": 8, "payload_bytes_each_way": 512000,
            "worst_ui_heartbeat_ms": worstTick * 1000]
  }
  private func verifySourceEditor() async throws -> String {
    var buffer = "def greet(name):\n    return 'Hello, ' + name\n"
    let initial = buffer
    let binding = Binding<String>(get: { buffer }, set: { buffer = $0 })
    let host = NSHostingView(rootView: SourceEditor(text: binding, path: "greet.py", editable: true))
    host.frame = NSRect(x: 0, y: 0, width: 700, height: 320)
    let window = NSWindow(contentRect: host.frame, styleMask: [.titled], backing: .buffered, defer: false)
    window.contentView = host
    window.orderFront(nil)
    defer { window.orderOut(nil); window.contentView = nil }
    host.layoutSubtreeIfNeeded()
    func findEditor(_ view: NSView) -> SourceEditor.Editor? {
      if let editor = view as? SourceEditor.Editor { return editor }
      return view.subviews.lazy.compactMap { findEditor($0) }.first
    }
    try await Task.sleep(for: .milliseconds(250))
    guard let editor = findEditor(host), editor.string == initial,
      let storage = editor.textStorage else { throw EngineError(message: "Native source editor failed to load") }
    var colours = Set<String>()
    storage.enumerateAttribute(.foregroundColor, in: NSRange(location: 0, length: storage.length)) { value, _, _ in
      if let color = value as? NSColor { colours.insert(color.description) }
    }
    guard colours.count >= 4, editor.backgroundColor.usingColorSpace(.sRGB)?.redComponent == 0 else {
      throw EngineError(message: "File source was not coloured on a black background")
    }
    window.makeFirstResponder(editor)
    editor.setSelectedRange(NSRange(location: (editor.string as NSString).length, length: 0))
    editor.insertText("# edited\n", replacementRange: editor.selectedRange())
    let selection = editor.selectedRange()
    try await Task.sleep(for: .milliseconds(250))
    guard buffer == initial + "# edited\n", editor.string == buffer,
      editor.selectedRange() == selection, editor.undoManager?.canUndo == true else {
      throw EngineError(message: "Source colouring changed the buffer, caret or undo history")
    }
    editor.undoManager?.undo()
    guard buffer == initial, editor.string == initial else {
      throw EngineError(message: "Native source editing could not be undone")
    }
    if let index = ProcessInfo.processInfo.arguments.firstIndex(of: "--snapshot-dir"), ProcessInfo.processInfo.arguments.count > index + 1 {
      editor.setSelectedRange(NSRange(location: 4, length: 0))
      editor.needsDisplay = true
      host.displayIfNeeded()
      if let bitmap = host.bitmapImageRepForCachingDisplay(in: host.bounds) {
        host.cacheDisplay(in: host.bounds, to: bitmap)
        try bitmap.representation(using: .png, properties: [:])?.write(to:
          URL(fileURLWithPath: ProcessInfo.processInfo.arguments[index + 1]).appendingPathComponent("source-editor.png"))
      }
    }
    editor.insertText("# second edit", replacementRange: editor.selectedRange())
    editor.replaceBuffer("let otherFile = true\n")
    guard editor.undoManager?.canUndo != true else {
      throw EngineError(message: "Switching source buffers retained another file's undo history")
    }
    return "passed; Python syntax colours, pure-black file surface, native edits and undo; caret survives colouring; switching files clears old undo history"
  }
  private func verifyCodingInputs() throws -> String {
    let preview = Workspace()
    preview.harnesses = [
      ["id": "acp:opencode", "desktop_kind": "acp", "command": "opencode acp"],
      ["id": "connection:alias", "desktop_kind": "acp", "command": "opencode acp", "extra_env": [:]],
      ["id": "connection:subscription", "desktop_kind": "acp", "command": "opencode acp", "subscription_vendor": "vendor"],
    ]
    guard preview.acpConnections.count == 2,
      string(preview.acpConnections.first ?? [:], "id") == "acp:opencode" else {
      throw EngineError(message: "ACP alias deduplication lost canonical or distinct-auth routes")
    }
    preview.harness = "acp:opencode"
    preview.connectionMetadata[preview.harness] = ["session": ["models": ["availableModels": [
      ["modelId": "paid", "name": "A paid model", "free": false],
      ["modelId": "free", "name": "Z free model", "free": true],
    ]]]]
    preview.detail = ["request": ["harness": "acp:another-agent"]]
    preview.events = [["type": "harness_event", "data": ["event": "acp_session", "payload": ["models": ["availableModels": [["modelId": "wrong-agent"]]]]]]]
    guard preview.agentModels.first?.agentModelID == "free" else {
      throw EngineError(message: "Agent model picker lost free models or their ordering")
    }
    let codex = Workspace()
    codex.harness = "connection:codex"
    codex.connectionMetadata[codex.harness] = ["session": [
      "models": ["currentModelId": "wide", "availableModels": [
        ["id": "wide", "reasoning_efforts": ["low", "ultra"]],
        ["id": "small", "reasoning_efforts": ["low"]],
      ]],
      "config_options": [["id": "effort", "type": "select",
        "options": [["value": "low"], ["value": "ultra"]]]],
    ]]
    codex.agentConfig["effort"] = "ultra"
    guard codex.selectedAgentEffort == "ultra" else {
      throw EngineError(message: "The default Codex model lost its advertised reasoning effort")
    }
    codex.selectedAgentModel = "small"
    guard codex.agentEffortOption.map(agentOptionValues)?.count == 1,
      codex.agentConfigForTurn["effort"] == nil else {
      throw EngineError(message: "Switching Codex models retained an unsupported reasoning effort")
    }
    preview.selectedJob = "local-conversation"
    preview.detail = ["kind": "task", "status": "completed", "request": ["harness": "acp:opencode"]]
    preview.draft = "Keep this unsent draft"
    preview.agentModel = "free"
    preview.agentMode = "code"
    preview.chooseConnection(["id": "acp:second", "desktop_kind": "acp"])
    guard preview.selectedJob == "local-conversation", preview.canContinueConversation,
      preview.draft == "Keep this unsent draft" else {
      throw EngineError(message: "Switching connections discarded the conversation or draft")
    }
    preview.chooseHarness("acp:opencode")
    guard preview.agentModel == "free", preview.agentMode == "code" else {
      throw EngineError(message: "Returning to an agent lost its model and mode choices")
    }
    let editor = PromptEditor.Editor(frame: NSRect(x: 0, y: 0, width: 400, height: 80))
    editor.isRichText = false
    editor.string = "Test message"
    editor.setSelectedRange(NSRange(location: editor.string.utf16.count, length: 0))
    var submissions = 0
    editor.submit = { submissions += 1 }
    func key(_ modifiers: NSEvent.ModifierFlags) throws -> NSEvent {
      guard let event = NSEvent.keyEvent(
        with: .keyDown, location: .zero, modifierFlags: modifiers, timestamp: 0,
        windowNumber: 0, context: nil, characters: "\r", charactersIgnoringModifiers: "\r",
        isARepeat: false, keyCode: 36) else { throw EngineError(message: "Could not build keyboard fixture") }
      return event
    }
    editor.keyDown(with: try key([]))
    guard submissions == 1, editor.string == "Test message" else {
      throw EngineError(message: "Enter did not submit without inserting a newline")
    }
    editor.keyDown(with: try key(.shift))
    guard submissions == 1, editor.string.contains("\n") else {
      throw EngineError(message: "Shift+Enter did not insert a newline")
    }
    return "passed; Enter and Shift+Enter; ACP aliases and free models; switching agents preserves conversation, draft, model and mode choices"
  }
  private func verifyCenteredDialogs() async throws -> String {
    guard let main = NSApp.windows.first(where: { $0.title == (Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "SuperQode") }) else {
      throw EngineError(message: "Connection test has no main window")
    }
    let previousHarness = harness
    let previousProvider = provider
    let previousModel = model
    let previousConnectionPage = connectionStartPage
    defer {
      showConnection = false
      connectionStartPage = previousConnectionPage
      chooseHarness(previousHarness)
      provider = previousProvider
      model = previousModel
      harnesses.removeAll { string($0, "id") == "acp:desktop-ui-check" }
    }
    func control(_ identifier: String, in node: NSView) -> NSButton? {
      if let button = node as? NSButton, button.identifier?.rawValue == identifier { return button }
      for child in node.subviews {
        if let found = control(identifier, in: child) { return found }
      }
      return nil
    }
    func waitForSheet() async throws -> NSWindow {
      for _ in 0..<150 {
        if let sheet = main.attachedSheet, sheet.isVisible {
          // Native sheet presentation is asynchronous; wait for its opening
          // transition before delivering test clicks into a reopened sheet.
          try await Task.sleep(for: .milliseconds(450))
          return sheet
        }
        try await Task.sleep(for: .milliseconds(20))
      }
      throw EngineError(message: "Connect did not open a system sheet")
    }
    func press(_ identifier: String, verify: (() -> Bool)? = nil) async throws {
      for _ in 0..<150 {
        var active = main.attachedSheet
        while let nested = active?.attachedSheet { active = nested }
        let sheet = active ?? main
        if let surface = sheet.contentView,
          let button = control(identifier, in: surface) {
          // Closing a notice or removing a chip relayouts the next control.
          // Do not deliver a click into a frame that is still moving.
          let frame = button.convert(button.bounds, to: nil)
          try await Task.sleep(for: .milliseconds(100))
          guard button.window === sheet,
            button.identifier?.rawValue == identifier,
            button.convert(button.bounds, to: nil) == frame else { continue }
          guard button.isEnabled, button.bounds.width > 0, button.bounds.height > 0,
            let hit = surface.hitTest(button.convert(
              NSPoint(x: button.bounds.midX, y: button.bounds.midY), to: surface.superview)),
            hit === button || hit.isDescendant(of: button)
              || (hit as? NSButton)?.identifier == button.identifier
          else { throw EngineError(message: "Connect control cannot receive clicks: " + identifier) }
          // Exercise the actual NSButton target/action after the hierarchy and
          // hit-test checks above. A headless runner can lose a queued mouse-up
          // to application activation, especially on a second app launch.
          // AppKit activation keeps this binding check independent of runner
          // focus without global input, accessibility or another application.
          button.performClick(nil)
          // Observe the control's effect after SwiftUI has applied its state.
          if let verify {
            for _ in 0..<150 {
              if verify() { break }
              try await Task.sleep(for: .milliseconds(20))
            }
            guard verify() else {
              throw EngineError(message: "Native control action did not apply: \(identifier); noticeEmpty=\(self.notice.isEmpty), fixtureNoticeVisible=\(self.notice == "Dismissal check"), files=\(self.contextFiles), images=\(self.imageAttachments.count)")
            }
          }
          try await Task.sleep(for: .milliseconds(250))
          return
        }
        try await Task.sleep(for: .milliseconds(20))
      }
      func identifiers(_ node: NSView) -> [String] {
        (node.identifier.map { [$0.rawValue] } ?? []) + node.subviews.flatMap { identifiers($0) }
      }
      let visible = main.attachedSheet?.contentView.map { identifiers($0) } ?? []
      throw EngineError(message: "Missing Connect control: \(identifier); present=\(visible)")
    }
    var dismissalPhase = "Connect Close"
    func assertClosed() async throws {
      for _ in 0..<150 {
        if !showConnection && main.attachedSheet == nil { return }
        try await Task.sleep(for: .milliseconds(20))
      }
      throw EngineError(message: "Dialog did not dismiss: " + dismissalPhase)
    }
    showConnection = true
    _ = try await waitForSheet()
    try await press("connect.subscriptions")
    try await press("connect.row.codex")
    try await press("connect.back")
    try await press("connect.back")
    try await press("connect.protocols")
    try await press("connect.row.protocol-acp")
    try await press("connect.back")
    try await press("connect.back")
    try await press("connect.providers")
    try await press("connect.back")
    try await press("connect.models")
    try await press("connect.row.harness-core")
    try await press("connect.row.byok")
    try await press("connect.back")
    try await press("connect.row.local")
    guard let content = main.attachedSheet?.contentView,
      control("local.runtimes.show", in: content) != nil else {
      // The shared Local AI Start view carries the Advanced Local AI link in every entry point.
      throw EngineError(message: "Local model did not open the Local AI Start view")
    }
    try await press("connect.back")
    try await press("connect.back")
    try await press("connect.back")
    try await press("connect.close")
    try await assertClosed()

    // Exercise the ACP selection and Use action independently of installed or
    // signed-in agents. Backend ACP initialization has separate fixture tests.
    // This route cannot run a model or any coding tool.
    harnesses.append([
      "id": "acp:desktop-ui-check", "name": "AAA Local UI check",
      "desktop_kind": "acp", "available": true, "description": "UI-only connection check",
      "digest": "ui-fixture", "command": "ui-only-not-an-executable",
    ])
    connectionMetadata["acp:desktop-ui-check"] = [
      "connected": true, "route_digest": "ui-fixture", "message": "Verified UI fixture",
      "protocol_policy": acpPolicy(for: "acp:desktop-ui-check").rawValue, "project_id": projectID,
    ]
    showConnection = true
    _ = try await waitForSheet()
    try await press("connect.protocols")
    try await press("connect.row.protocol-acp")
    try await press("connect.row.acp:desktop-ui-check")
    try await press("connect.use")
    dismissalPhase = "ACP Use"
    try await assertClosed()
    guard harness == "acp:desktop-ui-check", section == "Workspace" else {
      throw EngineError(message: "ACP selection did not return to the coding workspace")
    }
    showConnection = true
    _ = try await waitForSheet()
    try await press("connect.disconnect")
    dismissalPhase = "Connect Disconnect"
    try await assertClosed()
    guard connectionDisconnected else { throw EngineError(message: "Native Disconnect button did not detach the route") }
    chooseModelRoute("openai", "gpt-4o-mini")
    guard !connectionDisconnected else { throw EngineError(message: "Model connection did not recover after Disconnect") }
    chooseHarness(previousHarness)
    provider = previousProvider
    model = previousModel
    showConnection = true
    let sheet = try await waitForSheet()
    sheet.cancelOperation(nil)
    dismissalPhase = "Connect Escape"
    try await assertClosed()
    // Disconnect intentionally cleared cached verification earlier in this smoke test.
    connectionMetadata["acp:desktop-ui-check"] = [
      "connected": true, "route_digest": "ui-fixture", "message": "Verified UI fixture",
      "protocol_policy": acpPolicy(for: "acp:desktop-ui-check").rawValue, "project_id": projectID,
    ]
    openConnections("acp-detail:acp:desktop-ui-check")
    _ = try await waitForSheet()
    try await press("connect.use")
    dismissalPhase = "Hub ACP setup link"
    try await assertClosed()
    guard harness == "acp:desktop-ui-check" else {
      throw EngineError(message: "The direct ACP setup link did not open the selected agent")
    }
    // Exercise the shared X against actual product dialog contents, not only Connect.
    let audit = DialogAuditState()
    let host = NSHostingView(rootView: DialogAuditHost(state: audit))
    host.frame = NSRect(x: 0, y: 0, width: 1, height: 1)
    main.contentView?.addSubview(host)
    defer { host.removeFromSuperview() }
    let dialogs: [(String, AnyView)] = [
      ("Beta guide", AnyView(BetaGuideView())),
      ("Getting started", AnyView(LearningGuideView().environmentObject(self))),
      ("Task queue", AnyView(TaskQueueView().environmentObject(self))),
      ("Context", AnyView(ContextPreviewView().environmentObject(self))),
      ("WorkOrders", AnyView(WorkOrderBoardView().environmentObject(self))),
      ("Terminal sign-in", AnyView(TerminalLoginView(terminals: terminals, arguments: [], complete: {}).environmentObject(self))),
      ("Authentication", AnyView(AuthenticationProgressView(request: ["action": "invalid-ui-fixture"], complete: { _ in }).environmentObject(self))),
    ]
    for (title, content) in dialogs {
      dismissalPhase = title
      audit.title = title
      audit.content = content
      audit.shown = true
      _ = try await waitForSheet()
      let done = title == "Beta guide" ? "dialog.done.default" : title == "Authentication" ? "dialog.cancel" : "dialog.done"
      try await press(done)
      try await assertClosed()
      guard !audit.shown else { throw EngineError(message: title + " Done/Cancel failed") }
      audit.shown = true
      _ = try await waitForSheet()
      try await press("dialog.close")
      try await assertClosed()
      guard !audit.shown else { throw EngineError(message: title + " X failed to reset presentation state") }
    }
    audit.content = AnyView(Text("Parent dialog").frame(width: 400, height: 200))
    audit.shown = true
    let parent = try await waitForSheet()
    audit.nested = true
    for _ in 0..<150 {
      if parent.attachedSheet != nil { break }
      try await Task.sleep(for: .milliseconds(20))
    }
    try await Task.sleep(for: .milliseconds(450))
    guard parent.attachedSheet != nil else { throw EngineError(message: "Nested sheet did not open") }
    try await press("dialog.close")
    guard !audit.nested, audit.shown else {
      throw EngineError(message: "Nested X closed the wrong dialog")
    }
    for _ in 0..<150 {
      if parent.attachedSheet == nil { break }
      try await Task.sleep(for: .milliseconds(20))
    }
    try await press("dialog.close")
    dismissalPhase = "Nested parent"
    try await assertClosed()
    let savedNotice = notice
    let savedFiles = contextFiles
    let savedImages = imageAttachments
    defer { notice = savedNotice; contextFiles = savedFiles; imageAttachments = savedImages }
    notice = "Dismissal check"
    contextFiles = ["fixture-a.txt", "fixture-b.txt"]
    imageAttachments = [["id": "ui-image", "name": "fixture.png"]]
    try await Task.sleep(for: .milliseconds(250))
    try await press("notice.close", verify: {
      self.notice.isEmpty && self.contextFiles == ["fixture-a.txt", "fixture-b.txt"]
        && self.imageAttachments.count == 1
    })
    try await press("attachment.file.fixture-a.txt", verify: {
      self.contextFiles == ["fixture-b.txt"] && self.imageAttachments.count == 1
    })
    try await press("attachment.image.ui-image", verify: {
      self.contextFiles == ["fixture-b.txt"] && self.imageAttachments.isEmpty
    })
    guard contextFiles == ["fixture-b.txt"], imageAttachments.isEmpty else {
      throw EngineError(message: "Attachment removal was overwritten after layout")
    }
    return "passed; subscription, harness, API key and local model navigation, Connect Back/Close, ACP Use, Escape, Done/Cancel and X in seven product sheets, nested X ownership, notification X, attachment X and reopen"


  }
  private func captureLearningViews(directory: URL) throws {
    let preview = Workspace()
    preview.connected = true
    preview.starterTourRequested = true
    for phase in [
      "welcome", "welcome-light", "welcome-contrast", "first-task", "learning", "sidebar",
      "sidebar-light",
      "sidebar-contrast",
    ] {
      let welcome = phase.hasPrefix("welcome")
      let sidebar = phase.hasPrefix("sidebar")
      preview.project = welcome ? [:] : project
      let content: AnyView =
        phase == "learning"
        ? AnyView(LearningGuideView().environmentObject(preview))
        : welcome
          ? AnyView(WelcomeView().environmentObject(preview))
          : sidebar
            ? AnyView(SidebarView().environmentObject(preview))
            : AnyView(GettingStartedView(draftStore: preview.draftStore).environmentObject(preview))
      let view = NSHostingView(
        rootView:
          content
          .environment(\.colorScheme, phase.contains("light") ? .light : .dark)
          .background(Color.qPanel))
      view.appearance = NSAppearance(
        named: phase.contains("contrast")
          ? .accessibilityHighContrastDarkAqua : phase.contains("light") ? .aqua : .darkAqua)
      view.frame =
        welcome
        ? NSRect(x: 0, y: 0, width: 1120, height: 740)
        : sidebar
          ? NSRect(x: 0, y: 0, width: 236, height: 740)
          : NSRect(x: 0, y: 0, width: 760, height: 640)
      view.layoutSubtreeIfNeeded()
      guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
        throw EngineError(message: "Getting started view could not render")
      }
      view.effectiveAppearance.performAsCurrentDrawingAppearance {
        view.cacheDisplay(in: view.bounds, to: bitmap)
      }
      guard let data = bitmap.representation(using: .png, properties: [:]) else {
        throw EngineError(message: "Getting started capture failed")
      }
      try data.write(to: directory.appendingPathComponent("getting-started-" + phase + ".png"))
    }
  }
  private func captureConnectionPage(_ page: String, directory: URL) async throws {
    let panel = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 860, height: 740), styleMask: [.titled],
      backing: .buffered, defer: false)
    panel.isReleasedWhenClosed = false
    let content: AnyView
    let lightPreview = page == "thread-identities-preview-light"
    if page.hasPrefix("thread-identities-preview") {
      let examples: [[String: Any]] = [
        ["id": "preview-codex", "title": "Investigate the authentication flow", "harness": "acp:codex", "harnesses_used": [
          ["id": "acp:codex", "name": "Codex", "icon_key": "codex"]]],
        ["id": "preview-opencode", "title": "Build with an open-source coding harness", "harness": "acp:opencode", "harnesses_used": [
          ["id": "acp:opencode", "name": "OpenCode", "icon_key": "opencode"]]],
        ["id": "preview-mixed", "title": "Review API contracts across agents", "harness": "acp:claude", "harnesses_used": [
          ["id": "acp:codex", "name": "Codex", "icon_key": "codex"],
          ["id": "acp:claude", "name": "Claude", "icon_key": "claude"],
          ["id": "acp:gemini", "name": "Gemini CLI", "icon_key": "gemini"]]],
        ["id": "preview-custom", "title": "Compare the research harness", "harness": "custom", "harnesses_used": [
          ["id": "custom", "name": "Research harness", "icon_key": ""],
          ["id": "core", "name": "Core", "icon_key": "superqode"]]],
      ]
      content = AnyView(VStack(alignment: .leading, spacing: 24) {
        PageTitle(eyebrow: "Thread identity preview", title: "Know which agents did the work",
          subtitle: "Example threads · logos identify the harnesses; a blank conversation stays disconnected.")
        HStack(spacing: 10) {
          Image(systemName: "bubble.left.and.bubble.right").foregroundStyle(.secondary)
          Text("New conversation").font(.headline)
          Spacer()
          Text("No connection").font(.callout).foregroundStyle(.secondary)
        }.padding(14).brandSurface()
        ForEach(examples, id: \.projectRowID) { row in
          HStack(spacing: 18) {
            HarnessIconStack(row: row, size: 38)
            VStack(alignment: .leading, spacing: 8) {
              Text(string(row, "title")).font(.headline)
              Text(HarnessIdentity.used(in: row).map(\.name).joined(separator: " · "))
                .font(.callout).foregroundStyle(.secondary)
            }
            Spacer()
          }.padding(16).brandSurface()
        }
        Text("Logos retain their own colours when available. Missing and monochrome logos stay neutral; the border marks the last used harness.")
          .font(.caption).foregroundStyle(.secondary)
        Spacer()
      }.padding(28).frame(width: 860, height: 740).background(Color.qPanel).preferredColorScheme(lightPreview ? .light : .dark))
    } else if page == "acp-setup-preview" {
      let route: [String: Any] = ["id": "acp:setup-preview", "name": "ACP setup preview", "desktop_kind": "acp",
        "available": true, "digest": "preview", "command": "example-agent --acp", "registry_source": "Setup preview"]
      connectionMetadata["acp:setup-preview"] = ["connected": false,
        "message": "Choose a sign-in method offered by this agent, then verify the connection.",
        "auth_methods": [["id": "browser", "name": "Browser sign-in", "type": "agent"], ["id": "terminal", "name": "Terminal sign-in", "type": "terminal"]]]
      content = AnyView(ScrollView {
        VStack(alignment: .leading, spacing: 20) {
          Text("Set up your ACP agent").font(.title)
          ACPSetupView(initialRoute: route, project: projectID, use: { _, _ in })
        }.padding(28)
      }.frame(width: 860, height: 740).background(Color.qPanel).environmentObject(self).preferredColorScheme(.dark))
    } else if page == "local-storage-hub" {
      content = AnyView(LocalModelSetupView().environmentObject(self).preferredColorScheme(.dark))
    } else if page == "local-harness-compatibility" {
      content = AnyView(LocalModelCompatibilityView(project: projectID).environmentObject(self).preferredColorScheme(.dark))
    } else {
      content = AnyView(ConnectionView(initialPage: page).environmentObject(self).preferredColorScheme(.dark))
    }
    let styled = page.hasPrefix("local-") ? AnyView(content.foregroundStyle(Color.white).environment(\.colorScheme, .dark)) : AnyView(content.foregroundStyle(lightPreview ? Color.black : Color.white).environment(\.colorScheme, lightPreview ? .light : .dark))
    let view = NSHostingView(rootView: styled)
    view.appearance = NSAppearance(named: lightPreview ? .aqua : .darkAqua)
    panel.contentView = view
    panel.appearance = NSAppearance(named: lightPreview ? .aqua : .darkAqua)
    if page == "local-storage-hub" { panel.setContentSize(NSSize(width: 780, height: 620)) }
    if page == "local-harness-compatibility" { panel.setContentSize(NSSize(width: 920, height: 680)) }
    panel.orderFront(nil)
    // Closing a retained NSWindow does not detach its hosting view. Snapshot
    // previews must release their view graphs so invisible connection pages
    // do not keep observing workspace changes during later navigation checks.
    defer { panel.orderOut(nil); panel.contentView = nil; panel.close() }
    try await Task.sleep(for: .milliseconds(450))
    view.layoutSubtreeIfNeeded()
    guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
      throw EngineError(message: "Connect view could not render")
    }
    view.effectiveAppearance.performAsCurrentDrawingAppearance {
      view.cacheDisplay(in: view.bounds, to: bitmap)
    }
    guard let png = bitmap.representation(using: .png, properties: [:]) else {
      throw EngineError(message: "Connect view render failed")
    }
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    try png.write(
      to: directory.appendingPathComponent(
        "connect-" + page.replacingOccurrences(of: ":", with: "-") + ".png"))
  }
  private func captureConnectionInspector(directory: URL) async throws {
    let preview = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil))
    preview.project = project
    preview.harness = "acp:preview"
    preview.harnesses = [["id": preview.harness, "name": "ACP connection preview", "desktop_kind": "acp", "digest": "preview"]]
    preview.routeStatus = ["state": "connected", "message": "ACP connection checked. The agent owns model access and billing."]
    preview.connectionMetadata[preview.harness] = ["connected": true, "checked_at": Date().timeIntervalSince1970,
      "route_digest": "preview", "initialization": ["protocol_version": 1, "agent": ["name": "preview", "version": "1.0"]],
      "session": ["capabilities": ["loadSession": true, "promptCapabilities": ["image": true]], "models": ["availableModels": [["modelId": "example"]]]]]
    for dark in [true, false] {
      let host = NSHostingView(rootView: ConnectionInspectorView().environmentObject(preview)
        .environment(\.colorScheme, dark ? .dark : .light))
      host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
      let panel = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 720, height: 650), styleMask: [.borderless], backing: .buffered, defer: false)
      panel.isReleasedWhenClosed = false
      panel.contentView = host
      panel.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
      panel.orderFront(nil)
      defer { panel.orderOut(nil); panel.contentView = nil; panel.close() }
      try await Task.sleep(for: .milliseconds(250))
      host.layoutSubtreeIfNeeded()
      guard let bitmap = host.bitmapImageRepForCachingDisplay(in: host.bounds) else { throw EngineError(message: "Connection inspector could not render") }
      host.effectiveAppearance.performAsCurrentDrawingAppearance {
        host.cacheDisplay(in: host.bounds, to: bitmap)
      }
      guard let png = bitmap.representation(using: .png, properties: [:]) else { throw EngineError(message: "Connection inspector render failed") }
      try png.write(to: directory.appendingPathComponent(dark ? "connection-inspector-dark.png" : "connection-inspector-light.png"))
    }
  }
  func captureWindow(to url: URL) throws {
    guard let view = NSApp.windows.first(where: { $0.title == (Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "SuperQode") })?.contentView
    else { throw EngineError(message: "Native window is unavailable") }
    view.layoutSubtreeIfNeeded()
    view.displayIfNeeded()
    func dimensions(_ value: NSRect) -> [String: Double] {
      ["x": value.origin.x, "y": value.origin.y, "width": value.width, "height": value.height]
    }
    let layout: [String: Any] = [
      "bounds": dimensions(view.bounds), "frame": dimensions(view.frame),
      "fitting_width": view.fittingSize.width, "fitting_height": view.fittingSize.height,
      "window_content": dimensions(view.window?.contentLayoutRect ?? .zero),
      "children": view.subviews.map { child in
        ["type": String(describing: type(of: child)), "frame": dimensions(child.frame)]
          as [String: Any]
      },
    ]
    try JSONSerialization.data(withJSONObject: layout, options: [.prettyPrinted, .sortedKeys])
      .write(to: url.deletingPathExtension().appendingPathExtension("layout.json"))
    guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
      throw EngineError(message: "Native window could not render")
    }
    view.effectiveAppearance.performAsCurrentDrawingAppearance {
      view.cacheDisplay(in: view.bounds, to: bitmap)
    }
    guard let png = bitmap.representation(using: .png, properties: [:]) else {
      throw EngineError(message: "Could not render native window")
    }

    try FileManager.default.createDirectory(
      at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try png.write(to: url)
  }
}
