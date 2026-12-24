import BackgroundTasks
import SwiftUI

private let superqodeRefreshTaskID = "dev.superqode.companion.refresh"

private func scheduleBackgroundRefresh() {
  let request = BGAppRefreshTaskRequest(identifier: superqodeRefreshTaskID)
  request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
  try? BGTaskScheduler.shared.submit(request)
}

@main struct SuperQodeCompanionApp: App {
  @StateObject private var store: CompanionStore
  @AppStorage("companionAppearance") private var appearance = CompanionAppearance.system.rawValue
  @AppStorage(CompanionPalette.preferenceKey) private var palette = CompanionPalette.defaultID
  init() {
    #if DEBUG
    if ProcessInfo.processInfo.arguments.contains("--design-preview") {
      _store = StateObject(wrappedValue: CompanionPreview.makeStore())
    } else { _store = StateObject(wrappedValue: CompanionStore.live) }
    #else
    _store = StateObject(wrappedValue: CompanionStore.live)
    #endif
  }
  var body: some Scene {
    WindowGroup {
      CompanionRootView().environmentObject(store)
        .preferredColorScheme((CompanionAppearance(rawValue: appearance) ?? .system).scheme)
        .task { WatchBridge.shared.start(store); await store.restore(); WatchBridge.shared.publish() }
        .onChange(of: store.lastConnected) { _, _ in WatchBridge.shared.publish() }
        .onChange(of: store.phase) { _, _ in WatchBridge.shared.publish() }
        .onOpenURL { store.acceptInvitation($0) }
    }
    .backgroundTask(.appRefresh(superqodeRefreshTaskID)) {
      await MainActor.run {
        scheduleBackgroundRefresh()
      }
      await MainActor.run {
        WatchBridge.shared.start(store)
      }
      if await !store.paired {
        await store.restore()
      }
      guard await store.paired, await !store.isPreview else { return }
      await store.refresh()
      await store.refreshActivity()
      await store.refreshFactories()
      await MainActor.run {
        WatchBridge.shared.publish(force: true)
      }
    }
  }
}

struct CompanionRootView: View {
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.scenePhase) private var scenePhase
  private var pendingApprovals: Int {
    store.jobs.filter { $0.text("status") == "needs_approval" }.count
      + store.factories.flatMap { $0.runs }.filter { $0.needsFactoryReview }.count
  }
  var body: some View {
    Group {
      if store.phase == .authorizationExpired {
        NavigationStack {
          VStack(spacing: 22) {
            Spacer()
            SuperQodeMark(size: 68)
            Text("This \(CompanionDevice.name) was disconnected")
              .font(.title2.bold())
              .multilineTextAlignment(.center)
            Text("Access was revoked or expired on your Mac. Scan a new QR code in Settings → Remote to reconnect.")
              .font(.callout)
              .foregroundStyle(.secondary)
              .multilineTextAlignment(.center)
              .padding(.horizontal, 12)
            Button {
              Task { await store.disconnect() }
            } label: {
              Label("Pair again with QR code", systemImage: "qrcode.viewfinder")
                .font(.headline)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .padding(.top, 8)
            Spacer()
          }
          .padding(28)
          .frame(maxWidth: 460)
          .frame(maxWidth: .infinity, maxHeight: .infinity)
          .background(CompanionTheme.background)
        }
      } else if store.paired {
        TabView(selection: $store.selectedTab) {
          NavigationStack { SessionsScreen() }.tabItem { Label("Sessions", systemImage: "bubble.left.and.bubble.right") }.tag(0)
          NavigationStack { FactoriesHome() }.tabItem { Label("Factories", systemImage: "building.2") }.tag(2)
          NavigationStack { ActivityScreen() }
            .tabItem { Label("Activity", systemImage: "waveform.path") }
            .badge(pendingApprovals)
            .tag(1)

        }
      } else if store.restoring {
        VStack(spacing: 20) { SuperQodeMark(size: 64); ProgressView("Opening sessions…") }
          .frame(maxWidth: .infinity, maxHeight: .infinity).background(CompanionTheme.background)
      } else { NavigationStack { PairMacScreen() } }
    }.tint(CompanionTheme.accent)
      .onChange(of: scenePhase) { _, phase in
        if phase == .background && store.paired && !store.isPreview {
          scheduleBackgroundRefresh()
        }
      }
      .task(id: "\(scenePhase)-\(store.paired)-\(store.selectedTab)") {
        guard scenePhase == .active, store.paired else { return }
        await store.refresh()
        if store.selectedTab != 0 || store.watchFactories { await store.refreshFactories() }
        while !Task.isCancelled {
          do { try await Task.sleep(for: .seconds(5)) } catch { break }
          await store.refreshActivity()
          if store.selectedTab != 0 || store.watchFactories { await store.refreshFactories() }
        }
      }
  }
}

