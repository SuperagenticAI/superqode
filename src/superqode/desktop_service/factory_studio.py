"""Native Factory Studio RPCs over shared definitions and durable WorkOrders."""

from __future__ import annotations

import difflib
import json
from pathlib import Path
import time

import yaml

from superqode.factory import (
    load_factory,
    resolve_factory,
    compile_factory,
    materialize_snapshot,
    admit_factory,
)
from superqode.factory.definition import (
    FactoryDefinition,
    LAYERS,
    read_mapping,
    validate_definition,
    project_path,
)
from superqode.factory.templates import factory_template
from superqode.factory.runtime import factory_store, validate_factory_order
from superqode.factory.snapshot import canonical, digest
from .studio import sha, file_digest, _credentials, _atomic


def _target(root):
    return project_path(root, ".superqode/factory.yaml")


def _text(path):
    if path.stat().st_size > 250000:
        raise ValueError("Factory definition exceeds 250 KB")
    return path.read_text(encoding="utf-8")


def _parse(root, text):
    data = read_mapping(text)
    validate_definition(data)
    _credentials(data)
    return data, resolve_factory(FactoryDefinition(root, _target(root), data), source_text=text)


def _ensure(service):
    service._write(
        "CREATE TABLE IF NOT EXISTS factory_studio_reviews(id TEXT PRIMARY KEY,project TEXT,payload TEXT,created REAL)"
    )


def _source_review(service, params):
    rows = service._all(
        "SELECT payload,created FROM factory_source_reviews WHERE id=? AND project=?",
        (params.get("source_review"), params["project"]),
    )
    if not rows or time.time() - rows[0]["created"] > 1800:
        raise ValueError("Refresh the Factory source review; it is missing or expired")
    value = json.loads(rows[0]["payload"])
    if value["digest"] != params.get("source_digest"):
        raise ValueError("Factory source review changed; refresh before committing")
    return value


def _review(service, params):
    rows = service._all(
        "SELECT payload,created FROM factory_studio_reviews WHERE id=? AND project=?",
        (params.get("review"), params["project"]),
    )
    if not rows or time.time() - rows[0]["created"] > 1800:
        raise ValueError("Validate this factory again; its review is missing or expired")
    value = json.loads(rows[0]["payload"])
    if value["digest"] != params.get("digest"):
        raise ValueError("Factory changed after validation")
    return value


