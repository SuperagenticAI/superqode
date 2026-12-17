---
id: assurance.quorum_review
version: "0.1"
type: judged
group: assurance
parameters: [members, quorum_policy, consensus_reached, blocking_issues, rounds]
author: Superagentic AI
---

# `assurance.quorum_review`

Advisory record of an independent multi-agent peer review (Quorum) executed across distinct coding-agent CLIs or model families (for example, Claude Code, Codex, and Gemini) over the candidate diff and verification plan.

## Why it exists

Asking a single model to review its own code recycles the same blind spots. Independent cross-model peer review surfaces subtle edge cases, contract drift, and missing test scenarios before a human merges a pull request.

## Computation

```
assurance.quorum_review = ratio of quorum members voting APPROVE (or no critical/high blockers) in the final round
```

- `members`: list of participating independent agent/model identifiers.
- `quorum_policy`: `unanimous`, `majority`, or `severity-gated`.
- `consensus_reached`: boolean indicating whether the policy was satisfied within the round bound.
- `blocking_issues`: count of unresolved `critical` or `high` issues remaining.
- `rounds`: number of bounded review rounds executed.

## Record entry

```yaml
- id: assurance.quorum_review
  value: 1.0
  members: [claude, codex, gemini]
  quorum_policy: severity-gated
  consensus_reached: true
  blocking_issues: 0
  rounds: 1
```

## Backing a gate

**Not permitted.** Because peer review ballots are produced by models (`type: judged`), `assurance.quorum_review` is strictly advisory. It may trigger a `decision.hold` for human review, but only deterministic verification gates (`verification.api_contracts`, `verification.contract_tests`, `verification.browser_e2e`, `verification.mobile_e2e`, `verification.tests_preserved`) may satisfy release readiness.

## Related

`assurance.judge_agreement` · `verification.tests_preserved`
