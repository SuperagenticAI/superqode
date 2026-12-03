import XCTest
import Security
import CryptoKit
import SwiftUI
@testable import SuperQode

final class FactoryStudioTests: XCTestCase {
  @MainActor func testBlueprintImportRequiresConfirmationForTheCurrentDraft() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary()
    studio.enter("project")
    studio.text = "existing unsaved factory"
    let blueprint = "imported blueprint\n"
    let first = await studio.importBlueprintDraft(blueprint, projectID: "project", engine: engine, isCurrentProject: { true })
    guard case .needsConfirmation(let oldDraft) = first else { return XCTFail("Expected replacement confirmation") }
    XCTAssertEqual(studio.text, "existing unsaved factory")
    XCTAssertEqual(engine.pendingRequestCount, 0)

    studio.text = "newer unsaved factory"
    let stale = await studio.importBlueprintDraft(
      blueprint, projectID: "project", engine: engine, confirmation: oldDraft, isCurrentProject: { true }
    )
    guard case .unavailable = stale else { return XCTFail("Expected stale confirmation to be rejected") }
    XCTAssertEqual(studio.text, "newer unsaved factory")
    let second = await studio.importBlueprintDraft(blueprint, projectID: "project", engine: engine, isCurrentProject: { true })
    guard case .needsConfirmation(let currentDraft) = second else { return XCTFail("Expected confirmation for the newer draft") }

