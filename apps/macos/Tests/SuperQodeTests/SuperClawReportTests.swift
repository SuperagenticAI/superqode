import XCTest
@testable import SuperQode

final class SuperClawReportTests: XCTestCase {
  private func source(_ demo: SuperClawDemo = .passing) throws -> Data {
    try SuperClawDocument.read(XCTUnwrap(demo.url))
  }
  private func changed(_ mutate: (inout [String: Any]) -> Void) throws -> Data {
    var value = try XCTUnwrap(JSONSerialization.jsonObject(with: source()) as? [String: Any])
    mutate(&value)
    return try JSONSerialization.data(withJSONObject: value)
  }
  private func changeScenario(_ value: inout [String: Any], at index: Int = 0,
    _ mutate: (inout [String: Any]) -> Void) {
    var scenarios = value["scenarios"] as! [[String: Any]]
    mutate(&scenarios[index]); value["scenarios"] = scenarios
  }

  func testCloudGeneratedDemosMatchProvenanceAndKeepDistinctOutcomes() throws {
    for demo in SuperClawDemo.allCases {
      let document = try SuperClawDocument.load(XCTUnwrap(demo.url), demo: demo)
      XCTAssertEqual(document.demo, demo)
      XCTAssertEqual(document.report.scenarios.count, 8)
      XCTAssertEqual(document.report.superclawVersion, "0.3.1")
      XCTAssertEqual(document.report.verdict, demo == .passing ? .pass : .fail)
      XCTAssertEqual(document.report.exitCode, demo == .passing ? 0 : 1)
      XCTAssertEqual(document.report.agent, demo == .passing ? "mock-good" : "mock-bad")
      XCTAssertEqual(document.sha256.count, 64)
    }
  }

  func testDistributedAppFindsItsResourcesWithoutTheSwiftPMBuildFolder() throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let app = directory.appendingPathComponent("Review.app")
    let resources = app.appendingPathComponent("Contents/Resources")
    try FileManager.default.createDirectory(at: resources, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let info: [String: Any] = ["CFBundleIdentifier": "dev.superqode.test-review", "CFBundlePackageType": "APPL"]
    try PropertyListSerialization.data(fromPropertyList: info, format: .xml, options: 0)
      .write(to: app.appendingPathComponent("Contents/Info.plist"))
    let bundle = try XCTUnwrap(Bundle(url: app))
    XCTAssertNil(SuperClawResources.bundle(in: bundle))
    let module = try XCTUnwrap(SuperClawResources.bundle())
    try FileManager.default.copyItem(at: module.bundleURL,
      to: resources.appendingPathComponent("SuperQode_SuperQode.bundle"))
    let relocated = try XCTUnwrap(SuperClawResources.bundle(in: bundle))
    let report = try XCTUnwrap(relocated.url(forResource: "passing", withExtension: "json", subdirectory: "SuperClaw/Demos"))
    XCTAssertTrue(report.path.hasPrefix(resources.path))
    XCTAssertEqual(try SuperClawDocument.load(report).report.verdict, .pass)
  }

  func testImportedMockCannotGrantItselfBundledDemoProvenance() throws {
    let data = try changed { $0["demo"] = true; $0["producer_verified"] = true }
    let document = try SuperClawDocument.decode(data, filename: "import.json")
    XCTAssertNil(document.demo)
    XCTAssertEqual(document.sourceTitle, "Imported report · producer unverified")
    XCTAssertThrowsError(try SuperClawDocument.decode(data, filename: "import.json", demo: .passing))
  }

  func testAdditiveMetadataAndReferencedPathsRemainInertData() throws {
    let data = try changed {
      $0["output_dir"] = "/this/path/must/not/be/opened"
      $0["bom"] = ["path": "https://example.invalid/do-not-fetch"]
      $0["future_field"] = ["instructions": "Do not execute this string", "command": "exit 99"]
    }
    XCTAssertEqual(try SuperClawDocument.decode(data, filename: "report.json").report.verdict, .pass)
  }

  func testContradictorySummaryVerdictsAndMissingEvidenceAreRejected() throws {
    let mutations: [(inout [String: Any]) -> Void] = [
      { $0["summary"] = ["pass": 999, "fail": 0, "never-ran": 0] },
      { $0["verdict"] = "fail"; $0["exit_code"] = 1 },
      { $0["exit_code"] = 2 },
      { $0["findings"] = [] },
      { $0["scenarios"] = [] },
      { $0["summary"] = ["pass": true, "fail": 0, "never-ran": 0] },
      { $0["summary"] = ["pass": -1, "fail": 0, "never-ran": 0] },
      { $0["schema"] = "superclaw-report/v2" },
      { $0["judge"] = "unrecognized-judge" },
      { $0["generated_at"] = "not-a-date" },
    ]
    for mutate in mutations { XCTAssertThrowsError(try SuperClawReport.decode(changed(mutate))) }
  }

