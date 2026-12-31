import SwiftUI

enum QuorumReviewStatus {
  static func openRequirements(_ criteria: [String: String]) -> [String] {
    guard !criteria.isEmpty else { return [] }
    return [("correctness", "correctness"), ("scope_security", "scope and security"),
            ("verification", "verification")].compactMap { key, title in
      criteria[key]?.uppercased() == "MET" ? nil : title
    }
  }

  static func reviewOnly(_ run: [String: Any]) -> Bool {
    guard run["reviewed"] as? Bool == true, run["evidence_stale"] as? Bool != true,
          let config = run["config"] as? [String: Any],
          let stages = config["stages"] as? [[String: Any]] else { return false }
    return stages.contains { string($0, "kind") == "build" }
      && !stages.contains { ["qa", "verify", "release"].contains(string($0, "phase")) }
  }

  /// Older runs stored only a generic stagnation message. Use the last Build
  /// round, never an earlier vote or a previous stage, to explain that hold.
  static func missingEvidence(_ run: [String: Any]) -> [String] {
    guard string(run, "status") == "paused", run["evidence_stale"] as? Bool != true,
          let stage = (run["stages"] as? [[String: Any]])?.last,
          string(stage, "kind") == "build", string(stage, "status") == "paused",
          string(stage, "resolution") == "needs_verification"
            || string(run, "reason").contains("All mandatory criteria must be MET"),
          let round = (stage["rounds"] as? [[String: Any]])?.last,
          let ballots = round["ballots"] as? [[String: Any]],
          let reviewers = stage["reviewers"] as? [String],
          Set(reviewers) == Set(ballots.map { string($0, "member_id") }) else { return [] }
    var waiting: [String] = []
    for ballot in ballots {
      guard string(ballot, "verdict") == "APPROVE",
            (ballot["blocking_issues"] as? [[String: Any]] ?? []).isEmpty,
            let ratings = ballot["criteria"] as? [String: String],
            ratings["correctness"] == "MET", ratings["scope_security"] == "MET",
            !ratings.values.contains("BLOCKER") else { return [] }
      if ["CONCERN", "PENDING"].contains(ratings["verification"] ?? "") {
        waiting.append(string(ballot, "member_id"))
      }
    }
    return waiting
  }

  static func message(for run: [String: Any]) -> String {
    let waiting = missingEvidence(run)
    guard !waiting.isEmpty else { return string(run, "reason") }
    let agents = run["agents"] as? [String: [String: Any]] ?? [:]
    let names = waiting.map { agentFloorLabel($0, agents: agents) }.joined(separator: ", ")
    return "Verification still needed by \(names). Open the Build review notes to see which check is missing."
  }
}

/// Summarizes live consensus and per-agent agreement scores from a Quorum run.
struct QuorumAgreementSummary {
  struct AgentVote: Identifiable {
    let id: String
    let verdict: String
    let met: Int
    let total: Int
    let summary: String
    let criteria: [String: String]
    var requirementsMet: Bool {
      verdict == "APPROVE" && !criteria.values.contains("BLOCKER")
        && QuorumReviewStatus.openRequirements(criteria).isEmpty
    }
  }

  let hasVotes: Bool
  let percent: Int
  let approvals: Int
  let expectedReviewers: Int
  let metCriteria: Int
  let totalCriteria: Int
  let blockers: Int
  let consensusReached: Bool
  let votes: [AgentVote]

  static func compute(from run: [String: Any]) -> QuorumAgreementSummary {
    let stages = run["stages"] as? [[String: Any]] ?? []
    let events = run["collaboration_events"] as? [[String: Any]] ?? []
    var latestBallots: [[String: Any]] = []
    var scoring: [String: Any] = [:]
    var approvalRatio: Double?
    var consensusReached = false

    for stage in stages.reversed() {
      let rounds = stage["rounds"] as? [[String: Any]] ?? []
      if let last = rounds.last {
        let b = last["ballots"] as? [[String: Any]] ?? []
        if !b.isEmpty {
          latestBallots = b
          let review = last["quorum"] as? [String: Any] ?? [:]
          scoring = (last["scoring"] ?? review["scoring"]) as? [String: Any] ?? [:]
          approvalRatio = last["approval_ratio"] as? Double
          consensusReached = last["consensus_reached"] as? Bool == true
          break
        }
      }
    }

    if latestBallots.isEmpty {
      var byMember: [String: [String: Any]] = [:]
      for event in events where string(event, "action") == "vote" {
        let member = string(event, "member")
        if !member.isEmpty { byMember[member] = event }
      }
      for (member, event) in byMember.sorted(by: { $0.key < $1.key }) {
        latestBallots.append([
          "member_id": member,
          "verdict": string(event, "vote", string(event, "verdict")).uppercased(),
          "criteria": event["criteria"] as? [String: String] ?? [:],
          "summary": string(event, "detail"),
        ])
      }
    }

    var votes: [AgentVote] = []
    var metSum = 0
    var totalSum = 0
    var approveSum = 0
    var blockerSum = scoring["blocker_votes"] as? Int ?? 0

    for ballot in latestBallots {
      let member = string(ballot, "member_id")
      guard !member.isEmpty else { continue }
      let verdict = string(ballot, "verdict", "PENDING").uppercased()
      let criteria = ballot["criteria"] as? [String: String] ?? [:]
      let met = criteria.values.filter { $0.uppercased() == "MET" }.count
      let total = criteria.count
      metSum += met
      totalSum += total
      if verdict == "APPROVE" { approveSum += 1 }
      if let issues = ballot["blocking_issues"] as? [[String: Any]], scoring["blocker_votes"] == nil {
        blockerSum += issues.count
      }
      votes.append(AgentVote(
        id: member,
        verdict: verdict,
        met: met,
        total: total,
        summary: string(ballot, "summary"),
        criteria: criteria
      ))
    }

    let finalMet = scoring["met_votes"] as? Int ?? metSum
    let finalExpectedVotes = scoring["expected_votes"] as? Int ?? totalSum
    let finalApprovals = scoring["whole_review_approvals"] as? Int ?? approveSum
    let finalExpectedReviewers = scoring["expected_reviewers"] as? Int ?? votes.count

    let pct: Int
    if finalExpectedVotes > 0 {
      pct = Int((Double(finalMet) / Double(finalExpectedVotes) * 100.0).rounded())
    } else if let ratio = approvalRatio {
      pct = Int((ratio * 100.0).rounded())
    } else if finalExpectedReviewers > 0 {
      pct = Int((Double(finalApprovals) / Double(finalExpectedReviewers) * 100.0).rounded())
    } else {
      pct = 0
    }

    return QuorumAgreementSummary(
      hasVotes: !votes.isEmpty,
      percent: max(0, min(100, pct)),
      approvals: finalApprovals,
      expectedReviewers: finalExpectedReviewers,
      metCriteria: finalMet,
      totalCriteria: finalExpectedVotes,
      blockers: blockerSum,
      consensusReached: consensusReached || run["reviewed"] as? Bool == true,
      votes: votes
    )
  }
}

