"""Native permissions & policy editors for Codex CLI and Grok CLI.

Edits each vendor's real configuration file atomically (preserving unrelated
keys and never touching auth/credential files), so both the CLI loop and ACP
paths honor changes natively:

- Codex: ``~/.codex/config.toml`` (global) and ``<workspace>/.codex/config.toml`` (project)
- Grok:  ``~/.grok/settings.json`` (global) and ``<workspace>/.grok/settings.json`` (project)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import tomllib
from typing import Any

# --- Codex policy constants ---------------------------------------------------

CODEX_APPROVAL_POLICIES = ("on-request", "untrusted", "never")
CODEX_SANDBOX_MODES = ("read-only", "workspace-write", "danger-full-access")
CODEX_EFFORT_LEVELS = ("", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
CODEX_WEB_SEARCH_MODES = ("", "disabled", "cached", "live")

# --- Grok policy constants ----------------------------------------------------

GROK_PERMISSION_MODES = ("default", "acceptEdits", "auto", "dontAsk", "plan")
GROK_EFFORT_LEVELS = ("", "low", "medium", "high", "xhigh")


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        Path(tmp_name).unlink(missing_ok=True)


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = str(item or "").strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


# ---------------------------------------------------------------------------
# Codex config.toml top-level scalar editor (comment & table preserving)
# ---------------------------------------------------------------------------


def codex_config_path(workspace: Path | str | None = None, scope: str = "global") -> Path:
    if scope == "project":
        if not workspace:
            raise ValueError("Project scope requires a workspace directory.")
        return Path(workspace).expanduser().resolve() / ".codex" / "config.toml"
    codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")).expanduser()
    return codex_home / "config.toml"


def _set_toml_top_level_key(text: str, key: str, value: str | None) -> str:
    """Update or insert a top-level string key in TOML while preserving all tables/comments."""
    lines = text.splitlines()
    first_table = len(lines)
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and not stripped.startswith("#"):
            first_table = idx
            break

    key_re = re.compile(rf"^\s*{re.escape(key)}\s*=")
    formatted = f"{key} = {json.dumps(value)}" if value else None

    for idx in range(first_table):
        if key_re.match(lines[idx]):
            if formatted is None:
                del lines[idx]
            else:
                lines[idx] = formatted
            return ("\n".join(lines).rstrip() + "\n") if lines else ""

    if formatted is None:
        return text

    insert_at = first_table
    while insert_at > 0 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, formatted)
    if insert_at + 1 < len(lines) and lines[insert_at + 1].strip().startswith("["):
        lines.insert(insert_at + 1, "")
    return "\n".join(lines).rstrip() + "\n"


def read_codex_permissions(
    workspace: Path | str | None = None, *, scope: str = "global"
) -> dict[str, Any]:
    path = codex_config_path(workspace=workspace, scope=scope)
    data: dict[str, Any] = {}
    exists = path.is_file()
    if exists:
        try:
            loaded = tomllib.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, tomllib.TOMLDecodeError):
            data = {}

    return {
        "vendor": "codex",
        "scope": scope,
        "path": str(path),
        "exists": exists,
        "settings": {
            "approval_policy": str(data.get("approval_policy") or "on-request"),
            "sandbox_mode": str(data.get("sandbox_mode") or "workspace-write"),
            "model_reasoning_effort": str(data.get("model_reasoning_effort") or ""),
            "web_search": str(data.get("web_search") or ""),
        },
        "choices": {
            "approval_policy": list(CODEX_APPROVAL_POLICIES),
            "sandbox_mode": list(CODEX_SANDBOX_MODES),
            "model_reasoning_effort": list(CODEX_EFFORT_LEVELS),
            "web_search": list(CODEX_WEB_SEARCH_MODES),
        },
    }


def update_codex_permissions(
    changes: dict[str, Any],
    *,
    workspace: Path | str | None = None,
    scope: str = "global",
) -> dict[str, Any]:
    path = codex_config_path(workspace=workspace, scope=scope)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""

    validators = {
        "approval_policy": CODEX_APPROVAL_POLICIES,
        "sandbox_mode": CODEX_SANDBOX_MODES,
        "model_reasoning_effort": CODEX_EFFORT_LEVELS,
        "web_search": CODEX_WEB_SEARCH_MODES,
    }
    for key, raw_value in changes.items():
        if key not in validators:
            raise ValueError(f"Unsupported Codex policy setting: {key}")
        value = str(raw_value or "").strip()
        if value not in validators[key]:
            raise ValueError(
                f"Invalid value '{value}' for {key}. Allowed: {', '.join(v or '(default)' for v in validators[key])}"
            )
        text = _set_toml_top_level_key(text, key, value or None)

    # Validate resulting TOML before writing atomically.
    if text.strip():
        tomllib.loads(text)
    _atomic_write_text(path, text)
    return read_codex_permissions(workspace=workspace, scope=scope)


# ---------------------------------------------------------------------------
# Grok settings.json permissions & policy editor
# ---------------------------------------------------------------------------


def grok_settings_path(workspace: Path | str | None = None, scope: str = "global") -> Path:
    if scope == "project":
        if not workspace:
            raise ValueError("Project scope requires a workspace directory.")
        return Path(workspace).expanduser().resolve() / ".grok" / "settings.json"
    grok_home = Path(os.environ.get("GROK_HOME") or (Path.home() / ".grok")).expanduser()
    return grok_home / "settings.json"


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError):
        return {}


def read_grok_permissions(
    workspace: Path | str | None = None, *, scope: str = "global"
) -> dict[str, Any]:
    path = grok_settings_path(workspace=workspace, scope=scope)
    data = _read_json_dict(path)
    perms = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    return {
        "vendor": "grok",
        "scope": scope,
        "path": str(path),
        "exists": path.is_file(),
        "settings": {
            "permission_mode": str(
                data.get("permissionMode") or data.get("permission_mode") or "default"
            ),
            "sandbox": str(data.get("sandbox") or ""),
            "reasoning_effort": str(
                data.get("reasoningEffort") or data.get("reasoning_effort") or ""
            ),
            "disable_web_search": bool(
                data.get("disableWebSearch") or data.get("disable_web_search")
            ),
            "no_memory": bool(data.get("noMemory") or data.get("no_memory")),
            "allow": _normalize_string_list(perms.get("allow")),
            "deny": _normalize_string_list(perms.get("deny")),
        },
        "choices": {
            "permission_mode": list(GROK_PERMISSION_MODES),
            "reasoning_effort": list(GROK_EFFORT_LEVELS),
        },
    }


def update_grok_permissions(
    changes: dict[str, Any],
    *,
    workspace: Path | str | None = None,
    scope: str = "global",
) -> dict[str, Any]:
    path = grok_settings_path(workspace=workspace, scope=scope)
    data = _read_json_dict(path)
    perms = dict(data.get("permissions") or {}) if isinstance(data.get("permissions"), dict) else {}

    for key, value in changes.items():
        if key == "permission_mode":
            mode = str(value or "default").strip()
            if mode not in GROK_PERMISSION_MODES:
                raise ValueError(
                    f"Invalid Grok permission_mode '{mode}'. Allowed: {', '.join(GROK_PERMISSION_MODES)}"
                )
            data["permissionMode"] = mode
        elif key == "sandbox":
            sb = str(value or "").strip()
            if sb:
                data["sandbox"] = sb
            else:
                data.pop("sandbox", None)
        elif key == "reasoning_effort":
            eff = str(value or "").strip()
            if eff not in GROK_EFFORT_LEVELS:
                raise ValueError(
                    f"Invalid Grok reasoning_effort '{eff}'. Allowed: {', '.join(v or '(default)' for v in GROK_EFFORT_LEVELS)}"
                )
            if eff:
                data["reasoningEffort"] = eff
            else:
                data.pop("reasoningEffort", None)
        elif key == "disable_web_search":
            data["disableWebSearch"] = bool(value)
        elif key == "no_memory":
            data["noMemory"] = bool(value)
        elif key in {"allow", "deny"}:
            perms[key] = _normalize_string_list(value)
        else:
            raise ValueError(f"Unsupported Grok policy setting: {key}")

    if perms:
        data["permissions"] = perms
    _atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
    return read_grok_permissions(workspace=workspace, scope=scope)


def read_vendor_permissions(
    vendor: str, *, workspace: Path | str | None = None, scope: str = "global"
) -> dict[str, Any]:
    v = str(vendor or "").strip().lower()
    if v == "antigravity":
        from superqode.runtime.antigravity_permissions import read_antigravity_permissions

        return read_antigravity_permissions(workspace=workspace, scope=scope)
    if v == "codex":
        return read_codex_permissions(workspace=workspace, scope=scope)
    if v == "grok":
        return read_grok_permissions(workspace=workspace, scope=scope)
    raise ValueError(f"Unsupported permissions vendor: {vendor}")


def update_vendor_permissions(
    vendor: str,
    changes: dict[str, Any],
    *,
    workspace: Path | str | None = None,
    scope: str = "global",
) -> dict[str, Any]:
    v = str(vendor or "").strip().lower()
    if v == "antigravity":
        from superqode.runtime.antigravity_permissions import update_antigravity_permissions

        return update_antigravity_permissions(changes, workspace=workspace, scope=scope)
    if v == "codex":
        return update_codex_permissions(changes, workspace=workspace, scope=scope)
    if v == "grok":
        return update_grok_permissions(changes, workspace=workspace, scope=scope)
    raise ValueError(f"Unsupported permissions vendor: {vendor}")


__all__ = [
    "CODEX_APPROVAL_POLICIES",
    "CODEX_EFFORT_LEVELS",
    "CODEX_SANDBOX_MODES",
    "CODEX_WEB_SEARCH_MODES",
    "GROK_EFFORT_LEVELS",
    "GROK_PERMISSION_MODES",
    "codex_config_path",
    "grok_settings_path",
    "read_codex_permissions",
    "read_grok_permissions",
    "read_vendor_permissions",
    "update_codex_permissions",
    "update_grok_permissions",
    "update_vendor_permissions",
]
