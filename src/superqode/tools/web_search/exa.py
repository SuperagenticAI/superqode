"""Exa search provider.

Uses the official ``exa-py`` SDK when it is installed, otherwise the documented
REST endpoint (``POST https://api.exa.ai/search``) over httpx, which SuperQode
already depends on. Both paths request highlights and map ``search_type`` to
Exa's ``type`` field (auto, fast, deep).
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any, List

from .providers import SearchProvider, SearchProviderError, SearchResult

EXA_SEARCH_URL = "https://api.exa.ai/search"
_TYPES = {"auto": "auto", "fast": "fast", "deep": "deep"}
_TAGS = re.compile(r"<[^>]+>")


def _snippet(highlights: Any, text: Any) -> str:
    if isinstance(highlights, list) and highlights:
        value = str(highlights[0] or "")
    else:
        value = str(text or "")[:300]
    return _TAGS.sub("", value).strip()


@dataclass
class ExaProvider(SearchProvider):
    id: str = "exa"
    label: str = "Exa"
    key_envs: tuple[str, ...] = ("EXA_API_KEY", "EXA_KEY")
    package: str = "exa-py"
    module: str = "exa_py"
    sdk_required: bool = False
    docs: str = "https://exa.ai/docs/reference/search"
    key_url: str = "https://dashboard.exa.ai/api-keys"

    def request_body(self, query: str, num_results: int, search_type: str) -> dict:
        return {
            "query": query,
            "type": _TYPES.get(search_type, "auto"),
            "numResults": num_results,
            "contents": {"highlights": True},
        }

    async def search(
        self, query: str, num_results: int, search_type: str, api_key: str, objective: str = ""
    ) -> List[SearchResult]:
        if not api_key:
            raise SearchProviderError("EXA_API_KEY is not set")
        if self.sdk_installed():
            return await asyncio.get_running_loop().run_in_executor(
                None, lambda: self._search_sdk(query, num_results, search_type, api_key)
            )
        return await self._search_rest(query, num_results, search_type, api_key)

    def _search_sdk(
        self, query: str, num_results: int, search_type: str, api_key: str
    ) -> List[SearchResult]:
        from exa_py import Exa

        client = Exa(api_key=api_key)
        kind = _TYPES.get(search_type, "auto")
        try:
            response = client.search(
                query, num_results=num_results, type=kind, contents={"highlights": True}
            )
        except TypeError:
            # Older exa-py releases took highlights as a keyword and no type.
            response = client.search(query, num_results=num_results, highlights=True)
        return [
            SearchResult(
                title=getattr(item, "title", "") or "",
                url=getattr(item, "url", "") or "",
                snippet=_snippet(getattr(item, "highlights", None), getattr(item, "text", "")),
            )
            for item in getattr(response, "results", []) or []
            if getattr(item, "url", "")
        ]

    async def _search_rest(
        self, query: str, num_results: int, search_type: str, api_key: str
    ) -> List[SearchResult]:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    EXA_SEARCH_URL,
                    json=self.request_body(query, num_results, search_type),
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Exa ({type(exc).__name__})") from None
        if response.status_code in (401, 403):
            raise SearchProviderError(f"Exa rejected the API key (HTTP {response.status_code})")
        if response.status_code == 429:
            raise SearchProviderError("Exa rate limit reached (HTTP 429)")
        if response.status_code >= 400:
            raise SearchProviderError(f"Exa returned HTTP {response.status_code}")
        data = response.json()
        return [
            SearchResult(
                title=str(item.get("title") or ""),
                url=str(item.get("url") or ""),
                snippet=_snippet(item.get("highlights"), item.get("text")),
            )
            for item in data.get("results", []) or []
            if isinstance(item, dict) and item.get("url")
        ]
