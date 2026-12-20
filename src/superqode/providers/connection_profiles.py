"""Connection profiles — the product/account-level choices in ``:connect``.

A *connection source* is what the user is connecting SuperQode to (a vendor
subscription, a BYOK provider, a local model, an ACP agent). Each
profile declares a ``connector`` that the TUI/CLI dispatches on:

    runtime      self-contained runtime (own model+auth), e.g. codex-sdk
    copilot      one Copilot subscription entry with SDK/CLI route selection
    acp          a specific ACP agent by short_name, e.g. "claude" or "grok"
    prime-rpc    Prime Agent hosted through prime-agent-python-client
    byok         the BYOK provider/model picker, optionally pinned to one provider
    local        the local provider/model picker
    acp-picker   the generic "pick any ACP agent" list
    uhp-picker   harnesses discovered from a Unified Harness Protocol server
    protocols-menu the Protocols screen: ACP, A2A, and UHP in one place
    a2a-picker   A2A agent discovery, which takes a URL rather than a list
    harness-picker optional non-ACP harness integrations (v1 Other)
    open-harness-picker  Open category (catalog list_entries("open"))
    closed-harness-picker Closed category (catalog list_entries("closed"))
    key-harness  SuperQode-hosted open adapter; switch then CONNECT_MENU_KEY_MODELS
    vendor-key   Closed vendor API key, then attach that vendor's process
    subscription-picker vendor plans authenticated by their own local CLI/OAuth state
    external-cli a local vendor TUI that does not expose ACP/headless events yet

Profiles are grouped into **menus** that form an ownership ladder, so the first
screen asks one question ("who runs the coding loop?") instead of mixing two
different axes:

    root      the three owners: a ready-made agent, a SuperQode harness, or
              a harness you build
    agents    vendor and ACP coding agents; their harness comes with them
    models    where a model comes from for a SuperQode harness: local, your
              own API key, or a plan you already pay for
    build     ways to author a repository-owned HarnessSpec

Every profile stays directly reachable by id (``:connect codex``) regardless of
which menu shows it, and the pre-ladder ids (``local``, ``byok``, ``acp``,
``subscriptions``, ``other-harnesses``) keep working.

API-key-only products do not belong in the plan menu. They are reached through
BYOK or an explicit runtime command instead.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, List, Optional

from .env_introspect import missing_extra_hint
from superqode.runtime.cli_binaries import grok_binary


#: The ``:connect`` screens. ``root`` is what opens by default.
CONNECT_MENU_ROOT = "root"
CONNECT_MENU_AGENTS = "agents"
CONNECT_MENU_VENDORS = "vendors"
CONNECT_MENU_ACP = "acp-agents"
CONNECT_MENU_PROTOCOLS = "protocols"
CONNECT_MENU_OPEN = "open-harnesses"
#: Language index, and ``by-language:<Language>`` for one language's harnesses.
CONNECT_MENU_LANGUAGE = "by-language"
CONNECT_MENU_LANGUAGE_PREFIX = "by-language:"
#: Mirrors hub.UNKNOWN_LANGUAGE without importing it at module load.
UNKNOWN_LANGUAGE_LABEL = "Unknown"
CONNECT_MENU_CLOSED = "closed-harnesses"
CONNECT_MENU_HARNESS = "harness"
CONNECT_MENU_RLM = "rlm-options"
CONNECT_MENU_MODELS = "models"
CONNECT_MENU_KEY_MODELS = "key-models"
CONNECT_MENU_PLAN = "plan"
CONNECT_MENU_BUILD = "build"
CONNECT_MENU_SYSTEMONE = "systemone-models"
#: ``:connect subscriptions`` maps to the vendor plan list.
CONNECT_MENU_SUBSCRIPTIONS = CONNECT_MENU_VENDORS
CONNECT_MENUS = (
    CONNECT_MENU_ROOT,
    CONNECT_MENU_AGENTS,
    CONNECT_MENU_VENDORS,
    CONNECT_MENU_ACP,
    CONNECT_MENU_PROTOCOLS,
    CONNECT_MENU_OPEN,
    CONNECT_MENU_CLOSED,
    CONNECT_MENU_LANGUAGE,
    CONNECT_MENU_HARNESS,
    CONNECT_MENU_RLM,
    CONNECT_MENU_MODELS,
    CONNECT_MENU_KEY_MODELS,
    CONNECT_MENU_PLAN,
    CONNECT_MENU_BUILD,
    CONNECT_MENU_SYSTEMONE,
)

#: Screen names that used to exist, mapped to where their content lives now.
_LEGACY_MENUS = {
    "subscriptions": CONNECT_MENU_VENDORS,
    "acp": CONNECT_MENU_ACP,
    "byok": CONNECT_MENU_MODELS,
}

#: Each screen's parent, so Esc walks back the way the user came.
#: KEY_MODELS is omitted: its parent is KeyHarnessSession.return_menu.
_MENU_PARENTS = {
    CONNECT_MENU_RLM: CONNECT_MENU_HARNESS,
    CONNECT_MENU_VENDORS: CONNECT_MENU_AGENTS,
    CONNECT_MENU_ACP: CONNECT_MENU_AGENTS,
    CONNECT_MENU_PROTOCOLS: CONNECT_MENU_AGENTS,
    CONNECT_MENU_OPEN: CONNECT_MENU_AGENTS,
    CONNECT_MENU_CLOSED: CONNECT_MENU_AGENTS,
    CONNECT_MENU_LANGUAGE: CONNECT_MENU_AGENTS,
    CONNECT_MENU_MODELS: CONNECT_MENU_HARNESS,
    CONNECT_MENU_PLAN: CONNECT_MENU_MODELS,
}


def connect_menu_version() -> str:
    """Resolved ``v1``/``v2`` connect menus; v2 is the shipped default."""
    from superqode.providers.harness_catalog import parse_connect_menu_flag

    return parse_connect_menu_flag()


def parent_menu(menu: str, *, return_menu: str | None = None) -> str:
    """Return the screen to show when the user backs out of ``menu``.

    ``CONNECT_MENU_KEY_MODELS`` is not a static parent. It returns to the
    Open or Closed list the user came from (``KeyHarnessSession.return_menu``).
    """
    name = normalize_menu(menu)
    if name.startswith(CONNECT_MENU_LANGUAGE_PREFIX):
        return CONNECT_MENU_LANGUAGE
    if name == CONNECT_MENU_KEY_MODELS:
        dest = str(return_menu or "").strip()
        if dest in {CONNECT_MENU_OPEN, CONNECT_MENU_CLOSED}:
            return dest
        return CONNECT_MENU_OPEN
    return _MENU_PARENTS.get(name, CONNECT_MENU_ROOT)


def normalize_menu(menu: str | None) -> str:
    """Return a menu that has rows.

    Superseded names map to their successor; anything unrecognised falls back
    to the root menu rather than rendering an empty screen. ``other-harnesses``
    is a profile in v1, not a menu; under v2 it aliases the Open list.
    """
    name = str(menu or "").strip()
    # ``by-language:Rust`` is a real screen; the language keeps its own casing
    # so the title reads "Rust" rather than "rust".
    if name.lower().startswith(CONNECT_MENU_LANGUAGE_PREFIX) and name.split(":", 1)[1].strip():
        return f"{CONNECT_MENU_LANGUAGE_PREFIX}{name.split(':', 1)[1].strip()}"
    name = name.lower()
    if name in CONNECT_MENUS:
        return name
    if name == "other-harnesses" and connect_menu_version() == "v2":
        return CONNECT_MENU_OPEN
    return _LEGACY_MENUS.get(name, CONNECT_MENU_ROOT)


@dataclass(frozen=True)
class DetectedChip:
    """One detected source on the root connect screen."""

    label: str
    kind: str = "info"  # profile | menu | local | info
    target: str = ""


@dataclass(frozen=True)
class ConnectionProfile:
    """A product/account-level connection source shown in ``:connect``."""

    id: str
    label: str
    description: str
    connector: str  # runtime | copilot | acp | byok | local | pickers | external-cli
    group: str = ""
    menu: str = CONNECT_MENU_ROOT
    runtime: Optional[str] = None  # for connector == "runtime"
    acp_agent: Optional[str] = None  # for connector == "acp"
    byok_provider: Optional[str] = None  # for connector == "byok"
    self_contained: bool = False
    # Probe (no network) for whether this source is ready to use right now.
    detect: Optional[Callable[[], bool]] = None
    # Whether the vendor product is present, regardless of whether SuperQode
    # can drive it yet. Keeps a product the user already owns out of the same
    # bucket as one they have never installed.
    product_detect: Optional[Callable[[], bool]] = None
    # Shown when detect() is False, to tell the user how to enable it.
    unavailable_hint: str = ""
    # Row badges. Harness licence and model weights are independent facts, so
    # each is stated separately rather than collapsed into one category.
    harness_openness: str = ""  # "open" | "closed"
    model_openness: str = ""  # "open weights" | "closed" | "multi-model" | "any model"
    transport: str = ""  # "ACP" | "SDK" | "CLI"
    # SPDX id when SuperQode has verified it. Blank is not "no licence": it is
    # a licence we have not checked, so the badge is simply omitted.
    license: str = ""
    auth_mode: str = ""
    # Account authentication is verified by the vendor when the process
    # connects. A PATH probe only establishes installation.
    verify_on_connect: bool = False

    @property
    def setup_guidance(self) -> str:
        """Describe the credential the user needs, independent of the transport."""
        if self.connector == "byok" and self.auth_mode == "subscription":
            return (
                "Use your subscription plan key (for example an sk-sp- key for Alibaba Token Plan)."
            )
        if self.connector in {"byok", "vendor-key"}:
            return "Use a provider API key."
        if self.menu != CONNECT_MENU_VENDORS:
            return ""
        if self.id in {"codex", "codex-sdk"}:
            return "Use your Codex CLI’s ChatGPT login. Sign in with Codex if needed."
        if self.id in {"copilot", "grok", "grok-cli"}:
            return "Use your existing CLI sign-in, or sign in if needed."
        if self.id in {"muse", "prime-agent", "fx"}:
            return "Use your existing CLI setup, or sign in through the vendor’s terminal."
        if self.id == "qwen-code":
            return "Configure your provider or plan in Qwen Code with /auth."
        if self.id == "glm-cli":
            return "Configure your Z.AI Coding Plan key in the agent."
        if self.id == "deepagents-code":
            return "Configure model credentials in Deep Agents Code with /auth."
        if self.id == "amp":
            return "Uses your Amp CLI sign-in. Run amp login in Terminal if needed."
        return "Uses your CLI sign-in. Sign in in the vendor CLI if needed."

    @property
    def available(self) -> bool:
        if self.detect is None:
            return True
        try:
            return bool(self.detect())
        except Exception:  # noqa: BLE001 - availability probes must never raise
            return False

    @property
    def product_present(self) -> bool:
        """Whether the vendor product itself is installed or signed in here."""
        if self.available:
            return True
        if self.product_detect is None:
            return False
        try:
            return bool(self.product_detect())
        except Exception:  # noqa: BLE001 - detection must never raise
            return False

    @property
    def badges(self) -> List[str]:
        """Short, factual row badges in display order.

        The transport reads as "via SDK" so it is clearly the route taken
        rather than a property of the product.
        """
        return [
            value
            for value in (
                f"{self.harness_openness} harness" if self.harness_openness else "",
                # The whole point of the Open list is what you may do with the
                # source, and AGPL-3.0 against MIT is the answer to that.
                self.license,
                self.model_openness,
                f"via {self.transport}" if self.transport else "",
            )
            if value
        ]


# --- availability probes (cheap, local-only) ---------------------------------


def _codex_ready() -> bool:
    """Installed CLI; app-server verifies the account on connection."""
    from superqode.runtime.codex_cli import codex_binary

    return codex_binary() is not None


def _codex_sdk_ready() -> bool:
    """The Python SDK is installed; Codex verifies login on connection."""
    try:
        return importlib.util.find_spec("openai_codex") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _codex_product_present() -> bool:
    """Presence is a local hint; authentication is checked through Codex."""
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
    return _codex_ready() or (home / "auth.json").exists()


def _copilot_product_present() -> bool:
    """A Copilot CLI or an existing Copilot login is here."""
    return (
        shutil.which("copilot") is not None or (Path.home() / ".config" / "github-copilot").exists()
    )


def _copilot_sdk_ready() -> bool:
    """The optional official GitHub Copilot SDK is importable."""
    try:
        return importlib.util.find_spec("copilot") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _copilot_acp_ready() -> bool:
    """The GitHub Copilot CLI needed for the ACP route is on PATH."""
    return shutil.which("copilot") is not None


def _copilot_subscription_ready() -> bool:
    """At least one supported Copilot subscription integration is installed."""
    return _copilot_sdk_ready() or _copilot_acp_ready()


def _kimi_code_ready() -> bool:
    """Moonshot AI's official Kimi Code CLI is available for ACP."""
    return shutil.which("kimi") is not None


