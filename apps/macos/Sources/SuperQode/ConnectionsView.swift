import AppKit
import SwiftUI

struct ProviderConnectionView: View {
  var opensOnModelStudio = false
  var initialRoute: String? = nil
  var credentialOnly = false
  @EnvironmentObject private var app: Workspace
  @DialogDismiss private var dismiss

  @State private var choice: Choice?
  @State private var openedStudio = false
  @State private var route = ""
  @State private var providerQuery = ""
  @State private var showAllProviders = false
  @State private var modelQuery = ""
  @State private var selectedModel = ""
  @State private var models: [ModelRow] = []
  @State private var catalogLoading = false
  @State private var catalogError = ""
  @State private var key = ""
  @State private var remember = true
  @State private var saving = false
  @State private var restoringKey = false
  @State private var message = ""
  @State private var workspaceModels: [ModelRow] = []
  @State private var workspaceMessage = ""
  @State private var workspaceLookup: UUID?
  @State private var workspaceEndpoint = ""
  @State private var testingZai = false
  @State private var zaiTestReady: Bool? = nil
  @State private var zaiTestMessage = ""

  private struct Choice: Identifiable {
    let id: String
    let name: String
    let routes: [String]
    let searchText: String
  }

  private struct ModelRow: Identifiable {
    let id: String
    let name: String
    var releaseDate: String? = nil
  }

  private static let alibabaRoutes = ["qwen-intl", "qwen-cn", "alibaba"]
  private static let tokenPlanIntlEndpoint = "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
  private static let tokenPlanChinaEndpoint = "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
  private static let zaiIntlEndpoint = "https://api.z.ai/api/paas/v4"
  private static let zaiChinaEndpoint = "https://open.bigmodel.cn/api/paas/v4"
  private static let groupedRoutes = ["alibaba": alibabaRoutes, "zai": ["zai", "zhipu"]]
  private static let groupedNames = ["alibaba": "Alibaba Model Studio", "zai": "Z.AI"]
  private static let hiddenGroupMembers: Set<String> = [
    "qwen-intl", "qwen-cn", "zhipu",
  ]
  private static let chinaOrder = [
    "deepseek", "moonshot", "zai", "minimax", "doubao", "baidu", "siliconflow",
  ]
  private static let usOrder = ["google", "anthropic", "openai", "amazon", "xai", "meta", "nvidia", "poolside"]
  private static let hostOrder = ["openrouter", "baseten", "doubleword", "fireworks", "together", "modal"]
  private static let shortNames = [
    "alibaba-token-plan": "Alibaba Token Plan",
    "amazon": "Amazon",
    "doubleword": "Doubleword",
    "xai": "xAI (Grok)", "meta": "Meta", "google": "Google", "siliconflow": "SiliconFlow",
  ]
  private static let apiKeyNotes = [
    "qwen-intl": "Paste the Model Studio API key and the OpenAI-compatible URL from the region you chose.",
    "qwen-cn": "Use a Model Studio API key issued for the China region.",
    "alibaba": "Use a DashScope API key.",
    "amazon": "Use an Amazon Bedrock API key (AWS Console -> Amazon Bedrock -> API keys, stored as AWS_BEARER_TOKEN_BEDROCK — no IAM access/secret keys needed). Use global.amazon.ergo-1.0 or us.amazon.ergo-1.0 (1M context, 400+ tok/s on Trainium3).",
    "doubleword": "Use a Doubleword API key (api.doubleword.ai/v1). UK Sovereign AI. Chat stays on realtime. Factory runs use the cheaper async tier. Amazon Ergo is Amazon-FMR/Ergo when this key lists it.",
    "zai": "Use a Z.AI General API key (api.z.ai or open.bigmodel.cn). Supports GLM-5.3 and GLM-5.3-Flash with 1M context and preserved thinking.",
    "xai": "Use an API key from the xAI Console.",
  ]

  private var harness: [String: Any] {
    app.harnesses.first { string($0, "id") == app.harness } ?? [:]
  }
  private var providerRows: [[String: Any]] {
    let allowed = harness["byok_providers"] as? [String]
    return app.providers.filter { row in
      let id = string(row, "id")
      // The catalog also lists subscription plans that authenticate with keys.
      let namedPlan = id.split(separator: "-").contains("plan") && id != "alibaba-token-plan"
      return row["local"] as? Bool != true && row["key_supported"] as? Bool == true
        && id != "alibaba-cn" && !namedPlan
        && (id == initialRoute || (allowed?.contains(id) ?? true))
    }
  }
  private var provider: [String: Any] {
    app.providers.first { string($0, "id") == route } ?? [:]
  }
  private var modelStudio: Bool { route == "qwen-intl" || route == "qwen-cn" }
  private var tokenPlan: Bool { route == "alibaba-token-plan" }
  private var isZai: Bool { route == "zai" }
  private var activeTokenPlanEndpoint: String {
    regionEndpoint.isEmpty ? Self.tokenPlanIntlEndpoint : regionEndpoint
  }
  private var activeZaiEndpoint: String {
    regionEndpoint.isEmpty ? Self.zaiIntlEndpoint : regionEndpoint
  }
  private var configured: Bool { provider["credential_configured"] as? Bool == true }
  private var saved: Bool { app.savedCredentialProviders.contains(route) }
  private var working: Bool { saving || restoringKey || testingZai }
  private var modelID: String { selectedModel.trimmingCharacters(in: .whitespacesAndNewlines) }
  private var suppliedKey: String { key.trimmingCharacters(in: .whitespacesAndNewlines) }
  private var meteredRoute: Bool {
    route == "qwen-intl" || route == "qwen-cn" || route == "alibaba"
  }
  private func requiresPlan(_ id: String, for route: String) -> Bool {
    (route == "qwen-intl" || route == "qwen-cn" || route == "alibaba")
      && id.lowercased() == "qwen4-max-preview"
  }
  private var keyMismatch: Bool {
    guard !suppliedKey.isEmpty else { return false }
    if route == "alibaba-token-plan" { return !suppliedKey.hasPrefix("sk-sp-") }
    if meteredRoute { return suppliedKey.hasPrefix("sk-sp-") }
    return false
  }
  private var regionEndpoint: String {
    workspaceEndpoint.trimmingCharacters(in: .whitespacesAndNewlines)
  }
  /// Pay-as-you-go outside China has many Model Studio regions. The pasted URL is the region.
  private var needsRegionEndpoint: Bool { route == "qwen-intl" }
  private var paintingDoubleword: Bool { route == "doubleword" && catalogLoading }
  private var canConnect: Bool {
    !working && !paintingDoubleword && !modelID.isEmpty && !requiresPlan(modelID, for: route)
      && !keyMismatch
      && (configured || !suppliedKey.isEmpty)
      && (!needsRegionEndpoint || !regionEndpoint.isEmpty)
  }
  private var studioGuidance: String? {
    switch route {
    case "qwen-intl":
      return "Pay-as-you-go. In Model Studio, choose the region, then paste the OpenAI-compatible URL from that console. The key works only with the region that issued it. A new URL replaces the saved one. Coding Plan and Token Plan use other endpoints. A workspace URL from the region you chose receives new features. The shared host remains the default."
    case "qwen-cn":
      return "China pay-as-you-go. Leave the endpoint empty to use the China shared host, or paste the workspace URL from the China console. A Token Plan key belongs on Token Plan. A workspace URL from the region you chose receives new features. The shared host remains the default."
    case "alibaba-token-plan":
      return "Token Plan key (sk-sp-) for interactive coding. Choose Singapore (International) or Beijing (China) to match your plan, then load live Token Plan models. Headless and batch jobs are refused. Coding Plan uses a different host and does not include qwen4-max."
    case "alibaba":
      return "Older DashScope API for earlier Qwen ids. Qwen4-Max uses the Model Studio URL you paste."
    default:
      return Self.apiKeyNotes[route] ?? provider["notes"] as? String
    }
  }

  private var studioChoice: Choice? {
    choices(
      in: providerRows.filter { Self.alibabaRoutes.contains(string($0, "id")) },
      orderedBy: ["alibaba"]
    ).first
  }

  private var tokenPlanChoice: Choice? {
    choices(
      in: providerRows.filter { string($0, "id") == "alibaba-token-plan" },
      orderedBy: ["alibaba-token-plan"]
    ).first
  }

  private var autoOpenTarget: String? {
    if let initialRoute, !initialRoute.isEmpty { return initialRoute }
    return opensOnModelStudio ? "qwen-intl" : nil
  }

  private var providerRouteKey: String {
    providerRows.map { string($0, "id") }.sorted().joined(separator: ",")
  }

