"""
SuperQode Model Database - Model pricing, features, and metadata.

Provides detailed information about LLM models including:
- Pricing (input/output per 1M tokens)
- Context window size
- Feature support (tools, vision, etc.)
- Recommendations

Usage:
    from superqode.providers.models import get_model_info, MODELS

    info = get_model_info("anthropic", "claude-sonnet-4")
    print(f"Price: ${info.input_price}/${info.output_price} per 1M tokens")
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Tuple

LATEST_GOOGLE_HYDROGEN_MODEL = "gemini-4-hydrogen"
LATEST_GOOGLE_NEON_MODEL = "gemini-4-neon"
LATEST_GOOGLE_ARGON_MODEL = "gemini-4-argon"
LATEST_GOOGLE_FLASH_MODEL = "gemini-3.8-flash"
LATEST_GOOGLE_FLASH_3_6_MODEL = "gemini-3.6-flash"
LATEST_GOOGLE_FLASH_LITE_MODEL = "gemini-3.5-flash-lite"
# Deprecated by Google on 8 Oct 2026 (Gemini API changelog). Saved configs
# naming them are mapped to the current Flash models with a notice.
RETIRED_GOOGLE_MODELS = {
    "gemini-3.7-flash": LATEST_GOOGLE_FLASH_MODEL,
    "gemini-3.5-flash": LATEST_GOOGLE_FLASH_3_6_MODEL,
}
LATEST_GOOGLE_PRO_MODEL = "gemini-3.1-pro-preview"
LATEST_GOOGLE_PRO_CUSTOMTOOLS_MODEL = "gemini-3.1-pro-preview-customtools"
LATEST_GOOGLE_FLASH_LITE_3_1_MODEL = "gemini-3.1-flash-lite"
GOOGLE_GEMMA_MODELS = ("gemma-4-31b-it", "gemma-4-26b-a4b-it")
# Deliberately concrete IDs rather than rolling aliases. Google's ListModels
# endpoint retains superseded and even shut-down entries, so this tuple is the
# lifecycle-reviewed BYOK chat/coding catalog and its display order.
LATEST_GOOGLE_MODEL_IDS = (
    LATEST_GOOGLE_HYDROGEN_MODEL,
    LATEST_GOOGLE_NEON_MODEL,
    LATEST_GOOGLE_ARGON_MODEL,
    LATEST_GOOGLE_FLASH_MODEL,
    LATEST_GOOGLE_FLASH_3_6_MODEL,
    LATEST_GOOGLE_FLASH_LITE_MODEL,
    LATEST_GOOGLE_PRO_MODEL,
    LATEST_GOOGLE_PRO_CUSTOMTOOLS_MODEL,
    LATEST_GOOGLE_FLASH_LITE_3_1_MODEL,
    *GOOGLE_GEMMA_MODELS,
)
CURRENT_MODEL_LIMIT = 6
LOCAL_MODEL_PROVIDERS = {
    "ds4",
    "ollama",
    "lmstudio",
    "mlx",
    "vllm",
    "sglang",
    "tgi",
    "llamacpp",
    "huggingface-local",
    "openai-compatible",
}
NON_CHAT_MODEL_MARKERS = (
    "audio",
    "caption",
    "classif",
    "embed",
    "image",
    "moderation",
    "realtime",
    "rerank",
    "speech",
    "tts",
    "video",
    "vision-preview",
)


def is_non_chat_text(text: str) -> bool:
    """True when a model id or name is not a chat model.

    ``ocr`` is matched as its own word or as the end of one (``LightOnOCR``),
    so a chat model named ``socratic`` stays selectable.
    """
    lowered = text.strip().lower()
    if not lowered:
        return True
    if any(marker in lowered for marker in NON_CHAT_MODEL_MARKERS):
        return True
    parts = [part for part in re.split(r"[^a-z0-9]+", lowered) if part]
    return any(part == "ocr" or part.endswith("ocr") for part in parts)


# ============================================================================
# MODEL INFO
# ============================================================================


class ModelCapability(Enum):
    """Model capabilities."""

    TOOLS = auto()  # Function calling / tools
    VISION = auto()  # Image input
    STREAMING = auto()  # Streaming output
    JSON_MODE = auto()  # Structured JSON output
    REASONING = auto()  # Extended thinking / reasoning
    CODE = auto()  # Optimized for code
    LONG_CONTEXT = auto()  # > 100K context


@dataclass
class ModelInfo:
    """Detailed model information."""

    id: str  # Model identifier
    name: str  # Human-readable name
    provider: str  # Provider ID

    # Pricing (per 1M tokens, USD)
    input_price: float = 0.0
    output_price: float = 0.0

    # Context
    context_window: int = 128000  # Max tokens
    max_output: int = 4096  # Max output tokens

    # Capabilities
    capabilities: List[ModelCapability] = field(default_factory=list)

    # Metadata
    description: str = ""
    recommended_for: List[str] = field(default_factory=list)
    released: str = ""  # Release date
    pricing_known: bool = True

    # Context-cache read price per 1M tokens; None means not published here.
    cached_input_price: Optional[float] = None
    # Long-context tier: prompts above this many tokens use these prices.
    long_context_threshold: Optional[int] = None
    long_context_input_price: Optional[float] = None
    long_context_output_price: Optional[float] = None
    long_context_cached_input_price: Optional[float] = None
    # Scheduled changes: (ISO date effective from, input, output, cached input).
    price_changes: Tuple[Tuple[str, float, float, Optional[float]], ...] = ()

    @property
    def supports_tools(self) -> bool:
        return ModelCapability.TOOLS in self.capabilities

    @property
    def supports_vision(self) -> bool:
        return ModelCapability.VISION in self.capabilities

    @property
    def supports_reasoning(self) -> bool:
        return ModelCapability.REASONING in self.capabilities

    @property
    def is_code_optimized(self) -> bool:
        return ModelCapability.CODE in self.capabilities

    @property
    def price_display(self) -> str:
        """Display-friendly pricing."""
        if not self.pricing_known:
            return "Unknown"
        if self.input_price == 0 and self.output_price == 0:
            return "Free"
        return f"${self.input_price:.2f}/${self.output_price:.2f}"

    @property
    def context_display(self) -> str:
        """Display-friendly context window."""
        if self.context_window >= 1000000:
            return f"{self.context_window // 1000000}M"
        elif self.context_window >= 1000:
            return f"{self.context_window // 1000}K"
        return str(self.context_window)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Estimate cost for given token counts."""
        input_cost = (input_tokens / 1_000_000) * self.input_price
        output_cost = (output_tokens / 1_000_000) * self.output_price
        return input_cost + output_cost


# ============================================================================
# MODEL DATABASE
# ============================================================================

