import SwiftUI
import Observation

/// One publication per navigation intent. View callbacks must not publish
/// dependent pane changes while SwiftUI is flushing its current view graph.
struct WorkbenchNavigationState: Equatable {
  var section = "Workspace"
  var drawer = ""
  var expanded = false
  var inspector = false
  var filesMounted = false
  var studioMounted = false
  var factoryMounted = false
  var modelsMounted = false
  var toolsMounted = false

  mutating func select(_ destination: String) {
    section = destination
    switch destination {
    case "Review": inspector = true; drawer = ""; expanded = false
    case "Files", "Terminal", "Checkpoints":
      drawer = destination; expanded = destination == "Files"
      if destination == "Files" { filesMounted = true }
    case "Workspace": closeExpandedDrawer()
    case "Harness Studio": studioMounted = true
    case "Factory Studio": factoryMounted = true
    case "Models": modelsMounted = true
    case "Tools": toolsMounted = true
    default: break
    }
  }

  mutating func closeExpandedDrawer() {
    if expanded { drawer = ""; expanded = false }
  }
}

/// Navigation changes invalidate only views that read navigation. Publishing
/// them on Workspace also rebuilt every thread row, menu and retained feature.
@Observable @MainActor final class WorkbenchNavigationStore {
  var state = WorkbenchNavigationState()
  var history: [WorkspaceDestination] = [] {
    didSet { if hasBackHistory != !history.isEmpty { hasBackHistory = !history.isEmpty } }
  }
  var forwardHistory: [WorkspaceDestination] = [] {
    didSet { if hasForwardHistory != !forwardHistory.isEmpty { hasForwardHistory = !forwardHistory.isEmpty } }
  }
  private(set) var hasBackHistory = false
  private(set) var hasForwardHistory = false
}

struct WorkspaceNavigationGroup: Identifiable {
  let id: String
  let title: String
  let symbol: String
  let sections: [String]

  static let all: [Self] = [
    .init(id: "inspect", title: "Security", symbol: "shield", sections: ["SuperClaw"]),
    .init(id: "features", title: "Explore", symbol: "square.grid.2x2", sections: ["Features"]),
    .init(id: "build", title: "Build", symbol: "chevron.left.forwardslash.chevron.right",
      sections: ["Workspace", "Review", "Files", "Terminal", "Checkpoints"]),
    .init(id: "superagents", title: "Superagents", symbol: "sparkles",
      sections: ["Superagents"]),
    .init(id: "quorum", title: "Quorum", symbol: "checkmark.shield", sections: ["Quorum"]),
    .init(id: "harness", title: "Harnesses", symbol: "square.stack.3d.up",
      sections: ["Harness Hub", "Harness Studio", "Factory Studio", "Super Agent"]),
    .init(id: "quality", title: "Quality", symbol: "checkmark.seal",
      sections: ["Evaluations", "Optimization"]),
    .init(id: "supertrace", title: "SuperTrace", symbol: "eye", sections: ["SuperTrace"]),
    .init(id: "local", title: "Local AI", symbol: "cpu", sections: ["Models"]),
    .init(id: "a2a", title: "A2A", symbol: "point.3.connected.trianglepath.dotted", sections: ["A2A"]),
    .init(id: "mcp", title: "MCP", symbol: "puzzlepiece.extension", sections: ["MCP"]),
    .init(id: "acp", title: "ACP", symbol: "terminal.fill", sections: ["ACP"]),
    .init(id: "threads", title: "Threads", symbol: "bubble.left.and.bubble.right",
      sections: ["Threads", "Agent activity"]),
    .init(id: "advanced", title: "Advanced", symbol: "slider.horizontal.3",
      sections: ["Local harnesses"]),
    .init(id: "recursive", title: "Recursive agents", symbol: "arrow.triangle.branch",
      sections: ["Recursive agents"]),
    .init(id: "tools", title: "Tools", symbol: "wrench.and.screwdriver", sections: ["Tools"]),
  ]

