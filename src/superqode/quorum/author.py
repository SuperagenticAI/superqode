"""Proposal-only blind test authoring (`sq quorum author`) + human approval promotion.

Guardrail: AI agents NEVER write directly over sealed tests or Pact contracts.
They write candidate test files into `.superqode/quorum/proposals/<proposal-id>/`.
A human must explicitly inspect and approve them via `sq quorum seal --approve <id>`
before they are promoted into the repo and added to `.superqode/test-seal.json`.
"""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from superqode.gauge.runners.config import VerifyConfig, load_verify_config
from superqode.gauge.runners.seal import seal_tests

from .adapters import Invoker, invoke_native_cli
from .engine import capture_git_diff

_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


@dataclass
class ProposedFile:
    target_path: str
    content: str
    rationale: str = ""


@dataclass
class TestProposal:
    proposal_id: str
    author_member: str
    proposal_dir: Path
    files: list[ProposedFile] = field(default_factory=list)
    summary: str = ""


def _parse_proposal_json(raw_text: str) -> tuple[list[ProposedFile], str]:
    candidate = raw_text.strip()
    match = _JSON_FENCE.search(candidate)
    if match:
        candidate = match.group(1)
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start : end + 1]

    data = json.loads(candidate)
    if not isinstance(data, dict):
        raise ValueError("Proposal output is not a JSON object")
    files: list[ProposedFile] = []
    for item in data.get("files") or []:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path") or "").strip().lstrip("/")
        if not rel.endswith(".py") or ".." in Path(rel).parts:
            continue
        files.append(
            ProposedFile(
                target_path=rel,
                content=str(item.get("content") or ""),
                rationale=str(item.get("rationale") or ""),
            )
        )
    return files, str(data.get("summary") or "")


def author_blind_tests(
    root: str | Path,
    *,
    author_member: str = "codex",
    focus: str = "selenium,api,contract",
    diff_text: str | None = None,
    base_ref: str = "HEAD",
    timeout_s: int = 180,
    invoker: Invoker = invoke_native_cli,
) -> TestProposal:
    """Ask an independent native CLI to propose real un-mocked tests into a staging proposal dir."""
    from .privacy import require_execution

    root_path = Path(root).resolve()
    require_execution(root_path)
    diff = diff_text if diff_text is not None else capture_git_diff(root_path, base_ref)

    prompt = (
        "You are an independent Blind QA Test Author. Do NOT mock backend services or weaken assertions.\n"
        f"Target test layers: {focus}.\n"
        "Based on the git diff below, propose concrete, repo-owned Python test files only "
        "(e.g., Python Selenium E2E under e2e/, Pact/Contract tests under contracts/, or live API specs).\n"
        "Respond ONLY with a single JSON object:\n"
        "{\n"
        '  "summary": "what real user/API/contract risks these tests catch",\n'
        '  "files": [\n'
        '    {"path": "e2e/test_feature.py", "rationale": "...", "content": "..."}\n'
        "  ]\n"
        "}\n\n"
        f"GIT DIFF:\n```diff\n{diff[:25_000]}\n```\n"
    )

    raw = invoker(author_member, prompt, root_path, timeout_s)
    files, summary = _parse_proposal_json(raw)
    if not files:
        raise ValueError("The agent did not return any Python test files.")

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    proposal_id = f"prop-{ts}-{secrets.token_hex(3)}"
    prop_dir = root_path / ".superqode" / "quorum" / "proposals" / proposal_id
    staged_root = prop_dir / "files"
    staged_root.mkdir(parents=True, exist_ok=True)

    manifest_files: list[dict[str, str]] = []
    for pf in files:
        staged = staged_root / pf.target_path
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text(pf.content, encoding="utf-8")
        manifest_files.append({"path": pf.target_path, "rationale": pf.rationale})

    manifest: dict[str, Any] = {
        "proposal_id": proposal_id,
        "author_member": author_member,
        "focus": focus,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "pending_human_approval",
        "summary": summary,
        "files": manifest_files,
    }
    (prop_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return TestProposal(
        proposal_id=proposal_id,
        author_member=author_member,
        proposal_dir=prop_dir,
        files=files,
        summary=summary,
    )


def approve_proposal(
    root: str | Path,
    proposal_id: str,
    *,
    actor: str = "",
) -> dict[str, Any]:
    """Human-authorized promotion: copies staged proposal files into the repo and updates the test seal."""
    root_path = Path(root).resolve()
    prop_dir = root_path / ".superqode" / "quorum" / "proposals" / proposal_id
    manifest_path = prop_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Proposal not found: {proposal_id}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    staged_root = prop_dir / "files"
    promoted: list[str] = []
    for entry in manifest.get("files") or []:
        rel = str(entry.get("path") or "").strip().lstrip("/")
        if not rel.endswith(".py") or ".." in Path(rel).parts:
            continue
        src = staged_root / rel
        if not src.exists():
            continue
        dest = root_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        promoted.append(rel)

    v_file = root_path / ".superqode" / "verify.yaml"
    patterns = (
        load_verify_config(v_file).preserved_paths
        if v_file.exists()
        else VerifyConfig().preserved_paths
    )
    seal_payload = seal_tests(
        root_path,
        patterns,
        actor=actor,
        note=f"Human approved proposal {proposal_id} ({len(promoted)} file(s))",
    )

    manifest["status"] = "approved"
    manifest["approved_by"] = seal_payload["authorized_by"]
    manifest["approved_at"] = seal_payload["sealed_at"]
    manifest["promoted_files"] = promoted
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "proposal_id": proposal_id,
        "promoted_files": promoted,
        "authorized_by": seal_payload["authorized_by"],
        "sealed_file_count": len(seal_payload["files"]),
    }
