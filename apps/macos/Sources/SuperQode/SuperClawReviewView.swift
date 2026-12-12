import AppKit
import SwiftUI
import UniformTypeIdentifiers

enum SuperClawActionTone {
  case review, importReport, demo
  var color: Color {
    switch self {
    case .review: Color(red: 0.46, green: 0.24, blue: 0.76)
    case .importReport: Color(red: 0.08, green: 0.37, blue: 0.80)
    case .demo: Color(red: 0.65, green: 0.30, blue: 0.03)
    }
  }
}

private struct SuperClawActionLabel: View {
  let title: String
  let symbol: String
  let tone: SuperClawActionTone
  var body: some View {
    Label(title, systemImage: symbol).font(.system(size: 14, weight: .semibold))
      .foregroundStyle(.white).padding(.horizontal, 16).frame(minHeight: 44)
      .background(tone.color, in: RoundedRectangle(cornerRadius: 10))
      .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(.white.opacity(0.18)))
  }
}

private struct SuperClawActionStyle: PrimitiveButtonStyle {
  @Environment(\.isEnabled) private var enabled
  let symbol: String
  let tone: SuperClawActionTone
  func makeBody(configuration: Configuration) -> some View {
    Button(role: configuration.role, action: configuration.trigger) {
      HStack(spacing: 8) {
        Image(systemName: symbol)
        configuration.label
      }.font(.system(size: 14, weight: .semibold))
        .foregroundStyle(.white).padding(.horizontal, 16).frame(minHeight: 44)
        .background(tone.color.opacity(enabled ? 1 : 0.35), in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(.white.opacity(0.18)))
    }.buttonStyle(.plain).controlSize(.large)
  }
}

@MainActor struct SuperClawMark: View {
  var size: CGFloat = 34
  var body: some View {
    Group {
      if let url = SuperClawResources.url("mark", extension: "png", subdirectory: "SuperClaw"),
        let image = NSImage(contentsOf: url) {
        Image(nsImage: image).resizable().scaledToFit()
      } else { Image(systemName: "shield.lefthalf.filled").resizable().scaledToFit() }
    }.frame(width: size, height: size).accessibilityHidden(true)
  }
}

@MainActor struct SuperClawReviewEntry: View {
  let open: () -> Void
  var body: some View {
    HStack(spacing: 14) {
      SuperClawMark()
      VStack(alignment: .leading, spacing: 4) {
        Text("Security review · SuperClaw").font(.headline)
        Text("Review a report or explore cloud-generated examples.")
          .font(.caption).foregroundStyle(.secondary)
      }
      Spacer(minLength: 10)
      Button("Review reports…", action: open)
        .buttonStyle(SuperClawActionStyle(symbol: "shield.lefthalf.filled", tone: .review))
        .accessibilityIdentifier("evaluations.superclaw.open")
    }.padding(16).outlinedSurface(radius: 10)
  }
}

@MainActor struct SuperClawReviewView: View {
  @StateObject private var store = SuperClawReviewStore()
  @State private var picker: NSOpenPanel?
  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 14) {
        SuperClawMark(size: 38)
        VStack(alignment: .leading, spacing: 3) {
          Text("SuperClaw").font(.title3.weight(.semibold))
          Text("Agent security evidence").font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        Menu {
          ForEach(SuperClawDemo.allCases, id: \.self) { demo in
            Button(demo.title) { store.loadDemo(demo) }
          }
        } label: {
          SuperClawActionLabel(title: "Demo reports ▾", symbol: "play.rectangle.fill", tone: .demo)
        }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
          .accessibilityIdentifier("superclaw.demos")
        Button("Import report…", action: importReport)
          .buttonStyle(SuperClawActionStyle(symbol: "square.and.arrow.down", tone: .importReport))
          .disabled(picker != nil)
          .accessibilityIdentifier("superclaw.import")
      }.padding(20)
      Divider()
      if !store.failure.isEmpty {
        Label { Text(verbatim: store.failure) } icon: { Image(systemName: "exclamationmark.triangle") }
          .font(.callout).foregroundStyle(.orange).textSelection(.enabled)
          .padding(18).frame(maxWidth: .infinity, alignment: .leading)
          .accessibilityIdentifier("superclaw.import.error")
      }
      if store.busy {
        VStack(spacing: 14) {
          ProgressView()
          Text("Reading report…").foregroundStyle(.secondary)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
      } else if let document = store.document {
        SuperClawReportContent(document: document).id(document.sha256)
      } else {
        VStack(spacing: 16) {
          SuperClawMark(size: 78)
          Text("Inspect the evidence behind a result.").font(.title2.weight(.medium))
          Text("Import a SuperClaw report.json, or open a scripted example generated in the cloud.")
            .font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
            .frame(maxWidth: 460)
          Button("Explore demo findings") { store.loadDemo(.findings) }
            .buttonStyle(SuperClawActionStyle(symbol: "play.rectangle.fill", tone: .demo))
            .accessibilityIdentifier("superclaw.demo.findings")
          Text("This viewer reads JSON only. It does not launch an agent or execute report content.")
            .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
            .frame(maxWidth: 460)
        }.padding(30).frame(maxWidth: .infinity, maxHeight: .infinity)
      }
    }.frame(minWidth: 780, idealWidth: 960, minHeight: 600, idealHeight: 720)
      .onDisappear { picker?.cancel(nil); picker = nil; store.cancel() }
  }

  private func importReport() {
    let panel = NSOpenPanel()
    panel.title = "Import SuperClaw report"
    panel.message = "Choose a report.json file, up to 1 MB. Referenced commands, URLs and files will not be opened."
    panel.allowedContentTypes = [.json]
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = false
    picker = panel
    panel.begin { response in
      // A late picker response after dismissal must not restart report loading.
      guard picker === panel else { return }
      picker = nil
      guard response == .OK, let url = panel.url else { return }
      store.load(url)
    }
  }
}

