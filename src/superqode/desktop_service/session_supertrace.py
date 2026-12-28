"""Project-scoped views of the activity retained for coding turns and harness checks."""

from dataclasses import replace
import json

from superqode.factory import supertrace_export
from superqode.factory.supertrace import EVENTS, _identity, _label, _number, observation
from superqode.factory.supertrace_activity import observation_activity
from superqode.factory.supertrace_otlp import (
    CLIENT,
    INTERNAL,
    OBSERVATION_ERRORS,
    _attribute,
    _envelope,
    _span,
)
from superqode.harness.events import HarnessEvent

from .run_stats import TERMINAL_STATUSES, UsageCollector, normalize_usage, timing

KINDS = {"coding": "task", "checks": "studio"}
MAX_EVENTS = 2_000
EVENT_ALIASES = {"tool_start": "tool_call"}
EVENT_NAMES = (
    *EVENTS,
    *EVENT_ALIASES,
    "tool_update",
    "acp_session",
    "acp_update",
    "usage",
    "usage_update",
)
ACP_STATES = {"pending", "in_progress", "completed", "failed", "cancelled"}
ACCESS_KEY = "supertrace-session-view:"


def enabled(service, project):
    rows = service._all("SELECT value FROM settings WHERE key=?", (ACCESS_KEY + project,))
    return bool(rows and rows[0]["value"] == "true")


def findings(service, root, project):
    """Summarize structural failures from sources visible to this desktop project."""
    from superqode.factory import supertrace_import
    from superqode.factory.findings import _finding, RECURRENCE, WINDOW_DAYS
    import time

    sources = []
    with service.lock:
        if enabled(service, project):
            rows = service._all(
                """SELECT id, kind, updated FROM jobs
                   WHERE project=? AND updated>=? AND (
                       (kind IN ('task', 'studio') AND status='failed') OR
                       (kind='studio' AND status='completed' AND CASE WHEN json_valid(result)
                           THEN json_extract(result,'$.summary.failed') > 0 ELSE 0 END)
                   ) ORDER BY updated DESC, id LIMIT 100""",
                (project, time.time() - WINDOW_DAYS * 86400),
            )
            rows = [row for row in rows if row["id"] not in service.processes]
            for source, kind, title in (
                ("coding", "task", "Failed coding sessions"),
                ("checks", "studio", "Failed harness checks"),
            ):
                sources.append(
                    (source, title, [row for row in rows if row["kind"] == kind][:50], "updated")
                )
    imported = supertrace_import.list_traces(root)["items"]
    failed = [row for row in imported if row["status"] == "failed"]
    sources.append(("imported", "Failed imported traces", failed, "finished_at"))
    result = []
    for source, title, rows, time_key in sources:
        if len(rows) < RECURRENCE:
            continue
        item = _finding(
            "failed_sessions",
            title,
            f"{len(rows)} recorded failures in the sample. Open a trace to check for a shared cause.",
            [
                {"run": row["id"], "task": "", "event": "", "receipt": "", "time": row[time_key]}
                for row in rows
            ],
            key=source,
            can_review=source != "checks",
        )
        result.append({**item, "source": source})
    return result


def _list(service, project, params):
    source = params.get("source")
    if not isinstance(source, str) or source not in KINDS:
        raise ValueError("Choose coding sessions or harness checks")
    offset = params.get("offset", 0)
    thread = params.get("thread", "")
    if type(offset) is not int or not 0 <= offset <= 2**31 - 1:
        raise ValueError("Choose a valid trace page")
    if not isinstance(thread, str) or len(thread) > 128 or (thread and source != "coding"):
        raise ValueError("Choose a thread in this project")
    with service.lock:
        if thread:
            from .threads import index_runs

            index_runs(service, project)
        rows = service._all(
            """SELECT j.id,substr(j.title,1,200) AS title,j.status,j.created,j.updated,
                      json_extract(j.request,'$.harness') AS harness
               FROM jobs j LEFT JOIN thread_runs t ON t.job=j.id AND t.project=j.project
               WHERE j.project=? AND j.kind=? AND (?='' OR t.conversation=?)
               ORDER BY j.created DESC,j.id DESC LIMIT 51 OFFSET ?""",
            (project, KINDS[source], thread, thread, offset),
        )
    return {"items": rows[:50], "next_offset": offset + 50 if len(rows) > 50 else None}


