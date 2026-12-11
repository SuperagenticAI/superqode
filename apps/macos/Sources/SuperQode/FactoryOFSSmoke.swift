import AppKit
import Foundation

@MainActor extension Workspace {
  func inspectFactoryOFS() async {
    var report: [String: Any] = [:]
    do {
      guard let validationRoot = ProcessInfo.processInfo.environment["SUPERQODE_FACTORY_VALIDATION_ROOT"],
        !projectID.isEmpty, string(project, "path").hasPrefix(validationRoot + "/.superqode/validation/") else {
        throw EngineError(message: "OFS inspection requires a disposable validation project")
      }
      section = "Factory Studio"; showWelcome = false; inspectorVisible = false
      factoryStudio.enter(projectID); factoryStudio.navigation.select("OFS")
      let library = factoryStudio.ofs
      func find(_ identifier: String) -> NSButton? {
        func walk(_ view: NSView) -> NSButton? {
          if let button = view as? NSButton, button.identifier?.rawValue == identifier { return button }
          return view.subviews.lazy.compactMap(walk).first
        }
        return NSApp.windows.lazy.compactMap { $0.contentView.flatMap(walk) }.first
      }
      func press(_ identifier: String) async throws {
        for _ in 0..<600 {
          if let button = find(identifier), button.isEnabled { button.performClick(nil); return }
          try await Task.sleep(for: .milliseconds(25))
        }
        throw EngineError(message: "Native OFS control unavailable: " + identifier)
      }
      func wait(_ ready: () -> Bool) async throws {
        for _ in 0..<1200 {
          if ready() { return }
          if !library.failure.isEmpty { throw EngineError(message: library.failure) }
          try await Task.sleep(for: .milliseconds(25))
        }
        throw EngineError(message: "Native OFS demonstration timed out")
      }
      var screenshots: [String] = []
      func snapshot(_ name: String, width: CGFloat = 1440) async throws {
        guard let output = ProcessInfo.processInfo.environment["SUPERQODE_FACTORY_INSPECT_REPORT"],
          let window = NSApp.windows.first(where: { $0.frame.width > 600 }), let content = window.contentView else { return }
        var frame = window.frame; frame.size = NSSize(width: width, height: 1000)
        window.setFrame(frame, display: true)
        try await Task.sleep(for: .milliseconds(250))
        content.layoutSubtreeIfNeeded()
        guard let bitmap = content.bitmapImageRepForCachingDisplay(in: content.bounds),
          let png = bitmap.representation(using: .png, properties: [:]) else { return }
        content.cacheDisplay(in: content.bounds, to: bitmap)
        let rendered = bitmap.representation(using: .png, properties: [:]) ?? png
        let destination = URL(fileURLWithPath: output).deletingLastPathComponent().appendingPathComponent(name + ".png")
        try rendered.write(to: destination); screenshots.append(destination.path)
      }
      try await press("ofs.demo.create")
      try await wait { !library.identity.isEmpty && !library.busy }
      try await snapshot("ofs-ready")
      try await press("ofs.demo.run")
      try await wait { library.canAnswer }
      try await snapshot("ofs-human-gate")
      try await press("ofs.demo.approve")
      try await wait { library.completed && !library.busy }
      guard library.payload["source_unchanged"] as? Bool == true,
        string(library.payload, "patch").contains("+++ b/ofs-result.txt") else {
        throw EngineError(message: "Native OFS demo did not preserve its source or produce the candidate")
      }
      try await snapshot("ofs-candidate")
      try await snapshot("ofs-candidate-compact", width: 1100)
      report = ["passed": true, "operator": "automated disposable-fixture controller", "mode": "deterministic_demo", "run": library.run,
        "source_unchanged": true, "release_authorized": false, "screenshots": screenshots]
    } catch { report = ["passed": false, "error": error.localizedDescription] }
    if let output = ProcessInfo.processInfo.environment["SUPERQODE_FACTORY_INSPECT_REPORT"] {
      try? JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]).write(to: URL(fileURLWithPath: output))
    }
  }
}
