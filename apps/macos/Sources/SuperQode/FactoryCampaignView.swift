import SwiftUI

struct FactoryCampaignView: View {
  @EnvironmentObject var app: Workspace
  @ObservedObject var studio: FactoryStudioLibrary
  var active: Bool
  @StateObject private var library = FactoryCampaignLibrary()
  @State private var kind = ""
  @State private var source = ""
  @State private var confirmation = ""
  private var manifest: [String: Any] { library.current["manifest"] as? [String: Any] ?? [:] }
  private var policy: [String: Any] { manifest["policy"] as? [String: Any] ?? [:] }
  private var state: [String: Any] { library.current["state"] as? [String: Any] ?? [:] }
  private var idle: Bool { !library.busy && !studio.busy && !app.anyActive && !app.busy }
  private var arguments: [String: Any] { ["id": library.selected, "digest": string(manifest, "digest")] }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 10) {
        Text("Improvement campaigns").font(.title2.bold())
        Text("Save an opt-in experiment policy in the Factory definition. The campaign limits spend and pauses for uncertain evidence or human review.")
          .font(.caption).foregroundStyle(.secondary)
        FactoryActionRow {
          Button("Refresh campaigns") { Task { await library.perform(app.engine, "list") } }.disabled(!idle)
          Button("Prepare campaign from saved policy…") { confirmation = "create" }.disabled(!idle)
        }
        Picker("Campaign", selection: $library.selected) {
          Text("Choose a campaign").tag("")
          ForEach(library.campaigns.map { string($0["manifest"] as? [String: Any] ?? [:], "id") }, id: \.self) { identity in
            Text(String(identity.prefix(22))).tag(identity)
          }
        }
        if !manifest.isEmpty {
          let reserved = library.current["reserved_experiments"] as? Int ?? 0
          let limit = policy["max_experiments"] as? Int ?? 0
          let observed = library.current["observed"] as? [String: Any] ?? [:]
          let cost = (observed["cost_usd"] as? NSNumber)?.doubleValue.formatted(.currency(code: "USD")) ?? "Unknown"
          let stopped = library.current["stop_requested"] as? Bool == true
          Text((stopped ? "Draining or stopped" : string(state, "status").capitalized) +
            " · \(reserved)/\(limit) reserved · \(cost) measured").font(.callout.weight(.medium))
          if !string(state, "reason").isEmpty {
            Text(string(state, "reason")).font(.caption).foregroundStyle(.secondary)
          }
          Picker("Trigger", selection: $kind) {
            Text("Choose a trigger").tag("")
            ForEach(policy["triggers"] as? [String] ?? [], id: \.self) { value in Text(value.replacingOccurrences(of: "_", with: " ")).tag(value) }
          }
          if kind == "reviewed_failure" { TextField("Reviewed failure ID", text: $source).textFieldStyle(.roundedBorder) }
          FactoryActionRow {
            Button("Review event source") {
              var params = arguments; params["kind"] = kind; params["source"] = source
              Task { await library.perform(app.engine, "event.preview", params) }
            }.disabled(!idle || kind.isEmpty || (kind == "reviewed_failure" && source.isEmpty))
            Button("Queue reviewed event…") { confirmation = "enqueue" }.disabled(!idle || library.preview.isEmpty)
          }
          if !library.preview.isEmpty { CodeBlock(text: pretty(library.preview)) }
          FactoryActionRow {
            Button("Run next bounded experiment…") { confirmation = "run" }.disabled(!idle || stopped || string(state, "status") != "ready")
            Button("Start bounded campaign worker…") { confirmation = "worker" }.disabled(!idle || stopped || string(state, "status") != "ready")
            Button("Stop after current action…") { confirmation = "stop" }.disabled(library.busy || stopped)
          }
          if studio.busy { Button("Cancel active Factory job") { Task { await studio.cancel(engine: app.engine) } } }
          let events = state["events"] as? [[String: Any]] ?? []
          if !events.isEmpty { eventList(events) }
          DisclosureGroup("Campaign evidence & budget") { CodeBlock(text: pretty(library.current)) }
        }
        if !library.failure.isEmpty { Text(library.failure).foregroundStyle(.orange).textSelection(.enabled) }
      }.padding(.top, 8)
    }.font(.caption)
    .task(id: app.projectID + String(active)) {
      guard active else { return }; library.enter(app.projectID); await library.perform(app.engine, "list")
    }
    .onChange(of: library.selected) { _, _ in kind = ""; source = ""; library.clearPreview(); confirmation = "" }
    .onChange(of: kind) { _, _ in library.clearPreview() }
    .onChange(of: source) { _, _ in library.clearPreview() }
    .onChange(of: app.projectID) { _, _ in confirmation = ""; library.enter(app.projectID) }
    .onChange(of: active) { _, value in if !value { confirmation = "" } }
    .factoryConfirmation(
      isPresented: Binding(get: { !confirmation.isEmpty }, set: { if !$0 { confirmation = "" } }),
      title: "Confirm bounded automation",
      message: ["run", "worker"].contains(confirmation) ? "Enable bounded model execution for admitted events? The worker stops at the campaign deadline, hold or review boundary. No adoption or release is authorized." : confirmation == "stop" ? "Stop admitting further experiments? The current action may finish within its budget; use Cancel active Factory job to interrupt it." : confirmation == "enqueue" ? "Queue this exact reviewed source and digest? Queuing makes no model calls." : "Pin the saved Factory's enabled policy and experiment budget? This does not start models.",
      kind: confirmation == "stop" ? .caution : .improve,
      badges: ["run", "worker"].contains(confirmation)
        ? [FactoryConfirmBadge(label: "Bounded budget", symbol: "gauge.with.dots.needle.67percent", color: Brand.pink)]
        : [FactoryConfirmBadge(label: "No model calls", symbol: "bolt.slash", color: Color(red: 0.14, green: 0.62, blue: 0.42))],
      confirmTitle: "Continue",
      onCancel: { confirmation = "" },
      onConfirm: { let action = confirmation; confirmation = ""; execute(action) }
    )
  }
  private func eventList(_ events: [[String: Any]]) -> some View {
    VStack(alignment: .leading, spacing: 5) {
      Text("Admitted experiments").font(.headline)
      ForEach(Array(events.reversed().enumerated()), id: \.offset) { _, event in
        HStack {
          Text(string(event, "kind").replacingOccurrences(of: "_", with: " ").capitalized)
          Text(string(event, "status").capitalized).foregroundStyle(.secondary)
          Spacer()
          let plan = string(event, "plan")
          if !plan.isEmpty {
            Button("Review comparison") {
              let ticket = studio.navigation.ticket()
              Task {
                await studio.openImprovement(engine: app.engine, id: plan)
                guard studio.navigation.isCurrent(ticket), string(studio.improvementPlan, "id") == plan else { return }
                studio.navigation.select("ImproveEvidence")
              }
            }.buttonStyle(.borderless)
          }
        }.font(.callout).padding(7).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
      }
    }
  }

  private func execute(_ action: String) {
    let identity = app.projectID
    var params = arguments
    if action == "enqueue" {
      params["kind"] = library.preview["kind"]; params["key"] = library.preview["key"]
      params["source"] = library.preview["source"]; params["source_digest"] = library.preview["digest"]
    }
    Task {
      guard app.projectID == identity else { return }
      if ["run", "worker"].contains(action) {
        await studio.start(engine: app.engine, action: action == "worker" ? "campaign-worker" : "campaign-run", extra: ["campaign": params["id"] ?? "", "campaign_digest": params["digest"] ?? ""])
        guard app.projectID == identity else { return }; await library.perform(app.engine, "list"); await studio.refreshImprovements(engine: app.engine)
      } else { await library.perform(app.engine, action, params) }
    }
  }
}
