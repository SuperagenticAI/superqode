import SwiftUI

/// A scrollable plain-text editor for prose. Return is always a newline.
/// Keep short identifiers, paths, searches and confidential entries in native fields.
struct WritingField<Footer: View>: View {
  enum Size {
    case goal, standard, note
    var height: CGFloat {
      switch self {
      case .goal: 148
      case .standard: 112
      case .note: 82
      }
    }
    var font: Font { .system(size: self == .goal ? 17 : 15) }
  }

  private let placeholder: String
  @Binding private var text: String
  private let size: Size
  private let label: String
  private let footer: Footer
  @FocusState private var editing: Bool
  @Environment(\.colorSchemeContrast) private var contrast
  @Environment(\.isEnabled) private var enabled

  init(_ placeholder: String, text: Binding<String>, size: Size = .standard, label: String? = nil,
       @ViewBuilder footer: () -> Footer) {
    self.placeholder = placeholder
    _text = text
    self.size = size
    self.label = label ?? placeholder
    self.footer = footer()
  }

  var body: some View {
    let shape = RoundedRectangle(cornerRadius: size == .goal ? 16 : 11, style: .continuous)
    let inset: CGFloat = size == .goal ? 14 : 10
    VStack(alignment: .leading, spacing: 0) {
      TextEditor(text: $text)
        .font(size.font)
        .foregroundStyle(.primary)
        .scrollContentBackground(.hidden)
        .focused($editing)
        .accessibilityLabel(label)
        .overlay(alignment: .topLeading) {
          if text.isEmpty {
            Text(placeholder).font(size.font)
              .foregroundStyle(.secondary).multilineTextAlignment(.leading)
              .padding(.horizontal, 5).allowsHitTesting(false).accessibilityHidden(true)
          }
        }
        .padding(inset)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .frame(height: size.height)
      if Footer.self != EmptyView.self {
        Divider().padding(.horizontal, inset)
        footer.controlSize(.large).font(.system(size: 14))
          .padding(.horizontal, inset).padding(.vertical, 10)
      }
    }
    .background(Color.primary.opacity(enabled ? 0.045 : 0.025), in: shape)
    .overlay {
      shape.strokeBorder(editing ? Color(nsColor: .keyboardFocusIndicatorColor) :
        Color.primary.opacity(contrast == .increased ? 0.56 : 0.20), lineWidth: editing ? 2 : 1)
        .allowsHitTesting(false)
    }
  }
}

extension WritingField where Footer == EmptyView {
  init(_ placeholder: String, text: Binding<String>, size: Size = .standard, label: String? = nil) {
    self.init(placeholder, text: text, size: size, label: label) { EmptyView() }
  }
}

/// Both Quorum entry points hand the exact draft to the workflow for review.
struct QuorumGoalComposer: View {
  @Binding var goal: String
  var hint: String
  var allowEmpty = false
  var preview: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      Label("What would you like to change?", systemImage: "checkmark.shield")
        .font(.title2.weight(.semibold))
      WritingField("Fix a bug, add a feature or review a plan", text: $goal, size: .goal, label: "Quorum goal") {
        HStack(spacing: 16) {
          Text(hint).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
          Spacer(minLength: 0)
          Button(action: preview) {
            Label("Preview team", systemImage: "person.2.fill").fontWeight(.semibold)
          }
          .buttonStyle(.borderedProminent).fixedSize()
          .disabled(!allowEmpty && goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
      }.accessibilityIdentifier("quorum.goal")
    }
  }
}
