"""Parallel search and content extraction provider.

Calls Parallel's documented GA APIs (``POST https://api.parallel.ai/v1/search``
and ``POST https://api.parallel.ai/v1/extract``) with httpx, so no extra
package is needed. ``search_queries`` is required (1-5 queries, each <= 200
chars) and ``max_results``, ``source_policy``, ``fetch_policy``, and
``excerpt_settings`` live under ``advanced_settings``. ``search_type`` maps to
Parallel's ``mode``: ``auto`` and ``fast`` use ``fast``, ``lite`` uses
``turbo``, and ``deep`` uses ``advanced``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .providers import (
    ExtractedPage,
    SearchOptions,
    SearchProvider,
    SearchProviderError,
    SearchResult,
    extract_http_error_detail,
    normalize_date,
)

PARALLEL_SEARCH_URL = "https://api.parallel.ai/v1/search"
PARALLEL_EXTRACT_URL = "https://api.parallel.ai/v1/extract"
_MODES = {"auto": "fast", "fast": "fast", "lite": "turbo", "deep": "advanced"}
_MAX_QUERY_CHARS = 200
_MAX_OBJECTIVE_CHARS = 5000
_MAX_QUERIES = 5
_MIN_FETCH_MAX_AGE_SECONDS = 600
_MIN_EXCERPT_CHARS = 1000
_BLANK_LINES = re.compile(r"\n{3,}")
_DEFAULT_TIMEOUT = 30
_DEEP_TIMEOUT = 45


def _clamp_query(text: str, limit: int = _MAX_QUERY_CHARS) -> str:
    """Keep a Parallel search_query within Parallel's hard 200-char limit."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.strip() or cleaned[:limit]


def _build_search_queries(query: str, options: Optional[SearchOptions]) -> List[str]:
    items: List[str] = []
    if options and options.queries:
        for raw in options.queries:
            clamped = _clamp_query(raw)
            if clamped and clamped not in items:
                items.append(clamped)
            if len(items) >= _MAX_QUERIES:
                break
    if not items:
        clamped = _clamp_query(query)
        if clamped:
            items.append(clamped)
    return items


def _clean_excerpt(value: Any) -> str:
    text = str(value or "").replace("\r\n", "\n")
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


def _raise_for_http_status(response: Any, api_key: str) -> None:
    status = response.status_code
    if status < 400:
        return
    if status in (401, 403):
        raise SearchProviderError(f"Parallel rejected the API key (HTTP {status})")
    if status == 402:
        raise SearchProviderError(
            "Parallel account credits exhausted or billing required (HTTP 402)"
        )
    if status == 429:
        retry_after = ""
        try:
            retry_after = (response.headers.get("retry-after") or "").strip()
        except Exception:
            pass
        suffix = f"; retry after {retry_after}s" if retry_after else ""
        raise SearchProviderError(f"Parallel rate limit reached (HTTP 429{suffix})")
    detail = extract_http_error_detail(response, api_key)
    if status in (400, 422) and detail:
        raise SearchProviderError(f"Parallel rejected the request (HTTP {status}): {detail}")
    if detail:
        raise SearchProviderError(f"Parallel returned HTTP {status}: {detail}")
    raise SearchProviderError(f"Parallel returned HTTP {status}")


