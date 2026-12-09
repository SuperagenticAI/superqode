import SwiftUI

struct FactoryTeamReviewSheet: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss
  @ObservedObject var library: FactoryStudioLibrary
  let project: String

  @State private var gates: [[String: Any]] = []
  @State private var members: [[String: Any]] = []
  @State private var decisions: [[String: Any]] = []
  @State private var loaded = false
  @State private var busy = false
  @State private var error = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 13) {
      HStack {
        Text("Team reviews").font(.title2.bold())
        Spacer()
        Button("Refresh", systemImage: "arrow.clockwise") { Task { await load() } }
          .disabled(busy)
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
      }
      Text("Assign workflow gates to paired reviewers with access to this project.")
        .foregroundStyle(.secondary)
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      if !loaded && error.isEmpty { ProgressView("Loading team inbox…").controlSize(.small) }
      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          if loaded && gates.isEmpty {
            Label("No pending workflow gates", systemImage: "checkmark.circle").foregroundStyle(.secondary)
          }
          if loaded && !members.contains(where: { string($0, "role") == "reviewer" }) {
            Text("Share this project in Remote Access and pair a device with approval permission.")
              .font(.caption).foregroundStyle(.secondary)
          }
          ForEach(gates, id: \.teamID) { gate in gateCard(gate) }
          if !decisions.isEmpty {
            Text("Recent decisions").font(.headline)
            ForEach(decisions, id: \.teamID) { decision in
              HStack {
                Text(string(decision, "stage")).fontWeight(.medium)
                Text(string(decision, "decision").capitalized)
                Spacer()
                Text(string(decision, "reviewer")).foregroundStyle(.secondary)
                Text(Date(timeIntervalSince1970: decision["at"] as? Double ?? 0), style: .relative)
                  .foregroundStyle(.secondary)
              }.font(.caption)
            }
          }
        }
      }
    }.padding(24).frame(minWidth: 560, idealWidth: 680, minHeight: 360)
      .task { await load() }
  }

  private func gateCard(_ gate: [String: Any]) -> some View {
    let assigned = string(gate, "assignee")
    let reviewers = members.filter { string($0, "role") == "reviewer" }
    return VStack(alignment: .leading, spacing: 7) {
      HStack {
        Text(string(gate, "stage")).font(.headline)
        Text(string(gate, "state").capitalized).font(.caption).foregroundStyle(.secondary)
        Spacer()
        Menu {
          if !assigned.isEmpty { Button("Return to unassigned") { Task { await assign(gate, to: "") } } }
          ForEach(reviewers, id: \.teamID) { member in
            Button(string(member, "name")) { Task { await assign(gate, to: member.teamID) } }
              .disabled(member.teamID == assigned)
          }
        } label: {
          Label(assigned.isEmpty ? "Assign reviewer" : string(gate, "assignee_name"), systemImage: "person.crop.circle")
        }.disabled(busy || (assigned.isEmpty && reviewers.isEmpty))
      }
      Button(string(gate, "run")) {
        library.openWorkOrderTrace(string(gate, "run"), stage: string(gate, "stage"))
        dismiss()
      }.buttonStyle(.link).font(.caption.monospaced())
    }.padding(12).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
  }

  private func update(_ value: [String: Any]) {
    gates = value["gates"] as? [[String: Any]] ?? []
    members = value["members"] as? [[String: Any]] ?? []
    decisions = value["decisions"] as? [[String: Any]] ?? []
    loaded = true
  }

  private func load() async {
    guard !busy, library.project == project else { return }
    busy = true; error = ""
    defer { busy = false }
    do {
      let value = try await library.rpc(app.engine, "team.inbox")
      if !Task.isCancelled && library.project == project { update(value) }
    } catch {
      if !Task.isCancelled && library.project == project { self.error = error.localizedDescription }
    }
  }

  private func assign(_ gate: [String: Any], to reviewer: String) async {
    guard !busy, library.project == project else { return }
    busy = true; error = ""
    defer { busy = false }
    do {
      let updated = try await library.rpc(app.engine, "team.assign", [
        "run": string(gate, "run"), "stage": string(gate, "stage"), "gate_digest": string(gate, "gate_digest"),
        "expected": string(gate, "assignee"), "reviewer": reviewer, "confirmed": true
      ])
      if library.project == project { update(updated) }
    } catch { if library.project == project { self.error = error.localizedDescription } }
  }
}

private extension Dictionary where Key == String, Value == Any {
  var teamID: String { string(self, "id") }
}
