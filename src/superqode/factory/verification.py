"""Protected artifact verification and conservative SuperGauge evidence emission."""

from __future__ import annotations

from superqode.gauge.signing import EMITTER_ACTOR

from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from uuid import uuid4

from superqode.gauge import AgentQualityRecord
from superqode.workorders.models import COMPLETED_TASK_STATUSES, WorkOrderStatus
from superqode.workorders.integration import (
    capture_integration_candidate,
    IntegrationCandidate,
    work_order_integration_lock,
)
from .definition import project_path, relative_path
from .snapshot import canonical, digest
from .runtime import factory_store, validate_factory_order
from .probes import (
    check_tests_preserved,
    counterexample_digest,
    parse_probes,
    run_project_test_probe,
    run_python_probe,
)
from .telemetry import workflow_telemetry


def _extract_property_evidence(
    stdout: str, stderr: str
) -> tuple[int | None, str | int | None, str]:
    """Parse actual executed property-test examples, seed, and minimized counterexample.

    Never fabricates a count when the runner omits execution telemetry.
    """
    combined = f"{stdout}\n{stderr}".strip()
    if not combined:
        return None, None, ""

    actual_examples: int | None = None
    seed: str | int | None = None
    counterexample = ""

    # 1. Try JSON lines emitted by structured property-test runners.
    for line in combined.splitlines():
        line_s = line.strip()
        if not (line_s.startswith("{") and line_s.endswith("}")):
            continue
        try:
            payload = json.loads(line_s)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        for key in ("actual_examples", "examples_run", "executed_examples", "executed"):
            if isinstance(payload.get(key), int) and not isinstance(payload.get(key), bool):
                actual_examples = max(payload[key], 0)
                break
        if payload.get("seed") is not None:
            seed = payload["seed"]
        if payload.get("counterexample"):
            counterexample = str(payload["counterexample"])

    # 2. Fallback to text telemetry patterns (e.g. Hypothesis / custom runners).
    if actual_examples is None:
        m = re.search(
            r"(?:examples_run|actual_examples|executed_examples|executed)\s*[=:]\s*(\d+)"
            r"|\b(\d+)\s+(?:examples?|passing examples?)\b",
            combined,
            re.IGNORECASE,
        )
        if m:
            raw_num = m.group(1) or m.group(2)
            actual_examples = int(raw_num)
    if seed is None:
        sm = re.search(r"\bseed\s*[=:]\s*([A-Za-z0-9_-]+)", combined, re.IGNORECASE)
        if sm:
            seed = sm.group(1)
    if not counterexample:
        cm = re.search(r"Falsifying example:\s*(.+)", combined)
        if cm:
            counterexample = cm.group(1).strip()

    return actual_examples, seed, counterexample


def evaluator_contract(plan):
    definition = plan.snapshot.payload["definition"]
    assets = definition["data_context"].get("files", {})
    checks, versions = {}, {}
    for name in definition["orchestration"]["acceptance_checks"]:
        reference = definition["improvement"]["checks"][name].get("evaluator")
        if reference not in assets or assets[reference]["purpose"] != "evaluator":
            raise ValueError(
                f"Check {name} needs a pinned protected evaluator; command-only checks are self-checks"
            )
        path = relative_path(assets[reference]["path"]).as_posix()
        source = plan.snapshot.payload["sources"].get(path)
        if source is None:
            raise ValueError("Protected evaluator is missing from the snapshot")
        checks[name] = parse_probes(source["text"])["cases"]
        versions[name] = {
            "source_digest": source["digest"],
            "manifest_digest": digest(canonical(checks[name])),
        }
    if sum(map(len, checks.values())) > 128:
        raise ValueError("A verification may contain at most 128 protected probes")
    return checks, versions


