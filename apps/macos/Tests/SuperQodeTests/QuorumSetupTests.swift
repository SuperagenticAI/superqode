import XCTest
@testable import SuperQode

final class QuorumSetupTests: XCTestCase {
  func testQuorumExplainsApprovalWithMissingEvidenceWithoutHidingFailures() {
    let met = ["correctness": "MET", "scope_security": "MET", "verification": "MET"]
    var concern = met
    concern["verification"] = "CONCERN"
    concern["edge_cases"] = "CONCERN"
    let votes: [[String: Any]] = [
      ["member_id": "grok", "verdict": "APPROVE", "criteria": met],
      ["member_id": "antigravity", "verdict": "APPROVE", "criteria": concern]
    ]
    let stage: [String: Any] = [
      "kind": "build", "phase": "build", "status": "paused",
      "reviewers": ["grok", "antigravity"], "rounds": [["ballots": votes]]
    ]
    var run: [String: Any] = [
      "status": "paused", "stages": [stage],
      "reason": "Build debate stagnated (All mandatory criteria must be MET by every reviewer.)"
    ]
    XCTAssertEqual(QuorumReviewStatus.missingEvidence(run), ["antigravity"])
    XCTAssertTrue(QuorumReviewStatus.message(for: run).contains("Antigravity"))
    XCTAssertEqual(QuorumAgreementSummary.compute(from: run).votes.map(\.requirementsMet), [true, false])
    run["reason"] = "Candidate changed during review."
    XCTAssertEqual(QuorumReviewStatus.message(for: run), "Candidate changed during review.")
    run["stages"] = [stage.merging(["resolution": "needs_verification"]) { _, new in new }]
    XCTAssertEqual(QuorumReviewStatus.missingEvidence(run), ["antigravity"])
    run["evidence_stale"] = true
    XCTAssertTrue(QuorumReviewStatus.missingEvidence(run).isEmpty)
  }

  func testReviewOnlyLabelRequiresAnAgreedBuildAndNoTestStage() {
    let build = ["kind": "build", "phase": "build"]
    var run: [String: Any] = ["reviewed": true, "config": ["stages": [build]]]
    XCTAssertTrue(QuorumReviewStatus.reviewOnly(run))
    run["config"] = ["stages": [build, ["phase": "qa"]]]
    XCTAssertFalse(QuorumReviewStatus.reviewOnly(run))
    XCTAssertFalse(QuorumReviewStatus.reviewOnly(["reviewed": true]))
    XCTAssertTrue(QuorumReviewStatus.openRequirements([
      "correctness": "MET", "scope_security": "MET", "verification": "MET", "edge_cases": "CONCERN"
    ]).isEmpty)
  }

  func testModelResetKeepsReasoningWhenAgentsSwapRoles() {
    var options = QuorumAgentOptions()
    options.effort["grok"] = "medium"
    options.effort["codex"] = "xhigh"
    options.models["claude"] = "other-team-model"
    options.timeout = 300
    options.useDefaultModels(for: ["codex", "grok"])
    XCTAssertEqual(options.parameters(["grok", "codex"], guest: true), [
      "codex": ["reasoning_effort": "xhigh"], "grok": ["reasoning_effort": "medium"]
    ])
    XCTAssertEqual(options.models["claude"], "other-team-model")
    XCTAssertEqual(options.timeout, 300)
  }

  @MainActor func testInlineReasoningHasRoomInSmallTeamCards() {
    for id in ["codex", "grok", "antigravity", "claude", "local-ollama", "kimi"] {
      let picker = QuorumReasoningPicker(options: .constant(QuorumAgentOptions()), id: id, guest: true)
      let size = NSHostingView(rootView: picker).fittingSize
      if QuorumAgentOptions.efforts[id] != nil {
        XCTAssertGreaterThan(size.height, 16, id)
        XCTAssertLessThanOrEqual(size.width, 202, id)
      } else {
        XCTAssertEqual(size.height, 0, id)
      }
    }
  }

  func testCLIOptionsFollowSelectedTeamAndTarget() {
    var options = QuorumAgentOptions()
    let team = ["codex", "grok", "antigravity", "local-ollama"]
    XCTAssertEqual(options.parameters(team, guest: false), [:])
    XCTAssertEqual(options.parameters(team, guest: true), [
      "grok": ["model": "grok-4.7-build-fast", "reasoning_effort": "low"]
    ])
    let original = options.key(team, guest: true)
    options.effort["antigravity"] = "medium"
    options.models["codex"] = "  model-1 "
    options.effort["local-ollama"] = "high"
    XCTAssertNotEqual(options.key(team, guest: true), original)
    XCTAssertEqual(options.parameters(["codex", "antigravity", "local-ollama"], guest: true),
      ["codex": ["model": "model-1"], "antigravity": ["reasoning_effort": "medium"]])
    let before = options.key(team, guest: true)
    options.timeout = 900
    XCTAssertNotEqual(options.key(team, guest: true), before)
    options.effort["grok"] = ""
    options.models["grok"] = ""
    XCTAssertEqual(options.parameters(["grok"], guest: true), [:])
  }

