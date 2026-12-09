"""DuckDuckGo search provider. No API key; used when no keyed provider is ready."""

from __future__ import annotations

import asyncio
import html
import json
import ssl
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import List, Optional

from .providers import SearchOptions, SearchProvider, SearchResult

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
DEFAULT_TIMEOUT = 15


def _unwrap_ddg_url(url: str) -> str:
    if "uddg=" in url:
        try:
            parsed = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            return parsed.get("uddg", [url])[0]
        except Exception:
            return url
    return url


class _DDGResultParser(HTMLParser):
    """Parse DuckDuckGo HTML results without losing nested tags (e.g. ``<b>``)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: List[SearchResult] = []
        self._current_url: Optional[str] = None
        self._current_title: List[str] = []
        self._current_snippet: List[str] = []
        self._capture: Optional[str] = None
        self._capture_depth = 0

    def _flush_current(self) -> None:
        if self._current_url is None:
            return
        title = " ".join("".join(self._current_title).split())
        snippet = " ".join("".join(self._current_snippet).split())
        self.results.append(
            SearchResult(
                title=html.unescape(title).strip(),
                url=_unwrap_ddg_url(self._current_url),
                snippet=html.unescape(snippet).strip(),
            )
        )
        self._current_url = None
        self._current_title = []
        self._current_snippet = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if self._capture is not None:
            self._capture_depth += 1
            return
        attrs_dict = dict(attrs)
        classes = set((attrs_dict.get("class") or "").split())
        if tag == "a" and "result__a" in classes:
            self._flush_current()
            self._current_url = attrs_dict.get("href") or ""
            self._capture = "title"
            self._capture_depth = 1
        elif "result__snippet" in classes and self._current_url is not None:
            self._capture = "snippet"
            self._capture_depth = 1

    def handle_endtag(self, tag: str) -> None:
        if self._capture is None:
            return
        self._capture_depth -= 1
        if self._capture_depth <= 0:
            self._capture = None
            self._capture_depth = 0

    def handle_data(self, data: str) -> None:
        if self._capture == "title":
            self._current_title.append(data)
        elif self._capture == "snippet":
            self._current_snippet.append(data)

    def close(self) -> None:
        super().close()
        self._flush_current()


def parse_html_results(page: str, num_results: int) -> List[SearchResult]:
    parser = _DDGResultParser()
    parser.feed(page)
    parser.close()
    return [item for item in parser.results if item.url][:num_results]


def instant_answer(query: str, num_results: int) -> List[SearchResult]:
    encoded = urllib.parse.quote_plus(query)
    url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_redirect=1"
    request = urllib.request.Request(url)
    request.add_header("User-Agent", USER_AGENT)
    with urllib.request.urlopen(
        request, timeout=DEFAULT_TIMEOUT, context=ssl.create_default_context()
    ) as response:
        data = json.loads(response.read().decode("utf-8"))
    results = []
    if data.get("AbstractURL") and data.get("AbstractText"):
        results.append(
            SearchResult(
                title=data.get("Heading", query),
                url=data["AbstractURL"],
                snippet=data["AbstractText"][:400],
            )
        )
    for topic in data.get("RelatedTopics", [])[: max(0, num_results - len(results))]:
        if isinstance(topic, dict) and topic.get("FirstURL"):
            results.append(
                SearchResult(
                    title=topic.get("Text", "")[:100],
                    url=topic["FirstURL"],
                    snippet=topic.get("Text", "")[:300],
                )
            )
    return results


def search_sync(query: str, num_results: int) -> List[SearchResult]:
    try:
        encoded = urllib.parse.quote_plus(query)
        request = urllib.request.Request(f"https://html.duckduckgo.com/html/?q={encoded}")
        request.add_header("User-Agent", USER_AGENT)
        with urllib.request.urlopen(
            request, timeout=DEFAULT_TIMEOUT, context=ssl.create_default_context()
        ) as response:
            status_code = getattr(response, "status", 200)
            page = response.read().decode("utf-8", errors="replace")
        results = [] if status_code == 202 else parse_html_results(page, num_results)
        if results:
            return results
        # Bot-challenge (HTTP 202) or empty HTML page: fall back to Instant Answer API.
        try:
            return instant_answer(query, num_results)
        except Exception:
            return []
    except Exception as exc:
        try:
            return instant_answer(query, num_results)
        except Exception:
            raise exc


@dataclass
class DuckDuckGoProvider(SearchProvider):
    id: str = "duckduckgo"
    label: str = "DuckDuckGo"
    key_envs: tuple[str, ...] = ()
    docs: str = "https://duckduckgo.com"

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
        return await asyncio.get_running_loop().run_in_executor(
            None, lambda: search_sync(query, num_results)
        )