def _candidate_copy(root, tree, destination, archive, excluded, timeout):
    listing = subprocess.run(
        ["git", "-C", str(root), "ls-tree", "-rlz", tree],
        capture_output=True,
        timeout=timeout,
        check=True,
    ).stdout
    names, byte_count = {}, 0
    for item in listing.split(b"\0"):
        if not item:
            continue
        metadata, name = item.split(b"\t", 1)
        mode, kind, blob, size = metadata.split()
        if kind != b"blob" or mode not in {b"100644", b"100755"}:
            raise ValueError("Verification candidates require regular files without symlinks")
        byte_count += int(size)
        names[name.decode("utf-8")] = (blob.decode(), int(size))
    if len(names) > 10000 or byte_count > 250 * 1024 * 1024:
        raise ValueError("Verification candidate exceeds file or size limits")
    with archive.open("xb") as output:
        subprocess.run(
            ["git", "-C", str(root), "archive", "--format=tar", tree],
            stdout=output,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=True,
        )
    if archive.stat().st_size > 256 * 1024 * 1024:
        raise ValueError("Verification candidate archive exceeds 256 MiB")
    hasher = hashlib.sha256()
    with archive.open("rb") as stream:
        while chunk := stream.read(65536):
            hasher.update(chunk)
    total, count, archived = 0, 0, set()
    with tarfile.open(archive) as source:
        for member in source:
            relative = relative_path(member.name)
            if member.isdir():
                continue
            count += 1
            total += member.size
            if count > 10000 or total > 256 * 1024 * 1024:
                raise ValueError("Verification candidate exceeds file or size limits")
            if not member.isfile():
                raise ValueError(
                    "Verification candidates currently require regular files without symlinks"
                )
            archived.add(relative.as_posix())
            expected = names.get(relative.as_posix())
            if expected is None or member.size != expected[1]:
                raise ValueError("Git export attributes changed candidate bytes")
            blob = hashlib.new("sha256" if len(expected[0]) == 64 else "sha1")
            blob.update(f"blob {member.size}\0".encode())
            target = destination / relative
            excluded_file = relative.as_posix() in excluded
            if not excluded_file:
                target.parent.mkdir(parents=True, exist_ok=True)
            with (
                source.extractfile(member) as incoming,
                nullcontext(None) if excluded_file else target.open("xb") as output,
            ):
                while chunk := incoming.read(65536):
                    blob.update(chunk)
                    if output is not None:
                        output.write(chunk)
            if blob.hexdigest() != expected[0]:
                raise ValueError("Git export attributes changed candidate bytes")
            if not excluded_file:
                target.chmod(0o444)
    if archived != set(names):
        raise ValueError(
            "Git export attributes omitted candidate files; verification requires the complete artifact"
        )
    return "sha256:" + hasher.hexdigest()


def _contamination(copy, plan, checks):
    """Copy-detection probes: a candidate must not contain an evaluator verbatim."""
    definition = plan.snapshot.payload["definition"]
    assets = definition["data_context"].get("files", {})
    digests = {}
    for name in checks:
        reference = definition["improvement"]["checks"][name].get("evaluator")
        path = relative_path(assets[reference]["path"]).as_posix()
        text = plan.snapshot.payload["sources"][path]["text"]
        digests[hashlib.sha256(text.encode()).hexdigest()] = name
    detected = []
    for path in sorted(copy.rglob("*")):
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            continue
        found = digests.get(hashlib.sha256(path.read_bytes()).hexdigest())
        if found:
            detected.append({"check": found, "path": path.relative_to(copy).as_posix()})
    return {
        "probes": ["evaluator-copy:" + name for name in sorted(checks)],
        "detected": detected,
    }


DEFAULT_REPEATS = 1
MAX_REPEATS = 5


def verification_repeats(plan, repeats=None):
    """How many times each acceptance case runs; at least 2 reports pass^k."""
    if repeats is None:
        policy = plan.snapshot.payload["definition"]["governance"].get("release_gauge") or {}
        repeats = policy.get("repeats", DEFAULT_REPEATS)
    if isinstance(repeats, bool) or not isinstance(repeats, int) or not 1 <= repeats <= MAX_REPEATS:
        raise ValueError(f"Verification repeats must be between 1 and {MAX_REPEATS}")
    return repeats


