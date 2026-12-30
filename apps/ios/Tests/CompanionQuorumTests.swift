import XCTest
@testable import SuperQodeCompanion

private actor QuorumTransport: CompanionTransport {
  private var tasksOnly = false
  private var permissions = ["read", "tasks"]
  private var localOnly = false
  private var listFails = true

  func configure(tasksOnly: Bool, permissions: [String], localOnly: Bool = false) {
    self.tasksOnly = tasksOnly
    self.permissions = permissions
    self.localOnly = localOnly
  }

  func post(_ path: String, _ payload: [String: JSONValue], key: String?) async throws -> JSONValue {
    throw CompanionError("Unexpected post")
  }

  func rpc(_ method: String, _ params: [String: JSONValue], key: String?) async throws -> JSONValue {
    if method == "companion.catalog" {
      return .object([
        "protocol": .number(1), "permissions": .array(permissions.map(JSONValue.string)),
        "profiles": .array([.object(["project": .string(ExploreWorkspace.project), "local_only": .bool(localOnly)])]),
        "features": .object(["quorum_workflows": .bool(true), "quorum_workflows_tasks_only": .bool(tasksOnly),
                             "quorum_workflow_continue": .bool(tasksOnly)])
      ])
    }
    if method == "quorum.list" {
      if listFails { listFails = false; throw CompanionError("Try again on Mac") }
      return .object(["items": .array([]), "workflows": .array([.object(["run_id": .string("wfr-1")])])])
    }
    return try await ExploreTransport().rpc(method, params, key: key)
  }
}

/// Hold the first four requests until the test frees a slot. Project zero can stay slow.
private actor QuorumBatchTransport: CompanionTransport {
  let firstWave = XCTestExpectation(description: "Four requests in flight")
  let lastProject = XCTestExpectation(description: "Later projects started")
  private let ids = (0..<7).map { "project-\($0)" }
  private var blocked: [String: CheckedContinuation<Void, Never>] = [:]
  private var holding = true
  private var active = 0
  private(set) var peak = 0
  private(set) var started = 0

  func release(keepingFirst: Bool = false) {
    holding = false
    for id in ids where !keepingFirst || id != ids.first {
      blocked.removeValue(forKey: id)?.resume()
    }
  }

  func post(_ path: String, _ payload: [String: JSONValue], key: String?) async throws -> JSONValue {
    throw CompanionError("Unexpected post")
  }

  func rpc(_ method: String, _ params: [String: JSONValue], key: String?) async throws -> JSONValue {
    if method == "companion.catalog" {
      return .object(["protocol": .number(1), "profiles": .array(ids.map { .object(["project": .string($0)]) })])
    }
    if method == "projects.list" { return .array(ids.map { .object(["id": .string($0)]) }) }
    guard method == "quorum.list" else { return .array([]) }
    let id = params.text("project")
    active += 1
    defer { active -= 1 }
    peak = max(peak, active)
    started += 1
    if started == 4 { firstWave.fulfill() }
    if id == ids.last { lastProject.fulfill() }
    if holding { await withCheckedContinuation { blocked[id] = $0 } }
    if id == ids[1] { throw CompanionError("Project unavailable") }
    return .object(["items": .array([])])
  }
}

final class CompanionQuorumTests: XCTestCase {
  @MainActor func testPreloadRefillsSlotsAndPublishesOnceAfterSlowProject() async {
    let api = QuorumBatchTransport()
    let vault = MemoryVault(DeviceCredential(address: ExploreWorkspace.address, token: "fixture", device: "phone"))
    let store = CompanionStore(vault: vault, makeTransport: { _, _ in api })
    await store.restore()
    var publishes = 0
    let preload = Task { await store.preloadQuorumReceipts(for: store.toolProjects) { publishes += 1 } }
    await fulfillment(of: [api.firstWave], timeout: 3)
    await api.release(keepingFirst: true)
    await fulfillment(of: [api.lastProject], timeout: 3)
    XCTAssertNil(store.quorumReceipts["project-0"])
    XCTAssertEqual(publishes, 0)
    await api.release()
    await preload.value
    let peak = await api.peak
    XCTAssertEqual(peak, 4)
    XCTAssertEqual(publishes, 1)
    XCTAssertEqual(store.quorumListIssues["project-1"], "Project unavailable")
    XCTAssertEqual(store.quorumReceipts.count, 6)
  }

  @MainActor func testCancelledPreloadDoesNotPublishOrStartMoreProjects() async {
    let api = QuorumBatchTransport()
    let vault = MemoryVault(DeviceCredential(address: ExploreWorkspace.address, token: "fixture", device: "phone"))
    let store = CompanionStore(vault: vault, makeTransport: { _, _ in api })
    await store.restore()
    let preload = Task {
      await store.preloadQuorumReceipts(for: store.toolProjects) { XCTFail("Cancelled batch published") }
    }
    await fulfillment(of: [api.firstWave], timeout: 3)
    preload.cancel()
    await api.release()
    await preload.value
    let started = await api.started
    XCTAssertEqual(started, 4)
    XCTAssertTrue(store.quorumReceipts.isEmpty)
  }

