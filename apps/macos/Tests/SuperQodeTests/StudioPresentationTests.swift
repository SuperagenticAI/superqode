import AppKit
import SwiftUI
import XCTest
@testable import SuperQode

final class StudioPresentationTests: XCTestCase {
  @MainActor private func descendants<T: NSView>(_ type: T.Type, _ view: NSView) -> [T] {
    (view as? T).map { [$0] } ?? view.subviews.flatMap { descendants(type, $0) }
  }

  @MainActor private func window<Content: View>(_ content: Content, width: Int, height: Int) -> NSWindow {
    let frame = NSRect(x: 0, y: 0, width: width, height: height)
    let window = NSWindow(contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.appearance = NSAppearance(named: .darkAqua)
    let host = NSHostingView(rootView: content.frame(maxWidth: .infinity, maxHeight: .infinity,
      alignment: .topLeading).background(Color.qPanel))
    host.sizingOptions = []
    window.contentView = host
    host.frame = frame
    host.layoutSubtreeIfNeeded()
    return window
  }

  @MainActor private func render(_ window: NSWindow, _ name: String) throws {
    let host = try XCTUnwrap(window.contentView)
    host.layoutSubtreeIfNeeded()
    XCTAssertEqual(host.bounds.size, window.contentLayoutRect.size)
    guard let directory = ProcessInfo.processInfo.environment["SUPERQODE_STUDIO_RENDER"] else { return }
    let image = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
    host.cacheDisplay(in: host.bounds, to: image)
    try image.representation(using: .png, properties: [:])?.write(
      to: URL(fileURLWithPath: directory).appendingPathComponent(name + ".png"))
  }

  @MainActor private func checkGoal(_ window: NSWindow, minimumWidth: CGFloat) async throws {
    let host = try XCTUnwrap(window.contentView)
    let editor = try XCTUnwrap(descendants(NSTextView.self, host).first { $0.isEditable && !$0.isFieldEditor })
    XCTAssertGreaterThanOrEqual(editor.visibleRect.height, 100)
    XCTAssertGreaterThanOrEqual(editor.visibleRect.width, minimumWidth)
    XCTAssertGreaterThanOrEqual(editor.font?.pointSize ?? 0, 16)
    XCTAssertTrue(window.makeFirstResponder(editor))
    editor.insertText("Fix duplicate orders", replacementRange: NSRange(location: 0, length: 0))
    editor.insertNewline(nil)
    editor.insertText("Add a regression test", replacementRange: editor.selectedRange())
    try await Task.sleep(for: .milliseconds(60))
    XCTAssertEqual(editor.string, "Fix duplicate orders\nAdd a regression test")
  }

  @MainActor func testLeavingAgentsDuringRefreshDoesNotShowAnErrorDialog() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), engine: engine)
    app.project = ["id": "sample", "path": "/sample/Store"]
    app.connected = true
    defer { app.connected = false }
    let agents = window(SuperagentsHubView().environmentObject(app), width: 860, height: 740)
    defer { agents.close() }
    for method in ["superagents.list", "superagents.retained"] {
      for _ in 0..<80 where engine.pendingRequestCount == 0 {
        try await Task.sleep(for: .milliseconds(10))
      }
      guard engine.pendingRequestCount == 1 else { return XCTFail("Expected request for " + method) }
      let input = try XCTUnwrap(JSONSerialization.jsonObject(with: pipe.fileHandleForReading.availableData) as? [String: Any])
      XCTAssertEqual(input["method"] as? String, method)
      if method == "superagents.list" {
        engine.receive(["id": try XCTUnwrap(input["id"]), "result": []])
      }
    }
    // Opening Quorum cancels the agent history fetch in flight.
    app.showQuorumWorkflow = true
    for _ in 0..<80 where engine.pendingRequestCount > 0 {
      try await Task.sleep(for: .milliseconds(10))
    }
    await Task.yield()
    XCTAssertEqual(engine.pendingRequestCount, 0)
    XCTAssertNil(app.error)
  }

  @MainActor func testLibraryPresentation() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), engine: engine)
    let library = LocalModelLibrary()
    let catalog = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
      .deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    var marks = [NSImage]()
    for name in ["Provider-google", "Provider-qwen", "Provider-mistral"] where NSImage(named: name) == nil {
      if let icon = NSImage(contentsOf: catalog.appendingPathComponent(name + ".imageset/icon.svg")) {
        icon.setName(name)
        marks.append(icon)
      }
    }
    defer { for mark in marks { mark.setName(nil) } }
    library.jobs = (1...9).map { ["id": String($0), "title": "Start ollama", "status": "completed"] }
    library.overview = ["engines": [["name": "Ollama", "running": true], ["name": "LM Studio", "running": false]]]
    XCTAssertEqual(library.runningServers, ["Ollama"])
    XCTAssertFalse(LocalModelLibrary.isActive(library.jobs[0]))
    XCTAssertTrue(LocalModelLibrary.isActive(["status": "running"]))
    let samples = [("Devstral Small 2 24B", "devstral-small-2:24b", "20.7"), ("Gemma 4 12B", "gemma4:12b", "12.2"),
      ("Qwen3.5 4B", "qwen3.5:4b", "9.2"), ("Gemma 4 E2B", "gemma4:e2b", "6.4"),
      ("Qwen3.5 9B", "qwen3.5:9b", "12.8"), ("Qwen3.6 27B", "qwen3.6:27b", "25.0")]
    let offline: [[String: Any]] = samples.map { name, id, size in
      ["id": id, "name": name, "source": "ollama", "format": "ollama",
       "fit": ["likely_fits": true, "verdict": "Fits · about \(size) GB including context"]]
    }
    app.connected = true
    for width in [1050, 610] {
      let content = VStack(spacing: 0) {
        LocalAITabs()
        LocalModelWorkbenchView(trending: true, library: library)
      }.environmentObject(app)
      app.localAITab = "trending"
      let panel = window(content, width: width, height: 830)
      defer { panel.close() }
      var observed = Set<String>()
      for _ in 0..<60 {
        try await Task.sleep(for: .milliseconds(10))
        if observed.count == 4 && engine.pendingRequestCount == 0 { break }
        guard engine.pendingRequestCount > 0 else { continue }
        for line in pipe.fileHandleForReading.availableData.split(separator: 10) {
          let request = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(line)) as? [String: Any])
          let method = string(request, "method")
          observed.insert(method)
          let response: Any
          switch method {
          case "local.models.search":
            let params = try XCTUnwrap(request["params"] as? [String: Any])
            XCTAssertEqual(params["source"] as? String, "recommended")
            response = offline
          case "local.models.overview": response = library.overview
          case "local.models.jobs": response = library.jobs
          case "local.models.servers": response = try XCTUnwrap(library.overview["engines"])
          default: return XCTFail("Unexpected request on opening Trending: " + method)
          }
          engine.receive(["id": try XCTUnwrap(request["id"]), "result": response])
        }
      }
      XCTAssertEqual(observed.count, 4)
      XCTAssertEqual(library.offline.count, 6)
      XCTAssertFalse(library.searched)
      try await Task.sleep(for: .milliseconds(60))
      try render(panel, "Library-\(width)")
      let host = try XCTUnwrap(panel.contentView)
      let search = try XCTUnwrap(descendants(NSTextField.self, host).first { $0.isEditable })
      XCTAssertGreaterThan(search.visibleRect.width, 220)
    }
    XCTAssertEqual(engine.pendingRequestCount, 0)
  }

  @MainActor func testFactoryQuorumAndStudio() async throws {
    let suite = UUID().uuidString
    let prefs = try XCTUnwrap(UserDefaults(suiteName: suite))
    defer { prefs.removePersistentDomain(forName: suite) }
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: prefs, engine: engine)
    app.project = ["id": "demo", "name": "Storefront", "path": "/demo/Storefront"]
    app.providers = [["id": "anthropic", "name": "Anthropic", "key_supported": true, "credential_source": "not configured"]]
    let catalog = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
      .deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    var marks = [NSImage]()
    for name in ["Provider-anthropic", "Agent-codex-acp", "Agent-antigravity-acp", "Agent-opencode"] {
      let asset = name + ".imageset/icon." + (name == "Agent-antigravity-acp" ? "png" : "svg")
      if NSImage(named: name) == nil, let icon = NSImage(contentsOf: catalog.appendingPathComponent(asset)) {
        icon.setName(name)
        marks.append(icon)
      }
    }
    defer { for mark in marks { mark.setName(nil) } }

    func settle() async throws {
      for _ in 0..<12 {
        try await Task.sleep(for: .milliseconds(20))
        if engine.pendingRequestCount == 0 { continue }
        for line in pipe.fileHandleForReading.availableData.split(separator: 10) {
          let input = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(line)) as? [String: Any])
          let method = try XCTUnwrap(input["method"] as? String)
          var result: [String: Any] = [:]
          switch method {
          case "factory.models.inspect":
            result["execution"] = [["provider": "anthropic", "binding": "coder",
              "model": "claude-sonnet-4-6", "state": "missing-credential"]]
          case "quorum.routes":
            result["seats"] = [["id": "codex", "name": "Codex", "family": "OpenAI", "available": true],
              ["id": "antigravity", "name": "Antigravity", "family": "Google", "available": true],
              ["id": "opencode", "name": "OpenCode", "family": "OpenCode", "available": true]]
          case "quorum.workflow.preview":
            result = ["base_ref": "main", "base_commit": "513818d", "minimum_calls": 7, "plan_voters": ["codex", "antigravity"]]
          case "factory.list", "factory.onboarding.inspect", "quorum.privacy", "quorum.list", "quorum.workflow.list": break
          default: XCTFail("Unexpected operation while editing: " + method)
          }
          engine.receive(["id": try XCTUnwrap(input["id"]), "result": result])
        }
      }
    }

    let studio = FactoryStudioLibrary()
    studio.enter("demo")
    studio.text = "name: Storefront"
    studio.navigation.select("Runs")
    app.connected = true
    defer { app.connected = false }
    let factory = window(FactoryStudioView(library: studio).environmentObject(app), width: 1210, height: 790)
    defer { factory.close() }
    try await settle()
    try await settle()
    try render(factory, "Factory")
    try await checkGoal(factory, minimumWidth: 740)
    try render(factory, "Factory-draft")
    factory.setContentSize(NSSize(width: 625, height: 560))
    try await settle()
    try render(factory, "Factory-compact")
    let narrow = try XCTUnwrap(factory.contentView)
    XCTAssertEqual(narrow.bounds.size, CGSize(width: 625, height: 560))
    let field = try XCTUnwrap(descendants(NSTextView.self, narrow).first { $0.isEditable && !$0.isFieldEditor })
    XCTAssertGreaterThanOrEqual(field.visibleRect.height, 100)
    XCTAssertEqual(field.string, "Fix duplicate orders\nAdd a regression test")
    XCTAssertEqual(engine.pendingRequestCount, 0)
    studio.navigation.select("Configuration")
    try await settle()
    studio.review = ["snapshot_digest": "fixture", "name": "Storefront", "yaml": studio.text, "review": "checked",
      "bindings": ["coder": ["model": "anthropic/claude-sonnet-4-6"]]]
    try await settle()
    try render(factory, "Configuration-compact")
    factory.setContentSize(NSSize(width: 1210, height: 1060))
    try await settle()
    try render(factory, "Configuration")
    let content = try XCTUnwrap(factory.contentView)
    let fields = descendants(NSTextField.self, content).filter { $0.isEditable && $0.visibleRect.height > 0 }
    XCTAssertTrue(fields.contains { $0.stringValue == "Storefront" && ($0.font?.pointSize ?? 0) >= 15 })
    XCTAssertTrue(fields.contains { $0.stringValue == "anthropic/claude-sonnet-4-6" })

    app.section = "Quorum"
    let quorum = window(SuperagentsHubView(quorumOnly: true).environmentObject(app), width: 830, height: 700)
    defer { quorum.close() }
    try await settle()
    try render(quorum, "Quorum")
    try await checkGoal(quorum, minimumWidth: 640)
    XCTAssertFalse(app.showQuorumWorkflow)
    XCTAssertEqual(engine.pendingRequestCount, 0)

    app.quorumDraft = "Fix duplicate orders\nAdd a regression test"
    let workflow = window(QuorumWorkflowSheet().environmentObject(app), width: 860, height: 820)
    defer { workflow.close() }
    try await settle()
    try render(workflow, "Quorum-setup")
    let editors = descendants(NSTextView.self, try XCTUnwrap(workflow.contentView))
    let draft = try XCTUnwrap(editors.first { $0.isEditable && !$0.isFieldEditor })
    XCTAssertEqual(draft.string, "Fix duplicate orders\nAdd a regression test")
    XCTAssertGreaterThanOrEqual(draft.visibleRect.height, 100)

    app.section = "Harness Studio"
    let harness = window(VStack(spacing: 0) {
      DestinationTabs()
      HarnessStudioView(library: HarnessStudioLibrary(), active: false)
    }.environmentObject(app), width: 1150, height: 700)
    defer { harness.close() }
    for width in [1150, 625] {
      harness.setContentSize(NSSize(width: width, height: 700))
      try await settle()
      try render(harness, "Harness-" + String(width))
      let root = try XCTUnwrap(harness.contentView)
      let buttons = descendants(NSButton.self, root).filter { $0.identifier?.rawValue.hasPrefix("harness.studio.tab.") == true }
      XCTAssertEqual(buttons.count, 4)
      for button in buttons {
        XCTAssertGreaterThanOrEqual(button.visibleRect.height, 34)
        XCTAssertGreaterThanOrEqual(button.visibleRect.width, button.bounds.width - 1)
      }
    }
  }
}
