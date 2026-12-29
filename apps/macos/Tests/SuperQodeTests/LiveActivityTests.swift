import XCTest
@testable import SuperQode

final class LiveActivityTests: XCTestCase {
  private func event(_ name: String, _ payload: [String: Any]) -> [String: Any] {
    ["type": "harness_event", "data": ["event": name, "payload": payload]]
  }

  func testRuntimeArgumentShapesShowTheAction() {
    let examples: [([String: Any], String)] = [
      (["tool_name": "bash", "args": ["command": "uv run pytest -q tests/test_server.py"]], "uv run pytest -q tests/test_server.py"),
      (["title": "Run", "rawInput": ["cmd": ["/bin/zsh", "-lc", "git diff --stat"]]], "/bin/zsh -lc git diff --stat"),
      (["name": "exec_command", "arguments": "{\"cmd\":\"git status --short\"}"], "git status --short"),
      (["tool_name": "edit", "args": ["path": "Sources/App.swift"]], "edit · Sources/App.swift"),
      (["title": "Edit", "locations": [["path": "src/main.py", "line": 10]]], "Edit · src/main.py"),
      (["name": "apply_patch", "input": ["patch": "*** Begin Patch\n*** Update File: src/main.py\n*** End Patch"]], "apply_patch · src/main.py"),
    ]
    for (payload, expected) in examples {
      XCTAssertEqual(agentToolAction(payload), expected)
      XCTAssertEqual(currentAgentActivity([event("tool_call", payload)]), expected)
    }
  }

  func testCanonicalSparseUpdatesRetainCommandUntilCompletion() {
    var events = [event("tool.requested", ["toolCallId": "one", "title": "Run", "rawInput": ["command": "python -m unittest -v"]])]
    events.append(event("tool.completed", ["toolCallId": "one", "status": "in_progress", "rawInput": ["cwd": "/workspace"]]))
    XCTAssertEqual(currentAgentActivity(events), "python -m unittest -v")
    events.append(event("tool.completed", ["toolCallId": "one", "status": "completed"]))
    XCTAssertEqual(currentAgentActivity(events), "Finished · python -m unittest -v")
  }

  func testFinishingOneParallelToolKeepsTheOtherLive() {
    var events = [event("tool_call", ["tool_call_id": "first", "tool_name": "read", "args": ["path": "README.md"]]),
      event("tool_call", ["tool_call_id": "second", "tool_name": "bash", "args": ["command": "swift test"]])]
    events.append(event("tool_result", ["tool_call_id": "second", "success": false]))
    XCTAssertEqual(currentAgentActivity(events), "read · README.md")
    events.append(event("tool_result", ["tool_call_id": "first", "success": true]))
    XCTAssertEqual(currentAgentActivity(events), "Finished · read · README.md")
  }

  func testWebSearchNamesExaWhileTheCallIsStillRunning() {
    let call = event("tool_call", [
      "tool_name": "web_search",
      "arguments": ["query": "superqode docs"],
      "metadata": ["provider": "exa"],
    ])
    XCTAssertEqual(agentActivityTitle("tool_call", call["data"] as? [String: Any] ?? [:]), "Tool call")
    let payload = (call["data"] as? [String: Any])?["payload"] as? [String: Any] ?? [:]
    XCTAssertEqual(agentActivityTitle("tool_call", payload), "web_search · via Exa")
    XCTAssertEqual(currentAgentActivity([call]), "web_search · superqode docs · via Exa")
    XCTAssertEqual(latestWebSearchActivity([call]), "web_search · via Exa · superqode docs")
    let result = event("tool_result", [
      "tool_name": "web_search",
      "success": true,
      "metadata": ["provider": "exa", "query": "superqode docs"],
    ])
    XCTAssertEqual(
      currentAgentActivity([call, result]),
      "Finished · web_search · superqode docs · via Exa")
    XCTAssertEqual(latestWebSearchActivity([call, result]), "web_search · via Exa · superqode docs")
  }

  func testWebSearchAndExtractNameParallelAndShowInUseLine() {
    let call = event("tool_call", [
      "tool_name": "web_search",
      "arguments": ["query": "latest Python release notes"],
      "metadata": ["provider": "parallel"],
    ])
    let callPayload = (call["data"] as? [String: Any])?["payload"] as? [String: Any] ?? [:]
    XCTAssertEqual(agentActivityTitle("tool_call", callPayload), "web_search · via Parallel")
    XCTAssertEqual(
      currentAgentActivity([call]),
      "web_search · latest Python release notes · via Parallel")
    XCTAssertEqual(
      latestWebSearchActivity([call]),
      "web_search · via Parallel · latest Python release notes")

    let fetchPayload: [String: Any] = [
      "tool_name": "web_fetch",
      "metadata": ["extract_provider": "parallel"],
    ]
    XCTAssertEqual(toolResultTitle(fetchPayload), "web_fetch · via Parallel")

    let status: [String: Any] = [
      "effective": "parallel",
      "providers": [["id": "parallel", "key_set": true]],
    ]
    XCTAssertEqual(
      webSearchInUseLine(status, harnessID: "workbench"),
      "Web search uses your Parallel API key")
    XCTAssertTrue(webSearchProviderTagline("parallel").contains("multi-query"))
    XCTAssertTrue(webSearchProviderTagline("exa").contains("Semantic"))
    XCTAssertTrue(webSearchChoiceSummary("parallel").contains("Parallel"))
    XCTAssertEqual(
      webSearchKeyStatusLine(["needs_key": true, "key_set": true, "key_source": "app"]),
      "API key saved in macOS Keychain")
    XCTAssertEqual(
      webSearchKeyStatusLine(["needs_key": true, "key_set": true, "key_source": "PARALLEL_API_KEY"]),
      "Using PARALLEL_API_KEY from environment")
    XCTAssertEqual(
      webSearchKeyStatusLine(["needs_key": false, "key_set": false]),
      "Always ready · No API key needed")
    XCTAssertEqual(webSearchProviderLabel("zai"), "Z.AI")
    XCTAssertTrue(webSearchProviderTagline("zai").contains("General API"))
    XCTAssertEqual(
      toolResultTitle(["tool_name": "web_fetch", "metadata": ["extract_provider": "zai"]]),
      "web_fetch · via Z.AI")
    XCTAssertEqual(
      webSearchInUseLine(
        ["effective": "zai", "providers": [["id": "zai", "key_set": true]]],
        harnessID: "workbench"),
      "Web search uses your Z.AI API key")
  }

