# CodeGem: Gemini API CLI implementation plan

Implementation: the managed helper, lazy updater, settings, skills, artifact/job
store, TUI controls and desktop panel are now in the repository. See
[the user guide](../advanced/codegem-api.md). Live paid API entitlement, macOS
UI builds and Windows execution still require their respective environments.
The original design below is retained as the implementation rationale.

Status: consolidated proposed implementation, 2026-12-12. Includes the agreed
default-on setting, lazy installation, and automatic latest-release policy.
This narrows the earlier
[integration investigation](gemini-api-cli-research.md) to **CodeGem only**.
The helper, configuration fields, events, and UI below are proposed interfaces;
they are not implemented by the starter example or current SuperQode release.

## Product decision

Make CodeGem able to create images, speech, music, video, transcripts, structured
data, and research reports through `gemini-api`, while Gemini or local Gemma
continues to own CodeGem's coding decisions.

Keep CodeGem's six model tools: `read`, `write`, `edit`, `search`, `python`,
`bash`. Add a bundled skill and a CodeGem-specific helper executable,
**`superqode-codegem-api`**, invoked through the existing `bash` tool. The helper
drives the real Google binary and normalizes credentials, output, jobs, and
artifacts. This follows the external integration pattern without spending
small Gemma context windows on dozens of new tool schemas.

There is no new coding backend, ACP agent, MCP integration, or change to Core,
Codex, PiPy, or other harnesses' default capabilities in this plan. Existing
CodeGem use without API tools remains available. A local Gemma coding session
can use paid Gemini API media tools; local inference does not make those remote
operations local or free.

```text
CodeGem (Gemini or Gemma)
  -> reads small bundled skill; loads task recipe only when needed
  -> existing bash tool calls superqode-codegem-api
     -> config + credential resolution + version compatibility
     -> argv subprocess: latest verified release, fixed for this job
     -> Google API
     -> normalized JSON + files + durable job/artifact metadata
  -> CodeGem reads result, edits application, runs ordinary build/tests
```

## User experience and saved preferences

This capability is available only through CodeGem. Show **Enable Gemini API
tools** in CodeGem setup, enabled by default. Persist the user's explicit choice
in user-level CodeGem settings; permit a project override and session override,
with session > project > user > default precedence. A harness default-on field
honors a saved opt-out; an explicitly disabled session remains disabled. Show
the effective setting.
Existing users see the same default-on capability when selecting CodeGem after
upgrade; enabling it never starts a billable API operation by itself.

- SuperQode startup, installation, and selecting another harness do not download
  the binary, look for updates, or inject the CodeGem API skill.
- Selecting CodeGem shows the toggle and current state, but does not download
  the binary. The first enabled API operation installs it automatically.
- With the setting off, skip installation, release checks, automatic API-skill
  loading, and new managed submissions. Normal CodeGem coding continues.
- Re-enabling restores access; a previously installed binary is reused if still
  current. Disabling does not delete generated assets or uninstall the binary.
- If disabled while a submission is running, block subsequent submissions and
  offer explicit status/collect/cancel for existing jobs. Do not silently cancel
  paid remote work or keep background polling after disablement. An already
  executing foreground process may finish and record its result.
- Preserve job records and artifact links so users can still inspect prior work.
  The toggle controls the integrated feature, not the user's unrestricted host
  shell or manually installed commands.
- Display **Disabled**, **Not installed**, **Installing**, **Updating**, **Ready**,
  and actionable **Needs API key**, **Offline**, or **Compatibility error** states.
  Show the actual selected CLI version and credential-source label without secrets.

The default-on setting makes capabilities discoverable. The agent calls them
when needed for the user's task; setup/download/checks do not request generation.

## Automatic latest-release lifecycle

Use the latest official published stable CLI release. Do not permanently pin
users to a release bundled with SuperQode. The v0.7.0 references in research
and starter examples are historical test evidence, not the product update policy.

