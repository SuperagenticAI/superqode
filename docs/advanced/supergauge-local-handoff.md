# Local handoff: Prepare SuperQode A2A release

## User instructions

Pull both repositories' main branches and test with real local calls and a real
application. Do not create tags, publish packages, dispatch release workflows or
deploy production services. Preserve the configured human Git identity; do not
use ChatGPT/Codex author, committer, co-author or tagger attribution.

The current cloud commits use Shashi / shashikantjagtaplondon@gmail.com and are
associated with GitHub account Superagentic-AI. On the local machine, inspect and
honor the user's configured Git identity instead of overwriting it.

This handoff is intended for the local thread named
**Preapre SuperQode A2A release** (user-provided spelling). The cloud session
cannot directly send messages to that local thread.

## Expected source versions

- SuperQode Python engine: **2.38.0.dev0**.
- SuperGauge checker: **0.3.0.dev0** (unreleased).
- Agent Quality Record format: **0.1**.
- Checked application profile: **sg/app-verification@0.2**.
- A2A profile URI: **https://superqode.dev/extensions/supergauge/v1**.
- Local runtime Agent Card: **1.3.dev0**.

Record both repository HEAD SHAs before testing. Read the bundled
`src/superqode/gauge/schema/supergauge-contract.json`: its source commit must
identify the committed SuperGauge source used by this build, with no dirty-source
flag. The checker version is in `conformance/checker-version.json` in SuperGauge.

The static `examples/a2a/agent-card-published.json` is the last public discovery
artifact. `agent-card.json` represents the current development build. Development
CI compares the published baseline; stable/RC builds compare their candidate card.
Export a fresh card for the local endpoint; do not assume the public host has this
development code or upload a new public card during local testing.

## What is implemented

The profile performs `audit-record` and `exchange-record` using standard A2A
Messages, Tasks and Artifacts. It validates coverage and supplied digest bindings.
It does not run caller-supplied shell commands, fetch artifact URLs, independently
replay evidence, verify trusted-key signatures or grant release authorization.

The CLI runs configured local application checks and writes native reports,
`record.yaml`, `evidence-manifest.json`, HTML and Markdown reports.
Command success alone cannot supply execution counts. Missing, stale, malformed
or zero-execution reports must fail.

These changes expose backend/CLI/A2A functionality. No dedicated new native Mac
app extension controls were added. If testing the Mac app, rebuild its bundled
Python engine from main following the Mac app README; pulling source does not
change an already-installed DMG. The native app distribution version is separate.

## 1. Prepare local checkouts and dependencies

Use clean checkouts/worktrees and preserve existing edits. Fetch main from:
- https://github.com/SuperagenticAI/superqode
- https://github.com/SuperagenticAI/supergauge

Install from source rather than the current PyPI release. From SuperQode:
```bash
uv sync --extra a2a --extra dev
uv run superqode --version
uv run python scripts/check_release_metadata.py
```

From SuperGauge:
```bash
python conformance/check.py --version
python -m unittest discover -s conformance -p 'test_*.py'
```

Install the project's actual browser/API/contract toolchains locally. For iOS,
use a suitable Mac and simulator/device. Report missing toolchains as untested,
not passing. Keep the desktop and terminal available so the user can observe
the running application, browser journeys, service logs and HTML report.

## 2. Start the real A2A service

From the SuperQode source checkout, in a terminal kept open:
```bash
uv run superqode serve a2a --supergauge-extension --no-understand --port 8787
```

Use the actual origin `http://127.0.0.1:8787`. Read:
- `GET /health`: engine 2.38.0.dev0, checker 0.3.0.dev0, source commit and enabled flag.
- `GET /.well-known/agent-card.json`: extension URI, operations and checker provenance.
- The card must advertise A2A 1.0 interfaces at the endpoint actually running.

Export a local card with `--export-agent-card` if useful. Do not replace the
checked-in public artifact merely to test a loopback server.

The deterministic audit/exchange profile needs no model-provider call. Sending
an unrelated free-text coding request can invoke another skill/harness; use the
typed client below when testing this profile.

## 3. Exercise a real application

Choose an existing local web/API project whose source and running service can be
identified. If no suitable project is available, ask the user for the target.
Do not substitute a print-only command or manufactured report for real QA.

Configure `.superqode/verify.yaml` against the real candidate service:
- API: exercise live endpoints, response assertions, an authentication boundary
  and at least one persistence assertion where applicable.
