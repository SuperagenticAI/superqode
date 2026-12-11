import Foundation
import Combine

@MainActor
final class SuperGaugeA2ALibrary: ObservableObject {
  @Published var endpoint = "https://a2a.superqode.dev" {
    didSet { if endpoint != oldValue { invalidate(); discovery = [:] } }
  }
  @Published private(set) var discovery: [String: Any] = [:]
  @Published private(set) var recordText = ""
  @Published private(set) var manifestText = ""
  @Published private(set) var recordName = "No record selected"
  @Published private(set) var manifestName = "No manifest selected"
  @Published private(set) var recordID = ""
  @Published private(set) var isExample = false
  @Published private(set) var recordValid = false
  @Published private(set) var busy = false
  @Published private(set) var error = ""
  @Published private(set) var response: [String: Any] = [:]
  @Published var candidateDigest = "" { didSet { if candidateDigest != oldValue { invalidate() } } }
  @Published var configDigest = "" { didSet { if configDigest != oldValue { invalidate() } } }
  private var generation = 0

  var supported: Bool { discovery["supported"] as? Bool == true }
  var operations: [String] { discovery["operations"] as? [String] ?? [] }
  var canAudit: Bool { !busy && recordValid && supported && operations.contains("audit-record") }
  var canExchange: Bool { !busy && recordValid && supported && operations.contains("exchange-record") }
  var result: [String: Any] { response["result"] as? [String: Any] ?? [:] }
  var checks: [String: String] { result["checks"] as? [String: String] ?? [:] }
  var findings: [String] {
    ["schemaErrors", "profileFailures", "bindingFailures"].flatMap { result[$0] as? [String] ?? [] }
  }
  var resultJSON: String {
    guard !result.isEmpty, let data = try? JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys]) else { return "" }
    return String(data: data, encoding: .utf8) ?? ""
  }
  var exchangedRecord: String { result["recordJson"] as? String ?? "" }
  var requiresRemoteConsent: Bool {
    guard let host = URL(string: endpoint.trimmingCharacters(in: .whitespacesAndNewlines))?.host?.lowercased() else { return true }
    return !(host == "localhost" || host == "127.0.0.1" || host == "::1" || host == "[::1]")
  }

  private func invalidate() {
    generation += 1
    busy = false
    response = [:]
    error = ""
  }

  private func request(_ engine: Engine, _ action: String, _ params: [String: Any]) async -> [String: Any]? {
    let token = generation
    busy = true
    error = ""
    defer { if token == generation { busy = false } }
    do {
      let value = try await engine.call("a2a.supergauge." + action, params, timeout: .seconds(40))
      guard token == generation else { return nil }
      guard let object = value as? [String: Any] else { throw EngineError(message: "The engine returned an invalid SuperGauge response.") }
      return object
    } catch {
      if token == generation { self.error = error.localizedDescription }
      return nil
    }
  }

  func discover(_ engine: Engine) async {
    guard !busy else { return }
    discovery = [:]
    response = [:]
    if let value = await request(engine, "discover", ["endpoint": endpoint]) { discovery = value }
  }

  func loadExample(_ engine: Engine) async {
    guard !busy else { return }
    invalidate()
    guard let value = await request(engine, "example", [:]),
          let record = value["recordText"] as? String, let manifest = value["manifestText"] as? String else { return }
    recordText = record; manifestText = manifest
    recordName = "Synthetic example"; manifestName = "Synthetic example manifest"; isExample = true
    await inspect(engine, resetBindings: true)
  }

  func importFile(_ url: URL, manifest: Bool, engine: Engine) async {
    guard !busy else { return }
    do {
      let handle = try FileHandle(forReadingFrom: url)
      defer { try? handle.close() }
      let data = try handle.read(upToCount: 262_145) ?? Data()
      guard data.count <= 262_144, let text = String(data: data, encoding: .utf8) else {
        throw EngineError(message: "Choose a UTF-8 JSON or YAML file no larger than 256 KB.")
      }
      invalidate()
      if manifest {
        manifestText = text; manifestName = url.lastPathComponent
      } else {
        recordText = text; recordName = url.lastPathComponent; isExample = false
        manifestText = ""; manifestName = "No manifest selected"
      }
      await inspect(engine, resetBindings: !manifest)
    } catch { self.error = error.localizedDescription }
  }

  func clearManifest(_ engine: Engine) async {
    guard !busy else { return }
    invalidate(); manifestText = ""; manifestName = "No manifest selected"
    await inspect(engine, resetBindings: false)
  }

  private func inspect(_ engine: Engine, resetBindings: Bool) async {
    recordValid = false
    if resetBindings { candidateDigest = ""; configDigest = ""; recordID = "" }
    guard let value = await request(engine, "inspect", ["recordText": recordText, "manifestText": manifestText]) else { return }
    recordID = value["recordID"] as? String ?? ""
    if resetBindings {
      candidateDigest = value["candidateDigest"] as? String ?? ""
      configDigest = value["configDigest"] as? String ?? ""
    }
    recordValid = true
  }

  func submit(_ operation: String, engine: Engine, allowRemote: Bool = false) async {
    guard (operation == "audit-record" && canAudit) || (operation == "exchange-record" && canExchange) else { return }
    response = [:]
    let params: [String: Any] = ["endpoint": endpoint, "recordText": recordText, "manifestText": manifestText,
      "candidateDigest": candidateDigest, "configDigest": configDigest, "allowRemote": allowRemote]
    if let value = await request(engine, operation, params) { response = value }
  }
}