def handle(service, method, params):
    if method == "factory.demo.create":
        from superqode.factory.demo import create

        return create(
            params["destination"],
            confirmed=params.get("confirmed"),
            model=params.get("model", "ollama/qwen3-coder"),
            allow_cloud=params.get("allow_cloud") is True,
        )
    root = service.project(params["project"])
    if method == "factory.supertrace.findings":
        from . import session_supertrace
        from superqode.factory.findings import collect

        result = collect(root)
        related = session_supertrace.findings(service, root, params["project"])
        return {**result, "items": [*result["items"], *related]}
    if method.startswith("factory.supertrace.sessions."):
        from . import session_supertrace

        return session_supertrace.handle(
            service, root, method.removeprefix("factory.supertrace.sessions."), params
        )
    if method.startswith("factory.supertrace."):
        from .factory_supertrace import handle as handle_supertrace

        if method == "factory.supertrace.send":
            from .session_supertrace import enabled

            return handle_supertrace(
                root, method, params, session_access=lambda: enabled(service, params["project"])
            )
        return handle_supertrace(root, method, params)
    _ensure(service)
    target = _target(root)
    if method == "factory.onboarding.draft.save":
        from superqode.factory.onboarding import save_draft

        return save_draft(
            root,
            yaml_text=params["yaml"],
            confirmed=params.get("confirmed"),
            description=params.get("description", ""),
            drafting_model=params.get("drafting_model", ""),
        )
    if method == "factory.onboarding.draft.load":
        from superqode.factory.onboarding import load_draft

        return load_draft(root)
    if method == "factory.demo.check":
        from superqode.factory.demo import check
        from .ship import assert_idle

        assert_idle(service, params["project"])
        return check(root, execute=params.get("confirmed") is True)
    if method == "factory.onboarding.result":
        from superqode.factory.onboarding import result_summary

        return result_summary(root, params["run"])
    if method == "factory.onboarding.inspect":
        from superqode.factory.onboarding import inspect_setup

        def check_connection(provider, model, binding):
            return service.dispatch(
                "providers.check",
                {
                    "project": params["project"],
                    "provider": provider,
                    "model": model,
                    "harness": binding or "no-tool",
                },
            )

        return inspect_setup(
            root,
            yaml_text=params.get("yaml"),
            drafting_model=params.get("drafting_model", ""),
            check_connection=check_connection if params.get("check_connections") is True else None,
        )
    if method == "factory.models.inspect":
        from superqode.factory.model_setup import inspect_models

        def check(provider, model, binding):
            return service.dispatch(
                "providers.check",
                {
                    "project": params["project"],
                    "provider": provider,
                    "model": model,
                    "harness": binding or params.get("drafting_harness", "no-tool"),
                },
            )

        return inspect_models(
            root,
            yaml_text=params.get("yaml"),
            drafting_model=params.get("drafting_model", ""),
            check_connection=check if params.get("check_connections") is True else None,
            allow_cloud=params.get("allow_cloud") is True,
        )
    if method == "factory.models.test":
        from superqode.factory.model_setup import inspect_models
        from .connections import test_factory_doubleword

        route = next(
            (
                row
                for row in inspect_models(root)["execution"]
                if row["provider"] == "doubleword"
                and row["binding"] == params.get("binding")
                and row["reference"] == params.get("reference")
                and row["eligible"]
            ),
            None,
        )
        if route is None:
            raise ValueError("Save a Doubleword execution binding before testing it.")
        with service.lock:
            credentials = dict(service.credentials)
        return test_factory_doubleword(credentials, route["model"])
    if method.startswith("factory.export."):
        from superqode.factory import portable

        if method == "factory.export.preview":
            return portable.preview(root)
        if method != "factory.export.create":
            raise ValueError("Unknown Factory export action")
        if params.get("confirmed") is not True:
            raise ValueError("Confirm exporting the reviewed Factory sources")
        from .ownership import Lease, project_lease_path
        from .ship import assert_idle

        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                return portable.create(root, expected=params["digest"])
            finally:
                lease.close()
    if method == "factory.evidence.trace":
        from superqode.factory.evidence import trace

        return trace(root, params["run"])
    if method == "factory.evidence.outcomes":
        from superqode.factory.evidence import outcomes

        return outcomes(root)
    if method == "factory.intake.receipts":
        from superqode.factory.intake import receipts

        return receipts(root)
    if method == "factory.evidence.record-outcome":
        from superqode.factory.evidence import record_outcome

        if params.get("confirmed") is not True:
            raise ValueError("Confirm recording the attributed outcome")
        return record_outcome(
            root,
            params["run"],
            observation=params["observation"],
            outcome=params["outcome"],
            human_minutes=params.get("human_minutes"),
            actor="desktop",
        )
    if method == "factory.verifier.draft":
        from superqode.factory.verifiers import draft

        return draft(root, params["checks"], yaml_text=params.get("yaml"))
    if method == "factory.verifier.install":
        from superqode.factory.verifiers import install
        from .ship import assert_idle

        with service.lock:
            assert_idle(service, params["project"])
            return install(
                root,
                params["proposal"],
                expected=params["digest"],
                confirmed=params.get("confirmed"),
            )
    if method.startswith("factory.operations."):
        from .factory_operations import handle as handle_operations

        return handle_operations(service, root, method, params)
    if method.startswith("factory.campaign."):
        from .factory_campaigns import handle as handle_campaigns

        return handle_campaigns(service, root, method, params)
    if method == "factory.workflow.experiment":
        if params.get("confirmed") is not True:
            raise ValueError("Explicitly create the unmeasured workflow experiment")
        from .ship import assert_idle
        from .ownership import Lease, project_lease_path
        from superqode.factory.workflow import experiment

        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                return experiment(
                    root,
                    stage=params["stage"],
                    goal=params["goal"],
                    work_goal=params["work_goal"],
                    expected_snapshot=params["snapshot_digest"],
                )
            finally:
                lease.close()
    if method.startswith("factory.suite."):
        from .factory_trials import handle as handle_trials

        return handle_trials(service, root, method, params)
    if method.startswith("factory.improvement."):
        return _improvement(service, root, method, params)
    if method == "factory.source.inspect":
        from superqode.factory.versioning import inspect_sources

        value = inspect_sources(root)
        created = time.time()
        service._write("DELETE FROM factory_source_reviews WHERE created<?", (created - 1800,))
        identity = sha(params["project"] + value["digest"] + str(created))
        service._write(
            "INSERT INTO factory_source_reviews VALUES(?,?,?,?)",
            (identity, params["project"], json.dumps(value), created),
        )
        return {**value, "review": identity}
    if method == "factory.open":
        from superqode.factory.authoring import open_definition

        return open_definition(
            root, template=params.get("template", ""), revision=params.get("revision", "")
        )
    if method == "factory.edit":
        data = read_mapping(params["yaml"])
        controls = params.get("controls", {})
        if "name" in controls:
            data["metadata"]["name"] = controls["name"]
        if "model" in controls:
            binding = controls.get("binding", next(iter(data["inference"]["harnesses"])))
            if binding not in data["inference"]["harnesses"]:
                raise ValueError("Choose an existing factory harness binding")
            data["inference"]["harnesses"][binding]["model"] = controls["model"]
        if "local_harness" in controls:
            from superqode.factory.generation import local_worker

            if (
                controls.get("default_route", "private") != "private"
                or controls.get("binding", "coder") != "coder"
            ):
                raise ValueError("Choose the private coder route for a local Factory")
            local_worker(data, controls["model"], controls["local_harness"])
        if "default_route" in controls:
            from superqode.session.factory import default_policy

            route = controls["default_route"]
            if not isinstance(route, str) or (
                route not in default_policy()["routes"] and route not in data.get("routes", {})
            ):
                raise ValueError("Choose an existing Factory route")
            data["default_route"] = route
        for key in ("max_workers", "max_seconds"):
            if key in controls:
                data["governance"]["budget"][key] = controls[key]
        if "allow_network" in controls:
            data["governance"]["permissions"]["allow_network"] = controls["allow_network"]
        if "requirements" in controls:
            data["data_context"]["requirements"] = controls["requirements"]
        if "check_categories" in controls:
            categories = controls["check_categories"]
            if not isinstance(categories, dict) or set(categories) - set(
                data["improvement"]["checks"]
            ):
                raise ValueError("Choose existing acceptance checks for category edits")
            for name, category in categories.items():
                data["improvement"]["checks"][name]["category"] = category
        if "public_key" in controls:
            authority = data["governance"].setdefault(
                "release_authority",
                {"method": "p256-signature", "keys": {}, "challenge_ttl_seconds": 120},
            )
            authority["keys"][controls.get("key_id", "this-mac")] = {
                "public_key": controls["public_key"]
            }
        validate_definition(data)
        return {"yaml": yaml.safe_dump(data, sort_keys=False)}
    if method == "factory.inspect":
        from superqode.factory.authoring import inspect_definition

        value = inspect_definition(root, params.get("yaml", ""))
        identity = sha(json.dumps(value, sort_keys=True))
        service._write(
            "INSERT OR REPLACE INTO factory_studio_reviews VALUES(?,?,?,?)",
            (identity, params["project"], json.dumps(value), time.time()),
        )
        return {**value, "review": identity}
    if method == "factory.save":
        from .ownership import Lease, project_lease_path
        from superqode.factory.authoring import save_definition

        review = _review(service, params)
        reason = params.get("reason", "")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise ValueError("Describe why this factory revision is being saved")
        with service.lock:
            if service._all(
                "SELECT id FROM jobs WHERE project=? AND status IN ('running','queued','needs_approval','cancelling')",
                (params["project"],),
            ):
                raise ValueError("Finish active project work before changing the factory")
            lease = Lease(project_lease_path(service.root, root))
            try:
                if params.get("expected_file_digest", "") != review["expected_file_digest"]:
                    raise ValueError("Project factory changed; reload before saving")
                saved = save_definition(
                    root,
                    review["yaml"],
                    expected_file_digest=review["expected_file_digest"],
                    reason=reason,
                    expected_snapshot_digest=review["snapshot_digest"],
                )
            finally:
                lease.close()
        return {"digest": saved["digest"], "snapshot_digest": saved["snapshot_digest"]}
    if method == "factory.list":
        from superqode.factory.onboarding import verified_trial

        folder = project_path(root, ".superqode/factory-studio/revisions")
        revisions = []
        if folder.exists():
            paths = [
                project_path(root, path.relative_to(root).as_posix())
                for path in folder.glob("*.yaml")
            ]
            for safe in sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:50]:
                revisions.append({"digest": safe.stem, "intact": file_digest(safe) == safe.stem})
        from superqode.factory.origin import card

        store_path = project_path(root, ".superqode/workorders/store.sqlite3")
        runs = []
        if store_path.exists():
            for order in factory_store(root, read_only=True).list(limit=100):
                if "factory" in order.metadata:
                    origin = card(order)
                    runs.append(
                        {
                            "id": order.work_order_id,
                            "goal": order.goal,
                            "status": order.status.value,
                            "factory_digest": order.metadata["factory"]["snapshot_digest"],
                            "stage_count": len(order.tasks),
                            "completed_count": sum(
                                t.status.value in {"succeeded", "skipped"} for t in order.tasks
                            ),
                            "needs_review": any(
                                t.status.value == "waiting_for_human" for t in order.tasks
                            ),
                            "updated": order.updated_at,
                            "verification_valid": verified_trial(order),
                            "origin_kind": origin.get("origin_kind", ""),
                            "origin_locator": origin.get("origin_locator", ""),
                            "origin_note": origin.get("origin_note", ""),
                        }
                    )
        return {"revisions": revisions, "runs": runs}
    if method == "factory.trial":
        if params.get("confirmed") is not True:
            raise ValueError("Explicitly confirm preparation of this factory trial")
        review = _review(service, params)
        if file_digest(target) != review["digest"]:
            raise ValueError("Save the reviewed factory revision before preparing a trial")
        from superqode.factory.origin import normalize

        raw_origin = params.get("origin", {"kind": "idea"})
        if not isinstance(raw_origin, dict):
            raise ValueError("Origin must be an object")
        plan = compile_factory(
            resolve_factory(load_factory(root=root)),
            root=root,
            goal=params["goal"],
            origin=normalize(
                raw_origin.get("kind", "idea"),
                str(raw_origin.get("locator") or ""),
                str(raw_origin.get("note") or ""),
            ),
        )
        if plan.snapshot.digest != review["snapshot_digest"]:
            raise ValueError("Factory components changed; validate again")
        materialize_snapshot(plan)
        order = admit_factory(plan, request_id=params["request_id"], actor="desktop")
        return {
            "work_order": {"work_order_id": order.work_order_id, "status": order.status.value},
            "execution_started": False,
        }
    if method == "factory.skills.catalog":
        from superqode.factory.skill_templates import list_skill_templates

        return {"skills": list_skill_templates()}
    if method == "factory.skills.scaffold":
        from superqode.factory.skill_templates import scaffold_skill

        return scaffold_skill(
            root,
            str(params.get("skill") or ""),
            preset=str(params.get("preset") or ""),
            yaml_text=str(params.get("yaml") or ""),
            bind=bool(params.get("bind", True)),
            overwrite=bool(params.get("overwrite", False)),
        )
    if method == "factory.evaluator.scaffold":
        from superqode.factory.verifiers import scaffold_evaluator
        from .ship import assert_idle

        with service.lock:
            assert_idle(service, params["project"])
            return scaffold_evaluator(
                root,
                yaml_text=str(params.get("yaml") or ""),
                check=str(params.get("check") or "regression"),
                command=str(params.get("command") or ""),
                manifest=params.get("manifest"),
            )
    if method == "factory.run.inspect":
        from superqode.factory.merge_risk import assess_merge_risk
        from superqode.factory.visual_proof import build_handoff_markdown, collect_visual_proof
        from superqode.workorders.cockpit import build_cockpit_snapshot

        store = factory_store(root, read_only=True)
        order = store.get(params["run"])
        if "factory" not in order.metadata:
            raise ValueError("Choose a factory run")
        data = order.to_dict()
        data["artifacts"] = [
            {key: row[key] for key in ("artifact_id", "kind", "task_id", "digest")}
            for row in data["artifacts"]
        ]
        for task in data["tasks"]:
            task["metadata"] = {
                key: task["metadata"].get(key)
                for key in ("human_gate", "gate_digest", "gate_approval")
            }
        candidate = next(
            (a for a in reversed(order.artifacts) if a.kind == "integration_candidate"), None
        )
        candidate_diff = candidate.content[:200000] if candidate else ""
        candidate_files = (
            list(candidate.metadata.get("files") or [])
            if candidate and isinstance(candidate.metadata, dict)
            else None
        )
        visual_proof = collect_visual_proof(root, order)
        verification_meta = order.metadata.get("factory_verification") or {}
        merge_risk = assess_merge_risk(
            goal=order.goal,
            diff_text=candidate_diff,
            files=candidate_files,
            verification=verification_meta,
            visual_proof=visual_proof,
            stage_statuses=[t.status.value for t in order.tasks],
        )
        verdict = ""
        quality_artifact = next(
            (a for a in reversed(order.artifacts) if a.kind == "factory_quality_record"), None
        )
        if quality_artifact and quality_artifact.content:
            try:
                verdict = str(
                    (json.loads(quality_artifact.content).get("decision") or {}).get("verdict")
                    or ""
                )
            except (ValueError, TypeError):
                verdict = ""
        if not verdict:
            verdict = "ship" if verification_meta.get("state") == "passed" else "pending"
        handoff_markdown = build_handoff_markdown(
            goal=order.goal,
            status=order.status.value,
            supergauge_verdict=verdict,
            merge_risk=merge_risk,
            visual_proof=visual_proof,
        )
        has_protected_evaluators = False
        try:
            from superqode.factory.verification import evaluator_contract

            evaluator_contract(validate_factory_order(order, store=store))
            has_protected_evaluators = True
        except (ValueError, KeyError, OSError):
            has_protected_evaluators = False
        return {
            "work_order": data,
            "evidence": [
                {
                    "id": a.artifact_id,
                    "kind": a.kind,
                    "task_id": a.task_id,
                    "content": a.content[:16000],
                    "truncated": len(a.content) > 16000,
                }
                for a in order.artifacts[-50:]
                if a.content and a.kind != "integration_candidate"
            ],
            "cockpit": build_cockpit_snapshot(store, order.work_order_id),
            "candidate_diff": candidate_diff,
            "diff_truncated": bool(candidate and len(candidate.content) > 200000),
            "candidate_id": candidate.artifact_id if candidate else "",
            "candidate_digest": candidate.digest if candidate else "",
            "has_protected_evaluators": has_protected_evaluators,
            "merge_risk": merge_risk,
            "visual_proof": visual_proof,
            "handoff_markdown": handoff_markdown,
        }
    if method == "factory.gate":
        from .factory_team import decide

        return decide(root, params)
    if method == "factory.team.inbox":
        from .factory_team import inbox

        with service.companion.lock:
            return inbox(service.companion, params["project"])
    if method == "factory.team.assign":
        from .factory_team import assign

        return assign(
            service.companion,
            params["project"],
            run=params["run"],
            stage=params["stage"],
            gate_digest=params["gate_digest"],
            expected=params.get("expected", ""),
            reviewer=params.get("reviewer", ""),
            confirmed=params.get("confirmed"),
        )
    if method == "factory.cancel":
        order = factory_store(root).cancel(
            params["run"], actor="desktop", reason="Stopped from Factory Studio"
        )
        return {"id": order.work_order_id, "status": order.status.value}
    if method == "factory.release.status":
        from superqode.factory.release import release_status

        return release_status(params["run"], root=root)
    if method == "factory.release.challenge":
        from superqode.factory.release import issue_challenge

        return issue_challenge(params["run"], root=root, key_id=params["key_id"])
    if method == "factory.release.authorize":
        from superqode.factory.release import authorize_release

        order = authorize_release(params["run"], params["proof"], root=root)
        return {
            "id": order.work_order_id,
            "status": order.status.value,
            "actor": order.decision.actor,
        }
    if method == "factory.inbox.list":
        from superqode.factory.inbox import collect_inbox
        from . import session_supertrace

        return collect_inbox(
            root,
            limit=int(params.get("limit", 50)),
            additional_findings=session_supertrace.findings(service, root, params["project"]),
        )
    if method.startswith("factory.milestones."):
        from superqode.factory import milestones

        if method == "factory.milestones.list":
            return milestones.list_milestones(root)
        if method == "factory.milestones.save":
            return milestones.save(
                root,
                identity=params.get("id", ""),
                expected=params.get("digest", ""),
                title=params["title"],
                owner=params.get("owner", ""),
                spec=params["spec"],
                link=params.get("link", ""),
                runs=params.get("runs", []),
                confirmed=params.get("confirmed"),
                shared=params.get("shared", False),
            )
        if method == "factory.milestones.status":
            return milestones.status_update(root, params["id"])
        if method == "factory.milestones.work.preview":
            return milestones.preview_work(root, params["id"], params["goal"])
        if method == "factory.milestones.work.queue":
            return milestones.queue_work(
                root,
                params["id"],
                params["goal"],
                expected=params.get("digest"),
                request_id=params.get("request_id"),
                confirmed=params.get("confirmed"),
            )
        if method.startswith("factory.milestones.issue."):
            from superqode.factory import issue_tracking

            if method == "factory.milestones.issue.inspect":
                return issue_tracking.inspect_issue(
                    root, params["url"], credential=params.get("credential", "")
                )
            if method == "factory.milestones.issue.preview":
                return issue_tracking.preview_update(root, params["id"])
            if method == "factory.milestones.issue.publish":
                return issue_tracking.publish_update(
                    root,
                    params["id"],
                    expected=params.get("digest"),
                    confirmed=params.get("confirmed"),
                    credential=params.get("credential", ""),
                )
        if method.startswith("factory.milestones.check."):
            from superqode.factory import github_check

            if method == "factory.milestones.check.preview":
                return github_check.preview(root, params["id"], params["run"])
            if method == "factory.milestones.check.publish":
                return github_check.publish(
                    root,
                    params["id"],
                    params["run"],
                    expected=params.get("digest"),
                    confirmed=params.get("confirmed"),
                    token=params.get("credential", ""),
                )
        if method == "factory.milestones.refresh_pr":
            return milestones.refresh_pr(
                root,
                params["id"],
                params["run"],
                expected_delivery=params["delivery"],
                confirmed=params.get("confirmed"),
            )
    if method == "factory.delivery.preview":
        from superqode.factory.delivery import build_delivery_preview

        return build_delivery_preview(params["run"], root=root)
    if method == "factory.delivery.pr":
        from superqode.factory.delivery import deliver_pull_request

        return deliver_pull_request(
            params["run"],
            root=root,
            title=str(params.get("title") or ""),
            branch=str(params.get("branch") or ""),
            base_branch=str(params.get("base_branch") or ""),
            remote=str(params.get("remote") or "origin"),
            draft=bool(params.get("draft", False)),
            push=bool(params.get("push", True)),
            open_pr=bool(params.get("open_pr", True)),
            require_approval=bool(params.get("require_approval", False)),
            owner=str(params.get("owner") or ""),
        )
    if method == "factory.delivery.direct_main":
        from superqode.factory.delivery import deliver_direct_main

        return deliver_direct_main(
            params["run"],
            root=root,
            owner=str(params.get("owner") or ""),
            title=str(params.get("title") or ""),
            target_branch=str(params.get("target_branch") or ""),
            show_mode=bool(params.get("show_mode", False)),
            push=bool(params.get("push", False)),
            remote=str(params.get("remote") or "origin"),
            require_approval=bool(params.get("require_approval", True)),
        )
    if method == "factory.delivery.revert":
        from superqode.factory.delivery import revert_delivery

        return revert_delivery(
            params["run"], root=root, actor=str(params.get("actor") or "desktop")
        )
    if method == "factory.economics.summary":
        from superqode.factory.economics import compute_economics

        return compute_economics(
            root,
            days=int(params.get("days", 30)),
            limit=int(params.get("limit", 200)),
        )
    if method == "factory.blueprint.graph":
        from superqode.factory.telemetry import blueprint_graph

        return blueprint_graph(root, work_order_id=str(params.get("run") or ""))
    if method == "factory.workflow.mutate":
        from superqode.factory.demo import workflow_archetype
        from superqode.factory.telemetry import blueprint_graph

        op = str(params.get("op") or "").strip()
        path = Path(root) / ".superqode" / "factory.yaml"
        if op == "apply_archetype":
            archetype_name = str(params.get("archetype") or "issue-to-pr")
            data = workflow_archetype(
                archetype_name,
                model=str(params.get("model") or ""),
                owner=str(params.get("owner") or ""),
            )
            validate_definition(data)
            path.parent.mkdir(parents=True, exist_ok=True)
            text = yaml.safe_dump(data, sort_keys=False)
            path.write_text(text, encoding="utf-8")
            return {
                "yaml": text,
                "graph": blueprint_graph(root, work_order_id=str(params.get("run") or "")),
            }

        definition = load_factory(root=root)
        if definition.legacy:
            raise ValueError("Initialize a versioned FactorySpec before editing stages visually")
        data = definition.data
        stages = data["orchestration"]["stages"]
        if op == "add_stage":
            stage_id = str(params.get("id") or "").strip()
            stage: dict[str, object] = {
                "id": stage_id,
                "role": str(params.get("role") or stage_id).strip(),
                "goal": str(params.get("goal") or "").strip(),
                "harness": str(
                    params.get("harness") or next(iter(data["inference"]["harnesses"]))
                ).strip(),
            }
            mode = str(params.get("mode") or "").strip()
            if mode:
                stage["mode"] = mode
            deps = [str(d).strip() for d in (params.get("depends_on") or []) if str(d).strip()]
            if deps:
                stage["depends_on"] = deps
            if params.get("human_gate"):
                stage["human_gate"] = True
            stages.append(stage)
        elif op == "remove_stage":
            target_id = str(params.get("id") or "").strip()
            remaining = [s for s in stages if s["id"] != target_id]
            if len(remaining) == len(stages):
                raise ValueError(f"Stage '{target_id}' not found")
            data["orchestration"]["stages"] = remaining
        elif op == "toggle_gate":
            target_id = str(params.get("id") or "").strip()
            stage = next((s for s in stages if s["id"] == target_id), None)
            if stage is None:
                raise ValueError(f"Stage '{target_id}' not found")
            stage["human_gate"] = bool(params.get("human_gate", False))
        elif op == "update_stage":
            target_id = str(params.get("id") or "").strip()
            stage = next((s for s in stages if s["id"] == target_id), None)
            if stage is None:
                raise ValueError(f"Stage '{target_id}' not found")
            if params.get("goal") is not None:
                stage["goal"] = str(params["goal"]).strip()
            if params.get("role"):
                stage["role"] = str(params["role"]).strip()
            if params.get("mode") is not None:
                if str(params["mode"]).strip():
                    stage["mode"] = str(params["mode"]).strip()
                else:
                    stage.pop("mode", None)
            if params.get("human_gate") is not None:
                stage["human_gate"] = bool(params["human_gate"])
        elif op == "set_delivery":
            delivery_cfg = dict(data["governance"].get("delivery") or {})
            if params.get("mode"):
                delivery_cfg["mode"] = str(params["mode"]).strip()
            if params.get("owner") is not None and str(params["owner"]).strip():
                delivery_cfg["owner"] = str(params["owner"]).strip()
            if params.get("target_branch"):
                delivery_cfg["target_branch"] = str(params["target_branch"]).strip()
            if params.get("git_mode"):
                delivery_cfg["git_mode"] = str(params["git_mode"]).strip()
            if params.get("auto_ship_low_risk") is not None:
                delivery_cfg["auto_ship_low_risk"] = bool(params["auto_ship_low_risk"])
            data["governance"]["delivery"] = delivery_cfg
        else:
            raise ValueError(f"Unknown workflow mutation: {op}")

        validate_definition(data)
        text = yaml.safe_dump(data, sort_keys=False)
        definition.path.write_text(text, encoding="utf-8")
        return {
            "yaml": text,
            "graph": blueprint_graph(root, work_order_id=str(params.get("run") or "")),
        }
    if method == "factory.monitor.check":
        from superqode.factory.monitor_learn import run_monitor_check

        return run_monitor_check(
            params["run"],
            root=root,
            command=str(params.get("command") or ""),
            timeout=int(params.get("timeout", 60)),
            actor="desktop",
        )
    if method == "factory.learn.propose":
        from superqode.factory.monitor_learn import propose_learn_update

        return propose_learn_update(
            root,
            from_runs=int(params.get("runs", 20)),
            target=str(params.get("target") or "workflow"),
        )
    if method == "factory.multirepo.discover":
        from superqode.factory.multirepo import discover_impacted_repositories

        return discover_impacted_repositories(
            root,
            str(params.get("goal") or ""),
            confidence_threshold=float(params.get("threshold", 0.5)),
        )
    if method == "factory.action.start":
        return service.start(params["project"], "factory", params)
    raise ValueError("Unknown Factory Studio operation")


