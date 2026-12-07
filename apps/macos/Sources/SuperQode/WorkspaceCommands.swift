import AppKit

@MainActor extension Workspace {
  private var workspaceCommandIdleReason: String? {
    openingProject || restoringNavigation || switchingBackgroundEngine ? "Wait for navigation or engine reconnection to finish."
      : busy ? "Wait for the current operation to finish." : nil
  }
  private var workspaceBaseCommands: [WorkspaceCommand] {
    // Menus contain many individually observed items. Reuse their catalog when
    // unrelated navigation, transcript or draft changes publish the workspace.
    let state = [connected, project.isEmpty, openingProject, restoringNavigation,
      switchingBackgroundEngine, busy, isManaged, !navigation.hasBackHistory,
      !navigation.hasForwardHistory, showWelcome, selectedJob.isEmpty, active, loadingConversationDraft,
      string(detail, "kind") == "task"]
    if let cache = baseCommandCache, cache.state == state { return cache.commands }
    let commands = makeWorkspaceBaseCommands()
    baseCommandCache = (state, commands)
    return commands
  }

  private func makeWorkspaceBaseCommands() -> [WorkspaceCommand] {
    let engineReason = connected ? nil : "Wait for the local engine to connect."
    let projectReason = project.isEmpty ? "Open a project first." : engineReason
    let idleReason = workspaceCommandIdleReason
    var commands: [WorkspaceCommand] = [
      .init(action: .openProject, title: "Open Project…", detail: "Choose a local repository",
        symbol: "folder.badge.plus", keywords: "repository folder", key: "o",
        disabledReason: engineReason ?? idleReason),
      .init(action: .newTask, title: "New Thread", detail: "Start a conversation and choose its connection",
        symbol: "square.and.pencil", keywords: "new chat conversation thread", key: "n",
        disabledReason: engineReason ?? idleReason),
      .init(action: .section("Agent activity"), title: "All Work",
        detail: "See project threads and connect external session history",
        symbol: "square.stack.3d.up", keywords: "fleet agents activity threads all projects working blocked needs attention external codex history sessions",
        disabledReason: engineReason ?? idleReason),
      .init(action: .openSuperTrace, title: "Open SuperTrace", detail: "Inspect Factory runs and trace destinations",
        symbol: "waveform.path", keywords: "observe observability telemetry spans otlp langsmith langfuse phoenix logfire mlflow",
        disabledReason: projectReason ?? idleReason),
      .init(action: .connect, title: "Connect…", detail: "Choose an agent or model connection",
        symbol: "link", keywords: "provider harness model agent",
        disabledReason: projectReason ?? idleReason),
      .init(action: .section("Models"), title: "Local AI", detail: "Search, download and serve models on this Mac",
        symbol: "cpu", keywords: "ollama hugging face lm studio mlx gguf kv cache models local inference", disabledReason: engineReason ?? idleReason),
      .init(action: .section("A2A"), title: "A2A", detail: "Inspect the SuperQode Agent Card, A2A Market, Microsoft Foundry, and live A2A calls",
        symbol: "point.3.connected.trianglepath.dotted", keywords: "a2a agent card market foundry jsonrpc supergauge factory", disabledReason: idleReason),
      .init(action: .section("MCP"), title: "MCP", detail: "Inspect mcp.superqode.dev (2026-07-28), live tools, and dynamic Monty code_mode playground",
        symbol: "puzzlepiece.extension", keywords: "mcp monty code_mode streamable http 2026-07-28 server discover", disabledReason: idleReason),
      .init(action: .section("ACP"), title: "ACP", detail: "Test hosted ACP 1.1 at acp.superqode.dev and configure local Workbench in auto mode for Zed",
        symbol: "terminal.fill", keywords: "acp 1.1 workbench zed jetbrains stdio auto mode", disabledReason: idleReason),
      .init(action: .section("SuperTrace"), title: "SuperTrace", detail: "Local-first OpenTelemetry MCP tracer, latency charts, failure breakdown, and waterfall viewer",
        symbol: "eye", keywords: "supertrace trace mcp otel opentelemetry observability latency waterfall", disabledReason: idleReason),
      .init(action: .section("Local harnesses"), title: "Advanced: Harnesses on local models",
        detail: "Run a supported harness on a loaded Ollama or LM Studio model",
        symbol: "cpu.fill", keywords: "advanced local harness opencode goose codex",
        disabledReason: projectReason ?? idleReason),
      .init(action: .section("Recursive agents"), title: "Recursive agents",
        detail: "Explore RLM, Monty, and agent-to-agent.",
        symbol: "arrow.triangle.branch", keywords: "advanced rlm monty docker a2a recursive subagent deepseek super agent",
        disabledReason: projectReason ?? idleReason),
      .init(action: .connectionPage("builder"), title: "Build Your Own Harness…",
        detail: "Create or import a project HarnessSpec", symbol: "hammer", keywords: "custom harness yaml preset",
        disabledReason: projectReason ?? idleReason),
      .init(action: .connectionPage("runtimes"), title: "Agent Runtimes…",
        detail: "Browse all agent runtimes and harness backends", symbol: "cpu",
        keywords: "framework sdk backend adk pydanticai strands codex copilot claude antigravity deepagents muse grok devin tau rlm pipy codegem prime systemone uhp",
        disabledReason: projectReason ?? idleReason),
      .init(action: .connectionPage("acp"), title: "Connect ACP Agent…",
        detail: "Browse agents and review installation", symbol: "link", keywords: "agent client protocol setup",
        disabledReason: projectReason ?? idleReason),
      .init(action: .connectionDiagnostics, title: "Connection Diagnostics…",
        detail: "Inspect startup evidence, session capabilities and connection failures", symbol: "checkmark.shield",
        keywords: "agent acp resume images models modes retry health",
        disabledReason: projectReason ?? idleReason ?? (isManaged ? nil : "Choose an agent-managed connection first.")),
      .init(action: .back, title: "Back", detail: "Restore the previous session and page",
        symbol: "chevron.left", key: "[",
        disabledReason: openingProject || restoringNavigation || busy ? idleReason : !navigation.hasBackHistory && !(showWelcome && !project.isEmpty)
          ? "No previous page to return to." : nil),
      .init(action: .forward, title: "Forward", detail: "Restore the next session and page",
        symbol: "chevron.right", key: "]",
        disabledReason: openingProject || restoringNavigation || busy ? idleReason
          : !navigation.hasForwardHistory ? "No next page to return to." : nil),
      .init(action: .refreshChanges, title: "Refresh Changes", detail: "Refresh project Git status",
        symbol: "arrow.clockwise", keywords: "git diff review", key: "r",
        disabledReason: projectReason ?? idleReason),
      .init(action: .exportEvidence, title: "Export Run Evidence…", detail: "Save recorded run activity locally",
        symbol: "square.and.arrow.up", keywords: "history transcript json",
        disabledReason: selectedJob.isEmpty ? "Select a run first." : engineReason ?? idleReason),
      .init(action: .sendToThread, title: "Send to Thread…", detail: "Add editable conversation context to another thread's draft",
        symbol: "arrowshape.turn.up.right", keywords: "transfer handoff conversation draft", key: "t", shiftKey: true,
        disabledReason: projectReason ?? idleReason ?? (selectedJob.isEmpty || string(detail, "kind") != "task"
          ? "Select a coding thread first." : active || loadingConversationDraft ? "Wait for this thread to finish loading or running." : nil)),
      .init(action: .welcome, title: "Welcome to SuperQode", detail: "Return to Welcome",
        symbol: "house", keywords: "home start", disabledReason: openingProject ? idleReason : nil),
      .init(action: .learning, title: "Getting Started & Learning", detail: "Open the local learning guide",
        symbol: "book", keywords: "help documentation guide", key: "?"),
    ]
    commands += Sections.names.enumerated().filter { !["Agent activity", "Models", "A2A", "MCP", "ACP", "SuperTrace", "Local harnesses", "Recursive agents"].contains($0.element) }.map { index, name in
      WorkspaceCommand(action: .section(name), title: Sections.title(for: name),
        detail: "Navigate to " + Sections.title(for: name), symbol: Sections.icons[index],
        keywords: name == "Workspace" ? "chat conversation coding" : name.lowercased(),
        key: index < 9 ? String(index + 1) : nil, disabledReason: projectReason ?? idleReason)
    }
    return commands
  }

