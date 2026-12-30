import CryptoKit
import SwiftUI
import XCTest
@testable import SuperQode

final class QuorumBridgeTests: XCTestCase {
  func testDevicePermissionChangePreservesReadAndUnrelatedGrants() {
    let original = ["read", "cancel", "steer", "evaluate", "tasks"]
    let next = CompanionDevicePermissions.updating(original, permission: "review", enabled: true)
    XCTAssertEqual(next, (original + ["review"]).sorted())
    XCTAssertEqual(CompanionDevicePermissions.updating(next, permission: "review", enabled: false), original.sorted())
    XCTAssertEqual(CompanionDevicePermissions.updating(["tasks"], permission: "tasks", enabled: false), ["read"])
  }

  func testPairedDeviceCanBecomeReadOnlyAndRestoreEachPermission() {
    let controls = CompanionDevicePermissions.controls.map(\.0)
    let defaults = ["read", "tasks", "approve", "cancel", "steer", "evaluate"]
    XCTAssertEqual(Set(controls), [
      "tasks", "cancel", "steer", "evaluate", "approve", "review", "superagents", "edit", "queue", "restore", "optimize"
    ])
    var grants = defaults
    for key in controls {
      grants = CompanionDevicePermissions.updating(grants, permission: key, enabled: false)
    }
    XCTAssertEqual(grants, ["read"])
    for key in defaults.dropFirst() {
      grants = CompanionDevicePermissions.updating(grants, permission: key, enabled: true)
      if key == "tasks" { XCTAssertEqual(grants, ["read", "tasks"]) }
    }
    XCTAssertEqual(grants, defaults.sorted())
    for key in controls {
      grants = CompanionDevicePermissions.updating(grants, permission: key, enabled: true)
    }
    XCTAssertEqual(grants, (controls + ["read"]).sorted())
    for key in controls {
      grants = CompanionDevicePermissions.updating(grants, permission: key, enabled: false)
    }
    XCTAssertEqual(grants, ["read"])
  }

