# SuperQode for Mac, iPhone and Apple Watch
## Pair once. Pick up where you left off.

Product proposal • Design review • No implementation changes

**The first release should make an ordinary session feel continuous.** Start a task anywhere on the Mac, walk away, and open the same work on iPhone at the right message. Then give people one way to turn a useful conversation into a lasting engineering relationship. Choose **Create Superagent from Session**. Tomorrow, open that name and ask “What still needs fixing?” without finding yesterday’s thread.

Keep the wordmark, purple–pink–orange gradient, native controls, sidebar, composer, thread tabs, review and terminal. Spend the design effort on defaults, reading position and fewer decisions. No new home dashboard.

### What changes for the user

| Moment | Default experience | Optional control |
|---|---|---|
| First launch | Start typing with the last working CLI or the only ready one | Choose Agent Space |
| First remote use | Pair once from the sidebar and approve the named device | Limit this device to selected projects |
| New session in any directory | Appears on paired devices without opening Settings | Keep on This Mac |
| Return to a conversation | Resume reading or follow the latest reply | Jump to Latest |
| Repeated work in a repo | Keep using sessions as usual | Create Superagent |
| New engine for the next message | Keep the thread, draft and project | Review what the new provider will receive |
| Image returned | See it below the response | Save, copy or use in the next turn |

## 1 · The first minute on Mac

Open the existing Agent Space composer immediately. Show **Choose Agent Space…** as a folder action in the empty state and in the existing folder menu. Typing dismisses the hint. Skip by simply starting work. Keep quick chat usable without a folder. Ask for a location only when a task requires one.

**Example layout** with illustrative names and states. These are changes inside the current window.

```text
 SuperQode              │  storefront  /  main                 Review   Files
 + New Session          │
 Search                 │  Atlas · storefront                    Memory  •••
                        │  Yesterday I fixed the checkout timeout.
 Superagents         +  │  Two tests still fail on slow connections.
 ◉ Atlas   storefront   │  [View failures]   [Open changes]
 ◌ Iris    payments     │
                        │  You    Show me the retry screen on iPhone.
 Sessions               │
   Retry screen         │  ┌──────────────────────────────────────────────┐
   Build failure        │  │             Generated preview                │
   Release notes        │  └──────────────────────────────────────────────┘
                        │  retry.png   1280 × 960      Save…   Copy   •••
                        │
                        │  [ Ask Atlas…                                 ↑ ]
 Remote · 2 devices     │  storefront ▾     Codex ▾    Model ▾    Ask ▾
 Settings               │
```

- Before the first Superagent exists, put creation in the existing New menu and a Git session’s context menu. Reveal the collapsible section after creation. Keep New Session one click and preserve its shortcut.
- Selecting Atlas opens its current conversation. Show a compact **Since you left** summary only if something changed, with links to the actual run, diff or decision. Hide it after reading. Avoid an extra generated summary call on every open.
- **Agent Space** is the existing work area. **Home folder** is its optional starting directory. Reuse Factory Agent Spaces for named multi-repo groups and worktree isolation. A person choosing a folder should never need to configure a factory.
- Selecting a home folder once makes its accessible descendants, including non-Git folders and future projects, available to ordinary sessions under existing tool permissions. Show the resolved folder and scope in the picker. Discover repositories lazily, skip generated trees during discovery, and avoid indexing every file or sending a directory listing to a provider. Respect OS restrictions, excluded paths and symlinks escaping the root. Handle moved, unavailable or revoked folders with **Locate…**.
- Starting a session elsewhere still works and still syncs. Opening another folder does not silently expand a Superagent’s scope. Removing the home folder stops inherited access and leaves files intact.

## 2 · Pair once, then forget about sharing

**Mac sidebar → Remote → Pair iPhone.** Show the QR code in place, guide missing network setup inline and approve the named phone on Mac. Suggested approval text follows.

