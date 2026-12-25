import Foundation
import XCTest
import UIKit
@testable import SuperQodeCompanion

private actor MemoryVault: DeviceCredentialVault {
  var credential: DeviceCredential?
  private(set) var reads = 0
  private(set) var removals = 0
  init(_ credential: DeviceCredential? = nil) { self.credential = credential }
  func load() -> DeviceCredential? { reads += 1; return credential }
  func save(_ value: DeviceCredential) { credential = value }
  func remove() { removals += 1; credential = nil }
}

private actor WorkflowTransport: CompanionTransport {
  var revoked = false
  private var additionalSessions = 0
  func addSessions(_ count: Int) { additionalSessions = count }
  var blockProjects = false
  var projectEntered = false
  var entryWaiters: [CheckedContinuation<Void, Never>] = []
  var projectRelease: CheckedContinuation<Void, Never>?
  private(set) var pairCalls = 0
  func setRevoked() { revoked = true }
  func holdProjects() { blockProjects = true }
  func waitForProject() async {
    if projectEntered { return }
    await withCheckedContinuation { entryWaiters.append($0) }
  }
  func releaseProjects() { projectRelease?.resume(); projectRelease = nil }
  func post(_ path: String, _ payload: [String: JSONValue], key: String?) -> JSONValue {
    if path == "v1/pair" {
      pairCalls += 1
      return .object(["id": .string("fixture"), "claim": .string("fixture-claim"), "expires": .number(Date().addingTimeInterval(60).timeIntervalSince1970)])
    }
    return .object(["state": .string("denied")])
  }
  func rpc(_ method: String, _ params: [String: JSONValue], key: String?) async throws -> JSONValue {
    if method == "factory.list" {
      var page = try await ExploreTransport().rpc(method, params, key: key).object
      var grant = page.object("launch")
      grant["mode"] = .string("watch")
      page["launch"] = .object(grant)
      return .object(page)
    }
    if method == "factory.launch" {
      guard params.flag("confirmed"), params.text("revision") == "sample",
        params.text("project") == ExploreWorkspace.project, key?.hasPrefix("trial-") == true else {
        throw CompanionError("Wrong trial target")
      }
      return .object(["run": .string("test"), "source": .string(params.text("source"))])
    }
    if revoked { throw CompanionError("Device authorization expired or was revoked", status: 403) }
    if method == "jobs.get", params.text("id") == "paged" {
      let first = params.number("after") == 0
      let event: JSONValue = .object(["type": .string("harness_event"), "data": .object([
        "event": .string("delta"), "payload": .object(["text": .string(first ? "page " : "two")])])])
      return .object(["events": .array([event]), "next_sequence": .number(first ? 1 : 2),
                      "has_more_events": .bool(first)])
    }
    if method == "superagents.list" {
      return .array([.object(["id": .string("atlas"), "name": .string("Atlas"),
        "project_id": .string(ExploreWorkspace.project), "memory_enabled": .bool(true),
        "memory_count": .number(4)])])
    }
    if method == "superagents.create" {
      guard params.text("project") == ExploreWorkspace.project, key?.hasPrefix("sa-create-") == true else {
        throw CompanionError("Wrong create target")
      }
      return .object(["id": .string("nova"), "name": .string(params.text("name", "Superagent")),
        "project_id": .string(params.text("project")), "memory_enabled": .bool(params.flag("memory_enabled")),
        "status": .string("active")])
    }
    if method == "superagents.update" {
      guard params.text("agent_id") == "atlas", key?.hasPrefix("sa-update-") == true,
        params["memory_provider"] == nil, params["harness"] == nil else {
        throw CompanionError("Wrong update target")
      }
      return .object(["id": .string("atlas"), "name": .string(params.text("name", "Atlas")),
        "project_id": .string(ExploreWorkspace.project), "memory_enabled": .bool(params.flag("memory_enabled")),
        "status": .string(params.text("status", "active"))])
    }
    if method == "superagents.delete" {
      guard params.text("agent_id") == "atlas", key?.hasPrefix("sa-delete-") == true else {
        throw CompanionError("Wrong delete target")
      }
      return .object(["deleted": .bool(true), "id": .string("atlas")])
    }
    if method == "quorum.list" {
      guard params.text("project") == ExploreWorkspace.project else { throw CompanionError("Unexpected project") }
      return .object(["items": .array([.object(["run_id": .string("check"),
        "decision": .object(["verdict": .string("HOLD")])])])])
    }
    if method == "jobs.list" {
      let extra: [JSONValue] = (0..<additionalSessions).map { index in
        let id = "fixture-\(index)"
        return .object(["id": .string(id), "conversation_id": .string(id), "title": .string(id),
                        "project": .string(ExploreWorkspace.project), "status": .string("completed"),
                        "kind": .string("task"), "updated": .number(Double(index))])
      }
      return .array(extra + ExploreWorkspace.jobs.map { job in
        var fields = job.raw
        fields["mcp_task_id"] = .string("private-id")
        fields["mcp_attempt"] = .number(2)
        fields["mcp_events"] = .number(17)
        return .object(fields)
      })
    }
    if method == "projects.list", blockProjects {
      projectEntered = true
      entryWaiters.forEach { $0.resume() }; entryWaiters = []
      await withCheckedContinuation { projectRelease = $0 }
    }
    return try await ExploreTransport().rpc(method, params, key: key)
  }
}