def _improvement_plan(service, params, *, fresh=True):
    from superqode.factory.improvement import load

    rows = service._all(
        "SELECT payload FROM factory_improvement_plans WHERE id=? AND project=?",
        (params.get("plan"), params["project"]),
    )
    if not rows:
        plan, _ = load(service.project(params["project"]), params.get("plan"), fresh=fresh)
        return plan
    saved = json.loads(rows[0]["payload"])
    plan, _ = load(service.project(params["project"]), saved["id"], saved["digest"], fresh=fresh)
    return plan


def _completed_comparison(service, params):
    rows = service._all(
        "SELECT request,result,status FROM jobs WHERE id=? AND project=? AND kind='factory'",
        (params.get("comparison_job"), params["project"]),
    )
    if not rows or rows[0]["status"] != "completed":
        raise ValueError("A completed native comparison job is required before adoption")
    request = json.loads(rows[0]["request"])
    result = _comparison_from_job(
        request, json.loads(rows[0]["result"] or "{}"), params.get("plan"), params.get("candidate")
    )
    if (
        not result
        or result.get("plan") != params.get("plan")
        or result.get("candidate") != params.get("candidate")
        or result.get("eligible") is not True
    ):
        raise ValueError("Comparison does not authorize this exact improvement candidate")
    return result


