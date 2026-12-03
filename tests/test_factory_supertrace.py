"""Factory trace evidence across run, export and reviewed experiment boundaries."""

import asyncio
import json
import os
import sqlite3
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection

import pytest

from test_factory_definition import project, rewrite, resolved  # noqa: F401
from test_factory_improvement import prepared, fake_eval, proposed  # noqa: F401
from superqode.desktop_service.service import DesktopService
from superqode.factory import compile_factory, improvement, materialize_snapshot
from superqode.factory import supertrace, supertrace_export, supertrace_learning, supertrace_otlp
from superqode.factory.optimizer_engines import search_budget
from superqode.factory.runtime import admit_factory, factory_store
from superqode.factory.telemetry import blueprint_graph, workflow_telemetry
from superqode.harness.events import HarnessEvent
from superqode.workorders.models import WorkOrder, WorkOrderStatus, WorkTaskStatus

CANARY = "PRIVATE_INPUT_CANARY"
MODEL = f"{CANARY}/internal-model"
PROVIDER = f"{CANARY}/internal-provider"
HARNESS = f"{CANARY}/internal-harness"
RUNTIME = f"{CANARY}/internal-runtime"
TOOL = f"{CANARY}/internal-tool"
STATUS = f"{CANARY}/internal-status"


def record_run(root, *, retry=True):
    plan = compile_factory(resolved(root), root=root, goal=f"Fix contract {CANARY}")
    materialize_snapshot(plan)
    order = admit_factory(plan, request_id="synthetic-supertrace", actor="operator")
    store = factory_store(root)
    reference = order.work_order_id
    order, task = store.claim_next_task(reference=reference, worker_id="trace-worker")
    capture = supertrace.observer(store, order, task)

    def event(kind, **data):
        capture(
            HarnessEvent(kind, {"prompt": CANARY, "arguments": CANARY, **data}, run_id="run-first")
        )

    event("run_start", harness=HARNESS)
    event("model_request", model=MODEL, provider=PROVIDER, request_id="model-1")
    event(
        "model_result",
        model=MODEL,
        provider=PROVIDER,
        request_id="model-1",
        usage={"input_tokens": 4, "output_tokens": 2, "cost_usd": 0.25},
    )
    event("tool_call", tool_name=TOOL, call_id="tool-1")
    event("tool_result", call_id="tool-1", ok=False, output=CANARY, status=STATUS)
    event("run_end", status="failed")
    store.fail_task(reference, task.task_id, worker_id="trace-worker", error=CANARY, retry=retry)
    if retry:
        order, second = store.claim_next_task(reference=reference, worker_id="trace-worker")
        assert second.attempts == 2
        event("run_start")  # previous attempt's callback must not attach to the new lease
        capture = supertrace.observer(store, order, second)
        event("run_start")
        event("run_end", runtime=RUNTIME, status="failed")
        store.fail_task(
            reference, second.task_id, worker_id="trace-worker", error=CANARY, retry=False
        )
    return reference, task.task_id


def test_trace_pages_keep_attempt_history_and_pinned_blueprint(project):
    run, stage = record_run(project)
    store = factory_store(project)
    store.create(
        WorkOrder(work_order_id="wo_nonfactory", goal="Other work", repository=str(project)),
        request_id="other",
        actor="test",
    )
    assert [row["id"] for row in supertrace.runs(project, limit=1)["items"]] == [run]
    first = supertrace.inspect(project, run, limit=4)
    assert first["has_more"]
    second = supertrace.inspect(project, run, after=first["cursor"])
    assert second["events"][0]["sequence"] > first["cursor"]
    observations = [
        x["details"]
        for x in first["events"] + second["events"]
        if x["kind"] == "factory.harness_observation"
    ]
    assert len(observations) == 8
    assert [r["attempt"] for r in observations if r["phase"] == "harness.started"] == [1, 2]
    assert not {"prompt", "arguments", "output"} & set(observations[3])
    assert all(
        any(row.get(key) == label for row in observations)
        for key, label in (
            ("model", MODEL),
            ("provider", PROVIDER),
            ("harness", HARNESS),
            ("runtime", RUNTIME),
            ("tool", TOOL),
            ("status", STATUS),
        )
    )
    old_graph = blueprint_graph(str(project), work_order_id=run)
    rewrite(
        project, lambda data: data["orchestration"]["stages"][0].update(title="Changed locally")
    )
    graph = blueprint_graph(str(project), work_order_id=run)
    assert graph["nodes"][0]["title"] == old_graph["nodes"][0]["title"]

    order = store.get(run)
    first_task = replace(order.tasks[0], started_at=20.0, ended_at=25.0)
    pending = replace(
        order.tasks[-1], started_at=None, ended_at=None, status=WorkTaskStatus.PENDING
    )
    rows = workflow_telemetry(replace(order, tasks=(first_task, pending)))["stages"]
    assert [x["duration_seconds"] for x in rows] == [5.0, None]
    with pytest.raises(ValueError, match="Factory WorkOrder"):
        supertrace.inspect(project, "wo_nonfactory")


