"""Provider-based web search: selection, visible fallback, request shapes."""

from __future__ import annotations

import asyncio
import json
import sys
import types

import httpx
import pytest

from superqode.tools.base import ToolContext
from superqode.tools.web_search import providers as web
from superqode.tools.web_search.exa import ExaProvider
from superqode.tools.web_search.parallel import ParallelProvider
from superqode.tools.web_search.providers import SearchResult
from superqode.tools.web_tools import WebSearchTool

KEY_VARS = (
    "EXA_API_KEY",
    "EXA_KEY",
    "PARALLEL_API_KEY",
    "ZAI_API_KEY",
    "ZAI_API_BASE",
    web.PROVIDER_ENV,
)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in KEY_VARS:
        monkeypatch.delenv(name, raising=False)
    import superqode.auth as auth

    monkeypatch.setattr(auth, "_storage", None, raising=False)
    monkeypatch.setattr(
        auth.LocalAuthStorage, "DEFAULT_PATH", tmp_path / ".superqode" / "auth.json"
    )
    yield


class FakeDuck(web.SearchProvider):
    def __init__(self):
        super().__init__(id="duckduckgo", label="DuckDuckGo")
        self.calls = 0

    async def search(self, query, num_results, search_type, api_key, objective=""):
        self.calls += 1
        return [SearchResult("Duck", "https://duck.example", "from duck")]


def run(coro):
    return asyncio.run(coro)


def test_auto_without_keys_uses_duckduckgo_and_says_why():
    duck = FakeDuck()
    outcome = run(web.run_search("q", 3, duckduckgo=duck))
    assert outcome.provider == "duckduckgo"
    assert duck.calls == 1
    assert any("No Exa, Parallel, or Z.AI key" in note for note in outcome.notes)


def test_auto_prefers_exa_then_parallel(monkeypatch):
    seen = []

    async def fake_exa(self, query, n, kind, key, objective=""):
        seen.append(("exa", key, kind))
        return [SearchResult("E", "https://exa.example", "x")]

    async def fake_parallel(self, query, n, kind, key, objective=""):
        seen.append(("parallel", key, kind))
        return [SearchResult("P", "https://parallel.example", "p")]

    monkeypatch.setattr(ExaProvider, "search", fake_exa)
    monkeypatch.setattr(ParallelProvider, "search", fake_parallel)
    monkeypatch.setenv("PARALLEL_API_KEY", "par-key")
    outcome = run(web.run_search("q", 3, duckduckgo=FakeDuck()))
    assert outcome.provider == "parallel"
    monkeypatch.setenv("EXA_API_KEY", "exa-key")
    outcome = run(web.run_search("q", 3, search_type="deep", duckduckgo=FakeDuck()))
    assert outcome.provider == "exa"
    assert seen[-1] == ("exa", "exa-key", "deep")


def test_explicit_provider_without_key_falls_back_visibly():
    outcome = run(web.run_search("q", 3, requested="parallel", duckduckgo=FakeDuck()))
    assert outcome.provider == "duckduckgo"
    assert any("PARALLEL_API_KEY is not set" in note for note in outcome.notes)
    assert any("Fell back to DuckDuckGo" in note for note in outcome.notes)


def test_provider_failure_is_reported_not_silent(monkeypatch):
    async def broken(self, query, n, kind, key, objective=""):
        raise web.SearchProviderError("Exa rejected the API key (HTTP 401)")

    monkeypatch.setattr(ExaProvider, "search", broken)
    monkeypatch.setenv("EXA_API_KEY", "bad")
    outcome = run(web.run_search("q", 3, duckduckgo=FakeDuck()))
    assert outcome.provider == "duckduckgo"
    assert outcome.attempted == ["exa", "duckduckgo"]
    assert any("HTTP 401" in note for note in outcome.notes)
    assert all("bad" not in note for note in outcome.notes)


def test_saved_choice_and_env_override(monkeypatch):
    web.save_choice("parallel")
    assert web.configured_choice() == ("parallel", "~/.superqode/config.json")
    monkeypatch.setenv(web.PROVIDER_ENV, "exa")
    assert web.configured_choice() == ("exa", web.PROVIDER_ENV)
    with pytest.raises(ValueError):
        web.save_choice("bing")


