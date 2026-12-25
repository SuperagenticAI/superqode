import SwiftUI
import WidgetKit

/// Watch-face complication: pending approvals and running sessions from the
/// last phone sync. It is a glance, not a live feed: the rectangular face shows
/// when the snapshot was taken, and tapping opens the Watch app for detail.
struct GlanceEntry: TimelineEntry {
  let date: Date
  let snapshot: WatchGlance.Snapshot
}

struct GlanceProvider: TimelineProvider {
  func placeholder(in context: Context) -> GlanceEntry {
    GlanceEntry(date: .now, snapshot: WatchGlance.Snapshot(needsYou: 1, running: 2, synced: .now, paired: true))
  }

  func getSnapshot(in context: Context, completion: @escaping (GlanceEntry) -> Void) {
    completion(GlanceEntry(date: .now, snapshot: WatchGlance.read()))
  }

  func getTimeline(in context: Context, completion: @escaping (Timeline<GlanceEntry>) -> Void) {
    let entry = GlanceEntry(date: .now, snapshot: WatchGlance.read())
    // Schedule the stale state even when the phone is unreachable.
    let expiry = entry.snapshot.synced.addingTimeInterval(WatchGlance.freshness)
    var entries = [entry]
    if expiry > entry.date { entries.append(GlanceEntry(date: expiry, snapshot: entry.snapshot)) }
    completion(Timeline(entries: entries, policy: .after(.now.addingTimeInterval(1800))))
  }
}

struct GlanceComplicationView: View {
  @Environment(\.widgetFamily) private var family
  let entry: GlanceEntry

  private var snapshot: WatchGlance.Snapshot { entry.snapshot }

  var body: some View {
    if snapshot.paired && entry.date.timeIntervalSince(snapshot.synced) >= WatchGlance.freshness {
      if family == .accessoryRectangular || family == .accessoryInline {
        Label("Refresh on iPhone", systemImage: "clock.badge.exclamationmark")
      } else {
        Image(systemName: "clock.badge.exclamationmark").accessibilityLabel("Out of date. Refresh on iPhone.")
      }
    } else {
    switch family {
    case .accessoryInline:
      inline
    case .accessoryRectangular:
      rectangular
    case .accessoryCorner:
      corner
    default:
      circular
    }
    }
  }

  private var inline: some View {
    Group {
      if !snapshot.paired {
        Text("SuperQode: open iPhone to sync")
      } else if snapshot.needsYou > 0 {
        Text("SuperQode: \(snapshot.needsYou) need you")
      } else if snapshot.running > 0 {
        Text("SuperQode: \(snapshot.running) running")
      } else {
        Text("SuperQode: all quiet")
      }
    }
  }

  private var rectangular: some View {
    VStack(alignment: .leading, spacing: 2) {
      HStack(spacing: 4) {
        Image(systemName: "hammer.fill").font(.caption2)
        Text("SuperQode").font(.caption2.weight(.semibold))
        Spacer(minLength: 0)
        if snapshot.paired {
          Text("\(snapshot.synced, style: .relative) ago")
            .font(.caption2).foregroundStyle(.secondary)
        }
      }
      if !snapshot.paired {
        Text("Open SuperQode on iPhone to sync.")
          .font(.caption2).foregroundStyle(.secondary)
      } else if snapshot.needsYou > 0 {
        Label("\(snapshot.needsYou) need you", systemImage: "hand.raised.fill")
          .font(.caption.weight(.semibold)).foregroundStyle(.orange)
        if snapshot.running > 0 {
          Text("\(snapshot.running) running").font(.caption2).foregroundStyle(.secondary)
        }
      } else if snapshot.running > 0 {
        Label("\(snapshot.running) running", systemImage: "hammer.fill")
          .font(.caption.weight(.semibold))
        Text("No approvals waiting").font(.caption2).foregroundStyle(.secondary)
      } else {
        Label("All quiet", systemImage: "checkmark")
          .font(.caption.weight(.semibold)).foregroundStyle(.secondary)
      }
    }
    .frame(maxWidth: .infinity, alignment: .leading)
  }

  private var circular: some View {
    ZStack {
      AccessoryWidgetBackground()
      if !snapshot.paired {
        Image(systemName: "iphone").font(.system(size: 14)).foregroundStyle(.secondary)
      } else if snapshot.needsYou > 0 {
        VStack(spacing: 0) {
          Image(systemName: "hand.raised.fill").font(.system(size: 9))
          Text("\(snapshot.needsYou)")
            .font(.system(size: 16, weight: .bold, design: .rounded))
        }
        .foregroundStyle(.orange)
      } else if snapshot.running > 0 {
        VStack(spacing: 0) {
          Image(systemName: "hammer.fill").font(.system(size: 9))
          Text("\(snapshot.running)")
            .font(.system(size: 16, weight: .bold, design: .rounded))
        }
      } else {
        Image(systemName: "checkmark").font(.system(size: 14, weight: .semibold))
          .foregroundStyle(.secondary)
      }
    }
  }

  private var corner: some View {
    circular
      .widgetLabel {
        if snapshot.paired && snapshot.needsYou > 0 {
          Text("\(snapshot.needsYou) need you")
        } else if snapshot.paired && snapshot.running > 0 {
          Text("\(snapshot.running) running")
        } else {
          Text("SuperQode")
        }
      }
  }
}

struct GlanceComplication: Widget {
  var body: some WidgetConfiguration {
    StaticConfiguration(kind: "GlanceComplication", provider: GlanceProvider()) { entry in
      GlanceComplicationView(entry: entry)
    }
    .configurationDisplayName("SuperQode Status")
    .description("Approvals waiting and sessions running on your Mac, as of the last phone sync.")
    .supportedFamilies([.accessoryCircular, .accessoryRectangular, .accessoryInline, .accessoryCorner])
  }
}

@main struct SuperQodeWatchWidgets: WidgetBundle {
  var body: some Widget {
    GlanceComplication()
  }
}