  static func usesCodingWorkspace(_ section: String) -> Bool {
    isWorkbench(section) || !all.contains { $0.sections.contains(section) }
  }
  static func isWorkbench(_ section: String) -> Bool {
    ["Workspace", "Review", "Files", "Terminal", "Checkpoints"].contains(section)
  }
  static func containing(_ section: String) -> Self { all.first { $0.sections.contains(section) } ?? all[0] }
  static func symbol(for section: String) -> String {
    Sections.icons[Sections.names.firstIndex(of: section) ?? 0]
  }
  static func available(_ section: String, hasProject: Bool) -> Bool {
    hasProject || ["Features", "SuperClaw", "Models", "A2A", "MCP", "ACP", "SuperTrace", "Agent activity", "Workspace", "Superagents", "Quorum"].contains(section)
  }
}

struct WorkspaceNavigationRail: View {
  static let starterSections = ["Workspace", "Superagents", "Quorum", "Harness Hub", "Factory Studio", "SuperTrace", "SuperClaw", "Evaluations", "MCP", "Features"]
  static let buildSections = ["Workspace", "Superagents", "Quorum"]
  static let studioSections = ["Harness Hub", "Factory Studio", "Models"]
  static let inspectQualitySections = ["SuperTrace", "SuperClaw", "Evaluations", "MCP"]
  static let titles = [
    "Workspace": "Threads",
    "Harness Hub": "Harness Studio",
    "Evaluations": "Quality",
    "MCP": "Protocols",
    "Features": "All Features",
  ]
  static let families = [
    "Workspace": ["Workspace", "Threads", "Agent activity", "Files", "Review", "Terminal", "Checkpoints"],
    "Harness Hub": ["Harness Hub", "Harness Studio", "Super Agent", "Recursive agents", "Local harnesses"],
    "Evaluations": ["Evaluations", "Optimization"], "MCP": ["MCP", "ACP", "A2A"]
  ]
  @EnvironmentObject private var app: Workspace
  @AppStorage("sidebarPins") private var pins = ""
  @AppStorage("sidebarStudiosExpanded") private var studiosExpanded = false
  @AppStorage("sidebarInspectExpanded") private var inspectExpanded = false

  private func isSelected(_ section: String) -> Bool {
    (Self.families[section] ?? [section]).contains(app.section)
      && (section == app.section || !pins.split(separator: "|").contains(Substring(app.section)))
  }

  private func groupContainsActive(_ sections: [String]) -> Bool {
    sections.contains { isSelected($0) }
  }

  @ViewBuilder
  private func navRow(_ section: String, indented: Bool = false) -> some View {
    let selected = isSelected(section)
    let isFeatures = section == "Features"
    let feature = CodingFeature(rawValue: section)
    Button { app.section = section } label: {
      HStack(spacing: 10) {
        if let feature {
          Text(feature.emoji).font(.system(size: 14)).frame(width: 17).accessibilityHidden(true)
        } else {
          Image(systemName: section == "Workspace" ? "bubble.left.and.bubble.right" : WorkspaceNavigationGroup.symbol(for: section))
            .font(.system(size: 13))
            .frame(width: 17).foregroundStyle(selected || isFeatures ? Color.qAccent : Color.secondary)
        }
        Text(Self.titles[section] ?? Sections.title(for: section))
          .font(.system(size: 13, weight: selected || Self.buildSections.contains(section) || isFeatures ? .semibold : .regular))
          .foregroundStyle(isFeatures && !selected ? Color.primary : Color.primary)
        Spacer()
      }
      .padding(.leading, indented ? 18 : 9)
      .padding(.trailing, 9)
      .frame(height: 29)
      .contentShape(Rectangle())
      .background(
        selected
          ? (feature?.accent ?? Color.qAccent).opacity(0.11)
          : Color.clear,
        in: RoundedRectangle(cornerRadius: 7)
      )
      .overlay(alignment: .leading) {
        if selected, let feature {
          Capsule().fill(feature.accent.opacity(0.7)).frame(width: 3, height: 16)
        }
      }
    }
    .buttonStyle(.plain)
    .accessibilityAddTraits(selected ? .isSelected : [])
    .disabled(!WorkspaceNavigationGroup.available(section, hasProject: !app.projectID.isEmpty))
  }

