"""Z.AI General API Web Search and Web Reader provider.

Calls Z.AI's public General API tool endpoints
(``POST {base}/web_search`` and ``POST {base}/reader``) over httpx using
the user's ``ZAI_API_KEY`` (no extra package required). Defaults to
``https://api.z.ai/api/paas/v4`` and respects ``ZAI_API_BASE`` when set
to a validated General API endpoint (such as ``https://open.bigmodel.cn/api/paas/v4``
for China Mainland). Never routes to restricted GLM Coding Plan endpoints.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional

from superqode.providers.zai import (
    ZAI_INTL_BASE,
    is_coding_plan_endpoint,
    validate_general_endpoint,
)

from .providers import (
    ExtractedPage,
    SearchOptions,
    SearchProvider,
    SearchProviderError,
    SearchResult,
    extract_http_error_detail,
    normalize_date,
)

ZAI_SEARCH_ENGINE = "search-prime"
ZAI_RECENCY_ENV = "SUPERQODE_ZAI_SEARCH_RECENCY"
ZAI_CONTENT_SIZE_ENV = "SUPERQODE_ZAI_SEARCH_CONTENT_SIZE"
ZAI_RECENCY_CHOICES = ("noLimit", "oneDay", "oneWeek", "oneMonth", "oneYear")
ZAI_CONTENT_SIZE_CHOICES = ("high", "medium")
_DEFAULT_TIMEOUT = 30
_MAX_RESULTS = 50
_BLANK_LINES = re.compile(r"\n{3,}")


def normalize_zai_recency(value: str) -> str:
    cleaned = (value or "").strip()
    return cleaned if cleaned in ZAI_RECENCY_CHOICES else "noLimit"


def normalize_zai_content_size(value: str) -> str:
    cleaned = (value or "").strip().lower()
    return cleaned if cleaned in ZAI_CONTENT_SIZE_CHOICES else "high"


def _resolve_base_url() -> str:
    """Resolve Z.AI's General API base URL, never allowing Coding Plan URLs."""
    raw = (os.environ.get("ZAI_API_BASE") or "").strip()
    if not raw:
        try:
            from superqode.auth import ApiAuth, get as get_local_auth

            stored = get_local_auth("zai")
            if isinstance(stored, ApiAuth) and stored.base_url:
                raw = stored.base_url.strip()
        except Exception:
            raw = ""
    if not raw:
        return ZAI_INTL_BASE
    if is_coding_plan_endpoint(raw):
        raise SearchProviderError(
            "ZAI_API_BASE points to a GLM Coding Plan endpoint; "
            "Z.AI Web Search and Reader use the General API (/api/paas/v4)."
        )
    try:
        return validate_general_endpoint(raw)
    except ValueError as exc:
        raise SearchProviderError(str(exc)) from None


def _clean_text(value: Any) -> str:
    text = str(value or "").replace("\r\n", "\n")
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


def _recency_filter(after_date: str) -> str:
    """Map a YYYY-MM-DD floor to Z.AI's documented search_recency_filter enum."""
    normalized = normalize_date(after_date)
    if not normalized:
        return "noLimit"
    try:
        floor = date.fromisoformat(normalized)
    except ValueError:
        return "noLimit"
    delta_days = (date.today() - floor).days
    if delta_days <= 1:
        return "oneDay"
    if delta_days <= 7:
        return "oneWeek"
    if delta_days <= 31:
        return "oneMonth"
    if delta_days <= 366:
        return "oneYear"
    return "noLimit"


def _raise_for_http_status(response: Any, api_key: str) -> None:
    status = response.status_code
    if status < 400:
        return
    if status in (401, 403):
        raise SearchProviderError(
            f"Z.AI rejected the General API key or region pair (HTTP {status})"
        )
    if status == 402:
        raise SearchProviderError(
            "Z.AI General API account balance exhausted or billing required (HTTP 402)"
        )
    if status == 429:
        retry_after = ""
        try:
            retry_after = (response.headers.get("retry-after") or "").strip()
        except Exception:
            pass
        suffix = f"; retry after {retry_after}s" if retry_after else ""
        raise SearchProviderError(f"Z.AI rate limit reached (HTTP 429{suffix})")
    detail = extract_http_error_detail(response, api_key)
    if "1113" in detail or "insufficient balance" in detail.lower():
        raise SearchProviderError(
            "Z.AI General API account has insufficient balance or no active credit package"
        )
    if status in (400, 422) and detail:
        raise SearchProviderError(f"Z.AI rejected the request (HTTP {status}): {detail}")
    if detail:
        raise SearchProviderError(f"Z.AI returned HTTP {status}: {detail}")
    raise SearchProviderError(f"Z.AI returned HTTP {status}")