def test_otlp_retains_nesting_without_content(project):
    run, _ = record_run(project)
    payload = supertrace_otlp.project(project, run)
    assert CANARY not in json.dumps(payload)
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    groups = {span["spanId"]: span for span in spans}
    model = next(span for span in spans if span["name"] == "chat")
    harness = groups[model["parentSpanId"]]
    stage = groups[harness["parentSpanId"]]
    assert groups[stage["parentSpanId"]]["name"] == "invoke_workflow superqode-factory"
    tool = next(span for span in spans if span["name"] == "execute_tool")
    assert tool["status"]["code"] == 2
    assert model["parentSpanId"] == tool["parentSpanId"]
    assert all(int(s["startTimeUnixNano"]) <= int(s["endTimeUnixNano"]) for s in spans)
    assert supertrace_otlp.project(project, run) == payload
    pytest.importorskip("opentelemetry.proto")
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    protobuf = supertrace_otlp._protobuf(payload)
    assert CANARY.encode() not in protobuf
    wire = ExportTraceServiceRequest.FromString(protobuf)
    assert wire.resource_spans[0].scope_spans[0].spans[0].trace_id.hex() == model["traceId"]


@pytest.fixture
def receiver():
    class Receiver(BaseHTTPRequestHandler):
        responses = []
        calls = []

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.calls.append((self.path, dict(self.headers), body))
            status, reply = self.responses.pop(0)
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/unexpected")
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1/traces", Receiver
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _attrs(span):
    return {item["key"]: next(iter(item["value"].values())) for item in span["attributes"]}


def test_otlp_retains_genai_usage_and_controlled_names(project):
    run, _ = record_run(project)
    payload = supertrace_otlp.project(project, run)
    text = json.dumps(payload)
    assert CANARY not in text
    resource = {
        a["key"]: a["value"]["stringValue"]
        for a in payload["resourceSpans"][0]["resource"]["attributes"]
    }
    assert resource["service.name"] == "superqode-factory"
    from superqode import __version__

    assert resource["service.version"] == __version__
    scope = payload["resourceSpans"][0]["scopeSpans"][0]["scope"]
    assert scope == {"name": "superqode.supertrace", "version": __version__}
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    by_name = {span["name"]: span for span in spans}

    model = _attrs(by_name["chat"])
    assert by_name["chat"]["kind"] == 3
    assert model["gen_ai.operation.name"] == "chat"
    assert model["gen_ai.usage.input_tokens"] == model["llm.token_count.prompt"] == "4"
    assert model["gen_ai.usage.output_tokens"] == model["llm.token_count.completion"] == "2"
    assert model["llm.token_count.total"] == "6"
    assert model["llm.cost.total"] == 0.25
    assert model["openinference.span.kind"] == "LLM"

    tool_span = by_name["execute_tool"]
    tool = _attrs(tool_span)
    assert tool_span["kind"] == 1
    assert tool["gen_ai.operation.name"] == "execute_tool"
    assert tool["error.type"] == "error" and tool_span["status"]["code"] == 2

    agent_span = by_name["invoke_agent superqode"]
    agent = _attrs(agent_span)
    assert agent_span["kind"] == 3
    assert agent["gen_ai.operation.name"] == "invoke_agent"
    assert agent["gen_ai.agent.name"] == "superqode"
    assert agent["error.type"] == "failed"

    root_span = by_name["invoke_workflow superqode-factory"]
    root = _attrs(root_span)
    assert root["gen_ai.operation.name"] == "invoke_workflow"
    assert root_span["status"]["code"] == 2 and root["error.type"] == "stage_failed"
    stage = next(span for span in spans if span["name"] == "factory.stage_attempt")
    assert _attrs(stage)["error.type"] == "task.retry_scheduled"

    sessions = {_attrs(span)["gen_ai.conversation.id"] for span in spans}
    assert len(sessions) == 1 and sessions == {_attrs(span)["session.id"] for span in spans}
    assert all(
        {"prompt", "arguments", "output", "gen_ai.input.messages", "input.value"}.isdisjoint(
            _attrs(s)
        )
        for s in spans
    )