def _snapshot(service, project, job):
    if not isinstance(job, str) or not job or len(job) > 128:
        raise ValueError("Choose a recorded run in this project")
    with service.lock:
        rows = service._all(
            "SELECT * FROM jobs WHERE project=? AND id=? AND kind IN ('task','studio')",
            (project, job),
        )
        if not rows:
            raise ValueError("Choose a recorded run in this project")
        row = rows[0]
        clocks = timing(service, row)
        # ACP callbacks and raw updates coexist. Keep only structural updates
        # here, so streaming text and terminal output do not consume the limit.
        marks = ",".join("?" for _ in EVENT_NAMES)
        events = service._all(
            f"""SELECT seq,payload FROM events WHERE job=? AND CASE WHEN json_valid(payload) THEN (
                json_extract(payload,'$.type') IN ('approval','approval_cancelled','attempt','stage','usage')
                OR (json_extract(payload,'$.type')='harness_event'
                  AND json_extract(payload,'$.data.event') IN ({marks})
                  AND (json_extract(payload,'$.data.event')!='acp_update'
                    OR json_extract(payload,'$.data.payload.update.sessionUpdate')
                       IN ('tool_call_update','subagent_update','state_update')))
               ) ELSE 0 END ORDER BY seq LIMIT ?""",
            (job, *EVENT_NAMES, MAX_EVENTS + 1),
        )
        live = job in service.processes or row["status"] not in TERMINAL_STATUSES
    return row, clocks, events, live


def _point(sequence, kind, title, at, status=""):
    return {"id": str(sequence), "kind": kind, "title": title, "time": at, "status": status}


def _check_activity(sequence, at, started, data):
    index = data.get("index")
    title = f"Check attempt {index}" if type(index) is int else "Check attempt"
    point = _point(
        sequence, "check", title, started if started is not None else at, _label(data.get("status"))
    )
    yield {**point, "started_at": started, "finished_at": at, "usage": normalize_usage(data)}
    # Older checks retain their event order but no individual event timestamps.
    records = data.get("trace")
    for offset, entry in enumerate(records[:100] if isinstance(records, list) else []):
        if not isinstance(entry, dict) or not isinstance(entry.get("data"), dict):
            continue
        name, payload = entry.get("event"), entry["data"]
        if name not in {"tool_call", "tool_result", "model_result"}:
            continue
        kind = "model" if name == "model_result" else "tool"
        label = _label(payload.get("model" if kind == "model" else "tool_name"))
        status = ""
        if type(payload.get("success")) is bool:
            status = "completed" if payload["success"] else "failed"
        yield {
            **_point(f"{sequence}.{offset}", kind, label or kind.capitalize(), at, status),
            "time_unreported": True,
        }


def _acp_tool(tools, sequence, at, payload, session, *, announced=False):
    identity = _label(payload.get("toolCallId"))
    if not identity:
        return
    key = session, identity
    state = _label(payload.get("status"))
    state = state if state in ACP_STATES else ""
    label = _label(payload.get("title")) or _label(payload.get("kind"))
    previous = tools.get(key)
    if previous is None:
        previous = tools[key] = _point(sequence, "tool", label or "Tool call", at)
        if state in {"pending", "in_progress"} or (announced and not state):
            previous["started_at"] = at
    if label and previous["title"] == "Tool call":
        previous["title"] = label
    if state and "finished_at" not in previous:
        previous["status"] = state
        if state in {"completed", "failed", "cancelled"}:
            previous["finished_at"] = at


