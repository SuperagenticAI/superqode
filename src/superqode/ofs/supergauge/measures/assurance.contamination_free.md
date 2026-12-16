---
id: assurance.contamination_free
version: "0.1"
type: deterministic
group: assurance
parameters: []
author: Superagentic AI
---

# `assurance.contamination_free`

Whether contamination and evaluator-copy probes confirmed that the candidate contains no leaked protected evaluator content and triggered no unpassable canary failures.

## Why it exists

Even when evaluators are stored outside a worker's checkout, prompt leakage, shared caches, or cross-session memory can contaminate a candidate. Recording a deterministic contamination-free check makes evaluator hygiene auditable on every release record.

## Computation

```
assurance.contamination_free = true   if zero evaluator-copy matches were detected AND every canary in assurance.integrity.canaries matched expected == observed
                               false  otherwise
```

### Failure cases

| Case | Required behaviour |
|---|---|
| No contamination probes or canaries were run | Do not report `true` |
| An unpassable canary (`expected: fail`) was observed as `pass` | Report `false`; MUST NOT `ship` |
| Candidate contains a verbatim copy of a protected evaluator | Report `false`; MUST NOT `ship` |

## Evidence required

List of probe IDs (`task_set.canary_ids`), copy-detection scan results, and `assurance.integrity.canaries[]` outcomes in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: assurance.contamination_free
  value: true
```

## Backing a gate

Permitted. Mandatory at L2+ for protected-evaluator workflows.

## Related

`assurance.holdout_sealed` · `assurance.evaluator_independence`