struct ConnectionStatus: View {
  @EnvironmentObject private var store: CompanionStore
  private var title: String {
    if store.isPreview { return "Explore mode · sample data" }
    switch store.phase {
    case .connected: return "Private connection to \(store.macName)"
    case .connecting: return "Connecting to your Mac…"
    case .authorizationExpired: return "Pair this \(CompanionDevice.name) again"
    default: return "Your Mac is currently unavailable"
    }
  }
  var body: some View {
    if store.reachable && store.message.isEmpty && !store.isPreview { EmptyView() }
    else { statusBanner }
  }

  private var statusBanner: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 8) {
        if store.phase == .connecting { ProgressView().controlSize(.small) }
        else { Image(systemName: store.isPreview ? "eye" : store.reachable ? "checkmark.shield.fill" : "wifi.exclamationmark") }
        Text(title).font(.caption.weight(.semibold))
      }.foregroundStyle(store.reachable ? CompanionTheme.accent : Color.orange)
      if !store.message.isEmpty { Text(store.message).font(.caption).foregroundStyle(.secondary) }
      if store.phase == .authorizationExpired {
        Button("Pair again") { Task { await store.disconnect() } }.font(.caption.weight(.semibold))
      }
    }.accessibilityElement(children: .contain)
  }
}

struct ProjectsScreen: View {
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.horizontalSizeClass) private var sizeClass
  @State private var showingDrafts = false
  @State private var draftCount = 0
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 24) {
        NavigationLink { HarnessLabScreen() } label: {
          Label("Harness Lab", systemImage: "flask").font(.headline)
        }
        DeveloperShortcuts()
        HStack {
          Text("Projects").font(.title3.bold())
          Spacer()
          Button { showingDrafts = true } label: { Label(draftCount > 0 ? "Drafts · \(draftCount)" : "Drafts", systemImage: "square.and.pencil") }.font(.subheadline)
        }
        if sizeClass == .regular && store.projects.count > 1 {
          LazyVGrid(columns: [GridItem(.flexible(), spacing: 16), GridItem(.flexible(), spacing: 16)], spacing: 16) {
            ForEach(store.projects) { project in
              NavigationLink { ProjectScreen(project: project) } label: { projectCard(project) }
                .buttonStyle(.plain)
                .accessibilityIdentifier("workspace." + project.id)
            }
          }
        } else {
          VStack(spacing: 16) {
            ForEach(store.projects) { project in
              NavigationLink { ProjectScreen(project: project) } label: { projectCard(project) }
                .buttonStyle(.plain)
                .accessibilityIdentifier("workspace." + project.id)
            }
          }
        }
        if store.projects.isEmpty {
          ContentUnavailableView("A workspace of your own", systemImage: "folder.badge.plus",
            description: Text("Open a project on your Mac. New projects show up here automatically and start on Workbench."))
        }
        DisclosureGroup("More on your Mac") {
          VStack(alignment: .leading, spacing: 10) {
            Text("Open SuperClaw on your Mac to review agent security reports.")
            Text("Build custom harnesses in Harness Studio or connect local models in Local AI.")
          }.font(.subheadline).foregroundStyle(.secondary)
        }
        Text("Projects and API keys stay on your Mac. Cloud models still receive prompts from the providers you configure. Your phone receives the conversations and results you request.")
          .font(.caption).foregroundStyle(.secondary)
      }.padding(20).frame(maxWidth: 1000).frame(maxWidth: .infinity)
    }.background(CompanionTheme.background).navigationTitle("Explore").companionNavigationBrand()
      .toolbar { ToolbarItem(placement: .topBarTrailing) { NavigationLink { AllFeaturesScreen() } label: { Image(systemName: "square.grid.2x2") }.accessibilityLabel(CompanionDevice.whatYouCanDoTitle).accessibilityIdentifier("features.toolbar") } }
      .sheet(isPresented: $showingDrafts, onDismiss: { Task { await refreshDraftCount() } }) { NavigationStack { DraftsScreen() } }
      .task { await refreshDraftCount() }
      .refreshable { await store.refresh(); await refreshDraftCount() }
  }
  private func projectCard(_ project: RemoteRecord) -> some View {
    CompanionCard {
      HStack {
        Image(systemName: "folder.fill").font(.title2).foregroundStyle(CompanionTheme.accent)
        Spacer(); Image(systemName: "arrow.up.right").foregroundStyle(.secondary)
      }
      Text(project.text("name")).font(.title3.bold()).foregroundStyle(.primary).lineLimit(2)
      let profiles = store.profiles.filter { $0.text("project") == project.id }
      if let profile = profiles.first {
        Text(companionConnectionTitle(profile)).font(.subheadline).foregroundStyle(.secondary).lineLimit(1)
      }
    }
  }
  private func refreshDraftCount() async {
    guard !store.isPreview else { draftCount = 0; return }
    draftCount = (try? await store.drafts.list().filter { $0.origin == store.address }.count) ?? 0
  }
}

