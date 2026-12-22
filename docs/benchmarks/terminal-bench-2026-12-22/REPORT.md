# Terminal-Bench 2.1 harness comparison — 22 December 2026

**35 trials · 7 tasks · 5 harnesses · 1 attempt per cell · identical hosted model**

This is a small independent study, not an official Terminal-Bench submission. It
compares five coding-agent harnesses driving the **same hosted Qwen4-35B-A3B
deployment** with matched inference settings on seven pinned Terminal-Bench 2.1
tasks, graded by the official task verifiers through Harbor 0.23.0.

The unit of comparison is the **harness with its native prompt and tools**.
The SuperQode entry is specifically **SuperQode WorkBench** — the WorkBench ACP
harness (`SUPERQODE_ACP_SPEC=template:workbench`, engine `2.50.1+workbench.1`) —
not the SuperQode CLI, TUI, RLM, or any other SuperQode harness.
"Codex" here means the Codex CLI driving Qwen, not OpenAI's flagship models.
Nothing here establishes how the products compare with their own default models.

## Headline result

**SuperQode WorkBench leads with 4/7 tasks solved (57%)**, ahead of Codex and Grok Build
(3/7 each), then Pi and OpenCode (2/7 each). Overall 14/35 trials passed (40%).

| Harness | Light study (2 easy tasks) | Main study (5 hard tasks) | Combined |
|---|---|---|---|
| **SuperQode WorkBench** | 2/2 | **2/5** (+1 invalid) | **4/7 (57%)** |
| Codex | 2/2 | 1/5 | 3/7 (43%) |
| Grok Build | 2/2 | 1/5 | 3/7 (43%) |
| Pi | 2/2 | 0/5 | 2/7 (29%) |
| OpenCode | 2/2 | 0/5 | 2/7 (29%) |

The two studies use **disjoint task sets** and are reported separately; the
combined column is a headline pass rate only, not a per-task comparison.

## Per-task outcomes

`reward 1.0` = pass, `0.0` = fail. **Invalid** means no verifier reward was
produced (agent timeout); it is not counted as a pass or a fail.

### Light study — 10/10 pass

| Task | SuperQode WorkBench | Codex | Pi | Grok Build | OpenCode |
|---|---|---|---|---|---|
| fix-git | pass | pass | pass | pass | pass |
| git-multibranch | pass | pass | pass | pass | pass |

### Main study — 4 pass, 20 fail, 1 invalid

| Task | SuperQode WorkBench | Codex | Pi | Grok Build | OpenCode |
|---|---|---|---|---|---|
| headless-terminal | fail | **pass** | fail | fail | fail |
| large-scale-text-editing | **pass** | fail | fail | fail | fail |
| adaptive-rejection-sampler | **pass** | fail | fail | fail | fail |
| schemelike-metacircular-eval | fail | fail | fail | fail | fail |
| fix-ocaml-gc | invalid¹ | fail | fail | **pass**² | fail |

Every main-study task had exactly one solver except
`schemelike-metacircular-eval`, which no harness solved.

¹ SuperQode WorkBench hit Harbor's 1-hour agent timeout while rebuilding the OCaml
compiler; no verifier reward was produced, so the cell is **invalid**, not a
fail. Wall time 7,312 s including the verifier phase.
² Grok Build's agent hit its per-trial spend cap and the 1-hour agent timeout,
but the work it had already applied was graded afterwards and the official
verifier returned reward 1.0. The pass stands as recorded; the timeout is
disclosed in the raw `result.json` (`exception_info`).

## Method

- **Dataset**: `terminal-bench/terminal-bench-2-1`, snapshot
  `sha256:7d7bdc1c…ad3a0699a`, pinned source commit `d49e28f1`. Each task was
  invoked by its recorded content hash (see `manifest.json`).
- **Model**: hosted `qwen4-35b-a3b` on Alibaba Model Studio (Singapore
  international endpoint), reached through a local metering gateway that held
  the billing key outside the containers, forced the model name, capped output
  at 8,192 tokens and enforced per-trial and global spend limits.
