import CryptoKit
import SwiftUI
import UniformTypeIdentifiers

struct QuorumFactoryCard: View {
  let info: [String: Any]
  let selected: Bool
  @Binding var useFactoryTeams: Bool
  let stages: [[String: Any]]
  let choose: () -> Void
  let reload: () -> Void
  @State private var expanded = false

  var body: some View {
    let valid = info["valid"] as? Bool == true
    let source = info["stages"] as? [[String: Any]] ?? []
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Button(action: choose) {
          HStack(spacing: 12) {
            Image(systemName: selected ? "checkmark.circle.fill" : "building.2")
              .font(.title2).foregroundStyle(Brand.gradient)
            VStack(alignment: .leading, spacing: 4) {
              Text("Software Factory · " + string(info, "name", "factory.yaml")).font(.headline)
              if valid {
                Text(source.map { string($0, "title") }.joined(separator: " → "))
                  .lineLimit(2).foregroundStyle(.secondary)
              } else {
                Text(string(info, "error")).foregroundStyle(.orange).textSelection(.enabled)
              }
            }
            Spacer()
            if !selected && valid { Text("Use template").foregroundStyle(Color.qAccent) }
          }.contentShape(Rectangle())
        }.buttonStyle(.plain).disabled(!valid).accessibilityIdentifier("quorum.factory.import")
        Button(action: reload) { Image(systemName: "arrow.clockwise") }
          .help("Reload the saved Factory definition").accessibilityLabel("Reload Factory")
      }
      if selected {
        Divider()
        Label("Propose  →  Cross-review  →  Check criteria  →  Repair & vote  →  Stage gate",
              systemImage: "arrow.triangle.2.circlepath").font(.callout.weight(.semibold))
        if source.contains(where: { ($0["quorum"] as? [String: Any])?["checks_only"] as? Bool == true }) {
          Label("Test uses protected SuperGauge checks only. Reviewers vote on the other stages.", systemImage: "checklist")
            .font(.callout.weight(.medium))
        }
        if source.contains(where: { $0["has_quorum"] as? Bool == true }) {
          Toggle("Use the agents saved for each stage", isOn: $useFactoryTeams)
            .onChange(of: useFactoryTeams) { _, value in expanded = value }
        }
        Text((useFactoryTeams ? "The team below fills any unassigned roles. " : "The team below handles every stage in dependency order. ") +
             "Factory checks are review criteria. Only protected SuperGauge checks run automatically.")
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        if !stages.isEmpty {
          DisclosureGroup("Review \(stages.count) Quorum stages", isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 10) {
              ForEach(stages, id: \.projectRowID) { row in
                let gate = row["human_gate"] as? Bool == true
                VStack(alignment: .leading, spacing: 4) {
                  Text("\(string(row, "id")) · \(string(row, "policy")) · \(row["max_rounds"] as? Int ?? 1) rounds" + (gate ? " · Human approval" : "")).bold()
                  let authors = (row["producers"] as? [String] ?? []).joined(separator: ", ")
                  let panel = (row["reviewers"] as? [String] ?? []).joined(separator: ", ")
                  Text("\(authors) → \(panel)").font(.callout.weight(.medium))
                  Text(string(row, "goal")).foregroundStyle(.secondary).textSelection(.enabled)
                }
              }
            }.frame(maxWidth: .infinity, alignment: .leading).padding(.top, 6)
          }
        }
      }
    }
    .padding(14).background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.25)), lineWidth: selected ? 2 : 1))
  }
}

/// Project saves use the engine's revision and overwrite checks. A portable
/// export can only write a different file, including on case-insensitive volumes.
enum FactoryYAMLExport {
  static func savedDefinition(_ info: [String: Any]) throws -> String {
    let path = string(info, "path")
    guard info["valid"] as? Bool == true, !path.isEmpty else {
      throw EngineError(message: "Reload the saved Factory before exporting.")
    }
    let url = URL(fileURLWithPath: path)
    let file = try FileHandle(forReadingFrom: url)
    defer { try? file.close() }
    guard let bytes = try file.read(upToCount: 250_001), bytes.count <= 250_000,
          let yaml = String(data: bytes, encoding: .utf8) else {
      throw EngineError(message: "The Factory must be UTF-8 YAML up to 250 KB.")
    }
    // Python's text-mode inspector normalizes line endings for the digest.
    let text = yaml.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\r", with: "\n")
    let digest = SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
    guard digest == string(info, "digest") else {
      throw EngineError(message: "The saved Factory changed. Reload it in Quorum before exporting.")
    }
    return yaml
  }

