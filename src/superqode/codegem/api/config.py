"""Offline preferences and per-session context. Importing never installs anything."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

DEFAULTS = dict(
    binary="managed",
    credential="google-provider",
    enabled=True,
    channel="latest",
    update_check="before_job",
    install="on_first_use",
    capabilities=["create", "understand", "files", "research"],
    output_dir=".superqode/codegem/assets",
    max_concurrent_jobs=2,
    max_submissions_per_run=10,
    foreground_timeout_seconds=45,
)
CONTEXT_ENV = "SUPERQODE_CODEGEM_API_CONTEXT"
# Shown to the coding model, including local Gemma. The command is inline so a
# short request such as "generate an image" does not turn into a search for SKILL.md.
MEDIA_INSTRUCTION = (
    "When the user asks for an image, speech, music, video, or research, "
    "call the bash tool once with timeout 300 and this command: "
    'superqode-codegem-api image "THE REQUEST" --out public/image.png. '
    "Replace image with tts, music, video, or research when that is the request. "
    "Do not search the project and do not look for SKILL.md. "
    "The helper runs the Gemini API CLI with the saved AI Studio API key. "
    "If it reports a missing key, stop and say so. Reply with the file path from the JSON."
)


def user_root():
    return Path(
        os.environ.get("SUPERQODE_CODEGEM_API_HOME") or Path.home() / ".superqode/codegem/api"
    ).expanduser()


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {} if default is None else default


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".api-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(value, f, indent=2)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def context():
    value = json.loads(os.environ.get(CONTEXT_ENV, "{}"))
    if not isinstance(value, dict):
        raise ValueError("Invalid CodeGem API session context")
    return value


def resolve(cwd, overrides=None):
    root = Path(cwd).resolve()
    result = dict(DEFAULTS)
    layers = (
        read_json(user_root() / "settings.json"),
        read_json(root / ".superqode/codegem/api.json"),
        overrides or {},
    )
    for index, values in enumerate(layers):
        if not isinstance(values, dict) or set(values) - set(DEFAULTS):
            raise ValueError("Unknown CodeGem API settings")
        values = dict(values)
        # A harness's default-on field must not defeat the user's saved opt-out.
        if index == 2 and values.get("enabled") is True and result["enabled"] is False:
            values.pop("enabled")
        result.update(values)
    if type(result["enabled"]) is not bool:
        raise ValueError("enabled must be true or false")
    if (result["channel"], result["update_check"], result["install"]) != (
        "latest",
        "before_job",
        "on_first_use",
    ):
        raise ValueError(
            "CodeGem API uses latest releases checked before each job and installed on first use"
        )
    for key in ("max_concurrent_jobs", "max_submissions_per_run", "foreground_timeout_seconds"):
        if type(result[key]) is not int or not 1 <= result[key] <= 3600:
            raise ValueError(f"Invalid {key}")
    if result["binary"] != "managed" or result["credential"] != "google-provider":
        raise ValueError("Use the managed CLI and Google provider/environment credential")
    groups = result["capabilities"]
    if not isinstance(groups, list) or set(groups) - {
        "create",
        "understand",
        "files",
        "research",
        "admin",
    }:
        raise ValueError("Invalid API capability groups")
    target = (root / result["output_dir"]).resolve()
    if not target.is_relative_to(root):
        raise ValueError("API output directory must remain inside the project")
    return result


def save_settings(cwd, changes, *, scope="user"):
    path = (
        user_root() / "settings.json"
        if scope == "user"
        else Path(cwd) / ".superqode/codegem/api.json"
    )
    values = {**read_json(path), **changes}
    resolve(cwd, values)
    atomic_json(path, values)
    return resolve(cwd)


def set_enabled(cwd, enabled, *, scope="user"):
    return save_settings(cwd, {"enabled": bool(enabled)}, scope=scope)


def skill_directories(cwd, configured=None, *, enabled=True):
    from superqode.pipy.skills import skill_search_paths

    if configured is not None and len(configured) == 0:
        return ()
    root = Path(cwd).resolve()
    dirs = (
        [((root / Path(p).expanduser()).resolve()) for p in configured]
        if configured is not None
        else [*skill_search_paths(root), root / ".agents/skills"]
    )
    if enabled:
        dirs.append(Path(__file__).parent / "skills")
        current = read_json(user_root() / "current.json")
        if current.get("binary"):
            released = Path(current["binary"]).parent / "skills"
            if released.is_dir():
                dirs.append(released)
    return tuple(dict.fromkeys(dirs))
