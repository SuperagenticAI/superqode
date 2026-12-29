"""macOS engine API for web search: keys stay in memory, choice persists."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from test_desktop_service import desktop, desktop_acp_route, wait_job  # noqa: F401  (fixtures)
from superqode.desktop_service import web_search as desktop_web
from superqode.tools.web_search import providers as web
from superqode.tools.web_search.parallel import ParallelProvider
from superqode.tools.web_search.providers import SearchResult


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for name in (
        "EXA_API_KEY",
        "EXA_KEY",
        "PARALLEL_API_KEY",
        "ZAI_API_KEY",
        "ZAI_API_BASE",
        web.PROVIDER_ENV,
    ):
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

    # Explicit test provider overrides Auto even when an Exa key is also present.
    service.dispatch("connect.websearch.key", {"provider": "exa", "key": "EXA"})
    service.dispatch("connect.websearch.provider", {"provider": "auto"})
    explicit = service.dispatch(
        "connect.websearch.test", {"query": "hello", "provider": "parallel"}
    )
    assert explicit["provider"] == "parallel" and seen["key"] == "PAR"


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


def test_task_job_redacts_parallel_key_without_redacting_provider_name(desktop, monkeypatch):  # noqa: F811
    service, project, _ = desktop
    service.dispatch("providers.credentials.set", {"provider": "openai", "key": "CODING_PRIVATE"})
    service.dispatch("connect.websearch.provider", {"provider": "parallel"})
    service.dispatch("connect.websearch.key", {"provider": "parallel", "key": "PAR_PRIVATE_KEY"})

    seen = []
    original = subprocess.Popen
    fake_worker = (
        "import json, os, sys; "
        "sys.stdin.readline(); "
        "from superqode.desktop_service.redaction import redact, worker_secrets; "
        "secrets = worker_secrets(); "
        "payload = {"
        "'tool_name': 'web_search', "
        "'metadata': {'provider': 'parallel'}, "
        "'output': 'Search via parallel https://docs.parallel.ai ' + os.environ['PARALLEL_API_KEY']"
        "}; "
        "print(json.dumps({'type': 'tool_result', 'data': redact(payload, secrets)}), flush=True)"
    )

    def spawn(args, **kwargs):
        if args[-2:] == ["-m", "superqode.desktop_service.worker"]:
            seen.append(kwargs["env"].copy())
            return original([sys.executable, "-c", fake_worker], **kwargs)
        return original(args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", spawn)
    job = service.dispatch(
        "tasks.start",
        {
            "project": project["id"],
            "harness": "workbench",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "prompt": "Search the docs",
            "permission_mode": "ask",
        },
    )
    wait_job(service, job["id"])

    assert len(seen) == 1
    env = seen[0]
    assert env[web.PROVIDER_ENV] == "parallel"
    assert env["PARALLEL_API_KEY"] == "PAR_PRIVATE_KEY"
    key_vars = json.loads(env["SUPERQODE_DESKTOP_KEY_VARS"])
    assert "PARALLEL_API_KEY" in key_vars
    assert web.PROVIDER_ENV not in key_vars

    events = service.dispatch("jobs.get", {"id": job["id"]})["events"]
    tool_events = [ev for ev in events if ev.get("type") == "tool_result"]
    assert len(tool_events) == 1
    data = tool_events[0]["data"]
    assert data["metadata"]["provider"] == "parallel"
    assert "https://docs.parallel.ai" in data["output"]
    assert "PAR_PRIVATE_KEY" not in data["output"]
    assert "[REDACTED]" in data["output"]


@pytest.mark.parametrize(
    "harness,mode",
    [
        ("connection:codex", "code"),
        ("acp:desktop-fixture", "code"),
        ("superagentos:codex", "code"),
        ("core", "code"),
        ("workbench", "plan"),
        ("workbench", "chat"),
    ],
)
def test_tasks_without_superqode_search_do_not_receive_app_settings(
    desktop_acp_route,
    monkeypatch,
    harness,
    mode,  # noqa: F811
):
    (service, project, _), _route = desktop_acp_route
    service.dispatch("connect.websearch.provider", {"provider": "parallel"})
    service.dispatch("connect.websearch.key", {"provider": "parallel", "key": "APP_PRIVATE"})
    monkeypatch.setattr(
        "superqode.desktop_service.connect_workflow.profile_route",
        lambda *_: {"id": harness, "available": True, "runtime": "codex-cli", "kind": "runtime"},
    )
    seen = []
    original = subprocess.Popen

    def spawn(args, **kwargs):
        if args[-2:] == ["-m", "superqode.desktop_service.worker"]:
            seen.append(kwargs["env"])
            return original([sys.executable, "-c", "import sys; sys.stdin.readline()"], **kwargs)
        return original(args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", spawn)
    params = {
        "project": project["id"],
        "harness": harness,
        "interaction_mode": mode,
        "prompt": "Hello",
        "provider": "openai",
        "model": "gpt-4o-mini",
    }
    if harness.startswith("superagentos:"):
        params.update(
            provider="agent",
            execution_target="superagentos",
            superagentos={"machine": "demo", "network_mode": "offline"},
        )
    job = service.dispatch("tasks.start", params)
    wait_job(service, job["id"])
    assert len(seen) == 1
    assert web.PROVIDER_ENV not in seen[0]
    assert "PARALLEL_API_KEY" not in seen[0]
    assert "APP_PRIVATE" not in seen[0].values()


def test_desktop_zai_region_endpoint_and_shared_web_search_key(desktop):  # noqa: F811
    from superqode.providers.zai import ZAI_CN_BASE

    service, _, _ = desktop
    service.dispatch("providers.credentials.set", {"provider": "zai", "key": "ZAI_GEN_SECRET"})
    service.dispatch(
        "providers.endpoint.set",
        {"provider": "zai", "endpoint": ZAI_CN_BASE},
    )

    cred_env = service.credential_environment(["zai"])
    assert cred_env["ZAI_API_KEY"] == "ZAI_GEN_SECRET"
    assert cred_env["ZAI_API_BASE"] == ZAI_CN_BASE

    # Web search reuses the Z.AI Connect key and forwards the chosen General API region.
    search_env = desktop_web.job_environment(service)
    assert search_env["ZAI_API_KEY"] == "ZAI_GEN_SECRET"
    assert search_env["ZAI_API_BASE"] == ZAI_CN_BASE

    # Restricted GLM Coding Plan endpoints are rejected on desktop too.
    with pytest.raises(ValueError, match="restricted"):
        service.dispatch(
            "providers.endpoint.set",
            {"provider": "zai", "endpoint": "https://api.z.ai/api/coding/paas/v4"},
        )
