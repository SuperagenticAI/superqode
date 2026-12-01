"""The harness route: pick a harness, confirm it, then pick its model."""

from __future__ import annotations

import pytest

from superqode.providers.connection_profiles import (
    CONNECT_MENU_BUILD,
    CONNECT_MENU_HARNESS,
    CONNECT_MENU_RLM,
    CONNECT_MENU_MODELS,
    CONNECT_MENU_PLAN,
    CONNECT_MENU_ROOT,
    CONNECT_MENU_TITLES,
    CONNECT_MENUS,
    connection_profile_ids,
    get_connection_profile,
    list_connection_profiles,
)


class FakeLog:
    def __init__(self):
        self.items = []

    def write(self, value):
        self.items.append(value.plain if hasattr(value, "plain") else str(value))

    def clear(self):
        pass

    def add_info(self, message):
        self.items.append(f"INFO {message}")

    def add_error(self, message):
        self.items.append(f"ERROR {message}")

    def add_warning(self, message):
        self.items.append(f"WARN {message}")

    def add_system(self, message):
        self.items.append(f"SYSTEM {message}")


class DispatchStub:
    """Records what a profile selection actually did."""

    def __init__(self):
        self.harness_commands = []
        self.menus = []

    def _reset_connect_selection_states(self):
        pass

    def _review_route_transition(self, runtime, connector, continuity, apply):
        from superqode.app.mixins.feedback import FeedbackMixin

        return FeedbackMixin._review_route_transition(self, runtime, connector, continuity, apply)

    def _clear_key_harness_session(self):
        # The app always has this; a stub that dispatches has to model it.
        self._key_harness_session = None
        self._pending_key_harness_route = None

    def _open_connect_screen(self, log):
        pass

    def _harness_cmd(self, args, log):
        self.harness_commands.append(args)

    def _show_connect_type_picker(self, log, menu=None, **kwargs):
        self.menus.append(menu)

    def _begin_key_harness(self, profile, log):
        from superqode.app.mixins.connect import ConnectMixin

        ConnectMixin._begin_key_harness(self, profile, log)

    def _begin_vendor_key(self, profile, log):
        self.vendor_keys = getattr(self, "vendor_keys", [])
        self.vendor_keys.append(profile.id)


def _card_renderer():
    """A real instance, so the card's helper methods bind to it."""
    from superqode.app.mixins.connect import ConnectMixin

    class Card(ConnectMixin):
        pass

    return Card()


def dispatch(profile_id):
    from superqode.app_main import SuperQodeApp

    stub = DispatchStub()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile(profile_id), FakeLog())
    return stub


# --- the root choices ---------------------------------------------------------


def test_root_offers_the_ways_to_get_a_harness():
    """Three owners you name, plus the loop that lives behind a protocol."""
    assert [(p.id, p.label) for p in list_connection_profiles(CONNECT_MENU_ROOT)] == [
        ("agents", "Connect to an existing harness"),
        ("models", "Connect models to SuperQode harnesses"),
        ("build", "Build your own harness (Advanced)"),
        ("systemone-models", "Connect with SystemOne models"),
        ("protocols", "Reach a remote agent with protocols"),
    ]


def test_root_names_native_superqode_harnesses_in_the_model_route():
    """The model route identifies the native harnesses the user can choose."""
    profiles = list_connection_profiles(CONNECT_MENU_ROOT)
    model_route = next(p for p in profiles if p.id == "models")
    assert (
        model_route.description
        == "Workbench, Core, RLM, PiPy, CodeGem for Gemini and Gemma, or build your own"
    )
    copy = " ".join(f"{p.label} {p.description}" for p in profiles if p.id != "models").lower()

    assert "superqode" not in copy


# --- step one: the harness ----------------------------------------------------


def test_harness_step_lists_workbench_first_as_the_recommended_start():
    profiles = list_connection_profiles(CONNECT_MENU_HARNESS)

    assert [p.id for p in profiles] == [
        "harness-workbench",
        "harness-core",
        "harness-rlm",
        "harness-pipy",
        "harness-codegem",
        "harness-systemone",
        "harness-presets",
        "harness-repo",
    ]
    # Workbench is the recommended start, and the row says why.
    assert profiles[0].label == "Workbench (recommended)"
    assert "Web search and MCP are enabled" in profiles[0].description
    assert profiles[1].label == "Core"


def test_the_second_root_choice_opens_the_harness_step():
    assert dispatch("models").menus == [CONNECT_MENU_HARNESS]


def test_choosing_a_harness_activates_it():
    """Selecting a harness switches to it."""
    assert dispatch("harness-core").harness_commands == ["switch core"]
    assert dispatch("harness-rlm").menus == [CONNECT_MENU_RLM]
    assert dispatch("harness-workbench").harness_commands == ["switch workbench"]
    assert dispatch("harness-pipy").harness_commands == ["switch pipy"]
    assert dispatch("harness-codegem").harness_commands == ["switch codegem"]


def test_codegem_provider_choices_match_its_execution_contract():
    from types import SimpleNamespace
    from superqode.app.mixins.connect import ConnectMixin
    from superqode.harness.templates import codegem_template

    stub = SimpleNamespace(_pure_mode=SimpleNamespace(_harness_spec=codegem_template()))
    assert ConnectMixin._key_harness_allowlist(stub, "local") == {"ollama", "lmstudio", "llamacpp"}
    assert ConnectMixin._key_harness_allowlist(stub, "byok") == {"google"}


def test_rlm_options_offer_local_boundaries_and_explicit_routing():
    from superqode.providers.connection_profiles import parent_menu

    profiles = list_connection_profiles(CONNECT_MENU_RLM)
    assert [p.id for p in profiles] == [
        "rlm-host",
        "rlm-docker",
        "rlm-monty",
        "rlm-a2a",
        "rlm-hybrid",
        "rlm-hybrid-docker",
        "rlm-selective",
        "rlm-settings",
    ]
    assert parent_menu(CONNECT_MENU_RLM) == CONNECT_MENU_HARNESS
    assert CONNECT_MENU_RLM in CONNECT_MENUS
    assert "optional" in CONNECT_MENU_TITLES[CONNECT_MENU_RLM][1]
    for profile_id, runtime in (
        ("rlm-host", "rlm"),
        ("rlm-docker", "rlm-docker"),
        ("rlm-monty", "rlm-monty"),
    ):
        assert dispatch(profile_id).harness_commands == [f"switch {runtime}"]


@pytest.mark.parametrize("profile_id", ["rlm-host", "rlm-docker", "rlm-monty"])
def test_rlm_execution_choice_branches_existing_worker_to_apply_sandbox(profile_id):
    from types import SimpleNamespace
    from superqode.app_main import SuperQodeApp

    stub = DispatchStub()
    stub._pure_mode = SimpleNamespace(get_current_session_id=lambda: "existing-root")
    profile = get_connection_profile(profile_id)
    SuperQodeApp._dispatch_connection_profile(stub, profile, FakeLog())
    assert stub.harness_commands == [f"switch {profile.runtime} --fork"]


@pytest.mark.parametrize("active_template", ["core", "rlm-monty"])
def test_connect_optional_a2a_opens_shared_setup_without_enabling_routes(active_template):
    from types import SimpleNamespace
    from superqode.app_main import SuperQodeApp
    from superqode.harness.templates import get_harness_template

    class Stub(DispatchStub):
        _pure_mode = SimpleNamespace(_harness_spec=get_harness_template(active_template))

        def _open_rlm_routing(self, log, **kwargs):
            self.routing = kwargs

    stub = Stub()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("rlm-a2a"), FakeLog())
    spec = stub.routing["spec"]
    assert spec.runtime.backend == "rlm"
    assert spec.runtime.config.get("sandbox", "host") == (
        "monty" if active_template == "rlm-monty" else "host"
    )
    assert not spec.runtime.config["a2a"]["enabled"]
    assert not spec.runtime.config["a2a"]["hosted_enabled"]
    assert stub.harness_commands == []
    stub.routing["on_back"]()
    assert stub.menus == [CONNECT_MENU_RLM]


def test_systemone_selection_switches_to_the_coding_harness():
    selected = dispatch("harness-systemone")
    assert selected.harness_commands == ["switch systemone"]
    profile = get_connection_profile("harness-systemone")
    assert profile.label == "SystemOne"
    assert profile.available


