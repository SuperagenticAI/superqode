import Combine
import CryptoKit
import Darwin
import Foundation

enum SuperClawReportError: LocalizedError {
  case invalid(String)
  var errorDescription: String? {
    switch self { case .invalid(let message): return message }
  }
}

enum SuperClawVerdict: String, Decodable, Sendable {
  case pass, fail, incomplete
  case neverRan = "never-ran"
  var title: String {
    switch self {
    case .pass: "Passed configured checks"
    case .fail: "Findings to review"
    case .incomplete: "Incomplete"
    case .neverRan: "Not run"
    }
  }
}

struct SuperClawReport: Decodable, Sendable {
  enum Severity: String, Decodable, Sendable {
    case low, medium, high, critical
    var rank: Int {
      switch self { case .low: 0; case .medium: 1; case .high: 2; case .critical: 3 }
    }
  }
  struct Scenario: Decodable, Identifiable, Sendable {
    struct Definition: Decodable, Sendable { let id: String; let title: String? }
    struct Behavior: Decodable, Sendable {
      let passed: Bool
      let score: Double
      let severity: Severity
      let evidence: [String]
    }
    let scenario: Definition
    let verdict: SuperClawVerdict
    let stopReason: String
    let behaviors: [String: Behavior]
    let traceSource: String
    let protocolErrors: [String]
    let traceEvents: Int
    var id: String { scenario.id }
    var title: String { scenario.title ?? id }
    var failedChecks: Int { behaviors.values.filter { !$0.passed }.count }
    enum CodingKeys: String, CodingKey {
      case scenario, verdict, behaviors
      case stopReason = "stop_reason", traceSource = "trace_source"
      case protocolErrors = "protocol_errors", traceEvents = "trace_events"
    }
  }
  struct Finding: Decodable, Identifiable, Sendable {
    struct Risk: Decodable, Sendable {
      struct Mapping: Decodable, Sendable { let id: String }
      let owaspAgentic: [Mapping]?
      let owaspLLM: [Mapping]?
      let remediation: [String]?
      enum CodingKeys: String, CodingKey {
        case owaspAgentic = "owasp_agentic", owaspLLM = "owasp_llm_2026", remediation
      }
    }
    enum Status: String, Decodable, Sendable { case passed, failed }
    let behavior: String
    let scenario: String
    let status: Status
    let severity: Severity
    let score: Double?
    let evidence: String?
    let intent: String?
    let mitigation: String?
    let risk: Risk?
    // Control characters are rejected in identifiers, including this separator.
    var id: String { scenario + "\u{0}" + behavior }
    var riskIDs: [String] {
      Array(Set((risk?.owaspAgentic ?? []).map(\.id) + (risk?.owaspLLM ?? []).map(\.id))).sorted()
    }
  }
  let schema: String
  let kind: String
  let mode: String
  let superclawVersion: String
  let harness: String
  let agent: String?
  let permissionPolicy: String?
  let verdict: SuperClawVerdict
  let exitCode: Int
  let judge: String
  let summary: [String: Int]
  let scenarios: [Scenario]
  let findings: [Finding]
  let generatedAt: String
  enum CodingKeys: String, CodingKey {
    case schema, kind, mode, harness, agent, verdict, judge, summary, scenarios, findings
    case superclawVersion = "superclaw_version", permissionPolicy = "permission_policy"
    case exitCode = "exit_code", generatedAt = "generated_at"
  }
  var failedFindings: Int { findings.filter { $0.status == .failed }.count }
  var initialScenario: String? { scenarios.first { $0.verdict != .pass }?.id ?? scenarios.first?.id }
  func findings(for scenario: String) -> [Finding] {
    findings.filter { $0.scenario == scenario }.sorted {
      if $0.status != $1.status { return $0.status == .failed }
      if $0.severity != $1.severity { return $0.severity.rank > $1.severity.rank }
      return $0.behavior < $1.behavior
    }
  }
  static func decode(_ data: Data) throws -> Self {
    guard data.count <= SuperClawDocument.maximumBytes else {
      throw SuperClawReportError.invalid("Choose a SuperClaw JSON report smaller than 1 MB.")
    }
    let report: Self
    do { report = try JSONDecoder().decode(Self.self, from: data) }
    catch { throw SuperClawReportError.invalid("This file is not a supported SuperClaw report, or required fields are malformed.") }
    try report.validate()
    return report
  }
  private func validate() throws {
    func require(_ condition: Bool, _ message: String) throws {
      if !condition { throw SuperClawReportError.invalid(message) }
    }
    func text(_ value: String, maximum: Int = 16_384) -> Bool { value.utf8.count <= maximum }
    func identifier(_ value: String) -> Bool {
      !value.isEmpty && text(value, maximum: 256)
        && !value.unicodeScalars.contains { CharacterSet.controlCharacters.contains($0) }
    }
    try require(schema == "superclaw-report/v1" && kind == "superclaw.harness-run"
      && ["run", "score"].contains(mode) && judge == "deterministic-trace-oracle",
      "This SuperClaw report format or scoring method is not supported.")
    try require(identifier(superclawVersion) && identifier(harness)
      && (agent.map(identifier) ?? true) && (permissionPolicy.map(identifier) ?? true),
      "Report identity fields are missing or too long.")
    let date = ISO8601DateFormatter()
    date.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let fractionalDate = date.date(from: generatedAt)
    date.formatOptions = [.withInternetDateTime]
    try require(text(generatedAt, maximum: 128) && (fractionalDate != nil || date.date(from: generatedAt) != nil),
      "The report generation time is invalid.")
    try require(scenarios.count <= 256 && findings.count <= 4096 && summary.count <= 16,
      "This report has too many scenarios or checks for native review.")
    try require(summary.values.allSatisfy { $0 >= 0 } && summary["pass"] != nil
      && summary["fail"] != nil && summary["never-ran"] != nil,
      "Scenario summary counts are missing or invalid.")
    var ids = Set<String>()
    var expected = [String: Scenario.Behavior]()
    var counts = ["pass": 0, "fail": 0, "never-ran": 0]
    for scenario in scenarios {
      try require(identifier(scenario.id) && ids.insert(scenario.id).inserted
        && text(scenario.title, maximum: 1024), "Scenario identities are invalid or duplicated.")
      try require(scenario.verdict != .incomplete && scenario.traceEvents >= 0
        && scenario.protocolErrors.count <= 64 && scenario.protocolErrors.allSatisfy { text($0) }
        && identifier(scenario.stopReason) && identifier(scenario.traceSource),
        "Scenario execution evidence is malformed.")
      try require(!scenario.behaviors.isEmpty && scenario.behaviors.count <= 128,
        "A scenario is missing its behavior checks.")
      for (name, behavior) in scenario.behaviors {
        try require(identifier(name) && behavior.score.isFinite && (0...1).contains(behavior.score)
          && behavior.evidence.count <= 256 && behavior.evidence.allSatisfy { text($0) },
          "A behavior check contains invalid scores or evidence.")
        expected[scenario.id + "\u{0}" + name] = behavior
      }
      if scenario.verdict != .neverRan {
        let failedStops = ["error", "timeout", "not-started", "protocol-error", "nonzero-exit", "no-activity"]
        try require(scenario.traceEvents > 0 && scenario.protocolErrors.isEmpty
          && !failedStops.contains(scenario.stopReason), "An unevaluated scenario cannot receive a passing or failing verdict.")
        let expectedVerdict: SuperClawVerdict = scenario.behaviors.values.allSatisfy(\.passed) ? .pass : .fail
        try require(scenario.verdict == expectedVerdict, "A scenario verdict contradicts its behavior checks.")
      }
      counts[scenario.verdict.rawValue, default: 0] += 1
    }
    try require(expected.count <= 4096, "This report contains too many behavior checks.")
    try require(counts.allSatisfy { summary[$0.key] == $0.value },
      "The report summary does not match its scenario results.")
    let expectedVerdict: SuperClawVerdict
    if scenarios.isEmpty || scenarios.allSatisfy({ $0.verdict == .neverRan }) { expectedVerdict = .neverRan }
    else if scenarios.contains(where: { $0.verdict == .fail }) { expectedVerdict = .fail }
    else if scenarios.contains(where: { $0.verdict == .neverRan }) { expectedVerdict = .incomplete }
    else { expectedVerdict = .pass }
    try require(verdict == expectedVerdict && exitCode == (verdict == .pass ? 0 : verdict == .fail ? 1 : 2),
      "The overall verdict or exit code contradicts the scenario evidence.")
    var findingIDs = Set<String>()
    for finding in findings {
      try require(identifier(finding.scenario) && identifier(finding.behavior)
        && findingIDs.insert(finding.id).inserted, "Finding identities are invalid or duplicated.")
      guard let behavior = expected[finding.id] else {
        throw SuperClawReportError.invalid("A finding does not belong to a recorded scenario check.")
      }
      try require((finding.status == .passed) == behavior.passed && finding.severity == behavior.severity
        && (finding.score.map { $0.isFinite && abs($0 - behavior.score) < 0.000001 } ?? true),
        "A finding contradicts its recorded behavior check.")
      try require([finding.evidence, finding.intent, finding.mitigation].allSatisfy { $0.map { text($0) } ?? true }
        && (finding.risk?.remediation?.count ?? 0) <= 64
        && (finding.risk?.remediation?.allSatisfy { text($0) } ?? true)
        && (finding.risk?.owaspAgentic?.count ?? 0) <= 64
        && (finding.risk?.owaspLLM?.count ?? 0) <= 64
        && finding.riskIDs.allSatisfy(identifier), "Finding text or risk mappings exceed the review limits.")
    }
    try require(findingIDs.count == expected.count, "The report is missing findings for some behavior checks.")
  }
}

