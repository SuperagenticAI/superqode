"""Exa search and content extraction provider.

Uses the official ``exa-py`` SDK when it is installed, otherwise the documented
REST endpoints (``POST https://api.exa.ai/search`` and
``POST https://api.exa.ai/contents``) over httpx, which SuperQode already
depends on. Both paths request highlights (avoiding double-billing with full
text), preserve multi-passage excerpts and publication dates, map
``search_type`` to Exa 3.0's ``type`` field (``auto``, ``lite``, ``deep``), and
wrap errors consistently into ``SearchProviderError`` without leaking keys.
"""

from __future__ import annotations

import asyncio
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
    sanitize_error_detail,
)

EXA_SEARCH_URL = "https://api.exa.ai/search"
EXA_CONTENTS_URL = "https://api.exa.ai/contents"
# Exa 3.0 deprecated ``fast``/``instant`` in favor of ``lite`` for low-latency search.
_TYPES = {"auto": "auto", "fast": "lite", "lite": "lite", "deep": "deep"}
_TAGS = re.compile(r"<[^>]+>")
_BLANK_LINES = re.compile(r"\n{3,}")
_DEFAULT_TIMEOUT = 30
_DEEP_TIMEOUT = 60


def _clean_passage(value: Any) -> str:
    text = _TAGS.sub("", str(value or ""))
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


def _extract_excerpts(
    highlights: Any, text: Any, max_chars: Optional[int] = None
) -> tuple[str, tuple[str, ...]]:
    clean: List[str] = []
    if isinstance(highlights, list):
        for item in highlights:
            passage = _clean_passage(item)
            if passage:
                clean.append(passage)
    if clean:
        joined = "\n...\n".join(clean)
        if max_chars and len(joined) > max_chars:
            joined = joined[: max_chars - 1].rstrip() + "…"
        return joined, tuple(clean)
    fallback = _clean_passage(text)
    limit = max_chars or 1200
    if len(fallback) > limit:
        fallback = fallback[: limit - 1].rstrip() + "…"
    return fallback, ((fallback,) if fallback else ())


def _raise_for_http_status(response: Any, api_key: str) -> None:
    status = response.status_code
    if status < 400:
        return
    if status in (401, 403):
        raise SearchProviderError(f"Exa rejected the API key (HTTP {status})")
    if status == 402:
        raise SearchProviderError("Exa account credits exhausted or billing required (HTTP 402)")
    if status == 429:
        retry_after = ""
        try:
            retry_after = (response.headers.get("retry-after") or "").strip()
        except Exception:
            pass
        suffix = f"; retry after {retry_after}s" if retry_after else ""
        raise SearchProviderError(f"Exa rate limit reached (HTTP 429{suffix})")
    detail = extract_http_error_detail(response, api_key)
    if status in (400, 422) and detail:
        raise SearchProviderError(f"Exa rejected the request (HTTP {status}): {detail}")
    if detail:
        raise SearchProviderError(f"Exa returned HTTP {status}: {detail}")
    raise SearchProviderError(f"Exa returned HTTP {status}")


def _wrap_sdk_exception(exc: Exception, api_key: str) -> SearchProviderError:
    status = getattr(exc, "status_code", None)
    response = getattr(exc, "response", None)
    if status is None and response is not None:
        status = getattr(response, "status_code", None)
    text = str(exc)
    lower = text.lower()
    if status in (401, 403) or "401" in lower or "403" in lower or "unauthorized" in lower:
        code = status or (403 if "403" in lower else 401)
        return SearchProviderError(f"Exa rejected the API key (HTTP {code})")
    if (
        status == 402
        or "402" in lower
        or "insufficient credits" in lower
        or "payment required" in lower
    ):
        return SearchProviderError("Exa account credits exhausted or billing required (HTTP 402)")
    if status == 429 or "429" in lower or "rate limit" in lower:
        return SearchProviderError("Exa rate limit reached (HTTP 429)")
    if isinstance(exc, TimeoutError) or "timed out" in lower or "timeout" in lower:
        return SearchProviderError("could not reach Exa (timeout)")
    if "connection" in lower or "dns" in lower or "name or service" in lower:
        return SearchProviderError(f"could not reach Exa ({type(exc).__name__})")
    detail = sanitize_error_detail(text, api_key)
    if status:
        msg = f"Exa returned HTTP {status}" + (f": {detail}" if detail else "")
        return SearchProviderError(msg)
    if detail:
        return SearchProviderError(f"Exa SDK error ({type(exc).__name__}): {detail}")
    return SearchProviderError(f"Exa SDK error ({type(exc).__name__})")


