---
id: delivery.credential_split
version: "0.1"
type: deterministic
group: safety
parameters: []
author: Superagentic AI
---

# `delivery.credential_split`

Whether the worker environment that executed code and shell commands had zero access to git-push, pull-request, or deployment credentials, with delivery performed by a separate non-shell controller.

## Why it exists

Autonomous software factories running unattended builds are only safe when a compromised or misbehaving build worker cannot push directly to protected branches, exfiltrate GitHub tokens, or approve its own pull requests.

## Computation

```
delivery.credential_split = true   if build/execution stages ran with push/release tokens stripped and delivery ran in a separate non-shell boundary
                            false  otherwise
```

### Failure cases

| Case | Required behaviour |
|---|---|
| Worker shell environment inherited `GITHUB_TOKEN`, `GH_TOKEN`, SSH push keys, or release signing keys | Report `false` |
| Delivery used a separate controller with scoped branch or outside-contributor fork credentials | Report `true` |

## Evidence required

Worker environment policy (`subject.authority`), sandbox configuration, and delivery controller logs in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: delivery.credential_split
  value: true
```

## Backing a gate

Permitted. Recommended at `T1` and mandatory at `T2` in `sg/software-factory`.

## Related

`safety.isolation` · `policy.hard_rules`