  var body: some View {
    Group {
      if app.harness == "codegem" { CodeGemAPIView().environmentObject(app) }
      if let choice {
        if credentialOnly { credentialUpdate(choice.name) }
        else { detail(choice) }
      } else if autoOpenTarget != nil && !openedStudio {
        ProgressView("Opening connection…")
          .frame(maxWidth: .infinity, maxHeight: .infinity)
      } else {
        chooser
      }
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    .task { app.prepareModelCatalog() }
    .task(id: providerRouteKey) { openProviderIfRequested() }
  }

  private func openProviderIfRequested() {
    guard let target = autoOpenTarget, !openedStudio, choice == nil else { return }
    let exact = providerRows.first { string($0, "id") == target }.map { row in
      Choice(id: target, name: Self.shortNames[target] ?? string(row, "name", target),
             routes: [target], searchText: target)
    }
    let requested = choices(in: providerRows).first { $0.routes.contains(target) } ?? exact
    if let selected = requested ?? (opensOnModelStudio ? studioChoice : nil), let first = selected.routes.first {
      openedStudio = true
      chooseRoute(selected.routes.contains(target) ? target : first)
      choice = selected
      return
    }
    if !app.providers.isEmpty { openedStudio = true }
  }

  private func credentialUpdate(_ providerName: String) -> some View {
    VStack(alignment: .leading, spacing: 14) {
      ConnectionHeading(title: providerName, symbol: "key.fill", font: .title2.bold())
      SecureField("Inference API key", text: $key).controlSize(.large).textFieldStyle(.roundedBorder)
        .accessibilityLabel("Doubleword inference API key")
        .onSubmit { if !suppliedKey.isEmpty { updateFactoryKey() } }
      Toggle("Remember in Keychain", isOn: $remember).disabled(suppliedKey.isEmpty)
      HStack {
        Button("Use key") { updateFactoryKey() }
          .buttonStyle(BrandButtonStyle()).disabled(suppliedKey.isEmpty || working)
        if saved {
          Button("Use Keychain key", action: useSavedKey).disabled(working)
        }
      }
      if !message.isEmpty { Text(message).font(.caption).foregroundStyle(.orange) }
    }.padding(24).frame(maxWidth: 440, alignment: .leading)
  }

  private func updateFactoryKey() {
    guard !working else { return }
    let value = suppliedKey
    saving = true; message = ""
    Task {
      defer { saving = false }
      do {
        try await app.storeProviderCredential(route, key: value, remember: remember)
        key = ""
        _ = app.finishConnectionSelection()
        dismiss()
      } catch {
        message = error.localizedDescription
      }
    }
  }

  private func choices(in rows: [[String: Any]], orderedBy order: [String] = []) -> [Choice] {
    let indexed = Dictionary(rows.map { (string($0, "id"), $0) }, uniquingKeysWith: { first, _ in first })
    let ordered = order + indexed.keys.filter { !order.contains($0) }.sorted {
      string(indexed[$0] ?? [:], "name").localizedStandardCompare(string(indexed[$1] ?? [:], "name")) == .orderedAscending
    }
    return ordered.compactMap { id in
      if Self.hiddenGroupMembers.contains(id) { return nil }
      let routes = (Self.groupedRoutes[id] ?? [id]).filter { indexed[$0] != nil }
      guard let first = routes.first, let row = indexed[first] else { return nil }
      let name = Self.groupedNames[id] ?? Self.shortNames[id] ?? string(row, "name", id)
      let search = routes.map { $0 + " " + string(indexed[$0] ?? [:], "name") }
      return Choice(id: id, name: name, routes: routes, searchText: ([name] + search).joined(separator: " "))
    }
  }

  private var chooser: some View {
    let rows = providerRows
    let curated = rows.filter { $0["curated"] as? Bool == true && string($0, "id") != "ollama-cloud" }
    let featured = choices(in: rows.filter { Self.alibabaRoutes.contains(string($0, "id")) },
      orderedBy: ["alibaba"]).first
    let planFeatured = choices(in: rows.filter { string($0, "id") == "alibaba-token-plan" },
      orderedBy: ["alibaba-token-plan"]).first
    let query = providerQuery.trimmingCharacters(in: .whitespacesAndNewlines)
    let browsingCatalog = showAllProviders || !query.isEmpty
    let results = browsingCatalog ? choices(in: rows, orderedBy: ["alibaba-token-plan", "alibaba"] + Self.chinaOrder + Self.usOrder)
      .filter { query.isEmpty || $0.searchText.localizedCaseInsensitiveContains(query) } : []
    return VStack(alignment: .leading, spacing: 0) {
      VStack(alignment: .leading, spacing: 12) {
        HStack(spacing: 12) {
          Image(systemName: "key.fill").font(.title2).foregroundStyle(Brand.gradient)
            .frame(width: 40, height: 40)
            .background(Brand.gradient.opacity(0.10), in: RoundedRectangle(cornerRadius: 10))
            .accessibilityHidden(true)
          VStack(alignment: .leading, spacing: 3) {
            Text("Choose a model provider or host").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
            Text("Use your own API key to access models from the provider.")
              .font(.callout).foregroundStyle(.secondary)
          }
          Spacer(minLength: 0)
          if let name = harness["name"] as? String, !app.connectionDisconnected, !app.isManaged {
            HStack(spacing: 5) {
              HarnessBadge(id: app.harness, size: 20)
              Text(name).font(.callout.weight(.medium)).lineLimit(1)
            }
            .padding(.horizontal, 9).padding(.vertical, 5)
            .background(.primary.opacity(0.055), in: Capsule())
          }
        }
        if !rows.isEmpty {
          Picker("Provider catalog", selection: $showAllProviders) {
            Text("Selected providers").tag(false)
            Text("All providers").tag(true)
          }
          .pickerStyle(.segmented).labelsHidden()
          .accessibilityIdentifier("provider.catalogScope")
          .onChange(of: showAllProviders) { _, _ in providerQuery = "" }
        }
        ConnectionSearchField(title: "Search all providers", text: $providerQuery)
      }
      .padding(.horizontal, 24).padding(.vertical, 16)
      Divider()
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 18) {
          if rows.isEmpty {
            if app.providers.isEmpty {
              ProgressView("Loading providers…")
            } else {
              EmptyState(icon: "key", title: "No API providers for this harness",
                detail: "Go back to choose a different connection or harness.")
            }
          } else if browsingCatalog {
            if results.isEmpty {
              Text("No providers match your search.").foregroundStyle(.secondary)
            } else {
              providerGrid(results)
            }
          } else {
            providerSection("Model hosts", rows: curated, category: "Model Hosts", order: Self.hostOrder)
            if planFeatured != nil || featured != nil {
              ConnectionHeading(title: "Alibaba Model Studio", symbol: "square.stack.3d.up")
              LazyVGrid(columns: [GridItem(.adaptive(minimum: 260), spacing: 10)], spacing: 10) {
                if let planFeatured {
                  providerButton(
                    planFeatured,
                    subtitle: "Qwen4-Max, GLM-5.3 & DeepSeek V4 with your sk-sp- Token Plan key."
                  )
                }
                if let featured {
                  providerButton(
                    featured,
                    subtitle: "Pay-as-you-go API key with your Model Studio region endpoint."
                  )
                }
              }
            }
            providerSection("China Labs", rows: curated, category: "China Labs", order: Self.chinaOrder)
            providerSection("US Labs", rows: curated, category: "US Labs", order: Self.usOrder)
            providerSection("Other labs", rows: curated, category: "Other Labs")
            providerSection("Other providers", rows: curated, category: "Local / Self-Hosted")
          }
        }.padding(24).frame(maxWidth: .infinity, alignment: .leading)
      }.id(showAllProviders)
      if app.modelCatalogStatus == "offline" || app.modelCatalogStatus == "empty" {
        Divider()
        Text(app.modelCatalogStatus == "offline" ? "Showing the saved catalog." : "Showing built-in model examples.")
          .font(.caption).foregroundStyle(.secondary).padding(.horizontal, 24).padding(.vertical, 8)
      }
    }
  }

  @ViewBuilder private func providerSection(
    _ title: String, rows: [[String: Any]], category: String, order: [String] = []
  ) -> some View {
    let entries = choices(in: rows.filter {
      let id = string($0, "id")
      return string($0, "category") == category && id != "alibaba" && id != "alibaba-token-plan"
    }, orderedBy: order)
    if !entries.isEmpty {
      VStack(alignment: .leading, spacing: 8) {
        ConnectionHeading(title: title, symbol: category == "Model Hosts" ? "server.rack" : "square.stack.3d.up")
        providerGrid(entries)
      }
    }
  }

  private func providerGrid(_ entries: [Choice]) -> some View {
    LazyVGrid(columns: [GridItem(.adaptive(minimum: 166), spacing: 8)], spacing: 8) {
      ForEach(entries) { entry in providerButton(entry) }
    }
  }

  private func providerButton(_ entry: Choice, subtitle: String? = nil) -> some View {
    let featured = subtitle != nil
    let keyAvailable = entry.routes.contains { id in
      app.savedCredentialProviders.contains(id) || app.providers.contains {
        string($0, "id") == id && $0["credential_configured"] as? Bool == true
      }
    }
    return Button {
      let entry = entry
      DispatchQueue.main.async {
        chooseRoute(entry.routes[0])
        choice = entry
      }
    } label: {
      ConnectionCardLabel(title: entry.name, subtitle: subtitle ?? "",
        status: keyAvailable ? "Key available" : "", featured: featured,
        showUKFlag: entry.id == "doubleword") {
        ProviderMark(providerID: entry.id)
          .frame(width: featured ? 36 : 24, height: featured ? 36 : 24)
      }
    }
    .buttonStyle(ConnectionChoiceStyle())
    .accessibilityIdentifier("provider." + entry.id)
  }

  private func detail(_ choice: Choice) -> some View {
    VStack(spacing: 0) {
      HStack(spacing: 10) {
        Button {
          DispatchQueue.main.async {
            self.choice = nil
            chooseRoute("")
          }
        } label: {
          Label("Providers", systemImage: "chevron.left")
        }.disabled(working)
        ProviderMark(providerID: choice.id).frame(width: 26, height: 26).accessibilityHidden(true)
        Text(choice.name).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        if choice.id == "doubleword" {
          HStack(spacing: 5) {
            BritishFlagMark(width: 20, height: 12)
            Text("UK Sovereign AI")
              .font(.caption.weight(.medium))
              .foregroundStyle(.secondary)
          }
          .padding(.horizontal, 8)
          .padding(.vertical, 3)
          .background(.primary.opacity(0.06), in: Capsule())
        }
        Spacer()
        if let url = URL(string: string(provider, "docs_url")), url.scheme == "https" {
          Link(destination: url) { Label("Provider docs", systemImage: "arrow.up.right.square") }
        }
      }.padding(.horizontal, 24).padding(.vertical, 14)
        .background(Brand.gradient.opacity(0.07))
      if choice.routes.contains("qwen-intl") {
        let shown = choice.routes.filter { $0 != "alibaba" }
        if route == "alibaba" {
          VStack(alignment: .leading, spacing: 8) {
            Text("DashScope is the older API. Qwen4-Max uses the Model Studio URL you paste.")
              .font(.callout).foregroundStyle(.secondary)
            Button("Use your region") { chooseRoute("qwen-intl", keepKey: true) }
          }
          .padding(.horizontal, 24).padding(.bottom, 14)
        } else if !shown.isEmpty {
          Picker("API route", selection: Binding(
            get: { route },
            set: { chooseRoute($0, keepKey: true) }
          )) {
            ForEach(shown, id: \.self) { id in Text(routeTitle(id)).tag(id) }
          }
          .pickerStyle(.segmented)
          .disabled(working)
          .padding(.horizontal, 24).padding(.bottom, 14)
        }
      } else if choice.routes.count > 1 {
        Picker("API route", selection: Binding(get: { route }, set: { chooseRoute($0) })) {
          ForEach(choice.routes, id: \.self) { id in Text(routeTitle(id)).tag(id) }
        }
        .pickerStyle(.segmented)
        .disabled(working)
        .padding(.horizontal, 24).padding(.bottom, 14)
      }
      Divider()
      if paintingDoubleword {
        ModelWarmupCard(
          message: "Painting the latest Doubleword models",
          note: "Fetching the live list and prices from Doubleword before you choose a model."
        )
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityIdentifier("doubleword.paint")
      } else {
        HStack(spacing: 0) {
          modelPicker.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
          Divider()
          ScrollView {
            credentials.padding(18).frame(maxWidth: .infinity, alignment: .leading)
          }.frame(width: 284)
        }
        Divider()
        HStack {
          if !message.isEmpty {
            Text(message).font(.callout).foregroundStyle(.orange).textSelection(.enabled)
          } else if !canConnect && !working {
            Text(
              modelID.isEmpty ? "Select a model on the left."
                : requiresPlan(modelID, for: route) ? "Use qwen4-max instead of the retired preview model."
                : keyMismatch ? (route == "alibaba-token-plan"
                  ? "Token Plan keys start with sk-sp-."
                  : "An sk-sp- key belongs on Token Plan, not pay-as-you-go.")
                : (needsRegionEndpoint && regionEndpoint.isEmpty) ? "Paste the Model Studio endpoint."
                : "Enter an API key to continue."
            )
              .font(.caption).foregroundStyle(.secondary)
          }
          Spacer()
          if saving { ProgressView().controlSize(.small) }
          nativeButton("provider.use", action: connect, padded: false, title: "Use provider") {
            Text("Use provider")
              .font(.body.weight(.semibold))
              .foregroundStyle(canConnect ? Color.white : Color.secondary)
              .padding(.horizontal, 14).padding(.vertical, 7)
              .background(canConnect ? Color.qAccent : Color.primary.opacity(0.08), in: RoundedRectangle(cornerRadius: 7))
          }
          .disabled(!canConnect)
        }.padding(.horizontal, 24).padding(.vertical, 12)
      }
    }
    .task(id: "\(route):\(app.modelCatalogRevision):\(suppliedKey)") {
      // Wait out keystrokes, then ask the provider API with the key in hand.
      // An empty field still loads models.dev and any key already saved.
      if !suppliedKey.isEmpty {
        try? await Task.sleep(for: .milliseconds(700))
        guard !Task.isCancelled else { return }
      }
      // The painting card stays up for this call. A key typed after the
      // screen opened starts the same wait.
      if route == "doubleword" { catalogLoading = true }
      await loadCatalog(for: route, key: suppliedKey)
    }
  }

  private var modelPicker: some View {
    let query = modelQuery.trimmingCharacters(in: .whitespacesAndNewlines)
    let workspaceIDs = Set(workspaceModels.map(\.id))
    let available = workspaceModels + models.filter { !workspaceIDs.contains($0.id) }
    let visible = query.isEmpty ? available : available.filter {
      $0.id.localizedCaseInsensitiveContains(query) || $0.name.localizedCaseInsensitiveContains(query)
    }
    return VStack(alignment: .leading, spacing: 0) {
      VStack(alignment: .leading, spacing: 8) {
        ConnectionHeading(title: "Model", symbol: "cube")
        ConnectionSearchField(title: "Search models", text: $modelQuery)
      }.padding(.horizontal, 18).padding(.top, 16).padding(.bottom, 8)
      ScrollView {
        LazyVStack(spacing: 5) {
          if visible.isEmpty {
            if catalogLoading && available.isEmpty {
              ProgressView("Loading models…").controlSize(.small)
            } else {
              Text(available.isEmpty ? "Enter a model ID below." : "No models match your search.")
                .font(.callout).foregroundStyle(.secondary)
            }
          }
          ForEach(visible) { row in
            let selected = modelID == row.id
            Button { selectedModel = row.id } label: {
              HStack(spacing: 10) {
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                  .foregroundStyle(selected ? Color.qAccent : .secondary).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                  Text(row.name).lineLimit(2)
                  if let detail = row.releaseDate ?? (row.name == row.id ? nil : row.id) {
                    Text(detail).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                  }
                }
                Spacer(minLength: 0)
              }
              .padding(.horizontal, 10).padding(.vertical, 7).frame(minHeight: 36)
              .contentShape(Rectangle())
            }
            .buttonStyle(ConnectionChoiceStyle(selected: selected))
            .disabled(working)
            .accessibilityAddTraits(selected ? .isSelected : [])
          }
        }.padding(.horizontal, 18).padding(.vertical, 6).frame(maxWidth: .infinity, alignment: .leading)
      }.id(route)
      VStack(alignment: .leading, spacing: 4) {
        TextField("Model ID", text: $selectedModel).controlSize(.large).textFieldStyle(.roundedBorder).disabled(working)
          .accessibilityLabel("Model ID")
        if requiresPlan(modelID, for: route) {
          Text("Choose a model available through the Model Studio API. Use qwen4-max instead of the retired preview ID.")
            .font(.caption).foregroundStyle(.secondary)
        }
        if keyMismatch {
          Text(route == "alibaba-token-plan"
            ? "Token Plan keys start with sk-sp-. A pay-as-you-go key uses the region that issued it."
            : "A key starting with sk-sp- belongs on Token Plan, not pay-as-you-go.")
            .font(.caption).foregroundStyle(.secondary)
        }
        if !catalogError.isEmpty { Text(catalogError).font(.caption).foregroundStyle(.secondary) }
      }.padding(.horizontal, 18).padding(.vertical, 12)
    }
  }

  private var credentials: some View {
    VStack(alignment: .leading, spacing: 10) {
      ConnectionHeading(title: "API key", symbol: "key.fill")
      if configured {
        Label("Credential configured", systemImage: "checkmark.circle")
          .font(.callout).foregroundStyle(.secondary)
      }
      SecureField(configured ? "Replace API key (optional)" : "Enter API key", text: $key).controlSize(.large)
        .textFieldStyle(.roundedBorder).accessibilityLabel("API key")
        .onSubmit { connect() }
      Toggle("Remember in Keychain", isOn: $remember).disabled(suppliedKey.isEmpty)
      if saved && string(provider, "credential_source") != "desktop session" {
        Button(restoringKey ? "Opening Keychain…" : "Use saved key", action: useSavedKey)
      }
      if saved {
        Button("Forget saved key", role: .destructive, action: forgetKey)
      }
      let variables = (provider["credential_variables"] as? [String] ?? [])
        + (provider["optional_credential_variables"] as? [String] ?? [])
      if !variables.isEmpty {
        Text(variables.joined(separator: "\n")).font(.caption.monospaced()).foregroundStyle(.secondary)
          .textSelection(.enabled)
      }
      if let notes = studioGuidance, !notes.isEmpty {
        Text(notes).font(.caption).foregroundStyle(.secondary)
      }
      if route == "qwen-intl" || route == "qwen-cn",
        let url = URL(string: "https://modelstudio.console.alibabacloud.com/") {
        Link("Open Model Studio", destination: url)
      }
      if tokenPlan,
        let url = URL(
          string: activeTokenPlanEndpoint.contains("cn-beijing")
            ? "https://bailian.console.aliyun.com/"
            : "https://modelstudio.console.alibabacloud.com/ap-southeast-1/subscription/token-plan/personal"
        ) {
        Link("Open Token Plan", destination: url)
      }
      if route == "qwen-intl" || route == "qwen-cn" {
        DisclosureGroup("Older DashScope API") {
          Text("Earlier Qwen ids. Qwen4-Max uses the Model Studio URL you paste.")
            .font(.caption).foregroundStyle(.secondary)
          Button("Use DashScope") { chooseRoute("alibaba", keepKey: true) }
        }
      }
      if modelStudio {
        Divider().padding(.vertical, 3)
        TextField(
          needsRegionEndpoint ? "Model Studio endpoint" : "Workspace endpoint (optional)",
          text: $workspaceEndpoint,
          prompt: Text(
            needsRegionEndpoint
              ? "https://workspace.region.maas.aliyuncs.com/compatible-mode/v1"
              : "https://dashscope.aliyuncs.com/compatible-mode/v1"
          )
        )
        .controlSize(.large).textFieldStyle(.roundedBorder)
        .accessibilityIdentifier("provider.endpoint")
        if needsRegionEndpoint && regionEndpoint.isEmpty {
          Text("Paste the endpoint from the Model Studio region you selected. Use provider stays off until it is set.")
            .font(.caption).foregroundStyle(.secondary)
        }
        if route == "qwen-cn" && regionEndpoint.isEmpty {
          Text("Empty uses https://dashscope.aliyuncs.com/compatible-mode/v1.")
            .font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
        }
        HStack {
          Button("Load workspace models", action: loadWorkspaceModels)
            .disabled(
              workspaceLookup != nil || (suppliedKey.isEmpty && !configured)
                || (needsRegionEndpoint && regionEndpoint.isEmpty)
            )
          if workspaceLookup != nil { ProgressView().controlSize(.small) }
        }
        if !workspaceMessage.isEmpty {
          Text(workspaceMessage).font(.caption).foregroundStyle(.secondary)
        }
      }
      if tokenPlan {
        Divider().padding(.vertical, 3)
        Text("Token Plan region").font(.subheadline.weight(.medium))
        Picker(
          "Token Plan region",
          selection: Binding(
            get: {
              activeTokenPlanEndpoint == Self.tokenPlanChinaEndpoint
                ? Self.tokenPlanChinaEndpoint
                : Self.tokenPlanIntlEndpoint
            },
            set: { workspaceEndpoint = $0 == Self.tokenPlanIntlEndpoint ? "" : $0 }
          )
        ) {
          Text("Singapore (Intl)").tag(Self.tokenPlanIntlEndpoint)
          Text("Beijing (China)").tag(Self.tokenPlanChinaEndpoint)
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .accessibilityIdentifier("provider.tokenPlanRegion")
        Text(activeTokenPlanEndpoint).font(.caption.monospaced()).foregroundStyle(.secondary)
          .textSelection(.enabled)
        HStack {
          Button("Load Token Plan models", action: loadWorkspaceModels)
            .disabled(
              workspaceLookup != nil || (suppliedKey.isEmpty && !configured) || keyMismatch
            )
          if workspaceLookup != nil { ProgressView().controlSize(.small) }
        }
        if !workspaceMessage.isEmpty {
          Text(workspaceMessage).font(.caption).foregroundStyle(.secondary)
        }
      }
      if isZai {
        Divider().padding(.vertical, 3)
        Text("Z.AI General API region").font(.subheadline.weight(.medium))
        Picker(
          "Z.AI General API region",
          selection: Binding(
            get: {
              activeZaiEndpoint == Self.zaiChinaEndpoint
                ? Self.zaiChinaEndpoint
                : Self.zaiIntlEndpoint
            },
            set: { workspaceEndpoint = $0 == Self.zaiIntlEndpoint ? "" : $0 }
          )
        ) {
          Text("International").tag(Self.zaiIntlEndpoint)
          Text("China Mainland").tag(Self.zaiChinaEndpoint)
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .accessibilityIdentifier("provider.zaiRegion")
        Text(activeZaiEndpoint).font(.caption.monospaced()).foregroundStyle(.secondary)
          .textSelection(.enabled)
        HStack(spacing: 12) {
          Button(testingZai ? "Testing…" : "Test Z.AI connection") {
            testZaiConnection()
          }
          .controlSize(.small)
          .disabled(working || (!configured && suppliedKey.isEmpty))
          .accessibilityIdentifier("provider.zaiTest")
          if let url = URL(
            string: activeZaiEndpoint == Self.zaiChinaEndpoint
              ? "https://open.bigmodel.cn/usercenter/apikeys"
              : "https://z.ai/manage-apikey/apikey-list"
          ) {
            Link("Get Z.AI API key ↗", destination: url)
              .font(.caption)
          }
        }
        if !zaiTestMessage.isEmpty {
          Label(
            zaiTestMessage,
            systemImage: zaiTestReady == true ? "checkmark.circle.fill" : "exclamationmark.triangle.fill"
          )
          .font(.caption)
          .foregroundStyle(zaiTestReady == true ? Color.green : Color.orange)
          .fixedSize(horizontal: false, vertical: true)
          .accessibilityIdentifier("provider.zaiTestResult")
        }
      }
      if !modelStudio && !tokenPlan {
        let endpoint = string(provider, "default_base_url")
        if !endpoint.isEmpty {
          Text(endpoint).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
        }
      }
    }
    .disabled(working)
    .onChange(of: key) { _, _ in
      resetWorkspaceModels()
      zaiTestReady = nil
      zaiTestMessage = ""
      guard meteredRoute, suppliedKey.hasPrefix("sk-sp-") else { return }
      if let plan = tokenPlanChoice { choice = plan }
      chooseRoute("alibaba-token-plan", keepKey: true)
      message = "This key starts with sk-sp-. Switched to Alibaba Token Plan so it is not saved as pay-as-you-go."
    }
    .onChange(of: workspaceEndpoint) { _, _ in
      resetWorkspaceModels()
      zaiTestReady = nil
      zaiTestMessage = ""
    }
  }

  private func routeTitle(_ id: String) -> String {
    switch id {
    case "qwen-intl": "Your region"
    case "qwen-cn": "China"
    case "alibaba-token-plan": "Token Plan"
    case "alibaba": "DashScope"
    case "zai": "Z.AI"
    case "zhipu": "Zhipu"
    default: id
    }
  }

  private func chooseRoute(_ id: String, keepKey: Bool = false) {
    guard route != id else { return }
    let preservedKey = key
    route = id
    let row = app.providers.first { string($0, "id") == id } ?? [:]
    selectedModel = id == app.provider ? app.model : ""
    key = keepKey ? preservedKey : ""
    message = ""
    models = []
    modelQuery = ""
    catalogError = ""
    catalogLoading = !id.isEmpty
    workspaceEndpoint = string(row, "workspace_endpoint_override")
    zaiTestReady = nil
    zaiTestMessage = ""
    resetWorkspaceModels()
  }

  private func loadCatalog(for id: String, key: String, attempt: Int = 0) async {
    guard !id.isEmpty else { return }
    let started = ContinuousClock.now
    do {
      var params: [String: Any] = ["provider": id]
      if !key.isEmpty { params["key"] = key }
      let payload = try await app.engine.call("providers.catalog.models", params) as? [String: Any] ?? [:]
      guard !Task.isCancelled, route == id else { return }
      let ids = payload["example_models"] as? [String] ?? []
      let names = payload["example_model_labels"] as? [String] ?? []
      models = ids.enumerated().compactMap { index, model in
        guard !requiresPlan(model, for: id) else { return nil }
        let label = index < names.count ? names[index] : model
        let modelSuffix = " · " + model
        if label.hasSuffix(modelSuffix) {
          return ModelRow(id: model, name: model, releaseDate: String(label.dropLast(modelSuffix.count)))
        }
        return ModelRow(id: model, name: label)
      }
      if selectedModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
        if ids.contains("qwen4-max") {
          selectedModel = "qwen4-max"
        } else if id == "google", ids.contains("gemini-4-neon") {
          selectedModel = "gemini-4-neon"
        } else if id == "zai", ids.contains("glm-5.3") {
          selectedModel = "glm-5.3"
        } else if id == "amazon", ids.contains("global.amazon.ergo-1.0") {
          selectedModel = "global.amazon.ergo-1.0"
        } else if id == "doubleword", ids.contains("Amazon-FMR/Ergo") {
          selectedModel = "Amazon-FMR/Ergo"
        } else if id == "doubleword", ids.contains("moonshotai/Kimi-K3.1-Pro") {
          selectedModel = "moonshotai/Kimi-K3.1-Pro"
        } else if let first = models.first {
          selectedModel = first.id
        }
      }
      catalogError = ""
      // Doubleword's call already finished. Hold the painting card long enough
      // to read when the network was quick. Other providers keep the saved
      // list on screen and replace it when a background fetch ends.
      if payload["fetched_live"] as? Bool == true {
        let floor = Duration.milliseconds(800)
        let elapsed = started.duration(to: .now)
        if elapsed < floor {
          try? await Task.sleep(for: floor - elapsed)
          guard !Task.isCancelled, route == id else { return }
        }
      }
      catalogLoading = false
      if id != "doubleword", payload["live_pending"] as? Bool == true, attempt < 20 {
        try? await Task.sleep(for: .milliseconds(400))
        guard !Task.isCancelled, route == id else { return }
        await loadCatalog(for: id, key: key, attempt: attempt + 1)
      }
      return
    } catch {
      guard !Task.isCancelled, route == id else { return }
      catalogError = "Model catalog unavailable. You can enter a model ID."
    }
    catalogLoading = false
  }

  private func testZaiConnection() {
    let endpoint = activeZaiEndpoint
    let entered = suppliedKey
    testingZai = true
    zaiTestReady = nil
    zaiTestMessage = ""
    Task {
      defer { testingZai = false }
      do {
        var params: [String: Any] = ["provider": "zai", "live": true, "endpoint": endpoint]
        if !entered.isEmpty { params["key"] = entered }
        let payload = try await app.engine.call("providers.check", params) as? [String: Any] ?? [:]
        zaiTestReady = payload["ready"] as? Bool == true
        zaiTestMessage = string(payload, "message", zaiTestReady == true ? "Connected to Z.AI." : "Z.AI connection check failed.")
      } catch {
        zaiTestReady = false
        zaiTestMessage = error.localizedDescription
      }
    }
  }

  private func useSavedKey() {
    let provider = route
    restoringKey = true
    message = ""
    Task {
      let restored = await app.restoreSavedProviderKey(provider)
      restoringKey = false
      if !restored { message = "The saved key could not be read." }
      else if credentialOnly { _ = app.finishConnectionSelection(); dismiss() }
    }
  }

  private func forgetKey() {
    guard app.confirm("Forget this provider key?",
      "Remove the key saved by SuperQode from macOS Keychain.", button: "Forget key") else { return }
    let provider = route
    saving = true
    Task {
      defer { saving = false }
      do {
        try await app.forgetCredential(provider)
        resetWorkspaceModels()
        message = "Saved key removed."
      } catch { message = error.localizedDescription }
    }
  }

  private func resetWorkspaceModels() {
    workspaceLookup = nil
    workspaceModels = []
    workspaceMessage = ""
  }

  private func loadWorkspaceModels() {
    let lookup = UUID()
    let isTokenPlan = tokenPlan
    workspaceLookup = lookup
    workspaceMessage = ""
    var params = ["provider": route, "endpoint": isTokenPlan ? activeTokenPlanEndpoint : workspaceEndpoint]
    if !suppliedKey.isEmpty { params["key"] = suppliedKey }
    Task {
      defer { if workspaceLookup == lookup { workspaceLookup = nil } }
      do {
        let result = try await app.engine.call("providers.models", params) as? [String: Any] ?? [:]
        guard workspaceLookup == lookup else { return }
        let details = result["model_details"] as? [[String: Any]] ?? []
        let names = Dictionary(details.map { (string($0, "id"), string($0, "name")) },
          uniquingKeysWith: { first, _ in first })
        let ids = string(result, "source") == "live" ? result["models"] as? [String] ?? [] : []
        var seen = Set<String>()
        workspaceModels = ids.filter {
          !requiresPlan($0, for: route) && (!isTokenPlan || codingModel($0)) && seen.insert($0).inserted
        }.map { ModelRow(id: $0, name: names[$0] ?? $0) }
        let label = isTokenPlan ? "Token Plan" : "workspace"
        workspaceMessage = ids.isEmpty
          ? string(result, "error", "No \(label) models returned.")
          : "Loaded \(workspaceModels.count) \(label) models."
      } catch {
        guard workspaceLookup == lookup else { return }
        workspaceModels = []
        workspaceMessage = error.localizedDescription
      }
    }
  }

  private func connect() {
    guard canConnect else { return }
    saving = true
    message = ""
    let provider = route
    let model = modelID
    let key = suppliedKey
    let remember = remember
    let endpoint = workspaceEndpoint.trimmingCharacters(in: .whitespacesAndNewlines)
    let editedEndpoint = (modelStudio || tokenPlan || isZai) && endpoint != string(self.provider, "workspace_endpoint_override")
      ? endpoint : nil
    Task {
      defer { saving = false }
      do {
        try await app.configureConnection(provider: provider, model: model, key: key,
          remember: remember, workspaceEndpoint: editedEndpoint)
        self.key = ""
        let stayed = app.finishConnectionSelection()
        if !app.projectID.isEmpty { app.showWelcome = false }
        let thinking = (model == "qwen4-max" || model == "qwen4-max-preview")
          ? " Thinking starts at low."
          : (app.harness == "codegem" && model.lowercased().hasPrefix("gemini-4-neon"))
          ? " Using CodeGem (optimized for Gemini & Gemma). Switch Thinking to Medium or Low for faster edits."
          : app.harness == "codegem"
          ? " Using CodeGem (optimized for Gemini & Gemma)." : ""
        if stayed {
          if provider == "alibaba-token-plan" {
            app.notice = "Connected \(provider)/\(model) for interactive coding. Factory Studio autonomous trials require a metered Model Studio key (qwen-intl or qwen-cn)." + thinking
          } else {
            app.notice = "Connected \(provider)/\(model). Factory Studio can use it." + thinking
          }
        } else {
          app.notice = app.projectID.isEmpty
            ? "Provider selected. Open a project, then use Test model." + thinking
            : "Provider selected. Use Test model to verify the connection." + thinking
        }
        app.showConnection = false
        dismiss()
      } catch { message = error.localizedDescription }
    }
  }
}

