import SwiftUI

/// The first VM turn binds a conversation to a single machine and workspace.
struct ThreadGuest: Equatable {
  static let agents = ["codex", "claude", "antigravity", "grok"]
  /// Explicit mapping only. A Mac adapter or SDK is not installed in a VM.
  static func agent(forCLI id: String) -> String? {
    switch id {
    case "codex", "antigravity": id
    case "grok-cli": "grok"
    case "acp:claude": "claude"
    default: nil
    }
  }
  let machine: String
  let name: String
  let network: String
  let autoStart: Bool
  let agent: String

  init?(target: QuorumTarget, agent: String) {
    guard target.guest, target.valid, let selected = target.selected, Self.agents.contains(agent) else { return nil }
    self.machine = selected.id
    self.name = selected.name
    self.network = selected.network
    self.autoStart = target.autoStart
    self.agent = agent
  }

  init?(request: [String: Any]) {
    guard string(request, "execution_target") == "superagentos",
      let settings = request["superagentos"] as? [String: Any] else { return nil }
    machine = string(settings, "machine")
    network = string(settings, "network_mode")
    name = string(settings, "name", machine)
    autoStart = settings["auto_start"] as? Bool == true
    let harness = string(request, "harness")
    guard harness.hasPrefix("superagentos:") else { return nil }
    agent = String(harness.dropFirst("superagentos:".count))
    guard !machine.isEmpty, Self.agents.contains(agent), ["offline", "nat"].contains(network) else { return nil }
  }

  var settings: [String: Any] {
    ["machine": machine, "name": name, "network_mode": network, "auto_start": autoStart]
  }
}

extension Workspace {
  var threadGuest: ThreadGuest? { threadGuests[composerKey] }

  var threadGuestReceipt: [String: Any] {
    (detail["result"] as? [String: Any])?["superagentos"] as? [String: Any] ?? [:]
  }

  var pendingGuestEdits: Bool {
    let receipt = threadGuestReceipt
    return receipt["persistent"] as? Bool == true && receipt["has_changes"] as? Bool == true
      && receipt["applied"] as? Bool != true
  }

  func markGuestPatchApplied() {
    guard var result = detail["result"] as? [String: Any], !threadGuestReceipt.isEmpty else { return }
    var receipt = threadGuestReceipt
    receipt["applied"] = true
    result["superagentos"] = receipt
    detail["result"] = result
  }

  func chooseThreadGuest(_ next: ThreadGuest?) {
    threadGuests[composerKey] = next
    if next != nil { interactionMode = "code" }
  }

  func discoverThreadMachines() async -> [QuorumMachine] {
    guard connected, let response = try? await engine.call(
      "quorum.superagentos.machines", [:], timeout: .seconds(5)
    ) as? [String: Any], response["connected"] as? Bool == true else { return [] }
    return (response["machines"] as? [[String: Any]] ?? []).compactMap(QuorumMachine.init)
  }
}

/// Keep the VM choice local to the sheet until the user confirms a specific CLI.
/// Every inventory belongs to one machine, network and refresh.
struct ThreadDestination {
  struct Check: Equatable {
    let machine: String
    let network: String
    let revision: Int
  }
  struct Client: Identifiable {
    let id: String
    let ready: Bool
    let installed: Bool
    let status: String

    init(id: String, row: [String: Any]) {
      self.id = id
      ready = row["ready"] as? Bool == true
      installed = ready || row["installed"] as? Bool == true
      switch string(row, "status") {
      case "not_installed": status = "Not installed"
      case "needs_login": status = "Sign in required"
      case "error": status = "Check failed"
      default: status = ready ? "Installed" : "Setup needed"
      }
    }
  }

  var target = QuorumTarget(autoStart: false)
  var agent = ""
  var clients: [Client] = []
  var checked: Check?
  var failure = ""

  var check: Check? {
    guard target.guest, target.connected, let machine = target.selected, machine.power == "running" else { return nil }
    return Check(machine: machine.id, network: machine.network, revision: target.discoveryRevision)
  }

  var guest: ThreadGuest? {
    guard let check, checked == check, failure.isEmpty,
          clients.contains(where: { $0.id == agent && $0.ready }) else { return nil }
    return ThreadGuest(target: target, agent: agent)
  }

