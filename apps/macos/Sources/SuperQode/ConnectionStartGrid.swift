import SwiftUI

/// Both the first-run guide and the New Thread sheet use the same entry points.
struct ConnectionStartGrid: View {
  @EnvironmentObject var app: Workspace
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @AppStorage("animatedInterface") private var animated = true
  @State private var menu: [String: Any] = [:]
  @State private var running: [QuorumMachine] = []
  @State private var waiting = true

  var body: some View {
    Group {
      if waiting && app.connected {
        BrandLoadingCard(message: "Finding connections", note: "Checking installed CLIs, local models and SuperagentOS machines.")
          .frame(height: 330).transition(.opacity)
      } else {
        ConnectionHome(menu: menu, machines: running, open: { app.openConnections($0) },
          openCLI: { app.openConnections("cli:" + string($0, "id")) },
          openMachine: { app.openConnections("thread-vm:" + $0.id) },
          openFactory: {
            if app.project.isEmpty { app.chooseProject(openFolder: app.openProjectInFactory) }
            else { app.showWelcome = false; app.section = "Factory Studio" }
          })
          .disabled(app.connectionPickerDisabled).transition(.opacity)
      }
    }
    .task(id: app.connected && !app.showConnection ? app.projectID : "") {
      // Recheck the shortcuts when setup closes, including after a new installation.
      guard app.connected, !app.projectID.isEmpty, !app.showConnection else { return }
      waiting = true
      menu = [:]
      running = []
      let result = try? await app.engine.call("connect.menu", ["project": app.projectID, "menu": "root"])
      let machines = await app.discoverThreadMachines()
      guard !Task.isCancelled else { return }
      withAnimation(reduceMotion || !animated ? nil : .easeOut(duration: 0.20)) {
        menu = result as? [String: Any] ?? [:]
        running = machines.filter { $0.power == "running" }
        waiting = false
      }
    }
  }
}

struct ConnectionHome: View {
  struct Entry: Identifiable {
    let id, name, symbol, destination, detail: String
    init(_ id: String, _ name: String, _ symbol: String, _ destination: String, _ detail: String = "") {
      self.id = id
      self.name = name
      self.symbol = symbol
      self.destination = destination
      self.detail = detail
    }
  }

  static let primary = [
    Entry("models", "SuperQode harnesses", "sparkles", "menu:harness",
          "Run Core, Workbench, CodeGem or RLM with a local model or an API key."),
    Entry("subscriptions", "Coding agent CLIs", "terminal", "menu:cli",
          "Use a CLI installed on this Mac or get setup instructions for a new one."),
    Entry("protocols", "Protocols", "point.3.connected.trianglepath.dotted", "menu:protocols",
          "Connect agents with ACP or A2A. Explore tools and servers with MCP."),
    Entry("providers", "Model providers & hosts", "key", "source:key",
          "Use your API key with OpenRouter, Baseten, Doubleword, Fireworks AI or Together AI."),
  ]
  static let secondary = [
    Entry("superagentos", "SuperagentOS", "lock.shield", "thread-vm", "Run a CLI in an isolated Linux VM."),
    Entry("local", "Local AI", "desktopcomputer", "source:local", "Ollama, LM Studio, MLX or llama.cpp"),
    Entry("systemone", "SystemOne", "checkmark.shield", "menu:systemone-models"),
    Entry("build", "Build a harness", "hammer", "menu:build"),
    Entry("runtimes", "SDKs & runtimes", "shippingbox", "runtimes"),
    Entry("agents", "Catalog", "square.grid.2x2", "menu:agents", "Browse the full catalog of agents and harnesses."),
  ]

  static func installed(_ row: [String: Any]) -> Bool {
    guard string(row, "transport") == "CLI", string(row, "connector") == "runtime" else { return false }
    // A CLI can be installed while its version or sign-in still needs attention.
    if let installed = row["cli_installed"] as? Bool { return installed }
    let route = row["route"] as? [String: Any]
    return row["setup_ready"] as? Bool == true && route?["available"] as? Bool == true
  }

