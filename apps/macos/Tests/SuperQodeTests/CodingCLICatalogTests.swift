import SwiftUI
import XCTest
@testable import SuperQode

private struct GuestConnectionHost: View {
  @EnvironmentObject var app: Workspace
  var body: some View {
    Color.clear.sheet(isPresented: $app.showConnection) {
      ConnectionView(initialPage: app.connectionStartPage).environmentObject(app)
    }
  }
}

final class CodingCLICatalogTests: XCTestCase {
  private func menu(installed: Set<String> = []) -> [String: Any] {
    func row(_ id: String, _ name: String, _ command: String, _ adapter: String = "") -> [String: Any] {
      let direct = !id.hasPrefix("acp:")
      let available = installed.contains(id) && id != "muse" && id != "acp:pi"
      let route: [String: Any] = [
        "id": direct ? "connection:" + id : id, "name": name, "available": available,
        "desktop_kind": direct ? "connection" : "acp",
      ]
      return ["id": id, "name": name, "menu": "cli", "route": route,
              "cli_signed_in": ["codex", "acp:claude"].contains(id),
              "cli_installed": installed.contains(id), "cli_command": command, "cli_adapter": adapter]
    }
    return [
      "title": "Coding agent CLIs",
      "subtitle": "Sign-in is detected locally when possible. Each CLI verifies account access when you use it.",
      "rows": [row("codex", "Codex CLI", "codex"), row("grok-cli", "Grok CLI", "grok"),
               row("antigravity", "Antigravity CLI", "agy"), row("muse", "Muse Code CLI", "muse")],
      "acp_cli_rows": [
        row("acp:opencode", "OpenCode", "opencode"), row("acp:kiro", "Kiro CLI", "kiro-cli"),
        row("acp:claude", "Claude Code", "claude", "claude-agent-acp"),
        row("acp:copilot", "GitHub Copilot CLI", "copilot"), row("acp:pi", "Pi", "pi", "pi-acp"),
        row("acp:droid", "Factory Droid", "droid"), row("acp:gemini", "Gemini CLI", "gemini"),
      ],
    ]
  }

  func testCleanMacShowsDirectToolsBeforeACPAndSearchIncludesCommands() {
    let clean = CodingCLISections(menu: menu(), search: "")
    XCTAssertTrue(clean.installed.isEmpty)
    XCTAssertTrue(clean.signedIn.isEmpty)
    XCTAssertEqual(clean.other.map(\.name), [
      "Antigravity CLI", "Codex CLI", "Grok CLI", "Muse Code",
      "Claude Code", "Factory Droid", "Gemini CLI", "GitHub Copilot CLI", "Kiro CLI", "OpenCode", "Pi",
    ])
    XCTAssertEqual(CodingCLISections(menu: menu(), search: "KIRO-cli").other.map(\.id), ["acp:kiro"])
    XCTAssertEqual(CodingCLISections(menu: menu(), search: "agy").other.map(\.id), ["antigravity"])
    XCTAssertTrue(CodingCLISections(menu: menu(), search: "absent").other.isEmpty)
  }

  func testInstalledCommandAppearsOnceEvenWhenSetupIsIncomplete() {
    let sample = menu(installed: ["muse", "acp:pi", "codex", "acp:opencode", "acp:claude", "antigravity"])
    let sections = CodingCLISections(menu: sample, search: "")
    XCTAssertEqual(sections.signedIn.map(\.id), ["codex"])
    XCTAssertEqual(sections.installed.map(\.id), ["antigravity", "muse"])
    XCTAssertEqual(sections.installed.map(\.status), ["Installed · Sign-in checked on use", "Check sign-in"])
    let rows = sections.signedIn + sections.installed + sections.other
    XCTAssertEqual(rows.count, 11)
    XCTAssertEqual(Set(rows.map(\.id)).count, 11)
    XCTAssertEqual(CodingCLISections(menu: sample, search: "pi-acp").other.map(\.status), ["Adapter needed"])
    XCTAssertEqual(CodingCLISections(menu: sample, search: "claude-agent-acp").other.map(\.id), ["acp:claude"])
  }

  func testOnlySupportedConnectionsCanSelectAGuestCLI() {
    XCTAssertEqual(ThreadGuest.agent(forCLI: "antigravity"), "antigravity")
    XCTAssertEqual(ThreadGuest.agent(forCLI: "codex"), "codex")
    XCTAssertEqual(ThreadGuest.agent(forCLI: "grok-cli"), "grok")
    XCTAssertEqual(ThreadGuest.agent(forCLI: "acp:claude"), "claude")
    for id in ["muse", "codex-sdk", "acp:droid", "plan", "unknown"] {
      XCTAssertNil(ThreadGuest.agent(forCLI: id))
    }
  }

