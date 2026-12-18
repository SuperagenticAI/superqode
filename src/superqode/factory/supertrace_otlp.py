"""OTLP projection of committed Factory execution and receipt evidence."""

from collections import defaultdict
from dataclasses import replace
import json
import re

from superqode import __version__
from superqode.workorders.models import COMPLETED_TASK_STATUSES, WorkOrderStatus

from .runtime import factory_store
from .supertrace import RECEIPTS, _identity, _number, _order, observation
from .supertrace_activity import MAX_EVENTS, OUTCOMES, attempt_activity, observation_activity

RECEIPT_ACTIVITY = {
    "factory_verification",
    "factory_delivery",
    "factory_monitor_receipt",
    "factory_quality_record",
}


def _attribute(key, value):
    if type(value) is bool:
        value = {"boolValue": value}
    elif type(value) is int:
        value = {"intValue": str(value)}
    elif type(value) is float:
        value = {"doubleValue": value}
    else:
        value = {"stringValue": value}
    return {"key": key, "value": value}


INTERNAL, CLIENT = 1, 3
OBSERVATION_ERRORS = frozenset({"failed", "error", "cancelled", "timeout"})


def _span(trace_id, key, name, start, end, *, parent="", status=None, attrs=None, kind=INTERNAL):
    if _number(start) is None or _number(end) is None or end < start:
        return None
    value = {
        "traceId": trace_id,
        "spanId": _identity(trace_id, key, length=16),
        "name": name,
        "kind": kind,
        "startTimeUnixNano": str(round(start * 1_000_000_000)),
        "endTimeUnixNano": str(round(end * 1_000_000_000)),
        "attributes": [_attribute(k, v) for k, v in (attrs or {}).items()],
    }
    if parent:
        value["parentSpanId"] = parent
    if status is not None:
        value["status"] = {"code": 1 if status else 2}
        if not status and not any(a["key"] == "error.type" for a in value["attributes"]):
            value["attributes"].append(_attribute("error.type", "_OTHER"))
    return value


def _observation_spans(trace_id, parent, events):
    intervals, _ = observation_activity(events)
    completed = [(kind, start, end) for kind, start, end in intervals if end is not None]
    harnesses = defaultdict(list)
    spans = []
    for kind, begin, end in sorted(completed, key=lambda pair: pair[0] != "harness"):
        first, last = begin.data, end.data
        own_parent = parent
        if kind != "harness":
            owning = next(
                (
                    span_id
                    for start, finish, span_id in harnesses[first["run"]]
                    if start <= first["timestamp"] <= last["timestamp"] <= finish
                ),
                None,
            )
            own_parent = owning or parent

        # Runtime labels may contain private identifiers. Keep them in local traces.
        outcome = last.get("status")
        status = last.get("ok")
        if outcome in OBSERVATION_ERRORS:
            status = False
        elif outcome == "succeeded":
            status = True
        attrs = {
            "openinference.span.kind": {"harness": "AGENT", "model": "LLM", "tool": "TOOL"}[kind]
        }
        if kind == "harness":
            span_kind, name = CLIENT, "invoke_agent superqode"
            attrs |= {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "superqode"}
        elif kind == "tool":
            span_kind, name = INTERNAL, "execute_tool"
            attrs["gen_ai.operation.name"] = "execute_tool"
            key = first.get("observation_key")
            if (
                isinstance(key, str)
                and len(key) == 32
                and all(c in "0123456789abcdef" for c in key)
            ):
                attrs["superqode.observation_id"] = key
        else:
            span_kind, name = CLIENT, "chat"
            attrs["gen_ai.operation.name"] = "chat"
            counts = {}
            for token_label, keys in (
                ("input", ("input_tokens", "prompt_tokens", "tokens_in")),
                ("output", ("output_tokens", "completion_tokens", "tokens_out")),
            ):
                counts[token_label] = next(
                    (
                        last[key]
                        for key in keys
                        if type(last.get(key)) is int and _number(last[key]) is not None
                    ),
                    None,
                )
            if counts["input"] is not None:
                attrs["gen_ai.usage.input_tokens"] = counts["input"]
                attrs["llm.token_count.prompt"] = counts["input"]
            if counts["output"] is not None:
                attrs["gen_ai.usage.output_tokens"] = counts["output"]
                attrs["llm.token_count.completion"] = counts["output"]
            if None not in counts.values():
                attrs["llm.token_count.total"] = counts["input"] + counts["output"]
            cost = last.get("cost_usd")
            if type(cost) in {int, float} and _number(cost) is not None:
                attrs["llm.cost.total"] = float(cost)
        if status is False:
            attrs["error.type"] = outcome if outcome in OBSERVATION_ERRORS else "error"
        span = _span(
            trace_id,
            begin.event_id,
            name,
            first["timestamp"],
            last["timestamp"],
            parent=own_parent,
            status=status if type(status) is bool else None,
            attrs=attrs,
            kind=span_kind,
        )
        if span:
            spans.append(span)
            if kind == "harness":
                harnesses[first["run"]].append(
                    (first["timestamp"], last["timestamp"], span["spanId"])
                )
    return spans