  mutating func receive(_ report: [String: Any], for requested: Check) {
    guard requested == check else { return }
    checked = requested
    clients = []
    guard string(report, "machine") == requested.machine, string(report, "network") == requested.network,
          string(report, "power") == "running" else {
      failure = "Machine status changed. Refresh to check the current machine and network."
      return
    }
    let rows = report["agents"] as? [[String: Any]] ?? []
    clients = ThreadGuest.agents.compactMap { id in
      guard let row = rows.first(where: { string($0, "id") == id }) else { return nil }
      return Client(id: id, row: row)
    }.sorted {
      if $0.installed != $1.installed { return $0.installed }
      return agentShortName($0.id) < agentShortName($1.id)
    }
    failure = clients.isEmpty ? "Couldn’t read the CLI list. Refresh to try again." : ""
  }
}

/// Shared by harness setup, direct CLI connections and the prompt destination menu.
struct ThreadDestinationOptions: View {
  @EnvironmentObject private var app: Workspace
  @Binding var destination: ThreadDestination
  var cliID: String? = nil
  var harnessSetup = false
  @State private var setupMachine: QuorumMachine?

  private var unavailable: Bool { cliID.map { ThreadGuest.agent(forCLI: $0) == nil } ?? false }

  var body: some View {
    QuorumExecutionTarget(target: $destination.target, routes: [], members: [], threadMode: true,
      guestUnavailableReason: unavailable ? "This connection is available on this Mac only." : nil,
      harnessSetup: harnessSetup)
      .onChange(of: destination.target.machine) { old, new in
        if !old.isEmpty && old != new {
          destination.agent = cliID.flatMap(ThreadGuest.agent(forCLI:)) ?? ""
        }
      }
      .task(id: destination.check) { await checkClients() }
      .sheet(item: $setupMachine) { machine in
        SuperagentOSSetupSheet(machine: machine) { destination.target.refreshMachines() }
      }

    if !destination.target.guest && app.pendingGuestEdits {
      Label("Unapplied edits will stay on \(string(app.threadGuestReceipt, "machine_name", "the VM")). Use “Review VM changes” to bring them to this Mac before switching.",
            systemImage: "exclamationmark.triangle.fill")
        .font(.callout).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
        .accessibilityIdentifier("executionTarget.unapplied")
    }

    if destination.target.guest, destination.target.connected, let machine = destination.target.selected,
       machine.power == "running" {
      VStack(alignment: .leading, spacing: 10) {
        HStack {
          Text("CLIs on VM · " + machine.name).font(.headline).lineLimit(1).truncationMode(.middle)
          Spacer()
          nativeButton("executionTarget.setup", action: { setupMachine = machine }, title: "Install and sign in to guest CLIs") {
            Label("Install & sign in…", systemImage: "wrench.and.screwdriver").font(.callout)
          }
        }
        if destination.checked != destination.check {
          ProgressView("Checking installed CLIs…").controlSize(.small)
        } else if !destination.failure.isEmpty {
          Text(destination.failure).font(.callout).foregroundStyle(.orange)
        } else {
          clientGrid
        }
      }
    }
  }

