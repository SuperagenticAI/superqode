import AppKit
import SwiftUI

/// Keep Connect's navigation on AppKit's standard target/action event path.
/// The SwiftUI label remains visual; the native button owns the whole hit area.
func nativeButton<Label: View>(
  _ identifier: String, action: @escaping () -> Void, padded: Bool = true, title: String? = nil,
  highlighted: Bool = false,
  @ViewBuilder label: () -> Label
) -> some View {
  NativeButtonLabel(padded: padded, highlighted: highlighted, content: label())
    .overlay {
      NativeConnectionAction(identifier: identifier, title: title ?? [
        "connect.back": "Back", "connect.root": "All connections", "connect.close": "Close",
        "connect.subscriptions": "Coding agent CLIs", "connect.protocols": "Protocols",
        "connect.models": "SuperQode harnesses", "connect.use": "Use this connection",
      ][identifier] ?? identifier, action: action)
    }
}

private struct NativeButtonLabel<Label: View>: View {
  @Environment(\.isEnabled) private var enabled
  @Environment(\.colorScheme) private var scheme
  @Environment(\.colorSchemeContrast) private var contrast
  let padded: Bool
  let highlighted: Bool
  let content: Label

  var body: some View {
    let emphasize = highlighted && enabled
    content
      .font(emphasize ? .body.weight(.semibold) : nil)
      .foregroundStyle(
        !enabled
          ? AnyShapeStyle(Color.secondary)
          : emphasize
            ? (contrast == .increased ? AnyShapeStyle(Color.primary) : AnyShapeStyle(Brand.textGradient(scheme)))
            : AnyShapeStyle(Color.primary)
      )
      .padding(.horizontal, padded ? (emphasize ? 14 : 10) : 0)
      .padding(.vertical, padded ? (emphasize ? 8 : 7) : 0)
      .background(
        !padded
          ? AnyShapeStyle(Color.clear)
          : emphasize
            ? AnyShapeStyle(Color.qAccent.opacity(0.14))
            : AnyShapeStyle(Color.qPanel),
        in: RoundedRectangle(cornerRadius: 7)
      )
      .overlay(
        RoundedRectangle(cornerRadius: 7)
          .stroke(
            !padded
              ? Color.clear
              : emphasize
                ? Color.qAccent.opacity(0.65)
                : Color.primary.opacity(enabled ? 0.2 : 0.1),
            lineWidth: emphasize ? 1.5 : 1
          )
          .allowsHitTesting(false)
      )
      .opacity(enabled ? 1 : 0.6)
  }
}

private struct NativeConnectionAction: NSViewRepresentable {
  let identifier: String
  let title: String
  let action: () -> Void
  @Environment(\.isEnabled) private var enabled
  final class Coordinator: NSObject {
    var action: () -> Void = {}
    @objc func invoke(_ sender: NSButton) {
      // Leave AppKit's click tracking before SwiftUI removes this button.
      // Updating the sheet inside tracking leaves the spinning wait cursor up.
      let action = action
      DispatchQueue.main.async { action() }
    }
  }
  func makeCoordinator() -> Coordinator { Coordinator() }
  final class Control: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
  }
  func makeNSView(context: Context) -> NSButton {
    let button = Control(title: "", target: context.coordinator, action: #selector(Coordinator.invoke(_:)))
    button.isBordered = false
    button.setButtonType(.momentaryChange)
    return button
  }
  func updateNSView(_ button: NSButton, context: Context) {
    context.coordinator.action = action
    if button.identifier?.rawValue != identifier {
      button.identifier = NSUserInterfaceItemIdentifier(identifier)
      button.setAccessibilityIdentifier(identifier)
    }
    if button.accessibilityLabel() != title { button.setAccessibilityLabel(title) }
    if button.toolTip != title { button.toolTip = title }
    if button.isEnabled != enabled { button.isEnabled = enabled }
    if ["dialog.close", "dialog.done", "dialog.cancel", "options.close"].contains(identifier) {
      if button.keyEquivalent != "\u{1b}" || !button.keyEquivalentModifierMask.isEmpty {
        button.keyEquivalent = "\u{1b}"
        button.keyEquivalentModifierMask = []
      }
    } else if identifier == "dialog.done.default" {
      if button.keyEquivalent != "\r" || !button.keyEquivalentModifierMask.isEmpty {
        button.keyEquivalent = "\r"
        button.keyEquivalentModifierMask = []
      }
    }
  }
  func sizeThatFits(_ proposal: ProposedViewSize, nsView: NSButton, context: Context) -> CGSize? {
    let width = proposal.width ?? 120
    let height = proposal.height ?? 32
    guard width.isFinite, height.isFinite, width > 0, height > 0 else {
      return CGSize(width: 120, height: 32)
    }
    // A flexible sheet can propose its own height. A control stays row-sized,
    // so one invisible button cannot cover the window.
    return CGSize(width: min(width, 4000), height: min(height, 220))
  }
}

/// Use refreshed executable detection, including after an installation completes.
func connectionInstallPlan(_ selection: [String: Any], routes: [[String: Any]]) -> [String: Any]? {
  let initial = selection["route"] as? [String: Any] ?? selection
  let current = routes.first { string($0, "id") == string(initial, "id") && !string(initial, "id").isEmpty } ?? initial
  guard current["available"] as? Bool != true else { return nil }
  return current["install"] as? [String: Any] ?? selection["install"] as? [String: Any]
}

