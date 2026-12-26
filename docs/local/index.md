# Local AI

A runtime loads the weights and serves the model. A harness decides which tools the model can use, how to request approval and when to stop. Check both before letting a model change your project.

## First coding session on macOS

1. Open a project, then select **Local AI → Start**. Review the chip, memory and installed models under **On this Mac**. If you already have a running model, select it and skip to step 4.
2. Open **Engines**. Choose Ollama for a model tag or LM Studio if you already manage models there. Review the installation command before approving it. If you install the engine separately, refresh detection.
3. Choose **Download a model** or open the [Model library](library.md). Select a model that fits, review the files and approve the transfer. Return to **Start** and load the model. Check the context reported by the server.
4. Choose a compatible harness. Start with Core and run **Check sample edit**. A chat response alone does not establish that the model can select a tool, read a file and return a usable edit.
5. Select **Start coding**. Ask the model to identify the tests for one function before requesting an edit. Review the proposed changes and run the relevant tests. Check approvals before allowing commands.

Use **Advanced** for Apple on-device, Swift MLX, exo cluster, Engines & performance, Compare, Model routes and Harness compatibility. Open [Harness Studio](../apps/macos.md) to edit a project harness.

## First session in a terminal

Install [SuperQode](../getting-started/installation.md), open a terminal in the checkout and inspect the machine.

```bash
sq local doctor
sq local guardrails
sq local servers
sq local models
```

If Ollama is missing, inspect `sq local install ollama --dry-run`, then run `sq local install ollama` and review the installer. Start Ollama before using its CLI. The following example downloads weights from the Ollama registry. Skip the pull if the model is present. Replace the tag throughout if you chose another model.

```bash
ollama pull qwen3:8b
sq local start --engine ollama --model qwen3:8b --preview
sq local smoke --engine ollama --model qwen3:8b
sq local check --engine ollama --model qwen3:8b --harness core
sq local start --engine ollama --model qwen3:8b --harness core
```

If the model is absent from the running server, check the endpoint and load the exact tag in the runtime. For a persistent project configuration, follow [Local commands](../cli-reference/local-commands.md). For a read-only exploration task, preview `sq local start --task search --preview` and check the selected harness permissions before use.

## Choose a runtime

| Runtime | Model source and lifecycle | Limits to check |
| --- | --- | --- |
| Ollama | Pull an exact tag. Use the app or Ollama to load it. Default port 11434 | Check the loaded context and available tool template. Use distinct model digests for [Desk qualification](../cli-reference/desk-commands.md). |
| LM Studio | Search or import compatible weights. Load through LM Studio on port 1234 | Set context at load. The daemon can retain weights after a server stops. |
| llama.cpp | Select a GGUF and its shards. Review the server command and port before launch | Choose context and cache settings before starting. Model templates affect tool calls. |
| MLX | Use an MLX conversion on Apple Silicon with the Python runtime | Verify model context and free unified memory. The separate Swift MLX helper has its own model and OS requirements. |
| DwarfStar (DS4) | Supply an existing executable and weights. Review server options in the library | Optional vision requires a compatible build and matching encoder. Check port 8000 for conflicts. |
| Apple Foundation Models | Use the system model on an eligible Mac with Apple Intelligence ready | Check availability first. See [native tool and context limits](../advanced/local-runtime-workspace.md#apple-foundation-models). |
| vLLM and SGLang | Follow the [provider setup](../providers/local.md) and inspect the server's model list | Check accelerator and platform support. Use the server connection workflow outside the four-engine start command. |
| exo | Configure a cluster under Advanced and inspect placement | Work can run on other machines. Review the participating hosts and network before sending code. |

For native helper requirements and custom endpoints see [runtime setup](../advanced/local-runtime-workspace.md). For model and harness combinations see the [support audit](../integrations/local-harness-support.md) and [observed results](../providers/local-validation.md). Those pages record specific versions and test conditions.

## Select a native harness

For `sq local start`, automatic selection favours Silicon for search and for coding below 8,192 tokens. With a larger coding context it tries Core first. The loaded window can be smaller than the advertised model maximum. The Factory worker accepts Core or Silicon. Check the proposed route with `--preview`.

| Harness | Suitable work | Access to review |
| --- | --- | --- |
| Core | Small edits and tests | Shell commands may contact external services. |
| Silicon | Focused changes and local code search | No shell. Run tests separately if needed. |
| PiPy | Editing with terminal commands | Inspect the command and working directory. |
| Workbench | Tasks that need more tools | Check web search and connected MCP services. |
| RLM | Recursive analysis with Python and child calls | Check every child model, call budget and network route. Use a separate evaluation for recursive tasks. |

A harness can expose tools that a particular model cannot use reliably. Verify the exact model, runtime, chat template and context together. For Apple on-device use the Silicon path on a supported Mac.

## Choose a check

| Question | Procedure |
| --- | --- |
| Can the server answer? | Run `sq local smoke` against the selected model. |
| Can it use an editing tool? | Run `sq local check` with the intended harness. Review each failed step. |
| How fast is it? | Use `sq local bench` and compare first-token latency and sustained generation at the same context. |
| Can it complete coding tasks? | Read [evaluation and promotion](model-evaluation.md) before authorizing execution of model-written Python. |
| Can it search a large checkout? | Build a [local index](../advanced/airplane-mode.md) or configure [semantic search](../advanced/semantic-search.md). |
| Should it delegate? | Review [recursive coding](../local-recursive-dynamic-coding.md) and inspect the route for every child and fallback. |

## Network boundaries

A loopback endpoint keeps the primary inference request on this machine. Downloads, catalogue searches, external agents, MCP servers, delegated work and shell tools can still contact other services. For disconnected work, prepare the weights and indexes in advance. Follow [Airplane Mode](../advanced/airplane-mode.md), launch the generated harness and verify it with the network unavailable. Review operating system controls separately if the entire machine must stay offline.
