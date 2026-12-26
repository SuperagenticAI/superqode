import SwiftUI

/// The one Local AI Start view used by every entry point: the sidebar Local AI
/// screen, the welcome screen, the start grid tile, the Connect sheet and the
/// harness-first path. The model drives the suggested native harness.
/// Engine management and the model library have dedicated tabs.
/// Advanced tools live on the separate Advanced tab.
struct LocalAIStartView: View {
  let project: String
  /// The Connect sheet uses a shorter header.
  var compact = false
  var active = true
  var dismissOnConnect = false
  /// A harness picked first in Connect is preset in the harness menu.
  var preferredHarness = ""
  var form: InstalledLocalDraft?
  var openProject: (() -> Void)?
  var openAdvanced: ((String) -> Void)?

  var body: some View {
    InstalledLocalModelPicker(
      project: project, dismissOnUse: dismissOnConnect, active: active,
      preferredHarness: preferredHarness, form: form, openProject: openProject,
      layout: .start, compact: compact, openAdvanced: openAdvanced
    )
    .id(project)
  }
}

extension View {
  func localSetupSurface() -> some View {
    self.padding(16).frame(maxWidth: .infinity, alignment: .leading)
      .background {
        RoundedRectangle(cornerRadius: 15, style: .continuous)
          .fill(LinearGradient(colors: [.teal.opacity(0.14), .blue.opacity(0.065)],
            startPoint: .topLeading, endPoint: .bottomTrailing))
      }
      .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous).stroke(.teal.opacity(0.32)))
      .accessibilityElement(children: .contain).accessibilityIdentifier("local.setup")
  }
}

struct LocalModelMark: View {
  let model: String
  let size: CGFloat
  private var provider: String? {
    let name = model.lowercased().split(separator: "/").last.map(String.init) ?? ""
    return [("qwen", "qwen-intl"), ("gemma", "google"), ("mistral", "mistral"), ("devstral", "mistral"),
      ("deepseek", "deepseek"), ("llama", "meta"), ("kimi", "moonshot"),
      ("nemotron", "nvidia"), ("gpt-oss", "openai")].first { name.hasPrefix($0.0) }?.1
  }
  var body: some View {
    Group {
      if let provider {
        ProviderMark(providerID: provider)
      } else {
        Image(systemName: "cpu").resizable().scaledToFit().foregroundStyle(.teal)
      }
    }.padding(size * 0.18).frame(width: size, height: size)
      .background(Color.primary.opacity(0.065), in: RoundedRectangle(cornerRadius: size * 0.25))
      .accessibilityHidden(true)
  }
}
