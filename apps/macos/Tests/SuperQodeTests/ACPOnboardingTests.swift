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

    terminals.start(id, path: NSTemporaryDirectory(), arguments: [binary, "--no-daemon", "--sandbox", "read-only"])
    let terminal = try XCTUnwrap(terminals.view(id))
    for _ in 0..<300 where !terminals.output(id).contains("OpenAI Codex") {
      try await Task.sleep(for: .milliseconds(20))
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
