import SwiftUI

struct FactoryPage: Identifiable, Equatable {
  let id: String
  let data: [String: JSONValue]
  var launch: [String: JSONValue] { data.object("launch") }
  var runs: [RemoteRecord] { data.records("runs").sorted { $0.raw.number("updated") > $1.raw.number("updated") } }
  var activeRuns: [RemoteRecord] { runs.filter { $0.factoryActive || $0.needsFactoryReview } }
}

extension RemoteRecord {
  var factoryStatus: String { text("status").replacingOccurrences(of: "_", with: " ").capitalized }
  var needsFactoryReview: Bool { flag("needs_review") || text("status") == "needs_review" }
  var factoryActive: Bool { ["running", "queued", "reviewing", "checking", "merging"].contains(text("status")) }
}

struct FactoriesHome: View {
  @EnvironmentObject private var store: CompanionStore
  @State private var selected: FactoryPage?
  @State private var showCreator = false
  private var pages: [FactoryPage] { store.factories }
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        ConnectionStatus()
        if !store.factoryIssue.isEmpty { Text(store.factoryIssue).foregroundStyle(CompanionTheme.warning) }
        if pages.isEmpty && store.fetchingFactories { ProgressView("Checking your Mac…") }
        else if !pages.contains(where: { !$0.launch.isEmpty || !$0.runs.isEmpty || $0.data.object("quorum").flag("exists") }) {
          ContentUnavailableView("Your factories", systemImage: "building.2",
            description: Text("Save a factory in Factory Studio on your Mac. In Settings → Remote, open Factory trials under this device to allow launches."))
        }
        if pages.contains(where: { !$0.activeRuns.isEmpty }) {
          Text("Active trials").font(.title3.bold())
          ForEach(pages) { page in
            ForEach(page.activeRuns) { run in
              NavigationLink { FactoryRunDetailScreen(project: page.id, runID: run.id) } label: {
                runCard(page, run)
              }.buttonStyle(.plain).accessibilityIdentifier("factory.live." + run.id)
            }
          }
        }
        if pages.contains(where: { !$0.launch.isEmpty }) {
          Text("Available").font(.title3.bold())
          ForEach(pages.filter { !$0.launch.isEmpty }) { page in
            Button { selected = page } label: {
              CompanionCard {
                HStack(spacing: 12) {
                  FactoryStudioEmblem(size: 40)
                  VStack(alignment: .leading, spacing: 4) {
                    Text(page.launch.text("name")).font(.headline)
                    Text(store.projectLabel(page.id)).font(.subheadline).foregroundStyle(.secondary)
                  }
                  Spacer()
                  Image(systemName: "chevron.right").foregroundStyle(.secondary)
                }
                Divider()
                HStack {
                  Text("\(Int(page.launch.number("stages"))) stages").font(.caption).foregroundStyle(.secondary)
                  Spacer()
                  Label("New trial", systemImage: "plus").font(.subheadline.bold()).foregroundStyle(CompanionTheme.accent)
                }
              }
            }.buttonStyle(.plain).accessibilityIdentifier("factory.new." + page.id)
          }
        }
        ForEach(pages.filter { $0.data.object("quorum").flag("exists") }) { page in
          CompanionCard {
            Text(store.projectLabel(page.id)).font(.subheadline).foregroundStyle(.secondary)
            FactoryQuorumLink(project: page.id, info: page.data.object("quorum"))
          }
        }
        if !store.projects.isEmpty {
          Text("Run history").font(.title3.bold())
          ForEach(store.projects) { project in
            NavigationLink { FactoryRunsScreen(project: project.id) } label: {
              HStack { Label(store.projectLabel(project.id), systemImage: "clock.arrow.circlepath")
                Spacer(); Image(systemName: "chevron.right") }.padding(.vertical, 8)
            }
          }
        }
      }.padding(20).frame(maxWidth: 760).frame(maxWidth: .infinity)
    }.background(CompanionTheme.background).navigationTitle("Factories")
      .toolbar {
        if store.canMutate && store.permissions.contains("tasks") && store.features.flag("factory_templates") && !store.projects.isEmpty {
          ToolbarItem(placement: .topBarTrailing) {
            Button { showCreator = true } label: {
              Label("Create Factory", systemImage: "plus")
            }
            .accessibilityIdentifier("factory.create")
          }
        }
      }
      .refreshable { await store.refresh(); await store.refreshFactories() }
      .sheet(item: $selected) { page in NavigationStack { TrialComposer(page: page) } }
      .sheet(isPresented: $showCreator) { NavigationStack { GuidedFactoryCreatorSheet() } }
  }

  private func runCard(_ page: FactoryPage, _ run: RemoteRecord) -> some View {
    CompanionCard {
      HStack {
        Text(store.projectLabel(page.id)).font(.subheadline).foregroundStyle(.secondary)
        Spacer()
        Label(run.needsFactoryReview ? "Needs review" : run.factoryStatus, systemImage: run.needsFactoryReview ? "hand.raised.fill" : "waveform")
          .font(.caption.bold()).foregroundStyle(run.needsFactoryReview ? CompanionTheme.warning : CompanionTheme.accent)
      }
      Text(run.text("goal")).font(.headline).lineLimit(3)
      let count = Int(run.raw.number("stage_count"))
      let done = Int(run.raw.number("completed_count"))
      if count > 0 {
        ProgressView(value: Double(done), total: Double(count)).tint(CompanionTheme.accent)
        Text("\(done) of \(count) stages complete").font(.caption).foregroundStyle(.secondary)
      }
    }
  }
}