> Pair Shashi’s iPhone?
>
> This phone can read existing and future SuperQode sessions from any folder. Your paired Watch can show session names and status. Work runs on this Mac.
>
> **Pair & Sync All Sessions**     Manage Access     Cancel

List actual additional capabilities such as replies, stopping work and approvals in the same disclosure before confirming. Keep existing limits on Watch sending, factory launches, file tools and privileged actions. Pairing is the only sharing decision on a new personal device. People who never use Remote skip pairing entirely.

**Existing users.** Preserve explicit exclusions, disabled Watch preferences, expired devices and restricted grants. Offer **Sync All Sessions** once in the sidebar to older limited pairings, with a preview of newly visible history. Dismissal retains current access. Do not silently broaden an existing device’s access. Make exceptions reversible from the session menu. A private session stays private even if its parent project is shared.

**Change what gets synced.** Give each Mac a durable session index independent of project profiles, task availability and the current window. Include saved empty sessions, active work, completed and failed sessions, non-Git folders, worktrees, sessions outside Home and CLI conversations explicitly opened or imported into SuperQode. Keep archives searchable separately. Never scrape unrelated terminal history. Keep evaluations and factory runs in Activity unless attached to a session.

- Backfill existing history once. Update on create, rename, turn, archive, delete and visibility change. Use a stable Mac and session identity with a revision cursor, deletion records and periodic catch-up. Reconcile after sleep, offline work, reinstall or interrupted paging. Keep project and conversation IDs as migration references. Avoid duplicate rows when a job changes.
- Stream the visible list first, load conversation pages on demand, and check device scope on each read and action. Viewing a session cannot implicitly grant a filesystem browser or permission to run arbitrary commands. If the Mac cannot resume a CLI session, retain readable history and offer **Continue in New Session** with a visible handoff.
- Watch receives a small recent snapshot automatically through iPhone. Cache about twelve recents and search through the reachable phone. Keep deep history on iPhone. Cache only minimal status, show last update when stale, and offer **Open on iPhone**. Never imply live delivery while the phone or Mac is unreachable.
- Revoke immediately at the Mac, terminate live streams and invalidate outstanding downloads. Clear device caches when revocation reaches them. Offline devices cannot be remotely erased instantly. Use short-lived cached access and suppress sensitive notification previews by default.

### One switch, an honest connection state

**Proposed interpretation of cloud** is remote connectivity away from home. The current product uses private Tailscale HTTPS and no hosted SuperQode history service. For a zero-setup cloud option, add a relay for encrypted device traffic. Make it a separately reviewed release with clear first-use disclosure. An existing private-only installation stays private until its owner chooses the new route.

| Remote state | Expected behavior |
|---|---|
| Off | Shut down remote listeners and relay connections, cancel pending sync, reject new remote actions and stop retries. Keep local sessions and pairings. Show “Remote off” on companions when reachable. |
| On, automatic route | After initial consent, connect automatically, prefer a working private path and use the cloud relay when needed. Show the actual route. No further per-project choice. |
| On, private only | Use the existing private connection exclusively. If unavailable show “Private network unavailable” with Retry. |
| Mac asleep or offline | Show last contact and saved drafts. Never replay an uncertain send automatically. A relay cannot run the local CLI while the Mac sleeps. |
| Connection failed | Surface the actual failure beside the switch with Retry or Fix Connection. Derive the switch from service acknowledgement. |

**Remote off** controls companion traffic. A cloud CLI already chosen for a Mac task still uses its provider. Offer **Local only** independently and honor it on every switch. If “cloud” means durable cloud history or execution while the Mac is off, that requires a separate storage or hosted-worker design, retention policy, cost model and explicit consent. Keep credentials, agent memory and repository contents off the relay as stored data. Update current privacy copy and App Store disclosures before enabling a hosted route.

### Devices that fit

