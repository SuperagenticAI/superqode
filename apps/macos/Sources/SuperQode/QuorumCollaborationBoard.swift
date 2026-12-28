import SwiftUI

/// Summarizes live consensus and per-agent agreement scores from a Quorum run.
struct QuorumAgreementSummary {
  struct AgentVote: Identifiable {
    let id: String
    let verdict: String
    let met: Int
    let total: Int
    let summary: String
    let criteria: [String: String]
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

    // While a stage is still mid-round, pull live votes from collaboration_events.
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
    let workingStates: Set<String> = ["planning", "building", "reviewing", "challenging", "grading", "synthesizing", "verifying"]
    return Set(agents.compactMap { id, seat in
      let state = string(seat, "state", "idle").lowercased()
      if seat["started_at"] != nil || workingStates.contains(state) { return id }
      return nil
    })
  }

  private var handoffs: [[String: Any]] {
    let actions = Set(["proposal", "peer_grade", "challenge", "synthesis", "implementation", "frozen_diff",
                       "revision", "repair", "vote", "decision", "finding", "verification", "defect",
                       "applied", "apply_failed", "failed"])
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
      VStack(alignment: .leading, spacing: 16) {
        pipeline
        if string(run, "execution_target") == "superagentos" { isolation }
        QuorumAgreementBanner(summary: agreement, running: running)

        // Animated Active-Turn Spotlight Arena
        VStack(alignment: .leading, spacing: 10) {
          HStack {
            Label(
              running
                ? (activeIDs.isEmpty ? "Coordinating next turn" : "Active on stage: " + activeIDs.sorted().map(agentDisplayName).joined(separator: ", "))
                : "Agent team · click any agent to inspect output",
              systemImage: running ? "waveform.circle.fill" : "person.3.fill"
            )
            .font(.system(size: 15, weight: .semibold))
            .foregroundStyle(running ? Color.teal : Color.primary)
            Spacer()
            if inspectedAgent != nil {
              Button("Hide output") {
                withAnimation(.spring(response: 0.32, dampingFraction: 0.85)) { inspectedAgent = nil }
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
            }
          }

          LazyVGrid(
            columns: [GridItem(.adaptive(minimum: 255), spacing: 14)],
            alignment: .leading,
            spacing: 14
          ) {
            ForEach(orderedIDs, id: \.self) { id in
              let isActive = activeIDs.contains(id)
              let someoneActive = !activeIDs.isEmpty
              let isSelected = inspectedAgent == id
              let outputCount = agentOutputs(for: id).count
              let vote = agreement.votes.first { $0.id == id }
              QuorumSpotlightCard(
                member: id,
                seat: agents[id] ?? [:],
                running: running,
                isActiveTurn: isActive,
                receded: someoneActive && !isActive && !isSelected,
                isSelected: isSelected,
                outputCount: outputCount,
                vote: vote
              ) {
                withAnimation(.spring(response: 0.35, dampingFraction: 0.82)) {
                  inspectedAgent = (inspectedAgent == id) ? nil : id
                }
              }
            }
          }
          .animation(.spring(response: 0.45, dampingFraction: 0.78), value: activeIDs.sorted().joined(separator: ","))
        }

        // Expandable Agent Output Inspector right under the arena
        if let selected = inspectedAgent {
          QuorumAgentOutputDrawer(
            member: selected,
            allMembers: orderedIDs,
            items: agentOutputs(for: selected),
            vote: agreement.votes.first { $0.id == selected },
            onSelectMember: { next in
              withAnimation(.spring(response: 0.32, dampingFraction: 0.85)) { inspectedAgent = next }
            },
            onClose: {
              withAnimation(.spring(response: 0.32, dampingFraction: 0.85)) { inspectedAgent = nil }
            }
          )
          .transition(.opacity.combined(with: .move(edge: .top)))
        }

        if showFeed && !handoffs.isEmpty {
          QuorumConversationFeed(items: handoffs)
        }
      }
    }
  }

