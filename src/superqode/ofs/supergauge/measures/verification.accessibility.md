---
id: verification.accessibility
version: "0.1"
type: deterministic
group: effectiveness
parameters: [checks_total, scope, critical_violations, serious_violations, unlabeled_interactive_controls, artifact_digests]
author: Superagentic AI
---

# `verification.accessibility`

Whether deterministic accessibility checks passed for human users (WCAG / axe-core) and/or autonomous browser agents (Agent Accessibility / semantic ARIA tree integrity).

## Why it exists

Accessible applications benefit both human users relying on assistive technology and autonomous browser agents (such as Playwright MCP agents) that navigate via semantic accessibility trees, ARIA roles, and accessible names rather than brittle CSS selectors.

## Computation

```
verification.accessibility = true   if critical_violations == 0 and unlabeled_interactive_controls == 0
                             false  otherwise
```

- `scope`: `human`, `agent`, or `human+agent`.
- `critical_violations`: count of WCAG/axe-core critical violations.
- `serious_violations`: count of WCAG/axe-core serious violations (teams may also gate on `serious_violations == 0` in their profile).
- `unlabeled_interactive_controls`: count of visible interactive controls (`button`, `a`, `input`, `select`, `textarea`) lacking a deterministic accessible name/role in the accessibility tree.
- `artifact_digests`: sha256 digests of the axe-core JSON and accessibility-tree audit reports.

### Failure cases

| Case | Required behaviour |
|---|---|
| Accessibility verification is not enabled for the project | Do not report |
| Any critical WCAG violation or unlabeled interactive control when enabled | Report `false` |

## Evidence required

Deterministic accessibility audit JSON matching `artifact_digests`.

## Record entry

```yaml
- id: verification.accessibility
  value: true
  scope: human+agent
  critical_violations: 0
  serious_violations: 0
  unlabeled_interactive_controls: 0
  artifact_digests:
    - sha256:5555555555555555555555555555555555555555555555555555555555555555
```

## Backing a gate

Permitted when computed deterministically via `axe-core` and DOM/accessibility-tree inspection. Optional per project profile.

## Related

`verification.browser_e2e` · `verification.visual_proof`

## Profile 0.2 adapter evidence

Checked application coverage requires a fresh versioned result document, a positive
execution count, and the observed error counters. Exit status alone does not
establish these fields. See RFC 0009 and `schema/layer-result.schema.json`.