@pytest.mark.parametrize("active_attempt", [False, True])
def test_cancelled_workorder_exports_error_even_with_unstarted_stages(project, active_attempt):
    plan = compile_factory(resolved(project), root=project, goal="Run the Factory")
    materialize_snapshot(plan)
    run = admit_factory(plan, request_id="cancel-supertrace", actor="operator").work_order_id
    store = factory_store(project)
    _, first = store.claim_next_task(reference=run, worker_id="worker")
    store.complete_task(run, first.task_id, worker_id="worker")
    if active_attempt:
        assert store.claim_next_task(reference=run, worker_id="worker") is not None
    order = store.cancel(run, reason=CANARY)
    assert order.status == WorkOrderStatus.CANCELLED
    assert any(
        task.status == WorkTaskStatus.CANCELLED and not task.attempts for task in order.tasks
    )
    event = next(event for event in store.events(run) if event.type == "work.cancelled")

    service = DesktopService(project.parent / "trace-desktop")
    try:
        project_id = service.open_project(str(project))["id"]
        download = service.dispatch(
            "factory.supertrace.download", {"project": project_id, "run": run}
        )["json"]
    finally:
        service.close()
    assert CANARY not in download
    spans = json.loads(download)["resourceSpans"][0]["scopeSpans"][0]["spans"]
    root = next(span for span in spans if span["name"] == "invoke_workflow superqode-factory")
    assert root["status"]["code"] == 2
    assert _attrs(root)["error.type"] == "work_order_cancelled"
    assert root["endTimeUnixNano"] == str(round(event.created_at * 1_000_000_000))
    attempts = [span for span in spans if span["name"] == "factory.stage_attempt"]
    assert [span["status"]["code"] for span in attempts] == ([1, 2] if active_attempt else [1])


def test_completed_workorder_exports_success_after_retry(project):
    rewrite(
        project,
        lambda data: data["orchestration"]["stages"][-1].update(human_gate=False),
    )
    plan = compile_factory(resolved(project), root=project, goal="Run the Factory")
    materialize_snapshot(plan)
    order = admit_factory(plan, request_id="completed-supertrace", actor="operator")
    run = order.work_order_id
    store = factory_store(project)
    _, task = store.claim_next_task(reference=run, worker_id="worker")
    store.fail_task(run, task.task_id, worker_id="worker", error=CANARY, retry=True)
    for _ in order.tasks:
        _, task = store.claim_next_task(reference=run, worker_id="worker")
        order = store.complete_task(run, task.task_id, worker_id="worker")
    assert order.status == WorkOrderStatus.REVIEWING

    payload = supertrace_otlp.project(project, run)
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    root = next(span for span in spans if span["name"] == "invoke_workflow superqode-factory")
    assert root["status"]["code"] == 1
    assert "error.type" not in _attrs(root)
    attempts = [span for span in spans if span["name"] == "factory.stage_attempt"]
    assert [span["status"]["code"] for span in attempts] == [2, 1, 1, 1]


