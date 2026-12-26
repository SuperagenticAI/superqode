import AppKit
import SwiftUI
import UniformTypeIdentifiers

private enum GaugeA2AColor {
  static let violet = Color(red: 0.48, green: 0.20, blue: 0.90)
  static let blue = Color(red: 0.18, green: 0.34, blue: 0.85)
  static let teal = Color(red: 0.02, green: 0.45, blue: 0.48)
  static let amber = Color(red: 0.67, green: 0.33, blue: 0.03)
  static let red = Color(red: 0.72, green: 0.15, blue: 0.18)

  static func ink(_ color: Color, in scheme: ColorScheme) -> Color {
    guard scheme == .dark else { return color }
    return Color(nsColor: NSColor(color).blended(withFraction: 0.38, of: .white) ?? .white)
  }
}

/// Keep native button semantics while making hover, press and disabled states visible.
private struct GaugeA2AButtonStyle: ButtonStyle {
  var color = GaugeA2AColor.violet
  var filled = false
  @Environment(\.isEnabled) private var enabled
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @Environment(\.colorSchemeContrast) private var contrast
  @Environment(\.colorScheme) private var scheme
  @State private var hovering = false

  func makeBody(configuration: Configuration) -> some View {
    configuration.label
      .font(.system(size: 14, weight: .bold))
      .padding(.horizontal, 16).padding(.vertical, 12)
      .frame(minHeight: 46)
      .foregroundStyle(filled ? Color.white : GaugeA2AColor.ink(color, in: scheme))
      .background {
        RoundedRectangle(cornerRadius: 12).fill(
          LinearGradient(colors: filled
            ? [color, color.opacity(0.86)]
            : [color.opacity(hovering ? 0.19 : 0.10), color.opacity(0.06)],
            startPoint: .topLeading, endPoint: .bottomTrailing))
      }
      .overlay {
        RoundedRectangle(cornerRadius: 12)
          .strokeBorder(color.opacity(contrast == .increased ? 1 : hovering ? 0.8 : 0.35), lineWidth: contrast == .increased ? 2 : 1)
      }
      .shadow(color: color.opacity(enabled && filled ? hovering ? 0.28 : 0.14 : 0), radius: 8, y: 3)
      .opacity(enabled ? 1 : 0.42)
      .scaleEffect(enabled && configuration.isPressed && !reduceMotion ? 0.98 : 1)
      .offset(y: enabled && hovering && !configuration.isPressed && !reduceMotion ? -1 : 0)
      .animation(reduceMotion ? nil : .easeOut(duration: 0.14), value: configuration.isPressed)
      .animation(reduceMotion ? nil : .easeOut(duration: 0.14), value: hovering)
      .onHover { hovering = $0 }
  }
}

