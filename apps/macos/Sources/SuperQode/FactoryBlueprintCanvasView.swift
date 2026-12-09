import SwiftUI

/// Interactive 2D Binding Blueprint builder and live execution canvas.
/// Users can pick an industry archetype (Amp Ship-to-Main, Issue-to-PR, Parallel
/// Security + QA, 7-Stage Kiro Loop), add/edit/remove custom stages visually,
/// wire parallel branches, toggle human gates, and switch Ship/Show/Ask delivery modes.
struct FactoryBlueprintCanvasView: View {
  @EnvironmentObject var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  var active: Bool = true

  @State private var selectedNodeID: String = ""
  @State private var showAddStage = false
  @State private var newStageID = ""
  @State private var newStageRole = "security-review"
  @State private var newStageMode = "review"
  @State private var newStageGoal = ""
  @State private var newStageDeps: Set<String> = []
  @State private var newStageGate = false
  @State private var editedGoal = ""

  private var nodes: [[String: Any]] {
    library.blueprintGraph["nodes"] as? [[String: Any]] ?? []
  }
  private var edges: [[String: Any]] {
    library.blueprintGraph["edges"] as? [[String: Any]] ?? []
  }
  private var columns: Int {
    max(1, library.blueprintGraph["columns"] as? Int ?? 1)
  }
  private var telemetry: [String: Any] {
    library.blueprintGraph["telemetry"] as? [String: Any] ?? [:]
  }
  private var deliveryMode: String {
    string(library.blueprintGraph, "delivery_mode", "local_apply")
  }
  private var selectedNode: [String: Any]? {
    nodes.first { string($0, "id") == selectedNodeID } ?? nodes.first
  }

