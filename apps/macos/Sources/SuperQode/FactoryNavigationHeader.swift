import SwiftUI

struct FactoryNavigationHeader: View {
  let navigation: FactoryNavigation
  var onNavigate: () -> Void = {}
  var badges: FactorySidebarBadges = FactorySidebarBadges()
  @Environment(\.colorScheme) private var scheme
  @Environment(\.colorSchemeContrast) private var contrast
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @AppStorage("factorySidebarShowAdvanced") private var showAdvanced = false

  private static let primaryItems: [(id: String, title: String, icon: String)] = [
    ("Stack", "Quick Setup", "wand.and.stars"),
    ("Blueprint", "Visual Factory", "square.grid.2x2"),
    ("Runs", "Runs & Trials", "play.circle"),
    ("Inbox", "Inbox", "tray"),
    ("Configuration", "Configuration", "slider.horizontal.3"),
    ("Definition", "Definition & diff", "doc.text"),
    ("Workflow", "Workflow", "point.3.connected.trianglepath.dotted"),
    ("Acceptance", "Acceptance Checks", "checkmark.seal"),
    ("SuperTrace", "SuperTrace", "waveform.path.ecg"),
  ]
  private static let primaryIDs: Set<String> = Set(primaryItems.map(\.id))

  private var advancedExpanded: Bool { showAdvanced }
  private var advancedCount: Int {
    FactoryNavigation.tabs.filter { !Self.primaryIDs.contains($0.id) }.count
  }

  @ViewBuilder
  private func trailingBadge(for destination: String) -> some View {
    if destination == "Inbox", badges.inboxCount > 0 {
      Text("\(badges.inboxCount)")
        .font(.system(size: 13, weight: .bold).monospacedDigit())
        .foregroundStyle(.white)
        .padding(.horizontal, 5.5)
        .padding(.vertical, 1.5)
        .background(Brand.orange, in: Capsule())
    } else if destination == "Runs" {
      if badges.pendingGates > 0 {
        Text("\(badges.pendingGates)")
          .font(.system(size: 13, weight: .bold).monospacedDigit())
          .foregroundStyle(.white)
          .padding(.horizontal, 5.5)
          .padding(.vertical, 1.5)
          .background(Brand.orange, in: Capsule())
      } else if badges.isRunning {
        FactoryStatusDot(status: .running, size: 6)
      } else if badges.readyToShip {
        FactoryStatusDot(status: .succeeded, size: 6)
      }
    } else if destination == "Configuration", badges.hasUnappliedControls {
      Circle().fill(Brand.orange).frame(width: 6, height: 6)
    } else if destination == "Definition", badges.hasUnsavedDraft {
      Circle().fill(Brand.purple.opacity(0.75)).frame(width: 6, height: 6)
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 8) {
        FactoryStudioEmblem(size: 22)
        Text("Factory Studio")
          .font(.headline.weight(.bold))
          .foregroundStyle(
            contrast == .increased
              ? AnyShapeStyle(Color.primary)
              : AnyShapeStyle(Brand.wordmarkGradient(scheme))
          )
      }
      .padding(.horizontal, 8)
      ScrollView {
        VStack(alignment: .leading, spacing: 6) {
          ForEach(Self.primaryItems, id: \.id) { item in
            let selected = navigation.selection == item.id
            nativeButton("factory.tab." + item.id, action: { navigation.select(item.id); onNavigate() }, padded: false,
              title: item.title + (selected ? ", selected" : "")) {
              HStack(spacing: 8) {
                Image(systemName: item.icon)
                  .font(.system(size: 13, weight: .semibold))
                  .foregroundStyle(selected ? Color.primary : Color.secondary)
                  .frame(width: 18)
                Text(item.title)
                  .font(.system(size: 15, weight: selected ? .semibold : .medium))
                Spacer(minLength: 4)
                trailingBadge(for: item.id)
              }
              .frame(maxWidth: .infinity, alignment: .leading)
              .padding(.horizontal, 8).padding(.vertical, 11)
              .background(selected ? Color.qAccent.opacity(0.14) : Color.clear, in: RoundedRectangle(cornerRadius: 7))
            }
            .accessibilityAddTraits(selected ? .isSelected : [])
          }

          Divider().padding(.vertical, 6)

          nativeButton("factory.sidebar.advanced", action: {
            withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.15)) {
              showAdvanced.toggle()
            }
          }, padded: false, title: "All Studio Tools") {
            HStack(spacing: 6) {
              Image(systemName: advancedExpanded ? "chevron.down" : "chevron.right")
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(.secondary)
                .frame(width: 14)
              Text("All Studio Tools")
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(.secondary)
              Spacer()
              Text("\(advancedCount)")
                .font(.system(size: 13, weight: .semibold).monospacedDigit())
                .foregroundStyle(.secondary)
                .padding(.horizontal, 6)
                .padding(.vertical, 1.5)
                .background(Color.primary.opacity(0.07), in: Capsule())
            }
            .padding(.horizontal, 8).padding(.vertical, 6)
            .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 7))
            .contentShape(Rectangle())
          }
          .accessibilityIdentifier("factory.sidebar.advanced")
          .onChange(of: navigation.selection) { _, next in
            if !Self.primaryIDs.contains(next) && !showAdvanced {
              showAdvanced = true
            }
          }

          if advancedExpanded {
            VStack(alignment: .leading, spacing: 10) {
              ForEach(FactoryNavigation.groups) { group in
                let extras = group.destinations.filter { !Self.primaryIDs.contains($0) }
                if !extras.isEmpty {
                  VStack(alignment: .leading, spacing: 2) {
                    Text(group.title.uppercased())
                      .font(.system(size: 13, weight: .semibold))
                      .foregroundStyle(.tertiary)
                      .padding(.horizontal, 10).padding(.top, 2)
                    ForEach(extras, id: \.self) { destination in
                      let item = FactoryNavigation.tabs.first { $0.id == destination }!
                      let selected = navigation.selection == item.id
                      nativeButton("factory.tab." + item.id, action: { navigation.select(item.id); onNavigate() }, padded: false,
                        title: item.title + (selected ? ", selected" : "")) {
                        HStack(spacing: 6) {
                          Text(item.title).font(.system(size: 14, weight: selected ? .semibold : .regular))
                          Spacer(minLength: 4)
                          trailingBadge(for: item.id)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.leading, 14).padding(.trailing, 8).padding(.vertical, 5)
                        .background(selected ? Color.primary.opacity(0.10) : Color.clear, in: RoundedRectangle(cornerRadius: 6))
                      }
                      .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                  }
                }
              }
            }
            .padding(.top, 2)
          }
        }
        .padding(.trailing, 4)
      }
      Text("Visual setup. Runs on your Mac.").font(.callout).foregroundStyle(.secondary).padding(.horizontal, 8)
    }.accessibilityLabel("Factory navigation")
  }
}