def test_the_harness_catalog_never_offers_vendor_or_acp_agents(tmp_path, monkeypatch):
    """The harness catalogue excludes vendor and ACP agents."""
    monkeypatch.chdir(tmp_path)

    from superqode.app.mixins.connect import ConnectMixin

    class CatalogStub(ConnectMixin):
        def __init__(self):
            self.kwargs = None

        def _reset_connect_selection_states(self):
            pass

        def _show_harness_picker(self, log, **kwargs):
            self.kwargs = kwargs

    for profile_id in ("harness-presets", "harness-repo"):
        stub = CatalogStub()
        stub._dispatch_connection_profile(get_connection_profile(profile_id), FakeLog())
        entries = stub.kwargs["catalog_entries"]
        assert entries, profile_id
        # Everything offered is a HarnessSpec we ship or the repo defines.
        for entry in entries:
            assert entry.source in {
                "built-in",
                "built-in-template",
                "optional:rlm-code",
                "optional:tau",
                "optional:uhp",
                "optional:deepseek-harness",
                "optional:deepagents",
                "optional:strands",
                "file",
                "registry",
            }


def test_switching_a_harness_says_what_it_can_do(tmp_path, monkeypatch):
    """The switch card states what the harness can do."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SUPERQODE_HARNESS", "core")

    from pathlib import Path

    from superqode.app_main import SuperQodeApp
    from superqode.harness import list_harnesses

    entry = next(e for e in list_harnesses(Path.cwd()) if e.id == "workbench")
    log = FakeLog()
    SuperQodeApp._write_harness_detail_card(SuperQodeApp(), entry, log)

    rendered = log.items[-1]
    assert "Runtime" in rendered
    assert "Tools" in rendered
    assert "Sandbox" in rendered
    assert "MCP" in rendered
    assert "shell" in rendered


def test_a_host_executing_harness_states_its_permissions_on_every_route(tmp_path, monkeypatch):
    """`:connect harness-rlm` and `:harness switch` skip the picker warning."""
    monkeypatch.chdir(tmp_path)

    from pathlib import Path

    from superqode.app_main import SuperQodeApp
    from superqode.harness import list_harnesses

    entry = next(e for e in list_harnesses(Path.cwd()) if e.id == "rlm")
    assert entry.spec.metadata["selection_warning"]

    log = FakeLog()
    SuperQodeApp._write_harness_detail_card(SuperQodeApp(), entry, log)

    rendered = log.items[-1]
    assert "Warning" in rendered
    assert "permissions of" in rendered
    assert "no approval prompts or sandbox" in rendered


def test_a_no_tool_harness_says_it_cannot_change_code(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    from pathlib import Path

    from superqode.app_main import SuperQodeApp
    from superqode.harness import list_harnesses

    entry = next(e for e in list_harnesses(Path.cwd()) if e.id == "no-tool")
    log = FakeLog()
    SuperQodeApp._write_harness_detail_card(SuperQodeApp(), entry, log)

    assert "not change it" in log.items[-1]


def test_a_subscription_row_states_the_route_we_take_to_it():
    """Each subscription row states the transport used to reach it."""
    from superqode.providers.connection_profiles import CONNECT_MENU_VENDORS

    badges = {p.id: p.badges for p in list_connection_profiles(CONNECT_MENU_VENDORS)}

    assert badges["codex"][-1] == "via CLI"
    assert badges["cursor"][-1] == "via ACP"
    assert badges["antigravity"][-1] == "via CLI"
    # Copilot really does take either route, and the dispatcher prefers the SDK.
    assert badges["copilot"][-1] == "via SDK or CLI"


# --- existing harnesses: subscriptions and ACP are different kinds ------------


@pytest.mark.parametrize(
    "menu_version,expected",
    [
        (
            "v1",
            [
                ("agent-subscriptions", "Subscriptions"),
                ("agent-acp", "ACP agents"),
                ("other-harnesses", "Other harnesses"),
            ],
        ),
        (
            "v2",
            [
                ("agent-subscriptions", "Subscriptions"),
                ("agent-acp", "ACP"),
                ("agent-open-harnesses", "Open harnesses"),
                ("agent-closed-harnesses", "Closed harnesses"),
                ("agent-by-language", "By language"),
            ],
        ),
    ],
)
def test_existing_harnesses_is_three_categories_you_step_into(menu_version, expected, monkeypatch):
    """Existing harnesses split by connection kind; v2 replaces Other with Open/Closed."""
    monkeypatch.setenv("SUPERQODE_CONNECT_MENU", menu_version)
    from superqode.providers.connection_profiles import CONNECT_MENU_AGENTS

    assert [(p.id, p.label) for p in list_connection_profiles(CONNECT_MENU_AGENTS)] == expected
    if menu_version == "v1":
        assert "Closed harnesses" not in {
            p.label for p in list_connection_profiles(CONNECT_MENU_AGENTS)
        }


def test_each_category_opens_its_own_screen():
    from superqode.providers.connection_profiles import CONNECT_MENU_VENDORS

    assert dispatch("agent-subscriptions").menus == [CONNECT_MENU_VENDORS]


def test_open_category_opens_the_open_list():
    from superqode.providers.connection_profiles import CONNECT_MENU_OPEN

    assert dispatch("agent-open-harnesses").menus == [CONNECT_MENU_OPEN]
    assert dispatch("open-harnesses").menus == [CONNECT_MENU_OPEN]


def test_closed_category_opens_the_closed_list():
    from superqode.providers.connection_profiles import CONNECT_MENU_CLOSED

    assert dispatch("agent-closed-harnesses").menus == [CONNECT_MENU_CLOSED]
    assert dispatch("closed-harnesses").menus == [CONNECT_MENU_CLOSED]


def test_selecting_droid_key_uses_vendor_key_not_harness_switch():
    stub = dispatch("droid-key")
    assert stub.harness_commands == []
    assert getattr(stub, "vendor_keys", []) == ["droid-key"]


def test_other_harnesses_aliases_to_open_under_v2(monkeypatch):
    monkeypatch.setenv("SUPERQODE_CONNECT_MENU", "v2")
    from superqode.providers.connection_profiles import CONNECT_MENU_OPEN

    assert dispatch("other-harnesses").menus == [CONNECT_MENU_OPEN]


def test_selecting_an_open_row_switches_that_optional_harness():
    assert dispatch("tau").harness_commands == ["switch tau"]
    assert dispatch("deepseek-harness").harness_commands == ["switch deepseek-harness"]
    assert dispatch("deepagents").harness_commands == ["switch deepagents"]


def test_the_acp_category_opens_the_original_catalogue_screen():
    """The ACP category hands off to the existing catalogue screen."""
    from superqode.app_main import SuperQodeApp

    class AcpStub(DispatchStub):
        def __init__(self):
            super().__init__()
            self.opened = 0

        def _show_agents(self, log, **kwargs):
            self.opened += 1

    stub = AcpStub()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("agent-acp"), FakeLog())
    assert stub.opened == 1

    # `:connect acp` keeps working and lands in the same place.
    stub = AcpStub()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("acp"), FakeLog())
    assert stub.opened == 1


def test_selecting_muse_connects_native_session_runtime():
    from superqode.app_main import SuperQodeApp

    class MuseStub(DispatchStub):
        def __init__(self):
            super().__init__()
            self.shown = 0

        def _runtime_cmd(self, runtime, log):
            assert runtime == "muse"
            self.shown += 1

    stub = MuseStub()
    log = FakeLog()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("muse"), log)

    assert stub.shown == 1
    assert not [item for item in log.items if str(item).startswith("ERROR")]


def test_the_muse_key_row_gates_on_the_key_instead_of_erroring(monkeypatch):
    """`muse-key` uses an external CLI connector, separate from the account runtime.

    The branch matched `muse` and `antigravity` by id, so the Closed key row
    fell through to "Unsupported external CLI profile" and META_API_KEY was
    never read.
    """
    from superqode.app_main import SuperQodeApp

    monkeypatch.delenv("META_API_KEY", raising=False)

    from superqode.app.mixins.connect import ConnectMixin

    class KeyStub(DispatchStub, ConnectMixin):
        """DispatchStub's recorders win; ConnectMixin supplies the real key path."""

        def __init__(self):
            super().__init__()
            self.cards = []

        def _write_api_key_required_panel(self, log, **kwargs):
            self.cards.append(("panel", kwargs))

        def _write_harness_setup_card(self, log, entry, spec):
            self.cards.append(("setup", entry.id))

    stub = KeyStub()
    log = FakeLog()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("muse-key"), log)

    assert not [item for item in log.items if str(item).startswith("ERROR")]
    assert [kind for kind, _ in stub.cards] == ["panel"]
    _kind, kwargs = stub.cards[0]
    assert kwargs["env_vars"] == ("META_API_KEY",)
    assert kwargs["retry"] == ":connect muse-key"
    # No `meta` login: META_API_KEY is Muse's own key, not the BYOK slot.
    assert kwargs["login_id"] == ""

    monkeypatch.setenv("META_API_KEY", "sk-muse-test")
    stub = KeyStub()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("muse-key"), FakeLog())

    assert stub.cards == [("setup", "muse-key")]


