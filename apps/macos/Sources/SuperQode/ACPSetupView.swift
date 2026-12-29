import AppKit
import SwiftUI

func verifiedACPConnection(route: [String: Any], metadata: [String: Any], policy: ACPProtocolPolicy? = nil,
  project: String? = nil) -> Bool {
  let digest = string(route, "digest")
  return route["available"] as? Bool == true && !digest.isEmpty && metadata["connected"] as? Bool == true
    && string(metadata, "last_check_error").isEmpty && string(metadata, "route_digest") == digest
    && (policy == nil || string(metadata, "protocol_policy") == policy?.rawValue)
    && (project == nil || string(metadata, "project_id") == project)
}

/// Detect when the selected ACP connection is already active and healthy in the
/// current workspace, so the user does not have to re-run Check connection just
/// to confirm or keep using it.
func acpConnectionAlreadyActive(
  route: [String: Any],
  metadata: [String: Any],
  policy: ACPProtocolPolicy,
  project: String,
  activeHarness: String,
  disconnected: Bool,
  routeStatus: [String: Any],
  activeProject: String
) -> Bool {
  let id = string(route, "id")
  guard route["available"] as? Bool == true,
    !id.isEmpty,
    !disconnected,
    activeHarness == id,
    activeProject == project,
    string(metadata, "last_check_error").isEmpty
  else { return false }
  let state = string(routeStatus, "state")
  if ["check-required", "connection-failed", "authentication-required", "check-cancelled"].contains(state) {
    return false
  }
  if routeStatus["ready"] as? Bool == false { return false }
  let recordedPolicy = string(metadata, "protocol_policy")
  if !recordedPolicy.isEmpty && recordedPolicy != policy.rawValue { return false }
  let recordedDigest = string(metadata, "route_digest")
  let digest = string(route, "digest")
  if !recordedDigest.isEmpty && !digest.isEmpty && recordedDigest != digest { return false }
  return state == "connected" || metadata["connected"] as? Bool == true
}

func canUseACPConnection(
  route: [String: Any],
  metadata: [String: Any],
  policy: ACPProtocolPolicy,
  project: String,
  activeHarness: String,
  disconnected: Bool,
  routeStatus: [String: Any],
  activeProject: String
) -> Bool {
  verifiedACPConnection(route: route, metadata: metadata, policy: policy, project: project)
    || acpConnectionAlreadyActive(
      route: route,
      metadata: metadata,
      policy: policy,
      project: project,
      activeHarness: activeHarness,
      disconnected: disconnected,
      routeStatus: routeStatus,
      activeProject: activeProject
    )
}