  private func agentOutputs(for member: String) -> [[String: Any]] {
    let interesting = Set(["proposal", "peer_grade", "challenge", "synthesis", "implementation", "response", "vote", "finding", "frozen_diff", "failed"])
    var list = events.filter {
      string($0, "member") == member && interesting.contains(string($0, "action"))
    }
    // Deduplicate adjacent identical response + proposal pairs so reading feels clean.
    if list.contains(where: { string($0, "action") == "proposal" }) {
      list.removeAll { string($0, "action") == "response" && string($0, "stage") == "plan" }
    }
    return list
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
            .foregroundStyle(.secondary.opacity(0.6))
        }
        let selected = steps[i] == active
        let completed = i < activeIndex
        HStack(spacing: 5) {
          if completed {
            Image(systemName: "checkmark.circle.fill")
              .font(.system(size: 13))
              .foregroundStyle(.teal)
          } else if selected && running {
            ProgressView().controlSize(.mini)
          }
          Text(titles[i])
            .font(.system(size: 14, weight: selected ? .bold : .medium))
            .foregroundStyle(selected ? Color.teal : completed ? Color.primary : Color.secondary)
        }
        .padding(.horizontal, 12).padding(.vertical, 7)
        .background(Color.teal.opacity(selected ? 0.16 : completed ? 0.06 : 0), in: Capsule())
        .overlay(Capsule().strokeBorder(Color.teal.opacity(selected ? 0.5 : 0), lineWidth: 1))
        .accessibilityAddTraits(selected ? .isSelected : [])
      }
      Spacer(minLength: 8)
      if active == "release" {
        Text("Release").font(.system(size: 14, weight: .bold)).foregroundStyle(.teal)
      }
      Text("Round \(run["round"] as? Int ?? 1)")
        .font(.system(size: 14, weight: .semibold, design: .monospaced))
        .padding(.horizontal, 10).padding(.vertical, 5)
        .background(Color.primary.opacity(0.06), in: Capsule())
    }
    .lineLimit(1).minimumScaleFactor(0.8)
  }

  private var isolation: some View {
    let checkpoint = (guest["checkpoints"] as? [String])?.last
    let machine = string(guest, "name", string(guest, "machine"))
    return HStack(spacing: 14) {
      Label(machine.isEmpty ? "SuperagentOS" : machine, systemImage: "lock.shield.fill")
        .font(.system(size: 14, weight: .bold))
        .foregroundStyle(.indigo)
      Text("/work/" + string(guest, "space"))
        .font(.system(size: 13, design: .monospaced))
        .textSelection(.enabled)
      Text(QuorumMachine.badge(string(guest, "network_mode")))
        .font(.system(size: 12, weight: .semibold))
        .padding(.horizontal, 9).padding(.vertical, 4)
        .background(Color.primary.opacity(0.07), in: Capsule())
      Text(string(guest, "verifier_isolation") == "ephemeral_vm" ? "Disposable VM" : "Overlay fork")
        .font(.system(size: 13)).foregroundStyle(.secondary)
      Spacer()
      if let checkpoint {
        Label(checkpoint, systemImage: "bookmark")
          .font(.system(size: 12, design: .monospaced))
          .foregroundStyle(.secondary)
          .textSelection(.enabled)
      }
    }
    .padding(.horizontal, 14).padding(.vertical, 10)
    .background(Color.indigo.opacity(0.09), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Color.indigo.opacity(0.22)))
  }
}

func agentDisplayName(_ id: String) -> String {
  switch id.lowercased() {
  case "superqode": return "SuperQode"
  case "antigravity", "agy": return "Antigravity"
  case "codex": return "Codex"
  case "grok": return "Grok"
  case "claude": return "Claude"
  default: return id.capitalized
  }
}

@MainActor
struct QuorumAgreementBanner: View {
  let summary: QuorumAgreementSummary
  let running: Bool

