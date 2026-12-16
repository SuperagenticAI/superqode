import Foundation

struct SystemOneActivity {
  let tool: String
  let provider: String
  let model: String
  let mode: String
  let outcome: String
  let recommendation: String
  let telemetry: String
  let requestID: String
  let note: String

  init?(event: [String: Any]) {
    guard let data = event["data"] as? [String: Any],
      string(data, "event") == "systemone.decision",
      let payload = data["payload"] as? [String: Any]
    else { return nil }

    let evaluation = payload["evaluation"] as? [String: Any] ?? [:]
    let usage = evaluation["usage"] as? [String: Any] ?? [:]
    tool = string(payload, "tool", "Tool call")
    switch string(evaluation, "provider", string(payload, "provider")) {
    case "google": provider = "Google"
    case "openai": provider = "OpenAI"
    case "typesafe": provider = "TypeSafe"
    default: provider = string(payload, "provider")
    }
    model = string(evaluation, "requested_model", string(evaluation, "model", string(payload, "model")))
    mode = string(payload, "mode").capitalized

    let status = string(evaluation, "status")
    let httpStatus = evaluation["http_status"] as? Int
    let skipped = payload["skipped_client"] as? Bool == true
    if skipped {
      outcome = "Skipped"
    } else if status == "error" {
      outcome = "Check failed"
    } else if evaluation["replayed"] as? Bool == true || string(payload, "client") == "replay" {
      outcome = "Replay"
    } else if status == "success", let httpStatus {
      outcome = "HTTP \(httpStatus)"
    } else {
      outcome = status == "success" ? "Local result" : "No result"
    }

    let action = string(payload, "action")
    recommendation = status == "success" && ["allow", "ask", "deny"].contains(action)
      ? (mode == "Shadow" ? "Would \(action)" : action.capitalized) : ""
    telemetry = [
      (evaluation["latency_ms"] as? Int).map { "\($0) ms" },
      (evaluation["question_count"] as? Int).map { $0 == 1 ? "1 question" : "\($0) questions" },
      (usage["input_tokens"] as? Int).map { "\($0) input tokens" },
    ].compactMap { $0 }.joined(separator: " · ")
    requestID = string(evaluation, "request_id")
    note = skipped || status == "error" ? string(payload, "message") : ""
  }
}

/// One recent row per task lineage. Individual run records remain available to the engine.
func groupedRecentRuns(_ jobs: [[String: Any]]) -> [[String: Any]] {
  var seen = Set<String>()
  let recent = jobs.filter { $0["archived"] as? Bool != true }.sorted {
    let left = $0["updated"] as? Double ?? 0
    let right = $1["updated"] as? Double ?? 0
    return left == right ? string($0, "id") < string($1, "id") : left > right
  }.filter { row in
    let identity = string(row, "kind") == "task"
      ? string(row, "conversation_id", string(row, "id")) : string(row, "id")
    return seen.insert(identity).inserted
  }
  return recent.sorted {
    if ($0["pinned"] as? Bool == true) != ($1["pinned"] as? Bool == true) { return $0["pinned"] as? Bool == true }
    let left = $0["updated"] as? Double ?? 0
    let right = $1["updated"] as? Double ?? 0
    return left == right ? string($0, "id") < string($1, "id") : left > right
  }
}

/// Parse the supported runtime argument shapes without dropping command details.
private func activityObject(_ value: Any?) -> [String: Any] {
  if let object = value as? [String: Any] { return object }
  if let text = value as? String, text.utf8.count <= 64_000,
    let bytes = text.data(using: .utf8), let object = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any] { return object }
  return [:]
}

private func activityText(_ value: Any?) -> String {
  if let text = value as? String { return text }
  if let parts = value as? [String] { return parts.joined(separator: " ") }
  return ""
}

/// Shared by the live card and the recorded activity list.
func agentToolAction(_ tool: [String: Any]) -> String {
  var inputs = [tool]
  for key in ["rawInput", "raw_input", "arguments", "args", "input"] {
    let object = activityObject(tool[key])
    if !object.isEmpty {
      inputs.insert(object, at: 0)
      for nested in ["parameters", "arguments", "input"] {
        let parameters = activityObject(object[nested])
        if !parameters.isEmpty { inputs.insert(parameters, at: 0) }
      }
    }
  }
  func value(_ keys: [String]) -> String {
    for input in inputs {
      for key in keys {
        let text = activityText(input[key])
        if !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return text }
      }
    }
    return ""
  }
  let command = value(["command", "cmd", "command_line", "shell_command", "script", "argv"])
  if !command.isEmpty { return command }
  let title = value(["title", "tool_name", "name"])
  var path = value(["path", "file_path", "filePath", "target_file", "notebook_path"])
  if path.isEmpty, let locations = tool["locations"] as? [[String: Any]] {
    path = locations.map { string($0, "path") }.filter { !$0.isEmpty }.joined(separator: ", ")
  }
  if path.isEmpty {
    let patch = value(["patch", "patch_text", "diff"])
    path = patch.components(separatedBy: .newlines).compactMap { line -> String? in
      for prefix in ["*** Update File: ", "*** Add File: ", "*** Delete File: "] where line.hasPrefix(prefix) { return String(line.dropFirst(prefix.count)) }
      return nil
    }.joined(separator: ", ")
  }
  if !path.isEmpty { return (title.isEmpty ? "File" : title) + " · " + path }
  let query = value(["query", "pattern", "url"])
  if !query.isEmpty { return title.isEmpty ? query : title + " · " + query }
  if string(tool, "tool_name") == "web_search" {
    let metadataQuery = string(activityObject(tool["metadata"]), "query")
    if !metadataQuery.isEmpty { return title.isEmpty ? metadataQuery : title + " · " + metadataQuery }
  }
  return title
}