  func testTemplateScope() {
    XCTAssertEqual(QuorumTemplate.plan.phases, ["plan"])
    XCTAssertEqual(QuorumTemplate.build.phases, ["build"])
    XCTAssertTrue(QuorumTemplate.planBuildTest.testsOnly)
    XCTAssertFalse(QuorumTemplate.standard.testsOnly)
    XCTAssertEqual(QuorumTemplate.release.phases, ["plan", "build", "verify", "release"])
    XCTAssertFalse(QuorumTemplate.release.testsOnly)
  }

  func testApprovalIsSeparateFromCriterionSupport() {
    let summary = QuorumTemplate.summary(["met_votes": 8, "expected_votes": 10,
      "whole_review_approvals": 1, "expected_reviewers": 2, "blocker_votes": 0])
    XCTAssertTrue(summary.contains("8/10 ratings met"))
    XCTAssertTrue(summary.contains("1/2 approved"))
    XCTAssertFalse(QuorumTemplate.summary([:]).contains("0 blockers"))
  }
}

import SwiftUI

extension QuorumSetupTests {
  @MainActor func testManualSetupUsesOnlyLocalDiscoveryAndPreview() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    app.project = ["id": UUID().uuidString, "path": "/sample/Checkout"]
    app.quorumDraft = "Prevent duplicate orders when checkout is retried."
    app.connected = true
    defer { app.connected = false }
    // SwiftPM test hosts omit the app asset catalog. Load the same marks for layout checks.
    let catalog = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
      .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    var marks = [NSImage]()
    for id in ["codex", "claude"] {
      let asset = try XCTUnwrap(BundledAgentIcons.assets[id])
      if NSImage(named: asset) == nil {
        let mark = try XCTUnwrap(NSImage(contentsOf: catalog.appendingPathComponent(asset + ".imageset/icon.svg")))
        mark.setName(asset)
        marks.append(mark)
      }
    }
    defer { for mark in marks { mark.setName(nil) } }
    let view = NSHostingView(rootView: QuorumWorkflowSheet().environmentObject(app).background(Color(nsColor: .windowBackgroundColor)))
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 760, height: 720),
                          styleMask: .borderless, backing: .buffered, defer: false)
    window.contentView = view
    window.isReleasedWhenClosed = false
    defer { window.close() }
    window.setFrameOrigin(NSPoint(x: -5000, y: -5000))
    window.makeKeyAndOrderFront(nil)
    var methods = [String]()
    var previewed = false
    for _ in 0..<80 {
      try await Task.sleep(for: .milliseconds(25))
      if engine.pendingRequestCount == 0 {
        if previewed { break }
        continue
      }
      for line in pipe.fileHandleForReading.availableData.split(separator: 10) {
        let req = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(line)) as? [String: Any])
        let method = try XCTUnwrap(req["method"] as? String)
        methods.append(method)
        let params = try XCTUnwrap(req["params"] as? [String: Any])
        let result: [String: Any]
        if method == "quorum.privacy" {
          XCTAssertNil(params["network"])
          result = ["network": "selected", "locked": false]
        } else if method == "quorum.routes" {
          result = ["seats": ["codex", "claude", "grok"].map { ["id": $0, "available": true, "family": $0 == "codex" ? "OpenAI" : $0 == "claude" ? "Anthropic" : "xAI"] as [String: Any] }]
        } else {
          XCTAssertEqual(method, "quorum.workflow.preview")
          XCTAssertEqual(params["builder"] as? String, "codex")
          XCTAssertEqual(params["reviewers"] as? [String], ["claude"])
          XCTAssertEqual(params["challenge"] as? Bool, true)
          result = ["plan_voters": ["codex","claude"], "minimum_calls": 13, "budget_sufficient": true, "base_commit": "06b659fc4d", "base_ref": "HEAD",
                    "checks_configured": true, "routes": [["id": "codex", "available": true]]]
          previewed = true
        }
        engine.receive(["id": try XCTUnwrap(req["id"]), "result": result])
      }
    }
    XCTAssertTrue(previewed, "Expected a local preview, saw \(methods)")
    if let path = ProcessInfo.processInfo.environment["QUORUM_SETUP_SNAPSHOT"] {
      try await Task.sleep(for: .milliseconds(250))
      view.layoutSubtreeIfNeeded()
      let bitmap = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
      view.cacheDisplay(in: view.bounds, to: bitmap)
      try bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }
  }
}