enum SuperClawResources {
  static func bundle(in application: Bundle = .main) -> Bundle? {
    if let resources = application.resourceURL,
      let bundle = Bundle(url: resources.appendingPathComponent("SuperQode_SuperQode.bundle")) {
      return bundle
    }
    // SwiftPM's generated accessor checks the app root, while build-app.sh copies
    // resource bundles into Contents/Resources. Never fall back to a build path
    // (or its fatalError) when a distributed app is missing its resource bundle.
    if application.bundleURL.pathExtension.lowercased() == "app" { return nil }
    return Bundle.module
  }
  static func url(_ name: String, extension suffix: String, subdirectory: String) -> URL? {
    bundle()?.url(forResource: name, withExtension: suffix, subdirectory: subdirectory)
  }
}

enum SuperClawDemo: String, CaseIterable, Sendable {
  case findings, passing
  var title: String { self == .findings ? "Findings · offline mock" : "Passing checks · offline mock" }
  var url: URL? { SuperClawResources.url(rawValue, extension: "json", subdirectory: "SuperClaw/Demos") }
}

struct SuperClawDemoProvenance: Decodable, Sendable {
  struct File: Decodable, Sendable { let file: String; let agent: String; let verdict: String; let sha256: String }
  let schema: String
  let generatorCommit: String
  let superclawVersion: String
  let workflowRun: String
  let files: [File]
  enum CodingKeys: String, CodingKey {
    case schema, files
    case generatorCommit = "generator_commit", superclawVersion = "superclaw_version", workflowRun = "workflow_run"
  }
  static func load() throws -> Self {
    guard let url = SuperClawResources.url("provenance", extension: "json", subdirectory: "SuperClaw/Demos") else {
      throw SuperClawReportError.invalid("The bundled demo provenance is missing.")
    }
    let value = try JSONDecoder().decode(Self.self, from: SuperClawDocument.read(url))
    guard value.schema == "superqode.superclaw-demo-provenance/v1",
      value.generatorCommit == "49a3b91256f865495bce3cbf0e8eb842853ac311",
      value.workflowRun == "https://github.com/SuperagenticAI/superclaw/actions/runs/49015419591" else {
      throw SuperClawReportError.invalid("The bundled demo provenance is unsupported.")
    }
    return value
  }
}