struct SuperGaugeA2AView: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.colorScheme) private var scheme
  @StateObject private var library: SuperGaugeA2ALibrary
  @State private var pendingOperation: String?
  @State private var fileError = ""

  @MainActor init(library: SuperGaugeA2ALibrary? = nil) {
    _library = StateObject(wrappedValue: library ?? SuperGaugeA2ALibrary())
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      hero.fixedSize(horizontal: false, vertical: true)
      VStack(alignment: .leading, spacing: 20) {
        progressSteps
        endpointSection
        documentsSection.disabled(library.busy)
        DisclosureGroup {
          VStack(alignment: .leading, spacing: 10) {
            Text("Compare the record with independently known candidate and configuration digests.")
              .font(.callout).foregroundStyle(.secondary)
            TextField("Expected candidate digest (sha256:…)", text: $library.candidateDigest).controlSize(.large)
              .accessibilityIdentifier("supergauge.a2a.candidate")
            TextField("Expected configuration digest (sha256:…)", text: $library.configDigest).controlSize(.large)
          }.textFieldStyle(.roundedBorder).disabled(library.busy).padding(.top, 12)
        } label: {
          Label("Expected candidate & configuration", systemImage: "slider.horizontal.3")
            .font(.callout.weight(.semibold))
        }.padding(16).background(Color.primary.opacity(0.035), in: RoundedRectangle(cornerRadius: 12))
        actionSection
        if !library.error.isEmpty { notice(library.error, icon: "exclamationmark.triangle.fill", color: GaugeA2AColor.red) }
        if !fileError.isEmpty { notice(fileError, icon: "exclamationmark.triangle.fill", color: GaugeA2AColor.red) }
        if !library.result.isEmpty { resultSection }
        Label("Data audit only. Tests, signature authentication, evidence replay and release approval stay separate.", systemImage: "info.circle")
          .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }.padding(22)
    }
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 20))
    .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(GaugeA2AColor.violet.opacity(0.25)))
    .clipShape(RoundedRectangle(cornerRadius: 20))
    .accessibilityIdentifier("supergauge.a2a.panel")
    .confirmationDialog("Send quality record to this agent?", isPresented: Binding(
      get: { pendingOperation != nil }, set: { if !$0 { pendingOperation = nil } }
    ), titleVisibility: .visible) {
      Button("Send to Agent") {
        guard let operation = pendingOperation else { return }
        pendingOperation = nil
        Task { await library.submit(operation, engine: app.engine, allowRemote: true) }
      }
      Button("Cancel", role: .cancel) { pendingOperation = nil }
    } message: {
      Text("Send \(library.recordName)\(library.manifestText.isEmpty ? "" : " and its manifest") to \(library.endpoint)? Review imported evidence before sharing it.")
    }
  }

  private var hero: some View {
    VStack(alignment: .leading, spacing: 20) {
      heroTitle
      heroActions
    }
    .padding(26).frame(maxWidth: .infinity, alignment: .leading)
    .background(LinearGradient(colors: [Color(red: 0.25, green: 0.10, blue: 0.54), Color(red: 0.29, green: 0.15, blue: 0.66), Color(red: 0.12, green: 0.30, blue: 0.52)], startPoint: .leading, endPoint: .trailing))
    .overlay(alignment: .trailing) {
      ZStack {
        Circle().stroke(.white.opacity(0.08), lineWidth: 32).frame(width: 240, height: 240)
        Circle().stroke(.white.opacity(0.08), lineWidth: 1).frame(width: 330, height: 330)
      }.offset(x: 65, y: 25).allowsHitTesting(false)
    }.clipped()
  }

  private var heroTitle: some View {
    HStack(alignment: .top, spacing: 16) {
      Image(systemName: "checkmark.seal.fill")
        .font(.system(size: 32, weight: .semibold)).foregroundStyle(.white)
        .frame(width: 64, height: 64)
        .background(.white.opacity(0.13), in: RoundedRectangle(cornerRadius: 18))
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(.white.opacity(0.25)))
      VStack(alignment: .leading, spacing: 7) {
        Text("AGENT-TO-AGENT EVIDENCE").font(.system(size: 10, weight: .bold)).tracking(1.6).foregroundStyle(.white.opacity(0.72))
        Text("SuperGauge A2A Extension").font(.system(size: 27, weight: .bold)).foregroundStyle(.white)
          .fixedSize(horizontal: false, vertical: true)
        Text("Inspect a record. Exchange the evidence.")
          .font(.system(size: 14, weight: .medium)).foregroundStyle(.white.opacity(0.84))
      }
    }
  }

  private var heroActions: some View {
    HStack(spacing: 18) {
      Button {
        Task {
          await library.loadExample(app.engine)
          if library.recordValid && library.error.isEmpty { await library.discover(app.engine) }
        }
      } label: {
        Label("Try an Example", systemImage: "play.circle.fill")
      }.buttonStyle(GaugeA2AButtonStyle(color: .white)).disabled(library.busy)
        .accessibilityIdentifier("supergauge.a2a.example")
        .help("Load synthetic evidence and discover the selected agent. No record is sent.")
      Link(destination: URL(string: "https://docs.superqode.dev/advanced/supergauge-a2a/")!) {
        Label("Read the guide", systemImage: "arrow.up.right.square").font(.callout.weight(.semibold))
      }.foregroundStyle(.white.opacity(0.86))
    }.fixedSize(horizontal: true, vertical: false)
  }

  private var progressSteps: some View {
    HStack(spacing: 8) {
      step("1", "Connect", done: library.supported, color: GaugeA2AColor.violet)
      Image(systemName: "chevron.right").font(.caption.weight(.bold)).foregroundStyle(.tertiary)
      step("2", "Add evidence", done: library.recordValid, color: GaugeA2AColor.blue)
      Image(systemName: "chevron.right").font(.caption.weight(.bold)).foregroundStyle(.tertiary)
      step("3", "Audit & exchange", done: !library.result.isEmpty, color: GaugeA2AColor.teal)
    }.accessibilityElement(children: .combine)
  }

  private func step(_ number: String, _ title: String, done: Bool, color: Color) -> some View {
    HStack(spacing: 7) {
      Group {
        if done { Image(systemName: "checkmark").font(.system(size: 10, weight: .bold)) }
        else { Text(number).font(.system(size: 11, weight: .bold)) }
      }.foregroundStyle(done ? .white : color).frame(width: 24, height: 24)
        .background(done ? color : color.opacity(0.12), in: Circle())
      Text(title).font(.system(size: 12, weight: .semibold)).fixedSize(horizontal: false, vertical: true)
    }.frame(maxWidth: .infinity, alignment: .leading)
  }

  private var endpointSection: some View {
    VStack(alignment: .leading, spacing: 14) {
      sectionHeading("Connect your agent", detail: "Choose where the record will be audited.", icon: "point.3.connected.trianglepath.dotted", color: GaugeA2AColor.violet)
      ViewThatFits(in: .horizontal) {
        HStack(spacing: 10) { endpointField; discoverButton }
        VStack(alignment: .leading, spacing: 10) { endpointField; discoverButton }
      }
      ViewThatFits(in: .horizontal) {
        HStack(spacing: 10) { endpointChoices; Spacer(minLength: 0); discoveryStatus }
        VStack(alignment: .leading, spacing: 10) { HStack(spacing: 10) { endpointChoices }; discoveryStatus }
      }
    }.padding(18).background(sectionBackground(GaugeA2AColor.violet)).disabled(library.busy)
  }

  private var endpointField: some View {
    TextField("A2A endpoint URL", text: $library.endpoint).textFieldStyle(.plain)
      .font(.system(size: 14, weight: .medium, design: .monospaced)).padding(13)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10))
      .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.primary.opacity(0.15)))
      .accessibilityIdentifier("supergauge.a2a.endpoint")
  }

  private var discoverButton: some View {
    Button { Task { await library.discover(app.engine) } } label: {
      Label("Discover Agent", systemImage: "antenna.radiowaves.left.and.right")
    }.buttonStyle(GaugeA2AButtonStyle(filled: true)).disabled(library.busy)
      .accessibilityIdentifier("supergauge.a2a.discover")
  }

  @ViewBuilder private var endpointChoices: some View {
    Button { library.endpoint = "https://a2a.superqode.dev" } label: {
      Label("Public agent", systemImage: "globe")
    }.buttonStyle(GaugeA2AButtonStyle(color: GaugeA2AColor.violet, filled: library.endpoint == "https://a2a.superqode.dev"))
    Button { library.endpoint = "http://127.0.0.1:8787" } label: {
      Label("On this Mac", systemImage: "laptopcomputer")
    }.buttonStyle(GaugeA2AButtonStyle(color: GaugeA2AColor.blue, filled: library.endpoint == "http://127.0.0.1:8787"))
      .help("Connect to an A2A server already running on localhost:8787")
  }

  @ViewBuilder private var discoveryStatus: some View {
    if !library.discovery.isEmpty {
      statusPill(library.supported ? "Extension ready" : "Extension unavailable", icon: library.supported ? "checkmark.circle.fill" : "exclamationmark.circle.fill", color: library.supported ? GaugeA2AColor.teal : GaugeA2AColor.amber)
    } else {
      statusPill(library.busy ? "Working…" : "Awaiting discovery", icon: library.busy ? "hourglass" : "circle.dashed", color: .secondary)
    }
  }

  private var documentsSection: some View {
    VStack(alignment: .leading, spacing: 14) {
      sectionHeading("Add your evidence", detail: "Import a quality record and an optional manifest.", icon: "doc.on.doc.fill", color: GaugeA2AColor.blue)
      LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
        documentButton(title: "Quality record", filename: library.recordName, icon: "doc.text.fill", color: GaugeA2AColor.violet, loaded: !library.recordText.isEmpty) { chooseFile(manifest: false) }
        documentButton(title: "Evidence manifest", filename: library.manifestName, icon: "shippingbox.fill", color: GaugeA2AColor.blue, loaded: !library.manifestText.isEmpty) { chooseFile(manifest: true) }
          .disabled(library.recordText.isEmpty)
      }
      if !library.manifestText.isEmpty {
        Button { Task { await library.clearManifest(app.engine) } } label: {
          Label("Remove manifest", systemImage: "xmark.circle")
        }.buttonStyle(GaugeA2AButtonStyle(color: .secondary))
      }
      if library.isExample { notice("Synthetic example · no application checks were run", icon: "sparkles", color: GaugeA2AColor.amber) }
      if !library.recordText.isEmpty {
        DisclosureGroup {
          CodeBlock(text: library.recordText).frame(height: 180)
          if !library.manifestText.isEmpty { CodeBlock(text: library.manifestText).frame(height: 110) }
        } label: {
          Label("Inspect submitted documents", systemImage: "curlybraces").font(.callout.weight(.semibold))
        }.padding(.top, 4)
      }
    }.padding(18).background(sectionBackground(GaugeA2AColor.blue))
  }

  private func documentButton(title: String, filename: String, icon: String, color: Color, loaded: Bool, action: @escaping () -> Void) -> some View {
    Button(action: action) {
      HStack(alignment: .center, spacing: 12) {
        Image(systemName: icon).font(.system(size: 24, weight: .medium)).frame(width: 34)
        VStack(alignment: .leading, spacing: 5) {
          Text(title).font(.system(size: 14, weight: .bold))
          Text(loaded ? filename : "Choose file…").font(.system(size: 12, weight: .medium)).lineLimit(2)
        }
        Spacer(minLength: 0)
        Image(systemName: loaded ? "checkmark.circle.fill" : "plus.circle.fill").font(.system(size: 19))
      }.frame(maxWidth: .infinity, alignment: .leading).frame(minHeight: 76)
    }.buttonStyle(GaugeA2AButtonStyle(color: color))
  }

  private var actionSection: some View {
    VStack(alignment: .leading, spacing: 12) {
      if library.busy {
        HStack(spacing: 10) { ProgressView().controlSize(.small); Text("Working with your agent…").font(.callout.weight(.semibold)) }
      }
      LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
        Button { submit("audit-record") } label: {
          actionLabel("Audit Record", subtitle: "Inspect schema & evidence", icon: "checkmark.shield.fill")
        }.buttonStyle(GaugeA2AButtonStyle(filled: true)).disabled(!library.canAudit)
          .accessibilityIdentifier("supergauge.a2a.audit")
        Button { submit("exchange-record") } label: {
          actionLabel("Exchange Record", subtitle: "Send & preserve the original", icon: "arrow.triangle.2.circlepath.doc.on.clipboard")
        }.buttonStyle(GaugeA2AButtonStyle(color: GaugeA2AColor.teal, filled: true)).disabled(!library.canExchange)
          .accessibilityIdentifier("supergauge.a2a.exchange")
      }
      if !library.supported || !library.recordValid {
        Label(!library.supported ? "Discover a compatible agent to continue." : "Choose a record or try the example to continue.", systemImage: "arrow.up.circle")
          .font(.callout).foregroundStyle(.secondary)
      }
    }
  }

  private func actionLabel(_ title: String, subtitle: String, icon: String) -> some View {
    HStack(spacing: 12) {
      Image(systemName: icon).font(.system(size: 24, weight: .medium))
      VStack(alignment: .leading, spacing: 4) {
        Text(title).font(.system(size: 17, weight: .bold))
        Text(subtitle).font(.system(size: 12, weight: .medium)).opacity(0.85)
      }
      Spacer(minLength: 0)
      Image(systemName: "arrow.right").font(.system(size: 15, weight: .bold))
    }.frame(maxWidth: .infinity, alignment: .leading).frame(minHeight: 76)
  }

  private var resultSection: some View {
    VStack(alignment: .leading, spacing: 16) {
      sectionHeading(library.findings.isEmpty ? "Audit completed" : "Findings need review", detail: "Received from \(library.response["endpoint"] as? String ?? "")", icon: library.findings.isEmpty ? "checkmark.circle.fill" : "exclamationmark.bubble.fill", color: library.findings.isEmpty ? GaugeA2AColor.teal : GaugeA2AColor.amber)
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 145), spacing: 10)], spacing: 10) {
        checkTile("schema", title: "Record schema", icon: "doc.badge.gearshape")
        checkTile("profile", title: "Profile coverage", icon: "checklist")
        checkTile("manifestDigest", title: "Manifest digest", icon: "shippingbox")
        checkTile("signature", title: "Signature", icon: "signature")
        checkTile("evidenceReplay", title: "Evidence replay", icon: "arrow.counterclockwise")
      }
      if library.response["recordPreserved"] as? Bool == true {
        notice("Original record and manifest preserved", icon: "checkmark.seal.fill", color: GaugeA2AColor.teal)
      }
      ForEach(Array(library.findings.enumerated()), id: \.offset) { _, finding in
        notice(finding, icon: "exclamationmark.triangle.fill", color: GaugeA2AColor.amber)
      }
      Label("Release authorization: Not granted", systemImage: "lock.shield")
        .font(.callout.weight(.semibold)).padding(12).frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 10))
      LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 10) { exportButtons }
      DisclosureGroup("Inspect result JSON") { CodeBlock(text: library.resultJSON).frame(height: 220) }.font(.callout.weight(.semibold))
    }.padding(18).background(sectionBackground(library.findings.isEmpty ? GaugeA2AColor.teal : GaugeA2AColor.amber))
      .accessibilityIdentifier("supergauge.a2a.result")
  }

  private func checkTile(_ key: String, title: String, icon: String) -> some View {
    let value = library.checks[key] ?? "unknown"
    let color: Color = value == "pass" ? GaugeA2AColor.teal : value == "fail" ? GaugeA2AColor.red : .secondary
    let label = value == "pass" ? "Passed" : value == "fail" ? "Failed" : value == "notChecked" ? "Not checked" : "Unknown"
    return VStack(alignment: .leading, spacing: 10) {
      HStack { Image(systemName: icon).font(.system(size: 20)); Spacer(); Image(systemName: value == "pass" ? "checkmark.circle.fill" : value == "fail" ? "xmark.circle.fill" : "minus.circle") }
        .foregroundStyle(GaugeA2AColor.ink(color, in: scheme))
      Text(title).font(.system(size: 12, weight: .semibold)).foregroundStyle(.secondary)
      Text(label).font(.system(size: 16, weight: .bold)).foregroundStyle(GaugeA2AColor.ink(color, in: scheme))
    }.padding(14).frame(maxWidth: .infinity, alignment: .leading)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12))
      .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(color.opacity(0.22)))
      .accessibilityElement(children: .combine)
  }

  @ViewBuilder private var exportButtons: some View {
    Button { save(library.resultJSON, name: "supergauge-audit.json") } label: {
      Label("Save Audit Result", systemImage: "square.and.arrow.down").frame(maxWidth: .infinity)
    }.buttonStyle(GaugeA2AButtonStyle(color: GaugeA2AColor.blue))
    if !library.exchangedRecord.isEmpty {
      Button { save(library.exchangedRecord, name: "supergauge-record.json") } label: {
        Label("Save Record", systemImage: "arrow.down.doc").frame(maxWidth: .infinity)
      }.buttonStyle(GaugeA2AButtonStyle(color: GaugeA2AColor.teal))
    }
    if let manifest = library.result["manifestJson"] as? String {
      Button { save(manifest, name: "supergauge-manifest.json") } label: {
        Label("Save Manifest", systemImage: "shippingbox").frame(maxWidth: .infinity)
      }.buttonStyle(GaugeA2AButtonStyle(color: GaugeA2AColor.teal))
    }
  }

  private func sectionHeading(_ title: String, detail: String, icon: String, color: Color) -> some View {
    HStack(alignment: .top, spacing: 11) {
      Image(systemName: icon).font(.system(size: 18, weight: .semibold)).foregroundStyle(GaugeA2AColor.ink(color, in: scheme))
        .frame(width: 38, height: 38).background(color.opacity(0.12), in: RoundedRectangle(cornerRadius: 11))
      VStack(alignment: .leading, spacing: 4) {
        Text(title).font(.system(size: 18, weight: .bold))
        Text(detail).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
    }
  }

  private func sectionBackground(_ color: Color) -> some View {
    RoundedRectangle(cornerRadius: 16).fill(color.opacity(scheme == .dark ? 0.075 : 0.035))
      .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(color.opacity(0.20)))
  }

  private func statusPill(_ text: String, icon: String, color: Color) -> some View {
    Label(text, systemImage: icon).font(.system(size: 12, weight: .semibold))
      .padding(.horizontal, 11).padding(.vertical, 7)
      .background(color.opacity(0.12), in: Capsule())
      .foregroundStyle(GaugeA2AColor.ink(color, in: scheme)).fixedSize()
  }

  private func notice(_ text: String, icon: String, color: Color) -> some View {
    Label(text, systemImage: icon).font(.callout.weight(.medium)).foregroundStyle(GaugeA2AColor.ink(color, in: scheme))
      .textSelection(.enabled).padding(12).frame(maxWidth: .infinity, alignment: .leading)
      .background(color.opacity(0.10), in: RoundedRectangle(cornerRadius: 10))
      .fixedSize(horizontal: false, vertical: true)
  }

  private func submit(_ operation: String) {
    if library.requiresRemoteConsent { pendingOperation = operation }
    else { Task { await library.submit(operation, engine: app.engine) } }
  }

  private func chooseFile(manifest: Bool) {
    guard !library.busy else { return }
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false; panel.allowsMultipleSelection = false
    panel.title = manifest ? "Choose an evidence manifest" : "Choose a quality record"
    panel.allowedContentTypes = [.json, .yaml, .plainText]
    if panel.runModal() == .OK, let url = panel.url {
      fileError = ""
      Task { await library.importFile(url, manifest: manifest, engine: app.engine) }
    }
  }

  private func save(_ text: String, name: String) {
    let panel = NSSavePanel(); panel.nameFieldStringValue = name; panel.allowedContentTypes = [.json]
    if panel.runModal() == .OK, let url = panel.url {
      do { try text.write(to: url, atomically: true, encoding: .utf8); fileError = "" }
      catch { fileError = error.localizedDescription }
    }
  }
}
