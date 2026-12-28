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

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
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
          subtitle: "Run your local subscription CLIs directly on macOS",
          badge: nil,
          badgeTint: .teal
        ) {
          target.guest = false
        }

        destinationCard(
          selected: target.guest,
          icon: "lock.shield",
          title: "SuperagentOS",
          subtitle: "Isolated Linux VM over VSOCK with OverlayFS forks",
          badge: target.guest
            ? (target.connected
              ? (target.appVersion.isEmpty ? "Connected" : "v\(target.appVersion) Connected")
              : (loading ? "Connecting..." : "Not connected"))
            : nil,
          badgeTint: target.connected ? .green : .orange
        ) {
          target.guest = true
        }
      }
      .accessibilityIdentifier("quorum.executionTarget")

      if target.guest {
        Divider()
        VStack(alignment: .leading, spacing: 12) {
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
          }

          if let machine = target.selected {
            HStack(spacing: 10) {
              Circle()
                .fill(machine.power == "running" ? Color.green : Color.secondary)
                .frame(width: 9, height: 9)
                .accessibilityHidden(true)
              Text(machine.power.capitalized)
                .font(.system(size: 14, weight: .medium))
              Text(QuorumMachine.badge(machine.network))
                .font(.system(size: 13, weight: .semibold))
                .padding(.horizontal, 10).padding(.vertical, 5)
                .background((machine.network == "nat" ? Color.orange : Color.teal).opacity(0.14), in: Capsule())
              Spacer()
              Toggle("Auto-start if stopped", isOn: $target.autoStart)
                .toggleStyle(.switch)
                .font(.system(size: 13))
            }
          }

          if target.network == "nat" && target.connected {
            Label("Online NAT machine selected: cloud CLIs inside the VM can reach their providers.", systemImage: "network")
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
                Label("Fresh name", systemImage: "sparkles")
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
              .help("Generate a new unique Agent Space name so this run starts clean.")
            }

            if !target.valid {
              Label("Select a running or auto-startable machine and use a simple space name (letters, numbers, hyphens).", systemImage: "exclamationmark.triangle")
                .font(.callout).foregroundStyle(.orange)
            }

            HStack(spacing: 10) {
              Text("Verify in").font(.system(size: 14, weight: .semibold))
              Picker("Verify in", selection: $target.isolation) {
                Text("Overlay fork (fast)").tag("overlay_fork")
                Text("Fresh disposable VM").tag("ephemeral_vm")
              }
              .labelsHidden()
              .pickerStyle(.segmented)
              .controlSize(.large)
            }

            if !members.isEmpty {
              readiness
            }
          }
        }
      }
    }
    .padding(18)
    .outlinedSurface(radius: 14)
    .task(id: [String(target.guest), String(revision)]) {
      guard target.guest else { return }
      await discover()
    }
  }

  private func destinationCard(
    selected: Bool,
    icon: String,
    title: String,
    subtitle: String,
    badge: String?,
    badgeTint: Color,
    action: @escaping () -> Void
  ) -> some View {
    Button(action: action) {
      VStack(alignment: .leading, spacing: 8) {
        HStack(spacing: 10) {
          Image(systemName: icon)
            .font(.system(size: 20, weight: .semibold))
            .foregroundStyle(selected ? Color.teal : Color.secondary)
          Text(title)
            .font(.system(size: 16, weight: .bold))
            .foregroundStyle(.primary)
          Spacer(minLength: 4)
          Image(systemName: selected ? "checkmark.circle.fill" : "circle")
            .font(.system(size: 18))
            .foregroundStyle(selected ? Color.teal : Color.secondary.opacity(0.45))
        }
        Text(subtitle)
          .font(.system(size: 13))
          .foregroundStyle(.secondary)
          .multilineTextAlignment(.leading)
          .fixedSize(horizontal: false, vertical: true)
        if let badge {
          HStack(spacing: 6) {
            Circle().fill(badgeTint).frame(width: 7, height: 7)
            Text(badge).font(.system(size: 12, weight: .semibold)).foregroundStyle(badgeTint)
          }
          .padding(.horizontal, 9).padding(.vertical, 4)
          .background(badgeTint.opacity(0.12), in: Capsule())
        }
      }
      .padding(14)
      .frame(maxWidth: .infinity, minHeight: 92, alignment: .topLeading)
      .background(selected ? Color.teal.opacity(0.10) : Color.primary.opacity(0.03),
                  in: RoundedRectangle(cornerRadius: 12, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 12, style: .continuous)
          .strokeBorder(selected ? Color.teal.opacity(0.75) : Color.primary.opacity(0.12),
                        lineWidth: selected ? 1.8 : 1)
      )
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
  }

  private var readiness: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Guest agent readiness").font(.system(size: 13, weight: .semibold)).foregroundStyle(.secondary)
      FlowLayout(spacing: 8) {
        ForEach(members, id: \.self) { id in
          let route = routes.first { string($0, "id") == id }
          let ready = route?["available"] as? Bool
          let tint: Color = ready == nil ? .secondary : ready == true ? .teal : .orange
          HStack(spacing: 7) {
            HarnessIcon(identity: HarnessIdentity(["id": id]), size: 20)
            Text(id == "superqode" ? "SuperQode" : id.capitalized)
              .font(.system(size: 13, weight: .semibold))
            Text(ready == nil ? "Checking" : ready == true ? "Ready" : "Needs setup")
              .font(.system(size: 12, weight: .medium))
              .foregroundStyle(tint)
          }
          .padding(.vertical, 6).padding(.horizontal, 11)
          .background(tint.opacity(0.10), in: Capsule())
        }
      }
      ForEach(Array(routes.enumerated()), id: \.offset) { _, route in
        if route["available"] as? Bool == false && string(route, "reason").contains("saos setup") {
          Text(string(route, "reason"))
            .font(.caption.monospaced())
            .foregroundStyle(.orange)
            .textSelection(.enabled)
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
      target.appVersion = string(result, "app_version")
      if target.selected == nil || (target.network == "nat" && previousNetwork != "nat") {
        // Prefer an offline machine for auto-selection; require explicit user pick for NAT machines.
        target.machine = target.machines.first { $0.network == "offline" }?.id ?? ""
      }
      target.connected = result["connected"] as? Bool == true
      guidance = string(result, "guidance")
      if target.connected && target.machines.isEmpty {
        guidance = "Create a machine in SuperagentOS.app and click Refresh."
      } else if target.connected && target.machine.isEmpty && !target.machines.isEmpty {
        guidance = "Select your machine above (NAT machines require explicit selection)."
      }
    } catch {
      if !Task.isCancelled { guidance = error.localizedDescription }
    }
  }
}

/// Simple wrapping horizontal layout for roomy chips without clipping.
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