MODELS: Dict[str, Dict[str, ModelInfo]] = {
    # =========================================================================
    # ANTHROPIC
    # =========================================================================
    "anthropic": {
        "claude-opus-4-8": ModelInfo(
            id="claude-opus-4-8",
            name="Claude Opus 4.8",
            provider="anthropic",
            input_price=5.0,
            output_price=25.0,
            context_window=1000000,
            max_output=128000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest Claude Opus model from models.dev",
            recommended_for=["complex reasoning", "research", "difficult coding"],
            released="2026-05",
        ),
        "claude-opus-4-7": ModelInfo(
            id="claude-opus-4-7",
            name="Claude Opus 4.7",
            provider="anthropic",
            input_price=5.0,
            output_price=25.0,
            context_window=1000000,
            max_output=128000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Recent Claude Opus model with 1M context",
            recommended_for=["complex reasoning", "research", "difficult coding"],
            released="2026-04",
        ),
        "claude-sonnet-4-6": ModelInfo(
            id="claude-sonnet-4-6",
            name="Claude Sonnet 4.6",
            provider="anthropic",
            input_price=3.0,
            output_price=15.0,
            context_window=1000000,
            max_output=64000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest Claude Sonnet coding model with 1M context",
            recommended_for=["coding", "analysis", "general"],
            released="2026-02",
        ),
        "claude-opus-4-6": ModelInfo(
            id="claude-opus-4-6",
            name="Claude Opus 4.6",
            provider="anthropic",
            input_price=5.0,
            output_price=25.0,
            context_window=1000000,
            max_output=128000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Previous Claude Opus model with 1M context",
            recommended_for=["complex reasoning", "research", "difficult coding"],
            released="2026-02",
        ),
        "claude-opus-4-5": ModelInfo(
            id="claude-opus-4-5",
            name="Claude Opus 4.5",
            provider="anthropic",
            input_price=5.0,
            output_price=25.0,
            context_window=200000,
            max_output=64000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Claude Opus 4.5 alias from models.dev",
            recommended_for=["complex reasoning", "research", "difficult coding"],
            released="2025-11",
        ),
        "claude-haiku-4-5": ModelInfo(
            id="claude-haiku-4-5",
            name="Claude Haiku 4.5",
            provider="anthropic",
            input_price=1.0,
            output_price=5.0,
            context_window=200000,
            max_output=64000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Fast and cost-effective Claude model",
            recommended_for=["quick tasks", "high volume"],
            released="2025-10",
        ),
        "claude-sonnet-4-20250514": ModelInfo(
            id="claude-sonnet-4-20250514",
            name="Claude Sonnet 4",
            provider="anthropic",
            input_price=3.0,
            output_price=15.0,
            context_window=200000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Previous Sonnet generation",
            recommended_for=["coding", "analysis", "general"],
            released="2025-05",
        ),
        "claude-opus-4-20250514": ModelInfo(
            id="claude-opus-4-20250514",
            name="Claude Opus 4",
            provider="anthropic",
            input_price=15.0,
            output_price=75.0,
            context_window=200000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Previous Opus generation",
            recommended_for=["complex reasoning", "research", "difficult coding"],
            released="2025-05",
        ),
        "claude-haiku-4-20250514": ModelInfo(
            id="claude-haiku-4-20250514",
            name="Claude Haiku 4",
            provider="anthropic",
            input_price=0.25,
            output_price=1.25,
            context_window=200000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Previous Haiku generation",
            recommended_for=["quick tasks", "high volume"],
            released="2025-05",
        ),
    },
    # =========================================================================
    # OPENAI
    # =========================================================================
    "openai": {
        "gpt-5.4": ModelInfo(
            id="gpt-5.4",
            name="GPT-5.4",
            provider="openai",
            input_price=2.5,
            output_price=15.0,
            context_window=1000000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest GPT-5 flagship with stronger coding, agentic workflows, and 1M-token context",
            recommended_for=["coding", "agentic tasks", "research", "complex reasoning"],
            released="2026-03",
        ),
        "gpt-5.4-pro": ModelInfo(
            id="gpt-5.4-pro",
            name="GPT-5.4 Pro",
            provider="openai",
            input_price=30.0,
            output_price=180.0,
            context_window=1000000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Highest-capability GPT-5.4 tier for demanding reasoning and coding workloads",
            recommended_for=["frontier reasoning", "hard coding", "complex research"],
            released="2026-03",
        ),
        "gpt-5.3-codex": ModelInfo(
            id="gpt-5.3-codex",
            name="GPT-5.3 Codex",
            provider="openai",
            input_price=5.5,
            output_price=22.0,
            context_window=256000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Previous GPT Codex-specialized model optimized for coding",
            recommended_for=["coding", "code generation", "code review"],
            released="2026-01",
        ),
        "gpt-5.2": ModelInfo(
            id="gpt-5.2",
            name="GPT-5.2",
            provider="openai",
            input_price=5.0,
            output_price=20.0,
            context_window=256000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Prior GPT-5 flagship with reasoning",
            recommended_for=["complex reasoning", "coding", "research"],
            released="2025-12",
        ),
        "gpt-5.2-pro": ModelInfo(
            id="gpt-5.2-pro",
            name="GPT-5.2 Pro",
            provider="openai",
            input_price=6.0,
            output_price=24.0,
            context_window=256000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-5.2 Pro variant - enhanced capabilities",
            recommended_for=["complex reasoning", "coding", "research"],
            released="2025-12",
        ),
        "gpt-5.2-codex": ModelInfo(
            id="gpt-5.2-codex",
            name="GPT-5.2 Codex",
            provider="openai",
            input_price=5.5,
            output_price=22.0,
            context_window=256000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-5.2 Codex variant - optimized for code",
            recommended_for=["coding", "code generation", "code review"],
            released="2025-12",
        ),
        "gpt-5.1": ModelInfo(
            id="gpt-5.1",
            name="GPT-5.1",
            provider="openai",
            input_price=4.0,
            output_price=16.0,
            context_window=200000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-5 series - highly capable",
            recommended_for=["general", "coding", "analysis"],
            released="2025-11",
        ),
        "gpt-5.1-codex": ModelInfo(
            id="gpt-5.1-codex",
            name="GPT-5.1 Codex",
            provider="openai",
            input_price=4.5,
            output_price=18.0,
            context_window=200000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-5.1 Codex variant - optimized for code",
            recommended_for=["coding", "code generation"],
            released="2025-11",
        ),
        "gpt-5.1-codex-mini": ModelInfo(
            id="gpt-5.1-codex-mini",
            name="GPT-5.1 Codex Mini",
            provider="openai",
            input_price=2.0,
            output_price=8.0,
            context_window=200000,
            max_output=16384,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-5.1 Codex Mini - fast and efficient for code",
            recommended_for=["quick coding", "code completion"],
            released="2025-11",
        ),
        "gpt-4o-2024-11-20": ModelInfo(
            id="gpt-4o-2024-11-20",
            name="GPT-4o (Nov 2024)",
            provider="openai",
            input_price=2.50,
            output_price=10.0,
            context_window=128000,
            max_output=16384,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-4o latest stable version",
            recommended_for=["general", "coding", "vision"],
            released="2024-11",
        ),
        "gpt-4o": ModelInfo(
            id="gpt-4o",
            name="GPT-4o",
            provider="openai",
            input_price=2.50,
            output_price=10.0,
            context_window=128000,
            max_output=16384,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Most capable GPT-4 variant",
            recommended_for=["general", "coding", "vision"],
            released="2024-05",
        ),
        "gpt-4o-mini": ModelInfo(
            id="gpt-4o-mini",
            name="GPT-4o Mini",
            provider="openai",
            input_price=0.15,
            output_price=0.60,
            context_window=128000,
            max_output=16384,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Fast and cost-effective",
            recommended_for=["quick tasks", "high volume"],
            released="2024-07",
        ),
        "o1": ModelInfo(
            id="o1",
            name="o1",
            provider="openai",
            input_price=15.0,
            output_price=60.0,
            context_window=200000,
            max_output=100000,
            capabilities=[
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Advanced reasoning model",
            recommended_for=["complex reasoning", "math", "science"],
            released="2024-09",
        ),
        "o1-mini": ModelInfo(
            id="o1-mini",
            name="o1-mini",
            provider="openai",
            input_price=3.0,
            output_price=12.0,
            context_window=128000,
            max_output=65536,
            capabilities=[
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Smaller reasoning model",
            recommended_for=["coding", "math"],
            released="2024-09",
        ),
    },
    # =========================================================================
    # GOOGLE
    # =========================================================================
    "google": {
        LATEST_GOOGLE_HYDROGEN_MODEL: ModelInfo(
            id=LATEST_GOOGLE_HYDROGEN_MODEL,
            name="Gemini 4 Hydrogen",
            provider="google",
            input_price=1.50,
            output_price=7.50,
            cached_input_price=0.075,
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Fast Gemini 4 model for everyday coding and agentic workflows",
            recommended_for=["coding", "agentic workflows"],
            released="2026-11-12",
        ),
        LATEST_GOOGLE_NEON_MODEL: ModelInfo(
            id=LATEST_GOOGLE_NEON_MODEL,
            name="Gemini 4 Neon",
            provider="google",
            input_price=3.0,
            output_price=15.0,
            cached_input_price=0.15,
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Gemini 4 Neon for complex coding and agentic work; paid tier only",
            recommended_for=["coding", "complex reasoning", "agentic workflows"],
            released="2026-11-18",
        ),
        "gemini-4-argon": ModelInfo(
            id=LATEST_GOOGLE_ARGON_MODEL,
            name="Gemini 4 Argon",
            provider="google",
            input_price=2.0,
            output_price=10.0,
            cached_input_price=0.10,
            price_changes=(("2026-12-01", 4.0, 20.0, 0.20),),
            context_window=1_048_576,
            max_output=32_768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Gemini 4 Argon for complex coding; account access required, introductory pricing",
            recommended_for=["coding", "complex reasoning", "agentic workflows"],
            released="2026-09-30",
        ),
        "gemini-3.8-flash": ModelInfo(
            id="gemini-3.8-flash",
            name="Gemini 3.8 Flash",
            provider="google",
            input_price=0.75,
            output_price=3.75,
            cached_input_price=0.075,
            price_changes=(("2027-01-01", 1.50, 7.50, 0.15),),
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest Gemini Flash model for long-horizon coding and agentic execution",
            recommended_for=["coding", "agentic workflows", "complex workflows"],
            released="2026-09-02",
        ),
        "gemini-3.6-flash": ModelInfo(
            id="gemini-3.6-flash",
            name="Gemini 3.6 Flash",
            provider="google",
            input_price=0.75,
            output_price=3.75,
            cached_input_price=0.075,
            price_changes=(("2027-01-01", 1.50, 7.50, 0.15),),
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest stable Gemini model for coding and agentic execution",
            recommended_for=["coding", "agentic workflows", "general"],
            released="2026-07-21",
        ),
        "gemini-3.5-flash-lite": ModelInfo(
            id="gemini-3.5-flash-lite",
            name="Gemini 3.5 Flash-Lite",
            provider="google",
            input_price=0.30,
            output_price=2.50,
            cached_input_price=0.03,
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest stable low-cost Gemini model for high-volume subagent work",
            recommended_for=["subagents", "high volume", "quick tasks"],
            released="2026-07-21",
        ),
        "gemini-3.1-pro-preview": ModelInfo(
            id="gemini-3.1-pro-preview",
            name="Gemini 3.1 Pro Preview",
            provider="google",
            input_price=2.0,
            output_price=12.0,
            cached_input_price=0.20,
            long_context_threshold=200_000,
            long_context_input_price=4.0,
            long_context_output_price=18.0,
            long_context_cached_input_price=0.40,
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest Gemini Pro preview for complex coding and agentic workflows",
            recommended_for=["complex reasoning", "large codebases", "research"],
            released="2026-02-19",
        ),
        "gemini-3.1-pro-preview-customtools": ModelInfo(
            id=LATEST_GOOGLE_PRO_CUSTOMTOOLS_MODEL,
            name="Gemini 3.1 Pro Preview (custom tools)",
            provider="google",
            input_price=2.0,
            output_price=12.0,
            cached_input_price=0.20,
            long_context_threshold=200_000,
            long_context_input_price=4.0,
            long_context_output_price=18.0,
            long_context_cached_input_price=0.40,
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Gemini 3.1 Pro preview endpoint that prioritizes custom tools",
            recommended_for=["agentic workflows", "custom tools", "coding"],
        ),
        "gemini-3.1-flash-lite": ModelInfo(
            id=LATEST_GOOGLE_FLASH_LITE_3_1_MODEL,
            name="Gemini 3.1 Flash-Lite",
            provider="google",
            # Text, image and video input; audio input is priced higher.
            input_price=0.25,
            output_price=1.50,
            cached_input_price=0.025,
            context_window=1_048_576,
            max_output=65_536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Stable low-cost Gemini 3.1 model",
            recommended_for=["subagents", "high volume", "quick tasks"],
        ),
        "gemma-4-31b-it": ModelInfo(
            id="gemma-4-31b-it",
            name="Gemma 4 31B IT (Gemini API)",
            provider="google",
            # Gemini API: free tier only; the paid tier lists "Not available".
            input_price=0.0,
            output_price=0.0,
            # max_position_embeddings in the Hugging Face config.json; the
            # Gemini API pages do not publish an output limit for Gemma.
            context_window=262_144,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.REASONING,
                ModelCapability.CODE,
            ],
            description="Open Gemma 4 model hosted on the Gemini API (free tier)",
            recommended_for=["coding", "experimentation"],
        ),
        "gemma-4-26b-a4b-it": ModelInfo(
            id="gemma-4-26b-a4b-it",
            name="Gemma 4 26B A4B IT (Gemini API)",
            provider="google",
            # Gemini API: free tier only; the paid tier lists "Not available".
            input_price=0.0,
            output_price=0.0,
            # max_position_embeddings in the Hugging Face config.json; the
            # Gemini API pages do not publish an output limit for Gemma.
            context_window=262_144,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.REASONING,
                ModelCapability.CODE,
            ],
            description="Open Gemma 4 model hosted on the Gemini API (free tier)",
            recommended_for=["coding", "experimentation"],
        ),
    },
    # =========================================================================
    # Z.AI (first-party general API)
    # =========================================================================
    "zai": {
        "glm-5.3": ModelInfo(
            id="glm-5.3",
            name="GLM-5.3",
            provider="zai",
            input_price=1.4,
            output_price=4.4,
            context_window=1_000_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Current Z.AI flagship for complex software engineering and agent tasks",
            recommended_for=["long-horizon coding", "large codebases", "agent workflows"],
            released="2026-08",
        ),
        "glm-5.3-flash": ModelInfo(
            id="glm-5.3-flash",
            name="GLM-5.3 Flash",
            provider="zai",
            input_price=0.15,
            output_price=0.50,
            context_window=1_000_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.VISION,
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Fast multimodal GLM-5.3 MoE (1M context) for interactive visual and agentic coding",
            recommended_for=["fast coding", "multimodal UI debugging", "long context"],
            released="2026-09",
        ),
        "glm-5.3-flashx": ModelInfo(
            id="glm-5.3-flashx",
            name="GLM-5.3 FlashX",
            provider="zai",
            pricing_known=False,
            context_window=1_000_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.VISION,
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="High-speed multimodal GLM-5.3 FlashX tier for low-latency coding loops",
            recommended_for=["fast coding", "agent workflows"],
            released="2026-09",
        ),
        "glm-5.2": ModelInfo(
            id="glm-5.2",
            name="GLM-5.2",
            provider="zai",
            pricing_known=False,
            context_window=1_000_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest Z.AI agentic engineering model; public API pricing pending",
            recommended_for=["long-horizon coding", "large codebases", "agent workflows"],
            released="2026-07",
        ),
        "glm-5.1": ModelInfo(
            id="glm-5.1",
            name="GLM-5.1",
            provider="zai",
            input_price=1.4,
            output_price=4.4,
            context_window=200_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Z.AI flagship model for sustained agentic coding",
            recommended_for=["coding", "long-running tasks", "repository work"],
            released="2026-05",
        ),
        "glm-5-turbo": ModelInfo(
            id="glm-5-turbo",
            name="GLM-5 Turbo",
            provider="zai",
            input_price=1.2,
            output_price=4.0,
            context_window=200_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Faster GLM-5 variant for iterative agent workflows",
            recommended_for=["coding", "iteration", "agent workflows"],
            released="2026-02",
        ),
        "glm-5": ModelInfo(
            id="glm-5",
            name="GLM-5",
            provider="zai",
            input_price=1.0,
            output_price=3.2,
            context_window=200_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Agentic engineering model for planning, coding, and debugging",
            recommended_for=["coding", "planning", "debugging"],
            released="2026-02",
        ),
        "glm-4.7": ModelInfo(
            id="glm-4.7",
            name="GLM-4.7",
            provider="zai",
            input_price=0.6,
            output_price=2.2,
            context_window=200_000,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Cost-effective Z.AI agentic coding model",
            recommended_for=["coding", "general", "cost-sensitive workloads"],
            released="2025-12",
        ),
    },
    # =========================================================================
    # MOONSHOT AI (Kimi, first-party global API)
    # =========================================================================
    "moonshot": {
        "kimi-k3": ModelInfo(
            id="kimi-k3",
            name="Kimi K3",
            provider="moonshot",
            input_price=3.0,
            output_price=15.0,
            context_window=1_048_576,
            max_output=1_048_576,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Moonshot's 2.8T flagship for long-horizon coding, knowledge work, and reasoning",
            recommended_for=[
                "long-horizon coding",
                "large codebases",
                "frontend coding",
                "agent workflows",
            ],
            released="2026-07-16",
        ),
        "kimi-k2.7-code-highspeed": ModelInfo(
            id="kimi-k2.7-code-highspeed",
            name="Kimi K2.7 Code Highspeed",
            provider="moonshot",
            input_price=0.95,
            output_price=4.0,
            context_window=262_144,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="High-speed Kimi coding model for iterative agent loops",
            recommended_for=["coding", "fast agentic loops"],
            released="2026-07",
        ),
        "kimi-k2.7-code": ModelInfo(
            id="kimi-k2.7-code",
            name="Kimi K2.7 Code",
            provider="moonshot",
            input_price=0.95,
            output_price=4.0,
            context_window=262_144,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Stable Moonshot coding model with thinking and native tool use",
            recommended_for=["coding", "repository work"],
            released="2026-07",
        ),
        "kimi-k2.6": ModelInfo(
            id="kimi-k2.6",
            name="Kimi K2.6",
            provider="moonshot",
            input_price=0.95,
            output_price=4.0,
            context_window=262_144,
            max_output=131_072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Moonshot general-purpose multimodal model",
            recommended_for=["general", "coding", "vision"],
            released="2026-04",
        ),
    },
    # =========================================================================
    # xAI
    # =========================================================================
    "xai": {
        "grok-4.5": ModelInfo(
            id="grok-4.5",
            name="Grok 4.5",
            provider="xai",
            input_price=2.0,
            output_price=6.0,
            context_window=500000,
            max_output=500000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="xAI's flagship model for agentic coding and reasoning (effort low/medium/high).",
            recommended_for=["agentic coding", "complex reasoning", "research"],
            released="2026-07-08",
        ),
        "grok-4.3": ModelInfo(
            id="grok-4.3",
            name="Grok 4.3",
            provider="xai",
            input_price=1.25,
            output_price=2.5,
            context_window=1000000,
            max_output=30000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="1M-context Grok for document-heavy work at a lower price than Grok 4.5.",
            recommended_for=["long context", "coding", "document analysis"],
            released="2026-04-17",
        ),
        "grok-build-0.1": ModelInfo(
            id="grok-build-0.1",
            name="Grok Build 0.1",
            provider="xai",
            input_price=1.0,
            output_price=2.0,
            context_window=256000,
            max_output=256000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Fast coding model behind Grok Build, tuned for agentic engineering loops.",
            recommended_for=["coding", "iterative edits", "fast agentic loops"],
            released="2026-04-16",
        ),
    },
    # =========================================================================
    # GROK CLI SUBSCRIPTION (fallback catalog; live `grok models` wins when signed in)
    # =========================================================================
    "grok-cli": {
        "grok-4.7": ModelInfo(
            id="grok-4.7",
            name="Grok 4.7",
            provider="grok-cli",
            context_window=500000,
            max_output=500000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Current Grok subscription default (fallback when offline/logged out).",
            recommended_for=["coding", "agentic coding", "complex reasoning"],
            released="2026-10-01",
        ),
        "grok-4.7-build-fast": ModelInfo(
            id="grok-4.7-build-fast",
            name="Grok 4.7 Build Fast",
            provider="grok-cli",
            context_window=500000,
            max_output=500000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Fast Grok 4.7 coding model tuned for interactive agent loops.",
            recommended_for=["coding", "fast agentic loops"],
            released="2026-10-01",
        ),
        "grok-4.6": ModelInfo(
            id="grok-4.6",
            name="Grok 4.6",
            provider="grok-cli",
            context_window=500000,
            max_output=500000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Grok 4.6 on your subscription (eligibility decided by xAI).",
            recommended_for=["coding", "agentic coding"],
            released="2026-08-01",
        ),
        "grok-4.5": ModelInfo(
            id="grok-4.5",
            name="Grok 4.5",
            provider="grok-cli",
            context_window=500000,
            max_output=500000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Grok 4.5 on your subscription (eligibility decided by xAI).",
            recommended_for=["agentic coding", "complex reasoning"],
            released="2026-07-08",
        ),
    },
    # =========================================================================
    # DEEPSEEK
    # =========================================================================
    "deepseek": {
        "deepseek-ai/DeepSeek-V3.2": ModelInfo(
            id="deepseek-ai/DeepSeek-V3.2",
            name="DeepSeek V3.2",
            provider="deepseek",
            input_price=0.27,
            output_price=1.10,
            context_window=128000,
            max_output=16384,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest DeepSeek V3.2 - most capable",
            recommended_for=["complex reasoning", "coding", "research"],
            released="2025-12",
        ),
        "deepseek-ai/DeepSeek-R1": ModelInfo(
            id="deepseek-ai/DeepSeek-R1",
            name="DeepSeek R1",
            provider="deepseek",
            input_price=0.55,
            output_price=2.19,
            context_window=64000,
            max_output=8192,
            capabilities=[
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
            ],
            description="Advanced reasoning model - R1 series",
            recommended_for=["complex reasoning", "math", "coding"],
            released="2025-01",
        ),
        "deepseek-chat": ModelInfo(
            id="deepseek-chat",
            name="DeepSeek Chat (V3)",
            provider="deepseek",
            input_price=0.14,
            output_price=0.28,
            context_window=64000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
            ],
            description="Very cost-effective general model",
            recommended_for=["general", "budget-conscious"],
            released="2024-12",
        ),
        "deepseek-coder": ModelInfo(
            id="deepseek-coder",
            name="DeepSeek Coder",
            provider="deepseek",
            input_price=0.14,
            output_price=0.28,
            context_window=64000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
            ],
            description="Specialized for coding tasks",
            recommended_for=["coding", "code review"],
            released="2024-12",
        ),
        "deepseek-reasoner": ModelInfo(
            id="deepseek-reasoner",
            name="DeepSeek Reasoner",
            provider="deepseek",
            input_price=0.55,
            output_price=2.19,
            context_window=64000,
            max_output=8192,
            capabilities=[
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
            ],
            description="Advanced reasoning model",
            recommended_for=["complex reasoning", "math"],
            released="2025-01",
        ),
    },
    # =========================================================================
    # GROQ
    # =========================================================================
    "groq": {
        "llama-3.3-70b-versatile": ModelInfo(
            id="llama-3.3-70b-versatile",
            name="Llama 3.3 70B",
            provider="groq",
            input_price=0.59,
            output_price=0.79,
            context_window=128000,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.JSON_MODE,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Very fast inference via Groq LPU",
            recommended_for=["speed-critical", "coding"],
            released="2024-12",
        ),
        "llama-3.1-8b-instant": ModelInfo(
            id="llama-3.1-8b-instant",
            name="Llama 3.1 8B Instant",
            provider="groq",
            input_price=0.05,
            output_price=0.08,
            context_window=128000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Ultra-fast small model",
            recommended_for=["quick tasks", "prototyping"],
            released="2024-07",
        ),
    },
    # =========================================================================
    # AMAZON (US Lab — Frontier Model Research / Bedrock OpenAI-Compatible API)
    # =========================================================================
    "amazon": {
        "global.amazon.ergo-1.0": ModelInfo(
            id="global.amazon.ergo-1.0",
            name="Amazon Ergo 1.0 (Global)",
            provider="amazon",
            input_price=1.0,
            output_price=3.0,
            context_window=1048576,
            max_output=131072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-01",
            description="Amazon FMR open-weights 1.1T MoE (55B active) agentic reasoning model on Trainium3 (400+ tok/s, 1M context).",
            recommended_for=["coding", "agents", "reasoning", "long context"],
        ),
        "us.amazon.ergo-1.0": ModelInfo(
            id="us.amazon.ergo-1.0",
            name="Amazon Ergo 1.0 (US)",
            provider="amazon",
            input_price=1.0,
            output_price=3.0,
            context_window=1048576,
            max_output=131072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-01",
            description="Amazon Ergo 1.0 US cross-region inference profile on Amazon Bedrock.",
            recommended_for=["coding", "agents", "reasoning"],
        ),
        "amazon.ergo-1.0": ModelInfo(
            id="amazon.ergo-1.0",
            name="Amazon Ergo 1.0",
            provider="amazon",
            input_price=1.0,
            output_price=3.0,
            context_window=1048576,
            max_output=131072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-01",
            description="Amazon Ergo 1.0 direct Bedrock model ID.",
            recommended_for=["coding", "agents", "reasoning"],
        ),
    },
    # =========================================================================
    # DOUBLEWORD (UK Sovereign AI — His Majesty's Token Service)
    # =========================================================================
    "doubleword": {
        # Fallback prices. A Doubleword key replaces these with include=pricing.
        "Amazon-FMR/Ergo": ModelInfo(
            id="Amazon-FMR/Ergo",
            name="Amazon Ergo (Doubleword UK)",
            provider="doubleword",
            input_price=1.0,
            output_price=3.0,
            cached_input_price=0.30,
            context_window=1_000_000,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-04",
            description="Amazon Ergo on Doubleword. 1M context. Realtime list price until a key loads tariffs.",
            recommended_for=["coding", "agents", "reasoning"],
        ),
        "moonshotai/Kimi-K3.1-Pro": ModelInfo(
            id="moonshotai/Kimi-K3.1-Pro",
            name="Kimi K3.1 Pro (Doubleword UK)",
            provider="doubleword",
            input_price=2.0,
            output_price=10.0,
            cached_input_price=0.20,
            context_window=262144,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-11-15",
            description="Flagship open-weight agentic coding model hosted on Doubleword UK infrastructure.",
            recommended_for=["coding", "agents", "reasoning"],
        ),
        "zai-org/GLM-5.3": ModelInfo(
            id="zai-org/GLM-5.3",
            name="GLM 5.3 (Doubleword UK)",
            provider="doubleword",
            input_price=1.40,
            output_price=4.40,
            cached_input_price=0.28,
            context_window=1048576,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-08-25",
            description="1M-context open-weight reasoning and coding model via Doubleword UK.",
            recommended_for=["coding", "long context", "agents"],
        ),
        "zai-org/GLM-5.3-Flash": ModelInfo(
            id="zai-org/GLM-5.3-Flash",
            name="GLM 5.3 Flash (Doubleword UK)",
            provider="doubleword",
            input_price=0.15,
            output_price=0.50,
            cached_input_price=0.03,
            context_window=1048576,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-09-10",
            description="Fast 1M-context GLM 5.3 tier via Doubleword UK.",
            recommended_for=["fast coding", "long context"],
        ),
        "deepseek-ai/DeepSeek-V4.1-Flash": ModelInfo(
            id="deepseek-ai/DeepSeek-V4.1-Flash",
            name="DeepSeek V4.1 Flash (Doubleword UK)",
            provider="doubleword",
            input_price=0.15,
            output_price=0.60,
            cached_input_price=0.003,
            context_window=1048576,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-10-17",
            description="High-throughput 1M-context DeepSeek V4.1 Flash on Doubleword UK.",
            recommended_for=["coding", "high throughput"],
        ),
        "meta/muse-spark-open": ModelInfo(
            id="meta/muse-spark-open",
            name="Muse Spark Open (Doubleword UK)",
            provider="doubleword",
            input_price=1.25,
            output_price=4.25,
            cached_input_price=0.15,
            context_window=262144,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
            ],
            released="2026-10-01",
            description="Meta Muse Spark Open hosted on Doubleword UK.",
            recommended_for=["coding", "general"],
        ),
        "Qwen/Qwen3.8-27B-FP8": ModelInfo(
            id="Qwen/Qwen3.8-27B-FP8",
            name="Qwen3.8 27B FP8 (Doubleword UK)",
            provider="doubleword",
            input_price=0.45,
            output_price=3.00,
            cached_input_price=0.04,
            context_window=262144,
            max_output=32768,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
            ],
            released="2026-09-20",
            description="Fast FP8 Qwen3.8 27B model hosted on Doubleword UK.",
            recommended_for=["fast coding", "tool use"],
        ),
    },
    # =========================================================================
    # OPENROUTER
    # =========================================================================
    "openrouter": {
        "amazon/ergo-1.0": ModelInfo(
            id="amazon/ergo-1.0",
            name="Amazon Ergo 1.0 (via OpenRouter)",
            provider="openrouter",
            input_price=1.0,
            output_price=3.0,
            context_window=1048576,
            max_output=131072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-01",
            description="Amazon Ergo 1.0 (1.1T MoE, 1M context) via OpenRouter.",
            recommended_for=["coding", "agents", "reasoning"],
        ),
        "prime-intellect/intellect-4": ModelInfo(
            id="prime-intellect/intellect-4",
            name="INTELLECT-4 (via OpenRouter)",
            cached_input_price=0.01,
            provider="openrouter",
            input_price=0.10,
            output_price=0.40,
            context_window=1048576,
            max_output=131072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-19",
            description=(
                "Prime Intellect INTELLECT-4 (284B/13B MoE, 1M context). "
                "Select RLM for adaptive Python tools."
            ),
            recommended_for=["coding", "agents", "reasoning", "rlm"],
        ),
        "prime-intellect/intellect-4:free": ModelInfo(
            id="prime-intellect/intellect-4:free",
            name="INTELLECT-4 free (via OpenRouter)",
            provider="openrouter",
            input_price=0.0,
            output_price=0.0,
            context_window=1048576,
            max_output=131072,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            released="2026-12-19",
            description=(
                "Free INTELLECT-4 endpoint. Check data retention before sending private inputs."
            ),
            recommended_for=["coding", "agents", "reasoning", "rlm"],
        ),
        "anthropic/claude-sonnet-4": ModelInfo(
            id="anthropic/claude-sonnet-4",
            name="Claude Sonnet 4 (via OpenRouter)",
            provider="openrouter",
            input_price=3.0,
            output_price=15.0,
            context_window=200000,
            max_output=8192,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Claude via OpenRouter",
            recommended_for=["coding", "general"],
        ),
        "openai/gpt-4o": ModelInfo(
            id="openai/gpt-4o",
            name="GPT-4o (via OpenRouter)",
            provider="openrouter",
            input_price=2.50,
            output_price=10.0,
            context_window=128000,
            max_output=16384,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="GPT-4o via OpenRouter",
            recommended_for=["general", "coding"],
        ),
        "google/gemini-flash-latest": ModelInfo(
            id="google/gemini-flash-latest",
            name="Gemini Flash Latest (via OpenRouter)",
            provider="openrouter",
            input_price=0.15,
            output_price=0.60,
            context_window=1000000,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.VISION,
                ModelCapability.STREAMING,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Latest Gemini Flash via OpenRouter",
            recommended_for=["long context"],
        ),
    },
    # =========================================================================
    # OLLAMA (Local - Free)
    # =========================================================================
    "ollama": {
        "llama3.2:3b": ModelInfo(
            id="llama3.2:3b",
            name="Llama 3.2 3B",
            provider="ollama",
            input_price=0.0,
            output_price=0.0,
            context_window=128000,
            max_output=4096,
            capabilities=[
                ModelCapability.STREAMING,
            ],
            description="Small local model",
            recommended_for=["quick local tasks"],
        ),
        "qwen2.5-coder:7b": ModelInfo(
            id="qwen2.5-coder:7b",
            name="Qwen 2.5 Coder 7B",
            provider="ollama",
            input_price=0.0,
            output_price=0.0,
            context_window=32000,
            max_output=4096,
            capabilities=[
                ModelCapability.STREAMING,
                ModelCapability.CODE,
            ],
            description="Local coding model",
            recommended_for=["local coding"],
        ),
        "qwen2.5-coder:32b": ModelInfo(
            id="qwen2.5-coder:32b",
            name="Qwen 2.5 Coder 32B",
            provider="ollama",
            input_price=0.0,
            output_price=0.0,
            context_window=32000,
            max_output=4096,
            capabilities=[
                ModelCapability.STREAMING,
                ModelCapability.CODE,
            ],
            description="Larger local coding model",
            recommended_for=["local coding", "complex tasks"],
        ),
    },
    # =========================================================================
    # DS4 / DEEPSEEK V4 FLASH (Local - Free)
    # =========================================================================
    "ds4": {
        "deepseek-v4-flash": ModelInfo(
            id="deepseek-v4-flash",
            name="DeepSeek V4 Flash",
            provider="ds4",
            input_price=0.0,
            output_price=0.0,
            context_window=1000000,
            max_output=384000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="DeepSeek V4 Flash served locally by antirez/ds4.",
            recommended_for=["coding", "large-context", "local coding", "agentic tasks"],
        ),
        "deepseek-v4.1-flash": ModelInfo(
            id="deepseek-v4.1-flash",
            name="DeepSeek V4.1 Flash",
            provider="ds4",
            input_price=0.0,
            output_price=0.0,
            context_window=1000000,
            max_output=384000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.REASONING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
                ModelCapability.VISION,
            ],
            description="DeepSeek V4.1 Flash with optional vision served locally by antirez/ds4.",
            recommended_for=["coding", "vision", "large-context", "local coding", "agentic tasks"],
        ),
        "deepseek-chat": ModelInfo(
            id="deepseek-chat",
            name="DeepSeek V4 Flash (no thinking)",
            provider="ds4",
            input_price=0.0,
            output_price=0.0,
            context_window=1000000,
            max_output=384000,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="DS4 non-thinking model alias for direct replies.",
            recommended_for=["coding", "quick local tasks", "local coding"],
        ),
    },
}


