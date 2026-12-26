import AppKit
import Charts
import SwiftUI

struct SuperTraceMCPView: View {
  @EnvironmentObject private var app: Workspace

  @State private var loading = false
  @State private var errorMessage = ""
  @State private var copiedLabel = ""

  @State private var totalCalls = 0
  @State private var uniqueTraces = 0
  @State private var errorCount = 0
  @State private var http200Errors = 0
  @State private var errorRate = 0.0
  @State private var p50Ms = 0.0
  @State private var p75Ms = 0.0
  @State private var p95Ms = 0.0
  @State private var codeModeCalls = 0
  @State private var activeServers = 0
  @State private var dbPath = ""

  @State private var tools: [MCPToolMetric] = []
  @State private var timeseries: [MCPTimeBucket] = []
  @State private var failureReasons: [MCPFailureReason] = []
  @State private var clients: [MCPClientMetric] = []
  @State private var spans: [MCPSpanRow] = []

  @State private var selectedWindow = 0 // 0=All, 900=15m, 3600=1h, 86400=24h, 604800=7d
  @State private var selectedToolFilter = ""
  @State private var statusFilter = "all"
  @State private var searchText = ""

  @State private var selectedTraceID = ""
  @State private var waterfallSpans: [MCPSpanRow] = []

  private let cardBg = Color(red: 0.07, green: 0.07, blue: 0.10)
  private let cardBorder = Color.white.opacity(0.09)

  private struct MCPToolMetric: Identifiable {
    let id: String
    let tool: String
    let calls: Int
    let errors: Int
    let errorRate: Double
    let p50Ms: Double
    let p75Ms: Double
    let p95Ms: Double
    let topError: String
  }

  private struct MCPTimeBucket: Identifiable {
    let id: Int
    let index: Int
    let calls: Int
    let errors: Int
    let okCalls: Int
  }

  private struct MCPFailureReason: Identifiable {
    let id: String
    let errorType: String
    let count: Int
  }

  private struct MCPClientMetric: Identifiable {
    let id: String
    let client: String
    let calls: Int
    let errors: Int
  }

