---
id: verification.visual_proof
version: "0.1"
type: deterministic
group: effectiveness
parameters: [artifact_digests]
author: Superagentic AI
---

# `verification.visual_proof`

Whether deterministic visual or computer-use proof artifacts were captured from the isolated candidate and cryptographically bound to the release record.

## Why it exists

For UI and end-to-end application changes, reviewers need concrete screenshots, recordings, or browser-assertion captures generated from the exact verified candidate tree rather than unverified text claims.

## Computation

```
verification.visual_proof = true   if all declared visual/E2E proof checks passed and produced digested artifacts
                            false  otherwise
```

`artifact_digests` lists the sha256 digests of the captured proof files (screenshots, videos, DOM snapshots).

### Failure cases

| Case | Required behaviour |
|---|---|
| No visual proof checks apply to the change | Do not report |
| Proof capture was missing or symlinked outside the candidate proof directory | Report `false` |

## Evidence required

Captured proof artifact files matching `artifact_digests` and the runner logs in `assurance.evidence.ledger`.

## Record entry

```yaml
- id: verification.visual_proof
  value: true
  artifact_digests:
    - sha256:1111111111111111111111111111111111111111111111111111111111111111
```

## Backing a gate

Permitted when the underlying capture/assertion is deterministic. Visual aesthetics graded by an LLM remain judged and may not back this measure.

## Related

`task.completion` · `assurance.evidence_complete`
