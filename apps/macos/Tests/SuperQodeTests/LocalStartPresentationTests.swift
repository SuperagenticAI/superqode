import SwiftUI
import XCTest
@testable import SuperQode

final class LocalStartPresentationTests: XCTestCase {
  @MainActor func testStartWithLargeLibrary() async throws {
    let env = ProcessInfo.processInfo.environment
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), engine: engine)
    app.project = ["id": "preview", "path": "/sample/Checkout"]
    let draft = InstalledLocalDraft()
    if let file = env["SUPERQODE_LOCAL_INVENTORY"] {
      let data = try Data(contentsOf: URL(fileURLWithPath: file))
      let input = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
      draft.models = try XCTUnwrap(input["models"] as? [[String: Any]])
      draft.engines = try XCTUnwrap(input["engines"] as? [[String: Any]])
      draft.harnesses = try XCTUnwrap(input["harnesses"] as? [[String: Any]])
      draft.catalog = try XCTUnwrap(input["catalog"] as? [String: Any])
    } else {
      draft.engines = [["id": "ollama", "installed": true, "running": true]]
      draft.harnesses = [["id": "core", "name": "Core", "selectable": true]]
      draft.models = (1...24).map { n in
        ["id": "model-\(n)", "model": "Sample \(n)", "engine": "ollama", "advertised": true,
         "guidance": ["harness": "core", "scope": "Start with a few related files.", "context": 8192,
                      "context_source": "estimated limit", "fit": ["rating": "Fits"]]]
      }
    }
    draft.selected = string(try XCTUnwrap(draft.models.first), "id")
    draft.harness = "core"
    draft.apple = ["state": "ready", "available": true]
    let catalog = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
      .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    var marks = [NSImage]()
    for (asset, file) in [("BrandMark", "brand-mark@2x.png"), ("Provider-qwen", "icon.svg")] {
      if NSImage(named: asset) == nil,
        let mark = NSImage(contentsOf: catalog.appendingPathComponent(asset + ".imageset/" + file)) {
        mark.setName(asset)
        marks.append(mark)
      }
    }
    defer { for mark in marks { mark.setName(nil) } }
    app.connected = true
    defer { app.connected = false }
    let host = NSHostingView(rootView: VStack(spacing: 0) {
      LocalAITabs()
      LocalAIStartView(project: "preview", active: false,
      form: draft, openAdvanced: { app.openLocalAIAdvanced($0) })
    }.environmentObject(app).background(Color(nsColor: .windowBackgroundColor)))
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 836, height: 640),
      styleMask: .borderless, backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.appearance = NSAppearance(named: .darkAqua)
    window.contentView = host
    defer { window.close() }
    host.layoutSubtreeIfNeeded()
    try await Task.sleep(for: .milliseconds(220))
    host.layoutSubtreeIfNeeded()
    if let name = env["SUPERQODE_LOCAL_RENDER"] {
      let image = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
      host.cacheDisplay(in: host.bounds, to: image)
      try image.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: name + ".png"))
    }
    func button(_ id: String, _ node: NSView) -> NSButton? {
      if let value = node as? NSButton, value.identifier?.rawValue == id { return value }
      for child in node.subviews {
        if let result = button(id, child) { return result }
      }
      return nil
    }
    for width in [836, 625] {
      window.setContentSize(NSSize(width: width, height: 640))
      host.layoutSubtreeIfNeeded()
      try await Task.sleep(for: .milliseconds(80))
      for id in ["local.checkSample", "local.trending"] {
        let control = try XCTUnwrap(button(id, host), id)
        XCTAssertTrue(control.isEnabled)
        XCTAssertGreaterThan(control.visibleRect.height, 16, "Hidden before scrolling: " + id)
        XCTAssertTrue(host.bounds.contains(control.convert(control.bounds, to: host)), id)
      }
    }
    button("local.trending", host)?.performClick(nil)
    for _ in 0..<30 where app.localAITab != "trending" {
      try await Task.sleep(for: .milliseconds(20))
    }
    XCTAssertEqual(app.localAITab, "trending")
    XCTAssertEqual(engine.pendingRequestCount, 0)
    app.openLocalAIAdvanced("engines")
    try await Task.sleep(for: .milliseconds(100))
    host.layoutSubtreeIfNeeded()
    XCTAssertNil(button("local.checkSample", host))
    XCTAssertNotNil(button("local.runtimes.show", host))
    XCTAssertEqual(app.localAITab, "engines")
    if let name = env["SUPERQODE_LOCAL_RENDER"] {
      window.setContentSize(NSSize(width: 836, height: 720))
      host.layoutSubtreeIfNeeded()
      let image = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
      host.cacheDisplay(in: host.bounds, to: image)
      try image.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: name + "-engines.png"))
    }
  }

  @MainActor func testDiscoveryPicksSetupAndFollowsModelWithoutAProviderCall() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), engine: engine)
    app.project = ["id": "preview", "path": "/sample/Checkout"]
    app.connected = true
    defer { app.connected = false }
    let draft = InstalledLocalDraft()
    let host = NSHostingView(rootView: LocalAIStartView(project: "preview", form: draft)
      .environmentObject(app))
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 710, height: 600),
      styleMask: .borderless, backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = host
    defer { window.close() }
    host.layoutSubtreeIfNeeded()
    var methods = [String]()
    for _ in 0..<80 {
      try await Task.sleep(for: .milliseconds(20))
      if draft.preselected { break }
      if engine.pendingRequestCount == 0 { continue }
      for packet in pipe.fileHandleForReading.availableData.split(separator: 10) {
        let request = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(packet)) as? [String: Any])
        let method = try XCTUnwrap(request["method"] as? String)
        methods.append(method)
        let response: Any
        switch method {
        case "local.models.installed":
          let models: [[String: Any]] = ["core", "silicon"].map { route in
            ["id": route, "engine": "ollama", "model": "fixture-" + route, "advertised": true,
             "guidance": ["harness": route, "fit": ["rating": "Fits"], "context": route == "core" ? 16384 : 4096]]
          }
          response = ["models": models, "engines": [["id": "ollama", "running": true]]]
        case "local.models.harnesses":
          response = [["id": "core", "name": "Core", "selectable": true],
                      ["id": "silicon", "name": "Silicon", "selectable": true]]
        case "local.apple.status": response = ["available": false, "state": "unavailable"]
        case "local.models.quickstart.catalog": response = ["hardware": ["chip": "Sample Mac"]]
        default:
          XCTFail("Unexpected operation during discovery: " + method)
          response = [String: Any]()
        }
        engine.receive(["id": try XCTUnwrap(request["id"]), "result": response])
      }
    }
    XCTAssertEqual(methods.count, 4)
    XCTAssertEqual(draft.selected, "core")
    XCTAssertTrue(draft.automaticHarness)
    XCTAssertEqual(draft.harness, "core")
    draft.selected = "silicon"
    for _ in 0..<30 where draft.harness != "silicon" { try await Task.sleep(for: .milliseconds(20)) }
    XCTAssertEqual(draft.harness, "silicon")
    draft.automaticHarness = false
    draft.selected = "core"
    try await Task.sleep(for: .milliseconds(100))
    XCTAssertEqual(draft.harness, "silicon")
    XCTAssertEqual(engine.pendingRequestCount, 0)
  }

  @MainActor func testTrendingDoesNotRequestOnlineDataOnOpen() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), engine: engine)
    app.connected = true
    defer { app.connected = false }
    app.openLocalAIAdvanced("trending")
    let host = NSHostingView(rootView: ModelsView().environmentObject(app)
      .background(Color(nsColor: .windowBackgroundColor)))
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 836, height: 640),
      styleMask: .borderless, backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.appearance = NSAppearance(named: .darkAqua)
    window.contentView = host
    defer { window.close() }
    host.layoutSubtreeIfNeeded()
    var methods = [String]()
    for _ in 0..<60 {
      try await Task.sleep(for: .milliseconds(20))
      if engine.pendingRequestCount == 0 {
        if methods.count >= 4 { break }
        continue
      }
      for packet in pipe.fileHandleForReading.availableData.split(separator: 10) {
        let request = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(packet)) as? [String: Any])
        let method = try XCTUnwrap(request["method"] as? String)
        methods.append(method)
        if method == "local.models.search" {
          // Only the offline catalogue can load before the user chooses an online search.
          let parameters = try XCTUnwrap(request["params"] as? [String: Any])
          XCTAssertEqual(parameters["source"] as? String, "recommended")
          XCTAssertEqual(parameters["query"] as? String, "")
        }
        let response: Any = method == "local.models.overview" ? [String: Any]() as Any : [[String: Any]]()
        engine.receive(["id": try XCTUnwrap(request["id"]), "result": response])
      }
    }
    XCTAssertEqual(methods, ["local.models.search", "local.models.overview", "local.models.jobs", "local.models.servers"])
    if let name = ProcessInfo.processInfo.environment["SUPERQODE_LOCAL_RENDER"] {
      host.layoutSubtreeIfNeeded()
      let image = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
      host.cacheDisplay(in: host.bounds, to: image)
      try image.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: name + "-trending.png"))
    }
  }
}
