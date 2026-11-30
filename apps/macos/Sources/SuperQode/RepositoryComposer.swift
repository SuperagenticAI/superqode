import Foundation

/// @mentions, permission memory, repository pins, and the compact change line.
/// These stay free of the engine so the desktop loop can be tested without a model.
enum ComposerMentions {
  static func query(in prefix: String) -> String? {
    guard let range = tokenRange(in: prefix) else { return nil }
    let token = prefix[range]
    guard token.hasPrefix("@"), !token.dropFirst().contains("@") else { return nil }
    return String(token.dropFirst())
  }

  static func isComplete(text: String, prefix: String, paths: [String]) -> Bool {
    guard text.hasPrefix(prefix), query(in: prefix) != nil else { return false }
    let suffix = text.dropFirst(prefix.count).prefix { !$0.isWhitespace }
    guard let token = query(in: prefix + suffix) else { return false }
    return paths.contains(token)
  }

  static func insert(text: String, prefix: String, path: String) -> String {
    guard !path.isEmpty, !path.contains("\n"), !path.contains("\u{0000}"),
      text.hasPrefix(prefix), let range = tokenRange(in: prefix), prefix[range].hasPrefix("@")
    else { return text }
    let suffix = String(text.dropFirst(prefix.count))
    let gap = suffix.first?.isWhitespace == true ? "" : " "
    return prefix.replacingCharacters(in: range, with: "@" + path + gap) + suffix
  }

  private static func tokenRange(in prefix: String) -> Range<String.Index>? {
    var index = prefix.endIndex
    while index > prefix.startIndex {
      let previous = prefix.index(before: index)
      if prefix[previous].isWhitespace { break }
      index = previous
    }
    guard index < prefix.endIndex else { return nil }
    return index..<prefix.endIndex
  }
}

/// Inline `/` slash-command autocomplete for connected Antigravity CLI loops and ACP agents.
enum ComposerSlashCommands {
  static func query(in prefix: String) -> String? {
    let trimmed = prefix.drop(while: { $0 == " " || $0 == "\t" })
    guard trimmed.hasPrefix("/") else { return nil }
    let body = trimmed.dropFirst()
    // Stop once arguments begin or if the user is typing a filesystem path like `/Users/foo`.
    if body.contains(where: { $0.isWhitespace || $0 == "/" }) { return nil }
    return String(body)
  }

  static func matches(query: String, commands: [[String: Any]], limit: Int = 10) -> [[String: Any]] {
    let lowered = query.lowercased()
    var prefixMatches: [[String: Any]] = []
    var containsMatches: [[String: Any]] = []
    for item in commands {
      let name = (item["name"] as? String ?? "").trimmingCharacters(in: .whitespaces)
      guard !name.isEmpty else { continue }
      let nameLower = name.lowercased()
      if lowered.isEmpty || nameLower.hasPrefix(lowered) {
        prefixMatches.append(item)
      } else {
        let desc = (item["description"] as? String ?? "").lowercased()
        let cat = (item["category"] as? String ?? "").lowercased()
        if nameLower.contains(lowered) || desc.contains(lowered) || cat.contains(lowered) {
          containsMatches.append(item)
        }
      }
    }
    return Array((prefixMatches + containsMatches).prefix(limit))
  }

  static func isExactMatch(text: String, prefix: String, commands: [[String: Any]]) -> Bool {
    guard text.hasPrefix(prefix), let q = query(in: prefix), !q.isEmpty else { return false }
    let lowered = q.lowercased()
    return commands.contains { (($0["name"] as? String) ?? "").lowercased() == lowered }
  }

  static func insert(text: String, prefix: String, command: String) -> String {
    let clean = command.trimmingCharacters(in: .whitespacesAndNewlines)
      .trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    guard !clean.isEmpty, !clean.contains("\n"), !clean.contains("\u{0000}"),
      text.hasPrefix(prefix), query(in: prefix) != nil
    else { return text }
    let leadingSpaces = String(prefix.prefix(while: { $0 == " " || $0 == "\t" }))
    let suffix = String(text.dropFirst(prefix.count))
    let gap = suffix.first?.isWhitespace == true ? "" : " "
    return leadingSpaces + "/" + clean + gap + suffix
  }
}

enum PermissionMemory {
  static let storageKey = "nativePermissionModes"
  static let modes = ["ask", "auto-edit", "full"]
  /// New conversations start on Auto-edit. Ask and Full stay available in the picker.
  static let fallback = "auto-edit"
  /// One-time move of the old Ask default. A later choice of Ask is left alone.
  static let defaultVersionKey = "nativePermissionDefaultVersion"
  static let defaultVersion = 2

