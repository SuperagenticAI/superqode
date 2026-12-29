import XCTest
@testable import SuperQodeCompanion

final class CompanionQuorumTests: XCTestCase {
  func testGuestReplyCarriesMachineAndCLI() throws {
    let job = RemoteRecord(raw: ["guest": .object([
      "machine": .string("dev"), "name": .string("Development"), "network_mode": .string("nat"), "agent": .string("codex")
    ])])
    let route = try XCTUnwrap(GuestDestination.from(job))
    XCTAssertEqual(route.name, "Development")
    var request: [String: JSONValue] = ["parent_id": .string("previous")]
    try route.add(to: &request, profile: "project:one")
    XCTAssertEqual(request.text("parent_id"), "previous")
    XCTAssertEqual(request.text("execution_target"), "superagentos")
    XCTAssertEqual(request.text("guest_agent"), "codex")
    XCTAssertEqual(request.object("superagentos"), ["machine": .string("dev"), "network_mode": .string("nat"), "auto_start": .bool(false)])
    XCTAssertEqual(request.text("profile"), "project:one")
    XCTAssertEqual(request.text("interaction_mode"), "code")
    XCTAssertThrowsError(try route.add(to: &request, profile: ""))
  }

  func testIncompleteGuestRouteCannotBecomeHostReply() throws {
    let partial = RemoteRecord(raw: ["request": .object(["harness": .string("superagentos:codex")])])
    let guest = try XCTUnwrap(GuestDestination.from(partial))
    var request: [String: JSONValue] = [:]
    XCTAssertThrowsError(try guest.add(to: &request, profile: "project:one"))
    XCTAssertTrue(request.isEmpty)
    XCTAssertNil(GuestDestination.from(RemoteRecord(raw: ["harness": .string("codex")])))
    XCTAssertFalse(GuestDestination(machine: "dev", network: "nat", agent: "other").complete)
    XCTAssertFalse(GuestDestination(machine: "dev", network: "unknown", agent: "codex").complete)
  }

  func testLastGuestProgressSurvivesOtherEvents() {
    func phase(_ name: String) -> RemoteRecord {
      RemoteRecord(raw: ["data": .object(["event": .string("superagentos.status"),
        "payload": .object(["phase": .string(name), "detail": .string(name + " in VM")])])])
    }
    let events = [phase("sync"), phase("run"), RemoteRecord(raw: [:])]
    XCTAssertEqual(GuestDestination.progress(events), "run in VM")
    XCTAssertEqual(activityEventSummary(events[1]).subtitle, "run in VM")
  }

  func testGuestDraftRoundTripAndLegacyDecode() throws {
    var draft = LocalDraft(project: "p", parent: nil)
    let legacy = try JSONEncoder().encode(draft)
    XCTAssertNil(try JSONDecoder().decode(LocalDraft.self, from: legacy).guest)
    draft.guest = GuestDestination(machine: "dev", network: "offline", agent: "grok")
    XCTAssertEqual(try JSONDecoder().decode(LocalDraft.self, from: JSONEncoder().encode(draft)).guest, draft.guest)
  }

  func testWorkflowStatusAndSummary() {
    let data: [String: JSONValue] = [
      "status": .string("running"), "stage_count": .number(2), "agreement": .number(0.75),
      "stages": .array([.object(["id": .string("plan"), "rounds": .number(2)])])
    ]
    let state = WorkflowState(data: data)
    XCTAssertEqual(state.title, "Running")
    XCTAssertTrue(state.summary.contains("1/2 stages · 2 rounds · 75%"))
    XCTAssertEqual(WorkflowState(data: ["status": .string("cancelled")]).title, "Stopped")
    XCTAssertEqual(WorkflowState(data: ["status": .string("completed")]).title, "Completed")
    XCTAssertEqual(WorkflowState(data: ["has_gate": .bool(true)]).title, "Needs Approval")
  }

  func testResumeRequiresFullCurrentGate() {
    var data: [String: JSONValue] = ["status": .string("paused"),
      "pending_human_gate": .object(["stage_id": .string("build")])]
    XCTAssertFalse(WorkflowState(data: data).canResume)
    data["pending_human_gate"] = .object(["stage_id": .string("build"), "gate_digest": .string("stage-1")])
    XCTAssertTrue(WorkflowState(data: data).canResume)
    for flag in ["running", "evidence_stale", "truncated"] {
      XCTAssertFalse(WorkflowState(data: data.merging([flag: .bool(true)]) { _, new in new }).canResume)
    }
  }

  func testApplyRequiresReviewedDiffAndDigest() {
    var data: [String: JSONValue] = ["status": .string("completed"), "can_apply": .bool(true)]
    XCTAssertEqual(WorkflowState(data: data).title, "Ready to Apply")
    XCTAssertFalse(WorkflowState(data: data).canApply)
    data["candidate_digest"] = .string("candidate")
    XCTAssertFalse(WorkflowState(data: data).canApply)
    data["diff"] = .string("+change")
    XCTAssertTrue(WorkflowState(data: data).canApply)
    for flag in ["running", "evidence_stale", "truncated", "applied", "apply_pending"] {
      XCTAssertFalse(WorkflowState(data: data.merging([flag: .bool(true)]) { _, new in new }).canApply)
    }
  }
}
