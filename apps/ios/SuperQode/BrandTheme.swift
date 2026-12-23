import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// Original mark and palette from the macOS app's BrandTheme.swift.
enum CompanionTheme {
  static let purple = Color(red: 124 / 255, green: 31 / 255, blue: 232 / 255)
  static let pink = Color(red: 233 / 255, green: 25 / 255, blue: 140 / 255)
  static let orange = Color(red: 1, green: 164 / 255, blue: 0)
  static let gradient = LinearGradient(
    colors: [purple, pink, orange], startPoint: .bottomLeading, endPoint: .topTrailing)
  /// Same readable text gradient as the Mac working card.
  static func textGradient(_ scheme: ColorScheme) -> LinearGradient {
    LinearGradient(
      colors: scheme == .dark
        ? [
          Color(red: 0.933, green: 0.894, blue: 1),
          Color(red: 1, green: 0.890, blue: 0.945),
          Color(red: 1, green: 0.945, blue: 0.831),
        ]
        : [
          Color(red: 0.392, green: 0.082, blue: 0.733),
          Color(red: 0.667, green: 0.067, blue: 0.396),
          Color(red: 0.592, green: 0.341, blue: 0),
        ],
      startPoint: .leading, endPoint: .trailing)
  }
  static var background: Color {
    CompanionPalette.current().backgroundColor
  }
  static var panel: Color {
    CompanionPalette.current().panelColor
  }
  static let accent = Color(uiColor: UIColor {
    $0.userInterfaceStyle == .dark
      ? UIColor(red: 0.74, green: 0.53, blue: 1, alpha: 1)
      : UIColor(red: 100 / 255, green: 21 / 255, blue: 187 / 255, alpha: 1)
  })
  static let warning = Color(uiColor: UIColor {
    $0.userInterfaceStyle == .dark
      ? UIColor(red: 1, green: 0.73, blue: 0.41, alpha: 1)
      : UIColor(red: 0.58, green: 0.31, blue: 0, alpha: 1)
  })
  static func harnessColor(_ name: String) -> Color {
    let lower = name.lowercased()
    if lower.contains("claude") { return .orange }
    if lower.contains("qwen") || lower.contains("gemma") { return accent }
    if lower.contains("codex") || lower.contains("openai") { return .blue }
    if lower.contains("deepseek") { return .blue }
    if lower.contains("glm") || lower.contains("kimi") { return .pink }
    return accent
  }
  /// Third-party harness logos can be swapped for a generic symbol, for example if App Review
  /// asks for it. Build with the STORE_GENERIC_HARNESS_ICONS Swift flag, or set
  /// SQGenericHarnessIcons to YES in Info.plist. The Store build ships with it set to YES.
  static let genericHarnessIcons: Bool = {
    #if STORE_GENERIC_HARNESS_ICONS
    return true
    #else
    return Bundle.main.object(forInfoDictionaryKey: "SQGenericHarnessIcons") as? Bool ?? false
    #endif
  }()

  static func harnessAsset(_ name: String) -> String? {
    let lower = name.lowercased()
    if ["core", "no-tool", "pipy", "codegem", "systemone", "superqode", "workbench", "rlm", "silicon"].contains(lower) { return "BrandMark" }
    if genericHarnessIcons { return nil }
    if let exact = BundledAgentIcons.assets[lower] { return exact }
    for key in ["qwen", "claude", "codex", "gemini", "glm", "kimi", "opencode", "copilot"] {
      if lower.contains(key), let asset = BundledAgentIcons.assets[key == "glm" ? "glm-acp-agent" : key] { return asset }
    }
    return nil
  }
}

/// Curated iOS workspace palette matching Mac themes with local override.
struct CompanionPalette: Identifiable, Equatable {
  let id: String
  let name: String
  let appearance: String
  let bgHex: String
  let panelHex: String

  static let preferenceKey = "companionWorkspacePalette"
  static let defaultID = "superqode"

  static let curated: [CompanionPalette] = [
    CompanionPalette(id: "superqode", name: "SuperQode · System", appearance: "system", bgHex: "", panelHex: ""),
    CompanionPalette(id: "paper-light", name: "Paper Light", appearance: "light", bgHex: "#faf8f5", panelHex: "#f2eee8"),
    CompanionPalette(id: "nordic-snow", name: "Nordic Snow", appearance: "light", bgHex: "#eceff4", panelHex: "#e5e9f0"),
    CompanionPalette(id: "ayu-mirage", name: "Ayu Mirage", appearance: "dark", bgHex: "#1f2430", panelHex: "#262c3a"),
    CompanionPalette(id: "saffron-cavern", name: "Saffron Cavern", appearance: "dark", bgHex: "#1a1714", panelHex: "#24201b"),
    CompanionPalette(id: "tokyonight", name: "Tokyo Night", appearance: "dark", bgHex: "#1a1b26", panelHex: "#24283b"),
    CompanionPalette(id: "nord", name: "Nord", appearance: "dark", bgHex: "#2e3440", panelHex: "#3b4252"),
  ]