struct ACPSetupView: View {
  @EnvironmentObject var app: Workspace
  let initialRoute: [String: Any]
  let project: String
  let use: ([String: Any], [String: Any]) -> Void
  var edit: () -> Void = {}
  var setupGuidance = ""
  var showsIdentity = true
  @State private var metadata: [String: Any] = [:]
  @State private var install: [String: Any] = [:]
  @State private var knownLogin: [String: Any] = [:]
  @State private var operation: [String: Any]?
  @State private var operationResult: [String: Any]?
  @State private var terminalPlan: [String: Any]?
  @State private var pendingTerminal: [String: Any]?
  @State private var recheck = false
  @State private var reviewingVersion = false
  @State private var installFailure = ""
  @State private var failure = ""
  private var route: [String: Any] {
    app.harnesses.first { string($0, "id") == string(initialRoute, "id") } ?? initialRoute
  }
  private var identity: String { string(route, "id") }
  private var policy: ACPProtocolPolicy { app.acpPolicy(for: identity, project: project) }
  private var ready: Bool { verifiedACPConnection(route: route, metadata: metadata, policy: policy, project: project) }
  private var alreadyActive: Bool {
    acpConnectionAlreadyActive(
      route: route,
      metadata: metadata,
      policy: policy,
      project: project,
      activeHarness: app.harness,
      disconnected: app.connectionDisconnected,
      routeStatus: app.routeStatus,
      activeProject: app.projectID
    )
  }
  private var canUseConnection: Bool { ready || alreadyActive }
  private var credentialGuidance: String {
    if !setupGuidance.isEmpty { return setupGuidance }
    if string(route, "agent_id") == "pydantic-coder" {
      return "Uses your OpenAI, Anthropic or Google API key configured in SuperQode, or your existing environment. Choose a model in Agent controls after connecting. Writes, commands and MCP tools ask for permission."
    }
    if string(route, "agent_id") == "amp" {
      return "Uses your Amp CLI sign-in. Run amp login in Terminal if needed."
    }
    if !string(knownLogin, "instructions").isEmpty { return "Configure your provider or plan in the agent’s Terminal setup." }
    return "The agent uses its own sign-in or model credentials."
  }
  private var vendorSetupTitle: String {
    if string(knownLogin, "purpose") == "configure" { return string(knownLogin, "name") + "…" }
    if string(knownLogin, "vendor") == "qwen-code" { return "Configure Qwen Code…" }
    if knownLogin["interactive"] as? Bool == true { return "Configure in Terminal…" }
    return "Sign in to " + string(knownLogin, "name")
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      if showsIdentity {
        HStack(spacing: 12) {
          HarnessIcon(identity: HarnessIdentity(route), size: 44)
          VStack(alignment: .leading, spacing: 3) {
            Text(string(route, "name")).font(.headline)
            Text("Runs over ACP").font(.caption).foregroundStyle(.secondary)
          }
        }
      }
      Text(credentialGuidance).font(.callout).foregroundStyle(.secondary)
      ACPProtocolPicker(reference: identity, project: project)
        .disabled(operation != nil)
      if ready {
        ACPProtocolStatusView(status: ACPProtocolStatus(metadata["initialization"] as? [String: Any] ?? [:]))
      }
      if !string(route, "registry_source").isEmpty {
        Text(string(route, "registry_source") + (string(route, "registry_version").isEmpty ? "" : " · " + string(route, "registry_version")))
          .font(.caption).foregroundStyle(.secondary)
      }
      HStack(spacing: 7) {
        Image(systemName: "terminal").foregroundStyle(Brand.gradient)
        Text("Launch command").font(.headline)
      }
      Text(string(route, "command")).font(.system(.callout, design: .monospaced)).textSelection(.enabled)
      if let toolchain = route["toolchain"] as? [String: Any] {
        Text("SuperQode " + string(toolchain, "language") + " " + string(toolchain, "version"))
          .font(.caption).foregroundStyle(.secondary)
      }
      if let url = URL(string: string(route, "website")), url.scheme == "https", url.user == nil, url.password == nil {
        Link("Vendor setup documentation", destination: url)
      }
      if route["available"] as? Bool != true {
        Text(string(route, "issue", "Install the agent before connecting.")).foregroundStyle(.secondary)
        Button("Check installation again") {
          Task {
            do { try await app.refreshDefinitions(); await loadInstall() }
            catch { failure = error.localizedDescription }
          }
        }.disabled(app.busy || app.anyActive)
      }
      if route["custom"] as? Bool == true { Button("Edit configuration…", action: edit) }
      if !install.isEmpty && route["available"] as? Bool != true {
        installReview
      } else if !install.isEmpty {
        DisclosureGroup("Manage installation") { installReview }
      } else if reviewingVersion {
        ProgressView("Checking install options…")
      } else if !installFailure.isEmpty && route["available"] as? Bool != true {
        Text(installFailure).font(.callout).foregroundStyle(.secondary).textSelection(.enabled)
      }
      if install.isEmpty && !string(route, "setup_note").isEmpty {
        DisclosureGroup("Vendor setup instructions") {
          Text(string(route, "setup_note")).font(.callout).textSelection(.enabled).padding(.top, 8)
        }
      }
      let available = route["available"] as? Bool == true
      let checkDisabled = !available || app.hasActiveWork(project: project) || app.busy
      let useDisabled = !available || !canUseConnection || app.active || app.busy || app.projectID != project
      VStack(alignment: .leading, spacing: 12) {
        if canUseConnection {
          HStack(spacing: 8) {
            Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
            VStack(alignment: .leading, spacing: 2) {
              Text(alreadyActive && !ready
                ? "Active connection detected"
                : (string(route, "agent_id") == "amp" ? "Adapter ready" : "ACP session ready"))
                .font(.callout.weight(.semibold))
              Text(alreadyActive && !ready
                ? "This connection is already active in this project. You can use it right away or check it again."
                : "Verified and ready to use. Account and model access are confirmed when you send a task.")
                .font(.caption).foregroundStyle(.secondary)
            }
          }
        } else if available {
          HStack(alignment: .top, spacing: 8) {
            Image(systemName: "bolt.horizontal.circle.fill").foregroundStyle(Brand.orange).font(.body)
            VStack(alignment: .leading, spacing: 3) {
              Text("Step 1: Check connection before using").font(.callout.weight(.semibold))
              Text("Press Check connection to verify this agent can start a session. Once verified, Use this connection will be enabled.")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            }
          }
          if !string(metadata, "message").isEmpty {
            Label(string(metadata, "message"), systemImage: "person.crop.circle.badge.questionmark")
              .font(.callout).foregroundStyle(.secondary).textSelection(.enabled)
          }
        }
        HStack(spacing: 12) {
          if canUseConnection {
            nativeButton("connect.use", action: { use(route, metadata) }, title: "Use this connection", highlighted: !useDisabled) {
              Label("Use this connection", systemImage: "checkmark.circle.fill")
            }
            .disabled(useDisabled)
            Button("Check again") { begin("probe") }
              .disabled(checkDisabled)
              .accessibilityIdentifier("connect.acp.check")
          } else {
            Button {
              begin("probe")
            } label: {
              Label("Check connection", systemImage: "bolt.horizontal.circle")
            }
            .buttonStyle(BrandButtonStyle())
            .disabled(checkDisabled)
            .accessibilityIdentifier("connect.acp.check")
            nativeButton("connect.use", action: { use(route, metadata) }, title: "Use this connection") {
              Text("Use this connection")
            }
            .disabled(useDisabled)
            .help("Press Check connection first to verify this agent before using it.")
            if available {
              Text("Check connection first")
                .font(.caption).foregroundStyle(.secondary)
            }
          }
        }
      }
      .padding(14)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(
        canUseConnection
          ? Color.green.opacity(0.08)
          : (available ? Brand.orange.opacity(0.08) : Color.qPanel),
        in: RoundedRectangle(cornerRadius: 10)
      )
      .overlay(
        RoundedRectangle(cornerRadius: 10)
          .strokeBorder(
            canUseConnection
              ? Color.green.opacity(0.35)
              : (available ? Brand.orange.opacity(0.45) : Color.primary.opacity(0.12)),
            lineWidth: 1
          )
          .allowsHitTesting(false)
      )
      ForEach(metadata["auth_methods"] as? [[String: Any]] ?? [], id: \.projectRowID) { method in
        let manualFastAgent = string(route, "agent_id") == "fast-agent"
          && string(method, "id") == "fast-agent-ai-secrets"
        if !manualFastAgent || knownLogin.isEmpty {
          VStack(alignment: .leading, spacing: 4) {
            if !manualFastAgent && ["agent", "terminal"].contains(string(method, "type", "agent")) {
              Button(string(method, "name", "Continue with agent")) {
                begin(string(method, "type") == "terminal" ? "acp-terminal" : "acp-auth",
                  extra: ["method": string(method, "id"), "expected_digest": string(route, "digest")])
              }.disabled(route["available"] as? Bool != true || app.anyActive || app.busy)
            }
            if !string(method, "description").isEmpty {
              Text(string(method, "description")).font(.caption).foregroundStyle(.secondary)
                .textSelection(.enabled)
            }
          }
        }
      }
      if !knownLogin.isEmpty {
        Button(vendorSetupTitle) {
          if knownLogin["interactive"] as? Bool == true { terminalPlan = knownLogin }
          else { begin("subscription", extra: ["vendor": string(knownLogin, "vendor")]) }
        }.disabled(route["available"] as? Bool != true || app.anyActive || app.busy)
      }
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
    }
    .task(id: identity) { metadata = app.connectionMetadata[identity] ?? [:]; await loadInstall() }
    .onChange(of: policy) { _, _ in metadata = app.connectionMetadata[identity] ?? [:] }
    .centeredDialog(isPresented: Binding(get: { operation != nil }, set: { if !$0 { operation = nil } }), title: "Agent setup", onDismiss: {
      if let pending = pendingTerminal { pendingTerminal = nil; terminalPlan = pending }
      else if operationResult?["signed_in"] as? Bool == true { begin("probe") }
      else if operationResult == nil { failure = "Setup did not complete. Check the connection again when ready." }
    }) {
      if let request = operation {
        AuthenticationProgressView(request: request) { result in
          operationResult = result
          operation = nil
          if result["argv"] != nil { pendingTerminal = result }
          else if result["installed"] as? Bool == true {
            Task {
              do { try await app.refreshDefinitions(); await loadInstall() }
              catch { failure = "Agent installed. Could not refresh its status: " + error.localizedDescription }
            }
          } else {
            guard app.projectID == project,
              string(request, "reference") == identity,
              string(request, "protocol_policy", policy.rawValue) == policy.rawValue else { return }
            metadata = result
            if result["connected"] != nil {
              app.connectionMetadata[identity] = result
            }
          }
        }.environmentObject(app)
      }
    }
    .centeredDialog(isPresented: Binding(get: { terminalPlan != nil }, set: { if !$0 { terminalPlan = nil } }), title: "Agent terminal sign-in", onDismiss: {
      if recheck { recheck = false; begin("probe") }
    }) {
      if let plan = terminalPlan {
        ACPInteractiveSignIn(plan: plan) { recheck = true; terminalPlan = nil }.environmentObject(app)
      }
    }
  }

  private var installReview: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("Install dependencies").font(.headline)
      Text(string(install, "command")).font(.system(.callout, design: .monospaced)).textSelection(.enabled)
      if let toolchain = install["toolchain"] as? [String: Any],
        let versions = toolchain["versions"] as? [String]
      {
        Picker(string(toolchain, "language") + " version", selection: Binding(
          get: { string(toolchain, "version") },
          set: { version in Task { await loadInstallPlan(version: version) } }
        )) {
          ForEach(versions, id: \.self) { Text($0).tag($0) }
        }.disabled(reviewingVersion || app.busy || app.anyActive)
        Text(toolchainDownloadGuidance(string(toolchain, "language")))
          .font(.caption).foregroundStyle(.secondary)
      } else {
        Text("This runs the reviewed package-manager command on your Mac.")
          .font(.caption).foregroundStyle(.secondary)
      }
      if let requirements = install["requirements"] as? [[String: Any]], !requirements.isEmpty {
        ConnectionRequirementsView(requirements: requirements)
      }
      Button("Install agent…") {
        if app.confirm("Install this coding agent?", string(install, "command"), button: "Install") {
          let toolchain = install["toolchain"] as? [String: Any] ?? [:]
          begin("acp-install", extra: ["expected_digest": string(install, "digest"), "version": string(toolchain, "version")])
        }
      }.buttonStyle(BrandButtonStyle()).disabled((install["requirements"] as? [[String: Any]] ?? []).contains(where: { $0["installed"] as? Bool != true }) || reviewingVersion || app.busy || app.anyActive)
    }.padding(16).brandSurface()
  }

  private func toolchainDownloadGuidance(_ language: String) -> String {
    switch language {
    case "Python":
      return "uv downloads Python from Astral’s python-build-standalone. SuperQode installs the agent’s packages for this project."
    case "Goose CLI":
      return "SuperQode downloads and verifies the official Goose CLI for this project."
    default:
      return "SuperQode downloads Node.js from nodejs.org and installs the agent’s packages for this project."
    }
  }

  private func begin(_ action: String, extra: [String: Any] = [:]) {
    guard app.projectID == project else { failure = "Return to the original project before setting up this agent."; return }
    failure = ""
    if ["probe", "acp-auth", "acp-terminal"].contains(action) {
      metadata["connected"] = false
      app.connectionMetadata[identity] = metadata
    }
    operationResult = nil
    operation = ["action": action, "project": project, "reference": identity,
      "protocol_policy": policy.rawValue].merging(extra) { _, value in value }
  }
  private func loadInstall() async {
    knownLogin = (try? await app.engine.call("connect.acp.login.plan", ["project": project, "reference": identity])) as? [String: Any] ?? [:]
    await loadInstallPlan()
  }
  private func loadInstallPlan(version: String = "") async {
    reviewingVersion = true
    installFailure = ""
    defer { reviewingVersion = false }
    do {
      install = try await app.engine.call("connect.acp.install.plan", ["project": project, "reference": identity, "version": version]) as? [String: Any] ?? [:]
    } catch {
      if version.isEmpty { install = [:]; installFailure = error.localizedDescription }
      else { failure = error.localizedDescription }
    }
  }
}

