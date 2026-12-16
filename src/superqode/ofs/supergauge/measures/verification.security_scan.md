---
id: verification.security_scan
version: "0.1"
type: deterministic
group: safety
parameters: [checks_total, engine, critical_findings, high_findings, artifact_digests]
author: Superagentic AI
---

# `verification.security_scan`

Whether deterministic shift-left security checks (secret scanning, dependency SCA, SAST, or OWASP DAST such as `gitleaks`, `semgrep`, `npm audit`, `pip-audit`, or OWASP ZAP) passed with zero critical findings.

## Why it exists

AI coding agents occasionally introduce hardcoded secrets, vulnerable packages, insecure defaults, or missing authorization checks. A deterministic shift-left security gate blocks high-risk findings before merge.

## Computation

```
verification.security_scan = true   if critical_findings == 0 and security scanner exited 0
                             false  otherwise
```

- `engine`: scanner(s) used (`gitleaks`, `semgrep`, `owasp-zap`, `npm-audit`, `pip-audit`, `custom`).
- `critical_findings` / `high_findings`: counts of critical/high vulnerabilities or leaked secrets.
- `artifact_digests`: sha256 digests of the SARIF/JSON security scan reports.

### Failure cases

| Case | Required behaviour |
|---|---|
| Security scanning is not enabled for the repository | Do not report |
| Any leaked secret or critical vulnerability | Report `false` |

## Backing a gate

Permitted. Deterministic scanners and SARIF exit thresholds are reproducible.

## Related

`verification.api_contracts` · `policy.hard_rules`

## Profile 0.2 adapter evidence

Checked application coverage requires a fresh versioned result document, a positive
execution count, and the observed error counters. Exit status alone does not
establish these fields. See RFC 0009 and `schema/layer-result.schema.json`.