  @ViewBuilder private var clientGrid: some View {
    let available = destination.clients.filter(\.ready)
    if !available.isEmpty {
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 157), spacing: 8)], spacing: 8) {
        ForEach(available) { client in
          clientCard(client)
        }
      }
    } else {
      Text("No guest CLI is ready. Open Install & sign in to set up a CLI in this machine’s Console.")
        .font(.callout).foregroundStyle(.secondary)
    }
    let others = destination.clients.filter { !$0.ready }
    if !others.isEmpty {
      Text(others.map { agentDisplayName($0.id) + " · " + $0.status }.joined(separator: "    "))
        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }
    if !available.isEmpty {
      Text("The CLI uses its own sign-in and tools. Your harness and search settings stay on this Mac.")
        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      if destination.guest != nil {
        Label("This thread keeps its own VM workspace. Mac changes sync before each turn. Review VM edits before applying them to this Mac.", systemImage: "arrow.triangle.branch")
          .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
    }
  }

  private func clientCard(_ client: ThreadDestination.Client) -> some View {
    let selected = destination.agent == client.id
    let label = agentShortName(client.id)
    return nativeButton("executionTarget.cli." + client.id, action: {
      destination.agent = client.id
    }, padded: false, title: label + " CLI, installed" + (selected ? ", selected" : "")) {
      HStack(spacing: 8) {
        HarnessIcon(identity: HarnessIdentity(["id": client.id]), size: 25)
        VStack(alignment: .leading, spacing: 2) {
          Text(label).font(.headline).lineLimit(1)
          Text(client.status).font(.callout).foregroundStyle(.secondary)
        }
        Spacer(minLength: 0)
        Image(systemName: selected ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.5)))
      }.padding(10).frame(maxWidth: .infinity)
        .background(.primary.opacity(selected ? 0.1 : 0.045), in: RoundedRectangle(cornerRadius: 10))
    }
  }

  private func checkClients() async {
    destination.checked = nil
    destination.clients = []
    destination.failure = ""
    guard let requested = destination.check else { return }
    do {
      let report = try await app.engine.call("quorum.superagentos.agent_check",
        ["machine": requested.machine, "members": ThreadGuest.agents], timeout: .seconds(65)) as? [String: Any] ?? [:]
      guard !Task.isCancelled else { return }
      destination.receive(report, for: requested)
    } catch {
      guard !Task.isCancelled, requested == destination.check else { return }
      destination.checked = requested
      destination.failure = "Couldn’t check installed CLIs. Refresh to try again. " + error.localizedDescription
    }
  }
}

struct ThreadGuestConfirmation: View {
  @EnvironmentObject private var app: Workspace
  @Binding var destination: ThreadDestination
  var backToHarness: String?
  let onSelect: (ThreadGuest) -> Void

  var body: some View {
    let title = destination.guest.map { "Use " + agentShortName($0.agent) + " for this thread" } ?? "Choose a CLI"
    let bound = app.threadGuestReceipt
    let wrongMachine = bound["persistent"] as? Bool == true && destination.guest != nil
      && destination.guest?.machine != bound["machine"] as? String
    VStack(alignment: .leading, spacing: 8) {
      if wrongMachine {
        Text("This thread already has a workspace on " + (bound["machine_name"] as? String ?? "another VM") + ". Start a new thread to switch machines.")
          .font(.callout).foregroundStyle(.orange)
      }
      if destination.guest?.agent == "grok" {
        Label("Grok runs tools without permission prompts inside the VM.", systemImage: "exclamationmark.triangle")
          .font(.callout).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
      }
      HStack {
        if let name = backToHarness {
          nativeButton("executionTarget.back", action: { destination.target.guest = false }, title: "Return to " + name) {
            Label("Back to " + name, systemImage: "chevron.left").lineLimit(1)
          }
        }
        Spacer()
        nativeButton("executionTarget.use", action: {
          guard !wrongMachine, !app.connectionPickerDisabled, !app.projectID.isEmpty, let guest = destination.guest else { return }
          onSelect(guest)
        }, title: title, highlighted: true) { Text(title).lineLimit(1).truncationMode(.middle) }
          .disabled(wrongMachine || destination.guest == nil || app.connectionPickerDisabled || app.projectID.isEmpty)
      }
    }
  }
}

struct ThreadTargetPicker<MacSetup: View>: View {
  @State private var destination = ThreadDestination()
  let cliID: String?
  let macSetup: MacSetup
  let onSelect: (ThreadGuest?) -> Void

  init(selection: ThreadGuest?, openGuest: Bool = false, preferredMachine: String = "",
       cliID: String? = nil, @ViewBuilder macSetup: () -> MacSetup = { EmptyView() },
       onSelect: @escaping (ThreadGuest?) -> Void) {
    var value = ThreadDestination()
    value.target.guest = cliID == nil && (selection != nil || openGuest)
    value.target.machine = preferredMachine.isEmpty ? (selection?.machine ?? "") : preferredMachine
    value.target.autoStart = selection?.autoStart ?? false
    value.agent = cliID.flatMap(ThreadGuest.agent(forCLI:)) ?? (selection?.machine == value.target.machine ? selection?.agent : nil) ?? ""
    _destination = State(initialValue: value)
    self.cliID = cliID
    self.macSetup = macSetup()
    self.onSelect = onSelect
  }

