import AppKit
import SwiftUI
import XCTest
@testable import SuperQode

final class RepositoryComposerTests: XCTestCase {
  func testExpandedPromptStartsRoomyAndRespectsDragUntilReset() {
    func height(_ text: String, saved: CGFloat = 0) -> CGFloat {
      ComposerSizing.height(text: text, width: 400, availableHeight: 800, saved: saved)
    }
    XCTAssertEqual(height(""), 80)
    XCTAssertEqual(height("Hello"), 80)
    XCTAssertEqual(height("", saved: 165), 165)
    XCTAssertEqual(height("Hello", saved: 165), 165)
    XCTAssertEqual(height("Hello", saved: 0), 80)
    XCTAssertEqual(height("", saved: 40), 40)
  }

  func testExpandedPromptFitsHardBreaksAndWrappedParagraphs() {
    func height(_ text: String, width: CGFloat = 550) -> CGFloat {
      ComposerSizing.height(text: text, width: width, availableHeight: 860, saved: 0)
    }
    XCTAssertGreaterThan(height("a\nb\nc\nd\ne"), height("a"))
    XCTAssertGreaterThan(height("a\nb\nc\nd\ne\n"), height("a\nb\nc\nd\ne"))
    let text = String(repeating: "Edit the highlighted block. ", count: 9)
    XCTAssertGreaterThan(height(text, width: 240), height(text, width: 850))
    XCTAssertGreaterThan(height(text, width: 240), 96)
  }

  func testExpandedPromptCapsBothAutoAndManualHeight() {
    let text = String(repeating: "line\n", count: 200)
    for saved: CGFloat in [0, 500] {
      for (available, limit) in [(1000, 220), (600, 140), (400, 60), (300, 32)] {
        XCTAssertEqual(ComposerSizing.height(text: text, width: 500, availableHeight: CGFloat(available),
                                             saved: saved), CGFloat(limit))
      }
    }
  }