def project(root, reference):
    """Return a metadata-only envelope with stable span and WorkOrder identities."""
    store = factory_store(root, read_only=True)
    order = _order(store, reference, root)
    events = store.events(order.work_order_id, after_sequence=0, limit=MAX_EVENTS + 1)
    if len(events) > MAX_EVENTS:
        raise ValueError("This run exceeds the OTLP export event limit")
    trace_id = _identity("factory", order.work_order_id, length=32)
    workflow = _identity(trace_id, "execution", length=16)
    order_key = (
        order.work_order_id
        if re.fullmatch(r"work_[0-9]{13}[0-9a-f]{12}", order.work_order_id)
        else trace_id
    )
    attempts, observations = attempt_activity(events)
    spans = []
    finished = all(attempt.end is not None for attempt in attempts) and order.status not in {
        WorkOrderStatus.DRAFT,
        WorkOrderStatus.QUEUED,
        WorkOrderStatus.RUNNING,
    }
    if attempts and finished:
        start = min(attempt.start.created_at for attempt in attempts)
        finish = max(attempt.end.created_at for attempt in attempts)
        completed = all(task.status in COMPLETED_TASK_STATUSES for task in order.tasks)
        error = None
        if order.status == WorkOrderStatus.CANCELLED:
            error = "work_order_cancelled"
            finish = max(
                (event.created_at for event in events if event.type == "work.cancelled"),
                default=finish,
            )
        elif order.status == WorkOrderStatus.FAILED:
            error = "stage_failed"
        elif order.status == WorkOrderStatus.BLOCKED and not completed:
            error = "work_order_blocked"
        status = True if completed else None
        if error:
            status = False
        execution = _span(
            trace_id,
            "execution",
            "invoke_workflow superqode-factory",
            start,
            finish,
            status=status,
            attrs={
                "superqode.work_order.id": order_key,
                "openinference.span.kind": "CHAIN",
                "gen_ai.operation.name": "invoke_workflow",
                **({"error.type": error} if error else {}),
            },
        )
        if execution:
            spans.append(execution)
    has_root = bool(spans)
    for row in attempts if finished else ():
        first, last = row.start, row.end
        attempt = row.number
        attr = {"superqode.reused_invocation": True} if row.reused else {}
        span = _span(
            trace_id,
            first.event_id,
            "factory.stage_attempt",
            first.created_at,
            last.created_at,
            parent=workflow if has_root else "",
            status=OUTCOMES[last.type],
            attrs={
                **attr,
                "superqode.attempt": attempt,
                "superqode.stage.key": _identity(trace_id, first.task_id, length=16),
                "openinference.span.kind": "AGENT",
                **({} if OUTCOMES[last.type] else {"error.type": last.type}),
            },
        )
        if span:
            spans.append(span)
            spans += _observation_spans(
                trace_id, span["spanId"], observations[(first.task_id, attempt)]
            )
    verification = None
    for event in events:
        if event.type == "factory.verification_started":
            verification = event
        elif event.type == "factory.verification_completed" and verification is not None:
            span = _span(
                trace_id,
                verification.event_id,
                "factory.verification",
                verification.created_at,
                event.created_at,
                status=event.data.get("passed"),
                attrs={
                    "openinference.span.kind": "EVALUATOR",
                    **({} if event.data.get("passed") else {"error.type": "verification_failed"}),
                },
            )
            if span:
                if has_root:
                    span["links"] = [{"traceId": trace_id, "spanId": workflow}]
                spans.append(span)
            verification = None
    for item in order.artifacts:
        if item.kind not in RECEIPTS or item.kind not in RECEIPT_ACTIVITY:
            continue
        linked = _span(
            trace_id,
            item.artifact_id,
            f"factory.{item.kind.removeprefix('factory_')}.recorded",
            item.created_at,
            item.created_at,
            attrs={
                "superqode.work_order.id": order_key,
                "superqode.receipt.kind": item.kind,
            },
        )
        if linked:
            if has_root:
                linked["links"] = [{"traceId": trace_id, "spanId": workflow}]
            spans.append(linked)
    # One WorkOrder is one conversation. Both spellings let each destination group runs.
    for span in spans:
        span["attributes"] += [
            _attribute("gen_ai.conversation.id", order_key),
            _attribute("session.id", order_key),
        ]
    return _envelope(spans, "superqode-factory")