def test_langfuse_types_follow_span_kind_not_span_names(project):
    run, _ = record_run(project)
    _, body = supertrace_export._prepare(project, run, "langfuse", "", "")
    spans = json.loads(body)["resourceSpans"][0]["scopeSpans"][0]["spans"]
    kinds = {span["name"]: _attrs(span)["langfuse.observation.type"] for span in spans}
    assert kinds["chat"] == "generation"
    assert kinds["execute_tool"] == "tool"
    assert kinds["invoke_agent superqode"] == "agent"
    assert kinds["invoke_workflow superqode-factory"] == "chain"


def test_outbox_retries_conservatively_and_recovers_across_calls(project, receiver):
    run, _ = record_run(project)
    endpoint, handler = receiver
    kwargs = {"destination": "otlp", "endpoint": endpoint}
    draft = supertrace_export.preview(project, run, **kwargs)
    assert handler.calls == [] and supertrace_export.queue(project) == {"items": []}
    with pytest.raises(ValueError, match="Preview"):
        supertrace_export.enqueue(project, run, **kwargs, approved_digest="stale")
    queued = supertrace_export.enqueue(project, run, **kwargs, approved_digest=draft["id"])
    key = queued["id"]
    handler.responses.extend([(503, {}), (200, {"partialSuccess": {"rejectedSpans": "1"}})])
    assert supertrace_export.send(project, key, credential=CANARY)["state"] == "retry"
    receipt = supertrace_export.send(project, key, credential=CANARY)
    assert receipt["state"] == "partial" and receipt["attempts"] == 2
    assert supertrace_export.send(project, key)["state"] == "partial"
    assert handler.calls[0][2] == handler.calls[1][2]
    assert CANARY.encode() not in handler.calls[0][2]
    path = project / ".superqode/supertrace/outbox.sqlite3"
    assert CANARY.encode() not in path.read_bytes()


@pytest.mark.parametrize("key", ["gen_ai.request.model", "error.type"])
def test_outbox_rejects_older_payload_with_private_labels(project, receiver, key):
    run, _ = record_run(project)
    endpoint, handler = receiver
    options = {"destination": "otlp", "endpoint": endpoint}
    draft = supertrace_export.preview(project, run, **options)
    delivery = supertrace_export.enqueue(project, run, **options, approved_digest=draft["id"])
    with sqlite3.connect(project / ".superqode/supertrace/outbox.sqlite3") as conn:
        payload = supertrace_otlp.project(project, run)
        spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
        span = next(span for span in spans if span["name"] == "chat")
        span["attributes"].append(supertrace_otlp._attribute(key, CANARY))
        conn.execute(
            "update deliveries set body = ? where id = ?",
            (json.dumps(payload).encode(), delivery["id"]),
        )

    result = supertrace_export.send(project, delivery["id"])
    assert result["state"] == "rejected" and result["attempts"] == 0
    assert "Preview and queue" in result["detail"] and handler.calls == []
    assert supertrace_export.queue(project)["items"] == [result]
    requeued = supertrace_export.enqueue(project, run, **options, approved_digest=draft["id"])
    handler.responses.append((200, {}))
    assert supertrace_export.send(project, requeued["id"])["state"] == "delivered"
    assert CANARY.encode() not in handler.calls[0][2]


def test_export_headers_and_redirect_protection(project, receiver):
    run, _ = record_run(project, retry=False)
    endpoint, handler = receiver
    args = {"destination": "mlflow", "endpoint": endpoint, "routing": "7"}
    preview = supertrace_export.preview(project, run, **args)
    delivery = supertrace_export.enqueue(project, run, **args, approved_digest=preview["id"])
    handler.responses.append((302, {}))
    assert supertrace_export.send(project, delivery["id"])["state"] == "rejected"
    assert len(handler.calls) == 1
    assert handler.calls[0][1]["X-Mlflow-Experiment-Id"] == "7"
    with pytest.raises(ValueError, match="loopback"):
        supertrace_export.preview(
            project, run, destination="otlp", endpoint="http://example.com/v1/traces"
        )
    with pytest.raises(ValueError, match="loopback"):
        supertrace_export.preview(
            project, run, destination="otlp", endpoint="https://user@example.com/v1/traces"
        )


