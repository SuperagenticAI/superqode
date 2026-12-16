# Task recipes

All examples use the managed helper; `--out` paths stay inside the project.

```sh
superqode-codegem-api image "Robot mascot, transparent background" --background transparent --out public/mascot.png
superqode-codegem-api image "Add a scarf" -i public/mascot.png --out public/mascot-winter.png
superqode-codegem-api tts "Welcome to the application." --voice Kore --out public/welcome.wav
superqode-codegem-api music "Warm ambient acoustic loop" --out public/background.mp3
superqode-codegem-api generate "Reply with one sentence" --model gemini-4-hydrogen
superqode-codegem-api analyze -i docs/brief.pdf "List UI requirements and open questions"
superqode-codegem-api transcribe -i recordings/demo.mp4 --format srt --out captions.srt
superqode-codegem-api generate "Return a title and summary" --body '{"response_format":{"type":"text","mime_type":"application/json"}}'
superqode-codegem-api video "Gentle mountain sunrise" --out public/intro.mp4
superqode-codegem-api research "Compare developer onboarding flows and cite sources"
superqode-codegem-api jobs list
superqode-codegem-api jobs status sqga_ID
superqode-codegem-api jobs collect sqga_ID
superqode-codegem-api jobs cancel sqga_ID
superqode-codegem-api files upload recordings/demo.mp4 --wait
superqode-codegem-api models list
superqode-codegem-api voices list
superqode-codegem-api decide "Does the screenshot show an error?" -i screenshot.png
superqode-codegem-api doctor --online
superqode-codegem-api help schema image
```

Image masks, repeated `-i` reference images, dimensions, aspect ratios, SVG
layering, upscaling, and previous-interaction IDs use flags supported by the
selected release; inspect specific command help first. Multiple returned files
are all registered. Pass explicit output MIME when required for a file format.

TTS text is a transcript; put delivery direction in `--style` and voice identity
in `--voice`. For two speakers use `--multi-speaker "Alice=Kore,Bob=Puck"` and
speaker-labeled turns. `music` selects `lyria-4` and `decide` selects
`gemini-decision-2` when `--model` is omitted. Pass `--model` to keep an older
id such as `lyria-3.5`. Music, video, images, and the CLI's default Neon text
model need a paid API key. Free-tier text uses `--model gemini-4-hydrogen`.

For large/reused inputs upload once, retain the returned Files URI, and wait for
readiness. Uploaded resources expire; retain local originals. Analysis accepts
supported YouTube inputs; transcription has different input restrictions.

Video and research return managed jobs instead of waiting for long completion.
Use status and collect after other coding work or restart. Reports and larger
JSON results are saved to disk: read the result_path instead of dumping them
into model context. Decisions are probabilistic and do not replace tests.

Advanced resource groups (custom agent definitions/templates, voices create,
environment files, webhooks, triggers and server credentials) require the
explicit `admin` capability in CodeGem API settings. Never enable it without the
user's intent. Inspect help for the installed version; no missing commands are
invented. Self-hosted environment workers must run inside an isolated deployment,
not directly in the user's ordinary workstation shell. Do not place server-side
credential secrets in shell commands or logged JSON bodies.
