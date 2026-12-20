"""
Provider Registry for SuperQode BYOK (Bring Your Own Key) mode.

This module defines all supported LLM providers with their configuration,
environment variables, and metadata. Providers are organized into tiers
and categories for easy discovery.

SECURITY PRINCIPLE: SuperQode NEVER stores API keys.
All keys are read from user's environment variables at runtime.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from .model_studio import TOKEN_PLAN_BASE, WORKSPACE_URL_HINT
from .models import (
    LATEST_GOOGLE_FLASH_MODEL,
    LATEST_GOOGLE_MODEL_IDS,
    LATEST_GOOGLE_PRO_MODEL,
)


class ProviderTier(Enum):
    """Provider support tier."""

    TIER1 = 1  # First-class: Tested, documented, recommended
    TIER2 = 2  # Supported: Works via LiteLLM, basic docs
    FREE = 3  # Free tier providers (deprecated - use free_models instead)
    LOCAL = 4  # Local / self-hosted: needs URL only


class ProviderCategory(Enum):
    """Provider category for organization."""

    US_LABS = "US Labs"
    CHINA_LABS = "China Labs"
    OTHER_LABS = "Other Labs"
    MODEL_HOSTS = "Model Hosts"
    LOCAL = "Local / Self-Hosted"


@dataclass
class ProviderDef:
    """Definition of an LLM provider."""

    id: str
    name: str
    tier: ProviderTier
    category: ProviderCategory
    env_vars: List[str]
    litellm_prefix: str
    docs_url: str
    example_models: List[str] = field(default_factory=list)
    optional_env: List[str] = field(default_factory=list)
    base_url_env: Optional[str] = None
    default_base_url: Optional[str] = None
    notes: Optional[str] = None
    free_models: List[str] = field(default_factory=list)
    # Optional hint for how this provider is deployed (for LOCAL providers that also have cloud)
    # Values: "local", "cloud", or None
    deployment_mode: Optional[str] = None
    # True when this def was synthesized from models.dev metadata rather than
    # being a curated, first-class entry. Dynamic providers route as
    # OpenAI-compatible (base_url + api_key passed explicitly). Curated
    # entries may also set this to opt into the same per-request routing.
    dynamic: bool = False
    # Static HTTP headers required by the provider's endpoint. Placeholders
    # replaced per request: "{model}" → model id, "{cli_version}" → installed
    # Grok CLI version (for grok-cli / subscription proxy).
    extra_headers: Dict[str, str] = field(default_factory=dict)
    # True when this id exists so `auth login` / auth.json can store a vendor
    # harness key. Hidden from `:connect byok` — SuperQode does not run the loop.
    harness_only: bool = False
    # Billing is a property of the credential/endpoint, not the menu used to
    # reach it. Plan credentials never fall back to a general API key.
    auth_mode: str = "byok"
    credential_prefix: str = ""


# =============================================================================
# PROVIDER REGISTRY
# =============================================================================

PROVIDERS: Dict[str, ProviderDef] = {
    "minimax-token-plan": ProviderDef(
        id="minimax-token-plan",
        name="MiniMax Token Plan",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["MINIMAX_TOKEN_PLAN_API_KEY"],
        litellm_prefix="openai/",
        docs_url="https://platform.minimax.io/subscribe/token-plan",
        default_base_url="https://api.minimax.io/v1",
        example_models=["MiniMax-M3.1-Flash-Preview", "MiniMax-M3", "MiniMax-M2.7"],
        dynamic=True,
        auth_mode="subscription",
        credential_prefix="sk-cp",
        notes="Use your Token Plan subscription key. General MINIMAX_API_KEY is not used.",
    ),
    # =========================================================================
    # 🇺🇸 US LABS - Tier 1
    # =========================================================================
    "anthropic": ProviderDef(
        id="anthropic",
        name="Anthropic",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["ANTHROPIC_API_KEY"],
        litellm_prefix="anthropic/",
        docs_url="https://console.anthropic.com/",
        example_models=[
            "claude-opus-4-8",
            "claude-opus-4-7",
            "claude-sonnet-4-6",
            "claude-opus-4-5",
            "claude-haiku-4-5",
            "claude-opus-4-6",
            "claude-sonnet-4-20250514",
            "claude-opus-4-20250514",
            "claude-haiku-4-20250514",
        ],
        notes="Best for coding tasks. Supports extended thinking.",
    ),
    "openai": ProviderDef(
        id="openai",
        name="OpenAI",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["OPENAI_API_KEY"],
        litellm_prefix="",
        base_url_env="OPENAI_API_BASE",
        docs_url="https://platform.openai.com/",
        example_models=[
            "gpt-5.4",
            "gpt-5.4-pro",
            "gpt-5.3-codex",
            "gpt-5.2",
            "gpt-5.2-pro",
            "gpt-5.2-codex",
            "gpt-5.1",
            "gpt-5.1-codex",
            "gpt-5.1-codex-mini",
            "gpt-4o-2024-11-20",
            "gpt-4o",
            "gpt-4o-mini",
            "o1",
            "o1-mini",
        ],
        notes="Most popular. GPT-5.4 is the latest flagship, GPT-5.4 Pro is the highest-reasoning tier, and o1 remains useful for dedicated reasoning tasks.",
    ),
    "google": ProviderDef(
        id="google",
        name="Google AI Studio (Gemini)",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["GOOGLE_API_KEY", "GEMINI_API_KEY"],
        litellm_prefix="gemini/",
        docs_url="https://aistudio.google.com/",
        example_models=list(LATEST_GOOGLE_MODEL_IDS),
        notes="Current Gemini coding/chat models via Google AI Studio, newest first. Free key at aistudio.google.com.",
    ),
    "amazon": ProviderDef(
        id="amazon",
        name="Amazon",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["AWS_BEARER_TOKEN_BEDROCK"],
        optional_env=["AWS_REGION"],
        litellm_prefix="openai/",
        base_url_env="AMAZON_BASE_URL",
        default_base_url="https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
        docs_url="https://www.aboutamazon.com/amazon-ergo",
        example_models=[
            "global.amazon.ergo-1.0",
            "us.amazon.ergo-1.0",
            "amazon.ergo-1.0",
            "amazon.nova-premier-v1:0",
            "amazon.nova-pro-v1:0",
            "amazon.nova-2-lite-v1:0",
        ],
        notes=(
            "Amazon Frontier Model Research via Amazon Bedrock's OpenAI-compatible API key "
            "(generate a Bedrock API key in AWS Console -> Amazon Bedrock -> API keys; env AWS_BEARER_TOKEN_BEDROCK). "
            "Use global.amazon.ergo-1.0 or us.amazon.ergo-1.0 (1M context, 400+ tok/s on Trainium3, zero data retention)."
        ),
        dynamic=True,
    ),
    "meta": ProviderDef(
        # Curated so Meta lists under US Labs instead of the synthesized
        # models.dev tail (which defaults to Model Hosts / Tier 2). Routing is
        # identical to the synthesized def: OpenAI-compatible per-request.
        id="meta",
        name="Meta",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["META_MODEL_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="META_BASE_URL",
        default_base_url="https://api.meta.ai/v1",
        docs_url="https://dev.meta.ai/docs",
        example_models=[
            "muse-spark-1.1",
        ],
        notes="Meta's first-party model API (OpenAI-compatible). Model list follows models.dev.",
        dynamic=True,  # per-request api_base/api_key routing, no env mutation
    ),
    "xai": ProviderDef(
        id="xai",
        name="xAI (Grok)",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["XAI_API_KEY"],
        litellm_prefix="xai/",
        base_url_env="XAI_API_BASE",
        default_base_url="https://api.x.ai/v1",
        docs_url="https://docs.x.ai/developers/quickstart",
        example_models=[
            "grok-4.5",
            "grok-4.3",
            "grok-build-0.1",
        ],
        notes="Grok 4.5 is available with an xAI API key. Use the Grok subscription profile for CLI-managed X/SuperGrok access.",
    ),
    "nvidia": ProviderDef(
        id="nvidia",
        name="NVIDIA API Catalog",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["NVIDIA_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="NVIDIA_BASE_URL",
        default_base_url="https://integrate.api.nvidia.com/v1",
        docs_url="https://docs.api.nvidia.com/nim/",
        example_models=[
            "nvidia/nemotron-3-super-120b-a12b",
            "nvidia/nemotron-3-ultra-550b-a55b",
            "qwen/qwen3-coder-480b-a35b-instruct",
            "deepseek-ai/deepseek-v4-pro",
            "z-ai/glm-5.2",
        ],
        notes=(
            "NVIDIA-hosted NIM API Catalog using its OpenAI-compatible endpoint. "
            "The live model list follows models.dev."
        ),
        dynamic=True,
    ),
    "factory": ProviderDef(
        # Credential slot for Factory Droid's FACTORY_API_KEY (`:connect droid-key`).
        # SuperQode does not run Factory's loop; excluded from the BYOK picker.
        id="factory",
        name="Factory",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.US_LABS,
        env_vars=["FACTORY_API_KEY"],
        litellm_prefix="",
        docs_url="https://factory.ai/product/cli",
        notes="Factory Droid API key. Use :connect droid-key, not :connect byok.",
        harness_only=True,
    ),
    "poolside": ProviderDef(
        id="poolside",
        name="Poolside",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=["POOLSIDE_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="POOLSIDE_BASE_URL",
        default_base_url="https://inference.poolside.ai/v1",
        docs_url="https://platform.poolside.ai",
        example_models=[
            "poolside/laguna-m.1",
            "poolside/laguna-s-2.1",
            "poolside/laguna-xs-2.1",
        ],
        notes=(
            "Poolside's first-party OpenAI-compatible inference API. "
            "The live Laguna model list follows models.dev."
        ),
        dynamic=True,
    ),
    "grok-cli": ProviderDef(
        # Direct-API reuse of the official Grok CLI's subscription login
        # (`:grok api`). The token is imported into SuperQode's local auth
        # store; requests hit the CLI chat proxy documented by xAI with the
        # headers it requires. No env key involved.
        id="grok-cli",
        auth_mode="subscription",
        name="Grok CLI Subscription",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.US_LABS,
        env_vars=[],
        litellm_prefix="openai/",
        # Same override env var the official CLI uses for enterprise proxies.
        base_url_env="GROK_CLI_CHAT_PROXY_BASE_URL",
        default_base_url="https://cli-chat-proxy.grok.com/v1",
        docs_url="https://x.ai/cli",
        example_models=[
            "grok-4.7",
            "grok-4.7-build-fast",
            "grok-4.6",
            "grok-4.5",
        ],
        notes=(
            "SuperQode harness on a `grok login` session via :grok api "
            "(provider grok-cli). The installed CLI is :connect grok-cli. "
            "Interactive Grok Build is :connect grok (ACP). "
            "Headless vendor loop is :runtime grok-cli."
        ),
        dynamic=True,  # per-request api_base/api_key routing, no env mutation
        extra_headers={
            "X-XAI-Token-Auth": "xai-grok-cli",
            "x-grok-model-override": "{model}",
            # Proxy returns HTTP 426 when this is missing (version shown as "none").
            "x-grok-client-version": "{cli_version}",
        },
    ),
    "doubleword": ProviderDef(
        id="doubleword",
        name="Doubleword",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["DOUBLEWORD_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="DOUBLEWORD_BASE_URL",
        default_base_url="https://api.doubleword.ai/v1",
        docs_url="https://docs.doubleword.ai/inference-api/models",
        example_models=[
            "moonshotai/Kimi-K3.1-Pro",
            "zai-org/GLM-5.3",
            "zai-org/GLM-5.3-Flash",
            "deepseek-ai/DeepSeek-V4.1-Flash",
            "deepseek-ai/DeepSeek-V4.1-Flash-1017",
            "deepseek-ai/DeepSeek-V4-Pro-0813",
            "deepseek-ai/DeepSeek-V4-Flash-0731",
            "meta/muse-spark-open",
            "meta-models/Muse-Glimmer-30B",
            "Qwen/Qwen3.8-27B-FP8",
            "Qwen/Qwen3.6-35B-A3B-FP8",
            "Qwen/Qwen3.5-35B-A3B-FP8-dottxt",
            "Qwen/Qwen3-VL-235B-A22B-Instruct-FP8",
            "moonshotai/kimi-k3",
            "zai-org/GLM-5.2-FP8",
            "nvidia/NVIDIA-Nemotron-3-Ultra-550B-A55B-NVFP4",
            "google/gemma-4-31B-it",
            "lightonai/LightOnOCR-2-1B-bbox-soup",
            "Qwen/Qwen3-Embedding-8B",
        ],
        notes=(
            "UK Sovereign AI inference provider ('His Majesty's Token Service') built for high-throughput "
            "agentic workloads on British infrastructure. OpenAI-compatible at api.doubleword.ai/v1."
        ),
        dynamic=True,
    ),
    "mistral": ProviderDef(
        id="mistral",
        name="Mistral AI",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.OTHER_LABS,
        env_vars=["MISTRAL_API_KEY"],
        litellm_prefix="mistral/",
        docs_url="https://console.mistral.ai/",
        example_models=[
            "mistral-large-2411",
            "mistral-medium-2505",
            "mistral-nemo",
            "codestral-latest",
            "mistral-small-latest",
        ],
        notes="Codestral is excellent for code generation.",
    ),
    "deepseek": ProviderDef(
        id="deepseek",
        name="DeepSeek",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["DEEPSEEK_API_KEY"],
        litellm_prefix="deepseek/",
        docs_url="https://platform.deepseek.com/",
        example_models=[
            "deepseek-chat",
            "deepseek-reasoner",
        ],
        notes="First-party DeepSeek API model aliases for chat and reasoning. Hugging Face repository names are not API model IDs. Check the provider documentation for current model availability and pricing.",
    ),
    # =========================================================================
    # 🇨🇳 CHINA LABS - Tier 1
    # =========================================================================
    "zai": ProviderDef(
        id="zai",
        name="Z.AI (GLM)",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["ZAI_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="ZAI_API_BASE",
        default_base_url="https://api.z.ai/api/paas/v4",
        docs_url="https://docs.z.ai/guides/overview/quick-start",
        example_models=[
            "glm-5.3",
            "glm-5.3-flash",
            "glm-5.2",
            "glm-5.1",
            "glm-5-turbo",
            "glm-5",
            "glm-4.7",
            "glm-4.7-flashx",
            "glm-4.7-flash",
        ],
        notes=(
            "First-party Z.AI general API (OpenAI-compatible, api.z.ai or open.bigmodel.cn) with "
            "GLM-5.3 preserved thinking and tool streaming. Intentionally does not route to "
            "restricted GLM Coding Plan endpoints without Z.AI approval."
        ),
        dynamic=True,
    ),
    "zhipu": ProviderDef(
        id="zhipu",
        name="Z.AI / Zhipu AI (GLM)",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["ZHIPU_API_KEY", "ZHIPUAI_API_KEY", "GLM_API_KEY"],
        litellm_prefix="zhipuai/",
        docs_url="https://open.bigmodel.cn/",
        example_models=[
            "glm-4-plus",
            "glm-4",
            "glm-4-air",
            "glm-4-flash",
            "codegeex-4",
        ],
        notes="GLM-4 series. CodeGeeX for coding.",
    ),
    "qwen-cn": ProviderDef(
        id="qwen-cn",
        name="Qwen · China API",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["QWEN_CN_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="QWEN_CN_API_BASE",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        docs_url="https://www.alibabacloud.com/help/en/model-studio/get-api-key",
        example_models=["qwen4-max", "qwen3-coder-plus", "qwen-plus"],
        dynamic=True,
        notes="Metered Model Studio API for the China region, including qwen4-max. Use a key issued for this region. Coding Plan and Token Plan keys use separate endpoints. No model request is sent when saving a key. "
        + WORKSPACE_URL_HINT,
    ),
    "qwen-intl": ProviderDef(
        id="qwen-intl",
        name="Qwen · Model Studio",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["QWEN_INTL_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="QWEN_INTL_API_BASE",
        default_base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        docs_url="https://www.alibabacloud.com/help/en/model-studio/get-api-key",
        example_models=[
            "qwen4-max",
            "qwen3.8-flash",
            "qwen3.7-plus",
            "glm-5.3",
            "deepseek-v4.1-flash",
            "qwen3-coder-plus",
            "qwen-plus",
        ],
        dynamic=True,
        notes="Metered Model Studio API, including qwen4-max. Paste the OpenAI-compatible URL for the region you chose in the console. Coding Plan and Token Plan keys use separate endpoints. "
        + WORKSPACE_URL_HINT,
    ),
    "alibaba-token-plan": ProviderDef(
        id="alibaba-token-plan",
        name="Alibaba Token Plan",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["ALIBABA_TOKEN_PLAN_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="ALIBABA_TOKEN_PLAN_API_BASE",
        docs_url="https://modelstudio.console.alibabacloud.com/ap-southeast-1/subscription/token-plan/personal",
        default_base_url=TOKEN_PLAN_BASE,
        example_models=[
            "qwen4-max",
            "qwen3.8-flash",
            "qwen3.8-max",
            "qwen3.7-plus",
            "glm-5.3",
            "deepseek-v4.1-flash",
        ],
        dynamic=True,
        auth_mode="subscription",
        credential_prefix="sk-sp-",
        notes="Interactive Token Plan only. Not pay-as-you-go. Coding Plan is a different host and does not include qwen4-max.",
    ),
    "alibaba": ProviderDef(
        id="alibaba",
        name="Alibaba (Qwen/DashScope)",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["DASHSCOPE_API_KEY", "QWEN_API_KEY"],
        litellm_prefix="dashscope/",
        docs_url="https://dashscope.aliyun.com/",
        example_models=[
            "qwen-max",
            "qwen-plus",
            "qwen-turbo",
            "qwen2.5-coder-32b-instruct",
            "qwen2.5-72b-instruct",
        ],
        notes="Older DashScope API for earlier Qwen ids. Qwen4-Max uses the Model Studio URL you paste. Coding Plan and Token Plan keys belong on their own endpoints.",
    ),
    "minimax": ProviderDef(
        id="minimax",
        name="MiniMax",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["MINIMAX_API_KEY"],
        optional_env=["MINIMAX_GROUP_ID"],
        litellm_prefix="minimax/",
        docs_url="https://api.minimax.chat/",
        example_models=[
            "abab6.5s-chat",
            "abab6.5-chat",
            "abab5.5-chat",
        ],
        notes="Good multilingual support.",
    ),
    "moonshot": ProviderDef(
        id="moonshot",
        name="Moonshot AI (Kimi)",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["MOONSHOT_API_KEY", "KIMI_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="MOONSHOT_API_BASE",
        default_base_url="https://api.moonshot.ai/v1",
        docs_url="https://platform.kimi.ai/docs/guide/kimi-k3-quickstart",
        example_models=[
            "kimi-k3",
            "kimi-k2.7-code-highspeed",
            "kimi-k2.7-code",
            "kimi-k2.6",
        ],
        notes="Kimi K3 via Moonshot's first-party OpenAI-compatible global API. 1M context, native tools and vision, always-on max reasoning.",
        dynamic=True,
    ),
    "siliconflow": ProviderDef(
        id="siliconflow",
        name="Silicon Flow",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["SILICONFLOW_API_KEY", "SILICON_API_KEY"],
        litellm_prefix="siliconflow/",
        docs_url="https://siliconflow.cn/",
        example_models=[
            "moonshotai/Kimi-K3",
            "deepseek-ai/DeepSeek-V3",
            "Qwen/Qwen2.5-72B-Instruct",
            "meta-llama/Llama-3.3-70B-Instruct",
        ],
        notes="Chinese model aggregator. Good pricing. Serves Kimi K3 open weights.",
    ),
    "baseten": ProviderDef(
        id="baseten",
        name="Baseten",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["BASETEN_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="BASETEN_BASE_URL",
        default_base_url="https://inference.baseten.co/v1",
        docs_url="https://docs.baseten.co/development/model-apis/overview",
        example_models=[
            # Baseten spells the publisher with a hyphen, unlike every other
            # host of the same weights.
            "moonshot-ai/Kimi-K3",
        ],
        notes=(
            "OpenAI-compatible Model APIs and dedicated inference. Day-0 host for "
            "Kimi K3 open weights: 1M context with native vision."
        ),
        dynamic=True,
    ),
    "modal": ProviderDef(
        id="modal",
        name="Modal",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["MODAL_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="MODAL_BASE_URL",
        docs_url="https://modal.com/docs/examples/vllm_inference",
        notes=(
            "Serverless GPU platform. Unlike a shared inference API, you deploy the "
            "model and get your own endpoint, so set MODAL_BASE_URL to the URL your "
            "deployment exposes. Day-0 recipes exist for Kimi K3."
        ),
        dynamic=True,
    ),
    "baidu": ProviderDef(
        id="baidu",
        name="Baidu (ERNIE)",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["QIANFAN_API_KEY"],
        optional_env=["QIANFAN_SECRET_KEY"],
        litellm_prefix="qianfan/",
        docs_url="https://cloud.baidu.com/product/wenxinworkshop",
        example_models=[
            "ernie-4.0-8k",
            "ernie-3.5-8k",
            "ernie-speed-8k",
        ],
        notes="ERNIE series from Baidu.",
    ),
    "doubao": ProviderDef(
        id="doubao",
        name="ByteDance (Doubao)",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.CHINA_LABS,
        env_vars=["DOUBAO_API_KEY", "VOLCENGINE_API_KEY"],
        litellm_prefix="volcengine/",
        docs_url="https://www.volcengine.com/product/doubao",
        example_models=[
            "doubao-pro-32k",
            "doubao-lite-32k",
        ],
        notes="ByteDance's LLM offering.",
    ),
    # =========================================================================
    # 🌐 MODEL HOSTS / AGGREGATORS - Tier 1
    # =========================================================================
    "openrouter": ProviderDef(
        id="openrouter",
        name="OpenRouter",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["OPENROUTER_API_KEY"],
        litellm_prefix="openrouter/",
        base_url_env="OPENROUTER_API_BASE",
        default_base_url="https://openrouter.ai/api/v1",
        docs_url="https://openrouter.ai/",
        example_models=[
            "amazon/ergo-1.0",
            "prime-intellect/intellect-4:free",
            "prime-intellect/intellect-4",
            "moonshotai/kimi-k3",
            "anthropic/claude-sonnet-4",
            "openai/gpt-4o",
            f"google/{LATEST_GOOGLE_FLASH_MODEL}",
            "meta-llama/llama-3.3-70b-instruct",
        ],
        notes="Access 200+ models. Single API key. Auto-fallback.",
    ),
    "together": ProviderDef(
        id="together",
        name="Together AI",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["TOGETHER_API_KEY", "TOGETHERAI_API_KEY"],
        litellm_prefix="together_ai/",
        docs_url="https://api.together.xyz/",
        example_models=[
            "moonshotai/Kimi-K3",
            "meta-llama/Llama-3.3-70B-Instruct-Turbo",
            "Qwen/Qwen2.5-Coder-32B-Instruct",
            "deepseek-ai/DeepSeek-R1",
            "mistralai/Mixtral-8x22B-Instruct-v0.1",
        ],
        notes="Fast inference. Good for open-source models.",
    ),
    "groq": ProviderDef(
        id="groq",
        name="Groq",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["GROQ_API_KEY"],
        litellm_prefix="groq/",
        docs_url="https://console.groq.com/",
        example_models=[
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
            "mixtral-8x7b-32768",
            "gemma2-9b-it",
        ],
        free_models=[
            "llama-3.1-8b-instant",
            "mixtral-8x7b-32768",
            "gemma2-9b-it",
        ],
        notes="Fastest inference. LPU hardware. Free tier available.",
    ),
    "fireworks": ProviderDef(
        id="fireworks",
        name="Fireworks AI",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["FIREWORKS_API_KEY"],
        litellm_prefix="fireworks_ai/",
        docs_url="https://fireworks.ai/",
        example_models=[
            "accounts/fireworks/models/kimi-k3",
            "accounts/fireworks/models/llama-v3p3-70b-instruct",
            "accounts/fireworks/models/qwen2p5-coder-32b-instruct",
            "accounts/fireworks/models/deepseek-r1",
        ],
        notes="Fast inference. Good function calling support.",
    ),
    "huggingface": ProviderDef(
        id="huggingface",
        name="Hugging Face",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["HUGGINGFACE_API_KEY", "HF_TOKEN"],
        litellm_prefix="huggingface/",
        docs_url="https://huggingface.co/inference-api",
        example_models=[
            "Amazon-FMR/Ergo",
            "zai-org/GLM-5.2:fireworks-ai",
            "zai-org/GLM-5.2:together",
            "zai-org/GLM-5.2:novita",
            "zai-org/GLM-5.2:zai-org",
            "zai-org/GLM-5.2:deepinfra",
            "meta-llama/Llama-3.3-70B-Instruct",
            "Qwen/Qwen2.5-72B-Instruct",
            "mistralai/Mistral-7B-Instruct-v0.3",
        ],
        notes="Inference Providers via the HF router. Supports provider suffixes like :fireworks-ai.",
    ),
    "cerebras": ProviderDef(
        id="cerebras",
        name="Cerebras",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["CEREBRAS_API_KEY"],
        litellm_prefix="cerebras/",
        docs_url="https://cloud.cerebras.ai/",
        example_models=[
            "llama3.1-8b",
            "llama3.1-70b",
        ],
        notes="Wafer-scale inference. Very fast.",
    ),
    "perplexity": ProviderDef(
        id="perplexity",
        name="Perplexity",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["PERPLEXITY_API_KEY"],
        litellm_prefix="perplexity/",
        docs_url="https://docs.perplexity.ai/",
        example_models=[
            "sonar-pro",
            "sonar",
            "sonar-reasoning",
        ],
        notes="Built-in web search. Good for research tasks.",
    ),
    "cohere": ProviderDef(
        id="cohere",
        name="Cohere",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["COHERE_API_KEY"],
        litellm_prefix="cohere/",
        docs_url="https://dashboard.cohere.com/",
        example_models=[
            "command-r-plus",
            "command-r",
            "command",
        ],
        notes="Good for RAG and enterprise use cases.",
    ),
    # =========================================================================
    # 🆓 FREE TIER PROVIDERS (by pricing) - Tier 1
    # =========================================================================
    "opencode": ProviderDef(
        id="opencode",
        name="OpenCode Zen",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["OPENCODE_API_KEY"],
        litellm_prefix="openai/",
        base_url_env="OPENCODE_BASE_URL",
        default_base_url="https://api.opencode.ai/v1",
        docs_url="https://opencode.ai/docs/providers/opencode-zen",
        example_models=[],
        free_models=[],
        notes="OpenCode model catalog is discovered dynamically via `opencode models --verbose`.",
    ),
    "github-copilot": ProviderDef(
        id="github-copilot",
        name="GitHub Copilot",
        tier=ProviderTier.TIER1,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["GITHUB_TOKEN"],
        litellm_prefix="github/",
        docs_url="https://github.com/features/copilot",
        example_models=[
            "gpt-4o",
            "claude-3.5-sonnet",
            "o1-mini",
            "o1-preview",
        ],
        notes="Requires GitHub Pro/Enterprise subscription. OAuth flow required.",
    ),
    # =========================================================================
    # ☁️ CLOUD PLATFORMS / MODEL HOSTS - Tier 2
    # =========================================================================
    "amazon-bedrock": ProviderDef(
        id="amazon-bedrock",
        name="Amazon Bedrock",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.US_LABS,
        env_vars=["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"],
        optional_env=["AWS_REGION", "AWS_PROFILE", "AWS_BEARER_TOKEN_BEDROCK"],
        litellm_prefix="bedrock/",
        docs_url="https://aws.amazon.com/bedrock/",
        example_models=[
            "global.amazon.ergo-1.0",
            "us.amazon.ergo-1.0",
            "amazon.ergo-1.0",
            "anthropic.claude-3-5-sonnet-20241022-v2:0",
            "anthropic.claude-3-haiku-20240307-v1:0",
            "amazon.nova-pro-v1:0",
            "meta.llama3-1-70b-instruct-v1:0",
        ],
        notes="AWS managed. Supports Amazon Ergo 1.0, Claude, Llama, Nova.",
    ),
    "azure": ProviderDef(
        id="azure",
        name="Azure OpenAI",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["AZURE_API_KEY", "AZURE_API_BASE"],
        optional_env=["AZURE_API_VERSION", "AZURE_DEPLOYMENT_NAME"],
        litellm_prefix="azure/",
        docs_url="https://azure.microsoft.com/products/ai-services/openai-service",
        example_models=[
            "gpt-4o",
            "gpt-4-turbo",
            "gpt-35-turbo",
        ],
        notes="Enterprise Azure. Use deployment names as model IDs.",
    ),
    # Google's enterprise platform. As of Google Cloud Next 2026 this is the
    # "Gemini Enterprise Agent Platform" (the standalone product it replaced was
    # removed from the Console in May 2026). We keep the internal id "vertex" and
    # the LiteLLM prefix "vertex_ai/" because Google's SDK/auth routing name is
    # unchanged — only the product branding moved.
    "vertex": ProviderDef(
        id="vertex",
        name="Google Gemini Enterprise (Agent Platform)",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["GOOGLE_APPLICATION_CREDENTIALS"],
        optional_env=["VERTEX_PROJECT", "VERTEX_LOCATION"],
        litellm_prefix="vertex_ai/",
        docs_url="https://cloud.google.com/products/gemini-enterprise-agent-platform",
        example_models=[
            LATEST_GOOGLE_PRO_MODEL,
            LATEST_GOOGLE_FLASH_MODEL,
            "claude-3-5-sonnet@20241022",
        ],
        notes="GCP-managed agent platform. Serves Gemini + Claude and the Model Garden.",
    ),
    "cloudflare": ProviderDef(
        id="cloudflare",
        name="Cloudflare AI Gateway",
        tier=ProviderTier.TIER2,
        category=ProviderCategory.MODEL_HOSTS,
        env_vars=["CLOUDFLARE_API_TOKEN"],
        optional_env=["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_GATEWAY_ID"],
        litellm_prefix="cloudflare/",
        docs_url="https://developers.cloudflare.com/ai-gateway/",
        example_models=[
            "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "@cf/qwen/qwen2.5-coder-32b-instruct",
        ],
        notes="Edge inference. Unified billing across providers.",
    ),
    # =========================================================================
    # 🏠 LOCAL/SELF-HOSTED - Local Tier
    # =========================================================================
    "local-openai": ProviderDef(
        id="local-openai",
        name="Local runtime",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=["LOCAL_RUNTIME_API_KEY"],
        litellm_prefix="openai/",
        docs_url="https://superqode.dev/docs/providers/local/",
        base_url_env="SUPERQODE_LOCAL_ENDPOINT",
        deployment_mode="local",
        notes="Explicit saved loopback runtime profile; supports compatible local servers.",
    ),
    "apple-foundation": ProviderDef(
        id="apple-foundation",
        name="Apple on-device model",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        litellm_prefix="",
        docs_url="https://developer.apple.com/documentation/foundationmodels",
        example_models=["system-on-device"],
        deployment_mode="local",
        notes="Apple Intelligence on-device text, guided output and permission-controlled tools. No API key or cloud fallback.",
    ),
    "swift-mlx": ProviderDef(
        id="swift-mlx",
        name="Swift MLX",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        litellm_prefix="",
        docs_url="https://github.com/ml-explore/mlx-swift-lm",
        example_models=["mlx-community/Qwen3-0.6B-4bit"],
        deployment_mode="local",
        notes="Native cached Qwen3 text inference on Apple Silicon with macOS 27 or later.",
    ),
    "ollama": ProviderDef(
        id="ollama",
        name="Ollama",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="OLLAMA_HOST",
        default_base_url="http://localhost:11434",
        litellm_prefix="ollama/",
        docs_url="https://ollama.ai/",
        example_models=[
            "llama3.2:3b",
            "llama3.2:1b",
            "qwen2.5-coder:7b",
            "qwen2.5-coder:32b",
            "codellama:7b",
            "deepseek-coder-v2:16b",
            "mistral:7b",
        ],
        notes="Local models. Run: ollama pull <model>",
        deployment_mode="local",
    ),
    "ollama-cloud": ProviderDef(
        id="ollama-cloud",
        name="Ollama Cloud",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=["OLLAMA_API_KEY"],
        litellm_prefix="ollama/",
        base_url_env="OLLAMA_HOST",
        default_base_url="https://api.ollama.com",
        docs_url="https://ollama.com/",
        example_models=[
            "llama3.2:3b",
            "qwen2.5-coder:7b",
        ],
        notes="Ollama's hosted cloud service.",
        deployment_mode="cloud",
    ),
    "lmstudio": ProviderDef(
        id="lmstudio",
        name="LM Studio",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="LMSTUDIO_HOST",
        default_base_url="http://localhost:1234/v1",  # LM Studio serves at /v1
        litellm_prefix="openai/",
        docs_url="https://lmstudio.ai/",
        example_models=[
            "local-model",
        ],
        notes="GUI for local models. OpenAI-compatible API. Default: http://localhost:1234/v1",
    ),
    "mlx": ProviderDef(
        id="mlx",
        name="MLX (Apple Silicon)",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="MLX_HOST",
        default_base_url="http://localhost:8080/v1",
        litellm_prefix="openai/",
        docs_url="https://github.com/ml-explore/mlx-lm",
        example_models=[
            "mlx-community/Qwen2.5-Coder-32B-Instruct-4bit",
            "mlx-community/Mistral-7B-Instruct-v0.1",
            "mlx-community/Llama-2-7b-chat-hf",
            "SuperagenticAI/gpt-oss-20b-8bit-mlx",
            "mlx-community/Phi-2",
            "mlx-community/OpenHermes-2.5-Mistral-7B",
        ],
        notes="Apple Silicon optimized. Run: mlx_lm.server --model <model-id>",
    ),
    "vllm": ProviderDef(
        id="vllm",
        name="vLLM",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="VLLM_HOST",
        default_base_url="http://localhost:8000/v1",
        litellm_prefix="openai/",
        docs_url="https://docs.vllm.ai/",
        example_models=[
            "moonshotai/Kimi-K3-MXFP4",
            "meta-llama/Llama-3.3-70B-Instruct",
        ],
        notes="High-throughput serving. PagedAttention.",
    ),
    "ds4": ProviderDef(
        id="ds4",
        name="DwarfStar 4 (DeepSeek V4 / Laguna)",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="DS4_HOST",
        default_base_url="http://127.0.0.1:8000/v1",
        litellm_prefix="openai/",
        docs_url="https://github.com/antirez/ds4",
        example_models=[
            "deepseek-v4-flash",
            "deepseek-v4.1-flash",
            "deepseek-chat",
            "laguna-s-2.1",
            "laguna-s-2.1-chat",
        ],
        notes="Local DwarfStar server for DeepSeek V4 / V4.1 and Poolside Laguna S 2.1. "
        "V4.1 adds optional vision input via an encoder GGUF (--vision). "
        "Use one shared Laguna GGUF with either DwarfStar or llama.cpp. Safe context default: 32768.",
        deployment_mode="local",
    ),
    "sglang": ProviderDef(
        id="sglang",
        name="SGLang",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="SGLANG_HOST",
        default_base_url="http://localhost:30000/v1",
        litellm_prefix="openai/",
        docs_url="https://github.com/sgl-project/sglang",
        example_models=[
            "moonshotai/Kimi-K3-MXFP4",
            "meta-llama/Llama-3.3-70B-Instruct",
        ],
        notes="Fast structured generation. RadixAttention.",
    ),
    "tgi": ProviderDef(
        id="tgi",
        name="TGI (Text Generation Inference)",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="TGI_HOST",
        default_base_url="http://localhost:8080",
        litellm_prefix="huggingface/",
        docs_url="https://huggingface.co/docs/text-generation-inference",
        example_models=[
            "meta-llama/Llama-3.3-70B-Instruct",
        ],
        notes="HuggingFace's inference server. Production-ready.",
    ),
    "llamacpp": ProviderDef(
        id="llamacpp",
        name="llama.cpp Server",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=[],
        base_url_env="LLAMACPP_HOST",
        # Port 8081 matches SuperQode's server manager (SPECS["llama.cpp"]) and
        # avoids colliding with MLX, which owns :8080. Override with LLAMACPP_HOST
        # if you run llama-server on a different port.
        default_base_url="http://localhost:8081/v1",
        litellm_prefix="openai/",
        docs_url="https://github.com/ggerganov/llama.cpp",
        example_models=[
            "local-model",
        ],
        notes="CPU/GPU inference (GGUF models) on port 8081.",
    ),
    "openai-compatible": ProviderDef(
        id="openai-compatible",
        name="OpenAI-Compatible (Custom)",
        tier=ProviderTier.LOCAL,
        category=ProviderCategory.LOCAL,
        env_vars=["OPENAI_COMPATIBLE_API_KEY"],
        base_url_env="OPENAI_COMPATIBLE_BASE_URL",
        litellm_prefix="openai/",
        docs_url="",
        example_models=[],
        notes="Any OpenAI-compatible API endpoint.",
    ),
    # NOTE: "huggingface-local" was removed as a connectable provider — it had
    # no inference path (downloaded HF weights still need a runtime like Ollama,
    # mlx_lm.server, vLLM or TGI to serve them). Use `superqode models download`
    # to fetch from HF, then connect to whichever runtime serves the model.
}


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def get_provider(provider_id: str) -> Optional[ProviderDef]:
    """Get a provider definition by ID."""
    return PROVIDERS.get(provider_id)


def get_providers_by_category(category: ProviderCategory) -> Dict[str, ProviderDef]:
    """Get all providers in a category."""
    return {k: v for k, v in PROVIDERS.items() if v.category == category}


def get_providers_by_tier(tier: ProviderTier) -> Dict[str, ProviderDef]:
    """Get all providers in a tier."""
    return {k: v for k, v in PROVIDERS.items() if v.tier == tier}


def get_all_provider_ids() -> List[str]:
    """Get all provider IDs."""
    return list(PROVIDERS.keys())


def get_free_providers() -> Dict[str, ProviderDef]:
    """Get providers with free tiers or free models."""
    return {k: v for k, v in PROVIDERS.items() if v.free_models}


def get_local_providers() -> Dict[str, ProviderDef]:
    """Get local/self-hosted providers in the shared display order."""
    from .local_order import local_provider_sort_key

    return {
        k: PROVIDERS[k]
        for k in sorted(PROVIDERS, key=local_provider_sort_key)
        if PROVIDERS[k].category == ProviderCategory.LOCAL
    }