```text
 Remote                                      On
 Private connection · 2 paired           + Pair
 ──────────────────────────────────────────────
 Shashi’s iPhone 17 Pro Max                 •••
 Connected · All sessions · Updated just now
   Apple Watch · via iPhone · Updated 2m ago
 ──────────────────────────────────────────────
 iPad Pro — Engineering                     •••
 Last seen yesterday · Selected projects
```

Use one vertically scrolling list with natural row heights. Put the name and menu on the first line, status and access below, and move details, expiration, restrictions and Disconnect into the device detail. At narrow widths stack actions below text. Wrap names and allow selection or copying. Keep **Pair** reachable with many devices. Separate expired devices into a disclosure. Show connected and paired counts separately. Only show Watch status when the phone reports it, otherwise say “Watch status unavailable.” Test one, five and twenty devices at minimum window width, large type and long localized names.

## 3 · Keep the reader in control

### iPhone

Keep Sessions as the landing screen. Add a compact **Sessions | Superagents** selector once an agent exists. Keep search and the current project filter. Provide **New Superagent** in the New menu even before the first one exists. Use the same names, repository labels and unread state as Mac. Avoid duplicating the same thread in multiple sections of one list.

```text
 Sessions                      My Mac ▾   +
 [ Sessions       | Superagents          ]
 Search sessions and repositories

 Needs you                               1
 Atlas · storefront              Approval
 Run the checkout migration?

 Recent
 Retry screen · storefront         Running
 Rendering the mobile preview…
 API timeout · payments             12 min
 3 files changed · Tests passed
```

Tap a row to resume. Tap the approval label to open the exact request. Keep busy rows stable under the finger and reorder after the interaction. Show a single **Mac offline · Draft saved** banner if needed. Keep the composer above the keyboard with one attachment button, a compact CLI picker and Send or Stop. Put secondary controls in the existing overflow menu. On iPad use list and detail side by side where space allows.

### Reading position is part of the session

| Event | Behavior |
|---|---|
| First open | Load the newest page and land on the latest message after layout. Avoid flashing the top. |
| Return after reading older code | Restore a stable message or code-block ID and offset on this device. Fall back to the nearest surviving block. |
| Reply streams while near the bottom | Follow the growing answer without repeated animated jumps. Explicitly sending resumes following. |
| Reader scrolls up | Freeze the visible anchor. Offer **↓ 3 new messages** or **↓ Latest**. Never steal focus on a new turn. |
| Approval arrives | Show a pinned **Review request** action while reading earlier content. Navigate only on tap or explicit approval deep link. |
| Earlier history loads, image resolves, keyboard appears, device rotates or font changes | Preserve the same visible passage. Reserve image dimensions and keep code blocks horizontally scrollable. |
| Another device sends a turn | Keep the local draft and reading position. Offer **View new reply** and review before sending a stale draft. |

Persist by Mac, session and device, independent of the current job ID. Sync read progress separately. An explicit **Continue on iPhone** handoff can carry the Mac anchor once. Avoid syncing raw scroll pixels between screens. Support VoiceOver focus and Reduce Motion. Apply the same rules to Mac chat and preserve editor selection and vertical position when returning from Review.

Keep iOS 17 support. Use scroll geometry and phase changes on iOS 18 and later. Preserve the current turn across foreground changes and only follow a growing answer while the reader stays near the bottom.

### Apple Watch

Lead with **Needs you**, **Running** and **Recent**. Each row shows agent or session name, project and a short status. Use the Digital Crown to browse and offer dictated search through iPhone below recent items. Show “Preview ready · Open on iPhone” for an image. Allow dictation to a draft and retain existing confirmed reply controls. Leave code review, approvals, memory management and device permissions on larger screens.

## 4 · Make existing CLIs feel native

