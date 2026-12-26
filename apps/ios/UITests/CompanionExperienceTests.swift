import XCTest

final class CompanionExperienceTests: XCTestCase {
  private func openProjects(_ app: XCUIApplication) {
    let projects = element(app, "sessions.projects")
    XCTAssertTrue(reveal(projects, in: app))
    projects.tap()
  }

  func testFactoryRunAndReadOnlyTrial() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "factories"]
    app.launch()
    let trial = app.buttons["factory.new.sample-workspace"]
    XCTAssertTrue(trial.waitForExistence(timeout: 10))
    trial.tap()
    XCTAssertTrue(app.buttons["trial.start"].waitForExistence(timeout: 5))
    XCTAssertFalse(app.buttons["trial.start"].isEnabled)
    app.buttons["Done"].tap()
    app.buttons["factory.live.sample-factory-run"].tap()
    XCTAssertTrue(app.staticTexts["Stages"].waitForExistence(timeout: 5))
  }

  func testPairingStartsWithScanAndKeepsManualEntryOptional() {
    let app = XCUIApplication()
    app.launch()
    XCTAssertTrue(app.buttons["pair.scan"].waitForExistence(timeout: 10))
    XCTAssertFalse(app.textFields["pair.address"].exists)
    app.buttons["Enter a code instead"].tap()
    XCTAssertTrue(app.textFields["pair.address"].waitForExistence(timeout: 5))
  }

  func testContinueOpensTheSelectedSession() {
    let app = XCUIApplication()
    XCTAssertTrue(openSampleApproval(app))
  }

  func testSessionsShowsAgentAndQuorumDestinationsBeforeSetup() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "sessions"]
    app.launch()
    let tabs = app.segmentedControls.firstMatch
    XCTAssertTrue(tabs.buttons["Superagents"].waitForExistence(timeout: 10))
    tabs.buttons["Superagents"].tap()
    XCTAssertTrue(app.staticTexts["No Superagents yet"].waitForExistence(timeout: 5))
    tabs.buttons["Quorum"].tap()
    XCTAssertTrue(app.staticTexts["Run a review on a paired Mac to see results here."].waitForExistence(timeout: 5))
    tabs.buttons["Sessions"].tap()
    XCTAssertTrue(app.buttons["session.sample-approval"].waitForExistence(timeout: 5))
  }

  func testSessionsHomeOpensComposerWithoutWorkspaceSetup() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "sessions"]
    app.launch()
    XCTAssertTrue(app.navigationBars["Sessions"].waitForExistence(timeout: 10))
    XCTAssertTrue(app.buttons["session.sample-approval"].waitForExistence(timeout: 5))
    app.buttons["sessions.new"].tap()
    XCTAssertTrue(app.textViews["composer.prompt"].waitForExistence(timeout: 5))
    XCTAssertFalse(app.buttons["composer.send"].isEnabled)
  }

  func testFileEditingIsInspectableButCannotSaveSampleData() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "projects"]
    app.launch()
    openProjects(app)
    XCTAssertTrue(app.buttons["workflow.code"].waitForExistence(timeout: 10))
    openSampleWorkspace(app)
    let files = app.buttons["project.files"]
    XCTAssertTrue(files.waitForExistence(timeout: 5))
    files.tap()
    let readme = app.buttons["project.file.README.md"]
    XCTAssertTrue(reveal(readme, in: app))
    readme.tap()
    app.buttons["Edit"].tap()
    XCTAssertTrue(app.textViews["file.editor"].waitForExistence(timeout: 5))
    XCTAssertFalse(app.buttons["Review save"].isEnabled)
  }

  func testHomePromotesDeveloperWorkflowsAndListsOnlyPhoneFeatures() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "projects", "-companionAppearance", "dark"]
    app.launch()
    openProjects(app)
    for action in ["code", "review", "evaluate", "optimize"] {
      let shortcut = element(app, "workflow." + action)
      XCTAssertTrue(reveal(shortcut, in: app))
    }
    app.buttons["features.toolbar"].tap()
    let search = app.searchFields.firstMatch
    XCTAssertTrue(app.navigationBars["On this iPhone"].waitForExistence(timeout: 10))
    XCTAssertTrue(search.waitForExistence(timeout: 10))
    search.tap(); search.typeText("Terminal")
    XCTAssertFalse(app.staticTexts["Terminal"].waitForExistence(timeout: 2))
    search.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 8) + "Task queue")
    app.staticTexts["Task queue"].tap()
    XCTAssertTrue(app.buttons["Open task queue"].waitForExistence(timeout: 5))
  }
  func testEvaluationComparisonShowsReportedZeroAndUnknownCost() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "evaluation", "-companionAppearance", "dark"]
    app.launch()
    let compare = app.buttons["Compare task outcomes"]
    XCTAssertTrue(app.staticTexts["Evaluation evidence"].waitForExistence(timeout: 10))
    for _ in 0..<4 { if compare.isHittable { break }; app.swipeUp() }
    XCTAssertTrue(compare.exists)
    compare.tap()
    let baseline = element(app, "comparison.baseline_cost_usd")
    XCTAssertTrue(reveal(baseline, in: app))
    XCTAssertEqual(shown(baseline), "$0.0000")
    XCTAssertEqual(shown(element(app, "comparison.candidate_cost_usd")), "Unknown")
  }
  func testFailedRunExplainsTheRepairWithoutExpandingActivity() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "failed", "-companionAppearance", "dark"]
    app.launch()
    XCTAssertTrue(app.staticTexts["The agent could not complete this run"].waitForExistence(timeout: 10))
    XCTAssertTrue(app.staticTexts["The local model server is unavailable. Start Ollama on your Mac, then check this connection."].exists)
    XCTAssertEqual(app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "\"error\"")).count, 0)
  }
  func testNewConversationStartsBlankAndCannotSubmitSampleData() {
    let app = XCUIApplication()
    app.launchArguments = ["--design-preview", "projects", "-companionAppearance", "dark"]
    app.launch()
    openProjects(app)
    XCTAssertTrue(app.buttons["workflow.code"].waitForExistence(timeout: 10))
    openSampleWorkspace(app)
    app.buttons["New thread"].tap()
    let harness = app.buttons["composer.harness"]
    XCTAssertTrue(harness.waitForExistence(timeout: 5))
    let prompt = app.textViews["composer.prompt"]
    prompt.tap()
    prompt.typeText("Check reconnect handling")
    XCTAssertFalse(app.buttons["composer.send"].isEnabled)
    if app.buttons["Done"].exists { app.buttons["Done"].tap() }
    let close = element(app, "composer.close")
    XCTAssertTrue(close.waitForExistence(timeout: 5))
    close.tap()
    app.buttons["New thread"].tap()
    XCTAssertTrue(harness.waitForExistence(timeout: 5))
    XCTAssertEqual(app.textViews["composer.prompt"].value as? String ?? "", "")
    XCTAssertFalse(app.buttons["composer.send"].isEnabled)
  }
  func testApprovalDetailsStayCollapsedUntilRequested() {
    let app = XCUIApplication()
    guard openSampleApproval(app) else {
      XCTFail("Could not open the sample session and jump to its approval")
      return
    }
    let details = app.buttons["approval.action-details"]
    let raw = app.staticTexts["approval.action-details.payload"]
    XCTAssertEqual(details.value as? String, "Collapsed")
    XCTAssertFalse(raw.exists)
    details.tap()
    XCTAssertTrue(raw.waitForExistence(timeout: 5), "Expanding the disclosure should reveal the payload")
    XCTAssertEqual(details.value as? String, "Expanded")
    XCTAssertTrue(shown(raw).contains("\"arguments\""))
    let approve = app.buttons["Approve once"]
    XCTAssertTrue(approve.exists)
    XCTAssertFalse(approve.isEnabled)
  }

  private func openSampleApproval(_ app: XCUIApplication) -> Bool {
    // Wait for Sessions before navigating. A preview push during cold launch
    // can leave the test on Activity with no conversation toolbar.
    app.launchArguments = ["--design-preview", "sessions", "-companionAppearance", "dark"]
    app.launch()
    let session = app.buttons["session.sample-approval"]
    guard session.waitForExistence(timeout: 15),
          session.wait(for: \.isHittable, toEqual: true, timeout: 5) else { return false }
    session.tap()

    // The conversation loads its rows lazily. On a compact display the card
    // may not be in the accessibility tree until the toolbar scrolls to it.
    let jump = app.buttons["Jump to approval"]
    guard jump.waitForExistence(timeout: 15) else { return false }
    jump.tap()
    let details = app.buttons["approval.action-details"]
    return details.waitForExistence(timeout: 10)
      && details.wait(for: \.isHittable, toEqual: true, timeout: 5)
  }

  private func openSampleWorkspace(_ app: XCUIApplication) {
    let workspace = app.buttons["workspace.sample-workspace"]
    XCTAssertTrue(workspace.waitForExistence(timeout: 5))
    for _ in 0..<8 {
      if workspace.isHittable { break }
      app.swipeUp()
    }
    XCTAssertTrue(workspace.isHittable)
    workspace.tap()
  }

  private func element(_ app: XCUIApplication, _ identifier: String) -> XCUIElement {
    app.descendants(matching: .any)[identifier]
  }

  @discardableResult
  private func reveal(_ element: XCUIElement, in app: XCUIApplication) -> Bool {
    if element.waitForExistence(timeout: 2) { return true }
    for _ in 0..<6 {
      app.swipeUp()
      if element.exists { return true }
    }
    return element.waitForExistence(timeout: 3)
  }

  private func shown(_ element: XCUIElement) -> String {
    if let value = element.value as? String, !value.isEmpty { return value }
    return element.label
  }
}
