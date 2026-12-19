import XCTest
@testable import SuperQode

final class HostedMCPTests: XCTestCase {
  private func fallback() -> HostedMCP {
    let config = URLSessionConfiguration.ephemeral
    config.protocolClasses = [HostedFixture.self]
    return HostedMCP(helper: nil, session: URLSession(configuration: config))
  }

  func testLegacyCatalogAndToolError() async throws {
    let client = fallback()
    let catalog = try await client.catalog()
    XCTAssertEqual(catalog.protocolVersion, "2026-07-28")
    XCTAssertEqual(catalog.tools.map(\.title), ["first", "Second"])
    let response = try await client.codeMode("invalid")
    XCTAssertTrue(response.isError)
    XCTAssertTrue(response.output.contains("blocked"))
  }

  func testHelperContractAndExtensionDeclarations() async throws {
    let fixture = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: fixture) }
    let script = #"""
    #!/bin/sh
    set -eu
    test "$#" -eq 0
    body=$(/bin/cat)
    case "$body" in
      *'"operation":"catalog"'*)
        echo '{"protocolVersion":"2026-07-28","serverVersion":"fixture","tools":[{"name":"code_mode"}],"advertisedExtensions":["io.modelcontextprotocol/events","io.modelcontextprotocol/ui"]}' ;;
      *'"operation":"code_mode"'*)
        echo '{"content":[{"type":"text","text":"42"}],"structuredContent":{"result":42}}' ;;
      *) exit 65 ;;
    esac
    """#
    try Data(script.utf8).write(to: fixture)
    try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: fixture.path)
    let client = HostedMCP(helper: fixture)
    let catalog = try await client.catalog()
    XCTAssertEqual(catalog.advertisedExtensions?.count, 2)
    XCTAssertEqual(catalog.tools.map(\.name), ["code_mode"])
    let reply = try await client.codeMode("6 * 7")
    XCTAssertFalse(reply.isError)
    XCTAssertTrue(reply.output.contains("structuredContent"))
  }

  func testNoReplayAfterHelperFailure() async throws {
    var client = fallback()
    client.helper = URL(fileURLWithPath: "/usr/bin/false")
    do {
      _ = try await client.codeMode("invalid")
      XCTFail("Unexpected fallback after failure")
    } catch {}
  }

  func testOversizedQueryNeverLaunches() async throws {
    do {
      _ = try await fallback().codeMode(String(repeating: "é", count: 4097))
      XCTFail("Expected UTF-8 size limit")
    } catch HostedMCP.Failure.limit {}
  }
}

private final class HostedFixture: URLProtocol {
  override class func canInit(with request: URLRequest) -> Bool { true }
  override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
  override func stopLoading() {}
  override func startLoading() {
    do {
      XCTAssertEqual(request.url, HostedMCP.endpoint)
      let stream = try XCTUnwrap(request.httpBodyStream)
      stream.open()
      defer { stream.close() }
      let envelope = try XCTUnwrap(try JSONSerialization.jsonObject(with: stream) as? [String: Any])
      let params = try XCTUnwrap(envelope["params"] as? [String: Any])
      let meta = try XCTUnwrap(params["_meta"] as? [String: Any])
      XCTAssertEqual(meta["io.modelcontextprotocol/protocolVersion"] as? String, "2026-07-28")
      let method = try XCTUnwrap(envelope["method"] as? String)
      XCTAssertEqual(request.value(forHTTPHeaderField: "Mcp-Method"), method)
      var result: [String: Any]
      switch method {
      case "server/discover": result = ["supportedVersions": ["future", "2026-07-28"]]
      case "tools/list":
        result = params["cursor"] == nil
          ? ["tools": [["name": "first"]], "nextCursor": "next"]
          : ["tools": [["name": "second", "title": "Second"]]]
      default:
        XCTAssertEqual(request.value(forHTTPHeaderField: "Mcp-Name"), "code_mode")
        result = ["isError": true, "content": [["type": "text", "text": "blocked"]]]
      }
      let data = try JSONSerialization.data(withJSONObject:
        ["jsonrpc": "2.0", "id": try XCTUnwrap(envelope["id"]), "result": result])
      client?.urlProtocol(self, didReceive: HTTPURLResponse(url: HostedMCP.endpoint, statusCode: 200,
        httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
      client?.urlProtocol(self, didLoad: data)
      client?.urlProtocolDidFinishLoading(self)
    } catch { client?.urlProtocol(self, didFailWithError: error) }
  }
}

final class MCPInspectionTests: XCTestCase {
  private func helper(_ body: String) throws -> URL {
    let path = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let script = "#!/bin/sh\nset -eu\ntest \"$1\" = --audit\n" + body
    try Data(script.utf8).write(to: path)
    try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: path.path)
    addTeardownBlock { try? FileManager.default.removeItem(at: path) }
    return path
  }

  func testStdioConfiguration() throws {
    let url = URL(fileURLWithPath: "/A Folder/SuperQode.app/Contents/MacOS/SuperQodeMCP")
    let data = Data(try MCPInspection.configuration(url).utf8)
    let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    let servers = try XCTUnwrap(object["mcpServers"] as? [String: [String: Any]])
    XCTAssertEqual(servers["superqode-inspector"]?["command"] as? String, url.path)
    XCTAssertEqual(servers["superqode-inspector"]?["args"] as? [String], ["--serve"])
  }

  @MainActor func testTaskStream() async throws {
    let url = try helper(#"""
    echo '{"taskID":"one","state":"working","message":"Checking"}'
    echo '{"taskID":"one","state":"completed","message":"Done","report":{"protocolVersion":"2026-07-28","tools":["example"],"prompts":[],"resources":[],"checks":["verified"],"warnings":[]}}'
    """#)
    var updates = [MCPInspectionUpdate]()
    try await MCPInspection.run(url) { updates.append($0) }
    XCTAssertEqual(updates.map(\.state), ["working", "completed"])
    XCTAssertEqual(updates.last?.report?.tools, ["example"])
  }

  @MainActor func testChangedTaskIdentityIsRejected() async throws {
    let url = try helper(#"""
    echo '{"taskID":"one","state":"working","message":"Checking"}'
    echo '{"taskID":"two","state":"working","message":"Unrelated"}'
    """#)
    do {
      try await MCPInspection.run(url) { XCTAssertEqual($0.taskID, "one") }
      XCTFail("Mismatched task accepted")
    } catch HostedMCP.Failure.invalid {}
  }

  @MainActor func testCancellingPendingInspection() async throws {
    let url = try helper(#"""
    echo '{"taskID":"one","state":"working","message":"Checking"}'
    exec /bin/sleep 15
    """#)
    let started = expectation(description: "First streamed update")
    let operation = Task {
      try await MCPInspection.run(url) { _ in started.fulfill() }
    }
    await fulfillment(of: [started], timeout: 3)
    operation.cancel()
    do {
      try await operation.value
      XCTFail("Expected cancellation")
    } catch {
      XCTAssertTrue(operation.isCancelled)
    }
  }
}

extension MCPInspectionTests {
  func testPublicLimitHasActionableMessage() async throws {
    let url = try helper("exit 75")
    do {
      try await MCPInspection.run(url) { _ in XCTFail("Unexpected update") }
      XCTFail("Expected a rate limit error")
    } catch HostedMCP.Failure.http(let status) {
      XCTAssertEqual(status, 429)
      XCTAssertTrue(HostedMCP.Failure.http(status).localizedDescription.contains("minute"))
    }
  }
}
