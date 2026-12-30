import Foundation
import SwiftUI

enum MacConnectionPhase: Equatable {
  case unpaired, connecting, waitingForApproval, connected, offline, authorizationExpired
}

@MainActor final class CompanionStore: ObservableObject {
  typealias TransportFactory = @Sendable (URL, String?) -> any CompanionTransport
  @Published private(set) var paired = false
  @Published private(set) var restoring = true
  @Published private(set) var connecting = false
  @Published private(set) var phase = MacConnectionPhase.unpaired
  @Published private(set) var projects: [RemoteRecord] = []
  @Published private(set) var profiles: [RemoteRecord] = []
  @Published private(set) var suites: [RemoteRecord] = []
  @Published private(set) var jobs: [RemoteRecord] = []
  @Published private(set) var superagents: [RemoteRecord] = []
  @Published private(set) var workReviews: [String:[RemoteRecord]] = [:]
  @Published private(set) var workPresets: [String:[RemoteRecord]] = [:]
  @Published private(set) var workSync: [String:Date] = [:]
  @Published private(set) var quorumWorkflows: [String: [RemoteRecord]] = [:]
  @Published private(set) var quorumReceipts: [String: [RemoteRecord]] = [:]
  @Published private(set) var quorumListIssues: [String: String] = [:]
  @Published private(set) var permissions: Set<String> = []
  @Published private(set) var features: [String: JSONValue] = [:]
  @Published private(set) var deviceExpires: Date?
  @Published private(set) var lastConnected: Date?
  @Published private(set) var isPreview = false
  @Published var message = ""
  @Published var address = ""
  @Published var pairingCode = ""
  @Published var deviceName = CompanionDevice.defaultDeviceName
  @Published var watchSending = UserDefaults.standard.object(forKey: "watchSendingV2") as? Bool ?? true {
    didSet {
      UserDefaults.standard.set(watchSending, forKey: "watchSendingV2")
      WatchBridge.shared.publish(force: true)
    }
  }
  @Published var watchDraftID: String?
  @Published var watchEnabled = UserDefaults.standard.object(forKey: "watchSessionsV2") as? Bool ?? true {
    didSet {
      if !watchEnabled { watchSending = false; watchFactories = false }
      UserDefaults.standard.set(watchEnabled, forKey: "watchSessionsV2")
      WatchBridge.shared.publish(force: true)
    }
  }
  @Published var selectedTab = 0
  @Published private(set) var factories: [FactoryPage] = []
  @Published private(set) var factoryIssue = ""
  @Published private(set) var fetchingFactories = false
  @Published var watchFactories = UserDefaults.standard.object(forKey: "watchFactoriesV2") as? Bool ?? true {
    didSet {
      UserDefaults.standard.set(watchFactories, forKey: "watchFactoriesV2")
      WatchBridge.shared.publish(force: true)
    }
  }

  var toolProjects: [RemoteRecord] {
    let granted = Set(profiles.map { $0.text("project") })
    return projects.filter { granted.contains($0.id) }
  }

  func refreshFactories() async {
    guard let api, reachable, !fetchingFactories else { return }
    let request = generation
    let scope = toolProjects
    fetchingFactories = true
    defer { fetchingFactories = false }
    var pages = [FactoryPage]()
    var missing = [String]()
    for project in scope {
      guard !Task.isCancelled, request == generation else { return }
      do {
        let page = try await api.rpc("factory.list", ["project": .string(project.id)])
        var data = page.object
        if features.flag("quorum_workflows"),
           let summary = try? await projectRequest("quorum.factory.inspect", project: project.id) {
          data["quorum"] = .object(summary)
        }
        pages.append(FactoryPage(id: project.id, data: data))
      } catch {
        guard request == generation, !handleRevocation(error) else { return }
        missing.append(projectLabel(project.id))
      }
    }
    guard !Task.isCancelled, request == generation, scope == toolProjects, reachable else { return }
    factories = pages
    factoryIssue = missing.isEmpty ? "" : "Couldn’t refresh " + missing.joined(separator: ", ")
    if !isPreview {
      CompanionNotifications.shared.observe(factories: pages, projectLabel: projectLabel)
    }
    WatchBridge.shared.publish()
  }