@dataclass
class ZaiSearchProvider(SearchProvider):
    id: str = "zai"
    label: str = "Z.AI"
    key_envs: tuple[str, ...] = ("ZAI_API_KEY",)
    package: str = ""
    module: str = ""
    sdk_required: bool = False
    supports_extract: bool = True
    docs: str = "https://docs.z.ai/guides/tools/web-search"
    key_url: str = "https://z.ai/manage-apikey/apikey-list"

    def request_body(
        self,
        query: str,
        num_results: int,
        search_type: str,
        objective: str = "",
        options: Optional[SearchOptions] = None,
    ) -> dict:
        effective_query = (
            " ".join(options.queries[:2]) if options and options.queries else query
        ).strip()
        count = max(1, min(int(num_results or 5), _MAX_RESULTS))
        configured_size = normalize_zai_content_size(os.environ.get(ZAI_CONTENT_SIZE_ENV, "high"))
        if (
            options and options.max_chars_per_result and options.max_chars_per_result <= 600
        ) or search_type in {"fast", "lite"}:
            content_size = "medium"
        elif search_type == "deep":
            content_size = "high"
        else:
            content_size = configured_size
        body: Dict[str, Any] = {
            "search_engine": ZAI_SEARCH_ENGINE,
            "search_query": effective_query,
            "count": count,
            "content_size": content_size,
        }
        if options and options.include_domains:
            body["search_domain_filter"] = options.include_domains[0]
        if options and options.after_date:
            body["search_recency_filter"] = _recency_filter(options.after_date)
        else:
            configured_recency = normalize_zai_recency(os.environ.get(ZAI_RECENCY_ENV, "noLimit"))
            if configured_recency != "noLimit":
                body["search_recency_filter"] = configured_recency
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
            raise SearchProviderError("ZAI_API_KEY is not set")
        base_url = _resolve_base_url()
        url = f"{base_url}/web_search"
        try:
            async with httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT) as client:
                response = await client.post(
                    url,
                    json=self.request_body(query, num_results, search_type, objective, options),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Accept-Language": "en-US,en",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Z.AI ({type(exc).__name__})") from None
        _raise_for_http_status(response, api_key)
        try:
            data = response.json()
        except ValueError:
            raise SearchProviderError("Z.AI returned invalid JSON") from None
        if not isinstance(data, dict):
            raise SearchProviderError("Z.AI returned an unexpected response")

        max_chars = options.max_chars_per_result if options else None
        results: List[SearchResult] = []
        for item in data.get("search_result", []) or []:
            if not isinstance(item, dict):
                continue
            link = str(item.get("link") or item.get("url") or "").strip()
            if not link:
                continue
            snippet = _clean_text(item.get("content"))
            if max_chars and len(snippet) > max_chars:
                snippet = snippet[: max_chars - 1].rstrip() + "…"
            results.append(
                SearchResult(
                    title=str(item.get("title") or ""),
                    url=link,
                    snippet=snippet,
                    published_date=normalize_date(item.get("publish_date")),
                    excerpts=((snippet,) if snippet else ()),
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
            raise SearchProviderError("ZAI_API_KEY is not set")
        base_url = _resolve_base_url()
        reader_url = f"{base_url}/reader"
        body: Dict[str, Any] = {
            "url": url,
            "return_format": "markdown",
            "retain_images": False,
            "timeout": 20,
        }
        try:
            async with httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT) as client:
                response = await client.post(
                    reader_url,
                    json=body,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise SearchProviderError(f"could not reach Z.AI ({type(exc).__name__})") from None
        _raise_for_http_status(response, api_key)
        try:
            data = response.json()
        except ValueError:
            raise SearchProviderError("Z.AI returned invalid JSON") from None
        if not isinstance(data, dict):
            return None
        result = data.get("reader_result")
        if not isinstance(result, dict):
            return None
        content = _clean_text(result.get("content") or result.get("description"))
        if not content:
            return None
        if len(content) > max_chars:
            content = content[: max_chars - 1].rstrip() + "…"
        return ExtractedPage(
            url=str(result.get("url") or url),
            title=str(result.get("title") or ""),
            content=content,
            provider=self.id,
        )