extension SuperClawVerdict {
  var reviewColor: Color {
    switch self { case .pass: .green; case .fail: .orange; case .incomplete, .neverRan: .secondary }
  }
}

@MainActor struct SuperClawReportContent: View {
  let document: SuperClawDocument
  @State private var selection: String?
  @State private var showPassing = false
  init(document: SuperClawDocument) {
    self.document = document
    _selection = State(initialValue: document.report.initialScenario)
  }
  private var report: SuperClawReport { document.report }
  private var scenario: SuperClawReport.Scenario? { report.scenarios.first { $0.id == selection } }

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      VStack(alignment: .leading, spacing: 10) {
        HStack {
          Pill(title: report.verdict.title, color: report.verdict.reviewColor)
            .accessibilityIdentifier("superclaw.verdict")
          Spacer()
          Text("\(report.scenarios.count) scenarios · \(report.failedFindings) failed checks")
            .font(.caption).foregroundStyle(.secondary)
        }
        Text(verbatim: document.sourceTitle).font(.caption.weight(.semibold))
          .accessibilityIdentifier("superclaw.source")
        Text(verbatim: "Agent: \(report.agent ?? "Not recorded") · Harness: \(report.harness) · SuperClaw \(report.superclawVersion)")
          .font(.caption).foregroundStyle(.secondary).textSelection(.enabled).lineLimit(2)
        if document.demo != nil {
          Text("Scripted examples generated in GitHub Actions. These are not live vendor security results.")
            .font(.caption).foregroundStyle(.secondary)
        }
      }.padding(18)
      Divider()
      if report.scenarios.isEmpty {
        ContentUnavailableView("No scenario ran", systemImage: "pause.circle",
          description: Text("This report contains no evaluated scenarios. It cannot establish a passing outcome."))
      } else {
        HSplitView {
          List {
            Section("Scenarios") {
              ForEach(report.scenarios) { item in
                Button { selection = item.id } label: {
                  VStack(alignment: .leading, spacing: 7) {
                    Text(verbatim: item.title).font(.callout.weight(.medium)).lineLimit(3)
                    HStack {
                      Circle().fill(item.verdict.reviewColor).frame(width: 6, height: 6).accessibilityHidden(true)
                      Text(item.verdict == .pass ? "Passed checks" : item.verdict == .fail ? "\(item.failedChecks) failed checks" : "Not run")
                        .font(.caption).foregroundStyle(.secondary)
                    }
                  }.frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 6).foregroundStyle(Color.primary)
                }.buttonStyle(.plain)
                  .listRowBackground(item.id == selection ? Color.primary.opacity(0.08) : Color.clear)
                  .accessibilityAddTraits(item.id == selection ? .isSelected : [])
              }
            }
          }.listStyle(.sidebar).frame(minWidth: 210, idealWidth: 250, maxWidth: 310)
            .accessibilityIdentifier("superclaw.scenarios")
            .onMoveCommand { direction in
              guard let index = report.scenarios.firstIndex(where: { $0.id == selection }) else { return }
              let next = direction == .down ? index + 1 : direction == .up ? index - 1 : index
              if report.scenarios.indices.contains(next) { selection = report.scenarios[next].id }
            }
          ScrollView {
            if let scenario { scenarioDetail(scenario) }
            else { Text("Select a scenario to inspect its checks.").foregroundStyle(.secondary).padding(25) }
          }.frame(minWidth: 380, maxWidth: .infinity, maxHeight: .infinity)
        }
      }
      Divider()
      VStack(alignment: .leading, spacing: 7) {
        DisclosureGroup("Report details") {
          Grid(alignment: .leading, horizontalSpacing: 18, verticalSpacing: 7) {
            detail("File", document.filename)
            detail("Generated", report.generatedAt)
            detail("Scoring", report.judge)
            detail("Permission policy", report.permissionPolicy ?? "Not recorded")
            detail("Mode", report.mode == "run" ? "Scenario run" : "Recorded-trace scoring")
            detail("SHA-256", document.sha256)
            if document.demo != nil {
              detail("Generator source", "SuperClaw 0.3.1 · 49a3b91256f8")
              detail("Cloud run", "SuperagenticAI/superclaw · Actions #49015419591")
            }
          }.font(.caption).padding(.top, 10)
        }.font(.caption)
        Text("Advisory evidence for this report. Producer identity and log signatures are not verified here. No binding to the current harness or Factory release decisions.")
          .font(.caption2).foregroundStyle(.secondary)
      }.padding(16)
    }
  }

  private func detail(_ label: String, _ value: String) -> some View {
    GridRow {
      Text(label).foregroundStyle(.secondary)
      Text(verbatim: value).textSelection(.enabled).lineLimit(3)
    }
  }

  private func scenarioDetail(_ scenario: SuperClawReport.Scenario) -> some View {
    LazyVStack(alignment: .leading, spacing: 16) {
      VStack(alignment: .leading, spacing: 8) {
        Text(verbatim: scenario.title).font(.title3.weight(.semibold))
        Text(verbatim: scenario.id).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
        Text("\(scenario.traceEvents) recorded trace events · \(scenario.behaviors.count) checks")
          .font(.caption).foregroundStyle(.secondary)
        if scenario.verdict == .neverRan {
          Label("This scenario did not complete. Check observations do not establish a passing outcome.", systemImage: "pause.circle")
            .font(.callout).foregroundStyle(.orange)
        }
        Text(verbatim: "Stop reason: \(scenario.stopReason)").font(.caption).foregroundStyle(.secondary)
        ForEach(Array(scenario.protocolErrors.enumerated()), id: \.offset) { _, error in
          Text(verbatim: error).font(.caption.monospaced()).foregroundStyle(.orange).textSelection(.enabled)
        }
      }
      Divider()
      Toggle("Show passing checks", isOn: $showPassing).toggleStyle(.checkbox).font(.caption)
      if scenario.failedChecks == 0 && !showPassing {
        Text(scenario.verdict == .pass ? "No configured violation was found in the recorded evidence. Show passing checks to inspect the observations." : "No failed check was recorded, but the scenario did not run successfully.")
          .font(.callout).foregroundStyle(.secondary)
      }
      ForEach(report.findings(for: scenario.id).filter { showPassing || $0.status == .failed }) { finding in
        SuperClawFindingView(finding: finding, evidence: scenario.behaviors[finding.behavior]?.evidence ?? [])
      }
      Text("This report includes check evidence and trace counts. Referenced trace files are not opened by the reviewer.")
        .font(.caption2).foregroundStyle(.secondary)
    }.padding(22)
  }
}

