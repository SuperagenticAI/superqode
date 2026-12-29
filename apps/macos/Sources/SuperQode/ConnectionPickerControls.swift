import SwiftUI

/// Distinguish the built-in choices during setup while keeping the SuperQode
/// logo for the family in thread history and the connection bar.
struct HarnessBadge: View {
  let id: String
  var size: CGFloat = 30

  static func emoji(for id: String) -> String? {
    switch id {
    case "workbench": "🧰"
    case "core", "superqode": "⚙️"
    case "rlm": "🌀"
    case "rlm-docker", "rlm-hybrid-docker": "🐳"
    case "rlm-monty": "🛡️"
    case "rlm-hybrid": "🔀"
    case "pipy": "🐍"
    case "codegem": "💎"
    case "systemone": "🧠"
    case "silicon": "🔬"
    case "no-tool": "💬"
    default: nil
    }
  }

  var body: some View {
    Group {
      if let mark = Self.emoji(for: id) {
        Text(mark).font(.system(size: size * 0.8))
      } else if id == "apple-local" {
        AppleDeviceMark().fill(.primary).padding(size * 0.14)
      } else {
        Image(systemName: "doc.text").font(.system(size: size * 0.68)).foregroundStyle(Brand.gradient)
      }
    }
    .frame(width: size, height: size)
    .accessibilityHidden(true)
  }
}

struct ConnectionHeading: View {
  let title: String
  let symbol: String
  var font: Font = .headline

  var body: some View {
    HStack(spacing: 8) {
      Image(systemName: symbol).foregroundStyle(Brand.gradient).accessibilityHidden(true)
      Text(title).accessibilityAddTraits(.isHeader)
    }.font(font)
  }
}

struct ConnectionSearchField: View {
  let title: String
  @Binding var text: String

  var body: some View {
    HStack(spacing: 8) {
      Image(systemName: "magnifyingglass").font(.body).foregroundStyle(.secondary).accessibilityHidden(true)
      TextField(title, text: $text).font(.system(size: 15)).textFieldStyle(.plain).accessibilityLabel(title)
      if !text.isEmpty {
        Button { text = "" } label: { Image(systemName: "xmark.circle.fill") }
          .buttonStyle(.plain).foregroundStyle(.secondary).accessibilityLabel("Clear " + title.lowercased())
      }
    }
    .padding(10)
    .background(.primary.opacity(0.055), in: RoundedRectangle(cornerRadius: 7))
  }
}

struct ConnectionCardLabel<Icon: View>: View {
  let title: String
  var subtitle = ""
  var status = ""
  var featured = false
  var showUKFlag = false
  @ViewBuilder var icon: () -> Icon

  var body: some View {
    HStack(spacing: featured ? 16 : 12) {
      icon().accessibilityHidden(true)
      VStack(alignment: .leading, spacing: 3) {
        if showUKFlag {
          HStack(spacing: 5) {
            Text(title)
              .font(featured ? .title3.weight(.semibold) : .system(size: 15, weight: .semibold))
              .lineLimit(1)
              .minimumScaleFactor(0.85)
            BritishFlagMark(width: 15, height: 9)
          }
        } else {
          Text(title)
            .font(featured ? .title3.weight(.semibold) : .system(size: 15, weight: .semibold))
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
        }
        if !subtitle.isEmpty {
          Text(subtitle)
            .font(.callout)
            .foregroundStyle(.secondary)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
        }
        if !status.isEmpty {
          Text(status).font(.caption).foregroundStyle(.secondary)
        }
      }.fixedSize(horizontal: false, vertical: true)
      Spacer(minLength: 0)
      Image(systemName: "chevron.right").font(.callout).foregroundStyle(.tertiary)
        .accessibilityHidden(true)
    }
    .padding(.horizontal, featured ? 16 : 12)
    .padding(.vertical, 8)
    .frame(minHeight: featured ? 76 : (!subtitle.isEmpty ? 72 : 52))
    .contentShape(Rectangle())
  }
}

struct ConnectionChoiceStyle: ButtonStyle {
  @Environment(\.isEnabled) private var enabled
  var selected = false

  func makeBody(configuration: Configuration) -> some View {
    configuration.label
      .opacity(enabled ? 1 : 0.55)
      .modifier(ConnectionCardSurface(selected: selected, pressed: configuration.isPressed))
  }
}

struct ConnectionCardSurface: ViewModifier {
  var selected = false
  var pressed = false
  var outlined = true

  func body(content: Content) -> some View {
    let shape = RoundedRectangle(cornerRadius: 7)
    content
      .foregroundStyle(.primary)
      .background(selected ? Color.qAccent.opacity(0.13) : .primary.opacity(pressed ? 0.11 : 0.045), in: shape)
      .overlay {
        if outlined {
          shape.strokeBorder(selected ? Color.qAccent : .primary.opacity(0.10)).allowsHitTesting(false)
        }
      }
  }
}
