import AppKit
import CoreImage.CIFilterBuiltins
import SwiftUI

enum CompanionDevicePermissions {
  static let controls = [
    ("tasks", "Start tasks and run or resume Quorum workflows"),
    ("cancel", "Stop running tasks, workflows and factories"),
    ("steer", "Steer running tasks"),
    ("evaluate", "Run evaluations"),
    ("approve", "Approve requests, approve Factory stages and apply changes"),
    ("review", "Stage reviewed files, run review presets and delete receipts"),
    ("superagents", "Manage Superagents and their memory"),
    ("edit", "Edit and create files"),
    ("queue", "Manage the task queue"),
    ("restore", "Restore checkpoints"),
    ("optimize", "Start optimizations"),
  ]

  static func updating(_ current: [String], permission: String, enabled: Bool) -> [String] {
    var next = Set(current)
    if enabled { next.insert(permission) } else { next.remove(permission) }
    next.insert("read")
    return next.sorted()
  }
}

struct RemoteAccessSettingsView: View {
  @EnvironmentObject private var app: Workspace
  @State private var showAdvanced = false
  @State private var showManual = false
  @ObservedObject private var keepAwake = KeepMacAwake.shared
  @State private var factoryReviews: [String: [String: Any]] = [:]
  @State private var prepared = false
  @State private var status: [String: Any] = [:]
  @State private var network: [String: Any] = [:]
  @State private var invitation: [String: Any] = [:]
  @State private var pairingImage: NSImage?
  @State private var error = ""
  @State private var working = false
  @State private var localOnly = false
  @State private var companionPermission = "ask"
  @State private var readOnlyInvitation = false
  @State private var allowOptimization = false
  @State private var allowReview = false
  @State private var extraPermissions: Set<String> = []
  @State private var permissionErrors: [String: String] = [:]
  @State private var profileName = ""
  @State private var reflectionModel = ""
  @State private var optimizerModel = ""
  @State private var selectedProfiles: Set<String> = []
  @State private var profileChoices: [String: [[String: Any]]] = [:]
  @State private var rootsInfo: [String: Any] = [:]
  private var allowHomeBrowse: Bool { rootsInfo["allow_home"] as? Bool == true }
  private var customRoots: [String] { rootsInfo["custom_roots"] as? [String] ?? [] }
  private var running: Bool { status["running"] as? Bool == true }
  private var profiles: [[String: Any]] { status["profiles"] as? [[String: Any]] ?? [] }
  private var pairings: [[String: Any]] { status["pairings"] as? [[String: Any]] ?? [] }
  private var devices: [[String: Any]] { status["devices"] as? [[String: Any]] ?? [] }
  private var activeDevices: [[String: Any]] {
    devices.filter { !($0["revoked"] is Double) && ($0["expires"] as? Double ?? 0) > Date().timeIntervalSince1970 }
  }

  private var currentProject: String { string(app.project, "name", app.projectID) }
  private var canShare: Bool {
    !app.projectID.isEmpty && (profiles.contains { string($0, "project") == app.projectID }
      || (!app.harness.isEmpty && !app.connectionDisconnected))
  }