def test_saved_key_is_used_and_never_reported(monkeypatch):
    web.save_key("exa", "secret-exa-key")
    key, source = web.resolve_key(ExaProvider())
    assert key == "secret-exa-key" and source == "~/.superqode/auth.json"
    report = web.status()
    assert "secret-exa-key" not in json.dumps(report)
    exa = next(row for row in report["providers"] if row["id"] == "exa")
    assert exa["ready"] and exa["key_set"] and report["effective"] == "exa"
    web.save_key("exa", None)
    assert web.resolve_key(ExaProvider()) == ("", "")


def test_status_warns_when_selected_provider_not_ready():
    report = web.status(choice="exa")
    assert report["selected"] == "exa"
    assert report["effective"] == "duckduckgo"
    assert "not ready" in report["warning"]


def test_app_overrides_win_over_environment(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "env-key")
    assert web.resolve_key(ExaProvider(), {"exa": "app-key"}) == ("app-key", "app")


def test_parallel_request_shape(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "search_id": "s",
                "results": [
                    {
                        "url": "https://a.example",
                        "title": "A",
                        "publish_date": "2026-10-09",
                        "excerpts": ["first  excerpt\n```py\nx = 1\n```", "second excerpt"],
                    },
                    {"title": "missing url"},
                ],
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    results = run(ParallelProvider().search("python 3.14 release", 4, "deep", "par-key"))
    assert captured["url"] == "https://api.parallel.ai/v1/search"
    assert captured["headers"]["x-api-key"] == "par-key"
    assert captured["body"] == {
        "objective": "python 3.14 release",
        "search_queries": ["python 3.14 release"],
        "mode": "advanced",
        "advanced_settings": {"max_results": 4},
    }
    assert results == [
        SearchResult(
            "A",
            "https://a.example",
            "first  excerpt\n```py\nx = 1\n```\n...\nsecond excerpt",
            published_date="2026-10-09",
            excerpts=("first  excerpt\n```py\nx = 1\n```", "second excerpt"),
        )
    ]


def test_parallel_clamps_long_query_and_forwards_filters(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"results": []})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    long_query = "word " * 60  # > 200 chars
    opts = web.SearchOptions(
        include_domains=("docs.python.org",),
        exclude_domains=("w3schools.com",),
        after_date="2026-01-15",
        max_chars_per_result=1200,
        max_age_hours=0,
    )
    run(ParallelProvider().search(long_query, 3, "lite", "par-key", options=opts))
    body = captured["body"]
    assert body["mode"] == "turbo"
    assert len(body["search_queries"][0]) <= 200
    assert body["objective"] == long_query.strip()
    assert body["max_chars_total"] == 3600
    assert body["advanced_settings"]["source_policy"] == {
        "include_domains": ["docs.python.org"],
        "exclude_domains": ["w3schools.com"],
        "after_date": "2026-01-15",
    }
    assert body["advanced_settings"]["excerpt_settings"] == {"max_chars_per_result": 1200}
    # Parallel requires max_age_seconds >= 600.
    assert body["advanced_settings"]["fetch_policy"] == {"max_age_seconds": 600}


def test_parallel_applies_api_excerpt_floor_while_truncating_local_budget(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://a.example",
                        "title": "A",
                        "excerpts": ["x" * 1200],
                    }
                ]
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    opts = web.SearchOptions(max_chars_per_result=450)
    results = run(ParallelProvider().search("python", 1, "fast", "par-key", options=opts))
    assert captured["body"]["advanced_settings"]["excerpt_settings"] == {
        "max_chars_per_result": 1000
    }
    assert captured["body"]["max_chars_total"] == 1000
    assert len(results[0].snippet) == 450
    assert results[0].snippet.endswith("…")


def test_parallel_http_error_is_readable(monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(401)), **kw),
    )
    with pytest.raises(web.SearchProviderError, match="rejected the API key"):
        run(ParallelProvider().search("q", 2, "auto", "k"))

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(402)), **kw),
    )
    with pytest.raises(web.SearchProviderError, match="credits exhausted"):
        run(ParallelProvider().search("q", 2, "auto", "k"))

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    422, json={"detail": [{"loc": ["body", "search_queries"], "msg": "too long"}]}
                )
            ),
            **kw,
        ),
    )
    with pytest.raises(web.SearchProviderError, match="search_queries: too long"):
        run(ParallelProvider().search("q", 2, "auto", "k"))