  static func current(defaults: UserDefaults = .standard) -> CompanionPalette {
    let saved = defaults.string(forKey: preferenceKey) ?? defaultID
    return curated.first(where: { $0.id == saved }) ?? curated[0]
  }

  private static func parse(_ hex: String) -> UIColor? {
    let raw = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
    guard raw.count == 6, let value = UInt32(raw, radix: 16) else { return nil }
    return UIColor(
      red: CGFloat((value >> 16) & 255) / 255,
      green: CGFloat((value >> 8) & 255) / 255,
      blue: CGFloat(value & 255) / 255,
      alpha: 1
    )
  }

  var backgroundColor: Color {
    if let parsed = Self.parse(bgHex) { return Color(uiColor: parsed) }
    return Color(uiColor: UIColor { $0.userInterfaceStyle == .dark ? .black : .white })
  }

  var panelColor: Color {
    if let parsed = Self.parse(panelHex) { return Color(uiColor: parsed) }
    return Color(uiColor: UIColor {
      $0.userInterfaceStyle == .dark
        ? UIColor(white: 0.045, alpha: 1) : UIColor(white: 0.97, alpha: 1)
    })
  }
}

struct SuperQodeMark: View {
  var size: CGFloat = 32
  var body: some View {
    Image("BrandMark").resizable().scaledToFit().frame(width: size, height: size)
      .accessibilityLabel("SuperQode")
  }
}

struct SuperQodeWordmark: View {
  var compact = false
  var body: some View {
    HStack(spacing: 10) {
      SuperQodeMark(size: compact ? 24 : 34)
      Text("SUPERQODE").font(compact ? Font.footnote.bold() : Font.callout.bold())
        .tracking(1.1).foregroundStyle(.primary)
    }.accessibilityElement(children: .ignore).accessibilityLabel("SuperQode")
  }
}

/// Same 4pt sweep as the macOS app: purple, pink, then orange, moving left to right.
/// The track is laid out first so the sweep is given that exact size. A canvas or a
/// geometry reader outside this track was left at zero height, which showed only the grey line.
struct ThinkingBar: View {
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  var body: some View {
    Capsule()
      .fill(Color.primary.opacity(0.07))
      .frame(maxWidth: .infinity)
      .frame(height: 4)
      .overlay {
        if reduceMotion {
          Capsule().fill(CompanionTheme.accent.opacity(0.85))
        } else {
          TimelineView(.animation(minimumInterval: 1.0 / 30)) { timeline in
            let phase = timeline.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 2) / 2
            GeometryReader { geo in
              let width = max(geo.size.width, 1)
              let sweep = max(width * 0.46, 36)
              Capsule()
                .fill(LinearGradient(
                  colors: [CompanionTheme.purple, CompanionTheme.pink, CompanionTheme.orange],
                  startPoint: .leading,
                  endPoint: .trailing))
                .frame(width: sweep, height: max(geo.size.height, 4))
                .offset(x: (width + sweep) * phase - sweep)
            }
          }
        }
      }
      .clipShape(Capsule())
      .accessibilityHidden(true)
  }
}

private struct CompanionBrandText: ViewModifier {
  @Environment(\.colorScheme) private var scheme
  @Environment(\.colorSchemeContrast) private var contrast
  func body(content: Content) -> some View {
    content.foregroundStyle(
      contrast == .increased
        ? AnyShapeStyle(Color.primary) : AnyShapeStyle(CompanionTheme.textGradient(scheme)))
  }
}

struct WorkingStatusText: View {
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  var body: some View {
    Group {
      if reduceMotion {
        Text("Working…")
      } else {
        TimelineView(.animation(minimumInterval: 0.5)) { timeline in
          let dots = Int(timeline.date.timeIntervalSinceReferenceDate * 2) % 3 + 1
          Text("Working" + String(repeating: ".", count: dots))
        }
      }
    }
    .frame(minWidth: 78, alignment: .leading)
    .accessibilityElement(children: .ignore)
    .accessibilityLabel("Working")
  }
}

