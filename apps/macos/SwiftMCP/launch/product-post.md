# Seven MCP tools showed up. What actually works?

*Product post draft · Hold for the Mac release*

The first time we ran SuperQode’s new MCP inspection against our public service, it found seven tools, three prompts and two resources. It also found a problem. The client couldn’t read a Server Card at the expected address.

The tools were still there. The overview loaded. A prompt accepted our argument and returned it in the right place. The missing card mattered because a client looking for a description of the service before connecting would come away empty-handed.

That’s the kind of detail we wanted to see before asking someone else to debug a connection.

## Try the check on a Mac

Open **MCP** in the packaged SuperQode Mac app and choose **Run inspection**. The Mac starts a local MCP task and checks our public endpoint. You can follow the task ID, cancel a check in progress or copy the finished report.

Expand **Catalog details** to see the actual tool names, prompts and resource addresses. Here’s what three of the checks tell you.

- **Prompt expansion.** The client supplies a constraint to the harness comparison prompt and checks that it appears in the returned message. No model needs to answer it.
- **Apps document.** The client retrieves the overview card through the SDK and checks its content. The HTML never runs on your Mac.
- **Server Card.** The client compares the published description against live discovery. If the card is unavailable, the report says so.

On macOS 26 and later, SuperQode also checks which tool schemas Apple’s Foundation Models adapter can convert. That’s useful when planning an on-device workflow. It doesn't predict how well a model will choose a tool.

## Bring it into another MCP host

Select **Copy stdio config** and add the entry to an MCP client you use. The bundled Swift server exposes a single read-only tool, `inspect_superqode`. After a run, the client can read the latest report or request just its warnings.

The inspector targets SuperQode’s public service. It doesn’t open your project, run a model or send your source code. Task state belongs to the local process and ends with that session.

The inspection panel requires the packaged app on macOS 15 or later. The existing hosted catalog and query editor remain available on macOS 14.

[Open the SuperQode hosted protocols guide](https://docs.superqode.dev/integrations/hosted-protocols/)