/// A native rendering of the same ownership ladder and profiles used by :connect.
struct ConnectionView: View {
  @EnvironmentObject var app: Workspace
  @DialogDismiss private var dismiss
  @State private var path = ["menu:root"]
  @State private var menu: [String: Any] = [:]
  @State private var menuCache: [String: [String: Any]] = [:]
  @State private var details: [String: [String: Any]] = [:]
  private var isDetail: Bool { page.hasPrefix("leaf:") || page.hasPrefix("acp-detail:") }
  private var selected: [String: Any] {
    if page.hasPrefix("acp-detail:"),
      let route = app.harnesses.first(where: { string($0, "id") == String(page.dropFirst(11)) })
    {
      return ["name": string(route, "name"), "description": string(route, "description"), "route": route]
    }
    return details[page] ?? [:]
  }
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @AppStorage("animatedInterface") private var animatedInterface = true
  @State private var preferredMachine = ""
  @State private var preferredCLI = ""
  @State private var cliBrowsing = CodingCLICatalog.Browsing()
  @State private var guestMachines: [QuorumMachine] = []
  @State private var loading = false
  @State private var failure = ""
  @State private var search = ""
  @State private var pendingHarness = ""
  @State private var harnessSetup: HarnessSetupRequest?
  @State private var choosingThreadProject = false
  @State private var builderPreset = "core"
  @State private var builderBackend = ""
  @State private var runtimes: [[String: Any]] = []
  @State private var managedRuntimes: [[String: Any]] = []
  @State private var installingRuntimeID: String?
  @State private var registry: [String: Any] = [:]
  @State private var customEditing: [String: Any] = [:]
  @State private var authentication: [String: Any]?
  @State private var terminalError = ""
  @State private var terminalLogin: [String]?
  @State private var loginNotice = ""
  /// Opened from the composer's Switch harness… button for the current conversation.
  private let switchingHarness: Bool
  /// Rows on the harness menu that open longer catalogs rather than one harness.
  private static let moreHarnessRows: Set<String> = ["harness-repo"]
  init(initialPage: String = "menu:root", switchingHarness: Bool = false) {
    self.switchingHarness = switchingHarness
    if initialPage.hasPrefix("cli:") {
      _preferredCLI = State(initialValue: String(initialPage.dropFirst("cli:".count)))
      _path = State(initialValue: ["menu:root", "menu:cli"])
      return
    }
    if initialPage.hasPrefix("thread-vm:") {
      _preferredMachine = State(initialValue: String(initialPage.dropFirst("thread-vm:".count)))
      _path = State(initialValue: ["menu:root", "thread-vm"])
      return
    }
    let pages = initialPage.hasPrefix("acp-detail:")
      ? ["menu:root", "acp", initialPage]
      : initialPage == "menu:root" ? ["menu:root"] : ["menu:root", initialPage]
    _path = State(initialValue: pages)
  }
  private var page: String { path.last ?? "menu:root" }
  private var directKeyProvider: String? {
    guard page.hasPrefix("source:key:") else { return nil }
    return String(page.dropFirst("source:key:".count))
  }
  private var needsProject: Bool {
    app.projectID.isEmpty && directKeyProvider == nil
      && !["source:key", "source:local", "source:studio", "source:token-plan"].contains(page)
  }
  private var connectionRows: [[String: Any]] {
    let rows = menu["rows"] as? [[String: Any]] ?? []
    if page == "menu:harness" || page == "menu:models" || page == "menu:key-models" {
      return rows.map { row in
        var card = row
        switch row.projectRowID {
        case "harness-workbench":
          card["name"] = "Workbench"
          card["description"] = "Full coding toolkit with web search and MCP."
        case "harness-systemone":
          card["description"] = "One model writes code. Another checks decisions and finds tools."
        case "byok":
          card["name"] = "Bring your own API key"
          card["description"] = "Pay for usage with OpenAI, Anthropic, Google or a model host."
        case "local":
          card["name"] = "Local model"
        case "plan":
          card["name"] = "Use a subscription"
          card["description"] = "Connect a model plan such as Alibaba Token Plan."
        default: break
        }
        return card
      }
    }
    if page == "menu:protocols" {
      return rows.filter { string($0, "connector") == "acp-picker" }
        + [["id": "protocol-mcp", "name": "Model Context Protocol (MCP)",
            "description": "Explore SuperQode tools and connect an MCP client.", "connector": "mcp-picker"]]
        + rows.filter { string($0, "connector") == "a2a-picker" }
    }
    guard page == "menu:root" else { return rows }
    let categories: [[String: Any]] = (ConnectionHome.primary + ConnectionHome.secondary).map {
      ["id": $0.id, "name": $0.name, "description": $0.detail, "destination": $0.destination, "symbol": $0.symbol]
    }
    return categories + (menu["cli_rows"] as? [[String: Any]] ?? [])
  }
  private func matchesSearch(_ row: [String: Any]) -> Bool {
    let terms = search.split(whereSeparator: \.isWhitespace)
    let text = ["name", "description", "id"].map { string(row, $0) }.joined(separator: " ")
    return terms.allSatisfy { text.localizedStandardContains(String($0)) }
  }

  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 12) {
        if page == "menu:root" {
          Image(systemName: "point.3.connected.trianglepath.dotted").font(.title2).foregroundStyle(Brand.gradient)
          Text("Choose a connection").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        } else {
          nativeButton("connect.back", action: back) {
            Label("Back", systemImage: "chevron.left")
          }
          .disabled(path.count == 1 || app.projectID.isEmpty)
          nativeButton("connect.root", action: {
            path = ["menu:root"]
            preferredMachine = ""
            menu = menuCache["menu:root"] ?? [:]
            search = ""
          }) { Text("All connections") }.disabled(app.projectID.isEmpty)
          if page != "menu:cli" {
            Text("/").foregroundStyle(.secondary)
            Text(title).lineLimit(1).font(.headline)
          }
        }
        Spacer()
        if !app.connectionDisconnected || app.threadGuest != nil {
          nativeButton("connect.disconnect", action: { app.disconnectConnection(); dismiss() }, title: "Disconnect current connection") {
            Text("Disconnect")
          }.disabled(app.anyActive || app.busy)
            .help("Detach the selected connection. Saved sign-ins and history stay on your Mac.")
        }
        nativeButton("connect.close", action: { dismiss() }, title: "Close") { Label("Close", systemImage: "xmark") }
      }.buttonStyle(.bordered).padding(20).background(Color.qPanel)
      Divider()
      Group {
        if needsProject {
          projectPicker
        } else if page == "thread-vm" {
          ThreadTargetPicker(selection: app.threadGuest, openGuest: true, preferredMachine: preferredMachine) { selection in
            app.chooseThreadGuest(selection)
            if selection != nil {
              app.finishConnectionSelection()
              dismiss()
            } else { back() }
          }
        } else if page.hasPrefix("menu:") && menu.isEmpty && failure.isEmpty {
          BrandLoadingCard(message: page == "menu:root" ? "Finding connections" : "Loading options",
            note: page == "menu:root" ? "Checking installed CLIs, local models and SuperagentOS machines." : "")
            .padding(24).transition(.opacity)
        } else if page == "source:local" {
          LocalAIStartView(project: app.projectID, compact: true, dismissOnConnect: true,
            preferredHarness: pendingHarness, openProject: {
              app.chooseProject { path in openThreadProject(path) }
            }, openAdvanced: { tab in
              dismiss()
              app.openLocalAIAdvanced(tab)
            })
        } else if directKeyProvider != nil || page == "source:key" || page == "source:studio" || page == "source:token-plan" {
          ProviderConnectionView(
            opensOnModelStudio: page == "source:studio",
            initialRoute: directKeyProvider ?? (page == "source:token-plan" ? "alibaba-token-plan" : nil),
            credentialOnly: directKeyProvider == "doubleword"
          )
        } else if page.hasPrefix("configure:") {
          HarnessConfigurationView(mode: String(page.dropFirst(10))) { id in
            selectHarness(id)
          }
        } else if page == "systemone" || page.hasPrefix("systemone:") {
          SystemOneConnectionView(initialProvider: page.hasPrefix("systemone:") ? String(page.dropFirst(10)) : "typesafe") { id in
            selectHarness(id)
          }
        } else if page.hasPrefix("vendor-key:") {
          VendorKeyConnectionView(entry: String(page.dropFirst(11)))
        } else if page == "builder" {
          HarnessBuilderView(initialPreset: builderPreset, initialBackend: builderBackend) { id in
            selectHarness(id)
          }
        } else if page == "custom-acp" {
          CustomACPAgentView(project: app.projectID, initial: customEditing, removed: { path = ["menu:root", "acp"] }) { route in
            showDetail(["name": string(route, "name"), "route": route])
          }
        } else if page == "protocol:mcp" {
          MCPView()
        } else if page.hasPrefix("protocol:") {
          ProtocolConnectionView(kind: String(page.dropFirst(9))) { route in
            app.chooseConnection(route)
            dismiss()
          }
        } else if page.hasPrefix("menu:") || page == "harnesses" {
          connectionCatalog.transition(.opacity)
        } else {
          ScrollView {
            VStack(alignment: .leading, spacing: 18) {
              if isDetail && string(selected, "menu") == "cli" {
                CodingCLIHeader(item: CodingCLI(selected))
              } else {
                Text(catalogTitle).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
              }
              if !subtitle.isEmpty { Text(subtitle).font(.callout).foregroundStyle(.secondary) }
              if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
              if isDetail {
                if string(selected, "menu") == "cli" || string(selected, "menu") == "vendors" {
                  ThreadTargetPicker(selection: nil, cliID: string(selected, "id"), macSetup: { leaf }) { guest in
                    guard let guest, !app.connectionPickerDisabled else { return }
                    app.chooseThreadGuest(guest)
                    app.finishConnectionSelection()
                    dismiss()
                  }
                } else {
                  leaf
                }
              } else if ["acp", "acp-clients"].contains(page) {
                agentRows
              } else if page == "runtimes" {
                runtimeRows
              }
            }.padding(24).frame(maxWidth: .infinity, alignment: .topLeading)
          }.defaultScrollAnchor(.top).id(page)
        }
      }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }.frame(
      width: min(860, (NSScreen.main?.visibleFrame.width ?? 960) - 100),
      height: min(740, (NSScreen.main?.visibleFrame.height ?? 840) - 100)
    ).background { BrandBackdrop() }
      .task(id: page + "\n" + app.projectID) { await loadMenu() }
      .sheet(item: $harnessSetup, onDismiss: {
        // Guest CLIs bring their own model. Only a new Mac route needs the model chooser.
        if app.threadGuest != nil || (switchingHarness && page != "menu:models") { dismiss() }
      }) { request in
        HarnessSetup(harnessID: request.id, onUseMac: request.onUseMac)
      }
      .onExitCommand {
        if page == "thread-vm" || path.count == 1 || app.projectID.isEmpty { dismiss() }
        else { back() }
      }
      .onChange(of: app.projectID) { old, current in
        if choosingThreadProject && old.isEmpty && !current.isEmpty {
          choosingThreadProject = false
          menuCache = [:]
        } else {
          dismiss()
        }
      }
      .centeredDialog(
        isPresented: Binding(
          get: { terminalLogin != nil }, set: { if !$0 { terminalLogin = nil } }),
        title: "Sign in", onDismiss: {
          if loginNotice.hasPrefix("Starting sign-in") {
            loginNotice = "Sign-in closed before completion. Try again or follow the agent’s sign-in instructions."
          }
        }
      ) {
        if let arguments = terminalLogin {
          TerminalLoginView(terminals: app.terminals, arguments: arguments) {
            loginNotice = "Sign-in completed. Check the connection before starting a task."
            menuCache = [:]
            app.perform { try await app.refreshDefinitions() }
          }.environmentObject(app)
        }
      }
      .centeredDialog(
        isPresented: Binding(
          get: { authentication != nil }, set: { if !$0 { authentication = nil } }),
        title: "Authentication", onDismiss: {
          if loginNotice.hasPrefix("Starting sign-in") {
            loginNotice = "Sign-in closed before completion. Try signing in again, or complete the agent’s sign-in in Terminal and check the connection."
          }
        }
      ) {
        if let request = authentication {
          AuthenticationProgressView(request: request) { result in
            if result["signed_in"] as? Bool == true {
              loginNotice = "Sign-in completed. Choose Use this connection to continue. Model access is verified by the agent when you start a task."
              app.notice = loginNotice
            }
            authentication = nil
            menuCache = [:]
            app.perform {
              let definitions =
                try await app.engine.call("harnesses.list", ["project": app.projectID])
                as? [[String: Any]] ?? []
              let routes =
                try await app.engine.call("routes.list", ["project": app.projectID])
                as? [[String: Any]] ?? []
              app.harnesses = definitions + routes
              registry = (try? await app.engine.call("connect.acp.registry.status")) as? [String: Any] ?? [:]
            }
          }
        }
      }
  }
  private var projectPicker: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text("Choose a project").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
      Text("Select the folder this thread will work in.").font(.callout).foregroundStyle(.secondary)
      Button("Open project…", systemImage: "folder.badge.plus") {
        app.chooseProject { path in openThreadProject(path) }
      }
      .buttonStyle(BrandButtonStyle())
      .disabled(choosingThreadProject)
      .accessibilityIdentifier("connect.openProject")
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
      if !app.projects.isEmpty {
        Divider()
        Text("Recent projects").font(.headline)
        ScrollView {
          LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 8)], spacing: 8) {
            ForEach(app.projects, id: \.projectRowID) { project in
              Button { openThreadProject(string(project, "path")) } label: {
                ConnectionCardLabel(title: string(project, "name", "Project"),
                  subtitle: (string(project, "path") as NSString).abbreviatingWithTildeInPath) {
                  Image(systemName: "folder").foregroundStyle(Color.qAccent)
                }
              }.buttonStyle(ConnectionChoiceStyle()).disabled(choosingThreadProject)
            }
          }
        }
      }
      if choosingThreadProject { ProgressView("Opening project…").controlSize(.small) }
      Spacer(minLength: 0)
    }.padding(24).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
  }

  private func openThreadProject(_ path: String) {
    guard !choosingThreadProject else { return }
    choosingThreadProject = true
    failure = ""
    Task {
      do { try await app.open(path, landing: .agentSpace) }
      catch {
        failure = error.localizedDescription
        choosingThreadProject = false
      }
    }
  }

  private var connectionCatalog: some View {
    let allRows = (page == "harnesses" ? app.pickerHarnesses.filter { string($0, "desktop_kind").isEmpty } : connectionRows)
      .filter(matchesSearch)
    let harnessMenu = page == "menu:harness"
    let rows = harnessMenu ? allRows.filter { !Self.moreHarnessRows.contains(string($0, "id")) } : allRows
    let moreRows = harnessMenu ? allRows.filter { Self.moreHarnessRows.contains(string($0, "id")) } : []
    let projectRows = harnessMenu ? app.projectHarnesses.filter(matchesSearch) : []
    return VStack(alignment: .leading, spacing: 0) {
      VStack(alignment: .leading, spacing: 10) {
        if page != "menu:root" {
          HStack(spacing: 9) {
            if harnessMenu || page == "harnesses" {
              if let mark = NSImage(named: "BrandMark") {
                Image(nsImage: mark).resizable().scaledToFit().frame(width: 24, height: 24).accessibilityHidden(true)
              }
            } else if page == "menu:models" || page == "menu:key-models" {
              if !pendingHarness.isEmpty {
                HarnessBadge(id: pendingHarness, size: 26)
              } else {
                Image(systemName: "cube").font(.title2).foregroundStyle(Brand.gradient)
              }
            } else if page == "menu:rlm-options" {
              HarnessBadge(id: "rlm", size: 26)
            } else if page == "menu:cli" {
              Image(systemName: "terminal").font(.title2).foregroundStyle(Brand.gradient)
            }
            Text(catalogTitle).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
            if page == "menu:models", let request = HarnessSetupRequest(pendingHarness, in: app) {
              Spacer()
              let search = harnessUsesWebSearch(pendingHarness, harnesses: app.harnesses)
              let label = composerSearchLabel(app.webSearchStatus, plan: false)
              nativeButton(search ? "connect.websearch" : "connect.destination",
                           action: { harnessSetup = request },
                           title: search ? "This Mac, " + label : "Where to run, This Mac") {
                HStack(spacing: 6) {
                  Label("This Mac", systemImage: "laptopcomputer")
                  if search {
                    Divider().frame(height: 14)
                    SearchProviderMark(id: string(app.webSearchStatus, "effective"), size: 16)
                    Text(label)
                  }
                  Image(systemName: "chevron.down").font(.caption2).foregroundStyle(.secondary)
                }.font(.callout)
              }
            }
          }
        }
        if !subtitle.isEmpty && page != "menu:root" { Text(subtitle).font(.callout).foregroundStyle(.secondary) }
        if app.connectionReturnSection == "Factory Studio" && (page == "menu:models" || page == "menu:key-models") {
          Text("A model is optional. Factory Studio builds starter settings from your description. Choose a model only for a richer draft.")
            .font(.callout).foregroundStyle(.secondary)
          Button("Continue in Factory without a model") {
            app.finishConnectionSelection()
            dismiss()
          }.buttonStyle(BrandButtonStyle())
        }
        if page == "menu:cli" {
          HStack {
            ConnectionSearchField(title: "Search by name or command", text: $cliBrowsing.search)
            Button("Refresh", systemImage: "arrow.clockwise") {
              Task { await refreshCLIs() }
            }.disabled(loading).help("Check installed CLIs and adapters again")
          }
        } else {
          ConnectionSearchField(title: "Search " + catalogSearchScope, text: $search)
        }
      }.padding(.horizontal, 24).padding(.vertical, 16)
      Divider()
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 14) {

          if !failure.isEmpty {
            HStack {
              Text(failure).foregroundStyle(.orange).textSelection(.enabled)
              Button("Retry") { Task { await loadMenu() } }
            }
          }
          if !loading && allRows.isEmpty && projectRows.isEmpty && !search.isEmpty {
            Text("No matches. Try another search.").foregroundStyle(.secondary)
          }
          if page == "menu:root" && search.isEmpty && !menu.isEmpty {
            connectionHome
          } else if page == "menu:cli" {
            if !menu.isEmpty {
              CodingCLICatalog(menu: menu, browsing: $cliBrowsing, open: showDetail)
            }
          } else {
            if page == "menu:plan" {
              Label("Model subscriptions run on this Mac.", systemImage: "laptopcomputer")
                .font(.callout).foregroundStyle(.secondary)
            }
            if harnessMenu {
              projectHarnessSection(projectRows)
              if !rows.isEmpty { harnessSectionTitle("Built-in") }
            }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 8)], spacing: 8) {
              ForEach(rows, id: \.projectRowID) { row in
                choice(row) {
                  if page == "harnesses" { useHarness(string(row, "id")) }
                  else { activate(row) }
                }
              }
            }
            if harnessMenu { moreHarnessSection(moreRows) }
            if page == "menu:protocols", search.isEmpty {
              Button("Other protocols · Unified Harness Protocol (UHP)") { push("protocol:uhp") }
                .buttonStyle(.link)
            }
          }
        }.padding(24).frame(maxWidth: .infinity, alignment: .topLeading)
      }.defaultScrollAnchor(.top).id(page == "menu:cli" ? page + cliBrowsing.search : page)
    }
  }

  private func harnessSectionTitle(_ text: String) -> some View {
    Text(text).font(.headline).accessibilityAddTraits(.isHeader)
  }

  /// Harness files in this repository, listed before the built-in harnesses.
  @ViewBuilder private func projectHarnessSection(_ rows: [[String: Any]]) -> some View {
    if !rows.isEmpty {
      harnessSectionTitle("This project")
      Text("Harness files in this repository.").font(.caption).foregroundStyle(.secondary)
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 8)], spacing: 8) {
        ForEach(rows, id: \.projectRowID) { row in
          projectHarnessCard(row)
        }
      }
    }
  }

  private func projectHarnessCard(_ row: [String: Any]) -> some View {
    let id = string(row, "id")
    let basedOn = string(row, "based_on_name", string(row, "based_on"))
    let note = projectHarnessNote(row)
    let status = [basedOn.isEmpty ? "" : "Based on " + basedOn, note].filter { !$0.isEmpty }
    return nativeButton("connect.project." + id, action: { useHarness(id) }, padded: false,
      title: string(row, "name", id)) {
      ConnectionCardLabel(title: string(row, "name", id), subtitle: string(row, "description"),
        status: status.joined(separator: " · ")) {
        HarnessBadge(id: id)
      }.modifier(ConnectionCardSurface())
    }
    .disabled(row["available"] as? Bool == false || app.connectionPickerDisabled)
    .help(string(row, "issue").isEmpty ? string(row, "path") : string(row, "issue"))
  }

  /// A short note when choosing this harness cannot keep the current model.
  private func projectHarnessNote(_ row: [String: Any]) -> String {
    let id = string(row, "id")
    if row["available"] as? Bool == false { return string(row, "issue", "Unavailable") }
    if id == app.harness && !app.connectionDisconnected { return "In use" }
    if !switchingHarness || app.harnessFitsCurrentRoute(id) { return "" }
    return "Needs a different model"
  }

  @ViewBuilder private func moreHarnessSection(_ rows: [[String: Any]]) -> some View {
    let showLinks = search.isEmpty
    if !rows.isEmpty || showLinks {
      harnessSectionTitle("Agents and other harnesses")
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 8)], spacing: 8) {
        ForEach(rows, id: \.projectRowID) { row in
          choice(row) { activate(row) }
        }
        if showLinks {
          choice(["id": "harness-more-acp", "name": "ACP agents",
            "description": "Coding agents on this Mac that keep their own harness, model and sign-in."]) { push("acp") }
          choice(["id": "harness-more-open", "name": "Open harnesses",
            "description": "Open-source harnesses with your API key or a local model."]) { push("menu:open-harnesses") }
          choice(["id": "harness-more-closed", "name": "Closed harnesses",
            "description": "Proprietary harnesses with your vendor API key or local endpoint."]) { push("menu:closed-harnesses") }
          choice(["id": "harness-more-language", "name": "By language",
            "description": "Browse harnesses by implementation language (Rust, Python, TypeScript, Go)."]) { push("menu:by-language") }
        }
      }
    }
  }

  /// When switching, keep the current model if the harness fits it. Otherwise continue to model setup.
  private func useHarness(_ id: String) {
    let same = id == app.harness && !app.connectionDisconnected
    guard switchingHarness, same || app.harnessFitsCurrentRoute(id) else {
      selectHarness(id)
      return
    }
    let accept: @MainActor () -> Void = {
      if same { app.chooseThreadGuest(nil) }
      else { app.switchHarnessKeepingModel(id) }
    }
    harnessSetup = HarnessSetupRequest(id, in: app, onUseMac: accept)
    if harnessSetup == nil {
      accept()
      dismiss()
    }
  }

  private var catalogTitle: String {
    switch page {
    case "menu:root": "Choose a connection"
    case "menu:harness", "harnesses": "Choose a harness"
    case "menu:models", "menu:key-models":
      if let selected = app.harnesses.first(where: { string($0, "id") == pendingHarness }),
         !string(selected, "name").isEmpty {
        "Choose a model source for " + string(selected, "name")
      } else {
        "Choose a model source"
      }
    case "menu:vendors": "Choose an agent"
    case "acp", "acp-clients": "Choose an ACP agent"
    default: title
    }
  }

  private var catalogSearchScope: String {
    switch page {
    case "menu:harness", "harnesses": "harnesses"
    case "menu:models", "menu:key-models": "model sources"
    case "menu:protocols": "protocols"
    case "menu:vendors": "agents"
    default: "connections"
    }
  }

  private var connectionHome: some View {
    ConnectionHome(menu: menu, machines: guestMachines, open: push, openCLI: showDetail,
      openMachine: { machine in
        preferredMachine = machine.id
        push("thread-vm")
      })
  }

  private var title: String {
    if page == "thread-vm" { return "SuperagentOS" }
    if page == "configure:wizard" { return "Harness wizard" }
    if page == "configure:rlm" { return "RLM settings" }
    if page == "configure:rlm-routing" { return "A2A routing" }
    if page == "systemone" || page.hasPrefix("systemone:") { return "SystemOne" }
    if page.hasPrefix("vendor-key:") { return "Vendor API key" }
    if isDetail { return string(selected, "name", "Connection") }
    if page == "builder" { return "Build your own harness" }
    if ["acp", "acp-clients"].contains(page) { return "ACP connections" }
    if page == "harnesses" { return "Choose an existing HarnessSpec" }
    if page == "runtimes" { return "Agent runtimes" }
    if page == "protocol:mcp" { return "Model Context Protocol (MCP)" }
    if page.hasPrefix("protocol:") {
      return page.hasSuffix("uhp") ? "Unified Harness Protocol (UHP)" : "Agent2Agent (A2A)"
    }
    if page == "source:local" { return "Local model" }
    if page == "source:key" || directKeyProvider != nil { return "API key" }
    if page == "source:studio" { return "Alibaba Model Studio" }
    if page == "source:token-plan" { return "Alibaba Token Plan" }
    return string(menu, "title", "Connect")
  }
  private var subtitle: String {
    if page == "menu:protocols" { return "Choose a protocol for agents or tools." }
    if switchingHarness && page == "menu:harness" {
      return "Applies from your next message. A harness that fits your current model keeps it."
    }
    if page == "configure:wizard" { return "Harness wizard" }
    if page == "configure:rlm" { return "RLM settings" }
    if page == "configure:rlm-routing" { return "A2A routing" }
    if page == "systemone" || page.hasPrefix("systemone:") { return "SystemOne" }
    if page.hasPrefix("vendor-key:") { return "Vendor API key" }
    if isDetail { return string(selected, "description") }
    if ["acp", "acp-clients"].contains(page) {
      return "Choose a local coding agent. It keeps its own harness, model and sign-in."
    }
    if page == "harnesses" { return "Choose the harness first. Connect its model next." }
    if app.connectionReturnSection == "Factory Studio" && (page == "menu:models" || page == "menu:key-models") {
      return "Factory Studio does not need a local model to get started."
    }
    if page == "runtimes" {
      return "Explore all registered agent runtimes and harness backends. Each entry shows its setup status and supported selection path."
    }
    return string(menu, "subtitle")
  }
  private func showDetail(_ row: [String: Any]) {
    let id = "leaf:" + UUID().uuidString
    var enriched = row
    if let route = row["route"] as? [String: Any] {
      if let install = route["install"] { enriched["install"] = install }
    }
    details[id] = enriched
    push(id)
  }
  private func push(_ destination: String) {
    if destination == "menu:cli" { cliBrowsing = .init() }
    failure = ""
    loading = false
    search = ""
    path.append(destination)
    menu = menuCache[destination] ?? [:]
  }
  private func back() {
    if page == "thread-vm" { preferredMachine = "" }
    if path.count > 1 {
      path.removeLast()
      menu = menuCache[page] ?? [:]
      loading = false
      search = ""
      failure = ""
    }
  }
  private func refreshCLIs() async {
    let project = app.projectID
    loading = true
    do {
      await loadMenu()
      guard page == "menu:cli", project == app.projectID else { return }
      try await app.refreshDefinitions()
    } catch {
      guard page == "menu:cli", project == app.projectID else { return }
      loading = false
      failure = error.localizedDescription
    }
  }
  private func loadMenu() async {
    if ["acp", "acp-clients"].contains(page) {
      registry = (try? await app.engine.call("connect.acp.registry.status")) as? [String: Any] ?? [:]
      return
    }
    if page == "runtimes" {
      do {
        runtimes = try await app.engine.call("connect.runtimes") as? [[String: Any]] ?? []
        if let managed = try? await app.engine.call("runtimes.status") as? [String: Any] {
          managedRuntimes = managed["runtimes"] as? [[String: Any]] ?? []
        }
      } catch { failure = error.localizedDescription }
      return
    }
    guard page.hasPrefix("menu:"), !app.projectID.isEmpty else { return }
    let target = page
    let project = app.projectID
    // Recheck executables after returning from setup. Keep the catalog visible during the scan.
    if target != "menu:cli", let cached = menuCache[target] {
      menu = cached
      loading = false
      return
    }
    loading = true
    if target != "menu:cli" { menu = [:] }
    failure = ""
    do {
      let result =
        try await app.engine.call(
          "connect.menu", ["project": app.projectID, "menu": String(target.dropFirst(5))])
        as? [String: Any] ?? [:]
      guard !result.isEmpty else { throw EngineError(message: "Couldn’t load connection options.") }
      let machines = target == "menu:root" ? await app.discoverThreadMachines() : []
      guard page == target, project == app.projectID, !Task.isCancelled else { return }
      if target == "menu:root" { guestMachines = machines.filter { $0.power == "running" } }
      menuCache[target] = result
      if target == "menu:cli" { menuCache["menu:root"]?["cli_rows"] = result["rows"] }
      if target == "menu:cli", !preferredCLI.isEmpty {
        defer { preferredCLI = "" }
        if let cli = (result["rows"] as? [[String: Any]])?.first(where: { string($0, "id") == preferredCLI }) {
          showDetail(cli)
          return
        }
      }
      // A refresh can move an existing button between sections. Replace it in one frame.
      let animate = animatedInterface && !reduceMotion && menu.isEmpty
      withAnimation(animate ? .easeOut(duration: 0.20) : nil) {
        menu = result
        loading = false
      }
    } catch { if page == target { failure = error.localizedDescription } }
    if page == target { loading = false }
  }
  private func choice(_ row: [String: Any], action: @escaping () -> Void) -> some View {
    let id = row.projectRowID
    let route = row["route"] as? [String: Any] ?? [:]
    let isCLI = string(row, "menu") == "cli"
    let cli = isCLI ? CodingCLI(row) : nil
    let description = cli.map {
      $0.signedIn ? "Signed in" : $0.installed ? "Installed on this Mac" : "View installation and sign-in steps"
    } ?? string(row, "description")
    let nativeID = page == "menu:root" && !string(row, "destination").isEmpty
      ? "connect." + id : "connect.row." + id
    return nativeButton(nativeID, action: action, padded: false, title: string(row, "name")) {
      ConnectionCardLabel(title: string(row, "name"), subtitle: description) {
        if page == "harnesses" {
          HarnessBadge(id: id)
        } else if ["menu:harness", "menu:rlm-options"].contains(page), !string(row, "runtime").isEmpty {
          HarnessBadge(id: string(row, "runtime"))
        } else if !route.isEmpty {
          HarnessIcon(identity: HarnessIdentity(route), size: 30, framed: !isCLI)
        } else {
          Image(systemName: string(row, "symbol", connectionSymbol(id))).font(.title2).foregroundStyle(Brand.gradient).frame(width: 30)
        }
      }
      .frame(minHeight: ["menu:harness", "menu:models", "menu:key-models"].contains(page) ? 86 : nil)
      .modifier(ConnectionCardSurface(outlined: !isCLI))
      .modifier(SignedInCLIOutline(signedIn: cli?.signedIn == true))
    }
  }
  private func connectionSymbol(_ id: String) -> String {
    switch id {
    case "subscriptions", "plan": "person.crop.circle"
    case "acp", "protocols", "harness-more-acp", "protocol-acp": "link"
    case "protocol-mcp": "wrench.and.screwdriver"
    case "protocol-a2a": "network"
    case "harness-more-open": "shippingbox"
    case "harness-more-closed": "lock"
    case "harness-more-language": "chevron.left.forwardslash.chevron.right"
    case "harness-repo": "folder"
    case "byok": "key.fill"
    case "local": "desktopcomputer"
    case "build": "hammer"
    default: "arrow.triangle.branch"
    }
  }
  private func selectHarness(_ id: String) {
    // Choosing a Mac harness clears the active VM. Wait for explicit confirmation.
    let accept: @MainActor () -> Void = {
      pendingHarness = id
      app.chooseHarness(id)
      if id == "rlm" { app.interactionMode = "code" }
      push("menu:models")
    }
    harnessSetup = HarnessSetupRequest(id, in: app, onUseMac: accept)
    if harnessSetup == nil { accept() }
  }
  private var agentRows: some View {
    ACPAgentCatalogView(registry: registry, search: $search,
      refreshRegistry: { authentication = ["action": "registry-refresh"] },
      addCustom: { customEditing = [:]; push("custom-acp") },
      open: { row in
        showDetail(["name": string(row, "name"), "description": string(row, "description"), "route": row])
      }, initialTab: page == "acp-clients" ? "clients" : "agents")
  }
  private func installManagedRuntime(_ id: String) {
    guard installingRuntimeID == nil else { return }
    installingRuntimeID = id
    failure = ""
    Task {
      defer { installingRuntimeID = nil }
      do {
        if let res = try await app.engine.call("runtimes.install", ["id": id]) as? [String: Any] {
          managedRuntimes = res["runtimes"] as? [[String: Any]] ?? managedRuntimes
        }
        runtimes = (try? await app.engine.call("connect.runtimes") as? [[String: Any]]) ?? runtimes
      } catch {
        failure = error.localizedDescription
      }
    }
  }

  private func removeManagedRuntime(_ id: String) {
    guard installingRuntimeID == nil else { return }
    installingRuntimeID = id
    failure = ""
    Task {
      defer { installingRuntimeID = nil }
      do {
        if let res = try await app.engine.call("runtimes.remove", ["id": id]) as? [String: Any] {
          managedRuntimes = res["runtimes"] as? [[String: Any]] ?? managedRuntimes
        }
        runtimes = (try? await app.engine.call("connect.runtimes") as? [[String: Any]]) ?? runtimes
      } catch {
        failure = error.localizedDescription
      }
    }
  }

  private var runtimeRows: some View {
    VStack(alignment: .leading, spacing: 14) {
      TextField("Find a runtime or harness", text: $search).controlSize(.large).textFieldStyle(.roundedBorder)
      if !managedRuntimes.isEmpty {
        VStack(alignment: .leading, spacing: 8) {
          Text("Managed SDK Runtimes (Isolated · BYOK)").font(.headline)
          Text("Installed into isolated environments under ~/.superqode/runtimes/ so they never conflict with SuperQode or your projects. Bring your own API key.")
            .font(.caption).foregroundStyle(.secondary)
          ForEach(managedRuntimes.filter { row in
            search.isEmpty || ["name", "id", "description"].map { string(row, $0) }
              .joined(separator: " ").localizedCaseInsensitiveContains(search)
          }, id: \.projectRowID) { row in
            let rid = string(row, "id")
            let installed = row["installed"] as? Bool == true
            let isWorking = installingRuntimeID == rid
            let managedDir = string(row, "managed_dir")
            let isManagedInstall = installed && string(row, "python").hasPrefix(managedDir)
            HStack(alignment: .center, spacing: 12) {
              VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                  Text(string(row, "name", rid)).font(.headline)
                  Label(installed ? "Ready" : "Needs install", systemImage: installed ? "checkmark.circle.fill" : "arrow.down.circle")
                    .font(.caption.weight(.medium))
                    .foregroundStyle(installed ? .green : .orange)
                }
                Text(string(row, "description")).font(.caption).foregroundStyle(.secondary)
              }
              Spacer(minLength: 8)
              if isWorking {
                ProgressView().controlSize(.small)
              } else if installed {
                if isManagedInstall {
                  Button("Remove") { removeManagedRuntime(rid) }
                    .buttonStyle(.bordered).controlSize(.small)
                    .disabled(installingRuntimeID != nil)
                } else {
                  Text("System Python").font(.caption).foregroundStyle(.secondary)
                }
              } else {
                Button("Install") { installManagedRuntime(rid) }
                  .buttonStyle(.borderedProminent).controlSize(.small)
                  .disabled(installingRuntimeID != nil)
              }
            }.padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
          }
        }
        Divider()
      }
      Text("\(runtimes.count) runtimes and harness backends · optional dependencies and sign-in may be required")
        .font(.caption).foregroundStyle(.secondary)
      ForEach(runtimes.filter { row in
        search.isEmpty || ["display_name", "backend", "description"].map { string(row, $0) }
          .joined(separator: " ").localizedCaseInsensitiveContains(search)
      }, id: \.runtimeRowID) { row in
        VStack(alignment: .leading, spacing: 8) {
          Text(string(row, "display_name", string(row, "backend"))).font(.headline)
          Text(string(row, "backend") + " · " + string(row, "availability", "unknown"))
            .font(.caption).foregroundStyle(.secondary)
          Text(string(row, "description")).foregroundStyle(.secondary)
          if !string(row, "install_hint").isEmpty {
            Text(string(row, "install_hint")).font(.caption).textSelection(.enabled)
          }
          if row["harness_backend"] as? Bool == true {
            if row["supports_coding"] as? Bool == true {
              Text(row["agent_runtime"] as? Bool == true ? "Direct agent runtime and HarnessSpec backend" : "HarnessSpec backend")
                .font(.caption).foregroundStyle(.secondary)
              Button("Build with this runtime…") {
                builderPreset = "core"
                builderBackend = string(row, "backend")
                push("builder")
              }
            } else {
              Text("Decision backend · evaluates structured state rather than running a coding loop.")
                .font(.caption).foregroundStyle(.secondary)
              Button("Configure SystemOne…") { push("systemone") }
            }
          } else {
            Text("Direct runtime in CLI/TUI. Native connection options vary by agent.")
              .font(.caption).foregroundStyle(.secondary)
          }
          if row["agent_runtime"] as? Bool == true {
            Text("superqode --runtime " + string(row, "backend"))
              .font(.system(.caption, design: .monospaced)).textSelection(.enabled)
          }
        }.padding(16).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
      }
      Text("Harness definitions").font(.headline)
      ForEach(app.pickerHarnesses.filter { row in
        string(row, "desktop_kind").isEmpty && (search.isEmpty ||
          ["name", "runtime", "description"].map { string(row, $0) }.joined(separator: " ").localizedCaseInsensitiveContains(search))
      }, id: \.projectRowID) { row in
        VStack(alignment: .leading, spacing: 8) {
          Text(string(row, "name")).font(.headline)
          Text(string(row, "runtime") + " · " + string(row, "description")).foregroundStyle(.secondary)
          WebSearchInUse(harnessID: string(row, "id"))
          if !string(row, "issue").isEmpty { Text(string(row, "issue")).font(.caption).textSelection(.enabled) }
          HStack {
            Button("Use runtime") { selectHarness(string(row, "id")) }
              .disabled(row["available"] as? Bool != true)
            Button("Customize harness…") { builderPreset = string(row, "id"); builderBackend = ""; push("builder") }
          }
        }.padding(16).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
      }
    }
  }
  private var leaf: some View {
    VStack(alignment: .leading, spacing: 16) {
      if let route = selected["route"] as? [String: Any], string(route, "desktop_kind") == "acp" {
        ACPSetupView(initialRoute: route, project: app.projectID, use: { verifiedRoute, metadata in
          app.chooseConnection(verifiedRoute, verified: metadata)
          dismiss()
        }, edit: { customEditing = route; push("custom-acp") },
          setupGuidance: string(selected, "setup_guidance"), showsIdentity: string(selected, "menu") != "cli")
      } else if page.hasPrefix("acp-detail:") {
        Text("This agent is no longer in the current project’s catalog.")
        Button("Back to ACP agents", action: back)
      } else {
        if let requirements = selected["requirements"] as? [[String: Any]], !requirements.isEmpty {
          ConnectionRequirementsView(requirements: requirements)
          Button("Check installation again", systemImage: "arrow.clockwise") { Task { await recheckPrerequisites() } }
            .disabled(loading || app.busy || app.anyActive)
        }
        if let login = selected["login"] as? [String: Any] {
          Button(login["interactive"] as? Bool == true ? "Configure in Terminal…" : "Sign in to " + string(login, "label"),
                 systemImage: "person.badge.key") {
            terminalError = ""
            loginNotice = "Starting sign-in. Follow the instructions in the sign-in window."
            if login["interactive"] as? Bool == true {
              terminalLogin = login["command"] as? [String] ?? []
            } else {
              authentication = ["action": "subscription", "vendor": string(login, "id")]
            }
          }.disabled(login["available"] as? Bool != true || loading || app.busy || app.anyActive)
          if !terminalError.isEmpty { Text(terminalError).foregroundStyle(.orange) }
          if !loginNotice.isEmpty { Text(loginNotice).font(.callout).textSelection(.enabled) }
          if string(selected, "id") == "codex-sdk" {
            Text("Codex SDK signs in through the installed Codex CLI. If SDK setup is unavailable, choose Codex CLI from Coding agent CLIs to use the same account without the optional SDK.")
              .font(.caption).foregroundStyle(.secondary)
          }
        }
        if let initialRoute = selected["route"] as? [String: Any] {
          let route = string(selected, "menu") == "cli" ? initialRoute :
            (app.harnesses.first { string($0, "id") == string(initialRoute, "id") } ?? initialRoute)
          Text(string(selected, "setup_guidance", "The agent uses its own credentials and model configuration."))
            .foregroundStyle(.secondary)
          if !string(route, "subscription_vendor").isEmpty {
            Text("SuperQode ignores known API key overrides for this account route. The vendor determines model access and billing.")
              .font(.caption).foregroundStyle(.secondary)
          }
          if route["available"] as? Bool != true {
            Text(
              string(route, "issue", "Install and sign in to this agent in Terminal, then reconnect.")
            ).textSelection(.enabled)
          }
          let useEnabled = route["available"] as? Bool == true && selected["setup_ready"] as? Bool != false && !loading && !app.busy && !app.anyActive
          nativeButton("connect.use", action: {
            app.chooseConnection(route)
            dismiss()
          }, highlighted: useEnabled) {
            Label("Use this connection", systemImage: "checkmark.circle.fill")
          }
            .disabled(!useEnabled)
        } else {
          let issue = string(selected, "issue")
          Text(
            issue.isEmpty
              ? "This catalog entry does not expose an executable connection. Review its setup notes or choose another connection."
              : issue
          ).textSelection(.enabled)
          if !string(selected, "setup_note").isEmpty {
            Text(string(selected, "setup_note")).font(.caption).foregroundStyle(.secondary)
          }
          if string(selected, "connector") == "plan-guidance" {
            Text(
              "This model subscription integration is experimental and unavailable in the terminal too. Use a vendor subscription agent from Existing harnesses → Subscriptions instead."
            ).font(.callout).foregroundStyle(.secondary)
            if string(selected, "id") == "plan-alibaba-models" {
              Text("Alibaba Token Plan is available with your sk-sp- key.")
                .font(.callout).foregroundStyle(.secondary)
              Button("Open Token Plan") { push("source:token-plan") }
                .accessibilityIdentifier("connect.tokenPlan")
            }
            Button("Browse subscription agents") { push("menu:vendors") }
          }
          Button("Choose an existing HarnessSpec") { push("harnesses") }
        }
        if let plan = connectionInstallPlan(selected, routes: app.harnesses) {
          Divider().padding(.top, 8)
          Label("Installation required", systemImage: "arrow.down.circle").font(.headline)
          Text("Install this agent on your Mac, then use the connection above.")
            .font(.callout).foregroundStyle(.secondary)
          CodeBlock(text: string(plan, "command")).frame(height: 70)
          if let requirements = plan["requirements"] as? [[String: Any]], !requirements.isEmpty {
            ConnectionRequirementsView(requirements: requirements)
          }
          Button("Install this agent…") {
            if app.confirm(
              "Install this coding agent?",
              "Run the reviewed package-manager command on this Mac:\n" + string(plan, "command"),
              button: "Install")
            {
              authentication = [
                "action": "install", "project": app.projectID, "reference": string(plan, "reference"),
              ]
            }
          }.disabled((plan["requirements"] as? [[String: Any]] ?? []).contains(where: { $0["installed"] as? Bool != true }) || loading || app.busy || app.anyActive)
        }
      }
    }
  }
  private func recheckPrerequisites() async {
    let identity = page
    let project = app.projectID
    let reference = string(selected, "id")
    loading = true
    defer { loading = false }
    do {
      let refreshed = try await app.engine.call("connect.menu", ["project": project, "menu": string(selected, "menu", "vendors")]) as? [String: Any] ?? [:]
      try await app.refreshDefinitions()
      guard page == identity, app.projectID == project else { return }
      if let row = (refreshed["rows"] as? [[String: Any]])?.first(where: { string($0, "id") == reference }) {
        details[identity] = row
      }
      menuCache = [:]; failure = ""
    } catch { if page == identity { failure = error.localizedDescription } }
  }
  private func activate(_ row: [String: Any]) {
    if page == "menu:root", let destination = row["destination"] as? String {
      push(destination)
      return
    }
    if let vendor = row["vendor_key"] as? [String: Any], string(row, "harness_ref").isEmpty,
      row["attachment"] == nil
    {
      push("vendor-key:" + string(vendor, "entry_id"))
      return
    }
    let next = string(row, "next")
    if !next.isEmpty {
      push("menu:" + next)
      return
    }
    switch string(row, "connector") {
    case "systemone":
      let choice = string(row, "id")
      push(choice == "systemone-google" ? "systemone:google" : choice == "systemone-openai" ? "systemone:openai" : "systemone")
    case "acp-picker": push("acp")
    case "mcp-picker": push("protocol:mcp")
    case "a2a-picker": push("protocol:a2a")
    case "uhp-picker": push("protocol:uhp")
    case "harness-use":
      useHarness(string(row, "runtime"))
    case "local": push("source:local")
    case "byok":
      if string(row, "id") == "plan-alibaba-models"
        || string(row, "provider") == "alibaba-token-plan"
      {
        push("source:token-plan")
      } else {
        push("source:key")
      }
    case "harness-catalog", "harness-picker": push("harnesses")
    case "harness-wizard": push("configure:wizard")
    case "rlm-settings": push("configure:rlm")
    case "rlm-routing": push("configure:rlm-routing")
    case "harness-import", "harness-preset", "harness-blank": push("builder")
    case "key-harness", "vendor-key", "harness-account":
      if !string(row, "harness_ref").isEmpty {
        pendingHarness = string(row, "harness_ref")
        app.chooseHarness(pendingHarness)
        push("menu:key-models")
      } else if let attachment = row["attachment"] as? [String: Any] {
        let id = string(attachment, "id")
        pendingHarness = id
        if !app.harnesses.contains(where: { string($0, "id") == id }) {
          app.harnesses.append(attachment)
        }
        app.chooseHarness(id)
        app.model = ""
        push("menu:key-models")
      } else {
        showDetail(row)
      }
    default:
      showDetail(row)
    }
  }
}

