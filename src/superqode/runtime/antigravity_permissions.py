"""Shared Antigravity permissions and policy editor for TUI and macOS desktop.

Reads and atomically updates Antigravity's native settings files:
- Global scope:  ``~/.gemini/antigravity-cli/settings.json``
- Project scope: ``<workspace>/.agents/settings.json``

Both Path A (``antigravity-cli`` subscription loop) and Path B (``agy acp``)
read these exact settings natively, so edits made in SuperQode apply cleanly
to both paths while preserving all unrelated vendor settings keys.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any

AGENT_MODES: tuple[str, ...] = ("default", "auto", "accept-edits", "plan")
TOOL_PERMISSIONS: tuple[str, ...] = (
    "request-review",
    "proceed-in-sandbox",
    "always-proceed",
    "strict",
)
ARTIFACT_POLICIES: tuple[str, ...] = (
    "asks-for-review",
    "always-proceed",
    "request-review",
)
QUEUED_MESSAGE_MODES: tuple[str, ...] = ("queue", "send-immediately")
RULE_BUCKETS: tuple[str, ...] = ("allow", "ask", "deny")

_DEFAULTS: dict[str, Any] = {
    "agentMode": "auto",
    "toolPermission": "request-review",
    "enableTerminalSandbox": False,
    "allowNonWorkspaceAccess": False,
    "artifactReviewPolicy": "asks-for-review",
    "queuedMessages": "queue",
    "disableSlashCommands": False,
}


def settings_path(*, scope: str = "global", workspace: Path | str | None = None) -> Path:
    """Return the native Antigravity settings JSON path for ``global`` or ``project`` scope."""
    normalized = str(scope or "global").strip().lower()
    if normalized == "global":
        override = os.environ.get("SUPERQODE_ANTIGRAVITY_SETTINGS_PATH", "").strip()
        if override:
            return Path(override).expanduser()
        return Path.home() / ".gemini" / "antigravity-cli" / "settings.json"
    if normalized == "project":
        if not workspace:
            raise ValueError("Project scope requires a workspace directory.")
        return Path(workspace).expanduser().resolve() / ".agents" / "settings.json"
    raise ValueError("Scope must be 'global' or 'project'.")


def _load_raw(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"Could not parse Antigravity settings at {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Antigravity settings at {path} must be a JSON object.")
    return data


def _normalize_rules(raw: Any) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {bucket: [] for bucket in RULE_BUCKETS}
    if not isinstance(raw, dict):
        return buckets
    for bucket in RULE_BUCKETS:
        values = raw.get(bucket)
        if isinstance(values, list):
            cleaned = [
                str(item).strip() for item in values if isinstance(item, str) and str(item).strip()
            ]
            buckets[bucket] = list(dict.fromkeys(cleaned))
    return buckets


def _normalize_workspaces(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return list(
        dict.fromkeys(str(item).strip() for item in raw if isinstance(item, str) and item.strip())
    )


def _validate_rule_pattern(pattern: str) -> str:
    cleaned = str(pattern or "").strip()
    if not cleaned or len(cleaned) > 512 or any(ord(c) < 32 for c in cleaned):
        raise ValueError("Enter a single-line permission rule pattern (e.g. command(pytest)).")
    return cleaned


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(data, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_antigravity_permissions(
    workspace: Path | str | None = None,
    *,
    scope: str = "global",
) -> dict[str, Any]:
    """Read Antigravity's normalized permission settings without mutating disk."""
    path = settings_path(scope=scope, workspace=workspace)
    raw = _load_raw(path)
    trusted = _normalize_workspaces(raw.get("trustedWorkspaces"))
    ws_resolved = str(Path(workspace).expanduser().resolve()) if workspace else ""
    rules = _normalize_rules(raw.get("permissions"))

    return {
        "scope": scope.lower(),
        "path": str(path),
        "exists": path.is_file(),
        "agentMode": str(raw.get("agentMode") or _DEFAULTS["agentMode"]),
        "toolPermission": str(raw.get("toolPermission") or _DEFAULTS["toolPermission"]),
        "enableTerminalSandbox": bool(
            raw.get("enableTerminalSandbox", _DEFAULTS["enableTerminalSandbox"])
        ),
        "allowNonWorkspaceAccess": bool(
            raw.get("allowNonWorkspaceAccess", _DEFAULTS["allowNonWorkspaceAccess"])
        ),
        "artifactReviewPolicy": str(
            raw.get("artifactReviewPolicy") or _DEFAULTS["artifactReviewPolicy"]
        ),
        "queuedMessages": str(raw.get("queuedMessages") or _DEFAULTS["queuedMessages"]),
        "disableSlashCommands": bool(
            raw.get("disableSlashCommands", _DEFAULTS["disableSlashCommands"])
        ),
        "trustedWorkspaces": trusted,
        "workspaceTrusted": bool(ws_resolved and ws_resolved in trusted),
        "permissions": rules,
        "choices": {
            "agentMode": list(AGENT_MODES),
            "toolPermission": list(TOOL_PERMISSIONS),
            "artifactReviewPolicy": list(ARTIFACT_POLICIES),
            "queuedMessages": list(QUEUED_MESSAGE_MODES),
            "buckets": list(RULE_BUCKETS),
        },
    }