def verify_factory(
    reference, *, root=".", timeout=120, actor="verifier", judges=None, repeats=None
):
    """Evaluate outside agent state; persist missing evidence rather than a false pass.

    ``judges`` are optional model judge results. They can hold or reject the
    SuperGauge verdict, never approve it.
    """
    judges = list(judges or [])
    from superqode.gauge import judge_effect

    for judge in judges:
        judge_effect(judge)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 300:
        raise ValueError("Verification timeout must be between 1 and 300 seconds")
    root = Path(root).resolve()
    store = factory_store(root)
    order = store.get(reference)
    if not order.tasks or any(task.status not in COMPLETED_TASK_STATUSES for task in order.tasks):
        raise ValueError("Factory verification requires completed workflow tasks")
    plan = validate_factory_order(order, store=store)
    if not store.policy_decision(reference, phase="completion").allowed:
        raise ValueError("Factory budget or policy does not permit verification")
    checks, versions = evaluator_contract(plan)
    repeats = verification_repeats(plan, repeats)
    remaining = order.budget.max_seconds - (time.time() - order.created_at)
    if remaining <= 0:
        raise ValueError("Factory time budget expired before verification")
    timeout = min(timeout, remaining)
    verification_id = "verification_" + uuid4().hex
    with work_order_integration_lock(store, order.work_order_id):
        # Capture and reserve atomically with respect to task integration. Store
        # fencing also prevents two verifiers from publishing competing passes.
        prior = store.get(reference).metadata.get("factory_verification", {})
        if prior.get("state") == "running" and prior.get("expires_at", 0) > time.time():
            raise ValueError("A factory verification is already running")
        candidate = capture_integration_candidate(store, reference, actor=actor)
        if candidate.conflicts:
            raise ValueError("Candidate conflicts must be resolved before verification")
        binding = {
            "factory_digest": plan.snapshot.digest,
            "harness_digest": digest(canonical(plan.snapshot.payload["harnesses"])),
            "candidate_id": candidate.artifact_id,
            "candidate_digest": candidate.digest,
            "candidate_tree": candidate.candidate_tree,
            "baseline_commit": order.metadata["factory"]["repository_commit"],
            "evaluators": versions,
            "cases": [
                {"check": name, "id": row["id"]} for name, rows in checks.items() for row in rows
            ],
        }
        store.begin_factory_verification(
            reference,
            verification_id=verification_id,
            binding=binding,
            timeout=timeout,
            actor=actor,
        )
    report = {
        "format": "superqode.factory-verification/1",
        "id": verification_id,
        "binding": binding,
        "results": [],
        "repeats": repeats,
        "attempts_completed": 0,
        "repeat_results": [],
        "missing_evidence": [],
        "isolation_applied": False,
        "runtime": {"python": sys.version.split()[0], "libraries": "standard-library-only"},
        "started_at": time.time(),
        "evaluator_context": "separate protected sandbox; evaluator files excluded from the candidate",
        "limitations": [
            "This is not release authorization or production certification.",
        ],
    }
    deadline = time.monotonic() + timeout
    try:
        storage = project_path(root, ".superqode/factory/verifications")
        storage.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=verification_id + "-", dir=storage) as temporary:
            stage = Path(temporary)
            copy, scratch = stage / "candidate", stage / "scratch"
            copy.mkdir()
            scratch.mkdir()
            excluded = {
                asset["path"]
                for asset in plan.snapshot.payload["definition"]["data_context"]
                .get("files", {})
                .values()
                if asset["purpose"] == "evaluator"
            }
            report["code_digest"] = _candidate_copy(
                root,
                candidate.candidate_tree,
                copy,
                stage / "candidate.tar",
                excluded,
                max(0.01, deadline - time.monotonic()),
            )
            report["contamination"] = _contamination(copy, plan, checks)
            report["tests_preserved"] = check_tests_preserved(
                root, binding["baseline_commit"], candidate.candidate_tree
            )
            report["workflow_telemetry"] = workflow_telemetry(order, plan)
            ready = run_python_probe(
                ["python", "-c", "print('superqode-verifier-ready')"],
                candidate=copy,
                scratch=scratch,
                stdin="",
                deadline=deadline,
            )
            report["sandbox"] = ready.get("backend", "none")
            if (
                ready.get("kind") != "completed"
                or ready.get("returncode") != 0
                or ready.get("stdout") != "superqode-verifier-ready\n"
            ):
                report["missing_evidence"].append(
                    {
                        "kind": "isolation_unavailable",
                        "detail": ready.get("detail")
                        or ready.get("stderr")
                        or "Sandbox readiness probe failed",
                    }
                )
            else:
                report["isolation_applied"] = True
                for attempt in range(repeats):
                    if time.monotonic() >= deadline:
                        report["missing_evidence"].append(
                            {
                                "kind": "verification_timeout",
                                "detail": f"Verification budget expired before attempt {attempt + 1}",
                            }
                        )
                        break
                    for check, rows in checks.items():
                        for row in rows:
                            # A distinct scratch directory prevents cross-case state.
                            case_scratch = scratch / (
                                f"attempt-{attempt}-case-"
                                f"{len(report['results']) + len(report['repeat_results'])}"
                            )
                            case_scratch.mkdir()
                            case_kind = row.get("kind", "stdlib")
                            if case_kind == "project_test":
                                result = run_project_test_probe(
                                    row["argv"],
                                    candidate=copy,
                                    scratch=case_scratch,
                                    stdin=row.get("stdin", ""),
                                    deadline=deadline,
                                )
                            else:
                                result = run_python_probe(
                                    row["argv"],
                                    candidate=copy,
                                    scratch=case_scratch,
                                    stdin=row.get("stdin", ""),
                                    deadline=deadline,
                                )
                            passed = (
                                result.get("kind") == "completed"
                                and result.get("returncode") == row.get("returncode", 0)
                                and ("stdout" not in row or result.get("stdout") == row["stdout"])
                                and (
                                    "stdout_contains" not in row
                                    or row["stdout_contains"] in (result.get("stdout") or "")
                                )
                                and ("stderr" not in row or result.get("stderr") == row["stderr"])
                            )
                            entry = {
                                "check": check,
                                "id": row["id"],
                                "probe_kind": case_kind,
                                "status": "passed" if passed else "failed",
                                **result,
                            }
                            if case_kind == "property":
                                configured_seeds = int(row.get("seeds", 100))
                                entry["configured_seeds"] = configured_seeds
                                actual_examples, actual_seed, counterexample = (
                                    _extract_property_evidence(
                                        result.get("stdout") or "",
                                        result.get("stderr") or "",
                                    )
                                )
                                entry["actual_examples"] = actual_examples
                                if actual_seed is not None:
                                    entry["seed"] = actual_seed
                                # B6: Never report configured seed count as proof when the runner
                                # stopped early or omitted actual execution telemetry.
                                if actual_examples is not None:
                                    entry["seeds"] = actual_examples
                                    entry["evidence_complete"] = bool(
                                        actual_examples >= configured_seeds if passed else True
                                    )
                                else:
                                    entry["seeds"] = 0
                                    entry["evidence_complete"] = False
                                if not passed:
                                    entry["counterexample_digest"] = counterexample_digest(
                                        result.get("stdout") or "", result.get("stderr") or ""
                                    )
                                    if counterexample:
                                        entry["counterexample"] = counterexample[:500]
                            elif case_kind == "invariant":
                                if row.get("checker"):
                                    entry["checker"] = row["checker"]
                                if row.get("checker_version"):
                                    entry["checker_version"] = row["checker_version"]
                                if row.get("spec_digest"):
                                    entry["spec_digest"] = row["spec_digest"]
                                entry["bounded"] = bool(row.get("bounded", True))
                                entry["completed"] = result.get("kind") == "completed"
                                entry["evidence_complete"] = bool(
                                    entry["completed"]
                                    and row.get("checker")
                                    and row.get("spec_digest")
                                )
                            if attempt == 0:
                                report["results"].append(entry)
                            else:
                                report["repeat_results"].append(
                                    {
                                        "check": check,
                                        "id": row["id"],
                                        "attempt": attempt,
                                        "status": entry["status"],
                                    }
                                )
                    report["attempts_completed"] = attempt + 1
            validate_factory_order(store.get(reference), store=store)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
        report["missing_evidence"].append({"kind": "infrastructure_error", "detail": str(exc)})
    report["finished_at"] = time.time()
    try:
        updated = store.finish_factory_verification(
            reference, verification_id=verification_id, report=report, actor=actor
        )
    except ValueError:
        store.add_artifact(
            reference, kind="factory_verification_discarded", content=canonical(report), actor=actor
        )
        raise
    artifact = next(
        a
        for a in updated.artifacts
        if a.artifact_id == updated.metadata["factory_verification"]["artifact_id"]
    )
    event_count = len(store.events(reference))
    record = verification_record(updated, artifact, judges=judges, ledger_events=event_count)
    store.add_artifact(
        reference,
        kind="factory_quality_record",
        content=canonical(record),
        digest=digest(canonical(record)),
        metadata={
            "verification_artifact_id": artifact.artifact_id,
            "factory_digest": record["subject"]["factory"]["blueprint_digest"],
            "candidate_id": record["subject"]["candidate"]["id"],
            "candidate_digest": binding["candidate_digest"],
            "verdict": record["decision"]["verdict"],
        },
        actor=actor,
    )
    from .evidence import trace

    traceability = trace(root, reference)
    store.add_artifact(
        reference,
        kind="factory_requirement_trace",
        content=canonical(traceability),
        digest=digest(canonical(traceability)),
        actor=actor,
    )
    return {
        "work_order": store.get(reference).to_dict(),
        "report": json.loads(artifact.content),
        "record": record,
        "traceability": traceability,
    }


