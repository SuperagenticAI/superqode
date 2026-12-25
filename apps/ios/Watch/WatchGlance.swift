import Foundation
import WidgetKit

/// Glance snapshot shared between the Watch app and its complication widget
/// through the app group container. The Watch app writes after every phone
/// sync; the widget only reads. Only counts and a timestamp cross the boundary:
/// session titles, diffs and memory bodies never reach the watch face.
///
/// This file compiles into both the SuperQodeWatch app and the
/// SuperQodeWatchWidget extension (see the membership exception in the Xcode
/// project). Keep it dependency-free apart from Foundation and WidgetKit.
enum WatchGlance {
  static let needsYouKey = "glance.needsYou"
  static let runningKey = "glance.running"
  static let syncedKey = "glance.synced"
  static let pairedKey = "glance.paired"
  static let timelineKey = "glance.timeline"
  static let freshness: TimeInterval = 15 * 60

  struct Snapshot {
    var needsYou = 0
    var running = 0
    var synced = Date.distantPast
    var paired = false
  }

  /// The app group follows the companion bundle id so custom archive bundle
  /// ids (archive.sh SQ_COMPANION_ID) keep the app and widget in one container.
  static var defaults: UserDefaults? {
    let id = Bundle.main.bundleIdentifier ?? "dev.superqode.companion.watchkitapp"
    let base = id
      .replacingOccurrences(of: ".watchkitapp.widget", with: "")
      .replacingOccurrences(of: ".watchkitapp", with: "")
    return UserDefaults(suiteName: "group." + base + ".watch")
  }

  static func read() -> Snapshot {
    guard let defaults else { return Snapshot() }
    var snapshot = Snapshot()
    snapshot.needsYou = defaults.integer(forKey: needsYouKey)
    snapshot.running = defaults.integer(forKey: runningKey)
    snapshot.paired = defaults.bool(forKey: pairedKey)
    let stamp = defaults.double(forKey: syncedKey)
    if stamp > 0 { snapshot.synced = Date(timeIntervalSince1970: stamp) }
    return snapshot
  }

  /// Renew the timeline even when the counts have stayed constant,
  /// otherwise a healthy connection would still expire after 15 minutes.
  static func publish(needsYou: Int, running: Int, synced: Date) {
    guard let defaults else { return }
    let changed = defaults.integer(forKey: needsYouKey) != needsYou
      || defaults.integer(forKey: runningKey) != running
      || !defaults.bool(forKey: pairedKey)
    defaults.set(needsYou, forKey: needsYouKey)
    defaults.set(running, forKey: runningKey)
    defaults.set(synced.timeIntervalSince1970, forKey: syncedKey)
    defaults.set(true, forKey: pairedKey)
    let last = defaults.double(forKey: timelineKey)
    if changed || abs(synced.timeIntervalSince1970 - last) >= freshness / 2 {
      defaults.set(synced.timeIntervalSince1970, forKey: timelineKey)
      WidgetCenter.shared.reloadAllTimelines()
    }
  }
}