struct ActivityScreen: View {
  @EnvironmentObject private var store: CompanionStore
  @State private var query = ""
  @State private var initialRun: OpenedRun?
  private var jobs: [RemoteRecord] {
    store.jobs.filter {
      (store.activityFilter == "All" || (store.activityFilter == "Running" ? $0.active : $0.text("status") == "needs_approval"))
        && (query.isEmpty || $0.text("conversation_title", $0.text("title")).localizedCaseInsensitiveContains(query))
    }
  }
  var body: some View {
    List {
      Section { ConnectionStatus() }.listRowBackground(Color.clear)
      Picker("Filter", selection: $store.activityFilter) {
        Text("All").tag("All"); Text("Running").tag("Running"); Text("Approvals").tag("Approvals")
      }.pickerStyle(.segmented).listRowBackground(Color.clear)
      if query.isEmpty && store.activityFilter != "Running" {
        ForEach(store.factories) { page in
          ForEach(page.runs.filter { $0.needsFactoryReview }) { run in
            NavigationLink { FactoryRunDetailScreen(project: page.id, runID: run.id) } label: {
              Label(run.text("goal"), systemImage: "hand.raised").lineLimit(2)
            }
          }
        }
      }
      ForEach(jobs) { job in
        NavigationLink { JobScreen(identity: job.id) } label: { JobRow(job: job) }.listRowBackground(CompanionTheme.panel)
      }
      if jobs.isEmpty && (!query.isEmpty || store.activityFilter == "Running" || !store.factories.contains(where: { $0.runs.contains(where: { $0.needsFactoryReview }) })) { ContentUnavailableView("All caught up", systemImage: "checkmark.circle", description: Text("Matching activity from your shared workspaces will appear here.")) }
      Section { Text("Recent runs across shared workspaces. Open a workspace to search its complete conversation history.").font(.caption).foregroundStyle(.secondary) }.listRowBackground(Color.clear)
    }.scrollContentBackground(.hidden).background(CompanionTheme.background)
      .navigationTitle("Activity").searchable(text: $query, prompt: "Search recent activity")
      .navigationDestination(item: $initialRun) { JobScreen(identity: $0.id) }
      .task { if store.isPreview { initialRun = CompanionPreview.initialRun } }
      .refreshable { await store.refreshActivity() }
      .companionNavigationBrand()
  }
}