def _qwen_code_ready() -> bool:
    """QwenLM's official Qwen Code CLI is available for ACP."""
    return shutil.which("qwen") is not None


def _deepagents_code_ready() -> bool:
    """LangChain's Deep Agents Code CLI is available for ACP."""
    return shutil.which("dcode") is not None


def _antigravity_cli_ready() -> bool:
    """The CLI exists and meets the minimum safe subprocess version."""
    from superqode.runtime.antigravity_status import probe_antigravity_cli

    return probe_antigravity_cli().compatible


def _antigravity_acp_ready() -> bool:
    """The CLI exists and meets the minimum version required for `agy acp`."""
    from superqode.runtime.antigravity_status import antigravity_acp_issue

    return not antigravity_acp_issue()


def _glm_cli_ready() -> bool:
    """The GLM ACP agent CLI is on PATH."""
    return shutil.which("glm-acp-agent") is not None


def _devin_cli_ready() -> bool:
    """Cognition's Devin CLI is installed (it owns its own sign-in)."""
    return shutil.which("devin") is not None


def _muse_auth_path() -> Path:
    """Where Muse keeps its credential store, resolved as Muse itself resolves it.

    The `muse` launcher reads ``MUSE_AUTH_PATH`` first, then falls back to
    ``$XDG_CONFIG_HOME/muse/auth.json`` and finally ``~/.config/muse/auth.json``.
    Checking only the last one reports a signed-in user as unauthenticated.
    """
    override = os.environ.get("MUSE_AUTH_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "muse" / "auth.json"


def _muse_signed_in() -> bool:
    """A stored Muse credential exists, from `muse login` or `muse auth set`.

    Muse maintains this file in both directions: it writes the credential on
    login and removes it on logout, including the automatic logout it performs
    when the account has no payment method. An empty ``providers`` map is
    therefore a real signed-out state, not a gap in this probe.

    The file itself stays present as a ``{"schema_version": 1, "providers": {}}``
    skeleton while signed out, so the provider map is the signal and file size
    is not.
    """
    try:
        data = json.loads(_muse_auth_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(data.get("providers")) if isinstance(data, dict) else False


def _prime_agent_signed_in() -> bool:
    """A stored Prime Agent credential exists, from its own ``/login``.

    Prime reads ``~/.prime/agent/auth.json`` for both OAuth subscriptions and
    API keys. Provider names are enough to answer this; the values are not read.
    """
    from superqode.providers import prime_agent

    if prime_agent.auth_providers():
        return True
    # Prime also accepts provider keys straight from the environment, so a
    # session can be ready with no auth file at all.
    return any(
        _env_key_set(name)
        for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "PRIME_API_KEY")
    ) or bool(prime_agent.custom_providers())


def _prime_agent_ready() -> bool:
    """Prime Agent is installed and has some way to reach a model."""
    from superqode.providers import prime_agent

    return prime_agent.is_installed() and _prime_agent_signed_in()


def _prime_agent_present() -> bool:
    from superqode.providers import prime_agent

    return prime_agent.is_installed()


def _muse_cli_ready() -> bool:
    """Muse account route has an installed CLI and a stored credential.

    This is a local setup hint; Muse validates the login on model calls.
    Environment API keys do not satisfy this account route.
    """
    if shutil.which("muse") is None:
        return False
    return _muse_signed_in()


def _muse_product_present() -> bool:
    """The user's own Muse Code install is here, signed in or not."""
    return shutil.which("muse") is not None


def _cursor_cli_ready() -> bool:
    """Cursor Agent CLI is installed; Cursor owns its local account login."""
    return shutil.which("cursor-agent") is not None


def _amp_cli_ready() -> bool:
    """Amp and its ACP adapter are installed; Amp owns account authentication."""
    return shutil.which("amp") is not None and shutil.which("acp-amp") is not None


def _droid_cli_ready() -> bool:
    """Factory Droid is installed; the CLI owns its account authentication."""
    return shutil.which("droid") is not None


def _junie_cli_ready() -> bool:
    """JetBrains Junie CLI is installed; Junie owns JetBrains-account login."""
    return shutil.which("junie") is not None


def _kiro_cli_ready() -> bool:
    """Kiro CLI is installed; its OAuth/IAM login remains vendor-managed."""
    return shutil.which("kiro-cli") is not None


def _grok_cli_ready() -> bool:
    """Official Grok CLI installed with a locally managed subscription login."""
    return grok_binary() is not None and (Path.home() / ".grok" / "auth.json").exists()


def _fx_cli_ready() -> bool:
    """Official fx CLI installed with a local Vercel login."""
    return shutil.which("fx") is not None and (Path.home() / ".fx" / "auth.json").exists()


def _env_key_set(*names: str) -> bool:
    """Whether any of these API-key environment variables is set."""
    return any(os.environ.get(name, "").strip() for name in names)


def _zai_ready() -> bool:
    """A first-party Z.AI general-API key is available locally."""
    from .credentials import provider_api_key
    from .registry import PROVIDERS

    return bool(provider_api_key(PROVIDERS["zai"]))


def _provider_ready(provider: str) -> bool:
    from .credentials import provider_api_key
    from .registry import PROVIDERS

    return bool(provider_api_key(PROVIDERS[provider]))


_BYOK_KEY_ENVS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "OPENROUTER_API_KEY",
    "XAI_API_KEY",
    "ZAI_API_KEY",
    "QWEN_INTL_API_KEY",
    "QWEN_CN_API_KEY",
    "DASHSCOPE_API_KEY",
    "QWEN_API_KEY",
    "ALIBABA_TOKEN_PLAN_API_KEY",
)


def _byok_ready() -> bool:
    if any(os.environ.get(env) for env in _BYOK_KEY_ENVS):
        return True
    return any(
        _provider_ready(pid)
        for pid in ("openai", "anthropic", "google", "qwen-intl", "qwen-cn", "alibaba-token-plan")
    )


# --- registry -----------------------------------------------------------------

# The root menu asks who runs the coding loop. The first three answers are
# owners you name directly; the fourth is for a loop that lives behind a
# protocol, where the wire is the thing you pick first.
_ROOT_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="agents",
        label="Connect to an existing harness",
        description="Codex, Claude Code, Copilot, Grok, Devin and more",
        connector="agent-picker",
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="models",
        label="Connect models to SuperQode harnesses",
        description="Workbench, Core, RLM, PiPy, CodeGem for Gemini and Gemma, or build your own",
        connector="harness-picker-menu",
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="build",
        label="Build your own harness (Advanced)",
        description="Import existing config, presets or the wizard",
        connector="build-picker",
        detect=lambda: True,
    ),
]

_ROOT_PROFILES.append(
    ConnectionProfile(
        id="systemone-models",
        label="Connect with SystemOne models",
        description="Decisions with TypeSafe, Google, and OpenAI",
        connector="systemone-picker",
        detect=lambda: True,
    )
)

