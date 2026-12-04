import SwiftUI

struct SuperTraceFailureCategoryPicker: View {
  @Binding var selection: String

  var body: some View {
    Picker("Failure category", selection: $selection) {
      Text("Choose a category").tag("")
      Text("Application defect").tag("application_defect")
      Text("Model protocol").tag("model_protocol")
      Text("Authentication").tag("authentication")
      Text("Infrastructure").tag("infrastructure")
      Text("Policy").tag("policy")
      Text("Evaluator").tag("evaluator")
    }
  }
}

struct SuperTraceRegressionCases: View {
  @EnvironmentObject private var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  let active: Bool
  let run: String
  let imported: Bool

  private enum Edit: Identifiable {
    case draft
    case withdraw(String, String)

    var id: String {
      switch self {
      case .draft: "draft"
      case .withdraw(let id, _): id
      }
    }
  }

  @State private var editing: Edit?
  @State private var cases: [[String: Any]] = []
  @State private var category = ""
  @State private var text = ""
  @State private var revision = UUID()
  @State private var busy = false
  @State private var error = ""
  @State private var editError = ""

  private var prefix: String { imported ? "supertrace.imports.case." : "supertrace.sessions.case." }
  private var source: SuperTraceSource { imported ? .imported : .coding }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      Button("Create regression case…") { open(.draft) }
        .buttonStyle(.bordered).accessibilityIdentifier("supertrace.regression.create")
      if !error.isEmpty { FactoryNoticeBanner(text: error, isFailure: true) }
      ForEach(cases, id: \.projectRowID) { row in
        HStack {
          Text(string(row, "expected")).font(.caption).lineLimit(3)
          Spacer()
          if row["withdrawn"] as? Bool == true {
            Text("Withdrawn").font(.caption).foregroundStyle(.secondary)
              .help(string(row, "withdrawal_reason"))
          } else {
            if row["optimizable"] as? Bool == true {
              Button("Set up experiment") {
                library.traceLearningCase = row
                library.navigation.select("Improve")
              }
            }
            Button("Withdraw…") { open(.withdraw(row.projectRowID, string(row, "digest"))) }
          }
        }.padding(7).background(Color.accentColor.opacity(0.08), in: RoundedRectangle(cornerRadius: 6))
      }
    }
    .task(id: [String(active), run, revision.uuidString]) {
      if active, !run.isEmpty { await load() }
    }
    .onChange(of: active) { _, shown in if !shown { editing = nil } }
    .sheet(item: $editing) { edit in
      caseSheet(edit)
    }
  }

  private func open(_ edit: Edit) {
    text = ""
    category = ""
    editError = ""
    editing = edit
  }

  private func caseSheet(_ edit: Edit) -> some View {
    let withdrawing = edit.id != "draft"
    return VStack(alignment: .leading, spacing: 14) {
      Text(withdrawing ? "Withdraw regression case" : "Create regression case").font(.title2.bold())
      if !withdrawing {
        Text("Save this trace’s failure as evidence for a reviewed evaluation. Describe the expected behavior in your own words.")
          .font(.callout).foregroundStyle(.secondary)
        SuperTraceFailureCategoryPicker(selection: $category)
      }
      TextField(withdrawing ? "Reason" : "Expected behavior", text: $text, axis: .vertical).lineLimit(3...6)
      if !editError.isEmpty { FactoryNoticeBanner(text: editError, isFailure: true) }
      HStack {
        Button("Cancel") { editing = nil }.keyboardShortcut(.cancelAction).disabled(busy)
        Spacer()
        Button(withdrawing ? "Withdraw case" : "Save regression case") {
          let ticket = library.navigation.ticket()
          Task { await apply(edit, ticket: ticket) }
        }
          .buttonStyle(.borderedProminent)
          .disabled(busy || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || (!withdrawing && category.isEmpty))
      }
    }.padding(24).frame(width: 440).interactiveDismissDisabled(busy)
  }

  private func load() async {
    let ticket = library.navigation.ticket()
    error = ""
    do {
      let reply = try await library.rpc(app.engine, prefix + "list", ["run": run])
      guard isCurrent(ticket), !Task.isCancelled else { return }
      cases = reply["items"] as? [[String: Any]] ?? []
    } catch {
      if isCurrent(ticket), !Task.isCancelled { self.error = error.localizedDescription }
    }
  }

  private func apply(_ edit: Edit, ticket: FactoryNavigation.Ticket) async {
    guard isCurrent(ticket) else { return }
    busy = true
    editError = ""
    defer { busy = false }
    do {
      switch edit {
      case .draft:
        _ = try await library.rpc(app.engine, prefix + "draft",
          ["run": run, "category": category, "expected": text, "confirmed": true])
      case .withdraw(let id, let digest):
        _ = try await library.rpc(app.engine, prefix + "withdraw",
          ["run": run, "id": id, "digest": digest, "reason": text, "confirmed": true])
        if isCurrent(ticket), string(library.traceLearningCase, "id") == id { library.traceLearningCase = [:] }
      }
      guard isCurrent(ticket) else { return }
      editing = nil
      revision = UUID()
    } catch {
      if isCurrent(ticket) { editError = error.localizedDescription }
    }
  }

  private func isCurrent(_ ticket: FactoryNavigation.Ticket) -> Bool {
    library.navigation.isCurrent(ticket) && library.traceSource == source
  }
}
