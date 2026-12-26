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
  @State private var work: Draft?
  @State private var goal = ""
  @State private var review: [String: Any] = [:]
  @State private var requestID = ""
  @State private var outbound: Outbound?
  @State private var credential = ""
  @State private var issueNotice = ""
  @State private var published = ""
  @State private var shared = false

  private struct Draft: Identifiable {
    let id: String
    let digest: String
    var isNew: Bool { digest.isEmpty }
  }

  private struct Outbound: Identifiable {
    let id = UUID()
    let milestone: String
    let run: String
    let preview: [String: Any]
    var isCheck: Bool { !run.isEmpty }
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
        if !published.isEmpty { FactoryNoticeBanner(text: published, isFailure: false) }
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
    .onChange(of: active) { _, shown in
      if !shown { editing = nil; work = nil; outbound = nil; credential = "" }
    }
    .sheet(item: $editing) { draft in
      editor(draft)
    }
    .sheet(item: $work) { draft in workEditor(draft) }
    .sheet(item: $outbound, onDismiss: { credential = "" }) { draft in publishEditor(draft) }
  }

  private func milestone(_ item: [String: Any]) -> some View {
    let workOrders = item["work_orders"] as? [[String: Any]] ?? []
    let externalLink = URL(string: string(item, "link"))
    return VStack(alignment: .leading, spacing: 9) {
      HStack {
        Text(string(item, "title")).font(.headline)
        Spacer()
        Button("Queue work…") { beginWork(item) }.disabled(busy)
        Button("Edit…") { begin(item) }.disabled(busy)
        Button(copied == item.milestoneID ? "Copied" : "Copy status update") {
          Task { await copyUpdate(item.milestoneID) }
        }.disabled(workOrders.isEmpty || busy)
      }
      if !string(item, "owner").isEmpty {
        Label(string(item, "owner"), systemImage: "person").font(.caption).foregroundStyle(.secondary)
      }
      if item["shared"] as? Bool == true {
        Label("Shared with project members", systemImage: "person.2").font(.caption).foregroundStyle(.secondary)
      }
      Text(string(item, "spec")).font(.callout).textSelection(.enabled)
      if let externalLink, externalLink.scheme == "https" {
        HStack {
          Link("Open linked issue or spec", destination: externalLink)
          if !workOrders.isEmpty && ["github.com", "linear.app"].contains(externalLink.host ?? "") {
            Button("Review issue update…") { Task { await prepareOutbound(item.milestoneID) } }
              .buttonStyle(.link).disabled(busy)
          }
        }.font(.callout)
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
          Button("WorkOrder") {
            library.run = row.milestoneID
            library.navigation.select("Runs")
          }.buttonStyle(.link)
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
        Spacer()
        if !string(row, "source").isEmpty {
          Text(string(row, "source").capitalized + " intake").font(.caption).foregroundStyle(.secondary)
        }
      }.font(.caption)
      if !string(row, "pr_url").isEmpty {
        prActions(row, milestone: milestone)
      }
    }
  }

  private func prActions(_ row: [String: Any], milestone: String) -> some View {
    let state = string(row, "state")
    return HStack {
        if let pr = URL(string: string(row, "pr_url")), pr.scheme == "https" {
          Link("Open PR", destination: pr)
        }
        if let check = URL(string: string(row, "github_check_url")), check.scheme == "https" {
          Link(state == "pull_request_head_changed" ? "Previous commit Check" : "Open Check", destination: check)
        }
        if row["can_refresh_pr"] as? Bool == true {
          Button(refreshingPR == row.milestoneID ? "Checking PR…" : "Refresh from GitHub") {
            Task { await refreshPR(row, milestone: milestone) }
          }.buttonStyle(.link).disabled(!refreshingPR.isEmpty)
          if string(row, "verification_state") == "passed", state != "pull_request_head_changed" {
            Button("Review GitHub Check…") {
              Task { await prepareOutbound(milestone, run: row.milestoneID) }
            }.buttonStyle(.link).disabled(busy)
          }
        }
        Spacer()
    }.font(.caption)
  }

  private func begin(_ item: [String: Any]) {
    title = string(item, "title"); owner = string(item, "owner")
    spec = string(item, "spec"); link = string(item, "link")
    runs = item["runs"] as? [String] ?? []; runPicker = ""; manualRun = ""; editError = ""
    credential = ""; issueNotice = ""
    shared = item["shared"] as? Bool == true
    let id = item.isEmpty ? "milestone_" + UUID().uuidString.lowercased().replacingOccurrences(of: "-", with: "") : item.milestoneID
    editing = Draft(id: id, digest: string(item, "digest"))
  }

  private func editor(_ draft: Draft) -> some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(draft.isNew ? "New milestone" : "Edit milestone").font(.title2.bold())
      Form {
        TextField("Title", text: $title).controlSize(.large)
        TextField("Owner", text: $owner).controlSize(.large)
        TextField("Issue or spec URL", text: $link).controlSize(.large)
        WritingField("Specification and acceptance criteria", text: $spec, size: .goal)
      }.textFieldStyle(.roundedBorder)
      Toggle("Share progress with paired project members", isOn: $shared)
      if !link.isEmpty {
        HStack {
          if URL(string: link)?.host == "linear.app" {
            SecureField("Linear API key for this read", text: $credential).controlSize(.large).textFieldStyle(.roundedBorder)
          }
          Button("Load issue for review") { Task { await loadIssue() } }.disabled(busy)
        }
      }
      if !issueNotice.isEmpty { Text(issueNotice).font(.caption).foregroundStyle(.secondary) }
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
        TextField("Full WorkOrder ID", text: $manualRun).controlSize(.large).textFieldStyle(.roundedBorder)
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

  private func loadIssue() async {
    let ticket = library.navigation.ticket()
    let source = link
    busy = true; editError = ""; issueNotice = ""
    defer { busy = false; credential = "" }
    do {
      let issue = try await library.rpc(app.engine, "milestones.issue.inspect", [
        "url": source, "credential": credential
      ])
      guard library.navigation.isCurrent(ticket), editing != nil, link == source else { return }
      title = string(issue, "title"); spec = string(issue, "body"); link = string(issue, "url")
      issueNotice = issue["truncated"] as? Bool == true
        ? "Review the imported excerpt and add any missing acceptance criteria."
        : "Review the issue and confirm the acceptance criteria before saving."
    } catch {
      if library.navigation.isCurrent(ticket) { editError = error.localizedDescription }
    }
  }

  private func beginWork(_ item: [String: Any]) {
    goal = string(item, "title") + "\n\n" + string(item, "spec")
    review = [:]; editError = ""; requestID = UUID().uuidString
    work = Draft(id: item.milestoneID, digest: string(item, "digest"))
  }

  private func workEditor(_ draft: Draft) -> some View {
    VStack(alignment: .leading, spacing: 13) {
      Text("Queue milestone WorkOrder").font(.title2.bold())
      WritingField("Task and acceptance criteria", text: $goal, size: .goal).disabled(busy)
        .onChange(of: goal) { _, _ in review = [:]; requestID = UUID().uuidString }
      if !review.isEmpty {
        Text("Stages \((review["stages"] as? [String] ?? []).joined(separator: " → "))")
        Text("Factory revision \(String(string(review, "snapshot_digest").prefix(19)))")
          .font(.caption.monospaced()).foregroundStyle(.secondary)
      }
      if !editError.isEmpty { FactoryNoticeBanner(text: editError, isFailure: true) }
      HStack {
        Button("Cancel") { work = nil }.keyboardShortcut(.cancelAction).disabled(busy)
        Spacer()
        Button(review.isEmpty ? "Review WorkOrder" : "Confirm and queue") {
          Task { await queue(draft) }
        }.buttonStyle(.borderedProminent).disabled(busy || goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      }
    }.padding(24).frame(minWidth: 500, idealWidth: 590)
  }

  private func queue(_ draft: Draft) async {
    let ticket = library.navigation.ticket()
    busy = true; editError = ""
    defer { busy = false }
    do {
      if review.isEmpty {
        let result = try await library.rpc(app.engine, "milestones.work.preview", ["id": draft.id, "goal": goal])
        if library.navigation.isCurrent(ticket), work?.id == draft.id { review = result }
      } else {
        _ = try await library.rpc(app.engine, "milestones.work.queue", [
          "id": draft.id, "goal": goal, "digest": string(review, "digest"),
          "request_id": requestID, "confirmed": true
        ])
        guard library.navigation.isCurrent(ticket) else { return }
        work = nil
        await load()
      }
    } catch { if library.navigation.isCurrent(ticket) { editError = error.localizedDescription } }
  }

  private func prepareOutbound(_ id: String, run: String = "") async {
    let ticket = library.navigation.ticket()
    busy = true; error = ""; editError = ""; published = ""; credential = ""
    defer { busy = false }
    do {
      let result = try await library.rpc(app.engine, run.isEmpty ? "milestones.issue.preview" : "milestones.check.preview",
        run.isEmpty ? ["id": id] : ["id": id, "run": run])
      if library.navigation.isCurrent(ticket) { outbound = Outbound(milestone: id, run: run, preview: result) }
    } catch { if library.navigation.isCurrent(ticket) { self.error = error.localizedDescription } }
  }

  private func publishEditor(_ draft: Outbound) -> some View {
    let destination = string(draft.preview, draft.isCheck ? "url" : "destination")
    return VStack(alignment: .leading, spacing: 13) {
      Text(draft.isCheck ? "Publish protected verification" : "Publish issue status").font(.title2.bold())
      Text(destination).font(.caption).textSelection(.enabled)
      if draft.isCheck {
        Text("Commit \(string(draft.preview, "commit"))").font(.caption.monospaced()).textSelection(.enabled)
        Text("Verification \(string(draft.preview, "verification_digest"))").font(.caption.monospaced()).textSelection(.enabled)
        SecureField("Checks write token (optional if configured)", text: $credential).controlSize(.large).textFieldStyle(.roundedBorder)
      } else {
        ScrollView { Text(string(draft.preview, "body")).font(.callout.monospaced()).textSelection(.enabled) }.frame(maxHeight: 230)
        if URL(string: destination)?.host == "linear.app" {
          SecureField("Linear API key for this update", text: $credential).controlSize(.large).textFieldStyle(.roundedBorder)
        }
      }
      if !editError.isEmpty { FactoryNoticeBanner(text: editError, isFailure: true) }
      HStack {
        Button("Cancel") { outbound = nil }.keyboardShortcut(.cancelAction).disabled(busy)
        Spacer()
        Button("Publish") { Task { await publish(draft) } }.buttonStyle(.borderedProminent).disabled(busy)
      }
    }.padding(24).frame(minWidth: 510, idealWidth: 620)
  }

  private func publish(_ draft: Outbound) async {
    let ticket = library.navigation.ticket()
    busy = true; editError = ""
    defer { busy = false; credential = "" }
    do {
      _ = try await library.rpc(app.engine, draft.isCheck ? "milestones.check.publish" : "milestones.issue.publish", [
        "id": draft.milestone, "run": draft.run, "digest": string(draft.preview, "digest"),
        "confirmed": true, "credential": credential
      ])
      guard library.navigation.isCurrent(ticket) else { return }
      published = draft.isCheck ? "Protected verification published to GitHub." : "Issue status published."
      outbound = nil
    } catch { if library.navigation.isCurrent(ticket) { editError = error.localizedDescription } }
  }

  private func save(_ draft: Draft) async {
    guard !busy else { return }
    let ticket = library.navigation.ticket()
    busy = true; editError = ""; copied = ""
    defer { busy = false }
    do {
      _ = try await library.rpc(app.engine, "milestones.save", [
        "id": draft.id, "digest": draft.digest, "title": title, "owner": owner, "spec": spec,
        "link": link, "runs": runs, "confirmed": true, "shared": shared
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