  private let nodeW: CGFloat = 198
  private let nodeH: CGFloat = 96
  private let colGap: CGFloat = 68
  private let rowGap: CGFloat = 32
  private let pad: CGFloat = 24

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      headerBar
      archetypeAndDeliveryStrip
      feedbackBanner
      if showAddStage {
        addStageComposer
      }
      if nodes.isEmpty {
        emptyBlueprintCard
      } else {
        HStack(alignment: .top, spacing: 16) {
          ScrollView([.horizontal, .vertical]) {
            canvasStageBoard
          }
          .frame(maxWidth: .infinity, maxHeight: .infinity)
          .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
          .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
              .stroke(Color.primary.opacity(0.08), lineWidth: 1)
          )

          if let node = selectedNode {
            nodeInspector(node)
              .frame(width: 292)
          }
        }
      }
    }
    .task(id: "\(active):\(library.run)") {
      guard active else { return }
      await library.refreshBlueprint(app.engine)
      syncInspectorGoal()
    }
    .onChange(of: selectedNodeID) { _, _ in
      syncInspectorGoal()
    }
  }

  private func syncInspectorGoal() {
    if let node = selectedNode {
      editedGoal = string(node, "goal")
    }
  }

  private var headerBar: some View {
    HStack(spacing: 12) {
      VStack(alignment: .leading, spacing: 2) {
        HStack(spacing: 8) {
          Text("Binding Blueprint Studio")
            .font(.title3.weight(.bold))
          let name = string(library.blueprintGraph, "name")
          if !name.isEmpty {
            Text(name)
              .font(.caption.monospaced())
              .foregroundStyle(.secondary)
              .padding(.horizontal, 8)
              .padding(.vertical, 2)
              .background(Color.primary.opacity(0.06), in: Capsule())
          }
        }
        Text("Design your own software factory visually. Every arrow, gate, and SuperGauge check is strictly binding.")
          .font(.caption)
          .foregroundStyle(.secondary)
      }
      Spacer()
      if let adherent = telemetry["path_adherence"] as? Bool {
        Label(
          adherent ? "Path Adherent" : "Deviation Detected",
          systemImage: adherent ? "checkmark.seal.fill" : "exclamationmark.triangle.fill"
        )
        .font(.caption.weight(.semibold))
        .foregroundStyle(adherent ? Color(red: 0.14, green: 0.64, blue: 0.42) : .red)
        .padding(.horizontal, 10)
        .padding(.vertical, 4)
        .background(
          (adherent ? Color(red: 0.14, green: 0.64, blue: 0.42) : Color.red).opacity(0.12),
          in: Capsule()
        )
      }
      Button {
        showAddStage.toggle()
        if showAddStage, let last = nodes.last {
          newStageDeps = [string(last, "id")]
        }
      } label: {
        Label(showAddStage ? "Close Builder" : "Add Stage", systemImage: showAddStage ? "xmark" : "plus.circle.fill")
      }
      .buttonStyle(.borderedProminent)
      .disabled(library.busy || nodes.isEmpty)

      Button {
        Task { await library.refreshBlueprint(app.engine) }
      } label: {
        Label("Refresh", systemImage: "arrow.clockwise")
      }
      .buttonStyle(.bordered)
    }
  }

  @ViewBuilder private var feedbackBanner: some View {
    if !library.failure.isEmpty {
      HStack(spacing: 8) {
        Image(systemName: "exclamationmark.triangle.fill")
          .foregroundStyle(.red)
        Text(library.failure)
          .font(.caption)
          .foregroundStyle(.primary)
          .fixedSize(horizontal: false, vertical: true)
        Spacer(minLength: 8)
        Button {
          library.failure = ""
        } label: {
          Image(systemName: "xmark")
            .font(.caption2)
        }
        .buttonStyle(.borderless)
      }
      .padding(.horizontal, 12)
      .padding(.vertical, 8)
      .background(Color.red.opacity(0.10), in: RoundedRectangle(cornerRadius: 9, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 9, style: .continuous)
          .stroke(Color.red.opacity(0.32), lineWidth: 1)
      )
    } else if !library.message.isEmpty {
      HStack(spacing: 8) {
        Image(systemName: "checkmark.circle.fill")
          .foregroundStyle(Color(red: 0.14, green: 0.64, blue: 0.42))
        Text(library.message)
          .font(.caption)
          .foregroundStyle(.primary)
          .fixedSize(horizontal: false, vertical: true)
        Spacer(minLength: 8)
        Button {
          library.message = ""
        } label: {
          Image(systemName: "xmark")
            .font(.caption2)
        }
        .buttonStyle(.borderless)
      }
      .padding(.horizontal, 12)
      .padding(.vertical, 8)
      .background(Color(red: 0.14, green: 0.64, blue: 0.42).opacity(0.10), in: RoundedRectangle(cornerRadius: 9, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 9, style: .continuous)
          .stroke(Color(red: 0.14, green: 0.64, blue: 0.42).opacity(0.30), lineWidth: 1)
      )
    }
  }

  private func slugifyStageIdentifier(_ raw: String) -> String {
    let lowered = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    var out = ""
    var lastWasDash = false
    for scalar in lowered.unicodeScalars {
      if (scalar.value >= 97 && scalar.value <= 122) || (scalar.value >= 48 && scalar.value <= 57) {
        out.unicodeScalars.append(scalar)
        lastWasDash = false
      } else if !out.isEmpty && !lastWasDash {
        out.append("-")
        lastWasDash = true
      }
    }
    out = out.trimmingCharacters(in: CharacterSet(charactersIn: "-"))
    guard !out.isEmpty else { return "" }
    if let first = out.unicodeScalars.first, !(first.value >= 97 && first.value <= 122) {
      out = "stage-" + out
    }
    return String(out.prefix(64))
  }

  private var archetypeAndDeliveryStrip: some View {
    HStack(spacing: 10) {
      Text("Archetypes:")
        .font(.caption.weight(.semibold))
        .foregroundStyle(.secondary)
        .fixedSize()
      ScrollView(.horizontal, showsIndicators: false) {
        HStack(spacing: 8) {
          archetypeButton(id: "amp-ship-fast", title: "Amp Ship → Main", symbol: "bolt.shield.fill")
          archetypeButton(id: "warp-issue-to-pr", title: "Issue → PR", symbol: "arrow.triangle.pull")
          archetypeButton(id: "parallel-review-qa", title: "Parallel Security + QA", symbol: "arrow.triangle.branch")
          archetypeButton(id: "kiro-full-loop", title: "7-Stage Full Loop", symbol: "arrow.triangle.2.circlepath")
        }
      }

      Divider().frame(height: 18)

      Text("Delivery:")
        .font(.caption.weight(.semibold))
        .foregroundStyle(.secondary)
        .fixedSize()
      Menu {
        deliveryMenuItem("direct_main", label: "Ship → Main (Amp direct)", autoShip: true)
        deliveryMenuItem("show", label: "Show → Main (Ship + async summary)", autoShip: false)
        deliveryMenuItem("pull_request", label: "Ask → GitHub PR (Credential-split)", autoShip: false)
        deliveryMenuItem("local_apply", label: "Local Apply (Working tree)", autoShip: false)
      } label: {
        Label(deliveryModeTitle(deliveryMode), systemImage: "paperplane.fill")
          .font(.caption.weight(.semibold))
      }
      .menuStyle(.borderedButton)
      .fixedSize()
      .disabled(library.busy || nodes.isEmpty)
    }
    .padding(.horizontal, 12)
    .padding(.vertical, 8)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 10, style: .continuous)
        .stroke(Color.primary.opacity(0.07), lineWidth: 1)
    )
  }

  private func archetypeButton(id: String, title: String, symbol: String) -> some View {
    Button {
      Task {
        let owner = NSFullUserName().isEmpty ? NSUserName() : NSFullUserName()
        await library.mutateWorkflow(app.engine, params: [
          "op": "apply_archetype",
          "archetype": id,
          "owner": owner,
        ])
        selectedNodeID = ""
        syncInspectorGoal()
      }
    } label: {
      Label(title, systemImage: symbol)
        .font(.caption)
    }
    .buttonStyle(.bordered)
    .controlSize(.small)
    .disabled(library.busy)
  }

  private func deliveryMenuItem(_ mode: String, label: String, autoShip: Bool) -> some View {
    Button(label) {
      Task {
        let owner = NSFullUserName().isEmpty ? NSUserName() : NSFullUserName()
        await library.mutateWorkflow(app.engine, params: [
          "op": "set_delivery",
          "mode": mode,
          "owner": owner,
          "auto_ship_low_risk": autoShip,
        ])
      }
    }
  }

  private func deliveryModeTitle(_ mode: String) -> String {
    switch mode {
    case "direct_main": return "Ship → Main"
    case "show": return "Show → Main"
    case "pull_request": return "Ask → PR"
    default: return "Local Apply"
    }
  }

  private var addStageComposer: some View {
    let normalizedID = slugifyStageIdentifier(newStageID)
    let rawTrimmedID = newStageID.trimmingCharacters(in: .whitespacesAndNewlines)
    let normalizedRole = slugifyStageIdentifier(newStageRole)
    let canSubmit = !library.busy && !normalizedID.isEmpty

    return VStack(alignment: .leading, spacing: 10) {
      HStack(spacing: 10) {
        TextField("Stage ID (e.g. perf-probe)", text: $newStageID)
          .textFieldStyle(.roundedBorder)
          .frame(width: 190)
        TextField("Custom Role (e.g. security-review)", text: $newStageRole)
          .textFieldStyle(.roundedBorder)
          .frame(width: 190)
        HStack(spacing: 6) {
          Text("Mode")
            .font(.caption)
            .foregroundStyle(.secondary)
            .fixedSize()
          Picker("Mode", selection: $newStageMode) {
            Text("Read-only").tag("read_only")
            Text("Write code").tag("write")
            Text("Review").tag("review")
            Text("Test / QA").tag("test")
          }
          .labelsHidden()
          .frame(width: 120)
        }
        Toggle("Human Gate", isOn: $newStageGate)
          .toggleStyle(.checkbox)
          .fixedSize()
        Spacer()
      }

      if !normalizedID.isEmpty && normalizedID != rawTrimmedID {
        Text("Stage ID will be saved as `\(normalizedID)`.")
          .font(.caption2)
          .foregroundStyle(.secondary)
      }

      TextField("Stage goal (optional; defaults to role checklist if left blank)", text: $newStageGoal)
        .textFieldStyle(.roundedBorder)

      HStack(spacing: 8) {
        Text("Runs after:")
          .font(.caption)
          .foregroundStyle(.secondary)
          .fixedSize()
        ScrollView(.horizontal, showsIndicators: false) {
          HStack(spacing: 6) {
            ForEach(Array(nodes.enumerated()), id: \.offset) { _, node in
              let sid = string(node, "id")
              let picked = newStageDeps.contains(sid)
              Button(sid) {
                if picked { newStageDeps.remove(sid) } else { newStageDeps.insert(sid) }
              }
              .buttonStyle(.bordered)
              .tint(picked ? Brand.purple : .secondary)
              .controlSize(.small)
            }
          }
        }
        Button("Add to Blueprint") {
          guard !normalizedID.isEmpty else { return }
          let roleValue = normalizedRole.isEmpty ? normalizedID : normalizedRole
          let typedGoal = newStageGoal.trimmingCharacters(in: .whitespacesAndNewlines)
          let goalValue = typedGoal.isEmpty ? "Execute \(roleValue) verification and report findings." : typedGoal
          Task {
            let ok = await library.mutateWorkflow(app.engine, params: [
              "op": "add_stage",
              "id": normalizedID,
              "role": roleValue,
              "mode": newStageMode,
              "goal": goalValue,
              "depends_on": Array(newStageDeps).sorted(),
              "human_gate": newStageGate,
            ])
            if ok {
              selectedNodeID = normalizedID
              newStageID = ""
              newStageGoal = ""
              showAddStage = false
              syncInspectorGoal()
            }
          }
        }
        .buttonStyle(.borderedProminent)
        .fixedSize()
        .disabled(!canSubmit)
      }
    }
    .padding(12)
    .background(Brand.purple.opacity(0.06), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 12, style: .continuous)
        .stroke(Brand.purple.opacity(0.30), lineWidth: 1)
    )
  }

  private var canvasStageBoard: some View {
    let positions = nodePositions()
    let maxRow = max(1, (nodes.compactMap { $0["row"] as? Int }.max() ?? 0) + 1)
    let totalW = pad * 2 + CGFloat(columns + 1) * nodeW + CGFloat(columns) * colGap
    let totalH = max(320, pad * 2 + CGFloat(maxRow) * nodeH + CGFloat(max(0, maxRow - 1)) * rowGap)
    let gaugeOrigin = CGPoint(
      x: pad + CGFloat(columns) * (nodeW + colGap),
      y: pad + (totalH - pad * 2 - nodeH) * 0.5
    )

    return ZStack(alignment: .topLeading) {
      Canvas { ctx, _ in
        for edge in edges {
          let fromID = string(edge, "from")
          let toID = string(edge, "to")
          guard let a = positions[fromID], let b = positions[toID] else { continue }
          let start = CGPoint(x: a.x + nodeW, y: a.y + nodeH * 0.5)
          let end = CGPoint(x: b.x, y: b.y + nodeH * 0.5)
          let conditional = edge["conditional"] as? Bool ?? false
          strokeBezier(ctx: ctx, from: start, to: end, dashed: conditional, color: conditional ? .orange : Brand.purple)
        }

        let sourcesWithOutgoing = Set(edges.map { string($0, "from") })
        for node in nodes {
          let sid = string(node, "id")
          if !sourcesWithOutgoing.contains(sid), let pos = positions[sid] {
            let start = CGPoint(x: pos.x + nodeW, y: pos.y + nodeH * 0.5)
            let end = CGPoint(x: gaugeOrigin.x, y: gaugeOrigin.y + nodeH * 0.5)
            strokeBezier(ctx: ctx, from: start, to: end, dashed: false, color: Color(red: 0.14, green: 0.64, blue: 0.42))
          }
        }
      }
      .frame(width: totalW, height: totalH)

      ForEach(Array(nodes.enumerated()), id: \.offset) { _, node in
        let sid = string(node, "id")
        if let origin = positions[sid] {
          stageNodeCard(node, selected: sid == (selectedNode.map { string($0, "id") } ?? ""))
            .frame(width: nodeW, height: nodeH)
            .position(x: origin.x + nodeW * 0.5, y: origin.y + nodeH * 0.5)
            .onTapGesture { selectedNodeID = sid }
        }
      }

      superGaugeTerminalNode
        .frame(width: nodeW, height: nodeH)
        .position(x: gaugeOrigin.x + nodeW * 0.5, y: gaugeOrigin.y + nodeH * 0.5)
    }
    .frame(width: totalW, height: totalH)
  }

  private func nodePositions() -> [String: CGPoint] {
    var map: [String: CGPoint] = [:]
    for node in nodes {
      let sid = string(node, "id")
      let col = node["column"] as? Int ?? 0
      let row = node["row"] as? Int ?? 0
      let x = pad + CGFloat(col) * (nodeW + colGap)
      let y = pad + CGFloat(row) * (nodeH + rowGap)
      map[sid] = CGPoint(x: x, y: y)
    }
    return map
  }

  private func strokeBezier(ctx: GraphicsContext, from: CGPoint, to: CGPoint, dashed: Bool, color: Color) {
    var path = Path()
    path.move(to: from)
    let midX = (from.x + to.x) * 0.5
    path.addCurve(to: to, control1: CGPoint(x: midX, y: from.y), control2: CGPoint(x: midX, y: to.y))
    let style = StrokeStyle(lineWidth: 2, lineCap: .round, dash: dashed ? [5, 4] : [])
    ctx.stroke(path, with: .color(color.opacity(0.65)), style: style)
  }

  private func stageNodeCard(_ node: [String: Any], selected: Bool) -> some View {
    let status = string(node, "status", "pending")
    let gate = node["human_gate"] as? Bool ?? false
    let duration = node["duration_seconds"] as? Double ?? 0
    let tint = statusColor(status)

    return VStack(alignment: .leading, spacing: 5) {
      HStack(spacing: 6) {
        Circle().fill(tint).frame(width: 8, height: 8)
        Text(string(node, "id"))
          .font(.subheadline.weight(.semibold))
          .lineLimit(1)
        Spacer()
        if gate {
          Image(systemName: "hand.raised.fill")
            .font(.caption2)
            .foregroundStyle(.orange)
        }
      }
      Text(string(node, "role"))
        .font(.caption2.monospaced())
        .foregroundStyle(.secondary)
      HStack(spacing: 6) {
        Text(string(node, "harness"))
          .font(.system(size: 10, weight: .medium))
          .padding(.horizontal, 6)
          .padding(.vertical, 2)
          .background(Color.primary.opacity(0.06), in: Capsule())
        Spacer()
        if duration > 0 {
          Text(String(format: "%.1fs", duration))
            .font(.caption2.monospaced())
            .foregroundStyle(.secondary)
        } else {
          Text(status.replacingOccurrences(of: "_", with: " "))
            .font(.system(size: 10))
            .foregroundStyle(tint)
        }
      }
    }
    .padding(10)
    .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 12, style: .continuous)
        .stroke(selected ? Brand.purple : tint.opacity(0.45), lineWidth: selected ? 2 : 1)
    )
  }

  private var superGaugeTerminalNode: some View {
    VStack(alignment: .leading, spacing: 5) {
      HStack(spacing: 6) {
        Image(systemName: "checkmark.shield.fill")
          .foregroundStyle(Color(red: 0.14, green: 0.64, blue: 0.42))
        Text("SuperGauge")
          .font(.subheadline.weight(.bold))
      }
      Text("Hidden protected verification")
        .font(.caption2)
        .foregroundStyle(.secondary)
      Text("→ \(deliveryModeTitle(deliveryMode))")
        .font(.caption2.weight(.semibold))
        .foregroundStyle(Color(red: 0.14, green: 0.64, blue: 0.42))
    }
    .padding(10)
    .background(Color(red: 0.14, green: 0.64, blue: 0.42).opacity(0.09), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 12, style: .continuous)
        .stroke(Color(red: 0.14, green: 0.64, blue: 0.42).opacity(0.45), lineWidth: 1.4)
    )
  }

  private func nodeInspector(_ node: [String: Any]) -> some View {
    let sid = string(node, "id")
    let gateOn = node["human_gate"] as? Bool ?? false
    return VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Stage Inspector")
          .font(.headline)
        Spacer()
        if nodes.count > 1 {
          Button(role: .destructive) {
            Task {
              await library.mutateWorkflow(app.engine, params: ["op": "remove_stage", "id": sid])
              selectedNodeID = ""
              syncInspectorGoal()
            }
          } label: {
            Image(systemName: "trash")
          }
          .buttonStyle(.borderless)
          .disabled(library.busy)
          .help("Remove stage from Blueprint")
        }
      }
      Divider()
      inspectorRow("Stage ID", sid)
      inspectorRow("Custom Role", string(node, "role"))
      inspectorRow("Execution Role", string(node, "execution_role"))
      inspectorRow("Harness", string(node, "harness"))
      if !string(node, "model").isEmpty {
        inspectorRow("Model", string(node, "model"))
      }
      inspectorRow("Live Status", string(node, "status", "pending"))

      Toggle("Require Human Gate", isOn: Binding(
        get: { gateOn },
        set: { nextVal in
          Task {
            await library.mutateWorkflow(app.engine, params: [
              "op": "toggle_gate",
              "id": sid,
              "human_gate": nextVal,
            ])
          }
        }
      ))
      .toggleStyle(.switch)
      .font(.caption)
      .disabled(library.busy)

      VStack(alignment: .leading, spacing: 4) {
        Text("Stage Goal").font(.caption2).foregroundStyle(.secondary)
        TextEditor(text: $editedGoal)
          .font(.caption)
          .frame(height: 86)
          .padding(4)
          .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 8))
      }

      HStack {
        Button("Save Stage Goal") {
          Task {
            await library.mutateWorkflow(app.engine, params: [
              "op": "update_stage",
              "id": sid,
              "goal": editedGoal,
            ])
          }
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.small)
        .disabled(library.busy || editedGoal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)

        Spacer()
        Button("YAML") { library.navigation.select("Definition") }
          .buttonStyle(.bordered)
          .controlSize(.small)
      }
      Spacer()
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 14, style: .continuous)
        .stroke(Color.primary.opacity(0.08), lineWidth: 1)
    )
  }

  private func inspectorRow(_ label: String, _ value: String) -> some View {
    HStack {
      Text(label).font(.caption).foregroundStyle(.secondary)
      Spacer()
      Text(value).font(.caption.monospaced())
    }
  }

  private var emptyBlueprintCard: some View {
    VStack(spacing: 10) {
      Image(systemName: "point.3.connected.trianglepath.dotted")
        .font(.system(size: 30))
        .foregroundStyle(Brand.purple)
      Text("Pick an Industry Factory Archetype to Start")
        .font(.headline)
      Text("Choose Amp Ship-to-Main, Issue-to-PR, Parallel Security + QA, or the 7-Stage Full Loop above, then customize any stage visually.")
        .font(.caption)
        .foregroundStyle(.secondary)
        .multilineTextAlignment(.center)
        .frame(maxWidth: 440)
    }
    .frame(maxWidth: .infinity)
    .padding(28)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
  }

  private func statusColor(_ status: String) -> Color {
    switch status {
    case "succeeded": return Color(red: 0.14, green: 0.64, blue: 0.42)
    case "running": return Brand.purple
    case "waiting_for_human": return .orange
    case "failed": return .red
    default: return .secondary
    }
  }
}