  var body: some View {
    ScrollView {
      VStack(spacing: 18) {
        if !error.isEmpty {
          Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).textSelection(.enabled)
          Button("Try again") { action { try await refreshStatus() } }
        }
        if !prepared {
          if error.isEmpty { ProgressView("Checking remote access…") }
        } else if !pairings.isEmpty {
          ForEach(pairings, id: \.remoteID) { approval($0) }
        } else if !invitation.isEmpty {
          scanCode
        } else {
          if !activeDevices.isEmpty { connectedPhones }
          if !running && network["installed"] as? Bool == false {
            Label("Install Tailscale on both devices", systemImage: "network").font(.headline)
            Link("Get Tailscale for Mac", destination: URL(string: "https://tailscale.com/download")!)
            Button("Check again") { action { try await refreshStatus() } }
          } else {
            if activeDevices.isEmpty {
              HStack(spacing: 12) {
                Image(systemName: "iphone.and.arrow.forward").font(.system(size: 40)).foregroundStyle(Color.qAccent)
                Image(systemName: "applewatch").font(.system(size: 32)).foregroundStyle(.secondary)
              }
              Text("Take SuperQode on iPhone & Apple Watch").font(.title2.bold())
              Text("Continue coding sessions, launch authorized Software Factory trials, and dictate updates from your wrist while everything runs privately on your Mac.")
                .multilineTextAlignment(.center).foregroundStyle(.secondary).frame(maxWidth: 420)
              VStack(alignment: .leading, spacing: 6) {
                Label("1. Sign in to the same Tailscale account on your Mac and iPhone.", systemImage: "1.circle.fill")
                Label("2. Open SuperQode on iPhone, tap Scan QR code, then approve here.", systemImage: "2.circle.fill")
                Label("3. Recent sessions appear on your paired Watch. Sending from Watch is optional.", systemImage: "3.circle.fill")
              }
              .font(.callout)
              .padding(12)
              .frame(maxWidth: 420, alignment: .leading)
              .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 10))
            }
            Button(activeDevices.isEmpty ? "Show QR code" : "Pair another device") {
              action { try await makeInvitation() }
            }.buttonStyle(.borderedProminent).controlSize(.large)
              .accessibilityIdentifier("remote.showQR")
            if !running {
              Text("This turns on private remote access. You choose what to share after scanning.")
                .font(.callout).foregroundStyle(.secondary)
            }
          }
        }
        if working { ProgressView().controlSize(.small) }
        if prepared && invitation.isEmpty && pairings.isEmpty {
          if !activeDevices.isEmpty {
            workspaceRootsSection
          }
          Divider()
          DisclosureGroup("Advanced settings", isExpanded: $showAdvanced) {
            VStack(alignment: .leading, spacing: 16) {
              if activeDevices.isEmpty { workspaceRootsSection }
              networkSection
              activationSection
              sharingSection
              pairingSection
              devicesSection
            }.padding(.top, 12)
          }
        }
      }.padding(24).frame(maxWidth: .infinity).disabled(working)
    }
    .background(Color.qPanel)
    .onChange(of: string(invitation, "code")) { _, _ in
      pairingImage = makeQRImage()
      showManual = false
    }
    .onChange(of: running) { _, value in app.remoteAccessRunning = value }
    .task {
      do {
        try await refreshStatus()
        if running && network["ready"] as? Bool == true && activeDevices.isEmpty && pairings.isEmpty && invitation.isEmpty {
          try await makeInvitation()
        }
      } catch is CancellationError { return }
      catch { self.error = error.localizedDescription }
      while !Task.isCancelled {
        do {
          try await Task.sleep(for: .seconds(invitation.isEmpty ? 3 : 1))
          guard running && !working else { continue }
          let latest = try await call("remote.status")
          guard !working else { continue }
          status = latest
          if !running || !pairings.isEmpty { invitation = [:] }
        } catch is CancellationError { return }
        catch { self.error = error.localizedDescription }
      }
    }
    .onChange(of: app.projectID) { _, project in
      let profile = profiles.first { string($0, "project") == project }
      companionPermission = string(profile ?? [:], "companion_permission", "ask")
    }
    .onDisappear {
      let code = string(invitation, "code")
      invitation = [:]
      if !code.isEmpty { Task { _ = try? await call("remote.pairing.cancel", ["code": code]) } }
    }
  }

  private func refreshStatus() async throws {
    status = try await call("remote.status")
    network = try await call("remote.network.check")
    rootsInfo = (try? await call("remote.roots.status")) ?? [:]
    if let existing = profiles.first(where: { string($0, "project") == app.projectID }) {
      companionPermission = string(existing, "companion_permission", "ask")
    } else {
      companionPermission = "ask"
    }
    prepared = true
  }

  private func makeInvitation() async throws {
    if !running || network["ready"] as? Bool != true {
      network = try await call("remote.network.connect")
      guard network["ready"] as? Bool == true else {
        error = string(network, "issue", "Open Tailscale and sign in, then try again.")
        return
      }
      status = try await call("remote.start")
    }
    try Task.checkCancellation()
    invitation = try await call("remote.pairing.create", ["profiles": [String](), "choose_on_approval": true])
  }

  private var scanCode: some View {
    VStack(spacing: 12) {
      Text("Scan to connect").font(.title.bold())
      Text("Sign in to the same Tailscale account on both devices. In SuperQode on your phone, tap Scan QR code.").foregroundStyle(.secondary)
        .multilineTextAlignment(.center).frame(maxWidth: 380)
      TimelineView(.periodic(from: .now, by: 1)) { context in
        let expiry = Date(timeIntervalSince1970: invitation["expires"] as? Double ?? 0)
        if expiry > context.date {
          if let image = pairingImage {
            Image(nsImage: image).interpolation(.none).resizable().frame(width: 200, height: 200)
              .padding(18).background(.white, in: RoundedRectangle(cornerRadius: 16))
              .accessibilityLabel("SuperQode pairing QR code")
          }
          Text("Expires in \(expiry, style: .timer)").font(.callout.monospacedDigit()).foregroundStyle(.secondary)
          DisclosureGroup("Enter a code instead", isExpanded: $showManual) {
            VStack(alignment: .leading) {
              Text(string(invitation, "private_url"))
              Text(string(invitation, "code")).monospaced()
            }.textSelection(.enabled)
          }.frame(maxWidth: 400)
        } else {
          Text("This code expired.")
          Button("Show a new QR code") { invitation = [:]; action { try await makeInvitation() } }
        }
      }
      Button("Cancel") { action {
        _ = try await call("remote.pairing.cancel", ["code": string(invitation, "code")])
        invitation = [:]
      } }
    }
  }

  private func currentProfile() async throws -> String {
    if let existing = profiles.first(where: { string($0, "project") == app.projectID }) {
      return string(existing, "id")
    }
    let profile = try await call("remote.profiles.save", [
      "project": app.projectID, "name": currentProject, "harness": app.harness,
      "provider": app.provider, "model": app.model, "local_only": false,
    ])
    return string(profile, "id")
  }

  private func approval(_ pending: [String: Any]) -> some View {
    let id = string(pending, "id")
    let quick = pending["choose_on_approval"] as? Bool == true
    let permissions = pending["permissions"] as? [String] ?? []
    let selected = pending["profiles"] as? [String] ?? []
    return VStack(spacing: 14) {
      Image(systemName: "iphone").font(.largeTitle).foregroundStyle(Color.qAccent)
      Text("Connect \(string(pending, "name"))?").font(.title2.bold())
      Text(string(pending, "principal")).textSelection(.enabled)
      if quick {
        if canShare {
          Text("Only the selected project will be shared. Review the device and Tailscale identity above.")
            .multilineTextAlignment(.center).frame(maxWidth: 400)
          Button("Pair with only \(currentProject)") { action {
            let profile = try await currentProfile()
            _ = try await call("remote.pairing.approve", ["id": id, "profile": profile])
            invitation = [:]
          } }.buttonStyle(.borderedProminent).controlSize(.large)
        }
        DisclosureGroup("Share more") {
          Text("Include existing and future sessions in every project, replies, approvals and stop controls.")
          Button("Pair & Sync All Sessions") { action {
            _ = try await call("remote.pairing.approve", ["id": id, "all_sessions": true])
            invitation = [:]
          } }
        }.frame(maxWidth: 400)
      } else {
        Text(profiles.filter { selected.contains(string($0, "id")) }.map { string($0, "name") }.joined(separator: ", "))
        Text(permissions.joined(separator: ", ")).font(.callout).foregroundStyle(.secondary)
      }
      HStack {
        Button(quick ? "Pair without sharing" : "Approve") { action {
          let params: [String: Any] = ["id": id]
          _ = try await call("remote.pairing.approve", params)
          invitation = [:]
        } }
        Button("Deny", role: .destructive) { action {
          _ = try await call("remote.pairing.deny", ["id": id])
          invitation = [:]
        } }
      }
    }
  }

  private var connectedPhones: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        HStack(spacing: 8) {
          Circle().fill(running ? Color.green : Color.red).frame(width: 9, height: 9)
          Text("Paired devices").font(.title2.bold())
        }
        Spacer()
        if running {
          Button("Turn off remote", role: .destructive) { action {
            _ = try await call("remote.stop")
            invitation = [:]
            keepAwake.sync(remoteRunning: false)
          } }.buttonStyle(.bordered).controlSize(.small)
        } else {
          Button("Resume remote access") { action {
            network = try await call("remote.network.connect")
            status = try await call("remote.start")
            keepAwake.sync(remoteRunning: true)
          } }.buttonStyle(.borderedProminent).controlSize(.small)
        }
      }
      VStack(alignment: .leading, spacing: 8) {
        Toggle(isOn: $keepAwake.enabled) {
          HStack(spacing: 6) {
            Image(systemName: keepAwake.assertionActive ? "moon.zzz.fill" : "bolt.shield")
              .foregroundStyle(keepAwake.assertionActive ? .green : Color.qAccent)
            VStack(alignment: .leading, spacing: 2) {
              Text("Keep Mac awake while remote access is on").font(.callout.weight(.medium))
              Text("Prevents idle sleep even when your screen is locked so iPhone & Watch stay connected from anywhere.")
                .font(.caption).foregroundStyle(.secondary)
            }
          }
        }
        HStack(spacing: 6) {
          Image(systemName: "lock.shield.fill").foregroundStyle(.green)
          Text("100% private: Zero SuperQode cloud, zero data collection. Only your own Tailscale connects to this Mac.")
            .font(.caption).foregroundStyle(.secondary)
        }
      }
      .padding(12)
      .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 10))
      .onAppear { keepAwake.sync(remoteRunning: running) }
      .onChange(of: running) { _, isRunning in keepAwake.sync(remoteRunning: isRunning) }
      if let pending = status["pending_shares"] as? [String: String], !pending.isEmpty {
        DisclosureGroup("Project access needs attention (\(pending.count))") {
          ForEach(pending.keys.sorted(), id: \.self) { id in
            Text("\(id == app.projectID ? currentProject : id) · \(pending[id] ?? "")")
              .font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
          }
        }
      }
      ForEach(activeDevices, id: \.remoteID) { device in
        let shared = device["profiles"] as? [String] ?? []
        let current = profiles.first { string($0, "project") == app.projectID }
        let hasAccess = current.map { shared.contains(string($0, "id")) } ?? false
        Divider()
        Label(string(device, "name"), systemImage: "iphone").font(.headline)
          .fixedSize(horizontal: false, vertical: true)
        devicePermissions(device)
        Toggle("Sync existing and future sessions from all folders", isOn: Binding(
          get: { device["all_sessions"] as? Bool == true },
          set: { enabled in action {
            _ = try await call("remote.devices.sessions", ["id": string(device, "id"), "enabled": enabled])
          } }
        )).fixedSize(horizontal: false, vertical: true)
        Text("Uses this device’s current permissions. Separate project grants stay in effect.")
          .font(.caption).foregroundStyle(.secondary)
        if device["all_sessions"] as? Bool == true, !hasAccess, !app.projectID.isEmpty {
          let excluded = device["excluded_projects"] as? [String] ?? []
          Toggle("Exclude " + currentProject + " from automatic sharing", isOn: Binding(
            get: { excluded.contains(app.projectID) },
            set: { exclude in action {
              _ = try await call("remote.devices.sessions", [
                "id": string(device, "id"), "project": app.projectID, "enabled": !exclude
              ])
            } }
          )).font(.callout)
        }
        if hasAccess {
          Label("Project tools · \(currentProject)", systemImage: "checkmark.circle.fill")
            .foregroundStyle(.green).font(.callout)
        } else if canShare {
          Button("Share project tools for \(currentProject)") { action {
            let profile = try await currentProfile()
            _ = try await call("remote.devices.grant", ["id": string(device, "id"), "profile": profile, "allow": true])
          } }.controlSize(.small)
        }
        Button("Disconnect", role: .destructive) { action {
          _ = try await call("remote.devices.revoke", ["id": string(device, "id")])
        } }.controlSize(.small)
        Toggle("Also grant project tools for newly opened projects", isOn: Binding(
          get: { device["auto_share"] as? Bool == true },
          set: { enabled in
            action {
              var params: [String: Any] = ["id": string(device, "id"), "enabled": enabled]
              if enabled, !app.projectID.isEmpty { params["project"] = app.projectID }
              _ = try await call("remote.devices.auto_share", params)
            }
          }
        ))
        .font(.callout)
        .accessibilityIdentifier("remote.autoShare." + string(device, "id"))
        if hasAccess {
          factoryGrant(device: string(device, "id"), project: app.projectID)
        }
        if !shared.isEmpty {
          VStack(alignment: .leading, spacing: 5) {
            Label("Software Factory trials on iPhone & Watch", systemImage: "building.2").font(.caption)
            Button("Enable for all shared factories") { action {
              _ = try await call("remote.factory.grant_all", ["id": string(device, "id"), "mode": "watch"])
            } }.buttonStyle(.bordered).controlSize(.mini)
          }
          .padding(.leading, 4)
        }
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }

  private var workspaceRootsSection: some View {
    GroupBox("Mobile folders & new projects") {
      VStack(alignment: .leading, spacing: 10) {
        Text("Your iPhone can create new projects in ~/SuperQode and browse folders inside your existing project directories.")
          .font(.callout).foregroundStyle(.secondary)
        Toggle("Allow browsing folders in Home (~)", isOn: Binding(
          get: { allowHomeBrowse },
          set: { value in action { rootsInfo = try await call("remote.roots.set", ["allow_home": value]) } }
        ))
        Text("Sensitive folders (.ssh, .aws, Library, hidden dot-folders) are always blocked.")
          .font(.caption).foregroundStyle(.secondary)
        if !customRoots.isEmpty {
          ForEach(customRoots, id: \.self) { path in
            HStack {
              Label(path, systemImage: "folder").font(.caption.monospaced()).lineLimit(1).truncationMode(.middle)
              Spacer()
              Button("Remove", role: .destructive) {
                let updated = customRoots.filter { $0 != path }
                action { rootsInfo = try await call("remote.roots.set", ["custom_roots": updated]) }
              }.buttonStyle(.plain).font(.caption)
            }
          }
        }
        Button("Add custom folder root…") {
          let panel = NSOpenPanel()
          panel.canChooseDirectories = true
          panel.canChooseFiles = false
          panel.allowsMultipleSelection = false
          panel.prompt = "Allow folder"
          if panel.runModal() == .OK, let url = panel.url {
            let updated = Array(Set(customRoots + [url.path])).sorted()
            action { rootsInfo = try await call("remote.roots.set", ["custom_roots": updated]) }
          }
        }.controlSize(.small)
      }.frame(maxWidth: .infinity, alignment: .leading).padding(6)
    }
  }

  private var networkSection: some View {
    GroupBox("Private connection") {
      VStack(alignment: .leading, spacing: 10) {
        Label(running ? "Remote access is running" : "Remote access is off",
          systemImage: running ? "checkmark.shield.fill" : "shield.lefthalf.filled")
          .foregroundStyle(running ? Color.green : Color.secondary)
        Text("Tailscale connects this Mac to your iPhone. Install it on both, sign in to the same account, then SuperQode can start it here. Public Funnel stays off.")
        if network.isEmpty {
          ProgressView().controlSize(.small)
        } else if network["installed"] as? Bool != true {
          Text("Tailscale is not on this Mac yet. Install it here and on the iPhone, sign in on both, then open this screen again.")
            .font(.caption).foregroundStyle(.secondary)
          HStack {
            Link("Get Tailscale for Mac", destination: URL(string: "https://tailscale.com/download")!)
            Link("Get Tailscale for iPhone", destination: URL(string: "https://apps.apple.com/app/tailscale/id1470499037")!)
          }
        } else if network["ready"] as? Bool == true {
          Label("This Mac is ready for your iPhone", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
        } else {
          Button("Connect this Mac") {
            action {
              network = try await call("remote.network.connect")
              if network["ready"] as? Bool == true, status["running"] as? Bool != true {
                status = try await call("remote.start")
              }
            }
          }
          .buttonStyle(.borderedProminent)
          Text("One click starts Tailscale on this Mac. The iPhone still needs the Tailscale app, signed in to the same account.")
            .font(.caption).foregroundStyle(.secondary)
        }
        if !string(network, "issue").isEmpty, network["ready"] as? Bool != true {
          Text(string(network, "issue")).foregroundStyle(.secondary)
        }
        if !string(network, "private_url").isEmpty { Text(string(network, "private_url")).textSelection(.enabled) }
        if !app.backgroundEngineMode {
          Text("Optional. Keep the iPhone connected after you quit SuperQode. Turning this on reconnects the Mac app.")
            .font(.caption).foregroundStyle(.secondary)
          Button("Keep access after quitting") { action { try await app.changeBackgroundEngine(true) } }
            .disabled(app.anyActive || app.busy)
        }
        Text("Keep the Mac awake, signed in and online. Closing the lid or putting the Mac to sleep can interrupt access. Your phone needs Tailscale enabled when away from home.")
          .font(.caption).foregroundStyle(.secondary)
      }.padding(10)
    }
  }

  private var sharingSection: some View {
    GroupBox("Project access") {
      VStack(alignment: .leading, spacing: 10) {
        Text("Share a project once. Changing its harness or model on the Mac updates the phone. A phone can switch only to the harnesses you allow below, and only phones you choose can open the project. Credentials stay on the Mac.").font(.caption).foregroundStyle(.secondary)
        if !app.projectID.isEmpty {
          Text("Current selection: \(string(app.project, "name")) · \(app.harness) · \(app.model.isEmpty ? "Agent-managed model" : app.model)")
          TextField("Connection name", text: $profileName).controlSize(.large)
          Toggle("Local inference only", isOn: $localOnly)
          Text(localOnly
            ? "Choose Core or No-tool and a model bound in Local AI to a verified loopback engine. This restricts the model endpoint only. Tools and model servers may still use the network."
            : "This connection may use the agent's own tools, permissions and cloud models. Phone access remains private.")
            .font(.caption).foregroundStyle(.secondary)
          Picker("Phone task permissions", selection: $companionPermission) {
            Text("Ask · confirm edits and commands").tag("ask")
            Text("Auto-edit · ask before commands").tag("auto-edit")
            Text("Full · no prompts").tag("full")
          }.pickerStyle(.menu)
          Text(companionPermission == "full"
            ? "Tasks started from your phone run edits and commands on this Mac without approval prompts. Plan and Chat modes are unchanged, and tools the harness denies stay denied."
            : companionPermission == "ask"
            ? "Review edits and commands before they run."
            : "Tasks from your phone can edit files. Commands ask for approval first.")
            .font(.callout).foregroundStyle(.secondary)
          Text("These settings apply to SuperQode harnesses with permission controls. External agents use their own settings.")
            .font(.caption).foregroundStyle(.secondary)
          if !localOnly {
            DisclosureGroup("Optional staged optimization models") {
              TextField("Reflection model (provider/model)", text: $reflectionModel).controlSize(.large)
              TextField("Optimizer model", text: $optimizerModel).controlSize(.large)
              Text("Explicit model routes are required. Optimization can incur provider charges; adoption remains on the Mac.").font(.caption).foregroundStyle(.secondary)
            }
          }
          Button("Share this project") { action {
            _ = try await call("remote.profiles.save", [
              "project": app.projectID, "name": profileName.isEmpty ? app.harness : profileName,
              "harness": app.harness, "provider": app.provider, "model": app.model,
              "local_only": localOnly, "reflection_model": reflectionModel, "optimizer_model": optimizerModel,
              "companion_permission": companionPermission,
            ])
          } }.disabled(app.harness.isEmpty)
        } else { Text("Open a project and select a connection on the Mac first.").foregroundStyle(.secondary) }
        ForEach(profiles, id: \.remoteID) { profile in
          VStack(alignment: .leading, spacing: 8) {
            HStack {
              Toggle(isOn: Binding(get: { selectedProfiles.contains(string(profile, "id")) }, set: { selected in
                if selected { selectedProfiles.insert(string(profile, "id")) } else { selectedProfiles.remove(string(profile, "id")) }
              })) {
                VStack(alignment: .leading) {
                  Text(string(profile, "name")).fontWeight(.medium)
                  Text("Next pairing invitation").font(.caption).foregroundStyle(.secondary)
                  Text("\(string(profile, "harness")) · \(profile["local_only"] as? Bool == true ? "Local only" : "Agent/provider managed") · Phone tasks: \(string(profile, "companion_permission", "ask") == "full" ? "Full" : (string(profile, "companion_permission") == "auto-edit" ? "Auto-edit" : "Ask"))").font(.caption).foregroundStyle(.secondary)
                }
              }.accessibilityIdentifier("remote.share.invite." + string(profile, "id"))
              Button("Remove", role: .destructive) { action { _ = try await call("remote.profiles.remove", ["id": string(profile, "id")]) } }
            }
            SharedProjectAccess(profile: profile, devices: activeDevices, choices: profileChoices[string(profile, "id")],
              loadChoices: { loadChoices(profile) },
              setAllowed: { allowed in action { _ = try await call("remote.profiles.save", allowListParams(profile, allowed)) } },
              setDevice: { device, allow in action {
                _ = try await call("remote.devices.grant", ["id": device, "profile": string(profile, "id"), "allow": allow])
              } })
          }.padding(10).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 10))
        }
        if !profiles.isEmpty {
          Text("Show on iPhone adds a project to a phone you already paired. The switch beside the name only adds it to the next pairing invitation.").font(.caption).foregroundStyle(.secondary)
        }
      }.padding(10)
    }
  }

  private var activationSection: some View {
    HStack {
      if running {
        Button("Disable remote access", role: .destructive) { action { _ = try await call("remote.stop"); invitation = [:] } }
        Text("Disabling access keeps already running jobs on the Mac.").font(.caption).foregroundStyle(.secondary)
      } else {
        Button("Enable private remote access") { action { _ = try await call("remote.start") } }
          .buttonStyle(.borderedProminent)
          .disabled(network["ready"] as? Bool != true)
        Text("Connect this Mac above, share a project, then pair the iPhone. The Mac app can stay open.")
          .font(.caption).foregroundStyle(.secondary)
      }
    }
  }

  private var pairingSection: some View {
    GroupBox("Custom invitation") {
      VStack(alignment: .leading, spacing: 12) {
        Text("Choose the shared projects this phone may open, create a five-minute invitation and scan it in the companion. Approve the phone here. Projects shared later reach a phone only when you turn that phone on for them.")
        Toggle("Read-only pairing", isOn: $readOnlyInvitation)
        if readOnlyInvitation {
          Text("This invitation allows viewing shared activity. Tasks, approvals and changes stay on the Mac.").foregroundStyle(.secondary)
        } else {
          Text("Includes starting and stopping tasks, steering, approvals and evaluation. Superagent administration is separate.").foregroundStyle(.secondary)
          Toggle("Allow staged optimization", isOn: $allowOptimization)
          Toggle("Allow staging reviewed files, review presets and receipt deletion", isOn: $allowReview)
          Text("Staging changes the Git index after a review on the phone. It does not commit or merge code.").font(.caption).foregroundStyle(.secondary)
          ForEach([("superagents", "Manage Superagents and memory, including deletion"), ("edit", "Allow file editing and creation"), ("queue", "Allow queue management"), ("restore", "Allow checkpoint restoration")], id: \.0) { permission, title in
            Toggle(title, isOn: Binding(get: { extraPermissions.contains(permission) }, set: { enabled in
              if enabled { extraPermissions.insert(permission) } else { extraPermissions.remove(permission) }
            }))
          }
          Text("Editing and restoration change project files. Queue controls can start work through shared connections. These permissions are off by default.").font(.caption).foregroundStyle(.secondary)
        }
        Button("Create pairing invitation") { action {
          var permissions = ["read", "tasks", "evaluate", "approve", "cancel", "steer"]
          if allowOptimization { permissions.append("optimize") }
          if allowReview { permissions.append("review") }
          permissions.append(contentsOf: extraPermissions.sorted())
          if readOnlyInvitation { permissions = ["read"] }
          invitation = try await call("remote.pairing.create", ["profiles": Array(selectedProfiles), "permissions": permissions])
        } }.disabled(!running || selectedProfiles.isEmpty)
        if running && selectedProfiles.isEmpty {
          Text("Share a project above and turn it on for this invitation first.").font(.caption).foregroundStyle(.secondary)
        }
      }.padding(10)
    }
  }

  private var devicesSection: some View {
    GroupBox("Paired devices") {
      VStack(alignment: .leading, spacing: 12) {
        if devices.isEmpty { Text("No devices paired yet.").foregroundStyle(.secondary) }
        ForEach(devices, id: \.remoteID) { device in
          HStack {
            Image(systemName: "iphone").foregroundStyle(Color.qAccent)
            VStack(alignment: .leading) {
              Text(string(device, "name"))
              Text(deviceAccessSummary(device)).font(.caption).foregroundStyle(.secondary)
              Text(device["revoked"] is Double ? "Revoked" : "Expires \(Date(timeIntervalSince1970: device["expires"] as? Double ?? 0).formatted(date: .abbreviated, time: .omitted))").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Button("Revoke", role: .destructive) { action { _ = try await call("remote.devices.revoke", ["id": string(device, "id")]) } }
              .disabled(device["revoked"] is Double)
          }
          if activeDevices.contains(where: { $0.remoteID == device.remoteID }) {
            devicePermissions(device)
          }
        }
      }.padding(10).frame(maxWidth: .infinity, alignment: .leading)
    }
  }

  private func devicePermissions(_ device: [String: Any]) -> some View {
    let id = string(device, "id")
    let current = (device["permissions"] as? [String] ?? []).sorted()
    return DisclosureGroup("Permissions") {
      VStack(alignment: .leading, spacing: 8) {
        Text("Changes take effect on the next refresh. Read access stays on for shared projects.")
          .font(.caption).foregroundStyle(.secondary)
        ForEach(CompanionDevicePermissions.controls, id: \.0) { permission, title in
          Toggle(title, isOn: Binding(get: { current.contains(permission) }, set: { enabled in
            guard !working else { return }
            let next = CompanionDevicePermissions.updating(current, permission: permission, enabled: enabled)
            action {
              permissionErrors[id] = nil
              do {
                _ = try await call("remote.devices.permissions", [
                  "id": id, "permissions": next, "expected_permissions": current
                ])
              } catch {
                permissionErrors[id] = "Couldn’t update permissions. " + error.localizedDescription
              }
            }
          })).accessibilityIdentifier("remote.permissions.\(id).\(permission)")
        }
        if let message = permissionErrors[id] {
          Label(message, systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
        }
      }.padding(.top, 6).frame(maxWidth: .infinity, alignment: .leading)
    }
  }

  private func deviceAccessSummary(_ device: [String: Any]) -> String {
    let ids = Set(device["profiles"] as? [String] ?? [])
    let projects = profiles.filter { ids.contains(string($0, "id")) }.map { profile in
      "\(string(profile, "name")) · \(string(profile, "companion_permission", "ask"))"
    }
    let rights = (device["permissions"] as? [String] ?? []).sorted().joined(separator: ", ")
    let seen = (device["last_seen"] as? Double).map {
      Date(timeIntervalSince1970: $0).formatted(date: .abbreviated, time: .shortened)
    } ?? "No requests yet"
    return [string(device, "principal"), projects.isEmpty ? "No shared projects" : projects.joined(separator: ", "),
      device["all_sessions"] as? Bool == true ? "All sessions" : "", rights, "Last contact · \(seen)"]
      .filter { !$0.isEmpty }.joined(separator: "\n")
  }

  private func factoryGrant(device: String, project: String) -> some View {
    let token = device + ":" + project
    let saved = (status["factory_grants"] as? [[String: Any]])?.first {
      string($0, "device") == device && string($0, "project") == project
    }
    let params = ["id": device, "project": project]
    func set(_ mode: String, revision: String = "") {
      action {
        _ = try await call("remote.factory.grant", params.merging(["mode": mode, "revision": revision]) { _, new in new })
        factoryReviews[token] = nil
      }
    }
    return DisclosureGroup("Factory trials · " + (saved.map { string($0, "mode") == "watch" ? "Phone and Watch" : "Phone" } ?? "View only")) {
      VStack(alignment: .leading, spacing: 8) {
        if let saved {
          Text(string(saved, "name") + " · " + String(string(saved, "revision").prefix(10))).font(.caption.monospaced())
          Button("Disable trial launches", role: .destructive) { set("off") }
        }
        if let review = factoryReviews[token] {
          let revision = string(review, "revision")
          Text(string(review, "name") + " · " + String(revision.prefix(10))).font(.headline)
          Text((review["models"] as? [String] ?? []).joined(separator: ", ")).font(.caption)
          Text("Allow new goals on this saved revision. Trials run on this Mac and may spend model credits. Changes require a new review.").font(.callout)
          HStack {
            Button("Allow phone") { set("phone", revision: revision) }
            Button("Allow phone and Watch") { set("watch", revision: revision) }
            Button("Cancel") { factoryReviews[token] = nil }
          }
        } else {
          Button("Review saved factory…") { action {
            factoryReviews[token] = try await call("remote.factory.grant", params)
          } }
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 8)
    }.id(token)
  }

  private func loadChoices(_ profile: [String: Any]) {
    let id = string(profile, "id")
    Task { @MainActor in
      do {
        let result = try await call("remote.profiles.choices", ["project": string(profile, "project")])
        profileChoices[id] = result["choices"] as? [[String: Any]] ?? []
      } catch { self.error = error.localizedDescription }
    }
  }
  private func allowListParams(_ profile: [String: Any], _ allowed: [String]) -> [String: Any] {
    [
      "project": string(profile, "project"), "name": string(profile, "name"),
      "harness": string(profile, "harness"), "provider": string(profile, "provider"), "model": string(profile, "model"),
      "local_only": profile["local_only"] as? Bool ?? true,
      "reflection_model": string(profile, "reflection_model"), "optimizer_model": string(profile, "optimizer_model"),
      "companion_permission": string(profile, "companion_permission", "ask"),
      "allowed_harnesses": allowed,
    ]
  }
  private func call(_ method: String, _ params: [String: Any] = [:]) async throws -> [String: Any] {
    try await app.engine.call(method, params) as? [String: Any] ?? [:]
  }
  private func action(_ operation: @escaping @MainActor () async throws -> Void) {
    working = true
    error = ""
    Task { @MainActor in
      defer { working = false }
      do { try await operation(); status = try await call("remote.status") }
      catch { self.error = error.localizedDescription }
    }
  }
  private func makeQRImage() -> NSImage? {
    guard let payload = pairingURL?.data(using: .utf8) else { return nil }
    let filter = CIFilter.qrCodeGenerator()
    filter.message = payload
    // Rasterize at an integer multiple before AppKit scales the QR for Retina displays.
    guard let image = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 12, y: 12)),
      let cgImage = CIContext().createCGImage(image, from: image.extent) else { return nil }
    return NSImage(cgImage: cgImage, size: NSSize(width: 200, height: 200))
  }
  private var pairingURL: String? {
    guard !string(invitation, "code").isEmpty else { return nil }
    var url = URLComponents()
    url.scheme = "superqode-companion"
    url.host = "pair"
    url.queryItems = [URLQueryItem(name: "server", value: string(invitation, "private_url"))]
    url.fragment = string(invitation, "code")
    return url.string
  }
}

