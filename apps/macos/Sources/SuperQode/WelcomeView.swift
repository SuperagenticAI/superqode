import SwiftUI

/// A real launch destination, independent of whether a previous project exists.
/// Opening a project is explicit; returning home never discards its drafts.
struct WelcomeView: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.openSettings) private var openSettings
  @State private var showBetaGuide = false
  @State private var showFactoryTour = false
  var body: some View {
    GeometryReader { geometry in
      ScrollView {
        VStack(spacing: 20) {
          VStack(spacing: 8) {
            BrandMark().frame(width: 48, height: 48).padding(12)
              .outlinedSurface(radius: 18)
              .overlay(RoundedRectangle(cornerRadius: 18).strokeBorder(.primary.opacity(0.06)))
            Text("Welcome to SuperQode").font(.system(size: 28, weight: .semibold))
              .multilineTextAlignment(.center).accessibilityAddTraits(.isHeader)
            HStack(spacing: 8) {
              Text("The harness layer for coding agents")
                .foregroundStyle(.secondary)
              Text("·").foregroundStyle(.tertiary)
              Button("Public Beta \(BetaRelease.version)") {
                showBetaGuide = true
              }.buttonStyle(.link)
            }.font(.callout)
          }
          LazyVGrid(columns: [GridItem(.adaptive(minimum: 330), spacing: 16)], spacing: 12) {
            shortcut(.agents, "Return to a repository and its sessions.")
            shortcut(.quorum, "Review changes with your signed-in coding CLIs.")
          }.frame(maxWidth: 860)
          remoteTailscaleBanner.frame(maxWidth: 860)
          Group {
            if geometry.size.width >= 820 {
              HStack(alignment: .top, spacing: 20) {
                startCard.frame(maxWidth: .infinity)
                recentCard.frame(maxWidth: .infinity)
              }
            } else {
              VStack(spacing: 16) {
                startCard
                recentCard
              }
            }
          }.frame(maxWidth: 860)
          HStack(spacing: 24) {
            Button {
              app.showLearningGuide = true
            } label: {
              Label("Getting started", systemImage: "book.closed")
            }
            Button {
              showFactoryTour = true
            } label: {
              Label("Software Factory tour", systemImage: "building.2")
            }
            .accessibilityIdentifier("welcome.factoryTour")
            if !app.project.isEmpty {
              Button("Return to " + string(app.project, "name", "Agent Space")) {
                app.runWorkspaceCommand(.section("Workspace"))
              }
            }
          }.font(.callout)
          HStack(spacing: 7) {
            Circle().fill(app.connected ? Color.green : Color.orange).frame(width: 6, height: 6)
            Text(app.connected ? "Local engine ready" : "Starting local engine…")
            Text("·")
            Text("No SuperQode account needed")
          }.font(.caption).foregroundStyle(.secondary)
        }.padding(.horizontal, 44).padding(.vertical, 28)
          .frame(maxWidth: .infinity)
          .frame(minHeight: geometry.size.height, alignment: .center)
      }.defaultScrollAnchor(.top)
    }.background { BrandBackdrop() }
      .centeredDialog(isPresented: $showBetaGuide, title: "Public Beta") {
        BetaGuideView()
      }
      .sheet(isPresented: $showFactoryTour) {
        FactoryTourSheet(
          onJumpToPage: app.project.isEmpty ? nil : { destination in
            app.factoryStudio.navigation.select(destination)
            app.section = "Factory Studio"
            app.showWelcome = false
          },
          onStartStarter: app.project.isEmpty ? nil : { _ in
            app.factoryStudio.navigation.select("Stack")
            app.section = "Factory Studio"
            app.showWelcome = false
          }
        )
      }
  }
  private func shortcut(_ feature: CodingFeature, _ detail: String) -> some View {
    let section = feature.rawValue
    return Button {
      app.section = section
      app.showWelcome = false
    } label: {
      HStack(spacing: 12) {
        feature.badge(40)
        VStack(alignment: .leading, spacing: 4) {
          Text(section).font(.headline)
          Text(detail).font(.callout).foregroundStyle(.secondary)
        }
        Spacer()
        Image(systemName: "chevron.right").foregroundStyle(.secondary)
      }.padding(16)
        .background(feature.gradient.opacity(0.10), in: RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(feature.gradient.opacity(0.45)))
        .contentShape(Rectangle())
    }.buttonStyle(.plain).accessibilityIdentifier("welcome." + section)
  }

  private var remoteTailscaleBanner: some View {
    HStack(spacing: 12) {
      HStack(spacing: 5) {
        Image(systemName: "laptopcomputer").foregroundStyle(.green)
        Image(systemName: "iphone").foregroundStyle(Color.qAccent)
        Image(systemName: "applewatch").foregroundStyle(Color.qAccent)
      }
      .font(.system(size: 13, weight: .semibold))
      .padding(.horizontal, 9).padding(.vertical, 6)
      .background(Color.qAccent.opacity(0.10), in: RoundedRectangle(cornerRadius: 8))
      Text("iPhone & Apple Watch")
        .font(.subheadline.weight(.semibold))
      Text("Bring your own Tailscale")
        .font(.caption.weight(.semibold))
        .foregroundStyle(Color.qAccent)
        .padding(.horizontal, 8).padding(.vertical, 2)
        .background(Color.qAccent.opacity(0.14), in: Capsule())
      Label("Zero cloud", systemImage: "lock.shield.fill")
        .font(.caption.weight(.semibold))
        .foregroundStyle(.green)
        .padding(.horizontal, 8).padding(.vertical, 2)
        .background(Color.green.opacity(0.12), in: Capsule())
      Spacer(minLength: 8)
      HStack(spacing: 8) {
        Link("Get Tailscale", destination: URL(string: "https://tailscale.com/download")!)
          .buttonStyle(.bordered).controlSize(.small)
        Button("Set up Remote") {
          app.settingsPage = 2
          openSettings()
        }
        .buttonStyle(.borderedProminent).controlSize(.small)
      }
      .fixedSize()
    }
    .padding(.horizontal, 14).padding(.vertical, 10)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(Color.qAccent.opacity(0.22), lineWidth: 1))
  }
  private var startCard: some View {
    Button(action: app.chooseProject) {
      startColumn
        .padding(28)
        .frame(maxWidth: .infinity, minHeight: 280, alignment: .topLeading)
        .background(Color.qPanel)
        .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .disabled(!app.connected || app.openingProject)
    .accessibilityIdentifier("welcome.openProject")
    .accessibilityLabel(app.openingProject ? "Opening project" : "Open project")
    .clipShape(RoundedRectangle(cornerRadius: 20))
    .overlay(
      RoundedRectangle(cornerRadius: 20).strokeBorder(.primary.opacity(0.08))
        .allowsHitTesting(false))
  }

  private var startColumn: some View {
    VStack(alignment: .leading, spacing: 20) {
      startIntro
      openProjectRow
      startFootnote
    }
  }

  private var startIntro: some View {
    VStack(alignment: .leading, spacing: 20) {
      Label("Start building", systemImage: "chevron.left.forwardslash.chevron.right")
        .font(.headline)
      Text(
        "Open a project, connect the agent or model you already use, then describe your first change."
      )
      .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }
  }

  private var openProjectRow: some View {
    HStack {
      Label(
        app.openingProject ? "Opening project…" : "Open project…",
        systemImage: "folder.badge.plus")
      Spacer()
      Text("⌘O").opacity(0.65)
    }
    .font(.body.weight(.semibold))
    .padding(.horizontal, 10).padding(.vertical, 7)
    .outlinedSurface(radius: 7)
  }

  private var startFootnote: some View {
    Text("Your project stays on your Mac. Your chosen agent or provider handles model requests.")
      .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
  }
  private var recentCard: some View {
    VStack(alignment: .leading, spacing: 16) {
      Label("Recent projects", systemImage: "clock").font(.headline)
      if app.projects.isEmpty {
        Text("Your projects will appear here.").font(.callout).foregroundStyle(.secondary)
        Text("Already set up an agent in Terminal? You can connect it after opening your project.")
          .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      } else {
        ForEach(Array(app.projects.prefix(4)), id: \.projectRowID) { project in
          Button {
            app.openProjectInAgentSpace(string(project, "path"))
          } label: {
            HStack(spacing: 12) {
              Image(systemName: "folder").foregroundStyle(Brand.gradient)
              VStack(alignment: .leading, spacing: 4) {
                Text(string(project, "name", "Project")).font(.system(size: 13, weight: .medium))
                Text((string(project, "path") as NSString).abbreviatingWithTildeInPath)
                  .font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
              }
              Spacer(minLength: 0)
              Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
            }.padding(10).contentShape(Rectangle())
          }.buttonStyle(.plain).disabled(!app.connected || app.openingProject)
        }
        if app.projects.count > 4 {
          Menu("All recent projects") {
            ForEach(app.projects, id: \.projectRowID) { project in
              Button(string(project, "name", "Project")) {
                app.openProjectInAgentSpace(string(project, "path"))
              }
            }
          }.font(.caption).disabled(!app.connected || app.openingProject)
        }
      }
    }.padding(28).frame(maxWidth: .infinity, minHeight: 280, alignment: .topLeading)
      .outlinedSurface(radius: 20)
      .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(.primary.opacity(0.06)))
  }
}
