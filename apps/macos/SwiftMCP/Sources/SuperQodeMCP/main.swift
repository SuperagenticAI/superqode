import Foundation
import Inspector
import MCP

do {
    switch Array(CommandLine.arguments.dropFirst()) {
    case ["--runs"]:
        let server = await HarnessTasks.server()
        try await server.start(transport: StdioTransport())
        try await server.waitUntilFinished()
    case ["--serve"]:
        let server = try await Inspection.server()
        try await server.start(transport: StdioTransport())
        try await server.waitUntilFinished()
    case ["--audit"]:
        let job = Task {
            try await Inspection.run { update in
                if let data = try? JSONEncoder().encode(update) {
                    try? FileHandle.standardOutput.write(contentsOf: data + Data([10]))
                }
            }
        }
        // Propagate cancellation to the SDK task before closing the local transport.
        signal(SIGTERM, SIG_IGN)
        signal(SIGINT, SIG_IGN)
        let signals = [SIGTERM, SIGINT].map { number in
            let source = DispatchSource.makeSignalSource(signal: number, queue: .global())
            source.setEventHandler { @Sendable in job.cancel() }
            source.resume()
            return source
        }
        defer { signals.forEach { $0.cancel() } }
        try await job.value
    case []:
        var input = Data()
        while let chunk = try FileHandle.standardInput.read(upToCount: 8192), !chunk.isEmpty {
            input.append(chunk)
            guard input.count <= 65536 else { throw Inspector.Failure.invalidRequest }
        }
        let data = try await Inspector.run(request: input, endpoint: Inspection.endpoint)
        try FileHandle.standardOutput.write(contentsOf: data)
    default:
        throw Inspector.Failure.invalidRequest
    }
} catch Inspection.Failure.rateLimited {
    FileHandle.standardError.write(Data((Inspection.retryMessage + "\n").utf8))
    exit(75)
} catch MCPError.transportError(let status as HTTPStatusError) where status.statusCode == 429 {
    exit(75)
} catch is Inspector.Failure {
    exit(65)
} catch is CancellationError {
    exit(130)
} catch {
    FileHandle.standardError.write(Data("MCP operation failed (\(type(of: error))).\n".utf8))
    exit(1)
}
