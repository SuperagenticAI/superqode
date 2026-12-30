"""Desktop service RPC handlers for SuperQode Quorum Pair/Panel manual reviews (Q1).

- Resolves the actual recorded writer from owned job data BEFORE trusting UI picker values
  so a builder can never review its own work.
- Atomically reserves attempt IDs and registers cancel events BEFORE snapshot capture so
  retries never double-invoke and cancellation during capture aborts before vendor calls.
- Filters receipts by conversation BEFORE applying limit and revalidates full candidate
  manifests for staleness.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import threading
from pathlib import Path
from typing import Any

from superqode.desktop_service.ownership import Lease, project_lease_path
from superqode.quorum.adapters import (
    Invoker,
    invoke_native_cli,
    invoke_native_cli_write,
    verify_subscription_route,
)
from superqode.quorum.ballot import canonical_member_id
from superqode.quorum.engine import (
    DEFAULT_MAX_PROMPT_CHARS,
    _repo_storage_key,
    capture_candidate_snapshot,
    run_quorum_review,
)
from superqode.quorum.spec import QuorumSpec
from superqode.quorum.workflow import (
    WorkflowConfig,
    workflow_preflight,
    apply_workflow,
    default_workflow_config,
    list_workflow_runs,
    load_workflow_config,
    load_workflow_run,
    run_workflow,
    workflow_config_from_dict,
)

PRIMARY_QUORUM_SEATS = ("codex", "antigravity", "grok")


class QuorumDesktopService:
    """Host-owned Quorum review orchestration for the Mac desktop app."""

    def __init__(self, desktop_service) -> None:
        self.service = desktop_service
        self._attempt_lock = threading.Lock()
        self._active_cancels: dict[str, threading.Event] = {}
        self._workflow_projects: dict[str, str] = {}

    @property
    def state_root(self) -> Path:
        return Path(self.service.root) / "quorum"

    def _resolve_builder(
        self,
        project_id: str,
        explicit_builder: str,
        conversation_id: str,
    ) -> str:
        """Resolve the actual writer from owned job history FIRST, then explicit fallback."""
        conv = str(conversation_id or "").strip()
        recorded_builder = ""
        if conv:
            rows = self.service._all(
                "SELECT project, request FROM jobs WHERE id = ? LIMIT 1",
                (conv,),
            )
            if rows and str(rows[0]["project"]) == project_id:
                try:
                    req = json.loads(rows[0]["request"] or "{}")
                except ValueError:
                    req = {}
                for key in ("harness", "provider"):
                    cand = canonical_member_id(str(req.get(key) or ""))
                    if cand:
                        recorded_builder = cand
                        break
        if recorded_builder:
            return recorded_builder
        cleaned = canonical_member_id(explicit_builder)
        if cleaned:
            return cleaned
        raise ValueError(
            "Builder identity is unknown; provide the builder or select an owned conversation "
            "before running an independent Quorum review."
        )

    def _attempt_record_path(self, repo_id: str, attempt_id: str) -> Path:
        safe = "".join(c for c in attempt_id if c.isalnum() or c in "-_")[:80] or "att"
        return self.state_root / repo_id / "_attempts" / f"{safe}.json"

    def _attempt_progress_path(self, repo_id: str, attempt_id: str) -> Path:
        safe = "".join(c for c in attempt_id if c.isalnum() or c in "-_")[:80] or "att"
        return self.state_root / repo_id / "_attempts" / f"{safe}.progress.json"

    @staticmethod
    def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)

    def _review_progress_writer(self, repo_id: str, attempt_id: str):
        path = self._attempt_progress_path(repo_id, attempt_id)

        def write(payload: dict[str, Any]) -> None:
            self._write_json_atomic(path, payload)

        return write

    def status(self, params: dict[str, Any]) -> dict[str, Any]:
        """Live status of a manual review attempt (progress while running, receipt when done)."""
        project_id = str(params.get("project") or "").strip()
        attempt_id = str(params.get("attempt_id") or params.get("run_id") or "").strip()
        if not project_id or not attempt_id:
            raise ValueError("project and attempt_id are required")
        root = Path(self.service.project(project_id)).resolve()
        repo_id = _repo_storage_key(root)
        with self._attempt_lock:
            running = attempt_id in self._active_cancels
        progress: dict[str, Any] = {}
        progress_path = self._attempt_progress_path(repo_id, attempt_id)
        if progress_path.is_file():
            try:
                progress = json.loads(progress_path.read_text(encoding="utf-8"))
            except Exception:
                progress = {}
        receipt: dict[str, Any] = {}
        attempt_file = self._attempt_record_path(repo_id, attempt_id)
        if attempt_file.is_file():
            try:
                receipt = json.loads(attempt_file.read_text(encoding="utf-8")).get("receipt") or {}
            except Exception:
                receipt = {}
        return {
            "attempt_id": attempt_id,
            "running": running,
            "progress": progress,
            "receipt": receipt,
        }

    def routes(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.adapters import (
            BUILDER_ONLY_CLI_MEMBERS,
            MODEL_FAMILY,
            WRITABLE_CLI_COMMANDS,
        )
        from superqode.quorum.readiness import clear as clear_readiness, status

        if params.get("refresh_readiness"):
            clear_readiness()

        requested = params.get("seats") or PRIMARY_QUORUM_SEATS
        if params.get("all_agents"):
            from superqode.quorum.adapters import detect_native_clis

            requested = list(
                dict.fromkeys([*PRIMARY_QUORUM_SEATS, *(c.member_id for c in detect_native_clis())])
            )

        seats = []
        for seat in requested:
            rv = verify_subscription_route(str(seat))
            builder_only = rv.member_id in BUILDER_ONLY_CLI_MEMBERS
            seats.append(
                {
                    "id": rv.member_id,
                    "family": MODEL_FAMILY.get(rv.member_id, "unknown"),
                    "builder": rv.member_id in WRITABLE_CLI_COMMANDS,
                    "builder_only": builder_only,
                    "reviewer_allowed": not builder_only,
                    "installed": bool(rv.binary_path),
                    "available": rv.available,
                    "verified": rv.verified,
                    "status": rv.status,
                    "account": status(rv.member_id),
                    "binary_path": rv.binary_path,
                    "stripped_env_vars": list(rv.stripped_env_vars),
                    "reason": rv.reason,
                    "read_only_enforced": rv.read_only_enforced,
                }
            )
        if params.get("include_local"):
            from superqode.quorum.local_reviewer import (
                canonical_identity as local_canonical_identity,
                engine_label,
                qualified_all as local_reviewers,
            )
            from superqode.quorum.local_writer import qualified_all as local_writers

            for record in local_reviewers():
                eng = record.get("engine", "ollama")
                label = engine_label(eng)
                seats.append(
                    {
                        "id": record["id"],
                        "available": True,
                        "review_only": True,
                        "engine": eng,
                        "model": record["model"],
                        "port": record.get("port"),
                        "canonical_identity": local_canonical_identity(record),
                        "family": f"{label} · Local",
                        "builder": False,
                        "name": f"{label} · {record['model']}",
                    }
                )
            for w in local_writers():
                eng = w.get("engine", "ollama")
                label = engine_label(eng)
                seats.append(
                    dict(
                        id=w["id"],
                        name=f"{label} · {w['model']}",
                        engine=eng,
                        model=w["model"],
                        port=w.get("port"),
                        canonical_identity=local_canonical_identity(w),
                        family=f"{label} · Local",
                        builder=True,
                        available=True,
                        writer_only=True,
                    )
                )
        return {"seats": seats}

    def preview(self, params: dict[str, Any]) -> dict[str, Any]:
        """Inspect exact working-tree scope and excluded paths BEFORE disclosing code."""
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before previewing Quorum scope")
        root = Path(self.service.project(project_id)).resolve()
        base_ref = str(params.get("base_ref") or "HEAD").strip() or "HEAD"
        selected_paths = params.get("selected_paths")
        max_chars = int(params.get("max_prompt_chars") or DEFAULT_MAX_PROMPT_CHARS)

        lease = Lease(project_lease_path(self.service.root, root))
        tmp_dir = self.state_root / f"_preview_{secrets.token_hex(4)}"
        try:
            snap = capture_candidate_snapshot(
                root,
                run_dir=tmp_dir,
                base_ref=base_ref,
                selected_paths=selected_paths,
                max_prompt_chars=max_chars,
            )
        finally:
            lease.close()
            shutil.rmtree(tmp_dir, ignore_errors=True)

        try:
            builder = self._resolve_builder(
                project_id,
                str(params.get("builder") or ""),
                str(params.get("conversation_id") or ""),
            )
        except ValueError:
            builder = ""
        return {
            "builder": builder,
            "project": project_id,
            "repo_id": _repo_storage_key(root),
            "base_ref": snap.base_ref,
            "head_sha": snap.head_sha,
            "candidate_manifest_digest": snap.manifest_digest,
            "included_paths": snap.included_paths,
            "excluded_paths": snap.excluded_paths,
            "missing_paths": snap.missing_paths,
            "total_chars": snap.total_chars,
            "coverage_complete": snap.coverage_complete,
            "has_changes": bool(snap.included_paths or snap.diff_text.strip()),
        }

    def cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        attempt_id = str(params.get("attempt_id") or params.get("run_id") or "").strip()
        if not attempt_id:
            return {"cancelled": False, "reason": "attempt_id or run_id required"}
        with self._attempt_lock:
            ev = self._active_cancels.get(attempt_id)
            if ev is not None:
                ev.set()
                return {"cancelled": True, "attempt_id": attempt_id, "run_id": attempt_id}
        return {"cancelled": False, "attempt_id": attempt_id, "run_id": attempt_id}

    def review(
        self,
        params: dict[str, Any],
        *,
        invoker: Invoker = invoke_native_cli,
    ) -> dict[str, Any]:
        """Run a manual Q1 Pair (or Panel) review over the verified frozen manifest."""
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before running Quorum review")
        root = Path(self.service.project(project_id)).resolve()
        repo_id = _repo_storage_key(root)
        raw_reviewers = params.get("reviewers") or params.get("members") or []
        if isinstance(raw_reviewers, str):
            raw_reviewers = [r.strip() for r in raw_reviewers.split(",") if r.strip()]
        reviewers = [canonical_member_id(r) for r in raw_reviewers if str(r).strip()]
        if not reviewers:
            raise ValueError("Choose at least one independent reviewer")

        conversation_id = str(params.get("conversation_id") or "").strip()
        builder = self._resolve_builder(
            project_id,
            str(params.get("builder") or "").strip(),
            conversation_id,
        )
        policy = str(params.get("policy") or "severity-gated").strip()
        phase = str(params.get("phase") or "build").strip().lower()
        base_ref = str(params.get("base_ref") or "HEAD").strip() or "HEAD"
        selected_paths = params.get("selected_paths")
        expected_digest = str(params.get("candidate_manifest_digest") or "").strip()
        attempt_id = str(params.get("attempt_id") or "").strip() or f"att_{secrets.token_hex(6)}"
        max_rounds = (
            1 if len(reviewers) == 1 else min(max(int(params.get("max_review_rounds") or 2), 1), 2)
        )
        timeout_s = min(max(int(params.get("timeout_s") or 300), 10), 600)
        max_chars = int(params.get("max_prompt_chars") or DEFAULT_MAX_PROMPT_CHARS)

        # Atomically reserve attempt_id and register cancel_ev BEFORE snapshot capture.
        attempt_file = self._attempt_record_path(repo_id, attempt_id)
        with self._attempt_lock:
            if attempt_id in self._active_cancels:
                raise ValueError(f"Quorum attempt {attempt_id!r} is already running")
            cancel_ev = threading.Event()
            self._active_cancels[attempt_id] = cancel_ev

        try:
            # Acquire a short lease through manifest validation; release before invoking any vendor CLI.
            lease = Lease(project_lease_path(self.service.root, root))
            tmp_check = self.state_root / f"_check_{secrets.token_hex(4)}"
            try:
                snap = capture_candidate_snapshot(
                    root,
                    run_dir=tmp_check,
                    base_ref=base_ref,
                    selected_paths=selected_paths,
                    max_prompt_chars=max_chars,
                )
                if cancel_ev.is_set():
                    cancelled_receipt = {
                        "run_id": f"cancelled-{attempt_id}",
                        "attempt_id": attempt_id,
                        "repo_id": repo_id,
                        "conversation_id": conversation_id,
                        "phase": phase,
                        "members": reviewers,
                        "stale": True,
                        "decision": {
                            "consensus_reached": False,
                            "verdict": "PAUSED",
                            "policy": policy,
                            "approval_ratio": 0.0,
                            "blocking_count": 0,
                            "execution_failed": True,
                            "reason": "Quorum review was cancelled during snapshot capture.",
                        },
                        "findings": [],
                        "verification_status": "pending",
                    }
                    return cancelled_receipt
                if expected_digest and snap.manifest_digest != expected_digest:
                    raise ValueError(
                        "Repository scope changed after preview; refresh preview before running Quorum review."
                    )
                if not snap.included_paths and not snap.diff_text.strip():
                    raise ValueError(
                        "No authorized local changes found to review in this repository"
                    )
                verified_digest = snap.manifest_digest
                # Retry only the same review of the same candidate in this repository.
                identity = {
                    "attempt_id": attempt_id,
                    "project": project_id,
                    "builder": builder,
                    "conversation_id": conversation_id,
                    "reviewers": reviewers,
                    "phase": phase,
                    "policy": policy,
                    "rounds": max_rounds,
                    "base_ref": base_ref,
                    "digest": verified_digest,
                }
                if attempt_file.is_file():
                    cached = json.loads(attempt_file.read_text(encoding="utf-8"))
                    if snap.stale_during_capture or cached.get("request") != identity:
                        raise ValueError("Review attempt changed. Refresh and start a new review.")
                    return cached["receipt"]
            finally:
                lease.close()
                shutil.rmtree(tmp_check, ignore_errors=True)

            spec = QuorumSpec(
                members=reviewers,
                policy=policy,
                max_review_rounds=max_rounds,
                timeout_s=timeout_s,
            )
            result = run_quorum_review(
                root,
                spec,
                diff_text=None,
                base_ref=base_ref,
                builder=builder,
                phase=phase,
                conversation_id=conversation_id,
                attempt_id=attempt_id,
                selected_paths=selected_paths,
                state_root=self.state_root,
                max_prompt_chars=max_chars,
                expected_manifest_digest=verified_digest,
                cancel_event=cancel_ev,
                invoker=invoker,
                progress=self._review_progress_writer(repo_id, attempt_id),
            )
            out = {
                **result.receipt,
                "receipt_path": str(result.run_dir / "receipt.json"),
                "verification_status": "pending",
            }
            attempt_file.parent.mkdir(parents=True, exist_ok=True)
            pending = attempt_file.with_suffix(".tmp")
            pending.write_text(json.dumps({"request": identity, "receipt": out}), encoding="utf-8")
            pending.replace(attempt_file)
            return out
        finally:
            with self._attempt_lock:
                self._active_cancels.pop(attempt_id, None)
            self._attempt_progress_path(repo_id, attempt_id).unlink(missing_ok=True)

    def delete_receipt(self, params: dict[str, Any]) -> dict[str, Any]:
        """Delete a stored manual-review receipt and its attempt records."""
        project_id = str(params.get("project") or "").strip()
        run_id = str(params.get("run_id") or params.get("id") or "").strip()
        if not project_id or not run_id:
            raise ValueError("project and run_id are required")
        safe_id = "".join(c for c in run_id if c.isalnum() or c in "-_")[:80]
        if not safe_id.startswith("qrm-"):
            raise ValueError("Only Quorum review receipts (qrm-…) can be deleted here")
        root = Path(self.service.project(project_id)).resolve()
        repo_id = _repo_storage_key(root)
        run_dir = self.state_root / repo_id / safe_id
        receipt_file = run_dir / "receipt.json"
        attempt_id = ""
        if receipt_file.is_file():
            try:
                attempt_id = str(
                    json.loads(receipt_file.read_text(encoding="utf-8")).get("attempt_id") or ""
                )
            except Exception:
                attempt_id = ""
        with self._attempt_lock:
            active_attempts = list(self._active_cancels)
        if not attempt_id:
            # In-flight reviews have no receipt yet; map run_id via live progress files.
            for att in active_attempts:
                progress_path = self._attempt_progress_path(repo_id, att)
                if not progress_path.is_file():
                    continue
                try:
                    if (
                        json.loads(progress_path.read_text(encoding="utf-8")).get("run_id")
                        == safe_id
                    ):
                        attempt_id = att
                        break
                except Exception:
                    continue
        with self._attempt_lock:
            if attempt_id and attempt_id in self._active_cancels:
                raise ValueError("This review is still running; cancel it before deleting")
        if not run_dir.is_dir():
            raise ValueError(f"Quorum receipt not found: {safe_id}")
        shutil.rmtree(run_dir, ignore_errors=True)
        if attempt_id:
            self._attempt_record_path(repo_id, attempt_id).unlink(missing_ok=True)
            self._attempt_progress_path(repo_id, attempt_id).unlink(missing_ok=True)
        return {"deleted": True, "run_id": safe_id}

    def list_receipts(self, params: dict[str, Any]) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            return {"items": []}
        root = Path(self.service.project(project_id)).resolve()
        repo_dir = self.state_root / _repo_storage_key(root)
        if not repo_dir.is_dir():
            return {"items": []}
        conv_filter = str(params.get("conversation_id") or "").strip()
        limit = min(max(int(params.get("limit") or 10), 1), 50)

        matched: list[tuple[str, str, dict[str, Any]]] = []
        for f in repo_dir.glob("qrm-*/receipt.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if (
                "conversation_id" in params
                and str(data.get("conversation_id") or "") != conv_filter
            ):
                continue
            data["id"] = data["run_id"]
            data["receipt_path"] = str(f)
            matched.append((str(data.get("created_at") or ""), str(data.get("run_id") or ""), data))

        matched.sort(key=lambda item: (item[0], item[1]), reverse=True)
        selected = [item[2] for item in matched[:limit]]

        for data in selected:
            if data.get("stale"):
                continue
            expected_digest = str(data.get("candidate_manifest_digest") or "")
            if not expected_digest:
                continue
            included = (data.get("coverage") or {}).get("included_paths") or None
            tmp_dir = self.state_root / f"_stale_{secrets.token_hex(4)}"
            try:
                snap = capture_candidate_snapshot(
                    root,
                    run_dir=tmp_dir,
                    base_ref=str(data.get("base_ref") or "HEAD"),
                    selected_paths=included,
                )
                if snap.stale_during_capture or snap.manifest_digest != expected_digest:
                    data["stale"] = True
            except Exception:
                data["stale"] = True
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)
        return {"items": selected}

    def factory_inspect(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.factory_preset import inspect_project_factory

        project_id = str(params.get("project") or "").strip()
        if not project_id:
            return {"exists": False}
        root = Path(self.service.project(project_id)).resolve()
        return inspect_project_factory(root)

    def factory_import(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.factory_preset import import_factory_to_quorum_config

        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before importing a Software Factory into Quorum")
        root = Path(self.service.project(project_id)).resolve()
        reviewers = params.get("reviewers", ["grok"])
        if isinstance(reviewers, str):
            reviewers = [r.strip() for r in reviewers.split(",") if r.strip()]
        return import_factory_to_quorum_config(
            root,
            builder=str(params.get("builder") or "codex"),
            reviewers=reviewers,
            policy=str(params.get("policy") or "severity-gated"),
            execution_target=str(params.get("execution_target") or "local"),
            superagentos=params.get("superagentos")
            if isinstance(params.get("superagentos"), dict)
            else {},
            use_selected_team=bool(params.get("use_selected_team", True)),
            max_rounds=int(params.get("max_rounds") or 3),
            on_exhaustion=str(params.get("on_exhaustion") or "pause"),
            chair=str(params.get("chair") or ""),
            max_provider_calls=int(params.get("max_provider_calls") or 24),
            serial_reviewers=params.get("serial_reviewers"),
            max_wall_seconds=int(params.get("max_wall_seconds") or 1800),
            timeout_s=int(params.get("timeout_s") or 300),
            mode=str(params.get("mode") or "independent_parallel"),
            factory_digest=str(params.get("factory_digest") or ""),
        )

    def factory_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.factory_preset import preview_factory_preset

        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before previewing Save as Factory")
        root = Path(self.service.project(project_id)).resolve()
        if params.get("run_id"):
            from superqode.quorum.factory_preset import workflow_factory_preview

            return workflow_factory_preview(root, self.workflow_status(params))
        return preview_factory_preset(
            root,
            name=str(params.get("name") or root.name or "quorum-superagent"),
            builder=str(params.get("builder") or "antigravity"),
            reviewers=params.get("reviewers") or ["codex"],
            phases=params.get("phases") or ["plan", "build", "qa", "release"],
            policy=str(params.get("policy") or "severity-gated"),
            auto_repair=bool(params.get("auto_repair", True)),
            max_iterations=int(params.get("max_iterations") or 2),
            execution_target=str(params.get("execution_target") or "local"),
            acceptance_criteria=params.get("acceptance_criteria") or (),
            checks_only=params.get("checks_only") is True,
        )

    def factory_save(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.factory_preset import save_factory_preset

        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before saving Factory preset")
        root = Path(self.service.project(project_id)).resolve()
        lease = Lease(project_lease_path(self.service.root, root))
        try:
            return save_factory_preset(
                root,
                name=str(params.get("name") or root.name or "quorum-superagent"),
                builder=str(params.get("builder") or "antigravity"),
                reviewers=params.get("reviewers") or ["codex"],
                phases=params.get("phases") or ["plan", "build", "qa", "release"],
                policy=str(params.get("policy") or "severity-gated"),
                auto_repair=bool(params.get("auto_repair", True)),
                max_iterations=int(params.get("max_iterations") or 2),
                execution_target=str(params.get("execution_target") or "local"),
                acceptance_criteria=params.get("acceptance_criteria") or (),
                checks_only=params.get("checks_only") is True,
                confirmed=params.get("confirmed") is True,
                overwrite_custom=params.get("overwrite_custom") is True,
                preview_digest=str(params.get("preview_digest") or ""),
            )
        finally:
            lease.close()

    def _workflow_config(self, root: Path, params: dict[str, Any]) -> WorkflowConfig:
        raw = params.get("config") or params.get("workflow")
        config_path = str(params.get("config_path") or "").strip()
        if config_path and not isinstance(raw, dict):
            candidate = (root / config_path).resolve()
            if root.resolve() not in candidate.parents and candidate != root.resolve():
                raise ValueError("Workflow config path must stay inside the selected project")
            if not candidate.is_file():
                raise ValueError(f"Workflow config not found: {config_path}")
            raw = load_workflow_config(candidate).to_dict()
        if isinstance(raw, dict):
            # A target selected in the UI must also apply to saved workflows.
            overrides = {
                key: params[key]
                for key in ("execution_target", "superagentos", "agent_options")
                if key in params
            }
            return workflow_config_from_dict({**raw, **overrides})
        reviewers = params.get("reviewers") or ["antigravity"]
        if isinstance(reviewers, str):
            reviewers = [r.strip() for r in reviewers.split(",") if r.strip()]
        phases = params.get("phases") or ["plan", "build", "verify"]
        if isinstance(phases, str):
            phases = [p.strip() for p in phases.split(",") if p.strip()]
        execution_target = params.get("execution_target", "local")
        serial_param = params.get("serial_reviewers")
        serial_reviewers = (
            (execution_target != "superagentos")
            if serial_param is None
            else (serial_param is not False)
        )
        return default_workflow_config(
            builder=str(params.get("builder") or "codex"),
            execution_target=execution_target,
            superagentos=params.get("superagentos", {}),
            agent_options=params.get("agent_options", {}),
            reviewers=reviewers,
            phases=phases,
            policy=str(params.get("policy") or "severity-gated"),
            max_rounds=int(params.get("max_rounds") or 3),
            on_exhaustion=str(params.get("on_exhaustion") or "pause"),
            chair=str(params.get("chair") or ""),
            max_provider_calls=int(params.get("max_provider_calls") or 24),
            max_wall_seconds=int(params.get("max_wall_seconds") or 1800),
            timeout_s=int(params.get("timeout_s") or 300),
            base_ref=str(params.get("base_ref") or "HEAD"),
            mode=str(params.get("mode") or "independent_parallel"),
            checks_only=params.get("checks_only") is True,
            challenge=params.get("challenge") is True,
            serial_reviewers=serial_reviewers,
        )

    def workflow_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before previewing a Quorum workflow")
        root = Path(self.service.project(project_id)).resolve()
        cfg = self._workflow_config(root, params)
        return {
            "project": project_id,
            "repo_id": _repo_storage_key(root),
            **workflow_preflight(
                root,
                cfg,
                state_root=self.state_root if hasattr(self.service, "root") else None,
                preview_only=True,
            ),
            "config": cfg.to_dict(),
            "stages": [stage.to_dict() for stage in cfg.stages],
        }

    def workflow_run(
        self,
        params: dict[str, Any],
        *,
        invoker: Invoker = invoke_native_cli,
        writer_invoker: Invoker = invoke_native_cli_write,
    ) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before running a Quorum workflow")
        task = str(params.get("task") or "").strip()
        if not task:
            raise ValueError("A workflow task is required")
        root = Path(self.service.project(project_id)).resolve()
        cfg = self._workflow_config(root, params)
        requested_run_id = str(params.get("run_id") or params.get("attempt_id") or "").strip()
        run_id = (
            "".join(ch for ch in requested_run_id if ch.isalnum() or ch in "-_")[:80]
            or f"wfr-{secrets.token_hex(6)}"
        )
        if not run_id.startswith("wfr-"):
            run_id = f"wfr-{run_id}"

        with self._attempt_lock:
            if run_id in self._active_cancels:
                raise ValueError(f"Quorum workflow {run_id!r} is already running")
            cancel_ev = threading.Event()
            self._active_cancels[run_id] = cancel_ev
            self._workflow_projects[run_id] = project_id
        try:
            state = run_workflow(
                root,
                cfg,
                task,
                team=params.get("team") if isinstance(params.get("team"), dict) else None,
                state_root=self.state_root,
                invoker=invoker,
                writer_invoker=writer_invoker,
                cancel_event=cancel_ev,
                run_id=run_id,
                lease_root=self.service.root,
            )
            state["state_path"] = str(
                self.state_root / _repo_storage_key(root) / run_id / "state.json"
            )
            return self._compact_workflow_rpc(state)
        finally:
            with self._attempt_lock:
                self._active_cancels.pop(run_id, None)
                self._workflow_projects.pop(run_id, None)
            (self.state_root / _repo_storage_key(root) / run_id / "progress.json").unlink(
                missing_ok=True
            )

    def workflow_resume(self, params: dict[str, Any]) -> dict[str, Any]:
        """Resume a paused, failed, or interrupted workflow from its first non-completed stage."""
        project_id = str(params.get("project") or "").strip()
        run_id = str(params.get("run_id") or "").strip()
        if not project_id or not run_id:
            raise ValueError("project and run_id are required")
        root = Path(self.service.project(project_id)).resolve()
        prior = load_workflow_run(root, run_id, state_root=self.state_root)
        if prior is None:
            raise ValueError(f"Workflow run not found: {run_id}")
        cfg = workflow_config_from_dict(prior.get("config") or {})
        task = str(prior.get("task") or "")
        with self._attempt_lock:
            if run_id in self._active_cancels:
                raise ValueError(f"Quorum workflow {run_id!r} is already running")
            cancel_ev = threading.Event()
            self._active_cancels[run_id] = cancel_ev
            self._workflow_projects[run_id] = project_id
        try:
            state = run_workflow(
                root,
                cfg,
                task,
                state_root=self.state_root,
                cancel_event=cancel_ev,
                run_id=run_id,
                resume=True,
                expected_gate_digest=params.get("expected_gate_digest"),
                expected_resume_count=params.get("expected_resume_count"),
                lease_root=self.service.root,
            )
            state["state_path"] = str(
                self.state_root / _repo_storage_key(root) / run_id / "state.json"
            )
            return self._compact_workflow_rpc(state)
        finally:
            with self._attempt_lock:
                self._active_cancels.pop(run_id, None)
                self._workflow_projects.pop(run_id, None)
            (self.state_root / _repo_storage_key(root) / run_id / "progress.json").unlink(
                missing_ok=True
            )

    def workflow_list(self, params: dict[str, Any]) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            return {"items": []}
        root = Path(self.service.project(project_id)).resolve()
        limit = min(max(int(params.get("limit") or 20), 1), 50)
        return {
            "items": list_workflow_runs(
                root,
                state_root=self.state_root,
                limit=limit,
                scoped_only=params.get("scoped_only") is True,
            )
        }

    def workflow_status(self, params: dict[str, Any]) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        run_id = str(params.get("run_id") or "").strip()
        if not project_id or not run_id:
            raise ValueError("project and run_id are required")
        root = Path(self.service.project(project_id)).resolve()
        data = load_workflow_run(root, run_id, state_root=self.state_root)
        if data is None:
            raise ValueError(f"Workflow run not found: {run_id}")
        with self._attempt_lock:
            data["running"] = data["run_id"] in self._active_cancels
        data["owned_here"] = data["running"]
        if data.get("status") == "running" and not data["running"]:
            from .ownership import Lease, project_lease_path

            try:
                probe = Lease(project_lease_path(self.service.root, root))
            except ValueError:
                data["running"] = True
            else:
                probe.close()
        if data.get("status") == "running":
            progress_path = (
                self.state_root / _repo_storage_key(root) / data["run_id"] / "progress.json"
            )
            if progress_path.is_file():
                try:
                    data["progress"] = json.loads(progress_path.read_text(encoding="utf-8"))
                except Exception:
                    pass
        # Backfill local model + engine display names on existing runs so Debate Room / SuperTrace
        # always show the exact engine and model name instead of opaque local-<hash> IDs.
        agents = data.get("agents")
        if isinstance(agents, dict):
            from superqode.quorum.local_reviewer import (
                engine_label,
                qualified_for as local_reviewer_for,
            )
            from superqode.quorum.local_writer import qualified_for as local_writer_for

            preflight_routes = {
                str(r.get("id") or ""): r
                for r in ((data.get("preflight") or {}).get("routes") or [])
                if isinstance(r, dict)
            }
            for member_id, seat in agents.items():
                if not isinstance(seat, dict) or not str(member_id).startswith("local-"):
                    continue
                if seat.get("model") and seat.get("engine_label"):
                    continue
                route = preflight_routes.get(member_id) or {}
                if route.get("model"):
                    seat.setdefault("model", route["model"])
                    seat.setdefault("display_name", route.get("display_name") or route["model"])
                    seat.setdefault("engine", route.get("engine") or "ollama")
                    seat.setdefault(
                        "engine_label",
                        route.get("engine_label") or engine_label(seat["engine"]),
                    )
                    continue
                rec = (
                    local_writer_for(member_id)
                    if str(member_id).startswith("local-write-")
                    else local_reviewer_for(member_id)
                )
                if rec and rec.get("model"):
                    eng = rec.get("engine", "ollama")
                    seat["model"] = rec["model"]
                    seat["display_name"] = rec["model"]
                    seat["engine"] = eng
                    seat["engine_label"] = engine_label(eng)
                else:
                    reason = str(route.get("reason") or "")
                    if " · " in reason:
                        eng_lbl, mdl = reason.split(" · ", 1)
                        seat.setdefault("engine_label", eng_lbl.strip())
                        seat.setdefault("model", mdl.strip())
                        seat.setdefault("display_name", mdl.strip())

        from .session_supertrace import quorum_snapshot

        data["supertrace"] = quorum_snapshot(data, data.get("progress", {}))
        return self._compact_workflow_rpc(data)

    @staticmethod
    def _compact_workflow_rpc(payload: dict[str, Any]) -> dict[str, Any]:
        """Guarantee desktop RPC frames stay well below Swift's 16 MiB frame limit.

        Full artifacts and traces remain intact on disk at `state_path` for Export JSON.
        """
        max_total_bytes = 8 * 1024 * 1024

        def encoded_size(obj: Any) -> int:
            return len(json.dumps(obj, default=str).encode("utf-8"))

        if encoded_size(payload) <= max_total_bytes:
            return payload

        def clip(value: Any, limit: int) -> Any:
            if isinstance(value, str):
                if len(value) <= limit:
                    return value
                return value[:limit] + f"\n... [truncated {len(value) - limit} chars for RPC]"
            if isinstance(value, list):
                return [clip(item, limit) for item in value]
            if isinstance(value, dict):
                return {k: clip(v, limit) for k, v in value.items()}
            return value

        compact = clip(payload, 32_768)
        compact.pop("events", None)
        compact["rpc_truncated"] = True
        if encoded_size(compact) <= max_total_bytes:
            return compact

        # Pass 3: tighten string cap and strip bulky per-event text bodies & repair archives.
        compact = clip(compact, 4_096)
        bulky_keys = {"prompt", "response", "stdout", "stderr", "diff", "trace", "receipt"}
        for bucket_key in ("collaboration_events",):
            rows = compact.get(bucket_key)
            if isinstance(rows, list):
                compact[bucket_key] = [
                    {k: v for k, v in item.items() if k not in bulky_keys}
                    if isinstance(item, dict)
                    else item
                    for item in rows
                ]
        if isinstance(compact.get("supertrace"), dict):
            compact["supertrace"] = {
                k: v
                for k, v in compact["supertrace"].items()
                if k not in {"collaboration_events", "events"}
            }
        compact["rpc_truncated"] = True
        if encoded_size(compact) <= max_total_bytes:
            return compact

        # Pass 4: compact stages (strip duplicate quorum receipts and raw_output blobs).
        def compact_stage(st: dict[str, Any]) -> dict[str, Any]:
            out = {
                k: v
                for k, v in st.items()
                if k not in {"artifact", "proposals", "source_files", "approved_files"}
            }
            rounds = out.get("rounds")
            if isinstance(rounds, list):
                slim_rounds = []
                for rnd in rounds:
                    if not isinstance(rnd, dict):
                        continue
                    r_copy = {k: v for k, v in rnd.items() if k not in {"quorum", "plan"}}
                    ballots = r_copy.get("ballots")
                    if isinstance(ballots, list):
                        r_copy["ballots"] = [
                            {k: v for k, v in b.items() if k != "raw_output"}
                            if isinstance(b, dict)
                            else b
                            for b in ballots
                        ]
                    slim_rounds.append(r_copy)
                out["rounds"] = slim_rounds
            return out

        stages_summary = [
            compact_stage(st) for st in (compact.get("stages") or []) if isinstance(st, dict)
        ]
        minimal: dict[str, Any] = {
            "run_id": compact.get("run_id", ""),
            "status": compact.get("status", ""),
            "reason": str(compact.get("reason") or "")[:4096],
            "task": str(compact.get("task") or "")[:4096],
            "execution_target": compact.get("execution_target", "local"),
            "stage": compact.get("stage", ""),
            "round": compact.get("round", 0),
            "applied": bool(compact.get("applied")),
            "applied_paths": compact.get("applied_paths") or [],
            "apply_pending": bool(compact.get("apply_pending")),
            "can_apply": bool(compact.get("can_apply")),
            "verified": bool(compact.get("verified")),
            "reviewed": bool(compact.get("reviewed")),
            "release_ready": bool(compact.get("release_ready")),
            "evidence_stale": bool(compact.get("evidence_stale")),
            "candidate_digest": compact.get("candidate_digest", ""),
            "agents": compact.get("agents") or {},
            "stages": clip(stages_summary, 2_048),
            "collaboration_events": (compact.get("collaboration_events") or [])[-200:],
            "state_path": compact.get("state_path", ""),
            "rpc_truncated": True,
        }
        if encoded_size(minimal) <= max_total_bytes:
            return minimal

        # Pass 5: drop bulky round payloads and trim event list further if still over ceiling.
        minimal["stages"] = [
            {
                "id": st.get("id", ""),
                "kind": st.get("kind", ""),
                "phase": st.get("phase", ""),
                "status": st.get("status", ""),
                "resolution": st.get("resolution", ""),
                "reason": str(st.get("reason") or "")[:512],
                "candidate_digest": st.get("candidate_digest", ""),
            }
            for st in stages_summary
        ]
        minimal["collaboration_events"] = [
            {
                k: v
                for k, v in ev.items()
                if k in {"time", "stage", "round", "member", "action", "verdict", "vote"}
            }
            for ev in (minimal.get("collaboration_events") or [])[-50:]
            if isinstance(ev, dict)
        ]
        if encoded_size(minimal) <= max_total_bytes:
            return minimal

        # Pass 6: absolute hard ceiling guaranteed well under Swift's 16 MiB frame limit.
        bare = {
            "run_id": str(payload.get("run_id") or "")[:140],
            "status": str(payload.get("status") or "")[:64],
            "reason": str(payload.get("reason") or "")[:1024],
            "applied": bool(payload.get("applied")),
            "applied_paths": list(payload.get("applied_paths") or [])[:500],
            "apply_pending": bool(payload.get("apply_pending")),
            "apply_warning": str(payload.get("apply_warning") or "")[:1024],
            "concurrent_archived_edits": list(payload.get("concurrent_archived_edits") or [])[:50],
            "pre_apply_backups": list(payload.get("pre_apply_backups") or [])[:50],
            "can_apply": bool(payload.get("can_apply")),
            "verified": bool(payload.get("verified")),
            "reviewed": bool(payload.get("reviewed")),
            "candidate_digest": str(payload.get("candidate_digest") or "")[:128],
            "state_path": str(payload.get("state_path") or "")[:1024],
            "rpc_truncated": True,
        }
        return bare

    def workflow_delete(self, params: dict[str, Any]) -> dict[str, Any]:
        """Delete a stored workflow run, cleaning up any leftover build worktrees."""
        project_id = str(params.get("project") or "").strip()
        run_id = str(params.get("run_id") or "").strip()
        if not project_id or not run_id:
            raise ValueError("project and run_id are required")
        safe_id = "".join(c for c in run_id if c.isalnum() or c in "-_")[:80]
        if safe_id != run_id or not safe_id.startswith("wfr-"):
            raise ValueError("Only Quorum workflow runs (wfr-…) can be deleted here")
        with self._attempt_lock:
            if safe_id in self._active_cancels:
                raise ValueError("This workflow is still running; cancel it before deleting")
        root = Path(self.service.project(project_id)).resolve()
        repo_id = _repo_storage_key(root)
        # A terminal workflow can share this state without being in _active_cancels.
        lease = Lease(project_lease_path(self.service.root, root))
        try:
            return self._delete_workflow_locked(root, repo_id, safe_id)
        finally:
            lease.close()

    def _delete_workflow_locked(self, root: Path, repo_id: str, safe_id: str) -> dict[str, Any]:
        run_dir = self.state_root / repo_id / safe_id
        if (
            not run_dir.is_dir()
            or run_dir.resolve() != run_dir
            or not load_workflow_run(root, safe_id, state_root=self.state_root)
        ):
            raise ValueError(f"Workflow run not found: {safe_id}")
        # Remove any registered git worktrees left behind by an interrupted build stage.
        from superqode.quorum.workflow import _remove_build_worktree

        worktree_paths: list[Path] = []
        worktrees_dir = run_dir / "worktrees"
        if worktrees_dir.is_symlink():
            raise ValueError("Unexpected worktree location")
        if worktrees_dir.is_dir():
            worktree_paths.extend(p for p in worktrees_dir.iterdir() if p.is_dir())
        state_file = run_dir / "state.json"
        if state_file.is_file():
            try:
                prior = json.loads(state_file.read_text(encoding="utf-8"))
            except Exception:
                prior = {}
            for stage in prior.get("stages") or []:
                recorded = str(stage.get("worktree") or "")
                if recorded:
                    worktree_paths.append(Path(recorded))
                stage_id = str(stage.get("id") or "")
                if stage_id:
                    worktree_paths.append(worktrees_dir / stage_id)
        for worktree in worktree_paths:
            if worktree.is_symlink() or worktree.resolve().parent != worktrees_dir.resolve():
                continue
            if worktree.is_dir():
                try:
                    _remove_build_worktree(root, worktree)
                except Exception:
                    shutil.rmtree(worktree, ignore_errors=True)
        # Preserve any legacy pre-apply backup archive stored inside `run_dir` BEFORE
        # deleting `run_dir` so deleting a workflow run never destroys displaced original
        # inodes or human open-FD edits.
        legacy_archive = run_dir / "applied_originals"
        preserved_archive_path = ""
        if legacy_archive.exists() and not legacy_archive.is_symlink():
            external_archives_root = self.state_root / repo_id / "applied_originals"
            external_archives_root.mkdir(parents=True, exist_ok=True, mode=0o700)
            target_archive = external_archives_root / safe_id
            if target_archive.exists():
                target_archive = external_archives_root / f"{safe_id}-{secrets.token_hex(4)}"
            os.rename(legacy_archive, target_archive)
            preserved_archive_path = str(target_archive)
        shutil.rmtree(run_dir)
        result: dict[str, Any] = {"deleted": True, "run_id": safe_id}
        if preserved_archive_path:
            result["preserved_archive"] = preserved_archive_path
        return result

    def workflow_cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.workflow import request_workflow_stop

        project_path = self.service.project(params["project"])
        run_id = str(params.get("run_id") or "").strip()
        signalled = False
        with self._attempt_lock:
            ev = self._active_cancels.get(run_id)
            if ev is not None:
                if self._workflow_projects.get(run_id) != params["project"]:
                    raise ValueError("Workflow not found in this project.")
                ev.set()
                signalled = True
        try:
            res = request_workflow_stop(project_path, run_id, state_root=self.state_root)
            if signalled and not res.get("cancelled"):
                return {"cancelled": True, "run_id": run_id, "early": True}
            return res
        except ValueError:
            if signalled:
                root = Path(project_path).resolve()
                prior = load_workflow_run(root, run_id, state_root=self.state_root)
                attempt = (int(prior.get("resume_count") or 0) + 1) if prior else 0
                run_dir = self.state_root / _repo_storage_key(root) / run_id
                try:
                    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                    (run_dir / f".stop-{attempt}").touch(mode=0o600, exist_ok=True)
                except OSError:
                    pass
                return {"cancelled": True, "run_id": run_id, "early": True}
            raise

    def handle(self, action: str, params: dict[str, Any]) -> Any:
        from superqode.quorum.privacy import policy, public_summary, resolve_id, require_execution

        if action in {"superagentos.status", "superagentos.machines"}:
            from superqode.sandbox.superagentos import SuperagentOSBackend

            return SuperagentOSBackend(timeout=5).discover()
        if action == "superagentos.start":
            from superqode.sandbox.superagentos import SuperagentOSBackend, identifier

            machine_id = identifier(str(params.get("machine") or ""))
            backend = SuperagentOSBackend(timeout=120)
            backend.start(machine_id)
            return backend.discover()
        if action == "superagentos.agent_check":
            from superqode.quorum.superagentos import probe_guest_agents

            machine_id = str(params.get("machine") or "")
            members = params.get("members")
            return probe_guest_agents(
                machine_id,
                [str(m) for m in members] if isinstance(members, list) else None,
            )
        if action == "superagentos.install_missing":
            from superqode.quorum.superagentos import install_missing_agent

            if params.get("confirmed") is not True:
                raise ValueError("Confirm the VM agent installation first.")
            require_execution(self.service.project(params["project"]), self.state_root)
            return install_missing_agent(
                str(params.get("machine") or ""), str(params.get("member") or "")
            )
        if action == "privacy":
            return policy(
                self.service.project(params["project"]),
                self.state_root,
                change=params.get("network"),
            )
        if action == "workflow.summary":
            return public_summary(self.workflow_status(params))
        if action.startswith("workflow.") and params.get("run_id") and params.get("project"):
            params = dict(
                params, run_id=resolve_id(self.service.project(params["project"]), params["run_id"])
            )
        if action in {"review", "workflow.run", "workflow.resume"} and params.get("project"):
            require_execution(self.service.project(params["project"]), self.state_root)
        if action == "local_engines":
            from superqode.quorum.local_reviewer import discover_local_engines

            return discover_local_engines()
        if action == "clear_local":
            role = str(params.get("role") or "all").strip().lower()
            member_id = str(params.get("id") or "").strip() or None
            if role in {"reviewer", "all"}:
                from superqode.quorum.local_reviewer import clear_qualified

                clear_qualified(member_id)
            if role in {"builder", "writer", "all"}:
                from superqode.quorum.local_writer import clear_qualified as clear_writer

                clear_writer(member_id)
            from superqode.quorum.local_reviewer import discover_local_engines

            return discover_local_engines()
        if action == "qualify_local":
            if not params.get("project"):
                raise ValueError("Choose a project before qualifying a local model seat.")
            require_execution(self.service.project(params["project"]), self.state_root)
            engine = str(params.get("engine") or "ollama")
            model = str(params.get("model") or "").strip()
            role = str(params.get("role") or "reviewer").strip().lower()
            if not model:
                raise ValueError("Select a local model first.")
            if role in {"builder", "writer"}:
                from superqode.quorum.local_writer import qualify as qualify_writer

                return qualify_writer(model, engine=engine)
            from superqode.quorum.local_reviewer import qualify

            return qualify(model, engine=engine)
        if action == "workflow.apply":
            applied = apply_workflow(
                self.service.project(params["project"]),
                params["run_id"],
                params["candidate_digest"],
                state_root=self.state_root,
                lease_root=self.service.root,
            )
            return self._compact_workflow_rpc(applied)
        if action == "workflow.form":
            from superqode.quorum.formation import form_team

            attempted = 0

            def reserve(number):
                nonlocal attempted
                attempted = number

            try:
                return form_team(
                    Path(self.service.project(params["project"])),
                    params.get("task", ""),
                    params.get("phases", []),
                    params.get("allowed", []),
                    planner=params.get("planner", ""),
                    state_root=self.state_root if params.get("planner") else None,
                    max_calls=int(params.get("max_calls", 24)),
                    checks_only=params.get("checks_only") is True,
                    before_call=reserve,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                if params.get("report_usage") is True:
                    return {"formation_error": str(exc), "planner_calls": attempted}
                raise
        if action == "workflow.preview":
            return self.workflow_preview(params)
        if action == "workflow.run":
            return self.workflow_run(params)
        if action == "workflow.resume":
            return self.workflow_resume(params)
        if action == "workflow.list":
            return self.workflow_list(params)
        if action == "workflow.status":
            return self.workflow_status(params)
        if action == "workflow.cancel":
            return self.workflow_cancel(params)
        if action == "workflow.delete":
            return self.workflow_delete(params)
        if action == "routes":
            return self.routes(params)
        if action == "preview":
            return self.preview(params)
        if action == "review":
            return self.review(params)
        if action == "cancel":
            return self.cancel(params)
        if action == "status":
            return self.status(params)
        if action == "list":
            return self.list_receipts(params)
        if action == "delete":
            return self.delete_receipt(params)
        if action == "factory.inspect":
            return self.factory_inspect(params)
        if action == "factory.import":
            return self.factory_import(params)
        if action == "factory.preview":
            return self.factory_preview(params)
        if action == "factory.save":
            return self.factory_save(params)
        raise ValueError(f"Unknown quorum action: {action}")
