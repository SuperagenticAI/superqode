# Reproducing the 22 December 2026 Terminal-Bench comparison

This bundle reproduces the 35-trial study in [REPORT.md](REPORT.md): 7 pinned
Terminal-Bench 2.1 tasks × 5 harnesses, one attempt per cell, all driving the
same hosted Qwen4-35B-A3B deployment through a local metering gateway.

Everything needed to verify the **published** results is in this directory and
requires no credentials:

```bash
python3 verify_results.py
```

That checks evidence hashes, recomputes every trial outcome from the raw
verifier rewards, confirms task pins and harness versions, and regenerates the
leaderboard.

## Contents

| Path | What it is |
|---|---|
| `REPORT.md` | Results, method, deviations, limitations |
| `manifest.json` | Frozen dataset/task hashes, versions, wheel hash, run windows, evidence hashes |
| `results-light.csv` / `results-block1.csv` | One row per trial (10 + 25) |
| `evidence/<trial>/result.json` | Harbor's structured per-trial record (credential-scrubbed) |
| `evidence/<trial>/verifier-test-stdout.txt` | Official verifier test output |
| `scripts/run_light.py` | Light-study runner (2 tasks × 5 harnesses) |
| `scripts/run_block1.py` | Main-study runner (5 tasks × 5 harnesses) |
| `scripts/gateway.py` | Metering gateway; billing key stays on the host |
| `scripts/run-acp.sh`, `scripts/agent.json` | SuperQode WorkBench ACP bootstrap + Harbor registry entry |
| `verify_results.py` | Offline verification of every published number |

## Prerequisites

- macOS or Linux host with Docker (the original run: macOS Apple Silicon,
  Docker Desktop, 16 CPUs / ~7.65 GiB allocated, linux/amd64 containers via
  emulation). Expect long compile-heavy trials; `fix-ocaml-gc` needs ~10 GiB
  of container storage and up to 1 h agent + 1 h verifier time.
- Python 3.12+ on the host and [uv](https://docs.astral.sh/uv/).
- Harbor **0.23.0** exactly: `uv tool install harbor-framework==0.23.0`
  (the run used the `harbor` CLI from this package).
- An Alibaba Model Studio (international) API key for `qwen4-35b-a3b`,
  eligible for standard API inference. Put it in a host-only file, e.g.
  `/tmp/model.txt` (one line). **Never** mount this file into a container.
- The SuperQode WorkBench wheel `superqode-2.50.1+workbench.1-py3-none-any.whl`
  (SHA-256 `9f9b7253a81985aad5030ef392dc445e9952535ba14a94f43082a7e2d6dbe5ca`).
  It is not redistributed here. Rebuild from source commit
  `e65b06509267ffe179276d014fdcb32bc59309da` (see the wheel note in
  `manifest.json` for the two disclosed file differences) or request the exact
  artifact by hash. Place it next to the runner scripts.

## Setup

Create a run directory and copy the scripts plus the wheel into it:

```bash
mkdir run && cd run
cp <bundle>/scripts/* .
cp superqode-2.50.1+workbench.1-py3-none-any.whl .
```

1. **Gateway token** (shared secret between runner and gateway, not a provider
   key): `openssl rand -hex 24 > gateway.token`
2. **Provider key file**: point `SQ_BENCH_KEY_FILE` at your host-only key file
   (default `/tmp/model.txt`).
3. **Spend enforcement (optional but recommended)** — the published gateway
   reads dollar rates and caps from the environment; nothing is hardcoded:

   ```bash
   export SQ_BENCH_INPUT_USD_PER_M=...   # provider input rate per million tokens
   export SQ_BENCH_OUTPUT_USD_PER_M=...  # provider output rate per million tokens
   export SQ_BENCH_TRIAL_CAP_USD=...     # per-trial ceiling
   export SQ_BENCH_GLOBAL_CAP_USD=...    # whole-run ceiling
   export SQ_BENCH_RESERVE_USD=...       # conservative per-call reservation
   ```

   Zero/unset disables the corresponding cap; token metering still runs. The
   original run enforced both caps with conservative reservations and refused
   calls that would exceed them.

## Run

```bash
python3 gateway.py &          # listens on :18765, meters every request
python3 run_light.py          # 10 trials: fix-git, git-multibranch
python3 run_block1.py         # 25 trials: the five main-study tasks
```

Runners are resumable: completed trials in `results.csv` are skipped. Progress
is in `status.txt`, per-trial logs in `logs/`, Harbor artifacts in `jobs/`,
and the request ledger in `meter.jsonl`. Create a `STOP` file to halt cleanly
between trials.

Comparator versions are **pinned** in the runners (`version=` agent kwargs) to
the exact versions achieved in the published run: Codex 0.179.0, Pi 1.11.0,
Grok Build 1.0.116, OpenCode 1.19.6. Harbor installs them inside each trial
container at setup. SuperQode WorkBench runs from the pinned wheel via
`run-acp.sh` (Python 3.12 venv inside the container,
`SUPERQODE_ACP_SPEC=template:workbench`).

## Verify a fresh run

Point `verify_results.py` at your run by copying your `results.csv` rows into
the published CSV format and your `jobs/<trial>/.../result.json` files into
`evidence/<trial>/`, then run it. Task refs, checksums and versions must match
`manifest.json`; outcomes are recomputed from verifier rewards, never from
runner exit codes.

## Honest-reproduction notes

- The model is a **hosted alias**; provider behavior can drift between dates.
  Record your run date, endpoint and any observed drift.
- Run order in the published run was fixed per task, not rotated. Rotate if
  you want a stronger design; disclose whichever you use.
- One attempt per cell is weak evidence. Repeat cells before claiming small
  margins.
- A wrapper exit code of zero does **not** establish a passing test — always
  grade from the verifier reward, and treat missing rewards as invalid.
- Keep credentials out of logs and artifacts. The published evidence was
  scrubbed of the gateway token, provider key fields and local absolute paths;
  scan your own artifacts before sharing (`grep -r "sk-" jobs/` is a start).
- The `uv` bootstrap in `run-acp.sh` downloads the latest uv release; that
  build-tool version was not recorded in the original run. Pin it locally if
  you need bit-exact container builds.
