# App Store submission

This is the working checklist for submitting the SuperQode iOS companion, version 0.2.2 (build 13), bundle ID `dev.superqode.companion`. Nothing here uploads or publishes the app. Signing and upload are done by hand in Xcode and App Store Connect.

## Before you upload

| Item | State |
| --- | --- |
| Toolchain | Xcode 26 or newer with the iOS 26 SDK. App Store Connect has required it for uploads since 28 April 2026. |
| Deployment target | iOS 17.0 for iPhone and iPad and watchOS 10.0 for the paired Watch app. |
| Version | `MARKETING_VERSION = 0.2.2`, `CURRENT_PROJECT_VERSION = 13`. Raise the build number for every new upload. |
| Encryption | `ITSAppUsesNonExemptEncryption = NO` in `Resources/Info.plist`. The app uses only Apple's HTTPS and Keychain. |
| Privacy manifest | `SuperQode/PrivacyInfo.xcprivacy` declares UserDefaults (reason `CA92.1`), no tracking and no collected data. |
| Permissions | Camera only, requested when Scan is tapped. Photos use the system picker, which needs no permission. |
| App icon | Committed 1024 px PNGs without alpha: light (black field), dark (deep plum field) and tinted (grayscale). No build script generates icons. |
| Third-party logos | Not shown. `SQGenericHarnessIcons` is `YES` in `Resources/Info.plist`, or the build uses the `STORE_GENERIC_HARNESS_ICONS` Swift flag, so harnesses the user connected on the desktop render with a generic symbol. Set the key to `NO` (and omit the flag) to show the bundled logos instead. |
| Privacy and support | In-app links in Settings, Help & about and in the Get started guide: https://superqode.dev/privacy and https://superqode.dev/support. Publish both pages before submitting; the text is in `store/privacy.md` and `store/support.md`. |
| Feature list | The in-app feature list ("On this iPhone" / "On this iPad") shows only workflows this device can use. Desktop-only work is described as staying on the desktop. |
| Apple trademark compliance (5.2.5) | Subtitle and Keywords contain no Apple product names ("Mac", "iPhone", "iPad") and no possessive Apple trademarks ("Mac's"). Compatibility with macOS is stated strictly referentially in the Description. |

## Signing and upload

1. Open Xcode → Settings → Apple Accounts and confirm access to the team that owns the approved app.
2. Use the existing SuperQode listing in App Store Connect and prepare version 0.2.2.
3. Check the identifiers and App Store profiles for the iPhone app `dev.superqode.companion` and its embedded Watch app `dev.superqode.companion.watchkitapp`.
4. Open `apps/ios/SuperQodeCompanion.xcodeproj`. Use the same team for SuperQodeCompanion and SuperQodeWatch under Signing & Capabilities.
5. Check that the marketing and build versions match across both targets. Keep automatic signing enabled.
6. Choose Any iOS Device (arm64), then Product, Archive. Or run `bash apps/ios/scripts/archive.sh --team YOURTEAMID --allow-provisioning`.
7. In Organizer, select the archive, Validate App, then Distribute App, App Store Connect, Upload.
8. When the build has processed, add it to TestFlight for an internal test on a real iPhone paired with a real Mac. Then attach it to version 0.2.2 and Submit for Review.

## App information

| Field | Draft |
| --- | --- |
| Name (30) | SuperQode |
| Subtitle (30) | Private coding agent companion |
| Category | Developer Tools (secondary: Productivity) |
| Price | Free, no in-app purchases |
| Copyright | 2026 Superagentic AI |
| Support URL | https://superqode.dev/support |
| Privacy policy URL | https://superqode.dev/privacy |
| Marketing URL | https://superqode.dev |
| Contact email | info@super-agentic.ai |

Promotional text (170):

> Continue coding sessions, launch authorized Software Factory trials, and dictate updates from your wrist. Runs privately on your workstation over Tailscale.

Keywords (100):

> coding,agent,harness,developer,code review,evaluation,factory,remote,tailscale,ai,llm,local,git

Description:

> SuperQode is the mobile companion to SuperQode for macOS. Pick up your coding work from anywhere: start a task, follow an agent's live plan and timing as it works, approve or deny the exact action it asks for, inspect changed files, steer it, or stop it.
>
> Your workstation does the work. Projects, provider keys and job history stay on your desktop. The mobile app connects directly to it over your own Tailscale private network. SuperQode runs no cloud relay for your prompts, files or results.
>
> What you can do on the go:
> - Code and plan: start a conversation with any harness and model you have shared, follow live agent plans, elapsed time and token usage, attach project files and screenshots, and copy prompts or answers with one tap.
> - Review and undo: inspect per-turn changed files, read working-tree and branch diffs, leave line-bound feedback, stage reviewed files with permission, or undo a sealed turn.
> - Start authorized trials on your Mac, inspect Factory runs, SuperGauge verification verdicts, acceptance check traces and candidate diffs, and decide pending human workflow gates.
> - Evaluate and optimize: run a bundled evaluation suite, compare baseline and candidate results task by task, or stage an optimization run within explicit budgets.
> - Keep track: live activity, approvals, task queue, checkpoints, file editing and WorkOrders from the same workspace.
>
> Private and in your control:
> - Pairing uses a one-time invitation you approve on the desktop.
> - Each device gets its own grant, which expires after 30 days and can be revoked at any time.
> - Drafts stay protected on the device and are excluded from backups.
> - Choose Local only when you want a verified local model to do the work.
>
> Requires SuperQode for macOS with Private remote access turned on, and Tailscale on both devices. Cloud models receive prompts from the providers you configure on your desktop. Not paired yet? Tap "Explore the app with sample data" to look around.

What's New (0.2.2):