  func testModelFamilyIsIndependentOfEngineAndQuantization() {
    for (name, provider) in [
      ("mlx-community/Qwen3.5-35B-A3B-4bit", "qwen-intl"), ("qwen2.5-coder:7b", "qwen-intl"),
      ("unsloth/DeepSeek-R1-Distill-Qwen-7B-Q4.gguf", "deepseek"), ("gemma3:4b", "google"),
      ("LM Studio · Meta-Llama-3.1-8B", "meta"), ("openai/gpt-oss-20b", "openai"),
      ("zai-org/GLM-4.7-Flash", "zai"), ("Kimi-K2.5", "moonshot"), ("devstral-small", "mistral"),
    ] {
      XCTAssertEqual(LocalModelMark.provider(for: name), provider)
      XCTAssertNotNil(ProviderMarks.mark(provider))
    }
    XCTAssertNil(LocalModelMark.provider(for: "ollama/custom-model"))
  }

  func testBuiltInHarnessesHaveDistinctBadges() {
    let ids = ["workbench", "core", "rlm", "pipy", "codegem", "systemone"]
    XCTAssertEqual(Set(ids.compactMap(HarnessBadge.emoji)).count, ids.count)
    XCTAssertNil(HarnessBadge.emoji(for: "custom-project-harness"))
  }

  @MainActor func testCatalogRevealsOtherCLIsAndOpensTheActualACPRoute() async throws {
    try await exercisePicker(initialPage: "menu:cli")
  }

  @MainActor func testWorkbenchKeepsItsIdentityThroughAPIKeySetup() async throws {
    try await exercisePicker(initialPage: "menu:root")
  }

  @MainActor func testWorkbenchGuestSetupDiscoversMachinesAndConfirmsTheSelectedCLI() async throws {
    try await exercisePicker(initialPage: "menu:root", guestFlow: true)
  }

  @MainActor func testNewThreadCanUseSuperagentOSWithoutQuorumOrAMacModel() async throws {
    try await exercisePicker(initialPage: "thread-vm", guestFlow: true)
  }

  @MainActor func testClosingMacAndGuestSetupPreservesActiveVMAndDraft() async throws {
    try await exercisePicker(initialPage: "menu:harness", start: "core", select: "workbench", cancelSetup: true)
  }

  func testGuestResultsBelongToTheSelectedMachineAndRefresh() throws {
    var choice = ThreadDestination()
    choice.target.guest = true
    choice.target.connected = true
    choice.target.machine = "vm1"
    choice.agent = "grok"
    for index in 1...5 {
      choice.target.machines.append(try XCTUnwrap(QuorumMachine([
        "id": "vm\(index)", "power": "running", "network": "nat"])))
      XCTAssertEqual(choice.target.showsMachineCards, index < 5)
    }
    let a = try XCTUnwrap(choice.check)
    let report: [String: Any] = ["machine": "vm1", "power": "running", "network": "nat",
                                  "agents": [["id": "grok", "ready": true]]]
    choice.target.machine = "vm2"
    choice.receive(report, for: a)
    XCTAssertNil(choice.guest)
    choice.receive(report, for: try XCTUnwrap(choice.check))
    XCTAssertFalse(choice.failure.isEmpty)
    XCTAssertNil(choice.guest)
    choice.target.machine = "vm1"
    choice.receive(report, for: a)
    XCTAssertEqual(choice.guest?.agent, "grok")
    choice.target.discoveryRevision += 1
    XCTAssertNil(choice.guest)
    choice.receive(report, for: a)
    XCTAssertNil(choice.guest)
    choice.target.machines[0].power = "stopped"
    choice.target.autoStart = true
    XCTAssertNil(choice.check)
    XCTAssertNil(choice.guest)
  }

  @MainActor func testHarnessSwitchAndReselectionOpenSetupWithoutReplacingTheModel() async throws {
    try await exercisePicker(initialPage: "menu:harness", start: "workbench", select: "workbench")
    try await exercisePicker(initialPage: "menu:harness", start: "core", select: "workbench")
    try await exercisePicker(initialPage: "menu:harness", start: "workbench", select: "core")
  }

  @MainActor func testPromptAndReplyBarReopenSearchWithoutChangingTheDraft() async throws {
    try await exercisePicker(initialPage: "composer", start: "workbench")
  }

