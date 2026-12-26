# Independent browser checks for a coding agent or Factory

Use this opt-in T1 check on a trusted CI worker with a private suite, separately from the development checkout. A small static notes page demonstrates a value that must still be visible after reload. The runner serves the exact HTML bytes from memory, blocks other routed requests, uses a new browser context per case, and requires a failing assertion before input. Keep the worker isolated at the OS and network level. Do not run candidate scripts on the host.

## Run the trial

Check out the matching SuperGauge revision next to SuperQode, or set SUPERGAUGE_SOURCE to its absolute path. Install SuperQode's test dependencies, Python Playwright and system Chromium. The tests use disposable keys, a fixture agent record, a Factory work order with simulated task and probe execution, and real Chromium interactions.

```sh
PYTHONPATH=src python -m pytest -q tests/test_independent_acceptance.py
```

Check for four passes. Missing external components cause skips. The normal command requires the Chromium sandbox. SQ_FIXTURE_CONTAINER=1 is a test-only override for the fixed HTML in a restricted container without a working Chromium sandbox. Never use that test setup to evaluate submitted code.

## Run outside the trial

Follow SuperGauge's docs/independent-acceptance.md for approved inputs and the protected expected.json contract. Only the trusted scheduler selects the profile, candidate, build, policy and keys. Use an immutable SuperGauge checkout. Install Playwright in the verifier environment only. Run sq-accept from the installed SuperQode package or use python -m superqode.acceptance. Use one of the following commands per fresh run directory.

```sh
sq-accept sg/coding-agent "$PRIVATE" --checker "$SUPERGAUGE_SOURCE/conformance" --key "$VERIFIER_PEM" --chromium /usr/bin/chromium
sq-accept sg/software-factory "$PRIVATE" --checker "$SUPERGAUGE_SOURCE/conformance" --key "$VERIFIER_PEM" --chromium /usr/bin/chromium
```

Keep the private runner directory and the key inaccessible to workers. On exit 0 publish **only acceptance.json** to a fresh protected gate directory containing the scheduler's own expected.json. Never accept a worker-supplied directory or key. A failed attempt must invalidate any previous gate context. Store proof images and receipt.json privately for rechecking. Discard expired results and run again on the same approved suite with a fresh nonce.

- **Coding agents.** Configure required CI to run the command below against the exact producer AQR the scheduler validated. A local development run without independent producer evidence remains ineligible.
- **Factory.** Use the pre-approval AQR stored by Factory verification as producer.json. Supply SUPERQODE_ACCEPTANCE_DIR as the absolute gate directory on the trusted release service during challenge issuance, authorization and apply. The certificate digest becomes part of the human approval challenge. Changing it invalidates the challenge. The existing release signature is still required.

```sh
sq gauge gate producer.json --level L2 --require-ship --acceptance "$GATE_DIR"
```

Enforce a required check outside the caller's repository and revalidate the artifact digest at promotion. Without opt-in, existing release paths remain available. The commands do not configure hosting permissions or deployment rules. For a failed browser journey, return a public symptom such as “Saved note disappeared after reload.” Do not expose private case values, screenshots or runner logs to the worker.

## Generate, review and qualify a draft

Run on a trusted review host with private storage. The draft parser reads sanitized HTML as text. It supports one input, one button and one paragraph or output with unique data-testid attributes. The save-and-reload rule is a proposed expectation. No live sessions or credentials are collected.

```sh
C="$SUPERGAUGE_SOURCE/conformance"
S=examples/acceptance
sq-review --checker "$C" "$PRIVATE/draft" draft "$S/notes.html" "$S/scope.json"
```

For an update add --previous with the actual active suite. An optional --incident file accepts only reference and synthetic_value. Never supply raw incident data. Edit the sample scope for the actual project, author, independent human reviewer, omissions and expiry. Review the private draft's review.html locally, deselect unwanted cases, check removals and export selection.json. Changes to draft.json invalidate that selection.

```sh
sq-review --checker "$C" "$PRIVATE/proposed" finalize "$PRIVATE/draft/draft.json" \
  "$PRIVATE/selection.json" "$S/notes.html" "$S/lost.html" --chromium /usr/bin/chromium
```

Finalization executes each selected case against the pinned reference and a deliberately broken version. Both run in separate clean contexts. The reference must pass and the broken version must fail the output assertion. Infrastructure errors stop qualification. Inspect the resulting suite and policy before signing with SuperGauge. No key belongs in the review page. Keep the review evidence in private storage.

## Compare the optional E2E runner

For synthetic examples only, use Node 24 and Python Playwright with system Chromium. From examples/acceptance run:

```sh
npm ci --ignore-scripts
PYTHONPATH=../../src python trial.py --output /tmp/notes-trial.json
```

The adapter runs the pinned E2E CLI with deterministic selectors, disabled telemetry and cache, no retries, and no provider credentials. It compares the verdict on both HTML fixtures, checks executed counts and records elapsed time. The broken example deliberately generates a failed assertion in E2E. The comparison succeeds only if both runners catch it. E2E timings include CLI overhead. SQ_FIXTURE_CONTAINER=1 is only for the supplied fixtures in a restricted test container. The protected runner remains sandboxed. This example is advisory and cannot sign or authorize release.
