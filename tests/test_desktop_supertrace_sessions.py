"""Desktop turn and check traces reuse recorded events and the Factory outbox."""

import json

import pytest

from superqode.factory import supertrace_export

from test_desktop_service import desktop  # noqa: F401
from test_factory_supertrace import receiver  # noqa: F401


PRIVATE = "PRIVATE_SESSION_CANARY"


def job(service, project, identity, *, kind="task", status="completed", request=None, result=None):
    service._write(
        "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
        (
            identity,
            project["id"],
            kind,
            PRIVATE,
            status,
            json.dumps(request or {}),
            json.dumps(result or {}),
            100,
            125,
        ),
    )


def harness(service, identity, at, name, **payload):
    service.append(
        identity,
        {
            "at": at,
            "type": "harness_event",
            "data": {"event": name, "run_id": "native-1", "payload": payload},
        },
    )


def rpc(service, project, action, **params):
    return service.dispatch(
        "factory.supertrace.sessions." + action, {"project": project["id"], **params}
    )


def set_access(service, project, allowed=True):
    assert rpc(service, project, "set-access", enabled=allowed, confirmed=True) == {
        "enabled": allowed
    }


def test_bundle_can_discover_presets_without_opening_a_project():
    from superqode.desktop_service.factory_supertrace import handle

    assert handle(None, "factory.supertrace.presets", {}) == supertrace_export.presets()