> - The Native list shows SuperQode harnesses only. Workbench is recommended. SystemOne, Core, PiPy, RLM, No-Tool, Apple on-device, CodeGem, and Silicon follow.
> - New projects you open on the Mac show up on the phone automatically and start on Workbench.
> - Installed CLIs that already have a subscription stay on the CLIs tab.
> - Agent activity stays folded. Tap the arrow above the message field to see what the agent is doing.
> - If a run stops without an answer, the reason appears in the reply, including a quota or rate-limit message.
> - Changing harness updates the thread and names the harness the next message will use.
> - Send stays on the keyboard while you type. On Apple Watch, speak a prompt and tap Send without scrolling past the reply.

## Age rating

Answer the questionnaire for what the app does: no advertising, no user-to-user messaging, no unrestricted web access, no gambling, no mature content of its own. Conversations show text produced by models the user configured on their own Mac. Answer the generative AI question honestly for that, then review the rating App Store Connect proposes before you accept it.

## App Privacy (nutrition label)

Choose **Data Not Collected**. The developer receives no data from the app. The iPhone connects directly to the user's Mac. Optional Watch sharing sends session summaries and, if enabled, factory names, goals and progress to the paired Watch and brings dictated text back to the phone. Any cloud model is the user's own provider account, configured on the Mac, and is not a service the app sends data to. There are no analytics, ads or tracking SDKs, and no third-party packages.

## Review notes

Paste into App Review Information, Notes:

> SuperQode controls coding sessions running on the user’s Mac. The iPhone or iPad connects to the Mac over the user’s own Tailscale network. SuperQode has no hosted account service.
>
> The optional Watch companion uses the paired iPhone. With a connected Mac, tap the Mac name in Sessions on iPhone and turn on Show recent sessions. The Watch can save a dictated reply as an iPhone draft. Running a reply requires a separate opt-in, confirmation on the Watch and a completed Code session with the same Mac connection. Keep the iPhone reachable and unlocked for these requests. Show factories on Watch is optional. Trial launches require permission for the saved revision on the Mac in Settings → Remote → Factory trials. The offline sample does not enable Watch sharing.
>
> To review without a paired desktop: on the first screen, scroll down and tap "Explore the app with sample data". Explore mode is clearly labelled, runs offline with built-in sample data, and cannot start real work. Suggested path:
> 1. From Sessions, choose Browse all projects and older sessions and open the "SuperQode Studio" sample workspace.
> 2. Tap New thread to see the composer, the harness and model picker, and the Code, Plan and Chat modes.
> 3. Open a sample conversation to see streamed output, live agent plan checklist, per-turn changed files, timing/usage stats, a code diff and an action waiting for approval.
> 4. Open Factories, inspect the sample run and its SuperGauge evidence. Tap New trial to see the read-only sample composer. Evaluation comparisons are in Harness Lab.
> 5. Tap the Mac name in Sessions to see the connection, appearance, data controls and the privacy and support links.
> 6. Tap the grid button in Explore to see the complete list of supported mobile workflows.
>
> Real use needs SuperQode for macOS with remote access enabled in Settings → Remote and Tailscale on the phone and Mac. The camera is used only to scan the pairing QR code shown on the desktop. A screen recording of pairing and running a task is available on request, and we can join a call if that helps.
>
> Harness names are shown only for tools the user has installed and connected on their own workstation, to identify them.

No demo account is needed: the app has no sign-in. Leave "Sign-in required" unchecked.

Demo video: record about 60 to 90 seconds on a real device, showing the Mac creating an invitation, the iPhone scanning it, the Mac approving the iPhone, then a task started on the phone appearing on the Mac with an approval. Upload it as an unlisted link and paste the link into the review notes, or send it when App Review asks.

## Screenshots

App Store Connect needs these sizes. Each can have up to 10 screenshots; 3 to 6 is a good set.

| Display | Device to capture on | Portrait size |
| --- | --- | --- |
| iPhone 6.9" (required) | iPhone 17 Pro Max, 16 Pro Max or 15 Pro Max (or Simulator) | 1320 x 2868 (1290 x 2796 also accepted) |
| iPad 13" (required while iPad is supported) | iPad Pro 13-inch (M4 or M5) or iPad Air 13-inch (or Simulator) | 2064 x 2752 (2048 x 2732 also accepted) |

Smaller iPhone and iPad sizes are scaled from these automatically.

Screens to capture, in this order. Use dark appearance for most, and one in light:

1. Sessions with an active run, project labels and recent work.
2. Conversation: an agent's answer with highlighted code and a diff.
3. Approval: an action waiting for approval with Approve once and Deny.
4. New thread: the harness and model picker open.
5. Harness lab: evaluation results comparing baseline and candidate.
6. Pairing with Scan QR code.
7. Explore with coding, review and evaluation tools.

Tips: use real projects or the sample workspace with clean names. Explore mode shows an "Explore mode, sample data" label; that is accurate, but captures from a real paired Mac look better. In Simulator, run `xcrun simctl status_bar booted override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3` for a clean status bar, then File, Save Screen (Cmd+S).

The CI workflow `Private iOS companion` captures pairing, Sessions (dark and light), conversation, evaluation and Factories screens at 1206 x 2622 (iPhone 6.3"). Those are useful for checking layout, but they are not an accepted upload size.

## After approval

- Choose manual release, so you can publish the website pages and release notes first.
- Tag the release in this repository and note the App Store version in `CHANGELOG.md`.

## Watch release checks

Configure signing for both targets on the same team. The embedded Watch app uses the phone bundle ID plus .watchkitapp. Refresh the screenshots for Sessions, Factories, Explore and the Watch before submission. Check opt-in, a locked phone, a stale turn, approval on iPhone, revocation, reconnect and duplicate delivery with physical devices. No Watch actions should run during sample mode.
