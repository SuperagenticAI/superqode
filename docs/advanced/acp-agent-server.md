# ACP Agent Server

`superqode serve acp` runs SuperQode as an **Agent Client Protocol (ACP) agent** on stdio. Any ACP client (Zed, JetBrains IDEs, Neovim, Devin Desktop, or the Harbor benchmark framework) can drive SuperQode as its coding agent.

This is the inverse of [ACP Agents](../providers/acp.md), where SuperQode is the *client* connecting to other agents. Here SuperQode is the agent, and the loop it runs is your [HarnessSpec](harness-system.md) rather than a fixed pipeline.

The same stdio entry point now serves v1 and v2 Preview. The editor chooses a
version during initialization; the server selects the highest implemented
version at or below that request. Use `--protocol-version 1` to restrict future
connections to v1, or `--protocol-version 2` for a v2-only deployment. See
[protocol controls](../cli-reference/acp-commands.md) and
[validation results](acp-v2-validation.md) for scope and rollout limits.

On v2, a prompt response acknowledges user-message insertion. Foreground
completion is a separate state update. Session listing (with cursor pagination),
durable resume, replay, submission deduplication, task cancellation, and
client-supplied `stdio` and `http` MCP servers (`session.mcp`) are implemented.
Client-supplied MCP servers are applied per session without persisting
credentials to the session ledger. The server does not advertise additional
workspace roots or custom system prompts.

```bash
superqode serve acp                       # stdio, Workbench harness in auto mode
superqode serve acp --mode ask            # prompt on all tool approvals
superqode serve acp --spec harness.yaml   # pin one HarnessSpec
superqode serve acp --harness strands --provider ollama --model YOUR_INSTALLED_MODEL
```

---

## Quick start in Zed

Add SuperQode to `~/.config/zed/settings.json`:

```json
{
  "agent_servers": {
    "SuperQode": {
      "command": "uvx",
      "args": ["superqode==2.37.14", "serve", "acp"],
      "env": {
        "SUPERQODE_ACP_PROVIDER": "openrouter",
        "SUPERQODE_ACP_MODEL": "anthropic/claude-sonnet-4.6",
        "OPENROUTER_API_KEY": "sk-or-..."
      }
    }
  }
}
```

Open the Agent Panel, start a SuperQode thread, and prompt. By default, SuperQode runs the **Workbench** harness in **`auto` mode**: normal workspace reads, edits, and non-destructive test/build commands execute without permission popups. Destructive shell commands (such as `rm -rf`, `git push`, `git reset --hard`, `git clean -f`, `DROP TABLE`, `dd if=`) and writes to sensitive files (`.env`, `.ssh/`, `.pem`, `.key`, `.git/config`) still trigger native ACP permission dialogs (Allow once / Always allow / Reject). Pass `--mode ask` or set `SUPERQODE_ACP_MODE=ask` to require confirmation on all approvals.

