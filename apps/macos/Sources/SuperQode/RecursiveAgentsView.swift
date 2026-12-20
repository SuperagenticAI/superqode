import AppKit
import SwiftUI

/// Advanced only. Local AI and the new-thread grid do not offer these choices.
struct RecursiveAgentsView: View {
  @EnvironmentObject var app: Workspace
  @State private var overview: [String: Any] = [:]
  @State private var failure = ""
  @State private var busy = false
  @State private var progress = ""

  @State private var settings: [String: Any] = [:]
  @State private var expanded = false
  private var environment: String { string(settings, "sandbox") }
  private var needsMonty: Bool { environment == "monty" && overview["monty_installed"] as? Bool != true }
  private var needsDocker: Bool { environment == "docker" && overview["docker_available"] as? Bool != true }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 20) {
        PageTitle(eyebrow: "Recursive agents", title: "RLM",
          subtitle: "Give one model a task. It can inspect large inputs in Python, ask child agents focused questions and combine their answers.")
        if app.projectID.isEmpty {
          Text("Open a project to choose a model and set limits.")
        } else if !settings.isEmpty {
          VStack(alignment: .leading, spacing: 12) {
            HStack {
              Label("Project settings", systemImage: "slider.horizontal.3").font(.headline)
              Spacer()
              Button("Edit settings…") { app.openConnections("configure:rlm") }
            }
            LabeledContent("Run Python", value: environment == "docker" ? "Docker" : environment == "monty" ? "Monty · read-only" : "On this Mac")
            Text(string(settings, "warning")).font(.callout).foregroundStyle(.secondary)
            if environment != "monty" {
              LabeledContent("Child agents", value: shown(settings, "max_depth") == "0" ? "Off" : "Up to \(shown(settings, "max_children")) · depth \(shown(settings, "max_depth"))")
            }
            LabeledContent("Shared model calls", value: shown(settings, "max_calls") == "0" ? "Unlimited" : shown(settings, "max_calls"))
            if needsDocker {
              Text(string(overview, "docker_detail", "Start Docker Desktop, then refresh.")).foregroundStyle(.orange)
              Button("Refresh") { Task { await load() } }
            } else if needsMonty {
              Button("Install Monty") { Task { await installMonty() } }.disabled(busy || !app.connected)
              if !progress.isEmpty { Text(progress).font(.caption) }
            } else {
              Button("Choose a model and start") { start("rlm") }.buttonStyle(BrandButtonStyle())
              Text("Cloud models receive the inputs you send. The execution setting applies to Python, not the model.").font(.caption).foregroundStyle(.secondary)
            }
          }.padding(18).brandSurface()
          VStack(alignment: .leading, spacing: 10) {
            Label("Try a first task", systemImage: "text.bubble").font(.headline)
            let example = environment == "monty" || shown(settings, "max_depth") == "0"
              ? "Trace how this project handles a failed request. Cite files and functions. Leave the files unchanged."
              : "Trace how requests flow through this project. Ask a child agent to check the tests independently. Summarize the gaps with file references. Leave the files unchanged."
            Text(example).textSelection(.enabled)
            Button("Copy task") { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(example, forType: .string) }
            Text("After sending, open Agents in the workspace to see child tasks and results.").font(.caption).foregroundStyle(.secondary)
          }.padding(18).brandSurface()
          DisclosureGroup("External agents (A2A) · \(settings["a2a"] as? Bool == true ? "On" : "Off")", isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 10) {
              Text("Child agents already work within RLM. Enable Agent2Agent only to share tasks with a separate agent server. Hosted peers can incur charges.")
              Button("Configure external agents…") { app.openConnections("configure:rlm-routing") }
            }.padding(.top, 8)
          }.padding(16).brandSurface()
        } else if failure.isEmpty { ProgressView("Reading project settings…") }
        if !failure.isEmpty {
          Text(failure).foregroundStyle(.orange).textSelection(.enabled)
          Button("Retry") { Task { await load() } }
        }
      }.padding(28).frame(maxWidth: 760, alignment: .leading)
    }.task(id: app.harnessRow("rlm").map { string($0, "digest") } ?? "") { await load() }
  }

  private func load() async {
    guard !app.projectID.isEmpty else { return }
    settings = [:]
    do {
      let data = try await app.engine.call("rlm.inspect", [
        "project": app.projectID, "harness": "rlm", "defaults_only": true
      ]) as? [String: Any] ?? [:]
      if string(data, "sandbox") != "host" {
        overview = try await app.engine.call("rlm.overview") as? [String: Any] ?? [:]
      }
      try Task.checkCancellation()
      settings = data
      failure = ""
    } catch { if !Task.isCancelled { failure = error.localizedDescription } }
  }

  private func installMonty() async {
    busy = true
    progress = "Installing Monty…"
    defer { busy = false }
    do {
      let started = try await app.engine.call("rlm.monty.install") as? [String: Any] ?? [:]
      if string(started, "status") == "completed" {
        progress = ""
        await load()
        return
      }
      let id = string(started, "id")
      guard !id.isEmpty else { throw EngineError(message: "Could not start the Monty install.") }
      for _ in 0..<600 {
        try await Task.sleep(for: .seconds(1))
        guard !Task.isCancelled else { return }
        let status = try await app.engine.call("rlm.monty.status", ["id": id]) as? [String: Any] ?? [:]
        if !string(status, "progress").isEmpty { progress = string(status, "progress") }
        let state = string(status, "status")
        if state == "completed" {
          progress = ""
          await load()
          return
        }
        if state == "failed" {
          failure = string(status, "error", "Monty did not finish installing.")
          progress = ""
          return
        }
      }
      failure = "Monty is still installing. Press Install Monty again in a moment."
    } catch {
      failure = error.localizedDescription
      progress = ""
    }
  }

  private func start(_ id: String) {
    app.chooseHarness(id, restoreRemembered: false)
    app.interactionMode = "code"
    app.section = "Workspace"
    app.openConnections("menu:models")
  }

}