  @Published var activityFilter = "All"
  let drafts: DraftRepository
  private let vault: any DeviceCredentialVault
  private let makeTransport: TransportFactory
  private var credential: DeviceCredential?
  private var pairingTask: Task<Void, Never>?
  private var generation = 0
  private var refreshing = false
  private var missedConnections = 0
  var reachable: Bool { phase == .connected }
  var waitingForApproval: Bool { phase == .waitingForApproval }
  var canMutate: Bool { reachable && !isPreview }

  func canLaunchWorkflow(_ project: String) -> Bool {
    workflowAccessIssue(project) == nil
  }

  func workflowAccessIssue(_ project: String, continuing: Bool = false) -> String? {
    guard canMutate else { return "Reconnect to your Mac to run Quorum." }
    guard features.flag("quorum_workflows"),
          !continuing || features.flag("quorum_workflow_continue") else {
      return "Update SuperQode on your Mac or resume the workflow there."
    }
    guard let profile = profiles.first(where: { $0.text("project") == project }) else {
      return "Share project tools for this device in Remote settings on your Mac."
    }
    guard !profile.flag("local_only") else {
      return "This project is local-only. Run a local Quorum on your Mac."
    }
    if !continuing && !features.flag("quorum_workflows_tasks_only") && !permissions.contains("review") {
      return "This Mac requires task and review access. Update SuperQode on the Mac or use a custom pairing invitation with both permissions."
    }
    guard permissions.contains("tasks") else {
      return "Allow tasks for this device in Remote settings on your Mac."
    }
    return nil
  }

  /// Discard stale results when a device disconnects or the Mac changes.
  func projectRequest(_ method: String, project: String, fields: [String: JSONValue] = [:],
                      key: String? = nil) async throws -> [String: JSONValue] {
    guard let api, reachable, !isPreview, toolProjects.contains(where: { $0.id == project }) else {
      throw CompanionError("Reconnect and share this project on the Mac.")
    }
    let request = generation
    var params = fields
    params["project"] = .string(project)
    let result = try await api.rpc(method, params, key: key).object
    try Task.checkCancellation()
    guard generation == request, reachable, toolProjects.contains(where: { $0.id == project }) else {
      throw CompanionError("The shared project changed. Reopen it on this device.")
    }
    return result
  }
  var macName: String {
    (URLComponents(string: address)?.host?.components(separatedBy: ".").first ?? "Your Mac")
      .replacingOccurrences(of: "-", with: " ").capitalized
  }
  var api: (any CompanionTransport)? {
    if isPreview { return ExploreTransport() }
    guard let credential, let url = try? PrivateMacAddress.parse(credential.address) else { return nil }
    return makeTransport(url, credential.token)
  }

  init(vault: any DeviceCredentialVault = KeychainCredentialVault(), drafts: DraftRepository = DraftRepository(),
    makeTransport: @escaping TransportFactory = { RemoteAPI(address: $0, token: $1) }) {
    self.vault = vault
    self.drafts = drafts
    self.makeTransport = makeTransport
  }

  func restore() async {
    defer { restoring = false }
    guard !isPreview, credential == nil, !connecting else { return }
    let request = generation
    do {
      let restored = try await vault.load()
      guard request == generation, credential == nil, !connecting else { return }
      if let saved = restored {
        _ = try PrivateMacAddress.parse(saved.address)
        // Migrate older WhenUnlocked keychain items to AfterFirstUnlock so Watch works while iPhone is locked.
        try? await vault.save(saved)
        credential = saved
        address = saved.address
        paired = true
        phase = .connecting
        await refresh()
      }
    } catch { if request == generation { message = error.localizedDescription } }
  }

  func beginPairing() {
    guard !connecting, !paired else { return }
    connecting = true
    phase = .connecting
    generation += 1
    pairingTask = Task { await pair() }
  }
  func cancelPairing() { pairingTask?.cancel() }
  func acceptInvitation(_ url: URL, scanned: Bool = false) {
    do {
      guard !paired, !connecting else { throw CompanionError("Finish the current connection before pairing another Mac.") }
      let invitation = try PrivateMacAddress.invitation(url)
      address = invitation.0.absoluteString
      pairingCode = invitation.1
      if scanned {
        deviceName = CompanionDevice.defaultDeviceName
        beginPairing()
      } else {
        // External links still require a tap on this phone.
        message = "Check the Mac name before connecting."
      }
    } catch { message = error.localizedDescription }
  }