  var body: some View {
    let tint: Color = !summary.hasVotes
      ? (running ? .indigo : .secondary)
      : (summary.blockers > 0 ? .orange : summary.percent >= 80 ? .green : .orange)
    VStack(alignment: .leading, spacing: 10) {
      HStack(alignment: .center, spacing: 12) {
        Image(systemName: summary.consensusReached ? "checkmark.seal.fill" : "chart.bar.doc.horizontal.fill")
          .font(.system(size: 20))
          .foregroundStyle(tint)
        VStack(alignment: .leading, spacing: 2) {
          Text(summary.hasVotes ? "\(summary.percent)% Panel Agreement" : (running ? "Gathering agent proposals and votes..." : "No ballots recorded yet"))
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
              let ok = vote.verdict == "APPROVE"
              let vt: Color = ok ? .green : .orange
              HStack(spacing: 6) {
                HarnessIcon(identity: HarnessIdentity(["id": vote.id]), size: 18)
                Text(agentDisplayName(vote.id)).font(.system(size: 13, weight: .semibold))
                Text(vote.total > 0 ? "\(vote.met)/\(vote.total)" : vote.verdict.capitalized)
                  .font(.system(size: 12, weight: .bold, design: .monospaced))
                  .foregroundStyle(vt)
              }
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(vt.opacity(0.12), in: Capsule())
            }
          }
        }
      }

      if summary.hasVotes {
        GeometryReader { geo in
          ZStack(alignment: .leading) {
            Capsule().fill(Color.primary.opacity(0.08))
            Capsule()
              .fill(tint)
              .frame(width: max(8, geo.size.width * CGFloat(summary.percent) / 100.0))
              .animation(.spring(response: 0.5, dampingFraction: 0.8), value: summary.percent)
          }
        }
        .frame(height: 9)
      }
    }
    .padding(14)
    .background(tint.opacity(0.06), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(tint.opacity(0.20)))
  }
}

@MainActor
private struct QuorumSpotlightCard: View {
  let member: String
  let seat: [String: Any]
  let running: Bool
  let isActiveTurn: Bool
  let receded: Bool
  let isSelected: Bool
  let outputCount: Int
  let vote: QuorumAgreementSummary.AgentVote?
  let onTap: () -> Void
  @State private var hovering = false
  @State private var pulsing = false

