"""Thin native-CLI Quorum engine with immutable snapshots, external receipts, and strict evaluation."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import stat
import subprocess
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from superqode.gauge.runners import VerificationRun, VerifyConfig, run_verification_suite

from .adapters import (
    Invoker,
    IsolationViolationError,
    UnverifiedRouteError,
    has_model_diversity,
    invoke_native_cli,
    snapshot_directory_digest,
)
from .ballot import (
    Ballot,
    QuorumDecision,
    canonical_member_id,
    evaluate_quorum,
    parse_ballot_from_text,
    validate_panel,
)
from .spec import QuorumSpec

RECEIPT_FORMAT_VERSION = "superqode.quorum-receipt/1"
DEFAULT_MAX_PROMPT_CHARS = 80_000
MAX_FILE_BYTES = 512 * 1024

_SECRET_BASENAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".env.production",
        ".env.development",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
        "secrets.json",
    }
)
_SECRET_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx", ".keystore"})


def _is_secret_path(rel_path: str) -> bool:
    p = Path(rel_path)
    name = p.name.lower()
    if name in _SECRET_BASENAMES or name.startswith(".env."):
        return True
    if p.suffix.lower() in _SECRET_SUFFIXES:
        return True
    return False


def _repo_storage_key(root: Path) -> str:
    """Stable external storage key derived from canonical Git common dir or resolved path."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            common = Path(proc.stdout.strip())
            if not common.is_absolute():
                common = (root / common).resolve()
            else:
                common = common.resolve()
            return "repo_" + hashlib.sha256(str(common).encode("utf-8")).hexdigest()[:16]
    except Exception:
        pass
    return "dir_" + hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:16]


from contextvars import ContextVar

host_quorum_root = ContextVar("host_quorum_root", default=None)


def default_quorum_state_root() -> Path:
    if host_quorum_root.get() is not None:
        return host_quorum_root.get()
    env_root = (
        os.environ.get("SUPERQODE_STATE_ROOT", "").strip()
        or os.environ.get("SUPERQODE_STATE_DIR", "").strip()
    )
    if env_root:
        return Path(env_root).expanduser().resolve() / "quorum"
    import sys

    if sys.platform == "darwin":
        return (Path.home() / "Library/Application Support/SuperQode/quorum").resolve()
    return (Path.home() / ".superqode" / "quorum").resolve()


@dataclass
class CandidateSnapshot:
    base_ref: str
    head_sha: str
    manifest_digest: str
    included_paths: list[str]
    excluded_paths: list[dict[str, str]]
    diff_text: str
    total_chars: int
    coverage_complete: bool
    missing_paths: list[str] = field(default_factory=list)
    snapshot_dir: Path | None = None
    stale_during_capture: bool = False


@dataclass
class QuorumRunResult:
    run_id: str
    run_dir: Path
    members: list[str]
    model_diverse: bool
    rounds_executed: int
    ballots_by_round: list[list[Ballot]] = field(default_factory=list)
    decision: QuorumDecision | None = None
    verification: VerificationRun | None = None
    receipt: dict[str, Any] = field(default_factory=dict)
    candidate_manifest_digest: str = ""
    coverage_complete: bool = True
    stale: bool = False

    @property
    def advisory_summary(self) -> dict[str, Any]:
        dec = self.decision
        return {
            "run_id": self.run_id,
            "receipt_path": str(self.run_dir / "receipt.json"),
            "candidate_manifest_digest": self.candidate_manifest_digest,
            "members": self.members,
            "policy": dec.policy if dec else "severity-gated",
            "approval_ratio": dec.approval_ratio if dec else 0.0,
            "consensus_reached": dec.consensus_reached if dec else False,
            "verdict": dec.verdict if dec else "PAUSED",
            "blocking_issues": dec.blocking_count if dec else 0,
            "rounds": self.rounds_executed,
            "coverage_complete": self.coverage_complete,
            "stale": self.stale,
            "calibrated": False,
        }


def _git_head_sha(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


def _parse_porcelain_z(root: Path) -> list[tuple[str, str, str]]:
    """Return list of (status_xy, rel_path, orig_path) from `git status --porcelain -z`."""
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "-z", "-uall"],
            cwd=str(root),
            capture_output=True,
            timeout=15,
        )
    except Exception:
        return []
    if proc.returncode != 0 or not proc.stdout:
        return []
    raw_items = proc.stdout.decode("utf-8", errors="replace").split("\x00")
    entries: list[tuple[str, str, str]] = []
    idx = 0
    while idx < len(raw_items):
        item = raw_items[idx]
        idx += 1
        if len(item) < 4:
            continue
        xy = item[:2]
        path = item[3:]
        orig = ""
        if ("R" in xy or "C" in xy) and idx < len(raw_items):
            orig = raw_items[idx]
            idx += 1
        entries.append((xy, path, orig))
    return entries