  static func write(_ yaml: String, to destination: URL, projectFile: String) throws {
    guard !yaml.isEmpty, !projectFile.isEmpty else { throw EngineError(message: "Preview the Factory first.") }
    let original = URL(fileURLWithPath: projectFile).standardizedFileURL.resolvingSymlinksInPath()
    let target = destination.standardizedFileURL.resolvingSymlinksInPath()
    guard target.path.caseInsensitiveCompare(original.path) != .orderedSame else {
      throw EngineError(message: "Choose a different location. Use Save Factory to update this project.")
    }
    try Data(yaml.utf8).write(to: destination, options: .atomic)
  }
}

struct QuorumFactorySaveSheet: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.dismiss) private var dismiss
  let parameters: [String: Any]
  let source: [String: Any]?
  let saved: () -> Void
  @State private var name = "quorum-workflow"
  @State private var criteria = ""
  @State private var preview = [String: Any]()
  @State private var previewInputs = [String]()
  @State private var requested = false
  @State private var retry = 0
  @State private var saving = false
  @State private var didSave = false
  @State private var openingStudio = false
  @State private var replaceDraft = false
  @State private var failure = ""
  @State private var overwrite = false
  @State private var showDiff = false

  private var exists: Bool { preview["existing_custom"] as? Bool == true }
  private var named: Bool { !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
  private var current: Bool { source != nil || previewInputs == [name, criteria] }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      Label(source == nil ? "Save or export Factory" : "Export Factory", systemImage: "building.2").font(.title2.bold())
      if source == nil {
        Text("Preview your team, review policy, rounds and target. Export a YAML copy or save to .superqode/factory.yaml. The task and machine credentials stay out of the template.")
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        if parameters["checks_only"] as? Bool == true {
          Text("The Test stage keeps its checks-only gate. Choose Verify for an additional team vote.")
            .font(.callout)
        }
        TextField("Factory name", text: $name).textFieldStyle(.roundedBorder).disabled(saving || didSave)
        TextField("Acceptance criteria, one per line (optional)", text: $criteria, axis: .vertical)
          .lineLimit(2...5).textFieldStyle(.roundedBorder).disabled(saving || didSave)
        HStack {
          if didSave {
            Label("Saved to .superqode/factory.yaml", systemImage: "checkmark.circle.fill")
              .foregroundStyle(.green)
          } else if saving {
            ProgressView("Saving Factory…").controlSize(.small)
          } else if !named {
            Text("Enter a Factory name to preview.").foregroundStyle(.secondary)
          } else if !failure.isEmpty && !current {
            Button("Retry preview") { retry += 1 }
          } else if !current {
            ProgressView("Updating preview…").controlSize(.small)
          } else {
            Text("Preview").font(.headline)
          }
          Spacer()
          if exists {
            Picker("View", selection: $showDiff) {
              Text("Changes").tag(true)
              Text("YAML").tag(false)
            }.labelsHidden().pickerStyle(.segmented).frame(width: 175)
          }
        }
      } else {
        Text("Export the saved .superqode/factory.yaml, including custom stages, checks and routes. Temporary team selections only apply to this run.")
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
      ScrollView([.horizontal, .vertical]) {
        Text(verbatim: string(preview, showDiff ? "diff" : "yaml"))
          .font(.system(.callout, design: .monospaced)).textSelection(.enabled).padding(12)
          .opacity(current ? 1 : 0.45)
      }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
      if exists && !didSave {
        Toggle("Allow project save to replace the existing Factory, including custom stages, routes and checks", isOn: $overwrite)
          .disabled(!current || saving)
      }
      Text("Run with Quorum Loop uses the saved rounds. Native Factory trials use up to two iterations. Review routes and checks before using subscription agents.")
        .font(.caption).foregroundStyle(.secondary)
      HStack {
        Button(didSave ? "Done" : "Cancel") { dismiss() }.keyboardShortcut(.cancelAction).disabled(saving)
        Spacer()
        Button("Export YAML…", action: exportCopy)
          .accessibilityIdentifier("quorum.factory.export")
          .disabled(saving || !current || string(preview, "yaml").isEmpty)
        if didSave {
          nativeButton("quorum.factory.openStudio", action: { openStudio() },
                       title: "Open in Factory Studio", highlighted: true) { Text("Open in Factory Studio") }
        } else if source == nil {
          let title = exists ? "Replace Factory" : "Save Factory"
          nativeButton("quorum.factory.save", action: save, title: title, highlighted: true) { Text(title) }
            .disabled(saving || !current || string(preview, "preview_digest").isEmpty || (exists && !overwrite))
        }
      }
    }
    .padding(22).frame(width: 690, height: min(680, (NSScreen.main?.visibleFrame.height ?? 860) - 90))
    .disabled(openingStudio)
    .interactiveDismissDisabled(saving || openingStudio)
    .confirmationDialog("Replace the draft in Factory Studio?", isPresented: $replaceDraft, titleVisibility: .visible) {
      Button("Replace draft", role: .destructive) { openStudio(confirmed: true) }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text("Opening the saved Factory will replace your unsaved Studio draft.")
    }
    .task(id: [name, criteria, String(retry)]) {
      if let source {
        do {
          preview = ["path": string(source, "path"), "yaml": try FactoryYAMLExport.savedDefinition(source)]
        } catch { failure = error.localizedDescription }
      } else { await refreshPreview() }
    }
  }

  private func openStudio(confirmed: Bool = false) {
    guard didSave, !openingStudio, app.projectID == string(parameters, "project") else { return }
    let studio = app.factoryStudio
    studio.enter(app.projectID)
    guard !studio.busy else {
      failure = "Wait for Factory Studio to finish its current operation."
      return
    }
    let digest = SHA256.hash(data: Data(studio.text.utf8)).map { String(format: "%02x", $0) }.joined()
    let changed = (!studio.text.isEmpty || !studio.expectedFileDigest.isEmpty)
      && studio.text != string(preview, "yaml") && digest != studio.expectedFileDigest
    if !confirmed && (changed || studio.canApplyProposal) {
      replaceDraft = true
      return
    }
    // Studio keeps its previous draft when navigating between sections.
    // Reload through its regular open path to pick up the new file digest.
    openingStudio = true
    Task {
      defer { openingStudio = false }
      await studio.load(engine: app.engine, showMessage: false)
      guard studio.project == app.projectID, app.projectID == string(parameters, "project") else { return }
      guard studio.failure.isEmpty else { failure = studio.failure; return }
      studio.navigation.select("Definition")
      dismiss()
      app.section = "Factory Studio"
    }
  }

  private func exportCopy() {
    let panel = NSSavePanel()
    panel.allowedContentTypes = [.yaml]
    panel.nameFieldStringValue = "factory.yaml"
    panel.message = "Save a portable copy of this Factory definition."
    guard panel.runModal() == .OK, let url = panel.url else { return }
    do {
      try FactoryYAMLExport.write(string(preview, "yaml"), to: url, projectFile: string(preview, "path"))
      app.notice = "Exported Factory to \(url.path)"
      dismiss()
    } catch { failure = error.localizedDescription }
  }

  private func request(save: Bool) -> [String: Any] {
    var params = parameters
    params["name"] = name
    params["acceptance_criteria"] = criteria.components(separatedBy: .newlines)
    params["max_iterations"] = parameters["max_rounds"]
    params["auto_repair"] = (parameters["max_rounds"] as? Int ?? 1) > 1
    params["confirmed"] = save
    params["overwrite_custom"] = save && overwrite
    if save { params["preview_digest"] = preview["preview_digest"] }
    return params
  }

  private func refreshPreview() async {
    let inputs = [name, criteria]
    previewInputs = []
    overwrite = false
    failure = ""
    guard named else { preview = [:]; return }
    let debounce = requested
    requested = true
    do {
      if debounce { try await Task.sleep(for: .milliseconds(300)) }
      try Task.checkCancellation()
      let reply = try await app.engine.call("quorum.factory.preview", request(save: false))
      guard !Task.isCancelled, inputs == [name, criteria] else { return }
      guard let next = reply as? [String: Any], !string(next, "yaml").isEmpty,
            !string(next, "preview_digest").isEmpty else {
        throw EngineError(message: "Couldn’t generate the Factory preview.")
      }
      preview = next
      previewInputs = inputs
      showDiff = exists
    } catch {
      guard !Task.isCancelled, inputs == [name, criteria] else { return }
      failure = error.localizedDescription
    }
  }

  private func save() {
    guard current, !saving, !didSave, !exists || overwrite else { return }
    let params = request(save: true)
    saving = true
    failure = ""
    Task {
      defer { saving = false }
      do {
        let result = try await app.engine.call("quorum.factory.save", params) as? [String: Any]
        guard result?["saved"] as? Bool == true else {
          throw EngineError(message: "Couldn’t confirm the Factory was saved. Refresh the preview to check the project.")
        }
        didSave = true
        saved()
      } catch {
        previewInputs = []
        overwrite = false
        failure = error.localizedDescription
      }
    }
  }
}
