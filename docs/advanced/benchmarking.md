---
title: Benchmarking SuperQode
description: How to run HarnessBench and Harbor on Terminal-Bench 2.1.
---

# Benchmarking SuperQode

[HarnessBench](harnessbench.md) compares SuperQode harnesses on a fixed task set and model. It runs on the host and does not use ACP. Harbor scores SuperQode as an ACP agent. The harness leaderboard datasets are Terminal-Bench 2.1 and DeepSWE v1.1. Keep the two reports separate. They measure different things.

| Harness | Role | Headless |
| --- | --- | --- |
| `core` | Native loop: `read`, `write`, `edit`, `bash` | Start here. Default approvals are `balanced`; set `yolo` for unattended runs |
| `workbench` | Full native tool set, with web search | Harbor leaderboard row. Set ACP `permission_mode=allow` |
| `benchmark-coding` | Coding loop that applies a change and verifies it (`yolo`) | Headless HarnessBench cell |
| `pipy` | Event-first loop, parallel tools, host permissions | `SUPERQODE_PURE_PERMISSIONS_HEADLESS=1` |
| `rlm` | One persistent `python` tool and child agents | Same env var. Lower `max_depth` and `max_children` on the first live run |

MCP is opt-in on a builtin spec (`runtime.config.mcp_servers`). These four templates leave it off.

## Headless smoke

```bash
curl -fsSL https://superqode.dev/install.sh | sh
export SUPERQODE_PROVIDER=deepseek
export SUPERQODE_MODEL=deepseek-v3
export DEEPSEEK_API_KEY=...

superqode -p --harness core --provider "$SUPERQODE_PROVIDER" --model "$SUPERQODE_MODEL" \
  "summarize this repository in 5 bullets"
```

Exit `0` means the run finished. `--mode json` emits `content`, `stopped_reason`, `success`, and `changes`. Swap provider, model, and key if you are measuring a different account.

```bash
SUPERQODE_PURE_PERMISSIONS_HEADLESS=1 \
superqode -p --harness pipy --provider "$SUPERQODE_PROVIDER" --model "$SUPERQODE_MODEL" \
  "summarize this repository in 5 bullets"

SUPERQODE_PURE_PERMISSIONS_HEADLESS=1 \
superqode -p --harness rlm --provider "$SUPERQODE_PROVIDER" --model "$SUPERQODE_MODEL" \
  "Inspect README.md with python and summarize the project"
```

## How to run HarnessBench

HarnessBench fingerprints **spec files on disk**. Names such as `core` are templates, so copy them to YAML first. `superqode harness init` writes that copy. The first argument is the spec `name`; `-o` is the file the manifest will hash.

```bash
superqode harness init core --template core -o core.yaml
superqode harness init benchmark-coding --template benchmark-coding -o benchmark-coding.yaml
superqode harness init pipy --template pipy -o pipy.yaml
superqode harness init rlm --template rlm -o rlm.yaml
```

In `core.yaml` set `execution_policy.approval_profile: yolo`. `benchmark-coding.yaml` already uses `yolo`. Leave PiPy and RLM as generated.

You also need a task file, one provider and model for every cell, an API key, and a disposable clone as `working_dir`. HarnessBench does not reset that directory between harnesses; prefer read-only tasks. A larger suite is `examples/bench/dspy-comprehension.yaml`.

```yaml
# tasks.yaml
tasks:
  - id: smoke-hello
    split: held-in
    prompt: "Reply with exactly: superqode harness ok"
    expect_contains: ["superqode harness ok"]
  - id: repo-readme
    split: held-out
    prompt: |
      Read README.md. Quote the first heading exactly.
    expect_contains: ["#"]
```

Scoring uses `expect_contains` on the response text.

```yaml
# harnessbench.yaml
schema_version: 1
id: core-vs-benchmark-coding
tasks: tasks.yaml
specs:
  - core.yaml
  - benchmark-coding.yaml
provider: deepseek
model: deepseek-v3
runtime: builtin
working_dir: /tmp/superqode-bench-clone
sandbox: local
split: all
repetitions: 3
live: true
```

The manifest must list at least two spec paths. A first run can be `core.yaml` and `benchmark-coding.yaml`. Add `pipy.yaml` and `rlm.yaml` on a later manifest. For those cells export `SUPERQODE_PURE_PERMISSIONS_HEADLESS=1`, and on `rlm.yaml` set `runtime.config.max_depth` to `1` and `max_children` to `2` until cost is known.

```bash
git clone --depth 1 https://github.com/example/repo.git /tmp/superqode-bench-clone

sq harness bench --manifest harnessbench.yaml --output results/core-vs-coding --dry-run
sq harness bench --manifest harnessbench.yaml --output results/core-vs-coding
sq harness bench-verify results/core-vs-coding
```

`--dry-run` checks packaging and skips model calls. `--live` / `--dry-run` override the manifest `live` field. Omit `--output` to write under `.superqode/harnessbench/` with the bench id and a UTC timestamp. `--json` prints the run payload.

