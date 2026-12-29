import SwiftUI

struct GuestDestination: Codable, Equatable, Sendable {
  static let labels = ["codex": "Codex", "claude": "Claude Code", "antigravity": "Antigravity", "grok": "Grok"]
  var machine = ""
  var name = ""
  var network = ""
  var agent = ""
  var complete: Bool { !machine.isEmpty && ["offline", "nat"].contains(network) && Self.labels[agent] != nil }
  var settings: JSONValue {
    .object(["machine": .string(machine), "network_mode": .string(network), "auto_start": .bool(false)])
  }

  static func from(_ job: RemoteRecord) -> Self? {
    let info = job.raw.object("guest")
    let request = job.raw.object("request")
    let harness = request.text("harness", job.text("harness"))
    guard !info.isEmpty || request.text("execution_target") == "superagentos" || harness.hasPrefix("superagentos:") else { return nil }
    return Self(machine: info.text("machine"), name: info.text("name", "SuperagentOS"),
                network: info.text("network_mode"), agent: info.text("agent"))
  }

  func add(to params: inout [String: JSONValue], profile: String) throws {
    guard complete, !profile.isEmpty else { throw CompanionError("Continue this VM thread on the Mac.") }
    params["profile"] = .string(profile)
    params["interaction_mode"] = .string("code")
    params["execution_target"] = .string("superagentos")
    params["superagentos"] = settings
    params["guest_agent"] = .string(agent)
  }

  static func progress(_ events: [RemoteRecord]) -> String {
    for event in events.reversed() {
      let data = event.raw.object("data")
      if data.text("event") == "superagentos.status" {
        let payload = data.object("payload")
        return payload.text("detail", payload.text("phase").capitalized)
      }
    }
    return ""
  }
}

struct GuestBadge: View {
  let guest: GuestDestination
  var body: some View {
    Label("VM · " + guest.name, systemImage: "lock.shield.fill")
      .font(.caption.weight(.semibold)).foregroundStyle(CompanionTheme.accent)
      .lineLimit(1).truncationMode(.middle).padding(.horizontal, 8).padding(.vertical, 4)
      .background(CompanionTheme.accent.opacity(0.1), in: Capsule())
  }
}

struct GuestDestinationPicker: View {
  @EnvironmentObject private var store: CompanionStore
  let project: String
  @Binding var target: GuestDestination?
  var team: Bool = false
  var compact: Bool = false
  var onAgents: ([RemoteRecord]) -> Void = { _ in }
  @State private var machines: [RemoteRecord] = []
  @State private var ready: [RemoteRecord] = []
  @State private var checking = false
  @State private var issue = ""
  @State private var revision = 0

  var body: some View {
    VStack(alignment: .leading, spacing: 0) {
      if compact, let target {
        GuestBadge(guest: target)
      } else if !machines.isEmpty || target != nil {
        VStack(alignment: .leading, spacing: 10) {
          Picker("Where to run", selection: Binding(get: { target != nil }, set: { guest in
            target = guest ? GuestDestination() : nil
          })) {
            Text("This Mac").tag(false)
            Text("SuperagentOS").tag(true)
          }.pickerStyle(.segmented)
          if let target {
            Menu {
              ForEach(machines) { machine in
                let running = machine.text("power") == "running"
                Button { select(machine) } label: {
                  Label(machine.text("name") + " · " + (running ? machine.text("network").uppercased() : "Start on Mac"),
                        systemImage: machine.id == target.machine ? "checkmark" : "desktopcomputer")
                }.disabled(!running)
              }
              Divider()
              Button("Refresh machines", systemImage: "arrow.clockwise") { revision += 1 }
            } label: {
              Label(target.name.isEmpty ? "Select a machine" : target.name + " · " + target.network.uppercased(),
                    systemImage: "desktopcomputer").lineLimit(1)
            }
            if checking { ProgressView("Checking guest CLIs…") }
            if !team && !ready.isEmpty {
              Picker("Guest CLI", selection: Binding(get: { target.agent }, set: { self.target?.agent = $0 })) {
                Text("Choose a CLI").tag("")
                ForEach(ready) { agent in Text(GuestDestination.labels[agent.id] ?? agent.id).tag(agent.id) }
              }
            }
            if !issue.isEmpty { Text(issue).foregroundStyle(CompanionTheme.warning).font(.footnote) }
            if !team {
              Text("Uses the guest sign-in. Review VM changes before applying them to this Mac.")
                .font(.footnote).foregroundStyle(.secondary)
              if target.agent == "grok" {
                Text("Grok runs tools without permission prompts in this VM.").font(.footnote).foregroundStyle(CompanionTheme.warning)
              }
            }
          }
        }
      } else if team {
        Label("This Mac", systemImage: "desktopcomputer")
      }
    }
    .task(id: project + String(revision)) {
      do {
        let report = try await store.projectRequest("quorum.superagentos.machines", project: project)
        guard !Task.isCancelled else { return }
        machines = report.flag("connected") ? report.records("machines") : []
        issue = ""
      } catch {
        if !Task.isCancelled { machines = []; issue = "Reconnect SuperagentOS on the Mac." }
      }
    }
    .task(id: [project, target?.machine ?? "", target?.network ?? "", String(target != nil), String(revision), machines.map { $0.id + $0.text("power") + $0.text("network") }.joined(separator: ",")]) {
      ready = []
      onAgents([])
      checking = false
      guard let guest = target else { return }
      if guest.machine.isEmpty {
        if let first = machines.first(where: { $0.text("power") == "running" }) { select(first) }
        else { issue = "Start a machine on your Mac, then refresh." }
        return
      }
      guard machines.contains(where: { $0.id == guest.machine && $0.text("power") == "running" && $0.text("network") == guest.network }) else {
        target?.agent = ""
        issue = "Select a running machine to continue."
        return
      }
      checking = true
      do {
        let report = try await store.projectRequest("quorum.superagentos.agent_check", project: project,
          fields: ["machine": .string(guest.machine)])
        guard !Task.isCancelled, target?.machine == guest.machine else { return }
        guard report.text("machine") == guest.machine, report.text("network") == guest.network else {
          throw CompanionError("The machine changed. Refresh and select it again.")
        }
        ready = report.records("agents").filter { $0.flag("ready") && GuestDestination.labels[$0.id] != nil }
        if !ready.contains(where: { $0.id == guest.agent }) { target?.agent = "" }
        onAgents(ready)
        issue = ready.isEmpty ? "Set up and sign in to a CLI in the VM on your Mac." : ""
      } catch {
        guard !Task.isCancelled else { return }
        target?.agent = ""
        issue = error.localizedDescription
      }
      checking = false
    }
  }