  var workspaceCommands: [WorkspaceCommand] {
    var commands = workspaceBaseCommands
    let disabledReason = connected ? workspaceCommandIdleReason : "Wait for the local engine to connect."
    commands += recentConversations.prefix(12).map { run in
      WorkspaceCommand(action: .run(string(run, "id")),
        title: string(run, "conversation_title", string(run, "title", "Untitled run")),
        detail: "Recent run · " + string(run, "status"), symbol: "bubble.left.and.bubble.right",
        keywords: "session conversation " + string(run, "kind"), disabledReason: disabledReason)
    }
    commands += projects.prefix(8).map { row in
      let path = string(row, "path")
      return WorkspaceCommand(action: .project(path),
        title: string(row, "name", URL(fileURLWithPath: path).lastPathComponent),
        detail: "Recent project · " + path, symbol: "folder", keywords: "repository",
        disabledReason: disabledReason)
    }
    return commands
  }

  func workspaceCommand(_ action: WorkspaceCommandAction) -> WorkspaceCommand? {
    // Every native menu item observes the workspace. Resolving a fixed action
    // must not regroup recent conversations and rebuild all dynamic commands.
    switch action {
    case .run, .project: return workspaceCommands.first { $0.action == action }
    default: return workspaceBaseCommands.first { $0.action == action }
    }
  }

  /// Resolve again at execution time: availability may have changed since search.
  func runWorkspaceCommand(_ action: WorkspaceCommandAction) {
    guard let command = workspaceCommand(action) else { return }
    guard command.isEnabled else { notice = command.disabledReason ?? "Action unavailable."; return }
    if showCommandPalette {
      choosePaletteCommand(action)
      return
    }
    switch action {
    case .openProject: chooseProject()
    case .newTask:
      if !project.isEmpty {
        selectJob("", targetSection: "Workspace")
        showWelcome = false
      }
      openConnections()
    case .sendToThread: openSendToThread(source: selectedJob)
    case .connect: openConnections()
    case .connectionPage(let page): openConnections(page)
    case .connectionDiagnostics: showConnectionInspector = true
    case .back: goBack()
    case .forward: goForward()
    case .refreshChanges: perform { await self.refreshGit() }
    case .exportEvidence: exportEvidence()
    case .openSuperTrace:
      factoryStudio.enter(projectID)
      factoryStudio.navigation.select("SuperTrace")
      showWelcome = false
      section = "Factory Studio"
    case .welcome: showWelcome = true
    case .learning: showLearningGuide = true
    case .section(let name):
      showWelcome = false
      section = name
    case .run(let id):
      guard let run = projectJobs.first(where: { string($0, "id") == id }) else { return }
      showWelcome = false
      let destinationSection: String
      switch string(run, "kind") {
      case "tool": destinationSection = "Tools"
      case "optimization", "tuning": destinationSection = "Optimization"
      case "evaluation": destinationSection = "Evaluations"
      default: destinationSection = "Workspace"
      }
      selectJob(id, targetSection: destinationSection)
    case .project(let path): openProjectInAgentSpace(path)
    }
  }
}
