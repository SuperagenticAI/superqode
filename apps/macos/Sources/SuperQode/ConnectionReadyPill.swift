import SwiftUI

/// At-a-glance sign-in state for the composer's current connection.
/// Reports only what the engine actually verified: a green Ready appears after
/// a successful connection check, never as an assumption. When nothing has
/// been checked yet, one tap runs the same probe the Connect workflow uses.
struct ConnectionReadyPill: View {
  @EnvironmentObject var app: Workspace

  var body: some View {
    if app.connected && !app.connectionDisconnected && !app.projectID.isEmpty {
      pill
        .accessibilityIdentifier("composer.readyPill")
    }
  }

  private var state: String { string(app.routeStatus, "state") }
  private var message: String { string(app.routeStatus, "message") }
  private var ready: Bool? { app.routeStatus["ready"] as? Bool }
  private var authFailure: String { app.selectedProviderHealth.authFailure }

  @ViewBuilder private var pill: some View {
    if app.checkingConnection || state == "checking" {
      HStack(spacing: 4) {
        ProgressView().controlSize(.mini)
        Text("Checking…")
      }
      .font(.system(size: 11))
      .foregroundStyle(.secondary)
      .padding(.horizontal, 7).padding(.vertical, 3)
      .background(Color.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 6))
      .help("Checking the agent's sign-in and model access.")
    } else if ready == false || ["connection-failed", "check-required", "authentication-required"].contains(state) {
      if !authFailure.isEmpty || state == "authentication-required" {
        fixPill(help: authFailure.isEmpty ? message : authFailure)
      } else if app.usesLocalCodingModel || app.harness.hasPrefix("local-harness:") {
        Button("Check Local AI") { app.section = "Models" }.help(message).foregroundStyle(.orange)
      } else {
        Button("Recheck", action: check).help(message).foregroundStyle(.orange).disabled(app.active || app.busy)
      }
    } else if !authFailure.isEmpty && !app.active {
      fixPill(help: authFailure)
    } else if state == "connected" || ready == true {
      HStack(spacing: 4) {
        Circle().fill(Color.green).frame(width: 6, height: 6)
        Text("Ready")
      }
      .font(.system(size: 11, weight: .medium))
      .foregroundStyle(.secondary)
      .padding(.horizontal, 7).padding(.vertical, 3)
      .background(Color.green.opacity(0.10), in: RoundedRectangle(cornerRadius: 6))
      .help(message.isEmpty ? "Connection checked. Sign-in and model access are good." : message)
      .accessibilityLabel("Connection ready")
    } else {
      Button(action: check) {
        HStack(spacing: 4) {
          Image(systemName: "checkmark.circle").font(.caption2)
          Text(app.usesLocalCodingModel ? "Check model" : "Check connection")
        }
        .font(.system(size: 11))
        .foregroundStyle(.secondary)
        .padding(.horizontal, 7).padding(.vertical, 3)
        .background(Color.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 6))
      }
      .buttonStyle(.plain)
      .disabled(app.active || app.busy)
      .help("Verify this agent's sign-in before sending. Uses the same check as Connect.")
    }
  }

  private func fixPill(help: String) -> some View {
    Button { app.openConnections("menu:root") } label: {
      HStack(spacing: 4) {
        Image(systemName: "exclamationmark.circle.fill").font(.caption2)
        Text("Sign in")
      }
      .font(.system(size: 11, weight: .medium))
      .foregroundStyle(.orange)
      .padding(.horizontal, 7).padding(.vertical, 3)
      .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 6))
    }
    .buttonStyle(.plain)
    .help(help)
    .accessibilityLabel("Connection needs sign-in")
  }

  private func check() {
    app.perform {
      if app.isManaged {
        await app.checkManagedConnection()
      } else {
        await app.checkRoute()
      }
    }
  }
}
