"""
Web Tools - Search and Fetch Web Content.

Provides web search and content fetching capabilities for agents:
- Web search with multiple provider support
- URL content fetching with summarization
- HTML to markdown conversion

Features:
- Exa and Parallel search with the user's own API key
- DuckDuckGo search (no API key required)
- Content extraction and summarization
- Configurable result limits
"""

from __future__ import annotations

import asyncio
import gzip
import ipaddress
import json
import re
import ssl
import zlib
import urllib.request
import urllib.error
import urllib.parse
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional
from dataclasses import dataclass

from .base import Tool, ToolResult, ToolContext
from .web_search.providers import SearchOptions, SearchResult


def _is_network_error(exc: BaseException) -> bool:
    """True when an exception indicates missing/blocked network access.

    Lets web tools degrade with actionable guidance (use local search) instead
    of a raw stack-trace-style error when running offline or sandboxed.
    """
    if isinstance(exc, (urllib.error.URLError, ssl.SSLError, TimeoutError, OSError)):
        return True
    # urllib.error.URLError wraps the underlying OSError in .reason.
    reason = getattr(exc, "reason", None)
    if isinstance(reason, OSError):
        return True
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "name or service not known",
            "temporary failure in name resolution",
            "nodename nor servname",
            "network is unreachable",
            "connection refused",
            "timed out",
            "no route to host",
        )
    )


def _context_uses_local_model(ctx: ToolContext) -> bool:
    """Return True when a tool call is running under a local provider."""
    provider = (getattr(ctx, "harness_provider", "") or "").strip().lower()
    runtime = (getattr(ctx, "harness_runtime", "") or "").strip().lower()
    model = (getattr(ctx, "harness_model", "") or "").strip().lower()
    local_markers = (
        "local",
        "ollama",
        "lmstudio",
        "ds4",
        "mlx",
        "llamacpp",
        "llama.cpp",
        "vllm",
        "sglang",
        "tgi",
        "transformers",
    )
    return any(marker in value for value in (provider, runtime, model) for marker in local_markers)