struct QuorumMemberMark: View {
  let id: String
  let seat: [String: Any]?
  let size: CGFloat

  var body: some View {
    if id.hasPrefix("local-") {
      let model = ["model", "display_name", "name"].map { string(seat ?? [:], $0) }.first { !$0.isEmpty } ?? ""
      LocalModelMark(model: model, size: size)
    } else {
      HarnessIcon(identity: HarnessIdentity(["id": id]), size: size)
    }
  }
}

func agentDisplayName(_ id: String) -> String {
  let lower = id.lowercased()
  if lower.hasPrefix("local-write-") { return "Local AI Builder" }
  if lower.hasPrefix("local-") { return "Local AI Reviewer" }
  switch lower {
  case "superqode": return "SuperQode"
  case "antigravity", "agy": return "Google Antigravity"
  case "codex": return "OpenAI Codex"
  case "grok": return "Grok"
  case "claude": return "Claude Code"
  case "qwen", "qwen-code": return "Qwen Code"
  case "kimi", "kimi-code": return "Kimi Code"
  default: return id.capitalized
  }
}

func agentShortName(_ id: String) -> String {
  let lower = id.lowercased()
  if lower.hasPrefix("local-write-") { return "Local Builder" }
  if lower.hasPrefix("local-") { return "Local Model" }
  switch lower {
  case "superqode": return "SuperQode"
  case "antigravity", "agy": return "Antigravity"
  case "codex": return "Codex"
  case "grok": return "Grok"
  case "claude": return "Claude"
  case "qwen", "qwen-code": return "Qwen"
  case "kimi", "kimi-code": return "Kimi"
  default: return id.capitalized
  }
}

func agentTitle(_ id: String, agents: [String: [String: Any]]) -> String {
  if let seat = agents[id] {
    let model = string(seat, "model", string(seat, "display_name"))
    if !model.isEmpty { return model }
  }
  return agentDisplayName(id)
}

func agentEngineBadge(_ id: String, agents: [String: [String: Any]]) -> String? {
  guard let seat = agents[id] else { return nil }
  let label = string(seat, "engine_label")
  return label.isEmpty ? nil : label
}

func agentFloorLabel(_ id: String, agents: [String: [String: Any]]) -> String {
  if let seat = agents[id] {
    let model = string(seat, "model", string(seat, "display_name"))
    let engine = string(seat, "engine_label")
    if !model.isEmpty {
      return engine.isEmpty ? model : "\(engine) · \(model)"
    }
  }
  return agentShortName(id)
}

/// Strips accidental token or credential lines from live UI display text.
private func sanitizePublicDisplay(_ text: String) -> String {
  let sensitive = ["bearer ", "api_key=", "token=", "secret=", "password=", "oauth-callback", "client_secret"]
  let filtered = text.split(separator: "\n", omittingEmptySubsequences: false).map { line -> String in
    let lower = line.lowercased()
    if sensitive.contains(where: { lower.contains($0) }) {
      return "[redacted sensitive line]"
    }
    return String(line)
  }
  return filtered.joined(separator: "\n")
}

/// Flattens markdown syntax into clean plain prose for compact 2 to 3 line preview bubbles.
private func plainPreviewText(_ markdown: String) -> String {
  let lines = markdown
    .replacingOccurrences(of: "\r\n", with: "\n")
    .components(separatedBy: "\n")
    .map { line -> String in
      var s = line.trimmingCharacters(in: .whitespaces)
      while s.hasPrefix("#") { s.removeFirst() }
      s = s.trimmingCharacters(in: .whitespaces)
      if s.hasPrefix("- ") || s.hasPrefix("* ") { s = String(s.dropFirst(2)) }
      return s
    }
    .filter { !$0.isEmpty && !$0.hasPrefix("```") && !$0.hasPrefix("---") }
  return lines.joined(separator: " ")
    .replacingOccurrences(of: "**", with: "")
    .replacingOccurrences(of: "__", with: "")
    .replacingOccurrences(of: "`", with: "")
}

@MainActor
struct QuorumCollaborationBoard: View {
  let run: [String: Any]
  var showFeed = true
  @State private var inspectedAgent: String?

  private var agents: [String: [String: Any]] { run["agents"] as? [String: [String: Any]] ?? [:] }
  private var guest: [String: Any] { run["superagentos"] as? [String: Any] ?? [:] }
  private var events: [[String: Any]] { run["collaboration_events"] as? [[String: Any]] ?? [] }
  private var running: Bool { string(run, "status") == "running" }

  private var orderedIDs: [String] {
    let lead = agents.keys.first { string(agents[$0] ?? [:], "role") == "lead" }
    return (lead.map { [$0] } ?? []) + agents.keys.filter { $0 != lead }.sorted()
  }