struct CompanionWorkingCard: View {
  let status: String
  var activity = ""
  var started: Date? = nil
  var waitingSince: Date? = nil
  var planSummary = ""
  var body: some View {
    let waiting = status == "needs_approval"
    let stopping = status == "cancelling"
    let label = waiting ? "Waiting for permission" : stopping ? "Stopping agent" : "Working"
    HStack(alignment: .top, spacing: 12) {
      SuperQodeMark(size: 25)
      VStack(alignment: .leading, spacing: 8) {
        HStack(spacing: 8) {
          if waiting || stopping {
            Text(label).font(.footnote.weight(.semibold)).modifier(CompanionBrandText())
          } else {
            WorkingStatusText().font(.footnote.weight(.semibold)).modifier(CompanionBrandText())
          }
          Spacer(minLength: 4)
          if waiting, let since = waitingSince {
            LiveElapsedText(prefix: "Waiting ", since: since, compact: true)
              .font(.caption2.weight(.medium))
              .foregroundStyle(CompanionTheme.warning)
          } else if let since = started {
            LiveElapsedText(prefix: "", since: since)
              .font(.caption2.weight(.medium))
              .foregroundStyle(.secondary)
          }
        }
        if !waiting { ThinkingBar() }
        if !planSummary.isEmpty && !waiting {
          Text(planSummary)
            .font(.caption)
            .foregroundStyle(.secondary)
            .lineLimit(1)
        }
        if waiting || stopping || !activity.isEmpty {
          Text(waiting ? "Waiting for your approval" : stopping ? "Waiting for the agent to stop" : activity)
            .font(.caption.monospaced())
            .foregroundStyle(.secondary)
            .lineLimit(3)
            .fixedSize(horizontal: false, vertical: true)
        }
      }
      .frame(maxWidth: .infinity, alignment: .leading)
    }
    .padding(16)
    .frame(maxWidth: .infinity, alignment: .leading)
    .background(CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(CompanionTheme.accent.opacity(0.12)))
    .accessibilityElement(children: .combine)
    .accessibilityLabel(label)
  }
}

struct CompanionPrimaryButton: ButtonStyle {
  @Environment(\.isEnabled) private var enabled
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  func makeBody(configuration: Configuration) -> some View {
    configuration.label.font(.body.weight(.semibold)).foregroundStyle(enabled ? Color.white : Color.secondary)
      .frame(maxWidth: .infinity).padding(.vertical, 14).padding(.horizontal, 16)
      .background(enabled ? CompanionTheme.purple : CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 16))
      .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(Color.primary.opacity(enabled ? 0 : 0.15)))
      .opacity(configuration.isPressed && enabled ? 0.85 : 1)
      .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: configuration.isPressed)
  }
}

struct CompanionCard<Content: View>: View {
  let content: Content
  @Environment(\.colorSchemeContrast) private var contrast
  init(@ViewBuilder content: () -> Content) { self.content = content() }
  var body: some View {
    VStack(alignment: .leading, spacing: 14) { content }
      .frame(maxWidth: .infinity, alignment: .leading).padding(18)
      .background(CompanionTheme.panel, in: RoundedRectangle(cornerRadius: 20))
      .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(Color.primary.opacity(contrast == .increased ? 0.4 : 0.12)))
  }
}

struct HarnessMark: View {
  let name: String
  var iconKey: String = ""
  var size: CGFloat = 16
  private var asset: String? {
    let key = iconKey.lowercased()
    if key == "superqode" || ["core", "no-tool", "pipy", "codegem", "systemone", "workbench", "rlm", "silicon"].contains(key) {
      return "BrandMark"
    }
    if CompanionTheme.genericHarnessIcons { return nil }
    if let exact = BundledAgentIcons.assets[key] { return exact }
    return CompanionTheme.harnessAsset(iconKey.isEmpty ? name : iconKey)
  }
  private var coloured: Bool {
    guard let asset else { return false }
    return asset == "BrandMark" || BundledAgentIcons.brandColoured.contains(asset)
  }
  var body: some View {
    Group {
      if let asset, let image = HarnessMarkImage.fitted(asset, side: size, coloured: coloured) {
        Image(uiImage: image)
          .foregroundStyle(coloured ? Color.primary : CompanionTheme.harnessColor(name))
      } else {
        Image(systemName: "cpu").resizable().scaledToFit().foregroundStyle(.secondary)
      }
    }
    .frame(width: size, height: size)
    .clipped()
    .accessibilityHidden(true)
  }
}

