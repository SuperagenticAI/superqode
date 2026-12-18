"""Private ATIF v2 capture. Native sessions remain the authority for resume."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .events import observation_key, tool_fields, trajectory_observer

NS = "dev.superqode"
SAFE_TOOLS = frozenset(
    """
bash read read_file edit edit_file write write_file insert_text multi_edit patch grep
glob list_directory web_search web_fetch code_search repo_search local_code_search
run_code python python_program mcp_code_mode ask_subagent llm_query todo_read todo_write
""".split()
)
MAX_EVENTS = 50000
OMITTED = {"redactions": [{"strategy": "omitted", "reason": "policy"}]}


def _part(text, content):
    # Never record fragments. Filter whole, explicitly selected visible messages.
    if not content or not isinstance(text, str) or not text or len(text) > 65536:
        return {"text": "[omitted]", "modified_fields": {"text": OMITTED}}
    from superqode.app.feedback_bundle import redact_feedback
    from superqode.tools.env_policy import is_secret_name

    clean = redact_feedback(
        text,
        secrets=[v for k, v in os.environ.items() if is_secret_name(k)],
        paths=[str(Path.home()), str(Path.cwd())],
    )
    if not isinstance(clean, str) or clean != text or len(clean.encode()) > 16384:
        return _part(None, False)
    return {"text": clean}


def metrics(data):
    """Only normalized, inclusive gateway totals belong on model steps."""
    out = {}
    for field_name, aliases in {
        "input_tokens": ("tokens_in", "input_tokens", "prompt_tokens"),
        "output_tokens": ("tokens_out", "output_tokens", "completion_tokens"),
        "cache_read_tokens": ("tokens_cached", "cache_read_tokens", "cached_tokens"),
        "cache_write_tokens": ("cache_write_tokens",),
        "reasoning_tokens": ("reasoning_tokens",),
    }.items():
        value = next((data[k] for k in aliases if data.get(k) is not None), None)
        if type(value) is int and 0 <= value < 2**53:
            out[field_name] = value
    if "input_tokens" not in out or out["input_tokens"] < out.get("cache_read_tokens", 0) + out.get(
        "cache_write_tokens", 0
    ):
        out.pop("cache_read_tokens", None)
        out.pop("cache_write_tokens", None)
    if "output_tokens" not in out or out["output_tokens"] < out.get("reasoning_tokens", 0):
        out.pop("reasoning_tokens", None)
    cost = data.get("cost_usd")
    if (
        data.get("cost_currency") in (None, "USD")
        and type(cost) in (int, float)
        and 0 <= cost < 1e12
        and math.isfinite(cost)
    ):
        out["cost_usd"] = cost
    return out


@dataclass
class Branch:
    identity: str
    turn: str | None = None
    calls: dict = field(default_factory=dict)
    ended: bool = False
    has_step: bool = False
    has_model: bool = False
    last_text: str | None = None
    has_actions: bool = False
    measured: bool = False


def _private_dir(root):
    root = Path(root).absolute()
    import sys

    if sys.platform == "darwin" and root.parts[1:2] in (("var",), ("tmp",)):
        root = Path("/private", *root.parts[1:])
    if ".." in root.parts:
        raise ValueError("Use an ATIF directory without parent traversal")
    for item in (*reversed(root.parents), root):
        if item.is_symlink():
            raise ValueError("ATIF directories must not use symbolic links")
        item.mkdir(mode=0o700, exist_ok=True)
    dest = root / ("run-" + uuid4().hex)
    dest.mkdir(mode=0o700)
    return dest


def _sdk():
    try:
        import atif
        from atif import v2
        from atif import consolidate, hydrate, validate  # noqa: F401

        v2.EventRecord
    except (ImportError, AttributeError) as exc:
        raise RuntimeError("ATIF v2 requires superqode[atif] with the typed ATIF 2 SDK") from exc
    return atif


def recover_file(source, target):
    """Recover complete NDJSON lines, leaving a partial final line untouched."""
    import tempfile

    source, target = Path(source), Path(target)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Expected a regular local file up to 128 MiB")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        clean = Path(tmp) / "recovered.atif-e.jsonl"
        with source.open("rb") as src, clean.open("xb") as dest:
            for i, line in enumerate(src):
                if i > MAX_EVENTS or len(line) > 16 * 1024 * 1024:
                    raise ValueError("ATIF recovery limit reached")
                if not line.endswith(b"\n"):
                    break
                row = json.loads(line)
                if i == 0 and row.get("meta", {}).get("document_type") != "events":
                    raise ValueError("Expected ATIF v2 events")
                dest.write(line)
        consolidate_file(clean, target)


def consolidate_file(source, target, *, expected=None):
    """Rebuild from local NDJSON only. Publish after validation, without overwrites."""
    atif = _sdk()
    source, target = Path(source), Path(target)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Expected a local ATIF event file of at most 128 MiB")
    if atif.validate(source):
        raise ValueError("ATIF event validation failed")
    doc = atif.hydrate(atif.consolidate(atif.load(source)), recompute=False)
    tmp = target.with_name("." + uuid4().hex + ".tmp")
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            atif.dump(doc, stream)
            stream.flush()
            os.fsync(stream.fileno())
        if atif.validate(tmp):
            raise ValueError("ATIF trajectory validation failed")
        if expected:
            with tmp.open() as handle:
                actual = {
                    row["trajectory_id"]: row["trajectory"]["status"]
                    for row in map(json.loads, handle)
                    if row["type"] == "trajectory"
                }
            if not all(actual.get(k) == v for k, v in expected.items()):
                raise ValueError("Unexpected consolidated trajectory status")
        os.link(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


class Recording:
    def __init__(self, root, content):
        atif = _sdk()
        self.dir = _private_dir(root)
        self.events = self.dir / "trajectory.atif-e.jsonl"
        self.final = self.dir / "trajectory.atif.jsonl"
        self.content = content
        self.session = uuid4().hex
        self.branches = {"": Branch(uuid4().hex)}
        self.seen = set()
        self.count = 0
        self.unknown = 0
        self.aliases = {}
        self.wait_ms = 0
        self.writer = atif.EventWriter(self.events, mode="x", auto_seq=True)
        self.writer.__enter__()
        self.events.chmod(0o600)
        self.closed = False
        self.status = "running"
        self.stamp = None

    def emit(self, b, **payload):
        from atif import v2

        self.count += 1
        if self.count > MAX_EVENTS or self.events.stat().st_size > 120 * 1024 * 1024:
            raise ValueError("ATIF capture limit reached")
        if "step" in payload:
            b.has_step = True
        self.writer.write(
            v2.EventRecord(
                session_id=self.session,
                trajectory_id=b.identity,
                event=v2.TrajectoryEvent(
                    event_id=f"e{self.count}", timestamp=self.stamp, **payload
                ),
            )
        )

    def start(self, prompt):
        self.stamp = self.stamp or datetime.now(timezone.utc).isoformat()
        b = self.branches[""]
        self.emit(
            b,
            trajectory={
                "agent": {"name": "superqode"},
                "extensions": {NS: {"capture": "filtered" if self.content else "structure"}},
            },
        )
        self.emit(b, step={"source": "user", "content": [_part(prompt, self.content)]})

    def agent(self, b, **fields):
        if not b.turn:
            b.turn = uuid4().hex
            b.has_actions = False
        b.has_model = True
        self.emit(b, response_id=b.turn, step={"source": "agent", **fields})

    def action(self, b, d):
        raw = str(d.get("tool_call_id") or d.get("id") or "")
        name = str(d.get("tool_name") or d.get("function_name") or "tool")
        safe = name if name in SAFE_TOOLS else ("mcp_tool" if name.startswith("mcp_") else "tool")
        key = f"a{self.count + 1}"
        operation = {
            "read_file": "file_read",
            "read": "file_read",
            "bash": "shell_command",
            "grep": "file_search",
            "glob": "file_list",
            "list_directory": "file_list",
            "web_fetch": "web_fetch",
            **{
                k: "file_write"
                for k in (
                    "edit",
                    "edit_file",
                    "write",
                    "write_file",
                    "multi_edit",
                    "insert_text",
                    "patch",
                )
            },
            **{
                k: "search"
                for k in ("web_search", "local_code_search", "code_search", "repo_search")
            },
        }.get(safe)
        extra = {"observation_id": self.observation_id}
        # Canonical path/command/query fields are mandatory. Do not invent them.
        if operation:
            extra["operation"] = operation
        action = {"action_id": key, "name": safe, "type": "tool", "extensions": {NS: extra}}
        parent = b.calls.get(str(d.get("parent_tool_call_id") or ""))
        if parent:
            action["parent_action_id"] = parent[0]
        if "arguments" in d:
            action["modified_fields"] = {"arguments": OMITTED}
        if safe in {"python", "run_code", "python_program"}:
            action["canonical"] = {"script_exec": {"language": "python"}}
        target = d.get("mcp_target")
        if isinstance(target, (tuple, list)) and len(target) == 2:
            server, tool = map(str, target)
            alias = self.aliases.setdefault(("server", server), f"server-{len(self.aliases) + 1}")
            tool_alias = self.aliases.setdefault(
                ("tool", server, tool), f"tool-{len(self.aliases) + 1}"
            )
            action["canonical"] = {"mcp": {"server_name": alias, "tool_name": tool_alias}}
        if safe == "llm_query":
            action["type"] = "internal"
        if raw and raw in b.calls:
            self.unknown += 1
            b.calls[raw] = None
        else:
            b.calls[raw or key] = (key, name)
        self.agent(b, actions=[action])
        b.has_actions = True
        return key

    def result(self, b, d, approval=False):
        raw = str(d.get("tool_call_id") or d.get("id") or "")
        if not raw:
            candidates = [k for k, v in b.calls.items() if v and v[1] == d.get("tool_name")]
            if len(candidates) == 1:
                raw = candidates[0]
        entry = b.calls.get(raw)
        if not entry:
            self.unknown += 1
            return
        action = {"action_id": entry[0]}
        if approval:
            decision = {"approve": "approved", "reject": "rejected"}.get(d.get("action"))
            if not decision:
                return
            action["approval"] = {"authority": "user", "decision": decision}
        else:
            b.calls.pop(raw)
            action["end_time"] = self.stamp
            if type(d.get("success")) is bool:
                action["errored"] = not d["success"]
            if "output" in d or d.get("error"):
                action["output"] = [_part(None, False)]
            if entry[1] == "llm_query" and (usage := metrics(d)):
                action["metrics"] = usage
        self.emit(b, action=action)

    def accept(self, event):
        if event.event_id in self.seen:
            return
        if len(self.seen) >= MAX_EVENTS:
            raise ValueError("Too many source events")
        self.seen.add(event.event_id)
        self.observation_id = observation_key(event)
        self.stamp = datetime.fromtimestamp(event.timestamp, timezone.utc).isoformat()
        kind = (
            event.type.removeprefix("adapter.")
            .replace("model.response", "model_response")
            .replace("turn.complete", "turn_complete")
            .replace("subagent.", "subagent_")
            .replace("nested.", "nested_")
        )
        d = tool_fields(event.data)
        child = str(d.get("child_id") or "")
        b = self.branches.get(child)
        if kind == "subagent_result":
            key = str(d.get("agent_id") or "")
            sub = self.branches.get(key)
            if key and sub and not sub.ended:
                status = d.get("status")
                end = (
                    "cancelled"
                    if status == "cancelled"
                    else (
                        "failed" if d.get("success") is False or status == "failed" else "completed"
                    )
                )
                self.end(sub, end)
                for owner in self.branches.values():
                    if owner.calls.get(key) and owner.calls[key][1] == "ask_subagent":
                        self.result(owner, {"tool_call_id": key, "success": end == "completed"})
                        break
            return
        if not b or b.ended:
            return
        if kind == "subagent_start":
            key = str(d.get("agent_id") or "")
            if not key or key in self.branches:
                return
            sub = self.branches[key] = Branch(uuid4().hex)
            patch = {
                "parent_reason": "subagent",
                "parent_trajectory_id": b.identity,
                "agent": {"name": "superqode"},
            }
            parent = b.calls.get(str(d.get("parent_tool_call_id") or ""))
            if parent:
                patch["parent_action_id"] = parent[0]
            if parent and parent[1] == "run_code":
                action_key = self.action(
                    b,
                    {
                        "tool_name": "ask_subagent",
                        "tool_call_id": key,
                        "parent_tool_call_id": d["parent_tool_call_id"],
                    },
                )
                patch["parent_action_id"] = action_key
                self.emit(
                    b,
                    action={
                        "action_id": action_key,
                        "canonical": {"subagent": {"trajectory_id": sub.identity}},
                    },
                )
            self.emit(sub, trajectory=patch)
        elif kind == "compaction_wait":
            self.wait_ms += d.get("blocked_ms", 0)
        elif kind == "compaction_usage":
            # Maintenance inference is separate from the root coding model call.
            sub = Branch(uuid4().hex)
            self.emit(
                sub,
                trajectory={
                    "parent_reason": "compaction",
                    "parent_trajectory_id": b.identity,
                    "agent": {"name": "superqode-compaction"},
                },
            )
            usage = metrics(d)
            self.agent(sub, content=[_part(None, False)], **({"metrics": usage} if usage else {}))
            self.end(sub, "completed")
        elif kind == "model_response":
            b.turn = None
            usage = metrics(d)
            b.measured = True
            self.agent(b, content=[_part(None, False)], **({"metrics": usage} if usage else {}))
        elif kind in ("tool_call", "tool.requested", "nested_call"):
            self.action(b, d)
        elif kind in ("tool_result", "tool.completed", "nested_result", "approval_decision"):
            self.result(b, d, kind == "approval_decision")
        elif kind == "turn_complete":
            usage = d.get("usage") or {}
            if usage:
                self.agent(b, content=[_part(None, False)], metrics=metrics(usage))
                b.measured = True
            b.turn = None
        elif kind in ("harness.compaction.end", "context_compacted"):
            info = {
                "trigger": "limit",
                "boundary": "replace"
                if d.get("strategy") in {"summary", "background"}
                else "truncate",
            }
            for field_name in ("tokens_before", "tokens_after"):
                if type(d.get(field_name)) is int and d[field_name] >= 0:
                    info[field_name] = d[field_name]
            self.emit(b, step={"source": "system", "compaction": info})
            b.turn = None
        elif kind == "message.created" and d.get("role") == "assistant":
            b.last_text = d.get("content") if self.content else None
        elif kind in {
            "approval_resumed",
            "run_end",
            "run.failed",
            "run.cancelled",
            "run.completed",
            "model.completed",
        }:
            if kind == "model.completed":
                if not b.measured and (totals := metrics(d.get("usage") or {})):
                    self.emit(
                        b,
                        trajectory={"final_metrics": {"total_" + k: v for k, v in totals.items()}},
                    )
                return
            self.status = {
                "run.failed": "failed",
                "run.cancelled": "cancelled",
                "run.completed": "completed",
            }.get(
                kind,
                {
                    "succeeded": "completed",
                    "failed": "failed",
                    "cancelled": "cancelled",
                    "needs_approval": "running",
                }.get(d.get("status"), "running"),
            )
            if not b.measured and (usage := metrics(d)):
                self.emit(
                    b, trajectory={"final_metrics": {"total_" + k: v for k, v in usage.items()}}
                )

    def end(self, b, status):
        if not b.has_step:
            self.emit(b, step={"source": "user", "content": [_part(None, False)]})
        self.emit(
            b,
            trajectory={
                "status": status,
                "extensions": {
                    NS: {
                        "capture": "filtered" if self.content else "structure",
                        "compaction_wait_ms": self.wait_ms,
                        "unmatched_events": self.unknown,
                        "pending_actions": len(b.calls),
                    }
                },
            },
        )
        b.ended = True

    def close(self):
        if not self.closed:
            self.closed = True
            self.writer.__exit__(None, None, None)

    def finish(self, answer=None, status=None):
        try:
            root = self.branches[""]
            self.stamp = datetime.now(timezone.utc).isoformat()
            end = status or self.status
            if end == "completed" and (
                not root.has_model or (self.content and (answer or root.last_text))
            ):
                if root.has_actions:
                    root.turn = None
                self.agent(root, content=[_part(answer or root.last_text, self.content)])
            for sub in list(self.branches.values())[1:]:
                if not sub.ended:
                    self.end(sub, "running" if end == "completed" else end)
            self.end(root, end)
        finally:
            self.close()
        consolidate_file(self.events, self.final, expected={root.identity: end})
        return {"events": str(self.events), "trajectory": str(self.final), "status": end}


class Archive:
    """One recording per kernel run, independent of stdout and native storage."""

    def __init__(self, root, prompt, content=False):
        self.root = root
        self.prompt = prompt
        self.content = content
        self.runs = {}
        self.first = Recording(root, content)
        self.errors = False
        self.paths = []

    def __enter__(self):
        self.token = trajectory_observer.set(self)
        return self

    def __call__(self, event):
        if self.errors:
            return
        try:
            key = event.run_id or "protocol"
            if key not in self.runs:
                rec = self.first if not self.runs else Recording(self.root, self.content)
                self.runs[key] = rec
                rec.stamp = datetime.fromtimestamp(event.timestamp, timezone.utc).isoformat()
                rec.start(self.prompt if rec is self.first else None)
            rec = self.runs[key]
            if not rec.closed:
                rec.accept(event)
        except Exception:
            # Never retry a model request or tool side effect on observer failure.
            self.errors = True

    def finish(self, answers=None, status=None):
        if not self.errors:
            try:
                for key, rec in self.runs.items():
                    if not rec.closed:
                        self.paths.append(rec.finish((answers or {}).get(key), status))
            except Exception as exc:
                self.errors = True
                raise RuntimeError(
                    "ATIF export failed after execution. Do not repeat tool effects."
                ) from exc
        if self.errors or not self.paths:
            raise RuntimeError("ATIF capture incomplete. Check the event file before retrying.")
        return self.paths

    def __exit__(self, kind, exc, tb):
        trajectory_observer.reset(self.token)
        try:
            if exc and not self.errors:
                self.finish(status="failed" if isinstance(exc, Exception) else "cancelled")
        except Exception:
            pass
        finally:
            self.first.close()
            if not self.runs:
                # Preflight succeeded but dispatch never started.
                try:
                    self.first.events.unlink(missing_ok=True)
                    self.first.events.parent.rmdir()
                except OSError:
                    pass
            for rec in self.runs.values():
                rec.close()
