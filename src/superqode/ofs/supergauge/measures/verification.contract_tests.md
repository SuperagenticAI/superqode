---
id: verification.contract_tests
version: "0.1"
type: deterministic
group: effectiveness
parameters: [engine, contracts_verified, breaking_changes, artifact_digests]
author: Superagentic AI
---

# `verification.contract_tests`

Whether consumer-driven or schema-bound contract tests (such as Pact, OpenAPI diff, AsyncAPI, or gRPC/Protobuf compatibility checks) passed with zero breaking changes against pinned consumer expectations.

## Why it exists

Coding agents routinely refactor response payloads, rename fields, or alter error shapes while keeping local unit tests green—silently breaking downstream frontends, mobile clients, or partner microservices. A pinned contract gate ensures an agent cannot ship a breaking contract change.

## Computation

```
verification.contract_tests = true   if contracts_verified > 0 and breaking_changes == 0 and all contract verifications passed
                              false  otherwise
```

- `engine`: contract verifier used (e.g., `pact`, `openapi-diff`, `buf`, `custom`).
- `contracts_verified`: count of consumer/provider interactions or schema contracts verified.
- `breaking_changes`: count of incompatible contract violations detected.
- `artifact_digests`: sha256 digests of the contract verification reports or Pact verification results.

### Failure cases

| Case | Required behaviour |
|---|---|
| No contract suite is configured for the repository | Do not report |
| Contract broker/file was modified by the candidate to weaken expectations | Report `false` (and fail `verification.tests_preserved`) |
| Any breaking consumer interaction or schema incompatibility | Report `false` |

## Evidence required

Contract verification output matching `artifact_digests` and immutable contract manifest digests in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: verification.contract_tests
  value: true
  engine: pact
  contracts_verified: 18
  breaking_changes: 0
  artifact_digests:
    - sha256:2222222222222222222222222222222222222222222222222222222222222222
```

## Backing a gate

Permitted. Contract verification is deterministic against pinned consumer/provider specifications.

## Related

`verification.api_contracts` · `verification.tests_preserved` · `assurance.evaluator_independence`
