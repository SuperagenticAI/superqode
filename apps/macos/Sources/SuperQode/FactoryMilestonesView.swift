import AppKit
import SwiftUI

struct FactoryMilestonesView: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool

  @State private var items: [[String: Any]] = []
  @State private var recent: [[String: Any]] = []
  @State private var editing: Draft?
  @State private var title = ""
  @State private var owner = ""
  @State private var spec = ""
  @State private var link = ""
  @State private var runs: [String] = []
  @State private var runPicker = ""
  @State private var manualRun = ""
  @State private var busy = false
  @State private var loaded = false
  @State private var error = ""
  @State private var editError = ""
  @State private var copied = ""
  @State private var refreshingPR = ""

  private struct Draft: Identifiable {
    let id: String
    let digest: String
    var isNew: Bool { digest.isEmpty }
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        HStack {
          Text("Milestones").font(.title2.bold())
          Spacer()
          Button {
            Task { await load() }
          } label: {
            Label("Refresh", systemImage: "arrow.clockwise")
          }
          Button {
            begin([:])
          } label: {
            Label("New milestone", systemImage: "plus")
          }.buttonStyle(.borderedProminent)
        }.disabled(busy)
        if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
        if !loaded && error.isEmpty { ProgressView("Loading milestones…").controlSize(.small) }
        if loaded && items.isEmpty {
          Text("Add a specification and link WorkOrders to follow their review and delivery.")
            .foregroundStyle(.secondary)
        }
        ForEach(items, id: \.milestoneID) { item in
          milestone(item)
        }
      }.padding(.bottom, 20)
    }
    .task(id: [library.project, String(active)]) {
      guard active else { return }
      await load()
    }
    .onChange(of: active) { _, shown in if !shown { editing = nil } }
    .sheet(item: $editing) { draft in
      editor(draft)
    }
  }

  private func milestone(_ item: [String: Any]) -> some View {
    let workOrders = item["work_orders"] as? [[String: Any]] ?? []
    let externalLink = URL(string: string(item, "link"))
    return VStack(alignment: .leading, spacing: 9) {
      HStack {
        Text(string(item, "title")).font(.headline)
        Spacer()
        Button("Edit…") { begin(item) }.disabled(busy)
        Button(copied == item.milestoneID ? "Copied" : "Copy status update") {
          Task { await copyUpdate(item.milestoneID) }
        }.disabled(workOrders.isEmpty || busy)
      }
      if !string(item, "owner").isEmpty {
        Label(string(item, "owner"), systemImage: "person").font(.caption).foregroundStyle(.secondary)
      }
      Text(string(item, "spec")).font(.callout).textSelection(.enabled)
      if let externalLink, externalLink.scheme == "https" {
        Link("Open linked issue or spec", destination: externalLink).font(.callout)
      }
      ForEach(workOrders, id: \.milestoneID) { row in
        Divider()
        workOrder(row, milestone: item.milestoneID)
      }
      if workOrders.isEmpty {
        Text("No linked WorkOrders").font(.caption).foregroundStyle(.secondary)
      }
    }.padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
  }

  private func workOrder(_ row: [String: Any], milestone: String) -> some View {
    let state = string(row, "state")
    let verification = string(row, "verification_receipt")
    let delivery = string(row, "delivery_receipt")
    let open = state != "unavailable"
    return VStack(alignment: .leading, spacing: 6) {
      HStack {
        Text(string(row, "goal", row.milestoneID)).font(.callout.weight(.medium)).lineLimit(2)
        Spacer()
        Text(state.replacingOccurrences(of: "_", with: " ").capitalized)
          .font(.caption).foregroundStyle(state == "needs_attention" ? .orange : .secondary)
      }
      HStack {
        if open {
          Button("Trace") {
            library.openWorkOrderTrace(row.milestoneID, stage: string(row, "blocked_task"))
          }.buttonStyle(.link)
        }
        if !verification.isEmpty {
          Button("Verification · " + string(row, "verification_state")) {
            library.openWorkOrderTrace(row.milestoneID, receipt: verification)
          }.buttonStyle(.link)
        }
        if !delivery.isEmpty {
          Button("Delivery receipt") {
            library.openWorkOrderTrace(row.milestoneID, receipt: delivery)
          }.buttonStyle(.link)
        }
        if let pr = URL(string: string(row, "pr_url")), pr.scheme == "https" {
          Link("Open PR", destination: pr)
        }
        if row["can_refresh_pr"] as? Bool == true {
          Button(refreshingPR == row.milestoneID ? "Checking PR…" : "Refresh from GitHub") {
            Task { await refreshPR(row, milestone: milestone) }
          }.buttonStyle(.link).disabled(!refreshingPR.isEmpty)
        }
        Spacer()
        if !string(row, "source").isEmpty {
          Text(string(row, "source").capitalized + " intake").font(.caption).foregroundStyle(.secondary)
        }
      }.font(.caption)
    }
  }

  private func begin(_ item: [String: Any]) {
    title = string(item, "title"); owner = string(item, "owner")
    spec = string(item, "spec"); link = string(item, "link")
    runs = item["runs"] as? [String] ?? []; runPicker = ""; manualRun = ""; editError = ""
    let id = item.isEmpty ? "milestone_" + UUID().uuidString.lowercased().replacingOccurrences(of: "-", with: "") : item.milestoneID
    editing = Draft(id: id, digest: string(item, "digest"))
  }

  private func editor(_ draft: Draft) -> some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(draft.isNew ? "New milestone" : "Edit milestone").font(.title2.bold())
      Form {
        TextField("Title", text: $title)
        TextField("Owner", text: $owner)
        TextField("Issue or spec URL", text: $link)
        TextField("Specification and acceptance criteria", text: $spec, axis: .vertical).lineLimit(4...7)
      }.textFieldStyle(.roundedBorder)
      HStack {
        Picker("Recent WorkOrders", selection: $runPicker) {
          Text("Select a run").tag("")
          ForEach(recent, id: \.milestoneID) { row in
            Text(String(string(row, "goal", row.milestoneID).prefix(80))).tag(row.milestoneID)
          }
        }
        Button("Link") { attach(runPicker); runPicker = "" }
          .disabled(runPicker.isEmpty || runs.contains(runPicker) || runs.count >= 20)
      }
      HStack {
        TextField("Full WorkOrder ID", text: $manualRun).textFieldStyle(.roundedBorder)
        Button("Link by ID") { attach(manualRun); manualRun = "" }
          .disabled(manualRun.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || runs.count >= 20)
      }
      if !runs.isEmpty {
        ScrollView {
          VStack(alignment: .leading, spacing: 5) {
            ForEach(runs, id: \.self) { run in
              HStack {
                Text(run).font(.caption.monospaced())
                Spacer()
                Button {
                  runs.removeAll { $0 == run }
                } label: {
                  Label("Unlink", systemImage: "minus.circle")
                }.buttonStyle(.borderless)
              }
            }
          }
        }.frame(maxHeight: 130)
      }
      if !editError.isEmpty { FactoryNoticeBanner(text: editError, isFailure: true) }
      HStack {
        Button("Cancel") { editing = nil }.keyboardShortcut(.cancelAction).disabled(busy)
        Spacer()
        Button("Save milestone") { Task { await save(draft) } }
          .buttonStyle(.borderedProminent)
          .disabled(busy || title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || spec.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      }
    }.padding(24).frame(minWidth: 520, idealWidth: 600)
  }

  private func attach(_ input: String) {
    let reference = input.trimmingCharacters(in: .whitespacesAndNewlines)
    if !reference.isEmpty, !runs.contains(reference), runs.count < 20 { runs.append(reference) }
  }

  private func load() async {
    let ticket = library.navigation.ticket()
    do {
      let result = try await library.rpc(app.engine, "milestones.list")
      guard library.navigation.isCurrent(ticket), !Task.isCancelled else { return }
      items = result["items"] as? [[String: Any]] ?? []
      recent = result["recent_runs"] as? [[String: Any]] ?? []
      loaded = true
      error = ""
    } catch {
      if library.navigation.isCurrent(ticket), !Task.isCancelled { self.error = error.localizedDescription }
    }
  }

  private func save(_ draft: Draft) async {
    guard !busy else { return }
    let ticket = library.navigation.ticket()
    busy = true; editError = ""; copied = ""
    defer { busy = false }
    do {
      _ = try await library.rpc(app.engine, "milestones.save", [
        "id": draft.id, "digest": draft.digest, "title": title, "owner": owner, "spec": spec,
        "link": link, "runs": runs, "confirmed": true
      ])
      guard library.navigation.isCurrent(ticket) else { return }
      editing = nil
      await load()
    } catch {
      if library.navigation.isCurrent(ticket) { editError = error.localizedDescription }
    }
  }

  private func copyUpdate(_ id: String) async {
    let ticket = library.navigation.ticket()
    do {
      let result = try await library.rpc(app.engine, "milestones.status", ["id": id])
      guard library.navigation.isCurrent(ticket) else { return }
      NSPasteboard.general.clearContents()
      NSPasteboard.general.setString(string(result, "text"), forType: .string)
      copied = id
    } catch {
      if library.navigation.isCurrent(ticket) { self.error = error.localizedDescription }
    }
  }

  private func refreshPR(_ row: [String: Any], milestone: String) async {
    guard refreshingPR.isEmpty else { return }
    let ticket = library.navigation.ticket()
    refreshingPR = row.milestoneID
    defer { refreshingPR = "" }
    do {
      _ = try await library.rpc(app.engine, "milestones.refresh_pr", [
        "id": milestone, "run": row.milestoneID, "delivery": string(row, "delivery_receipt"),
        "confirmed": true
      ])
      guard library.navigation.isCurrent(ticket) else { return }
      copied = ""
      await load()
    } catch {
      if library.navigation.isCurrent(ticket) { self.error = error.localizedDescription }
    }
  }
}

private extension Dictionary where Key == String, Value == Any {
  var milestoneID: String { string(self, "id") }
}