def test_exa_rest_request_shape_without_sdk(monkeypatch):
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        captured["key"] = request.headers["x-api-key"]
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://e.example",
                        "title": "E",
                        "publishedDate": "2026-05-01T12:00:00Z",
                        "highlights": ["<mark>hi</mark>", "more detail"],
                    }
                ]
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    monkeypatch.setattr(ExaProvider, "sdk_installed", lambda self: False)
    results = run(ExaProvider().search("q", 3, "fast", "exa-key"))
    assert captured == {
        "body": {"query": "q", "type": "lite", "numResults": 3, "contents": {"highlights": True}},
        "key": "exa-key",
    }
    assert results == [
        SearchResult(
            "E",
            "https://e.example",
            "hi\n...\nmore detail",
            published_date="2026-05-01",
            excerpts=("hi", "more detail"),
        )
    ]


def test_exa_rest_forwards_objective_and_filters(monkeypatch):
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"results": []})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    monkeypatch.setattr(ExaProvider, "sdk_installed", lambda self: False)
    opts = web.SearchOptions(
        include_domains=("exa.ai",),
        exclude_domains=("spam.example",),
        after_date="2026-02-01",
        max_chars_per_result=1500,
        max_age_hours=0,
    )
    run(ExaProvider().search("q", 3, "auto", "exa-key", objective="find api limits", options=opts))
    assert captured["body"] == {
        "query": "q",
        "type": "auto",
        "numResults": 3,
        "contents": {
            "highlights": {"query": "find api limits", "maxCharacters": 1500},
            "maxAgeHours": 0,
        },
        "includeDomains": ["exa.ai"],
        "excludeDomains": ["spam.example"],
        "startPublishedDate": "2026-02-01",
    }


def test_exa_sdk_wraps_errors_and_supports_legacy_search_and_contents(monkeypatch):
    class FailingExa:
        def __init__(self, api_key):
            self.api_key = api_key

        def search(self, query, **kwargs):
            raise ValueError(f"HTTP 402 insufficient credits for {self.api_key}")

    monkeypatch.setitem(sys.modules, "exa_py", types.SimpleNamespace(Exa=FailingExa))
    monkeypatch.setattr(ExaProvider, "sdk_installed", lambda self: True)
    with pytest.raises(web.SearchProviderError, match="credits exhausted") as exc_info:
        run(ExaProvider().search("q", 2, "auto", "SECRET-EXA-KEY"))
    assert "SECRET-EXA-KEY" not in str(exc_info.value)

    legacy_calls = []

    class LegacyExa:
        def __init__(self, api_key):
            pass

        def search(self, query, num_results=5):
            raise TypeError("unexpected keyword argument 'contents'")

        def search_and_contents(self, query, num_results=5, highlights=False):
            legacy_calls.append((query, num_results, highlights))
            item = types.SimpleNamespace(
                title="Legacy", url="https://legacy.example", highlights=["ok"]
            )
            return types.SimpleNamespace(results=[item])

    monkeypatch.setitem(sys.modules, "exa_py", types.SimpleNamespace(Exa=LegacyExa))
    results = run(ExaProvider().search("q", 2, "auto", "k"))
    assert legacy_calls == [("q", 2, True)]
    assert results[0].url == "https://legacy.example"


def test_exa_sdk_path_passes_type_and_highlights(monkeypatch):
    calls = {}

    class FakeExa:
        def __init__(self, api_key):
            calls["key"] = api_key

        def search(self, query, **kwargs):
            calls["kwargs"] = kwargs
            item = types.SimpleNamespace(
                title="T", url="https://t.example", highlights=["h"], text=""
            )
            return types.SimpleNamespace(results=[item])

    monkeypatch.setitem(sys.modules, "exa_py", types.SimpleNamespace(Exa=FakeExa))
    monkeypatch.setattr(ExaProvider, "sdk_installed", lambda self: True)
    results = run(ExaProvider().search("q", 2, "deep", "k"))
    assert calls == {
        "key": "k",
        "kwargs": {"num_results": 2, "type": "deep", "contents": {"highlights": True}},
    }
    assert results[0].url == "https://t.example"


def test_tool_output_names_provider_and_notes(monkeypatch):
    async def fake_ddg(self, query, num_results):
        return [SearchResult("D", "https://d.example", "duck")]

    monkeypatch.setattr(WebSearchTool, "_search_duckduckgo", fake_ddg)
    result = run(
        WebSearchTool().execute(
            {"query": "q", "provider": "exa"}, ToolContext(session_id="t", working_directory=".")
        )
    )
    assert result.success
    assert "(via duckduckgo)" in result.output
    assert "Exa was not used: EXA_API_KEY is not set." in result.output
    assert result.metadata["provider"] == "duckduckgo"


