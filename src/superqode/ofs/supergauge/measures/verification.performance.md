---
id: verification.performance
version: "0.1"
type: deterministic
group: effectiveness
parameters: [checks_total, thresholds_failed, engine, p95_latency_ms, error_rate, artifact_digests]
author: Superagentic AI
---

# `verification.performance`

Whether deterministic load, spike, or latency checks (such as Grafana `k6`, Gatling, or JMeter) executed against the running service met declared p95 latency and error-rate thresholds.

## Why it exists

Functional UI and API tests pass under a single user while N+1 queries, unindexed joins, or connection-pool leaks cause production outages under realistic load. Binding `k6`/load test thresholds to the release record prevents performance regressions from shipping.

## Computation

```
verification.performance = true   if all declared performance thresholds passed (exit 0)
                           false  otherwise
```

- `engine`: load runner used (`k6`, `gatling`, `jmeter`, `locust`, or `custom`).
- `p95_latency_ms`: observed 95th-percentile response time in milliseconds (when exported).
- `error_rate`: ratio of failed requests (`0.0` to `1.0`).
- `artifact_digests`: sha256 digests of the k6 summary JSON or load-test report.

### Failure cases

| Case | Required behaviour |
|---|---|
| Performance testing is not enabled for the repository | Do not report |
| Any threshold breach or non-zero runner exit | Report `false` |

## Backing a gate

Permitted. Threshold checks over measured latency and error rates are deterministic.

## Related

`verification.api_contracts` · `verification.contract_tests`

## Profile 0.2 adapter evidence

Checked application coverage requires a fresh versioned result document, a positive
execution count, and the observed error counters. Exit status alone does not
establish these fields. See RFC 0009 and `schema/layer-result.schema.json`.