def test_native_trace_reads_existing_turns_and_exports_only_metadata(desktop, receiver):
    service, project, root = desktop
    job(service, project, "first")
    job(
        service,
        project,
        "second",
        status="cancelled",
        request={"parent_id": "first", "model": PRIVATE, "harness": "workbench", "prompt": PRIVATE},
    )
    harness(service, "second", 101, "run_start", harness="workbench", prompt=PRIVATE)
    harness(service, "second", 102, "model_request", request_id="one", model=PRIVATE)
    harness(
        service,
        "second",
        105,
        "model_result",
        request_id="one",
        usage={"input_tokens": 9, "output_tokens": 2},
    )
    harness(
        service, "second", 106, "tool_call", call_id="tool", tool_name=PRIVATE, arguments=PRIVATE
    )
    harness(service, "second", 109, "tool_result", call_id="tool", success=False, output=PRIVATE)
    harness(service, "second", 110, "run_end", status="cancelled")
    service.append(
        "second", {"type": "output", "at": 110, "data": {"text": "PRIVATE_TERMINAL_OUTPUT"}}
    )

    assert rpc(service, project, "access") == {"enabled": False}
    options = {"run": "second", "destination": "otlp", "endpoint": receiver[0]}
    for action in ("list", "inspect", "download", "preview", "enqueue"):
        with pytest.raises(ValueError, match="Enable session traces"):
            rpc(service, project, action, source="coding", **options)
    with pytest.raises(ValueError, match="Confirm"):
        rpc(service, project, "set-access", enabled=True)
    assert "PRIVATE_TERMINAL_OUTPUT" in json.dumps(service.dispatch("jobs.get", {"id": "second"}))
    set_access(service, project)
    rows = rpc(service, project, "list", source="coding", thread="first")["items"]
    assert {row["id"] for row in rows} == {"first", "second"}
    local = rpc(service, project, "inspect", run="second")
    assert local["run"]["model"] == PRIVATE
    assert local["usage"] == {"tokens_in": 9, "tokens_out": 2, "total_tokens": 11}
    assert [(row["kind"], row["started_at"], row["finished_at"]) for row in local["activity"]] == [
        ("harness", 101, 110),
        ("model", 102, 105),
        ("tool", 106, 109),
    ]
    assert "PRIVATE_TERMINAL_OUTPUT" not in json.dumps(local)
    payload = rpc(service, project, "download", run="second")["json"]
    assert PRIVATE not in payload and "PRIVATE_TERMINAL_OUTPUT" not in payload
    spans = json.loads(payload)["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert [span["name"] for span in spans] == ["invoke_agent superqode", "chat", "execute_tool"]
    assert spans[0]["status"]["code"] == 2
    assert all(span["parentSpanId"] == spans[0]["spanId"] for span in spans[1:])

    endpoint, handler = receiver
    options = {"run": "second", "destination": "otlp", "endpoint": endpoint}
    preview = rpc(service, project, "preview", **options)
    with pytest.raises(ValueError, match="Preview"):
        rpc(service, project, "enqueue", **options, digest="stale")
    queued = rpc(service, project, "enqueue", **options, digest=preview["id"])
    assert queued["source"] == "desktop-session"
    set_access(service, project, False)
    with pytest.raises(ValueError, match="Enable session traces"):
        service.dispatch(
            "factory.supertrace.send", {"project": project["id"], "delivery": queued["id"]}
        )
    with pytest.raises(ValueError, match="Enable session traces"):
        supertrace_export.send(root, queued["id"])
    assert not handler.calls
    set_access(service, project)
    handler.responses.append((200, {}))
    sent = service.dispatch(
        "factory.supertrace.send", {"project": project["id"], "delivery": queued["id"]}
    )
    assert sent["state"] == "delivered"
    assert PRIVATE.encode() not in handler.calls[0][2]


def test_vendor_session_uses_existing_tool_start_and_usage_events(desktop):
    service, project, _ = desktop
    set_access(service, project)
    job(service, project, "vendor", request={"_desktop_connection": {"runtime": "muse"}})
    harness(service, "vendor", 102, "tool_start", tool_name="read_file", tool_call_id="tool")
    harness(
        service, "vendor", 110, "tool_result", tool_call_id="tool", success=True, output=PRIVATE
    )
    harness(service, "vendor", 112, "model_result", usage={"input_tokens": 5, "output_tokens": 2})
    harness(service, "vendor", 113, "turn_complete", usage={"input_tokens": 8, "output_tokens": 2})

    view = rpc(service, project, "inspect", run="vendor")
    assert view["usage"]["total_tokens"] == 10
    assert [
        (item["title"], item["started_at"], item["finished_at"]) for item in view["activity"]
    ] == [("read_file", 102, 110)]
    data = rpc(service, project, "download", run="vendor")["json"]
    assert PRIVATE not in data and "read_file" not in data
    spans = json.loads(data)["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert [span["name"] for span in spans] == ["invoke_agent superqode", "execute_tool"]


def test_acp_v2_keeps_child_tools_separate_without_double_counting_callbacks(desktop):
    service, project, _ = desktop
    set_access(service, project)
    job(service, project, "acp", status="running", request={"harness": "acp:codex"})
    harness(service, "acp", 101, "acp_session", session_id="root", negotiated_protocol_version=2)
    harness(
        service,
        "acp",
        102,
        "acp_update",
        sessionId="root",
        update={"sessionUpdate": "subagent_update", "sessionId": "child"},
    )
    harness(service, "acp", 103, "tool_call", toolCallId="t", title="read", status="in_progress")
    for at, session, state in (
        (103, "root", "in_progress"),
        (104, "child", "completed"),
        (108, "root", "completed"),
    ):
        harness(
            service,
            "acp",
            at,
            "acp_update",
            sessionId=session,
            update={
                "sessionUpdate": "tool_call_update",
                "toolCallId": "t",
                "kind": "read",
                "status": state,
                "rawOutput": PRIVATE,
            },
        )
    view = rpc(service, project, "inspect", run="acp")
    assert view["active"] and view["run"]["protocol_version"] == 2
    assert view["usage"] == {}
    items = [item for item in view["activity"] if item["kind"] == "tool"]
    assert len(items) == 2
    assert items[0]["started_at"] == 103 and items[0]["finished_at"] == 108
    assert items[1]["agent"] == "Child agent 1" and "started_at" not in items[1]
    assert PRIVATE not in json.dumps(view["activity"])
    with pytest.raises(ValueError, match="finishes recording"):
        rpc(service, project, "download", run="acp")


def test_acp_v1_and_harness_checks_do_not_invent_activity_or_affect_factory_state(
    desktop, tmp_path
):
    service, project, _ = desktop
    set_access(service, project)
    job(service, project, "acp", result={"protocol": "ACP", "protocol_version": 1})
    harness(service, "acp", 101, "acp_session", session_id="root", negotiated_protocol_version=1)
    harness(service, "acp", 102, "tool_call", toolCallId="tool", title="read", status="pending")
    harness(service, "acp", 104, "tool_update", toolCallId="tool", status="completed")
    harness(service, "acp", 105, "usage", inputTokens=7, outputTokens=5)
    acp = rpc(service, project, "inspect", run="acp")
    assert len(acp["activity"]) == 1 and acp["usage"]["total_tokens"] == 12

    job(
        service,
        project,
        "check",
        kind="studio",
        request={"studio_plan": {"source_digest": "sha256:123"}},
        result={
            "summary": {"attempts": 1, "passed": 0, "failed": 1, "tokens_in": 10, "tokens_out": 1}
        },
    )
    service.append("check", {"type": "stage", "at": 101, "data": {"message": PRIVATE}})
    service.append(
        "check",
        {
            "type": "attempt",
            "at": 104,
            "data": {
                "index": 1,
                "status": "failed",
                "error": PRIVATE,
                "trace": [
                    {"event": "tool_result", "data": {"tool_name": "read", "output": PRIVATE}}
                ],
            },
        },
    )
    check = rpc(service, project, "inspect", run="check")
    assert check["run"]["revision"] == "sha256:123" and check["run"]["status"] == "failed"
    assert check["usage"]["total_tokens"] == 11
    assert check["activity"][0]["started_at"] == 101 and check["activity"][1]["time_unreported"]
    assert PRIVATE not in json.dumps(check["activity"])
    assert [row["id"] for row in rpc(service, project, "list", source="checks")["items"]] == [
        "check"
    ]

    other = tmp_path / "other"
    other.mkdir()
    other_project = service.open_project(str(other))
    assert rpc(service, other_project, "access") == {"enabled": False}
    set_access(service, other_project)
    assert rpc(service, other_project, "list", source="coding")["items"] == []
    with pytest.raises(ValueError, match="this project"):
        rpc(service, other_project, "download", run="check")
    assert service.dispatch("factory.supertrace.runs", {"project": project["id"]})["items"] == []
