# Web Search Commands

The `web_search` tool can use one of three providers:

| Provider | Key | Notes |
| --- | --- | --- |
| Exa | Your own key in `EXA_API_KEY` (or `EXA_KEY`) | Uses the `exa-py` package when installed, otherwise the Exa REST API. |
| Parallel | Your own key in `PARALLEL_API_KEY` | Uses the Parallel Search API. No extra package. |
| DuckDuckGo | None | Used when no keyed provider is ready. |

With the default `auto` choice, SuperQode uses Exa when its key is set, then
Parallel, then DuckDuckGo. Every result names the provider that answered, for
example `Search results for: ... (via exa)`. If the provider you chose cannot
run (no key, a rejected key, a rate limit), the result says so in a `Note:` line
before it uses DuckDuckGo. Nothing falls back silently.

Keys stay on your machine. SuperQode reads the provider's environment variable
first, then the local credential store (`~/.superqode/auth.json`). Keys never go
in harness files and are never printed.

## Commands

```bash
superqode websearch                 # status: active provider and readiness
superqode websearch status --json   # the same, as JSON
superqode websearch use exa         # auto | exa | parallel | duckduckgo
superqode websearch key exa         # hidden prompt, saves your key locally
superqode websearch key exa --clear # remove the saved key
superqode websearch test "latest Python release notes"
```

`superqode websearch test` runs one real search and may use API credits.

The provider choice is saved in `~/.superqode/config.json` under
`web_search.provider`. The `SUPERQODE_WEB_SEARCH_PROVIDER` environment variable
overrides it for one process.

`superqode doctor` also prints the web search status.

## Install the optional Exa package

The Exa provider works without extra packages. To use the official Exa Python
client instead of the REST API:

```bash
uv tool install "superqode[extras]"
```

## In the TUI

| Command | What it does |
| --- | --- |
| `:websearch` | Show the active provider and whether each one is ready |
| `:websearch use parallel` | Choose a provider |
| `:websearch test [query]` | Run one search and show which provider answered |
| `:websearch key exa` | Show how to add your own key |

## In the macOS app

Open **Settings** (Command-comma) and find **Web search**:

1. Choose the provider: Auto, Exa, Parallel or DuckDuckGo.
2. Paste your Exa or Parallel key and select **Save key**. The key is stored in
   macOS Keychain and passed only to the local engine.
3. Optional: select **Install Exa package** to add `exa-py` to the app.
4. Select **Test search** to run one search and see which provider answered.

Agent runs started from the app use the provider and keys you chose here.

## Which harnesses can search

| Harness | Web search |
| --- | --- |
| Workbench (`coding`, `native`, `build`) | Included |
| SystemOne | Included, found on demand through tool search |
| Core, Silicon, CodeGem, PiPy, Strands, RLM, and other compact harnesses | Not included |
| Local model profiles and Airplane Mode | Not included |

To add web search to your own harness, inherit Workbench or SystemOne, or list
the tools yourself:

```yaml
version: 1
name: research-coder
inherits: workbench
agents:
  - id: coder
    role: implementation
    tools: [read_file, edit_file, grep, glob, bash, web_search, web_fetch]
```

The harness only decides whether the tool is available. The provider and keys
come from your settings above, so the same harness works for everyone on the
team with their own key.
