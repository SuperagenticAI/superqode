import SwiftUI

/// Quorum is under active development and not ready for regular use. Every
/// entry point carries this mark so nobody mistakes it for a stable feature.
struct QuorumExperimentalBadge: View {
  var compact = false
  var body: some View {
    Text("EXPERIMENTAL")
      .font(.system(size: compact ? 8 : 9, weight: .bold, design: .monospaced))
      .tracking(0.8)
      .foregroundStyle(.orange)
      .padding(.horizontal, compact ? 5 : 7).padding(.vertical, compact ? 2 : 3)
      .background(Color.orange.opacity(0.14), in: Capsule())
      .overlay(Capsule().strokeBorder(Color.orange.opacity(0.4), lineWidth: 1))
      .accessibilityLabel("Experimental feature")
  }
}

/// Prominent warning shown inside the Quorum hub and both run sheets.
struct QuorumExperimentalBanner: View {
  var body: some View {
    HStack(alignment: .top, spacing: 10) {
      Image(systemName: "exclamationmark.triangle.fill")
        .foregroundStyle(.orange).font(.system(size: 14))
      VStack(alignment: .leading, spacing: 3) {
        Text("Quorum is experimental").font(.callout.weight(.semibold))
        Text("This feature is still in development and not ready for regular use. Reviews and workflows may pause, stall, or produce incomplete results. For important changes, rely on your own review until Quorum stabilizes.")
          .font(.caption).foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
      }
      Spacer(minLength: 0)
    }
    .padding(12)
    .background(Color.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.orange.opacity(0.3), lineWidth: 1))
    .accessibilityElement(children: .combine)
  }
}