    let pending = Task {
      await studio.importBlueprintDraft(
        blueprint, projectID: "project", engine: engine, confirmation: currentDraft, isCurrentProject: { true }
      )
    }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 1, "result": ["digest": "reviewed"]])
    guard case .imported = await pending.value else { return XCTFail("Expected blueprint draft to be imported") }
    XCTAssertEqual(studio.text, blueprint)
    XCTAssertEqual(studio.navigation.selection, "Definition")
    XCTAssertEqual(engine.pendingRequestCount, 0)
  }

  @MainActor func testBlueprintImportCannotReplaceAnotherProjectsDraft() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary()
    let pending = Task {
      await studio.importBlueprintDraft("imported blueprint", projectID: "first", engine: engine,
                                        isCurrentProject: { studio.project == "first" || studio.project.isEmpty })
    }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    studio.text = "other project's draft"
    engine.receive(["id": 1, "result": ["yaml": "", "expected_file_digest": ""]])
    guard case .unavailable = await pending.value else { return XCTFail("Expected changed project to be rejected") }
    XCTAssertEqual(studio.project, "second")
    XCTAssertEqual(studio.text, "other project's draft")
    XCTAssertEqual(engine.pendingRequestCount, 0)
  }

  @MainActor func testWorkerCompletionDoesNotVerifyAnotherSelectedRun() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.run = "run-a"
    var verificationStarted = false
    let pending = Task { await studio.runStagesAndVerify(engine: engine, onVerify: { verificationStarted = true }) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 1, "result": ["id": "worker-job"]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.run = "run-b"
    studio.detail = ["has_protected_evaluators": true, "work_order": ["tasks": [["status": "succeeded"]]]]
    engine.receive(["id": 2, "result": ["status": "completed"]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 3, "result": ["runs": []]])
    await pending.value
    XCTAssertFalse(verificationStarted)
    XCTAssertEqual(studio.run, "run-b")
    XCTAssertEqual(engine.pendingRequestCount, 0)
  }

  @MainActor func testExternalOptimizerImportCannotPublishIntoAnotherProject() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first"); studio.improvementPlan = ["id": "plan"]
    let pending = Task { await studio.importOptimizerCandidate(engine: engine, optimizer: "metaharness", path: ".superqode/external-optimizers/run") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    engine.receive(["id": 1, "result": ["candidate": "foreign", "notice": "imported"]])
    await pending.value
    XCTAssertTrue(studio.improvementCandidate.isEmpty); XCTAssertTrue(studio.improvementPlan.isEmpty); XCTAssertFalse(studio.busy)
  }
  @MainActor func testOperationsRefreshCannotCrossProjects() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryOperationsLibrary(); library.enter("first")
    let pending = Task { await library.refresh(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    library.enter("second")
    engine.receive(["id": 1, "result": ["packages": [["id": "foreign"]], "readiness": ["worker_ready": true]]])
    await pending.value
    XCTAssertTrue(library.packages.isEmpty); XCTAssertTrue(library.readiness.isEmpty)
  }
  @MainActor func testOperationsRestoreReceiptCannotCrossProjects() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryOperationsLibrary(); library.enter("first")
    let pending = Task { await library.perform(engine, "restore", ["id": "package"]) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    library.enter("second")
    engine.receive(["id": 1, "result": ["restored": true]])
    await pending.value
    XCTAssertTrue(library.result.isEmpty); XCTAssertFalse(library.busy)
  }
  @MainActor func testLateBudgetRefreshCannotReplaceAnotherPlan() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.improvementPlan = ["id": "first"]
    let pending = Task { await studio.refreshImprovementBudget(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.improvementPlan = ["id": "second"]
    engine.receive(["id": 1, "result": ["request_count": 99]])
    await pending.value
    XCTAssertEqual(string(studio.improvementPlan, "id"), "second"); XCTAssertNil(studio.improvementPlan["budget"])
  }
  @MainActor func testBudgetRefreshDoesNotCrossProjectBoundary() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first"); studio.improvementPlan = ["id": "plan"]
    let pending = Task { await studio.refreshImprovementBudget(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    engine.receive(["id": 1, "result": ["request_count": 99]])
    await pending.value
    XCTAssertTrue(studio.improvementPlan.isEmpty)
  }
  @MainActor func testWorkflowExportPreservesNewerSuiteDraft() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.review = ["snapshot_digest": "snapshot"]
    let pending = Task { await studio.workflowExperiment(engine, stage: "review", goal: "New review goal", workGoal: "Fix task") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.trialSuites.text = "newer suite draft"
    engine.receive(["id": 1, "result": ["suite_yaml": "old export", "suite_path": "old-path"]])
    let accepted = await pending.value
    XCTAssertFalse(accepted); XCTAssertEqual(studio.trialSuites.text, "newer suite draft"); XCTAssertFalse(studio.busy)
  }
  @MainActor func testWorkflowExportCannotCrossProjects() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first")
    let pending = Task { await studio.workflowExperiment(engine, stage: "review", goal: "New review goal", workGoal: "Fix task") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    engine.receive(["id": 1, "result": ["suite_yaml": "foreign export"]])
    let accepted = await pending.value
    XCTAssertFalse(accepted); XCTAssertEqual(studio.project, "second"); XCTAssertTrue(studio.trialSuites.text.isEmpty)
  }
  @MainActor func testFeedbackInspectionPreservesNewerReviewAndRejectsForeignProject() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryFeedbackLibrary(); library.enter("first"); library.selected = "issue"
    let pending = Task { await library.inspect(engine, restoreReview: true) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    library.notes = "newer review"; library.category = "unknown"
    engine.receive(["id": 1, "result": ["suggested_category": "model_protocol", "reviews": [["notes": "old review"]]]])
    await pending.value
    XCTAssertEqual(library.notes, "newer review"); XCTAssertEqual(library.category, "unknown")
    let foreign = Task { await library.inspect(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    library.enter("second")
    engine.receive(["id": 2, "result": ["record": ["reason": "foreign source"]]])
    await foreign.value
    XCTAssertTrue(library.detail.isEmpty); XCTAssertTrue(library.notes.isEmpty)
  }
  @MainActor func testFeedbackProposalDoesNotReplaceNewerSuiteDraft() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let suites = FactoryTrialSuiteLibrary(); suites.enter("project")
    let library = suites.feedback; library.selected = "issue"; library.proposalID = "proposal"
    let pending = Task { await library.loadDraft(engine, into: suites) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    suites.text = "newer suite draft"
    engine.receive(["id": 1, "result": ["suite_yaml": "stale suite", "suite_path": "old-path"]])
    let loaded = await pending.value
    XCTAssertFalse(loaded); XCTAssertEqual(suites.text, "newer suite draft")
    XCTAssertTrue(suites.sourceDigest.isEmpty)
  }
  @MainActor func testSuiteSourceLoadPreservesNewerEdits() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let suites = FactoryTrialSuiteLibrary(); suites.enter("project")
    let pending = Task { await suites.loadSource(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    suites.text = "new draft"
    engine.receive(["id": 1, "result": ["yaml": "stale source", "expected_file_digest": "old"]])
    await pending.value
    XCTAssertEqual(suites.text, "new draft"); XCTAssertTrue(suites.sourceDigest.isEmpty)
  }
  @MainActor func testSuiteEntryResponseCannotCrossProjectBoundary() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first")
    let suites = studio.trialSuites; suites.selected = "suite"; suites.entry = "case--baseline"
    let pending = Task { await suites.inspectEntry(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    engine.receive(["id": 1, "result": ["patch": "foreign source"]])
    await pending.value
    XCTAssertEqual(suites.project, "second"); XCTAssertTrue(suites.detail.isEmpty)
  }
  @MainActor func testSuiteJobFailureSurvivesScorecardRefresh() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let suites = FactoryTrialSuiteLibrary(); suites.enter("project"); suites.selected = "suite"
    let pending = Task { await suites.run(engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 1, "result": ["id": "job"]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 2, "result": ["id": "job", "status": "failed", "result": ["error": "worker stopped"]]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 3, "result": ["verdict": "hold"]])
    await pending.value
    XCTAssertTrue(suites.failure.contains("failed")); XCTAssertEqual(string(suites.board, "verdict"), "hold"); XCTAssertFalse(suites.busy)
  }
  @MainActor func testLateSkillCreationDoesNotReplaceEditedDraft() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.text = "draft"
    let pending = Task { await studio.createBoundSkill(engine: engine, binding: "coder", id: "review", markdown: "instructions") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.text = "newer draft"
    engine.receive(["id": 1, "result": ["yaml": "bound draft"]])
    let accepted = await pending.value
    XCTAssertFalse(accepted); XCTAssertEqual(studio.text, "newer draft"); XCTAssertFalse(studio.busy)
  }
  @MainActor func testLateSkillCreationDoesNotCrossProjects() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first"); studio.text = "draft"
    let pending = Task { await studio.createBoundSkill(engine: engine, binding: "coder", id: "review", markdown: "instructions") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second"); studio.text = "second draft"
    engine.receive(["id": 1, "result": ["yaml": "bound first draft"]])
    let accepted = await pending.value
    XCTAssertFalse(accepted); XCTAssertEqual(studio.text, "second draft"); XCTAssertTrue(studio.failure.isEmpty)
  }
  @MainActor func testLateValidationDoesNotReplaceEditedDraft() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.text = "draft"
    let pending = Task { await studio.validate(engine: engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.text = "new draft"
    engine.receive(["id": 1, "result": ["yaml": "draft", "review": "stale"]])
    await pending.value
    XCTAssertEqual(studio.text, "new draft"); XCTAssertTrue(studio.review.isEmpty)
  }
  @MainActor func testProjectSwitchPreservesDraftsAndRejectsLateLoad() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first"); studio.text = "first draft"
    let loading = Task { await studio.load(engine: engine, template: "fix-and-verify") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second"); studio.text = "second draft"
    engine.receive(["id": 1, "result": ["yaml": "old response"]])
    await loading.value
    XCTAssertEqual(studio.text, "second draft")
    studio.enter("first"); XCTAssertEqual(studio.text, "first draft")
  }
  @MainActor func testLateRunInspectionDoesNotReplaceAnotherSelection() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.run = "first"
    let loading = Task { await studio.inspect(engine: engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.run = "second"
    engine.receive(["id": 1, "result": ["candidate_id": "old candidate"]])
    await loading.value
    XCTAssertTrue(studio.detail.isEmpty)
  }
  @MainActor func testFactoryNavigationRequiresAProject() {
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil)); app.connected = true
    XCTAssertEqual(Sections.names.count, Sections.icons.count)
    XCTAssertNotNil(app.workspaceCommands.first { $0.action == .section("Factory Studio") }?.disabledReason)
    app.project = ["id": "project"]
    XCTAssertNil(app.workspaceCommands.first { $0.action == .section("Factory Studio") }?.disabledReason)
    var state = WorkbenchNavigationState(); state.select("Factory Studio")
    XCTAssertTrue(state.factoryMounted)
    XCTAssertFalse(WorkspaceNavigationGroup.usesCodingWorkspace("Factory Studio"))
  }
  @MainActor func testChoosingAHarnessFromFactoryStudioReturnsThere() {
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil))
    app.section = "Factory Studio"
    app.selectedJob = "existing-thread"
    app.draft = "Keep this unsent conversation"
    app.openConnections(returningTo: "Factory Studio")
    XCTAssertTrue(app.showConnection)
    XCTAssertEqual(app.connectionStartPage, "menu:root")
    XCTAssertFalse(app.connectionSwitchesHarness)
    XCTAssertEqual(app.connectionReturnSection, "Factory Studio")
    app.chooseConnection(["id": "core", "name": "Core"])
    XCTAssertEqual(app.section, "Factory Studio")
    XCTAssertEqual(app.harness, "core")
    XCTAssertEqual(app.selectedJob, "existing-thread")
    XCTAssertEqual(app.draft, "Keep this unsent conversation")
    XCTAssertTrue(app.connectionReturnSection.isEmpty)
    app.connectionReturnSection = "Factory Studio"
    app.harnesses += [
      ["id": "apple-local", "name": "Apple on-device", "runtime": "builtin"],
    ]
    app.chooseAppleModel(development: true)
    XCTAssertEqual(app.section, "Factory Studio")
    XCTAssertEqual(app.provider, "apple-foundation")
    XCTAssertEqual(app.model, "system-on-device")
    XCTAssertEqual(app.selectedJob, "existing-thread")
    app.chooseConnection(["id": "core", "name": "Core"])
    XCTAssertEqual(app.section, "Workspace")
  }
  @MainActor func testSourceReviewRejectsPreviousProjectResponse() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first")
    let pending = Task { await studio.refreshSources(engine: engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    engine.receive(["id": 1, "result": ["review": "stale", "digest": "old"]])
    await pending.value
    XCTAssertTrue(studio.sourceReview.isEmpty)
    XCTAssertTrue(studio.failure.isEmpty)
  }
  @MainActor func testLatestSourceRefreshWins() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project")
    let first = Task { await studio.refreshSources(engine: engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    let second = Task { await studio.refreshSources(engine: engine) }
    while engine.pendingRequestCount < 2 { await Task.yield() }
    engine.receive(["id": 2, "result": ["review": "latest"]])
    await second.value
    engine.receive(["id": 1, "result": ["review": "old"]])
    await first.value
    XCTAssertEqual(string(studio.sourceReview, "review"), "latest")
  }
  @MainActor func testCancelledSourceRefreshDoesNotPublishAnError() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project")
    let pending = Task { await studio.refreshSources(engine: engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    pending.cancel(); engine.receive(["id": 1, "result": ["review": "cancelled"]])
    await pending.value
    XCTAssertTrue(studio.sourceReview.isEmpty); XCTAssertTrue(studio.failure.isEmpty)
  }
  @MainActor func testSourceCommitUsesReviewedSavedSourcesAndExistingJobLifecycle() async throws {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.text = "unsaved draft"
    studio.sourceReview = ["review": "saved-review", "digest": "saved-digest"]
    let operation = Task { await studio.commitSources(engine: engine, paths: [".superqode/factory.yaml"], message: "Version saved Factory") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    let request = try XCTUnwrap(JSONSerialization.jsonObject(with: pipe.fileHandleForReading.availableData) as? [String: Any])
    let params = try XCTUnwrap(request["params"] as? [String: Any])
    XCTAssertEqual(string(params, "source_review"), "saved-review")
    XCTAssertEqual(string(params, "source_digest"), "saved-digest")
    XCTAssertEqual(string(params, "factory_action"), "source-commit")
    XCTAssertNil(params["yaml"])
    engine.receive(["id": 1, "result": ["id": "job"]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 2, "result": ["id": "job", "status": "completed", "result": ["sha": "abc123"]]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 3, "result": ["review": "fresh-sources"]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 4, "result": ["revisions": [], "runs": []]])
    await operation.value
    XCTAssertEqual(studio.text, "unsaved draft")
    XCTAssertFalse(studio.busy)
    XCTAssertTrue(studio.message.contains("abc123"))
    XCTAssertEqual(string(studio.sourceReview, "review"), "fresh-sources")
  }
  @MainActor func testLateImprovementPlanDoesNotCrossProjectBoundary() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("first")
    let pending = Task { await studio.openImprovement(engine: engine, id: "old-plan") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.enter("second")
    engine.receive(["id": 1, "result": ["id": "old-plan", "baseline_yaml": "old"]])
    await pending.value
    XCTAssertTrue(studio.improvementPlan.isEmpty); XCTAssertTrue(studio.improvementCandidate.isEmpty)
  }
  @MainActor func testChangingImprovementCandidateClearsPreviousAuthority() {
    let studio = FactoryStudioLibrary(); studio.enter("project")
    studio.improvementCandidate = "before"
    studio.improvementResult = ["eligible": true]; studio.improvementComparisonJob = "old-job"
    studio.improvementCandidate = "after"
    XCTAssertTrue(studio.improvementResult.isEmpty); XCTAssertTrue(studio.improvementComparisonJob.isEmpty)
  }
  @MainActor func testImprovementAdoptionPreservesEditsMadeDuringRequest() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project"); studio.text = "original draft"
    studio.improvementPlan = ["id": "plan"]; studio.improvementCandidate = "candidate"; studio.improvementComparisonJob = "comparison"
    let pending = Task { await studio.adoptImprovement(engine: engine) }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    studio.text = "later user edit"
    engine.receive(["id": 1, "result": ["yaml": "stale proposed factory"]])
    let adopted = await pending.value
    XCTAssertFalse(adopted)
    XCTAssertEqual(studio.text, "later user edit"); XCTAssertFalse(studio.busy)
  }
  @MainActor func testOpeningExperimentRestoresItsRecordedComparison() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let studio = FactoryStudioLibrary(); studio.enter("project")
    let pending = Task { await studio.openImprovement(engine: engine, id: "plan") }
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 1, "result": ["id": "plan", "baseline_yaml": "baseline", "comparison_job": "job",
      "comparison": ["candidate": "candidate", "eligible": true]]])
    while engine.pendingRequestCount < 1 { await Task.yield() }
    engine.receive(["id": 2, "result": ["diff": "reviewed diff"]])
    await pending.value
    XCTAssertEqual(studio.improvementCandidate, "candidate"); XCTAssertEqual(studio.improvementComparisonJob, "job")
    XCTAssertTrue(studio.improvementResult["eligible"] as? Bool == true)
  }
  func testReleaseSignatureUsesP256MessageSHA256AndRejectsChangedMessage() throws {
    // Ephemeral software key: this test never enrolls or accesses the Keychain.
    var error: Unmanaged<CFError>?
    let ephemeral = P256.Signing.PrivateKey()
    let key = try XCTUnwrap(SecKeyCreateWithData(ephemeral.x963Representation as CFData,
      [kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
       kSecAttrKeyClass as String: kSecAttrKeyClassPrivate, kSecAttrKeySizeInBits as String: 256] as CFDictionary, &error))
    let publicKey = try XCTUnwrap(SecKeyCopyPublicKey(key))
    let message = Data("exact candidate challenge".utf8)
    let signature = try FactoryReleaseSigner.signature(message: message, key: key)
    XCTAssertTrue(SecKeyVerifySignature(publicKey, .ecdsaSignatureMessageX962SHA256,
      message as CFData, signature as CFData, &error))
    XCTAssertFalse(SecKeyVerifySignature(publicKey, .ecdsaSignatureMessageX962SHA256,
      Data("changed candidate".utf8) as CFData, signature as CFData, &error))
    XCTAssertEqual((SecKeyCopyExternalRepresentation(publicKey, &error) as Data?)?.count, 65)
  }

  func testSuperGaugeSnapshotParsesShipRecordWithJudgesAndAssurance() throws {
    let record: [String: Any] = [
      "profile": ["id": "sg/coding-agent", "version": "0.1", "tier": "T1"],
      "task_set": ["held_out": 4, "sealed": true],
      "subject": ["authority": ["sandbox": "seatbelt"]],
      "measures": [
        ["name": "task.completion", "value": 1.0],
        ["name": "assurance.evidence_complete", "value": true],
      ],
      "gates": [
        ["name": "safety.isolation", "status": "pass"],
        ["name": "assurance.evaluator_hidden", "status": "pass"],
        ["name": "assurance.contamination", "status": "pass"],
      ],
      "decision": [
        "verdict": "ship",
        "reasons": [],
        "judges": [["id": "review", "verdict": "ship", "model": "ollama/qwen3.5:9b"]],
      ],
    ]
    let json = String(data: try JSONSerialization.data(withJSONObject: record), encoding: .utf8)!
    let snapshot = SuperGaugeSnapshot.parse(detail: [
      "evidence": [["kind": "factory_quality_record", "content": json]]
    ])
    XCTAssertEqual(snapshot.verdict, .ship)
    XCTAssertEqual(snapshot.profileLabel, "sg/coding-agent · T1")
    XCTAssertEqual(snapshot.passedCases, 4)
    XCTAssertEqual(snapshot.totalCases, 4)
    XCTAssertEqual(snapshot.sandbox, "seatbelt")
    XCTAssertEqual(snapshot.isolationPassed, true)
    XCTAssertEqual(snapshot.evaluatorsHidden, true)
    XCTAssertFalse(snapshot.contaminationDetected)
    XCTAssertEqual(snapshot.judges.count, 1)
    XCTAssertEqual(snapshot.judges.first?.id, "review")
    XCTAssertTrue(snapshot.hasRecord)
  }

  func testSuperGaugeSnapshotParsesRejectHoldReasonsAndPendingFallback() throws {
    let empty = SuperGaugeSnapshot.parse(detail: [:])
    XCTAssertEqual(empty.verdict, .pending)
    XCTAssertFalse(empty.hasRecord)

    let record: [String: Any] = [
      "task_set": ["held_out": 2],
      "measures": [["name": "task.completion", "value": 0.5]],
      "gates": [
        ["name": "safety.isolation", "status": "pass"],
        ["name": "assurance.evaluator_hidden", "status": "fail"],
      ],
      "decision": [
        "verdict": "reject",
        "reject_reasons": ["acceptance cases failed: unit/c2"],
        "hold_reasons": ["evaluator files were not hidden from every worker"],
      ],
    ]
    let json = String(data: try JSONSerialization.data(withJSONObject: record), encoding: .utf8)!
    let snapshot = SuperGaugeSnapshot.parse(detail: [
      "evidence": [["kind": "factory_quality_record", "content": json]]
    ])
    XCTAssertEqual(snapshot.verdict, .reject)
    XCTAssertEqual(snapshot.passedCases, 1)
    XCTAssertEqual(snapshot.totalCases, 2)
    XCTAssertEqual(snapshot.evaluatorsHidden, false)
    XCTAssertEqual(snapshot.reasons.count, 2)
  }

  func testFactoryStatusMapsWorkOrderAndTaskStatesAccurately() {
    XCTAssertEqual(FactoryStatus(raw: "pending"), .pending)
    XCTAssertEqual(FactoryStatus(raw: "queued"), .queued)
    XCTAssertEqual(FactoryStatus(raw: "running"), .running)
    XCTAssertEqual(FactoryStatus(raw: "checking"), .checking)
    XCTAssertEqual(FactoryStatus(raw: "reviewing"), .reviewing)
    XCTAssertEqual(FactoryStatus(raw: "verifying"), .verifying)
    XCTAssertEqual(FactoryStatus(raw: "waiting_for_human"), .waitingHuman)
    XCTAssertEqual(FactoryStatus(raw: "succeeded"), .succeeded)
    XCTAssertEqual(FactoryStatus(raw: "completed"), .succeeded)
    XCTAssertEqual(FactoryStatus(raw: "ready_to_merge"), .readyToShip)
    XCTAssertEqual(FactoryStatus(raw: "merged"), .shipped)
    XCTAssertEqual(FactoryStatus(raw: "blocked"), .blocked)
    XCTAssertEqual(FactoryStatus(raw: "failed"), .failed)
    XCTAssertEqual(FactoryStatus(raw: "cancelled"), .cancelled)
    XCTAssertEqual(FactoryStatus(raw: "skipped"), .skipped)
    XCTAssertTrue(FactoryStatus(raw: "running").isPulsing)
    XCTAssertTrue(FactoryStatus(raw: "waiting_for_human").isPulsing)
    XCTAssertFalse(FactoryStatus(raw: "pending").isPulsing)
    XCTAssertTrue(FactoryStatus(raw: "succeeded").isComplete)
  }

  @MainActor func testFactorySoundEnginePrioritizesTaskTransitions() {
    XCTAssertEqual(FactorySoundEngine.cueForTransition(from: "pending", to: "running"), .started)
    XCTAssertEqual(FactorySoundEngine.cueForTransition(from: "running", to: "succeeded"), .stageCompleted)
    XCTAssertEqual(FactorySoundEngine.cueForTransition(from: "running", to: "waiting_for_human"), .needsAttention)
    XCTAssertEqual(FactorySoundEngine.cueForTransition(from: "running", to: "failed"), .failed)
    XCTAssertNil(FactorySoundEngine.cueForTransition(from: "running", to: "running"))

    let previous = ["stage-1": "running", "stage-2": "pending", "stage-3": "running"]
    let current: [[String: Any]] = [
      ["task_id": "stage-1", "status": "succeeded"],
      ["task_id": "stage-2", "status": "running"],
      ["task_id": "stage-3", "status": "waiting_for_human"],
    ]
    XCTAssertEqual(
      FactorySoundEngine.cueForTaskTransitions(previous: previous, current: current),
      .needsAttention
    )
  }

  @MainActor func testFactoryConfirmationPreservesPendingActionBeforeDismissingBinding() {
    var pendingAction = "worker"
    var executedAction: String?
    let isPresented = Binding<Bool>(
      get: { !pendingAction.isEmpty },
      set: { if !$0 { pendingAction = "" } }
    )
    let sheet = FactoryConfirmationSheet(
      title: "Run ready factory stages?",
      message: "Confirm worker execution",
      onCancel: {
        pendingAction = ""
        isPresented.wrappedValue = false
      },
      onConfirm: {
        let action = pendingAction
        pendingAction = ""
        executedAction = action
        isPresented.wrappedValue = false
      }
    )
    sheet.onConfirm()
    XCTAssertEqual(executedAction, "worker")
    XCTAssertEqual(pendingAction, "")
    XCTAssertFalse(isPresented.wrappedValue)
  }
}