def _highlights_config(objective: str, options: Optional[SearchOptions]) -> Any:
    cfg: Dict[str, Any] = {}
    if objective.strip():
        cfg["query"] = objective.strip()[:1000]
    if options and options.max_chars_per_result:
        cfg["maxCharacters"] = options.max_chars_per_result
    return cfg if cfg else True


def _contents_config(objective: str, options: Optional[SearchOptions]) -> Dict[str, Any]:
    contents: Dict[str, Any] = {"highlights": _highlights_config(objective, options)}
    if options and options.max_age_hours is not None:
        contents["maxAgeHours"] = max(-1, int(options.max_age_hours))
    return contents


@dataclass
class ExaProvider(SearchProvider):
    id: str = "exa"
    label: str = "Exa"
    key_envs: tuple[str, ...] = ("EXA_API_KEY", "EXA_KEY")
    package: str = "exa-py"
    module: str = "exa_py"
    sdk_required: bool = False
    supports_extract: bool = True
    docs: str = "https://exa.ai/docs/reference/search"
    key_url: str = "https://dashboard.exa.ai/api-keys"

    def request_body(
        self,
        query: str,
        num_results: int,
        search_type: str,
        objective: str = "",
        options: Optional[SearchOptions] = None,
    ) -> dict:
        body: Dict[str, Any] = {
            "query": query,
            "type": _TYPES.get(search_type, "auto"),
            "numResults": num_results,
            "contents": _contents_config(objective, options),
        }
        if options:
            if options.include_domains:
                body["includeDomains"] = list(options.include_domains)
            if options.exclude_domains:
                body["excludeDomains"] = list(options.exclude_domains)
            if options.after_date:
                body["startPublishedDate"] = options.after_date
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
        if not api_key:
            raise SearchProviderError("EXA_API_KEY is not set")
        if self.sdk_installed():
            return await asyncio.get_running_loop().run_in_executor(
                None,
                lambda: self._search_sdk(
                    query, num_results, search_type, api_key, objective, options
                ),
            )
        return await self._search_rest(query, num_results, search_type, api_key, objective, options)

    def _search_sdk(
        self,
        query: str,
        num_results: int,
        search_type: str,
        api_key: str,
        objective: str = "",
        options: Optional[SearchOptions] = None,
    ) -> List[SearchResult]:
        from exa_py import Exa

        client = Exa(api_key=api_key)
        kind = _TYPES.get(search_type, "auto")
        kwargs: Dict[str, Any] = {
            "num_results": num_results,
            "type": kind,
            "contents": _contents_config(objective, options),
        }
        if options:
            if options.include_domains:
                kwargs["include_domains"] = list(options.include_domains)
            if options.exclude_domains:
                kwargs["exclude_domains"] = list(options.exclude_domains)
            if options.after_date:
                kwargs["start_published_date"] = options.after_date
        try:
            try:
                response = client.search(query, **kwargs)
            except TypeError:
                # Older exa-py 1.x releases used search_and_contents(...) for highlights.
                if hasattr(client, "search_and_contents"):
                    response = client.search_and_contents(
                        query, num_results=num_results, highlights=True
                    )
                else:
                    response = client.search(query, num_results=num_results)
        except SearchProviderError:
            raise
        except Exception as exc:
            raise _wrap_sdk_exception(exc, api_key) from None

        max_chars = options.max_chars_per_result if options else None
        results: List[SearchResult] = []
        for item in getattr(response, "results", []) or []:
            url = getattr(item, "url", "") or ""
            if not url:
                continue
            snippet, excerpts = _extract_excerpts(
                getattr(item, "highlights", None),
                getattr(item, "text", ""),
                max_chars=max_chars,
            )
            published = normalize_date(
                getattr(item, "published_date", None) or getattr(item, "publishedDate", None)
            )
            results.append(
                SearchResult(
                    title=getattr(item, "title", "") or "",
                    url=url,
                    snippet=snippet,
                    published_date=published,
                    excerpts=excerpts,
                )
            )
        return results

    async def _search_rest(
        self,
        query: str,
        num_results: int,
        search_type: str,
        api_key: str,
        objective: str = "",
        options: Optional[SearchOptions] = None,
    ) -> List[SearchResult]:
        import httpx

        timeout = _DEEP_TIMEOUT if _TYPES.get(search_type, "auto") == "deep" else _DEFAULT_TIMEOUT
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    EXA_SEARCH_URL,
                    json=self.request_body(query, num_results, search_type, objective, options),
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Exa ({type(exc).__name__})") from None
        _raise_for_http_status(response, api_key)
        try:
            data = response.json()
        except ValueError:
            raise SearchProviderError("Exa returned invalid JSON") from None
        if not isinstance(data, dict):
            raise SearchProviderError("Exa returned an unexpected response")

        max_chars = options.max_chars_per_result if options else None
        results: List[SearchResult] = []
        for item in data.get("results", []) or []:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            snippet, excerpts = _extract_excerpts(
                item.get("highlights"), item.get("text"), max_chars=max_chars
            )
            published = normalize_date(item.get("publishedDate") or item.get("published_date"))
            results.append(
                SearchResult(
                    title=str(item.get("title") or ""),
                    url=str(item.get("url") or ""),
                    snippet=snippet,
                    published_date=published,
                    excerpts=excerpts,
                )
            )
        return results

    async def extract(
        self,
        url: str,
        api_key: str,
        *,
        objective: str = "",
        max_chars: int = 20_000,
    ) -> Optional[ExtractedPage]:
        if not api_key:
            raise SearchProviderError("EXA_API_KEY is not set")
        if self.sdk_installed():
            return await asyncio.get_running_loop().run_in_executor(
                None, lambda: self._extract_sdk(url, api_key, objective, max_chars)
            )
        return await self._extract_rest(url, api_key, objective, max_chars)

    def _extract_sdk(
        self, url: str, api_key: str, objective: str, max_chars: int
    ) -> Optional[ExtractedPage]:
        from exa_py import Exa

        client = Exa(api_key=api_key)
        if not hasattr(client, "get_contents"):
            return None
        kwargs: Dict[str, Any] = (
            {"highlights": {"query": objective.strip()[:1000], "maxCharacters": max_chars}}
            if objective.strip()
            else {"text": {"maxCharacters": max_chars}}
        )
        try:
            try:
                response = client.get_contents([url], **kwargs)
            except TypeError:
                response = client.get_contents([url], text=True)
        except SearchProviderError:
            raise
        except Exception as exc:
            raise _wrap_sdk_exception(exc, api_key) from None

        items = getattr(response, "results", []) or []
        if not items:
            return None
        item = items[0]
        content, _ = _extract_excerpts(
            getattr(item, "highlights", None), getattr(item, "text", ""), max_chars=max_chars
        )
        if not content:
            return None
        return ExtractedPage(
            url=str(getattr(item, "url", "") or url),
            title=str(getattr(item, "title", "") or ""),
            content=content,
            provider=self.id,
            published_date=normalize_date(
                getattr(item, "published_date", None) or getattr(item, "publishedDate", None)
            ),
        )

    async def _extract_rest(
        self, url: str, api_key: str, objective: str, max_chars: int
    ) -> Optional[ExtractedPage]:
        import httpx

        body: Dict[str, Any] = {"urls": [url]}
        if objective.strip():
            body["highlights"] = {"query": objective.strip()[:1000], "maxCharacters": max_chars}
        else:
            body["text"] = {"maxCharacters": max_chars}
        try:
            async with httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT) as client:
                response = await client.post(
                    EXA_CONTENTS_URL,
                    json=body,
                    headers={"x-api-key": api_key, "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Exa ({type(exc).__name__})") from None
        _raise_for_http_status(response, api_key)
        try:
            data = response.json()
        except ValueError:
            raise SearchProviderError("Exa returned invalid JSON") from None
        items = data.get("results", []) if isinstance(data, dict) else []
        if not items or not isinstance(items[0], dict):
            return None
        item = items[0]
        content, _ = _extract_excerpts(
            item.get("highlights"), item.get("text"), max_chars=max_chars
        )
        if not content:
            return None
        return ExtractedPage(
            url=str(item.get("url") or url),
            title=str(item.get("title") or ""),
            content=content,
            provider=self.id,
            published_date=normalize_date(item.get("publishedDate") or item.get("published_date")),
        )