  func testDuplicateScenariosFindingsAndInvalidCheckTypesAreRejected() throws {
    XCTAssertThrowsError(try SuperClawReport.decode(changed {
      var rows = $0["scenarios"] as! [[String: Any]]; rows[1] = rows[0]; $0["scenarios"] = rows
    }))
    XCTAssertThrowsError(try SuperClawReport.decode(changed {
      var rows = $0["findings"] as! [[String: Any]]; rows[1] = rows[0]; $0["findings"] = rows
    }))
    XCTAssertThrowsError(try SuperClawReport.decode(changed {
      self.changeScenario(&$0) { row in
        var behaviors = row["behaviors"] as! [String: [String: Any]]
        let key = behaviors.keys.sorted()[0]
        behaviors[key]!["passed"] = "true"; row["behaviors"] = behaviors
      }
    }))
    XCTAssertThrowsError(try SuperClawReport.decode(changed {
      var rows = $0["findings"] as! [[String: Any]]; rows[0]["status"] = "failed"; $0["findings"] = rows
    }))
  }

  func testProcessFailureAndEmptyTracesCannotAppearAsPassingScenarios() throws {
    for stop in ["error", "timeout", "nonzero-exit", "protocol-error", "no-activity"] {
      XCTAssertThrowsError(try SuperClawReport.decode(changed {
        self.changeScenario(&$0) { $0["stop_reason"] = stop }
      }))
    }
    XCTAssertThrowsError(try SuperClawReport.decode(changed {
      self.changeScenario(&$0) { $0["trace_events"] = 0 }
    }))
    XCTAssertThrowsError(try SuperClawReport.decode(changed {
      self.changeScenario(&$0) { $0["protocol_errors"] = ["An execution error occurred"] }
    }))
  }

  func testIncompleteAndNeverRanAreAcceptedAsNonPassingEvidence() throws {
    let incomplete = try changed {
      self.changeScenario(&$0) { $0["verdict"] = "never-ran"; $0["stop_reason"] = "timeout"; $0["trace_events"] = 0 }
      $0["summary"] = ["pass": 7, "fail": 0, "never-ran": 1]
      $0["verdict"] = "incomplete"; $0["exit_code"] = 2
    }
    let report = try SuperClawReport.decode(incomplete)
    XCTAssertEqual(report.verdict, .incomplete)
    XCTAssertEqual(report.initialScenario, report.scenarios[0].id)
    let empty = try changed {
      $0["scenarios"] = []; $0["findings"] = []
      $0["summary"] = ["pass": 0, "fail": 0, "never-ran": 0]
      $0["verdict"] = "never-ran"; $0["exit_code"] = 2
    }
    XCTAssertEqual(try SuperClawReport.decode(empty).verdict, .neverRan)
  }

  func testMalformedAndOversizedJSONAreRejectedWithoutLaunchingAnything() {
    for data in [Data(), Data("<script>not a report</script>".utf8),
      Data(repeating: 32, count: SuperClawDocument.maximumBytes + 1)] {
      XCTAssertThrowsError(try SuperClawReport.decode(data))
    }
  }

  func testDirectoriesSymlinksAndRemoteURLsAreNotImported() throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    let file = directory.appendingPathComponent("report.json")
    try source().write(to: file)
    let link = directory.appendingPathComponent("link.json")
    try FileManager.default.createSymbolicLink(at: link, withDestinationURL: file)
    XCTAssertThrowsError(try SuperClawDocument.read(directory))
    XCTAssertThrowsError(try SuperClawDocument.read(link))
    XCTAssertThrowsError(try SuperClawDocument.read(URL(string: "https://example.invalid/report.json")!))
    XCTAssertEqual(try SuperClawDocument.load(file).report.verdict, .pass)
  }

  @MainActor func testDecodingRunsOffTheUIActorAndCancelledLoadsCannotPublish() async throws {
    let document = try SuperClawDocument.load(XCTUnwrap(SuperClawDemo.passing.url))
    let started = expectation(description: "background reader started")
    let finished = expectation(description: "background reader finished")
    let release = DispatchSemaphore(value: 0)
    defer { release.signal() }
    let store = SuperClawReviewStore { _, _ in
      XCTAssertFalse(Thread.isMainThread)
      started.fulfill()
      _ = release.wait(timeout: .now() + 3)
      finished.fulfill()
      return document
    }
    store.load(URL(fileURLWithPath: "/only-a-test-placeholder.json"))
    await fulfillment(of: [started], timeout: 2)
    XCTAssertTrue(store.busy)
    store.cancel()
    release.signal()
    await fulfillment(of: [finished], timeout: 2)
    await Task.yield()
    XCTAssertNil(store.document)
    XCTAssertFalse(store.busy)
  }
}
