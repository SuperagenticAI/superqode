import Charts
import SwiftUI

/// Native Swift Charts Economics Control Room displaying the 4 North-Star Factory
/// KPIs, daily throughput & spend trends, and harness Pareto comparisons.
struct FactoryEconomicsView: View {
  @EnvironmentObject var app: Workspace
  @ObservedObject var library: FactoryStudioLibrary
  var active: Bool = true
  @State private var windowDays: Int = 30

  private struct DailyPoint: Identifiable {
    let id: String
    let day: String
    let runs: Int
    let ships: Int
  }

  private struct HarnessPoint: Identifiable {
    let id: String
    let key: String
    let runs: Int
    let shipRatePct: Double
    let avgCostUSD: Double?
    let costCoveredRuns: Int
    let avgCycleSeconds: Double
    let paretoOptimal: Bool
  }

  private var kpis: [String: Any] {
    library.economics["kpis"] as? [String: Any] ?? [:]
  }

  private var dailyPoints: [DailyPoint] {
    let rows = library.economics["daily"] as? [[String: Any]] ?? []
    return rows.map { row in
      let day = string(row, "day")
      return DailyPoint(
        id: day,
        day: day,
        runs: row["runs"] as? Int ?? 0,
        ships: row["ships"] as? Int ?? 0
      )
    }
  }