def _comparison_from_job(request, result, plan, candidate=""):
    if not isinstance(request, dict) or not isinstance(result, dict):
        return {}
    if request.get("factory_action") == "improvement-compare":
        if request.get("plan") == plan and (not candidate or request.get("candidate") == candidate):
            return result
    if request.get("factory_action") in {"campaign-run", "campaign-worker"}:
        manifest = result.get("manifest", {})
        state = result.get("state", {})
        if (
            not isinstance(manifest, dict)
            or not isinstance(state, dict)
            or not isinstance(state.get("events"), list)
        ):
            return {}
        if manifest.get("id") != request.get("campaign") or manifest.get("digest") != request.get(
            "campaign_digest"
        ):
            return {}
        matches = [
            event["comparison"]
            for event in state["events"]
            if isinstance(event, dict)
            and event.get("plan") == plan
            and isinstance(event.get("comparison"), dict)
            and (not candidate or event["comparison"].get("candidate") == candidate)
        ]
        if len(matches) == 1:
            return matches[0]
    return {}


def _improvement(service, root, method, params):
    from superqode.factory import improvement

    if method == "factory.improvement.capabilities":
        definition = load_factory(root=root)
        resolved_harnesses = (
            resolve_factory(definition).payload["harnesses"] if not definition.legacy else {}
        )
        return {
            **improvement.capabilities(),
            "bindings": list(definition.data.get("inference", {}).get("harnesses", {})),
            "bound_skills": {
                key: value.get("skills", [])
                for key, value in definition.data.get("inference", {}).get("harnesses", {}).items()
            },
            "workflow_stages": [
                {"id": s["id"], "harness": s["harness"], "role": s["role"]}
                for s in definition.data.get("orchestration", {}).get("stages", [])
                if not s.get("depends_on") and not s.get("human_gate")
            ],
            "route_models": {
                key: list(
                    dict.fromkeys(
                        [
                            *(
                                [resolved_harnesses[key]["model_policy"]["primary"]]
                                if resolved_harnesses.get(key, {})
                                .get("model_policy", {})
                                .get("primary")
                                else []
                            ),
                            *definition.data.get("routes", {})
                            .get(definition.data.get("default_route"), {})
                            .get("prefer", []),
                        ]
                    )
                )
                for key, value in definition.data.get("inference", {}).get("harnesses", {}).items()
            },
        }
    if method == "factory.improvement.skill.create":
        from .ownership import Lease, project_lease_path
        from .ship import assert_idle
        from superqode.factory.skills import parse_skill
        from superqode.factory.versioning import source_path, _safe_text
        import re

        if params.get("confirmed") is not True:
            raise ValueError("Explicitly create and bind this skill into a draft")
        identity = params.get("skill", "")
        if not isinstance(identity, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", identity):
            raise ValueError("Use a skill ID of lowercase letters, digits and hyphens")
        text = params.get("markdown", "")
        metadata, _ = parse_skill(text)
        _credentials(metadata)
        data = read_mapping(params["yaml"])
        validate_definition(data)
        _credentials(data)
        binding = data["inference"]["harnesses"].get(params.get("binding"))
        if binding is None:
            raise ValueError("Choose a declared harness binding")
        assets = data["data_context"].setdefault("files", {})
        path = f".superqode/skills/{identity}/SKILL.md"
        _safe_text(path, text)
        target = source_path(root, path)
        if identity in assets or any(v["path"] == path for v in assets.values()):
            raise ValueError("Skill ID or path is already declared; choose a new ID")
        assets[identity] = {"path": path, "purpose": "skill"}
        binding.setdefault("skills", []).append(identity)
        proposed = yaml.safe_dump(data, sort_keys=False)
        snapshot = resolve_factory(
            FactoryDefinition(root, _target(root), data),
            source_text=proposed,
            source_overlays={path: text},
        )
        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                if target.exists():
                    raise ValueError("Skill file already exists; choose a new ID")
                _atomic(target, text)
            finally:
                lease.close()
        return {
            "yaml": proposed,
            "component": path,
            "snapshot_digest": snapshot.digest,
            "notice": "Skill created and bound in the draft. Review and save the definition explicitly before preparing an experiment.",
        }
    if method in {"factory.improvement.suite.open", "factory.improvement.suite.save"}:
        from superqode.factory.versioning import source_path

        path = source_path(root, params["path"])
        if not params["path"].startswith(".superqode/evals/") or path.suffix not in {
            ".yaml",
            ".yml",
            ".json",
        }:
            raise ValueError("Keep improvement suites under .superqode/evals as YAML or JSON")
        if method.endswith("open"):
            starter = "tasks:\n  - id: train\n    split: held-in\n    prompt: Say ready\n    expect_contains: ready\n  - id: heldout\n    split: held-out\n    prompt: Respond with the word ready\n    expect_contains: ready\n"
            return {
                "yaml": _text(path) if path.is_file() else starter,
                "expected_file_digest": file_digest(path),
            }
        from .ownership import Lease, project_lease_path
        from .ship import assert_idle
        import tempfile

        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                if file_digest(path) != params.get("expected_file_digest", ""):
                    raise ValueError("Suite changed; reload before saving")
                text = params.get("yaml", "")
                if not isinstance(text, str) or len(text.encode()) > 250000:
                    raise ValueError("Use a suite smaller than 250 KB")
                _credentials(read_mapping(text))
                temporary = project_path(root, ".superqode/factory-improvements/suite-validation")
                temporary.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=temporary) as directory:
                    proposed = Path(directory) / "tasks.yaml"
                    proposed.write_text(text, encoding="utf-8")
                    improvement._suite(proposed)
                _atomic(path, text)
                return {"digest": file_digest(path)}
            finally:
                lease.close()
    if method == "factory.improvement.list":
        values = {
            row["id"]: json.loads(row["payload"])
            for row in service._all(
                "SELECT id,payload FROM factory_improvement_plans WHERE project=? ORDER BY created DESC LIMIT 50",
                (params["project"],),
            )
        }
        base = project_path(root, improvement.PREFIX)
        if base.exists():
            for folder in sorted(base.glob("improve_*"), key=lambda p: p.name)[-50:]:
                location = project_path(root, (folder / "plan.json").relative_to(root).as_posix())
                value = json.loads(improvement._read(location))
                token = value.pop("digest", "")
                if (
                    value.get("repository") != str(root)
                    or value.get("id") != folder.name
                    or digest(canonical(value)) != token
                ):
                    raise ValueError("Headless experiment identity or digest changed")
                values.setdefault(folder.name, {**value, "digest": token})
        return {"plans": list(values.values())[-100:]}
    if method == "factory.improvement.search_budget":
        from superqode.factory.optimizer_engines import search_budget
        from superqode.factory.versioning import source_path

        _, suite = improvement._suite(source_path(root, params["tasks"]))
        metric_limit = params["max_evals"]
        engine = params["optimizer_engine"]
        if type(metric_limit) is not int or not 1 <= metric_limit <= 20:
            raise ValueError("Choose between 1 and 20 optimizer metric calls")
        if engine not in {"gepa", "metaharness", "omni", "evaluator-optimizer"}:
            raise ValueError("Choose a supported metered optimizer engine")
        return search_budget(
            engine,
            suite["split_counts"]["held-in"],
            suite["split_counts"]["held-out"],
            metric_limit,
        )
    if method == "factory.improvement.prepare":
        # The same writer ownership boundary as definition saves; no models execute.
        from .ownership import Lease, project_lease_path
        from .ship import assert_idle

        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                plan = improvement.prepare(
                    root,
                    **{
                        k: params[k]
                        for k in (
                            "binding",
                            "tasks",
                            "fixture",
                            "max_evals",
                            "max_seconds",
                            "reflection_model",
                        )
                    },
                    target_kind=params.get("target_kind", "harness"),
                    skill=params.get("skill", ""),
                    stage=params.get("stage", ""),
                    route_models=params.get("route_models"),
                    optimizer_engine=params.get("optimizer_engine", "gepa"),
                    objective=params.get("objective", "quality"),
                    source_case=params.get("source_case"),
                )
                service._write(
                    "INSERT INTO factory_improvement_plans VALUES(?,?,?,?)",
                    (plan["id"], params["project"], json.dumps(plan), time.time()),
                )
                return {
                    **plan,
                    "baseline_yaml": improvement.baseline_proposal(root, plan),
                }
            finally:
                lease.close()
    plan = _improvement_plan(
        service,
        params,
        fresh=method
        not in {
            "factory.improvement.open",
            "factory.improvement.preview",
            "factory.improvement.budget",
        },
    )
    if method == "factory.improvement.open":
        directory = improvement.folder(root, plan["id"])
        candidates = []
        if (directory / "candidates").is_dir():
            for path in sorted(
                (directory / "candidates").glob("*" + improvement.proposal_suffix(plan))
            )[:50]:
                improvement.get_candidate(root, plan, path.stem)
                candidates.append(path.stem)
        comparison = {}
        comparison_job = ""
        fresh = True
        try:
            improvement.load(root, plan["id"], plan["digest"], fresh=True)
        except ValueError:
            fresh = False
        for row in service._all(
            "SELECT id,request,result FROM jobs WHERE project=? AND kind='factory' AND status='completed' ORDER BY created DESC LIMIT 100",
            (params["project"],),
        ):
            request = json.loads(row["request"])
            value = _comparison_from_job(request, json.loads(row["result"] or "{}"), plan["id"])
            if value.get("plan") != plan["id"] or value.get("candidate") not in candidates:
                continue
            comparison = value
            comparison_job = row["id"]
            if fresh and value.get("eligible"):
                try:
                    improvement.evidence(
                        root, plan["id"], value["candidate"], value.get("receipt_digest", "")
                    )
                except ValueError:
                    comparison = {
                        **value,
                        "eligible": False,
                        "issues": [
                            *value.get("issues", []),
                            "Recorded evidence changed; adoption is on hold",
                        ],
                    }
            elif not fresh:
                comparison = {
                    **value,
                    "eligible": False,
                    "issues": [
                        *value.get("issues", []),
                        "This is historical evidence; prepare a fresh experiment for the current Factory",
                    ],
                }
            break
        if not comparison:
            comparison = improvement.comparison_history(root, plan["id"], plan=plan)
        return {
            **plan,
            "baseline_yaml": improvement.baseline_proposal(root, plan),
            "candidates": candidates,
            "fresh": fresh,
            "comparison": comparison,
            "comparison_job": comparison_job,
            "compared": (directory / "comparison.claim").exists(),
            "budget": improvement.budget_summary(root, plan, detail=True),
        }
    if method == "factory.improvement.budget":
        return improvement.budget_summary(root, plan, detail=True)
    if method == "factory.improvement.propose":
        return improvement.stage(root, plan["id"], params["yaml"])
    if method == "factory.improvement.import":
        from superqode.factory.versioning import source_path

        return improvement.stage(root, plan["id"], _text(source_path(root, params["path"])))
    if method == "factory.improvement.external.import":
        if params.get("confirmed") is not True:
            raise ValueError("Explicitly import an external optimizer proposal")
        from superqode.factory.external import import_candidate
        from .ownership import Lease, project_lease_path
        from .ship import assert_idle

        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                return import_candidate(
                    root, plan["id"], engine=params["engine"], artifact=params["path"]
                )
            finally:
                lease.close()
    if method == "factory.improvement.preview":
        return improvement.preview(root, plan["id"], params["candidate"])
    if method == "factory.improvement.rollout.prepare":
        from superqode.factory import supertrace_rollout

        comparison = _completed_comparison(service, params)
        return supertrace_rollout.prepare(
            root,
            plan_id=plan["id"],
            candidate=params["candidate"],
            receipt=comparison["receipt_digest"],
            cap=params["cap"],
            failure_limit=params["failure_limit"],
            confirmed=params.get("confirmed"),
        )
    if method == "factory.improvement.adopt":
        if params.get("confirmed") is not True:
            raise ValueError("Explicitly adopt this candidate into a draft")
        comparison = _completed_comparison(service, params)
        from .ownership import Lease, project_lease_path
        from .ship import assert_idle

        with service.lock:
            assert_idle(service, params["project"])
            lease = Lease(project_lease_path(service.root, root))
            try:
                return improvement.adoption(
                    root, plan["id"], params["candidate"], comparison["receipt_digest"]
                )
            finally:
                lease.close()
    raise ValueError("Unknown improvement operation")