struct JobRow: View {
  let job: RemoteRecord
  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack(alignment: .top, spacing: 10) {
        Image(systemName: job.text("kind") == "task" ? "bubble.left.and.bubble.right" : "chart.bar.xaxis")
          .foregroundStyle(CompanionTheme.harnessColor(job.text("harness"))).padding(.top, 2)
        Text(job.text("conversation_title", job.text("title", "Conversation"))).font(.headline).lineLimit(2)
        Spacer(minLength: 0)
        if job.flag("pinned") { Image(systemName: "pin.fill").font(.caption).foregroundStyle(CompanionTheme.accent) }
      }
      HStack {
        Text(job.text("status").replacingOccurrences(of: "_", with: " ").capitalized)
          .foregroundStyle(job.text("status") == "needs_approval" ? CompanionTheme.warning : job.text("status") == "failed" ? Color.red : Color.secondary)
        if let waiting = CompanionRunStats.waitingSince(job.raw) {
          LiveElapsedText(prefix: "· ", since: waiting, compact: true)
            .foregroundStyle(CompanionTheme.warning)
        } else if job.active, let started = CompanionRunStats.startDate(job.raw) {
          LiveElapsedText(prefix: "· ", since: started, compact: true)
            .foregroundStyle(.secondary)
        }
        Spacer()
        let fork = job.raw.object("fork")
        if !fork.isEmpty {
          Label(fork.text("branch"), systemImage: "arrow.triangle.branch")
            .font(.caption2.monospaced()).lineLimit(1)
            .foregroundStyle(CompanionTheme.accent)
        }
        if !job.text("harness").isEmpty { HarnessBadge(name: job.text("harness")) }
      }.font(.caption)
    }.padding(.vertical, 8)
  }
}