def test_reviewed_case_survives_plan_and_rejects_stale_review(prepared):
    root, original = prepared
    run, stage = record_run(root)
    draft = supertrace_learning.draft(
        root,
        run,
        task_id=stage,
        kind="regression",
        expected="Emit a valid handoff.",
        category="model_protocol",
    )
    assert CANARY not in json.dumps(draft)
    assert draft["source"]["binding"] == "coder"
    service = DesktopService(root.parent / "trace-desktop")
    try:
        project_id = service.open_project(str(root))["id"]
        trace = service.dispatch("factory.supertrace.inspect", {"project": project_id, "run": run})
        assert trace["format"] == "superqode.supertrace/1"
        params = {
            "project": project_id,
            "binding": "coder",
            "tasks": original["tasks"],
            "fixture": "fixture",
            "reflection_model": "",
            "max_evals": 8,
            "max_seconds": 60,
            "optimizer_engine": "omni",
            "source_case": {"id": draft["id"], "digest": draft["digest"], "suite_task": "train"},
        }
        budget = service.dispatch("factory.improvement.search_budget", params)
        assert budget["can_test_candidate"] and budget["held_out_model_evaluations"] == 2
        with pytest.raises(ValueError, match="held-in"):
            service.dispatch(
                "factory.improvement.prepare",
                {
                    **params,
                    "source_case": {**params["source_case"], "suite_task": "gate"},
                },
            )
        plan = service.dispatch("factory.improvement.prepare", params)
        pinned, _ = improvement.load(root, plan["id"], plan["digest"], fresh=True)
        assert pinned["source_case"]["event"] == draft["source"]["event"]
        (root / draft["path"]).write_text("{}")
        with pytest.raises(ValueError, match="changed"):
            improvement.load(root, plan["id"], plan["digest"], fresh=True)
    finally:
        service.close()


def test_omni_preview_reserves_real_metaharness_proposal():
    report = search_budget("omni", 3, 2, 15)
    assert report["can_test_candidate"]
    assert report["phases"][2]["complete_passes"] == 2
    assert sum(p["metric_calls"] for p in report["phases"]) == 15
    assert not search_budget("omni", 3, 2, 14)["can_test_candidate"]


@pytest.mark.skipif(
    not os.environ.get("SUPERTRACE_INTEGRATION_ENDPOINTS"),
    reason="requires local Collector, Phoenix and MLflow",
)
def test_same_trace_ingests_into_collector_phoenix_and_mlflow(project):
    run, _ = record_run(project)
    endpoint_args = [
        {"destination": "otlp", "endpoint": "http://127.0.0.1:14318/v1/traces"},
        {
            "destination": "phoenix",
            "endpoint": "http://127.0.0.1:16006/v1/traces",
            "routing": "supertrace-fixture",
        },
        {"destination": "mlflow", "endpoint": "http://127.0.0.1:15000/v1/traces", "routing": "0"},
    ]
    for args in endpoint_args:
        preview = supertrace_export.preview(project, run, **args)
        delivery = supertrace_export.enqueue(project, run, **args, approved_digest=preview["id"])
        result = supertrace_export.send(project, delivery["id"])
        assert result["state"] == "delivered", result
    conn = HTTPConnection("127.0.0.1", 15000, timeout=5)
    trace_id = supertrace.inspect(project, run)["trace_id"]
    try:
        conn.request("GET", f"/api/3.0/mlflow/traces/get?trace_id=tr-{trace_id}")
        response = conn.getresponse()
        body = response.read()
        assert response.status == 200, body
        assert b"factory.stage_attempt" in body and CANARY.encode() not in body
    finally:
        conn.close()

    phoenix = HTTPConnection("127.0.0.1", 16006, timeout=5)
    try:
        for _ in range(30):
            phoenix.request("GET", "/v1/projects/supertrace-fixture/spans?limit=100")
            response = phoenix.getresponse()
            body = response.read()
            if response.status == 200 and trace_id.encode() in body:
                break
            time.sleep(0.1)
        assert response.status == 200, body
        assert trace_id.encode() in body and b"factory.stage_attempt" in body
        assert CANARY.encode() not in body
    finally:
        phoenix.close()