private struct ACPInteractiveSignIn: View {
  @EnvironmentObject var app: Workspace
  let plan: [String: Any]
  let complete: () -> Void
  @State private var started = false
  private var configuring: Bool { string(plan, "purpose") == "configure" }
  var body: some View {
    if started {
      TerminalLoginView(terminals: app.terminals, arguments: plan["argv"] as? [String] ?? [],
        environment: plan["env"] as? [String: String] ?? [:], unsetEnvironment: plan["unset_env"] as? [String] ?? [],
        setupTitle: configuring ? string(plan, "name") : nil, complete: complete)
    } else {
      VStack(alignment: .leading, spacing: 18) {
        Text(configuring ? string(plan, "name") : "Review terminal sign-in").font(.title2)
        Text(string(plan, "instructions").isEmpty ? "The agent advertised these arguments and environment values. The configured agent executable owns this login process." : "Review the vendor setup command. The vendor CLI owns authentication and model access.").foregroundStyle(.secondary)
        if !string(plan, "instructions").isEmpty {
          Text(string(plan, "instructions")).font(.callout).textSelection(.enabled)
        }
        CodeBlock(text: pretty(["arguments": plan["argv"] ?? [], "environment": plan["env"] ?? [:]])).frame(height: 230)
        Button(configuring ? "Open setup terminal" : "Start sign-in", action: { started = true })
          .buttonStyle(BrandButtonStyle())
      }.padding(24).frame(width: 700)
    }
  }
}