  func testPromptSearchFollowsEffectiveProviderAndHarnessTools() {
    let fallback = ["selected": "exa", "effective": "duckduckgo"]
    XCTAssertEqual(composerSearchLabel(fallback, plan: false), "Search · DuckDuckGo")
    XCTAssertEqual(composerSearchLabel(fallback, plan: true), "Search · DuckDuckGo · Off in Plan")
    XCTAssertEqual(composerSearchLabel(fallback, plan: false, chat: true), "Search · DuckDuckGo · Off in Chat")
    XCTAssertEqual(composerSearchLabel(["effective": "parallel"], plan: false), "Search · Parallel")
    XCTAssertEqual(composerSearchLabel([:], plan: false), "Web search")
    XCTAssertEqual(webSearchInUseLine(fallback, harnessID: "workbench"), "Web search uses DuckDuckGo")
    XCTAssertTrue(webSearchInUseLine(fallback, harnessID: "acp:claude").isEmpty)
    XCTAssertTrue(harnessUsesWebSearch("my-runner", harnesses: [["id": "my-runner", "supports_web_search": true]]))
    XCTAssertFalse(harnessUsesWebSearch("workbench", harnesses: [["id": "workbench", "supports_web_search": false]]))
    for id in ["core", "codegem", "pipy", "rlm"] {
      XCTAssertTrue(isSuperQodeHarness(id, harnesses: []))
      XCTAssertFalse(harnessUsesWebSearch(id))
    }
    for id in ["connection:codex", "acp:claude", "superagentos:grok", "remote:demo", "attach:my-agent"] {
      let rows: [[String: Any]] = [["id": id, "supports_web_search": true, "runtime": "builtin"]]
      XCTAssertFalse(isSuperQodeHarness(id, harnesses: rows))
      XCTAssertFalse(harnessUsesWebSearch(id, harnesses: rows))
    }
    XCTAssertFalse(harnessUsesWebSearch("agent", harnesses: [["id": "agent", "runtime": "ACP", "supports_web_search": true]]))
  }

  func testLongCommandsArePreservedAndThinkingDoesNotHidePendingWork() {
    let command = "python -m tests " + String(repeating: "--include src/long/path ", count: 30)
    let events = [event("tool_call", ["tool_call_id": "one", "args": ["command": command]]), event("model.thinking", ["text": "Working"])]
    XCTAssertEqual(currentAgentActivity(events), command)
    XCTAssertEqual(currentAgentActivity([event("model.thinking", [:])]), "Thinking…")
  }

  func testSystemOneReadsTheRecordedHTTPResultForTheTool() throws {
    let decision = try XCTUnwrap(SystemOneActivity(event: event("systemone.decision", [
      "tool": "read_file", "provider": "google", "mode": "shadow", "action": "allow",
      "evaluation": [
        "status": "success", "requested_model": "gemini-decision-1", "http_status": 200,
        "latency_ms": 241, "question_count": 6, "usage": ["input_tokens": 128],
        "request_id": "fixture-request",
      ],
    ])))
    XCTAssertEqual(decision.tool, "read_file")
    XCTAssertEqual(decision.provider, "Google")
    XCTAssertEqual(decision.model, "gemini-decision-1")
    XCTAssertEqual(decision.outcome, "HTTP 200")
    XCTAssertEqual(decision.recommendation, "Would allow")
    XCTAssertEqual(decision.telemetry, "241 ms · 6 questions · 128 input tokens")
    XCTAssertEqual(decision.requestID, "fixture-request")
  }

  func testSystemOneDistinguishesSkippedAndReplayedEvaluationsFromLiveResults() throws {
    let skipped = try XCTUnwrap(SystemOneActivity(event: event("systemone.decision", [
      "tool": "read_file", "skipped_client": true, "action": "ask", "message": "live_unavailable",
    ])))
    XCTAssertEqual(skipped.outcome, "Skipped")
    XCTAssertTrue(skipped.recommendation.isEmpty)
    let replay = try XCTUnwrap(SystemOneActivity(event: event("systemone.decision", [
      "evaluation": ["status": "success", "http_status": 200, "replayed": true],
    ])))
    XCTAssertEqual(replay.outcome, "Replay")
    XCTAssertNil(SystemOneActivity(event: event("tool.requested", [:])))
  }
}
