"""Official Agent Client Protocol registry integration.

The ACP registry is the upstream source for agent metadata and distribution
manifests. SuperQode keeps a local cache and always has a bundled catalog for
offline use. Network access only occurs when callers explicitly request a
refresh, which keeps startup and the TUI deterministic.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shlex
import platform
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

REGISTRY_CDN_URL = "https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json"
CACHE_FILE = Path.home() / ".superqode" / "acp_registry_cache.json"
CACHE_TTL = timedelta(hours=1)

# Older registry snapshots still advertise this withdrawn npm distribution.
WITHDRAWN_REGISTRY_IDS = frozenset({"agoragentic-acp"})

# The default picker remains intentionally small. Installed agents are always
# shown, even when they are not in one of these curated groups.
FEATURED_AGENT_IDS = frozenset(
    {
        "amp-acp",
        "amp",
        "claude-acp",
        "claude",
        "cline",
        "codex-acp",
        "codex",
        "copilot",
        "cursor",
        "deepagents-code",
        "fx",
        "github-copilot-cli",
        "goose",
        "grok-build",
        "grok",
        "harn",
        "kilo",
        "kimi",
        "opencode",
        "omp",
        "pi-acp",
        "pi",
        "pydantic-coder",
        "qwen-code",
        "qwen",
    }
)
ENTERPRISE_AGENT_IDS = frozenset(
    {
        "auggie",
        "cortex",
        "cortex-code",
        "droid",
        "devin",
        "factory-droid",
        "junie",
        "poolside",
    }
)

# Registry ids do not always match the command users type. These aliases also
# keep existing SuperQode commands stable as upstream manifests evolve.
REGISTRY_SHORT_NAMES: dict[str, str] = {
    "amp-acp": "amp",
    "antigravity-acp": "antigravity",
    "claude-acp": "claude",
    "codebuddy-code": "codebuddy",
    "codex-acp": "codex",
    "cortex-code": "cortex",
    "corust-agent": "corust",
    "crow-cli": "crow",
    "factory-droid": "droid",
    "github-copilot-cli": "copilot",
    "glm-acp-agent": "glm",
    "grok-build": "grok",
    "minimax-code": "minimax",
    "minion-code": "minion",
    "pi-acp": "pi",
    "qwen-code": "qwen",
}

REGISTRY_IDENTITIES: dict[str, str] = {
    "amp-acp": "ampcode.com",
    "antigravity-acp": "antigravity.google",
    "auggie": "augmentcode.com",
    "claude-acp": "claude.com",
    "cline": "cline.bot",
    "codebuddy-code": "codebuddy.tencent.com",
    "codex-acp": "codex.openai.com",
    "cortex-code": "cortex.snowflake.com",
    "corust-agent": "corust.ai",
    "cursor": "cursor.com",
    "deepagents": "deepagents.langchain.com",
    "devin": "devin.ai",
    "dimcode": "dimcode.dev",
    "dirac": "dirac.run",
    "factory-droid": "factory.ai",
    "fast-agent": "fastagent.ai",
    "fx": "fx.sh",
    "gemini": "geminicli.com",
    "github-copilot-cli": "copilot.github.com",
    "goose": "goose.block.xyz",
    "grok-build": "x.ai",
    "harn": "harnlang.com",
    "junie": "junie.jetbrains.com",
    "kimchi": "kimchi.dev",
    "kimi": "kimi.moonshot.cn",
    "kilo": "kilo.ai",
    "mistral-vibe": "mistral-vibe.mistral.ai",
    "minimax-code": "agent.minimax.io",
    "nova": "compassap.ai",
    "opencode": "opencode.ai",
    "omp": "omp.sh",
    "pi-acp": "pi.dev",
    "poolside": "poolside.ai",
    "qoder": "qoder.com",
    "qwen-code": "qwenlm.github.io",
    "sigit": "sigit.dev",
    "stakpak": "stakpak.dev",
    "vtcode": "vtcode.dev",
    "glm-acp-agent": "glm.z.ai",
}

# Commands verified against the current upstream registry. Binary manifests use
# downloaded paths that are meaningful to registry clients, so SuperQode keeps
# stable PATH-based equivalents for terminal users.
REGISTRY_RUN_COMMANDS: dict[str, str] = {
    "auggie": "auggie --acp",
    "claude-acp": "claude-agent-acp",
    "cline": "cline --acp",
    "codex-acp": "codex-acp",
    "cortex-code": "cortex acp serve",
    "corust-agent": "corust-agent-acp",
    "cursor": "cursor-agent acp",
    "devin": "devin acp",
    "factory-droid": "droid exec --output-format acp-daemon",
    "fx": "fx acp",
    "gemini": "gemini --acp",
    "github-copilot-cli": "copilot --acp --stdio",
    "goose": "goose acp",
    "grok-build": "grok agent stdio",
    "harn": "harn serve acp",
    "junie": "junie --acp=true",
    "kimchi": "kimchi --mode acp",
    "kilo": "kilo acp",
    "kimi": "kimi acp",
    "mistral-vibe": "vibe-acp",
    "opencode": "opencode acp",
    "omp": "omp acp",
    "pi-acp": "pi-acp",
    "poolside": "pool acp",
    "qwen-code": "qwen --acp",
    "stakpak": "stakpak acp",
    "vtcode": "vtcode acp",
}

_cached_agents: list[dict[str, Any]] | None = None
_cache_time: datetime | None = None
_cached_catalog: list[dict[str, Any]] | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _published_registry_agents(agents: list[Any]) -> list[dict[str, Any]]:
    return [
        agent
        for agent in agents
        if isinstance(agent, dict) and agent.get("id") and agent["id"] not in WITHDRAWN_REGISTRY_IDS
    ]


def _load_cache(*, allow_stale: bool) -> list[dict[str, Any]] | None:
    """Load the on-disk registry cache."""
    global _cached_agents, _cache_time

    if not CACHE_FILE.exists():
        return None
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        agents = payload.get("agents", [])
        cached_at = _parse_time(str(payload.get("cached_at", "2000-01-01T00:00:00+00:00")))
        if not isinstance(agents, list):
            return None
        if not allow_stale and _now() - cached_at >= CACHE_TTL:
            return None
        agents = _published_registry_agents(agents)
        if agents:
            _cached_agents = agents
            _cache_time = cached_at
        return agents
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load ACP registry cache: %s", exc)
        return None


def _save_cache(agents: list[dict[str, Any]]) -> None:
    """Persist a successful registry response."""
    global _cached_agents, _cache_time, _cached_catalog

    cached_at = _now()
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(
            json.dumps(
                {"version": 1, "cached_at": cached_at.isoformat(), "agents": agents},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Failed to save ACP registry cache: %s", exc)
    _cached_agents = agents
    _cache_time = cached_at
    _cached_catalog = None


async def fetch_registry_from_cdn() -> list[dict[str, Any]] | None:
    """Fetch and validate the official registry index."""
    try:
        import httpx

        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            response = await client.get(REGISTRY_CDN_URL)
            response.raise_for_status()
            payload = response.json()
        agents = payload.get("agents", [])
        if not isinstance(agents, list) or not agents:
            logger.warning("ACP registry returned no agents")
            return None
        return _published_registry_agents(agents)
    except Exception as exc:
        logger.warning("Failed to refresh ACP registry: %s", exc)
        return None


def _bundled_fallback(*, include_user: bool = True) -> list[dict[str, Any]]:
    """Convert the bundled SuperQode catalog into registry-shaped records."""
    from superqode.agents.acp_registry import get_all_registry_agents

    records: list[dict[str, Any]] = []
    for metadata in get_all_registry_agents(include_user=include_user).values():
        records.append(
            {
                "id": metadata["short_name"],
                "name": metadata["name"],
                "description": metadata["description"],
                "website": metadata["url"],
                "authors": [metadata["author_name"]] if metadata["author_name"] else [],
                "source": "bundled",
                "_superqode": {
                    "identity": metadata["identity"],
                    "short_name": metadata["short_name"],
                    "repository": (metadata["url"] if "github.com" in metadata["url"] else ""),
                    "run_command": metadata["run_command"],
                    "installation_command": metadata["installation_command"],
                    "installation_instructions": metadata["installation_instructions"],
                    "tags": list(metadata.get("tags") or []),
                },
            }
        )
    return records


#: In-flight background refresh, so repeated reads start only one fetch.
_refresh_task: "asyncio.Task | None" = None


def _schedule_background_refresh() -> None:
    """Refresh the registry off the read path, at most one fetch at a time."""
    global _refresh_task

    if _refresh_task is not None and not _refresh_task.done():
        return

    async def refresh() -> None:
        try:
            agents = await fetch_registry_from_cdn()
            if agents:
                _save_cache(agents)
        except Exception as exc:  # noqa: BLE001 - a stale list still works
            logger.debug("Background ACP registry refresh failed: %s", exc)

    try:
        _refresh_task = asyncio.get_running_loop().create_task(refresh())
    except RuntimeError:
        # No running loop (sync CLI, tests): leave the cache as it is.
        _refresh_task = None


def get_cached_acp_registry_agents() -> list[dict[str, Any]]:
    """Return registry records immediately, scheduling refresh when stale.

    This synchronous read is for render and completion paths. It never waits
    for network I/O, but it still exposes the last successful official
    registry refresh instead of silently falling back to the bundled list.
    """
    if _cached_agents is not None and _cache_time is not None:
        if _now() - _cache_time < CACHE_TTL:
            return _cached_agents
    cached = _load_cache(allow_stale=False)
    if cached:
        return cached
    stale = _load_cache(allow_stale=True)
    _schedule_background_refresh()
    return stale or _bundled_fallback()


def get_cached_acp_catalog() -> list[dict[str, Any]]:
    """Return the merged official and bundled catalog for synchronous UI use.

    Official records contribute newly published agents and current metadata;
    bundled records retain SuperQode-only integrations. Short names provide a
    stable de-duplication key across both sources.
    """
    global _cached_catalog
    if _cached_catalog is not None:
        return _cached_catalog

    merged: dict[str, dict[str, Any]] = {}
    for record in [*get_cached_acp_registry_agents(), *_bundled_fallback()]:
        converted = convert_registry_agent(record)
        key = str(converted.get("short_name") or converted.get("identity") or "").casefold()
        if not key:
            continue
        existing = merged.get(key)
        if existing is None:
            merged[key] = converted
            continue
        # Official rows win the slot; bundled TOML still enriches tags and any
        # missing run command so Hub openness and local launchers stay honest.
        existing["tags"] = sorted(
            set(existing.get("tags") or []) | set(converted.get("tags") or [])
        )
        existing_command = ""
        run_command = existing.get("run_command")
        if isinstance(run_command, dict):
            existing_command = str(run_command.get("*") or "")
        bundled_command = ""
        converted_command = converted.get("run_command")
        if isinstance(converted_command, dict):
            bundled_command = str(converted_command.get("*") or "")
        if not existing_command and bundled_command:
            existing["run_command"] = converted["run_command"]
        existing_install = str(
            existing.get("actions", {}).get("*", {}).get("install", {}).get("command", "")
        )
        bundled_install = str(
            converted.get("actions", {}).get("*", {}).get("install", {}).get("command", "")
        )
        if not existing_install and bundled_install:
            existing["actions"] = converted["actions"]
        bundled_instructions = str(converted.get("installation_instructions") or "")
        if bundled_instructions:
            current_instructions = str(existing.get("installation_instructions") or "")
            existing["installation_instructions"] = (
                f"{current_instructions}\n\n{bundled_instructions}"
                if current_instructions and bundled_instructions not in current_instructions
                else current_instructions or bundled_instructions
            )
        if not existing.get("repository") and converted.get("repository"):
            existing["repository"] = converted["repository"]
    _cached_catalog = list(merged.values())
    return _cached_catalog


def get_bundled_acp_catalog() -> list[dict[str, Any]]:
    """Return the deterministic catalog shipped with this SuperQode release."""
    return [convert_registry_agent(record) for record in _bundled_fallback(include_user=False)]


async def get_acp_registry_agents(force_refresh: bool = False) -> list[dict[str, Any]]:
    """Return the official, cached, or bundled ACP catalog.

    Normal reads do not access the network. ``force_refresh=True`` fetches the
    official index, updates the cache, and falls back to a stale cache or the
    bundled catalog when the network is unavailable.
    """
    global _cached_agents, _cache_time

    if force_refresh:
        refreshed = await fetch_registry_from_cdn()
        if refreshed:
            _save_cache(refreshed)
            return refreshed
        stale = _load_cache(allow_stale=True)
        return stale or _bundled_fallback()

    return get_cached_acp_registry_agents()


async def get_agent_info(agent_id: str) -> dict[str, Any] | None:
    """Return one registry entry by id or stable SuperQode alias."""
    wanted = agent_id.casefold()
    for agent in await get_acp_registry_agents():
        registry_id = str(agent.get("id", ""))
        short_name = registry_short_name(registry_id)
        if wanted in {registry_id.casefold(), short_name.casefold()}:
            return agent
    return None


def clear_cache() -> None:
    """Clear the in-memory and on-disk registry cache."""
    global _cached_agents, _cache_time, _cached_catalog
    _cached_agents = None
    _cache_time = None
    _cached_catalog = None
    try:
        CACHE_FILE.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Failed to clear ACP registry cache: %s", exc)


def registry_short_name(registry_id: str) -> str:
    """Return the stable SuperQode command name for a registry id."""
    return REGISTRY_SHORT_NAMES.get(registry_id, registry_id)


def registry_catalog_tier(registry_id: str, short_name: str = "") -> str:
    """Classify an agent for the terminal picker."""
    candidates = {registry_id, short_name}
    if candidates & FEATURED_AGENT_IDS:
        return "featured"
    if candidates & ENTERPRISE_AGENT_IDS:
        return "enterprise"
    return "all"


def _package_without_version(package: str) -> str:
    if package.startswith("@"):
        version_separator = package.rfind("@")
        return package[:version_separator] if version_separator > package.find("/") else package
    return package.split("@", 1)[0]


def _distribution_commands(agent: dict[str, Any]) -> tuple[str, str]:
    """Return a runnable command and an optional install command."""
    registry_id = str(agent.get("id", ""))
    if registry_id in REGISTRY_RUN_COMMANDS:
        command = REGISTRY_RUN_COMMANDS[registry_id]
    else:
        command = ""

    distribution = agent.get("distribution", {})
    if not isinstance(distribution, dict):
        return command, ""

    npx = distribution.get("npx")
    if isinstance(npx, dict) and isinstance(npx.get("package"), str):
        package = npx["package"]
        args = [str(arg) for arg in npx.get("args", [])]
        launcher = shlex.join(["npx", "-y", package, *args])
        if command and "args" in npx:
            executable = shlex.split(command)[0]
            command = shlex.join([executable, *args])
            if registry_id == "github-copilot-cli" and "--stdio" not in args:
                command += " --stdio"
        return command or launcher, f"npm install -g {shlex.quote(package)}"

    uvx = distribution.get("uvx")
    if isinstance(uvx, dict) and isinstance(uvx.get("package"), str):
        package = uvx["package"]
        args = [str(arg) for arg in uvx.get("args", [])]
        launcher = shlex.join(["uvx", package, *args])
        if command and "args" in uvx:
            command = shlex.join([shlex.split(command)[0], *args])
        return command or launcher, f"uv tool install {shlex.quote(package)}"

    binary = _platform_binary(distribution)
    if command and "args" in binary:
        command = shlex.join([shlex.split(command)[0], *[str(a) for a in binary["args"]]])
    if not command and binary.get("cmd"):
        executable = str(binary["cmd"]).replace("\\", "/").rsplit("/", 1)[-1]
        command = shlex.join([executable, *[str(a) for a in binary.get("args", [])]])
    return command, ""


def _platform_binary(distribution: dict[str, Any]) -> dict[str, Any]:
    binaries = distribution.get("binary")
    if not isinstance(binaries, dict):
        return {}
    os_name = {"darwin": "darwin", "win32": "windows", "linux": "linux"}.get(
        sys.platform, sys.platform
    )
    arch = {"arm64": "aarch64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())
    selected = binaries.get(f"{os_name}-{arch}")
    return selected if isinstance(selected, dict) else {}


def convert_registry_agent(registry_agent: dict[str, Any]) -> dict[str, Any]:
    """Convert an upstream manifest to SuperQode's ``Agent`` mapping."""
    registry_id = str(registry_agent.get("id", "")).strip()
    bundled = registry_agent.get("_superqode", {})
    if not isinstance(bundled, dict):
        bundled = {}

    short_name = str(bundled.get("short_name") or registry_short_name(registry_id))
    identity = str(
        bundled.get("identity")
        or REGISTRY_IDENTITIES.get(registry_id)
        or f"{registry_id}.registry.agentclientprotocol.com"
    )
    command, install_command = _distribution_commands(registry_agent)
    distribution = registry_agent.get("distribution")
    distribution = distribution if isinstance(distribution, dict) else {}
    launcher = distribution.get("npx") or distribution.get("uvx") or _platform_binary(distribution)
    launcher = launcher if isinstance(launcher, dict) else {}
    default_env = launcher.get("env")
    default_env = default_env if isinstance(default_env, dict) else {}
    launch_env = {k: v for k, v in default_env.items() if isinstance(k, str) and isinstance(v, str)}
    command = str(bundled.get("run_command") or command)
    install_command = str(bundled.get("installation_command") or install_command)
    if registry_id == "antigravity-acp":
        # The registry's standalone archive uses a different launcher and auth store.
        command, install_command = "agy acp", ""
        distribution, launch_env = {}, {}
    tier = registry_catalog_tier(registry_id, short_name)
    source = str(registry_agent.get("source") or "official-registry")
    authors = registry_agent.get("authors", [])
    author_name = str(authors[0]) if isinstance(authors, list) and authors else ""
    url = str(
        registry_agent.get("website")
        or registry_agent.get("repository")
        or "https://agentclientprotocol.com/registry"
    )
    name = str(registry_agent.get("name") or short_name)
    description = str(registry_agent.get("description") or "ACP-compatible coding agent.")
    repository = str(registry_agent.get("repository") or bundled.get("repository") or "")
    instructions = str(bundled.get("installation_instructions") or "")
    if registry_id == "antigravity-acp":
        url = "https://antigravity.google/docs/cli/acp/"
        instructions = (
            "Install Antigravity CLI 1.5.1 or newer and sign in with `agy`. "
            "Run `agy update` if an older CLI is installed."
        )
    if not instructions:
        instructions = (
            f"See {url} for authentication and installation details. "
            "Run `superqode agents refresh` to update registry metadata."
        )
    if not install_command and distribution.get("binary"):
        binary = _platform_binary(distribution)
        instructions += (
            " This agent uses platform binaries. Install the archive for your OS/architecture "
            "from the vendor's download page, verify its published checksum, and add its "
            f"executable to PATH. Automatic archive installation is not available. See {url}."
        )
        if binary.get("archive"):
            instructions += f" Platform archive: {binary['archive']}."
            if binary.get("sha256"):
                instructions += f" SHA256: {binary['sha256']}."
        elif not command:
            instructions += " No distribution is published for this OS/architecture."
    if not command:
        instructions += " No compatible launch command is published; configure a local ACP agent before connecting."

    # Preserve openness-related tags from the live registry and bundled TOML
    # (for example ``open-source``) instead of replacing them with catalog tiers.
    source_tags: list[Any] = []
    for candidate in (registry_agent.get("tags"), bundled.get("tags")):
        if isinstance(candidate, (list, tuple)):
            source_tags.extend(candidate)
    tags = sorted(
        {
            str(tag).strip()
            for tag in ["official-acp", "registry", tier, *source_tags]
            if str(tag).strip()
        }
    )
    return {
        "identity": identity,
        "name": name,
        "short_name": short_name,
        "url": url,
        "protocol": "acp",
        "author_name": author_name,
        "author_url": url,
        "publisher_name": "Agent Client Protocol Registry",
        "publisher_url": "https://github.com/agentclientprotocol/registry",
        "repository": repository,
        "type": "coding",
        "description": description,
        "tags": tags,
        "recommended": tier == "featured",
        "catalog_tier": tier,
        "registry_id": registry_id,
        "registry_version": ""
        if registry_id == "antigravity-acp"
        else str(registry_agent.get("version") or ""),
        "registry_source": source,
        "launch_env": launch_env,
        "distribution": distribution,
        "registry_license": str(registry_agent.get("license") or ""),
        "registry_license_url": str(registry_agent.get("license_url") or ""),
        "help": f"# {name}\n\n{description}\n\n## Installation\n\n{instructions}",
        "installation_instructions": instructions,
        "run_command": {"*": command},
        "actions": {
            "*": {
                "install": {
                    "command": install_command,
                    "description": f"Install {name}",
                }
            }
        },
    }


