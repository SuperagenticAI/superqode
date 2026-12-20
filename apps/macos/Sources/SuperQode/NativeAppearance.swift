import AppKit
import SwiftUI

/// Native accent preferences are separate from the terminal's full theme files.
enum NativeAccent: String, CaseIterable {
  case graphite, system, purple, blue, teal, custom
  var title: String { rawValue.capitalized }
  static let preferenceKey = "nativeAccentChoice"
  static let customKey = "nativeCustomAccent"
  private static let colors: NSCache<NSString, NSColor> = {
    let cache = NSCache<NSString, NSColor>()
    cache.countLimit = 64
    return cache
  }()

  struct RGB: Equatable {
    let red: Double
    let green: Double
    let blue: Double
    var luminance: Double {
      func linear(_ c: Double) -> Double { c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4) }
      return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)
    }
    /// Accent labels stay readable on the Mac's pure black/white surfaces.
    func readable(dark: Bool) -> RGB {
      var value = self
      for _ in 0..<100 {
        let ratio = dark ? (value.luminance + 0.05) / 0.05 : 1.05 / (value.luminance + 0.05)
        if ratio >= 4.5 { return value }
        let target = dark ? 1.0 : 0.0
        value = RGB(red: value.red + (target - value.red) * 0.06,
          green: value.green + (target - value.green) * 0.06,
          blue: value.blue + (target - value.blue) * 0.06)
      }
      return value
    }
  }

  static func parse(_ hex: String) -> RGB? {
    let raw = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
    guard raw.count == 6, raw.allSatisfy({ $0.isASCII && $0.isHexDigit }), let number = UInt32(raw, radix: 16) else { return nil }
    return RGB(red: Double((number >> 16) & 255) / 255,
      green: Double((number >> 8) & 255) / 255, blue: Double(number & 255) / 255)
  }

  static func accent(defaults: UserDefaults = .standard) -> Color {
    let choice = NativeAccent(rawValue: defaults.string(forKey: preferenceKey) ?? "") ?? .graphite
    if choice == .system { return Color(nsColor: .controlAccentColor) }
    let hex: String
    switch choice {
    case .graphite: hex = "#777777"
    case .purple: hex = "#9C6ADE"
    case .blue: hex = "#4D8DDF"
    case .teal: hex = "#2F9D92"
    case .custom: hex = defaults.string(forKey: customKey) ?? "#777777"
    case .system: hex = "#777777"
    }
    let key = (choice.rawValue + ":" + hex) as NSString
    if let color = colors.object(forKey: key) { return Color(nsColor: color) }
    let rgb = parse(hex) ?? parse("#777777")!
    let dark = (choice == .graphite ? RGB(red: 0.68, green: 0.68, blue: 0.68) : rgb).readable(dark: true)
    let light = (choice == .graphite ? RGB(red: 0.3, green: 0.3, blue: 0.3) : rgb).readable(dark: false)
    let color = NSColor(name: nil) { appearance in
      let value = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? dark : light
      return NSColor(srgbRed: value.red, green: value.green, blue: value.blue, alpha: 1)
    }
    colors.setObject(color, forKey: key)
    return Color(nsColor: color)
  }
}

struct NativeAccentSettings: View {
  @EnvironmentObject var app: Workspace
  private var custom: Binding<Color> {
    Binding(get: {
      let rgb = NativeAccent.parse(app.customAccentHex) ?? NativeAccent.parse("#777777")!
      return Color(red: rgb.red, green: rgb.green, blue: rgb.blue)
    }, set: { color in
      guard let rgb = NSColor(color).usingColorSpace(.sRGB) else { return }
      func channel(_ value: CGFloat) -> Int { Int((min(max(value, 0), 1) * 255).rounded()) }
      app.customAccentHex = String(format: "#%02X%02X%02X", channel(rgb.redComponent),
        channel(rgb.greenComponent), channel(rgb.blueComponent))
    })
  }
  var body: some View {
    Picker("Accent", selection: $app.accentChoice) {
      ForEach(NativeAccent.allCases, id: \.rawValue) { choice in Text(choice.title).tag(choice.rawValue) }
    }
    if app.accentChoice == NativeAccent.custom.rawValue {
      ColorPicker("Custom accent", selection: custom, supportsOpacity: false)
    }
    Text("Graphite keeps the workspace neutral. Accent labels adapt for contrast; approval and error colors stay distinct. Mac accents are separate from TUI themes.")
      .font(.caption).foregroundStyle(.secondary)
  }
}

