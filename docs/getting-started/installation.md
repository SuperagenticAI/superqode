# Installation

This guide covers the one-line SuperQode installer and direct uv installation,
including verification, optional runtime extras, and troubleshooting.

**Safety note (OSS):** Run the open-source SuperQode in a safe, controlled environment (sandbox, VM, or low-risk machine). This reduces the blast radius for testing workflows and agent-driven actions.

---

## Quick Install

Run the hosted installer on macOS, Linux, or WSL:

```bash
curl -fsSL https://superqode.dev/install.sh | sh
```

It:

- uses an existing [uv](https://docs.astral.sh/uv/) installation when available;
- otherwise announces and runs Astral's official uv installer;
- installs the latest SuperQode release from PyPI in an isolated tool environment;
- verifies both `superqode --version` and `sq --version`; and
- never uses `sudo`.

If you prefer to inspect downloaded scripts before running them:

```bash
curl -fsSL https://superqode.dev/install.sh \
  -o install.sh
less install.sh
sh install.sh
```

### Prefer to install it yourself?

The installer is the recommended path because it handles the `uv` bootstrap for
you. If uv is already installed, the direct equivalent is:

```bash
uv tool install --python 3.13 --upgrade --force superqode
```

Or run once without installing:

```bash
uvx --python 3.13 superqode
```

Both are fully supported, so pick whichever fits your setup. See
[Installation Methods](#installation-methods) for the full comparison.

Verify the installed tool:

```bash
superqode --version
```

The installed package exposes two equivalent commands:

```bash
superqode harness list
sq harness list
```

`sq` is the short alias for every `superqode` command. The longer
name remains the clearest choice for documentation, automation, and agents. For a
one-off shorthand invocation without installing, use `uvx --python 3.13 --from superqode sq`;
`uvx sq` refers to a package named `sq`, not to SuperQode. If another application
already owns `sq` on your `PATH`, continue using the unambiguous `superqode`
command.

---

## System Requirements

!!! warning "Local Model Hardware"
    The SuperQode CLI is lightweight, but local model serving is not. Running Ollama, LM Studio, MLX, vLLM, SGLang, DS4, or llama.cpp can use significant CPU, GPU, memory, battery, and cooling capacity. Use local models only on hardware that can safely support the selected model and context size.

### Minimum Requirements

| Component | Requirement |
|-----------|-------------|
| **Operating System** | macOS 12+, Linux (Ubuntu 20.04+, Debian 11+), Windows 10+ (WSL2) |
| **Python** | 3.12 or 3.13 |
| **Memory** | 4GB RAM minimum, 8GB recommended |
| **Disk Space** | 500MB for installation |

### Python Version Check

```bash
python3 --version
# Should output: Python 3.12.x or 3.13.x
```

Python 3.14 and 3.15 are currently blocked by dependencies. See
[dependency compatibility](../integrations/dependency-compatibility.md) for
the tested versions and repeatable checks. If you need to install Python:

=== "macOS"

    ```bash
    brew install python@3.12
    ```

=== "Ubuntu/Debian"

    ```bash
    sudo apt update
    sudo apt install python3.12 python3.12-venv
    ```

=== "Windows (WSL2)"

    ```bash
    sudo apt update
    sudo apt install python3.12 python3.12-venv
    ```

---

## Installation Methods

| Method | Best for | Needs uv preinstalled |
| --- | --- | --- |
| [One-line installer](#method-1-one-line-installer-recommended) | Most users; first-time setup | No, it installs uv for you |
| [uv directly](#method-2-uv-directly) | You already use uv and want to manage the install | Yes |
| [uvx](#method-3-uvx-no-persistent-install) | Trying SuperQode without installing | Yes |

### Method 1: One-line installer (recommended)

```bash
curl -fsSL https://superqode.dev/install.sh | sh
```

Run the same command later to upgrade. Uninstall with:

```bash
uv tool uninstall superqode
```

### Method 2: uv directly

Use `uv` for an isolated tool installation managed separately from project environments.

```bash
# Install uv if needed
curl -LsSf https://astral.sh/uv/install.sh | sh

# Install SuperQode
uv tool install --python 3.13 superqode
```

### Method 3: uvx (No Persistent Install)

Run SuperQode directly through uv when you want a temporary command.

```bash
uvx --python 3.13 superqode --version
```

### Installing optional extras in one line

Set `SUPERQODE_EXTRAS` immediately before the installer. For example, install
the Hugging Face Tau adapter:

```bash
curl -fsSL https://superqode.dev/install.sh |
  SUPERQODE_EXTRAS=tau sh
```

Multiple extras use commas:

```bash
curl -fsSL https://superqode.dev/install.sh |
  SUPERQODE_EXTRAS=tau,vendor-sdks sh
```

For CodeGem's direct local EmbeddingGemma 2 runtime, install the optional
`semantic-local` extra (PyTorch, Sentence Transformers, Pillow and torchvision):

```bash
uv tool install "superqode[semantic-local]"
```

Release automation can install an exact published version with
`SUPERQODE_VERSION=0.2.68`.

### Seeing the full installer output

The installer keeps the package manager output in a log and shows a progress
bar instead, because several hundred resolved dependencies scrolling
past looks like something has gone wrong. If a step fails, the captured output
is printed in full so you can read the real error.

To stream everything as it happens, set `SUPERQODE_INSTALL_VERBOSE=1`:

```bash
curl -fsSL https://superqode.dev/install.sh |
  SUPERQODE_INSTALL_VERBOSE=1 sh
```

Colour and animation are used only when the output is a terminal, so piping
the installer into a file or a CI log gives you plain text. `NO_COLOR` is
honoured as well.

## Installation for Developers

For contributors or those wanting the latest features:

```bash
# Clone the repository
git clone https://github.com/SuperagenticAI/superqode.git
cd superqode

# Install using uv (recommended for dev)
uv sync --locked --python 3.13 --extra dev --extra docs

# Verify installation
uv run superqode --version
```

### Environment-Aware Extras

The TUI presents the normal packaged-product command and does not modify the
environment until you run that command explicitly:

| Running from | Command shape |
| --- | --- |
| `uv tool install --python 3.13 superqode` | `uv tool install --python 3.13 "superqode[<extra>]"` |
| SuperQode source checkout (contributors) | `uv sync --python 3.13 --extra <extra>` |

Do not add SuperQode to an unrelated application's dependencies merely to
enable a CLI integration.

To install the Codex, GitHub Copilot, Claude Agent, and Antigravity SDK runtimes together, use
the optional `vendor-sdks` extra. It is intentionally excluded from the default
installation because the vendor packages are large and many users need only one
of them.

```bash
uv tool install --python 3.13 "superqode[vendor-sdks]"
superqode runtime setup
```

For direct package installs such as MLX, SuperQode targets the running interpreter
explicitly:

```bash
uv pip install --python /path/to/superqode/python "mlx-lm==0.32.2"
```

---

## Post-Installation Setup

### 1. Initialize Configuration

```bash
# In your project directory, create a repo config
cd /path/to/your/project
superqode config init
```

This creates `superqode.yaml` in the current directory with local-first defaults for Ollama and `qwen3:8b`.

### 2. Set Up Local Models

For the local-first path, start Ollama and pull a starter model:

```bash
ollama pull qwen3:8b
```

Then run `superqode`, use `:local init`, `:connect local`, and select `superqode.local.yaml` with `:harness superqode.local.yaml`.

### 3. Set Up API Keys (BYOK Mode)

For cloud providers, set your API keys as environment variables:

=== "Anthropic"

    ```bash
    export ANTHROPIC_API_KEY=sk-ant-...
    ```

=== "OpenAI"

    ```bash
    export OPENAI_API_KEY=sk-...
    ```

=== "Google AI"

    ```bash
    export GOOGLE_API_KEY=...
    # or
    export GEMINI_API_KEY=...
    ```

=== "All Providers"

    Add to your shell profile (`~/.bashrc`, `~/.zshrc`):

    ```bash
    # SuperQode API Keys
    export ANTHROPIC_API_KEY=sk-ant-...
    export OPENAI_API_KEY=sk-...
    export GOOGLE_API_KEY=...
    export DEEPSEEK_API_KEY=...
    export GROQ_API_KEY=...
    ```

### 3. Verify Provider Configuration

```bash
# Check authentication status
superqode auth info

# List available providers
superqode providers list

# Test a specific provider
superqode providers test anthropic
```

---

## Optional Dependencies

Install an extra into the same environment that runs SuperQode:

```bash
uv tool install --python 3.13 "superqode[<extra>]"
```

| Extra | Capability |
| --- | --- |
| `hf` | Hugging Face Hub search, downloads, and accelerated transfers |
| `mlx` | MLX text inference with mlx-lm |
| `mlx-vlm` | Optional MLX vision-language tooling |
| `monty` | Sandboxed Monty Python REPL |
| `semantic` | CocoIndex semantic code search |
| `atif` | Export and validate ATIF v2 trajectories |
| `extras` | Optional Exa Python client for web search (Exa also works without it; see [Web Search Commands](../cli-reference/websearch-commands.md)) |
| `channels` | Slack and Discord transports for the channel daemon |
| `sandbox-e2b` | E2B cloud sandbox |
| `sandbox-modal` | Modal cloud sandbox |
| `sandbox-daytona` | Daytona cloud sandbox |
| `sandbox-cloud` | E2B, Modal, and Daytona together |
| `web` | Browser-hosted Textual TUI |
| `a2a` | A2A HTTP server dependencies |
| `uhp` | UHP server dependencies for `serve uhp`. The UHP client needs none |
| `adk` | Google Agent Development Kit runtime |
| `openai-agents` | OpenAI Agents SDK runtime |
| `codex-sdk` | OpenAI Codex SDK runtime |
| `copilot-sdk` | GitHub Copilot SDK runtime |
| `claude-agent-sdk` | Anthropic Claude Agent SDK runtime |
| `antigravity-sdk` | Google Antigravity SDK runtime |
| `vendor-sdks` | Codex, Copilot, Claude Agent, and Antigravity SDK runtimes |
| `deepagents` | DeepAgents runtime |
| `pydanticai` | PydanticAI runtime |
| `pydanticai-logfire` | PydanticAI runtime with Logfire instrumentation |
| `rlm-code` | RLM Code recursive harness backend |
| `tau` | Hugging Face Tau Harness Protocol adapter and read-only TUI preset |
| `deepseek-harness` | DeepSeek Harness runtime and TUI preset (macOS arm64 and Linux x86_64/aarch64) |
| `mem0` | Mem0 memory provider |
| `supermemory` | Supermemory provider |
| `memory-providers` | Mem0 and Supermemory together |
| `optimization` | GEPA optimization engine |
| `observability` | OpenTelemetry, MLflow, LangSmith, Logfire, and Arize Phoenix exporters |
| `bench` | ATIF trajectory check for `sq harness run --atif`. Harbor itself stays a separate install, `uv tool install "harbor==0.23.0"`, because Harbor needs a newer LiteLLM than SuperQode |

The default install remains intentionally small. Install only the integrations
used by the current repository or runtime.

Contributor and repository-maintenance extras are separate:

| Extra | Capability |
| --- | --- |
| `dev` | Pytest, coverage, Ruff, MyPy, and pre-commit |
| `testing` | CI test, security, and HTTP test dependencies |
| `linters` | Bandit, Pylint, Flake8, Safety, and pip-audit |
| `ui-testing` | Selenium and Playwright |
| `performance` | Locust performance testing |
| `docs` | MkDocs, Material for MkDocs, and documentation plugins |

### For Local Models

=== "Ollama"

    ```bash
    # macOS
    brew install ollama

    # Linux
    curl -fsSL https://ollama.com/install.sh | sh

    # Start Ollama
    ollama serve

    # Pull a model
    ollama pull qwen3:8b
    ```

=== "LM Studio"

    Download from [lmstudio.ai](https://lmstudio.ai/) and install the desktop application.

=== "vLLM"

    ```bash
    uv pip install vllm
    ```

### For ACP Agents

=== "OpenCode"

    ```bash
    npm i -g opencode-ai

    # Verify installation
    opencode --version
    ```

### Linting and Type Checking

Install language-specific linters for code analysis in harness runs:

=== "Python"

    ```bash
    uv pip install ruff mypy pyright
    ```

=== "JavaScript/TypeScript"

    ```bash
    npm install -g eslint typescript
    ```

=== "Go"

    ```bash
    go install golang.org/x/lint/golint@latest
    go install honnef.co/go/tools/cmd/staticcheck@latest
    ```

=== "Rust"

    ```bash
    rustup component add clippy
    ```

---

## Verify Installation

### Basic Verification

```bash
# Check version
superqode --version

# View help
superqode --help

# Launch TUI
superqode
```

### Full Verification

```bash
# Check all dependencies
superqode auth info

# List providers
superqode providers list

# List agents
superqode agents list

```

### Expected Output

```bash
$ superqode --version
SuperQode v0.1.4

$ superqode auth info
╭─────────────────────────────────────────────────╮
│              Authentication Status               │
├─────────────────────────────────────────────────┤
│ Provider      │ Status    │ Model Access        │
├───────────────┼───────────┼─────────────────────┤
│ anthropic     │ ✓ Valid   │ <anthropic-model>     │
│ openai        │ ✓ Valid   │ <openai-model>             │
│ ollama        │ ✓ Running │ qwen3:8b            │
╰─────────────────────────────────────────────────╯
```

---

## Troubleshooting

### Common Issues

??? question "Python version too old"

    **Error:** `requires Python 3.12+`

    **Solution:** Install Python 3.12 or 3.13 using your package manager or pyenv.

    ```bash
    # Using pyenv
    pyenv install 3.12.0
    pyenv global 3.12.0
    ```

??? question "Command not found after installation"

    **Error:** `superqode: command not found`

    **Solution:** Ensure your PATH includes the `~/.local/bin` directory used by uv.

    ```bash
    export PATH="$HOME/.local/bin:$PATH"
    source ~/.bashrc  # or ~/.zshrc
    ```

??? question "Permission denied"

    **Error:** `Permission denied` during installation

    **Solution:** Install with uv:

    ```bash
    uv tool install --python 3.13 superqode
    ```

??? question "SSL certificate errors"

    **Error:** `SSL: CERTIFICATE_VERIFY_FAILED`

    **Solution (macOS):**

    ```bash
    /Applications/Python\ 3.12/Install\ Certificates.command
    ```

??? question "Ollama connection refused"

    **Error:** `Connection refused` when using local models

    **Solution:** Ensure Ollama is running:

    ```bash
    ollama serve
    ```

### Getting Help

If you encounter issues not covered here:

1. Check the [GitHub Issues](https://github.com/SuperagenticAI/superqode/issues)
3. Run with verbose logging: `superqode --verbose`

---

## Upgrading

### Upgrade SuperQode

=== "uv"

    ```bash
    uv tool upgrade superqode
    ```

### Check for Updates

```bash
# View current version
superqode --version

# Check PyPI for latest version
pip index versions superqode
```

---

## Uninstalling

=== "uv"

    ```bash
    uv tool uninstall superqode
    ```

### Remove Configuration

```bash
# Remove user configuration
rm -rf ~/.superqode.yaml
rm -rf ~/.superqode/

# Remove project configurations
rm -rf .superqode/
rm -f superqode.yaml
```

---

## Next Steps

- [Quick Start Guide](quickstart.md) - Get started in 5 minutes
- [Your First Session](first-session.md) - Complete walkthrough
- [Configuration](configuration.md) - Customize SuperQode
