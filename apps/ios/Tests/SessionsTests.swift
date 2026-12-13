import XCTest
@testable import SuperQodeCompanion

final class SessionsTests: XCTestCase {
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
}
