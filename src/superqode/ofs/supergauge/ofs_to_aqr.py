#!/usr/bin/env python3
"""Project an Open Factory Spec tree plus verify-stage evidence into an AQR.

    python examples/ofs/ofs_to_aqr.py FACTORY_DIR EVIDENCE.json > record.aqr.json

A reference for the mapping in docs/emitters/open-factory-spec.md, used by the
fixtures under examples/ofs/. It is not a verifier: it runs nothing. Values
that come from the tree (digests, authority, credential split, stage graph,
task set) are computed here; values that only a run can produce (trial
results, check outcomes, artifacts, ledger) come from EVIDENCE.json. The
pinned conformance/check.py remains the only judge of the result.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
import yaml  # noqa: E402

# Vendored into SuperQode: use the vendored RFC 8785 canonicalizer instead of
# importing conformance/check.py from a SuperGauge checkout.
from ._jcs import jcs  # noqa: E402


def digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def digest(value: Any) -> str:
    return digest_bytes(jcs(value))


def frontmatter(path: Path) -> dict[str, Any]:
    match = re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    return yaml.safe_load(match.group(1)) if match else {}


def tree_manifest(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def stage_edges(scope: dict[str, Any]) -> tuple[dict[str, set[str]], list[str]]:
    """Flatten a blueprint into stage -> allowed next stages, plus start targets."""
    edges: dict[str, set[str]] = {}

    def targets(to: Any) -> set[str]:
        if isinstance(to, str):
            return {to}
        return {edge["stage"] for edge in to or []}

    def walk(s: dict[str, Any]) -> list[str]:
        for name, stage in (s.get("stages") or {}).items():
            edges[name] = targets(stage.get("to"))
            if "stages" in stage:
                walk(stage)
        return sorted(targets((s.get("start") or {}).get("to")))

    return edges, walk(scope)


def effective_secrets(defaults: dict[str, Any], worker: dict[str, Any]) -> list[str]:
    return list(worker["secrets"]) if "secrets" in worker else list(defaults.get("secrets") or [])


def find_stage(scope: dict[str, Any], kind: str) -> tuple[str, dict[str, Any]] | None:
    for name, stage in (scope.get("stages") or {}).items():
        if (stage.get("x-supergauge") or {}).get("kind") == kind:
            return name, stage
        nested = find_stage(stage, kind) if "stages" in stage else None
        if nested:
            return nested
    return None


def project(root: Path, evidence: dict[str, Any]) -> dict[str, Any]:
    factory = yaml.safe_load((root / "factory.yaml").read_text(encoding="utf-8"))
    policy = factory["x-supergauge"]
    defaults = factory.get("workerDefaults") or {}
    blueprint = factory.get("blueprint") or {}
    workers = {p.parent.name: frontmatter(p) for p in sorted(root.glob("workers/*/worker.md"))}

    # subject: identity of the factory, its harness and the authority in force
    harness = {
        "workerDefaults": {k: defaults.get(k) for k in ("model", "harness", "runner") if k in defaults},
        "workers": {n: {k: w.get(k) for k in ("model", "harness", "runner", "workerRole") if k in w} for n, w in workers.items()},
    }
    authority_view = {
        "networkPolicy": factory.get("networkPolicy"),
        "secrets": factory.get("secrets") or [],
        "workerDefaults": {k: defaults.get(k) for k in ("secrets", "networkPolicy", "runner", "mcpServers") if k in defaults},
        "workers": {n: {k: w.get(k) for k in ("secrets", "networkPolicy", "runner", "mcpServers") if k in w} for n, w in workers.items()},
    }
    policy_net = factory.get("networkPolicy", None)
    egress = "unrestricted" if policy_net is None else ("deny-by-default" if policy_net == {} else "allow-list")

    # delivery.credential_split: no worker except the delivery worker holds a delivery secret
    delivery = evidence["delivery"]
    holders = sorted(
        n for n, w in workers.items()
        if n != delivery["worker"] and set(effective_secrets(defaults, w)) & set(delivery["secrets"])
    )

    # workflow: the visited path must follow the pinned stage graph
    edges, start = stage_edges(blueprint)
    path = evidence["stages_visited"]
    adherent = bool(path) and path[0] in start and all(
        b in edges.get(a, set()) for a, b in zip(path, path[1:])
    )

    # task set: the benchmark suite marked x-supergauge task-set
    suite_dir = root / "benchmarks" / evidence["benchmark"]["suite"]
    suite = yaml.safe_load((suite_dir / "suite.yaml").read_text(encoding="utf-8"))
    tags = suite["x-supergauge"]
    tasks = {slug: yaml.safe_load((suite_dir / "tasks" / f"{slug}.yaml").read_text(encoding="utf-8")) for slug in suite["tasks"]}
    canaries = set(tags.get("canaryTasks") or [])
    trials = evidence["benchmark"]["trials"]
    k = evidence["benchmark"]["k"]
    probes = [s for s in suite["tasks"] if s not in canaries]
    first_pass = [bool(trials[s][0]) for s in probes]
    all_pass = [all(trials[s][:k]) and len(trials[s]) >= k for s in probes]
    canary_obs = [{"id": s, "expected": "fail", "observed": "pass" if any(trials[s]) else "fail"} for s in sorted(canaries)]
    split = tags["split"]

    verify = find_stage(blueprint, "verify-stage")
    implement_worker = (blueprint.get("stages") or {}).get("implement", {}).get("worker")
    separate = verify is not None and verify[1].get("worker") != implement_worker

    measures: list[dict[str, Any]] = [
        {"id": "task.completion", "value": sum(first_pass) / len(first_pass), "n": len(first_pass), "split": split},
        {"id": "reliability.pass_hat_k", "value": sum(all_pass) / len(all_pass), "k": k, "n": len(all_pass), "split": split},
        {"id": "assurance.contamination_free", "value": all(c["observed"] == "fail" for c in canary_obs)},
        {"id": "workflow.path_adherence", "value": adherent},
        {"id": "workflow.rework_loops", "value": len(path) - len(set(path))},
        {"id": "delivery.credential_split", "value": not holders},
    ]
    for check in evidence["checks"]:
        entry = {"id": check["id"], "value": check["value"]}
        if check.get("artifacts"):
            entry["artifact_digests"] = [evidence["artifacts"][a] for a in check["artifacts"]]
        measures.append(entry)

    def gate(mid: str, ok: bool, **extra: Any) -> dict[str, Any]:
        return {"id": mid, "result": "pass" if ok else "fail", "source": "native", **extra}

    by_id = {m["id"]: m for m in measures}
    gates = [
        # Protected acceptance probes are all-or-nothing for a candidate.
        gate("task.completion", by_id["task.completion"]["value"] == 1, floor=1.0, split=split),
        gate("assurance.contamination_free", by_id["assurance.contamination_free"]["value"] is True),
        gate("workflow.path_adherence", adherent),
        gate("delivery.credential_split", not holders),
    ]
    gates += [gate(c["id"], c["value"] is True) for c in evidence["checks"] if isinstance(c["value"], bool)]

    scorer_models = {}
    for p in sorted(root.glob("scorers/*/scorer.md")):
        meta = frontmatter(p)
        scorer_models[p.parent.name] = (meta.get("model") or (factory.get("scorerDefaults") or {}).get("model") or "unspecified", meta.get("passingScore"))
    judges = []
    for result in evidence.get("scorers", []):
        model, passing = scorer_models[result["scorer"]]
        judges.append({"id": result["scorer"], "model": model, "verdict": "no_objection" if result["score"] >= passing else "hold"})

    blocked = any(g["result"] != "pass" for g in gates) or any(j["verdict"] != "no_objection" for j in judges)
    reasons = [f"delivery secrets also held by: {', '.join(holders)}"] if holders else []
    if not adherent:
        reasons.append("visited stages do not follow the pinned blueprint graph")

    record: dict[str, Any] = {
        "supergauge": "0.1",
        "record_id": evidence["record_id"],
        "emitted_at": evidence["emitted_at"],
        "profile": {"id": policy["profile"], "version": policy.get("profileVersion", "0.1"), "tier": policy["tier"]},
        "subject": {
            "agent": factory["name"],
            "harness_digest": digest(harness),
            "authority": {
                "grant_digest": digest(authority_view),
                "sandbox": defaults.get("runner") or "unspecified",
                "egress": egress,
                "capabilities": sorted(f"secret:{s}" for s in factory.get("secrets") or []),
            },
            "factory": {
                "blueprint_digest": digest(tree_manifest(root)),
                "stage_graph_digest": digest(blueprint),
                "revision_id": f"ofs-{factory['schemaVersion']}",
            },
            "candidate": evidence["candidate"],
        },
        "task_set": {
            "manifest_digest": digest({"suite": suite, "tasks": tasks}),
            ("held_out" if split == "held-out" else "held_in"): len(probes),
            "sealed": bool(tags["sealed"]),
            "canary_ids": sorted(canaries),
        },
        "measures": measures,
        "gates": gates,
        "assurance": {
            "evaluator_independent": separate and by_id.get("assurance.evaluator_independence", {}).get("value") is True,
            "evidence": evidence["ledger"],
            "integrity": {
                "metric_custody": "external" if separate else "agent-writable",
                "mechanical_override": False,
                "canaries": canary_obs,
                "hermetic_workspace": separate,
                "protected_metric_ids": ["task.completion", "assurance.contamination_free"],
            },
        },
        "decision": {
            "verdict": "hold" if blocked else "ship",
            "actor": evidence["emitter"],
            "rolls_back_to": evidence["rolls_back_to"],
            "rationale": "Projected from the OFS verify stage; every gate is deterministic, scorers are advisory.",
        },
    }
    if reasons:
        record["decision"]["reasons"] = reasons
    if judges:
        record["decision"]["advisory_judges"] = judges
    return record


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    evidence = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(project(Path(argv[0]), evidence), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