# ============================================================================
# LIVE DATA INTEGRATION (models.dev)
# ============================================================================

# Flag to track if live data is available
_live_models: Optional[Dict[str, Dict[str, ModelInfo]]] = None
_use_live_data: bool = False


_live_autoload_attempted: bool = False


def set_live_models(models: Dict[str, Dict[str, ModelInfo]]) -> None:
    """
    Set live model data from models.dev.

    Called by the models_dev module after fetching fresh data.
    """
    global _live_models, _use_live_data
    _live_models = models
    _use_live_data = True
    _EFFECTIVE_CACHE.clear()


def _maybe_autoload_live_models() -> None:
    """Populate live models from the on-disk models.dev cache, once, on demand.

    This is what makes new models appear automatically: any consumer of the
    model lists (CLI, TUI, pickers) transparently picks up the latest models.dev
    cache without a manual list update or explicit wiring. Sync + offline (reads
    the cache only); a fresh network refresh still happens via the normal
    ``models_dev`` paths and overrides this.
    """
    global _live_autoload_attempted
    if _use_live_data or _live_autoload_attempted:
        return
    _live_autoload_attempted = True
    try:
        from .models_dev import get_models_dev

        client = get_models_dev()
        if not client.ensure_cache_loaded():
            return
        live: Dict[str, Dict[str, ModelInfo]] = {}
        for provider_id in client.get_providers():
            models = client.get_models_for_provider(provider_id)
            if models:
                live[provider_id] = models
        if live:
            set_live_models(live)
    except Exception:  # noqa: BLE001 - live data is optional
        pass