/// Menu labels draw an image at its point size. Fit the asset to the badge so a
/// large PNG, such as Antigravity, does not fill the discussion.
enum HarnessMarkImage {
  private static var cache: [String: UIImage] = [:]
  static func fitted(_ asset: String, side: CGFloat, coloured: Bool) -> UIImage? {
    let side = max(side, 1)
    let key = "\(asset):\(Int(side.rounded())):\(coloured)"
    if let cached = cache[key] { return cached }
    guard let image = UIImage(named: asset), let cg = image.cgImage, cg.width > 0 else { return nil }
    let fitted = UIImage(cgImage: cg, scale: CGFloat(cg.width) / side, orientation: image.imageOrientation)
      .withRenderingMode(coloured ? .alwaysOriginal : .alwaysTemplate)
    cache[key] = fitted
    return fitted
  }
}

/// Harness and model for a shared project. The share nickname is not the workspace name.
func companionConnectionTitle(_ profile: RemoteRecord) -> String {
  let harness = profile.text("harness")
  let tail = harness.split(separator: ":").last.map(String.init) ?? harness
  let name = tail.replacingOccurrences(of: "-", with: " ").capitalized
  let model = profile.text("model")
  if name.isEmpty { return profile.text("name") }
  if model.isEmpty || profile.text("provider") == "agent" { return name }
  return name + " · " + model
}

struct HarnessBadge: View {
  let name: String
  var iconKey: String = ""
  var body: some View {
    let color = CompanionTheme.harnessColor(name)
    HStack(spacing: 6) {
      HarnessMark(name: name, iconKey: iconKey, size: 16)
      Text(name).lineLimit(1).foregroundStyle(color)
    }.font(.caption.weight(.semibold))
      .padding(.horizontal, 10).padding(.vertical, 6)
      .background(color.opacity(0.12), in: Capsule())
      .accessibilityElement(children: .combine)
  }
}

struct HarnessChoiceSection: Identifiable {
  let id: String
  let title: String
  let subtitle: String
  let rows: [RemoteRecord]
}

enum HarnessChoiceGroup {
  /// Connect on the Mac: subscription, your model, SuperQode harnesses, ACP, then protocols.
  static let order: [(id: String, title: String, subtitle: String)] = [
    ("harness", "SuperQode native", "Uses a model already connected on your Mac."),
    ("subscription", "Connected subscriptions", "Vendor plans you sign in to with your own account."),
    ("model", "Connect a model", "Open harnesses. Connect with your API key or a local model."),
    ("acp", "ACP agents", "Agents that speak Agent Client Protocol."),
    ("protocol", "Agent protocols", "Reach a remote agent with A2A or UHP."),
  ]
  static func groupID(_ row: RemoteRecord) -> String {
    let explicit = row.text("group")
    if order.contains(where: { $0.id == explicit }) { return explicit }
    let id = row.id
    if id.hasPrefix("remote:") { return "protocol" }
    if id.hasPrefix("attach:") { return "model" }
    if id.hasPrefix("connection:") { return "subscription" }
    if id.hasPrefix("acp:") { return "acp" }
    return "harness"
  }
  /// Missing means an older payload. A false value still needs Connect on the Mac.
  static func readyOnMac(_ choice: RemoteRecord) -> Bool {
    guard choice.raw["available"] != nil else { return true }
    return choice.flag("available")
  }
  /// SuperQode harnesses need a model the Mac already has. Subscriptions and ACP agents bring their own.
  static func needsConnectedModel(_ choice: RemoteRecord, profile: RemoteRecord?) -> Bool {
    guard groupID(choice) == "harness" else { return false }
    let provider = profile?.text("provider") ?? ""
    let model = profile?.text("model") ?? ""
    return model.isEmpty || provider.isEmpty || provider == "agent"
  }
  /// SuperQode's own harnesses, in display order. Workbench is recommended.
  /// Third-party integrations and RLM variants are not offered on the phone.
  static let nativeOrder = [
    "workbench", "systemone", "core", "pipy", "rlm",
    "no-tool", "apple-local", "codegem", "silicon",
  ]
  static let recommendedHarness = "workbench"
  static func isRecommended(_ row: RemoteRecord) -> Bool {
    row.id == recommendedHarness || row.flag("recommended")
  }
  /// Native rows limited to `nativeOrder` and sorted by it; other groups untouched.
  static func curated(_ rows: [RemoteRecord]) -> [RemoteRecord] {
    let rank = Dictionary(uniqueKeysWithValues: nativeOrder.enumerated().map { ($1, $0) })
    let native = rows
      .filter { groupID($0) == "harness" && rank[$0.id] != nil }
      .sorted { rank[$0.id, default: 0] < rank[$1.id, default: 0] }
    return native + rows.filter { groupID($0) != "harness" }
  }
  static func sections(_ rows: [RemoteRecord]) -> [HarnessChoiceSection] {
    let rows = curated(rows)
    let known = Set(order.map(\.id))
    var buckets: [String: [RemoteRecord]] = [:]
    var other: [RemoteRecord] = []
    for row in rows {
      let group = groupID(row)
      if known.contains(group) { buckets[group, default: []].append(row) }
      else { other.append(row) }
    }
    var result = order.compactMap { item -> HarnessChoiceSection? in
      let grouped = buckets[item.id] ?? []
      guard !grouped.isEmpty else { return nil }
      return HarnessChoiceSection(id: item.id, title: item.title, subtitle: item.subtitle, rows: grouped)
    }
    if !other.isEmpty {
      result.append(HarnessChoiceSection(
        id: "other", title: "Other harnesses",
        subtitle: "Connections from this Mac.", rows: other))
    }
    return result
  }
}