def _details(service, project, job):
    row, clocks, event_rows, live = _snapshot(service, project, job)
    truncated = len(event_rows) > MAX_EVENTS
    request = json.loads(row["request"] or "{}")
    result = json.loads(row["result"] or "{}")
    plan = request.get("studio_plan") or {}
    route = plan.get("route") or {}
    is_acp = bool(request.get("_desktop_route") or result.get("protocol") == "ACP")
    version = result.get("protocol_version")
    native = []
    points = []
    tools = {}
    children = {}
    root_session = None
    check_start = None
    usage = UsageCollector()
    for item in event_rows[:MAX_EVENTS]:
        event = json.loads(item["payload"])
        at = _number(event.get("at"))
        if at is None:
            continue
        seq = item["seq"]
        kind, data = event.get("type"), event.get("data")
        if not isinstance(data, dict):
            continue
        usage.observe(event)
        if kind in {"approval", "approval_cancelled"}:
            title = "Approval requested" if kind == "approval" else "Approval cancelled"
            points.append(_point(seq, "approval", title, at))
        if row["kind"] == "studio" and kind == "stage":
            check_start = at
        if row["kind"] == "studio" and kind == "attempt":
            points.extend(_check_activity(seq, at, check_start, data))
            check_start = None
        if kind != "harness_event" or not isinstance(data.get("payload"), dict):
            continue
        name, payload = data.get("event"), data["payload"]
        name = EVENT_ALIASES.get(name, name)
        if name == "acp_session":
            is_acp = True
            version = payload.get(
                "negotiated_protocol_version", payload.get("protocol_version", version)
            )
            root_session = _label(payload.get("session_id"))
        if name == "acp_update":
            is_acp = True
            update = payload.get("update")
            if not isinstance(update, dict):
                continue
            update_kind = update.get("sessionUpdate")
            session = _label(payload.get("sessionId"))
            if update_kind == "tool_call_update":
                _acp_tool(tools, seq, at, update, session)
            elif update_kind == "subagent_update":
                child = _label(update.get("sessionId"))
                if child and child not in children:
                    children[child] = len(children) + 1
                    points.append(_point(seq, "agent", f"Child agent {children[child]}", at))
            elif update_kind == "state_update":
                state = _label(update.get("state"))
                if state in {"requires_action", "running", "idle"}:
                    label = f"Child agent {children[session]}" if session in children else "Agent"
                    points.append(_point(seq, "agent", label, at, state))
        elif is_acp and version != 2 and name in {"tool_call", "tool_update"}:
            _acp_tool(tools, seq, at, payload, root_session, announced=name == "tool_call")
        elif not is_acp and name in EVENTS:
            record = HarnessEvent(
                name,
                payload,
                timestamp=at,
                run_id=_label(data.get("run_id")) or job,
                event_id=str(seq),
            )
            safe = observation(record)
            if safe is not None:
                native.append(replace(record, data=safe))

    intervals, unmatched = observation_activity(native)
    for kind, begin, end in intervals:
        last = end.data if end else {}
        title = begin.data.get({"tool": "tool", "model": "model", "harness": "harness"}[kind])
        state = last.get("status", "")
        if not state and type(last.get("ok")) is bool:
            state = "completed" if last["ok"] else "failed"
        point = _point(
            begin.event_id, kind, title or kind.capitalize(), begin.data["timestamp"], state
        )
        points.append(
            {
                **point,
                "started_at": point["time"],
                "finished_at": last.get("timestamp"),
                "usage": normalize_usage(last),
            }
        )
    for (session, _), tool in tools.items():
        if session in children:
            tool["agent"] = f"Child agent {children[session]}"
        points.append(tool)
    points.sort(key=lambda point: (point["time"], int(point["id"].partition(".")[0])))
    check_summary = result.get("summary") if row["kind"] == "studio" else None
    check_failed = isinstance(check_summary, dict) and bool(check_summary.get("failed"))
    summary = {
        "id": job,
        "kind": row["kind"],
        "title": row["title"][:200],
        "status": "failed" if row["status"] == "completed" and check_failed else row["status"],
        "harness": _label(request.get("harness") or result.get("source_name")) or "",
        "provider": _label(route.get("provider") or request.get("provider")) or "",
        "model": _label(route.get("model") or request.get("model")) or "",
        "revision": _label(plan.get("source_digest") or result.get("harness_digest")) or "",
        "protocol": "ACP" if is_acp else "",
        "protocol_version": version if type(version) is int else None,
        **clocks,
    }
    return {
        "run": summary,
        "activity": points,
        "usage": normalize_usage(check_summary) or usage.result(result) or {},
        "active": live,
        "truncated": truncated,
        "unmatched_finishes": unmatched,
    }


def _usage_attributes(usage):
    attrs = {
        f"gen_ai.usage.{label}_tokens": usage[key]
        for label, key in (("input", "tokens_in"), ("output", "tokens_out"))
        if type(usage.get(key)) is int and _number(usage[key]) is not None
    }
    if _number(usage.get("cost")) is not None and usage.get("cost_currency") in {None, "USD"}:
        attrs["llm.cost.total"] = usage["cost"]
    return attrs


