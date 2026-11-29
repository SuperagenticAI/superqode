"""Native permissions & policy editors for Codex CLI and Grok CLI.

Edits each vendor's real TOML configuration file atomically (preserving unrelated
sections, keys, and comments, and never touching auth/credential files), so both
the CLI loop and ACP paths honor changes natively:

- Codex: ``~/.codex/config.toml`` (global) and ``<workspace>/.codex/config.toml`` (project)
- Grok:  ``~/.grok/config.toml`` (global) and ``<workspace>/.grok/config.toml`` (project)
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

# Persisted [ui].permission_mode values supported by native grok 1.0.92 config.toml.
GROK_CONFIG_PERMISSION_MODES = ("default", "ask", "auto", "always-approve")
# Runtime --permission-mode CLI flag values accepted by native grok 1.0.92.
GROK_PERMISSION_MODES = (
    "default",
    "acceptEdits",
    "auto",
    "dontAsk",
    "bypassPermissions",
    "plan",
)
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


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(json.dumps(str(item)) for item in value) + "]"
    raise ValueError(f"Unsupported TOML scalar/list type: {type(value).__name__}")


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


def _set_toml_section_key(text: str, section: str, key: str, value: Any | None) -> str:
    """Update, insert, or delete ``key`` inside ``[section]`` while preserving all other TOML."""
    lines = text.splitlines()
    header = f"[{section}]"
    section_start = -1
    section_end = len(lines)
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("["):
            if section_start == -1:
                if stripped == header:
                    section_start = idx
            else:
                section_end = idx
                break

    key_re = re.compile(rf"^\s*{re.escape(key)}\s*=")
    formatted = f"{key} = {_toml_value(value)}" if value is not None else None

    if section_start != -1:
        # Handle single-line or multiline array assignments safely.
        idx = section_start + 1
        while idx < section_end:
            if key_re.match(lines[idx]):
                end_idx = idx
                rhs = lines[idx].split("=", 1)[1].strip()
                if rhs.startswith("[") and not rhs.endswith("]"):
                    while end_idx + 1 < section_end:
                        end_idx += 1
                        if "]" in lines[end_idx]:
                            break
                if formatted is None:
                    del lines[idx : end_idx + 1]
                else:
                    lines[idx : end_idx + 1] = [formatted]
                return ("\n".join(lines).rstrip() + "\n") if lines else ""
            idx += 1
        if formatted is None:
            return text
        insert_at = section_end
        while insert_at > section_start + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines.insert(insert_at, formatted)
        if insert_at + 1 < len(lines) and lines[insert_at + 1].strip().startswith("["):
            lines.insert(insert_at + 1, "")
        return "\n".join(lines).rstrip() + "\n"

    if formatted is None:
        return text

    prefix = "\n".join(lines).rstrip()
    if prefix:
        return f"{prefix}\n\n{header}\n{formatted}\n"
    return f"{header}\n{formatted}\n"


# ---------------------------------------------------------------------------
# Codex config.toml editor
# ---------------------------------------------------------------------------


def codex_config_path(workspace: Path | str | None = None, scope: str = "global") -> Path:
    if scope == "project":
        if not workspace:
            raise ValueError("Project scope requires a workspace directory.")
        return Path(workspace).expanduser().resolve() / ".codex" / "config.toml"
    codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")).expanduser()
    return codex_home / "config.toml"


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

    if text.strip():
        tomllib.loads(text)
    _atomic_write_text(path, text)
    return read_codex_permissions(workspace=workspace, scope=scope)


# ---------------------------------------------------------------------------
# Grok config.toml permissions & policy editor
# ---------------------------------------------------------------------------


def grok_config_path(workspace: Path | str | None = None, scope: str = "global") -> Path:
    if scope == "project":
        if not workspace:
            raise ValueError("Project scope requires a workspace directory.")
        return Path(workspace).expanduser().resolve() / ".grok" / "config.toml"
    grok_home = Path(os.environ.get("GROK_HOME") or (Path.home() / ".grok")).expanduser()
    return grok_home / "config.toml"


# Backwards-compatible alias kept for callers importing the previous symbol name.
grok_settings_path = grok_config_path


def _read_toml_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = tomllib.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def read_grok_permissions(
    workspace: Path | str | None = None, *, scope: str = "global"
) -> dict[str, Any]:
    path = grok_config_path(workspace=workspace, scope=scope)
    data = _read_toml_dict(path)
    ui = data.get("ui") if isinstance(data.get("ui"), dict) else {}
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    perms = data.get("permission") if isinstance(data.get("permission"), dict) else {}

    raw_mode = str(ui.get("permission_mode") or "default").strip()
    if raw_mode == "bypassPermissions":
        raw_mode = "always-approve"
    if raw_mode not in GROK_CONFIG_PERMISSION_MODES:
        raw_mode = "default"

    return {
        "vendor": "grok",
        "scope": scope,
        "path": str(path),
        "exists": path.is_file(),
        "settings": {
            "permission_mode": raw_mode,
            "reasoning_effort": str(models.get("default_reasoning_effort") or ""),
            "allow": _normalize_string_list(perms.get("allow")),
            "deny": _normalize_string_list(perms.get("deny")),
            "ask": _normalize_string_list(perms.get("ask")),
        },
        "choices": {
            "permission_mode": list(GROK_CONFIG_PERMISSION_MODES),
            "reasoning_effort": list(GROK_EFFORT_LEVELS),
        },
    }


def update_grok_permissions(
    changes: dict[str, Any],
    *,
    workspace: Path | str | None = None,
    scope: str = "global",
) -> dict[str, Any]:
    path = grok_config_path(workspace=workspace, scope=scope)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""

    for key, value in changes.items():
        if key == "permission_mode":
            mode = str(value or "default").strip()
            if mode == "bypassPermissions":
                mode = "always-approve"
            if mode not in GROK_CONFIG_PERMISSION_MODES:
                raise ValueError(
                    f"Invalid Grok config permission_mode '{mode}'. "
                    f"Allowed: {', '.join(GROK_CONFIG_PERMISSION_MODES)}"
                )
            text = _set_toml_section_key(text, "ui", "permission_mode", mode)
        elif key == "reasoning_effort":
            eff = str(value or "").strip().lower()
            if eff not in GROK_EFFORT_LEVELS:
                raise ValueError(
                    f"Invalid Grok reasoning_effort '{eff}'. "
                    f"Allowed: {', '.join(v or '(default)' for v in GROK_EFFORT_LEVELS)}"
                )
            text = _set_toml_section_key(text, "models", "default_reasoning_effort", eff or None)
        elif key in {"allow", "deny", "ask"}:
            rules = _normalize_string_list(value)
            text = _set_toml_section_key(text, "permission", key, rules if rules else None)
        else:
            raise ValueError(f"Unsupported Grok policy setting: {key}")

    if text.strip():
        tomllib.loads(text)
    _atomic_write_text(path, text)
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
    "GROK_CONFIG_PERMISSION_MODES",
    "GROK_EFFORT_LEVELS",
    "GROK_PERMISSION_MODES",
    "codex_config_path",
    "grok_config_path",
    "grok_settings_path",
    "read_codex_permissions",
    "read_grok_permissions",
    "read_vendor_permissions",
    "update_codex_permissions",
    "update_grok_permissions",
    "update_vendor_permissions",
]
