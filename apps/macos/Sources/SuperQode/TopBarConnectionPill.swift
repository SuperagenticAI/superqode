import SwiftUI

/// Always-visible top-bar pill naming the harness and model that will handle
/// the next message. Clicking it opens the connection details (or the
/// connection sheet when nothing is connected) so the active route is never
/// a mystery while coding.
struct TopBarConnectionPill: View {
  @EnvironmentObject var app: Workspace

  private var harnessName: String {
    app.composerHarnessIdentity?.name ?? "Not connected"
  }

  private var modelLabel: String {
    if app.connectionDisconnected { return "Choose a connection" }
    if app.provider == "apple-foundation" { return "Apple on-device" }
    return app.model.isEmpty ? "Default model" : app.model
  }

  private var tooltip: String {
    if app.connectionDisconnected {
      return "No harness connected. Click to choose a connection before sending a message."
    }
    return "Next message uses \(app.connectionDisplayName). Click for connection details."
  }

  var body: some View {
    Button {
      if app.connectionDisconnected {
        app.showConnection = true
      } else {
        app.showConnectionInspector = true
      }
    } label: {
      HStack(spacing: 6) {
        if let identity = app.composerHarnessIdentity {
          HarnessIcon(identity: identity, size: 20)
        } else {
          Image(systemName: "bolt.slash.fill")
            .font(.system(size: 10))
            .foregroundStyle(.orange)
            .frame(width: 20, height: 20)
            .background(Color.orange.opacity(0.1), in: RoundedRectangle(cornerRadius: 5.6))
        }
        VStack(alignment: .leading, spacing: 0) {
          Text(harnessName)
            .font(.system(size: 10.5, weight: .semibold))
            .foregroundStyle(app.connectionDisconnected ? Color.orange : Color.primary)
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
        (app.connectionDisconnected ? Color.orange : Color.primary).opacity(0.07),
        in: RoundedRectangle(cornerRadius: 8)
      )
      .overlay(
        RoundedRectangle(cornerRadius: 8)
          .strokeBorder((app.connectionDisconnected ? Color.orange : Color.primary).opacity(0.16), lineWidth: 1)
      )
    }
    .buttonStyle(.plain)
    .help(tooltip)
    .accessibilityLabel(tooltip)
    .accessibilityIdentifier("topbar.connection")
  }
}