private struct TrialComposer: View {
  let page: FactoryPage
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  @State private var goal = ""
  @State private var busy = false
  @State private var key = UUID().uuidString
  @State private var attempted = false
  @State private var issue = ""
  @State private var run = ""
  var body: some View {
    Form {
      Section {
        Label(page.launch.text("name"), systemImage: "building.2").font(.headline)
        Text(store.projectLabel(page.id) + " · " + store.macName)
        Text("Revision " + String(page.launch.text("revision").prefix(10))).font(.caption.monospaced())
      }
      Section("What should it build?") {
        TextField("Describe the goal", text: $goal, axis: .vertical).lineLimit(4...12).disabled(attempted)
      }
      Section {
        if !issue.isEmpty { Text(issue).foregroundStyle(CompanionTheme.warning) }
        if !run.isEmpty {
          NavigationLink("View trial") { FactoryRunDetailScreen(project: page.id, runID: run) }
        } else {
          Button(busy ? "Starting…" : attempted ? "Check or retry same request" : "Start trial on Mac") {
            busy = true; attempted = true
            Task { await submit() }
          }.disabled(busy || !store.canMutate || goal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || goal.count > 2000)
            .accessibilityIdentifier("trial.start")
        }
      } footer: {
        Text(store.isPreview ? "Sample data is read-only." : "Runs the saved stages on your Mac. Model charges may apply. Approval gates still apply.")
      }
    }.navigationTitle("New trial").navigationBarTitleDisplayMode(.inline)
      .toolbar { Button("Done") { dismiss() }.disabled(busy) }.interactiveDismissDisabled(busy)
  }
  private func submit() async {
    defer { busy = false }
    do {
      let response = try await store.launchTrial(project: page.id, revision: page.launch.text("revision"), goal: goal, watch: false, key: key)
      run = response.text("run")
      guard !run.isEmpty else { throw CompanionError("The Mac did not confirm the trial.") }
      issue = response.flag("started") ? "Trial started on Mac." : "Trial prepared. Check Factory Studio on Mac before starting the worker."
      await store.refreshFactories()
    } catch { issue = error.localizedDescription + " Check run history before starting another trial." }
  }
}

extension CompanionStore {
  func launchTrial(project: String, revision: String, goal: String, watch: Bool, key: String) async throws -> [String: JSONValue] {
    guard let api, canMutate, permissions.contains("tasks"), !revision.isEmpty, UUID(uuidString: key) != nil,
      let page = factories.first(where: { $0.id == project }), page.launch.text("revision") == revision,
      !watch || (watchEnabled && watchFactories && page.launch.text("mode") == "watch") else {
      throw CompanionError("Refresh factory access on your Mac.")
    }
    return try await api.rpc("factory.launch", [
      "project": .string(project), "goal": .string(goal), "revision": .string(revision),
      "source": .string(watch ? "watch" : "phone"), "confirmed": .bool(true)
    ], key: "trial-" + key).object
  }
}

