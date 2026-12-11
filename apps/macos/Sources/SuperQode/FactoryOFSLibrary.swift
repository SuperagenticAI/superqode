import Foundation
import Combine

struct OFSDemoStage: Identifiable, Equatable {
  let id: String
  let title: String
  let worker: String
  let status: String
  let visits: Int
  init(_ value: [String: Any]) {
    id = string(value, "id"); title = string(value, "title")
    worker = string(value, "worker"); status = string(value, "status")
    visits = value["visits"] as? Int ?? 0
  }
}

@MainActor final class FactoryOFSLibrary: ObservableObject {
  @Published private(set) var payload: [String: Any] = [:]
  @Published private(set) var busy = false
  @Published private(set) var failure = ""
  private(set) var project = ""
  private var generation = UUID()
  var identity: String { string(payload, "id") }
  var run: [String: Any] { payload["run"] as? [String: Any] ?? [:] }
  var status: String { string(run, "status") }
  var stages: [OFSDemoStage] { (payload["pipeline"] as? [[String: Any]] ?? []).map(OFSDemoStage.init) }
  var gate: [String: Any] { run["waiting_gate"] as? [String: Any] ?? [:] }
  var canRun: Bool { !busy && !identity.isEmpty && status == "ready" }
  var canAnswer: Bool { !busy && status == "waiting_human" && !string(gate, "token").isEmpty }
  var completed: Bool { status == "completed" }
  var gateApproved: Bool {
    let answers = run["answers"] as? [String: Any] ?? [:]
    let scope = answers["scope"] as? [String: Any] ?? [:]
    let approval = scope["scope-approval"] as? [String: Any] ?? [:]
    return string(approval, "response") == "approved"
  }
  func enter(_ identity: String) {
    guard project != identity else { return }
    project = identity; generation = UUID(); payload = [:]; busy = false; failure = ""
  }
  func refresh(_ engine: Engine) async { await perform(engine, action: "get") }
  func create(_ engine: Engine) async { await perform(engine, action: "create") }
  func advance(_ engine: Engine) async { await perform(engine, action: "advance") }
  func answer(_ engine: Engine, response: String) async {
    guard canAnswer else { return }
    await perform(engine, action: "answer", values: ["token": string(gate, "token"), "response": response], continueAfter: true)
  }
  private func perform(_ engine: Engine, action: String, values: [String: Any] = [:], continueAfter: Bool = false) async {
    guard !project.isEmpty, !busy else { return }
    if action == "advance" && !canRun { return }
    let token = UUID(); generation = token
    let projectID = project; let demoID = identity
    busy = true; failure = ""
    defer { if generation == token && project == projectID { busy = false } }
    func current() -> Bool { project == projectID && generation == token && !Task.isCancelled }
    do {
      var params = values
      params["project"] = projectID
      if !demoID.isEmpty { params["demo"] = demoID }
      if action != "get" { params["confirmed"] = true }
      let result = try await engine.call("ofs.demo." + action, params) as? [String: Any] ?? [:]
      guard current() else { return }
      payload = result
      if continueAfter {
        let value = try await engine.call("ofs.demo.advance", ["project": projectID, "demo": identity, "confirmed": true]) as? [String: Any] ?? [:]
        guard current() else { return }; payload = value
      }
      for _ in 0..<300 {
        guard payload["operation_busy"] as? Bool == true else { break }
        try await Task.sleep(for: .milliseconds(200))
        guard current() else { return }
        let value = try await engine.call("ofs.demo.get", ["project": projectID, "demo": identity]) as? [String: Any] ?? [:]
        guard current() else { return }; payload = value
      }
      guard current() else { return }
      failure = string(payload, "operation_error")
      if payload["operation_busy"] as? Bool == true { failure = "The demo is still running. Refresh to reconnect." }
      if ["uncertain", "blocked"].contains(status) { failure = string(run, "error", "The demo paused. Create a fresh demo to try again.") }
    } catch {
      if current() { failure = error.localizedDescription }
    }
  }
}