def test_tool_rejects_unknown_provider():
    result = run(
        WebSearchTool().execute(
            {"query": "q", "provider": "bing"}, ToolContext(session_id="t", working_directory=".")
        )
    )
    assert not result.success and "auto" in result.error


def test_workbench_runtime_and_catalog_include_web_search():
    from superqode.harness.backends.runtime import _tool_registry_for_spec
    from superqode.harness.catalog import resolve_harness
    from superqode.harness.compiler import compile_to_headless_profile
    from superqode.harness.model_policy import resolve_harness_model_policy

    for name, expected in (("workbench", True), ("systemone", True), ("core", False)):
        definition = resolve_harness(name)
        spec = definition.spec
        registry = _tool_registry_for_spec(
            spec, compile_to_headless_profile(spec), resolve_harness_model_policy(spec)
        )
        runtime = {tool.name for tool in registry.list()}
        assert ("web_search" in runtime) is expected
        assert ("web_fetch" in runtime) is expected
        # The catalogue lists exactly what the run gets.
        assert set(definition.tools) == runtime


def test_cli_status_use_and_key(monkeypatch):
    from click.testing import CliRunner

    from superqode.commands.websearch import websearch

    runner = CliRunner()
    result = runner.invoke(websearch, ["use", "parallel"])
    assert result.exit_code == 0 and "parallel" in result.output
    assert web.configured_choice()[0] == "parallel"
    result = runner.invoke(websearch, ["key", "parallel"], input="par-secret\n")
    assert result.exit_code == 0, result.output
    assert "par-secret" not in result.output
    result = runner.invoke(websearch, ["status", "--json"])
    report = json.loads(result.output)
    assert report["effective"] == "parallel"
    assert "par-secret" not in result.output
    result = runner.invoke(websearch, ["key", "parallel", "--clear"])
    assert result.exit_code == 0
    assert web.status()["warning"]


def test_doctor_json_reports_web_search():
    from click.testing import CliRunner

    from superqode.main import cli_main

    result = CliRunner().invoke(cli_main, ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output[result.output.index("{") :])
    assert payload["web_search"]["effective"] == "duckduckgo"
    assert {row["id"] for row in payload["web_search"]["providers"]} == {
        "exa",
        "parallel",
        "zai",
        "duckduckgo",
    }


def test_tui_websearch_command_uses_and_reports(monkeypatch):
    from superqode.app.mixins.slash_commands import SlashCommandMixin

    class Log:
        def __init__(self):
            self.lines = []

        def add_success(self, text):
            self.lines.append(text)

        add_info = add_error = add_system = add_success

    class Host:
        _handle_websearch = SlashCommandMixin._handle_websearch

        def __init__(self):
            self.shown = []

        def _show_command_output(self, log, text):
            self.shown.append(str(text))

    host, log = Host(), Log()
    host._handle_websearch("use exa", log)
    assert "Web search provider set to exa." in log.lines
    assert "Exa" in host.shown[-1] and "not ready" not in log.lines
    host._handle_websearch("key parallel", log)
    assert "PARALLEL_API_KEY" in host.shown[-1]
    host._handle_websearch("bogus", log)
    assert any("Unknown :websearch action" in line for line in log.lines)


def test_duckduckgo_html_parser_preserves_bold_tags_and_alignment():
    from superqode.tools.web_search.duckduckgo import parse_html_results

    page = """
    <div class="result">
      <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fone.example"><b>Python</b> 3.14</a>
      <a class="result__snippet">First <b>Python</b> snippet with bold tags.</a>
    </div>
    <div class="result">
      <a class="result__a" href="https://two.example">Second Result</a>
      <a class="result__snippet">Second plain snippet.</a>
    </div>
    """
    results = parse_html_results(page, 5)
    assert len(results) == 2
    assert results[0].url == "https://one.example"
    assert results[0].title == "Python 3.14"
    assert results[0].snippet == "First Python snippet with bold tags."
    assert results[1].url == "https://two.example"
    assert results[1].snippet == "Second plain snippet."