_SYSTEMONE_PROFILES = [
    ConnectionProfile(
        id="jev",
        label="Jev (TypeSafe AI)",
        description="Connect to typed decision packs: routing, tool checks, and rubric judgments",
        connector="systemone",
        menu=CONNECT_MENU_SYSTEMONE,
        detect=lambda: bool(os.environ.get("TYPESAFE_API_KEY", "").strip()),
        unavailable_hint="Get a key at https://console.typesafe.ai, set TYPESAFE_API_KEY, then restart SuperQode",
    ),
    ConnectionProfile(
        id="systemone-google",
        label="Google Gemini Decision",
        description="Typed decisions with gemini-decision-1 or gemini-decision-2; separate Gemini API billing",
        connector="systemone",
        menu=CONNECT_MENU_SYSTEMONE,
        detect=lambda: bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        unavailable_hint="Set GEMINI_API_KEY. Setup: https://aistudio.google.com/docs/decisions-api",
    ),
    ConnectionProfile(
        id="systemone-openai",
        label="OpenAI Decisions",
        description="Typed decisions with gpt-6-luna; separate OpenAI API billing",
        connector="systemone",
        menu=CONNECT_MENU_SYSTEMONE,
        detect=lambda: bool(os.environ.get("OPENAI_API_KEY", "").strip()),
        unavailable_hint="Set OPENAI_API_KEY. Setup: https://developers.openai.com/api/docs/guides/decisions",
    ),
]

# Step one of the harness route: which harness runs. The model is chosen
# afterwards, on the models menu.
_HARNESS_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="harness-workbench",
        label="Workbench (recommended)",
        description=(
            "Best place to start. Web search and MCP are enabled, with the full native tool set."
        ),
        connector="harness-use",
        runtime="workbench",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="harness-core",
        label="Core",
        description="Small tool set, quick to start",
        connector="harness-use",
        runtime="core",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="harness-rlm",
        label="RLM",
        description="Recursive Python harness. Choose host, Docker, Monty or optional A2A",
        connector="rlm-picker",
        runtime="rlm",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="harness-pipy",
        label="PiPy",
        description="Pi-inspired Pythonic version",
        connector="harness-use",
        runtime="pipy",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="harness-codegem",
        label="CodeGem",
        description="Six coding tools for Gemini and local Gemma models",
        connector="harness-use",
        runtime="codegem",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="harness-systemone",
        label="SystemOne",
        description="Coding models write code; your decision provider checks decisions and discovers tools",
        connector="harness-use",
        runtime="systemone",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="harness-repo",
        label="This repository's harness",
        description="A harness.yaml or .superqode/harnesses spec in this project",
        connector="harness-catalog",
        menu=CONNECT_MENU_HARNESS,
        detect=lambda: True,
    ),
]

# RLM remains a native harness; remote routing is a separate explicit choice.
_RLM_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="rlm-start",
        label="Start RLM with project defaults",
        description="Uses host permissions unless you configure a different execution environment",
        connector="harness-use",
        runtime="rlm",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-docker",
        label="Use RLM with Docker",
        description="Container boundary for Python, repository edits and tests. Requires Docker; A2A off",
        connector="harness-use",
        runtime="rlm-docker",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-monty",
        label="Use RLM with Monty",
        description="Restricted Python. Requires the Monty extra; no shell or repository writes. A2A off",
        connector="harness-use",
        runtime="rlm-monty",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-a2a",
        label="Configure optional A2A",
        description="Peer URLs, key references, paid opt-in and credit limits. Keeps the current RLM sandbox",
        connector="rlm-routing",
        runtime="rlm",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-hybrid",
        label="Try RLM Python + Bash",
        description="Experimental two-tool profile. Persistent Python and durable Bash jobs on host; A2A off",
        connector="harness-use",
        runtime="rlm-hybrid",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-hybrid-docker",
        label="Try RLM Python + Bash in Docker",
        description="Experimental two-tool profile inside Docker. Networking off; A2A off",
        connector="harness-use",
        runtime="rlm-hybrid-docker",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-selective",
        label="Try RLM selective context",
        description="Experimental stored observations with bounded previews and branch-scoped history reads",
        connector="harness-use",
        runtime="rlm-selective",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="rlm-settings",
        label="RLM settings and budgets",
        description="Choose tools, sandbox, observation mode and shared model-call/spend limits",
        connector="rlm-settings",
        runtime="rlm",
        menu=CONNECT_MENU_RLM,
        detect=lambda: True,
    ),
]

# Step two: where the model comes from. Each answers that one question.
_MODEL_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="local",
        label="Local",
        description="Ollama, LM Studio, MLX, vLLM and other local servers",
        connector="local",
        runtime="builtin",
        menu=CONNECT_MENU_MODELS,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="byok",
        label="BYOK (use your own API key)",
        description="Use your API key with API billing; OpenAI, Anthropic, Google and more",
        connector="byok",
        runtime="builtin",
        menu=CONNECT_MENU_MODELS,
        detect=_byok_ready,
        unavailable_hint="set a provider API key (e.g. OPENAI_API_KEY), or pick one to see setup",
    ),
    ConnectionProfile(
        id="plan",
        label="Use your subscription (Alibaba Token Plan & more)",
        description="Use subscription models (including Alibaba Token Plan) with your selected harness",
        connector="plan-picker",
        runtime="builtin",
        menu=CONNECT_MENU_MODELS,
        detect=lambda: True,
    ),
]

# Unavailable model subscriptions show guidance;
# they never switch to a vendor agent or fall back to API-credit billing.
_PLAN_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="plan-minimax",
        label="MiniMax Token Plan (keep your harness)",
        description="Native model access with a separate Token Plan key; keeps Core/PiPy",
        connector="byok",
        byok_provider="minimax-token-plan",
        auth_mode="subscription",
        menu=CONNECT_MENU_PLAN,
        detect=lambda: _provider_ready("minimax-token-plan"),
        unavailable_hint="set MINIMAX_TOKEN_PLAN_API_KEY to your sk-cp subscription key, or run `superqode auth login minimax-token-plan`",
    ),
    ConnectionProfile(
        id="plan-grok",
        label="Grok models (keep your harness)",
        description="SuperQode harness on the Grok CLI subscription login; no xAI API-key fallback",
        connector="grok-api",
        auth_mode="subscription",
        menu=CONNECT_MENU_PLAN,
        detect=_grok_cli_ready,
        unavailable_hint="install Grok CLI and run `grok login`",
    ),
    ConnectionProfile(
        id="plan-chatgpt",
        label="OpenAI / ChatGPT",
        description="Model access through a ChatGPT subscription",
        connector="plan-guidance",
        auth_mode="subscription",
        menu=CONNECT_MENU_PLAN,
    ),
    ConnectionProfile(
        id="plan-kimi-models",
        label="Kimi Code models",
        description="Kimi Code models for your selected harness",
        connector="plan-guidance",
        auth_mode="subscription",
        menu=CONNECT_MENU_PLAN,
    ),
    ConnectionProfile(
        id="plan-alibaba-models",
        label="Alibaba Token Plan",
        description="Alibaba Cloud Model Studio Token Plan (sk-sp- key) for interactive coding",
        connector="byok",
        byok_provider="alibaba-token-plan",
        auth_mode="subscription",
        menu=CONNECT_MENU_PLAN,
        detect=lambda: _provider_ready("alibaba-token-plan"),
        unavailable_hint=(
            "set ALIBABA_TOKEN_PLAN_API_KEY to your sk-sp- key, or run "
            "`superqode auth login alibaba-token-plan`"
        ),
    ),
]

# Keep the existing native shortcuts separate from the experimental cards.
_NATIVE_PLAN_SHORTCUTS = _PLAN_PROFILES[:2]
_PLAN_PROFILES = [
    profile
    if profile.id == "plan-alibaba-models"
    else replace(
        profile,
        id=f"{profile.id}-experimental"
        if profile.id in {"plan-minimax", "plan-grok"}
        else profile.id,
        label=f"{profile.label.split(' (')[0]} — Coming soon",
        description="Subscription models for your selected harness",
        connector="plan-guidance",
        detect=lambda: False,
        unavailable_hint="Subscription model access is coming soon.",
    )
    for profile in _PLAN_PROFILES
]

# Older direct shortcuts remain resolvable, but are not model-source choices.
# Agent subscriptions live under Existing harnesses; API credits use BYOK.
_LEGACY_PLAN_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="plan-zai",
        label="GLM Coding Plan (supported agent required)",
        description="Not a Core/PiPy model provider; configure the plan in OpenCode, Pi, Goose or Droid",
        connector="plan-guidance",
        menu=CONNECT_MENU_PLAN,
        unavailable_hint="Z.AI limits this plan to its supported tools. Use :connect acp opencode, pi, goose or droid after configuring the Coding Plan there. General API access is :connect byok zai.",
    ),
    ConnectionProfile(
        id="plan-moonshot",
        label="Kimi Code (use Kimi's harness)",
        description="Kimi Code subscription through its vendor agent; Moonshot API credits are separate",
        connector="plan-agent",
        acp_agent="kimi-code",
        menu=CONNECT_MENU_PLAN,
    ),
    ConnectionProfile(
        id="plan-qwen",
        label="Alibaba Coding Plan (supported agent required)",
        description="Configure the plan-specific key and coding endpoint in your coding agent",
        connector="plan-guidance",
        menu=CONNECT_MENU_PLAN,
        unavailable_hint="Use the Coding Plan key (sk-sp-) and https://coding-intl.dashscope.aliyuncs.com/v1 in a supported interactive coding agent, then :connect acp opencode. Qwen OAuth is :connect qwen-code; general DashScope API access is :connect byok alibaba.",
    ),
    ConnectionProfile(
        id="plan-copilot",
        label="Copilot (use Copilot's harness)",
        description="Explicitly switches to the Copilot SDK/CLI agent; does not supply Core/PiPy a model",
        connector="plan-agent",
        acp_agent="copilot",
        menu=CONNECT_MENU_PLAN,
    ),
    # Credit accounts stay reachable by their existing ids without being
    # relabelled as subscriptions by the dispatcher.
    *[
        ConnectionProfile(
            id=f"plan-{slug}",
            label=f"{label} (API credits; keep your harness)",
            description="API/account credits with provider billing; keeps the selected harness",
            connector="byok",
            byok_provider=provider,
            auth_mode="byok",
            menu=CONNECT_MENU_PLAN,
            detect=lambda pid=provider: _provider_ready(pid),
            unavailable_hint=f"run `superqode auth login {provider}` with your API key",
        )
        for slug, label, provider in (
            ("opencode", "OpenCode Zen", "opencode"),
            ("ollama-cloud", "Ollama Cloud", "ollama-cloud"),
            ("deepseek", "DeepSeek", "deepseek"),
        )
    ],
]


