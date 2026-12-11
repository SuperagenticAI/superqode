"""OFS benchmark matrices replayed as ordinary isolated OFS runs."""

from copy import deepcopy
import json
import uuid

from .controller import Controller
from .planning import digest, prepare
from .validation import validate


def prepare_suite(
    root, suite, *, judge_model, model=None, allow_write=False, max_effects=100, timeout=120
):
    report = validate(root)
    if not report.valid or suite not in report.tree.group("benchmark-suite"):
        raise ValueError("Choose a valid OFS benchmark suite")
    if not isinstance(judge_model, str) or "/" not in judge_model:
        raise ValueError("Benchmark correctness scoring requires an explicit judge provider/model")
    tree = report.tree
    manifest = tree.group("benchmark-suite")[suite].data
    if manifest.get("correctnessScorer", {}).get("runner"):
        raise ValueError("A benchmark scorer runner adapter is required")
    variants = manifest.get("configurations", [{"name": "default", "workers": []}])
    if len(variants) * len(manifest.get("tasks", [])) > 64:
        raise ValueError("Benchmark matrix exceeds the local 64-run limit")
    entries = []
    for variant in variants:
        base = prepare(
            root,
            model=model,
            judge_model=judge_model,
            allow_write=allow_write,
            max_effects=max_effects,
            timeout=timeout,
            worker_overrides=variant.get("workers", []),
        )
        if base["source_digest"] != tree.digest:
            raise ValueError("OFS sources changed during benchmark preparation")
        for slug in manifest.get("tasks", []):
            task = tree.group("benchmark-task")[suite + "/" + slug].data
            refs = task.get("startingRepoRefs", [])
            if len(refs) != 1:
                raise ValueError(
                    "This benchmark adapter requires exactly one pinned repository per task"
                )
            reference = refs[0]
            revision = (
                reference.rsplit("@", 1)[1] if isinstance(reference, str) else reference["ref"]
            )
            plan = deepcopy(base)
            plan.pop("digest")
            if "stage" in manifest:
                plan["entry_stage"] = manifest["stage"]
            elif "worker" in manifest:
                plan["factory"].pop("blueprint", None)
                plan["resolved"]["foreman"] = manifest["worker"]
                plan["blockers"] = [
                    code for code in plan["blockers"] if code != "dynamic_spawning_adapter_required"
                ]
            judge = manifest.get("correctnessScorer", {}).get("model", judge_model)
            if "/" not in judge:
                raise ValueError("Benchmark scorer requires an explicit provider/model")
            if "benchmark-correctness" in plan["resolved"]["scorers"]:
                raise ValueError("benchmark-correctness is reserved for benchmark scoring")
            plan["resolved"]["scorers"]["benchmark-correctness"] = {
                "name": "Benchmark correctness",
                "model": judge,
                "scopeMode": "task",
                "labels": [{"value": "pass", "score": 1}, {"value": "fail", "score": 0}],
                "passingScore": 1,
                "rubric": task["successCriteria"],
                "samplingRate": 100,
            }
            plan["digest"] = digest(plan)
            entries.append(
                {
                    "task": slug,
                    "configuration": variant["name"],
                    "revision": revision,
                    "prompt": task["prompt"],
                    "plan": plan,
                }
            )
    if not entries:
        raise ValueError("Benchmark suite must contain tasks to execute")
    payload = {
        "format": "superqode.ofs-benchmark-plan/1",
        "name": manifest["name"],
        "entries": entries,
    }
    return {**payload, "digest": digest(payload)}


class Benchmarks:
    def __init__(self, store, adapter=None):
        self.store = store
        self.controller = Controller(store, adapter)
        self.store.connection.execute(
            "CREATE TABLE IF NOT EXISTS benchmarks (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
        )
        self.store.connection.commit()

    def create(self, plan, *, expected, repository):
        if (
            plan["digest"] != expected
            or digest({key: value for key, value in plan.items() if key != "digest"}) != expected
        ):
            raise ValueError("Benchmark requires its reviewed plan digest")
        if any(entry["plan"]["blockers"] for entry in plan["entries"]):
            raise ValueError("Benchmark contains blocked OFS runtime capabilities")
        entries = []
        for entry in plan["entries"]:
            run = self.controller.create(
                entry["plan"],
                entry["prompt"],
                expected=entry["plan"]["digest"],
                repository=repository,
                revision=entry["revision"],
            )
            entries.append(
                {
                    "task": entry["task"],
                    "configuration": entry["configuration"],
                    "revision": entry["revision"],
                    "run": run["id"],
                }
            )
        identity = "ofsb_" + uuid.uuid4().hex
        with self.store.lock(), self.store.connection:
            self.store.connection.execute(
                "INSERT INTO benchmarks VALUES (?,?)",
                (identity, json.dumps({"plan_digest": expected, "entries": entries})),
            )
        return self.inspect(identity)

    def inspect(self, identity):
        row = self.store.connection.execute(
            "SELECT payload FROM benchmarks WHERE id=?", (identity,)
        ).fetchone()
        if row is None:
            raise ValueError("Unknown OFS benchmark")
        payload = json.loads(row[0])
        entries = [
            {**entry, "result": self.controller.status(entry["run"])}
            for entry in payload["entries"]
        ]
        complete = all(entry["result"]["status"] == "completed" for entry in entries)
        states = {entry["result"]["status"] for entry in entries}
        return {
            "id": identity,
            "plan_digest": payload["plan_digest"],
            "entries": entries,
            "completed": complete,
            "status": "completed"
            if complete
            else "uncertain"
            if "uncertain" in states
            else "blocked"
            if "blocked" in states
            else "waiting_human"
            if "waiting_human" in states
            else "ready",
            "quality_passed": complete
            and all(
                any(
                    score["scorer"] == "benchmark-correctness" and score["passed"]
                    for score in entry["result"]["scores"]
                )
                for entry in entries
            ),
            "release_authorized": False,
        }

    def advance(self, identity):
        for entry in self.inspect(identity)["entries"]:
            result = self.controller.advance(entry["run"])
            if result["status"] != "completed":
                break
        return self.inspect(identity)