def test_approved_rollout_pins_small_cohorts_and_pauses_after_failure(prepared, fake_eval):
    from superqode.factory import supertrace_rollout

    root, plan = prepared
    candidate = proposed(root, plan)["candidate"]
    result = asyncio.run(improvement.compare(root, plan["id"], candidate))
    assert result["eligible"]
    rollout = supertrace_rollout.prepare(
        root,
        plan_id=plan["id"],
        candidate=candidate,
        receipt=result["receipt_digest"],
        cap=2,
        failure_limit=1,
        confirmed=True,
    )
    token = rollout["id"]
    args = {
        "goal": "Confirm handoff",
        "request_id": "request-candidate",
        "cohort": "candidate",
        "confirmed": True,
    }
    candidate_run = supertrace_rollout.admit(root, token, **args)["run"]
    assert supertrace_rollout.admit(root, token, **args)["run"] == candidate_run
    store = factory_store(root)
    order, task = store.claim_next_task(reference=candidate_run, worker_id="canary")
    assert order.metadata["factory"]["snapshot_digest"] == rollout["candidate_snapshot"]
    store.fail_task(
        candidate_run, task.task_id, worker_id="canary", error="handoff invalid", retry=False
    )
    assert supertrace_rollout.inspect(root, token)["state"] == "rolled_back"
    with pytest.raises(ValueError, match="on hold"):
        supertrace_rollout.admit(root, token, **{**args, "request_id": "second-candidate"})
    baseline_run = supertrace_rollout.admit(
        root, token, **{**args, "request_id": "baseline-request", "cohort": "baseline"}
    )["run"]
    assert (
        store.get(baseline_run).metadata["factory"]["snapshot_digest"]
        == rollout["baseline_snapshot"]
    )
    assert resolved(root).digest == rollout["baseline_snapshot"]


@pytest.mark.parametrize("replicated", [True, False])
def test_regression_replay_precedes_sealed_evaluation(prepared, monkeypatch, replicated):
    from test_factory_improvement import graded_report, record_fixture_usage

    root, original = prepared
    run, stage = record_run(root)
    case = supertrace_learning.draft(
        root,
        run,
        task_id=stage,
        kind="regression",
        expected="Emit a valid handoff.",
        category="model_protocol",
    )
    plan = improvement.prepare(
        root,
        binding="coder",
        tasks=original["tasks"],
        fixture="fixture",
        max_evals=4,
        max_seconds=60,
        source_case={"id": case["id"], "digest": case["digest"], "suite_task": "train"},
    )
    candidate = proposed(root, plan)["candidate"]
    calls = []

    async def evaluate(**kwargs):
        split = kwargs["eval_split"]
        calls.append(split)
        if split == "held-out":
            return graded_report(kwargs)
        task = {
            "id": "train",
            "split": "held-in",
            "status": "passed",
            "evaluation": {"type": "contains"},
        }
        report = {
            "variants": [
                {"tasks": [{**task, "status": "failed" if replicated else "passed"}]},
                {"tasks": [task]},
            ]
        }
        record_fixture_usage(kwargs, report)
        return report

    monkeypatch.setattr(improvement, "run_harness_eval", evaluate)
    result = asyncio.run(improvement.compare(root, plan["id"], candidate))
    assert calls == (["held-in", "held-out"] if replicated else ["held-in"])
    assert result["case_replay"]["candidate"]["status"] == "passed"
    assert result["eligible"] is replicated
    if replicated:
        assert improvement.adoption(root, plan["id"], candidate, result["receipt_digest"])[
            "proposal_only"
        ]
        from superqode.harness.eval import load_eval_tasks

        duplicate = load_eval_tasks(root / original["tasks"])
        for row in duplicate["tasks"]:
            if row["split"] == "held-out":
                row["id"] = "renamed"
        with pytest.raises(ValueError, match="already exposed"):
            supertrace_learning.require_sealed(root, plan["source_case"], duplicate)
    else:
        assert any("reproduce the baseline failure" in issue for issue in result["issues"])


