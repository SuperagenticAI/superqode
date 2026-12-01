import SwiftUI

/// Readable name for a web search provider id returned by the engine.
func webSearchProviderLabel(_ id: String) -> String {
  switch id {
  case "exa": return "Exa"
  case "parallel": return "Parallel"
  case "duckduckgo": return "DuckDuckGo"
  case "auto": return "Auto"
  default: return id
  }
}

/// Tool result title. Web search (and provider-extracted web fetch) results name the provider that answered.
func toolResultTitle(_ payload: [String: Any], fallback: String = "Tool result") -> String {
  let name = string(payload, "tool_name", fallback)
  let metadata = payload["metadata"] as? [String: Any] ?? [:]
  if name == "web_search" {
    let provider = string(metadata, "provider")
    return provider.isEmpty ? name : name + " · via " + webSearchProviderLabel(provider)
  }
  if name == "web_fetch" {
    let provider = string(metadata, "extract_provider")
    return provider.isEmpty ? name : name + " · via " + webSearchProviderLabel(provider)
  }
  return name
}

extension Workspace {
  /// Hand web search keys saved in Keychain to the local engine for this session.
  func restoreWebSearchKeys() async {
    for provider in UserDefaults.standard.stringArray(forKey: "nativeWebSearchKeys") ?? [] {
      guard ["exa", "parallel"].contains(provider) else { continue }
      if let key = try? credentialStore.read("websearch:" + provider, prompt: false) {
        _ = try? await engine.call("connect.websearch.key", ["provider": provider, "key": key])
      }
    }
  }

  /// Refresh which provider a Workbench or SystemOne run will call. Does not return the key.
  func refreshWebSearchStatus() async {
    guard connected else {
      webSearchStatus = [:]
      return
    }
    await restoreWebSearchKeys()
    if let report = try? await engine.call("connect.websearch.status") as? [String: Any] {
      webSearchStatus = report
    }
  }
}

/// True when this harness includes SuperQode's web_search tool.
func harnessUsesWebSearch(_ id: String, harnesses: [[String: Any]] = []) -> Bool {
  if let match = harnesses.first(where: { string($0, "id") == id }),
     let tools = match["tools"] as? [String] {
    return tools.contains("web_search")
  }
  return id == "workbench" || id == "systemone"
}

/// One line when the selected harness will call Exa or Parallel with the saved key.
func webSearchInUseLine(_ status: [String: Any], harnessID: String, harnesses: [[String: Any]] = []) -> String {
  guard harnessUsesWebSearch(harnessID, harnesses: harnesses) else { return "" }
  let effective = string(status, "effective")
  guard effective == "exa" || effective == "parallel" else { return "" }
  let rows = status["providers"] as? [[String: Any]] ?? []
  guard rows.first(where: { string($0, "id") == effective })?["key_set"] as? Bool == true else { return "" }
  return "Web search uses your " + webSearchProviderLabel(effective) + " API key"
}

/// Compact note for the harness list and the prompt. The key itself stays hidden.
struct WebSearchInUse: View {
  @EnvironmentObject var app: Workspace
  /// Empty follows the harness selected for the next prompt.
  var harnessID = ""
  private var target: String { harnessID.isEmpty ? app.harness : harnessID }
  private var line: String {
    webSearchInUseLine(app.webSearchStatus, harnessID: target, harnesses: app.harnesses)
  }
  var body: some View {
    Group {
      if !line.isEmpty {
        Label(line, systemImage: "key.fill")
          .font(.caption2)
          .foregroundStyle(.secondary)
          .lineLimit(1)
          .help(line)
          .accessibilityIdentifier("websearch.inuse")
      }
    }
    .task(id: app.connected) {
      guard harnessID.isEmpty || harnessID == "workbench" else { return }
      await app.refreshWebSearchStatus()
    }
  }
}

/// Settings row for the web_search tool: provider, readiness, your own keys, test.
struct WebSearchSettingsView: View {
  @EnvironmentObject var app: Workspace
  @State private var report: [String: Any] = [:]
  @State private var choice = "auto"
  @State private var keyProvider = "exa"
  @State private var key = ""
  @State private var testQuery = "latest Python release notes"
  @State private var testProvider = ""
  @State private var busy = false
  @State private var failure = ""
  @State private var notice = ""
  @State private var testSummary = ""
  @State private var testNotes: [String] = []
  @State private var testResults: [[String: Any]] = []