def _looks_like_url(text: str) -> bool:
    parsed = urllib.parse.urlparse(text.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_public_url(url: str) -> bool:
    """True when a URL targets a public internet host safe for cloud extractors."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." in host
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    )


def _string_list(value: Any, limit: int = 20) -> tuple[str, ...]:
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple)):
        items = [str(part).strip() for part in value if str(part).strip()]
    else:
        return ()
    return tuple(items[:limit])


_JS_SHELL_MARKERS = (
    "enable javascript",
    "javascript is required",
    "javascript must be enabled",
    "please turn javascript on",
    "just a moment...",
    "checking your browser",
    "attention required! | cloudflare",
)


def _looks_like_js_shell(raw_html: str, content_type: str, processed_text: str) -> bool:
    if "html" not in (content_type or "").lower():
        return False
    cleaned = processed_text.strip()
    lower = cleaned.lower()
    if any(marker in lower for marker in _JS_SHELL_MARKERS) and len(cleaned) < 1200:
        return True
    return len(raw_html) > 2500 and len(cleaned) < 180


def _should_try_extract_on_error(error: str) -> bool:
    text = (error or "").strip()
    return any(text.startswith(f"HTTP {code}") for code in (401, 403, 406, 429, 451, 503))


# ============================================================================
# HTML Processing Utilities
# ============================================================================


class HTMLToMarkdown(HTMLParser):
    """Convert HTML to Markdown format."""

    def __init__(self):
        super().__init__()
        self._output: List[str] = []
        self._skip_tags = {"script", "style", "head", "meta", "link", "noscript"}
        self._in_skip = False
        self._tag_stack: List[str] = []
        self._list_depth = 0
        self._in_code = False
        self._href = ""

    def handle_starttag(self, tag: str, attrs: List[tuple]):
        tag = tag.lower()
        self._tag_stack.append(tag)

        if tag in self._skip_tags:
            self._in_skip = True
            return

        attrs_dict = dict(attrs)

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(tag[1])
            self._output.append("\n" + "#" * level + " ")
        elif tag == "p":
            self._output.append("\n\n")
        elif tag == "br":
            self._output.append("\n")
        elif tag in ("strong", "b"):
            self._output.append("**")
        elif tag in ("em", "i"):
            self._output.append("*")
        elif tag == "a":
            self._href = attrs_dict.get("href", "")
            self._output.append("[")
        elif tag == "code":
            if self._in_code:
                return
            self._output.append("`")
            self._in_code = True
        elif tag == "pre":
            self._output.append("\n```\n")
            self._in_code = True
        elif tag == "ul":
            self._list_depth += 1
            self._output.append("\n")
        elif tag == "ol":
            self._list_depth += 1
            self._output.append("\n")
        elif tag == "li":
            indent = "  " * (self._list_depth - 1)
            self._output.append(f"{indent}- ")
        elif tag == "blockquote":
            self._output.append("\n> ")
        elif tag == "hr":
            self._output.append("\n---\n")

    def handle_endtag(self, tag: str):
        tag = tag.lower()

        if self._tag_stack and self._tag_stack[-1] == tag:
            self._tag_stack.pop()

        if tag in self._skip_tags:
            self._in_skip = False
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._output.append("\n")
        elif tag == "p":
            self._output.append("\n")
        elif tag in ("strong", "b"):
            self._output.append("**")
        elif tag in ("em", "i"):
            self._output.append("*")
        elif tag == "a":
            if self._href:
                self._output.append(f"]({self._href})")
            else:
                self._output.append("]")
            self._href = ""
        elif tag == "code":
            self._output.append("`")
            self._in_code = False
        elif tag == "pre":
            self._output.append("\n```\n")
            self._in_code = False
        elif tag == "ul" or tag == "ol":
            self._list_depth = max(0, self._list_depth - 1)
            self._output.append("\n")
        elif tag == "li":
            self._output.append("\n")

    def handle_data(self, data: str):
        if self._in_skip:
            return
        text = data.strip() if not self._in_code else data
        if text:
            self._output.append(text)

    def get_markdown(self) -> str:
        """Get the converted markdown."""
        result = "".join(self._output)
        # Clean up extra whitespace
        result = re.sub(r"\n{3,}", "\n\n", result)
        return result.strip()


class TextExtractor(HTMLParser):
    """Extract plain text from HTML."""

    def __init__(self):
        super().__init__()
        self._text: List[str] = []
        self._skip_tags = {"script", "style", "head", "meta", "link", "noscript"}
        self._in_skip = False

    def handle_starttag(self, tag: str, attrs: List[tuple]):
        if tag.lower() in self._skip_tags:
            self._in_skip = True

    def handle_endtag(self, tag: str):
        if tag.lower() in self._skip_tags:
            self._in_skip = False

    def handle_data(self, data: str):
        if not self._in_skip:
            text = data.strip()
            if text:
                self._text.append(text)

    def get_text(self) -> str:
        return "\n".join(self._text)


# ============================================================================
# Web Search Tool
# ============================================================================


class WebSearchTool(Tool):
    """
    Search the web for information.

    Providers are pluggable (see ``superqode.tools.web_search``): Exa and
    Parallel with the user's own API key, and DuckDuckGo with no key. The
    result always names the provider that answered and explains any fallback.
    """

    read_only = True

    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    DEFAULT_TIMEOUT = 15
    MAX_RESULTS = 10
    CLOUD_EXCERPT_CHARS = 1600
    LOCAL_EXCERPT_CHARS = 450

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return """Search the web and return relevant results with excerpts and dates.

Returns a list of search results with titles, URLs, publication dates (when
available), and query-relevant excerpts, and names the search provider used
(Exa, Parallel, or DuckDuckGo). Useful for finding up-to-date documentation,
library releases, code examples, and recent information."""

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Primary search query"},
                "queries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Optional list of 1-5 short keyword queries (3-6 words each, <=200 chars), "
                        "recommended for Parallel alongside objective."
                    ),
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return (default: 5, max: 10)",
                },
                "search_type": {
                    "type": "string",
                    "enum": ["auto", "fast", "lite", "deep"],
                    "description": (
                        "Search depth: auto (balanced), fast/lite (lowest latency), "
                        "deep (comprehensive research)"
                    ),
                },
                "provider": {
                    "type": "string",
                    "enum": ["auto", "exa", "parallel", "zai", "duckduckgo"],
                    "description": (
                        "Search provider. Leave as auto to use the user's chosen provider "
                        "(Exa, Parallel, or Z.AI when a key is set, otherwise DuckDuckGo)."
                    ),
                },
                "objective": {
                    "type": "string",
                    "description": (
                        "Optional natural-language research goal; used by Parallel for ranking "
                        "and by Exa to focus highlights."
                    ),
                },
                "include_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional domains to restrict results to (e.g. ['docs.python.org']).",
                },
                "exclude_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional domains to exclude from results.",
                },
                "after_date": {
                    "type": "string",
                    "description": "Optional YYYY-MM-DD floor to only return fresher results.",
                },
                "max_age_hours": {
                    "type": "integer",
                    "description": (
                        "Optional cache freshness in hours. Set 0 to force a live crawl on Exa; "
                        "positive values set cache max age on Exa and Parallel."
                    ),
                },
            },
            "required": ["query"],
        }

    async def execute(self, args: Dict[str, Any], ctx: ToolContext) -> ToolResult:
        from .web_search.duckduckgo import DuckDuckGoProvider
        from .web_search.providers import run_search

        query = str(args.get("query", "") or "")
        local_model = _context_uses_local_model(ctx)
        max_results = 3 if local_model else self.MAX_RESULTS
        snippet_limit = self.LOCAL_EXCERPT_CHARS if local_model else self.CLOUD_EXCERPT_CHARS
        try:
            requested_count = int(args.get("num_results", 5) or 5)
        except (TypeError, ValueError):
            requested_count = 5
        num_results = max(1, min(requested_count, max_results))
        search_type = str(args.get("search_type", "auto") or "auto")
        provider = str(args.get("provider", "auto") or "auto")
        objective = str(args.get("objective", "") or "")

        queries = _string_list(args.get("queries"), limit=5)
        include_domains = _string_list(args.get("include_domains"), limit=20)
        exclude_domains = _string_list(args.get("exclude_domains"), limit=20)
        after_date = str(args.get("after_date", "") or "").strip()
        raw_max_age = args.get("max_age_hours")
        max_age_hours: Optional[int] = None
        if raw_max_age is not None and raw_max_age != "":
            try:
                max_age_hours = int(raw_max_age)
            except (TypeError, ValueError):
                max_age_hours = None

        options = SearchOptions(
            queries=queries,
            include_domains=include_domains,
            exclude_domains=exclude_domains,
            after_date=after_date,
            max_chars_per_result=snippet_limit,
            max_age_hours=max_age_hours,
        )

        if not query.strip():
            return ToolResult(success=False, output="", error="Search query is required")

        if _looks_like_url(query):
            return ToolResult(
                success=False,
                output="",
                error=(
                    "web_search received a direct URL. Use web_fetch for that URL instead "
                    "and keep max_length small, especially with local models."
                ),
                metadata={"query": query, "looks_like_url": True},
            )

        tool = self

        class _ToolDuckDuckGo(DuckDuckGoProvider):
            async def search(
                self, query, num_results, search_type, api_key, objective="", *, options=None
            ):
                return await tool._search_duckduckgo(query, num_results)

        try:
            outcome = await run_search(
                query,
                num_results,
                requested=provider,
                search_type=search_type,
                objective=objective,
                options=options,
                duckduckgo=_ToolDuckDuckGo(),
            )
        except ValueError as e:
            return ToolResult(success=False, output="", error=str(e))
        except Exception as e:
            if _is_network_error(e):
                return ToolResult(
                    success=False,
                    output="",
                    error=(
                        "web_search is unavailable: no network access "
                        f"({type(e).__name__}). This environment is offline or "
                        "network-restricted. Do not retry web_search. Instead, find "
                        "the answer in the local code: use `repo_search` for a broad "
                        "pass, then `grep`/`code_search`/`read_file`. If a downloaded "
                        "reference repo is configured (SUPERQODE_SEARCH_ROOTS), search "
                        "it by its absolute path."
                    ),
                )
            return ToolResult(success=False, output="", error=f"Search failed: {str(e)}")

        if not outcome.results:
            note_text = "".join(f"\nNote: {note}" for note in outcome.notes)
            return ToolResult(
                success=True,
                output=f"No results found for: {query} (via {outcome.provider}){note_text}",
                metadata={
                    "query": query,
                    "count": 0,
                    "provider": outcome.provider,
                    "notes": outcome.notes,
                    "attempted": outcome.attempted,
                },
            )
        return self._format_results(
            query,
            outcome.results,
            outcome.provider,
            outcome.notes,
            snippet_limit=snippet_limit,
        )

    def _format_results(
        self,
        query: str,
        results: List[SearchResult],
        provider: str,
        notes: Optional[List[str]] = None,
        *,
        snippet_limit: int = CLOUD_EXCERPT_CHARS,
    ) -> ToolResult:
        """Format search results into output string."""
        output_lines = [f"Search results for: {query} (via {provider})"]
        for note in notes or []:
            output_lines.append(f"Note: {note}")
        output_lines.append("")

        for i, result in enumerate(results, 1):
            output_lines.append(f"{i}. {result.title}")
            output_lines.append(f"   URL: {result.url}")
            if result.published_date:
                output_lines.append(f"   Published: {result.published_date}")
            if result.snippet:
                snippet = result.snippet.strip()
                if len(snippet) > snippet_limit:
                    snippet = snippet[: snippet_limit - 1].rstrip() + "…"
                for line in snippet.splitlines():
                    output_lines.append(f"   {line}" if line else "")
            output_lines.append("")

        return ToolResult(
            success=True,
            output="\n".join(output_lines),
            metadata={
                "query": query,
                "count": len(results),
                "provider": provider,
                "notes": list(notes or []),
            },
        )

    async def _search_duckduckgo(self, query: str, num_results: int) -> List[SearchResult]:
        """Search using DuckDuckGo HTML."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self._sync_search_duckduckgo(query, num_results)
        )

    def _sync_search_duckduckgo(self, query: str, num_results: int) -> List[SearchResult]:
        """Synchronous DuckDuckGo search implementation."""
        from .web_search.duckduckgo import search_sync

        return search_sync(query, num_results)

    def _parse_ddg_results(self, html: str, num_results: int) -> List[SearchResult]:
        """Parse DuckDuckGo HTML results."""
        from .web_search.duckduckgo import parse_html_results

        return parse_html_results(html, num_results)

    def _search_ddg_instant(self, query: str, num_results: int) -> List[SearchResult]:
        """Search using DuckDuckGo instant answer API."""
        from .web_search.duckduckgo import instant_answer

        return instant_answer(query, num_results)

    async def _search_exa(self, query: str, num_results: int) -> List[SearchResult]:
        """Search with Exa using the configured key. Kept for older callers."""
        from .web_search.exa import ExaProvider
        from .web_search.providers import resolve_key

        provider = ExaProvider()
        key, _ = resolve_key(provider)
        if not key:
            return []
        return await provider.search(query, num_results, "auto", key)

    def _clean_html_entities(self, text: str) -> str:
        """Clean HTML entities from text."""
        import html

        return html.unescape(text)