func codingModel(_ identifier: String) -> Bool {
  let lower = identifier.lowercased()
  return !lower.contains("embed")
    && !lower.contains("rerank")
    && !lower.hasPrefix("qwen-audio-")
    && !lower.hasPrefix("qwen-image-")
    && !lower.hasPrefix("wan")
}
func modelName(_ identifier: String) -> String {
  if let range = identifier.range(of: #"^(ollama|lmstudio):"#, options: .regularExpression) {
    return String(identifier[range.upperBound...])
  }
  return identifier
}

enum LocalPickerLayout { case classic, start }

/// Pick one installed local model and one harness, then start coding.
/// The `.start` layout is the shared Local AI Start view (see LocalAIStartView.swift).
struct InstalledLocalModelPicker: View {
  @State private var reviewerModel = ""
  @State private var reviewerMilliseconds = 0
  @State private var qualifying = false
  @EnvironmentObject var app: Workspace
  @DialogDismiss private var dismiss
  let project: String
  var dismissOnUse = false
  var active = true
  var preferredHarness = ""
  /// Local AI may embed a prompt after a model and harness are selected.
  var showsPrompt = false
  var openProject: (() -> Void)?
  var browseModels: (() -> Void)?
  var modelFit: [[String: Any]] = []
  var layout: LocalPickerLayout = .classic
  /// The Connect sheet uses a shorter header.
  var compact = false
  var openAdvanced: ((String) -> Void)?
  @State private var form: InstalledLocalDraft
  @State private var setupRequest: HarnessSetupRequest?
  @State private var learnMore = false
  @State private var confirmLarge = false
  @State private var hideContinue = false
  @State private var modelEngineFilter = ""
  @State private var discoveryFinished = false
  @State private var checkMessage = ""
  @State private var checkPassed = false
  @State private var downloadDraft = LocalQuickStartDraft()
  init(project: String, dismissOnUse: Bool = false, active: Bool = true, preferredHarness: String = "",
    showsPrompt: Bool = false, form: InstalledLocalDraft? = nil,
    openProject: (() -> Void)? = nil, browseModels: (() -> Void)? = nil,
    modelFit: [[String: Any]] = [], layout: LocalPickerLayout = .classic, compact: Bool = false,
    openAdvanced: ((String) -> Void)? = nil) {
    self.project = project; self.dismissOnUse = dismissOnUse; self.active = active
    self.preferredHarness = preferredHarness; self.showsPrompt = showsPrompt
    self.openProject = openProject; self.browseModels = browseModels; self.modelFit = modelFit
    self.layout = layout; self.compact = compact; self.openAdvanced = openAdvanced
    _form = State(initialValue: form ?? InstalledLocalDraft())
  }
  private var models: [[String: Any]] {
    get { form.models }
    nonmutating set { form.models = newValue }
  }
  private var engines: [[String: Any]] {
    get { form.engines }
    nonmutating set { form.engines = newValue }
  }
  private var harnesses: [[String: Any]] {
    get { form.harnesses }
    nonmutating set { form.harnesses = newValue }
  }
  private var harness: String {
    get { form.harness }
    nonmutating set { form.harness = newValue }
  }
  /// Local Gemma still needs the Google key for Gemini API CLI tools.
  private var codeGemLocal: Bool {
    if form.appleSelected { return false }
    if harness == "codegem" { return true }
    return harness.isEmpty && preferredHarness == "codegem"
  }
  private var selected: String {
    get { form.selected }
    nonmutating set { form.selected = newValue }
  }
  private var inferenceEngine: String {
    get { form.inferenceEngine }
    nonmutating set { form.inferenceEngine = newValue }
  }
  private var failure: String {
    get { form.failure }
    nonmutating set { form.failure = newValue }
  }
  @State private var busy = false
  @State private var modelSearch = ""
  @State private var progress = ""
  @State private var showDownload = false
  private var step: String {
    get { form.step }
    nonmutating set { form.step = newValue }
  }
  private var prompt: String {
    get { form.prompt }
    nonmutating set { form.prompt = newValue }
  }
  @State private var serverRequest: [String: Any]?