func webSearchVia(_ tool: [String: Any]) -> String {
  let provider = string(activityObject(tool["metadata"]), "provider")
  guard string(tool, "tool_name") == "web_search", !provider.isEmpty else { return "" }
  return " · via " + webSearchProviderLabel(provider)
}

func agentActivityTitle(_ name: String, _ payload: [String: Any]) -> String {
  if name == "tool_call" || name == "tool_result" {
    let fallback = name == "tool_call" ? "Tool call" : "Tool result"
    return toolResultTitle(payload, fallback: fallback)
  }
  let cleaned = name.replacingOccurrences(of: "_", with: " ").capitalized
  return cleaned.isEmpty ? "Event" : cleaned
}

/// Collapsed Agent activity names the latest web search, including Exa or Parallel.
func latestWebSearchActivity(_ events: [[String: Any]]) -> String {
  for event in events.reversed() {
    let data = event["data"] as? [String: Any] ?? [:]
    let name = string(data, "event", string(event, "type"))
    guard name == "tool_call" || name == "tool_result" else { continue }
    let payload = data["payload"] as? [String: Any] ?? data
    guard string(payload, "tool_name") == "web_search" else { continue }
    let title = toolResultTitle(payload, fallback: "web_search")
    let action = agentToolAction(payload)
    let prefix = "web_search · "
    if action.hasPrefix(prefix) {
      let query = String(action.dropFirst(prefix.count))
      if !query.isEmpty && !title.contains(query) { return title + " · " + query }
    }
    return title
  }
  return ""
}

/// Keep one pending action, including sparse updates, and label finished work accurately.
func currentAgentActivity(_ events: [[String: Any]]) -> String {
  var pending: [String: [String: Any]] = [:]
  var order: [String: Int] = [:]
  var fallback = ""
  let terminal = ["completed", "failed", "cancelled", "canceled", "error", "done", "success", "succeeded", "interrupted"]
  let starts = ["tool_call", "tool_start", "tool.requested", "tool.started", "tool.start", "tool_execution_start"]
  let updates = ["tool_update", "tool_call_update", "tool.updated", "tool.update", "tool_execution_update"]
  let ends = ["tool_result", "tool_end", "tool.completed", "tool.result", "tool.end", "tool_execution_end"]
  for (index, event) in events.enumerated() {
    let data = event["data"] as? [String: Any] ?? [:]
    let name = string(data, "event", string(event, "type"))
    if ["thinking", "reasoning", "model.thinking", "model.reasoning"].contains(name) {
      fallback = "Thinking…"
    }
    if ["delta", "model_delta", "message.delta", "message", "answer"].contains(name) { fallback = "" }
    guard (starts + updates + ends).contains(name) else { continue }
    let payload = data["payload"] as? [String: Any] ?? data
    let id = string(payload, "toolCallId", string(payload, "tool_call_id", string(payload, "call_id", string(payload, "id", string(payload, "tool_name", "anonymous")))))
    let status = string(payload, "status").lowercased()
    var merged = pending[id] ?? [:]
    for (key, value) in payload where !(value is NSNull) {
      if let value = value as? String, value.isEmpty { continue }
      if let value = value as? [String: Any] {
        if value.isEmpty { continue }
        var nested = activityObject(merged[key])
        for (name, entry) in value where !(entry is NSNull) { nested[name] = entry }
        merged[key] = nested
      } else { merged[key] = value }
    }
    // Some canonical adapters call every sparse update tool.completed.
    let finished = terminal.contains(status) || (ends.contains(name) && (name != "tool.completed" || status.isEmpty))
    if finished {
      pending.removeValue(forKey: id); order.removeValue(forKey: id)
      let action = agentToolAction(merged)
      let failed = ["failed", "error"].contains(status) || payload["success"] as? Bool == false
      let via = webSearchVia(merged)
      if !action.isEmpty { fallback = (failed ? "Failed · " : ["cancelled", "canceled", "interrupted"].contains(status) ? "Stopped · " : "Finished · ") + action + via }
    } else {
      pending[id] = merged
      if order[id] == nil { order[id] = index }
    }
  }
  guard let id = order.max(by: { $0.value < $1.value })?.key, let tool = pending[id] else { return fallback }
  let action = agentToolAction(tool)
  return action + webSearchVia(tool)
}