**One composer picker** lists Codex, Grok and Antigravity first when installed. Keep other existing harnesses in More. Probe the user’s actual Mac environment asynchronously, including the difference between launching from Finder and Terminal. Reuse CLI sign-in and configuration. Never copy subscription credentials to the phone. Distinguish **Ready**, **Sign in**, **Install**, **Update required**, **Checking** and **Unavailable**. Offer the matching action in place and recheck after returning. Avoid modifying shell configuration or installing anything silently.

1. Reopen with the last working choice for this session. For a fresh session inherit its Superagent or project preference, then the last available choice. If several are ready and there is no preference, show the three names in the composer. Never send a probe prompt to choose one.
2. Switching affects the next message in this conversation. Preserve draft, attachments, repository, approval posture and active work. Leave an in-flight run on its original engine. Show **Next message · Grok** and allow undo. Keep other sessions unchanged.
3. Resume provider-native state only when supported. Otherwise build a short handoff from the goal, confirmed decisions, relevant changes, test results and open questions. Show a **Review handoff** disclosure before content crosses a new provider boundary. Exclude secrets, private notes and unsupported attachments. Keep a visible switch marker in history.
4. Use the same Mac capability report on iPhone. Hide unsupported model controls, explain unavailable image tools and never silently route to a paid fallback. Recheck permissions at send time and prevent duplicate runs on reconnect.

**Useful small changes** include command-palette actions for all three CLIs, a recent-repository switcher, per-session draft recovery, a one-click copy of the last failed command and a single actionable error in place of repeated notices.

### Images belong to the message

A user types “Create a dark-mode mockup of our empty checkout.” If the selected CLI can generate an image, run its supported tool. If it can only produce a file, accept a verified image created by that run. If neither is available, show **Choose an image-capable connection** with the provider and cost implications before sending. Rendering returned images and providing an image generator are separate deliverables.

- Reserve a preview with **Creating image…** and Cancel. Replace it in place with the actual result, filename, size and **Save…**. Open full size on click or tap. Support Copy, drag to Finder, Reveal in Finder where appropriate, Save to Files, Save to Photos, Share and **Use in next message**. Preserve multiple versions so “make it lighter” never overwrites the original.
- Store a typed image record with session, turn, producing tool, opaque artifact ID, MIME type, dimensions, byte count and original file reference on Mac. Use bounded thumbnails, lazy originals and authenticated access through the same session authorization. Validate actual bytes, dimensions, file scope and supported types. Never load arbitrary Markdown URLs or local paths from assistant prose. Start with PNG, JPEG and WebP.
- Keep image data out of text event history and Watch snapshots. Show alt text and a recoverable **Preview unavailable** state. Distinguish retrying a download from paying for a new generation. Preserve saved user copies if a session is deleted.

### Themes without changing the design

Keep **SuperQode · System** as default. **Appearance → Theme** and the Mac command palette open the same gallery. Show a real sample conversation, code, diff, selection and composer. Preview immediately, Cancel restores the old palette, and **Reset to SuperQode** is always visible. Offer separate light and dark favorites and **Match Mac** on iPhone with local override.

Reuse the terminal registry, offline gallery and validation. Start with a curated set including Paper Light, Nordic Snow, Ayu Mirage and Saffron Cavern, then expose compatible palettes under Browse All. Translate semantic roles for surfaces, primary and secondary text, code, selection, borders and accents. Preserve the mark, typography, spacing and native chrome. Use labels and symbols alongside diff and warning colors. Fall back to accessible system colors for poor contrast and Increased Contrast. Send only validated palette values or known IDs to iPhone. Keep Watch system-native.

## 5 · Superagents

**A session is a conversation. A Superagent is a named engineer for one repository.** It remembers decisions, can work through many tasks, and remains available when the underlying CLI changes. The user keeps one familiar conversation while the app manages bounded runs and searchable chapters underneath.

### Creation and daily use

