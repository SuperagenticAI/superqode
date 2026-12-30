import SwiftUI

/// Overrides belong to this workflow only. Never modify a vendor CLI's preferences.
struct QuorumAgentOptions {
  static let fastGrok = "grok-4.7-build-fast"
  static let efforts = [
    "codex": ["low", "medium", "high", "xhigh"],
    "grok": ["low", "medium", "high"],
    "antigravity": ["none", "low", "medium", "high", "xhigh", "max"],
    "claude": ["low", "medium", "high", "max"],
  ]
  var timeout = 600
  var models: [String: String] = [:]
  var effort: [String: String] = [:]

  func model(_ id: String, guest: Bool) -> String {
    models[id] ?? (guest && id == "grok" ? Self.fastGrok : "")
  }

  func reasoning(_ id: String, guest: Bool) -> String {
    effort[id] ?? (guest && id == "grok" ? "low" : "")
  }

  mutating func useDefaultModels(for members: [String]) {
    // Explicitly opt out of the VM Grok preset without resetting reasoning.
    for id in members where Self.efforts[id] != nil { models[id] = "" }
  }

  func parameters(_ members: [String], guest: Bool) -> [String: [String: String]] {
    var result: [String: [String: String]] = [:]
    for id in members where Self.efforts[id] != nil {
      let name = model(id, guest: guest).trimmingCharacters(in: .whitespacesAndNewlines)
      let level = reasoning(id, guest: guest)
      if !name.isEmpty { result[id, default: [:]]["model"] = name }
      if !level.isEmpty { result[id, default: [:]]["reasoning_effort"] = level }
    }
    return result
  }

  func key(_ members: [String], guest: Bool) -> String {
    let data = try? JSONEncoder.sorted.encode(parameters(members, guest: guest))
    return String(timeout) + "|" + (data?.base64EncodedString() ?? "")
  }
}

private extension JSONEncoder {
  static var sorted: JSONEncoder {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    return encoder
  }
}

/// This control stays with the selected agent even when its role changes.
struct QuorumReasoningPicker: View {
  @Binding var options: QuorumAgentOptions
  let id: String
  let guest: Bool

  var body: some View {
    if let levels = QuorumAgentOptions.efforts[id] {
      HStack(spacing: 6) {
        Text("Reasoning")
          .font(.system(size: 12, weight: .medium)).foregroundStyle(.secondary)
          .fixedSize()
        Picker("\(agentShortName(id)) reasoning effort", selection: Binding(
          get: { options.reasoning(id, guest: guest) },
          set: { options.effort[id] = $0 }
        )) {
          Text("CLI default").tag("")
          ForEach(levels, id: \.self) { level in
            Text(level == "xhigh" ? "Extra high" : level.capitalized).tag(level)
          }
        }
        .pickerStyle(.menu).labelsHidden().controlSize(.regular)
        .font(.system(size: 12.5))
        .frame(width: 112)
        .accessibilityIdentifier("quorum.reasoning.\(id)")
        .help("Reasoning effort for \(agentShortName(id)) in this workflow")
      }
    }
  }
}

struct QuorumAgentSettings: View {
  @Binding var options: QuorumAgentOptions
  let members: [String]
  let guest: Bool
  let wallSeconds: Int
  @State private var expanded = false

  private var supported: [String] {
    members.filter { QuorumAgentOptions.efforts[$0] != nil }
  }

  private func row(_ id: String) -> some View {
    let name = agentShortName(id)
    let model = Binding(get: { options.model(id, guest: guest) }, set: { options.models[id] = $0 })
    return HStack(spacing: 8) {
      QuorumMemberMark(id: id, seat: [:], size: 20)
      Text(name).frame(width: 98, alignment: .leading)
      TextField("CLI default", text: model)
        .textFieldStyle(.roundedBorder)
        .accessibilityLabel("\(name) model")
      if id == "grok" {
        Menu {
          Button("CLI default") { model.wrappedValue = "" }
          Button("Grok 4.7 Build Fast") { model.wrappedValue = QuorumAgentOptions.fastGrok }
          Button("Grok 4.7") { model.wrappedValue = "grok-4.7" }
        } label: { Image(systemName: "chevron.down") }
        .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize().accessibilityLabel("Choose Grok model")
      }
    }
  }

  var body: some View {
    DisclosureGroup(isExpanded: $expanded) {
      VStack(alignment: .leading, spacing: 10) {
        if !supported.isEmpty {
          Text("Model overrides").font(.subheadline.weight(.semibold))
          ForEach(supported, id: \.self) { row($0) }
          Button("Use CLI model defaults") {
            options.useDefaultModels(for: supported)
          }
          .controlSize(.small)
          .disabled(supported.allSatisfy { options.model($0, guest: guest).isEmpty })
          Divider()
        }
        Picker("Time per call", selection: $options.timeout) {
          ForEach([120, 300, 600, 900, 1800], id: \.self) { seconds in
            Text("\(seconds / 60) min").tag(seconds)
          }
        }.fixedSize()
        Text("Each call is limited by the remaining \(wallSeconds / 60)-minute workflow budget.")
          .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }.padding(.top, 6)
    } label: {
      HStack {
        Label("Advanced settings", systemImage: "slider.horizontal.3").font(.headline)
        Spacer()
        Text((supported.isEmpty ? "" : "Models · ") + "\(options.timeout / 60) min per call")
          .font(.callout).foregroundStyle(.secondary)
      }
    }
    .accessibilityIdentifier("quorum.agentSettings")
  }
}
