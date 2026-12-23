"""Stage-based multi-agent Quorum workflow with automated consensus loops.

A workflow runs stages (plan, build, verify/qa, release) automatically:

- ``consensus`` stages let configured participants propose independently (blind)
  and then cross-review until the configured consensus gate is satisfied.
- ``build`` stages use exactly one authorized writer at a time and freeze the
  resulting Git working-tree diff for independent reviewers each round.
- Every provider call is budgeted. Exhausted rounds, stagnation, budget limits,
  cancellation and infrastructure failures are hard gates: the run pauses or
  applies the explicit ``on_exhaustion`` policy (``chair_resolve`` /
  ``accept_with_dissent``), never silently advancing.

Receipts and artifacts are persisted outside the repository under the Quorum
state root. No stage commits, pushes or deploys.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import yaml

from .adapters import (
    Invoker,
    InvocationCancelled,
    invoke_native_cli,
    invoke_native_cli_write,
    snapshot_directory_digest,
)
from .ballot import (
    VALID_POLICIES,
    Ballot,
    QuorumDecision,
    canonical_member_id,
    evaluate_quorum,
    parse_ballot_from_text,
    validate_panel,
)
from .engine import (
    DEFAULT_MAX_PROMPT_CHARS,
    _is_secret_path,
    _repo_storage_key,
    capture_git_diff,
    default_quorum_state_root,
    run_quorum_review,
)
from .rubric import (
    evaluate_panel_criteria,
    get_phase_rubric,
    normalize_phase,
)
from .spec import QuorumSpec

WORKFLOW_FORMAT_VERSION = "superqode.quorum-workflow/1"
VALID_STAGE_KINDS = frozenset({"consensus", "build"})
VALID_STAGE_MODES = frozenset({"independent_parallel", "producer_first"})
VALID_EXHAUSTION_POLICIES = frozenset({"pause", "chair_resolve", "accept_with_dissent"})
_PHASE_BY_STAGE_ID = {
    "plan": "plan",
    "planning": "plan",
    "build": "build",
    "implement": "build",
    "verify": "qa",
    "qa": "qa",
    "test": "qa",
    "release": "release",
    "deploy": "release",
}
_SNAPSHOT_IGNORE = shutil.ignore_patterns(
    ".git",
    ".superqode",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    ".next",
    ".DS_Store",
)


class WorkflowBudgetExceeded(RuntimeError):
    """Raised when a workflow provider-call or wall-clock budget is exhausted."""


class WorkflowCancelled(RuntimeError):
    """Raised when a running workflow is cancelled."""


class AgentExecutionError(RuntimeError):
    """Raised when a participant fails, times out, or violates read-only isolation."""

    def __init__(self, member_id: str, reason: str) -> None:
        super().__init__(f"{member_id}: {reason}")
        self.member_id = member_id
        self.reason = reason


@dataclass
class StageSpec:
    id: str
    kind: str = "consensus"
    phase: str = ""
    mode: str = "producer_first"
    participants: list[str] = field(default_factory=list)
    producers: list[str] = field(default_factory=list)
    reviewers: list[str] = field(default_factory=list)
    policy: str = ""
    max_rounds: int = 0
    timeout_s: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "phase": self.phase,
            "mode": self.mode,
            "participants": list(self.participants),
            "producers": list(self.producers),
            "reviewers": list(self.reviewers),
            "policy": self.policy,
            "max_rounds": self.max_rounds,
            "timeout_s": self.timeout_s,
        }


@dataclass
class WorkflowConfig:
    name: str = "quorum-workflow"
    policy: str = "severity-gated"
    max_rounds: int = 3
    stagnation_rounds: int = 1
    on_exhaustion: str = "pause"
    chair: str = ""
    max_provider_calls: int = 24
    max_wall_seconds: int = 1800
    timeout_s: int = 180
    base_ref: str = "HEAD"
    serial_reviewers: bool = True
    verify_config: str = ".superqode/verify.yaml"
    stages: list[StageSpec] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "policy": self.policy,
            "max_rounds": self.max_rounds,
            "stagnation_rounds": self.stagnation_rounds,
            "on_exhaustion": self.on_exhaustion,
            "chair": self.chair,
            "max_provider_calls": self.max_provider_calls,
            "max_wall_seconds": self.max_wall_seconds,
            "timeout_s": self.timeout_s,
            "base_ref": self.base_ref,
            "serial_reviewers": self.serial_reviewers,
            "verify_config": self.verify_config,
            "stages": [stage.to_dict() for stage in self.stages],
        }

    def stage(self, stage_id: str) -> StageSpec:
        for stage in self.stages:
            if stage.id == stage_id:
                return stage
        raise KeyError(stage_id)


def _member_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[str] = []
    for item in raw:
        cid = canonical_member_id(str(item))
        if cid and cid not in out:
            out.append(cid)
    return out


def normalize_workflow_config(config: WorkflowConfig) -> WorkflowConfig:
    """Validate and canonicalize a workflow configuration. Raises ValueError on invalid input."""
    name = str(config.name or "quorum-workflow").strip() or "quorum-workflow"
    policy = str(config.policy or "severity-gated").strip().lower()
    if policy not in VALID_POLICIES:
        raise ValueError(
            f"Unsupported Quorum workflow policy {policy!r}. "
            f"Supported: {', '.join(sorted(VALID_POLICIES))}"
        )
    on_exhaustion = str(config.on_exhaustion or "pause").strip().lower()
    if on_exhaustion not in VALID_EXHAUSTION_POLICIES:
        raise ValueError(
            f"Unsupported on_exhaustion policy {on_exhaustion!r}. "
            f"Supported: {', '.join(sorted(VALID_EXHAUSTION_POLICIES))}"
        )
    max_rounds = int(config.max_rounds or 1)
    if max_rounds < 1:
        raise ValueError("max_rounds must be at least 1")
    stagnation_rounds = max(1, int(config.stagnation_rounds or 1))
    max_provider_calls = int(config.max_provider_calls or 0)
    if max_provider_calls < 1:
        raise ValueError("max_provider_calls must be at least 1")
    max_wall_seconds = int(config.max_wall_seconds or 0)
    if max_wall_seconds < 1:
        raise ValueError("max_wall_seconds must be at least 1")
    timeout_s = int(config.timeout_s or 180)
    if timeout_s < 1:
        raise ValueError("timeout_s must be at least 1")
    chair = canonical_member_id(str(config.chair or ""))
    if on_exhaustion == "chair_resolve" and not chair:
        raise ValueError("on_exhaustion=chair_resolve requires a chair agent")
    stages_raw = list(config.stages or [])
    if not stages_raw:
        raise ValueError("Workflow must define at least one stage")
    seen_ids: set[str] = set()
    stages: list[StageSpec] = []
    for raw_stage in stages_raw:
        stage_id = str(raw_stage.id or "").strip().lower()
        if not stage_id:
            raise ValueError("Every workflow stage requires an id")
        if stage_id in seen_ids:
            raise ValueError(f"Duplicate workflow stage id: {stage_id!r}")
        seen_ids.add(stage_id)
        kind = str(raw_stage.kind or ("build" if stage_id == "build" else "consensus")).lower()
        if kind not in VALID_STAGE_KINDS:
            raise ValueError(f"Stage {stage_id!r} has unsupported kind {kind!r}")
        phase_raw = str(raw_stage.phase or _PHASE_BY_STAGE_ID.get(stage_id, "build")).lower()
        phase = "qa" if phase_raw in {"verify", "qa"} else normalize_phase(phase_raw)
        mode = str(raw_stage.mode or "producer_first").strip().lower()
        if mode not in VALID_STAGE_MODES:
            raise ValueError(f"Stage {stage_id!r} has unsupported mode {mode!r}")

        producers = _member_list(raw_stage.producers)
        reviewers = _member_list(raw_stage.reviewers)
        participants = _member_list(raw_stage.participants)
        if not participants:
            participants = list(dict.fromkeys([*producers, *reviewers]))
        if not producers:
            if not participants:
                raise ValueError(f"Stage {stage_id!r} needs producers or participants")
            producers = [participants[0]]
        if not reviewers:
            reviewers = [m for m in participants if m not in producers]
        if not reviewers:
            raise ValueError(f"Stage {stage_id!r} needs at least one reviewer")
        if mode == "independent_parallel":
            participants = list(dict.fromkeys([*participants, *producers, *reviewers]))
        else:
            participants = list(dict.fromkeys([*participants, *producers]))

        overlap = set(producers) & set(reviewers)
        if overlap:
            raise ValueError(
                f"Stage {stage_id!r} cannot have the same agent as producer and reviewer: "
                f"{', '.join(sorted(overlap))}"
            )
        if kind == "build" and len(producers) != 1:
            raise ValueError(f"Build stage {stage_id!r} requires exactly one writer (producer)")
        if kind == "build" and mode == "independent_parallel":
            raise ValueError(f"Build stage {stage_id!r} cannot use independent_parallel mode")
        if phase == "release":
            if len(reviewers) < 2:
                raise ValueError("Release stage requires at least two independent reviewers")
            if on_exhaustion == "accept_with_dissent":
                raise ValueError(
                    "Release stage cannot use on_exhaustion=accept_with_dissent; "
                    "use pause or chair_resolve"
                )

        stage_policy = str(raw_stage.policy or policy).strip().lower()
        if stage_policy not in VALID_POLICIES:
            raise ValueError(f"Stage {stage_id!r} has unsupported policy {stage_policy!r}")
        validate_panel(reviewers, builder=producers[0], policy=stage_policy)
        stage_rounds = int(raw_stage.max_rounds or max_rounds)
        if stage_rounds < 1:
            raise ValueError(f"Stage {stage_id!r} max_rounds must be at least 1")
        stage_timeout = int(raw_stage.timeout_s or timeout_s)
        if stage_timeout < 1:
            raise ValueError(f"Stage {stage_id!r} timeout_s must be at least 1")
        stages.append(
            StageSpec(
                id=stage_id,
                kind=kind,
                phase=phase,
                mode=mode,
                participants=participants,
                producers=producers,
                reviewers=reviewers,
                policy=stage_policy,
                max_rounds=stage_rounds,
                timeout_s=stage_timeout,
            )
        )
    return WorkflowConfig(
        name=name,
        policy=policy,
        max_rounds=max_rounds,
        stagnation_rounds=stagnation_rounds,
        on_exhaustion=on_exhaustion,
        chair=chair,
        max_provider_calls=max_provider_calls,
        max_wall_seconds=max_wall_seconds,
        timeout_s=timeout_s,
        base_ref=str(config.base_ref or "HEAD").strip() or "HEAD",
        serial_reviewers=bool(config.serial_reviewers),
        verify_config=str(config.verify_config or ".superqode/verify.yaml"),
        stages=stages,
    )


def workflow_config_from_dict(data: dict[str, Any]) -> WorkflowConfig:
    if not isinstance(data, dict):
        raise ValueError("Workflow configuration must be a YAML/JSON mapping")
    stages: list[StageSpec] = []
    raw_stages = data.get("stages") or []
    if not isinstance(raw_stages, list):
        raise ValueError("Workflow 'stages' must be a list")
    for raw in raw_stages:
        if not isinstance(raw, dict):
            raise ValueError("Each workflow stage must be a mapping")
        stages.append(
            StageSpec(
                id=str(raw.get("id") or "").strip(),
                kind=str(
                    raw.get("kind")
                    or ("build" if str(raw.get("id") or "") == "build" else "consensus")
                ),
                phase=str(raw.get("phase") or ""),
                mode=str(raw.get("mode") or "producer_first"),
                participants=_member_list(raw.get("participants") or raw.get("agents") or []),
                producers=_member_list(raw.get("producers") or raw.get("producer") or []),
                reviewers=_member_list(raw.get("reviewers") or raw.get("reviewer") or []),
                policy=str(raw.get("policy") or ""),
                max_rounds=int(raw.get("max_rounds") or 0),
                timeout_s=int(raw.get("timeout_s") or 0),
            )
        )
    return normalize_workflow_config(
        WorkflowConfig(
            name=str(data.get("name") or "quorum-workflow"),
            policy=str(data.get("policy") or "severity-gated"),
            max_rounds=int(data.get("max_rounds") or 3),
            stagnation_rounds=int(data.get("stagnation_rounds") or 1),
            on_exhaustion=str(data.get("on_exhaustion") or "pause"),
            chair=str(data.get("chair") or ""),
            max_provider_calls=int(data.get("max_provider_calls") or 24),
            max_wall_seconds=int(data.get("max_wall_seconds") or 1800),
            timeout_s=int(data.get("timeout_s") or 180),
            base_ref=str(data.get("base_ref") or "HEAD"),
            serial_reviewers=bool(data.get("serial_reviewers", True)),
            verify_config=str(data.get("verify_config") or ".superqode/verify.yaml"),
            stages=stages,
        )
    )


def load_workflow_config(path: str | Path) -> WorkflowConfig:
    file_path = Path(path)
    raw = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    return workflow_config_from_dict(raw)


def _default_stages(
    builder: str,
    reviewers: Sequence[str],
    phases: Sequence[str],
) -> list[StageSpec]:
    builder = canonical_member_id(builder) or "codex"
    revs = [canonical_member_id(r) for r in reviewers if canonical_member_id(r)]
    if not revs:
        revs = ["antigravity"]
    stages: list[StageSpec] = []
    for phase in [str(p).strip().lower() for p in phases if str(p).strip()]:
        if phase in {"plan", "planning"}:
            stages.append(
                StageSpec(
                    id="plan",
                    kind="consensus",
                    phase="plan",
                    mode="independent_parallel",
                    participants=list(dict.fromkeys([builder, *revs])),
                    producers=[builder],
                    reviewers=revs,
                )
            )
        elif phase in {"build", "implement"}:
            stages.append(
                StageSpec(
                    id="build",
                    kind="build",
                    phase="build",
                    mode="producer_first",
                    participants=[builder, *revs],
                    producers=[builder],
                    reviewers=revs,
                )
            )
        elif phase in {"verify", "qa", "test"}:
            stages.append(
                StageSpec(
                    id="verify",
                    kind="consensus",
                    phase="qa",
                    mode="independent_parallel",
                    participants=list(dict.fromkeys([builder, *revs])),
                    producers=[builder],
                    reviewers=revs,
                )
            )
        elif phase in {"release", "deploy"}:
            stages.append(
                StageSpec(
                    id="release",
                    kind="consensus",
                    phase="release",
                    mode="independent_parallel",
                    participants=list(dict.fromkeys([builder, *revs])),
                    producers=[builder],
                    reviewers=revs,
                )
            )
    return stages


def default_workflow_config(
    *,
    builder: str = "codex",
    reviewers: Sequence[str] = ("antigravity",),
    phases: Sequence[str] = ("plan", "build", "verify"),
    policy: str = "severity-gated",
    max_rounds: int = 3,
    on_exhaustion: str = "pause",
    chair: str = "",
    max_provider_calls: int = 24,
    max_wall_seconds: int = 1800,
    timeout_s: int = 180,
    base_ref: str = "HEAD",
    mode: str = "independent_parallel",
) -> WorkflowConfig:
    builder_id = canonical_member_id(builder) or "codex"
    reviewer_ids = [canonical_member_id(r) for r in reviewers if canonical_member_id(r)]
    if not reviewer_ids:
        reviewer_ids = ["antigravity"]
    stages = _default_stages(builder_id, reviewer_ids, phases)
    if mode == "producer_first":
        for stage in stages:
            if stage.kind == "consensus":
                stage.mode = "producer_first"
                stage.participants = list(dict.fromkeys([builder_id, *reviewer_ids]))
    return normalize_workflow_config(
        WorkflowConfig(
            name="quorum-workflow",
            policy=policy,
            max_rounds=max_rounds,
            on_exhaustion=on_exhaustion,
            chair=canonical_member_id(chair),
            max_provider_calls=max_provider_calls,
            max_wall_seconds=max_wall_seconds,
            timeout_s=timeout_s,
            base_ref=base_ref,
            stages=stages,
        )
    )


def render_starter_workflow_yaml(
    *,
    builder: str = "codex",
    reviewers: Sequence[str] = ("antigravity",),
    include_release: bool = False,
) -> str:
    phases = ["plan", "build", "verify"]
    if include_release and len(list(reviewers)) >= 2:
        phases.append("release")
    config = default_workflow_config(builder=builder, reviewers=reviewers, phases=phases)
    data = config.to_dict()
    data["chair"] = builder if any(s["phase"] == "release" for s in data["stages"]) else ""
    header = (
        "# SuperQode Quorum Workflow (automated multi-agent stages, native CLIs only)\n"
        "# Each stage runs blind first proposals, then cross-review until consensus.\n"
        "# on_exhaustion: pause | chair_resolve | accept_with_dissent\n"
    )
    return header + yaml.safe_dump(data, sort_keys=False)


class _Budget:
    def __init__(self, config: WorkflowConfig, cancel_event: Any, *, used_calls: int = 0) -> None:
        self.max_calls = config.max_provider_calls
        self.max_wall = config.max_wall_seconds
        self.cancel_event = cancel_event
        self.started = time.monotonic()
        self.calls = max(0, int(used_calls))

    def check(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise WorkflowCancelled("Workflow was cancelled.")
        if self.calls >= self.max_calls:
            raise WorkflowBudgetExceeded(
                f"Provider call budget exhausted ({self.calls}/{self.max_calls})."
            )
        if time.monotonic() - self.started > self.max_wall:
            raise WorkflowBudgetExceeded(f"Wall-clock budget exhausted ({self.max_wall}s).")

    def consume(self, count: int = 1) -> int:
        self.check()
        if self.calls + count > self.max_calls:
            raise WorkflowBudgetExceeded(
                f"Provider call budget would exceed limit ({self.calls}+{count}>{self.max_calls})."
            )
        self.calls += count
        return self.calls


def _digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _findings_for_round(ballots: Sequence[Ballot]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ballot in ballots:
        if not ballot.is_valid:
            continue
        for issue in ballot.blocking_issues:
            if issue.finding_id in seen:
                continue
            seen.add(issue.finding_id)
            findings.append(
                {
                    "finding_id": issue.finding_id,
                    "member_id": ballot.member_id,
                    "severity": issue.severity,
                    "blocking": issue.is_blocking(),
                    "location": issue.location,
                    "rationale": issue.rationale,
                    "criterion": issue.criterion,
                }
            )
    return findings


def _blocking_findings(findings: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [f for f in findings if f.get("blocking")]


def _ballots_notes(ballots: Sequence[Ballot]) -> str:
    lines: list[str] = []
    for ballot in ballots:
        if not ballot.is_valid:
            continue
        lines.append(f"{ballot.member_id} -> {ballot.verdict}: {ballot.summary}")
        for issue in ballot.blocking_issues:
            lines.append(f"  - [{issue.severity.upper()}] {issue.location}: {issue.rationale}")
        for edit in ballot.proposed_edits[:5]:
            lines.append(f"  - suggested: {edit}")
    return "\n".join(lines)


def _format_artifacts(previous_artifacts: dict[str, str]) -> str:
    if not previous_artifacts:
        return "(none)"
    parts = []
    for stage_id, artifact in previous_artifacts.items():
        if not artifact.strip():
            continue
        parts.append(f"--- {stage_id} ---\n{artifact.strip()}")
    return "\n\n".join(parts) if parts else "(none)"


def _propose_prompt(
    task: str,
    stage: StageSpec,
    previous_artifacts: dict[str, str],
) -> str:
    return (
        f"You are one participant in an automated multi-agent Quorum workflow stage "
        f"'{stage.id}' (phase: {stage.phase}).\n"
        "Work independently from the other participants. You do not see their work in this round.\n"
        "Do NOT modify files. Do NOT ask questions. Produce a concrete, self-contained "
        f"{stage.id} proposal for the task.\n\n"
        f"TASK:\n{task.strip()}\n\n"
        f"PREVIOUS STAGE ARTIFACTS:\n{_format_artifacts(previous_artifacts)}\n\n"
        "Return only the proposal artifact text."
    )


def _synthesize_prompt(
    task: str,
    stage: StageSpec,
    proposals: Sequence[dict[str, str]],
    previous_artifacts: dict[str, str],
) -> str:
    blocks = [
        f"--- Proposal from {item['member']} ---\n{item['text'].strip()}." for item in proposals
    ]
    return (
        f"You are the lead/synthesizer for Quorum workflow stage '{stage.id}' "
        f"(phase: {stage.phase}).\n"
        "Combine the independent proposals below into one coherent stage artifact. "
        "Preserve important disagreements explicitly so reviewers can evaluate them. "
        "Do NOT modify files. Do NOT ask questions. Return only the synthesized artifact text.\n\n"
        f"TASK:\n{task.strip()}\n\n"
        f"PREVIOUS STAGE ARTIFACTS:\n{_format_artifacts(previous_artifacts)}\n\n"
        "INDEPENDENT PROPOSALS:\n" + "\n\n".join(blocks)
    )


def _review_prompt(
    task: str,
    stage: StageSpec,
    artifact: str,
    round_num: int,
    peer_notes: str = "",
) -> str:
    rubric = get_phase_rubric(stage.phase)
    criteria = json.dumps({item.id: "MET|CONCERN|BLOCKER|PENDING" for item in rubric})
    instructions = "\n".join(f"{item.id}: {item.description}" for item in rubric)
    peer_block = ""
    if peer_notes.strip():
        peer_block = (
            "\n\nPEER BALLOTS AND FINDINGS FROM THE PREVIOUS ROUND (evaluate critically; "
            "do not conform without evidence):\n"
            f"{peer_notes.strip()}\n"
        )
    return (
        f"You are an independent reviewer in automated Quorum workflow stage '{stage.id}' "
        f"(phase: {stage.phase}), Round {round_num}.\n"
        f"Choose one label per criterion. Use PENDING for insufficient evidence.\n{instructions}\n"
        "Do NOT modify any files. Respond ONLY with a single JSON object matching this exact schema:\n"
        "{\n"
        '  "verdict": "APPROVE" | "REQUEST_CHANGES" | "REJECT",\n'
        '  "blocking_issues": [{"severity": "critical|high|medium|low", '
        '"location": "file:line or section", "rationale": "..."}],\n'
        f'  "criteria": {criteria},\n'
        '  "proposed_edits": ["concrete fix or missing detail"],\n'
        '  "summary": "short crisp summary"\n'
        "}\n"
        f"{peer_block}\n"
        f"TASK:\n{task.strip()}\n\n"
        f"STAGE ARTIFACT TO REVIEW:\n```\n{artifact.strip()}\n```\n"
    )


def _revise_prompt(
    task: str,
    stage: StageSpec,
    artifact: str,
    ballots: Sequence[Ballot],
    previous_artifacts: dict[str, str],
) -> str:
    return (
        f"You are the lead/author for Quorum workflow stage '{stage.id}' "
        f"(phase: {stage.phase}).\n"
        "Revise the stage artifact below to address every blocking finding and reasonable "
        "suggestion from the reviewers. Keep unresolved disagreements explicit. "
        "Do NOT modify files. Do NOT ask questions. Return only the revised artifact text.\n\n"
        f"TASK:\n{task.strip()}\n\n"
        f"PREVIOUS STAGE ARTIFACTS:\n{_format_artifacts(previous_artifacts)}\n\n"
        f"CURRENT ARTIFACT:\n{artifact.strip()}\n\n"
        "REVIEWER BALLOTS AND FINDINGS:\n"
        f"{_ballots_notes(ballots)}"
    )


def _chair_prompt(
    task: str,
    stage: StageSpec,
    artifact: str,
    ballots: Sequence[Ballot],
    previous_artifacts: dict[str, str],
    *,
    build: bool = False,
) -> str:
    if build:
        return (
            "You are the designated Quorum chair resolving a stalled build stage.\n"
            f"Apply the minimal final change needed to resolve the open findings below. "
            "You are the only authorized writer for this call. Do NOT commit, push or stage Git. "
            f"Return a short summary of what you changed.\n\nTASK:\n{task.strip()}\n\n"
            f"PREVIOUS STAGE ARTIFACTS:\n{_format_artifacts(previous_artifacts)}\n\n"
            f"CURRENT STAGE ARTIFACT:\n{artifact.strip()}\n\n"
            f"OPEN REVIEWER BALLOTS AND FINDINGS:\n{_ballots_notes(ballots)}"
        )
    return (
        f"You are the designated Quorum chair for stage '{stage.id}' (phase: {stage.phase}).\n"
        "Consensus was not reached before the round cap/stagnation gate. Make a final, "
        "evidence-based decision: produce the final stage artifact that either resolves the "
        "open findings or explicitly records unresolved dissent. Do NOT modify files. Do NOT ask "
        "questions. Return only the final stage artifact text.\n\n"
        f"TASK:\n{task.strip()}\n\n"
        f"PREVIOUS STAGE ARTIFACTS:\n{_format_artifacts(previous_artifacts)}\n\n"
        f"CURRENT STAGE ARTIFACT:\n{artifact.strip()}\n\n"
        f"OPEN REVIEWER BALLOTS AND FINDINGS:\n{_ballots_notes(ballots)}"
    )


def _build_prompt(
    task: str,
    stage: StageSpec,
    plan_artifact: str,
    previous_artifacts: dict[str, str],
    findings_text: str = "",
    round_num: int = 1,
) -> str:
    fix_block = ""
    if findings_text.strip():
        fix_block = (
            "\n\nFINDINGS FROM THE PREVIOUS REVIEW ROUND (address each one, or explain why it "
            f"does not apply):\n{findings_text.strip()}\n"
        )
    return (
        f"You are the single authorized writer for automated Quorum workflow stage "
        f"'{stage.id}' (Round {round_num}).\n"
        "Implement the task in this repository working tree. Follow the latest plan and prior "
        "artifacts. Edit files directly in the current working directory. Do NOT commit, push, "
        "stage Git, install global packages, or access paths outside this repository. "
        "Return only a concise summary of the files changed and verification you ran.\n\n"
        f"TASK:\n{task.strip()}\n\n"
        f"PLAN:\n{plan_artifact.strip() or '(no plan artifact)'}\n\n"
        f"PREVIOUS STAGE ARTIFACTS:\n{_format_artifacts(previous_artifacts)}\n"
        f"{fix_block}"
    )


def _snapshot_workspace(
    source: Path,
    target: Path,
    *,
    exclude_roots: Sequence[Path] = (),
) -> Path:
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    excluded = [Path(p).resolve() for p in exclude_roots]

    def _ignore(dir_path: str, names: list[str]) -> set[str]:
        ignored = set(_SNAPSHOT_IGNORE(dir_path, names))
        if excluded:
            base = Path(dir_path)
            for name in names:
                resolved = (base / name).resolve()
                if any(resolved == ex or ex in resolved.parents for ex in excluded):
                    ignored.add(name)
        return ignored

    shutil.copytree(source, target, ignore=_ignore, symlinks=False, dirs_exist_ok=True)
    return target


class _WorkflowContext:
    def __init__(
        self,
        *,
        root: Path,
        config: WorkflowConfig,
        task: str,
        run_id: str,
        run_dir: Path,
        repo_id: str,
        budget: _Budget,
        state_root: Path,
        invoker: Invoker,
        writer_invoker: Invoker,
        cancel_event: Any,
        progress: Any = None,
    ) -> None:
        self.root = root
        self.config = config
        self.task = task
        self.run_id = run_id
        self.run_dir = run_dir
        self.repo_id = repo_id
        self.budget = budget
        self.state_root = state_root
        self.invoker = invoker
        self.writer_invoker = writer_invoker
        self.cancel_event = cancel_event
        self.progress = progress

    def emit_progress(self, payload: dict[str, Any]) -> None:
        """Best-effort live progress notification; never breaks a run on failure."""
        if self.progress is None:
            return
        try:
            self.progress({"run_id": self.run_id, **payload})
        except Exception:
            pass

    def _stage_from_cwd(self, cwd: Path | None) -> tuple[str, str]:
        """Derive (stage_id, activity label) from an isolated workspace path."""
        if cwd is None:
            return "", ""
        try:
            rel = Path(cwd).resolve().relative_to(self.run_dir.resolve())
        except ValueError:
            return "", ""
        parts = rel.parts
        if len(parts) >= 2 and parts[0] in {"workspaces", "worktrees"}:
            return parts[1], parts[2] if len(parts) >= 3 else ""
        return "", ""

    def read_only_workspace(self, stage_id: str, label: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)[:60]
        target = self.run_dir / "workspaces" / stage_id / safe
        # Guard against recursive snapshots when a custom state root lives inside the repo.
        exclude: list[Path] = []
        try:
            self.state_root.resolve().relative_to(self.root.resolve())
            exclude.append(self.state_root)
        except ValueError:
            pass
        return _snapshot_workspace(self.root, target, exclude_roots=exclude)

    def call_read_only(self, member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        self.budget.consume(1)
        stage_id, activity = self._stage_from_cwd(cwd)
        self.emit_progress(
            {
                "step": "agent_call",
                "stage": stage_id,
                "activity": activity,
                "member": member,
                "provider_calls": self.budget.calls,
                "max_provider_calls": self.config.max_provider_calls,
            }
        )
        before = snapshot_directory_digest(cwd)
        try:
            raw = self.invoker(member, prompt, cwd, timeout_s)
        except InvocationCancelled as exc:
            raise WorkflowCancelled(str(exc)) from exc
        except Exception as exc:
            raise AgentExecutionError(member, str(exc)) from exc
        if snapshot_directory_digest(cwd) != before:
            raise AgentExecutionError(
                member, "participant modified files during a read-only Quorum workflow step"
            )
        return str(raw or "")

    def call_writer(
        self,
        member: str,
        prompt: str,
        timeout_s: int,
        *,
        cwd: Path | None = None,
    ) -> str:
        # The run-level engine lease (held by run_workflow for the whole run) already
        # guarantees the app-wide single-writer invariant; no per-call lease here.
        self.budget.consume(1)
        stage_id, _activity = self._stage_from_cwd(cwd)
        self.emit_progress(
            {
                "step": "build_call",
                "stage": stage_id,
                "member": member,
                "provider_calls": self.budget.calls,
                "max_provider_calls": self.config.max_provider_calls,
            }
        )
        try:
            return str(self.writer_invoker(member, prompt, cwd or self.root, timeout_s) or "")
        except InvocationCancelled as exc:
            raise WorkflowCancelled(str(exc)) from exc
        except Exception as exc:
            raise AgentExecutionError(member, str(exc)) from exc


def _stage_dir(run_dir: Path, stage_id: str) -> Path:
    path = run_dir / "stages" / stage_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_stage_artifact(run_dir: Path, stage_id: str, artifact: str) -> None:
    stage_dir = _stage_dir(run_dir, stage_id)
    (stage_dir / "artifact.md").write_text(artifact, encoding="utf-8")


def _stage_result(
    stage: StageSpec,
    *,
    status: str,
    artifact: str = "",
    proposals: list[dict[str, str]] | None = None,
    rounds: list[dict[str, Any]] | None = None,
    findings: list[dict[str, Any]] | None = None,
    reason: str = "",
    resolution: str = "",
    unresolved_dissent: bool = False,
    verification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": stage.id,
        "kind": stage.kind,
        "phase": stage.phase,
        "mode": stage.mode,
        "producers": list(stage.producers),
        "reviewers": list(stage.reviewers),
        "participants": list(stage.participants),
        "status": status,
        "resolution": resolution,
        "unresolved_dissent": unresolved_dissent,
        "reason": reason,
        "artifact": artifact,
        "artifact_digest": _digest(artifact) if artifact else "",
        "proposals": proposals or [],
        "rounds": rounds or [],
        "findings": findings or [],
        "verification": verification,
    }


def _summarize_quorum_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": receipt.get("run_id"),
        "attempt_id": receipt.get("attempt_id"),
        "phase": receipt.get("phase"),
        "candidate_manifest_digest": receipt.get("candidate_manifest_digest"),
        "rounds_executed": receipt.get("rounds_executed"),
        "decision": receipt.get("decision"),
        "scoring": receipt.get("scoring"),
        "findings": receipt.get("findings") or [],
        "ballots": receipt.get("ballots_by_round") or [],
        "coverage": receipt.get("coverage"),
        "stale": receipt.get("stale"),
        "verification_passed": receipt.get("verification_passed"),
        "record_path": receipt.get("record_path"),
    }


def _decision_from_ballots(
    ballots: Sequence[Ballot],
    stage: StageSpec,
) -> tuple[QuorumDecision, dict[str, Any] | None]:
    decision = evaluate_quorum(
        list(ballots),
        stage.policy,
        expected_members=stage.reviewers,
        coverage_complete=True,
    )
    scoring: dict[str, Any] | None = None
    if len(stage.reviewers) >= 2:
        scoring = evaluate_panel_criteria(
            ballots,
            phase=stage.phase,
            expected_members=stage.reviewers,
            strict_release=(stage.phase == "release"),
        ).to_dict()
        if decision.consensus_reached and not scoring.get("can_advance", False):
            decision = QuorumDecision(
                consensus_reached=False,
                verdict="HOLD",
                policy=decision.policy,
                approval_ratio=decision.approval_ratio,
                blocking_count=max(decision.blocking_count, int(scoring.get("blocker_votes") or 0)),
                reason=str(scoring.get("reason") or "Panel criteria did not pass."),
                advisory_notes=decision.advisory_notes,
            )
    elif stage.phase == "release":
        decision = QuorumDecision(
            consensus_reached=False,
            verdict="PAUSED",
            policy=decision.policy,
            approval_ratio=decision.approval_ratio,
            blocking_count=decision.blocking_count,
            reason="Release stage requires at least two independent reviewers.",
            execution_failed=True,
        )
    return decision, scoring


def _maybe_run_verification(ctx: _WorkflowContext, stage: StageSpec) -> dict[str, Any] | None:
    if stage.phase != "qa" or not (ctx.root / ctx.config.verify_config).is_file():
        return None
    from superqode.gauge.runners import load_verify_config, run_verification_suite

    try:
        v_cfg = load_verify_config(ctx.root / ctx.config.verify_config)
        run = run_verification_suite(
            ctx.root,
            v_cfg,
            artifact_dir=ctx.run_dir / "verification" / stage.id,
        )
    except Exception as exc:
        return {"ran": True, "passed": False, "error": str(exc)}
    return {
        "ran": True,
        "passed": bool(run.passed),
        "verdict": str((run.record.get("decision") or {}).get("verdict") or ""),
        "record_path": str(run.record_path) if run.record_path else "",
        "layers": [
            {
                "measure_id": layer.measure_id,
                "passed": layer.passed,
                "summary": layer.summary,
            }
            for layer in run.layers
        ],
    }


def _blocking_signature(findings: Sequence[dict[str, Any]]) -> str:
    """Stable signature of the blocking finding set (ignores cosmetic rationale rewrites)."""
    return json.dumps(
        sorted(
            f"{f.get('member_id', '')}:{f.get('finding_id')}:{f.get('severity')}:{f.get('location')}"
            for f in findings
            if f.get("blocking")
        )
    )


_BUILD_DIFF_ARTIFACT_LIMIT = 16000


def _state_exclusions(ctx: "_WorkflowContext") -> list[Path]:
    """State root to exclude from workspace snapshots/fingerprints when it lives in-repo."""
    try:
        ctx.state_root.resolve().relative_to(ctx.root.resolve())
        return [ctx.state_root]
    except ValueError:
        return []


def _tree_fingerprint(root: Path, *, exclude_roots: Sequence[Path] = ()) -> str:
    """Content fingerprint of the live workspace (excludes .git and ignored build dirs)."""
    entries: list[str] = []
    root_resolved = root.resolve()
    excluded = [Path(p).resolve() for p in exclude_roots]
    for dirpath, dirnames, filenames in os.walk(root_resolved):
        ignored = set(_SNAPSHOT_IGNORE(dirpath, dirnames + filenames))
        if excluded:
            base = Path(dirpath)
            for name in list(dirnames) + filenames:
                resolved = (base / name).resolve()
                if any(resolved == ex or ex in resolved.parents for ex in excluded):
                    ignored.add(name)
        dirnames[:] = sorted(d for d in dirnames if d not in ignored)
        for fname in sorted(filenames):
            if fname in ignored:
                continue
            fpath = Path(dirpath) / fname
            rel = fpath.relative_to(root_resolved).as_posix()
            if fpath.is_symlink():
                entries.append(f"{rel}:symlink:{os.readlink(fpath)}")
                continue
            try:
                entries.append(f"{rel}:{hashlib.sha256(fpath.read_bytes()).hexdigest()}")
            except OSError:
                entries.append(f"{rel}:unreadable")
    return "sha256:" + hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest()


def _git_cmd(root: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, text=True, timeout=timeout
    )


def _prepare_build_worktree(root: Path, worktree: Path, base_ref: str) -> Path:
    """Create (or reuse on resume) an isolated detached worktree for a build stage.

    The builder only ever writes inside this worktree; the user's live working tree
    is never touched until a reviewed candidate is explicitly applied on success.
    """
    worktree = worktree.resolve()
    listed = _git_cmd(root, "worktree", "list", "--porcelain")
    registered = listed.returncode == 0 and any(
        line.strip() == f"worktree {worktree}" for line in listed.stdout.splitlines()
    )
    if registered and worktree.is_dir():
        return worktree
    if worktree.exists():
        shutil.rmtree(worktree, ignore_errors=True)
        _git_cmd(root, "worktree", "prune")
    worktree.parent.mkdir(parents=True, exist_ok=True)
    proc = _git_cmd(root, "worktree", "add", "--detach", str(worktree), base_ref, timeout=120)
    if proc.returncode != 0:
        raise ValueError(
            f"Could not create isolated build worktree from {base_ref!r}: "
            f"{(proc.stderr or proc.stdout).strip()[:300]}"
        )
    return worktree


def _remove_build_worktree(root: Path, worktree: Path) -> None:
    _git_cmd(root, "worktree", "remove", "--force", str(worktree), timeout=120)
    _git_cmd(root, "worktree", "prune")
    shutil.rmtree(worktree, ignore_errors=True)


def _worktree_change_operations(worktree: Path, base_ref: str) -> list[tuple[str, str]]:
    """Enumerate candidate changes as (operation, repo-relative path) pairs."""
    status = _git_cmd(worktree, "-c", "core.quotepath=false", "diff", "--name-status", base_ref)
    if status.returncode != 0:
        raise ValueError(f"Could not enumerate build changes: {status.stderr.strip()[:300]}")
    operations: list[tuple[str, str]] = []
    for line in status.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0].strip()
        if code.startswith("R") and len(parts) >= 3:
            operations.append(("D", parts[1]))
            operations.append(("A", parts[2]))
        elif code in {"A", "M", "T"}:
            operations.append(("A", parts[1]))
        elif code == "D":
            operations.append(("D", parts[1]))
    untracked = _git_cmd(
        worktree, "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard"
    )
    if untracked.returncode == 0:
        for rel in untracked.stdout.splitlines():
            rel = rel.strip()
            if rel:
                operations.append(("A", rel))
    return list(dict.fromkeys(operations))


def _live_path_conflicts_with_candidate(
    root: Path, base_ref: str, operations: Sequence[tuple[str, str]]
) -> list[str]:
    """Paths whose live version has pre-existing local changes the candidate would overwrite."""
    conflicts: list[str] = []
    for _op, rel in operations:
        if rel.startswith(".superqode/") or _is_secret_path(rel):
            continue
        target = root / rel
        tracked = _git_cmd(root, "ls-files", "--error-unmatch", "--", rel).returncode == 0
        if tracked:
            changed = _git_cmd(root, "diff", "--quiet", base_ref, "--", rel).returncode != 0
            if changed:
                conflicts.append(rel)
        elif target.exists() or target.is_symlink():
            conflicts.append(rel)
    return sorted(set(conflicts))


def _sync_worktree_changes(
    root: Path, worktree: Path, base_ref: str
) -> tuple[list[str], list[str]]:
    """Copy the reviewed candidate's file changes into the live workspace (no Git writes).

    Returns (applied_paths, skipped_paths). Secrets and internal state are never copied.
    """
    applied: list[str] = []
    skipped: list[str] = []
    for op, rel in _worktree_change_operations(worktree, base_ref):
        if rel.startswith(".superqode/") or _is_secret_path(rel):
            skipped.append(rel)
            continue
        target = root / rel
        if op == "D":
            if target.is_symlink() or target.is_file():
                target.unlink()
                applied.append(rel)
            continue
        src = worktree / rel
        if src.is_symlink() or not src.is_file():
            skipped.append(rel)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(src.read_bytes())
        applied.append(rel)
    return sorted(set(applied)), sorted(set(skipped))


def _finalize_build_candidate(
    ctx: _WorkflowContext,
    stage: StageSpec,
    worktree: Path,
    baseline_fingerprint: str,
    result: dict[str, Any],
    *,
    manifest_digest: str,
    writer_summary: str,
) -> dict[str, Any]:
    """Guarded apply-on-success: never overwrite concurrent live-workspace edits.

    If the live workspace changed since the build started, the approved candidate is
    preserved in the isolated worktree and the stage pauses for a human decision.
    """
    if _tree_fingerprint(ctx.root, exclude_roots=_state_exclusions(ctx)) != baseline_fingerprint:
        paused = dict(result)
        paused["status"] = "paused"
        paused["resolution"] = ""
        paused["reason"] = (
            "Build candidate was approved, but the live workspace changed during the build; "
            "refusing to apply over concurrent edits. The reviewed candidate is preserved "
            f"in the isolated worktree at {worktree}."
        )
        paused["worktree"] = str(worktree)
        return paused
    try:
        operations = _worktree_change_operations(worktree, ctx.config.base_ref)
        conflicts = _live_path_conflicts_with_candidate(ctx.root, ctx.config.base_ref, operations)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        paused = dict(result)
        paused["status"] = "paused"
        paused["resolution"] = ""
        paused["reason"] = (
            f"Build candidate was approved but checking the live workspace failed: {exc}. "
            f"The reviewed candidate is preserved in the isolated worktree at {worktree}."
        )
        paused["worktree"] = str(worktree)
        return paused
    if conflicts:
        paused = dict(result)
        paused["status"] = "paused"
        paused["resolution"] = ""
        paused["reason"] = (
            "Build candidate was approved, but the live workspace has uncommitted changes "
            f"in paths the candidate would overwrite: {', '.join(conflicts[:10])}. "
            "Refusing to overwrite them. The reviewed candidate is preserved in the isolated "
            f"worktree at {worktree}."
        )
        paused["worktree"] = str(worktree)
        paused["conflicting_paths"] = conflicts
        return paused
    try:
        applied, skipped = _sync_worktree_changes(ctx.root, worktree, ctx.config.base_ref)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        paused = dict(result)
        paused["status"] = "paused"
        paused["resolution"] = ""
        paused["reason"] = (
            f"Build candidate was approved but applying it to the live workspace failed: {exc}. "
            f"The reviewed candidate is preserved in the isolated worktree at {worktree}."
        )
        paused["worktree"] = str(worktree)
        return paused
    diff_text = capture_git_diff(worktree, ctx.config.base_ref)
    stage_dir = _stage_dir(ctx.run_dir, stage.id)
    diff_path = stage_dir / "build_diff.patch"
    diff_path.write_text(diff_text, encoding="utf-8")
    shown = diff_text[:_BUILD_DIFF_ARTIFACT_LIMIT]
    if len(diff_text) > _BUILD_DIFF_ARTIFACT_LIMIT:
        shown += "\n... (diff truncated; full patch persisted as build_diff.patch)"
    header = str(result.get("artifact") or f"manifest: {manifest_digest}").strip()
    artifact = (
        f"{header}\n"
        f"Base ref: {ctx.config.base_ref}\n"
        f"Applied paths: {', '.join(applied) or '(none)'}\n"
        f"Writer summary: {writer_summary.strip()[:2000]}\n\n"
        f"APPLIED CHANGES (git diff against {ctx.config.base_ref}):\n{shown}"
    )
    _write_stage_artifact(ctx.run_dir, stage.id, artifact)
    _remove_build_worktree(ctx.root, worktree)
    final = dict(result)
    final["artifact"] = artifact
    final["artifact_digest"] = _digest(artifact)
    final["applied_paths"] = applied
    final["skipped_paths"] = skipped
    final["build_diff_path"] = str(diff_path)
    if final.get("rounds"):
        final["rounds"][-1]["applied_paths"] = applied
    return final


def _resolve_exhaustion(
    ctx: _WorkflowContext,
    stage: StageSpec,
    *,
    artifact: str,
    ballots: Sequence[Ballot],
    findings: list[dict[str, Any]],
    proposals: list[dict[str, str]],
    rounds: list[dict[str, Any]],
    previous_artifacts: dict[str, str],
    reason: str,
    verification: dict[str, Any] | None,
    build: bool = False,
    writer_cwd: Path | None = None,
) -> dict[str, Any]:
    policy = ctx.config.on_exhaustion
    if stage.phase == "release" and policy == "accept_with_dissent":
        policy = "pause"
    if policy == "accept_with_dissent":
        return _stage_result(
            stage,
            status="completed",
            artifact=artifact,
            proposals=proposals,
            rounds=rounds,
            findings=findings,
            reason=f"{reason} Advanced with recorded dissent (accept_with_dissent).",
            resolution="accept_with_dissent",
            unresolved_dissent=bool(_blocking_findings(findings) or findings),
            verification=verification,
        )
    if policy == "chair_resolve":
        chair = ctx.config.chair
        if not chair:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                proposals=proposals,
                rounds=rounds,
                findings=findings,
                reason=f"{reason} Chair resolution requested but no chair is configured.",
                verification=verification,
            )
        try:
            if build:
                prompt = _chair_prompt(
                    ctx.task,
                    stage,
                    artifact,
                    ballots,
                    previous_artifacts,
                    build=True,
                )
                summary = ctx.call_writer(chair, prompt, stage.timeout_s, cwd=writer_cwd)
                final_artifact = (artifact + f"\n\nChair resolution ({chair}): {summary}").strip()
            else:
                prompt = _chair_prompt(
                    ctx.task,
                    stage,
                    artifact,
                    ballots,
                    previous_artifacts,
                    build=False,
                )
                cwd = ctx.read_only_workspace(stage.id, f"chair_{chair}")
                final_artifact = ctx.call_read_only(chair, prompt, cwd, stage.timeout_s)
                if not final_artifact.strip():
                    raise AgentExecutionError(chair, "chair returned an empty resolution")
        except (AgentExecutionError, WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                proposals=proposals,
                rounds=rounds,
                findings=findings,
                reason=f"{reason} Chair resolution failed: {exc}",
                verification=verification,
            )
        _write_stage_artifact(ctx.run_dir, stage.id, final_artifact)
        return _stage_result(
            stage,
            status="completed",
            artifact=final_artifact,
            proposals=proposals,
            rounds=rounds,
            findings=findings,
            reason=f"{reason} Resolved by chair '{chair}' with dissent recorded.",
            resolution="chair_resolve",
            unresolved_dissent=bool(_blocking_findings(findings) or findings),
            verification=verification,
        )
    return _stage_result(
        stage,
        status="paused",
        artifact=artifact,
        proposals=proposals,
        rounds=rounds,
        findings=findings,
        reason=f"{reason} Paused for human decision (on_exhaustion=pause).",
        verification=verification,
    )


def _run_text_stage(
    ctx: _WorkflowContext,
    stage: StageSpec,
    previous_artifacts: dict[str, str],
) -> dict[str, Any]:
    verification = _maybe_run_verification(ctx, stage)
    if verification and verification.get("ran") and not verification.get("passed"):
        return _stage_result(
            stage,
            status="paused",
            reason=(
                "Deterministic SuperGauge verification failed; "
                "agents cannot override a failed verification gate."
            ),
            verification=verification,
        )
    if verification and verification.get("ran"):
        previous_artifacts = {
            **previous_artifacts,
            "deterministic_verification": json.dumps(verification, indent=2),
        }

    lead = stage.producers[0]
    proposals: list[dict[str, str]] = []
    artifact = ""

    # Round 0: blind independent work (never share peer sessions/outputs while producing).
    if stage.mode == "independent_parallel":
        try:
            for member in stage.participants:
                cwd = ctx.read_only_workspace(stage.id, f"propose_{member}")
                raw = ctx.call_read_only(
                    member,
                    _propose_prompt(ctx.task, stage, previous_artifacts),
                    cwd,
                    stage.timeout_s,
                )
                text = raw.strip()
                if not text:
                    raise AgentExecutionError(member, "empty proposal")
                proposals.append({"member": member, "text": text})
                (_stage_dir(ctx.run_dir, stage.id) / f"proposal_{member}.md").write_text(
                    text, encoding="utf-8"
                )
            if len(proposals) == 1:
                artifact = proposals[0]["text"]
            else:
                cwd = ctx.read_only_workspace(stage.id, f"synthesize_{lead}")
                artifact = ctx.call_read_only(
                    lead,
                    _synthesize_prompt(ctx.task, stage, proposals, previous_artifacts),
                    cwd,
                    stage.timeout_s,
                ).strip()
                if not artifact:
                    raise AgentExecutionError(lead, "empty synthesized artifact")
        except (AgentExecutionError, WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                proposals=proposals,
                reason=str(exc),
                verification=verification,
            )
    else:
        try:
            cwd = ctx.read_only_workspace(stage.id, f"produce_{lead}")
            artifact = ctx.call_read_only(
                lead,
                _propose_prompt(ctx.task, stage, previous_artifacts),
                cwd,
                stage.timeout_s,
            ).strip()
            if not artifact:
                raise AgentExecutionError(lead, "empty stage artifact")
            proposals.append({"member": lead, "text": artifact})
        except (AgentExecutionError, WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                reason=str(exc),
                verification=verification,
            )
    _write_stage_artifact(ctx.run_dir, stage.id, artifact)

    rounds: list[dict[str, Any]] = []
    peer_notes = ""
    stale_signatures = 0
    previous_signature = ""
    previous_blocking_signature = ""
    stale_blocking = 0
    last_ballots: list[Ballot] = []
    last_findings: list[dict[str, Any]] = []
    last_reason = ""

    for round_num in range(1, stage.max_rounds + 1):
        ballots: list[Ballot] = []
        try:
            for reviewer in stage.reviewers:
                cwd = ctx.read_only_workspace(stage.id, f"r{round_num}_{reviewer}")
                raw = ctx.call_read_only(
                    reviewer,
                    _review_prompt(
                        ctx.task,
                        stage,
                        artifact,
                        round_num,
                        peer_notes if round_num > 1 else "",
                    ),
                    cwd,
                    stage.timeout_s,
                )
                ballots.append(parse_ballot_from_text(reviewer, stage.phase, round_num, raw))
        except (AgentExecutionError, WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                proposals=proposals,
                rounds=rounds,
                findings=_findings_for_round(last_ballots),
                reason=str(exc),
                verification=verification,
            )
        last_ballots = ballots
        decision, scoring = _decision_from_ballots(ballots, stage)
        findings = _findings_for_round(ballots)
        last_findings = findings
        last_reason = decision.reason
        artifact_digest = _digest(artifact)
        round_record = {
            "round": round_num,
            "artifact_digest": artifact_digest,
            "verdict": decision.verdict,
            "consensus_reached": decision.consensus_reached,
            "execution_failed": decision.execution_failed,
            "reason": decision.reason,
            "approval_ratio": decision.approval_ratio,
            "blocking_count": decision.blocking_count,
            "ballots": [b.to_dict() for b in ballots],
            "findings": findings,
            "scoring": scoring,
        }
        rounds.append(round_record)
        stage_dir = _stage_dir(ctx.run_dir, stage.id)
        (stage_dir / f"round_{round_num}.json").write_text(
            json.dumps(round_record, indent=2),
            encoding="utf-8",
        )

        if decision.consensus_reached:
            return _stage_result(
                stage,
                status="completed",
                artifact=artifact,
                proposals=proposals,
                rounds=rounds,
                findings=findings,
                reason=decision.reason,
                resolution="consensus",
                verification=verification,
            )
        if decision.execution_failed:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                proposals=proposals,
                rounds=rounds,
                findings=findings,
                reason=f"Review execution failed closed: {decision.reason}",
                verification=verification,
            )

        signature = (
            artifact_digest
            + "|"
            + json.dumps(
                sorted(f"{f['member_id']}:{f['finding_id']}:{f['rationale']}" for f in findings)
            )
        )
        if signature == previous_signature:
            stale_signatures += 1
        else:
            stale_signatures = 0
        previous_signature = signature
        blocking_sig = _blocking_signature(findings)
        if blocking_sig != "[]" and blocking_sig == previous_blocking_signature:
            stale_blocking += 1
        else:
            stale_blocking = 0
        previous_blocking_signature = blocking_sig

        if round_num >= stage.max_rounds:
            return _resolve_exhaustion(
                ctx,
                stage,
                artifact=artifact,
                ballots=ballots,
                findings=findings,
                proposals=proposals,
                rounds=rounds,
                previous_artifacts=previous_artifacts,
                reason=(
                    f"Consensus not reached after {round_num}/{stage.max_rounds} round(s): "
                    f"{decision.reason}"
                ),
                verification=verification,
            )
        if (
            stale_signatures >= ctx.config.stagnation_rounds
            or stale_blocking >= ctx.config.stagnation_rounds
        ):
            return _resolve_exhaustion(
                ctx,
                stage,
                artifact=artifact,
                ballots=ballots,
                findings=findings,
                proposals=proposals,
                rounds=rounds,
                previous_artifacts=previous_artifacts,
                reason=(
                    "Debate stagnated: the artifact or the blocking findings did not change "
                    f"across rounds ({decision.reason})."
                ),
                verification=verification,
            )

        peer_notes = _ballots_notes(ballots)
        try:
            cwd = ctx.read_only_workspace(stage.id, f"revise_r{round_num}_{lead}")
            revised = ctx.call_read_only(
                lead,
                _revise_prompt(ctx.task, stage, artifact, ballots, previous_artifacts),
                cwd,
                stage.timeout_s,
            ).strip()
            if not revised:
                raise AgentExecutionError(lead, "empty revision")
        except (AgentExecutionError, WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                proposals=proposals,
                rounds=rounds,
                findings=findings,
                reason=str(exc),
                verification=verification,
            )
        if _digest(revised) == artifact_digest:
            return _resolve_exhaustion(
                ctx,
                stage,
                artifact=artifact,
                ballots=ballots,
                findings=findings,
                proposals=proposals,
                rounds=rounds,
                previous_artifacts=previous_artifacts,
                reason=(
                    "Debate stagnated: the lead returned an unchanged artifact after review; "
                    "refusing to re-review an unchanged candidate."
                ),
                verification=verification,
            )
        artifact = revised
        _write_stage_artifact(ctx.run_dir, stage.id, artifact)

    return _resolve_exhaustion(
        ctx,
        stage,
        artifact=artifact,
        ballots=last_ballots,
        findings=last_findings,
        proposals=proposals,
        rounds=rounds,
        previous_artifacts=previous_artifacts,
        reason=f"Consensus not reached: {last_reason}",
        verification=verification,
    )


def _resolve_build_exhaustion(
    ctx: _WorkflowContext,
    stage: StageSpec,
    worktree: Path,
    baseline_fingerprint: str,
    *,
    manifest_digest: str,
    writer_summary: str,
    **kwargs: Any,
) -> dict[str, Any]:
    result = _resolve_exhaustion(ctx, stage, build=True, writer_cwd=worktree, **kwargs)
    if result.get("status") == "completed":
        return _finalize_build_candidate(
            ctx,
            stage,
            worktree,
            baseline_fingerprint,
            result,
            manifest_digest=manifest_digest,
            writer_summary=writer_summary,
        )
    return result


def _run_build_stage(
    ctx: _WorkflowContext,
    stage: StageSpec,
    previous_artifacts: dict[str, str],
) -> dict[str, Any]:
    """Build in an isolated detached worktree; apply to the live tree only on success.

    The user's live working tree (including pre-existing uncommitted edits) is never
    written by the builder. Application is guarded by a before/after workspace
    fingerprint so concurrent human edits are never clobbered.
    """
    baseline_fingerprint = _tree_fingerprint(ctx.root, exclude_roots=_state_exclusions(ctx))
    worktree_path = ctx.run_dir / "worktrees" / stage.id
    try:
        worktree = _prepare_build_worktree(ctx.root, worktree_path, ctx.config.base_ref)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return _stage_result(
            stage,
            status="paused",
            reason=(
                "Build stage cannot start: isolated worktree preparation failed "
                f"(a committed base ref is required): {exc}"
            ),
        )
    result = _run_build_stage_rounds(ctx, stage, previous_artifacts, worktree, baseline_fingerprint)
    if result.get("status") != "completed":
        result["worktree"] = str(worktree)
    return result


def _run_build_stage_rounds(
    ctx: _WorkflowContext,
    stage: StageSpec,
    previous_artifacts: dict[str, str],
    worktree: Path,
    baseline_fingerprint: str,
) -> dict[str, Any]:
    builder = stage.producers[0]
    reviewers = stage.reviewers
    plan_artifact = previous_artifacts.get("plan", "")
    rounds: list[dict[str, Any]] = []
    previous_signature = ""
    stale_signatures = 0
    previous_blocking_signature = ""
    stale_blocking = 0
    last_ballots: list[Ballot] = []
    last_findings: list[dict[str, Any]] = []
    last_receipt: dict[str, Any] = {}
    last_summary = ""
    findings_text = ""
    artifact = ""

    for round_num in range(1, stage.max_rounds + 1):
        try:
            prompt = _build_prompt(
                ctx.task,
                stage,
                plan_artifact,
                previous_artifacts,
                findings_text=findings_text,
                round_num=round_num,
            )
            summary = ctx.call_writer(builder, prompt, stage.timeout_s, cwd=worktree)
            last_summary = summary
        except (AgentExecutionError, WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                rounds=rounds,
                findings=last_findings,
                reason=f"Build round {round_num} failed: {exc}",
            )

        if not capture_git_diff(worktree, ctx.config.base_ref).strip():
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                rounds=rounds,
                findings=last_findings,
                reason=(
                    f"Build round {round_num} produced no authorized diff against "
                    f"{ctx.config.base_ref}; refusing to review an empty candidate."
                ),
            )

        # Reserve the reviewer calls up front so the engine cannot exceed the workflow budget.
        try:
            ctx.budget.consume(len(reviewers))
        except (WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                rounds=rounds,
                findings=last_findings,
                reason=f"Build review budget gate: {exc}",
            )

        spec = QuorumSpec(
            members=list(reviewers),
            policy=stage.policy,
            max_review_rounds=1,
            timeout_s=stage.timeout_s,
        )
        try:
            review = run_quorum_review(
                worktree,
                spec,
                base_ref=ctx.config.base_ref,
                builder=builder,
                phase="build",
                conversation_id=f"{ctx.run_id}:{stage.id}",
                attempt_id=f"wfw_{ctx.run_id}_{stage.id}_r{round_num}",
                state_root=ctx.state_root,
                expected_manifest_digest="",
                cancel_event=ctx.cancel_event,
                invoker=ctx.invoker,
                serial_reviewers=ctx.config.serial_reviewers,
                progress=lambda p: ctx.emit_progress(
                    {**p, "step": "build_review", "stage": stage.id}
                ),
            )
        except Exception as exc:
            # run_quorum_review raises ValueError when there are no authorized changes.
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                rounds=rounds,
                findings=last_findings,
                reason=f"Build review could not run: {exc}",
            )
        receipt = review.receipt
        decision = review.decision
        last_receipt = receipt
        artifact = str(receipt.get("candidate_manifest_digest") or "")
        ballots = review.ballots_by_round[-1] if review.ballots_by_round else []
        last_ballots = ballots
        findings = receipt.get("findings") or []
        if ballots and not findings:
            findings = _findings_for_round(ballots)
        last_findings = findings
        manifest_digest = str(receipt.get("candidate_manifest_digest") or "")
        round_record = {
            "round": round_num,
            "writer": builder,
            "writer_summary": summary[:4000],
            "manifest_digest": manifest_digest,
            "verdict": decision.verdict if decision else "PAUSED",
            "consensus_reached": bool(decision and decision.consensus_reached),
            "execution_failed": bool(decision.execution_failed) if decision else True,
            "reason": decision.reason if decision else "No review decision",
            "approval_ratio": decision.approval_ratio if decision else 0.0,
            "blocking_count": decision.blocking_count if decision else 0,
            "quorum": _summarize_quorum_receipt(receipt),
            "findings": findings,
        }
        rounds.append(round_record)
        stage_dir = _stage_dir(ctx.run_dir, stage.id)
        (stage_dir / f"round_{round_num}.json").write_text(
            json.dumps(round_record, indent=2),
            encoding="utf-8",
        )

        if decision is None:
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                rounds=rounds,
                findings=findings,
                reason="Quorum review produced no decision.",
            )
        if (
            decision.execution_failed
            or decision.verdict == "PAUSED"
            or review.stale
            or not review.coverage_complete
        ):
            return _stage_result(
                stage,
                status="paused",
                artifact=artifact,
                rounds=rounds,
                findings=findings,
                reason=f"Build review paused (fail-closed): {decision.reason}",
            )
        if decision.consensus_reached:
            result = _stage_result(
                stage,
                status="completed",
                artifact=f"manifest: {manifest_digest}",
                rounds=rounds,
                findings=findings,
                reason=decision.reason,
                resolution="consensus",
            )
            return _finalize_build_candidate(
                ctx,
                stage,
                worktree,
                baseline_fingerprint,
                result,
                manifest_digest=manifest_digest,
                writer_summary=summary,
            )

        signature = (
            manifest_digest
            + "|"
            + json.dumps(sorted(f"{f.get('finding_id')}:{f.get('rationale')}" for f in findings))
        )
        if signature == previous_signature:
            stale_signatures += 1
        else:
            stale_signatures = 0
        previous_signature = signature
        blocking_sig = _blocking_signature(findings)
        if blocking_sig != "[]" and blocking_sig == previous_blocking_signature:
            stale_blocking += 1
        else:
            stale_blocking = 0
        previous_blocking_signature = blocking_sig

        if round_num >= stage.max_rounds:
            return _resolve_build_exhaustion(
                ctx,
                stage,
                worktree,
                baseline_fingerprint,
                manifest_digest=manifest_digest,
                writer_summary=last_summary,
                artifact=artifact,
                ballots=ballots,
                findings=findings,
                proposals=[],
                rounds=rounds,
                previous_artifacts=previous_artifacts,
                reason=(
                    f"Build consensus not reached after {round_num}/{stage.max_rounds} round(s): "
                    f"{decision.reason}"
                ),
                verification=None,
            )
        if (
            stale_signatures >= ctx.config.stagnation_rounds
            or stale_blocking >= ctx.config.stagnation_rounds
        ):
            return _resolve_build_exhaustion(
                ctx,
                stage,
                worktree,
                baseline_fingerprint,
                manifest_digest=manifest_digest,
                writer_summary=last_summary,
                artifact=artifact,
                ballots=ballots,
                findings=findings,
                proposals=[],
                rounds=rounds,
                previous_artifacts=previous_artifacts,
                reason=(
                    "Build debate stagnated: the candidate and blocking findings did not change "
                    f"across rounds ({decision.reason})."
                ),
                verification=None,
            )
        findings_text = _ballots_notes(ballots)

    return _resolve_build_exhaustion(
        ctx,
        stage,
        worktree,
        baseline_fingerprint,
        manifest_digest=artifact,
        writer_summary=last_summary,
        artifact=artifact,
        ballots=last_ballots,
        findings=last_findings,
        proposals=[],
        rounds=rounds,
        previous_artifacts=previous_artifacts,
        reason="Build consensus not reached before the round cap.",
        verification=None,
    )


def _new_workflow_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"wfr-{ts}-{secrets.token_hex(3)}"


def _persist_workflow_state(run_dir: Path, payload: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / "state.json"
    tmp = run_dir / "state.tmp"
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(target)
    if payload.get("status") in {"completed", "completed_with_dissent", "paused", "failed"}:
        (run_dir / "receipt.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _load_resume_state(
    root_path: Path,
    run_id: str,
    base_state: Path,
    cfg: WorkflowConfig,
    clean_task: str,
) -> dict[str, Any]:
    """Load and validate a resumable run. Must be called while holding the writer lease."""
    prior_state = load_workflow_run(root_path, run_id, state_root=base_state)
    if prior_state is None:
        raise ValueError(f"Workflow run not found for resume: {run_id}")
    if prior_state.get("status") not in {"paused", "failed", "running"}:
        raise ValueError("Only paused, failed, or interrupted workflow runs can be resumed")
    expected_digest = _digest(json.dumps(cfg.to_dict(), sort_keys=True))
    if prior_state.get("config_digest") != expected_digest:
        raise ValueError(
            "Workflow config changed since the paused run; resume requires the identical config"
        )
    if str(prior_state.get("task") or "") != clean_task:
        raise ValueError(
            "Workflow task changed since the paused run; resume requires the identical task"
        )
    return prior_state


def run_workflow(
    root: str | Path,
    config: WorkflowConfig,
    task: str,
    *,
    state_root: str | Path | None = None,
    invoker: Invoker = invoke_native_cli,
    writer_invoker: Invoker = invoke_native_cli_write,
    cancel_event: Any = None,
    run_id: str = "",
    resume: bool = False,
    lease_root: str | Path | None = None,
    progress: Any = None,
) -> dict[str, Any]:
    """Run (or resume) an automated multi-agent Quorum workflow and return its persisted state.

    - Holds the engine-level project writer lease for the whole run so no other app
      writer can touch the workspace concurrently (app-wide single-writer invariant).
    - ``resume=True`` continues a paused/failed/interrupted run from its first
      non-completed stage; the config and task must be identical and prior provider
      calls remain charged against the run budget (fail-closed otherwise).
    - ``lease_root`` selects the lease namespace; the desktop service passes its engine
      state root so workflows and normal build jobs share one lock per project.
    """
    root_path = Path(root).resolve()
    if isinstance(config, dict):
        config = workflow_config_from_dict(config)
    cfg = normalize_workflow_config(config)
    clean_task = str(task or "").strip()
    if not clean_task:
        raise ValueError("A workflow task is required")
    repo_id = _repo_storage_key(root_path)
    base_state = Path(state_root).resolve() if state_root else default_quorum_state_root()
    effective_run_id = run_id or _new_workflow_run_id()
    run_dir = base_state / repo_id / effective_run_id

    # Bind cancellation into the default native-CLI invokers so in-flight provider
    # subprocesses are terminated promptly instead of running to their timeout.
    if cancel_event is not None:
        if invoker is invoke_native_cli:
            invoker = functools.partial(invoker, cancel_event=cancel_event)
        if writer_invoker is invoke_native_cli_write:
            writer_invoker = functools.partial(writer_invoker, cancel_event=cancel_event)

    from superqode.desktop_service.ownership import Lease, project_lease_path

    lease_base = Path(lease_root).resolve() if lease_root else base_state
    lease = Lease(project_lease_path(lease_base, root_path))
    try:
        # Read the prior state only after holding the writer lease so a concurrent
        # resume cannot advance the run between our snapshot and execution.
        prior_state = (
            _load_resume_state(root_path, effective_run_id, base_state, cfg, clean_task)
            if resume
            else None
        )
        return _run_workflow_locked(
            root_path=root_path,
            cfg=cfg,
            clean_task=clean_task,
            repo_id=repo_id,
            base_state=base_state,
            effective_run_id=effective_run_id,
            run_dir=run_dir,
            invoker=invoker,
            writer_invoker=writer_invoker,
            cancel_event=cancel_event,
            prior_state=prior_state,
            progress=progress,
        )
    finally:
        lease.close()


def _run_workflow_locked(
    *,
    root_path: Path,
    cfg: WorkflowConfig,
    clean_task: str,
    repo_id: str,
    base_state: Path,
    effective_run_id: str,
    run_dir: Path,
    invoker: Invoker,
    writer_invoker: Invoker,
    cancel_event: Any,
    prior_state: dict[str, Any] | None,
    progress: Any = None,
) -> dict[str, Any]:
    run_dir.mkdir(parents=True, exist_ok=True)
    prior_calls = int(prior_state.get("provider_calls") or 0) if prior_state else 0
    budget = _Budget(cfg, cancel_event, used_calls=prior_calls)
    ctx = _WorkflowContext(
        root=root_path,
        config=cfg,
        task=clean_task,
        run_id=effective_run_id,
        run_dir=run_dir,
        repo_id=repo_id,
        budget=budget,
        state_root=base_state,
        invoker=invoker,
        writer_invoker=writer_invoker,
        cancel_event=cancel_event,
        progress=progress,
    )
    started_at = datetime.now(timezone.utc).isoformat()
    previous_artifacts: dict[str, str] = {}
    if prior_state is not None:
        completed_stages: list[dict[str, Any]] = []
        for record in prior_state.get("stages") or []:
            if record.get("status") != "completed":
                break
            completed_stages.append(record)
        previous_artifacts = {
            str(r.get("id")): str(r.get("artifact") or "")
            for r in completed_stages
            if r.get("artifact")
        }
        payload = dict(prior_state)
        payload["stages"] = completed_stages
        payload["artifacts"] = dict(previous_artifacts)
        payload["status"] = "running"
        payload["reason"] = ""
        payload["outcome"] = ""
        payload["finished_at"] = ""
        payload["unresolved_dissent"] = any(r.get("unresolved_dissent") for r in completed_stages)
        payload["had_dissent"] = any(
            r.get("unresolved_dissent") or r.get("resolution") == "accept_with_dissent"
            for r in completed_stages
        )
        payload["resume_count"] = int(prior_state.get("resume_count") or 0) + 1
        payload["resumed_at"] = started_at
    else:
        payload = {
            "format_version": WORKFLOW_FORMAT_VERSION,
            "run_id": effective_run_id,
            "repo_id": repo_id,
            "created_at": started_at,
            "finished_at": "",
            "status": "running",
            "reason": "",
            "task": clean_task,
            "config": cfg.to_dict(),
            "config_digest": _digest(json.dumps(cfg.to_dict(), sort_keys=True)),
            "provider_calls": 0,
            "max_provider_calls": cfg.max_provider_calls,
            "stages": [],
            "artifacts": {},
            "unresolved_dissent": False,
            "had_dissent": False,
            "outcome": "",
            "resume_count": 0,
        }
    _persist_workflow_state(run_dir, payload)

    cancelled = False
    for stage in cfg.stages:
        if stage.id in previous_artifacts or any(
            r.get("id") == stage.id for r in payload["stages"]
        ):
            continue  # completed before this (resume) attempt
        stage_record: dict[str, Any]
        ctx.emit_progress(
            {
                "step": "stage_start",
                "stage": stage.id,
                "kind": stage.kind,
                "provider_calls": budget.calls,
                "max_provider_calls": cfg.max_provider_calls,
            }
        )
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise WorkflowCancelled("Workflow was cancelled before the stage started.")
            if stage.kind == "build":
                stage_record = _run_build_stage(ctx, stage, previous_artifacts)
            else:
                stage_record = _run_text_stage(ctx, stage, previous_artifacts)
        except (WorkflowBudgetExceeded, WorkflowCancelled) as exc:
            stage_record = _stage_result(stage, status="paused", reason=str(exc))
        except Exception as exc:
            stage_record = _stage_result(
                stage, status="failed", reason=f"Workflow stage error: {exc}"
            )
        payload["provider_calls"] = budget.calls
        payload["stages"].append(stage_record)
        artifact = str(stage_record.get("artifact") or "")
        if artifact:
            previous_artifacts[stage.id] = artifact
            payload["artifacts"][stage.id] = artifact
        if stage_record.get("unresolved_dissent"):
            payload["unresolved_dissent"] = True
        # Dissent means unresolved/blocking dissent or an explicit accept-with-dissent
        # decision — not merely advisory (non-blocking) findings on an approved stage.
        if (
            stage_record.get("unresolved_dissent")
            or stage_record.get("resolution") == "accept_with_dissent"
        ):
            payload["had_dissent"] = True
        if stage_record.get("status") != "completed":
            payload["status"] = "paused" if stage_record.get("status") == "paused" else "failed"
            payload["reason"] = str(stage_record.get("reason") or "")
            _persist_workflow_state(run_dir, payload)
            cancelled = True
            break
        _persist_workflow_state(run_dir, payload)

    if not cancelled:
        payload["status"] = "completed_with_dissent" if payload.get("had_dissent") else "completed"
        payload["outcome"] = (
            "completed_with_recorded_dissent" if payload.get("had_dissent") else "completed"
        )
        payload["reason"] = (
            "All workflow stages reached the configured consensus gate."
            if not payload.get("had_dissent")
            else "All stages completed; dissent is recorded in the workflow receipt."
        )
    payload["finished_at"] = datetime.now(timezone.utc).isoformat()
    _persist_workflow_state(run_dir, payload)
    return payload


def list_workflow_runs(
    root: str | Path,
    *,
    state_root: str | Path | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    root_path = Path(root).resolve()
    repo_id = _repo_storage_key(root_path)
    base_state = Path(state_root).resolve() if state_root else default_quorum_state_root()
    repo_dir = base_state / repo_id
    if not repo_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in repo_dir.glob("wfr-*/state.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        stages = data.get("stages") or []
        items.append(
            {
                "run_id": data.get("run_id") or path.parent.name,
                "status": data.get("status") or "unknown",
                "reason": data.get("reason") or "",
                "created_at": data.get("created_at") or "",
                "finished_at": data.get("finished_at") or "",
                "provider_calls": data.get("provider_calls") or 0,
                "max_provider_calls": data.get("max_provider_calls") or 0,
                "unresolved_dissent": bool(data.get("unresolved_dissent")),
                "task": str(data.get("task") or "")[:300],
                "stages": [
                    {
                        "id": s.get("id"),
                        "status": s.get("status"),
                        "resolution": s.get("resolution"),
                        "reason": s.get("reason"),
                        "rounds": len(s.get("rounds") or []),
                    }
                    for s in stages
                ],
                "state_path": str(path),
            }
        )
    items.sort(
        key=lambda item: (str(item.get("created_at")), str(item.get("run_id"))), reverse=True
    )
    return items[: max(1, int(limit))]


def load_workflow_run(
    root: str | Path,
    run_id: str,
    *,
    state_root: str | Path | None = None,
) -> dict[str, Any] | None:
    root_path = Path(root).resolve()
    repo_id = _repo_storage_key(root_path)
    base_state = Path(state_root).resolve() if state_root else default_quorum_state_root()
    safe_id = "".join(ch if ch.isalnum() or ch in "-_" else "" for ch in str(run_id or ""))
    if not safe_id:
        return None
    path = base_state / repo_id / safe_id / "state.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    data["state_path"] = str(path)
    return data
