# Gemini API CLI integration investigation

The follow-up [CodeGem implementation plan](codegem-gemini-api-plan.md) scopes
delivery to CodeGem only and supersedes this investigation's broader proposal
for shared tools across harnesses.

Research date: 2026-12-12. SuperQode was fetched and fast-forwarded to
`77a8caae87f1cd69b7501c682e386c6633aedc60` on `origin/main`. Google's source was
inspected at `7e617922ddb7ffad82b7d272f94967b4dc08b437`. Executable checks used
the published **v0.7.0** Linux x86_64 release, with its archive SHA256 checked
against the published checksums. Development source and published binaries can
differ, even when the source changelog still starts with the same release.

## Recommendation

Integrate **Gemini API CLI (`gemini-api`) as a capability used by existing
harnesses**. Start with the binary plus a project skill. Add a supervised
subprocess service and typed tools when SuperQode needs consistent permissions,
artifact cards, background jobs, and credential handling across runtimes.

It is distinct from **Gemini CLI (`gemini`, `@google/gemini-cli`)**, the
interactive coding agent. SuperQode's `geminicli.com.toml`, ACP catalog entries,
and decisions about displaying that agent do not implement this integration.
Do not register `gemini-api` as an ACP agent or as another coding loop.

An OpenAI-powered Codex session, local Gemma session, or another coding agent can
use `gemini-api` to generate an asset. Its primary model need not be Gemini.
Google API usage has separate credentials, quotas, and billing from the host
agent's subscription.

```text
User task
  -> existing SuperQode harness / coding agent
     -> shell + Gemini API skill                [works with existing tools]
        -> gemini-api -> Google API -> files + structured metadata

  -> supervised Gemini API subprocess service  [proposed product integration]
     -> native typed tools / MCP bridge
     -> approved credentials, bounded jobs, artifact records
```

## What the product supports