def _newest_release(models: Dict[str, ModelInfo]) -> str:
    """Newest ISO release date in a provider's model list ('' if none dated)."""
    return max((m.released or "" for m in models.values()), default="")


#: The merged catalogue, built once. Merging walks every provider and parses
#: release dates, and callers ask for it per provider. Cleared when live
#: models are replaced.
_EFFECTIVE_CACHE: Dict[str, Dict[str, Dict[str, ModelInfo]]] = {}


def get_effective_models() -> Dict[str, Dict[str, ModelInfo]]:
    """
    Get the effective models database.

    Returns live data if available, otherwise falls back to hardcoded MODELS.
    Lazily self-loads the models.dev cache on first use so new models surface
    automatically.
    """
    _maybe_autoload_live_models()
    cached = _EFFECTIVE_CACHE.get("merged")
    if cached is not None:
        return cached
    merged_result = _build_effective_models()
    _EFFECTIVE_CACHE["merged"] = merged_result
    return merged_result


def clear_effective_models_cache() -> None:
    """Forget the merged catalogue, so the next read rebuilds it."""
    _EFFECTIVE_CACHE.clear()


def _build_effective_models() -> Dict[str, Dict[str, ModelInfo]]:
    if _use_live_data and _live_models:
        # Live data replaces provider model lists. Keep built-ins only for providers
        # absent from models.dev/cache so stale built-in models do not leak into BYOK.
        merged = MODELS.copy()
        for provider_id, models in _live_models.items():
            # A stale models.dev cache (e.g. a CLI session on a machine whose
            # TUI hasn't refreshed in months) must not shadow a curated builtin
            # list that already knows about newer models. When both sides have
            # release dates, whichever list has the newer model wins; a fresh
            # cache always satisfies this and replaces the builtin as before.
            builtin = merged.get(provider_id)
            if builtin:
                live_newest = _newest_release(models)
                if live_newest and _newest_release(builtin) > live_newest:
                    continue
            merged[provider_id] = models
        return merged
    return MODELS


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================


