---
id: verification.mobile_e2e
version: "0.1"
type: deterministic
group: effectiveness
parameters: [platform, engine, tests_passed, tests_total, crashes, artifact_digests]
author: Superagentic AI
---

# `verification.mobile_e2e`

Whether real mobile end-to-end tests executed on an iOS simulator/device or Android emulator/device (via XCUITest, Appium, or Android Espresso/Kotlin instrumentation) passed with zero app crashes.

## Why it exists

Mobile regressions—navigation crashes, permission dialogs, native bridge failures, and layout clipping—cannot be caught by unit tests alone. This measure binds real native or cross-platform mobile test execution and its artifacts to the release record.

## Computation

```
verification.mobile_e2e = true   if tests_passed == tests_total and tests_total > 0 and crashes == 0
                          false  otherwise
```

- `platform`: `ios`, `android`, or `cross-platform`.
- `engine`: `xcuitest`, `appium`, `espresso`, or `detox`.
- `tests_passed` / `tests_total`: mobile E2E tests passing vs. executed.
- `crashes`: count of observed native app crashes or ANRs.
- `artifact_digests`: sha256 digests of `.xcresult` summaries, JUnit XML reports, screenshots, or screen recordings.

### Failure cases

| Case | Required behaviour |
|---|---|
| Repository has no mobile client target | Do not report |
| Simulator/emulator failed to boot or app crashed | Report `false` |
| Any declared mobile journey failed | Report `false` |

## Evidence required

Test execution report (`.xcresult` / JUnit XML) and captured recordings/screenshots matching `artifact_digests`.

## Record entry

```yaml
- id: verification.mobile_e2e
  value: true
  platform: ios
  engine: xcuitest
  tests_passed: 6
  tests_total: 6
  crashes: 0
  artifact_digests:
    - sha256:4444444444444444444444444444444444444444444444444444444444444444
```

## Backing a gate

Permitted. Native test runner outcomes and crash detectors are deterministic.

## Related

`verification.visual_proof` · `verification.contract_tests` · `verification.tests_preserved`