/// Which phones may open one shared project, and which harnesses they may switch to.
private struct SharedProjectAccess: View {
  let profile: [String: Any]
  let devices: [[String: Any]]
  let choices: [[String: Any]]?
  let loadChoices: () -> Void
  let setAllowed: ([String]) -> Void
  let setDevice: (String, Bool) -> Void
  private var profileID: String { profile["id"] as? String ?? "" }
  private var currentHarness: String { profile["harness"] as? String ?? "" }
  private var allowed: [String] {
    if profile["allowed_mode"] as? String == "all" {
      let listed = (choices ?? []).compactMap { $0["id"] as? String }
      if !listed.isEmpty { return listed }
    }
    let list = profile["allowed_harnesses"] as? [String] ?? []
    return list.isEmpty ? [currentHarness] : list
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 6) {
      if devices.isEmpty {
        Text("Pair an iPhone first. Sharing a project does not add it to a phone by itself.").font(.caption).foregroundStyle(.secondary)
      } else {
        ForEach(devices, id: \.remoteID) { device in
          let id = device["id"] as? String ?? ""
          let granted = (device["profiles"] as? [String] ?? []).contains(profileID)
          let phone = device["name"] as? String ?? "iPhone"
          Toggle("Show on \(phone)", isOn: Binding(get: { granted }, set: { setDevice(id, $0) }))
            .font(.caption)
            .accessibilityIdentifier("remote.share.device." + id)
        }
      }
      DisclosureGroup("Harnesses the phone may switch to") {
        Text("The phone lists the same harnesses as Connect on this Mac, including ones that still need setup. Turn one off to hide it. SuperQode harnesses use a model already connected on the Mac.")
          .font(.caption).foregroundStyle(.secondary)
        if choices == nil { ProgressView().controlSize(.small).onAppear(perform: loadChoices) }
        else if choices?.isEmpty == true { Text("Connect has no harnesses to list yet.").font(.caption).foregroundStyle(.secondary) }
        ForEach(choices ?? [], id: \.remoteID) { choice in
          let id = choice["id"] as? String ?? ""
          Toggle(choice["name"] as? String ?? id, isOn: Binding(get: { allowed.contains(id) }, set: { on in
            var next = allowed.filter { $0 != id }
            if on { next.append(id) }
            setAllowed(next)
          })).disabled(id == currentHarness)
            .accessibilityIdentifier("remote.share.harness." + id)
        }
      }.font(.caption)
    }
  }
}

private extension Dictionary where Key == String, Value == Any {
  var remoteID: String { self["id"] as? String ?? "" }
}