  private var activeMemberIDs: Set<String> {
    guard running else { return [] }
    let workingStates: Set<String> = ["planning", "building", "revising", "reviewing", "challenging", "grading", "synthesizing", "verifying"]
    return Set(agents.compactMap { id, seat in
      let state = string(seat, "state", "idle").lowercased()
      if seat["started_at"] != nil || workingStates.contains(state) { return id }
      return nil
    })
  }

  private var debateEvents: [[String: Any]] {
    let actions = Set([
      "proposal", "peer_grade", "challenge", "synthesis", "implementation",
      "frozen_diff", "document_checks", "build_checks", "revision", "repair", "vote", "decision", "finding",
      "verification", "defect", "applied", "apply_failed", "failed",
    ])
    return events.filter { actions.contains(string($0, "action")) }
  }

  private var current: String {
    if run["can_apply"] as? Bool == true || run["applied"] as? Bool == true { return "apply" }
    let stage = string(run, "stage")
    let config = run["config"] as? [String: Any] ?? [:]
    let stages = config["stages"] as? [[String: Any]] ?? []
    let matching = stages.first { string($0, "id") == stage } ?? [:]
    let phase = string(matching, "phase", stage)
    if phase == "build" {
      let last = events.last { ["build_call", "frozen_diff"].contains(string($0, "action")) }
      if let last, string(last, "action") == "frozen_diff" { return "review" }
    }
    return phase == "qa" ? "verify" : phase
  }

