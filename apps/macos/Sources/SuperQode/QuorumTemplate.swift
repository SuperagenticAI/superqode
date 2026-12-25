enum QuorumTemplate: String, CaseIterable, Identifiable {
  case plan = "Plan only"
  case build = "Build and review"
  case planBuild = "Plan → Build"
  case buildTest = "Build → Test"
  case planBuildTest = "Plan → Build → Test"
  case standard = "Plan → Build → Verify"
  case release = "Release readiness"

  var id: String { rawValue }
  var testsOnly: Bool { self == .buildTest || self == .planBuildTest }
  var phases: Set<String> {
    switch self {
    case .plan: ["plan"]
    case .build: ["build"]
    case .planBuild: ["plan", "build"]
    case .buildTest: ["build", "verify"]
    case .planBuildTest, .standard: ["plan", "build", "verify"]
    case .release: ["plan", "build", "verify", "release"]
    }
  }

  static let planCriteria = ["correctness", "scope_security", "verification", "requirements_coverage", "risk_mitigation"]

  static func draftComparison(_ proposals: [[String: Any]]) -> String? {
    guard proposals.count == 2 else { return nil }
    let scores: [Int] = proposals.compactMap { item in
      guard let grade = item["peer_grade"] as? [String: Any],
        grade["status"] as? String == "valid",
        let labels = grade["criteria"] as? [String: String],
        planCriteria.allSatisfy({ labels[$0] != nil }) else { return nil }
      return planCriteria.filter { labels[$0] == "MET" }.count
    }
    guard scores.count == 2 else { return nil }
    if scores[0] == scores[1] { return "Both drafts met the same number of criteria." }
    let index = scores[0] > scores[1] ? 0 : 1
    guard let author = proposals[index]["member"] as? String else { return nil }
    return author.capitalized + "’s draft met more criteria in peer review."
  }

  static func planGrade(_ labels: [String: String]) -> String {
    let met = planCriteria.filter { labels[$0] == "MET" }.count
    return "\(met)/\(planCriteria.count) met"
  }

  static func summary(_ score: [String: Any]) -> String {
    func count(_ key: String) -> String { (score[key] as? Int).map { String($0) } ?? "–" }
    return "\(count("met_votes"))/\(count("expected_votes")) ratings met  ·  \(count("whole_review_approvals"))/\(count("expected_reviewers")) approved  ·  \(count("blocker_votes")) blockers"
  }
}
