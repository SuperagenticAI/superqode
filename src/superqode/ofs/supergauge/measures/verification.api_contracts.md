---
id: verification.api_contracts
version: "0.1"
type: deterministic
group: effectiveness
parameters: [engine, endpoints_checked, server_errors, artifact_digests]
author: Superagentic AI
---

# `verification.api_contracts`

Whether live HTTP/GraphQL API checks executed against a running candidate service (without mocked service handlers) passed all status, schema, authentication, and persistence assertions.

## Why it exists

Unit tests with mocked repositories frequently pass while real endpoints return `500` errors, break authentication boundaries, or fail to persist state. Live API verification exercises the actual running application over loopback or an isolated preview environment.

## Computation

```
verification.api_contracts = true   if all declared live API checks passed and server_errors == 0
                             false  otherwise
```

- `endpoints_checked`: count of distinct live API checks executed.
- `server_errors`: count of unexpected `5xx` responses observed during the run.
- `artifact_digests`: sha256 digests of the sanitized HTTP request/response transcript or HAR file.

### Failure cases

| Case | Required behaviour |
|---|---|
| Candidate has no API surface and no API checks declared | Do not report |
| Service failed to boot or healthcheck timed out | Report `false` |
| Any unexpected `5xx`, schema mismatch, or auth boundary leak (`401`/`403` bypass) | Report `false` |

## Evidence required

Sanitized HTTP transcript/HAR artifacts matching `artifact_digests` and runner logs in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: verification.api_contracts
  value: true
  endpoints_checked: 14
  server_errors: 0
  artifact_digests:
    - sha256:1111111111111111111111111111111111111111111111111111111111111111
```

## Backing a gate

Permitted. The check is deterministic over live HTTP responses and schema validators.

## Related

`verification.contract_tests` · `verification.browser_e2e` · `verification.tests_preserved`

## Profile 0.2 adapter evidence

Checked application coverage requires a fresh versioned result document, a positive
execution count, and the observed error counters. Exit status alone does not
establish these fields. See RFC 0009 and `schema/layer-result.schema.json`.
