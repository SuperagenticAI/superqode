"""Web search providers behind the single ``web_search`` tool.

Each provider is a small class with an id, the environment variables that hold
the user's own API key, an optional Python package, and an async ``search``
method. The registry below is the only place that lists providers, so adding
another search service means adding one module and one registry entry. No
harness, prompt, or tool name changes.

Selection order for a run:

1. The ``provider`` argument on the tool call, when it names a provider.
2. ``SUPERQODE_WEB_SEARCH_PROVIDER`` (the macOS app sets this for its jobs).
3. ``web_search.provider`` in ``~/.superqode/config.json``.
4. ``auto``: the first keyed provider that is ready (Exa, then Parallel),
   otherwise DuckDuckGo, which needs no key.

Keys are read from the provider's environment variables first, then from the
local credential store (``~/.superqode/auth.json``). Keys are never written to
harness files and never included in status output.
"""

from __future__ import annotations

import importlib.util
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

PROVIDER_ENV = "SUPERQODE_WEB_SEARCH_PROVIDER"
AUTO = "auto"
SEARCH_TYPES = ("auto", "fast", "deep")
# Keyed providers tried by ``auto``, in order. DuckDuckGo is always last.
AUTO_ORDER = ("exa", "parallel")
FALLBACK = "duckduckgo"


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchProviderError(RuntimeError):
    """A provider could not answer. The message is safe to show the user."""


@dataclass
class SearchProvider:
    """Base class for one web search service."""

    id: str = ""
    label: str = ""
    key_envs: tuple[str, ...] = ()
    package: str = ""  # pip requirement name, informational
    module: str = ""  # import name for the optional SDK
    sdk_required: bool = False
    docs: str = ""
    key_url: str = ""

    @property
    def needs_key(self) -> bool:
        return bool(self.key_envs)

    @property
    def credential_id(self) -> str:
        return f"websearch-{self.id}"

    def sdk_installed(self) -> bool:
        if not self.module:
            return False
        try:
            return importlib.util.find_spec(self.module) is not None
        except (ImportError, ValueError):
            return False

    async def search(
        self, query: str, num_results: int, search_type: str, api_key: str, objective: str = ""
    ) -> List[SearchResult]:  # pragma: no cover - interface
        raise NotImplementedError


def _registry() -> Dict[str, SearchProvider]:
    from .duckduckgo import DuckDuckGoProvider
    from .exa import ExaProvider
    from .parallel import ParallelProvider

    providers = (ExaProvider(), ParallelProvider(), DuckDuckGoProvider())
    return {provider.id: provider for provider in providers}


PROVIDER_IDS = ("exa", "parallel", "duckduckgo")


def all_providers() -> Dict[str, SearchProvider]:
    return _registry()


def get_provider(provider_id: str) -> SearchProvider:
    registry = _registry()
    try:
        return registry[provider_id]
    except KeyError:
        raise ValueError(
            "Web search provider must be one of: auto, " + ", ".join(registry)
        ) from None


def normalize_choice(value: Optional[str]) -> str:
    choice = (value or "").strip().lower()
    if not choice:
        return AUTO
    if choice == "ddg":
        choice = FALLBACK
    if choice != AUTO and choice not in PROVIDER_IDS:
        raise ValueError("Web search provider must be one of: auto, " + ", ".join(PROVIDER_IDS))
    return choice


# ----------------------------------------------------------------------------
# Settings and keys
# ----------------------------------------------------------------------------


def user_config_path() -> Path:
    return Path.home() / ".superqode" / "config.json"


