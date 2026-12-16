# Gemini API tools in CodeGem

CodeGem can create and edit images, synthesize speech/music, generate video,
understand documents and recordings, transcribe captions, and run background
research using Google's **Gemini API CLI (`gemini-api`)**. Its coding model can
be Gemini or local Gemma. The integration uses the existing six CodeGem tools;
media and research are invoked through `bash`.

## Setup and preferences

Select CodeGem. **Enable Gemini API tools** starts on by default. In the TUI,
CodeGem's first connection shows the setting; reopen it with `:codegem`. In the
macOS app, the CodeGem panel is available in Connections and Harness Studio.

No binary is downloaded when installing/starting SuperQode, selecting another
harness, or opening CodeGem settings. The first enabled API task fetches the
latest official stable CLI release, checks its archive checksum and offline
compatibility, and installs it in managed user storage. Each new API job checks
for updates. Existing jobs retain their version for recovery and collection.

Provide an AI Studio API key through SuperQode's Google provider settings or
`GEMINI_API_KEY`. A `GOOGLE_API_KEY` value is copied into `GEMINI_API_KEY` for
the child process, because `gemini-api` does not read `GOOGLE_API_KEY`.
Antigravity sign-in, Google One, OAuth access tokens, and the CLI keychain are
not used. The child process sets `GEMINI_NO_KEYRING=true`. Do not put keys in
harness YAML, prompts, or command arguments. Gemini media and research usage
is separate from coding-model billing and local Gemma inference.

`superqode-codegem-api doctor` is offline. `doctor --online` calls
`models get gemini-4-hydrogen`, the official low-cost text check. It does not
generate an image, a song, or a video. Free-tier text needs
`--model gemini-4-hydrogen`. Gemini 4 Neon, images, video, and music need a
paid API key. A billing failure includes that hint and is not retried.

`decide` needs `-i` or `--stdin` plus the question. It selects
`gemini-decision-2`, and `music` selects `lyria-4`, unless `--model` is passed. `research` always starts
`deep-research-preview-04-2026` in the background. `files register` is
disabled. `help schema COMMAND` and `help usage` write the CLI discovery
files under `.superqode/codegem/api/` and return a path, so the schema stays
out of the coding context. This CLI is not the way to embed Gemini in
application code, the Live API, or WebRTC. Those use the Google GenAI SDK.

Turn the feature off to stop new managed submissions, release checks and
installation. Existing files/jobs are retained. Explicit status/collect/cancel
commands remain available. A remote job is not cancelled merely because a
local setting changes or a shell process times out.

Preferences can also be saved from a terminal:

```bash
superqode-codegem-api doctor
superqode-codegem-api settings off
superqode-codegem-api settings on --project
```

Session HarnessSpec settings override project preferences, which override user
preferences. Defaults apply last. For enablement, a harness default-on setting
honors the saved opt-out; an explicit disabled session remains disabled. A
project choice can override a user default. Disabling the integration is not a restriction on arbitrary host
shell commands or a separately installed CLI.

## Use it while coding

Ask CodeGem normally:

> Build a landing page. Generate a hero illustration and a welcome voiceover,
> research competitor onboarding in the background, incorporate the assets,
> and run the project's build.

The bundled `codegem-gemini-api` skill teaches it to use the managed helper.
Its operation names/flags follow Google's CLI, while credentials, endpoints,
JSON output and foreground/background behavior are controlled by SuperQode.
The helper can also be invoked as `python -m superqode.codegem.api.cli`.

```bash
superqode-codegem-api image "A robot mascot" --background transparent --out public/mascot.png
superqode-codegem-api image "Add a scarf" -i public/mascot.png --out public/winter.png
superqode-codegem-api tts "Welcome to our app." --voice Kore --out public/welcome.wav
superqode-codegem-api music "A calm ambient loop" --out public/background.mp3
superqode-codegem-api analyze -i docs/brief.pdf "List UI requirements"
superqode-codegem-api transcribe -i demo.mp4 --format srt --out public/captions.srt
superqode-codegem-api video "Mountain sunrise" --out public/intro.mp4
superqode-codegem-api research "Compare onboarding flows and cite sources"
```

API tasks are billable according to your Google project. For an offline
request preview add `--dry-run`; this can install/update the CLI but does not
submit generation. An initial download may take longer than an ordinary shell
call: CodeGem's skill requests a 300-second bash timeout for first use.

