// swift-tools-version:6.2.3
import PackageDescription

let mcp = Target.Dependency.product(name: "MCP", package: "swift-sdk")
let package = Package(
    name: "SuperQodeSwiftMCP",
    platforms: [.macOS(.v15)],
    dependencies: [
        .package(url: "https://github.com/modelcontextprotocol/swift-sdk.git", exact: "1.0.0")
    ],
    targets: [
        .target(name: "Inspector", dependencies: [mcp]),
        .executableTarget(name: "SuperQodeMCP", dependencies: ["Inspector", mcp]),
        .executableTarget(name: "MCPInterop", dependencies: ["Inspector", mcp]),
        .testTarget(name: "InspectorTests", dependencies: ["Inspector", mcp]),
    ]
)
