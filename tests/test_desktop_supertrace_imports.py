"""Imported trace metadata and regression evidence require separate approvals."""

import asyncio
import base64
import json

import pytest

from superqode.desktop_service.service import DesktopService
from superqode.factory import improvement, supertrace_import

from test_desktop_service import desktop  # noqa: F401
from test_desktop_supertrace_sessions import job, rpc as session_rpc, set_access
from test_factory_definition import project  # noqa: F401
from test_factory_improvement import graded_report, prepared, proposed, record_fixture_usage


PRIVATE = "PRIVATE_OTLP_CANARY"
TRACE_ID = "9876543210abcdef" * 2
ROOT_ID = "456789abcdef1230"
TOOL_ID = "567890abcdef1234"


def span(identity=ROOT_ID, *, trace=TRACE_ID, parent="", code=2, operation="invoke_agent"):
    return {
        "traceId": trace,
        "spanId": identity,
        "parentSpanId": parent,
        "name": PRIVATE,
        "status": {"code": code, "message": PRIVATE},
        "startTimeUnixNano": "1730000000000000000",
        "endTimeUnixNano": "1730000000100000000",
        "events": [{"name": PRIVATE}],
        "links": [{"attributes": [{"key": "secret", "value": {"stringValue": PRIVATE}}]}],
        "attributes": [
            {"key": "gen_ai.operation.name", "value": {"stringValue": operation}},
            {"key": "gen_ai.usage.input_tokens", "value": {"intValue": "12"}},
            {"key": "gen_ai.prompt", "value": {"stringValue": PRIVATE}},
        ],
    }


def envelope(*spans):
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": PRIVATE}}]
                },
                "scopeSpans": [{"scope": {"name": PRIVATE}, "spans": list(spans)}],
            }
        ]
    }


def encoded(value):
    return base64.b64encode(json.dumps(value).encode()).decode()


def rpc(service, project, action, **params):
    return service.dispatch(
        "factory.supertrace.imports." + action, {"project": project["id"], **params}
    )


def import_failed(service, project):
    file = encoded(envelope(span()))
    preview = rpc(service, project, "preview", file=file)
    return rpc(service, project, "save", file=file, digest=preview["digest"], confirmed=True)[
        "ids"
    ][0]


def test_import_preview_binds_file_and_project_and_keeps_only_metadata(desktop, tmp_path):
    service, project, root = desktop
    file = encoded(
        envelope(span(), span(TOOL_ID, parent=ROOT_ID, code=1, operation="execute_tool"))
    )
    preview = rpc(service, project, "preview", file=file)
    assert {key: preview[key] for key in ("traces", "spans", "failed_traces")} == {
        "traces": 1,
        "spans": 2,
        "failed_traces": 1,
    }
    path = root / supertrace_import.DB_PATH
    assert rpc(service, project, "list")["items"] == []
    assert not path.exists()
    assert session_rpc(service, project, "access") == {"enabled": False}
    with pytest.raises(ValueError, match="Confirm"):
        rpc(service, project, "save", file=file, digest=preview["digest"])
    changed = encoded(envelope({**span(), "name": "changed"}))
    with pytest.raises(ValueError, match="Preview this file"):
        rpc(service, project, "save", file=changed, digest=preview["digest"], confirmed=True)
    other_root = tmp_path / "other"
    other_root.mkdir()
    other = service.open_project(str(other_root))
    with pytest.raises(ValueError, match="selected project"):
        rpc(service, other, "save", file=file, digest=preview["digest"], confirmed=True)
    assert not path.exists()
    assert not (other_root / supertrace_import.DB_PATH).exists()

    options = {"file": file, "digest": preview["digest"], "confirmed": True}
    saved = rpc(service, project, "save", **options)
    assert rpc(service, project, "save", **options) == saved
    (identity,) = saved["ids"]
    assert [row["id"] for row in rpc(service, project, "list")["items"]] == [identity]
    trace = rpc(service, project, "inspect", run=identity)
    assert trace["run"]["status"] == "failed"
    parent, child = trace["activity"]
    assert (parent["title"], child["title"], child["depth"], child["tokens_input"]) == (
        "Agent",
        "Tool",
        1,
        12,
    )
    assert child["parent"] == parent["id"]
    assert PRIVATE.encode() not in path.read_bytes()
    assert TRACE_ID not in json.dumps(trace)
    assert rpc(service, project, "case.list", run=identity)["items"] == []
    with pytest.raises(ValueError, match="this project"):
        rpc(service, other, "inspect", run=identity)
    with pytest.raises(ValueError, match="Confirm removal"):
        rpc(service, project, "remove", run=identity)
    rpc(service, project, "remove", run=identity, confirmed=True)
    assert rpc(service, project, "list")["items"] == []


