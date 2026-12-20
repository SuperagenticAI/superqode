import AppKit
import SwiftUI
import XCTest
@testable import SuperQode

final class FactoryNavigationTests: XCTestCase {
  @MainActor func testWorkspaceDestinationsAtMinimumWindowSize() throws {
    let suite = UUID().uuidString
    let prefs = try XCTUnwrap(UserDefaults(suiteName: suite))
    defer { prefs.removePersistentDomain(forName: suite) }
    let workspace = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: prefs)
    workspace.connected = true
    let bounds = NSRect(x: 0, y: 0, width: 1024, height: 740)
    for name in ["Home", "Superagents", "Quorum", "Repository"] {
      if name == "Repository" {
        workspace.project = ["id": "demo", "name": "Storefront", "path": "/demo/Storefront"]
        let agent: [String: Any] = [
          "id": "atlas", "project_id": "demo", "repo_path": "/demo/Storefront",
          "name": "Storefront", "role": "Checkout engineer", "memory_enabled": true,
          "memory_count": 12, "preferred_harness": "codex", "conversation_ids": ["a", "b", "c"],
        ]
        workspace.superagents = [agent]
        workspace.jobs = [
          ["id": "old", "project": "demo", "conversation_id": "a", "kind": "task", "updated": 1.0],
          ["id": "latest", "project": "demo", "conversation_id": "a", "kind": "task",
           "updated": 3.0, "title": "Fix checkout timeout"],
          ["id": "b", "project": "demo", "kind": "task", "title": "Test refunds on retry"],
          ["id": "c", "project": "demo", "kind": "task", "archived": true],
          ["id": "other", "project": "foreign", "kind": "task", "conversation_id": "a", "updated": 4.0],
          ["id": "plain", "project": "demo", "kind": "task"],
        ]
        XCTAssertEqual(workspace.recentAgentSessions(agent).map { string($0, "id") }, ["latest", "b"])
      }
      workspace.showWelcome = name == "Home"
      if !workspace.showWelcome { workspace.section = name == "Repository" ? "Superagents" : name }
      let host = NSHostingView(rootView: RootView().environmentObject(workspace))
      let window = NSWindow(contentRect: bounds, styleMask: [.borderless], backing: .buffered, defer: false)
      window.contentView = host
      host.frame = bounds
      host.layoutSubtreeIfNeeded()
      XCTAssertEqual(host.frame.size, bounds.size)
      if let directory = ProcessInfo.processInfo.environment["SUPERQODE_NAV_PREVIEW_DIR"] {
        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: bounds))
        host.cacheDisplay(in: bounds, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        try png.write(to: URL(fileURLWithPath: directory).appendingPathComponent(name + ".png"))
      }
    }
  }

  @MainActor func testSidebarSectionsKeepAllToolsDiscoverableWithoutDuplicatingPages() {
    XCTAssertEqual(FactoryNavigation.groups.map(\.id), ["inbox", "build", "run", "observe", "improve", "export", "manage"])
    let destinations = FactoryNavigation.groups.flatMap(\.destinations)
    XCTAssertEqual(Set(destinations), Set(FactoryNavigation.tabs.map(\.id)))
    XCTAssertEqual(Set(destinations).count, destinations.count)
    XCTAssertTrue(FactoryNavigation.buildPages.contains("Configuration"))
    XCTAssertTrue(FactoryNavigation.buildPages.contains("Acceptance"))
    XCTAssertTrue(destinations.contains("ImproveEvidence")); XCTAssertTrue(destinations.contains("Export"))
    XCTAssertEqual(Sections.names.count, Sections.icons.count)
    for destination in ["Superagents", "Quorum"] {
      XCTAssertTrue(WorkspaceNavigationGroup.available(destination, hasProject: false))
      XCTAssertFalse(WorkspaceNavigationGroup.usesCodingWorkspace(destination))
      XCTAssertTrue(Sections.names.contains(destination))
    }
    XCTAssertEqual(WorkspaceNavigationRail.starterSections, ["Workspace", "Superagents", "Quorum", "Harness Hub", "Factory Studio", "SuperTrace", "SuperClaw", "Evaluations", "MCP", "Features"])
    XCTAssertEqual(WorkspaceNavigationRail.families["MCP"], ["MCP", "ACP", "A2A"])
    XCTAssertEqual(WorkspaceNavigationRail.families["Evaluations"], ["Evaluations", "Optimization"])
    XCTAssertTrue(WorkspaceNavigationGroup.all.contains { $0.sections.contains("Tools") })
    XCTAssertTrue(WorkspaceNavigationGroup.all.contains { $0.sections.contains("Super Agent") })
    let evaluate = FactoryNavigation.groups.first { $0.id == "run" }
    XCTAssertEqual(evaluate?.title, "Evaluate")
    XCTAssertEqual(evaluate?.destinations, ["Runs", "Milestones", "Economics", "Suites"])
    let observe = FactoryNavigation.groups.first { $0.id == "observe" }
    XCTAssertEqual(observe?.title, "Observe")
    XCTAssertEqual(observe?.destinations, ["SuperTrace", "TraceFindings", "TraceDestinations"])
    XCTAssertEqual(FactoryNavigation.tabs.first { $0.id == "Runs" }?.title, "Single trial")
    let optimize = FactoryNavigation.groups.first { $0.id == "improve" }
    XCTAssertEqual(optimize?.title, "Optimize")
    XCTAssertTrue(optimize?.destinations.contains("Campaigns") == true)
  }
  @MainActor func testObserveAlwaysOpensTheTraceViewer() {
    let navigation = FactoryNavigation()
    navigation.enter("project")
    navigation.selectGroup("observe")
    XCTAssertEqual(navigation.selection, "SuperTrace")
    navigation.select("TraceDestinations")
    navigation.selectGroup("observe")
    XCTAssertEqual(navigation.selection, "SuperTrace")
    XCTAssertTrue(navigation.mounted.contains("TraceDestinations"))
  }
  @MainActor func testDestinationGridShowsAllProvidersWithoutARun() throws {
    _ = NSApplication.shared
    let bounds = NSRect(x: 0, y: 0, width: 545, height: 96)
    let window = NSWindow(contentRect: bounds, styleMask: [.borderless], backing: .buffered, defer: false)
    var selected: SuperTraceDestination?
    let host = NSHostingView(rootView: SuperTraceDestinationGrid(identifier: "test.destination") { selected = $0 })
    host.frame = bounds
    window.contentView = host
    window.orderFront(nil)
    defer { window.orderOut(nil) }
    RunLoop.main.run(until: Date().addingTimeInterval(0.05))
    host.layoutSubtreeIfNeeded()

    func destinationButtons(_ view: NSView) -> [NSButton] {
      if let button = view as? NSButton, button.identifier?.rawValue.hasPrefix("test.destination.") == true {
        return [button]
      }
      return view.subviews.flatMap(destinationButtons)
    }
    let buttons = destinationButtons(host)
    XCTAssertEqual(buttons.count, 6)
    XCTAssertEqual(Set(buttons.compactMap { $0.accessibilityLabel() }),
      Set(["OpenTelemetry", "LangSmith", "Langfuse", "Arize Phoenix", "Logfire", "MLflow"]))
    let phoenix = try XCTUnwrap(buttons.first { $0.identifier?.rawValue == "test.destination.phoenix" })
    phoenix.performClick(nil)
    RunLoop.main.run(until: Date().addingTimeInterval(0.05))
    XCTAssertEqual(selected, .phoenix)
  }
  @MainActor func testAreaSwitchReturnsToItsLastPageWithinTheSameProject() {
    let navigation = FactoryNavigation(); navigation.enter("first"); navigation.setActive(true)
    navigation.select("Operations"); navigation.selectGroup("build"); navigation.select("Workflow")
    navigation.selectGroup("manage"); XCTAssertEqual(navigation.selection, "Operations")
    navigation.selectGroup("build"); XCTAssertEqual(navigation.selection, "Workflow")
    navigation.enter("second"); navigation.setActive(true); navigation.selectGroup("manage")
    XCTAssertEqual(navigation.selection, "Sources")
    navigation.selectGroup("unknown"); XCTAssertEqual(navigation.selection, "Sources")
  }
  @MainActor func testCompletedActionCannotOverrideALaterTabChoice() {
    let navigation = FactoryNavigation(); navigation.enter("project"); navigation.setActive(true)
    navigation.select("Workflow"); let export = navigation.ticket()
    navigation.select("Operations")
    XCTAssertFalse(navigation.follow(export, to: "Suites"))
    XCTAssertEqual(navigation.selection, "Operations")
    XCTAssertEqual(navigation.mounted, ["Stack", "Workflow", "Operations"])
  }
  @MainActor func testLeavingAndReturningInvalidatesOldActionEvenOnSameTab() {
    let navigation = FactoryNavigation(); navigation.enter("project"); navigation.setActive(true)
    navigation.select("Improve"); let action = navigation.ticket()
    navigation.select("Operations"); navigation.select("Improve")
    XCTAssertFalse(navigation.follow(action, to: "Definition"))
    let next = navigation.ticket()
    navigation.setActive(false); navigation.setActive(true)
    XCTAssertFalse(navigation.follow(next, to: "Definition"))
  }
  @MainActor func testNavigationIsProjectScopedAndSameTabClickDoesNotInvalidate() {
    let navigation = FactoryNavigation(); navigation.enter("first"); navigation.setActive(true)
    navigation.select("Operations"); let action = navigation.ticket()
    navigation.select("Operations")
    XCTAssertTrue(navigation.isCurrent(action))
    navigation.enter("second"); navigation.setActive(true)
    XCTAssertFalse(navigation.follow(action, to: "Runs"))
    navigation.select("Improve")
    navigation.enter("first"); navigation.setActive(true)
    XCTAssertEqual(navigation.selection, "Operations")
    XCTAssertFalse(navigation.isCurrent(action))
  }
  @MainActor func testSuccessfulCurrentActionCanOfferItsNextPage() {
    let navigation = FactoryNavigation(); navigation.enter("project"); navigation.setActive(true)
    let ticket = navigation.ticket()
    XCTAssertTrue(navigation.follow(ticket, to: "Runs"))
    XCTAssertEqual(navigation.selection, "Runs")
    XCTAssertFalse(navigation.follow(ticket, to: "Definition"))
  }

  @MainActor func testDeferredComposerFocusCannotLandInHiddenOrDisabledPane() async {
    _ = NSApplication.shared
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 400, height: 300),
      styleMask: [.titled], backing: .buffered, defer: false)
    defer { window.orderOut(nil) }
    let container = NSView(frame: window.contentView!.bounds)
    let editor = PromptEditor.Editor(frame: container.bounds)
    container.addSubview(editor); window.contentView = container
    window.makeFirstResponder(nil)
    editor.requestKeyboardFocus()
    container.isHidden = true
    await drainMainQueue()
    XCTAssertFalse(window.firstResponder === editor)
    container.isHidden = false
    editor.requestKeyboardFocus()
    editor.interactionEnabled = false; editor.isEditable = false
    await drainMainQueue()
    XCTAssertFalse(window.firstResponder === editor)
  }
  @MainActor func testBlurCancelsPendingComposerFocus() async {
    _ = NSApplication.shared
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 400, height: 300),
      styleMask: [.titled], backing: .buffered, defer: false)
    defer { window.orderOut(nil) }
    let editor = PromptEditor.Editor(frame: window.contentView!.bounds)
    window.contentView?.addSubview(editor); window.makeFirstResponder(nil)
    editor.requestKeyboardFocus(); editor.cancelPendingFocus()
    await drainMainQueue()
    XCTAssertFalse(window.firstResponder === editor)
  }
  @MainActor func testHiddenEditorsRejectNativeKeyboardFocus() {
    let prompt = PromptEditor.Editor(); prompt.interactionEnabled = false
    let source = SourceEditor.Editor(); source.interactionEnabled = false
    XCTAssertFalse(prompt.acceptsFirstResponder); XCTAssertFalse(prompt.becomeFirstResponder())
    XCTAssertFalse(source.acceptsFirstResponder); XCTAssertFalse(source.becomeFirstResponder())
  }
  @MainActor private func drainMainQueue() async {
    await withCheckedContinuation { continuation in DispatchQueue.main.async { continuation.resume() } }
  }
}
