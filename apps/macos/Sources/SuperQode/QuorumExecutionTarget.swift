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
  @State private var startingMachine = false
  @State private var showSetupSheet = false

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Label("Where to run", systemImage: "desktopcomputer")
          .font(.title3.weight(.semibold))
        Spacer()
        if target.guest {
          Button {
            revision += 1
          } label: {
            Label("Refresh", systemImage: "arrow.clockwise")
          }
          .buttonStyle(.bordered)
          .controlSize(.regular)
          .disabled(loading)
        }
      }

      HStack(spacing: 12) {
        destinationCard(
          selected: !target.guest,
          icon: "laptopcomputer",
          title: "This Mac",
          subtitle: "Run local subscription CLIs directly on macOS",
          statusText: nil,
          statusDot: nil
        ) {
          target.guest = false
        }

        destinationCard(
          selected: target.guest,
          icon: "lock.shield",
          title: "SuperagentOS",
          subtitle: "Isolated Linux VM over VSOCK with OverlayFS forks",
          statusText: target.guest
            ? (target.connected
              ? (target.appVersion.isEmpty ? "Connected" : "v\(target.appVersion) connected")
              : (loading ? "Connecting..." : "Open SuperagentOS.app"))
            : nil,
          statusDot: target.connected ? Color.green : Color.orange
        ) {
          target.guest = true
        }
      }
      .accessibilityIdentifier("quorum.executionTarget")

      if target.guest {
        Divider()
        VStack(alignment: .leading, spacing: 14) {
          if !target.connected && !loading {
            disconnectedGuideCard
          } else if target.connected && target.machines.isEmpty {
            emptyMachinesGuideCard
          } else {
            HStack(spacing: 10) {
              Text("Machine").font(.system(size: 14, weight: .semibold))
              Picker("Machine", selection: $target.machine) {
                Text("Select a SuperagentOS machine").tag("")
                ForEach(target.machines) { row in
                  Text("\(row.name) · \(row.power.capitalized) · \(QuorumMachine.badge(row.network))").tag(row.id)
                }
              }
              .labelsHidden()
              .controlSize(.large)
              .disabled(loading || target.machines.isEmpty)

              if loading { ProgressView().controlSize(.small) }

              Button {
                SuperagentOSAppLauncher.openOrDownload()
              } label: {
                Label("Open App", systemImage: "arrow.up.forward.app")
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
              .help("Open SuperagentOS.app to view VM console or create machines")
            }

            if let machine = target.selected {
              HStack(spacing: 10) {
                Circle()
                  .fill(machine.power == "running" ? Color.green : Color.orange)
                  .frame(width: 8, height: 8)
                  .accessibilityHidden(true)
                Text(machine.power.capitalized)
                  .font(.system(size: 14, weight: .semibold))
                Text(QuorumMachine.badge(machine.network))
                  .font(.system(size: 12.5, weight: .semibold))
                  .padding(.horizontal, 10).padding(.vertical, 4)
                  .background(Color.qPanel, in: Capsule())
                  .overlay(Capsule().strokeBorder(Color.primary.opacity(0.18), lineWidth: 1))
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
                Text("This VM is stopped. Click Start Machine Now above (boots in ~4s over VSOCK) or keep Auto-start on.")
                  .font(.system(size: 12.5))
                  .foregroundStyle(.secondary)
              }
            }

            if target.network == "nat" && target.connected {
              Text("Online NAT enabled: guest CLIs can reach their cloud providers. Your Mac checkout remains isolated.")
                .font(.callout).foregroundStyle(.secondary)
            }

            if !guidance.isEmpty {
              Label(guidance, systemImage: "info.circle")
                .font(.callout).foregroundStyle(.orange).textSelection(.enabled)
            }

            if target.connected {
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

              if !members.isEmpty {
                readiness
              }
            }
          }
        }
      }
    }
    .padding(18)
    .outlinedSurface(radius: 14)
    .sheet(isPresented: $showSetupSheet) {
      if let machine = target.selected {
        SuperagentOSSetupSheet(machine: machine) {
          revision += 1
        }
      }
    }
    .task(id: [String(target.guest), String(revision)]) {
      guard target.guest else { return }
      await discover()
    }
  }

  private var disconnectedGuideCard: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack(spacing: 10) {
        Image(systemName: "bolt.horizontal.circle.fill")
          .font(.system(size: 20))
          .foregroundStyle(Brand.gradient)
        VStack(alignment: .leading, spacing: 2) {
          Text("Connect SuperagentOS for Mac")
            .font(.system(size: 15.5, weight: .bold))
          Text("Run coding agents inside an isolated Linux VM without exposing your Mac files or keys.")
            .font(.system(size: 13))
            .foregroundStyle(.secondary)
        }
      }

      VStack(alignment: .leading, spacing: 6) {
        Text("1. Open SuperagentOS.app (v0.2.0 or later) on this Mac.")
        Text("2. Keep Local control enabled so SuperQode can bridge commands over private VSOCK.")
        Text("3. Create or start a Linux agent machine, then click Check Connection below.")
      }
      .font(.system(size: 13))
      .foregroundStyle(.secondary)

      HStack(spacing: 10) {
        Button {
          SuperagentOSAppLauncher.openOrDownload()
        } label: {
          HStack(spacing: 6) {
            Image(systemName: SuperagentOSAppLauncher.isInstalled ? "arrow.up.forward.app" : "arrow.down.circle")
            Text(SuperagentOSAppLauncher.isInstalled ? "Launch SuperagentOS.app" : "Get SuperagentOS for Mac")
          }
          .font(.system(size: 13.5, weight: .bold))
          .foregroundStyle(.white)
          .padding(.horizontal, 14).padding(.vertical, 8)
          .background(Brand.gradient, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
        }
        .buttonStyle(.plain)

        Button {
          revision += 1
        } label: {
          Label("Check Connection", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)
      }
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.25))
  }

  private var emptyMachinesGuideCard: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack(spacing: 10) {
        Image(systemName: "plus.rectangle.on.folder")
          .font(.system(size: 19))
          .foregroundStyle(Brand.gradient)
        VStack(alignment: .leading, spacing: 2) {
          Text("Create your first SuperagentOS machine")
            .font(.system(size: 15.5, weight: .bold))
          Text("SuperagentOS.app is connected, but no Linux agent VMs exist yet.")
            .font(.system(size: 13))
            .foregroundStyle(.secondary)
        }
      }

      VStack(alignment: .leading, spacing: 6) {
        Text("1. Open SuperagentOS.app and click + New Machine (for example, name it Quorum).")
        Text("2. Start with Online (NAT) during first-time CLI sign-in; you can switch to Offline anytime.")
        Text("3. Boot the machine, then click Refresh Machines below to authorize your coding agents.")
      }
      .font(.system(size: 13))
      .foregroundStyle(.secondary)

      HStack(spacing: 10) {
        Button {
          SuperagentOSAppLauncher.openOrDownload()
        } label: {
          Label("Open SuperagentOS.app", systemImage: "arrow.up.forward.app")
            .font(.system(size: 13.5, weight: .semibold))
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.regular)

        Button {
          revision += 1
        } label: {
          Label("Refresh Machines", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)
      }
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.25))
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
    selected: Bool,
    icon: String,
    title: String,
    subtitle: String,
    statusText: String?,
    statusDot: Color?,
    action: @escaping () -> Void
  ) -> some View {
    Button(action: action) {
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
      .padding(14)
      .frame(maxWidth: .infinity, minHeight: 96, alignment: .topLeading)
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
    .buttonStyle(.plain)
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
            Label("Setup & Sign In Agents", systemImage: "wrench.and.screwdriver")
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
          let dot: Color = ready == nil ? .secondary : (ready == true ? .green : .orange)
          HStack(spacing: 7) {
            HarnessIcon(identity: HarnessIdentity(["id": id]), size: 20)
            Text(agentDisplayName(id))
              .font(.system(size: 13, weight: .semibold))
            Circle().fill(dot).frame(width: 7, height: 7)
            Text(ready == nil ? "Checking" : (ready == true ? "Ready" : "Setup needed"))
              .font(.system(size: 12, weight: .medium))
              .foregroundStyle(.secondary)
          }
          .padding(.vertical, 6).padding(.horizontal, 11)
          .background(Color.qPanel, in: Capsule())
          .overlay(Capsule().strokeBorder(Color.primary.opacity(0.14), lineWidth: 1))
        }
      }
      if anyNeedsSetup {
        HStack(spacing: 8) {
          Image(systemName: "info.circle")
            .foregroundStyle(.orange)
          Text("One or more guest CLIs need install or sign-in inside \(target.selected?.name ?? "the VM"). Click Setup & Sign In Agents for exact step-by-step commands.")
            .font(.system(size: 12.5))
            .foregroundStyle(.secondary)
        }
      }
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
      await discover()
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
      if target.selected == nil {
        // Auto-select the best ready default machine (running first, else first available).
        let preferred = target.machines.first { $0.power == "running" && $0.network == "offline" }
          ?? target.machines.first { $0.power == "running" }
          ?? target.machines.first { $0.network == "offline" }
          ?? target.machines.first
        target.machine = preferred?.id ?? ""
      }
      target.connected = result["connected"] as? Bool == true
      guidance = string(result, "guidance")
      if target.connected && target.machines.isEmpty {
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

  func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
    let maxWidth = proposal.width ?? .infinity
    var x: CGFloat = 0
    var y: CGFloat = 0
    var rowHeight: CGFloat = 0
    for view in subviews {
      let size = view.sizeThatFits(.unspecified)
      if x + size.width > maxWidth && x > 0 {
        x = 0
        y += rowHeight + spacing
        rowHeight = 0
      }
      rowHeight = max(rowHeight, size.height)
      x += size.width + spacing
    }
    return CGSize(width: min(maxWidth, max(x, 0)), height: y + rowHeight)
  }

  func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
    var x = bounds.minX
    var y = bounds.minY
    var rowHeight: CGFloat = 0
    for view in subviews {
      let size = view.sizeThatFits(.unspecified)
      if x + size.width > bounds.maxX && x > bounds.minX {
        x = bounds.minX
        y += rowHeight + spacing
        rowHeight = 0
      }
      view.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(size))
      rowHeight = max(rowHeight, size.height)
      x += size.width + spacing
    }
  }
}
