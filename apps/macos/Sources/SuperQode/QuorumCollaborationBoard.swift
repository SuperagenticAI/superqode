import SwiftUI

@MainActor
struct QuorumCollaborationBoard: View {
  let run: [String: Any]
  var showFeed = true
  private var agents: [String: [String: Any]] { run["agents"] as? [String: [String: Any]] ?? [:] }
  private var guest: [String: Any] { run["superagentos"] as? [String: Any] ?? [:] }
  private var events: [[String: Any]] { run["collaboration_events"] as? [[String: Any]] ?? [] }
  private var running: Bool { string(run, "status") == "running" }
  private var handoffs: [[String: Any]] {
    let actions = Set(["proposal", "peer_grade", "challenge", "synthesis", "implementation", "frozen_diff",
                       "revision", "repair", "vote", "decision", "finding", "verification", "defect",
                       "applied", "apply_failed", "failed"])
    return events.filter { actions.contains(string($0, "action")) }
  }
  private var current: String {
    if run["can_apply"] as? Bool == true || run["applied"] as? Bool == true { return "apply" }
    let stage = string(run, "stage")
    let config = run["config"] as? [String: Any] ?? [:]
    let stages = config["stages"] as? [[String: Any]] ?? []
    let matching = stages.first { string($0, "id") == stage } ?? [:]
    let phase = string(matching, "phase", stage)
    if phase == "build" {
      let last = events.last { ["build_call", "frozen_diff"].contains(string($0, "action")) }
      if let last, string(last, "action") == "frozen_diff" { return "review" }
    }
    return phase == "qa" ? "verify" : phase
  }

  var body: some View {
    if agents.isEmpty {
      QuorumRunTeam(run: run)
    } else {
      VStack(alignment: .leading, spacing: 12) {
        pipeline
        if string(run, "execution_target") == "superagentos" { isolation }
        let lead = agents.keys.first { string(agents[$0] ?? [:], "role") == "lead" }
        let ids = (lead.map { [$0] } ?? []) + agents.keys.filter { $0 != lead }.sorted()
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 10)], alignment: .leading) {
          ForEach(ids, id: \.self) { id in
            QuorumSeatCard(member: id, seat: agents[id] ?? [:], running: running)
          }
        }
        if showFeed && !handoffs.isEmpty {
          QuorumHandoffs(items: handoffs)
        }
      }
    }
  }

  private var pipeline: some View {
    let steps = ["plan", "build", "review", "verify", "apply"]
    let titles = ["Plan", "Build", "Cross-review", "Verify", "Apply"]
    let active = current
    return HStack(spacing: 5) {
      ForEach(steps.indices, id: \.self) { i in
        if i > 0 { Image(systemName: "chevron.right").font(.caption2).foregroundStyle(.secondary) }
        let selected = steps[i] == active
        Text(titles[i]).font(.callout.weight(selected ? .bold : .regular))
          .foregroundStyle(selected ? Color.teal : Color.secondary)
          .padding(.horizontal, 7).padding(.vertical, 5)
          .background(Color.teal.opacity(selected ? 0.13 : 0), in: Capsule())
          .accessibilityAddTraits(selected ? .isSelected : [])
      }
      Spacer(minLength: 4)
      if active == "release" { Text("Release").foregroundStyle(.teal) }
      Text("Round \(run["round"] as? Int ?? 1)").font(.callout.monospacedDigit())
    }.lineLimit(1).minimumScaleFactor(0.78)
  }

  private var isolation: some View {
    let checkpoint = (guest["checkpoints"] as? [String])?.last
    let machine = string(guest, "name", string(guest, "machine"))
    return VStack(alignment: .leading, spacing: 5) {
      HStack {
        Label(machine, systemImage: "lock.shield").bold()
        Text("/work/" + string(guest, "space")).font(.callout.monospaced()).textSelection(.enabled)
        Spacer()
        Text(QuorumMachine.badge(string(guest, "network_mode"))).font(.callout.weight(.medium))
      }
      HStack {
        Text(string(guest, "verifier_isolation") == "ephemeral_vm" ? "Fresh disposable VM" : "Overlay fork")
        if let checkpoint {
          Spacer()
          Label(checkpoint, systemImage: "bookmark").textSelection(.enabled)
        }
      }.font(.caption).foregroundStyle(.secondary)
    }.padding(12).background(Color.indigo.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
  }
}

@MainActor
private struct QuorumSeatCard: View {
  let member: String
  let seat: [String: Any]
  let running: Bool

  var body: some View {
    let state = string(seat, "state", "idle")
    let role = string(seat, "role", "reviewer")
    let active = running && seat["started_at"] != nil
    let tint: Color = ["failed", "dissent"].contains(state) ? .orange :
      (state == "approved" ? .green : role == "lead" ? .indigo : .teal)
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        HarnessIcon(identity: HarnessIdentity(["id": member.hasPrefix("local-") ? "ollama" : member]), size: 26)
        Text(member == "superqode" ? "SuperQode" : member.capitalized).bold().lineLimit(1)
        Spacer(minLength: 1)
        Text(role.capitalized).font(.caption.weight(.medium)).foregroundStyle(tint)
          .padding(.horizontal, 7).padding(.vertical, 3).background(tint.opacity(0.12), in: Capsule())
      }
      HStack {
        Image(systemName: "circle.fill").font(.system(size: 8)).foregroundStyle(tint)
          .symbolEffect(.pulse, options: .repeating, isActive: active)
        Text(state.capitalized).font(.callout.weight(.medium))
        Spacer()
        Text("\(seat["calls"] as? Int ?? 0) calls")
        let elapsed = Double(seat["elapsed_ms"] as? Int ?? 0) / 1000
        if active, let started = seat["started_at"] as? Double {
          Text(Date(timeIntervalSince1970: started - elapsed), style: .timer)
            .fixedSize().accessibilityLabel("Active time")
        } else {
          Text(String(format: "%.1fs", elapsed))
        }
      }.font(.caption.monospacedDigit())
      Text(string(seat, "current_action")).font(.callout).foregroundStyle(.secondary)
        .lineLimit(2, reservesSpace: true).help(string(seat, "current_action"))
    }
    .padding(12).background(tint.opacity(0.06), in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).stroke(tint.opacity(active ? 0.6 : 0.16)))
  }
}

@MainActor
private struct QuorumHandoffs: View {
  let items: [[String: Any]]
  @State private var expanded = false

  var body: some View {
    VStack(alignment: .leading, spacing: 9) {
      HStack {
        Label("Handoffs", systemImage: "arrow.triangle.branch").font(.headline)
        Spacer()
        if items.count > 5 {
          Button(expanded ? "Latest five" : "Show all \(items.count)") { expanded.toggle() }
            .buttonStyle(.link)
        }
      }
      let start = expanded ? 0 : max(0, items.count - 5)
      ForEach(start..<items.count, id: \.self) { index in
        QuorumEventRow(event: items[index], compact: true)
      }
    }.padding(12).outlinedSurface(radius: 12)
  }
}