struct ProtocolConnectionView: View {
  @EnvironmentObject var app: Workspace
  let kind: String
  let select: ([String: Any]) -> Void
  @State private var url = ""
  @State private var token = ""
  @State private var headers = ""
  @State private var cert = ""
  @State private var key = ""
  @State private var discovery: [String: Any] = [:]
  @State private var oauth = false
  @State private var clientID = ""
  @State private var clientSecret = ""
  @State private var authorization: [String: Any]?
  @State private var busy = false
  @State private var failure = ""
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        PageTitle(
          eyebrow: kind.uppercased(), title: "Connect directly to your server",
          subtitle:
            "The remote agent owns its workspace, model, tools and permissions. This does not upload your local project. Only the task you send goes to this server."
        )
        Text(
          "Responses stream when supported. Continue session reuses the remote conversation. Cancellation waits for acknowledgement from the server."
        ).font(.caption).foregroundStyle(.secondary)
        TextField("https://your-server", text: $url).controlSize(.large).textFieldStyle(.roundedBorder).disabled(busy)
        SecureField("Bearer token (optional, this app session only)", text: $token).controlSize(.large).textFieldStyle(
          .roundedBorder
        ).disabled(busy)
        if kind == "a2a" {
          Toggle("Sign in with OAuth in your browser", isOn: $oauth).disabled(busy)
          if oauth {
            TextField(
              "OAuth client ID (optional if dynamic registration is supported)", text: $clientID
            ).controlSize(.large).textFieldStyle(.roundedBorder)
            SecureField("OAuth client secret (optional)", text: $clientSecret).controlSize(.large).textFieldStyle(
              .roundedBorder)
            Text(
              "OAuth uses the existing local SuperQode credential store. Browser sign-in never goes through a SuperQode cloud relay."
            ).font(.caption).foregroundStyle(.secondary)
          }
          DisclosureGroup("Additional authentication") {
            VStack(spacing: 12) {
              SecureField("Headers: X-API-Key:value; Authorization:Basic …", text: $headers).controlSize(.large)
                .textFieldStyle(.roundedBorder)
              TextField("Client certificate PEM path (optional)", text: $cert).controlSize(.large).textFieldStyle(
                .roundedBorder)
              TextField("Client private key PEM path (optional)", text: $key).controlSize(.large).textFieldStyle(
                .roundedBorder)
              Text(
                "Use a provider-issued bearer token, API key, Basic authentication headers or a client certificate. OAuth can obtain and refresh a token through the browser."
              ).font(.caption).foregroundStyle(.secondary)
            }.padding(.top, 10)
          }.disabled(busy)
        }
        Button(busy ? "Discovering…" : (kind == "uhp" ? "Discover harnesses" : "Read Agent Card")) {
          discover()
        }
        .buttonStyle(BrandButtonStyle()).disabled(busy || url.isEmpty)
        if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
        if !discovery.isEmpty {
          Text(string(discovery, "name")).font(.title2)
          Text("Discovered at " + string(discovery, "url")).font(.caption).foregroundStyle(
            .secondary)
          if kind == "a2a" {
            ForEach(discovery["items"] as? [[String: Any]] ?? [], id: \.projectRowID) { item in
              VStack(alignment: .leading, spacing: 6) {
                Text(string(item, "name")).font(.headline)
                Text(string(item, "description")).font(.caption)
              }.padding(14).brandSurface()
            }
            Button("Use this agent") { use("") }.buttonStyle(BrandButtonStyle()).disabled(busy)
          } else {
            ForEach(discovery["items"] as? [[String: Any]] ?? [], id: \.projectRowID) { item in
              HStack {
                Text(string(item, "name", string(item, "id")))
                Spacer()
                Button("Use harness") { use(string(item, "id")) }.buttonStyle(BrandButtonStyle())
                  .disabled(busy)
              }.padding(14).brandSurface()
            }
          }
        }
      }.padding(28).frame(maxWidth: .infinity, alignment: .topLeading)
    }.defaultScrollAnchor(.top)
      .onAppear { url = UserDefaults.standard.string(forKey: "nativeProtocolURL:" + kind) ?? "" }
      .onChange(of: url) { _, _ in discovery = [:] }
      .onChange(of: token) { _, _ in discovery = [:] }
      .onChange(of: headers) { _, _ in discovery = [:] }
      .onChange(of: cert) { _, _ in discovery = [:] }
      .onChange(of: key) { _, _ in discovery = [:] }
      .centeredDialog(
        isPresented: Binding(
          get: { authorization != nil }, set: { if !$0 { authorization = nil } }),
        title: "Authorization"
      ) {
        if let request = authorization {
          AuthenticationProgressView(request: request) { result in
            discovery = result
            authorization = nil
          }
        }
      }
  }
  private func discover() {
    failure = ""
    discovery = [:]
    if oauth && kind == "a2a" {
      authorization = [
        "action": "oauth", "project": app.projectID, "protocol": kind, "url": url, "token": token,
        "headers": headers, "cert": cert, "key": key, "oauth": true, "client_id": clientID,
        "client_secret": clientSecret,
      ]
      return
    }
    busy = true
    Task {
      defer { busy = false }
      do {
        discovery =
          try await app.engine.call(
            "connect.protocol",
            [
              "project": app.projectID, "protocol": kind, "url": url, "token": token,
              "headers": headers, "cert": cert, "key": key,
            ]) as? [String: Any] ?? [:]
      } catch { failure = error.localizedDescription }
    }
  }
  private func use(_ harness: String) {
    busy = true
    Task {
      defer { busy = false }
      do {
        let route =
          try await app.engine.call(
            "connect.protocol.select",
            [
              "project": app.projectID, "connection": string(discovery, "connection"),
              "harness": harness,
            ]) as? [String: Any] ?? [:]
        UserDefaults.standard.set(url, forKey: "nativeProtocolURL:" + kind)
        select(route)
      } catch { failure = error.localizedDescription }
    }
  }
}

