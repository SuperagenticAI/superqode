import AppKit
import SwiftUI

/// Locates and launches SuperagentOS.app on macOS, or opens the download page if not installed.
@MainActor
enum SuperagentOSAppLauncher {
  static let downloadURL = URL(string: "https://super-agentic.ai/superagentos")!

  static func installedAppURL() -> URL? {
    if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "ai.superagentic.SuperagentOS") {
      return url
    }
    let home = FileManager.default.homeDirectoryForCurrentUser.path
    let candidates = [
      "/Applications/SuperagentOS.app",
      "\(home)/Applications/SuperagentOS.app",
      "\(home)/oss/SuperagentOS-Mac/dist/SuperagentOS.app",
    ]
    for path in candidates where FileManager.default.fileExists(atPath: path) {
      return URL(fileURLWithPath: path)
    }
    return nil
  }

  static var isInstalled: Bool { installedAppURL() != nil }

  static func openOrDownload() {
    if let url = installedAppURL() {
      let config = NSWorkspace.OpenConfiguration()
      config.activates = true
      NSWorkspace.shared.openApplication(at: url, configuration: config)
    } else {
      NSWorkspace.shared.open(downloadURL)
    }
  }
}

/// Interactive in-app setup and sign-in guide for SuperagentOS guest coding agents.
@MainActor
struct SuperagentOSSetupSheet: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss

  let machine: QuorumMachine
  let onUpdated: () -> Void

  @State private var loading = false
  @State private var starting = false
  @State private var power = ""
  @State private var network = ""
  @State private var osVersion = ""
  @State private var agents: [[String: Any]] = []
  @State private var error = ""
  @State private var copiedCommand = ""

  private var currentPower: String { power.isEmpty ? machine.power : power }
  private var currentNetwork: String { network.isEmpty ? machine.network : network }
  private var readyCount: Int { agents.filter { $0["ready"] as? Bool == true }.count }

  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      // Header
      HStack(alignment: .top, spacing: 14) {
        ZStack {
          RoundedRectangle(cornerRadius: 12, style: .continuous)
            .fill(Color.qPanel)
            .frame(width: 44, height: 44)
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.3))
          Image(systemName: "lock.shield.fill")
            .font(.system(size: 20, weight: .semibold))
            .foregroundStyle(Brand.gradient)
        }

        VStack(alignment: .leading, spacing: 4) {
          HStack(spacing: 8) {
            Text("Guest CLI setup")
              .font(.title2.bold())
            Text("VM · " + machine.name)
              .font(.system(size: 13, weight: .semibold, design: .monospaced))
              .lineLimit(1).truncationMode(.middle)
              .padding(.horizontal, 9).padding(.vertical, 3)
              .background(Color.qPanel, in: Capsule())
              .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))
            if !osVersion.isEmpty {
              Text("v\(osVersion)")
                .font(.caption.monospaced())
                .foregroundStyle(.secondary)
            }
          }
          Text("Run these commands in the VM’s Console. Installation checks don’t verify your vendor account.")
            .font(.callout)
            .foregroundStyle(.secondary)
        }

        Spacer(minLength: 10)

        nativeButton("executionTarget.openApp", action: SuperagentOSAppLauncher.openOrDownload,
                     title: "Open SuperagentOS") {
          Label("Open SuperagentOS", systemImage: "arrow.up.forward.app")
        }

        nativeButton("executionTarget.setupDone", action: close, title: "Close") { Label("Close", systemImage: "xmark") }
      }

      // Machine status & network bar
      HStack(spacing: 12) {
        HStack(spacing: 7) {
          Circle()
            .fill(currentPower == "running" ? Color.green : Color.orange)
            .frame(width: 8, height: 8)
          Text(currentPower == "running" ? "Machine Running" : "Machine Stopped")
            .font(.system(size: 14, weight: .semibold))
        }

        Text(QuorumMachine.badge(currentNetwork))
          .font(.system(size: 12.5, weight: .semibold))
          .padding(.horizontal, 10).padding(.vertical, 4)
          .background(Color.qPanel, in: Capsule())
          .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))

        if !agents.isEmpty && currentPower == "running" {
          Text("\(readyCount)/\(agents.count) CLIs available")
            .font(.system(size: 13, weight: .medium))
            .foregroundStyle(readyCount == agents.count ? Color.green : Color.secondary)
        }

        Spacer()

        if currentPower != "running" {
          Button {
            Task { await startMachine() }
          } label: {
            HStack(spacing: 6) {
              if starting { ProgressView().controlSize(.mini) }
              Text(starting ? "Booting VM..." : "Start Machine Now")
                .font(.system(size: 13.5, weight: .bold))
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 14).padding(.vertical, 7)
            .background(Brand.gradient, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
          }
          .buttonStyle(.plain)
          .disabled(starting)
        }

        Button {
          Task { await probe() }
        } label: {
          Label(loading ? "Checking…" : "Check again", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)
        .disabled(loading || starting)
      }
      .padding(14)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
      .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.primary.opacity(0.14), lineWidth: 1))

      if currentNetwork == "offline" {
        HStack(spacing: 10) {
          Image(systemName: "wifi.slash")
            .foregroundStyle(.orange)
          Text("This machine is currently Offline (VSOCK). Cloud CLI sign-in needs Online (NAT) temporarily: switch network to NAT in SuperagentOS.app while signing in, then switch back to Offline anytime.")
            .font(.system(size: 13))
            .foregroundStyle(.secondary)
        }
        .padding(12)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.orange.opacity(0.55), lineWidth: 1))
      }

      if !error.isEmpty {
        HStack(spacing: 8) {
          Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
          Text(error).font(.callout).foregroundStyle(.orange).textSelection(.enabled)
        }
      }

      // First-time provisioning bar (run saos setup once in the guest console)
      HStack(spacing: 12) {
        VStack(alignment: .leading, spacing: 3) {
          Text("Need to install a coding CLI inside this VM?")
            .font(.system(size: 14, weight: .semibold))
          Text("Open the Console tab for \(machine.name) in SuperagentOS.app and run saos setup to choose which clients to install.")
            .font(.system(size: 12.5))
            .foregroundStyle(.secondary)
        }
        Spacer()
        copyCommandPill("saos setup")
      }
      .padding(12)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
      .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))

      // The local readiness check does not confirm vendor authentication.
      ScrollView {
        VStack(spacing: 12) {
          if loading && agents.isEmpty {
            HStack(spacing: 10) {
              ProgressView().controlSize(.small)
              Text("Probing coding agents inside \(machine.name) over VSOCK...")
                .font(.callout).foregroundStyle(.secondary)
            }
            .padding(24)
          } else {
            ForEach(Array(agents.enumerated()), id: \.offset) { _, row in
              agentRow(row)
            }
          }
        }
      }
    }
    .padding(24)
    .frame(width: min(760, (NSScreen.main?.visibleFrame.width ?? 880) - 100),
           height: min(665, (NSScreen.main?.visibleFrame.height ?? 765) - 100))
    .background(Color.qPanel)
    .onExitCommand(perform: close)
    .task {
      await probe()
    }
  }

  private func close() {
    dismiss()
    onUpdated()
  }

  private func agentRow(_ row: [String: Any]) -> some View {
    let id = string(row, "id")
    let family = string(row, "family")
    let ready = row["ready"] as? Bool == true
    let status = string(row, "status", "setup_needed")
    let reason = string(row, "reason")
    let loginCmd = string(row, "login_cmd")

    let badgeTitle: String = {
      switch status {
      case "ready": return "Installed"
      case "not_installed": return "Not installed"
      case "needs_login": return "Sign-in required"
      case "stopped": return "Machine stopped"
      default: return "Setup needed"
      }
    }()

    return VStack(alignment: .leading, spacing: 10) {
      HStack(spacing: 12) {
        HarnessIcon(identity: HarnessIdentity(["id": id]), size: 34)
        VStack(alignment: .leading, spacing: 2) {
          HStack(spacing: 8) {
            Text(agentDisplayName(id))
              .font(.system(size: 16, weight: .bold))
            Text(family)
              .font(.system(size: 12.5))
              .foregroundStyle(.secondary)
          }
          if id == "claude" {
            Text("Check Anthropic terms before automated use.")
              .font(.system(size: 11.5)).foregroundStyle(.secondary)
          } else if id == "antigravity" {
            Text("Check Google terms; use with Antigravity harness only.")
              .font(.system(size: 11.5)).foregroundStyle(.secondary)
          }
        }
        Spacer()
        HStack(spacing: 6) {
          Circle().fill(ready ? Color.green : Color.orange).frame(width: 8, height: 8)
          Text(badgeTitle)
            .font(.system(size: 13, weight: .semibold))
            .foregroundStyle(ready ? Color.green : Color.orange)
        }
        .padding(.horizontal, 11).padding(.vertical, 5)
        .background(Color.qPanel, in: Capsule())
      }

      if currentPower == "running" {
        if !reason.isEmpty {
          Text(reason)
            .font(.system(size: 12.5))
            .foregroundStyle(.secondary)
            .textSelection(.enabled)
        }
        if !loginCmd.isEmpty {
          HStack(spacing: 10) {
            Text(status == "not_installed" ? "After installing" : "Sign in")
              .font(.system(size: 12.5, weight: .semibold))
              .foregroundStyle(.secondary)
            copyCommandPill(loginCmd)
            Spacer()
          }
        }
      }
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11).strokeBorder(Color.primary.opacity(0.14)))
  }

  private func copyCommandPill(_ command: String) -> some View {
    let copied = copiedCommand == command
    return HStack(spacing: 8) {
      Text(command)
        .font(.system(size: 12.5, design: .monospaced))
        .textSelection(.enabled)
      Button {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(command, forType: .string)
        copiedCommand = command
      } label: {
        Label(copied ? "Copied" : "Copy", systemImage: copied ? "checkmark" : "doc.on.doc")
          .font(.system(size: 12, weight: .semibold))
      }
      .buttonStyle(.bordered)
      .controlSize(.small)
    }
    .padding(.horizontal, 10).padding(.vertical, 6)
    .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
  }

  private func startMachine() async {
    starting = true
    error = ""
    defer { starting = false }
    do {
      _ = try await app.engine.call(
        "quorum.superagentos.start",
        ["machine": machine.id],
        timeout: .seconds(130)
      )
      await probe()
      onUpdated()
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func probe() async {
    loading = true
    error = ""
    defer { loading = false }
    do {
      let res = try await app.engine.call(
        "quorum.superagentos.agent_check",
        ["machine": machine.id, "members": ThreadGuest.agents],
        timeout: .seconds(65)
      ) as? [String: Any] ?? [:]
      power = string(res, "power", machine.power)
      network = string(res, "network", machine.network)
      osVersion = string(res, "os_version")
      agents = res["agents"] as? [[String: Any]] ?? []
    } catch {
      self.error = error.localizedDescription
    }
  }
}
