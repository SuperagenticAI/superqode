import SwiftUI

struct FactoryOFSView: View {
  @EnvironmentObject var app: Workspace
  @ObservedObject var library: FactoryOFSLibrary
  var active = true
  @State private var detail = "Definition"
  private var statusTitle: String {
    if library.busy { return "Running the demonstration" }
    switch library.status {
    case "waiting_human": return "Your approval is needed"
    case "completed": return "Candidate ready for review"
    case "ready": return "Validated and ready to run"
    case "blocked", "uncertain": return "Demonstration paused"
    default: return "A factory you can inspect and run"
    }
  }
  var body: some View {
    GeometryReader { geometry in
      ScrollView {
        VStack(alignment: .leading, spacing: 20) {
          heading
          if library.identity.isEmpty { introduction }
          else {
            validationStrip
            if geometry.size.width >= 780 {
              HStack(alignment: .top, spacing: 20) {
                workflow.frame(maxWidth: .infinity, alignment: .topLeading)
                evidence.frame(width: min(420, geometry.size.width * 0.47))
              }
            } else {
              workflow
              evidence
            }
          }
          if !library.failure.isEmpty {
            Label(library.failure, systemImage: "exclamationmark.triangle")
              .font(.callout).foregroundStyle(.orange).textSelection(.enabled)
          }
          Label("Your project’s coding sessions and settings stay unchanged.", systemImage: "lock.shield")
            .font(.caption).foregroundStyle(.secondary)
        }.padding(.trailing, 4).padding(.bottom, 24)
      }
    }
    .task(id: app.projectID + "\n" + String(active)) {
      guard active else { return }; library.enter(app.projectID); await library.refresh(app.engine)
    }
    .onChange(of: library.completed) { _, value in if value { detail = "Candidate patch" } }
  }
  private var heading: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack(spacing: 10) {
        Image(systemName: "shippingbox.and.arrow.backward").font(.title2).foregroundStyle(Brand.purple)
        Text("Open Factory Spec").font(.system(size: 25, weight: .bold))
        Spacer()
        Text("OFS v0.1").font(.caption.weight(.semibold)).padding(.horizontal, 10).padding(.vertical, 5)
          .background(Brand.purple.opacity(0.12), in: Capsule())
      }
      Text("Validate a factory, follow its workers, approve a gate, and inspect the patch.")
        .font(.callout).foregroundStyle(.secondary)
      HStack(spacing: 8) {
        Label("Deterministic demo", systemImage: "play.rectangle")
        Text("·")
        Text("No API key required")
      }.font(.caption).foregroundStyle(.secondary)
    }
  }
  private var introduction: some View {
    VStack(alignment: .leading, spacing: 18) {
      Text("See the specification work").font(.title3.bold())
      Text("Create a disposable sample with two workers and one human gate. The OFS controller and native coding harness run the workflow in a private candidate.")
        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      HStack(alignment: .top, spacing: 20) {
        introStep("1", "Validate", "Read factory.yaml and its workers.")
        introStep("2", "Run", "Pause for your scope approval.")
        introStep("3", "Review", "Inspect a real candidate patch.")
      }
      action("ofs.demo.create", "Create demo", symbol: "plus.circle") { await library.create(app.engine) }
      Text("Stages use a synthetic model through the native harness. Routing and gate classification are scripted for this demonstration.")
        .font(.caption).foregroundStyle(.secondary)
    }.padding(22).brandSurface()
  }
  private func introStep(_ index: String, _ title: String, _ text: String) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(index).font(.caption.bold()).foregroundStyle(Brand.purple)
      Text(title).font(.subheadline.bold())
      Text(text).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
  private var validationStrip: some View {
    HStack(spacing: 16) {
      Label("Spec validated", systemImage: "checkmark.seal.fill").foregroundStyle(.green)
      Text("2 workers · 1 human gate").foregroundStyle(.secondary)
      Spacer(minLength: 0)
      if library.payload["source_unchanged"] as? Bool == true {
        Label("Source unchanged", systemImage: "lock.fill").foregroundStyle(.secondary)
      }
    }.font(.caption.weight(.medium)).padding(13).brandSurface()
  }
  private var workflow: some View {
    VStack(alignment: .leading, spacing: 18) {
      HStack {
        VStack(alignment: .leading, spacing: 4) {
          Text("Factory run").font(.headline)
          Text(statusTitle).font(.callout).foregroundStyle(.secondary)
        }
        Spacer()
        if library.busy { ProgressView().controlSize(.small) }
      }
      VStack(spacing: 0) {
        ForEach(library.stages) { stage in
          stageRow(stage)
          if stage.id == "scope" { gateCard.padding(.leading, 15).padding(.vertical, 12) }
          else if stage.id != "handoff" {
            Rectangle().fill(Color.secondary.opacity(0.25)).frame(width: 1, height: 18).frame(maxWidth: .infinity, alignment: .leading).padding(.leading, 15)
          }
        }
      }
      if library.canRun {
        action("ofs.demo.run", "Run to human gate", symbol: "play.fill") { await library.advance(app.engine) }
      }
      HStack(spacing: 14) {
        action("ofs.demo.reset", "New demo", symbol: "arrow.counterclockwise") { await library.create(app.engine) }
        action("ofs.demo.refresh", "Refresh", symbol: "arrow.clockwise") { await library.refresh(app.engine) }
      }
      Text("Native harness stages execute on a disposable sample. Demo decisions are deterministic.")
        .font(.caption).foregroundStyle(.secondary)
    }.padding(20).brandSurface()
  }
  private func stageRow(_ stage: OFSDemoStage) -> some View {
    let done = stage.status == "completed"
    let running = stage.status == "running"
    return HStack(spacing: 12) {
      ZStack {
        Circle().fill(done ? Color.green.opacity(0.14) : Brand.purple.opacity(0.09)).frame(width: 32, height: 32)
        Image(systemName: done ? "checkmark" : running ? "ellipsis" : "circle")
          .font(.system(size: 12, weight: .bold)).foregroundStyle(done ? .green : Brand.purple)
      }
      VStack(alignment: .leading, spacing: 3) {
        Text(stage.title).font(.subheadline.weight(.semibold))
        Text(stage.worker + (stage.worker == "implementer" ? " · child session" : " · shared session"))
          .font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
      if stage.visits > 1 { Text("Pass \(stage.visits)").font(.caption).foregroundStyle(.secondary) }
      if running { ProgressView().controlSize(.small) }
    }.padding(.vertical, 7)
  }
  private var gateCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      Label(library.gateApproved ? "Scope approved" : "Human scope approval", systemImage: library.gateApproved ? "checkmark.shield.fill" : "hand.raised.fill")
        .font(.subheadline.weight(.semibold)).foregroundStyle(library.gateApproved ? .green : .orange)
      if library.canAnswer {
        Text(string(library.gate, "prompt")).font(.callout).fixedSize(horizontal: false, vertical: true)
        HStack {
          action("ofs.demo.approve", "Approve & continue", symbol: "checkmark") { await library.answer(app.engine, response: "approved") }
          action("ofs.demo.revise", "Revise scope", symbol: "arrow.uturn.backward") { await library.answer(app.engine, response: "revise") }
        }
      } else {
        Text(library.gateApproved ? "Your response is recorded in the run." : "The run will pause here before implementation.")
          .font(.caption).foregroundStyle(.secondary)
      }
    }.frame(maxWidth: .infinity, alignment: .leading).padding(14)
      .background((library.gateApproved ? Color.green : Color.orange).opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
      .overlay(RoundedRectangle(cornerRadius: 10).stroke((library.gateApproved ? Color.green : Color.orange).opacity(0.2)))
  }
  private var evidence: some View {
    VStack(alignment: .leading, spacing: 14) {
      Picker("Inspect", selection: $detail) {
        Text("Definition").tag("Definition")
        Text("Candidate patch").tag("Candidate patch")
        Text("Evidence").tag("Evidence")
      }.pickerStyle(.segmented)
      if detail == "Definition" {
        Label("factory.yaml", systemImage: "doc.text").font(.caption.monospaced()).foregroundStyle(.secondary)
        CodeBlock(text: string(library.payload, "yaml"))
      } else if detail == "Candidate patch" {
        if !string(library.payload, "patch").isEmpty {
          Label("Reviewable candidate", systemImage: "doc.badge.plus").font(.subheadline.bold())
          CodeBlock(text: string(library.payload, "patch"))
          Text("Unverified candidate · release approval remains separate.").font(.caption).foregroundStyle(.secondary)
        } else {
          Label("The patch appears after implementation.", systemImage: "doc.badge.clock").foregroundStyle(.secondary).padding(.vertical, 30)
        }
      } else {
        Label("Pinned plan & run receipts", systemImage: "checklist").font(.subheadline.bold())
        Text("Stage and child-session records come from the OFS controller.").font(.caption).foregroundStyle(.secondary)
        CodeBlock(text: pretty(["plan": library.payload["plan"] ?? [:], "run": library.run, "sessions": library.payload["events"] ?? []]))
      }
    }.padding(18).brandSurface()
  }
  private func action(_ identifier: String, _ title: String, symbol: String, perform: @escaping @MainActor () async -> Void) -> some View {
    nativeButton(identifier, action: { Task { await perform() } }, title: title) {
      Label(title, systemImage: symbol).font(.system(size: 12, weight: .semibold))
    }.disabled(library.busy)
  }
}