# https://www.alibabacloud.com/help/en/model-studio/qwen4-35b-a3b
# https://www.alibabacloud.com/help/en/model-studio/qwen4-max
_QWEN4_PUBLISHED_CONTEXT = 1_000_000
_QWEN4_PUBLISHED_OUTPUT = {
    "qwen4-35b-a3b": 131_072,  # Conservative limit shared by both thinking modes.
    "qwen4-max": 131_072,
    "qwen4-max-preview": 393_216,
}
_QWEN4_CONTEXT_PROVIDERS = frozenset({"qwen-intl", "qwen-cn", "alibaba", "alibaba-token-plan"})


def _bare_model_id(model_id: str) -> str:
    text = (model_id or "").strip()
    if text.lower().startswith("openai/"):
        text = text.split("/", 1)[1]
    return text.rsplit("/", 1)[-1]


def _published_qwen4_model(provider_id: str, model_id: str) -> Optional[ModelInfo]:
    """Context published by Model Studio when the catalog has no usable row."""
    bare = _bare_model_id(model_id)
    max_output = _QWEN4_PUBLISHED_OUTPUT.get(bare)
    if provider_id not in _QWEN4_CONTEXT_PROVIDERS or max_output is None:
        return None
    return ModelInfo(
        id=bare,
        name={"qwen4-max": "Qwen4-Max", "qwen4-35b-a3b": "Qwen4-35B-A3B"}.get(
            bare, "Qwen4-Max Preview"
        ),
        provider=provider_id,
        context_window=_QWEN4_PUBLISHED_CONTEXT,
        max_output=max_output,
        pricing_known=False,
        capabilities=[
            ModelCapability.TOOLS,
            ModelCapability.VISION,
            ModelCapability.STREAMING,
            ModelCapability.JSON_MODE,
            ModelCapability.REASONING,
            ModelCapability.CODE,
            ModelCapability.LONG_CONTEXT,
        ],
        description="Model Studio published context. Prices stay in the console.",
        released={"qwen4-max": "2026-11-16", "qwen4-max-preview": "2026-11-11"}.get(bare, ""),
    )


