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

  // Match the model family before the registry namespace or quantizer. The
  // serving engine (Ollama, MLX, LM Studio, etc.) does not identify the maker.
  static func provider(for model: String) -> String? {
    let parts = model.lowercased().split(separator: "/").reversed()
    for part in parts {
      let tokens = part.split { !$0.isLetter && !$0.isNumber }
      for (index, token) in tokens.enumerated() {
        switch token {
        case _ where token.hasPrefix("qwen"), "qwq", "qvq": return "qwen-intl"
        case _ where token.hasPrefix("gemma"), "paligemma", "medgemma": return "google"
        case _ where token.hasPrefix("llama"), "codellama": return "meta"
        case "mistral", "mistralai", "mixtral", "ministral", "devstral", "codestral", "pixtral": return "mistral"
        case "deepseek": return "deepseek"
        case "kimi", "moonshotai": return "moonshot"
        case "nemotron", "nvidia": return "nvidia"
        case "gpt" where index + 1 < tokens.count && tokens[index + 1] == "oss": return "openai"
        case "openai": return "openai"
        case _ where token.hasPrefix("glm"), "chatglm", "zhipuai": return "zai"
        case "minimax": return "minimax"
        case "cohere", "cohereforai", "c4ai": return "cohere"
        default: continue
        }
      }
    }
    return nil
  }
  var body: some View {
    Group {
      if let provider = Self.provider(for: model) {
        ProviderMark(providerID: provider)
      } else if let initial = model.split(separator: "/").last?.first(where: \.isLetter) {
        Text(String(initial).uppercased()).font(.system(size: size * 0.43, weight: .bold, design: .rounded))
          .foregroundStyle(Brand.gradient)
      } else {
        Image(systemName: "cpu").resizable().scaledToFit().foregroundStyle(Brand.gradient)
      }
    }.padding(size * 0.18).frame(width: size, height: size)
      .background(Color.primary.opacity(0.065), in: RoundedRectangle(cornerRadius: size * 0.25))
      .accessibilityHidden(true)
  }
}