# Ways to author a repository-owned HarnessSpec, cheapest first. Importing what
# the repo already has beats any wizard as a first step, because it produces a
# working harness from work the user has already done.
_BUILD_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="build-import",
        label="Import what's already here",
        description="Turn existing .claude/, AGENTS.md or agent config into a portable HarnessSpec",
        connector="harness-import",
        menu=CONNECT_MENU_BUILD,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="build-preset",
        label="Start from a built-in harness",
        description="Clone a built-in harness (core, workbench, or another starter)",
        connector="harness-preset",
        menu=CONNECT_MENU_BUILD,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="build-wizard",
        label="Wizard",
        description="Answer a short series of plain questions and write a ready-to-edit spec",
        connector="harness-wizard",
        menu=CONNECT_MENU_BUILD,
        detect=lambda: True,
    ),
    ConnectionProfile(
        id="build-blank",
        label="Blank harness.yaml",
        description="Scaffold the minimum valid spec, for people who know the schema",
        connector="harness-blank",
        menu=CONNECT_MENU_BUILD,
        detect=lambda: True,
    ),
]

# Vendor and first-party coding agents. Rows carry no static group: the picker
# groups them by readiness on this machine, which is what a user can act on.
# Geography is not a decision axis for picking a coding agent.
_AGENT_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="codex",
        harness_openness="open",
        model_openness="OpenAI models",
        transport="CLI",
        label="Codex CLI",
        description="Use your installed Codex CLI with your ChatGPT login; no Python SDK required",
        connector="runtime",
        menu=CONNECT_MENU_VENDORS,
        runtime="codex-cli",
        self_contained=True,
        detect=_codex_ready,
        product_detect=_codex_product_present,
        unavailable_hint="Install Codex CLI, then run `codex login`",
    ),
    ConnectionProfile(
        id="codex-sdk",
        harness_openness="open",
        model_openness="OpenAI models",
        transport="SDK",
        label="Codex SDK",
        description="Use the Codex Python SDK with your ChatGPT login",
        connector="runtime",
        menu=CONNECT_MENU_VENDORS,
        runtime="codex-sdk",
        self_contained=True,
        detect=_codex_sdk_ready,
        product_detect=_codex_product_present,
        unavailable_hint='Install "superqode[codex-sdk]", then run `codex login`',
    ),
    ConnectionProfile(
        id="grok-cli",
        harness_openness="open",
        model_openness="Grok models",
        transport="CLI",
        label="Grok CLI",
        description=(
            "Use the installed Grok CLI with your X/SuperGrok login, the same way as "
            "Codex CLI and Antigravity CLI"
        ),
        connector="runtime",
        menu=CONNECT_MENU_VENDORS,
        runtime="grok-cli",
        self_contained=True,
        detect=_grok_cli_ready,
        unavailable_hint="install the Grok CLI, then run `grok login` (or `grok login --device-auth`)",
    ),
    ConnectionProfile(
        id="grok",
        harness_openness="open",
        model_openness="Grok models",
        transport="ACP",
        label="Grok (ACP)",
        description=(
            "Grok Build coding agent on your X/SuperGrok login over ACP "
            "(`grok agent stdio`). SuperQode harness on the same plan: :grok api"
        ),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="grok",
        runtime="grok-cli",
        detect=_grok_cli_ready,
        unavailable_hint="install the Grok CLI, then run `grok login` (or `grok login --device-auth`)",
    ),
    ConnectionProfile(
        id="cursor",
        harness_openness="closed",
        model_openness="multi-model",
        transport="ACP",
        label="Cursor",
        description=(
            "Use Cursor Agent over ACP through the account already signed in to Cursor CLI"
        ),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="cursor",
        self_contained=True,
        detect=_cursor_cli_ready,
        unavailable_hint=(
            "install with `curl https://cursor.com/install -fsS | bash`, "
            "then run `cursor-agent login`"
        ),
    ),
    ConnectionProfile(
        id="amp",
        harness_openness="closed",
        model_openness="multi-model",
        transport="ACP",
        label="Amp",
        description="Use Amp through its local account login and ACP adapter",
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="amp",
        self_contained=True,
        detect=_amp_cli_ready,
        unavailable_hint=(
            "install Amp and run `amp login`, then install its adapter with "
            "`uv tool install acp-amp`"
        ),
    ),
    ConnectionProfile(
        id="antigravity",
        harness_openness="closed",
        model_openness="Gemini models",
        transport="CLI",
        label="Antigravity CLI",
        description="Use Google's Antigravity agent with your Google Sign-In",
        connector="runtime",
        menu=CONNECT_MENU_VENDORS,
        runtime="antigravity-cli",
        self_contained=True,
        detect=_antigravity_cli_ready,
        unavailable_hint=(
            "install or update agy from https://antigravity.google/docs/cli-install "
            "(SuperQode requires 1.1.1+)"
        ),
    ),
    ConnectionProfile(
        id="antigravity-acp",
        harness_openness="closed",
        model_openness="multi-model",
        transport="ACP",
        label="Antigravity (ACP)",
        description=(
            "Use Google's Antigravity agent over its official ACP server (agy acp) "
            "with your Google Sign-In, live model and thinking controls"
        ),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="antigravity",
        self_contained=True,
        detect=_antigravity_acp_ready,
        unavailable_hint=(
            "install or update agy from https://antigravity.google/docs/cli-install "
            "(Antigravity ACP requires agy 1.5.1+), then sign in with `agy`"
        ),
    ),
    ConnectionProfile(
        id="muse",
        harness_openness="closed",
        model_openness="Muse Spark models",
        transport="CLI",
        label="Muse Code",
        description="Use Meta's Muse Code agent with your Meta account sign-in",
        connector="runtime",
        runtime="muse",
        self_contained=True,
        menu=CONNECT_MENU_VENDORS,
        detect=_muse_cli_ready,
        product_detect=_muse_product_present,
        unavailable_hint=(
            "on macOS or Linux, install with "
            "`curl -fsSL https://dev.meta.ai/install.sh | bash`, then run `muse login`"
        ),
    ),
    ConnectionProfile(
        id="prime-agent",
        harness_openness="open",
        model_openness="multi-model",
        transport="Python RPC",
        label="Prime Agent (RLM)",
        description=(
            "Prime Intellect's RLM coding agent hosted by prime-agent-python-client, "
            "on a subscription provider or local model. ACP remains available from "
            ":connect acp prime-agent"
        ),
        # The agent itself is free and MIT. What the login buys is the upstream
        # model, so this sits with the vendor accounts rather than with BYOK.
        connector="prime-rpc",
        menu=CONNECT_MENU_VENDORS,
        detect=_prime_agent_ready,
        product_detect=_prime_agent_present,
        unavailable_hint=(
            "install with `curl -fsSL https://app.primeintellect.ai/prime-agent/install.sh | sh`, "
            "then run `prime-agent` and use its `/login`"
        ),
    ),
    ConnectionProfile(
        id="copilot",
        harness_openness="closed",
        model_openness="multi-model",
        transport="SDK or CLI",
        label="GitHub Copilot",
        description=(
            "Use your Copilot plan; prefers the SDK for per-tool approvals and "
            "resumable sessions, otherwise uses the official CLI directly"
        ),
        connector="copilot",
        menu=CONNECT_MENU_VENDORS,
        runtime="copilot-sdk",
        acp_agent="copilot",
        self_contained=True,
        detect=_copilot_subscription_ready,
        product_detect=_copilot_product_present,
        unavailable_hint=(
            f"{missing_extra_hint('copilot-sdk')}; or run "
            "`npm install -g @github/copilot`; then run `copilot login`"
        ),
    ),
    ConnectionProfile(
        id="gemini-cli",
        label="Gemini CLI",
        description="Google AI Pro / Ultra or Code Assist through Google sign-in over ACP",
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="gemini",
        self_contained=True,
        harness_openness="open",
        model_openness="Gemini models",
        transport="ACP",
        license="Apache-2.0",
        detect=lambda: shutil.which("gemini") is not None,
        unavailable_hint=(
            "run `npm install -g @google/gemini-cli`, then run `gemini` "
            "and choose Sign in with Google using your plan's account"
        ),
    ),
    ConnectionProfile(
        id="devin",
        harness_openness="closed",
        model_openness="multi-model",
        transport="ACP",
        label="Devin",
        description="Cognition's Devin CLI on your Devin account, through its native ACP server",
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="devin",
        self_contained=True,
        detect=_devin_cli_ready,
        unavailable_hint=(
            "run `curl -fsSL https://cli.devin.ai/install.sh | bash`, then run `devin auth login`"
        ),
    ),
    ConnectionProfile(
        id="droid",
        harness_openness="closed",
        model_openness="any model + BYOK",
        transport="ACP",
        label="Factory Droid",
        description="Use Factory Droid through its locally authenticated CLI and ACP mode",
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="droid",
        self_contained=True,
        detect=_droid_cli_ready,
        unavailable_hint="install Factory Droid, then complete the vendor CLI sign-in",
    ),
    ConnectionProfile(
        id="kiro",
        harness_openness="closed",
        model_openness="multi-model",
        transport="ACP",
        label="Kiro",
        description=("Use a Kiro or Amazon Q Developer plan over ACP through Kiro CLI sign-in"),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="kiro",
        self_contained=True,
        detect=_kiro_cli_ready,
        unavailable_hint=(
            "install Kiro CLI from https://kiro.dev/docs/cli/, then sign in "
            "with your Kiro or Amazon Q Developer account"
        ),
    ),
    ConnectionProfile(
        id="glm-cli",
        harness_openness="closed",
        model_openness="GLM models",
        transport="ACP",
        label="GLM Coding Plan",
        description="Use a paid GLM Coding Plan through its authenticated ACP agent",
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="glm",
        detect=_glm_cli_ready,
        unavailable_hint=(
            "run `npm install -g glm-acp-agent`, then set your Z.AI key for the agent"
        ),
    ),
    ConnectionProfile(
        id="qwen-code",
        harness_openness="open",
        model_openness="open weights",
        transport="ACP",
        label="Qwen Code",
        description=("QwenLM's first-party open-source coding agent through its stable ACP mode"),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="qwen",
        self_contained=True,
        detect=_qwen_code_ready,
        unavailable_hint=(
            "Install with `npm install -g @qwen-code/qwen-code`, then run `qwen` and enter `/auth` to configure your provider or plan"
        ),
    ),
    ConnectionProfile(
        id="kimi-code",
        harness_openness="open",
        model_openness="open weights",
        transport="ACP",
        label="Kimi Code",
        description=("Moonshot AI's first-party coding agent through its official ACP server"),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="kimi",
        self_contained=True,
        detect=_kimi_code_ready,
        unavailable_hint=(
            "run `curl -fsSL https://code.kimi.com/kimi-code/install.sh | bash`, "
            "then run `kimi` and complete `/login`"
        ),
    ),
    ConnectionProfile(
        id="deepagents-code",
        harness_openness="open",
        model_openness="any model",
        transport="ACP",
        label="Deep Agents Code",
        description=("LangChain's MIT-licensed terminal coding agent over its own ACP server"),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="deepagents-code",
        self_contained=True,
        detect=_deepagents_code_ready,
        unavailable_hint=(
            "run `curl -LsSf https://langch.in/dcode | bash`, then run `dcode` and complete `/auth`"
        ),
    ),
    ConnectionProfile(
        id="junie",
        harness_openness="closed",
        model_openness="multi-model",
        transport="ACP",
        label="Junie",
        description=("JetBrains Junie through its CLI and ACP server on your JetBrains AI account"),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="junie",
        self_contained=True,
        detect=_junie_cli_ready,
        unavailable_hint="run `npm install -g @jetbrains/junie`, then sign in with Junie CLI",
    ),
    ConnectionProfile(
        id="fx",
        harness_openness="open",
        model_openness="AI Gateway models",
        transport="ACP",
        license="Apache-2.0",
        label="fx",
        description=(
            "Use Vercel Labs' experimental fx agent over ACP through the "
            "account signed in with `fx login`. Models are billed as Vercel "
            "AI Gateway credits"
        ),
        connector="acp",
        menu=CONNECT_MENU_VENDORS,
        acp_agent="fx",
        self_contained=True,
        detect=_fx_cli_ready,
        product_detect=lambda: shutil.which("fx") is not None,
        unavailable_hint=(
            "install with `curl -fsSL https://fx.sh/setup.sh | bash`, then run `fx login`"
        ),
    ),
]