def test_rejects_invalid_files_and_accepts_otlp_enums_and_multiple_traces(desktop):
    service, project, root = desktop
    for payload, message in [
        ("not-base64", "read"),
        (encoded(envelope()), "no spans"),
        (encoded(envelope(span(identity="invalid"))), "invalid trace or span ID"),
        (encoded(envelope(span(parent=ROOT_ID))), "circular parent"),
        (encoded(envelope(span(), span(code=1))), "conflicting copies"),
        (encoded(envelope(span()) | {"padding": "x" * supertrace_import.MAX_BYTES}), "512 KiB"),
    ]:
        with pytest.raises(ValueError, match=message):
            rpc(service, project, "preview", file=payload)
    assert not (root / supertrace_import.DB_PATH).exists()
    file = encoded(
        envelope(
            span(code="STATUS_CODE_OK"),
            span(TOOL_ID, parent=ROOT_ID, code="STATUS_CODE_ERROR", operation=PRIVATE),
            span(trace="f" * 32, code="STATUS_CODE_ERROR"),
        )
    )
    preview = rpc(service, project, "preview", file=file)
    assert (preview["traces"], preview["spans"], preview["failed_traces"]) == (2, 3, 1)
    rpc(service, project, "save", file=file, digest=preview["digest"], confirmed=True)
    rows = rpc(service, project, "list")["items"]
    completed = next(row for row in rows if row["status"] == "completed")
    assert completed["failed_spans"] == 1
    with pytest.raises(ValueError, match="failed outcome"):
        rpc(
            service,
            project,
            "case.draft",
            run=completed["id"],
            confirmed=True,
            expected="Confirm file contents",
            category="model_protocol",
        )


def test_coding_and_imported_cases_have_independent_consent_and_source(desktop):
    service, project, _ = desktop
    job(service, project, "failed-turn", status="failed", request={"prompt": PRIVATE})
    job(service, project, "successful-turn")
    job(service, project, "check", kind="studio", status="failed")
    options = {"expected": "Validate the response", "category": "model_protocol"}
    with pytest.raises(ValueError, match="Enable session traces"):
        session_rpc(service, project, "case.draft", run="failed-turn", confirmed=True, **options)
    set_access(service, project)
    with pytest.raises(ValueError, match="failed outcome"):
        session_rpc(
            service, project, "case.draft", run="successful-turn", confirmed=True, **options
        )
    with pytest.raises(ValueError, match="finished coding session"):
        session_rpc(service, project, "case.draft", run="check", confirmed=True, **options)
    with pytest.raises(ValueError, match="Confirm"):
        session_rpc(service, project, "case.draft", run="failed-turn", **options)
    native = session_rpc(
        service, project, "case.draft", run="failed-turn", confirmed=True, **options
    )
    identity = import_failed(service, project)
    imported = rpc(service, project, "case.draft", run=identity, confirmed=True, **options)
    assert native["source"]["kind"] == "coding_session"
    assert imported["source"]["kind"] == "imported_trace"
    assert native["family"] == imported["family"]
    assert PRIVATE not in json.dumps([native, imported])
    with pytest.raises(ValueError, match="selected trace"):
        rpc(
            service,
            project,
            "case.withdraw",
            run=identity,
            id=native["id"],
            digest=native["digest"],
            confirmed=True,
            reason="Wrong source",
        )
    result = rpc(
        service,
        project,
        "case.withdraw",
        run=identity,
        id=imported["id"],
        digest=imported["digest"],
        confirmed=True,
        reason="Fixture changed",
    )
    assert result["withdrawn"]


def test_imported_failure_replays_via_existing_factory_experiment(prepared, monkeypatch):
    root, original = prepared
    calls = []

    async def evaluate(**kwargs):
        calls.append(kwargs["eval_split"])
        if kwargs["eval_split"] == "held-out":
            return graded_report(kwargs)
        task = {"id": "train", "split": "held-in", "evaluation": {"type": "contains"}}
        report = {
            "variants": [{"tasks": [{**task, "status": status}]} for status in ("failed", "passed")]
        }
        record_fixture_usage(kwargs, report)
        return report

    monkeypatch.setattr(improvement, "run_harness_eval", evaluate)
    service = DesktopService(root.parent / "imported-evidence-state")
    try:
        project = service.open_project(str(root))
        identity = import_failed(service, project)
        case = rpc(
            service,
            project,
            "case.draft",
            run=identity,
            confirmed=True,
            expected="Emit a valid handoff.",
            category="model_protocol",
        )
        params = {
            "project": project["id"],
            "binding": "coder",
            "tasks": original["tasks"],
            "fixture": "fixture",
            "max_evals": 8,
            "max_seconds": 60,
            "reflection_model": "",
        }
        source = {"id": case["id"], "digest": case["digest"], "suite_task": "train"}
        with pytest.raises(ValueError, match="held-in"):
            service.dispatch(
                "factory.improvement.prepare",
                {**params, "source_case": {**source, "suite_task": "gate"}},
            )
        plan = service.dispatch("factory.improvement.prepare", {**params, "source_case": source})
        pinned, _ = improvement.load(root, plan["id"], plan["digest"], fresh=True)
        assert pinned["source_case"]["event"] == case["source"]["event"]
        assert pinned["source_case"]["binding"] == "coder"
        rpc(service, project, "remove", run=identity, confirmed=True)
        candidate = proposed(root, plan)["candidate"]
        result = asyncio.run(improvement.compare(root, plan["id"], candidate))
        assert calls == ["held-in", "held-out"] and result["eligible"]
        assert result["case_replay"]["suite_task"] == "train"
        assert result["case_replay"]["baseline"]["status"] == "failed"
        assert result["case_replay"]["candidate"]["status"] == "passed"
    finally:
        service.close()
