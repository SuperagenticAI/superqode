# iPhone and iPad

The companion connects to your Mac over your own Tailscale network. The Mac runs tasks and holds project credentials. Keep it awake and reachable. To explore without a connection, select **Explore the app with sample data**. Sample actions cannot execute.

## Pair a device

1. Connect both devices to Tailscale. Open the project on the Mac. In **Settings → Remote**, enable remote access and review the address and project.
2. On the phone, select **Scan QR code**. For manual entry choose **Enter a code instead** on both devices. Each invitation works once and expires after five minutes.
3. Verify the device name and Tailscale identity on the Mac. Select **Pair with only** for the current project or **Pair without sharing** to grant access later. Use a custom invitation to restrict capabilities.
4. Check the project and allowed connections on the phone. Open a thread, send a small task and compare its activity on the Mac. Test over mobile data with Tailscale enabled before leaving the Mac.
5. On the Mac, review last contact, expiry and grants. Credentials expire after 30 days. Revoke a lost device in Remote settings and pair its replacement separately.

**Share more → Pair & Sync All Sessions** includes existing and future conversations across folders. Exclude private projects before relying on this setting. Project tools, file access and new tasks need separate grants. Disabling session sync preserves those grants.

## Control edits and commands

In the Mac's Remote settings, expand project access for the device. Review **Phone task permissions** for each shared connection.

| Setting | File edits | Commands |
| --- | --- | --- |
| Ask | Confirm each request | Confirm each request |
| Auto-edit | Allowed | Confirm each request |
| Full | Allowed | Allowed without prompts |

New controlled connections start in Ask. Full lets a phone task run commands on the Mac. Plan, Chat and denied tools retain their restrictions. External agents follow their own Mac settings. Check the connection before approving an action. If a request changes or a response is interrupted, reopen Activity and verify its current state before retrying.

## Work from Sessions

Search by project or title. Use **Browse all projects and older sessions** to find archived threads and project tools. Activity follows one run. If the Mac advances while you type, review the saved reply against the latest turn. Switching a supported CLI changes the next turn in that conversation.

| Workflow | Access and limits |
| --- | --- |
| New task | Choose a shared Mac connection (Code, Direct Chat, or Plan where supported) or run directly on a connected **SuperagentOS** VM with a ready guest CLI. Review and explicitly apply VM diffs to the Mac when approval permission is enabled. |
| Context and files | Preview up to ten project text files and attach up to four supported images. Refresh changed files before submitting a revision-bound edit. |
| Review | Compare a turn, branch or working tree. Select lines for feedback. Staging requires a separate Review grant. Inspect exports before sharing Markdown, JSON or HTML. |
| Queues and checkpoints | Queue controls and checkpoint restore require separate grants. Manage WorkOrders on the Mac. |
| Superagents | Task access permits bound sessions. A custom invitation with administration access permits changes to engineers and memory. Deletion also needs approval access. Re-pair older devices to add administration. |
| Quorum | Launch new multi-agent Quorum workflows (on This Mac or SuperagentOS), follow live stage progress and round agreement, inspect reviewer findings and ballots, stop an authorized run, approve paused Factory human gates, and explicitly Review & Apply approved candidates (requires Approval access). |
| Factory trials & Quorum loops | Authorize the saved revision under **Remote → Factory trials** to run native trials, or tap **Run with Quorum Loop** on Factories with closed-circuit `quorum:` stages and approve human gates right from your device. |
| Evaluation and optimization | Review configured models, splits and budgets. Authorize live evaluation explicitly. Review staged candidates on the Mac for adoption. |

If a control is missing, check the Mac version, device permissions, shared project and connection capabilities. For expired invitations, generate a new code. If the Mac is unreachable, verify both Tailscale identities and the listener before changing permissions. See [Watch sharing](watch.md) and the [companion build and compatibility guide](https://github.com/SuperagenticAI/superqode/blob/main/apps/ios/README.md).