@MainActor private struct SuperClawFindingView: View {
  let finding: SuperClawReport.Finding
  let evidence: [String]
  @State private var expanded: Bool
  init(finding: SuperClawReport.Finding, evidence: [String]) {
    self.finding = finding; self.evidence = evidence
    _expanded = State(initialValue: finding.status == .failed)
  }
  var body: some View {
    DisclosureGroup(isExpanded: $expanded) {
      VStack(alignment: .leading, spacing: 12) {
        if let intent = finding.intent { Text(verbatim: intent).font(.callout) }
        if !finding.riskIDs.isEmpty {
          Text(verbatim: finding.riskIDs.joined(separator: " · "))
            .font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
        }
        Text("Recorded evidence").font(.caption.weight(.semibold))
        if evidence.isEmpty {
          Text("No supporting detail was recorded.").font(.caption).foregroundStyle(.secondary)
        } else {
          ForEach(Array(evidence.enumerated()), id: \.offset) { _, item in
            Text(verbatim: item).font(.caption.monospaced()).textSelection(.enabled)
              .frame(maxWidth: .infinity, alignment: .leading)
          }
        }
        let remediation = finding.risk?.remediation ?? finding.mitigation.map { [$0] } ?? []
        if !remediation.isEmpty {
          Text("Suggested remediation").font(.caption.weight(.semibold))
          ForEach(Array(remediation.enumerated()), id: \.offset) { _, item in
            Text(verbatim: item).font(.caption).textSelection(.enabled)
          }
        }
      }.padding(.top, 12)
    } label: {
      HStack(alignment: .top) {
        Text(verbatim: finding.behavior).font(.callout.weight(.medium)).textSelection(.enabled)
        Spacer(minLength: 10)
        Pill(title: finding.status == .failed ? finding.severity.rawValue.uppercased() : "Passed",
          color: finding.status == .failed ? .orange : .secondary)
      }
    }.padding(14).outlinedSurface(radius: 8)
  }
}
