# Local AI validation, 18 December 2026

Basic live checks on an M4 Max with 128 GiB, macOS 27.0 and Ollama 0.40.24.
Coding tasks ran through the desktop RPC/worker path on disposable calculator
project copies. Independent checks covered edits and calculator behavior;
existing tests were run separately. These are small experiments, not a
competitive benchmark or a guarantee for every model, quantization or harness.

| Model / runtime | Harness | Observed result |
|---|---|---|
| DS4 DeepSeek V4 Flash, 100K server context | Workbench | With thinking Off, no premature compaction; resumed follow-up edited code, passed tests and independent acceptance. Original exploration took 185 s; follow-up 165 s. Functional but slow. Low-thinking attempt reached the 300 s limit. |
| Gemma 4 12B / Ollama MLX | CodeGem | Native tool parser failed after an edit; a follow-up recovered and passed tests/acceptance. Final JSON fallback and error propagation have focused regression coverage; no live rerun of the final fallback. Keep this lane experimental. |
| Qwen4 35B-A3B / Ollama MLX | Workbench | Coding and resumed follow-up passed tests and independent acceptance. Cancellation acknowledgement about 0.25 s. Initial turn had repeated reads. Timings overlapped a Gemma check and are not comparable performance evidence. |
| Gemma E2B / LiteRT Core AI nightly | Local gateway, helper only | Warm readiness 0.52 to 0.71 s; sample summary 3.57 s and retained requested facts; eight-token cap obeyed. Initial request timed out with an ANE compiler warning. No energy or full-context claims. |

DS4 cancellation acknowledgement was about 0.26 s. Gemma cancellation also
completed promptly. These measure the desktop worker acknowledgement, not
proof of instantaneous accelerator shutdown.

A later Gemma Workbench run was invalidated by disk exhaustion and interrupted.
The trial server was stopped and disposable trial downloads removed; installed
Ollama models and source projects were preserved. No additional long experiment
is required for this patch release. Untested adapters are not covered by this
matrix.

The patch adds a 2K default per-call output cap, 1K local maintenance summaries,
explicit thinking controls, loaded-context handling and honest streamed-error
status. Limits do not cap an entire multi-call coding task or guarantee latency.
LiteRT remains opt-in. Its weights and packages are separate from Ollama models.
