"""Tests for opt-in Grok CLI session-token reuse (`:grok api`)."""

import base64
import asyncio
import json
import threading
import time

import pytest

import superqode.auth as sq_auth
from superqode.auth import LocalAuthStorage, OAuthAuth
from superqode.providers import grok_cli_auth
from superqode.providers.credentials import provider_api_key
from superqode.providers.registry import PROVIDERS


@pytest.fixture
def isolated_auth_store(tmp_path, monkeypatch):
    """Point the singleton auth store at a temp file."""
    store = LocalAuthStorage(tmp_path / "superqode-auth.json")
    monkeypatch.setattr(sq_auth, "_storage", store)
    return store


def _write_cli_auth(tmp_path, payload):
    auth_file = tmp_path / "grok-auth.json"
    auth_file.write_text(json.dumps(payload))
    return auth_file


def _jwt_with_exp(exp: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).rstrip(b"=").decode()
    return f"{header}.{body}.sig"


def _fake_grok_cli_installed(monkeypatch) -> None:
    """Pretend the Grok CLI binary is on PATH.

    CI runners (and many developer machines without Grok) have no ``grok``
    binary. ``_import_grok_token`` / ``_show_grok_models`` short-circuit with
    install guidance when ``shutil.which("grok")`` is None; tests that cover
    login / token paths need the binary check to pass first.
    """
    import superqode.app_main as am

    monkeypatch.setattr(
        am.shutil,
        "which",
        lambda name, *args, **kwargs: "/usr/local/bin/grok" if name == "grok" else None,
    )


# --- reading ~/.grok/auth.json ------------------------------------------------


def test_read_cli_token_documented_schema(tmp_path):
    # Legacy schema from early CLI docs. Current files use {issuer}::{client_id}.
    auth_file = _write_cli_auth(
        tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-token-123"}}
    )

    token, expires = grok_cli_auth.read_cli_token(auth_file)

    assert token == "sess-token-123"
    # Opaque token with no expires_at and no JWT exp: do not invent a week-long TTL.
    assert expires == 0


def test_read_cli_token_issuer_client_id_and_expires_at(tmp_path):
    exp = int(time.time()) + 6 * 3600
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(exp))
    auth_file = _write_cli_auth(
        tmp_path,
        {
            "https://auth.x.ai::b1a00492-073a-47ea-816f-4c329264a828": {
                "key": "sess-current",
                "expires_at": iso,
                "refresh_token": "do-not-copy",
                "oidc_issuer": "https://auth.x.ai",
            }
        },
    )

    token, expires = grok_cli_auth.read_cli_token(auth_file)

    assert token == "sess-current"
    assert abs(expires - exp) < 2


def test_read_cli_token_prefers_the_latest_expires_at(tmp_path):
    soon = int(time.time()) + 600
    later = int(time.time()) + 3600
    auth_file = _write_cli_auth(
        tmp_path,
        {
            "https://auth.x.ai::old": {"key": "older", "expires_at": soon},
            "https://auth.x.ai::new": {"key": "newer", "expires_at": later},
        },
    )

    token, expires = grok_cli_auth.read_cli_token(auth_file)

    assert token == "newer"
    assert abs(expires - later) < 2


def test_import_cli_token_never_copies_refresh(tmp_path, isolated_auth_store):
    auth_file = _write_cli_auth(
        tmp_path,
        {
            "https://auth.x.ai::abc": {
                "key": "sess-live",
                "refresh_token": "secret-refresh",
                "expires_at": int(time.time()) + 3600,
            }
        },
    )

    auth = grok_cli_auth.import_cli_token(auth_file)

    assert auth is not None
    assert auth.access == "sess-live"
    assert auth.refresh == ""


