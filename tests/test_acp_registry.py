"""Tests for the ACP agent registry compatibility API."""

import json
from datetime import UTC, datetime, timedelta

from superqode.agents.acp_registry import (
    get_all_registry_agents,
    get_registry_agent,
    get_registry_agent_by_short_name,
)
from superqode.acp_discovery import KNOWN_AGENTS
from superqode.agents.registry import get_agent
from superqode.agents.official_acp import OFFICIAL_ACP_AGENTS
from superqode.providers import acp_registry
from superqode.providers.acp_registry import (
    convert_registry_agent,
    registry_catalog_tier,
)


def test_registry_prefers_toml_agent_data_for_legacy_api():
    agent = get_registry_agent("codex.openai.com")

    assert agent is not None
    assert agent["short_name"] == "codex"
    assert agent["run_command"] == "codex-acp"
    assert agent["installation_command"] == "npm install -g @agentclientprotocol/codex-acp"


def test_registry_includes_toml_only_agents():
    agents = get_all_registry_agents()

    assert "ampcode.com" in agents
    assert agents["ampcode.com"]["short_name"] == "amp"
    assert agents["ampcode.com"]["run_command"] == "acp-amp"


def test_registry_short_name_lookup_uses_toml_data():
    agent = get_registry_agent_by_short_name("opencode")

    assert agent is not None
    assert agent["identity"] == "opencode.ai"
    assert agent["run_command"] == "opencode acp"


def test_registry_includes_official_grok_cli_agent():
    agent = get_registry_agent_by_short_name("grok")

    assert agent is not None
    assert agent["identity"] == "x.ai"
    assert agent["run_command"] == "grok agent stdio"


def test_acp_discovery_uses_grok_native_stdio_server():
    grok = next(agent for agent in KNOWN_AGENTS if agent["short_name"] == "grok")

    assert grok["command"] == ["grok", "agent", "stdio"]
    assert grok["requires_api_key"] is False
    # Both the generic xAI key and the CLI's own key env are accepted.
    assert grok["api_key_env_vars"] == ["XAI_API_KEY", "GROK_CODE_XAI_API_KEY"]


def test_acp_discovery_grok_models_lead_with_account_default():
    import asyncio

    from superqode.acp_discovery import ACPDiscovery, DiscoveredAgent

    agent = DiscoveredAgent(
        name="Grok Build", short_name="grok", command=["grok", "agent", "stdio"]
    )
    models = asyncio.run(ACPDiscovery()._get_models(agent))

    ids = [m.id for m in models]
    # Live consumer default first; fallback leads with grok-4.7.
    assert ids[0] == "grok-4.7"
    assert "grok-4.7-build-fast" in ids
    assert "grok-4.6" in ids
    assert "grok-4.5" in ids


def test_fast_agent_registry_uses_documented_acp_entrypoint():
    agent = get_registry_agent_by_short_name("fast-agent")

    assert agent is not None
    assert agent["identity"] == "fastagent.ai"
    assert agent["run_command"] == "uvx --from fast-agent-mcp@latest fast-agent-acp"
    assert agent["installation_command"] == "uv tool install -U fast-agent-mcp"


def test_registry_includes_official_acp_agents_page_entries():
    agents = get_all_registry_agents()

    for official in OFFICIAL_ACP_AGENTS:
        assert official["identity"] in agents


def test_bundled_catalog_covers_current_official_registry_additions():
    """Keep a useful offline catalog between live registry refreshes."""
    names = {agent["short_name"] for agent in get_all_registry_agents().values()}

    assert {
        "antigravity",
        "corust",
        "dimcode",
        "kimchi",
        "minimax",
        "nova",
    } <= names


def test_withdrawn_agoragentic_agent_is_not_bundled():
    assert get_registry_agent_by_short_name("agoragentic") is None
    assert get_agent("agoragentic") is None
    assert all(agent["short_name"] != "agoragentic" for agent in KNOWN_AGENTS)