# Installation does not establish account sign-in. Vendor processes perform
# that check on first connection; tell the user before selecting a route.
_AGENT_PROFILES = [
    replace(p, verify_on_connect=True, auth_mode="subscription")
    if p.connector in {"acp", "prime-rpc", "runtime", "copilot"}
    else p
    for p in _AGENT_PROFILES
]
_LEGACY_PLAN_PROFILES.extend(
    ConnectionProfile(
        id=f"plan-agent-{p.id}",
        label=f"{p.label} (use agent harness)",
        description=f"Switch to {p.label}'s coding loop. {p.description}",
        connector="plan-agent",
        acp_agent=p.id,
        menu=CONNECT_MENU_PLAN,
        detect=p.detect,
        product_detect=p.product_detect,
        unavailable_hint=p.unavailable_hint,
        verify_on_connect=p.verify_on_connect,
        transport=p.transport,
    )
    for p in _AGENT_PROFILES
    if p.id not in {"copilot", "kimi-code", "grok-cli"}
)


# Existing-harness categories. v1 is three rows (Subscriptions / ACP / Other).
# v2 replaces Other with Open, and adds Closed only once that list has members.
_AGENT_SUBSCRIPTIONS = ConnectionProfile(
    id="agent-subscriptions",
    label="Subscriptions",
    description="Use a vendor account or configure credentials in the agent’s CLI.",
    connector="vendor-picker",
    menu=CONNECT_MENU_AGENTS,
    detect=lambda: True,
)
_AGENT_ACP = ConnectionProfile(
    id="agent-acp",
    label="ACP agents",
    description="OpenCode, Goose, Aider, Cline and every other ACP agent",
    connector="acp-picker",
    menu=CONNECT_MENU_AGENTS,
    transport="ACP",
    detect=lambda: True,
)
_OTHER_HARNESSES = ConnectionProfile(
    id="other-harnesses",
    label="Other harnesses",
    description="Optional non-ACP integrations, including Hugging Face Tau",
    connector="harness-picker",
    menu=CONNECT_MENU_AGENTS,
    detect=lambda: True,
)
_AGENT_OPEN = ConnectionProfile(
    id="agent-open-harnesses",
    label="Open harnesses",
    description=(
        "Open-source harnesses on GitHub. Connect with your API key or a local "
        "model — same key flow as SuperQode's own harnesses."
    ),
    connector="open-harness-picker",
    menu=CONNECT_MENU_AGENTS,
    detect=lambda: True,
)
_AGENT_CLOSED = ConnectionProfile(
    id="agent-closed-harnesses",
    label="Closed harnesses",
    description=(
        "Proprietary harnesses. Connect with that vendor's API key or a local "
        "endpoint. You can still run open models through their API."
    ),
    connector="closed-harness-picker",
    menu=CONNECT_MENU_AGENTS,
    detect=lambda: True,
)
_AGENT_BY_LANGUAGE = ConnectionProfile(
    id="agent-by-language",
    label="By language",
    description=(
        "Browse harnesses by what they are written in — Rust, Python, "
        "TypeScript and the rest — when the runtime you already have matters."
    ),
    connector="language-picker",
    menu=CONNECT_MENU_AGENTS,
    detect=lambda: True,
)
_AGENT_SUBSCRIPTIONS_V2 = ConnectionProfile(
    id="agent-subscriptions",
    label="Subscriptions",
    description="Use a vendor account or configure credentials in the agent’s CLI.",
    connector="vendor-picker",
    menu=CONNECT_MENU_AGENTS,
    detect=lambda: True,
)
_AGENT_ACP_V2 = ConnectionProfile(
    id="agent-acp",
    label="ACP",
    description=(
        "Agents that speak Agent Client Protocol. They keep their own login. "
        "OpenCode, Goose, Aider, Cline, and the live catalog."
    ),
    connector="acp-picker",
    menu=CONNECT_MENU_AGENTS,
    transport="ACP",
    detect=lambda: True,
)
# v2 alias: :connect other-harnesses opens Open, with a one-line notice.
_OTHER_HARNESSES_V2 = ConnectionProfile(
    id="other-harnesses",
    label="Other harnesses",
    description="Now listed under Open harnesses.",
    connector="open-harness-picker",
    detect=lambda: True,
)
# :connect open-harnesses / :connect closed-harnesses resolve even when the
# Closed row is omitted from the existing-harness screen.
_OPEN_HARNESSES_ALIAS = ConnectionProfile(
    id="open-harnesses",
    label="Open harnesses",
    description=_AGENT_OPEN.description,
    connector="open-harness-picker",
    detect=lambda: True,
)
_CLOSED_HARNESSES_ALIAS = ConnectionProfile(
    id="closed-harnesses",
    label="Closed harnesses",
    description=_AGENT_CLOSED.description,
    connector="closed-harness-picker",
    detect=lambda: True,
)


def _uhp_configured() -> bool:
    """Whether a UHP server address is already known."""
    from .uhp import is_configured

    try:
        return is_configured()
    except Exception:  # noqa: BLE001 - availability probes must never raise
        return False


_UHP_SERVER = ConnectionProfile(
    id="uhp",
    label="UHP server",
    description="Harnesses on a Unified Harness Protocol server, discovered over HTTP",
    connector="uhp-picker",
    transport="UHP",
    detect=_uhp_configured,
    unavailable_hint=(
        "No UHP server is set. Run `superqode connect uhp --base-url https://your-server`."
    ),
)

_PROTOCOLS = ConnectionProfile(
    id="protocols",
    label="Reach a remote agent with protocols",
    description="ACP, A2A, or UHP",
    connector="protocols-menu",
    menu=CONNECT_MENU_ROOT,
    detect=lambda: True,
)
_PROTOCOL_ACP = ConnectionProfile(
    id="protocol-acp",
    label="Agent Client Protocol (ACP)",
    description="A coding agent you run as a local process",
    connector="acp-picker",
    menu=CONNECT_MENU_PROTOCOLS,
    transport="ACP",
    detect=lambda: True,
)
_PROTOCOL_A2A = ConnectionProfile(
    id="protocol-a2a",
    label="Agent2Agent (A2A)",
    description="A remote agent from its Agent Card: open, Bearer, API key, OAuth, headers, or mTLS",
    connector="a2a-picker",
    menu=CONNECT_MENU_PROTOCOLS,
    transport="A2A",
    detect=lambda: True,
)
_PROTOCOL_UHP = ConnectionProfile(
    id="protocol-uhp",
    label="Unified Harness Protocol (UHP)",
    description="Harnesses on a UHP server, running locally or remotely",
    connector="uhp-picker",
    menu=CONNECT_MENU_PROTOCOLS,
    transport="UHP",
    detect=lambda: True,
)