  func testFactoryExportPreservesSavedYAMLAndRejectsProjectDestination() throws {
    let fm = FileManager.default
    let directory = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try fm.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? fm.removeItem(at: directory) }
    let original = directory.appendingPathComponent("factory.yaml")
    let destination = directory.appendingPathComponent("export.yaml")
    let yaml = "# Custom stage\r\nname: Test\r\n"
    let digest = SHA256.hash(data: Data("# Custom stage\nname: Test\n".utf8)).map { String(format: "%02x", $0) }.joined()
    let info: [String: Any] = ["path": original.path, "valid": true, "digest": digest]
    try Data(yaml.utf8).write(to: original)
    let source = try FactoryYAMLExport.savedDefinition(info)
    try FactoryYAMLExport.write(source, to: destination, projectFile: original.path)
    XCTAssertEqual(try Data(contentsOf: destination), Data(yaml.utf8))
    XCTAssertThrowsError(try FactoryYAMLExport.write("changed", to: original, projectFile: original.path))
    let alias = directory.appendingPathComponent("alias.yaml")
    try fm.createSymbolicLink(at: alias, withDestinationURL: original)
    XCTAssertThrowsError(try FactoryYAMLExport.write("changed", to: alias, projectFile: original.path))
    XCTAssertEqual(try Data(contentsOf: original), Data(yaml.utf8))
    try Data("changed".utf8).write(to: original)
    XCTAssertThrowsError(try FactoryYAMLExport.savedDefinition(info))
  }

  @MainActor func testThreadTargetIsExplicitAndResetsWithNewThread() throws {
    var target = QuorumTarget()
    target.machine = "dev"
    target.machines = [try XCTUnwrap(QuorumMachine(["id": "dev", "name": "Test VM", "network": "offline", "power": "running"]))]
    target.guest = true
    XCTAssertNil(ThreadGuest(target: target, agent: "codex"))
    target.connected = true
    XCTAssertNil(ThreadGuest(target: target, agent: "local-write-model"))
    let guest = try XCTUnwrap(ThreadGuest(target: target, agent: "codex"))
    let restored = ThreadGuest(request: ["execution_target": "superagentos", "harness": "superagentos:codex",
                                         "superagentos": guest.settings])
    XCTAssertEqual(guest, restored)
    let engine = Engine(input: Pipe().fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    app.project = ["id": UUID().uuidString, "path": "/sample/Checkout"]
    app.resetThreadConnection()
    app.chooseThreadGuest(guest)
    XCTAssertEqual(app.threadGuest, guest)
    XCTAssertEqual(app.interactionMode, "code")
    app.resetThreadConnection()
    XCTAssertNil(app.threadGuest)
  }

  @MainActor func testNewThreadWaitsForMachineDiscovery() async throws {
    try await exerciseConnectionHome(guide: false)
  }

  @MainActor func testPendingVMWarningReflectsAppliedReceiptOnReopen() {
    let engine = Engine(input: Pipe().fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    XCTAssertFalse(app.pendingGuestEdits)
    app.detail = ["result": ["superagentos": ["persistent": true, "has_changes": true]]]
    XCTAssertTrue(app.pendingGuestEdits)
    app.markGuestPatchApplied()
    XCTAssertFalse(app.pendingGuestEdits)
    let applied = app.detail
    app.detail = [:]
    app.detail = applied
    XCTAssertEqual(app.threadGuestReceipt["applied"] as? Bool, true)
    XCTAssertFalse(app.pendingGuestEdits)
  }

  @MainActor func testFactorySheetAutoPreviewsBeforeExplicitSaveAndStudioNavigation() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    app.section = "Quorum"
    app.project = ["id": UUID().uuidString, "path": "/sample/Checkout"]
    var saved = false
    let sheet = QuorumFactorySaveSheet(parameters: ["project": app.projectID, "max_rounds": 2],
                                       source: nil) { saved = true }
    let view = NSHostingView(rootView: sheet.environmentObject(app))
    let window = NSWindow(contentRect: NSRect(x: -5000, y: -5000, width: 690, height: 680),
                          styleMask: .borderless, backing: .buffered, defer: false)
    window.contentView = view
    window.isReleasedWhenClosed = false
    defer { window.close() }
    window.orderFront(nil)
    func control(_ id: String, _ parent: NSView) -> NSButton? {
      if parent.identifier?.rawValue == id { return parent as? NSButton }
      for child in parent.subviews {
        if let button = control(id, child) { return button }
      }
      return nil
    }
    func reply(_ method: String, _ result: [String: Any]) async throws -> [String: Any] {
      for _ in 0..<60 where engine.pendingRequestCount == 0 {
        try await Task.sleep(for: .milliseconds(20))
      }
      let count = engine.pendingRequestCount
      XCTAssertEqual(count, 1)
      guard count == 1 else { return [:] }
      let req = try XCTUnwrap(JSONSerialization.jsonObject(with: pipe.fileHandleForReading.availableData) as? [String: Any])
      XCTAssertEqual(req["method"] as? String, method)
      engine.receive(["id": try XCTUnwrap(req["id"]), "result": result])
      try await Task.sleep(for: .milliseconds(100))
      return try XCTUnwrap(req["params"] as? [String: Any])
    }
    let preview = try await reply("quorum.factory.preview", ["yaml": "name: test", "preview_digest": "checked"])
    XCTAssertEqual(preview["confirmed"] as? Bool, false)
    XCTAssertFalse(saved)
    let button = try XCTUnwrap(control("quorum.factory.save", view))
    XCTAssertTrue(button.isEnabled)
    button.performClick(nil)
    let save = try await reply("quorum.factory.save", ["saved": true])
    XCTAssertEqual(save["confirmed"] as? Bool, true)
    XCTAssertEqual(save["preview_digest"] as? String, "checked")
    XCTAssertTrue(saved)
    XCTAssertEqual(app.section, "Quorum")
    try XCTUnwrap(control("quorum.factory.openStudio", view)).performClick(nil)
    let opened = try await reply("factory.open", ["yaml": "name: test", "expected_file_digest": "saved"])
    XCTAssertEqual(opened["project"] as? String, app.projectID)
    XCTAssertEqual(app.section, "Factory Studio")
    XCTAssertEqual(app.factoryStudio.navigation.selection, "Definition")
    XCTAssertEqual(app.factoryStudio.text, "name: test")
    XCTAssertEqual(app.factoryStudio.expectedFileDigest, "saved")
  }

  @MainActor func testGettingStartedKeepsWrappedOptionsAboveRunningServices() async throws {
    try await exerciseConnectionHome(guide: true)
  }

  @MainActor private func exerciseConnectionHome(guide: Bool) async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    app.project = ["id": UUID().uuidString, "path": "/sample/Checkout"]
    app.resetThreadConnection()
    app.connected = true
    defer { app.connected = false }
    let catalog = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
      .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    let agents = ["antigravity", "codex", "grok"]
    var marks = [NSImage]()
    if NSImage(named: "BrandMark") == nil {
      let logo = try XCTUnwrap(NSImage(contentsOf: catalog.appendingPathComponent("BrandMark.imageset/brand-mark.png")))
      logo.setName("BrandMark")
      marks.append(logo)
    }
    for id in agents {
      let asset = try XCTUnwrap(BundledAgentIcons.assets[id])
      if NSImage(named: asset) == nil {
        let folder = catalog.appendingPathComponent(asset + ".imageset")
        let mark = try XCTUnwrap(NSImage(contentsOf: folder.appendingPathComponent("icon.svg"))
          ?? NSImage(contentsOf: folder.appendingPathComponent("icon.png")))
        mark.setName(asset)
        marks.append(mark)
      }
    }
    defer { for mark in marks { mark.setName(nil) } }
    app.starterTourRequested = guide
    let screen = guide ? AnyView(GettingStartedView(draftStore: app.draftStore).background(Color.qPanel))
                       : AnyView(ConnectionView())
    let view = NSHostingView(rootView: screen.environmentObject(app))
    let window = NSWindow(contentRect: NSRect(x: -5000, y: -5000, width: 860, height: guide ? 960 : 740),
                          styleMask: .borderless, backing: .buffered, defer: false)
    window.contentView = view
    window.isReleasedWhenClosed = false
    defer { window.close() }
    window.orderFront(nil)
    func buttons(_ item: NSView) -> Set<String> {
      var ids = Set(item.subviews.flatMap { buttons($0) })
      if let id = item.identifier?.rawValue, !id.isEmpty { ids.insert(id) }
      return ids
    }
    func capture(_ name: String) throws {
      if let folder = ProcessInfo.processInfo.environment["QUORUM_BRIDGE_SNAPSHOTS"] {
        view.layoutSubtreeIfNeeded()
        let rep = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
        view.cacheDisplay(in: view.bounds, to: rep)
        try rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
      }
    }
    var methods: [String] = []
    for _ in 0..<60 {
      try await Task.sleep(for: .milliseconds(25))
      if methods.count == 2 { break }
      if engine.pendingRequestCount == 0 { continue }
      for line in pipe.fileHandleForReading.availableData.split(separator: 10) {
        let req = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(line)) as? [String: Any])
        let method = try XCTUnwrap(req["method"] as? String)
        methods.append(method)
        XCTAssertFalse(buttons(view).contains("connect.subscriptions"))
        let reply: [String: Any]
        if method == "connect.menu" {
          let cliRows: [[String: Any]] = (agents + ["muse", "adapter"]).map { id in
            ["id": id, "name": id.capitalized + " CLI", "setup_ready": true, "connector": "runtime",
             "transport": id == "adapter" ? "ACP" : "CLI", "route": ["id": id, "available": id != "muse"]]
          }
          reply = ["rows": [], "cli_rows": cliRows,
                   "detected": [["kind": "local", "label": "Ollama · running", "target": "ollama"],
                                ["kind": "local", "label": "LM Studio · running", "target": "lmstudio"]]]
        } else {
          if !guide { try capture("loading") }
          reply = ["connected": true, "machines": [["id": "dev", "name": "Development", "power": "running", "network": "nat"]]]
        }
        engine.receive(["id": try XCTUnwrap(req["id"]), "result": reply])
      }
    }
    XCTAssertEqual(methods, ["connect.menu", "quorum.superagentos.machines"])
    try await Task.sleep(for: .milliseconds(400))
    view.layoutSubtreeIfNeeded()
    if !guide { try capture("loaded") }
    let ids = buttons(view)
    XCTAssertFalse(ids.contains("connect.cli.muse"))
    XCTAssertFalse(ids.contains("connect.cli.adapter"))
    XCTAssertFalse(ids.contains("connect.acp"))
    for id in ["connect.subscriptions", "connect.models", "connect.superagentos", "connect.protocols",
               "connect.providers", "connect.cli.codex", "connect.cli.antigravity", "connect.cli.grok",
               "connect.local.ollama", "connect.machine.dev", "connect.systemone"] {
      XCTAssertTrue(ids.contains(id), "Missing \(id) in \(ids)")
    }

    func button(_ item: NSView, _ id: String) -> NSButton? {
      if item.identifier?.rawValue == id { return item as? NSButton }
      for child in item.subviews {
        if let match = button(child, id) { return match }
      }
      return nil
    }
    if guide {
      let options = ConnectionHome.secondary.map { $0.id } + ["factory"]
      let services = ["local.ollama", "local.lmstudio", "machine.dev"]
      func frame(_ id: String) throws -> NSRect {
        let control = try XCTUnwrap(button(view, "connect." + id))
        return control.convert(control.bounds, to: nil)
      }
      for width in [860, 680, 510] {
        window.setContentSize(NSSize(width: width, height: width == 510 ? 1260 : 960))
        try await Task.sleep(for: .milliseconds(100))
        view.layoutSubtreeIfNeeded()
        let items = try options.map(frame)
        let running = try services.map(frame)
        XCTAssertEqual(items[0].midY, items[1].midY, accuracy: 1, "Options stacked at width \(width)")
        // AppKit window coordinates increase from bottom to top.
        XCTAssertGreaterThan(try XCTUnwrap(items.map(\.minY).min()), try XCTUnwrap(running.map(\.maxY).max()))
        for item in items + running {
          XCTAssertGreaterThanOrEqual(item.minX, 0)
          XCTAssertLessThanOrEqual(item.maxX, CGFloat(width))
        }
        try capture("guide-\(width)")
      }
      return
    }
    func click(_ id: String) async throws {
      let control = try XCTUnwrap(button(view, id))
      XCTAssertTrue(control.isEnabled)
      control.performClick(nil)
      try await Task.sleep(for: .milliseconds(180))
      view.layoutSubtreeIfNeeded()
    }
    func respond(_ menu: String, rows: [[String: Any]]) async throws {
      for _ in 0..<30 where engine.pendingRequestCount == 0 { try await Task.sleep(for: .milliseconds(20)) }
      guard engine.pendingRequestCount != 0 else { return XCTFail("No request for " + menu) }
      let data = pipe.fileHandleForReading.availableData
      let req = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
      XCTAssertEqual(req["method"] as? String, "connect.menu")
      XCTAssertEqual((req["params"] as? [String: Any])?["menu"] as? String, menu)
      engine.receive(["id": try XCTUnwrap(req["id"]), "result": ["title": menu.capitalized, "rows": rows]])
      try await Task.sleep(for: .milliseconds(350))
      view.layoutSubtreeIfNeeded()
    }
    try await click("connect.cli.codex")
    XCTAssertTrue(buttons(view).contains("connect.use"))
    try await click("connect.back")
    try await click("connect.subscriptions")
    try await respond("cli", rows: [["id": "codex", "name": "Codex CLI", "menu": "cli",
      "transport": "CLI", "connector": "runtime", "setup_ready": true, "route": ["id": "codex", "available": true]]])
    XCTAssertTrue(buttons(view).contains("connect.row.codex"))
    try await click("connect.root")
    try await click("connect.protocols")
    try await respond("protocols", rows: [
      ["id": "protocol-acp", "name": "Agent Client Protocol (ACP)", "connector": "acp-picker"],
      ["id": "protocol-a2a", "name": "Agent2Agent (A2A)", "connector": "a2a-picker"],
      ["id": "protocol-uhp", "name": "Unified Harness Protocol (UHP)", "connector": "uhp-picker"],
    ])
    for kind in ["acp", "mcp", "a2a"] {
      XCTAssertTrue(buttons(view).contains("connect.row.protocol-" + kind))
    }
    XCTAssertFalse(buttons(view).contains("connect.row.protocol-uhp"))
    try await click("connect.root")
    try await click("connect.models")
    try await respond("harness", rows: [["id": "core", "name": "Core"]])
    XCTAssertTrue(buttons(view).contains("connect.row.core"))
    try await click("connect.root")
    app.providers = ["OpenRouter", "Baseten", "Doubleword", "Fireworks", "Together"].map {
      ["id": $0.lowercased(), "name": $0, "key_supported": true, "curated": true, "category": "Model Hosts"]
    }
    try await click("connect.providers")
    XCTAssertTrue(buttons(view).contains("connect.back"))
    XCTAssertFalse(buttons(view).contains("connect.providers"))
    try capture("hosts")
  }
}