  @MainActor func testTypingAndCursorCallbacksOnlyInvalidateComposer() {
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil))
    app.files = ["src/app.swift"]
    var workspaceChanges = 0
    var composerChanges = 0
    let workspaceSubscription = app.objectWillChange.sink { workspaceChanges += 1 }
    let composerSubscription = app.draftStore.objectWillChange.sink { composerChanges += 1 }
    let prompt = PromptEditor(
      text: Binding(get: { app.draftStore.text }, set: { app.draftStore.text = $0 }),
      onCursorPrefix: app.noteComposerCursor) {}
    let coordinator = PromptEditor.Coordinator(prompt)
    let editor = PromptEditor.Editor()
    for index in 0..<100 {
      editor.string = "Draft \(index) @src/ap"
      editor.setSelectedRange(NSRange(location: (editor.string as NSString).length, length: 0))
      coordinator.textDidChange(Notification(name: NSText.didChangeNotification, object: editor))
      coordinator.textViewDidChangeSelection(Notification(name: NSTextView.didChangeSelectionNotification, object: editor))
    }
    XCTAssertEqual(workspaceChanges, 0, "Keystrokes must not redraw the sidebar, transcript and inspectors")
    XCTAssertGreaterThanOrEqual(composerChanges, 100)
    XCTAssertEqual(app.mentionQuery, "src/ap")
    XCTAssertEqual(app.mentionMatches, ["src/app.swift"])
    XCTAssertEqual(app.draft, "Draft 99 @src/ap")
    workspaceSubscription.cancel()
    composerSubscription.cancel()
  }

  @MainActor func testDisabledComposerCannotSubmitBehindAnExpandedPanel() throws {
    let editor = PromptEditor.Editor()
    var submissions = 0
    var intercepted = 0
    editor.submit = { submissions += 1 }
    editor.onInterceptReturn = { intercepted += 1; return false }
    let event = try XCTUnwrap(NSEvent.keyEvent(with: .keyDown, location: .zero,
      modifierFlags: [], timestamp: 0, windowNumber: 0, context: nil,
      characters: "\r", charactersIgnoringModifiers: "\r", isARepeat: false, keyCode: 36))
    editor.isEditable = false
    editor.keyDown(with: event)
    XCTAssertEqual(submissions, 0)
    XCTAssertEqual(intercepted, 0)
    editor.isEditable = true
    editor.keyDown(with: event)
    XCTAssertEqual(submissions, 1)
  }

  func testMentionQueryUsesTheTokenAtTheCursor() {
    XCTAssertEqual(ComposerMentions.query(in: "see @src/app"), "src/app")
    XCTAssertEqual(ComposerMentions.query(in: "mail a@b.com"), nil)
    XCTAssertEqual(ComposerMentions.query(in: "hello "), nil)
    let inserted = ComposerMentions.insert(text: "fix @src extra", prefix: "fix @src", path: "src/app.swift")
    XCTAssertEqual(inserted, "fix @src/app.swift extra")
  }

  @MainActor func testReturnCompletesPartialMentionsButSendsCompletePaths() {
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil))
    app.files = ["src/app.swift", "src/app.swift.bak"]
    app.draft = "Review @src/app.swift"
    app.noteComposerCursor(app.draft)
    XCTAssertFalse(app.acceptTopMentionIfNeeded())
    app.noteComposerCursor("Review @src/ap")
    XCTAssertFalse(app.acceptTopMentionIfNeeded())
    XCTAssertEqual(app.draft, "Review @src/app.swift")
    app.draft = "Review @src/ap"
    app.noteComposerCursor(app.draft)
    XCTAssertTrue(app.acceptTopMentionIfNeeded())
    XCTAssertEqual(app.draft, "Review @src/app.swift ")
    XCTAssertEqual(app.contextFiles, ["src/app.swift"])
    app.noteComposerCursor("Review @src/app.swift")
    XCTAssertFalse(app.acceptTopMentionIfNeeded())
  }

  func testIsolationAcceptsDoubleDotsInFilenamesButRejectsParentComponents() {
    let moved = TaskIsolation.handoff(
      files: ["notes..md", "docs/v1..v2.md", "../escape", "docs/../escape", "docs/..", "/absolute"]
    ) { _ in true }
    XCTAssertEqual(moved.files, ["notes..md", "docs/v1..v2.md"])
    XCTAssertEqual(moved.dropped, ["../escape", "docs/../escape", "docs/..", "/absolute"])
  }

  func testConfiguredCodingDestinationsKeepTheirWorkspaceHost() {
    for section in ["Workspace", "Review", "Files", "Terminal", "Checkpoints", "Project custom panel"] {
      XCTAssertTrue(WorkspaceNavigationGroup.usesCodingWorkspace(section), section)
    }
    for section in ["Models", "Threads", "Agent activity", "Harness Hub", "Harness Studio", "Super Agent", "Evaluations", "Optimization", "Tools"] {
      XCTAssertFalse(WorkspaceNavigationGroup.usesCodingWorkspace(section), section)
    }
  }

  func testFeatureNavigationExposesEverySectionExactlyOnce() {
    let sections = WorkspaceNavigationGroup.all.flatMap(\.sections)
    XCTAssertEqual(Set(sections), Set(Sections.names))
    XCTAssertEqual(sections.count, Set(sections).count)
    for section in Sections.names {
      XCTAssertTrue(WorkspaceNavigationGroup.containing(section).sections.contains(section))
      XCTAssertTrue(WorkspaceNavigationGroup.available(section, hasProject: true))
    }
    XCTAssertTrue(WorkspaceNavigationGroup.available("Models", hasProject: false))
    XCTAssertTrue(WorkspaceNavigationGroup.available("Agent activity", hasProject: false))
    XCTAssertFalse(WorkspaceNavigationGroup.available("Review", hasProject: false))
  }

  func testThreadFiltersSearchHarnessesAndHumanReadableApprovalStatus() {
    let row: [String: Any] = ["title": "Fix tests", "status": "needs_approval", "pinned": true,
      "harnesses_used": [["id": "acp:claude", "name": "Claude"]]]
    XCTAssertTrue(ThreadListFilter.needsYou.matches(row))
    XCTAssertTrue(ThreadListFilter.pinned.matches(row))
    XCTAssertFalse(ThreadListFilter.working.matches(row))
    XCTAssertTrue(ThreadListFilter.search("  CLAUDE  ", in: row))
    XCTAssertTrue(ThreadListFilter.search("Needs you", in: row))
    XCTAssertFalse(ThreadListFilter.search("Codex", in: row))
    XCTAssertTrue(ThreadListFilter.working.matches(["status": "queued"]))
    XCTAssertFalse(ThreadListFilter.working.matches(["status": "completed"]))
  }

  func testAgentsFilterMatchesOnlySuperagentBoundConversations() {
    let bound: [String: Any] = ["id": "job-1", "conversation_id": "conv-1", "kind": "task", "status": "running"]
    let plain: [String: Any] = ["id": "job-2", "conversation_id": "conv-2", "kind": "task", "status": "completed"]
    let conversations: Set<String> = ["conv-1"]
    XCTAssertTrue(ThreadListFilter.agents.matches(bound, superagentConversations: conversations))
    XCTAssertFalse(ThreadListFilter.agents.matches(plain, superagentConversations: conversations))
    XCTAssertFalse(ThreadListFilter.agents.matches(bound))
    XCTAssertTrue(ThreadListFilter.all.matches(plain, superagentConversations: conversations))
    // Rows without a conversation_id fall back to the job id, matching the
    // identity used by ThreadSidebarRow.
    let legacy: [String: Any] = ["id": "conv-1", "kind": "task"]
    XCTAssertTrue(ThreadListFilter.agents.matches(legacy, superagentConversations: conversations))
  }

  func testNativeAccentColorsStayReadableOnBothSurfaces() throws {
    for hex in ["#000000", "#FFFFFF", "#777777", "#9C6ADE", "#4D8DDF", "#2F9D92", "#FFFF00"] {
      let rgb = try XCTUnwrap(NativeAccent.parse(hex))
      XCTAssertGreaterThanOrEqual((rgb.readable(dark: true).luminance + 0.05) / 0.05, 4.5, hex)
      XCTAssertGreaterThanOrEqual(1.05 / (rgb.readable(dark: false).luminance + 0.05), 4.5, hex)
    }
    XCTAssertNil(NativeAccent.parse("#123"))
    XCTAssertNil(NativeAccent.parse("#GG0000"))
    XCTAssertNil(NativeAccent.parse("#12345678"))
  }

  @MainActor func testNativeAccentDefaultsToGraphiteAndPersistsCustomChoice() {
    let suite = "superqode.accent.\(UUID().uuidString)"
    let defaults = UserDefaults(suiteName: suite)!
    defer { defaults.removePersistentDomain(forName: suite) }
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: defaults)
    XCTAssertEqual(app.accentChoice, "graphite")
    app.accentChoice = "custom"
    app.customAccentHex = "#4080A0"
    let firstAccent = NativeAccent.accent(defaults: defaults)
    app.customAccentHex = "#B04050"
    XCTAssertNotEqual(NativeAccent.accent(defaults: defaults), firstAccent)
    app.customAccentHex = "#4080A0"
    XCTAssertEqual(NativeAccent.accent(defaults: defaults), firstAccent)
    let restored = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: defaults)
    XCTAssertEqual(restored.accentChoice, "custom")
    XCTAssertEqual(restored.customAccentHex, "#4080A0")
    defaults.set("unknown-theme", forKey: NativeAccent.preferenceKey)
    let fallback = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: defaults)
    XCTAssertEqual(fallback.accentChoice, "graphite")
  }

  func testSendingFullReturnsTheNextNewConversationToAsk() {
    let suite = "superqode.permission.\(UUID().uuidString)"
    let defaults = UserDefaults(suiteName: suite)!
    defaults.removePersistentDomain(forName: suite)
    let draft = WorkspaceRecoverySnapshot.key(project: "project", conversation: "")
    let created = WorkspaceRecoverySnapshot.key(project: "project", conversation: "job-1")
    PermissionMemory.store("full", composerKey: draft, defaults: defaults)
    PermissionMemory.commitNewConversation(
      "full", project: "project", conversation: "job-1", defaults: defaults)
    XCTAssertEqual(PermissionMemory.mode(for: created, defaults: defaults), "full")
    XCTAssertEqual(PermissionMemory.mode(for: draft, defaults: defaults), "ask")
    defaults.removePersistentDomain(forName: suite)
  }

  func testIsolationHandoffKeepsThePromptFilesThatExistInTheWorktree() {
    let moved = TaskIsolation.handoff(files: ["src/app.swift", "notes.txt", "/tmp/outside", "../escape"]) {
      $0 == "src/app.swift"
    }
    XCTAssertEqual(moved.files, ["src/app.swift"])
    XCTAssertEqual(moved.dropped, ["notes.txt", "/tmp/outside", "../escape"])
  }

  func testACPPermissionCopyNamesTheThreeConversationModes() {
    XCTAssertTrue(ACPPermissionCopy.caption("ask").contains("Ask confirms"))
    XCTAssertTrue(ACPPermissionCopy.caption("auto-edit").contains("Commands still ask"))
    XCTAssertTrue(ACPPermissionCopy.caption("full").contains("without a prompt"))
    XCTAssertFalse(ACPPermissionCopy.caption("full").contains("Destructive commands still ask"))
    XCTAssertEqual(ACPPermissionCopy.caption("anything-else"), ACPPermissionCopy.caption("ask"))
  }

  func testPermissionMemoryStartsOnAskUntilAConversationChoosesOtherwise() {
    let suite = "superqode.permission.\(UUID().uuidString)"
    let defaults = UserDefaults(suiteName: suite)!
    defaults.removePersistentDomain(forName: suite)
    XCTAssertEqual(PermissionMemory.mode(for: "draft", defaults: defaults), "ask")
    PermissionMemory.store("ask", composerKey: "draft", defaults: defaults)
    PermissionMemory.store("host", composerKey: "draft", defaults: defaults)
    XCTAssertEqual(PermissionMemory.mode(for: "draft", defaults: defaults), "ask")
    XCTAssertEqual(PermissionMemory.mode(for: "other", defaults: defaults), "ask")
    PermissionMemory.store("auto-edit", composerKey: "other", defaults: defaults)
    XCTAssertEqual(PermissionMemory.mode(for: "other", defaults: defaults), "auto-edit")
    defaults.removePersistentDomain(forName: suite)
  }

  func testPermissionMemoryPreservesExistingChoices() {
    let suite = "superqode.permission.\(UUID().uuidString)"
    let defaults = UserDefaults(suiteName: suite)!
    defaults.removePersistentDomain(forName: suite)
    PermissionMemory.store("ask", composerKey: "one", defaults: defaults)
    PermissionMemory.store("auto-edit", composerKey: "two", defaults: defaults)
    PermissionMemory.store("full", composerKey: "three", defaults: defaults)
    defaults.set(2, forKey: PermissionMemory.defaultVersionKey)
    PermissionMemory.migrateDefault(defaults: defaults)
    XCTAssertEqual(PermissionMemory.mode(for: "one", defaults: defaults), "ask")
    XCTAssertEqual(PermissionMemory.mode(for: "two", defaults: defaults), "auto-edit")
    XCTAssertEqual(PermissionMemory.mode(for: "three", defaults: defaults), "full")
    PermissionMemory.store("ask", composerKey: "later", defaults: defaults)
    PermissionMemory.migrateDefault(defaults: defaults)
    XCTAssertEqual(PermissionMemory.mode(for: "later", defaults: defaults), "ask")
    defaults.removePersistentDomain(forName: suite)
  }

  func testRepositoryPinsKeepKnownSectionsAndDropDuplicates() {
    XCTAssertEqual(
      RepositoryLayout.pinned(["Files", "Tools", "Files", "Not a screen", "Workspace"]),
      ["Files", "Tools", "Workspace"])
  }

  func testIsolationTitleIsBoundedAndChangeSummaryPrefersTheDiffStat() {
    XCTAssertEqual(TaskIsolation.title(from: ""), "Isolated task")
    XCTAssertEqual(TaskIsolation.title(from: String(repeating: "a", count: 200)), String(repeating: "a", count: 120))
    XCTAssertEqual(
      ChangeSummary.line(stat: " hello.txt | 1 +\n 1 file changed, 1 insertion(+)", status: " M hello.txt", diff: "diff", error: ""),
      "1 file changed, 1 insertion(+)")
    XCTAssertEqual(ChangeSummary.line(stat: "", status: "", diff: "", error: ""), nil)
    XCTAssertEqual(ChangeSummary.line(stat: "", status: " M a\n M b", diff: "", error: ""), "2 changed files")
  }

  func testLearningGuideSeparatesSuperAgentFromDeepSeekHarness() {
    XCTAssertEqual(LearningTopics.superAgent, "Super Agent")
    let titles = LearningTopics.superAgentLessons.map(\.title)
    XCTAssertEqual(titles, [
      "Super Agent drafts a harness",
      "What you do there",
      "What drafting does not do",
      "DeepSeek Harness is a different tool",
      "Use the one you mean",
    ])
    let text = LearningTopics.superAgentLessons.map(\.detail).joined(separator: "\n")
    XCTAssertTrue(text.contains("does not call a model"))
    XCTAssertTrue(text.contains("does not start coding by itself"))
    XCTAssertTrue(text.contains("DeepSeek runs the agent loop"))
    XCTAssertTrue(text.contains("does not load DeepSeek plugins"))
    XCTAssertTrue(text.contains("They are not the same feature."))
    XCTAssertFalse(text.contains("Super Agent is DeepSeek"))
  }

  func testSuperAgentGuideWalksTheDraftSteps() {
    XCTAssertEqual(SuperAgentGuide.steps.map(\.title), [
      "Open a project",
      "Describe the job",
      "Press Draft Super Agent",
      "Read the five sections, then save",
      "Run the Monty check",
      "Enable the saved revision",
    ])
    XCTAssertEqual(
      SuperAgentGuide.current(hasProject: false, hasDescription: true, reviewed: true, saved: true, checked: true),
      1)
    XCTAssertEqual(
      SuperAgentGuide.current(hasProject: true, hasDescription: false, reviewed: false, saved: false, checked: false),
      2)
    XCTAssertEqual(
      SuperAgentGuide.current(hasProject: true, hasDescription: true, reviewed: false, saved: false, checked: false),
      3)
    XCTAssertEqual(
      SuperAgentGuide.current(hasProject: true, hasDescription: true, reviewed: true, saved: false, checked: false),
      4)
    XCTAssertEqual(
      SuperAgentGuide.current(hasProject: true, hasDescription: true, reviewed: true, saved: true, checked: false),
      5)
    XCTAssertEqual(
      SuperAgentGuide.current(hasProject: true, hasDescription: true, reviewed: true, saved: true, checked: true),
      6)
    XCTAssertTrue(SuperAgentGuide.guidance(step: 3, canEnable: false).contains("Nothing is saved"))
    XCTAssertTrue(SuperAgentGuide.guidance(step: 5, canEnable: true).contains("does not send a prompt"))
    XCTAssertTrue(SuperAgentGuide.guidance(step: 6, canEnable: false).contains("draft again"))
    XCTAssertTrue(SuperAgentGuide.guidance(step: 6, canEnable: true).contains("press Send"))
    XCTAssertTrue(SuperAgentGuide.steps[4].detail.contains("not installed"))
    XCTAssertTrue(SuperAgentGuide.steps[2].detail.contains("Nothing is saved"))
  }

  @MainActor func testCreatorStaysInTheCatalogAndPermissionIsNotRecoveryState() throws {
    XCTAssertTrue(Sections.names.contains("Recursive agents"))
    XCTAssertTrue(Sections.names.contains("Local harnesses"))
    XCTAssertEqual(WorkspaceNavigationGroup.containing("Recursive agents").id, "recursive")
    XCTAssertFalse(WorkspaceNavigationGroup.usesCodingWorkspace("Recursive agents"))
    XCTAssertEqual(Sections.names.count, Sections.icons.count)
    XCTAssertEqual(Sections.names.first, "Workspace")
    XCTAssertTrue(Sections.names.contains("Tools"))
    let data = try JSONEncoder().encode(ComposerRecovery(text: "draft"))
    let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
    XCTAssertNil(object?["permissionMode"])
    XCTAssertEqual(object?["mode"] as? String, "code")

    let suite = "superqode.permission.\(UUID().uuidString)"
    let defaults = UserDefaults(suiteName: suite)!
    defaults.removePersistentDomain(forName: suite)
    let app = Workspace(recoveryStore: WorkspaceRecoveryStore(directory: nil), preferences: defaults)
    app.project = ["id": "project"]
    app.restoreComposer(conversationID: "")
    XCTAssertEqual(app.permissionMode, "ask")
    app.permissionMode = "ask"
    app.restoreComposer(conversationID: "other")
    XCTAssertEqual(app.permissionMode, "ask")
    app.restoreComposer(conversationID: "")
    XCTAssertEqual(app.permissionMode, "ask")
    XCTAssertFalse(app.inspectorVisible)
    defaults.removePersistentDomain(forName: suite)
  }

  func testSlashCommandAutocompleteMatchesAndIgnoresFilesystemPaths() {
    let commands: [[String: Any]] = [
      ["name": "goal", "description": "Run autonomously until complete", "category": "Loops"],
      ["name": "swarm", "description": "Coordinate parallel worker agents", "category": "Loops"],
      ["name": "schedule", "description": "Schedule a recurring cron job", "category": "Loops"],
      ["name": "compact", "description": "Compact conversation context", "category": "Session"],
    ]
    XCTAssertEqual(ComposerSlashCommands.query(in: "/"), "")
    XCTAssertEqual(ComposerSlashCommands.query(in: "/go"), "go")
    XCTAssertEqual(ComposerSlashCommands.query(in: "  /sw"), "sw")
    XCTAssertNil(ComposerSlashCommands.query(in: "/goal ship it"))
    XCTAssertNil(ComposerSlashCommands.query(in: "/Users/shashi/file.txt"))
    XCTAssertNil(ComposerSlashCommands.query(in: "hello /goal"))

    let matched = ComposerSlashCommands.matches(query: "sw", commands: commands)
    XCTAssertEqual(matched.first?["name"] as? String, "swarm")

    let byDescription = ComposerSlashCommands.matches(query: "cron", commands: commands)
    XCTAssertEqual(byDescription.first?["name"] as? String, "schedule")

    XCTAssertFalse(ComposerSlashCommands.isExactMatch(text: "/go", prefix: "/go", commands: commands))
    XCTAssertTrue(ComposerSlashCommands.isExactMatch(text: "/goal", prefix: "/goal", commands: commands))

    let inserted = ComposerSlashCommands.insert(text: "/go", prefix: "/go", command: "goal")
    XCTAssertEqual(inserted, "/goal ")
  }
}