  var body: some View {
    let state = string(seat, "state", "idle")
    let role = string(seat, "role", "reviewer")
    let tint: Color = ["failed", "dissent"].contains(state)
      ? .orange
      : (state == "approved" || vote?.verdict == "APPROVE"
        ? .green
        : (isActiveTurn ? .teal : (role == "lead" ? .indigo : .teal)))
    let elapsed = Double(seat["elapsed_ms"] as? Int ?? 0) / 1000.0

    Button(action: onTap) {
      VStack(alignment: .leading, spacing: 12) {
        HStack(spacing: 12) {
          ZStack {
            if isActiveTurn {
              Circle()
                .stroke(tint.opacity(pulsing ? 0.25 : 0.75), lineWidth: 2.5)
                .frame(width: 54, height: 54)
                .scaleEffect(pulsing ? 1.12 : 0.98)
              Circle()
                .fill(tint.opacity(0.14))
                .frame(width: 50, height: 50)
            }
            HarnessIcon(
              identity: HarnessIdentity(["id": member.hasPrefix("local-") ? "ollama" : member]),
              size: 42
            )
          }
          .frame(width: 54, height: 54)

          VStack(alignment: .leading, spacing: 4) {
            Text(agentDisplayName(member))
              .font(.system(size: 17, weight: .bold))
              .foregroundStyle(.primary)
              .lineLimit(1)
            HStack(spacing: 6) {
              Text(role == "lead" ? "Builder" : role.capitalized)
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(role == "lead" ? Color.indigo : Color.teal)
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background((role == "lead" ? Color.indigo : Color.teal).opacity(0.12), in: Capsule())

              if isActiveTurn {
                HStack(spacing: 4) {
                  Image(systemName: "circle.fill")
                    .font(.system(size: 7))
                    .foregroundStyle(.teal)
                    .symbolEffect(.pulse, options: .repeating, isActive: true)
                  Text("WORKING")
                    .font(.system(size: 11, weight: .bold))
                    .foregroundStyle(.teal)
                }
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(Color.teal.opacity(0.14), in: Capsule())
              } else if let vote {
                let ok = vote.verdict == "APPROVE"
                Text(vote.total > 0 ? "\(vote.verdict.capitalized) · \(vote.met)/\(vote.total)" : vote.verdict.capitalized)
                  .font(.system(size: 11, weight: .bold))
                  .foregroundStyle(ok ? Color.green : Color.orange)
                  .padding(.horizontal, 8).padding(.vertical, 3)
                  .background((ok ? Color.green : Color.orange).opacity(0.14), in: Capsule())
              }
            }
          }
          Spacer(minLength: 0)
        }

        Text(
          string(seat, "current_action").isEmpty
            ? (isActiveTurn ? "Working on current turn..." : state.capitalized)
            : string(seat, "current_action")
        )
        .font(.system(size: 14))
        .foregroundStyle(isActiveTurn ? .primary : .secondary)
        .lineLimit(2, reservesSpace: true)
        .multilineTextAlignment(.leading)

        Divider()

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
          .foregroundStyle(isSelected ? tint : .primary)
        }
      }
      .padding(16)
      .background(
        isActiveTurn
          ? tint.opacity(0.12)
          : (isSelected ? tint.opacity(0.09) : Color.primary.opacity(0.035)),
        in: RoundedRectangle(cornerRadius: 14, style: .continuous)
      )
      .overlay(
        RoundedRectangle(cornerRadius: 14, style: .continuous)
          .strokeBorder(
            isActiveTurn
              ? tint.opacity(0.85)
              : (isSelected ? tint.opacity(0.65) : Color.primary.opacity(hovering ? 0.24 : 0.12)),
            lineWidth: isActiveTurn ? 2.2 : (isSelected ? 1.8 : 1)
          )
      )
      .shadow(color: isActiveTurn ? tint.opacity(0.22) : .clear, radius: isActiveTurn ? 12 : 0, y: isActiveTurn ? 4 : 0)
      .scaleEffect(isActiveTurn ? 1.02 : (receded && !hovering ? 0.96 : 1.0))
      .opacity(receded && !hovering ? 0.68 : 1.0)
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
    .animation(.spring(response: 0.4, dampingFraction: 0.8), value: isActiveTurn)
    .animation(.easeInOut(duration: 0.18), value: hovering)
  }
}

@MainActor
private struct QuorumAgentOutputDrawer: View {
  let member: String
  let allMembers: [String]
  let items: [[String: Any]]
  let vote: QuorumAgreementSummary.AgentVote?
  let onSelectMember: (String) -> Void
  let onClose: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 12) {
        HarnessIcon(identity: HarnessIdentity(["id": member]), size: 28)
        Text("\(agentDisplayName(member)) output")
          .font(.title3.weight(.bold))
        Spacer()
        HStack(spacing: 6) {
          ForEach(allMembers, id: \.self) { id in
            Button {
              onSelectMember(id)
            } label: {
              HStack(spacing: 5) {
                HarnessIcon(identity: HarnessIdentity(["id": id]), size: 16)
                Text(agentDisplayName(id)).font(.system(size: 13, weight: id == member ? .bold : .medium))
              }
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background(id == member ? Color.teal.opacity(0.16) : Color.primary.opacity(0.05), in: Capsule())
            }
            .buttonStyle(.plain)
          }
        }
        Button(action: onClose) {
          Image(systemName: "xmark.circle.fill")
            .font(.system(size: 18))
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
              HStack(spacing: 5) {
                Image(systemName: met ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                  .foregroundStyle(met ? Color.green : Color.orange)
                Text(key.replacingOccurrences(of: "_", with: " ").capitalized)
                  .font(.system(size: 13, weight: .medium))
                Text(status.uppercased())
                  .font(.system(size: 11, weight: .bold))
                  .foregroundStyle(met ? Color.green : Color.orange)
              }
              .padding(.horizontal, 10).padding(.vertical, 5)
              .background((met ? Color.green : Color.orange).opacity(0.10), in: Capsule())
            }
          }
        }
        .padding(12)
        .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 10))
      }

      if items.isEmpty {
        Text("No output recorded yet from \(agentDisplayName(member)). Output appears here as each turn finishes.")
          .font(.system(size: 14))
          .foregroundStyle(.secondary)
          .padding(.vertical, 8)
      } else {
        VStack(alignment: .leading, spacing: 12) {
          ForEach(Array(items.enumerated()), id: \.offset) { _, item in
            let action = string(item, "action").replacingOccurrences(of: "_", with: " ").capitalized
            let stage = string(item, "stage").capitalized
            let text = string(item, "response", string(item, "detail"))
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
                  Text(text)
                    .font(.system(size: 14))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxHeight: 240)
              }
              if !diff.isEmpty {
                DisclosureGroup("Diff (\((item["files_changed"] as? [String])?.count ?? 0) files)") {
                  ScrollView([.horizontal, .vertical]) {
                    Text(diff)
                      .font(.system(size: 13, design: .monospaced))
                      .textSelection(.enabled)
                      .frame(maxWidth: .infinity, alignment: .leading)
                  }
                  .frame(maxHeight: 220)
                }
              }
            }
            .padding(14)
            .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.primary.opacity(0.08)))
          }
        }
      }
    }
    .padding(18)
    .background(Color.primary.opacity(0.025), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Color.teal.opacity(0.35), lineWidth: 1.5))
  }
}