def test_withdrawn_agoragentic_agent_is_not_restored_from_stale_cache(tmp_path, monkeypatch):
    cache_file = tmp_path / "acp_registry_cache.json"
    current_agent = {"id": "test-agent", "name": "Current agent"}
    cache_file.write_text(
        json.dumps(
            {
                "cached_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat(),
                "agents": [{"id": "agoragentic-acp", "name": "Agoragentic"}, current_agent],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(acp_registry, "CACHE_FILE", cache_file)
    monkeypatch.setattr(acp_registry, "_cached_agents", None)
    monkeypatch.setattr(acp_registry, "_cache_time", None)

    assert acp_registry.get_cached_acp_registry_agents() == [current_agent]


def test_registry_removed_stale_moltbot_alias():
    agents = get_all_registry_agents()

    assert "molt.bot" not in agents
    assert get_registry_agent_by_short_name("moltbot") is None
    openclaw = get_registry_agent_by_short_name("openclaw")
    assert openclaw is not None
    assert openclaw["identity"] == "openclaw.ai"


def test_bundled_catalog_uses_current_acp_commands():
    expected = {
        "gemini": "gemini --acp",
        "claude": "claude-agent-acp",
        "goose": "goose acp",
        "kimi": "kimi acp",
        "copilot": "copilot --acp --stdio",
        "qwen": "qwen --acp",
        "droid": "droid exec --output-format acp-daemon",
        "cortex": "cortex acp serve",
        "devin": "devin acp",
        "harn": "harn serve acp",
        "kilo": "kilo acp",
        "fx": "fx acp",
    }

    for short_name, command in expected.items():
        agent = get_registry_agent_by_short_name(short_name)
        assert agent is not None
        assert agent["run_command"] == command


def test_auto_discovery_covers_the_bundled_catalog():
    names = {agent["short_name"] for agent in KNOWN_AGENTS}

    assert {"devin", "harn", "kilo", "qwen", "copilot", "cortex"} <= names
    assert len(names) >= 30


def test_registry_converter_preserves_stable_alias_and_tier():
    converted = convert_registry_agent(
        {
            "id": "qwen-code",
            "name": "Qwen Code",
            "version": "0.20.1",
            "description": "Alibaba's coding assistant",
            "authors": ["Alibaba Qwen Team"],
            "distribution": {
                "npx": {
                    "package": "@qwen-code/qwen-code@0.20.1",
                    "args": ["--acp"],
                }
            },
        }
    )

    assert converted["identity"] == "qwenlm.github.io"
    assert converted["short_name"] == "qwen"
    assert converted["catalog_tier"] == "featured"
    assert converted["run_command"]["*"] == "qwen --acp"
    assert converted["actions"]["*"]["install"]["command"] == (
        "npm install -g @qwen-code/qwen-code@0.20.1"
    )


def test_registry_tiers_are_stable_for_public_aliases():
    assert registry_catalog_tier("codex-acp", "codex") == "featured"
    assert registry_catalog_tier("devin", "devin") == "enterprise"
    assert registry_catalog_tier("glm-acp-agent", "glm") == "all"


def test_deep_agents_code_is_registered_as_its_own_agent():
    """`dcode --acp` is the prebuilt coding agent, not the bare JS Deep Agent.

    Both are shipped, so they need separate identities: `deepagents` runs the
    JavaScript `deepagents-acp` package with a general-purpose agent, while
    `deepagents-code` runs LangChain's terminal coding agent.
    """
    code = get_registry_agent_by_short_name("deepagents-code")
    general = get_registry_agent_by_short_name("deepagents")

    assert code is not None and general is not None
    assert code["identity"] != general["identity"]
    assert code["run_command"] == "dcode --acp"
    assert code["installation_command"] == "uv tool install deepagents-code"
    assert registry_catalog_tier(code["identity"], code["short_name"]) == "featured"


def test_open_source_tags_survive_the_toml_to_metadata_conversion():
    """The Hub reads openness from these tags instead of keeping a second list."""
    agent = get_registry_agent_by_short_name("deepagents-code")

    assert "open-source" in agent["tags"]


def test_install_probe_accepts_normalized_string_run_command(monkeypatch):
    """Bundled registry lookup normalizes the platform command to a string."""
    from superqode.commands.acp import check_agent_installed

    monkeypatch.setattr("shutil.which", lambda name: "/tmp/qwen" if name == "qwen" else None)

    assert check_agent_installed({"run_command": "qwen --acp"}) is True


def test_convert_registry_agent_preserves_open_source_tags():
    """Hub openness reads ``open-source`` from converted catalog tags."""
    converted = convert_registry_agent(
        {
            "id": "bub",
            "name": "Bub",
            "description": "AI coding agent",
            "tags": ["community"],
            "_superqode": {
                "identity": "bub.dev",
                "short_name": "bub",
                "run_command": "bub acp serve",
                "tags": ["open-source", "coding", "acp"],
            },
        }
    )

    assert "open-source" in converted["tags"]
    assert "community" in converted["tags"]
    assert "official-acp" in converted["tags"]
    assert converted["run_command"]["*"] == "bub acp serve"


def test_bundled_bub_keeps_open_source_tag_through_catalog_conversion():
    """Regression: catalog conversion must not drop TOML openness tags."""
    from superqode.providers.acp_registry import _bundled_fallback

    bub_record = next(record for record in _bundled_fallback() if record.get("id") == "bub")
    converted = convert_registry_agent(bub_record)

    assert "open-source" in bub_record["_superqode"]["tags"]
    assert "open-source" in converted["tags"]
