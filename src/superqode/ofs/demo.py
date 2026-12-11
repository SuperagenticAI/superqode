"""Disposable, explicitly deterministic native-harness demonstration for the app."""

import hashlib
import json
from pathlib import Path
import uuid

import yaml

from .controller import Controller
from .native import NativeAdapter, git
from .planning import prepare, summary
from .state import Store
from .validation import validate

FACTORY = {
    "schemaVersion": "0.1",
    "name": "native-ofs-demo",
    "repositories": [],
    "workerDefaults": {"model": "synthetic/passthrough"},
    "networkPolicy": {},
    "blueprint": {
        "worker": "foreman",
        "start": {"to": "scope"},
        "stages": {
            "scope": {
                "worker": "foreman",
                "prompt": "Prepare the small demo change and explain its isolation.",
                "outputs": "A scope for creating ofs-result.txt in the private candidate.",
                "gates": {
                    "scope-approval": {
                        "prompt": "Create ofs-result.txt in the disposable candidate?",
                        "outputs": "approved or revise with feedback; questions do not approve.",
                    }
                },
                "to": [
                    {"stage": "scope", "when": "The human requests revisions."},
                    {"stage": "implement", "when": "The human explicitly approves."},
                ],
            },
            "implement": {
                "worker": "implementer",
                "prompt": "Create the demonstration result file in the private candidate.",
                "to": "handoff",
            },
            "handoff": {
                "worker": "foreman",
                "prompt": "Return the candidate patch for human review. Report that verification and release have not been authorized.",
                "to": "end",
            },
        },
    },
    "x-superqode": {"demonstration": "deterministic-native-harness"},
}
RESULT = "Open Factory Spec v0.1\nExecuted through the existing SuperQode harness in a private candidate.\n"


class DemoAdapter:
    """Real native stage effects with deterministic, visibly labelled demo decisions."""

    def __call__(self, request):
        operation = request["operation"]
        context = json.loads(request["prompt"].split("Task context (data):\n", 1)[1])
        if operation == "gate_response":
            question = request["prompt"].split("\nTask context (data):", 1)[0]
            data = json.loads(question[question.index('{"expected"') :])
            answer = data["human_response"].strip().lower()
            return {
                "content": json.dumps(
                    {"satisfied": answer == "approved" or answer.startswith("revise")}
                ),
                "tokens": 0,
                "cost_usd": 0,
                "demo_control": True,
            }
        if operation == "transition":
            answer = context["human_answers"]["scope"]["scope-approval"]["response"].strip().lower()
            return {
                "content": json.dumps(
                    {"holds": [answer.startswith("revise"), answer == "approved"]}
                ),
                "tokens": 0,
                "cost_usd": 0,
                "demo_control": True,
            }
        if operation != "stage":
            raise ValueError("Unsupported demo effect")
        incoming = dict(request)
        if request["worker"] == "implementer":
            incoming["prompt"] = "***CALL_TOOL write " + json.dumps(
                {"path": "ofs-result.txt", "content": RESULT}
            )
        result = NativeAdapter()(incoming)
        if request["worker"] == "implementer":
            if (Path(request["workspace"]) / "ofs-result.txt").read_text() != RESULT:
                raise ValueError("Native demo worker did not create the expected candidate file")
            result["content"] = (
                "Created ofs-result.txt in the private candidate using the native file tool."
            )
        else:
            result["content"] = (
                "Prepared a bounded change: create ofs-result.txt in the private candidate. The source checkout remains unchanged."
                if not context["stage_outputs"].get("implement")
                else "Candidate ready for review. The source is unchanged. Protected verification and release remain separate."
            )
        result["demo_stage"] = True
        return result


def create(base):
    identity = "ofsd_" + uuid.uuid4().hex
    folder = Path(base) / identity
    factory = folder / "factory"
    source = folder / "source"
    source.mkdir(parents=True, mode=0o700)
    for name, role in (("foreman", "foreman"), ("implementer", "implement")):
        path = factory / "workers" / name / "worker.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "---\nworkerRole: " + role + "\n---\nUse only the supplied private demo workspace.\n"
        )
    (factory / "factory.yaml").write_text(yaml.safe_dump(FACTORY, sort_keys=False))
    (source / "README.md").write_text(
        "# Disposable OFS sample\nThe app's selected project is not used for this demonstration.\n"
    )
    git(source, "init", "-q")
    git(source, "add", "README.md")
    git(
        source,
        "-c",
        "user.name=SuperQode OFS Demo",
        "-c",
        "user.email=ofs-demo@example.invalid",
        "commit",
        "-qm",
        "Disposable OFS baseline",
    )
    plan = prepare(factory, allow_write=True, max_effects=24, timeout=30)
    store = Store(folder / "state")
    try:
        run = Controller(store, DemoAdapter()).create(
            plan,
            "Demonstrate OFS validation, planning, native execution and human approval.",
            expected=plan["digest"],
            repository=source,
        )
    finally:
        store.close()
    return {"id": identity, "folder": str(folder), "run": run["id"]}


def advance(manifest):
    store = Store(Path(manifest["folder"]) / "state")
    try:
        return Controller(store, DemoAdapter()).advance(manifest["run"])
    finally:
        store.close()


def answer(manifest, token, response):
    store = Store(Path(manifest["folder"]) / "state")
    try:
        return Controller(store, DemoAdapter()).answer(
            manifest["run"], token=token, response=response, actor="macOS demo operator"
        )
    finally:
        store.close()


def inspect(manifest):
    folder = Path(manifest["folder"])
    store = Store(folder / "state")
    try:
        controller = Controller(store, DemoAdapter())
        result = controller.status(manifest["run"], include_outputs=True)
        plan, state = store.get(manifest["run"])
        events = [
            json.loads(row[0])
            for row in store.connection.execute(
                "SELECT data FROM events WHERE run=? AND kind='stage.entered' ORDER BY seq",
                (manifest["run"],),
            )
        ]
        pipeline = []
        for name, title, worker in (
            ("scope", "Define scope", "foreman"),
            ("implement", "Create candidate", "implementer"),
            ("handoff", "Review result", "foreman"),
        ):
            visits = sum(event["stage"] == name for event in events)
            status = "completed" if name in state["outputs"] else "running" if visits else "pending"
            if state.get("waiting_gate", {}).get("stage") == name:
                status = "waiting_human"
            pipeline.append(
                {"id": name, "title": title, "worker": worker, "status": status, "visits": visits}
            )
        patch = ""
        candidate = result.get("candidate")
        if candidate:
            path = folder / "state" / manifest["run"] / "candidate.patch"
            raw = path.read_bytes()
            if len(raw) > 128_000 or hashlib.sha256(raw).hexdigest() != candidate["sha256"]:
                raise ValueError("Demo candidate patch changed")
            patch = raw.decode("utf-8")
        validation = validate(folder / "factory").to_dict()
        return {
            "id": manifest["id"],
            "mode": "deterministic_demo",
            "validation": validation,
            "plan": summary(plan),
            "run": result,
            "pipeline": pipeline,
            "events": events,
            "patch": patch,
            "yaml": (folder / "factory/factory.yaml").read_text(),
            "source_unchanged": not git(folder / "source", "status", "--porcelain").strip(),
            "coding_agent_settings_changed": False,
            "release_authorized": False,
        }
    finally:
        store.close()