/// Tool calls stay in the activity list. Thinking notes are counted, not dumped as raw JSON.
func presentedActivityEvents(_ events: [[String: Any]]) -> (rows: [[String: Any]], thinking: Int, toolCalls: Int) {
  let hidden = ["thinking", "reasoning", "model.thinking", "model.reasoning"]
  var rows: [[String: Any]] = []
  var thinking = 0
  var toolCalls = 0
  for event in events {
    let data = event["data"] as? [String: Any] ?? [:]
    let name = string(data, "event", string(event, "type"))
    if hidden.contains(name) {
      let folded = data["folded_count"] as? Int ?? 1
      thinking += max(1, folded)
      continue
    }
    if name == "tool_call" { toolCalls += 1 }
    rows.append(event)
  }
  return (rows, thinking, toolCalls)
}

/// Events kept after a long vendor-CLI stream is folded for the transcript.
struct RetainedRunEvents {
  var events: [[String: Any]]
  var omitted: Int
  var replyTruncated: Bool
}

/// Fold a token-by-token CLI stream so the reply survives the live event cap.
///
/// Grok CLI writes one `model_delta` per fragment. Thinking notes land between
/// those fragments. The transcript used to keep the last 1,200 raw events,
/// which starts a long reply in the middle of a sentence. Reply fragments
/// that are only separated by thinking or usage fold into one event. Tool
/// calls, errors, and approvals still break the reply. Past `limit`, the
/// oldest thinking notes and usage ledgers go first. Reply text is dropped
/// only when it alone exceeds the cap, and then `replyTruncated` is set.
func retainRunEvents(_ events: [[String: Any]], limit: Int = 1200) -> RetainedRunEvents {
  let folded = foldRunEvents(events)
  guard folded.count > limit else {
    return RetainedRunEvents(events: folded, omitted: 0, replyTruncated: false)
  }
  let overflow = folded.count - limit
  var omitted = 0
  var kept: [[String: Any]] = []
  kept.reserveCapacity(limit)
  for event in folded {
    if omitted < overflow, isDisposableRunEvent(event) {
      omitted += 1
      continue
    }
    kept.append(event)
  }
  var replyTruncated = false
  if kept.count > limit {
    let extra = kept.count - limit
    kept.removeFirst(extra)
    omitted += extra
    replyTruncated = true
  }
  return RetainedRunEvents(events: kept, omitted: omitted, replyTruncated: replyTruncated)
}

private func foldRunEvents(_ events: [[String: Any]]) -> [[String: Any]] {
  var result: [[String: Any]] = []
  var reply: [[String: Any]] = []
  var thinking: [[String: Any]] = []
  var usage: [String: Any]?
  func flush() {
    if !reply.isEmpty {
      let text = reply.map(runEventText).joined()
      if !text.isEmpty {
        var event = reply[reply.count - 1]
        var data = event["data"] as? [String: Any] ?? [:]
        var payload = data["payload"] as? [String: Any] ?? [:]
        payload["text"] = text
        data["payload"] = payload
        data["event"] = string(reply[0]["data"] as? [String: Any] ?? [:], "event", "model_delta")
        event["data"] = data
        result.append(event)
      }
      reply = []
    }
    if !thinking.isEmpty {
      var event = thinking[thinking.count - 1]
      var data = event["data"] as? [String: Any] ?? [:]
      if thinking.count > 1 { data["folded_count"] = thinking.count }
      event["data"] = data
      result.append(event)
      thinking = []
    }
    if let held = usage {
      result.append(held)
      usage = nil
    }
  }
  for event in events {
    switch runEventKind(event) {
    case "reply":
      reply.append(event)
    case "thinking":
      thinking.append(event)
    case "turn_usage":
      usage = event
    default:
      flush()
      result.append(event)
    }
  }
  flush()
  return result
}

private func runEventKind(_ event: [String: Any]) -> String {
  guard string(event, "type") == "harness_event" else { return "" }
  let name = string(event["data"] as? [String: Any] ?? [:], "event")
  if ["delta", "model_delta", "message.delta"].contains(name) { return "reply" }
  if ["thinking", "reasoning", "model.thinking", "model.reasoning"].contains(name) { return "thinking" }
  if name == "turn_usage" { return "turn_usage" }
  return ""
}

private func runEventText(_ event: [String: Any]) -> String {
  let payload = (event["data"] as? [String: Any])?["payload"] as? [String: Any] ?? [:]
  return string(payload, "text", string(payload, "content"))
}

private func isDisposableRunEvent(_ event: [String: Any]) -> Bool {
  let kind = runEventKind(event)
  return kind == "thinking" || kind == "turn_usage"
}
