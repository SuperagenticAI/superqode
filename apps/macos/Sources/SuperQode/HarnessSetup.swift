import SwiftUI

/// Agent-owned runtimes can advertise their own search tools. Only show
/// SuperQode setup for a native harness, including a project or Studio one.
func isSuperQodeHarness(_ id: String, harnesses: [[String: Any]]) -> Bool {
  guard !id.isEmpty, id != "disconnected",
        !["acp:", "connection:", "remote:", "attach:", "vendor-key:", "superagentos:", "local-harness:"]
          .contains(where: { id.hasPrefix($0) }) else { return false }
  let row = harnesses.first { string($0, "id") == id } ?? [:]
  guard string(row, "desktop_kind").isEmpty else { return false }
  switch string(row, "runtime") {
  case "builtin", "rlm", "rlm-code", "codegem", "pipy": return true
  case "":
    return HarnessIdentity.superqodeHarnesses.contains(id) || id.hasPrefix("rlm-")
      || row["supports_web_search"] as? Bool == true || (row["tools"] as? [String])?.contains("web_search") == true
  default: return false
  }
}

/// An explicit picker action carries its own ID, even when the current
/// selection doesn't change. Restoring a route never presents this sheet.
struct HarnessSetupRequest: Identifiable {
  let id: String
  let onUseMac: @MainActor () -> Void

  @MainActor init?(_ id: String, in app: Workspace, onUseMac: @escaping @MainActor () -> Void = {}) {
    guard app.connected, app.connectionReturnSection.isEmpty,
          isSuperQodeHarness(id, harnesses: app.harnesses) else { return nil }
    self.id = id
    self.onUseMac = onUseMac
  }
}

/// The button and Return share a single guarded action. Keep the key out of
/// the parent sheet when switching providers or leaving the key entry step.
struct SearchKeyEntry: View {
  let provider: String
  let keyURL: String
  let enabled: Bool
  let save: (String) -> Void
  @State private var key = ""
  @FocusState private var focused: Bool

  private var trimmed: String { key.trimmingCharacters(in: .whitespacesAndNewlines) }
  private func submit() {
    guard enabled, !trimmed.isEmpty else { return }
    save(trimmed)
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 10) {
        SecureField("Enter your " + provider + " API key", text: $key)
          .textFieldStyle(.roundedBorder).controlSize(.large)
          .focused($focused)
          .onSubmit(submit)
          .accessibilityIdentifier("searchSetup.key")
        nativeButton("searchSetup.saveKey", action: submit, title: "Save & Use", highlighted: true) {
          Text("Save & Use").lineLimit(1)
        }.fixedSize().disabled(trimmed.isEmpty)
      }
      HStack {
        Text("Saves to macOS Keychain and switches to \(provider). Provider charges may apply.")
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        Spacer(minLength: 4)
        if let url = URL(string: keyURL), url.scheme == "https" {
          Link("Get key ↗", destination: url).fixedSize()
        }
      }.font(.callout)
    }
    .disabled(!enabled)
    .onAppear { focused = true }
  }
}

/// The initial selection reflects what the engine would actually use. With no
/// explicit change, keep Auto (including its fallback rules) and any saved keys.
struct HarnessSetup: View {
  @EnvironmentObject private var app: Workspace
  @Environment(\.dismiss) private var dismiss
  let harnessID: String
  var showsDestination = true
  var onUseMac: @MainActor () -> Void = {}
  @State private var destination = ThreadDestination()
  @State private var showingSettings = false
  @State private var report: [String: Any] = [:]
  @State private var selection = ""
  @State private var failure = ""
  @State private var loading = false
  @State private var saving = false