def _with_ergo_context(
    provider_id: str, model_id: str, chosen: Optional[ModelInfo]
) -> Optional[ModelInfo]:
    """Keep Amazon Ergo on the published 1M window when the catalog is short or absent."""
    from .doubleword import ERGO_CONTEXT, ERGO_MODEL_ID, is_ergo

    if provider_id != "doubleword" or not is_ergo(model_id):
        return chosen
    if chosen is None:
        return ModelInfo(
            id=ERGO_MODEL_ID,
            name="Amazon Ergo (Doubleword UK)",
            provider="doubleword",
            input_price=1.0,
            output_price=3.0,
            cached_input_price=0.30,
            context_window=ERGO_CONTEXT,
            max_output=65536,
            capabilities=[
                ModelCapability.TOOLS,
                ModelCapability.REASONING,
                ModelCapability.STREAMING,
                ModelCapability.CODE,
                ModelCapability.LONG_CONTEXT,
            ],
            description="Amazon Ergo on Doubleword. Published 1M context.",
            released="2026-12-04",
        )
    if int(chosen.context_window or 0) < ERGO_CONTEXT:
        return replace(chosen, context_window=ERGO_CONTEXT)
    return chosen


def _with_doubleword_tariff(
    provider_id: str, model_id: str, chosen: Optional[ModelInfo]
) -> Optional[ModelInfo]:
    """Replace fallback prices with the tariffs this process already loaded."""
    if provider_id != "doubleword" or chosen is None:
        return chosen
    from .doubleword import realtime_prices

    prices = realtime_prices(model_id)
    if prices is None:
        return chosen
    input_price, output_price, cache_read = prices
    return replace(
        chosen,
        input_price=input_price,
        output_price=output_price,
        cached_input_price=cache_read,
        pricing_known=True,
    )


def get_model_info(provider_id: str, model_id: str) -> Optional[ModelInfo]:
    """Get model info by provider and model ID."""
    models = get_effective_models()
    bare = _bare_model_id(model_id)
    catalog_hit = None
    for source in _CATALOG_SOURCE_IDS.get(provider_id, (provider_id,)):
        provider_models = models.get(source, {})
        catalog_hit = provider_models.get(model_id) or provider_models.get(bare)
        if catalog_hit is not None:
            break

    published = _published_qwen4_model(provider_id, model_id)
    # A missing or short catalog row must not compact qwen4-max at about 8K.
    if published is not None and (
        catalog_hit is None or int(catalog_hit.context_window or 0) < published.context_window
    ):
        return published
    chosen = _with_ergo_context(provider_id, model_id, catalog_hit)
    chosen = _with_doubleword_tariff(provider_id, model_id, chosen)
    if chosen is not None:
        return chosen

    provider_models = models.get(provider_id, {})
    for mid, info in provider_models.items():
        if model_id in mid or mid in model_id:
            return info

    return None


def get_models_for_provider(
    provider_id: str, *, include_all: bool = False, probe_cli: bool = True
) -> Dict[str, ModelInfo]:
    """Get provider models, optionally retaining the complete live catalog.

    The default is the current, newest-first chat/coding set used by BYOK
    pickers, completion, and SDK-facing provider lists. Diagnostic callers may
    pass ``include_all=True`` to inspect the underlying provider catalog.
    Google remains lifecycle-curated in both modes because its raw API catalog
    retains obsolete aliases and specialty endpoints.
    """
    # The Grok subscription catalog is whatever the signed-in CLI reports;
    # its order matches the CLI's own /model picker, so return it as-is.
    #
    # This spawns the Grok CLI and waits for it, which costs seconds. Callers
    # needing only a model count pass ``probe_cli=False`` for the builtin
    # catalogue instead.
    if provider_id == "grok-cli" and probe_cli:
        live_cli = _grok_cli_live_catalog()
        if live_cli:
            return live_cli

    models = get_effective_models().get(provider_id, {})

    # Filter models to ensure they actually belong to this provider
    # This prevents models from other providers (e.g., GPT OSS) from appearing in Google's list
    filtered = {}
    for model_id, model_info in models.items():
        # Ensure the model's provider field matches the requested provider
        if model_info.provider == provider_id:
            filtered[model_id] = model_info
        # Special case for Google: only include Gemini models
        elif provider_id == "google":
            model_id_lower = model_id.lower()
            model_name_lower = model_info.name.lower() if model_info.name else ""
            # Only include if it's clearly a Gemini model
            if (
                ("gemini" in model_id_lower or "gemini" in model_name_lower)
                and "gpt" not in model_id_lower
                and "gpt" not in model_name_lower
            ):
                filtered[model_id] = model_info

    # Google is intentionally curated even for "all" picker/catalog views.
    # Its API inventory includes rolling aliases, specialty endpoints, and
    # obsolete models long after their replacements ship.
    if provider_id == "google":
        return _latest_google_models(filtered)

    if include_all:
        if provider_id not in LOCAL_MODEL_PROVIDERS:
            # Full catalogs read newest-first too (pickers, search, completion).
            # Local server tags have no release dates; keep their server order.
            ordered = sorted(filtered.values(), key=_hosted_model_sort_key, reverse=True)
            return {model.id: model for model in ordered}
        return filtered
    if provider_id not in LOCAL_MODEL_PROVIDERS:
        return _current_hosted_models(filtered)

    return filtered


def price_schedule(
    info: ModelInfo, prompt_tokens: int = 0, on: Optional[str] = None
) -> Tuple[float, float, Optional[float]]:
    """Return (input, output, cached input) USD per 1M tokens for one request.

    ``on`` is an ISO date (default today, UTC); the latest scheduled change on
    or before it wins. Prompts above ``long_context_threshold`` use the
    long-context tier. Cached price is None when Google publishes none here.
    """
    import datetime as _dt

    day = on or _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    prices = (info.input_price, info.output_price, info.cached_input_price)
    for effective, inp, out, cached in sorted(info.price_changes):
        if day >= effective:
            prices = (inp, out, cached)
    if info.long_context_threshold is not None and prompt_tokens > info.long_context_threshold:
        prices = (
            info.long_context_input_price
            if info.long_context_input_price is not None
            else prices[0],
            info.long_context_output_price
            if info.long_context_output_price is not None
            else prices[1],
            info.long_context_cached_input_price
            if info.long_context_cached_input_price is not None
            else prices[2],
        )
    return prices


# New Gemini launches from models.dev join the reviewed Google list when they
# were released no more than this many days before the newest reviewed model
# (or any time after it). At most this many are added, newest first.
GOOGLE_NEW_MODEL_WINDOW_DAYS = 60
GOOGLE_NEW_MODEL_LIMIT = 4
# Gemini API inventory that is not a coding chat model, even when models.dev
# marks it as tool capable.
_GOOGLE_NON_CODING_MARKERS = (
    "latest",
    "live",
    "banana",
    "omni",
    "lyria",
    "deep-research",
    "computer-use",
    "customtools",
    "translate",
    "robotics",
)
_GOOGLE_GEMINI_ID = re.compile(r"^gemini-(\d+)(?:[.-]|$)")