extension QuorumSetupTests {
  @MainActor func testMutualPlanReceipt() throws {
    let env = ProcessInfo.processInfo.environment
    let stage: [String: Any]
    if let receipt = env["QUORUM_PLAN_RECEIPT"] {
      let data = try Data(contentsOf: URL(fileURLWithPath: receipt))
      let state = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
      stage = try XCTUnwrap((state["stages"] as? [[String: Any]])?.first)
    } else {
      let ids = ["codex", "antigravity"]
      let votes = ids.map { ["member_id": $0, "verdict": "APPROVE", "criteria": ["correctness": "MET"]] as [String: Any] }
      let score = ["whole_review_approvals": 2, "expected_reviewers": 2, "met_votes": 10, "expected_votes": 10, "blocker_votes": 0]
      stage = ["rounds": [["plan_voters": ids, "consensus_reached": true, "ballots": votes, "scoring": score] as [String: Any]]]
    }
    let last = try XCTUnwrap((stage["rounds"] as? [[String: Any]])?.last)
    let voters = try XCTUnwrap(last["plan_voters"] as? [String])
    let ballots = try XCTUnwrap(last["ballots"] as? [[String: Any]])
    XCTAssertEqual(voters.count, 2)
    XCTAssertEqual(ballots.compactMap { $0["member_id"] as? String }, voters)
    let score = try XCTUnwrap(last["scoring"] as? [String: Any])
    XCTAssertTrue(QuorumTemplate.summary(score).contains("2/2 approved"))
    let catalog = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
      .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("resources/Assets.xcassets")
    var marks = [NSImage]()
    for id in voters {
      guard let asset = BundledAgentIcons.assets[id], NSImage(named: asset) == nil else { continue }
      for ext in ["svg", "png"] {
        if let mark = NSImage(contentsOf: catalog.appendingPathComponent(asset + ".imageset/icon." + ext)) {
          mark.setName(asset)
          marks.append(mark)
          break
        }
      }
    }
    defer { for mark in marks { mark.setName(nil) } }
    let view = NSHostingView(rootView: VStack(alignment: .leading, spacing: 12) {
      WorkflowRoundDetails(stage: stage)
    }.padding(22).frame(width: 600).background(Color(nsColor: .windowBackgroundColor)))
    view.setFrameSize(view.fittingSize)
    view.layoutSubtreeIfNeeded()
    XCTAssertGreaterThan(view.bounds.height, 100)
    if let receipt = env["QUORUM_PLAN_RECEIPT"], let destination = env["QUORUM_TRACE_SNAPSHOT"] {
      let data = try Data(contentsOf: URL(fileURLWithPath: receipt))
      let run = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
      let trace = NSHostingView(rootView: QuorumTraceDetail(run: run, showCalls: .constant(false), selectedStage: .constant("team"))
        .padding(22).frame(width: 740).background(Color(nsColor: .windowBackgroundColor)))
      trace.setFrameSize(trace.fittingSize)
      trace.layoutSubtreeIfNeeded()
      let bitmap = try XCTUnwrap(trace.bitmapImageRepForCachingDisplay(in: trace.bounds))
      trace.cacheDisplay(in: trace.bounds, to: bitmap)
      try bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: destination))
    }
    if let path = env["QUORUM_PLAN_SNAPSHOT"] {
      let bitmap = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
      view.cacheDisplay(in: view.bounds, to: bitmap)
      try bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }
  }
}

extension QuorumSetupTests {
  func testDraftComparisonRequiresTwoValidGrades() {
    func draft(_ name: String, _ missing: Bool) -> [String: Any] {
      var labels = Dictionary(uniqueKeysWithValues: QuorumTemplate.planCriteria.map { ($0, "MET") })
      if missing { labels["risk_mitigation"] = "CONCERN" }
      return ["member": name, "peer_grade": ["status": "valid", "criteria": labels] as [String: Any]]
    }
    XCTAssertNil(QuorumTemplate.draftComparison([draft("a", false)]))
    XCTAssertTrue(QuorumTemplate.draftComparison([draft("a", true), draft("b", false)])!.hasPrefix("B’s"))
    XCTAssertTrue(QuorumTemplate.draftComparison([draft("a", true), draft("b", true)])!.contains("same number"))
  }
}

