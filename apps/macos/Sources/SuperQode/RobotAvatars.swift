import AppKit
import SwiftUI

/// Bundled Superagent bot artwork. Twenty-one filled-block marks ship as app
/// resources (scripts/make-robot-avatars.swift): a solid SuperQode brand-accent
/// tile carrying chunky soft-white blocks with one deep-ink block per mark.
/// Drawn marks, not Apple emoji, so they render identically everywhere.
enum RobotAvatars {
  static let ids: [String] = (1...21).map { String(format: "robot-%02d", $0) }

  private static var cache: [String: NSImage] = [:]

  /// Loads a bundled avatar by id (e.g. "robot-07"). Returns nil only when the
  /// resource bundle is unavailable (unit-test hosts without resources).
  static func nsImage(_ id: String) -> NSImage? {
    guard ids.contains(id) else { return nil }
    if let cached = cache[id] { return cached }
    guard let url = Bundle.module.url(forResource: id, withExtension: "png", subdirectory: "Avatars"),
      let image = NSImage(contentsOf: url)
    else { return nil }
    cache[id] = image
    return image
  }

  static func image(_ id: String) -> Image? {
    nsImage(id).map { Image(nsImage: $0) }
  }

  /// Deterministic avatar for agents without an explicit choice. The same djb2
  /// hash is used on iOS so a Superagent keeps the same face across devices.
  /// The hash stays over the original 20 faces so existing agents keep their
  /// avatar; robot-21 (terminal prompt) is reached via the picker or random().
  static func deterministicID(seed: String) -> String {
    let hash = seed.unicodeScalars.reduce(5381) { (($0 << 5) &+ $0) &+ Int($1.value) }
    return ids[abs(hash) % 20]
  }

  /// Avatar tile used in lists, banners and pickers.
  @ViewBuilder
  static func tile(_ id: String, size: CGFloat = 32) -> some View {
    ZStack {
      RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
        .fill(Color.primary.opacity(0.06))
      if let image = image(id) {
        image.resizable().scaledToFit()
          .clipShape(RoundedRectangle(cornerRadius: size * 0.28, style: .continuous))
      } else {
        Image(systemName: "cpu").foregroundStyle(.secondary).font(.system(size: size * 0.4))
      }
    }
    .frame(width: size, height: size)
    .overlay(
      RoundedRectangle(cornerRadius: size * 0.28, style: .continuous)
        .strokeBorder(Color.primary.opacity(0.12), lineWidth: 1)
    )
    .accessibilityLabel("Bot avatar \(id.replacingOccurrences(of: "robot-", with: ""))")
  }
}