def test_read_cli_token_uses_jwt_exp_when_present(tmp_path):
    exp = int(time.time()) + 3600
    auth_file = _write_cli_auth(
        tmp_path, {"https://accounts.x.ai/sign-in": {"key": _jwt_with_exp(exp)}}
    )

    _token, expires = grok_cli_auth.read_cli_token(auth_file)

    assert expires == exp


def test_read_cli_token_fallback_shapes(tmp_path):
    # Enterprise OIDC entries share the {url: {key: ...}} shape under other hosts.
    other_host = tmp_path / "oidc.json"
    other_host.write_text(json.dumps({"https://acme.okta.com": {"key": "oidc-tok"}}))
    assert grok_cli_auth.read_cli_token(other_host)[0] == "oidc-tok"

    flat = tmp_path / "flat.json"
    flat.write_text(json.dumps({"access_token": "flat-tok"}))
    assert grok_cli_auth.read_cli_token(flat)[0] == "flat-tok"


def test_read_cli_token_missing_or_invalid(tmp_path):
    assert grok_cli_auth.read_cli_token(tmp_path / "nope.json") is None

    bad = tmp_path / "bad.json"
    bad.write_text("not json")
    assert grok_cli_auth.read_cli_token(bad) is None

    empty = _write_cli_auth(tmp_path, {"https://accounts.x.ai/sign-in": {}})
    assert grok_cli_auth.read_cli_token(empty) is None


# --- import / remove / resolution ---------------------------------------------


def test_import_and_remove_cli_token(tmp_path, isolated_auth_store):
    auth_file = _write_cli_auth(
        tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-token-xyz"}}
    )

    auth = grok_cli_auth.import_cli_token(auth_file)

    assert isinstance(auth, OAuthAuth)
    assert auth.access == "sess-token-xyz"
    assert not auth.is_expired()
    stored = isolated_auth_store.get("grok-cli")
    assert isinstance(stored, OAuthAuth) and stored.access == "sess-token-xyz"

    assert grok_cli_auth.remove_cli_token() is True
    assert isolated_auth_store.get("grok-cli") is None
    assert grok_cli_auth.remove_cli_token() is False