def _new_google_models(models: Dict[str, ModelInfo]) -> list[ModelInfo]:
    """Recent Gemini chat models from models.dev that the reviewed list lacks.

    The window is anchored to the newest reviewed release date rather than
    today, so the result only changes when the catalog does. Gemini 1.x and
    2.x, rolling ``-latest`` aliases, retired ids, models without tool calling
    and specialty endpoints (embedding, image, speech, live, video, music,
    research and computer use) are left out.
    """
    reviewed = set(LATEST_GOOGLE_MODEL_IDS)
    reviewed_dates = [
        (getattr(models.get(model_id), "released", "") or "")[:10]
        for model_id in LATEST_GOOGLE_MODEL_IDS
    ] + [
        (getattr(MODELS["google"].get(model_id), "released", "") or "")[:10]
        for model_id in LATEST_GOOGLE_MODEL_IDS
    ]
    reviewed_dates = [text for text in reviewed_dates if text]
    if not reviewed_dates:
        return []
    try:
        anchor = datetime.strptime(max(reviewed_dates), "%Y-%m-%d").date()
    except ValueError:
        return []
    cutoff = (anchor - timedelta(days=GOOGLE_NEW_MODEL_WINDOW_DAYS)).isoformat()

    candidates = []
    for model_id, info in models.items():
        if not model_id or model_id in reviewed or model_id in RETIRED_GOOGLE_MODELS:
            continue
        match = _GOOGLE_GEMINI_ID.match(model_id.lower())
        if match is None or int(match.group(1)) < 3:
            continue
        text = f"{model_id} {info.name}".lower()
        if not _is_chat_model(info) or any(m in text for m in _GOOGLE_NON_CODING_MARKERS):
            continue
        if not info.supports_tools:
            continue
        released = (info.released or "")[:10]
        if not released or released < cutoff:
            continue
        candidates.append(info)
    candidates.sort(key=_hosted_model_sort_key, reverse=True)
    return candidates[:GOOGLE_NEW_MODEL_LIMIT]


def _latest_google_models(models: Dict[str, ModelInfo]) -> Dict[str, ModelInfo]:
    """Return Google's reviewed BYOK chat/coding models, then recent launches.

    The reviewed ids lead in their fixed order, so the default stays the same.
    Gemini chat models that models.dev lists and the reviewed list lacks follow,
    newest first (see ``_new_google_models``).
    """
    result = {}
    for model_id in LATEST_GOOGLE_MODEL_IDS:
        # Keep reviewed additions visible when a refreshed third-party cache
        # still lacks them. Specialty and obsolete API inventory entries are
        # intentionally excluded from the coding picker.
        info = models.get(model_id) or MODELS["google"].get(model_id)
        if info is not None:
            result[model_id] = info
    for info in _new_google_models(models):
        result.setdefault(info.id, info)
    return result


def _current_hosted_models(models: Dict[str, ModelInfo]) -> Dict[str, ModelInfo]:
    """Derive compact current hosted-model lists from models.dev metadata.

    Newest releases lead. "-latest" rolling aliases are kept alongside real
    models (they win date ties) but no longer replace them — the old
    exclusive-alias rule hid brand-new flagships (e.g. the GPT-5.6 family)
    behind stale ``gpt-5.x-chat-latest`` entries.
    """
    chat_models = [model for model in models.values() if _is_chat_model(model)]
    if not chat_models:
        chat_models = list(models.values())

    selected = sorted(chat_models, key=_hosted_model_sort_key, reverse=True)[:CURRENT_MODEL_LIMIT]
    return {model.id: model for model in selected}


def _is_chat_model(model: ModelInfo) -> bool:
    return not is_non_chat_text(f"{model.id} {model.name}")


def _is_latest_alias(model: ModelInfo) -> bool:
    text = f"{model.id} {model.name}".lower()
    return "latest" in text


def _hosted_model_sort_key(model: ModelInfo) -> tuple[str, int, int, int, float, str]:
    return (
        model.released or "",
        1 if _is_latest_alias(model) else 0,  # rolling aliases win date ties
        1 if model.supports_tools else 0,
        model.context_window,
        -(model.input_price + model.output_price),
        model.id,
    )


def _grok_cli_live_catalog() -> Dict[str, ModelInfo]:
    """Subscription models as reported by the installed Grok CLI.

    ``grok models`` is the source of truth for what the signed-in account can
    use; a hardcoded list goes stale the first time xAI ships a new family
    (grok-composer did exactly that). Metadata for known ids is copied from
    the builtin catalogs; unknown ids are explicitly marked unknown. Returns an
    empty dict when the CLI is missing or logged out, in which case the
    builtin grok-cli entries apply.
    """
    try:
        from .grok_cli_auth import cached_cli_models

        listing = cached_cli_models()
    except Exception:  # noqa: BLE001 - CLI probing is best-effort
        return {}
    ids = list(listing.get("models") or [])
    if not ids:
        return {}
    default_id = str(listing.get("default") or "")
    if default_id and default_id not in ids:
        ids.insert(0, default_id)

    effective = get_effective_models()
    templates = {**effective.get("xai", {}), **MODELS.get("grok-cli", {})}
    details = listing.get("details") if isinstance(listing.get("details"), dict) else {}
    catalog: Dict[str, ModelInfo] = {}
    for model_id in ids:
        extra = details.get(model_id) if isinstance(details.get(model_id), dict) else {}
        template = templates.get(model_id)
        if template is not None:
            catalog[model_id] = ModelInfo(
                id=model_id,
                name=str(extra.get("name") or template.name),
                provider="grok-cli",
                context_window=int(extra.get("context_window") or template.context_window),
                max_output=int(extra.get("max_output") or template.max_output),
                capabilities=list(template.capabilities),
                description=str(extra.get("description") or template.description),
                recommended_for=list(template.recommended_for),
                released=template.released,
            )
        else:
            catalog[model_id] = ModelInfo(
                id=model_id,
                name=str(extra.get("name") or model_id),
                provider="grok-cli",
                context_window=int(extra.get("context_window") or 0),
                max_output=int(extra.get("max_output") or 0),
                capabilities=[],
                description=str(
                    extra.get("description")
                    or (
                        "Subscription model reported by the Grok CLI catalog; "
                        "context and capabilities have not been verified."
                    )
                ),
            )
    return catalog


def find_providers_for_model(model_id: str) -> List[str]:
    """Hosted provider ids whose catalog contains exactly this model id.

    Powers bare-model connects (":connect gpt-5.6-sol") — a unique match lets
    the TUI resolve the provider for the user. Local providers are excluded:
    their tags are machine-specific and connect via :connect local.
    """
    needle = (model_id or "").strip().lower()
    if not needle:
        return []
    matches = []
    for provider_id, models in get_effective_models().items():
        if provider_id in LOCAL_MODEL_PROVIDERS:
            continue
        for mid, info in models.items():
            if mid.lower() == needle and info.provider == provider_id:
                matches.append(provider_id)
                break
    return sorted(matches)


def sort_models_newest_first(models: List[Any]) -> List[Any]:
    """Order heterogeneous picker entries newest-release-first (stable).

    ACP pickers hold plain dicts (Codex account models, OpenCode ids like
    ``deepseek/deepseek-v4``); release dates come from the effective catalog.
    Entries without a known date keep their advertised relative order, after
    the dated ones.
    """
    released_by_id: Dict[str, str] = {}
    for provider_models in get_effective_models().values():
        for mid, info in provider_models.items():
            if info.released:
                existing = released_by_id.get(mid.lower(), "")
                if info.released > existing:
                    released_by_id[mid.lower()] = info.released

    def _released(entry: Any) -> str:
        raw_id = entry.get("id", "") if isinstance(entry, dict) else getattr(entry, "id", "")
        model_id = str(raw_id or "").lower()
        if not model_id:
            return ""
        direct = released_by_id.get(model_id, "")
        if direct:
            return direct
        # "provider/model" pair ids (OpenCode) — match on the model part.
        if "/" in model_id:
            return released_by_id.get(model_id.rsplit("/", 1)[1], "")
        return ""

    return sorted(models, key=_released, reverse=True)


def get_all_models() -> List[ModelInfo]:
    """Get all models across all providers."""
    all_models = []
    for provider_id in get_effective_models().keys():
        all_models.extend(get_models_for_provider(provider_id).values())
    return all_models


def get_all_providers() -> List[str]:
    """Get all available provider IDs."""
    return list(get_effective_models().keys())


def get_cheapest_models(limit: int = 5) -> List[ModelInfo]:
    """Get the cheapest models by input price."""
    all_models = get_all_models()
    sorted_models = sorted(all_models, key=lambda m: m.input_price)
    return sorted_models[:limit]


def get_models_with_capability(capability: ModelCapability) -> List[ModelInfo]:
    """Get models that have a specific capability."""
    return [m for m in get_all_models() if capability in m.capabilities]


def get_recommended_for_coding() -> List[ModelInfo]:
    """Get models recommended for coding."""
    return [m for m in get_all_models() if "coding" in m.recommended_for or m.is_code_optimized]


def search_models(query: str, limit: int = 20) -> List[ModelInfo]:
    """
    Search models by name, ID, or provider.

    Args:
        query: Search string (case-insensitive)
        limit: Maximum results to return
    """
    query_lower = query.lower()
    results = []

    for model in get_all_models():
        score = 0
        # Exact ID match
        if query_lower == model.id.lower():
            score = 100
        # ID contains query
        elif query_lower in model.id.lower():
            score = 80
        # Name contains query
        elif query_lower in model.name.lower():
            score = 60
        # Provider contains query
        elif query_lower in model.provider.lower():
            score = 40
        # Description contains query
        elif model.description and query_lower in model.description.lower():
            score = 20

        if score > 0:
            results.append((score, model))

    # Sort by score descending, then by name
    results.sort(key=lambda x: (-x[0], x[1].name))
    return [model for _, model in results[:limit]]


def estimate_session_cost(
    provider_id: str,
    model_id: str,
    input_tokens: int,
    output_tokens: int,
) -> Tuple[float, str]:
    """
    Estimate cost for a session.

    Returns:
        (cost, formatted_string)
    """
    info = get_model_info(provider_id, model_id)
    if info:
        cost = info.estimate_cost(input_tokens, output_tokens)
        return cost, f"${cost:.4f}"
    return 0.0, "Unknown"


