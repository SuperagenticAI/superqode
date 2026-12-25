"""Local-only setup, native harness decisions, and Factory route isolation."""

import json
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
import yaml
from click.testing import CliRunner
from test_desktop_service import desktop  # noqa: F401

from superqode.commands.local import local
from superqode.desktop_service import local_models
from superqode.factory.rlm_architect import architect_factory
from superqode.local import engines, guidance, inventory, servers, start, workbench
from superqode.local.hardware import HardwareProfile
from superqode.providers.huggingface.fetch import HubModel


def test_native_choices_start_lean_and_never_auto_enable_web_or_recursion():
    for ctx in [2048, 4096, 8192, 32768, 131072]:
        item = guidance.advice(ctx)
        assert item["harness"] in {"core", "silicon"}
        assert {o["id"] for o in item["options"]} == {"core", "silicon", "pipy", "workbench", "rlm"}
    assert guidance.advice(4096)["harness"] == "silicon"
    assert guidance.advice(8192)["harness"] == "core"
    assert guidance.advice(16384, task="search")["harness"] == "silicon"
    assert guidance.advice(4096, task="factory")["harness"] == "core"
    assert guidance.advice(8192, engine="apple-foundation")["harness"] == "silicon"
    assert not guidance.advice(16384, tools=False)["harness"]
    assert not guidance.advice(16384, available=["workbench", "rlm"])["harness"]


def test_loaded_and_saved_windows_are_upper_bounds(monkeypatch):
    monkeypatch.setattr(guidance, "configured_context", lambda *_: 8192)
    row = {
        "model": "small",
        "engine": "lmstudio",
        "metadata": {
            "size_bytes": 1024**3,
            "max_context_length": 1000000,
            "loaded_instances": [{"config": {"context_length": value}} for value in [65536, 4096]],
        },
    }
    hw = HardwareProfile("darwin", True, unified_memory_gb=64)
    result = guidance.recommend(row, hw)
    assert result["context"] == 4096 and "one file" in result["scope"]
    assert result["context_source"] == "loaded limit"
    row["metadata"]["loaded_instances"] = []
    assert guidance.recommend(row, hw)["context"] == 8192


def test_upstream_tag_cannot_return_via_openai_listing(monkeypatch):
    rows = [
        {"model": "innocent", "remote_host": "example.invalid"},
        {"name": "example", "remote_model": "x"},
    ]
    monkeypatch.setattr(inventory, "_get_json", lambda *_: {"models": rows})
    assert inventory.ollama_advertised_models() == []
    assert local_models.available("ollama")["models"] == []


def test_server_identity_matters_on_shared_port(monkeypatch):
    monkeypatch.setattr(engines, "_http_json", lambda *_: {"data": [{"id": "generic"}]})
    assert not engines.detect_ds4().running
    assert not engines.detect_python_engine("vllm", "vllm", 8000).running
    assert engines.identified_server({"data": [{"id": "a", "owned_by": "ds4.c"}]}, "ds4")
    assert engines.identified_server({"data": [{"id": "b", "owned_by": "vllm"}]}, "vllm")

    def missing(*args, **kwargs):
        raise HTTPError("http://127.0.0.1", 404, "missing", {}, None)

    monkeypatch.setattr(servers, "urlopen", missing)
    assert not servers._probe("http://127.0.0.1/health")


def test_binding_preview_leaves_previous_selection_intact(desktop, monkeypatch):
    service, project, _ = desktop
    monkeypatch.setattr(
        local_models,
        "available",
        lambda _: {
            "provider": "lmstudio",
            "models": ["ok"],
            "endpoint": "http://127.0.0.1:1234/v1",
        },
    )
    params = dict(project=project["id"], engine="lmstudio", model="ok", harness="core")
    service.dispatch("local.models.use", params)
    before = service._all("SELECT * FROM local_model_bindings")
    preview = service.dispatch("local.models.use", dict(params, harness="silicon", preview=True))
    assert preview["harness"] == "silicon"
    assert service._all("SELECT * FROM local_model_bindings") == before


@pytest.fixture
def installed(monkeypatch):
    calls = []
    manager = SimpleNamespace(
        is_running=lambda name: False,
        is_installed=lambda name: True,
        start=lambda *a, **kw: calls.append((a, kw)),
    )
    monkeypatch.setattr(start, "get_manager", lambda: manager)
    monkeypatch.setattr(start, "gguf_choices", lambda _: [])
    monkeypatch.setattr(
        start, "detect_hardware", lambda: HardwareProfile("darwin", True, unified_memory_gb=32)
    )
    monkeypatch.setattr(
        start,
        "installed_chat_models",
        lambda: [
            {"model": "big", "engine": "ollama", "size_gb": 128},
            {"model": "mine", "engine": "ollama", "size_gb": 4},
        ],
    )
    return calls