@pytest.mark.parametrize(
    "destination,key,public,routing,headers",
    [
        (
            "langsmith",
            "example-token",
            "",
            "pilot",
            {"X-Api-Key": "example-token", "Langsmith-Project": "pilot"},
        ),
        (
            "langfuse",
            "sk-test",
            "pk-test",
            "",
            {
                "Authorization": "Basic cGstdGVzdDpzay10ZXN0",
                "X-Langfuse-Ingestion-Version": "4",
            },
        ),
        ("logfire", "example-token", "", "", {"Authorization": "example-token"}),
    ],
)
def test_managed_presets_emit_documented_headers_and_protobuf(
    project, receiver, destination, key, public, routing, headers
):
    pytest.importorskip("opentelemetry.proto")
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    run, _ = record_run(project, retry=False)
    endpoint, handler = receiver
    args = {"destination": destination, "endpoint": endpoint, "routing": routing}
    preview = supertrace_export.preview(project, run, **args)
    queued = supertrace_export.enqueue(project, run, **args, approved_digest=preview["id"])
    handler.responses.extend([(401, {}), (200, {})])
    assert (
        supertrace_export.send(project, queued["id"], credential="invalid", public_key=public)[
            "state"
        ]
        == "rejected"
    )
    assert (
        supertrace_export.enqueue(project, run, **args, approved_digest=preview["id"])["state"]
        == "pending"
    )
    assert (
        supertrace_export.send(project, queued["id"], credential=key, public_key=public)["state"]
        == "delivered"
    )
    _, received, payload = handler.calls[-1]
    assert all(received[name] == value for name, value in headers.items())
    assert received["Content-Type"] == "application/x-protobuf"
    assert CANARY.encode() not in payload
    request = ExportTraceServiceRequest.FromString(payload)
    assert len(request.resource_spans[0].scope_spans[0].spans) == preview["span_count"]


def test_infrastructure_finding_is_available_for_review_without_tuning(prepared):
    root, plan = prepared
    run, stage = record_run(root)
    case = supertrace_learning.draft(
        root,
        run,
        task_id=stage,
        kind="regression",
        expected="Worker has a healthy connection.",
        category="infrastructure",
    )
    assert not case["optimizable"]
    assert supertrace_learning.list_cases(root, run)["items"][0]["category"] == "infrastructure"
    with pytest.raises(ValueError, match="application defects"):
        improvement.prepare(
            root,
            binding="coder",
            tasks=plan["tasks"],
            fixture="fixture",
            source_case={"id": case["id"], "digest": case["digest"], "suite_task": "train"},
        )


def test_native_stage_activity_and_offline_export_share_trace_boundaries(project):
    run, stage = record_run(project)
    service = DesktopService(project.parent / "native-supertrace")
    try:
        identity = service.open_project(str(project))["id"]
        params = {"project": identity, "run": run}
        attempts = service.dispatch("factory.supertrace.stage", {**params, "task": stage})[
            "attempts"
        ]
        assert [row["attempt"] for row in attempts] == [1, 2]
        assert all(row["duration"] >= 0 for row in attempts)
        model = next(row for row in attempts[0]["activities"] if row["kind"] == "model")
        assert model["duration"] >= 0 and model["start_offset"] >= 0
        response = service.dispatch("factory.supertrace.download", params)
        assert json.loads(response["json"]) == supertrace_otlp.project(project, run)
        assert CANARY not in response["json"]
        assert supertrace_export.queue(project) == {"items": []}
        with pytest.raises(ValueError, match="Choose a stage"):
            service.dispatch("factory.supertrace.stage", {**params, "task": "missing"})
    finally:
        service.close()


def test_completed_case_comparison_links_from_inbox_and_reads_in_studio(prepared, fake_eval):
    from superqode.factory import inbox

    root, plan = prepared
    candidate = proposed(root, plan)["candidate"]
    result = asyncio.run(improvement.compare(root, plan["id"], candidate))
    assert result["eligible"]
    row = inbox.collect_inbox(root)["buckets"]["learn_proposals"][0]
    assert row["proposal_id"] == plan["id"]
    assert row["title"] == "Review eligible comparison"

    service = DesktopService(root.parent / "comparison-history")
    try:
        identity = service.open_project(str(root))["id"]
        value = service.dispatch(
            "factory.improvement.open", {"project": identity, "plan": plan["id"]}
        )
        assert value["comparison"]["candidate"] == candidate
        assert value["comparison"]["history_only"] and not value["comparison"]["eligible"]
    finally:
        service.close()


