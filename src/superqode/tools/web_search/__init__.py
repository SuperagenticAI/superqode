"""Provider-based web search used by the ``web_search`` tool."""

from .providers import (
    AUTO,
    PROVIDER_ENV,
    PROVIDER_IDS,
    SearchOutcome,
    SearchProvider,
    SearchProviderError,
    SearchResult,
    configured_choice,
    get_provider,
    normalize_choice,
    all_providers,
    resolve_key,
    run_search,
    save_choice,
    save_key,
    status,
)

__all__ = [
    "AUTO",
    "PROVIDER_ENV",
    "PROVIDER_IDS",
    "SearchOutcome",
    "SearchProvider",
    "SearchProviderError",
    "SearchResult",
    "configured_choice",
    "get_provider",
    "normalize_choice",
    "all_providers",
    "resolve_key",
    "run_search",
    "save_choice",
    "save_key",
    "status",
]
