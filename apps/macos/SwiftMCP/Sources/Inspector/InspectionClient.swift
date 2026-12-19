import Foundation
import MCP

extension Inspection {
    public struct Update: Codable, Sendable {
        public let state: String
        public let taskID: String
        public let message: String
        public let report: Report?
    }

    public static func run(endpoint: URL = endpoint,
                           receive: @escaping @Sendable (Update) -> Void) async throws {
        let service = try await server(endpoint: endpoint)
        let (local, remote) = InMemoryTransport.makePair()
        try await service.start(transport: remote)
        let client = Client(name: "superqode-mac", version: "1", capabilities: [.ui],
                            configuration: [.tasks(augmentation: .whenSupported)])
        do {
            _ = try await client.connect(transport: local)
            // Verify the packaged skill before using this server's inspection workflow.
            let skills = try await client.listSkills().skills
            guard let entry = skills.first(where: { $0.name == "inspect-superqode" }) else {
                throw Inspector.Failure.invalidCatalog
            }
            let skill = try await client.loadSkill(entry)
            guard skill.content == guide else { throw Inspector.Failure.invalidCatalog }
            _ = try await client.listTools()
            guard case .task(let handle) = try await client.submitToolCall(name: toolName)
            else { throw Inspector.Failure.invalidCatalog }
            receive(Update(state: "working", taskID: handle.id, message: "Inspection skill verified", report: nil))
            await client.addNotificationHandler(for: TaskUpdatedNotification.self) { update in
                guard update.params.taskID == handle.id, update.params.status == .working,
                      let text = update.params.statusMessage else { return }
                receive(Update(state: "working", taskID: handle.id, message: text, report: nil))
            }
            let stream = try await client.listen(for: .init(taskIDs: [handle.id]))
            do {
                try Task.checkCancellation()
                let result = try await handle.result()
                try Task.checkCancellation()
                if result.isError, result.content.first?.textValue == retryMessage { throw Failure.rateLimited }
                guard !result.isError, let value = result.structuredContent else {
                    throw Inspector.Failure.invalidCatalog
                }
                let report = try JSONDecoder().decode(Report.self, from: JSONEncoder().encode(value))
                let saved = try await client.readResource(uri: latestURI)
                guard case .text(let text) = saved.contents.first?.body,
                      try JSONDecoder().decode(Report.self, from: Data(text.utf8)).summary == report.summary
                else { throw Inspector.Failure.invalidCatalog }
                await stream.cancel()
                await client.disconnect()
                await service.stop()
                receive(Update(state: "completed", taskID: handle.id, message: report.summary, report: report))
            } catch {
                if Task.isCancelled { try? await handle.cancel() }
                await stream.cancel()
                throw error
            }
        } catch {
            await client.disconnect()
            await service.stop()
            throw error
        }
    }
}
