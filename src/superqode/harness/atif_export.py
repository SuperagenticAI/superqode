"""Write an ATIF-v1.8 trajectory from harness events.

Harbor's atif-scan reads this JSON shape. SuperQode's own log is session
JSONL plus harness events, which do not carry tool-call ids or per-call
token splits. This module pairs each tool call with the next result of the
same name and puts the run's token totals on the last agent step.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ATIF_SCHEMA_VERSION = "ATIF-v1.8"

_TOOL_EVENTS = {"tool_call", "tool.requested"}
_RESULT_EVENTS = {"tool_result", "tool.completed"}


def write_atif_trajectory(path: str | Path, trajectory: dict[str, Any]) -> Path:
    """Write one ATIF document. Parent directories are created."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(trajectory, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    return target


def build_atif_trajectory(
    events: Any,
    *,
    prompt: str,
    final_message: str | None = None,
    session_id: str | None = None,
    trajectory_id: str | None = None,
    harness: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    cost_usd: float | None = None,
    agent_version: str | None = None,
) -> dict[str, Any]:
    """Build an ATIF-v1.8 document from kernel events or protocol events."""
    rows = list(events or ())
    observed = _observe(rows)
    session = session_id or observed.session_id or trajectory_id or "session"
    run_id = trajectory_id or observed.run_id
    harness_name = harness or observed.harness
    model_name = model or observed.model or "unknown"
    answer = final_message if final_message is not None else observed.final_message
    tokens_in = prompt_tokens if prompt_tokens is not None else observed.prompt_tokens
    tokens_out = completion_tokens if completion_tokens is not None else observed.completion_tokens
    cost = cost_usd if cost_usd is not None else observed.cost_usd

    steps: list[dict[str, Any]] = [
        _step(
            1,
            "user",
            prompt or "",
            timestamp=observed.user_timestamp,
        )
    ]
    reasoning = "\n\n".join(part for part in observed.reasoning if part).strip()
    if observed.calls:
        tool_step = _tool_step(
            2,
            calls=observed.calls,
            results=observed.results,
            reasoning=reasoning,
            timestamp=observed.tool_timestamp,
        )
        steps.append(tool_step)
        reasoning = ""
    if answer or not observed.calls:
        steps.append(
            _step(
                len(steps) + 1,
                "agent",
                answer or "",
                reasoning=reasoning,
                timestamp=observed.final_timestamp,
            )
        )

    metrics = _metrics(tokens_in, tokens_out, cost)
    if metrics and steps[-1]["source"] == "agent":
        steps[-1]["metrics"] = metrics

    agent: dict[str, Any] = {
        "name": "superqode",
        "version": agent_version or _package_version(),
        "model_name": model_name,
    }
    agent_extra = {
        key: value
        for key, value in {
            "harness": harness_name,
            "provider": provider or observed.provider,
        }.items()
        if value
    }
    if agent_extra:
        agent["extra"] = agent_extra

    trajectory: dict[str, Any] = {
        "schema_version": ATIF_SCHEMA_VERSION,
        "session_id": session,
        "agent": agent,
        "steps": steps,
    }
    if run_id:
        trajectory["trajectory_id"] = run_id
    final_metrics = _final_metrics(metrics, len(steps))
    if final_metrics:
        trajectory["final_metrics"] = final_metrics
    extra = _root_extra(observed, harness_name, provider)
    if extra:
        trajectory["extra"] = extra
    return trajectory


class _Observed:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.results: list[dict[str, Any]] = []
        self.orphan_results: list[dict[str, Any]] = []
        self.reasoning: list[str] = []
        self.session_id: str | None = None
        self.run_id: str | None = None
        self.harness: str | None = None
        self.provider: str | None = None
        self.model: str | None = None
        self.final_message: str = ""
        self.prompt_tokens: int | None = None
        self.completion_tokens: int | None = None
        self.cost_usd: float | None = None
        self.user_timestamp: str | None = None
        self.tool_timestamp: str | None = None
        self.final_timestamp: str | None = None