  private var rows: [[String: Any]] { report["providers"] as? [[String: Any]] ?? [] }
  private var offersSearch: Bool {
    harnessUsesWebSearch(harnessID, harnesses: app.harnesses)
  }
  private var panelHeight: CGFloat {
    if destination.target.guest {
      return destination.target.machines.count > 2 || destination.clients.count(where: { $0.ready }) == 4 ? 768 : 704
    }
    guard offersSearch else { return 302 }
    let extra: CGFloat = needsKey ? 120 : (selection.isEmpty && string(report, "warning").isEmpty ? 0 : 38)
    return (showsDestination ? 546 : 364) + extra
  }
  private var effective: String { string(report, "effective") }
  private var selectedRow: [String: Any] { rows.first { string($0, "id") == selection } ?? [:] }
  private var needsKey: Bool {
    selectedRow["needs_key"] as? Bool == true && selectedRow["key_set"] as? Bool != true
  }
  private var provider: String { webSearchProviderLabel(selection) }
  private var name: String {
    string(app.harnesses.first { string($0, "id") == harnessID } ?? [:], "name", harnessID.capitalized)
  }
  private var action: String {
    if selection.isEmpty { return showsDestination ? "Continue" : "Done" }
    return "Use " + provider
  }

  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 10) {
        if destination.target.guest {
          Image(systemName: "lock.shield.fill").font(.title).foregroundStyle(Brand.gradient).frame(width: 32, height: 32)
          Text("SuperagentOS setup").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        } else {
          HarnessBadge(id: harnessID, size: 32)
          Text(showsDestination ? name + " setup" : "Web search for " + name)
            .font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        }
        Spacer()
        DestinationCloseButton { dismiss() }.disabled(saving)
      }.padding(.horizontal, 20).padding(.vertical, 14)
      Divider()
      ScrollView {
        VStack(alignment: .leading, spacing: 12) {
          if showsDestination {
            ThreadDestinationOptions(destination: $destination, harnessSetup: true)
              .disabled(saving)
          }
          if offersSearch && !destination.target.guest {
            if showsDestination {
              Divider()
              HStack {
                Label("Web search", systemImage: "globe").font(.title3.weight(.semibold))
                Text("Optional").font(.callout).foregroundStyle(.secondary)
              }
            }
            providerOptions
          }
        }.frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 20).padding(.vertical, 16)
      }
      Divider()
      if destination.target.guest {
        ThreadGuestConfirmation(destination: $destination, backToHarness: name) { guest in
          app.chooseThreadGuest(guest)
          app.finishConnectionSelection()
          dismiss()
        }.padding(.horizontal, 18).padding(.vertical, 12)
      } else {
        if needsKey {
          SearchKeyEntry(provider: provider, keyURL: string(selectedRow, "key_url"),
                         enabled: app.connected && !loading && !saving) { commit(key: $0) }
            .id(selection)
            .padding(.horizontal, 18).padding(.top, 14)
        }
        searchFooter
      }
    }
    .frame(width: min(610, (NSScreen.main?.visibleFrame.width ?? 800) - 120),
           height: min(panelHeight, (NSScreen.main?.visibleFrame.height ?? 800) - 120))
    .background(Color.qPanel)
    .interactiveDismissDisabled(saving)
    .sheet(isPresented: $showingSettings) { searchSettings }
    .task(id: showingSettings) { await loadStatus() }
  }

  private var searchFooter: some View {
    HStack {
      if offersSearch {
        Button("All search settings…") { showingSettings = true }
          .buttonStyle(.borderless).disabled(loading || saving)
          .help("Manage saved keys, choose Auto or test a provider")
      }
      if saving { ProgressView().controlSize(.small) }
      Spacer()
      if offersSearch && (!selection.isEmpty || loading) {
        let cancel = showsDestination ? "Skip" : "Cancel"
        nativeButton("searchSetup.skip", action: acceptMac, title: cancel) { Text(cancel) }
          .disabled(saving)
      }
      if !needsKey {
        nativeButton("searchSetup.continue", action: { commit() }, title: action, highlighted: true) { Text(action) }
          .disabled(saving || loading || (!selection.isEmpty && !app.connected))
      }
    }.padding(.horizontal, 18).padding(.vertical, 12)
  }

  private var searchSettings: some View {
    VStack(spacing: 0) {
      HStack {
        Label("Web search settings", systemImage: "globe").font(.title2.weight(.semibold))
        Spacer()
        Button("Done") { showingSettings = false }.keyboardShortcut(.cancelAction)
      }.padding(18)
      Divider()
      WebSearchSettingsView()
    }
    .frame(width: min(650, (NSScreen.main?.visibleFrame.width ?? 850) - 100),
           height: min(690, (NSScreen.main?.visibleFrame.height ?? 850) - 100))
  }

  private func loadStatus() async {
    guard offersSearch, !showingSettings else { return }
    selection = ""
    failure = ""
    loading = true
    defer { loading = false }
    await app.restoreWebSearchKeys()
    do {
      let status = try await app.engine.call("connect.websearch.status", timeout: .seconds(6))
      guard !Task.isCancelled else { return }
      report = status as? [String: Any] ?? [:]
      guard !rows.isEmpty else { throw EngineError(message: "Missing search providers.") }
      app.webSearchStatus = report
    } catch {
      failure = "Couldn’t load search providers. Continue with your existing settings or try again from the prompt box."
    }
  }

  @ViewBuilder private var providerOptions: some View {
    if loading {
      ProgressView("Checking search providers…")
    } else if !rows.isEmpty {
      Text(summary).font(.body).fixedSize(horizontal: false, vertical: true)
      LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 10)], spacing: 10) {
        ForEach(["duckduckgo", "exa", "parallel", "zai"], id: \.self) { id in
          if let row = rows.first(where: { string($0, "id") == id }) {
            option(id, row: row)
          }
        }
      }
      if !selection.isEmpty {
        Text(webSearchProviderTagline(selection)).font(.callout).foregroundStyle(.secondary)
      } else if !string(report, "warning").isEmpty {
        Text(string(report, "warning")).font(.callout).foregroundStyle(.orange)
      }
      Text("Applies to new runs across projects. Change it anytime from Search in the prompt box.")
        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }
    if !failure.isEmpty {
      Text(failure).font(.callout).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
    }
  }

  private var summary: String {
    if effective == "duckduckgo" {
      return "DuckDuckGo works without an API key. Choose another provider to switch."
    }
    let mode = string(report, "selected") == "auto" ? "Auto currently uses " : "Currently using "
    return mode + webSearchProviderLabel(effective) + ". Choose another provider to switch."
  }

  private func option(_ id: String, row: [String: Any]) -> some View {
    let active = (selection.isEmpty ? effective : selection) == id
    let status = id == "duckduckgo" ? "No key needed" :
      (row["ready"] as? Bool == true ? "Key configured" : "Add API key")
    return nativeButton("searchSetup." + id, action: {
      let alreadySelected = string(report, "selected") == id && effective == id
      selection = selection == id || alreadySelected ? "" : id
      failure = ""
    }, padded: false, title: [webSearchProviderLabel(id), status, active ? "selected" : ""].joined(separator: " ")) {
      HStack(spacing: 10) {
        SearchProviderMark(id: id, size: 30)
        VStack(alignment: .leading, spacing: 3) {
          Text(webSearchProviderLabel(id)).font(.headline)
          Text(status).font(.callout).foregroundStyle(.secondary)
        }
        Spacer(minLength: 0)
        Image(systemName: active ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(active ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary.opacity(0.55)))
      }
      .padding(12).frame(minHeight: 64)
      .background(.primary.opacity(active ? 0.09 : 0.04), in: RoundedRectangle(cornerRadius: 10))
    }.disabled(saving)
  }

  private func acceptMac() {
    onUseMac()
    dismiss()
  }

  private func commit(key: String = "") {
    guard !saving, !loading else { return }
    guard !selection.isEmpty else { acceptMac(); return }
    let id = selection
    let saveKey = needsKey
    guard app.connected, !saveKey || !key.isEmpty else { return }
    saving = true
    failure = ""
    Task {
      defer { saving = false }
      do {
        if saveKey {
          report = try await app.saveWebSearchKey(key, for: id)
        }
        guard selectedRow["ready"] as? Bool == true else {
          failure = provider + " needs more setup in Settings → Web Search."
          return
        }
        let updated = try await app.engine.call("connect.websearch.provider", ["provider": id])
        guard let result = updated as? [String: Any], string(result, "effective") == id else {
          failure = "Couldn’t confirm the new provider. Check Settings → Web Search."
          await app.refreshWebSearchStatus()
          return
        }
        app.webSearchStatus = result
        acceptMac()
      } catch {
        failure = error.localizedDescription
      }
    }
  }
}
