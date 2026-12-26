import SwiftUI

/// Readable name for a web search provider id returned by the engine.
func webSearchProviderLabel(_ id: String) -> String {
  switch id {
  case "exa": return "Exa"
  case "parallel": return "Parallel"
  case "zai": return "Z.AI"
  case "duckduckgo": return "DuckDuckGo"
  case "auto": return "Auto"
  default: return id
  }
}

/// Short description explaining when to choose each web search provider.
func webSearchProviderTagline(_ id: String) -> String {
  switch id {
  case "exa":
    return "Semantic search & highlights for technical docs, papers, and code."
  case "parallel":
    return "Fast multi-query search & markdown extraction built for AI agents."
  case "zai":
    return "Z.AI General API Web Search & Reader using your Z.AI API key."
  case "duckduckgo":
    return "Free web search fallback with no API key required."
  default:
    return ""
  }
}

/// One-line explanation for the currently selected default provider mode.
func webSearchChoiceSummary(_ choice: String) -> String {
  switch choice {
  case "exa":
    return "Always uses Exa when ready, falling back to DuckDuckGo if unavailable."
  case "parallel":
    return "Always uses Parallel when ready, falling back to DuckDuckGo if unavailable."
  case "zai":
    return "Always uses Z.AI General API Web Search & Reader when ready, falling back to DuckDuckGo if unavailable."
  case "duckduckgo":
    return "Uses free DuckDuckGo search without sending queries to a paid API."
  default:
    return "Automatically uses Exa when its key is set, then Parallel, then Z.AI, then DuckDuckGo."
  }
}