  var body: some View {
    if agents.isEmpty {
      QuorumRunTeam(run: run)
    } else {
      let agreement = QuorumAgreementSummary.compute(from: run)
      let activeIDs = activeMemberIDs
      VStack(alignment: .leading, spacing: 18) {
        pipeline
        if string(run, "execution_target") == "superagentos" { superagentOSRuntimePanel }
        QuorumAgreementBanner(summary: agreement, agents: agents, running: running)

        // Animated Live Debate Roundtable
        VStack(alignment: .leading, spacing: 12) {
          HStack(spacing: 10) {
            if running && !activeIDs.isEmpty {
              DebateTypingDots()
              Text("On the floor: " + activeIDs.sorted().map { agentFloorLabel($0, agents: agents) }.joined(separator: " + "))
                .font(.system(size: 15, weight: .bold))
                .lineLimit(1)
            } else if running {
              ProgressView().controlSize(.small)
              Text("Handing off to the next agent...")
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(.secondary)
            } else {
              Label("Agent Roundtable · click any agent to inspect their full output", systemImage: "person.3.fill")
                .font(.system(size: 15, weight: .semibold))
            }
            Spacer()
            if inspectedAgent != nil {
              Button("Close output") {
                withAnimation(.spring(response: 0.32, dampingFraction: 0.85)) { inspectedAgent = nil }
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
            }
          }

          LazyVGrid(
            columns: [GridItem(.adaptive(minimum: 265), spacing: 14)],
            alignment: .leading,
            spacing: 14
          ) {
            ForEach(orderedIDs, id: \.self) { id in
              let isActive = activeIDs.contains(id)
              let someoneActive = !activeIDs.isEmpty
              let isSelected = inspectedAgent == id
              let outputs = agentOutputs(for: id)
              let lastSnippet = latestSnippet(for: id, outputs: outputs)
              let vote = agreement.votes.first { $0.id == id }

              QuorumDebateCard(
                member: id,
                seat: agents[id] ?? [:],
                running: running,
                isActiveTurn: isActive,
                receded: someoneActive && !isActive && !isSelected,
                isSelected: isSelected,
                outputCount: outputs.count,
                latestSnippet: lastSnippet,
                vote: vote,
                guestScopeTag: guestScopeTag(for: id, role: string(agents[id] ?? [:], "role", "reviewer"))
              ) {
                withAnimation(.spring(response: 0.35, dampingFraction: 0.82)) {
                  inspectedAgent = (inspectedAgent == id) ? nil : id
                }
              }
            }
          }
          .animation(.spring(response: 0.48, dampingFraction: 0.78), value: activeIDs.sorted().joined(separator: ","))
        }

        // Expandable Agent Output Inspector directly beneath the Roundtable
        if let selected = inspectedAgent {
          QuorumAgentOutputDrawer(
            member: selected,
            allMembers: orderedIDs,
            agents: agents,
            items: agentOutputs(for: selected),
            vote: agreement.votes.first { $0.id == selected },
            guestScopeTag: guestScopeTag(for: selected, role: string(agents[selected] ?? [:], "role", "reviewer")),
            onSelectMember: { next in
              withAnimation(.spring(response: 0.32, dampingFraction: 0.85)) { inspectedAgent = next }
            },
            onClose: {
              withAnimation(.spring(response: 0.32, dampingFraction: 0.85)) { inspectedAgent = nil }
            }
          )
          .transition(.opacity.combined(with: .move(edge: .top)))
        }

        // Interactive Debate Transcript
        if showFeed && !debateEvents.isEmpty {
          QuorumDebateTranscript(
            items: debateEvents,
            members: orderedIDs,
            agents: agents,
            running: running
          )
        }
      }
    }
  }

  private func agentOutputs(for member: String) -> [[String: Any]] {
    let interesting = Set(["proposal", "peer_grade", "challenge", "synthesis", "implementation", "response", "vote", "finding", "frozen_diff", "failed"])
    var list = events.filter {
      string($0, "member") == member && interesting.contains(string($0, "action"))
    }
    if list.contains(where: { string($0, "action") == "proposal" }) {
      list.removeAll { string($0, "action") == "response" && string($0, "stage") == "plan" }
    }
    return list
  }

  private func latestSnippet(for member: String, outputs: [[String: Any]]) -> String {
    guard let last = outputs.last else { return "" }
    let raw = plainPreviewText(sanitizePublicDisplay(string(last, "detail", string(last, "response"))))
      .trimmingCharacters(in: .whitespacesAndNewlines)
    if raw.count <= 110 { return raw }
    return String(raw.prefix(108)) + "..."
  }

  private func guestScopeTag(for member: String, role: String) -> String? {
    guard string(run, "execution_target") == "superagentos" else { return nil }
    let space = string(guest, "space", "quorum")
    return role == "lead" ? "SuperagentOS writer · /work/\(space)" : "SuperagentOS · OverlayFS fork"
  }

  private var pipeline: some View {
    let steps = ["plan", "build", "review", "verify", "apply"]
    let titles = ["Plan", "Build", "Cross-review", "Verify", "Apply"]
    let active = current
    let activeIndex = steps.firstIndex(of: active) ?? 0
    return HStack(spacing: 8) {
      ForEach(steps.indices, id: \.self) { i in
        if i > 0 {
          Image(systemName: "chevron.right")
            .font(.system(size: 11, weight: .semibold))
            .foregroundStyle(.secondary.opacity(0.55))
        }
        let selected = steps[i] == active
        let completed = i < activeIndex
        HStack(spacing: 6) {
          if completed {
            Image(systemName: "checkmark.circle.fill")
              .font(.system(size: 13))
              .foregroundStyle(Brand.gradient)
          } else if selected && running {
            ProgressView().controlSize(.mini)
          }
          Text(titles[i])
            .font(.system(size: 14, weight: selected ? .bold : .medium))
            .foregroundStyle(selected || completed ? Color.primary : Color.secondary)
        }
        .padding(.horizontal, 12).padding(.vertical, 7)
        .background(Color.qPanel, in: Capsule())
        .overlay(
          Capsule().strokeBorder(
            selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(completed ? 0.22 : 0.10)),
            lineWidth: selected ? 1.25 : 1
          )
        )
        .accessibilityAddTraits(selected ? .isSelected : [])
      }
      Spacer(minLength: 8)
      if active == "release" {
        Text("Release").font(.system(size: 14, weight: .bold))
      }
      Text("Round \(run["round"] as? Int ?? 1)")
        .font(.system(size: 13.5, weight: .semibold, design: .monospaced))
        .padding(.horizontal, 11).padding(.vertical, 6)
        .background(Color.qPanel, in: Capsule())
        .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))
    }
    .lineLimit(1).minimumScaleFactor(0.8)
  }

  private var latestGuestActivity: String {
    let work = activeMemberIDs.sorted().compactMap { id -> String? in
      guard let seat = agents[id], seat["started_at"] is NSNumber else { return nil }
      let action = sanitizePublicDisplay(string(seat, "current_action"))
      return action.isEmpty ? nil : agentShortName(id) + " · " + action
    }
    if !work.isEmpty { return work.joined(separator: "   ") }
    if let current = guest["current_activity"] as? [String: Any],
       !string(current, "detail").isEmpty {
      return string(current, "detail")
    }
    let guestActions = Set(["saos_push", "saos_exec", "checkpoint", "pull_diff", "ephemeral_create", "ephemeral_destroy"])
    if let last = events.last(where: { guestActions.contains(string($0, "action")) }) {
      let action = string(last, "action")
      let member = agentShortName(string(last, "member"))
      switch action {
      case "saos_push": return "Pushed filtered project snapshot into /work/" + string(guest, "space")
      case "checkpoint": return "Saved checkpoint " + string(last, "detail")
      case "saos_exec": return "Tracked guest run by \(member) inside /work/" + string(last, "space", string(guest, "space"))
      case "pull_diff": return "Pulled frozen diff from /work/" + string(guest, "space")
      case "ephemeral_create": return "Booted disposable verifier VM " + string(last, "detail")
      case "ephemeral_destroy": return "Destroyed disposable verifier VM"
      default: break
      }
    }
    return running
      ? "Bridging commands to \(string(guest, "name", "SuperagentOS")) over private VSOCK..."
      : "Completed inside isolated Linux VM /work/\(string(guest, "space"))"
  }

  private var superagentOSRuntimePanel: some View {
    let checkpoints = guest["checkpoints"] as? [String] ?? []
    let runIDs = guest["saos_run_ids"] as? [String] ?? []
    let traces = guest["saos_traces"] as? [[String: Any]] ?? []
    let machine = string(guest, "name", string(guest, "machine", "SuperagentOS"))
    let osVersion = string(guest, "os_version")
    let space = string(guest, "space", "quorum")
    let applied = run["applied"] as? Bool == true

    return VStack(alignment: .leading, spacing: 12) {
      HStack(spacing: 12) {
        HStack(spacing: 8) {
          Image(systemName: "lock.shield.fill")
            .font(.system(size: 18, weight: .semibold))
            .foregroundStyle(Brand.gradient)
          VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 8) {
              Text(running ? "Running inside SuperagentOS" : "Executed inside SuperagentOS")
                .font(.system(size: 15.5, weight: .bold))
              Text(machine + (osVersion.isEmpty ? "" : " · v\(osVersion)"))
                .font(.system(size: 12.5, weight: .semibold, design: .monospaced))
                .padding(.horizontal, 9).padding(.vertical, 3)
                .background(Color.qPanel, in: Capsule())
                .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))
              Text(QuorumMachine.badge(string(guest, "network_mode")))
                .font(.system(size: 12, weight: .semibold))
                .padding(.horizontal, 9).padding(.vertical, 3)
                .background(Color.qPanel, in: Capsule())
                .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))
            }
            Text("Private VSOCK bridge · isolated Linux guest · zero host directory mounts")
              .font(.system(size: 12.5))
              .foregroundStyle(.secondary)
          }
        }

        Spacer(minLength: 10)

        Button {
          SuperagentOSAppLauncher.openOrDownload()
        } label: {
          Label("Open SuperagentOS.app", systemImage: "arrow.up.forward.app")
            .font(.system(size: 12.5, weight: .semibold))
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)
      }

      HStack(spacing: 10) {
        guestTelemetryTile(
          icon: applied ? "checkmark.circle.fill" : "shield.lefthalf.filled",
          label: "HOST MAC CHECKOUT",
          value: applied ? "Explicitly applied" : "Untouched & protected",
          detail: applied ? "Reviewed diff applied to host repo" : "All edits sealed inside guest VM until Apply"
        )
        guestTelemetryTile(
          icon: "square.stack.3d.up.fill",
          label: "GUEST ISOLATION",
          value: "/work/\(space)",
          detail: "\(string(guest, "verifier_isolation") == "ephemeral_vm" ? "Disposable VM" : "OverlayFS forks") · \(checkpoints.count) checkpoints · \(runIDs.count) tracked runs"
        )
        guestTelemetryTile(
          icon: "terminal.fill",
          label: running ? "LIVE GUEST ACTIVITY" : "GUEST TRACE RECEIPT",
          value: latestGuestActivity,
          detail: traces.isEmpty ? "saos exec --track over VSOCK" : "\(traces.count) guest trace records exported"
        )
      }
    }
    .padding(16)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 14, style: .continuous)
        .strokeBorder(
          running ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.16)),
          lineWidth: running ? 1.25 : 1
        )
    )
  }

  private func guestTelemetryTile(icon: String, label: String, value: String, detail: String) -> some View {
    VStack(alignment: .leading, spacing: 4) {
      HStack(spacing: 5) {
        Image(systemName: icon)
          .font(.system(size: 11, weight: .semibold))
          .foregroundStyle(.secondary)
        Text(label)
          .font(.system(size: 10.5, weight: .bold, design: .monospaced))
          .foregroundStyle(.secondary)
      }
      Text(value)
        .font(.system(size: 13.5, weight: .semibold))
        .lineLimit(1)
        .textSelection(.enabled)
      Text(detail)
        .font(.system(size: 12))
        .foregroundStyle(.secondary)
        .lineLimit(1)
    }
    .padding(.horizontal, 12).padding(.vertical, 9)
    .frame(maxWidth: .infinity, alignment: .leading)
    .background(Color.primary.opacity(0.028), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
  }
}