def _observe(rows: list[Any]) -> _Observed:
    observed = _Observed()
    for event in rows:
        kind = _type_of(event)
        data = _data_of(event)
        stamp = _timestamp_of(event)
        if observed.session_id is None:
            observed.session_id = _text(data.get("session_id") or _field(event, "session_id"))
        if observed.run_id is None:
            observed.run_id = _text(data.get("run_id") or _field(event, "run_id"))
        if kind in {"run_start", "run.started"}:
            observed.harness = observed.harness or _harness_name(data)
            observed.provider = observed.provider or _text(data.get("provider"))
            observed.model = observed.model or _text(data.get("model"))
            observed.user_timestamp = observed.user_timestamp or stamp
        elif kind in {"thinking", "reasoning"}:
            text = _text(data.get("text") or data.get("reasoning") or data.get("content"))
            if text:
                observed.reasoning.append(text)
        elif kind in _TOOL_EVENTS:
            observed.tool_timestamp = observed.tool_timestamp or stamp
            observed.calls.append(_call_record(data, len(observed.calls) + 1))
        elif kind in _RESULT_EVENTS:
            observed.tool_timestamp = observed.tool_timestamp or stamp
            observed.results.append(_result_record(data))
        elif kind == "model.completed":
            usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            observed.prompt_tokens = _int_or_none(
                usage.get("input_tokens") or usage.get("prompt_tokens")
            )
            observed.completion_tokens = _int_or_none(
                usage.get("output_tokens") or usage.get("completion_tokens")
            )
            observed.cost_usd = _float_or_none(usage.get("cost_usd"))
            observed.model = observed.model or _text(data.get("model"))
            observed.provider = observed.provider or _text(data.get("provider"))
            observed.final_timestamp = stamp or observed.final_timestamp
        elif kind in {"run_end", "model_result"}:
            if kind == "run_end":
                prompt_tokens = _int_or_none(data.get("tokens_in"))
                completion_tokens = _int_or_none(data.get("tokens_out"))
                cost = _float_or_none(data.get("cost_usd"))
                if prompt_tokens is not None:
                    observed.prompt_tokens = prompt_tokens
                if completion_tokens is not None:
                    observed.completion_tokens = completion_tokens
                if cost is not None:
                    observed.cost_usd = cost
            observed.final_timestamp = stamp or observed.final_timestamp
        elif kind == "message.created" and data.get("role") == "assistant":
            observed.final_message = str(data.get("content") or "")
            observed.final_timestamp = stamp or observed.final_timestamp
    paired, orphans = _pair(observed.calls, observed.results)
    observed.results = paired
    observed.orphan_results = orphans
    return observed