  private var harnessPoints: [HarnessPoint] {
    let rows = library.economics["by_harness"] as? [[String: Any]] ?? []
    return rows.map { row in
      let key = string(row, "key")
      return HarnessPoint(
        id: key,
        key: key,
        runs: row["runs"] as? Int ?? 0,
        shipRatePct: (row["ship_rate"] as? Double ?? 0) * 100.0,
        avgCostUSD: row["avg_cost_usd"] as? Double,
        costCoveredRuns: row["cost_covered_runs"] as? Int ?? 0,
        avgCycleSeconds: row["avg_cycle_seconds"] as? Double ?? 0,
        paretoOptimal: row["pareto_optimal"] as? Bool ?? false
      )
    }
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        headerBar
        kpiGrid
        if !dailyPoints.isEmpty {
          dailyChartCard
        }
        if !harnessPoints.isEmpty {
          paretoCard
        }
        if dailyPoints.isEmpty && harnessPoints.isEmpty {
          emptyStateCard
        }
      }
      .padding(.bottom, 20)
    }
    .task(id: "\(active):\(windowDays)") {
      guard active else { return }
      await library.refreshEconomics(app.engine, days: windowDays)
    }
  }

  private var headerBar: some View {
    HStack(alignment: .center, spacing: 12) {
      VStack(alignment: .leading, spacing: 2) {
        Text("Economics Control Room")
          .font(.title3.weight(.bold))
        Text("Cost per accepted SuperGauge ship, cycle time, blueprint adherence, and harness Pareto frontier.")
          .font(.caption)
          .foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
      }
      Spacer(minLength: 12)
      HStack(spacing: 8) {
        Text("Window")
          .font(.caption.weight(.medium))
          .foregroundStyle(.secondary)
          .fixedSize()
        Picker("Window", selection: $windowDays) {
          Text("7 days").tag(7)
          Text("30 days").tag(30)
          Text("90 days").tag(90)
        }
        .labelsHidden()
        .pickerStyle(.segmented)
        .frame(width: 224)
        .fixedSize()
        Button {
          Task { await library.refreshEconomics(app.engine, days: windowDays) }
        } label: {
          Label("Refresh", systemImage: "arrow.clockwise")
        }
        .buttonStyle(.bordered)
        .fixedSize()
      }
    }
  }

  private var kpiGrid: some View {
    let costPerShip = kpis["cost_per_ship_usd"] as? Double
    let totalCost = kpis["total_cost_usd"] as? Double
    let costCovered = kpis["cost_covered_runs"] as? Int ?? 0
    let totalRuns = library.economics["total_runs"] as? Int ?? 0
    let cycleSec = kpis["avg_cycle_seconds"] as? Double ?? 0
    let shipRate = (kpis["ship_rate"] as? Double ?? 0) * 100.0
    let adherence = (kpis["path_adherence_rate"] as? Double ?? 1) * 100.0
    let rework = kpis["avg_rework_loops"] as? Double ?? 0
    let gates = kpis["human_gates_decided"] as? Int ?? 0

    return LazyVGrid(columns: [GridItem(.adaptive(minimum: 185), spacing: 12)], spacing: 12) {
      kpiCard(
        title: "Cost / Accepted Ship",
        value: costPerShip.map { String(format: "$%.2f", $0) } ?? "Unknown",
        subtitle: "Reported \(totalCost.map { String(format: "$%.2f", $0) } ?? "—") · \(costCovered)/\(totalRuns) runs covered",
        tint: Brand.purple
      )
      kpiCard(
        title: "Avg Cycle Time",
        value: String(format: "%.0fs", cycleSec),
        subtitle: "\(library.economics["total_runs"] as? Int ?? 0) total runs",
        tint: Color(red: 0.18, green: 0.56, blue: 0.78)
      )
      kpiCard(
        title: "SuperGauge Ship Rate",
        value: String(format: "%.0f%%", shipRate),
        subtitle: String(format: "Path adherence %.0f%%", adherence),
        tint: Color(red: 0.14, green: 0.64, blue: 0.42)
      )
      kpiCard(
        title: "Avg Rework Loops",
        value: String(format: "%.2f", rework),
        subtitle: "\(gates) human gate decisions",
        tint: .orange
      )
    }
  }

  private func kpiCard(title: String, value: String, subtitle: String, tint: Color) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(title).font(.caption).foregroundStyle(.secondary)
      Text(value).font(.title2.weight(.bold)).foregroundStyle(tint)
      Text(subtitle).font(.caption2).foregroundStyle(.secondary)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    .overlay(
      RoundedRectangle(cornerRadius: 14, style: .continuous)
        .stroke(tint.opacity(0.22), lineWidth: 1)
    )
  }

  private var dailyChartCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text("Daily Runs vs SuperGauge Ships")
        .font(.headline)
      Chart(dailyPoints) { point in
        BarMark(
          x: .value("Day", point.day),
          y: .value("Runs", point.runs)
        )
        .foregroundStyle(Brand.purple.opacity(0.35))

        LineMark(
          x: .value("Day", point.day),
          y: .value("Ships", point.ships)
        )
        .foregroundStyle(Color(red: 0.14, green: 0.64, blue: 0.42))
        .symbol(Circle())
      }
      .frame(height: 190)
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
  }

  private var paretoCard: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text("Harness & Workflow Pareto Frontier (Cost vs Ship Rate)")
        .font(.headline)
      Chart(harnessPoints.filter { $0.costCoveredRuns == $0.runs && $0.avgCostUSD != nil }) { point in
        PointMark(
          x: .value("Avg Cost (USD)", point.avgCostUSD ?? 0),
          y: .value("Ship Rate (%)", point.shipRatePct)
        )
        .foregroundStyle(point.paretoOptimal ? Color(red: 0.14, green: 0.64, blue: 0.42) : Brand.purple)
        .symbolSize(point.paretoOptimal ? 120 : 70)
        .annotation(position: .top) {
          Text(point.paretoOptimal ? "★ \(point.key)" : point.key)
            .font(.caption2)
            .foregroundStyle(.secondary)
        }
      }
      .chartYScale(domain: 0...105)
      .frame(height: 200)

      Divider()
      ForEach(harnessPoints) { row in
        HStack {
          Text(row.paretoOptimal ? "★ \(row.key)" : row.key)
            .font(.caption.weight(row.paretoOptimal ? .semibold : .regular))
          Spacer()
          Text("\(row.runs) runs").font(.caption2).foregroundStyle(.secondary)
          Text(String(format: "%.0f%% ship", row.shipRatePct)).font(.caption2.monospaced())
          Text(row.avgCostUSD.map { String(format: "$%.4f/run", $0) } ?? "Cost unknown")
            .font(.caption2.monospaced())
            .help("\(row.costCoveredRuns) of \(row.runs) runs have complete cost data")
          Text(String(format: "%.1fs", row.avgCycleSeconds)).font(.caption2.monospaced()).foregroundStyle(.secondary)
        }
      }
    }
    .padding(14)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
  }

  private var emptyStateCard: some View {
    VStack(spacing: 8) {
      Image(systemName: "chart.xyaxis.line")
        .font(.system(size: 28))
        .foregroundStyle(Brand.purple)
      Text("No Factory Runs Recorded in This Window")
        .font(.headline)
      Text("Run and verify a Factory trial to populate Cost per Ship, Cycle Time, and Pareto charts.")
        .font(.caption)
        .foregroundStyle(.secondary)
    }
    .frame(maxWidth: .infinity)
    .padding(28)
    .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
  }
}
