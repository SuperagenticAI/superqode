import XCTest

@testable import SuperQode

final class ACPProtocolTests: XCTestCase {
  @MainActor private func workspace(_ defaults: UserDefaults) -> Workspace {
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: defaults)
    app.project = ["id": "project-a", "path": "/tmp/project-a"]
    app.harness = "acp:claude"
    app.harnesses = [["id": "acp:claude", "desktop_kind": "acp", "available": true, "digest": "route"]]
    app.connected = true
    return app
  }

  @MainActor func testDefaultAndPersistenceAreScopedToProjectAndAgent() {
    let suite = "ACPProtocolTests." + UUID().uuidString
    let defaults = UserDefaults(suiteName: suite)!
    defer { defaults.removePersistentDomain(forName: suite) }
    let app = workspace(defaults)
    XCTAssertEqual(app.acpProtocolPolicy, .automatic)
    app.connectionMetadata[app.harness] = ["connected": true, "route_digest": "route", "protocol_policy": "auto"]
    app.acpProtocolPolicy = .v2
    XCTAssertEqual(app.acpProtocolPolicy, .v2)
    XCTAssertEqual(app.connectionMetadata[app.harness]?["connected"] as? Bool, false)
    XCTAssertEqual(app.acpPolicy(for: "acp:codex"), .automatic)
    XCTAssertEqual(app.acpPolicy(for: "acp:claude", project: "project-b"), .automatic)
    let restored = workspace(defaults)
    XCTAssertEqual(restored.acpProtocolPolicy, .v2)
    restored.project = ["id": "project-b"]
    XCTAssertEqual(restored.acpProtocolPolicy, .automatic)
    XCTAssertEqual(app.engine.pendingRequestCount, 0, "Saving a protocol must not send a model prompt")
  }

  @MainActor func testActiveSessionCannotChangeProtocol() {
    let suite = "ACPProtocolTests." + UUID().uuidString
    let defaults = UserDefaults(suiteName: suite)!
    defer { defaults.removePersistentDomain(forName: suite) }
    let app = workspace(defaults)
    app.jobs = [["id": "run", "project": "project-a", "kind": "task", "status": "running"]]
    app.acpProtocolPolicy = .v1
    XCTAssertEqual(app.acpProtocolPolicy, .automatic)
    XCTAssertTrue(app.notice.contains("active agent session"))
  }

  func testConnectionCheckMustMatchTheSelectedPolicy() {
    let route: [String: Any] = ["available": true, "digest": "route"]
    let checked: [String: Any] = ["connected": true, "route_digest": "route", "protocol_policy": "auto", "project_id": "a"]
    XCTAssertTrue(verifiedACPConnection(route: route, metadata: checked, policy: .automatic))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: checked, policy: .v1))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: checked, policy: .v2))
    XCTAssertTrue(verifiedACPConnection(route: route, metadata: checked, policy: .automatic, project: "a"))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: checked, policy: .automatic, project: "b"))
    XCTAssertFalse(verifiedACPConnection(route: route, metadata: ["connected": true, "route_digest": "route"], policy: .automatic))
  }

  func testBadgeUsesNegotiationAndExplainsFallback() {
    let requestedOnly = ACPProtocolStatus(["protocol_policy": "v2", "requested_protocol_version": 2])
    XCTAssertNil(requestedOnly.negotiated)
    XCTAssertEqual(requestedOnly.label, "ACP · Not checked")
    let actual = ACPProtocolStatus(["protocol_policy": "auto", "requested_protocol_version": 2,
      "negotiated_protocol_version": 1, "fallback": true, "fallback_reason": "Agent selected ACP v1."])
    XCTAssertEqual(actual.label, "ACP v1 · Fallback")
    XCTAssertEqual(actual.requested, 2)
    XCTAssertEqual(actual.negotiated, 1)
    XCTAssertEqual(actual.reason, "Agent selected ACP v1.")
    XCTAssertEqual(ACPProtocolStatus(["negotiated_protocol_version": 2]).label, "ACP v2 · Preview")
    XCTAssertNil(ACPProtocolStatus(["negotiated_protocol_version": 3]).negotiated)
    XCTAssertEqual(ACPProtocolPolicy.recorded(in: ["protocol_version": 2]), .automatic)
  }

  func testSavedReplayDeltasAreExcludedFromTheTranscript() {
    func event(_ name: String, text: String = "") -> [String: Any] {
      ["type": "harness_event", "data": ["event": name, "payload": ["text": text]]]
    }
    let rows = conversationEvents([
      event("delta", text: "Earlier answer"),
      event("acp_session"),
      event("delta", text: "Current answer"),
    ], includeDetails: false)
    let output = rows.filter { string($0, "type") == "output" }
    XCTAssertEqual(output.compactMap { ($0["data"] as? [String: Any])?["text"] as? String },
      ["Current answer"])
  }

  func testResponseCopyKeepsProgressAndFinalReplyInSeparateParagraphs() {
    let events: [[String: Any]] = [
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "I’ll edit the file."]]],
      ["type": "approval", "data": ["request_id": "edit"]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "`example.py`"]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": " now prints 15."]]],
    ]
    XCTAssertEqual(RunStats.responseText(events), "I’ll edit the file.\n\n`example.py` now prints 15.")
  }

  func testResponseCopyShowsTheFileEditBetweenTheProgressAndTheReply() {
    let events: [[String: Any]] = [
      ["type": "harness_event", "data": ["event": "acp_session"]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "The example calls multiply."]]],
      ["type": "harness_event", "data": ["event": "tool_update", "payload": [
        "toolCallId": "edit-1",
        "content": [[
          "type": "diff", "path": "/tmp/additional_program.py",
          "oldText": "result = calculate_advanced(10, 5, 'multiply')",
          "newText": "result = calculate_advanced(10, 5, 'add')",
        ]],
      ]]],
      ["type": "harness_event", "data": ["event": "tool_update", "payload": [
        "toolCallId": "edit-1", "status": "completed",
        "content": [[
          "type": "diff", "path": "/tmp/additional_program.py",
          "oldText": "result = calculate_advanced(10, 5, 'multiply')",
          "newText": "result = calculate_advanced(10, 5, 'add')",
        ]],
      ]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "`additional_program.py` now calls `add`."]]],
    ]
    let text = RunStats.responseText(events)
    XCTAssertTrue(text.hasPrefix("The example calls multiply.\n\n```diff\n"))
    XCTAssertTrue(text.contains("- result = calculate_advanced(10, 5, 'multiply')"))
    XCTAssertTrue(text.contains("+ result = calculate_advanced(10, 5, 'add')"))
    XCTAssertTrue(text.hasSuffix("\n\n`additional_program.py` now calls `add`."))
    XCTAssertEqual(text.components(separatedBy: "```diff").count, 2)
  }

  func testRunStatsFormatsCachedPromptTokensAndTooltip() {
    let stats = RunStats(
      sent: Date(timeIntervalSince1970: 1_700_000_000),
      finished: Date(timeIntervalSince1970: 1_700_000_012),
      model: "glm-5.3",
      usage: [
        "tokens_in": 12400,
        "tokens_out": 840,
        "tokens_cached": 9672,
      ],
      status: "completed",
      response: "done"
    )
    XCTAssertEqual(stats.tokensCached, 9672)
    XCTAssertTrue(stats.summaryParts.contains("12.4k in (78% cached) / 840 out"))
    XCTAssertTrue(stats.helpText.contains("Prompt cache hit:"))
    XCTAssertTrue(stats.helpText.contains("78%"))
  }

  @MainActor func testOnlyPendingPermissionsAppearOutsideActivity() {
    let suite = "ACPProtocolTests." + UUID().uuidString
    let defaults = UserDefaults(suiteName: suite)!
    defer { defaults.removePersistentDomain(forName: suite) }
    let app = workspace(defaults)
    let approval = ["type": "approval", "data": ["request_id": "first"]] as [String: Any]
    app.events = [approval]
    app.detail = ["status": "needs_approval"]
    XCTAssertEqual(app.pendingApprovalRequestID, "first")

    app.detail = ["status": "running"]
    XCTAssertNil(app.pendingApprovalRequestID)
    app.events.append(["type": "answer", "data": ["text": "Final answer"]])
    app.detail = ["status": "completed"]
    XCTAssertNil(app.pendingApprovalRequestID)
    let rows = conversationEvents(app.events, includeDetails: false)
    XCTAssertEqual(rows.map { string($0, "type") }, ["output", "activity_group"])
    let detail = rows.last?["data"] as? [String: Any]
    let activity = detail?["events"] as? [[String: Any]]
    XCTAssertEqual(activity?.map { string($0, "type") }, ["approval"])

    let leak = "command\":\"git status\",\"working_dir\":\"/tmp/repo\"}}<ctrl4>"
    let fragment = "\":\"read_file\",\"arguments\":{\"path\":\"/tmp/README.md\"}"
    let prose = "## What this repo is\n\nA small demo."
    let mixed: [[String: Any]] = [
      ["type": "answer", "data": ["text": leak]],
      ["type": "harness_event", "data": ["event": "thinking", "payload": ["text": "Looking around"]]],
      ["type": "harness_event", "data": ["event": "tool_call", "payload": [
        "tool_name": "bash", "arguments": ["command": "git status"],
      ]]],
      ["type": "answer", "data": ["text": fragment]],
      ["type": "answer", "data": ["text": prose]],
    ]
    let cleaned = conversationEvents(mixed, includeDetails: false)
    let output = cleaned.filter { string($0, "type") == "output" }
    XCTAssertEqual(output.compactMap { ($0["data"] as? [String: Any])?["text"] as? String }, [prose])
    // Token-by-token streamed JSON tool-call fragments must be dropped when coalesced.
    let streamedLeak: [[String: Any]] = [
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "{"]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "\"path\""]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": ": "]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "\"README.md\""]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": "}"]]],
      ["type": "harness_event", "data": ["event": "tool_call", "payload": ["tool_name": "read_file"]]],
      ["type": "harness_event", "data": ["event": "delta", "payload": ["text": prose]]],
    ]
    let streamedClean = conversationEvents(streamedLeak, includeDetails: false)
    let streamedOut = streamedClean.filter { string($0, "type") == "output" }
    XCTAssertEqual(streamedOut.compactMap { ($0["data"] as? [String: Any])?["text"] as? String }, [prose])
    let activityRows = (cleaned.last?["data"] as? [String: Any])?["events"] as? [[String: Any]] ?? []
    let shown = presentedActivityEvents(activityRows)
    XCTAssertEqual(shown.toolCalls, 1)
    XCTAssertEqual(shown.thinking, 1)
    XCTAssertEqual(shown.rows.count, 1)
    XCTAssertEqual(string(shown.rows[0]["data"] as? [String: Any] ?? [:], "event"), "tool_call")

    app.events.append(["type": "approval", "data": ["request_id": "second"]])
    app.detail = ["status": "needs_approval"]
    XCTAssertEqual(app.pendingApprovalRequestID, "second")
  }

  func testRetainRunEventsKeepsTheReplyWhenTokenEventsExceedTheWindow() {
    func delta(_ text: String) -> [String: Any] {
      ["type": "harness_event", "data": ["event": "model_delta", "payload": ["text": text]]]
    }
    func thinking(_ text: String) -> [String: Any] {
      ["type": "harness_event", "data": ["event": "thinking", "payload": ["text": text]]]
    }
    let prose = "I'll research what people are saying. "
    var streamed: [[String: Any]] = []
    for word in prose.split(separator: " ") { streamed.append(delta(String(word) + " ")) }
    streamed.append(thinking("reading the spec"))
    streamed.append(thinking("checking the posts"))
    let ending = "Factory Studio already covers versioned FactorySpecs."
    streamed.append(delta(ending))
    let noise = (0..<2000).map { _ in delta("x") }
    let flooded = streamed + noise
    let retained = retainRunEvents(flooded, limit: 1200)
    XCTAssertFalse(retained.replyTruncated)
    XCTAssertLessThanOrEqual(retained.events.count, 3)
    let text = RunStats.responseText(retained.events)
    XCTAssertTrue(text.hasPrefix("I'll research"))
    XCTAssertTrue(text.contains(ending))
    XCTAssertEqual(text.filter { $0 == "x" }.count, 2000)
    let shown = presentedActivityEvents(retained.events)
    XCTAssertEqual(shown.thinking, 2)

    var bounded: [[String: Any]] = [delta("START ")]
    for index in 0..<10 {
      bounded.append(["type": "checkpoint", "data": ["id": index]])
      bounded.append(thinking("note \(index)"))
    }
    bounded.append(delta("END"))
    let trimmed = retainRunEvents(bounded, limit: 12)
    XCTAssertFalse(trimmed.replyTruncated)
    let trimmedText = RunStats.responseText(trimmed.events)
    XCTAssertTrue(trimmedText.contains("START"))
    XCTAssertTrue(trimmedText.contains("END"))
    XCTAssertLessThanOrEqual(trimmed.events.count, 12)
  }

  @MainActor func testForegroundIdleKeepsBackgroundSessionAndDraft() {
    let suite = "ACPProtocolTests." + UUID().uuidString
    let defaults = UserDefaults(suiteName: suite)!
    defer { defaults.removePersistentDomain(forName: suite) }
    let app = workspace(defaults)
    app.selectedJob = "run"
    app.detail = ["kind": "task", "status": "running", "request": ["harness": app.harness]]
    app.events = [
      ["type": "harness_event", "data": ["event": "acp_session", "payload": ["session_id": "root", "negotiated_protocol_version": 2]]],
      ["type": "harness_event", "data": ["event": "acp_update", "payload": ["sessionId": "root",
        "update": ["sessionUpdate": "state_update", "state": "idle", "background": [["type": "tool_call", "toolCallId": "task"]]]]]]
    ]
    app.draft = "Keep my next message"
    XCTAssertTrue(app.active)
    XCTAssertTrue(app.acpForegroundIdle)
    XCTAssertFalse(app.showsWorking)
    XCTAssertFalse(app.canSubmitDraft)
    app.send(continueSession: true)
    XCTAssertEqual(app.draft, "Keep my next message")
    XCTAssertTrue(app.notice.contains("Background work"))
    let snapshot = ACPActivitySnapshot(app.events)
    XCTAssertEqual(snapshot.root, "root")
    XCTAssertEqual(snapshot.summary, "Response finished · 1 background task running")
    app.detail["status"] = "completed"
    app.acpProtocolPolicy = .v1
    XCTAssertTrue(app.acpProtocolWillSwitch)
  }
}
