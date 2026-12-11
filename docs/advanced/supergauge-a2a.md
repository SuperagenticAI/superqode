# SuperGauge over A2A (independent draft)

SuperQode implements the [SuperGauge A2A profile](https://github.com/SuperagenticAI/supergauge/blob/main/bindings/a2a/v1.md)
for record auditing and evidence exchange. It uses existing SuperGauge profiles,
including checked application coverage in `sg/app-verification@0.2`.

Enable it explicitly from a source checkout with the A2A extra installed:

```bash
uv run --extra a2a superqode serve a2a --supergauge-extension
```

Existing A2A skills and extension-unaware clients keep their previous behavior.
The generated card advertises the extension only when enabled. This is an
independent draft; deployment, domain documentation and upstream listing remain
release steps.

## Produce and exchange a local verification record

Configure native checks and review the test baseline before sealing it:

```bash
sq quorum init
sq quorum doctor
sq quorum seal
sq verify --out .superqode/verify-out
```

Every enabled command adapter requires `report_path`. It receives
`SUPERGAUGE_RESULT_PATH` and writes a fresh JSON result document there.
An API command example is:

```json
{
  "format": "supergauge.layer-result/1",
  "layer": "api",
  "endpoints_checked": 3,
  "server_errors": 0
}
```

Use actual runner results; do not emit fixed counts. Native Playwright JSON
reports require the generated runtime-listener fixture. Other tools can use
the versioned layer-result adapter contract documented in SuperGauge RFC 0009.

`sq verify` records candidate source bytes (including dirty/untracked Git files),
the full configuration digest, required/omitted layers and a stored evidence
manifest. Config values such as credentials contribute to the digest but are
not copied into the manifest. Review native reports before sharing them.

Local host execution reports the checks that ran. It does not establish
independent grading, a sealed held-out split, isolated workers, a replayable
ledger or release authorization. Passing local checks therefore produce a
`hold` record, usually L1. The CLI exits zero when local verification checks
pass; a release pipeline must separately enforce its recorded assurance policy:

```bash
sq gauge gate .superqode/verify-out/record.yaml --level L2 --require-ship
```

That gate will reject an ordinary local hold record. External supervised
execution must establish the higher-assurance facts; setting flags in a local
record is not evidence.

## Client

```python
import json
from pathlib import Path
import yaml
from superqode.a2a import A2AClient

record = yaml.safe_load(Path(".superqode/verify-out/record.yaml").read_text())
manifest = json.loads(Path(".superqode/verify-out/evidence-manifest.json").read_text())

async with A2AClient("http://127.0.0.1:8000") as client:
    task = await client.send_supergauge_record(
        record,
        operation="exchange-record",
        manifest=manifest,
        expected_candidate_digest=record["subject"]["candidate"]["digest"],
        expected_config_digest=record["verification"]["config_digest"],
    )
    result = task.artifacts[0].parts[0].data
```

The helper checks discovery, selects A2A 1.0, explicitly requests activation and
rejects a response without confirmation. `recordJson` preserves the serialized
record, including signature fields. It does not authenticate the signature.

## Operations and check results

- `audit-record`: validate a submitted record and report schema, level,
  profile and supplied binding failures.
- `exchange-record`: additionally return the submitted record unchanged,
  with any supplied inline manifest.

The adapter compares an inline manifest digest and its candidate/config links.
Referenced artifacts are not fetched. Signature verification and evidence replay
are explicitly `notChecked`. Every result carries
`authorizationGranted: false`.

A completed audit task may contain a failed conformance result. Envelope
validation errors use core A2A invalid-parameters handling. JSONRPC, HTTP+JSON,
streamed artifact output, task ownership and existing request limits use the
normal server.

## Maintaining checker parity

Run `python scripts/sync_supergauge_contract.py --source ../supergauge` after a
reviewed specification update. It copies the shared conformance module, schemas,
measure registry and fixtures, recording source content digests. Commit the
resulting files together. The fixture and vendored-content tests detect drift.

The specification/schema change is proposed in SuperGauge RFC 0009 and requires
that repository's normal core review. A working implementation is not standards
approval.

## Local release preparation

Main uses engine 2.38.0.dev0 and checker 0.3.0.dev0 for source validation, without
a release tag. Follow the [local agent handoff](supergauge-local-handoff.md) for
real browser/API/contract calls, visible evidence and A2A round trips.

Development main keeps the last deployed discovery document in
`examples/a2a/agent-card-published.json`; `agent-card.json` tracks the current
runtime candidate. Stable and RC builds check the candidate against the public
host, so the development baseline does not weaken release publication checks.