def test_the_subscriptions_category_holds_every_plan_alphabetically():
    """Plan order follows visible names, regardless of installation status."""
    from superqode.providers.connection_profiles import CONNECT_MENU_VENDORS

    assert [p.id for p in list_connection_profiles(CONNECT_MENU_VENDORS)] == [
        "amp",
        "antigravity-acp",
        "antigravity",
        "codex",
        "codex-sdk",
        "cursor",
        "deepagents-code",
        "devin",
        "droid",
        "fx",
        "gemini-cli",
        "copilot",
        "glm-cli",
        "grok",
        "junie",
        "kimi-code",
        "kiro",
        "muse",
        "prime-agent",
        "qwen-code",
    ]


def test_the_subscription_screen_is_one_flat_list():
    from superqode.providers.connection_profiles import (
        CONNECT_MENU_VENDORS,
        display_ordered_profiles,
        grouped_menu_profiles,
    )

    groups = grouped_menu_profiles(CONNECT_MENU_VENDORS)
    assert [name for name, _profiles in groups] == [""]
    # What is drawn stays what selection indexes.
    assert [p.id for p in display_ordered_profiles(CONNECT_MENU_VENDORS)] == [
        p.id for p in list_connection_profiles(CONNECT_MENU_VENDORS)
    ]


def test_a_plan_that_needs_setup_says_so_on_its_own_row():
    """A plan needing setup states how to enable it."""
    from superqode.providers.connection_profiles import CONNECT_MENU_VENDORS

    for profile in list_connection_profiles(CONNECT_MENU_VENDORS):
        if not profile.available:
            assert profile.unavailable_hint, profile.id


def test_connecting_a_vendor_names_its_own_commands():
    """The connection card names the vendor's own controls."""
    card = _card_renderer()

    log = FakeLog()
    card._write_connection_teaching_card(
        log, label="Antigravity CLI", vendor_owned=True, harness="antigravity-cli"
    )
    rendered = log.items[-1]
    assert ":agy" in rendered
    assert ":antigravity status" in rendered

    log = FakeLog()
    card._write_connection_teaching_card(
        log, label="GitHub Copilot", vendor_owned=True, harness="copilot"
    )
    assert ":copilot" in log.items[-1]

    log = FakeLog()
    card._write_connection_teaching_card(
        log, label="Codex subscription", vendor_owned=True, harness="codex-sdk"
    )
    assert ":codex model" in log.items[-1]


def test_a_plain_model_connection_gets_no_vendor_commands():
    """A plain model connection gets no vendor command section."""
    log = FakeLog()
    _card_renderer()._write_connection_teaching_card(
        log, label="Ollama · gemma4", vendor_owned=False, harness="core"
    )
    rendered = log.items[-1]
    assert "commands" not in rendered.lower().split("when you're ready")[0]
    assert ":harness" in rendered


def test_back_walks_the_path_the_user_took():
    from superqode.providers.connection_profiles import (
        CONNECT_MENU_ACP,
        CONNECT_MENU_AGENTS,
        CONNECT_MENU_CLOSED,
        CONNECT_MENU_OPEN,
        CONNECT_MENU_VENDORS,
        parent_menu,
    )

    assert parent_menu(CONNECT_MENU_VENDORS) == CONNECT_MENU_AGENTS
    assert parent_menu(CONNECT_MENU_ACP) == CONNECT_MENU_AGENTS
    assert parent_menu(CONNECT_MENU_OPEN) == CONNECT_MENU_AGENTS
    assert parent_menu(CONNECT_MENU_CLOSED) == CONNECT_MENU_AGENTS
    assert parent_menu(CONNECT_MENU_AGENTS) == CONNECT_MENU_ROOT
    assert parent_menu(CONNECT_MENU_PLAN) == CONNECT_MENU_MODELS
    assert parent_menu(CONNECT_MENU_MODELS) == CONNECT_MENU_HARNESS
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS

    assert parent_menu(CONNECT_MENU_KEY_MODELS) == CONNECT_MENU_OPEN
    assert (
        parent_menu(CONNECT_MENU_KEY_MODELS, return_menu=CONNECT_MENU_CLOSED) == CONNECT_MENU_CLOSED
    )


def test_legacy_menu_names_land_on_the_right_category():
    from superqode.providers.connection_profiles import (
        CONNECT_MENU_ACP,
        CONNECT_MENU_MODELS,
        CONNECT_MENU_VENDORS,
        normalize_menu,
    )

    assert normalize_menu("subscriptions") == CONNECT_MENU_VENDORS
    assert normalize_menu("acp") == CONNECT_MENU_ACP
    assert normalize_menu("byok") == CONNECT_MENU_MODELS
    assert normalize_menu("nonsense") == CONNECT_MENU_ROOT


def test_v2_normalizes_other_harnesses_to_the_open_menu(monkeypatch):
    monkeypatch.setenv("SUPERQODE_CONNECT_MENU", "v2")
    from superqode.providers.connection_profiles import (
        CONNECT_MENU_OPEN,
        CONNECT_MENU_ROOT,
        normalize_menu,
    )

    assert normalize_menu("other-harnesses") == CONNECT_MENU_OPEN
    assert normalize_menu("open-harnesses") == CONNECT_MENU_OPEN
    monkeypatch.setenv("SUPERQODE_CONNECT_MENU", "v1")
    assert normalize_menu("other-harnesses") == CONNECT_MENU_ROOT


def test_model_step_offers_local_key_and_experimental_subscriptions():
    # BYOK is the term people search for; the parenthetical is what it means.
    assert [(p.id, p.label) for p in list_connection_profiles(CONNECT_MENU_MODELS)] == [
        ("local", "Local"),
        ("byok", "BYOK (use your own API key)"),
        ("plan", "Use your subscription (Alibaba Token Plan & more)"),
    ]


def test_key_models_menu_is_local_and_byok_without_plan():
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS

    assert [(p.id, p.label) for p in list_connection_profiles(CONNECT_MENU_KEY_MODELS)] == [
        ("local", "Local"),
        ("byok", "BYOK (use your own API key)"),
    ]
    # Native SuperQode model sources also expose experimental information cards.
    assert [p.id for p in list_connection_profiles(CONNECT_MENU_MODELS)] == [
        "local",
        "byok",
        "plan",
    ]


def test_the_two_steps_say_which_step_they_are():
    assert "Step 1 of 2" in CONNECT_MENU_TITLES[CONNECT_MENU_HARNESS][1]
    assert "Step 2 of 2" in CONNECT_MENU_TITLES[CONNECT_MENU_MODELS][1]


def test_back_from_the_model_step_returns_to_the_harness_step():
    from superqode.app_main import SuperQodeApp

    class BackStub(DispatchStub):
        _awaiting_connect_type = True
        _connect_menu = CONNECT_MENU_MODELS

        def query_one(self, *args, **kwargs):
            return FakeLog()

    stub = BackStub()
    assert SuperQodeApp.action_connect_menu_back(stub) is True
    assert stub.menus == [CONNECT_MENU_HARNESS]


def test_back_from_the_harness_step_returns_to_the_root():
    from superqode.app_main import SuperQodeApp

    class BackStub(DispatchStub):
        _awaiting_connect_type = True
        _connect_menu = CONNECT_MENU_HARNESS

        def query_one(self, *args, **kwargs):
            return FakeLog()

    stub = BackStub()
    assert SuperQodeApp.action_connect_menu_back(stub) is True
    assert stub.menus == [CONNECT_MENU_ROOT]