def _read_user_config() -> Dict[str, Any]:
    try:
        data = json.loads(user_config_path().read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def saved_choice() -> str:
    section = _read_user_config().get("web_search")
    if isinstance(section, dict):
        try:
            return normalize_choice(str(section.get("provider") or ""))
        except ValueError:
            return AUTO
    return AUTO


def save_choice(choice: str) -> str:
    """Persist the preferred provider in ``~/.superqode/config.json``."""
    choice = normalize_choice(choice)
    path = user_config_path()
    data = _read_user_config()
    section = data.get("web_search") if isinstance(data.get("web_search"), dict) else {}
    section = dict(section)
    section["provider"] = choice
    data["web_search"] = section
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return choice


def configured_choice(environ: Optional[Mapping[str, str]] = None) -> tuple[str, str]:
    """Return ``(choice, source)`` for the user's preferred provider."""
    env = os.environ if environ is None else environ
    raw = (env.get(PROVIDER_ENV) or "").strip()
    if raw:
        try:
            return normalize_choice(raw), PROVIDER_ENV
        except ValueError:
            pass
    choice = saved_choice()
    if choice != AUTO:
        return choice, "~/.superqode/config.json"
    return AUTO, "default"


def resolve_key(
    provider: SearchProvider,
    overrides: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> tuple[str, str]:
    """Return ``(key, source)``. The key is never logged or displayed."""
    if not provider.needs_key:
        return "", ""
    if overrides and overrides.get(provider.id):
        return str(overrides[provider.id]).strip(), "app"
    env = os.environ if environ is None else environ
    for name in provider.key_envs:
        value = (env.get(name) or "").strip()
        if value:
            return value, name
    try:
        from superqode.auth import ApiAuth, get as get_local_auth

        stored = get_local_auth(provider.credential_id)
        if isinstance(stored, ApiAuth) and stored.key.strip():
            return stored.key.strip(), "~/.superqode/auth.json"
    except Exception:
        pass
    return "", ""


def save_key(provider_id: str, key: Optional[str]) -> None:
    """Save or clear a key in the local credential store used by the CLI and TUI."""
    provider = get_provider(provider_id)
    if not provider.needs_key:
        raise ValueError(f"{provider.label} does not use an API key")
    from superqode.auth import ApiAuth, remove as remove_local_auth, set as set_local_auth

    if key is None:
        remove_local_auth(provider.credential_id)
        return
    validate_key(key)
    set_local_auth(provider.credential_id, ApiAuth(key=key.strip()))


def validate_key(key: object) -> str:
    if (
        not isinstance(key, str)
        or not key.strip()
        or len(key) > 16000
        or any(ord(char) < 32 or ord(char) == 127 for char in key)
    ):
        raise ValueError("Enter a nonempty API key without control characters")
    return key.strip()


# ----------------------------------------------------------------------------
# Status
# ----------------------------------------------------------------------------


def provider_status(
    provider: SearchProvider,
    overrides: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    key, source = resolve_key(provider, overrides, environ)
    installed = provider.sdk_installed()
    ready = (not provider.needs_key or bool(key)) and (installed or not provider.sdk_required)
    if not provider.needs_key:
        detail = "No key needed. Used when no other provider is ready."
    elif not key:
        detail = f"Add your {provider.label} API key ({provider.key_envs[0]})."
    elif provider.module and installed:
        detail = f"Key set ({source}). Uses the {provider.package} package."
    elif provider.module:
        detail = f"Key set ({source}). Uses the {provider.label} REST API; {provider.package} is optional."
    else:
        detail = f"Key set ({source}). Uses the {provider.label} REST API."
    return {
        "id": provider.id,
        "label": provider.label,
        "ready": ready,
        "needs_key": provider.needs_key,
        "key_set": bool(key),
        "key_source": source,
        "key_env": provider.key_envs[0] if provider.key_envs else "",
        "package": provider.package,
        "package_installed": installed,
        "package_required": provider.sdk_required,
        "docs": provider.docs,
        "key_url": provider.key_url,
        "detail": detail,
    }


def effective_provider(
    choice: str,
    overrides: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    registry = _registry()
    if choice != AUTO:
        return choice
    for provider_id in AUTO_ORDER:
        if provider_status(registry[provider_id], overrides, environ)["ready"]:
            return provider_id
    return FALLBACK


def status(
    overrides: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
    choice: Optional[str] = None,
) -> Dict[str, Any]:
    """Full web search status for doctor, the TUI, and the macOS app."""
    if choice is None:
        choice, source = configured_choice(environ)
    else:
        choice, source = normalize_choice(choice), "app"
    rows = [provider_status(p, overrides, environ) for p in _registry().values()]
    effective = effective_provider(choice, overrides, environ)
    by_id = {row["id"]: row for row in rows}
    warning = ""
    if choice != AUTO and not by_id[choice]["ready"]:
        warning = (
            f"{by_id[choice]['label']} is selected but not ready: {by_id[choice]['detail']} "
            "Searches will say so and use DuckDuckGo."
        )
    return {
        "selected": choice,
        "selected_source": source,
        "effective": effective,
        "effective_label": by_id[effective]["label"],
        "providers": rows,
        "warning": warning,
        "choices": [AUTO, *PROVIDER_IDS],
    }


# ----------------------------------------------------------------------------
# Running a search
# ----------------------------------------------------------------------------


@dataclass
class SearchOutcome:
    provider: str
    results: List[SearchResult]
    notes: List[str] = field(default_factory=list)
    attempted: List[str] = field(default_factory=list)


async def run_search(
    query: str,
    num_results: int,
    *,
    requested: Optional[str] = None,
    search_type: str = "auto",
    objective: str = "",
    overrides: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
    duckduckgo: Optional[SearchProvider] = None,
) -> SearchOutcome:
    """Search with the chosen provider and explain any fallback in ``notes``.

    DuckDuckGo network errors propagate so the caller can show offline
    guidance. Errors from keyed providers become notes, never silent.
    """
    registry = _registry()
    if duckduckgo is not None:
        registry[FALLBACK] = duckduckgo
    search_type = search_type if search_type in SEARCH_TYPES else "auto"
    explicit = (requested or "").strip().lower()
    if explicit in ("", AUTO):
        choice, _ = configured_choice(environ)
    else:
        choice = normalize_choice(explicit)

    notes: List[str] = []
    attempted: List[str] = []
    if choice == AUTO:
        candidates = list(AUTO_ORDER)
    elif choice == FALLBACK:
        candidates = []
    else:
        candidates = [choice]

    any_ready = False
    for provider_id in candidates:
        provider = registry[provider_id]
        key, _source = resolve_key(provider, overrides, environ)
        if provider.needs_key and not key:
            if choice != AUTO:
                notes.append(f"{provider.label} was not used: {provider.key_envs[0]} is not set.")
            continue
        if provider.sdk_required and not provider.sdk_installed():
            notes.append(
                f"{provider.label} was not used: the {provider.package} package is not installed."
            )
            continue
        any_ready = True
        attempted.append(provider_id)
        try:
            results = await provider.search(query, num_results, search_type, key, objective)
        except SearchProviderError as exc:
            notes.append(f"{provider.label} search failed: {exc}")
            continue
        except Exception as exc:  # never leak keys; keep the class name only
            notes.append(f"{provider.label} search failed ({type(exc).__name__}).")
            continue
        if results:
            return SearchOutcome(provider_id, results, notes, attempted)
        notes.append(f"{provider.label} returned no results.")
        if choice != AUTO:
            return SearchOutcome(provider_id, [], notes, attempted)

    if choice == AUTO and not any_ready:
        notes.append(
            "No Exa or Parallel key is set, so DuckDuckGo was used. "
            "Run `superqode websearch` to add a key."
        )
    elif candidates:
        notes.append("Fell back to DuckDuckGo.")
    attempted.append(FALLBACK)
    results = await registry[FALLBACK].search(query, num_results, search_type, "", objective)
    return SearchOutcome(FALLBACK, results, notes, attempted)