/// Curated workspace themes translating SuperQode's validated TUI palettes to macOS.
struct NativeWorkspaceTheme: Identifiable, Equatable {
  let id: String
  let name: String
  let appearance: String // "system" | "light" | "dark"
  let bgHex: String
  let surfaceHex: String
  let accentHex: String
  let codeBgHex: String

  static let preferenceKey = "nativeWorkspaceTheme"
  static let defaultID = "superqode"

  static let curated: [NativeWorkspaceTheme] = [
    NativeWorkspaceTheme(id: "superqode", name: "SuperQode · System", appearance: "system", bgHex: "#000000", surfaceHex: "#0b0b0c", accentHex: "#9c6ade", codeBgHex: "#0a0a0c"),
    NativeWorkspaceTheme(id: "paper-light", name: "Paper Light", appearance: "light", bgHex: "#faf8f5", surfaceHex: "#f2eee8", accentHex: "#5b4bb7", codeBgHex: "#ede8df"),
    NativeWorkspaceTheme(id: "nordic-snow", name: "Nordic Snow", appearance: "light", bgHex: "#eceff4", surfaceHex: "#e5e9f0", accentHex: "#5e81ac", codeBgHex: "#d8dee9"),
    NativeWorkspaceTheme(id: "ayu-light", name: "Ayu Light", appearance: "light", bgHex: "#fafafa", surfaceHex: "#f3f4f5", accentHex: "#d97706", codeBgHex: "#eef0f2"),
    NativeWorkspaceTheme(id: "sakura-light", name: "Sakura Light", appearance: "light", bgHex: "#fdf7f9", surfaceHex: "#f7ebf0", accentHex: "#b8326a", codeBgHex: "#f1e2e8"),
    NativeWorkspaceTheme(id: "ayu-mirage", name: "Ayu Mirage", appearance: "dark", bgHex: "#1f2430", surfaceHex: "#232834", accentHex: "#ffcc66", codeBgHex: "#191e2a"),
    NativeWorkspaceTheme(id: "saffron-cavern", name: "Saffron Cavern", appearance: "dark", bgHex: "#1a1714", surfaceHex: "#24201b", accentHex: "#e8a838", codeBgHex: "#14110f"),
    NativeWorkspaceTheme(id: "tokyonight", name: "Tokyo Night", appearance: "dark", bgHex: "#1a1b26", surfaceHex: "#24283b", accentHex: "#7aa2f7", codeBgHex: "#16161e"),
    NativeWorkspaceTheme(id: "nord", name: "Nord", appearance: "dark", bgHex: "#2e3440", surfaceHex: "#3b4252", accentHex: "#88c0d0", codeBgHex: "#272c36"),
    NativeWorkspaceTheme(id: "dracula", name: "Dracula", appearance: "dark", bgHex: "#282a36", surfaceHex: "#343746", accentHex: "#bd93f9", codeBgHex: "#21222c"),
  ]

  static func current(defaults: UserDefaults = .standard) -> NativeWorkspaceTheme {
    let saved = defaults.string(forKey: preferenceKey) ?? defaultID
    return curated.first(where: { $0.id == saved }) ?? curated[0]
  }

  static func color(hex: String, fallback: Color = .clear) -> Color {
    guard let rgb = NativeAccent.parse(hex) else { return fallback }
    return Color(red: rgb.red, green: rgb.green, blue: rgb.blue)
  }

  static func panelColor(defaults: UserDefaults = .standard) -> Color {
    let active = current(defaults: defaults)
    if active.id == defaultID {
      return Color(nsColor: NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? .black : .white
      })
    }
    return color(hex: active.bgHex, fallback: active.appearance == "light" ? .white : .black)
  }
}

