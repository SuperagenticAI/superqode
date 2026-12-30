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
  var space = QuorumTarget.freshSpaceName(for: "")
  var isolation = "overlay_fork"
  var autoStart = true
  var connected = false
  var appVersion = ""
  var machines: [QuorumMachine] = []
  var discoveryRevision = 0
  var showsMachineCards: Bool { (1...4).contains(machines.count) }
  mutating func refreshMachines() {
    connected = false
    discoveryRevision += 1
  }
  var selected: QuorumMachine? { machines.first { $0.id == machine } }
  var network: String { selected?.network ?? "unknown" }

  static func freshSpaceName(for projectPath: String) -> String {
    let raw = URL(fileURLWithPath: projectPath).lastPathComponent.lowercased()
    let cleaned = raw.map { ($0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-")) ? $0 : "-" }
    let trimmed = String(cleaned).trimmingCharacters(in: CharacterSet(charactersIn: "-"))
    let base = trimmed.isEmpty ? "quorum" : String(trimmed.prefix(24))
    let suffix = String(UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased().prefix(4))
    return "\(base)-\(suffix)"
  }

  mutating func regenerateSpace(projectPath: String) {
    space = Self.freshSpaceName(for: projectPath)
  }

  var valid: Bool {
    !guest || (connected && selected != nil && ["offline", "nat"].contains(network)
      && space.range(of: "^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$", options: .regularExpression) != nil)
  }
  var key: String {
    guard guest else { return "local" }
    return ["superagentos", machine, space, network, isolation, String(autoStart), String(connected), String(discoveryRevision)]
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
  var threadMode = false
  var guestUnavailableReason: String? = nil
  var harnessSetup = false
  @State private var guidance = ""
  @State private var loading = false
  @State private var startingMachine = false
  @State private var showSetupSheet = false
  @State private var copiedSetup = false
  @State private var installMember = ""
  @State private var installing = false
  @State private var installMessage = ""

  var body: some View {
    VStack(alignment: .leading, spacing: harnessSetup ? 10 : 16) {
      HStack {
        Label("Where to run", systemImage: "desktopcomputer")
          .font(.title3.weight(.semibold))
        Spacer()
        if target.guest {
          nativeButton("executionTarget.refresh", action: { target.refreshMachines() },
                       title: "Refresh machines and installed CLIs") {
            Label("Refresh", systemImage: "arrow.clockwise")
          }
          .disabled(loading || startingMachine)
        }
      }

      HStack(spacing: 12) {
        destinationCard(
          id: "executionTarget.mac",
          selected: !target.guest,
          icon: "laptopcomputer",
          title: "This Mac",
          subtitle: harnessSetup ? "Run the harness here with a local or hosted model."
            : threadMode ? "Use your current Mac agent or model" : "Run local subscription CLIs directly on macOS",
          statusText: nil,
          statusDot: nil
        ) {
          target.guest = false
          target.connected = false
        }

        destinationCard(
          id: "executionTarget.superagentos",
          selected: target.guest,
          icon: "lock.shield",
          title: "SuperagentOS",
          subtitle: guestUnavailableReason ?? (threadMode ? "Run one CLI in a Linux VM for this thread" : "Isolated Linux VM over VSOCK with OverlayFS forks"),
          statusText: target.guest && !threadMode
            ? (target.connected
              ? (target.appVersion.isEmpty ? "Connected" : "v\(target.appVersion) connected")
              : (loading ? "Connecting..." : "Open SuperagentOS.app"))
            : nil,
          statusDot: target.connected ? Color.green : Color.orange
        ) {
          if guestUnavailableReason == nil { target.guest = true }
        }
        .disabled(guestUnavailableReason != nil)
      }
      .accessibilityIdentifier("quorum.executionTarget")

      HStack(spacing: 8) {
        Image(systemName: "shippingbox").foregroundStyle(Brand.gradient)
        Text("External sandboxes").fontWeight(.semibold)
        Text("Coming soon · Connect your own sandbox to SuperQode.")
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
      .font(.callout)
      .accessibilityElement(children: .combine)
      .accessibilityIdentifier("quorum.externalSandboxPreview")

      if target.guest {
        Divider()
        VStack(alignment: .leading, spacing: 14) {
          if loading {
            ProgressView("Looking for SuperagentOS machines…").controlSize(.small)
          } else if !target.connected || target.machines.isEmpty {
            firstMachineGuide
          } else {
            HStack(spacing: 10) {
              Text("Machine").font(.system(size: 14, weight: .semibold))
              Picker("Machine", selection: $target.machine) {
                Text("Select a SuperagentOS machine").tag("")
                ForEach(target.machines) { row in
                  Text(target.showsMachineCards ? row.name :
                    "\(row.name) · \(row.power.capitalized) · \(QuorumMachine.badge(row.network))").tag(row.id)
                }
              }
              .labelsHidden()
              .controlSize(.large)
              .disabled(startingMachine)
              .accessibilityIdentifier("executionTarget.machines")
              Spacer(minLength: 0)

              Button {
                SuperagentOSAppLauncher.openOrDownload()
              } label: {
                Label("Open App", systemImage: "arrow.up.forward.app")
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
              .help("Open SuperagentOS.app to view VM console or create machines")
            }

            if target.showsMachineCards {
              LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8),
                                       count: min(2, target.machines.count)), spacing: 8) {
                ForEach(target.machines) { machine in
                  machineCard(machine).disabled(startingMachine)
                }
              }
            }

            if let machine = target.selected {
              HStack(spacing: 10) {
                if !target.showsMachineCards {
                  machineStatus(machine)
                } else if threadMode {
                  Text(machine.network == "nat" ? "Guest CLIs can reach online providers." :
                    machine.network == "offline" ? "Offline VM. Cloud CLIs need a network connection." : "Check the network in SuperagentOS.")
                    .font(.callout).foregroundStyle(.secondary)
                }
                Spacer()
                if machine.power != "running" {
                  Button {
                    Task { await startSelectedMachine(machine.id) }
                  } label: {
                    HStack(spacing: 6) {
                      if startingMachine { ProgressView().controlSize(.mini) }
                      Text(startingMachine ? "Booting VM..." : "Start Machine Now")
                        .font(.system(size: 13, weight: .bold))
                    }
                    .foregroundStyle(.white)
                    .padding(.horizontal, 12).padding(.vertical, 6)
                    .background(Brand.gradient, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                  }
                  .buttonStyle(.plain)
                  .disabled(startingMachine)
                } else {
                  Toggle("Auto-start if stopped", isOn: $target.autoStart)
                    .toggleStyle(.switch)
                    .font(.system(size: 13))
                }
              }

              if machine.power != "running" {
                Text(threadMode ? "Start this machine to see its installed CLIs." : "Start the machine before running the workflow.")
                  .font(.system(size: 12.5))
                  .foregroundStyle(.secondary)
              }
            }

            if target.network == "nat" && target.connected && !threadMode {
              Text("Online NAT enabled: guest CLIs can reach their cloud providers. Your Mac checkout remains isolated.")
                .font(.callout).foregroundStyle(.secondary)
            }

            if !guidance.isEmpty {
              Label(guidance, systemImage: "info.circle")
                .font(.callout).foregroundStyle(.orange).textSelection(.enabled)
            }

            if target.connected {
              if !threadMode {
                HStack(spacing: 10) {
                  Text("Agent Space").font(.system(size: 14, weight: .semibold))
                  HStack(spacing: 4) {
                    Text("/work/").font(.system(size: 14, design: .monospaced)).foregroundStyle(.secondary)
                    TextField("space-name", text: $target.space)
                      .textFieldStyle(.roundedBorder)
                      .controlSize(.large)
                      .font(.system(size: 14, design: .monospaced))
                      .accessibilityLabel("Agent Space")
                  }
                  Button {
                    target.regenerateSpace(projectPath: string(app.project, "path"))
                  } label: {
                    Label("Fresh name", systemImage: "arrow.triangle.2.circlepath")
                  }
                  .buttonStyle(.bordered)
                  .controlSize(.regular)
                  .help("Generate a new unique Agent Space name so this run starts clean.")
                }

                if !target.valid {
                  Label("Select a machine and enter a simple space name (letters, numbers, hyphens).", systemImage: "exclamationmark.triangle")
                    .font(.callout).foregroundStyle(.orange)
                }

                HStack(spacing: 10) {
                  Text("Verify in").font(.system(size: 14, weight: .semibold))
                  isolationOption("Overlay fork (fast)", value: "overlay_fork")
                  isolationOption("Disposable VM", value: "ephemeral_vm")
                }

              }
              if !members.isEmpty {
                readiness
              }
            }
          }
        }
      }
    }
    .padding(harnessSetup ? 0 : 18)
    .background {
      if !harnessSetup { Color.clear.outlinedSurface(radius: 14) }
    }
    .sheet(isPresented: $showSetupSheet) {
      if let machine = target.selected {
        SuperagentOSSetupSheet(machine: machine) {
          target.refreshMachines()
        }
      }
    }
    .task(id: [String(target.guest), String(target.discoveryRevision)]) {
      guard target.guest else { return }
      await discover()
    }
  }

  private func machineStatus(_ machine: QuorumMachine) -> some View {
    HStack(spacing: 6) {
      Circle().fill(machine.power == "running" ? Color.green : Color.orange).frame(width: 7, height: 7)
      Text(machine.power.capitalized + " · " + QuorumMachine.badge(machine.network))
        .font(.callout).foregroundStyle(.secondary)
    }
  }

  private func machineCard(_ machine: QuorumMachine) -> some View {
    let selected = target.machine == machine.id
    let name = target.machines.filter { $0.name == machine.name }.count > 1
      ? machine.name + " · " + String(machine.id.prefix(8)) : machine.name
    return nativeButton("executionTarget.machine." + machine.id, action: { target.machine = machine.id },
                        padded: false, title: [name, machine.power, QuorumMachine.badge(machine.network),
                          selected ? "selected" : ""].joined(separator: " ")) {
      HStack(spacing: 10) {
        Image(systemName: "desktopcomputer").font(.title2)
          .foregroundStyle(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary))
        VStack(alignment: .leading, spacing: 4) {
          Text(name).font(.headline).lineLimit(1).truncationMode(.middle)
          machineStatus(machine)
        }
        Spacer(minLength: 0)
        Image(systemName: selected ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.5)))
      }
      .padding(12).frame(maxWidth: .infinity, alignment: .leading)
      .background(.primary.opacity(selected ? 0.09 : 0.04), in: RoundedRectangle(cornerRadius: 10))
    }
  }

  private var firstMachineGuide: some View {
    let installed = SuperagentOSAppLauncher.isInstalled
    let launch = installed ? "Open SuperagentOS" : "Get SuperagentOS"
    return VStack(alignment: .leading, spacing: 12) {
      Label(target.connected ? "Create your first machine" : "Connect SuperagentOS",
            systemImage: "plus.circle.fill").font(.title3.weight(.semibold))
      if !target.connected {
        Text("Open SuperagentOS on this Mac and enable Local control. If you already have a machine, click Refresh.")
          .fixedSize(horizontal: false, vertical: true)
      }
      guideStep("1", "Click + New Machine in SuperagentOS. Choose Online (NAT) for installation and sign-in, then start the machine.")
      guideStep("2", "Open the machine’s Console and run this command. Select the coding CLIs you want to install.")
      HStack {
        Text("saos setup").font(.body.monospaced()).textSelection(.enabled)
        Spacer()
        nativeButton("executionTarget.copySetup", action: {
          NSPasteboard.general.clearContents()
          copiedSetup = NSPasteboard.general.setString("saos setup", forType: .string)
        }, padded: false, title: "Copy saos setup") {
          Label(copiedSetup ? "Copied" : "Copy", systemImage: copiedSetup ? "checkmark" : "doc.on.doc")
        }
      }.padding(10).background(.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
        .padding(.leading, 28)
      guideStep("3", "Click Refresh here, then choose your machine. Open Install & sign in for each CLI’s sign-in command.")
      HStack(spacing: 12) {
        nativeButton("executionTarget.launch", action: SuperagentOSAppLauncher.openOrDownload,
                     title: launch, highlighted: true) {
          Label(launch, systemImage: installed ? "arrow.up.forward.app" : "arrow.down.circle")
        }
        nativeButton("executionTarget.retry", action: { target.refreshMachines() }, title: "Refresh machines") {
          Label("Refresh", systemImage: "arrow.clockwise")
        }
      }
    }.padding(16).frame(maxWidth: .infinity, alignment: .leading)
      .background(.primary.opacity(0.035), in: RoundedRectangle(cornerRadius: 12))
  }

  private func guideStep(_ step: String, _ text: String) -> some View {
    HStack(alignment: .top, spacing: 8) {
      Text(step).font(.callout.weight(.semibold)).frame(width: 20, height: 20)
        .background(.primary.opacity(0.1), in: Circle())
      Text(text).fixedSize(horizontal: false, vertical: true)
    }
  }

  private func isolationOption(_ title: String, value: String) -> some View {
    let selected = target.isolation == value
    return Button {
      target.isolation = value
    } label: {
      Text(title)
        .font(.system(size: 13.5, weight: selected ? .semibold : .medium))
        .foregroundStyle(selected ? .primary : .secondary)
        .padding(.horizontal, 14).padding(.vertical, 8)
        .frame(maxWidth: .infinity)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
        .overlay(
          RoundedRectangle(cornerRadius: 9, style: .continuous)
            .strokeBorder(
              selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
              lineWidth: selected ? 1.25 : 1
            )
        )
        .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
  }

  private func destinationCard(
    id: String,
    selected: Bool,
    icon: String,
    title: String,
    subtitle: String,
    statusText: String?,
    statusDot: Color?,
    action: @escaping () -> Void
  ) -> some View {
    nativeButton(id, action: action, padded: false,
      title: [title, selected ? "Selected" : "", subtitle, statusText ?? ""].filter { !$0.isEmpty }.joined(separator: ", ")) {
      VStack(alignment: .leading, spacing: 8) {
        HStack(spacing: 10) {
          Image(systemName: icon)
            .font(.system(size: 20, weight: .semibold))
            .foregroundStyle(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary))
          Text(title)
            .font(.system(size: 16, weight: .bold))
            .foregroundStyle(.primary)
          Spacer(minLength: 4)
          Image(systemName: selected ? "checkmark.circle.fill" : "circle")
            .font(.system(size: 18))
            .foregroundStyle(selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.45)))
        }
        Text(subtitle)
          .font(.system(size: 13))
          .foregroundStyle(.secondary)
          .multilineTextAlignment(.leading)
          .fixedSize(horizontal: false, vertical: true)
        if let statusText {
          HStack(spacing: 6) {
            if let statusDot {
              Circle().fill(statusDot).frame(width: 7, height: 7)
            }
            Text(statusText)
              .font(.system(size: 12, weight: .medium))
              .foregroundStyle(.secondary)
          }
          .padding(.horizontal, 9).padding(.vertical, 4)
          .background(Color.qPanel, in: Capsule())
          .overlay(Capsule().strokeBorder(Color.primary.opacity(0.14), lineWidth: 1))
        }
      }
      .padding(harnessSetup ? 12 : 14)
      .frame(maxWidth: .infinity, minHeight: harnessSetup ? 84 : 96, alignment: .topLeading)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 12, style: .continuous)
          .strokeBorder(
            selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
            lineWidth: selected ? 1.3 : 1
          )
      )
      .contentShape(Rectangle())
    }
  }

  private var readiness: some View {
    let anyNeedsSetup = routes.contains { $0["available"] as? Bool == false }
    return VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Selected guest agents").font(.system(size: 13, weight: .semibold)).foregroundStyle(.secondary)
        Spacer()
        if target.selected != nil {
          Button {
            showSetupSheet = true
          } label: {
            Label("Install & sign in…", systemImage: "wrench.and.screwdriver")
              .font(.system(size: 12.5, weight: anyNeedsSetup ? .bold : .medium))
              .foregroundStyle(.primary)
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(Color.qPanel, in: Capsule())
              .overlay(
                Capsule().strokeBorder(
                  anyNeedsSetup ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.16)),
                  lineWidth: anyNeedsSetup ? 1.25 : 1
                )
              )
          }
          .buttonStyle(.plain)
        }
      }
      FlowLayout(spacing: 8) {
        ForEach(members, id: \.self) { id in
          let route = routes.first { string($0, "id") == id }
          let ready = route?["available"] as? Bool
          let restoring = route?["restore_on_start"] as? Bool == true
          let version = route?["pinned_version"] as? String ?? ""
          let dot: Color = ready == nil ? .secondary : (ready == true && !restoring ? .green : .orange)
          HStack(spacing: 7) {
            HarnessIcon(identity: HarnessIdentity(["id": id]), size: 20)
            Text(agentDisplayName(id))
              .font(.system(size: 13, weight: .semibold))
            Circle().fill(dot).frame(width: 7, height: 7)
            Text(restoring ? "Restore on start" : (ready == nil ? "Checking" : (ready == true ? "Ready" : "Setup needed")))
              .font(.system(size: 12, weight: .medium))
              .foregroundStyle(.secondary)
            if !version.isEmpty {
              Text("v" + version).font(.caption).foregroundStyle(.secondary)
            }
          }
          .padding(.vertical, 6).padding(.horizontal, 11)
          .background(Color.qPanel, in: Capsule())
          .overlay(Capsule().strokeBorder(Color.primary.opacity(0.14), lineWidth: 1))
        }
      }
      if routes.contains(where: { $0["restore_on_start"] as? Bool == true }) {
        Label("Antigravity updated itself. Starting Quorum will restore the verified VM version and keep the updated files.", systemImage: "arrow.counterclockwise")
          .font(.callout).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
      }
      if !threadMode && target.network == "nat" {
        ForEach(members, id: \.self) { id in
          if routes.contains(where: { string($0, "id") == id && string($0, "host") == target.machine && $0["missing"] as? Bool == true }) {
            Button("Install \(agentShortName(id)) in this VM…") { installMember = id }
              .disabled(installing)
          }
        }
        if installing { ProgressView("Installing in SuperagentOS…").controlSize(.small) }
        if !installMessage.isEmpty {
          Text(installMessage).font(.callout).foregroundStyle(.secondary)
        }
      }
      if anyNeedsSetup {
        HStack(spacing: 8) {
          Image(systemName: "info.circle")
            .foregroundStyle(.orange)
          Text("One or more CLIs need setup in \(target.selected?.name ?? "the VM"). Open Install & sign in for commands.")
            .font(.system(size: 12.5))
            .foregroundStyle(.secondary)
        }
      }
    }
    .onChange(of: target.machine) { _, _ in installMember = ""; installMessage = "" }
    .confirmationDialog("Install \(agentShortName(installMember)) in \(target.selected?.name ?? "the VM")?",
      isPresented: Binding(get: { !installMember.isEmpty }, set: { if !$0 { installMember = "" } }),
      titleVisibility: .visible, presenting: installMember) { member in
        Button("Install in VM") {
          let machine = target.machine
          let project = app.projectID
          Task { await installMissing(member, machine: machine, project: project) }
        }
        Button("Cancel", role: .cancel) {}
      } message: { _ in
        Text("SuperagentOS will download and verify its pinned Linux package. Sign in inside the VM after installation. Your Mac CLI stays unchanged.")
      }
  }

  private func installMissing(_ member: String, machine: String, project: String) async {
    guard !member.isEmpty, !installing else { return }
    installing = true
    installMessage = ""
    defer { installing = false }
    do {
      _ = try await app.engine.call("quorum.superagentos.install_missing",
        ["project": project, "machine": machine, "member": member, "confirmed": true], timeout: .seconds(270))
      guard machine == target.machine else { return }
      installMessage = "\(agentShortName(member)) installed. Sign in inside the VM before starting."
      target.refreshMachines()
    } catch {
      if machine == target.machine { installMessage = error.localizedDescription }
    }
  }

  private func startSelectedMachine(_ machineID: String) async {
    startingMachine = true
    guidance = ""
    defer { startingMachine = false }
    do {
      _ = try await app.engine.call(
        "quorum.superagentos.start",
        ["machine": machineID],
        timeout: .seconds(130)
      )
      target.refreshMachines()
    } catch {
      guidance = error.localizedDescription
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
      target.machines = rows.compactMap { QuorumMachine($0) }.filter { seen.insert($0.id).inserted }
      target.appVersion = string(result, "app_version")
      if target.selected == nil && (!threadMode || target.machine.isEmpty) {
        // Auto-select the best ready default machine (running first, else first available).
        let preferred = target.machines.first { $0.power == "running" && $0.network == "offline" }
          ?? target.machines.first { $0.power == "running" }
          ?? target.machines.first { $0.network == "offline" }
          ?? target.machines.first
        target.machine = preferred?.id ?? ""
      }
      target.connected = result["connected"] as? Bool == true
      guidance = string(result, "guidance")
      if threadMode && target.connected && !target.machines.isEmpty && target.selected == nil {
        guidance = "That machine is no longer available. Choose another machine."
      } else if target.connected && target.machines.isEmpty {
        guidance = "Create a machine in SuperagentOS.app and click Refresh."
      }
    } catch {
      if !Task.isCancelled { guidance = error.localizedDescription }
    }
  }
}

