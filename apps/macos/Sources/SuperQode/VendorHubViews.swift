import AppKit
import SwiftUI

// MARK: - Codex Subscription Card, Permissions Editor & Ecosystem Manager

struct CodexSubscriptionCard: View {
  @EnvironmentObject var app: Workspace
  let catalog: [String: Any]
  let canRun: Bool

  var body: some View {
    let isCLILoop = string(catalog, "runtime") == "codex-cli"
    let cliID = app.harnesses.first { string($0, "runtime") == "codex-cli" }
      .map { string($0, "id") } ?? "connection:codex"
    let acpID = app.harnesses.first {
      let id = string($0, "id")
      return id == "acp:codex" || string($0, "agent_id") == "codex"
    }.map { string($0, "id") } ?? "acp:codex"

    VStack(alignment: .leading, spacing: 10) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("ChatGPT Subscription · Codex Paths").font(.headline)
          Text("Uses your signed-in ChatGPT account from `codex login` automatically. Switch between Codex CLI app-server and ACP without re-authenticating.")
            .font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
      }
      HStack(alignment: .top, spacing: 10) {
        VStack(alignment: .leading, spacing: 6) {
          HStack {
            Text("Codex CLI App-Server").font(.subheadline.weight(.semibold))
            if isCLILoop {
              Text("Active").font(.caption2.weight(.semibold)).foregroundStyle(.green)
            }
          }
          Text("Full `codex` native loop, Plan mode, code review, live ChatGPT rate limits, interactive approvals, MCP, plugins, features, cloud, and remote control.")
            .font(.caption).foregroundStyle(.secondary)
          if !isCLILoop {
            Button("Use Codex CLI") {
              app.chooseHarness(cliID)
              app.perform { await app.checkManagedConnection() }
            }.controlSize(.small).disabled(!canRun)
          }
        }
        .padding(10).frame(maxWidth: .infinity, alignment: .leading).outlinedSurface(radius: 6)

        VStack(alignment: .leading, spacing: 6) {
          HStack {
            Text("Codex ACP (`codex-acp`)").font(.subheadline.weight(.semibold))
            if !isCLILoop {
              Text("Active").font(.caption2.weight(.semibold)).foregroundStyle(.green)
            }
          }
          Text("Official Zed/OpenAI ACP adapter path with ACP session negotiation, modes, and standardized per-tool permission cards.")
            .font(.caption).foregroundStyle(.secondary)
          if isCLILoop {
            Button("Use Codex ACP") {
              app.chooseHarness(acpID)
              app.perform { await app.checkManagedConnection() }
            }.controlSize(.small).disabled(!canRun)
          }
        }
        .padding(10).frame(maxWidth: .infinity, alignment: .leading).outlinedSurface(radius: 6)
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
  }
}