  let menu: [String: Any]
  let machines: [QuorumMachine]
  let open: (String) -> Void
  let openCLI: ([String: Any]) -> Void
  let openMachine: (QuorumMachine) -> Void
  var openFactory: (() -> Void)?
  private var installedCLIs: [[String: Any]] {
    (menu["cli_rows"] as? [[String: Any]] ?? []).filter(Self.installed).sorted {
      let left = CodingCLI($0), right = CodingCLI($1)
      if left.signedIn != right.signedIn { return left.signedIn }
      return left.name.localizedStandardCompare(right.name) == .orderedAscending
    }
  }
  private var localModels: [[String: Any]] {
    (menu["detected"] as? [[String: Any]] ?? []).filter { string($0, "kind") == "local" }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      if !installedCLIs.isEmpty {
        VStack(alignment: .leading, spacing: 9) {
          HStack(spacing: 8) {
            Text("Installed CLIs").font(.headline).accessibilityAddTraits(.isHeader)
            Text("A checkmark means sign-in was detected.").font(.callout).foregroundStyle(.secondary)
          }
          FlowLayout(spacing: 9) {
            ForEach(installedCLIs, id: \.projectRowID) { row in
              let item = CodingCLI(row)
              nativeButton("connect.cli." + string(row, "id"), action: { openCLI(row) }, padded: false,
                           title: item.name + (item.signedIn ? " signed in" : " installed")) {
                HStack(spacing: 8) {
                  HarnessIcon(identity: HarnessIdentity(row["route"] as? [String: Any] ?? row), size: 29, framed: false)
                  Text(item.name).font(.body.weight(.semibold))
                  if item.signedIn {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.green).help("Signed in")
                  } else if item.needsSetup {
                    Image(systemName: "wrench").foregroundStyle(.secondary).help(item.status)
                  }
                }.padding(.leading, 7).padding(.trailing, 12).padding(.vertical, 5)
                  .modifier(ConnectionSurface(.cli))
                  .modifier(SignedInCLIOutline(signedIn: item.signedIn))
              }
            }
          }
        }
      }
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 280), spacing: 12)], spacing: 12) {
        ForEach(Self.primary) { entry in
          nativeButton("connect." + entry.id, action: { open(entry.destination) }, padded: false, title: entry.name) {
            VStack(alignment: .leading, spacing: 10) {
              HStack(spacing: 10) {
                if entry.id == "models", let logo = NSImage(named: "BrandMark") {
                  Image(nsImage: logo).resizable().scaledToFit().frame(width: 25, height: 25)
                } else {
                  Image(systemName: entry.symbol).font(.system(size: 21, weight: .medium))
                    .foregroundStyle(Brand.gradient).frame(width: 25, height: 25)
                }
                Text(entry.name).font(.title3.weight(.semibold))
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.callout.weight(.medium)).foregroundStyle(.secondary)
              }
              Text(entry.detail).font(.body).foregroundStyle(.secondary)
                .multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
            }
            .padding(16).frame(maxWidth: .infinity, minHeight: 106, alignment: .topLeading)
            .modifier(ConnectionSurface(.card))
          }
        }
      }
      VStack(alignment: .leading, spacing: 10) {
        Text("More options").font(.headline).accessibilityAddTraits(.isHeader)
        FlowLayout(spacing: 7) {
          ForEach(Self.secondary) { entry in
            option(entry.id, entry.name, entry.symbol) { open(entry.destination) }
          }
          if let openFactory {
            option("factory", "Factory Studio", "building.2", action: openFactory)
          }
        }
        if !localModels.isEmpty || !machines.isEmpty {
          FlowLayout(spacing: 8) {
            Text("Running").font(.callout).foregroundStyle(.secondary).frame(minHeight: 30)
            ForEach(Array(localModels.enumerated()), id: \.offset) { _, model in
              let name = string(model, "label").replacingOccurrences(of: " · running", with: "")
              option("local." + string(model, "target"), name, "desktopcomputer", running: true) {
                open("source:local")
              }
            }
            ForEach(machines) { machine in
              option("machine." + machine.id, "VM · " + machine.name, "lock.shield", running: true) { openMachine(machine) }
                .help("Choose a guest CLI on \(machine.name) · \(QuorumMachine.badge(machine.network))")
            }
          }
        }
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }

  private func option(_ id: String, _ title: String, _ symbol: String, running: Bool = false,
                      action: @escaping () -> Void) -> some View {
    nativeButton("connect." + id, action: action, padded: false, title: running ? title + " running" : title) {
      HStack(spacing: 5) {
        if running { Circle().fill(.green).frame(width: 6, height: 6) }
        Image(systemName: symbol).font(.system(size: 11)).foregroundStyle(.secondary)
        Text(title).font(.callout.weight(.medium)).lineLimit(1)
      }.padding(.horizontal, 8).frame(minHeight: 30)
        .modifier(ConnectionSurface(running ? .shortcut : .option))
    }
  }
}

private struct ConnectionSurface: ViewModifier {
  enum Kind { case card, cli, shortcut, option }
  let kind: Kind
  @Environment(\.colorScheme) private var scheme
  @Environment(\.colorSchemeContrast) private var contrast
  @State private var hovered = false

  init(_ kind: Kind) { self.kind = kind }

  private var stroke: Color {
    if contrast == .increased { return .primary.opacity(0.5) }
    if kind == .option {
      let accent = scheme == .dark ? Color(red: 0.68, green: 0.57, blue: 0.94) : Brand.purple
      return accent.opacity(hovered ? 0.9 : 0.55)
    }
    return .primary.opacity(hovered ? 0.25 : 0.1)
  }

  func body(content: Content) -> some View {
    let shape = RoundedRectangle(cornerRadius: kind == .card ? 12 : 8, style: .continuous)
    content
      .background {
        shape.fill(Color.qPanel)
        if kind != .option { shape.fill(.primary.opacity(hovered ? 0.085 : 0.045)) }
      }
      .overlay {
        if kind != .cli {
          shape.strokeBorder(stroke, lineWidth: contrast == .increased ? 1 : 0.5).allowsHitTesting(false)
        }
      }
      .contentShape(shape)
      .onHover { hovered = $0 }
  }
}
