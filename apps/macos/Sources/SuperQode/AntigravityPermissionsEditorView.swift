import SwiftUI

/// Native editor for Antigravity's settings.json permissions and policy controls.
/// Shared by both Google-subscription paths: Path A (`antigravity-cli` loop) and Path B (`agy acp`).
struct AntigravityPermissionsEditorView: View {
  @EnvironmentObject var app: Workspace
  @State private var scope = "global"
  @State private var snapshot: [String: Any] = [:]
  @State private var loading = false
  @State private var saving = false
  @State private var statusMessage = ""
  @State private var failure = ""
  @State private var newRuleBucket = "allow"
  @State private var newRulePattern = ""

  private var agentMode: String { string(snapshot, "agentMode", "auto") }
  private var toolPermission: String { string(snapshot, "toolPermission", "request-review") }
  private var artifactPolicy: String { string(snapshot, "artifactReviewPolicy", "asks-for-review") }
  private var queuedMessages: String { string(snapshot, "queuedMessages", "queue") }
  private var enableSandbox: Bool { (snapshot["enableTerminalSandbox"] as? Bool) ?? false }
  private var allowNonWorkspace: Bool { (snapshot["allowNonWorkspaceAccess"] as? Bool) ?? false }
  private var workspaceTrusted: Bool { (snapshot["workspaceTrusted"] as? Bool) ?? false }
  private var permissionsDict: [String: Any] { snapshot["permissions"] as? [String: Any] ?? [:] }
  private var settingsPath: String { string(snapshot, "path") }