@dataclass
class ParallelProvider(SearchProvider):
    id: str = "parallel"
    label: str = "Parallel"
    key_envs: tuple[str, ...] = ("PARALLEL_API_KEY",)
    package: str = ""
    module: str = ""
    sdk_required: bool = False
    supports_extract: bool = True
    docs: str = "https://docs.parallel.ai/search/search-quickstart"
    key_url: str = "https://platform.parallel.ai"

    def request_body(
        self,
        query: str,
        num_results: int,
        search_type: str,
        objective: str = "",
        options: Optional[SearchOptions] = None,
    ) -> dict:
        search_queries = _build_search_queries(query, options)
        effective_objective = (objective or query).strip()[:_MAX_OBJECTIVE_CHARS]
        advanced: Dict[str, Any] = {"max_results": num_results}
        body: Dict[str, Any] = {
            "objective": effective_objective,
            "search_queries": search_queries,
            "mode": _MODES.get(search_type, "fast"),
            "advanced_settings": advanced,
        }
        if options:
            source_policy: Dict[str, Any] = {}
            if options.include_domains:
                source_policy["include_domains"] = list(options.include_domains)
            if options.exclude_domains:
                source_policy["exclude_domains"] = list(options.exclude_domains)
            if options.after_date:
                source_policy["after_date"] = normalize_date(options.after_date)
            if source_policy:
                advanced["source_policy"] = source_policy
            if options.max_chars_per_result:
                api_per_result = max(_MIN_EXCERPT_CHARS, options.max_chars_per_result)
                advanced["excerpt_settings"] = {"max_chars_per_result": api_per_result}
                body["max_chars_total"] = max(
                    _MIN_EXCERPT_CHARS, api_per_result * max(1, num_results)
                )
            if options.max_age_hours is not None and options.max_age_hours >= 0:
                advanced["fetch_policy"] = {
                    "max_age_seconds": max(
                        _MIN_FETCH_MAX_AGE_SECONDS, int(options.max_age_hours) * 3600
                    )
                }
        return body

    async def search(
        self,
        query: str,
        num_results: int,
        search_type: str,
        api_key: str,
        objective: str = "",
        *,
        options: Optional[SearchOptions] = None,
    ) -> List[SearchResult]:
        import httpx

        if not api_key:
            raise SearchProviderError("PARALLEL_API_KEY is not set")
        timeout = (
            _DEEP_TIMEOUT if _MODES.get(search_type, "fast") == "advanced" else _DEFAULT_TIMEOUT
        )
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    PARALLEL_SEARCH_URL,
                    json=self.request_body(query, num_results, search_type, objective, options),
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Parallel ({type(exc).__name__})") from None
        _raise_for_http_status(response, api_key)
        try:
            data = response.json()
        except ValueError:
            raise SearchProviderError("Parallel returned invalid JSON") from None
        if not isinstance(data, dict):
            raise SearchProviderError("Parallel returned an unexpected response")

        max_chars = options.max_chars_per_result if options else None
        results: List[SearchResult] = []
        for item in data.get("results", []) or []:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            raw_excerpts = item.get("excerpts") or []
            clean_excerpts = (
                [c for e in raw_excerpts if (c := _clean_excerpt(e))]
                if isinstance(raw_excerpts, list)
                else []
            )
            snippet = "\n...\n".join(clean_excerpts)
            if max_chars and len(snippet) > max_chars:
                snippet = snippet[: max_chars - 1].rstrip() + "…"
            results.append(
                SearchResult(
                    title=str(item.get("title") or ""),
                    url=str(item["url"]),
                    snippet=snippet,
                    published_date=normalize_date(item.get("publish_date")),
                    excerpts=tuple(clean_excerpts),
                )
            )
        return results[:num_results]

    async def extract(
        self,
        url: str,
        api_key: str,
        *,
        objective: str = "",
        max_chars: int = 20_000,
    ) -> Optional[ExtractedPage]:
        import httpx

        if not api_key:
            raise SearchProviderError("PARALLEL_API_KEY is not set")
        api_max_chars = max(_MIN_EXCERPT_CHARS, max_chars)
        advanced: Dict[str, Any] = {
            "full_content": not bool(objective.strip()),
            "excerpt_settings": {"max_chars_per_result": api_max_chars},
        }
        body: Dict[str, Any] = {
            "urls": [url],
            "max_chars_total": api_max_chars,
            "advanced_settings": advanced,
        }
        if objective.strip():
            body["objective"] = objective.strip()[:_MAX_OBJECTIVE_CHARS]
        try:
            async with httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT) as client:
                response = await client.post(
                    PARALLEL_EXTRACT_URL,
                    json=body,
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Parallel ({type(exc).__name__})") from None
        _raise_for_http_status(response, api_key)
        try:
            data = response.json()
        except ValueError:
            raise SearchProviderError("Parallel returned invalid JSON") from None
        items = data.get("results", []) if isinstance(data, dict) else []
        if not items or not isinstance(items[0], dict):
            return None
        item = items[0]
        full_content = _clean_excerpt(item.get("full_content"))
        excerpts = item.get("excerpts") or []
        excerpt_text = (
            "\n...\n".join(c for e in excerpts if (c := _clean_excerpt(e)))
            if isinstance(excerpts, list)
            else ""
        )
        content = (
            excerpt_text if objective.strip() and excerpt_text else (full_content or excerpt_text)
        )
        if not content:
            return None
        if len(content) > max_chars:
            content = content[: max_chars - 1].rstrip() + "…"
        return ExtractedPage(
            url=str(item.get("url") or url),
            title=str(item.get("title") or ""),
            content=content,
            provider=self.id,
            published_date=normalize_date(item.get("publish_date")),
        )