def _committed_and_working_paths(root: Path, base_ref: str) -> tuple[list[str], list[str]]:
    """Return ``(tracked_changed_paths, untracked_paths)`` relative to ``base_ref``."""
    # Validate base_ref explicitly when repo has commits.
    head_sha = _git_head_sha(root)
    if head_sha and base_ref != "HEAD":
        chk = subprocess.run(
            ["git", "rev-parse", "--verify", f"{base_ref}^{{commit}}"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if chk.returncode != 0:
            raise ValueError(f"Invalid base_ref {base_ref!r}: {chk.stderr.strip()}")

    tracked: list[str] = []
    seen_tracked: set[str] = set()
    if head_sha:
        try:
            proc = subprocess.run(
                ["git", "diff", "--name-only", "-z", base_ref],
                cwd=str(root),
                capture_output=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout:
                for p in proc.stdout.decode("utf-8", errors="replace").split("\x00"):
                    if p and p not in seen_tracked:
                        seen_tracked.add(p)
                        tracked.append(p)
        except Exception:
            pass

    untracked: list[str] = []
    seen_untracked: set[str] = set()
    for xy, rel_path, _orig in _parse_porcelain_z(root):
        if xy == "??":
            if rel_path not in seen_untracked:
                seen_untracked.add(rel_path)
                untracked.append(rel_path)
        elif rel_path not in seen_tracked:
            seen_tracked.add(rel_path)
            tracked.append(rel_path)
    return tracked, untracked


def _hash_authorized_paths(root: Path, paths: Sequence[str]) -> dict[str, str]:
    """Hash authorized file contents (or symlink target strings, never following symlinks)."""
    hashes: dict[str, str] = {}
    root_resolved = root.resolve()
    for rel_path in paths:
        raw_path = root_resolved / rel_path
        if raw_path.is_symlink():
            try:
                hashes[rel_path] = "symlink:" + os.readlink(raw_path)
            except OSError:
                hashes[rel_path] = "symlink:unreadable"
            continue
        if raw_path.is_file():
            try:
                hashes[rel_path] = hashlib.sha256(raw_path.read_bytes()).hexdigest()
            except OSError:
                hashes[rel_path] = "unreadable"
        else:
            hashes[rel_path] = "deleted"
    return hashes


def capture_git_diff(
    root: Path,
    base_ref: str = "HEAD",
    *,
    allowed_paths: Sequence[str] | None = None,
) -> str:
    """Capture tracked diff against ``base_ref`` plus authorized untracked text files.

    Strictly filters out secrets (``.env``, ``*.pem``, ``*.key``, etc.), ``.superqode/``
    internal state, symlinks (never dereferenced), and paths outside ``allowed_paths``.
    """
    tracked_all, untracked_all = _committed_and_working_paths(root, base_ref)
    allowed_set = (
        {str(p).strip() for p in allowed_paths if str(p).strip()}
        if allowed_paths is not None
        else None
    )

    tracked_paths: list[str] = []
    untracked_paths: list[str] = []
    for rel_path in tracked_all:
        if rel_path.startswith(".superqode/") or _is_secret_path(rel_path):
            continue
        if allowed_set is not None and rel_path not in allowed_set:
            continue
        tracked_paths.append(rel_path)
    for rel_path in untracked_all:
        if rel_path.startswith(".superqode/") or _is_secret_path(rel_path):
            continue
        if allowed_set is not None and rel_path not in allowed_set:
            continue
        untracked_paths.append(rel_path)

    parts: list[str] = []
    if tracked_paths:
        try:
            proc = subprocess.run(
                ["git", "diff", base_ref, "--", *tracked_paths],
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                parts.append(proc.stdout.rstrip())
            else:
                staged = subprocess.run(
                    ["git", "diff", "--cached", "--", *tracked_paths],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if staged.returncode == 0 and staged.stdout.strip():
                    parts.append(staged.stdout.rstrip())
        except Exception:
            pass

    root_resolved = root.resolve()
    for rel_path in untracked_paths:
        raw_path = root_resolved / rel_path
        # Never follow symlinks when capturing diff contents (prevents .env alias leaks).
        if raw_path.is_symlink():
            try:
                target_str = os.readlink(raw_path)
            except OSError:
                target_str = "<unreadable>"
            parts.append(
                f"diff --git a/{rel_path} b/{rel_path}\nnew symlink -> {target_str} (target not dereferenced)"
            )
            continue
        fpath = raw_path.resolve()
        try:
            fpath.relative_to(root_resolved)
        except ValueError:
            continue
        if not fpath.is_file():
            continue
        try:
            raw = fpath.read_bytes()
        except OSError:
            continue
        if len(raw) > MAX_FILE_BYTES:
            digest = hashlib.sha256(raw).hexdigest()[:16]
            parts.append(
                f"diff --git a/{rel_path} b/{rel_path}\nnew file (>512KB: {len(raw)} bytes, sha256:{digest})"
            )
            continue
        if b"\x00" in raw[:4096]:
            digest = hashlib.sha256(raw).hexdigest()[:16]
            parts.append(
                f"diff --git a/{rel_path} b/{rel_path}\nnew binary file ({len(raw)} bytes, sha256:{digest})"
            )
            continue
        text = raw.decode("utf-8", errors="replace")
        added_lines = "\n".join(f"+{line}" for line in text.splitlines())
        parts.append(
            f"diff --git a/{rel_path} b/{rel_path}\n--- /dev/null\n+++ b/{rel_path}\n@@ -0,0 +1,{max(1, len(text.splitlines()))} @@\n{added_lines}"
        )
    return "\n\n".join(parts)


def capture_candidate_snapshot(
    root: Path,
    *,
    run_dir: Path,
    base_ref: str = "HEAD",
    diff_text: str | None = None,
    selected_paths: Sequence[str] | None = None,
    max_prompt_chars: int = DEFAULT_MAX_PROMPT_CHARS,
) -> CandidateSnapshot:
    """Capture an immutable candidate manifest and isolated read-only snapshot directory."""
    root_resolved = root.resolve()
    head_sha = _git_head_sha(root_resolved)
    tracked_all, untracked_all = _committed_and_working_paths(root_resolved, base_ref)
    all_candidate_paths = list(dict.fromkeys([*tracked_all, *untracked_all]))
    selected_set = {str(p).strip() for p in (selected_paths or ()) if str(p).strip()}

    included_paths: list[str] = []
    excluded_paths: list[dict[str, str]] = []
    file_hashes_before: dict[str, str] = {}

    snap_dir = run_dir / "snapshot"
    if snap_dir.exists():
        shutil.rmtree(snap_dir, ignore_errors=True)
    snap_dir.mkdir(parents=True, exist_ok=True)

    for rel_path in all_candidate_paths:
        if rel_path.startswith(".superqode/"):
            excluded_paths.append({"path": rel_path, "reason": "internal_superqode_state"})
            continue
        if _is_secret_path(rel_path):
            excluded_paths.append({"path": rel_path, "reason": "secret_filtered"})
            continue
        if selected_set and rel_path not in selected_set:
            excluded_paths.append({"path": rel_path, "reason": "outside_selected_scope"})
            continue
        raw_src = root_resolved / rel_path
        # Never dereference symlinks: exclude symlinks pointing to secrets or outside the repo,
        # and never copy target file contents into the snapshot.
        if raw_src.is_symlink():
            try:
                target_str = os.readlink(raw_src)
                resolved_target = raw_src.resolve()
                resolved_target.relative_to(root_resolved)
                target_rel = resolved_target.relative_to(root_resolved).as_posix()
            except (OSError, ValueError):
                excluded_paths.append({"path": rel_path, "reason": "symlink_escape"})
                continue
            if _is_secret_path(target_rel) or _is_secret_path(target_str):
                excluded_paths.append({"path": rel_path, "reason": "secret_symlink"})
                continue
            included_paths.append(rel_path)
            file_hashes_before[rel_path] = "symlink:" + target_str
            continue

        src = raw_src.resolve()
        try:
            src.relative_to(root_resolved)
        except ValueError:
            excluded_paths.append({"path": rel_path, "reason": "symlink_escape"})
            continue
        included_paths.append(rel_path)
        if src.is_file():
            try:
                data = src.read_bytes()
                file_hashes_before[rel_path] = hashlib.sha256(data).hexdigest()
                dst = snap_dir / rel_path
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
                os.chmod(dst, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            except OSError:
                file_hashes_before[rel_path] = "unreadable"
        else:
            file_hashes_before[rel_path] = "deleted"

    captured_diff = (
        diff_text
        if diff_text is not None
        else capture_git_diff(root_resolved, base_ref, allowed_paths=included_paths)
    )

    # Verify source did not mutate concurrently during capture.
    after_hashes = _hash_authorized_paths(root_resolved, included_paths)
    stale_during_capture = after_hashes != file_hashes_before

    coverage_complete = len(captured_diff) <= max_prompt_chars
    missing_paths: list[str] = []
    if not coverage_complete:
        missing_paths = list(included_paths) if included_paths else ["<truncated_diff>"]

    manifest_payload = json.dumps(
        {
            "base_ref": base_ref,
            "head_sha": head_sha,
            "included_paths": sorted(included_paths),
            "file_hashes": dict(sorted(file_hashes_before.items())),
            "diff_sha256": hashlib.sha256(captured_diff.encode("utf-8")).hexdigest(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    manifest_digest = "sha256:" + hashlib.sha256(manifest_payload.encode("utf-8")).hexdigest()

    return CandidateSnapshot(
        base_ref=base_ref,
        head_sha=head_sha,
        manifest_digest=manifest_digest,
        included_paths=sorted(included_paths),
        excluded_paths=excluded_paths,
        diff_text=captured_diff,
        total_chars=len(captured_diff),
        coverage_complete=coverage_complete,
        missing_paths=missing_paths,
        snapshot_dir=snap_dir,
        stale_during_capture=stale_during_capture,
    )


def _build_review_prompt(
    *,
    diff_text: str,
    lens: str,
    round_num: int,
    phase: str = "build",
    anonymized_peer_notes: str = "",
    assignment: str = "",
) -> str:
    from .rubric import get_phase_rubric

    rubric = get_phase_rubric(phase)
    criteria = json.dumps({item.id: "MET|CONCERN|BLOCKER|PENDING" for item in rubric})
    instructions = "\n".join(f"{item.id}: {item.description}" for item in rubric)
    peer_block = ""
    if anonymized_peer_notes:
        peer_block = (
            "\n\nANONYMIZED PEER BALLOTS FROM PREVIOUS ROUND (evaluate critically; "
            "do NOT conform if you disagree with evidence):\n"
            f"{anonymized_peer_notes}\n"
        )
    return (
        f"You are an independent QA & code reviewer in Phase '{phase}', Round {round_num} of a cross-model Quorum.\n"
        f"Your dedicated review lens: {lens}.\n"
        f"Choose one label per criterion. Use PENDING for insufficient evidence.\n{instructions}\n"
        "Report every reproducible bug as kind bug, even at low severity, and REQUEST_CHANGES. "
        "Give a failing example with expected and observed behavior. Put optional polish only in proposed_edits.\n"
        "Do NOT modify any files. Respond ONLY with a single JSON object matching this exact schema:\n"
        "{\n"
        '  "verdict": "APPROVE" | "REQUEST_CHANGES" | "REJECT",\n'
        '  "blocking_issues": [{"kind": "bug|risk", "severity": "critical|high|medium|low", "location": "file:line", "rationale": "...", "criterion": "A1", "expected": "...", "observed": "...", "finding_id": "reuse prior ID or leave empty"}],\n'
        f'  "criteria": {criteria},\n'
        '  "proposed_edits": ["concrete fix or missing real test"],\n'
        '  "summary": "short crisp summary"\n'
        "}\n"
        f"{peer_block}\n"
        f"{assignment}\n"
        "CANDIDATE DIFF TO REVIEW:\n"
        f"```diff\n{diff_text}\n```\n"
    )


def _anonymize_ballots(ballots: list[Ballot]) -> str:
    lines: list[str] = []
    for idx, ballot in enumerate(ballots):
        if not ballot.is_valid:
            continue
        label = f"Reviewer {chr(65 + idx)}"
        issues = [
            f"  - [{i.severity.upper()}] {i.location}: {i.rationale}"
            for i in ballot.blocking_issues
        ]
        lines.append(f"{label} -> {ballot.verdict}: {ballot.summary}")
        lines.extend(issues)
    return "\n".join(lines)


def _new_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"qrm-{ts}-{secrets.token_hex(3)}"


def _build_receipt(
    result: QuorumRunResult,
    *,
    snapshot: CandidateSnapshot,
    spec: QuorumSpec,
    repo_id: str,
    phase: str,
    conversation_id: str,
    attempt_id: str,
) -> dict[str, Any]:
    policy_digest = (
        "sha256:"
        + hashlib.sha256(
            json.dumps(
                {
                    "members": result.members,
                    "policy": spec.policy,
                    "max_review_rounds": spec.max_review_rounds,
                    "phase": phase,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
    )

    findings: list[dict[str, Any]] = []
    seen_finding_ids: set[tuple[str, str]] = set()
    # Preserve all blocking findings across rounds alongside final-round findings.
    for round_idx, rnd in enumerate(result.ballots_by_round, start=1):
        is_final = round_idx == len(result.ballots_by_round)
        for ballot in rnd:
            for issue in ballot.blocking_issues:
                if not is_final and not issue.is_blocking():
                    continue
                key = (ballot.member_id, issue.finding_id)
                if key in seen_finding_ids:
                    continue
                seen_finding_ids.add(key)
                findings.append(
                    {
                        "finding_id": issue.finding_id,
                        "member_id": ballot.member_id,
                        "round": round_idx,
                        "severity": issue.severity,
                        "blocking": issue.is_blocking(),
                        "location": issue.location,
                        "rationale": issue.rationale,
                        "criterion": issue.criterion,
                        "expected": issue.expected,
                        "observed": issue.observed,
                    }
                )

    dec = result.decision
    from .rubric import (
        evaluate_panel_criteria,
        normalize_phase,
        rubric_digest as compute_rubric_digest,
    )

    norm_phase = normalize_phase(phase)
    r_digest = compute_rubric_digest(norm_phase)
    initial_ballots = (
        [b.to_dict() for b in result.ballots_by_round[0]] if result.ballots_by_round else []
    )
    revised_ballots = (
        [b.to_dict() for b in result.ballots_by_round[-1]]
        if len(result.ballots_by_round) > 1
        else []
    )
    panel_scoring: dict[str, Any] | None = None
    if len(result.members) >= 2 and result.ballots_by_round:
        final_round = result.ballots_by_round[-1]
        panel_scoring = evaluate_panel_criteria(
            final_round,
            phase=norm_phase,
            expected_members=result.members,
            strict_release=(norm_phase == "release"),
        ).to_dict()
    return {
        "format_version": RECEIPT_FORMAT_VERSION,
        "run_id": result.run_id,
        "attempt_id": attempt_id,
        "repo_id": repo_id,
        "conversation_id": conversation_id,
        "phase": norm_phase,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "base_ref": snapshot.base_ref,
        "head_sha": snapshot.head_sha,
        "candidate_manifest_digest": snapshot.manifest_digest,
        "policy_digest": policy_digest,
        "rubric_digest": r_digest,
        "members": result.members,
        "model_diverse": result.model_diverse,
        "rounds_executed": result.rounds_executed,
        "coverage": {
            "complete": snapshot.coverage_complete,
            "included_paths": snapshot.included_paths,
            "excluded_paths": snapshot.excluded_paths,
            "missing_paths": snapshot.missing_paths,
            "total_chars": snapshot.total_chars,
        },
        "stale": result.stale,
        "decision": {
            "consensus_reached": dec.consensus_reached,
            "verdict": dec.verdict,
            "policy": dec.policy,
            "approval_ratio": dec.approval_ratio,
            "blocking_count": dec.blocking_count,
            "execution_failed": dec.execution_failed,
            "missing_members": dec.missing_members,
            "failed_members": dec.failed_members,
            "advisory_notes": dec.advisory_notes,
            "reason": dec.reason,
        }
        if dec
        else None,
        "scoring": panel_scoring,
        "findings": findings,
        "initial_ballots": initial_ballots,
        "revised_ballots": revised_ballots,
        "ballots_by_round": [[b.to_dict() for b in rnd] for rnd in result.ballots_by_round],
        "verification_passed": result.verification.passed if result.verification else None,
        "record_path": (
            str(result.verification.record_path)
            if result.verification and result.verification.record_path
            else None
        ),
    }


def _persist_run(result: QuorumRunResult, diff_text: str) -> None:
    result.run_dir.mkdir(parents=True, exist_ok=True)
    (result.run_dir / "diff.patch").write_text(diff_text, encoding="utf-8")
    (result.run_dir / "receipt.json").write_text(
        json.dumps(result.receipt, indent=2),
        encoding="utf-8",
    )
    # Keep state.json in sync for CLI `sq quorum status` backward compatibility.
    payload = {
        **result.receipt,
        "ballots": result.receipt.get("ballots_by_round") or [],
    }
    (result.run_dir / "state.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def _emit_progress(progress: Any, payload: dict[str, Any]) -> None:
    """Best-effort live progress notification; never breaks a review on failure."""
    if progress is None:
        return
    try:
        progress(dict(payload))
    except Exception:
        pass


def _cleanup_snapshot(snap_dir: Path | None) -> None:
    if snap_dir is None or not snap_dir.exists():
        return
    for dirpath, _dirnames, filenames in os.walk(snap_dir):
        for fname in filenames:
            try:
                os.chmod(Path(dirpath) / fname, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
    shutil.rmtree(snap_dir, ignore_errors=True)


def run_quorum_review(
    root: str | Path,
    spec: QuorumSpec,
    *,
    diff_text: str | None = None,
    base_ref: str = "HEAD",
    builder: str | None = None,
    phase: str = "build",
    conversation_id: str = "",
    attempt_id: str = "",
    selected_paths: Sequence[str] | None = None,
    state_root: str | Path | None = None,
    max_prompt_chars: int = DEFAULT_MAX_PROMPT_CHARS,
    expected_manifest_digest: str = "",
    cancel_event: Any = None,
    invoker: Invoker = invoke_native_cli,
    serial_reviewers: bool = False,
    progress: Any = None,
    assignment: str = "",
) -> QuorumRunResult:
    """Run blind parallel Round 1 + optional anonymized peer Round 2 across native CLIs.

    - Validates panel (rejects empty, duplicates, self-review, invalid policy).
    - Persists receipts outside the Git repository under ``<state_root>/quorum/<repo_id>/<run_id>``.
    - Isolates each reviewer inside its own read-only snapshot directory verified for zero writes.
    - Fails closed on manifest mismatch, incomplete coverage, timeouts, non-zero exits, or malformed ballots.
    """
    canonical_members = validate_panel(spec.members, builder=builder, policy=spec.policy)
    # Enforce canonical local endpoint/model independence in standalone reviews too
    # (catches same-engine local-write-<x> vs local-<x> AND cross-engine same-port self-review).
    if any(m.startswith("local-") for m in [*canonical_members, str(builder or "")]):
        from .local_reviewer import (
            canonical_identities,
            known_identities_for,
            qualified_for as reviewer_for,
        )
        from .local_writer import qualified_for as writer_for

        def _local_keys(seat_id: str) -> set[str]:
            cid = canonical_member_id(seat_id)
            if not cid.startswith("local-"):
                return set()
            keys: set[str] = known_identities_for(cid)
            if cid.startswith("local-write-"):
                keys.add("digest:" + cid[len("local-write-") :])
                rec = writer_for(cid)
            else:
                keys.add("digest:" + cid[len("local-") :])
                rec = reviewer_for(cid)
            if rec:
                keys |= canonical_identities(rec)
            return keys

        builder_keys = _local_keys(str(builder or ""))
        seen_reviewer_keys: set[str] = set()
        for rev in canonical_members:
            rev_keys = _local_keys(rev)
            if not rev_keys:
                continue
            if builder_keys and (rev_keys & builder_keys):
                raise ValueError(
                    "Self-review is not allowed: builder and reviewer point to the same local model endpoint."
                )
            if rev_keys & seen_reviewer_keys:
                raise ValueError(
                    "Duplicate local model endpoint in Quorum panel. Choose distinct local models."
                )
            seen_reviewer_keys |= rev_keys
    if phase.strip().lower() == "release" and len(canonical_members) < 2:
        raise ValueError("Release requires at least two independent reviewers.")
    root_path = Path(root).resolve()
    repo_id = _repo_storage_key(root_path)
    base_state = Path(state_root).resolve() if state_root else default_quorum_state_root()
    from .privacy import require_execution

    require_execution(root_path, base_state)
    run_id = _new_run_id()
    run_dir = base_state / repo_id / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    effective_attempt = attempt_id or f"att_{secrets.token_hex(6)}"

    snapshot = capture_candidate_snapshot(
        root_path,
        run_dir=run_dir,
        base_ref=base_ref,
        diff_text=diff_text,
        selected_paths=selected_paths,
        max_prompt_chars=max_prompt_chars,
    )
    if expected_manifest_digest and snapshot.manifest_digest != expected_manifest_digest:
        _cleanup_snapshot(snapshot.snapshot_dir)
        shutil.rmtree(run_dir, ignore_errors=True)
        raise ValueError(
            "Repository scope changed after preview; refresh preview before running Quorum review."
        )
    _emit_progress(
        progress,
        {
            "step": "snapshot",
            "attempt_id": effective_attempt,
            "run_id": run_id,
            "files": len(snapshot.included_paths),
            "coverage_complete": snapshot.coverage_complete,
            "members": canonical_members,
        },
    )

    ballots_by_round: list[list[Ballot]] = []
    decision: QuorumDecision | None = None
    peer_notes = ""
    # Single reviewer never runs an implicit second round on the same unchanged candidate.
    effective_rounds = 1 if len(canonical_members) == 1 else max(1, spec.max_review_rounds)
    reviewer_dirs: list[Path] = []
    unresolved_blockers: list[Any] = []
    rejected = False

    try:
        if not snapshot.coverage_complete:
            decision = QuorumDecision(
                consensus_reached=False,
                verdict="PAUSED",
                policy=spec.policy,
                approval_ratio=0.0,
                blocking_count=0,
                reason=(
                    f"Incomplete candidate coverage ({snapshot.total_chars} chars exceeds "
                    f"{max_prompt_chars} char limit); narrow scope or chunk before reviewing."
                ),
                execution_failed=True,
            )
        else:
            for round_num in range(1, effective_rounds + 1):
                if cancel_event is not None and cancel_event.is_set():
                    decision = QuorumDecision(
                        consensus_reached=False,
                        verdict="PAUSED",
                        policy=spec.policy,
                        approval_ratio=0.0,
                        blocking_count=len(unresolved_blockers),
                        reason="Quorum review was cancelled.",
                        execution_failed=True,
                    )
                    break
                round_ballots: list[Ballot] = []
                _emit_progress(
                    progress,
                    {
                        "step": "round_start",
                        "attempt_id": effective_attempt,
                        "run_id": run_id,
                        "round": round_num,
                        "total_rounds": effective_rounds,
                        "members": canonical_members,
                        "ballots": [],
                    },
                )
                workers = 1 if serial_reviewers else max(1, len(canonical_members))

                def checked_review(member, prompt, folder, timeout):
                    # Serial reviewers may wait in the executor queue.
                    require_execution(root_path, base_state)
                    return invoker(member, prompt, folder, timeout)

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = {}
                    for idx, member in enumerate(canonical_members):
                        # Each reviewer gets its own isolated read-only snapshot directory.
                        member_cwd = run_dir / "reviewers" / f"r{round_num}_{member}"
                        if snapshot.snapshot_dir and snapshot.snapshot_dir.is_dir():
                            shutil.copytree(snapshot.snapshot_dir, member_cwd, dirs_exist_ok=True)
                        else:
                            member_cwd.mkdir(parents=True, exist_ok=True)
                        reviewer_dirs.append(member_cwd)
                        prompt = _build_review_prompt(
                            diff_text=snapshot.diff_text,
                            lens=spec.lens_for(member, idx),
                            round_num=round_num,
                            phase=phase,
                            assignment=assignment,
                            anonymized_peer_notes=peer_notes if round_num > 1 else "",
                        )
                        before_snap = snapshot_directory_digest(member_cwd)
                        futures[
                            pool.submit(checked_review, member, prompt, member_cwd, spec.timeout_s)
                        ] = (member, member_cwd, before_snap)

                    for future in as_completed(futures):
                        member, member_cwd, before_snap = futures[future]
                        try:
                            raw = future.result()
                            after_snap = snapshot_directory_digest(member_cwd)
                            if after_snap != before_snap:
                                raise IsolationViolationError(
                                    f"Reviewer {member!r} mutated isolated snapshot workspace"
                                )
                            ballot = parse_ballot_from_text(member, phase, round_num, raw)
                        except (
                            TimeoutError,
                            FuturesTimeoutError,
                            subprocess.TimeoutExpired,
                        ):
                            ballot = Ballot(
                                member_id=member,
                                phase=phase,
                                round_num=round_num,
                                verdict="ERROR",
                                status="timeout",
                                error=(
                                    f"Reviewer timed out after {spec.timeout_s}s. "
                                    "Check the agent's usage limits or choose another reviewer."
                                ),
                                summary=f"Timed out after {spec.timeout_s}s",
                            )
                        except UnverifiedRouteError as exc:
                            ballot = Ballot(
                                member_id=member,
                                phase=phase,
                                round_num=round_num,
                                verdict="ERROR",
                                status="unverified_route",
                                error=str(exc),
                                summary="Subscription route unverified",
                            )
                        except IsolationViolationError as exc:
                            ballot = Ballot(
                                member_id=member,
                                phase=phase,
                                round_num=round_num,
                                verdict="ERROR",
                                status="isolation_violation",
                                error=str(exc),
                                summary="Reviewer attempted to modify files",
                            )
                        except Exception as exc:
                            ballot = Ballot(
                                member_id=member,
                                phase=phase,
                                round_num=round_num,
                                verdict="ERROR",
                                status="execution_error",
                                error=f"CLI invocation failed: {exc}",
                                summary=f"CLI invocation failed: {exc}",
                            )
                        round_ballots.append(ballot)
                        _emit_progress(
                            progress,
                            {
                                "step": "ballot",
                                "attempt_id": effective_attempt,
                                "run_id": run_id,
                                "round": round_num,
                                "total_rounds": effective_rounds,
                                "members": canonical_members,
                                "ballots": [
                                    {
                                        "member": b.member_id,
                                        "verdict": b.verdict,
                                        "status": b.status,
                                    }
                                    for b in round_ballots
                                ],
                            },
                        )

                order = {m: i for i, m in enumerate(canonical_members)}
                round_ballots.sort(key=lambda b: order.get(b.member_id, 999))
                ballots_by_round.append(round_ballots)

                for b in round_ballots:
                    if b.is_valid:
                        rejected |= b.verdict == "REJECT"
                        for issue in b.blocking_issues:
                            if issue.is_blocking():
                                unresolved_blockers.append(issue)

                decision = evaluate_quorum(
                    round_ballots,
                    spec.policy,
                    expected_members=canonical_members,
                    coverage_complete=True,
                )
                # Prior-round critical/high blockers on the SAME unchanged candidate cannot
                # vanish in Round 2 via a bare APPROVE without a new candidate or closure evidence.
                if rejected and decision.consensus_reached:
                    decision = QuorumDecision(
                        consensus_reached=False,
                        verdict="REJECT",
                        policy=decision.policy,
                        approval_ratio=decision.approval_ratio,
                        blocking_count=len(unresolved_blockers),
                        reason="An explicit rejection remains unresolved on this candidate.",
                    )
                if round_num > 1 and unresolved_blockers and decision.consensus_reached:
                    decision = QuorumDecision(
                        consensus_reached=False,
                        verdict="HOLD",
                        policy=decision.policy,
                        approval_ratio=decision.approval_ratio,
                        blocking_count=len(unresolved_blockers),
                        reason=(
                            f"{len(unresolved_blockers)} prior-round blocking finding(s) remain "
                            "unresolved on this unchanged candidate."
                        ),
                        advisory_notes=decision.advisory_notes,
                    )
                # Q3 Panel rubric enforcement: scoring MUST govern the decision, not merely
                # annotate the receipt after consensus was already granted.
                if len(canonical_members) >= 2 and decision.consensus_reached:
                    from .rubric import evaluate_panel_criteria, normalize_phase

                    norm_p = normalize_phase(phase)
                    panel_score = evaluate_panel_criteria(
                        round_ballots,
                        phase=norm_p,
                        expected_members=canonical_members,
                        strict_release=(norm_p == "release"),
                    )
                    if not panel_score.can_advance:
                        decision = QuorumDecision(
                            consensus_reached=False,
                            verdict="HOLD",
                            policy=decision.policy,
                            approval_ratio=decision.approval_ratio,
                            blocking_count=max(decision.blocking_count, panel_score.blocker_votes),
                            reason=panel_score.reason,
                            advisory_notes=decision.advisory_notes,
                        )
                elif decision.consensus_reached:
                    blocker_criteria = [
                        f"{b.member_id}:{k}"
                        for b in round_ballots
                        if b.is_valid and b.criteria
                        for k, v in b.criteria.items()
                        if str(v).strip().upper() == "BLOCKER"
                    ]
                    pending_criteria = [
                        f"{b.member_id}:{k}"
                        for b in round_ballots
                        if b.is_valid and b.criteria
                        for k, v in b.criteria.items()
                        if str(v).strip().upper() == "PENDING"
                    ]
                    if blocker_criteria:
                        decision = QuorumDecision(
                            consensus_reached=False,
                            verdict="HOLD",
                            policy=decision.policy,
                            approval_ratio=decision.approval_ratio,
                            blocking_count=max(decision.blocking_count, len(blocker_criteria)),
                            reason=(
                                "Contradictory ballot: APPROVE cannot include BLOCKER criteria "
                                f"({', '.join(blocker_criteria[:5])})."
                            ),
                            advisory_notes=decision.advisory_notes,
                        )
                    elif pending_criteria:
                        decision = QuorumDecision(
                            consensus_reached=False,
                            verdict="HOLD",
                            policy=decision.policy,
                            approval_ratio=decision.approval_ratio,
                            blocking_count=decision.blocking_count,
                            reason=(
                                "Incomplete ballot: APPROVE cannot include PENDING criteria "
                                f"({', '.join(pending_criteria[:5])})."
                            ),
                            advisory_notes=decision.advisory_notes,
                        )
                _emit_progress(
                    progress,
                    {
                        "step": "round_decided",
                        "attempt_id": effective_attempt,
                        "run_id": run_id,
                        "round": round_num,
                        "total_rounds": effective_rounds,
                        "verdict": decision.verdict,
                        "consensus_reached": decision.consensus_reached,
                        "reason": decision.reason,
                    },
                )
                if decision.consensus_reached or decision.execution_failed:
                    break
                peer_notes = _anonymize_ballots(round_ballots)
    finally:
        _cleanup_snapshot(snapshot.snapshot_dir)
        for rdir in reviewer_dirs:
            _cleanup_snapshot(rdir)
        shutil.rmtree(run_dir / "reviewers", ignore_errors=True)

    # Recompute the full authorized manifest digest after review (catching same-size
    # edits to large or binary files as well as text edits).
    stale = snapshot.stale_during_capture
    if diff_text is None and not stale:
        post_check_dir = run_dir / "_post_check"
        try:
            post_snap = capture_candidate_snapshot(
                root_path,
                run_dir=post_check_dir,
                base_ref=base_ref,
                selected_paths=snapshot.included_paths
                if snapshot.included_paths
                else selected_paths,
                max_prompt_chars=max_prompt_chars,
            )
            if post_snap.manifest_digest != snapshot.manifest_digest:
                stale = True
        finally:
            _cleanup_snapshot(post_check_dir)

    if cancel_event is not None and cancel_event.is_set():
        decision = QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=spec.policy,
            approval_ratio=0.0,
            blocking_count=decision.blocking_count if decision else 0,
            reason="Quorum review was cancelled; late result invalidated.",
            execution_failed=True,
        )
        stale = True

    if stale and decision is not None and decision.consensus_reached:
        decision = QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=decision.policy,
            approval_ratio=decision.approval_ratio,
            blocking_count=decision.blocking_count,
            reason="Candidate changed while Quorum review was running; review is stale.",
            execution_failed=True,
            advisory_notes=decision.advisory_notes,
        )

    result = QuorumRunResult(
        run_id=run_id,
        run_dir=run_dir,
        members=canonical_members,
        model_diverse=has_model_diversity(canonical_members),
        rounds_executed=len(ballots_by_round),
        ballots_by_round=ballots_by_round,
        decision=decision,
        candidate_manifest_digest=snapshot.manifest_digest,
        coverage_complete=snapshot.coverage_complete,
        stale=stale,
    )
    result.receipt = _build_receipt(
        result,
        snapshot=snapshot,
        spec=spec,
        repo_id=repo_id,
        phase=phase,
        conversation_id=conversation_id,
        attempt_id=effective_attempt,
    )
    _persist_run(result, snapshot.diff_text)
    return result


def run_quorum_verify(
    root: str | Path,
    spec: QuorumSpec,
    verify_config: VerifyConfig,
    *,
    diff_text: str | None = None,
    base_ref: str = "HEAD",
    skip_review: bool = False,
    state_root: str | Path | None = None,
    invoker: Invoker = invoke_native_cli,
) -> QuorumRunResult:
    """Run native-CLI Quorum review + deterministic SuperGauge real-app verification."""
    root_path = Path(root).resolve()
    repo_id = _repo_storage_key(root_path)
    base_state = Path(state_root).resolve() if state_root else default_quorum_state_root()
    from .privacy import require_execution

    require_execution(root_path, base_state)
    if skip_review:
        run_id = _new_run_id()
        run_dir = base_state / repo_id / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        result = QuorumRunResult(
            run_id=run_id,
            run_dir=run_dir,
            members=[],
            model_diverse=False,
            rounds_executed=0,
        )
        diff = ""
    else:
        result = run_quorum_review(
            root_path,
            spec,
            diff_text=diff_text,
            base_ref=base_ref,
            state_root=base_state,
            invoker=invoker,
        )
        diff = (
            (result.run_dir / "diff.patch").read_text(encoding="utf-8")
            if (result.run_dir / "diff.patch").is_file()
            else ""
        )

    require_execution(root_path, base_state)
    verification = run_verification_suite(
        root_path,
        verify_config,
        artifact_dir=result.run_dir / "supergauge",
        quorum_advisory=None if skip_review else result.advisory_summary,
    )
    if result.receipt and diff_text is None and not result.stale:
        after = result.run_dir / "_after_verification"
        try:
            current = capture_candidate_snapshot(root_path, run_dir=after, base_ref=base_ref)
            result.stale = (
                current.stale_during_capture
                or current.manifest_digest != result.candidate_manifest_digest
            )
        finally:
            _cleanup_snapshot(after)
        if result.stale:
            result.receipt["stale"] = True
            result.decision = QuorumDecision(
                consensus_reached=False,
                verdict="HOLD",
                policy=spec.policy,
                approval_ratio=0,
                blocking_count=0,
                reason="Candidate changed during verification.",
            )
            result.receipt["decision"].update(
                consensus_reached=False,
                verdict="HOLD",
                reason=result.decision.reason,
                approval_ratio=0,
            )
    result.verification = verification
    from .report import write_visual_reports

    html_path, md_path = write_visual_reports(
        root_path,
        result.run_dir / "supergauge",
        verification=verification,
        quorum_result=None if skip_review else result,
    )
    verification.html_report_path = html_path
    verification.pr_summary_path = md_path
    if result.receipt:
        result.receipt["verification_passed"] = verification.passed and not result.stale
        result.receipt["record_path"] = (
            str(verification.record_path) if verification.record_path else None
        )
    _persist_run(result, diff)
    return result