/// Child agents for an RLM or DeepSeek thread. Hidden for every other harness.
struct AgentsInspector: View {
  @EnvironmentObject var app: Workspace
  @State private var snapshot: [String: Any] = [:]
  @State private var failure = ""
  @State private var goal = ""
  @State private var followUp = ""
  @State private var busy = false

  private var deepSeek: Bool {
    ["deepseek-harness", "dsh", "deepseek"].contains(app.harness)
  }
  private var sessionID: String {
    RecursiveAgentTranscript.session(app.detail, events: app.events)
  }
  private var readOnly: Bool { snapshot["read_only"] as? Bool == true }
  private var running: Bool { snapshot["worker_running"] as? Bool == true }
  private var children: [[String: Any]] {
    deepSeek ? RecursiveAgentTranscript.children(app.events) : snapshot["children"] as? [[String: Any]] ?? []
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 14) {
        if deepSeek {
          Text("DeepSeek runs its own child agents. This list shows when one starts and when it finishes.")
            .font(.callout).foregroundStyle(.secondary)
        } else {
          HStack {
            Text(boundaryLine).font(.headline)
            Spacer()
            Text(running ? "Connected" : sessionID.isEmpty ? "No session" : "Offline")
              .foregroundStyle(running ? Color.green : Color.secondary)
          }
          if !string(snapshot, "model").isEmpty {
            Text(string(snapshot, "model")).font(.callout).textSelection(.enabled)
          }
          if let tools = snapshot["tools"] as? [String], !tools.isEmpty {
            Text(tools.contains("ipython") ? "Adaptive Python · ipython + wait" : tools.joined(separator: " + "))
              .font(.caption.monospaced())
          }
          if !string(snapshot, "warning").isEmpty {
            Text(string(snapshot, "warning")).font(.caption).foregroundStyle(.secondary)
          }
          if string(snapshot, "sandbox") != "monty" && !snapshot.isEmpty {
            Text("Depth \(shown(snapshot, "max_depth")) · children \(shown(snapshot, "max_children")) · parallel \(shown(snapshot, "max_parallel")). A2A is \(snapshot["a2a"] as? Bool == true ? "on" : "off").")
              .font(.caption.monospaced()).foregroundStyle(.secondary)
          }
          if let family = snapshot["family"] as? [String: Any], !family.isEmpty {
            let limit = shown(snapshot, "max_calls")
            let count = shown(family, "calls")
            LabeledContent("Shared calls", value: limit == "0" ? count : "\(count) of \(limit)")
            if let cap = Double(limit), cap > 0 {
              ProgressView(value: min(Double(count) ?? 0, cap), total: cap)
              if count == limit {
                Text("Call limit reached. Start a new session for more work.").font(.caption).foregroundStyle(.orange)
              }
            }
            Text("\(shown(family, "tokens")) reported tokens across the session" + (shown(family, "unknown_tokens") == "0" ? "" : " · partial usage"))
              .font(.caption).foregroundStyle(.secondary)
          }
          let usage = snapshot["usage"] as? [String: Any] ?? [:]
          Text("\(shown(usage, "children")) child agents · \(shown(usage, "total_tokens")) child tokens")
            .font(.caption).foregroundStyle(.secondary)
          if readOnly {
            Text("Controls are disabled for read-only sessions.")
              .font(.callout).foregroundStyle(.secondary)
          } else if !running {
            Text("Controls become available when this conversation has a running worker.")
              .font(.caption).foregroundStyle(.secondary)
          } else {
            Text("A follow-up waits until the current turn finishes.")
              .font(.caption).foregroundStyle(.secondary)
          }
        }
        if children.isEmpty {
          Text(deepSeek ? "No DeepSeek child agent has reported in yet." : "No child agents are recorded for this thread yet.")
            .foregroundStyle(.secondary)
        }
        ForEach(children, id: \.projectRowID) { child in
          VStack(alignment: .leading, spacing: 6) {
            Text(string(child, "id")).font(.system(.body, design: .monospaced))
            Text(string(child, "status")).font(.caption).foregroundStyle(.secondary)
            if !string(child, "prompt").isEmpty { Text(string(child, "prompt")).font(.callout) }
            if !string(child, "result").isEmpty {
              DisclosureGroup("Result preview") {
                Text(string(child, "result")).font(.callout).textSelection(.enabled)
              }
            }
            if !string(child, "error").isEmpty {
              Text(string(child, "error")).font(.caption).foregroundStyle(.orange)
            }
            if !deepSeek, !readOnly, running {
              let messageEmpty = followUp.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
              HStack {
                Button("Steer") {
                  let id = string(child, "id")
                  Task { await send("steer", agent: id) }
                }.disabled(busy || messageEmpty)
                Button("Follow up") {
                  let id = string(child, "id")
                  Task { await send("send", agent: id) }
                }.disabled(busy || messageEmpty)
                Button("Cancel") {
                  let id = string(child, "id")
                  Task { await cancel(id) }
                }.disabled(busy)
              }
            }
          }.padding(12).brandSurface()
        }
        if !deepSeek, !readOnly, running {
          TextField("Message for steer or follow-up", text: $followUp).textFieldStyle(.roundedBorder)
          TextField("Goal. Leave empty to turn it off.", text: $goal).textFieldStyle(.roundedBorder)
          HStack {
            Button("Save goal") {
              let text = goal.trimmingCharacters(in: .whitespacesAndNewlines)
              Task { await run("goal", argument: text.isEmpty ? "off" : text) }
            }
            Button("Autonomous on") { Task { await run("autonomous", argument: "on") } }
            Button("Autonomous off") { Task { await run("autonomous", argument: "off") } }
          }.disabled(busy)
          Text("Autonomous gates stay off until you turn them on. The change waits until the current turn finishes.")
            .font(.caption).foregroundStyle(.secondary)
        }
        if !deepSeek {
          Button("Refresh") { Task { await reload() } }.disabled(busy || app.projectID.isEmpty)
        }
        if !failure.isEmpty { Text(failure).foregroundStyle(.orange).textSelection(.enabled) }
      }.padding(16)
    }
    .task(id: app.projectID + "\n" + app.harness + "\n" + app.selectedJob + "\n" + sessionID) {
      snapshot = [:]
      failure = ""
      goal = ""
      followUp = ""
      guard !deepSeek else { return }
      repeat {
        await reload()
        if sessionID.isEmpty || (!running && !app.busy) || !failure.isEmpty { return }
        do { try await Task.sleep(for: .seconds(3)) } catch { return }
      } while !Task.isCancelled
    }
  }

  private var boundaryLine: String {
    switch string(snapshot, "sandbox") {
    case "docker", "rlm-docker": "In Docker"
    case "monty", "rlm-monty": "With Monty"
    case "host": "On this Mac"
    default: "RLM"
    }
  }

  private func reload() async {
    guard !deepSeek, !app.projectID.isEmpty else { return }
    do {
      let id = sessionID
      let fresh = try await app.engine.call("rlm.inspect", [
        "project": app.projectID, "harness": app.harness, "session_id": id,
      ]) as? [String: Any] ?? [:]
      guard !Task.isCancelled, id == sessionID else { return }
      snapshot = fresh
      failure = ""
    } catch {
      guard !Task.isCancelled else { return }
      snapshot = [:]
      failure = error.localizedDescription
    }
  }

  private func send(_ command: String, agent: String) async {
    let message = followUp.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !agent.isEmpty, !message.isEmpty else {
      failure = "Choose a child and write a message first."
      return
    }
    await run(command, agent: agent, message: message)
  }

  private func cancel(_ id: String) async {
    await run("cancel", agent: id)
  }

  private func run(_ command: String, argument: String = "", agent: String = "", message: String = "") async {
    busy = true
    defer { busy = false }
    guard !sessionID.isEmpty, sessionID == string(snapshot, "session_id") else { return }
    var params: [String: Any] = [
      "session_id": sessionID,
      "project": app.projectID, "harness": app.harness, "command": command,
    ]
    if !argument.isEmpty { params["argument"] = argument }
    if !agent.isEmpty { params["agent"] = agent }
    if !message.isEmpty { params["message"] = message }
    do {
      _ = try await app.engine.call("rlm.command", params)
      failure = ""
      app.notice = "Sent to the running RLM worker. It applies when the current turn can take it."
      await reload()
    } catch {
      failure = error.localizedDescription
    }
  }
}

