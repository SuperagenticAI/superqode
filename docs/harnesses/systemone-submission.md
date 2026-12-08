# SystemOne submission profile

This page is the source-linked profile for **SystemOne** (`systemone`, alias `systemone-coding`). The harness to send to [Harness Lens](https://huggingface.co/spaces/harness-hub/harness-lens) and, after a Harbor smoke, to Joel Niklaus's [Harness Leaderboard](https://huggingface.co/spaces/harness-hub/harness-leaderboard) is **Workbench** (`workbench`). The smoke below is why.

Submit one harness. Workbench and SystemOne solved the same held-out tasks, and Workbench used fewer tokens and less money. Pi and oh-my-pi are already on the leaderboard, so PiPy is not the row to add. SystemOne remains the profile in the Lens draft under `docs/harnesses/lens/superqode-systemone/`, because that folder describes the discovery loop.

The leaderboard does not accept a self-serve score. Runs are launched by the Space owner. Harness Lens does accept a suggestion: sign in on the Space and use Suggest, or open a Community discussion. A folder under `harnesses/<id>/` is how a maintainer adds the entry. The draft for that folder is `docs/harnesses/lens/superqode-systemone/`.

Line numbers below match the working tree. Pin them to a full commit SHA before opening the Harness Lens PR. `npm run verify` checks that each anchor is a literal substring of the cited lines.

## What the leaderboard actually measures

From the leaderboard README (fetched 2026-12-08):

- Same model weights, one reasoning effort, three attempts, public trajectories.
- Current models include GLM-5.3-Flash and DeepSeek-V4.1-Flash (low and high effort), plus Flint, Ripple-65B-Preview, Inkling 2 Mini, and Qwen4 35B-A3B.
- Benchmarks are Terminal-Bench 2.1 (internet on) and DeepSWE v1.1 (offline since 2026-10-23).
- Nothing in the run caps steps, tokens, or cost. Each harness still compacts and limits replies by its own code. Those choices are recorded in `docs/harness-settings.md`.
- If a harness sends no reply limit, the metering proxy fills the model's longest reply. A strict route then returns HTTP 400 when input plus that limit exceeds the window.
- The metering proxy records token cost. Local harness logs are only for our own smoke tests.
- Every trajectory is scanned with [atif-scan](https://github.com/huggingface/atif-scan). A pass where the agent saw the hidden tests or the reference solution counts as a fail.
- The current README harness list does not include an RLM row.

## Harbor invocation

Point the OpenAI provider at the in-sandbox meter. Do not use the `doubleword` provider for the board: that provider has its own host and would skip the meter.

```bash
export OPENAI_BASE_URL="http://127.0.0.1:<meter>/v1"
export OPENAI_API_KEY="<sandbox dummy key>"
export HLB_CONTEXT_WINDOW="<model context window>"
export HLB_MAX_OUTPUT_TOKENS="<model longest reply>"
export HLB_REASONING_EFFORT="low"   # or high / max
# DeepSWE only. Leave HLB_OFFLINE unset on Terminal-Bench.
# export HLB_OFFLINE=1
sq harness run systemone \
  --provider openai \
  --model "<route model id>" \
  --json \
  --atif trajectory.json \
  --prompt "<task>"
```

`SUPERQODE_CONTEXT_WINDOW`, `SUPERQODE_MAX_OUTPUT_TOKENS`, and `SUPERQODE_REASONING_EFFORT` are accepted as aliases. Per-run metadata wins over the environment, then the spec default (`src/superqode/harness/backends/runtime.py`, `HLB_CONTEXT_WINDOW` at lines 428-438).

## Harness Lens dimensions

The Space README groups harnesses into nine topics. The taxonomy file fetched on 2026-12-08 also has an `agent_loop` dimension, so the draft folder covers ten. `docs/harnesses/lens/superqode-systemone/harness.yaml` uses those ids.

### 1. System prompts

SystemOne uses system level `full`, inherited from the workbench template (`src/superqode/harness/templates.py`, `system_level` inside `workbench_template`, and `systemone_template` at lines 200-236).

The full prompt is `SYSTEM_PROMPTS[SystemPromptLevel.FULL]` in `src/superqode/agent/system_prompts.py` lines 195-230. The anchor is `You are an expert coding assistant with access to the following tools:`.

The loop appends the provider/model identity and any project instructions (`src/superqode/agent/loop.py` lines 84-104).

### 2. Tools

The model-visible catalogue is `ToolRegistry.coding()` (`src/superqode/tools/base.py`, `def coding` at line 357). With Monty installed that registry has 29 tools:

`read_file`, `write_file`, `create_file`, `list_directory`, `edit_file`, `insert_text`, `patch`, `multi_edit`, `apply_patch`, `todo_write`, `todo_read`, `batch`, `bash`, `shell_session`, `grep`, `glob`, `local_code_search`, `repo_search`, `code_search`, `python_repl`, `web_search`, `web_fetch`, `view_image`, `ask_user`, `confirm`, `compact`, `dynamic_workflow`, `dynamic_workflow_script`, `get_context_remaining`.

`systemone_template` sets `deferred_tools: all` and unified discovery (`templates.py` lines 210-232). `apply_deferred_tool_policy` with policy `all` defers only `DEFAULT_DEFERRABLE` (`src/superqode/tools/tool_search.py` lines 35-65 and `def apply_deferred_tool_policy` at line 106). On the coding registry that hides `code_search`, `shell_session`, `view_image`, `web_fetch`, and `web_search`, and adds `tool_search`. The first model call therefore sees 25 tool schemas. Five of the coding tools stay registered and hidden until `tool_search` activates them.

`python_repl` stays visible. Its registry name is `python_repl`, and the deferrable list names `monty_python_repl`, so the defer list does not hide it.

`SUPERQODE_OFFLINE=1` or `HLB_OFFLINE=1` discards `web_search`, `web_fetch`, `fetch`, and `download` after the deferred-tool policy (`drop_offline_tools` in `src/superqode/tools/tool_search.py` at line 345, called from `AgentLoop.__init__`). A discarded tool is removed from the registry, so `tool_search` cannot activate it. DeepSWE sets the flag. Terminal-Bench leaves it unset.

Jev tool routing and the tool gate default to shadow. A missing decision key, a timeout, or Airplane Mode fails open (`SystemOneSpec` in `src/superqode/harness/spec.py` lines 250-272). Shadow mode logs the decision and does not change the tool call.

### 3. Agent loop

There is no turn cap. `max_iterations: 0` means the loop runs until the model stops, errors, or pauses for approval (`loop.py` line 614 and the comment at line 3451).

### 4. Edit format

Edits go through `edit_file`, `insert_text`, `patch`, `multi_edit`, and `apply_patch`. `apply_patch` is the patch grammar tool (`src/superqode/tools/apply_patch.py`). `edit_file` is a search-and-replace edit (`src/superqode/tools/edit_tools.py`). There is no separate diff-fenced edit channel.

### 5. Context compaction

Auto-compaction is on. `SUPERQODE_AUTO_COMPACT=0` turns it off (`src/superqode/agent/loop.py`, `def _compaction_active` at line 2122). `SUPERQODE_ENABLE_SUMMARIZATION=1` also forces it on. It does not have to be set for compaction to run.

The trigger is `min(window - reserve, ceiling)` (`def _compaction_budgets` at lines 2345-2364):

- `reserve = max(1024, min(16384, floor(0.20 * window)))` unless `compaction_reserve_tokens` is set.
- `ceiling` defaults to 200,000 tokens (`DEFAULT_MAX_COMPACTION_TOKENS` at line 2272). `SUPERQODE_COMPACT_AT_TOKENS=0` (also `full`) removes the ceiling.

On a 1,048,576-token window the trigger is 200,000 tokens. That is the shipped behavior the board would record. It keeps long Terminal-Bench prompts cheaper. A harness that waits until about 80 percent of that window keeps earlier turns longer.

For windows of at least 81,920 tokens the Lens formula is `min(200000, window - 16384)`. Smaller windows use the 20 percent reserve instead of 16,384. Say that in the note. Do not publish a single ratio as if it covered every window.

The summary prompt is `COMPACTION_PROMPT` in `src/superqode/agent/compaction.py` lines 25-63. The caller keeps the system prompt and a token-budgeted tail (`_maybe_summarize` around line 2513). Tool output that reaches the model is also capped at 32,768 bytes (`MAX_TERMINAL_OUTPUT_BYTE_LIMIT` in `src/superqode/agent/terminal_output_limits.py` line 29).

### 6. Subagents

`ToolRegistry.coding()` does not register `sub_agent`. SystemOne's default catalogue has no sub-agent tool. `dynamic_workflow` and `dynamic_workflow_script` are in the catalogue. An internal child `AgentLoop` exists for tools that delegate (`async def _run_sub_agent` in `loop.py` at line 1674). That path is not part of the default SystemOne tool list.

### 7. Permissions

The template uses sandbox `local` and approval profile `balanced`, with read, write, and shell allowed (`coding_template` at `templates.py` lines 130-136). `allow_network` stays at the spec default `false` (`ExecutionPolicySpec` in `spec.py` lines 77-85). The compiler denies the network tool group, which is `fetch` and `download` (`src/superqode/harness/compiler.py` lines 104-105, `src/superqode/tools/permissions.py` lines 81-82).

The network tool group is `fetch` and `download`. `web_search` and `web_fetch` are separate tools. With the offline flag unset they stay deferred, and `tool_search` can activate them. `HLB_OFFLINE=1` (alias `SUPERQODE_OFFLINE`) removes `web_search`, `web_fetch`, `fetch`, and `download` before the first model call. DeepSWE sets that flag because the container has no network. Terminal-Bench leaves the flag unset and keeps container internet. Shell egress to an untrusted host is hard-denied only when `SUPERQODE_NET_STRICT` is on (`strict_mode` in `src/superqode/agent/network_policy.py` line 170).

### 8. Project instructions

Before each session the loop appends project instructions (`loop.py` lines 99-104) via `load_project_instructions` (`src/superqode/skills.py` lines 192-263). It reads `AGENTS.md`. In a directory that has no `AGENTS.md`, it reads `CLAUDE.md`. Closer directories come later in the prompt. `ContextSpec.instruction_files` also names `SUPERQODE.md` (`spec.py` line 152). This loader does not read `SUPERQODE.md`.

Conditional `sq:when` blocks are omitted from the always-on text only when `SUPERQODE_CONDITIONAL_INSTRUCTIONS` is enabled (`loop.py` `def _refresh_opt_in_instructions` at line 1470).

### 9. Extensibility

SystemOne is a built-in `HarnessSpec` (`systemone_template`). A user file can set `inherits: systemone`. MCP servers attach through the harness MCP runtime. When code mode is available and `mcp_code_mode` is absent, the runtime registers `MCPCodeModeTool` (`runtime.py` lines 483-487). Hooks come from the spec via `build_hook_registry` in the same function.

### 10. Model providers

The builtin runtime uses `LiteLLMGateway` for every provider other than the `synthetic` test gateway (`def _gateway_for_request` in `runtime.py` at line 538). The OpenAI provider sends `OPENAI_BASE_URL` when set (`_DIRECT_OPENAI_BASE_URLS` in `src/superqode/providers/gateway/litellm_gateway.py` at line 921). That is the Harbor meter path.

Reasoning effort comes from the spec, then `SUPERQODE_REASONING_EFFORT`, then `HLB_REASONING_EFFORT` (`runtime.py` lines 437-438). The meter also enforces effort on the way out. Sending it from the harness keeps the body and the meter on the same value.

There is no step cap. `max_iterations: 0` means unlimited (`loop.py` line 614 and the comment at line 3451).

## Reply limit

When `context_window` is set (Harbor env, run metadata, or the spec), each model call clamps `max_tokens` to the estimated prompt subtracted from the window, minus 8,192 tokens (`src/superqode/agent/reply_limit.py`, `def clamp_max_output_tokens` at line 17, called from `AgentLoop._bounded_max_tokens` at line 2318). If the harness would have sent no limit, the clamp still sends the room left, so the meter does not substitute the model's longest reply.

The estimate is a UTF-8 heuristic (`estimate_tokens` in `src/superqode/local/context_contract.py`). It is an approximation of a tokenizer. The margin is there so a low estimate still fits. An unknown window does not change the request.

## Decision from the 2026-12-08 smoke

Send **Workbench**.

The run used `deepseek-ai/DeepSeek-V4.1-Flash` on Doubleword, `HLB_REASONING_EFFORT=low`, `HLB_CONTEXT_WINDOW=1048576`, and `HLB_MAX_OUTPUT_TOKENS=65536`. Four held-out pytest tasks (interval merge, nested dict overlay, token-bucket refill, access-log status counts), three attempts, 24 runs. The tests lived outside the agent directory. `sq harness run --json --atif` recorded tokens, cost, and an ATIF-v1.8 file on every run (24/24).

| Harness | Passes | Mean tokens | Mean input | Mean output | Mean cost | Mean time |
| --- | --- | --- | --- | --- | --- | --- |
| workbench | 12/12 | 30,847 | 29,621 | 1,226 | $0.001531 | 6.7s |
| systemone | 12/12 | 36,856 | 34,976 | 1,880 | $0.002083 | 8.4s |

The input gap is on every task. SystemOne advertises the deferred coding catalogue (25 schemas plus `tool_search`). Workbench sends its explicit tool list. One SystemOne token-bucket attempt spent 8,867 completion tokens and $0.0063. The other two bucket attempts still cost more than Workbench's. Total spend for all 24 runs was about $0.043.

`sq harness run --json` prints `tokens_in`, `tokens_out`, `total_tokens`, and `cost_usd` (`src/superqode/commands/harness/run_history.py` around line 357 for a spec run, and the protocol-adapter JSON reads `model.completed` usage). `--atif PATH` writes the ATIF-v1.8 file. The leaderboard bills from the meter. These local fields are the preview. Usage objects that say `input_tokens` / `output_tokens` are counted (`_build_usage` in `src/superqode/providers/gateway/openai_fast.py`).

The tasks are held-out pytest exercises. The leaderboard datasets remain Terminal-Bench 2.1 and DeepSWE v1.1. Keep this table out of a resolve-rate claim. The board ranks cost per solve. On this sample the solve rate matches and Workbench is the cheaper harness, so Workbench is the row to suggest. Use the SystemOne Lens draft if a later Harbor job shows SystemOne solving tasks that Workbench misses at a cost the board still ranks well.

## Still open before a pitch

1. `sq harness run --atif PATH` writes ATIF-v1.8 from the run's harness events (`src/superqode/harness/atif_export.py`). Harbor's ACP install manifest still points at the published package `superqode==2.37.15` (`install/acp-registry/superqode/agent.json`). A container job of that manifest does not include this writer until a release ships it. `atif-scan` can read the file this command writes.
2. One metered Harbor smoke on a real Terminal-Bench task and one offline DeepSWE task, with the env block above, checking that no call returns HTTP 400. Harbor is not installed here, and this session has no meter URL. Docker is available. A container job of the published manifest would run the released package, so it would not exercise the ATIF writer or the offline discard.
3. Revoke the temporary Doubleword key that was pasted into chat. It was stored only in `~/.superqode/auth.json`. Treat it as exposed.

The 200,000-token compaction ceiling is shipped behavior. Leave it unless a Harbor smoke shows tasks dying because earlier turns were summarized too early.