def test_selecting_an_available_open_row_starts_a_key_harness_session(monkeypatch):
    from types import SimpleNamespace

    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.connection_profiles import CONNECT_MENU_OPEN

    monkeypatch.setattr(
        "superqode.harness.resolve_harness",
        lambda *args, **kwargs: SimpleNamespace(available=False),
    )

    class Stub(DispatchStub):
        def __init__(self):
            super().__init__()
            self._key_harness_session = None
            self._pending_key_harness_route = None

        def _prompt_model_for_harness(self, *args, **kwargs):
            raise AssertionError("switch should be the real _harness_cmd in this test")

    stub = Stub()
    ConnectMixin._begin_key_harness(stub, get_connection_profile("tau"), FakeLog())
    assert stub.harness_commands == ["switch tau"]
    session = stub._key_harness_session
    assert isinstance(session, KeyHarnessSession)
    assert session.entry_id == "tau"
    assert session.after_auth == "switch-and-model"
    assert session.return_menu == CONNECT_MENU_OPEN
    assert session.openness == "open"


@pytest.mark.parametrize("profile_id", ("jcode", "letta", "warp", "zcode"))
def test_setup_card_rows_render_without_unknown_theme_keys(profile_id):
    """Open rows that cannot launch must still paint a card on click/Enter."""
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin):
        def __init__(self):
            self.harness_commands = []

        def _harness_cmd(self, args, log):
            self.harness_commands.append(args)

        def _begin_vendor_key(self, profile, log):
            raise AssertionError("setup-card rows must not take the vendor-key path")

    stub = Stub()
    log = FakeLog()
    ConnectMixin._begin_key_harness(stub, get_connection_profile(profile_id), log)
    assert stub.harness_commands == []
    body = "\n".join(log.items)
    assert get_connection_profile(profile_id).label in body
    assert "does not start its loop" in body or "cannot launch it yet" in body


def test_reset_connect_states_keeps_key_harness_session():
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("tau")
    spec = next(s for s in entry.auth if s.mode == "byok")
    session = KeyHarnessSession(
        entry_id="tau",
        openness="open",
        auth_spec=spec,
        return_menu="open-harnesses",
        after_auth="switch-and-model",
    )

    class Stub(ConnectMixin):
        def __init__(self):
            self._key_harness_session = session
            self._awaiting_byok_provider = True

    stub = Stub()
    stub._reset_connect_selection_states()
    assert stub._key_harness_session is session
    assert stub._awaiting_byok_provider is False


def test_esc_from_key_models_keeps_session_esc_to_agents_clears_it():
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.connection_profiles import (
        CONNECT_MENU_AGENTS,
        CONNECT_MENU_KEY_MODELS,
        CONNECT_MENU_OPEN,
    )
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("tau")
    spec = next(s for s in entry.auth if s.mode == "byok")
    session = KeyHarnessSession(
        entry_id="tau",
        openness="open",
        auth_spec=spec,
        return_menu=CONNECT_MENU_OPEN,
        after_auth="switch-and-model",
    )

    class Stub(ConnectMixin):
        def __init__(self):
            self._awaiting_connect_type = True
            self._connect_menu = CONNECT_MENU_KEY_MODELS
            self._key_harness_session = session
            self.menus = []

        def query_one(self, *args, **kwargs):
            return FakeLog()

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.menus.append(menu)
            self._connect_menu = menu

    stub = Stub()
    assert stub.action_connect_menu_back() is True
    assert stub.menus == [CONNECT_MENU_OPEN]
    assert stub._key_harness_session is session

    assert stub.action_connect_menu_back() is True
    assert stub.menus[-1] == CONNECT_MENU_AGENTS
    assert stub._key_harness_session is None


def test_return_to_model_step_reopens_key_models_when_session_is_set():
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("deepseek-harness")
    spec = next(s for s in entry.auth if s.mode == "byok")

    class Stub(ConnectMixin):
        def __init__(self):
            self._key_harness_session = KeyHarnessSession(
                entry_id="deepseek-harness",
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )
            self.menus = []

        def query_one(self, *args, **kwargs):
            return FakeLog()

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.menus.append(menu)

    stub = Stub()
    stub._return_to_model_step()
    assert stub.menus == [CONNECT_MENU_KEY_MODELS]


def test_prompt_model_for_harness_uses_key_models_when_session_is_set():
    from superqode.app.mixins.commands_impl import CommandImplMixin
    from superqode.app.mixins.connect import KeyHarnessSession
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("deepagents")
    spec = next(s for s in entry.auth if s.mode == "byok")

    class Stub(CommandImplMixin):
        def __init__(self):
            self._key_harness_session = KeyHarnessSession(
                entry_id="deepagents",
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )
            self.menus = []
            self._connect_context_note = ""

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.menus.append(menu)

    stub = Stub()
    stub._prompt_model_for_harness("DeepAgents (SDK)", FakeLog())
    assert stub.menus == [CONNECT_MENU_KEY_MODELS]
    assert "deepagents-code" not in (stub._connect_context_note or "").lower()


def test_connect_last_dispatches_acp_agent_not_profile_id(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin):
        def __init__(self):
            self.acp = []
            self.dispatched = []
            self.byok = []

        def _connect_acp_cmd(self, name, log):
            self.acp.append(name)

        def _dispatch_connection_profile(self, profile, log):
            self.dispatched.append(profile.id)

        def _connect_byok_mode(self, provider, model, log, *args, **kwargs):
            self.byok.append((provider, model))

    stub = Stub()
    stub._save_connection_config(
        category="acp",
        auth_mode="acp",
        harness_id="",
        profile_id="",
        acp_agent="opencode",
        openness="",
        provider="anthropic",
        model="ignored",
        transport="ACP",
        after_auth="",
    )
    stub._connect_last(FakeLog())
    assert stub.acp == ["opencode"]
    assert stub.dispatched == []
    assert stub.byok == []


def test_connect_last_applies_route_only_for_switch_and_model(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from superqode.app.mixins.commands_impl import CommandImplMixin
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin, CommandImplMixin):
        def __init__(self):
            self.routes = []
            self.harness_commands = []
            self._key_harness_session = None
            self._pending_key_harness_route = None
            self._connect_context_note = ""

        def _harness_cmd(self, args, log):
            self.harness_commands.append(args)
            self._prompt_model_for_harness("Tau", log)

        def _connect_byok_mode(self, provider, model, log, *args, **kwargs):
            self.routes.append(("byok", provider, model))

        def _connect_local_mode(self, provider, model, log, *args, **kwargs):
            self.routes.append(("local", provider, model))

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.routes.append(("menu", menu))

    stub = Stub()
    stub._save_connection_config(
        category="open-harnesses",
        auth_mode="byok",
        harness_id="tau",
        profile_id="tau",
        acp_agent="",
        openness="open",
        provider="anthropic",
        model="claude-sonnet-4-6",
        transport="harness-protocol",
        after_auth="switch-and-model",
    )
    stub._connect_last(FakeLog())
    assert stub.harness_commands == ["switch tau"]
    assert stub.routes == [("byok", "anthropic", "claude-sonnet-4-6")]
    assert stub._pending_key_harness_route is None


def test_connect_last_missing_extra_keeps_route_until_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from superqode.app.mixins.commands_impl import CommandImplMixin
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin, CommandImplMixin):
        def __init__(self):
            self.routes = []
            self.harness_commands = []
            self._key_harness_session = None
            self._pending_key_harness_route = None
            self._connect_context_note = ""

        def _harness_cmd(self, args, log):
            self.harness_commands.append(args)
            # Extra missing: install prompt, no model step yet.

        def _connect_byok_mode(self, provider, model, log, *args, **kwargs):
            self.routes.append(("byok", provider, model))

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.routes.append(("menu", menu))

    stub = Stub()
    stub._save_connection_config(
        category="open-harnesses",
        auth_mode="byok",
        harness_id="tau",
        profile_id="tau",
        acp_agent="",
        openness="open",
        provider="anthropic",
        model="claude-sonnet-4-6",
        transport="harness-protocol",
        after_auth="switch-and-model",
    )
    stub._connect_last(FakeLog())
    assert stub.harness_commands == ["switch tau"]
    assert stub.routes == []
    assert stub._key_harness_session is not None
    assert stub._key_harness_session.entry_id == "tau"
    assert stub._pending_key_harness_route == ("byok", "anthropic", "claude-sonnet-4-6")

    stub._prompt_model_for_harness("Tau", FakeLog())
    assert stub.routes == [("byok", "anthropic", "claude-sonnet-4-6")]
    assert stub._pending_key_harness_route is None


