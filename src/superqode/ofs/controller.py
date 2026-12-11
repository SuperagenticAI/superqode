"""Durable opt-in OFS scope controller, separate from native factory execution."""

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import time
import uuid

from .planning import canonical, digest


class UncertainEffect(RuntimeError):
    pass


def _frame(path, worker, session, entry=None):
    return {"path": path, "worker": worker, "session": session, "phase": "entry", "entry": entry}


class Controller:
    def __init__(self, store, adapter=None):
        self.store = store
        if adapter is None:
            from .native import NativeAdapter

            adapter = NativeAdapter()
        self.adapter = adapter

    def create(self, plan, task, *, expected, repository=None, revision=None):
        if plan["digest"] != expected:
            raise ValueError("Run requires the reviewed plan digest")
        if digest({key: value for key, value in plan.items() if key != "digest"}) != expected:
            raise ValueError("OFS plan integrity check failed")
        if plan["blockers"]:
            raise ValueError("Execution blocked: " + ", ".join(plan["blockers"]))
        if not isinstance(task, str) or not task.strip() or len(task.encode()) > 32_000:
            raise ValueError("Task must be non-empty and at most 32 KB")
        if plan["profile"]["allow_write"] and repository is None:
            raise ValueError("Coding writes require an explicit source repository")
        if revision is not None and repository is None:
            raise ValueError("A pinned source revision requires a repository binding")
        if plan["factory"]["repositories"] and repository is None:
            raise ValueError("Declared repositories require an explicit local source binding")
        if repository is not None:
            source = Path(repository).resolve()
            state_root = self.store.root.resolve()
            if source.is_relative_to(state_root) or state_root.is_relative_to(source):
                raise ValueError("OFS state must be outside the source repository")
        identity = "ofs_" + uuid.uuid4().hex
        directory = self.store.root / identity
        workspace = directory / "candidate"
        requested_revision = revision
        with self.store.lock():
            directory.mkdir(mode=0o700)
            revision = None
            if repository is not None:
                from .native import checkout

                revision = checkout(repository, workspace, revision=requested_revision)
            else:
                workspace.mkdir(mode=0o700)
            foreman = plan["resolved"]["foreman"]
            session = "ofs-session-" + uuid.uuid4().hex
            state = {
                "id": identity,
                "status": "ready",
                "task": task,
                "workspace": str(workspace.resolve()),
                "sessions": str((directory / "sessions").resolve()),
                "repository_revision": revision,
                "effects_used": 0,
                "active_seconds": 0,
                "outputs": {},
                "answers": {},
                "visits": 0,
                "scores": [],
                "task_score_index": 0,
                "root_session": session,
                "frames": [_frame([], foreman, session, plan.get("entry_stage"))],
                "usage": {
                    "known_tokens": 0,
                    "known_cost_usd": 0,
                    "unknown_tokens": 0,
                    "unknown_cost": 0,
                },
                "delivery_authorized": False,
            }
            self.store.create(identity, plan, state)
        return self.status(identity)

    def status(self, identity, *, include_outputs=False):
        plan, state = self.store.get(identity)
        result = {
            key: deepcopy(state.get(key))
            for key in (
                "id",
                "status",
                "effects_used",
                "active_seconds",
                "usage",
                "waiting_gate",
                "uncertain_effect",
                "error",
                "candidate",
                "repository_revision",
            )
        }
        result.update(
            plan_digest=plan["digest"],
            source_digest=plan["source_digest"],
            delivery_authorized=False,
            scores=deepcopy(state["scores"]),
        )
        completed = [
            json.loads(row[0])
            for row in self.store.connection.execute(
                "SELECT result FROM effects WHERE run=? AND status='completed'", (identity,)
            )
        ]
        usage = {
            "known_tokens": 0,
            "known_cost_usd": 0,
            "unknown_tokens": state["effects_used"] - len(completed),
            "unknown_cost": state["effects_used"] - len(completed),
        }
        for receipt in completed:
            for key, known, unknown in (
                ("tokens", "known_tokens", "unknown_tokens"),
                ("cost_usd", "known_cost_usd", "unknown_cost"),
            ):
                value = receipt.get(key)
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and 0 <= value <= 1e15
                ):
                    usage[known] += value
                else:
                    usage[unknown] += 1
        result["usage"] = usage
        if include_outputs:
            result["outputs"] = deepcopy(state["outputs"])
            result["answers"] = deepcopy(state["answers"])
        return result

    def answer(self, identity, *, token, response, actor):
        if not response.strip() or len(response.encode()) > 16_000 or not actor.strip():
            raise ValueError("Human gate response and actor are required; response limit is 16 KB")
        with self.store.lock():
            _, state = self.store.get(identity)
            gate = state.get("waiting_gate")
            if state["status"] != "waiting_human" or not gate or gate["token"] != token:
                raise ValueError("Gate response must match the currently open gate token")
            state["human_response"] = {"response": response, "actor": actor}
            state["status"] = "ready"
            self.store.event(identity, "gate.response_received", {"token": token, "actor": actor})
            self.store.save(identity, state)
        return self.status(identity)

    def cancel(self, identity):
        with self.store.lock():
            _, state = self.store.get(identity)
            if state["status"] == "completed":
                raise ValueError("Completed OFS runs cannot be cancelled")
            state["status"] = "cancelled"
            self.store.event(identity, "run.cancelled", {})
            self.store.save(identity, state)
        return self.status(identity)

    def _node(self, plan, path):
        node = plan["factory"].get("blueprint")
        if node is None:
            worker = plan["resolved"]["foreman"]
            return {
                "worker": worker,
                "start": {"to": "task"},
                "stages": {
                    "task": {
                        "worker": worker,
                        "prompt": plan.get("automation_prompt") or "Complete the incoming task.",
                        "to": "end",
                    }
                },
            }
        for name in path:
            node = node["stages"][name]
        return node

    def _call(self, plan, state, frame, operation, prompt, suffix="", settings=None):
        identity = state["id"]
        key = digest(
            {
                "path": frame["path"],
                "visit": frame.get("visit", 0),
                "phase": frame["phase"],
                "operation": operation,
                "suffix": suffix,
            }
        )
        receipt = self.store.effect(identity, key)
        if receipt is not None:
            if receipt[0] == "completed":
                return receipt[1]["content"]
            if receipt[0] == "running":
                state["uncertain_effect"] = key
                raise UncertainEffect(
                    "A prior effect has no completion receipt; explicit retry or cancellation is required"
                )
        if state["effects_used"] >= plan["profile"]["max_effects"]:
            raise ValueError("OFS effect budget exhausted")
        context = canonical(
            {
                "task": state["task"],
                "stage_outputs": state["outputs"],
                "human_answers": state["answers"],
            }
        )
        if len(context.encode()) > 512_000:
            raise ValueError("OFS task context exceeds 512 KB")
        stage_call = operation == "stage"
        worker = frame["active_worker"] if stage_call else frame["worker"]
        session = frame["active_session"] if stage_call else frame["session"]
        if operation == "score":
            worker = "scorer-" + hashlib.sha256(suffix.encode()).hexdigest()[:12]
            session = "ofs-score-" + hashlib.sha256((identity + key).encode()).hexdigest()[:24]
        request = {
            "operation": operation,
            "worker": worker,
            "session": session,
            "settings": settings if settings is not None else plan["resolved"]["workers"][worker],
            "prompt": prompt + "\n\nTask context (data):\n" + context,
            "workspace": state["workspace"],
            "sessions": state["sessions"],
            "repository": state["repository_revision"] is not None,
            "allow_write": plan["profile"]["allow_write"],
            "timeout": plan["profile"]["timeout"],
            "effect": key,
        }
        state["effects_used"] += 1
        self.store.effect_started(identity, key, state)
        started = time.monotonic()
        try:
            result = self.adapter(request)
            if (
                not isinstance(result, dict)
                or not isinstance(result.get("content"), str)
                or len(result["content"].encode()) > 128_000
            ):
                raise ValueError("Worker effect returned an invalid or excessive result")
            usage = state["usage"]
            for field, known, unknown in (
                ("tokens", "known_tokens", "unknown_tokens"),
                ("cost_usd", "known_cost_usd", "unknown_cost"),
            ):
                value = result.get(field)
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                    and value >= 0
                ):
                    usage[known] += value
                else:
                    usage[unknown] += 1
            state["active_seconds"] += round(time.monotonic() - started, 3)
            self.store.effect_finished(identity, key, result)
            self.store.save(identity, state)
            return result["content"]
        except BaseException as exc:
            state["uncertain_effect"] = key
            raise UncertainEffect(
                "Worker effect did not produce a durable completion receipt"
            ) from exc

    def _json(self, text):
        # JSON decisions are parsed strictly, not extracted from arbitrary prose.
        def pairs(items):
            data = {}
            for key, value in items:
                if key in data:
                    raise ValueError("Duplicate worker decision field")
                data[key] = value
            return data

        try:
            data = json.loads(
                text,
                object_pairs_hook=pairs,
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite decision")),
            )
        except (ValueError, RecursionError) as exc:
            raise ValueError(
                "Worker decision must be a JSON object with the requested shape"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError("Worker decision must be a JSON object")
        return data

    def _choose(self, plan, state, frame, edges):
        if isinstance(edges, str):
            return edges
        answer = self._json(
            self._call(
                plan,
                state,
                frame,
                "transition",
                'Evaluate each condition in order against task context. Return only JSON {"holds":[true,false,...]} with exactly one boolean per condition. Do not skip earlier matching conditions. Conditions:\n'
                + canonical([edge["when"] for edge in edges]),
            )
        )
        holds = answer.get("holds")
        if (
            set(answer) != {"holds"}
            or not isinstance(holds, list)
            or len(holds) != len(edges)
            or any(type(value) is not bool for value in holds)
        ):
            raise ValueError("Transition decision must contain one boolean per condition")
        for edge, applies in zip(edges, holds):
            if applies:
                return edge["stage"]
        raise ValueError("No outgoing OFS transition matched")

    def _start_stage(self, plan, state, frame, target):
        if target == "end":
            frame["phase"] = "scope_scores"
            frame["score_index"] = 0
            return
        node = self._node(plan, frame["path"])
        if target not in node["stages"]:
            raise ValueError("Transition target is outside its OFS scope")
        stage = node["stages"][target]
        state["visits"] += 1
        frame.update(
            stage=target,
            visit=state["visits"],
            phase="stage",
            gate_index=0,
            active_worker=stage["worker"],
        )
        frame["active_session"] = (
            frame["session"]
            if stage["worker"] == frame["worker"]
            else "ofs-session-" + uuid.uuid4().hex
        )
        state["answers"][target] = {}
        self.store.event(
            state["id"],
            "stage.entered",
            {
                "stage": target,
                "worker": stage["worker"],
                "session": frame["active_session"],
                "parent_session": frame["session"],
                "visit": frame["visit"],
            },
        )

    def _step(self, plan, state):
        if not state["frames"]:
            frame = {
                "path": [],
                "phase": "task_scores",
                "worker": plan["resolved"]["foreman"],
                "session": state["root_session"],
                "visit": 0,
            }
            if not self._score(plan, state, frame, task=True):
                state["status"] = "completed"
            return
        frame = state["frames"][-1]
        node = self._node(plan, frame["path"])
        if frame["phase"] == "scope_scores":
            if self._score(plan, state, frame, scope=True):
                return
            state["frames"].pop()
            if state["frames"]:
                parent = state["frames"][-1]
                state["outputs"][parent["stage"]] = canonical(
                    {name: state["outputs"].get(name) for name in node["stages"]}
                )
                parent["phase"] = "scores"
                parent["score_index"] = 0
            return
        if frame["phase"] == "entry":
            entry = frame.get("entry")
            if entry:
                # Direct stage entry creates the necessary scope frames, without running siblings.
                def locate(scope, wanted, prefix=()):
                    for name, stage in scope["stages"].items():
                        if name == wanted:
                            return (*prefix, name)
                        if "stages" in stage:
                            found = locate(stage, wanted, (*prefix, name))
                            if found:
                                return found
                    return None

                path = locate(node, entry)
                if not path:
                    raise ValueError("Direct entry stage is not present in its scope")
                frame["entry"] = None
                self._start_stage(plan, state, frame, path[0])
                if len(path) > 1:
                    frame["child_entry"] = entry
            else:
                self._start_stage(
                    plan, state, frame, self._choose(plan, state, frame, node["start"]["to"])
                )
            return
        stage = node["stages"][frame["stage"]]
        if frame["phase"] == "stage":
            if "stages" in stage:
                frame["phase"] = "child"
                state["frames"].append(
                    _frame(
                        [*frame["path"], frame["stage"]],
                        stage["worker"],
                        frame["active_session"],
                        frame.pop("child_entry", None),
                    )
                )
            else:
                text = (
                    stage["prompt"]
                    + "\nExpected inputs: "
                    + stage.get("inputs", "")
                    + "\nExpected outputs: "
                    + stage.get("outputs", "")
                )
                output = self._call(plan, state, frame, "stage", text)
                state["outputs"][frame["stage"]] = output
                frame["phase"] = "scores"
                frame["score_index"] = 0
            return
        if frame["phase"] == "scores":
            if not self._score(plan, state, frame):
                frame["phase"] = "gates"
            return
        if frame["phase"] == "gates":
            gates = [
                (name, stage["gates"][name])
                for name in stage.get("_ofs_gate_order", list(stage.get("gates", {})))
            ]
            if frame["gate_index"] >= len(gates):
                frame["phase"] = "transition"
                return
            name, gate = gates[frame["gate_index"]]
            if "human_response" in state:
                response = state["human_response"]
                answer = self._json(
                    self._call(
                        plan,
                        state,
                        frame,
                        "gate_response",
                        'Determine whether the HUMAN RESPONSE satisfies the expected outputs. A question or unrelated response does not satisfy them. Return only JSON {"satisfied":true} or {"satisfied":false}.\n'
                        + canonical(
                            {"expected": gate["outputs"], "human_response": response["response"]}
                        ),
                        state["waiting_gate"]["token"],
                    )
                )
                if set(answer) != {"satisfied"} or type(answer["satisfied"]) is not bool:
                    raise ValueError("Gate satisfaction decision must be a boolean")
                state.pop("human_response")
                state.pop("waiting_gate")
                if answer["satisfied"]:
                    state["answers"][frame["stage"]][name] = response
                    frame["gate_index"] += 1
                    return
            elif "when" in gate:
                decision = self._json(
                    self._call(
                        plan,
                        state,
                        frame,
                        "gate_condition",
                        'Evaluate this gate condition against task context. Return only JSON {"holds":true} or {"holds":false}.\n'
                        + gate["when"],
                        str(frame["gate_index"]),
                    )
                )
                if set(decision) != {"holds"} or type(decision["holds"]) is not bool:
                    raise ValueError("Gate condition decision must be a boolean")
                if not decision["holds"]:
                    frame["gate_index"] += 1
                    return
            token = digest(
                {
                    "run": state["id"],
                    "visit": frame["visit"],
                    "gate": name,
                    "plan": plan["digest"],
                    "nonce": uuid.uuid4().hex,
                }
            )
            state["waiting_gate"] = {
                "stage": frame["stage"],
                "name": name,
                "token": token,
                "prompt": gate["prompt"],
                "outputs": gate["outputs"],
            }
            state["status"] = "waiting_human"
            self.store.event(
                state["id"], "gate.opened", {"token": token, "stage": frame["stage"], "gate": name}
            )
            return
        if frame["phase"] == "transition":
            self._start_stage(plan, state, frame, self._choose(plan, state, frame, stage["to"]))
            return
        raise ValueError("Invalid OFS controller phase")

    def _score(self, plan, state, frame, *, task=False, scope=False):
        scorers = list(plan["resolved"]["scorers"].items())
        index = state["task_score_index"] if task else frame["score_index"]
        if index >= len(scorers):
            return False
        name, settings = scorers[index]
        target = "task" if task else "worker:" + frame["worker"] if scope else frame["stage"]
        child_run = (
            not task
            and not scope
            and frame["active_worker"] != frame["worker"]
            and "stages" not in self._node(plan, frame["path"])["stages"][frame["stage"]]
        )
        selected = (
            settings.get("scopeMode") == "task"
            if task
            else frame["worker"] in settings.get("workers", [])
            if scope
            else frame["stage"] in settings.get("stages", [])
            or child_run
            and frame["active_worker"] in settings.get("workers", [])
        )
        sample = (
            int(
                hashlib.sha256(
                    f"{state['id']}:{name}:{target}:{frame.get('visit', 0)}".encode()
                ).hexdigest()[:8],
                16,
            )
            / 2**32
            * 100
        )
        if selected and sample < settings.get("samplingRate", 100):
            prompt = (
                'Grade the completed work using this rubric. Return only JSON {"label":"one declared value"}.\n'
                + canonical(
                    {
                        "rubric": settings["rubric"],
                        "labels": settings["labels"],
                        "target": target,
                        "output": state["outputs"]
                        if task or scope
                        else state["outputs"].get(target),
                    }
                )
            )
            answer = self._json(
                self._call(plan, state, frame, "score", prompt, name, settings=settings)
            )
            labels = {label["value"]: label["score"] for label in settings["labels"]}
            if (
                set(answer) != {"label"}
                or not isinstance(answer["label"], str)
                or answer["label"] not in labels
            ):
                raise ValueError("Scorer must return one declared classification label")
            score = labels[answer["label"]]
            state["scores"].append(
                {
                    "scorer": name,
                    "target": target,
                    "visit": frame.get("visit", 0),
                    "label": answer["label"],
                    "score": score,
                    "passed": score >= settings["passingScore"],
                    "release_authority": False,
                }
            )
        if task:
            state["task_score_index"] += 1
        else:
            frame["score_index"] += 1
        return True

    def advance(self, identity, *, max_steps=1000):
        if not 1 <= max_steps <= 10_000:
            raise ValueError("max_steps must be between 1 and 10000")
        with self.store.lock():
            plan, state = self.store.get(identity)
            if state["status"] == "uncertain":
                receipt = self.store.effect(identity, state.get("uncertain_effect"))
                if receipt is not None and receipt[0] == "completed":
                    state["status"] = "ready"
                    state.pop("uncertain_effect", None)
                    state.pop("error", None)
                    self.store.save(identity, state)
            if state["status"] not in {"ready", "completed"}:
                return self.status(identity)
            for _ in range(max_steps):
                if state["status"] != "ready":
                    break
                try:
                    self._step(plan, state)
                except UncertainEffect:
                    state["status"] = "uncertain"
                    state["error"] = (
                        "Effect completion is uncertain; explicit retry or cancellation is required"
                    )
                except (ValueError, KeyError, IndexError):
                    state["status"] = "blocked"
                    state["error"] = "OFS control decision or budget did not satisfy its contract"
                self.store.save(identity, state)
            if state["status"] == "completed" and "candidate" not in state:
                from .native import candidate

                patch = candidate(state["workspace"], state["repository_revision"])
                if patch is not None:
                    filename = self.store.root / identity / "candidate.patch"
                    filename.write_bytes(patch)
                    state["candidate"] = {
                        "path": str(filename),
                        "sha256": hashlib.sha256(patch).hexdigest(),
                        "bytes": len(patch),
                        "verified": False,
                        "release_authorized": False,
                    }
                self.store.save(identity, state)
        return self.status(identity)
