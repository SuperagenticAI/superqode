"""Web search providers behind the single ``web_search`` tool.

Each provider is a small class with an id, the environment variables that hold
the user's own API key, an optional Python package, and an async ``search``
method (plus an optional ``extract`` method for URL content retrieval). The
registry below is the only place that lists providers, so adding another search
service means adding one module and one registry entry. No harness, prompt, or
tool name changes.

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
import inspect
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

PROVIDER_ENV = "SUPERQODE_WEB_SEARCH_PROVIDER"
AUTO = "auto"
SEARCH_TYPES = ("auto", "fast", "lite", "deep")
# Keyed providers tried by ``auto``, in order. DuckDuckGo is always last.
AUTO_ORDER = ("exa", "parallel", "zai")
FALLBACK = "duckduckgo"


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    published_date: str = ""
    excerpts: tuple[str, ...] = ()


@dataclass(frozen=True)
class SearchOptions:
    """Optional filters and excerpt controls supported by keyed providers."""

    queries: tuple[str, ...] = ()
    include_domains: tuple[str, ...] = ()
    exclude_domains: tuple[str, ...] = ()
    after_date: str = ""
    max_chars_per_result: Optional[int] = None
    max_age_hours: Optional[int] = None

    def has_values(self) -> bool:
        return bool(
            self.queries
            or self.include_domains
            or self.exclude_domains
            or self.after_date
            or self.max_chars_per_result is not None
            or self.max_age_hours is not None
        )


@dataclass
class ExtractedPage:
    """Clean page content extracted by a keyed search provider."""

    url: str
    title: str
    content: str
    provider: str
    published_date: str = ""


class SearchProviderError(RuntimeError):
    """A provider could not answer. The message is safe to show the user."""


def sanitize_error_detail(raw: str, api_key: str = "", limit: int = 180) -> str:
    """Return a concise, key-redacted error detail suitable for notes."""
    text = " ".join((raw or "").split())
    if api_key:
        text = text.replace(api_key, "[redacted]")
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def extract_http_error_detail(response: Any, api_key: str = "") -> str:
    """Best-effort safe error message from a JSON or plain HTTP error body."""
    try:
        payload = response.json()
    except Exception:
        payload = None
    if isinstance(payload, dict):
        for field_name in ("message", "error", "detail", "title"):
            val = payload.get(field_name)
            if isinstance(val, str) and val.strip():
                return sanitize_error_detail(val, api_key)
            if isinstance(val, dict):
                nested = val.get("message") or val.get("detail") or val.get("error")
                if isinstance(nested, str) and nested.strip():
                    return sanitize_error_detail(nested, api_key)
            if isinstance(val, list) and val:
                first = val[0]
                if isinstance(first, dict):
                    msg = first.get("msg") or first.get("message")
                    loc = first.get("loc")
                    if isinstance(msg, str) and msg.strip():
                        prefix = (
                            ".".join(str(part) for part in loc) + ": "
                            if isinstance(loc, list) and loc
                            else ""
                        )
                        return sanitize_error_detail(prefix + msg, api_key)
                elif isinstance(first, str) and first.strip():
                    return sanitize_error_detail(first, api_key)
    return ""


def normalize_date(value: Any) -> str:
    """Normalize an ISO timestamp or YYYY-MM-DD date to YYYY-MM-DD when possible."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
        return raw[:10]
    return raw


@dataclass
class SearchProvider:
    """Base class for one web search service."""

    id: str = ""
    label: str = ""
    key_envs: tuple[str, ...] = ()
    package: str = ""  # pip requirement name, informational
    module: str = ""  # import name for the optional SDK
    sdk_required: bool = False
    supports_extract: bool = False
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
        self,
        query: str,
        num_results: int,
        search_type: str,
        api_key: str,
        objective: str = "",
        *,
        options: Optional[SearchOptions] = None,
    ) -> List[SearchResult]:  # pragma: no cover - interface
        raise NotImplementedError

    async def extract(
        self,
        url: str,
        api_key: str,
        *,
        objective: str = "",
        max_chars: int = 20_000,
    ) -> Optional[ExtractedPage]:
        """Extract clean page content for a URL when supported by the provider."""
        return None