  private var rows: [[String: Any]] { report["providers"] as? [[String: Any]] ?? [] }
  private var install: [String: Any] { report["install"] as? [String: Any] ?? [:] }
  private var exaRow: [String: Any] { rows.first { string($0, "id") == "exa" } ?? [:] }
  private var selectedKeyRow: [String: Any] { rows.first { string($0, "id") == keyProvider } ?? [:] }
  private var activeLabel: String { webSearchProviderLabel(string(report, "effective", "duckduckgo")) }
  private var installing: Bool { string(install, "status") == "installing" }
  private var trimmedKey: String { key.trimmingCharacters(in: .whitespacesAndNewlines) }
  private var hasKeychainKey: Bool {
    let saved = UserDefaults.standard.stringArray(forKey: "nativeWebSearchKeys") ?? []
    return string(selectedKeyRow, "key_source") == "app" || saved.contains(keyProvider)
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Picker("Provider", selection: $choice) {
        Text("Auto").tag("auto")
        Text("Exa").tag("exa")
        Text("Parallel").tag("parallel")
        Text("DuckDuckGo").tag("duckduckgo")
      }
      .onChange(of: choice) { _, value in
        if value != string(report, "selected", "auto") { saveChoice(value) }
      }
      .disabled(busy || !app.connected)
      .accessibilityIdentifier("websearch.provider")
      Text("Auto uses Exa when its key is set, then Parallel, then DuckDuckGo.")
        .font(.caption).foregroundStyle(.secondary)
      if !report.isEmpty {
        LabeledContent("Active", value: webSearchProviderLabel(string(report, "effective", "duckduckgo")))
      }
      ForEach(rows.indices, id: \.self) { index in
        let row = rows[index]
        let ready = row["ready"] as? Bool == true
        let keyURL = URL(string: string(row, "key_url"))
        HStack(alignment: .firstTextBaseline, spacing: 8) {
          Image(systemName: ready ? "checkmark.circle.fill" : "circle")
            .font(.callout).foregroundStyle(ready ? Color.qAccent : Color.secondary)
            .accessibilityHidden(true)
          VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 8) {
              Text(string(row, "label") + (ready ? " · Ready" : " · Not ready"))
                .font(.callout.weight(.semibold))
              if let keyURL, row["needs_key"] as? Bool == true {
                Link("Get key", destination: keyURL)
                  .font(.caption)
              }
            }
            Text(string(row, "detail")).font(.caption).foregroundStyle(.secondary)
              .fixedSize(horizontal: false, vertical: true)
          }
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("websearch.status." + string(row, "id"))
      }
      if !string(report, "warning").isEmpty {
        Text(string(report, "warning")).font(.caption).foregroundStyle(.orange)
          .fixedSize(horizontal: false, vertical: true)
      }
      HStack(spacing: 8) {
        Picker("API key", selection: $keyProvider) {
          Text("Exa").tag("exa")
          Text("Parallel").tag("parallel")
        }
        .frame(maxWidth: 180)
        SecureField(keyProvider == "exa" ? "Paste your Exa API key" : "Paste your Parallel API key", text: $key)
          .textFieldStyle(.roundedBorder)
          .accessibilityIdentifier("websearch.key")
      }
      HStack(spacing: 8) {
        Button("Save key") { saveKey() }
          .disabled(busy || trimmedKey.isEmpty || !app.connected)
        Button("Remove key") { removeKey() }
          .disabled(busy || !hasKeychainKey || !app.connected)
      }
      HStack(spacing: 8) {
        TextField("Test query", text: $testQuery)
          .textFieldStyle(.roundedBorder)
          .accessibilityIdentifier("websearch.test.query")
        Picker("Test provider", selection: $testProvider) {
          Text("Active (\(activeLabel))").tag("")
          Text("Exa").tag("exa")
          Text("Parallel").tag("parallel")
          Text("DuckDuckGo").tag("duckduckgo")
        }
        .labelsHidden()
        .frame(maxWidth: 150)
        .accessibilityIdentifier("websearch.test.provider")
        Button("Test search") { testSearch() }
          .disabled(busy || !app.connected)
          .accessibilityIdentifier("websearch.test")
      }
      if !exaRow.isEmpty && exaRow["package_installed"] as? Bool == false {
        HStack(spacing: 8) {
          Button(installing ? "Installing Exa package…" : "Install Exa package") { installExa() }
            .disabled(busy || installing || !app.connected)
          Text("Optional. Exa works without it through its REST API.")
            .font(.caption).foregroundStyle(.secondary)
        }
      }
      if string(install, "status") == "failed" {
        Text(string(install, "error")).font(.caption).foregroundStyle(.orange)
          .fixedSize(horizontal: false, vertical: true)
      }
      if !testSummary.isEmpty {
        VStack(alignment: .leading, spacing: 6) {
          Text(testSummary).font(.caption.weight(.semibold))
          ForEach(testNotes.indices, id: \.self) { index in
            Text("Note: " + testNotes[index]).font(.caption).foregroundStyle(.secondary)
              .fixedSize(horizontal: false, vertical: true)
          }
          ForEach(testResults.indices, id: \.self) { index in
            let result = testResults[index]
            let published = string(result, "published_date")
            let snippet = string(result, "snippet")
            VStack(alignment: .leading, spacing: 2) {
              Text("\(index + 1). " + string(result, "title", string(result, "url"))
                + (published.isEmpty ? "" : " (\(published))"))
                .font(.caption.weight(.medium)).lineLimit(1)
              Text(string(result, "url")).font(.caption2.monospaced()).foregroundStyle(.secondary)
                .lineLimit(1).textSelection(.enabled)
              if !snippet.isEmpty {
                Text(snippet).font(.caption2).foregroundStyle(.secondary)
                  .lineLimit(2)
              }
            }
          }
        }
        .padding(8).outlinedSurface(radius: 6)
      }
      if !notice.isEmpty { Text(notice).font(.caption).foregroundStyle(.green) }
      if !failure.isEmpty { Text(failure).font(.caption).foregroundStyle(.orange) }
      Text(
        "Exa and Parallel use your own API key, stored in macOS Keychain and passed only to the local engine. Workbench, SystemOne, and custom harnesses with web_search can search the web and fall back to Exa/Parallel page extraction for JS-rendered public docs."
      ).font(.caption).foregroundStyle(.secondary)
    }
    .task { await load() }
  }

  private func apply(_ value: Any) {
    guard let next = value as? [String: Any] else { return }
    report = next
    choice = string(next, "selected", "auto")
    app.webSearchStatus = next
  }

  private func load() async {
    guard app.connected else { return }
    await app.restoreWebSearchKeys()
    do {
      apply(try await app.engine.call("connect.websearch.status"))
    } catch { failure = error.localizedDescription }
  }

  private func run(_ work: @escaping () async throws -> Void) {
    busy = true; failure = ""; notice = ""
    Task {
      defer { busy = false }
      do { try await work() } catch { failure = error.localizedDescription }
    }
  }

  private func saveChoice(_ value: String) {
    run {
      apply(try await app.engine.call("connect.websearch.provider", ["provider": value]))
      notice = "Web search uses " + webSearchProviderLabel(value) + " for new runs."
    }
  }

  private func saveKey() {
    let provider = keyProvider
    let value = trimmedKey
    guard !value.isEmpty else { return }
    run {
      // Hand the key to the engine first so a rejected key is never saved.
      apply(try await app.engine.call("connect.websearch.key", ["provider": provider, "key": value]))
      try app.credentialStore.save("websearch:" + provider, key: value)
      var saved = UserDefaults.standard.stringArray(forKey: "nativeWebSearchKeys") ?? []
      if !saved.contains(provider) { saved.append(provider) }
      UserDefaults.standard.set(saved, forKey: "nativeWebSearchKeys")
      key = ""
      notice = "Saved your " + webSearchProviderLabel(provider) + " key in Keychain."
    }
  }

  private func removeKey() {
    let provider = keyProvider
    run {
      try app.credentialStore.remove("websearch:" + provider)
      let saved = (UserDefaults.standard.stringArray(forKey: "nativeWebSearchKeys") ?? []).filter { $0 != provider }
      UserDefaults.standard.set(saved, forKey: "nativeWebSearchKeys")
      apply(try await app.engine.call("connect.websearch.key", ["provider": provider]))
      let updatedRow = rows.first { string($0, "id") == provider } ?? [:]
      let stillSource = string(updatedRow, "key_source")
      if !stillSource.isEmpty {
        notice = "Removed the Keychain key; " + webSearchProviderLabel(provider) + " still uses " + stillSource + "."
      } else {
        notice = "Removed the " + webSearchProviderLabel(provider) + " key."
      }
    }
  }

  private func testSearch() {
    let targetLabel = testProvider.isEmpty ? activeLabel : webSearchProviderLabel(testProvider)
    guard app.confirm("Run a test web search?",
      "This sends one search to \(targetLabel) and may use API credits on your own account.",
      button: "Test search") else { return }
    let query = testQuery.trimmingCharacters(in: .whitespacesAndNewlines)
    let effectiveQuery = query.isEmpty ? "latest Python release notes" : query
    let params: [String: Any] = testProvider.isEmpty
      ? ["query": effectiveQuery]
      : ["query": effectiveQuery, "provider": testProvider]
    testSummary = ""; testNotes = []; testResults = []
    run {
      let result = try await app.engine.call(
        "connect.websearch.test",
        params
      ) as? [String: Any] ?? [:]
      testSummary = "Search results via " + webSearchProviderLabel(string(result, "provider"))
      testNotes = result["notes"] as? [String] ?? []
      testResults = result["results"] as? [[String: Any]] ?? []
    }
  }

  private func installExa() {
    run {
      _ = try await app.engine.call("connect.websearch.install")
      for _ in 0..<300 {
        apply(try await app.engine.call("connect.websearch.status"))
        if !installing { break }
        try await Task.sleep(for: .seconds(2))
      }
      if string(install, "status") == "completed" { notice = "Installed the Exa package." }
    }
  }
}
