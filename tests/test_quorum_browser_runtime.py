"""Replay Chrome event traces through the generated Python browser fixture."""

import json
import runpy
import pytest
from superqode.quorum.scaffold import scaffold_qa_stack


@pytest.mark.parametrize("scenario", ["download", "aborted-fetch", "broken-download"])
def test_generated_fixture_distinguishes_downloads_from_network_failures(tmp_path, scenario):
    written = scaffold_qa_stack(tmp_path, stacks=["web", "pact", "perf"])
    for name in written:
        source = (tmp_path / name).read_text()
        if name.endswith(".py"):
            compile(source, name, "exec")
        assert not any(token in source for token in ("npx", "setup-node", "npm install"))
    counters = runpy.run_path(str(tmp_path / "e2e/supergauge_fixture.py"))["counters"]

    def event(method, **params):
        return {"message": json.dumps({"message": dict(method=method, params=params)})}

    url = "http://example.invalid/report"
    events = [
        event("Network.requestWillBeSent", requestId="1", request={"url": url}),
        event("Network.loadingFailed", requestId="1", errorText="net::ERR_ABORTED"),
    ]
    if scenario != "aborted-fetch":
        events.extend(
            [
                event("Page.downloadWillBegin", guid="a", url=url),
                event(
                    "Page.downloadProgress",
                    guid="a",
                    state="completed" if scenario == "download" else "canceled",
                ),
            ]
        )
    stats = counters(events, [{"level": "SEVERE", "source": "javascript"}])
    assert stats == dict(
        page_errors=1, console_errors=0, failed_requests=int(scenario != "download")
    )