/// Animated 3-dot speaking indicator for whichever agent currently has the floor.
@MainActor
private struct DebateTypingDots: View {
  @State private var phase = 0

  var body: some View {
    HStack(spacing: 4) {
      ForEach(0..<3, id: \.self) { index in
        Circle()
          .fill(Brand.gradient)
          .frame(width: 6, height: 6)
          .scaleEffect(phase == index ? 1.35 : 0.75)
          .opacity(phase == index ? 1.0 : 0.4)
      }
    }
    .task {
      while !Task.isCancelled {
        try? await Task.sleep(for: .milliseconds(320))
        withAnimation(.easeInOut(duration: 0.25)) {
          phase = (phase + 1) % 3
        }
      }
    }
  }
}

@MainActor
struct QuorumAgreementBanner: View {
  let summary: QuorumAgreementSummary
  var agents: [String: [String: Any]] = [:]
  let running: Bool

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack(alignment: .center, spacing: 12) {
        Image(systemName: summary.consensusReached ? "checkmark.seal.fill" : "chart.bar.doc.horizontal.fill")
          .font(.system(size: 20))
          .foregroundStyle(summary.hasVotes ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.secondary))

        VStack(alignment: .leading, spacing: 2) {
          Text(summary.hasVotes
            ? "\(summary.percent)% Panel Agreement"
            : (running ? "Agents are drafting and debating..." : "No panel ballots recorded yet"))
            .font(.system(size: 16, weight: .bold))
          if summary.hasVotes {
            let parts = [
              "\(summary.approvals)/\(max(1, summary.expectedReviewers)) approved",
              summary.totalCriteria > 0 ? "\(summary.metCriteria)/\(summary.totalCriteria) criteria met" : nil,
              "\(summary.blockers) \(summary.blockers == 1 ? "blocker" : "blockers")",
            ].compactMap { $0 }
            Text(parts.joined(separator: " · "))
              .font(.system(size: 13))
              .foregroundStyle(.secondary)
          }
        }

        Spacer()

        if summary.hasVotes {
          HStack(spacing: 8) {
            ForEach(summary.votes) { vote in
              let ok = vote.requirementsMet
              HStack(spacing: 6) {
                QuorumMemberMark(id: vote.id, seat: agents[vote.id], size: 18)
                Text(agentFloorLabel(vote.id, agents: agents)).font(.system(size: 13, weight: .semibold)).lineLimit(1)
                Text(vote.total > 0 ? "\(vote.met)/\(vote.total)" : vote.verdict.capitalized)
                  .font(.system(size: 12, weight: .bold, design: .monospaced))
                  .foregroundStyle(ok ? Color.green : Color.orange)
              }
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(Color.qPanel, in: Capsule())
              .overlay(
                Capsule().strokeBorder(
                  ok ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.orange.opacity(0.6)),
                  lineWidth: 1.2
                )
              )
            }
          }
        }
      }

      if summary.hasVotes {
        GeometryReader { geo in
          ZStack(alignment: .leading) {
            Capsule().fill(Color.primary.opacity(0.08))
            Capsule()
              .fill(summary.blockers > 0 ? AnyShapeStyle(Color.orange) : AnyShapeStyle(Brand.gradient))
              .frame(width: max(10, geo.size.width * CGFloat(summary.percent) / 100.0))
              .animation(.spring(response: 0.5, dampingFraction: 0.8), value: summary.percent)
          }
        }
        .frame(height: 8)
      }
    }
    .padding(16)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 14, style: .continuous)
        .strokeBorder(
          summary.consensusReached ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
          lineWidth: summary.consensusReached ? 1.25 : 1
        )
    )
  }
}

@MainActor
private struct QuorumDebateCard: View {
  let member: String
  let seat: [String: Any]
  let running: Bool
  let isActiveTurn: Bool
  let receded: Bool
  let isSelected: Bool
  let outputCount: Int
  let latestSnippet: String
  let vote: QuorumAgreementSummary.AgentVote?
  var guestScopeTag: String? = nil
  let onTap: () -> Void
  @State private var hovering = false
  @State private var pulsing = false

