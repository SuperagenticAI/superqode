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

KEY_VARS = ("EXA_API_KEY", "EXA_KEY", "PARALLEL_API_KEY", web.PROVIDER_ENV)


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
    assert any("No Exa or Parallel key" in note for note in outcome.notes)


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
    assert report["effective"] == "exa"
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
                    {"url": "https://a.example", "title": "A", "excerpts": ["first  excerpt"]},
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
    assert results == [SearchResult("A", "https://a.example", "first excerpt")]


def test_parallel_http_error_is_readable(monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(401)), **kw),
    )
    with pytest.raises(web.SearchProviderError, match="rejected the API key"):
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
                    {"url": "https://e.example", "title": "E", "highlights": ["<mark>hi</mark>"]}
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
        "body": {"query": "q", "type": "fast", "numResults": 3, "contents": {"highlights": True}},
        "key": "exa-key",
    }
    assert results == [SearchResult("E", "https://e.example", "hi")]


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