struct NativeThemeGallery: View {
  @EnvironmentObject var app: Workspace
  @AppStorage(NativeWorkspaceTheme.preferenceKey) private var selectedID = NativeWorkspaceTheme.defaultID

  private var activeTheme: NativeWorkspaceTheme {
    NativeWorkspaceTheme.curated.first(where: { $0.id == selectedID }) ?? NativeWorkspaceTheme.curated[0]
  }

  private func apply(_ theme: NativeWorkspaceTheme) {
    selectedID = theme.id
    let appearance: String
    if theme.appearance == "light" {
      appearance = "light"
    } else if theme.appearance == "dark" {
      appearance = "dark"
    } else {
      appearance = "system"
    }
    app.theme = appearance
    if app.connected {
      Task { _ = try? await app.engine.call("settings.set", ["key": "theme", "value": appearance]) }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Workspace palette").font(.callout.weight(.medium))
        Spacer()
        if selectedID != NativeWorkspaceTheme.defaultID {
          Button("Reset to SuperQode") { apply(NativeWorkspaceTheme.curated[0]) }
            .buttonStyle(.borderless)
            .font(.caption.weight(.medium))
        }
      }
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 120), spacing: 8)], spacing: 8) {
        ForEach(NativeWorkspaceTheme.curated) { item in
          let isSelected = item.id == selectedID
          Button { apply(item) } label: {
            HStack(spacing: 7) {
              ZStack {
                Circle()
                  .fill(item.id == NativeWorkspaceTheme.defaultID
                    ? AnyShapeStyle(Brand.gradient)
                    : AnyShapeStyle(NativeWorkspaceTheme.color(hex: item.bgHex)))
                  .frame(width: 18, height: 18)
                Circle()
                  .fill(NativeWorkspaceTheme.color(hex: item.accentHex))
                  .frame(width: 7, height: 7)
              }
              .overlay(Circle().strokeBorder(Color.primary.opacity(0.2), lineWidth: 0.75))
              Text(item.name)
                .font(.caption.weight(isSelected ? .semibold : .regular))
                .lineLimit(1)
              Spacer(minLength: 0)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .background(
              isSelected ? Color.qAccent.opacity(0.14) : Color.primary.opacity(0.035),
              in: RoundedRectangle(cornerRadius: 8)
            )
            .overlay(
              RoundedRectangle(cornerRadius: 8)
                .strokeBorder(isSelected ? Color.qAccent : Color.primary.opacity(0.1), lineWidth: 1)
            )
          }
          .buttonStyle(.plain)
          .accessibilityIdentifier("theme.option.\(item.id)")
        }
      }
      // Compact live preview showing conversation, code, and diff contrast.
      VStack(alignment: .leading, spacing: 5) {
        HStack {
          Text(activeTheme.name).font(.caption.weight(.semibold))
          Spacer()
          Text(activeTheme.appearance.capitalized).font(.caption2).foregroundStyle(.secondary)
        }
        Text("Atlas updated checkout backoff to retry_after seconds.")
          .font(.caption2)
          .foregroundStyle(activeTheme.appearance == "light" ? Color.black.opacity(0.85) : Color.white.opacity(0.9))
        Text("+ let delay = max(1, response.retryAfter)")
          .font(.system(size: 10, design: .monospaced))
          .padding(.horizontal, 6)
          .padding(.vertical, 3)
          .frame(maxWidth: .infinity, alignment: .leading)
          .background(NativeWorkspaceTheme.color(hex: activeTheme.codeBgHex), in: RoundedRectangle(cornerRadius: 5))
          .foregroundStyle(NativeWorkspaceTheme.color(hex: activeTheme.accentHex))
      }
      .padding(9)
      .background(
        activeTheme.id == NativeWorkspaceTheme.defaultID
          ? Color.qPanel
          : NativeWorkspaceTheme.color(hex: activeTheme.bgHex),
        in: RoundedRectangle(cornerRadius: 9)
      )
      .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
    }
  }
}
