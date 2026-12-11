import AppKit
import SwiftUI
import XCTest
@testable import SuperQode

final class FactoryOFSTests: XCTestCase {
  @MainActor private func pending(_ engine: Engine) async {
    let deadline = Date().addingTimeInterval(3)
    while engine.pendingRequestCount == 0 && Date() < deadline { try? await Task.sleep(for: .milliseconds(1)) }
    XCTAssertGreaterThan(engine.pendingRequestCount, 0)
  }
  private func result(_ status: String) -> [String: Any] {
    var run: [String: Any] = ["id": "run", "status": status, "effects_used": status == "ready" ? 0 : 1]
    if status == "waiting_human" { run["waiting_gate"] = ["token": "reviewed-gate", "prompt": "Create the candidate?", "outputs": "approved or revise"] }
    return ["id": "demo", "mode": "deterministic_demo", "operation_busy": false,
      "validation": ["valid": true], "plan": ["digest": "pinned", "execution_supported": true], "source_unchanged": true,
      "run": run, "yaml": "schemaVersion: \"0.1\"\nname: native-ofs-demo\nworkers: foreman\n",
      "pipeline": [
        ["id": "scope", "title": "Define scope", "worker": "foreman", "status": status == "waiting_human" ? "waiting_human" : "pending", "visits": 1],
        ["id": "implement", "title": "Create candidate", "worker": "implementer", "status": "pending", "visits": 0],
        ["id": "handoff", "title": "Review result", "worker": "foreman", "status": "pending", "visits": 0]]]
  }
  @MainActor func testCreateDoesNotEnableGateAnswersBeforeTheRunPauses() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryOFSLibrary(); library.enter("project")
    XCTAssertFalse(library.canRun); XCTAssertFalse(library.canAnswer)
    let creating = Task { await library.create(engine) }
    await pending(engine)
    engine.receive(["id": 1, "result": result("ready")]); await creating.value
    XCTAssertTrue(library.canRun); XCTAssertFalse(library.canAnswer)
    await library.answer(engine, response: "approved")
    XCTAssertEqual(engine.pendingRequestCount, 0)
  }
  @MainActor func testProjectSwitchRejectsLateDemoPayload() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryOFSLibrary(); library.enter("first")
    let creating = Task { await library.create(engine) }
    await pending(engine); library.enter("second")
    engine.receive(["id": 1, "result": result("ready")]); await creating.value
    XCTAssertTrue(library.identity.isEmpty); XCTAssertTrue(library.payload.isEmpty); XCTAssertFalse(library.busy)
  }
  @MainActor func testNativeRunPollsUntilAnActualGateIsReported() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryOFSLibrary(); library.enter("project")
    let creating = Task { await library.create(engine) }
    await pending(engine); engine.receive(["id": 1, "result": result("ready")]); await creating.value
    let advancing = Task { await library.advance(engine) }
    await pending(engine)
    var running = result("ready"); running["operation_busy"] = true
    engine.receive(["id": 2, "result": running])
    await pending(engine); engine.receive(["id": 3, "result": result("waiting_human")]); await advancing.value
    XCTAssertTrue(library.canAnswer); XCTAssertFalse(library.canRun)
    XCTAssertEqual(string(library.gate, "token"), "reviewed-gate")
    XCTAssertFalse(library.busy)
  }
  @MainActor func testOFSPageIsDiscoverableAndSeparateFromNativeDefinitionControls() {
    let navigation = FactoryNavigation(); navigation.enter("project"); navigation.select("OFS")
    XCTAssertEqual(navigation.pageTitle, "Open Factory Spec")
    XCTAssertEqual(navigation.group.id, "build")
    XCTAssertFalse(FactoryNavigation.buildPages.contains("OFS"))
  }
  @MainActor func testNativeOFSPanelRendersAtWideAndNarrowWidths() async throws {
    _ = NSApplication.shared
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = FactoryOFSLibrary(); library.enter("project")
    let creating = Task { await library.create(engine) }
    await pending(engine); engine.receive(["id": 1, "result": result("waiting_human")]); await creating.value
    let folder = FileManager.default.temporaryDirectory.appendingPathComponent("superqode-ofs-ui")
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let name = "ofs-ui-tests-" + UUID().uuidString
    let preferences = try XCTUnwrap(UserDefaults(suiteName: name))
    defer { preferences.removePersistentDomain(forName: name) }
    let workspace = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: folder.appendingPathComponent("recovery")), preferences: preferences, engine: engine)
    for width in [980, 600] {
      let rect = NSRect(x: 0, y: 0, width: CGFloat(width), height: 1000)
      let window = NSWindow(contentRect: rect, styleMask: [.borderless], backing: .buffered, defer: false)
      let host = NSHostingView(rootView: FactoryOFSView(library: library, active: false).environmentObject(workspace).padding(20))
      host.frame = rect; window.contentView = host; window.orderFront(nil)
      try await Task.sleep(for: .milliseconds(100)); host.layoutSubtreeIfNeeded()
      let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
      host.cacheDisplay(in: host.bounds, to: bitmap)
      let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
      try png.write(to: folder.appendingPathComponent("ofs-panel-\(width).png"))
      XCTAssertGreaterThan(png.count, 10_000)
      window.orderOut(nil)
    }
  }
}