  private func rules(for bucket: String) -> [String] {
    permissionsDict[bucket] as? [String] ?? []
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        VStack(alignment: .leading, spacing: 2) {
          Text("Antigravity permissions & policy").font(.headline)
          Text("Edits native Antigravity settings directly. Applies to both the CLI subscription loop and ACP (`agy acp`).")
            .font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        if !app.projectID.isEmpty {
          Picker("Scope", selection: $scope) {
            Text("Global").tag("global")
            Text("Project").tag("project")
          }.pickerStyle(.segmented).frame(width: 150)
        }
        Button("Reload") { load() }.disabled(loading || saving)
      }

      if !settingsPath.isEmpty {
        Text(settingsPath)
          .font(.caption2.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
      }

      if loading && snapshot.isEmpty {
        HStack(spacing: 8) {
          ProgressView().controlSize(.small)
          Text("Loading Antigravity permissions…").font(.caption).foregroundStyle(.secondary)
        }
      } else {
        Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 10) {
          GridRow {
            Text("Default mode").font(.caption).foregroundStyle(.secondary)
            Picker("", selection: Binding(
              get: { agentMode },
              set: { save(["agentMode": $0]) }
            )) {
              Text("Default (Ask)").tag("default")
              Text("Auto").tag("auto")
              Text("Accept edits").tag("accept-edits")
              Text("Plan").tag("plan")
            }.labelsHidden().disabled(saving)
          }
          GridRow {
            Text("Tool permission").font(.caption).foregroundStyle(.secondary)
            Picker("", selection: Binding(
              get: { toolPermission },
              set: { save(["toolPermission": $0]) }
            )) {
              Text("Request review").tag("request-review")
              Text("Proceed in sandbox").tag("proceed-in-sandbox")
              Text("Always proceed").tag("always-proceed")
              Text("Strict").tag("strict")
            }.labelsHidden().disabled(saving)
          }
          GridRow {
            Text("Artifact review").font(.caption).foregroundStyle(.secondary)
            Picker("", selection: Binding(
              get: { artifactPolicy },
              set: { save(["artifactReviewPolicy": $0]) }
            )) {
              Text("Asks for review").tag("asks-for-review")
              Text("Request review").tag("request-review")
              Text("Always proceed").tag("always-proceed")
            }.labelsHidden().disabled(saving)
          }
          GridRow {
            Text("Queued messages").font(.caption).foregroundStyle(.secondary)
            Picker("", selection: Binding(
              get: { queuedMessages },
              set: { save(["queuedMessages": $0]) }
            )) {
              Text("Queue until turn completes").tag("queue")
              Text("Send immediately").tag("send-immediately")
            }.labelsHidden().disabled(saving)
          }
        }

        VStack(alignment: .leading, spacing: 6) {
          Toggle("Terminal sandbox (`enableTerminalSandbox`)", isOn: Binding(
            get: { enableSandbox },
            set: { save(["enableTerminalSandbox": $0]) }
          )).disabled(saving)
          Toggle("Allow non-workspace file access (`allowNonWorkspaceAccess`)", isOn: Binding(
            get: { allowNonWorkspace },
            set: { save(["allowNonWorkspaceAccess": $0]) }
          )).disabled(saving)
          if scope == "global" && !app.projectID.isEmpty {
            Toggle("Trust current workspace in Antigravity", isOn: Binding(
              get: { workspaceTrusted },
              set: { save(["trustWorkspace": $0]) }
            )).disabled(saving)
          }
        }.font(.callout)

        Divider()

        Text("Permission rules (allow / ask / deny)").font(.subheadline.weight(.semibold))
        HStack(spacing: 8) {
          Picker("Rule type", selection: $newRuleBucket) {
            Text("Allow").tag("allow")
            Text("Ask").tag("ask")
            Text("Deny").tag("deny")
          }.labelsHidden().frame(width: 90).disabled(saving)
          TextField("e.g. command(pytest), file(/tmp/*), url(https://docs.*)", text: $newRulePattern).controlSize(.large)
            .textFieldStyle(.roundedBorder)
            .disabled(saving)
          Button("Add rule") {
            let pattern = newRulePattern.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !pattern.isEmpty else { return }
            newRulePattern = ""
            save(["addRule": ["bucket": newRuleBucket, "pattern": pattern]])
          }.disabled(saving || newRulePattern.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }

        ForEach(["allow", "ask", "deny"], id: \.self) { bucket in
          let items = rules(for: bucket)
          if !items.isEmpty {
            VStack(alignment: .leading, spacing: 4) {
              Text(bucket.uppercased())
                .font(.caption2.weight(.semibold))
                .foregroundStyle(bucket == "deny" ? .red : bucket == "ask" ? .orange : .green)
              ForEach(items, id: \.self) { pattern in
                HStack {
                  Text(pattern).font(.caption.monospaced()).textSelection(.enabled)
                  Spacer()
                  Button {
                    save(["removeRule": ["bucket": bucket, "pattern": pattern]])
                  } label: {
                    Image(systemName: "trash").font(.caption)
                  }.buttonStyle(.borderless).disabled(saving)
                }.padding(.vertical, 2)
              }
            }
          }
        }
      }

      if !statusMessage.isEmpty {
        Text(statusMessage).font(.caption).foregroundStyle(.secondary)
      }
      if !failure.isEmpty {
        Text(failure).font(.caption).foregroundStyle(.orange).textSelection(.enabled)
      }
    }
    .padding(12)
    .outlinedSurface(radius: 8)
    .task(id: scope + "\n" + app.projectID) { load() }
  }

  private func load() {
    loading = true
    failure = ""
    let currentScope = scope
    let project = app.projectID
    app.perform {
      defer { loading = false }
      do {
        let result = try await app.engine.call("antigravity.permissions.get", [
          "project": project,
          "scope": currentScope,
        ]) as? [String: Any] ?? [:]
        if currentScope == scope && project == app.projectID {
          snapshot = result
        }
      } catch {
        if currentScope == scope && project == app.projectID {
          failure = error.localizedDescription
        }
      }
    }
  }

  private func save(_ changes: [String: Any]) {
    saving = true
    failure = ""
    statusMessage = ""
    let currentScope = scope
    let project = app.projectID
    app.perform {
      defer { saving = false }
      do {
        let result = try await app.engine.call("antigravity.permissions.update", [
          "project": project,
          "scope": currentScope,
          "changes": changes,
        ]) as? [String: Any] ?? [:]
        if currentScope == scope && project == app.projectID {
          snapshot = result
          statusMessage = "Saved to Antigravity \(currentScope) settings."
        }
      } catch {
        if currentScope == scope && project == app.projectID {
          failure = error.localizedDescription
        }
      }
    }
  }
}