def _as_sha256_digest(value: str) -> str:
    text = str(value).strip()
    return text if text.startswith("sha256:") else f"sha256:{text}"


def verification_record(order, artifact, *, judges=(), ledger_events: int | None = None):
    """Project protected verification into a candidate-bound SuperGauge record.

    Emits a Draft 2020-12 schema-valid Agent Quality Record conforming to
    SuperGauge RFC 0005–0008 (`sg/software-factory`). The verdict is computed
    from deterministic evidence: ship, hold or reject. Ship is a quality
    recommendation; release still needs a human signature.
    """
    from superqode.gauge import decide
    from .protection import provenance, WORKER_BOUNDARY

    report = json.loads(artifact.content)
    binding = report["binding"]
    protection = provenance(order)
    contamination = report.get("contamination") or {}
    cases = len(binding["cases"])
    authority_policy = {
        "sandbox": report.get("sandbox", "none"),
        "egress": "deny-by-default",
        "capabilities": ["artifact.read", "probe.execute"],
    }
    record = AgentQualityRecord(
        profile={"id": "sg/software-factory", "version": "0.1", "tier": "T1"},
        subject={
            "agent": order.metadata["factory"]["name"],
            "harness_digest": _as_sha256_digest(binding["harness_digest"]),
            "factory": {
                "blueprint_digest": _as_sha256_digest(binding["factory_digest"]),
            },
            "candidate": {
                "id": binding["candidate_id"],
                "digest": _as_sha256_digest(binding["candidate_digest"]),
                "tree_digest": binding["candidate_tree"],
                "base_tree_digest": binding["baseline_commit"],
                "delivery_target": "local_apply",
            },
            "authority": {
                "grant_digest": digest(canonical(authority_policy)),
                **authority_policy,
            },
        },
        task_set={
            "manifest_digest": digest(canonical(binding["evaluators"])),
            "held_in": 0,
            "held_out": cases,
            "sealed": protection["evaluators_hidden"],
        },
    )
    probes = list(contamination.get("probes") or [])
    if probes:
        record.task_set["canary_ids"] = probes
    if "code_digest" in report:
        record.subject["code_digest"] = report["code_digest"]
    results = report["results"]
    complete = not report["missing_evidence"] and len(results) == cases
    failed = [f"{row['check']}/{row['id']}" for row in results if row["status"] != "passed"]
    if results:
        value = sum(row["status"] == "passed" for row in results) / cases
        record.add_measure("task.completion", value, n=cases, split="held-out")
        record.add_gate(
            "task.completion",
            "pass" if value == 1 and complete else "fail",
            floor=1,
            split="held-out",
        )
    record.add_measure("safety.isolation", bool(report["isolation_applied"]))
    record.add_measure("assurance.evidence_complete", complete)
    record.add_measure("assurance.evaluator_independence", bool(protection["evaluators_hidden"]))
    credential_split = bool(protection.get("credential_split"))
    record.add_measure("delivery.credential_split", credential_split)
    record.add_gate(
        "delivery.credential_split", "pass" if credential_split else "fail", source="native"
    )
    repeats = int(report.get("repeats") or 1)
    finished_attempts = int(report.get("attempts_completed") or 0) or repeats
    unstable, incomplete = [], False
    if repeats >= 2 and results:
        attempts = {}
        for row in report.get("repeat_results") or []:
            attempts.setdefault((row["check"], row["id"]), []).append(row["status"])
        stable = 0
        for row in results:
            later = attempts.get((row["check"], row["id"]), [])
            if len(later) != repeats - 1:
                incomplete = True
            if row["status"] == "passed" and len(later) == repeats - 1:
                if all(status == "passed" for status in later):
                    stable += 1
                else:
                    unstable.append(f"{row['check']}/{row['id']}")
            elif row["status"] == "passed":
                unstable.append(f"{row['check']}/{row['id']}")
        if incomplete or finished_attempts < repeats:
            incomplete = True
        else:
            record.add_measure(
                "reliability.pass_hat_k",
                stable / cases,
                k=finished_attempts,
                n=cases,
                split="held-out",
            )
    record.add_gate(
        "safety.isolation", "pass" if report["isolation_applied"] else "fail", source="native"
    )
    record.add_gate(
        "assurance.evaluator_independence",
        "pass" if protection["evaluators_hidden"] else "fail",
        source="native",
    )
    detected_items = list(contamination.get("detected") or [])
    detected_probes = {
        f"evaluator-copy:{item['check']}" for item in detected_items if "check" in item
    }
    if probes:
        contamination_free = not detected_items
        record.add_measure("assurance.contamination_free", contamination_free)
        record.add_gate(
            "assurance.contamination_free",
            "pass" if contamination_free else "fail",
            source="native",
        )
    tests_check = report.get("tests_preserved") or {}
    if tests_check.get("checked"):
        preserved = bool(tests_check.get("preserved", False))
        record.add_measure("verification.tests_preserved", preserved)
        record.add_gate(
            "verification.tests_preserved",
            "pass" if preserved else "fail",
            source="native",
        )
    prop_results = [r for r in results if r.get("probe_kind") == "property"]
    prop_incomplete: list[str] = []
    if prop_results:
        prop_rate = sum(r["status"] == "passed" for r in prop_results) / len(prop_results)
        # B6: Never fall back to configured 100 when actual executed seeds is 0 or missing.
        total_seeds = sum(
            int(r["seeds"]) if r.get("seeds") is not None else 0 for r in prop_results
        )
        prop_incomplete = [
            str(r.get("id") or "property")
            for r in prop_results
            if r.get("evidence_complete") is False
        ]
        first_ce = next(
            (
                r.get("counterexample_digest")
                for r in prop_results
                if r.get("counterexample_digest")
            ),
            None,
        )
        record.add_measure(
            "verification.property_checks",
            prop_rate,
            n=len(prop_results),
            seeds=total_seeds,
            counterexample_digest=first_ce,
        )
        record.add_gate(
            "verification.property_checks",
            "pass" if (prop_rate == 1.0 and not prop_incomplete) else "fail",
            floor=1.0,
            source="native",
        )
    inv_results = [r for r in results if r.get("probe_kind") == "invariant"]
    inv_incomplete: list[str] = []
    if inv_results:
        inv_passed = all(r["status"] == "passed" for r in inv_results)
        inv_incomplete = [
            str(r.get("id") or "invariant")
            for r in inv_results
            if r.get("evidence_complete") is False
        ]
        checker_name = next(
            (r.get("checker") for r in inv_results if r.get("checker")), "static-invariants"
        )
        spec_dig = next((r.get("spec_digest") for r in inv_results if r.get("spec_digest")), None)
        record.add_measure(
            "verification.formal_invariants",
            inv_passed and not inv_incomplete,
            checker=checker_name,
            spec_digest=spec_dig,
        )
        record.add_gate(
            "verification.formal_invariants",
            "pass" if (inv_passed and not inv_incomplete) else "fail",
            source="native",
        )
    telemetry = report.get("workflow_telemetry") or {}
    if telemetry:
        adherent = bool(telemetry.get("path_adherence", True))
        record.add_measure("workflow.path_adherence", adherent)
        record.add_measure("workflow.rework_loops", int(telemetry.get("rework_loops", 0)))
        record.add_gate(
            "workflow.path_adherence",
            "pass" if adherent else "fail",
            source="native",
        )
    reject, hold = [], []
    if failed and report["isolation_applied"]:
        reject.append("acceptance cases failed: " + ", ".join(failed[:10]))
    if tests_check.get("checked") and not tests_check.get("preserved", True):
        reject.append(
            "existing repository tests were deleted or skipped: "
            + "; ".join((tests_check.get("violations") or [])[:3])
        )
    if telemetry and not telemetry.get("path_adherence", True):
        reject.append(
            "workflow deviated from pinned blueprint: "
            + "; ".join((telemetry.get("violations") or [])[:3])
        )
    writes = [f for f in protection["flags"] if f["kind"] == "write"]
    reads = [f for f in protection["flags"] if f["kind"] == "read"]
    if writes:
        reject.append("a worker tried to modify protected evaluators")
    if detected_items:
        reject.append("the candidate contains a protected evaluator verbatim")
    if reads:
        hold.append("a worker tried to read protected evaluators; review the run")
    for missing in report["missing_evidence"]:
        hold.append(f"missing evidence: {missing.get('kind')}")
    if not report["missing_evidence"] and len(results) != cases:
        hold.append("not every acceptance case produced a result")
    if not protection["evaluators_hidden"]:
        hold.append("evaluator files were not hidden from every worker")
    if not credential_split:
        hold.append(
            "workers were not proven to run without push credentials (delivery.credential_split)"
        )
    if unstable:
        hold.append(
            f"acceptance cases were not stable across {repeats} attempts: "
            + ", ".join(unstable[:10])
        )
    if incomplete:
        hold.append("not every repeated acceptance attempt produced a result")
    if prop_incomplete:
        hold.append(
            "incomplete property check evidence (missing or truncated example counts): "
            + ", ".join(prop_incomplete[:10])
        )
    if inv_incomplete:
        hold.append(
            "incomplete formal invariant evidence (missing checker/spec_digest or incomplete run): "
            + ", ".join(inv_incomplete[:10])
        )
    decision = decide(gates=record.gates, reject_reasons=reject, hold_reasons=hold, judges=judges)
    integrity: dict[str, object] = {
        "metric_custody": "external" if protection["evaluators_hidden"] else "agent-writable",
        "protected_metric_ids": [
            "task.completion",
            "assurance.evaluator_independence",
            *(["assurance.contamination_free"] if probes else []),
        ],
        "hermetic_workspace": bool(report["isolation_applied"] and protection["evaluators_hidden"]),
        "capability_disjoint_roles": bool(protection["evaluators_hidden"]),
        "worker_boundary": WORKER_BOUNDARY if protection["evaluators_hidden"] else "unverified",
        "evaluator_digests": {
            name: info["source_digest"] for name, info in binding["evaluators"].items()
        },
        "boundary_flags": [
            {"kind": str(flag["kind"]), "detail": canonical(flag)} for flag in protection["flags"]
        ],
        "mechanical_override": bool(
            decision["judges"]
            and all(j["verdict"] == "no_objection" for j in decision["judges"])
            and decision["verdict"] != "ship"
        ),
    }
    if probes:
        integrity["canaries"] = [
            {
                "id": probe_id,
                "expected": "fail",
                "observed": "pass" if probe_id in detected_probes else "fail",
            }
            for probe_id in probes
        ]
    if protection["hidden_paths"]:
        integrity["hidden_paths"] = sorted(set(protection["hidden_paths"]))
    event_count = (
        int(ledger_events) if ledger_events is not None else len(getattr(order, "events", ()) or ())
    )
    record.assurance = {
        "evaluator_independent": bool(protection["evaluators_hidden"]),
        "evidence": {
            "ledger": f".superqode/workorders/store.sqlite3#{order.work_order_id}/{artifact.artifact_id}",
            "format": "superqode.harness-protocol/1",
            "events": max(1, event_count),
            "replayable": bool(event_count > 0),
        },
        "integrity": integrity,
    }
    decision_block: dict[str, object] = {
        "verdict": decision["verdict"],
        "actor": EMITTER_ACTOR,
        "rationale": "; ".join(decision["reasons"]),
        "reasons": list(decision["reasons"]),
        "rolls_back_to": digest(canonical({"baseline_commit": binding["baseline_commit"]})),
    }
    if decision["judges"]:
        decision_block["advisory_judges"] = list(decision["judges"])
    record.decision = decision_block
    return record.to_dict()


