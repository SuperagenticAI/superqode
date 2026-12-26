import SwiftUI

/// Unified Factory Attention Inbox aggregating gates, questions, SuperGauge releases,
/// and Learn proposals across runs—with one-click Ship-to-Main (Amp) and GitHub PR delivery.
struct FactoryInboxView: View {
  @EnvironmentObject var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  var active: Bool = true
  @State private var ownerName = NSFullUserName().isEmpty ? NSUserName() : NSFullUserName()
  @State private var pushOnDeliver = false
  @State private var teamReviews = false

  private var buckets: [String: [[String: Any]]] {
    library.inbox["buckets"] as? [String: [[String: Any]]] ?? [:]
  }
  private var counts: [String: Int] {
    library.inbox["counts"] as? [String: Int] ?? [:]
  }
  private var total: Int {
    library.inbox["total"] as? Int ?? 0
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        headerCard
        if total == 0 {
          emptyStateCard
        } else {
          bucketSection(
            id: "needs_gate",
            title: "Gate Approvals",
            subtitle: "Paused stages awaiting human go/no-go before continuing",
            symbol: "hand.raised.fill",
            tint: .orange
          )
          bucketSection(
            id: "needs_release",
            title: "SuperGauge Releases",
            subtitle: "Verified candidates ready for Ship-to-Main (Amp), Show, or GitHub PR (Ask)",
            symbol: "checkmark.shield.fill",
            tint: Color(red: 0.14, green: 0.64, blue: 0.42)
          )
          bucketSection(
            id: "needs_answer",
            title: "Needs Answer / Triage",
            subtitle: "Stages that paused or failed and need human guidance",
            symbol: "questionmark.bubble.fill",
            tint: Brand.pink
          )
          bucketSection(
            id: "learn_proposals",
            title: "Learn Proposals",
            subtitle: "Guarded workflow or skill edits verified on held-out replay",
            symbol: "sparkles",
            tint: Brand.purple
          )
          bucketSection(
            id: "trace_findings",
            title: "SuperTrace Findings",
            subtitle: "Recurring failures, stalled stages, and verification holds",
            symbol: "waveform.path.ecg",
            tint: .orange
          )
        }
      }
      .padding(.bottom, 20)
    }
    .task(id: active) {
      guard active else { return }
      await library.refreshInbox(app.engine)
    }
    .sheet(isPresented: $teamReviews) {
      FactoryTeamReviewSheet(library: library, project: library.project)
        .environmentObject(app)
    }
    .onChange(of: library.project) { _, _ in teamReviews = false }
  }

  private var headerCard: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack(alignment: .center, spacing: 12) {
        VStack(alignment: .leading, spacing: 3) {
          Text("Attention Inbox")
            .font(.title3.weight(.bold))
          Text("Every decision requiring your taste or sign-off, backed by SuperGauge verification.")
            .font(.caption)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        Spacer(minLength: 12)
        Button("Team reviews", systemImage: "person.2") { teamReviews = true }
          .buttonStyle(.bordered).fixedSize()
        Button {
          Task { await library.proposeLearnUpdate(app.engine) }
        } label: {
          Label("Propose Learn", systemImage: "sparkles")
        }
        .buttonStyle(.bordered)
        .fixedSize()
        .disabled(library.busy)
        Button {
          Task { await library.refreshInbox(app.engine) }
        } label: {
          Label(library.inboxLoading ? "Refreshing…" : "Refresh", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .fixedSize()
        .disabled(library.inboxLoading)
      }

      HStack(spacing: 10) {
        kpiPill(label: "Gates", count: counts["needs_gate"] ?? 0, tint: .orange)
        kpiPill(label: "Releases", count: counts["needs_release"] ?? 0, tint: Color(red: 0.14, green: 0.64, blue: 0.42))
        kpiPill(label: "Needs Answer", count: counts["needs_answer"] ?? 0, tint: Brand.pink)
        kpiPill(label: "Learn", count: counts["learn_proposals"] ?? 0, tint: Brand.purple)
        Spacer()
        HStack(spacing: 6) {
          Text("Owner").font(.caption2).foregroundStyle(.secondary)
          TextField("Accountable owner", text: $ownerName).controlSize(.large)
            .textFieldStyle(.roundedBorder)
            .frame(width: 150)
          Toggle("Push remote", isOn: $pushOnDeliver)
            .toggleStyle(.checkbox)
            .font(.caption)
        }
      }
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 14, style: .continuous)
        .stroke(Color.primary.opacity(0.08), lineWidth: 1)
    )
  }

  private var emptyStateCard: some View {
    VStack(spacing: 10) {
      Image(systemName: "tray.fill")
        .font(.system(size: 28))
        .foregroundStyle(Brand.purple)
      Text("Inbox Zero")
        .font(.headline)
      Text("No Factory runs are waiting on gates, answers, or SuperGauge release sign-off.")
        .font(.caption)
        .foregroundStyle(.secondary)
      HStack(spacing: 10) {
        Button("Open Runs") { library.navigation.select("Runs") }
          .buttonStyle(.borderedProminent)
        Button("Configure Workflow") { library.navigation.select("Workflow") }
          .buttonStyle(.bordered)
      }
      .padding(.top, 4)
    }
    .frame(maxWidth: .infinity)
    .padding(28)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
  }

  @ViewBuilder
  private func bucketSection(
    id: String,
    title: String,
    subtitle: String,
    symbol: String,
    tint: Color
  ) -> some View {
    let items = buckets[id] ?? []
    if !items.isEmpty {
      VStack(alignment: .leading, spacing: 10) {
        HStack(spacing: 8) {
          Image(systemName: symbol).foregroundStyle(tint)
          Text(title).font(.headline)
          Text("\(items.count)")
            .font(.caption2.weight(.bold))
            .padding(.horizontal, 7)
            .padding(.vertical, 2)
            .background(tint.opacity(0.14), in: Capsule())
            .foregroundStyle(tint)
          Spacer()
          Text(subtitle).font(.caption).foregroundStyle(.secondary)
        }
        ForEach(Array(items.enumerated()), id: \.offset) { _, item in
          inboxItemCard(item)
        }
      }
    }
  }

  private func inboxItemCard(_ item: [String: Any]) -> some View {
    let woID = string(item, "work_order_id")
    let bucket = string(item, "bucket")
    let verdictRaw = string(item, "verdict")
    let risk = string(item, "merge_risk")
    let deliveryMode = string(item, "delivery_mode", "local_apply")

    return VStack(alignment: .leading, spacing: 8) {
      HStack(alignment: .center, spacing: 8) {
        Text(string(item, "title"))
          .font(.subheadline.weight(.semibold))
        if !string(item, "origin_kind").isEmpty {
          Text(FactoryOrigin.line(string(item, "origin_kind"), locator: string(item, "origin_locator")))
            .font(.caption2)
            .foregroundStyle(.secondary)
            .lineLimit(1)
        }
        if !verdictRaw.isEmpty {
          SuperGaugeBadge(verdict: SuperGaugeVerdict(raw: verdictRaw), showWordmark: true)
        }
        if !risk.isEmpty {
          Text("Risk: \(risk.uppercased())")
            .font(.system(size: 10, weight: .semibold))
            .padding(.horizontal, 7)
            .padding(.vertical, 2)
            .background(Color.primary.opacity(0.06), in: Capsule())
        }
        if bucket != "learn_proposals" && bucket != "trace_findings" {
          Text(deliveryModeLabel(deliveryMode))
            .font(.system(size: 10, weight: .medium))
            .foregroundStyle(.secondary)
            .padding(.horizontal, 7)
            .padding(.vertical, 2)
            .background(Color.primary.opacity(0.05), in: Capsule())
        }
        Spacer()
        if !woID.isEmpty {
          Text(woID)
            .font(.caption2.monospaced())
            .foregroundStyle(.secondary)
        }
      }

      if !string(item, "goal").isEmpty {
        Text(string(item, "goal"))
          .font(.caption)
          .lineLimit(2)
      }
      if !string(item, "origin_note").isEmpty {
        Text(string(item, "origin_note"))
          .font(.caption2)
          .foregroundStyle(.secondary)
          .lineLimit(2)
      }
      if !string(item, "detail").isEmpty {
        Text(string(item, "detail"))
          .font(.caption2)
          .foregroundStyle(.secondary)
          .lineLimit(3)
      }

      HStack(spacing: 8) {
        if !woID.isEmpty {
          Button("Inspect trace") {
            if let ref = (item["evidence"] as? [[String: Any]])?.first, bucket == "trace_findings" {
              library.openObservation(ref, source: string(item, "source"))
            } else {
              library.openWorkOrderTrace(woID, stage: string(item, "task_id"), receipt: string(item, "receipt_id"))
            }
          }
          .buttonStyle(.bordered)
        }
        if bucket == "trace_findings" {
          Button("Review findings") { library.navigation.select("TraceFindings") }
            .buttonStyle(.bordered)
        }
        if bucket == "needs_gate" && !woID.isEmpty {
          Button {
            library.run = woID
            library.navigation.select("Runs")
          } label: {
            Label("Review Gate", systemImage: "hand.raised.fill")
          }
          .buttonStyle(.borderedProminent)
        }
        if bucket == "needs_answer" && !woID.isEmpty && (item["actions"] as? [String] ?? []).contains("revert_delivery") {
          Button(role: .destructive) {
            Task { await library.revertDelivery(app.engine, run: woID) }
          } label: {
            Label("1-Click Revert", systemImage: "arrow.uturn.backward.circle.fill")
          }
          .buttonStyle(.borderedProminent)
          .disabled(library.busy)
        }
        if bucket == "learn_proposals" {
          Button {
            let ticket = library.navigation.ticket()
            let plan = string(item, "proposal_id")
            if plan.hasPrefix("learn_") {
              library.navigation.select("Improve")
              return
            }
            Task {
              await library.openImprovement(engine: app.engine, id: plan)
              guard library.navigation.isCurrent(ticket), string(library.improvementPlan, "id") == plan else { return }
              library.navigation.select("ImproveEvidence")
            }
          } label: {
            Label(string(item, "proposal_id").hasPrefix("learn_") ? "Review in Improve" : "Review comparison", systemImage: "sparkles")
          }
          .buttonStyle(.borderedProminent)
        }
        if bucket == "needs_release" && verdictRaw == "ship" && !woID.isEmpty {
          Button {
            Task {
              await library.deliverDirectMain(
                app.engine,
                run: woID,
                owner: ownerName,
                push: pushOnDeliver
              )
            }
          } label: {
            Label("Ship to Main", systemImage: "bolt.shield.fill")
          }
          .buttonStyle(.borderedProminent)
          .disabled(library.busy)

          Button {
            Task {
              await library.deliverPullRequest(
                app.engine,
                run: woID,
                owner: ownerName,
                push: pushOnDeliver
              )
            }
          } label: {
            Label(pushOnDeliver ? "Open GitHub PR" : "Prepare PR Branch", systemImage: "arrow.triangle.pull")
          }
          .buttonStyle(.bordered)
          .disabled(library.busy)
        }
      }
      .padding(.top, 2)
    }
    .padding(12)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 12, style: .continuous)
        .stroke(Color.primary.opacity(0.08), lineWidth: 1)
    )
  }

  private func deliveryModeLabel(_ mode: String) -> String {
    switch mode {
    case "direct_main": return "Ship → Main"
    case "show": return "Show → Main"
    case "pull_request": return "Ask → PR"
    default: return "Local Apply"
    }
  }

  private func kpiPill(label: String, count: Int, tint: Color) -> some View {
    HStack(spacing: 5) {
      Text(label).font(.caption2).foregroundStyle(.secondary)
      Text("\(count)")
        .font(.caption.weight(.bold))
        .foregroundStyle(count > 0 ? tint : .secondary)
    }
    .padding(.horizontal, 9)
    .padding(.vertical, 4)
    .background(Color.primary.opacity(0.05), in: Capsule())
  }
}