  private func pair() async {
    message = ""
    var savedCredential = false
    defer { connecting = false; pairingTask = nil; if !paired { phase = .unpaired } }
    do {
      let url = try PrivateMacAddress.parse(address)
      let client = makeTransport(url, nil)
      let pending = try await client.post("v1/pair", ["code": .string(pairingCode.trimmingCharacters(in: .whitespacesAndNewlines)), "name": .string(deviceName)]).object
      phase = .waitingForApproval
      pairingCode = ""
      let deadline = Date(timeIntervalSince1970: pending.number("expires"))
      while Date() < deadline {
        try Task.checkCancellation()
        let response = try await client.post("v1/pair/claim", ["id": .string(pending.text("id")), "claim": .string(pending.text("claim"))]).object
        if response.text("state") == "denied" { throw CompanionError("Your Mac declined the request. Create another invitation when you are ready.") }
        if response.text("state") == "approved" {
          try Task.checkCancellation()
          guard !response.text("token").isEmpty, !response.text("device").isEmpty else { throw CompanionError("Pairing returned incomplete authorization. Create a new invitation on your Mac.") }
          let saved = DeviceCredential(address: url.absoluteString, token: response.text("token"), device: response.text("device"))
          try await vault.save(saved)
          savedCredential = true
          try Task.checkCancellation()
          credential = saved
          paired = true
          phase = .connecting
          await refresh()
          return
        }
        try await Task.sleep(for: .seconds(2))
      }
      throw CompanionError("The invitation expired. Choose Show QR code in Settings → Remote on your Mac.")
    } catch is CancellationError {
      if savedCredential { try? await vault.remove() }
      message = "Pairing cancelled. Create a new invitation on the Mac to try again."
    } catch { message = error.localizedDescription }
  }

  func refresh() async {
    guard let api, !refreshing else { return }
    refreshing = true
    defer { refreshing = false }
    let request = generation
    do {
      let catalog = try await api.rpc("companion.catalog").object
      guard catalog.number("protocol") == 1 else { throw CompanionError("Update SuperQode on your Mac and this \(CompanionDevice.name) together to use this connection.") }
      async let projectPage = api.rpc("projects.list")
      async let jobPage = api.rpc("jobs.list")
      let (projectResult, jobResult) = try await (projectPage, jobPage)
      try Task.checkCancellation()
      guard request == generation, paired else { return }
      let nextProfiles = catalog.records("profiles")
      let nextProjects = projectResult.array.map { RemoteRecord(raw: $0.object) }
      let nextJobs = jobResult.array.map { RemoteRecord(raw: $0.object) }
      if profiles != nextProfiles { profiles = nextProfiles; factories = [] }
      if projects != nextProjects {
        projects = nextProjects
        factories = []
        workReviews = workReviews.filter { key,_ in nextProjects.contains { $0.id == key } }
        workPresets = workPresets.filter { key,_ in nextProjects.contains { $0.id == key } }
        workSync = workSync.filter { key,_ in nextProjects.contains { $0.id == key } }
        quorumWorkflows = quorumWorkflows.filter { key, _ in nextProjects.contains { $0.id == key } }
        quorumReceipts = quorumReceipts.filter { key, _ in nextProjects.contains { $0.id == key } }
        quorumListIssues = quorumListIssues.filter { key, _ in nextProjects.contains { $0.id == key } }
      }
      if jobs != nextJobs { jobs = nextJobs }
      if !isPreview {
        CompanionNotifications.shared.requestAuthorizationIfNeeded()
        CompanionNotifications.shared.observe(jobs: nextJobs, projectLabel: projectLabel)
      }
      let nextSuites = catalog.records("suites")
      if suites != nextSuites { suites = nextSuites }
      let nextSuperagents = await fetchSuperagents(using: api)
      guard request == generation, paired else { return }
      if superagents != nextSuperagents { superagents = nextSuperagents }
      permissions = Set((catalog["permissions"]?.array ?? []).map(\.text))
      features = catalog.object("features")
      let expiry = catalog.object("device").number("expires")
      deviceExpires = expiry > 0 ? Date(timeIntervalSince1970: expiry) : nil
      phase = .connected
      lastConnected = Date()
      message = ""
      missedConnections = 0
    } catch is CancellationError { }
    catch { if request == generation { connectionFailed(error) } }
  }