SuperQode includes an [ACP agent registry](https://github.com/agentclientprotocol/registry) bundle (`install/acp-registry/superqode/` with `agent.json` and `icon.svg`) for one-click installation in Zed and JetBrains IDEs.

### Hosted read-only ACP 1.1 endpoint

For zero-install discovery and static factory checks without local repository access, SuperQode also serves a read-only ACP `1.1` Streamable HTTP endpoint at `https://acp.superqode.dev` (`/.well-known/acp.json`) supporting `/shortlist`, `/blueprint`, `/validate`, `/audit`, and `/help`. Coding execution with Workbench stays strictly local over stdio so your repository and API keys never leave your machine. See [Hosted Protocols](../integrations/hosted-protocols.md).

---

## How a session picks its harness

Each ACP session resolves a HarnessSpec, in order:

1. `--harness <name>` or `SUPERQODE_ACP_HARNESS` pins a catalog harness, including Strands
2. `--spec <path>` or `SUPERQODE_ACP_SPEC` (see template selection below)
3. `superqode.local.yaml` in the session's working directory
4. `harness.yaml` in the session's working directory
5. The first spec under a conventional harness directory (`.superqode/harness/`, `harness/`, ...)
6. The built-in **Workbench** template (`workbench`) in `auto` approval mode as the default fallback

The editor runs the selected catalog harness or harness file versioned with the
open project. Pass only one of `--harness`, `--spec` and `--dir`.
For the isolated Strands setup and its permission limits, see
[AWS Strands harness](strands-harness.md#use-from-acp-tui-cli-and-macos).

### Template selection without a spec file

`SUPERQODE_ACP_SPEC` also accepts `template:<name>` to pin any built-in template:

```bash
SUPERQODE_ACP_SPEC=template:qwen-coding superqode serve acp
```

Run `superqode harness list-templates` for the available names. This matters most in benchmark containers, where no spec file exists and you want to control or compare harness variants per run.

---

## Model resolution

The session's provider and model resolve in order:

1. `--provider` / `--model` flags
2. `SUPERQODE_ACP_PROVIDER` / `SUPERQODE_ACP_MODEL` environment variables
3. `HARBOR_ACP_REQUESTED_MODEL` (set by Harbor with the benchmark's `--model` value)
4. The spec's `model_policy.primary` (for example `ollama/qwen3-coder`)

V1 clients may switch models through ACP `session/set_model`; SuperQode accepts
`provider/model` references or bare model ids. V2 exposes typed config options.
The current v2 harness pins its model at session creation and offers a boolean
reasoning-display option. Start a new session to select another model.

---

## Authentication

SuperQode needs no login for local or BYOK use. If the client advertises support
for terminal authentication, the initialize response offers one **terminal auth**
method, `superqode-setup`, which runs:

```bash
superqode local init --repo .
```

This interactive setup detects your hardware, recommends a local model, and generates a starter harness for the project. Run it once per project from the editor's auth prompt, or skip it entirely if the project already has a harness or you use environment variables.

---

## What the client sees

Harness events map onto ACP session updates:

| Harness event | ACP update |
|---------------|------------|
| `model_delta` / `delta` | Agent message chunk |
| `thinking` | Agent thought chunk |
| `tool_call` | Tool call start (with read/edit/search/execute kind) |
| `tool_result` | Tool call completion or failure, with clipped output |
| `approval_required` | Permission request (allow once / always / reject) |
| `session/cancel` from the client | Stops the running turn (`stopReason: cancelled`) |

Full tool output and the complete event graph stay in the harness run store (`.superqode/sessions/`), inspectable with `superqode harness events <run-id>`.

---

## Running on Terminal-Bench with Harbor

[Harbor](https://www.harborframework.com/) is the official runner for Terminal-Bench. SuperQode runs on the benchmark without adapter code: Harbor installs it inside each task container from the ACP registry manifest, speaks ACP to it, and records the full trajectory.

The current public dataset is Terminal-Bench 4.0 (`terminal-bench/terminal-bench@4.0.0`). Older aliases such as `terminal-bench@2.0` still work for historical suites; they are not comparable to 4.0. The start-to-finish benchmarking plan is [Benchmarking SuperQode](benchmarking.md).

Once SuperQode is in the ACP registry:

```bash
harbor run -d terminal-bench/terminal-bench@4.0.0 -a acp:superqode -m <provider/model>
```

Or point at a local registry manifest (before the registry listing, or to test manifest changes):

```bash
harbor run -d terminal-bench/terminal-bench@4.0.0 \
  -a acp \
  --ak registry_entry_path=install/acp-registry/superqode/agent.json \
  --ak auth_policy=disabled \
  -m ollama/qwen3-coder \
  -k 1 -o jobs
```

The benchmark's `-m` flag reaches SuperQode automatically via `HARBOR_ACP_REQUESTED_MODEL`.

### The `benchmark-coding` template

Interactive harnesses ask clarifying questions; benchmarks have no user to answer them. The built-in `benchmark-coding` template is the coding harness with an autonomous stance (never ask the user, investigate recoverable state such as reflog, stashes, and backups, always apply a concrete attempt, and verify before finishing) plus `yolo` approvals, since the task container is the sandbox:

```bash
harbor run -d terminal-bench/terminal-bench@4.0.0 -a acp:superqode -m <provider/model> \
  --ae SUPERQODE_ACP_SPEC=template:benchmark-coding
```

### Measuring the harness effect

Because the harness is selectable per run, you can benchmark the same model across harness variants and measure the effect of each configuration:

```bash
for t in coding benchmark-coding no-tool; do
  harbor run -d terminal-bench/terminal-bench@4.0.0 -a acp:superqode -m <provider/model> \
    --ae SUPERQODE_ACP_SPEC=template:$t -o jobs/$t
done
```

The score deltas between those runs are pure harness effect: same model, same tasks, one variable changed.

### Local models from task containers

Task containers cannot see `localhost` on your host. Point SuperQode's Ollama provider at the host gateway:

```bash
--ae OLLAMA_HOST=http://host.docker.internal:11434
```

---

## Options

| Option | Description |
|--------|-------------|
| `--spec PATH` | Pin one HarnessSpec for all sessions |
| `--dir PATH` | Directory of specs for discovery |
| `--provider` | Provider override (env: `SUPERQODE_ACP_PROVIDER`) |
| `--model` | Model override (env: `SUPERQODE_ACP_MODEL`) |

stdout carries JSON-RPC; human-facing output goes to stderr.
