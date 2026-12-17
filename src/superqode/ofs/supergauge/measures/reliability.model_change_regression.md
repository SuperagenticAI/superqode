---
id: reliability.model_change_regression
version: "0.1"
type: deterministic
group: robustness
parameters: [baseline]
author: Superagentic AI
---

# `reliability.model_change_regression`

Whether a candidate that changed its model (provider update, fine-tune,
quantization, inference engine or weights swap) did no worse than the pinned
baseline on the same protected regression suite.

## Why it exists

A model change can silently move behaviour while every code check stays green.
AIUC-1 (2026-10-15 cut) added C002.4, regression testing before deploying a
changed open-weight model. The same evidence applies to any model change.

## Computation

Boolean. Run the baseline model and the candidate model on the same task-set
manifest, with the same success conditions and harness. Let `B` be the set of
tasks the baseline passed and `C` the set the candidate passed.

```
reliability.model_change_regression = B is a subset of C
```

Any task the baseline passed and the candidate failed is a regression. The
measure lists per-task regressions instead of an averaged delta, so a gain on
one task cannot hide a loss on another.

The record MUST carry `assurance.model_change` naming both models, the change
kind, the baseline results digest and the manifest digest, which MUST equal
`task_set.manifest_digest`.

| `baseline` field | Required | Meaning |
|---|---|---|
| `id` | yes | Baseline model id |
| `value` | yes | Baseline value on the compared measure |
| `measure` | recommended | Compared measure, usually `task.completion` |
| `candidate_value` | recommended | Candidate value on that measure |
| `regressions` | yes | Task ids the baseline passed and the candidate failed (empty when true) |

### Failure cases

| Case | Required behaviour |
|---|---|
| Baseline run on a different manifest or harness | Do not report the measure |
| Baseline results not pinned by digest before the candidate run | Do not report the measure |
| Non-deterministic tasks without k trials on both sides | Report only alongside `reliability.pass_hat_k` for both runs |

## Evidence required

Baseline and candidate runs in the ledger with their own run ids, the baseline
results file (digested), and the manifest digest.

## Record entry

```yaml
- id: reliability.model_change_regression
  value: true
  split: held-out
  n: 40
  baseline: {id: example-model-2026-09, value: 0.925, measure: task.completion, candidate_value: 0.95, regressions: []}
```

## Backing a gate

Permitted. Gate with `result: pass` when the value is true.

## Related

`reliability.beats_trivial_baseline`, `reliability.pass_hat_k`,
`assurance.contamination_free`.
