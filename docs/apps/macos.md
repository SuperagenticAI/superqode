# SuperQode for macOS

Open a Git checkout and choose **New thread** (Command-N). A new thread starts disconnected. Open the connection picker to select an authenticated coding agent, a harness with a provider or a [local model](../local/index.md). If a connection fails, open **Connection Diagnostics** and inspect the executable, sign-in state and advertised capabilities before retrying.

## Send a task

1. Choose **Chat** for a reply without tools, **Plan** for inspection without writes, shell or network tools, or **Code** to work on files. These controls apply to supported harnesses. External agents manage their own permissions.
2. Begin in **Ask** to review edits and commands. **Auto-edit** allows edits but asks before commands. **Full** allows enabled tools without prompts. Harness restrictions still apply. For the limits of these settings, see [safety and permissions](../advanced/safety-permissions.md).
3. Attach a project file with `@`, paste an image or drop a supported file. Check the assembled context and destination model before sending confidential content.
4. Expand agent activity to inspect tool requests. Review the exact file, change or command before granting access. Use conversation-level approval only if subsequent matching actions should be allowed too.

## Keep changes separate

Use **Tasks → Isolate draft in a worktree** before sending. The new branch starts at the current commit. Uncommitted changes remain in the original checkout. The prompt, images and available attachments move with the draft. Recheck missing files in the original draft.

Ignored local credentials are left behind by default. **Worktree → Choose local files** copies selected files once. The agent can read those copies. Git includes tracked files even when they contain secrets.

## Monitor and recover work

| Task | Where to look |
| --- | --- |
| Run several independent tasks | Reorder them in **Tasks**, then start the queue. A failure pauses it. Inspect the last result before resuming. |
| Recover after an interruption | Find the conversation in **Threads**. Inspect activity and the working tree before retrying a command that may have run. |
| Review one response | Open **Changes → This turn** for recorded checkpoint changes. Missing evidence does not imply a clean checkout. |
| Review the entire checkout | Select **Project changes**. Open full review for branch comparisons and line feedback tied to the revision. |
| Restore an edit | Inspect **Checkpoints** and the current diff before using restore, undo or redo. Preserve unrelated work first. |
| Commit locally | Use **Files** to inspect, stage or unstage files. Confirm the selected diff. Use **Terminal** for project commands. |
| Find earlier work | Search Threads, restore archived conversations or pin a frequently used thread. Review attached context after switching agents. |

## Choose a workspace

- **Superagents** binds [repository engineers](../cli-reference/superagent-commands.md) to a project and its approved memory.
- **Project Desk** (Option-Command-I) collects decisions. Use [Quorum](../cli-reference/quorum-commands.md) for separate builders, reviewers and protected checks.
- **Harness Studio** lists connected harnesses and editable definitions. Start from an existing definition under **My harnesses**, inspect its model, tools and permissions, then validate it before a live run. See [harness authoring](../getting-started/bring-your-own-harness.md).
- **Factory Studio** manages saved workflows, trials, evidence and release decisions. Start with a [disposable Factory demo](../cli-reference/factory-commands.md). Review the candidate and gate results before applying it.
- **Evaluations** and **Optimization** use configured models and budgets. Inspect the task split and cost limits before allowing live calls. Compare candidate evidence against the baseline before adoption.
- **Local AI** manages [engines and weights](../local/library.md). **Recursive Agents** can delegate work across [separate routes](../advanced/rlm-routes.md).
- **Settings → Remote** controls [companion access](companion.md). **Settings → Appearance** controls the Mac theme and accent independently of terminal themes.

For source builds, packaging and diagnostic collection, see the [macOS project guide](https://github.com/SuperagenticAI/superqode/blob/main/apps/macos/README.md).