  @MainActor func testSearchKeyEntrySubmitsTrimmedKeyOnceByClickOrReturn() async throws {
    // Capture submissions locally. This field test never touches a real Keychain entry.
    for useReturn in [false, true] {
      var submissions = [String]()
      let entry = SearchKeyEntry(provider: "Exa", keyURL: "", enabled: true) { submissions.append($0) }
      let host = NSHostingView(rootView: entry)
      let window = NSWindow(contentRect: NSRect(x: -5000, y: -5000, width: 575, height: 120),
                            styleMask: .borderless, backing: .buffered, defer: false)
      window.contentView = host
      window.isReleasedWhenClosed = false
      defer { window.close() }
      window.orderFront(nil)
      try await Task.sleep(for: .milliseconds(150))
      func find<T: NSView>(_ type: T.Type, in view: NSView) -> T? {
        if let found = view as? T { return found }
        for child in view.subviews {
          if let found = find(type, in: child) { return found }
        }
        return nil
      }
      let field = try XCTUnwrap(find(NSSecureTextField.self, in: host))
      let button = try XCTUnwrap(find(NSButton.self, in: host))
      XCTAssertEqual(button.identifier?.rawValue, "searchSetup.saveKey")
      XCTAssertFalse(button.isEnabled)
      XCTAssertTrue(window.makeFirstResponder(field))
      let editor = try XCTUnwrap(field.currentEditor() as? NSTextView)
      editor.insertText("  ", replacementRange: editor.selectedRange())
      try await Task.sleep(for: .milliseconds(80))
      XCTAssertFalse(button.isEnabled)
      XCTAssertTrue(submissions.isEmpty)
      editor.insertText("fixture-key ", replacementRange: editor.selectedRange())
      try await Task.sleep(for: .milliseconds(80))
      XCTAssertTrue(button.isEnabled)
      if useReturn {
        let event = try XCTUnwrap(NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
          timestamp: 0, windowNumber: window.windowNumber, context: nil, characters: "\r",
          charactersIgnoringModifiers: "\r", isARepeat: false, keyCode: 36))
        editor.keyDown(with: event)
      } else {
        button.performClick(nil)
      }
      try await Task.sleep(for: .milliseconds(100))
      XCTAssertEqual(submissions, ["fixture-key"])
    }
  }

  @MainActor private func exercisePicker(initialPage: String, start: String = "", select: String = "",
                                        guestFlow: Bool = false, cancelSetup: Bool = false) async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let domain = "SuperQode.PickerTests." + UUID().uuidString
    let preferences = try XCTUnwrap(UserDefaults(suiteName: domain))
    defer { preferences.removePersistentDomain(forName: domain) }
    let app = Workspace(preferences: preferences, engine: engine)
    app.project = ["id": UUID().uuidString, "path": "/sample/Checkout"]
    app.resetThreadConnection()
    // The SwiftPM test host does not contain the app's compiled asset catalog.
    let assets = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
      .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    var marks = [NSImage]()
    defer { for mark in marks { mark.setName(nil) } }
    let providers = ["openrouter", "doubleword", "fireworks", "together", "openai", "anthropic", "google"]
    let agents = ["antigravity", "claude", "codex", "copilot", "grok", "muse", "opencode", "pi", "droid", "gemini"]
    let icons = try agents.map { id in
      try XCTUnwrap(id == "muse" ? ProviderMarks.mark("meta")?.asset : BundledAgentIcons.assets[id])
    }
    let searchMarks = ["Search-duckduckgo", "Search-exa", "Search-parallel", "Provider-zai"]
    for asset in icons + ["BrandMark"] + searchMarks + providers.compactMap({ ProviderMarks.mark($0)?.asset }) {
      if NSImage(named: asset) == nil {
        let folder = assets.appendingPathComponent(asset + ".imageset")
        let mark = try XCTUnwrap(NSImage(contentsOf: folder.appendingPathComponent("icon.svg"))
          ?? NSImage(contentsOf: folder.appendingPathComponent("icon.png"))
          ?? NSImage(contentsOf: folder.appendingPathComponent("brand-mark@2x.png")), asset)
        mark.setName(asset)
        marks.append(mark)
      }
    }
    if !start.isEmpty {
      app.harnesses = ["core", "workbench"].map {
        ["id": $0, "name": $0.capitalized, "runtime": "builtin", "enforces_session_controls": true]
      }
      app.harness = start
      app.provider = "openai"
      app.model = "test-model"
      app.connected = true
      app.draftStore.text = "Keep this draft"
      app.draftStore.cursorPrefix = app.draftStore.text
    }
    if cancelSetup {
      app.chooseThreadGuest(ThreadGuest(request: ["execution_target": "superagentos", "harness": "superagentos:grok",
        "superagentos": ["machine": "original", "network_mode": "nat"]]))
    }
    var view: NSView
    if guestFlow {
      view = NSHostingView(rootView: GuestConnectionHost().environmentObject(app))
    } else if initialPage == "composer" {
      view = NSHostingView(rootView: CodingComposer(draftStore: app.draftStore).environmentObject(app))
    } else {
      view = NSHostingView(rootView: ConnectionView(initialPage: initialPage, switchingHarness: !select.isEmpty)
        .environmentObject(app))
    }
    let window = NSWindow(contentRect: NSRect(x: -5000, y: -5000, width: 860, height: 740),
                          styleMask: .borderless, backing: .buffered, defer: false)
    window.appearance = NSAppearance(named: .darkAqua)
    window.contentView = view
    window.isReleasedWhenClosed = false
    defer { window.close() }
    window.orderFront(nil)
    if guestFlow {
      if initialPage == "thread-vm" { app.connected = true }
      app.openConnections(initialPage)
      try await Task.sleep(for: .milliseconds(400))
      view = try XCTUnwrap(window.attachedSheet?.contentView)
    }

    var methods = [String]()
    func reply(_ method: String, _ value: [String: Any], hasExa: Bool = true) async throws {
      // Picking a harness saves preferences concurrently with fetching the model menu.
      var answered = false
      for _ in 0..<60 {
        try await Task.sleep(for: .milliseconds(20))
        if engine.pendingRequestCount == 0 {
          if answered { break }
          continue
        }
        for line in pipe.fileHandleForReading.availableData.split(separator: 10) {
          let request = try XCTUnwrap(JSONSerialization.jsonObject(with: line) as? [String: Any])
          let id = try XCTUnwrap(request["id"])
          methods.append(string(request, "method"))
          if initialPage == "composer", request["method"] as? String == "quorum.superagentos.machines" {
            let machine = ["id": "test", "name": "Test VM", "network": "nat", "power": "running"]
            engine.receive(["id": id, "result": ["connected": true, "machines": [machine]]])
            continue
          }
          if request["method"] as? String == "settings.set" {
            engine.receive(["id": id, "result": [:]])
            continue
          }
          if request["method"] as? String == "connect.websearch.status" {
            let providers: [[String: Any]] = ["duckduckgo", "exa", "parallel", "zai"].map {
              ["id": $0, "ready": $0 == "duckduckgo" || (hasExa && $0 == "exa"),
               "key_url": "https://example.test/key",
               "needs_key": $0 != "duckduckgo", "key_set": hasExa && $0 == "exa"]
            }
            engine.receive(["id": id, "result": ["selected": "auto", "effective": "duckduckgo", "providers": providers]])
            if method == "connect.websearch.status" { answered = true }
            continue
          }
          XCTAssertEqual(request["method"] as? String, method)
          if method == "connect.websearch.provider" {
            XCTAssertEqual((request["params"] as? [String: String]), ["provider": "exa"])
          }
          if method == "quorum.superagentos.agent_check" {
            let params = try XCTUnwrap(request["params"] as? [String: Any])
            XCTAssertEqual(params["members"] as? [String], ThreadGuest.agents)
            XCTAssertEqual(params["machine"] as? String, value["machine"] as? String)
          }
          if method == "tasks.start" {
            let params = try XCTUnwrap(request["params"] as? [String: Any])
            XCTAssertEqual(string(params, "execution_target"), "superagentos")
            XCTAssertEqual(string(params, "harness"), "superagentos:codex")
            XCTAssertEqual(string(params, "provider"), "agent")
            XCTAssertEqual(string(params, "interaction_mode"), "code")
            XCTAssertEqual(string(params, "model"), "codex")
            XCTAssertEqual((params["superagentos"] as? [String: Any])?["machine"] as? String, "vm1")
            XCTAssertNil(params["parent_id"])
          }
          if method.hasPrefix("connect.acp.") {
            XCTAssertEqual((request["params"] as? [String: Any])?["reference"] as? String, "acp:droid")
          }
          engine.receive(["id": id, "result": value])
          answered = true
        }
        if answered && method != "connect.menu" { break }
      }
      XCTAssertTrue(answered, "Missing \(method) for \(initialPage) \(start) → \(select)")
      try await Task.sleep(for: .milliseconds(350))
      view.layoutSubtreeIfNeeded()
    }
    func control(_ id: String, in parent: NSView) -> NSButton? {
      if parent.identifier?.rawValue == id { return parent as? NSButton }
      for child in parent.subviews {
        if let result = control(id, in: child) { return result }
      }
      return nil
    }
    func click(_ id: String) async throws {
      let button = try XCTUnwrap(control(id, in: view), id)
      button.performClick(nil)
      try await Task.sleep(for: .milliseconds(150))
      view.layoutSubtreeIfNeeded()
    }
    func snapshot(_ name: String, content: NSView? = nil) throws {
      guard let folder = ProcessInfo.processInfo.environment["QUORUM_BRIDGE_SNAPSHOTS"] else { return }
      let view = content ?? view
      let rep = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
      view.cacheDisplay(in: view.bounds, to: rep)
      try rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: folder).appendingPathComponent(name + ".png"))
    }
    if initialPage == "thread-vm" {
      let vm = ["id": "vm1", "name": "Qorum", "network": "nat", "power": "running"]
      try await reply("quorum.superagentos.machines", ["connected": true, "machines": [vm]])
      try await reply("quorum.superagentos.agent_check", [
        "machine": "vm1", "power": "running", "network": "nat",
        "agents": ThreadGuest.agents.map { ["id": $0, "ready": $0 != "claude", "status": $0 == "claude" ? "not_installed" : "ready"] }
      ])
      XCTAssertEqual(control("connect.close", in: view)?.isEnabled, true)
      XCTAssertEqual(control("executionTarget.use", in: view)?.isEnabled, false)
      try await click("executionTarget.cli.codex")
      XCTAssertEqual(control("executionTarget.use", in: view)?.accessibilityLabel(), "Use Codex for this thread")
      try snapshot("cli-direct-thread")
      try await click("executionTarget.use")
      try await Task.sleep(for: .milliseconds(400))
      XCTAssertFalse(app.showConnection)
      XCTAssertEqual(app.section, "Workspace")
      XCTAssertEqual(app.threadGuest?.machine, "vm1")
      XCTAssertEqual(app.threadGuest?.agent, "codex")
      XCTAssertEqual(app.harness, "disconnected")
      XCTAssertTrue(app.model.isEmpty)
      app.draftStore.text = "Show me the project structure"
      XCTAssertTrue(app.canSubmitDraft)
      app.send(continueSession: false)
      // Inspect the outbound request, then decline it to avoid creating a job in the test host.
      try await reply("tasks.start", [:])
      XCTAssertEqual(methods, ["quorum.superagentos.machines", "quorum.superagentos.agent_check", "tasks.start"])
      XCTAssertEqual(app.draftStore.text, "Show me the project structure")
      return
    }
    if initialPage == "composer" {
      for phase in ["prompt", "reply"] {
        if phase == "reply" { app.selectedJob = "earlier-job" }
        try await reply("connect.websearch.status", [:])
        try snapshot("cli-" + phase)
        XCTAssertTrue(methods.contains("quorum.superagentos.machines"))
        XCTAssertNil(app.threadGuest)
        let search = try XCTUnwrap(control("composer.websearch", in: view))
        XCTAssertTrue(search.isEnabled)
        XCTAssertTrue(search.accessibilityLabel()?.contains("DuckDuckGo") == true)
        try await click("composer.websearch")
        try await reply("connect.websearch.status", [:])
        let sheet = try XCTUnwrap(window.attachedSheet?.contentView)
        XCTAssertNotNil(control("searchSetup.parallel", in: sheet))
        XCTAssertNil(control("executionTarget.mac", in: sheet))
        if phase == "prompt" {
          let parallel = try XCTUnwrap(control("searchSetup.parallel", in: sheet))
          parallel.performClick(nil)
          try await Task.sleep(for: .milliseconds(250))
          let save = try XCTUnwrap(control("searchSetup.saveKey", in: sheet))
          XCTAssertTrue(sheet.bounds.contains(save.convert(save.bounds, to: sheet)))
          XCTAssertFalse(save.isEnabled)
          XCTAssertNil(control("searchSetup.continue", in: sheet))
          try snapshot("cli-prompt-search-key", content: sheet)
          parallel.performClick(nil)
          try await Task.sleep(for: .milliseconds(200))
        }
        if phase == "reply" {
          try XCTUnwrap(control("searchSetup.exa", in: sheet)).performClick(nil)
          try await Task.sleep(for: .milliseconds(100))
        }
        try XCTUnwrap(control("searchSetup.continue", in: sheet)).performClick(nil)
        if phase == "reply" {
          try await reply("connect.websearch.provider", ["selected": "exa", "effective": "exa"])
          XCTAssertTrue(search.accessibilityLabel()?.contains("Search · Exa") == true)
        } else {
          try await Task.sleep(for: .milliseconds(400))
        }
        XCTAssertNil(window.attachedSheet)
        XCTAssertEqual(app.draftStore.text, "Keep this draft")
      }
      app.chooseThreadGuest(ThreadGuest(request: ["execution_target": "superagentos",
        "harness": "superagentos:codex", "superagentos": ["machine": "test", "network_mode": "offline"]]))
      XCTAssertFalse(app.offersComposerSearch)
      app.chooseThreadGuest(nil)
      app.connectionReturnSection = "Factory Studio"
      XCTAssertNil(HarnessSetupRequest("workbench", in: app))
      return
    }
    if !select.isEmpty {
      let rows = app.harnesses.map { row in
        ["id": "harness-" + string(row, "id"), "runtime": string(row, "id"),
         "name": string(row, "name"), "connector": "harness-use"]
      }
      try await reply("connect.menu", ["title": "Select a harness", "rows": rows])
      if cancelSetup {
        let original = try XCTUnwrap(app.threadGuest)
        for guest in [false, true] {
          try await click("connect.row.harness-" + select)
          try await reply("connect.websearch.status", [:])
          let sheet = try XCTUnwrap(window.attachedSheet?.contentView)
          if guest {
            try XCTUnwrap(control("executionTarget.superagentos", in: sheet)).performClick(nil)
            try await reply("quorum.superagentos.machines", ["connected": true, "machines": []])
          } else {
            try XCTUnwrap(control("searchSetup.exa", in: sheet)).performClick(nil)
          }
          let close = try XCTUnwrap(control("dialog.close", in: sheet))
          XCTAssertTrue(close.isEnabled)
          XCTAssertEqual(close.keyEquivalent, "\u{1b}")
          close.performClick(nil)
          try await Task.sleep(for: .milliseconds(400))
          XCTAssertNil(window.attachedSheet)
          XCTAssertEqual(app.threadGuest, original)
          XCTAssertEqual(app.harness, start)
          XCTAssertEqual(app.draftStore.text, "Keep this draft")
          XCTAssertFalse(methods.contains("connect.websearch.provider"))
        }
        return
      }
      try await click("connect.row.harness-" + select)
      if select == "workbench" { try await reply("connect.websearch.status", [:]) }
      let sheet = try XCTUnwrap(window.attachedSheet?.contentView)
      XCTAssertNotNil(control("executionTarget.mac", in: sheet))
      XCTAssertEqual(control("executionTarget.superagentos", in: sheet)?.isEnabled, true)
      XCTAssertEqual(control("searchSetup.parallel", in: sheet) != nil, select == "workbench")
      XCTAssertEqual(app.harness, start)
      XCTAssertEqual(app.model, "test-model")
      XCTAssertEqual(app.draftStore.text, "Keep this draft")
      XCTAssertEqual(methods.filter { $0 == "connect.menu" }.count, 1)
      if select == "core" { try snapshot("cli-core", content: sheet) }
      try XCTUnwrap(control("searchSetup.continue", in: sheet)).performClick(nil)
      try await Task.sleep(for: .milliseconds(400))
      XCTAssertEqual(app.harness, select)
      XCTAssertEqual(app.model, "test-model")
      XCTAssertNil(window.attachedSheet)
      return
    }
    if initialPage == "menu:root" {
      let shortcuts = ["codex", "antigravity"].map { id in
        ["id": id, "name": id.capitalized + " CLI", "transport": "CLI", "connector": "runtime",
         "menu": "cli", "setup_ready": id != "antigravity", "cli_installed": true, "cli_signed_in": id == "codex",
         "route": ["id": "connection:" + id, "available": id != "antigravity"]] as [String: Any]
      }
      try await reply("connect.menu", ["cli_rows": shortcuts])
      XCTAssertNotNil(control("connect.cli.antigravity", in: view))
      try snapshot("cli-home")
      try await click("connect.models")
      let names = ["Workbench", "Core", "RLM", "PiPy", "CodeGem", "SystemOne"]
      app.harnesses = names.map { ["id": $0.lowercased(), "name": $0] }
      let builtIns = names.map { name in
        ["id": "harness-" + name.lowercased(), "runtime": name.lowercased(), "name": name,
         "connector": "harness-use", "description": "Run with a local model or an API key."]
      }
      try await reply("connect.menu", ["title": "Select a harness", "rows": builtIns])
      try snapshot("cli-harnesses")
      app.connected = true
      try await click("connect.row.harness-workbench")
      try await reply("connect.websearch.status", [:], hasExa: false)
      XCTAssertEqual(app.harness, "disconnected")
      let sheet = try XCTUnwrap(view.window?.attachedSheet?.contentView)
      XCTAssertEqual(control("executionTarget.mac", in: sheet)?.isEnabled, true)
      XCTAssertEqual(control("executionTarget.superagentos", in: sheet)?.isEnabled, true)
      try snapshot("cli-search", content: sheet)
      if guestFlow {
        func tap(_ id: String) async throws {
          let button = try XCTUnwrap(control("executionTarget." + id, in: sheet), id)
          XCTAssertTrue(button.isEnabled)
          button.performClick(nil)
          try await Task.sleep(for: .milliseconds(180))
          sheet.layoutSubtreeIfNeeded()
        }
        try await tap("superagentos")
        try await reply("quorum.superagentos.machines", ["connected": false])
        XCTAssertNotNil(control("executionTarget.launch", in: sheet))
        XCTAssertNil(control("searchSetup.exa", in: sheet))
        try await tap("retry")
        try await reply("quorum.superagentos.machines", ["connected": true, "machines": []])
        XCTAssertNotNil(control("executionTarget.copySetup", in: sheet))
        XCTAssertEqual(control("executionTarget.use", in: sheet)?.isEnabled, false)
        try snapshot("cli-first-machine", content: sheet)
        try await tap("back")
        XCTAssertNotNil(control("searchSetup.exa", in: sheet))
        XCTAssertNil(app.threadGuest)
        try await tap("superagentos")
        let vm = ["id": "dev", "name": "Qorum", "network": "nat", "power": "running"]
        try await reply("quorum.superagentos.machines", ["connected": true, "machines": [vm]])
        XCTAssertNotNil(control("executionTarget.machine.dev", in: sheet))
        let commands = ["claude": "claude -- auth login", "antigravity": "agy -- login --no-browser"]
        let clients: [[String: Any]] = ThreadGuest.agents.map {
          ["id": $0, "ready": $0 != "claude", "status": $0 == "claude" ? "not_installed" : "ready",
           "login_cmd": "saos agent run " + (commands[$0] ?? $0 + " -- login --device-auth")]
        }
        let report: [String: Any] = ["machine": "dev", "power": "running", "network": "nat", "agents": clients]
        try await reply("quorum.superagentos.agent_check", report)
        XCTAssertNil(control("executionTarget.cli.claude", in: sheet))
        for id in ["antigravity", "codex", "grok"] {
          XCTAssertNotNil(control("executionTarget.cli." + id, in: sheet))
        }
        try await tap("setup")
        try await reply("quorum.superagentos.agent_check", report)
        let guide = try XCTUnwrap(sheet.window?.attachedSheet?.contentView)
        try snapshot("cli-guest-install", content: guide)
        try XCTUnwrap(control("executionTarget.setupDone", in: guide)).performClick(nil)
        try await reply("quorum.superagentos.machines", ["connected": true, "machines": [vm]])
        try await reply("quorum.superagentos.agent_check", report)
        try await tap("cli.grok")
        try snapshot("cli-workbench-guest", content: sheet)
        XCTAssertNil(app.threadGuest)
        try await tap("refresh")
        let second = ["id": "qa", "name": "QA", "network": "nat", "power": "running"]
        try await reply("quorum.superagentos.machines", ["connected": true, "machines": [vm, second]])
        try await reply("quorum.superagentos.agent_check", report)
        try await tap("machine.qa")
        XCTAssertEqual(control("executionTarget.use", in: sheet)?.isEnabled, false)
        try await reply("quorum.superagentos.agent_check", [
          "machine": "qa", "power": "running", "network": "nat", "agents": [["id": "codex", "ready": true]],
        ])
        XCTAssertNil(control("executionTarget.cli.grok", in: sheet))
        try await tap("cli.codex")
        try snapshot("cli-two-machines", content: sheet)
        try await tap("use")
        try await Task.sleep(for: .milliseconds(650))
        XCTAssertNil(window.attachedSheet)
        XCTAssertFalse(app.showConnection)
        XCTAssertEqual(app.threadGuest?.agent, "codex")
        XCTAssertEqual(app.threadGuest?.machine, "qa")
        XCTAssertEqual(app.harness, "disconnected")
        XCTAssertEqual(app.section, "Workspace")
        XCTAssertFalse(app.offersComposerSearch)
        XCTAssertFalse(methods.contains("connect.websearch.provider"))
        XCTAssertFalse(methods.contains("quorum.superagentos.start"))
        return
      }
      let exa = try XCTUnwrap(control("searchSetup.exa", in: sheet))
      let parallel = try XCTUnwrap(control("searchSetup.parallel", in: sheet))
      XCTAssertTrue(try XCTUnwrap(control("searchSetup.continue", in: sheet)).isEnabled)
      for provider in [exa, parallel] {
        provider.performClick(nil)
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertNil(control("searchSetup.continue", in: sheet))
        let save = try XCTUnwrap(control("searchSetup.saveKey", in: sheet))
        XCTAssertFalse(save.isEnabled)
        XCTAssertTrue(sheet.bounds.contains(save.convert(save.bounds, to: sheet)))
      }
      try snapshot("cli-search-key", content: sheet)
      try XCTUnwrap(control("searchSetup.skip", in: sheet)).performClick(nil)
      try await reply("connect.menu", ["title": "Select a model", "rows": [
        ["id": "local", "connector": "local", "description": "Ollama, LM Studio, MLX and other local servers"],
        ["id": "byok", "connector": "byok"], ["id": "plan", "connector": "plan-picker"],
      ]])
      XCTAssertEqual(app.harness, "workbench")
      XCTAssertNil(window.attachedSheet)
      XCTAssertEqual(string(app.webSearchStatus, "selected"), "auto")
      XCTAssertEqual(methods.filter { $0.hasPrefix("connect.websearch.") }, ["connect.websearch.status"])
      try snapshot("cli-sources")
      try await click("connect.websearch")
      try await reply("connect.websearch.status", [:])
      let reopened = try XCTUnwrap(window.attachedSheet?.contentView)
      try XCTUnwrap(control("searchSetup.exa", in: reopened)).performClick(nil)
      try await Task.sleep(for: .milliseconds(100))
      let confirm = try XCTUnwrap(control("searchSetup.continue", in: reopened))
      XCTAssertTrue(confirm.isEnabled)
      confirm.performClick(nil)
      try await reply("connect.websearch.provider", ["selected": "exa", "effective": "exa"])
      XCTAssertEqual(string(app.webSearchStatus, "effective"), "exa")
      XCTAssertNil(window.attachedSheet)
      XCTAssertFalse(methods.contains("connect.websearch.key"))
      app.providers = providers.enumerated().map { index, id in
        ["id": id, "name": id.capitalized, "key_supported": true, "curated": true,
         "category": index < 4 ? "Model Hosts" : "US Labs"]
      }
      try await click("connect.row.byok")
      try await reply("providers.catalog.refresh", ["status": "cached"])
      XCTAssertEqual(app.harness, "workbench")
      try snapshot("cli-providers")
      try await click("connect.back")
      XCTAssertNotNil(control("connect.row.byok", in: view))
      return
    }

    try await reply("connect.menu", menu())
    try snapshot("cli-clean")
    XCTAssertNotNil(control("connect.row.codex", in: view))
    XCTAssertNil(control("connect.cli.other", in: view))
    try await click("connect.row.acp:droid")
    try await reply("connect.acp.login.plan", [:])
    try await reply("connect.acp.install.plan", [:])
    try snapshot("cli-setup")
    XCTAssertEqual(control("executionTarget.superagentos", in: view)?.isEnabled, false)
    XCTAssertEqual(control("connect.use", in: view)?.isEnabled, false)
    try await click("connect.back")
    try await reply("connect.menu", menu(installed: [
      "antigravity", "acp:claude", "codex", "acp:droid", "acp:copilot", "acp:kiro", "acp:pi", "muse",
    ]))
    try snapshot("cli-installed")
    XCTAssertNotNil(control("connect.row.antigravity", in: view))
    XCTAssertNil(control("connect.row.acp:pi", in: view))
    XCTAssertNil(control("connect.row.acp:opencode", in: view))
    try await click("connect.cli.installed")
    XCTAssertNil(control("connect.row.antigravity", in: view))
    XCTAssertNotNil(control("connect.row.codex", in: view))
    try await click("connect.cli.other")
    XCTAssertNotNil(control("connect.row.acp:opencode", in: view))
    try await click("connect.row.codex")
    try snapshot("cli-direct")
    XCTAssertNotNil(control("connect.use", in: view))
    XCTAssertNil(app.threadGuest)
    try await click("executionTarget.superagentos")
    try await reply("quorum.superagentos.machines", [
      "connected": true, "machines": [["id": "test", "name": "Test", "network": "nat", "power": "running"]],
    ])
    XCTAssertNil(control("connect.use", in: view))
    XCTAssertEqual(control("executionTarget.use", in: view)?.isEnabled, false)
    try await reply("quorum.superagentos.agent_check", [
      "machine": "test", "power": "running", "network": "nat", "agents": [["id": "codex", "ready": true]],
    ])
    try snapshot("cli-guest")
    app.connected = true
    try await Task.sleep(for: .milliseconds(100))
    XCTAssertEqual(control("executionTarget.use", in: view)?.isEnabled, true)
    try await click("executionTarget.use")
    XCTAssertEqual(app.threadGuest?.machine, "test")
    XCTAssertEqual(app.threadGuest?.agent, "codex")
  }
}