/// Wrapping horizontal layout for roomy chips without clipping.
struct FlowLayout: Layout {
  var spacing: CGFloat = 8

  // Use the same row breaks for sizing and placement. A short last row must
  // never shrink the container and force earlier rows to wrap a second time.
  private func layout(width: CGFloat, subviews: Subviews) -> (size: CGSize, frames: [CGRect]) {
    var frames = [CGRect]()
    var size = CGSize.zero
    var x: CGFloat = 0
    var y: CGFloat = 0
    for view in subviews {
      var item = view.sizeThatFits(.unspecified)
      if item.width > width {
        item = view.sizeThatFits(ProposedViewSize(width: width, height: nil))
      }
      if x > 0 && x + item.width > width {
        x = 0
        y = size.height + spacing
      }
      let frame = CGRect(origin: CGPoint(x: x, y: y), size: item)
      frames.append(frame)
      size.width = max(size.width, frame.maxX)
      size.height = max(size.height, frame.maxY)
      x = frame.maxX + spacing
    }
    return (size, frames)
  }

  func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
    layout(width: proposal.width ?? .infinity, subviews: subviews).size
  }

  func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
    let frames = layout(width: bounds.width, subviews: subviews).frames
    for (view, frame) in zip(subviews, frames) {
      view.place(at: CGPoint(x: bounds.minX + frame.minX, y: bounds.minY + frame.minY),
                 anchor: .topLeading, proposal: ProposedViewSize(frame.size))
    }
  }
}