1. Immediately before each new managed API job, resolve the latest release with
   conditional HTTP requests and a shared in-flight check. Local metadata is a
   cache, not permission to skip freshness checks indefinitely. Respect release
   service rate limits and report an inability to verify freshness.
2. Download a missing/new version into a versioned managed directory for the
   current operating system/architecture. Verify the archive against the release
   checksums, validate extraction, and atomically promote only a complete install.
   Coordinate concurrent callers with an install lock.
3. Run offline version, help/schema, structured-output, and representative dry-run
   checks. Inspect only the relevant help/schema sections, keeping context small.
   Obtain the release's embedded skill in a temporary managed destination and
   combine it with a small CodeGem-owned helper recipe; never overwrite user files.
4. Select that verified version for the new job and record it in job metadata.
   Keep that version and recipe available through continuation, status/collection,
   and completion. Updates never replace a running job's executable in place.
5. If latest-release discovery or compatibility checks fail, explain the reason
   and pause new managed API jobs. Continue ordinary coding. Do not silently use
   an older binary or claim freshness from cached metadata. Offline diagnostics,
   local artifact viewing, and existing-job recovery remain available; remote
   recovery still requires working API connectivity.
6. Retain versions referenced by active jobs and clean up unused versions later.
   Existing-job operations use their recorded version; read-only diagnostics do
   not trigger an installation. Future CLI features are discovered from help and
   schemas, then exposed when they fit the managed contract.

No separate user-managed CLI update step or SuperQode release is required for
compatible CLI releases. Some breaking upstream changes can still require a
helper update. A thin, capability-driven adapter reduces maintenance; it cannot
honestly guarantee zero future maintenance or compatibility with every release.
Checksums provide release-artifact integrity checking, not independent publisher
identity verification beyond the trusted release distribution path.

## What external harness integrations actually do

