"""DuckDuckGo search provider. No API key; used when no keyed provider is ready."""

from __future__ import annotations

import asyncio
import html
import json
import re
import ssl
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import List

from .providers import SearchProvider, SearchResult

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
DEFAULT_TIMEOUT = 15
_RESULT = re.compile(r'<a[^>]*class="result__a"[^>]*href="([^"]*)"[^>]*>([^<]*)</a>', re.DOTALL)
_SNIPPET = re.compile(r'<a[^>]*class="result__snippet"[^>]*>([^<]*)</a>', re.DOTALL)


def parse_html_results(page: str, num_results: int) -> List[SearchResult]:
    results = []
    links = _RESULT.findall(page)
    snippets = _SNIPPET.findall(page)
    for index, (url, title) in enumerate(links[:num_results]):
        if "uddg=" in url:
            try:
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                url = parsed.get("uddg", [url])[0]
            except Exception:
                pass
        snippet = snippets[index] if index < len(snippets) else ""
        results.append(
            SearchResult(
                title=html.unescape(title).strip(),
                url=url,
                snippet=html.unescape(snippet).strip(),
            )
        )
    return results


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
                snippet=data["AbstractText"][:200],
            )
        )
    for topic in data.get("RelatedTopics", [])[: max(0, num_results - len(results))]:
        if isinstance(topic, dict) and topic.get("FirstURL"):
            results.append(
                SearchResult(
                    title=topic.get("Text", "")[:100],
                    url=topic["FirstURL"],
                    snippet=topic.get("Text", "")[:200],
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
            page = response.read().decode("utf-8", errors="replace")
        return parse_html_results(page, num_results)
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
        self, query: str, num_results: int, search_type: str, api_key: str, objective: str = ""
    ) -> List[SearchResult]:
        return await asyncio.get_running_loop().run_in_executor(
            None, lambda: search_sync(query, num_results)
        )
