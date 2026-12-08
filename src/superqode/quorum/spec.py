"""Quorum configuration (.superqode/quorum.yaml)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_LENSES = [
    "Correctness, edge cases, and failure modes",
    "API/Pact contract integrity, auth boundaries, and breaking changes",
    "Browser/UI/Mobile regressions, security, and maintainability",
]


@dataclass
class QuorumSpec:
    members: list[str] = field(default_factory=lambda: ["claude", "codex"])
    policy: str = "severity-gated"  # severity-gated | unanimous | majority
    max_review_rounds: int = 2
    verify_config: str = ".superqode/verify.yaml"
    timeout_s: int = 180
    lenses: dict[str, str] = field(default_factory=dict)

    def lens_for(self, member_id: str, index: int) -> str:
        if member_id in self.lenses:
            return self.lenses[member_id]
        return DEFAULT_LENSES[index % len(DEFAULT_LENSES)]


def load_quorum_spec(path: str | Path) -> QuorumSpec:
    file_path = Path(path)
    raw = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {file_path}")
    members = [str(m).strip().lower() for m in (raw.get("members") or []) if str(m).strip()]
    if not members:
        members = ["claude", "codex"]
    lenses_raw = raw.get("lenses")
    lenses = (
        {str(k).lower(): str(v) for k, v in lenses_raw.items()}
        if isinstance(lenses_raw, dict)
        else {}
    )
    return QuorumSpec(
        members=members,
        policy=str(raw.get("policy") or "severity-gated"),
        max_review_rounds=int(raw.get("max_review_rounds", 2)),
        verify_config=str(raw.get("verify_config") or ".superqode/verify.yaml"),
        timeout_s=int(raw.get("timeout_s", 180)),
        lenses=lenses,
    )


def render_starter_quorum_yaml(members: list[str]) -> str:
    chosen = members if members else ["claude", "codex"]
    data: dict[str, Any] = {
        "members": chosen,
        "policy": "severity-gated",
        "max_review_rounds": 2,
        "verify_config": ".superqode/verify.yaml",
        "timeout_s": 180,
        "lenses": {
            member: DEFAULT_LENSES[idx % len(DEFAULT_LENSES)] for idx, member in enumerate(chosen)
        },
    }
    header = (
        "# SuperQode Quorum Config (native CLIs only — zero custom harness, zero auth proxying)\n"
    )
    return header + yaml.safe_dump(data, sort_keys=False)
