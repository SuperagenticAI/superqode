import SwiftUI

/// Always-visible top-bar pill naming the harness and model that will handle
/// the next message. Clicking it opens the connection details (or the
/// connection sheet when nothing is connected) so the active route is never
/// a mystery while coding.
struct TopBarConnectionPill: View {
  @EnvironmentObject var app: Workspace

  private var harnessName: String {
    if let guest = app.threadGuest { return agentDisplayName(guest.agent) + " CLI" }
    return app.composerHarnessIdentity?.name ?? "Not connected"
  }

  private var modelLabel: String {
    if let guest = app.threadGuest { return "VM · " + guest.name }
    if app.connectionDisconnected { return "Choose a connection" }
    if app.provider == "apple-foundation" { return "Apple on-device" }
    return app.model.isEmpty ? "Default model" : app.model
  }

  private var tooltip: String {
    if let guest = app.threadGuest { return "Change the guest CLI or machine on " + guest.name }
    if app.connectionDisconnected {
      return "No harness connected. Click to choose a connection before sending a message."
    }
    return "Next message uses \(app.connectionDisplayName). Click for connection details."
  }

  var body: some View {
    Button {
      if let guest = app.threadGuest {
        app.openConnections("thread-vm:" + guest.machine)
      } else if app.connectionDisconnected {
        app.openConnections()
      } else {
        app.showConnectionInspector = true
      }
    } label: {
      HStack(spacing: 6) {
        if let guest = app.threadGuest {
          HarnessIcon(identity: HarnessIdentity(["id": guest.agent]), size: 20)
        } else if let identity = app.composerHarnessIdentity {
          HarnessIcon(identity: identity, size: 20)
        } else {
          Image(systemName: "point.3.connected.trianglepath.dotted")
            .font(.system(size: 14))
            .foregroundStyle(Brand.gradient)
            .frame(width: 20, height: 20)
        }
        VStack(alignment: .leading, spacing: 0) {
          Text(harnessName)
            .font(.system(size: 10.5, weight: .semibold))
            .foregroundStyle(.primary)
            .lineLimit(1)
          Text(modelLabel)
            .font(.system(size: 9, design: .monospaced))
            .foregroundStyle(.secondary)
            .lineLimit(1)
            .truncationMode(.middle)
        }
        .frame(maxWidth: 170, alignment: .leading)
      }
      .padding(.horizontal, 8).padding(.vertical, 3)
      .background(
        app.connectionDisconnected ? Color.qPanel : Color.primary.opacity(0.07),
        in: RoundedRectangle(cornerRadius: 8)
      )
      .overlay(
        RoundedRectangle(cornerRadius: 8)
          .strokeBorder(.primary.opacity(0.16), lineWidth: 0.75)
      )
    }
    .buttonStyle(.plain)
    .help(tooltip)
    .accessibilityLabel(tooltip)
    .accessibilityIdentifier("topbar.connection")
  }
}