struct HarnessBuilderView: View {
  @EnvironmentObject var app: Workspace
  let select: (String) -> Void
  @State private var name = "my-harness"
  @State private var preset = "core"
  @State private var yaml = ""
  @State private var message = ""
  @State private var busy = false
  let initialBackend: String
  init(initialPreset: String = "core", initialBackend: String = "", select: @escaping (String) -> Void) {
    self.select = select
    self.initialBackend = initialBackend
    _preset = State(initialValue: initialPreset)
  }
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        PageTitle(
          eyebrow: "Repository-owned HarnessSpec", title: "Make the coding loop yours",
          subtitle:
            "Start with an existing harness or import a definition. Review its tools and execution policy before saving a new project harness. No run starts when you save."
        )
        TextField("New harness name", text: $name).controlSize(.large).textFieldStyle(.roundedBorder)
        if !initialBackend.isEmpty {
          Text("Runtime: " + initialBackend + ". Review runtime configuration and provider requirements in the definition below.")
            .font(.callout).foregroundStyle(.secondary)
        }
        HStack {
          Picker("Start from", selection: $preset) {
            ForEach(app.pickerHarnesses.filter { string($0, "desktop_kind").isEmpty }, id: \.projectRowID)
            { row in Text(string(row, "name")).tag(string(row, "id")) }
          }
          Button("Load preset") { loadPreset() }.disabled(busy)
          Button("Import YAML…") { importYAML() }.disabled(busy)
        }
        TextEditor(text: $yaml).font(.system(size: 12, design: .monospaced))
          .scrollContentBackground(.hidden).padding(12).frame(height: 320).brandSurface()
        Text(
          "Saved under .superqode/harnesses. Existing definitions are never overwritten. The model is selected after this step."
        ).font(.caption).foregroundStyle(.secondary)
        if !message.isEmpty { Text(message).foregroundStyle(.orange).textSelection(.enabled) }
        Button("Save harness and choose model") { save() }.buttonStyle(BrandButtonStyle()).disabled(
          busy || yaml.isEmpty || name.isEmpty)
      }.padding(28).frame(maxWidth: .infinity, alignment: .topLeading)
    }.defaultScrollAnchor(.top).task { if yaml.isEmpty { loadPreset() } }
  }
  private func loadPreset() {
    busy = true
    message = ""
    Task {
      defer { busy = false }
      do {
        let result =
          try await app.engine.call(
            "connect.harness.draft", ["project": app.projectID, "harness": preset, "backend": initialBackend])
          as? [String: Any] ?? [:]
        yaml = string(result, "yaml")
      } catch { message = error.localizedDescription }
    }
  }
  private func importYAML() {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = false
    if panel.runModal() == .OK, let url = panel.url {
      do {
        let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
        guard (attributes[.size] as? NSNumber)?.intValue ?? 0 <= 250_000 else {
          message = "Choose a definition smaller than 250 KB."
          return
        }
        yaml = try String(contentsOf: url, encoding: .utf8)
      } catch { message = error.localizedDescription }
    }
  }
  private func save() {
    busy = true
    message = ""
    Task {
      defer { busy = false }
      do {
        let result =
          try await app.engine.call(
            "connect.harness.save", ["project": app.projectID, "name": name, "yaml": yaml])
          as? [String: Any] ?? [:]
        let definitions =
          try await app.engine.call("harnesses.list", ["project": app.projectID])
          as? [[String: Any]] ?? []
        let routes = app.harnesses.filter { !string($0, "desktop_kind").isEmpty }
        app.harnesses = definitions + routes
        select(string(result, "id"))
      } catch { message = error.localizedDescription }
    }
  }
}

extension Dictionary where Key == String, Value == Any {
  var runtimeRowID: String { string(self, "backend") }
}
