# Model library on macOS

Open **Local AI → Model library**. **Installed models** returns to Start. The library can show models you have never downloaded.

## Find weights

| Source | Action | Result |
| --- | --- | --- |
| For this Mac | Type a name or ID to filter the bundled list. Clear the text to restore it. | Likely fits appear first. An exact Ollama tag can be reviewed separately. |
| Trending | Choose GGUF or MLX and select **Load trending**. | A public Hugging Face query requests up to 24 results without saved credentials. Popularity says nothing about tool reliability. |
| Hugging Face | Choose a format and select **Search online**. Leave the query blank to browse. | Inspect the repository, conversion, revision and file sizes before downloading. |
| LM Studio | Choose **Search online** to find LM Studio-compatible GGUF files on Hugging Face. | Use LM Studio to monitor transfers it manages. |

Opening the library loads the local catalogue. Selecting an online source and submitting a search sends the query to that service. Changing the search text clears previous results. If the service is unavailable, return to **For this Mac** or **Installed models**.

Enable **Likely to fit** to hide models without a positive estimate. If the list is empty, choose **Show all sizes**. Use **Tools → Refresh device** after changing the runtime or available resources.

## Review a download

1. Check the publisher, licence, model ID and quantization. A family name can refer to several incompatible artifacts. Original FP8 or BF16 weights may require a separate GGUF or MLX conversion.
2. Select the runtime and exact file. Review the pinned revision, total size and destination. A split GGUF needs every shard. Keep cached weights in place when LM Studio imports a link to them.
3. Open **Tools → Storage & Hub access** to check available space and configure access to restricted repositories. Complete any required licence acceptance with the publisher. Keep access tokens out of logs and screenshots.
4. Review the operation and approve it. Check active transfers and expand history to inspect **Output** after a failure. Cancelling observation of an LM Studio transfer can leave its download running. Check the runtime before retrying.

## Start and stop

Use the server controls to review the executable, weights, endpoint and context. For Ollama or llama.cpp, choose a supported KV cache type when setting up a new server. Quantized cache can reduce memory use and may enable Flash Attention. A running server keeps its existing settings. Recheck the loaded context after restarting.

For **DwarfStar · DS4**, choose the executable and weights yourself. Confirm the disk cache directory and SSD streaming settings. To use images, select a matching vision encoder and a build with vision support. Check the endpoint at `http://127.0.0.1:8000/v1` before connecting.

**Unload** releases model memory and preserves files. **Stop** ends a server started by the app. Manage an externally started process in its original runtime. Before deleting cached weights, check whether another runtime uses them.

## Investigate problems

| Symptom | Check |
| --- | --- |
| No engines or installed models appear | Refresh detection, verify the process and compare `sq local servers` with `sq local models`. Check the exact server port. |
| The model fits on disk but fails to load | Allow for weights, KV cache, runtime buffers and other applications. Reduce context, unload other models or choose a smaller quantization. |
| The response ends early | Check the output limit separately from loaded context. Tool schemas and history consume input space. See [context and compaction](../advanced/local-context.md). |
| The model reasons for too long | Reduce reasoning effort if the model supports it. Compare timings on the same prompt with a fixed output limit. |
| Chat works but editing fails | Review **Tools → Harness compatibility**, run the sample edit and inspect the failing tool call. Check the runtime's chat template. |
| Benchmarks are disabled | Open a project, then select **Tools → Local benchmarks**. Use [Compare](../advanced/local-setup-comparisons.md) for side-by-side results. |
| The Mac becomes hot or unresponsive | Stop generation, unload unused models and reduce concurrent tasks. Recheck `sq local guardrails` before resuming. |

Return to [Local AI](index.md) for a first session or [Local commands](../cli-reference/local-commands.md) for terminal operations.