def _registry() -> Dict[str, SearchProvider]:
    from .duckduckgo import DuckDuckGoProvider
    from .exa import ExaProvider
    from .parallel import ParallelProvider
    from .zai import ZaiSearchProvider

    providers = (ExaProvider(), ParallelProvider(), ZaiSearchProvider(), DuckDuckGoProvider())
    return {provider.id: provider for provider in providers}


PROVIDER_IDS = ("exa", "parallel", "zai", "duckduckgo")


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
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".config-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(json.dumps(data, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
        raise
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
        if provider.id == "zai":
            shared = get_local_auth("zai")
            if isinstance(shared, ApiAuth) and shared.key.strip():
                return shared.key.strip(), "~/.superqode/auth.json"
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
        "supports_extract": provider.supports_extract,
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
        if choice in registry and provider_status(registry[choice], overrides, environ)["ready"]:
            return choice
        return FALLBACK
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
# Running a search or URL extraction
# ----------------------------------------------------------------------------


@dataclass
class SearchOutcome:
    provider: str
    results: List[SearchResult]
    notes: List[str] = field(default_factory=list)
    attempted: List[str] = field(default_factory=list)


def _accepts_options(search_fn: Any) -> bool:
    try:
        params = inspect.signature(search_fn).parameters
    except (TypeError, ValueError):
        return False
    return "options" in params or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


async def _call_provider_search(
    provider: SearchProvider,
    query: str,
    num_results: int,
    search_type: str,
    key: str,
    objective: str,
    options: Optional[SearchOptions],
) -> List[SearchResult]:
    if options is not None and options.has_values() and _accepts_options(provider.search):
        return await provider.search(
            query, num_results, search_type, key, objective, options=options
        )
    return await provider.search(query, num_results, search_type, key, objective)


async def run_search(
    query: str,
    num_results: int,
    *,
    requested: Optional[str] = None,
    search_type: str = "auto",
    objective: str = "",
    options: Optional[SearchOptions] = None,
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
            results = await _call_provider_search(
                provider, query, num_results, search_type, key, objective, options
            )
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
            "No Exa, Parallel, or Z.AI key is set, so DuckDuckGo was used. "
            "Run `superqode websearch` to add a key."
        )
    elif candidates:
        notes.append("Fell back to DuckDuckGo.")
    attempted.append(FALLBACK)
    results = await _call_provider_search(
        registry[FALLBACK], query, num_results, search_type, "", objective, options
    )
    return SearchOutcome(FALLBACK, results, notes, attempted)


async def run_extract(
    url: str,
    *,
    objective: str = "",
    max_chars: int = 20_000,
    requested: Optional[str] = None,
    overrides: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> tuple[Optional[ExtractedPage], List[str]]:
    """Extract clean page content via a ready keyed provider (Exa or Parallel).

    Returns ``(page_or_none, notes)``. Never falls back to DuckDuckGo.
    """
    registry = _registry()
    explicit = (requested or "").strip().lower()
    if explicit in ("", AUTO):
        choice, _ = configured_choice(environ)
    else:
        choice = normalize_choice(explicit)

    if choice == AUTO:
        candidates = [pid for pid in AUTO_ORDER if registry[pid].supports_extract]
    elif choice in registry and registry[choice].supports_extract:
        candidates = [choice]
    else:
        return None, []

    notes: List[str] = []
    for provider_id in candidates:
        provider = registry[provider_id]
        key, _source = resolve_key(provider, overrides, environ)
        if provider.needs_key and not key:
            if choice != AUTO:
                notes.append(
                    f"{provider.label} extract was not used: {provider.key_envs[0]} is not set."
                )
            continue
        try:
            page = await provider.extract(
                url, key, objective=objective, max_chars=max(500, max_chars)
            )
        except SearchProviderError as exc:
            notes.append(f"{provider.label} extract failed: {exc}")
            continue
        except Exception as exc:
            notes.append(f"{provider.label} extract failed ({type(exc).__name__}).")
            continue
        if page is not None and page.content.strip():
            return page, notes
        notes.append(f"{provider.label} extract returned empty content.")
    return None, notes