extension QuorumBridgeTests {
  @MainActor func testStudioLaunchPreviewsTheSavedDefinitionWithoutStartingAgents() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    app.project = ["id": UUID().uuidString, "path": "/sample/Checkout"]
    app.factoryQuorumProject = app.projectID
    app.connected = true
    defer { app.connected = false }
    let view = NSHostingView(rootView: QuorumWorkspaceView().environmentObject(app))
    let window = NSWindow(contentRect: NSRect(x: -5000, y: -5000, width: 1100, height: 870),
                          styleMask: .borderless, backing: .buffered, defer: false)
    window.contentView = view
    window.isReleasedWhenClosed = false
    defer { window.close() }
    window.orderFront(nil)
    var previewed = false
    let stage: [String: Any] = ["id": "investigate", "phase": "plan", "title": "Investigate", "goal": "Cover the edge case"]
    for _ in 0..<100 {
      try await Task.sleep(for: .milliseconds(30))
      if engine.pendingRequestCount == 0 {
        if previewed { break }
        continue
      }
      for line in pipe.fileHandleForReading.availableData.split(separator: 10) {
        let req = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(line)) as? [String: Any])
        let method = try XCTUnwrap(req["method"] as? String)
        let params = try XCTUnwrap(req["params"] as? [String: Any])
        let reply: [String: Any]
        switch method {
        case "quorum.routes":
          reply = ["seats": ["codex", "claude"].map { ["id": $0, "available": true] as [String: Any] }]
        case "quorum.privacy":
          reply = ["network": "selected"]
        case "quorum.workflow.list":
          reply = ["items": []]
        case "quorum.factory.inspect":
          reply = ["exists": true, "valid": true, "name": "Checkout", "digest": "reviewed", "stages": [stage]]
        case "quorum.factory.import":
          XCTAssertEqual(params["factory_digest"] as? String, "reviewed")
          XCTAssertEqual(params["phases"] as? [String], ["plan"])
          reply = ["config": ["name": "Checkout", "stages": [stage]]]
        case "quorum.workflow.preview":
          if let config = params["config"] as? [String: Any] {
            XCTAssertEqual(config["name"] as? String, "Checkout")
            previewed = true
          }
          reply = ["stages": [stage], "config": params["config"] ?? [:]]
        default:
          XCTFail("Unexpected request \(method)")
          reply = [:]
        }
        engine.receive(["id": try XCTUnwrap(req["id"]), "result": reply])
      }
    }
    XCTAssertTrue(previewed)
    XCTAssertTrue(app.factoryQuorumProject.isEmpty)
  }
}