def test_cli_preview_and_automatic_selection(installed, monkeypatch):
    runner = CliRunner()
    result = runner.invoke(local, ["start", "--json"])
    assert result.exit_code == 0, result.output
    plan = json.loads(result.output)
    assert plan["model"] == "mine" and plan["harness"] == "core"
    assert (
        runner.invoke(
            local, ["start", "--engine", "ollama", "--task", "factory", "--preview"]
        ).exit_code
        == 0
    )
    assert not installed
    captured = {}
    monkeypatch.setattr("superqode.app.run_textual_app", lambda **kw: captured.update(kw))
    result = runner.invoke(local, ["start", "--model", "mine", "--harness", "pipy"])
    assert result.exit_code == 0, result.output
    assert captured["local_start"]["harness"] == "pipy"
    assert not installed


def test_start_rechecks_exact_identity_and_never_downloads(installed, monkeypatch):
    plan = start.preview(engine="ollama")
    monkeypatch.setenv("OLLAMA_HOST", "https://example.invalid")
    with pytest.raises(ValueError, match="default local port"):
        start.connect(plan)
    assert not installed
    monkeypatch.delenv("OLLAMA_HOST")
    monkeypatch.setattr(local_models, "available", lambda _: {"models": ["wrong"]})
    with pytest.raises(ValueError, match="did not advertise"):
        start.connect(plan)
    assert len(installed) == 1 and installed[0][1]["allow_download"] is False


@pytest.mark.asyncio
async def test_terminal_native_launch_and_reentry(installed, monkeypatch):
    from superqode.app.mixins.local_models import LocalModelsMixin

    connected = []
    chosen = []
    session = SimpleNamespace(connected=False)
    pure = SimpleNamespace(select_harness=chosen.append, session=session)
    app = SimpleNamespace(
        is_busy=False,
        _pure_mode=pure,
        _ensure_pure_mode=lambda: pure,
        _refresh_harness_panel=lambda: None,
        _connect_local_mode=lambda p, m, log: connected.append((p, m)),
    )
    errors = []
    log = SimpleNamespace(add_info=lambda *_: None, add_error=errors.append)
    monkeypatch.setattr(start, "connect", lambda p: p["model"])
    await LocalModelsMixin._local_quick_start(app, log, "ollama mine silicon")
    assert chosen == ["silicon"] and connected == [("ollama", "mine")]
    session.connected = True
    await LocalModelsMixin._local_quick_start(app, log, "ollama mine core")
    assert len(errors) == 1 and chosen == ["silicon"]


def test_online_trends_require_explicit_request(monkeypatch):
    calls = []

    def search(q, **kwargs):
        calls.append((q, kwargs))
        return [HubModel(id="mlx-community/Example-3B"), HubModel(id="other/embed-special")]

    monkeypatch.setattr("superqode.providers.huggingface.fetch.search_hub", search)
    monkeypatch.setattr("superqode.local.labs.search_hub_trusted", search)
    assert CliRunner().invoke(local, ["search", "qwen4"]).exit_code == 0
    assert not calls
    rows = workbench.search("", "trending", "mlx", token="never-transmit")
    assert [r["id"] for r in rows] == ["mlx-community/Example-3B"]
    assert calls == [("", dict(kind="mlx", sort="trending_score", limit=24, token=False))]
    assert "untested" in rows[0]["origin"]


@pytest.mark.asyncio
@pytest.mark.parametrize("harness", ["core", "silicon"])
async def test_local_factory_worker_has_private_route_and_explicit_template(tmp_path, harness):
    proposal = await architect_factory(
        tmp_path,
        description="Fix the tests",
        use_monty=False,
        local_harness=harness,
        execution_model="ollama/fixture",
    )
    data = yaml.safe_load(proposal["yaml"])
    assert data["default_route"] == "private"
    coder = data["inference"]["harnesses"]["coder"]
    assert (coder["template"], coder["model"]) == (harness, "ollama/fixture")
    assert not (tmp_path / ".superqode" / "factory.yaml").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings",
    [
        {"execution_model": "ollama/remote:cloud"},
        {"execution_model": "openai/remote"},
        {"allow_cloud": True},
        {"local_harness": "rlm"},
        {"provider": "openai", "model": "external"},
    ],
)
async def test_factory_rejects_mixed_routes_before_model_call(tmp_path, settings):
    opts = dict(local_harness="core", execution_model="ollama/local-model")
    with pytest.raises(ValueError):
        await architect_factory(tmp_path, use_monty=False, **{**opts, **settings})