- Browser: use real Playwright journeys through the application's UI, with
  screenshots and traces. Import the generated SuperGauge fixture so each
  Playwright JSON execution result has its `supergauge-runtime` attachment.
- Contract: run actual pinned Pact/OpenAPI/Protobuf verification. Adapt native
  output into `supergauge.layer-result/1`; derive counts from the real output.
- Enable accessibility, performance, security and mobile only when their real
  runners and application surfaces are available.

For command-based checks, configure `report_path`. Commands receive
`SUPERGAUGE_RESULT_PATH` and must write a fresh result there. Playwright also
receives `PLAYWRIGHT_JSON_OUTPUT_FILE` and `SUPERGAUGE_PROOF_DIR`.
Do not fabricate positive counters, screenshot bytes or evidence digests.

Review the real test and contract baseline before `sq quorum seal`. Run the
source CLI from the candidate project, not from an unrelated installed package.
One option is to activate the source checkout's virtual environment first:
```bash
source /absolute/path/to/superqode/.venv/bin/activate
cd /absolute/path/to/candidate-project
superqode quorum doctor
superqode quorum seal
superqode verify --out .superqode/verify-out --open
```

Capture the visible UI journey, actual service responses, native runner output,
screenshots/traces, and generated HTML report.

**Expected assurance behavior:** successful local checks can exit zero and show
passing layers while the AQR decision remains `hold`, normally L1. Host execution
does not establish independent grading, a sealed held-out split or release
authorization. An L2/require-ship gate rejecting this local record is expected.
Do not change assurance flags just to make it pass.

## 4. Send the actual record over A2A

Convert the generated YAML record to JSON using the source environment:
```bash
python - <<'PY'
import json
from pathlib import Path
import yaml
root = Path(".superqode/verify-out")
record = yaml.safe_load((root / "record.yaml").read_text())
(root / "record.json").write_text(json.dumps(record, allow_nan=False) + "\n")
PY
```

Run the independent consumer from the candidate project, referencing the source script:
```bash
node /absolute/path/to/superqode/examples/a2a/supergauge-client.mjs \
  http://127.0.0.1:8787 \
  .superqode/verify-out/record.json \
  .superqode/verify-out/evidence-manifest.json
```

Also exercise `A2AClient.send_supergauge_record` with both audit and exchange.
Read [the implementation guide](supergauge-a2a.md) for that API.

Verify actual request/response evidence:
- Client requests `A2A-Version: 1.0` and the profile in `A2A-Extensions`.
- Response confirms activation.
- Artifact carries the URI and preserves `recordJson` unchanged.
- Supplied candidate/configuration/manifest digests agree.
- `checkerVersion` and `checkerCommit` match the local checkout's bundled contract.
- `authorizationGranted` is false; signature and replay are `notChecked`.
- A completed audit task may report L1, failing gates or incomplete coverage.
- Check JSONRPC, HTTP+JSON, and streamed artifact output.

## 5. Run negative cases visibly

Use disposable copies/worktrees for destructive test mutations:
1. Missing, stale and malformed native reports must fail verification.
2. Zero API checks / zero executed journeys must fail.
3. Change a sealed test or pinned contract; preservation must fail.
4. Break an API assertion or browser journey; native evidence and AQR must show failure.
5. Change submitted manifest/candidate/config digests; audit must report binding failures.
6. Missing activation confirmation must be rejected by the typed client.
7. Quorum must never satisfy a deterministic gate.
8. Extension disabled: the card omits it and existing core skills still work.
9. Record any tool-specific adapter or platform failures rather than hiding them.

## Return to the user / cloud thread

Provide:
- Both main commit SHAs and observed version/provenance values.
- The application tested, runtime/toolchain/browser versions and actual target URL.
- Pass/fail/untested matrix for native layers and A2A bindings.
- Actual response excerpts and paths/digests of reports, traces and screenshots.
- Reproduction steps, logs and proposed diffs for each defect.
- Any native Mac UI work needed for a product-facing extension flow.

Do not tag or publish a release. The user will decide after reviewing real results.
The previous cloud validation passed 131 relevant SuperQode tests, SuperGauge
conformance tests, independent Node exchange and a wheel smoke check; it did not
establish real application browser/mobile compatibility. This local work closes
that evidence gap.