def test_provider_api_key_resolves_imported_token(tmp_path, isolated_auth_store):
    # grok-cli has no env vars, so resolution must come from the auth store.
    assert PROVIDERS["grok-cli"].env_vars == []
    auth_file = _write_cli_auth(tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-abc"}})
    grok_cli_auth.import_cli_token(auth_file)

    assert provider_api_key(PROVIDERS["grok-cli"]) == "sess-abc"


def test_expired_imported_token_is_not_used(tmp_path, isolated_auth_store, monkeypatch):
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", tmp_path / "missing.json")
    isolated_auth_store.set(
        "grok-cli", OAuthAuth(access="stale", refresh="", expires=int(time.time()) - 10)
    )

    assert provider_api_key(PROVIDERS["grok-cli"]) is None


def test_stale_import_is_replaced_from_cli_file(tmp_path, isolated_auth_store, monkeypatch):
    isolated_auth_store.set(
        "grok-cli", OAuthAuth(access="stale", refresh="", expires=int(time.time()) - 10)
    )
    auth_file = _write_cli_auth(
        tmp_path,
        {
            "https://auth.x.ai::abc": {
                "key": "fresh-from-cli",
                "expires_at": int(time.time()) + 3600,
            }
        },
    )
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", auth_file)

    assert provider_api_key(PROVIDERS["grok-cli"]) == "fresh-from-cli"
    stored = isolated_auth_store.get("grok-cli")
    assert isinstance(stored, OAuthAuth)
    assert stored.access == "fresh-from-cli"
    assert stored.refresh == ""


def test_resolve_without_snapshot_does_not_import(tmp_path, isolated_auth_store, monkeypatch):
    auth_file = _write_cli_auth(
        tmp_path,
        {
            "https://auth.x.ai::abc": {
                "key": "must-not-import",
                "expires_at": int(time.time()) + 3600,
            }
        },
    )
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", auth_file)

    assert provider_api_key(PROVIDERS["grok-cli"]) is None
    assert isolated_auth_store.get("grok-cli") is None


# --- provider definition and gateway routing -----------------------------------


def test_grok_cli_provider_def_targets_documented_proxy():
    pdef = PROVIDERS["grok-cli"]

    assert pdef.dynamic is True
    assert pdef.litellm_prefix == "openai/"
    assert pdef.default_base_url == "https://cli-chat-proxy.grok.com/v1"
    # Same override env the official CLI documents for enterprise proxies.
    assert pdef.base_url_env == "GROK_CLI_CHAT_PROXY_BASE_URL"
    assert pdef.extra_headers["X-XAI-Token-Auth"] == "xai-grok-cli"
    assert pdef.extra_headers["x-grok-model-override"] == "{model}"
    assert pdef.extra_headers["x-grok-client-version"] == "{cli_version}"
    assert pdef.example_models[0] == "grok-4.7"
    assert "grok-4.7-build-fast" in pdef.example_models


def test_detect_cli_version_from_version_json(tmp_path, monkeypatch):
    version_file = tmp_path / "version.json"
    version_file.write_text(json.dumps({"version": "0.2.93", "stable_version": "0.2.93"}))
    monkeypatch.setattr(grok_cli_auth, "GROK_VERSION_FILE", version_file)
    grok_cli_auth.clear_cli_version_cache()

    assert grok_cli_auth.detect_cli_version() == "0.2.93"


def test_detect_cli_version_falls_back_to_minimum(tmp_path, monkeypatch):
    monkeypatch.setattr(grok_cli_auth, "GROK_VERSION_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(grok_cli_auth.shutil, "which", lambda _name: None)
    grok_cli_auth.clear_cli_version_cache()

    assert grok_cli_auth.detect_cli_version() == grok_cli_auth.MIN_CLI_VERSION


def test_gateway_applies_proxy_headers_and_token(tmp_path, isolated_auth_store, monkeypatch):
    from superqode.providers.gateway.litellm_gateway import LiteLLMGateway

    monkeypatch.delenv("GROK_CLI_CHAT_PROXY_BASE_URL", raising=False)
    auth_file = _write_cli_auth(tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-gw"}})
    grok_cli_auth.import_cli_token(auth_file)
    monkeypatch.setattr(grok_cli_auth, "detect_cli_version", lambda: "0.2.93")

    gateway = LiteLLMGateway.__new__(LiteLLMGateway)  # header logic needs no __init__
    request_kwargs = {}
    gateway._apply_dynamic_provider("grok-cli", request_kwargs, model="grok-4.5")

    assert request_kwargs["api_base"] == "https://cli-chat-proxy.grok.com/v1"
    assert request_kwargs["api_key"] == "sess-gw"
    assert request_kwargs["extra_headers"] == {
        "X-XAI-Token-Auth": "xai-grok-cli",
        "x-grok-model-override": "grok-4.5",
        "x-grok-client-version": "0.2.93",
    }


@pytest.mark.asyncio
async def test_gateway_rejects_missing_grok_session_before_litellm(
    tmp_path, isolated_auth_store, monkeypatch
):
    from superqode.providers.gateway.base import AuthenticationError
    from superqode.providers.gateway.litellm_gateway import LiteLLMGateway

    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", tmp_path / "missing.json")
    gateway = LiteLLMGateway()
    with pytest.raises(AuthenticationError, match="grok login.*:grok api"):
        await gateway.chat_completion([], "grok-4.5", provider="grok-cli")

    with pytest.raises(AuthenticationError, match="grok login.*:grok api"):
        async for _chunk in gateway.stream_completion([], "grok-4.5", provider="grok-cli"):
            pass


# --- :grok api command routing --------------------------------------------------


class _Log:
    def __init__(self):
        self.infos = []
        self.errors = []

    def add_info(self, msg):
        self.infos.append(msg)

    def add_error(self, msg):
        self.errors.append(msg)


class _AppStub:
    def __init__(self):
        self.connected = []
        self.login_launched = []

    def _connect_byok_mode(self, provider, model, log):
        self.connected.append((provider, model))

    def _begin_subscription_login(self, product, log, *, on_success=None, reason="", force=False):
        # Record instead of launching a real vendor login subprocess/browser.
        self.login_launched.append(
            {"product": product, "reason": reason, "force": force, "on_success": on_success}
        )
        return True

    def _grok_api_cmd(self, rest, log):
        from superqode.app_main import SuperQodeApp

        SuperQodeApp._grok_api_cmd(self, rest, log)

    def _import_grok_token(self, log, **kwargs):
        from superqode.app_main import SuperQodeApp

        return SuperQodeApp._import_grok_token(self, log, **kwargs)


def test_grok_cmd_routes_api_subcommand():
    from superqode.app_main import SuperQodeApp

    calls = []

    class _Stub:
        def _grok_api_cmd(self, rest, log):
            calls.append(rest)

    SuperQodeApp._grok_cmd(_Stub(), "api grok-4.5", _Log())

    assert calls == ["grok-4.5"]


def test_grok_cmd_connect_defaults_to_grok_build_acp():
    """:grok connect (and bare :grok) runs Grok Build ACP, like Codex/Claude.

    SuperQode's harness on the subscription is the explicit `:grok api` opt-in.
    """
    from superqode.app_main import SuperQodeApp

    calls = []

    class _Stub:
        def _grok_api_cmd(self, rest, log):
            calls.append(("api", rest))

        def _connect_acp_cmd(self, command, log):
            calls.append(("acp", command))

    SuperQodeApp._grok_cmd(_Stub(), "connect grok-4.5", _Log())
    SuperQodeApp._grok_cmd(_Stub(), "", _Log())  # default subcommand is connect
    SuperQodeApp._grok_cmd(_Stub(), "api grok-4.5", _Log())  # explicit harness opt-in

    assert calls == [
        ("acp", "grok grok-4.5"),
        ("acp", "grok"),
        ("api", "grok-4.5"),
    ]


def test_grok_api_connects_default_model(tmp_path, isolated_auth_store, monkeypatch):
    _fake_grok_cli_installed(monkeypatch)
    auth_file = _write_cli_auth(tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-ok"}})
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", auth_file)
    monkeypatch.setattr(grok_cli_auth, "default_subscription_model", lambda: "grok-4.6")

    stub, log = _AppStub(), _Log()
    stub._grok_api_cmd("", log)

    assert stub.connected == [("grok-cli", "grok-4.6")]
    assert not log.errors


def test_direct_grok_byok_connection_imports_cli_session_first():
    from superqode.app_main import SuperQodeApp

    calls = []

    class _Stub:
        def _redirect_harness_only_provider(self, provider, log):
            return False

        def _clear_acp_extra_env(self):
            return None

        def _import_grok_token(self, log, *, on_login_success=None):
            calls.append(on_login_success)
            return False

        _connect_byok_mode_impl = SuperQodeApp._connect_byok_mode_impl

        def _connection_attempt_failed(self, log, detail):
            raise AssertionError(detail)

    SuperQodeApp._connect_byok_mode(_Stub(), "grok-cli", "grok-4.5", _Log())

    assert len(calls) == 1
    assert callable(calls[0])


def test_grok_api_strips_provider_prefixes(tmp_path, isolated_auth_store, monkeypatch):
    _fake_grok_cli_installed(monkeypatch)
    auth_file = _write_cli_auth(tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-ok"}})
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", auth_file)

    stub, log = _AppStub(), _Log()
    stub._grok_api_cmd("xai/grok-4.5", log)

    assert stub.connected == [("grok-cli", "grok-4.5")]


def test_grok_api_without_cli_login_launches_login(tmp_path, isolated_auth_store, monkeypatch):
    _fake_grok_cli_installed(monkeypatch)
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", tmp_path / "missing.json")

    stub, log = _AppStub(), _Log()
    stub._grok_api_cmd("", log)

    # No local login but the CLI is installed → launch `grok login` (not force),
    # and do not connect until it completes.
    assert stub.connected == []
    assert len(stub.login_launched) == 1
    assert stub.login_launched[0]["product"] == "grok"
    assert stub.login_launched[0]["force"] is False


def test_grok_api_expired_session_relogs_in_and_cleans_up(
    tmp_path, isolated_auth_store, monkeypatch
):
    _fake_grok_cli_installed(monkeypatch)
    auth_file = _write_cli_auth(
        tmp_path,
        {"https://accounts.x.ai/sign-in": {"key": _jwt_with_exp(int(time.time()) - 100)}},
    )
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", auth_file)

    stub, log = _AppStub(), _Log()
    stub._grok_api_cmd("", log)

    # Expired session: no connect, stale imported token cleaned up, and an
    # interactive re-login is launched (force=True) instead of a dead-end error.
    assert stub.connected == []
    assert isolated_auth_store.get("grok-cli") is None
    assert len(stub.login_launched) == 1
    launch = stub.login_launched[0]
    assert launch["product"] == "grok"
    assert launch["force"] is True
    assert "expired" in launch["reason"].lower()


def test_grok_api_off_removes_token(isolated_auth_store):
    isolated_auth_store.set("grok-cli", OAuthAuth(access="tok", refresh="", expires=0))

    stub, log = _AppStub(), _Log()
    stub._grok_api_cmd("off", log)

    assert isolated_auth_store.get("grok-cli") is None
    assert stub.connected == []


# --- CLI model catalog (`grok models`) ------------------------------------------


def test_parse_cli_models_output_authenticated():
    text = """
Default model: grok-build

Available models:
  - grok-build (default)
  - grok-4.5
  * grok-composer-2.5-fast  fast agentic coding
  grok-4.3
"""
    parsed = grok_cli_auth.parse_cli_models_output(text)
    assert parsed["default"] == "grok-build"
    assert parsed["models"] == ["grok-build", "grok-4.5", "grok-composer-2.5-fast", "grok-4.3"]


def test_parse_cli_models_output_unauthenticated():
    # Exact shape observed from `grok models` when logged out.
    text = "You are not authenticated.\n\nDefault model: grok-build\n\nAvailable models:\n"
    parsed = grok_cli_auth.parse_cli_models_output(text)
    assert parsed["default"] == "grok-build"
    assert parsed["models"] == []


def _isolate_catalog_to_stdout(monkeypatch, tmp_path):
    """Skip the cache file and proxy so tests can drive `grok models` stdout."""
    monkeypatch.setattr(grok_cli_auth, "GROK_MODELS_CACHE_FILE", tmp_path / "missing-cache.json")
    monkeypatch.setattr(grok_cli_auth, "fetch_proxy_models", lambda: {"default": "", "models": []})


def test_cached_cli_models_runs_once_and_clears(tmp_path, monkeypatch):
    calls = []

    class _Proc:
        returncode = 0
        stdout = "Default model: grok-build\n\nAvailable models:\n  grok-4.5\n"
        stderr = ""

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return _Proc()

    grok_cli_auth.clear_cli_models_cache()
    _isolate_catalog_to_stdout(monkeypatch, tmp_path)
    monkeypatch.setattr(grok_cli_auth.shutil, "which", lambda name: "/usr/local/bin/grok")
    monkeypatch.setattr(grok_cli_auth.subprocess, "run", fake_run)

    first = grok_cli_auth.cached_cli_models()
    second = grok_cli_auth.cached_cli_models()
    assert first["models"] == ["grok-4.5"]
    assert second is first
    assert len(calls) == 1

    grok_cli_auth.clear_cli_models_cache()
    grok_cli_auth.cached_cli_models()
    assert len(calls) == 2
    grok_cli_auth.clear_cli_models_cache()


def test_cached_cli_models_ignores_failed_stdout_and_stderr(tmp_path, monkeypatch):
    class _Proc:
        returncode = 1
        stdout = "Available models:\n  fake-from-failed-command\n"
        stderr = "Available models:\n  warning-looking-like-model\n"

    _isolate_catalog_to_stdout(monkeypatch, tmp_path)
    monkeypatch.setattr(grok_cli_auth.shutil, "which", lambda _name: "/usr/local/bin/grok")
    monkeypatch.setattr(grok_cli_auth.subprocess, "run", lambda *_args, **_kwargs: _Proc())
    grok_cli_auth.clear_cli_models_cache()

    listing = grok_cli_auth.cached_cli_models()
    assert listing["default"] == ""
    assert listing["models"] == []

    grok_cli_auth.clear_cli_models_cache()


def test_read_models_cache_file_ids_only(tmp_path):
    cache = tmp_path / "models_cache.json"
    cache.write_text(
        json.dumps(
            {
                "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "auth_method": "session",
                "models": {
                    "grok-4.6": {
                        "api_key": "must-not-leak",
                        "info": {
                            "id": "grok-4.6",
                            "name": "Grok 4.6",
                            "description": "latest",
                            "context_window": 500000,
                            "max_completion_tokens": 8192,
                        },
                    },
                    "grok-4.5": {"info": {"id": "grok-4.5", "name": "Grok 4.5"}},
                },
            }
        )
    )

    listing = grok_cli_auth.read_models_cache_file(cache)

    assert listing["models"] == ["grok-4.6", "grok-4.5"]
    assert listing["default"] == ""
    assert listing["source"] == "cache"
    assert "api_key" not in json.dumps(listing["details"])
    assert listing["details"]["grok-4.6"]["context_window"] == 500000


def test_read_models_cache_file_ignores_api_key_auth(tmp_path):
    cache = tmp_path / "models_cache.json"
    cache.write_text(
        json.dumps(
            {
                "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "auth_method": "api_key",
                "models": {"grok-4.6": {"info": {"id": "grok-4.6"}}},
            }
        )
    )

    listing = grok_cli_auth.read_models_cache_file(cache)

    assert listing["models"] == []


def test_grok_cli_picker_uses_live_cli_catalog(monkeypatch):
    """The picker must show what `grok models` reports (e.g. grok-composer)."""
    from superqode.providers.models import get_models_for_provider

    monkeypatch.setattr(
        grok_cli_auth,
        "cached_cli_models",
        lambda: {"default": "grok-build", "models": ["grok-4.5", "grok-composer-2.5-fast"]},
    )

    models = get_models_for_provider("grok-cli")

    # Default alias is prepended; CLI order is preserved; new families appear.
    assert list(models) == ["grok-build", "grok-4.5", "grok-composer-2.5-fast"]
    composer = models["grok-composer-2.5-fast"]
    assert composer.provider == "grok-cli"
    assert "Grok CLI catalog" in composer.description
    assert composer.context_window == 0
    assert composer.max_output == 0
    assert composer.capabilities == []
    # Known ids keep their curated metadata.
    assert models["grok-4.5"].context_window == 500000


def test_grok_cli_picker_falls_back_to_builtin_when_logged_out(monkeypatch):
    from superqode.providers import models as model_db
    from superqode.providers.models import get_models_for_provider

    monkeypatch.setattr(grok_cli_auth, "cached_cli_models", lambda: {"default": "", "models": []})
    monkeypatch.setattr(model_db, "_use_live_data", False)
    monkeypatch.setattr(model_db, "_live_models", None)
    monkeypatch.setattr(model_db, "_live_autoload_attempted", True)

    models = get_models_for_provider("grok-cli")

    assert "grok-4.7" in models  # builtin snapshot still works offline
    assert "grok-4.5" in models


# --- :grok models / :grok model TUI surface --------------------------------------


def test_grok_cmd_routes_models_and_model_subcommands():
    from superqode.app_main import SuperQodeApp

    calls = []

    class _Stub:
        def _show_grok_models(self, log):
            calls.append("models")

        def _show_grok_model_picker(self, log):
            calls.append("picker")

        def _grok_select_model(self, rest, log):
            calls.append(("select", rest))

        def _grok_api_cmd(self, rest, log):
            calls.append(("api", rest))

    SuperQodeApp._grok_cmd(_Stub(), "models", _Log())
    SuperQodeApp._grok_cmd(_Stub(), "model", _Log())
    SuperQodeApp._grok_cmd(_Stub(), "model grok-4.7", _Log())
    SuperQodeApp._grok_cmd(_Stub(), "api grok-4.7", _Log())

    assert calls == ["models", "picker", ("select", "grok-4.7"), ("api", "grok-4.7")]


class _PickerCapture:
    """Stand-in that records vendor-picker opens without a Textual app."""

    def __init__(self):
        self.picker_calls = []
        self.infos = []
        self.errors = []
        self.current_provider = ""
        self.current_model = ""

    def _grok_model_label(self, info):
        from superqode.app_main import SuperQodeApp

        return SuperQodeApp._grok_model_label(self, info)

    def _show_vendor_model_picker(self, log, **kwargs):
        self.picker_calls.append(kwargs)
        return bool(kwargs.get("entries"))

    def _grok_api_cmd(self, rest, log):
        self.infos.append(("api", rest))


def test_show_grok_models_opens_vendor_picker_with_live_catalog(monkeypatch):
    from superqode.app_main import SuperQodeApp

    monkeypatch.setattr(grok_cli_auth, "clear_cli_models_cache", lambda: None)
    monkeypatch.setattr(
        grok_cli_auth,
        "cached_cli_models",
        lambda: {"default": "grok-build", "models": ["grok-4.5", "grok-composer-2.5-fast"]},
    )

    stub = _PickerCapture()
    # Bind mixin methods onto the capture stub.
    asyncio.run(SuperQodeApp._show_grok_models_async(stub, _Log()))

    assert len(stub.picker_calls) == 1
    call = stub.picker_calls[0]
    assert call["title"].startswith("Select Grok Subscription Model")
    ids = [entry[0] for entry in call["entries"]]
    assert "grok-composer-2.5-fast" in ids
    assert "grok-build" in ids  # default alias is inserted and selectable
    assert call["current"] == "grok-build"
    # Selecting a row must connect through the subscription harness path.
    call["on_choose"]("grok-4.5")
    assert stub.infos == [("api", "grok-4.5")]


def test_show_grok_models_probes_cli_off_the_ui_thread(monkeypatch):
    from superqode.app_main import SuperQodeApp

    main_thread = threading.get_ident()
    probe_threads = []

    def probe():
        probe_threads.append(threading.get_ident())
        return {"default": "grok-build", "models": ["grok-build"]}

    monkeypatch.setattr(grok_cli_auth, "clear_cli_models_cache", lambda: None)
    monkeypatch.setattr(grok_cli_auth, "cached_cli_models", probe)

    stub = _PickerCapture()
    asyncio.run(SuperQodeApp._show_grok_models_async(stub, _Log()))

    assert probe_threads
    assert probe_threads[0] != main_thread
    assert stub.picker_calls  # picker still opens after the off-thread probe


def test_show_grok_models_falls_back_when_logged_out(monkeypatch):
    from superqode.app_main import SuperQodeApp
    from superqode.providers import models as model_db

    # CLI present but not signed in → builtin catalog in the picker, with a
    # title hint to run grok login (not the install path).
    _fake_grok_cli_installed(monkeypatch)
    monkeypatch.setattr(grok_cli_auth, "clear_cli_models_cache", lambda: None)
    monkeypatch.setattr(grok_cli_auth, "cached_cli_models", lambda: {"default": "", "models": []})
    monkeypatch.setattr(model_db, "_use_live_data", False)
    monkeypatch.setattr(model_db, "_live_models", None)
    monkeypatch.setattr(model_db, "_live_autoload_attempted", True)

    stub = _PickerCapture()
    asyncio.run(SuperQodeApp._show_grok_models_async(stub, _Log()))

    assert len(stub.picker_calls) == 1
    call = stub.picker_calls[0]
    assert "builtin" in call["title"].lower()
    assert "grok login" in call["title"].lower()
    ids = [entry[0] for entry in call["entries"]]
    assert "grok-4.5" in ids  # builtin snapshot


def test_grok_model_picker_requires_login(tmp_path, isolated_auth_store, monkeypatch):
    from superqode.app_main import SuperQodeApp

    _fake_grok_cli_installed(monkeypatch)
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", tmp_path / "missing.json")

    class _Stub:
        def __init__(self):
            self.picker_calls = []
            self.login_launched = []

        def _begin_subscription_login(
            self, product, log, *, on_success=None, reason="", force=False
        ):
            self.login_launched.append({"product": product, "force": force})
            return True

        def _import_grok_token(self, log, **kwargs):
            return SuperQodeApp._import_grok_token(self, log, **kwargs)

        def _grok_model_label(self, info):
            return SuperQodeApp._grok_model_label(self, info)

        def _show_grok_models_async(self, log):
            self.picker_calls.append("models-async")
            return SuperQodeApp._show_grok_models_async(self, log)

        def _show_grok_model_picker_async(self, log):
            return SuperQodeApp._show_grok_model_picker_async(self, log)

        def _show_vendor_model_picker(self, log, **kwargs):
            self.picker_calls.append(("vendor", kwargs.get("title")))
            return True

        def run_worker(self, coroutine, **_kwargs):
            asyncio.run(coroutine)

    # Signed out with the CLI installed → launch login (not a dead-end error),
    # and do not open the picker until credentials land.
    stub, log = _Stub(), _Log()
    SuperQodeApp._show_grok_model_picker(stub, log)
    assert stub.picker_calls == []
    assert len(stub.login_launched) == 1
    assert stub.login_launched[0]["product"] == "grok"

    # With a login present the shared vendor picker opens.
    auth_file = _write_cli_auth(tmp_path, {"https://accounts.x.ai/sign-in": {"key": "sess-ok"}})
    monkeypatch.setattr(grok_cli_auth, "GROK_AUTH_FILE", auth_file)
    monkeypatch.setattr(grok_cli_auth, "clear_cli_models_cache", lambda: None)
    monkeypatch.setattr(
        grok_cli_auth,
        "cached_cli_models",
        lambda: {"default": "grok-4.6", "models": ["grok-4.6", "grok-4.5"]},
    )
    stub, log = _Stub(), _Log()
    SuperQodeApp._show_grok_model_picker(stub, log)
    assert any(
        (isinstance(c, tuple) and c[0] == "vendor") or c == "models-async"
        for c in stub.picker_calls
    )
    assert stub.login_launched == []


def test_grok_model_label_keeps_id_and_context():
    from superqode.app_main import SuperQodeApp
    from superqode.providers.models import ModelInfo

    info = ModelInfo(
        id="grok-composer-2.5-fast",
        name="Grok Composer",
        provider="grok-cli",
        context_window=256000,
        description="Fast coding model on your subscription.",
    )
    label = SuperQodeApp._grok_model_label(object.__new__(SuperQodeApp), info)
    assert "grok-composer-2.5-fast" in label
    assert "256K" in label
    assert "Fast coding" in label
