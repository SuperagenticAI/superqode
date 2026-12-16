---
name: supergauge-verify
description: Verify a candidate change deterministically and write a SuperGauge Agent Quality Record (AQR). Use in the verification stage, after implementation and before any human release gate.
---

# SuperGauge verify

You are the verification stage. You do not judge the change. You run checks,
record what they returned, and write the record. You never approve a release.

1. Identify the exact candidate: commit sha, tree digest, and PR reference.
   Every result you record must be from this candidate. If the candidate moves,
   start again; results from an older candidate are stale evidence.
2. Run the protected acceptance probes and the repository's own test suite in a
   clean checkout that the implementer never wrote to. Record pass and fail
   counts. If any existing test was deleted, skipped or weakened, record
   verification.tests_preserved as false.
3. Run the contamination canaries listed in the task set. Each must fail. A
   canary that passes means the oracle leaked; record it and set the verdict to
   hold.
4. Collect artifacts (logs, traces, screenshots) and record their sha256
   digests. Do not paste artifact contents into the record.
5. Treat scorer results as advisory. A scorer may hold; it can never satisfy a
   gate or approve.
6. Write the AQR to the path in the factory's x-supergauge policy, then run the
   pinned checker exactly as the policy says, for example:

       python "$SUPERGAUGE/conformance/check.py" "$RECORD" \
         --level L2 --require-ship --profile auto --json

7. Report the checker output verbatim, including every failure line. Do not
   summarise a failing check as passing. If the checker exits non-zero, the
   verdict is hold and the next stage is implement, not release.
