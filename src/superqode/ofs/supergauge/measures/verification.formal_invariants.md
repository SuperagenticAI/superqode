---
id: verification.formal_invariants
version: "0.1"
type: deterministic
group: safety
parameters: [checker, spec_digest]
author: Superagentic AI
---

# `verification.formal_invariants`

Whether pinned formal specifications or static architectural invariants held for the candidate under verification.

## Why it exists

For high-consequence changes (concurrency, state machines, auth/permission boundaries, schema migrations), deterministic model checkers (such as TLA+ TLC) and static architecture rule checkers rule out entire classes of illegal states.

## Computation

```
verification.formal_invariants = true   if every pinned invariant/model check exited cleanly with zero violations
                                 false  otherwise
```

`checker` names the deterministic tool (for example `tla+`, `arch-rules`, `static-invariants`). `spec_digest` fingerprints the pinned specification or rule set.

### Failure cases

| Case | Required behaviour |
|---|---|
| Model checker exhausted state-space budget without completing | Report `false` (or omit and set `assurance.evidence_complete: false`) |
| Specification was writable by the coding agent | Do not gate; set `assurance.integrity.metric_custody: agent-writable` |

## Evidence required

Pinned specification digest (`spec_digest`), checker version, and checker exit output in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: verification.formal_invariants
  value: true
  checker: tla+
  spec_digest: sha256:0000000000000000000000000000000000000000000000000000000000000000
```

## Backing a gate

Permitted. Recommended at `T2` in `sg/software-factory`.

## Related

`verification.property_checks` · `policy.hard_rules`