@pytest.mark.asyncio
async def test_private_architect_preserves_goal_and_limits_output(tmp_path, monkeypatch):
    from superqode.local import context_contract
    from superqode.factory import authoring

    calls = []

    class Gateway:
        async def chat_completion(self, **kw):
            calls.append(kw)
            return SimpleNamespace(content="{}", usage=None)

    monkeypatch.setattr(context_contract, "requested_context", lambda *_: 2048)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'test'\n" + "# sample file\n" * 150)
    opts = dict(provider="ollama", model="fixture", local_harness="silicon", gateway=Gateway())
    result = await authoring.architect(tmp_path, "Run smoke tests", **opts)
    assert len(calls) == 2
    assert all(req["max_tokens"] <= 512 and not req["tools"] for req in calls)
    assert all(json.loads(req["messages"][1].content)["goal"] == "Run smoke tests" for req in calls)
    assert result["proposal_only"]
    with pytest.raises(ValueError, match="Shorten the goal"):
        await authoring.architect(tmp_path, "goal" * 1000, **opts)
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_mounted_local_start_skips_catalog_and_selects_harness(
    installed, monkeypatch, tmp_path
):
    from superqode.app_main import SuperQodeApp

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SUPERQODE_CONNECT", raising=False)
    monkeypatch.setenv("SUPERQODE_VIM_MODE", "0")
    events = []
    monkeypatch.setattr(SuperQodeApp, "_prewarm_litellm", lambda self: None)
    monkeypatch.setattr(
        SuperQodeApp, "_start_models_dev_refresh", lambda self: events.append("models")
    )
    monkeypatch.setattr(
        SuperQodeApp, "_start_acp_registry_refresh", lambda self: events.append("acp")
    )
    monkeypatch.setattr(
        SuperQodeApp,
        "_connect_local_mode",
        lambda self, p, m, log: events.append((p, m, self._pure_mode._harness_definition.id)),
    )
    monkeypatch.setattr(start, "connect", lambda plan: plan["model"])
    app = SuperQodeApp(local_start=start.preview(engine="ollama", model="mine", harness="silicon"))
    async with app.run_test(size=(100, 32)) as pilot:
        for _ in range(10):
            await pilot.pause()
            if events:
                break
        assert events == [("ollama", "mine", "silicon")]


def test_worker_option_requires_an_explicit_model():
    from superqode.commands.factory_authoring import describe

    res = CliRunner().invoke(describe, ["--rlm", "--local-worker", "core"])
    assert res.exit_code == 2 and "--local-worker requires" in res.output


def test_running_mlx_is_a_choice_even_without_a_cached_snapshot(installed, monkeypatch):
    manager = start.get_manager()
    manager.is_running = lambda engine: engine == "mlx"
    monkeypatch.setattr(local_models, "available", lambda _: {"models": ["loaded-id"]})
    plan = start.preview(engine="mlx")
    assert plan["advertised"] and plan["model"] == "loaded-id"
    assert start.connect(plan) == "loaded-id" and not installed


@pytest.mark.parametrize("known_unloaded", [False, True])
def test_lmstudio_load_only_for_known_unloaded_models(installed, monkeypatch, known_unloaded):
    from superqode.local import lmstudio_api

    manager = start.get_manager()
    manager.is_running = lambda engine: True
    monkeypatch.setattr(inventory, "_get_json", lambda *args: {})
    row = {"key": "fixture", "loaded_instances": [], "openai_only": not known_unloaded}
    monkeypatch.setattr(lmstudio_api, "models", lambda: [row])
    monkeypatch.setattr(start, "installed_chat_models", inventory.lmstudio_advertised_models)
    loads = []
    monkeypatch.setattr(lmstudio_api, "load", lambda *args: loads.append(args))
    plan = start.preview(engine="lmstudio")
    assert start.connect(plan) == "fixture"
    assert loads == ([("fixture", plan["context"])] if known_unloaded else [])


def test_no_prompt_redirect_on_alternate_ollama_env(installed, monkeypatch):
    monkeypatch.setenv("OLLAMA_API_BASE", "https://example.invalid")
    with pytest.raises(ValueError, match="OLLAMA_API_BASE"):
        start.connect(start.preview(engine="ollama"))
    assert not installed