def _envelope(spans, service_name):
    resource = {
        "attributes": [
            _attribute("service.name", service_name),
            _attribute("service.version", __version__),
        ]
    }
    scope = {"name": "superqode.supertrace", "version": __version__}
    return {
        "resourceSpans": [{"resource": resource, "scopeSpans": [{"scope": scope, "spans": spans}]}]
    }


def harness_run(store_root, reference):
    """Project one saved CLI harness run without enabling any harness sinks."""
    from superqode.harness.store import FileHarnessStore

    run = FileHarnessStore(store_root, create=False).get_run(reference)
    if run is None:
        raise ValueError("Choose a saved harness run")
    if run.ended_at is None:
        raise ValueError("Wait until the harness run finishes recording before exporting")
    if len(run.events) > MAX_EVENTS:
        raise ValueError("This run exceeds the OTLP export event limit")

    trace_id = _identity("cli-harness", run.session_id, run.run_id, length=32)
    session = _identity("cli-harness-session", run.session_id, length=32)
    attrs = {"openinference.span.kind": "AGENT", "gen_ai.operation.name": "invoke_agent"}
    succeeded = run.status in {"succeeded", "completed"}
    if not succeeded:
        attrs["error.type"] = run.status if run.status in OBSERVATION_ERRORS else "error"
    root = _span(
        trace_id,
        "run",
        "invoke_agent superqode",
        run.started_at,
        run.ended_at,
        status=succeeded,
        attrs=attrs,
    )
    if root is None:
        return _envelope([], "superqode-cli")
    records = []
    for index, event in enumerate(run.events):
        record = replace(event, run_id=trace_id)
        safe = observation(record)
        # The root span already represents this harness invocation.
        if safe and not safe["phase"].startswith("harness."):
            records.append(replace(record, data=safe, event_id=f"event-{index}"))
    spans = [root, *_observation_spans(trace_id, root["spanId"], records)]
    for span in spans:
        span["attributes"] += [
            _attribute("gen_ai.conversation.id", session),
            _attribute("session.id", session),
        ]
    return _envelope(spans, "superqode-cli")


def _protobuf(payload):
    # The OTLP JSON specification spells span IDs in hex. The generic protobuf
    # JSON parser expects base64 for bytes, so convert the identifiers on a copy.
    from base64 import b64encode
    from google.protobuf.json_format import ParseDict
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    value = json.loads(json.dumps(payload))
    for resource in value["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            for span in scope["spans"]:
                for node in [span, *span.get("links", ())]:
                    for key in ("traceId", "spanId", "parentSpanId"):
                        if key in node:
                            node[key] = b64encode(bytes.fromhex(node[key])).decode("ascii")
    return ParseDict(value, ExportTraceServiceRequest()).SerializeToString()