def test_dispatch_non_key_connectors_clear_the_key_session():
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("tau")
    spec = next(s for s in entry.auth if s.mode == "byok")

    class Stub(ConnectMixin):
        def __init__(self):
            self._key_harness_session = KeyHarnessSession(
                entry_id="tau",
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )
            self._pending_key_harness_route = ("byok", "anthropic", "x")
            self.menus = []

        def _open_connect_screen(self, log):
            pass

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.menus.append(menu)

        def _harness_cmd(self, args, log):
            pass

    stub = Stub()
    stub._dispatch_connection_profile(get_connection_profile("models"), FakeLog())
    assert stub._key_harness_session is None
    assert stub._pending_key_harness_route is None


def test_bare_connect_clears_the_key_session():
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.app.mixins.slash_commands import SlashCommandMixin
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("tau")
    spec = next(s for s in entry.auth if s.mode == "byok")

    class Stub(ConnectMixin, SlashCommandMixin):
        def __init__(self):
            self._key_harness_session = KeyHarnessSession(
                entry_id="tau",
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )
            self._pending_key_harness_route = ("byok", "anthropic", "x")
            self._awaiting_byok_provider = False
            self._awaiting_byok_model = False
            self._acp_client = None
            self.menus = []

        def _record_ex_command(self, cmd, c):
            pass

        def set_timer(self, *args, **kwargs):
            pass

        def _ensure_input_focus(self):
            pass

        def _show_connect_type_picker(self, log, menu=None, **kwargs):
            self.menus.append(menu or "root")

    stub = Stub()
    stub._handle_command(":connect", FakeLog())
    assert stub._key_harness_session is None
    assert stub._pending_key_harness_route is None


def test_install_cancel_clears_key_session():
    from superqode.app.mixins.commands_impl import CommandImplMixin
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("tau")
    spec = next(s for s in entry.auth if s.mode == "byok")

    class Stub(ConnectMixin, CommandImplMixin):
        def __init__(self):
            from types import SimpleNamespace

            self._prompts = SimpleNamespace(
                is_active=lambda _name: False,
                pop=lambda: None,
            )
            self._key_harness_session = KeyHarnessSession(
                entry_id="tau",
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )
            self._pending_key_harness_route = ("byok", "anthropic", "x")
            self._awaiting_harness_install = {"id": "tau"}

    stub = Stub()
    assert stub._handle_harness_install_input("n", FakeLog()) is True
    assert stub._key_harness_session is None
    assert stub._pending_key_harness_route is None
    assert stub._awaiting_harness_install is None


def test_acp_subscription_persist_uses_subscriptions_category(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin):
        def __init__(self):
            self._acp_subscription_vendor = "droid"
            self._connecting_profile_id = "droid"
            self.current_provider = ""
            self.current_model = ""

    stub = Stub()
    stub._persist_acp_connection("droid")
    saved = stub._load_connection_config()
    assert saved["category"] == "subscriptions"
    assert saved["auth_mode"] == "subscription"
    assert saved["profile_id"] == "droid"
    assert saved["acp_agent"] == "droid"

    stub._acp_subscription_vendor = None
    stub._connecting_profile_id = ""
    stub._persist_acp_connection("opencode")
    saved = stub._load_connection_config()
    assert saved["category"] == "acp"
    assert saved["auth_mode"] == "agent-managed"
    assert saved["profile_id"] == ""
    assert saved["acp_agent"] == "opencode"


def test_key_harness_allowlist_filters_dsh_and_deepagents():
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.providers.harness_catalog import get_entry

    class Stub(ConnectMixin):
        def __init__(self, entry_id):
            entry = get_entry(entry_id)
            spec = next(s for s in entry.auth if s.mode == "byok")
            self._key_harness_session = KeyHarnessSession(
                entry_id=entry_id,
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )

    tau = Stub("tau")
    assert tau._key_harness_allowlist("byok") is None
    assert tau._key_harness_allowlist("local") is None

    dsh = Stub("deepseek-harness")
    assert dsh._key_harness_allowlist("byok") == frozenset({"deepseek"})
    assert "anthropic" not in dsh._key_harness_allowlist("local")

    sdk = Stub("deepagents")
    assert sdk._key_harness_allowlist("byok") == frozenset({"anthropic", "google"})
    assert sdk._key_harness_allowlist("local") == frozenset(
        {"ollama", "lmstudio", "mlx", "llamacpp", "openai-compatible"}
    )


def test_finish_open_connect_records_milestone_and_clears_session(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SUPERQODE_PROGRESS_DIR", str(tmp_path / "progress"))
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession
    from superqode.app.progress import MILESTONES, clear_progress_cache
    from superqode.providers.harness_catalog import get_entry

    assert "connected_open_harness" in MILESTONES
    clear_progress_cache()
    entry = get_entry("tau")
    spec = next(s for s in entry.auth if s.mode == "byok")
    configured = []

    class Stub(ConnectMixin):
        def __init__(self):
            self._key_harness_session = KeyHarnessSession(
                entry_id="tau",
                openness="open",
                auth_spec=spec,
                return_menu="open-harnesses",
                after_auth="switch-and-model",
            )
            self.milestones = []

        def _record_milestone(self, name):
            self.milestones.append(name)

        def _sync_tau_after_key_connect(self, provider, model, log):
            configured.append((provider, model))

    stub = Stub()
    stub._finish_successful_model_connect("anthropic", "claude-sonnet-4-6", "byok", FakeLog())
    assert configured == [("anthropic", "claude-sonnet-4-6")]
    assert stub.milestones == ["connected_open_harness"]
    assert stub._key_harness_session is None
    saved = stub._load_connection_config()
    assert saved["category"] == "open-harnesses"
    assert saved["harness_id"] == "tau"
    assert saved["provider"] == "anthropic"
    assert saved["after_auth"] == "switch-and-model"
    assert "key" not in saved
    clear_progress_cache()


def test_connection_persist_never_writes_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin):
        pass

    stub = Stub()
    stub._save_byok_config("anthropic", "claude-sonnet-4-6")
    stub._save_connection_config(
        category="open-harnesses",
        auth_mode="byok",
        harness_id="tau",
        profile_id="tau",
        acp_agent="",
        openness="open",
        provider="anthropic",
        model="claude-sonnet-4-6",
        transport="harness-protocol",
        after_auth="switch-and-model",
    )
    saved = stub._read_user_config()
    assert saved["byok"]["last_provider"] == "anthropic"
    assert saved["connection"]["harness_id"] == "tau"
    blob = str(saved)
    assert "sk-" not in blob
    assert "api_key" not in blob
    assert "secret" not in blob.lower()


def test_back_from_open_returns_to_existing_harnesses():
    from superqode.app_main import SuperQodeApp
    from superqode.providers.connection_profiles import CONNECT_MENU_AGENTS, CONNECT_MENU_OPEN

    class BackStub(DispatchStub):
        _awaiting_connect_type = True
        _connect_menu = CONNECT_MENU_OPEN

        def query_one(self, *args, **kwargs):
            return FakeLog()

    stub = BackStub()
    assert SuperQodeApp.action_connect_menu_back(stub) is True
    assert stub.menus == [CONNECT_MENU_AGENTS]


# --- nothing that used to work stopped working --------------------------------


def test_every_pre_existing_connect_id_still_resolves():
    for profile_id in (
        "local",
        "byok",
        "acp",
        "plan",
        "subscriptions",
        "other-harnesses",
        "codex",
        "codex-sdk",
        "cursor",
        "amp",
        "antigravity",
        "grok",
        "copilot",
        "devin",
        "droid",
        "droid-key",
        "kiro",
        "glm-cli",
        "qwen-code",
        "kimi-code",
        "build-import",
        "build-preset",
        "build-wizard",
        "build-blank",
    ):
        assert get_connection_profile(profile_id) is not None, profile_id


def test_build_route_still_has_all_four_ways_in():
    assert [p.id for p in list_connection_profiles(CONNECT_MENU_BUILD)] == [
        "build-import",
        "build-preset",
        "build-wizard",
        "build-blank",
    ]


def test_new_harness_rows_are_addressable_by_name():
    ids = connection_profile_ids()
    for profile_id in (
        "harness-core",
        "harness-rlm",
        "harness-workbench",
        "harness-pipy",
        "harness-codegem",
        "harness-systemone",
        "harness-presets",
        "harness-repo",
    ):
        assert profile_id in ids


# --- the subscription list ----------------------------------------------------