The official [AI Studio CLI page](https://aistudio.google.com/docs/cli) describes
a stateless CLI for agents with shell access, scripts, and CI. The
[open-source project](https://github.com/google-gemini/gemini-api-cli) is Apache
2.0 licensed, written in Go, and distributes standalone binaries for macOS,
Linux, and Windows. Building current source requires Go 1.26.10; consuming the
binary does not add a Go or Node dependency to a user's project. The CLI is
experimental/beta and should be pinned in automation.

| Capability | CLI surface | SuperQode use |
| --- | --- | --- |
| Generate and edit images | `image`, repeated `-i`, mask, transparency, upscale, SVG layering | Hero images, icons, reference-guided assets, variants |
| Speech and voice management | `tts`, `voices` | Accessibility previews, narrated demos, UI audio |
| Music and video | `music`, `video`, async/resume | Product walkthroughs and media assets |
| File understanding | `analyze` | PDFs, screenshots, recordings, product specifications |
| Transcription | `transcribe` | Captions, meeting notes, searchable audio/video fixtures |
| Text and structured responses | `generate`, `--body` | Secondary analysis, schema-constrained extraction |
| Probabilistic decisions | `decide` | Experimental triage or scoring with explicit evaluation |
| Managed research/agents | `agent run/status/cancel` | Background research while the coding agent continues |
| File lifecycle | `files upload/get/list/delete` | Reuse large inputs across multiple tasks |
| Remote execution | `environments`, workspace file transfer | Explicit remote agent jobs and sandbox workflows |
| Automation administration | `webhooks`, `triggers`, `credentials` | Later enterprise integrations with separate administration controls |

These are API capabilities, not browser automation. The CLI does not reproduce
every AI Studio/Gemini web-app workflow or grant access through a consumer web
subscription. Model access depends on the API project, billing, region, and
feature availability. Real-time bidirectional Live API sessions need an SDK;
this CLI's request/stream/poll interface is not a replacement for that.

The website currently documents older text/image defaults than source and the
v0.7.0 binary. The inspected binary defaults `image` to
`gemini-nano-banana-3`; source defaults text to `gemini-4-neon`. Treat model IDs
as configurable and confirm availability with the actual installed version and
`models list`/`models get`, rather than copying a permanent model list into
SuperQode. `decide` and the embedded `install-skill` command also appear in the
repository/binary beyond the website's command table.

## Concrete integration points in SuperQode

Paths below are relative to the repository root.

| Existing code | Finding and implication |
| --- | --- |
| `src/superqode/skills.py`, `tools/skill_tools.py` | Core discovers Markdown skills under `.agents/skills`; Google's project install target for Codex uses exactly that directory. |
| `src/superqode/pipy/skills.py` | Default discovery uses `.pi/skills`, `.superqode/pipy/skills`, and the PiPy user directory. Do not assume `.agents/skills` is discovered here. |
| `src/superqode/harness/codegem_adapter.py` | Supports explicit `runtime.config.skill_directories`, passed into the underlying session. Relative values resolve against the launching process directory. |
| `src/superqode/codegem/tools.py` | Existing `bash` can invoke the binary. It inherits child environment variables, merges stderr into stdout, defaults to a 60-second timeout, and caps at 300 seconds. |
| `src/superqode/harness/backends/codegem.py` | CodeGem has exactly six tools and advertises no MCP support. It requires host execution and `approval_profile: none`; it rejects command allowlists and permission rules it cannot enforce. Keep the first integration shell based. |
| `src/superqode/tools/shell_tools.py`, `tools/shell_session.py` | Native shell execution is another immediate route; retain that runtime's own tool policies. |
| `src/superqode/runtime/codex_cli.py` | Runs the Codex app-server with a child environment; Codex owns its shell and normal coding tools. Its effective shell environment and network policy still need checking in a real session. |
| `src/superqode/runtime/codex_host_tools.py` | Host bridge includes memory, WorkOrder, and MCP tools; arbitrary new native tools are not automatically forwarded. MCP is the cleaner shared typed-tool route for Codex. |
| `src/superqode/providers/subscription_env.py` | Codex subscription cleanup strips OpenAI keys, not Gemini keys. Antigravity/Gemini subscription routes strip Gemini keys: cross-vendor shell inheritance cannot be assumed on those routes. |
| `src/superqode/extensions.py` | Opt-in native extensions can contribute tools, skills, context, and hooks. A typed Gemini extension is feasible without expanding Core's default tool set. |
| `src/superqode/harness/mcp_bridge.py`, `desktop_service/acp_mcp.py` | Existing MCP plumbing can expose a separately implemented Gemini API tool service to compatible native and external agents. The CLI itself is not an MCP server. |
| `src/superqode/runtime/antigravity_managed.py` | Already streams hosted Antigravity through Interactions with API-key auth and remote environment tracking. Reuse its behavior where applicable rather than introducing a duplicate managed coding runtime. |
| `src/superqode/harness/backends/managed.py` | Additional managed-agent contracts already exist; distinguish delegated research from replacing the primary harness. |
| `src/superqode/workspace/artifacts.py` | Existing artifact types focus on patches, tests, reports, and evidence. Generated media needs an explicit media record/presentation design rather than being labeled a screenshot. |

Native skill discovery was verified using Google's installed skill. PiPy's
loader also accepted it when given the directory explicitly. External ACP
agents remain responsible for their own skill discovery and shell policies;
SuperQode loading a skill does not automatically install it into every agent.

## Immediate usage

See [the starter example](../../examples/gemini-api-cli/README.md). Install a
pinned binary on the machine/container **where the harness shell executes**,
make it available on `PATH`, and inject `GEMINI_API_KEY` there. Installing only
on the desktop does not equip a remote worker.

The current binary can install its embedded official skill without Node:

```bash
# From the target project root; codex selects the shared .agents/skills location.
gemini-api install-skill --agent codex --no-interactive
gemini-api image "A cloud database icon" --out ./assets/cloud.png \
  --agent-mode --output-format json --dry-run
```

Google's installer does not currently recognize a `superqode` agent target.
Using `codex` here chooses a compatible filesystem destination; it does not
switch SuperQode to Codex. For CodeGem, explicitly configure skill directories
as in the example, or use a directory its underlying PiPy loader searches.

## Requirements for a first-class integration

1. **Setup and diagnosis.** Add a capability entry called “Gemini API tools”
   with binary path/version, credential source presence, and supported commands.
   Keep it separate from model providers and coding-agent connections. Pin
   platform binaries and check published checksums. Do not silently install
   into every runtime or alter the user's Google login.
2. **One subprocess service.** Invoke argument arrays, not generated shell
   strings. Force `--agent-mode --output-format json --no-interactive`, select
   a supported pinned version, set working directory and output roots, drain
   stdout/stderr separately, bound output and execution time, and kill/reap
   subprocess groups on cancellation. Do not use `--raw-response` for media.
3. **Credential mapping.** The CLI accepts `GEMINI_API_KEY` or
   `GEMINI_ACCESS_TOKEN`; it does **not** read `GOOGLE_API_KEY`. SuperQode's model
   paths also accept saved provider credentials, which are not automatically
   exported to arbitrary shell children. Resolve the selected Google tool
   credential and inject it only into the tool process. Do not put secrets in
   argv, tool arguments, trace records, or checked-in harness YAML. A metered
   Gemini tool credential is separate from the primary coding-agent account.
4. **Typed operations.** Begin with `gemini_image`, `gemini_analyze`,
   `gemini_transcribe`, and `gemini_research_start/status/cancel`. Add TTS,
   music/video, and remote environments after their job/artifact lifecycle is
   defined. Prefer an explicit schema for each operation over exposing a
   general arbitrary CLI/body execution tool. Use the same service behind
   native extensions and an MCP facade.
5. **Policy and artifacts.** Check input uploads, network use, output writes,
   and metered tool use before launch. Resolve output paths within the
   selected workspace and account for symlinks; passing `--out` alone does not
   enforce a write boundary. Preserve primary host permissions. Record actual
   model, CLI version, input/output references, MIME, size, job/response ID,
   and provider usage when returned. Validate files before rendering them.
   Add artifact cards to desktop/TUI presentation without sending base64 to
   the coding model. A post-run path check alone cannot undo an escaped write.
6. **Durable background work.** Persist interaction/environment IDs with the
   session/WorkOrder, poll with backoff, resume after restart, and provide
   remote cancellation. For video use `--async`/`--resume`; for research use
   `--background` and `agent status`. A local subprocess timeout does not
   necessarily cancel already submitted remote work. Avoid holding CodeGem's
   short-lived bash tool open for a long research/video job.
7. **Enterprise isolation.** Allowlist intended Google endpoints in the
   supervised service and prevent agent-controlled `--server-url` from
   redirecting credentials. Put remote sandbox administration, webhooks,
   triggers, and credential CRUD behind distinct capabilities. Self-hosted
   `environments connect/poll/serve` is a separate deployment project: the
   worker's `--root-dir` confines file tools, not arbitrary bash, and Google's
   own examples require container/VM isolation for shell execution.

Suggested implementation locations: a new `integrations/gemini_api_cli.py`
subprocess service, opt-in extension tools using `extensions.py`, and a small
MCP facade using existing MCP conventions. These are proposed additions;
this investigation does not implement or register them.

## CLI contracts that affect reliability

- `--agent-mode` alone defaults stdout to TOON, not JSON. Explicitly select
  JSON when parsing programmatically. `-o` means output format; `--out` means
  output file/directory.
- `generate` and `agent run` stream by default in ordinary foreground use.
  Request `--stream=false` for one complete JSON object. Background agent
  submission returns a single interaction unless streaming is explicitly set.
- Exit codes: 0 success; 1 runtime/API failure; 2 invalid usage; 3 authentication
  or authorization. Code 1 includes both transient errors and terminal failures;
  inspect structured errors rather than retrying all failures. Avoid duplicate
  submissions of billable work after an ambiguous timeout.
- Published v0.7.0 returned a single-image envelope with `kind`, `mime_type`,
  `path`, `response_id`, `size_bytes`, and `status` in the mock check. Inspected
  development source additionally has `paths`, `artifacts`, and `count` for
  image results. A consumer must tolerate extra fields and must not require
  development-only fields for the pinned release.
- `--usage` and `--schema` can be large. Inspect specific help or filter/save
  schemas rather than inserting the whole tree into the model context.
- Google's docs warn that unknown nested `--body` fields may be dropped.
  Preview custom payloads with `--dry-run` and compare the actual resolved body.
- Inline inputs have a cumulative size limit; larger inputs need Files API
  upload. Uploaded Files API resources are temporary (documented 48-hour
  retention); a durable job record must retain local references and lifecycle
  metadata rather than assuming uploaded URIs last indefinitely.
- `--dry-run` validates/prints a request offline; it does not verify the API
  key, billing, model entitlement, or the generated output quality.

## Prioritized use cases

**First:** generate/edit UI assets while any coding harness builds a site;
analyze a specification PDF or screenshot; transcribe a recording into issues
or captions. These return ordinary files/text and require little orchestration.

**Next:** background Deep Research linked to a WorkOrder; narrated release demos;
video generation with resume; visual review of before/after screenshots. Keep
semantic/visual review separate from deterministic browser tests.

**Later:** a CI asset pipeline with pinned versions and artifact manifests;
isolated self-hosted Google agent workers; trigger/webhook integrations; and
`decide`-based routing evaluated against labeled data. Probabilistic model
scores should not replace test results or release approval checks.

## Verification performed and remaining scope

- Fetched and fast-forwarded SuperQode to the remote main revision above;
  preserved the existing `work` branch name and did not push or commit.
- Read the linked AI Studio page and cloned/read the actual CLI implementation:
  command registration, embedded skill installer, config/auth, image artifact
  output, and self-hosted worker documentation.
- Downloaded published v0.7.0 and verified archive SHA256
  `fa328d2e0118f71cf0dbc03b049577a2d7d47ed498fac9d2f1460ebf31e0cabd`.
- Exercised offline image and background research request previews and checked
  the actual CLI version/help, including `decide` and image options.
- Installed Google's embedded skill into a temporary project and verified
  native skill loading plus explicitly configured PiPy skill loading.
- Invoked the actual CodeGem bash tool, which invoked the real CLI against a
  loopback mock Interactions endpoint using a dummy key. Verified request route,
  image response format, decoded PNG bytes, and returned artifact metadata.
  This is an integration contract check, not generated content from Google.

No live Gemini calls were made and no usable Gemini credential was configured
for this investigation. Live model access, paid media generation, Codex's
effective shell policy, macOS packaged-engine PATH/credential propagation,
Windows process behavior, and remote job cancellation remain to be tested.
No production runtime behavior was changed.

## Primary sources

- [AI Studio Gemini API CLI documentation](https://aistudio.google.com/docs/cli)
- [CLI source at the inspected revision](https://github.com/google-gemini/gemini-api-cli/tree/7e617922ddb7ffad82b7d272f94967b4dc08b437)
- [Published v0.7.0 release](https://github.com/google-gemini/gemini-api-cli/releases/tag/v0.7.0)
- [Embedded official skill](https://github.com/google-gemini/gemini-api-cli/blob/7e617922ddb7ffad82b7d272f94967b4dc08b437/internal/cli/custom/skill/SKILL.md)
- [Self-hosted environment implementation guide](https://github.com/google-gemini/gemini-api-cli/tree/7e617922ddb7ffad82b7d272f94967b4dc08b437/docs/self-hosted)