_PROTOCOL_PROFILES: List[ConnectionProfile] = [
    _PROTOCOL_ACP,
    _PROTOCOL_A2A,
    _PROTOCOL_UHP,
]

# Appended rather than written inline, because the root list is defined before
# the protocol rows it points at.
_ROOT_PROFILES.append(_PROTOCOLS)

_AGENT_CATEGORY_PROFILES: List[ConnectionProfile] = [
    _AGENT_SUBSCRIPTIONS,
    _AGENT_ACP,
    _OTHER_HARNESSES,
]


def _const_detect(ready: bool) -> Callable[[], bool]:
    """Bind a boolean into a detect() probe without a late-binding lambda."""

    def _probe() -> bool:
        return ready

    return _probe


def _always_ready() -> bool:
    return True


def _catalog_harness_profiles(menu: str) -> List[ConnectionProfile]:
    """Open/Closed leaf rows from a live catalog query, not an import-time snapshot."""
    from superqode.harness.catalog import optional_harnesses
    from superqode.providers.harness_catalog import list_entries

    screen = CONNECT_MENU_OPEN if menu == "open" else CONNECT_MENU_CLOSED
    optional = {entry.id: entry for entry in optional_harnesses()}
    profiles: List[ConnectionProfile] = []
    for entry in list_entries(menu):
        harness_id = entry.harness_id or entry.id
        definition = optional.get(harness_id)
        auth_spec = next((spec for spec in entry.auth if spec.detect is not None), None)
        key_spec = next((spec for spec in entry.auth if spec.mode in {"byok", "local"}), None)
        if definition is not None:
            detect = _const_detect(bool(definition.available))
            hint = definition.issue
        elif auth_spec is not None:
            detect = auth_spec.detect
            hint = auth_spec.unavailable_hint
        else:
            detect = _always_ready
            hint = ""
        if key_spec is None or key_spec.after_auth in {"setup-card", "inspect"}:
            detect = _const_detect(False)
            hint = (
                entry.support_note or "Integration pending. Select this entry for its setup guide."
            )
        profiles.append(
            ConnectionProfile(
                id=entry.id,
                label=entry.label,
                description=entry.description,
                connector=(key_spec.connector if key_spec is not None else "key-harness"),
                menu=screen,
                runtime=harness_id,
                acp_agent=entry.acp_agent,
                harness_openness=entry.openness if entry.openness in {"open", "closed"} else "",
                license=entry.license,
                transport="ACP"
                if entry.acp_agent
                else "API"
                if key_spec and key_spec.after_auth == "vendor-key-runtime"
                else "",
                auth_mode=key_spec.mode if key_spec is not None else "",
                detect=detect,
                unavailable_hint=hint,
            )
        )
    if menu == "open":
        # Cross-link, not a duplicate: the ACP registry (fast-agent,
        # deepagents-code, …) lives on its own screen. One row here stops
        # users hunting for ACP inside Open harnesses.
        profiles.append(
            ConnectionProfile(
                id="open-browse-acp",
                label="Browse ACP agents →",
                description=(
                    "Same agents over Agent Client Protocol with their own login — "
                    "fast-agent, Deep Agents Code, OpenCode and the live catalog."
                ),
                connector="acp-picker",
                menu=screen,
                transport="ACP",
                detect=_always_ready,
            )
        )
    return profiles


def _agent_category_profiles() -> List[ConnectionProfile]:
    """Existing-harness rows for the current connect-menu flag."""
    if connect_menu_version() != "v2":
        return list(_AGENT_CATEGORY_PROFILES)
    rows = [_AGENT_SUBSCRIPTIONS_V2, _AGENT_ACP_V2, _AGENT_OPEN]
    from superqode.providers.harness_catalog import list_entries

    if list_entries("closed"):
        rows.append(_AGENT_CLOSED)
    rows.append(_AGENT_BY_LANGUAGE)
    return rows


def _dedupe_by_id(profiles: List[ConnectionProfile]) -> List[ConnectionProfile]:
    """First occurrence wins, so a hand-written profile beats its catalog row."""
    seen: set[str] = set()
    unique: List[ConnectionProfile] = []
    for profile in profiles:
        if profile.id in seen:
            continue
        seen.add(profile.id)
        unique.append(profile)
    return unique


def _flat_profiles() -> List[ConnectionProfile]:
    """Completion/registry list. v2 swaps Other for Open; Closed appears when drawn."""
    if connect_menu_version() != "v2":
        profiles = list(_PROFILES)
    else:
        replacements = {
            "other-harnesses": _AGENT_OPEN,
            "agent-subscriptions": _AGENT_SUBSCRIPTIONS_V2,
            "agent-acp": _AGENT_ACP_V2,
        }
        profiles = [replacements.get(profile.id, profile) for profile in _PROFILES]
        from superqode.providers.harness_catalog import list_entries

        if list_entries("closed"):
            with_closed: List[ConnectionProfile] = []
            for profile in profiles:
                with_closed.append(profile)
                if profile.id == "agent-open-harnesses":
                    with_closed.append(_AGENT_CLOSED)
            profiles = with_closed
    # Open and Closed key-path ids (:connect tau, :connect droid-key) are
    # catalog-driven rather than hand-written. Both belong here or `--connect`
    # and tab completion accept one category and reject the other.
    return _dedupe_by_id(
        [
            *profiles,
            *_catalog_harness_profiles("open"),
            *_catalog_harness_profiles("closed"),
            *_catalog_account_profiles(),
            # Protocol rows are drawn, so `--connect protocol-uhp` has to
            # validate the same way every other drawn row does.
            *_PROTOCOL_PROFILES,
        ]
    )


# ``:connect acp`` predates the categories and still opens the ACP catalogue.
_ACP_MENU_PROFILES: List[ConnectionProfile] = [
    ConnectionProfile(
        id="acp",
        label="ACP agents",
        description="OpenCode, Goose, Aider, Cline and every other ACP agent",
        connector="acp-picker",
        menu=CONNECT_MENU_ACP,
        transport="ACP",
        detect=lambda: True,
    ),
]

_RLM_MENU = [p for p in _RLM_PROFILES if p.id in {"rlm-start", "rlm-a2a", "rlm-settings"}]

_PROFILES: List[ConnectionProfile] = [
    *_ROOT_PROFILES,
    *_AGENT_CATEGORY_PROFILES,
    *_AGENT_PROFILES,
    *_ACP_MENU_PROFILES,
    *_HARNESS_PROFILES,
    *_RLM_MENU,
    *_MODEL_PROFILES,
    *_PLAN_PROFILES,
    *_BUILD_PROFILES,
    *_SYSTEMONE_PROFILES,
]

#: Pre-ladder alias kept for callers that import the old list name.
_SUBSCRIPTION_PROFILES = _AGENT_PROFILES

# Compatibility-only profiles remain directly resolvable without appearing in
# the Connect picker or its completion list.
_LEGACY_PROFILES: List[ConnectionProfile] = [
    replace(_RLM_MENU[0], id="rlm-host"),
    *(p for p in _RLM_PROFILES if p not in _RLM_MENU),
    *[replace(profile, menu="") for profile in _NATIVE_PLAN_SHORTCUTS],
    *[replace(profile, menu="") for profile in _LEGACY_PLAN_PROFILES],
    ConnectionProfile(
        id="copilot-cli",
        label="GitHub Copilot CLI",
        description="Official Copilot CLI over ACP; also available in the ACP picker",
        connector="acp",
        acp_agent="copilot",
        self_contained=True,
        detect=_copilot_acp_ready,
        unavailable_hint="run `npm install -g @github/copilot`, then run `copilot login`",
    ),
    ConnectionProfile(
        id="copilot-acp",
        label="GitHub Copilot ACP",
        description="Older alias for the GitHub Copilot CLI route",
        connector="acp",
        acp_agent="copilot",
        detect=_copilot_acp_ready,
        unavailable_hint="run `npm install -g @github/copilot`, then run `copilot login`",
    ),
    ConnectionProfile(
        id="claude-api",
        label="Claude Agent SDK (API key)",
        description="Compatibility route for the Anthropic API-key runtime; prefer BYOK",
        connector="runtime",
        runtime="claude-agent-sdk",
        self_contained=True,
        detect=lambda: (
            importlib.util.find_spec("claude_agent_sdk") is not None
            and bool(os.environ.get("ANTHROPIC_API_KEY"))
        ),
        unavailable_hint=missing_extra_hint(
            "claude-agent-sdk", suffix="then set ANTHROPIC_API_KEY"
        ),
    ),
    ConnectionProfile(
        id="zai",
        label="Z.AI GLM API",
        description="Compatibility route for the Z.AI general API; prefer BYOK",
        connector="byok",
        runtime="builtin",
        byok_provider="zai",
        detect=_zai_ready,
        unavailable_hint="set ZAI_API_KEY",
    ),
    # `:connect subscriptions` predates the ownership ladder and opened the
    # vendor list directly. Keep that shortcut exact for scripts and muscle
    # memory even though new users reach it through Existing harnesses.
    ConnectionProfile(
        id="subscriptions",
        label="Subscriptions",
        description="Use a vendor account or configure credentials in the agent’s CLI.",
        connector="vendor-picker",
        detect=lambda: True,
    ),
]

_BY_ID = {
    p.id: p
    for p in (
        *_PROFILES,
        *_LEGACY_PROFILES,
        _AGENT_OPEN,
        _AGENT_CLOSED,
        _OPEN_HARNESSES_ALIAS,
        _CLOSED_HARNESSES_ALIAS,
        _UHP_SERVER,
        _PROTOCOLS,
        *_PROTOCOL_PROFILES,
    )
}