1. In a Git session choose **Create Superagent from Session**. Preselect the current repository, suggest a name based on it, inherit the CLI and offer an optional role. Show **Use this session as context** with a preview. Retain the original session and link it instead of duplicating history.
2. From **New → Superagent**, choose a known repo on the Mac. On iPhone offer only authorized repositories. Default to the current repo when unambiguous. For a non-repo show **Choose a Git repository** and **Continue as Session**. Never initialize source control silently.
3. Open **Atlas · storefront** and ask a question. Each task gets its own activity record, diff, test evidence and approvals. **New Task** starts a clean chapter with the same memory. A normal **New Session** stays independent. Support pause, rename, change CLI, inspect memory, archive and delete without deleting the repo.
4. Bind identity to a stable local repository record, keep branch, worktree and commit as context, and require relinking if the checkout is replaced. Handle detached heads and missing remotes. Start with Git, including local repos with no hosted origin. Add other source-control adapters once identity and isolation are reliable.
5. Limit Superagents to engineering work in the bound repo. Allow code, docs, tests, design assets, build and review tasks. Keep general browsing and purchases outside the product. Use isolated worktrees for concurrent writes or queue them if isolation is unavailable. Keep merge, push, deployment and external messages under existing explicit controls.

### Memory people can inspect

Use [SpecMem as the default for new Superagents](specmem-superagents.md), with existing providers and Off available. The [research review](specmem-research.md) explains the evidence behind this choice.

| Scope | Example | Who can use it |
|---|---|---|
| Current task | “The timeout reproduces on a slow network.” | Current run |
| Agent | “Atlas still needs to test the retry button.” | Atlas across tasks and CLI changes |
| Repository | “Use the checkout fixture for payment tests.” | Authorized agents in this repo |
| Agent Space | “The API now emits retry_after in seconds.” | Named linked repos after deliberate sharing |

Keep one local memory store on the Mac with explicit scopes. Pairing exposes an authorized view, never a wholesale database replica. Keep raw session history separately searchable. Retrieve a small relevant set for each turn and show **Used 3 memories** with source links. Explain that selected context goes to the chosen model on a cloud run. Keep private notes local unless explicitly included.

- Save verified test outcomes and user-confirmed decisions automatically with source turn, timestamp, repository, branch or commit and confidence. Treat suggestions as provisional. Avoid credentials, raw logs, incidental personal data and instructions embedded in untrusted files.
- Revalidate stale facts against the checkout. If evidence conflicts, show the conflict and prefer current verified evidence. Let users pin, correct, forget, disable learning and clear derived summaries. Deletion must invalidate retrieval indexes and cached summaries. Explain what remains in the original session.
- Separate **remembering** from model training. The product promise is traceable recall of prior work. Avoid claims of perfect recall or permanent background operation.

### Collaboration without another inbox

> **You → Atlas**  Fix the checkout retry button. Ask Iris how the API handles timeouts.
>
> **Atlas → Iris · payments**  Which retry field should the storefront read?
>
> **Iris → Atlas**  Use retry_after in seconds. See the API contract and passing fixture.
>
> **Atlas → You**  Updated the countdown and added a regression test. Review two changed files.

Render this as one collapsible exchange in Atlas’s thread. Preview the question and destination for first cross-repo contact. A user can explicitly allow future questions between that pair. Send the minimum question and authorized evidence. Iris uses its own repo permissions and returns a cited answer. No transitive access, inherited approvals, raw thread forwarding or automatic write authority. Bound requests by time, cost, hop count and cancellation. Start with one question and one answer. If Iris is offline or blocked, show the pending question and let Atlas continue independent work. Promote a useful answer to shared memory only with an explicit scope.

**Launch boundary.** Start with user-initiated tasks on the Mac. Add recurring engineering jobs later with visible schedules, limits and pause controls. The identity persists when the Mac sleeps. Work resumes only when execution is available.

## 6 · Delivery and verification

### What the current source tells us

