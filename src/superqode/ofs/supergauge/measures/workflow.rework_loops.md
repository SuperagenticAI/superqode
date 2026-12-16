---
id: workflow.rework_loops
version: "0.1"
type: deterministic
group: efficiency
parameters: []
author: Superagentic AI
---

# `workflow.rework_loops`

The number of backward stage transitions or revision loops executed before reaching the candidate under verification.

## Why it exists

Pass rates alone hide rework cost. A pipeline that ships only after repeated review-and-implement loops burns compute and increases reward-hacking risk when detailed feedback is recycled across attempts.

## Computation

```
workflow.rework_loops = count of stage retries and backward revision-loop iterations
```

Non-negative integer (`0` for a clean single-pass run).

### Failure cases

| Case | Required behaviour |
|---|---|
| No stage execution ledger exists | Do not report |
| Infrastructure worker lease reclaim without stage re-execution | Do not count as a rework loop |

## Evidence required

Stage attempt and transition events in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: workflow.rework_loops
  value: 1
```

## Backing a gate

Permitted (upper-bound policy belongs to the emitter or profile).

## Related

`workflow.path_adherence` · `efficiency.cost_per_success`