def test_subscription_is_a_real_menu_not_a_printed_list():
    """Subscriptions is a menu, so it inherits the shared picker machinery."""
    profiles = list_connection_profiles(CONNECT_MENU_PLAN)

    assert [profile.id for profile in profiles] == [
        "plan-alibaba-models",
        "plan-grok-experimental",
        "plan-kimi-models",
        "plan-minimax-experimental",
        "plan-chatgpt",
    ]
    assert CONNECT_MENU_PLAN in CONNECT_MENUS
    for profile in profiles:
        assert profile.menu == CONNECT_MENU_PLAN
        assert "claude" not in profile.label.casefold()
        assert "anthropic" not in profile.label.casefold()
        assert profile.auth_mode == "subscription"
        if profile.id == "plan-alibaba-models":
            assert profile.connector == "byok"
            assert profile.byok_provider == "alibaba-token-plan"
            assert profile.label == "Alibaba Token Plan"
            assert "sk-sp-" in profile.unavailable_hint
            continue
        # Every remaining row stays on plan-guidance until its provider graduates.
        assert profile.connector == "plan-guidance"
        assert profile.label.endswith(" — Coming soon")
        assert profile.unavailable_hint == "Subscription model access is coming soon."
        assert "adapter" not in profile.unavailable_hint
        assert "credentials" not in profile.unavailable_hint
        assert not profile.available


def test_experimental_subscription_cards_preserve_connection_state():
    from superqode.app_main import SuperQodeApp

    for profile in list_connection_profiles(CONNECT_MENU_PLAN):
        if profile.connector != "plan-guidance":
            continue
        stub = DispatchStub()
        session = object()
        stub._key_harness_session = session
        stub._connection_attempt_state = "Connected"
        stub._connection_retry_target = ("existing", ())
        log = FakeLog()
        SuperQodeApp._dispatch_connection_profile(stub, profile, log)
        assert stub._key_harness_session is session
        assert stub._connection_attempt_state == "Connected"
        assert stub._connection_retry_target == ("existing", ())
        assert not stub.harness_commands
        assert any("Subscription model access is coming soon." in item for item in log.items)


def test_choosing_a_plan_connects_that_provider():
    from superqode.app_main import SuperQodeApp

    class PlanStub(DispatchStub):
        def __init__(self):
            super().__init__()
            self.byok = []
            self.grok = []
            self.copilot = []

        def _connect_byok_cmd(self, provider, log):
            self.byok.append(provider)

        def _grok_api_cmd(self, rest, log):
            self.grok.append(rest)

        def _dispatch_connection_profile(self, profile, log):
            SuperQodeApp._dispatch_connection_profile(self, profile, log)

        def _connect_copilot_subscription(self, profile, log):
            self.copilot.append(profile.id)

    stub = PlanStub()
    SuperQodeApp._dispatch_connection_profile(
        stub, get_connection_profile("plan-copilot"), FakeLog()
    )
    # The vendor route, not BYOK: BYOK lists the whole Copilot catalogue
    # rather than what this plan may actually use.
    assert stub.copilot == ["copilot"]
    assert stub.byok == []

    stub = PlanStub()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("plan-grok"), FakeLog())
    assert stub.grok == [""]

    stub = PlanStub()
    SuperQodeApp._dispatch_connection_profile(
        stub, get_connection_profile("plan-minimax"), FakeLog()
    )
    assert stub.byok == ["minimax-token-plan"]
    assert stub._next_direct_auth_mode == "subscription"
    assert stub._direct_connection_profile_id == "plan-minimax"

    stub = PlanStub()
    SuperQodeApp._dispatch_connection_profile(
        stub, get_connection_profile("plan-alibaba-models"), FakeLog()
    )
    assert stub.byok == ["alibaba-token-plan"]
    assert stub._next_direct_auth_mode == "subscription"
    assert stub._direct_connection_profile_id == "plan-alibaba-models"