/// Clean human-readable key/readiness line without internal SDK packaging jargon.
func webSearchKeyStatusLine(_ row: [String: Any]) -> String {
  let needsKey = row["needs_key"] as? Bool == true
  if !needsKey { return "Always ready · No API key needed" }
  let keySet = row["key_set"] as? Bool == true
  guard keySet else { return "API key required" }
  let source = string(row, "key_source")
  if source == "app" { return "API key saved in macOS Keychain" }
  if source.isEmpty { return "API key configured" }
  if source.hasPrefix("~") { return "Using API key from " + source }
  return "Using " + source + " from environment"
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
      guard ["exa", "parallel", "zai"].contains(provider) else { continue }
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

/// One line when the selected harness will call Exa, Parallel, or Z.AI with the saved key.
func webSearchInUseLine(_ status: [String: Any], harnessID: String, harnesses: [[String: Any]] = []) -> String {
  guard harnessUsesWebSearch(harnessID, harnesses: harnesses) else { return "" }
  let effective = string(status, "effective")
  guard effective == "exa" || effective == "parallel" || effective == "zai" else { return "" }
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

/// Settings tab for the web_search tool: default provider, per-provider setup & keys, and test search.
struct WebSearchSettingsView: View {
  @EnvironmentObject var app: Workspace
  @State private var report: [String: Any] = [:]
  @State private var choice = "auto"
  @State private var editingKeyProvider: String? = nil
  @State private var key = ""
  @State private var testQuery = "latest Python release notes"
  @State private var testProvider = ""
  @State private var busy = false
  @State private var failure = ""
  @State private var notice = ""
  @State private var testSummary = ""
  @State private var testNotes: [String] = []
  @State private var testResults: [[String: Any]] = []
  @State private var zaiRecency = "noLimit"
  @State private var zaiContentSize = "high"

  private var rows: [[String: Any]] { report["providers"] as? [[String: Any]] ?? [] }
  private var zaiOptions: [String: Any] { report["zai_options"] as? [String: Any] ?? [:] }
  private var zaiRegionLabel: String { string(zaiOptions, "region", "International (api.z.ai)") }
  private var effectiveID: String { string(report, "effective", "duckduckgo") }
  private var activeLabel: String { webSearchProviderLabel(effectiveID) }
  private var trimmedKey: String { key.trimmingCharacters(in: .whitespacesAndNewlines) }

  private func hasKeychainKey(for providerID: String, row: [String: Any]) -> Bool {
    let saved = UserDefaults.standard.stringArray(forKey: "nativeWebSearchKeys") ?? []
    return string(row, "key_source") == "app" || saved.contains(providerID)
  }

  var body: some View {
    Form {
      Section("Default search provider") {
        VStack(alignment: .leading, spacing: 8) {
          Picker("Provider", selection: $choice) {
            Text("Auto").tag("auto")
            Text("Exa").tag("exa")
            Text("Parallel").tag("parallel")
            Text("Z.AI").tag("zai")
            Text("DuckDuckGo").tag("duckduckgo")
          }
          .pickerStyle(.segmented)
          .labelsHidden()
          .onChange(of: choice) { _, value in
            if value != string(report, "selected", "auto") { saveChoice(value) }
          }
          .disabled(busy || !app.connected)
          .accessibilityIdentifier("websearch.provider")

          Text(webSearchChoiceSummary(choice))
            .font(.caption)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }

        if !report.isEmpty {
          LabeledContent("Active now") {
            HStack(spacing: 6) {
              Circle()
                .fill(Color.qAccent)
                .frame(width: 7, height: 7)
              Text(activeLabel)
                .font(.callout.weight(.medium))
            }
          }
        }

        if !string(report, "warning").isEmpty {
          Label(string(report, "warning"), systemImage: "exclamationmark.triangle.fill")
            .font(.caption)
            .foregroundStyle(.orange)
            .fixedSize(horizontal: false, vertical: true)
        }
      }

      Section("Providers & API keys") {
        if rows.isEmpty {
          Text(app.connected ? "Loading search providers…" : "Connect to the local engine to manage web search.")
            .font(.caption)
            .foregroundStyle(.secondary)
        }
        ForEach(rows.indices, id: \.self) { index in
          providerRow(rows[index])
        }
        if !notice.isEmpty {
          Label(notice, systemImage: "checkmark.circle.fill")
            .font(.caption)
            .foregroundStyle(.green)
        }
        if !failure.isEmpty {
          Label(failure, systemImage: "exclamationmark.triangle.fill")
            .font(.caption)
            .foregroundStyle(.orange)
            .fixedSize(horizontal: false, vertical: true)
        }
      }

      Section("Test search") {
        VStack(alignment: .leading, spacing: 8) {
          TextField("Test query", text: $testQuery).controlSize(.large)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("websearch.test.query")

          HStack(spacing: 8) {
            Text("Test with")
              .font(.callout)
              .foregroundStyle(.secondary)
            Picker("Test provider", selection: $testProvider) {
              Text("Active (\(activeLabel))").tag("")
              Text("Exa").tag("exa")
              Text("Parallel").tag("parallel")
              Text("Z.AI").tag("zai")
              Text("DuckDuckGo").tag("duckduckgo")
            }
            .labelsHidden()
            .frame(maxWidth: 180)
            .accessibilityIdentifier("websearch.test.provider")
            Spacer()
            Button("Test search") { testSearch() }
              .disabled(busy || !app.connected)
              .accessibilityIdentifier("websearch.test")
          }
        }

        if !testSummary.isEmpty {
          VStack(alignment: .leading, spacing: 6) {
            Text(testSummary).font(.caption.weight(.semibold))
            ForEach(testNotes.indices, id: \.self) { index in
              Text("Note: " + testNotes[index])
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(testResults.indices, id: \.self) { index in
              let result = testResults[index]
              let published = string(result, "published_date")
              let snippet = string(result, "snippet")
              VStack(alignment: .leading, spacing: 2) {
                Text("\(index + 1). " + string(result, "title", string(result, "url"))
                  + (published.isEmpty ? "" : " (\(published))"))
                  .font(.caption.weight(.medium))
                  .lineLimit(1)
                Text(string(result, "url"))
                  .font(.caption2.monospaced())
                  .foregroundStyle(.secondary)
                  .lineLimit(1)
                  .textSelection(.enabled)
                if !snippet.isEmpty {
                  Text(snippet)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                }
              }
            }
          }
          .padding(8)
          .frame(maxWidth: .infinity, alignment: .leading)
          .outlinedSurface(radius: 6)
        }
      }

      Section {
        Text(
          "Exa, Parallel, and Z.AI work directly over their REST APIs with no extra packages to install. Keys stay in macOS Keychain and are passed only to the local engine. Workbench, SystemOne, and custom harnesses with web_search also extract JS-rendered public pages via your active provider."
        )
        .font(.caption)
        .foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)
      }
    }
    .formStyle(.grouped)
    .scrollContentBackground(.hidden)
    .background(Color.qPanel)
    .task { await load() }
  }

  @ViewBuilder
  private func providerRow(_ row: [String: Any]) -> some View {
    let id = string(row, "id")
    let label = string(row, "label")
    let ready = row["ready"] as? Bool == true
    let needsKey = row["needs_key"] as? Bool == true
    let keySet = row["key_set"] as? Bool == true
    let isActive = effectiveID == id
    let isEditing = editingKeyProvider == id
    let keyURL = URL(string: string(row, "key_url"))
    let tagline = webSearchProviderTagline(id)

    VStack(alignment: .leading, spacing: 8) {
      HStack(alignment: .top, spacing: 10) {
        Image(systemName: ready ? "checkmark.circle.fill" : "circle")
          .font(.body)
          .foregroundStyle(ready ? Color.qAccent : Color.secondary)
          .padding(.top, 1)
          .accessibilityHidden(true)

        VStack(alignment: .leading, spacing: 3) {
          HStack(spacing: 6) {
            Text(label)
              .font(.callout.weight(.semibold))
            if isActive {
              Text("Active")
                .font(.caption2.weight(.semibold))
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Color.qAccent.opacity(0.16), in: Capsule())
                .foregroundStyle(Color.qAccent)
            }
            if let keyURL, needsKey {
              Link("Get key ↗", destination: keyURL)
                .font(.caption)
            }
          }

          if !tagline.isEmpty {
            Text(tagline)
              .font(.caption)
              .foregroundStyle(.secondary)
              .fixedSize(horizontal: false, vertical: true)
          }

          Text(webSearchKeyStatusLine(row))
            .font(.caption2)
            .foregroundStyle(ready ? Color.secondary : Color.orange)
        }

        Spacer(minLength: 8)

        HStack(spacing: 6) {
          if needsKey && !isEditing {
            Button(keySet ? "Change key" : "Add key") {
              editingKeyProvider = id
              key = ""
              failure = ""
              notice = ""
            }
            .controlSize(.small)
            .disabled(busy || !app.connected)

            if hasKeychainKey(for: id, row: row) {
              Button("Remove") { removeKey(for: id) }
                .controlSize(.small)
                .disabled(busy || !app.connected)
            }
          }
          if !isActive && ready && choice != id {
            Button("Use") { saveChoice(id) }
              .controlSize(.small)
              .disabled(busy || !app.connected)
          }
        }
      }

      if isEditing {
        HStack(spacing: 8) {
          SecureField("Paste your \(label) API key", text: $key).controlSize(.large)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("websearch.key")
            .onSubmit { saveKey(for: id) }
          Button("Save") { saveKey(for: id) }
            .disabled(busy || trimmedKey.isEmpty || !app.connected)
          Button("Cancel") {
            editingKeyProvider = nil
            key = ""
          }
          .disabled(busy)
        }
        .padding(.leading, 26)
      }

      if id == "zai" {
        VStack(alignment: .leading, spacing: 6) {
          HStack(spacing: 12) {
            Picker("Recency", selection: $zaiRecency) {
              Text("Any time").tag("noLimit")
              Text("Past day").tag("oneDay")
              Text("Past week").tag("oneWeek")
              Text("Past month").tag("oneMonth")
              Text("Past year").tag("oneYear")
            }
            .controlSize(.small)
            .frame(maxWidth: 185)
            .disabled(busy || !app.connected)
            .accessibilityIdentifier("websearch.zai.recency")
            .onChange(of: zaiRecency) { _, value in
              if value != string(zaiOptions, "recency", "noLimit") {
                saveZaiOptions(recency: value)
              }
            }

            Picker("Depth", selection: $zaiContentSize) {
              Text("Detailed").tag("high")
              Text("Compact").tag("medium")
            }
            .controlSize(.small)
            .frame(maxWidth: 165)
            .disabled(busy || !app.connected)
            .accessibilityIdentifier("websearch.zai.depth")
            .onChange(of: zaiContentSize) { _, value in
              if value != string(zaiOptions, "content_size", "high") {
                saveZaiOptions(contentSize: value)
              }
            }
          }
          Text("Region: \(zaiRegionLabel) (configured in Connect → Z.AI)")
            .font(.caption2)
            .foregroundStyle(.secondary)
        }
        .padding(.leading, 26)
        .padding(.top, 2)
      }
    }
    .padding(.vertical, 2)
    .accessibilityElement(children: .contain)
    .accessibilityIdentifier("websearch.status." + id)
  }

  private func apply(_ value: Any) {
    guard let next = value as? [String: Any] else { return }
    report = next
    choice = string(next, "selected", "auto")
    if let opts = next["zai_options"] as? [String: Any] {
      zaiRecency = string(opts, "recency", "noLimit")
      zaiContentSize = string(opts, "content_size", "high")
    }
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

  private func saveZaiOptions(recency: String? = nil, contentSize: String? = nil) {
    var params: [String: Any] = [:]
    if let recency { params["recency"] = recency }
    if let contentSize { params["content_size"] = contentSize }
    guard !params.isEmpty else { return }
    run {
      apply(try await app.engine.call("connect.websearch.zai_options", params))
      notice = "Updated Z.AI Web Search options."
    }
  }

  private func saveKey(for provider: String) {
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
      editingKeyProvider = nil
      notice = "Saved your " + webSearchProviderLabel(provider) + " key in Keychain."
    }
  }

  private func removeKey(for provider: String) {
    run {
      try app.credentialStore.remove("websearch:" + provider)
      let saved = (UserDefaults.standard.stringArray(forKey: "nativeWebSearchKeys") ?? []).filter { $0 != provider }
      UserDefaults.standard.set(saved, forKey: "nativeWebSearchKeys")
      apply(try await app.engine.call("connect.websearch.key", ["provider": provider]))
      if editingKeyProvider == provider {
        editingKeyProvider = nil
        key = ""
      }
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
}
