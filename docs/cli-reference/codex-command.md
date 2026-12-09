# Codex Command

Run the installed OpenAI Codex CLI directly through SuperQode with its native arguments, subcommands, and terminal session.

---

## Usage

```bash
superqode codex [ARGS]...
sq codex [ARGS]...
```

`superqode codex` resolves the installed `codex` executable (honoring `SUPERQODE_CODEX_BIN`, otherwise searching `PATH`) and forwards every argument verbatim without Click parsing `--help` or `--`. On POSIX systems SuperQode replaces the process via `execv` so Codex owns the terminal directly; on Windows it runs the executable as a child process and forwards its exit code.

---

## Examples

```bash
# Open the interactive Codex CLI session
superqode codex

# Inspect native Codex CLI help and subcommands
superqode codex --help
superqode codex review --help

# Launch Codex with native flags or a specific model
sq codex --model gpt-5.4
sq codex exec "summarize recent changes"
```

---

## Related Entry Points

- **SuperQode TUI**: run `:codex native [args...]` to launch the installed Codex CLI from inside the TUI, or `:codex` to use SuperQode's managed Codex app-server runtime.
- **Managed connection profile**: run `superqode --connect codex` to start SuperQode connected to the Codex runtime.
- **Environment override**: set `SUPERQODE_CODEX_BIN` to point to a specific `codex` binary. See [Environment Variables](../configuration/environment-variables.md) and [OpenAI Codex](../providers/codex.md).
