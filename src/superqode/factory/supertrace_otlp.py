"""OTLP projection of committed Factory execution and receipt evidence."""

from collections import defaultdict, deque
import json
import re

from .runtime import factory_store
from .supertrace import RECEIPTS, _identity, _number, _order

OUTCOMES = {
    "task.completed": True,
    "task.retry_scheduled": False,
    "task.failed": False,
    "task.blocked": False,
    "task.recovery_blocked": False,
    "task.recovered": False,
    "task.lease_failed": False,
}
RECEIPT_ACTIVITY = {
    "factory_verification",
    "factory_delivery",
    "factory_monitor_receipt",
    "factory_quality_record",
}
MAX_EVENTS = 30_000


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


def _span(trace_id, key, name, start, end, *, parent="", status=None, attrs=None):
    if _number(start) is None or _number(end) is None or end < start:
        return None
    value = {
        "traceId": trace_id,
        "spanId": _identity(trace_id, key, length=16),
        "name": name,
        "kind": 1,  # INTERNAL
        "startTimeUnixNano": str(round(start * 1_000_000_000)),
        "endTimeUnixNano": str(round(end * 1_000_000_000)),
        "attributes": [_attribute(k, v) for k, v in (attrs or {}).items()],
    }
    if parent:
        value["parentSpanId"] = parent
    if status is not None:
        value["status"] = {"code": 1 if status else 2}
    return value


def _observation_spans(trace_id, parent, events):
    starts = defaultdict(deque)
    completed = []
    for event in events:
        data = event.data
        kind, separator, phase = str(data.get("phase", "")).partition(".")
        if not separator or kind not in {"harness", "model", "tool"}:
            continue
        key = (data.get("run"), kind, data.get("correlation") or data.get("tool"))
        if phase == "started":
            starts[key].append(event)
        elif phase == "finished" and starts[key]:
            completed.append((kind, starts[key].popleft(), event))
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
        # Protocol identifiers are useful locally. Keep user-controlled labels out of exports.
        attrs = {
            "openinference.span.kind": {"harness": "AGENT", "model": "LLM", "tool": "TOOL"}[kind]
        }
        if kind == "model":
            attrs["gen_ai.operation.name"] = "chat"
        for label, keys in (
            ("input", ("input_tokens", "prompt_tokens", "tokens_in")),
            ("output", ("output_tokens", "completion_tokens", "tokens_out")),
        ):
            count = next(
                (
                    last[key]
                    for key in keys
                    if type(last.get(key)) is int and _number(last[key]) is not None
                ),
                None,
            )
            if count is not None:
                attrs[f"gen_ai.usage.{label}_tokens"] = count
        status = last.get("ok")
        if last.get("status") in {"failed", "error", "cancelled", "timeout"}:
            status = False
        elif last.get("status") == "succeeded":
            status = True
        span = _span(
            trace_id,
            begin.event_id,
            f"factory.{kind}",
            first["timestamp"],
            last["timestamp"],
            parent=own_parent,
            status=status if type(status) is bool else None,
            attrs=attrs,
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
    claims, observations, attempts = {}, defaultdict(list), []
    for event in events:
        if event.type == "task.claimed":
            claims[event.task_id] = event
        elif event.type in OUTCOMES and event.task_id in claims:
            attempts.append((claims.pop(event.task_id), event, OUTCOMES[event.type]))
        elif event.type == "factory.harness_observation":
            observations[(event.task_id, event.data.get("attempt"))].append(event)
        elif event.type == "work.cancelled":
            attempts.extend((first, event, False) for first in claims.values())
            claims.clear()
    spans = []
    finished = not claims and order.status.value not in {"draft", "queued", "running"}
    if attempts and finished:
        start = min(claim.created_at for claim, _, _ in attempts)
        finish = max(stop.created_at for _, stop, _ in attempts)
        execution = _span(
            trace_id,
            "execution",
            "factory.execution",
            start,
            finish,
            attrs={
                "superqode.work_order.id": order_key,
                "openinference.span.kind": "CHAIN",
            },
        )
        if execution:
            spans.append(execution)
    has_root = bool(spans)
    for first, last, completed in attempts if finished else ():
        attempt = first.data.get("attempt", 0)
        span = _span(
            trace_id,
            first.event_id,
            "factory.stage_attempt",
            first.created_at,
            last.created_at,
            parent=workflow if has_root else "",
            status=completed,
            attrs={
                "superqode.attempt": attempt,
                "superqode.stage.key": _identity(trace_id, first.task_id, length=16),
                "openinference.span.kind": "AGENT",
            },
        )
        if span:
            spans.append(span)
            spans += _observation_spans(
                trace_id, span["spanId"], observations[(first.task_id, attempt)]
            )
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
    resource = {"attributes": [_attribute("service.name", "superqode-factory")]}
    scope = {"name": "superqode.supertrace", "version": "1"}
    return {
        "resourceSpans": [{"resource": resource, "scopeSpans": [{"scope": scope, "spans": spans}]}]
    }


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