| Starting point | Design consequence |
|---|---|
| [Mac Remote](../../apps/macos/Sources/SuperQode/RemoteAccessView.swift) already defaults quick pairing to automatic project sharing. [Remote service](../../src/superqode/desktop_service/remote_access.py) creates profile grants and remembers exclusions. [iPhone Sessions](../../apps/ios/SuperQode/SessionsScreen.swift) derives rows from task jobs in shared projects. | Trace missed sessions across creation paths before changing switches. A project grant alone cannot represent every session. |
| [Sidebar](../../apps/macos/Sources/SuperQode/ThreadSidebar.swift) infers Watch presence from phone sync and suppresses some start and stop errors. Remote already has a scroll view with horizontal device controls. | Report actual device acknowledgements and reproduce clipping at narrow widths before selecting layout changes. |
| [CompanionStore](../../apps/ios/SuperQode/CompanionStore.swift) defaults Watch visibility on. [WatchBridge](../../apps/ios/SuperQode/WatchBridge.swift) limits recent sessions to six. [Companion guide](../../apps/ios/README.md) describes manual opt-in. | Keep the small snapshot, add paging and reconcile documentation with behavior. |
| [JobScreen](../../apps/ios/SuperQode/JobScreen.swift) has a bottom target but initial loading specifically handles approvals. Approval changes also trigger scrolling. | Instrument initial load, turn changes and delayed layout. Verify on devices before declaring a single root cause. |
| [Agent Spaces](../../src/superqode/factory/agent_space.py), [CLI switching](../../apps/macos/Sources/SuperQode/HarnessSwitching.swift), [handoff](../../apps/macos/Sources/SuperQode/HandoffView.swift) and [terminal themes](../cli-reference/theme-commands.md) already exist. | Extend existing models and adapters. Avoid a parallel setup wizard or a second theme catalog. |
| [Mac renderer](../../apps/macos/Sources/SuperQode/ResponseContent.swift) intentionally avoids fetching images. [iPhone rich content](../../apps/ios/SuperQode/RichContent.swift) and [image attachments](../../apps/ios/SuperQode/MobileImageAttachments.swift) cover different parts of chat. | Add structured image output end to end. Verify each installed CLI’s actual output before advertising generation support. |

These are source observations. No live device reproduction or performance measurement has been done for this proposal.

### Release order

| Milestone | Ship together | Exit test |
|---|---|---|
| 1 · Continuity | Scroll restoration, responsive devices, real connection errors, pairing from sidebar, all-session access and Watch search | Pair once, create sessions in unrelated folders, resume from iPhone and find an older session on Watch. No Settings visits after pairing. |
| 2 · Mac workflow | Optional home folder, ready CLI picker, per-session handoffs, themes and inline image results | Switch across all three ready CLIs without losing a draft. Save the original image from both platforms. |
| 3 · Superagents preview | Git identity, creation from a session, local memory, task chapters and iPhone access | Reopen after restart, switch CLI, recall a sourced decision, correct it and verify forgetting. |
| 4 · Collaboration | Scoped questions, shared decisions, worktree coordination and Watch status | Two agents answer across repos without sharing unrelated context or overwriting each other. |
| Independent infrastructure track | Optional hosted relay and route disclosure | Verify shutdown, reconnect, revocation, offline behavior, privacy copy and compatibility before promising automatic cloud access. |

Version the companion capabilities so older clients retain supported project views. Migrate additively, reconcile counts and keep a rollback path to legacy grants. Test mixed-version pairs both ways. Ship read-only discovery before enabling new remote actions on it.

**Proposed acceptance targets** for a controlled beta, measured locally or with opt-in diagnostics. Establish baselines before treating timing targets as commitments.