_BY_MENU = {
    CONNECT_MENU_ROOT: _ROOT_PROFILES,
    CONNECT_MENU_SYSTEMONE: _SYSTEMONE_PROFILES,
    CONNECT_MENU_AGENTS: _AGENT_CATEGORY_PROFILES,
    CONNECT_MENU_PROTOCOLS: _PROTOCOL_PROFILES,
    CONNECT_MENU_VENDORS: _AGENT_PROFILES,
    CONNECT_MENU_ACP: _ACP_MENU_PROFILES,
    CONNECT_MENU_OPEN: (),
    CONNECT_MENU_CLOSED: (),
    CONNECT_MENU_HARNESS: _HARNESS_PROFILES,
    CONNECT_MENU_RLM: _RLM_MENU,
    CONNECT_MENU_MODELS: _MODEL_PROFILES,
    CONNECT_MENU_KEY_MODELS: (),
    CONNECT_MENU_PLAN: _PLAN_PROFILES,
    CONNECT_MENU_BUILD: _BUILD_PROFILES,
}

#: Human titles and subtitles for each ``:connect`` screen.
CONNECT_MENU_TITLES = {
    CONNECT_MENU_SYSTEMONE: (
        "SystemOne models",
        "Choose a model for typed decisions. Requires its own API key.",
    ),
    CONNECT_MENU_ROOT: (
        "Connect",
        "Start from Detected, or choose how the loop runs.",
    ),
    CONNECT_MENU_AGENTS: (
        "Existing harnesses",
        "Each brings its own tools and model. Pick how you connect.",
    ),
    CONNECT_MENU_VENDORS: (
        "Subscriptions",
        "Choose an agent to see which sign-in or key it uses.",
    ),
    CONNECT_MENU_ACP: (
        "ACP agents",
        "Agents that speak Agent Client Protocol.",
    ),
    CONNECT_MENU_LANGUAGE: (
        "By language",
        "What each harness is written in, from its own build manifest.",
    ),
    CONNECT_MENU_OPEN: (
        "Open harnesses",
        "Open-source harnesses. Connect with your API key or a local model.",
    ),
    CONNECT_MENU_CLOSED: (
        "Closed harnesses",
        "Proprietary harnesses. Connect with that vendor's API key or a local endpoint.",
    ),
    CONNECT_MENU_HARNESS: (
        "Select a harness",
        "Step 1 of 2. You choose the model next.",
    ),
    CONNECT_MENU_RLM: (
        "RLM options",
        "Choose an execution boundary, then your model. Remote and paid routing are optional.",
    ),
    CONNECT_MENU_MODELS: (
        "Select a model",
        "Step 2 of 2. Where the model comes from.",
    ),
    CONNECT_MENU_KEY_MODELS: (
        "Select a model",
        "Local, your API key, or the agent’s own authenticated account.",
    ),
    CONNECT_MENU_PLAN: (
        "Subscription models",
        "Coming soon",
    ),
    CONNECT_MENU_BUILD: (
        "Build your own harness (Advanced)",
        "Configure tools and workflows in repository YAML. Choose an existing harness for guided setup.",
    ),
}

_V2_AGENTS_TITLE = (
    "Existing harnesses",
    "Pick how you authenticate. Open is about the harness source, not the model.",
)
_V2_AGENTS_TITLE_WITH_CLOSED = (
    "Existing harnesses",
    "Pick how you authenticate. Open vs Closed is about the harness source, not the model.",
)


def connect_menu_titles() -> dict:
    """Titles for the current connect-menu flag. v2 rewrites the agents helper."""
    titles = dict(CONNECT_MENU_TITLES)
    if connect_menu_version() == "v2":
        from superqode.providers.harness_catalog import list_entries

        # The design sentence names Closed; omit that clause while the row is hidden.
        titles[CONNECT_MENU_AGENTS] = (
            _V2_AGENTS_TITLE_WITH_CLOSED if list_entries("closed") else _V2_AGENTS_TITLE
        )
    # ``by-language:<Language>`` is one screen per language, so its titles are
    # generated from the same index the rows come from.
    for row in _language_index_profiles():
        # "Unknown" is a statement about what we could establish, not a language,
        # so it does not read as one in a sentence.
        subtitle = (
            "Harnesses with no published source or build manifest to read."
            if row.label == UNKNOWN_LANGUAGE_LABEL
            else f"Harnesses implemented in {row.label}."
        )
        titles[f"{CONNECT_MENU_LANGUAGE_PREFIX}{row.label}"] = (
            f"{row.label} harnesses",
            subtitle,
        )
    return titles


def _language_routes() -> List[tuple[ConnectionProfile, str]]:
    """Every connect route, paired with the language its harness is written in.

    All three routes count, not just the key-harness screens: a subscription is
    as real a way to reach Qwen Code as its API key is, and a language screen
    that quietly omitted the Subscriptions list would under-report every vendor
    agent. A harness reachable two ways appears twice, which is what the rest of
    ``:connect`` already does -- the labels say "(API key)" where they differ.
    """
    from superqode.harness.hub import language_for_reference
    from superqode.providers.harness_catalog import get_entry

    routes: List[tuple[ConnectionProfile, str]] = []
    covered: set[str] = set()

    def add(profile: ConnectionProfile, *hints: str) -> None:
        found = language_for_reference(*hints, profile.id)
        routes.append((profile, found.language if found else UNKNOWN_LANGUAGE_LABEL))
        for hint in (*hints, profile.id):
            token = (hint or "").strip().casefold()
            if token:
                covered.add(token)
                covered.add(token.removesuffix("-key"))

    # SuperQode's own harnesses. `harness-presets` and `harness-repo` open
    # further menus rather than naming a harness, so they are not routes.
    # "Core" and "RLM" mean nothing next to a list of named products, so they
    # are labelled with whose harnesses they are; `_profiles_for_language`
    # then sorts them below the third-party ones.
    for profile in _HARNESS_PROFILES:
        if profile.runtime:
            plain = profile.label.replace(" (recommended)", "").strip()
            add(replace(profile, label=f"SuperQode {plain}"), profile.runtime)
    for profile in _AGENT_PROFILES:
        add(profile, profile.runtime or "", profile.acp_agent or "")
    for screen in ("open", "closed"):
        for profile in _catalog_harness_profiles(screen):
            entry = get_entry(profile.id)
            add(profile, (entry.harness_id or "") if entry else "")

    # The ACP registry's long tail: everything `:connect acp` can reach that no
    # curated route above already covers. Without these the index under-reports
    # every language whose agents are ACP-only -- most of the Python ones.
    for agent_id, data in _acp_registry_agents().items():
        short = str(data.get("short_name") or "").strip()
        if not short or short.casefold() in covered:
            continue
        label = str(data.get("name") or short)
        add(
            ConnectionProfile(
                id=f"acp-{short}",
                label=label,
                description=str(data.get("description") or "")[:120],
                connector="acp",
                acp_agent=short,
                transport="ACP",
                detect=_always_ready,
            ),
            short,
        )
    return routes


def _acp_registry_agents() -> dict:
    """The ACP agent registry, or nothing if it cannot be read.

    Reading it touches every agent TOML, so a failure must degrade to the
    curated routes rather than taking the whole screen down with it.
    """
    import asyncio

    from superqode.agents.registry import get_all_acp_agents

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:  # pragma: no cover - the connect screens build these synchronously
        return {}
    try:
        return asyncio.run(get_all_acp_agents()) or {}
    except Exception:  # noqa: BLE001 - a browse screen must not fail closed
        return {}


def _language_index_profiles() -> List[ConnectionProfile]:
    """One row per language present across every connect route, commonest first."""
    counts: dict[str, int] = {}
    for _profile, name in _language_routes():
        counts[name] = counts.get(name, 0) + 1
    order = sorted(counts, key=lambda name: (-counts[name], name))
    return [
        ConnectionProfile(
            id=f"language-{name.lower()}",
            label=name,
            description=(
                f"{counts[name]} harness{'es' if counts[name] != 1 else ''} "
                + (
                    "whose language is not published"
                    if name == UNKNOWN_LANGUAGE_LABEL
                    else f"written in {name}"
                )
            ),
            connector="language-harness-picker",
            menu=CONNECT_MENU_LANGUAGE,
            detect=_always_ready,
        )
        for name in order
    ]


def _profiles_for_language(language: str) -> List[ConnectionProfile]:
    """Every connect route to a harness written in one language."""
    wanted = language.strip().casefold()
    rows = [
        replace(profile, menu=f"{CONNECT_MENU_LANGUAGE_PREFIX}{language}")
        for profile, name in _language_routes()
        if name.casefold() == wanted
    ]
    # SuperQode's own harnesses go last. Someone browsing by language is
    # looking for an agent they already have, not for the harnesses that ship
    # in the box, and those sit one screen away under Harness anyway.
    rows.sort(key=lambda profile: profile.id.startswith("harness-"))
    return _dedupe_by_id(rows)


def list_connection_profiles(menu: Optional[str] = None) -> List[ConnectionProfile]:
    """Profiles for one ``:connect`` menu, or every visible profile.

    ``menu=None`` returns the flat list (root, agents, models, build) used for
    completion and name lookup. Pass a menu id to get exactly what that screen
    shows, in display order. The agents screen and the flat list branch on
    ``SUPERQODE_CONNECT_MENU``.
    """
    if menu is None:
        return _flat_profiles()
    if menu == CONNECT_MENU_RLM:
        # Keep every legacy shortcut resolvable without advertising permutations.
        return list(_RLM_MENU)
    if menu == CONNECT_MENU_AGENTS:
        return _agent_category_profiles()
    if menu == CONNECT_MENU_OPEN:
        profiles = _catalog_harness_profiles("open")
        # Keep the navigation shortcut after the alphabetized products.
        return sorted(
            profiles,
            key=lambda profile: (
                profile.id == "open-browse-acp",
                profile.label.casefold(),
                profile.id,
            ),
        )
    if menu == CONNECT_MENU_CLOSED:
        return sorted(
            _catalog_harness_profiles("closed"),
            key=lambda profile: (profile.label.casefold(), profile.id),
        )
    if menu == CONNECT_MENU_PLAN:
        return sorted(_PLAN_PROFILES, key=lambda profile: (profile.label.casefold(), profile.id))
    if menu == CONNECT_MENU_VENDORS:
        return sorted(
            _BY_MENU.get(menu, ()),
            key=lambda profile: (profile.label.casefold(), profile.id),
        )
    if menu == CONNECT_MENU_LANGUAGE:
        return _language_index_profiles()
    if str(menu).startswith(CONNECT_MENU_LANGUAGE_PREFIX):
        return _profiles_for_language(str(menu)[len(CONNECT_MENU_LANGUAGE_PREFIX) :])
    if menu == CONNECT_MENU_KEY_MODELS:
        # A derived list of supported model sources.
        return [
            replace(profile, menu=CONNECT_MENU_KEY_MODELS)
            for profile in _MODEL_PROFILES
            if profile.id in {"local", "byok"}
        ]
    return list(_BY_MENU.get(menu, ()))


