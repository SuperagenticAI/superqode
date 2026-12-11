import AppKit
import SwiftUI
import XCTest
@testable import SuperQode

final class SuperGaugeA2ATests: XCTestCase {
  private let discovery: [String: Any] = ["supported": true, "name": "Test receiver", "binding": "JSONRPC", "operations": ["audit-record", "exchange-record"]]
  private let metadata: [String: Any] = ["recordID": "example", "candidateDigest": "sha256:" + String(repeating: "a", count: 64), "configDigest": "sha256:" + String(repeating: "b", count: 64)]
  private func result(bindings: [String] = []) -> [String: Any] {
    ["endpoint": "https://a2a.superqode.dev", "recordPreserved": true, "result": [
      "operation": "exchange-record", "recordJson": "{\"record_id\":\"example\"}",
      "authorizationGranted": false, "bindingFailures": bindings,
      "checks": ["schema": "pass", "profile": "pass", "manifestDigest": "pass", "signature": "notChecked", "evidenceReplay": "notChecked"]]]
  }
  @MainActor private func pending(_ engine: Engine) async {
    let deadline = Date().addingTimeInterval(3)
    while engine.pendingRequestCount == 0 && Date() < deadline { await Task.yield() }
    XCTAssertGreaterThan(engine.pendingRequestCount, 0)
  }
  @MainActor private func ready(_ library: SuperGaugeA2ALibrary, _ engine: Engine) async {
    let loading = Task { await library.loadExample(engine) }
    await pending(engine)
    engine.receive(["id": 1, "result": ["recordText": "{}", "manifestText": "{}"]])
    await pending(engine)
    engine.receive(["id": 2, "result": metadata])
    await loading.value
    let discovering = Task { await library.discover(engine) }
    await pending(engine); engine.receive(["id": 3, "result": discovery]); await discovering.value
  }

  func testAgentCardReadsExtensionDeclarationsWithoutRequiringThem() throws {
    let data = Data("""
      {"name":"Receiver","description":"Test","version":"1","skills":[],
       "capabilities":{"extensions":[{"uri":"https://superqode.dev/extensions/supergauge/v1","required":false,"params":{"operations":["audit-record"]}}]}}
      """.utf8)
    let card = try JSONDecoder().decode(A2AAgentCard.self, from: data)
    XCTAssertEqual(card.capabilities?.extensions?.first?.uri, "https://superqode.dev/extensions/supergauge/v1")
    XCTAssertNil(A2AAgentCard.fallback.capabilities?.extensions)
  }

  @MainActor func testOperationsRequireDiscoveryAndAnInspectedRecord() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = SuperGaugeA2ALibrary()
    XCTAssertFalse(library.canAudit); XCTAssertFalse(library.canExchange)
    await ready(library, engine)
    XCTAssertTrue(library.isExample); XCTAssertTrue(library.recordValid)
    XCTAssertTrue(library.canAudit); XCTAssertTrue(library.canExchange)
    XCTAssertTrue(library.requiresRemoteConsent)
    library.endpoint = "http://127.0.0.1:8787"
    XCTAssertFalse(library.canAudit); XCTAssertTrue(library.discovery.isEmpty)
    XCTAssertFalse(library.requiresRemoteConsent)
  }

  @MainActor func testLateDiscoveryCannotReenableAnotherEndpoint() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = SuperGaugeA2ALibrary()
    let request = Task { await library.discover(engine) }; await pending(engine)
    library.endpoint = "http://127.0.0.1:8787"
    engine.receive(["id": 1, "result": discovery]); await request.value
    XCTAssertFalse(library.supported); XCTAssertFalse(library.busy)
  }

  @MainActor func testBindingEditInvalidatesAuditAndLateResults() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = SuperGaugeA2ALibrary(); await ready(library, engine)
    let sending = Task { await library.submit("exchange-record", engine: engine, allowRemote: true) }
    await pending(engine)
    library.candidateDigest = "sha256:" + String(repeating: "c", count: 64)
    engine.receive(["id": 4, "result": result()]); await sending.value
    XCTAssertTrue(library.response.isEmpty)
    XCTAssertFalse(library.busy)
  }

  @MainActor func testExchangeKeepsTheRawRecordAndDoesNotGrantReleaseApproval() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = SuperGaugeA2ALibrary(); await ready(library, engine)
    let sending = Task { await library.submit("exchange-record", engine: engine, allowRemote: true) }
    await pending(engine); engine.receive(["id": 4, "result": result()]); await sending.value
    XCTAssertEqual(library.exchangedRecord, "{\"record_id\":\"example\"}")
    XCTAssertEqual(library.result["authorizationGranted"] as? Bool, false)
    XCTAssertTrue(library.resultJSON.contains("notChecked"))
    library.configDigest = ""
    XCTAssertTrue(library.response.isEmpty)
  }

  @MainActor func testEngineErrorIsVisibleAndLeavesNoSuccessfulResult() async {
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = SuperGaugeA2ALibrary(); await ready(library, engine)
    let sending = Task { await library.submit("audit-record", engine: engine, allowRemote: true) }
    await pending(engine); engine.receive(["id": 4, "error": "Peer did not confirm extension activation"]); await sending.value
    XCTAssertTrue(library.error.contains("activation")); XCTAssertTrue(library.result.isEmpty)
    XCTAssertFalse(library.busy)
  }

  @MainActor func testNativePanelRendersResultsAndBindingFailuresAtBothWidths() async throws {
    _ = NSApplication.shared
    let pipe = Pipe(); let engine = Engine(input: pipe.fileHandleForWriting); defer { engine.stop() }
    let library = SuperGaugeA2ALibrary(); await ready(library, engine)
    let sending = Task { await library.submit("exchange-record", engine: engine, allowRemote: true) }
    await pending(engine); engine.receive(["id": 4, "result": result(bindings: ["expectedCandidateDigest mismatch"])]); await sending.value
    XCTAssertEqual(library.findings, ["expectedCandidateDigest mismatch"])
    let folder = URL(fileURLWithPath: ProcessInfo.processInfo.environment["SUPERQODE_UI_SNAPSHOT_DIR"] ?? NSTemporaryDirectory()).appendingPathComponent("supergauge-a2a")
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let workspace = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: folder.appendingPathComponent("recovery")), engine: engine)
    for dark in [false, true] {
      for width in [1000, 600] {
        let bounds = NSRect(x: 0, y: 0, width: width, height: 1800)
        let window = NSWindow(contentRect: bounds, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        let host = NSHostingView(rootView: ScrollView {
          SuperGaugeA2AView(library: library).environmentObject(workspace).padding(20)
        }.environment(\.colorScheme, dark ? .dark : .light))
        host.sizingOptions = []
        host.frame = bounds; window.contentView = host; window.orderFront(nil)
        try await Task.sleep(for: .milliseconds(150)); host.layoutSubtreeIfNeeded()
        let bitmap = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: bitmap)
        let png = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
        try png.write(to: folder.appendingPathComponent("panel-\(width)-\(dark ? "dark" : "light").png"))
        XCTAssertGreaterThan(png.count, 10_000)
        XCTAssertEqual(host.bounds.width, CGFloat(width))
        window.orderOut(nil)
      }
    }
  }
}