A passing live run prints status, winner, fingerprint, and the scorecard path. The directory contains:

```text
results/core-vs-coding/
├── manifest.json
├── scorecard.json
├── scorecard.md
├── artifacts.json
└── raw/
```

`bench-verify` checks that those files still match the recorded checksums. Unknown cost or token fields stay `null`.

A published package includes committed specs and tasks, a held-out split, the full output directory (failures included), and a passing `bench-verify`. Record provider, model, runtime, sandbox, date, and SuperQode version.

Ready-made example in this repository:

```bash
# clone the target repo named in the manifest first
sq harness bench --manifest examples/bench/dspy-comprehension.manifest.yaml \
  --output results/dspy-comprehension
sq harness bench-verify results/dspy-comprehension
```

## Install Harbor

Harbor 0.23 needs `litellm` 1.92 or newer. SuperQode pins `litellm` below 1.92, so the two packages do not resolve in one environment. Install Harbor as its own tool, and install the trajectory checker with the optional extra:

```bash
uv tool install "harbor==0.23.0"
pip install "superqode[bench]"
```

`superqode[bench]` includes the ATIF 2.0 SDK with v1 compatibility. Keep Harbor in the isolated environment above. The local [ATIF v2 exporter](atif.md) is independent of Harbor's ACP converter. The newer runner flags in that guide apply to Harbor 0.30.0 only.

Harbor 0.23's runner imports `text_block` from `agent-client-protocol`. Release 0.9.0 still exports that helper. SuperQode depends on `agent-client-protocol==1.1.0`, and 1.1.0 no longer exports `text_block`. Check the runner installation in your Harbor build. If it is unpinned, it can pull 1.1.0 and exit at import. Pin that one install to `agent-client-protocol==0.9.0` in Harbor's ACP setup command (`harbor/agents/installed/acp.py`). The agent process keeps 1.1.0. A container-wide `UV_CONSTRAINT` of 0.9.0 also applies to `uvx` and makes the SuperQode package uninstallable.

SuperQode's ACP `session/new` result includes a model config option with `category: model` and `type: select`. Harbor 0.23 looks for that option when `--model` is set, then calls `session/set_config_option` before the prompt.

## Check Workbench with Qwen4 before spending credit

From a checkout with the test dependencies installed, run the offline regression tests.

```bash
python -m pytest -q tests/test_workbench_dashscope.py
```

The tests use simulated streaming responses with a real ACP session and a temporary workspace. They check a fragmented file write, the tool result returned to the model, high reasoning effort, usage reporting requests and a 4,096-token test limit. They do not measure model quality or test live credentials.