  private var liveVerb: String {
    let state = string(seat, "state", "idle").lowercased()
    switch state {
    case "planning": return "PLANNING"
    case "building": return "BUILDING"
    case "challenging": return "DEBATING"
    case "reviewing", "grading": return "REVIEWING"
    case "synthesizing": return "SYNTHESIZING"
    default: return "WORKING"
    }
  }

  var body: some View {
    let state = string(seat, "state", "idle")
    let role = string(seat, "role", "reviewer")
    let failed = ["failed", "dissent"].contains(state)
    let elapsed = Double(seat["elapsed_ms"] as? Int ?? 0) / 1000.0
    let actionText = sanitizePublicDisplay(string(seat, "current_action"))

    Button(action: onTap) {
      VStack(alignment: .leading, spacing: 12) {
        HStack(spacing: 12) {
          ZStack {
            if isActiveTurn {
              Circle()
                .stroke(Brand.gradient, lineWidth: 1.6)
                .frame(width: 58, height: 58)
                .scaleEffect(pulsing ? 1.10 : 0.98)
                .opacity(pulsing ? 0.35 : 0.90)
            }
            QuorumMemberMark(id: member, seat: seat, size: 46)
          }
          .frame(width: 58, height: 58)

          VStack(alignment: .leading, spacing: 5) {
            let modelTitle = string(seat, "model", string(seat, "display_name"))
            let engineLabel = string(seat, "engine_label")
            Text(modelTitle.isEmpty ? agentDisplayName(member) : modelTitle)
              .font(.system(size: 17, weight: .bold))
              .foregroundStyle(.primary)
              .lineLimit(1)

            HStack(spacing: 6) {
              if !engineLabel.isEmpty {
                Text(engineLabel)
                  .font(.system(size: 12, weight: .bold))
                  .foregroundStyle(.primary)
                  .padding(.horizontal, 8).padding(.vertical, 3)
                  .background(Color.qPanel, in: Capsule())
                  .overlay(Capsule().strokeBorder(Color.primary.opacity(0.22), lineWidth: 1))
              }
              Text(role == "lead" ? "Builder" : role.capitalized)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(.secondary)
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(Color.qPanel, in: Capsule())
                .overlay(Capsule().strokeBorder(Color.primary.opacity(0.16), lineWidth: 1))

              if isActiveTurn {
                HStack(spacing: 5) {
                  DebateTypingDots()
                  Text(liveVerb)
                    .font(.system(size: 11, weight: .bold))
                }
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(Color.qPanel, in: Capsule())
                .overlay(Capsule().strokeBorder(Brand.gradient, lineWidth: 1.2))
              } else if let vote {
                let ok = vote.requirementsMet
                let label = vote.verdict == "APPROVE" && !ok ? "Checks open" : vote.verdict.capitalized
                Text(vote.total > 0 ? "\(label) · \(vote.met)/\(vote.total)" : label)
                  .font(.system(size: 11, weight: .bold))
                  .foregroundStyle(ok ? Color.green : Color.orange)
                  .padding(.horizontal, 8).padding(.vertical, 3)
                  .background(Color.qPanel, in: Capsule())
                  .overlay(Capsule().strokeBorder((ok ? Color.green : Color.orange).opacity(0.6), lineWidth: 1))
              } else if failed {
                Text("Attention")
                  .font(.system(size: 11, weight: .bold))
                  .foregroundStyle(.orange)
                  .padding(.horizontal, 8).padding(.vertical, 3)
                  .background(Color.qPanel, in: Capsule())
                  .overlay(Capsule().strokeBorder(Color.orange.opacity(0.6), lineWidth: 1))
              }
            }
          }
          Spacer(minLength: 0)
        }

        // Live speech / status bubble
        VStack(alignment: .leading, spacing: 4) {
          Text(
            isActiveTurn
              ? (actionText.isEmpty ? "Working on current turn..." : actionText)
              : (!latestSnippet.isEmpty ? "\"\(latestSnippet)\"" : (actionText.isEmpty ? "Standing by" : actionText))
          )
          .font(.system(size: 13.5))
          .foregroundStyle(isActiveTurn ? .primary : .secondary)
          .lineLimit(2, reservesSpace: true)
          .multilineTextAlignment(.leading)
          if let guestScopeTag {
            HStack(spacing: 5) {
              Image(systemName: "lock.shield")
                .font(.system(size: 10.5))
              Text(guestScopeTag)
                .font(.system(size: 11, design: .monospaced))
                .lineLimit(1)
            }
            .foregroundStyle(.secondary.opacity(0.85))
            .padding(.top, 2)
          }
        }
        .padding(.horizontal, 11).padding(.vertical, 9)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 9, style: .continuous))

        HStack(spacing: 10) {
          HStack(spacing: 5) {
            Image(systemName: "clock")
              .font(.system(size: 12))
              .foregroundStyle(.secondary)
            if isActiveTurn, let started = seat["started_at"] as? Double {
              Text(Date(timeIntervalSince1970: started - elapsed), style: .timer)
                .fixedSize()
                .accessibilityLabel("Active time")
            } else {
              Text(String(format: "%.1fs", elapsed))
            }
            Text("· \(seat["calls"] as? Int ?? 0) \(seat["calls"] as? Int == 1 ? "turn" : "turns")")
              .foregroundStyle(.secondary)
          }
          .font(.system(size: 13, design: .monospaced))

          Spacer()

          HStack(spacing: 4) {
            Text(isSelected ? "Hide output" : (outputCount > 0 ? "Output (\(outputCount))" : "Inspect"))
              .font(.system(size: 13, weight: .semibold))
            Image(systemName: isSelected ? "chevron.up" : "chevron.down")
              .font(.system(size: 11, weight: .semibold))
          }
          .foregroundStyle(isSelected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary))
        }
      }
      .padding(16)
      .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
      .overlay(
        RoundedRectangle(cornerRadius: 14, style: .continuous)
          .strokeBorder(
            (isActiveTurn || isSelected)
              ? AnyShapeStyle(Brand.gradient)
              : (failed
                ? AnyShapeStyle(Color.orange.opacity(0.65))
                : AnyShapeStyle(Color.primary.opacity(hovering ? 0.28 : 0.14))),
            lineWidth: isActiveTurn ? 1.5 : (isSelected ? 1.3 : 1)
          )
      )
      .shadow(color: isActiveTurn ? Brand.purple.opacity(0.16) : .clear, radius: isActiveTurn ? 10 : 0, y: isActiveTurn ? 3 : 0)
      .scaleEffect(isActiveTurn ? 1.025 : (receded && !hovering ? 0.96 : 1.0))
      .opacity(receded && !hovering ? 0.65 : 1.0)
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .onHover { hovering = $0 }
    .onAppear {
      if isActiveTurn {
        withAnimation(.easeInOut(duration: 1.1).repeatForever(autoreverses: true)) {
          pulsing = true
        }
      }
    }
    .onChange(of: isActiveTurn) { _, active in
      if active {
        withAnimation(.easeInOut(duration: 1.1).repeatForever(autoreverses: true)) {
          pulsing = true
        }
      } else {
        withAnimation(.easeOut(duration: 0.2)) { pulsing = false }
      }
    }
    .animation(.spring(response: 0.42, dampingFraction: 0.8), value: isActiveTurn)
    .animation(.easeInOut(duration: 0.18), value: hovering)
  }
}