final class CompanionWorkflowTests: XCTestCase {
  func testProtectedImageDraftSurvivesRelaunchAndIsRemovedWithDraft() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let repository = DraftRepository(directory: directory)
    var draft = LocalDraft(project: "project")
    let bytes = Data([1, 2, 3, 4])
    let image = try await repository.stageImage(draft: draft.id, name: "fixture.png", data: bytes)
    draft.images = [image]
    try await repository.save(draft)
    let restored = try await DraftRepository(directory: directory).list()
    XCTAssertEqual(restored.first?.images, [image])
    XCTAssertEqual(restored.first?.profile, "")
    let protected = directory.appendingPathComponent("draft-images").appendingPathComponent(draft.id).appendingPathComponent(image.id)
    XCTAssertEqual(try protected.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, true)
    let protection = try FileManager.default.attributesOfItem(atPath: protected.path)[.protectionKey] as? FileProtectionType
    // The iOS 27 simulator volume accepts the protection request and then reports no class.
    // A device that stores one must store complete protection.
    if protection != nil {
      XCTAssertEqual(protection, .complete)
    }
    let original = try await repository.imageData(draft: draft.id, image: image)
    XCTAssertEqual(original, bytes)
    try await repository.remove(draft.id)
    XCTAssertFalse(FileManager.default.fileExists(atPath: protected.path))
  }
  func testEmptyNewFileAndQueuedTaskDraftsKeepTheirOriginalKind() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let repository = DraftRepository(directory: directory)
    var file = LocalDraft(project: "project")
    file.fileEdit = SavedFileEdit(path: "empty.py", digest: "", text: "", create: true)
    try await repository.save(file)
    var queued = LocalDraft(project: "project")
    queued.prompt = "Review this later"; queued.enqueue = true
    try await repository.save(queued)
    let restored = try await repository.list()
    XCTAssertEqual(restored.first { $0.id == file.id }?.fileEdit, file.fileEdit)
    XCTAssertEqual(restored.first { $0.id == queued.id }?.enqueue, true)
  }
  func testFeatureInventoryLoadsAndDoesNotClaimMacOnlyFeaturesAreMobile() {
    let ids = CompanionFeature.all.map(\.id)
    XCTAssertFalse(ids.isEmpty)
    XCTAssertEqual(Set(ids).count, ids.count)
    let terminal = CompanionFeature.all.first { $0.id == "terminal" }
    XCTAssertEqual(terminal?.parity, "mac_only")
    XCTAssertNil(terminal?.workflow)
    XCTAssertFalse(CompanionFeature.onIPhone.contains { $0.id == "terminal" })
    XCTAssertEqual(CompanionFeature.all.first { $0.id == "pro" }?.parity, "preview")
    XCTAssertEqual(CompanionFeature.all.first { $0.id == "review" }?.workflow, .review)
    XCTAssertEqual(CompanionFeature.all.first { $0.id == "factory_studio" }?.workflow, .factory)
    XCTAssertTrue(CompanionFeature.onIPhone.contains { $0.id == "factory_studio" })
  }
  func testRunStatsFormatsDurationTokensAndEstimatesOnlyWhenUnreported() {
    let reported = CompanionRunStats(
      sent: Date(timeIntervalSince1970: 1000),
      finished: Date(timeIntervalSince1970: 1042),
      model: "qwen3-coder:30b",
      usage: ["tokens_in": .number(1500), "tokens_out": .number(300), "cost": .number(0.0123)],
      status: "completed",
      response: "Hello world")
    XCTAssertEqual(reported.duration, 42)
    XCTAssertTrue(reported.summaryParts.contains("Worked for 42s"))
    XCTAssertTrue(reported.summaryParts.contains("1.5k in / 300 out"))
    XCTAssertNil(reported.estimatedTokensOut)

    let unreported = CompanionRunStats(
      sent: nil, finished: nil, model: "", usage: nil, status: "completed", response: String(repeating: "a", count: 80))
    XCTAssertEqual(unreported.estimatedTokensOut, 20)
  }
  func testPlanSnapshotParsesACPPlanAndTodoCalls() {
    let planEvent = RemoteRecord(raw: [
      "type": .string("harness_event"),
      "data": .object([
        "event": .string("plan"),
        "payload": .object([
          "entries": .array([
            .object(["id": .string("1"), "content": .string("Inspect tests"), "status": .string("done")]),
            .object(["id": .string("2"), "content": .string("Apply fix"), "status": .string("in_progress")]),
          ])
        ]),
      ]),
    ])
    let items = PlanSnapshot.latest([planEvent])
    XCTAssertEqual(items.count, 2)
    XCTAssertEqual(items[0].status, "completed")
    XCTAssertEqual(items[1].status, "in_progress")
    XCTAssertEqual(PlanSnapshot.compactLine(items), "Plan 1 of 2 done · Apply fix")
  }
  func testSuperGaugeSnapshotParsesSampleFactoryQualityRecord() async throws {
    let detail = try await ExploreTransport().rpc("factory.run.inspect", ["project": .string(ExploreWorkspace.project), "run": .string("sample-factory-run")]).object
    let snapshot = SuperGaugeSnapshot.parse(detail: detail)
    XCTAssertTrue(snapshot.hasRecord)
    XCTAssertEqual(snapshot.verdict, .ship)
    XCTAssertEqual(snapshot.passedCases, 4)
    XCTAssertEqual(snapshot.totalCases, 4)
    XCTAssertEqual(snapshot.isolationPassed, true)
    XCTAssertEqual(snapshot.evaluatorsHidden, true)
    XCTAssertEqual(snapshot.evidenceComplete, true)
  }
  func testTurnChangesParsesSampleFilesAndCounts() async throws {
    let raw = try await ExploreTransport().rpc("turns.changes", ["project": .string(ExploreWorkspace.project), "job": .string(ExploreWorkspace.conversation)]).object
    let summary = CompanionTurnChanges(raw)
    XCTAssertTrue(summary.available)
    XCTAssertEqual(summary.fileCount, 2)
    XCTAssertEqual(summary.added, 14)
    XCTAssertEqual(summary.removed, 3)
    XCTAssertTrue(summary.canRestore)
  }
  @MainActor func testReviewCommentBatchCombinesMultipleCommentsAndClears() {
    let batch = ReviewCommentBatch()
    XCTAssertEqual(batch.combinedPrompt, "")
    batch.add(path: "Sources/A.swift", rangeLabel: "rows 1-3", summary: "Fix guard", feedbackText: "Feedback A")
    XCTAssertEqual(batch.combinedPrompt, "Feedback A")
    batch.add(path: "Sources/B.swift", rangeLabel: "row 10", summary: "Add test", feedbackText: "Feedback B")
    let combined = batch.combinedPrompt
    XCTAssertTrue(combined.contains("2 review comments"))
    XCTAssertTrue(combined.contains("Sources/A.swift (rows 1-3)"))
    XCTAssertTrue(combined.contains("Feedback B"))
    batch.remove(batch.items[0].id)
    XCTAssertEqual(batch.items.count, 1)
    XCTAssertEqual(batch.combinedPrompt, "Feedback B")
    batch.clear()
    XCTAssertTrue(batch.items.isEmpty)
  }
  func testActivityEventSummaryFormatsToolAndPlanEvents() {
    let toolEvent = RemoteRecord(raw: [
      "type": .string("harness_event"),
      "data": .object([
        "event": .string("tool.completed"),
        "payload": .object([
          "tool_name": .string("Run checks"),
          "status": .string("completed"),
          "arguments": .object(["command": .string("pytest -q")]),
        ]),
      ]),
    ])
    let summary = activityEventSummary(toolEvent)
    XCTAssertEqual(summary.title, "Run checks")
    XCTAssertEqual(summary.subtitle, "pytest -q")
    XCTAssertEqual(summary.symbol, "checkmark.circle.fill")
  }
  func testComparisonUsesEngineRegressionsAndKeepsUnknownCostDistinctFromZero() {
    let comparison = ExploreWorkspace.result.object.object("comparison")
    XCTAssertTrue(comparison.flag("available"))
    XCTAssertEqual(comparison.text("scope"), "held-out")
    let candidate = comparison.records("candidates")[0].raw
    XCTAssertEqual(candidate.text("state"), "regressed")
    XCTAssertEqual(candidate.object("counts").number("regression"), 1)
    XCTAssertEqual(candidate.object("counts").number("improvement"), 1)
    XCTAssertEqual(evidenceMetric(candidate["baseline_cost_usd"], currency: true), "$0.0000")
    XCTAssertEqual(evidenceMetric(candidate["candidate_cost_usd"], currency: true), "Unknown")
    let rows = candidate.records("rows")
    XCTAssertEqual(rows.filter { ComparisonFilter.regressions.includes($0) }.map { $0.text("id") }, ["queue-reconnect"])
    XCTAssertEqual(rows.filter { ComparisonFilter.improvements.includes($0) }.map { $0.text("id") }, ["cancel-routing"])
    XCTAssertTrue(ComparisonFilter.incomplete.includes(RemoteRecord(raw: ["outcome": .string("unchanged"), "fully_graded": .bool(false)])))
  }
  func testContextPickerHidesSensitiveAndKnownBinaryPaths() {
    XCTAssertTrue(visibleContextPath("Sources/模型.swift"))
    for path in ["/etc/passwd", "../outside", ".env", ".env.local/config", ".aws/config", ".ssh/id_rsa", ".git/config", ".superqode/checkpoints/snapshot", "image.png", "model.gguf"] {
      XCTAssertFalse(visibleContextPath(path), path)
    }
  }
  func testReviewIntegerParametersHaveIntegerJSONTokens() throws {
    let value = JSONValue.object(["hunk_id": .number(0), "start": .number(1), "end": .number(3)])
    let wire = String(decoding: try JSONEncoder().encode(value), as: UTF8.self)
    XCTAssertTrue(wire.contains("\"hunk_id\":0"))
    XCTAssertFalse(wire.contains("0.0"))
    XCTAssertFalse(wire.contains("1.0"))
    XCTAssertFalse(wire.contains("3.0"))
  }
  func testReferenceFilesSurviveDraftRelaunchWithoutSelectingAnotherConnection() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let repository = DraftRepository(directory: directory)
    var draft = LocalDraft(project: "project")
    draft.prompt = "Inspect these explicit files"
    draft.contextFiles = ["Sources/模型.swift", "README.md"]
    try await repository.save(draft)
    let restored = try await DraftRepository(directory: directory).list()
    XCTAssertEqual(restored.first?.contextFiles, draft.contextFiles)
    XCTAssertEqual(restored.first?.profile, "")
    XCTAssertEqual(LocalDraft(project: "new-project").contextFiles, nil)
  }
  @MainActor func testOriginalBrandAndRegisteredHarnessMarksAreBundled() {
    XCTAssertNotNil(UIImage(named: "BrandMark"))
    for asset in Set(BundledAgentIcons.assets.values) { XCTAssertNotNil(UIImage(named: asset), asset) }
    XCTAssertNotNil(Bundle.main.url(forResource: "ACP-REGISTRY-LICENSE", withExtension: "txt"))
  }
  private var credential: DeviceCredential {
    DeviceCredential(address: ExploreWorkspace.address, token: "fixture-only", device: "fixture-device")
  }
  @MainActor func testFactoryLaunchRequiresCurrentRevisionAndWatchSharing() async throws {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    await store.restore()
    store.watchEnabled = true
    store.watchFactories = false
    defer { store.watchEnabled = false }
    await store.refreshFactories()
    XCTAssertTrue(store.watchFactoryRows.isEmpty)
    func launch(_ revision: String, watch: Bool) async throws -> String {
      try await store.launchTrial(project: ExploreWorkspace.project, revision: revision, goal: "Test", watch: watch,
        key: UUID().uuidString).text("source")
    }
    let phone = try await launch("sample", watch: false)
    XCTAssertEqual(phone, "phone")
    do { _ = try await launch("sample", watch: true); XCTFail("Watch sharing is off") } catch {}
    store.watchFactories = true
    XCTAssertTrue(store.watchFactoryRows.contains { $0["kind"] == "progress" })
    let watch = try await launch("sample", watch: true)
    XCTAssertEqual(watch, "watch")
    do { _ = try await launch("old", watch: true); XCTFail("Outdated revision") } catch {}
    await store.disconnect()
    XCTAssertTrue(store.factories.isEmpty)
    XCTAssertTrue(store.watchFactoryRows.isEmpty)
  }

  @MainActor func testWatchReviewsWithoutOpeningMemory() async throws {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    await store.restore()
    store.watchEnabled = true
    defer { store.watchEnabled = false }
    await store.refreshWatchReviews()
    XCTAssertEqual(store.watchSuperagentRows.first?["id"], "atlas")
    XCTAssertEqual(store.watchQuorumRows.first?["id"], "check")
    await api.setRevoked()
    await store.refreshActivity()
    XCTAssertTrue(store.watchQuorumRows.isEmpty)
    XCTAssertTrue(store.watchSuperagentRows.isEmpty)
  }

  @MainActor func testSuperagentManagementSendsScopedRequestsAndKeepsDraftBinding() async throws {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    await store.restore()
    XCTAssertTrue(store.superagents.contains { $0.id == "atlas" })
    let created = try await store.createSuperagent(
      project: ExploreWorkspace.project, name: "Nova", role: "Reviewer", memoryEnabled: true)
    XCTAssertEqual(created.id, "nova")
    XCTAssertEqual(created.text("project_id"), ExploreWorkspace.project)
    let updated = try await store.updateSuperagent(id: "atlas", fields: [
      "name": .string("Atlas Prime"), "memory_enabled": .bool(false), "status": .string("paused"),
    ])
    XCTAssertEqual(updated.text("name"), "Atlas Prime")
    XCTAssertEqual(updated.text("status"), "paused")
    XCTAssertTrue(store.permissions.contains("approve"))
    let deleted = await store.deleteSuperagent(id: "atlas", clearMemory: true)
    XCTAssertTrue(deleted)
    // A composer draft keeps its Superagent binding across relaunch.
    var draft = LocalDraft(project: ExploreWorkspace.project)
    draft.prompt = "Run the regression checks"
    draft.superagentID = "atlas"
    draft.skipAgentMemory = true
    let restored = try JSONDecoder().decode(LocalDraft.self, from: JSONEncoder().encode(draft))
    XCTAssertEqual(restored.superagentID, "atlas")
    XCTAssertEqual(restored.skipAgentMemory, true)
    // Legacy drafts without the field still decode.
    var legacyJSON = try XCTUnwrap(
      JSONSerialization.jsonObject(with: JSONEncoder().encode(LocalDraft(project: "p"))) as? [String: Any])
    legacyJSON.removeValue(forKey: "superagentID")
    let legacy = try JSONDecoder().decode(
      LocalDraft.self, from: JSONSerialization.data(withJSONObject: legacyJSON))
    XCTAssertNil(legacy.superagentID)
    await store.disconnect()
    XCTAssertTrue(store.superagents.isEmpty)
  }

  @MainActor func testWatchReadsAllPagesAndDraftsBeyondSnapshot() async throws {
    let api = WorkflowTransport()
    let (_, answer) = try await WatchBridge.latestAnswer(api: api, id: "paged")
    XCTAssertEqual(answer, "page two")
    await api.addSessions(16)
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    await store.restore()
    let saved = store.watchEnabled
    defer { store.watchEnabled = saved }
    store.watchEnabled = true
    XCTAssertEqual(store.watchRows.count, 12)
    XCTAssertFalse(store.watchRows.contains { $0["id"] == "fixture-0" })
    let match = try XCTUnwrap(store.watchMatches("fixture-0").first)
    let draft = try store.watchDraft(["action": "draft", "project": ExploreWorkspace.project,
                                      "id": try XCTUnwrap(match["id"]), "text": "hello"])
    XCTAssertEqual(draft.parent, "fixture-0")
  }

  func testIncompleteWatchActionsStayOnPhone() {
    for text in ["", "  ", "edit…", "run...", "[truncated]", String(repeating: "x", count: 401)] {
      XCTAssertFalse(WatchBridge.completeApproval(text))
    }
    XCTAssertTrue(WatchBridge.completeApproval("Read Sources/Example.swift"))
  }

  @MainActor func testWatchSharingIsScopedAndNeverGrantsExecutionByDefault() async throws {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    await store.restore()
    store.watchEnabled = false
    XCTAssertTrue(store.watchRows.isEmpty)
    store.watchEnabled = true
    defer { store.watchEnabled = false }
    let row = try XCTUnwrap(store.watchRows.first)
    XCTAssertEqual(row["send"], "no")
    XCTAssertEqual(row["progress"], "MCP · Attempt 2 · 17 events")
    XCTAssertNil(row["mcp_task_id"])
    XCTAssertNil(row["prompt"])
    XCTAssertNil(row["token"])
    var input = ["action": "draft", "id": row["id"]!, "project": row["project"]!, "text": "  Check tests  "]
    let draft = try store.watchDraft(input)
    XCTAssertEqual(draft.parent, row["id"])
    XCTAssertEqual(draft.prompt, "Check tests")
    XCTAssertEqual(draft.origin, store.address)
    input["project"] = "another"
    XCTAssertThrowsError(try store.watchDraft(input))
    await store.disconnect()
    XCTAssertTrue(store.watchRows.isEmpty)
    XCTAssertTrue(store.watchProjectRows.isEmpty)
  }

  @MainActor func testDisconnectedRequestsCannotRepopulateAnOldSession() async {
    let vault = MemoryVault(credential)
    let api = WorkflowTransport()
    await api.holdProjects()
    let store = CompanionStore(vault: vault, makeTransport: { _, _ in api })
    let pending = Task { await store.restore() }
    await api.waitForProject()
    await store.disconnect()
    await api.releaseProjects()
    await pending.value
    XCTAssertFalse(store.paired)
    XCTAssertTrue(store.projects.isEmpty)
    XCTAssertTrue(store.jobs.isEmpty)
    XCTAssertEqual(store.phase, .unpaired)
  }
  @MainActor func testRevokedQuorumReadClearsCachedGrants() async {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    await store.restore()
    XCTAssertFalse(store.permissions.isEmpty)
    await api.setRevoked()
    _ = await store.loadQuorumReceipts(project: ExploreWorkspace.project)
    XCTAssertEqual(store.phase, .authorizationExpired)
    XCTAssertTrue(store.permissions.isEmpty)
    XCTAssertTrue(store.features.isEmpty)
    XCTAssertTrue(store.suites.isEmpty)
    XCTAssertFalse(store.canMutate)
  }

  @MainActor func testRevocationInvalidatesAnOlderRefresh() async {
    let api = WorkflowTransport()
    await api.holdProjects()
    let store = CompanionStore(vault: MemoryVault(credential), makeTransport: { _, _ in api })
    let pending = Task { await store.restore() }
    await api.waitForProject()
    await api.setRevoked()
    await store.refreshActivity()
    XCTAssertEqual(store.phase, .authorizationExpired)
    await api.releaseProjects()
    await pending.value
    XCTAssertEqual(store.phase, .authorizationExpired)
    XCTAssertFalse(store.canMutate)
    XCTAssertTrue(store.projects.isEmpty)
    XCTAssertTrue(store.jobs.isEmpty)
    XCTAssertTrue(store.permissions.isEmpty)
  }

  @MainActor func testRevokedDeviceDisablesActionsWithoutDiscardingAuthorizationSilently() async {
    let vault = MemoryVault(credential)
    let api = WorkflowTransport()
    await api.setRevoked()
    let store = CompanionStore(vault: vault, makeTransport: { _, _ in api })
    await store.restore()
    XCTAssertEqual(store.phase, .authorizationExpired)
    XCTAssertFalse(store.canMutate)
    let removals = await vault.removals
    XCTAssertEqual(removals, 0)
  }
  @MainActor func testScanStartsOnlyOneRequestButExternalLinksNeedConfirmation() async throws {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(), makeTransport: { _, _ in api })
    let url = try XCTUnwrap(URL(string: "superqode-companion://pair?server=https://home.example-tailnet.ts.net#fixture"))
    store.acceptInvitation(url)
    XCTAssertFalse(store.connecting)
    store.acceptInvitation(URL(string: "https://example.org")!, scanned: true)
    XCTAssertFalse(store.connecting)
    store.acceptInvitation(url, scanned: true)
    XCTAssertTrue(store.connecting)
    store.acceptInvitation(url, scanned: true)
    for _ in 0..<100 where store.connecting { try await Task.sleep(for: .milliseconds(5)) }
    let calls = await api.pairCalls
    XCTAssertEqual(calls, 1)
    XCTAssertFalse(store.paired)
  }

  @MainActor func testPairingDoubleTapCreatesOneRequest() async throws {
    let api = WorkflowTransport()
    let store = CompanionStore(vault: MemoryVault(), makeTransport: { _, _ in api })
    store.address = ExploreWorkspace.address
    store.pairingCode = "fixture-code"
    store.beginPairing()
    store.beginPairing()
    for _ in 0..<100 {
      if !store.connecting { break }
      try await Task.sleep(for: .milliseconds(5))
    }
    let calls = await api.pairCalls
    XCTAssertEqual(calls, 1)
    XCTAssertFalse(store.paired)
  }
  @MainActor func testExploreModeNeverReadsOrDeletesRealCredentials() async {
    let vault = MemoryVault(credential)
    let store = CompanionStore(vault: vault)
    store.enterExploreMode()
    await store.restore()
    XCTAssertTrue(store.isPreview)
    XCTAssertFalse(store.canMutate)
    XCTAssertEqual(store.profiles.first?.text("model"), "qwen3-coder:30b")
    await store.disconnect()
    let reads = await vault.reads
    let removals = await vault.removals
    XCTAssertEqual(reads, 0)
    XCTAssertEqual(removals, 0)
    XCTAssertFalse(store.paired)
  }
  func testExploreTransportCannotExecuteActions() async {
    for method in ["tasks.start", "jobs.approve", "threads.update", "remote.start", "optimizations.start", "review.stage", "queue.run"] {
      do { _ = try await ExploreTransport().rpc(method, [:], key: "fixture"); XCTFail("Explore mode accepted a write") }
      catch { XCTAssertTrue(error.localizedDescription.contains("read-only")) }
    }
  }
  func testDraftSurvivesRelaunchWithOriginalRequestIdentityAndBackupExclusion() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let repository = DraftRepository(directory: directory)
    var draft = LocalDraft(project: "project")
    XCTAssertEqual(draft.profile, "")
    XCTAssertEqual(draft.prompt, "")
    draft.origin = ExploreWorkspace.address
    draft.prompt = "Resume safely"
    draft.attempt = SubmissionAttempt(key: "original-request", params: ["prompt": .string(draft.prompt)])
    try await repository.save(draft)
    let restored = try await DraftRepository(directory: directory).list()
    XCTAssertEqual(restored.first?.attempt?.key, "original-request")
    XCTAssertEqual(restored.first?.attempt?.params["prompt"], .string("Resume safely"))
    let file = directory.appendingPathComponent("drafts.json")
    XCTAssertEqual(try file.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, true)
    try await repository.remove(draft.id)
    let remaining = try await repository.list()
    XCTAssertTrue(remaining.isEmpty)
  }
  func testMalformedDraftStorageIsNotOverwritten() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let file = directory.appendingPathComponent("drafts.json")
    let original = Data("broken-storage".utf8)
    try original.write(to: file)
    var draft = LocalDraft(project: "project"); draft.prompt = "Preserve my earlier text"
    do { try await DraftRepository(directory: directory).save(draft); XCTFail("Corrupt storage was overwritten") }
    catch { XCTAssertEqual(try Data(contentsOf: file), original) }
  }
  func testSavedExperimentPreservesMethodConsentAndBudgetAcrossRelaunch() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let repository = DraftRepository(directory: directory)
    var draft = LocalDraft(project: "project")
    draft.prompt = "Optimize reviewed suite"
    let params: [String: JSONValue] = ["tasks_hash": .string("reviewed-hash"), "live": .bool(true), "max_evals": .number(4), "max_cost": .number(1)]
    draft.attempt = SubmissionAttempt(key: "original-experiment", params: params, method: "optimizations.start")
    try await repository.save(draft)
    let restored = try await DraftRepository(directory: directory).list()
    XCTAssertEqual(restored.first?.attempt?.params, params)
    XCTAssertEqual(restored.first?.attempt?.key, "original-experiment")
    XCTAssertEqual(restored.first?.attempt?.method, "optimizations.start")
    XCTAssertEqual(restored.first?.isExperiment, true)
    let oldAttempt = Data(#"{"key":"old-task","params":{"prompt":"Continue"}}"#.utf8)
    XCTAssertNil(try JSONDecoder().decode(SubmissionAttempt.self, from: oldAttempt).method)
  }
  func testNativeMarkupPreservesCodeListsAndTables() {
    let source = "## Result\n\n```swift\nlet value = 1\n```\n\n- Safe by default\n\n| Check | Result |\n| --- | --- |\n| Queue | Passed |"
    let blocks = responseBlocks(source)
    XCTAssertTrue(blocks.contains(.code("swift", "let value = 1")))
    XCTAssertTrue(blocks.contains(.heading(2, "Result")))
    XCTAssertTrue(blocks.contains(.item("•", "Safe by default")))
    XCTAssertTrue(blocks.contains(.table([["Check", "Result"], ["Queue", "Passed"]])))
  }
  func testHighlightingKeepsUnicodeAndDiffRangesValid() {
    let code = "let name = \"模型 🌍\" // Local only"
    let spans = mobileSourceSpans(code)
    XCTAssertTrue(spans.contains { $0.kind == .string && (code as NSString).substring(with: $0.range).contains("模型") })
    XCTAssertTrue(spans.contains { $0.kind == .comment })
    let diff = mobileSourceSpans("--- old\n+++ new\n-old\n+new\n", language: "diff")
    XCTAssertEqual(diff.map(\.kind), [.header, .header, .deletion, .addition])
  }
}