  private func select(_ machine: RemoteRecord) {
    guard target?.machine != machine.id || target?.network != machine.text("network") else { revision += 1; return }
    target = GuestDestination(machine: machine.id, name: machine.text("name"), network: machine.text("network"))
  }
}

struct GuestReviewCard: View {
  @EnvironmentObject private var store: CompanionStore
  let project: String
  let jobID: String
  let receipt: [String: JSONValue]
  let refresh: () async -> Void
  @State private var review = false

  var body: some View {
    if receipt.flag("has_changes") {
      if receipt.flag("applied") {
        Label("Applied to Mac", systemImage: "checkmark.circle").font(.subheadline).foregroundStyle(.green)
      } else if store.features.flag("superagentos_threads") && store.toolProjects.contains(where: { $0.id == project }) {
        Button { review = true } label: {
          Label("Review VM Changes", systemImage: "doc.text.magnifyingglass")
        }.buttonStyle(.bordered)
          .sheet(isPresented: $review) {
            NavigationStack { GuestPatchView(project: project, jobID: jobID, refresh: refresh) }
          }
      }
    }
  }
}

private struct GuestPatchView: View {
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  let project: String
  let jobID: String
  let refresh: () async -> Void
  @State private var patch: [String: JSONValue] = [:]
  @State private var confirming = false
  @State private var saving = false
  @State private var message = ""
  @State private var key = UUID().uuidString

  var body: some View {
    List {
      if patch.isEmpty && message.isEmpty { ProgressView("Loading VM changes…") }
      if !patch.isEmpty {
        Section("Changed files") {
          ForEach(patch["files_changed"]?.array.map(\.text) ?? [], id: \.self) { Text($0).font(.footnote.monospaced()) }
        }
        Section("Changes") { PatchText(diff: patch.text("diff")) }
        Section {
          if patch.flag("applied") {
            Label("Applied to Mac", systemImage: "checkmark.circle")
          } else {
            Button("Apply to Mac") { confirming = true }
              .disabled(!store.canMutate || !store.permissions.contains("approve") || patch.flag("truncated") || saving || patch.text("patch_sha256").isEmpty || patch.text("diff").isEmpty)
            if !store.permissions.contains("approve") { Text("Enable approval permission for this device on the Mac.").font(.footnote) }
            if patch.flag("truncated") { Text("Preview shortened. Review and apply the full patch on your Mac.").font(.footnote) }
          }
        }
      }
      if !message.isEmpty { Text(message).foregroundStyle(CompanionTheme.warning) }
    }
    .navigationTitle("Review VM Changes").navigationBarTitleDisplayMode(.inline)
    .toolbar { Button("Close") { dismiss() }.disabled(saving) }
    .interactiveDismissDisabled(saving)
    .task {
      do { patch = try await store.projectRequest("threads.superagentos.preview", project: project, fields: ["job_id": .string(jobID)]) }
      catch { message = error.localizedDescription }
    }
    .confirmationDialog("Apply these reviewed changes to \(store.projectLabel(project)) on the Mac?", isPresented: $confirming, titleVisibility: .visible) {
      Button("Apply to Mac") { Task { await apply() } }
    }
  }

  private func apply() async {
    guard !saving, store.canMutate, store.permissions.contains("approve"), !patch.flag("truncated") else { return }
    saving = true
    defer { saving = false }
    do {
      let result = try await store.projectRequest("threads.superagentos.apply", project: project,
        fields: ["job_id": .string(jobID), "patch_sha256": .string(patch.text("patch_sha256"))], key: key)
      guard result.flag("applied") else { throw CompanionError("Check the result on your Mac.") }
      patch["applied"] = .bool(true)
      await refresh()
      if result.flag("warning") { message = "Check the Mac for a recovery notice." } else { dismiss() }
    } catch { message = error.localizedDescription }
  }
}

struct PatchText: View {
  let diff: String
  var body: some View {
    ScrollView(.horizontal) {
      Text(verbatim: diff).font(.system(.caption, design: .monospaced)).textSelection(.enabled)
        .fixedSize(horizontal: true, vertical: true)
    }
  }
}