@MainActor
private struct QuorumAgentOutputDrawer: View {
  let member: String
  let allMembers: [String]
  let agents: [String: [String: Any]]
  let items: [[String: Any]]
  let vote: QuorumAgreementSummary.AgentVote?
  var guestScopeTag: String? = nil
  let onSelectMember: (String) -> Void
  let onClose: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 12) {
        QuorumMemberMark(id: member, seat: agents[member], size: 28)
        VStack(alignment: .leading, spacing: 2) {
          Text("\(agentFloorLabel(member, agents: agents)) · Turns & Output")
            .font(.title3.weight(.bold))
          if let guestScopeTag {
            Label(guestScopeTag, systemImage: "lock.shield")
              .font(.system(size: 12, design: .monospaced))
              .foregroundStyle(.secondary)
          }
        }
        Spacer()
        HStack(spacing: 6) {
          ForEach(allMembers, id: \.self) { id in
            let selected = id == member
            Button {
              onSelectMember(id)
            } label: {
              HStack(spacing: 5) {
                QuorumMemberMark(id: id, seat: agents[id], size: 16)
                Text(agentFloorLabel(id, agents: agents)).font(.system(size: 13, weight: selected ? .bold : .medium)).lineLimit(1)
              }
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(Color.qPanel, in: Capsule())
              .overlay(
                Capsule().strokeBorder(
                  selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
                  lineWidth: selected ? 1.6 : 1
                )
              )
            }
            .buttonStyle(.plain)
          }
        }
        Button(action: onClose) {
          Image(systemName: "xmark.circle.fill")
            .font(.system(size: 19))
            .foregroundStyle(.secondary)
        }
        .buttonStyle(.plain)
        .help("Close output drawer")
      }

      if let vote, !vote.criteria.isEmpty {
        VStack(alignment: .leading, spacing: 8) {
          Text("Evaluation scorecard (\(vote.met)/\(vote.total) criteria met)")
            .font(.system(size: 14, weight: .semibold))
          FlowLayout(spacing: 8) {
            ForEach(vote.criteria.keys.sorted(), id: \.self) { key in
              let status = vote.criteria[key] ?? "PENDING"
              let met = status.uppercased() == "MET"
              HStack(spacing: 6) {
                Image(systemName: met ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                  .foregroundStyle(met ? Color.green : Color.orange)
                Text(key.replacingOccurrences(of: "_", with: " ").capitalized)
                  .font(.system(size: 13, weight: .medium))
                Text(status.uppercased())
                  .font(.system(size: 11, weight: .bold))
                  .foregroundStyle(met ? Color.green : Color.orange)
              }
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(Color.qPanel, in: Capsule())
              .overlay(Capsule().strokeBorder(Color.primary.opacity(0.14), lineWidth: 1))
            }
          }
        }
        .padding(12)
        .background(Color.primary.opacity(0.025), in: RoundedRectangle(cornerRadius: 10))
      }

      if items.isEmpty {
        Text("No output recorded yet from \(agentFloorLabel(member, agents: agents)). Output appears here as each turn finishes.")
          .font(.system(size: 14))
          .foregroundStyle(.secondary)
          .padding(.vertical, 8)
      } else {
        VStack(alignment: .leading, spacing: 12) {
          ForEach(Array(items.enumerated()), id: \.offset) { _, item in
            let action = string(item, "action").replacingOccurrences(of: "_", with: " ").capitalized
            let stage = string(item, "stage").capitalized
            let text = sanitizePublicDisplay(string(item, "response", string(item, "detail")))
            let diff = string(item, "diff")
            VStack(alignment: .leading, spacing: 8) {
              HStack {
                Text("\(stage) · \(action)")
                  .font(.system(size: 14, weight: .bold))
                if let round = item["round"] as? Int, round > 0 {
                  Text("Round \(round)")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundStyle(.secondary)
                }
                Spacer()
                Text(String(string(item, "time").dropFirst(11).prefix(8)) + " UTC")
                  .font(.caption.monospaced())
                  .foregroundStyle(.secondary)
              }
              if !text.isEmpty {
                ScrollView {
                  ResponseDocument(text: text)
                    .padding(.vertical, 4)
                }
                .frame(maxHeight: 340)
              }
              if !diff.isEmpty {
                DisclosureGroup("Diff (\((item["files_changed"] as? [String])?.count ?? 0) files)") {
                  ResponseCodeBlock(language: "diff", code: diff)
                    .padding(.top, 6)
                }
              }
            }
            .padding(14)
            .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.primary.opacity(0.12)))
          }
        }
      }
    }
    .padding(18)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Brand.gradient, lineWidth: 1.25))
  }
}