def convert_to_agentdef(registry_agent: dict[str, Any]) -> dict[str, Any]:
    """Return the legacy ``AgentDef``-shaped mapping for older callers."""
    converted = convert_registry_agent(registry_agent)
    install = converted["actions"]["*"]["install"]["command"]
    return {
        "id": converted["short_name"],
        "name": converted["name"],
        "protocol": "acp",
        "status": "supported" if converted["run_command"]["*"] else "coming_soon",
        "description": converted["description"],
        "auth_info": "Authentication is managed by the ACP agent",
        "setup_command": install,
        "docs_url": converted["url"],
        "capabilities": ["ACP"],
        "connection_type": "stdio",
        "command": converted["run_command"]["*"],
        "source": converted["registry_source"],
        "catalog_tier": converted["catalog_tier"],
    }


__all__ = [
    "CACHE_FILE",
    "ENTERPRISE_AGENT_IDS",
    "FEATURED_AGENT_IDS",
    "REGISTRY_CDN_URL",
    "clear_cache",
    "convert_registry_agent",
    "convert_to_agentdef",
    "fetch_registry_from_cdn",
    "get_acp_registry_agents",
    "get_cached_acp_catalog",
    "get_cached_acp_registry_agents",
    "get_bundled_acp_catalog",
    "get_agent_info",
    "registry_catalog_tier",
    "registry_short_name",
]
