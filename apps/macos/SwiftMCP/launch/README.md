# Show a live MCP inspection in 90 seconds

**Audience** Developers who have connected an MCP server but still need to know which parts actually work.

**Opening line** “Seven tools showed up. Can the client actually read the resources and expand a prompt? Let’s check.”

## Before recording

Use a packaged Mac build on macOS 15 or later. For Foundation Models schema conversion, use macOS 26 or later. Close private projects and keep notifications off screen. Use a working network. Rehearse once, then allow at least a minute before recording. Opening the panel and running an inspection can use the entire ten-request anonymous allowance. Run the terminal demo separately. The new Server Card needs a separate backend rollout. Avoid a claim of full compatibility if any check is missing.

| Time | Show | Say |
|---|---|---|
| 0–12 s | Open MCP, point to the SDK label and live tool count. | “This is the public SuperQode service. I haven’t opened a repository or picked a model.” |
| 12–30 s | Click **Run inspection** and point to the task ID. | “The Mac starts a local MCP task. It checks what the server can return and follows progress until the report arrives.” |
| 30–50 s | Expand **Catalog details**. Point to one resource and the prompt check. | “The client read the overview and verified that a prompt actually included its input. It retrieved the Apps document without running the HTML.” |
| 50–65 s | Show one warning if present, then **Copy report**. | “A completed task can still find a problem. I can send this summary to the maintainer.” |
| 65–80 s | Click **Copy stdio config**. Show the command and `--serve` in a scratch editor. | “Another MCP host can run this same check through the bundled Swift server.” |
| 80–90 s | Return to the report. | “Try it on a Mac. Start with the public endpoint, then look at the compatibility tests.” |

## Terminal version

Run from the repository root. Pass the path to a test bundle or omit it for an installed build.

```bash
python3 apps/macos/SwiftMCP/launch/demo.py /Applications/SuperQode.app
```

The terminal demo prints actual updates. A short task may finish too quickly for a live cancellation. For a second take, add `--cancel` to stop on the first update and check that the process exits cleanly without reporting success. For an offline recording after dependency setup, run `apps/macos/SwiftMCP/check.sh` and label the output **local test server**.

## Short launch post

Can your MCP client read a resource and expand a prompt, or does it just list tools? SuperQode for Mac runs a read-only inspection as an MCP task. Watch the progress, copy a report and reuse the same check from another MCP host. No project files or model calls needed.

## Publishing checklist

- Confirm the app version and download URL. Check that the public Server Card and discovery agree before showing a clean report.
- Publish the [product draft](product-post.md) with the Mac demo. Follow it with the [engineering draft](engineering-post.md) and the exact tested revision.
- Describe this as a check of SuperQode's public endpoint. Avoid first-adopter, generic certification, arbitrary-server support, background job recovery and interactive HTML claims.