def _pair(
    calls: list[dict[str, Any]], results: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Match results to calls. Explicit ids win, then same-name FIFO order."""
    used: set[int] = set()
    paired: list[dict[str, Any]] = []
    for call in calls:
        match = _match_index(call, results, used, by_id=True)
        if match is None:
            match = _match_index(call, results, used, by_id=False)
        if match is None:
            continue
        used.add(match)
        paired.append({**results[match], "source_call_id": call["tool_call_id"]})
    orphans = [results[index] for index in range(len(results)) if index not in used]
    return paired, orphans


def _match_index(
    call: dict[str, Any],
    results: list[dict[str, Any]],
    used: set[int],
    *,
    by_id: bool,
) -> int | None:
    for index, result in enumerate(results):
        if index in used:
            continue
        if by_id:
            result_id = result.get("tool_call_id") or ""
            if result_id and result_id == call.get("tool_call_id"):
                return index
        elif result.get("tool_name") == call.get("function_name"):
            return index
    return None


def _tool_step(
    step_id: int,
    *,
    calls: list[dict[str, Any]],
    results: list[dict[str, Any]],
    reasoning: str,
    timestamp: str | None,
) -> dict[str, Any]:
    linked = {item["source_call_id"] for item in results if item.get("source_call_id")}
    tool_calls = [
        {
            "tool_call_id": call["tool_call_id"],
            "function_name": call["function_name"],
            "arguments": call["arguments"],
        }
        for call in calls
    ]
    step = _step(step_id, "agent", "", reasoning=reasoning, timestamp=timestamp)
    if tool_calls:
        step["tool_calls"] = tool_calls
    observation_results = [
        {"source_call_id": item["source_call_id"], "content": item["content"]}
        for item in results
        if item.get("source_call_id") in linked
    ]
    if observation_results:
        step["observation"] = {"results": observation_results}
    unpaired = [call["tool_call_id"] for call in calls if call["tool_call_id"] not in linked]
    if unpaired:
        step["extra"] = {"unpaired_tool_calls": unpaired}
    return step


def _step(
    step_id: int,
    source: str,
    message: str,
    *,
    reasoning: str = "",
    timestamp: str | None = None,
) -> dict[str, Any]:
    step: dict[str, Any] = {
        "step_id": step_id,
        "source": source,
        "message": message,
    }
    if timestamp:
        step["timestamp"] = timestamp
    if source == "agent" and reasoning:
        step["reasoning_content"] = reasoning
    return step


def _call_record(data: dict[str, Any], index: int) -> dict[str, Any]:
    name = (
        _text(data.get("tool_name") or data.get("function_name") or data.get("name")) or "unknown"
    )
    raw_id = _text(data.get("tool_call_id") or data.get("id"))
    arguments = data.get("arguments")
    if not isinstance(arguments, dict):
        arguments = {}
    return {
        "tool_call_id": raw_id or f"call_{index}",
        "function_name": name,
        "arguments": _json_object(arguments),
    }


def _result_record(data: dict[str, Any]) -> dict[str, Any]:
    success = data.get("success")
    output = data.get("output")
    error = data.get("error")
    if success is False:
        parts = [str(error or "").strip(), str(output or "").strip()]
        content = "\n".join(part for part in parts if part)
    else:
        content = output if isinstance(output, str) else _json_text(output)
        if not content and error:
            content = str(error)
    return {
        "tool_name": _text(data.get("tool_name") or data.get("function_name") or data.get("name")),
        "tool_call_id": _text(data.get("tool_call_id") or data.get("source_call_id")),
        "content": content or "",
    }


def _metrics(
    prompt_tokens: int | None, completion_tokens: int | None, cost_usd: float | None
) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    if prompt_tokens is not None:
        metrics["prompt_tokens"] = int(prompt_tokens)
    if completion_tokens is not None:
        metrics["completion_tokens"] = int(completion_tokens)
    if cost_usd is not None:
        metrics["cost_usd"] = float(cost_usd)
    if metrics:
        metrics["extra"] = {"scope": "run_total"}
    return metrics


def _final_metrics(metrics: dict[str, Any], step_count: int) -> dict[str, Any]:
    final: dict[str, Any] = {"total_steps": step_count}
    if "prompt_tokens" in metrics:
        final["total_prompt_tokens"] = metrics["prompt_tokens"]
    if "completion_tokens" in metrics:
        final["total_completion_tokens"] = metrics["completion_tokens"]
    if "cost_usd" in metrics:
        final["total_cost_usd"] = metrics["cost_usd"]
    return final


def _root_extra(_observed: _Observed, harness: str | None, provider: str | None) -> dict[str, Any]:
    extra: dict[str, Any] = {
        "usage_scope": "run_total_on_last_agent_step",
    }
    if _observed.orphan_results:
        extra["unpaired_observations"] = [
            {"tool_name": item.get("tool_name") or "", "content": item.get("content") or ""}
            for item in _observed.orphan_results
        ]
    if harness:
        extra["harness"] = harness
    if provider:
        extra["provider"] = provider
    return extra


def _harness_name(data: dict[str, Any]) -> str | None:
    descriptor = data.get("descriptor")
    if isinstance(descriptor, dict):
        meta = descriptor.get("metadata")
        if isinstance(meta, dict) and meta.get("spec"):
            return str(meta["spec"])
        if descriptor.get("id"):
            return str(descriptor["id"])
    return _text(data.get("harness") or data.get("harness_id"))


def _type_of(event: Any) -> str:
    if isinstance(event, dict):
        return str(event.get("type") or "")
    return str(getattr(event, "type", "") or "")


def _data_of(event: Any) -> dict[str, Any]:
    if isinstance(event, dict):
        data = event.get("data") or {}
    else:
        data = getattr(event, "data", {}) or {}
    return data if isinstance(data, dict) else {}


def _field(event: Any, name: str) -> Any:
    if isinstance(event, dict):
        return event.get(name)
    return getattr(event, name, None)


def _timestamp_of(event: Any) -> str | None:
    raw = _field(event, "timestamp")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if isinstance(raw, (int, float)) and raw > 0:
        return datetime.fromtimestamp(raw, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _json_object(value: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(json.dumps(value, default=str))
    except (TypeError, ValueError):
        return {}


def _json_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        return json.dumps(value, default=str, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _package_version() -> str:
    try:
        from superqode import __version__
    except Exception:
        return "0"
    return str(__version__)
