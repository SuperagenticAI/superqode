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

    def routes(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = params.get("seats") or PRIMARY_QUORUM_SEATS
        seats = []
        for seat in requested:
            rv = verify_subscription_route(str(seat))
            seats.append(
                {
                    "id": rv.member_id,
                    "available": rv.available,
                    "verified": rv.verified,
                    "status": rv.status,
                    "binary_path": rv.binary_path,
                    "stripped_env_vars": list(rv.stripped_env_vars),
                    "reason": rv.reason,
                    "read_only_enforced": rv.read_only_enforced,
                }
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
        timeout_s = min(max(int(params.get("timeout_s") or 180), 10), 600)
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

    def factory_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.factory_preset import preview_factory_preset

        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before previewing Save as Factory")
        root = Path(self.service.project(project_id)).resolve()
        return preview_factory_preset(
            root,
            name=str(params.get("name") or root.name or "quorum-superagent"),
            builder=str(params.get("builder") or "antigravity"),
            reviewers=params.get("reviewers") or ["codex"],
            phases=params.get("phases") or ["plan", "build", "qa", "release"],
            auto_repair=bool(params.get("auto_repair", True)),
            max_iterations=int(params.get("max_iterations") or 2),
        )

    def factory_save(self, params: dict[str, Any]) -> dict[str, Any]:
        from superqode.quorum.factory_preset import save_factory_preset

        project_id = str(params.get("project") or "").strip()
        if not project_id:
            raise ValueError("Choose a project before saving Factory preset")
        root = Path(self.service.project(project_id)).resolve()
        return save_factory_preset(
            root,
            name=str(params.get("name") or root.name or "quorum-superagent"),
            builder=str(params.get("builder") or "antigravity"),
            reviewers=params.get("reviewers") or ["codex"],
            phases=params.get("phases") or ["plan", "build", "qa", "release"],
            auto_repair=bool(params.get("auto_repair", True)),
            max_iterations=int(params.get("max_iterations") or 2),
            confirmed=bool(params.get("confirmed", False)),
            overwrite_custom=bool(params.get("overwrite_custom", False)),
        )

    def _workflow_config(self, root: Path, params: dict[str, Any]) -> WorkflowConfig:
        raw = params.get("config") or params.get("workflow")
        if isinstance(raw, dict):
            return workflow_config_from_dict(raw)
        config_path = str(params.get("config_path") or "").strip()
        if config_path:
            candidate = (root / config_path).resolve()
            if root.resolve() not in candidate.parents and candidate != root.resolve():
                raise ValueError("Workflow config path must stay inside the selected project")
            if not candidate.is_file():
                raise ValueError(f"Workflow config not found: {config_path}")
            return load_workflow_config(candidate)
        reviewers = params.get("reviewers") or ["antigravity"]
        if isinstance(reviewers, str):
            reviewers = [r.strip() for r in reviewers.split(",") if r.strip()]
        phases = params.get("phases") or ["plan", "build", "verify"]
        if isinstance(phases, str):
            phases = [p.strip() for p in phases.split(",") if p.strip()]
        return default_workflow_config(
            builder=str(params.get("builder") or "codex"),
            reviewers=reviewers,
            phases=phases,
            policy=str(params.get("policy") or "severity-gated"),
            max_rounds=int(params.get("max_rounds") or 3),
            on_exhaustion=str(params.get("on_exhaustion") or "pause"),
            chair=str(params.get("chair") or ""),
            max_provider_calls=int(params.get("max_provider_calls") or 24),
            max_wall_seconds=int(params.get("max_wall_seconds") or 1800),
            timeout_s=int(params.get("timeout_s") or 180),
            base_ref=str(params.get("base_ref") or "HEAD"),
            mode=str(params.get("mode") or "independent_parallel"),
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
        try:
            state = run_workflow(
                root,
                cfg,
                task,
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
            return state
        finally:
            with self._attempt_lock:
                self._active_cancels.pop(run_id, None)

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
        try:
            state = run_workflow(
                root,
                cfg,
                task,
                state_root=self.state_root,
                cancel_event=cancel_ev,
                run_id=run_id,
                resume=True,
                lease_root=self.service.root,
            )
            state["state_path"] = str(
                self.state_root / _repo_storage_key(root) / run_id / "state.json"
            )
            return state
        finally:
            with self._attempt_lock:
                self._active_cancels.pop(run_id, None)

    def workflow_list(self, params: dict[str, Any]) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        if not project_id:
            return {"items": []}
        root = Path(self.service.project(project_id)).resolve()
        limit = min(max(int(params.get("limit") or 20), 1), 50)
        return {"items": list_workflow_runs(root, state_root=self.state_root, limit=limit)}

    def workflow_status(self, params: dict[str, Any]) -> dict[str, Any]:
        project_id = str(params.get("project") or "").strip()
        run_id = str(params.get("run_id") or "").strip()
        if not project_id or not run_id:
            raise ValueError("project and run_id are required")
        root = Path(self.service.project(project_id)).resolve()
        data = load_workflow_run(root, run_id, state_root=self.state_root)
        if data is None:
            raise ValueError(f"Workflow run not found: {run_id}")
        return data

    def workflow_cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.cancel(params)

    def handle(self, action: str, params: dict[str, Any]) -> Any:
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
        if action == "routes":
            return self.routes(params)
        if action == "preview":
            return self.preview(params)
        if action == "review":
            return self.review(params)
        if action == "cancel":
            return self.cancel(params)
        if action == "list":
            return self.list_receipts(params)
        if action == "factory.preview":
            return self.factory_preview(params)
        if action == "factory.save":
            return self.factory_save(params)
        raise ValueError(f"Unknown quorum action: {action}")