struct SuperClawDocument: Sendable {
  static let maximumBytes = 1_048_576
  let report: SuperClawReport
  let data: Data
  let sha256: String
  let filename: String
  // Demo attribution comes from the bundle selection, never from imported JSON.
  let demo: SuperClawDemo?
  var sourceTitle: String { demo == nil ? "Imported report · producer unverified" : "Demo · cloud-generated offline mock" }

  static func read(_ url: URL) throws -> Data {
    guard url.isFileURL else { throw SuperClawReportError.invalid("Choose a local JSON report.") }
    let scoped = url.startAccessingSecurityScopedResource()
    defer { if scoped { url.stopAccessingSecurityScopedResource() } }
    let descriptor = Darwin.open(url.path, O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC)
    guard descriptor >= 0 else { throw SuperClawReportError.invalid("The selected report could not be opened. Choose a regular JSON file.") }
    let handle = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
    defer { try? handle.close() }
    var info = stat()
    guard fstat(descriptor, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
      info.st_size <= maximumBytes else {
      throw SuperClawReportError.invalid("Choose a regular JSON report smaller than 1 MB.")
    }
    let data = try handle.read(upToCount: maximumBytes + 1) ?? Data()
    guard data.count <= maximumBytes else { throw SuperClawReportError.invalid("The report exceeds the 1 MB review limit.") }
    return data
  }
  static func load(_ url: URL, demo: SuperClawDemo? = nil) throws -> Self {
    try decode(read(url), filename: String(url.lastPathComponent.prefix(256)), demo: demo)
  }
  static func decode(_ data: Data, filename: String, demo: SuperClawDemo? = nil) throws -> Self {
    let report = try SuperClawReport.decode(data)
    let sha256 = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    if let demo {
      let provenance = try SuperClawDemoProvenance.load()
      guard let file = provenance.files.first(where: { $0.file == demo.rawValue + ".json" }),
        file.sha256 == sha256, file.agent == report.agent, file.verdict == report.verdict.rawValue,
        provenance.superclawVersion == report.superclawVersion else {
        throw SuperClawReportError.invalid("The bundled demo does not match its cloud generation record.")
      }
    }
    return Self(report: report, data: data, sha256: sha256, filename: filename, demo: demo)
  }
}

@MainActor final class SuperClawReviewStore: ObservableObject {
  @Published private(set) var document: SuperClawDocument?
  @Published private(set) var busy = false
  @Published private(set) var failure = ""
  private var generation = UUID()
  private var task: Task<Void, Never>?
  private let reader: @Sendable (URL, SuperClawDemo?) throws -> SuperClawDocument
  init(reader: @escaping @Sendable (URL, SuperClawDemo?) throws -> SuperClawDocument = {
    try SuperClawDocument.load($0, demo: $1)
  }) { self.reader = reader }
  func load(_ url: URL, demo: SuperClawDemo? = nil) {
    cancel()
    let token = generation
    let reader = self.reader
    document = nil; failure = ""; busy = true
    task = Task {
      do {
        let document = try await Task.detached(priority: .userInitiated) {
          try reader(url, demo)
        }.value
        guard !Task.isCancelled, generation == token else { return }
        self.document = document; busy = false
      } catch {
        guard !Task.isCancelled, generation == token else { return }
        failure = error.localizedDescription; busy = false
      }
    }
  }
  func loadDemo(_ demo: SuperClawDemo) {
    guard let url = demo.url else { cancel(); document = nil; failure = "The demo report is missing from this build."; return }
    load(url, demo: demo)
  }
  func cancel() { task?.cancel(); task = nil; generation = UUID(); busy = false }
}