  func refreshActivity() async {
    guard let api else { return }
    let request = generation
    do {
      async let projectPage = api.rpc("projects.list")
      async let jobPage = api.rpc("jobs.list")
      async let catalogPage = api.rpc("companion.catalog")
      let (projectResult, jobResult, catalogResult) = try await (projectPage, jobPage, catalogPage)
      try Task.checkCancellation()
      guard request == generation, paired else { return }
      let catalog = catalogResult.object
      guard catalog.number("protocol") == 1 else { return }
      let nextProfiles = catalog.records("profiles")
      let nextProjects = projectResult.array.map { RemoteRecord(raw: $0.object) }
      let next = jobResult.array.map { RemoteRecord(raw: $0.object) }
      if profiles != nextProfiles { profiles = nextProfiles; factories = [] }
      if projects != nextProjects {
        projects = nextProjects
        factories = []
        workReviews = workReviews.filter { key,_ in nextProjects.contains { $0.id == key } }
        workPresets = workPresets.filter { key,_ in nextProjects.contains { $0.id == key } }
        workSync = workSync.filter { key,_ in nextProjects.contains { $0.id == key } }
        quorumWorkflows = quorumWorkflows.filter { key, _ in nextProjects.contains { $0.id == key } }
        quorumReceipts = quorumReceipts.filter { key, _ in nextProjects.contains { $0.id == key } }
        quorumListIssues = quorumListIssues.filter { key, _ in nextProjects.contains { $0.id == key } }
      }
      if jobs != next { jobs = next }
      if !isPreview {
        CompanionNotifications.shared.observe(jobs: next, projectLabel: projectLabel)
      }
      permissions = Set((catalog["permissions"]?.array ?? []).map(\.text))
      features = catalog.object("features")
      let nextSuperagents = await fetchSuperagents(using: api)
      guard request == generation, paired else { return }
      if superagents != nextSuperagents { superagents = nextSuperagents }
      missedConnections = 0
      lastConnected = Date()
      if phase != .connected { await refresh() }
    } catch is CancellationError { }
    catch { if request == generation { connectionFailed(error) } }
  }

  private func handleRevocation(_ error: Error) -> Bool {
    let value = error.localizedDescription
    let lower = value.lowercased()
    if (error as? CompanionError)?.status == 403 && (lower.contains("expired") || lower.contains("revoked")) {
      // Discard replies already in flight, even when the credential is retained.
      generation += 1
      phase = .authorizationExpired
      suites = []; permissions = []; features = [:]; deviceExpires = nil
      quorumListIssues = [:]
      factoryIssue = ""; watchDraftID = nil
      profiles = []; projects = []; jobs = []; superagents = []; quorumReceipts = [:]; quorumWorkflows = [:]; workReviews=[:]; workPresets=[:]; workSync=[:]; factories = []
      message = value
      missedConnections = 0
      WatchBridge.shared.publish(force: true)
      return true
    }
    return false
  }

  private func connectionFailed(_ error: Error) {
    if handleRevocation(error) { return }
    let value = error.localizedDescription
    // The Mac answered with a real error, such as a project that is no longer shared
    // or a missing permission. Show it as it is; the connection itself is fine.
    let transport = (error as? CompanionError)?.transport ?? (error is URLError)
    if !transport {
      missedConnections = 0
      if phase == .connecting { phase = .offline }
      message = value
      return
    }
    // Only transport failures count as a missed connection. One slow request is not
    // a lost pairing, so keep the session and retry.
    missedConnections += 1
    guard missedConnections >= 2 || phase != .connected else { return }
    phase = .offline
    message = "Reconnecting to your Mac…"
  }

  func disconnect() async {
    if isPreview { exitExploreMode(); return }
    generation += 1
    pairingTask?.cancel()
    do {
      try await vault.remove()
      watchDraftID = nil
      credential = nil
      paired = false
      factories = []; factoryIssue = ""; selectedTab = 0
      phase = .unpaired
      profiles = []; projects = []; jobs = []; superagents = []; quorumReceipts = [:]; quorumWorkflows = [:]; workReviews=[:]; workPresets=[:]; workSync=[:]; suites = []; permissions = []
      quorumListIssues = [:]
      features = [:]
      deviceExpires = nil
      message = ""
      WatchBridge.shared.publish(force: true)
    } catch { message = error.localizedDescription }
  }

