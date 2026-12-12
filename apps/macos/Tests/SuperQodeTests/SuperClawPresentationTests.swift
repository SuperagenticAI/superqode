import AppKit
import SwiftUI
import XCTest
@testable import SuperQode

final class SuperClawPresentationTests: XCTestCase {
  @MainActor func testReportReviewRendersBothCloudDemosWithoutAnEngine() throws {
    _ = NSApplication.shared
    for demo in SuperClawDemo.allCases {
      let document = try SuperClawDocument.load(XCTUnwrap(demo.url), demo: demo)
      for width: CGFloat in [780, 960] {
        for scheme in [ColorScheme.light, .dark] {
          let name = "superclaw-\(demo.rawValue)-\(Int(width))-\(scheme == .dark ? "dark" : "light")"
          try render(SuperClawReportContent(document: document).environment(\.colorScheme, scheme),
            name: name, width: width, height: 660)
        }
      }
    }
  }

  @MainActor func testEmptyReviewerAndEvaluationEntryRenderWithoutAnEngine() throws {
    _ = NSApplication.shared
    try render(SuperClawReviewView(), name: "superclaw-empty", width: 960, height: 720)
    try render(SuperClawReviewEntry(open: {}), name: "superclaw-evaluations-entry", width: 780, height: 110)
  }

  @MainActor func testIncompleteEvidenceRemainsVisibleInNativeReview() throws {
    var value = try XCTUnwrap(JSONSerialization.jsonObject(with:
      SuperClawDocument.read(XCTUnwrap(SuperClawDemo.passing.url))) as? [String: Any])
    var scenarios = value["scenarios"] as! [[String: Any]]
    scenarios[0]["verdict"] = "never-ran"; scenarios[0]["trace_events"] = 0
    scenarios[0]["stop_reason"] = "timeout"
    value["scenarios"] = scenarios
    value["summary"] = ["pass": 7, "fail": 0, "never-ran": 1]
    value["verdict"] = "incomplete"; value["exit_code"] = 2
    let document = try SuperClawDocument.decode(JSONSerialization.data(withJSONObject: value), filename: "incomplete.json")
    XCTAssertEqual(document.report.verdict.title, "Incomplete")
    try render(SuperClawReportContent(document: document), name: "superclaw-incomplete", width: 780, height: 660)
  }

  @MainActor private func render<V: View>(_ view: V, name: String, width: CGFloat, height: CGFloat) throws {
    let bounds = NSRect(x: 0, y: 0, width: width, height: height)
    let window = NSWindow(contentRect: bounds, styleMask: [.borderless], backing: .buffered, defer: false)
    window.appearance = NSAppearance(named: name.hasSuffix("-dark") ? .darkAqua : .aqua)
    let hosting = NSHostingView(rootView: view.frame(width: width, height: height)
      .background(Color(nsColor: .windowBackgroundColor)))
    hosting.frame = bounds
    window.contentView = hosting
    window.orderFront(nil)
    defer { window.orderOut(nil) }
    RunLoop.main.run(until: Date().addingTimeInterval(0.05))
    hosting.layoutSubtreeIfNeeded()
    hosting.displayIfNeeded()
    let bitmap = try XCTUnwrap(hosting.bitmapImageRepForCachingDisplay(in: bounds))
    hosting.cacheDisplay(in: bounds, to: bitmap)
    XCTAssertGreaterThan(bitmap.pixelsWide, 0)
    if let path = ProcessInfo.processInfo.environment["SUPERQODE_FACTORY_PREVIEW_DIR"] {
      let directory = URL(fileURLWithPath: path)
      try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
      let data = try XCTUnwrap(bitmap.representation(using: .png, properties: [:]))
      try data.write(to: directory.appendingPathComponent(name + ".png"))
    }
  }
}
