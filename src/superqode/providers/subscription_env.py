"""Keep subscription connections on the subscription, never on metered API keys.

A subscription connection requests the vendor account route; installation
and login alone do not verify its billing or quota. Most vendor CLIs and SDKs prefer an API key over their own OAuth login
when one happens to be exported, so an unrelated key left in a shell can
silently move the session onto per-token billing. That is never what a
subscription connection asked for: SuperQode has a separate, dedicated BYOK
path for API-key use.

So subscription routes launch their vendor process with those keys removed, and
always tell the user which ones were ignored. Nothing is dropped silently.
"""

from __future__ import annotations

import os
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from superqode.herdr import child_env

#: Vendor -> credential/provider overrides that can redirect inference or
#: replace the intended login. GitHub PATs are identity, not API billing. Keys are matched against a connection profile id, an
#: ACP agent short_name, or a runtime name, so callers can pass whichever they
#: have. Values are deliberately explicit rather than pattern-matched: removing
#: an unrelated variable would be its own bug.
VENDOR_API_KEY_ENVS: Dict[str, Tuple[str, ...]] = {
    "copilot": (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "COPILOT_PROVIDER_BASE_URL",
        "COPILOT_PROVIDER_TYPE",
        "COPILOT_PROVIDER_API_KEY",
        "COPILOT_PROVIDER_BEARER_TOKEN",
        "COPILOT_PROVIDER_API_KEY_COMMAND",
        "COPILOT_PROVIDERS_CONFIG",
        "COPILOT_OFFLINE",
    ),
    "claude": (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_CUSTOM_HEADERS",
        "ANTHROPIC_MODEL",
        "ANTHROPIC_DEFAULT_HAIKU_MODEL",
        "ANTHROPIC_DEFAULT_SONNET_MODEL",
        "ANTHROPIC_DEFAULT_OPUS_MODEL",
        "ANTHROPIC_SMALL_FAST_MODEL",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
        "CLAUDE_MODEL",
    ),
    "grok": (
        "GROK_CODE_XAI_API_KEY",
        "XAI_API_KEY",
        "GROK_BASE_URL",
        "XAI_BASE_URL",
        "GROK_MODEL",
        "XAI_MODEL",
    ),
    "cursor": ("CURSOR_API_KEY",),
    "devin": ("DEVIN_API_KEY",),
    "droid": ("FACTORY_API_KEY",),
    "amp": ("AMP_API_KEY",),
    "kiro": ("KIRO_API_KEY", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
    # GLM's ACP adapter uses a coding-plan key, not OAuth. Removing that key
    # makes the advertised subscription route impossible to authenticate.
    "glm": (),
    "qwen": (
        "DASHSCOPE_API_KEY",
        "DASHSCOPE_BASE_URL",
        "DASHSCOPE_MODEL",
        "QWEN_API_KEY",
        "QWEN_BASE_URL",
        "QWEN_MODEL",
        "QWEN_OAUTH_HOST",
        "QWENCLOUD_API_KEY",
        "QWENCLOUD_TOKEN_PLAN_API_KEY",
        "QWENCLOUD_CODING_PLAN_API_KEY",
        "BAILIAN_API_KEY",
        "BAILIAN_TOKEN_PLAN_API_KEY",
        "BAILIAN_CODING_PLAN_API_KEY",
    ),
    "kimi": (
        "MOONSHOT_API_KEY",
        "MOONSHOT_BASE_URL",
        "MOONSHOT_MODEL",
        "KIMI_API_KEY",
        "KIMI_MODEL_API_KEY",
        "KIMI_MODEL_NAME",
        "KIMI_MODEL_BASE_URL",
        "KIMI_CODE_BASE_URL",
        "KIMI_CODE_OAUTH_HOST",
        "KIMI_OAUTH_HOST",
        "KIMI_CODE_MODEL",
    ),
    "codex": (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "OPENAI_BASE_URL",
        "CODEX_BASE_URL",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT",
        "OPENAI_MODEL",
        "CODEX_MODEL",
    ),
    "antigravity": (
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_GEMINI_BASE_URL",
        "GEMINI_BASE_URL",
        "GEMINI_MODEL",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
    ),
    "gemini": (
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_GEMINI_BASE_URL",
        "GEMINI_BASE_URL",
        "GEMINI_MODEL",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
    ),
    # Muse Code documents this precedence explicitly: META_API_KEY wins over a
    # stored `muse login` session. META_MODEL_API_KEY is the BYOK provider key
    # and Muse never reads it, so it is deliberately not listed here.
    "muse": ("META_API_KEY",),
    "junie": ("JETBRAINS_API_KEY",),
    # OIDC is Vercel team identity, not a leftover metered key. Strip only
    # the Gateway API key so a subscription connect stays on `fx login`.
    "fx": ("AI_GATEWAY_API_KEY",),
}

#: Profile ids and runtime names that mean the same vendor as a dict key above.
_VENDOR_ALIASES: Dict[str, str] = {
    "copilot-sdk": "copilot",
    "copilot-cli": "copilot",
    "copilot-acp": "copilot",
    "claude-code": "claude",
    "claude-cli": "claude",
    "codex-cli": "codex",
    "codex-sdk": "codex",
    "antigravity-cli": "antigravity",
    "antigravity-acp": "antigravity",
    "antigravity-sdk": "antigravity",
    "grok-cli": "grok",
    "glm-cli": "glm",
    "qwen-code": "qwen",
    "kimi-code": "kimi",
    "gemini-cli": "gemini",
    "muse-code": "muse",
    "muse-cli": "muse",
    "junie-key": "junie",
    "fx-key": "fx",
}

#: Variables a user sets to deliberately opt a subscription route into an
#: explicit token. These are honoured rather than stripped.
EXPLICIT_OPT_IN_ENVS: Tuple[str, ...] = ("COPILOT_GITHUB_TOKEN",)


def resolve_vendor(name: str) -> Optional[str]:
    """Normalize a profile id, agent short_name, or runtime name to a vendor."""
    key = (name or "").strip().lower()
    if not key:
        return None
    key = _VENDOR_ALIASES.get(key, key)
    return key if key in VENDOR_API_KEY_ENVS else None


def diverting_api_keys(vendor: str, env: Optional[Mapping[str, str]] = None) -> List[str]:
    """API-key variables currently set that would bill this vendor per token.

    Returns the variable names only. Values are never read, logged, or copied.
    """
    resolved = resolve_vendor(vendor)
    if resolved is None:
        return []
    source = os.environ if env is None else env
    names = VENDOR_API_KEY_ENVS[resolved]
    if resolved == "copilot" and any(source.get(name) for name in EXPLICIT_OPT_IN_ENVS):
        # The user explicitly supplied a token for this route; respect it.
        # An explicit GitHub identity never opts into model-provider billing.
        names = tuple(name for name in names if name not in {"GH_TOKEN", "GITHUB_TOKEN"})
    return [name for name in names if source.get(name)]


def subscription_child_env(
    vendor: str, env: Optional[Mapping[str, str]] = None
) -> Tuple[Dict[str, str], List[str]]:
    """Environment for a subscription process, plus the keys that were removed.

    The returned list is what the caller must show the user. An empty list
    means nothing was changed.
    """
    source = dict(os.environ if env is None else env)
    stripped = diverting_api_keys(vendor, source)
    for name in stripped:
        source.pop(name, None)
    return child_env(source), stripped


_VENDOR_KEY_AFTER_AUTH = frozenset({"vendor-key-acp", "vendor-key-cli"})


def _vendor_key_entry(vendor: str):
    """The drawn dedicated key row for this vendor, Open or Closed."""
    from superqode.providers.harness_catalog import HARNESS_CATALOG

    key = resolve_vendor(vendor)
    if key is None:
        return None
    for entry in HARNESS_CATALOG:
        if not entry.list_visible:
            continue
        if (entry.acp_agent or "").lower() != key:
            continue
        if any(spec.after_auth in _VENDOR_KEY_AFTER_AUTH for spec in entry.auth):
            return entry
    return None


def vendor_key_profile_id(vendor: str) -> Optional[str]:
    """Profile id for this vendor's dedicated key path, if one is drawn."""
    entry = _vendor_key_entry(vendor)
    return None if entry is None else entry.id


def closed_key_profile_id(vendor: str) -> Optional[str]:
    """Profile id for this vendor's Closed key path, if one is drawn."""
    entry = _vendor_key_entry(vendor)
    if entry is None or entry.openness != "closed":
        return None
    return entry.id


def subscription_notice(
    vendor_label: str,
    stripped: Iterable[str],
    *,
    vendor: str = "",
) -> List[str]:
    """User-facing lines explaining which keys were ignored, and why.

    Returns an empty list when nothing was stripped, so callers can simply
    extend their output with the result.
    """
    names = [str(name) for name in stripped]
    if not names:
        return []
    joined = ", ".join(names)
    if "GOOGLE_GENAI_USE_VERTEXAI" in names:
        return [
            f"{joined} are set in this environment.",
            f"This is a subscription connection, so these API credentials and billing "
            f"overrides are ignored and {vendor_label} uses your Google sign-in instead.",
            "Use :connect acp gemini to use Gemini CLI with API-key or Vertex AI authentication.",
        ]
    if resolve_vendor(vendor) == "copilot" or any(
        name.startswith("COPILOT_PROVIDER") for name in names
    ):
        return [
            f"Ignored account/provider overrides: {joined}.",
            f"{vendor_label} will use its Copilot account route. GitHub identity does not verify included quota or billing.",
            "Use :connect byok for API billing.",
        ]
    plural = "keys are" if len(names) > 1 else "key is"
    entry = _vendor_key_entry(vendor) if vendor else None
    if entry is not None:
        menu = "Closed harnesses" if entry.openness == "closed" else "Open harnesses"
        spend_hint = f"Use :connect {entry.id} ({menu}) if you want to spend that API key instead."
    else:
        spend_hint = "Use :connect byok if you want to spend that API key instead."
    return [
        f"{joined} {'are' if len(names) > 1 else 'is'} set in this environment.",
        f"This is a subscription connection, so the API {plural} ignored and "
        f"{vendor_label} uses your subscription login instead.",
        spend_hint,
    ]
