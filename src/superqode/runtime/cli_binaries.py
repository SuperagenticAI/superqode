"""Resolve vendor CLI executables, honoring explicit SuperQode overrides."""

from __future__ import annotations

import os
import shutil


def _resolve(env_var: str, default: str, explicit: str | None = None) -> str | None:
    """An explicit selection never falls back to another executable."""
    selected = explicit or os.getenv(env_var) or default
    return shutil.which(selected)


def grok_binary(explicit: str | None = None) -> str | None:
    """Grok CLI path from ``explicit``, ``SUPERQODE_GROK_BIN`` or ``grok`` on PATH."""
    return _resolve("SUPERQODE_GROK_BIN", "grok", explicit)


def agy_binary(explicit: str | None = None) -> str | None:
    """Antigravity CLI path from ``explicit``, ``SUPERQODE_AGY_BIN`` or ``agy`` on PATH."""
    return _resolve("SUPERQODE_AGY_BIN", "agy", explicit)


def cli_binary(name: str | None) -> str | None:
    """Resolve ``name``, routing ``grok`` and ``agy`` through their overrides."""
    if not name:
        return None
    if name == "grok":
        return grok_binary()
    if name == "agy":
        return agy_binary()
    return shutil.which(name)


__all__ = ["agy_binary", "cli_binary", "grok_binary"]
