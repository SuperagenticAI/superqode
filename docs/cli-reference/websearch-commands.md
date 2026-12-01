# Web Search Commands

The `web_search` tool can use one of three providers:

| Provider | Key | Best For | Notes |
| --- | --- | --- | --- |
| Exa | Your own key in `EXA_API_KEY` (or `EXA_KEY`) | Semantic code/docs lookup, `lite`/`auto` low-latency highlight loops, `deep` synthesis | Uses the `exa-py` package when installed, otherwise the Exa REST API (`/search` and `/contents`). |
| Parallel | Your own key in `PARALLEL_API_KEY` | Objective-driven multi-query research, markdown-preserving excerpts, `advanced` synthesis | Uses Parallel's GA REST APIs (`/v1/search` and `/v1/extract`). No extra package. |
| DuckDuckGo | None | Zero-key fallback | Used when no keyed provider is ready. |

With the default `auto` choice, SuperQode uses Exa when its key is set, then
Parallel, then DuckDuckGo. Every result names the provider that answered, for
example `Search results for: ... (via exa)`. If the provider you chose cannot
run (no key, a rejected key, exhausted credits, or a rate limit), the result
says so in a `Note:` line before it uses DuckDuckGo. Nothing falls back
silently.

Keys stay on your machine. SuperQode reads the provider's environment variable
first, then the local credential store (`~/.superqode/auth.json`). Keys never go
in harness files and are never printed.

## Excerpts, filters, and `web_fetch` extraction

* **Rich excerpts & dates**: Exa highlights and Parallel excerpts preserve
  multi-passage markdown/code snippets (up to 1,600 chars per result for cloud
  models; capped at 450 chars for local models) and include `Published: YYYY-MM-DD`
  when available so agents can spot outdated docs.
* **Tool filters**: Agents can pass `objective`, `queries` (1 to 5 short keyword
  queries for Parallel), `include_domains`, `exclude_domains`, `after_date`
  (`YYYY-MM-DD`), `max_age_hours`, and `search_type` (`auto`, `fast`/`lite`,
  `deep`).
* **Smart `web_fetch` fallback**: `web_fetch` fetches over direct HTTP first
  (free and fast). On public URLs that return HTTP 401/403/429/451/503 or an
  empty JS-rendered shell, `web_fetch` can automatically fall back to Exa
  `/contents` or Parallel `/v1/extract` when a key is configured (never sending
  localhost, private IPs, or authenticated requests to cloud APIs).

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
2. Paste your Exa or Parallel key (or select **Get key** to open the provider's
   dashboard) and select **Save key**. The key is stored in macOS Keychain and
   passed only to the local engine.
3. Optional: select **Install Exa package** to add `exa-py` to the app.
4. Enter a test query and select **Test search** to run one search and see the
   answering provider, dates, and excerpt previews.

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