  @MainActor func testLaunchTracksPairedMacAndUpdatedPermissions() async {
    let api = QuorumTransport()
    let project = ExploreWorkspace.project
    let vault = MemoryVault(DeviceCredential(address: ExploreWorkspace.address, token: "fixture", device: "phone"))
    let store = CompanionStore(vault: vault, makeTransport: { _, _ in api })
    await store.restore()
    XCTAssertFalse(store.canLaunchWorkflow(project))
    XCTAssertNotNil(store.workflowAccessIssue(project, continuing: true))
    await api.configure(tasksOnly: false, permissions: ["read", "tasks", "review"])
    await store.refreshActivity()
    XCTAssertTrue(store.canLaunchWorkflow(project))
    await api.configure(tasksOnly: true, permissions: ["read", "tasks"])
    await store.refreshActivity()
    XCTAssertTrue(store.canLaunchWorkflow(project))
    XCTAssertNil(store.workflowAccessIssue(project, continuing: true))
    XCTAssertFalse(store.canLaunchWorkflow("unshared"))
    _ = await store.loadQuorumReceipts(project: project)
    XCTAssertNotNil(store.quorumListIssues[project])
    XCTAssertNil(store.quorumReceipts[project])
    _ = await store.loadQuorumReceipts(project: project)
    XCTAssertNil(store.quorumListIssues[project])
    XCTAssertEqual(store.quorumWorkflows[project]?.first?.id, "wfr-1")
    await api.configure(tasksOnly: true, permissions: ["read", "review", "approve"])
    await store.refreshActivity()
    XCTAssertFalse(store.canLaunchWorkflow(project))
    XCTAssertNotNil(store.workflowAccessIssue(project, continuing: true))
    await api.configure(tasksOnly: true, permissions: ["read", "tasks"], localOnly: true)
    await store.refreshActivity()
    XCTAssertFalse(store.canLaunchWorkflow(project))
    XCTAssertNotNil(store.workflowAccessIssue(project, continuing: true))
  }

  func testContinueRequiresCurrentNonGateAttempt() {
    let paused: [String: JSONValue] = ["status": .string("paused"), "resume_count": .number(0)]
    for status in ["paused", "stopped", "cancelled", "interrupted"] {
      var data = paused
      data["status"] = .string(status)
      XCTAssertTrue(WorkflowState(data: data).canContinue)
      XCTAssertFalse(WorkflowState(data: data).canResume)
    }
    for flag in ["running", "evidence_stale", "truncated", "applied", "apply_pending", "writer_pending", "has_gate"] {
      var data = paused
      data[flag] = .bool(true)
      XCTAssertFalse(WorkflowState(data: data).canContinue)
    }
    for field: [String: JSONValue] in [
      ["status": .string("running")], ["status": .string("completed")],
      ["status": .string("failed")],
      ["resume_count": .bool(false)], ["resume_count": .number(-1)], ["resume_count": .number(1.5)],
      ["pending_human_gate": .object([:])],
      ["pending_human_gate": .object(["stage_id": .string("plan"), "gate_digest": .string("gate")])]
    ] {
      XCTAssertFalse(WorkflowState(data: paused.merging(field) { _, new in new }).canContinue)
    }
    XCTAssertFalse(WorkflowState(data: ["status": .string("paused")]).canContinue)
    let dirty = paused.merging(["reason": .string("Uncommitted changes in this workspace")]) { _, new in new }
    XCTAssertTrue(WorkflowState(data: dirty).needsCleanCheckout)
  }

  func testProjectsWithActivityAndHistoryComeFirst() {
    let projects = ["empty", "receipts", "paused", "gate", "live", "unloaded"].map {
      RemoteRecord(raw: ["id": .string($0)])
    }
    let rows = QuorumProjectOrder.sorted(projects, workflows: [
      "gate": [RemoteRecord(raw: ["has_gate": .bool(true)])],
      "paused": [RemoteRecord(raw: ["status": .string("paused")])]
    ], activity: ["live": [RemoteRecord(raw: ["status": .string("running")])]],
       receipts: ["receipts": [RemoteRecord(raw: ["run_id": .string("r")])], "empty": []])
    XCTAssertEqual(rows.map(\.id), ["gate", "live", "receipts", "paused", "empty", "unloaded"])
  }

