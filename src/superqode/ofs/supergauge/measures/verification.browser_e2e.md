---
id: verification.browser_e2e
version: "0.1"
type: deterministic
group: effectiveness
parameters: [engine, journeys_passed, journeys_total, page_errors, console_errors, failed_requests, artifact_digests]
author: Superagentic AI
---

# `verification.browser_e2e`

Whether real end-to-end browser journeys (executed via Playwright or Selenium against the running application) passed with zero uncaught runtime exceptions, zero console errors, and zero unexpected failed network requests.

## Why it exists

Component unit tests and mocked DOM tests miss broken routing, hydration errors, failed XHR calls, CORS failures, and responsive layout regressions. Executing real browser journeys against the live application catches failures users actually hit.

## Computation

```
verification.browser_e2e = true   if journeys_passed == journeys_total
                                     and journeys_total > 0
                                     and page_errors == 0
                                     and console_errors == 0
                                     and failed_requests == 0
                           false  otherwise
```

- `engine`: browser runner used (`playwright`, `selenium`, or custom).
- `journeys_passed` / `journeys_total`: end-to-end journeys passing vs. executed.
- `page_errors`: count of uncaught JavaScript `pageerror` exceptions.
- `console_errors`: count of browser `console.error` events.
- `failed_requests`: count of unexpected `4xx`/`5xx` or aborted XHR/fetch requests during journeys.
- `artifact_digests`: sha256 digests of Playwright traces (`.zip`), screenshots, or video recordings.

### Failure cases

| Case | Required behaviour |
|---|---|
| Repository has no web UI surface | Do not report |
| Any journey failed or timed out | Report `false` |
| Uncaught `pageerror`, `console.error`, or unexpected failed network request | Report `false` |

## Evidence required

Runner JSON/JUnit report plus captured traces, videos, or screenshots matching `artifact_digests`.

## Record entry

```yaml
- id: verification.browser_e2e
  value: true
  engine: playwright
  journeys_passed: 8
  journeys_total: 8
  page_errors: 0
  console_errors: 0
  failed_requests: 0
  artifact_digests:
    - sha256:3333333333333333333333333333333333333333333333333333333333333333
```

## Backing a gate

Permitted. All assertions, console/network listeners, and exit statuses are deterministic.

## Related

`verification.visual_proof` · `verification.accessibility` · `verification.api_contracts`
