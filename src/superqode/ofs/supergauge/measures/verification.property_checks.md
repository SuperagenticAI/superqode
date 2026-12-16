---
id: verification.property_checks
version: "0.1"
type: deterministic
group: effectiveness
parameters: [seeds, counterexample_digest]
author: Superagentic AI
---

# `verification.property_checks`

Pass rate of deterministic property-based or fuzzing probes executed against an isolated candidate copy.

## Why it exists

Fixed example tests are easy for coding agents to overfit or special-case. Property-based tests and seeded fuzzers exercise invariants across hundreds or thousands of generated inputs outside the agent's control.

## Computation

```
verification.property_checks = passing property invariants / total property invariants
```

Value in `[0, 1]`. `seeds` records the total deterministic test inputs/examples generated. When any property fails, `counterexample_digest` records the sha256 digest of the minimal failing counterexample stored in the ledger.

### Failure cases

| Case | Required behaviour |
|---|---|
| No property probes configured | Do not report |
| Property runner timed out or crashed due to sandbox/infra failure | Do not report `1.0`; mark `assurance.evidence_complete: false` |

## Evidence required

Pinned property probe definitions, deterministic RNG seed(s), execution results, and any failing counterexample artifact in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: verification.property_checks
  value: 1.0
  n: 6
  seeds: 500
```

## Backing a gate

Permitted.

## Related

`verification.formal_invariants` · `task.completion`