# ============================================================================
# Web Fetch Tool (Enhanced)
# ============================================================================


class WebFetchTool(Tool):
    """
    Fetch and analyze web content.

    Features:
    - HTML to markdown conversion
    - Text extraction
    - Optional summarization
    - Configurable output format
    """

    read_only = True

    USER_AGENT = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36 SuperQode/1.0"
    )
    DEFAULT_TIMEOUT = 30
    MAX_SIZE = 2 * 1024 * 1024  # 2MB
    LOCAL_TIMEOUT = 10
    LOCAL_MAX_SIZE = 256 * 1024
    LOCAL_MAX_LENGTH = 12_000

    @property
    def name(self) -> str:
        return "web_fetch"

    @property
    def description(self) -> str:
        return """Fetch content from a URL and optionally process it.

Supports:
- HTML pages (converts to markdown or extracts text)
- JSON APIs (formatted output)
- Plain text content

Useful for reading documentation, API responses, web pages, etc."""

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to fetch (http or https)"},
                "format": {
                    "type": "string",
                    "enum": ["auto", "markdown", "text", "json", "raw"],
                    "description": "Output format: markdown (HTML to MD), text (plain text), json, raw",
                },
                "extract_main": {
                    "type": "boolean",
                    "description": "Try to extract main content only (skip navigation, ads)",
                },
                "max_length": {
                    "type": "integer",
                    "description": "Maximum content length in characters (default: 50000)",
                },
                "selector": {
                    "type": "string",
                    "description": "CSS-like selector to extract specific content (e.g., 'article', 'main')",
                },
                "credential": {
                    "type": "string",
                    "description": "Named host-bound SuperQode credential binding (secret is injected at execution time)",
                },
                "provider": {
                    "type": "string",
                    "enum": ["auto", "direct", "exa", "parallel", "zai"],
                    "description": (
                        "Fetch mode: auto (direct HTTP first, falling back to Exa /contents, "
                        "Parallel /v1/extract, or Z.AI /reader on blocked or JS-rendered public pages), "
                        "direct (HTTP only), or exa/parallel/zai (use provider extraction directly)."
                    ),
                },
                "objective": {
                    "type": "string",
                    "description": (
                        "Optional focus question used when extracting content through Exa or Parallel."
                    ),
                },
            },
            "required": ["url"],
        }

    async def execute(self, args: Dict[str, Any], ctx: ToolContext) -> ToolResult:
        url = args.get("url", "")
        format_type = args.get("format", "auto")
        extract_main = args.get("extract_main", True)
        max_length = args.get("max_length", 50000)
        selector = args.get("selector", "")
        headers = args.get("headers", {})
        credential = args.get("credential", "")
        provider = str(args.get("provider", "auto") or "auto").strip().lower()
        objective = str(args.get("objective", "") or "").strip()
        local_model = _context_uses_local_model(ctx)
        timeout = self.LOCAL_TIMEOUT if local_model else self.DEFAULT_TIMEOUT
        max_size = self.LOCAL_MAX_SIZE if local_model else self.MAX_SIZE
        if local_model:
            max_length = min(max_length, self.LOCAL_MAX_LENGTH)
        if ctx.max_output_bytes:
            max_length = min(max_length, max(1000, ctx.max_output_bytes))

        if not url:
            return ToolResult(success=False, output="", error="URL is required")

        if not url.startswith(("http://", "https://")):
            return ToolResult(
                success=False, output="", error="Only http:// and https:// URLs are supported"
            )

        if provider not in {"auto", "direct", "exa", "parallel", "zai"}:
            return ToolResult(
                success=False,
                output="",
                error="web_fetch provider must be one of: auto, direct, exa, parallel, zai",
            )

        can_cloud_extract = not headers and not credential and _is_public_url(url)

        if provider in {"exa", "parallel", "zai"}:
            if not can_cloud_extract:
                return ToolResult(
                    success=False,
                    output="",
                    error=(
                        f"Refusing to send non-public or authenticated URL to {provider}; "
                        "use provider='direct' instead."
                    ),
                )
            extracted = await self._extract_via_provider(
                url,
                provider=provider,
                objective=objective,
                max_length=max_length,
                local_model=local_model,
            )
            if extracted is not None:
                return extracted
            return ToolResult(
                success=False,
                output="",
                error=f"Could not extract URL via {provider} (check API key or try provider='direct').",
            )

        try:
            loop = asyncio.get_running_loop()
            fetch_call = (
                (lambda: self._sync_fetch(url, timeout, max_size, headers))
                if headers
                else (lambda: self._sync_fetch(url, timeout, max_size))
            )
            result = await asyncio.wait_for(
                loop.run_in_executor(None, fetch_call),
                timeout=timeout + 5,
            )

            if result.get("error"):
                if (
                    provider == "auto"
                    and can_cloud_extract
                    and format_type in {"auto", "markdown", "text"}
                    and _should_try_extract_on_error(result["error"])
                ):
                    extracted = await self._extract_via_provider(
                        url,
                        provider="auto",
                        objective=objective,
                        max_length=max_length,
                        local_model=local_model,
                        fallback_reason=result["error"],
                    )
                    if extracted is not None:
                        return extracted
                return ToolResult(success=False, output="", error=result["error"])

            content = result["content"]
            content_type = result.get("content_type", "")

            # Process content based on format
            output = self._process_content(
                content, content_type, format_type, extract_main, selector
            )

            if (
                provider == "auto"
                and can_cloud_extract
                and format_type in {"auto", "markdown", "text"}
                and _looks_like_js_shell(content, content_type, output)
            ):
                extracted = await self._extract_via_provider(
                    url,
                    provider="auto",
                    objective=objective,
                    max_length=max_length,
                    local_model=local_model,
                    fallback_reason="JavaScript-rendered or empty HTML page",
                )
                if extracted is not None:
                    return extracted

            # Truncate if needed
            if len(output) > max_length:
                output = output[:max_length] + f"\n\n[Content truncated at {max_length} characters]"

            return ToolResult(
                success=True,
                output=output,
                metadata={
                    "url": url,
                    "content_type": content_type,
                    "original_size": len(content),
                    "output_size": len(output),
                    "format": format_type,
                    "local_model_caps": local_model,
                },
            )

        except asyncio.TimeoutError:
            return ToolResult(
                success=False,
                output="",
                error=f"Request timed out after {timeout} seconds",
            )
        except Exception as e:
            return ToolResult(success=False, output="", error=f"Fetch error: {str(e)}")

    async def _extract_via_provider(
        self,
        url: str,
        *,
        provider: str,
        objective: str,
        max_length: int,
        local_model: bool,
        fallback_reason: str = "",
    ) -> Optional[ToolResult]:
        from .web_search.providers import run_extract

        page, notes = await run_extract(
            url,
            objective=objective,
            max_chars=max_length,
            requested=provider,
        )
        if page is None:
            return None
        header_lines: List[str] = []
        if page.title:
            header_lines.append(f"# {page.title}")
        meta_bits = [f"via {page.provider} extract"]
        if page.published_date:
            meta_bits.append(f"published {page.published_date}")
        if fallback_reason:
            meta_bits.append(f"direct fetch fallback: {fallback_reason}")
        header_lines.append(f"[{'; '.join(meta_bits)}]")
        body = "\n\n".join(header_lines) + "\n\n" + page.content
        if len(body) > max_length:
            body = body[:max_length] + f"\n\n[Content truncated at {max_length} characters]"
        return ToolResult(
            success=True,
            output=body,
            metadata={
                "url": page.url or url,
                "content_type": "text/markdown",
                "original_size": len(page.content),
                "output_size": len(body),
                "format": "markdown",
                "local_model_caps": local_model,
                "extract_provider": page.provider,
                "published_date": page.published_date,
                "notes": notes,
            },
        )

    def _sync_fetch(
        self,
        url: str,
        timeout: int | float | None = None,
        max_size: int | None = None,
        headers: Dict[str, str] | None = None,
    ) -> Dict[str, Any]:
        """Synchronous fetch implementation."""
        timeout = timeout or self.DEFAULT_TIMEOUT
        max_size = max_size or self.MAX_SIZE
        try:
            req = urllib.request.Request(url)
            req.add_header("User-Agent", self.USER_AGENT)
            req.add_header(
                "Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            )
            req.add_header("Accept-Language", "en-US,en;q=0.9")
            req.add_header("Accept-Encoding", "gzip, deflate")
            for key, value in (headers or {}).items():
                req.add_header(key, value)

            ctx = ssl.create_default_context()

            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as response:
                content_type = response.headers.get("Content-Type", "")

                # Read with size limit
                content = response.read(max_size)
                content = self._decode_body(content, response.headers.get("Content-Encoding", ""))

                # Check for truncation
                extra = response.read(1)
                truncated = bool(extra)

                # Decode
                charset = self._get_charset(content_type)
                try:
                    text = content.decode(charset, errors="replace")
                except (UnicodeDecodeError, LookupError):
                    text = content.decode("utf-8", errors="replace")

                if truncated:
                    text += f"\n\n[Content truncated at {max_size} bytes]"

                return {"content": text, "content_type": content_type, "truncated": truncated}

        except urllib.error.HTTPError as e:
            return {"error": f"HTTP {e.code}: {e.reason}"}
        except urllib.error.URLError as e:
            return {"error": f"URL Error: {str(e.reason)}"}
        except Exception as e:
            return {"error": str(e)}

    def _decode_body(self, content: bytes, encoding: str) -> bytes:
        """Decode common HTTP content encodings."""
        encoding = encoding.lower()
        try:
            if "gzip" in encoding:
                return gzip.decompress(content)
            if "deflate" in encoding:
                return zlib.decompress(content)
        except Exception:
            return content
        return content

    def _get_charset(self, content_type: str) -> str:
        """Extract charset from Content-Type header."""
        if not content_type:
            return "utf-8"

        match = re.search(r"charset=([^\s;]+)", content_type, re.I)
        if match:
            return match.group(1).strip("\"'")

        return "utf-8"

    def _process_content(
        self, content: str, content_type: str, format_type: str, extract_main: bool, selector: str
    ) -> str:
        """Process content based on format type."""
        # Auto-detect format
        if format_type == "auto":
            if "application/json" in content_type:
                format_type = "json"
            elif "text/html" in content_type:
                format_type = "markdown"
            else:
                format_type = "raw"

        if format_type == "json":
            try:
                data = json.loads(content)
                return json.dumps(data, indent=2)
            except json.JSONDecodeError:
                return content

        elif format_type == "markdown":
            # Convert HTML to Markdown
            try:
                # Optionally extract main content first
                if extract_main:
                    content = self._extract_main_content(content, selector)

                parser = HTMLToMarkdown()
                parser.feed(content)
                return parser.get_markdown()
            except Exception:
                return content

        elif format_type == "text":
            # Extract plain text
            try:
                parser = TextExtractor()
                parser.feed(content)
                return parser.get_text()
            except Exception:
                return content

        else:  # raw
            return content

    def _extract_main_content(self, html: str, selector: str) -> str:
        """Extract main content from HTML."""
        # Simple extraction based on common patterns
        # Priority: article, main, .content, .post, #content, body

        patterns = [
            (r"<article[^>]*>(.*?)</article>", "article"),
            (r"<main[^>]*>(.*?)</main>", "main"),
            (r'<div[^>]*class="[^"]*content[^"]*"[^>]*>(.*?)</div>', ".content"),
            (r'<div[^>]*id="content"[^>]*>(.*?)</div>', "#content"),
        ]

        if selector:
            # Custom selector (simplified)
            if selector.startswith("."):
                class_name = selector[1:]
                patterns.insert(
                    0, (rf'<[^>]*class="[^"]*{class_name}[^"]*"[^>]*>(.*?)</\w+>', selector)
                )
            elif selector.startswith("#"):
                id_name = selector[1:]
                patterns.insert(0, (rf'<[^>]*id="{id_name}"[^>]*>(.*?)</\w+>', selector))
            else:
                patterns.insert(0, (rf"<{selector}[^>]*>(.*?)</{selector}>", selector))

        for pattern, name in patterns:
            match = re.search(pattern, html, re.DOTALL | re.IGNORECASE)
            if match:
                return match.group(1)

        # Return original if no main content found
        return html