enum CompanionVisuals {
  static func providerEmoji(_ provider: String) -> String {
    let p = provider.lowercased()
    if p.contains("ollama") || p.contains("lmstudio") || p.contains("llamacpp") || p.contains("vllm") || p == "local" { return "🦙" }
    if p.contains("alibaba") || p.contains("qwen") || p.contains("dashscope") { return "☁️" }
    if p.contains("doubleword") { return "⚡️" }
    if p.contains("moonshot") || p.contains("kimi") { return "🌙" }
    if p.contains("google") || p.contains("gemini") { return "🔵" }
    if p.contains("anthropic") || p.contains("claude") { return "🟠" }
    if p.contains("openai") || p.contains("codex") { return "🟢" }
    if p.contains("antigravity") { return "🟣" }
    if p.contains("deepseek") { return "🐋" }
    if p.contains("copilot") || p.contains("github") { return "🐙" }
    if p.contains("openrouter") || p.contains("opencode") { return "🌐" }
    return "✨"
  }
}

struct MacModelChoiceList: View {
  let choices: [RemoteRecord]
  var currentProvider = ""
  var currentModel = ""
  let onPick: (RemoteRecord) -> Void
  @State private var query = ""
  @State private var showUnconfigured = false

  private struct ProviderSection: Identifiable {
    let id: String
    let title: String
    let emoji: String
    let local: Bool
    let configured: Bool
    let rows: [RemoteRecord]
  }

  private var filtered: [RemoteRecord] {
    let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !q.isEmpty else { return choices }
    return choices.filter {
      $0.text("model").localizedCaseInsensitiveContains(q)
        || $0.text("provider").localizedCaseInsensitiveContains(q)
        || $0.text("provider_name").localizedCaseInsensitiveContains(q)
        || $0.text("name").localizedCaseInsensitiveContains(q)
    }
  }

  private func buildSections(from items: [RemoteRecord]) -> [ProviderSection] {
    var order: [String] = []
    var buckets: [String: [RemoteRecord]] = [:]
    for row in items {
      let key = row.text("provider", "other")
      if buckets[key] == nil { order.append(key) }
      buckets[key, default: []].append(row)
    }
    let built = order.compactMap { key -> ProviderSection? in
      guard let rows = buckets[key], let first = rows.first else { return nil }
      let label = first.text("provider_name").isEmpty
        ? key.replacingOccurrences(of: "-", with: " ").capitalized
        : first.text("provider_name")
      let isConfigured = first.raw["configured"] == nil ? true : first.flag("configured")
      return ProviderSection(
        id: key,
        title: label,
        emoji: CompanionVisuals.providerEmoji(key),
        local: first.flag("local"),
        configured: isConfigured,
        rows: rows
      )
    }
    return built.sorted { a, b in
      if a.local != b.local { return a.local }
      return false
    }
  }

  private var configuredSections: [ProviderSection] {
    buildSections(from: filtered.filter { $0.raw["configured"] == nil || $0.flag("configured") })
  }

  private var unconfiguredSections: [ProviderSection] {
    buildSections(from: filtered.filter { $0.raw["configured"] != nil && !$0.flag("configured") })
  }