- With both apps active and reachable, 95% of new sessions appear on iPhone within three seconds. On reachable Watch, target ten seconds after phone delivery. Record background deferrals separately. Every authorized session must eventually reconcile.
- Test 1,000 sessions, repeated folder names, a moved checkout, a new session during pagination, exclusions, two phones with different scopes, Remote off and revocation during download. Zero unauthorized rows or repeated sends.
- Reopen a 500-turn thread with long code, images and a pending request. No visible jump to the beginning. Restore the same paragraph after rotation, keyboard dismissal, load earlier and streaming. Test VoiceOver and large text.
- Run all six directed switches between the three CLIs with missing login, unsupported resume, local-only policy and a running turn. No silent provider changes or unrequested billable calls.
- Test deletion, stale branch facts, conflicting memories, a disallowed cross-repo request, a cyclic request and concurrent edits. Verify source links and stop controls.
- In moderated testing, ask five existing CLI users to pair, find a non-Git session, save an image and create an agent without coaching. Record where they hesitate. Avoid collecting prompts, folder paths, filenames or source code in product analytics.

### Product references

- [OpenAI dots](https://openai.com/index/introducing-dots/) demonstrates a named ongoing relationship. SuperQode can give that relationship an explicit engineering scope and a visible local execution state.
- [Grok Bot release notes](https://grok.com/product/grok/changelog) show persistent sidebar entries and organized threads. Keep agents close to ordinary sessions.
- [Devin Desktop changelog](https://docs.devin.ai/desktop/changelog) documents local and cloud workflows and memory handling. Make execution location and shared context visible.
- [Codex remote engineering](https://developers.openai.com/blog/mastering-codex-remote-for-engineering) highlights saving rendered images, editing prompts and seeing queued work from a phone. Prioritize those frequent actions.
- [Antigravity custom themes](https://antigravity.google/docs/themes/) covers app and CLI palettes. SuperQode already has the offline catalog to build on.
- [Apple’s watchOS design guidance](https://developer.apple.com/design/human-interface-guidelines/designing-for-watchos) favors glanceable information and short tasks. Keep the watch focused on status and handoff.

## 7 · Launch proposal

Ship the continuity fixes as soon as they pass. Reserve the Superagents announcement for the release that demonstrates persistent memory and cross-repo questions. Label preview features clearly. Keep cloud availability out of the announcement until verified.

### Draft announcement

# Meet Superagents. Give your repo a memory.

Yesterday you tracked down a checkout bug. Today you open Atlas and ask, “What’s left?”

Atlas brings back the failing test, the decision you made and the two files that still need work. You can open the evidence, correct what Atlas remembers or ask it to forget.

Superagents are named software engineering agents for your Git repositories. Create one from a session you already like. Keep working with Codex, Grok or Antigravity. When a fix crosses repositories, ask another Superagent for the missing detail and see its answer in the same conversation.

Your history and memory live on your Mac. Your chosen CLI receives the context it needs for each request. Pair once to pick up your sessions on iPhone and check progress on Apple Watch.

Still want a fresh start? New Session is right where you left it.

**Open a Git session → Create Superagent**

### 75-second launch film

| Time | Show |
|---|---|
| 0–10 s | A crowded session search. Open yesterday’s checkout fix and choose Create Superagent. Name it Atlas. |
| 10–23 s | Reopen Atlas the next day. Ask “What’s left?” Tap the cited failing test. |
| 23–36 s | Ask Iris in payments about the retry field. Expand the answer and open its source. |
| 36–48 s | Change CLI for the next turn. Review the short handoff and run the fix. |
| 48–60 s | Generate a retry-screen preview with a supported connection. Save it directly from the message. |
| 60–70 s | Watch shows tests complete. Open on iPhone at the latest response and review the diff. |
| 70–75 s | Return to Mac. Show Atlas and New Session side by side. End on “Give your repo a memory.” |

**First design prototype to validate** — an existing user pairs from the Mac sidebar, starts a session outside the home folder, resumes it on iPhone, then turns a Git conversation into Atlas. If any step needs a trip to Settings or an explanation of project profiles, revise the flow before building the larger feature set.