For `qwen4-35b-a3b`, set `HLB_CONTEXT_WINDOW=1000000` and choose the same explicit output limit and effort for each comparator. The [Model Studio model card](https://www.alibabacloud.com/help/en/model-studio/qwen4-35b-a3b) lists different output limits for thinking and non-thinking. The `qwen-intl` provider uses `QWEN_INTL_API_BASE` and `QWEN_INTL_API_KEY`. For metered experiments through a gateway, use `openai` with the gateway URL and a trial-scoped token. Clear any stale `OPENAI_API_BASE` before using `OPENAI_BASE_URL`. Keep the actual billing credential outside the task containers. Use standard Model Studio inference for automated trials. [Token Plan is interactive only](https://www.alibabacloud.com/help/en/model-studio/token-plan-permissions-and-usage).

A reply limit applies to one model call. Enforce the total budget separately across retries, tools and repeated calls. [Coupon eligibility](https://www.alibabacloud.com/help/en/user-center/how-to-use-coupons) depends on the applicable product, order type and validity at billing time.

## How to run Harbor

Harbor has no built-in SuperQode agent (`-a superqode` is not a Harbor name). The path SuperQode ships is ACP: Harbor installs SuperQode from `install/acp-registry/superqode/agent.json` and runs `superqode serve acp` in the task container. Other Harbor `-a` values (`claude-code`, `codex`, `terminus-2`, `pi`) are those products.

[HarnessBench](harnessbench.md) does not use ACP. `sq harness bench` drives SuperQode harnesses on the host. Use that runner for Core, PiPy, and RLM comparisons that stay off ACP.

A Harbor job that skips ACP would need a custom Harbor installed agent wrapping `superqode -p`. SuperQode does not ship that adapter.

The harness leaderboard datasets are:

| Dataset | Harbor id | Tasks | Network |
| --- | --- | --- | --- |
| Terminal-Bench 2.1 | `terminal-bench/terminal-bench-2-1` | 89 | Internet on |
| DeepSWE v1.1 | `datacurve/deep-swe-1-1` | 113 | Offline |

The board serves the model through its own meter. A local preview of the same open weight uses provider `openai` and points `OPENAI_BASE_URL` at the host you are spending. The harness to send is `template:workbench`. Docker must be running on the host.

```bash
export OPENAI_BASE_URL=https://api.doubleword.ai/v1
export OPENAI_API_KEY=...
export SUPERQODE_ACP_SPEC=template:workbench
export SUPERQODE_ACP_PROVIDER=openai
export SUPERQODE_ACP_MODEL=deepseek-ai/DeepSeek-V4.1-Flash
export HLB_CONTEXT_WINDOW=1048576
export HLB_MAX_OUTPUT_TOKENS=65536
export HLB_REASONING_EFFORT=low
```

One trial (`-k 1`) from a SuperQode checkout. Harbor 0.23 takes `--ae KEY=VALUE`. Pass secrets by shell expansion so the value stays out of the command text you commit:

```bash
harbor run -d terminal-bench/terminal-bench-2-1 \
  -a acp \
  --ak registry_entry_path=install/acp-registry/superqode/agent.json \
  --ak auth_policy=disabled \
  --ak permission_mode=allow \
  -m openai/deepseek-ai/DeepSeek-V4.1-Flash \
  --ae SUPERQODE_ACP_SPEC="$SUPERQODE_ACP_SPEC" \
  --ae SUPERQODE_ACP_PROVIDER="$SUPERQODE_ACP_PROVIDER" \
  --ae SUPERQODE_ACP_MODEL="$SUPERQODE_ACP_MODEL" \
  --ae OPENAI_BASE_URL="$OPENAI_BASE_URL" \
  --ae OPENAI_API_KEY="$OPENAI_API_KEY" \
  --ae HLB_CONTEXT_WINDOW="$HLB_CONTEXT_WINDOW" \
  --ae HLB_MAX_OUTPUT_TOKENS="$HLB_MAX_OUTPUT_TOKENS" \
  --ae HLB_REASONING_EFFORT="$HLB_REASONING_EFFORT" \
  --allow-agent-host api.doubleword.ai \
  -k 1 \
  -n 1 \
  -o jobs/tb21-workbench
```

| Flag | Meaning |
| --- | --- |
| `-d` | Dataset. Use `terminal-bench/terminal-bench-2-1` or `datacurve/deep-swe-1-1` |
| `-a acp` | SuperQode via the registry manifest |
| `--ak registry_entry_path=...` | Local `install/acp-registry/superqode/agent.json` |
| `--ak permission_mode=allow` | Harbor answers ACP approval prompts |
| `-m` | Model id Harbor forwards as `HARBOR_ACP_REQUESTED_MODEL` |
| `--ae` | `KEY=VALUE` copied into the task container. Repeat per variable |
| `--allow-agent-host` | Model host allowed while the agent runs |
| `-k` | Trials per task. Start at `1`. The [HF Harness Leaderboard](https://huggingface.co/spaces/harness-hub/harness-leaderboard/blob/main/README.md) uses `3` |
| `-n` | Concurrent trials. Start at `1` |
| `-o` | Job directory |

`SUPERQODE_ACP_PROVIDER` and `SUPERQODE_ACP_MODEL` win over `-m`. Set both so a Harbor model prefix cannot retarget the call. For a DeepSWE task, add `--ae HLB_OFFLINE=1`. That discards `web_search`, `web_fetch`, `fetch`, and `download`. Keep `--allow-agent-host` so the model call still leaves the sandbox.

The published manifest installs `superqode` from PyPI at the version in `agent.json`. A checkout that has not been released is a different tree. Build a wheel and point a copy of the manifest at that wheel when the job must exercise unreleased code.

After SuperQode is listed in the agent registry, `-a acp:superqode` replaces the `registry_entry_path` and `auth_policy` flags.

Inspect `jobs/tb21-workbench` for failed tasks and timeouts. For an HF-style replication, budget for three attempts per task before raising `-k`.

Task containers cannot reach host loopback. For Ollama pass `--ae OLLAMA_HOST=http://host.docker.internal:11434`.

Record SuperQode version, template, provider, model, dataset id, trial count, and date.

## Order

1. Headless `core`, then optional `pipy` and `rlm` smokes.
2. Copy templates to YAML. HarnessBench `--dry-run`, then live `core.yaml` vs `benchmark-coding.yaml` with `repetitions: 3`.
3. `sq harness bench-verify`.
4. Optional second manifest that adds `pipy.yaml` and a capped `rlm.yaml`.
5. Harbor Terminal-Bench 2.1 with `-k 1` and `template:workbench`.
6. For HF-style replication, use `-k 3` once the single-attempt job finishes cleanly. One DeepSWE v1.1 task with `HLB_OFFLINE=1`.

## See also

- [Terminal-Bench 2.1 harness study, 22 December 2026](../benchmarks/terminal-bench-2026-12-22/REPORT.md): five harnesses on one hosted Qwen deployment, with pinned evidence and a verification script
- [HarnessBench](harnessbench.md)
- [Headless and CI](headless-ci.md)
- [ACP agent server](acp-agent-server.md)
- [PiPy](pipy.md)
- [Native RLM](rlm.md)
- [Harbor Hub, Terminal-Bench 2.1](https://hub.harborframework.com/datasets/terminal-bench/terminal-bench-2-1)