  static func migrateDefault(defaults: UserDefaults = .standard) {
    guard defaults.integer(forKey: defaultVersionKey) < defaultVersion else { return }
    var stored = defaults.dictionary(forKey: storageKey) as? [String: String] ?? [:]
    for (key, value) in stored where value == "ask" {
      stored[key] = fallback
    }
    defaults.set(stored, forKey: storageKey)
    defaults.set(defaultVersion, forKey: defaultVersionKey)
  }

  static func mode(for composerKey: String, defaults: UserDefaults = .standard) -> String {
    let stored = defaults.dictionary(forKey: storageKey) as? [String: String]
    let value = stored?[composerKey] ?? fallback
    return modes.contains(value) ? value : fallback
  }

  static func store(_ mode: String, composerKey: String, defaults: UserDefaults = .standard) {
    guard modes.contains(mode), !composerKey.isEmpty else { return }
    var stored = defaults.dictionary(forKey: storageKey) as? [String: String] ?? [:]
    stored[composerKey] = mode
    defaults.set(stored, forKey: storageKey)
  }

  /// Remember the mode on the conversation that was just created, and put the
  /// shared new-conversation draft back on Auto-edit.
  static func commitNewConversation(
    _ mode: String, project: String, conversation: String, defaults: UserDefaults = .standard
  ) {
    let created = WorkspaceRecoverySnapshot.key(project: project, conversation: conversation)
    store(mode, composerKey: created, defaults: defaults)
    let draft = WorkspaceRecoverySnapshot.key(project: project, conversation: "")
    if created != draft { store(fallback, composerKey: draft, defaults: defaults) }
  }
}

/// Prompt-box copy for an ACP agent. The same three modes as a native harness,
/// applied to this conversation: Ask confirms, Auto-edit allows project file
/// edits, and Full allows edits and commands. Destructive commands still ask.
enum ACPPermissionCopy {
  static func caption(_ mode: String) -> String {
    switch mode {
    case "auto-edit":
      return "Auto-edit allows file edits in this project. Commands still ask."
    case "full":
      return "Full allows edits and commands in this conversation without a prompt. Destructive commands still ask. This app is not an OS sandbox."
    default:
      return "Ask confirms each edit and command."
    }
  }
}

enum RepositoryLayout {
  static let panels = [
    "Workspace", "Review", "Files", "Terminal", "Threads", "Tools",
    "Evaluations", "Optimization", "Checkpoints", "Harness Studio",
  ]

  static func pinned(_ names: [String]) -> [String] {
    var seen = Set<String>()
    return names.filter { panels.contains($0) && seen.insert($0).inserted }
  }
}

enum TaskIsolation {
  /// Keep project-relative files that exist in the opened worktree. The prompt moves either way.
  static func handoff(files: [String], present: (String) -> Bool) -> (files: [String], dropped: [String]) {
    var kept: [String] = []
    var dropped: [String] = []
    for file in files {
      let path = file.trimmingCharacters(in: .whitespacesAndNewlines)
      if path.isEmpty || path.hasPrefix("/") || path.split(separator: "/").contains("..") || !present(path) {
        dropped.append(file)
      } else {
        kept.append(path)
      }
    }
    return (kept, dropped)
  }

  static func title(from draft: String) -> String {
    let raw = draft.split(whereSeparator: \.isNewline).first.map(String.init) ?? ""
    let cleaned = raw.unicodeScalars.filter { $0.value >= 32 }.map(String.init).joined()
    let trimmed = cleaned.trimmingCharacters(in: .whitespacesAndNewlines)
    if trimmed.isEmpty { return "Isolated task" }
    return String(trimmed.prefix(120))
  }
}

enum ChangeSummary {
  static func line(stat: String, status: String, diff: String, error: String) -> String? {
    let statLines = nonempty(stat)
    if let summary = statLines.last { return summary }
    let statusLines = nonempty(status)
    if statusLines.count > 1 { return "\(statusLines.count) changed files" }
    if let only = statusLines.first { return only }
    if !diff.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return "Uncommitted changes" }
    let issue = error.trimmingCharacters(in: .whitespacesAndNewlines)
    return issue.isEmpty ? nil : issue
  }

  private static func nonempty(_ text: String) -> [String] {
    text.split(whereSeparator: \.isNewline).map {
      $0.trimmingCharacters(in: .whitespaces)
    }.filter { !$0.isEmpty }
  }
}