struct CodexPermissionsEditorView: View {
  @EnvironmentObject var app: Workspace
  @State private var scope = "global"
  @State private var filePath = ""
  @State private var approvalPolicy = "on-request"
  @State private var sandboxMode = "workspace-write"
  @State private var effort = ""
  @State private var webSearch = ""
  @State private var loading = false
  @State private var saving = false
  @State private var notice = ""
  @State private var failure = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Codex Permissions & Policy").font(.headline)
        Spacer()
        Picker("Scope", selection: $scope) {
          Text("Global (~/.codex)").tag("global")
          Text("Project (.codex)").tag("project")
        }
        .pickerStyle(.segmented)
        .frame(width: 240)
      }
      if !filePath.isEmpty {
        Text(filePath).font(.caption2.monospaced()).foregroundStyle(.secondary)
      }
      Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 8) {
        GridRow {
          Text("Approval policy").font(.caption.weight(.semibold))
          Picker("", selection: $approvalPolicy) {
            Text("on-request").tag("on-request")
            Text("untrusted").tag("untrusted")
            Text("never").tag("never")
          }.labelsHidden()
        }
        GridRow {
          Text("Sandbox mode").font(.caption.weight(.semibold))
          Picker("", selection: $sandboxMode) {
            Text("read-only").tag("read-only")
            Text("workspace-write").tag("workspace-write")
            Text("danger-full-access").tag("danger-full-access")
          }.labelsHidden()
        }
        GridRow {
          Text("Default effort").font(.caption.weight(.semibold))
          Picker("", selection: $effort) {
            Text("(Codex default)").tag("")
            ForEach(["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"], id: \.self) { level in
              Text(level).tag(level)
            }
          }.labelsHidden()
        }
        GridRow {
          Text("Web search").font(.caption.weight(.semibold))
          Picker("", selection: $webSearch) {
            Text("(Codex default)").tag("")
            Text("disabled").tag("disabled")
            Text("cached").tag("cached")
            Text("live").tag("live")
          }.labelsHidden()
        }
      }
      HStack {
        Button(saving ? "Saving…" : "Save to config.toml") { save() }
          .disabled(loading || saving || app.active)
        Button("Reload") { load() }.disabled(loading || saving)
        if !notice.isEmpty { Text(notice).font(.caption).foregroundStyle(.green) }
        if !failure.isEmpty { Text(failure).font(.caption).foregroundStyle(.orange) }
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
    .task(id: scope + "\n" + app.projectID) { load() }
  }

  private func load() {
    loading = true; failure = ""; notice = ""
    let activeScope = scope
    let project = app.projectID
    app.perform {
      defer { loading = false }
      do {
        let res = try await app.engine.call("vendor.permissions.get", [
          "vendor": "codex", "project": project, "scope": activeScope,
        ]) as? [String: Any] ?? [:]
        filePath = string(res, "path")
        let s = res["settings"] as? [String: Any] ?? [:]
        approvalPolicy = string(s, "approval_policy").isEmpty ? "on-request" : string(s, "approval_policy")
        sandboxMode = string(s, "sandbox_mode").isEmpty ? "workspace-write" : string(s, "sandbox_mode")
        effort = string(s, "model_reasoning_effort")
        webSearch = string(s, "web_search")
      } catch {
        failure = error.localizedDescription
      }
    }
  }

  private func save() {
    saving = true; failure = ""; notice = ""
    let activeScope = scope
    let project = app.projectID
    let changes: [String: Any] = [
      "approval_policy": approvalPolicy,
      "sandbox_mode": sandboxMode,
      "model_reasoning_effort": effort,
      "web_search": webSearch,
    ]
    app.perform {
      defer { saving = false }
      do {
        _ = try await app.engine.call("vendor.permissions.update", [
          "vendor": "codex", "project": project, "scope": activeScope, "changes": changes,
        ])
        notice = "Saved."
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}

struct CodexManagementCard: View {
  @EnvironmentObject var app: Workspace
  @State private var busyAction = false
  @State private var outputText = ""
  @State private var failure = ""
  @State private var mcpTarget = ""
  @State private var pluginTarget = ""
  @State private var featureTarget = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Codex CLI & Ecosystem Manager").font(.headline)
        Spacer()
        if busyAction { ProgressView().controlSize(.small) }
        Button("Update codex & refresh models") {
          runAction(category: "update", action: "update", refreshModelsAfter: true)
        }.disabled(busyAction || app.active)
      }
      Text("Manage Codex MCP servers, plugins, feature flags, remote control, Codex Cloud tasks, doctor, and CLI updates.")
        .font(.caption).foregroundStyle(.secondary)

      HStack(spacing: 8) {
        Text("Remote control").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        Button("Start") { runAction(category: "remote-control", action: "start") }.controlSize(.small).disabled(busyAction)
        Button("Pair code") { runAction(category: "remote-control", action: "pair") }.controlSize(.small).disabled(busyAction)
        Button("Stop") { runAction(category: "remote-control", action: "stop") }.controlSize(.small).disabled(busyAction)
        Spacer()
      }

      HStack(spacing: 6) {
        Text("MCP").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        TextField("server name or args", text: $mcpTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "mcp", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Login") { runAction(category: "mcp", action: "login", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Remove") { runAction(category: "mcp", action: "remove", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 6) {
        Text("Plugins").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        TextField("plugin[@marketplace]", text: $pluginTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "plugin", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Install") { runAction(category: "plugin", action: "add", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Remove") { runAction(category: "plugin", action: "remove", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 6) {
        Text("Features").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        TextField("feature flag name", text: $featureTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "features", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Enable") { runAction(category: "features", action: "enable", arguments: splitArgs(featureTarget)) }
          .controlSize(.small).disabled(busyAction || featureTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Disable") { runAction(category: "features", action: "disable", arguments: splitArgs(featureTarget)) }
          .controlSize(.small).disabled(busyAction || featureTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 8) {
        Text("Cloud & Tools").font(.caption.weight(.semibold)).frame(width: 100, alignment: .leading)
        Button("Cloud list") { runAction(category: "cloud", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Doctor") { runAction(category: "doctor", action: "doctor") }.controlSize(.small).disabled(busyAction)
        Button("Apply diff") { runAction(category: "apply", action: "apply") }.controlSize(.small).disabled(busyAction || app.active)
        Spacer()
      }

      if !outputText.isEmpty {
        ScrollView {
          Text(outputText).font(.caption.monospaced()).textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
        }.frame(maxHeight: 150).padding(8).outlinedSurface(radius: 6)
      }
      if !failure.isEmpty {
        Text(failure).font(.caption).foregroundStyle(.orange).textSelection(.enabled)
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
  }

  private func splitArgs(_ text: String) -> [String] {
    text.split(whereSeparator: { $0.isWhitespace }).map(String.init)
  }

  private func runAction(
    category: String,
    action: String,
    arguments: [String] = [],
    refreshModelsAfter: Bool = false
  ) {
    busyAction = true; failure = ""
    let project = app.projectID
    app.perform {
      defer { busyAction = false }
      do {
        let start = try await app.engine.call("vendor.action.start", [
          "vendor": "codex", "project": project,
          "category": category, "action": action, "arguments": arguments,
        ]) as? [String: Any] ?? [:]
        let opID = string(start, "id")
        guard !opID.isEmpty else { throw EngineError(message: "Could not start Codex action.") }
        for _ in 0..<240 {
          let poll = try await app.engine.call("connect.auth.poll", ["id": opID]) as? [String: Any] ?? [:]
          let state = string(poll, "state")
          if state == "completed" {
            let res = poll["result"] as? [String: Any] ?? [:]
            outputText = string(res, "text")
            if refreshModelsAfter { await app.checkManagedConnection() }
            return
          }
          if state != "running" {
            throw EngineError(message: (poll["messages"] as? [String] ?? []).last ?? "Codex action failed.")
          }
          try await Task.sleep(for: .milliseconds(250))
        }
        throw EngineError(message: "Codex action timed out.")
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}

// MARK: - Grok Subscription Card, Permissions Editor & Ecosystem Manager

struct GrokSubscriptionCard: View {
  @EnvironmentObject var app: Workspace
  let catalog: [String: Any]
  let canRun: Bool

  var body: some View {
    let isCLILoop = string(catalog, "runtime") == "grok-cli"
    let cliID = app.harnesses.first { string($0, "runtime") == "grok-cli" }
      .map { string($0, "id") } ?? "connection:grok-cli"
    let acpID = app.harnesses.first {
      let id = string($0, "id")
      return id == "acp:grok" || string($0, "agent_id") == "grok"
    }.map { string($0, "id") } ?? "acp:grok"

    VStack(alignment: .leading, spacing: 10) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("xAI / SuperGrok Subscription · Grok Paths").font(.headline)
          Text("Uses your `grok login` account automatically. Switch between Grok CLI loop and Grok Build ACP without re-authenticating.")
            .font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
      }
      HStack(alignment: .top, spacing: 10) {
        VStack(alignment: .leading, spacing: 6) {
          HStack {
            Text("Grok CLI Loop").font(.subheadline.weight(.semibold))
            if isCLILoop {
              Text("Active").font(.caption2.weight(.semibold)).foregroundStyle(.green)
            }
          }
          Text("Streaming `grok -p --output-format streaming-json` loop with `--reasoning-effort`, `--permission-mode`, `--sandbox`, `--add-dir`, `--worktree`, and bundled skills.")
            .font(.caption).foregroundStyle(.secondary)
          if !isCLILoop {
            Button("Use Grok CLI Loop") {
              app.chooseHarness(cliID)
              app.perform { await app.checkManagedConnection() }
            }.controlSize(.small).disabled(!canRun)
          }
        }
        .padding(10).frame(maxWidth: .infinity, alignment: .leading).outlinedSurface(radius: 6)

        VStack(alignment: .leading, spacing: 6) {
          HStack {
            Text("Grok Build ACP (`grok agent stdio`)").font(.subheadline.weight(.semibold))
            if !isCLILoop {
              Text("Active").font(.caption2.weight(.semibold)).foregroundStyle(.green)
            }
          }
          Text("Official xAI ACP server with interactive per-tool permission cards, live slash commands, and session controls.")
            .font(.caption).foregroundStyle(.secondary)
          if isCLILoop {
            Button("Use Grok Build ACP") {
              app.chooseHarness(acpID)
              app.perform { await app.checkManagedConnection() }
            }.controlSize(.small).disabled(!canRun)
          }
        }
        .padding(10).frame(maxWidth: .infinity, alignment: .leading).outlinedSurface(radius: 6)
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
  }
}

struct GrokPermissionsEditorView: View {
  @EnvironmentObject var app: Workspace
  @State private var scope = "global"
  @State private var filePath = ""
  @State private var permissionMode = "default"
  @State private var effort = ""
  @State private var allowRulesText = ""
  @State private var denyRulesText = ""
  @State private var askRulesText = ""
  @State private var loading = false
  @State private var saving = false
  @State private var notice = ""
  @State private var failure = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Grok Permissions & Policy").font(.headline)
        Spacer()
        Picker("Scope", selection: $scope) {
          Text("Global (~/.grok)").tag("global")
          Text("Project (.grok)").tag("project")
        }
        .pickerStyle(.segmented)
        .frame(width: 240)
      }
      if !filePath.isEmpty {
        Text(filePath).font(.caption2.monospaced()).foregroundStyle(.secondary)
      }
      Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 8) {
        GridRow {
          Text("Permission mode").font(.caption.weight(.semibold))
          Picker("", selection: $permissionMode) {
            ForEach(["default", "ask", "auto", "always-approve"], id: \.self) { mode in
              Text(mode).tag(mode)
            }
          }.labelsHidden()
        }
        GridRow {
          Text("Default effort").font(.caption.weight(.semibold))
          Picker("", selection: $effort) {
            Text("(Grok default)").tag("")
            ForEach(["low", "medium", "high", "xhigh"], id: \.self) { level in
              Text(level).tag(level)
            }
          }.labelsHidden()
        }
        GridRow {
          Text("Allow rules").font(.caption.weight(.semibold))
          TextField("e.g. Bash(git status), Read", text: $allowRulesText).controlSize(.large).textFieldStyle(.roundedBorder)
        }
        GridRow {
          Text("Deny rules").font(.caption.weight(.semibold))
          TextField("e.g. Bash(rm -rf*), WebFetch", text: $denyRulesText).controlSize(.large).textFieldStyle(.roundedBorder)
        }
        GridRow {
          Text("Ask rules").font(.caption.weight(.semibold))
          TextField("e.g. Bash(git push*), Write", text: $askRulesText).controlSize(.large).textFieldStyle(.roundedBorder)
        }
      }
      HStack {
        Button(saving ? "Saving…" : "Save to config.toml") { save() }
          .disabled(loading || saving || app.active)
        Button("Reload") { load() }.disabled(loading || saving)
        if !notice.isEmpty { Text(notice).font(.caption).foregroundStyle(.green) }
        if !failure.isEmpty { Text(failure).font(.caption).foregroundStyle(.orange) }
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
    .task(id: scope + "\n" + app.projectID) { load() }
  }

  private func parseCSV(_ text: String) -> [String] {
    text.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
  }

  private func load() {
    loading = true; failure = ""; notice = ""
    let activeScope = scope
    let project = app.projectID
    app.perform {
      defer { loading = false }
      do {
        let res = try await app.engine.call("vendor.permissions.get", [
          "vendor": "grok", "project": project, "scope": activeScope,
        ]) as? [String: Any] ?? [:]
        filePath = string(res, "path")
        let s = res["settings"] as? [String: Any] ?? [:]
        permissionMode = string(s, "permission_mode").isEmpty ? "default" : string(s, "permission_mode")
        effort = string(s, "reasoning_effort")
        allowRulesText = (s["allow"] as? [String] ?? []).joined(separator: ", ")
        denyRulesText = (s["deny"] as? [String] ?? []).joined(separator: ", ")
        askRulesText = (s["ask"] as? [String] ?? []).joined(separator: ", ")
      } catch {
        failure = error.localizedDescription
      }
    }
  }

  private func save() {
    saving = true; failure = ""; notice = ""
    let activeScope = scope
    let project = app.projectID
    let changes: [String: Any] = [
      "permission_mode": permissionMode,
      "reasoning_effort": effort,
      "allow": parseCSV(allowRulesText),
      "deny": parseCSV(denyRulesText),
      "ask": parseCSV(askRulesText),
    ]
    app.perform {
      defer { saving = false }
      do {
        _ = try await app.engine.call("vendor.permissions.update", [
          "vendor": "grok", "project": project, "scope": activeScope, "changes": changes,
        ])
        notice = "Saved."
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}

struct GrokManagementCard: View {
  @EnvironmentObject var app: Workspace
  @State private var busyAction = false
  @State private var outputText = ""
  @State private var failure = ""
  @State private var mcpTarget = ""
  @State private var pluginTarget = ""
  @State private var sessionSearch = ""
  @State private var worktreeTarget = ""
  @State private var sessions: [[String: Any]] = []

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Grok CLI & Ecosystem Manager").font(.headline)
        Spacer()
        if busyAction { ProgressView().controlSize(.small) }
        Button("Check update") {
          runAction(category: "update", action: "check", arguments: ["--check"])
        }.controlSize(.small).disabled(busyAction)
        Button("Update grok & refresh models") {
          runAction(category: "update", action: "update", refreshModelsAfter: true)
        }.disabled(busyAction || app.active)
      }
      Text("Manage Grok MCP servers, plugins, saved sessions, git worktrees, memory, inspect, doctor, and CLI updates.")
        .font(.caption).foregroundStyle(.secondary)

      HStack(spacing: 6) {
        Text("MCP").font(.caption.weight(.semibold)).frame(width: 90, alignment: .leading)
        TextField("server name or add args", text: $mcpTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "mcp", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Doctor") { runAction(category: "mcp", action: "doctor") }.controlSize(.small).disabled(busyAction)
        Button("Add") { runAction(category: "mcp", action: "add", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Enable") { runAction(category: "mcp", action: "enable", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Disable") { runAction(category: "mcp", action: "disable", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Remove") { runAction(category: "mcp", action: "remove", arguments: splitArgs(mcpTarget)) }
          .controlSize(.small).disabled(busyAction || mcpTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 6) {
        Text("Plugins").font(.caption.weight(.semibold)).frame(width: 90, alignment: .leading)
        TextField("plugin name, path, or git URL", text: $pluginTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "plugin", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Install") { runAction(category: "plugin", action: "install", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Uninstall") { runAction(category: "plugin", action: "uninstall", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Update") { runAction(category: "plugin", action: "update", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction)
        Button("Enable") { runAction(category: "plugin", action: "enable", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Disable") { runAction(category: "plugin", action: "disable", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Validate") { runAction(category: "plugin", action: "validate", arguments: splitArgs(pluginTarget)) }
          .controlSize(.small).disabled(busyAction || pluginTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 6) {
        Text("Sessions").font(.caption.weight(.semibold)).frame(width: 90, alignment: .leading)
        TextField("keyword or session ID", text: $sessionSearch).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "sessions", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Search") { runAction(category: "sessions", action: "search", arguments: splitArgs(sessionSearch)) }
          .controlSize(.small).disabled(busyAction || sessionSearch.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("Delete…") {
          let target = sessionSearch.trimmingCharacters(in: .whitespaces)
          guard !target.isEmpty,
                app.confirm("Delete Grok session \(target)?", "Runs `grok sessions delete \(target)`.", button: "Delete") else { return }
          runAction(category: "sessions", action: "delete", arguments: splitArgs(target))
        }.controlSize(.small).disabled(busyAction || sessionSearch.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 6) {
        Text("Worktrees").font(.caption.weight(.semibold)).frame(width: 90, alignment: .leading)
        TextField("worktree name or path", text: $worktreeTarget).controlSize(.large).textFieldStyle(.roundedBorder)
        Button("List") { runAction(category: "worktree", action: "list") }.controlSize(.small).disabled(busyAction)
        Button("Show") { runAction(category: "worktree", action: "show", arguments: splitArgs(worktreeTarget)) }
          .controlSize(.small).disabled(busyAction || worktreeTarget.trimmingCharacters(in: .whitespaces).isEmpty)
        Button("GC preview") { runAction(category: "worktree", action: "gc", arguments: ["--max-age", "7d", "--dry-run"]) }
          .controlSize(.small).disabled(busyAction)
        Button("Remove…") {
          let target = worktreeTarget.trimmingCharacters(in: .whitespaces)
          guard !target.isEmpty,
                app.confirm("Remove Grok worktree \(target)?", "Runs `grok worktree rm \(target)`.", button: "Remove") else { return }
          runAction(category: "worktree", action: "rm", arguments: splitArgs(target))
        }.controlSize(.small).disabled(busyAction || worktreeTarget.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack(spacing: 8) {
        Text("Diagnostics").font(.caption.weight(.semibold)).frame(width: 90, alignment: .leading)
        Button("Inspect") { runAction(category: "inspect", action: "inspect") }.controlSize(.small).disabled(busyAction)
        Button("Doctor") { runAction(category: "doctor", action: "doctor") }.controlSize(.small).disabled(busyAction)
        Button("Disk usage") { runAction(category: "du", action: "du") }.controlSize(.small).disabled(busyAction)
        Button("Clear memory…") {
          guard app.confirm("Clear Grok workspace memory?", "Runs `grok memory clear`.", button: "Clear") else { return }
          runAction(category: "memory", action: "clear")
        }.controlSize(.small).disabled(busyAction)
        Spacer()
      }

      if !sessions.isEmpty {
        LazyVStack(alignment: .leading, spacing: 4) {
          ForEach(sessions.prefix(12), id: \.projectRowID) { row in
            let id = string(row, "id")
            HStack(spacing: 8) {
              Text(id).font(.caption.monospaced()).lineLimit(1)
              Text(string(row, "summary")).font(.caption).foregroundStyle(.secondary).lineLimit(1)
              Spacer()
              Button("Copy ID") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(id, forType: .string)
                app.notice = "Copied Grok session ID \(id)"
              }.controlSize(.mini)
              Button("Delete…") {
                guard app.confirm("Delete Grok session \(id)?", "Runs `grok sessions delete \(id)`.", button: "Delete") else { return }
                runAction(category: "sessions", action: "delete", arguments: [id])
              }.controlSize(.mini).disabled(busyAction)
            }.padding(.vertical, 2)
          }
        }.padding(8).outlinedSurface(radius: 6)
      }

      if !outputText.isEmpty {
        ScrollView {
          Text(outputText).font(.caption.monospaced()).textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
        }.frame(maxHeight: 150).padding(8).outlinedSurface(radius: 6)
      }
      if !failure.isEmpty {
        Text(failure).font(.caption).foregroundStyle(.orange).textSelection(.enabled)
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
  }

  private func splitArgs(_ text: String) -> [String] {
    text.split(whereSeparator: { $0.isWhitespace }).map(String.init)
  }

  private func runAction(
    category: String,
    action: String,
    arguments: [String] = [],
    refreshModelsAfter: Bool = false
  ) {
    busyAction = true; failure = ""
    let project = app.projectID
    app.perform {
      defer { busyAction = false }
      do {
        let start = try await app.engine.call("vendor.action.start", [
          "vendor": "grok", "project": project,
          "category": category, "action": action, "arguments": arguments,
        ]) as? [String: Any] ?? [:]
        let opID = string(start, "id")
        guard !opID.isEmpty else { throw EngineError(message: "Could not start Grok action.") }
        for _ in 0..<240 {
          let poll = try await app.engine.call("connect.auth.poll", ["id": opID]) as? [String: Any] ?? [:]
          let state = string(poll, "state")
          if state == "completed" {
            let res = poll["result"] as? [String: Any] ?? [:]
            outputText = string(res, "text")
            if let rows = res["sessions"] as? [[String: Any]] {
              sessions = rows
            }
            if refreshModelsAfter { await app.checkManagedConnection() }
            return
          }
          if state != "running" {
            throw EngineError(message: (poll["messages"] as? [String] ?? []).last ?? "Grok action failed.")
          }
          try await Task.sleep(for: .milliseconds(250))
        }
        throw EngineError(message: "Grok action timed out.")
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}