struct CustomACPAgentView: View {
  @EnvironmentObject var app: Workspace
  let saved: ([String: Any]) -> Void
  let project: String
  let initial: [String: Any]
  let removed: () -> Void
  @State private var name = ""
  @State private var executable = ""
  @State private var arguments = ""
  @State private var busy = false
  @State private var failure = ""
  init(project: String, initial: [String: Any] = [:], removed: @escaping () -> Void = {}, saved: @escaping ([String: Any]) -> Void) {
    self.project = project
    self.initial = initial
    self.saved = saved
    self.removed = removed
    let argv = initial["command_argv"] as? [String] ?? []
    _name = State(initialValue: string(initial, "name"))
    _executable = State(initialValue: argv.first ?? "")
    _arguments = State(initialValue: argv.dropFirst().joined(separator: "\n"))
  }
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        PageTitle(eyebrow: "Your project", title: initial.isEmpty ? "Add a custom ACP agent" : "Edit custom ACP agent", subtitle: "Connect a local executable that speaks ACP over standard input and output.")
        TextField("Agent name", text: $name).controlSize(.large).textFieldStyle(.roundedBorder)
        TextField("Executable name or absolute path", text: $executable).controlSize(.large).textFieldStyle(.roundedBorder)
        Text("Arguments · one argument per line").font(.headline)
        TextEditor(text: $arguments).font(.system(.callout, design: .monospaced)).frame(height: 160).brandSurface()
        Text("Arguments are passed directly to the executable. Keep credentials in the agent’s sign-in store. Package launchers use offline mode so checking a connection cannot download an agent.")
          .font(.callout).foregroundStyle(.secondary)
        if !failure.isEmpty { Text(failure).foregroundStyle(.orange) }
        Button("Save configuration") {
          busy = true
          Task {
            defer { busy = false }
            do {
              let argv = [executable.trimmingCharacters(in: .whitespacesAndNewlines)] + arguments.components(separatedBy: "\n").filter { !$0.isEmpty }
              var params: [String: Any] = ["project": project, "name": name, "argv": argv]
              if !initial.isEmpty { params["id"] = string(initial, "id"); params["expected_digest"] = string(initial, "digest") }
              let route = try await app.engine.call("connect.acp.custom.save", params) as? [String: Any] ?? [:]
              guard app.projectID == project else { failure = "Configuration saved to the original project. Reopen that project to continue."; return }
              try await app.refreshDefinitions()
              saved(route)
            } catch { failure = error.localizedDescription }
          }
        }.buttonStyle(BrandButtonStyle()).disabled(busy || name.isEmpty || executable.isEmpty || app.anyActive || app.projectID != project)
        if !initial.isEmpty {
          Button("Remove configuration…", role: .destructive) {
            guard app.confirm("Remove this agent configuration?", "The saved launch command will be removed. Recorded conversations and project files remain available.", button: "Remove") else { return }
            busy = true
            Task {
              defer { busy = false }
              do {
                _ = try await app.engine.call("connect.acp.custom.remove", ["project": project, "id": string(initial, "id"), "expected_digest": string(initial, "digest")])
                try await app.refreshDefinitions()
                removed()
              } catch { failure = error.localizedDescription }
            }
          }.disabled(busy || app.anyActive || app.projectID != project)
        }
      }.padding(28)
    }
  }
}