  @ViewBuilder
  private func collapsibleGroup(
    title: String,
    icon: String,
    sections: [String],
    expanded: Binding<Bool>
  ) -> some View {
    let hasActive = groupContainsActive(sections)
    let isOpen = expanded.wrappedValue || hasActive
    VStack(alignment: .leading, spacing: 2) {
      Button {
        withAnimation(.easeInOut(duration: 0.14)) {
          expanded.wrappedValue.toggle()
        }
      } label: {
        HStack(spacing: 8) {
          Image(systemName: isOpen ? "chevron.down" : "chevron.right")
            .font(.system(size: 9.5, weight: .semibold))
            .foregroundStyle(.tertiary)
            .frame(width: 12)
          Image(systemName: icon)
            .font(.system(size: 12))
            .foregroundStyle(hasActive ? Color.qAccent : Color.secondary)
            .frame(width: 15)
          Text(title)
            .font(.system(size: 12.5, weight: hasActive ? .semibold : .medium))
            .foregroundStyle(hasActive ? Color.primary : Color.secondary)
          Spacer()
        }
        .padding(.horizontal, 9)
        .frame(height: 28)
        .contentShape(Rectangle())
      }
      .buttonStyle(.plain)

      if isOpen {
        ForEach(sections, id: \.self) { section in
          navRow(section, indented: true)
        }
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 2) {
      Button { app.runWorkspaceCommand(.newTask) } label: {
        HStack { Image(systemName: "plus"); Text("New thread"); Spacer(); Text("⌘N").opacity(0.8) }
          .font(.system(size: 13, weight: .semibold)).padding(.horizontal, 12).frame(height: 35)
          .foregroundStyle(.white).background(LinearGradient(colors: [Brand.purple, Color(red: 0.69, green: 0.08, blue: 0.53)], startPoint: .leading, endPoint: .trailing), in: RoundedRectangle(cornerRadius: 9))
      }.buttonStyle(.plain).disabled(app.workspaceCommand(.newTask)?.isEnabled != true)

      Text("BUILD")
        .font(.system(size: 10, weight: .semibold)).tracking(1.1)
        .foregroundStyle(.secondary).padding(.leading, 9).padding(.top, 9)
      ForEach(Self.buildSections, id: \.self) { section in
        navRow(section)
      }

      Divider().padding(.vertical, 5)

      collapsibleGroup(
        title: "Studios",
        icon: "square.stack.3d.up",
        sections: Self.studioSections,
        expanded: $studiosExpanded
      )

      collapsibleGroup(
        title: "Inspect & Quality",
        icon: "checkmark.seal",
        sections: Self.inspectQualitySections,
        expanded: $inspectExpanded
      )

      Divider().padding(.vertical, 5)

      navRow("Features")

      let extraPins = pins.split(separator: "|").map(String.init).filter {
        Sections.names.contains($0) && !Self.starterSections.contains($0) && $0 != "Models"
      }
      if !extraPins.isEmpty {
        ForEach(extraPins, id: \.self) { section in
          navRow(section)
        }
      }
    }
  }
}

struct DestinationTabs: View {
  @EnvironmentObject private var app: Workspace
  private let titles = ["Harness Hub": "Discover", "Harness Studio": "My harnesses", "Super Agent": "Super Agent", "Models": "Local AI"]
  var body: some View {
    let family = WorkspaceNavigationRail.families.first { $0.value.contains(app.section) }?.key
    if family == "MCP" {
      let protocolIcons = [
        "MCP": "puzzlepiece.extension",
        "ACP": "terminal",
        "A2A": "point.3.connected.trianglepath.dotted",
      ]
      HStack(spacing: 10) {
        Spacer(minLength: 0)
        HStack(spacing: 6) {
          ForEach(WorkspaceNavigationRail.families["MCP"] ?? [], id: \.self) { item in
            let active = app.section == item
            Button { app.section = item } label: {
              Label(item, systemImage: protocolIcons[item] ?? "network")
                .font(.callout.weight(active ? .semibold : .medium))
                .foregroundStyle(active ? Color.white : Color.primary)
                .padding(.horizontal, 14).padding(.vertical, 7)
                .background(
                  active
                    ? AnyShapeStyle(LinearGradient(colors: [Brand.purple, Color(red: 0.69, green: 0.08, blue: 0.53)], startPoint: .leading, endPoint: .trailing))
                    : AnyShapeStyle(Color.clear),
                  in: Capsule()
                )
            }
            .buttonStyle(.plain)
            .disabled(!WorkspaceNavigationGroup.available(item, hasProject: !app.projectID.isEmpty))
          }
        }
        .padding(4)
        .background(Color.primary.opacity(0.06), in: Capsule())
        .overlay(Capsule().strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
        Spacer(minLength: 0)
        Button { app.openConnections("menu:protocols") } label: {
          Label("Connect…", systemImage: "plus")
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
      }
      .padding(.horizontal, 20).padding(.vertical, 8)
    } else if let family, family != "Workspace" {
      ScrollView(.horizontal, showsIndicators: false) {
        HStack {
          ForEach(WorkspaceNavigationRail.families[family] ?? [], id: \.self) { item in
            Button(titles[item] ?? item) { app.section = item }
              .buttonStyle(.plain).font(.callout.weight(.medium)).padding(.horizontal, 10).padding(.vertical, 6)
              .background(app.section == item ? Color.qAccent.opacity(0.14) : Color.clear, in: Capsule())
              .disabled(!WorkspaceNavigationGroup.available(item, hasProject: !app.projectID.isEmpty))
          }
          if family == "MCP" {
            Button("Connect…") { app.openConnections("menu:protocols") }
              .buttonStyle(.bordered).controlSize(.small)
          }
          if family == "Evaluations" {
            Button("Benchmarks") { app.openTools("benchmark") }
              .buttonStyle(.plain).font(.callout.weight(.medium)).foregroundStyle(.secondary)
              .padding(.horizontal, 10).padding(.vertical, 6)
            Button("SuperGauge") { app.openTools("gauge") }
              .buttonStyle(.plain).font(.callout.weight(.medium)).foregroundStyle(.secondary)
              .padding(.horizontal, 10).padding(.vertical, 6)
          }
        }.padding(.horizontal, 14).padding(.bottom, 8)
      }.fixedSize(horizontal: false, vertical: true)
    } else if app.section == "SuperTrace" {
      HStack {
        Label("MCP activity", systemImage: "waveform.path.ecg").font(.headline)
        Spacer()
        Button("Inspect factory traces") { app.runWorkspaceCommand(.openSuperTrace) }.disabled(app.projectID.isEmpty)
      }.padding(.horizontal, 22).padding(.bottom, 10)
    }
  }
}

struct FeatureBrowserView: View {
  @EnvironmentObject private var app: Workspace
  @State private var query = ""
  @AppStorage("sidebarPins") private var pins = ""
  private var pinned: [String] { pins.split(separator: "|").map(String.init) }
  private let details = [
    "Review": "Inspect changes and record feedback", "Files": "Browse and edit project files",
    "Terminal": "Open a project shell", "Checkpoints": "Review and restore saved changes",
    "Agent activity": "Follow work across projects", "Threads": "Find pinned and archived conversations",
    "Super Agent": "Explore agent creation workflows", "Workspace": "Write code with an agent", "Harness Hub": "Native harnesses and connected agents",
    "Harness Studio": "Create and customize a harness", "Factory Studio": "Design factories and run trials",
    "SuperTrace": "Inspect MCP and factory traces", "SuperClaw": "Review agent security reports",
    "Tools": "Skills, memory, WorkOrders, plugins and SuperGauge",
    "Recursive agents": "Run RLM and manage child agents", "Local harnesses": "Run agents with local models",
    "Models": "Manage local AI runtimes", "Evaluations": "Test your harness on a suite",
    "Optimization": "Improve a harness with evidence", "MCP": "Connect tools and servers",
    "ACP": "Connect agent clients", "A2A": "Agent-to-agent communication"
  ]
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        Text("Features").font(.largeTitle.bold())
        TextField("Search features and tools", text: $query).textFieldStyle(.roundedBorder).controlSize(.large)
        let featured = ["Harness Studio", "Factory Studio", "SuperTrace", "SuperClaw", "Harness Hub", "Recursive agents"]
        let items = (featured + Sections.names.filter { !featured.contains($0) }).filter { $0 != "Features" && (query.isEmpty ||
          [$0, Sections.title(for: $0), details[$0] ?? "", WorkspaceNavigationGroup.containing($0).title]
            .joined(separator: " ").localizedCaseInsensitiveContains(query)) }
        let areas = ToolsView.categories.keys.sorted().filter { query.isEmpty ||
          (ToolsView.categories[$0] ?? "").localizedCaseInsensitiveContains(query) }
        if items.isEmpty && areas.isEmpty { Text("No matching features").foregroundStyle(.secondary) }
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 225), spacing: 12)], spacing: 12) {
          ForEach(items, id: \.self) { section in tile(section) }
        }
        if !areas.isEmpty {
          Text("Tool library").font(.title2.bold())
          LazyVGrid(columns: [GridItem(.adaptive(minimum: 190))], spacing: 8) {
            ForEach(areas, id: \.self) { area in
              Button { app.openTools(area) } label: {
                HStack {
                  Text(ToolsView.categories[area] ?? area)
                  Spacer()
                  Image(systemName: "arrow.up.right").foregroundStyle(.secondary)
                }.padding(12).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 8))
              }.buttonStyle(.plain).disabled(app.projectID.isEmpty)
            }
          }
        }
      }.padding(24)
    }
  }
  private func tile(_ section: String) -> some View {
    let enabled = WorkspaceNavigationGroup.available(section, hasProject: !app.projectID.isEmpty)
    let saved = pinned.contains(section)
    return HStack(alignment: .top) {
      Button { app.section = section } label: {
        VStack(alignment: .leading, spacing: 7) {
          Image(systemName: WorkspaceNavigationGroup.symbol(for: section)).font(.title3)
            .foregroundStyle(["SuperClaw": Color.green, "SuperTrace": Color.blue, "Factory Studio": Color.orange, "Harness Studio": Color.purple][section] ?? Color.secondary)
          Text(Sections.title(for: section)).font(.headline)
          Text(enabled ? details[section] ?? WorkspaceNavigationGroup.containing(section).title : "Open a project to use this feature")
            .font(.callout).foregroundStyle(.secondary).lineLimit(2)
        }.frame(maxWidth: .infinity, minHeight: 86, alignment: .topLeading).contentShape(Rectangle())
      }.buttonStyle(.plain).disabled(!enabled)
      if !WorkspaceNavigationRail.starterSections.contains(section) {
        Button {
          pins = (saved ? pinned.filter { $0 != section } : pinned + [section]).joined(separator: "|")
        } label: { Image(systemName: saved ? "pin.fill" : "pin") }
          .buttonStyle(.plain).disabled(!saved && pinned.count >= 3)
          .help(saved ? "Unpin from sidebar" : "Pin to sidebar (up to three)")
      }
    }.padding(14).background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 12))
  }
}
