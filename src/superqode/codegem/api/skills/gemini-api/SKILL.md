---
name: codegem-gemini-api
description: Create/edit images, speech, music and video, understand PDFs and recordings, transcribe captions, and run background research from CodeGem through Gemini API CLI.
---

Use `superqode-codegem-api` through the existing bash tool. If the executable is
not available use `python -m superqode.codegem.api.cli`. The helper installs and
verifies the latest official `gemini-api` only when needed. Set bash timeout to
300 for the first request, which may download the binary. Downloads are not
billable generation. The coding model can be Gemini or local Gemma.

CRITICAL:
- NEVER run the unrelated `gemini` CLI (`gemini` is Gemini CLI, NOT Gemini API CLI). Always invoke `superqode-codegem-api` (which wraps Google's `gemini-api` binary).
- NEVER silently fall back to another CLI (such as `agy`), hand-written SVG, or local image rendering (`sips`, Pillow, etc.) when the user asked for Gemini API CLI. If `superqode-codegem-api` fails, is disabled, or reports a missing Google API key, STOP and inform the user clearly how to enable it or configure their Google API key in SuperQode.

Start with `superqode-codegem-api doctor` (offline). `settings off` or
`settings on` saves the user preference; add `--project` for a project override.
Do not override a disabled setting to complete a task. Missing credentials must
be configured through SuperQode's Google provider or GEMINI_API_KEY, never pasted
into conversation or command arguments. Remote Gemini usage is separate from
local inference and coding-model billing.

Read [recipes.md](recipes.md) for task examples. `help image` or another command
returns installed CLI help. Use `--dry-run` to inspect an unfamiliar request
before submitting. Help is for the underlying Google CLI; omit its global auth,
endpoint, debug, output-format, streaming and background flags: the helper manages
those. Output is JSON. Never use interactive login or raw base64 responses.

Capture `job_id`, returned artifact paths and `interaction_id`. A CLI request
accepted by Google is not necessarily completed. Use `jobs status ID`,
`jobs collect ID`, or `jobs cancel ID` and retain IDs for restart/recovery.
Never repeat an uncertain submission automatically. Incorporate completed files
into the application and run normal builds/tests before claiming success.