The inspected Google skills repository is
[`a57b3f3be71379f7f64743a8b3a8a2ff69dfa204`](https://github.com/google-gemini/gemini-skills/tree/a57b3f3be71379f7f64743a8b3a8a2ff69dfa204).
Its plugin manifests and documentation establish the following distribution
mechanisms. They are evidence of supported installation/instruction paths, not
proof of measured user adoption or successful end-to-end media generation.

| External harness | Verified mechanism | Lesson for CodeGem |
| --- | --- | --- |
| OpenAI Codex | `.codex-plugin/plugin.json` points to `./skills`; README documents plugin marketplace installation. CLI installer also targets project `.agents/skills`. | Discover a skill, then run the same stateless CLI through the existing shell. No new Gemini coding runtime is required. |
| Claude Code | `.claude-plugin/plugin.json` plus marketplace manifest; CLI installer targets `.claude/skills`. | A plugin can distribute instructions; the separate binary and API credentials still need provisioning. |
| Cursor | `.cursor-plugin/plugin.json` points to skills; README describes `/add-plugin`. CLI installer uses project `.agents/skills`. | Keep task instructions portable and load detailed recipes on demand. |
| Antigravity | README documents bundled/customization and `agy plugin install` paths. Google's CLI repository has an actual Antigravity SDK evaluation driver using `RUN_COMMAND` and `FINISH`. | Use a small shell interface and evaluate whether the agent discovers/calls it correctly, rather than only unit-testing wrappers. |
| OpenCode, Copilot, Amp, Windsurf, Kiro | Explicit destinations exist in the CLI's `install_skill.go`. | These are skill-install targets; that file alone does not establish a native tool integration. |

The Antigravity evaluation starts a mock API, gives the coding agent a task,
and measures expected request completion, shell calls, turns, elapsed time,
and model usage. It separates the driver's real model credential from the
CLI's dummy credential. We should adopt that evaluation design for CodeGem.
We did not run its paid model evaluation or find evidence here that Codex or
OpenCode has a native built-in adapter specifically for this CLI.

Sources:

- [Plugin installation documentation](https://github.com/google-gemini/gemini-skills/blob/a57b3f3be71379f7f64743a8b3a8a2ff69dfa204/README.md)
- [Codex plugin manifest](https://github.com/google-gemini/gemini-skills/blob/a57b3f3be71379f7f64743a8b3a8a2ff69dfa204/.codex-plugin/plugin.json)
- [Claude plugin manifest](https://github.com/google-gemini/gemini-skills/blob/a57b3f3be71379f7f64743a8b3a8a2ff69dfa204/.claude-plugin/plugin.json)
- [Cursor plugin manifest](https://github.com/google-gemini/gemini-skills/blob/a57b3f3be71379f7f64743a8b3a8a2ff69dfa204/.cursor-plugin/plugin.json)
- [CLI skill destinations](https://github.com/google-gemini/gemini-api-cli/blob/7e617922ddb7ffad82b7d272f94967b4dc08b437/internal/cli/custom/install_skill.go)
- [Antigravity CLI-use evaluation](https://github.com/google-gemini/gemini-api-cli/tree/7e617922ddb7ffad82b7d272f94967b4dc08b437/evals/harness-comparison)

## Capability coverage

Support the full useful creation/understanding surface before expanding into
remote infrastructure administration. Keep CLI passthrough available through
CodeGem's existing shell for advanced users; it remains ordinary host shell
execution, outside the managed helper's guarantees.

| Capability | Concrete CodeGem workflow | Delivery |
| --- | --- | --- |
| `generate` | Extract schema-constrained JSON, draft copy, request a second opinion; preserve explicit interaction IDs for follow-up. | Release 1 |
| `image` | Generate/edit assets with multiple references; transparency, masks, aspect ratio, exact dimensions, upscaling, grounded images, SVG layers where supported. | Release 1; normalize both single and multiple artifacts |
| `tts` | Narration, accessibility/audio previews, two-speaker dialogue, reusable voice selection. | Release 1 |
| `music` | Background tracks/loops used by the application. | Release 1 |
| `analyze` | Read PDFs/documents, compare screenshots, understand audio/video and supported YouTube inputs. | Release 1 |
| `transcribe` | Captions and timestamped transcripts in SRT/JSON/text/Markdown. | Release 1 |
| `video` | Generate/animate/edit clips, resume downloads, continue from earlier interactions. | Release 2; asynchronous from submission onward |
| `agent run/status/cancel` | Research in parallel with coding; retrieve citations/report; delegate explicitly requested managed tasks. | Release 2 |
| `files` | Upload once, reuse remote URI, wait for readiness, inspect/delete resources owned by the task. | Release 1 for upload/read; Release 2 for lifecycle cleanup |
| `models` | Discover offline capabilities and check live model access. | Release 1; no model list frozen permanently in prompts |
| `voices` | Find prebuilt voices; explicitly create/reuse/delete task-owned custom voices. | Release 2; voice creation is a separate resource action |
| `decide` | Evaluate labeled visual/text criteria or route optional review tasks. | Release 2 experimental; separate from deterministic tests |
| Agent definitions/templates | Save and reuse specialized managed agents for a project. | Release 3 advanced |
| Environment files/hosted environments | Send selected task files to a remote agent and import reviewed outputs. | Release 3 advanced |
| Self-hosted `connect/poll/serve` | Isolated remote worker deployment. | Separate deployment milestone after Release 3 |
| `webhooks`, `triggers`, `credentials` | Project-authorized automation and managed-agent administration. | Release 3 advanced; no implicit account mutations |

Capability checks use the selected release's help/schema and actual project
entitlements. A CLI command existing does not prove the account can use it.
For example, the inspected CLI supports listing/updating/running existing
triggers but does not expose a trigger-creation command. Do not promise missing
API operations. Bidirectional live voice/video/world interactions still require
an SDK and are outside this CLI integration.

## Proposed configuration and command contract

Add a default-on `runtime.config.gemini_api` section to CodeGem, with a saved
opt-out exposed in setup and settings. Configuration is validated when CodeGem
opens the session; installation and freshness checking wait until an API task.
Example fields (proposed; the current starter config does not implement them):

```yaml
runtime:
  backend: codegem
  config:
    gemini_api:
      enabled: true
      binary: managed             # platform-specific automatic installation
      channel: latest
      update_check: before_job
      install: on_first_use
      credential: google-provider # resolve at runtime; never a literal key
      capabilities: [create, understand, files, research]
      output_dir: .superqode/codegem/assets
      max_concurrent_jobs: 2
      max_submissions_per_run: 10
      foreground_timeout_seconds: 45
```

Default limits above are proposed product defaults, not provider limits.
Resource administration remains an explicit additional capability. Separate
media-model defaults from the primary coding model. Users may choose different
models for image, text, TTS, music, video, decisions, and transcription. Avoid
automatic expensive-model fallback after an entitlement or billing error.

The helper's task commands should mirror familiar Google task names:

```bash
superqode-codegem-api doctor
superqode-codegem-api help image
superqode-codegem-api image "Robot mascot" --background transparent --out public/mascot.png
superqode-codegem-api tts "Welcome" --voice Kore --out public/welcome.wav
superqode-codegem-api analyze -i docs/brief.pdf "List the UI requirements"
superqode-codegem-api transcribe -i recording.mp4 --format srt --out captions.srt
superqode-codegem-api video "Mountain sunrise" --out public/intro.mp4
superqode-codegem-api research "Compare onboarding flows with sources"
superqode-codegem-api jobs list
superqode-codegem-api jobs status JOB_ID
superqode-codegem-api jobs collect JOB_ID
superqode-codegem-api jobs cancel JOB_ID
```

All managed task output uses a versioned JSON envelope. For example:

```json
{
  "schema_version": 1,
  "status": "completed",
  "operation": "image",
  "job_id": "sqga_...",
  "interaction_id": "provider-id-if-returned",
  "artifacts": [{"path": "public/mascot.png", "mime_type": "image/png", "size_bytes": 12345}],
  "text": "",
  "usage": null,
  "error": null
}
```

`queued`, `running`, `requires_action`, `completed`, `failed`, `cancel_requested`,
`cancelled`, and `unknown` are distinct states. A successful subprocess exit
does not establish that an interaction completed; inspect the provider status.
Report absent media usage/pricing as unknown, never zero.

## Implementation packages, in merge order

### 1. CodeGem capability setup and runner

Create `src/superqode/codegem/api/{config,install,runner,cli}.py` and add
`superqode-codegem-api` under `[project.scripts]` in `pyproject.toml`, following
the existing CodeGem index/download entry-point pattern.

- Implement the default-on toggle, saved precedence, and CodeGem-only discovery.
  Resolve/download the latest release lazily at the first enabled API task and
  verify freshness before each new job, following the lifecycle above. Show
  download/update progress; do not add a repeated confirmation dialog.
- Prefer the selected SuperQode Google provider credential; support the CLI's
  environment/keychain route as an explicit fallback. Convert a selected
  `GOOGLE_API_KEY` into the child's `GEMINI_API_KEY`; do not alter parent env.
- Pass credentials through child env only, never argv or durable records.
  Pin intended API hosts; agent input cannot set credential/endpoint/debug flags.
- Build argv arrays; force noninteractive, explicit JSON output and bounded
  transport retries. Capture stderr independently from stdout. Bound retained
  output; write larger text results to disk. Treat ambiguous submission failures
  as `unknown`, retaining any returned provider ID rather than resubmitting.
- Record a minimal operation/submission ledger from the first release so a
  timed-out media submission is not automatically repeated. The durable-job
  package below expands this into restartable collection and polling.
- `doctor` reports binary/version/config/credential-source presence offline.
  A separate explicit live check tests one model's access, without claiming to
  verify every modality entitlement.

Exit criterion: installed/missing/incompatible binaries, credential precedence,
dry-run previews, cancellation, structured failures, argv quoting, default-on
opt-out, lazy installation, and latest-release selection tested;
no change to the six model tool schemas or other harness defaults.

### 2. Full task surface, files, and CodeGem skill

Create `api/{operations,artifacts}.py` and package a small CodeGem API skill plus
per-task recipes. Start with image, text, TTS, music, analysis, transcription,
model discovery, and reusable file upload.

- Reuse native CLI task behavior rather than reimplementing Gemini requests.
  Permit validated `--body` JSON for supported task commands so new model
  controls remain accessible. For the managed contract, validate/preview
  nested fields and reject unsupported resource/endpoint/credential overrides.
- Normalize `path`, `paths`, `artifacts`, and transcription `results[]` into a
  single artifact list. Validate files/MIME/size and preserve multi-output SVG
  plus preview images and multi-image results. Keep citations and returned text.
- Retain input/output lineage and `previous_interaction_id` for editing.
- Upload reused/large files once per task, track readiness and expiration, and
  avoid assuming remote Files URIs persist indefinitely.
- Update `harness/codegem_adapter.py` to add the bundled skill only when enabled
  and resolve project skill paths relative to the session working directory.
  Preserve user skills. Do not silently overwrite project instructions.
- Add a small hint in `codegem/prompt.py`; detailed recipes load via `read`.
  Keep the CodeGem helper recipe small and load the selected CLI release's
  embedded skill/help from a managed directory. Record provenance and bound
  instruction size; release instructions do not override user settings. Test
  recipe compatibility rather than relying only on release text:
  current website, standalone skills repo, embedded skill, and release behavior
  contain differences in models, flags, and response envelopes.

Exit criterion: six task workflows pass mock contracts; enabled skill is
discoverable in a session launched from a different directory; disabled mode
has no new prompt block. A generated asset can be used by an ordinary app build.

### 3. Durable media and research jobs

Create `api/jobs.py`, backed by a transactional SQLite job store under
`.superqode/codegem/api/jobs.sqlite3`. Include `project`, session/run ID,
operation, selected model/agent, sanitized request fingerprint, provider IDs,
state, timestamps, intended outputs, artifacts, and error classification.

- Write a local submission record before contacting Google. Record provider ID
  immediately when received. Persist `submitting/unknown` cases across crashes;
  do not invent exactly-once guarantees without a documented idempotency API.
- Submit video with `--async`, research with `--background`; return the job ID
  within the shell timeout. No untracked `nohup` or shell background processes.
- Resume status/collection after SuperQode restarts. Status checks use bounded
  backoff; collect downloads completed output idempotently. A local timeout is
  not remote cancellation; distinguish cancel request from acknowledged cancel.
- Serialize store mutations and enforce managed submission/concurrency limits.
  Polling runs while a session is active or on explicit `jobs` commands; work
  continues at Google while the local app is closed, but UI updates wait for
  reconnect. Do not imply a permanent local worker is running.
- Add custom voices, resource cleanup, decisions, and managed-agent selection.
  Keep local asset files separate from expiring provider file references.

Exit criterion: close/reopen/collect and cancel-after-restart work; unknown
submission is not duplicated; two concurrent callers cannot oversubscribe the
managed limit; the job survives session compaction without relying on chat text.

### 4. CodeGem presentation and workflow evaluations

Update `codegem/tools.py` and `harness/codegem_adapter.py` for CodeGem-specific
job/artifact evidence. The helper commits records to the store; bash execution
compares a durable event cursor before/after the call and attaches new IDs to
`AgentToolResult.details`. The CodeGem adapter converts those details into
artifact/job events. Do not rely on model-produced JSON in stdout as trusted
artifact metadata or on generic shell-output string matching.

Add CodeGem-scoped rendering in the current macOS response views and TUI result
widgets: image preview; audio/video open/play where supported; transcript/report
links; and a job status/cancel/collect action. Use file opening as the fallback
when inline playback is unavailable. Confirm packaged-engine binary PATH and
credential access alongside source-checkout behavior. Include install assets
and skills in Python package data and the macOS engine packaging.

Borrow Google's evaluation structure, but evaluate CodeGem with both a selected
Gemini model and local Gemma. Track task success, wrong flags, shell calls,
turns, context use, time, and actual asset incorporation/build result. Start
with shell + skill; add a dedicated model tool only if these results show a
material reliability gain worth changing CodeGem's six-tool contract.

Exit criterion: demo completes end to end with artifacts visible and jobs
resumable; ordinary CodeGem coding evaluations retain their baseline behavior.

### 5. Advanced project resources and isolated environments

Extend the operation catalog to agent definitions/templates, hosted environment
file transfer, and the CLI's available webhook/trigger/credential commands.
Limit managed cleanup to explicitly tracked resources. Configuration and UI
must distinguish artifact creation from account/resource administration.

Self-hosted execution is separate: container/microVM worker, environment-scoped
credentials, selected workspace export, explicit input/output transfer, and
review before applying returned patches. `--root-dir` does not confine arbitrary
worker bash. Avoid running `environments serve` on a user's normal workstation.

Exit criterion: commands exposed match the installed version, ownership is
tracked, remote files are imported explicitly, and selected features can be
disabled without affecting ordinary creation tools.

## Execution and cost boundaries

CodeGem currently uses host process permissions and `approval_profile: none`.
The managed helper provides validation, accounting, and predictable behavior;
it does not turn existing `bash`/`python` into an OS sandbox. Its limits apply
to helper-issued work, not arbitrary direct API calls from the host shell.
Do not claim this plan adds enforceable enterprise isolation or universal
per-call approvals without changing that execution contract.

Likewise, `codegem/request_budget.py` explicitly covers a narrow non-streaming
text API case. It cannot be reused as a proven spending cap for media or
managed agents. Show separate coding/tool usage and provider pricing where
available, enforce submission/concurrency admission, and use provider project
quotas for stronger bounds. Never label a configured USD estimate a guaranteed
provider billing limit.

## Validation and release evidence

Required before shipping:

1. Offline runner contracts: latest-release selection and per-job version; missing key; structured
   auth/validation/quota errors; malformed/oversized JSON; timeout/cancel; path
   and symlink handling; no credential leakage; nested body preservation.
2. Local mock artifact contracts: image edit and multiple outputs, TTS, music,
   transcript formats, text/schema results, file readiness/expiration, decisions.
3. Job contracts: pending/completed/failed/requires-action, restart, duplicate
   collection, ambiguous submissions, cancel acknowledgments, concurrent writes.
4. CodeGem integration: six tools unchanged; enabled/disabled skill and helper;
   session cwd correctness; no-tool/allow-shell-false behavior; no prompt or
   runtime changes to other harnesses; source and packaged-app runs.
5. Updater/settings contracts: default-on and saved-off state; no downloads or
   checks for another harness; first-use install; settings precedence; disable
   during a job; concurrent installs; corrupt/partial archives; incompatible
   release; unavailable freshness check; no silent old-version fallback; running
   job version retention; changing embedded skill; package/app parity.
6. Small live tests with an explicitly configured test project: Gemini and local
   Gemma discover the skill, create/edit an image, create voiceover/captions,
   attach files, submit/collect video and research, and use artifacts in an app.
   Record observed cost/usage, entitlement failures, and every resulting file.

Suggested first demo: **“Build a landing page with a generated hero image, a
voiceover and captions; research competing products in the background; then
integrate the files and run the app build.”** A second demo edits an image with
references and a mask; a third composes music/video and resumes after restart.

## Additional checks completed for this plan

On the checksum-verified v0.7.0 binary, nine independent offline request
previews succeeded: `generate`, transparent `image`, `tts`, `music`, async
`video`, document `analyze`, SRT `transcribe`, image `decide`, and background
research. All resolved to Interactions except `decide`, which resolved to
`/v1beta/decisions`. Inputs were temporary text/PNG/WAV fixtures.

The previous CodeGem bash → real CLI → mock Interactions API → PNG/metadata
check remains the end-to-end execution evidence. No paid model evaluation,
live Google media/research generation, plugin installation into another coding
harness, or production feature implementation was performed for this plan.