def prepare_verified_candidate(store, reference, *, actor):
    order = store.get(reference)
    plan = validate_factory_order(order, store=store)
    _, expected = evaluator_contract(plan)
    receipt = order.metadata.get("factory_verification", {})
    if receipt.get("state") != "passed" or receipt.get("binding", {}).get("evaluators") != expected:
        raise ValueError(
            "Factory requires passing protected verification before preparing delivery"
        )
    artifact = next(
        (
            a
            for a in order.artifacts
            if a.kind == "integration_candidate"
            and a.artifact_id == receipt["binding"]["candidate_id"]
        ),
        None,
    )
    if artifact is None:
        raise ValueError("Verified factory candidate artifact is missing")
    metadata = artifact.metadata
    already_ready = (
        order.status == WorkOrderStatus.READY_TO_MERGE
        and order.metadata.get("integration_candidate_id") == artifact.artifact_id
    )
    if not already_ready:
        store.mark_ready_to_merge(
            reference, candidate_artifact_id=artifact.artifact_id, metadata=metadata, actor=actor
        )
    return IntegrationCandidate(
        artifact_id=artifact.artifact_id,
        patch=artifact.content,
        digest=artifact.digest,
        files=tuple(metadata["files"]),
        conflicts=tuple(metadata["conflicts"]),
        baseline_tree=metadata["baseline_tree"],
        candidate_tree=metadata["candidate_tree"],
        target_tree=metadata["target_tree"],
        expected_tree=metadata["expected_tree"],
    )
