import AppKit
import SwiftUI

struct HarnessIdentity: Identifiable, Equatable {
  /// SuperQode's own harnesses wear the brand mark, never a generic glyph.
  /// Keep in sync with SUPERQODE_HARNESSES in desktop_service/identities.py.
  static let superqodeHarnesses: Set<String> = [
    "core", "pipy", "codegem", "systemone", "workbench", "superqode", "rlm", "no-tool", "silicon",
  ]
  let id: String
  let name: String
  let iconKey: String
  /// Apple Foundation Model routes use the original fruit mark on every harness badge.
  let appleDevice: Bool
  var assetName: String? {
    if appleDevice { return nil }
    return iconKey == "superqode" ? "BrandMark" : BundledAgentIcons.assets[iconKey]
  }
  /// Coloured official marks render as drawn; monochrome marks follow the appearance.
  var keepsBrandColours: Bool {
    guard let assetName else { return false }
    return assetName == "BrandMark" || BundledAgentIcons.brandColoured.contains(assetName)
  }

  init(_ row: [String: Any]) {
    let referenceID = string(row, "id", string(row, "harness", "core"))
    id = referenceID
    name = string(row, "name", referenceID)
    let runtime = string(row, "runtime")
    let runtimes = ["codex-cli": "codex", "codex-sdk": "codex", "claude-agent-sdk": "claude", "claude-code": "claude", "copilot-sdk": "copilot", "gemini-cli": "gemini", "grok-cli": "grok", "factory": "factory-droid", "droid": "factory-droid", "opencode": "opencode", "antigravity-cli": "antigravity", "antigravity-sdk": "antigravity", "antigravity-managed": "antigravity"]
    let reference = ["acp:", "connection:", "attach:", "vendor-key:"].first { referenceID.hasPrefix($0) }
      .map { String(referenceID.dropFirst($0.count)) } ?? referenceID
    let fallback = runtimes[runtime] ?? runtimes[reference] ?? (Self.superqodeHarnesses.contains(referenceID) ? "superqode" : reference)
    // Recorded routes can carry an empty icon_key (e.g. workbench turns saved
    // before the engine tagged them). Treat empty fields as missing so the
    // route fallback still applies and the brand mark wins over the cpu glyph.
    let explicit = [string(row, "icon_key"), string(row, "agent_id"), string(row, "subscription_vendor")]
      .first { !$0.isEmpty }
    let resolved = explicit ?? fallback
    iconKey = Self.superqodeHarnesses.contains(resolved) ? "superqode" : resolved
    let provider = string(row, "provider")
    appleDevice = referenceID == "apple-local" || reference == "apple-local"
      || iconKey == "apple-local" || iconKey == "apple-device" || provider == "apple-foundation"
  }

  static func used(in row: [String: Any]) -> [HarnessIdentity] {
    let history = row["harnesses_used"] as? [[String: Any]] ?? []
    var seen = Set<String>()
    let identities = history.map(HarnessIdentity.init).filter { seen.insert($0.id).inserted }
    if !identities.isEmpty { return identities }
    let reference = string(row, "harness")
    return reference.isEmpty || reference == "disconnected" ? [] : [HarnessIdentity(["id": reference])]
  }

  static func visible(in row: [String: Any], limit: Int) -> [HarnessIdentity] {
    let identities = used(in: row)
    guard limit > 0 else { return [] }
    let prefix = Array(identities.prefix(limit))
    guard let current = identities.first(where: { $0.id == string(row, "harness") }),
      !prefix.contains(where: { $0.id == current.id }) else { return prefix }
    return Array(prefix.prefix(limit - 1)) + [current]
  }
}

struct HarnessIcon: View {
  let identity: HarnessIdentity
  var size: CGFloat = 30
  var framed = true
  var body: some View {
    let shape = RoundedRectangle(cornerRadius: size * 0.28)
    mark.padding(size * 0.18).frame(width: size, height: size).clipped()
      .background { if framed { shape.fill(Color.qPanel) } }
      .overlay { if framed { shape.strokeBorder(.primary.opacity(0.16)) } }
      .accessibilityLabel(identity.name).help(identity.name)
  }

  @ViewBuilder private var mark: some View {
    if identity.appleDevice {
      AppleDeviceMark().fill(.primary)
    } else if let asset = identity.assetName, let image = NSImage(named: asset) {
      // Menu labels use the image's own point size. A 540px PNG would otherwise
      // fill the discussion. The copy is already the badge size.
      let picture = Image(nsImage: displayImage(image))
        .renderingMode(identity.keepsBrandColours ? .original : .template)
      if identity.keepsBrandColours { picture } else { picture.foregroundStyle(.primary) }
    } else if identity.iconKey == "muse" {
      ProviderMark(providerID: "meta")
    } else if identity.iconKey == "superqode" {
      // The workbench mark ships in the app asset catalog; prefer it even when
      // the named lookup is unavailable (e.g. resource-less test hosts).
      BrandMark()
    } else {
      Image(systemName: "cpu").resizable().scaledToFit().foregroundStyle(.secondary)
    }
  }

  /// Colour marks need a non-template copy at the badge's point size.
  @MainActor private static var sizedCopies: [String: NSImage] = [:]

  private func displayImage(_ image: NSImage) -> NSImage {
    let side = max(1, size * 0.64)
    let key = "\(identity.assetName ?? ""):\(Int(side.rounded())):\(identity.keepsBrandColours)"
    if let cached = Self.sizedCopies[key] { return cached }
    let picture = (image.copy() as? NSImage) ?? image
    picture.size = NSSize(width: side, height: side)
    picture.isTemplate = !identity.keepsBrandColours
    Self.sizedCopies[key] = picture
    return picture
  }
}

struct HarnessIconStack: View {
  let row: [String: Any]
  var size: CGFloat = 26
  var limit = 3
  var emphasizeCurrent = true
  private var identities: [HarnessIdentity] { HarnessIdentity.used(in: row) }
  private var description: String {
    let lastUsed = identities.first { $0.id == string(row, "harness") }?.name ?? ""
    return "Harnesses used: " + identities.map(\.name).joined(separator: ", ")
      + (lastUsed.isEmpty ? "" : ". Last used: " + lastUsed)
  }
  var body: some View {
    HStack(spacing: -5) {
      ForEach(HarnessIdentity.visible(in: row, limit: limit)) { identity in
        HarnessIcon(identity: identity, size: size)
          .overlay(RoundedRectangle(cornerRadius: size * 0.28).strokeBorder(emphasizeCurrent && identity.id == string(row, "harness") ? Color.primary.opacity(0.16) : .clear))
      }
      if identities.count > limit {
        Text("+\(identities.count - limit)").foregroundStyle(.secondary).font(.system(size: size * 0.38, weight: .semibold))
          .frame(width: size, height: size).background(Color.qPanel, in: Circle())
          .overlay(Circle().strokeBorder(.primary.opacity(0.16)))
      }
    }.accessibilityElement(children: .ignore).accessibilityLabel(description).help(description)
  }
}