def update_antigravity_permissions(
    changes: dict[str, Any],
    *,
    workspace: Path | str | None = None,
    scope: str = "global",
) -> dict[str, Any]:
    """Validate and atomically save permission/policy updates to Antigravity's settings.json."""
    if not isinstance(changes, dict):
        raise ValueError("Permission changes must be a JSON object.")
    path = settings_path(scope=scope, workspace=workspace)
    raw = _load_raw(path)

    enum_fields: dict[str, tuple[str, ...]] = {
        "agentMode": AGENT_MODES,
        "toolPermission": TOOL_PERMISSIONS,
        "artifactReviewPolicy": ARTIFACT_POLICIES,
        "queuedMessages": QUEUED_MESSAGE_MODES,
    }
    bool_fields = (
        "enableTerminalSandbox",
        "allowNonWorkspaceAccess",
        "disableSlashCommands",
    )

    for key, allowed in enum_fields.items():
        if key in changes and changes[key] is not None:
            value = str(changes[key]).strip().lower()
            if value not in allowed:
                raise ValueError(f"{key} must be one of: {', '.join(allowed)}")
            raw[key] = value

    for key in bool_fields:
        if key in changes and changes[key] is not None:
            value = changes[key]
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be a boolean.")
            raw[key] = value

    if "trustedWorkspaces" in changes and changes["trustedWorkspaces"] is not None:
        if not isinstance(changes["trustedWorkspaces"], list):
            raise ValueError("trustedWorkspaces must be a list of directory paths.")
        raw["trustedWorkspaces"] = _normalize_workspaces(changes["trustedWorkspaces"])

    if "trustWorkspace" in changes and changes["trustWorkspace"] is not None:
        if not workspace:
            raise ValueError("No active workspace to trust or untrust.")
        ws_resolved = str(Path(workspace).expanduser().resolve())
        trusted = _normalize_workspaces(raw.get("trustedWorkspaces"))
        if bool(changes["trustWorkspace"]):
            if ws_resolved not in trusted:
                trusted.append(ws_resolved)
        else:
            trusted = [item for item in trusted if item != ws_resolved]
        raw["trustedWorkspaces"] = trusted

    rules = _normalize_rules(raw.get("permissions"))
    rules_modified = False

    if "permissions" in changes and changes["permissions"] is not None:
        incoming = changes["permissions"]
        if not isinstance(incoming, dict):
            raise ValueError("permissions must be an object with allow/ask/deny lists.")
        for bucket in RULE_BUCKETS:
            if bucket in incoming:
                if not isinstance(incoming[bucket], list):
                    raise ValueError(f"permissions.{bucket} must be a list.")
                rules[bucket] = list(
                    dict.fromkeys(_validate_rule_pattern(item) for item in incoming[bucket])
                )
        rules_modified = True

    if "addRule" in changes and changes["addRule"] is not None:
        entry = changes["addRule"]
        if not isinstance(entry, dict):
            raise ValueError("addRule must specify bucket and pattern.")
        bucket = str(entry.get("bucket") or "").strip().lower()
        if bucket not in RULE_BUCKETS:
            raise ValueError("Rule bucket must be allow, ask, or deny.")
        pattern = _validate_rule_pattern(str(entry.get("pattern") or ""))
        if pattern not in rules[bucket]:
            rules[bucket].append(pattern)
        rules_modified = True

    if "removeRule" in changes and changes["removeRule"] is not None:
        entry = changes["removeRule"]
        if not isinstance(entry, dict):
            raise ValueError("removeRule must specify bucket and pattern.")
        bucket = str(entry.get("bucket") or "").strip().lower()
        if bucket not in RULE_BUCKETS:
            raise ValueError("Rule bucket must be allow, ask, or deny.")
        pattern = str(entry.get("pattern") or "").strip()
        rules[bucket] = [item for item in rules[bucket] if item != pattern]
        rules_modified = True

    if rules_modified:
        # Preserve existing extra keys inside raw["permissions"] if present.
        existing_perm = (
            dict(raw.get("permissions")) if isinstance(raw.get("permissions"), dict) else {}
        )
        for bucket in RULE_BUCKETS:
            existing_perm[bucket] = rules[bucket]
        raw["permissions"] = existing_perm

    _atomic_write_json(path, raw)
    return read_antigravity_permissions(workspace=workspace, scope=scope)


def format_permissions_summary(snapshot: dict[str, Any]) -> str:
    """Format a readable plain-text summary of Antigravity permission settings."""
    rules = snapshot.get("permissions") or {}
    lines = [
        f"Antigravity permissions ({snapshot.get('scope', 'global')}): {snapshot.get('path', '')}",
        f"  agentMode:               {snapshot.get('agentMode')}",
        f"  toolPermission:          {snapshot.get('toolPermission')}",
        f"  enableTerminalSandbox:   {'on' if snapshot.get('enableTerminalSandbox') else 'off'}",
        f"  allowNonWorkspaceAccess: {'on' if snapshot.get('allowNonWorkspaceAccess') else 'off'}",
        f"  artifactReviewPolicy:    {snapshot.get('artifactReviewPolicy')}",
        f"  queuedMessages:          {snapshot.get('queuedMessages')}",
        f"  workspaceTrusted:        {'yes' if snapshot.get('workspaceTrusted') else 'no'}",
    ]
    for bucket in RULE_BUCKETS:
        items = rules.get(bucket) or []
        lines.append(f"  rules.{bucket:<5}:             {', '.join(items) if items else '(none)'}")
    return "\n".join(lines)


__all__ = [
    "AGENT_MODES",
    "ARTIFACT_POLICIES",
    "QUEUED_MESSAGE_MODES",
    "RULE_BUCKETS",
    "TOOL_PERMISSIONS",
    "format_permissions_summary",
    "read_antigravity_permissions",
    "settings_path",
    "update_antigravity_permissions",
]