private struct GuidedFactoryCreatorSheet: View {
  @EnvironmentObject private var store: CompanionStore
  @Environment(\.dismiss) private var dismiss
  @State private var projectID = ""
  @State private var template = "feature-tests"
  @State private var name = "Feature + Tests"
  @State private var includeVerify = true
  @State private var includeGate = true
  @State private var replaceExisting = false
  @State private var busy = false
  @State private var issue = ""
  @State private var createdPath = ""

  private let templates: [(id: String, title: String, detail: String)] = [
    ("feature-tests", "Feature + Tests", "Implement a feature and verify with automated checks."),
    ("bugfix-regression", "Bug Fix + Regression", "Diagnose root cause, patch, and verify regression test."),
    ("security-audit", "Security Audit + Patch", "Audit security findings, patch, and verify."),
    ("refactor-verify", "Refactor + Verify", "Clean up code structure while keeping checks green."),
  ]

  var body: some View {
    Form {
      Section("Project on Mac") {
        Picker("Project", selection: $projectID) {
          ForEach(store.projects) { p in
            Text(store.projectLabel(p.id)).tag(p.id)
          }
        }
      }
      Section("Starter template") {
        ForEach(templates, id: \.id) { item in
          Button {
            template = item.id
            name = item.title
          } label: {
            HStack(spacing: 10) {
              Image(systemName: template == item.id ? "checkmark.circle.fill" : "circle")
                .foregroundStyle(template == item.id ? CompanionTheme.accent : .secondary)
              VStack(alignment: .leading, spacing: 2) {
                Text(item.title).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                Text(item.detail).font(.caption).foregroundStyle(.secondary)
              }
            }
          }
          .buttonStyle(.plain)
        }
      }
      Section("Stages") {
        TextField("Factory name", text: $name)
        Toggle("Verification stage (tests & checks)", isOn: $includeVerify)
        Toggle("Human approval gate", isOn: $includeGate)
        if projectHasExistingFactory || issue.localizedCaseInsensitiveContains("already has a saved factory") {
          Toggle("Replace existing factory", isOn: $replaceExisting)
          Text("This project already has a saved factory. Turning this on saves a backup (factory.yaml.bak) before creating the new template.")
            .font(.caption).foregroundStyle(.secondary)
        }
      }
      if !issue.isEmpty {
        Section { Text(issue).foregroundStyle(CompanionTheme.warning).font(.footnote) }
      }
      if !createdPath.isEmpty {
        Section {
          Label("Saved \(createdPath) on your Mac. Enable launches in Mac Settings → Remote to run trials.", systemImage: "checkmark.circle.fill")
            .foregroundStyle(.green).font(.footnote)
        }
      }
      Section {
        Button(busy ? "Creating…" : (replaceExisting ? "Replace factory on Mac" : "Create starter factory on Mac")) {
          Task { await create() }
        }
        .buttonStyle(CompanionPrimaryButton())
        .disabled(busy || projectID.isEmpty || name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !createdPath.isEmpty)
      }
    }
    .navigationTitle("Create Factory")
    .navigationBarTitleDisplayMode(.inline)
    .toolbar { Button("Done") { dismiss() }.disabled(busy) }
    .onAppear {
      if projectID.isEmpty, let first = store.projects.first { projectID = first.id }
    }
    .onChange(of: projectID) { _, _ in
      replaceExisting = false
      issue = ""
      createdPath = ""
    }
  }

  private var projectHasExistingFactory: Bool {
    guard let page = store.factories.first(where: { $0.id == projectID }) else { return false }
    return !page.launch.isEmpty || !page.runs.isEmpty
  }

  private func create() async {
    guard let api = store.api else { return }
    busy = true; issue = ""
    defer { busy = false }
    do {
      let res = try await api.rpc(
        "factory.template.create",
        [
          "project": .string(projectID),
          "template": .string(template),
          "name": .string(name.trimmingCharacters(in: .whitespacesAndNewlines)),
          "include_verify": .bool(includeVerify),
          "include_gate": .bool(includeGate),
          "replace": .bool(replaceExisting),
        ],
        key: "factory-tpl:" + projectID + ":" + UUID().uuidString
      ).object
      createdPath = res.text("path", ".superqode/factory.yaml")
      CompanionHaptics.notify(.success)
      await store.refreshFactories()
    } catch {
      issue = error.localizedDescription
    }
  }
}
