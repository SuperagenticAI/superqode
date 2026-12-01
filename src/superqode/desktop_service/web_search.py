"""Web search settings for the macOS app.

The app keeps Exa and Parallel keys in macOS Keychain and hands them to the
engine with ``connect.websearch.key``. They live in ``service.vendor_keys`` for
this engine session only, like SystemOne keys. The provider choice is a
desktop preference stored in the engine settings table. Agent jobs receive the
keys as their documented environment variables (``EXA_API_KEY``,
``PARALLEL_API_KEY``) plus ``SUPERQODE_WEB_SEARCH_PROVIDER``.
"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any

from superqode.tools.web_search import providers as web

SETTING = "web_search_provider"
INSTALL_EXTRA = "extras"  # pyproject extra that carries exa-py
_install_lock = threading.Lock()
_install: dict[str, str] = {"status": "idle", "error": ""}


def key_identity(provider_id: str) -> str:
    return "websearch:" + provider_id


def app_keys(service) -> dict[str, str]:
    keys = {}
    for provider_id, provider in web.all_providers().items():
        if provider.needs_key:
            value = service.vendor_keys.get(key_identity(provider_id), "")
            if not value and provider_id == "zai":
                value = service.credentials.get("zai", "")
            if value:
                keys[provider_id] = value
    return keys


def app_choice(service) -> str:
    rows = service._all("SELECT value FROM settings WHERE key=?", (SETTING,))
    if rows:
        try:
            return web.normalize_choice(json.loads(rows[0]["value"]))
        except (ValueError, TypeError, json.JSONDecodeError):
            pass
    return web.configured_choice()[0]


def key_env_names() -> set[str]:
    names: set[str] = set()
    for provider in web.all_providers().values():
        names.update(provider.key_envs)
    return names


def job_environment(service) -> dict[str, str]:
    """Environment for an agent job: the chosen provider and app-held keys."""
    env: dict[str, str] = {}
    choice = app_choice(service)
    # Always export the app's provider choice (including ``auto``) so a
    # CLI-saved ~/.superqode/config.json choice does not silently override it.
    env[web.PROVIDER_ENV] = choice
    registry = web.all_providers()
    for provider_id, key in app_keys(service).items():
        env[registry[provider_id].key_envs[0]] = key
    if hasattr(service, "_model_studio_endpoints"):
        zai_base = service._model_studio_endpoints().get("zai")
        if zai_base:
            env["ZAI_API_BASE"] = zai_base
    return env


def status(service) -> dict[str, Any]:
    report = web.status(overrides=app_keys(service), choice=app_choice(service))
    with _install_lock:
        report["install"] = dict(_install)
    report["install_extra"] = INSTALL_EXTRA
    return report


def _run_install(root) -> None:
    try:
        from .app_setup import install_extra

        install_extra(root, INSTALL_EXTRA)
    except Exception as exc:
        message = str(exc).strip() or "The Exa package did not finish installing."
        with _install_lock:
            _install.update(status="failed", error=message[-500:])
        return
    with _install_lock:
        _install.update(status="completed", error="")


def handle(service, method: str, params: dict) -> Any:
    if method == "connect.websearch.status":
        return status(service)
    if method == "connect.websearch.provider":
        choice = web.normalize_choice(str(params.get("provider") or ""))
        service._write("INSERT OR REPLACE INTO settings VALUES(?,?)", (SETTING, json.dumps(choice)))
        return status(service)
    if method == "connect.websearch.key":
        provider = web.get_provider(str(params.get("provider") or ""))
        if not provider.needs_key:
            raise ValueError(f"{provider.label} does not use an API key")
        key = params.get("key")
        if key is None:
            service.vendor_keys.pop(key_identity(provider.id), None)
        else:
            try:
                service.vendor_keys[key_identity(provider.id)] = web.validate_key(key)
            except ValueError:
                raise ValueError(f"Enter a valid {provider.label} API key") from None
        return status(service)
    if method == "connect.websearch.test":
        query = str(params.get("query") or "").strip() or "latest Python release notes"
        requested = str(params.get("provider") or "") or app_choice(service)
        try:
            outcome = asyncio.run(
                web.run_search(query, 3, requested=requested, overrides=app_keys(service))
            )
        except Exception as exc:
            raise RuntimeError(
                f"Web search test failed ({type(exc).__name__}): check network access and API key."
            ) from None
        return {
            "query": query,
            "provider": outcome.provider,
            "notes": outcome.notes,
            "attempted": outcome.attempted,
            "results": [
                {
                    "title": r.title,
                    "url": r.url,
                    "snippet": r.snippet[:280],
                    "published_date": r.published_date,
                }
                for r in outcome.results
            ],
        }
    if method == "connect.websearch.install":
        with _install_lock:
            if _install["status"] == "installing":
                return {"status": "installing"}
            _install.update(status="installing", error="")
        threading.Thread(target=_run_install, args=(service.root,), daemon=True).start()
        return {"status": "installing"}
    raise ValueError("Unknown web search request")