def test_merged_workorder_monitor_receipt_opens_from_inbox(project):
    from superqode.factory import inbox
    from superqode.workorders.models import WorkOrderStatus

    plan = compile_factory(resolved(project), root=project, goal="Verify health")
    materialize_snapshot(plan)
    store = factory_store(project)
    order = store.create(replace(plan.work_order, status=WorkOrderStatus.MERGED))
    store.add_artifact(order.work_order_id, kind="factory_delivery", content="{}")
    receipt = store.add_artifact(
        order.work_order_id,
        kind="factory_monitor_receipt",
        content='{"passed": false}',
        metadata={"passed": False},
    )
    alert = inbox.collect_inbox(project)["buckets"]["needs_answer"][0]
    assert alert["receipt_id"] == receipt.artifact_id
    assert alert["work_order_id"] == order.work_order_id
    assert (
        supertrace.receipt(project, order.work_order_id, alert["receipt_id"])["receipt"]["passed"]
        is False
    )


def test_factory_run_search_combines_revision_recent_activity_and_waiting_status(project):
    plan = compile_factory(resolved(project), root=project, goal="Review the release gate")
    materialize_snapshot(plan)
    store = factory_store(project)
    task = replace(plan.work_order.tasks[0], status=WorkTaskStatus.WAITING)
    order = store.create(replace(plan.work_order, tasks=(task, *plan.work_order.tasks[1:])))
    args = {"revision": plan.snapshot.digest[7:19], "search": "release GATE", "hours": 24}
    assert [
        row["id"] for row in supertrace.runs(project, status="waiting_for_human", **args)["items"]
    ] == [
        order.work_order_id,
    ]
    assert not supertrace.runs(project, search="unrelated", hours=24)["items"]


def test_attempt_regression_draft_keeps_the_selected_failure_event(project):
    run, stage = record_run(project)
    rows = supertrace.stage_activity(project, run, stage)["attempts"]
    first = rows[0]["end_event"]
    draft = supertrace_learning.draft(
        project,
        run,
        task_id=stage,
        kind="regression",
        expected="Report the first failure",
        category="model_protocol",
        event_id=first,
    )
    assert draft["source"]["event"] == first
    assert draft["source"]["event"] != rows[1]["end_event"]


def test_withdrawal_is_bound_to_review_and_preserves_trace(prepared):
    root, original = prepared
    run, stage = record_run(root)
    case = supertrace_learning.draft(
        root,
        run,
        task_id=stage,
        kind="regression",
        expected="Emit a valid handoff.",
        category="model_protocol",
    )
    options = {
        "binding": "coder",
        "tasks": original["tasks"],
        "fixture": "fixture",
        "source_case": {"id": case["id"], "digest": case["digest"], "suite_task": "train"},
    }
    pinned = improvement.prepare(root, **options)
    service = DesktopService(root.parent / "withdrawal")
    try:
        identity = service.open_project(str(root))["id"]
        params = {
            "project": identity,
            "run": run,
            "id": case["id"],
            "digest": case["digest"],
            "reason": "The contract changed",
            "confirmed": True,
        }
        with pytest.raises(ValueError, match="changed"):
            service.dispatch("factory.supertrace.case.withdraw", {**params, "digest": "stale"})
        row = service.dispatch("factory.supertrace.case.withdraw", params)
        assert row["withdrawn"] and row["digest"] == case["digest"]
        assert (
            supertrace_learning.load(root, case["id"])["withdrawal_reason"]
            == "The contract changed"
        )
        assert supertrace.inspect(root, run)["run"]["id"] == run
        assert improvement.load(root, pinned["id"])[0]["source_case"]["id"] == case["id"]
        with pytest.raises(ValueError, match="withdrawn"):
            improvement.load(root, pinned["id"], fresh=True)
    finally:
        service.close()
