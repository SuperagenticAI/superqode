"""Isolated per-SDK runtime probe and 1-click installer under ~/.superqode/runtimes/."""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys

MANAGED_RUNTIMES = {
    "google-adk": {
        "id": "google-adk",
        "name": "Google ADK",
        "package": "google-adk",
        "module": "google.adk",
        "description": "Google Agent Development Kit runtime (requires BYOK Google API key).",
    },
    "pydantic-ai": {
        "id": "pydantic-ai",
        "name": "PydanticAI",
        "package": "pydantic-ai",
        "module": "pydantic_ai",
        "description": "PydanticAI typed agent framework runtime (requires BYOK API key or local model).",
    },
    "openai-agents": {
        "id": "openai-agents",
        "name": "OpenAI Agents SDK",
        "package": "openai-agents",
        "module": "agents",
        "description": "OpenAI Agents SDK runtime (requires BYOK OpenAI API key).",
    },
    "claude-agent-sdk": {
        "id": "claude-agent-sdk",
        "name": "Claude Agent SDK",
        "package": "claude-agent-sdk",
        "module": "claude_agent_sdk",
        "description": "Anthropic Claude Agent SDK runtime (requires BYOK Anthropic API key).",
    },
}


def runtimes_root() -> Path:
    return Path.home() / ".superqode" / "runtimes"


def _venv_python(runtime_id: str) -> Path:
    return runtimes_root() / runtime_id / "bin" / "python"


def managed_site_packages(runtime_id: str) -> Path | None:
    lib_dir = runtimes_root() / runtime_id / "lib"
    if not lib_dir.is_dir():
        return None
    py_ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    exact = lib_dir / py_ver / "site-packages"
    if exact.is_dir():
        return exact
    for candidate in sorted(lib_dir.glob("python*/site-packages")):
        if candidate.is_dir():
            return candidate
    return None


def activate_managed_runtimes() -> list[str]:
    """Append installed managed SDK site-packages to sys.path (after core packages)."""
    added: list[str] = []
    for runtime_id in MANAGED_RUNTIMES:
        sp = managed_site_packages(runtime_id)
        if sp is not None:
            sp_str = str(sp)
            if sp_str not in sys.path:
                sys.path.append(sp_str)
                added.append(sp_str)
    if added:
        importlib.invalidate_caches()
    return added


def _probe_installed(spec: dict) -> tuple[bool, str]:
    activate_managed_runtimes()
    venv_py = _venv_python(spec["id"])
    sp = managed_site_packages(spec["id"])
    if venv_py.is_file() and sp is not None:
        # Verify the module actually exists inside the managed environment
        top_pkg = spec["module"].split(".")[0]
        if (sp / top_pkg).exists() or (sp / f"{top_pkg}.py").exists():
            return True, str(venv_py)
    try:
        if importlib.util.find_spec(spec["module"]) is not None:
            return True, sys.executable
    except ModuleNotFoundError:
        pass
    return False, ""


def status() -> dict:
    rows = []
    for spec in MANAGED_RUNTIMES.values():
        installed, python_path = _probe_installed(spec)
        rows.append(
            {
                **spec,
                "installed": installed,
                "python": python_path,
                "managed_dir": str(runtimes_root() / spec["id"]),
            }
        )
    return {"runtimes": rows}


def install(runtime_id: str) -> dict:
    spec = MANAGED_RUNTIMES.get(runtime_id)
    if not spec:
        raise ValueError(f"Unknown managed runtime: {runtime_id}")
    target = runtimes_root() / runtime_id
    target.parent.mkdir(parents=True, exist_ok=True)
    uv = shutil.which("uv")
    if uv:
        subprocess.run(
            [uv, "venv", "--clear", "--python", sys.executable, str(target)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        subprocess.run(
            [uv, "pip", "install", "--python", str(_venv_python(runtime_id)), spec["package"]],
            check=True,
            capture_output=True,
            text=True,
            timeout=240,
        )
    else:
        subprocess.run(
            [sys.executable, "-m", "venv", "--clear", str(target)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        subprocess.run(
            [str(_venv_python(runtime_id)), "-m", "pip", "install", spec["package"]],
            check=True,
            capture_output=True,
            text=True,
            timeout=240,
        )
    activate_managed_runtimes()
    return status()


def remove(runtime_id: str) -> dict:
    if runtime_id not in MANAGED_RUNTIMES:
        raise ValueError(f"Unknown managed runtime: {runtime_id}")
    sp = managed_site_packages(runtime_id)
    if sp is not None and str(sp) in sys.path:
        sys.path.remove(str(sp))
    target = runtimes_root() / runtime_id
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    importlib.invalidate_caches()
    return status()


def handle(method: str, params: dict) -> dict:
    if method == "runtimes.status":
        return status()
    if method == "runtimes.install":
        return install(str(params.get("id") or ""))
    if method == "runtimes.remove":
        return remove(str(params.get("id") or ""))
    raise ValueError(f"Unknown runtime action: {method}")
