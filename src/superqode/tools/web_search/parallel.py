"""Parallel search provider.

Calls Parallel's documented Search API (``POST https://api.parallel.ai/v1/search``)
with httpx, so no extra package is needed. ``search_queries`` is required and
``max_results`` lives under ``advanced_settings``. ``search_type`` maps to
Parallel's ``mode``: auto and fast use ``fast`` (the documented default for
agents), deep uses ``advanced``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .providers import SearchProvider, SearchProviderError, SearchResult

PARALLEL_SEARCH_URL = "https://api.parallel.ai/v1/search"
_MODES = {"auto": "fast", "fast": "fast", "deep": "advanced"}


@dataclass
class ParallelProvider(SearchProvider):
    id: str = "parallel"
    label: str = "Parallel"
    key_envs: tuple[str, ...] = ("PARALLEL_API_KEY",)
    package: str = ""
    module: str = ""
    sdk_required: bool = False
    docs: str = "https://docs.parallel.ai/search/search-quickstart"
    key_url: str = "https://platform.parallel.ai"

    def request_body(
        self, query: str, num_results: int, search_type: str, objective: str = ""
    ) -> dict:
        return {
            "objective": (objective or query).strip(),
            "search_queries": [query.strip()],
            "mode": _MODES.get(search_type, "fast"),
            "advanced_settings": {"max_results": num_results},
        }

    async def search(
        self, query: str, num_results: int, search_type: str, api_key: str, objective: str = ""
    ) -> List[SearchResult]:
        import httpx

        if not api_key:
            raise SearchProviderError("PARALLEL_API_KEY is not set")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    PARALLEL_SEARCH_URL,
                    json=self.request_body(query, num_results, search_type, objective),
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Parallel ({type(exc).__name__})") from None
        if response.status_code in (401, 403):
            raise SearchProviderError(
                f"Parallel rejected the API key (HTTP {response.status_code})"
            )
        if response.status_code == 429:
            raise SearchProviderError("Parallel rate limit reached (HTTP 429)")
        if response.status_code >= 400:
            raise SearchProviderError(f"Parallel returned HTTP {response.status_code}")
        data = response.json()
        results: List[SearchResult] = []
        for item in data.get("results", []) or []:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            excerpts = item.get("excerpts") or []
            snippet = str(excerpts[0]) if isinstance(excerpts, list) and excerpts else ""
            results.append(
                SearchResult(
                    title=str(item.get("title") or ""),
                    url=str(item["url"]),
                    snippet=" ".join(snippet.split())[:300],
                )
            )
        return results[:num_results]