  var body: some View {
    List {
      if configuredSections.isEmpty && unconfiguredSections.isEmpty {
        ContentUnavailableView(
          query.isEmpty ? "No models connected on Mac" : "No matching models",
          systemImage: "cpu",
          description: Text(query.isEmpty ? "Configure a provider API key or Ollama model in SuperQode on your Mac." : "Try another provider or model name.")
        )
      } else {
        ForEach(configuredSections) { section in
          Section {
            ForEach(section.rows) { choice in
              let isSelected = choice.text("provider") == currentProvider && choice.text("model") == currentModel
              Button { onPick(choice) } label: {
                HStack(spacing: 10) {
                  Text(section.emoji).font(.body)
                  VStack(alignment: .leading, spacing: 2) {
                    Text(choice.text("model")).foregroundStyle(.primary).font(.body.weight(isSelected ? .semibold : .regular))
                    Text(section.local ? "Runs locally on Mac" : section.title).font(.caption).foregroundStyle(.secondary)
                  }
                  Spacer(minLength: 8)
                  if isSelected {
                    Image(systemName: "checkmark").foregroundStyle(CompanionTheme.accent).fontWeight(.semibold)
                  }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
              }
              .buttonStyle(.plain)
              .accessibilityElement(children: .combine)
              .accessibilityHint("Uses this model for the conversation")
              .accessibilityIdentifier("model.choice." + choice.text("model"))
            }
          } header: {
            Text("\(section.emoji) \(section.title)")
          }
        }
        if !unconfiguredSections.isEmpty {
          Section {
            DisclosureGroup("Other Mac providers (\(unconfiguredSections.count))", isExpanded: $showUnconfigured) {
              ForEach(unconfiguredSections) { section in
                HStack(spacing: 10) {
                  Text(section.emoji).font(.body)
                  VStack(alignment: .leading, spacing: 2) {
                    Text(section.title).foregroundStyle(.secondary)
                    Text("Add API key in SuperQode on your Mac").font(.caption2).foregroundStyle(.tertiary)
                  }
                  Spacer()
                }
              }
            }
          } footer: {
            Text("API keys stay encrypted in your Mac Keychain and never leave your Mac.")
          }
        }
      }
    }
    .searchable(text: $query, prompt: "Search providers or models")
    .accessibilityIdentifier("model.list")
    .navigationTitle("Model & Provider")
    .navigationBarTitleDisplayMode(.inline)
  }
}

struct MacModelChoiceSheet: View {
  let choices: [RemoteRecord]
  var currentProvider = ""
  var currentModel = ""
  let onPick: (RemoteRecord) -> Void
  @Environment(\.dismiss) private var dismiss
  var body: some View {
    NavigationStack {
      MacModelChoiceList(
        choices: choices,
        currentProvider: currentProvider,
        currentModel: currentModel,
        onPick: onPick
      )
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
      }
    }
  }
}

struct HarnessChoiceLabel: View {
  let choice: RemoteRecord
  var selected = false
  var body: some View {
    HStack(spacing: 12) {
      HarnessMark(name: choice.text("name"), iconKey: choice.text("icon_key"), size: 28)
      VStack(alignment: .leading, spacing: 2) {
        Text(choice.text("name")).foregroundStyle(.primary).lineLimit(1)
        if !HarnessChoiceGroup.readyOnMac(choice) {
          Text("Set up on the Mac").font(.caption).foregroundStyle(.secondary).lineLimit(1)
        } else {
          let detail = choice.text("model").isEmpty ? choice.text("description") : choice.text("model")
          if !detail.isEmpty {
            Text(detail).font(.caption).foregroundStyle(.secondary).lineLimit(2)
          }
        }
      }
      Spacer(minLength: 8)
      if selected { Image(systemName: "checkmark").foregroundStyle(CompanionTheme.accent) }
    }
    .accessibilityElement(children: .combine)
    .accessibilityAddTraits(selected ? [.isSelected] : [])
  }
}

enum CompanionAppearance: String, CaseIterable {
  case system, dark, light
  var scheme: ColorScheme? { self == .system ? nil : self == .dark ? .dark : .light }
  var title: String { rawValue.capitalized }
}

enum PrivateClipboard {
  static func copy(_ text: String) {
    UIPasteboard.general.setItems([[UTType.utf8PlainText.identifier: text]],
      options: [.localOnly: true, .expirationDate: Date().addingTimeInterval(120)])
  }
}

extension View {
  func companionNavigationBrand() -> some View {
    navigationBarTitleDisplayMode(.inline)
      .toolbar { ToolbarItem(placement: .principal) { SuperQodeWordmark(compact: true) } }
  }
}
