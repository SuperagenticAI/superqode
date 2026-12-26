# Superagents

A Superagent is a repository engineer with a name, responsibility and optional memory. The project controls which sessions and decisions belong to it. The connection determines where a task runs.

## Create and select an engineer

Open a Git project on the Mac and select **Superagents**. Create an engineer, choose its name and avatar, describe the work it owns and review memory settings. Select the engineer to start a linked session or return to one of its conversations. Review its role when project ownership changes. Avatar choices sync to compatible devices.

Run the commands below from the exact checkout root with the local background engine running. For a custom engine directory use `sq superagent --state PATH list`. Replace `AGENT_ID` with the ID from the list.

```sh
sq superagent list --json
sq superagent preview AGENT_ID --task "Inspect payment retries" --include-role
sq superagent attention
```

Preview shows bounded SpecMem recall and match reasons without a model call. Inspect the recalled evidence before using it. Attention lists pending Factory, Quorum and memory decisions.

## Save a draft or queue a task

```sh
sq superagent draft AGENT_ID --task "Inspect payment retries" \
  --check "pytest tests/test_retry.py" --minutes 10 --request-id retry-1
```

This records a one-attempt [WorkOrder](work-commands.md) under `.superqode/workorders`. It records the check without executing it. Choose 1 to 60 minutes. Reuse the request ID with identical inputs on retry.

```sh
sq superagent start AGENT_ID --task "Inspect payment retries" \
  --harness core --provider ollama --model qwen3:8b --queue --skip-memory
```

Replace the model with one available to the selected provider. Remove `--queue` to start immediately. Start uses Ask mode and requires a harness with permission controls. Provider charges can apply. Choose either `--include-role` to include the current responsibility or `--skip-memory` to disable recall and learning for this task. Combining them is rejected.

## Review memory and access

Review proposed memories before sharing a decision. Preserve the evidence supporting it. Disabling memory does not erase earlier records. Check the private record count before deletion. **Private memory from deleted agents** allows separate cleanup of retained records. Shared decisions, transcripts, backups and exports have separate lifetimes.

See [phone administration](../apps/companion.md) for grants. For terminal shortcuts see the [command directory](../command-directory/terminal.md#superagent). If the engine disconnects, inspect Activity before resubmitting work. If the project cannot be found, check the checkout path and engine state directory.