def validate_request(root, params, *, service=None):
    action = params.get("factory_action")
    if params.get("confirmed") is not True:
        raise ValueError("Explicitly confirm factory execution")
    common = {"factory_action": action, "confirmed": True}
    if "command_id" in params:
        common["command_id"] = params["command_id"]
    if action in {"campaign-run", "campaign-worker"}:
        from superqode.factory import campaigns
        from superqode.providers.model_specs import split_provider_model_ref

        manifest, state = campaigns._load(
            root, params["campaign"], params["campaign_digest"], fresh=True
        )
        experiment = manifest["policy"]["experiment"]
        snapshot = resolve_factory(load_factory(root=root))
        routes = [
            snapshot.payload["harnesses"][experiment["binding"]]["model_policy"]["primary"],
            experiment["reflection_model"],
            *experiment.get("route_models", []),
        ]
        providers = {split_provider_model_ref(model).provider for model in routes}
        remaining = manifest["policy"]["max_seconds"] - (
            time.time() - state["started"] if state["started"] else 0
        )
        if remaining < 1 or state["status"] != "ready":
            raise ValueError("Campaign is held or its wall-time budget expired")
        return {
            **common,
            "campaign": manifest["id"],
            "campaign_digest": manifest["digest"],
            "factory_providers": sorted(providers),
            "provider": "",
            "model": "",
            "factory_deadline_seconds": max(
                1,
                int(
                    remaining
                    if action == "campaign-worker"
                    else min(remaining, experiment["max_seconds"])
                ),
            ),
        }
    if action == "suite-run":
        if service is None:
            raise ValueError("Suite execution requires a registered native plan")
        from .factory_trials import registered
        from superqode.factory import trials
        from superqode.providers.model_specs import split_provider_model_ref

        plan = registered(service, params)
        providers = set()
        for entry in plan["entries"]:
            _, _, _, compiled = trials._order(root, entry)
            for harness in compiled.snapshot.payload["harnesses"].values():
                policy = harness["model_policy"]
                for model in (policy["primary"], *policy.get("fallbacks", [])):
                    route = split_provider_model_ref(model)
                    if route.provider in {"synthetic", "acp"}:
                        raise ValueError("Trial suites require direct model providers")
                    providers.add(route.provider)
        started = trials.scorecard(root, plan["id"], plan["digest"])["started"]
        remaining = plan["suite"]["budget"]["max_seconds"] - (
            time.time() - started if started else 0
        )
        if remaining <= 0:
            raise ValueError("Suite wall-time budget expired; prepare a new suite")
        return {
            **common,
            "suite": plan["id"],
            "suite_digest": plan["digest"],
            "factory_providers": sorted(providers),
            "provider": "",
            "model": "",
            "factory_deadline_seconds": max(1, int(remaining)),
        }
    if action in {"improvement-search", "improvement-compare"}:
        from superqode.factory import improvement

        if service is None:
            raise ValueError("Factory improvement requires a prepared native plan")
        plan = _improvement_plan(service, params)
        improvement.budget(root, plan).check_admission()
        if (improvement.folder(root, plan["id"]) / "comparison.claim").exists():
            raise ValueError("This plan already exposed a held-out comparison; prepare a new plan")
        if action == "improvement-search" and (
            not plan["reflection_model"]
            or not any(
                row["id"] == plan.get("optimizer_engine", "gepa") and row["available"]
                for row in improvement.capabilities()["optimizer_engines"]
            )
        ):
            raise ValueError(
                "Select an available optimizer engine and an explicit reflection model; no dependencies are installed automatically"
            )
        candidate = params.get("candidate", "")
        candidate_text = ""
        if action == "improvement-compare":
            _, candidate_text = improvement.get_candidate(root, plan, candidate)
        from superqode.providers.model_specs import split_provider_model_ref

        providers = {plan["provider"]}
        if plan.get("target_kind") == "route":
            models = (
                plan["route_models"]
                if action == "improvement-search"
                else [read_mapping(candidate_text)["model"]]
            )
            providers.update(split_provider_model_ref(model).provider for model in models)
        if action == "improvement-search":
            providers.add(split_provider_model_ref(plan["reflection_model"]).provider)
        return {
            **common,
            "plan": plan["id"],
            "plan_digest": plan["digest"],
            "candidate": candidate,
            "factory_providers": sorted(providers),
            "provider": "",
            "model": "",
            "factory_deadline_seconds": max(
                0.01,
                plan["max_seconds"] - improvement.budget(root, plan).summary()["elapsed_seconds"],
            ),
        }
    if action == "source-commit":
        from superqode.factory.versioning import selected_review

        if service is None:
            raise ValueError("Factory source commits require a reviewed desktop operation")
        review = _source_review(service, params)
        selected_review(review, params.get("paths"))
        message = params.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 5000:
            raise ValueError("Enter a Factory commit message of up to 5,000 characters")
        return {
            **common,
            "source_plan": review,
            "paths": params["paths"],
            "message": message,
            "factory_providers": [],
            "provider": "",
            "model": "",
        }
    if action in {"generate", "verifier-generate", "rlm-architect"}:
        from superqode.providers.registry import PROVIDERS

        raw_yaml = str(params.get("yaml", ""))
        if action != "rlm-architect" or raw_yaml.strip():
            data = read_mapping(raw_yaml)
            validate_definition(data)
            if action == "verifier-generate" and data != load_factory(root=root).data:
                raise ValueError("Save the Factory draft before proposing its verifiers")
            _credentials(data)
        description = params.get("description", "")
        if action == "rlm-architect":
            if not isinstance(description, str) or len(description) > 8000:
                raise ValueError("Describe the factory in under 8000 characters")
        elif not isinstance(description, str) or not 0 < len(description) <= 8000:
            raise ValueError("Describe the factory")
        provider = str(params.get("provider", ""))
        model = str(params.get("model", ""))
        if not model or provider not in PROVIDERS or PROVIDERS[provider].harness_only:
            provider, model = "", ""
        from superqode.factory.templates import TEMPLATE_NAMES

        workflow = params.get("workflow", "")
        if workflow not in TEMPLATE_NAMES:
            workflow = ""
        allow_cloud = params.get("allow_cloud") is True if action == "rlm-architect" else False
        execution_model = (
            str(params.get("execution_model", "")).strip() if action == "rlm-architect" else ""
        )
        return {
            **common,
            "yaml": raw_yaml,
            "description": description,
            "provider": provider,
            "model": model,
            "workflow": workflow,
            "allow_cloud": allow_cloud,
            "execution_model": execution_model,
            "local_harness": params.get("local_harness", "") if action == "rlm-architect" else "",
            "factory_providers": [provider] if provider else [],
        }
    if action not in {"worker", "verify", "apply"}:
        raise ValueError("Unsupported factory action")
    store = factory_store(root)
    plan = validate_factory_order(store.get(params["run"]), store=store)
    if action == "verify":
        from superqode.factory.verification import evaluator_contract

        evaluator_contract(plan)
    if action == "apply":
        from superqode.factory.release import require_authorization

        order = store.get(params["run"])
        require_authorization(order)
        payload = order.metadata["factory_release"]["payload"]
        if (
            params.get("candidate_id") != payload["candidate_id"]
            or params.get("candidate_digest") != payload["candidate_digest"]
        ):
            raise ValueError("Inspected candidate changed before applying")
    from superqode.providers.model_specs import split_provider_model_ref

    providers = set()
    if action == "worker":
        for harness in plan.snapshot.payload["harnesses"].values():
            policy = harness["model_policy"]
            providers.update(
                split_provider_model_ref(model).provider
                for model in (policy["primary"], *policy.get("fallbacks", []))
            )
    safe = {
        **common,
        "run": params["run"],
        "factory_providers": sorted(providers),
        "provider": "",
        "model": "",
    }
    if action == "apply":
        safe.update({key: params[key] for key in ("candidate_id", "candidate_digest")})
    return safe