def get_connection_profile(id_or_label: str) -> Optional[ConnectionProfile]:
    """Look up a profile by id (preferred) or, failing that, by label match."""
    key = (id_or_label or "").strip().lower()
    if key == "other-harnesses":
        return _OTHER_HARNESSES_V2 if connect_menu_version() == "v2" else _OTHER_HARNESSES
    if key == "agent-subscriptions":
        return _AGENT_SUBSCRIPTIONS_V2 if connect_menu_version() == "v2" else _AGENT_SUBSCRIPTIONS
    if key == "agent-acp":
        return _AGENT_ACP_V2 if connect_menu_version() == "v2" else _AGENT_ACP
    if key.startswith("account-"):
        return next((p for p in _catalog_account_profiles() if p.id == key), None)
    if key in _BY_ID:
        return _BY_ID[key]
    catalog_rows = (*_catalog_harness_profiles("open"), *_catalog_harness_profiles("closed"))
    for profile in catalog_rows:
        if profile.id == key or profile.label.lower() == key:
            return profile
    for profile in (*_flat_profiles(), *_LEGACY_PROFILES, _AGENT_OPEN, _AGENT_CLOSED):
        if profile.label.lower() == key:
            return profile
    return None


def _catalog_account_profiles() -> List[ConnectionProfile]:
    from superqode.providers.harness_catalog import HARNESS_CATALOG

    return [
        ConnectionProfile(
            id=f"account-{entry.id}",
            label=f"{entry.label} (use agent account)",
            description="Use this agent’s configured account and model; billing is unverified",
            connector="harness-account",
            runtime=entry.id,
            acp_agent=entry.acp_agent,
            transport="ACP",
            verify_on_connect=True,
        )
        for entry in HARNESS_CATALOG
        if entry.list_visible and any(spec.mode == "subscription" for spec in entry.auth)
    ]


def connection_profile_ids(
    *, include_legacy: bool = False, menu: Optional[str] = None
) -> List[str]:
    """Visible profile ids, optionally scoped to a menu or including aliases."""
    profiles = list_connection_profiles(menu)
    if include_legacy and menu is None:
        profiles = [*profiles, *_LEGACY_PROFILES]
    return [p.id for p in profiles]


#: Readiness buckets for the agents screen, in display order. Grouping by what
#: is usable right now beats grouping by vendor or region, because readiness is
#: the only axis the user can act on without leaving the picker.
AGENT_READINESS_GROUPS = ("Ready now", "One step away", "Installable", "More")

#: Connectors that navigate to another screen rather than connecting anything.
#: They are pinned last so they never compete with named products for the top
#: of the list, and they carry no readiness of their own.
_BROWSE_CONNECTORS = frozenset(
    {
        "acp-picker",
        "harness-picker",
        "plan-picker",
        "open-harness-picker",
        "closed-harness-picker",
    }
)


def group_profiles_by_readiness(
    profiles: List[ConnectionProfile],
) -> List[tuple[str, List[ConnectionProfile]]]:
    """Bucket agent profiles by whether they can be used on this machine.

    "One step away" is a profile whose product is installed but not yet
    authenticated, which the detect probes report as unavailable with a hint
    that mentions signing in rather than installing.
    """
    buckets: dict[str, List[ConnectionProfile]] = {name: [] for name in AGENT_READINESS_GROUPS}
    for profile in profiles:
        if profile.connector in _BROWSE_CONNECTORS:
            buckets["More"].append(profile)
            continue
        if profile.available:
            buckets["Ready now"].append(profile)
            continue
        if profile.product_present:
            # They own it already; only our side is missing. Sorting this with
            # products they have never installed buries the fastest option.
            buckets["One step away"].append(profile)
            continue
        hint = (profile.unavailable_hint or "").lower()
        needs_install = any(
            token in hint for token in ("install", "npm ", "curl ", "brew ", "uv tool")
        )
        signin_only = ("login" in hint or "auth" in hint or "sign in" in hint) and not needs_install
        buckets["One step away" if signin_only else "Installable"].append(profile)
    return [(name, buckets[name]) for name in AGENT_READINESS_GROUPS if buckets[name]]


def grouped_menu_profiles(menu: str) -> List[tuple[str, List[ConnectionProfile]]]:
    """Return one screen's profiles in the order they are drawn.

    Screens are flat, with product lists alphabetized, so a product keeps the
    same position regardless of what is installed. Navigation and rendering both
    read this, so the highlight always matches the row on screen.
    """
    name = normalize_menu(menu)
    profiles = list_connection_profiles(name)

    return [("", list(profiles))]


def display_ordered_profiles(menu: str) -> List[ConnectionProfile]:
    """Flatten :func:`grouped_menu_profiles` into on-screen order.

    Selection and navigation index this, so it must match what is drawn.
    """
    return [profile for _group, profiles in grouped_menu_profiles(menu) for profile in profiles]


_DETECTED_CHIPS_CACHE: tuple[float, Optional[str], int, List[DetectedChip]] | None = None
_DETECTED_CHIPS_TTL = 3.0


def clear_detected_chips_cache() -> None:
    """Clear cached detected chips, e.g. after a profile or server install/switch."""
    global _DETECTED_CHIPS_CACHE
    _DETECTED_CHIPS_CACHE = None


def detected_chips(repo_root: Optional[Path] = None, *, limit: int = 5) -> List[DetectedChip]:
    """Clickable sources already usable here, for the connect header.

    Probes are local only (``which``, file and env checks); this renders on
    the first frame of ``:connect``.
    """
    global _DETECTED_CHIPS_CACHE
    now = time.monotonic()
    key = str(repo_root) if repo_root else None
    if _DETECTED_CHIPS_CACHE is not None:
        cached_time, cached_key, cached_limit, cached_result = _DETECTED_CHIPS_CACHE
        if now - cached_time < _DETECTED_CHIPS_TTL and cached_key == key and cached_limit == limit:
            return list(cached_result)

    ready = [
        profile
        for profile in _AGENT_PROFILES
        if profile.connector not in _BROWSE_CONNECTORS and profile.available
    ]

    extras: List[DetectedChip] = []
    try:
        from superqode.local.servers import SPECS, ServerManager

        manager = ServerManager()
        engines = [engine for engine in SPECS if manager.is_installed(engine)]
        if engines:
            label = engines[0] if len(engines) == 1 else f"{engines[0]} +{len(engines) - 1} local"
            extras.append(DetectedChip(label, "local", engines[0]))
    except Exception:  # noqa: BLE001 - a detection header must never break connect
        pass

    keyed = [env for env in _BYOK_KEY_ENVS if os.environ.get(env)]
    if keyed:
        extras.append(
            DetectedChip(
                f"{len(keyed)} API key{'s' if len(keyed) > 1 else ''}",
                "menu",
                CONNECT_MENU_MODELS,
            )
        )

    root = repo_root or Path.cwd()
    for marker in (".claude", "AGENTS.md", "CLAUDE.md", ".cursor"):
        try:
            if (root / marker).exists():
                extras.append(DetectedChip(f"{marker} in this repo", "info"))
                break
        except OSError:
            break

    budget = max(1, limit - len(extras))
    if len(ready) > budget:
        named = ready[: budget - 1]
        chips = [
            DetectedChip(profile.label.replace(" subscription", ""), "profile", profile.id)
            for profile in named
        ]
        chips.append(DetectedChip(f"+{len(ready) - len(named)} more", "menu", CONNECT_MENU_AGENTS))
    else:
        chips = [
            DetectedChip(profile.label.replace(" subscription", ""), "profile", profile.id)
            for profile in ready
        ]
    result = [*chips, *extras]
    _DETECTED_CHIPS_CACHE = (now, key, limit, result)
    return result


def detected_sources(repo_root: Optional[Path] = None, *, limit: int = 5) -> List[str]:
    """Labels only. Prefer ``detected_chips`` when the screen needs a jump target."""
    return [chip.label for chip in detected_chips(repo_root, limit=limit)]


__all__ = [
    "AGENT_READINESS_GROUPS",
    "CONNECT_MENUS",
    "CONNECT_MENU_AGENTS",
    "CONNECT_MENU_BUILD",
    "CONNECT_MENU_SYSTEMONE",
    "CONNECT_MENU_ACP",
    "CONNECT_MENU_LANGUAGE",
    "CONNECT_MENU_LANGUAGE_PREFIX",
    "CONNECT_MENU_CLOSED",
    "CONNECT_MENU_HARNESS",
    "CONNECT_MENU_RLM",
    "CONNECT_MENU_KEY_MODELS",
    "CONNECT_MENU_MODELS",
    "CONNECT_MENU_OPEN",
    "CONNECT_MENU_PLAN",
    "CONNECT_MENU_ROOT",
    "CONNECT_MENU_SUBSCRIPTIONS",
    "CONNECT_MENU_VENDORS",
    "CONNECT_MENU_TITLES",
    "ConnectionProfile",
    "connect_menu_titles",
    "connect_menu_version",
    "DetectedChip",
    "detected_chips",
    "detected_sources",
    "group_profiles_by_readiness",
    "list_connection_profiles",
    "normalize_menu",
    "parent_menu",
    "get_connection_profile",
    "connection_profile_ids",
]