struct CompanionSettingsScreen: View {
  @EnvironmentObject private var store: CompanionStore
  @AppStorage("companionAppearance") private var appearance = CompanionAppearance.system.rawValue
  @AppStorage(CompanionPalette.preferenceKey) private var palette = CompanionPalette.defaultID
  @State private var disconnect = false
  @State private var clearDrafts = false
  @State private var issue = ""
  private var appVersion: String {
    let info = Bundle.main.infoDictionary ?? [:]
    let version = info["CFBundleShortVersionString"] as? String ?? ""
    let build = info["CFBundleVersion"] as? String ?? ""
    return build.isEmpty ? version : version + " (" + build + ")"
  }
  var body: some View {
    List {
      Section {
        HStack { SuperQodeMark(size: 46); VStack(alignment: .leading, spacing: 4) { Text("SuperQode").font(.title3.bold()); Text("Your private coding companion").font(.caption).foregroundStyle(.secondary) } }.padding(.vertical, 6)
      }.listRowBackground(CompanionTheme.panel)
      Section("Explore") {
        NavigationLink("Projects and developer tools") { ProjectsScreen() }
        NavigationLink("Harnesses") { HarnessLabScreen(initialSection: "Connections") }
        NavigationLink("All mobile features") { AllFeaturesScreen() }
      }
      if !store.isPreview && UIDevice.current.userInterfaceIdiom == .phone {
        Section("Apple Watch") {
          Toggle("Show recent sessions", isOn: $store.watchEnabled)
          Text("Share project names, session titles and status with your paired Watch. Save dictated replies to Drafts on iPhone.").font(.caption).foregroundStyle(.secondary)
          if store.watchEnabled {
            Toggle("Show factories on Watch", isOn: $store.watchFactories)
            Text("Share trial goals and progress. To start trials, also allow Watch launches in Remote on your Mac.").font(.caption).foregroundStyle(.secondary)
          }
          if store.watchEnabled && store.features.flag("watch_reply") && store.permissions.contains("tasks") {
            Toggle("Allow Watch replies to run on Mac", isOn: $store.watchSending)
            Text("When your iPhone is unlocked, confirmed replies can run code on your Mac using the same connection as the completed coding session.").font(.caption).foregroundStyle(.secondary)
            if store.permissions.contains("approve") {
              Text("This also lets your Watch approve or deny the exact pending action after confirmation. The Mac revalidates every decision.").font(.caption).foregroundStyle(.secondary)
            }
          }
        }
      }
      Section("Connection") {
        ConnectionStatus()
        LabeledContent("Mac", value: store.macName)
        Text(store.address).font(.caption.monospaced()).textSelection(.enabled).foregroundStyle(.secondary)
        if let expires = store.deviceExpires { LabeledContent("Authorization expires", value: expires.formatted(date: .abbreviated, time: .omitted)) }
        Button("Check connection") { Task { await store.refresh() } }.accessibilityIdentifier("settings.check")
        if store.isPreview { Button("Connect my own Mac") { store.exitExploreMode() } }
        else { Button("Disconnect this \(CompanionDevice.name)", role: .destructive) { disconnect = true }.accessibilityIdentifier("settings.disconnect") }
      }.listRowBackground(CompanionTheme.panel)
      Section("Appearance") {
        Picker("Theme", selection: $appearance) { ForEach(CompanionAppearance.allCases, id: \.rawValue) { Text($0.title).tag($0.rawValue) } }
        Picker("Workspace palette", selection: $palette) {
          ForEach(CompanionPalette.curated) { item in
            Text(item.name).tag(item.id)
          }
        }
        .onChange(of: palette) { _, next in
          if let picked = CompanionPalette.curated.first(where: { $0.id == next }) {
            if picked.appearance == "light" { appearance = CompanionAppearance.light.rawValue }
            else if picked.appearance == "dark" { appearance = CompanionAppearance.dark.rawValue }
          }
        }
        Text("Follow your device appearance, or choose a light or dark workspace.").font(.caption).foregroundStyle(.secondary)
      }.listRowBackground(CompanionTheme.panel)
      Section("Your data") {
        Label("Provider credentials stay on your Mac", systemImage: "desktopcomputer")
        Label("Device authorization stays in Keychain", systemImage: "key.fill")
        Text("Unsent drafts use protected storage on this \(CompanionDevice.name) and are excluded from backups. Completed job history stays on the Mac; requested output is displayed here.").font(.footnote).foregroundStyle(.secondary)
        Button("Delete saved drafts on this \(CompanionDevice.name)", role: .destructive) { clearDrafts = true }.disabled(store.isPreview)
        if !issue.isEmpty { Text(issue).foregroundStyle(CompanionTheme.warning) }
      }.listRowBackground(CompanionTheme.panel)
      Section("Help & about") {
        NavigationLink(CompanionDevice.whatYouCanDoTitle) { AllFeaturesScreen() }
        NavigationLink("Setup guide and privacy") { CompanionSetupGuide() }
        Link("Privacy policy", destination: URL(string: "https://superqode.dev/privacy")!)
          .accessibilityIdentifier("settings.privacy")
        Link("Support", destination: URL(string: "https://superqode.dev/support")!)
          .accessibilityIdentifier("settings.support")
        Link("Tailscale Serve guide", destination: URL(string: "https://tailscale.com/docs/features/tailscale-serve")!)
        Link("Source repository", destination: URL(string: "https://github.com/SuperagenticAI/superqode")!)
        Text("Keep the Mac awake and online. Providers can use their own cloud services. \(CompanionDevice.whatYouCanDoTitle) lists the workflows available here. Everything else stays in SuperQode on your Mac.").font(.footnote).foregroundStyle(.secondary)
        LabeledContent("Version", value: appVersion)
      }.listRowBackground(CompanionTheme.panel)
    }.scrollContentBackground(.hidden).background(CompanionTheme.background).navigationTitle("Settings").companionNavigationBrand()
      .confirmationDialog("Disconnect this \(CompanionDevice.name)?", isPresented: $disconnect, titleVisibility: .visible) {
        Button("Disconnect", role: .destructive) { Task { await store.disconnect() } }
      } message: { Text("Tasks keep running on the Mac. Revoke this device there to invalidate its authorization. Saved drafts remain on this \(CompanionDevice.name).") }
      .confirmationDialog("Delete all saved drafts?", isPresented: $clearDrafts, titleVisibility: .visible) {
        Button("Delete drafts", role: .destructive) { Task { do { try await store.drafts.clear(); issue = "" } catch { issue = error.localizedDescription } } }
      } message: { Text("This removes unsent text and saved request IDs from this \(CompanionDevice.name). It does not cancel any task on the Mac.") }
  }
}