  private struct MCPSpanRow: Identifiable {
    let id: String
    let traceID: String
    let parentSpanID: String
    let name: String
    let mcpMethod: String
    let toolName: String
    let serverName: String
    let clientName: String
    let status: String
    let errorType: String
    let errorMessage: String
    let durationMs: Double
    let httpStatus: Int?
    let codeMode: Bool
    let transport: String
    let inputPreview: String
    let outputPreview: String
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 20) {
        headerSection
        kpiStrip
        if totalCalls == 0 && !loading {
          zeroStateCard
        } else {
          chartsRow
          breakdownRow
          toolsTableCard
          spansCard
        }
        if !selectedTraceID.isEmpty {
          waterfallCard
        }
      }
      .padding(24)
      .frame(maxWidth: 1140, alignment: .leading)
      .frame(maxWidth: .infinity, alignment: .leading)
    }
    .background(Color.black)
    .preferredColorScheme(.dark)
    .task { await refresh() }
  }

  private var headerSection: some View {
    HStack(alignment: .center, spacing: 16) {
      Image("SuperTraceMark")
        .resizable()
        .scaledToFit()
        .frame(width: 56, height: 56)
        .clipShape(RoundedRectangle(cornerRadius: 13))
        .overlay(RoundedRectangle(cornerRadius: 13).stroke(Color.purple.opacity(0.4), lineWidth: 1))
      VStack(alignment: .leading, spacing: 4) {
        HStack(spacing: 8) {
          Text("SuperTrace")
            .font(.system(size: 24, weight: .bold))
            .foregroundStyle(.white)
          Pill(title: "LOCAL-FIRST · OTEL MCP", color: .green)
        }
        Text("Vendor-neutral local observability for any MCP server and coding agent. Zero data leaves your Mac.")
          .font(.callout)
          .foregroundStyle(.white.opacity(0.68))
      }
      Spacer()
      HStack(spacing: 8) {
        Picker("Window", selection: $selectedWindow) {
          Text("All time").tag(0)
          Text("Last 15m").tag(900)
          Text("Last 1h").tag(3600)
          Text("Last 24h").tag(86400)
          Text("Last 7d").tag(604800)
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .controlSize(.small)
        .fixedSize()
        .help("Filter traces by time window")
        .onChange(of: selectedWindow) { _, _ in Task { await refresh() } }

        Button {
          if let url = URL(string: "http://127.0.0.1:4319") {
            NSWorkspace.shared.open(url)
          }
        } label: {
          Label("Web UI", systemImage: "safari")
        }
        .buttonStyle(.bordered)
        .controlSize(.small)

        Button {
          Task { await refresh() }
        } label: {
          Label("Refresh", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.small)
        .disabled(loading)

        if totalCalls > 0 {
          Button(role: .destructive) {
            Task { await clearTraces() }
          } label: {
            Label("Clear", systemImage: "trash")
          }
          .buttonStyle(.bordered)
          .controlSize(.small)
        }
      }
    }
  }

  private var kpiStrip: some View {
    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: 5), spacing: 12) {
      kpiCard(title: "MCP CALLS", value: "\(totalCalls)", sub: "\(uniqueTraces) traces · \(activeServers) servers", tint: .white)
      kpiCard(title: "FAILURE RATE", value: String(format: "%.1f%%", errorRate), sub: "\(errorCount) failed (\(http200Errors) HTTP 200)", tint: errorCount > 0 ? .red : .green)
      kpiCard(title: "P50 LATENCY", value: String(format: "%.0f ms", p50Ms), sub: "median duration", tint: .green)
      kpiCard(title: "P95 LATENCY", value: String(format: "%.0f ms", p95Ms), sub: String(format: "P75 %.0f ms", p75Ms), tint: .orange)
      kpiCard(title: "CODE MODE", value: "\(codeModeCalls)", sub: "Monty sandbox calls", tint: .purple)
    }
  }

  private func kpiCard(title: String, value: String, sub: String, tint: Color) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(title)
        .font(.system(size: 10, weight: .bold, design: .monospaced))
        .foregroundStyle(.white.opacity(0.55))
      Text(value)
        .font(.system(size: 22, weight: .bold, design: .monospaced))
        .foregroundStyle(tint)
      Text(sub)
        .font(.caption)
        .foregroundStyle(.white.opacity(0.55))
        .lineLimit(1)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .padding(14)
    .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))
  }

  private var zeroStateCard: some View {
    VStack(alignment: .leading, spacing: 12) {
      Label("Connect any MCP server (zero SuperQode lock-in)", systemImage: "eye")
        .font(.headline)
        .foregroundStyle(.white)
      Text("Trace any local stdio or Streamable HTTP MCP server, wrap a Python MCPServer, or stream standard OpenTelemetry spans:")
        .font(.callout)
        .foregroundStyle(.white.opacity(0.68))

      VStack(alignment: .leading, spacing: 8) {
        commandRow(
          title: "1. Wrap any stdio MCP server (Claude Desktop, Cursor, Zed, Codex)",
          cmd: "sq trace wrap -- npx -y @modelcontextprotocol/server-filesystem ."
        )
        commandRow(
          title: "2. Proxy any Streamable HTTP MCP server",
          cmd: "sq trace proxy --target http://127.0.0.1:8000/mcp --listen 127.0.0.1:8787"
        )
        commandRow(
          title: "3. Point any OpenTelemetry MCP SDK at localhost SuperTrace",
          cmd: "OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4319 sq trace ui"
        )
        commandRow(
          title: "4. Expose SuperTrace as an MCP server for Trace-Driven Development",
          cmd: "sq trace mcp-server"
        )
      }
      if !errorMessage.isEmpty {
        Text(errorMessage).font(.caption).foregroundStyle(.red)
      }
    }
    .padding(18)
    .background(cardBg, in: RoundedRectangle(cornerRadius: 14))
    .overlay(RoundedRectangle(cornerRadius: 14).stroke(Color.purple.opacity(0.35)))
  }

  private func commandRow(title: String, cmd: String) -> some View {
    VStack(alignment: .leading, spacing: 4) {
      Text(title).font(.caption).foregroundStyle(.white.opacity(0.6))
      HStack {
        Text(cmd)
          .font(.system(size: 12, design: .monospaced))
          .foregroundStyle(.green)
          .textSelection(.enabled)
        Spacer()
        Button {
          copyText(cmd, label: cmd)
        } label: {
          Text(copiedLabel == cmd ? "Copied" : "Copy")
            .font(.caption)
        }
        .buttonStyle(.bordered)
        .controlSize(.mini)
      }
      .padding(10)
      .background(Color.black, in: RoundedRectangle(cornerRadius: 8))
      .overlay(RoundedRectangle(cornerRadius: 8).stroke(cardBorder))
    }
  }

  private var chartsRow: some View {
    HStack(alignment: .top, spacing: 14) {
      VStack(alignment: .leading, spacing: 10) {
        Text("CALL VOLUME & ERRORS")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        Chart(timeseries) { bucket in
          BarMark(
            x: .value("Bucket", bucket.index),
            y: .value("OK", bucket.okCalls)
          )
          .foregroundStyle(Color.green.opacity(0.85))
          BarMark(
            x: .value("Bucket", bucket.index),
            y: .value("Errors", bucket.errors)
          )
          .foregroundStyle(Color.red.opacity(0.9))
        }
        .frame(height: 150)
      }
      .padding(16)
      .frame(maxWidth: .infinity)
      .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
      .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))

      VStack(alignment: .leading, spacing: 10) {
        Text("P95 LATENCY BY TOOL (MS)")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        Chart(Array(tools.prefix(6))) { item in
          BarMark(
            x: .value("P95 ms", item.p95Ms),
            y: .value("Tool", item.tool)
          )
          .foregroundStyle(Color.purple.gradient)
        }
        .frame(height: 150)
      }
      .padding(16)
      .frame(maxWidth: .infinity)
      .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
      .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))
    }
  }

  private var breakdownRow: some View {
    HStack(alignment: .top, spacing: 14) {
      VStack(alignment: .leading, spacing: 8) {
        Text("FAILURE REASONS")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        if failureReasons.isEmpty {
          Text("Zero protocol errors recorded in this window.")
            .font(.caption)
            .foregroundStyle(.green)
        } else {
          ForEach(Array(failureReasons.prefix(5))) { item in
            HStack {
              Text(item.errorType)
                .font(.system(size: 12, weight: .semibold, design: .monospaced))
                .foregroundStyle(.red)
              Spacer()
              Text("\(item.count) errors")
                .font(.system(size: 11, design: .monospaced))
                .foregroundStyle(.white.opacity(0.7))
            }
          }
        }
      }
      .padding(16)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
      .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))

      VStack(alignment: .leading, spacing: 8) {
        Text("CLIENT & HARNESS USAGE")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        if clients.isEmpty {
          Text("No clients recorded yet.")
            .font(.caption)
            .foregroundStyle(.white.opacity(0.6))
        } else {
          ForEach(Array(clients.prefix(5))) { item in
            HStack {
              Text(item.client)
                .font(.system(size: 12, weight: .semibold, design: .monospaced))
                .foregroundStyle(.white)
              Spacer()
              Text("\(item.calls) calls")
                .font(.system(size: 11, design: .monospaced))
                .foregroundStyle(.white.opacity(0.7))
            }
          }
        }
      }
      .padding(16)
      .frame(maxWidth: .infinity, alignment: .leading)
      .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
      .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))
    }
  }

  private var toolsTableCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("TOOLS PERFORMANCE")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        Spacer()
        if !selectedToolFilter.isEmpty {
          Button("Clear tool filter (\(selectedToolFilter))") {
            selectedToolFilter = ""
            Task { await refresh() }
          }
          .buttonStyle(.bordered)
          .controlSize(.mini)
        }
      }
      ForEach(Array(tools.prefix(12))) { row in
        Button {
          selectedToolFilter = selectedToolFilter == row.tool ? "" : row.tool
          Task { await refresh() }
        } label: {
          HStack(spacing: 12) {
            Text(row.tool)
              .font(.system(size: 12, weight: .semibold, design: .monospaced))
              .foregroundStyle(.white)
              .frame(maxWidth: .infinity, alignment: .leading)
            Text("\(row.calls) calls")
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.white.opacity(0.68))
            Text(String(format: "%.1f%% err", row.errorRate))
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(row.errors > 0 ? .red : .green)
            Text(String(format: "P50 %.0fms · P95 %.0fms", row.p50Ms, row.p95Ms))
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.white.opacity(0.68))
          }
          .padding(.vertical, 6)
          .padding(.horizontal, 10)
          .background(
            selectedToolFilter == row.tool ? Color.purple.opacity(0.22) : Color.white.opacity(0.02),
            in: RoundedRectangle(cornerRadius: 8)
          )
        }
        .buttonStyle(.plain)
      }
    }
    .padding(16)
    .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))
  }

  private var spansCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack(spacing: 10) {
        Text("LIVE MCP SPANS")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        Spacer()
        Picker("Status", selection: $statusFilter) {
          Text("All").tag("all")
          Text("OK").tag("ok")
          Text("Errors").tag("error")
        }
        .pickerStyle(.segmented)
        .frame(width: 180)
        .onChange(of: statusFilter) { _, _ in Task { await refresh() } }

        TextField("Filter tool, server, trace...", text: $searchText).controlSize(.large)
          .textFieldStyle(.roundedBorder)
          .frame(width: 200)
          .onSubmit { Task { await refresh() } }
      }

      ForEach(Array(spans.prefix(40))) { span in
        Button {
          Task { await loadWaterfall(traceID: span.traceID) }
        } label: {
          HStack(spacing: 10) {
            Circle()
              .fill(span.status == "error" ? Color.red : Color.green)
              .frame(width: 8, height: 8)
            Text(span.mcpMethod.isEmpty ? span.name : span.mcpMethod)
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.white.opacity(0.6))
              .frame(width: 105, alignment: .leading)
            Text(span.toolName.isEmpty ? span.name : span.toolName)
              .font(.system(size: 12, weight: .semibold, design: .monospaced))
              .foregroundStyle(.white)
              .lineLimit(1)
            if span.codeMode {
              Pill(title: "MONTY", color: .purple)
            }
            Spacer()
            Text(span.serverName)
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.white.opacity(0.6))
            Text(String(format: "%.1f ms", span.durationMs))
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.orange)
            if !span.errorType.isEmpty {
              Pill(title: span.errorType, color: .red)
            }
          }
          .padding(.vertical, 6)
          .padding(.horizontal, 10)
          .background(
            selectedTraceID == span.traceID ? Color.purple.opacity(0.2) : Color.white.opacity(0.03),
            in: RoundedRectangle(cornerRadius: 8)
          )
        }
        .buttonStyle(.plain)
      }
    }
    .padding(16)
    .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).stroke(cardBorder))
  }

  private var waterfallCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("DISTRIBUTED TRACE WATERFALL · \(selectedTraceID)")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .foregroundStyle(.purple)
        Spacer()
        Button("Close") {
          selectedTraceID = ""
          waterfallSpans = []
        }
        .buttonStyle(.bordered)
        .controlSize(.mini)
      }
      ForEach(waterfallSpans) { sp in
        VStack(alignment: .leading, spacing: 6) {
          HStack {
            Pill(title: sp.status.uppercased(), color: sp.status == "error" ? .red : .green)
            Text(sp.name)
              .font(.system(size: 12, weight: .bold, design: .monospaced))
              .foregroundStyle(.white)
            Spacer()
            Text(String(format: "%.1f ms", sp.durationMs))
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.orange)
          }
          if !sp.errorMessage.isEmpty {
            Text("\(sp.errorType): \(sp.errorMessage)")
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.red)
          }
          if !sp.inputPreview.isEmpty {
            Text("Input: \(sp.inputPreview)")
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.white.opacity(0.65))
              .lineLimit(3)
          }
          if !sp.outputPreview.isEmpty {
            Text("Output: \(sp.outputPreview)")
              .font(.system(size: 11, design: .monospaced))
              .foregroundStyle(.white.opacity(0.65))
              .lineLimit(3)
          }
        }
        .padding(10)
        .padding(.leading, sp.parentSpanID.isEmpty ? 0 : 18)
        .background(Color.black, in: RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(cardBorder))
      }
    }
    .padding(16)
    .background(cardBg, in: RoundedRectangle(cornerRadius: 12))
    .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color.purple.opacity(0.45)))
  }

  private func copyText(_ text: String, label: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(text, forType: .string)
    copiedLabel = label
    DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
      if copiedLabel == label { copiedLabel = "" }
    }
  }

  private func refresh() async {
    loading = true
    errorMessage = ""
    defer { loading = false }
    do {
      var aParams: [String: Any] = [:]
      if selectedWindow > 0 { aParams["since_seconds"] = selectedWindow }
      let aObj = try await app.engine.call("supertrace.mcp.analytics", aParams)
      if let dict = aObj as? [String: Any] {
        dbPath = dict["db_path"] as? String ?? ""
        if let s = dict["summary"] as? [String: Any] {
          totalCalls = s["total_calls"] as? Int ?? 0
          uniqueTraces = s["unique_traces"] as? Int ?? 0
          errorCount = s["errors"] as? Int ?? 0
          http200Errors = s["http200_errors"] as? Int ?? 0
          errorRate = s["error_rate"] as? Double ?? 0.0
          p50Ms = s["p50_ms"] as? Double ?? 0.0
          p75Ms = s["p75_ms"] as? Double ?? 0.0
          p95Ms = s["p95_ms"] as? Double ?? 0.0
          codeModeCalls = s["code_mode_calls"] as? Int ?? 0
          activeServers = s["active_servers"] as? Int ?? 0
        }
        if let tList = dict["tools"] as? [[String: Any]] {
          tools = tList.map { row in
            let name = row["tool"] as? String ?? "-"
            return MCPToolMetric(
              id: name,
              tool: name,
              calls: row["calls"] as? Int ?? 0,
              errors: row["errors"] as? Int ?? 0,
              errorRate: row["error_rate"] as? Double ?? 0.0,
              p50Ms: row["p50_ms"] as? Double ?? 0.0,
              p75Ms: row["p75_ms"] as? Double ?? 0.0,
              p95Ms: row["p95_ms"] as? Double ?? 0.0,
              topError: row["top_error"] as? String ?? ""
            )
          }
        }
        if let tsList = dict["timeseries"] as? [[String: Any]] {
          timeseries = tsList.enumerated().map { idx, b in
            let calls = b["calls"] as? Int ?? 0
            let errs = b["errors"] as? Int ?? 0
            return MCPTimeBucket(id: idx, index: idx, calls: calls, errors: errs, okCalls: max(0, calls - errs))
          }
        }
        if let fList = dict["failure_reasons"] as? [[String: Any]] {
          failureReasons = fList.map { f in
            let et = f["error_type"] as? String ?? "error"
            return MCPFailureReason(id: et, errorType: et, count: f["count"] as? Int ?? 0)
          }
        }
        if let cList = dict["clients"] as? [[String: Any]] {
          clients = cList.map { c in
            let name = c["client"] as? String ?? "unknown"
            return MCPClientMetric(id: name, client: name, calls: c["calls"] as? Int ?? 0, errors: c["errors"] as? Int ?? 0)
          }
        }
      }

      var params: [String: Any] = ["limit": 60]
      if !selectedToolFilter.isEmpty { params["tool"] = selectedToolFilter }
      if statusFilter != "all" { params["status"] = statusFilter }
      if !searchText.isEmpty { params["search"] = searchText }
      let sObj = try await app.engine.call("supertrace.mcp.spans", params)
      if let sDict = sObj as? [String: Any], let items = sDict["items"] as? [[String: Any]] {
        spans = items.map(Self.decodeSpan)
      }
    } catch {
      errorMessage = error.localizedDescription
    }
  }

  private func loadWaterfall(traceID: String) async {
    selectedTraceID = traceID
    do {
      let obj = try await app.engine.call("supertrace.mcp.trace", ["trace_id": traceID])
      if let dict = obj as? [String: Any], let list = dict["spans"] as? [[String: Any]] {
        waterfallSpans = list.map(Self.decodeSpan)
      }
    } catch {
      errorMessage = error.localizedDescription
    }
  }

  private func clearTraces() async {
    _ = try? await app.engine.call("supertrace.mcp.clear", [:])
    selectedTraceID = ""
    waterfallSpans = []
    await refresh()
  }

  private static func decodeSpan(_ d: [String: Any]) -> MCPSpanRow {
    MCPSpanRow(
      id: d["span_id"] as? String ?? UUID().uuidString,
      traceID: d["trace_id"] as? String ?? "",
      parentSpanID: d["parent_span_id"] as? String ?? "",
      name: d["name"] as? String ?? "",
      mcpMethod: d["mcp_method"] as? String ?? "",
      toolName: d["tool_name"] as? String ?? "",
      serverName: d["server_name"] as? String ?? "",
      clientName: d["client_name"] as? String ?? "",
      status: d["status"] as? String ?? "ok",
      errorType: d["error_type"] as? String ?? "",
      errorMessage: d["error_message"] as? String ?? "",
      durationMs: d["duration_ms"] as? Double ?? 0.0,
      httpStatus: d["http_status"] as? Int,
      codeMode: d["code_mode"] as? Bool ?? false,
      transport: d["transport"] as? String ?? "",
      inputPreview: d["input_preview"] as? String ?? "",
      outputPreview: d["output_preview"] as? String ?? ""
    )
  }
}