  @ViewBuilder private var confirmation: some View {
    if destination.target.guest {
      ThreadGuestConfirmation(destination: $destination) { onSelect($0) }
    } else {
      nativeButton("executionTarget.use", action: { onSelect(nil) }, title: "Use This Mac",
                   highlighted: true) { Text("Use This Mac") }
        .frame(maxWidth: .infinity, alignment: .trailing)
    }
  }

  var body: some View {
    if let cliID {
      // CLI details are already inside the connection catalog's scroll view.
      VStack(alignment: .leading, spacing: 14) {
        ThreadDestinationOptions(destination: $destination, cliID: cliID)
        if destination.target.guest { confirmation } else { macSetup }
      }
    } else {
      VStack(spacing: 0) {
        ScrollView {
          VStack(alignment: .leading, spacing: 14) {
            ThreadDestinationOptions(destination: $destination)
          }.padding(20)
        }
        Divider()
        confirmation.padding(.horizontal, 20).padding(.vertical, 12)
      }
    }
  }
}

struct DestinationCloseButton: View {
  let action: () -> Void

  var body: some View {
    nativeButton("dialog.close", action: action, title: "Close") {
      Label("Close", systemImage: "xmark")
    }.fixedSize()
  }
}

struct ThreadTargetPill: View {
  @EnvironmentObject var app: Workspace
  @State private var showing = false
  @State private var running: [QuorumMachine] = []
  @Environment(\.controlActiveState) private var active

  private var selection: ThreadGuest? { app.threadGuest }
  private var native: Bool {
    selection == nil && isSuperQodeHarness(app.harness, harnesses: app.harnesses)
  }
  private var hint: String {
    if native {
      let status = running.first.map { "\($0.name) is running. " } ?? ""
      return status + "Keep this harness on your Mac or switch to a guest CLI in SuperagentOS."
    }
    return running.first.map { "\($0.name) is running. Send the next turn to SuperagentOS." }
      ?? "Choose This Mac or configure a SuperagentOS machine"
  }

  private var targetLabel: some View {
    let highlighted = selection != nil || (!native && !running.isEmpty)
    let border = highlighted ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.35))
    return HStack(spacing: 6) {
      Image(systemName: selection == nil ? "laptopcomputer" : "lock.shield.fill")
      Text(selection.map { "SuperagentOS VM · \($0.name)" } ?? "This Mac")
        .lineLimit(1).truncationMode(.middle)
      if selection == nil && (!native || !running.isEmpty) {
        Divider().frame(height: 12)
        if !running.isEmpty { Circle().fill(.green).frame(width: 6, height: 6) }
        Text(native ? "VM running" : "SuperagentOS").foregroundStyle(.secondary).lineLimit(1)
      }
      Image(systemName: "chevron.down").font(.caption2)
    }
      .font(.system(size: 12, weight: .medium))
      .padding(.horizontal, 10).padding(.vertical, 6)
      .background(Color.qPanel, in: Capsule())
      .overlay(Capsule().strokeBorder(border))
  }

  var body: some View {
    Button { showing = true } label: { targetLabel }
      .buttonStyle(.plain).fixedSize(horizontal: false, vertical: true)
      .disabled(!app.connected || app.busy || app.showsWorking || app.projectID.isEmpty)
      .accessibilityIdentifier("composer.executionTarget")
      .help(hint)
      .task(id: app.composerKey + String(app.connected) + String(selection == nil) + String(describing: active)) {
        guard selection == nil else { running = []; return }
        let machines = await app.discoverThreadMachines()
        if !Task.isCancelled { running = machines.filter { $0.power == "running" } }
      }
      .sheet(isPresented: $showing) {
        VStack(spacing: 0) {
          HStack {
            Text("Thread destination").font(.title2.bold())
            Spacer()
            DestinationCloseButton { showing = false }
          }.padding(.horizontal, 20).padding(.vertical, 14)
          Divider()
          ThreadTargetPicker(selection: selection) {
            app.chooseThreadGuest($0)
            showing = false
          }
        }.frame(width: 690, height: min(710, (NSScreen.main?.visibleFrame.height ?? 860) - 100))
      }
  }
}