def test_direct_plan_connection_persists_as_subscription(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(ConnectMixin):
        current_harness = "core"
        _key_harness_session = None
        _direct_connection_profile_id = "plan-minimax"

    stub = Stub()
    stub._finish_successful_model_connect(
        "minimax-token-plan", "MiniMax-M3", "subscription", FakeLog()
    )

    saved = stub._load_connection_config()
    assert saved["category"] == "plan"
    assert saved["auth_mode"] == "subscription"
    assert saved["profile_id"] == "plan-minimax"


def test_the_subscription_row_opens_the_subscription_menu():
    assert dispatch("plan").menus == [CONNECT_MENU_PLAN]


def test_back_from_subscription_returns_to_the_model_step():
    from superqode.app_main import SuperQodeApp

    class BackStub(DispatchStub):
        _awaiting_connect_type = True
        _connect_menu = CONNECT_MENU_PLAN

        def query_one(self, *args, **kwargs):
            return FakeLog()

    stub = BackStub()
    assert SuperQodeApp.action_connect_menu_back(stub) is True
    assert stub.menus == [CONNECT_MENU_MODELS]


def test_every_plan_states_how_to_enable_it():
    for profile in list_connection_profiles(CONNECT_MENU_PLAN):
        if not profile.available:
            assert profile.unavailable_hint, profile.id


def test_no_menu_row_leads_to_the_legacy_copilot_byok_route():
    """The BYOK route lists the catalogue, not what a plan may use.

    ``connect.py`` prints a warning to anyone who reaches that route by typing,
    so no row in any menu may lead there silently.
    """
    from superqode.providers.connection_profiles import list_connection_profiles

    offenders = [
        profile.id
        for profile in list_connection_profiles()
        if profile.connector == "byok" and profile.byok_provider == "github-copilot"
    ]

    assert offenders == [], f"these rows still use the legacy Copilot BYOK route: {offenders}"


def test_both_copilot_entries_ask_the_account():
    from superqode.providers.connection_profiles import get_connection_profile

    for profile_id in ("copilot", "plan-copilot"):
        profile = get_connection_profile(profile_id)
        if profile.connector == "plan-agent":
            profile = get_connection_profile(profile.acp_agent)
        assert profile.connector == "copilot", profile_id
        assert profile.runtime == "copilot-sdk", profile_id


# --- Open rows that end in an ACP attach ---------------------------------------


class AttachStub:
    """Records the attach without starting an agent or drawing a screen."""

    def __init__(self):
        from superqode.providers.connection_profiles import CONNECT_MENU_OPEN

        self.acp = []
        self.menus = []
        self.saved = {}
        self.milestones = []
        self._acp_extra_env = None
        self._connect_menu = CONNECT_MENU_OPEN

    def _connect_acp_cmd(self, name, log):
        self.acp.append(name)

    def _show_connect_type_picker(self, log, menu=None, **kwargs):
        self.menus.append(menu)
        self._connect_menu = menu

    def _save_connection_config(self, **fields):
        self.saved = fields

    def _record_milestone(self, name):
        self.milestones.append(name)


def _attach_stub():
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(AttachStub, ConnectMixin):
        pass

    return Stub()


def _clear_key_envs(monkeypatch):
    for name in (
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GROK_CODE_XAI_API_KEY",
        "XAI_API_KEY",
        "QWEN_API_KEY",
        "DASHSCOPE_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


def test_an_acp_attach_row_asks_for_a_model_instead_of_a_setup_card(monkeypatch):
    """`acp-attach` used to fall through to "SuperQode does not start its loop"."""
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS

    _clear_key_envs(monkeypatch)
    stub = _attach_stub()
    stub._begin_key_harness(get_connection_profile("opencode-key"), FakeLog())

    assert stub.menus == [CONNECT_MENU_KEY_MODELS]
    assert stub._key_harness_session.entry_id == "opencode-key"
    assert stub._key_harness_session.after_auth == "acp-attach"


def test_missing_open_agent_installs_before_model_selection(monkeypatch):
    """A reviewed Open row resumes its own key/local flow after installation."""
    _clear_key_envs(monkeypatch)
    monkeypatch.setattr("superqode.commands.acp.check_agent_installed", lambda _agent: False)
    stub = _attach_stub()
    captured = []

    def show(agent, log, *, on_ready=None):
        captured.append((agent["short_name"], on_ready))
        return True

    stub._show_agent_install_picker = show
    stub._begin_key_harness(get_connection_profile("qwen-code-key"), FakeLog())

    assert len(captured) == 1
    assert captured[0][0] == "qwen"
    assert callable(captured[0][1])
    assert stub.menus == []

    captured[0][1]()
    # Simulate the post-install verification succeeding on resume.
    monkeypatch.setattr("superqode.commands.acp.check_agent_installed", lambda _agent: True)
    captured[0][1]()
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS

    assert stub.menus == [CONNECT_MENU_KEY_MODELS]


def test_choosing_a_provider_hands_its_key_to_the_agent(monkeypatch, tmp_path):
    """The picker chooses credentials for the agent, not a SuperQode loop."""
    import superqode.auth as auth_module
    from superqode.auth import LocalAuthStorage
    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    monkeypatch.setattr(auth_module, "_storage", LocalAuthStorage(tmp_path / "auth.json"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    stub = _attach_stub()
    stub._begin_key_harness(get_connection_profile("opencode-key"), FakeLog())
    handled = stub._attach_key_harness_over_acp(
        "anthropic", "claude-opus-4-8", resolve_provider_def("anthropic"), FakeLog()
    )

    assert handled is True
    assert stub.acp == ["opencode"]
    assert stub._acp_extra_env == {"ANTHROPIC_API_KEY": "sk-ant-test"}
    assert stub._acp_extra_env_agent == "opencode"
    assert stub.saved["harness_id"] == "opencode-key"
    assert stub.saved["acp_agent"] == "opencode"
    assert stub.saved["transport"] == "ACP"
    assert stub.saved["model"] == "claude-opus-4-8"
    assert "connected_open_harness" in stub.milestones
    # The session ends on success, so a later Core switch cannot inherit it.
    assert stub._key_harness_session is None


def test_a_missing_cloud_key_asks_for_it_rather_than_attaching(monkeypatch, tmp_path):
    """An agent attached without a key fails on its first model call."""
    import superqode.auth as auth_module
    from superqode.auth import LocalAuthStorage
    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    monkeypatch.setattr(auth_module, "_storage", LocalAuthStorage(tmp_path / "auth.json"))

    class Log(FakeLog):
        def write_feedback(self, value):
            self.write(value)

    stub = _attach_stub()
    log = Log()
    stub._begin_key_harness(get_connection_profile("opencode-key"), FakeLog())
    handled = stub._attach_key_harness_over_acp(
        "openai", "gpt-5", resolve_provider_def("openai"), log
    )

    assert handled is True
    assert stub.acp == []
    rendered = " ".join(str(item) for item in log.items)
    assert "API Key Required" in rendered
    assert ":connect opencode-key" in rendered


def test_a_row_that_hides_byok_offers_only_the_local_step(monkeypatch):
    """Grok Build's key is xAI's own, so there is no provider to choose."""
    _clear_key_envs(monkeypatch)
    stub = _attach_stub()
    stub._begin_key_harness(get_connection_profile("grok-key"), FakeLog())

    assert [row.id for row in stub._connect_menu_profiles()] == ["local"]


def test_an_exported_vendor_key_attaches_without_a_model_step(monkeypatch):
    """A step with one right answer is not a question worth asking."""
    _clear_key_envs(monkeypatch)
    monkeypatch.setenv("GROK_CODE_XAI_API_KEY", "xai-test")

    stub = _attach_stub()
    stub._begin_key_harness(get_connection_profile("grok-key"), FakeLog())

    assert stub.menus == []
    assert stub.acp == ["grok"]
    assert stub._acp_extra_env == {"GROK_CODE_XAI_API_KEY": "xai-test"}
    assert stub._key_harness_session is None


def test_a_local_pick_never_invents_a_variable_the_agent_may_not_read(monkeypatch):
    """`OLLAMA_HOST` describes Ollama's client, not what Qwen Code reads.

    Passing an endpoint under a name the agent ignores would look like the
    model choice landed. Only a catalog-declared `base_url_env` is passed, so
    the honest outcome here is an attach plus a line saying what was not set.
    """
    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    stub = _attach_stub()
    log = FakeLog()
    stub._begin_key_harness(get_connection_profile("qwen-code-key"), FakeLog())
    handled = stub._attach_key_harness_over_acp(
        "ollama", "qwen3:8b", resolve_provider_def("ollama"), log
    )

    assert handled is True
    assert stub.acp == ["qwen"]
    assert not stub._acp_extra_env
    notice = " ".join(str(item) for item in log.items)
    assert "keeps its own model configuration" in notice
    assert "qwen3:8b" in notice


def test_a_declared_base_url_env_is_still_passed():
    """DeepSeek Harness names the variable, so the endpoint is safe to set."""
    from superqode.app.mixins.connect import ConnectMixin
    from superqode.providers.dynamic import resolve_provider_def
    from superqode.providers.harness_catalog import get_entry

    entry = get_entry("deepseek-harness")
    spec = next(item for item in entry.auth if item.mode == "local")
    extra = ConnectMixin._key_harness_child_env(
        _attach_stub(), spec, resolve_provider_def("ollama"), "qwen3:8b"
    )

    assert spec.base_url_env == "DEEPSEEK_BASE_URL"
    assert extra["DEEPSEEK_BASE_URL"]


def test_a_session_survives_a_harness_whose_id_differs_from_its_row(monkeypatch):
    """The session matched on the catalog id, which is a different namespace.

    A switch answers with a HarnessDefinition id or a spec path, so a row whose
    `harness_id` differs from its `id` silently lost its session and dropped
    the user into the native Plan step.
    """
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession

    class Stub(ConnectMixin):
        pass

    stub = Stub()
    stub._key_harness_session = KeyHarnessSession(
        entry_id="row-id",
        openness="open",
        auth_spec=None,
        return_menu="open-harnesses",
        after_auth="switch-and-model",
        harness_id="adapter-id",
    )

    assert stub._key_harness_session_matches("adapter-id") is True
    assert stub._key_harness_session_matches("row-id") is True
    assert stub._key_harness_session_matches("/repo/harnesses/adapter-id.yaml") is True
    assert stub._key_harness_session_matches("something-else") is False


def test_a_longer_harness_name_is_not_the_one_the_session_holds():
    """`endswith` made every `*-tau` harness look like `tau`."""
    from superqode.app.mixins.connect import ConnectMixin, KeyHarnessSession

    class Stub(ConnectMixin):
        pass

    stub = Stub()
    stub._key_harness_session = KeyHarnessSession(
        entry_id="tau",
        openness="open",
        auth_spec=None,
        return_menu="open-harnesses",
        after_auth="switch-and-model",
        harness_id="tau",
    )

    assert stub._key_harness_session_matches("tau") is True
    assert stub._key_harness_session_matches("my-tau") is False


def test_the_open_list_states_the_licence_on_the_row():
    """Openness is the point of the list, and AGPL against MIT is the answer."""
    from superqode.providers.connection_profiles import (
        CONNECT_MENU_CLOSED,
        CONNECT_MENU_OPEN,
        list_connection_profiles,
    )

    badges = {p.id: p.badges for p in list_connection_profiles(CONNECT_MENU_OPEN)}

    assert "MIT" in badges["tau"]
    assert "Apache-2.0" in badges["goose-key"]
    # Openness leads, then the licence that qualifies it.
    closed = {p.id: p.badges for p in list_connection_profiles(CONNECT_MENU_CLOSED)}
    assert closed["warp"][:2] == [
        "closed harness",
        "Proprietary (harness); AGPL-3.0 (client)",
    ]


# --- the Open row that ends in Prime's Python RPC ------------------------------


class RpcStub(AttachStub):
    """Records the Prime launch instead of starting the agent."""

    def __init__(self):
        super().__init__()
        self.rpc = []

    def _connect_prime_rpc(self, selector, log, **kwargs):
        self.rpc.append((selector, kwargs.get("extra_env")))
        return True


def _rpc_stub():
    from superqode.app.mixins.connect import ConnectMixin

    class Stub(RpcStub, ConnectMixin):
        pass

    return Stub()


def test_the_prime_key_row_asks_for_a_model_instead_of_a_setup_card(monkeypatch):
    """`vendor-key-rpc` was unimplemented, so its provider lists were unreachable."""
    from superqode.providers.connection_profiles import CONNECT_MENU_KEY_MODELS

    _clear_key_envs(monkeypatch)
    monkeypatch.setattr("superqode.providers.prime_agent.is_installed", lambda: True, raising=False)

    stub = _rpc_stub()
    stub._begin_key_harness(get_connection_profile("prime-agent-key"), FakeLog())

    assert stub.menus == [CONNECT_MENU_KEY_MODELS]
    assert stub._key_harness_session.after_auth == "vendor-key-rpc"
    assert [row.id for row in stub._connect_menu_profiles()] == ["local", "byok"]


def test_a_cloud_provider_reaches_prime_through_the_child_env(monkeypatch, tmp_path):
    """Prime owns the loop; the picker only decides the credentials it gets."""
    import superqode.auth as auth_module
    from superqode.auth import LocalAuthStorage
    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    monkeypatch.setattr(auth_module, "_storage", LocalAuthStorage(tmp_path / "auth.json"))
    monkeypatch.setattr("superqode.providers.prime_agent.is_installed", lambda: True, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-prime")

    stub = _rpc_stub()
    stub._begin_key_harness(get_connection_profile("prime-agent-key"), FakeLog())
    handled = stub._attach_key_harness_over_rpc(
        "anthropic", "claude-opus-4-8", resolve_provider_def("anthropic"), FakeLog()
    )

    assert handled is True
    assert stub.rpc == [("anthropic/claude-opus-4-8", {"ANTHROPIC_API_KEY": "sk-ant-prime"})]
    assert stub.saved["transport"] == "Python RPC"
    assert stub.saved["provider"] == "anthropic"
    assert stub._key_harness_session is None


def test_prime_is_never_launched_without_the_key_it_needs(monkeypatch, tmp_path):
    import superqode.auth as auth_module
    from superqode.auth import LocalAuthStorage
    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    monkeypatch.setattr(auth_module, "_storage", LocalAuthStorage(tmp_path / "auth.json"))
    monkeypatch.setattr("superqode.providers.prime_agent.is_installed", lambda: True, raising=False)

    class Log(FakeLog):
        def write_feedback(self, value):
            self.write(value)

    stub = _rpc_stub()
    log = Log()
    stub._begin_key_harness(get_connection_profile("prime-agent-key"), FakeLog())
    handled = stub._attach_key_harness_over_rpc(
        "openai", "gpt-5", resolve_provider_def("openai"), log
    )

    assert handled is True
    assert stub.rpc == []
    assert "API Key Required" in " ".join(str(item) for item in log.items)


def test_a_local_pick_is_registered_in_primes_own_models_file(monkeypatch, tmp_path):
    """Prime is pointed at an endpoint through models.json, not an env variable.

    The home override keeps this out of the developer's real Prime config.
    """
    import json

    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    home = tmp_path / "prime-agent"
    monkeypatch.setenv("PRIME_AGENT_CODING_AGENT_DIR", str(home))
    monkeypatch.setattr("superqode.providers.prime_agent.is_installed", lambda: True, raising=False)

    stub = _rpc_stub()
    stub._begin_key_harness(get_connection_profile("prime-agent-key"), FakeLog())
    handled = stub._attach_key_harness_over_rpc(
        "ollama", "qwen3:8b", resolve_provider_def("ollama"), FakeLog()
    )

    assert handled is True
    assert stub.rpc == [("ollama/qwen3:8b", {})]
    registered = json.loads((home / "models.json").read_text())["providers"]["ollama"]
    assert registered["baseUrl"].endswith("/v1")
    assert registered["api"] == "openai-completions"
    assert registered["models"] == [{"id": "qwen3:8b"}]
    assert stub.saved["auth_mode"] == "local"


def test_prime_is_not_launched_when_it_is_not_installed(monkeypatch):
    from superqode.providers.dynamic import resolve_provider_def

    _clear_key_envs(monkeypatch)
    monkeypatch.setattr(
        "superqode.providers.prime_agent.is_installed", lambda: False, raising=False
    )

    stub = _rpc_stub()
    log = FakeLog()
    stub._begin_key_harness(get_connection_profile("prime-agent-key"), FakeLog())
    handled = stub._attach_key_harness_over_rpc(
        "anthropic", "claude-opus-4-8", resolve_provider_def("anthropic"), log
    )

    assert handled is True
    assert stub.rpc == []
    assert any("not installed" in str(item) for item in log.items)


def test_prime_only_offers_local_engines_it_can_be_pointed_at():
    """Prime needs a resolvable base URL, so the DSH list was too wide."""
    from superqode.providers.dynamic import resolve_base_url, resolve_provider_def
    from superqode.providers.harness_catalog import auth_allowlist, get_entry

    allowed = auth_allowlist(get_entry("prime-agent-key"), "local")

    assert allowed
    assert "openai-compatible" not in allowed
    for provider_id in allowed:
        assert resolve_base_url(resolve_provider_def(provider_id)), provider_id


def test_systemone_picker_opens_decision_provider_menu():
    from superqode.providers.connection_profiles import CONNECT_MENU_SYSTEMONE

    stub = dispatch("systemone-models")
    assert stub.menus == [CONNECT_MENU_SYSTEMONE]
    assert [p.id for p in list_connection_profiles(CONNECT_MENU_SYSTEMONE)] == [
        "jev",
        "systemone-google",
        "systemone-openai",
    ]


def test_jev_missing_key_shows_setup_without_connecting(monkeypatch):
    from superqode.app_main import SuperQodeApp

    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    stub = DispatchStub()
    log = FakeLog()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("jev"), log)
    rendered = " ".join(log.items)
    assert "https://docs.typesafe.ai/models" in rendered
    assert "TYPESAFE_API_KEY" in rendered
    assert "restart SuperQode" in rendered


def test_jev_key_connects_existing_decision_session_without_exposing_key(monkeypatch):
    from superqode.app_main import SuperQodeApp

    monkeypatch.setenv("TYPESAFE_API_KEY", "test-private-key")

    class Pure:
        def connect_decision(self, pack, *, decision_provider):
            self.pack = pack
            self.provider = decision_provider

    class Stub(DispatchStub):
        pure = Pure()

        def _ensure_pure_mode(self):
            return self.pure

        def _activate_decision_connection(self, pure, log):
            self.activated = pure

    stub = Stub()
    log = FakeLog()
    SuperQodeApp._dispatch_connection_profile(stub, get_connection_profile("jev"), log)
    assert stub.activated is stub.pure
    assert stub.pure.pack == "factory_route"
    assert stub.pure.provider == "typesafe"
    assert "test-private-key" not in " ".join(log.items)


def test_jev_connection_error_is_visible(monkeypatch):
    from superqode.app_main import SuperQodeApp

    monkeypatch.setenv("TYPESAFE_API_KEY", "test-private-key")

    class Pure:
        def connect_decision(self, pack, *, decision_provider):
            raise ValueError("Decision client is disabled")

    class Stub(DispatchStub):
        def _ensure_pure_mode(self):
            return Pure()

    log = FakeLog()
    SuperQodeApp._dispatch_connection_profile(Stub(), get_connection_profile("jev"), log)
    assert "ERROR Decision client is disabled" in log.items


def test_jev_activation_initializes_status_and_usage_identity(monkeypatch):
    from types import SimpleNamespace
    from superqode.app_main import SuperQodeApp
    from superqode.app.widgets import ColorfulStatusBar
    from superqode.providers.usage import UsageTracker

    tracker = UsageTracker.__new__(UsageTracker)
    tracker._current_session = None
    tracker._history = []
    monkeypatch.setattr("superqode.providers.usage.get_usage_tracker", lambda: tracker)
    status = ColorfulStatusBar()
    pure = SimpleNamespace(
        session=SimpleNamespace(model="jev-1.13.0", connected=True),
        runtime_name="systemone",
        _harness_spec=SimpleNamespace(
            name="decision-factory_route",
            is_decision=True,
            systemone=SimpleNamespace(pack="factory_route"),
        ),
    )

    class Stub:
        def query_one(self, selector, widget_type):
            assert selector == "#status-bar"
            return status

        def _install_pure_permission_bridge(self, pure, log):
            pass

        def _set_status_runtime(self, runtime):
            status.active_runtime = runtime

        def _set_status_model(self, model):
            status.active_model = model

    stub = Stub()
    stub._pure_mode = pure
    SuperQodeApp._activate_decision_connection(stub, pure, FakeLog())
    tracker.add_usage(210, 0, cost=0)
    SuperQodeApp._refresh_harness_panel(stub)
    assert tracker.get_summary()["provider"] == status.byok_provider == "systemone"
    assert tracker.get_summary()["model"] == status.byok_model == "jev-1.13.0"
    assert status.active_harness == "decision-factory_route"
    assert status.active_runtime == "systemone"