def test_tool_formats_rich_excerpts_and_dates_with_model_budgets(monkeypatch):
    long_excerpt = "Line one of docs.\n" + ("code_example() " * 40)

    async def fake_exa(self, query, n, kind, key, objective="", *, options=None):
        return [
            SearchResult(
                "Docs",
                "https://docs.example",
                long_excerpt,
                published_date="2026-11-01",
            )
        ]

    monkeypatch.setattr(ExaProvider, "search", fake_exa)
    monkeypatch.setenv("EXA_API_KEY", "exa-key")
    cloud = run(
        WebSearchTool().execute(
            {"query": "python docs"}, ToolContext(session_id="t", working_directory=".")
        )
    )
    assert "Published: 2026-11-01" in cloud.output
    assert len(cloud.output) > 500  # Not truncated to 200 chars for cloud models.

    local = run(
        WebSearchTool().execute(
            {"query": "python docs"},
            ToolContext(session_id="t", working_directory=".", harness_provider="ollama"),
        )
    )
    assert "Published: 2026-11-01" in local.output
    assert len(local.output) < len(cloud.output)


def test_web_fetch_falls_back_to_provider_extract_for_blocked_and_js_pages(monkeypatch):
    from superqode.tools.web_tools import WebFetchTool

    tool = WebFetchTool()
    monkeypatch.setenv("EXA_API_KEY", "exa-key")
    monkeypatch.setattr(ExaProvider, "sdk_installed", lambda self: False)

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.exa.ai/contents"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://docs.example/guide",
                        "title": "Guide",
                        "publishedDate": "2026-09-10",
                        "text": "Clean extracted markdown guide content.",
                    }
                ]
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )

    # 1. Blocked HTTP 403 on public URL -> falls back to Exa /contents.
    monkeypatch.setattr(tool, "_sync_fetch", lambda *a, **kw: {"error": "HTTP 403: Forbidden"})
    res = run(
        tool.execute(
            {"url": "https://docs.example/guide"},
            ToolContext(session_id="t", working_directory="."),
        )
    )
    assert res.success
    assert res.metadata["extract_provider"] == "exa"
    assert "Clean extracted markdown guide content." in res.output

    # 2. Private / localhost URL must NEVER be sent to cloud extractors.
    called = []
    monkeypatch.setattr(
        ExaProvider,
        "extract",
        lambda *a, **kw: called.append(a) or None,
    )
    private = run(
        tool.execute(
            {"url": "http://127.0.0.1:8000/secret"},
            ToolContext(session_id="t", working_directory="."),
        )
    )
    assert not private.success
    assert called == []


def test_web_fetch_falls_back_to_parallel_extract_and_supports_objective(monkeypatch):
    from superqode.tools.web_tools import WebFetchTool

    tool = WebFetchTool()
    monkeypatch.setenv("PARALLEL_API_KEY", "par-key")
    monkeypatch.setenv(web.PROVIDER_ENV, "parallel")
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "key": request.headers["x-api-key"],
                "body": json.loads(request.content),
            }
        )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://docs.example/parallel-guide",
                        "title": "Parallel Guide",
                        "publish_date": "2026-10-15",
                        "full_content": "Full markdown extracted by Parallel.",
                        "excerpts": ["Focused excerpt about rate limits."],
                    }
                ]
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )

    # 1. JS-rendered shell page -> auto falls back to Parallel /v1/extract with full_content.
    monkeypatch.setattr(
        tool,
        "_sync_fetch",
        lambda *a, **kw: {
            "content": "<html><body>Please enable JavaScript to view this page.</body></html>",
            "content_type": "text/html",
            "truncated": False,
        },
    )
    res = run(
        tool.execute(
            {"url": "https://docs.example/parallel-guide"},
            ToolContext(session_id="t", working_directory="."),
        )
    )
    assert res.success
    assert res.metadata["extract_provider"] == "parallel"
    assert "Full markdown extracted by Parallel." in res.output
    assert captured[0]["url"] == "https://api.parallel.ai/v1/extract"
    assert captured[0]["key"] == "par-key"
    assert captured[0]["body"]["advanced_settings"]["full_content"] is True

    # 2. Direct provider="parallel" with objective -> uses excerpts instead of full_content.
    focused = run(
        tool.execute(
            {
                "url": "https://docs.example/parallel-guide",
                "provider": "parallel",
                "objective": "Find rate limits",
            },
            ToolContext(session_id="t", working_directory="."),
        )
    )
    assert focused.success
    assert focused.metadata["extract_provider"] == "parallel"
    assert "Focused excerpt about rate limits." in focused.output
    assert captured[1]["body"]["objective"] == "Find rate limits"
    assert captured[1]["body"]["advanced_settings"]["full_content"] is False