struct ThreadGuestReceipt: View {
  @EnvironmentObject var app: Workspace
  @State private var review = false
  @State private var patch = ""
  @State private var digest = ""
  @State private var busy = false
  @State private var problem = ""
  private var receipt: [String: Any] { app.threadGuestReceipt }
  private var applied: Bool { receipt["applied"] as? Bool == true }
  private var activity: String {
    guard app.showsWorking, app.threadGuest != nil else { return "" }
    for event in app.events.reversed() {
      if let data = event["data"] as? [String: Any], string(data, "event") == "superagentos.status",
        let payload = data["payload"] as? [String: Any] { return string(payload, "detail") }
    }
    return ""
  }
  var body: some View {
    if app.showsWorking && !activity.isEmpty {
      Label(activity, systemImage: "lock.shield").font(.callout).foregroundStyle(.secondary)
    } else if receipt["persistent"] as? Bool == true || receipt["has_changes"] as? Bool == true {
      HStack {
        let path = "/work/" + string(receipt, "space")
        Image(systemName: "folder").foregroundStyle(Brand.gradient)
        Text(path).font(.caption.monospaced()).lineLimit(1).truncationMode(.middle).textSelection(.enabled)
        Button {
          NSPasteboard.general.clearContents()
          NSPasteboard.general.setString(path, forType: .string)
        } label: { Image(systemName: "doc.on.doc") }
          .buttonStyle(.borderless).help("Copy VM workspace path").accessibilityLabel("Copy VM workspace path")
        if receipt["resumed"] as? Bool == true {
          Text("Codex resumed").font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        if receipt["has_changes"] as? Bool == true {
          Button(applied ? "Applied · View diff" : "Review VM changes…") { review = true }
        }
        Button { SuperagentOSAppLauncher.openOrDownload() } label: { Image(systemName: "arrow.up.forward.app") }
          .help("Open SuperagentOS").accessibilityLabel("Open SuperagentOS")
      }.font(.callout).padding(10).background(Color.qAccent.opacity(0.09), in: RoundedRectangle(cornerRadius: 9))
        .sheet(isPresented: $review) {
          VStack(alignment: .leading, spacing: 14) {
            Text("Review SuperagentOS changes").font(.title2.bold())
            Text(applied ? "Applied to this checkout." : "Inspect the full patch before writing to this Mac. No commit will be created.")
            if busy { ProgressView() }
            if !problem.isEmpty { Text(problem).foregroundStyle(.orange).textSelection(.enabled) }
            ScrollView([.horizontal, .vertical]) {
              Text(verbatim: patch).font(.system(.body, design: .monospaced)).textSelection(.enabled).padding()
            }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading).outlinedSurface(radius: 10)
            HStack {
              Button("Close") { review = false }.keyboardShortcut(.cancelAction).disabled(busy)
              Spacer()
              if !applied {
                Button("Apply to This Mac") { Task { await request(apply: true) } }
                  .buttonStyle(BrandButtonStyle()).disabled(busy || digest.isEmpty || patch.isEmpty || !problem.isEmpty)
              }
            }
          }.padding(24).frame(width: min(760, (NSScreen.main?.visibleFrame.width ?? 860) - 90),
                               height: min(575, (NSScreen.main?.visibleFrame.height ?? 700) - 90))
            .task { await request(apply: false) }
        }
    }
  }

  private func request(apply: Bool) async {
    let job = app.selectedJob
    busy = true
    problem = ""
    if !apply { patch = ""; digest = "" }
    defer { busy = false }
    do {
      let response = try await app.engine.call(apply ? "threads.superagentos.apply" : "threads.superagentos.preview",
        ["project": app.projectID, "job_id": job, "patch_sha256": digest]) as? [String: Any] ?? [:]
      guard job == app.selectedJob else { return }
      if !apply { patch = string(response, "diff"); digest = string(response, "patch_sha256") }
      if response["applied"] as? Bool == true && !applied { app.markGuestPatchApplied() }
      problem = string(response, "apply_warning")
    } catch { problem = error.localizedDescription }
  }
}