  func enterExploreMode() {
    guard !paired, !connecting else { return }
    generation += 1
    address = ExploreWorkspace.address
    paired = true
    isPreview = true
    restoring = false
    phase = .connected
    profiles = [ExploreWorkspace.profileRecord]
    projects = [RemoteRecord(raw: ["id": .string(ExploreWorkspace.project), "name": .string("SuperQode Studio")])]
    jobs = ExploreWorkspace.jobs
    suites = ExploreWorkspace.catalog.object.records("suites")
    permissions = Set(ExploreWorkspace.permissions)
    features = ExploreWorkspace.catalog.object.object("features")
    message = ""
  }
  func exitExploreMode() {
    guard isPreview else { return }
    generation += 1
    isPreview = false
    factories = []; factoryIssue = ""
    paired = false
    phase = .unpaired
    address = ""; pairingCode = ""; message = ""
    projects = []; profiles = []; jobs = []; superagents = []; quorumReceipts = [:]; quorumWorkflows = [:]; workReviews=[:]; workPresets=[:]; workSync=[:]; suites = []; permissions = []; features = [:]
    quorumListIssues = [:]
    selectedTab = 0
  }

  private func fetchSuperagents(using api: any CompanionTransport) async -> [RemoteRecord] {
    guard !isPreview else { return [] }
    let request = generation
    do {
      let result = try await api.rpc("superagents.list")
      return result.array.map { RemoteRecord(raw: $0.object) }
    } catch {
      if request == generation { _ = handleRevocation(error) }
      return []
    }
  }

  /// Re-read the roster after a management action and push the Watch snapshot.
  func refreshSuperagents() async {
    guard let api, reachable, !isPreview else { return }
    let request = generation
    let next = await fetchSuperagents(using: api)
    guard request == generation, reachable else { return }
    if superagents != next { superagents = next }
    WatchBridge.shared.publish(force: true)
  }

  /// Create a repository Superagent on the paired Mac (shared Git projects only).
  func createSuperagent(project: String, name: String, role: String, memoryEnabled: Bool, sessionID: String? = nil) async throws -> RemoteRecord {
    guard let api, canMutate, permissions.contains("tasks") else {
      throw CompanionError("Connect to your Mac with task permission to create a Superagent.")
    }
    var params: [String: JSONValue] = [
      "name": .string(name), "role": .string(role), "memory_enabled": .bool(memoryEnabled),
    ]
    if let sessionID, !sessionID.isEmpty {
      params["session_id"] = .string(sessionID)
    } else {
      params["project"] = .string(project)
    }
    let result = try await api.rpc("superagents.create", params, key: "sa-create-" + UUID().uuidString).object
    await refreshSuperagents()
    return RemoteRecord(raw: result)
  }

  /// Rename, re-role, toggle memory or pause/resume/archive. Provider switching stays on the Mac.
  func updateSuperagent(id: String, fields: [String: JSONValue]) async throws -> RemoteRecord {
    guard let api, canMutate, permissions.contains("tasks") else {
      throw CompanionError("Connect to your Mac with task permission to edit this Superagent.")
    }
    var params = fields
    params["agent_id"] = .string(id)
    let result = try await api.rpc("superagents.update", params, key: "sa-update-" + UUID().uuidString).object
    await refreshSuperagents()
    return RemoteRecord(raw: result)
  }

  /// Delete the identity (never the Git repository). Requires the approval-grade grant.
  func deleteSuperagent(id: String, clearMemory: Bool) async -> Bool {
    guard let api, canMutate, permissions.contains("approve") else { return false }
    do {
      _ = try await api.rpc("superagents.delete", [
        "agent_id": .string(id), "clear_memory": .bool(clearMemory),
      ], key: "sa-delete-" + UUID().uuidString)
      await refreshSuperagents()
      return true
    } catch {
      return false
    }
  }

  // Limit Watch refresh to four authorized repositories, prioritizing recent work.
  var watchReviewProjects: [String] {
    let grants = Set(profiles.map { $0.text("project") }).intersection(projects.map(\.id))
    var seen = Set<String>()
    let ordered = sessions.map { $0.sessionKey.project } + projects.map(\.id)
    return Array(ordered.filter { grants.contains($0) && seen.insert($0).inserted }.prefix(4))
  }

  func refreshWatchReviews() async {
    let request = generation
    for id in watchReviewProjects {
      guard request == generation, watchEnabled, reachable, paired, !isPreview, !Task.isCancelled else { break }
      await syncWork(id)
      _ = await loadQuorumReceipts(project: id, publish: false)
    }
  }