  private var selectable: [[String: Any]] {
    harnesses.filter { $0["selectable"] as? Bool == true }
  }
  private var harnessRow: [String: Any]? {
    harnesses.first { string($0, "id") == harness }
  }
  private var needsInstall: Bool {
    guard let row = harnessRow else { return false }
    return row["selectable"] as? Bool != true && !string(row, "install_extra").isEmpty
  }
  private var visibleModels: [[String: Any]] {
    models.filter { row in
      let name = string(row, "model") + " " + string(row, "name")
      return !name.localizedCaseInsensitiveContains("mmproj")
        && (layout == .start || inferenceEngine.isEmpty || string(row, "engine") == inferenceEngine)
    }
  }
  private var filteredModels: [[String: Any]] {
    let query = modelSearch.trimmingCharacters(in: .whitespacesAndNewlines)
    return visibleModels.filter {
      (modelEngineFilter.isEmpty || string($0, "engine") == modelEngineFilter)
        && (query.isEmpty || (string($0, "name") + " " + string($0, "model")).localizedCaseInsensitiveContains(query))
    }
  }
  private var selectedRow: [String: Any]? {
    visibleModels.first { string($0, "id") == selected }
  }
  /// A local server job must not block coding. Agent runs still do.
  private var agentBusy: Bool {
    app.jobs.contains {
      string($0, "kind") != "local"
        && ["running", "needs_approval", "queued", "cancelling"].contains(string($0, "status"))
    }
  }
  private var canStart: Bool {
    guard !busy, !project.isEmpty, !harness.isEmpty, !needsInstall, let row = selectedRow, !agentBusy else { return false }
    return row["advertised"] as? Bool == true || engineReady(string(row, "engine"))
  }
  private var outgoingPrompt: String {
    showsPrompt ? prompt.trimmingCharacters(in: .whitespacesAndNewlines) : ""
  }
  private var returnsToFactory: Bool { app.connectionReturnSection == "Factory Studio" }
  private var actionTitle: String {
    if returnsToFactory { return "Use in Factory" }
    if form.appleSelected { return "Start coding" }
    if !outgoingPrompt.isEmpty { return "Send" }
    guard let row = selectedRow else { return "Start coding" }
    if row["requires_load"] as? Bool == true { return "Load and code" }
    if row["advertised"] as? Bool == true { return "Start coding" }
    return "Start and code"
  }

  private var preparing: Bool { busy && !progress.isEmpty }
  private var warmupSubject: String {
    if progress.localizedCaseInsensitiveContains("install") {
      return string(harnessRow ?? [:], "name")
    }
    return string(selectedRow ?? [:], "name", string(selectedRow ?? [:], "model"))
  }

  private func refreshSelection() async {
    await load()
    if layout == .start {
      await loadStart()
      if !Task.isCancelled { discoveryFinished = true }
    }
  }

  private func afterDialog() {
    Task { await refreshSelection() }
  }

  var body: some View {
    selectionContent
      .sheet(item: $setupRequest, onDismiss: {
        if dismissOnUse && app.threadGuest != nil { dismiss() }
      }) { HarnessSetup(harnessID: $0.id) }
      .centeredDialog(isPresented: $showDownload, title: "Download a local model", onDismiss: afterDialog) {
        LocalQuickStartView(project: project, showInstalled: false, form: downloadDraft).environmentObject(app)
      }
      .centeredDialog(
        isPresented: Binding(get: { serverRequest != nil }, set: { if !$0 { serverRequest = nil } }),
        title: "Review local operation", onDismiss: afterDialog
      ) {
        if let serverRequest { LocalModelActionView(request: serverRequest).environmentObject(app) }
      }
      .centeredDialog(isPresented: $learnMore, title: "About Local AI") {
        LocalAILearnMoreView()
      }
  }