enum RecursiveAgentTranscript {
  static func session(_ detail: [String: Any], events: [[String: Any]]) -> String {
    if let result = detail["result"] as? [String: Any], result["rlm_continuity"] as? Bool == true {
      return string(result, "session_id")
    }
    for event in events.reversed() where string(event, "type") == "harness_event" {
      guard let data = event["data"] as? [String: Any], string(data, "event") == "rlm.session",
        let payload = data["payload"] as? [String: Any] else { continue }
      return string(payload, "session_id")
    }
    return ""
  }

  static func children(_ events: [[String: Any]]) -> [[String: Any]] {
    var rows: [String: [String: Any]] = [:]
    for event in events where string(event, "type") == "harness_event" {
      let data = event["data"] as? [String: Any] ?? [:]
      guard string(data, "event") == "subagent" else { continue }
      let payload = data["payload"] as? [String: Any] ?? data
      let id = string(payload, "child_session_id", string(payload, "childSessionId"))
      guard !id.isEmpty else { continue }
      let phase = string(payload, "phase")
      let previous = rows[id] ?? [:]
      let parent = string(payload, "parent_session_id", string(previous, "parent_id"))
      rows[id] = [
        "id": id,
        "status": phase == "finished" ? "finished" : "started",
        "prompt": "",
        "error": "",
        "parent_id": parent,
      ]
    }
    return Array(rows.values)
  }
}

private func shown(_ row: [String: Any], _ key: String) -> String {
  switch row[key] {
  case let value as Int: return String(value)
  case let value as Double: return String(Int(value))
  case let value as NSNumber: return String(value.intValue)
  default: return "0"
  }
}