# SuperQode ids whose models.dev catalog lives under a different key.
# Regional Qwen routes stay on the matching Model Studio catalog.
# Moonshot's models.dev id is moonshotai; the registry id is moonshot.
_CATALOG_SOURCE_IDS = {
    "alibaba": ("alibaba",),
    "alibaba-token-plan": ("alibaba",),
    "qwen-intl": ("alibaba",),
    "qwen-cn": ("alibaba-cn",),
    "moonshot": ("moonshotai",),
}

_catalog_session_checked = False
_catalog_lock_guard = None


def _catalog_lock():
    global _catalog_lock_guard
    if _catalog_lock_guard is None:
        import threading

        _catalog_lock_guard = threading.Lock()
    return _catalog_lock_guard


def _catalog_is_current(client) -> bool:
    """True when this process already holds an unexpired models.dev snapshot."""
    if client._metadata is None or client._metadata.is_expired:
        return False
    return bool(client._loaded or client._models)


def _catalog_client():
    """Return the models.dev client from memory or the on-disk cache.

    Listing providers does not download. Launch and the API-key page call
    ``refresh_model_catalog`` for that.
    """
    from .models_dev import get_models_dev

    client = get_models_dev()
    if _catalog_is_current(client):
        return client
    if not client._models and not client._loaded:
        client.ensure_cache_loaded()
    return client


def _catalog_payload(client, status: str) -> dict[str, str | int]:
    meta = client._metadata
    return {
        "status": status,
        "fetched_at": meta.fetched_at if meta else "",
        "model_count": sum(len(models) for models in client._models.values()),
        "provider_count": len(client._models),
    }


def refresh_model_catalog(force: bool = False) -> dict[str, str | int]:
    """Download models.dev once per desktop session when a check is due.

    A fresh cache is enough until this process asks to check again. Offline
    calls keep the saved catalog. One in-flight download is shared by launch
    and the provider page.
    """
    global _catalog_session_checked
    with _catalog_lock():
        client = _catalog_client()
        if _catalog_session_checked and _catalog_is_current(client):
            return _catalog_payload(client, "fresh")
        if not force and _catalog_is_current(client):
            return _catalog_payload(client, "fresh")
        ok = client.refresh_blocking(timeout=20)
        if ok:
            _catalog_session_checked = True
            return _catalog_payload(client, "downloaded")
        if client._models:
            return _catalog_payload(client, "offline")
        return _catalog_payload(client, "empty")


def _catalog_label(model_id: str, released: str) -> str:
    text = (released or "")[:10]
    if not text:
        return model_id
    return f"{text} · {model_id}"


# Qwen4-Max went GA on 16 November 2026. The preview id stays on Token Plan
# until that window closes, and never on a metered route.
_QWEN4_GA_ID = "qwen4-max"
_QWEN4_GA_LABEL = "2026-11-16 · qwen4-max"
_QWEN4_PREVIEW_ID = "qwen4-max-preview"
_QWEN4_PREVIEW_LABEL = "Qwen 4 Max Preview · Token Plan"
_METERED_QWEN_ROUTES = frozenset({"qwen-intl", "qwen-cn"})


def _with_published_qwen4(
    provider_id: str, examples: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    from . import model_studio

    if provider_id in _METERED_QWEN_ROUTES:
        rest = [
            (model_id, label)
            for model_id, label in examples
            if model_id not in {_QWEN4_GA_ID, _QWEN4_PREVIEW_ID}
        ]
        return _with_visible_published(provider_id, [(_QWEN4_GA_ID, _QWEN4_GA_LABEL), *rest])
    if provider_id != model_studio.TOKEN_PLAN_PROVIDER:
        return _with_visible_published(provider_id, examples)
    rest = [
        (model_id, label)
        for model_id, label in examples
        if model_id not in {_QWEN4_GA_ID, _QWEN4_PREVIEW_ID}
    ]
    pinned = [(_QWEN4_GA_ID, _QWEN4_GA_LABEL)]
    if model_studio.preview_open():
        pinned.append((_QWEN4_PREVIEW_ID, _QWEN4_PREVIEW_LABEL))
    return _with_visible_published(provider_id, pinned + rest)


# models.dev's Doubleword catalog still omits Amazon Ergo. The Mac picker
# titles the row "Amazon Ergo" so the published id is visible before a key
# returns the live list. The id underneath stays Amazon-FMR/Ergo.
_DOUBLEWORD_ERGO_ID = "Amazon-FMR/Ergo"
_DOUBLEWORD_ERGO_LABEL = "Amazon Ergo"


def _with_visible_published(
    provider_id: str, examples: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """Keep published Ergo rows readable when the public catalog uses a raw id."""
    if provider_id == "doubleword":
        rest = [
            (model_id, label) for model_id, label in examples if model_id != _DOUBLEWORD_ERGO_ID
        ]
        return [(_DOUBLEWORD_ERGO_ID, _DOUBLEWORD_ERGO_LABEL), *rest]
    if provider_id != "amazon":
        return examples
    names = {
        model_id: info.name
        for model_id, info in MODELS.get("amazon", {}).items()
        if info.name and info.name != model_id
    }
    return [(model_id, names.get(model_id, label)) for model_id, label in examples]


def catalog_examples(provider_id: str) -> list[tuple[str, str]]:
    """Model ids for the Mac Catalog examples menu, newest release first.

    Google lists the reviewed Gemini ids first, in their fixed order, then up
    to four recent Gemini chat models from the cached models.dev catalog that
    the reviewed list lacks, newest first. With no cache it is the reviewed
    list alone. Local servers and the Grok
    subscription catalog keep their own ids. Every other provider uses the
    full models.dev chat catalog for that provider. Embedding, speech, image,
    and other non-chat ids are left out because this field is a coding model.
    """
    from .registry import PROVIDERS, ProviderTier

    definition = PROVIDERS.get(provider_id)
    fallback = [
        (model_id, model_id) for model_id in (definition.example_models if definition else [])
    ]
    if provider_id == "google":
        client = _catalog_client()
        dated = client._models.get("google", {})
        examples = [
            (model_id, _catalog_label(model_id, getattr(dated.get(model_id), "released", "")))
            for model_id in LATEST_GOOGLE_MODEL_IDS
        ]
        seen = {model_id for model_id, _label in examples}
        for info in _new_google_models(dated):
            if info.id not in seen:
                seen.add(info.id)
                examples.append((info.id, _catalog_label(info.id, info.released)))
        return _with_published_qwen4(provider_id, examples)
    if definition is not None and (
        definition.tier == ProviderTier.LOCAL or provider_id == "grok-cli"
    ):
        return _with_published_qwen4(provider_id, fallback)

    client = _catalog_client()
    merged: Dict[str, ModelInfo] = {}
    for source_id in _CATALOG_SOURCE_IDS.get(provider_id, (provider_id,)):
        for model_id, info in client._models.get(source_id, {}).items():
            merged.setdefault(model_id, info)
    if not merged:
        return _with_published_qwen4(provider_id, fallback)
    chat = [model for model in merged.values() if _is_chat_model(model)]
    chosen = chat or list(merged.values())
    ordered = sorted(chosen, key=_hosted_model_sort_key, reverse=True)
    seen: set[str] = set()
    examples: list[tuple[str, str]] = []
    for model in ordered:
        if not model.id or model.id in seen:
            continue
        seen.add(model.id)
        examples.append((model.id, _catalog_label(model.id, model.released)))
    if provider_id == "openrouter":
        from .intellect import FREE_MODEL, PAID_MODEL

        # A cached catalog can predate the launch or omit the free route.
        examples.extend((key, key) for key in (FREE_MODEL, PAID_MODEL) if key not in seen)
    return _with_published_qwen4(provider_id, examples or fallback)


def is_using_live_data() -> bool:
    """Check if live models.dev data is being used."""
    return _use_live_data and _live_models is not None


def get_data_source() -> str:
    """Get a description of the current data source."""
    if is_using_live_data():
        return "models.dev (live)"
    return "built-in (offline)"


# ============================================================================
# EXPORTS
# ============================================================================

__all__ = [
    "ModelInfo",
    "ModelCapability",
    "MODELS",
    "get_model_info",
    "get_models_for_provider",
    "get_all_models",
    "get_all_providers",
    "get_cheapest_models",
    "get_models_with_capability",
    "get_recommended_for_coding",
    "search_models",
    "estimate_session_cost",
    "set_live_models",
    "catalog_examples",
    "refresh_model_catalog",
    "get_effective_models",
    "is_using_live_data",
    "get_data_source",
]


_retired_noticed: set[str] = set()


def retired_google_model(model_id: str | None) -> str | None:
    """Return the replacement for a deprecated Gemini ID, logging a notice once."""
    replacement = RETIRED_GOOGLE_MODELS.get((model_id or "").strip())
    if replacement and model_id not in _retired_noticed:
        _retired_noticed.add(model_id)
        import logging

        logging.getLogger("superqode.providers").warning(
            "%s is deprecated by Google; using %s instead. Update your config.",
            model_id,
            replacement,
        )
    return replacement