- **Matched settings**: high reasoning effort wherever the harness exposes it;
  `HLB_CONTEXT_WINDOW=1000000`, `HLB_MAX_OUTPUT_TOKENS=8192`,
  `HLB_REASONING_EFFORT=high` for SuperQode WorkBench; web search disabled where
  applicable. Native prompts and native tools were kept for every harness.
- **Versions** (recorded per trial in `result.json`): Harbor 0.23.0; SuperQode WorkBench
  2.50.1+workbench.1 (wheel SHA-256 `9f9b7253…d6dbe5ca`); Codex 0.179.0; Pi
  1.11.0; Grok Build 1.0.116; OpenCode 1.19.6.
- **Environment**: macOS on Apple Silicon, Docker Desktop (16 CPUs, ~7.65 GiB
  allocated), linux/amd64 task containers via emulation, disposable
  unprivileged trials, official verifiers, binary rewards.
- **Run windows (UTC)**: light study 09:54–11:37; main study 12:18–20:59.
- **Order**: fixed per task (SuperQode WorkBench, Codex, Pi, Grok Build, OpenCode).

## Deviations and incidents (disclosed)

1. **Single attempt per cell.** No repeats, no bootstrap intervals. Differences
   of one task are within noise for a sample this size.
2. **7 of 43 planned tasks.** The study covers a curated subset, not the full
   frozen manifest; it cannot estimate the full board without selection bias.
3. **Fixed run order**, not rotated across tasks as the original plan required.
4. **Host process loss** during `schemelike-metacircular-eval-pi`: the runner,
   gateway and watcher were killed mid-trial at 17/25. The cancelled setup was
   archived and the trial rerun; the gateway was restarted with spend restored
   from the meter ledger (accounting-only patch). The published CSV contains
   the rerun.
5. **fix-ocaml-gc timeouts**: SuperQode WorkBench's agent timed out at 1 h (invalid);
   Grok Build hit its spend cap and the 1 h agent timeout but its verifier
   subsequently passed (see notes above).
6. **Hosted model drift**: the model is a provider-hosted alias, not a local
   checkpoint. Provider-side behavior can change between dates; the run date
   and endpoint are recorded for that reason.
7. **Published scripts are pinned variants** of the run scripts: comparator
   versions are pinned to the achieved versions, and dollar rates/caps were
   moved to environment variables so no pricing or budget figures are
   published. Enforcement logic is unchanged. The `uv` bootstrap inside
   `run-acp.sh` fetched the then-latest `uv` release; that build-tool version
   was not recorded and remains unpinned (it does not affect scoring).
8. **SuperQode WorkBench wheel source**: 1155/1157 packaged modules are byte-identical to
   commit `e65b0650`; the two exceptions are the version stamp and a
   pre-release `specmem_core.py` that is not on the ACP task path. The wheel
   binary is not redistributed here; its SHA-256 is pinned in `manifest.json`.

## Reading the raw evidence

- `results-light.csv`, `results-block1.csv` — one row per trial:
  `trial,task,agent,outcome,reward,seconds,harbor_rc,result`.
- `evidence/<trial>/result.json` — Harbor's structured record: task hash,
  config, agent version, token usage, verifier reward, exceptions, timestamps.
- `evidence/<trial>/verifier-test-stdout.txt` — the official verifier's test
  output for that trial.
- Raw files use the legacy short labels `sq` (= SuperQode WorkBench) and `grok`
  (= Grok Build); the mapping is pinned in `manifest.json`. The raw
  `result.json` records the Harbor registry display name `SuperQode` for the
  WorkBench harness; the evidence files are hash-pinned and were not relabeled.
- Local absolute paths were replaced with `<run-root>`/`<home>` and credential
  fields redacted; nothing else was altered.

Verify every published number against the raw evidence:

```bash
python3 verify_results.py
```

## Limitations

One attempt per cell, seven tasks, binary rewards and a hosted model mean this
study shows **direction, not a ranking with statistical confidence**. In
particular the SuperQode WorkBench-vs-Codex/Grok margin is one task. Treat small gaps as
inconclusive. Cost figures are intentionally omitted from this publication.

See [README](README.md) for full reproduction steps.