  func testGuestReplyCarriesMachineAndCLI() throws {
    let job = RemoteRecord(raw: ["guest": .object([
      "machine": .string("dev"), "name": .string("Development"), "network_mode": .string("nat"), "agent": .string("codex")
    ])])
    let route = try XCTUnwrap(GuestDestination.from(job))
    XCTAssertEqual(route.name, "Development")
    var request: [String: JSONValue] = ["parent_id": .string("previous")]
    try route.add(to: &request, profile: "project:one")
    XCTAssertEqual(request.text("parent_id"), "previous")
    XCTAssertEqual(request.text("execution_target"), "superagentos")
    XCTAssertEqual(request.text("guest_agent"), "codex")
    XCTAssertEqual(request.object("superagentos"), ["machine": .string("dev"), "network_mode": .string("nat"), "auto_start": .bool(false)])
    XCTAssertEqual(request.text("profile"), "project:one")
    XCTAssertEqual(request.text("interaction_mode"), "code")
    XCTAssertThrowsError(try route.add(to: &request, profile: ""))
  }

  func testIncompleteGuestRouteCannotBecomeHostReply() throws {
    let partial = RemoteRecord(raw: ["request": .object(["harness": .string("superagentos:codex")])])
    let guest = try XCTUnwrap(GuestDestination.from(partial))
    var request: [String: JSONValue] = [:]
    XCTAssertThrowsError(try guest.add(to: &request, profile: "project:one"))
    XCTAssertTrue(request.isEmpty)
    XCTAssertNil(GuestDestination.from(RemoteRecord(raw: ["harness": .string("codex")])))
    XCTAssertFalse(GuestDestination(machine: "dev", network: "nat", agent: "other").complete)
    XCTAssertFalse(GuestDestination(machine: "dev", network: "unknown", agent: "codex").complete)
  }

  func testLastGuestProgressSurvivesOtherEvents() {
    func phase(_ name: String) -> RemoteRecord {
      RemoteRecord(raw: ["data": .object(["event": .string("superagentos.status"),
        "payload": .object(["phase": .string(name), "detail": .string(name + " in VM")])])])
    }
    let events = [phase("sync"), phase("run"), RemoteRecord(raw: [:])]
    XCTAssertEqual(GuestDestination.progress(events), "run in VM")
    XCTAssertEqual(activityEventSummary(events[1]).subtitle, "run in VM")
  }

  func testGuestDraftRoundTripAndLegacyDecode() throws {
    var draft = LocalDraft(project: "p", parent: nil)
    let legacy = try JSONEncoder().encode(draft)
    XCTAssertNil(try JSONDecoder().decode(LocalDraft.self, from: legacy).guest)
    draft.guest = GuestDestination(machine: "dev", network: "offline", agent: "grok")
    XCTAssertEqual(try JSONDecoder().decode(LocalDraft.self, from: JSONEncoder().encode(draft)).guest, draft.guest)
  }

  func testWorkflowStatusAndSummary() {
    let data: [String: JSONValue] = [
      "status": .string("running"), "stage_count": .number(2), "agreement": .number(0.75),
      "stages": .array([.object(["id": .string("plan"), "rounds": .number(2)])])
    ]
    let state = WorkflowState(data: data)
    XCTAssertEqual(state.title, "Running")
    XCTAssertTrue(state.summary.contains("1/2 stages · 2 rounds · 75%"))
    XCTAssertEqual(WorkflowState(data: ["status": .string("cancelled")]).title, "Stopped")
    XCTAssertEqual(WorkflowState(data: ["status": .string("completed")]).title, "Completed")
    XCTAssertEqual(WorkflowState(data: ["has_gate": .bool(true)]).title, "Needs Approval")
  }

  func testResumeRequiresFullCurrentGate() {
    var data: [String: JSONValue] = ["status": .string("paused"),
      "pending_human_gate": .object(["stage_id": .string("build")])]
    XCTAssertFalse(WorkflowState(data: data).canResume)
    data["pending_human_gate"] = .object(["stage_id": .string("build"), "gate_digest": .string("stage-1")])
    XCTAssertTrue(WorkflowState(data: data).canResume)
    for flag in ["running", "evidence_stale", "truncated"] {
      XCTAssertFalse(WorkflowState(data: data.merging([flag: .bool(true)]) { _, new in new }).canResume)
    }
  }

  func testApplyRequiresReviewedDiffAndDigest() {
    var data: [String: JSONValue] = ["status": .string("completed"), "can_apply": .bool(true)]
    XCTAssertEqual(WorkflowState(data: data).title, "Ready to Apply")
    XCTAssertFalse(WorkflowState(data: data).canApply)
    data["candidate_digest"] = .string("candidate")
    XCTAssertFalse(WorkflowState(data: data).canApply)
    data["diff"] = .string("+change")
    XCTAssertTrue(WorkflowState(data: data).canApply)
    for flag in ["running", "evidence_stale", "truncated", "applied", "apply_pending"] {
      XCTAssertFalse(WorkflowState(data: data.merging([flag: .bool(true)]) { _, new in new }).canApply)
    }
  }
}
