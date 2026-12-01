"""macOS engine API for web search: keys stay in memory, choice persists."""

from __future__ import annotations

import os

import pytest

from test_desktop_service import desktop  # noqa: F401  (fixture)
from superqode.desktop_service import web_search as desktop_web
from superqode.tools.web_search import providers as web
from superqode.tools.web_search.parallel import ParallelProvider
from superqode.tools.web_search.providers import SearchResult


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for name in ("EXA_API_KEY", "EXA_KEY", "PARALLEL_API_KEY", web.PROVIDER_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(web, "resolve_key", _no_local_store(web.resolve_key))


def _no_local_store(original):
    def resolve(provider, overrides=None, environ=None):
        if overrides and overrides.get(provider.id):
            return original(provider, overrides, environ)
        env = os.environ if environ is None else environ
        for name in provider.key_envs:
            if env.get(name):
                return env[name], name
        return "", ""

    return resolve


def test_status_key_and_provider_round_trip(desktop):  # noqa: F811
    service, project, root = desktop
    report = service.dispatch("connect.websearch.status", {})
    assert report["selected"] == "auto" and report["effective"] == "duckduckgo"
    assert report["install"]["status"] in {"idle", "completed", "failed", "installing"}

    report = service.dispatch("connect.websearch.key", {"provider": "exa", "key": "PRIVATE_EXA"})
    exa = next(row for row in report["providers"] if row["id"] == "exa")
    assert exa["key_set"] and exa["key_source"] == "app" and report["effective"] == "exa"
    assert "PRIVATE_EXA" not in str(report)
    assert b"PRIVATE_EXA" not in (service.root / "desktop.sqlite").read_bytes()

    report = service.dispatch("connect.websearch.provider", {"provider": "parallel"})
    assert report["selected"] == "parallel" and "not ready" in report["warning"]
    assert desktop_web.app_choice(service) == "parallel"

    env = desktop_web.job_environment(service)
    assert env == {web.PROVIDER_ENV: "parallel", "EXA_API_KEY": "PRIVATE_EXA"}

    service.dispatch("connect.websearch.key", {"provider": "exa", "key": None})
    assert "EXA_API_KEY" not in desktop_web.job_environment(service)


def test_invalid_inputs_are_rejected(desktop):  # noqa: F811
    service, _, _ = desktop
    with pytest.raises(ValueError):
        service.dispatch("connect.websearch.provider", {"provider": "bing"})
    with pytest.raises(ValueError, match="valid Exa"):
        service.dispatch("connect.websearch.key", {"provider": "exa", "key": "bad\nkey"})
    with pytest.raises(ValueError, match="does not use"):
        service.dispatch("connect.websearch.key", {"provider": "duckduckgo", "key": "x"})


def test_test_search_uses_app_key_and_reports_provider(desktop, monkeypatch):  # noqa: F811
    service, _, _ = desktop
    seen = {}

    async def fake(self, query, n, kind, key, objective=""):
        seen["key"] = key
        return [SearchResult("P", "https://p.example", "snippet")]

    monkeypatch.setattr(ParallelProvider, "search", fake)
    service.dispatch("connect.websearch.key", {"provider": "parallel", "key": "PAR"})
    result = service.dispatch("connect.websearch.test", {"query": "hello"})
    assert result["provider"] == "parallel" and seen["key"] == "PAR"
    assert result["results"] == [
        {"title": "P", "url": "https://p.example", "snippet": "snippet", "published_date": ""}
    ]


def test_auto_choice_always_exported_to_override_cli_config(desktop):  # noqa: F811
    service, _, _ = desktop
    service.dispatch("connect.websearch.provider", {"provider": "auto"})
    env = desktop_web.job_environment(service)
    assert env[web.PROVIDER_ENV] == "auto"


def test_install_uses_the_allowlisted_extra(desktop, monkeypatch):  # noqa: F811
    service, _, _ = desktop
    calls = []
    monkeypatch.setattr(
        "superqode.desktop_service.app_setup.install_extra",
        lambda root, extra: calls.append(extra),
    )
    monkeypatch.setattr(desktop_web, "_install", {"status": "idle", "error": ""})

    class NowThread:
        def __init__(self, target, args, daemon):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(desktop_web.threading, "Thread", NowThread)
    assert service.dispatch("connect.websearch.install", {}) == {"status": "installing"}
    assert calls == ["extras"]
    assert service.dispatch("connect.websearch.status", {})["install"]["status"] == "completed"