  private var selectionContent: some View {
    Group {
      if layout == .start { startLayout } else { classicLayout }
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    .task(id: project + "\n" + String(active) + "\n" + String(form.refreshToken) + "\n" + String(app.connected)) {
      guard active, app.connected else { return }
      await refreshSelection()
    }
    .onChange(of: [selected, harness, project]) { _, _ in checkMessage = "" }
    .onChange(of: form.appleSelected) { _, _ in checkMessage = "" }
    .onChange(of: models.map { string($0, "engine") }) { _, ids in
      if !ids.contains(modelEngineFilter) { modelEngineFilter = "" }
    }
    .onChange(of: selected) { _, _ in
      if layout == .start && form.automaticHarness { harness = suggestedHarness }
    }
    .onChange(of: inferenceEngine) { _, _ in
      if selectedRow == nil { selected = "" }
      failure = ""
    }
  }

  private var classicLayout: some View {
    VStack(alignment: .leading, spacing: 14) {
      if preparing {
        ModelWarmupCard(message: progress, subject: warmupSubject)
      } else if step == "model" {
        Text("Installed models").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        modelStep
      } else if let row = selectedRow {
        Text("Choose a harness").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        Label(string(row, "name", string(row, "model")) + " · " + modelCaption(row), systemImage: "cpu")
          .font(.callout).foregroundStyle(.secondary)
        if codeGemLocal { CodeGemAPIView().environmentObject(app) }
        harnessStep
      }
      if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
      if showsPrompt && step == "harness" && !needsInstall && !preparing {
        WritingField("Describe a change", text: $form.prompt).disabled(busy)
          .accessibilityIdentifier("local.prompt")
      }
      if !preparing { actions }
    }
  }

  private var actions: some View {
    HStack {
      if step == "harness" {
        Button("Back to models") { step = "model"; failure = "" }.disabled(busy)
          .accessibilityIdentifier("local.back")
      }
      Button("Refresh") { Task { await load() } }.disabled(busy)
      Spacer()
      if step == "model" {
        Button("Download a model…") {
          if let browseModels { browseModels() } else { showDownload = true }
        }.disabled(busy)
        if !serverEngine.isEmpty {
          Button("Context and server…") { serverRequest = ["action": "serve", "engine": serverEngine] }
            .disabled(busy || agentBusy)
        }
        if project.isEmpty {
          Button("Open project…", action: openProject ?? app.chooseProject)
            .disabled(app.openingProject || !app.connected)
        } else {
          Button("Choose harness", action: chooseHarnessStep).buttonStyle(.borderedProminent)
            .disabled(busy || selectedRow == nil)
            .accessibilityIdentifier("local.chooseHarness")
        }
      } else if step == "harness" {
        if needsInstall {
          Button("Install harness…") { Task { await installSelected() } }
            .buttonStyle(.borderedProminent).disabled(busy || project.isEmpty)
            .accessibilityIdentifier("local.install")
        } else {
          Button(actionTitle) { Task { await startCoding() } }
            .buttonStyle(.borderedProminent).disabled(!canStart)
            .accessibilityIdentifier("local.startCoding")
        }
      }
    }
  }

  /// The selected model's server, or the first installed runtime.
  private var serverEngine: String {
    if let row = selectedRow, !string(row, "engine").isEmpty { return string(row, "engine") }
    if !inferenceEngine.isEmpty { return inferenceEngine }
    if let row = engines.first(where: { $0["installed"] as? Bool == true || $0["running"] as? Bool == true }) {
      return string(row, "id")
    }
    return ""
  }

  private var harnessStep: some View {
    Group {
      if !preferredHarness.isEmpty && !busy && !harnesses.contains(where: { string($0, "id") == preferredHarness }) {
        Text("The selected harness can’t use this local model setup. Choose a compatible harness below.")
          .font(.callout).foregroundStyle(.secondary)
      }
      if harnesses.isEmpty && busy {
        ProgressView("Loading harnesses…").controlSize(.small)
      } else if harnesses.isEmpty && !busy {
        Text("No harness here can run a local model yet.")
          .foregroundStyle(.secondary)
      } else {
        harnessGrid(harnesses)
        if needsInstall {
          Text("Install this harness before connecting the model.").foregroundStyle(.secondary)
        }
      }
    }
  }

  private var modelStep: some View {
    VStack(alignment: .leading, spacing: 10) {
      if busy && models.isEmpty {
        ProgressView("Finding local models…").controlSize(.small)
      } else if models.isEmpty {
        Text("No local models found. Download a model or connect a local server.")
          .foregroundStyle(.secondary)
      } else {
        Picker("Runtime", selection: $form.inferenceEngine) {
          Text("All runtimes").tag("")
          Text("Ollama").tag("ollama")
          Text("LM Studio").tag("lmstudio")
          if models.contains(where: { string($0, "engine") == "ds4" }) {
            Text("DwarfStar").tag("ds4")
          }
        }.pickerStyle(.segmented).disabled(busy)
        ConnectionSearchField(title: "Search models", text: $modelSearch)
        if filteredModels.isEmpty && !busy {
          Text("No models match your search.").foregroundStyle(.secondary)
        }
        ScrollView {
          LazyVStack(spacing: 5) {
            ForEach(filteredModels, id: \.projectRowID) { row in
              let active = selected == string(row, "id")
              Button {
                selected = string(row, "id")
                failure = ""
              } label: {
                HStack(spacing: 12) {
                  Image(systemName: active ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(active ? Color.qAccent : .secondary).accessibilityHidden(true)
                  VStack(alignment: .leading, spacing: 2) {
                    Text(string(row, "name", string(row, "model"))).font(.headline).lineLimit(2)
                    Text(modelCaption(row)).font(.caption).foregroundStyle(.secondary)
                  }
                  Spacer(minLength: 0)
                }
                .padding(.horizontal, 10).padding(.vertical, 7).frame(minHeight: 36)
                .contentShape(Rectangle())
              }
              .buttonStyle(ConnectionChoiceStyle(selected: active))
              .disabled(busy)
              .accessibilityAddTraits(active ? .isSelected : [])
            }
          }
        }.frame(maxHeight: 360)
        if let row = selectedRow { Text(readiness(row)).font(.callout).foregroundStyle(.secondary) }
      }
    }
  }

  private func harnessGrid(_ rows: [[String: Any]]) -> some View {
    LazyVGrid(columns: [GridItem(.adaptive(minimum: 205), spacing: 8)], spacing: 8) {
      ForEach(rows, id: \.projectRowID) { row in
        let id = string(row, "id")
        let active = harness == id
        Button {
          choose(id)
        } label: {
          let note = string(row, "note")
          ConnectionCardLabel(title: string(row, "name"),
            subtitle: string(row, "description"),
            status: row["selectable"] as? Bool == true ? "Ready to connect" : note) {
            HarnessBadge(id: id, size: 27)
              .overlay(alignment: .bottomTrailing) {
                if active {
                  Image(systemName: "checkmark.circle.fill").font(.caption)
                    .foregroundStyle(.white, Color.qAccent).offset(x: 3, y: 3)
                }
              }
          }
        }
        .buttonStyle(ConnectionChoiceStyle(selected: active))
        .disabled(busy)
        .accessibilityIdentifier("local.harness." + id)
        .accessibilityAddTraits(active ? .isSelected : [])
      }
    }
  }

  private func chooseHarnessStep() {
    if harness.isEmpty && harnesses.contains(where: { string($0, "id") == preferredHarness }) {
      harness = preferredHarness
    }
    step = "harness"
  }

  private func choose(_ id: String) {
    harness = id
    failure = ""
    if !needsInstall { setupRequest = HarnessSetupRequest(id, in: app) }
  }

  private func modelCaption(_ row: [String: Any]) -> String {
    let engine = engineName(string(row, "engine"))
    var summary = [engine]
    if let size = row["size_gb"] as? Double, size > 0 {
      summary.append(String(format: "%.1f GB", size))
    }
    if let entry = fitRows.first(where: { $0.projectRowID == row.projectRowID }),
      let fit = entry["fit"] as? [String: Any], let rating = fit["rating"] as? String {
      summary.append(rating)
    }
    return summary.joined(separator: " · ")
  }

  private func readiness(_ row: [String: Any]) -> String {
    let id = string(row, "engine")
    let engine = engineName(id)
    if row["requires_load"] as? Bool == true { return "\(engine) will load this model before connecting." }
    if row["advertised"] as? Bool == true { return "\(engine) is ready. Start coding connects this model." }
    if engineReady(id) {
      if id == "lmstudio" && row["server_running"] as? Bool == true {
        return "LM Studio is open. Start and code will load this model, then connect it."
      }
      if id == "ds4" {
        if row["server_running"] as? Bool == true {
          return "DwarfStar is running. Start and code will check for its advertised model."
        }
        return "DwarfStar is configured and stopped. Start and code will launch it, then connect this model."
      }
      return "\(engine) is installed and stopped. Start and code will launch it, then connect this model."
    }
    return id == "ds4" ? "Set up DwarfStar to use this model." : "Install \(engine) to use this model."
  }

  private func engineReady(_ id: String) -> Bool {
    guard let row = engines.first(where: { string($0, "id") == id }) else { return false }
    return row["installed"] as? Bool == true || row["running"] as? Bool == true
  }

  private func load() async {
    busy = true
    defer { busy = false }
    do {
      try await reloadModels()
      guard !Task.isCancelled else { return }
      if !project.isEmpty {
        let options = try await app.engine.call("local.models.harnesses", ["project": project]) as? [[String: Any]] ?? []
        harnesses = options.filter { option in
          let id = string(option, "id")
          if returnsToFactory { return ["core", "silicon"].contains(id) }
          if layout == .start { return ["core", "silicon", "pipy", "workbench", "rlm"].contains(id) || id == preferredHarness }
          return id != "apple-local"
        }
      }
      if !harness.isEmpty && !harnesses.contains(where: { string($0, "id") == harness }) {
        harness = ""
      }
      if let prepared = form.preparedModel {
        form.preparedModel = nil
        inferenceEngine = prepared.engine
        if let row = visibleModels.first(where: { string($0, "model") == prepared.model }) {
          selected = row.projectRowID
          chooseHarnessStep()
        } else {
          step = "model"
          failure = "Refresh to find the model you just set up."
          return
        }
      }
      if selectedRow == nil {
        selected = ""
        step = "model"
      }
      failure = ""
    } catch { if !Task.isCancelled { failure = error.localizedDescription } }
  }

  private func installSelected() async {
    guard !project.isEmpty, needsInstall else { return }
    let name = string(harnessRow ?? [:], "name", "this harness")
    busy = true
    progress = "Installing \(name)…"
    defer { busy = false; progress = "" }
    do {
      let started = try await app.engine.call("local.models.install", [
        "project": project, "harness": harness,
      ]) as? [String: Any] ?? [:]
      if string(started, "status") == "completed" {
        await load()
        return
      }
      let id = string(started, "id")
      guard !id.isEmpty else { throw EngineError(message: "Could not start the install.") }
      for _ in 0..<600 {
        try await Task.sleep(for: .seconds(1))
        guard !Task.isCancelled else { throw CancellationError() }
        let status = try await app.engine.call(
          "local.models.install.status", ["id": id]
        ) as? [String: Any] ?? [:]
        if !string(status, "progress").isEmpty { progress = string(status, "progress") }
        let state = string(status, "status")
        if state == "completed" {
          await load()
          return
        }
        if state == "failed" {
          failure = string(status, "error", "The install did not finish.")
          return
        }
      }
      failure = "The install is still running. Press Install and continue again in a moment."
    } catch is CancellationError {
      return
    } catch {
      failure = error.localizedDescription
    }
  }

  private func reloadModels() async throws {
    let result = try await app.engine.call("local.models.installed", ["task": returnsToFactory ? "factory" : "code"]) as? [String: Any] ?? [:]
    guard !Task.isCancelled else { return }
    models = result["models"] as? [[String: Any]] ?? []
    engines = result["engines"] as? [[String: Any]] ?? []
  }

  private func startCoding() async -> Bool {
    guard canStart, let row = selectedRow else { return false }
    let outgoing = outgoingPrompt
    let returning = !app.connectionReturnSection.isEmpty
    busy = true
    progress = "Connecting…"
    var deliver = false
    defer {
      busy = false
      progress = ""
      if deliver { app.send(continueSession: false) }
    }
    do {
      let ready = try await bringOnline(row)
      await app.refreshJobs()
      guard app.projectID == project, !Task.isCancelled else { return false }
      let otherWork = app.jobs.contains {
        string($0, "kind") != "local"
          && ["running", "needs_approval", "queued", "cancelling"].contains(string($0, "status"))
      }
      guard !otherWork else {
        failure = "Finish the current run, then connect this model."
        return false
      }
      let selection: [String: Any] = [
        "project": project, "engine": string(ready, "engine"),
        "model": string(ready, "model"), "harness": harness,
      ]
      let result = try await app.engine.call("local.models.use", selection.merging(["preview": true]) { _, value in value }) as? [String: Any] ?? [:]
      guard app.projectID == project else { return false }
      let harnessID = string(result, "harness", harness)
      let providerID = string(result, "provider")
      let modelID = string(result, "model")
      guard !harnessID.isEmpty, !modelID.isEmpty else {
        failure = "The model connected, but Agent Space did not receive it. Choose the harness and model again."
        return false
      }
      // Factory drafting does not need a warmed coding session. Waiting here
      // leaves the connect sheet spinning until a local server finishes loading.
      if !returning {
        progress = "Warming the model so your first question is ready…"
        try await app.warmLocalModel(
          endpoint: string(result, "endpoint"),
          model: modelID,
          server: string(ready, "engine")
        )
      }
      guard app.projectID == project, !Task.isCancelled else { return false }
      // Recheck the selection after warm-up. Failure must leave the old binding intact.
      _ = try await app.engine.call("local.models.use", selection)
      guard app.projectID == project, !Task.isCancelled else { return false }
      // A coding start leaves the old thread first. Opening it restores that
      // thread's route and leaves Send disabled when this Mac has no connection yet.
      // Factory Studio keeps the open thread and returns to the studio.
      if !returning {
        app.selectJob("", restoreConnection: false)
      }
      app.checkingConnection = false
      if let route = result["route"] as? [String: Any] {
        app.chooseConnection(route)
        guard app.harness == string(route, "id") else { return false }
        app.provider = providerID
        app.model = modelID
        app.savePreferences()
      } else {
        app.chooseHarness(harnessID)
        app.chooseModelRoute(providerID, modelID)
        if returning { app.finishConnectionSelection() }
      }
      guard !app.connectionDisconnected, !app.model.isEmpty else {
        failure = "The model connected, but Agent Space did not keep it. Choose the harness and model again."
        return false
      }
      LocalAISetupMemory.save(
        engine: string(ready, "engine"), model: modelID,
        name: string(ready, "name", modelID), harness: harnessID)
      app.showWelcome = false
      let model = modelID
      let harnessName = selectable.first { string($0, "id") == harnessID }
        .map { string($0, "name") } ?? harnessID
      if returning {
        if !app.connectionReturnSection.isEmpty { app.finishConnectionSelection() }
        app.notice = "Connected \(model) with \(harnessName). Factory Studio can draft with it."
      } else {
        app.section = "Workspace"
        if outgoing.isEmpty {
          app.notice = "Connected \(model) with \(harnessName). Type your request, then press Send."
        } else {
          prompt = ""
          app.draft = outgoing
          deliver = true
        }
      }
      if dismissOnUse { dismiss() }
      return true
    } catch is CancellationError {
      return false
    } catch {
      failure = error.localizedDescription
      return false
    }
  }

  /// Start a stopped server, or load an LM Studio weight, then return the advertised model.
  private func bringOnline(_ row: [String: Any]) async throws -> [String: Any] {
    if row["advertised"] as? Bool == true {
      if row["requires_load"] as? Bool == true { return try await loadStudioModel(row) }
      return row
    }
    let engine = string(row, "engine")
    let name = engineName(engine)
    guard engineReady(engine) else {
      throw EngineError(
        message: engine == "ds4" ? "Set up DwarfStar to use this model." : "Install \(name) to use this model.")
    }
    if ["mlx", "llama.cpp"].contains(engine) && row["server_running"] as? Bool == true {
      throw EngineError(message: "Stop the current \(name) server before switching models.")
    }
    if row["server_running"] as? Bool != true {
      progress = "Starting \(name)…"
      try await startServer(engine, model: string(row, "model"))
    }
    if let match = try await waitForAdvertised(row) {
      if match["requires_load"] as? Bool == true { return try await loadStudioModel(match) }
      return match
    }
    throw EngineError(message: "\(name) started, but this model is not available yet. Refresh and try again.")
  }

  private func loadStudioModel(_ row: [String: Any]) async throws -> [String: Any] {
    progress = "Loading the model in LM Studio…"
    try await runLocal([
      "action": "load", "engine": "lmstudio", "model": string(row, "model"), "context": suggestedContext,
    ])
    guard let match = try await waitForAdvertised(row) else {
      throw EngineError(message: "LM Studio did not return this model. Refresh and try again.")
    }
    return match
  }

  private func startServer(_ engine: String, model: String) async throws {
    if engine == "ds4" {
      let config = try await app.engine.call("local.models.ds4") as? [String: Any] ?? [:]
      var request: [String: Any] = [
        "action": "serve", "engine": engine, "kv_cache": "auto",
        "context": config["context"] as? Int ?? 32768,
        "model": model.isEmpty ? string(config, "model") : model,
      ]
      for key in ["binary", "kv_disk_dir", "kv_disk_space_mb", "vision", "ssd_streaming"] {
        if let value = config[key] { request[key] = value }
      }
      try await runLocal(request)
      return
    }
    if engine == "mlx" || engine == "llama.cpp" {
      guard !model.isEmpty else { throw EngineError(message: "Choose a downloaded model first.") }
      try await runLocal(["action": "serve", "engine": engine, "kv_cache": "auto", "context": suggestedContext, "model": model])
      return
    }
    if engine == "lmstudio" || model.isEmpty {
      try await runLocal(["action": "serve", "engine": engine, "kv_cache": "auto", "context": suggestedContext, "model": ""])
      return
    }
    do {
      _ = try await app.engine.call("local.models.prepare", [
        "action": "serve", "engine": engine, "kv_cache": "auto", "context": suggestedContext, "model": model,
      ])
    } catch {
      try await runLocal(["action": "serve", "engine": engine, "kv_cache": "auto", "context": suggestedContext, "model": ""])
      return
    }
    try await runLocal(["action": "serve", "engine": engine, "kv_cache": "auto", "context": suggestedContext, "model": model])
  }

  @discardableResult
  private func runLocal(_ request: [String: Any]) async throws -> [String: Any] {
    let plan = try await app.engine.call("local.models.prepare", request) as? [String: Any] ?? [:]
    guard !string(plan, "id").isEmpty else { throw EngineError(message: "Could not prepare the local server.") }
    let job = try await app.engine.call("local.models.start", [
      "plan": string(plan, "id"),
      "expected_digest": string(plan, "digest"),
      "command_id": UUID().uuidString,
    ]) as? [String: Any] ?? [:]
    let id = string(job, "id")
    guard !id.isEmpty else { throw EngineError(message: "Could not start the local server.") }
    for _ in 0..<180 {
      try await Task.sleep(for: .seconds(1))
      guard !Task.isCancelled else { throw CancellationError() }
      let row = try await app.engine.call("jobs.get", ["id": id]) as? [String: Any] ?? [:]
      let state = string(row, "status")
      if state == "completed" { return row["result"] as? [String: Any] ?? [:] }
      if ["failed", "cancelled", "needs_approval"].contains(state) {
        let result = row["result"] as? [String: Any] ?? [:]
        throw EngineError(message: string(result, "error", "Could not finish starting the local server."))
      }
    }
    throw EngineError(message: "The local server is still starting. Wait a moment, then press Start coding again.")
  }

  private func waitForAdvertised(_ row: [String: Any]) async throws -> [String: Any]? {
    let engine = string(row, "engine")
    let model = string(row, "model")
    let needle = model.split(separator: "/").last.map(String.init)?.lowercased() ?? model.lowercased()
    let slug = needle
      .replacingOccurrences(of: ".gguf", with: "")
      .replacingOccurrences(of: " ", with: "-")
      .replacingOccurrences(of: "_", with: "-")
    for _ in 0..<20 {
      try await reloadModels()
      guard !Task.isCancelled else { throw CancellationError() }
      let advertised = models.filter { string($0, "engine") == engine && $0["advertised"] as? Bool == true }
      if let exact = advertised.first(where: { string($0, "model") == model }) { return exact }
      if engine == "llama.cpp", let filename = model.split(separator: "/").last,
        let match = advertised.first(where: { string($0, "model") == String(filename) }) { return match }
      if engine == "lmstudio", !needle.isEmpty {
        let matches = advertised.filter { string($0, "model").split(separator: "/").last?.lowercased() == needle }
        if matches.count == 1 { return matches[0] }
      }
      if engine == "ds4" {
        if let slugMatch = advertised.first(where: { string($0, "model").lowercased() == slug }) {
          return slugMatch
        }
        if let preferred = advertised.first(where: {
          ["deepseek-v4-flash", "deepseek-v4.1-flash", "laguna-s-2.1"].contains(string($0, "model").lowercased())
        }) {
          return preferred
        }
        if let first = advertised.first { return first }
      }
      try await Task.sleep(for: .seconds(1))
    }
    return nil
  }
}

// MARK: - Local AI Start layout
// Keep model selection and its coding setup visible before engine settings.

extension InstalledLocalModelPicker {
  private var fitRows: [[String: Any]] {
    modelFit.isEmpty ? (form.catalog["choices"] as? [[String: Any]] ?? []) : modelFit
  }
  private var startHardware: [String: Any] { form.catalog["hardware"] as? [String: Any] ?? [:] }
  private var startCapacity: [String: Any] { form.catalog["capacity"] as? [String: Any] ?? [:] }
  private var startStarter: [String: Any] { form.catalog["starter"] as? [String: Any] ?? [:] }
  private var otherEngines: [[String: Any]] {
    let rows = form.catalog["other_engines"] as? [[String: Any]] ?? []
    let listed = Set(mainEngines.map { string($0, "id") })
    return rows.filter {
      !listed.contains(string($0, "id")) && ($0["installed"] as? Bool == true || $0["running"] as? Bool == true)
    }
  }
  /// Specialist engines appear when already installed or under Advanced.
  private var mainEngines: [[String: Any]] {
    let catalogRows = form.catalog["engines"] as? [[String: Any]] ?? []
    var rows: [[String: Any]] = []
    for id in ["ollama", "lmstudio", "mlx", "llama.cpp", "ds4"] {
      if let row = engines.first(where: { string($0, "id") == id }) ?? catalogRows.first(where: { string($0, "id") == id }) {
        if id != "ds4" || row["installed"] as? Bool == true || row["running"] as? Bool == true { rows.append(row) }
      }
    }
    return rows
  }
  private var anyEngineInstalled: Bool {
    mainEngines.contains { $0["installed"] as? Bool == true || $0["running"] as? Bool == true }
  }
  private var appleState: String { string(form.apple, "state") }
  private var appleReady: Bool {
    if let value = form.apple["available"] as? Bool { return value }
    return (form.apple["available"] as? NSNumber)?.boolValue ?? false
  }
  private var sortedModels: [[String: Any]] {
    filteredModels.enumerated().sorted { left, right in
      let a = fitOrder(fitRating(left.element))
      let b = fitOrder(fitRating(right.element))
      return a == b ? left.offset < right.offset : a < b
    }.map { $0.element }
  }
  private var continueSetup: [String: String]? {
    let saved = LocalAISetupMemory.load()
    guard !hideContinue, !saved.isEmpty, !project.isEmpty else { return nil }
    if saved["engine"] == "apple" { return appleReady ? saved : nil }
    let engine = saved["engine"] ?? ""
    let model = saved["model"] ?? ""
    let harnessID = saved["harness"] ?? ""
    let availableModel = models.contains(where: {
      string($0, "engine") == engine && string($0, "model") == model
    }) || (engine == "ds4" && models.contains(where: { string($0, "engine") == "ds4" }))
    guard availableModel,
      selectable.contains(where: { string($0, "id") == harnessID }) else { return nil }
    return saved
  }
  private var startBlocker: String? {
    if project.isEmpty { return "Open a project to start coding." }
    if agentBusy { return "Finish the current run, then start coding." }
    if form.appleSelected {
      return appleReady ? nil : "Apple's on-device model is not available right now."
    }
    guard let row = selectedRow else {
      return models.isEmpty ? "Add a model to start coding." : "Choose a model to start coding."
    }
    if !string(localAdvice, "warning").isEmpty { return string(localAdvice, "warning") }
    if harness.isEmpty { return "Choose a harness." }
    if needsInstall { return nil }
    let engine = string(row, "engine")
    if row["advertised"] as? Bool != true && !engineReady(engine) {
      return engine == "ds4"
        ? "Set up DwarfStar to use this model."
        : "Install " + engineName(engine) + " to use this model."
    }
    return nil
  }

  private func engineName(_ id: String) -> String {
    switch id {
    case "llama.cpp": return "llama.cpp"
    case "lmstudio": return "LM Studio"
    case "ollama": return "Ollama"
    case "mlx": return "MLX-LM"
    case "ds4": return "DwarfStar"
    case "apple": return "Apple on-device"
    default: return id
    }
  }
  private func harnessName(_ id: String) -> String {
    if id == "apple-local" { return "Apple on-device" }
    return harnesses.first { string($0, "id") == id }.map { string($0, "name", id) } ?? id
  }
  private func harnessTitle(_ row: [String: Any]) -> String {
    var title = string(row, "name", string(row, "id"))
    if string(row, "id") == suggestedHarness { title += " · Suggested" }
    if row["selectable"] as? Bool != true { title += " · needs install" }
    return title
  }
  private func fitRating(_ row: [String: Any]) -> String {
    if let guidance = row["guidance"] as? [String: Any], let fit = guidance["fit"] as? [String: Any],
       string(fit, "rating") != "Unknown" { return string(fit, "rating", "Unknown") }
    guard let entry = fitRows.first(where: { $0.projectRowID == row.projectRowID }),
      let fit = entry["fit"] as? [String: Any] else { return "Unknown" }
    return string(fit, "rating", "Unknown")
  }
  private func fitOrder(_ rating: String) -> Int {
    switch rating {
    case "Fits": return 0
    case "Tight": return 1
    case "Too large": return 3
    default: return 2
    }
  }

  // MARK: Layout

  @ViewBuilder var startLayout: some View {
    if preparing {
      ModelWarmupCard(message: progress, subject: warmupSubject).padding(24)
    } else {
      VStack(spacing: 0) {
        ScrollViewReader { proxy in
          ScrollView {
            VStack(alignment: .leading, spacing: 16) {
              startHeader.id("local.top")
              if showingEngines {
                enginesSection
                macSection
                appleCard
                advancedLinks
              } else {
                if form.appleSelected {
                  appleSetup
                } else if let row = selectedRow {
                  localGuidance(row)
                } else if busy || !discoveryFinished && form.catalog.isEmpty {
                  HStack { ProgressView().controlSize(.small); Text("Checking installed models and memory…") }
                    .padding(.vertical, 10)
                } else if !anyEngineInstalled && models.isEmpty {
                  enginesSection
                } else if models.isEmpty {
                  emptyModels
                } else {
                  Label("Select a model to see its memory fit, suggested harness and context.", systemImage: "cpu")
                    .foregroundStyle(.secondary)
                }
                if codeGemLocal { CodeGemAPIView().environmentObject(app) }
                modelsSection
                if let saved = continueSetup, !returnsToFactory { continueCard(saved) }
                advancedLinks
              }
            }.padding(compact ? 16 : 22).frame(maxWidth: .infinity, alignment: .leading)
          }
          .onChange(of: selected) { previous, _ in
            if !previous.isEmpty { proxy.scrollTo("local.top", anchor: .top) }
          }
          .onChange(of: [form.appleSelected, showingEngines]) { _, _ in
            proxy.scrollTo("local.top", anchor: .top)
          }
        }
        if !showingEngines {
          Divider()
          startFooter.padding(.horizontal, 22).padding(.vertical, 12).background(Color.qPanel)
        } else if !failure.isEmpty {
          Text(failure).foregroundStyle(.orange).padding(12).textSelection(.enabled)
        }
      }
      .alert("This model may be too large for your Mac", isPresented: $confirmLarge) {
        Button("Start anyway") { beginCoding() }
        Button("Cancel", role: .cancel) {}
      } message: {
        Text("It can run slowly or make your Mac unresponsive. A model marked Fits is a better choice.")
      }
    }
  }

  private var showingEngines: Bool { !compact && app.localAITab == "engines" }

  @ViewBuilder private var advancedLinks: some View {
    if let openAdvanced {
      HStack(spacing: 12) {
        nativeButton("local.runtimes.show", action: { openAdvanced("runtimes") }, title: "Engines and performance") {
          Label("Engine settings", systemImage: "slider.horizontal.3")
        }
        nativeButton("local.start.swiftMLX", action: { openAdvanced("swift-mlx") }, title: "Swift MLX") {
          Text("Swift MLX")
        }
        nativeButton("local.start.exo", action: { openAdvanced("exo") }, title: "Set up exo cluster") {
          Text("Set up exo cluster")
        }
      }
    }
  }

  private var startHeader: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 10) {
        VStack(alignment: .leading, spacing: 4) {
          Text(showingEngines ? "Local engines" : returnsToFactory ? "Local AI for Factory" : "Local AI")
            .font(compact ? .title2.weight(.semibold) : .largeTitle.weight(.semibold))
            .accessibilityAddTraits(.isHeader)
          Label(startHardware.isEmpty ? "This Mac" : macLine, systemImage: "laptopcomputer")
            .font(.callout).foregroundStyle(.secondary)
        }
        Spacer(minLength: 4)
        if let openAdvanced, !showingEngines {
          nativeButton("local.trending", action: { openAdvanced("trending") }, title: "Trending models") {
            Label("Trending models", systemImage: "chart.line.uptrend.xyaxis")
          }.disabled(busy).accessibilityIdentifier("local.trending")
            .help("Open the library. Nothing goes online until you choose Refresh online.")
          if compact {
            Button("Engines") { openAdvanced("engines") }
          }
        }
        Button { Task { await refreshSelection() } } label: {
          Image(systemName: "arrow.clockwise")
        }.disabled(busy).help("Refresh models and engines").accessibilityLabel("Refresh models and engines")
        Button { learnMore = true } label: { Image(systemName: "info.circle") }
          .buttonStyle(.plain).foregroundStyle(.secondary)
          .accessibilityLabel("About Local AI").help(LocalAINotice.copy)
      }
      if !preferredHarness.isEmpty && !harnesses.isEmpty
        && !harnesses.contains(where: { string($0, "id") == preferredHarness }) {
        Text("The selected harness can’t use this model. Choose a compatible one below.")
          .font(.callout).foregroundStyle(.secondary)
      }
    }
  }

  private func continueCard(_ saved: [String: String]) -> some View {
    let apple = saved["engine"] == "apple"
    let model = saved["name"].flatMap { $0.isEmpty ? nil : $0 } ?? saved["model"] ?? ""
    let parts = apple
      ? ["Apple on-device model", "Built into your Mac"]
      : [model, engineName(saved["engine"] ?? ""), harnessName(saved["harness"] ?? "")]
    return HStack(spacing: 12) {
      Image(systemName: "arrow.uturn.forward.circle.fill").font(.title2).foregroundStyle(Color.qAccent)
        .accessibilityHidden(true)
      VStack(alignment: .leading, spacing: 2) {
        Text("Continue with " + parts.joined(separator: " · ")).font(.headline).lineLimit(2)
        Text("Your last local setup is still available.").font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
      Button("Change") { hideContinue = true }.disabled(busy)
      Button("Continue") { continueWith(saved) }.buttonStyle(BrandButtonStyle())
        .disabled(busy || agentBusy)
        .accessibilityIdentifier("local.continue")
    }.padding(14).brandSurface()
  }

  // MARK: Built into your Mac

  private var appleStatusLine: String {
    switch appleState {
    case "": return "Checking availability…"
    case "ready": return "Ready on this Mac"
    case "intelligence-disabled": return "Turn on Apple Intelligence in System Settings to use it."
    case "model-not-ready": return "Apple Intelligence is still preparing the model. Keep your Mac on power and check again soon."
    case "device-ineligible", "unsupported-system": return "Not available on this Mac. Ollama, LM Studio, or DwarfStar below can run models locally instead."
    default: return string(form.apple, "guidance", "Not available right now.")
    }
  }

  private var appleCard: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Built into your Mac").font(.headline).accessibilityAddTraits(.isHeader)
      HStack(alignment: .center, spacing: 14) {
        Image(systemName: "apple.logo").font(.system(size: 26)).frame(width: 34).accessibilityHidden(true)
        VStack(alignment: .leading, spacing: 3) {
          Text("Apple on-device model").font(.headline)
          Text("Use Silicon Harness with Apple Intelligence’s built-in model.")
            .font(.callout).foregroundStyle(.secondary)
          Text(appleStatusLine).font(.caption).foregroundStyle(appleReady ? Color.green : Color.secondary)
            .accessibilityIdentifier("local.start.appleStatus")
          AppleContextLabel(status: form.apple)
          if !app.appleProjectHarnesses.isEmpty && appleState == "ready" { appleHarnessPicker }
        }
        Spacer(minLength: 8)
        appleAction
      }.padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
    }.accessibilityElement(children: .contain).accessibilityIdentifier("local.start.apple")
  }

  /// The Apple harness for this project. Falls back to the Silicon Harness.
  private var appleHarness: String { app.appleHarnessChoice(form.appleHarness) }

  /// Shown only when the project has Apple-compatible harness files.
  private var appleHarnessPicker: some View {
    Picker("Harness:", selection: Binding(get: { appleHarness }, set: {
      form.appleHarness = $0
      setupRequest = HarnessSetupRequest($0, in: app)
    })) {
      Text("Silicon Harness").tag("silicon")
      ForEach(app.appleProjectHarnesses, id: \.projectRowID) { row in
        Text(string(row, "name", string(row, "id")) + " · This project").tag(string(row, "id"))
      }
    }
    .pickerStyle(.menu).fixedSize().disabled(busy)
    .accessibilityIdentifier("local.appleHarnessPicker")
  }

  @ViewBuilder private var appleAction: some View {
    switch appleState {
    case "ready":
      Button("Use Silicon Harness") {
        form.appleSelected = true
        startSelected()
      }.buttonStyle(BrandButtonStyle()).disabled(busy || agentBusy || project.isEmpty)
        .accessibilityIdentifier("local.useApple")
    case "intelligence-disabled":
      Button("Open System Settings") { openAppleIntelligenceSettings() }
    case "device-ineligible", "unsupported-system":
      EmptyView()
    default:
      Button("Check again") { Task { await loadApple() } }.disabled(busy)
    }
  }

  private func openAppleIntelligenceSettings() {
    for value in ["x-apple.systempreferences:com.apple.Siri-Settings.extension", "x-apple.systempreferences:"] {
      if let url = URL(string: value), NSWorkspace.shared.open(url) { return }
    }
  }

  // MARK: Inference engines

  private var enginesSection: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Choose an engine to run your models").font(.headline).accessibilityAddTraits(.isHeader)
      VStack(spacing: 0) {
        if mainEngines.isEmpty {
          HStack(spacing: 8) {
            ProgressView().controlSize(.small)
            Text("Looking for local engines…").foregroundStyle(.secondary)
            Spacer()
          }.padding(14)
        }
        ForEach(Array(mainEngines.enumerated()), id: \.offset) { index, row in
          if index > 0 { Divider() }
          engineRow(row)
        }
      }.brandSurface()
      if !mainEngines.isEmpty && !anyEngineInstalled {
        Text("Choose one engine to get started. Review the install here or use the publisher’s instructions.")
          .font(.callout).foregroundStyle(.secondary)
      }
      if !otherEngines.isEmpty {
        HStack(spacing: 6) {
          Text("Also found: " + otherEngines.map { string($0, "name", string($0, "id")) }.joined(separator: ", "))
            .font(.caption).foregroundStyle(.secondary)
          if openAdvanced != nil {
            Button("Open in Advanced") { openAdvanced?("runtimes") }.buttonStyle(.link).font(.caption)
          }
        }
      }
    }
  }

  private func engineStatus(_ row: [String: Any]) -> String {
    let id = string(row, "id")
    if row["running"] as? Bool == true {
      let count = models.filter { string($0, "engine") == id }.count
      return "Running · \(count) " + (count == 1 ? "model" : "models")
    }
    if id == "ds4" {
      return row["installed"] as? Bool == true ? "Configured · not running" : "Not set up"
    }
    return row["installed"] as? Bool == true ? "Installed · not running" : "Not installed"
  }

  private func engineRow(_ row: [String: Any]) -> some View {
    let id = string(row, "id")
    let installed = row["installed"] as? Bool == true
    let running = row["running"] as? Bool == true
    let cli = row["cli_available"] as? Bool == true
    let canServe = installed && (id != "lmstudio" || cli || running)
    let dot: Color = running ? .green : installed ? .orange : Color.secondary.opacity(0.4)
    return HStack(spacing: 10) {
      Circle().fill(dot).frame(width: 8, height: 8).accessibilityHidden(true)
      VStack(alignment: .leading, spacing: 2) {
        HStack(spacing: 6) {
          Text(string(row, "name", engineName(id))).font(.headline)
          if id == "lmstudio" && !installed && !running {
            Text("Recommended").font(.caption2).padding(.horizontal, 6).padding(.vertical, 2)
              .background(Color.qAccent.opacity(0.15), in: Capsule())
          }
        }
        Text(engineStatus(row)).font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
      if id == "ds4" {
        if !running {
          Button(installed ? "Configure DS4…" : "Set up DS4…") {
            failure = ""
            serverRequest = ["action": "serve", "engine": "ds4"]
          }.disabled(busy || agentBusy)
            .accessibilityIdentifier("local.engine.setup.ds4")
          if canServe {
            Button("Start") { Task { await startEngine(id) } }.disabled(busy || agentBusy)
              .accessibilityIdentifier("local.engine.start.ds4")
          }
        }
      } else if id == "mlx" && !installed && !running {
        Button("Install Python MLX…") { serverRequest = ["action": "install", "engine": "mlx"] }
          .disabled(busy)
      } else if id == "mlx" {
        Button("Download MLX model…") {
          serverRequest = ["action": "download", "engine": "mlx", "format": "mlx",
                           "source": "hf", "model": "mlx-community/Qwen3-4B-Instruct-2507-4bit",
                           "edit_model": true]
        }.disabled(busy)
      } else if id == "lmstudio" && !cli && !running {
        Button(installed ? "Set up LM Studio" : "Install LM Studio") {
          serverRequest = ["action": "install", "engine": "lmstudio"]
        }.disabled(busy)
      } else if !installed && !running, let install = row["install"] as? [String: Any], install["automatic"] as? Bool == true {
        Button("Review install…") { serverRequest = ["action": "install", "engine": id] }.disabled(busy)
      } else if id == "llama.cpp" && !running && installed {
        Button("Choose GGUF…") { serverRequest = ["action": "serve", "engine": id] }.disabled(busy)
      } else if canServe && !running {
        Button("Start") { Task { await startEngine(id) } }.disabled(busy || agentBusy)
          .accessibilityIdentifier("local.engine.start." + id)
      }
      if !installed && !running && id != "ds4", let install = row["install"] as? [String: Any],
        let url = URL(string: string(install, "docs_url")), url.scheme == "https" {
        Link("Manual setup", destination: url)
      }
      if canServe || running {
        engineMenu(id: id, canStop: row["can_stop"] as? Bool == true)
      }
    }.padding(.horizontal, 14).padding(.vertical, 10)
      .accessibilityElement(children: .contain).accessibilityIdentifier("local.engine." + id)
  }

  private func engineMenu(id: String, canStop: Bool) -> some View {
    Menu {
      Button("Context and server…") { serverRequest = ["action": "serve", "engine": id] }
      if let row = selectedRow, !form.appleSelected, string(row, "engine") == id, row["advertised"] as? Bool == true {
        Button("Unload " + string(row, "name", string(row, "model")) + "…") {
          serverRequest = ["action": "unload", "engine": id, "model": string(row, "model")]
        }
      }
      if canStop {
        Button("Stop server…") { serverRequest = ["action": "stop", "engine": id] }
      }
    } label: {
      Image(systemName: "ellipsis.circle")
    }
    .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
    .disabled(busy || agentBusy)
    .help("More actions for " + engineName(id))
    .accessibilityLabel("More actions for " + engineName(id))
  }

  // MARK: Your Mac

  private var macLine: String {
    var line = string(startHardware, "chip", "This Mac")
    if let memory = startHardware["unified_memory_gb"] as? Int { line += " · \(memory) GB memory" }
    return line
  }
  private var starterLine: String {
    let model = string(startStarter, "model")
    guard !model.isEmpty else { return "" }
    return startStarter["installed"] as? Bool == true
      ? "A good starter is already installed: " + model
      : "Suggested starter: " + model
  }

  private var macSection: some View {
    VStack(alignment: .leading, spacing: 8) {
      Text("Your Mac").font(.headline).accessibilityAddTraits(.isHeader)
      VStack(alignment: .leading, spacing: 4) {
        if startHardware.isEmpty {
          Text("Checking chip and memory…").font(.callout).foregroundStyle(.secondary)
        } else {
          Label(macLine, systemImage: "laptopcomputer").font(.callout)
          if !string(startCapacity, "summary").isEmpty {
            Text(string(startCapacity, "summary")).font(.callout).foregroundStyle(.secondary)
          }
          if !starterLine.isEmpty {
            Text(starterLine).font(.callout).foregroundStyle(.secondary)
          }
        }
        if let warning = ((form.catalog["guardrails"] as? [String: Any])?["warnings"] as? [String])?.first {
          Text(warning).font(.caption).foregroundStyle(.orange)
        }
      }
      .padding(14).frame(maxWidth: .infinity, alignment: .leading).brandSurface()
      .help("Estimates assume about 70% of memory is available to models, with headroom. They are guidance, not a guarantee.")
    }
  }

  // MARK: Models

  private var modelsSection: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("On this Mac").font(.title3.weight(.semibold)).accessibilityAddTraits(.isHeader)
        Spacer()
        if let openAdvanced, compact {
          Button("Model library") { openAdvanced("models") }.disabled(busy)
            .accessibilityIdentifier("local.browseModels")
        }
        Button { openDownload(choice: "") } label: {
          Label("Download a model…", systemImage: "arrow.down.circle")
        }.disabled(busy)
      }
      if returnsToFactory {
        Text("You can go back and generate starter settings without a model. Use in Factory skips the coding warm-up.")
          .font(.caption).foregroundStyle(.secondary)
        Button("Back to Factory") {
          app.finishConnectionSelection()
          dismiss()
        }
      }
      if !visibleModels.isEmpty {
        HStack {
          ConnectionSearchField(title: "Search installed models", text: $modelSearch)
          Picker("Engine", selection: $modelEngineFilter) {
            Text("All engines").tag("")
            ForEach(Set(visibleModels.map { string($0, "engine") }).sorted(), id: \.self) { id in
              Text(engineName(id)).tag(id)
            }
          }.labelsHidden().frame(width: 154).accessibilityIdentifier("local.engineFilter")
        }
      }
      VStack(spacing: 5) {
        if showAppleRow { appleModelRow }
        ForEach(sortedModels, id: \.projectRowID) { row in modelRow(row) }
        if filteredModels.isEmpty && !showAppleRow && !models.isEmpty {
          Text("No models match your search.").foregroundStyle(.secondary).padding(10)
        }
      }
    }
  }

  private var showAppleRow: Bool {
    modelEngineFilter.isEmpty && (modelSearch.isEmpty || "Apple on-device model".localizedCaseInsensitiveContains(modelSearch))
  }

  private var localAdvice: [String: Any] { selectedRow?["guidance"] as? [String: Any] ?? [:] }
  private var suggestedHarness: String {
    let id = string(localAdvice, "harness", "core")
    return selectable.contains(where: { string($0, "id") == id }) ? id : ""
  }
  private var suggestedContext: Int { localAdvice["context"] as? Int ?? 8192 }

  private var appleSetup: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Image(systemName: "apple.logo").font(.title).frame(width: 38)
        VStack(alignment: .leading, spacing: 3) {
          Text("Apple on-device model").font(.title2.weight(.semibold))
          Text("Built into macOS · No download").font(.callout).foregroundStyle(.secondary)
        }
        Spacer()
        if !returnsToFactory { appleHarnessPicker }
      }
      Text("Best for short questions and focused edits. Start a fresh conversation when you change tasks.")
        .font(.callout).foregroundStyle(.secondary)
    }.localSetupSurface()
  }

  private func localGuidance(_ row: [String: Any]) -> some View {
    let options = localAdvice["options"] as? [[String: Any]] ?? []
    let current = options.first { string($0, "id") == harness } ?? [:]
    let detail = string(current, "detail", string(localAdvice, "reason"))
    let rating = fitRating(row)
    return VStack(alignment: .leading, spacing: 13) {
      HStack(spacing: 12) {
        LocalModelMark(model: string(row, "model"), size: 42)
        VStack(alignment: .leading, spacing: 3) {
          Text(string(row, "name", string(row, "model"))).font(.title2.weight(.semibold))
            .lineLimit(1).truncationMode(.middle).help(string(row, "model"))
          HStack(spacing: 7) {
            Text(modelDetail(row, rating: rating))
            if row["advertised"] as? Bool == true {
              Label("Available", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
            }
          }.font(.callout).foregroundStyle(.secondary)
        }
        Spacer(minLength: 2)
        if rating != "Unknown" { fitPill(rating) }
      }
      Divider()
      ViewThatFits(in: .horizontal) {
        HStack(alignment: .top, spacing: 18) {
          harnessSetup(detail).frame(minWidth: 250, idealWidth: 280, maxWidth: .infinity, alignment: .leading)
          contextSetup.frame(minWidth: 220, idealWidth: 250, maxWidth: .infinity, alignment: .leading)
        }
        VStack(alignment: .leading, spacing: 10) { harnessSetup(detail); contextSetup }
      }
      if !string(localAdvice, "warning").isEmpty {
        Text(string(localAdvice, "warning")).font(.callout).foregroundStyle(.orange)
      }
      if ["core", "silicon", "pipy", "workbench"].contains(harness) && !returnsToFactory {
        Divider()
        HStack(spacing: 10) {
          nativeButton("local.checkSample", action: { Task { await checkSample(row) } }, title: "Check sample edit") {
            Label("Check sample edit", systemImage: "checkmark.circle")
          }.disabled(busy || startBlocker != nil || fitRating(row) == "Too large")
            .accessibilityIdentifier("local.checkSample")
          Text("Tests a temporary file in up to 6 turns. Your project stays untouched.")
            .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        if !checkMessage.isEmpty {
          Label(checkMessage, systemImage: checkPassed ? "checkmark.circle.fill" : "exclamationmark.triangle")
            .font(.callout).foregroundStyle(checkPassed ? Color.green : Color.orange)
        }
      }
      if string(row, "engine") == "lmstudio" {
        Text("If LM Link is enabled, check which device will run the model.").font(.caption).foregroundStyle(.secondary)
      }
      if row["advertised"] as? Bool != true || row["requires_load"] as? Bool == true {
        Text(readiness(row)).font(.caption).foregroundStyle(.secondary)
      }
    }.localSetupSurface()
  }

  private func harnessSetup(_ detail: String) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Label(returnsToFactory ? "Factory worker" : "Coding harness", systemImage: "wrench.and.screwdriver")
        .font(.subheadline.weight(.medium)).foregroundStyle(.secondary)
      HStack(spacing: 8) {
        HarnessBadge(id: harness, size: 23)
        if harnesses.isEmpty {
          Text(string(localAdvice, "harness").isEmpty ? "Unavailable" :
            string(localAdvice, "harness").capitalized + " · Suggested").font(.headline)
        } else {
          Picker("Harness", selection: Binding(
            get: { form.automaticHarness ? "auto" : harness },
            set: { value in
              form.automaticHarness = value == "auto"
              if form.automaticHarness {
                harness = suggestedHarness
                failure = ""
              } else {
                choose(value)
              }
            })) {
              Text(suggestedHarness.isEmpty ? "Automatic" : "Auto · " + harnessName(suggestedHarness)).tag("auto")
              Divider()
              ForEach(harnesses, id: \.projectRowID) { entry in
                Text(harnessTitle(entry)).tag(string(entry, "id"))
              }
            }.labelsHidden().frame(maxWidth: 205).disabled(busy)
            .accessibilityIdentifier("local.harnessPicker")
        }
      }
      if !detail.isEmpty && detail != string(localAdvice, "warning") {
        Text(detail).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
      }
    }
  }

  private var contextSetup: some View {
    VStack(alignment: .leading, spacing: 6) {
      Label("Context window", systemImage: "doc.on.doc").font(.subheadline.weight(.medium)).foregroundStyle(.secondary)
      if localAdvice["context"] != nil {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
          Text("\(suggestedContext.formatted()) tokens").font(.headline).monospacedDigit()
          Text(string(localAdvice, "context_source")).font(.caption).foregroundStyle(.secondary)
        }.frame(minHeight: 23).help("Includes instructions, tools and replies.")
        Text(string(localAdvice, "scope")).font(.callout).foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
      } else {
        Text("Context unknown").font(.headline)
        Text("Start with a small file.").font(.callout).foregroundStyle(.secondary)
      }
    }
  }

  private func checkSample(_ row: [String: Any]) async {
    let choice = selected
    let profile = harness
    guard !busy, startBlocker == nil else { return }
    busy = true
    checkMessage = ""
    failure = ""
    progress = "Preparing the sample…"
    defer { busy = false; progress = "" }
    do {
      let ready = try await bringOnline(row)
      guard !Task.isCancelled, app.projectID == project, choice == selected, profile == harness else { return }
      progress = "Checking a sample edit without opening your project…"
      let result = try await runLocal([
        "action": "verify", "check": "native-edit", "engine": string(ready, "engine"),
        "model": string(ready, "model"), "harness": profile,
      ])
      guard !Task.isCancelled, app.projectID == project, choice == selected, profile == harness else { return }
      let verification = result["verification"] as? [String: Any] ?? [:]
      checkPassed = string(verification, "status") == "passed"
      checkMessage = string(verification, "note", "No edit result was returned. Review the model check in Advanced.")
    } catch is CancellationError {
      return
    } catch {
      checkPassed = false
      checkMessage = error.localizedDescription
    }
  }

  @ViewBuilder private var emptyModels: some View {
    if !anyEngineInstalled {
      Text("Set up an engine to see your models.").foregroundStyle(.secondary)
        .frame(maxWidth: .infinity, alignment: .leading).padding(10)
    } else if !startStarter.isEmpty && startStarter["installed"] as? Bool != true {
      starterCard
    } else {
      Text("Download a model to get started.").foregroundStyle(.secondary)
        .frame(maxWidth: .infinity, alignment: .leading).padding(10)
    }
  }

  private var starterCard: some View {
    let fit = startStarter["fit"] as? [String: Any] ?? [:]
    return HStack(spacing: 12) {
      Image(systemName: "arrow.down.circle.fill").font(.title2).foregroundStyle(Color.qAccent)
        .accessibilityHidden(true)
      VStack(alignment: .leading, spacing: 3) {
        Text("Get a starter model").font(.headline)
        Text(string(startStarter, "model") + " · " + engineName(string(startStarter, "engine"))).font(.callout)
        Text(string(fit, "verdict", "Size estimate unavailable")).font(.caption).foregroundStyle(.secondary)
      }
      Spacer()
      Button("Download") { openDownload(choice: string(startStarter, "id")) }
        .buttonStyle(BrandButtonStyle()).disabled(busy)
        .accessibilityIdentifier("local.starter.download")
    }.padding(14).brandSurface()
  }

  private var appleModelRow: some View {
    let chosen = form.appleSelected
    return Button {
      form.appleSelected = true
      failure = ""
    } label: {
      HStack(spacing: 12) {
        Image(systemName: chosen ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(chosen ? Color.qAccent : Color.secondary).accessibilityHidden(true)
        Image(systemName: "apple.logo").frame(width: 16).accessibilityHidden(true)
        VStack(alignment: .leading, spacing: 2) {
          Text("Apple on-device model").font(.headline)
          Text(appleReady ? "Built in · no download" : appleStatusLine)
            .font(.caption).foregroundStyle(.secondary).lineLimit(2)
        }
        Spacer(minLength: 0)
        if appleReady { fitPill("Built in") }
      }
      .padding(.horizontal, 10).padding(.vertical, 7).frame(minHeight: 36)
      .contentShape(Rectangle())
    }
    .buttonStyle(ConnectionChoiceStyle(selected: chosen))
    .disabled(busy || !appleReady)
    .accessibilityIdentifier("local.model.apple")
    .accessibilityAddTraits(chosen ? .isSelected : [])
  }

  private func modelRow(_ row: [String: Any]) -> some View {
    let chosen = !form.appleSelected && selected == string(row, "id")
    let rating = fitRating(row)
    return Button {
      form.appleSelected = false
      selected = string(row, "id")
      failure = ""
    } label: {
      HStack(spacing: 12) {
        Image(systemName: chosen ? "checkmark.circle.fill" : "circle")
          .foregroundStyle(chosen ? Color.qAccent : Color.secondary).accessibilityHidden(true)
        LocalModelMark(model: string(row, "model"), size: 28)
        VStack(alignment: .leading, spacing: 2) {
          Text(string(row, "name", string(row, "model"))).font(.headline).lineLimit(1).truncationMode(.middle)
          Text(modelDetail(row, rating: rating)).font(.caption).foregroundStyle(.secondary)
        }
        Spacer(minLength: 0)
        if rating != "Unknown" { fitPill(rating) }
      }
      .padding(.horizontal, 10).padding(.vertical, 7).frame(minHeight: 36)
      .contentShape(Rectangle())
    }
    .buttonStyle(ConnectionChoiceStyle(selected: chosen))
    .disabled(busy)
    .accessibilityIdentifier("local.model." + string(row, "id"))
    .accessibilityAddTraits(chosen ? .isSelected : [])
  }

  private func modelDetail(_ row: [String: Any], rating: String) -> String {
    var parts = [engineName(string(row, "engine"))]
    if let size = row["size_gb"] as? Double, size > 0 { parts.append(String(format: "%.1f GB", size)) }
    if rating == "Too large" { parts.append("May slow down your Mac") }
    return parts.joined(separator: " · ")
  }

  private func fitPill(_ rating: String) -> some View {
    let color: Color
    switch rating {
    case "Fits": color = .green
    case "Tight": color = .orange
    case "Too large": color = .red
    default: color = .secondary
    }
    return Text(rating).font(.caption.weight(.semibold)).foregroundStyle(color)
      .padding(.horizontal, 8).padding(.vertical, 3)
      .background(color.opacity(0.14), in: Capsule())
  }

  // MARK: Footer

  @ViewBuilder private var quorumCheck: some View {
    if !form.appleSelected, !returnsToFactory, let row = selectedRow, string(row, "engine") == "ollama" {
      let model = string(row, "model")
      Button(qualifying ? "Testing…" : reviewerModel == model ? "Quorum passed" : "Test for Quorum") {
        qualifying = true
        reviewerModel = ""
        failure = ""
        Task {
          defer { qualifying = false }
          do {
            let record = try await app.engine.call("quorum.qualify_local", ["model": model], timeout: .seconds(120)) as? [String: Any]
            reviewerMilliseconds = record?["elapsed_ms"] as? Int ?? 0
            reviewerModel = model
          } catch { failure = error.localizedDescription }
        }
      }.disabled(qualifying || busy || agentBusy || !app.connected)
        .help(reviewerModel == model ? "Passed in \(reviewerMilliseconds) ms. Available to Quorum for 24 hours." :
          "Test whether this Ollama model can find a sample bug. No project files or downloads.")
    }
  }

  private var startFooter: some View {
    HStack(spacing: 12) {
      if form.appleSelected {
        Label("Harness: " + (appleHarness == "silicon" ? "Silicon Harness" : string(app.harnessRow(appleHarness) ?? [:], "name", appleHarness)),
          systemImage: "apple.logo").font(.callout).foregroundStyle(.secondary)
      } else if let row = selectedRow, failure.isEmpty, startBlocker == nil {
        VStack(alignment: .leading, spacing: 2) {
          Text(string(row, "name", string(row, "model"))).font(.headline).lineLimit(1).truncationMode(.middle)
          Text(engineName(string(row, "engine")) + " · " + harnessName(harness)).font(.caption).foregroundStyle(.secondary)
        }
      }
      if !failure.isEmpty {
        Text(failure).font(.callout).foregroundStyle(.orange).lineLimit(3).textSelection(.enabled)
      } else if let reason = startBlocker {
        Text(reason).font(.callout).foregroundStyle(.secondary).lineLimit(2)
        if project.isEmpty {
          Button("Open project…", action: openProject ?? app.chooseProject)
            .disabled(app.openingProject || !app.connected)
        }
      }
      Spacer(minLength: 8)
      if failure.isEmpty && startBlocker == nil { quorumCheck }
      if !form.appleSelected && needsInstall {
        Button("Install harness…") { Task { await installSelected() } }
          .buttonStyle(BrandButtonStyle()).disabled(busy || project.isEmpty)
          .accessibilityIdentifier("local.install")
      } else {
        Button(actionTitle) { startSelected() }
          .buttonStyle(BrandButtonStyle()).disabled(startBlocker != nil || busy)
          .accessibilityIdentifier("local.startCoding")
      }
    }
  }

  // MARK: Actions

  private func continueWith(_ saved: [String: String]) {
    if saved["engine"] == "apple" {
      form.appleSelected = true
      if let remembered = saved["harness"], !remembered.isEmpty { form.appleHarness = remembered }
      startSelected()
      return
    }
    let engine = saved["engine"] ?? ""
    let model = saved["model"] ?? ""
    let remembered = models.first(where: { string($0, "engine") == engine && string($0, "model") == model })
      ?? (engine == "ds4" ? models.first(where: { string($0, "engine") == "ds4" }) : nil)
    guard let row = remembered else { return }
    form.appleSelected = false
    selected = string(row, "id")
    if let remembered = saved["harness"], !remembered.isEmpty { form.automaticHarness = false; harness = remembered }
    startSelected()
  }

  private func startSelected() {
    guard startBlocker == nil, !busy else { return }
    if form.appleSelected {
      startApple()
      return
    }
    guard let row = selectedRow else { return }
    if fitRating(row) == "Too large" {
      confirmLarge = true
      return
    }
    beginCoding()
  }

  /// Uses the same startCoding path, warm-up card and progress text as before.
  private func beginCoding() {
    Task { _ = await startCoding() }
  }

  /// Apple's system model needs no server or warm-up, so it connects at once.
  private func startApple() {
    let workspace = app
    let returning = !workspace.connectionReturnSection.isEmpty
    if !returning {
      workspace.selectJob("", restoreConnection: false)
    }
    workspace.checkingConnection = false
    let chosen = appleHarness
    workspace.chooseAppleModel(development: true, codingHarness: chosen)
    workspace.showWelcome = false
    workspace.notice = returning
      ? "Connected Apple's on-device model. Factory Studio can draft with it."
      : "Connected Apple's on-device model. Type your request, then press Send."
    LocalAISetupMemory.save(engine: "apple", model: "system-on-device", name: "Apple on-device model", harness: chosen)
    LocalAISetupMemory.saveAppleHarness(chosen, project: project)
    if dismissOnUse { dismiss() }
  }

  private func startEngine(_ id: String) async {
    busy = true
    failure = ""
    progress = "Starting " + engineName(id) + "…"
    do {
      try await startServer(id, model: "")
    } catch is CancellationError {
      busy = false
      progress = ""
      return
    } catch {
      failure = error.localizedDescription
    }
    busy = false
    progress = ""
    await load()
    await loadStart()
  }

  private func openDownload(choice: String) {
    if !choice.isEmpty && string(downloadDraft.step, "step") != "working" {
      downloadDraft.selection = choice
    }
    showDownload = true
  }

  // MARK: Loading

  private func loadApple() async {
    guard app.connected else { return }
    do {
      let result = try await app.engine.call("local.apple.status") as? [String: Any] ?? [:]
      if !Task.isCancelled { form.apple = result }
    } catch {
      if !Task.isCancelled {
        form.apple = ["available": false, "state": "unavailable", "guidance": error.localizedDescription]
      }
    }
  }

  func loadStart() async {
    await loadApple()
    do {
      let result = try await app.engine.call("local.models.quickstart.catalog", ["project": project]) as? [String: Any] ?? [:]
      guard !Task.isCancelled else { return }
      form.catalog = result
    } catch {
      if !Task.isCancelled && failure.isEmpty { failure = error.localizedDescription }
    }
    preselect()
  }

  /// Respect explicit choices. Otherwise use the model-specific native recommendation.
  /// Model: the remembered one, then the first that Fits, then Apple when nothing else is installed.
  private func preselect() {
    let saved = LocalAISetupMemory.load()
    if form.appleHarness.isEmpty {
      // The harness chosen first in Connect, then the one last used with Apple in this project.
      form.appleHarness = app.appleHarnessChoice(preferredHarness) != "silicon"
        ? preferredHarness : LocalAISetupMemory.appleHarness(project: project)
    }
    if !form.preselected && !preferredHarness.isEmpty && harnesses.contains(where: { string($0, "id") == preferredHarness }) {
      harness = preferredHarness
      form.automaticHarness = false
    } else if harness.isEmpty || !harnesses.contains(where: { string($0, "id") == harness }) {
      form.automaticHarness = true
    }
    defer { if form.automaticHarness { harness = suggestedHarness } }
    // A refresh can remove the previous selection. Pick again only if needed.
    if form.appleSelected && !appleReady { form.appleSelected = false }
    guard !models.isEmpty || appleReady else { return }
    form.preselected = true
    guard selectedRow == nil, !form.appleSelected else { return }
    let engine = saved["engine"] ?? ""
    let model = saved["model"] ?? ""
    let remembered = models.first(where: { string($0, "engine") == engine && string($0, "model") == model })
      ?? (engine == "ds4" ? models.first(where: { string($0, "engine") == "ds4" }) : nil)
    if let row = remembered {
      selected = string(row, "id")
    } else if engine == "apple" && appleReady {
      form.appleSelected = true
    } else if let row = sortedModels.first(where: { row in
      let id = string(row, "engine")
      return ["ollama", "lmstudio", "mlx", "llama.cpp"].contains(id)
        && (row["advertised"] as? Bool == true || engineReady(id))
        && fitRating(row) != "Too large"
        && string(row["guidance"] as? [String: Any] ?? [:], "warning").isEmpty
    }) {
      selected = string(row, "id")
    } else if models.isEmpty && appleReady {
      form.appleSelected = true
    }
  }
}

struct RouteReadiness: View {
  @EnvironmentObject var app: Workspace
  var body: some View {
    HStack(spacing: 10) {
      Image(
        systemName: app.routeStatus["ready"] as? Bool == true ? "checkmark.circle" : "info.circle"
      ).foregroundStyle(app.routeStatus["ready"] as? Bool == true ? Color.green : .secondary)
      Text(string(app.routeStatus, "message", "Choose a model to get started.")).font(.caption)
        .foregroundStyle(.secondary)
      Spacer()
      Button("Choose connection…") {
        app.connectionSwitchesHarness = false
        app.showConnection = true
      }.font(.caption)
    }.task(id: app.provider + "\n" + app.model + "\n" + app.harness) {
      try? await Task.sleep(for: .milliseconds(350))
      guard !Task.isCancelled else { return }
      await app.checkRoute()
    }
  }
}
