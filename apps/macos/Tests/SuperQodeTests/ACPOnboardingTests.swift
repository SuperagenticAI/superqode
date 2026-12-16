import XCTest

@testable import SuperQode

final class ACPOnboardingTests: XCTestCase {
  func testVerificationRequiresCurrentLaunchAndSuccessfulCheck() {
    let route: [String: Any] = ["digest": "current", "available": true]
    XCTAssertTrue(verifiedACPConnection(route: route, metadata: ["connected": true, "route_digest": "current"]))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: ["connected": true, "route_digest": "old"]))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: ["connected": false, "route_digest": "current"]))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: ["connected": true, "route_digest": "current", "last_check_error": "disconnected"]))
    XCTAssertFalse(verifiedACPConnection(route: [:], metadata: ["connected": true, "route_digest": ""]))
    XCTAssertFalse(verifiedACPConnection(route: ["digest": "current", "available": false], metadata: ["connected": true, "route_digest": "current"]))
  }

  func testAlreadyActiveACPConnectionEnablesUseByDefaultUnlessPolicyOrErrorRequiresCheck() {
    let route: [String: Any] = ["id": "acp:grok", "digest": "current", "available": true]
    XCTAssertTrue(
      acpConnectionAlreadyActive(
        route: route,
        metadata: [:],
        policy: .automatic,
        project: "proj-1",
        activeHarness: "acp:grok",
        disconnected: false,
        routeStatus: ["state": "connected"],
        activeProject: "proj-1"
      )
    )
    // Changing protocol policy or recording a check error requires re-checking.
    XCTAssertFalse(
      acpConnectionAlreadyActive(
        route: route,
        metadata: ["connected": false, "last_check_error": "Protocol selection changed."],
        policy: .v2,
        project: "proj-1",
        activeHarness: "acp:grok",
        disconnected: false,
        routeStatus: ["state": "check-required"],
        activeProject: "proj-1"
      )
    )
    // A disconnected or different harness does not bypass Check connection.
    XCTAssertFalse(
      acpConnectionAlreadyActive(
        route: route,
        metadata: [:],
        policy: .automatic,
        project: "proj-1",
        activeHarness: "acp:codex",
        disconnected: false,
        routeStatus: ["state": "connected"],
        activeProject: "proj-1"
      )
    )
    XCTAssertFalse(
      acpConnectionAlreadyActive(
        route: route,
        metadata: [:],
        policy: .automatic,
        project: "proj-1",
        activeHarness: "acp:grok",
        disconnected: true,
        routeStatus: ["state": "connected"],
        activeProject: "proj-1"
      )
    )
  }

  func testQuotaBadgeVendorRecognizesGrokCodexAndAntigravityRoutes() {
    XCTAssertEqual(quotaBadgeVendor(harness: "acp:grok", provider: "", routes: []), "grok")
    XCTAssertEqual(quotaBadgeVendor(harness: "grok", provider: "", routes: []), "grok")
    XCTAssertEqual(quotaBadgeVendor(harness: "connection:grok", provider: "", routes: []), "grok")
    XCTAssertEqual(quotaBadgeVendor(harness: "connection:grok-cli", provider: "", routes: []), "grok")
    XCTAssertEqual(quotaBadgeVendor(harness: "core", provider: "grok-cli", routes: []), "grok")
    XCTAssertEqual(
      quotaBadgeVendor(
        harness: "acp:x.ai",
        provider: "",
        routes: [["id": "acp:x.ai", "agent_id": "grok-build", "name": "Grok Build"]]
      ),
      "grok"
    )
    XCTAssertEqual(quotaBadgeVendor(harness: "acp:codex", provider: "", routes: []), "codex")
    XCTAssertEqual(quotaBadgeVendor(harness: "antigravity-acp", provider: "", routes: []), "antigravity")
    XCTAssertEqual(quotaBadgeVendor(harness: "core", provider: "openai", routes: []), "")
  }

  @MainActor func testTerminalExitCodesDistinguishSuccessfulAndFailedSignIn() async throws {
    let terminals = ProjectTerminals()
    for code: Int32 in [0, 7] {
      let id = UUID().uuidString
      terminals.start(id, path: NSTemporaryDirectory(), arguments: ["/bin/sh", "-c", "exit \(code)"])
      for _ in 0..<100 where terminals.running.contains(id) {
        try await Task.sleep(for: .milliseconds(20))
      }
      XCTAssertFalse(terminals.running.contains(id))
      XCTAssertEqual(terminals.exitCodes[id], code)
      terminals.stop(id)
    }
  }

  @MainActor func testInstalledCodexRunsInNativeTerminal() async throws {
    guard let binary = ProcessInfo.processInfo.environment["SUPERQODE_TEST_CODEX_BIN"] else {
      throw XCTSkip("Set SUPERQODE_TEST_CODEX_BIN to exercise the installed Codex CLI.")
    }
    let terminals = ProjectTerminals()
    let id = UUID().uuidString
    defer { terminals.stop(id) }
    terminals.start(id, path: NSTemporaryDirectory(), arguments: [binary, "plugin", "add", "--help"])
    for _ in 0..<200 where terminals.running.contains(id) {
      try await Task.sleep(for: .milliseconds(20))
    }
    XCTAssertEqual(terminals.exitCodes[id], 0)
    XCTAssertTrue(terminals.output(id).contains("codex plugin add"))

    terminals.start(id, path: NSTemporaryDirectory(), arguments: [binary, "--no-daemon", "--sandbox", "read-only", "-c", "check_for_update_on_startup=false"])
    let terminal = try XCTUnwrap(terminals.view(id))
    for _ in 0..<300 where !terminals.output(id).contains("OpenAI Codex") {
      try await Task.sleep(for: .milliseconds(20))
    }
    // Never send Return to a startup prompt such as a package update.
    guard terminals.output(id).contains("OpenAI Codex"),
      !terminals.output(id).localizedCaseInsensitiveContains("update available") else {
      XCTFail("Codex did not reach its interactive prompt")
      return
    }
    for character in "/model\r" {
      terminal.send(txt: String(character))
      try await Task.sleep(for: .milliseconds(80))
    }
    for _ in 0..<300 where !terminals.output(id).localizedCaseInsensitiveContains("select model") {
      try await Task.sleep(for: .milliseconds(20))
    }
    XCTAssertTrue(terminals.output(id).localizedCaseInsensitiveContains("select model"),
      String(terminals.output(id).suffix(1500)))
  }
}