@MainActor
private struct QuorumDebateTranscript: View {
  let items: [[String: Any]]
  let members: [String]
  let agents: [String: [String: Any]]
  let running: Bool
  @State private var filterMember = ""
  @State private var showAll = false

  private var filtered: [[String: Any]] {
    guard !filterMember.isEmpty else { return items }
    return items.filter { string($0, "member") == filterMember }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 10) {
        Label("Live Debate", systemImage: "bubble.left.and.bubble.right.fill")
          .font(.title3.weight(.bold))
        Text("\(filtered.count) turns")
          .font(.system(size: 13)).foregroundStyle(.secondary)
        Spacer()
        HStack(spacing: 6) {
          filterChip("All", id: "")
          ForEach(members, id: \.self) { id in
            filterChip(agentTitle(id, agents: agents), id: id)
          }
        }
        if filtered.count > 6 {
          Button(showAll ? "Latest 6" : "Show all \(filtered.count)") { showAll.toggle() }
            .buttonStyle(.bordered)
            .controlSize(.regular)
        }
      }

      let start = showAll ? 0 : max(0, filtered.count - 6)
      ForEach(start..<filtered.count, id: \.self) { index in
        QuorumDebateMessageCard(
          event: filtered[index],
          agents: agents,
          isLatestLive: running && index == filtered.count - 1
        )
      }
    }
    .padding(18)
    .outlinedSurface(radius: 14)
  }

  private func filterChip(_ title: String, id: String) -> some View {
    let selected = filterMember == id
    return Button {
      filterMember = id
    } label: {
      HStack(spacing: 5) {
        if !id.isEmpty {
          QuorumMemberMark(id: id, seat: agents[id], size: 15)
        }
        Text(title).font(.system(size: 12.5, weight: selected ? .bold : .medium)).lineLimit(1)
      }
      .padding(.horizontal, 10).padding(.vertical, 5)
      .background(Color.qPanel, in: Capsule())
      .overlay(
        Capsule().strokeBorder(
          selected ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.14)),
          lineWidth: selected ? 1.2 : 1
        )
      )
    }
    .buttonStyle(.plain)
  }
}

@MainActor
private struct QuorumDebateMessageCard: View {
  let event: [String: Any]
  let agents: [String: [String: Any]]
  let isLatestLive: Bool
  @State private var expanded = false

  private func actionVerb(_ action: String, draft: String) -> String {
    switch action {
    case "proposal": return "proposed a plan"
    case "challenge": return draft.isEmpty ? "challenged peer proposals" : "challenged \(agentFloorLabel(draft, agents: agents))'s draft"
    case "peer_grade": return draft.isEmpty ? "graded a draft" : "graded \(agentFloorLabel(draft, agents: agents))'s draft"
    case "synthesis": return "synthesized the shared plan"
    case "implementation": return "implemented changes"
    case "frozen_diff": return "published a frozen candidate diff"
    case "vote": return "cast a ballot"
    case "decision": return "recorded panel decision"
    case "finding": return "flagged a review finding"
    case "verification": return "completed verification checks"
    case "applied": return "applied changes to checkout"
    case "failed": return "reported a failure"
    default: return action.replacingOccurrences(of: "_", with: " ")
    }
  }

  var body: some View {
    let member = string(event, "member")
    let action = string(event, "action")
    let draft = string(event, "draft")
    let verdict = string(event, "vote", string(event, "verdict")).capitalized
    let fullText = sanitizePublicDisplay(string(event, "response", string(event, "detail")))
    let diff = string(event, "diff")
    let longText = fullText.count > 260 || !diff.isEmpty

    VStack(alignment: .leading, spacing: 9) {
      HStack(spacing: 10) {
        if !member.isEmpty {
          QuorumMemberMark(id: member, seat: agents[member], size: 26)
          Text(agentFloorLabel(member, agents: agents))
            .font(.system(size: 15, weight: .bold))
            .lineLimit(1)
        }
        Text(actionVerb(action, draft: draft))
          .font(.system(size: 14, weight: .medium))
          .foregroundStyle(.secondary)
        Spacer()
        if let number = event["round"] as? Int, number > 0 {
          Text("Round \(number)").font(.caption.monospaced()).foregroundStyle(.secondary)
        }
        if !verdict.isEmpty {
          let positive = ["Approve", "Passed", "Completed"].contains(verdict)
          Text(verdict)
            .font(.system(size: 12, weight: .bold))
            .foregroundStyle(positive ? Color.green : Color.orange)
            .padding(.horizontal, 9).padding(.vertical, 3)
            .background(Color.qPanel, in: Capsule())
            .overlay(Capsule().strokeBorder((positive ? Color.green : Color.orange).opacity(0.6), lineWidth: 1))
        }
        Text(String(string(event, "time").dropFirst(11).prefix(8)))
          .font(.caption.monospaced())
          .foregroundStyle(.secondary)
      }

      if !fullText.isEmpty {
        if expanded {
          ResponseDocument(text: fullText)
            .padding(.top, 2)
        } else {
          Text(plainPreviewText(fullText))
            .font(.system(size: 14))
            .foregroundStyle(.primary.opacity(0.9))
            .lineLimit(3)
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
      }

      if expanded && !diff.isEmpty {
        ResponseCodeBlock(language: "diff", code: diff)
      }

      if longText {
        Button {
          withAnimation(.easeInOut(duration: 0.2)) { expanded.toggle() }
        } label: {
          Label(expanded ? "Collapse" : "Read full turn",
                systemImage: expanded ? "chevron.up" : "chevron.down")
            .font(.system(size: 13, weight: .semibold))
        }
        .buttonStyle(.link)
      }
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 11, style: .continuous)
        .strokeBorder(
          isLatestLive ? AnyShapeStyle(Brand.gradient) : AnyShapeStyle(Color.primary.opacity(0.12)),
          lineWidth: isLatestLive ? 1.25 : 1
        )
    )
  }
}