  func syncWork(_ project:String) async {
    let current=generation
    guard !isPreview,reachable,let api,projects.contains(where:{$0.id == project}) else{return}
    do {
      let data=try await api.rpc("quorum.activity",["project":.string(project)]).object
      guard current == generation,!Task.isCancelled,reachable,projects.contains(where:{$0.id == project}) else{return}
      let previous=workReviews[project] ?? []
      workReviews[project]=data.records("items").map { row in
        guard let old=previous.first(where:{$0.id == row.id}),old.raw.number("revision") > row.raw.number("revision") else{return row}
        return old
      }
      workPresets[project]=data.records("presets")
      workSync[project]=Date()
    }catch{
      if current==generation && !Task.isCancelled && !handleRevocation(error) {
        workReviews[project]=nil;workPresets[project]=nil;workSync[project]=nil
      }
    }
  }

  func workAction(_ project:String,_ item:RemoteRecord,stop:Bool) async -> Bool {
    guard canMutate,let api,projects.contains(where:{$0.id == project}),
      stop ? permissions.contains("cancel") : permissions.isSuperset(of:["review","tasks"]) else{return false}
    let current=generation
    var params:[String:JSONValue]=["project":.string(project)]
    params[stop ? "run_id":"id"] = .string(item.id)
    let key=stop ? "stop-"+item.id+"-"+String(Int(item.raw.number("revision"))) : item.text("request")
    guard !key.isEmpty else{return false}
    do {
      _=try await api.rpc(stop ? "quorum.stop":"quorum.preset",params,key:key)
      guard current==generation else{return false}
      await syncWork(project)
      return true
    } catch {
      if current == generation { _ = handleRevocation(error) }
      return false
    }
  }

  /// Delete a stored Quorum receipt on the paired Mac (requires the review permission).
  func deleteQuorumReceipt(project: String, runID: String) async -> Bool {
    guard !isPreview, reachable, canMutate, permissions.contains("review"), let api,
      !runID.isEmpty, projects.contains(where: { $0.id == project }) else { return false }
    do {
      _ = try await api.rpc("quorum.delete", [
        "project": .string(project),
        "run_id": .string(runID),
      ], key: UUID().uuidString)
      quorumReceipts[project]?.removeAll { $0.text("run_id") == runID }
      WatchBridge.shared.publish(force: true)
      return true
    } catch {
      return false
    }
  }

  /// Refill a slot as soon as any project finishes so one slow Mac response can't stall the list.
  func preloadQuorumReceipts(for projects: [RemoteRecord],
                             publish: @MainActor () -> Void = { WatchBridge.shared.publish() }) async {
    guard !projects.isEmpty, reachable, !isPreview, !Task.isCancelled else { return }
    let request = generation
    let limit = 4
    await withTaskGroup(of: Void.self) { group in
      for (index, project) in projects.enumerated() {
        if index >= limit { await group.next() }
        guard !Task.isCancelled, request == generation, reachable else {
          group.cancelAll()
          return
        }
        group.addTask { @MainActor [self] in
          guard !Task.isCancelled, request == generation else { return }
          _ = await loadQuorumReceipts(project: project.id, publish: false)
        }
      }
    }
    guard !Task.isCancelled, request == generation, reachable else { return }
    publish()
  }

  /// Read-only project-scoped Quorum receipts (never expands session-only permissions).
  func loadQuorumReceipts(project: String, publish: Bool = true) async -> [RemoteRecord] {
    let request = generation
    guard !isPreview, reachable, let api, projects.contains(where: { $0.id == project }) else { return [] }
    do {
      let res = try await api.rpc("quorum.list", [
        "project": .string(project),
        "limit": .number(5),
      ]).object
      guard case .array = res["items"] else { throw CompanionError("The Mac returned an incomplete review list.") }
      let items = res.records("items")
      guard request == generation, !Task.isCancelled, reachable,
        projects.contains(where: { $0.id == project }) else { return [] }
      quorumWorkflows[project] = res.records("workflows")
      quorumListIssues[project] = nil
      quorumReceipts[project] = items
      if publish { WatchBridge.shared.publish(force: true) }
      return items
    } catch {
      guard request == generation, !Task.isCancelled, !handleRevocation(error), reachable,
        projects.contains(where: { $0.id == project }) else { return [] }
      quorumListIssues[project] = error.localizedDescription
      quorumWorkflows[project] = nil
      quorumReceipts[project] = nil
      if publish { WatchBridge.shared.publish(force: true) }
      return []
    }
  }
}
