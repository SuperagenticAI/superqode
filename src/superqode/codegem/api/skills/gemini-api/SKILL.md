---
name: codegem-gemini-api
description: Create/edit images, speech, music and video, understand PDFs and recordings, transcribe captions, and run background research from CodeGem through Gemini API CLI.
disable-model-invocation: true
---

Use `superqode-codegem-api` through the existing bash tool. If the executable is
not available use `python -m superqode.codegem.api.cli`. The helper installs and
verifies the latest official `gemini-api` only when needed. Set bash timeout to
300 for the first request, which may download the binary. Downloads are not
billable generation. The coding model can be Gemini or local Gemma.

CRITICAL:
- NEVER run the unrelated `gemini` CLI (`gemini` is Gemini CLI, NOT Gemini API CLI). Always invoke `superqode-codegem-api` (which wraps Google's `gemini-api` binary).
- NEVER use Antigravity (`agy`), a Google One or Antigravity subscription, an OAuth access token, or the `gemini-api` keychain. This integration sends only an AI Studio API key.
- NEVER silently fall back to another CLI, hand-written SVG, or local image rendering (`sips`, Pillow, etc.) when the user asked for Gemini API CLI. If `superqode-codegem-api` fails, is disabled, or reports a missing API key, STOP and tell the user to set `GEMINI_API_KEY` or the Google provider API key in SuperQode.
- NEVER paste an API key into the conversation or into command arguments.

Official use, matching Google's CLI contract:
- The helper owns `--agent-mode`, JSON output, and the API host. Preview an unfamiliar call with `--dry-run` before a paid submission.
- Media and transcripts are files. Read the returned path. Do not ask for raw or base64 responses.
- `decide` requires `-i` or `--stdin` plus the question. It uses `gemini-decision-2` unless `--model` is passed. `music` uses `lyria-4` unless `--model` is passed. `research` always runs `deep-research-preview-04-2026` in the background.
- Free-tier text must pass `--model gemini-4-hydrogen`. Gemini 4 Neon, images, video, and music need a paid AI Studio key. If the JSON error includes `hint`, say that and stop. Do not retry a billed call.
- `doctor` is offline. `doctor --online` checks `gemini-4-hydrogen` and does not generate media.
- `help schema COMMAND` and `help usage` write discovery files. Read the path. Do not paste the schema into context.
- Large inputs use `files upload PATH --wait`, then the returned `files/` URI. `files register` is disabled.
- Do not use this CLI to write Gemini into the user's application. Application code, the Live API, and WebRTC use the Google GenAI SDK.

Start with `superqode-codegem-api doctor` (offline). `settings off` or
`settings on` saves the user preference; add `--project` for a project override.
Do not override a disabled setting to complete a task. Remote Gemini usage is
separate from local inference and coding-model billing.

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