def test_zai_web_search_and_reader_general_api(monkeypatch):
    from superqode.tools.web_search.zai import ZaiSearchProvider
    from superqode.tools.web_tools import WebFetchTool

    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "auth": request.headers["authorization"],
                "body": json.loads(request.content),
            }
        )
        if str(request.url).endswith("/web_search"):
            return httpx.Response(
                200,
                json={
                    "id": "ws-1",
                    "search_result": [
                        {
                            "title": "Z.AI Docs",
                            "link": "https://docs.z.ai/guides/tools/web-search",
                            "content": "Z.AI General API Web Search documentation.",
                            "publish_date": "2026-10-01",
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "reader_result": {
                    "title": "Z.AI Reader Guide",
                    "url": "https://docs.z.ai/guides/tools/reader",
                    "content": "# Z.AI Reader\n\nClean markdown extracted from page.",
                }
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    monkeypatch.setenv("ZAI_API_KEY", "zai-gen-key")
    monkeypatch.setenv("ZAI_API_BASE", "https://open.bigmodel.cn/api/paas/v4")

    opts = web.SearchOptions(include_domains=("docs.z.ai",), after_date="2026-11-28")
    results = run(ZaiSearchProvider().search("web search", 4, "auto", "zai-gen-key", options=opts))
    assert captured[0]["url"] == "https://open.bigmodel.cn/api/paas/v4/web_search"
    assert captured[0]["auth"] == "Bearer zai-gen-key"
    assert captured[0]["body"]["search_engine"] == "search-prime"
    assert captured[0]["body"]["search_domain_filter"] == "docs.z.ai"
    assert captured[0]["body"]["count"] == 4
    assert results == [
        SearchResult(
            "Z.AI Docs",
            "https://docs.z.ai/guides/tools/web-search",
            "Z.AI General API Web Search documentation.",
            published_date="2026-10-01",
            excerpts=("Z.AI General API Web Search documentation.",),
        )
    ]

    # Direct web_fetch via provider="zai" calls /reader on the configured General API host.
    tool = WebFetchTool()
    fetched = run(
        tool.execute(
            {"url": "https://docs.z.ai/guides/tools/reader", "provider": "zai"},
            ToolContext(session_id="t", working_directory="."),
        )
    )
    assert fetched.success
    assert fetched.metadata["extract_provider"] == "zai"
    assert "Clean markdown extracted from page." in fetched.output
    assert captured[1]["url"] == "https://open.bigmodel.cn/api/paas/v4/reader"
    assert captured[1]["body"]["return_format"] == "markdown"

    # Never route Z.AI Web Search to restricted GLM Coding Plan endpoints.
    monkeypatch.setenv("ZAI_API_BASE", "https://api.z.ai/api/coding/paas/v4")
    with pytest.raises(web.SearchProviderError, match="Coding Plan"):
        run(ZaiSearchProvider().search("test", 2, "auto", "zai-gen-key"))


def test_tool_call_event_honors_explicit_provider_and_readiness(monkeypatch):
    from superqode.runtime.tool_events import tool_call_event_data

    monkeypatch.setenv("EXA_API_KEY", "exa-k")
    monkeypatch.setenv("PARALLEL_API_KEY", "par-k")
    ev = tool_call_event_data("web_search", {"query": "q", "provider": "parallel"})
    assert ev["metadata"]["provider"] == "parallel"

    monkeypatch.delenv("PARALLEL_API_KEY")
    ev_fallback = tool_call_event_data("web_search", {"query": "q", "provider": "parallel"})
    assert ev_fallback["metadata"]["provider"] == "duckduckgo"


def test_cli_test_cmd_handles_offline_cleanly(monkeypatch):
    from click.testing import CliRunner

    from superqode.commands.websearch import websearch

    async def boom(*args, **kwargs):
        raise OSError("network unreachable")

    monkeypatch.setattr(web, "run_search", boom)
    result = CliRunner().invoke(websearch, ["test", "python"])
    assert result.exit_code != 0
    assert "Web search failed (OSError)" in result.output