@MainActor
private struct QuorumConversationFeed: View {
  let items: [[String: Any]]
  @State private var showAll = false

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Label("Team discussion", systemImage: "bubble.left.and.bubble.right.fill")
          .font(.title3.weight(.semibold))
        Text("\(items.count) updates")
          .font(.system(size: 13)).foregroundStyle(.secondary)
        Spacer()
        if items.count > 6 {
          Button(showAll ? "Show latest 6" : "Show all \(items.count)") { showAll.toggle() }
            .buttonStyle(.bordered)
            .controlSize(.regular)
        }
      }
      let start = showAll ? 0 : max(0, items.count - 6)
      ForEach(start..<items.count, id: \.self) { index in
        QuorumDiscussionCard(event: items[index])
      }
    }
    .padding(16)
    .outlinedSurface(radius: 14)
  }
}

@MainActor
private struct QuorumDiscussionCard: View {
  let event: [String: Any]
  @State private var expanded = false

  var body: some View {
    let member = string(event, "member")
    let action = string(event, "action")
    let verdict = string(event, "vote", string(event, "verdict")).capitalized
    let fullText = string(event, "response", string(event, "detail"))
    let diff = string(event, "diff")
    let longText = fullText.count > 260 || !diff.isEmpty

    VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 10) {
        if !member.isEmpty {
          HarnessIcon(identity: HarnessIdentity(["id": member]), size: 24)
          Text(agentDisplayName(member))
            .font(.system(size: 15, weight: .bold))
        }
        Text(string(event, "stage").capitalized + " · " + action.replacingOccurrences(of: "_", with: " ").capitalized)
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
            .background((positive ? Color.green : Color.orange).opacity(0.14), in: Capsule())
        }
        Text(String(string(event, "time").dropFirst(11).prefix(8)))
          .font(.caption.monospaced())
          .foregroundStyle(.secondary)
      }

      if !fullText.isEmpty {
        Text(fullText)
          .font(.system(size: 14))
          .foregroundStyle(.primary.opacity(0.88))
          .lineLimit(expanded ? nil : 3)
          .textSelection(.enabled)
          .frame(maxWidth: .infinity, alignment: .leading)
      }

      if expanded && !diff.isEmpty {
        ScrollView([.horizontal, .vertical]) {
          Text(diff)
            .font(.system(size: 13, design: .monospaced))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxHeight: 220)
        .padding(10)
        .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 8))
      }

      if longText {
        Button {
          withAnimation(.easeInOut(duration: 0.2)) { expanded.toggle() }
        } label: {
          Label(expanded ? "Collapse output" : "Expand full output",
                systemImage: expanded ? "chevron.up" : "chevron.down")
            .font(.system(size: 13, weight: .semibold))
        }
        .buttonStyle(.link)
      }
    }
    .padding(14)
    .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 11, style: .continuous))
    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).strokeBorder(Color.primary.opacity(0.08)))
  }
}
