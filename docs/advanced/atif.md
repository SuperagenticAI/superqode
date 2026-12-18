# Local ATIF trajectories

Use the optional [ATIF 2.0 SDK](https://pypi.org/project/atif/2.0.0/) to inspect the order of model responses, tool calls, child runs and context changes. Native sessions still handle resume. Capture is off by default and runs locally in the Python CLI.

## Try an offline run

From a source checkout with the locked dependencies available, use the synthetic echo provider. This example makes no model API request.

```sh
uv sync --frozen --extra atif
sq_dir="$(mktemp -d)"
.venv/bin/sq harness run core 'Example local task' \
  --provider synthetic --model passthrough --store memory \
  --atif-v2 "$sq_dir" --json
```

For a package install, select the `superqode[atif]` extra. The `bench` extra includes the same SDK. The repository includes a synthetic pair under `examples/atif/`.

Each recorded run gets a private `run-<id>` directory. JSON output reports the paths under `atif_v2`. With streaming, look for the export record or the files on disk. Workflows can create several pairs.

| Artifact | When to read it |
| --- | --- |
| `trajectory.atif-e.jsonl` | Inspect individual events and action updates. Keep this file for recovery. |
| `trajectory.atif.jsonl` | Inspect consolidated steps after SDK validation. |
| `--atif FILE` | Request the existing v1.8 JSON separately or alongside v2. This legacy file can contain raw content. |

### Privacy and storage

The default v2 policy omits prompts, answer text, reasoning, arguments, outputs and file bodies. It uses opaque identities and a small set of recognized tool names. Timing, counts, action categories and ordering can still reveal activity. Keep both files private. SuperTrace and OTLP retain their separate metadata policy. An opaque observation ID allows correlation where both exporters saw the same event.

`--atif-messages` explicitly opts into filtered whole prompts and final answers where available. Streaming deltas alone do not qualify. Oversized or redacted messages are omitted. Secret filters cannot recognize all sensitive content. Review the files before sharing. This option does not change stdout, native session storage or v1 export.

Choose a local directory you control without symbolic links or parent traversal. The run directory uses mode 0700 and files use 0600 on POSIX. Capture is bounded at 50,000 events with a size guard near 120 MiB. If writing fails during execution, check the original session before retrying. The command may have already changed files.

## Recover after interruption

Use the exact paths from your run and a new destination in a private directory.

```sh
.venv/bin/sq harness atif-recover \
  "$sq_dir"/run-*/trajectory.atif-e.jsonl "$sq_dir/recovered.atif.jsonl"
```

The example assumes one matching run. Recovery validates complete lines of a local event file up to 128 MiB, ignores an unterminated tail and refuses to overwrite a destination. It never calls a model or replays a tool. A recovered trajectory can remain incomplete. A pending approval can leave a run in the running state.

## Interpret the records

- Core and Workbench provide native invocation IDs for pairing concurrent calls. Nested program actions can link to an outer action. If an event cannot be paired reliably, check `dev.superqode` extensions for unmatched events and pending actions.
- PiPy and RLM expose only the activity their adapters report. A child link does not imply complete child history. DeepSeek field aliases are normalized. Other protocol adapters may expose only a final message or totals. Export fidelity varies by backend.
- Input totals include known cached input. Reasoning is a subset of output. Avoid adding those subsets twice. Missing or inconsistent breakdowns should be treated as unknown. The SDK can derive aggregate totals from partial steps.
- Operations requiring private paths, commands or queries use a category under `dev.superqode` when a complete canonical action would disclose data. The archive is unsuitable for replaying edits or training on full transcripts.

## Optional harness settings

| Setting | Behavior |
| --- | --- |
| `SUPERQODE_COMPACT_CATALOGS=1` | Above 12 entries, Workbench lists MCP servers with counts and PiPy groups visible skills by directory with short descriptions. Page through Workbench schemas with `await mcp.search(query='', limit=10, offset=0)` and increase the offset by ten. Existing tool permissions still apply. |
| `SUPERQODE_BACKGROUND_COMPACTION=1` | Experimental built-in Workbench only. A speculative summary can start at 70% of the compaction threshold. **This can incur additional model charges**, even if discarded. Leave it off for cost-sensitive work. |
| `runtime.config.subcall_enabled: false` | Disable RLM semantic queries, including batches. A zero call quota alone means unlimited. Separate controls govern child sessions and the root model. |

For an existing [RLM profile](rlm-profiles.md), merge these fields into its runtime configuration and preserve its sandbox and budget settings.

```yaml
runtime:
  backend: rlm
  config:
    observations: selective
    subcall_enabled: false
```

Background compaction works on one snapshot of complete turns. It checks the session, model, policy and unchanged prefix before replacing that range, preserving the newer tail. It skips delegated runs and configured session token or cost caps. At the threshold it waits briefly and falls back to ordinary compaction if necessary. Unset the environment flags to restore the usual behavior.

## Harbor compatibility

The SuperQode CLI exporter is independent of the Harbor ACP runner. Keep [Harbor 0.23](benchmarking.md) in its existing isolated environment. For [Harbor 0.30.0](https://github.com/harbor-framework/harbor/releases/tag/v0.30.0), ACP uses its own v1.6 conversion. Select `--atif-version 1` for that route. On compatible runners, explicit `--atif-version 2 --atif-allow-major-conversion` can produce a converted trajectory without native events. Check the conversion marker and actual artifacts.

[Harbor's runner guide](https://docs.harborframework.com/agents/atif) describes a planned default change for April 1, 2027. Verify the installed runner before changing flags. This release adds no dedicated Harbor adapter, hosted upload, archive bundle or external viewer integration.