def _project(service, project, job):
    trace = _details(service, project, job)
    if trace["active"]:
        raise ValueError("Wait until the session finishes recording before exporting")
    if trace["truncated"]:
        raise ValueError("This session exceeds the OTLP export event limit")
    row = trace["run"]
    trace_id = _identity("desktop-session", project, job, length=32)
    check = row["kind"] == "studio"
    detailed_usage = any(
        item["kind"] in {"model", "check"} and item.get("usage") for item in trace["activity"]
    )
    root_usage = {} if detailed_usage else _usage_attributes(trace["usage"])
    succeeded = row["status"] == "completed"
    root_attrs = {"openinference.span.kind": "CHAIN" if check else "AGENT", **root_usage}
    if not check:
        root_attrs["gen_ai.operation.name"] = "invoke_agent"
    if not succeeded:
        root_attrs["error.type"] = "cancelled" if row["status"] == "cancelled" else "error"
    root = _span(
        trace_id,
        "execution",
        "harness.check" if check else "invoke_agent superqode",
        row["started_at"],
        row["finished_at"],
        status=succeeded,
        attrs=root_attrs,
    )
    if root is None:
        return _envelope([], "superqode-desktop")
    spans = [root]
    for item in trace["activity"]:
        if item["kind"] not in {"model", "tool", "check"}:
            continue
        kind, name = {
            "model": ("LLM", "chat"),
            "tool": ("TOOL", "execute_tool"),
            "check": ("EVALUATOR", "harness.check_attempt"),
        }[item["kind"]]
        state = item["status"]
        status = (
            True
            if state in {"completed", "passed", "succeeded"}
            else (False if state in OBSERVATION_ERRORS or state == "regressed" else None)
        )
        attrs = {"openinference.span.kind": kind, **_usage_attributes(item.get("usage") or {})}
        if item["kind"] != "check":
            attrs["gen_ai.operation.name"] = name
        if status is False:
            attrs["error.type"] = state if state in OBSERVATION_ERRORS else "error"
        span = _span(
            trace_id,
            item["id"],
            name,
            item.get("started_at"),
            item.get("finished_at"),
            parent=root["spanId"],
            status=status,
            attrs=attrs,
            kind=CLIENT if kind == "LLM" else INTERNAL,
        )
        if span:
            spans.append(span)
    summaries = service.job_summaries(job, include_metadata=False) if not check else []
    conversation = _identity(
        "desktop-conversation",
        project,
        summaries[0]["conversation_id"] if summaries else job,
        length=32,
    )
    for span in spans:
        for key in ("gen_ai.conversation.id", "session.id"):
            span["attributes"].append(_attribute(key, conversation))
    return _envelope(spans, "superqode-desktop")


def handle(service, root, action, params):
    project = params["project"]
    if action == "access":
        return {"enabled": enabled(service, project)}
    if action == "set-access":
        allow = params.get("enabled")
        if type(allow) is not bool or params.get("confirmed") is not True:
            raise ValueError("Confirm the session trace setting for this project")
        if allow:
            service._write(
                "INSERT OR REPLACE INTO settings VALUES(?,?)", (ACCESS_KEY + project, "true")
            )
        else:
            service._write("DELETE FROM settings WHERE key=?", (ACCESS_KEY + project,))
        return {"enabled": allow}
    if not enabled(service, project):
        raise ValueError("Enable session traces for this project before viewing or exporting them")
    if action == "list":
        return _list(service, project, params)
    job = params["run"]
    if action == "inspect":
        return _details(service, project, job)
    if action.startswith("case."):
        from .factory_supertrace import handle_trace_case

        if not isinstance(job, str) or not 1 <= len(job) <= 128:
            raise ValueError("Choose a finished coding session in this project")
        with service.lock:
            if not enabled(service, project):
                raise ValueError("Enable session traces for this project")
            rows = service._all(
                "SELECT status FROM jobs WHERE project=? AND id=? AND kind='task'",
                (project, job),
            )
            if not rows or rows[0]["status"] not in TERMINAL_STATUSES or job in service.processes:
                raise ValueError("Choose a finished coding session in this project")
            return handle_trace_case(
                root, action, params, source="coding_session", outcome=rows[0]["status"]
            )

    def projector(_root, reference):
        return _project(service, project, reference)

    if action == "download":
        return supertrace_export.download(root, job, projector=projector)
    if action in {"preview", "enqueue"}:
        settings = {
            "destination": params["destination"],
            "endpoint": params.get("endpoint", ""),
            "routing": params.get("routing", ""),
            "projector": projector,
        }
        if action == "preview":
            return supertrace_export.preview(root, job, **settings)
        return supertrace_export.enqueue(root, job, approved_digest=params["digest"], **settings)
    raise ValueError("Unknown session trace action")


def quorum_snapshot(state: dict, progress: dict) -> dict:
    """Project the in-flight attempt using the same fields as the saved private trace."""
    from superqode.factory.supertrace import quorum_trace

    for key in (
        "stage",
        "round",
        "execution_target",
        "superagentos",
        "agents",
        "collaboration_events",
        "provider_calls",
    ):
        if key in progress:
            state[key] = progress[key]
    return quorum_trace(state)
