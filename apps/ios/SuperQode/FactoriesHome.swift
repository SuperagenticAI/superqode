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
  private var pages: [FactoryPage] { store.factories }
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        ConnectionStatus()
        if !store.factoryIssue.isEmpty { Text(store.factoryIssue).foregroundStyle(CompanionTheme.warning) }
        if pages.isEmpty && store.fetchingFactories { ProgressView("Checking your Mac…") }
        else if !pages.contains(where: { !$0.launch.isEmpty || !$0.runs.isEmpty }) {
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
      .refreshable { await store.refresh(); await store.refreshFactories() }
      .sheet(item: $selected) { page in NavigationStack { TrialComposer(page: page) } }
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
