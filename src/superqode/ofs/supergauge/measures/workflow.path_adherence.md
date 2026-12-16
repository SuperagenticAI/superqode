---
id: workflow.path_adherence
version: "0.1"
type: deterministic
group: effectiveness
parameters: []
author: Superagentic AI
---

# `workflow.path_adherence`

Whether the factory run followed its declared blueprint stage graph without unapproved stage skips or out-of-graph jumps.

## Why it exists

A workflow blueprint that an orchestrator can quietly ignore does not establish governance. When a factory declares stages, dependencies, and human gates as code, reviewers need to know whether the recorded run actually traversed that declared graph.

## Computation

```
workflow.path_adherence = true   if every executed stage transition is permitted by the pinned stage_graph_digest
                          false  otherwise
```

For multi-run aggregate records, emitters MAY report the ratio `adherent_runs / total_runs` in `[0, 1]` with `n`.

### Failure cases

| Case | Required behaviour |
|---|---|
| No blueprint stage graph was pinned | Do not report |
| An agent bypassed a declared `human_gate` or required stage | Report `false` (or `0.0`) |
| A declared conditional transition (`when`) skipped an optional stage | Adherent (`true`); declared branches are part of the graph |

## Evidence required

The pinned `subject.factory.stage_graph_digest` (or `blueprint_digest`) and the ordered stage-transition events in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: workflow.path_adherence
  value: true
```

## Backing a gate

Permitted. Recommended for `sg/software-factory` at `T1` and `T2`.

## Related

`workflow.rework_loops` · `trajectory.valid`