extension QuorumSetupTests {
  @MainActor func testProjectDeskOpensWithOneReadOnlyRequest() async throws {
    let pipe = Pipe()
    let engine = Engine(input: pipe.fileHandleForWriting)
    defer { engine.stop() }
    let app = Workspace(engine: engine)
    app.project = ["id": "fixture", "path": "/sample/Checkout"]
    app.connected = true
    defer { app.connected = false }
    let view = NSHostingView(rootView: ProjectDesk().environmentObject(app)
      .background(Color(nsColor: .windowBackgroundColor)))
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 925, height: 690),
                          styleMask: .borderless, backing: .buffered, defer: false)
    window.contentView = view
    window.isReleasedWhenClosed = false
    defer { window.close() }
    window.setFrameOrigin(NSPoint(x: -5000, y: -5000))
    window.makeKeyAndOrderFront(nil)
    let rows: [[String: Any]] = [
      ["title": "Prevent duplicate orders on retry", "next": "Resolve the hold", "owner": "Codex",
       "kind": "quorum", "age_seconds": 180],
      ["title": "Update receipt layout", "next": "Review approval", "owner": "Factory",
       "kind": "factory", "age_seconds": 420],
      ["title": "Handle expired discount codes", "next": "Inspect patch before applying",
       "owner": "Claude", "kind": "quorum", "age_seconds": 1080],
    ]
    for _ in 0..<80 {
      if engine.pendingRequestCount > 0 { break }
      try await Task.sleep(for: .milliseconds(25))
    }
    guard engine.pendingRequestCount == 1 else { return XCTFail("Expected one inbox request") }
    let req = try XCTUnwrap(JSONSerialization.jsonObject(with: pipe.fileHandleForReading.availableData) as? [String: Any])
    XCTAssertEqual(req["method"] as? String, "desk.inbox")
    XCTAssertEqual((req["params"] as? [String: Any])?["project"] as? String, "fixture")
    engine.receive(["id": try XCTUnwrap(req["id"]), "result": ["items": rows]])
    try await Task.sleep(for: .milliseconds(280))
    XCTAssertEqual(engine.pendingRequestCount, 0)
    view.layoutSubtreeIfNeeded()
    if let path = ProcessInfo.processInfo.environment["DESK_SETUP_SNAPSHOT"] {
      let bitmap = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
      view.cacheDisplay(in: view.bounds, to: bitmap)
      try bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }
  }

  @MainActor func testExactModelNamingAndKimiDiscoveryPath() {
    let agents: [String: [String: Any]] = [
      "local-write-abc123": [
        "role": "lead",
        "engine": "ollama",
        "engine_label": "Ollama",
        "model": "qwen4:35b-a3b",
        "display_name": "qwen4:35b-a3b",
      ],
      "local-def456": [
        "role": "reviewer",
        "engine": "lmstudio",
        "engine_label": "LM Studio",
        "model": "qwen3.8-27b-mlx",
        "display_name": "qwen3.8-27b-mlx",
      ],
    ]
    XCTAssertEqual(agentFloorLabel("local-write-abc123", agents: agents), "Ollama · qwen4:35b-a3b")
    XCTAssertEqual(agentFloorLabel("local-def456", agents: agents), "LM Studio · qwen3.8-27b-mlx")
    XCTAssertEqual(agentDisplayName("qwen"), "Qwen Code")
    XCTAssertEqual(agentDisplayName("kimi"), "Kimi Code")

    let path = Engine.executablePath(runtime: URL(fileURLWithPath: "/tmp/runtime"), inherited: "/usr/bin:/bin")
    XCTAssertTrue(path.contains(".kimi-code/bin"))
    XCTAssertTrue(path.contains(".local/bin"))
  }

  @MainActor func testLocalModelNamingInDeliverablesAndSuperTrace() {
    let agents: [String: [String: Any]] = [
      "local-write-abc123": [
        "role": "lead",
        "engine_label": "Ollama",
        "model": "qwen4:35b-a3b",
      ],
      "local-def456": [
        "role": "reviewer",
        "engine_label": "LM Studio",
        "model": "qwen3.8-27b-mlx",
      ],
    ]
    let stage: [String: Any] = [
      "id": "build",
      "kind": "build",
      "status": "completed",
      "rounds": [[
        "round": 1,
        "verdict": "APPROVE",
        "reason": "Approved",
        "ballots": [[
          "member_id": "local-def456",
          "verdict": "APPROVE",
          "summary": "Clean patch",
        ]],
      ]],
    ]
    let view = NSHostingView(rootView: WorkflowRoundDetails(stage: stage, agents: agents).frame(width: 540))
    view.setFrameSize(view.fittingSize)
    view.layoutSubtreeIfNeeded()
    XCTAssertGreaterThan(view.bounds.height, 20)
  }
}