async def run(request, emit):
    from superqode.factory.runtime import factory_store

    action, root = request["factory_action"], request["cwd"]
    if action in {"campaign-run", "campaign-worker"}:
        import asyncio
        from superqode.factory import campaigns

        operation = campaigns.run_worker if action == "campaign-worker" else campaigns.advance
        result = await asyncio.to_thread(
            operation, root, request["campaign"], request["campaign_digest"], live=True
        )
    elif action == "suite-run":
        from superqode.factory import trials

        result = await trials.advance(root, request["suite"], request["suite_digest"], emit=emit)
    elif action in {"improvement-search", "improvement-compare"}:
        from superqode.factory import improvement

        improvement.load(root, request["plan"], request["plan_digest"], fresh=True)
        if action == "improvement-compare":
            result = await improvement.compare(
                root, request["plan"], request["candidate"], request["plan_digest"]
            )
        else:
            # This is already a dedicated existing desktop worker process.
            import asyncio

            result = await asyncio.to_thread(
                improvement.optimize, root, request["plan"], request["plan_digest"]
            )
    elif action == "source-commit":
        from superqode.factory.versioning import commit_sources

        result = commit_sources(root, request["source_plan"], request["paths"], request["message"])
    elif action in {"generate", "verifier-generate", "rlm-architect"}:
        from superqode.factory.generation import generate_factory, proposal_from_description
        from superqode.factory.rlm_architect import architect_factory
        from superqode.factory.verifiers import generate as generate_verifiers

        if action == "rlm-architect":
            result = await architect_factory(
                root,
                description=request.get("description", ""),
                yaml_text=request.get("yaml", ""),
                workflow=request.get("workflow", ""),
                provider=request.get("provider", ""),
                model=request.get("model", ""),
                allow_cloud=bool(request.get("allow_cloud", False)),
                execution_model=str(request.get("execution_model", "")),
                local_harness=request.get("local_harness", ""),
            )
        elif action == "verifier-generate":
            result = await generate_verifiers(
                root,
                description=request["description"],
                provider=request["provider"],
                model=request["model"],
            )
        elif not (request.get("provider") and request.get("model")):
            result = proposal_from_description(
                request["description"], workflow=request.get("workflow", "")
            )
        else:
            try:
                result = await generate_factory(
                    description=request["description"],
                    yaml_text=request["yaml"],
                    provider=request["provider"],
                    model=request["model"],
                )
            except ValueError as exc:
                if "local drafting model" not in str(exc):
                    raise
                result = proposal_from_description(
                    request["description"],
                    workflow=request.get("workflow", ""),
                    privacy_blocked=True,
                )
    elif action == "worker":
        from superqode.workorders.worker import WorkOrderWorker, WorkOrderWorkerConfig

        worker = WorkOrderWorker(
            factory_store(root),
            WorkOrderWorkerConfig(
                worker_id="studio-" + request["job_id"],
                reference=request["run"],
                isolation="worktree",
                once=True,
            ),
        )
        stats = await worker.run()
        order = factory_store(root).get(request["run"])
        result = {
            "stats": stats.to_dict(),
            "run": order.work_order_id,
            "factory_state": order.status.value,
        }
    elif action == "verify":
        from superqode.factory.verification import verify_factory
        from superqode.gauge import record_factory_digest

        # A dedicated worker process owns the bounded native verifier.
        verified = verify_factory(request["run"], root=root)
        result = {
            "run": request["run"],
            "verification_status": verified["report"]["status"],
            "record": verified["record"],
            "missing_evidence": verified["report"]["missing_evidence"],
            "gauge": {
                "verdict": verified["record"]["decision"]["verdict"],
                "reasons": verified["record"]["decision"].get("reasons", []),
                "factory_digest": record_factory_digest(verified["record"]),
                "candidate": verified["record"]["subject"]["candidate"],
            },
            "traceability": verified["traceability"],
        }
    else:
        from superqode.factory.release import apply_approved

        result = apply_approved(
            request["run"],
            root=root,
            candidate_id=request["candidate_id"],
            candidate_digest=request["candidate_digest"],
        )
        result = {"run": result.work_order_id, "factory_state": result.status.value}
    emit("result", {"status": "completed", "factory_action": action, **result})
