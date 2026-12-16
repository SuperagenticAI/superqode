# Gemini API tools in CodeGem

Select CodeGem and leave **Enable Gemini API tools** on. Set an AI Studio API
key (`GEMINI_API_KEY` or the Google provider API key). Antigravity sign-in and
Google One are not used. The managed CLI is downloaded on the first API task and
updated automatically before new jobs. Other harnesses do not trigger setup.
Open `:codegem` in the TUI or the CodeGem panel in Connections/Harness Studio to
disable it, inspect jobs, or collect results.

Copy `codegem.yaml` into your project and run:

```bash
superqode harness run ./codegem.yaml \
  "Read the codegem-gemini-api skill and preview a cloud icon request with --dry-run. Do not generate it yet." \
  --provider google --model YOUR_AVAILABLE_CODING_MODEL --working-dir .
```

Local Gemma can be the coding model while the separate API tools use Google's
credential. For example, use `--provider ollama --model YOUR_LOCAL_GEMMA_MODEL`.

Example real task:

> Build a landing page with a generated hero image and voiceover. Research
> competitor onboarding in the background, integrate the files and run the build.

See [setup, commands, jobs and configuration](../../docs/advanced/codegem-api.md)
and the [design investigation](../../docs/integrations/gemini-api-cli-research.md).
The investigation's v0.7.0 references document the original tests, not a permanent
version pin. Live generation uses your Google API project's access and billing.