Use `help image` (or another command) for installed-version help, and `help skill`
for the cached upstream skill. Before installation the helper returns its own
command overview without downloading anything. Do not copy the underlying CLI's
auth, debug, output-format, interactive, raw-response, or streaming flags into
managed commands. `--out` is a file destination; the helper always returns JSON.

Image editing supports reference images, masks, dimensions, aspect ratios,
transparency, upscaling and multiple outputs where the selected model/CLI
supports them. Files are staged, checked and promoted to project output paths.
Large/reused inputs can be uploaded with `files upload PATH --wait`; retain the
returned URI and local original, since Files API resources expire.

## Jobs and generated files

Video and research return a local `job_id` promptly. Results and provider IDs
are recorded transactionally in `.superqode/codegem/api/jobs.sqlite3`.

```bash
superqode-codegem-api jobs list
superqode-codegem-api jobs status sqga_ID
superqode-codegem-api jobs collect sqga_ID
superqode-codegem-api jobs cancel sqga_ID
```

The same commands work after restart, using the job's original CLI version.
Collection is serialized and repeat collection returns recorded artifacts.
Research reports and larger structured responses are saved as JSON files.
CodeGem receives file references rather than raw media data. The macOS panel
provides image previews and opens media/reports in their associated applications;
the TUI settings screen provides job controls and file references.

`unknown` means a request may have been submitted without a definitive reply.
Do not submit it again automatically. Jobs without a returned provider ID cannot
be remotely reconciled by the helper. Cancellation is reported as acknowledged
only when the provider returns that state. The local application need not remain
open for remote work to continue; status updates require an explicit refresh or
job command, not a permanent background daemon.

## Configuration and advanced resources

```yaml
version: 1
name: codegem-api
inherits: codegem
runtime:
  config:
    gemini_api:
      enabled: true
      binary: managed
      credential: google-provider
      channel: latest
      update_check: before_job
      install: on_first_use
      capabilities: [create, understand, files, research]
      output_dir: .superqode/codegem/assets
      max_concurrent_jobs: 2
      max_submissions_per_run: 10
      foreground_timeout_seconds: 45
```

Add `admin` explicitly to use agent definitions/templates, custom voice creation,
hosted environment resources, webhooks, triggers, and stored server-side
credentials. The current CLI decides which resource actions exist; the helper
does not invent missing operations. Prebuilt voice discovery is available with
ordinary creation capabilities. `decide` is experimental probabilistic analysis,
not a substitute for tests.

```bash
superqode-codegem-api settings capabilities create,understand,files,research,admin --project
superqode-codegem-api help agent templates
superqode-codegem-api models list
superqode-codegem-api voices list
```

Use `--body @request.json` for advanced JSON controls; the helper verifies an
offline preview preserves supplied fields before a paid submission. Body data
is passed to the CLI through a private temporary file. Sensitive credential
fields are redacted from stored resource responses. Do not include secrets in
shell-visible arguments; credentials administration needs particular care.
Managed file deletion is restricted to uploads recorded by this project unless
administration is explicitly enabled.

Self-hosted `environments connect/poll/serve` runs model-generated commands and
must be launched in an isolated container/VM deployment, not through a local
CodeGem media task. The helper rejects these worker commands on the host. Follow
[Google's deployment examples](https://github.com/google-gemini/gemini-api-cli/tree/main/docs/self-hosted)
for the chosen provider, environment-scoped credentials, and workspace transfer.
Hosted environment resource commands remain available with `admin` enabled.

## Update failures and execution limits

If latest-release discovery or compatibility validation fails, new API jobs
pause. The helper does not silently fall back to an old release. Normal CodeGem
coding and local artifact viewing continue. Existing-job recovery retains its
recorded binary and does not require a latest-release check.

The helper bounds managed submissions/concurrency and records returned usage.
It does not provide an OS sandbox or a guaranteed media spending cap. Unknown
usage/pricing stays unknown. CLI/API breaking changes may still require a
SuperQode update even though ordinary compatible releases update automatically.

Linux source execution, the real updater/offline preview, local mock workflows,
settings and recovery are tested. Live Google model/media entitlement and actual
paid output quality depend on your account. macOS UI execution requires a macOS
build environment; Windows-specific runtime behavior requires Windows testing.
