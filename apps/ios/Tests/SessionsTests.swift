import XCTest
@testable import SuperQodeCompanion

final class SessionsTests: XCTestCase {
  func testQuorumHistoryUsesRunIdentity() {
    let rows = ["first", "second"].map { RemoteRecord(raw: ["run_id": .string($0)]) }
    XCTAssertEqual(rows.map { $0.id }, ["first", "second"])
  }

  func testStreamedAnswerUsesAllDeltaTypesAndDeduplicatesFinalMessage() {
    func event(_ type: String, _ text: String) -> RemoteRecord {
      RemoteRecord(raw: ["type": .string("harness_event"), "data": .object([
        "event": .string(type), "payload": .object(["text": .string(text)])])])
    }
    XCTAssertEqual(RemoteRecord.assembledAnswer([event("delta", "One "), event("model_delta", "two"),
      event("message.delta", "."), event("message", "One two.")]), "One two.")
  }

  func testLatestTaskPerSharedProjectAndConversation() {
    let projects = ["a", "b"].map { RemoteRecord(raw: ["id": .string($0)]) }
    func turn(_ id: String, _ project: String, _ time: Double, _ status: String = "completed",
      kind: String = "task", archived: Bool = false) -> RemoteRecord {
      RemoteRecord(raw: ["project": .string(project), "conversation_id": .string("same"),
        "id": .string(id), "updated": .number(time), "kind": .string(kind),
        "status": .string(status), "archived": .bool(archived)])
    }
    let rows = [turn("older", "a", 1), turn("latest", "a", 2), turn("active", "b", 1, "running"),
      turn("done", "b", 3), turn("private", "c", 4), turn("evaluation", "a", 5, kind: "evaluation")]
    XCTAssertEqual(RemoteRecord.recentSessions(rows, projects: projects).map(\.id), ["active", "latest"])
    XCTAssertTrue(RemoteRecord.recentSessions([turn("hidden", "a", 8, archived: true)], projects: projects).isEmpty)
  }

  @MainActor func testWatchEnabledByDefaultForNewUsers() {
    let defaults = UserDefaults.standard
    let saved = (
      defaults.object(forKey: "watchSessionsV2"),
      defaults.object(forKey: "watchSendingV2"),
      defaults.object(forKey: "watchFactoriesV2")
    )
    defer {
      for (k, v) in [("watchSessionsV2", saved.0), ("watchSendingV2", saved.1), ("watchFactoriesV2", saved.2)] {
        if let v { defaults.set(v, forKey: k) } else { defaults.removeObject(forKey: k) }
      }
    }
    defaults.removeObject(forKey: "watchSessionsV2")
    defaults.removeObject(forKey: "watchSendingV2")
    defaults.removeObject(forKey: "watchFactoriesV2")
    let store = CompanionStore()
    XCTAssertTrue(store.watchEnabled)
    XCTAssertTrue(store.watchSending)
    XCTAssertTrue(store.watchFactories)
  }
}
