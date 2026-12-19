import Foundation
import SwiftUI

struct MCPInspectionUpdate: Decodable {
  struct Report: Decodable {
    let protocolVersion: String
    let tools: [String]
    let prompts: [String]
    let resources: [String]
    let checks: [String]
    let warnings: [String]
  }
  let state: String
  let taskID: String
  let message: String
  let report: Report?
}

enum MCPInspection {
  static func configuration(_ helper: URL) throws -> String {
    let config = ["mcpServers": ["superqode-inspector": [
      "command": helper.path, "args": ["--serve"]
    ]]]
    let data = try JSONSerialization.data(withJSONObject: config, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
    return String(decoding: data, as: UTF8.self)
  }

  static func run(_ helper: URL, receive: @MainActor (MCPInspectionUpdate) -> Void) async throws {
    let child = Process()
    let pipe = Pipe()
    child.executableURL = helper
    child.arguments = ["--audit"]
    child.standardInput = FileHandle.nullDevice
    child.standardOutput = pipe
    child.standardError = FileHandle.nullDevice
    child.environment = [:]
    child.currentDirectoryURL = URL(fileURLWithPath: "/")
    try Task.checkCancellation()
    try child.run()
    let stop = { @Sendable in
      if child.isRunning { child.terminate() }
      DispatchQueue.global().asyncAfter(deadline: .now() + 2) {
        if child.isRunning { kill(child.processIdentifier, SIGKILL) }
      }
    }
    try await withTaskCancellationHandler {
      let deadline = DispatchWorkItem(block: stop)
      DispatchQueue.global().asyncAfter(deadline: .now() + 45, execute: deadline)
      defer { deadline.cancel() }
      do {
        var taskID: String?
        var final: MCPInspectionUpdate?
        for try await line in pipe.fileHandleForReading.bytes.lines {
          try Task.checkCancellation()
          guard line.utf8.count <= 1 << 20, final == nil else { throw HostedMCP.Failure.invalid }
          let update = try JSONDecoder().decode(MCPInspectionUpdate.self, from: Data(line.utf8))
          guard !update.taskID.isEmpty, taskID == nil || taskID == update.taskID else {
            throw HostedMCP.Failure.invalid
          }
          taskID = update.taskID
          if update.state == "completed", update.report != nil {
            final = update
          } else if update.state == "working" {
            await receive(update)
          } else {
            throw HostedMCP.Failure.invalid
          }
        }
        child.waitUntilExit()
        try Task.checkCancellation()
        if child.terminationStatus == 75 { throw HostedMCP.Failure.http(429) }
        guard child.terminationStatus == 0, let final else { throw HostedMCP.Failure.helperFailed }
        await receive(final)
      } catch {
        stop()
        throw error
      }
    } onCancel: { stop() }
  }
}

struct MCPInspectionView: View {
  let helper: URL
  @State private var job: Task<Void, Never>?
  @State private var update: MCPInspectionUpdate?
  @State private var error = ""
  @State private var copied = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Label("MCP inspection", systemImage: "checklist").font(.headline)
        Spacer()
        Button(copied == "config" ? "Config copied" : "Copy stdio config") {
          if let config = try? MCPInspection.configuration(helper) { copy(config, id: "config") }
        }
        if let job {
          ProgressView().controlSize(.small)
          Button("Cancel") { job.cancel() }
        } else {
          Button("Run inspection") { start() }.buttonStyle(.borderedProminent)
        }
      }
      Text("Run a local MCP task against the public SuperQode service. Reads the catalog, prompts and resources. No project files or model calls.")
        .font(.callout).foregroundStyle(.secondary)
      if let update {
        HStack {
          Text("Task " + update.taskID).font(.caption.monospaced()).textSelection(.enabled)
          Spacer()
          if update.report != nil {
            Button(copied == "report" ? "Report copied" : "Copy report") {
              copy(update.message, id: "report")
            }
          }
        }
        Text(update.message).font(.callout).textSelection(.enabled)
        if let report = update.report {
          DisclosureGroup("Catalog details") {
            VStack(alignment: .leading, spacing: 6) {
              Text("Tools").bold()
              Text(report.tools.joined(separator: ", "))
              Text("Prompts").bold()
              Text(report.prompts.joined(separator: ", "))
              Text("Resources").bold()
              Text(report.resources.joined(separator: "\n"))
            }
            .frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
          }
        }
      }
      if !error.isEmpty { Text(error).foregroundStyle(.orange) }
    }
    .padding(18)
    .background(.quaternary.opacity(0.25), in: RoundedRectangle(cornerRadius: 14))
    .onDisappear { job?.cancel() }
  }

  private func copy(_ value: String, id: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(value, forType: .string)
    copied = id
  }

  @MainActor private func start() {
    guard job == nil else { return }
    error = ""
    update = nil
    copied = ""
    job = Task {
      defer { job = nil }
      do {
        try await MCPInspection.run(helper) { update = $0 }
      } catch let failure {
        update = nil
        error = Task.isCancelled ? "Inspection cancelled." : failure.localizedDescription
      }
    }
  }
}
