import SwiftUI

struct QuorumMachine: Identifiable, Sendable {
  let id: String
  let name: String
  var power: String
  let network: String

  init?(_ row: [String: Any]) {
    let identity = string(row, "id")
    guard !identity.isEmpty else { return nil }
    id = identity
    name = string(row, "name", identity)
    power = string(row, "power", "unknown")
    network = string(row, "network", "unknown")
  }

  static func badge(_ mode: String) -> String {
    switch mode {
    case "offline": return "Offline · VSOCK"
    case "nat": return "Online · NAT"
    default: return "Network unknown"
    }
  }
}

struct QuorumTarget: Sendable {
  var guest = false
  var machine = ""
  var space = "quorum"
  var isolation = "overlay_fork"
  var autoStart = false
  var connected = false
  var machines: [QuorumMachine] = []
  var selected: QuorumMachine? { machines.first { $0.id == machine } }
  var network: String { selected?.network ?? "unknown" }
  var valid: Bool {
    !guest || (connected && selected != nil && ["offline", "nat"].contains(network)
      && space.range(of: "^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$", options: .regularExpression) != nil)
  }
  var key: String {
    guard guest else { return "local" }
    return ["superagentos", machine, space, network, isolation, String(autoStart), String(connected)]
      .joined(separator: "|")
  }
  var parameters: [String: Any] {
    ["machine": machine, "network_mode": network, "space": space,
     "verifier_isolation": isolation, "auto_start": autoStart]
  }
}

@MainActor
struct QuorumExecutionTarget: View {
  @EnvironmentObject private var app: Workspace
  @Binding var target: QuorumTarget
  let routes: [[String: Any]]
  let members: [String]
  @State private var guidance = ""
  @State private var revision = 0
  @State private var loading = false

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Label("Run on", systemImage: "desktopcomputer").font(.headline)
        Spacer()
        Picker("Execution target", selection: $target.guest) {
          Text("This Mac").tag(false)
          Text("SuperagentOS").tag(true)
        }
        .pickerStyle(.segmented).labelsHidden().frame(width: 270)
        .accessibilityIdentifier("quorum.executionTarget")
      }
      if target.guest {
        Divider()
        HStack {
          Picker("Machine", selection: $target.machine) {
            Text("Choose a machine").tag("")
            ForEach(target.machines) { row in
              Text(row.name + " · " + row.power.capitalized).tag(row.id)
            }
          }.disabled(loading || target.machines.isEmpty)
          if let machine = target.selected {
            Circle().fill(machine.power == "running" ? Color.green : Color.secondary)
              .frame(width: 8, height: 8).accessibilityHidden(true)
            Text(machine.power.capitalized)
            Text(QuorumMachine.badge(machine.network)).font(.caption.bold())
              .padding(.horizontal, 9).padding(.vertical, 5)
              .background((machine.network == "nat" ? Color.orange : Color.teal).opacity(0.12), in: Capsule())
          }
          if loading { ProgressView().controlSize(.small) }
          Button("Refresh machines", systemImage: "arrow.clockwise") { revision += 1 }
            .labelStyle(.iconOnly).disabled(loading)
        }
        if target.network == "nat" && target.connected {
          Label("This machine has internet access. Vendor usage applies.", systemImage: "network")
            .font(.callout).foregroundStyle(.orange)
        }
        if !guidance.isEmpty {
          Label(guidance, systemImage: "info.circle").foregroundStyle(.orange).textSelection(.enabled)
        }
        if target.connected {
          HStack {
            Text("Agent Space")
            TextField("quorum", text: $target.space).textFieldStyle(.roundedBorder)
              .font(.body.monospaced()).accessibilityLabel("Agent Space")
            Toggle("Start if stopped", isOn: $target.autoStart)
              .help("Start the selected machine when Quorum checks its readiness.")
          }
          if !target.valid {
            Text("Choose a machine with a known network mode and a simple space name up to 63 characters.")
              .foregroundStyle(.orange)
          } else {
            Text("Use a dedicated empty space at /work/" + target.space + ". Guest files and checkpoints stay in SuperagentOS.")
              .font(.callout).foregroundStyle(.secondary)
          }
          Picker("Verify in", selection: $target.isolation) {
            Text("Overlay fork").tag("overlay_fork")
            Text("Fresh disposable VM").tag("ephemeral_vm")
          }.pickerStyle(.segmented)
          readiness
        }
      }
    }
    .padding(14).outlinedSurface(radius: 12)
    .task(id: [String(target.guest), String(revision)]) {
      guard target.guest else { return }
      await discover()
    }
  }

  private var readiness: some View {
    VStack(alignment: .leading, spacing: 6) {
      ScrollView(.horizontal, showsIndicators: false) {
        HStack {
          ForEach(members, id: \.self) { id in
            let route = routes.first { string($0, "id") == id }
            let ready = route?["available"] as? Bool
            let tint = ready == nil ? Color.secondary : ready == true ? Color.teal : Color.orange
            HStack(spacing: 6) {
              HarnessIcon(identity: HarnessIdentity(["id": id]), size: 17)
              Text(id == "superqode" ? "SuperQode" : id.capitalized)
              Text(ready == nil ? "Pending" : ready == true ? "Ready" : "Check setup")
                .foregroundStyle(tint)
            }
            .font(.callout.weight(.medium)).padding(.vertical, 5).padding(.horizontal, 9)
            .background(tint.opacity(0.09), in: Capsule())
          }
        }
      }
      ForEach(Array(routes.enumerated()), id: \.offset) { _, route in
        if route["available"] as? Bool == false && string(route, "reason").contains("saos setup") {
          Text(string(route, "reason")).font(.caption.monospaced())
            .foregroundStyle(.orange).textSelection(.enabled)
        }
      }
    }
  }

  private func discover() async {
    loading = true
    guidance = ""
    target.connected = false
    defer { if !Task.isCancelled { loading = false } }
    do {
      let result = try await app.engine.call("quorum.superagentos.machines") as? [String: Any] ?? [:]
      guard !Task.isCancelled, target.guest else { return }
      let rows = result["machines"] as? [[String: Any]] ?? []
      var seen = Set<String>()
      let previousNetwork = target.network
      target.machines = rows.compactMap { QuorumMachine($0) }.filter { seen.insert($0.id).inserted }
      if target.selected == nil || (target.network == "nat" && previousNetwork != "nat") {
        // NAT must be chosen explicitly, even when it is the only machine.
        target.machine = target.machines.first { $0.network == "offline" }?.id ?? ""
      }
      target.connected = result["connected"] as? Bool == true
      guidance = string(result, "guidance")
      if target.connected && target.machines.isEmpty {
        guidance = "Create a machine in SuperagentOS and refresh this list."
      }
    } catch {
      if !Task.isCancelled { guidance = error.localizedDescription }
    }
  }
}
